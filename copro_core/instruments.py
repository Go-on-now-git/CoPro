"""CoPro instruments: drum voices (BeatLab/Koala synthesis) + melodic voices, all tuned A=432 Hz.

Every function returns a mono float32 array at 48 kHz, peak-normalised to 1.0.
"""
import sys

import numpy as np
from scipy.signal import butter, resample_poly, sosfilt

import os
_BL = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "beatlab")
sys.path.insert(0, _BL)
import bl_synth as B   # noqa: E402  (BeatLab synth: pad, stab, rhodes, bell, 808, midi writer)

K = B.K
SR = 48000
from .theory import mtof   # noqa: E402

assert abs(B.A4 - 432.0) < 1e-9


def seed(n):
    K.RNG = np.random.default_rng(int(n) & 0xFFFFFFFF)


def _n(x):
    x = np.nan_to_num(np.asarray(x, dtype=np.float64))
    if x.ndim == 2:
        x = x.mean(axis=1)
    p = np.max(np.abs(x)) if len(x) else 0
    return (x / p if p > 1e-12 else x).astype(np.float32)


def _48(x):
    return resample_poly(np.asarray(x, dtype=np.float64), 160, 147, axis=0)


def _t(d):
    return np.arange(max(1, int(SR * d))) / SR


def _f(x, f, kind="low", order=2):
    f = min(max(f, 20.0), SR * 0.45)
    return sosfilt(butter(order, f / (SR / 2.0), kind, output="sos"), x)


def _bp(x, lo, hi, order=2):
    return sosfilt(butter(order, [max(lo, 20) / (SR / 2), min(hi, SR * 0.45) / (SR / 2)], "band", output="sos"), x)


def _env(t, a, dur, rel=0.08):
    e = np.minimum(1.0, t / max(a, 1e-4))
    tail = np.clip((dur - t) / rel, 0.0, 1.0)
    return e * tail


def _fade(x, ms=3.0):
    n = int(SR * ms / 1000)
    if len(x) > 2 * n and n > 0:
        x[:n] *= np.linspace(0, 1, n)
        x[-n:] *= np.linspace(1, 0, n)
    return x


def _saw(f, t, ph=0.0):
    return 2.0 * ((f * t + ph) % 1.0) - 1.0


def _vib(t, rate=5.2, depth=0.004, delay=0.18):
    ramp = np.clip((t - delay) / 0.3, 0, 1)
    return 1.0 + depth * ramp * np.sin(2 * np.pi * rate * t)


def _osc_phase(freq_arr):
    return np.cumsum(freq_arr) / SR


# ------------------------------------------------------------------ drums (Koala voices @44.1k -> 48k)
def kick(f0=150, f1=46, ptau=0.045, atau=0.34, click=0.6, drive=1.0, lp=None):
    y = _48(K.kick(f0, f1, ptau, atau, click, drive))
    if lp:
        y = _f(y, lp, "low", 2)
    return _n(y)


def snare(body=185, btau=0.12, ntau=0.2, bright=1.0, fat=0.0, lp=None):
    y = _48(K.snare(body, btau, ntau, bright, fat))
    if lp:
        y = _f(y, lp, "low", 2)
    return _n(y)


def clap(bursts=5, spread=0.011, tail=0.16, lo=850, hi=3200):
    return _n(_48(K.clap(bursts, spread, tail, lo, hi)))


def hat(dur=0.05, tau=0.018, fmin=6200, metallic=0.65, lp=None):
    y = _48(K.hat(dur, tau, fmin, metallic))
    if lp:
        y = _f(y, lp, "low", 2)
    return _n(y)


def rim():
    return _n(_48(K.rim()))


def shaker():
    return _n(_48(K.shaker()))


def ride():
    return _n(_48(K.ride()))


def crash():
    return _n(_48(K.crash(2.2)))


def cowbell():
    return _n(_48(K.cowbell()))


def tom(f0=190, f1=95):
    return _n(_48(K.tom(f0, f1)))


def snap():
    """Finger snap: short bright noise burst + tiny body."""
    t = _t(0.18)
    y = _bp(K.RNG.normal(size=len(t)), 1800, 7000, 2) * np.exp(-t / 0.025)
    y += 0.4 * np.sin(2 * np.pi * 1450 * t) * np.exp(-t / 0.01)
    return _n(_fade(y, 1))


def conga(f=330):
    t = _t(0.35)
    fr = f * (1 + 0.25 * np.exp(-t / 0.01))
    y = np.sin(2 * np.pi * _osc_phase(fr)) * np.exp(-t / 0.09)
    y += 0.3 * K.RNG.normal(size=len(t)) * np.exp(-t / 0.004)
    return _n(_fade(y, 1))


def riser(d=3.0):
    return _n(_48(K.riser(d)))


def impact():
    return _n(_48(K.impact(2.0)))


def downlifter(d=2.5):
    return _n(_48(K.downlifter(d)))


