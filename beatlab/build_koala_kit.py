#!/usr/bin/env python3
"""Build the NSAI Koala one-shot kit and matching Hydrogen/Atom drumkit.

Outputs:
  NSAI_Kit_Vol1/NSAI_Kit_Vol1.koala   (Koala kit, zip container)
  NSAI_Kit_Vol1/samples/*.wav         (44.1 kHz / 24-bit / stereo)
  NSAI_Atom_Kit/drumkit.xml           (Hydrogen kit, notes 36-51)
  NSAI_Kit_Vol1/README.md
  NSAI_Kit_Vol1/atom_pad_map.png
"""

import io
import json
import math
import os
import shutil
import zipfile
from datetime import datetime

import numpy as np
import soundfile as sf
from PIL import Image, ImageDraw, ImageFont
from scipy.signal import butter, fftconvolve, sosfilt

SR = 44100
OUT = os.path.expanduser("~/Studio/Koala_Kits/NSAI_Kit_Vol1")
ATOM_OUT = os.path.expanduser("~/Studio/Koala_Kits/NSAI_Atom_Kit")
RNG = np.random.default_rng(20261204)


# ---------------------------------------------------------------- utilities
def t(dur):
    return np.arange(int(SR * dur), dtype=np.float64) / SR


def fade(x, ms=3.0):
    x = np.asarray(x, dtype=np.float64)
    n = max(1, int(SR * ms / 1000.0))
    if len(x) > 2 * n:
        up = np.linspace(0.0, 1.0, n)
        down = np.linspace(1.0, 0.0, n)
        if x.ndim == 2:
            up = up[:, None]
            down = down[:, None]
        x[:n] *= up
        x[-n:] *= down
    return x


def norm(x, peak_db=-1.0):
    x = np.nan_to_num(np.asarray(x, dtype=np.float64))
    x -= np.mean(x)
    p = np.max(np.abs(x))
    if p > 1e-12:
        x *= (10.0 ** (peak_db / 20.0)) / p
    return x


def lp(x, f, order=4):
    f = min(max(f, 20.0), SR * 0.49)
    return sosfilt(butter(order, f / (SR / 2.0), "low", output="sos"), x)


def hp(x, f, order=4):
    f = min(max(f, 20.0), SR * 0.49)
    return sosfilt(butter(order, f / (SR / 2.0), "high", output="sos"), x)


def bp(x, lo, hi, order=4):
    lo = min(max(lo, 20.0), SR * 0.49)
    hi = min(max(hi, lo + 10.0), SR * 0.49)
    return sosfilt(butter(order, [lo / (SR / 2.0), hi / (SR / 2.0)], "band", output="sos"), x)


def reverb(x, decay=0.18, mix=0.18, tone=6500):
    """Cheap exponential-noise reverb, good enough for claps and snares."""
    n = max(1, int(SR * decay))
    ir = RNG.normal(size=n) * np.exp(-np.arange(n) / (decay * SR * 0.28))
    ir = lp(ir, tone)
    ir /= max(np.max(np.abs(ir)), 1e-9)
    wet = fftconvolve(x, ir)[: len(x)]
    wet /= max(np.max(np.abs(wet)), 1e-9)
    return x * (1.0 - mix) + wet * mix


def env(dur, tau, attack=0.001):
    x = t(dur)
    e = np.exp(-x / tau)
    a = max(1, int(SR * attack))
    if a < len(e):
        e[:a] *= np.linspace(0.0, 1.0, a)
    return e


# ---------------------------------------------------------------- drum voices
def kick(f0=150.0, f1=46.0, pitch_tau=0.045, amp_tau=0.34, click=0.6, drive=1.0):
    dur = min(1.4, amp_tau * 3.2 + 0.08)
    x = t(dur)
    f = f1 + (f0 - f1) * np.exp(-x / pitch_tau)
    body = np.sin(2.0 * np.pi * np.cumsum(f) / SR) * np.exp(-x / amp_tau)
    n = int(0.006 * SR)
    tick = RNG.normal(size=n) * np.exp(-np.arange(n) / (0.0012 * SR))
    tick = hp(tick, 1800.0)
    body[:n] += click * tick
    body = np.tanh(body * drive)
    return norm(fade(body), -1.0)


