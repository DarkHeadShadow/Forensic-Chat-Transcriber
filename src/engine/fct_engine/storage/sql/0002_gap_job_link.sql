-- =============================================================================
-- FCT ügyadatbázis – 0002: lefedettségi hiány (gap) feladathoz kötése
--
-- Cél:          minden gap visszavezethető legyen arra a feldolgozási
--               feladatra (job), amely létrehozta. Így egy kész feladat
--               újrahasznosításakor pontosan annak hiányai kérdezhetők le,
--               és eltérő konfigurációjú futások hiányai nem keverednek.
-- Bemenet:      0001 szerinti séma.
-- Kimenet:      gaps.job_id oszlop (NULL megengedett: a feladathoz nem kötött,
--               pl. kézi review-ban rögzített hiányokhoz – M5–M6) és index.
-- Korlátozások: a 0001 alkalmazott migráció nem módosítható (ellenőrzőösszeg),
--               ezért a változás új migrációként érkezik.
-- =============================================================================

ALTER TABLE gaps ADD COLUMN job_id TEXT REFERENCES jobs(job_id);
CREATE INDEX ix_gaps_job ON gaps(job_id);
