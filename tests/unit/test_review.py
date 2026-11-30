"""A kézi review műveleti API egységtesztjei (plan.md 15. szakasz, M6).

Ellenőrzött követelmények (a „Kötelező elfogadási tesztek” szerint):
    - nyers OCR hibás magyar ékezetének javítása, mentése, újranyitása,
      jóváhagyása és keresése; a nyers OCR és a kivágás változatlan;
    - hibás feladó, idő, sorrend javítása; hiányzó, forráshoz kötött üzenet
      felvétele (meglévő observationnel és kézi téglalappal);
    - összevonás és szétválasztás két azonos szövegű („OK”) üzenettel;
    - kizárás és visszavonás; visszavonás ütközése;
    - elavult revízió ütközése; megszakított tranzakció (semmi nem változik);
    - mentett, de nem jóváhagyott javítás nem ``verified``;
    - új rekonstrukció után a kézi javítás megmarad, az ütközés review-ra kerül;
    - audit hash-lánc ép, a review események append-only;
    - az FTS lekérdezésbe nem injektálható operátor.

Előfeltételek:
    Videó nélküli, kész munkaváltozatú ügy (``review_seed``).
"""

from __future__ import annotations

import hashlib
import json
import sqlite3

import pytest

from fct_engine.errors import InputError
from fct_engine.review import service
from fct_engine.review.search import build_match, search_messages
from fct_engine.review.working_set import message_source_ids
from fct_engine.storage.audit import verify_chain
from fct_engine.storage.case import CaseHandle, open_case
from review_seed import Seeded, SeedMessage, message, rerun_reconstruction, seed_case
from tests_support import EXAMINER

TEXTS = ["Szia, holnap talalkozunk?", "OK", "OK", "Hozom a hűtőt", "Köszönöm szépen"]


@pytest.fixture
def seeded(case: CaseHandle) -> Seeded:
    """Öt üzenetes munkaváltozat; az első szövegében ékezethiba (OCR-hiba szimuláció)."""
    return seed_case(case, [SeedMessage(t, "outgoing" if i % 2 else "incoming", f"9:0{i}")
                            for i, t in enumerate(TEXTS)])


def rev(case: CaseHandle, message_id: str) -> int:
    """Az üzenet aktuális revíziója."""
    return int(message(case, message_id)["revision"])  # type: ignore[call-overload]


def test_accent_fix_save_reopen_approve_search(case: CaseHandle, seeded: Seeded) -> None:
    """Ékezetjavítás: mentés ≠ jóváhagyás, újranyitás után is megvan, kereshető."""
    mid = seeded.message_ids[0]
    crop_before = case.conn.execute("SELECT crop_sha256 FROM observations WHERE "
                                    "observation_id = ?", (seeded.observation_ids[0],)).fetchone()
    result = service.review_update(case, mid, field_name="text",
                                   value="Szia, holnap találkozunk?", expected_revision=1,
                                   reason="ékezet a kivágás szerint", examiner=EXAMINER,
                                   source_observation_id=seeded.observation_ids[0])
    assert result.revisions == {mid: 2}
    row = message(case, mid)
    assert row["text_candidate"] == TEXTS[0]  # a nyers OCR változatlan
    assert row["text_verified"] == "Szia, holnap találkozunk?"
    assert row["review_status"] == "needs_review"  # mentett, de nem jóváhagyott
    # A még nem jóváhagyott javítás is kereshető, „pending” jelöléssel.
    hits = search_messages(case, "találkozunk")
    assert [h["message_id"] for h in hits] == [mid] and hits[0]["matched_sources"] == ["pending"]

    # Újranyitás: a javítás tartós.
    root = case.root
    case.close()
    with open_case(root, examiner=EXAMINER) as reopened:
        assert message(reopened, mid)["text_verified"] == "Szia, holnap találkozunk?"
        service.review_approve(reopened, mid, expected_revision=2, examiner=EXAMINER)
        assert message(reopened, mid)["review_status"] == "corrected"
        hits = search_messages(reopened, "találkozunk")
        assert hits[0]["matched_sources"] == ["approved"]
        # Ékezethű módban a hibás alak már nem a munkaváltozat szövege; ékezet
        # nélkül (folded) a javított szöveg is megtalálható.
        assert search_messages(reopened, "talalkozunk") == []
        assert [h["message_id"] for h in search_messages(reopened, "talalkozunk",
                                                         folded=True)] == [mid]
        assert reopened.conn.execute(
            "SELECT text, crop_sha256 FROM ocr_attempts a JOIN observations o "
            "ON o.observation_id = a.observation_id WHERE a.observation_id = ?",
            (seeded.observation_ids[0],)).fetchone()[0] == TEXTS[0]
        assert reopened.conn.execute(
            "SELECT crop_sha256 FROM observations WHERE observation_id = ?",
            (seeded.observation_ids[0],)).fetchone()[0] == crop_before[0]
        assert verify_chain(reopened.conn).ok


