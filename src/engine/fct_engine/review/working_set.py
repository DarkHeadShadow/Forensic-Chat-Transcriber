"""A munkaváltozat: az aktív rekonstrukció üzenetei, és a teljes szöveges index.

Cél:
    Közös segédfüggvények a review (M6), a keresés és az export számára:
    melyik rekonstrukció a munkaváltozat egy bizonyítéknál, mely üzenetek
    tartoznak hozzá, és hogyan kerül egy üzenet szövege az FTS indexbe.

Fogalmak:
    *Munkaváltozat* (working set): bizonyítékonként az ``active_reconstruction``
    táblában rögzített rekonstrukciós feladat szegmensei és üzenetei, a kézi
    review eredményével. A korábbi rekonstrukciók üzenetei érintetlenül
    megmaradnak (előzmény), de review-művelet már nem módosíthatja őket.

FTS (plan.md 5. szakasz):
    Az index a jóváhagyott szöveget, ennek hiányában az OCR-jelöltet tartalmazza,
    eredetjelöléssel (``source``):

    - ``ocr``: a rekonstrukció OCR-szövege (``text_candidate``);
    - ``approved``: jóváhagyott (``verified``/``corrected``) üzenet javított szövege;
    - ``pending``: mentett, de még NEM jóváhagyott javítás. Külön sorként
      kerül be, hogy a vizsgáló a saját javítására is kereshessen, de a
      találat jelzi, hogy nem ellenőrzött.

Korlátozások:
    Az index karbantartása a hívó tranzakciójában történik (atomikus a
    megjelenített állapottal és az audittal – plan.md 15. szakasz).
"""

from __future__ import annotations

import json
import sqlite3
from typing import cast

from fct_engine.errors import InputError

#: A jóváhagyott (ellenőrzött) státuszok. A ``corrected`` jóváhagyott, javított
#: üzenet; a ``verified`` változtatás nélkül jóváhagyott (docs/REVIEW.md).
APPROVED_STATUSES = frozenset({"verified", "corrected"})

#: Az összes review-státusz (plan.md 15. szakasz).
ALL_STATUSES = ("unreviewed", "needs_review", "verified", "corrected", "unreadable", "excluded")

#: Az FTS táblák (ékezethű és ékezetfüggetlen).
FTS_TABLES = ("messages_fts", "messages_fts_folded")

#: Az aktív rekonstrukció üzeneteit adó lekérdezés FROM/JOIN része.
CURRENT_FROM = (
    "FROM messages m JOIN conversations c ON c.conversation_id = m.conversation_id "
    "JOIN active_reconstruction a ON a.job_id = c.job_id"
)


def set_active(conn: sqlite3.Connection, evidence_id: str, job_id: str, now: str) -> None:
    """Beállítja egy bizonyíték munkaváltozatát (a hívó tranzakciójában).

    Args:
        conn: Írható kapcsolat, nyitott tranzakcióval.
        evidence_id: A bizonyíték.
        job_id: A sikeresen befejezett rekonstrukciós feladat.
        now: UTC időbélyeg.
    """
    conn.execute(
        "INSERT INTO active_reconstruction (evidence_id, job_id, activated_utc) VALUES (?, ?, ?) "
        "ON CONFLICT(evidence_id) DO UPDATE SET job_id = excluded.job_id, "
        "activated_utc = excluded.activated_utc", (evidence_id, job_id, now))


def active_job(conn: sqlite3.Connection, evidence_id: str) -> str | None:
    """A bizonyíték aktív rekonstrukciós feladata, vagy ``None``."""
    row = conn.execute("SELECT job_id FROM active_reconstruction WHERE evidence_id = ?",
                       (evidence_id,)).fetchone()
    return str(row[0]) if row is not None else None


def load_current_message(conn: sqlite3.Connection, message_id: str) -> sqlite3.Row:
    """Betölt egy munkaváltozatbeli üzenetet (a szegmens adataival együtt).

    Args:
        conn: Kapcsolat.
        message_id: Az üzenet azonosítója.

    Returns:
        Az üzenet sora (``m.*`` + ``evidence_id``, ``segment_job_id``).

    Raises:
        InputError: ``message_not_found``, ha nincs ilyen üzenet;
            ``message_not_current``, ha az üzenet egy korábbi (nem aktív)
            rekonstrukcióhoz tartozik – az előzmény nem módosítható.
    """
    row = conn.execute(
        "SELECT m.*, c.evidence_id AS evidence_id, c.job_id AS segment_job_id, "
        "(SELECT job_id FROM active_reconstruction WHERE evidence_id = c.evidence_id) "
        "AS active_job_id FROM messages m JOIN conversations c "
        "ON c.conversation_id = m.conversation_id WHERE m.message_id = ?",
        (message_id,)).fetchone()
    if row is None:
        raise InputError("message_not_found", "Nincs ilyen üzenet.", {"message_id": message_id})
    if row["active_job_id"] is None or row["segment_job_id"] != row["active_job_id"]:
        raise InputError(
            "message_not_current",
            "Az üzenet egy korábbi rekonstrukcióhoz tartozik; csak a munkaváltozat módosítható.",
            {"message_id": message_id, "message_job_id": row["segment_job_id"],
             "active_job_id": row["active_job_id"]})
    return cast(sqlite3.Row, row)


