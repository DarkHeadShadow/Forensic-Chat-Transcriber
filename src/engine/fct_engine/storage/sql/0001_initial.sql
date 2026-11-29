-- =============================================================================
-- FCT ügyadatbázis – 0001: kezdeti séma
--
-- Cél:          a plan.md 5. szakaszában felsorolt összes tábla, valamint a
--               15. szakasz review adatmodellje (M1-ben előkészítve).
-- Felelősség:   táblák, idegen kulcsok, indexek, FTS5 keresőtáblák és az
--               append-only / változtathatatlansági triggerek.
-- Bemenet:      üres SQLite adatbázis (a schema_migrations táblát a
--               migrációs motor hozza létre).
-- Kimenet:      a teljes séma; a migrációs motor ugyanabban a tranzakcióban
--               rögzíti a verziót és az ellenőrzőösszeget.
-- Korlátozások:
--   * A migráció alkalmazás után NEM módosítható: a motor SHA-256 ellenőrző-
--     összeggel ismeri fel a megváltozott migrációs fájlt. Séma-változás
--     csak új, magasabb sorszámú migrációval történhet.
--   * Azonosítók: UUID szövegként (TEXT); idő: ISO 8601 UTC 'Z' utótaggal.
--   * A triggerek alkalmazásszintű védelmet adnak, nem kriptográfiai
--     garanciát: aki közvetlenül hozzáfér a fájlhoz, eldobhatja őket. Ezt a
--     hash-láncolt audit teszi észlelhetővé (plan.md 5. szakasz).
-- =============================================================================

-- -----------------------------------------------------------------------------
-- Ügy. Egy adatbázis pontosan egy ügyet tartalmaz; a tábla mégis önálló,
-- hogy minden rekord explicit ügyhöz kötődjön (export, egyesítés később).
-- -----------------------------------------------------------------------------
CREATE TABLE cases (
    case_id         TEXT PRIMARY KEY,
    name            TEXT,
    created_utc     TEXT NOT NULL,
    created_by      TEXT NOT NULL,
    engine_version  TEXT NOT NULL
);

-- -----------------------------------------------------------------------------
-- Bizonyíték (forrásfájl munkapéldánya). A hash, a méret és az eredeti név
-- import után nem változhat (lásd trigger lent); csak az integritás-állapot
-- frissülhet a verify futásakor.
-- -----------------------------------------------------------------------------
CREATE TABLE evidence (
    evidence_id         TEXT PRIMARY KEY,
    case_id             TEXT NOT NULL REFERENCES cases(case_id),
    original_filename   TEXT NOT NULL,
    -- Az eredeti forrás abszolút útvonala az import pillanatában; a
    -- '--check-source' ellenőrzéshez. Ügyadat, ezért csak itt tároljuk.
    source_path         TEXT NOT NULL,
    -- A munkapéldány útvonala az ügymappához képest, '/' elválasztóval.
    stored_relpath      TEXT NOT NULL UNIQUE,
    size_bytes          INTEGER NOT NULL CHECK (size_bytes > 0),
    sha256              TEXT NOT NULL CHECK (length(sha256) = 64),
    sha512              TEXT CHECK (sha512 IS NULL OR length(sha512) = 128),
    media_kind          TEXT NOT NULL CHECK (media_kind IN ('video', 'image')),
    -- Az ffprobe nyers JSON kimenete kanonikus (rendezett kulcsú) alakban.
    ffprobe_json        TEXT NOT NULL,
    imported_utc        TEXT NOT NULL,
    imported_by         TEXT NOT NULL,
    engine_version      TEXT NOT NULL,
    pipeline_id         TEXT NOT NULL,
    -- VALID: utolsó ellenőrzéskor egyezett; INVALID: eltérés vagy hiány →
    -- export tiltott (plan.md 5. szakasz).
    integrity_status    TEXT NOT NULL DEFAULT 'VALID'
                        CHECK (integrity_status IN ('VALID', 'INVALID')),
    last_verified_utc   TEXT,
    -- Ugyanaz a tartalom egy ügyben csak egyszer szerepelhet (duplikált import).
    UNIQUE (case_id, sha256)
);
CREATE INDEX ix_evidence_case ON evidence(case_id);

