"""Reference profiling (analysis only). Measures *properties* of audio you own; never samples or copies it.

  copro profile build [DIR ...]      DIR defaults to ~/Music/References/*/  (one sub-folder per artist or style)
                                     -> ~/Studio/CoPro/profiles/<name>.json (per-track rows + mean/std)
  copro profile show [NAME]          list profiles or print one
  copro profile compare BEAT [--vs NAME]   measure a beat and print deltas + concrete fixes
                                     (default: every profile found, plus your own masters from taste.json)

Features: 8-band spectral balance, loudness (LUFS / short-term spread), true peak, crest, stereo
(full + <250 Hz correlation, side/mid), tempo, hat density (onsets per beat in 6-14 kHz),
kick/808 weight, 808 sustain (median decay of the <120 Hz envelope), spectral centroid, energy contour.
"""
import glob
import json
import os
import sys

import numpy as np
from scipy.signal import butter, sosfilt, welch, find_peaks

from . import measure as M
from . import taste as TS

SR = 48000
PROF_DIR = os.path.expanduser("~/Studio/CoPro/profiles")
REF_DIR = os.path.expanduser("~/Music/References")
EXTS = (".wav", ".flac", ".mp3", ".m4a", ".ogg", ".opus", ".aiff", ".aif")
BANDS = [("sub", 20, 60), ("bass", 60, 120), ("low", 120, 250), ("lowmid", 250, 500),
         ("mid", 500, 2000), ("presence", 2000, 5000), ("high", 5000, 10000), ("air", 10000, 20000)]
# direction -> what to do when the beat is HIGH / LOW vs the target
FIX = {
    "sub": ("sub too hot: lower 808 gain or shorten the tail", "sub thin: louder/longer 808, or pick a deeper 808 sample (`copro vary NAME --part 808`)"),
    "bass": ("bass/kick body heavy: cut kick body, thin the 808 harmonics", "bass body weak: add 808 saturation harmonics or a punchier kick"),
    "low": ("low end thick: high-pass melody stems higher", "low end hollow: fuller kick, or a bass layer"),
    "lowmid": ("low-mids muddy: notch 250-500 Hz on melody and pads (the usual cause of 'muffled')", "low-mids scooped: warmer keys or chords"),
    "mid": ("mids crowded: pull melody level so the vocal pocket opens", "mids empty: brighter or louder lead/chops"),
    "presence": ("presence harsh: soften snares/hats", "presence dull (muffled): brighter snare/clap or more top loop"),
    "high": ("highs hot: hats too loud or too bright, so lower the hats", "highs dull: brighter hats or open hats"),
    "air": ("air hot: shelf off above 10 kHz", "air missing: add air shelf or shimmer"),
}


def _pctile(a, q):
    return float(np.percentile(a, q)) if len(a) else 0.0


