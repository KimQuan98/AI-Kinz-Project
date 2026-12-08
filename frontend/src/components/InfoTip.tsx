// Compact field help (M6 S4 owner UI follow-up): an information icon beside a
// field label instead of a paragraph under the field. The explanation shows on
// hover, on keyboard focus and on click (click keeps it open until Escape, a
// second click or a click elsewhere). It is drawn in a layer over the page
// (fixed position, kept inside the viewport), so a scrolling panel never clips it.
// The same text is always in the page as a visually hidden description that the
// icon and the field's control point to, so screen readers hear it without opening it.
import { Info } from 'lucide-react'
import { useCallback, useEffect, useLayoutEffect, useRef, useState, type ReactNode } from 'react'
import { createPortal } from 'react-dom'
import { placeTip } from './tipPlacement'

const HIDE_DELAY_MS = 120

export function InfoTip({ id, label, children, testId }: {
  /** Id of the hidden description: point the field's control at it with aria-describedby. */
  id: string
  /** The field's name: the icon is announced as "About <label>". */
  label: string
  children: ReactNode
  testId?: string
}) {
  const btn = useRef<HTMLButtonElement>(null)
  const tip = useRef<HTMLDivElement>(null)
  const [hover, setHover] = useState(false)
  const [focus, setFocus] = useState(false)
  const [pinned, setPinned] = useState(false)
  const [pos, setPos] = useState<{ left: number; top: number; above: boolean } | null>(null)
  const hideTimer = useRef<number | undefined>(undefined)
  const open = hover || focus || pinned

  const enter = () => { window.clearTimeout(hideTimer.current); setHover(true) }
  // The pointer may cross the gap into the tooltip (so its text can be selected): wait briefly before hiding.
  const leave = () => { window.clearTimeout(hideTimer.current); hideTimer.current = window.setTimeout(() => setHover(false), HIDE_DELAY_MS) }
  useEffect(() => () => window.clearTimeout(hideTimer.current), [])

  const place = useCallback(() => {
    const b = btn.current?.getBoundingClientRect()
    const t = tip.current
    if (!b || !t) return
    setPos(placeTip(b, t.offsetWidth, t.offsetHeight, document.documentElement.clientWidth, document.documentElement.clientHeight))
  }, [])
  useLayoutEffect(() => {
    if (!open) return                    // placed again (before paint) the next time it opens
    place()
    window.addEventListener('scroll', place, true)
    window.addEventListener('resize', place)
    return () => { window.removeEventListener('scroll', place, true); window.removeEventListener('resize', place) }
  }, [open, place])

  // A pinned tip closes on Escape or a click anywhere else.
  useEffect(() => {
    if (!open) return
    const key = (e: KeyboardEvent) => {
      if (e.key !== 'Escape') return
      e.stopPropagation()
      setPinned(false); setHover(false); setFocus(false)
    }
    const down = (e: PointerEvent) => {
      const n = e.target as Node
      if (!btn.current?.contains(n) && !tip.current?.contains(n)) { setPinned(false); setHover(false) }
    }
    window.addEventListener('keydown', key, true)
    window.addEventListener('pointerdown', down, true)
    return () => { window.removeEventListener('keydown', key, true); window.removeEventListener('pointerdown', down, true) }
  }, [open])

  return (
    <>
      <button ref={btn} type="button" className={`info-tip${open ? ' open' : ''}`} aria-label={`About ${label}`}
        aria-describedby={id} aria-expanded={open} data-testid={testId ? `${testId}-icon` : undefined}
        onMouseEnter={enter} onMouseLeave={leave} onFocus={() => setFocus(true)} onBlur={() => setFocus(false)}
        onClick={() => setPinned((p) => !p)}>
        <Info size={14} aria-hidden="true" />
      </button>
      <span id={id} className="sr-only" data-testid={testId}>{children}</span>
      {open && createPortal(
        <div ref={tip} className={`info-tip-pop${pos?.above ? ' above' : ''}`} role="tooltip" aria-hidden="true"
          data-testid={testId ? `${testId}-pop` : undefined}
          style={{ left: pos?.left ?? -9999, top: pos?.top ?? -9999, visibility: pos ? 'visible' : 'hidden' }}
          onMouseEnter={enter} onMouseLeave={leave}>
          {children}
        </div>, document.body)}
    </>
  )
}

/** One form field in three columns: label, a fixed-width information-icon slot (kept empty when the field
 *  has no help, so every control starts and ends at the same place), and the control. */
export function FieldRow({ label, htmlFor, labelId, help, helpId, helpTestId, children, testId, className = '' }: {
  label: ReactNode; htmlFor?: string; labelId?: string
  help?: ReactNode; helpId?: string; helpTestId?: string
  children: ReactNode; testId?: string; className?: string
}) {
  const name = typeof label === 'string' ? label : 'this field'
  return (
    <div className={`field-row ${className}`} data-testid={testId}>
      {htmlFor ? <label className="field-row-label" htmlFor={htmlFor} id={labelId}>{label}</label>
        : <span className="field-row-label" id={labelId}>{label}</span>}
      <span className="field-row-info">
        {help && helpId ? <InfoTip id={helpId} label={name} testId={helpTestId}>{help}</InfoTip> : null}
      </span>
      <div className="field-row-control">{children}</div>
    </div>
  )
}
