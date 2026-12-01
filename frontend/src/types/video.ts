// Video Studio types — mirror studio_api/video/timeline.py (Timeline schema v1).
// The server is the authority: every save returns the normalised document,
// which replaces the browser's copy.

export interface Fps { num: number; den: number }

export interface SequenceSettings {
  width: number
  height: number
  fps: Fps
  sample_rate: 44100 | 48000
  background: string
}

export interface Transition { type: string; duration_us: number }
export interface Effect { op: string; params: Record<string, number | string> }

interface ItemBase {
  id: string
  media_id: string
  link: string | null
  start_us: number
  in_us: number
  out_us: number
  speed: number
  effects: Effect[]
  transition_in: Transition | null
}

export interface VideoItem extends ItemBase {
  fit: 'contain' | 'cover' | 'stretch'
  transform: { scale: number; x: number; y: number; rotate: 0 | 90 | 180 | 270 }
  crop: { l: number; t: number; r: number; b: number }
  opacity: number
}

export interface AudioItem extends ItemBase {
  gain_db: number
  muted: boolean
  fade_in_us: number
  fade_out_us: number
}

export interface CaptionCue { id: string; start_us: number; end_us: number; text: string }

export interface VideoTrack { id: string; kind: 'video'; name: string; hidden: boolean; locked: boolean; items: VideoItem[] }
export interface AudioTrack {
  id: string; kind: 'audio'; name: string; role: 'dialogue' | 'music' | 'effects' | 'other'
  gain_db: number; muted: boolean; solo: boolean; locked: boolean
  duck: { under: string; amount_db: number; attack_ms: number; release_ms: number } | null
  items: AudioItem[]
}
export interface CaptionTrack {
  id: string; kind: 'caption'; name: string; language: string; hidden: boolean; locked: boolean
  style: Record<string, string | number | boolean>
  cues: CaptionCue[]
}
export type Track = VideoTrack | AudioTrack | CaptionTrack

export interface Timeline {
  schema: 1
  settings: SequenceSettings
  tracks: Track[]
  markers: { id: string; at_us: number; label: string }[]
  master: { gain_db: number; loudness_target: 'off' | '-14' | '-16' | '-23'; limiter: boolean }
}

export interface SequenceSummary {
  id: string
  project_id: string
  name: string
  revision: number
  duration_us: number
  created_at: string
  updated_at: string
}

export interface SequenceMedia {
  id: string
  filename: string | null
  media_type: 'video' | 'audio' | 'image'
  duration_us: number | null
  has_video: boolean
  has_audio: boolean
  width: number | null
  height: number | null
  removed: boolean
  url: string
}

export interface TimelineWarning { code: string; message: string; item?: string; media?: string[] }

export interface SequenceFull {
  sequence: SequenceSummary
  timeline: Timeline
  media: SequenceMedia[]
  warnings: TimelineWarning[]
}

export interface SaveResult {
  revision: number
  duration_us: number
  timeline: Timeline
  warnings: TimelineWarning[]
}

export interface RevisionInfo {
  revision: number
  reason: 'create' | 'autosave' | 'manual' | 'plan' | 'restore' | 'duplicate' | 'keep_mine'
  label: string | null
  pinned: boolean
  created_at: string
}

export interface SequenceEvent { sequence_id: string; revision: number; tab: string | null }
