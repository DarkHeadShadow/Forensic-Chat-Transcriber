"""Kézi review műveleti API (plan.md 15. szakasz, M6).

Cél:
    A felismerési hibák AI nélküli, forenzikailag nyomon követhető javítása:
    ``update``, ``approve``, ``add``, ``merge``, ``split``, ``reorder``,
    ``exclude``, ``revert``, ``history`` (a CLI és az M7 IPC ugyanezt hívja; a
    GUI közvetlenül nem ír SQL-t).

Közös szabályok (minden módosító műveletre):
    - **Optimistic concurrency:** a hívó megadja az általa látott revíziót
      (``expected_revision``); eltérés esetén ``stale_revision`` hiba, és
      semmi nem változik (más vizsgáló javítását nem írjuk felül).
    - **Egy tranzakció:** a megjelenített állapot (``messages``), a review
      esemény (``review_events``, append-only), az FTS index és az audit
      esemény együtt rögzül, vagy egyik sem (megszakításnál visszagörgetés).
    - **Egy esemény üzenetenként:** minden érintett üzenet pontosan egy
      eseményt kap, és a revíziója pontosan eggyel nő.
    - Az esemény ``old_value_json`` / ``new_value_json`` mezője az érintett
      oszlopok előző és új értékét tartalmazza (oszlopnév → érték). Ebből
      állítható vissza bármely változás (``revert``).
    - **Semmi nem törlődik:** nyers observation, OCR-kísérlet, forráskapcsolat
      nem törölhető; az összevont üzenet ``excluded`` státuszt és hivatkozást
      kap. A nyers OCR-szöveg (``text_candidate``) soha nem változik; a
      javított szöveg a ``text_verified`` mezőbe kerül.
    - Az audit eseménybe chat tartalom nem kerül (csak azonosítók, mezőnevek,
      revíziók); az értékeket a review esemény tárolja.

Státuszok (docs/REVIEW.md):
    ``unreviewed`` / ``needs_review`` → mentett javítás után ``needs_review``
    (mentés ≠ jóváhagyás) → ``approve`` után ``verified`` (változtatás nélkül)
    vagy ``corrected`` (javítással). ``unreadable`` és ``excluded`` külön
    vizsgálói döntés. Mentett, de nem jóváhagyott javítás soha nem ``verified``.

Korlátozások:
    - Az ``add``, ``split`` és ``reorder`` nem vonható vissza ``revert``-tel;
      az inverz művelet a megoldás (a téves szétválasztás összevonással, a
      téves felvétel kizárással, az átsorolás újabb átsorolással). Így a
      visszavonás is teljes, auditált eseménylánc marad. Az összevonás
      (``merge``) visszavonható: mindkét érintett üzenet egy-egy ``revert``
      eseményt kap.
    - Az átsorolás és a beszúrás a szegmens többi üzenetének ``order_index``
      értékét is újraszámozza; ez nem tartalmi változás, ezért azok revíziója
      nem nő (az eseményben rögzül).
"""

from __future__ import annotations

import json
import re
import sqlite3
import uuid
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import cast

from fct_engine.errors import InputError
from fct_engine.review.working_set import (
    APPROVED_STATUSES,
    CURRENT_FROM,
    load_current_message,
    message_source_ids,
    reindex_message,
)
from fct_engine.storage import audit, db
from fct_engine.storage.case import CaseHandle
from fct_engine.timestamps import utc_now_iso
from fct_engine.video.frame_store import crop, read_verified_png, validate_bbox, write_png

#: Javítható mezők: CLI/IPC mezőnév → adatbázis-oszlop.
UPDATABLE_FIELDS: dict[str, str] = {
    "text": "text_verified",
    "sender_label": "sender_label",
    "direction": "direction",
    "timestamp_raw": "timestamp_raw",
    "timestamp_normalized": "timestamp_normalized",
    "timestamp_status": "timestamp_status",
    "is_partial": "is_partial",
    "attachment_note": "attachment_note",
    "status": "review_status",
}

#: Az ``update`` művelettel beállítható státuszok (a többinek saját művelete van).
SETTABLE_STATUSES = frozenset({"needs_review", "unreadable"})

#: A visszaállítható oszlopok (a ``revert`` csak ezeket érinti).
REVERTABLE_COLUMNS = frozenset({*UPDATABLE_FIELDS.values(), "merged_into_message_id"})

#: Visszavonható eseménytípusok (a többi szerkezeti – lásd a modul leírását).
REVERTABLE_EVENTS = frozenset({"update", "approve", "exclude", "revert", "merge"})

#: Normalizált időbélyeg: időzóna nélkül (az nem látható – plan.md 5. szakasz).
NORMALIZED_TS_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2})?$")

#: A kézzel kijelölt forrás (kivágás) layout-jelölése.
MANUAL_LAYOUT = ("manual", "review/1")

#: Kézzel kijelölt kivágások helye az ügymappán belül.
MANUAL_CROPS_DIR = "derived/crops/manual"


@dataclass(frozen=True)
class ReviewResult:
    """Egy review-művelet eredménye (CLI/IPC kimenet).

    Attributes:
        operation: A művelet neve.
        revisions: Az érintett üzenetek új revíziója (message_id → revízió).
        review_event_ids: A létrehozott review események azonosítói.
        created_message_ids: Új üzenetek (``add``, ``split``).
    """

    operation: str
    revisions: dict[str, int]
    review_event_ids: list[str]
    created_message_ids: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, object]:
        """JSON-szerializálható alak."""
        return {"schema": "fct.review_result/1", "operation": self.operation,
                "revisions": self.revisions, "review_event_ids": self.review_event_ids,
                "created_message_ids": self.created_message_ids}


# =============================================================================
# Belső segédfüggvények
# =============================================================================


def _require_reason(reason: str | None, operation: str) -> str:
    """Az indok kötelező (plan.md 15.: eredeti és új érték, indok)."""
    if reason is None or not reason.strip():
        raise InputError("reason_required", "A művelethez indoklás szükséges.",
                         {"operation": operation})
    return reason.strip()


def _check_revision(row: sqlite3.Row, expected: int) -> None:
    """Optimistic concurrency: a látott revízió egyezik-e a tárolttal."""
    if int(row["revision"]) != int(expected):
        raise InputError(
            "stale_revision",
            "Az üzenetet időközben módosították (elavult revízió); töltse újra.",
            {"message_id": row["message_id"], "expected_revision": int(expected),
             "current_revision": int(row["revision"])})