def snare(body_f=185.0, body_tau=0.12, noise_tau=0.2, bright=1.0, fat=0.0):
    dur = 0.65
    x = t(dur)
    body = np.sin(2.0 * np.pi * body_f * x + 0.6 * np.sin(2.0 * np.pi * body_f * 1.48 * x))
    body *= np.exp(-x / body_tau)
    if fat:
        body += 0.45 * np.sin(2.0 * np.pi * (body_f * 0.72) * x) * np.exp(-x / (body_tau * 1.5))
    n = RNG.normal(size=len(x))
    n = bp(n, 1400.0 * bright, 9000.0, order=2)
    n *= np.exp(-x / noise_tau)
    n[: int(0.002 * SR)] += RNG.normal(size=int(0.002 * SR)) * 0.8
    y = 0.72 * body + 0.78 * n
    y = reverb(y, decay=0.16, mix=0.12)
    return norm(fade(y), -1.0)


def clap(bursts=5, spread=0.011, tail=0.16, lo=850.0, hi=3200.0, wide=0.0):
    dur = 0.5
    y = np.zeros(int(SR * dur))
    for i in range(bursts):
        start = int((i * spread + RNG.uniform(0.0, 0.0015)) * SR)
        n = int(0.025 * SR)
        b = RNG.normal(size=n) * np.exp(-np.arange(n) / (0.0038 * SR))
        b = bp(b, lo, hi, order=3)
        y[start : start + n] += b * (1.0 - 0.18 * i)
    n = int(tail * 2.2 * SR)
    tail_noise = RNG.normal(size=n) * np.exp(-np.arange(n) / (tail * SR * 0.42))
    tail_noise = bp(tail_noise, lo, hi, order=3)
    off = int(0.026 * SR)
    y[off : off + n] += 0.55 * tail_noise
    y = reverb(y, decay=0.22, mix=0.2)
    if wide > 0:
        d = int(SR * wide / 1000.0)
        l = np.concatenate([y, np.zeros(d)])[: len(y)]
        r = np.concatenate([np.zeros(d), y])[: len(y)]
        return np.stack([norm(l, -1.0), norm(r, -1.0)], axis=1)
    return norm(fade(y), -1.0)


def hat(dur=0.05, tau=0.018, fmin=6200.0, metallic=0.65):
    x = t(dur)
    y = np.zeros(len(x))
    for f in (6300.0, 7780.0, 9130.0, 10900.0, 12640.0):
        y += np.sign(np.sin(2.0 * np.pi * f * x + RNG.uniform(0.0, 6.28)))
    y /= 5.0
    n = RNG.normal(size=len(x))
    y = metallic * y + (1.0 - metallic) * n
    y = hp(y, fmin)
    y *= np.exp(-x / tau)
    return norm(fade(y, 2), -1.0)


def ride(dur=0.7):
    x = t(dur)
    y = np.zeros(len(x))
    for f in (3150.0, 4270.0, 5380.0, 6910.0, 8420.0):
        y += np.sin(2.0 * np.pi * f * x + RNG.uniform(0.0, 6.28))
    y /= 5.0
    y += 0.5 * RNG.normal(size=len(x))
    y = bp(y, 3000.0, 12000.0)
    y *= np.exp(-x / 0.24)
    return norm(fade(y), -1.0)


def crash(dur=1.8):
    x = t(dur)
    y = RNG.normal(size=len(x))
    y = hp(y, 4200.0)
    y *= np.exp(-x / 0.55)
    shimmer = sum(np.sin(2.0 * np.pi * f * x) for f in (5210.0, 6730.0, 8110.0, 9970.0)) / 4.0
    y += 0.25 * shimmer * np.exp(-x / 0.7)
    return norm(fade(y, 5), -1.0)


def shaker(dur=0.35):
    x = t(dur)
    y = RNG.normal(size=len(x))
    y = bp(y, 3800.0, 10500.0, order=3)
    trem = 0.65 + 0.35 * np.sin(2.0 * np.pi * 17.0 * x)
    y *= np.exp(-x / 0.13) * trem
    return norm(fade(y), -1.0)


def tom(f0=190.0, f1=95.0, dur=0.45):
    x = t(dur)
    f = f1 + (f0 - f1) * np.exp(-x / 0.08)
    y = np.sin(2.0 * np.pi * np.cumsum(f) / SR) * np.exp(-x / 0.2)
    y += 0.12 * RNG.normal(size=len(x)) * np.exp(-x / 0.03)
    return norm(fade(y), -1.0)


