-- =============================================================================
-- FCT ügyadatbázis – 0004: OCR-kísérletek bővítése (M4)
--
-- Cél:          minden OCR-kísérlet visszavezethető legyen a feladatra, a
--               buborék alrégiójára (törzs, feladó, lábléc, idézet), a pontos
--               képterületre és az előfeldolgozási változatra; a kiválasztott
--               kísérlet és a review-jelzések (alacsony bizonyosság, kitalálás-
--               gyanú, piktogram) rögzüljenek (plan.md 6.4, 14., 15.).
-- Bemenet:      0003 szerinti séma.
-- Kimenet:      új oszlopok az ocr_attempts táblán, index.
-- Korlátozások:
--   * Az ocr_attempts APPEND-ONLY (0001 trigger): a kiválasztás és a jelzések
--     a beszúráskor dőlnek el, utólag nem módosíthatók; új futás új sorokat ad.
--   * A régió a képkocka pixelkoordinátájában értendő (nem a kivágáséban).
-- =============================================================================

ALTER TABLE ocr_attempts ADD COLUMN job_id TEXT REFERENCES jobs(job_id);
ALTER TABLE ocr_attempts ADD COLUMN region_kind TEXT
    CHECK (region_kind IS NULL OR region_kind IN ('body', 'sender', 'footer', 'quote'));
ALTER TABLE ocr_attempts ADD COLUMN region_x INTEGER;
ALTER TABLE ocr_attempts ADD COLUMN region_y INTEGER;
ALTER TABLE ocr_attempts ADD COLUMN region_width INTEGER;
ALTER TABLE ocr_attempts ADD COLUMN region_height INTEGER;
-- Az előfeldolgozási változat neve (pl. 'gray_norm'); a lépések és a
-- származtatott kép lenyomata a preprocessing_json-ban.
ALTER TABLE ocr_attempts ADD COLUMN variant TEXT;
ALTER TABLE ocr_attempts ADD COLUMN status TEXT
    CHECK (status IS NULL OR status IN ('ok', 'empty', 'error'));
ALTER TABLE ocr_attempts ADD COLUMN error_code TEXT;
-- 1: a régióhoz kiválasztott kísérlet (azonos motoron belül a legnagyobb
-- átlagos bizonyosságú); a többi kísérlet is megmarad (összevetéshez).
ALTER TABLE ocr_attempts ADD COLUMN selected INTEGER
    CHECK (selected IS NULL OR selected IN (0, 1));
-- Review-jelzések JSON listaként (pl. ["low_confidence", "pictographs"]).
ALTER TABLE ocr_attempts ADD COLUMN flags_json TEXT;
CREATE INDEX ix_ocr_attempts_job ON ocr_attempts(job_id);
