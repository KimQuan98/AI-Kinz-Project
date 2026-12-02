import { AlertTriangle, Film, Loader2, RefreshCw } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { Button } from '../../components/ui'
import { formatBytes, formatDuration } from '../../lib/format'
import { api } from '../../services/api'
import type { Media } from '../../types/api'
import type { FilmstripInfo, MediaMetadata, PrepareStatus } from '../../types/video'

function errText(e: unknown) { return e instanceof Error ? e.message : String(e) }

/** One frame of the filmstrip sprite, kept at its own aspect ratio. */
export function FilmstripFrame({ info, index }: { info: FilmstripInfo; index?: number }) {
  const i = Math.min(info.count - 1, Math.max(0, index ?? Math.floor(info.count / 3)))
  const rows = Math.ceil(info.count / info.cols)
  const col = i % info.cols, row = Math.floor(i / info.cols)
  return (
    <span className="filmstrip-frame-box" aria-hidden="true">
      <span className="filmstrip-frame" style={{
        aspectRatio: `${info.tile_w} / ${info.tile_h}`,
        backgroundImage: `url(${info.url})`,
        backgroundSize: `${info.cols * 100}% ${rows * 100}%`,
        backgroundPosition: `${info.cols > 1 ? (col / (info.cols - 1)) * 100 : 0}% ${rows > 1 ? (row / (rows - 1)) * 100 : 0}%`,
      }} />
    </span>
  )
}

/** Small status badge on a media-bin thumbnail. Nothing when ready. */
export function PrepareBadge({ status }: { status: PrepareStatus | undefined }) {
  if (!status || status.state === 'ready') return null
  if (status.state === 'preparing') {
    const pct = Math.round(status.job?.progress ?? 0)
    return <span className="prep-badge" title="Making a preview copy for smooth editing"><Loader2 size={11} className="spin" /> {pct > 0 ? `${pct}%` : 'Queued'}</span>
  }
  if (status.state === 'none') return null
  return <span className="prep-badge err" title={status.job?.error ?? 'Preparing failed'}><AlertTriangle size={11} /> Not prepared</span>
}

/**
 * Plays the preview copy (540p, keyframe every 0.5 s) when it is ready, so a
 * large original is never scrubbed directly. The original stays one click
 * away; renders always use the original.
 */
export function SourcePlayer({ media, status, onPrepare, seek }: {
  media: Media; status: PrepareStatus | undefined; onPrepare: (id: string) => Promise<void>
  /** Jump to `t` seconds (a new `n` each time), e.g. from an analysis finding. */
  seek?: { t: number; n: number } | null
}) {
  const el = useRef<HTMLVideoElement & HTMLAudioElement>(null)
  useEffect(() => {
    const m = el.current
    if (!m || !seek) return
    const go = () => { m.currentTime = seek.t }
    if (m.readyState >= 1) go()
    else m.addEventListener('loadedmetadata', go, { once: true })
  }, [seek])
  const proxy = status?.derivatives.proxy
  // The parent keys this component by media id, so state resets per file.
  const [useOriginal, setUseOriginal] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const playingProxy = media.media_type === 'video' && !!proxy && !useOriginal
  const src = playingProxy ? proxy.url : media.url

  return (
    <div className="viewer-col">
      <span className="viewer-label">
        <Film size={13} /> {media.filename}
        {media.media_type === 'video' && (playingProxy
          ? <> · preview copy {proxy.width}×{proxy.height}</>
          : <> · original{media.width ? ` ${media.width}×${media.height}` : ''}</>)}
      </span>
      {media.media_type === 'video'
        ? <video ref={el} key={`${media.id}:${src}`} src={src} controls preload="metadata" aria-label={media.filename ?? 'Video'} />
        : <audio ref={el} key={media.id} src={media.url} controls aria-label={media.filename ?? 'Audio'} />}
      <div className="viewer-foot small muted">
        {media.media_type === 'video' && proxy && (
          <button type="button" className="link-btn" onClick={() => setUseOriginal((o) => !o)}>
            {useOriginal ? 'Play the preview copy' : 'Play the original instead'}
          </button>
        )}
        {status?.state === 'preparing' && (
          <span className="prep-inline">
            <Loader2 size={12} className="spin" /> {status.job?.step ?? 'Preparing'} · {Math.round(status.job?.progress ?? 0)}%
            {!proxy && media.media_type === 'video' && ' · playing the original until the preview copy is ready'}
          </span>
        )}
        {status && ['failed', 'interrupted', 'cancelled'].includes(status.state) && (
          <span className="prep-inline err">
            <AlertTriangle size={12} /> Preview copy not made{status.job?.error ? `: ${status.job.error}` : ''}.
            <Button size="sm" onClick={async () => { setError(null); try { await onPrepare(media.id) } catch (e) { setError(errText(e)) } }}>
              <RefreshCw size={13} /> Try again
            </Button>
          </span>
        )}
        {error && <span className="form-error">{error}</span>}
      </div>
    </div>
  )
}

