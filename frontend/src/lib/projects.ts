import type { Project, ProjectKind } from '../types/api'

export const KIND_LABEL: Record<ProjectKind, string> = {
  image: 'Image project', video: 'Video project', generation: 'AI generation', mixed: 'Mixed media',
}

/** Which studio a project opens in. */
export function studioPath(p: Project): string {
  const base = p.kind === 'video' ? '/video' : p.kind === 'generation' ? '/generate' : '/image'
  return `${base}?project=${p.id}`
}
