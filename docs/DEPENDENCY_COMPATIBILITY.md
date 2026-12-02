# RSBVP Dependency Compatibility

**Status:** Phase 0 design (pre-implementation)
**Python env probed:** system Python 3.11.2 (bare — no numpy/scipy/cv2/torch/pytest; no venv). A venv was created at `/home/user/Rsbvp-Vitals-and-anemia/.venv` with: numpy 2.4.6, scipy 1.17.1, opencv-python-headless 4.14.0, scikit-image 0.26.0, scikit-learn 1.9.1, fastapi 0.165.0, plus pytest, pandas, matplotlib, pillow, pyserial, pyyaml, httpx.
**Node:** 22.22.3 / npm 10.9.8.
**GPU:** none available (2 CPUs, 3.8 GB RAM). CPU-only tested; CUDA untested and unclaimed.

## The conflict (audit finding)

Three dependency specifications disagree, and no single environment satisfies all three:

| Source | Python | NumPy | SciPy | OpenCV | Torch | Notes |
|--------|--------|-------|-------|--------|-------|-------|
| `requirements.txt` (RSBVP runtime) | ≥3.11 | ≥2.0 | any | <5 (headless) | — | RSBVP app/backend |
| `gui/pyproject.toml` (RSBVP gui) | ≥3.12 | ≥2.5.0 | ≥1.18.0 | ≥4.13 | — | GUI spec; conflicts with requirements.txt |
| `tools/rPPG-Toolbox/requirements.txt` (upstream) | 3.8 | ==1.22.0 | ==1.5.2 | 4.5.2.54 | 2.1.2+cu121 | Toolbox, Python 3.8 era |

- `requirements.txt` vs `gui/pyproject.toml`: Python floor differs (3.11 vs 3.12) and numpy floor differs (2.0 vs 2.5.0). Matplotlib ≥3.11.0 / scipy ≥1.18.0 / pandas ≥3.0.3 in pyproject are future-leaning pins not yet on PyPI at audit time — treat as aspirational, not installable.
- Toolbox vs RSBVP: toolbox targets Python 3.8 with numpy 1.22 / scipy 1.5.2. RSBVP venv uses numpy 2.4.6 / scipy 1.17.1 / cv2 4.14.0. These are **incompatible in-process**.

## Resolution: two environments, never mixed

**Environment A — RSBVP base (CPU, `.venv`, already installed):**
Python 3.11.2, numpy 2.4.6, scipy 1.17.1, opencv-python-headless 4.14.0, fastapi 0.165.0, uvicorn, pandas, matplotlib, pillow, pyserial, pytest, pyyaml, httpx, scikit-image, scikit-learn.
- Used by: `app/backend`, `app/frontend` build, `analysis/`, `research/backends` in-process adapters (native/reference), tests.
- CPU-only. No torch required unless neural `only_test` is invoked through the toolbox subprocess.

**Environment B — rPPG-Toolbox (subprocess, separate, user-provided checkout):**
The toolbox is invoked by `engine/integration/toolbox_adapter.py` via `python main.py --config_file ...` in its own checkout. It must run in an environment matching its pins as closely as practical: Python ~3.8–3.11, numpy==1.22.0, scipy==1.5.2, opencv-python==4.5.2.54, yacs==0.1.8, and torch 2.1.2+cu121 only if neural inference is needed (CUDA build; untested here — CPU-only torch may suffice for `only_test` but is untested).
- `mamba-ssm` and `causal-conv1d` are needed ONLY for PhysMamba (not in RSBVP's priority model list) — not installed.
- `final_model_release/` checkpoints (~40 `.pth`, 298 MB) are bundled locally — no download needed.

**Boundary:** RSBVP never imports toolbox Python modules in-process (except potentially reimplementing identical classical math). The subprocess boundary isolates the incompatible dependency sets. The adapter records the toolbox Python environment used on every run for reproducibility.

## requirements/ layout (to be created)

```
requirements/
├── base.txt          # RSBVP CPU runtime (fastapi, uvicorn, numpy, scipy, opencv-python-headless, pandas, matplotlib, pillow, pyserial, pyyaml)
├── toolbox.txt       # optional toolbox subprocess env pins (numpy==1.22.0, scipy==1.5.2, opencv-python==4.5.2.54, yacs==0.1.8, [torch])
├── dev.txt           # pytest + dev tools
├── cuda.txt          # optional CUDA torch/torchvision — NOT installed by default, untested here
└── README.md         # install instructions for both environments
```

Installation:
```
# RSBVP base (CPU, this repo)
python3 -m venv .venv
.venv/bin/pip install -r requirements/base.txt -r requirements/dev.txt

# Toolbox subprocess (separate venv, only if using toolbox algorithms/neural)
python3 -m venv /path/to/toolbox-env
# pin per tools/rPPG-Toolbox/requirements.txt; torch 2.1.2+cu121 optional for neural only_test
```

## Capability matrix (what works where)

| Capability | Env A (RSBVP base) | Env B (toolbox subprocess) |
|--------------|-------------------|---------------------------|
| Classical Green/POS/CHROM (in-process) | ✅ (native/reference backends) | ✅ (toolbox unsupervised) |
| Toolbox classical via subprocess | — | ✅ |
| Neural only_test (DeepPhys/PhysNet/TS-CAN/EfficientPhys/PhysFormer) | — | ✅ (checkpoints bundled) |
| FastAPI backend | ✅ | — |
| Frontend dev (Vite) | ✅ (node/npm) | — |
| GPU/CUDA inference | ❌ (no GPU) | ❓ untested — do not claim |
| Auto model/dataset download | ❌ (none) | ❌ (none) |

## What is NOT installed and NOT claimed

- torch / torchvision: not installed in Env A. Neural model support is documented as "delegated to toolbox subprocess; verify before claiming." No GPU compatibility claim.
- CUDA: no GPU present; `cuda.txt` is optional and untested.
- MediaPipe Python: not installed; face tracking in `engine/acquisition/` uses OpenCV Haar cascade (already a dependency). Frontend uses `@mediapipe/tasks-vision` via npm — separate, frontend-only.
- mamba-ssm / causal-conv1d: not needed for RSBVP's priority models; not installed.

## Recorded versions (for reproducibility)

To be recorded in each benchmark/run:
- RSBVP Python: `sys.version`, numpy/scipy/cv2/fastapi versions (Env A).
- Toolbox: commit `b7500b848f84ad7f86e277b4612563b69f4f88f9`, Python env used, `tools/rPPG-Toolbox/requirements.txt` pins.
- Checkpoints: basename + sha256 (from `RSBVP_MODEL_ROOT` / `final_model_release/`).
- Frontend: node/npm + package.json lock.
