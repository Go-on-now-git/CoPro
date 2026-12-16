"""CoPro v2 sample engine: real one-shots, real 808s and real melody loops at A=432.

432 tuning is a plain resample (ratio 432/440 = 54/55, i.e. 0.981818): every sample is played
55/54 longer, pitch drops 31.8 cents, so project BPM = loop BPM x 0.981818 keeps loops locked.
No time-stretch, no pitch-shift, no AI audio. 808s are resampled per note (varispeed) along the
loop's root line with exponential glides.
"""
import json
import os
import re
from fractions import Fraction
from math import gcd

import numpy as np
import soundfile as sf
from scipy.signal import butter, resample_poly, sosfilt

from . import catalog as CAT
from . import compose as C
from . import instruments as I
from . import midiread
from . import theory as T

SR = 48000
UP, DOWN = 55, 54                 # tuned length factor (pitch x 54/55)
RATIO = DOWN / UP                 # 0.981818...
V2_ROOT = os.path.expanduser("~/Music/CoPro/v2")

CYM = "Cymatics "
PACK_TRAP_MEL = [CYM + "Terra-TrapMelodies", CYM + "OCTAGON-ArtistPack", CYM + "Exodus-VariousMelodies",
                 CYM + "BOOM'N-MelodyLoops", CYM + "Whisper-MelodyLoops", CYM + "Ripple-PopCollection"]
PACK_SOUL_MEL = [CYM + "BOOM'N-MelodyLoops", CYM + "Ripple-PopCollection", CYM + "Evolution-GuitarMelodies",
                 CYM + "DESTINY-AnalogMelodies", CYM + "Whisper-MelodyLoops", CYM + "Duality-AmbientMelodies",
                 CYM + "Exodus-VariousMelodies"]
PACK_RNB_MEL = [CYM + "Duality-AmbientMelodies", CYM + "Whisper-MelodyLoops", CYM + "Evolution-GuitarMelodies",
                CYM + "Ripple-PopCollection", CYM + "DESTINY-AnalogMelodies", CYM + "BOOM'N-MelodyLoops"]
DRUMS_TRAP = ["Function Loops - Beatmaker - Drum Shots", CYM + "Exodus-VariousDrums", "Gstompsound PT",
              "Function Loops UltimatePopDrums", "Gstompsound CFT"]
DRUMS_HARD = [CYM + "Exodus-VariousDrums", "Gstompsound PT", "Function Loops - Beatmaker - Drum Shots",
              "Function Loops UltimatePopDrums"]
DRUMS_SOUL = ["Gstompsound PT", CYM + "Exodus-VariousDrums", "Function Loops UltimatePopDrums",
              "Function Loops - Beatmaker - Drum Shots"]
B808 = [CYM + "Phalanx-808s&Bass", "Function Loops - Beatmaker - Drum Shots", "Gstompsound PT"]

LEADW = ["pluck", "bell", "arp", "lead", "flute", "synth", "piano", "keys"]
PROFILES = {
    "migos-bounce": dict(bpm=(126, 146), mode="minor", mel=PACK_TRAP_MEL, words=["pluck", "bell", "arp", "flute", "lead", "synth"],
                         avoid=["vocal", "guitar", "violin"], drums=DRUMS_TRAP, b808=B808, glide_ms=85),
    "gucci-trap": dict(bpm=(128, 148), mode="minor", mel=PACK_TRAP_MEL, words=["piano", "bell", "keys", "organ", "pad"],
                       avoid=["vocal", "guitar"], drums=DRUMS_TRAP, b808=B808, glide_ms=70),
    "memphis-hard": dict(bpm=(132, 152), mode="minor", mel=PACK_TRAP_MEL, words=["bell", "piano", "dark", "lead", "strings"],
                         avoid=["vocal", "guitar"], drums=DRUMS_HARD, b808=B808, glide_ms=60),
    "drill": dict(bpm=(136, 148), mode="minor", mel=PACK_TRAP_MEL, words=["piano", "strings", "bell", "pad", "violin", "choir"],
                  avoid=["guitar"], drums=DRUMS_HARD, b808=B808, glide_ms=110),
    "trap-soul-rnb": dict(bpm=(62, 80), mode=None, mel=PACK_RNB_MEL, words=["keys", "rhodes", "e piano", "guitar", "pad", "piano"],
                          avoid=[], drums=DRUMS_TRAP, b808=B808, glide_ms=95),
    "cole-soul": dict(bpm=(80, 96), mode=None, mel=PACK_SOUL_MEL, words=["piano", "rhodes", "keys", "guitar", "organ", "e piano", "strings"],
                      avoid=["vocal"], drums=DRUMS_SOUL, b808=B808, glide_ms=0, drum_loop=True),
    "boom-bap": dict(bpm=(82, 98), mode=None, mel=PACK_SOUL_MEL, words=["piano", "keys", "organ", "rhodes", "guitar", "strings"],
                     avoid=["vocal"], drums=DRUMS_SOUL, b808=B808, glide_ms=0, drum_loop=True),
}
UNSUPPORTED = {
    "roaring20s": "no jazz-age horn/upright/stride loops in the library (closest: Gstompsound PT_A SAX / JAZZ CHORD one-shots only)",
    "dub": "no dub/reggae skank, melodica or riddim loops in the library",
    "west-coast": "no G-funk whine leads / talkbox / funk bass loops in the library",
    "dnb": "no breakbeat / DnB drum loops in the library",
    "tech-house": "house/tech drum loops exist (Ghosthack, SHARP) but no house melody/bass loops; drums-only",
}

