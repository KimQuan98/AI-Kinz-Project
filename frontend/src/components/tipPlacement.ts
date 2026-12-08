// Tooltip placement for InfoTip (kept apart so the component file exports only components).
const MARGIN = 8
const GAP = 6

/** Where to draw a tooltip of w×h for an icon at `b`: centred under it (above when there is no room below),
 *  always at least MARGIN inside a vw×vh viewport when it fits. */
export function placeTip(b: { left: number; top: number; bottom: number; width: number }, w: number, h: number, vw: number, vh: number) {
  const left = Math.min(Math.max(MARGIN, b.left + b.width / 2 - w / 2), Math.max(MARGIN, vw - w - MARGIN))
  const below = b.bottom + GAP
  const above = below + h > vh - MARGIN && b.top - GAP - h >= MARGIN
  return { left, top: above ? b.top - GAP - h : Math.min(below, Math.max(MARGIN, vh - h - MARGIN)), above }
}

