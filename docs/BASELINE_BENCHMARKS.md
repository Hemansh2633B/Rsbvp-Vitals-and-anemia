# RSBVP Baseline Benchmarks

**Status:** Phase 0 plan (pre-implementation). No benchmark values are reported here — none have been measured yet.
**Rule:** No fabricated benchmark values. No synthetic recordings as real-world accuracy evidence. No claimed improvements without running experiments.

## Purpose

Establish a reproducible benchmarking framework for rPPG methods before any migration work claims performance. Baselines are measured, not asserted.

## What will be benchmarked

Classical methods (priority order):
1. CHROM
2. POS
3. GREEN
4. ICA
5. PBV
6. LGI / OMIT — only if supported by the current upstream revision

Neural models (verify actual availability first): TS-CAN, PhysNet, DeepPhys, EfficientPhys, PhysFormer.

## Datasets to evaluate (verify availability/licence/loader for each)

| Dataset | On disk? | Licence | Loader | Status |
|---------|----------|---------|--------|--------|
| rPPG-10 | Yes (`data/rPPG-10.zip`, 82 MB) | — | Already run (`reports/rppg10/`) | Available |
| UBFC-rPPG | No | Verify | `UBFCrPPGLoader.py` (reads `vid.avi` + `ground_truth.txt`) | Not verified |
| PURE | No | Verify | `PURELoader.py` (PNG sequence + JSON, `resample_ppg`) | Not verified |
| MMPD | No | Verify | — | Not verified |
| SCAMPS | No | Verify | Checkpoints exist in `final_model_release/` | Not verified |
| iBVP | No | Verify | Checkpoints exist in `final_model_release/` | Not verified |

Only rPPG-10 is present locally. No auto-download of large datasets. Benchmarks on other datasets run only when the dataset is obtained under its licence and the loader is verified.

## Metrics (from `research/backends/metrics.py`)

Per (reference_bpm, estimate_bpm) pair:
- MAE (bpm), RMSE (bpm), bias (bpm), Bland–Altman LoA lower/upper 95% (bpm)
- Pearson r, MAPE (%), within-3-bpm fraction, within-5-bpm fraction
- `n_pairs` (number of paired windows)
- Availability: windows total, windows with estimate, estimate availability, windows quality ok/low quality/rejected-or-unavailable, rejection reasons
- Participant-bootstrap MAE CI (resampling participants, not windows — overlapping windows are correlated)

## Experimental rules

- Subject-independent splits; fixed seeds; train/val/test separation; no participant leakage.
- Overlapping windows are correlated — pooled statistics descriptive only; participant-level groupings + bootstrap CIs reported separately.
- Classical methods before any neural training.
- Reproducible configurations + config hash on every record.
- Traceable experiment outputs.
- No synthetic-versus-real confusion.
- No benchmark improvement claimed without running the experiment.

## Where results will live

Measured baselines go in `reports/` (existing) and are summarized in the final report (item 13: "Actual benchmark results, if available"). Until experiments run, this document intentionally contains **no numbers**.

## Acceptance criterion for this doc

A baseline benchmark is "established" only when at least one classical method has been run on at least one available dataset (rPPG-10 qualifies) with MAE/RMSE/Pearson/BA bias/LoA/failure rate/valid-window % reported, with configuration hash and toolbox commit recorded. Until then: **no values, no claims.**
