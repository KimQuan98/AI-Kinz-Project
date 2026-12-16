/**
 * M8 S7-F3 (review correction 1): the one version-numbering rule of Image Studio.
 * A version's number is its place, by creation, among every version of the image that is not deleted for good:
 * the live ones and the removed ones. Removing a version does not renumber the others, and restoring it brings
 * back its number. The strip, the selected-version display, the comparison label, "Removed versions" and the
 * restore announcement all read their numbers from here.
 */
export interface Numbered { id: string; created_at: string }

export function versionNumbers(live: readonly Numbered[], removed: readonly Numbered[]): Map<string, number> {
  const seen = new Set<string>()
  const all = [...live, ...removed].filter((v) => !seen.has(v.id) && seen.add(v.id))
  all.sort((a, b) => a.created_at.localeCompare(b.created_at) || a.id.localeCompare(b.id))
  return new Map(all.map((v, i) => [v.id, i + 1]))
}

/** "V3" or "V3 · Warm": the short name used in the strip, the removed list and the announcement. */
export function shortName(no: number | undefined, label: string | null): string {
  return `V${no ?? '?'}${label ? ` · ${label}` : ''}`
}
