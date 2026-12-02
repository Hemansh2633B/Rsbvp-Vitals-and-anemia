# RSBVP Target Architecture — Migration to rPPG-Toolbox

**Status:** Phase 0 design (pre-implementation)
**Repo:** `Hemansh2633B/Rsbvp-vitals-and-anemia`
**Branch:** `arena/5f61af3d-rsbvp-vitals-and-anemia`
**rPPG-Toolbox:** `tools/rPPG-Toolbox` @ `b7500b848f84ad7f86e277b4612563b69f4f88f9` (RAIL-1.1), accessed ONLY via adapters — source never copied into this repo.

## Design principles

1. **rPPG-Toolbox is the research engine; RSBVP is the application.** The toolbox supplies algorithms/models/inference. RSBVP supplies acquisition, integration, quality gating, unified inference, research management, and the frontend/backend.
2. **Adapters, not copies.** Upstream code stays in `tools/rPPG-Toolbox/upstream` (the submodule). RSBVP-specific code lives in `engine/integration/`, `engine/acquisition/`, `analysis/`, `app/`. No invasive edits to upstream files.
3. **Missing ≠ zero.** Every result schema field preserves `null` when a value is absent. No fabricated measurements.
4. **Agreement ≠ accuracy.** Algorithm agreement is reported as agreement, never as validation.
5. **No clinical claims.** No Hb/diagnostic claims (anemia), no clinical validation (rPPG).
6. **CPU-first, optional CUDA.** GPU compatibility only claimed after testing in this environment.
7. **No auto-downloads** of large datasets or model weights at startup.

## Target tree (adapted to the actual repo)

```
RSBVP/
├── app/
│   ├── frontend/          (gui/frontend/ — Vite+React+TS, retained & reorganized)
│   └── backend/           (gui/backend/ — FastAPI, adapted to new endpoints)
├── engine/
│   ├── rppg_toolbox/
│   │   └── upstream/      (submodule checkout, read-only, pinned commit b7500b8)
│   ├── integration/
│   │   ├── toolbox_adapter.py       (subprocess + in-process paths to upstream)
│   │   ├── inference_service.py     (unified inference interface, Phase 3)
│   │   ├── model_registry.py        (neural checkpoint provenance, RSBVP_MODEL_ROOT)
│   │   └── config_manager.py        (experiment config, config hashes)
│   └── acquisition/
│       ├── camera.py            (webcam / smartphone input, actual timestamps, fps monitoring)
│       ├── face_tracking.py     (face detection + tracking, temporary face loss)
│       └── roi_extraction.py    (forehead / left-cheek / right-cheek ROIs, RGB extraction, rolling buffers)
├── analysis/
│   ├── signal_quality/      (independent QA subsystem, explicit rejection reasons)
│   ├── heart_rate/          (HR estimation, stability, confidence)
│   ├── hrv/                 (PRV, distinct from ECG-HRV, quality-gated)
│   ├── respiration/         (respiration with documented limitations)
│   └── aggregation/         (accepted/rejected windows, no participant confusion)
├── anemia_research/         (independent of toolbox: QA, color features, datasets, labels, experiments, validation)
├── datasets/                (dataset manifests/splits; NO auto-download; UBFC-rPPG/PURE/MMPD/SCAMPS/iBVP verified by licence)
├── tests/
├── docs/
└── requirements/
    ├── base.txt             (CPU: fastapi, uvicorn, numpy, scipy, opencv-python-headless, pandas, matplotlib, pillow, pyserial, pyyaml)
    ├── toolbox.txt          (toolbox-pinned env: numpy==1.22.0, scipy==1.5.2, opencv-python==4.5.2.54, yacs==0.1.8, ... torch 2.1.2+cu121 optional)
    ├── dev.txt              (pytest, ...)
    └── cuda.txt             (optional CUDA stack)
```

## Layer responsibilities

