#!/usr/bin/env python3
"""BeatLab synth + sequencer helpers (numpy only).

Reuses the drum / bass voices from the Koala kit builder and adds the melodic
instruments (pads, stabs, supersaws) plus a tiny sequencer and MIDI writer.
"""
import struct
import os
import sys

import numpy as np
from scipy.signal import butter, resample_poly, sosfilt

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import build_koala_kit as K  # noqa: E402

SR = 48000          # render rate for loops
KSR = K.SR          # 44100: native rate of kit voices


def seed(n):
    K.RNG = np.random.default_rng(n)
    return K.RNG


A4 = 432.0   # BeatLab is tuned A=432 to match the user's 432 Hz workflow (fat1 tuning=432)


def mtof(m):
    return A4 * 2.0 ** ((m - 69) / 12.0)


def to48(x):
    x = np.asarray(x, dtype=np.float64)
    return resample_poly(x, 160, 147, axis=0)


def _lp(x, f, order=2):
    f = min(max(f, 20.0), SR * 0.45)
    return sosfilt(butter(order, f / (SR / 2.0), "low", output="sos"), x)


def _lps(x, f_hi, f_lo, env, order=2):
    return env * _lp(x, f_hi, order) + (1.0 - env) * _lp(x, f_lo, order)


def _t(d):
    return np.arange(int(SR * d)) / SR


def _fade(x, ms=4.0):
    n = int(SR * ms / 1000)
    if len(x) > 2 * n:
        x[:n] *= np.linspace(0, 1, n)
        x[-n:] *= np.linspace(1, 0, n)
    return x


def _saw(f, t, ph=0.0):
    return 2.0 * ((f * t + ph) % 1.0) - 1.0


# --------------------------------------------------------------- instruments (48 kHz, mono)
def inst_pad(m, dur=2.0):
    """Warm detuned saw pad (slow attack)."""
    t = _t(dur)
    y = np.zeros(len(t))
    for d in (-9, -3, 3, 9):
        y += _saw(mtof(m) * 2 ** (d / 1200.0), t, np.random.default_rng(int(m * 7 + d + 100)).random())
    y = _lps(y / 4.0, 3100, 900, np.exp(-t / 0.9))
    a = np.minimum(1.0, t / 0.08) * np.exp(-np.maximum(0, t - dur * 0.7) / 0.12)
    return _fade(y * a * 0.6)


def inst_stab(m, dur=0.5):
    """Rage / hyper-trap detuned stab: loud saw stack with a fast filter drop."""
    t = _t(dur)
    y = np.zeros(len(t))
    for d in (-18, -8, 0, 8, 18):
        y += _saw(mtof(m) * 2 ** (d / 1200.0), t, np.random.default_rng(int(m * 3 + d + 50)).random())
    y /= 5.0
    y = _lps(y, 6100, 600, np.exp(-t / 0.07))
    y = np.tanh(y * 2.2)
    return _fade(y * np.exp(-t / 0.18) * 0.7, 3)


def inst_super(m, dur=0.6):
    """Hyperpop supersaw lead with octave shimmer."""
    t = _t(dur)
    y = np.zeros(len(t))
    for d in (-24, -12, -5, 0, 5, 12, 24):
        y += _saw(mtof(m) * 2 ** (d / 1200.0), t, np.random.default_rng(int(m * 5 + d + 9)).random())
    y += 0.4 * _saw(mtof(m + 12), t)
    y /= 6.0
    y = _lps(y, 10500, 3500, np.exp(-t / 0.2))
    y = np.tanh(y * 1.6)
    return _fade(y * np.minimum(1, t / 0.004) * np.exp(-np.maximum(0, t - dur * 0.55) / 0.08) * 0.65, 3)


def inst_pluck(m, dur=0.9):
    return to48(K.pluck(mtof(m), dur, 0.996))


def inst_bell(m, dur=1.8):
    return to48(K.bell(mtof(m), dur))


def inst_rhodes(m, dur=2.0):
    return to48(K.rhodes(mtof(m), dur))


def inst_keys(m, dur=1.2):
    """Dark piano-ish: FM pluck for drill."""
    t = _t(dur)
    f = mtof(m)
    mod = np.sin(2 * np.pi * f * 2.0 * t) * np.exp(-t / 0.10) * 1.8
    y = np.sin(2 * np.pi * f * t + mod) * np.exp(-t / 0.55)
    y += 0.3 * np.sin(2 * np.pi * f * 3.0 * t) * np.exp(-t / 0.12)
    return _fade(y * 0.7)


