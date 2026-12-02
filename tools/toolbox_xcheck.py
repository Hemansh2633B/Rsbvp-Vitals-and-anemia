"""Cross-check: run actual rPPG-Toolbox classical methods vs RSBVP reference ports.

Generates synthetic (T,H,W,3) video frames with an embedded pulse at a known HR,
computes spatial-mean RGB traces, runs toolbox POS/CHROM/GREEN/ICA/PBV/LGI/OMIT
and the RSBVP reference ports, and reports per-window HR estimates + BVP correlation.

Needs: Python 3.11 + numpy==1.26.4 + scipy==1.13.1 (NumPy 1.x still has np.mat).
Run with: tools/toolbox-xcheck-env/bin/python tools/toolbox_xcheck.py
"""
import importlib.util
import sys
from pathlib import Path

import numpy as np

TOOLBOX = Path(__file__).resolve().parent.parent / "tools" / "rPPG-Toolbox"

# ---------------------------------------------------------------------------
# Shim: unsupervised_methods.utils (only detrend + process_video needed by the
# classical methods; the real utils.py also imports cv2/skimage/sklearn which
# we deliberately don't install in this env)
# ---------------------------------------------------------------------------
import types

utils_shim = types.ModuleType("unsupervised_methods.utils")
utils_shim.__file__ = str(TOOLBOX / "unsupervised_methods" / "utils.py")
utils_shim.__dict__.update(
    detrend=None, process_video=None  # placeholders, filled below
)

# detrend (copied from toolbox utils.py, scipy.sparse + numpy only)
from scipy import sparse  # noqa: E402


def _detrend(input_signal, lambda_value):
    signal_length = input_signal.shape[0]
    H = np.identity(signal_length)
    ones = np.ones(signal_length)
    minus_twos = -2 * np.ones(signal_length)
    diags_data = np.array([ones, minus_twos, ones])
    diags_index = np.array([0, 1, 2])
    D = sparse.spdiags(diags_data, diags_index,
                       (signal_length - 2), signal_length).toarray()
    filtered_signal = np.dot(
        (H - np.linalg.inv(H + (lambda_value ** 2) * np.dot(D.T, D))),
        input_signal)
    return filtered_signal


def _process_video(frames):
    RGB = []
    for frame in frames:
        summation = np.sum(np.sum(frame, axis=0), axis=0)
        RGB.append(summation / (frame.shape[0] * frame.shape[1]))
    RGB = np.asarray(RGB)
    RGB = RGB.transpose(1, 0).reshape(1, 3, -1)
    return np.asarray(RGB)


utils_shim.detrend = _detrend
utils_shim.process_video = _process_video

# Parent package shim (provides .utils but nothing else)
pkg_shim = types.ModuleType("unsupervised_methods")
pkg_shim.__path__ = [str(TOOLBOX / "unsupervised_methods")]
pkg_shim.utils = utils_shim
sys.modules["unsupervised_methods"] = pkg_shim
sys.modules["unsupervised_methods.utils"] = utils_shim

# ---------------------------------------------------------------------------
# Load each toolbox method module directly from file (bypasses package __init__)
# ---------------------------------------------------------------------------
METHOD_FILES = {
    "POS_WANG": "unsupervised_methods/methods/POS_WANG.py",
    "CHROME_DEHAAN": "unsupervised_methods/methods/CHROME_DEHAAN.py",
    "ICA_POH": "unsupervised_methods/methods/ICA_POH.py",
    "GREEN": "unsupervised_methods/methods/GREEN.py",
    "LGI": "unsupervised_methods/methods/LGI.py",
    "PBV": "unsupervised_methods/methods/PBV.py",
    "OMIT": "unsupervised_methods/methods/OMIT.py",
}


def load_toolbox_method(module_name, file_name):
    mod_key = f"tb_{module_name}"
    spec = importlib.util.spec_from_file_location(
        mod_key, str(TOOLBOX / file_name))
    mod = importlib.util.module_from_spec(spec)
    # Register in sys.modules BEFORE exec so relative imports resolve
    sys.modules[mod_key] = mod
    # Inject the shimmed utils so `from unsupervised_methods import utils` works
    mod.__dict__["unsupervised_methods"] = pkg_shim
    mod.__dict__["unsupervised_methods.utils"] = utils_shim
    spec.loader.exec_module(mod)
    return mod


tb_pos = load_toolbox_method("POS_WANG", METHOD_FILES["POS_WANG"])
tb_chrom = load_toolbox_method("CHROME_DEHAAN", METHOD_FILES["CHROME_DEHAAN"])
tb_ica = load_toolbox_method("ICA_POH", METHOD_FILES["ICA_POH"])
tb_green = load_toolbox_method("GREEN", METHOD_FILES["GREEN"])
tb_lgi = load_toolbox_method("LGI", METHOD_FILES["LGI"])
tb_pbv = load_toolbox_method("PBV", METHOD_FILES["PBV"])
tb_omit = load_toolbox_method("OMIT", METHOD_FILES["OMIT"])

