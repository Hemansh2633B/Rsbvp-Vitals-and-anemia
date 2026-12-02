# RSBVP Migration Roadmap — Milestones 0–9

**Status:** Phase 0 plan (pre-implementation)
**Branch:** `arena/5f61af3d-rsbvp-vitals-and-anemia` (from `main` @ `b7abdf9`)
**Rule:** Milestones are sequential. At each: inspect → change → test → fix → document → record changed files/completed/limitations. Never mark complete on code generation alone. Blocked items are documented; work continues on non-blocked items.

## Milestone 0 — Repository audit & licensing review (THIS DOC SET)

**Goal:** Complete audit of every important module (RETAIN/REPLACE/REFACTOR/MERGE/REMOVE/MISSING) with code evidence; record upstream commit & licence.

**Deliverables (this phase):**
- `docs/MIGRATION_AUDIT.md` — full module classification with evidence ✅ (this doc set)
- `docs/TARGET_ARCHITECTURE.md` — target tree & layer responsibilities ✅
- `docs/DEPENDENCY_COMPATIBILITY.md` — two-environment resolution ✅
- `docs/MIGRATION_ROADMAP.md` — this plan ✅
- `docs/BASELINE_BENCHMARKS.md` — no fabricated values ✅

**Done:** rPPG-Toolbox submodule checked out at `b7500b8`; upstream `main.py`/`config.py`/loaders/classical methods/neural models/trainers/evaluation read; RSBVP backend/frontend/anemia/core read.

**Exit criteria:** Five Phase 0 docs written; upstream commit & RAIL-1.1 licence recorded; dependency conflict documented; module classification complete.

## Milestone 1 — Toolbox integration & dependency compatibility

**Goal:** Reproducible integration layer; rPPG-Toolbox reachable via adapters; two environments working.

**Work:**
- Create `engine/rppg_toolbox/upstream/` pointer to submodule (already checked out).
- Create `engine/integration/toolbox_adapter.py`:
  - Subprocess path (existing contract): generate YAML, run `python main.py --config_file`, parse aggregate metrics, emit `backend_output_type="aggregate"` records.
  - In-process trace path (new): load toolbox unsupervised predictor functions (POS_WANG/CHROME_DEHAAN/ICA_POH/GREEN/LGI/PBV/OMIT) as NumPy/SciPy over `(T,1,1,3)`-reshaped trace input, OR reimplement identical math in-process (avoid `np.mat`). Own windowing + per-window record export. No streaming API invented.
  - Record toolbox commit `b7500b8` + Python env on every run.
- Create `engine/integration/model_registry.py` — neural checkpoint provenance (DeepPhys/PhysNet/TS-CAN/EfficientPhys/PhysFormer), `RSBVP_MODEL_ROOT` + sha256, `checkpoint_status()`. No auto-download.
- Create `engine/integration/config_manager.py` — experiment configs + `configuration_hash`.
- Create `requirements/` (base/toolbox/dev/cuda/README).
- Verify `.venv` (Env A) imports cleanly; verify toolbox subprocess can be invoked (Env B) if a compatible env can be assembled; otherwise document the blocker.
- Tests: adapter instantiation, config hash stability, checkpoint status reporting, missing-toolbox graceful degradation.

**Exit criteria:** Toolbox reachable via adapter; Env A + Env B documented; graceful degradation when toolbox unavailable; tests pass.

**Known risk:** Toolbox pins Python 3.8 / numpy 1.22 / scipy 1.5.2 — may not install cleanly on modern Python. If Env B cannot be assembled, document as BLOCKED for toolbox subprocess; continue with in-process classical methods + neural deferred.

## Milestone 2 — Classical algorithm migration (CHROM/POS/GREEN/ICA/PBV, +LGI/OMIT if supported)

**Goal:** Verified toolbox classical algorithms as primary; RSBVP reference kept for cross-check.

**Work:**
- Verify each toolbox classical method: implementation, input format (`(T,H,W,3)` frames or `(n,3)` trace), output format (1-D BVP), fs assumptions, preprocessing, filtering, normalization.
- CHROM: band-pass 0.7–2.5 Hz, 1.6 s windows (toolbox) vs RSBVP butter(3) 0.7–3.5 Hz — document difference.
- POS: 1.6 s windows, detrend λ=100, Butterworth 0.75–3 Hz (toolbox) — document difference.
- GREEN: spatial-mean RGB per frame, green channel bandpassed.
- ICA: 0.7–2.5 Hz, JADE ICA via `np.mat` (toolbox) vs RSBVP FastICA deflation — document difference.
- PBV: video-domain; toolbox only. Trace-domain approximation in `reference_methods.py` kept as cross-check only.
- LGI/OMIT: investigate support in current upstream revision; if unsupported, report as such (do not assume).
- Align `engine/integration/toolbox_adapter.py` in-process path to verified behavior.
- Tests: each method on known synthetic trace + real recording; input/output contract tests; fs assumption tests.

