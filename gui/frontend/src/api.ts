export interface Summary {
  motion_class: string | null
  motion_confidence: number | null
  consensus_hr: number | null
  measurement_valid?: boolean | null
  measurement_state?: string | null
  measurement_reason?: string | null
  hr_green_fft: number | null
  hr_pos_fft: number | null
  hr_chrom_fft: number | null
  chrom_reliability: number | null
  hr_green_peak: number | null
  hr_pos_peak: number | null
  peak_guidance_hr: number | null
  rr_final: number | null
  rr_welch_bpm: number | null
  rr_hilbert_bpm: number | null
  green_reliability: number | null
  pos_reliability: number | null
  green_window_mad: number | null
  pos_window_mad: number | null
  sampling_rate: number | null
  duration: number | null
  selected_pipeline: string | null
  motion_peak_corrected: boolean | null
  left_right_corrected: boolean | null
  left_right_low_lock_corrected: boolean | null
  left_right_high_hr_corrected: boolean | null
  plots: string[]
  log?: string
}

export interface AnalysisResult {
  run_id: string
  summary: Summary
  plot_urls: string[]
  log_url: string | null
}

async function asJson<T>(res: Response): Promise<T> {
  if (!res.ok) {
    let detail = res.statusText
    try {
      const body = await res.json()
      detail = body.detail ?? detail
    } catch {
      /* ignore */
    }
    throw new Error(detail)
  }
  return res.json() as Promise<T>
}

export function analyzeUpload(
  video: File,
  csv: File | null,
): Promise<AnalysisResult> {
  const form = new FormData()
  form.append('video', video)
  if (csv) form.append('csv', csv)
  return fetch('/api/analyze', { method: 'POST', body: form }).then((r) =>
    asJson<AnalysisResult>(r),
  )
}

export interface SerialPort {
  device: string
  description: string
  hwid: string
  candidate: boolean
}

export interface Devices {
  serial_ports: SerialPort[]
  cms_candidate: string | null
  default_camera_index: number
}

export function listDevices(): Promise<Devices> {
  return fetch('/api/devices').then((r) => asJson<Devices>(r))
}

export interface MotionSegment {
  id: number
  motion_class: string
  start_sec: number
  end_sec: number
  duration_sec: number
  hr_median: number | null
  hr_mean: number | null
  hr_count: number
  device_hr_median: number | null
  device_hr_count: number
  rr_median: number | null
  rr_count: number
  green_reliability_median: number | null
  pos_reliability_median: number | null
  low_samples: boolean
}

export interface LiveEvaluation {
  available: boolean
  has_ground_truth: boolean
  reason?: string
  run_id?: string
  summary?: Record<string, number | boolean | null>
  segments?: Array<Record<string, number | string | null>>
  dashboard?: string
  segment_summary_csv?: string
  metric_summary_csv?: string
  log?: string
  urls?: Record<string, string>
}

// Live per-frame state pushed over the WebSocket.
export interface LiveState {
  type: 'started' | 'frame' | 'done' | 'error'
  detail?: string
  cms_connected?: boolean
  cms_streaming?: boolean
  cms_error?: string | null
  serial_port?: string | null
  recording?: boolean
  segment_mode?: boolean
  /** 'browser' = frames came from the device that opened the page. */
  camera_source?: 'browser' | 'host'
  camera_label?: string | null
  segments?: MotionSegment[]
  evaluation?: LiveEvaluation
  evaluation_error?: string
  // frame fields
  frame?: string
  frame_index?: number
  elapsed?: number
  fps?: number | null
  face_detected?: boolean
  buffer_seconds?: number
  warming_up?: boolean
  motion_class?: string
  consensus_hr?: number | null
  hr_green_fft?: number | null
  hr_pos_fft?: number | null
  hr_green_peak?: number | null
  hr_pos_peak?: number | null
  green_reliability?: number | null
  pos_reliability?: number | null
  rr_final?: number | null
  sampling_rate?: number | null
  quality_status?: string | null
  quality_reason?: string | null
  quality_reasons?: string[] | null
  quality_concepts?: Record<string, string> | null
  spo2?: number | null
  hardware_hr?: number | null
  // motion-segment mode extras
  segment_motion_class?: string | null
  position_state?: string | null
  position_segment_id?: number | null
  motion_segment_id?: number | null
  position_shift?: number | null
  recent_motion_level?: number | null
  n_motion_segments?: number | null
}

// ---------------------------------------------------------------------------
// Phase 9 migration endpoints (adapted to the existing backend; no duplicate
// routes). Existing /api/analyze, /api/devices, /api/runs, /ws/live are kept.
// ---------------------------------------------------------------------------

export interface EngineInfo {
  available: boolean
  reason?: string
  algorithms: string[]
  engine_version: string
  note?: string
}

export interface EngineConfig {
  [engine: string]: EngineInfo
}

export interface MethodInfo {
  engine: string
  algorithms: string[]
  available: boolean
  engine_version: string
}

export interface SessionStartResponse {
  session_id: string
  camera_opened: boolean
  camera_index: number
}

