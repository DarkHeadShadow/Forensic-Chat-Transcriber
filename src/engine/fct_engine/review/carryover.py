"""Kézi javítások átvitele új rekonstrukcióba (plan.md 15. szakasz).

Cél:
    „Az ismételt OCR futás ne írja felül a felhasználó korábbi javításait;
    konfliktust review sorban mutass.” Ha egy bizonyítékhoz új rekonstrukció
    készül (pl. másik OCR-motorral), a korábbi munkaváltozat review-döntései
    átkerülnek az új üzenetekre, és az új rekonstrukció lesz a munkaváltozat.

Párosítás:
    A régi és az új üzenet akkor felel meg egymásnak, ha a rekonstrukcióból
    származó (nem review által hozzáadott) forrás-observationjeik közt a
    legnagyobb az átfedés, és ez kölcsönös (az új üzenetnek is a régi a
    legjobb párja). Szöveg alapján NEM párosítunk (két „OK” külön marad).

Átvitel üzenetenként:
    - Javított mezők (szöveg, feladó, irány, idő, …): a vizsgáló értéke mindig
      átkerül. Ha az új rekonstrukció nyers értéke eltér attól, amit a vizsgáló
      annak idején javított (pl. az új OCR mást olvasott), ``review_conflict``
      jelzés és ``needs_review`` státusz – a vizsgáló dönt.
    - Jóváhagyás, olvashatatlan, kizárás: ütközés nélkül átkerül; ütközésnél
      ``needs_review``.
    - Szerkezeti döntés (összevonás, szétválasztás, átsorolás) nem játszható
      vissza automatikusan: ``review_structural_conflict`` jelzés.
    - Kézzel felvett vagy szétválasztással keletkezett üzenet: másolat az új
      szegmensbe, a régi szomszédja megfelelőjéhez igazítva; ``carried_manual``
      jelzés, ``needs_review``.
    - Ami nem helyezhető el (nincs megfelelő új üzenet), az auditban
      ``unplaced`` listán szerepel; a régi rekonstrukció üzenetei érintetlenül
      megmaradnak, így semmi nem vész el.

Korlátozások:
    Minden átvitel az új üzeneten ``update`` (illetve ``add``) review eseményt
    kap ``carried_from_message_id`` hivatkozással; az audit chat tartalmat nem
    tartalmaz.
"""

from __future__ import annotations

import json
import sqlite3
import uuid
from collections import Counter
from dataclasses import dataclass, field

from fct_engine.review.service import REVERTABLE_COLUMNS, original_values
from fct_engine.review.working_set import active_job, reindex_message, set_active
from fct_engine.storage import audit

#: Az átvitt, mezőszintű oszlopok (a státuszt és a szerkezetet külön kezeljük).
FIELD_COLUMNS = tuple(sorted(c for c in REVERTABLE_COLUMNS
                             if c not in ("review_status", "merged_into_message_id")))

#: Az átvihető végleges vizsgálói státuszok.
DECISION_STATUSES = frozenset({"verified", "corrected", "unreadable", "excluded"})


@dataclass
class CarryResult:
    """Az átvitel összesítése (a ``process`` kimenetébe és az auditba)."""

    previous_job_id: str | None = None
    carried: int = 0
    conflicts: int = 0
    structural_conflicts: int = 0
    manual_copied: int = 0
    unplaced: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, object]:
        """JSON-szerializálható alak."""
        return {"previous_job_id": self.previous_job_id, "carried": self.carried,
                "conflicts": self.conflicts, "structural_conflicts": self.structural_conflicts,
                "manual_copied": self.manual_copied, "unplaced": list(self.unplaced)}


def _job_messages(conn: sqlite3.Connection, job_id: str) -> list[sqlite3.Row]:
    """Egy rekonstrukció üzenetei szegmens- és sorrend szerint."""
    return list(conn.execute(
        "SELECT m.*, c.segment_index FROM messages m JOIN conversations c "
        "ON c.conversation_id = m.conversation_id WHERE c.job_id = ? "
        "ORDER BY c.segment_index, m.order_index", (job_id,)))


def _origin_sources(conn: sqlite3.Connection, message_id: str) -> set[str]:
    """A rekonstrukcióból származó (nem review által hozzáadott) források."""
    return {r[0] for r in conn.execute(
        "SELECT observation_id FROM message_sources WHERE message_id = ? "
        "AND added_by_event_id IS NULL", (message_id,))}


