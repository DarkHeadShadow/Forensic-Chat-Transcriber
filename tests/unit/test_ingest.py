"""A read-only bizonyíték-import egységtesztjei (hamis ffprobe-bal).

Ellenőrzött követelmények (plan.md 5. és 9. szakasz, M1 tesztlista):
    - ismert hash; másolat (hash-egyezés, bájtazonosság, csak olvasható);
    - az eredeti forrás hash-e és módosítási ideje változatlan;
    - duplikált import (idempotens, nincs új rekord);
    - módosított input (új tartalom → új bizonyíték);
    - unicode útvonal; sérült fájl; nem támogatott/üres/túl nagy fájl;
    - link elutasítása; minden elutasítás auditált, és nem marad
      ideiglenes vagy árva fájl.

Előfeltételek:
    A valódi ffprobe-ot itt hamis lekérdező helyettesíti (unit szint); a
    valódi eszközzel futó változat: tests/integration/test_m1_cli.py.
"""

from __future__ import annotations

import os
import stat
from pathlib import Path

import pytest

from fct_engine.errors import InputError, IntegrityError
from fct_engine.evidence.hashing import hash_file
from fct_engine.evidence.ingest import ingest_file
from fct_engine.storage.case import CaseHandle
from tests_support import EXAMINER, make_fake_prober, write_png


def _actions(case: CaseHandle) -> list[str]:
    """Visszaadja az audit események műveleteit sorrendben."""
    return [r[0] for r in case.conn.execute("SELECT action FROM audit_events ORDER BY seq")]


def _evidence_count(case: CaseHandle) -> int:
    """A bizonyítékrekordok száma az ügyben."""
    return int(case.conn.execute("SELECT COUNT(*) FROM evidence").fetchone()[0])


def _assert_no_leftovers(case: CaseHandle) -> None:
    """Sem ideiglenes, sem nyilvántartatlan fájl nem maradt az ügyben."""
    assert list(case.tmp_dir.iterdir()) == []
    stored = {r[0] for r in case.conn.execute("SELECT stored_relpath FROM evidence")}
    on_disk = {f"evidence/{p.name}" for p in case.evidence_dir.iterdir()}
    assert on_disk == stored


def test_ingest_copies_and_records(case: CaseHandle, tmp_path: Path) -> None:
    """Sikeres import: egyező hash, bájtazonos, csak olvasható másolat, audit."""
    source = write_png(tmp_path / "forrás" / "kép.png")
    expected = hash_file(source, with_sha512=True)
    result = ingest_file(
        case, source, examiner=EXAMINER, prober=make_fake_prober(), with_sha512=True
    )

    assert not result.duplicate
    assert (result.sha256, result.sha512, result.size_bytes) == (
        expected.sha256, expected.sha512, expected.size_bytes
    )
    copy = case.root / result.stored_relpath
    assert copy.read_bytes() == source.read_bytes()
    # A munkapéldány csak olvasható (Windowson a read-only attribútum).
    assert not os.stat(copy).st_mode & stat.S_IWRITE

    row = case.conn.execute("SELECT * FROM evidence").fetchone()
    assert row["original_filename"] == "kép.png"
    assert row["imported_by"] == EXAMINER
    assert row["integrity_status"] == "VALID"
    assert _actions(case) == ["case_init", "ingest"]
    _assert_no_leftovers(case)


def test_source_untouched(case: CaseHandle, tmp_path: Path) -> None:
    """Az eredeti forrás tartalma és módosítási ideje az import után változatlan."""
    source = write_png(tmp_path / "eredeti.png", seed=3)
    before_hash = hash_file(source).sha256
    before_mtime = source.stat().st_mtime_ns
    ingest_file(case, source, examiner=EXAMINER, prober=make_fake_prober())
    assert hash_file(source).sha256 == before_hash
    assert source.stat().st_mtime_ns == before_mtime


def test_duplicate_import_is_idempotent(case: CaseHandle, tmp_path: Path) -> None:
    """Azonos tartalom (más néven is) nem hoz létre második rekordot."""
    first_src = write_png(tmp_path / "a.png", seed=5)
    second_src = tmp_path / "másik név.png"
    second_src.write_bytes(first_src.read_bytes())

    first = ingest_file(case, first_src, examiner=EXAMINER, prober=make_fake_prober())
    second = ingest_file(case, second_src, examiner=EXAMINER, prober=make_fake_prober())

    assert second.duplicate and second.evidence_id == first.evidence_id
    assert _evidence_count(case) == 1
    assert _actions(case)[-1] == "ingest_duplicate"
    _assert_no_leftovers(case)


def test_modified_input_becomes_new_evidence(case: CaseHandle, tmp_path: Path) -> None:
    """Megváltozott tartalmú forrás új bizonyíték, eltérő hash-sel."""
    source = write_png(tmp_path / "v.png", seed=1)
    first = ingest_file(case, source, examiner=EXAMINER, prober=make_fake_prober())
    write_png(source, seed=2)  # ugyanaz a név, más tartalom
    second = ingest_file(case, source, examiner=EXAMINER, prober=make_fake_prober())
    assert not second.duplicate
    assert second.sha256 != first.sha256
    assert _evidence_count(case) == 2


