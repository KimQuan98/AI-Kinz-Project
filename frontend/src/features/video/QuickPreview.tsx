import { Pause, Play, SkipBack } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { Button } from '../../components/ui'
import type { PrepareStatus, Timeline } from '../../types/video'
import { type MediaInfo, sequenceEnd } from './commands'
import { audioGraph, level, newMeter, setAudioProbe, unlockAudio } from './audioEngine'
import { audioAt, gainAt, pictureAt, sourceTime } from './playback'
import { type Slot, decide, nextCut, objectPositionX } from './twoPlayer'
import { timecode } from './time'
import { shortcutHint as hint } from './keymap'
import { CaptionOverlay } from './CaptionOverlay'
import { captionTracks } from './captionCommands'
import { useCaptionFonts } from './captionFonts'

const PICTURE_TOLERANCE_S = 0.3        // re-seek the picture when it drifts more than this while playing
const AUDIO_TOLERANCE_S = 0.15
const REPORT_MS = 40                    // how often the playhead is reported while playing

function release(a: { el: HTMLAudioElement; nodes: AudioNode[] }) {
  a.el.pause()
  a.el.removeAttribute('src')
  for (const n of a.nodes) n.disconnect()
}

type Url = (mediaId: string) => string


/**
 * Plays the timeline itself in the browser from the preview copies, following
 * every edit immediately: cuts, clip and track order, hidden tracks, speed,
 * volume, mute/solo and fades. One clock drives everything; media elements
 * are re-seeked when they drift. Transitions, looks, scale/rotation and
 * captions are not drawn here — the rendered preview (M7) shows the exact
 * result. A cover-fit clip's static horizontal position (transform.x, e.g.
 * 9:16 face-centred framing) is shown with object-position.
 *
 * Pictures use TWO elements (M5, twoPlayer.ts): exactly one is visible; the
 * idle one is loaded and seeked ~1.5 s before the next cut and swapped in at
 * the cut, so cuts (also within the same file) do not wait for a seek. Both
 * are muted; sound is unchanged on the Web Audio graph.
 *
 * Audio goes through one Web Audio graph (audioEngine). The Play button
 * resumes it and starts the clips under the playhead inside the click itself,
 * so browser autoplay rules never leave the preview silent.
 */
