-- =============================================================================
-- FCT ügyadatbázis – 0003: layout-felismerés eredményei (M3)
--
-- Cél:          a képkockánkénti layout-elemzés (állapot, téma, nézetablak,
--               figyelmeztetések), valamint a buborékok alrégióinak
--               (szövegsor, idézet, lábléc, feladócímke, reakció, csatolmány,
--               avatar) és a dátumelválasztóknak a tárolása, forrásig
--               visszavezethetően (plan.md 5. és 6.3 szakasz).
-- Bemenet:      0002 szerinti séma.
-- Kimenet:      observations.job_id, frame_layouts, layout_regions táblák.
-- Korlátozások:
--   * Minden új tábla APPEND-ONLY (nyers felismerési eredmény; plan.md 15.:
--     nyers observation nem írható felül és nem törölhető).
--   * Az idézet a buborék ALRÉGIÓJA, nem önálló observation: így nem
--     olvasható be duplán új üzenetként (plan.md 6.3).
--   * Bbox: (x, y, szélesség, magasság) az orientált képkocka pixelében.
-- =============================================================================

-- A buborék-observation létrehozó layout-feladata.
ALTER TABLE observations ADD COLUMN job_id TEXT REFERENCES jobs(job_id);
CREATE INDEX ix_observations_job ON observations(job_id);

-- -----------------------------------------------------------------------------
-- Képkockánkénti layout-eredmény. A status 'unsupported' azt jelenti, hogy a
-- felület nem felel meg a profilnak – ilyenkor nincs buborék-observation.
-- -----------------------------------------------------------------------------
CREATE TABLE frame_layouts (
    frame_layout_id     TEXT PRIMARY KEY,
    frame_id            TEXT NOT NULL REFERENCES frames(frame_id),
    job_id              TEXT NOT NULL REFERENCES jobs(job_id),
    profile             TEXT NOT NULL,
    profile_version     TEXT NOT NULL,
    adapter_version     TEXT NOT NULL,
    status              TEXT NOT NULL
                        CHECK (status IN ('supported', 'uncertain', 'unsupported', 'generic')),
    theme               TEXT NOT NULL CHECK (theme IN ('light', 'dark', 'unknown')),
    viewport_x          INTEGER NOT NULL CHECK (viewport_x >= 0),
    viewport_y          INTEGER NOT NULL CHECK (viewport_y >= 0),
    viewport_width      INTEGER NOT NULL CHECK (viewport_width >= 0),
    viewport_height     INTEGER NOT NULL CHECK (viewport_height >= 0),
    -- A fejléc alsó és a beviteli sáv felső határa (NULL, ha nem ismerhető fel).
    header_bottom       INTEGER,
    composer_top        INTEGER,
    bubble_count        INTEGER NOT NULL CHECK (bubble_count >= 0),
    warnings_json       TEXT NOT NULL,
    created_utc         TEXT NOT NULL,
    UNIQUE (frame_id, job_id)
);
CREATE INDEX ix_frame_layouts_job ON frame_layouts(job_id);

-- -----------------------------------------------------------------------------
-- Layout-régiók. Buborékhoz tartozónál observation_id kitöltött; képkocka-
-- szintű régiónál (dátumelválasztó) NULL. A seq a régió sorszáma a fajtán
-- belül (pl. a szövegsorok fentről lefelé).
-- -----------------------------------------------------------------------------
CREATE TABLE layout_regions (
    region_id           TEXT PRIMARY KEY,
    frame_layout_id     TEXT NOT NULL REFERENCES frame_layouts(frame_layout_id),
    observation_id      TEXT REFERENCES observations(observation_id),
    kind                TEXT NOT NULL CHECK (kind IN
                            ('text_line', 'quote', 'footer', 'sender', 'reaction',
                             'attachment', 'avatar', 'date_separator')),
    seq                 INTEGER NOT NULL CHECK (seq >= 0),
    bbox_x              INTEGER NOT NULL CHECK (bbox_x >= 0),
    bbox_y              INTEGER NOT NULL CHECK (bbox_y >= 0),
    bbox_width          INTEGER NOT NULL CHECK (bbox_width > 0),
    bbox_height         INTEGER NOT NULL CHECK (bbox_height > 0),
    created_utc         TEXT NOT NULL,
    -- Buborék-alrégió csak buborékhoz, dátumelválasztó csak képkockához tartozhat.
    CHECK ((kind = 'date_separator') = (observation_id IS NULL))
);
CREATE INDEX ix_layout_regions_observation ON layout_regions(observation_id);
CREATE INDEX ix_layout_regions_frame_layout ON layout_regions(frame_layout_id);

CREATE TRIGGER trg_frame_layouts_no_update BEFORE UPDATE ON frame_layouts
BEGIN SELECT RAISE(ABORT, 'frame_layouts are append-only'); END;
CREATE TRIGGER trg_frame_layouts_no_delete BEFORE DELETE ON frame_layouts
BEGIN SELECT RAISE(ABORT, 'frame_layouts are append-only'); END;
CREATE TRIGGER trg_layout_regions_no_update BEFORE UPDATE ON layout_regions
BEGIN SELECT RAISE(ABORT, 'layout_regions are append-only'); END;
CREATE TRIGGER trg_layout_regions_no_delete BEFORE DELETE ON layout_regions
BEGIN SELECT RAISE(ABORT, 'layout_regions are append-only'); END;
