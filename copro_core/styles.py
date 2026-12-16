"""CoPro style profiles.

A profile = tempo range, feel (half/full time), swing, drum grammar, 808/bass behaviour,
chord vocabulary + voicing/rhythm, melody instrument + scale, counter line, perc, mix, vocal chain.
Progressions are lists of (semitones above tonic, chord quality, length in bars).
Step grid = 16th notes, 16 steps per bar.
"""

HALF, FULL = "half", "full"

# weights for melody onsets over one bar of 16ths (higher = likelier)
W_TRAP = [9, 1, 2, 5, 3, 1, 6, 2, 6, 1, 5, 3, 3, 1, 5, 1]
W_BOOM = [9, 1, 4, 2, 5, 1, 5, 2, 7, 1, 4, 2, 5, 1, 4, 2]
W_JAZZ = [8, 1, 3, 4, 5, 1, 6, 3, 6, 1, 3, 5, 5, 1, 6, 2]
W_DUB = [2, 1, 4, 2, 7, 1, 4, 2, 3, 1, 5, 2, 7, 1, 4, 2]
W_HOUSE = [6, 1, 4, 5, 2, 1, 6, 3, 5, 1, 4, 5, 2, 1, 6, 2]

BASE_MIX = {"kick": 0.0, "snare": -3.0, "clap": -4.5, "ghost": -15.0, "rim": -9.0, "tom": -8.0, "snap": -8.0,
            "hat": -14.0, "ohat": -17.0, "ride": -19.0, "shaker": -19.0, "cowbell": -15.0, "conga": -13.0,
            "bass": -1.5, "chords": -13.0, "melody": -9.0, "counter": -14.0,
            "riser": -15.0, "impact": -9.0, "crash": -16.0, "revcrash": -15.0, "downlifter": -16.0,
            "vox": -14.0, "vinyl": -30.0}


def _mix(**kw):
    m = dict(BASE_MIX)
    m.update(kw)
    return m


TRAP_TONE = {"Intro": {"CHORDS": "radio", "MELODY": "radio"},
             "Verse": {"CHORDS": "pocket", "MELODY": "pocket", "COUNTER": "pocket"},
             "Bridge": {"CHORDS": "dark"}, "Outro": {"CHORDS": "dark", "MELODY": "dark"}}
BOOM_TONE = {"Intro": {"CHORDS": "radio", "MELODY": "radio"},
             "Verse": {"CHORDS": "pocket", "MELODY": "pocket"}, "Outro": {"CHORDS": "dark", "MELODY": "dark"}}
CLUB_TONE = {"Intro": {"CHORDS": "dark", "MELODY": "dark"}, "Verse": {"CHORDS": "pocket", "MELODY": "pocket"},
             "Bridge": {"KICK": "none"}, "Outro": {"CHORDS": "dark", "MELODY": "dark"}}

KIT_TRAP = dict(kick=(150, 44, 0.045, 0.42, 0.55, 1.0), snare=(190, 0.11, 0.18, 1.1, 0.0), clap=(5, 0.011, 0.17),
                hat=(0.05, 0.016, 6800, 0.6), ohat=(0.32, 0.11, 6000, 0.6))
KIT_HARD = dict(kick=(185, 50, 0.03, 0.3, 0.9, 1.8), snare=(200, 0.1, 0.16, 1.3, 0.2), clap=(6, 0.01, 0.14),
                hat=(0.045, 0.014, 7200, 0.7), ohat=(0.3, 0.1, 6200, 0.7))
KIT_BOOM = dict(kick=(120, 48, 0.05, 0.3, 0.35, 1.5, 3200), snare=(175, 0.14, 0.22, 0.8, 0.6, 7000),
                clap=(4, 0.012, 0.15), hat=(0.06, 0.02, 5600, 0.5, 9000), ohat=(0.28, 0.1, 5200, 0.5, 9000))
KIT_SOUL = dict(kick=(110, 46, 0.05, 0.34, 0.25, 1.3, 2600), snare=(165, 0.15, 0.26, 0.7, 0.7, 6000),
                clap=(4, 0.013, 0.18), hat=(0.07, 0.024, 5200, 0.4, 8000), ohat=(0.3, 0.11, 5000, 0.4, 8000))