HARM = ("chord", "key", "piano", "pad", "rhodes", "organ", "string", "guitar", "harmony", "e piano", "stab", "violin", "brass", "choir")
LEAD = ("lead", "pluck", "bell", "arp", "synth", "flute", "sax", "melody", "whistle", "mallet")
TEX = ("texture", "noise", "fx", "reverb", "resampled", "drone", "accent", "vocal", "vox", "atmos", "full")
DROP = ("bass", "reese", "808", "sub", "kick", "snare", "hihat", "hat", "clap", "perc", "rim", "drum", "cymbal", "shaker")
LV1_DB = {"CHORDS": -2.5, "MELODY": -4.5, "COUNTER": -4.0, "DRUMLOOP": -3.0}
LOOP_MIX_DB = {"CHORDS": 0.0, "MELODY": 0.0, "COUNTER": -3.0, "DRUMLOOP": -5.0}
LOOP_RMS_DB = -19.0               # summed melodic loop RMS before LOOP_MIX
MAXLEN = {"kick": 1.3, "snare": 1.0, "ghost": 0.5, "clap": 1.0, "rim": 0.5, "snap": 0.6, "hat": 0.35, "ohat": 1.4,
          "ride": 1.6, "shaker": 0.5, "cowbell": 0.7, "conga": 0.8, "tom": 1.0, "crash": 3.5, "impact": 3.5, "vox": 1.5}
VOICE_Q = {"kick": ("kick", None), "snare": ("snare", None), "ghost": ("snare", None), "clap": ("clap", r"clap"),
           "rim": ("perc", r"rim"), "snap": ("clap", r"snap|clap"), "hat": ("hat closed", None), "ohat": ("hat open", r"open"),
           "ride": ("hat open", r"ride"), "shaker": ("perc", r"shak|tamb"), "cowbell": ("perc", r"cowbell|bell"),
           "conga": ("perc", r"conga|bongo|tom|wood|tip|knock"), "tom": ("perc", r"tom"), "crash": ("fx", r"crash|cymbal"),
           "impact": ("fx", r"impact|boom|hit|crash"), "vox": ("one-shot", r"vox|vocal")}


def db(x):
    return 10.0 ** (x / 20.0)


