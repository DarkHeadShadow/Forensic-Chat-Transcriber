-- =============================================================================
-- FCT ügyadatbázis – 0007: AI-javaslatok elkülönített tárolása (M10)
--
-- Cél:          az opcionális AI OCR (pl. MiniCPM-OCR) kimenete csak
--               elkülönített JAVASLAT lehet, forrással, modellverzióval,
--               modell-lenyomattal és review státusszal (plan.md 14. szakasz,
--               M10). A javaslat soha nem írja felül a nyers OCR-t
--               (messages.text_candidate) és a vizsgálói javítást
--               (messages.text_verified).
-- Bemenet:      0006 szerinti séma.
-- Kimenet:      ai_suggestions (APPEND-ONLY) és ai_suggestion_decisions
--               (APPEND-ONLY) tábla, indexek, védő triggerek.
-- Korlátozások:
--   * A javaslat elfogadása NEM automatikus: a vizsgáló dönt, és az
--     elfogadás a szokásos review „update” eseményen át kerül a
--     text_verified mezőbe (mentés ≠ jóváhagyás). A döntés sorában a
--     létrejött review esemény azonosítója szerepel.
--   * Mindkét tábla append-only: az új döntés új sor, a javaslat állapota
--     mindig a legutolsó döntés (vagy 'pending', ha nincs döntés).
--   * A javaslat szövege chat tartalom: az audit naplóba nem kerül, csak az
--     azonosítók és a modell-lenyomat.
-- =============================================================================

-- -----------------------------------------------------------------------------
-- Egy AI-futás egy kivágásra adott kimenete. Egy üzenethez több javaslat is
-- tartozhat (több forrásnézet, több modell, ismételt futás).
-- -----------------------------------------------------------------------------
CREATE TABLE ai_suggestions (
    suggestion_id       TEXT PRIMARY KEY,
    -- A futást összefogó azonosító (egy `ai suggest` hívás).
    run_id              TEXT NOT NULL,
    message_id          TEXT NOT NULL REFERENCES messages(message_id),
    -- A forrás: a megfigyelés, amelynek törzsrégióját a modell látta.
    observation_id      TEXT NOT NULL REFERENCES observations(observation_id),
    -- A modellnek átadott kép (a törzsrégió, a lábléc letakarásával) SHA-256
    -- lenyomata: a bemenet a képkockából újra előállítható és ellenőrizhető.
    input_sha256        TEXT NOT NULL CHECK (length(input_sha256) = 64),
    -- A törzsrégió a képkocka pixelkoordinátáiban.
    region_x            INTEGER NOT NULL,
    region_y            INTEGER NOT NULL,
    region_width        INTEGER NOT NULL CHECK (region_width > 0),
    region_height       INTEGER NOT NULL CHECK (region_height > 0),
    -- Adapter neve (pl. 'minicpm-ocr'), a futtató (pl. 'ollama 0.13.1') és a
    -- modell neve, valamint a futtató által közölt modell-lenyomat (digest).
    engine              TEXT NOT NULL,
    runtime_version     TEXT NOT NULL,
    model_name          TEXT NOT NULL,
    model_digest        TEXT NOT NULL,
    -- A pontos prompt és a mintavételi paraméterek lenyomata/leírása
    -- (reprodukálhatóság: ugyanaz a modell + prompt + paraméter + kép).
    prompt_sha256       TEXT NOT NULL CHECK (length(prompt_sha256) = 64),
    params_json         TEXT NOT NULL,
    -- A modell nyers kimenete (NULL, ha hiba történt).
    text                TEXT,
    -- A javaslat összevetése a munkaváltozat szövegével a létrehozáskor:
    -- 'same' (azonos), 'different', 'error'.
    comparison          TEXT NOT NULL CHECK (comparison IN ('same', 'different', 'error')),
    -- Gyanújelzések JSON listaként (pl. ["repetition", "prompt_echo",
    -- "truncated", "text_where_ocr_empty"]). A jelzett javaslat is megmarad.
    flags_json          TEXT NOT NULL,
    status              TEXT NOT NULL CHECK (status IN ('ok', 'empty', 'error')),
    error_code          TEXT,
    duration_ms         INTEGER,
    examiner            TEXT NOT NULL,
    created_utc         TEXT NOT NULL
);
CREATE INDEX ix_ai_suggestions_message ON ai_suggestions(message_id);
CREATE INDEX ix_ai_suggestions_run ON ai_suggestions(run_id);

CREATE TRIGGER trg_ai_suggestions_no_update BEFORE UPDATE ON ai_suggestions
BEGIN SELECT RAISE(ABORT, 'ai_suggestions is append-only'); END;
CREATE TRIGGER trg_ai_suggestions_no_delete BEFORE DELETE ON ai_suggestions
BEGIN SELECT RAISE(ABORT, 'ai_suggestions is append-only'); END;

-- -----------------------------------------------------------------------------
-- Vizsgálói döntés egy javaslatról. 'accepted': a (esetleg szerkesztett)
-- szöveg review „update” eseménnyel a text_verified mezőbe került;
-- 'rejected': elutasítva, semmi nem változott.
-- -----------------------------------------------------------------------------
CREATE TABLE ai_suggestion_decisions (
    decision_id         TEXT PRIMARY KEY,
    suggestion_id       TEXT NOT NULL REFERENCES ai_suggestions(suggestion_id),
    decision            TEXT NOT NULL CHECK (decision IN ('accepted', 'rejected')),
    -- Elfogadásnál a létrejött review esemény (kötelező), elutasításnál NULL.
    review_event_id     TEXT REFERENCES review_events(review_event_id),
    -- Elfogadásnál 1, ha a vizsgáló a javaslatot szerkesztve vette át.
    edited              INTEGER NOT NULL DEFAULT 0 CHECK (edited IN (0, 1)),
    reason              TEXT NOT NULL,
    examiner            TEXT NOT NULL,
    created_utc         TEXT NOT NULL,
    CHECK ((decision = 'accepted') = (review_event_id IS NOT NULL))
);
CREATE INDEX ix_ai_decisions_suggestion ON ai_suggestion_decisions(suggestion_id);

CREATE TRIGGER trg_ai_decisions_no_update BEFORE UPDATE ON ai_suggestion_decisions
BEGIN SELECT RAISE(ABORT, 'ai_suggestion_decisions is append-only'); END;
CREATE TRIGGER trg_ai_decisions_no_delete BEFORE DELETE ON ai_suggestion_decisions
BEGIN SELECT RAISE(ABORT, 'ai_suggestion_decisions is append-only'); END;
