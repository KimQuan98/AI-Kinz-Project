import { AlertTriangle, Clapperboard, Download, Film, ListPlus, Plus, Sparkles, Upload, X } from 'lucide-react'
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { EmptyState, ErrorState, LoadingRows } from '../../components/states'
import { StudioWorkspace, type WorkspaceRender } from '../../components/StudioWorkspace'
import { ModalDialog } from '../../components/Dialog'
import { Button, Tabs } from '../../components/ui'
import { ClipInspector } from '../../features/video/ClipInspector'
import { AnalysisPanel } from '../../features/video/AnalysisPanel'
import { AutoEditPanel } from '../../features/video/AutoEditPanel'
import { type PlanShading, planShading } from '../../features/video/planOverlay'
import { useAutoEdit } from '../../features/video/useAutoEdit'
import { type ClipMark, marksFromAnalysis } from '../../features/video/analysisMarks'
import { useAnalysis } from '../../features/video/useAnalysis'
import { unlockAudio } from '../../features/video/audioEngine'
import {
  type EditResult, type Item, type MediaInfo, type NudgeStep, addClip, allSelectable, findItem, addTrack, appendClip, liftDelete, linkClips,
  nudge, removeTrack, rippleDelete, sequenceEnd, setTrackProps, splitAt, toFrame, unlinkClips,
} from '../../features/video/commands'
import { moveFocus, selectionText } from '../../features/video/a11y'
import { REVERSE_STEP_MS, dialogOpen, matchKey, nextShuttle, ownsKeys, pressesOwnKeys } from '../../features/video/keymap'
import { KeyboardHelp } from '../../features/video/KeyboardHelp'
import { TrackInspector } from '../../features/video/TrackInspector'
import { CaptionEditor, type OpenCueRequest } from '../../features/video/CaptionEditor'
import { captionTracks, deleteCues, setCuePosition, splitCue } from '../../features/video/captionCommands'
import { useCaptionFonts } from '../../features/video/captionFonts'
import { FilmstripFrame, MetadataPanel, PrepareBadge, SourcePlayer } from '../../features/video/MediaPreview'
import { QuickPreview } from '../../features/video/QuickPreview'
import { RenderedPreview } from '../../features/video/RenderedPreview'
import { ExportManager } from '../../features/video/ExportManager'
import { AudioMixer, type ExtractState } from '../../features/video/AudioMixer'
import { type Analyses, duckEnvelope } from '../../features/video/duck'
import { onJobUpdate } from '../../services/socket'
import { RevisionHistory } from '../../features/video/RevisionHistory'
import { SequenceList } from '../../features/video/SequenceList'
import { fpsLabel, timecode } from '../../features/video/time'
import { MIN_TIMELINE_H, type TimelineHandle, TimelinePanel } from '../../features/video/TimelinePanel'
import { usePrepareStatuses } from '../../features/video/usePrepare'
import { TAB_ID, useSequence } from '../../features/video/useSequence'
import { api } from '../../services/api'
import type { Media } from '../../types/api'
import type { Timeline } from '../../types/video'
import '../../styles/video-studio.css'

type Tab = 'inspector' | 'analyze' | 'auto' | 'captions' | 'audio'
const CAPTION_TRACK_KEY = 'aikinz.captionTrack.'
function loadCaptionTrack(seqId: string | null): string | null {
  try { return seqId ? window.localStorage.getItem(CAPTION_TRACK_KEY + seqId) : null } catch { return null }
}
type View = 'source' | 'quick' | 'rendered'

function infoOf(m: Media): MediaInfo & { url: string } {
  return {
    id: m.id, media_type: m.media_type as MediaInfo['media_type'], filename: m.filename, url: m.url,
    duration_us: m.media_type === 'image' ? null : Math.round((m.duration_s ?? 0) * 1e6),
    has_video: m.media_type === 'image' ? true : m.has_video, has_audio: m.has_audio, audio_channels: m.audio_channels ?? null,
  }
}

/** Polite and assertive live regions (M6): the save state, nudges, the selection,
 *  the playhead after keyboard steps and job progress are announced politely;
 *  refusals and errors assertively. */
function useAnnouncer() {
  const [msg, setMsg] = useState({ polite: '', assertive: '' })
  const flip = useRef(false)
  const announce = useCallback((text: string, assertive = false) => {
    // The same text twice in a row is still read: alternate an invisible suffix.
    flip.current = !flip.current
    const t = flip.current ? text : `${text}\u00a0`
    setMsg((m) => (assertive ? { ...m, assertive: t } : { ...m, polite: t }))
  }, [])
  const regions = (
    <>
      <div className="sr-only" role="status" aria-live="polite" aria-atomic="true" data-testid="announce-polite">{msg.polite}</div>
      <div className="sr-only" role="alert" aria-live="assertive" aria-atomic="true" data-testid="announce-assertive">{msg.assertive}</div>
    </>
  )
  return { announce, regions }
}

