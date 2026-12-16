#!/usr/bin/env python3
"""Generate the BeatLab Ardour route templates (vocal chains + FX buses) with ardour9-lua."""
import os
import shutil
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ardlib as A
import chains as C
from chains import *   # noqa
from plugdb import P

DEST = os.path.expanduser("~/.config/ardour9/route_templates")
COMPS = "http://lsp-plug.in/plugins/lv2/compressor_stereo"
LIMS = "http://lsp-plug.in/plugins/lv2/limiter_stereo"


def buses():
    B_ = []
    B_.append(("BUS PLATE VERB WET",
               "Send/return plate reverb. Create aux sends to this bus. 1.6 s plate, dark top, 100% wet.",
               [P(PLATE, dry_level=0, early_level=100, algorithm=1, width=120, predelay=20, decay=1.6, low_cut=200, high_cut=9000, early_damp=9000)]))
    B_.append(("BUS HALL VERB WET",
               "Big hall return for choruses / ad-libs. 2.8 s decay, 100% wet.",
               [P(HALL, dry_level=0, early_level=50, late_level=100, size=36, width=120, delay=25, diffuse=90, low_cut=200,
                  low_xo=500, low_mult=1.0, high_cut=7500, high_xo=5000, high_mult=0.5, spin=3.0, wander=15, decay=2.8,
                  early_send=20, modulation=15)]))
    B_.append(("BUS DELAY PINGPONG WET",
               "Send/return ping-pong tape delay, 100% wet. Set BPM in the plugin to your project tempo (default 140).",
               [P(VDELAY, subdiv=4, time_l=3, time_r=5, feedback=0.42, amount=1.0, mix_mode=1, medium=1, dry=0.0, width=1.0, timing=0, bpm=140),
                eq(("hp", 250, 1), ("lp", 7000, 1))]))
    B_.append(("BUS BEAT GLUE",
               "Gentle 2:1 glue compression + tape warmth on the whole beat. Put drums/808/music through it.",
               [P(COMPS, cm=0, al=lin(-16), at=30, rt=160, cr=2, kn=0.6, mk=lin(2.0), scm=1),
                tape(0.35, 15000, 0.0, 0.1, lvl_in=0.8)]))
    B_.append(("BUS PARALLEL SMASH",
               "New-York style parallel compression: crushing 10:1. Send drums here and blend underneath.",
               [P(COMPS, cm=0, al=lin(-26), at=3, rt=70, cr=10, kn=0.3, mk=lin(8.0), scm=1),
                sat(3.0, 1.0)]))
    B_.append(("BUS LOFI SQUASH",
               "Dusty lo-fi bus: 8 kHz top cut, tape, crush. Beat or sample bus for boom bap.",
               [eq(("hp", 60, 1), ("lp", 8000, 1), ("bell", 2500, -2.0, 1.0)),
                tape(1.0, 8500, 0.25, 0.5, slow=1, lvl_in=0.8),
                crusher(13, 1, 0.5)]))
    B_.append(("BUS LOUD MASTER LIMITER",
               "Loud preview master chain: EQ tilt, 2:1 glue, saturation, Calf brickwall limiter at -1.4 dB.",
               [eq(("hp", 25, 1), ("ls", 90, 1.0), ("hs", 10000, 1.5)),
                P(COMPS, cm=0, al=lin(-14), at=25, rt=140, cr=2, kn=0.6, mk=lin(1.5), scm=1),
                sat(1.8, 0.25),
                P("http://calf.sourceforge.net/plugins/Limiter", limit=0.85, attack=3.0, release=60.0, asc=1, level_in=lin(3.0), auto_level=0)]))
    return B_


def master_chain():
    return [i for n, d, i in buses() if n == "BUS LOUD MASTER LIMITER"][0]


def build():
    os.makedirs(DEST, exist_ok=True)
    gains = C.gains()
    work = "/tmp/opencode/tpl/mk"
    shutil.rmtree(work, ignore_errors=True)
    jobs = []
    for name, desc, items in C.chains():
        jobs.append(dict(name=name, desc=desc, items=items, bus=False, gain=gains.get(name, 0.0)))
    for name, desc, items in buses():
        jobs.append(dict(name=name, desc=desc, items=items, bus=True, gain=0.0))
    # purge old BeatLab templates
    for f in os.listdir(DEST):
        if f.startswith(("VOX ", "BUS ")):
            p = os.path.join(DEST, f)
            shutil.rmtree(p) if os.path.isdir(p) else os.remove(p)
    body = [f'local ok = create_session({A.lua_str(work)}, "mk", 48000)']
    for j in jobs:
        path = os.path.join(DEST, j["name"] + ".template")
        if j["bus"]:
            body.append(f'''do
  local r = Session:new_audio_route(2, 2, ARDOUR.RouteGroup(), 1, {A.lua_str(j["name"])}, ARDOUR.PresentationInfo.Flag.AudioBus, ARDOUR.PresentationInfo.max_order):front()
  add_chain(r, {A.lua_val(j["items"])})
  log("saved", {A.lua_str(j["name"])}, tostring(r:save_as_template({A.lua_str(path)}, {A.lua_str(j["name"])}, {A.lua_str(j["desc"])})))
end''')
        else:
            body.append(f'''do
  local r = Session:new_audio_track(1, 2, ARDOUR.RouteGroup(), 1, {A.lua_str(j["name"])}, ARDOUR.PresentationInfo.max_order, ARDOUR.TrackMode.Normal, true):front()
  add_chain(r, {A.lua_val(j["items"])})
  r:gain_control():set_value(ARDOUR.DSP.dB_to_coefficient({j["gain"]}), PBD.GroupControlDisposition.NoGroup)
  log("saved", {A.lua_str(j["name"])}, tostring(r:save_as_template({A.lua_str(path)}, {A.lua_str(j["name"])}, {A.lua_str(j["desc"])})))
end''')
    log = A.run_lua("\n".join(body), timeout=900)
    bad = [l for l in log.splitlines() if l.startswith("saved") and not l.rstrip().endswith("0")]
    n = sum(1 for l in log.splitlines() if l.startswith("saved"))
    print(f"saved {n} templates to {DEST}; failures: {bad}")


if __name__ == "__main__":
    build()
