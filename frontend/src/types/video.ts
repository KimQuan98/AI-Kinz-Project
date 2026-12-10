// Video Studio types — mirror studio_api/video/timeline.py (Timeline schema v1).
// The server is the authority: every save returns the normalised document,
// which replaces the browser's copy.

import type { CaptionFont, FontGroup } from '../features/video/captionCommands'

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
  /** M6 S3 (§5.3): a looped item plays its body [in, out) over and over for length_us, starting phase_us into it. */
  loop?: { length_us: number; phase_us: number } | null
}

/** Where a caption moved in the frame is drawn: the centre of its text block as fractions of the frame
 *  (0 = left / top, 1 = right / bottom). Absent: the track style places it (position, margin_v). */
export interface CuePos { x: number; y: number }
/** Which point of the caption block sits on the position, numbered like the ASS n codes and a phone
 *  keypad: 7 8 9 = top left, centre, right; 4 5 6 = middle; 1 2 3 = bottom. Absent = 5 (centre). */
export type Anchor = 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9
/** The Caption position of a caption track (owner amendment A3): a point in frame fractions and the
 *  anchor of the caption block on it. */
export interface TrackPos extends CuePos { anchor?: Anchor }
export interface CaptionCue { id: string; start_us: number; end_us: number; text: string; pos?: CuePos }