export default function VideoStudioPage() {
  const [params, setParams] = useSearchParams()
  const seqId = params.get('seq')
  const seq = useSequence(seqId)
  const [tab, setTab] = useState<Tab>('inspector')
  // The Export manager (stage bar's Export button), open for this sequence id.
  const [exportFor, setExportFor] = useState<string | null>(null)
  const [viewChoice, setView] = useState<View>('quick')
  const [listKey, setListKey] = useState(0)
  const [copyError, setCopyError] = useState<string | null>(null)
  const [ws, setWs] = useState<WorkspaceRender | null>(null)
  const prep = usePrepareStatuses(ws?.project?.id ?? null, ws?.projectMedia ?? [])
  const [playheadUs, setPlayheadUs] = useState(0)
  const [playing, setPlaying] = useState(false)
  const [selection, setSelection] = useState<string[]>([])
  // Quick preview plays a sequence; with none open, the viewer shows the source file.
  const view: View = viewChoice === 'quick' && !seqId ? 'source' : viewChoice
  const analysis = useAnalysis()
  const [sourceSeek, setSourceSeek] = useState<{ t: number; n: number } | null>(null)
  const [notice, setNotice] = useState<{ text: string; err: boolean; action?: { label: string; run: () => void } } | null>(null)
  // M6 S1: keyboard shuttle (J/K/L), the Track inspector, the ? dialog, announcements, the timeline handle.
  const [rate, setRate] = useState(1)                // forward speed while playing (1, 2, 4)
  const [reverse, setReverse] = useState(0)          // backward stepped speed (0 = off, else 1, 2, 4)
  // Stable, so the preview's playback effect does not restart (and pause every clip) on each render.
  const onPreviewPlaying = useCallback((p: boolean) => { setPlaying(p); if (p) setReverse(0); else setRate(1) }, [])
  const kHeld = useRef(false)
  const [selectedTrack, setSelectedTrack] = useState<string | null>(null)
  // The Captions tab's caption track (where generated captions go), kept here so it survives switching tabs,
  // and the last request to open one caption there (double-click on the timeline, or E).
  // (remembered per sequence in this browser, so a reload keeps it)
  const [captionTrack, setCaptionTrackState] = useState<string | null>(() => loadCaptionTrack(seqId))
  const setCaptionTrack = useCallback((id: string | null) => {
    setCaptionTrackState(id)
    try { if (seqId && id) window.localStorage.setItem(CAPTION_TRACK_KEY + seqId, id) } catch { /* private mode: not remembered */ }
  }, [seqId])
  const [openCue, setOpenCue] = useState<OpenCueRequest | null>(null)
  const [helpOpen, setHelpOpen] = useState(false)
  const tlHandle = useRef<TimelineHandle | null>(null)
  const { announce, regions } = useAnnouncer()
  const captionFonts = useCaptionFonts()

  // Switching sequences starts at 0 with nothing selected.
  const [lastSeq, setLastSeq] = useState(seqId)
  if (lastSeq !== seqId) {
    setLastSeq(seqId); setPlayheadUs(0); setPlaying(false); setSelection([]); setNotice(null)
    setSelectedTrack(null); setRate(1); setReverse(0); setCaptionTrackState(loadCaptionTrack(seqId)); setOpenCue(null)
  }

  const select = (id: string | null) => setParams((p) => {
    const n = new URLSearchParams(p)
    if (id) n.set('seq', id)
    else n.delete('seq')
    return n
  }, { replace: true })

  // Facts for every file the editor may place or trim: the project's media
  // (live) plus the sequence's own (which may include removed items). A file removed
  // in this view since the sequence loaded counts as removed straight away (S8-F2).
  const media = useMemo(() => {
    const map = new Map<string, MediaInfo & { url?: string; removed?: boolean }>()
    for (const m of seq.data?.media ?? []) {
      map.set(m.id, { id: m.id, media_type: m.media_type, duration_us: m.duration_us, has_video: m.has_video || m.media_type === 'image',
        has_audio: m.has_audio, filename: m.filename, url: m.url, removed: m.removed || !!ws?.removedMedia?.has(m.id),
        audio_channels: m.audio_channels ?? null })
    }
    for (const m of ws?.projectMedia ?? []) if (m.media_type !== 'subtitle') map.set(m.id, infoOf(m))
    return map
  }, [seq.data, ws])

  const s = seq.data?.sequence ?? null

  // Auto Edit (M5): plans, the hovered operation, and "Show result" (read-only).
  const autoEdit = useAutoEdit(seqId, seq.revision, analysis, seq.reload, (mid) => media.get(mid)?.filename ?? 'a file')
  const [planHover, setPlanHover] = useState<[number, number] | null>(null)
  const previewing = tab === 'auto' && !!autoEdit.preview
  const savedDoc = seq.doc
  const doc = previewing ? autoEdit.preview!.timeline : savedDoc
  const speechInstalled = Object.values(analysis.byId).some((x) => x?.speech_detection?.installed)
  const aeCurrent = autoEdit.current, aeEnabled = autoEdit.enabled
  const planView = useMemo((): { shading: PlanShading; highlight: [number, number] | null } | null => {
    const p = aeCurrent
    if (tab !== 'auto' || !savedDoc || !p || previewing || p.status !== 'proposed' || p.base_revision !== seq.revision) return null
    if (p.goal === 'short_form') {
      return { shading: { ranges: [], tracks: new Set(savedDoc.tracks.map((t) => t.id)), unaffected: new Set(), ticks: [] },
        highlight: planHover }
    }
    return { shading: planShading(p.plan, aeEnabled, savedDoc), highlight: planHover }
  }, [tab, savedDoc, aeCurrent, aeEnabled, previewing, seq.revision, planHover])

  // Analysis findings drawn on the timeline: cached results of the files the
  // sequence uses (fetched once each; nothing is analysed automatically).
  const usedIds = useMemo(() => [...new Set((doc?.tracks ?? []).flatMap((t) => t.kind === 'caption' ? [] : t.items.map((i) => i.media_id)))], [doc])
  const { ensure: ensureAnalysis } = analysis
  useEffect(() => { usedIds.forEach((id) => ensureAnalysis(id)) }, [usedIds, ensureAnalysis])
  // The file the Analyze tab shows: the selected clip's file, else the file selected in the bin.
  const analysisClip = doc && selection.length === 1 ? findItem(doc, selection[0]!) : null
  const analysisMid = analysisClip?.item.media_id ?? ws?.selected?.id ?? null
  useEffect(() => { if (tab === 'analyze') ensureAnalysis(analysisMid) }, [tab, analysisMid, ensureAnalysis])
  const marks = useMemo(() => {
    const out: Record<string, ClipMark[]> = {}
    for (const id of usedIds) out[id] = marksFromAnalysis(analysis.byId[id]?.analysis)
    return out
  }, [usedIds, analysis.byId])
  // M6 S3: analysis-based ducking, computed from the document and the stored
  // analyses exactly as the server (GET …/duck-envelope) and the render do.
  const duckAnalyses = useMemo((): Analyses => Object.fromEntries(usedIds.map((id) => [id, analysis.byId[id]?.analysis?.planning ?? null])), [usedIds, analysis.byId])
  const envelope = useMemo(() => (doc && doc.tracks.some((t) => t.kind === 'audio' && t.duck) ? duckEnvelope(doc, duckAnalyses) : null), [doc, duckAnalyses])
  // Extract audio (one job at a time from this page; progress from the job socket).
  const [extract, setExtract] = useState<(ExtractState & { jobId: string }) | null>(null)
  const reloadMedia = ws?.reloadMedia
  useEffect(() => onJobUpdate((job) => {
    setExtract((x) => {
      if (!x || x.jobId !== job.id) return x
      const done = job.status === 'completed'
      if (done) reloadMedia?.()
      return { ...x, status: job.status, progress: job.progress ?? x.progress,
        error: job.status === 'failed' || job.status === 'cancelled' || job.status === 'interrupted' ? (job.error_summary ?? job.status) : null,
        name: done ? `${(media.get(x.mediaId)?.filename ?? 'audio').replace(/\.[^.]+$/, '')} (audio)` : x.name }
    })
  }), [reloadMedia, media])
  const startExtract = useCallback(async (mid: string) => {
    try {
      const r = await api.extractAudio(mid)
      setExtract({ mediaId: mid, jobId: r.job_id, status: r.job.status, progress: r.job.progress ?? 0, error: null })
    } catch (e) {
      setExtract({ mediaId: mid, jobId: '', status: 'failed', progress: 0, error: e instanceof Error ? e.message : String(e) })
    }
  }, [])
  const edit = seq.edit
  const commit = useCallback((r: EditResult, opts?: { group?: string; say?: string }) => {
    if (!r.ok) { setNotice({ text: r.error, err: true }); return false }
    edit(() => r.doc, opts?.group ? { group: opts.group } : undefined)
    if (r.select) setSelection(r.select)
    setNotice(r.note ? { text: r.note, err: false } : null)
    if (opts?.say) announce(opts.say)
    return true
  }, [edit, announce])

  // Adding a video with sound when every audio track is locked is refused;
  // the picture alone is only added when the user explicitly chooses it.
  const addMedia = useCallback((d: Timeline, m: MediaInfo, at: number | 'end', opts: { videoTrack?: string; audioTrack?: string } = {}) => {
    const run = (videoOnly: boolean) => (at === 'end' ? appendClip(d, m, media, { videoOnly }) : addClip(d, m, at, media, { ...opts, videoOnly }))
    const r = run(false)
    if (!r.ok && r.code === 'no_audio_track') {
      setNotice({ text: r.error, err: true, action: { label: 'Add the picture only', run: () => commit(run(true)) } })
      return
    }
    commit(r)
  }, [media, commit])

  // Selected captions (M6 S2): S splits the one under the playhead; Delete removes them with the clips.
  const cueIdsOf = useCallback((d: Timeline, ids: string[]) => {
    const all = new Set(captionTracks(d).flatMap((t) => t.cues.map((c) => c.id)))
    return ids.filter((id) => all.has(id))
  }, [])
  const deleteWithCues = useCallback((d: Timeline, ids: string[], ripple: boolean) => {
    const cueIds = cueIdsOf(d, ids)
    const clipIds = ids.filter((id) => !cueIds.includes(id))
    if (!clipIds.length) return commit(deleteCues(d, cueIds))
    const r = ripple ? rippleDelete(d, clipIds, media) : liftDelete(d, clipIds, media)
    if (!r.ok || !cueIds.length) return commit(r)
    return commit(deleteCues(r.doc, cueIds))
  }, [cueIdsOf, commit, media])
  const actions = useMemo(() => ({
    split: () => {
      if (!doc) return
      const cue = captionTracks(doc).flatMap((t) => t.cues).find((c) => selection.includes(c.id) && c.start_us < playheadUs && playheadUs < c.end_us)
      if (cue && !selection.some((id) => findItem(doc, id))) return commit(splitCue(doc, cue.id, playheadUs))
      return commit(splitAt(doc, playheadUs, selection, media))
    },
    lift: () => doc && selection.length && deleteWithCues(doc, selection, false),
    ripple: () => doc && selection.length && deleteWithCues(doc, selection, true),
    link: () => doc && commit(linkClips(doc, selection, media)),
    unlink: () => doc && commit(unlinkClips(doc, selection, media)),
    addTrack: (kind: 'video' | 'audio') => doc && commit(addTrack(doc, kind)),
    removeTrack: (id: string) => doc && commit(removeTrack(doc, id)),
    setTrack: (id: string, patch: Partial<Record<'hidden' | 'locked' | 'muted' | 'solo', boolean>>) =>
      edit((d) => setTrackProps(d, id, patch)),
    dropMedia: (mediaId: string, trackId: string | null, timeUs: number) => {
      const m = media.get(mediaId)
      if (!doc || !m) return
      const t = doc.tracks.find((x) => x.id === trackId)
      addMedia(doc, m, timeUs, t?.kind === 'video' ? { videoTrack: t.id } : t?.kind === 'audio' ? { audioTrack: t.id } : {})
    },
  }), [doc, playheadUs, selection, media, commit, edit, addMedia, deleteWithCues])

  // Selection only keeps clips and captions that still exist (after undo, delete, reload).
  const liveSelection = useMemo(() => {
    if (!doc) return []
    const ids = new Set(allSelectable(doc))
    return selection.filter((id) => ids.has(id))
  }, [doc, selection])

  // ── Keyboard (PHASE3_M6_PLAN §8.1; the table is keymap.ts, also shown by ?) ──
  const { saveNow, undo, redo } = seq
  const fpsNow = doc?.settings.fps
  const frameUs = fpsNow ? (1e6 * fpsNow.den) / fpsNow.num : 33_333
  const stepPlayhead = useCallback((us: number) => {
    if (!doc) return
    setPlaying(false); setReverse(0); setRate(1)
    const t = Math.max(0, Math.min(sequenceEnd(doc), toFrame(us, doc.settings.fps)))
    setPlayheadUs(t); setView('quick')
  }, [doc])
  const doNudge = useCallback((step: NudgeStep) => {
    if (!doc || !liveSelection.length) { announce('Select clips or captions to nudge.', true); return }
    const ids = liveSelection
    const n = 'frames' in step ? step.frames : step.seconds
    const unit = 'frames' in step ? 'frame' : 'second'
    commit(nudge(doc, ids, step, media), { group: `nudge:${[...ids].sort().join(',')}`,
      say: `${selectionText(doc, ids).replace(' selected', '')} moved ${Math.abs(n)} ${unit}${Math.abs(n) === 1 ? '' : 's'} ${n < 0 ? 'earlier' : 'later'}` })
  }, [doc, media, commit, announce, liveSelection])
  // Edit one caption: show the Captions tab on the caption's own track, select the caption, and ask the editor to
  // scroll to it and focus its text. The track always comes from the caption, never from the track shown before.
  const openCaption = useCallback((id: string) => {
    const owner = doc ? captionTracks(doc).find((t) => t.cues.some((c) => c.id === id)) : null
    if (!owner) return
    setCaptionTrack(owner.id)
    setSelection([id])
    setTab('captions')
    setOpenCue((o) => ({ id, n: (o?.n ?? 0) + 1 }))
  }, [doc, setCaptionTrack])
  useEffect(() => {
    const onUp = (e: KeyboardEvent) => { if (e.key.toLowerCase() === 'k') kHeld.current = false }
    const onBlur = () => { kHeld.current = false }
    const onKey = (e: KeyboardEvent) => {
      const action = matchKey(e)
      if (!action) return
      const target = e.target as HTMLElement | null
      // No shortcut acts while a dialog is open or while typing in a text, number, time, select or slider field
      // (PHASE3_M6_PLAN §8.1). Ctrl+S there only stops the browser's own "Save page" box; it never saves.
      if (dialogOpen() || ownsKeys(target) || !doc) { if (action === 'save') e.preventDefault(); return }
      if (action === 'save') { e.preventDefault(); if (!previewing) void saveNow(); return }
      // A focused clip or caption is a role="button": Space activates it like Enter (select or deselect), never Play.
      const onItem = !!target?.closest('[data-clip], [data-cue]')
      // Every other control keeps Space and Enter (they press or tick it): native buttons, links and inputs, and
      // ARIA controls such as the upload area (role="button").
      const onButton = !onItem && pressesOwnKeys(target)
      const act = onItem && action === 'playPause' ? 'toggleSelect' : action
      if (onButton && (action === 'playPause' || action === 'toggleSelect')) return   // Space / Enter press the button
      if (previewing && !['playPause', 'shuttleForward', 'shuttleBack', 'shuttleStop', 'frameBack', 'frameForward', 'secondBack',
        'secondForward', 'home', 'end', 'zoomIn', 'zoomOut', 'help'].includes(act)) return   // the Auto Edit result is read-only
      const k = e.key.toLowerCase()
      switch (act) {
        case 'playPause':
          // Resume audio inside the keydown itself (browser autoplay rules).
          e.preventDefault(); unlockAudio(); setView('quick'); setReverse(0); setRate(1); setPlaying((p) => !p); return
        case 'shuttleForward':
        case 'shuttleBack':
        case 'shuttleStop': {
          e.preventDefault()
          if (k === 'k') { kHeld.current = true; setPlaying(false); setReverse(0); setRate(1); announce('Paused'); return }
          if (kHeld.current) { stepPlayhead(playheadUs + (k === 'l' ? frameUs : -frameUs)); return }   // K held: one frame
          const cur = playing ? rate : reverse ? -reverse : 0
          const next = nextShuttle(cur, k as 'j' | 'l')
          if (next > 0) {
            unlockAudio(); setView('quick'); setReverse(0); setRate(next); setPlaying(true)
            announce(next === 1 ? 'Playing' : `Playing at ${next}×`)
          } else {
            setPlaying(false); setRate(1); setReverse(-next); setView('quick')
            announce(`Stepping backward${-next > 1 ? ` at ${-next}×` : ''}, without sound`)
          }
          return
        }
        case 'frameBack': e.preventDefault(); stepPlayhead(playheadUs - frameUs); return
        case 'frameForward': e.preventDefault(); stepPlayhead(playheadUs + frameUs); return
        case 'secondBack': e.preventDefault(); stepPlayhead(playheadUs - 1e6); return
        case 'secondForward': e.preventDefault(); stepPlayhead(playheadUs + 1e6); return
        case 'home': e.preventDefault(); stepPlayhead(0); return
        case 'end': e.preventDefault(); stepPlayhead(sequenceEnd(doc)); return
        case 'nudgeFrameBack': e.preventDefault(); doNudge({ frames: -1 }); return
        case 'nudgeFrameForward': e.preventDefault(); doNudge({ frames: 1 }); return
        case 'nudgeSecondBack': e.preventDefault(); doNudge({ seconds: -1 }); return
        case 'nudgeSecondForward': e.preventDefault(); doNudge({ seconds: 1 }); return
        case 'zoomIn': e.preventDefault(); tlHandle.current?.zoom(1); return
        case 'zoomOut': e.preventDefault(); tlHandle.current?.zoom(-1); return
        case 'selectAll': {
          // Only from the timeline, the caption list or the page itself (Ctrl+A in other places stays the browser's).
          const inTimeline = !!target?.closest('.tl-panel, .cue-list') || target === document.body || !target
          if (!inTimeline) return
          e.preventDefault(); setSelection(allSelectable(doc)); return
        }
        case 'focusPrevClip': case 'focusNextClip': case 'focusPrevTrack': case 'focusNextTrack': {
          if (!target?.closest('.tl-panel') && target !== document.body) return
          e.preventDefault()
          const dir = action === 'focusPrevClip' ? 'prev' : action === 'focusNextClip' ? 'next' : action === 'focusPrevTrack' ? 'up' : 'down'
          const cur = target?.closest<HTMLElement>('[data-clip], [data-cue], [data-cue-cluster]')
          // From a caption group (low zoom), move on from its first caption (back, up, down) or its last one (next).
          const group = cur?.dataset.cueCluster?.split(' ')
          const from = group ? (dir === 'next' ? group.at(-1)! : group[0]!) : (cur?.dataset.clip ?? cur?.dataset.cue ?? null)
          const id = moveFocus(doc, from, dir)
          if (id) tlHandle.current?.focusItem(id)
          return
        }
        case 'toggleSelect': {
          if (!onItem) return
          e.preventDefault()
          const el = target!.closest<HTMLElement>('[data-clip], [data-cue]')!
          const id = el.dataset.clip ?? el.dataset.cue!
          setSelection((sel) => (sel.includes(id) ? sel.filter((x) => x !== id) : [...sel, id]))
          return
        }
        case 'help': e.preventDefault(); setHelpOpen(true); return
        case 'undo': e.preventDefault(); undo(); return
        case 'redo': e.preventDefault(); redo(); return
        case 'split': e.preventDefault(); actions.split(); return
        case 'lift': e.preventDefault(); actions.lift(); return
        case 'ripple': e.preventDefault(); actions.ripple(); return
        case 'deselect': setSelection([]); return
        case 'openCaption': {
          // The focused caption, else the one selected caption; nothing else (clips, several captions) opens.
          const focused = target?.closest<HTMLElement>('[data-cue]')?.dataset.cue
          const cueIds = new Set(captionTracks(doc).flatMap((t) => t.cues.map((c) => c.id)))
          const sel = liveSelection.filter((x) => cueIds.has(x))
          const id = focused ?? (sel.length === 1 && liveSelection.length === 1 ? sel[0] : undefined)
          if (!id) { announce(sel.length > 1 ? 'Select one caption to edit it.' : 'Select a caption to edit it.', true); return }
          e.preventDefault(); openCaption(id); return
        }
      }
    }
    window.addEventListener('keydown', onKey)
    window.addEventListener('keyup', onUp)
    window.addEventListener('blur', onBlur)
    return () => { window.removeEventListener('keydown', onKey); window.removeEventListener('keyup', onUp); window.removeEventListener('blur', onBlur) }
  }, [saveNow, undo, redo, doc, actions, previewing, playheadUs, playing, rate, reverse, frameUs, stepPlayhead, doNudge, announce,
    liveSelection, openCaption])

  // J: backward play is stepped and silent (browser media cannot play backwards with sound).
  useEffect(() => {
    if (!reverse || !doc) return
    const fps = doc.settings.fps
    const id = window.setInterval(() => {
      setPlayheadUs((p) => {
        const next = Math.max(0, toFrame(p - REVERSE_STEP_MS * 1000 * reverse, fps))
        if (next === 0) setReverse(0)
        return next
      })
    }, REVERSE_STEP_MS)
    return () => window.clearInterval(id)
  }, [reverse, doc])

  const liveClips = useMemo(() => (doc ? liveSelection.filter((id) => findItem(doc, id)) : []), [doc, liveSelection])

  // Announcements: the selection (debounced), the playhead after keyboard steps, job progress at 10 % steps.
  const selText = doc ? selectionText(doc, liveSelection) : ''
  const firstSel = useRef(true)
  useEffect(() => {
    if (firstSel.current) { firstSel.current = false; return }
    const t = window.setTimeout(() => announce(selText), 300)
    return () => window.clearTimeout(t)
  }, [selText, announce])
  useEffect(() => {
    if (playing || !doc) return
    const t = window.setTimeout(() => {
      if (document.activeElement?.closest('.tl-panel') || document.activeElement === document.body) announce(`Playhead ${timecode(playheadUs, doc.settings.fps)}`)
    }, 600)
    return () => window.clearTimeout(t)
  }, [playheadUs, playing, doc, announce])
  const jobBuckets = useRef(new Map<string, number>())
  useEffect(() => {
    const jobs: { id: string; label: string; status: string; progress: number }[] = []
    for (const [mid, st] of Object.entries(analysis.byId)) {
      const j = st?.job
      if (j) jobs.push({ id: j.id, label: `Analysing ${media.get(mid)?.filename ?? 'a file'}`, status: j.status, progress: j.progress })
    }
    if (autoEdit.job) jobs.push({ id: autoEdit.job.id, label: 'Auto Edit plan', status: autoEdit.job.status, progress: autoEdit.job.progress })
    for (const j of jobs) {
      const bucket = j.status === 'completed' ? 100 : Math.floor(j.progress / 10) * 10
      const last = jobBuckets.current.get(j.id)
      // Jobs report 'processing' while they run (JobStatus); waiting, failed and cancelled jobs say nothing here.
      if (last === bucket || (j.status !== 'processing' && j.status !== 'completed')) continue
      jobBuckets.current.set(j.id, bucket)
      if (last !== undefined || bucket > 0) announce(j.status === 'completed' ? `${j.label}: done` : `${j.label}: ${bucket}%`)
    }
  }, [analysis.byId, autoEdit.job, media, announce])

  const announceSave = seq.status
  const seqName = useRef('')
  useEffect(() => { seqName.current = s?.name ?? '' })
  useEffect(() => {
    if (announceSave === 'saved' && seq.revision > 1) announce(`Saved, revision ${seq.revision} of “${seqName.current}”`)
    if (announceSave === 'conflict' || announceSave === 'invalid') announce('Not saved', true)
  }, [announceSave, seq.revision, announce])

  const clipCount = doc ? doc.tracks.reduce((n, t) => n + (t.kind === 'caption' ? t.cues.length : t.items.length), 0) : 0

  async function saveMineAsCopy(projectId: string) {
    if (!doc || !s) return
    setCopyError(null)
    try {
      const created = await api.createSequence(projectId, `${s.name} (my copy)`.slice(0, 120), doc.settings)
      await api.saveTimeline(created.sequence.id, { base_revision: 1, timeline: doc, reason: 'manual',
        label: 'Copied from a conflicting edit', tab: TAB_ID })
      await seq.resolveConflict('theirs')
      setListKey((k) => k + 1)
      select(created.sequence.id)
    } catch (e) {
      setCopyError(e instanceof Error ? e.message : String(e))
    }
  }

  const addSelected = (m: Media, where: 'playhead' | 'end') => {
    if (!doc) return
    const info = media.get(m.id)
    if (!info) return
    addMedia(doc, info, where === 'end' ? 'end' : playheadUs)
    setView('quick')
  }

  return (
    <StudioWorkspace
      kind="video" mediaTypes={['video', 'audio', 'image']}
      accept=".mp4,.mov,.mkv,.webm,.avi,.m4v,.mp3,.wav,.m4a,.aac,.flac,.ogg,.jpg,.jpeg,.png,.webp,video/*,audio/*,image/*"
      formats="MP4 · MOV · MKV · WEBM · MP3 · WAV · JPG · PNG"
      onSelectionChange={setWs}
      draggableMedia={!!doc}
      renderThumb={(m) => {
        const fs = prep.byId[m.id]?.derivatives.filmstrip
        return fs ? <FilmstripFrame info={fs} /> : null
      }}
      renderThumbBadge={(m) => <PrepareBadge status={prep.byId[m.id]} />}
      renderRailTop={({ project }) => project && (
        <SequenceList projectId={project.id} selectedId={seqId} refreshKey={listKey}
          onDeleted={(n) => announce(`Deleted the sequence “${n}”`)}
          onSelect={select} />
      )}
      renderStage={({ selected, project }) => (
        <>
          <div className="stage-bar video-stage-bar">
            <div className="stage-title">
              <h2 style={{ fontSize: 17 }}>Video Studio</h2>
              <span className="small muted">{project ? project.name : 'No project selected'}{s ? ` · ${s.name}` : ''}</span>
            </div>
            <div className="view-switch" role="tablist" aria-label="Viewer">
              <button type="button" role="tab" aria-selected={view === 'source'} className="view-tab"
                onClick={() => { setPlaying(false); setView('source') }}>Source</button>
              <button type="button" role="tab" aria-selected={view === 'quick'} className="view-tab"
                onClick={() => setView('quick')}>Quick preview</button>
              <button type="button" role="tab" aria-selected={view === 'rendered'} className="view-tab"
                onClick={() => { setPlaying(false); setView('rendered') }}>Rendered preview</button>
            </div>
            <div className="stage-actions">
              {selected && <a className="btn sm" href={`${selected.url}?download=1`} aria-label="Original" title="Download the original file"><Download size={14} /><span className="sa-label"> Original</span></a>}
              {s && (
                <Button size="sm" variant="primary" aria-haspopup="dialog" aria-label="Export" disabled={!savedDoc}
                  title={savedDoc ? 'Render this sequence and download its renders' : 'Loading the sequence…'}
                  onClick={() => setExportFor(s.id)}><Upload size={14} /><span className="sa-label"> Export</span></Button>
              )}
            </div>
          </div>
          {exportFor && s && exportFor === s.id && savedDoc && (
            <ExportManager doc={savedDoc} sequenceId={s.id} sequenceName={s.name} revision={seq.revision}
              saved={seq.status === 'saved'} onClose={() => setExportFor(null)} onExported={reloadMedia} announce={announce} />
          )}
          <div className="stage-canvas video-viewer">
            {view === 'rendered' && seqId && doc && s ? (
              <RenderedPreview sequenceId={s.id} revision={seq.revision} saved={seq.status === 'saved' && !previewing}
                fps={doc.settings.fps} playheadUs={playheadUs} />
            ) : view === 'rendered' ? (
              <EmptyState icon={<Clapperboard size={22} />} title="Open a sequence to render a preview">
                Rendered preview shows the exact result of a sequence: every track, transition and effect, the audio mix
                and captions, rendered on this computer.
              </EmptyState>
            ) : view === 'quick' && doc ? (
              <QuickPreview doc={doc} media={media} prep={prep.byId} playheadUs={playheadUs} playing={playing} rate={rate}
                onTime={setPlayheadUs} onPlaying={onPreviewPlaying} envelope={envelope} selection={liveSelection}
                onMoveCue={previewing ? undefined : (id, pos) => { commit(setCuePosition(doc, id, pos)) }} />
            ) : view === 'quick' ? (
              <EmptyState icon={<Film size={22} />} title="Open a sequence to preview it">
                Quick preview plays the timeline. Create a sequence with “New” under Sequences, then drag files onto it.
              </EmptyState>
            ) : selected ? (
              selected.media_type === 'image' ? (
                <div className="viewer-col">
                  <span className="viewer-label"><Film size={13} /> {selected.filename}</span>
                  <img src={selected.url} alt={selected.filename ?? 'Image'} />
                </div>
              ) : <SourcePlayer key={selected.id} media={selected} status={prep.byId[selected.id]} onPrepare={prep.prepare}
                seek={sourceSeek} />
            ) : (
              <EmptyState icon={<Clapperboard size={22} />} title="Nothing to preview yet">
                Upload a video, audio file or image on the left to play it here.
              </EmptyState>
            )}
          </div>
        </>
      )}
      renderFoot={() => null}
      renderBottom={({ project }) => {
        if (!project) return null
        if (!seqId) {
          return (
            <section className="tl-panel tl-placeholder" style={{ minHeight: MIN_TIMELINE_H }} aria-label="Timeline">
              <EmptyState icon={<Film size={20} />} title="No sequence open">
                A sequence is one edit of this project's clips. Create one with “New” under Sequences, then drag files
                from the media bin onto its timeline to arrange, trim and split them.
              </EmptyState>
            </section>
          )
        }
        if (seq.error) {
          return <section className="tl-panel tl-placeholder" style={{ minHeight: MIN_TIMELINE_H }}><ErrorState message={seq.error} onRetry={seq.reload} /></section>
        }
        if (!doc || !s) {
          return <section className="tl-panel tl-placeholder" style={{ minHeight: MIN_TIMELINE_H }}><LoadingRows rows={4} height={40} /></section>
        }
        return (
          <>
            {regions}
            {helpOpen && <KeyboardHelp onClose={() => setHelpOpen(false)} />}
            {seq.otherTabSaved && seq.status === 'saved' && (
              <div className="tl-banner" role="status">
                This sequence was changed in another tab or window.
                <Button size="sm" onClick={seq.reload}>Load the newer version</Button>
              </div>
            )}
            {(seq.status === 'invalid' || seq.status === 'retrying') && seq.message && (
              <div className="tl-banner err" role="alert"><AlertTriangle size={14} /> {seq.message}
                {/* M8 S6 (K10): what happens next, and what to do */}
                {seq.status === 'retrying' && ' Your changes are kept in this tab and saved again automatically when the server answers.'}</div>
            )}
            {previewing && (
              <div className="tl-banner ae-banner" role="status">
                Showing the Auto Edit result: nothing is applied yet, and it cannot be edited here.
                <Button size="sm" onClick={autoEdit.hidePreview}>Back to plan</Button>
              </div>
            )}
            {notice && (
              <div className={`tl-banner${notice.err ? ' err' : ''}`} role={notice.err ? 'alert' : 'status'}>
                {notice.err && <AlertTriangle size={14} />} {notice.text}
                {notice.action && <Button size="sm" onClick={notice.action.run}>{notice.action.label}</Button>}
                <button type="button" className="tl-tbtn" aria-label="Dismiss" onClick={() => setNotice(null)}><X size={13} /></button>
              </div>
            )}
            <TimelinePanel sequenceId={s.id} name={s.name} doc={doc} media={media} prep={prep.byId}
              durationUs={previewing ? autoEdit.preview!.duration_us : Math.max(s.duration_us, sequenceEnd(doc))}
              status={seq.status} revision={seq.revision} message={seq.message}
              playheadUs={playheadUs} playing={playing} onPlayhead={(us) => { setPlayheadUs(us); if (view === 'source') setView('quick') }}
              selection={liveSelection} onSelect={setSelection} onCommit={(r) => { commit(r) }} onSave={() => void seq.saveNow()} onHelp={() => setHelpOpen(true)}
              marks={marks} plan={planView} readOnly={previewing}
              selectedTrack={selectedTrack} handleRef={tlHandle} onOpenCue={previewing ? undefined : openCaption}
              onSelectTrack={(id) => { setSelectedTrack(id); if (id) { setSelection([]); setTab('inspector') } }}
              undo={seq.undo} redo={seq.redo} canUndo={seq.canUndo} canRedo={seq.canRedo} actions={actions} />
            {seq.conflict && (
              <ModalDialog role="alertdialog" label="Sequence changed elsewhere">
                  <h2>Changed in another tab</h2>
                  <p className="muted">
                    “{s.name}” was saved somewhere else (revision {seq.conflict.sequence.revision}) after this tab
                    loaded it. Nothing has been merged. Choose which version to keep; the other one stays in the
                    history either way.
                  </p>
                  {copyError && <p className="form-error" role="alert">{copyError}</p>}
                  <div className="dialog-actions wrap">
                    <Button onClick={() => void seq.resolveConflict('theirs')}>Load the other version</Button>
                    <Button onClick={() => void saveMineAsCopy(project.id)}>Save mine as a copy</Button>
                    <Button variant="primary" onClick={() => void seq.resolveConflict('mine')}>Keep mine</Button>
                  </div>
              </ModalDialog>
            )}
          </>
        )
      }}
      renderAssistant={({ selected }) => (
        <>
          <div className="assist-head">
            <h3><Sparkles size={17} color="var(--primary)" /> AI Assistant</h3>
            <Tabs label="Assistant" value={tab} onChange={setTab} tabs={[
              { id: 'inspector', label: 'Inspector' }, { id: 'analyze', label: 'Analyze' }, { id: 'auto', label: 'Auto Edit' },
              { id: 'captions', label: 'Captions' }, { id: 'audio', label: 'Audio' },
            ]} />
          </div>
          <div className="assist-body">
            {tab === 'inspector' && (
              <>
                {doc && liveClips.length === 0 && selectedTrack && doc.tracks.some((t) => t.id === selectedTrack) && (
                  <TrackInspector doc={doc} trackId={selectedTrack} onCommit={(r) => { commit(r) }}
                    onProps={(patch) => edit((d) => setTrackProps(d, selectedTrack, patch))} />
                )}
                {doc && liveClips.length > 0 && (
                  <ClipInspector doc={doc} selection={liveClips} media={media} onCommit={(r) => { commit(r) }}
                    onTrackGain={(id, db) => edit((d) => setTrackProps(d, id, { gain_db: db }))}
                    onLink={actions.link} onUnlink={actions.unlink} onDelete={actions.lift}
                    warnings={seq.warnings} onMediaAdded={reloadMedia} />
                )}
                {doc && s && liveClips.length === 0 && !(selectedTrack && doc.tracks.some((t) => t.id === selectedTrack)) && (
                  <>
                    <dl className="meta-list" aria-label="Sequence details">
                      <dt>Sequence</dt><dd>{s.name}</dd>
                      <dt>Format</dt><dd>{doc.settings.width} × {doc.settings.height}</dd>
                      <dt>Frame rate</dt><dd>{fpsLabel(doc.settings.fps)}</dd>
                      <dt>Length</dt><dd>{timecode(sequenceEnd(doc), doc.settings.fps)}</dd>
                      <dt>Tracks</dt><dd>{doc.tracks.length} · {clipCount} item{clipCount === 1 ? '' : 's'}</dd>
                      <dt>Revision</dt><dd>{seq.revision}</dd>
                    </dl>
                    {seq.warnings.map((w) => (
                      <div key={w.code + (w.item ?? '')} className="notice" role="status"><AlertTriangle size={14} /> {w.message}</div>
                    ))}
                    <RevisionHistory sequenceId={s.id} current={seq.revision} refreshKey={seq.revision}
                      canRestore={seq.status === 'saved'} onRestored={seq.reload} />
                  </>
                )}
                {!doc && <p className="small muted">Choose a sequence to see its settings and history.</p>}
                {selected && doc && (
                  <div className="add-to-tl">
                    <h4 className="meta-title">Add “{selected.filename}” to the timeline</h4>
                    <div className="ci-actions">
                      <Button size="sm" onClick={() => addSelected(selected, 'playhead')}><Plus size={13} /> At the playhead</Button>
                      <Button size="sm" onClick={() => addSelected(selected, 'end')}><ListPlus size={13} /> At the end</Button>
                    </div>
                  </div>
                )}
                {selected && <MetadataPanel media={selected} status={prep.byId[selected.id]} onPrepare={prep.prepare} />}
              </>
            )}
            {tab === 'analyze' && (() => {
              const clip = analysisClip
              const mid = analysisMid
              const info = mid ? media.get(mid) : null
              if (!mid || !info) {
                return <p className="small muted">Select a video or audio file in the media bin, or a clip on the timeline, to analyse it.</p>
              }
              const onSeek = (sec: number) => {
                // Inside a clip of this file on the timeline → move the playhead there; otherwise show it in Source.
                const items: Item[] = doc ? doc.tracks.flatMap((t): Item[] => t.kind === 'caption' ? [] : t.items) : []
                const prefer = clip && clip.item.media_id === mid ? [clip.item, ...items] : items
                const hit = prefer.find((i) => i.media_id === mid && sec * 1e6 >= i.in_us && sec * 1e6 < i.out_us)
                if (hit) {
                  setPlaying(false)
                  setPlayheadUs(Math.round(hit.start_us + (sec * 1e6 - hit.in_us) / hit.speed))
                  setView('quick')
                } else if (selected?.id === mid) {
                  setPlaying(false); setView('source'); setSourceSeek({ t: sec, n: Date.now() })
                } else {
                  setNotice({ text: 'That moment is not on the timeline. Select the file in the media bin to see it in Source.', err: false })
                }
              }
              return (
                <AnalysisPanel name={info.filename ?? 'File'} mediaType={info.media_type} state={analysis.byId[mid]}
                  error={analysis.errors[mid]} onAnalyze={(force) => void analysis.analyze(mid, force)}
                  onCancel={() => void analysis.cancel(mid)} onClear={() => analysis.clear(mid)} onSeek={onSeek}
                  seekHint={clip ? 'Times are in the file; clicking one moves the playhead to it on this clip.' : 'Clicking a time shows it in the Source viewer.'} />
              )
            })()}
            {tab === 'auto' && (savedDoc && s ? (
              <AutoEditPanel ae={autoEdit} doc={savedDoc} revision={seq.revision} saved={seq.status === 'saved'}
                media={media} speechInstalled={speechInstalled}
                onSeek={(us) => { setPlaying(false); setPlayheadUs(us); setView('quick') }}
                onHover={setPlanHover}
                onOpenSequence={(id) => { setListKey((k) => k + 1); select(id) }} />
            ) : <p className="small muted">Open a sequence to plan cuts, markers or short clips from its analysed files.</p>)}
            {tab === 'captions' && (doc && s && ws?.project ? (
              <CaptionEditor doc={doc} sequenceId={s.id} revision={seq.revision} saved={seq.status === 'saved'}
                projectId={ws.project.id} projectMedia={ws.projectMedia} selection={liveSelection} playheadUs={playheadUs}
                fonts={captionFonts} onSelect={setSelection}
                trackId={captionTrack} onTrackId={setCaptionTrack} openCue={openCue} onOpenCue={openCaption}
                onSeek={(us) => { setPlaying(false); setPlayheadUs(us); setView('quick') }}
                onCommit={(r, o) => (previewing ? false : commit(r, o))}
                onCheckpoint={(label) => seq.saveNow(label)} />
            ) : <p className="small muted">Open a sequence to add, import, edit and export its captions.</p>)}
            {tab === 'audio' && (doc && s ? (
              <AudioMixer doc={doc} media={media} selection={liveSelection} envelope={envelope} analyses={analysis.byId}
                playing={playing} readOnly={previewing}
                onCommit={(r) => { if (!previewing) commit(r) }}
                onTrackProps={(id, patch) => { if (!previewing) edit((d) => setTrackProps(d, id, patch)) }}
                onAnalyse={(ids) => ids.forEach((id) => void analysis.analyze(id))}
                extract={extract}
                extractMid={(() => {
                  const hit = liveSelection.length === 1 ? findItem(doc, liveSelection[0]!) : null
                  const mid = hit?.item.media_id ?? selected?.id ?? null
                  const m = mid ? media.get(mid) : null
                  return m && m.media_type !== 'image' && m.has_audio && !(m as { removed?: boolean }).removed ? mid : null
                })()}
                onExtract={(mid) => void startExtract(mid)}
                onSelectTrack={(id) => { setSelectedTrack(id); setSelection([]); setTab('inspector') }} />
            ) : <p className="small muted">Open a sequence to mix its sound.</p>)}
          </div>
        </>
      )}
    />
  )
}
