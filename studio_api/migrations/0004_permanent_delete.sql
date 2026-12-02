-- AI Kinz Studio — migration 0004: permanent delete. Additive only.
--
-- "Remove" stays a soft delete (deleted_at; the file is kept and can be
-- restored). "Delete permanently" also sets purged_at and removes the files.
-- Rows are kept (jobs, revisions and versions still refer to them) so the
-- history stays consistent; a purged row can never be restored.
ALTER TABLE media_assets ADD COLUMN purged_at TEXT;
ALTER TABLE projects     ADD COLUMN purged_at TEXT;

CREATE INDEX ix_media_purged    ON media_assets(purged_at) WHERE purged_at IS NOT NULL;
CREATE INDEX ix_projects_purged ON projects(purged_at)     WHERE purged_at IS NOT NULL;