def test_approve_without_change_is_verified(case: CaseHandle, seeded: Seeded) -> None:
    """Változtatás nélküli jóváhagyás: verified; kétszer nem hagyható jóvá."""
    mid = seeded.message_ids[3]
    service.review_approve(case, mid, expected_revision=1, examiner=EXAMINER)
    assert message(case, mid)["review_status"] == "verified"
    with pytest.raises(InputError) as info:
        service.review_approve(case, mid, expected_revision=2, examiner=EXAMINER)
    assert info.value.code == "no_change"


def test_stale_revision_rejected_without_change(case: CaseHandle, seeded: Seeded) -> None:
    """Elavult revízió: hiba, és más vizsgáló javítása nem íródik felül."""
    mid = seeded.message_ids[1]
    service.review_update(case, mid, field_name="text", value="Oké", expected_revision=1,
                          reason="első vizsgáló", examiner="A")
    with pytest.raises(InputError) as info:
        service.review_update(case, mid, field_name="text", value="OK!", expected_revision=1,
                              reason="második vizsgáló, régi nézetből", examiner="B")
    assert info.value.code == "stale_revision"
    assert info.value.details["current_revision"] == 2
    assert message(case, mid)["text_verified"] == "Oké"
    assert case.conn.execute("SELECT COUNT(*) FROM review_events WHERE message_id = ?",
                             (mid,)).fetchone()[0] == 1


def test_interrupted_transaction_changes_nothing(case: CaseHandle, seeded: Seeded,
                                                 monkeypatch: pytest.MonkeyPatch) -> None:
    """Megszakított tranzakció (hiba az audit írásakor): állapot, esemény, FTS változatlan."""
    mid = seeded.message_ids[0]
    before = message(case, mid)
    fts_before = case.conn.execute("SELECT source, body FROM messages_fts WHERE message_id = ?",
                                   (mid,)).fetchall()

    def boom(*_args: object, **_kwargs: object) -> None:
        """Az audit írása helyett megszakítást szimulál."""
        raise KeyboardInterrupt  # pl. Ctrl+C a művelet közepén

    monkeypatch.setattr(service.audit, "append_event", boom)
    with pytest.raises(KeyboardInterrupt):
        service.review_update(case, mid, field_name="text", value="Más szöveg",
                              expected_revision=1, reason="teszt", examiner=EXAMINER)
    assert message(case, mid) == before
    assert case.conn.execute("SELECT COUNT(*) FROM review_events").fetchone()[0] == 0
    assert case.conn.execute("SELECT source, body FROM messages_fts WHERE message_id = ?",
                             (mid,)).fetchall() == fts_before