def rim(dur=0.12):
    x = t(dur)
    y = np.sin(2.0 * np.pi * 780.0 * x) * np.exp(-x / 0.018)
    y += 0.7 * RNG.normal(size=len(x)) * np.exp(-x / 0.006)
    y = bp(y, 500.0, 6500.0)
    return norm(fade(y, 1), -1.0)


def cowbell(dur=0.28):
    x = t(dur)
    y = np.sign(np.sin(2.0 * np.pi * 540.0 * x)) + np.sign(np.sin(2.0 * np.pi * 800.0 * x))
    y = bp(y, 450.0, 3200.0)
    y *= np.exp(-x / 0.08)
    return norm(fade(y), -1.0)


# ---------------------------------------------------------------- tonal voices
def bass808(freq, dur=1.6, drive=1.6, glide=0.0, glide_tau=0.035, harm=0.32):
    x = t(dur)
    f = freq * (1.0 + glide * np.exp(-x / glide_tau))
    ph = 2.0 * np.pi * np.cumsum(f) / SR
    y = np.sin(ph) + harm * np.sin(2.0 * ph) + 0.12 * np.sin(3.0 * ph)
    y *= np.exp(-x / (dur * 0.36))
    y[: int(0.004 * SR)] += RNG.normal(size=int(0.004 * SR)) * 0.15
    y = np.tanh(y * drive)
    return norm(fade(y, 4), -1.0)


def reese(freq, dur=1.2):
    x = t(dur)
    y = np.zeros(len(x))
    for det in (-7.0, 0.0, 7.0):
        f = freq * (2.0 ** (det / 1200.0))
        y += 2.0 * ((f * x) % 1.0) - 1.0
    y = lp(y, max(220.0, freq * 10.0))
    y *= np.exp(-x / (dur * 0.6))
    y = np.tanh(y * 1.4)
    return norm(fade(y), -1.0)


def pluck(freq, dur=0.9, damp=0.995):
    n = int(SR * dur)
    N = max(2, int(round(SR / freq)))
    buf = RNG.uniform(-1.0, 1.0, N)
    out = np.empty(n)
    for i in range(n):
        j = i % N
        out[i] = buf[j]
        buf[j] = damp * 0.5 * (buf[j] + buf[(j + 1) % N])
    out = lp(out, 5200.0)
    return norm(fade(out, 3), -1.0)


def bell(freq, dur=2.0):
    x = t(dur)
    mod = np.sin(2.0 * np.pi * freq * 3.51 * x) * np.exp(-x / 0.35) * 2.8
    y = np.sin(2.0 * np.pi * freq * x + mod) * np.exp(-x / 0.7)
    y += 0.28 * np.sin(2.0 * np.pi * freq * 2.01 * x) * np.exp(-x / 0.4)
    return norm(fade(y, 4), -1.0)


def rhodes(freq, dur=1.5):
    x = t(dur)
    mod = np.sin(2.0 * np.pi * freq * x) * np.exp(-x / 0.22) * 1.6
    y = np.sin(2.0 * np.pi * freq * x + mod) * np.exp(-x / 0.62)
    y += 0.22 * np.sin(2.0 * np.pi * freq * 2.0 * x) * np.exp(-x / 0.3)
    return norm(fade(y, 3), -1.0)


# ---------------------------------------------------------------- FX / vox
def riser(dur=2.2):
    x = t(dur)
    y = RNG.normal(size=len(x))
    low = hp(y, 300.0)
    high = hp(y, 3500.0)
    blend = np.clip(x / dur, 0.0, 1.0) ** 1.4
    noise = low * (1.0 - blend) + high * blend
    tone = np.sin(2.0 * np.pi * np.cumsum(180.0 + 1600.0 * (x / dur) ** 2) / SR)
    y = 0.65 * noise + 0.25 * tone
    y *= (x / dur) ** 1.6
    return norm(fade(y, 8), -1.0)


def downlifter(dur=2.0):
    y = riser(dur)[::-1].copy()
    return norm(fade(y, 8), -1.0)


def impact(dur=1.8):
    x = t(dur)
    f = 42.0 + 80.0 * np.exp(-x / 0.06)
    y = np.sin(2.0 * np.pi * np.cumsum(f) / SR) * np.exp(-x / 0.38)
    burst = RNG.normal(size=len(x)) * np.exp(-x / 0.08)
    burst = lp(burst, 1800.0)
    y = np.tanh((y + 0.5 * burst) * 1.8)
    return norm(fade(y, 4), -1.0)