def _not_excluded(row: sqlite3.Row) -> None:
    """Kizárt üzenet tartalma nem javítható (előbb vissza kell vonni a kizárást)."""
    if row["review_status"] == "excluded":
        raise InputError("message_excluded",
                         "A kizárt üzenet nem módosítható; előbb vonja vissza a kizárást.",
                         {"message_id": row["message_id"]})


def _apply(conn: sqlite3.Connection, row: sqlite3.Row, changes: dict[str, object],
           now: str) -> int:
    """Oszlopváltozások írása, revízió +1, az elvárt revízió SQL-szintű őrzésével.

    Returns:
        Az új revízió.
    """
    columns = ", ".join(f"{col} = ?" for col in changes)
    sets = f"{columns}, " if columns else ""
    cursor = conn.execute(
        f"UPDATE messages SET {sets}revision = revision + 1, updated_utc = ? "  # noqa: S608
        "WHERE message_id = ? AND revision = ?",
        (*changes.values(), now, row["message_id"], row["revision"]))
    if cursor.rowcount != 1:
        # A tranzakción belül nem fordulhat elő (BEGIN IMMEDIATE), de az
        # őrfeltétel a tárolási rétegben is érvényesül.
        raise InputError("stale_revision", "Elavult revízió.", {"message_id": row["message_id"]})
    return int(row["revision"]) + 1


def _event(conn: sqlite3.Connection, *, message_id: str, event_type: str, field_name: str | None,
           old: dict[str, object] | None, new: dict[str, object] | None, reason: str | None,
           examiner: str, now: str, revision_before: int,
           source_observation_id: str | None = None) -> str:
    """Review esemény rögzítése (append-only)."""
    event_id = str(uuid.uuid4())
    frame_id = None
    if source_observation_id is not None:
        obs = conn.execute("SELECT frame_id FROM observations WHERE observation_id = ?",
                           (source_observation_id,)).fetchone()
        if obs is None:
            raise InputError("observation_not_found", "Nincs ilyen forrás-observation.",
                             {"observation_id": source_observation_id})
        frame_id = obs["frame_id"]
    conn.execute(
        "INSERT INTO review_events (review_event_id, message_id, event_type, field, "
        "old_value_json, new_value_json, reason, examiner, created_utc, source_frame_id, "
        "source_observation_id, revision_before, revision_after) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (event_id, message_id, event_type, field_name,
         json.dumps(old, ensure_ascii=False) if old is not None else None,
         json.dumps(new, ensure_ascii=False) if new is not None else None,
         reason, examiner, now, frame_id, source_observation_id, revision_before,
         revision_before + 1))
    return event_id


def _audit(conn: sqlite3.Connection, examiner: str, operation: str, message_id: str,
           event_ids: Sequence[str], revisions: dict[str, int],
           extra: dict[str, object] | None = None) -> None:
    """Audit esemény chat tartalom nélkül."""
    details: dict[str, object] = {"operation": operation, "review_event_ids": list(event_ids),
                                  "revisions": revisions}
    details.update(extra or {})
    audit.append_event(conn, actor=examiner, action=f"review_{operation}",
                       object_id=message_id, details=details)


def _parse_value(field_name: str, value: str | None, unknown: bool) -> object:
    """A CLI/IPC szöveges értékének érvényesítése és típusra alakítása.

    Args:
        field_name: A javítandó mező (``UPDATABLE_FIELDS`` kulcsa).
        value: Az új érték szövegként.
        unknown: Igaz, ha a vizsgáló az adatot ismeretlennek jelöli.

    Returns:
        Az oszlopba írandó érték.

    Raises:
        InputError: Érvénytelen mező vagy érték.
    """
    if field_name not in UPDATABLE_FIELDS:
        raise InputError("field_not_updatable", "Ez a mező nem javítható.",
                         {"field": field_name, "allowed": sorted(UPDATABLE_FIELDS)})
    if unknown:
        # Ismeretlen: a nem igazolható adat jelölése (plan.md 15.).
        if field_name == "direction":
            return "unknown"
        if field_name == "timestamp_status":
            return "unknown"
        if field_name in ("text", "status", "is_partial"):
            raise InputError("unknown_not_allowed",
                             "Ez a mező nem jelölhető ismeretlennek (szövegnél: unreadable).",
                             {"field": field_name})
        return None
    if value is None:
        raise InputError("value_required", "Hiányzó érték.", {"field": field_name})
    if field_name == "text":
        if not value.strip():
            raise InputError("empty_text",
                             "Üres szöveg nem menthető; olvashatatlannál a status mezőt "
                             "állítsa unreadable értékre.", {"field": field_name})
        return value
    if field_name == "direction":
        if value not in ("incoming", "outgoing", "unknown"):
            raise InputError("invalid_value", "Érvénytelen irány.", {"field": field_name})
        return value
    if field_name == "timestamp_status":
        if value not in ("observed", "inferred", "unknown"):
            raise InputError("invalid_value", "Érvénytelen időbélyeg-állapot.",
                             {"field": field_name})
        return value
    if field_name == "timestamp_normalized":
        if not NORMALIZED_TS_RE.match(value):
            raise InputError("invalid_value",
                             "A normalizált idő alakja ÉÉÉÉ-HH-NNTóó:pp[:mm], időzóna nélkül.",
                             {"field": field_name})
        return value
    if field_name == "is_partial":
        lowered = value.strip().lower()
        if lowered not in ("0", "1", "true", "false"):
            raise InputError("invalid_value", "Az is_partial értéke 0/1.", {"field": field_name})
        return 1 if lowered in ("1", "true") else 0
    if field_name == "status":
        if value not in SETTABLE_STATUSES:
            raise InputError("invalid_value",
                             "Itt csak needs_review vagy unreadable állítható; a jóváhagyás "
                             "és a kizárás külön művelet.", {"field": field_name})
        return value
    return value


def original_values(conn: sqlite3.Connection, message_id: str) -> dict[str, object]:
    """Az oszlopok eredeti értéke: az első, az oszlopot érintő esemény előző értéke."""
    originals: dict[str, object] = {}
    for row in conn.execute("SELECT old_value_json FROM review_events WHERE message_id = ? "
                            "ORDER BY revision_before", (message_id,)):
        old = json.loads(row[0]) if row[0] else {}
        for column, value in old.items():
            if column in REVERTABLE_COLUMNS and column not in originals:
                originals[column] = value
    return originals


