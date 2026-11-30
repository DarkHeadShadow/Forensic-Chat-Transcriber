"""IPC üzenetboríték (contracts/ipc.schema.json, docs/adr/0001-ipc.md).

Cél:
    A C# GUI és a Python worker közti JSON Lines üzenetek szigorú
    értelmezése és előállítása. Soronként pontosan egy JSON objektum, UTF-8.

Boríték:
    ``schema_version`` (egész, pontos egyezés), ``request_id`` (a kérés
    azonosítója; a válasz, a progress és a hiba erre hivatkozik), ``job_id``
    (háttérfeladatnál a feladat, egyébként ``null``), ``type``, ``payload``
    (objektum). Más kulcs nem megengedett.

Szabályok:
    - Eltérő ``schema_version`` → ``ipc_schema_mismatch`` hiba, és a worker
      leáll (nincs „legjobb igyekezet” értelmezés – ADR 0001, 5. pont).
    - Hibás JSON vagy boríték → ``ipc_invalid_message`` hiba; a worker fut
      tovább (egy sérült sor nem dönti le a munkamenetet).
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

#: A protokoll verziója (contracts/ipc.schema.json ``schema_version``).
SCHEMA_VERSION = 1

#: Az elfogadott üzenettípusok.
MESSAGE_TYPES = frozenset({
    "start", "cancel", "progress", "result", "error", "heartbeat",
    "review_update", "review_approve", "review_add", "review_merge", "review_split",
    "review_reorder", "review_exclude", "review_revert", "review_history",
})

#: A boríték kötelező (és egyben egyetlen megengedett) kulcsai.
ENVELOPE_KEYS = frozenset({"schema_version", "request_id", "job_id", "type", "payload"})

#: Egy sor legnagyobb mérete (bájt) – védelem a memória kimerítése ellen.
MAX_LINE_BYTES = 4 * 1024 * 1024


class ProtocolError(Exception):
    """Hibás üzenet.

    Attributes:
        code: ``ipc_invalid_message`` vagy ``ipc_schema_mismatch``.
        fatal: Igaz, ha a munkamenetet le kell zárni (verzióütközés).
        request_id: A hibás üzenet kérésazonosítója, ha kiolvasható volt.
    """

    def __init__(self, code: str, message: str, *, fatal: bool = False,
                 request_id: str | None = None) -> None:
        """Létrehozza a hibát."""
        super().__init__(message)
        self.code = code
        self.message = message
        self.fatal = fatal
        self.request_id = request_id


@dataclass(frozen=True)
class Envelope:
    """Egy értelmezett üzenet."""

    request_id: str
    job_id: str | None
    type: str
    payload: dict[str, Any]


def parse_line(line: str) -> Envelope:
    """Egy beérkező sor értelmezése és ellenőrzése.

    Args:
        line: A sor (sorvég nélkül vagy azzal).

    Returns:
        Az ellenőrzött boríték.

    Raises:
        ProtocolError: Hibás JSON, hiányzó/többlet kulcs, rossz típus, vagy
            eltérő sémaverzió (ez utóbbi ``fatal``).
    """
    if len(line.encode("utf-8")) > MAX_LINE_BYTES:
        raise ProtocolError("ipc_invalid_message", "Túl hosszú üzenet.")
    try:
        data = json.loads(line)
    except json.JSONDecodeError as exc:
        raise ProtocolError("ipc_invalid_message", f"Hibás JSON: {exc.msg}") from exc
    if not isinstance(data, dict):
        raise ProtocolError("ipc_invalid_message", "Az üzenet nem JSON objektum.")
    request_id = data.get("request_id") if isinstance(data.get("request_id"), str) else None
    version = data.get("schema_version")
    if not isinstance(version, int) or isinstance(version, bool) or version != SCHEMA_VERSION:
        raise ProtocolError("ipc_schema_mismatch",
                            f"Nem támogatott protokollverzió: {version!r} "
                            f"(elvárt: {SCHEMA_VERSION}).", fatal=True, request_id=request_id)
    if set(data) != ENVELOPE_KEYS:
        raise ProtocolError("ipc_invalid_message", "A boríték kulcsai nem megfelelők.",
                            request_id=request_id)
    if request_id is None or (not request_id and data["type"] not in ("heartbeat", "error")):
        # Üres azonosító csak a kéréshez nem köthető (spontán) üzenetben lehet:
        # heartbeat, illetve olvashatatlan sorra adott hiba.
        raise ProtocolError("ipc_invalid_message", "Hiányzó request_id.")
    job_id = data["job_id"]
    if job_id is not None and not isinstance(job_id, str):
        raise ProtocolError("ipc_invalid_message", "A job_id szöveg vagy null.",
                            request_id=request_id)
    if data["type"] not in MESSAGE_TYPES:
        raise ProtocolError("ipc_invalid_message", "Ismeretlen üzenettípus.",
                            request_id=request_id)
    if not isinstance(data["payload"], dict):
        raise ProtocolError("ipc_invalid_message", "A payload objektum kell legyen.",
                            request_id=request_id)
    return Envelope(request_id, job_id, str(data["type"]), dict(data["payload"]))


def make_line(request_id: str | None, msg_type: str, payload: dict[str, Any],
              job_id: str | None = None) -> str:
    """Kimenő üzenet egy sorban (sorvéggel).

    Args:
        request_id: A kérés, amelyre vonatkozik (heartbeatnél üres szöveg).
        msg_type: Az üzenettípus.
        payload: A tartalom (JSON-szerializálható).
        job_id: A háttérfeladat azonosítója, ha van.

    Returns:
        A JSON sor, sorvég-karakterrel lezárva; ékezetek escape nélkül (UTF-8).
    """
    return json.dumps({"schema_version": SCHEMA_VERSION, "request_id": request_id or "",
                       "job_id": job_id, "type": msg_type, "payload": payload},
                      ensure_ascii=False, separators=(",", ":")) + "\n"