def vinyl(dur=2.4):
    x = t(dur)
    y = RNG.normal(size=len(x)) * 0.035
    y = bp(y, 900.0, 9000.0)
    n = int(SR * dur)
    for _ in range(55):
        pos = RNG.integers(0, n - 200)
        ln = RNG.integers(20, 160)
        y[pos : pos + ln] += RNG.normal(size=ln) * RNG.uniform(0.05, 0.22) * np.exp(
            -np.arange(ln) / (ln * 0.3)
        )
    y *= 0.7 + 0.3 * np.sin(2.0 * np.pi * 0.6 * x)
    return norm(fade(y, 5), -1.0)


def cash(dur=0.55):
    x = t(dur)
    y = np.zeros(len(x))
    for f in (3200.0, 4600.0, 6200.0, 8100.0, 10300.0):
        y += np.sin(2.0 * np.pi * f * x + RNG.uniform(0.0, 6.28))
    y /= 5.0
    y += 0.6 * RNG.normal(size=len(x))
    y = hp(y, 2800.0)
    y *= np.exp(-x / 0.11)
    return norm(fade(y), -1.0)


def shot(dur=0.8):
    x = t(dur)
    n = RNG.normal(size=len(x))
    n = hp(n, 900.0)
    n *= np.exp(-x / 0.035)
    thump = np.sin(2.0 * np.pi * np.cumsum(70.0 + 40.0 * np.exp(-x / 0.04)) / SR)
    thump *= np.exp(-x / 0.16)
    y = np.tanh(1.8 * (0.8 * n + 0.7 * thump))
    return norm(fade(y, 3), -1.0)


def vox(word="hey", dur=0.42):
    x = t(dur)
    # Glottal-ish saw with a small downward scoop.
    f0 = 118.0 * (1.0 - 0.12 * (x / dur))
    ph = 2.0 * np.pi * np.cumsum(f0) / SR
    src = 2.0 * ((ph / (2.0 * np.pi)) % 1.0) - 1.0
    if word == "hey":
        formants = ((620.0, 90.0, 1.0), (1250.0, 110.0, 0.7), (2600.0, 180.0, 0.35))
    elif word == "yeah":
        formants = ((650.0, 95.0, 1.0), (1750.0, 140.0, 0.75), (2700.0, 190.0, 0.3))
    else:
        formants = ((700.0, 100.0, 1.0), (1150.0, 120.0, 0.6), (2500.0, 180.0, 0.3))
    y = np.zeros(len(x))
    for f, bw, gain in formants:
        y += gain * bp(src, f - bw, f + bw, order=2)
    y += 0.06 * bp(RNG.normal(size=len(x)), 2000.0, 7000.0, order=2)
    y *= np.minimum(1.0, x / 0.012) * np.exp(-x / 0.24)
    y = np.tanh(y * 1.4)
    return norm(fade(y, 4), -1.0)


# ---------------------------------------------------------------- sound table
NOTE = {
    "C1": 32.7032,
    "D#1": 38.8909,
    "F1": 43.6535,
    "G1": 49.0,
    "A1": 55.0,
    "C3": 130.8128,
    "D#3": 155.5635,
    "F3": 174.6141,
    "G3": 195.9977,
    "A3": 220.0,
    "A#3": 233.0819,
    "C4": 261.6256,
    "D#4": 311.1270,
    "G4": 391.9954,
    "A4": 440.0,
}


def S(pad, name, filename, fn, vol=0.85, pan=0.0, choke=0):
    return dict(pad=pad, name=name, filename=filename, fn=fn, vol=vol, pan=pan, choke=choke)


