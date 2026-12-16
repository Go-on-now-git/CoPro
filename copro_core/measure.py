"""Loudness / peak measurement (BS.1770-4 style) and a simple true-peak mastering limiter."""
import json
import re
import subprocess

import numpy as np
from scipy.ndimage import maximum_filter1d, uniform_filter1d
from scipy.signal import lfilter, resample_poly, sosfilt, butter

SR = 48000
KB1 = [1.53512485958697, -2.69169618940638, 1.19839281085285]
KA1 = [1.0, -1.69065929318241, 0.73248077421585]
KB2 = [1.0, -2.0, 1.0]
KA2 = [1.0, -1.99004745483398, 0.99007225036621]


def kweight(x):
    y = lfilter(KB1, KA1, x, axis=0)
    return lfilter(KB2, KA2, y, axis=0)


def block_power(x, sr=SR, win=0.4, hop=0.1):
    """Mean-square per block (sum over channels) of K-weighted audio."""
    y = kweight(x.astype(np.float64))
    p = (y ** 2).sum(axis=1) if y.ndim == 2 else y ** 2
    w, h = int(win * sr), int(hop * sr)
    if len(p) < w:
        return np.array([p.mean()]) if len(p) else np.array([1e-12])
    c = np.concatenate([[0.0], np.cumsum(p)])
    starts = np.arange(0, len(p) - w + 1, h)
    return (c[starts + w] - c[starts]) / w


def lufs_from_power(bp):
    bp = np.asarray(bp)
    lk = -0.691 + 10 * np.log10(np.maximum(bp, 1e-12))
    g = bp[lk > -70]
    if not len(g):
        return -70.0
    rel = -0.691 + 10 * np.log10(g.mean()) - 10
    g2 = g[(-0.691 + 10 * np.log10(g)) > rel]
    return float(-0.691 + 10 * np.log10(g2.mean())) if len(g2) else -70.0


def lufs(x, sr=SR):
    return lufs_from_power(block_power(x, sr))


def true_peak_env(x, chunk=SR * 10):
    """Per-sample max |x| over channels with 4x oversampled inter-sample peaks."""
    out = np.empty(len(x), np.float32)
    pad = 64
    for a in range(0, len(x), chunk):
        b = min(len(x), a + chunk)
        lo, hi = max(0, a - pad), min(len(x), b + pad)
        seg = x[lo:hi].astype(np.float64)
        up = resample_poly(seg, 4, 1, axis=0)
        m = np.abs(up).max(axis=1).reshape(-1, 4).max(axis=1) if up.ndim == 2 else np.abs(up).reshape(-1, 4).max(axis=1)
        m = np.maximum(m, np.abs(seg).max(axis=1) if seg.ndim == 2 else np.abs(seg))
        out[a:b] = m[a - lo:a - lo + (b - a)]
    return out


def true_peak_db(x):
    return float(20 * np.log10(max(1e-9, true_peak_env(x).max())))


def limit(x, ceiling_db=-1.3, look_ms=1.5, release_ms=80.0):
    ceil = 10 ** (ceiling_db / 20.0)
    pk = true_peak_env(x)
    need = np.minimum(1.0, ceil / np.maximum(pk, 1e-9))
    gr = -20 * np.log10(need)                           # dB of reduction needed, >= 0
    L = max(3, int(look_ms * SR / 1000))
    held = maximum_filter1d(gr, size=2 * L + 1)
    att = uniform_filter1d(held, size=L | 1)
    a = np.exp(-1.0 / (release_ms * SR / 1000.0))
    rel = lfilter([1 - a], [1, -a], att)
    g = np.maximum(att, rel)
    g = np.maximum(g, gr)                               # never under-limit
    gain = 10 ** (-g / 20.0)
    # delay compensation is not needed: the window is centred (look-ahead built in)
    return (x * gain[:, None]).astype(np.float32), float(g.max())


def master(x, target=-11.0, tp=-1.0, iters=4):
    """Gain to target LUFS and true-peak limit. Returns (y, lufs, tp, max_gr_db)."""
    x = x.astype(np.float32)
    hp = butter(2, 25 / (SR / 2), "high", output="sos")
    x = sosfilt(hp, x, axis=0).astype(np.float32)
    g_db = target - lufs(x)
    y, gr, L, T = x, 0.0, None, None
    ceiling = tp - 0.35
    for _ in range(iters):
        y, gr = limit(x * 10 ** (g_db / 20.0), ceiling)
        L = lufs(y)
        T = true_peak_db(y)
        if T > tp - 0.05:
            ceiling -= (T - tp) + 0.1
        if abs(L - target) < 0.15 and T <= tp:
            break
        g_db += target - L
    return y, L, T, gr


def ffmpeg_r128(path):
    r = subprocess.run(["ffmpeg", "-nostats", "-hide_banner", "-i", path, "-filter_complex", "ebur128=peak=true",
                        "-f", "null", "-"], capture_output=True, text=True)
    txt = r.stderr[r.stderr.rfind("Summary:"):]
    out = {}
    for k, pat in (("I", r"I:\s+(-?[\d.]+) LUFS"), ("LRA", r"LRA:\s+(-?[\d.]+) LU"), ("TP", r"Peak:\s+(-?[\d.]+|-inf) dBFS")):
        m = re.search(pat, txt)
        out[k] = float(m.group(1)) if m and m.group(1) != "-inf" else None
    return out


if __name__ == "__main__":
    import sys
    print(json.dumps(ffmpeg_r128(sys.argv[1])))
