import { AlertTriangle, Clapperboard, Download, Film, ListPlus, Plus, Sparkles, X } from 'lucide-react'
import { useCallback, useEffect, useMemo, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { EmptyState, ErrorState, LoadingRows, UnavailableNotice } from '../../components/states'
import { StudioWorkspace, type WorkspaceRender } from '../../components/StudioWorkspace'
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
  type EditResult, type Item, type MediaInfo, addClip, findItem, addTrack, appendClip, liftDelete, linkClips, removeTrack, rippleDelete,
  sequenceEnd, setTrackProps, splitAt, unlinkClips,
} from '../../features/video/commands'
import { FilmstripFrame, MetadataPanel, PrepareBadge, SourcePlayer } from '../../features/video/MediaPreview'
import { QuickPreview } from '../../features/video/QuickPreview'
import { RevisionHistory } from '../../features/video/RevisionHistory'
import { SequenceList } from '../../features/video/SequenceList'
import { fpsLabel, timecode } from '../../features/video/time'
import { MIN_TIMELINE_H, TimelinePanel } from '../../features/video/TimelinePanel'
import { usePrepareStatuses } from '../../features/video/usePrepare'
import { TAB_ID, useSequence } from '../../features/video/useSequence'
import { api } from '../../services/api'
import type { Media } from '../../types/api'
import type { Timeline } from '../../types/video'
import '../../styles/video-studio.css'

type Tab = 'inspector' | 'analyze' | 'auto' | 'captions' | 'audio'
type View = 'source' | 'quick' | 'rendered'

function infoOf(m: Media): MediaInfo & { url: string } {
  return {
    id: m.id, media_type: m.media_type as MediaInfo['media_type'], filename: m.filename, url: m.url,
    duration_us: m.media_type === 'image' ? null : Math.round((m.duration_s ?? 0) * 1e6),
    has_video: m.media_type === 'image' ? true : m.has_video, has_audio: m.has_audio,
  }
}

function typing(e: KeyboardEvent): boolean {
  const el = e.target as HTMLElement | null
  return !!el && (el.tagName === 'INPUT' || el.tagName === 'TEXTAREA' || el.tagName === 'SELECT' || el.isContentEditable)
}