export interface VideoTrack { id: string; kind: 'video'; name: string; hidden: boolean; locked: boolean; items: VideoItem[] }
export interface AudioTrack {
  id: string; kind: 'audio'; name: string; role: 'dialogue' | 'music' | 'effects' | 'other'
  gain_db: number; muted: boolean; solo: boolean; locked: boolean
  duck: { under: string; amount_db: number; attack_ms: number; release_ms: number } | null
  items: AudioItem[]
}
export interface CaptionTrack {
  id: string; kind: 'caption'; name: string; language: string; hidden: boolean; locked: boolean
  style: Record<string, string | number | boolean | CuePos>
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
  audio_channels?: number | null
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

// ── Derivatives (M2): preview copy, filmstrip, waveform ────────────────────

export type PrepareState = 'none' | 'preparing' | 'ready' | 'failed' | 'interrupted' | 'cancelled'

export interface ProxyInfo { url: string; width: number; height: number; keyframe_s: number; vfr: boolean; vfr_ratio: number | null; duration_s: number; size_bytes: number }
export interface FilmstripInfo { url: string; tile_w: number; tile_h: number; cols: number; count: number; interval_s: number; size_bytes: number }
export interface WaveformInfo { url: string; rate: number; count: number; size_bytes: number }

export interface PrepareStatus {
  state: PrepareState
  derivatives: { proxy?: ProxyInfo; filmstrip?: FilmstripInfo; waveform?: WaveformInfo }
  job: { id: string; status: string; progress: number; step: string | null; error: string | null } | null
}

export interface MediaMetadata {
  filename: string | null
  container: string | null
  demuxer: string | null
  duration_s: number | null
  bitrate_kbps: number | null
  size_bytes: number
  video: {
    codec: string | null; pix_fmt: string | null; bit_depth: number | null
    coded_width: number | null; coded_height: number | null; width: number | null; height: number | null
    rotation: number; fps: number | null; base_fps: number | null; vfr_hint: boolean
    color: string | null; hdr: string | null; bitrate_kbps: number | null
  } | null
  audio: { codec: string | null; sample_rate: number | null; layout: string | null; channels: number | null; bitrate_kbps: number | null } | null
  audio_streams: number
  /** Measured while preparing (null = not measured yet). */
  vfr: boolean | null
  vfr_ratio: number | null
}

// ── M4: video analysis ────────────────────────────────────────────────────

export type FindingSeverity = 'major' | 'minor' | 'info' | 'good'

export interface AnalysisFinding {
  id: string
  category: 'picture' | 'sound' | 'speech' | 'scenes' | 'format'
  severity: FindingSeverity
  title: string
  detail: string
  ranges: [number, number][]           // seconds in the source file
  range_count: number
  metric: { value?: number | string | null; threshold?: number | null; unit?: string; compare?: string | null;
    snr_db?: number | null; snr_threshold?: number }
  confidence: number                   // heuristic, not a calibrated probability
}

export interface VideoAnalysis {
  analyzer_version: number
  media_id: string
  duration_s: number
  speech_engine: string | null         // 'energy' or the model name; null without sound
  ran_on: { picture: 'proxy' | 'original' | null; sound: 'original' | null }
  measurements: Record<string, Record<string, unknown>>
  findings: AnalysisFinding[]
  summary: { issues: number; major: number; minor: number; headline: string }
  timings: Record<string, number>
  note: string
  analysed_at?: string
  /** Uncapped measurements for planning (M5) and ducking (M6 S3: sound.active / energy_active). */
  planning?: { duration_s: number; sound?: { active?: [number, number][]; energy_active?: [number, number][]; active_engine?: string | null; noise_floor_db?: number | null } }
}

export interface AnalysisJob { id: string; status: string; progress: number; step: string | null; error: string | null
  cancel_requested?: boolean }

export interface AnalysisState {
  analysis: VideoAnalysis | null
  job: AnalysisJob | null
  analyzer_version?: number
  speech_detection?: { installed: boolean; engine: string | null }
}

// ── M5: Auto Edit (CutPlan v1, PHASE3_M5_PLAN.md §2) ─────────────────────

export type PlanGoal = 'remove_silences' | 'dead_air' | 'scene_markers' | 'short_form'

export interface PlanEvidence { media_id: string; track: string; source_range_s: [number, number]; measure: string }

export interface PlanOp {
  id: string
  op: 'remove_range' | 'keep_only_ranges' | 'split_at' | 'add_marker' | 'set_gain' | 'add_transition'
  reason: string
  evidence: PlanEvidence[]
  enabled: boolean
  start_us?: number
  end_us?: number
  at_us?: number
  label?: string
  ranges?: [number, number][]
  score?: number
  notes?: string[]
  framing?: { item: string; x: number; basis: 'face' | 'centred_no_face' | 'centred_no_model' | 'centred_still' }[]
}

export interface CutPlan {
  version: 1
  goal: PlanGoal
  sequence_id: string
  base_revision: number
  params: Record<string, number | string | boolean>
  ripple_tracks: string[]
  ops: PlanOp[]
}

export interface PlanRecord {
  id: string
  sequence_id: string
  base_revision: number
  goal: PlanGoal
  params: Record<string, number | string | boolean>
  status: 'proposed' | 'applied' | 'discarded' | 'stale'
  applied_revision: number | null
  plan: CutPlan
  report: Record<string, unknown>
  created_at: string
}

export interface PlanJob { id: string; status: string; progress: number; step: string | null; error: string | null; goal?: PlanGoal }

export interface ApplyReport {
  removed: [number, number][]
  removed_us: number
  markers_moved: { marker: string; reason: string }[]
  splits_dropped: { op: string; at_us: number; reason: string }[]
  cues_deleted: { cue: string; reason: string }[]
  cues_trimmed: { cue: string; from: [number, number]; to: [number, number] }[]
  transitions_dropped: { item: string; reason: string }[]
  ops_dropped: { op: string; reason: string }[]
  rippled_end_before: number
  rippled_end_after: number
  sequence_end_before: number
  sequence_end_after: number
  audio_only_tail_us: number
  duration_before_us?: number
  duration_after_us?: number
}

export interface PlanPreview { timeline: Timeline; duration_us: number; report: ApplyReport; revision: number }

// ── Captions without transcription (M6 S2) ─────────────────────────────────

export interface FontFamilyInfo {
  family: CaptionFont
  menu_label: string
  group: FontGroup
  libass_cap_px_at_200_bold?: number
  bold_cap_height_em?: number
  licence_file: string
  cap_height_em: number
  libass_cap_px_at_200: number
  /** CSS px per ASS font-size unit at the same frame height (measured from libass). */
  ass_to_css: number
  ranges: [number, number][]
}
export interface FontManifest {
  available: boolean
  reason: string | null
  fallback?: string
  files: { file: string; family: string; weight: number; bold: boolean; version: string; size: number; sha256: string }[]
  families: FontFamilyInfo[]
  regional_langs?: string[]
  regional_warning?: string
}
export interface ParseReportItem { code: string; message: string; line: number | null; count: number }
export interface ParsedCaptions {
  format: 'srt' | 'vtt'
  cues: { start_us: number; end_us: number; text: string }[]
  report: ParseReportItem[]
  media_id: string
  name: string | null
}

// ── Transcription (M6 S4, PHASE3_M6_PLAN.md §2.3, §3.2, §5.1) ──────────────

export interface AsrEngineStatus {
  id: 'faster-whisper' | 'openai-whisper'
  versions: Record<string, string | null>
  installed: boolean
  tested_combination: boolean
  usable: boolean
  reason: string | null
}
export interface AsrModelInfo {
  name: string; title: string; engine: string; installed: boolean; size_bytes: number; digest: string
  licence: string; superseded: string[]; default: boolean; minutes_per_10: number | null
}
export interface TranscriptionStatus {
  engines: AsrEngineStatus[]
  models: AsrModelInfo[]
  languages: string[]
  status: 'available' | 'untested' | 'unavailable'
  reason: string | null
  transcriber_version: number
  block_stride_s: number
  block_overlap_s: number
}
export interface TranscriptWord { start: number; end: number; word: string; p: number; clamped?: boolean }
export interface TranscriptSegment {
  start: number; end: number; text: string; avg_logprob: number | null; no_speech_prob: number | null
  trimmed: boolean; words: TranscriptWord[]
}
export interface TranscriptBoundaryNote { at: number; cut_method: string; counts: Record<string, number>; message: string }
/** What the speech sounded like against the chosen spoken language (S4 review). */
export interface LanguageCheck {
  requested: string; detected: string | null; probability: number | null; requested_probability: number | null
  method: 'check' | 'engine' | null; min_probability: number
  status: 'auto' | 'match' | 'mismatch' | 'uncertain' | 'not_checked'
}
export interface TranscriptResult {
  engine: string; engine_versions: Record<string, string>; model: string; model_digest: string
  compute_type: string; beam_size: number; vad_filter: boolean; word_timestamps: boolean
  requested_language: string; language: string | null; language_probability: number | null
  /** absent in transcripts made before the language check (transcriber version 1) */
  language_check?: LanguageCheck; quiet_speech?: boolean
  /** 'simplified' for a Chinese transcript (characters converted from Traditional where Whisper wrote them) */
  chinese_script?: string | null; script_converted_chars?: number
  duration_s: number; transcriber_version: number; untested_combination: boolean
  segments: TranscriptSegment[]
  blocks: { start: number; end: number; cut_after: number | null; cut_method: string | null; reliable: boolean }[]
  summary: { uncertain_boundaries: number; totals: Record<string, number>; boundaries: TranscriptBoundaryNote[] }
  stats: { wall_s: number; rtf: number; threads: number; peak_rss_mb: number | null; boundary_flags: number; words: number }
}
export interface Transcript {
  id: string; media_id: string; engine: string; model: string; language: string | null; created_at: string
  request_key: string; model_digest: string; transcriber_version: number; result: TranscriptResult
  /** The caption track it was made for (null: made without one). */
  session: TranscriptSession | null
}
/** A transcription belongs to one caption track of one sequence. */
export interface TranscriptSession { sequence_id: string; caption_track_id: string }
export interface TranscriptionJob {
  id: string; status: string; progress: number; step: string | null; error: string | null
  cancel_requested: boolean; model: string | null; session?: TranscriptSession | null
}
export interface TranscriptState { transcript: Transcript | null; job: TranscriptionJob | null }
export interface TranscribeRequest {
  engine: string; model: string; language: string; quality: 'standard' | 'fast'; vad_filter: boolean
  quiet_speech: boolean
  sequence_id?: string; caption_track_id?: string
}
export interface CueRules {
  max_chars_per_line: number; max_lines: number; min_s: number; max_s: number; max_cps: number; pause_s: number
}
export interface ProposedCues {
  cues: { start_us: number; end_us: number; text: string }[]
  report: { cue: number | null; code: string; message: string }[]
  rules: CueRules
  stats: { words: number; words_used: number; clips: number; cues: number }
  revision: number
  transcript_id: string
}

// ── M7: rendering and export (studio_api/video/render_job.py, preview_job.py, stabilize.py) ──

export type CaptionMode = 'burn' | 'soft' | 'none'

export interface RenderFormat {
  id: string
  label: string
  kind: 'video' | 'audio' | 'image'
  captions: CaptionMode[]
  qualities: string[]
}

export interface RenderFormats {
  formats: RenderFormat[]
  resolutions: ('sequence' | number)[]
  loudness: string[]
  gif: { max_s: number; max_px: number; fps: number }
  max_pixels: number
}

export interface RenderSettings {
  format: string
  quality?: string | null
  resolution?: 'sequence' | number
  captions?: CaptionMode
  loudness?: string
  range?: { in_us: number; out_us: number }
}

export interface RenderEntry {
  job: import('./api').Job & { result?: Record<string, unknown> | null }
  revision: number
  settings: RenderSettings & { range_us?: [number, number] | null }
  render_id: string | null
  output: { media_id: string; filename: string | null; size_bytes: number | null; removed: boolean; url: string } | null
  result: { frames?: number; duration_us?: number; width?: number; height?: number; segments?: number; reused?: number;
    rendered?: number; format?: string } | null
}

export interface PreviewResult {
  key: string
  url: string
  sequence_id: string
  revision: number
  range: [number, number]
  frames: number
  duration_us: number
  width: number | null
  height: number | null
  segments: number | null
  reused: number | null
  rendered: number | null
  proxies_used: number
  audio_reused: boolean | null
}

export interface StabiliseState {
  stabilised: { version_id: string; media_id: string; filename: string | null; created_at: string }[]
  job: { id: string; status: string; progress: number } | null
  available: boolean
}