-- -----------------------------------------------------------------------------
-- Feldolgozási feladat. Az idempotens újrafuttatás kulcsa: evidence +
-- pipeline + konfiguráció + modell hash (plan.md 6.6).
-- -----------------------------------------------------------------------------
CREATE TABLE jobs (
    job_id          TEXT PRIMARY KEY,
    case_id         TEXT NOT NULL REFERENCES cases(case_id),
    evidence_id     TEXT REFERENCES evidence(evidence_id),
    kind            TEXT NOT NULL,
    status          TEXT NOT NULL CHECK (status IN
                        ('PENDING', 'RUNNING', 'SUCCEEDED', 'PARTIAL', 'FAILED', 'CANCELLED')),
    pipeline_id     TEXT NOT NULL,
    config_sha256   TEXT NOT NULL,
    model_sha256    TEXT,
    created_utc     TEXT NOT NULL,
    started_utc     TEXT,
    finished_utc    TEXT,
    error_code      TEXT,
    error_message   TEXT
);
CREATE INDEX ix_jobs_evidence ON jobs(evidence_id);

-- -----------------------------------------------------------------------------
-- Mentett képkocka. A PTS egész szám time_base törttel; hiányzó PTS külön
-- állapot, nem számolunk sorszám/FPS alapján hamis pontosságot (plan.md 5.).
-- -----------------------------------------------------------------------------
CREATE TABLE frames (
    frame_id            TEXT PRIMARY KEY,
    evidence_id         TEXT NOT NULL REFERENCES evidence(evidence_id),
    job_id              TEXT REFERENCES jobs(job_id),
    stream_index        INTEGER NOT NULL,
    decode_index        INTEGER NOT NULL,
    pts                 INTEGER,
    pts_status          TEXT NOT NULL CHECK (pts_status IN ('present', 'missing')),
    time_base_num       INTEGER,
    time_base_den       INTEGER,
    video_position_us   INTEGER,
    width               INTEGER NOT NULL CHECK (width > 0),
    height              INTEGER NOT NULL CHECK (height > 0),
    rotation_deg        INTEGER NOT NULL DEFAULT 0,
    png_relpath         TEXT,
    sha256              TEXT CHECK (sha256 IS NULL OR length(sha256) = 64),
    selection_reason    TEXT NOT NULL,
    sharpness_score     REAL,
    -- Konzisztencia: ha van PTS, akkor kell time_base is.
    CHECK (pts_status = 'missing' OR (pts IS NOT NULL AND time_base_den > 0)),
    UNIQUE (evidence_id, stream_index, decode_index)
);
CREATE INDEX ix_frames_evidence_position ON frames(evidence_id, video_position_us);

-- -----------------------------------------------------------------------------
-- Beszélgetés-szegmens. Vágás vagy chatváltás külön szegmens (plan.md 6.5).
-- -----------------------------------------------------------------------------
CREATE TABLE conversations (
    conversation_id     TEXT PRIMARY KEY,
    case_id             TEXT NOT NULL REFERENCES cases(case_id),
    evidence_id         TEXT REFERENCES evidence(evidence_id),
    segment_index       INTEGER NOT NULL DEFAULT 0,
    layout_profile      TEXT,
    layout_version      TEXT,
    title_raw           TEXT
);
CREATE INDEX ix_conversations_evidence ON conversations(evidence_id);

-- -----------------------------------------------------------------------------
-- Résztvevő. Nem azonosítunk személyt buborékpozícióból; csak a látható
-- címkét rögzítjük, a vizsgáló által igazolt érték külön mező.
-- -----------------------------------------------------------------------------
CREATE TABLE participants (
    participant_id      TEXT PRIMARY KEY,
    conversation_id     TEXT NOT NULL REFERENCES conversations(conversation_id),
    label_raw           TEXT,
    label_verified      TEXT
);

