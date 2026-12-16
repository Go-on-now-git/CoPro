"""Render a composed song to 48 kHz / 24-bit stems (A=432) + MIDI files."""
import os

import numpy as np
import soundfile as sf
from scipy.signal import butter, sosfilt

from . import instruments as I
from .compose import stable_seed

SR = 48000
DRUM_VOICES = {"kick", "snare", "ghost", "clap", "rim", "tom", "snap", "hat", "ohat", "ride", "shaker", "cowbell", "conga"}
FX_VOICES = {"riser", "impact", "crash", "revcrash", "downlifter", "vox"}
PAN = {"hat": 0.12, "ohat": 0.22, "ride": 0.3, "shaker": 0.35, "cowbell": -0.3, "conga": -0.3, "rim": -0.18,
       "snap": 0.1, "tom": -0.15, "perc": 0.0, "melody": -0.06, "counter": 0.32}
MONO_STEMS = {"KICK", "BASS"}


def db(x):
    return 10.0 ** (x / 20.0)


def vel_gain(v):
    return float(v) ** 1.5


class Kit:
    def __init__(self, st, seed):
        self.st, self.seed, self.c = st, seed, {}

    def get(self, voice, var=0, dur=None):
        key = (voice, var, dur)
        if key in self.c:
            return self.c[key]
        I.seed(stable_seed(self.seed, voice, var))
        k = self.st["kit"]
        if voice == "kick":
            x = I.kick(*k["kick"])
        elif voice == "snare":
            x = I.snare(*k["snare"])
        elif voice == "ghost":
            x = I.snare(*k["snare"][:5], lp=4500)
        elif voice == "clap":
            x = I.clap(*k["clap"])
        elif voice == "hat":
            x = I.hat(*k["hat"])
        elif voice == "ohat":
            x = I.hat(*k["ohat"])
        elif voice in ("rim", "shaker", "ride", "crash", "cowbell", "snap", "impact", "revcrash"):
            x = getattr(I, voice)()
        elif voice == "tom":
            x = I.tom(160, 90)
        elif voice == "conga":
            x = I.conga(330 if var % 2 == 0 else 250)
        elif voice == "riser":
            x = I.riser(dur or 3.0)
        elif voice == "downlifter":
            x = I.downlifter(dur or 3.0)
        elif voice == "vox":
            x = I.vox("hey")
        else:
            raise KeyError(voice)
        self.c[key] = x
        return x


