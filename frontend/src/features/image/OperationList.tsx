import { Cpu, Plus } from 'lucide-react'
import type { Operation } from '../../types/api'
import { Button } from '../../components/ui'

const GROUPS: [Operation['group'], string][] = [
  ['tone', 'Light & tone'], ['colour', 'Colour'], ['detail', 'Detail'],
  ['ai', 'AI models'], ['privacy', 'Privacy'], ['geometry', 'Size & crop'],
]

/** The real operation registry, grouped, with honest availability. */
export function OperationList({ ops, onAdd }: { ops: Operation[]; onAdd?: (op: Operation) => void }) {
  return (
    <div style={{ display: 'grid', gap: 14 }}>
      {GROUPS.map(([g, title]) => {
        const items = ops.filter((o) => o.group === g)
        if (items.length === 0) return null
        return (
          <div key={g} style={{ display: 'grid', gap: 6 }}>
            <div className="nav-group" style={{ padding: 0 }}>{title}</div>
            {items.map((o) => (
              <div key={o.id} className={`op-row ${o.available ? '' : 'op-off'}`}>
                <div>
                  <strong>{o.label}</strong>
                  <p>{o.available ? o.description : o.unavailable_reason}</p>
                  <p className="op-engine">{o.ai_model && <Cpu size={11} />} {o.engine}</p>
                </div>
                {o.available
                  ? onAdd && <Button size="sm" aria-label={`Add ${o.label}`} onClick={() => onAdd(o)}><Plus size={14} /> Add</Button>
                  : <span className="badge warn">Unavailable</span>}
              </div>
            ))}
          </div>
        )
      })}
    </div>
  )
}
