"""Music theory helpers: keys, scales, chord qualities, voice leading. A=432 Hz."""
import re

A4 = 432.0
PC = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}
NAMES = ["C", "Db", "D", "Eb", "E", "F", "Gb", "G", "Ab", "A", "Bb", "B"]

SCALES = {
    "minor": [0, 2, 3, 5, 7, 8, 10], "harmonic": [0, 2, 3, 5, 7, 8, 11], "dorian": [0, 2, 3, 5, 7, 9, 10],
    "phrygian": [0, 1, 3, 5, 7, 8, 10], "major": [0, 2, 4, 5, 7, 9, 11], "mixolydian": [0, 2, 4, 5, 7, 9, 10],
    "minpent": [0, 3, 5, 7, 10], "majpent": [0, 2, 4, 7, 9], "blues": [0, 3, 5, 6, 7, 10],
}

QUAL = {
    "M": [0, 4, 7], "m": [0, 3, 7], "7": [0, 4, 7, 10], "M7": [0, 4, 7, 11], "m7": [0, 3, 7, 10],
    "m9": [0, 3, 7, 10, 14], "M9": [0, 4, 7, 11, 14], "9": [0, 4, 7, 10, 14], "dim": [0, 3, 6],
    "dim7": [0, 3, 6, 9], "m7b5": [0, 3, 6, 10], "6": [0, 4, 7, 9], "m6": [0, 3, 7, 9], "69": [0, 4, 7, 9, 14],
    "m11": [0, 3, 7, 10, 14, 17], "sus2": [0, 2, 7], "sus4": [0, 5, 7], "7b9": [0, 4, 7, 10, 13],
    "add9": [0, 4, 7, 14], "madd9": [0, 3, 7, 14], "mM7": [0, 3, 7, 11], "13": [0, 4, 10, 14, 21],
    "m5": [0, 7, 12], "aug": [0, 4, 8],
}


def mtof(m):
    return A4 * 2.0 ** ((m - 69) / 12.0)


def parse_key(s):
    """'C minor', 'F# min', 'Bbm', 'Eb major', 'A' -> (root_pc, 'minor'|'major', label)."""
    s = (s or "C minor").strip()
    m = re.match(r"^\s*([A-Ga-g])\s*([#b]?)\s*(.*)$", s)
    if not m:
        raise ValueError(f"bad key: {s}")
    pc = (PC[m.group(1).upper()] + (1 if m.group(2) == "#" else -1 if m.group(2) == "b" else 0)) % 12
    rest = m.group(3).strip().lower()
    mode = "minor" if rest.startswith(("m", "min")) and not rest.startswith("maj") else "major"
    if rest == "":
        mode = "major"
    return pc, mode, f"{NAMES[pc]} {mode}"


def chord_pcs(root_pc, qual):
    return [(root_pc + i) for i in QUAL[qual]]


def voice(root_pc, qual, center=62, prev=None, max_notes=4, spread=False):
    """Voice a chord near `center`, voice-leading from `prev` (list of midi notes)."""
    ivs = QUAL[qual]
    if len(ivs) > max_notes and 7 in ivs:      # drop the 5th first on extended chords
        ivs = [i for i in ivs if i != 7]
    ivs = ivs[:max_notes]
    pcs = [(root_pc + i) % 12 for i in ivs]
    cands = []
    for inv in range(len(pcs)):
        rot = pcs[inv:] + pcs[:inv]
        notes, last = [], None
        for p in rot:
            n = p + 12 * 4
            while last is not None and n <= last:
                n += 12
            notes.append(n)
            last = n
        if spread and len(notes) >= 4:     # drop-2 for open jazz voicings
            notes = sorted([notes[-2] - 12] + notes[:-2] + notes[-1:])
        mean = sum(notes) / len(notes)
        k = round((center - mean) / 12.0)
        cands.append([n + 12 * k for n in notes])
    if not prev:
        return min(cands, key=lambda c: abs(sum(c) / len(c) - center))

    def cost(c):
        a, b = sorted(c), sorted(prev)
        tot = 0
        for x in a:
            tot += min(abs(x - y) for y in b)
        return tot + 0.3 * abs(sum(c) / len(c) - center)
    return min(cands, key=cost)


def bass_note(root_pc, lo=28, hi=39):
    n = root_pc + 12 * ((lo // 12))
    while n < lo:
        n += 12
    while n > hi:
        n -= 12
    return n


def scale_notes(root_pc, scale, lo, hi):
    ivs = SCALES[scale]
    return [n for n in range(lo, hi + 1) if (n - root_pc) % 12 in ivs]


def nearest(notes, target):
    return min(notes, key=lambda n: (abs(n - target), n))
