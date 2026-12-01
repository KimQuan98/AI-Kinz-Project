import { Captions, Clapperboard, Download, Music, Sparkles, Video } from 'lucide-react'
import { useState } from 'react'
import { StudioWorkspace } from '../../components/StudioWorkspace'
import { EmptyState, UnavailableNotice } from '../../components/states'
import { Tabs } from '../../components/ui'
import { formatBytes, formatDuration } from '../../lib/format'

type Tab = 'analyze' | 'auto' | 'captions' | 'audio' | 'reframe'

const PRESETS = ['YouTube Ready', 'TikTok / Reels', 'Podcast', 'Interview', 'Product Advertisement', 'Tutorial', 'Cinematic']

export default function VideoStudioPage() {
  const [tab, setTab] = useState<Tab>('analyze')

  return (
    <StudioWorkspace
      kind="video" mediaTypes={['video', 'audio']}
      accept=".mp4,.mov,.mkv,.webm,.avi,.m4v,.mp3,.wav,.m4a,.aac,.flac,.ogg,video/*,audio/*"
      formats="MP4 · MOV · MKV · WEBM · MP3 · WAV"
      renderStage={({ selected, project }) => (
        <>
          <div className="stage-bar">
            <div>
              <h2 style={{ fontSize: 17 }}>Video Studio</h2>
              <span className="small muted">{project ? project.name : 'No project selected'}</span>
            </div>
            {selected && <a className="btn sm" href={`${selected.url}?download=1`}><Download size={14} /> Original</a>}
          </div>
          <div className="stage-canvas" style={{ background: '#07080c' }}>
            {selected ? (
              selected.media_type === 'video'
                ? <video key={selected.id} src={selected.url} controls preload="metadata" aria-label={selected.filename ?? 'Video'} />
                : <audio key={selected.id} src={selected.url} controls aria-label={selected.filename ?? 'Audio'} />
            ) : (
              <EmptyState icon={<Clapperboard size={22} />} title="No clip selected">
                Upload a video or audio file on the left to play it here.
              </EmptyState>
            )}
          </div>
        </>
      )}
      renderFoot={({ selected }) => (
        <div className="stage-foot">
          <div className="timeline" aria-label="Timeline">
            <div className="track"><span><Video size={13} /> Video</span>
              <div className={`track-lane ${selected?.media_type === 'video' ? 'filled' : ''}`}>
                {selected?.media_type === 'video' ? `${selected.filename} · ${formatDuration(selected.duration_s)}` : 'Empty'}
              </div>
            </div>
            <div className="track"><span><Music size={13} /> Audio</span><div className="track-lane">Waveform · Phase 3</div></div>
            <div className="track"><span><Captions size={13} /> Captions</span><div className="track-lane">Caption blocks · Phase 3</div></div>
          </div>
          <span className="small muted">
            The editable timeline (cuts, captions, audio) arrives in Phase 3. The current timeline editor is still
            available in the <a href="/">original app</a>.
          </span>
        </div>
      )}
      renderAssistant={({ selected }) => (
        <>
          <div className="assist-head">
            <h3><Sparkles size={17} color="var(--primary)" /> AI Assistant</h3>
            <Tabs label="Assistant" value={tab} onChange={setTab} tabs={[
              { id: 'analyze', label: 'Analyze' }, { id: 'auto', label: 'Auto Edit' }, { id: 'captions', label: 'Captions' },
              { id: 'audio', label: 'Audio' }, { id: 'reframe', label: 'Reframe' },
            ]} />
          </div>
          <div className="assist-body">
            {tab === 'analyze' && (
              <UnavailableNotice title="Video analysis arrives in Phase 3">
                Scenes, speech and silence, loudness, camera shake and framing will be detected here. Nothing is
                analysed yet, so no findings are shown.
              </UnavailableNotice>
            )}
            {tab === 'auto' && (
              <>
                <UnavailableNotice title="Auto Edit arrives in Phase 3">
                  Choose an outcome and review the proposed cuts before anything is rendered.
                </UnavailableNotice>
                {PRESETS.map((p) => <div key={p} className="op-row"><strong>{p}</strong><span className="badge">Phase 3</span></div>)}
              </>
            )}
            {tab === 'captions' && (
              <UnavailableNotice title="Captions arrive in Phase 3">
                Whisper captions already work in the original app's timeline editor when Whisper is installed.
              </UnavailableNotice>
            )}
            {tab === 'audio' && (
              <UnavailableNotice title="Audio tools arrive in Phase 3">
                Loudness normalisation and noise reduction will reuse the existing processors.
              </UnavailableNotice>
            )}
            {tab === 'reframe' && (
              <UnavailableNotice title="Reframe arrives in Phase 3">
                Vertical (9:16) and square versions will reuse the existing auto-crop processor.
              </UnavailableNotice>
            )}
            {selected && (
              <dl className="meta-list" aria-label="Clip details">
                <dt>File</dt><dd>{selected.filename}</dd>
                <dt>Duration</dt><dd>{formatDuration(selected.duration_s)}</dd>
                {selected.width && <><dt>Resolution</dt><dd>{selected.width} × {selected.height}</dd></>}
                <dt>File size</dt><dd>{formatBytes(selected.size_bytes)}</dd>
              </dl>
            )}
          </div>
        </>
      )}
    />
  )
}