def _has_corrections(conn: sqlite3.Connection, row: sqlite3.Row) -> bool:
    """Tér-e el az üzenet a rekonstrukció eredményétől (→ ``corrected``)."""
    if row["origin"] == "manual" or row["text_verified"] is not None:
        return True
    if row["merged_into_message_id"] is not None or row["split_from_message_id"] is not None:
        return True
    structural = conn.execute(
        "SELECT COUNT(*) FROM review_events WHERE message_id = ? AND event_type IN "
        "('merge', 'split', 'add', 'reorder')", (row["message_id"],)).fetchone()[0]
    if structural:
        return True
    originals = original_values(conn, row["message_id"])
    return any(column != "review_status" and row[column] != value
               for column, value in originals.items())


def _base_status(row: sqlite3.Row) -> str:
    """A review nélküli kiinduló státusz (a rekonstrukció jelzései alapján)."""
    flags = json.loads(row["reconstruction_flags_json"] or "[]")
    return "needs_review" if flags or row["origin"] == "manual" else "unreviewed"


def _segment_messages(conn: sqlite3.Connection, conversation_id: str) -> list[str]:
    """A szegmens üzenetei a jelenlegi sorrendben."""
    return [r[0] for r in conn.execute(
        "SELECT message_id FROM messages WHERE conversation_id = ? "
        "ORDER BY order_index, created_utc, message_id", (conversation_id,))]


def _renumber(conn: sqlite3.Connection, order: list[str]) -> None:
    """A szegmens ``order_index`` értékeinek folytonos újraszámozása (0..n-1)."""
    for index, message_id in enumerate(order):
        conn.execute("UPDATE messages SET order_index = ? WHERE message_id = ?",
                     (index, message_id))


def _current_text(row: sqlite3.Row) -> str | None:
    """A munkaváltozat szövege: javított, ennek hiányában OCR."""
    value = row["text_verified"] if row["text_verified"] is not None else row["text_candidate"]
    return str(value) if value is not None else None


# =============================================================================
# Műveletek
# =============================================================================


def review_update(case: CaseHandle, message_id: str, *, field_name: str, value: str | None,
                  expected_revision: int, reason: str | None, examiner: str,
                  unknown: bool = False, source_observation_id: str | None = None
                  ) -> ReviewResult:
    """Egy mező javítása (mentés; NEM jóváhagyás).

    Args:
        case: A megnyitott ügy.
        message_id: Az üzenet.
        field_name: A mező (``UPDATABLE_FIELDS`` kulcsa).
        value: Az új érték szövegként (``unknown`` esetén figyelmen kívül marad).
        expected_revision: A vizsgáló által látott revízió.
        reason: Indoklás (kötelező).
        examiner: Vizsgálóazonosító.
        unknown: A nem igazolható adat ismeretlennek jelölése.
        source_observation_id: Forrás-megfigyelés, amelyre a javítás épül. A
            normalizált időnél kötelező (plan.md 15.: csak indokolt forrás alapján).

    Returns:
        Az eredmény (új revízió, esemény).

    Raises:
        InputError: Érvénytelen mező/érték, hiányzó indok, elavult revízió,
            kizárt vagy nem munkaváltozatbeli üzenet.
    """
    reason = _require_reason(reason, "update")
    new_value = _parse_value(field_name, value, unknown)
    if field_name == "timestamp_normalized" and new_value is not None \
            and source_observation_id is None:
        raise InputError("source_required",
                         "A normalizált idő csak forrás-observation megadásával javítható.",
                         {"field": field_name})
    with db.transaction(case.conn):
        revision, event_id = update_in_transaction(
            case.conn, message_id, field_name=field_name, new_value=new_value,
            expected_revision=expected_revision, reason=reason, examiner=examiner,
            source_observation_id=source_observation_id)
    return ReviewResult("update", {message_id: revision}, [event_id])


def update_in_transaction(conn: sqlite3.Connection, message_id: str, *, field_name: str,
                          new_value: object, expected_revision: int, reason: str,
                          examiner: str, source_observation_id: str | None = None,
                          audit_extra: dict[str, object] | None = None) -> tuple[int, str]:
    """A ``review_update`` lényegi része egy MÁR MEGNYITOTT tranzakción belül.

    Külön függvény, mert az M10 AI-javaslat elfogadása ugyanebben a
    tranzakcióban rögzíti a döntését: a javítás és a döntés vagy együtt
    jön létre, vagy egyik sem.

    Args:
        conn: Az ügy kapcsolata, nyitott írási tranzakcióban.
        message_id: Az üzenet.
        field_name: A mező (``UPDATABLE_FIELDS`` kulcsa).
        new_value: A már érvényesített, típusra alakított érték.
        expected_revision: A vizsgáló által látott revízió.
        reason: Az (érvényesített) indoklás.
        examiner: Vizsgálóazonosító.
        source_observation_id: A javítás forrása (opcionális).
        audit_extra: Az audit esemény további (chat tartalom nélküli) mezői.

    Returns:
        Az új revízió és a review esemény azonosítója.
    """
    column = UPDATABLE_FIELDS[field_name]
    now = utc_now_iso()
    row = load_current_message(conn, message_id)
    _check_revision(row, expected_revision)
    _not_excluded(row)
    if source_observation_id is not None:
        _require_source_of_evidence(conn, source_observation_id, row["evidence_id"])
    changes: dict[str, object] = {column: new_value}
    if field_name == "text" and new_value == row["text_candidate"] \
            and row["text_verified"] is None:
        raise InputError("no_change", "Az új szöveg megegyezik az OCR-szöveggel.",
                         {"field": field_name})
    if row[column] == new_value:
        raise InputError("no_change", "Az érték nem változott.", {"field": field_name})
    if field_name != "status":
        # Mentett javítás: ellenőrizendő, amíg jóvá nem hagyják.
        changes["review_status"] = "needs_review"
    old = {col: row[col] for col in changes}
    revision = _apply(conn, row, changes, now)
    event_id = _event(conn, message_id=message_id, event_type="update",
                      field_name=field_name, old=old, new=changes, reason=reason,
                      examiner=examiner, now=now, revision_before=int(row["revision"]),
                      source_observation_id=source_observation_id)
    reindex_message(conn, message_id)
    _audit(conn, examiner, "update", message_id, [event_id], {message_id: revision},
           {"field": field_name, **(audit_extra or {})})
    return revision, event_id