def revcrash():
    c = crash()[::-1].copy()
    return _n(_fade(c, 5))


def vinyl(d=6.0):
    return _n(_48(K.vinyl(d)))


def vox(word="hey"):
    return _n(_48(K.vox(word)))


# ------------------------------------------------------------------ melodic voices (midi, dur seconds)
def piano(m, dur=1.5):
    f = mtof(m)
    t = _t(dur + 0.25)
    y = np.zeros(len(t))
    B_ = 0.0004 * (1 + max(0, m - 60) / 24)
    for k in range(1, 9):
        fk = f * k * np.sqrt(1 + B_ * k * k)
        if fk > 16000:
            break
        amp = (1.0 / k ** 1.1) * (1.0 if k < 4 else 0.6)
        tau = (1.8 - 0.012 * (m - 48)) / (1 + 0.35 * k)
        y += amp * np.sin(2 * np.pi * fk * t + k) * np.exp(-t / max(0.12, tau))
    ham = _f(K.RNG.normal(size=len(t)), 2500, "low", 2) * np.exp(-t / 0.006) * 0.25
    y = (y + ham) * _env(t, 0.002, dur + 0.25, 0.22)
    return _n(_fade(y))


def rhodes(m, dur=1.5):
    return _n(_48(K.rhodes(mtof(m), dur + 0.3)))


def bell(m, dur=1.6):
    return _n(_48(K.bell(mtof(m), dur + 0.4)))


def keys(m, dur=1.2):
    return _n(B.inst_keys(m, dur + 0.3))


def pad(m, dur=2.0):
    return _n(B.inst_pad(m, dur + 0.4))


def stab(m, dur=0.4):
    return _n(B.inst_stab(m, max(0.25, dur)))


def strings(m, dur=2.0):
    t = _t(dur + 0.5)
    f = mtof(m) * _vib(t, 5.0, 0.003, 0.3)
    y = np.zeros(len(t))
    for d in (-7, -2, 3, 8):
        y += _saw(1.0, _osc_phase(f * 2 ** (d / 1200.0)), (d + 10) / 31.0)
    y = _f(_f(y / 4, 2600, "low", 2), 180, "high", 1)
    return _n(_fade(y * _env(t, 0.25, dur + 0.5, 0.45)))


def organ(m, dur=1.0):
    t = _t(dur + 0.1)
    f = mtof(m)
    y = np.zeros(len(t))
    for mult, a in ((0.5, 0.6), (1, 1.0), (2, 0.7), (3, 0.35), (4, 0.25), (6, 0.1)):
        y += a * np.sin(2 * np.pi * f * mult * t)
    trem = 1 + 0.12 * np.sin(2 * np.pi * 6.3 * t)
    click = K.RNG.normal(size=len(t)) * np.exp(-t / 0.003) * 0.15
    return _n(_fade((y * trem + click) * _env(t, 0.006, dur + 0.1, 0.05)))


def brass(m, dur=0.5):
    t = _t(dur + 0.15)
    f = mtof(m) * _vib(t, 5.5, 0.005, 0.15) * (1 - 0.02 * np.exp(-t / 0.03))
    y = _saw(1.0, _osc_phase(f))
    env = _env(t, 0.025, dur + 0.15, 0.08)
    cut = 900 + 3200 * np.exp(-t / 0.18)
    hi = _f(y, 4200, "low", 2)
    lo = _f(y, 900, "low", 2)
    w = (cut - 900) / 3200
    y = w * hi + (1 - w) * lo
    y = _bp(y, 250, 5000, 1)       # mute-ish
    return _n(_fade(np.tanh(y * env * 1.6)))


def clarinet(m, dur=0.8):
    t = _t(dur + 0.15)
    f = mtof(m) * _vib(t, 5.0, 0.004, 0.2)
    ph = _osc_phase(f)
    y = np.sin(2 * np.pi * ph) + 0.33 * np.sin(6 * np.pi * ph) + 0.18 * np.sin(10 * np.pi * ph) + 0.08 * np.sin(14 * np.pi * ph)
    y += 0.02 * _bp(K.RNG.normal(size=len(t)), 1500, 6000)
    y = _f(y, 3500, "low", 2)
    return _n(_fade(y * _env(t, 0.04, dur + 0.15, 0.1)))


def whistle(m, dur=0.8, glide_from=None):
    """G-funk portamento sine lead."""
    t = _t(dur + 0.1)
    f1 = mtof(m)
    if glide_from is not None:
        f0 = mtof(glide_from)
        f = f1 + (f0 - f1) * np.exp(-t / 0.06)
    else:
        f = np.full(len(t), f1)
    f = f * _vib(t, 5.8, 0.008, 0.12)
    ph = _osc_phase(f)
    y = np.sin(2 * np.pi * ph) + 0.08 * np.sin(4 * np.pi * ph)
    return _n(_fade(y * _env(t, 0.03, dur + 0.1, 0.07)))


