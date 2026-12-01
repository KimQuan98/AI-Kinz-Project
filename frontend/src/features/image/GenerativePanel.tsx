import { Cpu, Plus } from 'lucide-react'
import { useState } from 'react'
import { CapabilityBadge, Button } from '../../components/ui'
import { useAsync } from '../../hooks/useAsync'
import { api } from '../../services/api'
import type { Media, Operation, PlanStep } from '../../types/api'

const NOT_BUILT = ['text_detection', 'text_removal', 'object_removal', 'generative_fill', 'bg_generation']

/** AI model features: what really works here, and what is honestly not built. */
export function GenerativePanel({ ops, images, onAdd }: {
  ops: Operation[]; images: Media[]; onAdd: (step: PlanStep) => void
}) {
  const caps = useAsync(() => api.capabilities(), [])
  const remove = ops.find((o) => o.id === 'remove_background')
  const replace = ops.find((o) => o.id === 'replace_background')
  const [mode, setMode] = useState<'blur' | 'color' | 'image'>('blur')
  const [color, setColor] = useState('#ffffff')
  const [blur, setBlur] = useState(25)
  const [bgId, setBgId] = useState('')
  const pending = (caps.data?.capabilities ?? []).filter((c) => NOT_BUILT.includes(c.id))

  return (
    <div style={{ display: 'grid', gap: 12 }}>
      <p className="small muted">These use a trained segmentation model (U2Net) on this computer. Add one to your plan, then
        preview and apply it like any other edit.</p>

      {remove && (
        <div className={`gen-card ${remove.available ? '' : 'op-off'}`}>
          <div className="gen-card-head"><strong>{remove.label}</strong><span className="badge violet"><Cpu size={11} /> AI model</span></div>
          <p>{remove.available ? remove.description : remove.unavailable_reason}</p>
          {remove.available && (
            <Button size="sm" onClick={() => onAdd({ op: 'remove_background', params: {}, enabled: true, reason: 'Added from Generative.' })}>
              <Plus size={14} /> Add to plan
            </Button>
          )}
        </div>
      )}

      {replace && (
        <div className={`gen-card ${replace.available ? '' : 'op-off'}`}>
          <div className="gen-card-head"><strong>{replace.label}</strong><span className="badge violet"><Cpu size={11} /> AI model</span></div>
          <p>{replace.available ? replace.description : replace.unavailable_reason}</p>
          {replace.available && (
            <>
              <div className="seg" role="radiogroup" aria-label="New background">
                {(['blur', 'color', 'image'] as const).map((m) => (
                  <button key={m} type="button" role="radio" aria-checked={mode === m} className="btn sm"
                    onClick={() => setMode(m)}>{m === 'blur' ? 'Blur' : m === 'color' ? 'Colour' : 'Image'}</button>
                ))}
              </div>
              {mode === 'blur' && (
                <div className="param"><label htmlFor="g-blur">Blur</label>
                  <input id="g-blur" type="range" min={5} max={80} value={blur} onChange={(e) => setBlur(Number(e.target.value))} />
                  <output htmlFor="g-blur">{blur}</output></div>
              )}
              {mode === 'color' && (
                <div className="param"><label htmlFor="g-color">Colour</label>
                  <input id="g-color" type="color" value={color} onChange={(e) => setColor(e.target.value)} />
                  <output htmlFor="g-color">{color}</output></div>
              )}
              {mode === 'image' && (
                images.length === 0
                  ? <p className="small muted">Upload another image to this project to use it as a background.</p>
                  : (
                    <div className="param"><label htmlFor="g-img">Image</label>
                      <select id="g-img" className="select sm" value={bgId} onChange={(e) => setBgId(e.target.value)}>
                        <option value="">Choose…</option>
                        {images.map((m) => <option key={m.id} value={m.id}>{m.filename}</option>)}
                      </select></div>
                  )
              )}
              <Button size="sm" disabled={mode === 'image' && !bgId}
                onClick={() => onAdd({
                  op: 'replace_background', enabled: true, reason: 'Added from Generative.',
                  params: { mode, color, blur, background_media_id: mode === 'image' ? bgId : null },
                })}>
                <Plus size={14} /> Add to plan
              </Button>
            </>
          )}
        </div>
      )}

      <div className="nav-group" style={{ padding: '6px 0 0' }}>Not built yet</div>
      {pending.map((c) => (
        <div key={c.id} className="gen-card op-off">
          <div className="gen-card-head"><strong>{c.name}</strong><CapabilityBadge status={c.status} /></div>
          <p>{c.detail}</p>
        </div>
      ))}
    </div>
  )
}