function fpsText(m: MediaMetadata): string {
  const v = m.video
  if (!v?.fps) return '—'
  const rate = Number.isInteger(v.fps) ? `${v.fps}` : v.fps.toFixed(3).replace(/0+$/, '')
  if (m.vfr === true) return `${rate} fps average · variable`
  if (m.vfr === false) return `${rate} fps · constant`
  return `${rate} fps${v.vfr_hint ? ' · may be variable' : ''}`
}

/** Facts that matter for editing, read from the original file. */
export function MetadataPanel({ media, status, onPrepare }: {
  media: Media; status: PrepareStatus | undefined; onPrepare: (id: string) => Promise<void>
}) {
  const av = media.media_type === 'video' || media.media_type === 'audio'
  const measured = status?.derivatives.proxy?.vfr
  const key = `${media.id}:${String(measured)}`
  // Results are stored with the request they answer, so a newer selection
  // never shows the previous file's facts.
  const [loaded, setLoaded] = useState<{ key: string; meta: MediaMetadata | null; error: string | null } | null>(null)
  const [busy, setBusy] = useState(false)
  const [actionError, setActionError] = useState<string | null>(null)
  useEffect(() => {
    if (!av) return
    let live = true
    api.mediaMetadata(media.id)
      .then((m) => { if (live) setLoaded({ key, meta: m, error: null }) })
      .catch((e) => { if (live) setLoaded({ key, meta: null, error: errText(e) }) })
    return () => { live = false }
  }, [media.id, av, key])
  const meta = loaded?.key === key ? loaded.meta : null
  const error = (loaded?.key === key ? loaded.error : null) ?? actionError

  if (!av) {
    return (
      <dl className="meta-list" aria-label="Selected file">
        <dt>File</dt><dd>{media.filename}</dd>
        {media.width && <><dt>Resolution</dt><dd>{media.width} × {media.height}</dd></>}
        <dt>File size</dt><dd>{formatBytes(media.size_bytes)}</dd>
      </dl>
    )
  }
  const v = meta?.video, a = meta?.audio
  const proxy = status?.derivatives.proxy
  return (
    <div className="meta-block">
      <h4 className="meta-title">Selected file</h4>
      {error && <p className="form-error">{error}</p>}
      <dl className="meta-list" aria-label="Selected file">
        <dt>File</dt><dd>{media.filename}</dd>
        <dt>Duration</dt><dd>{formatDuration(meta?.duration_s ?? media.duration_s)}{meta?.duration_s != null && ` (${meta.duration_s.toFixed(2)} s)`}</dd>
        <dt>File size</dt><dd>{formatBytes(media.size_bytes)}{meta?.bitrate_kbps ? ` · ${(meta.bitrate_kbps / 1000).toFixed(1)} Mb/s` : ''}</dd>
        {meta?.container && <><dt>Container</dt><dd>{meta.container}</dd></>}
        {v && <>
          <dt>Resolution</dt><dd>{v.width} × {v.height}{v.rotation ? ` (stored ${v.coded_width} × ${v.coded_height}, rotated ${v.rotation}°)` : ''}</dd>
          <dt>Frame rate</dt><dd>{fpsText(meta!)}</dd>
          <dt>Video</dt><dd>{v.codec}{v.bit_depth ? ` · ${v.bit_depth}-bit` : ''}{v.pix_fmt ? ` · ${v.pix_fmt}` : ''}</dd>
          <dt>HDR</dt><dd>{v.hdr ? <>{v.hdr} <span className="muted">(preview colours are approximate; renders use the original)</span></> : 'No (SDR)'}</dd>
        </>}
        <dt>Audio</dt><dd>{a ? `${a.codec ?? ''}${a.sample_rate ? ` · ${(a.sample_rate / 1000).toFixed(1)} kHz` : ''}${a.layout ? ` · ${a.layout}` : ''}${meta && meta.audio_streams > 1 ? ` · ${meta.audio_streams} tracks (first used)` : ''}` : meta ? 'None' : '…'}</dd>
        {media.media_type === 'video' && <>
          <dt>Preview copy</dt>
          <dd>{proxy ? `${proxy.width} × ${proxy.height} · ${formatBytes(proxy.size_bytes)}`
            : status?.state === 'preparing' ? `Making it… ${Math.round(status.job?.progress ?? 0)}%` : 'Not made'}</dd>
        </>}
      </dl>
      {meta?.vfr && (
        <div className="notice" role="note"><AlertTriangle size={14} /> This file has a variable frame rate (common for
          phone and screen recordings). It plays normally; edits are placed on the sequence's frame grid.</div>
      )}
      {status && status.state !== 'preparing' && (
        <Button size="sm" variant="ghost" disabled={busy} onClick={async () => {
          setBusy(true); setActionError(null)
          try { await onPrepare(media.id) } catch (e) { setActionError(errText(e)) } finally { setBusy(false) }
        }}><RefreshCw size={13} /> {status.state === 'ready' ? 'Rebuild preview files' : 'Prepare for editing'}</Button>
      )}
    </div>
  )
}