-- -----------------------------------------------------------------------------
-- Nyers megfigyelés: egy buborék egy képkockán. APPEND-ONLY: nem írható
-- felül és nem törölhető (plan.md 5. és 15. szakasz).
-- A bbox az eredeti, orientált képkocka pixelkoordinátájában értendő.
-- -----------------------------------------------------------------------------
CREATE TABLE observations (
    observation_id      TEXT PRIMARY KEY,
    frame_id            TEXT NOT NULL REFERENCES frames(frame_id),
    conversation_id     TEXT REFERENCES conversations(conversation_id),
    bbox_x              INTEGER NOT NULL CHECK (bbox_x >= 0),
    bbox_y              INTEGER NOT NULL CHECK (bbox_y >= 0),
    bbox_width          INTEGER NOT NULL CHECK (bbox_width > 0),
    bbox_height         INTEGER NOT NULL CHECK (bbox_height > 0),
    crop_relpath        TEXT,
    crop_sha256         TEXT CHECK (crop_sha256 IS NULL OR length(crop_sha256) = 64),
    layout_profile      TEXT NOT NULL,
    layout_version      TEXT NOT NULL,
    direction           TEXT NOT NULL CHECK (direction IN ('incoming', 'outgoing', 'unknown')),
    sender_label_raw    TEXT,
    text_raw            TEXT,
    displayed_time_raw  TEXT,
    date_raw            TEXT,
    is_partial_top      INTEGER NOT NULL DEFAULT 0 CHECK (is_partial_top IN (0, 1)),
    is_partial_bottom   INTEGER NOT NULL DEFAULT 0 CHECK (is_partial_bottom IN (0, 1)),
    is_quote            INTEGER NOT NULL DEFAULT 0 CHECK (is_quote IN (0, 1)),
    created_utc         TEXT NOT NULL
);
CREATE INDEX ix_observations_frame ON observations(frame_id);

-- -----------------------------------------------------------------------------
-- OCR kísérlet. APPEND-ONLY. A confidence motoronként eltérő skálájú, ezért
-- nullable, és nem hasonlítható közvetlenül (plan.md 6.4).
-- -----------------------------------------------------------------------------
CREATE TABLE ocr_attempts (
    ocr_attempt_id      TEXT PRIMARY KEY,
    observation_id      TEXT NOT NULL REFERENCES observations(observation_id),
    engine              TEXT NOT NULL,
    engine_version      TEXT NOT NULL,
    model_sha256        TEXT,
    languages           TEXT NOT NULL,
    config_json         TEXT NOT NULL,
    preprocessing_json  TEXT NOT NULL,
    text                TEXT,
    boxes_json          TEXT,
    confidence          REAL,
    duration_ms         INTEGER,
    created_utc         TEXT NOT NULL
);
CREATE INDEX ix_ocr_attempts_observation ON ocr_attempts(observation_id);

-- -----------------------------------------------------------------------------
-- Rekonstruált üzenet: a megjelenített (munka)állapot. A 'revision' az
-- optimistic concurrency alapja (plan.md 15. szakasz): minden review
-- módosítás eggyel növeli, elavult revízióval érkező módosítás elutasítandó.
-- -----------------------------------------------------------------------------
CREATE TABLE messages (
    message_id              TEXT PRIMARY KEY,
    conversation_id         TEXT NOT NULL REFERENCES conversations(conversation_id),
    order_index             INTEGER NOT NULL,
    direction               TEXT NOT NULL CHECK (direction IN ('incoming', 'outgoing', 'unknown')),
    participant_id          TEXT REFERENCES participants(participant_id),
    sender_label            TEXT,
    text_candidate          TEXT,
    text_verified           TEXT,
    review_status           TEXT NOT NULL DEFAULT 'unreviewed' CHECK (review_status IN
                                ('unreviewed', 'needs_review', 'verified',
                                 'corrected', 'unreadable', 'excluded')),
    is_partial              INTEGER NOT NULL DEFAULT 0 CHECK (is_partial IN (0, 1)),
    timestamp_raw           TEXT,
    timestamp_normalized    TEXT,
    timestamp_status        TEXT NOT NULL DEFAULT 'unknown'
                            CHECK (timestamp_status IN ('observed', 'inferred', 'unknown')),
    attachment_note         TEXT,
    -- reconstructed: a pipeline hozta létre; manual: vizsgáló vette fel, de
    -- forráshoz kötötten (message_sources kötelező, alkalmazásszinten).
    origin                  TEXT NOT NULL DEFAULT 'reconstructed'
                            CHECK (origin IN ('reconstructed', 'manual')),
    revision                INTEGER NOT NULL DEFAULT 1 CHECK (revision >= 1),
    created_utc             TEXT NOT NULL,
    updated_utc             TEXT NOT NULL
);
CREATE INDEX ix_messages_conversation_order ON messages(conversation_id, order_index);
CREATE INDEX ix_messages_review_status ON messages(review_status);