SOUNDS = [
    # Bank A - drums 0..15
    S(0, "KICK 808", "A00_Kick_808.wav", lambda: kick(150, 46, 0.045, 0.38, 0.55), 0.95),
    S(1, "KICK PUNCH", "A01_Kick_Punch.wav", lambda: kick(185, 55, 0.028, 0.24, 0.9, 1.6), 0.95),
    S(2, "KICK DIST", "A02_Kick_Dist.wav", lambda: kick(160, 42, 0.05, 0.42, 0.7, 3.2), 0.9),
    S(3, "KICK SUB", "A03_Kick_Sub.wav", lambda: kick(95, 38, 0.07, 0.5, 0.2, 1.1), 0.95),
    S(4, "SNARE CRACK", "A04_Snare_Crack.wav", lambda: snare(190, 0.11, 0.18, 1.15), 0.85),
    S(5, "SNARE FAT", "A05_Snare_Fat.wav", lambda: snare(170, 0.15, 0.24, 0.85, fat=1.0), 0.85),
    S(6, "SNARE RIM", "A06_Snare_Rim.wav", lambda: rim(), 0.8),
    S(7, "CLAP TIGHT", "A07_Clap_Tight.wav", lambda: clap(4, 0.009, 0.12, 900, 3600), 0.8, pan=0.08),
    S(8, "CLAP WIDE", "A08_Clap_Wide.wav", lambda: clap(6, 0.013, 0.2, 750, 3000, wide=7), 0.78, pan=0.0),
    S(9, "HAT CLOSED", "A09_Hat_Closed.wav", lambda: hat(0.06, 0.016, 7000), 0.62, pan=0.12, choke=1),
    S(10, "HAT OPEN", "A10_Hat_Open.wav", lambda: hat(0.5, 0.19, 6200), 0.58, pan=0.12, choke=1),
    S(11, "HAT PEDAL", "A11_Hat_Pedal.wav", lambda: hat(0.09, 0.028, 7600), 0.6, pan=0.1, choke=1),
    S(12, "RIDE", "A12_Ride.wav", lambda: ride(), 0.55, pan=0.25),
    S(13, "CRASH", "A13_Crash.wav", lambda: crash(), 0.55, pan=-0.2),
    S(14, "SHAKER", "A14_Shaker.wav", lambda: shaker(), 0.55, pan=-0.3),
    S(15, "TOM", "A15_Tom.wav", lambda: tom(), 0.75, pan=-0.12),
    # Bank B - 808 + FX 16..31
    S(16, "808 C", "B16_808_C.wav", lambda: bass808(NOTE["C1"], 1.7, 1.5), 0.8),
    S(17, "808 D#", "B17_808_Ds.wav", lambda: bass808(NOTE["D#1"], 1.7, 1.5), 0.8),
    S(18, "808 F", "B18_808_F.wav", lambda: bass808(NOTE["F1"], 1.7, 1.5), 0.8),
    S(19, "808 G", "B19_808_G.wav", lambda: bass808(NOTE["G1"], 1.7, 1.5), 0.8),
    S(20, "808 A", "B20_808_A.wav", lambda: bass808(NOTE["A1"], 1.7, 1.5), 0.8),
    S(21, "808 GLIDE", "B21_808_Glide.wav", lambda: bass808(NOTE["C1"], 1.8, 1.8, glide=0.5), 0.8),
    S(22, "808 DIST", "B22_808_Dist.wav", lambda: bass808(NOTE["F1"], 1.4, 4.5, harm=0.5), 0.78),
    S(23, "808 REESE", "B23_808_Reese.wav", lambda: reese(NOTE["C1"], 1.3), 0.72),
    S(24, "RISER", "B24_Riser.wav", lambda: riser(), 0.6, pan=-0.15),
    S(25, "DOWNLIFTER", "B25_Downlifter.wav", lambda: downlifter(), 0.6, pan=0.15),
    S(26, "IMPACT", "B26_Impact.wav", lambda: impact(), 0.7),
    S(27, "VINYL", "B27_Vinyl.wav", lambda: vinyl(), 0.45),
    S(28, "CASH", "B28_Cash.wav", lambda: cash(), 0.55, pan=0.2),
    S(29, "SHOT", "B29_Shot.wav", lambda: shot(), 0.7),
    S(30, "VOX HEY", "B30_Vox_Hey.wav", lambda: vox("hey"), 0.65),
    S(31, "VOX YEAH", "B31_Vox_Yeah.wav", lambda: vox("yeah"), 0.65),
    # Bank C - melodics 32..47
    S(32, "PLUCK C3", "C32_Pluck_C3.wav", lambda: pluck(NOTE["C3"]), 0.75),
    S(33, "PLUCK D#3", "C33_Pluck_Ds3.wav", lambda: pluck(NOTE["D#3"]), 0.75),
    S(34, "PLUCK F3", "C34_Pluck_F3.wav", lambda: pluck(NOTE["F3"]), 0.75),
    S(35, "PLUCK G3", "C35_Pluck_G3.wav", lambda: pluck(NOTE["G3"]), 0.75),
    S(36, "PLUCK A3", "C36_Pluck_A3.wav", lambda: pluck(NOTE["A3"]), 0.75),
    S(37, "PLUCK C4", "C37_Pluck_C4.wav", lambda: pluck(NOTE["C4"]), 0.75),
    S(38, "PLUCK D#4", "C38_Pluck_Ds4.wav", lambda: pluck(NOTE["D#4"]), 0.75),
    S(39, "PLUCK G4", "C39_Pluck_G4.wav", lambda: pluck(NOTE["G4"]), 0.75),
    S(40, "BELL C4", "C40_Bell_C4.wav", lambda: bell(NOTE["C4"]), 0.7, pan=-0.1),
    S(41, "BELL D#4", "C41_Bell_Ds4.wav", lambda: bell(NOTE["D#4"]), 0.7, pan=-0.1),
    S(42, "BELL G4", "C42_Bell_G4.wav", lambda: bell(NOTE["G4"]), 0.7, pan=-0.1),
    S(43, "BELL A4", "C43_Bell_A4.wav", lambda: bell(NOTE["A4"]), 0.7, pan=-0.1),
    S(44, "KEYS C3", "C44_Keys_C3.wav", lambda: rhodes(NOTE["C3"]), 0.7, pan=0.15),
    S(45, "KEYS F3", "C45_Keys_F3.wav", lambda: rhodes(NOTE["F3"]), 0.7, pan=0.15),
    S(46, "KEYS G3", "C46_Keys_G3.wav", lambda: rhodes(NOTE["G3"]), 0.7, pan=0.15),
    S(47, "KEYS A#3", "C47_Keys_As3.wav", lambda: rhodes(NOTE["A#3"]), 0.7, pan=0.15),
]


