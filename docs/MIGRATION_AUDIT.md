# RSBVP Repository Audit — Migration to rPPG-Toolbox

**Repo:** `Hemansh2633B/Rsbvp-Vitals-and-anemia`
**Branch:** `arena/5f61af3d-rsbvp-vitals-and-anemia` (from `main` @ `b7abdf9`)
**Audit date:** 2026-12-02
**Python env:** system 3.11.2 (bare); venv created at `.venv` with numpy 2.4.6, scipy 1.17.1, cv2 4.14.0, scikit-image 0.26.0, scikit-learn 1.9.1, fastapi 0.165.0
**Node:** 22.22.3 / npm 10.9.8
**rPPG-Toolbox submodule:** checked out at `tools/rPPG-Toolbox`, commit `b7500b848f84ad7f86e277b4612563b69f4f88f9` (2025-09-15), license RAIL-1.1, ~353 MB incl. `final_model_release/` (~40 `.pth` checkpoints), `model_outputs/`, `figures/`, vendored `tools/mamba/`.

This document classifies every important RSBVP module as **RETAIN / REPLACE / REFACTOR / MERGE / REMOVE / MISSING**, with code evidence. Classifications are decisions for the migration; they are not claims that a module is broken — only that its role in the post-migration architecture is retained, changed, or removed.

## Classification key

| Class | Meaning |
|-------|---------|
| RETAIN | Keep as-is; used unchanged in the target architecture |
| REFACTOR | Keep function; reshape to fit the new layering (adapters, unified schema, toolbox alignment) |
| REPLACE | Superseded by toolbox implementation or a cleaner in-repo substitute |
| MERGE | Fold into another module; no separate deliverable |
| REMOVE | Delete (only if redundant and nothing depends on it) |
| MISSING | Required capability absent from the repo; must be built |

## 1. rPPG-Toolbox integration layer (`research/backends/`)

| Module | Classification | Evidence |
|--------|---------------|----------|
| `research/backends/base.py` | RETAIN | Defines `RecordingInput` (strictly increasing timestamps, `(n,3)` NaN-able ROI traces, `sampling_rate_hz`), `iter_windows` (drops short tails, never pads), `regularize_segment`, `WindowResult`, `BackendInfo`, `BackendRunResult`, `TraceBackend.run()`. This is the contract every backend — including the toolbox adapter — must satisfy. |
| `research/backends/schema.py` | RETAIN | `BenchmarkRecord` (schema v1) with provenance fields (algorithm, engine, engine version, model version, session id, config id, fs, window duration, quality status, rejection reasons, errors) and `None`-preserving cleaning (missing ≠ zero). This IS the Phase 3 result schema; keep, extend only if a field proves missing. |
| `research/backends/registry.py` | REFACTOR | `TRACE_BACKENDS={rsbvp_native, rsbvp_reference}`, `EXTERNAL_BACKENDS={rppg_toolbox, pyvhr}`, `neural_<model>`. `snapshot()` reports availability per backend. Keep structure; add engine-version/model-version reporting and toolbox adapter wiring. |
| `research/backends/native.py` | RETAIN | In-process `NativeBackend` wrapping `gui/rppg_core` (Green/POS/CHROM) read-only. Version `1.0.0`, MIT. Used for cross-backend fairness. |
| `research/backends/reference.py` | RETAIN | Independent `ReferenceBackend` (GREEN/ICA/CHROM/POS/PBV trace-domain, LGI/OMIT reported unsupported). Version `1.0.0`, MIT. Keeps RSBVP independent of any single external implementation. |
| `research/backends/rppg_toolbox.py` | REFACTOR | Current adapter is **subprocess-only, dataset-only, aggregate-only**: generates YAML, runs `python main.py --config_file ...`, parses aggregate metric lines (`MAE/RMSE/MAPE/Pearson/SNR/MACC`), emits `backend_output_type="aggregate"` records with `estimated_hr_bpm=None`. It **cannot** process RSBVP RGB traces or live windows, and refuses RGB-trace input. `PINNED_COMMIT = b7500b8…`, RAIL-1.1 isolation enforced. Must be extended (in-process adapter path + per-window record export) rather than replaced — the subprocess contract is sound, it just lacks trace/live support. |
| `research/backends/pyvhr.py` | RETAIN | Optional pyVHR (GPL-3.0) subprocess adapter; isolation preserved as currently done. Keep as-is. |
| `research/backends/neural.py` | REFACTOR | `MODEL_REGISTRY` documents toolbox input contract per model (30 fps, 72×72 or 128×128 PhysFormer, chunk 180/128/160 frames, Haar `LARGE_BOX_COEF 1.5`) and delegates inference to toolbox `only_test`; checkpoints resolved from `RSBVP_MODEL_ROOT` with sha256. Verify actual upstream model availability (TS-CAN/PhysNet/DeepPhys/EfficientPhys present; PhysFormer present) before claiming support. |
| `research/backends/benchmark.py` | RETAIN | Benchmark orchestration driving backends over recordings/windows. Keep. |
| `research/backends/metrics.py` | RETAIN | `error_metrics` (MAE/RMSE/bias/LoA/Pearson/MAPE/within-N-BPM), `availability_summary`, `participant_bootstrap_mae` (participant-resampled CI). Keep; these satisfy Phase 5 metrics. |
| `research/backends/reliability.py` | RETAIN | Reliability/quality token logic. Keep. |

