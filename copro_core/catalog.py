"""CoPro v2 sample catalog: walk the real sample packs into ~/Studio/CoPro/samples.db (SQLite).

One file at a time (8 GB laptop). Incremental: files whose size+mtime are unchanged are skipped.
Per file: pack, type, part (stem/loop role), group (loop id), BPM, key (filename first, else light
chroma/Krumhansl detection for melodic loops), duration, peak, RMS, stereo correlation, spectral
centroid, clipped-sample runs, f0 (808/bass one-shots). Flags: corr<0.5 -> 'phase', clip -> 'clip'.
Banned content (hyperpop / hyper- / k-pop / metal / hardcore / screamo) is never indexed.
"""
import os
import re
import sqlite3
import time

import numpy as np
import soundfile as sf

DB = os.path.expanduser("~/Studio/CoPro/samples.db")
HOME = os.path.expanduser("~")
SOURCES = [  # (root, priority 1=best)
    (f"{HOME}/Samples/Cymatics", 1),
    (f"{HOME}/Samples/Phone-Packs", 1),
    (f"{HOME}/Samples/Gstompsound", 1),
    (f"{HOME}/Samples/Drive-Pulls", 1),
    (f"{HOME}/Samples/MIDI", 3),
    (f"{HOME}/Samples/Fra", 3),
    (f"{HOME}/Studio/BeatLab/Kits", 9),
]
SKIP_DIRS = ("Zoom_H6",)                    # his own recordings: never sample them
BANNED = re.compile(r"hyper|k-?pop|\bmetal\b|metalcore|hardcore|screamo", re.I)
AGENT_MADE = re.compile(r"NSAI_|/Fra/|BeatLab/Kits", re.I)   # agent-synthesized packs: low priority
MAX_ANALYZE_S = 45

NOTE = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}
NAMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
KS_MAJ = np.array([6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88])
KS_MIN = np.array([6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17])

SCHEMA = """
CREATE TABLE IF NOT EXISTS samples(
  path TEXT PRIMARY KEY, pack TEXT, source TEXT, prio INT, type TEXT, part TEXT, grp TEXT,
  bpm REAL, key TEXT, key_src TEXT, dur REAL, sr INT, ch INT, peak_db REAL, rms_db REAL, corr REAL,
  corr_low REAL, centroid REAL, clips INT, f0 REAL, flags TEXT, size INT, mtime REAL, indexed REAL);
CREATE INDEX IF NOT EXISTS i_type ON samples(type);
CREATE INDEX IF NOT EXISTS i_grp ON samples(grp);
"""


# ------------------------------------------------------------------ names
def pack_of(path, root):
    rel = os.path.relpath(path, root).split(os.sep)
    src = os.path.basename(root)
    if src in ("Gstompsound", "Fra"):
        return src if src == "Fra" else ("Gstompsound PT" if os.path.basename(path).startswith("PT_") else
                                         "Gstompsound CFT" if os.path.basename(path).startswith("CFT_") else src)
    if src == "Kits":
        return "BeatLab Kits (synth)"
    p = rel[0] if len(rel) > 1 else src
    if p.lower() == "function loops" and len(rel) > 2:
        p = rel[1]
    p = re.sub(r"^Cymatics-", "Cymatics ", p)
    p = p.replace("FunctionLoops-", "Function Loops ").replace("Function_Loops_-_", "Function Loops ").replace("_", " ")
    return p.strip()


def parse_bpm(s):
    m = re.search(r"(?<!\d)(\d{2,3})\s*_?BPM", s, re.I) or re.search(r"_(\d{2,3})_", s)
    if m and 50 <= int(m.group(1)) <= 200:
        return float(m.group(1))
    return None


def _key(root, acc, q):
    pc = (NOTE[root.upper()] + (1 if acc == "#" else -1 if acc == "b" else 0)) % 12
    q = (q or "").lower()
    mode = "minor" if q.startswith("m") and not q.startswith("maj") else ("major" if q.startswith("maj") else "")
    return f"{NAMES[pc]} {mode}".strip()


