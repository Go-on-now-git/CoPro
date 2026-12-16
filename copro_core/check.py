"""copro check: loudness, peaks, crest, low-end mono, section energy, vocal-pocket occupancy, busy-ness."""
import numpy as np
import soundfile as sf
from scipy.signal import butter, sosfilt

from . import measure as M

SR = 48000


def _sos(kind, f, order=4):
    if kind == "band":
        return butter(order, [f[0] / (SR / 2), f[1] / (SR / 2)], "band", output="sos")
    return butter(order, f / (SR / 2), kind, output="sos")


def db(x):
    return float(10 * np.log10(max(float(x), 1e-12)))


BANDS = {"low": (30, 150), "mid": (150, 1000), "pocket": (1000, 4000), "high": (4000, 16000)}


def band_env(x, band):
    m = x.mean(axis=1) if x.ndim == 2 else x
    m = sosfilt(_sos("band", band), m)
    hop = int(0.005 * SR)
    win = int((0.035 if band[0] < 100 else 0.015 if band[0] < 1000 else 0.010) * SR)   # >= 1 period of the band
    nfr = len(m) // hop
    p = (m[: nfr * hop].astype(np.float64) ** 2).reshape(nfr, hop).mean(axis=1)
    p = np.convolve(p, np.ones(win // hop) / (win // hop), mode="same")
    return 10 * np.log10(np.maximum(p, 1e-12))


def onset_frames(e, floor, rise_db=6.0):
    from scipy.ndimage import minimum_filter1d
    rise = e - minimum_filter1d(e, size=7, origin=3)
    cand = np.where((rise >= rise_db) & (e > floor))[0]
    out, last = [], -10 ** 9
    for c in cand:
        if c - last >= 10:
            out.append(c)
            last = c
    return out


def count_onsets(e, floor, rise_db=6.0):
    return len(onset_frames(e, floor, rise_db))


def onset_rate(x, band=None, rise_db=6.0, floor_db=24.0):
    """Transients per second: 10 ms RMS envelope (5 ms hop) rising >= rise_db within 30 ms,
    above (95th percentile - floor_db) of the section, at least 50 ms apart."""
    m = x.mean(axis=1) if x.ndim == 2 else x
    if band:
        m = sosfilt(_sos("band", band), m)
    hop, win = int(0.005 * SR), int(0.010 * SR)
    nfr = len(m) // hop
    if nfr < 20:
        return 0.0
    p = (m[: nfr * hop].astype(np.float64) ** 2).reshape(nfr, hop).mean(axis=1)
    p = np.convolve(p, np.ones(win // hop) / (win // hop), mode="same")
    e = 10 * np.log10(np.maximum(p, 1e-12))
    from scipy.ndimage import minimum_filter1d
    lo = minimum_filter1d(e, size=7, origin=3)          # min over the previous ~30 ms
    rise = e - lo
    floor = np.percentile(e, 95) - floor_db
    cand = np.where((rise >= rise_db) & (e > floor))[0]
    n, last = 0, -10 ** 9
    for c in cand:
        if c - last >= 10:
            n += 1
            last = c
    return n / (len(m) / SR)


def mix_metrics(x):
    peak = float(np.abs(x).max())
    rms = float(np.sqrt(np.mean(x.astype(np.float64) ** 2)))
    lo = sosfilt(_sos("low", 120), x, axis=0)
    l, r = lo[:, 0], lo[:, 1]
    corr = float(np.corrcoef(l, r)[0, 1]) if np.std(l) > 1e-9 and np.std(r) > 1e-9 else 1.0
    mid, side = (l + r) / 2, (l - r) / 2
    side_db = db(np.mean(side ** 2)) - db(np.mean(mid ** 2))
    clip = int(np.sum(np.abs(x) >= 0.999))
    return dict(peak_dbfs=round(20 * np.log10(max(peak, 1e-9)), 2), rms_dbfs=round(20 * np.log10(max(rms, 1e-9)), 2),
                crest_db=round(20 * np.log10(max(peak, 1e-9) / max(rms, 1e-9)), 2), low_corr=round(corr, 3),
                low_side_db=round(side_db, 1), clipped_samples=clip)


def section_metrics(x, a, b, envs=None):
    seg = x[a:b]
    if len(seg) < SR:
        return None
    bp = M.block_power(seg)
    loud = M.lufs_from_power(bp)
    pocket = sosfilt(_sos("band", (1000, 4000)), seg, axis=0)
    p_e, f_e = np.mean(pocket.astype(np.float64) ** 2), np.mean(seg.astype(np.float64) ** 2)
    out = dict(lufs=round(loud, 1), pocket_db=round(db(p_e), 1), pocket_rel_db=round(db(p_e) - db(f_e), 1))
    dur = (b - a) / SR
    hop = int(0.005 * SR)
    rates, allf = {}, []
    for k, (e, floor) in envs.items():
        f = onset_frames(e[a // hop:b // hop], floor)
        rates[k] = len(f) / dur
        allf += f
    allf.sort()
    uni, last = 0, -10 ** 9
    for f in allf:                       # one event if bands fire within 30 ms of each other
        if f - last > 6:
            uni += 1
        last = f if f - last > 6 else last
    out["onsets_s"] = round(uni / dur, 2)
    out["band_onsets_s"] = {k: round(v, 2) for k, v in rates.items()}
    out["pocket_onsets_s"] = round(rates["pocket"], 2)
    out["high_onsets_s"] = round(rates["high"], 2)
    return out


def kick_808(kick, bass):
    """Low-band interaction of KICK and 808 stems: cancellation in overlaps and overlap share."""
    k = sosfilt(_sos("low", 150), kick.astype(np.float64))
    b = sosfilt(_sos("low", 150), bass.astype(np.float64))
    fr = int(0.01 * SR)
    n = min(len(k), len(b)) // fr * fr
    ke = (k[:n] ** 2).reshape(-1, fr).mean(axis=1)
    be = (b[:n] ** 2).reshape(-1, fr).mean(axis=1)
    se = ((k[:n] + b[:n]) ** 2).reshape(-1, fr).mean(axis=1)
    both = (ke > ke.max() * 10 ** -2.5) & (be > be.max() * 10 ** -2.5)
    if not both.any():
        return dict(overlap_pct=0.0, cancel_db=0.0)
    cancel = db(se[both].sum()) - db(ke[both].sum() + be[both].sum())
    return dict(overlap_pct=round(100 * both.mean(), 1), cancel_db=round(cancel, 2))


def event_metrics(song):
    """Arrangement facts straight from the composed parts."""
    bpm = song["bpm"]
    step_ms = 60000.0 / bpm / 4
    out = {}
    kicks = np.array(sorted(e[6] for e in song["parts"]["KICK"]))
    flams = 0
    for e in song["parts"].get("BASS", []):
        if len(kicks):
            d = np.min(np.abs(kicks - e[6])) * step_ms
            if 4 < d < 70:
                flams += 1
    out["bass_kick_flams"] = flams
    per = {}
    for s in song["sections"]:
        a, b = s["start"] * 16, (s["start"] + s["bars"]) * 16
        hats = [e for e in song["parts"]["HATS"] if a <= e[0] < b]
        rolls = sum(1 for i in range(1, len(hats)) if 0 < hats[i][0] - hats[i - 1][0] < 0.99)
        parts_on = sum(1 for p, evs in song["parts"].items() if p != "FX" and any(a <= e[0] < b for e in evs))
        mel = [e for e in song["parts"]["MELODY"] if a <= e[0] < b]
        per[s["label"]] = dict(hats_per_bar=round(len(hats) / s["bars"], 1), fast_hat_hits_per_8bars=round(rolls * 8 / s["bars"], 1),
                               parts=parts_on, melody_notes_per_bar=round(len(mel) / s["bars"], 2))
    out["sections"] = per
    return out


def warnings(rep, style_feel="half"):
    W = []
    mm = rep.get("mix", {})
    if mm.get("clipped_samples", 0) > 0:
        W.append(f"CLIPPING: {mm['clipped_samples']} samples at full scale in the session export. Pull the BEAT BUS or master down.")
    pv = rep.get("preview")
    if pv:
        if pv["TP"] is not None and pv["TP"] > -1.0:
            W.append(f"Preview true peak {pv['TP']} dBTP is above -1.0. Risky for MP3/streaming.")
        if pv["I"] is not None and not (-12.5 <= pv["I"] <= -9.5):
            W.append(f"Preview loudness {pv['I']} LUFS is off the -11 target.")
    if mm.get("low_corr", 1) < 0.9 or mm.get("low_side_db", -99) > -15:
        W.append(f"Low end is not mono (corr {mm.get('low_corr')}, side {mm.get('low_side_db')} dB). Keep 808/kick centred.")
    if mm.get("crest_db", 99) < 7.0:
        W.append(f"Crest factor {mm.get('crest_db')} dB: the export is squashed; drums will feel small.")
    secs = rep.get("sections", {})
    verses = {k: v for k, v in secs.items() if v and k.split()[0] in ("Verse", "Groove", "Roller")}
    hooks = {k: v for k, v in secs.items() if v and k.split()[0] in ("Hook", "Drop")}
    if verses and hooks:
        vl = np.mean([v["lufs"] for v in verses.values()])
        hl = np.mean([v["lufs"] for v in hooks.values()])
        vp = np.mean([v["pocket_db"] for v in verses.values()])
        hp = np.mean([v["pocket_db"] for v in hooks.values()])
        vo = np.mean([v["onsets_s"] for v in verses.values()])
        ho = np.mean([v["onsets_s"] for v in hooks.values()])
        vpo = np.mean([v["pocket_onsets_s"] for v in verses.values()])
        rep["verse_vs_hook"] = dict(lufs_diff=round(hl - vl, 1), pocket_diff_db=round(hp - vp, 1),
                                    onsets_verse=round(vo, 2), onsets_hook=round(ho, 2), pocket_onsets_verse=round(vpo, 2))
        if hl - vl < 0.8:
            W.append(f"Hooks are only {hl - vl:.1f} LU louder than verses. The hook will not lift.")
        if hp - vp < 1.0:
            W.append(f"Vocal pocket (1-4 kHz) is as full in verses as in hooks ({hp - vp:+.1f} dB). Rap will fight the beat.")
        if vo > ho + 0.3:
            W.append("Verses are busier than hooks (more transients per second). Thin the verse.")
        if vo > 9.0:
            W.append(f"Verses run {vo:.1f} transients per second: too busy / hurried for a vocal.")
        if vpo > 6.5:
            W.append(f"Lots of 1-4 kHz hits in verses ({vpo:.1f}/s): hats/melody are sitting on top of the vocal range.")
    ev = rep.get("events")
    if ev:
        if ev["bass_kick_flams"] > 0:
            W.append(f"{ev['bass_kick_flams']} bass notes start 4-70 ms off a kick: flams/clash.")
        for k, v in ev["sections"].items():
            if k.split()[0] in ("Verse", "Groove", "Roller") and v["fast_hat_hits_per_8bars"] > 10:
                W.append(f"{k}: {v['fast_hat_hits_per_8bars']} fast hat hits per 8 bars. Rolls are crowding the verse.")
            if k.split()[0] == "Verse" and v["hats_per_bar"] > 17 and style_feel == "half":
                W.append(f"{k}: hats at {v['hats_per_bar']} per bar. Sounds hurried under a rap.")
    kb = rep.get("kick_808")
    if kb and kb["cancel_db"] < -1.5:
        W.append(f"Kick and 808 cancel each other ({kb['cancel_db']} dB in overlaps). Flip polarity, shorten the kick tail or tune the 808.")
    return W


def _corr(a, b):
    a, b = a.astype(np.float64), b.astype(np.float64)
    if np.std(a) < 1e-9 or np.std(b) < 1e-9:
        return 1.0
    return float(np.corrcoef(a, b)[0, 1])


def stereo_metrics(x):
    """Mono-compatibility numbers for the quality gate."""
    L, R = x[:, 0], x[:, 1]
    lo = sosfilt(_sos("low", 250), x, axis=0)
    pk = sosfilt(_sos("band", (1000, 4000)), x, axis=0)
    m = (x[:, 0] + x[:, 1]) * 0.5
    mono_loss = M.lufs(x) - M.lufs(np.stack([m, m], axis=1))
    return dict(corr=round(_corr(L, R), 3), corr_low250=round(_corr(lo[:, 0], lo[:, 1]), 3),
                corr_pocket=round(_corr(pk[:, 0], pk[:, 1]), 3), mono_loss_db=round(float(mono_loss), 2))


GATE = dict(corr=0.8, corr_low250=0.95, mono_loss_db=1.0, lufs=(-12.0, -10.0), tp=-1.0, corr_pocket=0.6)


def gate(rep):
    """CoPro v2 quality gate -> list of (check, value, limit, PASS|WARN|FAIL)."""
    out = []
    sm = rep.get("stereo", {})
    pv = rep.get("preview", {})
    mm = rep.get("mix", {})
    add = lambda n, v, lim, ok, hard=True: out.append((n, v, lim, "PASS" if ok else ("FAIL" if hard else "WARN")))  # noqa: E731
    if sm:
        add("mix L/R correlation", sm["corr"], ">= 0.80", sm["corr"] >= GATE["corr"])
        add("low band (<250 Hz) correlation", sm["corr_low250"], ">= 0.95", sm["corr_low250"] >= GATE["corr_low250"])
        add("mono-sum loss dB", sm["mono_loss_db"], "<= 1.0", sm["mono_loss_db"] <= GATE["mono_loss_db"])
        add("vocal pocket (1-4 kHz) correlation", sm["corr_pocket"], ">= 0.60", sm["corr_pocket"] >= GATE["corr_pocket"], hard=False)
    clips = mm.get("clipped_samples", 0)
    add("clipped samples (session export + preview)", clips + rep.get("preview_clips", 0), "0", clips + rep.get("preview_clips", 0) == 0)
    if pv.get("I") is not None:
        add("preview LUFS-I", pv["I"], "-12..-10", GATE["lufs"][0] <= pv["I"] <= GATE["lufs"][1])
    if pv.get("TP") is not None:
        add("preview true peak dBTP", pv["TP"], "<= -1.0", pv["TP"] <= GATE["tp"])
    vh = rep.get("verse_vs_hook")
    if vh:
        add("hook louder than verse (LU)", vh["lufs_diff"], ">= 0.8", vh["lufs_diff"] >= 0.8, hard=False)
        add("verse not busier than hook (onsets/s)", f"{vh['onsets_verse']} vs {vh['onsets_hook']}", "verse <= hook + 0.3",
            vh["onsets_verse"] <= vh["onsets_hook"] + 0.3, hard=False)
        add("vocal pocket lifts in hook (dB)", vh["pocket_diff_db"], ">= 1.0", vh["pocket_diff_db"] >= 1.0, hard=False)
    if "mono_stems" in rep:
        bad = [k for k, v in rep["mono_stems"].items() if not v]
        add("kick / 808 / bass stems mono", ", ".join(rep["mono_stems"]) or "-", "all mono", not bad)
    return out


def analyze_mix(path, sections_samples=None):
    x, sr = sf.read(path, dtype="float32", always_2d=True)
    if sr != SR:
        from scipy.signal import resample_poly
        x = resample_poly(x, SR, sr, axis=0).astype(np.float32)
    if x.shape[1] == 1:
        x = np.repeat(x, 2, axis=1)
    rep = {"mix": mix_metrics(x)}
    rep["mix"]["lufs"] = round(M.lufs(x), 2)
    rep["mix"]["true_peak_dbtp"] = round(M.true_peak_db(x), 2)
    rep["stereo"] = stereo_metrics(x)
    rep["preview_clips"] = int(np.sum(np.abs(x) >= 0.999))
    secs = {}
    if sections_samples:
        envs = {}
        for k, band in BANDS.items():
            e = band_env(x, band)
            envs[k] = (e, np.percentile(e, 95) - 30.0)     # one floor per band for the whole song
        for label, a, b in sections_samples:
            secs[label] = section_metrics(x, a, b, envs)
    rep["sections"] = secs
    return rep, x