def test_unicode_path(case: CaseHandle, tmp_path: Path) -> None:
    """Ékezetes, emojis fájl- és mappanév kezelése; a név az adatbázisban megmarad."""
    name = "árvíztűrő tükörfúrógép 📱.png"
    source = write_png(tmp_path / "ügyfél ő ű" / name)
    result = ingest_file(case, source, examiner=EXAMINER, prober=make_fake_prober())
    row = case.conn.execute(
        "SELECT original_filename, source_path FROM evidence WHERE evidence_id = ?",
        (result.evidence_id,),
    ).fetchone()
    assert row["original_filename"] == name
    assert row["source_path"] == str(source.absolute())
    # A munkapéldány neve az azonosítóból képződik, nem a forrásnévből.
    assert result.stored_relpath == f"evidence/{result.evidence_id}.png"


def test_corrupted_file_rejected(case: CaseHandle, tmp_path: Path) -> None:
    """Sérült (nem dekódolható) fájlt elutasítunk, auditálunk, nem másolunk."""
    source = tmp_path / "sérült.mp4"
    source.write_bytes(b"\x00\x01nem-video" * 100)
    prober = make_fake_prober(InputError("media_unreadable", "sérült"))
    with pytest.raises(InputError) as info:
        ingest_file(case, source, examiner=EXAMINER, prober=prober)
    assert info.value.code == "media_unreadable"
    assert _evidence_count(case) == 0
    assert _actions(case)[-1] == "ingest_rejected"
    _assert_no_leftovers(case)


@pytest.mark.parametrize(
    ("filename", "content", "code"),
    [
        ("jegyzet.txt", b"szoveg", "input_unsupported_type"),
        ("ures.png", b"", "input_empty"),
    ],
)
def test_invalid_inputs_rejected(
    case: CaseHandle, tmp_path: Path, filename: str, content: bytes, code: str
) -> None:
    """Nem támogatott és üres fájl elutasítva, stabil hibakóddal, auditálva."""
    source = tmp_path / filename
    source.write_bytes(content)
    with pytest.raises(InputError) as info:
        ingest_file(case, source, examiner=EXAMINER, prober=make_fake_prober())
    assert info.value.code == code
    assert _actions(case)[-1] == "ingest_rejected"


def test_missing_file_rejected(case: CaseHandle, tmp_path: Path) -> None:
    """Nem létező bemenet: bemeneti hiba."""
    with pytest.raises(InputError) as info:
        ingest_file(case, tmp_path / "nincs.png", examiner=EXAMINER, prober=make_fake_prober())
    assert info.value.code == "input_not_found"


def test_directory_rejected(case: CaseHandle, tmp_path: Path) -> None:
    """Mappa nem fogadható el bizonyítékként (``.png`` végű mappanévvel sem)."""
    folder = tmp_path / "mappa.png"
    folder.mkdir()
    with pytest.raises(InputError) as info:
        ingest_file(case, folder, examiner=EXAMINER, prober=make_fake_prober())
    assert info.value.code == "input_not_file"


def test_too_large_rejected(case: CaseHandle, tmp_path: Path) -> None:
    """A méretkorlát feletti fájl elutasítva, még a másolás előtt."""
    source = write_png(tmp_path / "nagy.png", width=16, height=16)
    prober = make_fake_prober()
    with pytest.raises(InputError) as info:
        ingest_file(case, source, examiner=EXAMINER, prober=prober, max_bytes=10)
    assert info.value.code == "input_too_large"
    assert prober.calls == []  # type: ignore[attr-defined]


def test_symlink_rejected(case: CaseHandle, tmp_path: Path) -> None:
    """Szimbolikus linket nem követünk (a valódi forrás helye nem lenne egyértelmű)."""
    target = write_png(tmp_path / "valódi.png")
    link = tmp_path / "link.png"
    try:
        link.symlink_to(target)
    except OSError:
        pytest.skip("Szimbolikus link létrehozása nem engedélyezett ezen a gépen")
    with pytest.raises(InputError) as info:
        ingest_file(case, link, examiner=EXAMINER, prober=make_fake_prober())
    assert info.value.code == "input_is_link"


def test_junction_parent_rejected(case: CaseHandle, tmp_path: Path) -> None:
    """Windows junctionön keresztül elért fájlt elutasítunk (szülőmappa-ellenőrzés).

    A junction admin jog nélkül is létrehozható, ezért Windowson ez a
    gyakoribb átirányítási mód; a szülőmappák ellenőrzése ezt is kiszűri.
    """
    winapi = pytest.importorskip("_winapi", reason="Csak Windowson értelmezett")
    real_dir = tmp_path / "valódi mappa"
    write_png(real_dir / "kép.png")
    junction = tmp_path / "átirányítás"
    winapi.CreateJunction(str(real_dir), str(junction))
    with pytest.raises(InputError) as info:
        ingest_file(case, junction / "kép.png", examiner=EXAMINER, prober=make_fake_prober())
    assert info.value.code == "input_is_link"


def test_copy_mismatch_detected(
    case: CaseHandle, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Ha a lemezre írt másolat nem egyezik a forrással, integritási hiba és takarítás."""
    source = write_png(tmp_path / "m.png")
    import fct_engine.evidence.ingest as ingest_module
    from fct_engine.evidence.hashing import FileDigest

    real_hash = ingest_module.hash_file

    def corrupted_hash(path: Path, **kwargs: object) -> FileDigest:
        """A másolat újraolvasását szimulált bithibával torzítja."""
        digest = real_hash(path, **kwargs)  # type: ignore[arg-type]
        return FileDigest(digest.size_bytes, "0" * 64, digest.sha512)

    monkeypatch.setattr(ingest_module, "hash_file", corrupted_hash)
    with pytest.raises(IntegrityError) as info:
        ingest_file(case, source, examiner=EXAMINER, prober=make_fake_prober())
    assert info.value.code == "copy_hash_mismatch"
    assert _evidence_count(case) == 0
    _assert_no_leftovers(case)
