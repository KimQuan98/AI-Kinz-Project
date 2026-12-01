import { useCallback, useEffect, useRef, useState } from 'react'
import { api } from '../../services/api'
import type { EditPlan, Operation } from '../../types/api'

export interface PreviewState {
  url: string | null          // object URL of the rendered preview
  busy: boolean
  stale: boolean              // the plan changed since this preview was made
  error: string | null
  render: () => void
  clear: () => void
}

interface Shown {
  mediaId: string | null      // which image the preview belongs to
  url: string | null
  madeFor: string | null      // JSON of the plan steps it shows
  error: string | null
}

const EMPTY: Shown = { mediaId: null, url: null, madeFor: null, error: null }

/**
 * Renders the plan on a reduced-size copy (server-side, never stored).
 * While a preview is showing, it refreshes itself shortly after the plan
 * changes — unless the plan has slow AI steps, then it waits for a click.
 * A preview made for another image is simply ignored (derived, no effect).
 */
export function usePreview(mediaId: string | null, plan: EditPlan | null, ops: Operation[]): PreviewState {
  const [shown, setShown] = useState<Shown>(EMPTY)
  const [busyFor, setBusyFor] = useState<string | null>(null)
  const seq = useRef(0)
  // Switching to another image discards the preview (adjusting state during render).
  const [lastMedia, setLastMedia] = useState(mediaId)
  if (mediaId !== lastMedia) {
    setLastMedia(mediaId)
    setShown(EMPTY)
    setBusyFor(null)
  }
  const planKey = plan ? JSON.stringify(plan.steps) : null

  // Release each object URL once it is replaced or the component unmounts.
  useEffect(() => {
    const u = shown.url
    return () => { if (u) URL.revokeObjectURL(u) }
  }, [shown.url])

  const clear = useCallback(() => {
    seq.current += 1
    setShown(EMPTY)
    setBusyFor(null)
  }, [])

  const render = useCallback(() => {
    if (!mediaId || !plan) return
    const mine = ++seq.current
    const key = JSON.stringify(plan.steps)
    setBusyFor(mediaId)
    api.preview(mediaId, plan)
      .then((blob) => {
        if (mine === seq.current) setShown({ mediaId, url: URL.createObjectURL(blob), madeFor: key, error: null })
      })
      .catch((e: unknown) => {
        if (mine === seq.current) {
          setShown((s) => ({ ...s, mediaId, error: e instanceof Error ? e.message : String(e) }))
        }
      })
      .finally(() => { if (mine === seq.current) setBusyFor(null) })
  }, [mediaId, plan])

  const mine = shown.mediaId === mediaId && mediaId !== null
  const url = mine ? shown.url : null
  const busy = busyFor !== null && busyFor === mediaId
  const stale = !!url && shown.madeFor !== planKey
  const heavy = !!plan?.steps.some((s) => s.enabled && ops.find((o) => o.id === s.op)?.heavy)

  // Auto-refresh a visible preview after edits settle (fast plans only).
  useEffect(() => {
    if (!stale || heavy || busy) return
    const t = window.setTimeout(render, 650)
    return () => window.clearTimeout(t)
  }, [stale, heavy, busy, render])

  return { url, busy, stale, error: mine ? shown.error : null, render, clear }
}