export interface SessionStatus {
  session_id: string
  camera: {
    opened: boolean
    fps: number
    dropped_frames: number
    total_frames: number
    buffer_size: number
    error: string | null
  }
  face_tracking: {
    lost_consecutive: number
    face_lost: boolean
  }
  roi: {
    total_frames: number
    valid_counts: Record<string, number>
    invalid_counts: Record<string, number>
  }
}

export interface SessionStopResponse {
  session_id: string
  stopped: boolean
  total_frames: number
  roi_valid_counts: Record<string, number>
  roi_invalid_counts: Record<string, number>
}

export interface InferenceRecord {
  recording_id: string
  timestamp_s: number
  algorithm: string
  roi: string
  estimated_hr_bpm: number | null
  signal_quality: string
  sampling_rate_hz: number | null
  backend: string
  backend_version: string
  model_checkpoint: string | null
  configuration_hash: string
  window_end_s: number | null
  participant_id: string | null
  backend_output_type: string
  schema_version: string
  session_id: string | null
  config_id: string | null
  measurement_available: boolean
  engine: string | null
  engine_version: string | null
  model_version: string | null
  window_duration_s: number | null
}

export interface InferenceResponse {
  session_id: string
  algorithm: string
  engine: string
  windows_total: number
  windows_with_measurement: number
  windows_rejected: number
  rejection_reasons: Record<string, number>
  latency_s: number
  errors: string[]
  records: InferenceRecord[]
}

export interface BenchmarkAvailability {
  windows_total: number
  windows_with_estimate: number
  estimate_availability: number | null
  windows_quality_ok: number
  windows_low_quality: number
  quality_ok_fraction: number | null
  windows_rejected_or_unavailable: number
  rejection_or_unavailability_reasons: Record<string, number>
}

export interface BenchmarkResponse {
  fixture: string
  backend: string
  algorithm: string
  records: InferenceRecord[]
  availability: BenchmarkAvailability
  latency_s: Record<string, number>
  warnings: string[]
}

export interface AnemiaAnalyzeResponse {
  module: string
  independent_of_toolbox: boolean
  checks: string[]
  no_claims: string[]
  note: string
}

export function getConfig(): Promise<EngineConfig> {
  return fetch('/api/config').then((r) => asJson<EngineConfig>(r))
}

export function getEngineMethods(
  engine: string,
): Promise<MethodInfo> {
  return fetch(`/api/engine/methods?engine=${encodeURIComponent(engine)}`).then(
    (r) => asJson<MethodInfo>(r),
  )
}

export function startSession(
  cameraIndex: number,
): Promise<SessionStartResponse> {
  return fetch(
    `/api/session/start?camera_index=${encodeURIComponent(String(cameraIndex))}`,
    { method: 'POST' },
  ).then((r) => asJson<SessionStartResponse>(r))
}

export function stopSession(sessionId: string): Promise<SessionStopResponse> {
  return fetch(
    `/api/session/stop?session_id=${encodeURIComponent(sessionId)}`,
    { method: 'POST' },
  ).then((r) => asJson<SessionStopResponse>(r))
}

export function getSessionStatus(
  sessionId: string,
): Promise<SessionStatus> {
  return fetch(
    `/api/session/status?session_id=${encodeURIComponent(sessionId)}`,
  ).then((r) => asJson<SessionStatus>(r))
}

export function runInference({
  algorithm,
  sessionId,
  engine,
  windowSeconds,
  stepSeconds,
}: {
  algorithm?: string
  sessionId?: string
  engine?: string
  windowSeconds?: number
  stepSeconds?: number
}): Promise<InferenceResponse> {
  const params = new URLSearchParams()
  if (algorithm) params.set('algorithm', algorithm)
  if (sessionId) params.set('session_id', sessionId)
  if (engine) params.set('engine', engine)
  if (windowSeconds !== undefined)
    params.set('window_seconds', String(windowSeconds))
  if (stepSeconds !== undefined)
    params.set('step_seconds', String(stepSeconds))
  return fetch(`/api/inference?${params.toString()}`, {
    method: 'POST',
  }).then((r) => asJson<InferenceResponse>(r))
}

export function getResults(sessionId: string) {
  return fetch(`/api/results?session_id=${encodeURIComponent(sessionId)}`).then(
    (r) => asJson(r),
  )
}

export function runBenchmark({
  algorithm,
  backend,
  fixture,
}: {
  algorithm?: string
  backend?: string
  fixture?: string
}): Promise<BenchmarkResponse> {
  const params = new URLSearchParams()
  if (algorithm) params.set('algorithm', algorithm)
  if (backend) params.set('backend', backend)
  if (fixture) params.set('fixture', fixture)
  return fetch(`/api/research/benchmark?${params.toString()}`, {
    method: 'POST',
  }).then((r) => asJson<BenchmarkResponse>(r))
}

export function analyzeAnemia(): Promise<AnemiaAnalyzeResponse> {
  return fetch('/api/anemia/analyze', { method: 'POST' }).then((r) =>
    asJson<AnemiaAnalyzeResponse>(r),
  )
}