# ---------------------------------------------------------------- Koala files
def koala_pad(snd):
    return {
        "attack": 0.00011,
        "bus": -1,
        "channel": 0,
        "chokeGroup": snd["choke"],
        "cyclicPeriod": 20,
        "end": snd["frames"],
        "eq": {
            "enabled": "false",
            "hi": {"freq": 8000.0, "gain": 0.0, "q": 1.0, "type": "highshelf"},
            "lo": {"freq": 100.0, "gain": 0.0, "q": 1.0, "type": "lowshelf"},
            "mid": {"freq": 1000.0, "gain": 0.0, "q": 1.0, "type": "peaking"},
        },
        "hasLoopPoint": "false",
        "label": snd["name"],
        "loopPoint": -1,
        "looping": "false",
        "muted": False,
        "oneshot": "true",
        "pad": str(snd["pad"]),
        "pan": round(0.5 + 0.5 * snd["pan"], 6),
        "pingpong": "false",
        "pitch": 0.0,
        "release": 0.05,
        "reverse": "false",
        "sampleId": snd["id"],
        "start": 0,
        "stretch": 1,
        "stretchLength": 0.0,
        "stretching": False,
        "tone": 0.0,
        "type": "sample",
        "vol": round(snd["vol"], 6),
        "xfade": 200,
        "zoomEnd": snd["frames"],
        "zoomStart": 0,
    }


def koala_doc(name):
    return {
        "availableSpace": "50 GB",
        "currSongIsICloud": False,
        "inputFXShowing": False,
        "isPro": False,
        "keyboardMode": False,
        "keyboardScale": "Chromatic",
        "mixerOut": True,
        "name": name,
        "numSessions": 1,
        "osVersion": "26.3.1",
        "padEditorShowing": False,
        "padGrid": 0,
        "platform": "iOS",
        "section": 0,
        "selectedPad": 0,
        "sequencePage": 0,
        "version": "1.4156 (6346)",
    }


def mixer_doc():
    empty = [None, None, None, None, None]
    return {
        "buses": [
            {"chain": list(empty), "mute": False, "name": f"BUS {c}", "solo": False, "volume": 0.0}
            for c in "ABCD"
        ],
        "master": {
            "chain": [None, None, None, None, None],
            "mute": False,
            "name": "MAIN",
            "solo": False,
            "volume": 0.0,
        },
    }


def sequence_doc():
    return {
        "autoPlay": "off",
        "beatsPerBar": 4,
        "bpm": 90.0,
        "currSequenceId": 0,
        "quantizeDivision": 16,
        "quantizing": True,
        "seqSnap": "Sequence",
        "sequences": [
            {
                "lastViewedPath": "",
                "noteSequence": {"pattern": {"notes": [], "numBars": 4}},
                "parameterSequences": None,
            }
        ],
    }


