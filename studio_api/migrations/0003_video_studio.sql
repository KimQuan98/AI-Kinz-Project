-- AI Kinz Studio — migration 0003: Video Studio (Phase 3). Additive only.
-- Same rules as 0001: composite (id, owner_user_id) keys, so no row can point
-- at another user's data.

-- A sequence = one edit. timeline_json is the validated, normalised document
-- (studio_api/video/timeline.py); revision increases by one on every save.
CREATE TABLE sequences (
  id             TEXT    PRIMARY KEY CHECK (length(id) = 32),
  owner_user_id  INTEGER NOT NULL CHECK (owner_user_id > 0),
  project_id     TEXT    NOT NULL,
  name           TEXT    NOT NULL CHECK (length(trim(name)) BETWEEN 1 AND 120),
  timeline_json  TEXT    NOT NULL,
  revision       INTEGER NOT NULL CHECK (revision >= 1),
  schema_version INTEGER NOT NULL CHECK (schema_version >= 1),
  duration_us    INTEGER NOT NULL CHECK (duration_us >= 0),
  created_at     TEXT    NOT NULL,
  updated_at     TEXT    NOT NULL,
  deleted_at     TEXT,
  UNIQUE (id, owner_user_id),
  FOREIGN KEY (project_id, owner_user_id) REFERENCES projects(id, owner_user_id)
);

-- Every saved revision, immutable. Jobs (render, preview, plans) read these
-- rows, never sequences.timeline_json, so later edits cannot change their input.
CREATE TABLE sequence_revisions (
  sequence_id    TEXT    NOT NULL,
  owner_user_id  INTEGER NOT NULL CHECK (owner_user_id > 0),
  revision       INTEGER NOT NULL CHECK (revision >= 1),
  timeline_json  TEXT    NOT NULL,
  reason         TEXT    NOT NULL CHECK (reason IN ('create','autosave','manual','plan','restore',
                                                    'duplicate','keep_mine')),
  label          TEXT    CHECK (label IS NULL OR length(label) <= 120),
  pinned         INTEGER NOT NULL DEFAULT 0 CHECK (pinned IN (0,1)),
  created_at     TEXT    NOT NULL,
  PRIMARY KEY (sequence_id, revision),
  FOREIGN KEY (sequence_id, owner_user_id) REFERENCES sequences(id, owner_user_id)
);

CREATE TRIGGER sequence_revisions_immutable
BEFORE UPDATE OF sequence_id, owner_user_id, revision, timeline_json, reason, created_at
ON sequence_revisions
BEGIN
  SELECT RAISE(ABORT, 'sequence revisions are immutable');
END;

CREATE TRIGGER sequence_revisions_stay_pinned
BEFORE UPDATE OF pinned ON sequence_revisions
WHEN OLD.pinned = 1 AND NEW.pinned = 0
BEGIN
  SELECT RAISE(ABORT, 'a pinned revision cannot be unpinned');
END;

CREATE TRIGGER sequence_revisions_keep_pinned
BEFORE DELETE ON sequence_revisions
WHEN OLD.pinned = 1
BEGIN
  SELECT RAISE(ABORT, 'a pinned revision cannot be deleted');
END;

-- Media used by the current revision of a sequence (rebuilt on every save):
-- database-level integrity for "used in N sequences" and render inputs.
CREATE TABLE sequence_media (
  sequence_id    TEXT    NOT NULL,
  owner_user_id  INTEGER NOT NULL CHECK (owner_user_id > 0),
  media_id       TEXT    NOT NULL,
  PRIMARY KEY (sequence_id, media_id),
  FOREIGN KEY (sequence_id, owner_user_id) REFERENCES sequences(id, owner_user_id),
  FOREIGN KEY (media_id, owner_user_id)    REFERENCES media_assets(id, owner_user_id)
);

