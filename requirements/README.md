# RSBVP Requirements

Two environments are maintained and **never mixed in-process**:

| Environment | Purpose | Python | Key pins |
|-------------|---------|--------|----------|
| `base.txt` | RSBVP app/backend, analysis, inference service, tests (CPU) | 3.11 | fastapi, uvicorn, numpy, scipy, opencv-python-headless, pandas, matplotlib, pillow, pyserial, pyyaml, pytest |
| `toolbox.txt` | External rPPG-Toolbox subprocess env (dataset benchmarking / neural only_test) | ~3.8–3.11 | numpy==1.22.0, scipy==1.5.2, opencv-python==4.5.2.54, yacs==0.1.8, (torch 2.1.2+cu121 optional for neural) |
| `dev.txt` | Dev/test tooling | 3.11 | pytest, httpx, ... |
| `cuda.txt` | Optional CUDA stack (untested — no GPU in this environment) | — | torch, torchvision + CUDA |

## Install (RSBVP base, CPU)

```
python3 -m venv .venv
.venv/bin/pip install -r requirements/base.txt -r requirements/dev.txt
```

## Install (rPPG-Toolbox subprocess, optional)

The toolbox is invoked by `engine/integration/toolbox_adapter.py` via
`python main.py --config_file ...` in a user-provided checkout at
`tools/rPPG-Toolbox` (pinned `b7500b8`). Set up a *separate* venv:

```
python3 -m venv ~/rsbvp-toolbox-env
~/rsbvp-toolbox-env/bin/pip install -r requirements/toolbox.txt
export RSBVP_RPPG_TOOLBOX_PATH=/home/user/Rsbvp-Vitals-and-anemia/tools/rPPG-Toolbox
export RSBVP_RPPG_TOOLBOX_PYTHON=~/rsbvp-toolbox-env/bin/python
```

Neural `only_test` requires torch 2.1.2+cu121 (CUDA build) per the toolbox's
`setup.sh`; CPU-only torch is untested for neural inference and GPU
compatibility is not claimed.

## Why two environments

- `gui/pyproject.toml` (Python ≥3.12, numpy≥2.5.0/scipy≥1.18.0) conflicts with
  `requirements.txt` (numpy≥2.0) and with the toolbox (Python 3.8,
  numpy==1.22.0, scipy==1.5.2). No single environment satisfies all three.
- RSBVP never imports toolbox Python in-process; the subprocess boundary
  isolates the incompatible dependency sets.

## Versions recorded per run

RSBVP Python + package versions (base env); toolbox commit
`b7500b848f84ad7f86e277b4612563b69f4f88f9` + toolbox Python env; checkpoint
basename + sha256 (from `RSBVP_MODEL_ROOT` / `final_model_release/`); frontend
node/npm + package.json lock.