def pluck(m, dur=0.8):
    return _n(_48(K.pluck(mtof(m), min(dur + 0.3, 1.6), 0.996)))


def melodica(m, dur=0.6):
    t = _t(dur + 0.1)
    f = mtof(m) * _vib(t, 4.5, 0.003, 0.25)
    ph = _osc_phase(f)
    y = 0.6 * _saw(1, ph) + 0.4 * np.sign(np.sin(2 * np.pi * ph))
    y = _bp(y, 300, 3200, 2) + 0.03 * _bp(K.RNG.normal(size=len(t)), 2000, 6000)
    return _n(_fade(y * _env(t, 0.03, dur + 0.1, 0.07)))


def flute(m, dur=0.8):
    t = _t(dur + 0.15)
    f = mtof(m) * _vib(t, 5.0, 0.005, 0.25)
    ph = _osc_phase(f)
    y = np.sin(2 * np.pi * ph) + 0.15 * np.sin(4 * np.pi * ph)
    y += 0.08 * _bp(K.RNG.normal(size=len(t)), mtof(m) * 1.5, mtof(m) * 5)
    return _n(_fade(y * _env(t, 0.06, dur + 0.15, 0.12)))


def vibes(m, dur=1.4):
    t = _t(dur + 0.5)
    f = mtof(m)
    y = np.sin(2 * np.pi * f * t) + 0.25 * np.sin(2 * np.pi * f * 4.0 * t) * np.exp(-t / 0.15)
    y *= np.exp(-t / 0.9) * (1 + 0.25 * np.sin(2 * np.pi * 5.5 * t))
    return _n(_fade(y * _env(t, 0.002, dur + 0.5, 0.3)))


# ------------------------------------------------------------------ bass voices
def b808(m, dur=1.2, glide_from=None, drive=1.6, harm=0.3):
    return _n(B.inst_808(m, dur + 0.05, glide_from, drive, harm))


def sub(m, dur=0.6, glide_from=None):
    t = _t(dur + 0.03)
    f1 = mtof(m)
    f = f1 + ((mtof(glide_from) - f1) * np.exp(-t / 0.05) if glide_from is not None else 0)
    ph = _osc_phase(np.full(len(t), 1.0) * f)
    y = np.sin(2 * np.pi * ph) + 0.12 * np.sin(4 * np.pi * ph)
    y = np.tanh(1.3 * y)
    return _n(_fade(y * _env(t, 0.006, dur + 0.03, 0.04)))


def upright(m, dur=0.5):
    """Short round finger/upright bass for boom bap."""
    t = _t(dur + 0.08)
    f = mtof(m)
    y = np.sin(2 * np.pi * f * t) + 0.45 * np.sin(4 * np.pi * f * t) * np.exp(-t / 0.12) + 0.15 * np.sin(6 * np.pi * f * t) * np.exp(-t / 0.06)
    y += 0.15 * _f(K.RNG.normal(size=len(t)), 900, "low") * np.exp(-t / 0.01)
    y *= np.exp(-t / 0.55)
    return _n(_fade(np.tanh(1.4 * y) * _env(t, 0.004, dur + 0.08, 0.05)))


def moog(m, dur=0.5, glide_from=None):
    t = _t(dur + 0.06)
    f1 = mtof(m)
    f = f1 + ((mtof(glide_from) - f1) * np.exp(-t / 0.04) if glide_from is not None else np.zeros(len(t)))
    y = _saw(1, _osc_phase(f)) + 0.6 * np.sin(2 * np.pi * _osc_phase(f / 2))
    hi, lo = _f(y, 1600, "low", 4), _f(y, 280, "low", 4)
    w = np.exp(-t / 0.09)
    return _n(_fade(np.tanh(1.5 * (w * hi + (1 - w) * lo)) * _env(t, 0.004, dur + 0.06, 0.04)))


def reese(m, dur=1.0):
    return _n(_48(K.reese(mtof(m), dur + 0.1)))


def hbass(m, dur=0.25):
    """House rolling bass: short filtered saw + sine."""
    t = _t(dur + 0.03)
    f = mtof(m)
    y = 0.6 * _saw(f, t) + np.sin(2 * np.pi * f * t)
    y = _f(y, 700 + 900 * 0, "low", 4)
    return _n(_fade(np.tanh(1.6 * y) * _env(t, 0.003, dur + 0.03, 0.03)))


MELODIC = {"piano": piano, "rhodes": rhodes, "bell": bell, "keys": keys, "pad": pad, "stab": stab,
           "strings": strings, "organ": organ, "brass": brass, "clarinet": clarinet, "whistle": whistle,
           "pluck": pluck, "melodica": melodica, "flute": flute, "vibes": vibes}
BASS = {"808": b808, "sub": sub, "upright": upright, "moog": moog, "reese": reese, "hbass": hbass}
GLIDES = {"808", "sub", "moog", "whistle"}