def parse_key(name):
    s = os.path.splitext(name)[0]
    m = re.search(r"BPM[\s_-]*([A-G])\s*([#b]?)\s*(Min|Maj|minor|major|m)?\b", s, re.I)
    if m and m.group(1).isupper():
        return _key(m.group(1), m.group(2), m.group(3))
    m = re.search(r"\(([A-G])([#b]?)\s*(min|maj|m)?\)", s)            # Phalanx "808 Name (C)"
    if m:
        return _key(*m.groups())
    m = re.search(r"[ _-]([A-G])([#b]?)(m|min|maj|Min|Maj)?$", s)        # CFT_..._A#m / Loop 44_F#
    if m:
        return _key(*m.groups())
    m = re.match(r"PT_\s*([A-G])([#b]?)\s", s)                           # PT_A JAZZ CHORD
    if m:
        return _key(m.group(1), m.group(2), "")
    return None


STEM_DRUM = {"kick": "kick", "snare": "snare", "clap": "clap", "rim": "rim", "hihat": "hat", "hi hat": "hat",
             "hat": "hat", "open hat": "ohat", "open hihat": "ohat", "cymbal": "ohat", "perc": "perc",
             "percussion": "perc", "shaker": "perc", "tom": "perc", "ride": "ohat", "crash": "fx", "808": "808"}


def classify(path):
    """-> (type, part, grp)"""
    p = path.lower()
    name = os.path.splitext(os.path.basename(path))[0]
    n = name.lower()
    parent = os.path.basename(os.path.dirname(path))
    if p.endswith(".mid") or p.endswith(".midi"):
        grp = loop_grp(parent) if "loop stems" in p else loop_grp(name)
        return "midi", ("808" if "808" in n else "drums" if "drum" in n else "melody"), grp
    in_stems = "loop stems" in p or "/stems/" in p
    drumish = ("loop" in n and re.search(r"perc|drum|hat|shaker|top|groove|beat", n) is not None) or "drum loop" in p or "drum_loop" in p or "drum loops" in p or "_drum_" in n or "percussion loop" in p \
              or "fl_ihp" in n or "/drum loop kits/" in p
    if in_stems:
        if parent.lower() == "stems":                    # Ghosthack: Kit X 124BPM/Stems/...
            parent = os.path.basename(os.path.dirname(os.path.dirname(path)))
        grp = loop_grp(parent)
        base = loop_grp(name)
        role = base[len(grp):].strip(" -_") if base.startswith(grp) else ""
        if not role:
            role = re.split(r"bpm", n)[-1].strip(" -_")
            role = re.sub(r"^[a-g][#b]?\s*(min|maj)\s*", "", role).strip()
        role = role or "full"
        if drumish:
            r = re.sub(r"\s*\d+$", "", role)
            return "stem", "drum:" + STEM_DRUM.get(r, "perc"), grp
        return "stem", role, grp
    if drumish and ("loop" in p) and "one-shot" not in p and "one shot" not in p and "_shots" not in p:
        return "drum loop", "full", loop_grp(name)
    if re.search(r"open[ _-]?hi[ _-]?hat|open[ _-]?hat|openhat|ohat|hat_open|open hihat", n):
        return "hat open", "", ""
    if "808" in n or "/808s" in p or "808 & bass" in p and "808" in n:
        if "snare" in n:
            return "snare", "", ""
        return "808", "", ""
    if re.search(r"\bbass\b|_bass|bassline|sub_?bass", n) and parse_bpm(name) is None:
        return "bass", "", ""
    for k, t in (("kick", "kick"), ("snare", "snare"), ("clap", "clap"), ("snap", "clap"), ("rim", "perc"),
                 ("closedhat", "hat closed"), ("closed hi hat", "hat closed"), ("hat_closed", "hat closed"),
                 ("hihat", "hat closed"), ("hi hat", "hat closed"), ("hat", "hat closed"),
                 ("shaker", "perc"), ("perc", "perc"), ("cowbell", "perc"), ("wood", "perc"), ("tamb", "perc"),
                 ("conga", "perc"), ("bongo", "perc"), ("tom", "perc"), ("foley", "perc"), ("click", "perc"),
                 ("ride", "hat open"), ("crash", "fx"), ("cymbal", "fx"), ("riser", "fx"), ("sweep", "fx"),
                 ("impact", "fx"), ("fx", "fx"), ("record", "fx"), ("spin", "fx"), ("vinyl", "fx")):
        if k in n:
            if k == "rim" and "prim" in n:
                continue
            return t, "", ""
    if "/drum kit/" in p:
        for d, t in (("/kicks/", "kick"), ("/snares/", "snare"), ("/claps/", "clap"), ("/hihats/", "hat closed"),
                     ("/open hats/", "hat open"), ("/percussion/", "perc"), ("/rims/", "perc")):
            if d in p:
                return t, "", ""
    if parse_bpm(name) is not None:
        return "melody loop", "full", loop_grp(name)
    return "one-shot", "", ""


