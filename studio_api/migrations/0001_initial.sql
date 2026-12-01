-- AI Kinz Studio — migration 0001: projects, media, versions, jobs, settings.
-- Users live in aikinz_users.db (auth.py); owner_user_id refers to users.id there
-- and is always taken from the authenticated session, never from the browser.
-- Composite (id, owner_user_id) keys make cross-owner references impossible.

CREATE TABLE projects (
  id             TEXT    PRIMARY KEY CHECK (length(id) = 32),
  owner_user_id  INTEGER NOT NULL CHECK (owner_user_id > 0),
  name           TEXT    NOT NULL CHECK (length(trim(name)) BETWEEN 1 AND 200),
  kind           TEXT    NOT NULL CHECK (kind IN ('image','video','generation','mixed')),
  cover_media_id TEXT,
  created_at     TEXT    NOT NULL,
  updated_at     TEXT    NOT NULL,
  deleted_at     TEXT,
  UNIQUE (id, owner_user_id),
  FOREIGN KEY (cover_media_id, owner_user_id) REFERENCES media_assets(id, owner_user_id)
);

CREATE TABLE media_assets (
  id                TEXT    PRIMARY KEY CHECK (length(id) = 32),
  owner_user_id     INTEGER NOT NULL CHECK (owner_user_id > 0),
  project_id        TEXT,
  role              TEXT    NOT NULL CHECK (role IN ('original','version','generated','export','asset','proxy')),
  media_type        TEXT    NOT NULL CHECK (media_type IN ('image','video','audio','subtitle')),
  original_filename TEXT,
  storage_relpath   TEXT    NOT NULL UNIQUE,
  mime              TEXT,
  size_bytes        INTEGER NOT NULL CHECK (size_bytes >= 0),
  sha256            TEXT    CHECK (sha256 IS NULL OR length(sha256) = 64),
  width             INTEGER CHECK (width  IS NULL OR width  > 0),
  height            INTEGER CHECK (height IS NULL OR height > 0),
  duration_s        REAL    CHECK (duration_s IS NULL OR duration_s >= 0),
  probe_json        TEXT,
  parent_media_id   TEXT,
  created_at        TEXT    NOT NULL,
  deleted_at        TEXT,
  UNIQUE (id, owner_user_id),
  FOREIGN KEY (project_id, owner_user_id)      REFERENCES projects(id, owner_user_id),
  FOREIGN KEY (parent_media_id, owner_user_id) REFERENCES media_assets(id, owner_user_id)
);

CREATE TABLE jobs (
  id                      TEXT    PRIMARY KEY CHECK (length(id) = 32),
  owner_user_id           INTEGER NOT NULL CHECK (owner_user_id > 0),
  project_id              TEXT,
  type                    TEXT    NOT NULL CHECK (length(type) BETWEEN 1 AND 64),
  status                  TEXT    NOT NULL CHECK (status IN ('queued','validating','scheduled','processing',
                                                             'completed','failed','cancelled','interrupted')),
  progress                REAL    NOT NULL DEFAULT 0 CHECK (progress >= 0 AND progress <= 100),
  current_step            TEXT,
  config_json             TEXT    NOT NULL DEFAULT '{}',
  output_media_id         TEXT,
  expected_output_relpath TEXT,
  retry_safe              INTEGER NOT NULL DEFAULT 0 CHECK (retry_safe IN (0,1)),
  cancel_requested        INTEGER NOT NULL DEFAULT 0 CHECK (cancel_requested IN (0,1)),
  attempt                 INTEGER NOT NULL DEFAULT 1 CHECK (attempt >= 1),
  retry_of_job_id         TEXT,
  error_summary           TEXT,
  created_at              TEXT    NOT NULL,
  updated_at              TEXT    NOT NULL,
  started_at              TEXT,
  finished_at             TEXT,
  UNIQUE (id, owner_user_id),
  FOREIGN KEY (project_id, owner_user_id)      REFERENCES projects(id, owner_user_id),
  FOREIGN KEY (output_media_id, owner_user_id) REFERENCES media_assets(id, owner_user_id),
  FOREIGN KEY (retry_of_job_id, owner_user_id) REFERENCES jobs(id, owner_user_id)
);

CREATE TABLE job_inputs (
  job_id        TEXT    NOT NULL,
  position      INTEGER NOT NULL CHECK (position >= 0),
  media_id      TEXT    NOT NULL,
  owner_user_id INTEGER NOT NULL,
  PRIMARY KEY (job_id, position),
  FOREIGN KEY (job_id, owner_user_id)   REFERENCES jobs(id, owner_user_id),
  FOREIGN KEY (media_id, owner_user_id) REFERENCES media_assets(id, owner_user_id)
);

CREATE TABLE versions (
  id                TEXT    PRIMARY KEY CHECK (length(id) = 32),
  owner_user_id     INTEGER NOT NULL CHECK (owner_user_id > 0),
  project_id        TEXT    NOT NULL,
  source_media_id   TEXT    NOT NULL,
  parent_version_id TEXT,
  output_media_id   TEXT,
  label             TEXT,
  plan_json         TEXT    NOT NULL DEFAULT '{}',
  created_by_job_id TEXT,
  created_at        TEXT    NOT NULL,
  UNIQUE (id, owner_user_id),
  FOREIGN KEY (project_id, owner_user_id)        REFERENCES projects(id, owner_user_id),
  FOREIGN KEY (source_media_id, owner_user_id)   REFERENCES media_assets(id, owner_user_id),
  FOREIGN KEY (parent_version_id, owner_user_id) REFERENCES versions(id, owner_user_id),
  FOREIGN KEY (output_media_id, owner_user_id)   REFERENCES media_assets(id, owner_user_id),
  FOREIGN KEY (created_by_job_id, owner_user_id) REFERENCES jobs(id, owner_user_id)
);

CREATE TABLE job_events (
  id       INTEGER PRIMARY KEY AUTOINCREMENT,
  job_id   TEXT    NOT NULL REFERENCES jobs(id),
  ts       TEXT    NOT NULL,
  status   TEXT,
  progress REAL    CHECK (progress IS NULL OR (progress >= 0 AND progress <= 100)),
  step     TEXT,
  message  TEXT
);

CREATE TABLE user_settings (
  owner_user_id INTEGER NOT NULL CHECK (owner_user_id > 0),
  key           TEXT    NOT NULL CHECK (length(key) BETWEEN 1 AND 64),
  value_json    TEXT    NOT NULL,
  updated_at    TEXT    NOT NULL,
  PRIMARY KEY (owner_user_id, key)
);

CREATE INDEX ix_projects_owner   ON projects(owner_user_id, updated_at);
CREATE INDEX ix_media_owner      ON media_assets(owner_user_id, project_id);
CREATE INDEX ix_versions_project ON versions(project_id, owner_user_id);
CREATE INDEX ix_jobs_owner       ON jobs(owner_user_id, created_at);
CREATE INDEX ix_jobs_status      ON jobs(status, created_at);
CREATE INDEX ix_job_events_job   ON job_events(job_id, id);
