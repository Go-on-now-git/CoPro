"""CoPro composer: arrangement + drum grammar + 808/bass + chords + melody + counter + perc + FX.

Everything is on a 16th-note step grid (16 steps per bar). An event is
    [t, d, n, v, voice, glide]   t/d in steps (float), n = midi note, v = 0..1 velocity,
voice = sound name, glide = midi note to slide from (or None).
Each part uses its own seed so `copro vary --part X` changes only X (808 follows the kick by design).
"""
import hashlib
import json

import numpy as np

from . import theory as T

PARTS = ["KICK", "DRUMS", "HATS", "BASS", "CHORDS", "MELODY", "COUNTER", "PERC", "FX"]
SEED_KEYS = ["arrangement", "drums", "hats", "808", "chords", "melody", "counter", "perc"]
GM = {"kick": 36, "snare": 38, "ghost": 38, "clap": 39, "rim": 37, "tom": 45, "snap": 40, "hat": 42, "ohat": 46,
      "ride": 51, "shaker": 70, "cowbell": 56, "conga": 63, "crash": 49, "riser": 84, "impact": 85,
      "revcrash": 86, "downlifter": 87, "vox": 88}

# section level tables: part -> level (0 off, 1 sparse/sit back, 2 full)
L = lambda **kw: {p: kw.get(p, 0) for p in PARTS if p != "FX"}   # noqa: E731
PLANS = {
    "trap": {
        "Intro": dict(lv=L(HATS=1, CHORDS=1, MELODY=2), enter={"HATS": 0.5}),
        "Verse": dict(lv=L(KICK=2, DRUMS=2, HATS=1, BASS=1, CHORDS=1, MELODY=1, PERC=1)),
        "Hook": dict(lv=L(KICK=2, DRUMS=2, HATS=2, BASS=2, CHORDS=2, MELODY=2, COUNTER=2, PERC=2)),
        "Bridge": dict(lv=L(KICK=2, DRUMS=1, HATS=1, BASS=2, CHORDS=2, COUNTER=2), enter={"KICK": 0.5, "BASS": 0.5, "DRUMS": 0.5}),
        "Outro": dict(lv=L(KICK=2, DRUMS=2, HATS=1, BASS=1, CHORDS=1, MELODY=2), exit={"KICK": 0.5, "DRUMS": 0.5, "HATS": 0.5, "BASS": 0.5}),
    },
    "boombap": {
        "Intro": dict(lv=L(HATS=1, CHORDS=2, MELODY=1), enter={"HATS": 0.5}),
        "Verse": dict(lv=L(KICK=2, DRUMS=2, HATS=1, BASS=2, CHORDS=1, MELODY=1)),
        "Hook": dict(lv=L(KICK=2, DRUMS=2, HATS=2, BASS=2, CHORDS=2, MELODY=2, COUNTER=2, PERC=2)),
        "Bridge": dict(lv=L(KICK=2, DRUMS=2, HATS=1, BASS=1, CHORDS=2, MELODY=2, COUNTER=2), enter={"KICK": 0.5, "DRUMS": 0.5}),
        "Outro": dict(lv=L(KICK=2, DRUMS=2, HATS=1, BASS=2, CHORDS=1, MELODY=2), exit={"KICK": 0.5, "DRUMS": 0.5, "BASS": 0.5, "HATS": 0.5}),
    },
    "dub": {
        "Intro": dict(lv=L(DRUMS=1, CHORDS=2, HATS=1), enter={"HATS": 0.5}),
        "Verse": dict(lv=L(KICK=2, DRUMS=2, HATS=1, BASS=2, CHORDS=1)),
        "Hook": dict(lv=L(KICK=2, DRUMS=2, HATS=2, BASS=2, CHORDS=2, MELODY=2, COUNTER=2, PERC=2)),
        "Bridge": dict(lv=L(DRUMS=1, BASS=2, CHORDS=1, MELODY=1), enter={"BASS": 0.0}),
        "Outro": dict(lv=L(KICK=2, DRUMS=2, HATS=1, BASS=2, CHORDS=1, MELODY=1), exit={"KICK": 0.5, "BASS": 0.5, "HATS": 0.5}),
    },
    "dnb": {
        "Intro": dict(lv=L(HATS=1, CHORDS=2, MELODY=1, PERC=1), enter={"HATS": 0.5, "PERC": 0.5}),
        "Verse": dict(lv=L(KICK=2, DRUMS=2, HATS=1, BASS=2, CHORDS=1, PERC=1)),
        "Hook": dict(lv=L(KICK=2, DRUMS=2, HATS=2, BASS=2, CHORDS=2, MELODY=2, COUNTER=2, PERC=2)),
        "Bridge": dict(lv=L(CHORDS=2, MELODY=2, COUNTER=1)),
        "Outro": dict(lv=L(KICK=2, DRUMS=2, HATS=1, PERC=1, CHORDS=1), exit={"KICK": 0.5, "DRUMS": 0.5}),
    },
    "house": {
        "Intro": dict(lv=L(KICK=2, HATS=1, DRUMS=1, PERC=1), enter={"DRUMS": 0.5, "PERC": 0.5}),
        "Verse": dict(lv=L(KICK=2, DRUMS=2, HATS=1, BASS=2, CHORDS=1, PERC=1)),
        "Hook": dict(lv=L(KICK=2, DRUMS=2, HATS=2, BASS=2, CHORDS=2, MELODY=2, COUNTER=1, PERC=2)),
        "Bridge": dict(lv=L(CHORDS=2, MELODY=1, HATS=1), enter={"HATS": 0.5}),
        "Outro": dict(lv=L(KICK=2, DRUMS=1, HATS=1, PERC=1), exit={"DRUMS": 0.5, "PERC": 0.75}),
    },
}
LABELS = {"house": {"Verse": "Groove", "Hook": "Drop", "Bridge": "Breakdown"},
          "dnb": {"Verse": "Roller", "Hook": "Drop", "Bridge": "Breakdown"}}


