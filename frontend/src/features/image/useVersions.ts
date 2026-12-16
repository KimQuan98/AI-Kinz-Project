import { useCallback, useEffect, useRef, useState } from 'react'
import { api } from '../../services/api'
import { onJobUpdate } from '../../services/socket'
import type { ExportMedia, ImageVersion, Job, Media, RemovedVersion } from '../../types/api'

export interface VersionsState {
  original: Media | null
  versions: ImageVersion[]
  removed: RemovedVersion[]      // removed versions whose files are kept (M8 S7-F3)
  exports: ExportMedia[]
  jobs: Job[]                    // running (and recently failed) edits and exports of this image
  error: string | null
  reload: () => void
  track: (job: Job) => void      // start following a job we just submitted
}

const ACTIVE = new Set(['queued', 'validating', 'scheduled', 'processing'])

/** Versions of one original, kept live from studio:job socket events. */
export function useVersions(originalId: string | null, onCompleted?: (v: ImageVersion) => void): VersionsState {
  const [data, setData] = useState<{
    id: string | null; original: Media | null; versions: ImageVersion[]; removed: RemovedVersion[]
    exports: ExportMedia[]; jobs: Job[]
  }>({ id: null, original: null, versions: [], removed: [], exports: [], jobs: [] })
  const [error, setError] = useState<string | null>(null)
  const [tick, setTick] = useState(0)
  const done = useRef(onCompleted)
  useEffect(() => { done.current = onCompleted })
  const latest = useRef(data)
  useEffect(() => { latest.current = data })

  useEffect(() => {
    if (!originalId) return
    let alive = true
    api.versions(originalId)
      .then((r) => {
        if (!alive) return
        setError(null)
        // A version that appeared since the last load of this image is a fresh result.
        const prev = latest.current
        const fresh = prev.id === originalId
          ? r.versions.filter((v) => !prev.versions.some((p) => p.id === v.id)) : []
        setData({ id: originalId, original: r.original, versions: r.versions, removed: r.removed_versions ?? [],
          exports: r.exports, jobs: r.jobs })
        const last = fresh[fresh.length - 1]
        if (last) done.current?.(last)
      })
      .catch((e: unknown) => { if (alive) setError(e instanceof Error ? e.message : String(e)) })
    return () => { alive = false }
  }, [originalId, tick])

  const reload = useCallback(() => setTick((t) => t + 1), [])

  // Live job updates: update progress in place; reload when one finishes.
  useEffect(() => onJobUpdate((job) => {
    if (job.type !== 'image.edit' && job.type !== 'image.export') return
    setData((prev) => {
      const i = prev.jobs.findIndex((j) => j.id === job.id)
      if (i === -1) return prev
      const jobs = [...prev.jobs]
      jobs[i] = job
      return { ...prev, jobs }
    })
    // Any finished edit may be one of ours (e.g. started in another tab): refresh.
    if (!ACTIVE.has(job.status)) reload()
  }), [reload])

  // Fallback if the live connection drops: poll while edits are running.
  const running = data.jobs.some((j) => ACTIVE.has(j.status))
  useEffect(() => {
    if (!running) return
    const t = window.setInterval(reload, 3000)
    return () => window.clearInterval(t)
  }, [running, reload])

  const track = useCallback((job: Job) => {
    setData((prev) => ({ ...prev, jobs: [job, ...prev.jobs.filter((j) => j.id !== job.id)] }))
  }, [])

  const current = data.id === originalId
  return {
    original: current ? data.original : null,
    versions: current ? data.versions : [],
    removed: current ? data.removed : [],
    exports: current ? data.exports : [],
    jobs: current ? data.jobs : [],
    error, reload, track,
  }
}
