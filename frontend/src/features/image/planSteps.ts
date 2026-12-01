import type { Operation, PlanStep } from '../../types/api'

/** A new manual step with the operation's default parameters. */
export function stepFor(op: Operation): PlanStep {
  return {
    op: op.id, enabled: true, reason: 'Added by you.',
    params: Object.fromEntries(op.params.map((p) => [p.name, p.default])),
  }
}
