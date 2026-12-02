import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { ApiError, api } from '../../services/api'
import { onJobUpdate } from '../../services/socket'
import type { AnalysisState, PlanGoal, PlanJob, PlanPreview, PlanRecord } from '../../types/video'
import { type AnalysisWait, isActiveJob, stoppedMessage, waitOutcome } from './analysisControls'
import { TAB_ID } from './useSequence'

const TERMINAL = new Set(['completed', 'failed', 'cancelled', 'interrupted'])

export interface Applied { revision: number; previous: number; label: string }

/**
 * Auto Edit state for one sequence (PHASE3_M5_PLAN §5). Plans are made by the
 * server's video.plan job; nothing here computes cuts. When files need an
 * analysis first (409 needs_analysis) they are queued through the M4 endpoint
 * and the plan is requested again when they are done.
 */
export function useAutoEdit(sequenceId: string | null, revision: number,
  analysis: { byId: Record<string, AnalysisState>; analyze: (mid: string, force?: boolean) => Promise<string | null> },
  onChanged: () => void, nameOf: (mid: string) => string = () => 'a file') {
  const [plans, setPlans] = useState<PlanRecord[]>([])
  const [job, setJob] = useState<PlanJob | null>(null)
  const [currentId, setCurrentId] = useState<string | null>(null)
  const [enabled, setEnabled] = useState<Set<string>>(new Set())
  const [preview, setPreview] = useState<PlanPreview | null>(null)
  const [waiting, setWaiting] = useState<({ goal: PlanGoal; params: Record<string, unknown> } & AnalysisWait) | null>(null)
  const [error, setError] = useState<{ text: string; code?: string } | null>(null)
  const [busy, setBusy] = useState(false)
  const [applied, setApplied] = useState<Applied | null>(null)
  const [created, setCreated] = useState<{ id: string; name: string }[]>([])
  const pendingGoal = useRef<PlanGoal | null>(null)

  const current = useMemo(() => plans.find((p) => p.id === currentId) ?? null, [plans, currentId])

  const select = useCallback((p: PlanRecord | null) => {
    setCurrentId(p?.id ?? null)
    setEnabled(new Set((p?.plan.ops ?? []).filter((o) => o.enabled).map((o) => o.id)))
    setPreview(null)
  }, [])

  const reload = useCallback(async (selectNewestOf?: PlanGoal | null) => {
    if (!sequenceId) return
    try {
      const r = await api.plans(sequenceId)
      setPlans(r.plans)
      const running = r.jobs.find((j) => !TERMINAL.has(j.status))
      setJob(running ?? null)
      const failed = r.jobs.find((j) => j.status === 'failed' && j.goal === selectNewestOf)
      if (selectNewestOf) {
        const newest = r.plans.find((p) => p.goal === selectNewestOf)
        if (newest) select(newest)
        else if (failed) setError({ text: failed.error ?? 'Planning failed.' })
      }
    } catch (e) {
      setError({ text: e instanceof Error ? e.message : String(e) })
    }
  }, [sequenceId, select])

  // A new sequence starts clean.
  const [lastSeq, setLastSeq] = useState(sequenceId)
  if (lastSeq !== sequenceId) {
    setLastSeq(sequenceId); setPlans([]); setJob(null); setCurrentId(null); setPreview(null); setWaiting(null)
    setError(null); setApplied(null); setCreated([])
  }
  useEffect(() => {                         // fetch the sequence's plans (an external system)
    const t = window.setTimeout(() => void reload(), 0)
    return () => window.clearTimeout(t)
  }, [reload])

  // Start (or join) the analysis of each file and remember which job is
  // awaited, so an older cancelled job of the same file does not count.
  const startAnalyses = useCallback(async (media: string[]): Promise<AnalysisWait> => {
    const jobs: Record<string, string | null> = {}
    for (const m of media) {
      const job = analysis.byId[m]?.job
      jobs[m] = job && isActiveJob(job) ? job.id : await analysis.analyze(m)
    }
    return { media, jobs }
  }, [analysis])

  const makePlan = useCallback(async (goal: PlanGoal, params: Record<string, unknown>) => {
    if (!sequenceId) return
    setError(null); setBusy(true); setCreated([]); setWaiting(null)
    try {
      // Ask first which files need an analysis (a read, no error response), then plan.
      const pre = await api.planPreflight(sequenceId, goal, params)
      if (pre.code) { setError({ text: pre.error ?? 'Nothing can be measured for this goal.', code: pre.code }); setWaiting(null); return }
      if (pre.needs_analysis.length) {
        setWaiting({ goal, params, ...(await startAnalyses(pre.needs_analysis)) })
        return
      }
      const r = await api.createPlan(sequenceId, goal, params, revision)
      if (r.plan) {
        await reload()
        select(r.plan)
      } else if (r.job_id) {
        pendingGoal.current = goal
        setJob({ id: r.job_id, status: 'queued', progress: 0, step: null, error: null, goal })
      }
      setWaiting(null)
    } catch (e) {
      if (e instanceof ApiError && e.body.code === 'needs_analysis') {
        setWaiting({ goal, params, ...(await startAnalyses((e.body.media as string[]) ?? [])) })
      } else if (e instanceof ApiError) {
        setError({ text: e.message, code: e.body.code as string | undefined })
      } else setError({ text: e instanceof Error ? e.message : String(e) })
    } finally {
      setBusy(false)
    }
  }, [sequenceId, revision, reload, select, startAnalyses])

  // Once the needed analyses are done, ask for the plan again. If one of
  // them is cancelled, interrupted or fails, stop waiting: no plan is
  // requested without the measurements, and Plan can be chosen again.
  const outcome = waitOutcome(waiting, analysis.byId)
  const stopped = outcome?.kind === 'stopped' ? outcome : null
  const waitReady = outcome?.kind === 'ready'
  useEffect(() => {
    if (!waitReady || !waiting) return
    const t = window.setTimeout(() => void makePlan(waiting.goal, waiting.params), 0)
    return () => window.clearTimeout(t)
  }, [waitReady, waiting, makePlan])

  useEffect(() => onJobUpdate((j) => {
    if (j.type !== 'video.plan') return
    setJob((cur) => (cur && cur.id === j.id ? { ...cur, status: j.status, progress: j.progress, step: j.current_step,
      error: j.error_summary } : cur))
    if (TERMINAL.has(j.status)) {
      const goal = pendingGoal.current
      pendingGoal.current = null
      void reload(goal)
    }
  }), [reload])

  const toggle = useCallback((id: string) => {
    setEnabled((s) => { const n = new Set(s); if (n.has(id)) n.delete(id); else n.add(id); return n })
    setPreview(null)
  }, [])
  const setAll = useCallback((on: boolean) => {
    setEnabled(on ? new Set((current?.plan.ops ?? []).map((o) => o.id)) : new Set())
    setPreview(null)
  }, [current])

  const showResult = useCallback(async () => {
    if (!current) return
    setBusy(true); setError(null)
    try { setPreview(await api.previewPlan(current.id, [...enabled])) } catch (e) {
      setError({ text: e instanceof Error ? e.message : String(e) })
    } finally { setBusy(false) }
  }, [current, enabled])

  const apply = useCallback(async () => {
    if (!current || !sequenceId) return
    setBusy(true); setError(null)
    try {
      const r = await api.applyPlan(current.id, [...enabled], revision, TAB_ID)
      setApplied({ revision: r.revision, previous: r.previous_revision, label: current.goal })
      setPreview(null)
      onChanged()
      await reload()
    } catch (e) {
      setError({ text: e instanceof Error ? e.message : String(e), code: e instanceof ApiError ? e.body.code as string : undefined })
    } finally { setBusy(false) }
  }, [current, sequenceId, enabled, revision, onChanged, reload])

  const undo = useCallback(async () => {
    if (!applied || !sequenceId) return
    setBusy(true); setError(null)
    try {
      await api.restoreRevision(sequenceId, applied.previous, revision, TAB_ID)
      setApplied(null)
      onChanged()
    } catch (e) {
      setError({ text: e instanceof Error ? e.message : String(e) })
    } finally { setBusy(false) }
  }, [applied, sequenceId, revision, onChanged])

  const discard = useCallback(async () => {
    if (!current) return
    try { await api.discardPlan(current.id); select(null); await reload() } catch (e) {
      setError({ text: e instanceof Error ? e.message : String(e) })
    }
  }, [current, reload, select])

  const createSequences = useCallback(async (ids: string[]) => {
    if (!current) return []
    setBusy(true); setError(null)
    try {
      const r = await api.planSequences(current.id, ids)
      setCreated(r.sequences)
      return r.sequences
    } catch (e) {
      setError({ text: e instanceof Error ? e.message : String(e) })
      return []
    } finally { setBusy(false) }
  }, [current])

  const shownError = error ?? (stopped ? { text: stoppedMessage(stopped, nameOf(stopped.media)), code: `analysis_${stopped.status}` } : null)
  return { plans, job, current, enabled, preview, waiting: stopped ? null : waiting, error: shownError, busy, applied, created,
    makePlan, select, toggle, setAll, showResult, hidePreview: () => setPreview(null), apply, undo, discard,
    createSequences, dismissApplied: () => setApplied(null) }
}

export type AutoEdit = ReturnType<typeof useAutoEdit>
