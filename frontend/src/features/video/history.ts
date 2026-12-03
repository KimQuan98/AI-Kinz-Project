// Undo grouping (PHASE3_M6_PLAN §7.2): consecutive keyboard nudges of the same
// selection within one second form one undo step.

export const GROUP_WINDOW_MS = 1000

export interface LastEdit { group: string | null; at: number }

/** True when this edit should replace the previous one in the undo history
 *  instead of adding a new step. */
export function mergesWith(last: LastEdit | null, group: string | null | undefined, now: number,
  windowMs = GROUP_WINDOW_MS): boolean {
  return !!group && !!last && last.group === group && now - last.at <= windowMs
}
