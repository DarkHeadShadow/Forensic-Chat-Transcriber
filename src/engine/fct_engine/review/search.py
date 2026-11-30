"""Teljes szöveges keresés a munkaváltozatban (FTS5, plan.md 5. és 7. szakasz).

Cél:
    Keresés a rekonstruált (és kézzel javított) üzenetek szövegében két
    módban: **ékezethű** (``őr`` ≠ ``or``) és **ékezetfüggetlen** (``huto`` =
    ``hűtő``). A találat jelzi, melyik szövegváltozat egyezett (``ocr``,
    ``approved``, ``pending`` – lásd :mod:`fct_engine.review.working_set`).

Biztonság:
    A felhasználó keresőszövege soha nem kerül értelmezetlenül az FTS5
    lekérdezésnyelvbe: minden szó idézőjeles kifejezés lesz (a belső
    idézőjel megduplázva), így operátor (``OR``, ``NEAR``, ``*``, oszlopszűrő)
    nem injektálható. A szavak közt ÉS kapcsolat van.

Korlátozások:
    - Csak a munkaváltozat (aktív rekonstrukció) üzeneteiben keres.
    - A kizárt üzenetek alapértelmezésben nem jelennek meg (kérésre igen).
    - Az ékezetfüggetlen mód az FTS5 ``remove_diacritics 2`` szabályát
      követi (Unicode-felbontás szerinti ékezetlevágás).
"""

from __future__ import annotations

import json
from collections.abc import Sequence

from fct_engine.errors import InputError
from fct_engine.review.working_set import CURRENT_FROM
from fct_engine.storage.case import CaseHandle

#: A legfeljebb visszaadott találatok alapértéke.
DEFAULT_LIMIT = 200


def build_match(query: str, *, prefix: bool = False) -> str:
    """Biztonságos FTS5 MATCH kifejezés a felhasználói szövegből.

    Args:
        query: A keresett szavak (szóközzel elválasztva).
        prefix: Igaz esetén minden szó előtagként illeszkedik (``hűt`` → ``hűtő``).

    Returns:
        Idézőjeles kifejezések ÉS kapcsolata, pl. ``"hűtő" "kérlek"``.

    Raises:
        InputError: Üres keresés esetén.
    """
    terms = [t for t in query.split() if t]
    if not terms:
        raise InputError("empty_query", "Üres keresés.")
    star = "*" if prefix else ""
    return " ".join('"' + t.replace('"', '""') + '"' + star for t in terms)


def search_messages(case: CaseHandle, query: str, *, folded: bool = False,
                    prefix: bool = False, statuses: Sequence[str] | None = None,
                    include_excluded: bool = False, evidence_id: str | None = None,
                    limit: int = DEFAULT_LIMIT) -> list[dict[str, object]]:
    """Keresés a munkaváltozatban.

    Args:
        case: A megnyitott ügy.
        query: A keresett szavak.
        folded: Ékezetfüggetlen keresés.
        prefix: Előtag-illesztés.
        statuses: Szűrés review-státuszra.
        include_excluded: A kizárt üzenetek is megjelenjenek.
        evidence_id: Szűrés bizonyítékra.
        limit: Legfeljebb ennyi találat (pozitív).

    Returns:
        Üzenetenként egy találat: azonosítók, sorrend, státusz, az egyező
        szövegváltozat(ok) forrása és a munkaváltozat szövege.
    """
    if limit <= 0:
        raise InputError("invalid_limit", "A találati korlát pozitív egész.")
    table = "messages_fts_folded" if folded else "messages_fts"
    sql = (f"SELECT m.message_id, m.order_index, m.review_status, m.revision, "  # noqa: S608
           f"m.text_candidate, m.text_verified, m.reconstruction_flags_json, "
           f"c.evidence_id, c.segment_index, group_concat(f.source) AS sources "
           f"{CURRENT_FROM} JOIN {table} f ON f.message_id = m.message_id "
           f"WHERE {table} MATCH ?")
    params: list[object] = [build_match(query, prefix=prefix)]
    if not include_excluded:
        sql += " AND m.review_status != 'excluded'"
    if statuses:
        sql += f" AND m.review_status IN ({', '.join('?' for _ in statuses)})"
        params.extend(statuses)
    if evidence_id is not None:
        sql += " AND c.evidence_id = ?"
        params.append(evidence_id)
    sql += (" GROUP BY m.message_id ORDER BY c.evidence_id, c.segment_index, m.order_index "
            "LIMIT ?")
    params.append(limit)
    hits = []
    for row in case.conn.execute(sql, params):
        text = row["text_verified"] if row["text_verified"] is not None else row["text_candidate"]
        hits.append({
            "message_id": row["message_id"], "evidence_id": row["evidence_id"],
            "segment_index": row["segment_index"], "order_index": row["order_index"],
            "review_status": row["review_status"], "revision": row["revision"],
            "matched_sources": sorted(set(str(row["sources"]).split(","))),
            "flags": json.loads(row["reconstruction_flags_json"] or "[]"),
            "text": text})
    return hits