KIT_CLUB = dict(kick=(165, 48, 0.035, 0.3, 0.6, 1.4), snare=(200, 0.09, 0.15, 1.2, 0.0), clap=(5, 0.009, 0.15),
                hat=(0.04, 0.012, 7500, 0.6), ohat=(0.22, 0.07, 6800, 0.6))
KIT_DUB = dict(kick=(110, 42, 0.06, 0.4, 0.3, 1.2, 1800), snare=(220, 0.08, 0.12, 0.9, 0.0, 6000),
               clap=(3, 0.012, 0.12), hat=(0.05, 0.02, 6000, 0.5, 9000), ohat=(0.25, 0.09, 5600, 0.5, 9000))

STYLES = {
    # ------------------------------------------------------------------ trap family
    "gucci-trap": dict(
        title="Gucci Mane / Zaytoven trap", family="trap", bpm=(132, 145, 140), key="C minor", bars=96,
        feel=HALF, swing=0.5, hat_swing=0.5, kit=KIT_TRAP,
        kicks=[[0, 10], [0, 7, 10], [0, 3, 11], [0, 6, 10, 13], [0, 11, 14], [0, 10, 15]],
        clap="hook", ghosts=0.15, hats=dict(verse="8", hook="16", roll="trap", ohat=[6, 14]),
        perc=dict(kind="rim", steps=[3, 11], level=2),
        bass=dict(mode="808", inst="808", glide=0.18, octave=0.2, drive=1.7, harm=0.3, lo=28, hi=40),
        progs=[[(0, "m", 2), (8, "M", 2), (3, "M", 2), (10, "M", 2)], [(0, "m", 2), (5, "m", 2), (8, "M", 2), (7, "7", 2)],
               [(0, "m", 4), (8, "M", 2), (10, "M", 2)]],
        bridge_progs=[[(8, "M", 2), (10, "M", 2), (5, "m", 2), (7, "m", 2)]],
        chords=dict(inst=["pad", "organ"], rhythm="pad", center=60, max_notes=4),
        mel=dict(inst=["piano", "bell"], scale="minor", lo=67, hi=84, density=5, grid=W_TRAP, maxdur=6),
        counter=dict(inst=["bell", "keys"], mode="answer", lo=72, hi=88),
        mix=_mix(), tone=TRAP_TONE, lead="VOX 02 UPFRONT RAP"),
    "migos-bounce": dict(
        title="Migos triplet bounce", family="trap", bpm=(126, 140, 132), key="G minor", bars=96,
        feel=HALF, swing=0.5, hat_swing=0.5, kit=KIT_TRAP,
        kicks=[[0, 6, 10], [0, 3, 6, 10], [0, 7, 11, 14], [0, 10, 13], [0, 6, 11]],
        clap="always", ghosts=0.1, hats=dict(verse="8", hook="trip", roll="trap", ohat=[14]),
        perc=dict(kind="snap", steps=[12], level=2),
        bass=dict(mode="808", inst="808", glide=0.3, octave=0.3, drive=1.9, harm=0.35, lo=28, hi=40),
        progs=[[(0, "m", 2), (3, "M", 2), (10, "M", 2), (8, "M", 2)], [(0, "m7", 4), (5, "m7", 4)],
               [(0, "m", 2), (8, "M7", 2), (5, "m", 2), (7, "m", 2)]],
        bridge_progs=[[(5, "m7", 4), (8, "M7", 4)]],
        chords=dict(inst=["pad", "bell"], rhythm="pad", center=62, max_notes=4),
        mel=dict(inst=["pluck", "flute"], scale="minpent", lo=67, hi=86, density=6, grid=W_TRAP, maxdur=4),
        counter=dict(inst=["bell"], mode="answer", lo=74, hi=90),
        mix=_mix(), tone=TRAP_TONE, lead="VOX 02 UPFRONT RAP"),
    "memphis-hard": dict(
        title="Memphis hard (Yo Gotti / Three 6 feel)", family="trap", bpm=(136, 150, 144), key="F minor", bars=96,
        feel=HALF, swing=0.5, hat_swing=0.5, kit=KIT_HARD,
        kicks=[[0, 3, 10], [0, 6, 7, 10], [0, 10, 11], [0, 3, 6, 10, 14], [0, 7, 10]],
        clap="always", ghosts=0.1, hats=dict(verse="8", hook="16", roll="trap", ohat=[]),
        perc=dict(kind="cowbell", steps=[0, 3, 6, 10, 12], level=2),
        bass=dict(mode="808", inst="808", glide=0.12, octave=0.15, drive=3.0, harm=0.45, lo=28, hi=39),
        progs=[[(0, "m", 2), (1, "M", 2), (0, "m", 2), (8, "M", 2)], [(0, "m", 4), (1, "M", 2), (7, "dim", 2)],
               [(0, "m", 2), (8, "M", 2), (1, "M", 2), (0, "m", 2)]],
        bridge_progs=[[(1, "M", 4), (8, "M", 2), (7, "dim", 2)]],
        chords=dict(inst=["strings", "keys"], rhythm="pad", center=58, max_notes=3),
        mel=dict(inst=["keys", "bell"], scale="phrygian", lo=65, hi=82, density=5, grid=W_TRAP, maxdur=4),
        counter=dict(inst=["bell"], mode="answer", lo=72, hi=86),
        mix=_mix(cowbell=-17.0), tone=TRAP_TONE, lead="VOX 02 UPFRONT RAP"),
    "drill": dict(
        title="Drill (sliding 808)", family="trap", bpm=(140, 146, 142), key="G minor", bars=96,
        feel=HALF, swing=0.5, hat_swing=0.5, kit=KIT_HARD,
        kicks=[[0, 7], [0, 11], [0, 6, 14], [0, 10], [0, 3, 13]],
        clap="always", ghosts=0.35, hats=dict(verse="drill", hook="drill16", roll="trap", ohat=[]),
        perc=dict(kind="rim", steps=[5, 13], level=2),
        bass=dict(mode="808", inst="808", glide=0.65, octave=0.25, drive=2.0, harm=0.3, lo=29, hi=41),
        progs=[[(0, "m", 2), (8, "M", 2), (5, "m", 2), (7, "7", 2)], [(0, "m", 2), (3, "M", 2), (8, "M", 2), (7, "m", 2)]],
        bridge_progs=[[(8, "M", 4), (7, "7", 4)]],
        chords=dict(inst=["strings"], rhythm="pad", center=60, max_notes=3),
        mel=dict(inst=["piano", "bell"], scale="harmonic", lo=65, hi=84, density=5, grid=W_TRAP, maxdur=4),
        counter=dict(inst=["pluck"], mode="answer", lo=70, hi=86),
        mix=_mix(), tone=TRAP_TONE, lead="VOX 02 UPFRONT RAP"),
    "roaring20s": dict(
        title="Roaring 20s jazz x trap", family="trap", bpm=(132, 145, 138), key="G minor", bars=96,
        feel=HALF, swing=0.5, hat_swing=0.56, kit=KIT_TRAP, vinyl=True,
        kicks=[[0, 10], [0, 6, 10], [0, 7, 10], [0, 10, 14]],
        clap="hook", ghosts=0.2, hats=dict(verse="8", hook="16", roll="trap", ohat=[14]),
        perc=dict(kind="snap", steps=[4, 12], level=1),
        bass=dict(mode="808", inst="808", walk=True, glide=0.1, octave=0.1, drive=1.5, harm=0.35, lo=28, hi=42),
        progs=[[(0, "m6", 2), (9, "m7b5", 2), (2, "7b9", 2), (0, "m6", 2)],
               [(0, "m", 1), (8, "7", 1), (2, "m7b5", 1), (7, "7", 1), (0, "m", 2), (7, "7", 2)],
               [(0, "m6", 2), (5, "m7", 2), (10, "7", 2), (3, "M7", 1), (7, "7b9", 1)]],
        bridge_progs=[[(3, "6", 2), (0, "7", 2), (5, "m7", 2), (7, "7", 2)]],
        chords=dict(inst=["piano"], rhythm="charleston", hook_rhythm="stride", center=62, max_notes=4, spread=True),
        mel=dict(inst=["clarinet", "brass"], scale="harmonic", lo=67, hi=86, density=6, grid=W_JAZZ, maxdur=4),
        counter=dict(inst=["brass"], mode="stab", lo=62, hi=80),
        mix=_mix(chords=-12.0), tone=TRAP_TONE, lead="VOX 02 UPFRONT RAP"),
    "trap-soul-rnb": dict(
        title="Trap soul / R&B", family="trap", bpm=(62, 78, 70), key="Eb minor", bars=64,
        feel=FULL, swing=0.5, hat_swing=0.5, kit=KIT_TRAP,
        kicks=[[0, 7, 10], [0, 6, 9], [0, 10, 11], [0, 3, 7], [0, 8, 10]],
        clap="hook", ghosts=0.1, hats=dict(verse="8", hook="16", roll="trap", ohat=[]),
        perc=dict(kind="snap", steps=[4, 12], level=1),
        bass=dict(mode="808", inst="808", glide=0.35, octave=0.15, drive=1.3, harm=0.2, lo=28, hi=40),
        progs=[[(0, "m9", 2), (8, "M7", 2), (3, "M9", 2), (10, "7", 2)], [(5, "m9", 2), (10, "9", 2), (0, "m9", 4)],
               [(0, "m7", 2), (5, "m9", 2), (8, "M7", 2), (7, "7b9", 2)]],
        bridge_progs=[[(8, "M9", 2), (10, "9", 2), (3, "M7", 2), (7, "7", 2)]],
        chords=dict(inst=["rhodes", "pad"], rhythm="pad", center=62, max_notes=5),
        mel=dict(inst=["vibes", "bell"], scale="minpent", lo=70, hi=86, density=4, grid=W_TRAP, maxdur=8),
        counter=dict(inst=["pluck"], mode="answer", lo=67, hi=84),
        mix=_mix(chords=-11.5, snap=-10.0), tone=TRAP_TONE, lead="VOX 01 CLEAN POP LEAD"),
    # ------------------------------------------------------------------ boom bap family
    "boom-bap": dict(
        title="Boom bap (J. Cole / Zion I)", family="boombap", bpm=(86, 95, 90), key="D minor", bars=80,
        feel=FULL, swing=0.58, hat_swing=0.58, kit=KIT_BOOM, vinyl=True, laid_back_ms=9,
        kicks=[[0, 8, 10], [0, 7, 10], [0, 10], [0, 3, 8], [0, 2, 10], [0, 7, 8, 14]],
        clap="never", ghosts=0.6, hats=dict(verse="8", hook="16s", roll="none", ohat=[14]),
        perc=dict(kind="shaker", steps=[2, 6, 10, 14], level=2),
        bass=dict(mode="kick", inst="upright", lo=31, hi=45),
        progs=[[(0, "m9", 2), (5, "m7", 2), (10, "M7", 2), (9, "7b9", 2)], [(0, "m7", 4), (8, "M7", 2), (7, "m7", 2)],
               [(0, "m9", 1), (3, "M7", 1), (5, "m9", 2), (0, "m9", 1), (10, "7", 1), (8, "M7", 2)]],
        bridge_progs=[[(5, "m9", 4), (7, "7b9", 4)]],
        chords=dict(inst=["rhodes", "piano"], rhythm="comp", center=60, max_notes=4, spread=True),
        mel=dict(inst=["vibes", "piano"], scale="dorian", lo=67, hi=84, density=4, grid=W_BOOM, maxdur=6),
        counter=dict(inst=["strings"], mode="pad", lo=60, hi=79),
        mix=_mix(snare=-2.0, hat=-13.0, ghost=-13.0, bass=-2.5), tone=BOOM_TONE, lead="VOX 02 UPFRONT RAP"),
    "cole-soul": dict(
        title="Cole soul (warm keys, pocket drums)", family="boombap", bpm=(82, 92, 88), key="Ab major", bars=80,
        feel=FULL, swing=0.56, hat_swing=0.56, kit=KIT_SOUL, vinyl=True, laid_back_ms=11,
        kicks=[[0, 8, 10], [0, 7, 10], [0, 10, 15], [0, 3, 10], [0, 9, 10]],
        clap="never", ghosts=0.5, hats=dict(verse="8", hook="16s", roll="none", ohat=[14]),
        perc=dict(kind="shaker", steps=[2, 6, 10, 14], level=2),
        bass=dict(mode="kick", inst="upright", lo=31, hi=46),
        progs=[[(0, "M9", 2), (9, "m9", 2), (2, "m9", 2), (7, "9", 2)], [(5, "M9", 2), (4, "m7", 2), (2, "m9", 2), (7, "13", 2)],
               [(0, "M7", 2), (4, "m7", 2), (5, "M9", 2), (7, "9", 2)]],
        bridge_progs=[[(9, "m9", 2), (5, "M9", 2), (2, "m9", 2), (7, "13", 2)]],
        chords=dict(inst=["rhodes"], rhythm="comp", center=62, max_notes=5, spread=True),
        mel=dict(inst=["piano", "flute"], scale="majpent", lo=69, hi=86, density=4, grid=W_BOOM, maxdur=8),
        counter=dict(inst=["strings"], mode="pad", lo=64, hi=81),
        mix=_mix(snare=-2.5, bass=-2.5, chords=-11.5), tone=BOOM_TONE, lead="VOX 02 UPFRONT RAP"),
    "west-coast": dict(
        title="West coast (Vince Staples / G-funk lean)", family="boombap", bpm=(90, 100, 95), key="E minor", bars=80,
        feel=FULL, swing=0.54, hat_swing=0.54, kit=KIT_CLUB, laid_back_ms=4,
        kicks=[[0, 6, 8], [0, 3, 10], [0, 8, 11], [0, 6, 10], [0, 7, 10, 13]],
        clap="always", ghosts=0.25, hats=dict(verse="8", hook="16", roll="none", ohat=[6]),
        perc=dict(kind="cowbell", steps=[10], level=2),
        bass=dict(mode="kick", inst="moog", glide=0.3, lo=28, hi=43, long=True),
        progs=[[(0, "m9", 2), (5, "9", 2), (0, "m9", 2), (5, "9", 2)], [(0, "m7", 2), (9, "m7b5", 2), (5, "9", 2), (7, "m7", 2)],
               [(0, "m9", 4), (3, "M7", 2), (2, "7", 2)]],
        bridge_progs=[[(3, "M7", 4), (5, "9", 4)]],
        chords=dict(inst=["pad", "rhodes"], rhythm="pad", center=60, max_notes=4),
        mel=dict(inst=["whistle"], scale="minpent", lo=74, hi=91, density=4, grid=W_BOOM, maxdur=8),
        counter=dict(inst=["pluck"], mode="answer", lo=64, hi=79),
        mix=_mix(melody=-12.0, clap=-5.0), tone=BOOM_TONE, lead="VOX 02 UPFRONT RAP"),
    # ------------------------------------------------------------------ others
    "dub": dict(
        title="Dub / one drop", family="dub", bpm=(68, 80, 74), key="A minor", bars=72,
        feel=HALF, swing=0.54, hat_swing=0.54, kit=KIT_DUB, laid_back_ms=6,
        kicks=[[8]], clap="never", ghosts=0.3, hats=dict(verse="8", hook="8", roll="none", ohat=[]),
        perc=dict(kind="conga", steps=[3, 7, 11, 14], level=2),
        bass=dict(mode="riddim", inst="sub", lo=33, hi=48),
        progs=[[(0, "m", 2), (10, "M", 2), (0, "m", 2), (10, "M", 2)], [(0, "m", 4), (5, "m", 2), (7, "m", 2)],
               [(0, "m7", 2), (3, "M", 2), (10, "M", 2), (0, "m7", 2)]],
        bridge_progs=[[(5, "m7", 4), (0, "m7", 4)]],
        chords=dict(inst=["organ"], rhythm="skank", center=62, max_notes=3),
        mel=dict(inst=["melodica"], scale="minor", lo=67, hi=84, density=4, grid=W_DUB, maxdur=6),
        counter=dict(inst=["brass"], mode="stab", lo=62, hi=78),
        echo=["rim", "chords", "counter"], mix=_mix(rim=-8.0, bass=0.0, chords=-14.0),
        tone=BOOM_TONE, lead="VOX 02 UPFRONT RAP"),
    "dnb": dict(
        title="Drum & bass (liquid / rolling)", family="dnb", bpm=(170, 176, 174), key="F minor", bars=128,
        feel=FULL, swing=0.5, hat_swing=0.5, kit=KIT_CLUB,
        kicks=[[0, 10], [0, 7, 10], [0, 10, 14], [0, 10, 11]],
        clap="never", ghosts=0.4, hats=dict(verse="8", hook="16", roll="none", ohat=[2]),
        perc=dict(kind="shaker", steps=[1, 3, 5, 7, 9, 11, 13, 15], level=2),
        bass=dict(mode="808", inst="reese", glide=0.0, octave=0.0, lo=29, hi=41, long=True),
        progs=[[(0, "m9", 4), (8, "M7", 4)], [(0, "m9", 2), (3, "M7", 2), (10, "9", 2), (8, "M9", 2)]],
        bridge_progs=[[(8, "M9", 4), (10, "9", 4)]],
        chords=dict(inst=["pad"], rhythm="pad", center=62, max_notes=4),
        mel=dict(inst=["pluck", "bell"], scale="minpent", lo=70, hi=88, density=6, grid=W_HOUSE, maxdur=4),
        counter=dict(inst=["strings"], mode="pad", lo=64, hi=82),
        duck=["BASS", "CHORDS"], mix=_mix(hat=-15.0, shaker=-21.0), tone=CLUB_TONE, lead="VOX 01 CLEAN POP LEAD"),
    "tech-house": dict(
        title="Tech house", family="house", bpm=(123, 127, 125), key="A minor", bars=128,
        feel=FULL, swing=0.53, hat_swing=0.53, kit=KIT_CLUB,
        kicks=[[0, 4, 8, 12]], clap="always", ghosts=0.0, hats=dict(verse="16h", hook="16h", roll="none", ohat=[2, 6, 10, 14]),
        perc=dict(kind="rim", steps=[3, 7, 11, 14], level=1),
        bass=dict(mode="roll", inst="hbass", lo=33, hi=45),
        progs=[[(0, "m7", 4), (0, "m7", 4)], [(0, "m7", 2), (5, "m7", 2), (0, "m7", 2), (8, "M7", 2)]],
        bridge_progs=[[(8, "M7", 4), (10, "7", 4)]],
        chords=dict(inst=["stab", "organ"], rhythm="stab", center=62, max_notes=3),
        mel=dict(inst=["pluck"], scale="minpent", lo=69, hi=84, density=5, grid=W_HOUSE, maxdur=2),
        counter=dict(inst=["bell"], mode="answer", lo=74, hi=88),
        duck=["BASS", "CHORDS", "MELODY"], mix=_mix(kick=0.0, clap=-5.0, ohat=-14.0, hat=-17.0, bass=-3.0),
        tone=CLUB_TONE, lead="VOX 01 CLEAN POP LEAD"),
}

ALIASES = {"trap": "gucci-trap", "gucci": "gucci-trap", "migos": "migos-bounce", "memphis": "memphis-hard",
           "boombap": "boom-bap", "cole": "cole-soul", "westcoast": "west-coast", "rnb": "trap-soul-rnb",
           "trapsoul": "trap-soul-rnb", "jazz": "roaring20s", "roaring": "roaring20s", "techhouse": "tech-house",
           "house": "tech-house", "drum-and-bass": "dnb"}

BANNED = ("hyper", "kpop", "k-pop", "metal", "screamo", "hardcore")


def get(name):
    n = name.lower().strip()
    if any(b in n for b in BANNED):
        raise SystemExit(f"style '{name}' is off-limits for CoPro.")
    n = ALIASES.get(n, n)
    if n not in STYLES:
        raise SystemExit(f"unknown style '{name}'. Pick one of: {', '.join(STYLES)}")
    return n, STYLES[n]