def message_source_ids(conn: sqlite3.Connection, message_id: str) -> list[tuple[str, str, str]]:
    """Az üzenet összes forrása, a beolvasztott üzenetekéivel együtt.

    Az összevonás nem módosítja a forráskapcsolatokat; a beolvasztott
    (``merged_into_message_id``) üzenetek forrásai a túlélőhöz tartoznak.
    A lánc többszintű is lehet (A ← B ← C).

    Args:
        conn: Kapcsolat.
        message_id: Az üzenet.

    Returns:
        ``(observation_id, role, kapcsolat)`` hármasok; a kapcsolat ``own``
        (saját forrás) vagy ``merged:<message_id>`` (beolvasztott üzeneté).
    """
    result: list[tuple[str, str, str]] = []
    seen_messages: set[str] = set()
    queue: list[tuple[str, str]] = [(message_id, "own")]
    while queue:
        current, via = queue.pop(0)
        if current in seen_messages:
            continue
        seen_messages.add(current)
        for row in conn.execute("SELECT observation_id, role FROM message_sources "
                                "WHERE message_id = ? ORDER BY created_utc, observation_id",
                                (current,)):
            result.append((str(row[0]), str(row[1]), via))
        for row in conn.execute("SELECT message_id FROM messages WHERE merged_into_message_id "
                                "= ? ORDER BY order_index", (current,)):
            queue.append((str(row[0]), f"merged:{row[0]}"))
    return result


def reindex_message(conn: sqlite3.Connection, message_id: str) -> None:
    """Az üzenet FTS-sorainak újraépítése az aktuális állapot szerint.

    Az FTS5 tábla nem kulcsos, ezért az üzenet összes sorát töröljük, majd a
    modul leírásában szereplő szabály szerint újra beszúrjuk.

    Args:
        conn: Írható kapcsolat, nyitott tranzakcióval.
        message_id: Az üzenet.
    """
    row = conn.execute("SELECT text_candidate, text_verified, review_status FROM messages "
                       "WHERE message_id = ?", (message_id,)).fetchone()
    for table in FTS_TABLES:
        conn.execute(f"DELETE FROM {table} WHERE message_id = ?", (message_id,))  # noqa: S608
    if row is None:
        return
    entries: list[tuple[str, str]] = []
    approved = row["review_status"] in APPROVED_STATUSES
    if row["text_verified"] is not None and approved:
        entries.append(("approved", row["text_verified"]))
    elif row["text_candidate"]:
        entries.append(("approved" if approved else "ocr", row["text_candidate"]))
    if row["text_verified"] is not None and not approved:
        if row["text_candidate"]:
            entries.append(("ocr", row["text_candidate"]))
        entries.append(("pending", row["text_verified"]))
    # Ugyanaz a szöveg kétszer ne kerüljön be (pl. jóváhagyott, változatlan OCR).
    seen: set[str] = set()
    for source, body in entries:
        if not body or body in seen:
            continue
        seen.add(body)
        for table in FTS_TABLES:
            conn.execute(f"INSERT INTO {table} (message_id, source, body) "  # noqa: S608
                         "VALUES (?, ?, ?)", (message_id, source, body))


def job_inputs(conn: sqlite3.Connection, recon_job_id: str) -> dict[str, str]:
    """Egy rekonstrukció bemeneti feladatai (képkocka, layout, OCR).

    A ``process_start`` audit esemény rögzíti őket (a feladattábla nem
    hivatkozik egymásra).

    Returns:
        ``frames_job_id``, ``layout_job_id``, ``ocr_job_id`` (ami ismert).
    """
    row = conn.execute("SELECT details_json FROM audit_events WHERE action = 'process_start' "
                       "AND object_id = ? ORDER BY seq LIMIT 1", (recon_job_id,)).fetchone()
    details = json.loads(row[0]) if row is not None else {}
    return {k: str(details[k]) for k in ("frames_job_id", "layout_job_id", "ocr_job_id")
            if details.get(k)}