## 2. Classical rPPG pipeline (`gui/rppg_core/`)

| Module | Classification | Evidence |
|--------|---------------|----------|
| `gui/rppg_core/pipeline.py` (98 KB) | REFACTOR | Core DSP: `normalize_signal`, `bandpass_filter` (zero-phase SOS), `trim_signal_start`, `compute_fft_spectrum` (Hann, ×8 zero-pad, 0.6–3.3 Hz passband comment), `get_fft_candidates` (top-8 peaks), `estimate_windowed_fft` (12 s window / 2 s step), `summarize_channel_fft`, `build_consensus_hr` (Green+POS window+full estimates), `adaptive_final_correction` + legacy motion rescues (`motion_peak_guidance_correction`, `left_right_*_rescue`), `pos_rppg` (1.6 s overlapping windows, detrend λ=100), `get_multi_rois` (forehead/left-cheek/right-cheek), `mean_rgb_from_roi` (YCrCb skin mask, returns None if too few skin pixels), `extract_head_motion`, `classify_motion`, `analyze`/`_run_pipeline`. The FFT/consensus/windowing machinery has demonstrable value and is retained; legacy motion-heuristic corrections are DEPRECATED (they manufacture consensus, per the guard added at top of `adaptive_final_correction`). POS/CHROM here should converge to toolbox-verified equivalents. |
| `gui/rppg_core/research.py` | RETAIN | Independent trace-domain implementations: `chrom_rppg` (3–2 / 1.5+1−1.5 projections, alpha per 1.6 s window, butter(3) 0.7–3.5 Hz), `timestamps_to_fs` (median interval, strict monotonic), `resample_rgb_traces` (reject gaps >0.25 s), `measurement_gate` (≥8 s, ≥2 estimators reliability ≥0.25, spread ≤12 BPM, candidate within 12 all / 6 one), `quality_status`. Kept as the RSBVP reference implementation that the toolbox is benchmarked against. |
| `gui/rppg_core/quality.py` (26 KB) | RETAIN/REFACTOR | `QualityConfig`, `SpectralQuality`/`AcquisitionReport`/`AgreementReport`/`TraceReport`, `assess_window` hierarchical gate (face_not_detected → roi_lost → insufficient_frames → irregular_timestamps → warming_up <10 s → excessive_motion → acquisition clipping/dynamic range + ROI coverage + spectral concentration ≥0.20 / SNR ≥3 dB / separation ≥1.5 → estimator agreement ≤12 BPM → ROI agreement → candidate within 12 of all / 6 of one) → `valid`. Exposes `QUALITY_CONCEPTS` (face_tracking, roi_extraction, temporal_acquisition, pulse_signal, algorithm_agreement, availability) and `rejection_telemetry()`. This is the Phase 5 core; thresholds must be re-justified by experiment (not arbitrary). |
| `gui/rppg_core/live.py` (46 KB) | REFACTOR | `LiveSession`: webcam-driven HR/RR/motion, CMS50D oximeter overlay, `TARGET_FPS=30`, `LIVE_RGB_WINDOW_SECONDS=25`, face detection via Haar cascade downscaled (`FACE_DETECT_SCALE=0.5`), `mean_rgb_from_face_box` (central skin crop), rolling-buffer estimation, motion classification, segment handling. Retain function; refactor into the `engine/acquisition/` layer (camera, face tracking, ROI extraction) so the same code serves local and browser-camera paths. |
| `gui/rppg_core/session.py` (33 KB) | RETAIN | Session-level aggregation: append-only readings, per-algorithm series never averaged, non-overlapping-subset standard error, `insufficient` verdict for too little evidence, `NOT_AGGREGATED` (rmssd/sdnn/pnn50/spo2/blood_pressure/hemoglobin with reasons). Kept unchanged — it already embodies the "no fabricated numbers" rule. |
| `gui/rppg_core/remote_live.py` (11 KB) | RETAIN/REFACTOR | Browser-camera frames over `/ws/live` (binary JPEG/PNG or base64 JSON envelope), `decode_frame` (4 MB cap, JPEG/PNG magic bytes, 3-channel requirement), feeds `LiveSession` by substituting only the camera read step. Retain; fold into acquisition layer. |
| `gui/rppg_core/live_eval.py` (21 KB) | RETAIN | Post-recording evaluation vs CMS50D CSV: `evaluate_live_recording`, `contiguous_motion_segments`, writes 6-panel dashboard PNG + summary CSVs. Retain. |
| `gui/rppg_core/device.py` | RETAIN | `CMS50D` serial oximeter. Retain. |
| `gui/rppg_core/version.py` | RETAIN | Version constants. Retain. |
| `gui/rppg_core/__init__.py` | RETAIN | Package init. Retain. |

