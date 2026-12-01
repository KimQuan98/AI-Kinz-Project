import { ArrowDown, ArrowUp, Info, Trash2 } from 'lucide-react'
import { Button, Switch } from '../../components/ui'
import type { EditPlan, Media, Operation, OpParam, ParamValue, PlanStep } from '../../types/api'

function fmt(p: OpParam, v: ParamValue): string {
  if (typeof v !== 'number') return String(v ?? '')
  const digits = (p.step ?? 1) < 0.1 ? 2 : (p.step ?? 1) < 1 ? 1 : 0
  const s = v.toFixed(digits)
  return p.name === 'ev' && v > 0 ? `+${s}` : s
}

function ParamControl({ op, p, value, onChange, images, disabled }: {
  op: Operation; p: OpParam; value: ParamValue; onChange: (v: ParamValue) => void
  images: Media[]; disabled: boolean
}) {
  const id = `p-${op.id}-${p.name}`
  if (p.kind === 'float' || p.kind === 'int') {
    return (
      <div className="param">
        <label htmlFor={id}>{p.label}</label>
        <input id={id} type="range" min={p.min} max={p.max} step={p.step ?? (p.kind === 'int' ? 1 : 0.01)}
          value={typeof value === 'number' ? value : Number(p.default)} disabled={disabled}
          onChange={(e) => onChange(Number(e.target.value))} />
        <output htmlFor={id}>{fmt(p, value)}</output>
      </div>
    )
  }
  if (p.kind === 'enum') {
    return (
      <div className="param">
        <label htmlFor={id}>{p.label}</label>
        <select id={id} className="select sm" value={String(value)} disabled={disabled}
          onChange={(e) => {
            const choice = (p.choices ?? []).find((c) => String(c) === e.target.value)
            onChange(choice ?? e.target.value)
          }}>
          {(p.choices ?? []).map((c) => <option key={String(c)} value={String(c)}>{String(c).replace('_', '-')}</option>)}
        </select>
      </div>
    )
  }
  if (p.kind === 'color') {
    return (
      <div className="param">
        <label htmlFor={id}>{p.label}</label>
        <input id={id} type="color" value={String(value ?? '#ffffff')} disabled={disabled}
          onChange={(e) => onChange(e.target.value)} />
        <output htmlFor={id}>{String(value)}</output>
      </div>
    )
  }
  return (
    <div className="param">
      <label htmlFor={id}>{p.label}</label>
      <select id={id} className="select sm" value={String(value ?? '')} disabled={disabled}
        onChange={(e) => onChange(e.target.value || null)}>
        <option value="">Choose an image…</option>
        {images.map((m) => <option key={m.id} value={m.id}>{m.filename ?? m.id.slice(0, 8)}</option>)}
      </select>
    </div>
  )
}

/** Which params a step shows (hide ones that do not apply to the chosen mode). */
function visibleParams(op: Operation, step: PlanStep): OpParam[] {
  if (op.id !== 'replace_background') return op.params
  const mode = step.params.mode
  return op.params.filter((p) => p.name === 'mode' || (mode === 'color' && p.name === 'color')
    || (mode === 'blur' && p.name === 'blur') || (mode === 'image' && p.name === 'background_media_id'))
}

export function PlanEditor({ plan, ops, images, disabled, onChange }: {
  plan: EditPlan; ops: Operation[]; images: Media[]; disabled?: boolean
  onChange: (p: EditPlan) => void
}) {
  const byId = new Map(ops.map((o) => [o.id, o]))
  const setStep = (i: number, s: PlanStep) => onChange({ ...plan, steps: plan.steps.map((x, j) => (j === i ? s : x)) })
  const move = (i: number, d: -1 | 1) => {
    const steps = [...plan.steps]
    const j = i + d
    if (j < 0 || j >= steps.length) return
    ;[steps[i], steps[j]] = [steps[j]!, steps[i]!]
    onChange({ ...plan, steps })
  }
  const remove = (i: number) => onChange({ ...plan, steps: plan.steps.filter((_, j) => j !== i) })

  return (
    <div style={{ display: 'grid', gap: 8 }}>
      {plan.steps.map((s, i) => {
        const op = byId.get(s.op)
        if (!op) return null
        return (
          <div key={`${s.op}-${i}`} className={`plan-step ${s.enabled ? '' : 'off'}`}>
            <div className="plan-step-head">
              <Switch checked={s.enabled} label={`Use ${op.label}`} onChange={(on) => setStep(i, { ...s, enabled: on })} />
              <strong>{op.label}</strong>
              <span className="plan-step-tools">
                <Button size="sm" variant="ghost" icon aria-label={`Move ${op.label} up`} disabled={disabled || i === 0} onClick={() => move(i, -1)}><ArrowUp size={13} /></Button>
                <Button size="sm" variant="ghost" icon aria-label={`Move ${op.label} down`} disabled={disabled || i === plan.steps.length - 1} onClick={() => move(i, 1)}><ArrowDown size={13} /></Button>
                <Button size="sm" variant="ghost" icon aria-label={`Remove ${op.label}`} disabled={disabled} onClick={() => remove(i)}><Trash2 size={13} /></Button>
              </span>
            </div>
            {s.reason && <p className="plan-reason"><Info size={12} /> {s.reason}</p>}
            {s.enabled && visibleParams(op, s).map((p) => (
              <ParamControl key={p.name} op={op} p={p} value={s.params[p.name] ?? p.default} images={images}
                disabled={!!disabled}
                onChange={(val) => setStep(i, { ...s, params: { ...s.params, [p.name]: val } })} />
            ))}
          </div>
        )
      })}
    </div>
  )
}

/** A new manual step with the operation's default parameters. */
export function stepFor(op: Operation): PlanStep {
  return {
    op: op.id, enabled: true, reason: 'Added by you.',
    params: Object.fromEntries(op.params.map((p) => [p.name, p.default])),
  }
}