def test_sender_time_order_fix(case: CaseHandle, seeded: Seeded) -> None:
    """Feladó, idő, normalizált idő (csak forrással) és sorrend javítása."""
    mid = seeded.message_ids[0]
    service.review_update(case, mid, field_name="sender_label", value="Anna",
                          expected_revision=1, reason="fejléc alapján", examiner=EXAMINER)
    service.review_update(case, mid, field_name="timestamp_raw", value="9:10",
                          expected_revision=2, reason="lábléc rosszul olvasva", examiner=EXAMINER)
    with pytest.raises(InputError) as info:
        service.review_update(case, mid, field_name="timestamp_normalized",
                              value="2026-11-28T09:10", expected_revision=3,
                              reason="dátumelválasztó", examiner=EXAMINER)
    assert info.value.code == "source_required"
    with pytest.raises(InputError):
        service.review_update(case, mid, field_name="timestamp_normalized",
                              value="2026-11-28T09:10+01:00", expected_revision=3,
                              reason="időzóna nem látható", examiner=EXAMINER,
                              source_observation_id=seeded.observation_ids[0])
    service.review_update(case, mid, field_name="timestamp_normalized", value="2026-11-28T09:10",
                          expected_revision=3, reason="dátumelválasztó a képkockán",
                          examiner=EXAMINER, source_observation_id=seeded.observation_ids[0])
    service.review_update(case, mid, field_name="sender_label", value=None, unknown=True,
                          expected_revision=4, reason="nem igazolható", examiner=EXAMINER)
    row = message(case, mid)
    assert row["sender_label"] is None and row["timestamp_raw"] == "9:10"
    # Sorrend: az utolsó üzenet a második helyre.
    last = seeded.message_ids[-1]
    service.review_reorder(case, last, expected_revision=1, after_message_id=mid,
                           reason="a görgetés miatt rossz helyen", examiner=EXAMINER)
    order = [r[0] for r in case.conn.execute(
        "SELECT message_id FROM messages WHERE conversation_id = ? ORDER BY order_index",
        (seeded.conversation_id,))]
    assert order == [mid, last, *seeded.message_ids[1:-1]]
    assert sorted(message(case, m)["order_index"] for m in order) == list(range(5))  # type: ignore[type-var]


def test_add_missing_message_with_source(case: CaseHandle, seeded: Seeded) -> None:
    """Hiányzó üzenet: forrás nélkül nem, meglévő observationnel és kézi téglalappal igen."""
    with pytest.raises(InputError) as info:
        service.review_add(case, seeded.conversation_id, text="Hiányzó", reason="kimaradt",
                           examiner=EXAMINER)
    assert info.value.code == "source_required"
    added = service.review_add(case, seeded.conversation_id, text="Hiányzó üzenet",
                               reason="a layout nem találta", examiner=EXAMINER,
                               after_message_id=seeded.message_ids[1],
                               frame_id=seeded.frame_ids[0], bbox=(5, 700, 150, 60),
                               direction="outgoing")
    new_id = added.created_message_ids[0]
    row = message(case, new_id)
    assert row["origin"] == "manual" and row["text_candidate"] is None
    assert row["review_status"] == "needs_review" and row["order_index"] == 2
    obs = case.conn.execute(
        "SELECT o.* FROM observations o JOIN message_sources s ON s.observation_id = "
        "o.observation_id WHERE s.message_id = ?", (new_id,)).fetchone()
    assert obs["layout_profile"] == "manual"
    crop = (case.root / obs["crop_relpath"]).read_bytes()
    assert hashlib.sha256(crop).hexdigest() == obs["crop_sha256"]
    # Kilógó téglalap: elutasítva, és nem marad árva kivágás.
    crops_before = len(list((case.root / "derived" / "crops" / "manual").iterdir()))
    with pytest.raises(InputError):
        service.review_add(case, seeded.conversation_id, text="x", reason="r",
                           examiner=EXAMINER, frame_id=seeded.frame_ids[0],
                           bbox=(300, 700, 100, 200))
    assert len(list((case.root / "derived" / "crops" / "manual").iterdir())) == crops_before
    # Meglévő observation forrásként.
    other = service.review_add(case, seeded.conversation_id, text="Még egy", reason="r",
                               examiner=EXAMINER, observation_id=seeded.observation_ids[4])
    assert message(case, other.created_message_ids[0])["order_index"] == 0


