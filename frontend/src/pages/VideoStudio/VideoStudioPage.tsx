import { AlertTriangle, Clapperboard, Download, Film, Sparkles } from 'lucide-react'
import { useEffect, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { EmptyState, ErrorState, LoadingRows, UnavailableNotice } from '../../components/states'
import { StudioWorkspace } from '../../components/StudioWorkspace'
import { Button, Tabs } from '../../components/ui'
import { formatBytes, formatDuration } from '../../lib/format'
import { RevisionHistory } from '../../features/video/RevisionHistory'
import { SequenceList } from '../../features/video/SequenceList'
import { fpsLabel, timecode } from '../../features/video/time'
import { MIN_TIMELINE_H, TimelinePanel } from '../../features/video/TimelinePanel'
import { TAB_ID, useSequence } from '../../features/video/useSequence'
import { api } from '../../services/api'
import '../../styles/video-studio.css'

type Tab = 'inspector' | 'analyze' | 'auto' | 'captions' | 'audio'
type View = 'quick' | 'rendered'

export default function VideoStudioPage() {
  const [params, setParams] = useSearchParams()
  const seqId = params.get('seq')
  const seq = useSequence(seqId)
  const [tab, setTab] = useState<Tab>('inspector')
  const [view, setView] = useState<View>('quick')
  const [listKey, setListKey] = useState(0)
  const [copyError, setCopyError] = useState<string | null>(null)

  const select = (id: string | null) => setParams((p) => {
    const n = new URLSearchParams(p)
    if (id) n.set('seq', id)
    else n.delete('seq')
    return n
  }, { replace: true })

  // Ctrl+S / Cmd+S saves now (a named point in the history).
  const saveNow = seq.saveNow
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 's') {
        e.preventDefault()
        void saveNow()
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [saveNow])

  const doc = seq.doc
  const s = seq.data?.sequence ?? null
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

  return (
    <StudioWorkspace
      kind="video" mediaTypes={['video', 'audio', 'image']}
      accept=".mp4,.mov,.mkv,.webm,.avi,.m4v,.mp3,.wav,.m4a,.aac,.flac,.ogg,.jpg,.jpeg,.png,.webp,video/*,audio/*,image/*"
      formats="MP4 · MOV · MKV · WEBM · MP3 · WAV · JPG · PNG"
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
              <button type="button" role="tab" aria-selected={view === 'quick'} className="view-tab"
                onClick={() => setView('quick')}>Quick preview</button>
              <button type="button" role="tab" aria-selected={view === 'rendered'} className="view-tab"
                onClick={() => setView('rendered')}>Rendered preview</button>
            </div>
            {selected && <a className="btn sm" href={`${selected.url}?download=1`}><Download size={14} /> Original</a>}
          </div>
          <div className="stage-canvas video-viewer">
            {view === 'rendered' ? (
              <UnavailableNotice title="Rendered preview is not built yet">
                Rendered preview will show the exact result of the timeline (every track, transition, effect, the audio
                mix and captions), rendered on this computer. Only the parts you change will be rendered again.
              </UnavailableNotice>
            ) : selected ? (
              <div className="viewer-col">
                <span className="viewer-label">
                  <Film size={13} /> Source: {selected.filename}
                </span>
                {selected.media_type === 'video'
                  ? <video key={selected.id} src={selected.url} controls preload="metadata" aria-label={selected.filename ?? 'Video'} />
                  : selected.media_type === 'image'
                    ? <img src={selected.url} alt={selected.filename ?? 'Image'} />
                    : <audio key={selected.id} src={selected.url} controls aria-label={selected.filename ?? 'Audio'} />}
                <span className="small muted">Quick preview of the timeline itself arrives with clip editing.</span>
              </div>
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
                A sequence is one edit of this project's clips. Create one with “New” under Sequences to open its
                timeline. In this build the timeline saves track settings and history; putting clips on it,
                trimming and exporting are not available yet.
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
            <TimelinePanel name={s.name} doc={doc} media={seq.data?.media ?? []} durationUs={s.duration_us}
              status={seq.status} revision={seq.revision} message={seq.message}
              onEdit={seq.edit} onSave={() => void seq.saveNow()} />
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
                {doc && s ? (
                  <>
                    <dl className="meta-list" aria-label="Sequence details">
                      <dt>Sequence</dt><dd>{s.name}</dd>
                      <dt>Format</dt><dd>{doc.settings.width} × {doc.settings.height}</dd>
                      <dt>Frame rate</dt><dd>{fpsLabel(doc.settings.fps)}</dd>
                      <dt>Length</dt><dd>{timecode(s.duration_us, doc.settings.fps)}</dd>
                      <dt>Tracks</dt><dd>{doc.tracks.length} · {clipCount} item{clipCount === 1 ? '' : 's'}</dd>
                      <dt>Revision</dt><dd>{seq.revision}</dd>
                    </dl>
                    {seq.warnings.map((w) => (
                      <div key={w.code + (w.item ?? '')} className="notice" role="status"><AlertTriangle size={14} /> {w.message}</div>
                    ))}
                    <RevisionHistory sequenceId={s.id} current={seq.revision} refreshKey={seq.revision}
                      canRestore={seq.status === 'saved'} onRestored={seq.reload} />
                  </>
                ) : <p className="small muted">Choose a sequence to see its settings and history.</p>}
                {selected && (
                  <dl className="meta-list" aria-label="Selected file">
                    <dt>File</dt><dd>{selected.filename}</dd>
                    {selected.duration_s != null && <><dt>Duration</dt><dd>{formatDuration(selected.duration_s)}</dd></>}
                    {selected.width && <><dt>Resolution</dt><dd>{selected.width} × {selected.height}</dd></>}
                    <dt>File size</dt><dd>{formatBytes(selected.size_bytes)}</dd>
                  </dl>
                )}
              </>
            )}
            {tab === 'analyze' && (
              <UnavailableNotice title="Video analysis is not built yet">
                It will measure scenes, silences, speech, loudness, noise, black or frozen frames, framing and camera
                shake. Nothing is analysed yet, so no findings are shown.
              </UnavailableNotice>
            )}
            {tab === 'auto' && (
              <UnavailableNotice title="Auto Edit is not built yet">
                It will suggest cuts (silences, dead air, scenes, short clips) that you review on the timeline before
                anything is applied or rendered.
              </UnavailableNotice>
            )}
            {tab === 'captions' && (
              <UnavailableNotice title="Captions are not built yet">
                Speech-to-text needs the optional faster-whisper engine, which is not installed. Importing and editing
                SRT/VTT captions will not need it.
              </UnavailableNotice>
            )}
            {tab === 'audio' && (
              <UnavailableNotice title="Audio tools are not built yet">
                Clip and track volume, fades, noise reduction, music ducking and loudness targets will appear here.
                Track mute and solo on the timeline already save.
              </UnavailableNotice>
            )}
          </div>
        </>
      )}
    />
  )
}