## 3. Anemia research (`gui/anemia_core/`) — kept independent of toolbox

| Module | Classification | Evidence |
|--------|---------------|----------|
| `gui/anemia_core/image_features.py` (8.8 KB) | RETAIN | `assess_image` (brightness/clip/sharpness/anisotropy QA, research heuristics, no Hb claims), `validate_mask` (researcher-supplied mask validation, never raises). Explicitly "estimates nothing, diagnoses nothing, screens nothing". |
| `gui/anemia_core/quality.py` (7.8 KB) | RETAIN | Composite QA verdict aggregating image/mask/contract components; machine-readable rejection codes; scores are None-not-zero. |
| `gui/anemia_core/evaluation.py` (2.5 KB) | RETAIN | `grouped_holdout` (patient-disjoint splits, leakage rejected), `assert_patient_disjoint`, `regression_metrics` (MAE/RMSE/bias/LoA/R²). Leakage-aware by design. |
| Anemia: no dataset, no model, no trainer | MISSING (by design) | Confirmed absent "by design" — no Hb/diagnostic claims, no invented anemia model. Do not add one without independent validation. |

## 4. Backend API (`gui/backend/main.py`)

| Module | Classification | Evidence |
|--------|---------------|----------|
| `gui/backend/main.py` | REFACTOR | FastAPI app: `POST /api/analyze` (sync, 512 MB video / 20 MB CSV, writes `runs/<run_id>/`), `GET /api/runs`, `GET /api/runs/{id}/files/{name}`, `GET /api/devices`, `/ws/live` (browser-camera frames or host camera; `started`/`frame`/`done`/`error`; record → `live_input.avi` + `live_input_sync.csv` → `evaluate_live_recording`), SPA mount when `RSBVP_FRONTEND_DIST` set, CORS regex for localhost dev only. Routes must be adapted to the Phase 9 endpoint set (`/api/health`, `/api/config`, `/api/engine/methods`, `/api/session/start|stop`, `/api/session/status`, `/api/inference`, `/api/results`, `/api/research/benchmark`, `/api/anemia/analyze`) without duplicating routes or silently changing contracts. |

