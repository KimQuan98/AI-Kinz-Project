import { useCallback, useEffect, useRef, useState } from 'react'
import { ApiError, api, saveTimelineOnExit } from '../../services/api'
import { onSequenceSaved } from '../../services/socket'
import type { SequenceFull, Timeline, TimelineWarning } from '../../types/video'
import { CheckpointQueue, type SaveOutcome } from './checkpointQueue'
import { type LastEdit, mergesWith } from './history'

/** One id per page load, so this tab can ignore its own save events. */
export const TAB_ID = Math.random().toString(36).slice(2, 12).padEnd(8, '0')

export type SaveStatus = 'saved' | 'dirty' | 'saving' | 'retrying' | 'invalid' | 'conflict'

export interface SequenceState {
  loading: boolean
  error: string | null
  data: SequenceFull | null          // last server copy (sequence summary, media facts)
  doc: Timeline | null               // the timeline being edited (local)
  revision: number                   // the server revision `doc` is based on
  status: SaveStatus
  message: string | null             // why the last save failed
  warnings: TimelineWarning[]
  conflict: SequenceFull | null      // the newer server copy, when a save was refused
  otherTabSaved: boolean             // another tab saved while this one had no unsaved changes
  edit: (fn: (doc: Timeline) => Timeline, opts?: { group?: string }) => void
  undo: () => void
  redo: () => void
  canUndo: boolean
  canRedo: boolean
  saveNow: (label?: string) => Promise<void>
  resolveConflict: (choice: 'theirs' | 'mine') => Promise<void>
  reload: () => void
}

const AUTOSAVE_MS = 1500
const HISTORY_MAX = 200
const RETRY_MS = 5000

interface Local {
  sid: string | null
  data: SequenceFull | null
  doc: Timeline | null
  revision: number
  status: SaveStatus
  message: string | null
  warnings: TimelineWarning[]
  conflict: SequenceFull | null
  otherTabSaved: boolean
  loadError: string | null
  undoDepth: number
  redoDepth: number
}

const EMPTY: Local = { sid: null, data: null, doc: null, revision: 0, status: 'saved', message: null,
  warnings: [], conflict: null, otherTabSaved: false, loadError: null, undoDepth: 0, redoDepth: 0 }

/**
 * Load a sequence and keep it saved (PHASE3_PLAN §3.4):
 *   * autosave 1.5 s after the last change, one request at a time, changes
 *     made meanwhile coalesced into the next save;
 *   * every save sends the base revision; a 409 shows the newer copy and
 *     nothing is merged silently;
 *   * manual saves (Save, Ctrl+S, an import's pinned checkpoint) are queued in
 *     order: one asked for during another save runs after it, on the latest
 *     document, with its own label (CheckpointQueue);
 *   * on hiding/closing the tab a final keepalive save is sent — best-effort
 *     only, so the indicator never claims it succeeded.
 */
