"""Taste profile from Justin's own finished tracks (analysis only; never used as samples).

copro taste  ->  ~/Studio/CoPro/taste.json : per-track BPM, key, LUFS, true peak, spectral balance
(sub/low/low-mid/mid/high/air share in dB), stereo correlation (full + <250 Hz), crest, and averages.
"""
import json
import os
import subprocess

import numpy as np
from scipy.signal import butter, sosfilt

from . import catalog as CAT
from . import measure as M

SR = 48000
OUT = os.path.expanduser("~/Studio/CoPro/taste.json")
H = os.path.expanduser("~")
TRACKS = [
    f"{H}/Music/Phone-Vault/NSAI-Masters/Pink Waters 2.0 MASTERED.wav",
    f"{H}/Music/unsorted sounds/unsorted audio/great dane - NSAI master.wav",
    f"{H}/Music/unsorted sounds/unsorted audio/i aint think much about it - mastered.wav",
    f"{H}/Music/unsorted sounds/unsorted audio/Casket Full of Racks.wav",
    f"{H}/Music/unsorted sounds/Proton Drive Download - 2026-11-25/villas on mars .wav",
    f"{H}/Music/unsorted sounds/unsorted audio/couchie bass .wav",
    f"{H}/Music/unsorted sounds/Proton Drive Download - 2026-11-25/kneed da dough .wav",
    f"{H}/Music/unsorted sounds/unsorted audio/im trilla killa .wav",
]
BANDS = [("sub", 20, 60), ("low", 60, 250), ("lowmid", 250, 1000), ("mid", 1000, 4000), ("high", 4000, 10000), ("air", 10000, 20000)]


def decode(path, start=15, dur=150):
    cmd = ["ffmpeg", "-v", "error", "-ss", str(start), "-t", str(dur), "-i", path, "-ac", "2", "-ar", str(SR), "-f", "f32le", "-"]
    b = subprocess.run(cmd, capture_output=True, check=True).stdout
    return np.frombuffer(b, np.float32).reshape(-1, 2).copy()


def bpm_of(m):
    hop = 512
    n = len(m) // hop
    e = np.sqrt((m[: n * hop].reshape(n, hop) ** 2).mean(axis=1))
    o = np.maximum(0, np.diff(np.log1p(e * 100)))
    o -= o.mean()
    ac = np.correlate(o, o, "full")[len(o) - 1:]
    fps = SR / hop
    lags = np.arange(int(fps * 60 / 180), int(fps * 60 / 60))
    bpm = 60 * fps / lags[np.argmax(ac[lags])]
    while bpm < 65:
        bpm *= 2
    return round(float(bpm), 1)


def analyze(path):
    x = decode(path)
    m = x.mean(axis=1)
    out = dict(file=os.path.basename(path), seconds_analyzed=round(len(x) / SR, 1))
    out["bpm_est"] = bpm_of(m)
    out["key_est"] = CAT.detect_key(m, SR)
    out["lufs"] = round(M.lufs(x), 2)
    out["true_peak_db"] = round(M.true_peak_db(x), 2)
    tot = float(np.mean(m.astype(np.float64) ** 2)) + 1e-12
    bal = {}
    for name, lo, hi in BANDS:
        sos = butter(4, [lo / (SR / 2), min(hi, 23000) / (SR / 2)], "band", output="sos")
        y = sosfilt(sos, m)
        bal[name] = round(10 * np.log10(float(np.mean(y ** 2)) / tot + 1e-12), 1)
    out["balance_db"] = bal
    L, R = x[:, 0].astype(np.float64), x[:, 1].astype(np.float64)
    out["corr"] = round(float(np.corrcoef(L, R)[0, 1]), 3)
    sos = butter(4, 250 / (SR / 2), "low", output="sos")
    out["corr_low"] = round(float(np.corrcoef(sosfilt(sos, L), sosfilt(sos, R))[0, 1]), 3)
    rms = np.sqrt(tot)
    out["crest_db"] = round(20 * np.log10(np.max(np.abs(m)) / rms), 1)
    return out


def run(log=print):
    rows = []
    for p in TRACKS:
        if not os.path.exists(p):
            log(f"missing {p}")
            continue
        try:
            r = analyze(p)
        except Exception as e:
            log(f"skip {p}: {e}")
            continue
        log(f"{r['file']}: {r['bpm_est']} BPM {r['key_est']} {r['lufs']} LUFS corr {r['corr']} low {r['corr_low']}")
        rows.append(r)
    avg = {}
    if rows:
        avg = dict(lufs=round(float(np.mean([r["lufs"] for r in rows])), 2),
                   true_peak_db=round(float(np.mean([r["true_peak_db"] for r in rows])), 2),
                   corr=round(float(np.mean([r["corr"] for r in rows])), 3),
                   corr_low=round(float(np.mean([r["corr_low"] for r in rows])), 3),
                   crest_db=round(float(np.mean([r["crest_db"] for r in rows])), 1),
                   balance_db={b[0]: round(float(np.mean([r["balance_db"][b[0]] for r in rows])), 1) for b in BANDS},
                   bpm_est=[r["bpm_est"] for r in rows], keys=[r["key_est"] for r in rows])
    doc = dict(note="Measured from Justin's own masters; reference for CoPro mix balance. Never used as sample material.",
               tracks=rows, average=avg)
    tmp = OUT + ".tmp"
    json.dump(doc, open(tmp, "w"), indent=1)
    os.replace(tmp, OUT)
    return doc