### engine/rppg_toolbox/upstream
Read-only submodule. Contains `main.py`, `config.py`, `dataset/`, `neural_methods/`, `unsupervised_methods/`, `evaluation/`, `configs/`, `final_model_release/`. The pinned commit and RAIL-1.1 license are recorded in `docs/DEPENDENCY_COMPATIBILITY.md` and `docs/OPEN_SOURCE_LICENSE_REGISTER.md`.

### engine/integration/toolbox_adapter.py
- **Subprocess path:** generates YAML config, invokes `python main.py --config_file ...` in the toolbox checkout (existing `research/backends/rppg_toolbox.py` contract), parses aggregate metrics, emits `backend_output_type="aggregate"` records.
- **In-process trace path (new):** loads the toolbox's unsupervised predictor functions (`POS_WANG`, `CHROME_DEHAAN`, `ICA_POH`, `GREEN`, `LGI`, `PBV`, `OMIT`) as in-process NumPy/SciPy functions over RSBVP trace input `(n,3)` reshaped to `(T,1,1,3)`, or reimplements identical math in-process (avoids `np.mat`). Each returns a 1-D BVP array. The adapter does its own windowing (configurable window/step) and per-window record export — it does **not** invent a streaming API upstream lacks.
- **Neural `only_test` path:** delegates to `main.py only_test` with `INFERENCE.MODEL_PATH`; checkpoints from `final_model_release/` resolved via `RSBVP_MODEL_ROOT` + sha256. Preprocessing (Haar cascade at absolute path, 72×72 resize, DATA_TYPE DiffNormalized+Standardized → (T,72,72,6), chunking 180/128/160) replicated exactly before any inference claim.
- Reports engine version = toolbox commit `b7500b8`; model version = checkpoint basename + sha256.

### engine/integration/inference_service.py (Phase 3)
Unified inference interface for every supported method:
- Input validation (`RecordingInput` contract: strictly increasing timestamps, `(n,3)` traces, fs).
- Video-window processing via `iter_windows` (drops short tails).
- Algorithm selection from engine/methods registry.
- Configuration management via `config_manager.py` (config hash on every record).
- Inference execution with try/error → `errors` field populated, `estimated_hr_bpm=None` on failure (never fabricated).
- Result normalization to `BenchmarkRecord` schema (schema v1): algorithm, engine, engine_version, model_version, session_id, config_id, sampling_rate_hz, window_duration_s, signal_quality, measurement_available (bool), rejection_reasons, processing_errors, timestamp_s, window_end_s, pulse_signal (list|null).

### engine/integration/model_registry.py
Neural model checkpoint provenance: DeepPhys, PhysNet, TS-CAN, EfficientPhys, PhysFormer — each with input contract (fps, resize, frames/chunk, channels), checkpoint path under `RSBVP_MODEL_ROOT`, sha256, availability status. `checkpoint_status(model)` returns (ok, detail, path). No auto-download.

### engine/integration/config_manager.py
Experiment configs: window/step, passband, quality thresholds, algorithm list, model selection. `configuration_hash(config)` → stable sha256 recorded on every record.

### engine/acquisition/camera.py
Webcam / smartphone video input. Actual per-frame timestamps (not assumed constant FPS). FPS monitoring. Dropped-frame detection. Variable frame intervals handled by timestamp-based resampling before DSP. Rolling buffers with bounded size (no uncontrolled growth). Camera interruption → explicit error, no misleading results.

### engine/acquisition/face_tracking.py
Face detection (Haar cascade or MediaPipe) + tracking. Temporary face loss → `face_not_detected` / `roi_lost` quality tokens, rolling buffer preserved, no processing of invalid ROIs. Tracking continuity reported.

### engine/acquisition/roi_extraction.py
Forehead / left-cheek / right-cheek ROIs (mirroring `get_multi_roi` proportions). Mean RGB extraction (YCrCb skin mask fallback to full-ROI mean if too few skin pixels — recorded as a quality note). Per-frame RGB trace `(n,3)` with actual timestamps.

