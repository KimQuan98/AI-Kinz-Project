import { useCallback, useEffect, useRef, useState } from 'react'
import { api } from '../../services/api'
import { onJobUpdate } from '../../services/socket'
import type { AnalysisState } from '../../types/video'
import { isActiveJob, isTerminal } from './analysisControls'

/**
 * Analysis results (plan §6) for the media items the editor asks about.
 * Results come from the server's cache; a running analysis reports progress
 * through the owner-only job socket events and the result is reloaded when
 * the job ends. One state per file is shared by the Analyze tab and Auto
 * Edit, so both always show the same job.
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

  /** Queue an analysis; resolves to its job id (null for a cached result or
   *  an error). An earlier result stays shown until the new one replaces it:
   *  a cancelled re-analysis never removes it. */
  const analyze = useCallback(async (mid: string, force = false): Promise<string | null> => {
    setErrors((e) => { const n = { ...e }; delete n[mid]; return n })
    try {
      const r = await api.videoAnalyze(mid, force)
      setById((d) => ({ ...d, [mid]: { ...d[mid], analysis: r.analysis ?? d[mid]?.analysis ?? null, job: r.job } }))
      return r.job?.id ?? r.job_id ?? null
    } catch (e) {
      setErrors((x) => ({ ...x, [mid]: e instanceof Error ? e.message : String(e) }))
      return null
    }
  }, [])

  /** Cancel the file's waiting or running analysis (the owner-only job
   *  cancel). The panel shows "Cancelling…" until the job ends. */
  const cancel = useCallback(async (mid: string) => {
    const job = latest.current[mid]?.job
    if (!job || !isActiveJob(job)) return
    setById((d) => (d[mid]?.job ? { ...d, [mid]: { ...d[mid]!, job: { ...d[mid]!.job!, cancel_requested: true } } } : d))
    try {
      const r = await api.cancelJob(job.id)
      if (isTerminal(r.status)) void load(mid)
    } catch (e) {
      setErrors((x) => ({ ...x, [mid]: e instanceof Error ? e.message : String(e) }))
      void load(mid)
    }
  }, [load])

  /** Clear the file's cached analysis on the server (throws on failure, for
   *  the confirmation dialog). Findings and timeline marks go at once. */
  const clear = useCallback(async (mid: string) => {
    const r = await api.clearVideoAnalysis(mid)
    setById((d) => ({ ...d, [mid]: { ...d[mid], analysis: null, job: r.job } }))
  }, [])

  useEffect(() => onJobUpdate((job) => {
    if (job.type !== 'video.analyze') return
    const mid = Object.keys(latest.current).find((k) => latest.current[k]?.job?.id === job.id)
    if (!mid) return
    if (isTerminal(job.status)) { void load(mid); return }
    setById((d) => {
      const cur = d[mid]
      return cur ? { ...d, [mid]: { ...cur, job: { id: job.id, status: job.status, progress: job.progress,
        step: job.current_step, error: job.error_summary,
        cancel_requested: job.cancel_requested || !!cur.job?.cancel_requested } } } : d
    })
  }), [load])

  return { byId, errors, ensure, analyze, cancel, clear, reload: load }
}
