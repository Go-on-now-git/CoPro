"""copro stems: Demucs (htdemucs, CPU, small segments) with a hard RSS guard."""
import os
import re
import subprocess
import time

import numpy as np
import soundfile as sf

VENV_PY = os.environ.get("COPRO_VENV_PY", os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".venv", "bin", "python"))
RSS_LIMIT_MB = 3000
SR = 48000


def _tree_rss_mb(pid):
    """RSS of a process and its children (MB)."""
    total, todo = 0, [pid]
    while todo:
        p = todo.pop()
        try:
            for line in open(f"/proc/{p}/status"):
                if line.startswith("VmRSS:"):
                    total += int(line.split()[1])
                    break
            kids = open(f"/proc/{p}/task/{p}/children").read().split()
            todo += [int(k) for k in kids]
        except (FileNotFoundError, ProcessLookupError, PermissionError):
            pass
    return total / 1024.0


def separate(wav, out_root, segment=7, limit_mb=RSS_LIMIT_MB, log=print):
    """Run demucs; returns (dict stem->path, peak_rss_mb). Raises MemoryError if the guard trips."""
    os.makedirs(out_root, exist_ok=True)
    cmd = [VENV_PY, "-m", "demucs", "-n", "htdemucs", "--segment", str(segment), "-d", "cpu", "--float32", "-o", out_root, wav]
    env = dict(os.environ, OMP_NUM_THREADS="4", MKL_NUM_THREADS="4", PYTHONUNBUFFERED="1")
    logf = open(os.path.join(out_root, "demucs.log"), "w")
    p = subprocess.Popen(cmd, stdout=logf, stderr=subprocess.STDOUT, env=env)
    peak, t0 = 0.0, time.time()
    while p.poll() is None:
        rss = _tree_rss_mb(p.pid)
        peak = max(peak, rss)
        if rss > limit_mb:
            p.kill()
            p.wait()
            raise MemoryError(f"demucs RSS hit {rss:.0f} MB (> {limit_mb} MB guard); killed")
        time.sleep(0.5)
    logf.close()
    if p.returncode != 0:
        raise RuntimeError("demucs failed:\n" + open(os.path.join(out_root, "demucs.log")).read()[-1500:])
    base = os.path.splitext(os.path.basename(wav))[0]
    d = os.path.join(out_root, "htdemucs", base)
    out = {s: os.path.join(d, f"{s}.wav") for s in ("drums", "bass", "other", "vocals")}
    log(f"demucs done in {time.time() - t0:.0f}s, peak RSS {peak:.0f} MB")
    return out, peak


def to48(path, mono=False):
    x, sr = sf.read(path, dtype="float32", always_2d=True)
    if sr != SR:
        from scipy.signal import resample_poly
        from math import gcd
        g = gcd(SR, sr)
        x = resample_poly(x, SR // g, sr // g, axis=0).astype(np.float32)
    if x.shape[1] == 1:
        x = np.repeat(x, 2, axis=1)
    if mono:
        x = x.mean(axis=1, keepdims=True)
    return x


def guess_bpm(path, given=None):
    if given:
        return float(given)
    m = re.search(r"(\d{2,3})\s*bpm", os.path.basename(path), re.I)
    if m:
        return float(m.group(1))
    # onset-envelope autocorrelation, 60..180 BPM
    x = to48(path, mono=True)[:, 0][: SR * 60]
    hop = 512
    nfr = len(x) // hop
    e = np.sqrt((x[: nfr * hop].reshape(nfr, hop) ** 2).mean(axis=1))
    o = np.maximum(0, np.diff(np.log1p(e * 100)))
    o -= o.mean()
    ac = np.correlate(o, o, "full")[len(o) - 1:]
    fps = SR / hop
    lags = np.arange(int(fps * 60 / 180), int(fps * 60 / 60))
    best = lags[np.argmax(ac[lags])]
    bpm = 60 * fps / best
    while bpm < 70:
        bpm *= 2
    return round(bpm, 1)
