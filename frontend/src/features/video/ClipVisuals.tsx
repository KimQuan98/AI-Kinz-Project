import { filmstripTiles } from './virtual'
import { useEffect, useRef, useState } from 'react'
import type { FilmstripInfo, WaveformInfo } from '../../types/video'

// Waveform peaks are fetched once per file and shared by every clip of it.
const peakCache = new Map<string, Promise<number[]>>()

function loadPeaks(url: string): Promise<number[]> {
  let p = peakCache.get(url)
  if (!p) {
    p = fetch(url, { credentials: 'same-origin' })
      .then((r) => (r.ok ? r.json() : Promise.reject(new Error(String(r.status)))))
      .then((d: { peaks: number[] }) => d.peaks)
    p.catch(() => peakCache.delete(url))
    peakCache.set(url, p)
  }
  return p
}

const MAX_CANVAS = 4096          // wider clips are drawn scaled (CSS stretches the canvas)

/** The clip's part of the waveform (source in → out), one bar per pixel. */
export function ClipWaveform({ info, inUs, outUs, width, height }: {
  info: WaveformInfo; inUs: number; outUs: number; width: number; height: number
}) {
  const ref = useRef<HTMLCanvasElement>(null)
  const [peaks, setPeaks] = useState<number[] | null>(null)
  useEffect(() => {
    let live = true
    loadPeaks(info.url).then((p) => { if (live) setPeaks(p) }).catch(() => { /* drawn without a waveform */ })
    return () => { live = false }
  }, [info.url])
  const w = Math.max(1, Math.min(MAX_CANVAS, Math.round(width)))
  useEffect(() => {
    const c = ref.current
    if (!c || !peaks) return
    const ctx = c.getContext('2d')
    if (!ctx) return
    ctx.clearRect(0, 0, w, height)
    ctx.fillStyle = 'rgba(71, 214, 160, 0.75)'
    const a = (inUs / 1e6) * info.rate, b = (outUs / 1e6) * info.rate
    const per = (b - a) / w
    const mid = height / 2
    for (let x = 0; x < w; x++) {
      const i0 = Math.floor(a + x * per), i1 = Math.max(i0 + 1, Math.floor(a + (x + 1) * per))
      let mx = 0
      for (let i = i0; i < i1 && i < peaks.length; i++) mx = Math.max(mx, peaks[i] ?? 0)
      const h = Math.max(1, (mx / 255) * (height - 2))
      ctx.fillRect(x, mid - h / 2, 1, h)
    }
  }, [peaks, w, height, inUs, outUs, info.rate])
  return <canvas ref={ref} className="clip-wave" width={w} height={height} aria-hidden="true" />
}

/** Filmstrip tiles across a video clip: each tile shows the source frame
 *  nearest to the time at its left edge. Only the tiles in the visible slice
 *  [visibleFrom, visibleTo) px of the clip are drawn (M5 virtualisation); the
 *  80-tile cap bounds the visible tiles. */
export function ClipFilmstrip({ info, inUs, speed, width, height, pps, visibleFrom = 0, visibleTo = Infinity }: {
  info: FilmstripInfo; inUs: number; speed: number; width: number; height: number; pps: number
  visibleFrom?: number; visibleTo?: number
}) {
  const tileW = Math.max(8, Math.round((height * info.tile_w) / info.tile_h))
  const rows = Math.ceil(info.count / info.cols)
  const tiles = []
  for (const k of filmstripTiles(width, tileW, visibleFrom, visibleTo)) {
    const srcS = inUs / 1e6 + ((k * tileW) / pps) * speed
    const idx = Math.min(info.count - 1, Math.max(0, Math.floor(srcS / info.interval_s)))
    const col = idx % info.cols, row = Math.floor(idx / info.cols)
    tiles.push(
      <span key={k} className="clip-tile" style={{
        left: k * tileW, width: tileW, height,
        backgroundImage: `url(${info.url})`,
        backgroundSize: `${info.cols * tileW}px ${rows * height}px`,
        backgroundPosition: `${-col * tileW}px ${-row * height}px`,
      }} />,
    )
  }
  return <span className="clip-strip" aria-hidden="true">{tiles}</span>
}
