import { Pause, Play, SkipBack } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { Button } from '../../components/ui'
import type { CuePos, PrepareStatus, Timeline } from '../../types/video'
import { type MediaInfo, itemEnd as itemEndUs, sequenceEnd } from './commands'
import { audioGraph, level, newMeter, pruneBuses, setAudioProbe, setMasterGain, setStep, trackBus, unlockAudio } from './audioEngine'
import { type DuckResult, stepAt } from './duck'
import * as loops from './loops'
import { audioAt, gainAt, pictureAt, sourceTime } from './playback'
import { LOOKAHEAD_US, type Slot, decide, nextCut, objectPositionX, pictureNeedsSeek } from './twoPlayer'
import { timecode } from './time'
import { shortcutHint as hint } from './keymap'
import { CaptionOverlay } from './CaptionOverlay'
import { captionTracks } from './captionCommands'
import { useCaptionFonts } from './captionFonts'

const AUDIO_TOLERANCE_S = 0.15
const REPORT_MS = 40                    // how often the playhead is reported while playing

// One sound clip in the preview. A looped clip has TWO elements (M6 S3): one
// plays the current pass while the other waits, seeked to the body start, and
// is started at the wrap by a timer (not the next animation frame).
interface Voice {
  els: HTMLAudioElement[]
  cur: number
  pass: number
  nodes: AudioNode[]
  gain: GainNode | null
  meter: AnalyserNode | null
  trackId: string | null
  timer: number | null
  timerPass: number
  pendingSeam: number | null       // performance.now() of a swap whose offset is measured on the next frame
  pendingLog: SeamLog | null       // that swap's entry in the seam log (diagnostics)
}

function release(a: Voice) {
  if (a.timer != null) window.clearTimeout(a.timer)
  for (const el of a.els) { el.pause(); el.removeAttribute('src') }
  for (const n of a.nodes) n.disconnect()
}

