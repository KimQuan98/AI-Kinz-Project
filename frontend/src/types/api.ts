// Shapes returned by the Flask /api/v2 blueprint (studio_api/api.py).

export type ProjectKind = 'image' | 'video' | 'generation' | 'mixed'
export type MediaType = 'image' | 'video' | 'audio' | 'subtitle'
export type JobStatus =
  | 'queued' | 'validating' | 'scheduled' | 'processing'
  | 'completed' | 'failed' | 'cancelled' | 'interrupted'

export interface Me {
  id: number
  username: string
  data_dir: string
  worker_running: boolean
}

export interface Project {
  id: string
  name: string
  kind: ProjectKind
  cover_media_id: string | null
  cover_url: string | null
  created_at: string
  updated_at: string
  media_count?: number
}

export interface Media {
  id: string
  project_id: string | null
  role: string
  media_type: MediaType
  has_video: boolean
  has_audio: boolean
  /** Channels of the first audio stream (M6 S3; null when unknown). */
  audio_channels?: number | null
  filename: string | null
  mime: string | null
  size_bytes: number
  width: number | null
  height: number | null
  duration_s: number | null
  created_at: string
  url: string
}

/** What "Delete permanently" would remove, and what blocks it. */
export interface MediaUsage {
  items: number
  versions: number
  size_bytes: number
  sequences: { id: string; name: string }[]
  active_jobs: number
}

export interface RemovedMedia extends Media {
  removed_at: string
}

export interface Job {
  id: string
  project_id: string | null
  type: string
  status: JobStatus
  progress: number
  current_step: string | null
  output_media_id: string | null
  error_summary: string | null
  attempt: number
  retry_of_job_id: string | null
  created_at: string
  updated_at: string
  started_at: string | null
  finished_at: string | null
  cancel_requested: boolean
  retry_safe: boolean
}

export type CapabilityStatus = 'available' | 'untested' | 'missing' | 'disabled' | 'not_implemented'

export interface Capability {
  id: string
  name: string
  category: string
  status: CapabilityStatus
  detail: string
  phase: number | null
}

export interface Hardware {
  os: string
  cpu: string
  cpu_threads: number | null
  ram_gb: number | null
  gpu: string | null
  disk_free_gb: number | null
  data_dir: string
}

export interface CapabilityReport {
  capabilities: Capability[]
  hardware: Hardware
  checked_at: number
}

export interface Settings {
  language: 'en' | 'zh' | 'es' | 'ms'
  confirm_before_delete: boolean
  reduce_motion: boolean
  default_project_kind: ProjectKind
}

export interface Activity {
  projects: Project[]
  jobs: Job[]
  job_counts: Partial<Record<JobStatus, number>>
}

// ── Image Studio (Phase 2) ──────────────────────────────────────────────

export type ParamKind = 'float' | 'int' | 'enum' | 'color' | 'media'

export interface OpParam {
  name: string
  kind: ParamKind
  default: number | string | null
  label: string
  min?: number
  max?: number
  step?: number
  choices?: (string | number)[]
  required?: boolean
}

export interface Operation {
  id: string
  label: string
  group: 'tone' | 'colour' | 'detail' | 'geometry' | 'ai' | 'privacy'
  description: string
  engine: string
  ai_model: boolean
  heavy: boolean
  adds_alpha: boolean
  changes_size: boolean
  params: OpParam[]
  available: boolean
  unavailable_reason: string | null
}

export interface ModelStatus {
  name: string
  title: string
  purpose: string
  size_bytes: number
  license: string
  installed: boolean
  state: 'installed' | 'not_installed' | 'downloading' | 'failed'
  progress: number
  error: string | null
  /** Whisper bundles (M6 S4): several files under one canonical digest. */
  kind?: 'bundle'
  engine?: string
  digest?: string
  default?: boolean
  /** Folders of this bundle with an older digest: never used, removable. */
  superseded?: string[]
}

export type Severity = 'good' | 'info' | 'minor' | 'major'

export interface Finding {
  id: string
  category: 'exposure' | 'contrast' | 'colour' | 'sharpness' | 'noise' | 'resolution' | 'content'
  severity: Severity
  title: string
  detail: string
  metric: Record<string, unknown>
  confidence: number
}

export interface ImageAnalysis {
  analyzer_version: number
  width: number
  height: number
  has_alpha: boolean
  faces: number | null
  findings: Finding[]
  summary: { issues: number; major: number; headline: string }
  source: { format: string; mode: string; bit_depth: number; jpeg_quality: number | null; icc_profile: boolean }
}

export type ParamValue = number | string | null

export interface PlanStep {
  op: string
  params: Record<string, ParamValue>
  enabled: boolean
  reason: string
  finding?: string
}

export interface EditPlan {
  version: 1
  steps: PlanStep[]
  notes: string[]
}

export interface ImageVersion {
  id: string
  label: string | null
  created_at: string
  parent_version_id: string | null
  job_id: string | null
  plan: EditPlan
  media: Media
}

export interface ExportMedia extends Media {
  parent_media_id: string
}

/** M8 S7-F3: a version removed from the project whose file is kept; it can be restored. */
export interface RemovedVersion extends ImageVersion {
  removed_at: string
}

export interface VersionsResponse {
  original: Media
  versions: ImageVersion[]
  removed_versions: RemovedVersion[]
  exports: ExportMedia[]
  jobs: Job[]
}

export interface ExportOptions {
  format: 'jpg' | 'png' | 'webp' | 'tiff'
  quality: number
  max_long_side: number | null
  strip_metadata: boolean
}
