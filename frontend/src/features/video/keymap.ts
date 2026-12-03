// The Video Studio key map (PHASE3_M6_PLAN §8.1). One table drives the key
// handler, the ? help dialog and the tests (no duplicates, no reserved
// browser combinations).

export type KeyAction =
  | 'playPause' | 'shuttleBack' | 'shuttleStop' | 'shuttleForward'
  | 'frameBack' | 'frameForward' | 'secondBack' | 'secondForward' | 'home' | 'end'
  | 'nudgeFrameBack' | 'nudgeFrameForward' | 'nudgeSecondBack' | 'nudgeSecondForward'
  | 'zoomIn' | 'zoomOut' | 'selectAll'
  | 'focusPrevClip' | 'focusNextClip' | 'focusPrevTrack' | 'focusNextTrack' | 'toggleSelect'
  | 'help' | 'split' | 'lift' | 'ripple' | 'undo' | 'redo' | 'save' | 'deselect'

export interface KeyBinding {
  action: KeyAction
  /** `KeyboardEvent.key`, lower-cased for letters. */
  key: string
  ctrl?: boolean
  /** true / false must match; 'any' ignores Shift (symbol keys whose shifted form differs by layout). */
  shift?: boolean | 'any'
  label: string
  help: string
  group: 'Playback' | 'Playhead' | 'Editing' | 'Selection and focus' | 'View' | 'General'
}

const B = (action: KeyAction, key: string, label: string, help: string, group: KeyBinding['group'],
  o: Partial<Pick<KeyBinding, 'ctrl' | 'shift'>> = {}): KeyBinding => ({ action, key, label, help, group, ctrl: false, shift: false, ...o })

export const KEYMAP: KeyBinding[] = [
  B('playPause', ' ', 'Space', 'Play or pause', 'Playback'),
  B('shuttleForward', 'l', 'L', 'Play forward; press again for 2× and 4×', 'Playback'),
  B('shuttleStop', 'k', 'K', 'Pause. Hold K and press J or L to step one frame', 'Playback'),
  B('shuttleBack', 'j', 'J', 'Step backward (no sound); press again for 2× and 4×', 'Playback'),
  B('frameBack', 'arrowleft', '←', 'Back one frame', 'Playhead'),
  B('frameForward', 'arrowright', '→', 'Forward one frame', 'Playhead'),
  B('secondBack', 'arrowleft', 'Shift+←', 'Back one second', 'Playhead', { shift: true }),
  B('secondForward', 'arrowright', 'Shift+→', 'Forward one second', 'Playhead', { shift: true }),
  B('home', 'home', 'Home', 'Go to the start', 'Playhead'),
  B('end', 'end', 'End', 'Go to the end', 'Playhead'),
  B('nudgeFrameBack', ',', ',', 'Move the selected clips or captions one frame earlier', 'Editing'),
  B('nudgeFrameForward', '.', '.', 'Move the selected clips or captions one frame later', 'Editing'),
  B('nudgeSecondBack', '<', 'Shift+, (<)', 'Move the selection one second earlier', 'Editing', { shift: 'any' }),
  B('nudgeSecondForward', '>', 'Shift+. (>)', 'Move the selection one second later', 'Editing', { shift: 'any' }),
  B('split', 's', 'S', 'Split at the playhead', 'Editing'),
  B('lift', 'delete', 'Delete', 'Delete and leave the gap', 'Editing'),
  B('lift', 'backspace', 'Backspace', 'Delete and leave the gap', 'Editing'),
  B('ripple', 'delete', 'Shift+Delete', 'Delete and close the gap', 'Editing', { shift: true }),
  B('ripple', 'backspace', 'Shift+Backspace', 'Delete and close the gap', 'Editing', { shift: true }),
  B('undo', 'z', 'Ctrl+Z', 'Undo', 'Editing', { ctrl: true }),
  B('redo', 'z', 'Ctrl+Shift+Z', 'Redo', 'Editing', { ctrl: true, shift: true }),
  B('redo', 'y', 'Ctrl+Y', 'Redo', 'Editing', { ctrl: true }),
  B('selectAll', 'a', 'Ctrl+A', 'Select every clip and caption', 'Selection and focus', { ctrl: true }),
  B('focusPrevClip', 'arrowleft', 'Ctrl+←', 'Focus the previous clip on the track', 'Selection and focus', { ctrl: true }),
  B('focusNextClip', 'arrowright', 'Ctrl+→', 'Focus the next clip on the track', 'Selection and focus', { ctrl: true }),
  B('focusPrevTrack', 'arrowup', 'Ctrl+↑', 'Focus a clip on the track above', 'Selection and focus', { ctrl: true }),
  B('focusNextTrack', 'arrowdown', 'Ctrl+↓', 'Focus a clip on the track below', 'Selection and focus', { ctrl: true }),
  B('toggleSelect', 'enter', 'Enter', 'Select or deselect the focused clip or caption', 'Selection and focus'),
  B('deselect', 'escape', 'Escape', 'Clear the selection', 'Selection and focus'),
  B('zoomIn', '=', '= or +', 'Zoom in around the playhead', 'View', { shift: 'any' }),
  B('zoomIn', '+', '+', 'Zoom in around the playhead (also on the number pad)', 'View', { shift: 'any' }),
  B('zoomOut', '-', '−', 'Zoom out around the playhead (also on the number pad)', 'View', { shift: 'any' }),
  B('help', '?', '?', 'Show this list', 'General', { shift: 'any' }),
  B('save', 's', 'Ctrl+S', 'Save now and keep this point in the history', 'General', { ctrl: true }),
]

