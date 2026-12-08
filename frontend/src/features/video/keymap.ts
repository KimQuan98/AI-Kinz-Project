// The Video Studio key map (PHASE3_M6_PLAN §8.1). One table drives the key
// handler, the shortcut guide (KeyboardHelp), the controls' tooltips and the
// tests (no duplicates, no reserved browser combinations). New M6 shortcuts
// (captions, audio) are added here, never in a second table.

export type KeyAction =
  | 'playPause' | 'shuttleBack' | 'shuttleStop' | 'shuttleForward'
  | 'frameBack' | 'frameForward' | 'secondBack' | 'secondForward' | 'home' | 'end'
  | 'nudgeFrameBack' | 'nudgeFrameForward' | 'nudgeSecondBack' | 'nudgeSecondForward'
  | 'zoomIn' | 'zoomOut' | 'selectAll'
  | 'focusPrevClip' | 'focusNextClip' | 'focusPrevTrack' | 'focusNextTrack' | 'toggleSelect'
  | 'help' | 'split' | 'lift' | 'ripple' | 'undo' | 'redo' | 'save' | 'deselect' | 'openCaption'

export type KeyGroup =
  | 'Playback' | 'Playhead navigation' | 'Clip and caption editing' | 'Selection and keyboard focus'
  | 'Timeline zoom and view' | 'General actions'

/** The order of the groups in the shortcut guide. */
export const KEY_GROUPS: KeyGroup[] = ['Playback', 'Playhead navigation', 'Clip and caption editing',
  'Selection and keyboard focus', 'Timeline zoom and view', 'General actions']

export interface KeyBinding {
  action: KeyAction
  /** `KeyboardEvent.key`, lower-cased for letters. */
  key: string
  ctrl?: boolean
  /** true / false must match; 'any' ignores Shift (symbol keys whose shifted form differs by layout). */
  shift?: boolean | 'any'
  label: string
  /** What the key does, in the words the guide shows. Bindings of one action share it. */
  help: string
  group: KeyGroup
}

const B = (action: KeyAction, key: string, label: string, help: string, group: KeyGroup,
  o: Partial<Pick<KeyBinding, 'ctrl' | 'shift'>> = {}): KeyBinding => ({ action, key, label, help, group, ctrl: false, shift: false, ...o })

const ZOOM_IN = 'Zoom in around the playhead (the number-pad + works too)'
const ZOOM_OUT = 'Zoom out around the playhead (the number-pad − works too)'
const LIFT = 'Delete the selected clips or captions and leave the gap'
const RIPPLE = 'Delete the selected clips or captions and close the gap'

export const KEYMAP: KeyBinding[] = [
  B('playPause', ' ', 'Space', 'Play or pause', 'Playback'),
  B('shuttleForward', 'l', 'L', 'Play forward. Press again for 2×, then 4×', 'Playback'),
  B('shuttleStop', 'k', 'K', 'Pause. Hold K and tap L or J to step one frame forward or back', 'Playback'),
  B('shuttleBack', 'j', 'J', 'Step backward, without sound. Press again for 2×, then 4×', 'Playback'),
  B('frameBack', 'arrowleft', '←', 'Move the playhead back one frame', 'Playhead navigation'),
  B('frameForward', 'arrowright', '→', 'Move the playhead forward one frame', 'Playhead navigation'),
  B('secondBack', 'arrowleft', 'Shift+←', 'Move the playhead back one second', 'Playhead navigation', { shift: true }),
  B('secondForward', 'arrowright', 'Shift+→', 'Move the playhead forward one second', 'Playhead navigation', { shift: true }),
  B('home', 'home', 'Home', 'Go to the start of the sequence', 'Playhead navigation'),
  B('end', 'end', 'End', 'Go to the end of the sequence', 'Playhead navigation'),
  B('nudgeFrameBack', ',', ',', 'Nudge the selected clips or captions one frame earlier', 'Clip and caption editing'),
  B('nudgeFrameForward', '.', '.', 'Nudge the selected clips or captions one frame later', 'Clip and caption editing'),
  B('nudgeSecondBack', '<', 'Shift+, (<)', 'Nudge the selected clips or captions one second earlier', 'Clip and caption editing', { shift: 'any' }),
  B('nudgeSecondForward', '>', 'Shift+. (>)', 'Nudge the selected clips or captions one second later', 'Clip and caption editing', { shift: 'any' }),
  B('split', 's', 'S', 'Split the clips under the playhead', 'Clip and caption editing'),
  B('openCaption', 'e', 'E', 'Edit the selected or focused caption: opens the Captions tab on its track, scrolls to it and puts the cursor in its text', 'Clip and caption editing'),
  B('lift', 'delete', 'Delete', LIFT, 'Clip and caption editing'),
  B('lift', 'backspace', 'Backspace', LIFT, 'Clip and caption editing'),
  B('ripple', 'delete', 'Shift+Delete', RIPPLE, 'Clip and caption editing', { shift: true }),
  B('ripple', 'backspace', 'Shift+Backspace', RIPPLE, 'Clip and caption editing', { shift: true }),
  B('undo', 'z', 'Ctrl+Z', 'Undo the last edit', 'Clip and caption editing', { ctrl: true }),
  B('redo', 'z', 'Ctrl+Shift+Z', 'Redo the edit you undid', 'Clip and caption editing', { ctrl: true, shift: true }),
  B('redo', 'y', 'Ctrl+Y', 'Redo the edit you undid', 'Clip and caption editing', { ctrl: true }),
  B('selectAll', 'a', 'Ctrl+A', 'Select every clip and caption (from the timeline)', 'Selection and keyboard focus', { ctrl: true }),
  B('focusPrevClip', 'arrowleft', 'Ctrl+←', 'Move keyboard focus to the previous clip on the track', 'Selection and keyboard focus', { ctrl: true }),
  B('focusNextClip', 'arrowright', 'Ctrl+→', 'Move keyboard focus to the next clip on the track', 'Selection and keyboard focus', { ctrl: true }),
  B('focusPrevTrack', 'arrowup', 'Ctrl+↑', 'Move keyboard focus to a clip on the track above', 'Selection and keyboard focus', { ctrl: true }),
  B('focusNextTrack', 'arrowdown', 'Ctrl+↓', 'Move keyboard focus to a clip on the track below', 'Selection and keyboard focus', { ctrl: true }),
  B('toggleSelect', 'enter', 'Enter', 'Select or deselect the focused clip or caption (Space does the same on a focused clip or caption)', 'Selection and keyboard focus'),
  B('deselect', 'escape', 'Escape', 'Clear the selection', 'Selection and keyboard focus'),
  B('zoomIn', '=', '=', ZOOM_IN, 'Timeline zoom and view', { shift: 'any' }),
  B('zoomIn', '+', '+', ZOOM_IN, 'Timeline zoom and view', { shift: 'any' }),
  B('zoomOut', '-', '−', ZOOM_OUT, 'Timeline zoom and view', { shift: 'any' }),
  B('help', '?', '?', 'Open this keyboard shortcut guide', 'General actions', { shift: 'any' }),
  B('save', 's', 'Ctrl+S', 'Save now and keep this point in the history', 'General actions', { ctrl: true }),
]

