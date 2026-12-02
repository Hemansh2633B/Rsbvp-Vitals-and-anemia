"""Extended cross-check: multiple HRs, noise levels, and motion-like artifacts."""
import importlib.util
import sys
import types
from pathlib import Path

import numpy as np
from scipy import sparse

TOOLBOX = Path(__file__).resolve().parent.parent / "tools" / "rPPG-Toolbox"

# --- shim: unsupervised_methods.utils (detrend + process_video only) ---
def _detrend(input_signal, lambda_value):
    signal_length = input_signal.shape[0]
    H = np.identity(signal_length)
    ones = np.ones(signal_length)
    minus_twos = -2 * np.ones(signal_length)
    diags_data = np.array([ones, minus_twos, ones])
    diags_index = np.array([0, 1, 2])
    D = sparse.spdiags(diags_data, diags_index,
                       (signal_length - 2), signal_length).toarray()
    return np.dot(
        (H - np.linalg.inv(H + (lambda_value ** 2) * np.dot(D.T, D))),
        input_signal)


def _process_video(frames):
    RGB = []
    for frame in frames:
        summation = np.sum(np.sum(frame, axis=0), axis=0)
        RGB.append(summation / (frame.shape[0] * frame.shape[1]))
    RGB = np.asarray(RGB)
    return RGB.transpose(1, 0).reshape(1, 3, -1)


utils_shim = types.ModuleType("unsupervised_methods.utils")
utils_shim.detrend = _detrend
utils_shim.process_video = _process_video

pkg_shim = types.ModuleType("unsupervised_methods")
pkg_shim.utils = utils_shim
pkg_shim.__path__ = [str(TOOLBOX / "unsupervised_methods")]
sys.modules["unsupervised_methods"] = pkg_shim
sys.modules["unsupervised_methods.utils"] = utils_shim


def load_tb(module_name, file_name):
    key = f"tb_{module_name}"
    spec = importlib.util.spec_from_file_location(key, str(TOOLBOX / file_name))
    mod = importlib.util.module_from_spec(spec)
    sys.modules[key] = mod
    mod.__dict__["unsupervised_methods"] = pkg_shim
    mod.__dict__["unsupervised_methods.utils"] = utils_shim
    spec.loader.exec_module(mod)
    return mod


tb_pos = load_tb("POS_WANG", "unsupervised_methods/methods/POS_WANG.py")
tb_chrom = load_tb("CHROME_DEHAAN", "unsupervised_methods/methods/CHROME_DEHAAN.py")
tb_ica = load_tb("ICA_POH", "unsupervised_methods/methods/ICA_POH.py")
tb_green = load_tb("GREEN", "unsupervised_methods/methods/GREEN.py")
tb_pbv = load_tb("PBV", "unsupervised_methods/methods/PBV.py")

RSBVP_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RSBVP_ROOT / "research" / "backends"))
from reference_methods import green, chrom, pos, ica, pbv  # noqa: E402

FS = 30.0
H, W = 60, 80
T = 900  # 30 s


def make_frames(hr_bpm, noise_level=0.05, motion_segments=None):
    rng = np.random.default_rng(123)
    t = np.arange(T) / FS
    pulse = np.sin(2 * np.pi * hr_bpm / 60.0 * t)
    base_r = 0.45 + 0.05 * rng.random((T, H, W))
    base_g = 0.30 + 0.05 * rng.random((T, H, W))
    base_b = 0.35 + 0.05 * rng.random((T, H, W))
    mod = (0.10 * pulse)[:, None, None]
    frames = np.stack([base_r, base_g + mod, base_b], axis=-1).astype(np.float32)
    if motion_segments:
        for (start, end, amp) in motion_segments:
            frames[start:end] += amp * rng.random((end - start, H, W, 3))
    return frames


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


def compare(hr_bpm, noise_level, motion):
    frames = make_frames(hr_bpm, noise_level, motion)
    trace = frames.mean(axis=(1, 2))

    results = {}
    for name, tb_fn, rsbvp_fn, needs_fs in [
        ("POS", tb_pos.POS_WANG, pos, True),
        ("CHROM", tb_chrom.CHROME_DEHAAN, chrom, True),
        ("GREEN", tb_green.GREEN, green, False),
        ("ICA", tb_ica.ICA_POH, ica, True),
        ("PBV", tb_pbv.PBV, pbv, False),
    ]:
        try:
            if needs_fs:
                tb_bvp = tb_fn(frames, FS)
            else:
                tb_bvp = tb_fn(frames)
            tb_bvp = np.asarray(tb_bvp, dtype=float).reshape(-1)
            rb_bvp, _ = rsbvp_fn(trace, FS)
            rb_bvp = np.asarray(rb_bvp, dtype=float).reshape(-1)
            min_len = min(len(tb_bvp), len(rb_bvp))
            tb_c = tb_bvp[:min_len] - tb_bvp[:min_len].mean()
            rb_c = rb_bvp[:min_len] - rb_bvp[:min_len].mean()
            denom = np.linalg.norm(tb_c) * np.linalg.norm(rb_c)
            corr = float(tb_c @ rb_c / denom) if denom > 1e-12 else 0.0
            results[name] = (hr_est(tb_bvp), hr_est(rb_bvp), abs(corr))
        except Exception as exc:  # noqa: BLE001
            results[name] = (f"ERR:{type(exc).__name__}", "", 0.0)

    print(f"\n=== HR={hr_bpm} bpm, noise={noise_level}, motion={bool(motion)} ===")
    print(f"{'Method':10} {'Toolbox HR':12} {'RSBVP HR':12} {'|corr|':10} {'Match HR'}")
    for name in ["POS", "CHROM", "GREEN", "ICA", "PBV"]:
        tb_hr, rb_hr, corr = results[name]
        hr_match = "✓" if (isinstance(tb_hr, float) and isinstance(rb_hr, float)
                           and abs(tb_hr - rb_hr) < 2.0) else "✗"
        print(f"{name:10} {str(tb_hr):>12} {str(rb_hr):>12} {corr:10.4f} {hr_match}")


# Clean signals at multiple HRs
compare(55.0, 0.05, None)
compare(75.0, 0.05, None)
compare(95.0, 0.05, None)

# Noisy signals
compare(75.0, 0.20, None)

# Motion artifacts
compare(75.0, 0.05, [(300, 400, 0.30), (600, 700, 0.30)])

print("\nDone — all comparisons complete.")
