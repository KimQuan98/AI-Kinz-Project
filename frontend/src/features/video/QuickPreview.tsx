import { Pause, Play, SkipBack } from 'lucide-react'
import { useEffect, useRef } from 'react'
import { Button } from '../../components/ui'
import type { PrepareStatus, Timeline } from '../../types/video'
import { type MediaInfo, sequenceEnd } from './commands'
import { audioGraph, level, newMeter, setAudioProbe, unlockAudio } from './audioEngine'
import { audioAt, gainAt, pictureAt, sourceTime } from './playback'
import { timecode } from './time'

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
 * are re-seeked when they drift. Transitions, looks, transforms and captions
 * are not drawn here — the rendered preview (M7) shows the exact result.
 *
 * Audio goes through one Web Audio graph (audioEngine). The Play button
 * resumes it and starts the clips under the playhead inside the click itself,
 * so browser autoplay rules never leave the preview silent.
 */
export function QuickPreview({ doc, media, prep, playheadUs, playing, onTime, onPlaying }: {
  doc: Timeline
  media: Map<string, MediaInfo & { url?: string }>
  prep: Record<string, PrepareStatus>
  playheadUs: number
  playing: boolean
  onTime: (us: number) => void
  onPlaying: (p: boolean) => void
}) {
  const videoRef = useRef<HTMLVideoElement>(null)
  const imgRef = useRef<HTMLImageElement>(null)
  const pool = useRef(new Map<string, { el: HTMLAudioElement; nodes: AudioNode[]; gain: GainNode | null; meter: AnalyserNode | null }>())
  const clock = useRef({ t0: playheadUs, n0: 0 })
  const latest = useRef({ doc, playheadUs, playing })
  useEffect(() => { latest.current = { doc, playheadUs, playing } })

  const url: Url = (mid) => prep[mid]?.derivatives.proxy?.url ?? media.get(mid)?.url ?? `/api/v2/media/${mid}/file`
  const audioUrl: Url = (mid) => (media.get(mid)?.media_type === 'video' ? url(mid) : (media.get(mid)?.url ?? `/api/v2/media/${mid}/file`))
  const urlRef = useRef({ url, audioUrl })
  useEffect(() => { urlRef.current = { url, audioUrl } })
  const end = sequenceEnd(doc)

  // Draw one moment: picture + audio, seeking when needed.
  const sync = (t: number, isPlaying: boolean) => {
    const d = latest.current.doc
    const v = videoRef.current, img = imgRef.current
    const pic = pictureAt(d, t)
    const m = pic ? media.get(pic.item.media_id) : null
    if (v && img) {
      if (pic && m?.media_type !== 'image') {
        const src = urlRef.current.url(pic.item.media_id)
        if (v.dataset.src !== src) { v.dataset.src = src; v.src = src }
        const want = sourceTime(pic.item, t)
        if (!isPlaying || Math.abs(v.currentTime - want) > PICTURE_TOLERANCE_S) {
          if (v.readyState >= 1) v.currentTime = want
          else v.onloadedmetadata = () => { v.currentTime = sourceTime(pic.item, latest.current.playheadUs) }
        }
        v.playbackRate = pic.item.speed
        v.style.objectFit = pic.item.fit === 'stretch' ? 'fill' : pic.item.fit
        v.style.opacity = String(pic.item.opacity)
        v.style.visibility = 'visible'
        img.style.visibility = 'hidden'
        if (isPlaying && v.paused) void v.play().catch(() => { /* not ready yet */ })
        if (!isPlaying && !v.paused) v.pause()
      } else {
        if (!v.paused) v.pause()
        v.style.visibility = 'hidden'
        if (pic && m?.media_type === 'image') {
          const src = urlRef.current.url(pic.item.media_id)
          if (img.dataset.src !== src) { img.dataset.src = src; img.src = src }
          img.style.objectFit = pic.item.fit === 'stretch' ? 'fill' : pic.item.fit
          img.style.opacity = String(pic.item.opacity)
          img.style.visibility = 'visible'
        } else img.style.visibility = 'hidden'
      }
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
      a.el.playbackRate = item.speed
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
      const t = clock.current.t0 + (now - clock.current.n0) * 1000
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
    const v = videoRef.current, p = pool.current
    return () => {
      cancelAnimationFrame(raf)
      v?.pause()
      for (const a of p.values()) a.el.pause()
    }
  }, [playing, end, onTime, onPlaying])

  // A seek while playing restarts the clock from the new position.
  useEffect(() => {
    if (!latest.current.playing) return
    const tNow = clock.current.t0 + (performance.now() - clock.current.n0) * 1000
    if (Math.abs(tNow - playheadUs) > 250_000) clock.current = { t0: playheadUs, n0: performance.now() }
  }, [playheadUs])

  // Forget audio elements of clips that no longer exist.
  useEffect(() => {
    const ids = new Set(doc.tracks.flatMap((t) => (t.kind === 'audio' ? t.items.map((i) => i.id) : [])))
    for (const [id, a] of pool.current) if (!ids.has(id)) { release(a); pool.current.delete(id) }
  }, [doc])
  useEffect(() => {
    const p = pool.current, v = videoRef.current
    setAudioProbe(() => ({
      picture: v ? { src: v.dataset.src ?? null, time: v.currentTime, paused: v.paused, visible: v.style.visibility !== 'hidden' } : null,
      clips: Object.fromEntries([...p].map(([id, a]) => [id, {
        src: a.el.dataset.src ?? null, time: a.el.currentTime, paused: a.el.paused,
        gain: a.gain ? a.gain.gain.value : a.el.volume, level: level(a.meter),
      }])),
    }))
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
      <div className="qp-frame" style={{ aspectRatio: `${doc.settings.width} / ${doc.settings.height}`, background: doc.settings.background }}>
        <video ref={videoRef} className="qp-media" muted playsInline preload="auto" aria-label="Quick preview of the timeline" />
        <img ref={imgRef} className="qp-media" alt="" style={{ visibility: 'hidden' }} />
        {end === 0 && <span className="qp-empty small muted">The timeline is empty.</span>}
      </div>
      <div className="qp-bar">
        <Button size="sm" icon aria-label="Go to start" title="Go to start (Home)" onClick={() => onTime(0)}><SkipBack size={14} /></Button>
        <Button size="sm" variant="primary" icon aria-label={playing ? 'Pause' : 'Play'} title="Play / pause (Space)"
          disabled={end === 0} onClick={() => (playing ? onPlaying(false) : start())}>
          {playing ? <Pause size={15} /> : <Play size={15} />}
        </Button>
        <span className="tl-timecode">{timecode(playheadUs, fps)} / {timecode(end, fps)}</span>
      </div>
      <p className="small muted qp-note">
        Quick preview plays the timeline from the preview copies: cuts, track order, speed, volume, mute/solo and fades.
        Transitions, looks, position/crop and captions are not drawn here; they will appear in the rendered preview.
      </p>
    </div>
  )
}
