"""CoPro sample library: searchable catalogue + "similar sounds" + H6/phone ingest.

Read-only over samples.db (the pack catalogue CoPro composes from). Your OWN recordings live in a
separate own.db and ~/Samples/Recorded: they are searchable/tagged `own` but the composer never
reads own.db, so they are never used as source material.

`copro library serve` binds ONLY to the Tailscale IP (or --host). No shell, no file browsing:
audio is streamed only for rows that exist in the databases, and only from the allowed roots.
"""
import json
import math
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, quote, urlparse

import warnings

import numpy as np

warnings.filterwarnings("ignore", category=RuntimeWarning)

from . import catalog as C

HOME = os.path.expanduser("~")
PACK_DB = C.DB
OWN_DB = os.path.expanduser("~/Studio/CoPro/own.db")
REC_ROOT = os.path.join(HOME, "Samples", "Recorded")
ALLOWED = [os.path.join(HOME, "Samples"), os.path.join(HOME, "Studio", "BeatLab", "Kits")]
AUDIO_EXT = (".wav", ".aif", ".aiff", ".flac", ".mp3", ".ogg")
MAX_UPLOAD = 200 * 1024 * 1024
PORT = 8099
FEATS = ("centroid", "dur", "rms_db", "peak_db", "f0", "corr")


def _con(which):
    path = PACK_DB if which == "s" else OWN_DB
    if which == "o" and not os.path.exists(path):
        con = sqlite3.connect(path)
        con.executescript(C.SCHEMA)
        con.commit()
        con.close()
    con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    return con


def _row(r, which):
    d = {k: r[k] for k in r.keys()}
    d["id"] = f"{which}{r['rowid']}"
    d["own"] = which == "o"
    d["name"] = os.path.splitext(os.path.basename(d["path"]))[0]
    d["ext"] = os.path.splitext(d["path"])[1].lower()
    d.pop("rowid", None)
    d.pop("path", None)
    return d


def _path_of(sid):
    which, rid = sid[0], int(sid[1:])
    with _con(which) as c:
        r = c.execute("SELECT path FROM samples WHERE rowid=?", (rid,)).fetchone()
    if not r:
        return None
    p = os.path.realpath(r["path"])
    roots = ALLOWED + [os.path.realpath(REC_ROOT)]
    if not any(p == x or p.startswith(os.path.realpath(x) + os.sep) for x in roots) or not os.path.isfile(p):
        return None
    return p


def facets():
    out = {"types": {}, "packs": {}}
    for w in "so":
        with _con(w) as c:
            for t, n in c.execute("SELECT type,count(*) FROM samples GROUP BY type"):
                out["types"][t] = out["types"].get(t, 0) + n
            for t, n in c.execute("SELECT pack,count(*) FROM samples GROUP BY pack"):
                out["packs"][t] = out["packs"].get(t, 0) + n
    return out


def search(q="", typ="", pack="", key="", bpm_lo=None, bpm_hi=None, own="", limit=60, offset=0):
    toks = [t for t in re.split(r"\s+", q.strip().lower()) if t][:6]
    res = []
    for w in "so":
        if own == "1" and w == "s" or own == "0" and w == "o":
            continue
        where, args = ["1=1"], []
        for t in toks:
            where.append("(lower(path) LIKE ? OR lower(pack) LIKE ? OR lower(type) LIKE ? OR lower(part) LIKE ? OR lower(key) LIKE ?)")
            args += [f"%{t}%"] * 5
        if typ:
            where.append("type=?"); args.append(typ)
        if pack:
            where.append("pack=?"); args.append(pack)
        if key:
            where.append("lower(key) LIKE ?"); args.append(key.lower() + "%")
        if bpm_lo is not None:
            where.append("bpm>=?"); args.append(bpm_lo)
        if bpm_hi is not None:
            where.append("bpm<=?"); args.append(bpm_hi)
        with _con(w) as c:
            n = c.execute(f"SELECT count(*) FROM samples WHERE {' AND '.join(where)}", args).fetchone()[0]
            rows = c.execute(f"SELECT rowid,* FROM samples WHERE {' AND '.join(where)} "
                             f"ORDER BY prio, pack, path LIMIT ? OFFSET ?", args + [limit, offset]).fetchall()
        res.append((n, [_row(r, w) for r in rows]))
    total = sum(n for n, _ in res)
    items = [x for _, rs in res for x in rs]
    items.sort(key=lambda d: (not d["own"], d.get("prio") or 9))
    return {"total": total, "items": items[:limit]}


