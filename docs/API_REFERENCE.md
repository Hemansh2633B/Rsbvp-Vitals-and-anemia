# RSBVP Backend API Reference

**Version:** 0.1.0  
**Server:** `gui/backend/main.py` (FastAPI, single-user research tool)  
**Frontend dev origin:** CORS allowed only for `http://localhost:*` / `http://127.0.0.1:*`  
**Production:** Built frontend served from same process via `RSBVP_FRONTEND_DIST`; one origin, no CORS needed.

All endpoints return JSON. Errors use standard HTTP status codes with a `detail` field.

---

## Base endpoints

### GET /api/health
Health check. Always returns `{"status": "ok"}` when the server is up.  
No authentication, no side effects.

---

## Configuration & engine discovery

### GET /api/config
Engine snapshot: available backends/algorithms and their availability.

**Response:**
```json
{
  "rsbvp_reference": {
    "algorithms": ["GREEN", "ICA", "CHROM", "POS", "PBV"],
    "available": true,
    "engine_version": "1.0.0"
  },
  "rsbvp_toolbox_adapter": {
    "algorithms": ["POS", "CHROM", "ICA", "GREEN", "LGI", "PBV", "OMIT", "DeepPhys", ...],
    "available": false,
    "engine_version": "b7500b8",
    "reason": "toolbox subprocess environment not configured"
  }
}
```
`rsbvp_reference` is always available (pure NumPy/SciPy, runs in-process).  
`rsbvp_toolbox_adapter` is available only when `RSBVP_RPPG_TOOLBOX_PYTHON` points to a working toolbox subprocess environment (Python 3.8 / NumPy 1.22 / SciPy 1.5.2 pinned by upstream).

### GET /api/engine/methods?engine=<name>
List algorithms supported by one engine.

**Query:** `engine` — one of `rsbvp_reference` or `rsbvp_toolbox_adapter` (default: `rsbvp_reference`).

**Response:**
```json
{
  "engine": "rsbvp_reference",
  "algorithms": ["GREEN", "ICA", "CHROM", "POS", "PBV"],
  "available": true,
  "engine_version": "1.0.0"
}
```
**404** when the engine name is unknown.

---

## Session lifecycle (live acquisition)

### POST /api/session/start?camera_index=<n>
Start a live acquisition session (camera + face tracking + ROI extraction).

**Query:** `camera_index` — OpenCV camera index (default: 0).

**Response (200):**
```json
{
  "session_id": "sess_<12-hex>",
  "camera_opened": true,
  "camera_index": 0
}
```
**503** when the camera cannot be opened (e.g. no camera in headless environment).  
**500** when the face tracker (Haar cascade) cannot be initialized.

The session owns one `Camera`, one `FaceTracker`, one `ROIExtractor`, and accumulates traces in memory for the lifetime of the process.

### POST /api/session/stop?session_id=<id>
Stop a live session and release the camera. Returns accumulated traces and ROI accounting.

**Response (200):**
```json
{
  "session_id": "sess_<...>",
  "stopped": true,
  "total_frames": 720,
  "roi_valid_counts": {"forehead": 700, "left_cheek": 690, "right_cheek": 690},
  "roi_invalid_counts": {"forehead": 20, "left_cheek": 30, "right_cheek": 30},
  "traces": {"forehead": [...], "left_cheek": [...], "right_cheek": [...]},
  "timestamps": {"forehead": [...], "left_cheek": [...], "right_cheek": [...]}
}
```
**404** when the session id is unknown or already stopped.

### GET /api/session/status?session_id=<id>
Live session status: camera FPS/dropped frames, face-tracking state, ROI validity counts.

**Response (200):**
```json
{
  "session_id": "sess_<...>",
  "camera": {
    "opened": true,
    "fps": 29.8,
    "dropped_frames": 2,
    "total_frames": 720,
    "buffer_size": 0,
    "error": null
  },
  "face_tracking": {
    "lost_consecutive": 0,
    "face_lost": false
  },
  "roi": {
    "total_frames": 720,
    "valid_counts": {"forehead": 700, "left_cheek": 690, "right_cheek": 690},
    "invalid_counts": {"forehead": 20, "left_cheek": 30, "right_cheek": 30}
  }
}
```
**404** when the session id is unknown.

### GET /api/results?session_id=<id>
Return the latest accumulated traces + ROI accounting for a session (same payload shape as session stop, without stopping).

---

## Inference

### POST /api/inference
Run unified inference (Phase 3). Traces come from a live session (`session_id`) or, when omitted, from a deterministic synthetic probe so the endpoint is always exercisable without a camera.

