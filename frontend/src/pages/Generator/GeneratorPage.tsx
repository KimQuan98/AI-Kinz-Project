import { Film, Image as ImageIcon, ImagePlus, Sparkles, Wand2 } from 'lucide-react'
import { useState } from 'react'
import { ErrorState, LoadingRows, UnavailableNotice } from '../../components/states'
import { Button, Card, CapabilityBadge, PageHeading } from '../../components/ui'
import { useAsync } from '../../hooks/useAsync'
import { api } from '../../services/api'
import type { Capability } from '../../types/api'

type Mode = 't2i' | 'i2i' | 't2v' | 'i2v'

// Which real providers back each mode (generator.py). Text-to-video and
// image-to-image have none, so they are shown as not implemented.
const MODES: { id: Mode; label: string; hint: string; icon: typeof ImageIcon; providers: string[] }[] = [
  { id: 't2i', label: 'Text to Image', hint: 'Describe an image', icon: ImageIcon, providers: ['sd', 'dalle3'] },
  { id: 'i2i', label: 'Image to Image', hint: 'Transform a picture', icon: ImagePlus, providers: ['image_to_image'] },
  { id: 't2v', label: 'Text to Video', hint: 'Describe a scene', icon: Film, providers: ['text_to_video'] },
  { id: 'i2v', label: 'Image to Video', hint: 'Animate a picture', icon: Wand2, providers: ['ken_burns', 'cogvideox', 'kling'] },
]

export default function GeneratorPage() {
  const [mode, setMode] = useState<Mode>('t2i')
  const caps = useAsync(() => api.capabilities(), [])
  const byId = new Map<string, Capability>((caps.data?.capabilities ?? []).map((c) => [c.id, c]))
  const current = MODES.find((m) => m.id === mode)!

  return (
    <div className="page">
      <PageHeading title="AI Generator" subtitle="Create images and videos from text or existing pictures." />
      <UnavailableNotice title="Generating inside the Studio arrives in Phase 4">
        This screen already shows which generators really work on this computer. To generate today, use the
        Generate tab in the <a href="/">original app</a> (Stable Diffusion, slideshow, Ken Burns, CogVideoX and Kling).
      </UnavailableNotice>

      <div className="gen-layout">
        <Card title="Generation mode">
          <div className="mode-grid" role="group" aria-label="Generation mode">
            {MODES.map(({ id, label, hint, icon: Icon }) => (
              <button key={id} type="button" className="mode" aria-pressed={mode === id} onClick={() => setMode(id)}>
                <strong><Icon size={16} /> {label}</strong>
                <span className="small muted">{hint}</span>
              </button>
            ))}
          </div>
          <div className="field" style={{ marginTop: 16 }}>
            <label htmlFor="gen-prompt">Prompt</label>
            <textarea id="gen-prompt" className="textarea" disabled placeholder="Prompt input is enabled in Phase 4" />
          </div>
          <div style={{ marginTop: 14 }}>
            <Button variant="primary" disabled style={{ width: '100%' }}><Sparkles size={16} /> Generate · Phase 4</Button>
          </div>
        </Card>

        <Card title={`Providers for ${current.label}`}>
          {caps.loading ? <LoadingRows rows={3} />
            : caps.error ? <ErrorState message={caps.error} onRetry={caps.reload} />
            : current.providers.map((pid) => {
              const c = byId.get(pid)
              return c ? (
                <div key={pid} className="provider-row">
                  <div><strong style={{ fontSize: 13.5 }}>{c.name}</strong><p className="small muted">{c.detail}</p></div>
                  <CapabilityBadge status={c.status} />
                </div>
              ) : null
            })}
          <p className="small muted" style={{ marginTop: 12 }}>
            Cloud providers (DALL·E 3, Kling) stay disabled in the Studio until API keys can be stored securely in
            Windows Credential Manager. Keys are never kept in the browser.
          </p>
        </Card>
      </div>
    </div>
  )
}