**Exit criteria:** CHROM/POS/GREEN/ICA/PBV execute correctly via adapter; differences from legacy RSBVP documented; LGI/OMIT availability confirmed or documented unsupported.

## Milestone 3 — Unified inference interface (Phase 3 schema)

**Goal:** Every method behind one interface; consistent `BenchmarkRecord` schema.

**Work:**
- Create `engine/integration/inference_service.py`:
  - Input validation (`RecordingInput` contract).
  - Video-window processing via `iter_windows` (drops short tails, never pads).
  - Algorithm selection from registry.
  - Inference execution with try/error → `errors` field; `estimated_hr_bpm=None` on failure (never fabricated).
  - Result normalization to `BenchmarkRecord` schema v1: algorithm, engine, engine_version (toolbox commit or "rsbvp_native"/"rsbvp_reference"), model_version (checkpoint basename+sha256 or null), session_id, config_id, sampling_rate_hz, window_duration_s, signal_quality, measurement_available (bool), rejection_reasons, processing_errors, timestamp_s, window_end_s, pulse_signal (list|null).
- Wire `research/backends/schema.py` `BenchmarkRecord` as the canonical record (already exists — adopt, extend if a field is missing).
- Tests: schema validation, missing≠zero, error handling → null not zero, config hash on every record, per-window record export.

**Exit criteria:** Unified interface works for at least Green/POS/CHROM; schema complete; failure returns null + reasons, never fabricated values.

## Milestone 4 — Real-time acquisition integration (Phase 4)

**Goal:** Robust acquisition layer; actual timestamps; variable FPS; face/ROI tracking; rolling buffers; no per-window model restarts.

**Work:**
- Create `engine/acquisition/camera.py`: webcam + smartphone input, actual per-frame timestamps, FPS monitoring, dropped-frame detection, bounded rolling buffer, camera interruption → explicit error.
- Create `engine/acquisition/face_tracking.py`: detection + tracking; temporary face loss → `face_not_detected`/`roi_lost`, buffer preserved, no invalid ROI processing.
- Create `engine/acquisition/roi_extraction.py`: forehead/left/right-cheek ROIs; mean RGB extraction; `(n,3)` traces with timestamps.
- Adapter supplies toolbox the input representation it expects (frames `(T,H,W,3)` or traces `(n,3)`); no streaming API invented.
- Wire `/ws/live` + `remote_live.py` path to the same acquisition layer.
- Tests: variable FPS, dropped frames, partial face, camera interruption, short recording, invalid ROI — each must not produce misleading results.

**Exit criteria:** Live acquisition runs with actual timestamps; face loss handled safely; no buffer growth; no per-window model restart.

## Milestone 5 — Signal quality & physiological validation (Phase 5)

**Goal:** Independent QA subsystem; explicit rejection reasons; evaluation metrics.

**Work:**
- `analysis/signal_quality/`: hierarchical gate (face_tracking, roi_extraction, temporal_acquisition, pulse_signal, algorithm_agreement, availability); configurable thresholds re-justified by experiment (not arbitrary); `rejection_telemetry()`.
- Rejection reasons: `face_not_detected`, `roi_lost`, `insufficient_frames`, `irregular_timestamps`, `warming_up`, `excessive_motion`, `low_concentration`, `low_snr`, `weak_separation`, `estimator_disagreement`, `roi_agreement`, `candidate_disagreement`.
- Evaluation metrics (MAE/RMSE/Pearson/BA bias/LoA/failure rate/valid-window %) in `research/backends/metrics.py` (already exists — adopt).
- Agreement ≠ accuracy documented; high-quality signal ≠ clinical accuracy documented.
- Tests: quality gate on clean vs poor-light vs motion vs partial-face recordings; telemetry recording.

**Exit criteria:** QA gates work; rejection reasons explicit; metrics computable; no agreement→accuracy conflation.

## Milestone 6 — Datasets & neural-model infrastructure (Phase 6)

**Goal:** Dataset infrastructure verified; subject-independent splits; classical before NN.