def _vec(r):
    v = []
    for k in FEATS:
        x = r[k]
        if x is None:
            v.append(None)
        elif k in ("centroid", "f0", "dur"):
            v.append(math.log(max(float(x), 1e-3)))
        else:
            v.append(float(x))
    return v


def similar(sid, limit=24):
    which, rid = sid[0], int(sid[1:])
    with _con(which) as c:
        ref = c.execute("SELECT rowid,* FROM samples WHERE rowid=?", (rid,)).fetchone()
    if not ref:
        return {"items": []}
    typ = ref["type"]
    rows = []
    for w in "so":
        with _con(w) as c:
            rows += [(w, r) for r in c.execute("SELECT rowid,* FROM samples WHERE type=? AND (flags IS NULL OR flags NOT LIKE '%unreadable%')", (typ,))
                     if typ not in ("stem", "melody loop", "drum loop") or not ref["part"] or r["part"] == ref["part"]]
    vecs = [_vec(r) for _, r in rows]
    arr = np.array([[np.nan if x is None else x for x in v] for v in vecs], dtype=float)
    sd = np.nanstd(arr, axis=0)
    sd[~np.isfinite(sd) | (sd < 1e-6)] = 1.0
    rv = np.array([np.nan if x is None else x for x in _vec(ref)], dtype=float)
    wts = np.array([1.5, 1.0, 1.0, 0.5, 1.5 if typ in ("808", "bass") else 0.0, 0.3])
    scored = []
    for (w, r), v in zip(rows, arr):
        if w == which and r["rowid"] == rid:
            continue
        m = ~np.isnan(v) & ~np.isnan(rv)
        if not m.any():
            continue
        d = float(np.sqrt(np.sum(wts[m] * ((v[m] - rv[m]) / sd[m]) ** 2) / max(wts[m].sum(), 1e-6)))
        if ref["bpm"] and r["bpm"]:
            d += 0.8 * abs(math.log(float(r["bpm"]) / float(ref["bpm"])))
        if ref["key"] and r["key"] and ref["key"] != r["key"]:
            d += 0.25
        scored.append((d, w, r))
    scored.sort(key=lambda t: t[0])
    out = []
    for d, w, r in scored[:limit]:
        x = _row(r, w)
        x["dist"] = round(d, 3)
        out.append(x)
    return {"ref": _row(ref, which), "items": out}


# ---- ingest (your own recordings -> own.db; never used as composer source) ----
def ingest_file(path, copy=True, log=print):
    """Copy an audio file into ~/Samples/Recorded and index it into own.db. Returns the stored path."""
    path = os.path.abspath(path)
    if not path.lower().endswith(AUDIO_EXT):
        raise ValueError("not an audio file")
    dest = path
    if copy and not path.startswith(os.path.realpath(REC_ROOT) + os.sep):
        day = time.strftime("%Y-%m-%d")
        d = os.path.join(REC_ROOT, day)
        os.makedirs(d, exist_ok=True)
        dest = os.path.join(d, re.sub(r"[^\w .()+-]", "_", os.path.basename(path)))
        if os.path.exists(dest) and os.path.getsize(dest) != os.path.getsize(path):
            stem, ext = os.path.splitext(dest)
            dest = f"{stem}_{int(time.time())}{ext}"
        if not os.path.exists(dest):
            shutil.copy2(path, dest)
    _index_own(dest)
    return dest


