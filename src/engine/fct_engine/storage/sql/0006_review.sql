-- =============================================================================
-- FCT ügyadatbázis – 0006: kézi review és export (M6)
--
-- Cél:          a kézi javítás (plan.md 15. szakasz) szerkezeti műveleteinek
--               (összevonás, szétválasztás, kézi felvétel, átsorolás)
--               nyomon követése, valamint annak rögzítése, hogy egy
--               bizonyítéknál melyik rekonstrukció a munkaváltozat.
-- Bemenet:      0005 szerinti séma.
-- Kimenet:      active_reconstruction tábla; messages.merged_into_message_id,
--               messages.split_from_message_id, messages.carried_from_message_id,
--               messages.original_order_index; message_sources.added_by_event_id.
-- Korlátozások:
--   * Az aktív rekonstrukció mutatója az egyetlen módosítható „állapot” itt;
--     minden váltás audit eseményt kap (az alkalmazás írja).
--   * A review semmit nem töröl: az összevont üzenet 'excluded' státuszt és
--     merged_into hivatkozást kap; a forráskapcsolatok mind megmaradnak.
-- =============================================================================

-- -----------------------------------------------------------------------------
-- Bizonyítékonként a munkaváltozatnak tekintett rekonstrukciós feladat. Új
-- rekonstrukció lefutásakor átáll (a korábbi javítások átvitelével), a régi
-- feladat üzenetei érintetlenül megmaradnak (visszakereshető előzmény).
-- -----------------------------------------------------------------------------
CREATE TABLE active_reconstruction (
    evidence_id     TEXT PRIMARY KEY REFERENCES evidence(evidence_id),
    job_id          TEXT NOT NULL REFERENCES jobs(job_id),
    activated_utc   TEXT NOT NULL
);

-- Meglévő ügyeknél: a legutóbb sikeresen befejezett rekonstrukció az aktív.
INSERT INTO active_reconstruction (evidence_id, job_id, activated_utc)
SELECT j.evidence_id, j.job_id, COALESCE(j.finished_utc, j.created_utc)
FROM jobs j
WHERE j.kind = 'reconstruct' AND j.status = 'SUCCEEDED' AND j.evidence_id IS NOT NULL
  AND j.job_id = (SELECT j2.job_id FROM jobs j2
                  WHERE j2.evidence_id = j.evidence_id AND j2.kind = 'reconstruct'
                    AND j2.status = 'SUCCEEDED'
                  ORDER BY COALESCE(j2.finished_utc, j2.created_utc) DESC, j2.rowid DESC
                  LIMIT 1);

-- Összevonás: a beolvasztott üzenet erre a túlélő üzenetre mutat.
ALTER TABLE messages ADD COLUMN merged_into_message_id TEXT REFERENCES messages(message_id);
-- Szétválasztás: az új rész-üzenet erre az eredeti üzenetre mutat.
ALTER TABLE messages ADD COLUMN split_from_message_id TEXT REFERENCES messages(message_id);
-- Új rekonstrukcióba átvitt javítás: a korábbi feladat megfelelő üzenete.
ALTER TABLE messages ADD COLUMN carried_from_message_id TEXT REFERENCES messages(message_id);
-- A rekonstrukció által adott eredeti sorrend (a nyers OCR exporthoz); a kézzel
-- felvett vagy szétválasztással keletkezett üzenetnél NULL.
ALTER TABLE messages ADD COLUMN original_order_index INTEGER;
UPDATE messages SET original_order_index = order_index WHERE origin = 'reconstructed';

-- Review által hozzáadott forráskapcsolat (összevonás, szétválasztás, kézi
-- felvétel): a létrehozó review esemény. A rekonstrukciós forrásnál NULL, így
-- az eredeti forráshalmaz mindig elkülöníthető.
ALTER TABLE message_sources ADD COLUMN added_by_event_id TEXT
    REFERENCES review_events(review_event_id);

-- A forráskapcsolat nem törölhető (plan.md 15.: az összes eredeti
-- forráskapcsolat maradjon meg).
CREATE TRIGGER trg_message_sources_no_delete BEFORE DELETE ON message_sources
BEGIN SELECT RAISE(ABORT, 'message_sources cannot be deleted'); END;