/** Combinations the browser or the system owns; the map must never use them. */
export const RESERVED: { key: string; ctrl?: boolean; alt?: boolean; shift?: boolean }[] = [
  { key: 'arrowleft', alt: true }, { key: 'arrowright', alt: true },          // Back / Forward
  { key: 'alt' },                                                              // opens the browser menu
  { key: '=', ctrl: true }, { key: '+', ctrl: true }, { key: '-', ctrl: true }, { key: '0', ctrl: true },   // page zoom
  { key: 'l', ctrl: true }, { key: 't', ctrl: true }, { key: 'w', ctrl: true }, { key: 'n', ctrl: true },
  { key: 'f5' }, { key: 'f11' }, { key: 'tab' },
]

export interface KeyLike { key: string; ctrlKey: boolean; metaKey: boolean; shiftKey: boolean; altKey: boolean }

const norm = (k: string) => (k.length === 1 ? k.toLowerCase() : k.toLowerCase())

/** The action for a key press, or null. Alt combinations are never used. */
export function matchKey(e: KeyLike): KeyAction | null {
  if (e.altKey) return null
  const key = norm(e.key === 'Add' ? '+' : e.key === 'Subtract' ? '-' : e.key)
  const ctrl = e.ctrlKey || e.metaKey
  for (const b of KEYMAP) {
    if (b.key !== key || !!b.ctrl !== ctrl) continue
    if (b.shift !== 'any' && !!b.shift !== e.shiftKey) continue
    return b.action
  }
  return null
}

/** Pairs of bindings that would fire for the same key press. */
export function duplicateBindings(map: KeyBinding[] = KEYMAP): [KeyBinding, KeyBinding][] {
  const out: [KeyBinding, KeyBinding][] = []
  for (let i = 0; i < map.length; i++) for (let j = i + 1; j < map.length; j++) {
    const a = map[i]!, b = map[j]!
    if (a.key !== b.key || !!a.ctrl !== !!b.ctrl) continue
    if (a.shift === 'any' || b.shift === 'any' || !!a.shift === !!b.shift) out.push([a, b])
  }
  return out
}

export function reservedBindings(map: KeyBinding[] = KEYMAP): KeyBinding[] {
  return map.filter((b) => RESERVED.some((r) => r.key === b.key && !!r.ctrl === !!b.ctrl && !r.alt
    && (r.shift === undefined || b.shift === 'any' || !!r.shift === !!b.shift)))
}

// ── J / K / L shuttle ────────────────────────────────────────────────────────

export const SHUTTLE_RATES = [1, 2, 4] as const

/**
 * The next shuttle rate: L plays forward (again: 2×, 4×), J backward
 * (again: 2×, 4×), K stops. Reversing direction starts again at 1×.
 */
export function nextShuttle(rate: number, key: 'j' | 'k' | 'l'): number {
  if (key === 'k') return 0
  if (key === 'l') return rate <= 0 ? 1 : Math.min(4, rate * 2)
  return rate >= 0 ? -1 : Math.max(-4, rate * 2)
}

/** Backward play is stepped: every STEP_MS the playhead goes back this much. */
export const REVERSE_STEP_MS = 40

// ── where keys apply ─────────────────────────────────────────────────────────

/** Text, number, select and slider fields keep their own keys (arrows, Home, End, Enter, Space…). */
export function ownsKeys(el: Element | null): boolean {
  if (!el || !(el instanceof HTMLElement)) return false
  if (el.isContentEditable) return true
  const tag = el.tagName
  if (tag === 'TEXTAREA' || tag === 'SELECT') return true
  if (tag === 'INPUT') {
    const type = (el as HTMLInputElement).type
    return type !== 'checkbox' && type !== 'radio' && type !== 'button' && type !== 'submit'
  }
  const role = el.getAttribute('role')
  return (role === 'slider' || role === 'separator' || role === 'spinbutton') && el.dataset.globalKeys !== 'true'
}

/** A modal dialog is open: the editor's keys are off until it closes. */
export function dialogOpen(doc: Document = document): boolean {
  return !!doc.querySelector('[aria-modal="true"]')
}