def test_merge_and_split_identical_ok(case: CaseHandle, seeded: Seeded) -> None:
    """Két azonos „OK”: téves összevonás visszavonható; szétválasztás is helyreállítja."""
    ok1, ok2 = seeded.message_ids[1], seeded.message_ids[2]
    merged = service.review_merge(case, [ok2, ok1], expected_revisions=[1, 1],
                                  reason="duplikátumnak tűnt", examiner=EXAMINER)
    assert set(merged.revisions) == {ok1, ok2}
    assert message(case, ok2)["review_status"] == "excluded"
    assert message(case, ok2)["merged_into_message_id"] == ok1  # a korábbi a túlélő
    assert message(case, ok1)["text_verified"] is None  # duplikátum: a szöveg marad
    sources = message_source_ids(case.conn, ok1)
    assert {s[0] for s in sources} == {seeded.observation_ids[1], seeded.observation_ids[2]}
    # Nem szomszédos üzenet nem vonható össze.
    with pytest.raises(InputError) as info:
        service.review_merge(case, [seeded.message_ids[0], seeded.message_ids[3]],
                             expected_revisions=[1, 1], reason="r", examiner=EXAMINER)
    assert info.value.code == "merge_not_adjacent"

    # 1. út: az összevonás visszavonása (mindkét üzenet visszaáll).
    event_id = merged.review_event_ids[0]
    service.review_revert(case, ok1, expected_revision=2, event_id=event_id,
                          reason="mégis két külön buborék", examiner=EXAMINER)
    assert message(case, ok2)["review_status"] == "unreviewed"
    assert message(case, ok2)["merged_into_message_id"] is None
    assert {s[0] for s in message_source_ids(case.conn, ok1)} == {seeded.observation_ids[1]}

    # 2. út: újra összevonva, majd szétválasztás két azonos szövegű részre.
    service.review_merge(case, [ok1, ok2], expected_revisions=[3, 3], reason="r",
                         examiner=EXAMINER)
    split = service.review_split(case, ok1, parts=["OK", "OK"], expected_revision=4,
                                 part_sources=[[seeded.observation_ids[2]]],
                                 reason="két külön buborék a képkockán", examiner=EXAMINER)
    part = split.created_message_ids[0]
    assert message(case, part)["text_verified"] == "OK"
    assert message(case, part)["split_from_message_id"] == ok1
    assert [s[0] for s in message_source_ids(case.conn, part)] == [seeded.observation_ids[2]]
    # Idegen forrás nem adható a részhez.
    with pytest.raises(InputError):
        service.review_split(case, seeded.message_ids[3], parts=["a", "b"],
                             expected_revision=1, part_sources=[[seeded.observation_ids[0]]],
                             reason="r", examiner=EXAMINER)
    assert verify_chain(case.conn).ok


def test_exclude_and_revert(case: CaseHandle, seeded: Seeded) -> None:
    """Kizárás és visszavonás; ütköző visszavonás és eredetire állítás."""
    mid = seeded.message_ids[4]
    excluded = service.review_exclude(case, mid, expected_revision=1,
                                      reason="nem chatüzenet", examiner=EXAMINER)
    with pytest.raises(InputError) as info:
        service.review_update(case, mid, field_name="text", value="x", expected_revision=2,
                              reason="r", examiner=EXAMINER)
    assert info.value.code == "message_excluded"
    service.review_revert(case, mid, expected_revision=2, event_id=excluded.review_event_ids[0],
                          reason="tévesen zártam ki", examiner=EXAMINER)
    assert message(case, mid)["review_status"] == "unreviewed"

    first = service.review_update(case, mid, field_name="text", value="Köszönöm szépen!",
                                  expected_revision=3, reason="r", examiner=EXAMINER)
    service.review_update(case, mid, field_name="text", value="Köszönöm szépen!!",
                          expected_revision=4, reason="r", examiner=EXAMINER)
    with pytest.raises(InputError) as info:
        service.review_revert(case, mid, expected_revision=5,
                              event_id=first.review_event_ids[0], reason="r", examiner=EXAMINER)
    assert info.value.code == "revert_conflict"
    service.review_revert(case, mid, expected_revision=5, to_original=True,
                          reason="vissza a nyers állapotra", examiner=EXAMINER)
    row = message(case, mid)
    assert row["text_verified"] is None and row["review_status"] == "unreviewed"
    history = service.review_history(case, mid)
    assert [e["event_type"] for e in history] == ["exclude", "revert", "update", "update",
                                                  "revert"]
    assert all(e["revision_after"] == e["revision_before"] + 1 for e in history)  # type: ignore[operator]


def test_review_events_append_only(case: CaseHandle, seeded: Seeded) -> None:
    """A review esemény és a forráskapcsolat nem módosítható / nem törölhető."""
    service.review_exclude(case, seeded.message_ids[0], expected_revision=1, reason="r",
                           examiner=EXAMINER)
    with pytest.raises(sqlite3.IntegrityError):
        case.conn.execute("UPDATE review_events SET reason = 'más'")
    with pytest.raises(sqlite3.IntegrityError):
        case.conn.execute("DELETE FROM message_sources")