## 5. Frontend (`gui/frontend/`)

| Module | Classification | Evidence |
|--------|---------------|----------|
| `gui/frontend/package.json` | RETAIN | Vite + React 19 + TS 6 + vitest 5 + `@mediapipe/tasks-vision`. Retain tech unless audit justifies change. |
| `src/App.tsx` | REFACTOR | Offline/Live tabs + "What this cannot tell you" cards. Reorganize into Dashboard, Live rPPG, Signal Laboratory, Anemia Research, Research & Reports, Settings/Engine Config. |
| `src/api.ts` | REFACTOR | `Summary` interface (consensus_hr, hr_{green,pos,chrom}_fft, reliabilities, rr_final, measurement_valid/state/reason, correction flags); `AnalysisResult`; `analyzeUpload`/`listDevices`. Adapt to new endpoints; preserve useful contracts. |
| `src/Live.tsx` | REFACTOR | Always records; `SessionCollector` shared with browser pathway. Align to new acquisition/live UI. |
| `src/rppg/BrowserPulse.tsx` (23 KB) | RETAIN/REFACTOR | Browser rPPG orchestration. |
| `src/rppg/liveDsp.ts` (15 KB) | RETAIN/REFACTOR | Browser Green/POS/CHROM + trace resampling + spectral diagnostics; six quality concepts. Parity-tested with Python. |
| `src/rppg/sessionAggregate.ts` (44 KB) | RETAIN | Browser-side aggregation mirroring `gui/rppg_core/session.py`. |
| `src/rppg/roiGeometry.ts` (33 KB) | RETAIN | ROI geometry + diagnostics. |
| `src/rppg/captureIntegrity.ts` (9 KB) | RETAIN | Capture integrity. |
| `src/rppg/SessionResult.tsx` (19 KB) | RETAIN | Session results UI. |
| `src/rppg/overlay.ts`, `exports.ts`, `estimateKeys.ts`, `provenance.ts`, `cameraEnvironment.ts` | RETAIN | Supporting modules. |

## 6. Tests (`tests/`)

| Module | Classification | Evidence |
|--------|---------------|----------|
| `tests/` (~62 files) | RETAIN/EXTEND | `pytest.ini` testpaths=tests; `conftest.py` puts `gui/` and repo root on sys.path. `tests/test_submodules.py` asserts submodule pins + GPL/RAIL isolation. Extend with toolbox adapter, quality-gating, inference-schema, acquisition-failure, and API tests. |

## 7. Configuration / deployment

| Module | Classification | Evidence |
|--------|---------------|----------|
| `requirements.txt` | REFACTOR | Runtime: fastapi, uvicorn, numpy≥2.0, scipy, pandas, matplotlib, pillow, opencv-python-headless<5, pyserial. Conflicts with toolbox pins (numpy==1.22.0, scipy==1.5.2, opencv 4.5.2.54, torch 2.1.2+cu121, yacs 0.1.8, Python 3.8) and `gui/pyproject.toml` (Python ≥3.12, numpy≥2.5.0, scipy≥1.18.0, pandas≥3.0.3, matplotlib≥3.11.0, opencv-python≥4.13). Must be split into `requirements/` (base / toolbox / dev / cuda) with pinned, tested versions. |
| `gui/pyproject.toml` | REFACTOR | Python ≥3.12 with conflicting pins; must be reconciled with `requirements.txt` and toolbox needs. |
| `.github/workflows/ci.yml` | RETAIN/REFACTOR | CI; extend to run new tests + toolbox adapter tests. |
| `deploy.sh/.cmd/.ps1`, `deploy_env.py`, `deploy_server.py` | RETAIN | Deployment tooling. Retain. |