def review_approve(case: CaseHandle, message_id: str, *, expected_revision: int,
                   examiner: str, reason: str | None = None) -> ReviewResult:
    """Jóváhagyás: ``verified`` (változtatás nélkül) vagy ``corrected`` (javítással).

    Raises:
        InputError: Elavult revízió; kizárt vagy olvashatatlan üzenet
            (``approve_not_applicable``); már jóváhagyott üzenet (``no_change``).
    """
    now = utc_now_iso()
    with db.transaction(case.conn):
        row = load_current_message(case.conn, message_id)
        _check_revision(row, expected_revision)
        if row["review_status"] in ("excluded", "unreadable"):
            raise InputError("approve_not_applicable",
                             "Kizárt vagy olvashatatlan üzenet nem hagyható jóvá.",
                             {"message_id": message_id, "status": row["review_status"]})
        status = "corrected" if _has_corrections(case.conn, row) else "verified"
        if row["review_status"] == status:
            raise InputError("no_change", "Az üzenet már jóvá van hagyva.",
                             {"message_id": message_id})
        changes: dict[str, object] = {"review_status": status}
        revision = _apply(case.conn, row, changes, now)
        event_id = _event(case.conn, message_id=message_id, event_type="approve",
                          field_name="review_status",
                          old={"review_status": row["review_status"]}, new=changes,
                          reason=reason.strip() if reason else None, examiner=examiner,
                          now=now, revision_before=int(row["revision"]))
        reindex_message(case.conn, message_id)
        _audit(case.conn, examiner, "approve", message_id, [event_id], {message_id: revision},
               {"status": status})
    return ReviewResult("approve", {message_id: revision}, [event_id])


def review_exclude(case: CaseHandle, message_id: str, *, expected_revision: int,
                   reason: str | None, examiner: str) -> ReviewResult:
    """Téves felismerés kizárása (nem törlés: az üzenet és forrásai megmaradnak)."""
    reason = _require_reason(reason, "exclude")
    now = utc_now_iso()
    with db.transaction(case.conn):
        row = load_current_message(case.conn, message_id)
        _check_revision(row, expected_revision)
        if row["review_status"] == "excluded":
            raise InputError("no_change", "Az üzenet már ki van zárva.",
                             {"message_id": message_id})
        changes: dict[str, object] = {"review_status": "excluded"}
        revision = _apply(case.conn, row, changes, now)
        event_id = _event(case.conn, message_id=message_id, event_type="exclude",
                          field_name="review_status",
                          old={"review_status": row["review_status"]}, new=changes,
                          reason=reason, examiner=examiner, now=now,
                          revision_before=int(row["revision"]))
        reindex_message(case.conn, message_id)
        _audit(case.conn, examiner, "exclude", message_id, [event_id], {message_id: revision})
    return ReviewResult("exclude", {message_id: revision}, [event_id])


def _event_changes(row: sqlite3.Row, event: sqlite3.Row) -> dict[str, object]:
    """Egy esemény visszavonásához szükséges oszlopváltozások (ütközés-ellenőrzéssel).

    Raises:
        InputError: ``revert_conflict``, ha az esemény óta a mezők ismét változtak
            (a visszavonás felülírná a későbbi javítást).
    """
    before = json.loads(event["old_value_json"] or "{}")
    after = json.loads(event["new_value_json"] or "{}")
    columns = [col for col in after if col in REVERTABLE_COLUMNS]
    drift = [col for col in columns if row[col] != after[col]]
    if drift:
        raise InputError("revert_conflict",
                         "Az esemény óta a mező ismét változott; a visszavonás felülírná a "
                         "későbbi javítást.",
                         {"review_event_id": event["review_event_id"], "fields": drift,
                          "message_id": row["message_id"]})
    changes = {col: before.get(col) for col in columns}
    if "text_verified" in changes and "review_status" not in changes:
        # A szöveg visszaállítása után a korábbi jóváhagyás nem érvényes.
        changes["review_status"] = "needs_review"
    return changes


def _merge_partner(conn: sqlite3.Connection, event: sqlite3.Row) -> tuple[str, sqlite3.Row]:
    """Egy összevonási esemény párja: (a másik üzenet, annak összevonási eseménye)."""
    after = json.loads(event["new_value_json"] or "{}")
    if event["field"] == "merge":
        partner = str(after.get("absorbed_message_id"))
        wanted = "merged_into"
    else:
        partner = str(after.get("merged_into_message_id"))
        wanted = "merge"
    for candidate in conn.execute(
            "SELECT * FROM review_events WHERE message_id = ? AND event_type = 'merge' "
            "AND field = ? ORDER BY revision_before DESC", (partner, wanted)).fetchall():
        data = json.loads(candidate["new_value_json"] or "{}")
        if event["message_id"] in (data.get("absorbed_message_id"),
                                   data.get("merged_into_message_id")):
            return partner, candidate
    raise InputError("merge_partner_missing", "Az összevonás párja nem található.",
                     {"review_event_id": event["review_event_id"]})