class Stem:
    def __init__(self, n):
        self.L = np.zeros(n, np.float32)
        self.R = np.zeros(n, np.float32)
        self.n = n

    def put(self, x, pos, gain, pan=0.0, maxlen=None, fade_ms=12):
        if maxlen is not None and len(x) > maxlen:
            x = x[:maxlen].copy()
            k = min(len(x) // 3, int(fade_ms * SR / 1000))
            if k > 0:
                x[-k:] *= np.linspace(1, 0, k, dtype=np.float32)
        pos = int(round(pos))
        if pos < 0:
            x = x[-pos:]
            pos = 0
        e = min(self.n, pos + len(x))
        if e <= pos:
            return
        a = (pan + 1.0) * np.pi / 4.0
        seg = x[:e - pos] * gain
        self.L[pos:e] += seg * np.cos(a) * 1.4142
        self.R[pos:e] += seg * np.sin(a) * 1.4142

    def arr(self):
        return np.stack([self.L, self.R], axis=1)


def _sos(kind, f, order=2):
    if kind == "band":
        return butter(order, [f[0] / (SR / 2), f[1] / (SR / 2)], "band", output="sos")
    return butter(order, f / (SR / 2), kind, output="sos")


def tone_version(x, tone):
    if tone == "radio":
        y = sosfilt(_sos("high", 350), x, axis=0)
        return sosfilt(_sos("low", 2600, 2), y, axis=0) * 0.9
    if tone == "dark":
        return sosfilt(_sos("low", 2200, 2), x, axis=0)
    if tone == "pocket":      # carve 1-4 kHz for the vocal: band minus ~5 dB
        band = sosfilt(_sos("band", (900, 4200), 2), x, axis=0)
        return x - 0.45 * band
    return x


def apply_tones(stem_name, buf, song, st, step_n):
    tones = st.get("tone", {})
    env_by = {}
    for s in song["sections"]:
        tn = tones.get(s["kind"], {}).get(stem_name)
        if tn and tn != "none":
            env_by.setdefault(tn, []).append((int(s["start"] * 16 * step_n), int((s["start"] + s["bars"]) * 16 * step_n)))
    if not env_by:
        return buf
    out = buf.copy()
    ramp = int(0.08 * SR)
    for tn, spans in env_by.items():
        y = tone_version(buf, tn).astype(np.float32)
        w = np.zeros(len(buf), np.float32)
        for a, b in spans:
            w[a:b] = 1.0
        k = np.ones(ramp, np.float32) / ramp
        w = np.convolve(w, k, mode="same").astype(np.float32)
        out = out * (1 - w[:, None]) + y * w[:, None]
        del y
    return out


def duck_env(n, kick_pos, depth=0.45, tau=0.09):
    env = np.ones(n, np.float32)
    ks = sorted(int(p) for p in kick_pos)
    for i, p in enumerate(ks):
        e = ks[i + 1] if i + 1 < len(ks) else min(n, p + SR)
        if p >= n:
            break
        tt = np.arange(e - p) / SR
        att = np.minimum(1.0, tt / 0.003)
        env[p:e] = np.minimum(env[p:e], 1 - depth * att * np.exp(-tt / tau))
    return env


def echo(buf, step_s, fb=0.45, reps=5, steps=3.0):
    d = int(round(steps * step_s * SR))
    out = np.zeros_like(buf)
    src = sosfilt(_sos("band", (350, 2800), 1), buf, axis=0).astype(np.float32)
    g = 1.0
    for r in range(1, reps + 1):
        g *= fb
        sh = d * r
        if sh >= len(buf):
            break
        if r % 2:   # ping-pong
            out[sh:, 0] += src[:-sh, 1] * g
            out[sh:, 1] += src[:-sh, 0] * g
        else:
            out[sh:] += src[:-sh] * g
    return out


def section_trim(song, st, n, step_n):
    """Gain ride per section: verses sit st['verse_trim_db'] (default -2 dB) under the hooks, 80 ms ramps."""
    g = np.ones(n, np.float32)
    vt = 10 ** (st.get("verse_trim_db", -2.0) / 20)
    for sec in song["sections"]:
        if sec["kind"] != "Verse":
            continue
        a = int(sec["start"] * 16 * step_n)
        b = min(n, int((sec["start"] + sec["bars"]) * 16 * step_n))
        g[a:b] = vt
    k = int(0.08 * SR)
    ramp = np.ones(k, np.float32) / k
    return np.convolve(g, ramp, mode="same").astype(np.float32)


def render(song, st, out_dir, seed, sp=None):
    """Render every part; writes float WAVs to out_dir/_raw. Returns (stem file map, n_samples)."""
    bpm = song["bpm"]
    step_s = 60.0 / bpm / 4.0
    step_n = step_s * SR
    n = int(song["bars"] * 16 * step_n + 2.5 * SR)
    kit = sp if sp is not None else Kit(st, seed)
    mix = st["mix"]
    raw = os.path.join(out_dir, "_raw")
    os.makedirs(raw, exist_ok=True)
    parts = song["parts"]
    kick_pos = [e[6] * step_n for e in parts["KICK"]]
    files = {}
    total = np.zeros((n, 2), np.float32)
    trim = section_trim(song, st, n, step_n)
    stem_names = list(parts.keys())
    for name in stem_names:
        evs = parts[name]
        if not evs:
            continue
        S = Stem(n)
        E = Stem(n) if st.get("echo") else None
        inst_name = song["instruments"].get(name)
        cache = {}
        loop_buf = sp.loop_buf(name, evs, n, step_n) if (sp is not None and name in sp.loop_parts) else None
        for i, e in enumerate(evs if loop_buf is None else []):
            t, d, note, v, voice, g, tp = e
            pos = tp * step_n
            if voice in DRUM_VOICES or voice in FX_VOICES:
                var = i % 3 if voice in ("hat", "conga") else 0
                dur = round(d * step_s, 2) if voice in ("riser", "downlifter") else None
                x = kit.get(voice, var, dur)
                gain = db(mix.get(voice, -12)) * vel_gain(v)
                if voice == "revcrash":
                    pos = pos + d * step_n - len(x)
                if voice == "riser":
                    pos = pos + d * step_n - len(x)
                maxlen = int(d * step_n * 1.05) if voice in ("ohat",) else None
                S.put(x, pos, gain, PAN.get(voice, 0.0), maxlen)
                if E is not None and voice in st["echo"] and int(t // 16) % 2 == 1:
                    E.put(x, pos, gain * 0.5, PAN.get(voice, 0.0), maxlen)
                continue
            # tonal
            secs = d * step_s
            if name == "BASS" and sp is not None:
                q = round(max(0.12, secs), 2)
                key = (note, g, q)
                if key not in cache:
                    cache[key] = sp.bass(note, max(q, 0.5), g)
                S.put(cache[key], pos, db(mix["bass"] + 2.0) * vel_gain(v), 0.0, maxlen=int((secs + 0.03) * SR), fade_ms=25)   # +2 dB: clean sub layer needs the weight
                continue
            if name == "BASS":
                fn = I.BASS[inst_name]
                q = round(max(0.12, secs), 2)
                key = (note, g, q)
                if key not in cache:
                    if inst_name == "808":
                        bp = st["bass"]
                        cache[key] = fn(note, max(q, 0.5), g, bp.get("drive", 1.6), bp.get("harm", 0.3))
                    elif inst_name in I.GLIDES:
                        cache[key] = fn(note, q, g)
                    else:
                        cache[key] = fn(note, q)
                x = cache[key]
                S.put(x, pos, db(mix["bass"]) * vel_gain(v), 0.0, maxlen=int((secs + 0.03) * SR), fade_ms=25)
                continue
            fn = I.MELODIC[inst_name]
            q = round(max(0.1, secs), 2)
            key = (note, q)
            if key not in cache:
                cache[key] = fn(note, q)
            x = cache[key]
            if name == "CHORDS":
                nch = 4 if st["chords"].get("max_notes", 4) >= 4 else 3
                gain = db(mix["chords"]) * vel_gain(v) / np.sqrt(nch)
                pan = ((note % 7) / 6.0 - 0.5) * 0.6
                tail = 0.35 if inst_name in ("pad", "strings", "rhodes", "piano", "organ") else 0.12
            elif name == "MELODY":
                gain, pan, tail = db(mix["melody"]) * vel_gain(v), PAN["melody"], 0.3
            else:
                gain, pan, tail = db(mix["counter"]) * vel_gain(v), PAN["counter"] * (1 if (i // 2) % 2 == 0 else -1), 0.3
                if st["counter"]["mode"] == "pad":
                    gain /= 1.6
            ml = int((secs + tail) * SR)
            S.put(x, pos, gain, pan, maxlen=ml, fade_ms=60 if tail > 0.2 else 15)
            if E is not None and name.lower() in st["echo"] and int(t // 16) % 4 == 3:
                E.put(x, pos, gain * 0.6, pan, maxlen=ml)
        buf = S.arr() if loop_buf is None else loop_buf
        del S
        if E is not None:
            buf += echo(E.arr(), step_s)
            del E
        if name in st.get("duck", []):
            buf *= duck_env(n, kick_pos)[:, None]
        buf = apply_tones(name, buf, song, st, step_n).astype(np.float32)
        if name != "FX":
            buf *= trim[:, None]       # ride the verses down so hooks lift
        if name in ("BASS", "KICK"):     # keep the low end mono and clean below 30 Hz
            m = buf.mean(axis=1)
            m = sosfilt(_sos("high", 28, 2), m).astype(np.float32)
            buf = np.stack([m, m], axis=1)
        stem = "808" if (name == "BASS" and song["instruments"]["BASS"] == "808") else name
        p = os.path.join(raw, f"{stem}.wav")
        sf.write(p, buf, SR, subtype="FLOAT")
        files[stem] = p
        total += buf
        del buf
    if st.get("vinyl"):
        I.seed(seed + 99)
        v = I.vinyl(6.0)
        reps = int(np.ceil(n / len(v)))
        vb = np.tile(v, reps)[:n] * db(mix["vinyl"])
        vb = np.stack([vb, np.roll(vb, 2400)], axis=1).astype(np.float32)
        p = os.path.join(raw, "VINYL.wav")
        sf.write(p, vb, SR, subtype="FLOAT")
        files["VINYL"] = p
        total += vb
    rms = float(np.sqrt(np.mean(total.astype(np.float64) ** 2)))
    peak = float(np.max(np.abs(total)))
    gain = min(db(-16.5) / max(rms, 1e-9), db(-4.5) / max(peak, 1e-9))   # headroom for bus glue + master chain
    return files, n, gain, 20 * np.log10(max(rms, 1e-9)), 20 * np.log10(max(peak, 1e-9))


def finalize_stems(files, gain, audio_dir, version):
    """Scale float stems by the common gain and write 24-bit files into the session."""
    out = {}
    os.makedirs(audio_dir, exist_ok=True)
    for stem, p in files.items():
        x, _ = sf.read(p, dtype="float32")
        x *= gain
        mono = stem in ("KICK", "808", "BASS")
        fn = f"{stem.replace(' ', '_')}_v{version}.wav"
        sf.write(os.path.join(audio_dir, fn), x[:, 0] if mono else x, SR, subtype="PCM_24")
        out[stem] = dict(file=fn, mono=mono, frames=len(x))
        del x
    return out


# ------------------------------------------------------------------ MIDI
DRUM_PARTS = {"KICK", "DRUMS", "HATS", "PERC", "FX"}


def write_midi(song, midi_dir):
    from .instruments import B
    os.makedirs(midi_dir, exist_ok=True)
    tracks = []
    for ch, (name, evs) in enumerate(song["parts"].items()):
        if not evs:
            continue
        if all(e[4] == "loop" for e in evs):     # audio loop part: its own .mid (if any) is copied instead
            continue
        mev = [(max(0, int(round(e[6] * 120))), max(10, int(round(e[1] * 120))), int(e[2]), max(1, min(127, int(e[3] * 127)))) for e in evs]
        chan = 9 if name in DRUM_PARTS else min(15, [0, 1, 2, 3, 4, 5][ch % 6] if ch < 9 else ch)
        if name not in DRUM_PARTS:
            chan = {"BASS": 1, "CHORDS": 2, "MELODY": 3, "COUNTER": 4}.get(name, 5)
        trk = B.midi_track(mev, name, channel=chan)
        B.midi_file(os.path.join(midi_dir, f"{name}.mid"), song["bpm"], [trk])
        tracks.append(trk)
    B.midi_file(os.path.join(midi_dir, "ALL.mid"), song["bpm"], tracks)
