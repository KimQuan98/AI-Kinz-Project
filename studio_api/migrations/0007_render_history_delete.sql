-- AI Kinz Studio — migration 0007: renders can be deleted from a sequence's render
-- history (Export manager). Additive only.
--
-- dismissed_at   when the owner deleted the render from the history. The job row
--                stays (Processing Queue, job events); the render's export, if any,
--                is deleted permanently at the same moment (media_delete). A deleted
--                render cannot be retried.
ALTER TABLE jobs ADD COLUMN dismissed_at TEXT;
