"""Ügy integritás-ellenőrzése (``verify``).

Cél:
    Kimutatni a bizonyíték-munkapéldányok és az audit napló bármilyen
    utólagos megváltozását (plan.md 5. és 9. szakasz, M1 elfogadás:
    „módosítást verify kimutatja”).

Ellenőrzések:
    1. **Audit lánc** – a teljes hash-lánc újraszámolása (az új verify
       esemény hozzáfűzése *előtt*, hogy a már sérült láncot ne „takarjuk el”).
    2. **Munkapéldányok** – minden bizonyíték teljes újra-hash-elése, a tárolt
       SHA-256 (és ha van, SHA-512) összevetése. Eltérés vagy hiány esetén az
       állapot ``INVALID`` lesz, ami a későbbi exportot tiltja.
    3. **Eredeti forrás** (opcionális, ``check_source``) – ha az eredeti fájl
       még elérhető, azt is újra-hash-eljük. Az elérhetetlen forrás nem hiba
       (a forrás gyakran külső adathordozón volt), de jelentjük.
    4. **Mentett képkockák** (M2-től) – minden képkocka-PNG megléte és
       SHA-256 lenyomata.

Korlátozások:
    A verify maga is auditált művelet (``verify`` esemény) és frissíti a
    ``integrity_status`` / ``last_verified_utc`` mezőket; más adatot nem ír.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Literal

from fct_engine.evidence.hashing import DEFAULT_CHUNK_SIZE, FileDigest, hash_file
from fct_engine.storage import audit, db
from fct_engine.storage.case import CaseHandle
from fct_engine.timestamps import utc_now_iso

#: A munkapéldány ellenőrzési eredménye.
CopyStatus = Literal["VALID", "INVALID", "MISSING"]

#: Az eredeti forrás ellenőrzési eredménye.
SourceStatus = Literal["NOT_CHECKED", "MATCH", "MISMATCH", "UNAVAILABLE"]


@dataclass(frozen=True)
class EvidenceCheck:
    """Egy bizonyíték ellenőrzésének eredménye.

    Attributes:
        evidence_id: A bizonyíték azonosítója.
        stored_relpath: A munkapéldány relatív útvonala.
        status: ``VALID`` / ``INVALID`` (eltérő hash) / ``MISSING`` (nincs fájl).
        expected_sha256: Az importkor rögzített SHA-256.
        actual_sha256: A most számolt SHA-256, ha a fájl olvasható volt.
        source_status: Az eredeti forrás ellenőrzésének eredménye.
    """

    evidence_id: str
    stored_relpath: str
    status: CopyStatus
    expected_sha256: str
    actual_sha256: str | None
    source_status: SourceStatus


@dataclass(frozen=True)
class FramesCheck:
    """A mentett (származtatott) képkockák ellenőrzésének eredménye.

    Attributes:
        checked: Az ellenőrzött képkockák száma.
        invalid: A hiányzó vagy eltérő hash-ű képkockák azonosítói.
    """

    checked: int
    invalid: tuple[str, ...]


@dataclass(frozen=True)
class VerifyReport:
    """A teljes ügy ellenőrzési jelentése.

    Attributes:
        case_id: Az ügy azonosítója.
        checks: Bizonyítékonkénti eredmények.
        audit_chain: Az audit lánc ellenőrzésének eredménye.
        frames: A mentett képkocka-PNG-k ellenőrzése (M2-től).
    """

    case_id: str
    checks: tuple[EvidenceCheck, ...]
    audit_chain: audit.ChainCheck
    frames: FramesCheck = FramesCheck(0, ())

    @property
    def ok(self) -> bool:
        """Igaz, ha minden ellenőrzés sikeres.

        Feltétel: ép audit lánc, minden munkapéldány VALID, egyetlen
        ellenőrzött eredeti forrás sem tér el, és minden mentett képkocka
        megvan, változatlan hash-sel.
        """
        return (
            self.audit_chain.ok
            and all(c.status == "VALID" for c in self.checks)
            and all(c.source_status != "MISMATCH" for c in self.checks)
            and not self.frames.invalid
        )

    def to_dict(self) -> dict[str, object]:
        """JSON-szerializálható alak a CLI gépi kimenetéhez."""
        return {
            "schema": "fct.verify/1",
            "case_id": self.case_id,
            "ok": self.ok,
            "evidence": [asdict(c) for c in self.checks],
            "audit_chain": asdict(self.audit_chain),
            "frames": {"checked": self.frames.checked, "invalid": list(self.frames.invalid)},
        }


def verify_frames(case: CaseHandle, chunk_size: int = DEFAULT_CHUNK_SIZE) -> FramesCheck:
    """Ellenőrzi a mentett képkocka-PNG-k és buborék-kivágások meglétét és SHA-256 lenyomatát.

    A képkocka a forrásmegjelölés része (plan.md 5. szakasz: a pontos PNG
    mindig elérhető); módosulása vagy hiánya a review és az export
    hitelességét érinti, ezért a verify ezt is jelzi.

    Args:
        case: A megnyitott ügy.
        chunk_size: Olvasási blokkméret.

    Returns:
        Az ellenőrzés eredménye.
    """
    invalid: list[str] = []
    rows = case.conn.execute(
        "SELECT f.frame_id, f.png_relpath, f.sha256 FROM frames f "
        "JOIN evidence e ON e.evidence_id = f.evidence_id "
        "WHERE e.case_id = ? AND f.png_relpath IS NOT NULL ORDER BY f.rowid",
        (case.case_id,),
    ).fetchall()
    for row in rows:
        path = case.root / str(row["png_relpath"])
        if not path.is_file() or hash_file(path, chunk_size=chunk_size).sha256 != row["sha256"]:
            invalid.append(str(row["frame_id"]))
    # M3-tól a buborék-kivágások (observation crop) is forrásmegjelölés részei.
    crops = case.conn.execute(
        "SELECT o.observation_id, o.crop_relpath, o.crop_sha256 FROM observations o "
        "JOIN frames f ON f.frame_id = o.frame_id JOIN evidence e ON e.evidence_id = f.evidence_id "
        "WHERE e.case_id = ? AND o.crop_relpath IS NOT NULL ORDER BY o.rowid",
        (case.case_id,),
    ).fetchall()
    for row in crops:
        path = case.root / str(row["crop_relpath"])
        expected = row["crop_sha256"]
        if not path.is_file() or hash_file(path, chunk_size=chunk_size).sha256 != expected:
            invalid.append(str(row["observation_id"]))
    return FramesCheck(checked=len(rows) + len(crops), invalid=tuple(invalid))


def _digest_matches(digest: FileDigest, sha256: str, sha512: str | None) -> bool:
    """Összeveti a számolt lenyomatot a tárolttal (SHA-512-vel is, ha van)."""
    if digest.sha256 != sha256:
        return False
    return sha512 is None or digest.sha512 == sha512


def verify_case(
    case: CaseHandle,
    *,
    examiner: str,
    check_source: bool = False,
    chunk_size: int = DEFAULT_CHUNK_SIZE,
) -> VerifyReport:
    """Ellenőrzi az ügy audit láncát és összes bizonyítékát.

    Args:
        case: A megnyitott ügy.
        examiner: A vizsgáló azonosítója (audit).
        check_source: Igaz esetén az eredeti forrásfájlokat is újra-hash-eli.
        chunk_size: Olvasási blokkméret.

    Returns:
        Az ellenőrzési jelentés. A hívó dönti el a kilépési kódot
        (:attr:`VerifyReport.ok`).
    """
    # 1) Audit lánc – mindenekelőtt, a saját verify eseményünk előtt.
    chain = audit.verify_chain(case.conn)

    rows = case.conn.execute(
        "SELECT evidence_id, stored_relpath, source_path, sha256, sha512 FROM evidence "
        "WHERE case_id = ? ORDER BY imported_utc",
        (case.case_id,),
    ).fetchall()

    checks: list[EvidenceCheck] = []
    for row in rows:
        expected256 = str(row["sha256"])
        expected512 = row["sha512"]
        want512 = expected512 is not None

        # 2) Munkapéldány. A relatív út az ügymappán belül marad (a nevet az
        #    ingest generálta), így útvonal-bejárás itt nem lehetséges.
        copy_path = case.root / str(row["stored_relpath"])
        status: CopyStatus
        actual256: str | None = None
        if not copy_path.is_file():
            status = "MISSING"
        else:
            digest = hash_file(copy_path, with_sha512=want512, chunk_size=chunk_size)
            actual256 = digest.sha256
            status = "VALID" if _digest_matches(digest, expected256, expected512) else "INVALID"

        # 3) Eredeti forrás (opcionális).
        source_status: SourceStatus = "NOT_CHECKED"
        if check_source:
            source = Path(str(row["source_path"]))
            if not source.is_file():
                source_status = "UNAVAILABLE"
            else:
                src_digest = hash_file(source, with_sha512=want512, chunk_size=chunk_size)
                matches = _digest_matches(src_digest, expected256, expected512)
                source_status = "MATCH" if matches else "MISMATCH"

        checks.append(
            EvidenceCheck(
                evidence_id=str(row["evidence_id"]),
                stored_relpath=str(row["stored_relpath"]),
                status=status,
                expected_sha256=expected256,
                actual_sha256=actual256,
                source_status=source_status,
            )
        )

    report = VerifyReport(
        case_id=case.case_id,
        checks=tuple(checks),
        audit_chain=chain,
        frames=verify_frames(case, chunk_size),
    )

    # Az eredmény rögzítése: állapotfrissítés és audit egy tranzakcióban.
    now = utc_now_iso()
    with db.transaction(case.conn):
        for check in checks:
            case.conn.execute(
                "UPDATE evidence SET integrity_status = ?, last_verified_utc = ? "
                "WHERE evidence_id = ?",
                ("VALID" if check.status == "VALID" else "INVALID", now, check.evidence_id),
            )
        audit.append_event(
            case.conn,
            actor=examiner,
            action="verify",
            object_id=case.case_id,
            details={
                "ok": report.ok,
                "evidence_total": len(checks),
                "evidence_invalid": [c.evidence_id for c in checks if c.status != "VALID"],
                "source_mismatch": [
                    c.evidence_id for c in checks if c.source_status == "MISMATCH"
                ],
                "frames_checked": report.frames.checked,
                "frames_invalid": list(report.frames.invalid),
                "audit_chain_ok": chain.ok,
                "audit_first_broken_seq": chain.first_broken_seq,
                "check_source": check_source,
            },
        )
    return report