def review_revert(case: CaseHandle, message_id: str, *, expected_revision: int,
                  reason: str | None, examiner: str, event_id: str | None = None,
                  to_original: bool = False) -> ReviewResult:
    """Visszavonás új eseményként: egy adott esemény, vagy minden az eredetire.

    Args:
        case: A megnyitott ügy.
        message_id: Az üzenet.
        expected_revision: A látott revízió.
        reason: Indoklás (kötelező).
        examiner: Vizsgálóazonosító.
        event_id: A visszavonandó esemény (``update``, ``approve``, ``exclude``,
            ``revert``, ``merge``). Csak akkor vonható vissza, ha az érintett
            mezők még az esemény utáni értéken állnak (különben ``revert_conflict``).
            Összevonásnál a pár mindkét tagja visszaáll (két ``revert`` esemény).
        to_original: Minden javítható mező vissza a rekonstrukció eredményére;
            a javított szöveg törlődik, a státusz a kiinduló állapot lesz.
            Összevonásban érintett üzenetnél nem használható (előbb az
            összevonást kell visszavonni).

    Raises:
        InputError: Hiányzó/kettős választás, ismeretlen vagy szerkezeti esemény,
            ütközés, elavult revízió.
    """
    reason = _require_reason(reason, "revert")
    if (event_id is None) == (not to_original):
        raise InputError("revert_target_required",
                         "Adja meg a visszavonandó eseményt, vagy az eredetire állítást.")
    now = utc_now_iso()
    revisions: dict[str, int] = {}
    events: list[str] = []
    with db.transaction(case.conn):
        row = load_current_message(case.conn, message_id)
        _check_revision(row, expected_revision)
        # (üzenet sora, változások, mező-címke, eredeti esemény) négyesek.
        plan: list[tuple[sqlite3.Row, dict[str, object], str, str | None]] = []
        if to_original:
            if row["merged_into_message_id"] is not None or case.conn.execute(
                    "SELECT 1 FROM messages WHERE merged_into_message_id = ?",
                    (message_id,)).fetchone():
                raise InputError("revert_merge_first",
                                 "Összevonásban érintett üzenet: előbb az összevonást vonja "
                                 "vissza.", {"message_id": message_id})
            originals = original_values(case.conn, message_id)
            changes = {col: val for col, val in originals.items()
                       if col != "review_status" and row[col] != val}
            if row["origin"] != "manual" and row["text_verified"] is not None:
                changes["text_verified"] = None
            base = _base_status(row)
            if row["review_status"] != base:
                changes["review_status"] = base
            plan.append((row, changes, "*", None))
        else:
            event = case.conn.execute(
                "SELECT * FROM review_events WHERE review_event_id = ? AND message_id = ?",
                (event_id, message_id)).fetchone()
            if event is None:
                raise InputError("event_not_found", "Nincs ilyen esemény ennél az üzenetnél.",
                                 {"review_event_id": event_id})
            if event["event_type"] not in REVERTABLE_EVENTS:
                raise InputError(
                    "revert_structural",
                    "Ez a szerkezeti művelet nem vonható vissza; használja az inverz műveletet "
                    "(téves szétválasztás → összevonás, téves felvétel → kizárás, átsorolás).",
                    {"event_type": event["event_type"]})
            plan.append((row, _event_changes(row, event), str(event["field"] or "*"),
                         str(event["review_event_id"])))
            if event["event_type"] == "merge":
                partner_id, partner_event = _merge_partner(case.conn, event)
                partner = load_current_message(case.conn, partner_id)
                plan.append((partner, _event_changes(partner, partner_event),
                             str(partner_event["field"]), str(partner_event["review_event_id"])))
        if not any(changes for _, changes, _, _ in plan):
            raise InputError("no_change", "Nincs visszaállítandó változás.",
                             {"message_id": message_id})
        for target_row, changes, label, reverted in plan:
            target_id = str(target_row["message_id"])
            old = {col: target_row[col] for col in changes}
            revisions[target_id] = _apply(case.conn, target_row, changes, now)
            marker: dict[str, object] = ({"reverted_event_id": reverted} if reverted
                                         else {"to_original": True})
            events.append(_event(case.conn, message_id=target_id, event_type="revert",
                                 field_name=label, old=old, new={**changes, **marker},
                                 reason=reason, examiner=examiner, now=now,
                                 revision_before=int(target_row["revision"])))
            reindex_message(case.conn, target_id)
        _audit(case.conn, examiner, "revert", message_id, events, revisions,
               {"reverted_event_id": event_id, "to_original": to_original})
    return ReviewResult("revert", revisions, events)


def review_merge(case: CaseHandle, message_ids: Sequence[str], *,
                 expected_revisions: Sequence[int], reason: str | None, examiner: str,
                 text: str | None = None) -> ReviewResult:
    """Téves duplikátum vagy szétesett üzenet egyesítése (két szomszédos üzenet).

    A túlélő a sorban korábbi üzenet; a másik ``excluded`` státuszt és
    ``merged_into_message_id`` hivatkozást kap. A forráskapcsolatok nem
    változnak: a beolvasztott üzenet forrásai a hivatkozáson át a túlélő
    forrásai is (:func:`~fct_engine.review.working_set.message_source_ids`).
    A művelet ``revert``-tel visszavonható.

    Args:
        case: A megnyitott ügy.
        message_ids: Pontosan két üzenet, ugyanabban a szegmensben, szomszédosak
            (a kizártakat nem számítva).
        expected_revisions: A két üzenet látott revíziója (azonos sorrendben).
        reason: Indoklás (kötelező).
        examiner: Vizsgálóazonosító.
        text: Az egyesített szöveg. Hiányában a túlélő szövege marad (duplikátum
            esete); szétesett üzenetnél a vizsgáló adja meg az egyesített szöveget.

    Raises:
        InputError: Nem két üzenet, eltérő szegmens, nem szomszédos, kizárt
            üzenet, elavult revízió.
    """
    reason = _require_reason(reason, "merge")
    if len(message_ids) != 2 or len(expected_revisions) != 2 or \
            message_ids[0] == message_ids[1]:
        raise InputError("merge_requires_two", "Pontosan két különböző üzenet vonható össze.")
    if text is not None and not text.strip():
        raise InputError("empty_text", "Üres szöveg nem menthető.")
    now = utc_now_iso()
    with db.transaction(case.conn):
        rows = [load_current_message(case.conn, mid) for mid in message_ids]
        for row, expected in zip(rows, expected_revisions, strict=True):
            _check_revision(row, expected)
            _not_excluded(row)
        if rows[0]["conversation_id"] != rows[1]["conversation_id"]:
            raise InputError("merge_cross_segment",
                             "Különböző szegmensek üzenetei nem vonhatók össze.")
        visible = [mid for mid in _segment_messages(case.conn, rows[0]["conversation_id"])
                   if case.conn.execute("SELECT review_status FROM messages WHERE message_id "
                                        "= ?", (mid,)).fetchone()[0] != "excluded"]
        positions = sorted(visible.index(mid) for mid in message_ids)
        if positions[1] - positions[0] != 1:
            raise InputError("merge_not_adjacent", "Csak szomszédos üzenetek vonhatók össze.")
        survivor, absorbed = sorted(rows, key=lambda r: visible.index(r["message_id"]))
        survivor_changes: dict[str, object] = {"review_status": "needs_review"}
        if text is not None and text != _current_text(survivor):
            survivor_changes["text_verified"] = text
        old_s = {col: survivor[col] for col in survivor_changes}
        rev_s = _apply(case.conn, survivor, survivor_changes, now)
        event_s = _event(case.conn, message_id=survivor["message_id"], event_type="merge",
                         field_name="merge", old=old_s,
                         new={**survivor_changes, "absorbed_message_id": absorbed["message_id"]},
                         reason=reason, examiner=examiner, now=now,
                         revision_before=int(survivor["revision"]))
        absorbed_changes: dict[str, object] = {
            "review_status": "excluded", "merged_into_message_id": survivor["message_id"]}
        old_a = {col: absorbed[col] for col in absorbed_changes}
        rev_a = _apply(case.conn, absorbed, absorbed_changes, now)
        event_a = _event(case.conn, message_id=absorbed["message_id"], event_type="merge",
                         field_name="merged_into", old=old_a, new=absorbed_changes,
                         reason=reason, examiner=examiner, now=now,
                         revision_before=int(absorbed["revision"]))
        # A forráskapcsolatok változatlanok: a beolvasztott üzenet forrásai a
        # merged_into hivatkozáson át a túlélőhöz tartoznak (az export és a
        # megjelenítés így gyűjti őket). Ezért az összevonás forrástörlés nélkül
        # visszavonható.
        for mid in message_ids:
            reindex_message(case.conn, mid)
        revisions = {survivor["message_id"]: rev_s, absorbed["message_id"]: rev_a}
        _audit(case.conn, examiner, "merge", survivor["message_id"], [event_s, event_a],
               revisions, {"absorbed_message_id": absorbed["message_id"]})
    return ReviewResult("merge", revisions, [event_s, event_a])