/**
 * Mouse and trackpad gestures, shown in the same guide. They are handled by
 * the timeline itself (TimelinePanel), not by the key handler.
 */
export interface Gesture { label: string; help: string; group: KeyGroup }
export const GESTURES: Gesture[] = [
  { label: 'Alt+drag on a clip', help: 'Move the playhead instead of the clip', group: 'Playhead navigation' },
  { label: 'Shift+drag', help: 'On an empty part of a track: select the clips and captions inside a box', group: 'Selection and keyboard focus' },
  { label: 'Ctrl+Shift+drag', help: 'Add the clips and captions inside the box to the current selection', group: 'Selection and keyboard focus' },
  { label: 'Double-click a caption', help: 'Edit it: opens the Captions tab on its track, scrolls to it and puts the cursor in its text (E does the same for the selected caption)', group: 'Clip and caption editing' },
  { label: 'Shift+click or Ctrl+click', help: 'Add a clip or caption to the selection, or take it out', group: 'Selection and keyboard focus' },
  { label: 'Ctrl+mouse wheel', help: 'Zoom around the pointer', group: 'Timeline zoom and view' },
  { label: 'Shift+mouse wheel', help: 'Scroll along the timeline', group: 'Timeline zoom and view' },
  { label: 'Click a caption group (or Enter on it)', help: 'At low zoom, captions too close together to tell apart are drawn as one striped group: zoom in on it, then select a caption', group: 'Timeline zoom and view' },
]

/** When the shortcuts work (shown at the top of the guide). */
export const KEY_CONDITIONS: string[] = [
  'Shortcuts work while the Video Studio editor has focus: the timeline, the media bin, the preview or the page itself.',
  'They are off while you type in a text, number or time field, and while a dialog (such as this guide) is open.',
  'Space and Enter press a focused button, tick a focused box, or select a focused clip or caption, instead of playing.',
  'While an Auto Edit result is shown it is read-only: only playback, the playhead, zoom and this guide work.',
  'On a Mac, ⌘ works wherever Ctrl is listed.',
]

/** Shortcuts that are easy to confuse. */
export const KEY_NOTES: string[] = [
  'The arrow keys move the playhead. Comma and period (, .) nudge the selected clips or captions. Ctrl+arrow keys only move keyboard focus between clips and tracks; they change neither the playhead nor the selection (press Enter to select).',
  'Shift+drag selects the clips in a box and replaces the selection; Ctrl+Shift+drag adds them to what is already selected. Escape cancels a box while you drag.',
]

export interface HelpRow { keys: string[]; help: string; mouse: boolean }

/** The guide's rows, group by group: the bindings of one action share a row, then the gestures. */
export function helpRows(): { group: KeyGroup; rows: HelpRow[] }[] {
  return KEY_GROUPS.map((group) => {
    const rows: HelpRow[] = []
    const byAction = new Map<KeyAction, HelpRow>()
    for (const b of KEYMAP.filter((x) => x.group === group)) {
      const row = byAction.get(b.action)
      if (row) { row.keys.push(b.label); continue }
      const r = { keys: [b.label], help: b.help, mouse: false }
      byAction.set(b.action, r); rows.push(r)
    }
    for (const g of GESTURES.filter((x) => x.group === group)) rows.push({ keys: [g.label], help: g.help, mouse: true })
    return { group, rows }
  })
}

/** The keys of an action for a control's tooltip, e.g. "= or +". */
export function shortcutHint(action: KeyAction): string {
  return KEYMAP.filter((b) => b.action === action).map((b) => b.label).join(' or ')
}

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

const PRESS_ROLES = new Set(['button', 'checkbox', 'switch', 'radio', 'tab', 'menuitem', 'option', 'link'])

/** Controls that Space and Enter press or tick: native buttons, links and inputs, and ARIA controls (role="button"…). */
export function pressesOwnKeys(el: Element | null): boolean {
  if (!el || !(el instanceof HTMLElement)) return false
  if (el.tagName === 'BUTTON' || el.tagName === 'A' || el.tagName === 'INPUT') return true
  return PRESS_ROLES.has(el.getAttribute('role') ?? '')
}

/** A modal dialog is open: the editor's keys are off until it closes. */
export function dialogOpen(doc: Document = document): boolean {
  return !!doc.querySelector('[aria-modal="true"]')
}
