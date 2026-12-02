import { useCallback, useEffect, useRef, useState } from 'react'
import { api } from '../../services/api'
import { onJobUpdate } from '../../services/socket'
import type { Media } from '../../types/api'
import type { PrepareStatus } from '../../types/video'

const TERMINAL = new Set(['completed', 'failed', 'cancelled', 'interrupted'])

/**
 * Prepare state (preview copy, filmstrip, waveform) of every video/audio
 * item in the project. Loaded once per project and whenever new media
 * appears; live progress comes from the owner-only job socket events.
 */
export function usePrepareStatuses(projectId: string | null, media: Media[]) {
  const [byId, setById] = useState<Record<string, PrepareStatus>>({})
  const ids = media.filter((m) => m.media_type === 'video' || m.media_type === 'audio').map((m) => m.id).join(',')
  const latest = useRef(byId)
  useEffect(() => { latest.current = byId })

  const [tick, setTick] = useState(0)
  const load = useCallback(() => setTick((t) => t + 1), [])

  useEffect(() => {
    if (!projectId) return
    let live = true
    api.projectDerivatives(projectId)
      .then((r) => { if (live) setById(r.media) })
      .catch(() => { /* the bin still works without it */ })
    return () => { live = false }
  }, [projectId, ids, tick])

  useEffect(() => onJobUpdate((job) => {
    if (job.type !== 'video.prepare' || job.project_id !== projectId) return
    const mid = Object.keys(latest.current).find((k) => latest.current[k]?.job?.id === job.id)
    if (!mid || TERMINAL.has(job.status)) { load(); return }
    setById((d) => {
      const cur = d[mid]
      return cur ? { ...d, [mid]: { ...cur, state: 'preparing',
        job: { id: job.id, status: job.status, progress: job.progress, step: job.current_step, error: job.error_summary } } } : d
    })
  }), [projectId, load])

  const prepare = useCallback(async (mid: string) => {
    const s = await api.prepareMedia(mid)
    setById((d) => ({ ...d, [mid]: s }))
  }, [])

  return { byId, prepare, reload: load }
}
