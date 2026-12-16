"""Add the vocal stack (REC, lead + doubles L/R, adlibs L/R, backing harmonies L/R) to an EXISTING CoPro/Ardour session.

Writes a NEW snapshot next to the old one; never touches the original .ardour (Ardour may have it open).
New CoPro sessions already get the stack at build time (session.py VOX_STACK).
"""
import os
import re
import shutil
import subprocess

LUA = os.path.expanduser("~/Studio/CoPro/ardour/copro_vox_stack.lua")
ARD = os.path.expanduser("~/.local/bin/ardour9-lua")
ORDER = ["Master", "REC", "LEAD VOX", "LEAD DBL L", "LEAD DBL R", "ADLIBS", "ADLIB L", "ADLIB R", "BG HARM L", "BG HARM R"]

RUN = r'''
CopRO_HEADLESS = true
AudioEngine:set_backend("None (Dummy)", "", ""); AudioEngine:start(false)
load_session(os.getenv("VOX_SRC"), os.getenv("VOX_NAME"))
local env = setmetatable({ardour = function() end}, {__index = _G})
local chunk = loadfile(os.getenv("VOX_LUA"), "t", env)
chunk(); env.factory()()
Session:save_state(os.getenv("VOX_OUT"), false, false, false, false, false)
print("VOX_SAVED")
'''


def reorder_xml(path):
    """Ardour reshuffles neighbours when presentation order is set from Lua; fix the order in the XML instead."""
    s = open(path).read()
    routes = [(m.start(), m.group(1)) for m in re.finditer(r'<Route [^>]*?name="([^"]+)"', s)]
    cur = {}
    for pos, nm in routes:
        m = re.search(r'<PresentationInfo order="(\d+)"', s[pos:pos + 900])
        if m:
            cur[nm] = int(m.group(1))
    want = [n for n in ORDER if n in cur] + sorted((n for n in cur if n not in ORDER), key=lambda n: cur[n])
    new = {n: i for i, n in enumerate(want)}
    out, last = [], 0
    for pos, nm in routes:
        m = re.search(r'<PresentationInfo order="(\d+)"', s[pos:pos + 900])
        if not m:
            continue
        a, b = pos + m.start(1), pos + m.end(1)
        out.append(s[last:a]); out.append(str(new[nm])); last = b
    out.append(s[last:])
    open(path, "w").write("".join(out))
    return want


def add_vox_stack(session_dir, snapshot=None, out_snapshot=None):
    session_dir = os.path.abspath(os.path.expanduser(session_dir))
    if snapshot is None:
        snapshot = next(f[:-7] for f in sorted(os.listdir(session_dir)) if f.endswith(".ardour") and not f.endswith(".bak"))
    out_snapshot = out_snapshot or f"{snapshot}-vox"
    dst = os.path.join(session_dir, out_snapshot + ".ardour")
    if os.path.exists(dst):
        raise FileExistsError(dst)
    tmp = f"/tmp/opencode/vox_{os.getpid()}"
    shutil.rmtree(tmp, ignore_errors=True)
    os.makedirs(tmp)
    subprocess.run(["cp", "-rs", session_dir + "/.", tmp], check=True)   # symlinked audio, real XML
    for f in os.listdir(tmp):
        if f.endswith((".ardour", ".bak", ".xml", ".pending", ".history")):
            os.remove(os.path.join(tmp, f))
    shutil.copy(os.path.join(session_dir, snapshot + ".ardour"), os.path.join(tmp, snapshot + ".ardour"))
    run = os.path.join(tmp, "_run.lua")
    open(run, "w").write(RUN)
    env = dict(os.environ, VOX_SRC=tmp, VOX_NAME=snapshot, VOX_OUT=out_snapshot, VOX_LUA=LUA)
    r = subprocess.run([ARD, run], env=env, capture_output=True, text=True, timeout=600)
    outp = os.path.join(tmp, out_snapshot + ".ardour")
    if "VOX_SAVED" not in r.stdout or not os.path.exists(outp):
        raise RuntimeError("vox stack failed:\n" + (r.stdout + r.stderr)[-1500:])
    order = reorder_xml(outp)
    shutil.copy(outp, dst)
    # plugin state files the new tracks created
    pd = os.path.join(tmp, "plugins")
    if os.path.isdir(pd):
        for root, _, files in os.walk(pd):
            for f in files:
                p = os.path.join(root, f)
                if os.path.islink(p):
                    continue
                t = os.path.join(session_dir, os.path.relpath(p, tmp))
                os.makedirs(os.path.dirname(t), exist_ok=True)
                if not os.path.exists(t):
                    shutil.copy(p, t)
    shutil.rmtree(tmp, ignore_errors=True)
    return dst, order