def loop_grp(s):
    s = os.path.splitext(s)[0]
    s = re.sub(r"^cymatics\s*-\s*", "", s, flags=re.I)
    return re.sub(r"\s+", " ", s).strip().lower()


# ------------------------------------------------------------------ analysis
def _db(x):
    return float(20 * np.log10(max(float(x), 1e-9)))


def detect_key(m, sr):
    n = 1 << 14
    if len(m) < n:
        return None
    hop = n // 2
    fr = np.fft.rfftfreq(n, 1 / sr)
    sel = (fr > 55) & (fr < 2000)
    pcs = (np.round(12 * np.log2(fr[sel] / 440.0)) + 9) % 12
    chroma = np.zeros(12)
    w = np.hanning(n)
    for i in range(0, len(m) - n, hop * 2):
        s = np.abs(np.fft.rfft(m[i:i + n] * w))[sel]
        np.add.at(chroma, pcs.astype(int), s)
    if chroma.sum() <= 0:
        return None
    best, bk = -2, None
    for r in range(12):
        for prof, mode in ((KS_MAJ, "major"), (KS_MIN, "minor")):
            c = np.corrcoef(np.roll(prof, r), chroma)[0, 1]
            if c > best:
                best, bk = c, f"{NAMES[r]} {mode}"
    return bk if best > 0.55 else None


def detect_f0(m, sr):
    """808/bass fundamental from the sustain (0.08..0.6 s) by autocorrelation, 25..250 Hz."""
    a, b = int(0.08 * sr), int(0.6 * sr)
    x = m[a:b]
    if len(x) < sr // 8:
        x = m[: int(0.4 * sr)]
    if len(x) < 2048:
        return None
    x = x - x.mean()
    ac = np.fft.irfft(np.abs(np.fft.rfft(x, 2 * len(x))) ** 2)[: len(x)]
    lo, hi = int(sr / 250), int(sr / 25)
    if hi >= len(ac):
        return None
    k = lo + int(np.argmax(ac[lo:hi]))
    if ac[k] < 0.3 * ac[0]:
        return None
    # parabolic refine
    if 1 <= k < len(ac) - 1:
        y0, y1, y2 = ac[k - 1], ac[k], ac[k + 1]
        den = y0 - 2 * y1 + y2
        if abs(den) > 1e-12:
            dlt = 0.5 * (y0 - y2) / den
            if abs(dlt) < 1:
                k = k + dlt
    return float(sr / k)


def analyze(path, typ):
    info = sf.info(path)
    fr = min(info.frames, int(MAX_ANALYZE_S * info.samplerate))
    x, sr = sf.read(path, frames=fr, dtype="float32", always_2d=True)
    m = x.mean(axis=1)
    peak = float(np.max(np.abs(x))) if len(x) else 0.0
    rms = float(np.sqrt(np.mean(x.astype(np.float64) ** 2))) if len(x) else 0.0
    hot = np.abs(x).max(axis=1) >= 0.9995
    clips = 0
    if hot.any():   # runs of >= 3 consecutive full-scale samples
        d = np.diff(np.concatenate([[0], hot.astype(np.int8), [0]]))
        st, en = np.where(d == 1)[0], np.where(d == -1)[0]
        clips = int(np.sum((en - st) >= 3))
    corr = corr_low = 1.0
    if x.shape[1] >= 2 and rms > 1e-5:
        L, R = x[:, 0].astype(np.float64), x[:, 1].astype(np.float64)
        if np.std(L) > 0 and np.std(R) > 0:
            corr = float(np.corrcoef(L, R)[0, 1])
            from scipy.signal import butter, sosfilt
            sos = butter(4, 250 / (sr / 2), "low", output="sos")
            l2, r2 = sosfilt(sos, L), sosfilt(sos, R)
            if np.std(l2) > 1e-7 and np.std(r2) > 1e-7:
                corr_low = float(np.corrcoef(l2, r2)[0, 1])
    n = min(len(m), 1 << 16)
    cen = 0.0
    if n > 256:
        seg = m[:n] * np.hanning(n)
        s = np.abs(np.fft.rfft(seg))
        f = np.fft.rfftfreq(n, 1 / sr)
        cen = float((s * f).sum() / max(s.sum(), 1e-12))
    f0 = detect_f0(m, sr) if typ in ("808", "bass") else None
    key = detect_key(m, sr) if typ in ("melody loop",) else None
    return dict(dur=info.frames / info.samplerate, sr=info.samplerate, ch=info.channels, peak_db=_db(peak),
                rms_db=_db(rms), corr=round(corr, 4), corr_low=round(corr_low, 4), centroid=round(cen, 1),
                clips=clips, f0=f0, det_key=key)