**Query parameters:**
| Parameter | Default | Description |
|-----------|---------|-------------|
| `algorithm` | `POS` | Algorithm name (e.g. `POS`, `CHROM`, `GREEN`, `ICA`, `PBV`) |
| `session_id` | (none) | Live session id; omitted → synthetic probe |
| `engine` | `rsbvp_reference` | `rsbvp_reference` (in-process) or `rppg_toolbox` (subprocess) |
| `window_seconds` | `12.0` | Analysis window length in seconds |
| `step_seconds` | `6.0` | Step between windows in seconds |

**Response (200):**
```json
{
  "session_id": "sess_<...>" or "probe",
  "algorithm": "POS",
  "engine": "rsbvp_reference",
  "windows_total": 3,
  "windows_with_measurement": 3,
  "windows_rejected": 0,
  "rejection_reasons": [],
  "latency_s": 0.04,
  "errors": [],
  "records": [ <BenchmarkRecord v1, see below> ]
}
```
Invalid algorithm → 200 with `windows_total: 0`, `errors` non-empty, no fabricated measurements.

### BenchmarkRecord v1 (per window)

| Field | Type | Meaning |
|-------|------|---------|
| `window_id` | string | Unique window identifier |
| `session_id` | string | Source session id |
| `algorithm` | string | Algorithm name |
| `engine` | string | Engine name |
| `engine_version` | string | Engine version / toolbox commit |
| `model_version` | string\|null | Neural model version (null for classical) |
| `config_id` | string | Content-addressed config hash (sha256) |
| `fs` | float | Sampling rate (Hz) |
| `window_start_s` | float | Window start time (s) |
| `window_duration_s` | float | Window duration (s) |
| `quality_status` | string | `"valid"` or rejection token |
| `quality_rejection_reasons` | string[] | Explicit rejection reasons |
| `quality_availability` | boolean | Whether a measurement is available |
| `estimated_hr_bpm` | float\|null | HR estimate; **null when missing — never 0** |
| `measurement_available` | boolean | True iff `estimated_hr_bpm` is not null |
| `error` | string\|null | Error message if the window failed |

Missing ≠ zero: a missing HR is `null`, never `0` or a fabricated value.

---

## Research benchmark

### POST /api/research/benchmark?algorithm=<name>&backend=<name>&fixture=<path>
Run a standardized research benchmark on a trace fixture (Phase 6). No datasets are downloaded; the fixture must already be present on disk.

**Query parameters:**
| Parameter | Default | Description |
|-----------|---------|-------------|
| `algorithm` | `POS` | Algorithm to benchmark |
| `backend` | `rsbvp_native` | Backend name from the registry |
| `fixture` | `tests/fixtures/rppg_rgb_fixture.csv` | Path to trace fixture (CSV) |

**Response (200):** per-window records, availability summary, latency, warnings.  
**400** when the fixture is missing or the backend is unknown.  
**503** when the backend is unavailable.

---

## Anemia research (independent of toolbox)

### POST /api/anemia/analyze
Anemia image QA contract (Phase 8). Independent of the rPPG-Toolbox. Returns available QA checks only — no image is processed in this endpoint skeleton.

**Response (200):**
```json
{
  "module": "anemia_research",
  "independent_of_toolbox": true,
  "checks": ["image_unreadable", "image_too_small", ..., "mask_missing", ...],
  "no_claims": ["hemoglobin", "diagnosis", "screening", "risk_score"],
  "note": "Upload a conjunctiva/nailbed image with a researcher-reviewed mask to run QA; this endpoint skeleton reports available checks only."
}
```
No hemoglobin estimation, no diagnosis, no prediction model.

---

## Legacy endpoints (preserved)

| Endpoint | Method | Purpose |
|----------|--------|---------|
| `/api/analyze` | POST | Upload video (+ optional CMS50D CSV) for offline analysis |
| `/api/runs` | GET | List completed analysis runs |
| `/api/runs/{run_id}/files/{name}` | GET | Serve run output files (plots, logs) |
| `/api/devices` | GET | Serial ports (CMS50D) + default camera hint |
| `/ws/live` | WebSocket | Live rPPG streaming (browser camera or host camera) |

Legacy API contracts are preserved; new migration endpoints (`/api/config`, `/api/engine/methods`, `/api/session/*`, `/api/inference`, `/api/results`, `/api/research/benchmark`, `/api/anemia/analyze`) are added alongside without duplicating routes.

---

## Error conventions

- **400** — bad request (unknown backend, missing fixture, invalid input)
- **404** — not found (unknown session, unknown engine)
- **413** — uploaded file exceeds size limit
- **503** — service unavailable (camera cannot be opened, backend unavailable)
- **500** — internal error (analysis failed; server log has details, response does not expose paths)

No endpoint fabricates measurements: missing values are `null`, rejection reasons are explicit, and quality status is always reported.
