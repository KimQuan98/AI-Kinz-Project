import { useCallback, useEffect, useRef, useState } from 'react'
import { api } from '../../services/api'
import { onJobUpdate } from '../../services/socket'
import type { AnalysisState } from '../../types/video'

const TERMINAL = new Set(['completed', 'failed', 'cancelled', 'interrupted'])

/**
 * Analysis results (plan §6) for the media items the editor asks about.
 * Results come from the server's cache; a running analysis reports progress
 * through the owner-only job socket events and the result is reloaded when
 * the job ends.
 */
export function useAnalysis() {
  const [byId, setById] = useState<Record<string, AnalysisState>>({})
  const [errors, setErrors] = useState<Record<string, string>>({})
  const latest = useRef(byId)
  useEffect(() => { latest.current = byId })
  const loading = useRef(new Set<string>())

  const load = useCallback(async (mid: string) => {
    if (loading.current.has(mid)) return
    loading.current.add(mid)
    try {
      const s = await api.videoAnalysis(mid)
      setById((d) => ({ ...d, [mid]: s }))
      setErrors((e) => { const n = { ...e }; delete n[mid]; return n })
    } catch (e) {
      setErrors((x) => ({ ...x, [mid]: e instanceof Error ? e.message : String(e) }))
    } finally {
      loading.current.delete(mid)
    }
  }, [])

  const ensure = useCallback((mid: string | null | undefined) => {
    if (mid && !(mid in latest.current)) void load(mid)
  }, [load])

  const analyze = useCallback(async (mid: string, force = false) => {
    setErrors((e) => { const n = { ...e }; delete n[mid]; return n })
    try {
      const r = await api.videoAnalyze(mid, force)
      setById((d) => ({ ...d, [mid]: { ...d[mid], analysis: r.analysis ?? (force ? null : d[mid]?.analysis ?? null), job: r.job } }))
    } catch (e) {
      setErrors((x) => ({ ...x, [mid]: e instanceof Error ? e.message : String(e) }))
    }
  }, [])

  useEffect(() => onJobUpdate((job) => {
    if (job.type !== 'video.analyze') return
    const mid = Object.keys(latest.current).find((k) => latest.current[k]?.job?.id === job.id)
    if (!mid) return
    if (TERMINAL.has(job.status)) { void load(mid); return }
    setById((d) => {
      const cur = d[mid]
      return cur ? { ...d, [mid]: { ...cur, job: { id: job.id, status: job.status, progress: job.progress,
        step: job.current_step, error: job.error_summary } } } : d
    })
  }), [load])

  return { byId, errors, ensure, analyze, reload: load }
}
