"""Minimal Standard MIDI File reader (mido is not installed). Returns notes in beats."""
import struct


def _vlq(b, i):
    v = 0
    while True:
        c = b[i]
        i += 1
        v = (v << 7) | (c & 0x7F)
        if not c & 0x80:
            return v, i


def read_notes(path):
    """-> (ppq, [(start_beat, dur_beat, pitch, vel, channel)]) across all tracks."""
    b = open(path, "rb").read()
    if b[:4] != b"MThd":
        raise ValueError("not a MIDI file")
    hl = struct.unpack(">I", b[4:8])[0]
    _fmt, ntrk, div = struct.unpack(">HHH", b[8:14])
    ppq = div if div < 0x8000 else 480
    i = 8 + hl
    notes = []
    for _ in range(ntrk):
        if b[i:i + 4] != b"MTrk":
            break
        ln = struct.unpack(">I", b[i + 4:i + 8])[0]
        j, end = i + 8, i + 8 + ln
        t, run, on = 0, None, {}
        while j < end:
            dt, j = _vlq(b, j)
            t += dt
            st = b[j]
            if st == 0xFF:
                ml, j = _vlq(b, j + 2)
                j += ml
                continue
            if st in (0xF0, 0xF7):
                ml, j = _vlq(b, j + 1)
                j += ml
                continue
            if st & 0x80:
                run = st
                j += 1
            else:
                st = run
            kind, ch = st & 0xF0, st & 0x0F
            if kind in (0xC0, 0xD0):
                j += 1
                continue
            d1, d2 = b[j], b[j + 1]
            j += 2
            if kind == 0x90 and d2 > 0:
                on.setdefault((ch, d1), []).append((t, d2))
            elif kind == 0x80 or (kind == 0x90 and d2 == 0):
                lst = on.get((ch, d1))
                if lst:
                    t0, v = lst.pop(0)
                    notes.append((t0 / ppq, max(1, t - t0) / ppq, d1, v, ch))
        i = end
    notes.sort()
    return ppq, notes
