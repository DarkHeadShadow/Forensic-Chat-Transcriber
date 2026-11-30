"""Bizonyíték read-only importja az ügybe.

Cél:
    Egy forrásfájl (videó vagy kép) ellenőrzött munkapéldányának felvétele
    az ügybe, lenyomattal, metaadattal és audit eseménnyel (plan.md 5. és
    9. szakasz, M1).

Folyamat (minden lépés indokolva):
    1. **Útvonal-ellenőrzés** – link/junction, nem fájl, nem támogatott
       kiterjesztés, üres vagy túl nagy fájl elutasítva. Linket azért nem
       követünk, mert így nem egyértelmű, melyik fájl a bizonyíték.
    2. **ffprobe a forráson** – a sérült/nem média fájlt még másolás előtt
       kiszűrjük; a metaadat a valódi forrásútvonalra hivatkozik.
    3. **Másolás + hash egy menetben** a ``tmp/`` mappába, kizárólagos
       létrehozással, fsync-kel.
    4. **Forrás-stabilitás** – a forrás mérete és módosítási ideje a művelet
       előtt és után azonos-e (közben nem írta-e valami).
    5. **Független újraolvasás** – a másolat hash-ét külön menetben számoljuk,
       és egyeztetjük a forrásból kapottal (plan.md: „másolat esetén hash
       egyezés”).
    6. **Duplikátum-szűrés** – azonos SHA-256 tartalom egy ügyben csak egyszer
       szerepel; ilyenkor a meglévő azonosítót adjuk vissza (idempotens).
    7. **Atomikus véglegesítés** – ``os.replace`` a ``tmp/``-ből az
       ``evidence/``-be (azonos kötet), majd csak olvashatóvá tétel.
    8. **Adatbázis + audit** egy tranzakcióban; hiba esetén a véglegesített
       másolatot eltávolítjuk, így nem marad nyilvántartatlan fájl.

Korlátozások:
    - A forrást kizárólag olvassuk; nem módosítjuk, nem nevezzük át, a
      hozzáférési idején kívül semmilyen metaadata nem változik.
    - A forrás-stabilitás ellenőrzése méret+mtime alapú; az ennél
      kifinomultabb, nyomtalan módosítás ellen a ``verify --check-source``
      teljes újra-hash-elése véd.
"""

from __future__ import annotations

import os
import stat
import uuid
from dataclasses import dataclass
from pathlib import Path

from fct_engine import PIPELINE_ID, __version__
from fct_engine.errors import FctError, InputError, IntegrityError
from fct_engine.evidence.hashing import DEFAULT_CHUNK_SIZE, copy_and_hash, hash_file
from fct_engine.evidence.probe import SUPPORTED_EXTENSIONS, MediaKind, Prober
from fct_engine.storage import audit, db
from fct_engine.storage.case import CaseHandle
from fct_engine.timestamps import utc_now_iso

#: Az egy bizonyítékként elfogadott legnagyobb fájlméret (64 GiB). A korlát
#: a véletlenül vagy szándékosan óriási bemenetek (lemezbetelés) ellen véd;
#: a paraméterrel felülírható, ha egy ügy indokoltan nagyobb fájlt igényel.
DEFAULT_MAX_EVIDENCE_BYTES = 64 * 1024**3


@dataclass(frozen=True)
class IngestResult:
    """Az import eredménye.

    Attributes:
        evidence_id: A (meglévő vagy új) bizonyíték azonosítója.
        sha256: A tartalom SHA-256 lenyomata.
        sha512: SHA-512, ha kértük, egyébként ``None``.
        size_bytes: Méret bájtban.
        stored_relpath: A munkapéldány útvonala az ügymappához képest.
        media_kind: ``"video"`` vagy ``"image"``.
        duplicate: Igaz, ha a tartalom már szerepelt az ügyben (nem jött
            létre új rekord).
    """

    evidence_id: str
    sha256: str
    sha512: str | None
    size_bytes: int
    stored_relpath: str
    media_kind: MediaKind
    duplicate: bool

    def to_dict(self) -> dict[str, object]:
        """JSON-szerializálható alak a CLI gépi kimenetéhez."""
        return {
            "schema": "fct.ingest/1",
            "evidence_id": self.evidence_id,
            "sha256": self.sha256,
            "sha512": self.sha512,
            "size_bytes": self.size_bytes,
            "stored_relpath": self.stored_relpath,
            "media_kind": self.media_kind,
            "duplicate": self.duplicate,
        }


def _is_link(path: Path) -> bool:
    """Igaz, ha az útvonal szimbolikus link vagy (Windows) junction."""
    return path.is_symlink() or path.is_junction()