### analysis/signal_quality/
Independent QA subsystem (Phase 5). Hierarchical gate mirroring `assess_window` but thresholds re-justified by experiment:
- face_tracking, roi_extraction, temporal_acquisition, pulse_signal, algorithm_agreement, availability concepts (pass/fail/not_evaluated).
- Explicit rejection reasons: `face_not_detected`, `roi_lost`, `insufficient_frames`, `irregular_timestamps`, `warming_up`, `excessive_motion`, `low_concentration`, `low_snr`, `weak_separation`, `estimator_disagreement`, `roi_agreement`, `candidate_disagreement`.
- Configurable thresholds (not hardcoded arbitrary values).
- `rejection_telemetry()` for audit.

### analysis/heart_rate/
HR from valid rPPG signals. Stability/confidence per window. Comparison with reference measurements. MAE/RMSE/Pearson/BA bias/LoA/failure rate/valid-window % computed in `analysis/` or `research/backends/metrics.py`.

### analysis/hrv/
PRV only (pulse-rate variability), explicitly distinct from ECG-HRV. Metrics only where signal quality supports them. No clinical equivalence claim.

### analysis/respiration/
Respiration investigation with documented limitations. No unsupported estimates presented as validated.

### analysis/aggregation/
Window-level aggregation: accepted/rejected counts recorded, temporal variation preserved, never treats repeated windows from one recording as independent participants. Session result = agreement-checked consensus only; `insufficient` verdict when too little evidence.

### anemia_research/
Independent pipeline: conjunctiva QA, nailbed QA, image QA, color-feature extraction, dataset/label management, experiments, validation reporting. No Hb claims, no invented model. Shares nothing with rPPG-Toolbox.

### datasets/
Dataset manifests and subject-independent splits. UBFC-rPPG, PURE, MMPD, SCAMPS, iBVP verified for availability/licence/loaders. Fixed seeds. No leakage. No auto-download. Classical methods before NN training.

### app/frontend/
Reorganized UI: Dashboard, Live rPPG, Signal Laboratory, Anemia Research, Research & Reports, Settings/Engine Config. Exposes: camera status, face-tracking status, ROI preview, signal quality, selected algorithm, processing status, measurement availability, rejection explanations, session history, benchmark reports. Clearly communicates unavailable/unreliable results.

### app/backend/
FastAPI adapted to: GET /api/health, GET /api/config, GET /api/engine/methods, POST /api/session/start, POST /api/session/stop, GET /api/session/status, POST /api/inference, GET /api/results, POST /api/research/benchmark, POST /api/anemia/analyze. Preserves existing `/api/analyze`, `/api/runs`, `/api/devices`, `/ws/live` contracts where useful.

## Data flow (live)

1. `camera.py` captures frames + actual timestamps → bounded rolling buffer.
2. `face_tracking.py` detects/tracks face; on loss, emits `face_not_detected`, pauses ROI extraction, preserves buffer.
3. `roi_extraction.py` extracts forehead/left/right-cheek mean RGB per frame → `(n,3)` traces with timestamps.
4. `analysis/signal_quality/` gates each window (face, ROI, timestamps, motion, spectral, agreement).
5. `inference_service.py` runs selected algorithm(s) per window via toolbox adapter (in-process classical / subprocess neural) → `BenchmarkRecord` per window.
6. `analysis/aggregation/` produces session consensus from valid windows; rejects recorded with reasons.
7. Backend serves `/api/session/status`, `/api/inference`, `/api/results`; frontend displays with availability/rejection transparency.

## What is NOT in the target architecture

- No copy of toolbox source into RSBVP.
- No streaming/live API claimed from upstream (upstream has none).
- No per-window model restarts.
- No auto model/dataset downloads.
- No Hb/diagnostic anemia model.
- No claim that GPU works unless tested.
- No synthetic recordings presented as real-world accuracy evidence.