def _index_own(p):
    _con("o").close()                       # make sure the DB exists
    con = sqlite3.connect(OWN_DB)
    con.executescript(C.SCHEMA)
    st = os.stat(p)
    typ, part, grp = C.classify(p)
    name = os.path.basename(p)
    rec = dict(path=p, pack="Recorded (own)", source="Recorded", prio=0, type=typ, part=part, grp=grp,
               bpm=C.parse_bpm(name), key=C.parse_key(name), key_src="filename", size=st.st_size,
               mtime=st.st_mtime, indexed=time.time(), flags="own")
    try:
        a = C.analyze(p, typ)
        dk = a.pop("det_key", None)
        if rec["key"] is None and dk:
            rec["key"], rec["key_src"] = dk, "detected"
        rec.update(a)
    except Exception as e:
        rec["flags"] = f"own,unreadable:{type(e).__name__}"
    con.execute(f"INSERT OR REPLACE INTO samples({','.join(rec)}) VALUES({','.join('?' * len(rec))})", list(rec.values()))
    con.commit()
    con.close()


def find_h6():
    """Mounted H6 card/USB volumes: any /media|/run/media mount holding a ZOOM H6-style folder layout."""
    out = []
    for base in ("/media/nsai", "/run/media/nsai"):
        if not os.path.isdir(base):
            continue
        for v in os.listdir(base):
            root = os.path.join(base, v)
            if any(os.path.isdir(os.path.join(root, x)) for x in ("STEREO", "FOLDER01", "FOLDER02", "H6", "MONO")) or "H6" in v.upper() or "ZOOM" in v.upper():
                out.append(root)
    return out


def import_h6(log=print):
    vols = find_h6()
    if not vols:
        log("no H6 volume mounted. On the H6: Menu > USB > SD Card Reader, plug in, then run again.")
        return 0
    n = 0
    for v in vols:
        for d, _, files in os.walk(v):
            for f in sorted(files):
                if f.lower().endswith(".wav") and not f.startswith("._"):
                    p = os.path.join(d, f)
                    dest_dir = os.path.join(REC_ROOT, "H6")
                    os.makedirs(dest_dir, exist_ok=True)
                    dest = os.path.join(dest_dir, f)
                    if os.path.exists(dest) and os.path.getsize(dest) == os.path.getsize(p):
                        continue
                    shutil.copy2(p, dest)
                    _index_own(dest)
                    n += 1
                    log(f"  imported {f}")
    log(f"H6 import: {n} new file(s) -> {REC_ROOT}/H6 (tagged own, never used as source)")
    return n


def reindex_recorded(log=print):
    n = 0
    if os.path.isdir(REC_ROOT):
        for d, _, files in os.walk(REC_ROOT):
            for f in sorted(files):
                if f.lower().endswith(AUDIO_EXT) and not f.startswith("._"):
                    _index_own(os.path.join(d, f)); n += 1
    log(f"re-indexed {n} recording(s) in {REC_ROOT}")
    return n


# ---- HTTP ----
def tailscale_ip():
    try:
        return subprocess.run(["tailscale", "ip", "-4"], capture_output=True, text=True, timeout=5).stdout.split()[0]
    except Exception:
        return None