export function QuickPreview({ doc, media, prep, playheadUs, playing, rate = 1, onTime, onPlaying }: {
  doc: Timeline
  media: Map<string, MediaInfo & { url?: string }>
  prep: Record<string, PrepareStatus>
  playheadUs: number
  playing: boolean
  /** Forward playback speed (L pressed again: 2×, 4×). Backward play is stepped by the page, not played here. */
  rate?: number
  onTime: (us: number) => void
  onPlaying: (p: boolean) => void
}) {
  const videoA = useRef<HTMLVideoElement>(null)
  const videoB = useRef<HTMLVideoElement>(null)
  const frameRef = useRef<HTMLDivElement>(null)
  // Caption overlay (M6 S2): drawn at the frame's real height with the bundled fonts.
  const captionFonts = useCaptionFonts()
  const [frameH, setFrameH] = useState(0)
  useEffect(() => {
    const el = frameRef.current
    if (!el) return
    const ro = new ResizeObserver(() => setFrameH(el.clientHeight))
    ro.observe(el)
    setFrameH(el.clientHeight)
    return () => ro.disconnect()
  }, [])
  const hasCaptions = captionTracks(doc).some((t) => !t.hidden && t.cues.length > 0)
  const imgRef = useRef<HTMLImageElement>(null)
  const slots = useRef<[Slot, Slot]>([{ itemId: null, mediaId: null, ready: false }, { itemId: null, mediaId: null, ready: false }])
  const activeSlot = useRef<0 | 1>(0)
  const late = useRef({ swaps: 0, lateSwaps: 0, since: 0, totalMs: 0, maxMs: 0 })
  const pool = useRef(new Map<string, { el: HTMLAudioElement; nodes: AudioNode[]; gain: GainNode | null; meter: AnalyserNode | null }>())
  const clock = useRef({ t0: playheadUs, n0: 0 })
  const latest = useRef({ doc, playheadUs, playing, rate })
  useEffect(() => { latest.current = { doc, playheadUs, playing, rate } })

  const url: Url = (mid) => prep[mid]?.derivatives.proxy?.url ?? media.get(mid)?.url ?? `/api/v2/media/${mid}/file`
  const audioUrl: Url = (mid) => (media.get(mid)?.media_type === 'video' ? url(mid) : (media.get(mid)?.url ?? `/api/v2/media/${mid}/file`))
  const urlRef = useRef({ url, audioUrl })
  useEffect(() => { urlRef.current = { url, audioUrl } })
  const end = sequenceEnd(doc)

  // Load a clip into one picture element, paused at a source time; it is
  // "ready" once that seek has completed.
  const load = (slot: 0 | 1, item: { id: string; media_id: string }, sourceS: number) => {
    const el = (slot === 0 ? videoA : videoB).current
    if (!el) return
    slots.current[slot] = { itemId: item.id, mediaId: item.media_id, ready: false }
    const src = urlRef.current.url(item.media_id)
    if (!el.paused) el.pause()
    el.onseeked = () => {
      if (slots.current[slot].itemId !== item.id) return
      slots.current[slot] = { ...slots.current[slot], ready: true }
      if (!latest.current.playing) syncRef.current(latest.current.playheadUs, false)
    }
    const seek = () => { el.currentTime = sourceS }
    if (el.dataset.src !== src) { el.dataset.src = src; el.src = src; el.onloadedmetadata = seek }
    else if (el.readyState >= 1) seek()
    else el.onloadedmetadata = seek
  }

  // Draw one moment: picture + audio, seeking when needed.
  const sync = (t: number, isPlaying: boolean) => {
    const d = latest.current.doc
    const els = [videoA.current, videoB.current] as const
    const img = imgRef.current
    const pic = pictureAt(d, t)
    const m = pic ? media.get(pic.item.media_id) : null
    const cur = pic && m?.media_type !== 'image' ? pic.item : null
    const r = decide(slots.current, activeSlot.current, cur, isPlaying ? nextCut(d, t) : null, t)
    if (r.load) load(r.load.slot, r.load.item, r.load.sourceS)
    if (r.swapped) late.current.swaps += 1
    // A late swap = a cut where the next clip was not ready and the last frame was held
    // (the first load when playback starts is not a cut).
    if (r.late && cur && r.visible !== null && !late.current.since) late.current.since = performance.now()
    if (!r.late && late.current.since) {
      const ms = performance.now() - late.current.since
      late.current = { ...late.current, lateSwaps: late.current.lateSwaps + 1, totalMs: late.current.totalMs + ms,
        maxMs: Math.max(late.current.maxMs, ms), since: 0 }
    }
    activeSlot.current = r.active
    els.forEach((el, i) => {
      if (!el) return
      const shown = r.visible === i
      el.style.visibility = shown ? 'visible' : 'hidden'
      if (isPlaying && r.preroll === i) {                            // hidden pre-roll into the coming cut
        const nx = nextCut(d, t)
        if (el.paused && nx?.item) { el.playbackRate = nx.item.speed * latest.current.rate; void el.play().catch(() => { /* not ready */ }) }
        return
      }
      if (!shown || r.late) { if (!el.paused) el.pause() }          // hidden, or holding its last frame
    })
    const v = r.visible !== null ? els[r.visible] : null
    if (v && cur && !r.late && slots.current[r.visible!].itemId === cur.id) {
      const want = sourceTime(cur, t)
      if (!isPlaying || Math.abs(v.currentTime - want) > PICTURE_TOLERANCE_S) {
        if (v.readyState >= 1) v.currentTime = want
      }
      v.playbackRate = cur.speed * latest.current.rate
      v.style.objectFit = cur.fit === 'stretch' ? 'fill' : cur.fit
      const box = frameRef.current
      v.style.objectPosition = cur.fit === 'cover' && cur.transform?.x && box
        ? `${objectPositionX(cur.transform.x, v.videoWidth, v.videoHeight, box.clientWidth, box.clientHeight)}% 50%` : '50% 50%'
      v.style.opacity = String(cur.opacity)
      if (isPlaying && v.paused) void v.play().catch(() => { /* not ready yet */ })
      if (!isPlaying && !v.paused) v.pause()
    }
    if (img) {
      if (pic && m?.media_type === 'image') {
        const src = urlRef.current.url(pic.item.media_id)
        if (img.dataset.src !== src) { img.dataset.src = src; img.src = src }
        img.style.objectFit = pic.item.fit === 'stretch' ? 'fill' : pic.item.fit
        img.style.opacity = String(pic.item.opacity)
        img.style.visibility = 'visible'
      } else img.style.visibility = 'hidden'
    }
    // Audio
    const heard = audioAt(d, t)
    const active = new Set(heard.map((h) => h.item.id))
    for (const [id, a] of pool.current) if (!active.has(id) && !a.el.paused) a.el.pause()
    for (const { item, track } of heard) {
      let a = pool.current.get(item.id)
      const src = urlRef.current.audioUrl(item.media_id)
      if (!a) {
        const el = new Audio()
        el.preload = 'auto'
        // Web Audio carries the gain (clip + track dB can exceed 100 %).
        const g = audioGraph()
        let gain: GainNode | null = null, meter: AnalyserNode | null = null
        const nodes: AudioNode[] = []
        if (g) {
          const srcNode = g.ctx.createMediaElementSource(el)
          gain = g.ctx.createGain()
          meter = newMeter(g.ctx)
          srcNode.connect(gain).connect(meter).connect(g.out)
          nodes.push(srcNode, gain, meter)
        }
        a = { el, nodes, gain, meter }
        pool.current.set(item.id, a)
      }
      if (a.el.dataset.src !== src) { a.el.dataset.src = src; a.el.src = src }
      const want = sourceTime(item, t)
      if (!isPlaying || Math.abs(a.el.currentTime - want) > AUDIO_TOLERANCE_S) {
        if (a.el.readyState >= 1) a.el.currentTime = want
      }
      a.el.playbackRate = item.speed * latest.current.rate
      const g = gainAt(item, track, t)
      if (a.gain) a.gain.gain.value = g
      else a.el.volume = Math.min(1, g)
      if (isPlaying && a.el.paused) void a.el.play().catch(() => { /* not ready yet */ })
      if (!isPlaying && !a.el.paused) a.el.pause()
    }
  }
  const syncRef = useRef(sync)
  useEffect(() => { syncRef.current = sync })

  // Paused: show the frame at the playhead whenever it or the edit changes.
  useEffect(() => {
    if (!playing) syncRef.current(playheadUs, false)
  }, [playheadUs, playing, doc])

  // Playing: one clock (performance.now) drives the playhead and the media.
  useEffect(() => {
    if (!playing) return
    unlockAudio()            // already done by the gesture; harmless if repeated
    const startT = latest.current.playheadUs >= end ? 0 : latest.current.playheadUs
    clock.current = { t0: startT, n0: performance.now() }
    let raf = 0, lastReport = 0
    const tick = (now: number) => {
      const t = clock.current.t0 + (now - clock.current.n0) * 1000 * latest.current.rate
      if (t >= sequenceEnd(latest.current.doc)) {
        onTime(sequenceEnd(latest.current.doc))
        onPlaying(false)
        return
      }
      syncRef.current(t, true)
      if (now - lastReport > REPORT_MS) { lastReport = now; onTime(t) }
      raf = requestAnimationFrame(tick)
    }
    raf = requestAnimationFrame(tick)
    const va = videoA.current, vb = videoB.current, p = pool.current
    return () => {
      cancelAnimationFrame(raf)
      va?.pause(); vb?.pause()
      for (const a of p.values()) a.el.pause()
    }
  }, [playing, end, onTime, onPlaying])

  // A speed change while playing continues from where the playhead is now.
  const lastRate = useRef(rate)
  useEffect(() => {
    if (lastRate.current === rate) return
    const now = performance.now()
    if (latest.current.playing) clock.current = { t0: clock.current.t0 + (now - clock.current.n0) * 1000 * lastRate.current, n0: now }
    lastRate.current = rate
  }, [rate])

  // A seek while playing restarts the clock from the new position.
  useEffect(() => {
    if (!latest.current.playing) return
    const tNow = clock.current.t0 + (performance.now() - clock.current.n0) * 1000 * latest.current.rate
    if (Math.abs(tNow - playheadUs) > 250_000) clock.current = { t0: playheadUs, n0: performance.now() }
  }, [playheadUs])

  // Forget audio elements of clips that no longer exist.
  useEffect(() => {
    const ids = new Set(doc.tracks.flatMap((t) => (t.kind === 'audio' ? t.items.map((i) => i.id) : [])))
    for (const [id, a] of pool.current) if (!ids.has(id)) { release(a); pool.current.delete(id) }
  }, [doc])
  useEffect(() => {
    const p = pool.current, va = videoA.current, vb = videoB.current
    setAudioProbe(() => {
      const pics = [va, vb].filter((x): x is HTMLVideoElement => !!x).map((x) => ({ src: x.dataset.src ?? null,
        time: x.currentTime, paused: x.paused, visible: x.style.visibility === 'visible', muted: x.muted }))
      const v = pics.find((x) => x.visible) ?? null
      return {
      picture: v,
      pictures: pics,
      swaps: { ...late.current },
      clips: Object.fromEntries([...p].map(([id, a]) => [id, {
        src: a.el.dataset.src ?? null, time: a.el.currentTime, paused: a.el.paused,
        gain: a.gain ? a.gain.gain.value : a.el.volume, level: level(a.meter),
      }])),
      }
    })
    return () => {
      setAudioProbe(null)
      for (const a of p.values()) release(a)
      p.clear()
    }
  }, [])

  // Starting playback from the Play button: unlock audio and start the media
  // under the playhead synchronously, inside the click (autoplay rules).
  const start = () => {
    unlockAudio()
    syncRef.current(latest.current.playheadUs >= end ? 0 : latest.current.playheadUs, true)
    onPlaying(true)
  }

  const fps = doc.settings.fps
  return (
    <div className="qp">
      <div className="qp-frame" ref={frameRef} style={{ aspectRatio: `${doc.settings.width} / ${doc.settings.height}`, background: doc.settings.background }}>
        <video ref={videoA} className="qp-media" muted playsInline preload="auto" aria-label="Quick preview of the timeline" style={{ visibility: 'hidden' }} />
        <video ref={videoB} className="qp-media" muted playsInline preload="auto" aria-hidden="true" style={{ visibility: 'hidden' }} />
        <img ref={imgRef} className="qp-media" alt="" style={{ visibility: 'hidden' }} />
        <CaptionOverlay doc={doc} playheadUs={playheadUs} frameH={frameH} fonts={captionFonts} />
        {end === 0 && <span className="qp-empty small muted">The timeline is empty.</span>}
      </div>
      <div className="qp-bar">
        <Button size="sm" icon aria-label="Go to start" title={`Go to start (${hint('home')})`} onClick={() => onTime(0)}><SkipBack size={14} /></Button>
        <Button size="sm" variant="primary" icon aria-label={playing ? 'Pause' : 'Play'} title={`Play / pause (${hint('playPause')})`}
          disabled={end === 0} onClick={() => (playing ? onPlaying(false) : start())}>
          {playing ? <Pause size={15} /> : <Play size={15} />}
        </Button>
        <span className="tl-timecode">{timecode(playheadUs, fps)} / {timecode(end, fps)}</span>
        {playing && rate !== 1 && <span className="shuttle-badge">{rate}×</span>}
      </div>
      <p className="small muted qp-note">
        Quick preview plays the timeline from the preview copies: cuts, track order, speed, volume, mute/solo, fades and
        captions. Transitions, looks, scale and crop are not drawn here; they will appear in the rendered preview.
        {hasCaptions && <> <span data-testid="caption-preview-label">Caption preview: final rendering (M7) uses the same font files.</span></>}
      </p>
    </div>
  )
}