def review_split(case: CaseHandle, message_id: str, *, parts: Sequence[str],
                 expected_revision: int, reason: str | None, examiner: str,
                 part_sources: Sequence[Sequence[str]] | None = None) -> ReviewResult:
    """Téves összevonás szétválasztása.

    Az eredeti üzenet az első rész lesz (azonosítója stabil marad); a további
    részek új, ``manual`` eredetű üzenetek közvetlenül utána, az eredetire
    mutató ``split_from_message_id`` hivatkozással.

    Args:
        case: A megnyitott ügy.
        message_id: A szétválasztandó üzenet.
        parts: A részek szövege (legalább kettő), sorrendben.
        expected_revision: A látott revízió.
        reason: Indoklás (kötelező).
        examiner: Vizsgálóazonosító.
        part_sources: A 2. és további részek forrásai (observation azonosítók,
            részenként). Hiányában minden új rész az eredeti összes forrását
            kapja. Csak az eredeti üzenet (és a beolvasztott üzenetei)
            forrásai választhatók.

    Raises:
        InputError: Kevés vagy üres rész, idegen forrás, elavult revízió.
    """
    reason = _require_reason(reason, "split")
    if len(parts) < 2 or any(not p.strip() for p in parts):
        raise InputError("split_requires_parts", "Legalább két, nem üres rész szükséges.")
    if part_sources is not None and len(part_sources) != len(parts) - 1:
        raise InputError("split_sources_mismatch",
                         "A forráslisták száma a részek száma mínusz egy kell legyen.")
    now = utc_now_iso()
    created: list[str] = []
    events: list[str] = []
    revisions: dict[str, int] = {}
    with db.transaction(case.conn):
        row = load_current_message(case.conn, message_id)
        _check_revision(row, expected_revision)
        _not_excluded(row)
        # A választható források: a saját és a beolvasztott üzenetek forrásai
        # (egy téves összevonás így szétválasztással is helyreállítható).
        sources: dict[str, str] = {}
        for obs, role, _ in message_source_ids(case.conn, message_id):
            sources.setdefault(obs, role)
        changes: dict[str, object] = {"text_verified": parts[0], "review_status": "needs_review"}
        old = {col: row[col] for col in changes}
        revisions[message_id] = _apply(case.conn, row, changes, now)
        events.append(_event(case.conn, message_id=message_id, event_type="split",
                             field_name="split", old=old,
                             new={**changes, "parts": len(parts)}, reason=reason,
                             examiner=examiner, now=now, revision_before=int(row["revision"])))
        order = _segment_messages(case.conn, row["conversation_id"])
        insert_at = order.index(message_id) + 1
        for offset, part in enumerate(parts[1:]):
            chosen = list(part_sources[offset]) if part_sources is not None else list(sources)
            foreign = [o for o in chosen if o not in sources]
            if foreign or not chosen:
                raise InputError("split_source_invalid",
                                 "Rész forrásaként csak az eredeti üzenet forrása adható meg.",
                                 {"observation_ids": foreign})
            new_id = str(uuid.uuid4())
            case.conn.execute(
                "INSERT INTO messages (message_id, conversation_id, order_index, direction, "
                "sender_label, text_candidate, text_verified, review_status, is_partial, "
                "timestamp_raw, timestamp_normalized, timestamp_status, attachment_note, origin, "
                "revision, created_utc, updated_utc, job_id, reconstruction_flags_json, "
                "split_from_message_id) VALUES (?, ?, ?, ?, ?, NULL, ?, 'needs_review', ?, ?, ?, "
                "?, ?, 'manual', 1, ?, ?, ?, '[]', ?)",
                (new_id, row["conversation_id"], 0, row["direction"], row["sender_label"], part,
                 row["is_partial"], row["timestamp_raw"], row["timestamp_normalized"],
                 row["timestamp_status"], row["attachment_note"], now, now, row["job_id"],
                 message_id))
            event_id = _event(case.conn, message_id=new_id, event_type="split",
                              field_name="split_from", old=None,
                              new={"text_verified": part, "split_from_message_id": message_id},
                              reason=reason, examiner=examiner, now=now, revision_before=0)
            for obs in chosen:
                case.conn.execute(
                    "INSERT INTO message_sources (message_id, observation_id, role, "
                    "created_utc, added_by_event_id) VALUES (?, ?, ?, ?, ?)",
                    (new_id, obs, sources[obs], now, event_id))
            order.insert(insert_at + offset, new_id)
            created.append(new_id)
            events.append(event_id)
            revisions[new_id] = 1
        _renumber(case.conn, order)
        for mid in [message_id, *created]:
            reindex_message(case.conn, mid)
        _audit(case.conn, examiner, "split", message_id, events, revisions,
               {"created_message_ids": created})
    return ReviewResult("split", revisions, events, created)


