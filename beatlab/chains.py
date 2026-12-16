#!/usr/bin/env python3
"""BeatLab vocal chain definitions (mono track route templates).

Every chain is a list of plugin items from plugdb.P().  Gains in the EQ are given
in dB here and converted to the plugin's linear scale.
"""
from plugdb import P

EQ = "http://lsp-plug.in/plugins/lv2/para_equalizer_x8_mono"
FAT = "http://gareus.org/oss/lv2/fat1"
COMP = "http://lsp-plug.in/plugins/lv2/compressor_mono"
GATE = "http://lsp-plug.in/plugins/lv2/gate_mono"
CLIP = "http://lsp-plug.in/plugins/lv2/clipper_mono"
DEESS = "http://calf.sourceforge.net/plugins/Deesser"
SAT = "http://calf.sourceforge.net/plugins/Saturator"
TAPE = "http://calf.sourceforge.net/plugins/TapeSimulator"
CRUSH = "http://calf.sourceforge.net/plugins/Crusher"
EXCITE = "http://calf.sourceforge.net/plugins/Exciter"
CHORUS = "http://calf.sourceforge.net/plugins/MultiChorus"
VDELAY = "http://calf.sourceforge.net/plugins/VintageDelay"
ROOM = "urn:dragonfly:room"
PLATE = "urn:dragonfly:plate"
HALL = "https://github.com/michaelwillis/dragonfly-reverb"


def lin(db):
    return 10 ** (db / 20.0)


def eq(*bands, gin=0.0, gout=0.0):
    kw = dict(g_in=lin(gin), g_out=lin(gout))
    for i, b in enumerate(bands):
        kind = b[0]
        if kind == "hp":
            kw.update({f"ft_{i}": 2, f"f_{i}": b[1], f"s_{i}": b[2] if len(b) > 2 else 1})
        elif kind == "lp":
            kw.update({f"ft_{i}": 4, f"f_{i}": b[1], f"s_{i}": b[2] if len(b) > 2 else 1})
        elif kind == "bell":
            kw.update({f"ft_{i}": 1, f"f_{i}": b[1], f"g_{i}": lin(b[2]), f"q_{i}": b[3] if len(b) > 3 else 1.0})
        elif kind == "hs":
            kw.update({f"ft_{i}": 3, f"f_{i}": b[1], f"g_{i}": lin(b[2]), f"q_{i}": b[3] if len(b) > 3 else 0.7})
        elif kind == "ls":
            kw.update({f"ft_{i}": 5, f"f_{i}": b[1], f"g_{i}": lin(b[2]), f"q_{i}": b[3] if len(b) > 3 else 0.7})
        elif kind == "notch":
            kw.update({f"ft_{i}": 6, f"f_{i}": b[1], f"q_{i}": b[2] if len(b) > 2 else 8.0})
        else:
            raise ValueError(kind)
    return P(EQ, **kw)


SCALES = {   # semitone sets (0 = C)
    "chrom": range(12),
    "Cm": (0, 2, 3, 5, 7, 8, 10),
    "Gm": (7, 9, 10, 0, 2, 3, 5),
    "Em": (4, 6, 7, 9, 11, 0, 2),
    "Am": (9, 11, 0, 2, 4, 5, 7),
    "F": (5, 7, 9, 10, 0, 2, 4),
    "Dm": (2, 4, 5, 7, 9, 10, 0),
}


def tune(speed=0.1, corr=1.0, scale="chrom", fast=0, active=True, bias=0.5):
    mask = {f"m{n:02d}": (1 if n in set(SCALES[scale]) else 0) for n in range(12)}
    it = P(FAT, mode=0, tuning=432, bias=bias, filter=speed, corr=corr, fastmode=fast, offset=0, **mask)
    if not active:
        it["active"] = False
    return it


def comp(ratio=4, thr_db=-20, att=15, rel=120, knee=0.5, makeup_db=0, rms=1, hp=0):
    kw = dict(cm=0, al=lin(thr_db), at=att, rt=rel, cr=ratio, kn=knee, mk=lin(makeup_db), scm=rms)
    if hp:
        kw.update(shpm=2, shpf=hp)
    return P(COMP, **kw)


