r"""Hash-láncolt audit napló.

Cél:
    Minden lényeges művelet (ügy létrehozása, import, ellenőrzés, később
    konfiguráció, javítás, export) naplózása manipulációjelző hash-lánccal
    (plan.md 5. szakasz).

Működés:
    Minden esemény ``event_hash`` értéke:
    ``SHA-256( previous_hash + "\n" + kanonikus_JSON(eseménymezők) )``.
    Az első esemény ``previous_hash`` értéke 64 darab ``0`` (genezis).
    Bármely korábbi esemény módosítása vagy törlése megtöri a láncot, és a
    :func:`verify_chain` megmutatja az első hibás sorszámot.

Korlátozások:
    - Manipulációjelző, NEM változtathatatlansági garancia: aki az egész
      láncot újraszámolja, az észrevétlenül átírhatja. Ez ellen külső
      checkpoint (pl. a legutóbbi hash kinyomtatása) véd – opcionális.
    - A lánc *végéről* törölt események külső checkpoint nélkül nem
      észlelhetők.
    - A ``details`` nem tartalmazhat chat szöveget (plan.md 5. szakasz).
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
import uuid
from collections.abc import Mapping
from dataclasses import dataclass

from fct_engine.timestamps import utc_now_iso

#: A lánc első elemének „előző” hash-e.
GENESIS_HASH = "0" * 64


def canonical_json(value: object) -> str:
    """Determinisztikus JSON szöveget készít hash-eléshez.

    Rendezett kulcsok, szóköz nélküli elválasztók, UTF-8 karakterek
    escape nélkül; a NaN/Infinity tiltott, mert nem szabványos JSON.

    Args:
        value: JSON-szerializálható érték.

    Returns:
        A kanonikus JSON szöveg.
    """
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    )


def compute_event_hash(previous_hash: str, fields: Mapping[str, object]) -> str:
    """Kiszámítja egy audit esemény lánc-hash-ét.

    Args:
        previous_hash: Az előző esemény ``event_hash`` értéke (vagy genezis).
        fields: Az esemény hash-elt mezői (lásd :func:`_hashed_fields`).

    Returns:
        64 karakteres, kisbetűs hexadecimális SHA-256.
    """
    payload = previous_hash + "\n" + canonical_json(dict(fields))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _hashed_fields(
    event_id: str,
    occurred_utc: str,
    actor: str,
    action: str,
    object_id: str | None,
    details_json: str,
) -> dict[str, object]:
    """Összeállítja a hash-be kerülő mezőket.

    A ``details`` a *tárolt* JSON szövegként kerül a hash-be (nem újra
    szerializálva), így az ellenőrzés bájtpontos, és nem függ a JSON
    könyvtár későbbi viselkedésétől.

    Args:
        event_id: Az esemény UUID-ja.
        occurred_utc: Az esemény ideje (UTC, ISO 8601).
        actor: A műveletet végző vizsgáló/rendszer azonosítója.
        action: A művelet neve (pl. ``"ingest"``).
        object_id: Az érintett objektum azonosítója vagy ``None``.
        details_json: A részletek tárolt, kanonikus JSON szövege.

    Returns:
        A hash-elendő mezők szótára.
    """
    return {
        "event_id": event_id,
        "occurred_utc": occurred_utc,
        "actor": actor,
        "action": action,
        "object_id": object_id,
        "details_json": details_json,
    }


@dataclass(frozen=True)
class AuditEvent:
    """Egy rögzített audit esemény.

    Attributes:
        seq: Monoton növekvő sorszám.
        event_id: Az esemény UUID-ja.
        event_hash: Az esemény lánc-hash-e.
    """

    seq: int
    event_id: str
    event_hash: str


def append_event(
    conn: sqlite3.Connection,
    *,
    actor: str,
    action: str,
    object_id: str | None,
    details: Mapping[str, object] | None = None,
) -> AuditEvent:
    """Új eseményt fűz az audit lánc végére.

    A hívónak nyitott írási tranzakcióban kell lennie (:func:`db.transaction`),
    hogy az esemény és a naplózott adatváltozás atomikusan rögzüljön, és két
    párhuzamos író ne kaphassa ugyanazt az „előző” hash-t.

    Args:
        conn: Írható kapcsolat, nyitott tranzakcióval.
        actor: A műveletet végző vizsgáló vagy rendszerkomponens.
        action: A művelet neve.
        object_id: Az érintett objektum azonosítója, ha van.
        details: Kiegészítő adatok (chat szöveg nélkül).

    Returns:
        A rögzített esemény azonosítói.

    Raises:
        RuntimeError: Ha nincs nyitott tranzakció – programozási hiba.
    """
    if not conn.in_transaction:
        raise RuntimeError("append_event csak nyitott tranzakcióban hívható")
    row = conn.execute("SELECT event_hash FROM audit_events ORDER BY seq DESC LIMIT 1").fetchone()
    previous_hash = str(row[0]) if row is not None else GENESIS_HASH
    event_id = str(uuid.uuid4())
    occurred = utc_now_iso()
    details_json = canonical_json(dict(details or {}))
    event_hash = compute_event_hash(
        previous_hash, _hashed_fields(event_id, occurred, actor, action, object_id, details_json)
    )
    cursor = conn.execute(
        "INSERT INTO audit_events (event_id, occurred_utc, actor, action, object_id, "
        "details_json, previous_hash, event_hash) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (event_id, occurred, actor, action, object_id, details_json, previous_hash, event_hash),
    )
    return AuditEvent(seq=int(cursor.lastrowid or 0), event_id=event_id, event_hash=event_hash)


@dataclass(frozen=True)
class ChainCheck:
    """Az audit lánc ellenőrzésének eredménye.

    Attributes:
        ok: Igaz, ha a teljes lánc ép.
        event_count: Az ellenőrzött események száma.
        last_hash: Az utolsó esemény hash-e (külső checkpointhoz), vagy ``None``.
        first_broken_seq: Az első hibás esemény sorszáma, ha van.
        reason: A hiba oka (``"previous_hash_mismatch"`` / ``"event_hash_mismatch"``).
    """

    ok: bool
    event_count: int
    last_hash: str | None = None
    first_broken_seq: int | None = None
    reason: str | None = None


def verify_chain(conn: sqlite3.Connection) -> ChainCheck:
    """Végigellenőrzi a teljes audit láncot.

    Args:
        conn: Olvasható kapcsolat.

    Returns:
        A :class:`ChainCheck` eredmény. Az első hibánál megáll, mert az
        utána következő események hash-e már nem értelmezhető megbízhatóan.
    """
    expected_previous = GENESIS_HASH
    count = 0
    for row in conn.execute(
        "SELECT seq, event_id, occurred_utc, actor, action, object_id, details_json, "
        "previous_hash, event_hash FROM audit_events ORDER BY seq"
    ):
        count += 1
        seq = int(row["seq"])
        # 1) Láncszem: az eltárolt előző hash egyezik-e a ténylegesen előzővel?
        #    Eltérés köztes esemény törlésére vagy beszúrására utal.
        if row["previous_hash"] != expected_previous:
            return ChainCheck(False, count, None, seq, "previous_hash_mismatch")
        # 2) Tartalom: az esemény mezőiből újraszámolt hash egyezik-e?
        #    Eltérés az esemény utólagos módosítására utal.
        recomputed = compute_event_hash(
            expected_previous,
            _hashed_fields(
                row["event_id"],
                row["occurred_utc"],
                row["actor"],
                row["action"],
                row["object_id"],
                row["details_json"],
            ),
        )
        if recomputed != row["event_hash"]:
            return ChainCheck(False, count, None, seq, "event_hash_mismatch")
        expected_previous = str(row["event_hash"])
    last = expected_previous if count else None
    return ChainCheck(True, count, last)
