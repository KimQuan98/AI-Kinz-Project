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

/**
 * Renders the plan on a reduced-size copy (server-side, never stored).
 * While a preview is showing, it refreshes itself shortly after the plan
 * changes — unless the plan has slow AI steps, then it waits for a click.
 */
export function usePreview(mediaId: string | null, plan: EditPlan | null, ops: Operation[]): PreviewState {
  const [url, setUrl] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [madeFor, setMadeFor] = useState<string | null>(null)   // JSON of the plan the preview shows
  const seq = useRef(0)
  const planKey = plan ? JSON.stringify(plan.steps) : null

  const setObjectUrl = useCallback((next: string | null) => {
    setUrl((prev) => {
      if (prev) URL.revokeObjectURL(prev)
      return next
    })
  }, [])

  const clear = useCallback(() => {
    seq.current += 1
    setObjectUrl(null)
    setMadeFor(null)
    setError(null)
    setBusy(false)
  }, [setObjectUrl])

  // A different image: drop the old preview.
  useEffect(() => { clear() }, [mediaId, clear])
  useEffect(() => () => { setObjectUrl(null) }, [setObjectUrl])

  const render = useCallback(() => {
    if (!mediaId || !plan) return
    const mine = ++seq.current
    const key = JSON.stringify(plan.steps)
    setBusy(true)
    setError(null)
    api.preview(mediaId, plan)
      .then((blob) => {
        if (mine !== seq.current) return
        setObjectUrl(URL.createObjectURL(blob))
        setMadeFor(key)
      })
      .catch((e: unknown) => { if (mine === seq.current) setError(e instanceof Error ? e.message : String(e)) })
      .finally(() => { if (mine === seq.current) setBusy(false) })
  }, [mediaId, plan, setObjectUrl])

  const stale = !!url && madeFor !== planKey
  const heavy = !!plan?.steps.some((s) => s.enabled && ops.find((o) => o.id === s.op)?.heavy)

  // Auto-refresh a visible preview after edits settle (fast plans only).
  useEffect(() => {
    if (!stale || heavy || busy) return
    const t = window.setTimeout(render, 650)
    return () => window.clearTimeout(t)
  }, [stale, heavy, busy, render])

  return { url, busy, stale, error, render, clear }
}
