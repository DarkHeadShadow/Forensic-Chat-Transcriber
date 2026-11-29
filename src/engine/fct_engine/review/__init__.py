"""Forenzikai review alcsomag: kézi javítás műveleti API.

Cél:
    ``review_update``, ``review_approve``, ``review_add``, ``review_merge``,
    ``review_split``, ``review_reorder``, ``review_exclude``, ``review_revert``,
    ``review_history`` műveletek optimistic concurrency-vel (plan.md 15.).

Korlátozások:
    M0: csak helyfoglaló; adatmodell M1-ben, API M5–M6-ban. Nyers observation
    rekord soha nem törölhető és nem írható felül.
"""
