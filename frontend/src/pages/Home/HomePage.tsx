import { Activity as ActivityIcon, ArrowRight, Clapperboard, FolderOpen, Image as ImageIcon, Plus, Sparkles } from 'lucide-react'
import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { useApp } from '../../app/appContext'
import { NewProjectDialog, ProjectCard } from '../../components/projects'
import { EmptyState, ErrorState, LoadingGrid, LoadingRows } from '../../components/states'
import { Button, Card, CapabilityBadge, JobBadge, ProgressBar } from '../../components/ui'
import { timeAgo } from '../../lib/format'
import { useAsync } from '../../hooks/useAsync'
import { api } from '../../services/api'
import { onJobUpdate } from '../../services/socket'
import type { Capability } from '../../types/api'

function greeting(): string {
  const h = new Date().getHours()
  return h < 12 ? 'Good morning' : h < 18 ? 'Good afternoon' : 'Good evening'
}

function HeroArt() {
  return (
    <svg className="hero-art" viewBox="0 0 600 220" preserveAspectRatio="xMaxYMax slice" aria-hidden="true">
      <defs>
        <linearGradient id="m1" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor="#6c5ce7" stopOpacity="0.55" /><stop offset="1" stopColor="#151923" stopOpacity="0" /></linearGradient>
        <linearGradient id="m2" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor="#58a9f7" stopOpacity="0.45" /><stop offset="1" stopColor="#151923" stopOpacity="0" /></linearGradient>
      </defs>
      <path d="M0 220 L120 120 L190 165 L300 60 L400 150 L470 105 L600 175 L600 220 Z" fill="url(#m1)" />
      <path d="M60 220 L210 140 L290 180 L380 110 L500 190 L600 150 L600 220 Z" fill="url(#m2)" />
      <circle cx="470" cy="62" r="26" fill="#cfc6ff" opacity="0.5" />
      <rect x="380" y="150" width="200" height="2" fill="#927cff" opacity="0.5" />
    </svg>
  )
}

function statusFor(caps: Capability[] | undefined, ids: string[]): string {
  if (!caps) return '…'
  const ok = caps.filter((c) => ids.includes(c.id) && c.status === 'available').length
  return `${ok}/${ids.length} engines ready`
}

export default function HomePage() {
  const { me } = useApp()
  const [showNew, setShowNew] = useState(false)
  const act = useAsync(() => api.activity(), [])
  const caps = useAsync(() => api.capabilities(), [])

  const reloadActivity = act.reload
  useEffect(() => onJobUpdate(() => reloadActivity()), [reloadActivity])

  const capList = caps.data?.capabilities
  const ready = capList?.filter((c) => c.status === 'available') ?? []

  return (
    <div className="page">
      <section className="hero">
        <HeroArt />
        <span className="badge violet" style={{ width: 'fit-content', position: 'relative' }}>AI Kinz Studio 2.0 · Phase 1 preview</span>
        <h1>{greeting()}{me ? `, ${me.username}` : ''}. Make something remarkable.</h1>
        <p>Edit, enhance and generate images and video — processed locally on this computer.</p>
        <div className="hero-actions">
          <Button variant="primary" onClick={() => setShowNew(true)}><Plus size={16} /> New project</Button>
          <Link className="btn" to="/projects"><FolderOpen size={16} /> My projects</Link>
        </div>
      </section>

      <div className="entry-grid">
        <Link to="/image" className="entry image">
          <span className="entry-icon"><ImageIcon size={20} /></span>
          <h3>Image Studio</h3>
          <p>Analyse and enhance images, compare versions and export.</p>
          <div className="entry-foot"><span className="small muted">{statusFor(capList, ['bg_removal', 'upscale', 'torch'])}</span><ArrowRight size={16} /></div>
        </Link>
        <Link to="/video" className="entry video">
          <span className="entry-icon"><Clapperboard size={20} /></span>
          <h3>Video Studio</h3>
          <p>Edit on a multi-track timeline with analysis, Auto Edit, captions, speech-to-text and audio. Exporting a video arrives in M7.</p>
          <div className="entry-foot"><span className="small muted">{statusFor(capList, ['ffmpeg', 'video_analysis', 'captions', 'transcription'])}</span><ArrowRight size={16} /></div>
        </Link>
        <Link to="/generate" className="entry gen">
          <span className="entry-icon"><Sparkles size={20} /></span>
          <h3>AI Generator</h3>
          <p>See which generators work on this machine. Studio generation arrives in Phase 4.</p>
          <div className="entry-foot"><span className="small muted">{statusFor(capList, ['sd', 'cogvideox', 'ken_burns', 'dalle3', 'kling'])}</span><ArrowRight size={16} /></div>
        </Link>
      </div>

      <div className="home-cols">
        <Card title={<><FolderOpen size={17} /> Recent projects</>} action={<Link to="/projects" className="small">View all</Link>}>
          {act.loading ? <LoadingGrid count={4} />
            : act.error ? <ErrorState message={act.error} onRetry={act.reload} />
            : act.data && act.data.projects.length > 0 ? (
              <div className="grid-cards">{act.data.projects.map((p) => <ProjectCard key={p.id} project={p} />)}</div>
            ) : (
              <EmptyState icon={<FolderOpen size={22} />} title="No projects yet"
                action={<Button variant="primary" size="sm" onClick={() => setShowNew(true)}><Plus size={14} /> Create your first project</Button>}>
                Projects keep your originals, versions and exports together. Originals are never overwritten.
              </EmptyState>
            )}
        </Card>

        <div style={{ display: 'grid', gap: 16 }}>
          <Card title={<><ActivityIcon size={17} /> Recent activity</>} action={<Link to="/queue" className="small">Queue</Link>}>
            {act.loading ? <LoadingRows rows={3} />
              : act.data && act.data.jobs.length > 0 ? act.data.jobs.slice(0, 5).map((j) => (
                <div key={j.id} className="activity-row">
                  <span className="activity-icon"><ActivityIcon size={16} /></span>
                  <div>
                    <strong style={{ fontSize: 13 }}>{j.type}</strong>
                    <ProgressBar value={j.progress} tone={j.status === 'completed' ? 'ok' : j.status === 'failed' ? 'err' : undefined} label={`${j.type} progress`} />
                  </div>
                  <div style={{ display: 'grid', justifyItems: 'end', gap: 4 }}>
                    <JobBadge status={j.status} /><span className="small muted">{timeAgo(j.created_at)}</span>
                  </div>
                </div>
              )) : (
                <p className="muted small">No Studio jobs yet. Jobs from the Image and Video Studios appear here.</p>
              )}
          </Card>
          <Card title="This computer" action={<Link to="/models" className="small">Details</Link>}>
            {caps.loading ? <LoadingRows rows={4} height={22} />
              : caps.error ? <ErrorState message={caps.error} onRetry={caps.reload} />
              : (
                <>
                  <p className="small muted" style={{ marginBottom: 8 }}>{ready.length} of {capList?.length} capabilities available</p>
                  {capList?.filter((c) => ['ffmpeg', 'bg_removal', 'torch', 'transcription', 'sd'].includes(c.id)).map((c) => (
                    <div key={c.id} className="cap-row"><span>{c.name}</span><CapabilityBadge status={c.status} /></div>
                  ))}
                </>
              )}
          </Card>
        </div>
      </div>

      {showNew && <NewProjectDialog onClose={() => setShowNew(false)} />}
    </div>
  )
}