# ---------------------------------------------------------------------------
# Import RSBVP reference ports
# ---------------------------------------------------------------------------
RSBVP_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RSBVP_ROOT / "research" / "backends"))
from reference_methods import green, chrom, pos, ica, pbv  # noqa: E402

FS = 30.0
H, W = 72, 96
T = 720  # 24 s @ 30 Hz
HR_BPM = 66.0  # embedded pulse

# ---------------------------------------------------------------------------
# Synthetic video frames with embedded pulse
# ---------------------------------------------------------------------------
rng = np.random.default_rng(42)
t = np.arange(T) / FS
pulse = np.sin(2 * np.pi * HR_BPM / 60.0 * t)

base_r = 0.45 + 0.05 * rng.random((T, H, W))
base_g = 0.30 + 0.05 * rng.random((T, H, W))
base_b = 0.35 + 0.05 * rng.random((T, H, W))

mod = 0.10 * pulse[:, None, None]
frames = np.stack([base_r, base_g + mod, base_b], axis=-1).astype(np.float32)

trace = frames.mean(axis=(1, 2))  # (T, 3) spatial-mean RGB trace

# ---------------------------------------------------------------------------
# Run toolbox methods
# ---------------------------------------------------------------------------
toolbox_results = {}
for name, fn, needs_fs in [
    ("POS", tb_pos.POS_WANG, True),
    ("CHROM", tb_chrom.CHROME_DEHAAN, True),
    ("GREEN", tb_green.GREEN, False),
    ("ICA", tb_ica.ICA_POH, True),
    ("PBV", tb_pbv.PBV, False),
    ("LGI", tb_lgi.LGI, False),
    ("OMIT", tb_omit.OMIT, False),
]:
    try:
        if needs_fs:
            bvp = fn(frames, FS)
        else:
            bvp = fn(frames)
        bvp = np.asarray(bvp, dtype=float).reshape(-1)
        toolbox_results[name] = bvp
    except Exception as exc:  # noqa: BLE001
        toolbox_results[name] = f"ERROR: {exc}"

# ---------------------------------------------------------------------------
# Run RSBVP reference ports
# ---------------------------------------------------------------------------
rsbvp_results = {}
for name, fn in [
    ("POS", pos),
    ("CHROM", chrom),
    ("GREEN", green),
    ("ICA", ica),
    ("PBV", pbv),
]:
    try:
        bvp, meta = fn(trace, FS)
        bvp = np.asarray(bvp, dtype=float).reshape(-1)
        rsbvp_results[name] = bvp
    except Exception as exc:  # noqa: BLE001
        rsbvp_results[name] = f"ERROR: {exc}"

# ---------------------------------------------------------------------------
# Compare: correlation + HR estimate per method
# ---------------------------------------------------------------------------
print(f"{'Method':10} {'Toolbox HR':12} {'RSBVP HR':12} {'BVP |corr|':10} {'Status'}")
print("-" * 64)


def hr_est(sig, fs=FS):
    n = len(sig)
    if n < 16:
        return None
    centered = sig - sig.mean()
    power = np.abs(np.fft.rfft(centered)) ** 2
    freqs = np.arange(power.size) * fs / n
    band = (freqs >= 0.7) & (freqs <= 3.5)
    if not band.any():
        return None
    pf = power[band]
    ff = freqs[band]
    return float(ff[int(np.argmax(pf))] * 60.0)


for name in ["POS", "CHROM", "GREEN", "ICA", "PBV"]:
    tb = toolbox_results.get(name)
    rb = rsbvp_results.get(name)
    if isinstance(tb, str) or isinstance(rb, str):
        tb_s = tb if isinstance(tb, str) else ""
        rb_s = rb if isinstance(rb, str) else ""
        print(f"{name:10} {tb_s:>12} {rb_s:>12} {'--':>10} ERROR")
        continue

    min_len = min(len(tb), len(rb))
    tb_c = tb[:min_len] - tb[:min_len].mean()
    rb_c = rb[:min_len] - rb[:min_len].mean()
    denom = np.linalg.norm(tb_c) * np.linalg.norm(rb_c)
    corr = float(tb_c @ rb_c / denom) if denom > 1e-12 else 0.0

    tb_hr = hr_est(tb)
    rb_hr = hr_est(rb)
    status = "MATCH" if abs(corr) > 0.90 else ("CLOSE" if abs(corr) > 0.70 else "DIVERGE")
    print(f"{name:10} {str(tb_hr):>12} {str(rb_hr):>12} {abs(corr):10.4f} {status}")

print("\nLegend: HR in bpm; embedded truth = %.1f bpm" % HR_BPM)
print("Toolbox: POS/CHROM/ICA filter 0.75–3 Hz, window 1.6 s")
print("RSBVP:   all methods filter 0.7–3.5 Hz, window 1.6 s")
print("Both consume spatial-mean RGB per frame as input.")
