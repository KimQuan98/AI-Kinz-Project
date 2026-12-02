-- AI Kinz Studio — migration 0005: Auto Edit plans (PHASE3_M5_PLAN.md §4.1). Additive only.
--
-- One row per CutPlan made by the video.plan job. The plan is data: applying
-- it writes a normal sequence revision (reason 'plan'); nothing here touches
-- media files. status moves only from 'proposed' to 'applied' or
-- 'discarded' (conditional UPDATE, so concurrent requests cannot both win);
-- 'stale' marks a plan whose sequence changed while it was being made.
CREATE TABLE cut_plans (
  id               TEXT    PRIMARY KEY CHECK (length(id) = 32),
  owner_user_id    INTEGER NOT NULL CHECK (owner_user_id > 0),
  project_id       TEXT    NOT NULL,
  sequence_id      TEXT    NOT NULL,
  base_revision    INTEGER NOT NULL CHECK (base_revision >= 1),
  goal             TEXT NOT NULL CHECK (goal IN ('remove_silences', 'dead_air', 'scene_markers', 'short_form')),
  params_json      TEXT NOT NULL,
  plan_key         TEXT NOT NULL,
  plan_json        TEXT NOT NULL,
  report_json      TEXT NOT NULL,
  status           TEXT NOT NULL CHECK (status IN ('proposed', 'applied', 'discarded', 'stale')),
  applied_revision INTEGER,
  job_id           TEXT,
  created_at       TEXT NOT NULL,
  updated_at       TEXT NOT NULL,
  FOREIGN KEY (sequence_id, owner_user_id) REFERENCES sequences(id, owner_user_id)
);

CREATE INDEX ix_cut_plans_key ON cut_plans(owner_user_id, sequence_id, plan_key);
CREATE INDEX ix_cut_plans_sequence ON cut_plans(sequence_id, owner_user_id, created_at);
