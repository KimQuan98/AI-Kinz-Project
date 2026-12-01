import { useCallback, useEffect, useRef, useState } from 'react'

export interface AsyncState<T> {
  data: T | null
  error: string | null
  loading: boolean
  reload: () => void
  setData: (updater: (prev: T | null) => T | null) => void
}

interface Settled<T> {
  key: object | null       // which request this result belongs to
  data: T | null
  error: string | null
}

function sameDeps(a: unknown[], b: unknown[]): boolean {
  return a.length === b.length && a.every((v, i) => Object.is(v, b[i]))
}

/**
 * Load data from an async function with loading / error / reload handling.
 *
 * Each request gets a key object (new when the inputs change or reload() is
 * called). "loading" is derived — the latest result belongs to an older key —
 * so no state is set synchronously inside the effect, and previous data stays
 * visible while a reload runs.
 */
export function useAsync<T>(fn: () => Promise<T>, deps: unknown[]): AsyncState<T> {
  const [key, setKey] = useState<object>(() => ({}))
  const [prevDeps, setPrevDeps] = useState(deps)
  if (!sameDeps(prevDeps, deps)) {      // inputs changed: new request (adjusting state during render)
    setPrevDeps(deps)
    setKey({})
  }
  const [settled, setSettled] = useState<Settled<T>>({ key: null, data: null, error: null })
  const fnRef = useRef(fn)
  useEffect(() => { fnRef.current = fn })

  useEffect(() => {
    let alive = true
    fnRef.current()
      .then((d) => { if (alive) setSettled({ key, data: d, error: null }) })
      .catch((e: unknown) => {
        if (alive) setSettled((s) => ({ key, data: s.data, error: e instanceof Error ? e.message : String(e) }))
      })
    return () => { alive = false }
  }, [key])

  const reload = useCallback(() => setKey({}), [])
  const setData = useCallback((u: (prev: T | null) => T | null) => setSettled((s) => ({ ...s, data: u(s.data) })), [])
  const current = settled.key === key
  return { data: settled.data, error: current ? settled.error : null, loading: !current, reload, setData }
}