def stable_seed(*parts):
    h = hashlib.sha256("|".join(str(p) for p in parts).encode()).hexdigest()
    return int(h[:8], 16)


def rng_for(seeds, key):
    return np.random.default_rng(stable_seed(seeds["base"], key, seeds.get(key, 0)))


# ------------------------------------------------------------------ arrangement
def build_sections(st, bars):
    order = ["Intro", "Verse", "Hook", "Verse", "Hook", "Bridge", "Hook", "Outro"]
    units = max(8, bars // 8)
    n = [1] * 8
    prio = [1, 3, 2, 4, 6, 5, 0, 7]
    k = 0
    while sum(n) < units:
        n[prio[k % 8]] += 1
        k += 1
    secs, start, cnt = [], 0, {}
    for kind, u in zip(order, n):
        cnt[kind] = cnt.get(kind, 0) + 1
        lab = LABELS.get(st["family"], {}).get(kind, kind)
        label = lab + (f" {cnt[kind]}" if kind in ("Verse", "Hook") else "")
        secs.append(dict(kind=kind, label=label, start=start, bars=u * 8))
        start += u * 8
    return secs


def build_plan(st, secs, r):
    fam = st["family"]
    plans = []
    hooks = [i for i, s in enumerate(secs) if s["kind"] == "Hook"]
    for i, s in enumerate(secs):
        p = json.loads(json.dumps(PLANS[fam][s["kind"]]))
        p.setdefault("enter", {})
        p.setdefault("exit", {})
        nxt = secs[i + 1]["kind"] if i + 1 < len(secs) else None
        p["end"] = "none"
        if s["kind"] == "Verse" and nxt == "Hook":
            p["end"] = "drop" if fam in ("trap", "boombap", "dub") else "fill"
        elif s["kind"] == "Hook" and nxt in ("Verse", "Bridge"):
            p["end"] = "fill"
        elif s["kind"] == "Bridge":
            p["end"] = "build"
        elif s["kind"] == "Intro" and fam in ("house", "dnb"):
            p["end"] = "build"
        p["mid_drop"] = s["kind"] == "Verse" and s["bars"] >= 16 and fam in ("trap", "boombap")
        p["impact"] = i in (hooks[0], hooks[-1]) and fam != "boombap" or (fam == "boombap" and i == hooks[0])
        p["riser"] = (s["kind"] == "Bridge") or (fam in ("house", "dnb") and s["kind"] == "Intro")
        p["revcrash"] = s["kind"] == "Intro" and fam in ("trap", "boombap")
        p["crash"] = s["kind"] == "Hook" and fam in ("boombap", "dnb", "house", "dub")
        # variation: second verse gets the counter line sparsely in trap/boombap so V2 != V1
        if s["kind"] == "Verse" and s["label"].endswith("2") and r.random() < 0.6:
            p["lv"]["COUNTER"] = 1
        plans.append(p)
    return plans


def active(plan, sec, part, bar_in_sec):
    lv = plan["lv"].get(part, 0)
    if lv == 0:
        return 0
    frac = bar_in_sec / sec["bars"]
    if frac < plan["enter"].get(part, 0.0):
        return 0
    if part in plan["exit"] and frac >= plan["exit"][part]:
        return 0
    return lv


# ------------------------------------------------------------------ harmony
def chord_timeline(st, secs, plans, key_pc, r):
    progs = st["progs"]
    prog = progs[int(r.integers(len(progs)))]
    bprog = st["bridge_progs"][int(r.integers(len(st["bridge_progs"])))]
    tl = []   # (start_step, end_step, root_pc, qual)
    for s in secs:
        pr = bprog if s["kind"] == "Bridge" else prog
        b = 0
        while b < s["bars"]:
            for semi, q, nb in pr:
                if b >= s["bars"]:
                    break
                st0 = (s["start"] + b) * 16
                tl.append((st0, st0 + int(nb * 16), (key_pc + semi) % 12, q))
                b += nb
    return tl, prog, bprog


def chord_at(tl, step):
    for c in tl:
        if c[0] <= step < c[1]:
            return c
    return tl[-1]


# ------------------------------------------------------------------ helpers
def ev(t, d, n, v, voice, g=None):
    return [float(t), float(d), int(n), float(max(0.05, min(1.0, v))), voice, g]


def roll(t0, length, spacing, v0, v1, voice="hat"):
    out, k = [], int(round(length / spacing))
    for i in range(k):
        out.append(ev(t0 + i * spacing, spacing, GM[voice], v0 + (v1 - v0) * i / max(1, k - 1), voice))
    return out


# ------------------------------------------------------------------ drums
def kick_grid(st, secs, plans, r):
    """Per-bar kick step lists (the groove grid), independent of whether the kick plays."""
    voc = st["kicks"]
    A = voc[int(r.integers(len(voc)))]
    Bp = voc[int(r.integers(len(voc)))]
    if st["family"] == "house":
        C = list(Bp)
    else:
        C = sorted(set(Bp + [14 if 14 not in Bp else 15]) - set(snare_steps(st)))
    grid = {}
    for s in secs:
        for b in range(s["bars"]):
            ph = b % 4
            pat = [A, Bp, A, C][ph] if s["kind"] != "Verse" else [A, Bp, A, Bp if b % 8 != 7 else C][ph]
            grid[s["start"] + b] = list(pat)
    return grid, (A, Bp, C)


def snare_steps(st):
    if st["family"] == "dub":
        return [8]
    return [8] if st["feel"] == "half" else [4, 12]


def gen_drums(st, secs, plans, kgrid, r):
    kick, drums = [], []
    sn = snare_steps(st)
    fam = st["family"]
    for s, p in zip(secs, plans):
        for b in range(s["bars"]):
            bar = s["start"] + b
            t0 = bar * 16
            lk, ld = active(p, s, "KICK", b), active(p, s, "DRUMS", b)
            if lk:
                for k in kgrid[bar]:
                    v = 0.95 if k == 0 else 0.82 + 0.1 * r.random()
                    kick.append(ev(t0 + k, 2, GM["kick"], v, "kick"))
            if not ld:
                continue
            last_bar = b == s["bars"] - 1
            for k in sn:
                if fam == "dub":
                    drums.append(ev(t0 + k, 2, GM["rim"], 0.9, "rim"))
                    if ld >= 2 and s["kind"] == "Hook":
                        drums.append(ev(t0 + k, 2, GM["snare"], 0.6, "snare"))
                    continue
                if fam == "house":
                    drums.append(ev(t0 + k, 2, GM["clap"], 0.92, "clap"))
                    continue
                use_snare = not (fam == "trap" and st["clap"] == "always" and ld == 1)
                if use_snare:
                    drums.append(ev(t0 + k, 2, GM["snare"], 0.95 if ld >= 2 else 0.85, "snare"))
                if st["clap"] == "always" or (st["clap"] == "hook" and s["kind"] in ("Hook",) and ld >= 2):
                    drums.append(ev(t0 + k + 0.0, 2, GM["clap"], 0.85, "clap"))
            # ghosts / pickups (boom bap pocket; trap: rare pickup at phrase end)
            if st["ghosts"] > 0 and ld >= 1 and fam != "house":
                cands = [3, 7, 9, 11, 15] if fam != "trap" else [15]
                if fam == "dnb":
                    cands = [7, 9, 14, 15]
                busy = set(kgrid[bar]) | set(sn)
                for g in cands:
                    if g in busy:
                        continue
                    prob = st["ghosts"] * (0.6 if fam != "trap" else (1.0 if b % 4 == 3 else 0.0))
                    if r.random() < prob:
                        drums.append(ev(t0 + g, 1, GM["ghost"], 0.22 + 0.12 * r.random(), "ghost"))
            if st["name"] == "drill" and b % 2 == 1:   # drill: late second snare in bar 2
                drums.append(ev(t0 + 14, 2, GM["snare"], 0.62, "snare") if r.random() < 0.7 else ev(t0 + 11, 2, GM["snare"], 0.6, "snare"))
            if last_bar and p["end"] == "fill":
                drums += drum_fill(st, t0, r)
            if p["end"] == "build" and b >= s["bars"] - 2:
                if b == s["bars"] - 2:
                    drums += roll(t0, 16, 4, 0.35, 0.55, "snare")
                else:
                    drums += roll(t0, 8, 2, 0.5, 0.7, "snare") + roll(t0 + 8, 8, 1, 0.65, 1.0, "snare")
    return kick, drums


def drum_fill(st, t0, r):
    fam = st["family"]
    kind = r.integers(3)
    if fam == "trap":
        if kind == 0:
            return roll(t0 + 12, 4, 1, 0.45, 0.85, "snare")
        if kind == 1:
            return [ev(t0 + 14, 1, GM["snare"], 0.6, "snare"), ev(t0 + 15, 1, GM["snare"], 0.8, "snare")]
        return [ev(t0 + 13, 1, GM["tom"], 0.7, "tom"), ev(t0 + 14, 1, GM["tom"], 0.75, "tom"), ev(t0 + 15, 1, GM["snare"], 0.85, "snare")]
    if fam in ("boombap", "dub"):
        if kind == 0:
            return [ev(t0 + 14, 1, GM["snare"], 0.55, "snare"), ev(t0 + 15, 1, GM["snare"], 0.7, "snare")]
        return [ev(t0 + 13, 1, GM["ghost"], 0.35, "ghost"), ev(t0 + 15, 1, GM["snare"], 0.7, "snare")]
    return roll(t0 + 8, 8, 1, 0.4, 0.9, "snare")


def gen_hats(st, secs, plans, r):
    out = []
    hs = st["hats"]
    fam = st["family"]
    for s, p in zip(secs, plans):
        for b in range(s["bars"]):
            lv = active(p, s, "HATS", b)
            if not lv:
                continue
            t0 = (s["start"] + b) * 16
            mode = hs["hook"] if lv >= 2 else hs["verse"]
            phrase_end = (b % 4 == 3) if lv >= 2 else (b % 8 == 7)
            last = b == s["bars"] - 1
            roll_ok = hs["roll"] == "trap" and phrase_end and not (last and p["end"] in ("drop", "build"))
            hits = []
            if mode == "8":
                hits = [(k, 0.78 if k % 4 == 0 else 0.6) for k in range(0, 16, 2)]
            elif mode == "16":
                hits = [(k, 0.8 if k % 4 == 0 else 0.64 if k % 2 == 0 else 0.48) for k in range(16)]
            elif mode == "16s":   # soft swung 16ths (boom bap hook)
                hits = [(k, 0.7 if k % 4 == 0 else 0.55 if k % 2 == 0 else 0.32) for k in range(16)]
            elif mode == "16h":   # house: 16th closed hats, offbeat accent
                hits = [(k, 0.42 + (0.25 if k % 4 == 2 else 0) + (0.1 if k % 2 == 0 else 0)) for k in range(16)]
            elif mode == "trip":  # migos: 8th-note triplets on bars 2 & 4, straight 8ths otherwise
                if b % 2 == 1:
                    hits = [(i * 4 / 3.0, 0.75 if i % 3 == 0 else 0.55) for i in range(12)]
                else:
                    hits = [(k, 0.8 if k % 4 == 0 else 0.62 if k % 2 == 0 else 0.45) for k in range(16)]
            elif mode in ("drill", "drill16"):
                base = [0, 3, 6, 8, 11, 14] if mode == "drill16" else [0, 6, 8, 14]
                hits = [(k, 0.8 if k in (0, 8) else 0.6) for k in base]
                if mode == "drill16" and b % 2 == 1:
                    hits += [(12.667, 0.5), (13.333, 0.55)]
            if roll_ok:
                hits = [h for h in hits if h[0] < 12]
                kind = r.integers(3)
                if kind == 0:
                    rl = roll(t0 + 12, 4, 0.5, 0.45, 0.85)
                elif kind == 1:
                    rl = roll(t0 + 12, 4, 2 / 3.0, 0.5, 0.85)
                else:
                    rl = roll(t0 + 12, 2, 1, 0.6, 0.7) + roll(t0 + 14, 2, 1 / 3.0, 0.45, 0.85)
                out += rl
            for k, v in hits:
                out.append(ev(t0 + k, 0.5, GM["hat"], v, "hat"))
            if lv >= 2 and hs["ohat"]:
                for k in hs["ohat"]:
                    if fam == "house" or (b % 2 == 1 and r.random() < 0.75):
                        if roll_ok and k >= 12:
                            continue
                        out.append(ev(t0 + k, 2, GM["ohat"], 0.62, "ohat"))
                        out[:] = [e for e in out if not (e[4] == "hat" and abs(e[0] - (t0 + k)) < 1e-6)]
            if fam == "boombap" and lv >= 2 and st["name"] == "cole-soul" and b % 2 == 0:
                out.append(ev(t0, 4, GM["ride"], 0.5, "ride"))
    return out


# ------------------------------------------------------------------ bass
def gen_bass(st, secs, plans, kgrid, tl, r):
    bs = st["bass"]
    mode = bs["mode"]
    lo, hi = bs["lo"], bs["hi"]
    out = []
    riddim = None
    if mode == "riddim":
        cands = [[(2, 2), (4, 1.5), (6, 2), (10, 1), (11, 3), (16 + 2, 2), (16 + 6, 1.5), (16 + 8, 2), (16 + 12, 3)],
                 [(3, 1), (4, 3), (8, 2), (10, 4), (16 + 0, 2), (16 + 3, 1), (16 + 4, 3), (16 + 10, 2), (16 + 12, 2)]]
        rhythm = cands[int(r.integers(len(cands)))]
        degs = [0, 0, 4, 2, 0, 5, 4, 2, 0]
        riddim = [(t, d, degs[i % len(degs)] + (0 if r.random() < 0.7 else int(r.choice([-1, 1])))) for i, (t, d) in enumerate(rhythm)]
    prev = None
    for s, p in zip(secs, plans):
        for b in range(s["bars"]):
            lv = active(p, s, "BASS", b)
            if not lv:
                continue
            bar = s["start"] + b
            t0 = bar * 16
            if mode in ("808", "kick"):
                ks = kgrid[bar]
                if lv == 1 and len(ks) > 2:          # verse: fewer 808 notes, more space
                    ks = [k for k in ks if k == 0 or k >= 10][:2]
                nxt_bar = kgrid.get(bar + 1, [0])
                for j, k in enumerate(ks):
                    t = t0 + k
                    nk = ks[j + 1] if j + 1 < len(ks) else 16 + (nxt_bar[0] if nxt_bar else 0)
                    gap = nk - k
                    c = chord_at(tl, t)
                    n = T.bass_note(c[2], lo, hi)
                    if mode == "kick":
                        d = min(gap - 0.5, 6 if bs.get("long") else 3.5)
                    else:
                        d = min(gap - 0.5, 15.5)
                    g = None
                    if mode == "808" or bs.get("glide"):
                        if prev is not None and prev != n and r.random() < bs.get("glide", 0):
                            g = prev
                        if b % 4 == 3 and j == len(ks) - 1 and r.random() < bs.get("octave", 0) and n + 12 <= hi + 12:
                            g, n = n, n + 12
                    out.append(ev(t, max(1.5, d), n, 0.9 if k == 0 else 0.82, "bass", g))
                    prev = n
                if mode == "kick" and lv >= 2 and r.random() < 0.35 and 14 not in ks and 15 not in ks:
                    nc = chord_at(tl, t0 + 16)
                    pn = T.bass_note(nc[2], lo, hi) + int(r.choice([-1, 2, -2]))
                    out.append(ev(t0 + 14.0, 1.5, pn, 0.7, "bass"))
                if st["bass"].get("walk") and lv >= 2:     # roaring 20s: walking quarter notes in hooks
                    out[:] = [e for e in out if not (t0 <= e[0] < t0 + 16)]
                    c = chord_at(tl, t0)
                    nc = chord_at(tl, t0 + 16)
                    root = T.bass_note(c[2], lo, hi)
                    tones = [root, root + T.QUAL[c[3]][1], root + 7]
                    target = T.bass_note(nc[2], lo, hi)
                    approach = target - 1 if r.random() < 0.6 else target + 1
                    line = [tones[0], tones[1], tones[2], approach]
                    for q, n in enumerate(line):
                        out.append(ev(t0 + q * 4, 3.5, n, 0.9 if q == 0 else 0.75, "bass"))
            elif mode == "riddim":
                if b % 2:
                    continue
                for (t, d, dg) in riddim:
                    tt = t0 + t
                    if tt >= (s["start"] + s["bars"]) * 16:
                        continue
                    c = chord_at(tl, tt)
                    sc = T.scale_notes(c[2], "minor" if c[3].startswith("m") else "mixolydian", lo, hi + 12)
                    base = T.nearest(sc, T.bass_note(c[2], lo, hi))
                    i0 = sc.index(base)
                    n = sc[max(0, min(len(sc) - 1, i0 + dg))]
                    if lv == 1 and t >= 16 and r.random() < 0.3:
                        continue
                    out.append(ev(tt, d, n, 0.85, "bass"))
            elif mode == "roll":
                pat = [2, 6, 10, 14] + ([3, 11] if lv >= 2 else [])
                for k in sorted(pat):
                    c = chord_at(tl, t0 + k)
                    n = T.bass_note(c[2], lo, hi) + (12 if (k == 11 and r.random() < 0.5) else 0)
                    out.append(ev(t0 + k, 1.4, n, 0.85 if k % 4 == 2 else 0.7, "bass"))
    return out


# ------------------------------------------------------------------ chords
def gen_chords(st, secs, plans, tl, r):
    cs = st["chords"]
    out = []
    prev = None
    comp_pats = [[(0, 6), (6, 2), (10, 6)], [(0, 10), (10, 6)], [(0, 3), (3, 5), (8, 8)], [(0, 7), (7, 9)]]
    comp = comp_pats[int(r.integers(len(comp_pats)))]
    stab_pats = [[3, 10], [6, 14], [2, 7, 10], [0, 3, 6]]
    stab = stab_pats[int(r.integers(len(stab_pats)))]
    for s, p in zip(secs, plans):
        for c in tl:
            if not (s["start"] * 16 <= c[0] < (s["start"] + s["bars"]) * 16):
                continue
            b = c[0] // 16 - s["start"]
            lv = active(p, s, "CHORDS", b)
            if not lv:
                continue
            notes = T.voice(c[2], c[3], cs["center"], prev, cs.get("max_notes", 4), cs.get("spread", False))
            prev = notes
            rhythm = cs.get("hook_rhythm") if (lv >= 2 and cs.get("hook_rhythm")) else cs["rhythm"]
            vel = 0.8 if lv >= 2 else 0.62
            length = c[1] - c[0]
            hits = []
            if rhythm == "pad":
                hits = [(0, length - 0.25, vel)]
            elif rhythm == "comp":
                for bb in range(0, length, 16):
                    pat = comp if lv >= 2 else comp[:1]
                    for (k, d) in pat:
                        if bb + k < length:
                            hits.append((bb + k, min(d, length - bb - k) - 0.25, vel * (1.0 if k == 0 else 0.8)))
            elif rhythm == "skank":
                for bb in range(0, length, 16):
                    for k in (4, 12):
                        hits.append((bb + k, 1.2, vel))
                    if lv >= 2:
                        hits.append((bb + 14, 0.8, vel * 0.55))
            elif rhythm == "stab":
                for bb in range(0, length, 16):
                    if lv < 2 and (bb // 16) % 2 == 1:
                        continue
                    for k in (stab if lv >= 2 else stab[:1]):
                        hits.append((bb + k, 1.0, vel))
            elif rhythm == "charleston":
                for bb in range(0, length, 16):
                    hits += [(bb + 0, 5, vel), (bb + 6, 2.5, vel * 0.85)]
            elif rhythm == "stride":
                for bb in range(0, length, 16):
                    root = T.bass_note(c[2], 40, 52)
                    out.append(ev(c[0] + bb, 3, root, vel * 0.9, "chords"))
                    out.append(ev(c[0] + bb + 8, 3, root + 7 if root + 7 <= 55 else root - 5, vel * 0.85, "chords"))
                    hits += [(bb + 4, 2.5, vel * 0.8), (bb + 12, 2.5, vel * 0.8)]
            for (k, d, v) in hits:
                for i, n in enumerate(sorted(notes)):
                    out.append(ev(c[0] + k + 0.06 * i * (rhythm in ("comp", "charleston")), max(0.5, d), n, v, "chords"))
    return out


# ------------------------------------------------------------------ melody + counter
def make_cell(st, key_pc, r, density, start_note=None):
    ms = st["mel"]
    w = np.array(ms["grid"], dtype=float)
    on1 = sorted(r.choice(16, size=min(15, max(2, density // 2 + 1)), replace=False, p=w / w.sum()).tolist())
    w2 = w.copy()
    w2[10:] *= 0.15                      # second bar breathes: little after beat 3
    on2 = sorted(r.choice(16, size=min(15, max(1, density - len(on1))), replace=False, p=w2 / w2.sum()).tolist())
    ons = on1 + [16 + x for x in on2]
    if 0 not in ons:
        ons = [0] + ons
    sc = T.scale_notes(key_pc, ms["scale"], ms["lo"], ms["hi"])
    cur = start_note or T.nearest(sc, (ms["lo"] + ms["hi"]) // 2)
    direction = 1 if r.random() < 0.5 else -1
    cell = []
    for i, t in enumerate(ons):
        nt = ons[i + 1] if i + 1 < len(ons) else 32
        d = max(1, min(ms["maxdur"], nt - t - (0 if r.random() < 0.6 else 1)))
        cell.append([t, d, cur])
        x = r.random()
        idx = sc.index(T.nearest(sc, cur))
        if x < 0.55:
            idx += direction
        elif x < 0.8:
            idx += direction * int(r.integers(2, 4))
        if idx <= 0 or idx >= len(sc) - 1 or r.random() < 0.2:
            direction *= -1
        cur = sc[max(0, min(len(sc) - 1, idx))]
    return cell


def snap_to_chord(n, c, strong):
    pcs = {(c[2] + i) % 12 for i in T.QUAL[c[3]]}
    if n % 12 in pcs:
        return n
    clash = any((n - p) % 12 in (1, 11) for p in pcs)
    if strong or clash:
        cands = [m for m in range(n - 3, n + 4) if m % 12 in pcs]
        if cands:
            return min(cands, key=lambda m: abs(m - n))
    return n


def gen_melody(st, secs, plans, tl, key_pc, r):
    ms = st["mel"]
    A = make_cell(st, key_pc, r, ms["density"])
    A2 = [list(x) for x in A]
    sc = T.scale_notes(key_pc, ms["scale"], ms["lo"], ms["hi"])
    if len(A2) >= 2:
        A2[-1][2] = T.nearest(sc, A2[-1][2] + int(r.choice([-3, 2, 4])))
    Bc = make_cell(st, key_pc, r, max(3, ms["density"] - 1), start_note=A[0][2])
    root_top = [n for n in sc if n % 12 == key_pc]
    if root_top:
        Bc[-1][2] = T.nearest(root_top, Bc[-1][2])
    phrase = [A, A2, A, Bc]
    out = []
    for s, p in zip(secs, plans):
        for b in range(0, s["bars"], 2):
            lv = active(p, s, "MELODY", b)
            if not lv:
                continue
            cell = phrase[(b // 2) % 4]
            t0 = (s["start"] + b) * 16
            for (t, d, n) in cell:
                if lv == 1:      # verse: motif fragment once per 4 bars, then out of the way
                    if (b // 2) % 2 == 1 or t >= 10:
                        continue
                tt = t0 + t
                if tt >= (s["start"] + s["bars"]) * 16:
                    continue
                c = chord_at(tl, tt)
                nn = snap_to_chord(n, c, t % 8 == 0)
                v = (0.85 if t % 4 == 0 else 0.72) * (0.8 if lv == 1 else 1.0)
                out.append(ev(tt, d, nn, v, "melody"))
    return out, phrase


def gen_counter(st, secs, plans, tl, key_pc, melody, r):
    cs = st["counter"]
    mode = cs["mode"]
    out = []
    mel_on = sorted(e[0] for e in melody)
    for s, p in zip(secs, plans):
        for b in range(s["bars"]):
            lv = active(p, s, "COUNTER", b)
            if not lv:
                continue
            t0 = (s["start"] + b) * 16
            c = chord_at(tl, t0)
            tones = [n for n in range(cs["lo"], cs["hi"] + 1) if (n - c[2]) % 12 in [i % 12 for i in T.QUAL[c[3]]]]
            if not tones:
                continue
            if mode == "pad":
                if b % 2 == 0:
                    top = sorted(tones)[len(tones) // 2:][:2]
                    for n in top:
                        out.append(ev(t0, 31.5 if b + 1 < s["bars"] else 15.5, n, 0.55 if lv >= 2 else 0.4, "counter"))
                continue
            if mode == "stab":
                if lv >= 2 and b % 2 == 1:
                    for k in (6, 10) if r.random() < 0.5 else (10,):
                        for n in sorted(tones)[:3]:
                            out.append(ev(t0 + k, 1.5, n, 0.7, "counter"))
                continue
            # answer: fill gaps where the melody rests (call and response)
            if lv == 1 and b % 4 != 2:
                continue
            busy = [x for x in mel_on if t0 <= x < t0 + 16]
            if len(busy) > 2:
                continue
            k0 = 8 if not busy or max(busy) < t0 + 7 else 12
            for j in range(2 if lv >= 2 else 1):
                n = tones[int(r.integers(len(tones)))]
                out.append(ev(t0 + k0 + j * 2, 2, n, 0.6, "counter"))
    return out


# ------------------------------------------------------------------ perc + fx
def gen_perc(st, secs, plans, r):
    pc = st["perc"]
    out = []
    for s, p in zip(secs, plans):
        for b in range(s["bars"]):
            lv = active(p, s, "PERC", b)
            if not lv or lv < pc.get("level", 1) and s["kind"] != "Hook":
                continue
            t0 = (s["start"] + b) * 16
            for k in pc["steps"]:
                if pc["kind"] in ("cowbell", "conga", "rim") and b % 2 == 1 and r.random() < 0.3:
                    continue
                v = 0.7 if k % 4 == 0 else 0.55
                n = GM[pc["kind"]]
                out.append(ev(t0 + k, 1, n, v + 0.1 * r.random(), pc["kind"]))
    return out


def gen_fx(st, secs, plans):
    out = []
    for i, (s, p) in enumerate(zip(secs, plans)):
        t0 = s["start"] * 16
        end = (s["start"] + s["bars"]) * 16
        if p["impact"]:
            out.append(ev(t0, 16, GM["impact"], 0.9, "impact"))
        if p.get("crash"):
            out.append(ev(t0, 16, GM["crash"], 0.75, "crash"))
        if p["riser"]:
            out.append(ev(end - 32, 32, GM["riser"], 0.8, "riser"))
        if p["revcrash"]:
            out.append(ev(end - 16, 16, GM["revcrash"], 0.8, "revcrash"))
        if s["kind"] == "Outro" and st["family"] in ("house", "dnb"):
            out.append(ev(t0, 32, GM["downlifter"], 0.7, "downlifter"))
    return out


# ------------------------------------------------------------------ drops / mutes
def apply_windows(parts, secs, plans, st):
    wins = []   # (start, end, parts)
    dropparts = ["KICK", "DRUMS", "HATS", "BASS", "PERC"]
    for s, p in zip(secs, plans):
        end = (s["start"] + s["bars"]) * 16
        if p["end"] == "drop":
            ln = 8 if st["feel"] == "half" else 4
            wins.append((end - ln, end, dropparts))
        if p["mid_drop"]:
            mid = (s["start"] + s["bars"] // 2) * 16
            wins.append((mid - 4, mid, ["KICK", "BASS"]))
        if p["end"] == "build":
            wins.append((end - 32, end, ["KICK", "BASS", "HATS"]))
    for (a, b, pl) in wins:
        for name in pl:
            keep = []
            for e in parts[name]:
                if a <= e[0] < b:
                    continue
                if e[0] < a < e[0] + e[1]:
                    e[1] = max(0.5, a - e[0])
                keep.append(e)
            parts[name] = keep
    return wins


# ------------------------------------------------------------------ humanize / swing
HUMAN = {"trap": dict(KICK=1.0, DRUMS=2.5, HATS=3.0, BASS=0.0, CHORDS=6, MELODY=5, COUNTER=5, PERC=4, FX=0),
         "boombap": dict(KICK=4.0, DRUMS=5.0, HATS=6.0, BASS=3.0, CHORDS=9, MELODY=8, COUNTER=8, PERC=6, FX=0),
         "dub": dict(KICK=3.0, DRUMS=4.0, HATS=5.0, BASS=3.0, CHORDS=6, MELODY=8, COUNTER=7, PERC=6, FX=0),
         "dnb": dict(KICK=1.0, DRUMS=2.0, HATS=2.5, BASS=0.0, CHORDS=4, MELODY=4, COUNTER=4, PERC=3, FX=0),
         "house": dict(KICK=0.0, DRUMS=1.5, HATS=2.0, BASS=0.0, CHORDS=3, MELODY=3, COUNTER=3, PERC=3, FX=0)}


def humanize(parts, st, bpm, base_seed):
    step_ms = 60000.0 / bpm / 4.0
    hm = HUMAN[st["family"]]
    kick_off = {}
    for name, evs in parts.items():
        r = np.random.default_rng(stable_seed(base_seed, "human", name))
        sw = st["hat_swing"] if name in ("HATS", "PERC") else st["swing"]
        for e in evs:
            t = e[0]
            off = 0.0
            if abs(t - round(t)) < 1e-6 and int(round(t)) % 2 == 1:
                off += (sw - 0.5) * 2.0
            jit = hm.get(name, 0) / step_ms
            off += float(r.uniform(-jit, jit)) if jit else 0.0
            if name == "DRUMS" and e[4] in ("snare", "clap", "rim") and st.get("laid_back_ms"):
                off += st["laid_back_ms"] / step_ms
            if name == "KICK":
                kick_off[round(t, 3)] = off
            if name == "BASS" and round(t, 3) in kick_off:
                off = kick_off[round(t, 3)]          # 808 stays locked to its kick
            e.append(round(t + off, 4))                         # e[6] = played time
            e[3] = float(max(0.05, min(1.0, e[3] * (1 + r.uniform(-0.07, 0.07)))))
    return parts


# ------------------------------------------------------------------ top level
def compose(style_name, st, bpm, key, bars, seeds, tl_override=None):
    st = dict(st)
    st["name"] = style_name
    key_pc, mode, key_label = T.parse_key(key)
    secs = build_sections(st, bars)
    plans = build_plan(st, secs, rng_for(seeds, "arrangement"))
    tl, prog, bprog = chord_timeline(st, secs, plans, key_pc, rng_for(seeds, "chords"))
    if tl_override:
        tl = tl_override
    kgrid, kpats = kick_grid(st, secs, plans, rng_for(seeds, "drums"))
    parts = {}
    parts["KICK"], parts["DRUMS"] = gen_drums(st, secs, plans, kgrid, rng_for(seeds, "drums"))
    parts["HATS"] = gen_hats(st, secs, plans, rng_for(seeds, "hats"))
    parts["BASS"] = gen_bass(st, secs, plans, kgrid, tl, rng_for(seeds, "808"))
    parts["CHORDS"] = gen_chords(st, secs, plans, tl, rng_for(seeds, "chords"))
    parts["MELODY"], phrase = gen_melody(st, secs, plans, tl, key_pc, rng_for(seeds, "melody"))
    parts["COUNTER"] = gen_counter(st, secs, plans, tl, key_pc, parts["MELODY"], rng_for(seeds, "counter"))
    parts["PERC"] = gen_perc(st, secs, plans, rng_for(seeds, "perc"))
    parts["FX"] = gen_fx(st, secs, plans)
    wins = apply_windows(parts, secs, plans, st)
    humanize(parts, st, bpm, seeds["base"])
    for k in parts:
        parts[k].sort(key=lambda e: e[0])
    total = sum(s["bars"] for s in secs)
    # instrument picks (part of the melody/chords/counter seeds)
    inst = {"CHORDS": _pick(st["chords"]["inst"], rng_for(seeds, "chords")),
            "MELODY": _pick(st["mel"]["inst"], rng_for(seeds, "melody")),
            "COUNTER": _pick(st["counter"]["inst"], rng_for(seeds, "counter")),
            "BASS": st["bass"]["inst"]}
    return dict(style=style_name, bpm=bpm, key=key_label, key_pc=key_pc, bars=total, sections=secs, plans=plans,
                chords=[[a, b, T.NAMES[c], q] for a, b, c, q in tl], progression=prog, bridge_progression=bprog,
                kick_patterns=kpats, drops=[[a, b, pl] for a, b, pl in wins], instruments=inst, parts=parts)


def _pick(lst, r):
    r.random()
    return lst[int(r.integers(len(lst)))]


def part_hash(song, part):
    return hashlib.sha256(json.dumps([song["parts"][part], song["instruments"].get(part), song["bpm"]]).encode()).hexdigest()[:12]
