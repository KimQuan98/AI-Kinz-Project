import { useEffect, useRef, type RefObject } from 'react'

const FOCUSABLE = 'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])'

/** The keyboard-reachable elements inside `root`, in tab order. */
export function focusables(root: HTMLElement): HTMLElement[] {
  return [...root.querySelectorAll<HTMLElement>(FOCUSABLE)].filter((el) => !el.hasAttribute('inert') && el.getClientRects().length > 0)
}

/**
 * A modal dialog's focus (M6 accessibility): focus moves into the dialog when
 * it opens, Tab and Shift+Tab cycle inside it, Escape calls `onEscape`, and
 * focus returns to where it was when the dialog closes.
 */
export function useFocusTrap(ref: RefObject<HTMLElement | null>, onEscape?: () => void, initial?: string) {
  const esc = useRef(onEscape)
  useEffect(() => { esc.current = onEscape })
  useEffect(() => {
    const prev = document.activeElement as HTMLElement | null
    const root = ref.current
    if (root) {
      const first = (initial ? root.querySelector<HTMLElement>(initial) : null) ?? focusables(root)[0] ?? root
      if (first === root && !root.hasAttribute('tabindex')) root.tabIndex = -1
      first.focus()
    }
    const onKey = (e: KeyboardEvent) => {
      const r = ref.current
      if (!r) return
      if (e.key === 'Escape' && esc.current) { e.preventDefault(); esc.current(); return }
      if (e.key !== 'Tab') return
      const els = focusables(r)
      if (!els.length) { e.preventDefault(); return }
      const i = els.indexOf(document.activeElement as HTMLElement)
      if (e.shiftKey && (i <= 0)) { e.preventDefault(); els[els.length - 1]!.focus() }
      else if (!e.shiftKey && (i === -1 || i === els.length - 1)) { e.preventDefault(); els[0]!.focus() }
    }
    window.addEventListener('keydown', onKey)
    return () => {
      window.removeEventListener('keydown', onKey)
      if (prev && document.contains(prev)) prev.focus()
    }
  }, [ref, initial])
}