def deess(thr=0.18, ratio=4, f=6500, q=1.0, lvl=4.0):
    return P(DEESS, mode=0, detection=0, threshold=thr, ratio=ratio, laxity=15, f1_freq=f - 1500, f2_freq=f,
             f1_level=1.0, f2_level=lvl, f2_q=q)


def sat(drive=3.0, mix=1.0, blend=10, lpost=20000, hpost=10, inp=0.0, out=0.0):
    return P(SAT, level_in=lin(inp), level_out=lin(out), mix=mix, drive=drive, blend=blend,
             lp_post_freq=lpost, hp_post_freq=hpost, pre=0, post=1 if (lpost < 20000 or hpost > 10) else 0)


def tape(mix=0.6, lowpass=12500, noise=0.1, mech=0.2, slow=0, lvl_in=0.5, lvl_out=1.0):
    return P(TAPE, level_in=lvl_in, level_out=lvl_out, mix=mix, lowpass=lowpass, speed=0 if slow else 1,
             noise=noise, mechanical=mech, magnetical=1.0)


def room(wet=15, size=12, decay=0.4, damp=9400, predelay=8, dry=80, width=100):
    return P(ROOM, dry_level=dry, early_level=wet * 0.5, early_send=20, late_level=wet, size=size, width=width,
             predelay=predelay, decay=decay, diffuse=70, spin=0.8, wander=40, in_high_cut=16000,
             early_damp=10000, late_damp=damp, low_boost=40, boost_freq=600, in_low_cut=100)


def plate(wet=20, decay=1.2, predelay=15, high=12000, dry=80, alg=1, width=110):
    return P(PLATE, dry_level=dry, early_level=wet, algorithm=alg, width=width, predelay=predelay,
             decay=decay, low_cut=180, high_cut=high, early_damp=high)


def hall(wet=18, decay=2.4, size=30, predelay=20, dry=80):
    return P(HALL, dry_level=dry, early_level=wet * 0.5, late_level=wet, size=size, width=110, delay=predelay,
             diffuse=90, low_cut=150, low_xo=500, low_mult=1.0, high_cut=8000, high_xo=5500,
             high_mult=0.5, spin=3.0, wander=15, decay=decay, early_send=20, modulation=15)


def delay(bpm, wet=0.35, fb=0.4, l=3, r=5, medium=1, mode=1):
    return P(VDELAY, subdiv=4, time_l=l, time_r=r, feedback=fb, amount=wet, mix_mode=mode, medium=medium,
             dry=1.0, width=1.0, timing=0, bpm=bpm)


def chorus(amount=0.7, depth=5, rate=0.4, voices=4):
    return P(CHORUS, min_delay=6, mod_depth=depth, mod_rate=rate, stereo=180, voices=voices, vphase=64,
             amount=amount, dry=0.8, freq=100, freq2=5000, q=0.125, overlap=0.75)


def crusher(bits=12, samples=1, morph=0.5, out=0.0):
    return P(CRUSH, level_out=lin(out), bits=bits, morph=morph, samples=samples, anti_aliasing=0.5, mode=0)


def excite(amount=2.0, freq=6500, drive=6.0, out=0.0):
    return P(EXCITE, level_out=lin(out), amount=amount, freq=freq, drive=drive, blend=0)


def clipper(drive_db=6.0, out_db=-5.0, thr=0.7, fn=2):
    return P(CLIP, g_in=lin(drive_db), g_out=lin(out_db), lufs_on=0, op=0, ce=1, cf=fn, ct=thr)


def gate(thr_db=-45, attack=2, release=120, red_db=-18):
    return P(GATE, gt=lin(thr_db), gz=lin(red_db), ht=lin(thr_db + 4), hz=lin(-6), at=attack, rt=release)


# =============================================================================
# CHAINS: (template name, description, items)
# =============================================================================
import json as _json, os as _os
_GF = _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "gains.json")


def gains():
    return _json.load(open(_GF)) if _os.path.exists(_GF) else {}