def review_reorder(case: CaseHandle, message_id: str, *, expected_revision: int,
                   after_message_id: str | None, reason: str | None,
                   examiner: str) -> ReviewResult:
    """Sorrend javítása a szegmensen belül.

    Args:
        case: A megnyitott ügy.
        message_id: Az áthelyezendő üzenet.
        expected_revision: A látott revízió.
        after_message_id: Ez után kerül; ``None`` esetén a szegmens elejére.
        reason: Indoklás (kötelező).
        examiner: Vizsgálóazonosító.
    """
    reason = _require_reason(reason, "reorder")
    now = utc_now_iso()
    with db.transaction(case.conn):
        row = load_current_message(case.conn, message_id)
        _check_revision(row, expected_revision)
        order = _segment_messages(case.conn, row["conversation_id"])
        if after_message_id is not None and after_message_id not in order:
            raise InputError("anchor_not_in_segment",
                             "A viszonyítási üzenet nem ebben a szegmensben van.",
                             {"after_message_id": after_message_id})
        if after_message_id == message_id:
            raise InputError("invalid_anchor", "Az üzenet nem kerülhet önmaga után.")
        old_index = order.index(message_id)
        order.remove(message_id)
        new_index = order.index(after_message_id) + 1 if after_message_id else 0
        if new_index == old_index:
            raise InputError("no_change", "A sorrend nem változik.", {"message_id": message_id})
        order.insert(new_index, message_id)
        revision = _apply(case.conn, row, {}, now)
        _renumber(case.conn, order)
        event_id = _event(case.conn, message_id=message_id, event_type="reorder",
                          field_name="order_index", old={"order_index": old_index},
                          new={"order_index": new_index, "after_message_id": after_message_id},
                          reason=reason, examiner=examiner, now=now,
                          revision_before=int(row["revision"]))
        _audit(case.conn, examiner, "reorder", message_id, [event_id], {message_id: revision})
    return ReviewResult("reorder", {message_id: revision}, [event_id])


def _require_source_of_evidence(conn: sqlite3.Connection, observation_id: str,
                                evidence_id: str) -> sqlite3.Row:
    """A forrás-observation létezik, és ugyanahhoz a bizonyítékhoz tartozik."""
    obs = conn.execute(
        "SELECT o.*, f.evidence_id AS evidence_id FROM observations o JOIN frames f "
        "ON f.frame_id = o.frame_id WHERE o.observation_id = ?", (observation_id,)).fetchone()
    if obs is None or obs["evidence_id"] != evidence_id:
        raise InputError("observation_not_found",
                         "Nincs ilyen forrás-observation ennél a bizonyítéknál.",
                         {"observation_id": observation_id})
    return cast(sqlite3.Row, obs)