const SWAP_LEAD_US = 400_000            // schedule the swap this long before a wrap
type Seams = { count: number; lateMsMax: number; lateMsSum: number; offsetMsMax: number; offsetMsSum: number; measured: number; frameSwaps: number; log: SeamLog[] }
// One loop swap, for the browser tests: the pass it started, the timeline time
// of the wrap, how late the swap was, and the new element's offset from the clock.
type SeamLog = { clip: string; pass: number; wrap_us: number; by: 'timer' | 'frame'; late_ms: number; offset_ms: number | null; source_s: number | null }
const SEAM_LOG_MAX = 64
function logSeam(sm: Seams, e: SeamLog): SeamLog {
  sm.log.push(e)
  if (sm.log.length > SEAM_LOG_MAX) sm.log.shift()
  return e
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
export function QuickPreview({ doc, media, prep, playheadUs, playing, rate = 1, onTime, onPlaying, envelope = null, selection, onMoveCue }: {
  doc: Timeline
  /** Analysis-based ducking (duckEnvelope of this document); applied only when ready — never a partial envelope. */
  envelope?: DuckResult | null
  media: Map<string, MediaInfo & { url?: string }>
  prep: Record<string, PrepareStatus>
  playheadUs: number
  playing: boolean
  /** Forward playback speed (L pressed again: 2×, 4×). Backward play is stepped by the page, not played here. */
  rate?: number
  onTime: (us: number) => void
  onPlaying: (p: boolean) => void
  /** Selected ids: a selected caption can be dragged to another place in the frame. */
  selection?: string[]
  /** Commit a caption's new place in the frame; absent in read-only views. */
  onMoveCue?: (cueId: string, pos: CuePos) => void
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
  const slots = useRef<[Slot, Slot]>([{ itemId: null, mediaId: null, ready: false, src: null }, { itemId: null, mediaId: null, ready: false, src: null }])
  const activeSlot = useRef<0 | 1>(0)
  const late = useRef({ swaps: 0, lateSwaps: 0, since: 0, totalMs: 0, maxMs: 0 })
  const pool = useRef(new Map<string, Voice>())
  const seams = useRef<Seams>({ count: 0, lateMsMax: 0, lateMsSum: 0, offsetMsMax: 0, offsetMsSum: 0, measured: 0, frameSwaps: 0, log: [] })
  const clock = useRef({ t0: playheadUs, n0: 0 })
  const latest = useRef({ doc, playheadUs, playing, rate, envelope })
  useEffect(() => { latest.current = { doc, playheadUs, playing, rate, envelope } })

  const url: Url = (mid) => prep[mid]?.derivatives.proxy?.url ?? media.get(mid)?.url ?? `/api/v2/media/${mid}/file`
  const audioUrl: Url = (mid) => (media.get(mid)?.media_type === 'video' ? url(mid) : (media.get(mid)?.url ?? `/api/v2/media/${mid}/file`))
  const urlRef = useRef({ url, audioUrl })
  useEffect(() => { urlRef.current = { url, audioUrl } })
  // The picture sources in use: when one changes (the preview copy became available), a paused preview
  // draws again, so the clip under the playhead is loaded from the new URL (decide() compares each slot's src).
  const pictureSrcs = [...new Set(doc.tracks.flatMap((t) => (t.kind === 'video' ? t.items.map((i) => i.media_id) : [])))]
    .map(url).join('|')
  const end = sequenceEnd(doc)

  // Load a clip into one picture element, paused at a source time; it is
  // "ready" once that seek has completed.
  const load = (slot: 0 | 1, item: { id: string; media_id: string }, sourceS: number) => {
    const el = (slot === 0 ? videoA : videoB).current
    if (!el) return
    const src = urlRef.current.url(item.media_id)
    slots.current[slot] = { itemId: item.id, mediaId: item.media_id, ready: false, src }
    if (!el.paused) el.pause()
    el.onseeked = () => {
      if (slots.current[slot].itemId !== item.id || slots.current[slot].src !== src) return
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
    const r = decide(slots.current, activeSlot.current, cur, isPlaying ? nextCut(d, t) : null, t, LOOKAHEAD_US,
      (mid) => urlRef.current.url(mid))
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
      // paused: only when it is not already there (its seeked event calls this again)
      if (pictureNeedsSeek(v.currentTime, want, isPlaying) && v.readyState >= 1) v.currentTime = want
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
    // Audio: master gain, then one bus per track carrying the ducking steps.
    setMasterGain(d.master.gain_db)
    const env = latest.current.envelope
    for (const tr of d.tracks) {
      if (tr.kind !== 'audio') continue
      const bus = trackBus(tr.id)
      const steps = env?.status === 'ready' && tr.duck ? env.tracks[tr.id]?.steps : undefined
      if (bus) setStep(bus.duck, steps ? stepAt(steps, t) : 0)
    }
    const R = d.settings.sample_rate
    const heard = audioAt(d, t)
    const active = new Set(heard.map((h) => h.item.id))
    for (const [id, a] of pool.current) {
      if (active.has(id)) continue
      for (const el of a.els) if (!el.paused) el.pause()
      if (a.timer != null) { window.clearTimeout(a.timer); a.timer = null; a.timerPass = -1 }
    }
    for (const { item, track } of heard) {
      let a = pool.current.get(item.id)
      const src = urlRef.current.audioUrl(item.media_id)
      const looped = !!item.loop
      if (a && a.els.length !== (looped ? 2 : 1)) { release(a); pool.current.delete(item.id); a = undefined }
      if (!a) {
        const g = audioGraph()
        const els = Array.from({ length: looped ? 2 : 1 }, () => { const el = new Audio(); el.preload = 'auto'; return el })
        // Web Audio carries the gain (clip + track dB can exceed 100 %).
        let gain: GainNode | null = null, meter: AnalyserNode | null = null
        const nodes: AudioNode[] = []
        if (g) {
          gain = g.ctx.createGain()
          meter = newMeter(g.ctx)
          for (const el of els) { const sn = g.ctx.createMediaElementSource(el); sn.connect(gain); nodes.push(sn) }
          gain.connect(meter)
          nodes.push(gain, meter)
        }
        a = { els, cur: 0, pass: -1, nodes, gain, meter, trackId: null, timer: null, timerPass: -1, pendingSeam: null, pendingLog: null }
        pool.current.set(item.id, a)
      }
      if (a.meter && a.trackId !== track.id) {                     // (re)route to the clip's track bus
        const bus = trackBus(track.id)
        if (bus) { a.meter.disconnect(); a.meter.connect(bus.duck); a.trackId = track.id }
      }
      for (const el of a.els) if (el.dataset.src !== src) { el.dataset.src = src; el.src = src }
      let want = sourceTime(item, t)
      if (looped) {
        const pos = loops.loopPosition(item, t, R)
        want = pos.sourceS
        if (a.pass !== pos.pass) {
          const lp = loops.params(item, R)
          const wrapUs = loops.tOf(lp.S + pos.pass * lp.B - lp.phi, R)        // where this pass began
          // the swap timer is due within a frame: let it start the next pass (do not seek the old element)
          if (isPlaying && a.timer != null && a.timerPass === pos.pass && t - wrapUs < 50_000) continue
          if (a.timer != null) { window.clearTimeout(a.timer); a.timer = null; a.timerPass = -1 }
          if (isPlaying && a.pass === pos.pass - 1 && a.pass >= 0) {   // the timer missed it: swap on this frame
            const old = a.els[a.cur]!
            a.cur = 1 - a.cur
            old.pause()
            const lateMs = Math.max(0, (t - wrapUs) / 1000 / latest.current.rate)
            const sm = seams.current
            sm.count += 1; sm.lateMsMax = Math.max(sm.lateMsMax, lateMs); sm.lateMsSum += lateMs; sm.frameSwaps += 1
            a.pendingSeam = performance.now()
            a.pendingLog = logSeam(sm, { clip: item.id, pass: pos.pass, wrap_us: wrapUs, by: 'frame', late_ms: lateMs, offset_ms: null, source_s: null })
          }
          a.pass = pos.pass                                        // (or a seek: the drift check below places it)
        }
        // the idle element waits at the body start
        const idle = a.els[1 - a.cur]!
        const bodyS = item.in_us / 1e6
        if (idle.paused && idle.readyState >= 1 && Math.abs(idle.currentTime - bodyS) > 0.005) idle.currentTime = bodyS
        // schedule the swap at the next wrap (inside the item)
        const toWrap = pos.nextWrapUs - t
        if (isPlaying && pos.nextWrapUs < itemEndUs(item) && toWrap < SWAP_LEAD_US && a.timerPass !== pos.pass + 1) {
          const v = a, target = performance.now() + toWrap / 1000 / latest.current.rate, wrapAt = pos.nextWrapUs, clipId = item.id
          a.timerPass = pos.pass + 1
          a.timer = window.setTimeout(() => {
            v.timer = null
            const old = v.els[v.cur]!, next = v.els[1 - v.cur]!
            next.playbackRate = latest.current.rate
            void next.play().catch(() => { /* not ready */ })
            old.pause()
            v.cur = 1 - v.cur
            v.pass = v.timerPass
            const lateMs = Math.max(0, performance.now() - target)
            const sm = seams.current
            sm.count += 1; sm.lateMsMax = Math.max(sm.lateMsMax, lateMs); sm.lateMsSum += lateMs
            v.pendingSeam = performance.now()
            v.pendingLog = logSeam(sm, { clip: clipId, pass: v.pass, wrap_us: wrapAt, by: 'timer', late_ms: lateMs, offset_ms: null, source_s: null })
          }, Math.max(0, toWrap / 1000 / latest.current.rate))
        }
      }
      const el = a.els[a.cur]!
      if (a.pendingSeam != null && isPlaying && !el.paused && performance.now() - a.pendingSeam > 30) {
        const off = Math.abs(el.currentTime - want) * 1000                // how far the new pass is from the clock
        const sm = seams.current
        sm.measured += 1; sm.offsetMsMax = Math.max(sm.offsetMsMax, off); sm.offsetMsSum += off
        if (a.pendingLog) { a.pendingLog.offset_ms = off; a.pendingLog.source_s = el.currentTime; a.pendingLog = null }
        a.pendingSeam = null
      }
      if (!isPlaying || Math.abs(el.currentTime - want) > AUDIO_TOLERANCE_S) {
        if (el.readyState >= 1) el.currentTime = want
      }
      el.playbackRate = item.speed * latest.current.rate
      const g = gainAt(item, track, t)
      if (a.gain) a.gain.gain.value = g
      else for (const x of a.els) x.volume = Math.min(1, g)
      if (isPlaying && el.paused) void el.play().catch(() => { /* not ready yet */ })
      if (!isPlaying) for (const x of a.els) if (!x.paused) x.pause()
    }
  }
  const syncRef = useRef(sync)
  useEffect(() => { syncRef.current = sync })

  // Paused: show the frame at the playhead whenever it, the edit or a picture source changes.
  useEffect(() => {
    if (!playing) syncRef.current(playheadUs, false)
  }, [playheadUs, playing, doc, pictureSrcs])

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
      for (const a of p.values()) {
        for (const el of a.els) el.pause()
        if (a.timer != null) { window.clearTimeout(a.timer); a.timer = null; a.timerPass = -1 }
      }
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
    pruneBuses(new Set(doc.tracks.filter((t) => t.kind === 'audio').map((t) => t.id)))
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
      clips: Object.fromEntries([...p].map(([id, a]) => {
        const el = a.els[a.cur]!
        return [id, { src: el.dataset.src ?? null, time: el.currentTime, paused: el.paused,
          gain: a.gain ? a.gain.gain.value : el.volume, level: level(a.meter),
          ...(a.els.length > 1 ? { loop: { pass: a.pass, element: a.cur, playing: a.els.filter((x) => !x.paused).length } } : {}) }]
      })),
      seams: (() => {
        const sm = seams.current
        return { count: sm.count, late_ms_max: Math.round(sm.lateMsMax * 10) / 10,
          late_ms_avg: sm.count ? Math.round((sm.lateMsSum / sm.count) * 10) / 10 : null,
          offset_ms_max: Math.round(sm.offsetMsMax * 10) / 10,
          offset_ms_avg: sm.measured ? Math.round((sm.offsetMsSum / sm.measured) * 10) / 10 : null, measured: sm.measured,
          by_timer: sm.count - sm.frameSwaps, by_frame: sm.frameSwaps, log: sm.log.map((e) => ({ ...e })) }
      })(),
      envelope: latest.current.envelope,
      // the playback clock (timeline µs) the media follow; the playhead when paused
      clock_us: latest.current.playing
        ? clock.current.t0 + (performance.now() - clock.current.n0) * 1000 * latest.current.rate
        : latest.current.playheadUs,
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
        <CaptionOverlay doc={doc} playheadUs={playheadUs} frameH={frameH} fonts={captionFonts} selection={selection} onMoveCue={onMoveCue} />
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
        Quick preview plays the timeline from the preview copies: cuts, track order, speed, volume, mute/solo, fades,
        master volume, looped music, ducking under dialogue and captions. Transitions, looks, scale and crop are not drawn
        here; noise reduction, the loudness target and the limiter are heard from the rendered preview (M7).
        {hasCaptions && <> <span data-testid="caption-preview-label">Caption preview: final rendering (M7) uses the same font files.</span></>}
      </p>
    </div>
  )
}