**Work:**
- Verify UBFC-rPPG, PURE, MMPD, SCAMPS, iBVP availability/licence/loaders. Document each (available or not; licence; access conditions).
- `datasets/`: manifests + subject-independent splits; fixed seeds; train/val/test separation; no leakage; no auto-download.
- Neural models (TS-CAN/PhysNet/DeepPhys/EfficientPhys/PhysFormer): verify actual upstream availability; checkpoints in `final_model_release/` (bundled, no download). Preprocessing replicated exactly (Haar cascade absolute path, 72×72, DATA_TYPE, chunking 180/128/160) before any inference claim.
- Classical methods first; neural training only after a reproducible baseline exists.
- Tests: split disjointness, loader behavior on available data, checkpoint sha256 verification.

**Exit criteria:** Dataset inventory complete; splits leakage-free; classical baseline run before any neural training; neural checkpoint provenance documented.

**Likely blockers:** Large datasets not present locally (82 MB rPPG-10 is the only one on disk); no auto-download — document which datasets are unavailable and cannot be benchmarked yet.

## Milestone 7 — Physiology layer (Phase 7)

**Goal:** HR/HRV/respiration/aggregation separate from inference.

**Work:**
- `analysis/heart_rate/`: HR from valid rPPG; stability/confidence per window; reference comparison.
- `analysis/hrv/`: PRV only; distinct from ECG-HRV; quality-gated; no clinical equivalence claim.
- `analysis/respiration/`: investigated methods + documented limitations; no unsupported estimates.
- `analysis/aggregation/`: accepted/rejected window counts; temporal variation preserved; no window-as-participant; session consensus agreement-checked; `insufficient` verdict when too little evidence.
- Tests: aggregation on synthetic sessions with known accept/reject patterns; PRV≠ECG-HRV documentation.

**Exit criteria:** Physiology layer runs; HRV explicitly PRV; aggregation honest about rejected windows.

## Milestone 8 — Anemia research reconstruction (Phase 8)

**Goal:** Anemia independent of toolbox; audited; no Hb claims.

**Work:**
- Audit `gui/anemia_core/` (image_features, quality, evaluation) — keep.
- Separate pipelines: conjunctiva QA, nailbed QA, image QA, color-feature extraction, dataset/label management, experiments, validation reporting.
- No Hb/diagnostic claims; no invented anemia model; `regression_metrics` + `grouped_holdout` already leakage-aware.
- Tests: QA rejection reasons; split disjointness.

**Exit criteria:** Anemia pipeline independent; no Hb claims; no invented model.

## Milestone 9 — Frontend & backend integration + regression testing & release (Phases 9–10–11)

**Goal:** UI reorganized; API adapted; tests comprehensive; release docs.

**Work:**
- `app/frontend/`: reorganize into Dashboard, Live rPPG, Signal Laboratory, Anemia Research, Research & Reports, Settings/Engine Config. Expose camera/face/ROI/quality/algorithm/status/availability/rejections/history/benchmarks.
- `app/backend/`: adapt to GET /api/health, /api/config, /api/engine/methods; POST /api/session/start|stop; GET /api/session/status; POST /api/inference; GET /api/results; POST /api/research/benchmark; POST /api/anemia/analyze. Preserve `/api/analyze`, `/api/runs`, `/api/devices`, `/ws/live` contracts.
- CPU-only tested; lazy model loading; memory monitoring; controlled concurrency; cleanup; no auto downloads.
- Tests: unit + algorithm integration + input validation + API + frontend + session lifecycle + camera failure + invalid ROI + signal quality + model loading + CPU inference + GPU-where-available + regression. Failure conditions: poor light, motion, partial face, missing frames, variable FPS, camera interruption, short recordings, invalid input, missing weights, low quality — none produce misleading results.
- Docs: README, install, architecture, attribution, licence review, model/dataset/API docs, benchmark methodology, limitations, troubleshooting, migration history.

**Exit criteria:** All acceptance criteria met (see docs/MIGRATION_AUDIT.md + final report criteria); tests pass; documentation complete.

## Final report (20 items)

At completion, produce a final report distinguishing COMPLETED / PARTIALLY COMPLETED / BLOCKED / NOT IMPLEMENTED across:
1. Executive summary
2. Original vs new architecture
3. Modules retained
4. Modules replaced
5. Modules removed & reasons
6. New modules
7. Toolbox version & commit
8. Dependency changes
9. Licence findings
10. Algorithms integrated
11. Dataset integrations
12. Test results
13. Actual benchmark results (if available — no fabrication)
14. Performance measurements
15. Known limitations
16. Remaining tasks
17. Deployment instructions
18–20. (as needed)

**Do not report successful migration if any critical acceptance criterion is unmet.**
