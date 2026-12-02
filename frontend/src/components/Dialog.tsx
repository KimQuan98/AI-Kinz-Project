import { useEffect, useRef, useState, type FormEvent, type ReactNode } from 'react'
import { Button } from './ui'

export function DialogFrame({ title, children, onClose }: { title: string; children: ReactNode; onClose: () => void }) {
  const ref = useRef<HTMLDivElement>(null)
  // Latest onClose without re-running the focus effect on every render
  // (an inline onClose would otherwise steal focus back to the first field).
  const close = useRef(onClose)
  useEffect(() => { close.current = onClose })
  useEffect(() => {
    const prev = document.activeElement as HTMLElement | null
    ref.current?.querySelector<HTMLElement>('input, select, textarea, button')?.focus()
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') close.current() }
    window.addEventListener('keydown', onKey)
    return () => { window.removeEventListener('keydown', onKey); prev?.focus() }
  }, [])
  return (
    <div className="dialog-backdrop" onMouseDown={(e) => { if (e.target === e.currentTarget) onClose() }}>
      <div className="dialog" role="dialog" aria-modal="true" aria-label={title} ref={ref}>
        <h2>{title}</h2>
        {children}
      </div>
    </div>
  )
}

export function ConfirmDialog({ title, message, confirmLabel, danger, onConfirm, onClose }: {
  title: string; message: ReactNode; confirmLabel: string; danger?: boolean
  onConfirm: () => Promise<void>; onClose: () => void
}) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  async function go() {
    setBusy(true); setError(null)
    try { await onConfirm(); onClose() } catch (e) { setError(e instanceof Error ? e.message : String(e)) } finally { setBusy(false) }
  }
  return (
    <DialogFrame title={title} onClose={onClose}>
      <div className="muted">{message}</div>
      {error && <p className="form-error" role="alert">{error}</p>}
      <div className="dialog-actions">
        <Button onClick={onClose} disabled={busy}>Cancel</Button>
        <Button variant={danger ? 'danger' : 'primary'} onClick={go} disabled={busy}>{busy ? 'Working…' : confirmLabel}</Button>
      </div>
    </DialogFrame>
  )
}

export function FormDialog({ title, submitLabel, onSubmit, onClose, children, canSubmit = true }: {
  title: string; submitLabel: string; onSubmit: () => Promise<void>; onClose: () => void
  children: ReactNode; canSubmit?: boolean
}) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  async function submit(e: FormEvent) {
    e.preventDefault()
    setBusy(true); setError(null)
    try { await onSubmit(); onClose() } catch (err) { setError(err instanceof Error ? err.message : String(err)) } finally { setBusy(false) }
  }
  return (
    <DialogFrame title={title} onClose={onClose}>
      <form onSubmit={submit} style={{ display: 'grid', gap: 14 }}>
        {children}
        {error && <p className="form-error" role="alert">{error}</p>}
        <div className="dialog-actions">
          <Button onClick={onClose} disabled={busy}>Cancel</Button>
          <button type="submit" className="btn primary" disabled={busy || !canSubmit}>{busy ? 'Saving…' : submitLabel}</button>
        </div>
      </form>
    </DialogFrame>
  )
}