def validate_source(path: Path, *, max_bytes: int) -> tuple[os.stat_result, MediaKind]:
    """Ellenőrzi, hogy a forrás elfogadható bizonyítékfájl-e.

    Args:
        path: Abszolút forrásútvonal.
        max_bytes: Legnagyobb elfogadott méret bájtban.

    Returns:
        A forrás ``stat`` adatai (a stabilitás-ellenőrzéshez) és a médiafajta.

    Raises:
        InputError: Bármely elfogadhatatlan feltétel esetén, stabil kóddal.
    """
    # A fájl és minden szülőkönyvtára sem lehet link: egy linkelt
    # szülőmappa ugyanúgy elfedné a valódi forrás helyét.
    for candidate in (path, *path.parents):
        if _is_link(candidate):
            raise InputError(
                "input_is_link",
                "A bemenet (vagy egy szülőmappája) szimbolikus link vagy junction; nem követjük.",
                {"path": str(candidate)},
            )
    try:
        st = path.stat()
    except FileNotFoundError as exc:
        raise InputError(
            "input_not_found", "A bemeneti fájl nem található.", {"path": str(path)}
        ) from exc
    except PermissionError as exc:
        raise InputError("input_permission_denied", "A bemeneti fájl nem olvasható.") from exc
    if not stat.S_ISREG(st.st_mode):
        raise InputError("input_not_file", "A bemenet nem szabályos fájl.", {"path": str(path)})

    kind = SUPPORTED_EXTENSIONS.get(path.suffix.lower())
    if kind is None:
        raise InputError(
            "input_unsupported_type",
            "Nem támogatott fájltípus.",
            {"extension": path.suffix, "supported": sorted(SUPPORTED_EXTENSIONS)},
        )
    if st.st_size == 0:
        raise InputError("input_empty", "A bemeneti fájl üres.")
    if st.st_size > max_bytes:
        raise InputError(
            "input_too_large",
            "A bemeneti fájl meghaladja a megengedett méretet.",
            {"size_bytes": st.st_size, "max_bytes": max_bytes},
        )
    return st, kind


def _record_rejection(case: CaseHandle, examiner: str, source: Path, error: FctError) -> None:
    """Auditálja az elutasított importkísérletet.

    Az elutasítás is bizonyítékkezelési esemény: utólag látszania kell, hogy
    egy fájlt be akartak hozni, és miért nem sikerült.

    Args:
        case: A megnyitott ügy.
        examiner: A vizsgáló azonosítója.
        source: A forrásfájl útvonala.
        error: Az elutasítás oka.
    """
    with db.transaction(case.conn):
        audit.append_event(
            case.conn,
            actor=examiner,
            action="ingest_rejected",
            object_id=None,
            details={
                "original_filename": source.name,
                "source_path": str(source),
                "error_code": error.code,
            },
        )


def _remove_quietly(path: Path) -> None:
    """Eltávolít egy saját ideiglenes/véglegesített fájlt, ha létezik.

    A csak olvasható attribútumot előbb levesszük, különben Windowson a
    törlés ``PermissionError``-ral meghiúsulna.

    Args:
        path: A törlendő fájl (kizárólag az ingest által létrehozott).
    """
    if path.exists():
        os.chmod(path, stat.S_IREAD | stat.S_IWRITE)
        path.unlink()