class H(BaseHTTPRequestHandler):
    server_version = "copro-library"

    def log_message(self, *a):
        pass

    def _send(self, code, body, ctype="application/json"):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)

    def _js(self, obj, code=200):
        self._send(code, json.dumps(obj, default=str).encode())

    def _file(self, p, ctype, download=None):
        size = os.path.getsize(p)
        start, end, code = 0, size - 1, 200
        rng = self.headers.get("Range")
        if rng and (m := re.fullmatch(r"bytes=(\d*)-(\d*)", rng.strip())):
            if m.group(1):
                start = int(m.group(1))
                end = int(m.group(2)) if m.group(2) else size - 1
            elif m.group(2):
                start = max(0, size - int(m.group(2)))
            end = min(end, size - 1)
            code = 206
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(end - start + 1))
        if download:
            self.send_header("Content-Disposition", f"attachment; filename*=UTF-8''{quote(download)}")
        if code == 206:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        self.end_headers()
        try:
            with open(p, "rb") as f:
                f.seek(start)
                left = end - start + 1
                while left > 0:
                    b = f.read(min(1 << 18, left))
                    if not b:
                        break
                    self.wfile.write(b)
                    left -= len(b)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def do_GET(self):
        u = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        try:
            if u.path in ("/", "/index.html"):
                src = os.path.join(os.path.dirname(os.path.abspath(__file__)), "library.html")
                return self._send(200, open(src, "rb").read(), "text/html; charset=utf-8")
            if u.path == "/api/facets":
                return self._js(facets())
            if u.path == "/api/search":
                f = lambda k: float(q[k]) if q.get(k) else None
                return self._js(search(q.get("q", ""), q.get("type", ""), q.get("pack", ""), q.get("key", ""),
                                       f("bpm_lo"), f("bpm_hi"), q.get("own", ""), min(int(q.get("limit", 60)), 200), int(q.get("offset", 0))))
            if u.path == "/api/similar":
                return self._js(similar(q["id"], min(int(q.get("limit", 24)), 60)))
            if u.path in ("/audio", "/dl"):
                p = _path_of(q.get("id", "x0"))
                if not p:
                    return self._js({"error": "not found"}, 404)
                ct = {"wav": "audio/wav", "aif": "audio/aiff", "aiff": "audio/aiff", "flac": "audio/flac", "mp3": "audio/mpeg",
                      "ogg": "audio/ogg", "mid": "audio/midi", "midi": "audio/midi"}.get(p.rsplit(".", 1)[-1].lower(), "application/octet-stream")
                return self._file(p, ct, os.path.basename(p) if u.path == "/dl" else None)
            return self._js({"error": "not found"}, 404)
        except (KeyError, ValueError, IndexError) as e:
            return self._js({"error": f"bad request: {e}"}, 400)

    def do_POST(self):
        u = urlparse(self.path)
        try:
            if u.path == "/api/upload":
                name = os.path.basename(self.headers.get("X-Filename", "upload.wav"))
                n = int(self.headers.get("Content-Length", 0))
                if not name.lower().endswith(AUDIO_EXT) or n <= 0 or n > MAX_UPLOAD:
                    return self._js({"error": "audio files only, up to 200 MB"}, 400)
                tdir = os.path.join("/tmp/opencode", "uploads", str(int(time.time() * 1000)))
                os.makedirs(tdir, exist_ok=True)
                tmp = os.path.join(tdir, re.sub(r"[^\w .()+-]", "_", name))
                left = n
                with open(tmp, "wb") as f:
                    while left > 0:
                        b = self.rfile.read(min(1 << 18, left))
                        if not b:
                            break
                        f.write(b); left -= len(b)
                dest = ingest_file(tmp, copy=True)
                os.unlink(tmp)
                os.rmdir(tdir)
                return self._js({"ok": True, "stored": os.path.relpath(dest, HOME)})
            return self._js({"error": "not found"}, 404)
        except Exception as e:
            return self._js({"error": f"{type(e).__name__}: {e}"}, 500)


def serve(host=None, port=PORT):
    host = host or tailscale_ip()
    if not host:
        print("tailscale IP not found; pass --host 127.0.0.1 for local-only", file=sys.stderr)
        return 1
    os.makedirs(REC_ROOT, exist_ok=True)
    srv = ThreadingHTTPServer((host, port), H)
    print(f"copro-library on http://{host}:{port}  (own recordings: {REC_ROOT})", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0