def chains():
    C = []

    C.append(("VOX 01 CLEAN POP LEAD",
              "Modern polished lead. Gentle tune, de-ess, 3:1 comp, tape warmth, small room. Safe starting point for any vocal.",
              [eq(("hp", 85, 1), ("bell", 260, -2.0, 1.0), ("bell", 3500, 2.5, 0.8), ("hs", 11000, 3.0)),
               tune(0.18, 0.55),
               deess(),
               comp(3, -20, 15, 120, 0.5, 3),
               tape(0.5),
               room(12)]))

    C.append(("VOX 02 UPFRONT RAP",
              "In-your-face dry rap vocal. Forward 3-4 kHz, tight 4:1 fast comp, saturation, tiny room. Tuning is loaded but OFF.",
              [eq(("hp", 100, 2), ("bell", 220, -3.0, 1.2), ("bell", 3800, 3.5, 1.0), ("hs", 9000, 2.0)),
               tune(0.1, 1.0, active=False),
               deess(0.14, 4),
               comp(4, -22, 6, 80, 0.4, 5),
               sat(2.5, 0.35),
               room(6, 8, 0.25)]))

    keys = [("TRAP Cm 140", "Cm", 140), ("DRILL Gm 144", "Gm", 144), ("RAGE Em 155", "Em", 155),
            ("PHONK Am 130", "Am", 130), ("HYPER F 160", "F", 160), ("LOFI Dm 88", "Dm", 88)]
    for i, (lab, sc, bpm) in enumerate(keys):
        C.append((f"VOX 03{'abcdef'[i]} HARD TUNE {lab}",
                  f"Robot hard-tune locked to {sc}: fastest correction, full strength, 1/4 ping-pong delay at {bpm} BPM, plate. Matches the {lab.split()[0]} loops.",
                  [eq(("hp", 95, 2), ("bell", 280, -2.5, 1.0), ("bell", 3200, 3.0, 0.9), ("hs", 10000, 3.0)),
                   tune(0.02, 1.0, sc, fast=1),
                   deess(),
                   comp(4, -22, 8, 100, 0.5, 4),
                   sat(2.0, 0.3),
                   delay(bpm, 0.28, 0.35),
                   plate(18, 1.1)]))

    C.append(("VOX 04 DARK DRILL",
              "Cold, dark and close: rolled-off top, scooped lows-mid, 5:1 comp, darker short room. Tune loaded but OFF.",
              [eq(("hp", 110, 2), ("ls", 180, 2.0), ("bell", 400, -2.0, 1.2), ("bell", 2600, 2.5, 1.2), ("hs", 8500, -3.0)),
               tune(0.1, 1.0, active=False),
               deess(0.16, 4, 6000),
               comp(5, -22, 5, 90, 0.35, 5),
               sat(3.0, 0.4, lpost=9000),
               room(10, 14, 0.7, 5500, 5)]))

    C.append(("VOX 05 RAGE SCREAM",
              "Loud, distorted, aggressive. Hard comp, heavy saturation, clipper, bright EQ, short slap room.",
              [eq(("hp", 140, 2), ("bell", 300, -3.0, 1.0), ("bell", 3000, 4.0, 0.9), ("bell", 6500, 3.0, 0.9), gin=-3),
               tune(0.05, 0.8, "Em"),
               comp(8, -26, 2, 60, 0.3, 7),
               sat(7.0, 0.7, inp=2.0, out=-3.0),
               clipper(6.0, -6.0, 0.6),
               room(10, 10, 0.3, 8000, 4)]))

    C.append(("VOX 06 HYPERPOP GLITCH",
              "Bright, crushed and shimmering. Hard tune in F, bitcrush, exciter, chorus and a big plate.",
              [eq(("hp", 150, 2), ("bell", 450, -2.0, 1.0), ("hs", 8000, 3.0), ("bell", 2800, 3.0, 1.0)),
               tune(0.02, 1.0, "F", fast=1),
               comp(4, -22, 5, 80, 0.5, 3),
               crusher(12, 2, 0.5, -1.0),
               excite(1.5, 6000, 6.0),
               chorus(0.9, 6, 0.6),
               plate(26, 1.8, 10, 14000)]))

    C.append(("VOX 07 LOFI TAPE",
              "Dusty tape vocal: band-limited 150 Hz-6.5 kHz, saturated, slow tape, soft crush. Great for lo-fi / boom bap.",
              [eq(("hp", 150, 2), ("lp", 6500, 1), ("bell", 1600, 3.0, 1.0), ("bell", 400, 1.5, 1.0)),
               tune(0.25, 0.4, active=False),
               comp(3, -20, 20, 150, 0.6, 2),
               sat(3.0, 0.5),
               tape(1.0, 7500, 0.3, 0.6, slow=1, lvl_in=0.7),
               crusher(13, 1, 0.5),
               room(14, 10, 0.5, 6000)]))

    C.append(("VOX 08 RADIO TELEPHONE",
              "AM-radio / phone filter: only 500 Hz - 3 kHz, resonant mid, grit and heavy comp. Great for intros and verses.",
              [eq(("hp", 350, 2), ("lp", 3400, 2), ("bell", 1800, 5.0, 2.0), gout=3),
               comp(6, -24, 5, 80, 0.3, 8),
               sat(4.0, 0.7),
               room(4, 8, 0.2, 5000)]))

    C.append(("VOX 09 MEGAPHONE",
              "Bullhorn: 700 Hz - 3.5 kHz, hard clipped, crushed a little. Instant crowd/chant effect.",
              [eq(("hp", 500, 2), ("lp", 4000, 2), ("bell", 1500, 6.0, 1.5), gin=-3, gout=-2),
               comp(8, -28, 2, 50, 0.2, 10),
               clipper(10.0, -5.0, 0.5, 0),
               crusher(12, 3, 0.7)]))

    C.append(("VOX 10 WIDE ADLIBS",
              "Thin, wide background ad-libs: high-passed, chorus, ping-pong delay and plate. Pan/duck under the lead.",
              [eq(("hp", 220, 2), ("bell", 3500, 3.0, 0.8), ("hs", 9000, 3.0)),
               tune(0.1, 0.8),
               deess(),
               comp(5, -24, 8, 90, 0.5, 5),
               chorus(0.9, 5, 0.35),
               delay(140, 0.5, 0.45, 3, 5, 1),
               plate(35, 1.8, 20, 13000)]))

    C.append(("VOX 11 WHISPER ASMR",
              "Close, breathy, intimate. Low end cut, silky top boost, strong de-ess, heavy comp to lift the quiet detail.",
              [eq(("hp", 180, 2), ("bell", 3000, 2.0, 0.8), ("hs", 9500, 6.0)),
               deess(0.1, 6, 7000, 1.0, 6.0),
               comp(3, -35, 10, 140, 0.6, 8),
               excite(1.2, 7500, 6.0),
               room(8, 8, 0.3)]))

    C.append(("VOX 12 MELODIC AUTOTUNE",
              "Future / Don Toliver style: fast but musical tune, warm delay throw, plate and a touch of chorus.",
              [eq(("hp", 90, 2), ("bell", 260, -2.0, 1.0), ("bell", 3300, 2.5, 0.9), ("hs", 10500, 3.0)),
               tune(0.07, 1.0, "chrom"),
               deess(),
               comp(3.5, -21, 10, 110, 0.5, 4),
               tape(0.4),
               chorus(0.35, 4, 0.25, 3),
               delay(140, 0.3, 0.38, 6, 6, 1, 0),
               plate(22, 1.6)]))

    C.append(("VOX 13 PHONK MEMPHIS",
              "Dark smoky Memphis vocal: filtered, saturated, tape-aged, dropped in a long hall.",
              [eq(("hp", 130, 2), ("lp", 7500, 1), ("bell", 1200, 2.5, 1.0), ("bell", 350, 2.0, 1.0)),
               comp(4, -22, 12, 120, 0.5, 2),
               sat(4.0, 0.6, lpost=8000),
               tape(0.9, 8000, 0.2, 0.5, slow=1, lvl_in=0.7),
               hall(22, 2.6)]))

    C.append(("VOX 14 SUBMARINE DEMON",
              "Deep, muffled, menacing voice: huge low-mids, top cut off, thick compression. Use for intros and drops.",
              [eq(("hp", 70, 2), ("ls", 220, 5.0), ("bell", 600, 2.0, 1.0), ("lp", 4500, 2), ("bell", 3000, -4.0, 1.0)),
               comp(6, -24, 4, 90, 0.4, 7),
               sat(4.0, 0.6, lpost=5000),
               room(22, 20, 1.2, 4000, 15)]))

    C.append(("VOX 00 RAW SAFE START",
              "Almost nothing: 80 Hz high-pass, gentle 2:1 level control. Record into this, then swap or stack chains.",
              [eq(("hp", 80, 1)),
               comp(2, -18, 20, 150, 0.7, 2)]))
    return C


if __name__ == "__main__":
    for n, d, it in chains():
        print(n, len(it))