def analyze(path, start=0, dur=240):
    x = TS.decode(path, start=start, dur=dur)
    if len(x) < SR * 8:
        raise ValueError("too short")
    m = x.mean(axis=1)
    out = dict(file=os.path.basename(path), seconds=round(len(x) / SR, 1))
    # spectrum
    f, p = welch(m.astype(np.float64), SR, nperseg=8192)
    tot = float(p[(f >= 20) & (f <= 20000)].sum()) + 1e-18
    out["bal"] = {n: round(10 * np.log10(float(p[(f >= lo) & (f < hi)].sum()) / tot + 1e-12), 1) for n, lo, hi in BANDS}
    out["centroid_hz"] = round(float((f * p).sum() / (p.sum() + 1e-18)), 0)
    # loudness
    bp = M.block_power(x)
    lk = -0.691 + 10 * np.log10(np.maximum(bp, 1e-12))
    gl = lk[lk > -60]
    out["lufs"] = round(M.lufs(x), 2)
    out["tp"] = round(M.true_peak_db(x), 2)
    out["lu_spread"] = round(_pctile(gl, 95) - _pctile(gl, 10), 1)
    out["crest"] = round(float(20 * np.log10(np.abs(m).max() / (np.sqrt(np.mean(m.astype(np.float64) ** 2)) + 1e-12))), 1)
    # stereo
    L, R = x[:, 0].astype(np.float64), x[:, 1].astype(np.float64)
    out["corr"] = round(float(np.corrcoef(L, R)[0, 1]), 3)
    lo = butter(4, 250 / (SR / 2), "low", output="sos")
    out["corr_low"] = round(float(np.corrcoef(sosfilt(lo, L), sosfilt(lo, R))[0, 1]), 3)
    mid_e, side_e = np.mean(((L + R) / 2) ** 2), np.mean(((L - R) / 2) ** 2)
    out["side_db"] = round(float(10 * np.log10(side_e / (mid_e + 1e-18) + 1e-12)), 1)
    # tempo
    bpm = TS.bpm_of(m)
    while bpm < 80:
        bpm *= 2
    out["bpm"] = bpm
    # hat density: onsets/beat in 6-14k
    hp = butter(4, [6000 / (SR / 2), 14000 / (SR / 2)], "band", output="sos")
    h = np.abs(sosfilt(hp, m))
    hop = 240  # 5 ms
    env = h[: len(h) // hop * hop].reshape(-1, hop).max(axis=1)
    env = np.convolve(env, np.ones(2) / 2, "same")
    thr = np.percentile(env, 70)
    pk, _ = find_peaks(env, height=thr, distance=int(0.03 * SR / hop), prominence=thr * 0.35)
    secs = len(env) * hop / SR
    out["hat_per_beat"] = round(len(pk) / secs / (bpm / 60.0), 2)
    # 808 / kick weight and sustain from the <120 Hz envelope
    lp = butter(4, 120 / (SR / 2), "low", output="sos")
    b = sosfilt(lp, m)
    hop2 = 480  # 10 ms
    be = np.sqrt(np.convolve((b[: len(b) // hop2 * hop2] ** 2).reshape(-1, hop2).mean(axis=1), np.ones(3) / 3, "same"))
    pks, _ = find_peaks(be, height=np.percentile(be, 60), distance=int(0.12 * SR / hop2))
    dec = []
    for i in pks:
        seg = be[i:i + int(1.2 * SR / hop2)]
        if len(seg) < 20:
            continue
        below = np.where(seg < seg[0] * 0.25)[0]  # -12 dB
        if len(below):
            dec.append(below[0] * hop2 / SR)
    out["bass_decay_s"] = round(float(np.median(dec)), 2) if dec else None
    out["bass_hits_per_beat"] = round(len(pks) / secs / (bpm / 60.0), 2)
    # energy contour: 4 s LUFS-ish windows
    w = SR * 4
    cont = [10 * np.log10(float(np.mean(m[i:i + w].astype(np.float64) ** 2)) + 1e-12) for i in range(0, len(m) - w, w)]
    out["contour_std_db"] = round(float(np.std(cont)), 1) if cont else 0.0
    return out


KEYS = ["lufs", "lu_spread", "crest", "corr", "corr_low", "side_db", "hat_per_beat", "bass_decay_s",
        "bass_hits_per_beat", "centroid_hz", "contour_std_db"]


def aggregate(rows):
    g = {}
    for k in KEYS:
        v = [r[k] for r in rows if r.get(k) is not None]
        if v:
            g[k] = dict(mean=round(float(np.mean(v)), 3), std=round(float(np.std(v)), 3))
    g["bal"] = {n: dict(mean=round(float(np.mean([r["bal"][n] for r in rows])), 1),
                        std=round(float(np.std([r["bal"][n] for r in rows])), 1)) for n, _, _ in BANDS}
    g["bpm"] = [r["bpm"] for r in rows]
    return g


def build(dirs=None, log=print):
    os.makedirs(PROF_DIR, exist_ok=True)
    if not dirs:
        dirs = sorted(d for d in glob.glob(REF_DIR + "/*") if os.path.isdir(d) and not os.path.basename(d).startswith("_"))
        dirs += sorted(d for d in glob.glob(REF_DIR + "/_free/*") if os.path.isdir(d))   # license-filtered CC clips
    if not dirs:
        os.makedirs(REF_DIR, exist_ok=True)
        log(f"no reference folders. Put files you own in {REF_DIR}/<artist-or-style>/ and re-run.")
        return {}
    done = {}
    for d in dirs:
        d = os.path.expanduser(d)
        name = os.path.basename(d.rstrip("/")).lower().replace(" ", "-")
        files = sorted(p for p in glob.glob(d + "/**/*", recursive=True) if p.lower().endswith(EXTS))
        rows = []
        for p in files:
            try:
                r = analyze(p)
            except Exception as e:
                log(f"  skip {os.path.basename(p)}: {e}")
                continue
            rows.append(r)
            log(f"  {name}: {r['file'][:44]:44} {r['bpm']:>6} bpm {r['lufs']:>6} LUFS hats/beat {r['hat_per_beat']} 808 decay {r['bass_decay_s']}")
        if not rows:
            log(f"{name}: no usable audio in {d}")
            continue
        doc = dict(note="Measured properties of lawfully owned reference audio. Analysis only; never sampled.",
                   name=name, n=len(rows), tracks=rows, agg=aggregate(rows))
        tmp = f"{PROF_DIR}/{name}.json.tmp"
        json.dump(doc, open(tmp, "w"), indent=1)
        os.replace(tmp, f"{PROF_DIR}/{name}.json")
        done[name] = doc
    return done


def load(name):
    p = f"{PROF_DIR}/{name}.json"
    if os.path.exists(p):
        return json.load(open(p))
    if name == "own-masters":
        # derive from your masters on disk (cached after first run)
        rows = []
        for p in TS.TRACKS:
            if os.path.exists(p):
                try:
                    rows.append(analyze(p, start=15, dur=150))
                except Exception:
                    pass
        if rows:
            doc = dict(name=name, n=len(rows), tracks=rows, agg=aggregate(rows),
                       note="Your own masters (with vocals). Analysis only.")
            os.makedirs(PROF_DIR, exist_ok=True)
            json.dump(doc, open(p_ := f"{PROF_DIR}/own-masters.json", "w"), indent=1)
            return doc
    return None


def compare(beat, vs=None, log=print):
    names = [vs] if vs else sorted(os.path.basename(p)[:-5] for p in glob.glob(PROF_DIR + "/*.json"))
    if "own-masters" not in names:
        names.append("own-masters")
    r = analyze(beat)
    log(f"\nBEAT {os.path.basename(os.path.dirname(os.path.dirname(beat)))}: {r['bpm']} bpm {r['lufs']} LUFS, "
        f"hats/beat {r['hat_per_beat']}, 808 decay {r['bass_decay_s']} s, corr {r['corr']}, side {r['side_db']} dB, centroid {r['centroid_hz']:.0f} Hz")
    log("  bands dB: " + "  ".join(f"{n} {r['bal'][n]}" for n, _, _ in BANDS))
    report = {}
    for nm in names:
        prof = load(nm)
        if not prof:
            continue
        a = prof["agg"]
        issues = []
        for n, _, _ in BANDS:
            t = a["bal"][n]
            tol = max(2.0, 1.5 * t["std"])
            d = r["bal"][n] - t["mean"]
            if abs(d) > tol:
                issues.append((abs(d) / tol, f"{n} {d:+.1f} dB vs target -> " + FIX[n][0 if d > 0 else 1]))
        for k, hi_msg, lo_msg, tolmin in (
                ("hat_per_beat", "hats busier than target: thin the hat pattern or cut rolls", "hats sparser than target: add rolls / 16ths", 0.6),
                ("bass_decay_s", "808 rings longer than target: shorten tail or add sidechain", "808 shorter than target: longer sustain or glide", 0.12),
                ("corr", "", "stereo narrower than target (okay if the low end stays mono)", 0.08),
                ("lufs", "", "", 99)):
            t = a.get(k)
            if not t or r.get(k) is None or not hi_msg and not lo_msg:
                continue
            d = r[k] - t["mean"]
            tol = max(tolmin, 1.5 * t["std"])
            if abs(d) > tol:
                msg = hi_msg if d > 0 else lo_msg
                if msg:
                    issues.append((abs(d) / tol, f"{k} {r[k]} vs {t['mean']} -> {msg}"))
        score = sum(min(i[0], 3) for i in issues)
        report[nm] = dict(n=prof["n"], score=round(score, 2), issues=[i[1] for i in sorted(issues, reverse=True)])
        log(f"\n  vs {nm} ({prof['n']} tracks): distance {score:.1f}" + ("  (matches)" if not issues else ""))
        for i in sorted(issues, reverse=True)[:6]:
            log(f"    - {i[1]}")
    return r, report


def main(argv):
    cmd = argv[0] if argv else "show"
    if cmd == "build":
        build(argv[1:] or None)
    elif cmd == "show":
        if len(argv) > 1:
            print(json.dumps(json.load(open(f"{PROF_DIR}/{argv[1]}.json"))["agg"], indent=1))
        else:
            for p in sorted(glob.glob(PROF_DIR + "/*.json")):
                d = json.load(open(p))
                print(f"{d['name']:24} {d['n']} tracks")
    elif cmd == "compare":
        vs = argv[argv.index("--vs") + 1] if "--vs" in argv else None
        compare(argv[1], vs)
    else:
        print(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])


# ------------------------------------------------------------------ tone match (mastering stage)
CAPS = {"sub": (-3, 3), "bass": (-3, 3), "low": (-3.5, 3), "lowmid": (-5, 3), "mid": (-3, 3.5),
        "presence": (-3, 6), "high": (-3, 8), "air": (-3, 10)}
CENTERS = [(n, (lo * hi) ** 0.5) for n, lo, hi in BANDS]


def tone_curve(bal, target, tol=1.5):
    """Per-band gain (dB): move each band toward the target mean, only past `tol` dB, within CAPS."""
    g = {}
    for n, _, _ in BANDS:
        t = target[n]
        d = t["mean"] - bal[n]
        tl = max(tol, 1.0 * t["std"])
        step = 0.0 if abs(d) <= tl else d - np.sign(d) * tl
        lo, hi = CAPS[n]
        g[n] = float(np.clip(step, lo, hi))
    return g


def apply_tone(x, gains):
    """Zero-phase smooth EQ through the band centres (same curve on L and R, so correlation is untouched)."""
    fc = np.array([c for _, c in CENTERS])
    gd = np.array([gains[n] for n, _ in CENTERS])
    out = np.empty_like(x)
    n = len(x)
    N = 1 << (n - 1).bit_length()
    f = np.fft.rfftfreq(N, 1 / SR)
    curve_db = np.interp(np.log10(np.maximum(f, 1.0)), np.log10(fc), gd, left=gd[0], right=gd[-1])
    # keep the lowest octave (<30 Hz) from boosting
    curve_db[f < 30] = np.minimum(curve_db[f < 30], 0)
    k = 10 ** (curve_db / 20)
    for c in range(x.shape[1]):
        out[:, c] = np.fft.irfft(np.fft.rfft(x[:, c].astype(np.float64), N) * k, N)[:n]
    return out.astype(np.float32)


def tone_match(x, target_name="own-masters", log=print):
    prof = load(target_name)
    if not prof:
        return x, {}
    m = x.mean(axis=1).astype(np.float64)
    f, p = welch(m, SR, nperseg=8192)
    tot = float(p[(f >= 20) & (f <= 20000)].sum()) + 1e-18
    bal = {n: 10 * np.log10(float(p[(f >= lo) & (f < hi)].sum()) / tot + 1e-12) for n, lo, hi in BANDS}
    g = tone_curve(bal, prof["agg"]["bal"])
    if not any(abs(v) > 0.05 for v in g.values()):
        return x, g
    log("tone-match -> " + target_name + ": " + " ".join(f"{k} {v:+.1f}" for k, v in g.items() if abs(v) > 0.05))
    return apply_tone(x, g), g
