-- =============================================================================
-- FCT ügyadatbázis – 0005: rekonstrukció (M5)
--
-- Cél:          a rekonstruált üzenetek és szegmensek feladathoz kötése, a
--               rekonstrukciós review-jelzések tárolása, valamint a
--               dátumelválasztók OCR-szövege (dátumváltás, időbélyeg-kontextus).
-- Bemenet:      0004 szerinti séma.
-- Kimenet:      conversations.job_id, messages.job_id,
--               messages.reconstruction_flags_json, region_ocr tábla.
-- Korlátozások:
--   * A messages tábla NEM append-only: a kézi review (M6–M7) revízióval
--     módosítja; a nyers forrás (observations, ocr_attempts, region_ocr)
--     viszont az.
--   * A rekonstrukció új futása új üzenetsorokat hoz létre (új job_id), a
--     korábbiakat nem írja felül (plan.md 15.: az ismételt futás ne írja
--     felül a korábbi javításokat; az ütközés kezelése M6).
-- =============================================================================

ALTER TABLE conversations ADD COLUMN job_id TEXT REFERENCES jobs(job_id);
ALTER TABLE messages ADD COLUMN job_id TEXT REFERENCES jobs(job_id);
-- A rekonstrukció jelzései (JSON lista), pl. ["ambiguous_alignment", "partial_only"].
ALTER TABLE messages ADD COLUMN reconstruction_flags_json TEXT;
CREATE INDEX ix_messages_job ON messages(job_id);
CREATE INDEX ix_conversations_job ON conversations(job_id);

-- -----------------------------------------------------------------------------
-- Képkocka-szintű régiók (dátumelválasztó) OCR-eredménye. APPEND-ONLY.
-- -----------------------------------------------------------------------------
CREATE TABLE region_ocr (
    region_ocr_id       TEXT PRIMARY KEY,
    region_id           TEXT NOT NULL REFERENCES layout_regions(region_id),
    job_id              TEXT NOT NULL REFERENCES jobs(job_id),
    engine              TEXT NOT NULL,
    engine_version      TEXT NOT NULL,
    model_sha256        TEXT NOT NULL,
    variant             TEXT NOT NULL,
    preprocessing_json  TEXT NOT NULL,
    text                TEXT,
    confidence          REAL,
    status              TEXT NOT NULL CHECK (status IN ('ok', 'empty', 'error')),
    error_code          TEXT,
    created_utc         TEXT NOT NULL
);
CREATE INDEX ix_region_ocr_region ON region_ocr(region_id);
CREATE INDEX ix_region_ocr_job ON region_ocr(job_id);

CREATE TRIGGER trg_region_ocr_no_update BEFORE UPDATE ON region_ocr
BEGIN SELECT RAISE(ABORT, 'region_ocr is append-only'); END;
CREATE TRIGGER trg_region_ocr_no_delete BEFORE DELETE ON region_ocr
BEGIN SELECT RAISE(ABORT, 'region_ocr is append-only'); END;
