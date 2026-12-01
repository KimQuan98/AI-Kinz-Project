// Thin client for the real Flask /api/v2 routes. All API logic lives here,
// not in components. Session cookies carry auth; state-changing requests
// carry the CSRF token in a header.
import type {
  Activity, CapabilityReport, EditPlan, ExportOptions, ImageAnalysis, Job, Me, Media, ModelStatus, Operation, Project, ProjectKind, Settings,
  VersionsResponse,
} from '../types/api'

export class ApiError extends Error {
  readonly status: number
  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

let csrfToken: string | null = null

async function fetchCsrf(): Promise<string> {
  const r = await fetch('/api/v2/csrf', { credentials: 'same-origin' })
  if (r.status === 401) redirectToLogin()
  const body = (await r.json()) as { token: string }
  csrfToken = body.token
  return csrfToken
}

export function redirectToLogin(): void {
  const next = window.location.pathname + window.location.search
  window.location.assign(`/login?next=${encodeURIComponent(next)}`)
}

type Method = 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE'

async function request<T>(method: Method, url: string, body?: unknown, retried = false): Promise<T> {
  const headers: Record<string, string> = {}
  let payload: BodyInit | undefined
  if (method !== 'GET') headers['X-CSRFToken'] = csrfToken ?? (await fetchCsrf())
  if (body instanceof FormData) payload = body
  else if (body !== undefined) {
    headers['Content-Type'] = 'application/json'
    payload = JSON.stringify(body)
  }
  let r: Response
  try {
    r = await fetch(url, { method, headers, body: payload, credentials: 'same-origin' })
  } catch {
    throw new ApiError(0, 'Cannot reach the local AI Kinz server. Is it running?')
  }
  if (r.status === 401) {
    redirectToLogin()
    throw new ApiError(401, 'Login required')
  }
  const data = (await r.json().catch(() => ({}))) as { error?: string }
  if (r.status === 400 && !retried && /CSRF/i.test(data.error ?? '')) {
    csrfToken = null
    return request<T>(method, url, body, true)
  }
  if (!r.ok) throw new ApiError(r.status, data.error ?? `Request failed (${r.status})`)
  return data as T
}

/** POST JSON, receive a binary body (e.g. a preview image). */
async function requestBlob(url: string, body: unknown, retried = false): Promise<Blob> {
  const headers: Record<string, string> = {
    'Content-Type': 'application/json',
    'X-CSRFToken': csrfToken ?? (await fetchCsrf()),
  }
  let r: Response
  try {
    r = await fetch(url, { method: 'POST', headers, body: JSON.stringify(body), credentials: 'same-origin' })
  } catch {
    throw new ApiError(0, 'Cannot reach the local AI Kinz server. Is it running?')
  }
  if (r.status === 401) {
    redirectToLogin()
    throw new ApiError(401, 'Login required')
  }
  if (!r.ok) {
    const data = (await r.json().catch(() => ({}))) as { error?: string }
    if (r.status === 400 && !retried && /CSRF/i.test(data.error ?? '')) {
      csrfToken = null
      return requestBlob(url, body, true)
    }
    throw new ApiError(r.status, data.error ?? `Request failed (${r.status})`)
  }
  return r.blob()
}

export const api = {
  me: () => request<Me>('GET', '/api/v2/me'),
  capabilities: (refresh = false) =>
    request<CapabilityReport>('GET', `/api/v2/capabilities${refresh ? '?refresh=1' : ''}`),
  activity: () => request<Activity>('GET', '/api/v2/activity'),

  projects: (q = '', kind: ProjectKind | '' = '') => {
    const p = new URLSearchParams()
    if (q) p.set('q', q)
    if (kind) p.set('kind', kind)
    return request<{ projects: Project[] }>('GET', `/api/v2/projects?${p}`)
  },
  project: (id: string) => request<{ project: Project; media: Media[] }>('GET', `/api/v2/projects/${id}`),
  createProject: (name: string, kind: ProjectKind) =>
    request<{ project: Project }>('POST', '/api/v2/projects', { name, kind }),
  renameProject: (id: string, name: string) =>
    request<{ project: Project }>('PATCH', `/api/v2/projects/${id}`, { name }),
  deleteProject: (id: string) => request<{ ok: true }>('DELETE', `/api/v2/projects/${id}`),

  uploadMedia: (projectId: string, file: File) => {
    const fd = new FormData()
    fd.append('file', file)
    return request<{ media: Media }>('POST', `/api/v2/projects/${projectId}/media`, fd)
  },
  removeMedia: (id: string) => request<{ ok: true }>('DELETE', `/api/v2/media/${id}`),

  jobs: (status = '') => request<{ jobs: Job[] }>('GET', `/api/v2/jobs${status ? `?status=${status}` : ''}`),
  cancelJob: (id: string) => request<{ ok: true; status: string }>('POST', `/api/v2/jobs/${id}/cancel`),
  retryJob: (id: string) => request<{ ok: true; job_id: string }>('POST', `/api/v2/jobs/${id}/retry`),

  settings: () => request<{ settings: Settings }>('GET', '/api/v2/settings'),

  // Image Studio
  imageOperations: () => request<{ operations: Operation[] }>('GET', '/api/v2/image/operations'),
  analyze: (mediaId: string, refresh = false) =>
    request<{ analysis: ImageAnalysis }>('POST', `/api/v2/media/${mediaId}/analyze`, refresh ? { refresh: true } : {}),
  analysis: (mediaId: string) => request<{ analysis: ImageAnalysis | null }>('GET', `/api/v2/media/${mediaId}/analysis`),
  preview: (mediaId: string, plan: EditPlan) => requestBlob(`/api/v2/media/${mediaId}/preview`, { plan }),
  applyEdits: (mediaId: string, plan: EditPlan, label?: string) =>
    request<{ job: Job }>('POST', `/api/v2/media/${mediaId}/edits`, { plan, ...(label ? { label } : {}) }),
  versions: (mediaId: string) => request<VersionsResponse>('GET', `/api/v2/media/${mediaId}/versions`),
  renameVersion: (id: string, label: string) =>
    request<{ ok: true; label: string }>('PATCH', `/api/v2/versions/${id}`, { label }),
  deleteVersion: (id: string) => request<{ ok: true }>('DELETE', `/api/v2/versions/${id}`),
  exportImage: (mediaId: string, opts: ExportOptions) =>
    request<{ job: Job }>('POST', `/api/v2/media/${mediaId}/export`, opts),
  recommendPlan: (mediaId: string) =>
    request<{ plan: EditPlan; summary: ImageAnalysis['summary'] }>('POST', `/api/v2/media/${mediaId}/plan`),
  models: () => request<{ models: ModelStatus[] }>('GET', '/api/v2/models'),
  downloadModel: (name: string) =>
    request<{ ok: true; started: boolean; model: ModelStatus }>('POST', `/api/v2/models/${name}/download`),
  saveSettings: (s: Partial<Settings>) => request<{ settings: Settings }>('PUT', '/api/v2/settings', s),
}