def ingest_file(
    case: CaseHandle,
    source: Path,
    *,
    examiner: str,
    prober: Prober,
    with_sha512: bool = False,
    max_bytes: int = DEFAULT_MAX_EVIDENCE_BYTES,
    chunk_size: int = DEFAULT_CHUNK_SIZE,
) -> IngestResult:
    """Felvesz egy forrásfájlt bizonyítékként az ügybe.

    Args:
        case: A megnyitott ügy.
        source: A forrásfájl útvonala (csak olvassuk).
        examiner: A vizsgáló azonosítója (audit, ``imported_by``).
        prober: Metaadat-lekérdező (élesben ffprobe; tesztben helyettesíthető).
        with_sha512: Számoljon-e SHA-512-t is.
        max_bytes: Legnagyobb elfogadott méret.
        chunk_size: Olvasási blokkméret.

    Returns:
        Az import eredménye (új vagy duplikált bizonyíték).

    Raises:
        InputError: Elfogadhatatlan vagy sérült bemenet (auditálva).
        IntegrityError: A forrás megváltozott a művelet alatt, vagy a másolat
            nem egyezik (auditálva).
        ProcessingError: Környezeti hiba (pl. hiányzó ffprobe).
    """
    src = source.absolute()
    try:
        before, kind = validate_source(src, max_bytes=max_bytes)
        probe = prober(src)
    except (InputError, IntegrityError) as error:
        _record_rejection(case, examiner, src, error)
        raise

    evidence_id = str(uuid.uuid4())
    temp = case.tmp_dir / f"{evidence_id}.part"
    try:
        try:
            digest = copy_and_hash(src, temp, with_sha512=with_sha512, chunk_size=chunk_size)
        except PermissionError as exc:
            raise InputError("input_permission_denied", "A bemeneti fájl nem olvasható.") from exc

        # Forrás-stabilitás: ha közben írták, a másolat nem azonos azzal,
        # amit a felhasználó bizonyítéknak gondol.
        after = src.stat()
        if (
            after.st_size != before.st_size
            or after.st_mtime_ns != before.st_mtime_ns
            or digest.size_bytes != before.st_size
        ):
            raise IntegrityError(
                "source_changed_during_ingest", "A forrásfájl megváltozott az import közben."
            )

        # Független újraolvasás: a lemezre írt másolatot külön hash-eljük.
        copy_digest = hash_file(temp, with_sha512=with_sha512, chunk_size=chunk_size)
        if copy_digest != digest:
            raise IntegrityError(
                "copy_hash_mismatch",
                "A munkapéldány lenyomata eltér a forrásétól.",
                {"source_sha256": digest.sha256, "copy_sha256": copy_digest.sha256},
            )
    except (InputError, IntegrityError) as error:
        _remove_quietly(temp)
        _record_rejection(case, examiner, src, error)
        raise
    except BaseException:
        _remove_quietly(temp)
        raise

    # Duplikátum: azonos tartalom már szerepel → nem hozunk létre új rekordot.
    existing = case.conn.execute(
        "SELECT evidence_id, stored_relpath, sha512, media_kind FROM evidence "
        "WHERE case_id = ? AND sha256 = ?",
        (case.case_id, digest.sha256),
    ).fetchone()
    if existing is not None:
        _remove_quietly(temp)
        with db.transaction(case.conn):
            audit.append_event(
                case.conn,
                actor=examiner,
                action="ingest_duplicate",
                object_id=str(existing["evidence_id"]),
                details={
                    "original_filename": src.name,
                    "source_path": str(src),
                    "sha256": digest.sha256,
                },
            )
        return IngestResult(
            evidence_id=str(existing["evidence_id"]),
            sha256=digest.sha256,
            sha512=existing["sha512"],
            size_bytes=digest.size_bytes,
            stored_relpath=str(existing["stored_relpath"]),
            media_kind=existing["media_kind"],
            duplicate=True,
        )

    # A munkapéldány neve az azonosítóból képződik: a forrásnév (ékezetek,
    # tiltott karakterek, útvonal-bejárás) így nem befolyásolhatja a célt.
    # Az eredeti név az adatbázisban marad meg.
    stored_name = f"{evidence_id}{src.suffix.lower()}"
    final = case.evidence_dir / stored_name
    stored_relpath = f"evidence/{stored_name}"
    db.atomic_replace(temp, final)
    db.fsync_directory(case.evidence_dir)
    os.chmod(final, stat.S_IREAD)

    try:
        with db.transaction(case.conn):
            case.conn.execute(
                "INSERT INTO evidence (evidence_id, case_id, original_filename, source_path, "
                "stored_relpath, size_bytes, sha256, sha512, media_kind, ffprobe_json, "
                "imported_utc, imported_by, engine_version, pipeline_id) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    evidence_id,
                    case.case_id,
                    src.name,
                    str(src),
                    stored_relpath,
                    digest.size_bytes,
                    digest.sha256,
                    digest.sha512,
                    kind,
                    probe.raw_json,
                    utc_now_iso(),
                    examiner,
                    __version__,
                    PIPELINE_ID,
                ),
            )
            audit.append_event(
                case.conn,
                actor=examiner,
                action="ingest",
                object_id=evidence_id,
                details={
                    "original_filename": src.name,
                    "source_path": str(src),
                    "stored_relpath": stored_relpath,
                    "size_bytes": digest.size_bytes,
                    "sha256": digest.sha256,
                    "sha512": digest.sha512,
                    "media_kind": kind,
                    "format_name": probe.format_name,
                    "engine_version": __version__,
                },
            )
    except BaseException:
        # A tranzakció visszagördült: a már véglegesített, de nyilvántartásba
        # nem került másolatot eltávolítjuk, hogy ne maradjon „árva” fájl.
        _remove_quietly(final)
        raise

    return IngestResult(
        evidence_id=evidence_id,
        sha256=digest.sha256,
        sha512=digest.sha512,
        size_bytes=digest.size_bytes,
        stored_relpath=stored_relpath,
        media_kind=kind,
        duplicate=False,
    )