def main():
    os.makedirs(OUT, exist_ok=True)
    samples_dir = os.path.join(OUT, "samples")
    os.makedirs(samples_dir, exist_ok=True)
    os.makedirs(ATOM_OUT, exist_ok=True)

    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    for i, snd in enumerate(SOUNDS):
        snd["id"] = 1001 + i
        y = snd["fn"]()
        y = np.asarray(y, dtype=np.float64)
        if y.ndim == 1:
            y = np.stack([y, y], axis=1)
        y = np.nan_to_num(y)
        # trim leading/trailing silence while keeping a little air
        peak = np.max(np.abs(y), axis=1)
        idx = np.where(peak > 10 ** (-55 / 20))[0]
        if len(idx):
            a = max(0, idx[0] - int(0.002 * SR))
            b = min(len(y), idx[-1] + int(0.01 * SR))
            y = y[a:b]
        y = fade(y, 2)
        y = np.stack([norm(y[:, 0], -1.0), norm(y[:, 1], -1.0)], axis=1)
        snd["frames"] = len(y)
        snd["dur"] = len(y) / SR
        path = os.path.join(samples_dir, snd["filename"])
        sf.write(path, y, SR, subtype="PCM_24")
        if i < 16:
            shutil.copyfile(path, os.path.join(ATOM_OUT, snd["filename"]))
        print(f"{snd['pad']:2d} {snd['name']:14s} {snd['dur']:5.2f}s  {snd['filename']}")

    sampler = {
        "pads": [koala_pad(s) for s in SOUNDS],
        "samples": [
            {
                "id": s["id"],
                "metadata": {
                    "bpm": 0.0,
                    "creationTime": now,
                    "musicalKey": "",
                    "originalPath": f"NSAI Kit Vol.1/{s['filename']}",
                    "rootNote": "none",
                    "source": "Imported",
                    "tags": [],
                },
            }
            for s in SOUNDS
        ],
    }

    kit_path = os.path.join(OUT, "NSAI_Kit_Vol1.koala")
    with zipfile.ZipFile(kit_path, "w", zipfile.ZIP_STORED) as z:
        for s in SOUNDS:
            z.write(os.path.join(samples_dir, s["filename"]), f"sampler/{s['id']}.wav")
        z.writestr("sampler/sampler.json", json.dumps(sampler, separators=(",", ":")))
        z.writestr("mixer.json", json.dumps(mixer_doc(), separators=(",", ":")))
        z.writestr("song.json", json.dumps(koala_doc("NSAI Kit Vol.1"), separators=(",", ":")))
        z.writestr("sequence.json", json.dumps(sequence_doc(), separators=(",", ":")))

    # Hydrogen kit: bank A only, notes 36-51 on the Atom.
    atom_sounds = [s for s in SOUNDS if s["pad"] < 16]
    lines = [
        "<drumkit_info>",
        "    <name>NSAI Atom Kit</name>",
        "    <author>NSAI Studio</author>",
        "    <info>16 one-shots mapped to PreSonus ATOM pads 1-16 (MIDI notes 36-51).</info>",
        "    <license>CC0</license>",
        "    <instrumentList>",
    ]
    for idx, s in enumerate(atom_sounds):
        pan_l = math.sqrt(max(0.0, 0.5 - 0.5 * s["pan"]))
        pan_r = math.sqrt(max(0.0, 0.5 + 0.5 * s["pan"]))
        mute = 1 if s["name"].startswith("HAT") else -1
        lines += [
            "        <instrument>",
            f"            <id>{idx}</id>",
            f"            <name>{s['name'].title()}</name>",
            "            <volume>1</volume>",
            "            <isMuted>false</isMuted>",
            "            <isLocked>false</isLocked>",
            f"            <pan_L>{pan_l:.4f}</pan_L>",
            f"            <pan_R>{pan_r:.4f}</pan_R>",
            "            <randomPitchFactor>0</randomPitchFactor>",
            "            <gain>1</gain>",
            "            <filterActive>false</filterActive>",
            "            <filterCutoff>1</filterCutoff>",
            "            <filterResonance>0</filterResonance>",
            "            <Attack>0</Attack>",
            "            <Decay>0</Decay>",
            "            <Sustain>1</Sustain>",
            "            <Release>1000</Release>",
            f"            <muteGroup>{mute}</muteGroup>",
            "            <midiOutChannel>-1</midiOutChannel>",
            f"            <midiOutNote>{36 + idx}</midiOutNote>",
            "            <isStopNote>false</isStopNote>",
            "            <FX1Level>0</FX1Level>",
            "            <FX2Level>0</FX2Level>",
            "            <FX3Level>0</FX3Level>",
            "            <layer>",
            f"                <filename>{s['filename']}</filename>",
            "                <min>0</min>",
            "                <max>1</max>",
            "                <gain>1</gain>",
            "                <pitch>0</pitch>",
            "            </layer>",
            "        </instrument>",
        ]
    lines += ["    </instrumentList>", "</drumkit_info>", ""]
    with open(os.path.join(ATOM_OUT, "drumkit.xml"), "w") as fh:
        fh.write("\n".join(lines))

    write_readme(kit_path)
    write_pad_map()
    print(f"\nKit: {kit_path} ({os.path.getsize(kit_path) / 1e6:.1f} MB)")
    print(f"Hydrogen: {ATOM_OUT}/drumkit.xml")