-- Regenerable caches of a media item (proxy, filmstrip, waveform). Not user
-- media: never listed in the library or among versions.
CREATE TABLE media_derivatives (
  id              TEXT    PRIMARY KEY CHECK (length(id) = 32),
  owner_user_id   INTEGER NOT NULL CHECK (owner_user_id > 0),
  media_id        TEXT    NOT NULL,
  kind            TEXT    NOT NULL CHECK (kind IN ('proxy','filmstrip','waveform')),
  storage_relpath TEXT    NOT NULL UNIQUE,
  params_json     TEXT    NOT NULL DEFAULT '{}',
  size_bytes      INTEGER NOT NULL CHECK (size_bytes >= 0),
  job_id          TEXT,
  created_at      TEXT    NOT NULL,
  UNIQUE (id, owner_user_id),
  FOREIGN KEY (media_id, owner_user_id) REFERENCES media_assets(id, owner_user_id),
  FOREIGN KEY (job_id, owner_user_id)   REFERENCES jobs(id, owner_user_id)
);

CREATE TABLE video_analyses (
  id               TEXT    PRIMARY KEY CHECK (length(id) = 32),
  owner_user_id    INTEGER NOT NULL CHECK (owner_user_id > 0),
  media_id         TEXT    NOT NULL,
  analyzer_version INTEGER NOT NULL CHECK (analyzer_version >= 1),
  result_json      TEXT    NOT NULL,
  created_at       TEXT    NOT NULL,
  UNIQUE (media_id, analyzer_version),
  FOREIGN KEY (media_id, owner_user_id) REFERENCES media_assets(id, owner_user_id)
);

CREATE TABLE transcripts (
  id            TEXT    PRIMARY KEY CHECK (length(id) = 32),
  owner_user_id INTEGER NOT NULL CHECK (owner_user_id > 0),
  media_id      TEXT    NOT NULL,
  engine        TEXT    NOT NULL CHECK (length(engine) BETWEEN 1 AND 40),
  model         TEXT    NOT NULL CHECK (length(model) BETWEEN 1 AND 60),
  language      TEXT,
  result_json   TEXT    NOT NULL,
  created_at    TEXT    NOT NULL,
  FOREIGN KEY (media_id, owner_user_id) REFERENCES media_assets(id, owner_user_id)
);

-- A finished render always names the immutable revision it was made from.
CREATE TABLE renders (
  id              TEXT    PRIMARY KEY CHECK (length(id) = 32),
  owner_user_id   INTEGER NOT NULL CHECK (owner_user_id > 0),
  sequence_id     TEXT    NOT NULL,
  revision        INTEGER NOT NULL,
  settings_json   TEXT    NOT NULL,
  job_id          TEXT,
  output_media_id TEXT,
  created_at      TEXT    NOT NULL,
  UNIQUE (id, owner_user_id),
  FOREIGN KEY (sequence_id, owner_user_id)   REFERENCES sequences(id, owner_user_id),
  FOREIGN KEY (sequence_id, revision)        REFERENCES sequence_revisions(sequence_id, revision),
  FOREIGN KEY (job_id, owner_user_id)        REFERENCES jobs(id, owner_user_id),
  FOREIGN KEY (output_media_id, owner_user_id) REFERENCES media_assets(id, owner_user_id)
);

-- Jobs whose result is data (analysis, transcript, preview key) keep a short
-- summary here; their full result lives in the tables above.
ALTER TABLE jobs ADD COLUMN result_json TEXT;

CREATE INDEX ix_sequences_project    ON sequences(project_id, owner_user_id, updated_at);
CREATE INDEX ix_seq_revisions_seq    ON sequence_revisions(sequence_id, owner_user_id, created_at);
CREATE INDEX ix_sequence_media_media ON sequence_media(media_id, owner_user_id);
CREATE INDEX ix_derivatives_media    ON media_derivatives(media_id, owner_user_id, kind);
CREATE INDEX ix_video_analyses_media ON video_analyses(media_id, owner_user_id);
CREATE INDEX ix_transcripts_media    ON transcripts(media_id, owner_user_id);
CREATE INDEX ix_renders_sequence     ON renders(sequence_id, owner_user_id, created_at);
CREATE INDEX ix_jobs_owner_started   ON jobs(owner_user_id, started_at);
