import { useCallback, useEffect, useState } from 'react'
import { api } from '../../services/api'
import type { ImageAnalysis } from '../../types/api'

export interface AnalysisState {
  analysis: ImageAnalysis | null
  loading: boolean
  running: boolean
  error: string | null
  run: (refresh?: boolean) => Promise<void>
}

/** Cached analysis for one image (loaded automatically), plus a way to run it. */
export function useAnalysis(mediaId: string | null): AnalysisState {
  const [state, setState] = useState<{ id: string | null; analysis: ImageAnalysis | null; error: string | null }>(
    { id: null, analysis: null, error: null })
  const [running, setRunning] = useState(false)

  useEffect(() => {
    if (!mediaId) return
    let alive = true
    api.analysis(mediaId)
      .then((r) => { if (alive) setState({ id: mediaId, analysis: r.analysis, error: null }) })
      .catch((e: unknown) => {
        if (alive) setState({ id: mediaId, analysis: null, error: e instanceof Error ? e.message : String(e) })
      })
    return () => { alive = false }
  }, [mediaId])

  const run = useCallback(async (refresh = false) => {
    if (!mediaId) return
    setRunning(true)
    try {
      const r = await api.analyze(mediaId, refresh)
      setState({ id: mediaId, analysis: r.analysis, error: null })
    } catch (e) {
      setState({ id: mediaId, analysis: null, error: e instanceof Error ? e.message : String(e) })
    } finally {
      setRunning(false)
    }
  }, [mediaId])

  const current = state.id === mediaId
  return {
    analysis: current ? state.analysis : null,
    error: current ? state.error : null,
    loading: !!mediaId && !current,
    running,
    run,
  }
}