def walk():
    seen = set()
    for root, prio in SOURCES:
        if not os.path.isdir(root):
            continue
        for d, dirs, files in os.walk(root):
            dirs[:] = sorted(x for x in dirs if x not in SKIP_DIRS and not BANNED.search(x) and not x.startswith("__MACOSX"))
            for f in sorted(files):
                if not f.lower().endswith((".wav", ".mid", ".midi", ".aif", ".aiff", ".flac")) or f.startswith("._"):
                    continue
                p = os.path.join(d, f)
                if BANNED.search(p):
                    continue
                try:
                    sz = os.path.getsize(p)
                except OSError:
                    continue
                k = (f.lower(), sz)          # same pack copied twice (zip + phone folder): index once
                if k in seen:
                    continue
                seen.add(k)
                yield p, root, prio


def index(log=print, limit=None):
    os.makedirs(os.path.dirname(DB), exist_ok=True)
    con = sqlite3.connect(DB)
    con.executescript(SCHEMA)
    have = {r[0]: (r[1], r[2]) for r in con.execute("SELECT path,size,mtime FROM samples")}
    t0, new, skipped, bad = time.time(), 0, 0, 0
    live = set()
    for i, (p, root, prio) in enumerate(walk()):
        live.add(p)
        st = os.stat(p)
        if have.get(p) == (st.st_size, st.st_mtime):
            skipped += 1
            continue
        typ, part, grp = classify(p)
        name = os.path.basename(p)
        rec = dict(path=p, pack=pack_of(p, root), source=os.path.basename(root), prio=prio + (2 if AGENT_MADE.search(p) else 0),
                   type=typ, part=part, grp=grp, bpm=parse_bpm(name) or (parse_bpm(os.path.basename(os.path.dirname(p))) if typ in ("stem", "midi", "drum loop") else None),
                   key=parse_key(name) or (parse_key(os.path.basename(os.path.dirname(p))) if typ in ("stem", "midi") else None),
                   key_src="filename", size=st.st_size, mtime=st.st_mtime, indexed=time.time(), flags="")
        if rec["key"] is None:
            rec["key_src"] = ""
        if typ != "midi":
            try:
                a = analyze(p, typ)
            except Exception as e:      # unreadable file: record and move on
                bad += 1
                rec.update(flags=f"unreadable:{type(e).__name__}")
                a = {}
            dk = a.pop("det_key", None)
            if rec["key"] is None and dk:
                rec["key"], rec["key_src"] = dk, "detected"
            rec.update(a)
            fl = [rec["flags"]] if rec["flags"] else []
            if a.get("corr", 1) < 0.5:
                fl.append("phase")
            if a.get("clips", 0) > 0:
                fl.append("clip")
            rec["flags"] = ",".join(fl)
        cols = ",".join(rec)
        con.execute(f"INSERT OR REPLACE INTO samples({cols}) VALUES({','.join('?' * len(rec))})", list(rec.values()))
        new += 1
        if new % 200 == 0:
            con.commit()
            log(f"indexed {new} new ({skipped} unchanged) ... {time.time() - t0:.0f}s")
        if limit and new >= limit:
            break
    gone = [p for p in have if p not in live] if not limit else []
    for p in gone:
        con.execute("DELETE FROM samples WHERE path=?", (p,))
    con.commit()
    summary = con.execute("SELECT type, COUNT(*) FROM samples GROUP BY type ORDER BY 2 DESC").fetchall()
    packs = con.execute("SELECT pack, COUNT(*) FROM samples GROUP BY pack ORDER BY 2 DESC").fetchall()
    flagged = con.execute("SELECT COUNT(*) FROM samples WHERE flags!=''").fetchone()[0]
    con.close()
    return dict(new=new, unchanged=skipped, removed=len(gone), unreadable=bad, flagged=flagged,
                types=summary, packs=packs, seconds=round(time.time() - t0, 1))


def connect():
    con = sqlite3.connect(DB)
    con.row_factory = sqlite3.Row
    return con