def _pair(conn: sqlite3.Connection, old: list[sqlite3.Row],
          new: list[sqlite3.Row]) -> dict[str, str]:
    """Kölcsönösen legjobb forrás-átfedés szerinti párosítás (régi → új)."""
    owner: dict[str, str] = {}
    for row in new:
        for obs in _origin_sources(conn, row["message_id"]):
            owner[obs] = row["message_id"]
    best_new: dict[str, str] = {}
    scores: dict[tuple[str, str], int] = {}
    for row in old:
        if row["origin"] != "reconstructed":
            continue
        counts = Counter(owner[o] for o in _origin_sources(conn, row["message_id"])
                         if o in owner)
        if not counts:
            continue
        top = counts.most_common()
        # Holtverseny: nem dönthető el egyértelműen → nincs párosítás.
        if len(top) > 1 and top[0][1] == top[1][1]:
            continue
        best_new[row["message_id"]] = top[0][0]
        scores[(row["message_id"], top[0][0])] = top[0][1]
    best_old: dict[str, tuple[str, int]] = {}
    for (old_id, new_id), score in scores.items():
        current = best_old.get(new_id)
        if current is None or score > current[1]:
            best_old[new_id] = (old_id, score)
        elif score == current[1]:
            best_old[new_id] = ("", score)  # holtverseny az új oldalon
    return {old_id: new_id for old_id, new_id in best_new.items()
            if best_old.get(new_id, ("", 0))[0] == old_id}


def _has_review(conn: sqlite3.Connection, message_id: str) -> bool:
    """Volt-e vizsgálói döntés az üzeneten."""
    return conn.execute("SELECT 1 FROM review_events WHERE message_id = ? LIMIT 1",
                        (message_id,)).fetchone() is not None


def _insert_event(conn: sqlite3.Connection, message_id: str, event_type: str, field_name: str,
                  old: dict[str, object] | None, new: dict[str, object], reason: str,
                  examiner: str, now: str, revision_before: int) -> str:
    """Átviteli review esemény (append-only)."""
    event_id = str(uuid.uuid4())
    conn.execute(
        "INSERT INTO review_events (review_event_id, message_id, event_type, field, "
        "old_value_json, new_value_json, reason, examiner, created_utc, revision_before, "
        "revision_after) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (event_id, message_id, event_type, field_name,
         json.dumps(old, ensure_ascii=False) if old is not None else None,
         json.dumps(new, ensure_ascii=False), reason, examiner, now, revision_before,
         revision_before + 1))
    return event_id


def _carry_one(conn: sqlite3.Connection, old: sqlite3.Row, new: sqlite3.Row, examiner: str,
               now: str, result: CarryResult) -> None:
    """Egy párosított üzenet review-döntéseinek átvitele."""
    originals = original_values(conn, old["message_id"])
    changes: dict[str, object] = {}
    conflict = False
    for column in FIELD_COLUMNS:
        if column == "text_verified":
            if old["text_verified"] is None:
                continue
            changes[column] = old["text_verified"]
            conflict |= new["text_candidate"] != old["text_candidate"]
            continue
        if column not in originals or old[column] == originals[column]:
            continue
        changes[column] = old[column]
        # A vizsgáló az akkori nyers értéket javította; ha az új nyers érték
        # más, a javítás alapja megváltozott → ütközés.
        conflict |= new[column] != originals[column]
    structural = old["merged_into_message_id"] is not None or conn.execute(
        "SELECT 1 FROM review_events WHERE message_id = ? AND event_type IN "
        "('merge', 'split', 'reorder') LIMIT 1", (old["message_id"],)).fetchone() is not None
    # A jóváhagyás az akkori OCR-szövegre vonatkozott; ha az új más, ütközés.
    if old["review_status"] in ("verified", "corrected") \
            and new["text_candidate"] != old["text_candidate"]:
        conflict = True
    if conflict or structural:
        status = "needs_review"
    elif old["review_status"] in DECISION_STATUSES:
        status = str(old["review_status"])
    elif changes or old["review_status"] == "needs_review":
        status = "needs_review"
    else:
        status = str(new["review_status"])
    flags = set(json.loads(new["reconstruction_flags_json"] or "[]"))
    if conflict:
        flags.add("review_conflict")
        result.conflicts += 1
    if structural:
        flags.add("review_structural_conflict")
        result.structural_conflicts += 1
    changes["review_status"] = status
    old_values = {col: new[col] for col in changes}
    conn.execute(
        f"UPDATE messages SET {', '.join(f'{c} = ?' for c in changes)}, "  # noqa: S608
        "reconstruction_flags_json = ?, carried_from_message_id = ?, revision = revision + 1, "
        "updated_utc = ? WHERE message_id = ?",
        (*changes.values(), json.dumps(sorted(flags)), old["message_id"], now,
         new["message_id"]))
    _insert_event(conn, new["message_id"], "update", "carry_over", old_values,
                  {**changes, "carried_from_message_id": old["message_id"],
                   "conflict": conflict, "structural_conflict": structural},
                  f"Átvitel a korábbi rekonstrukcióból ({old['message_id']}).", examiner, now,
                  int(new["revision"]))
    reindex_message(conn, new["message_id"])
    result.carried += 1


