// Thin client for the real Flask /api/v2 routes. All API logic lives here,
// not in components. Session cookies carry auth; state-changing requests
// carry the CSRF token in a header.
import type {
  Activity, CapabilityReport, EditPlan, ExportOptions, ImageAnalysis, Job, Me, Media, MediaUsage, ModelStatus, Operation, Project, ProjectKind,
  ImageVersion, RemovedMedia, Settings,
  VersionsResponse,
} from '../types/api'
import type {
  AnalysisState, ApplyReport, FontManifest, MediaMetadata, ParsedCaptions, PlanGoal, PlanJob, PlanPreview, PlanRecord, PrepareStatus, RevisionInfo, SaveResult,
  SequenceFull, SequenceSummary, SequenceSettings, Timeline, CueRules, ProposedCues, TranscribeRequest, TranscriptionStatus, TranscriptSession, TranscriptState,
  RenderEntry, RenderFormats, RenderSettings, StabiliseState,
} from '../types/video'
import type { DuckResult } from '../features/video/duck'

export class ApiError extends Error {
  readonly status: number
  /** The parsed JSON error body (e.g. the current sequence on a 409 conflict). */
  readonly body: Record<string, unknown>
  constructor(status: number, message: string, body: Record<string, unknown> = {}) {
    super(message)
    this.status = status
    this.body = body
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

/**
 * Sign out with a CSRF-protected POST (M8 S1): /logout no longer accepts GET,
 * so a cross-site link or image cannot end the session.
 */
export async function signOut(retried = false): Promise<void> {
  const token = csrfToken ?? (await fetchCsrf())
  let r: Response
  try {
    r = await fetch('/logout', { method: 'POST', headers: { 'X-CSRFToken': token }, credentials: 'same-origin' })
  } catch {
    throw new ApiError(0, 'Cannot reach the local AI Kinz server. Is it running?')
  }
  if (r.status === 400 && !retried) {
    csrfToken = null
    return signOut(true)
  }
  if (!r.ok) throw new ApiError(r.status, `Sign out failed (${r.status})`)
  csrfToken = null
  window.location.assign('/login')
}

type Method = 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE'

// perfMark (M8 S3, Q15): when given, `<perfMark>:start` and `<perfMark>:end` user-timing marks
// bracket the JSON serialisation of the body, for the performance harness. Only the latest pair is
// kept. Nothing else changes.
async function request<T>(method: Method, url: string, body?: unknown, retried = false, perfMark?: string): Promise<T> {
  const headers: Record<string, string> = {}
  let payload: BodyInit | undefined
  if (method !== 'GET') headers['X-CSRFToken'] = csrfToken ?? (await fetchCsrf())
  if (body instanceof FormData) payload = body
  else if (body !== undefined) {
    headers['Content-Type'] = 'application/json'
    if (perfMark) {
      performance.clearMarks(`${perfMark}:start`)
      performance.clearMarks(`${perfMark}:end`)
      performance.mark(`${perfMark}:start`)
    }
    payload = JSON.stringify(body)
    if (perfMark) performance.mark(`${perfMark}:end`)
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
    return request<T>(method, url, body, true, perfMark)
  }
  if (!r.ok) throw new ApiError(r.status, data.error ?? `Request failed (${r.status})`, data as Record<string, unknown>)
  return data as T
}

export interface UploadProgress {
  loaded: number          // bytes sent so far
  total: number           // bytes in the file (multipart body)
  done: boolean           // every byte sent; the server is now checking the file
}

/**
 * Upload with real progress. `fetch` cannot report upload progress, so this
 * uses XMLHttpRequest. Pass an AbortSignal to cancel; the promise then
 * rejects with ApiError(0, 'Upload cancelled').
 */
function uploadWithProgress<T>(url: string, form: FormData, onProgress?: (p: UploadProgress) => void,
  signal?: AbortSignal, retried = false): Promise<T> {
  return (async () => {
    const token = csrfToken ?? (await fetchCsrf())
    return new Promise<T>((resolve, reject) => {
      const xhr = new XMLHttpRequest()
      xhr.open('POST', url)
      xhr.withCredentials = true
      xhr.setRequestHeader('X-CSRFToken', token)
      xhr.responseType = 'text'
      let total = 0
      xhr.upload.onprogress = (e) => {
        if (!e.lengthComputable) return
        total = e.total
        onProgress?.({ loaded: e.loaded, total: e.total, done: false })
      }
      // Every byte is sent: the server now checks (decodes) the file before answering.
      xhr.upload.onload = () => onProgress?.({ loaded: total, total, done: true })
      xhr.onerror = () => reject(new ApiError(0, 'Cannot reach the local AI Kinz server. Is it running?'))
      xhr.onabort = () => reject(new ApiError(0, 'Upload cancelled'))
      xhr.onload = () => {
        let data: Record<string, unknown> = {}
        try { data = JSON.parse(xhr.responseText || '{}') as Record<string, unknown> } catch { /* not JSON */ }
        if (xhr.status === 401) { redirectToLogin(); reject(new ApiError(401, 'Login required')); return }
        const msg = typeof data.error === 'string' ? data.error : ''
        if (xhr.status === 400 && !retried && /CSRF/i.test(msg)) {
          csrfToken = null
          uploadWithProgress<T>(url, form, onProgress, signal, true).then(resolve, reject)
          return
        }
        if (xhr.status === 413) { reject(new ApiError(413, 'This file is larger than the upload limit.')); return }
        if (xhr.status < 200 || xhr.status >= 300) {
          reject(new ApiError(xhr.status, msg || `Upload failed (${xhr.status})`, data)); return
        }
        resolve(data as T)
      }
      if (signal) {
        if (signal.aborted) { reject(new ApiError(0, 'Upload cancelled')); return }
        signal.addEventListener('abort', () => xhr.abort(), { once: true })
      }
      xhr.send(form)
    })
  })()
}

export interface SaveTimelineBody {
  base_revision: number
  timeline: Timeline
  reason: 'autosave' | 'manual' | 'keep_mine'
  label?: string
  tab: string
}

/**
 * Last-chance save when the tab is hidden or closed. `keepalive` lets the
 * request outlive the page, but browsers may still drop it, so callers treat
 * it as best-effort — never as a confirmed save.
 */
export function saveTimelineOnExit(sequenceId: string, body: SaveTimelineBody): void {
  if (!csrfToken) return
  try {
    void fetch(`/api/v2/sequences/${sequenceId}/timeline`, {
      method: 'PUT', keepalive: true, credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrfToken },
      body: JSON.stringify(body),
    }).catch(() => undefined)
  } catch { /* best-effort */ }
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

function sessionQuery(s?: TranscriptSession): string {
  return s ? `?sequence_id=${encodeURIComponent(s.sequence_id)}&caption_track_id=${encodeURIComponent(s.caption_track_id)}` : ''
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
  purgeProject: (id: string) =>
    request<{ ok: true; freed_bytes: number; pending_files: number }>('DELETE', `/api/v2/projects/${id}?permanent=1`),

  uploadMedia: (projectId: string, file: File, onProgress?: (p: UploadProgress) => void, signal?: AbortSignal) => {
    const fd = new FormData()
    fd.append('file', file)
    return uploadWithProgress<{ media: Media }>(`/api/v2/projects/${projectId}/media`, fd, onProgress, signal)
  },
  removeMedia: (id: string) => request<{ ok: true }>('DELETE', `/api/v2/media/${id}`),
  mediaUsage: (id: string) => request<MediaUsage>('GET', `/api/v2/media/${id}/usage`),
  purgeMedia: (id: string) =>
    request<{ ok: true; deleted: number; freed_bytes: number; pending_files: number }>('DELETE', `/api/v2/media/${id}?permanent=1`),
  removedMedia: (projectId: string) => request<{ media: RemovedMedia[] }>('GET', `/api/v2/projects/${projectId}/removed`),
  restoreMedia: (id: string) => request<{ media: Media }>('POST', `/api/v2/media/${id}/restore`),

  jobs: (status = '') => request<{ jobs: Job[] }>('GET', `/api/v2/jobs${status ? `?status=${status}` : ''}`),
  cancelJob: (id: string) => request<{ ok: true; status: string }>('POST', `/api/v2/jobs/${id}/cancel`),
  // A render is retried as the same job (same_job, 200); other types get a new attempt row (201).
  retryJob: (id: string) => request<{ ok: true; job_id: string; same_job?: boolean; job?: Job }>('POST', `/api/v2/jobs/${id}/retry`),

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
  restoreVersion: (id: string) => request<{ version: ImageVersion }>('POST', `/api/v2/versions/${id}/restore`),
  exportImage: (mediaId: string, opts: ExportOptions) =>
    request<{ job: Job }>('POST', `/api/v2/media/${mediaId}/export`, opts),
  recommendPlan: (mediaId: string) =>
    request<{ plan: EditPlan; summary: ImageAnalysis['summary'] }>('POST', `/api/v2/media/${mediaId}/plan`),
  models: () => request<{ models: ModelStatus[] }>('GET', '/api/v2/models'),
  downloadModel: (name: string) =>
    request<{ ok: true; started: boolean; model: ModelStatus }>('POST', `/api/v2/models/${name}/download`),
  saveSettings: (s: Partial<Settings>) => request<{ settings: Settings }>('PUT', '/api/v2/settings', s),

  // Video Studio — sequences (persistent timelines)
  sequences: (projectId: string) =>
    request<{ sequences: SequenceSummary[] }>('GET', `/api/v2/projects/${projectId}/sequences`),
  createSequence: (projectId: string, name: string, settings?: Partial<SequenceSettings>) =>
    request<SequenceFull>('POST', `/api/v2/projects/${projectId}/sequences`, { name, ...(settings ? { settings } : {}) }),
  sequence: (id: string) => request<SequenceFull>('GET', `/api/v2/sequences/${id}`),
  saveTimeline: (id: string, body: SaveTimelineBody) =>
    request<SaveResult>('PUT', `/api/v2/sequences/${id}/timeline`, body, false,
      body.reason === 'autosave' ? 'autosave:serialise' : undefined),
  renameSequence: (id: string, name: string) =>
    request<{ sequence: SequenceSummary }>('PATCH', `/api/v2/sequences/${id}`, { name }),
  deleteSequence: (id: string) => request<{ ok: true }>('DELETE', `/api/v2/sequences/${id}`),
  duplicateSequence: (id: string, name?: string) =>
    request<SequenceFull>('POST', `/api/v2/sequences/${id}/duplicate`, name ? { name } : {}),
  revisions: (id: string) =>
    request<{ current: number; revisions: RevisionInfo[] }>('GET', `/api/v2/sequences/${id}/revisions`),
  restoreRevision: (id: string, revision: number, baseRevision: number, tab: string) =>
    request<SaveResult>('POST', `/api/v2/sequences/${id}/restore`, { revision, base_revision: baseRevision, tab }),

  // Captions without transcription (M6 S2)
  captionFonts: () => request<FontManifest>('GET', '/api/v2/video/fonts'),
  /** Parse one of the project's subtitle files (nothing is written). */
  parseCaptions: (sequenceId: string, mediaId: string) =>
    request<ParsedCaptions>('POST', `/api/v2/sequences/${sequenceId}/captions/parse`, { media_id: mediaId }),
  captionExportUrl: (sequenceId: string, trackId: string, format: 'srt' | 'vtt', revision: number) =>
    `/api/v2/sequences/${sequenceId}/captions/${encodeURIComponent(trackId)}.${format}?revision=${revision}`,

  projectDerivatives: (projectId: string) =>
    request<{ media: Record<string, PrepareStatus> }>('GET', `/api/v2/projects/${projectId}/derivatives`),
  mediaDerivatives: (id: string) => request<PrepareStatus>('GET', `/api/v2/media/${id}/derivatives`),
  prepareMedia: (id: string) => request<PrepareStatus & { job_id: string }>('POST', `/api/v2/media/${id}/prepare`),
  videoAnalysis: (id: string) => request<AnalysisState>('GET', `/api/v2/media/${id}/video-analysis`),
  /** M6 S3: the file's sound as a new audio file in the same project (202 → a job). */
  extractAudio: (id: string) =>
    request<{ job: { id: string; status: string; progress: number; step: string | null; error: string | null; output_media_id: string | null }; job_id: string }>('POST', `/api/v2/media/${id}/extract-audio`, {}),
  /** M6 S3: the server's analysis-based ducking envelope of a saved revision. */
  duckEnvelope: (sequenceId: string, revision?: number) =>
    request<DuckResult & { revision: number }>('GET', `/api/v2/sequences/${sequenceId}/duck-envelope${revision ? `?revision=${revision}` : ''}`),
  videoAnalyze: (id: string, force = false) =>
    request<AnalysisState & { cached: boolean; job_id?: string }>('POST', `/api/v2/media/${id}/video-analyze${force ? '?force=1' : ''}`),
  /** Clear the cached analysis (cancels a waiting/running one); never the file. */
  clearVideoAnalysis: (id: string) =>
    request<AnalysisState & { cleared: number; cancelled_jobs: { id: string; status: string }[] }>('DELETE', `/api/v2/media/${id}/video-analysis`),
  mediaMetadata: (id: string) => request<MediaMetadata>('GET', `/api/v2/media/${id}/metadata`),

  // Transcription (M6 S4): a job per request; the stored transcript feeds caption generation
  transcription: () => request<TranscriptionStatus>('GET', '/api/v2/video/transcription'),
  /** 202 → a job; 200 → the stored transcript of the same request (cached). */
  transcribe: (id: string, body: TranscribeRequest) =>
    request<TranscriptState & { cached: boolean; job_id?: string }>('POST', `/api/v2/media/${id}/transcribe`, body),
  /** With a session, only that caption track's transcript and job (a new track has none). */
  transcript: (id: string, session?: TranscriptSession) =>
    request<TranscriptState>('GET', `/api/v2/media/${id}/transcript${sessionQuery(session)}`),
  /** Cancels the transcription jobs and deletes the transcripts (one transaction) of the file, or with a
   *  session of that caption track only; never the file. */
  clearTranscript: (id: string, session?: TranscriptSession) =>
    request<TranscriptState & { cleared: number; cancelled_jobs: { id: string; status: string }[] }>('DELETE',
      `/api/v2/media/${id}/transcript${sessionQuery(session)}`),
  /** Proposed cues and a report; nothing is written. */
  captionsFromTranscript: (sequenceId: string, body: { base_revision: number; audio_track_id: string; caption_track_id: string;
    media_id: string; rules: Partial<CueRules> | null; range?: [number, number]; transcript_id?: string }) =>
    request<ProposedCues>('POST', `/api/v2/sequences/${sequenceId}/captions/from-transcript`, body),
  removeSupersededModel: (name: string) =>
    request<{ ok: true; removed: number; model: ModelStatus }>('POST', `/api/v2/models/${name}/remove-superseded`),

  // Auto Edit (M5): plans are made by the video.plan job and applied as a new revision
  createPlan: (sequenceId: string, goal: PlanGoal, params: Record<string, unknown>, baseRevision: number) =>
    request<{ plan: PlanRecord | null; job_id?: string }>('POST', `/api/v2/sequences/${sequenceId}/plans`,
      { goal, params, base_revision: baseRevision }),
  planPreflight: (sequenceId: string, goal: PlanGoal, params: Record<string, unknown>) =>
    request<{ revision: number; needs_analysis: string[]; code: string | null; error: string | null }>('GET',
      `/api/v2/sequences/${sequenceId}/plan-preflight?goal=${goal}&params=${encodeURIComponent(JSON.stringify(params))}`),
  plans: (sequenceId: string) =>
    request<{ plans: PlanRecord[]; jobs: PlanJob[] }>('GET', `/api/v2/sequences/${sequenceId}/plans`),
  previewPlan: (planId: string, enabled: string[]) =>
    request<PlanPreview>('POST', `/api/v2/plans/${planId}/preview`, { enabled }),
  applyPlan: (planId: string, enabled: string[], baseRevision: number, tab: string) =>
    request<{ revision: number; previous_revision: number; report: ApplyReport }>('POST', `/api/v2/plans/${planId}/apply`,
      { enabled, base_revision: baseRevision, confirm: true, tab }),
  discardPlan: (planId: string) => request<{ ok: true }>('POST', `/api/v2/plans/${planId}/discard`),
  planSequences: (planId: string, suggestions: string[]) =>
    request<{ sequences: { id: string; name: string; duration_us: number; op: string }[] }>('POST',
      `/api/v2/plans/${planId}/sequences`, { suggestions }),
  // ── M7: rendering ──
  /** Formats, presets and limits for the Render dialog (the server re-checks everything). */
  renderFormats: () => request<RenderFormats>('GET', '/api/v2/video/render-formats'),
  /** Render a saved revision into the project's exports (202 → a heavy-lane job). */
  startRender: (sequenceId: string, revision: number, settings: RenderSettings) =>
    request<{ job_id: string; job: Job; settings: RenderSettings }>('POST', `/api/v2/sequences/${sequenceId}/render`, { revision, settings }),
  renders: (sequenceId: string) => request<{ renders: RenderEntry[] }>('GET', `/api/v2/sequences/${sequenceId}/renders`),
  deleteRenders: (sequenceId: string, jobIds: string[]) =>
    request<{ ok: true; deleted: string[]; files_deleted: number; freed_bytes: number; pending_files: number }>(
      'POST', `/api/v2/sequences/${sequenceId}/renders/delete`, { job_ids: jobIds }),
  /** Rendered preview of a saved revision (202 → a light-lane job whose result names the file). */
  startPreview: (sequenceId: string, revision: number, range?: { in_us: number; out_us: number }) =>
    request<{ job_id: string; job: Job }>('POST', `/api/v2/sequences/${sequenceId}/preview`, range ? { revision, range } : { revision }),
  job: (id: string) => request<{ job: Job & { result?: Record<string, unknown> | null } }>('GET', `/api/v2/jobs/${id}`),
  /** A stabilised copy of a video, as a new version of it (never changes the original). */
  stabilize: (mediaId: string) => request<{ job_id: string; job: Job }>('POST', `/api/v2/media/${mediaId}/stabilize`, {}),
  stabilizeStatus: (mediaId: string) => request<StabiliseState>('GET', `/api/v2/media/${mediaId}/stabilize`),
}