def write_readme(kit_path):
    rows = "\n".join(
        f"| {s['pad']:2d} | {s['name']} | {s['dur']:.2f}s |" for s in SOUNDS if s["pad"] < 48
    )
    text = f"""# NSAI Kit Vol.1

48 one-shots for Koala, plus a 16-pad Hydrogen kit for the PreSonus ATOM.

## Koala (phone)

1. Download `{os.path.basename(kit_path)}` from the local server page.
2. In Safari, tap the download, then Share -> Koala.
   Or open Files -> Downloads -> tap the file -> Share -> Koala.
3. Koala opens the kit as a new song. Bank A = drums, B = 808/FX, C = melodics, D = empty for your own samples.

## Pad map

| Pad | Sound | Length |
|----:|-------|-------:|
{rows}

## Hydrogen + ATOM

`NSAI_Atom_Kit/drumkit.xml` maps pads 1-16 to MIDI notes 36-51.
In Hydrogen: Preferences -> MIDI System -> enable the ATOM input, then load the kit.
Turn on **Use output note as input note** if your Hydrogen build needs it.

## Files

- `NSAI_Kit_Vol1.koala` - the Koala kit
- `samples/` - loose 44.1 kHz / 24-bit WAVs
- `atom_pad_map.png` - printable pad cheat sheet
"""
    with open(os.path.join(OUT, "README.md"), "w") as fh:
        fh.write(text)


def write_pad_map():
    w, h = 1100, 1240
    img = Image.new("RGB", (w, h), (14, 14, 16))
    d = ImageDraw.Draw(img)
    try:
        font_big = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 52)
        font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 24)
        font_sm = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 19)
    except Exception:
        font_big = font = font_sm = ImageFont.load_default()

    d.text((50, 35), "NSAI KIT VOL.1", font=font_big, fill=(245, 245, 245))
    d.text((52, 102), "ATOM pads 1-16  /  MIDI notes 36-51  /  Bank A", font=font_sm, fill=(160, 160, 168))

    names = [s["name"] for s in SOUNDS if s["pad"] < 16]
    x0, y0, cell, gap = 50, 155, 235, 14
    for i, name in enumerate(names):
        r, c = divmod(i, 4)
        x = x0 + c * (cell + gap)
        y = y0 + r * (cell + gap)
        d.rounded_rectangle([x, y, x + cell, y + cell], radius=18, fill=(30, 30, 36), outline=(70, 70, 80), width=2)
        d.text((x + 18, y + 16), f"{i + 1:02d}", font=font_sm, fill=(120, 200, 255))
        # wrap long names
        words = name.split()
        lines, cur = [], ""
        for word in words:
            trial = (cur + " " + word).strip()
            if len(trial) > 13 and cur:
                lines.append(cur)
                cur = word
            else:
                cur = trial
        lines.append(cur)
        for j, line in enumerate(lines[:3]):
            d.text((x + 18, y + 62 + j * 31), line, font=font, fill=(240, 240, 240))
        d.text((x + 18, y + cell - 34), f"note {36 + i}", font=font_sm, fill=(130, 130, 140))

    legend_y = y0 + 4 * (cell + gap) + 30
    d.text((52, legend_y), "Bank B (16-31): 808s + FX     Bank C (32-47): plucks, bells, keys     Bank D (48-63): empty",
           font=font_sm, fill=(170, 170, 178))
    d.text((52, legend_y + 38), "Koala: Share -> Koala.  Hydrogen: load NSAI Atom Kit, enable ATOM MIDI input.",
           font=font_sm, fill=(170, 170, 178))
    img.save(os.path.join(OUT, "atom_pad_map.png"))


if __name__ == "__main__":
    main()
