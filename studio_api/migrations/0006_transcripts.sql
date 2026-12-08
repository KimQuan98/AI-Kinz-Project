-- AI Kinz Studio — migration 0006: transcripts gain their request identity
-- (PHASE3_M6_PLAN.md §5.2, C4). Additive only; the table was empty until M6 S4.
--
-- request_key        SHA-256 of the canonical request (media, engine and its
--                    versions, model and its bundle digest, language, beam,
--                    VAD, word timestamps, block stride/overlap, transcriber
--                    version): the same key returns the stored transcript.
-- params_json        that request, as JSON
-- transcriber_version  the merge/format version (TRANSCRIBER_VERSION)
-- model_digest       the canonical digest of the model bundle used
ALTER TABLE transcripts ADD COLUMN request_key TEXT;
ALTER TABLE transcripts ADD COLUMN params_json TEXT;
ALTER TABLE transcripts ADD COLUMN transcriber_version INTEGER NOT NULL DEFAULT 1;
ALTER TABLE transcripts ADD COLUMN model_digest TEXT;
CREATE UNIQUE INDEX ux_transcripts_request ON transcripts(owner_user_id, media_id, request_key);
