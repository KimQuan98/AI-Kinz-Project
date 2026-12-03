import { useRef, useState, type FormEvent, type ReactNode } from 'react'
import { useFocusTrap } from './focusTrap'
import { Button } from './ui'

export function DialogFrame({ title, children, onClose }: { title: string; children: ReactNode; onClose: () => void }) {
  const ref = useRef<HTMLDivElement>(null)
  // Focus moves in, Tab stays inside, Escape closes, focus returns on close (M6).
  useFocusTrap(ref, onClose, 'input, select, textarea, button')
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

/** A modal (alert)dialog with a focus trap, for dialogs with their own layout. */
export function ModalDialog({ label, role = 'dialog', onEscape, className = '', initial, children }: {
  label: string; role?: 'dialog' | 'alertdialog'; onEscape?: () => void; className?: string
  /** CSS selector of the element to focus first (default: the first focusable one). */
  initial?: string; children: ReactNode
}) {
  const ref = useRef<HTMLDivElement>(null)
  useFocusTrap(ref, onEscape, initial)
  return (
    <div className="dialog-backdrop">
      <div className={`dialog ${className}`} role={role} aria-modal="true" aria-label={label} ref={ref}>{children}</div>
    </div>
  )
}
