"""Forenzikai review alcsomag: kézi javítás műveleti API (M6).

Cél:
    ``review_update``, ``review_approve``, ``review_add``, ``review_merge``,
    ``review_split``, ``review_reorder``, ``review_exclude``, ``review_revert``,
    ``review_history`` műveletek optimistic concurrency-vel (plan.md 15.).

Modulok:
    ``service`` (műveletek), ``working_set`` (munkaváltozat, FTS-karbantartás),
    ``carryover`` (javítások átvitele új rekonstrukcióba), ``search`` (FTS5
    keresés). Leírás: docs/REVIEW.md.

Korlátozások:
    Nyers observation, OCR-kísérlet, review esemény és forráskapcsolat soha
    nem törölhető és nem írható felül. A GUI (M7) is ezt az API-t hívja.
"""
