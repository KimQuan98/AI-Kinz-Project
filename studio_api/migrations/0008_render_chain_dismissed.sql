-- AI Kinz Studio — migration 0008: a deleted render's older attempts are deleted with it.
--
-- Before the render retry ran in place, a retry made a new job row (retry_of_job_id ->
-- the attempt it retried). The render history shows only the newest row of such a chain,
-- so deleting that row (0007, dismissed_at) left its older attempts hidden but not
-- dismissed, and a hidden attempt could still be retried. From now on the delete marks
-- the whole chain (render_job.delete_renders); this marks the chains of renders deleted
-- before it: every finished older attempt of a dismissed render, of the same owner.
UPDATE jobs SET dismissed_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now'),
                updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
 WHERE type = 'video.render' AND dismissed_at IS NULL
   AND status IN ('completed', 'failed', 'cancelled', 'interrupted')
   AND id IN (
     WITH RECURSIVE anc(id, owner) AS (
       SELECT retry_of_job_id, owner_user_id FROM jobs
        WHERE type = 'video.render' AND dismissed_at IS NOT NULL AND retry_of_job_id IS NOT NULL
       UNION
       SELECT j.retry_of_job_id, j.owner_user_id FROM jobs j JOIN anc ON j.id = anc.id AND j.owner_user_id = anc.owner
        WHERE j.retry_of_job_id IS NOT NULL)
     SELECT j.id FROM jobs j JOIN anc ON j.id = anc.id AND j.owner_user_id = anc.owner);