export default function VideoStudioPage() {
  const [params, setParams] = useSearchParams()
  const seqId = params.get('seq')
  const seq = useSequence(seqId)
  const [tab, setTab] = useState<Tab>('inspector')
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

  // Switching sequences starts at 0 with nothing selected.
  const [lastSeq, setLastSeq] = useState(seqId)
  if (lastSeq !== seqId) { setLastSeq(seqId); setPlayheadUs(0); setPlaying(false); setSelection([]); setNotice(null) }

  const select = (id: string | null) => setParams((p) => {
    const n = new URLSearchParams(p)
    if (id) n.set('seq', id)
    else n.delete('seq')
    return n
  }, { replace: true })

  // Facts for every file the editor may place or trim: the project's media
  // (live) plus the sequence's own (which may include removed items).
  const media = useMemo(() => {
    const map = new Map<string, MediaInfo & { url?: string; removed?: boolean }>()
    for (const m of seq.data?.media ?? []) {
      map.set(m.id, { id: m.id, media_type: m.media_type, duration_us: m.duration_us, has_video: m.has_video || m.media_type === 'image',
        has_audio: m.has_audio, filename: m.filename, url: m.url, removed: m.removed })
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
  const edit = seq.edit
  const commit = useCallback((r: EditResult) => {
    if (!r.ok) { setNotice({ text: r.error, err: true }); return }
    edit(() => r.doc)
    if (r.select) setSelection(r.select)
    setNotice(r.note ? { text: r.note, err: false } : null)
  }, [edit])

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

  const actions = useMemo(() => ({
    split: () => doc && commit(splitAt(doc, playheadUs, selection, media)),
    lift: () => doc && selection.length && commit(liftDelete(doc, selection, media)),
    ripple: () => doc && selection.length && commit(rippleDelete(doc, selection, media)),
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
  }), [doc, playheadUs, selection, media, commit, edit, addMedia])

  // Keyboard: Ctrl+S save, Ctrl+Z / Ctrl+Shift+Z (Ctrl+Y) undo/redo, Space
  // play, S split, Delete lift, Shift+Delete ripple, Escape deselect.
  const { saveNow, undo, redo } = seq
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const k = e.key.toLowerCase()
      if ((e.ctrlKey || e.metaKey) && k === 's') { e.preventDefault(); if (!previewing) void saveNow(); return }
      if (typing(e) || !doc) return
      if (previewing && k !== ' ') return              // the Auto Edit result is read-only
      if ((e.ctrlKey || e.metaKey) && k === 'z') { e.preventDefault(); if (e.shiftKey) redo(); else undo(); return }
      if ((e.ctrlKey || e.metaKey) && k === 'y') { e.preventDefault(); redo(); return }
      if (e.ctrlKey || e.metaKey || e.altKey) return
      if (k === ' ' && (e.target as HTMLElement).tagName !== 'BUTTON') {
        // Resume audio inside the keydown itself (browser autoplay rules).
        e.preventDefault(); unlockAudio(); setView('quick'); setPlaying((p) => !p)
      }
      else if (k === 's') { e.preventDefault(); actions.split() }
      else if (k === 'delete' || k === 'backspace') { e.preventDefault(); if (e.shiftKey) actions.ripple(); else actions.lift() }
      else if (k === 'escape') setSelection([])
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [saveNow, undo, redo, doc, actions, previewing])

  // Selection only keeps clips that still exist (after undo, delete, reload).
  const liveSelection = useMemo(() => {
    if (!doc) return []
    const ids = new Set(doc.tracks.flatMap((t) => (t.kind === 'caption' ? [] : t.items.map((i) => i.id))))
    return selection.filter((id) => ids.has(id))
  }, [doc, selection])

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
          onSelect={select} />
      )}
      renderStage={({ selected, project }) => (
        <>
          <div className="stage-bar">
            <div>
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
            {selected && <a className="btn sm" href={`${selected.url}?download=1`}><Download size={14} /> Original</a>}
          </div>
          <div className="stage-canvas video-viewer">
            {view === 'rendered' ? (
              <UnavailableNotice title="Rendered preview is not built yet">
                Rendered preview will show the exact result of the timeline (every track, transition, effect, the audio
                mix and captions), rendered on this computer from the original files. Only the parts you change will be
                rendered again.
              </UnavailableNotice>
            ) : view === 'quick' && doc ? (
              <QuickPreview doc={doc} media={media} prep={prep.byId} playheadUs={playheadUs} playing={playing}
                onTime={setPlayheadUs} onPlaying={setPlaying} />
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
            {seq.otherTabSaved && seq.status === 'saved' && (
              <div className="tl-banner" role="status">
                This sequence was changed in another tab or window.
                <Button size="sm" onClick={seq.reload}>Load the newer version</Button>
              </div>
            )}
            {(seq.status === 'invalid' || seq.status === 'retrying') && seq.message && (
              <div className="tl-banner err" role="alert"><AlertTriangle size={14} /> {seq.message}</div>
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
              selection={liveSelection} onSelect={setSelection} onCommit={commit} onSave={() => void seq.saveNow()}
              marks={marks} plan={planView} readOnly={previewing}
              undo={seq.undo} redo={seq.redo} canUndo={seq.canUndo} canRedo={seq.canRedo} actions={actions} />
            {seq.conflict && (
              <div className="dialog-backdrop">
                <div className="dialog" role="alertdialog" aria-modal="true" aria-label="Sequence changed elsewhere">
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
                </div>
              </div>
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
                {doc && liveSelection.length > 0 && (
                  <ClipInspector doc={doc} selection={liveSelection} media={media} onCommit={commit}
                    onTrackGain={(id, db) => edit((d) => setTrackProps(d, id, { gain_db: db }))}
                    onLink={actions.link} onUnlink={actions.unlink} onDelete={actions.lift} />
                )}
                {doc && s && liveSelection.length === 0 && (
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
            {tab === 'captions' && (
              <UnavailableNotice title="Captions are not built yet">
                Speech-to-text needs the optional faster-whisper engine, which is not installed. Importing and editing
                SRT/VTT captions will not need it.
              </UnavailableNotice>
            )}
            {tab === 'audio' && (
              <UnavailableNotice title="Audio tools are not built yet">
                Noise reduction, music ducking and loudness targets will appear here. Clip volume, mute and fades are in
                the Inspector when a clip is selected; track mute and solo are on the timeline.
              </UnavailableNotice>
            )}
          </div>
        </>
      )}
    />
  )
}