-- -----------------------------------------------------------------------------
-- Üzenet ↔ megfigyelés kapcsolat. Egy üzenet több megfigyelésből állhat
-- (görgetés, részleges darabok); minden forráskapcsolat megmarad.
-- -----------------------------------------------------------------------------
CREATE TABLE message_sources (
    message_id          TEXT NOT NULL REFERENCES messages(message_id),
    observation_id      TEXT NOT NULL REFERENCES observations(observation_id),
    role                TEXT NOT NULL DEFAULT 'primary'
                        CHECK (role IN ('primary', 'partial', 'repeat_view')),
    created_utc         TEXT NOT NULL,
    PRIMARY KEY (message_id, observation_id)
);
CREATE INDEX ix_message_sources_observation ON message_sources(observation_id);

-- -----------------------------------------------------------------------------
-- Review esemény. APPEND-ONLY. Visszavonás új eseményként ('revert').
-- -----------------------------------------------------------------------------
CREATE TABLE review_events (
    review_event_id         TEXT PRIMARY KEY,
    message_id              TEXT NOT NULL REFERENCES messages(message_id),
    event_type              TEXT NOT NULL CHECK (event_type IN
                                ('update', 'approve', 'add', 'merge', 'split',
                                 'reorder', 'exclude', 'revert')),
    field                   TEXT,
    old_value_json          TEXT,
    new_value_json          TEXT,
    reason                  TEXT,
    examiner                TEXT NOT NULL,
    created_utc             TEXT NOT NULL,
    source_frame_id         TEXT REFERENCES frames(frame_id),
    source_observation_id   TEXT REFERENCES observations(observation_id),
    revision_before         INTEGER NOT NULL,
    revision_after          INTEGER NOT NULL,
    CHECK (revision_after = revision_before + 1)
);
CREATE INDEX ix_review_events_message ON review_events(message_id);

-- -----------------------------------------------------------------------------
-- Lefedettségi hiány (gap): ok, videóintervallum, bizonytalanság (plan.md 5.).
-- -----------------------------------------------------------------------------
CREATE TABLE gaps (
    gap_id              TEXT PRIMARY KEY,
    evidence_id         TEXT NOT NULL REFERENCES evidence(evidence_id),
    conversation_id     TEXT REFERENCES conversations(conversation_id),
    reason              TEXT NOT NULL,
    start_us            INTEGER,
    end_us              INTEGER,
    uncertainty         TEXT,
    created_utc         TEXT NOT NULL,
    CHECK (start_us IS NULL OR end_us IS NULL OR end_us >= start_us)
);
CREATE INDEX ix_gaps_evidence ON gaps(evidence_id);

-- -----------------------------------------------------------------------------
-- Látható csatolmány leírása, forrásmegfigyeléshez kötve.
-- -----------------------------------------------------------------------------
CREATE TABLE attachments (
    attachment_id           TEXT PRIMARY KEY,
    observation_id          TEXT NOT NULL REFERENCES observations(observation_id),
    message_id              TEXT REFERENCES messages(message_id),
    kind                    TEXT NOT NULL,
    description_raw         TEXT,
    description_verified    TEXT
);

-- -----------------------------------------------------------------------------
-- Audit napló, hash-lánccal. APPEND-ONLY. A 'seq' AUTOINCREMENT, így a
-- sorszám sosem használódik újra; a lánc a previous_hash/event_hash párokon
-- keresztül manipulációjelző (nem változtathatatlansági garancia).
-- -----------------------------------------------------------------------------
CREATE TABLE audit_events (
    seq             INTEGER PRIMARY KEY AUTOINCREMENT,
    event_id        TEXT NOT NULL UNIQUE,
    occurred_utc    TEXT NOT NULL,
    actor           TEXT NOT NULL,
    action          TEXT NOT NULL,
    object_id       TEXT,
    details_json    TEXT NOT NULL,
    previous_hash   TEXT NOT NULL CHECK (length(previous_hash) = 64),
    event_hash      TEXT NOT NULL UNIQUE CHECK (length(event_hash) = 64)
);