def _manual_observation(case: CaseHandle, evidence_id: str, frame_id: str,
                        bbox: tuple[int, int, int, int], direction: str,
                        now: str) -> tuple[str, Path]:
    """Kézzel kijelölt forrás: hash-ellenőrzött képkockából új kivágás + observation.

    A layout által nem talált buborék forráshoz kötése (plan.md 15.: hiányzó
    üzenet csak forráshoz kötve vehető fel). Az observation ``manual`` layout-
    jelölést kap; a kivágás a képkocka hash-ellenőrzése után készül.
    """
    frame = case.conn.execute("SELECT * FROM frames WHERE frame_id = ?", (frame_id,)).fetchone()
    if frame is None or frame["evidence_id"] != evidence_id:
        raise InputError("frame_not_found", "Nincs ilyen képkocka ennél a bizonyítéknál.",
                         {"frame_id": frame_id})
    if frame["png_relpath"] is None or frame["sha256"] is None:
        raise InputError("frame_not_stored", "A képkocka nincs elmentve.", {"frame_id": frame_id})
    validate_bbox(bbox, int(frame["width"]), int(frame["height"]))
    image = read_verified_png(case.root / frame["png_relpath"], frame["sha256"], frame_id)
    observation_id = str(uuid.uuid4())
    folder = case.root / MANUAL_CROPS_DIR
    folder.mkdir(parents=True, exist_ok=True)
    stored = write_png(crop(image, bbox), folder / f"{observation_id}.png")
    relpath = f"{MANUAL_CROPS_DIR}/{observation_id}.png"
    case.conn.execute(
        "INSERT INTO observations (observation_id, frame_id, bbox_x, bbox_y, bbox_width, "
        "bbox_height, crop_relpath, crop_sha256, layout_profile, layout_version, direction, "
        "created_utc) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (observation_id, frame_id, *bbox, relpath, stored.sha256, *MANUAL_LAYOUT, direction, now))
    return observation_id, stored.path


def review_add(case: CaseHandle, conversation_id: str, *, text: str, reason: str | None,
               examiner: str, after_message_id: str | None = None,
               observation_id: str | None = None, frame_id: str | None = None,
               bbox: tuple[int, int, int, int] | None = None, direction: str = "unknown",
               sender_label: str | None = None, timestamp_raw: str | None = None
               ) -> ReviewResult:
    """Hiányzó, forráshoz kötött üzenet kézi felvétele.

    Forrásként vagy meglévő observation, vagy képkocka + téglalap adható meg
    (ez utóbbiból kézi observation és hash-elt kivágás készül). Forrás nélküli
    üzenet nem vehető fel (az vizsgálói megjegyzés lenne, nem bizonyítékból
    rekonstruált üzenet – plan.md 15.).

    Raises:
        InputError: Hiányzó vagy kettős forrás, idegen forrás, érvénytelen
            szegmens/viszonyítási pont, üres szöveg.
    """
    reason = _require_reason(reason, "add")
    if not text.strip():
        raise InputError("empty_text", "Üres szöveg nem menthető.")
    if direction not in ("incoming", "outgoing", "unknown"):
        raise InputError("invalid_value", "Érvénytelen irány.", {"field": "direction"})
    if (observation_id is None) == (frame_id is None or bbox is None):
        raise InputError("source_required",
                         "Pontosan egy forrás kell: observation, vagy képkocka + téglalap.")
    now = utc_now_iso()
    crop_path: Path | None = None
    try:
        with db.transaction(case.conn):
            conv = case.conn.execute(
                "SELECT c.*, a.job_id AS active_job_id FROM conversations c LEFT JOIN "
                "active_reconstruction a ON a.evidence_id = c.evidence_id "
                "WHERE c.conversation_id = ?", (conversation_id,)).fetchone()
            if conv is None or conv["job_id"] is None or conv["job_id"] != conv["active_job_id"]:
                raise InputError("conversation_not_current",
                                 "Nincs ilyen szegmens a munkaváltozatban.",
                                 {"conversation_id": conversation_id})
            if observation_id is not None:
                _require_source_of_evidence(case.conn, observation_id, conv["evidence_id"])
                source = observation_id
            else:
                assert frame_id is not None and bbox is not None  # noqa: S101 - fent ellenőrizve
                source, crop_path = _manual_observation(case, conv["evidence_id"], frame_id,
                                                        bbox, direction, now)
            order = _segment_messages(case.conn, conversation_id)
            if after_message_id is not None and after_message_id not in order:
                raise InputError("anchor_not_in_segment",
                                 "A viszonyítási üzenet nem ebben a szegmensben van.",
                                 {"after_message_id": after_message_id})
            new_id = str(uuid.uuid4())
            case.conn.execute(
                "INSERT INTO messages (message_id, conversation_id, order_index, direction, "
                "sender_label, text_candidate, text_verified, review_status, is_partial, "
                "timestamp_raw, timestamp_status, origin, revision, created_utc, updated_utc, "
                "job_id, reconstruction_flags_json) VALUES (?, ?, 0, ?, ?, NULL, ?, "
                "'needs_review', 0, ?, ?, 'manual', 1, ?, ?, ?, '[]')",
                (new_id, conversation_id, direction, sender_label, text, timestamp_raw,
                 "observed" if timestamp_raw else "unknown", now, now, conv["job_id"]))
            event_id = _event(case.conn, message_id=new_id, event_type="add", field_name="add",
                              old=None, new={"text_verified": text, "direction": direction,
                                             "sender_label": sender_label,
                                             "timestamp_raw": timestamp_raw,
                                             "after_message_id": after_message_id},
                              reason=reason, examiner=examiner, now=now, revision_before=0,
                              source_observation_id=source)
            case.conn.execute(
                "INSERT INTO message_sources (message_id, observation_id, role, created_utc, "
                "added_by_event_id) VALUES (?, ?, 'primary', ?, ?)",
                (new_id, source, now, event_id))
            position = order.index(after_message_id) + 1 if after_message_id else 0
            order.insert(position, new_id)
            _renumber(case.conn, order)
            reindex_message(case.conn, new_id)
            _audit(case.conn, examiner, "add", new_id, [event_id], {new_id: 1},
                   {"conversation_id": conversation_id, "observation_id": source})
    except BaseException:
        # A félbemaradt művelet ne hagyjon árva kivágást (az observation sem jött létre).
        if crop_path is not None and crop_path.exists():
            crop_path.chmod(0o600)
            crop_path.unlink()
        raise
    return ReviewResult("add", {new_id: 1}, [event_id], [new_id])


def review_history(case: CaseHandle, message_id: str) -> list[dict[str, object]]:
    """Az üzenet teljes módosítási előzménye időrendben (csak olvas).

    Bármely (korábbi rekonstrukcióbeli) üzenetre is lekérhető.
    """
    if case.conn.execute("SELECT 1 FROM messages WHERE message_id = ?",
                         (message_id,)).fetchone() is None:
        raise InputError("message_not_found", "Nincs ilyen üzenet.", {"message_id": message_id})
    return [
        {"review_event_id": r["review_event_id"], "event_type": r["event_type"],
         "field": r["field"],
         "old_value": json.loads(r["old_value_json"]) if r["old_value_json"] else None,
         "new_value": json.loads(r["new_value_json"]) if r["new_value_json"] else None,
         "reason": r["reason"], "examiner": r["examiner"], "created_utc": r["created_utc"],
         "source_frame_id": r["source_frame_id"],
         "source_observation_id": r["source_observation_id"],
         "revision_before": r["revision_before"], "revision_after": r["revision_after"]}
        for r in case.conn.execute("SELECT * FROM review_events WHERE message_id = ? "
                                   "ORDER BY revision_before, created_utc", (message_id,))]


def list_messages(case: CaseHandle, *, evidence_id: str | None = None,
                  statuses: Sequence[str] | None = None) -> list[dict[str, object]]:
    """A munkaváltozat üzenetei (review-lista; csak olvas).

    Args:
        case: A megnyitott ügy.
        evidence_id: Szűrés bizonyítékra.
        statuses: Szűrés review-státuszra.

    Returns:
        Üzenetenként: azonosító, szegmens, sorrend, státusz, revízió, irány,
        feladó, idő, jelzések, a munkaváltozat szövege és az OCR-szöveg.
    """
    sql = (f"SELECT m.*, c.evidence_id AS evidence_id, c.segment_index AS segment_index "  # noqa: S608
           f"{CURRENT_FROM} WHERE 1 = 1")
    params: list[object] = []
    if evidence_id is not None:
        sql += " AND c.evidence_id = ?"
        params.append(evidence_id)
    if statuses:
        sql += f" AND m.review_status IN ({', '.join('?' for _ in statuses)})"
        params.extend(statuses)
    sql += " ORDER BY c.evidence_id, c.segment_index, m.order_index"
    return [
        {"message_id": r["message_id"], "evidence_id": r["evidence_id"],
         "conversation_id": r["conversation_id"], "segment_index": r["segment_index"],
         "order_index": r["order_index"], "review_status": r["review_status"],
         "revision": r["revision"], "direction": r["direction"],
         "sender_label": r["sender_label"], "timestamp_raw": r["timestamp_raw"],
         "flags": json.loads(r["reconstruction_flags_json"] or "[]"),
         "origin": r["origin"], "text": _current_text(r), "text_ocr": r["text_candidate"]}
        for r in case.conn.execute(sql, params)]


__all__ = [
    "APPROVED_STATUSES",
    "ReviewResult",
    "list_messages",
    "review_add",
    "review_approve",
    "review_exclude",
    "review_history",
    "review_merge",
    "review_reorder",
    "review_revert",
    "review_split",
    "review_update",
    "update_in_transaction",
]