def _copy_manual(conn: sqlite3.Connection, old: sqlite3.Row, old_rows: list[sqlite3.Row],
                 mapping: dict[str, str], examiner: str, now: str,
                 result: CarryResult) -> None:
    """Kézzel felvett / szétválasztott üzenet másolása az új munkaváltozatba."""
    same_segment = [r for r in old_rows if r["conversation_id"] == old["conversation_id"]]
    position = same_segment.index(next(r for r in same_segment
                                       if r["message_id"] == old["message_id"]))
    anchor: tuple[str, int] | None = None  # (új üzenet, +1 = utána / 0 = elé)
    for r in reversed(same_segment[:position]):
        if r["message_id"] in mapping:
            anchor = (mapping[r["message_id"]], 1)
            break
    if anchor is None:
        for r in same_segment[position + 1:]:
            if r["message_id"] in mapping:
                anchor = (mapping[r["message_id"]], 0)
                break
    if anchor is None:
        result.unplaced.append(str(old["message_id"]))
        return
    target = conn.execute("SELECT conversation_id, job_id FROM messages WHERE message_id = ?",
                          (anchor[0],)).fetchone()
    order = [r[0] for r in conn.execute(
        "SELECT message_id FROM messages WHERE conversation_id = ? "
        "ORDER BY order_index, created_utc, message_id", (target["conversation_id"],))]
    new_id = str(uuid.uuid4())
    conn.execute(
        "INSERT INTO messages (message_id, conversation_id, order_index, direction, "
        "sender_label, text_candidate, text_verified, review_status, is_partial, timestamp_raw, "
        "timestamp_normalized, timestamp_status, attachment_note, origin, revision, created_utc, "
        "updated_utc, job_id, reconstruction_flags_json, split_from_message_id, "
        "carried_from_message_id) VALUES (?, ?, 0, ?, ?, NULL, ?, 'needs_review', ?, ?, ?, ?, ?, "
        "'manual', 1, ?, ?, ?, ?, ?, ?)",
        (new_id, target["conversation_id"], old["direction"], old["sender_label"],
         old["text_verified"], old["is_partial"], old["timestamp_raw"],
         old["timestamp_normalized"], old["timestamp_status"], old["attachment_note"], now, now,
         target["job_id"], json.dumps(["carried_manual"]),
         mapping.get(str(old["split_from_message_id"])) if old["split_from_message_id"] else None,
         old["message_id"]))
    event_id = _insert_event(conn, new_id, "add", "carry_over", None,
                             {"text_verified": old["text_verified"],
                              "carried_from_message_id": old["message_id"]},
                             f"Kézi üzenet átvitele a korábbi rekonstrukcióból "
                             f"({old['message_id']}).", examiner, now, 0)
    for src in conn.execute("SELECT observation_id, role FROM message_sources "
                            "WHERE message_id = ?", (old["message_id"],)).fetchall():
        conn.execute("INSERT INTO message_sources (message_id, observation_id, role, "
                     "created_utc, added_by_event_id) VALUES (?, ?, ?, ?, ?)",
                     (new_id, src["observation_id"], src["role"], now, event_id))
    order.insert(order.index(anchor[0]) + anchor[1], new_id)
    for i, mid in enumerate(order):
        conn.execute("UPDATE messages SET order_index = ? WHERE message_id = ?", (i, mid))
    reindex_message(conn, new_id)
    mapping[str(old["message_id"])] = new_id
    result.manual_copied += 1


def carry_over_and_activate(conn: sqlite3.Connection, evidence_id: str, new_job_id: str,
                            examiner: str, now: str) -> CarryResult:
    """A korábbi munkaváltozat döntéseinek átvitele, majd az új aktiválása.

    A hívó (rekonstrukciós feladat) nyitott tranzakciójában fut, így az új
    üzenetek, az átvitel és az aktiválás együtt rögzül vagy egyik sem.

    Args:
        conn: Írható kapcsolat, nyitott tranzakcióval.
        evidence_id: A bizonyíték.
        new_job_id: Az új rekonstrukciós feladat.
        examiner: A feldolgozást indító vizsgáló (az átviteli események szereplője).
        now: UTC időbélyeg.

    Returns:
        Az átvitel összesítése.
    """
    result = CarryResult(previous_job_id=active_job(conn, evidence_id))
    if result.previous_job_id is not None and result.previous_job_id != new_job_id:
        old_rows = _job_messages(conn, result.previous_job_id)
        new_rows = {r["message_id"]: r for r in _job_messages(conn, new_job_id)}
        mapping = _pair(conn, old_rows, list(new_rows.values()))
        for old in old_rows:
            if not _has_review(conn, old["message_id"]):
                continue
            if old["origin"] == "manual":
                continue  # a párosított üzenetek után másoljuk (a szomszédjuk kell)
            if old["message_id"] in mapping:
                _carry_one(conn, old, new_rows[mapping[old["message_id"]]], examiner, now,
                           result)
            else:
                result.unplaced.append(str(old["message_id"]))
        for old in old_rows:
            if old["origin"] == "manual" and old["review_status"] != "excluded":
                _copy_manual(conn, old, old_rows, mapping, examiner, now, result)
    set_active(conn, evidence_id, new_job_id, now)
    audit.append_event(conn, actor=examiner, action="reconstruction_activated",
                       object_id=new_job_id,
                       details={"evidence_id": evidence_id, **result.to_dict()})
    return result