-- -----------------------------------------------------------------------------
-- Export napló. A manifest hash-e a kiadott fájlok ellenőrzéséhez (plan.md 8.).
-- -----------------------------------------------------------------------------
CREATE TABLE exports (
    export_id           TEXT PRIMARY KEY,
    case_id             TEXT NOT NULL REFERENCES cases(case_id),
    format              TEXT NOT NULL,
    variant             TEXT NOT NULL,
    output_relpath      TEXT NOT NULL,
    manifest_sha256     TEXT CHECK (manifest_sha256 IS NULL OR length(manifest_sha256) = 64),
    settings_json       TEXT NOT NULL,
    is_partial          INTEGER NOT NULL DEFAULT 0 CHECK (is_partial IN (0, 1)),
    created_utc         TEXT NOT NULL,
    created_by          TEXT NOT NULL
);

-- -----------------------------------------------------------------------------
-- Teljes szöveges keresés (FTS5). Két külön tábla, mert a tokenizáló
-- táblaszintű: az egyik ékezethű ('őr' ≠ 'or'), a másik ékezetfüggetlen
-- (remove_diacritics 2). A plan.md 5. szakasza szerint mindkét keresési mód
-- külön tesztelendő. Az indexet az alkalmazás tartja karban (M5–M6): a
-- jóváhagyott szöveget, ennek hiányában az OCR jelöltet indexeli, a 'source'
-- oszlop jelöli, melyik került be.
-- -----------------------------------------------------------------------------
CREATE VIRTUAL TABLE messages_fts USING fts5(
    message_id UNINDEXED,
    source UNINDEXED,
    body,
    tokenize = 'unicode61 remove_diacritics 0'
);
CREATE VIRTUAL TABLE messages_fts_folded USING fts5(
    message_id UNINDEXED,
    source UNINDEXED,
    body,
    tokenize = 'unicode61 remove_diacritics 2'
);

-- =============================================================================
-- Védelmi triggerek
-- =============================================================================

-- Append-only táblák: módosítás és törlés tiltott.
CREATE TRIGGER trg_audit_events_no_update BEFORE UPDATE ON audit_events
BEGIN SELECT RAISE(ABORT, 'audit_events is append-only'); END;
CREATE TRIGGER trg_audit_events_no_delete BEFORE DELETE ON audit_events
BEGIN SELECT RAISE(ABORT, 'audit_events is append-only'); END;

CREATE TRIGGER trg_observations_no_update BEFORE UPDATE ON observations
BEGIN SELECT RAISE(ABORT, 'observations are append-only'); END;
CREATE TRIGGER trg_observations_no_delete BEFORE DELETE ON observations
BEGIN SELECT RAISE(ABORT, 'observations are append-only'); END;

CREATE TRIGGER trg_ocr_attempts_no_update BEFORE UPDATE ON ocr_attempts
BEGIN SELECT RAISE(ABORT, 'ocr_attempts are append-only'); END;
CREATE TRIGGER trg_ocr_attempts_no_delete BEFORE DELETE ON ocr_attempts
BEGIN SELECT RAISE(ABORT, 'ocr_attempts are append-only'); END;

CREATE TRIGGER trg_review_events_no_update BEFORE UPDATE ON review_events
BEGIN SELECT RAISE(ABORT, 'review_events are append-only'); END;
CREATE TRIGGER trg_review_events_no_delete BEFORE DELETE ON review_events
BEGIN SELECT RAISE(ABORT, 'review_events are append-only'); END;

-- Bizonyíték: nem törölhető, és az azonosító adatai nem változhatnak.
-- Csak az integrity_status és a last_verified_utc frissülhet.
CREATE TRIGGER trg_evidence_no_delete BEFORE DELETE ON evidence
BEGIN SELECT RAISE(ABORT, 'evidence records cannot be deleted'); END;
CREATE TRIGGER trg_evidence_identity_immutable
BEFORE UPDATE OF evidence_id, case_id, original_filename, source_path, stored_relpath,
                 size_bytes, sha256, sha512, media_kind, ffprobe_json, imported_utc,
                 imported_by, engine_version, pipeline_id
ON evidence
BEGIN SELECT RAISE(ABORT, 'evidence identity fields are immutable'); END;
