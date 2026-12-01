import { useRef, useState, type KeyboardEvent, type PointerEvent } from 'react'

export type CompareMode = 'slider' | 'side'

/**
 * Before/after comparison. "slider": the after image is revealed over the
 * before image up to a draggable divider. "side": both next to each other.
 */
export function CompareView({ before, after, beforeLabel, afterLabel, mode, busy }: {
  before: string; after: string; beforeLabel: string; afterLabel: string; mode: CompareMode; busy?: boolean
}) {
  const [pos, setPos] = useState(50)
  const box = useRef<HTMLDivElement>(null)
  const dragging = useRef(false)

  const moveTo = (clientX: number) => {
    const r = box.current?.getBoundingClientRect()
    if (!r || r.width === 0) return
    setPos(Math.max(0, Math.min(100, ((clientX - r.left) / r.width) * 100)))
  }
  const onDown = (e: PointerEvent) => {
    dragging.current = true
    ;(e.target as Element).setPointerCapture?.(e.pointerId)
    moveTo(e.clientX)
  }
  const onKey = (e: KeyboardEvent) => {
    if (e.key === 'ArrowLeft') setPos((p) => Math.max(0, p - 5))
    if (e.key === 'ArrowRight') setPos((p) => Math.min(100, p + 5))
  }

  if (mode === 'side') {
    return (
      <div className={`compare-side ${busy ? 'busy' : ''}`}>
        <figure><img src={before} alt={beforeLabel} /><figcaption>{beforeLabel}</figcaption></figure>
        <figure><img src={after} alt={afterLabel} /><figcaption>{afterLabel}</figcaption></figure>
      </div>
    )
  }
  return (
    <div ref={box} className={`compare-slider ${busy ? 'busy' : ''}`}
      onPointerDown={onDown} onPointerMove={(e) => dragging.current && moveTo(e.clientX)}
      onPointerUp={() => { dragging.current = false }} onPointerCancel={() => { dragging.current = false }}>
      <img src={before} alt={beforeLabel} draggable={false} />
      <img src={after} alt={afterLabel} draggable={false} className="compare-after"
        style={{ clipPath: `inset(0 0 0 ${pos}%)` }} />
      <div className="compare-divider" style={{ left: `${pos}%` }}>
        <button type="button" className="compare-handle" role="slider" aria-label="Compare before and after"
          aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(pos)} onKeyDown={onKey} />
      </div>
      <span className="compare-tag left">{beforeLabel}</span>
      <span className="compare-tag right">{afterLabel}</span>
    </div>
  )
}
