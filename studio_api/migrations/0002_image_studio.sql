-- AI Kinz Studio — migration 0002: Image Studio (Phase 2). Additive only.

-- Cached image analysis results (one per media item and analyzer version).
CREATE TABLE image_analyses (
  id               TEXT    PRIMARY KEY CHECK (length(id) = 32),
  owner_user_id    INTEGER NOT NULL CHECK (owner_user_id > 0),
  media_id         TEXT    NOT NULL,
  analyzer_version INTEGER NOT NULL CHECK (analyzer_version >= 1),
  result_json      TEXT    NOT NULL,
  created_at       TEXT    NOT NULL,
  UNIQUE (media_id, analyzer_version),
  FOREIGN KEY (media_id, owner_user_id) REFERENCES media_assets(id, owner_user_id)
);

-- Versions can be removed from a project (soft delete; files stay on disk).
ALTER TABLE versions ADD COLUMN deleted_at TEXT;

CREATE INDEX ix_versions_source  ON versions(source_media_id, owner_user_id);
CREATE INDEX ix_analyses_media   ON image_analyses(media_id, owner_user_id);