export function useSequence(sid: string | null): SequenceState {
  const [st, setSt] = useState<Local>(EMPTY)
  const [loadKey, setLoadKey] = useState(0)
  const [lastSid, setLastSid] = useState<string | null>(null)
  if (sid !== lastSid) {                       // switching sequences: start clean (state adjusted during render)
    setLastSid(sid)
    setSt({ ...EMPTY, sid })
  }

  const latest = useRef(st)
  useEffect(() => { latest.current = st })
  const changeNo = useRef(0)                  // bumps on every local edit
  const inFlight = useRef(false)
  const timer = useRef<number | null>(null)
  // Undo/redo: earlier and later documents of this tab (in memory only).
  // Every edit is a whole-document command, so undo is just going back.
  const past = useRef<Timeline[]>([])
  const future = useRef<Timeline[]>([])
  // Manual saves, in order; connected to runSave below.
  const [checkpoints] = useState(() => new CheckpointQueue())
  // A state change that the next save must see at once (its base revision, a conflict),
  // not only after React renders and the effect above copies `st` into `latest`.
  const update = useCallback((fn: (x: Local) => Local) => { latest.current = fn(latest.current); setSt(fn) }, [])

  // load
  useEffect(() => {
    if (!sid) return
    checkpoints.clear()
    let alive = true
    api.sequence(sid)
      .then((d) => {
        if (!alive) return
        changeNo.current = 0
        past.current = []; future.current = []
        setSt({ ...EMPTY, sid, data: d, doc: d.timeline, revision: d.sequence.revision, warnings: d.warnings })
      })
      .catch((e: unknown) => {
        if (alive) setSt((s) => ({ ...s, loadError: e instanceof Error ? e.message : String(e) }))
      })
    return () => { alive = false }
  }, [sid, loadKey, checkpoints])

  const runSave = useCallback(async (reason: 'autosave' | 'manual' | 'keep_mine', label?: string): Promise<SaveOutcome> => {
    const s = latest.current
    if (!s.sid || !s.doc) return 'failed'
    if (inFlight.current) return 'busy'
    if (reason === 'autosave' && s.status !== 'dirty' && s.status !== 'retrying') return 'ok'
    inFlight.current = true
    const sentNo = changeNo.current
    const sid0 = s.sid
    let outcome: SaveOutcome = 'failed'
    update((x) => (x.sid === sid0 ? { ...x, status: 'saving', message: null } : x))
    try {
      const res = await api.saveTimeline(sid0, { base_revision: s.revision, timeline: s.doc, reason, tab: TAB_ID,
        ...(label ? { label } : {}) })
      outcome = 'ok'
      update((x) => {
        if (x.sid !== sid0) return x
        const untouched = changeNo.current === sentNo
        return {
          ...x,
          // Adopt the server's normalised copy only when nothing changed meanwhile.
          doc: untouched ? res.timeline : x.doc,
          revision: res.revision,
          status: untouched ? 'saved' : 'dirty',
          warnings: res.warnings,
          otherTabSaved: false,
          data: x.data && { ...x.data, sequence: { ...x.data.sequence, revision: res.revision, duration_us: res.duration_us } },
        }
      })
    } catch (e) {
      const err = e instanceof ApiError ? e : new ApiError(0, String(e))
      update((x) => {
        if (x.sid !== sid0) return x
        if (err.status === 409) return { ...x, status: 'conflict', conflict: err.body.current as SequenceFull, message: err.message }
        if (err.status === 422 || err.status === 413 || err.status === 404)
          return { ...x, status: 'invalid', message: err.message }
        return { ...x, status: 'retrying', message: err.message }      // network / server busy: try again
      })
    } finally {
      inFlight.current = false
    }
    // A manual save asked for meanwhile runs now (the queue's own saves continue in its loop).
    if (reason !== 'manual') void checkpoints.drain()
    return outcome
  }, [update, checkpoints])
  useEffect(() => {
    checkpoints.connect((label) => runSave('manual', label), () => {
      const x = latest.current
      return !x.sid || !x.doc || x.status === 'conflict'
    })
  }, [runSave, checkpoints])

  // Autosave scheduler: (re)arm after each change; retry after failures.
  useEffect(() => {
    if (st.status !== 'dirty' && st.status !== 'retrying') return
    if (timer.current) window.clearTimeout(timer.current)
    // A waiting manual save is retried as itself, so its label and pin are not lost to an autosave.
    timer.current = window.setTimeout(() => { if (checkpoints.size) void checkpoints.drain(); else void runSave('autosave') },
      st.status === 'retrying' ? RETRY_MS : AUTOSAVE_MS)
    return () => { if (timer.current) window.clearTimeout(timer.current) }
  }, [st.status, st.doc, runSave, checkpoints])

  const apply = useCallback((next: Timeline, depths: { undoDepth: number; redoDepth: number }) => {
    changeNo.current += 1
    latest.current = { ...latest.current, doc: next }
    setSt((x) => ({ ...x, doc: next, status: x.status === 'saving' ? 'saving' : 'dirty', ...depths }))
  }, [])

  // The last edit's undo group (keyboard nudges of one selection within 1 s merge).
  const lastEdit = useRef<LastEdit | null>(null)

  const edit = useCallback((fn: (doc: Timeline) => Timeline, opts?: { group?: string }) => {
    const x = latest.current
    if (!x.doc || x.status === 'conflict') return
    const next = fn(x.doc)
    if (next === x.doc) return
    const now = performance.now()
    // A merged edit keeps the document from before the first edit of the group as the undo point.
    if (!mergesWith(lastEdit.current, opts?.group, now) || !past.current.length) {
      past.current.push(x.doc)
      if (past.current.length > HISTORY_MAX) past.current.shift()
    }
    lastEdit.current = { group: opts?.group ?? null, at: now }
    future.current = []
    apply(next, { undoDepth: past.current.length, redoDepth: 0 })
  }, [apply])

  const undo = useCallback(() => {
    const x = latest.current
    if (!x.doc || x.status === 'conflict' || !past.current.length) return
    lastEdit.current = null
    future.current.push(x.doc)
    apply(past.current.pop()!, { undoDepth: past.current.length, redoDepth: future.current.length })
  }, [apply])

  const redo = useCallback(() => {
    const x = latest.current
    if (!x.doc || x.status === 'conflict' || !future.current.length) return
    lastEdit.current = null
    past.current.push(x.doc)
    apply(future.current.pop()!, { undoDepth: past.current.length, redoDepth: future.current.length })
  }, [apply])

  // Edits made *during* a save keep 'saving' until it returns; runSave then
  // sees changeNo moved on and leaves the status 'dirty', which re-arms autosave.

  // Resolves when this save's first attempt has finished; if another save is
  // running it waits for it, then saves the latest document with this label.
  const saveNow = useCallback(async (label?: string) => {
    if (timer.current) window.clearTimeout(timer.current)
    await checkpoints.request(label)
  }, [checkpoints])

  const resolveConflict = useCallback(async (choice: 'theirs' | 'mine') => {
    const x = latest.current
    if (!x.conflict) return
    if (choice === 'theirs') {
      checkpoints.clear()                     // the edits they would have saved were discarded
      changeNo.current = 0
      past.current = []; future.current = []
      setSt((s) => ({ ...s, data: x.conflict, doc: x.conflict!.timeline, revision: x.conflict!.sequence.revision,
        status: 'saved', conflict: null, message: null, warnings: x.conflict!.warnings, otherTabSaved: false,
        undoDepth: 0, redoDepth: 0 }))
      return
    }
    // Keep mine: save on top of the newer revision (the newer one stays in history).
    setSt((s) => ({ ...s, revision: x.conflict!.sequence.revision, conflict: null, status: 'dirty' }))
    latest.current = { ...latest.current, revision: x.conflict.sequence.revision, conflict: null, status: 'dirty' }
    await runSave('keep_mine')              // then the waiting manual saves, on top of it
  }, [runSave, checkpoints])

  // Another tab saved this sequence.
  useEffect(() => {
    if (!sid) return
    return onSequenceSaved((e) => {
      const x = latest.current
      if (e.sequence_id !== sid || e.tab === TAB_ID || e.revision <= x.revision) return
      setSt((s) => ({ ...s, otherTabSaved: true }))
    })
  }, [sid])

  // Leaving: best-effort keepalive save, and a confirmation if work is unsaved.
  useEffect(() => {
    const flush = () => {
      const x = latest.current
      if (x.sid && x.doc && (x.status === 'dirty' || x.status === 'retrying'))
        saveTimelineOnExit(x.sid, { base_revision: x.revision, timeline: x.doc, reason: 'autosave', tab: TAB_ID })
    }
    const onHide = () => { if (document.visibilityState === 'hidden') flush() }
    const onBefore = (ev: BeforeUnloadEvent) => {
      const s = latest.current.status
      if (s === 'dirty' || s === 'saving' || s === 'retrying' || s === 'invalid' || s === 'conflict') {
        flush()
        ev.preventDefault()
      }
    }
    document.addEventListener('visibilitychange', onHide)
    window.addEventListener('beforeunload', onBefore)
    return () => {
      document.removeEventListener('visibilitychange', onHide)
      window.removeEventListener('beforeunload', onBefore)
    }
  }, [])

  const reload = useCallback(() => setLoadKey((k) => k + 1), [])

  const loading = !!sid && !st.data && !st.loadError
  return { loading, error: st.loadError, data: st.data, doc: st.doc, revision: st.revision, status: st.status,
    message: st.message, warnings: st.warnings, conflict: st.conflict, otherTabSaved: st.otherTabSaved,
    edit, undo, redo, canUndo: st.undoDepth > 0, canRedo: st.redoDepth > 0, saveNow, resolveConflict, reload }
}