def inst_808(m, dur=1.6, glide_from=None, drive=1.6, harm=0.3):
    f = mtof(m)
    if glide_from is None:
        s = K.bass808(f, dur, drive, 0.0, 0.035, harm)
    else:
        g = mtof(glide_from) / f - 1.0
        s = K.bass808(f, dur, drive, g, 0.10, harm)
    return to48(s)


def inst_cow(m, dur=0.35):
    t = _t(dur)
    f = mtof(m)
    y = np.sign(np.sin(2 * np.pi * f * t)) + np.sign(np.sin(2 * np.pi * f * 1.483 * t))
    from scipy.signal import butter as _b
    y = sosfilt(_b(2, [max(60.0, f * 0.8) / (SR / 2), min(SR * 0.45, f * 5) / (SR / 2)], "band", output="sos"), y)
    return _fade(y * np.exp(-t / 0.09) * 0.5, 2)


INSTR = {"cow": inst_cow, "pad": inst_pad, "stab": inst_stab, "super": inst_super, "pluck": inst_pluck,
         "bell": inst_bell, "rhodes": inst_rhodes, "keys": inst_keys}


# --------------------------------------------------------------- sequencer
class Mix:
    def __init__(self, n):
        self.L = np.zeros(n)
        self.R = np.zeros(n)
        self.n = n

    def put(self, x, pos, gain=1.0, pan=0.0, maxlen=None, wrap=True):
        x = np.asarray(x, dtype=np.float64)
        if x.ndim == 2:
            x = x.mean(axis=1)
        if maxlen is not None and len(x) > maxlen:
            x = x[:maxlen].copy()
            k = min(len(x) // 4, int(0.012 * SR))
            if k:
                x[-k:] *= np.linspace(1, 0, k)
        pos = int(round(pos)) % self.n
        a = (pan + 1.0) * np.pi / 4.0
        cl, cr = np.cos(a) * gain, np.sin(a) * gain
        i = 0
        while i < len(x):
            e = min(self.n - pos, len(x) - i)
            self.L[pos:pos + e] += x[i:i + e] * cl
            self.R[pos:pos + e] += x[i:i + e] * cr
            i += e
            pos = 0
            if not wrap:
                break

    def stereo(self):
        return np.stack([self.L, self.R], axis=1)


def finish(y, peak_db=-1.5, soft=True):
    y = np.nan_to_num(y)
    if soft:
        y = np.tanh(y * 0.9) / np.tanh(0.9)
    p = np.max(np.abs(y))
    if p > 1e-9:
        y = y * (10 ** (peak_db / 20.0)) / p
    return y


# --------------------------------------------------------------- MIDI writer
def _vlq(n):
    out = [n & 0x7F]
    n >>= 7
    while n:
        out.append((n & 0x7F) | 0x80)
        n >>= 7
    return bytes(reversed(out))


def midi_track(events, name, channel=0, program=None):
    """events: list of (start_tick, dur_tick, note, vel)."""
    ev = []
    for s, d, n, v in events:
        ev.append((s, 1, n, v))
        ev.append((s + max(1, d), 0, n, 0))
    ev.sort(key=lambda e: (e[0], e[1]))
    data = bytearray()
    nm = name.encode()
    data += b"\x00\xff\x03" + _vlq(len(nm)) + nm
    if program is not None:
        data += b"\x00" + bytes([0xC0 | channel, program])
    last = 0
    for tick, on, n, v in ev:
        data += _vlq(tick - last)
        data += bytes([(0x90 if on else 0x80) | channel, n, v])
        last = tick
    data += b"\x00\xff\x2f\x00"
    return b"MTrk" + struct.pack(">I", len(data)) + bytes(data)


def midi_file(path, bpm, tracks, ppq=480):
    tempo = int(60_000_000 / bpm)
    head = bytearray()
    head += b"\x00\xff\x51\x03" + tempo.to_bytes(3, "big")
    head += b"\x00\xff\x58\x04\x04\x02\x18\x08"
    ctl = b"MTrk" + struct.pack(">I", len(head) + 4) + bytes(head) + b"\x00\xff\x2f\x00"
    body = b"MThd" + struct.pack(">IHHH", 6, 1, len(tracks) + 1, ppq) + ctl + b"".join(tracks)
    open(path, "wb").write(body)