## 8. Submodules (`tools/`)

| Module | Classification | Evidence |
|--------|---------------|----------|
| `tools/rPPG-Toolbox` | INTEGRATE (via adapter) | Checked out `b7500b8`, RAIL-1.1. Source never copied; adapters call `main.py --config_file` in a user-provided checkout. |
| `tools/pyVHR` | MISSING (uninitialised) | Empty dir; GPL-3.0; optional. |
| `tools/ConjunctivaHb` | MISSING (uninitialised) | Empty dir. |
| `tools/ViT-Anemia-Detection` | MISSING (uninitialised) | Empty dir. |
| `tools/mediapipe` | MISSING (uninitialised) | Empty dir; frontend uses `@mediapipe/tasks-vision` via npm instead. |

## 9. Data / reports / legacy

| Path | Classification | Evidence |
|------|---------------|----------|
| `data/rPPG-10.zip` (82 MB) | RETAIN | Only dataset actually run (`reports/rppg10/`). Not auto-downloaded. |
| `reports/` | RETAIN | Existing experiment outputs. |
| `archive/`, `live codes/`, `offline codes/`, `gui/main.py`, `gui/final_with_PR_n_metrics.py` | REMOVE/ARCHIVE | Legacy scripts outside the target tree; archive rather than delete, do not import. |
| `docs/` (40 existing docs) | RETAIN | Preserve existing research docs; add the five Phase 0 docs + new docs (attribution, licence review, model/dataset cards, limitations, troubleshooting, migration history). |

## Cross-cutting findings affecting all phases

1. **Dependency conflict.** `gui/pyproject.toml` (Python ≥3.12, numpy≥2.5.0/scipy≥1.18.0) vs `requirements.txt` (numpy≥2.0) vs toolbox (Python 3.8, numpy==1.22.0, scipy==1.5.2, opencv 4.5.2.54, torch 2.1.2+cu121). No single environment satisfies all three. Resolution: CPU base env (numpy 2.4.6 / scipy 1.17.1 / cv2 4.14.0, already installed in `.venv`) for RSBVP; toolbox runs in its own pinned environment (or a compatible replica) invoked by the adapter — never mixed in-process. See `docs/DEPENDENCY_COMPATIBILITY.md`.

2. **No streaming/live API upstream.** Toolbox has only `main.py --config_file` over dataset loaders; `unsupervised_predictor` iterates batches over `(T,H,W,3)` frames and returns whole-signature BVP arrays. No per-window export, no streaming. RSBVP must supply its own windowing and per-window record export (Phase 1/3).

3. **Haar cascade path is relative to CWD** (`./dataset/haarcascade_frontalface_default.xml`) — a portability hazard in `BaseLoader.py`. RSBVP must pass an absolute cascade path or ship its own.

4. **Upstream `FS` is a config constant, not measured from timestamps.** RSBVP must resample using actual timestamps before calling toolbox methods (Phase 4).

5. **Missing ≠ zero** is enforced in `schema.py`, `quality.py`, `session.py`, `anemia_core/quality.py`; must remain invariant.

6. **No clinical validation claimed anywhere.** "What this cannot tell you" cards + anemia disclaimers present; must be preserved and extended.

## Audit conclusion

The repository has a solid, already-principled foundation: a backend contract (`base.py`/`schema.py`), a result schema (`BenchmarkRecord`), a quality gate (`quality.py`), session aggregation (`session.py`), leakage-aware anemia evaluation (`anemia_core/evaluation.py`), and a frontend with parity-tested browser DSP. The migration's job is to **recenter on rPPG-Toolbox** via adapters (not copies), **standardize the inference interface**, **build the acquisition layer**, and **document/benchmark honestly** — not to rewrite working code.