def test_old_reconstruction_is_read_only(case: CaseHandle, seeded: Seeded) -> None:
    """Új rekonstrukció után a régi üzenet nem módosítható (csak a munkaváltozat)."""
    rerun_reconstruction(case, seeded, TEXTS)
    with pytest.raises(InputError) as info:
        service.review_approve(case, seeded.message_ids[0], expected_revision=1,
                               examiner=EXAMINER)
    assert info.value.code == "message_not_current"


def test_corrections_survive_new_reconstruction(case: CaseHandle, seeded: Seeded) -> None:
    """Új OCR / rekonstrukció: a kézi javítás megmarad; eltérő nyers szövegnél ütközés."""
    m0, ok1, _, m3, m4 = seeded.message_ids
    service.review_update(case, m0, field_name="text", value="Szia, holnap találkozunk?",
                          expected_revision=1, reason="ékezet", examiner=EXAMINER)
    service.review_approve(case, m0, expected_revision=2, examiner=EXAMINER)
    service.review_approve(case, m3, expected_revision=1, examiner=EXAMINER)
    service.review_exclude(case, m4, expected_revision=1, reason="nem üzenet", examiner=EXAMINER)
    manual = service.review_add(case, seeded.conversation_id, text="Kézi üzenet", reason="r",
                                examiner=EXAMINER, after_message_id=ok1,
                                observation_id=seeded.observation_ids[1])

    # 1. Azonos nyers szöveg: minden döntés ütközés nélkül átkerül.
    _, new_ids, carry = rerun_reconstruction(case, seeded, TEXTS)
    assert carry.carried == 3 and carry.conflicts == 0 and carry.manual_copied == 1
    assert carry.unplaced == []
    assert message(case, new_ids[0])["text_verified"] == "Szia, holnap találkozunk?"
    assert message(case, new_ids[0])["review_status"] == "corrected"
    assert message(case, new_ids[3])["review_status"] == "verified"
    assert message(case, new_ids[4])["review_status"] == "excluded"
    assert message(case, new_ids[0])["carried_from_message_id"] == m0
    rows = service.list_messages(case)
    texts = [r["text"] for r in rows]
    assert texts.index("Kézi üzenet") == texts.index("OK") + 1
    copied = next(r for r in rows if r["text"] == "Kézi üzenet")
    assert copied["flags"] == ["carried_manual"]
    assert manual.created_message_ids[0] != copied["message_id"]

    # 2. Az új OCR mást olvas: a vizsgáló javítása megmarad, de review-ra kerül.
    changed = ["Szia, holnap talalkozunk!", *TEXTS[1:3], "Hozom a hutot", TEXTS[4]]
    _, newer, carry2 = rerun_reconstruction(case, seeded, changed)
    first = message(case, newer[0])
    assert first["text_verified"] == "Szia, holnap találkozunk?"
    assert first["review_status"] == "needs_review"
    assert "review_conflict" in json.loads(str(first["reconstruction_flags_json"]))
    # A jóváhagyott, de most eltérően olvasott üzenet sem marad ellenőrzött.
    assert message(case, newer[3])["review_status"] == "needs_review"
    assert carry2.conflicts == 2
    assert verify_chain(case.conn).ok


def test_fts_query_cannot_inject_operators(case: CaseHandle, seeded: Seeded) -> None:
    """FTS5 operátorok, idézőjel, oszlopszűrő: szövegként keresve, hiba nélkül."""
    assert build_match('a"b OR') == '"a""b" "OR"'
    for query in ['OR', '"', 'NEAR(OK', 'body:OK', 'OK*', '-OK', "hűtőt)"]:
        search_messages(case, query)
    assert [h["text"] for h in search_messages(case, "hűtőt")] == ["Hozom a hűtőt"]
    assert search_messages(case, "hutot") == []
    assert [h["text"] for h in search_messages(case, "hutot", folded=True)] == ["Hozom a hűtőt"]
    with pytest.raises(InputError):
        search_messages(case, "   ")