# ------------------------------------------------------------------ audio io
def read48(path, mono=False):
    x, sr = sf.read(path, dtype="float32", always_2d=True)
    if sr != SR:
        g = gcd(SR, sr)
        x = resample_poly(x, SR // g, sr // g, axis=0).astype(np.float32)
    if x.shape[1] == 1:
        x = np.repeat(x, 2, axis=1)
    x = x[:, :2]
    return x.mean(axis=1) if mono else x


def tune432(x):
    """A440 -> A432 by plain resampling (55/54 longer, 0.981818 pitch). No stretching."""
    return resample_poly(x, UP, DOWN, axis=0).astype(np.float32)


def varispeed(x, speed):
    """Play x at `speed` (>1 faster/higher) by rational resampling."""
    f = Fraction(1 / speed).limit_denominator(400)
    return resample_poly(x, f.numerator, f.denominator, axis=0).astype(np.float32)


def trim_lead(x, thr_db=-50):
    a = np.abs(x if x.ndim == 1 else x.max(axis=1))
    pk = a.max() if len(a) else 0
    if pk <= 0:
        return x
    idx = np.where(a > pk * db(thr_db))[0]
    s = max(0, int(idx[0]) - 16) if len(idx) else 0
    return x[s:]


def hpf(x, f, order=2):
    return sosfilt(butter(order, f / (SR / 2), "high", output="sos"), x, axis=0).astype(np.float32)


def lpf(x, f, order=2):
    return sosfilt(butter(order, f / (SR / 2), "low", output="sos"), x, axis=0).astype(np.float32)


# ------------------------------------------------------------------ catalog queries
def _rows(sql, args=()):
    con = CAT.connect()
    r = [dict(x) for x in con.execute(sql, args)]
    con.close()
    return r


def used_loops():
    out = {}
    if os.path.isdir(V2_ROOT):
        for d in os.listdir(V2_ROOT):
            p = os.path.join(V2_ROOT, d, "copro.json")
            if os.path.exists(p):
                try:
                    out[json.load(open(p)).get("loop", {}).get("grp")] = d
                except Exception:
                    pass
    return out


def used_samples(skip=None):
    """Kick/snare/clap/hat/808 files already used by other v2 beats (keeps the set varied)."""
    out = set()
    if os.path.isdir(V2_ROOT):
        for d in os.listdir(V2_ROOT):
            p = os.path.join(V2_ROOT, d, "copro.json")
            if d == skip or not os.path.exists(p):
                continue
            try:
                for s in json.load(open(p))["versions"][-1].get("samples", []):
                    if s["role"].split()[0] in ("kick", "snare", "clap", "hat", "808"):
                        out.add(os.path.join(os.path.expanduser("~"), s["file"]))
            except Exception:
                pass
    return out


def role_of(part):
    p = part.lower()
    if p.startswith("drum:"):
        return "DROP"
    if any(w in p for w in DROP) and not any(w in p for w in ("bell",)):
        return "DROP"
    if any(w in p for w in HARM):
        return "CHORDS"
    if any(w in p for w in LEAD):
        return "MELODY"
    return "COUNTER"


def loop_candidates(style, prof, st, key=None, exclude=()):
    """Melody loop groups (full loop and/or stems) that fit the style tempo + mode. -> ranked list."""
    rows = _rows("SELECT path,pack,type,part,grp,bpm,key,dur,corr,corr_low,flags FROM samples "
                 "WHERE type IN ('melody loop','stem','midi') AND bpm IS NOT NULL AND grp!=''")
    groups = {}
    for r in rows:
        if r["type"] == "stem" and r["part"].startswith("drum:"):
            continue
        if r["pack"] not in prof["mel"]:
            continue
        g = groups.setdefault(r["grp"], dict(grp=r["grp"], pack=r["pack"], bpm=r["bpm"], key=r["key"], full=None, stems=[], midi=[]))
        if r["type"] == "melody loop":
            g["full"] = r
        elif r["type"] == "midi":
            g["midi"].append(r["path"])
        else:
            g["stems"].append(r)
        g["key"] = g["key"] or r["key"]
    lo, hi = prof["bpm"]
    used = used_loops()
    out = []
    for g in groups.values():
        if not g["key"] or not (g["full"] or g["stems"]):
            continue
        pc, mode, _ = T.parse_key(g["key"])
        if prof["mode"] and mode != prof["mode"]:
            continue
        if key:
            kpc, kmode, _ = T.parse_key(key)
            if (pc, mode) != (kpc, kmode):
                continue
        tb = g["bpm"] * RATIO
        cand = [b for b in (tb, tb * 2, tb / 2) if lo <= b <= hi]
        if not cand:
            continue
        bpm = min(cand, key=lambda b: abs(b - (lo + hi) / 2))
        roles = [s["part"].lower() for s in g["stems"]]
        bad = [s for s in g["stems"] + ([g["full"]] if g["full"] else []) if "phase" in (s["flags"] or "")]
        score = 10 - prof["mel"].index(g["pack"]) * 1.2
        score += 3 if g["stems"] else 0
        score += 1 if g["midi"] else 0
        score += 2.0 * sum(any(w in r for r in roles) for w in prof["words"][:3]) + 0.7 * sum(any(w in r for r in roles) for w in prof["words"][3:])
        score -= 2.5 * sum(any(w in r for r in roles) for w in prof["avoid"])
        score -= 4 * len(bad)
        if g["full"] and not g["stems"]:
            name = g["full"]["path"].lower()
            score += 1.5 * sum(w in name for w in prof["words"])
        if g["grp"] in used or any(x in g["grp"] for x in exclude):
            score -= 30
        g.update(project_bpm=bpm, score=round(score, 2), key_pc=pc, mode=mode)
        out.append(g)
    out.sort(key=lambda g: -g["score"])
    return out


def pick_loop(style, prof, st, seeds, key=None, loop=None, exclude=()):
    cands = loop_candidates(style, prof, st, key, exclude)
    if loop:
        m = [g for g in cands if g["grp"] == loop.lower()] or [g for g in cands if loop.lower() in g["grp"]] or [g for g in loop_candidates(style, dict(prof, mel=prof["mel"] + PACK_TRAP_MEL + PACK_SOUL_MEL), st, key) if loop.lower() in g["grp"]]
        if not m:
            raise SystemExit(f"no loop matching '{loop}' fits {style}")
        return m[0], cands
    if not cands:
        raise SystemExit(f"the sample library has no melody loops that fit {style} (tempo {prof['bpm']}, mode {prof['mode']})")
    top = [g for g in cands if g["score"] >= cands[0]["score"] - 4][:6]
    r = C.rng_for(seeds, "melody")
    return top[int(r.integers(len(top)))], cands


def pick_oneshot(voice, packs, r, avoid=()):
    typ, pat = VOICE_Q[voice]
    rows = _rows("SELECT path,pack,type,dur,corr,flags,prio,centroid,rms_db FROM samples WHERE type=? AND prio<=5", (typ,))
    rows = [x for x in rows if "phase" not in (x["flags"] or "") and x["path"] not in avoid and (x["dur"] or 0) > 0.02]
    if voice == "hat":
        rows = [x for x in rows if x["dur"] < 1.2 and "roll" not in x["path"].lower()]
    if voice in ("kick", "snare", "clap"):
        rows = [x for x in rows if x["dur"] < 2.5 and not re.search(r"roll|fill|reverse|sweep|build", x["path"], re.I)]
    if pat:
        m = [x for x in rows if re.search(pat, os.path.basename(x["path"]), re.I)]
        rows = m or ([] if voice in ("rim", "cowbell", "ride", "vox", "tom") else rows)
    if voice in ("hat", "ohat", "snare", "clap") and len(rows) > 6:   # reference profiles: beats run 6-12 dB short of 2-10 kHz, so favour the brighter half
        cs = sorted(x["centroid"] or 0 for x in rows)
        med = cs[len(cs) // 2]
        rows = [x for x in rows if (x["centroid"] or 0) >= med] or rows
    pref = [x for x in rows if x["pack"] in packs]
    pool = pref or rows
    if not pool:
        return None
    pool.sort(key=lambda x: (packs.index(x["pack"]) if x["pack"] in packs else 99, x["path"]))
    first = [x for x in pool if x["pack"] in packs[:2]] or pool
    return first[int(r.integers(len(first)))]


# ------------------------------------------------------------------ loop root line
def _seg_roots_midi(paths, steps_per_beat, total_steps, seg=8):
    best = None
    for p in paths:
        try:
            _, notes = midiread.read_notes(p)
        except Exception:
            continue
        if notes and (best is None or min(n[2] for n in notes) < min(n[2] for n in best)):
            best = notes
    if not best or min(n[2] for n in best) > 55:
        return None
    out = []
    for s0 in range(0, total_steps, seg):
        s1 = s0 + seg
        cand = []
        for (b, d, p, v, ch) in best:
            a, e = b * steps_per_beat, (b + d) * steps_per_beat
            ov = min(e, s1) - max(a, s0)
            if ov >= seg * 0.25:
                cand.append(p)
        out.append(min(cand) % 12 if cand else None)
    return out


def _seg_roots_audio(x, bar_n, nbars, seg_per_bar=2):
    m = x.mean(axis=1) if x.ndim == 2 else x
    m = lpf(hpf(m, 35), 260, 4)
    n = 1 << 15
    fr = np.fft.rfftfreq(n, 1 / SR)
    sel = (fr > 30) & (fr < 270)
    pcs = ((np.round(12 * np.log2(fr[sel] / 432.0)) + 9) % 12).astype(int)
    out = []
    segn = bar_n / seg_per_bar
    for k in range(nbars * seg_per_bar):
        a, b = int(k * segn), int((k + 1) * segn)
        y = m[a:b]
        if len(y) < 2048 or np.sqrt(np.mean(y ** 2)) < 1e-4:
            out.append(None)
            continue
        s = np.abs(np.fft.rfft(y * np.hanning(len(y)), n))[sel]
        ch = np.zeros(12)
        np.add.at(ch, pcs, s ** 2)
        out.append(int(np.argmax(ch)))
    return out


def snap_scale(pc, key_pc, mode):
    sc = [(key_pc + i) % 12 for i in T.SCALES["minor" if mode == "minor" else "major"]]
    if pc in sc:
        return pc
    return min(sc, key=lambda s: min((pc - s) % 12, (s - pc) % 12))


def qual_for(pc, key_pc, mode):
    deg = (pc - key_pc) % 12
    if mode == "minor":
        return {0: "m", 2: "dim", 3: "M", 5: "m", 7: "m", 8: "M", 10: "M"}.get(deg, "m")
    return {0: "M", 2: "m", 4: "m", 5: "M", 7: "M", 9: "m", 11: "dim"}.get(deg, "M")


# ------------------------------------------------------------------ the engine
class SampleEngine:
    """Holds every chosen sample for one beat + implements the render hooks."""

    def __init__(self, style, st, seeds, key=None, loop=None, exclude=(), log=print, name=None):
        self.name = name
        self.style, self.st, self.seeds, self.log = style, st, seeds, log
        self.prof = PROFILES[style]
        self.prov = []
        g, self.cands = pick_loop(style, self.prof, st, seeds, key, loop, exclude)
        self.g = g
        self.bpm = round(g["project_bpm"], 4)
        self.key = f"{T.NAMES[g['key_pc']]} {g['mode']}"
        self.key_pc, self.mode = g["key_pc"], g["mode"]
        self.c = {}
        self.loop_parts = {}
        self.parts_gain = {}

    # ---------------- loops
    def prepare_loops(self, step_n):
        bar_n = 16 * step_n
        self.bar_n = bar_n
        g = self.g
        groups = {"CHORDS": [], "MELODY": [], "COUNTER": []}
        bass_src = None
        if g["stems"]:
            for s in sorted(g["stems"], key=lambda s: s["path"]):
                role = role_of(s["part"])
                if role == "DROP":
                    if re.search(r"bass|808|sub|reese", s["part"], re.I) and bass_src is None:
                        bass_src = s["path"]
                    continue
                groups[role].append(s)
        else:
            groups["MELODY"].append(g["full"])
        if not any(groups.values()) and g["full"]:
            groups["MELODY"].append(g["full"])
        # MELODY empty but CHORDS has several stems: promote the brightest harmonic stem so hooks have a lead
        if not groups["MELODY"] and len(groups["CHORDS"]) > 1:
            groups["MELODY"].append(groups["CHORDS"].pop(-1))
        if not groups["CHORDS"] and len(groups["MELODY"]) > 1:
            groups["CHORDS"].append(groups["MELODY"].pop(0))
        lens = []
        audio = {}
        for part, lst in groups.items():
            if not lst:
                continue
            acc = None
            for s in lst:
                x = tune432(read48(s["path"]))
                if "phase" in (s["flags"] or ""):    # anti-phase stereo would vanish in mono: keep one side, centred
                    x = np.repeat(x[:, :1], 2, axis=1)
                    self.log(f"  stem L/R corr {s['corr']}: folded to mono (left side) {os.path.basename(s['path'])}")
                if acc is None:
                    acc = x
                else:
                    n = max(len(acc), len(x))
                    acc = np.pad(acc, ((0, n - len(acc)), (0, 0))) + np.pad(x, ((0, n - len(x)), (0, 0)))
                self.prov.append(dict(role=f"{part} loop ({s['part']})", pack=s["pack"], file=os.path.relpath(s["path"], os.path.expanduser("~"))))
            audio[part] = hpf(acc, 110 if part != "CHORDS" else 95, 2)   # the 808 owns the low end
            lens.append(len(acc))
        full_len = max(lens)
        nb = max(1, int(round(full_len / bar_n)))
        if abs(full_len / bar_n - nb) > 0.08:
            self.log(f"  note: loop length {full_len / bar_n:.2f} bars at {self.bpm} BPM (rounded to {nb})")
        self.loop_bars = nb
        period = int(round(nb * bar_n))
        tot = None
        for part, x in audio.items():
            if len(x) < period:
                x = np.pad(x, ((0, period - len(x)), (0, 0)))
            elif len(x) > period:          # pre-rendered tail: fold it onto the loop start (seamless wrap)
                tail = x[period:period + period]
                x = x[:period].copy()
                x[:len(tail)] += tail
            audio[part] = x
            tot = x.copy() if tot is None else tot + x
        rms = float(np.sqrt(np.mean(tot.astype(np.float64) ** 2)))
        norm = db(LOOP_RMS_DB) / max(rms, 1e-9)
        for part, x in audio.items():
            self.loop_parts[part] = x
            self.parts_gain[part] = norm * db(LOOP_MIX_DB[part])
        # root line
        spb = 4.0 * self.bpm / (g["bpm"] * RATIO)      # project 16th-steps per loop beat
        roots, src = None, None
        if bass_src:          # the pack's own bass stem is the truest root line
            roots, src = _seg_roots_audio(tune432(read48(bass_src)), bar_n, nb), "bass stem"
            if sum(r is not None for r in roots) < len(roots) * 0.4:
                roots = None
        if roots is None and g["midi"]:
            roots, src = _seg_roots_midi(g["midi"], spb, nb * 16), "midi"
        if roots is None:
            roots, src = _seg_roots_audio(tot, bar_n, nb), "loop audio"
        prev = self.key_pc
        clean = []
        for r in roots:
            r = prev if r is None else snap_scale(r, self.key_pc, self.mode)
            clean.append(r)
            prev = r
        self.roots, self.root_src = clean, src
        self.log(f"  loop: {g['grp']} [{g['pack']}] {nb} bars, roots from {src}: "
                 + " ".join(T.NAMES[r] for r in clean[:: 2][:16]))
        return clean

    def timeline(self, secs):
        tl = []
        for s in secs:
            for b in range(s["bars"]):
                j = b % self.loop_bars
                for h in range(2):
                    pc = self.roots[j * 2 + h]
                    t0 = (s["start"] + b) * 16 + h * 8
                    if tl and tl[-1][2] == pc and tl[-1][1] == t0:
                        tl[-1] = (tl[-1][0], t0 + 8, pc, tl[-1][3])
                    else:
                        tl.append((t0, t0 + 8, pc, qual_for(pc, self.key_pc, self.mode)))
        return tl

    def loop_events(self, song, part, gate=None):
        out = []
        for s, p in zip(song["sections"], song["plans"]):
            for b in range(s["bars"]):
                lv = C.active(p, s, gate or part, b)
                if not lv:
                    continue
                t = (s["start"] + b) * 16.0
                v = 1.0 if lv >= 2 else db(LV1_DB[part])
                out.append([t, 16.0, b % self.loop_bars, v, "loop", None, t])
        return out

    def loop_buf(self, part, evs, n, step_n):
        src = self.loop_parts[part]
        P = len(src)
        bar = 16 * step_n
        out = np.zeros((n, 2), np.float32)
        g = self.parts_gain[part]
        starts = {round(e[0] / 16) for e in evs}
        tailn = int(0.45 * SR)
        fin = int(0.004 * SR)
        for e in evs:
            B = int(round(e[0] / 16))
            j = int(e[2])
            a = int(round(B * bar))
            s0 = int(round(j * bar))
            ln = int(round((B + 1) * bar)) - a
            last = (B + 1) not in starts
            L = ln + (tailn if last else 0)
            idx = (np.arange(s0, s0 + L) % P)
            seg = src[idx] * (g * e[3])
            if (B - 1) not in starts:
                seg[:fin] *= np.linspace(0, 1, fin, dtype=np.float32)[:, None]
            if last:
                seg[ln:] *= np.linspace(1, 0, L - ln, dtype=np.float32)[:, None] ** 2
            b2 = min(n, a + L)
            if b2 > a:
                out[a:b2] += seg[: b2 - a]
        return out

    # ---------------- drum loop layer (boom bap / soul): real top loop, varispeed to the project tempo
    def prepare_drum_loop(self, step_n):
        rows = _rows("SELECT path,pack,type,part,grp,bpm,flags,corr FROM samples WHERE bpm IS NOT NULL AND "
                     "(type='drum loop' OR (type='stem' AND part LIKE 'drum:%')) AND pack IN (?,?)",
                     (CYM + "BOOM'N-DrumLoops", CYM + "Exodus-VariousDrums"))
        best = []
        for r in rows:
            for mult in (1, 2, 0.5):
                sp = self.bpm / (r["bpm"] * mult)
                if 0.93 <= sp <= 1.07:
                    best.append((abs(1 - sp), r, sp))
        grps = {}
        for d, r, sp in best:
            gr = grps.setdefault(r["grp"] or r["path"], dict(d=d, sp=sp, rows=[]))
            gr["rows"].append(r)
        if not grps:
            self.log("  no drum loop within +/-7% of the tempo; programmed drums only")
            return False
        keys = sorted(grps, key=lambda k: grps[k]["d"])[:4]
        rr = C.rng_for(self.seeds, "hats")
        k = keys[int(rr.integers(len(keys)))]
        gr = grps[k]
        tops = [r for r in gr["rows"] if r["type"] == "stem" and r["part"] in ("drum:hat", "drum:ohat", "drum:perc", "drum:rim")]
        use = tops or [r for r in gr["rows"] if r["type"] == "drum loop"][:1]
        acc = None
        for r in use:
            x = read48(r["path"])
            acc = x if acc is None else (np.pad(acc, ((0, max(0, len(x) - len(acc))), (0, 0)))[: max(len(acc), len(x))]
                                          + np.pad(x, ((0, max(0, len(acc) - len(x))), (0, 0))))
            self.prov.append(dict(role=f"DRUMLOOP ({r['part'] or 'full'})", pack=r["pack"], file=os.path.relpath(r["path"], os.path.expanduser("~"))))
        sp = gr["sp"]
        acc = varispeed(acc, sp)        # tempo-lock by varispeed (pitch moves with it, like an MPC)
        acc = hpf(acc, 170 if not tops else 90, 2)
        bar = 16 * step_n
        nb = max(1, int(round(len(acc) / bar)))
        P = int(round(nb * bar))
        acc = np.pad(acc, ((0, max(0, P - len(acc))), (0, 0)))[:P]
        rms = float(np.sqrt(np.mean(acc.astype(np.float64) ** 2)))
        self.loop_parts["DRUMLOOP"] = acc
        self.parts_gain["DRUMLOOP"] = db(-21) / max(rms, 1e-9) * db(LOOP_MIX_DB["DRUMLOOP"])
        self.drum_loop_bars = nb
        self.log(f"  drum loop: {k} x{sp:.3f} speed ({'top stems' if tops else 'full loop, HPF 170 Hz'})")
        return True

    def rng(self, key):
        """Sample picks depend on seed AND loop, so different beats get different kits/808s."""
        return np.random.default_rng(C.stable_seed(self.seeds["base"], key, self.seeds.get(key, 0), self.g["grp"]))

    # ---------------- one-shots (Kit interface)
    def kit_pick(self):
        rd, rh, rp = self.rng("drums"), self.rng("hats"), self.rng("perc")
        self.shots = {}
        packs = self.prof["drums"]
        taken = used_samples(self.name)
        for v, r in (("kick", rd), ("snare", rd), ("clap", rd), ("rim", rp), ("snap", rp), ("hat", rh), ("ohat", rh),
                     ("ride", rh), ("shaker", rp), ("cowbell", rp), ("conga", rp), ("tom", rp), ("crash", rd), ("impact", rd)):
            x = pick_oneshot(v, packs, r, avoid=taken if v in ("kick", "snare", "clap", "hat") else ())
            x = x or pick_oneshot(v, packs, r)
            if x:
                self.shots[v] = x
        if "ghost" not in self.shots and "snare" in self.shots:
            self.shots["ghost"] = self.shots["snare"]
        for v, x in self.shots.items():
            self.prov.append(dict(role=v, pack=x["pack"], file=os.path.relpath(x["path"], os.path.expanduser("~"))))

    def get(self, voice, var=0, dur=None):
        key = (voice, var, dur)
        if key in self.c:
            return self.c[key]
        x = None
        if voice == "revcrash" and "crash" in self.shots:
            x = self.get("crash")[::-1].copy()
            k = int(0.01 * SR)
            x[-k:] *= np.linspace(1, 0, k, dtype=np.float32)
        elif voice in self.shots:
            r = self.shots[voice]
            raw = read48(r["path"], mono=True)
            x = trim_lead(raw if "432" in r["pack"] else tune432(raw))     # packs already at A=432 are not retuned
            ml = int(MAXLEN.get(voice, 2.0) * SR)
            if len(x) > ml:
                x = x[:ml].copy()
                k = int(0.03 * SR)
                x[-k:] *= np.linspace(1, 0, k, dtype=np.float32)
            if voice == "ghost":
                x = lpf(x, 4500)
            if voice in ("hat", "conga") and var:
                x = lpf(x, 9000 - 1200 * var) if voice == "hat" else x
            x = (x / max(1e-9, float(np.max(np.abs(x)))) * 0.89).astype(np.float32)
        if x is None:      # no real sample for this voice: synthesized fallback (FX sweeps only in practice)
            I.seed(C.stable_seed(self.seeds["base"], voice, var))
            if voice == "riser":
                x = I.riser(dur or 3.0)
            elif voice == "downlifter":
                x = I.downlifter(dur or 3.0)
            elif voice == "vox":
                x = I.vox("hey")
            else:
                x = getattr(I, voice)() if hasattr(I, voice) else np.zeros(SR // 10, np.float32)
            if voice not in ("riser", "downlifter"):
                self.prov.append(dict(role=voice, pack="CoPro synth fallback", file="(synthesized)"))
        self.c[key] = x
        return x

    # ---------------- 808
    def pick_808(self):
        r = self.rng("808")
        taken = used_samples(self.name)
        rows = _rows("SELECT path,pack,f0,key,dur,flags,prio FROM samples WHERE type='808' AND prio<=5 AND dur>0.6")
        rows = [x for x in rows if x["f0"] and "phase" not in (x["flags"] or "") and "snare" not in x["path"].lower()]
        pref = [x for x in rows if x["pack"] in self.prof["b808"][:1]] or [x for x in rows if x["pack"] in self.prof["b808"]] or rows
        if not pref:
            raise SystemExit("no usable 808 one-shots in the catalog")
        pref.sort(key=lambda x: x["path"])
        pref = [x for x in pref if x["path"] not in taken] or pref
        x = pref[int(r.integers(len(pref)))]
        f0 = x["f0"]
        if x["key"]:     # filename root (440-based) wins; detection picks the octave
            pc = T.parse_key(x["key"])[0]
            cands = [440.0 * 2 ** (((pc + 12 * o) - 69) / 12.0) for o in range(0, 8)]
            f0 = min(cands, key=lambda f: abs(np.log2(f / f0)))
        else:
            f0 = 440.0 * 2 ** (round(12 * np.log2(f0 / 440.0)) / 12.0)
        src = trim_lead(read48(x["path"], mono=True))
        self.s808 = (src / max(1e-9, float(np.max(np.abs(src)))) * 0.89).astype(np.float32)
        self.f808 = f0
        self.r808 = x
        self.prov.append(dict(role=f"808 (root {f0:.2f} Hz @440, resampled per note to A=432)", pack=x["pack"],
                              file=os.path.relpath(x["path"], os.path.expanduser("~"))))

    def bass(self, note, secs, glide_from=None):
        src, f0 = self.s808, self.f808
        tgt = T.mtof(note) / f0
        N = int((secs + 0.04) * SR)
        r = np.full(N, tgt, np.float64)
        gms = self.prof.get("glide_ms", 80)
        if glide_from is not None and gms:
            st = T.mtof(glide_from) / f0
            k = min(N, int(gms / 1000 * SR))
            r[:k] = st * (tgt / st) ** (np.linspace(0, 1, k) ** 0.7)
        pos = np.concatenate([[0.0], np.cumsum(r[:-1])])
        y = np.interp(pos, np.arange(len(src)), src, right=0.0).astype(np.float32)
        # clean boom: keep the sample's body (<200 Hz), thin its saturated harmonics, add a pure sine sub that follows the same glide
        low = lpf(y, 200, 4)
        harm = y - low
        ph = 2 * np.pi * np.cumsum(f0 * r) / SR
        t = np.arange(N) / SR
        env = np.minimum(1.0, t / 0.006) * np.exp(-t / max(0.45, secs * 1.6))
        sub = (np.sin(ph) * env).astype(np.float32)
        peak = float(np.max(np.abs(y))) or 1.0
        y = (low * 0.85 + sub * 0.55 * peak + harm * 0.22).astype(np.float32)
        y = (np.tanh(1.12 * y / peak) / np.tanh(1.12) * peak).astype(np.float32)   # near-clean: no buzz
        return y


# ------------------------------------------------------------------ compose glue
def compose_v2(style, st, seeds, bars, key=None, loop=None, exclude=(), log=print, eng=None, name=None):
    eng = eng or SampleEngine(style, st, seeds, key=key, loop=loop, exclude=exclude, log=log, name=name)
    bpm = eng.bpm
    step_n = 60.0 / bpm / 4.0 * SR
    eng.prepare_loops(step_n)
    secs = C.build_sections(st, bars)
    tl = eng.timeline(secs)
    song = C.compose(style, st, bpm, eng.key, bars, seeds, tl_override=tl)
    st = dict(st)
    song["parts"]["CHORDS"] = eng.loop_events(song, "CHORDS") if "CHORDS" in eng.loop_parts else []
    song["parts"]["MELODY"] = eng.loop_events(song, "MELODY") if "MELODY" in eng.loop_parts else []
    song["parts"]["COUNTER"] = eng.loop_events(song, "COUNTER") if "COUNTER" in eng.loop_parts else []
    if eng.prof.get("drum_loop") and eng.prepare_drum_loop(step_n):
        song["parts"]["DRUMLOOP"] = eng.loop_events(song, "DRUMLOOP", gate="HATS")
        song["parts"]["HATS"] = [e for e in song["parts"]["HATS"] if e[4] == "ohat"]   # the real top loop carries the hats
    eng.kit_pick()
    eng.pick_808()
    song["instruments"] = {"CHORDS": "loop", "MELODY": "loop", "COUNTER": "loop", "BASS": "808",
                           "LOOP": eng.g["grp"], "808": os.path.basename(eng.r808["path"]),
                           "KIT": {k: os.path.basename(v["path"]) for k, v in eng.shots.items()}}
    song["progression"] = "loop roots: " + " ".join(T.NAMES[r] for r in eng.roots[::2])
    song["bridge_progression"] = song["progression"]
    song["engine"] = "sample"
    return song, st, eng


# ------------------------------------------------------------------ provenance
LICENSE_NOTE = {
    "Cymatics": "Cymatics packs: royalty-free for commercial use per the Cymatics licence (confirm the purchase/free-download licence on your account).",
    "Function Loops": "Function Loops / SHARP packs: royalty-free sample licence (confirm you hold it; some were free promos).",
    "SHARP": "SHARP (Function Loops label): royalty-free sample licence (confirm).",
    "Ghosthack": "Ghosthack: royalty-free (Advent calendar freebie, confirm terms).",
    "Gstompsound": "Gstompsound PT_/CFT_ kits: confirm where these came from and that the licence covers commercial release.",
    "CoPro synth": "Synthesized by CoPro (no licence needed).",
    "NSAI": "Agent-made NSAI packs (no third-party licence).",
}


def write_provenance(root=V2_ROOT, out=os.path.expanduser("~/Studio/CoPro/SAMPLE_PROVENANCE.md")):
    lines = ["# CoPro v2 sample provenance", "",
             "Every CoPro v2 beat is built from third-party sample packs. **Justin must confirm he holds a licence for each pack "
             "below before releasing a beat commercially.** Loops are tuned to A=432 by plain resampling (x0.981818); "
             "nothing is AI-generated.", ""]
    packs_all = {}
    for d in sorted(os.listdir(root)) if os.path.isdir(root) else []:
        p = os.path.join(root, d, "copro.json")
        if not os.path.exists(p):
            continue
        m = json.load(open(p))
        v = m["versions"][-1]
        lines += [f"## {m['name']}  ({m['style']}, {m['bpm']:.2f} BPM, {m['key']}, v{v['version']})", ""]
        byp = {}
        for s in v.get("samples", []):
            byp.setdefault(s["pack"], []).append(s)
            packs_all.setdefault(s["pack"], set()).add(m["name"])
        for pk, ss in byp.items():
            lines.append(f"- **{pk}**")
            for s in ss:
                lines.append(f"  - {s['role']}: `{s['file']}`")
        lines.append("")
    lines += ["## Packs used (licence check list)", ""]
    for pk, names in sorted(packs_all.items()):
        note = next((v for k, v in LICENSE_NOTE.items() if k.lower() in pk.lower()), "confirm licence")
        lines.append(f"- [ ] **{pk}** - used in {len(names)} beat(s). {note}")
    tmp = out + ".tmp"
    open(tmp, "w").write("\n".join(lines) + "\n")
    os.replace(tmp, out)
    return out
