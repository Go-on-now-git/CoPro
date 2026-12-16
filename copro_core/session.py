"""Build CoPro Ardour 9 sessions headlessly (ardour9-lua + XML region/marker injection)."""
import os
import re
import shutil
import subprocess
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "beatlab"))
import ardlib as A          # noqa: E402
import build_chains as BC   # noqa: E402
import plugdb               # noqa: E402
from chains import VDELAY   # noqa: E402

SR = 48000
TPS = A.SUPER // SR          # superclock ticks per sample
RT = os.path.expanduser("~/.config/ardour9/route_templates")
COL = {"KICK": 0xE8505BFF, "DRUMS": 0xD9434FFF, "HATS": 0xF2A33AFF, "808": 0x8E5BE8FF, "BASS": 0x8E5BE8FF,
       "CHORDS": 0x3FB6A8FF, "MELODY": 0x4C9BEAFF, "COUNTER": 0x6FB7F2FF, "PERC": 0xF2C94CFF, "FX": 0x9AA0A6FF,
       "VINYL": 0x6B6F76FF, "REC": 0xE53935FF, "BEAT BUS": 0xF2B01EFF, "LEAD VOX": 0xFF4FA3FF, "ADLIBS": 0xFF8FC8FF,
       "LEAD DBL": 0xE0408FFF, "ADLIB LR": 0xFFA6D2FF, "BG HARM": 0xD28CFFFF,
       "PLATE": 0x5CE1E6FF, "DELAY": 0x7CE15CFF, "DRUMLOOP": 0xC9734AFF}
SENDS = {"MELODY": [("PLATE", -15), ("DELAY", -24)], "COUNTER": [("PLATE", -13), ("DELAY", -20)],
         "CHORDS": [("PLATE", -20)], "DRUMS": [("PLATE", -26)]}


# vocal stack: (name, template or None=lead, pan 0=L .5=C 1=R, fader dB, colour key, plate send dB, delay send dB)
VOX_STACK = [("LEAD VOX", None, 0.5, 0, "LEAD VOX", -14, -17),
             ("LEAD DBL L", None, 0.0, -7, "LEAD DBL", -18, -99), ("LEAD DBL R", None, 1.0, -7, "LEAD DBL", -18, -99),
             ("ADLIBS", "VOX 10 WIDE ADLIBS", 0.5, 0, "ADLIBS", -9, -12),
             ("ADLIB L", "VOX 10 WIDE ADLIBS", 0.0, -3, "ADLIB LR", -9, -12), ("ADLIB R", "VOX 10 WIDE ADLIBS", 1.0, -3, "ADLIB LR", -9, -12),
             ("BG HARM L", "VOX 10 WIDE ADLIBS", 0.0, -9, "BG HARM", -12, -99), ("BG HARM R", "VOX 10 WIDE ADLIBS", 1.0, -9, "BG HARM", -12, -99)]


def lua_session(d, name, bpm, stems, lead):
    idx = plugdb.db()[VDELAY]["bpm"]["i"]
    L = [f'create_session({A.lua_str(d)}, {A.lua_str(name)}, {SR})', f'''
local tm = Temporal.TempoMap.write_copy()
tm:set_tempo(Temporal.Tempo({bpm}, {bpm}, 4), Temporal.timepos_t(0))
Temporal.TempoMap.update(tm)
local function color(r, c) pcall(function() r:presentation_info_ptr():set_color(c) end) end
local function tpl(n, nm)
  local l = Session:new_route_from_template(1, ARDOUR.PresentationInfo.max_order, {A.lua_str(RT)} .. "/" .. n .. ".template", nm, ARDOUR.PlaylistDisposition.NewPlaylist)
  return l:front()
end
local function route_to(src, dst)
  local o = src:output()
  o:disconnect_all(nil)
  for c = 0, 1 do o:connect(o:audio(c), dst:input():audio(c):name(), nil) end
end
local function send(from, bus, db)
  local l = ARDOUR.RouteListPtr(); l:push_back(from)
  Session:add_internal_sends(bus, ARDOUR.Placement.PostFader, l)
  for i = 0, 40 do
    local p = from:nth_processor(i)
    if p:isnil() then break end
    local s = p:to_send()
    if not s:isnil() and tostring(p:display_name()):find(tostring(bus:name()), 1, true) then
      s:gain_control():set_value(ARDOUR.DSP.dB_to_coefficient(db), PBD.GroupControlDisposition.NoGroup)
    end
  end
end
local R = {{}}
-- REC: record-only mono track at the very top (no output); armed + input-linked by the "CoPro: REC track + take setup" action
R["REC"] = Session:new_audio_track(1, 2, ARDOUR.RouteGroup(), 1, "REC", ARDOUR.PresentationInfo.max_order, ARDOUR.TrackMode.Normal, true):front()
color(R["REC"], {COL["REC"]})
R["REC"]:output():disconnect_all(nil)''']
    # vocal stack directly under REC: lead + doubles L/R, adlibs + L/R, backing harmonies L/R (all hard-panned L/R, same mic as REC)
    L.append('local MIC = "system:capture_1"\nR["REC"]:input():audio(0):connect(MIC)')
    for nm, tp, pan, db, ck, pdb, ddb in VOX_STACK:
        t = A.lua_str(tp) if tp else A.lua_str(lead)
        L.append(f'R[{A.lua_str(nm)}] = tpl({t}, {A.lua_str(nm)}); color(R[{A.lua_str(nm)}], {COL[ck]})')
        L.append(f'R[{A.lua_str(nm)}]:input():disconnect_all(nil); R[{A.lua_str(nm)}]:input():audio(0):connect(MIC)')
        if db:
            L.append(f'R[{A.lua_str(nm)}]:gain_control():set_value(ARDOUR.DSP.dB_to_coefficient({db}), PBD.GroupControlDisposition.NoGroup)')
        if pan != 0.5:
            L.append(f'pcall(function() R[{A.lua_str(nm)}]:pan_azimuth_control():set_value({pan}, PBD.GroupControlDisposition.NoGroup) end)')
    for st in stems:
        L.append(f'R[{A.lua_str(st)}] = Session:new_audio_track(2, 2, ARDOUR.RouteGroup(), 1, {A.lua_str(st)}, '
                 f'ARDOUR.PresentationInfo.max_order, ARDOUR.TrackMode.Normal, true):front(); color(R[{A.lua_str(st)}], {COL.get(st, 0x888888FF)})')
    L.append(f'''
R["BEAT BUS"] = tpl("BUS BEAT GLUE", "BEAT BUS"); color(R["BEAT BUS"], {COL["BEAT BUS"]})
R["PLATE"] = tpl("BUS PLATE VERB WET", "PLATE VERB"); color(R["PLATE"], {COL["PLATE"]})
R["DELAY"] = tpl("BUS DELAY PINGPONG WET", "DELAY"); color(R["DELAY"], {COL["DELAY"]})
do local dp = find_proc(R["DELAY"], "Calf Vintage Delay"); if dp then ARDOUR.LuaAPI.set_processor_param(dp, {idx}, {bpm}) end end
''')
    for nm, tp, pan, db, ck, pdb, ddb in VOX_STACK:
        if pdb > -90:
            L.append(f'send(R[{A.lua_str(nm)}], R["PLATE"], {pdb})')
        if ddb > -90:
            L.append(f'send(R[{A.lua_str(nm)}], R["DELAY"], {ddb})')
    for st in stems:
        L.append(f'route_to(R[{A.lua_str(st)}], R["BEAT BUS"])')
        for bus, dbv in SENDS.get(st, []):
            L.append(f'send(R[{A.lua_str(st)}], R[{A.lua_str(bus)}], {dbv})')
    L.append(f'''
local m = Session:master_out()
add_chain(m, {A.lua_val(list(reversed(BC.master_chain())))})
Session:save_state("")''')
    return "\n".join(L)


def inject(xml, track, fname, mono, spans, nid):
    chans = [0, 0] if mono else [0, 1]
    sids, lines = [], []
    for ch in chans:
        lines.append(f'    <Source name="{fname}" take-id="" type="audio" flags="" id="{nid}" natural-position="a0" '
                     f'channel="{ch}" origin="" gain="1"/>')
        sids.append(nid)
        nid += 1
    if "<Sources/>" in xml:
        xml = xml.replace("<Sources/>", "<Sources>\n" + "\n".join(lines) + "\n  </Sources>", 1)
    else:
        xml = xml.replace("  </Sources>", "\n".join(lines) + "\n  </Sources>", 1)
    srcs = " ".join(f'source-{i}="{s}"' for i, s in enumerate(sids))
    msrcs = " ".join(f'master-source-{i}="{s}"' for i, s in enumerate(sids))
    regs = ""
    for k, (a, b, label) in enumerate(spans):
        pos, ln = a * TPS, (b - a) * TPS
        regs += (f'<Region name="{track} {label}" muted="0" opaque="1" locked="0" video-locked="0" automatic="0" '
                 f'whole-file="0" import="0" external="1" sync-marked="0" left-of-split="0" right-of-split="0" hidden="0" '
                 f'position-locked="0" valid-transients="0" start="a{pos}" length="a{ln}@a{pos}" position="a{pos}" '
                 f'sync-position="a0" ancestral-start="a0" ancestral-length="a0@a0" stretch="1" shift="1" layering-index="0" '
                 f'tags="" contents="0" rgroup="0" envelope-active="0" default-fade-in="0" default-fade-out="0" '
                 f'fade-in-active="1" fade-out-active="1" scale-amplitude="1" id="{nid}" type="audio" first-edit="nothing" '
                 f'{srcs} {msrcs} channels="{len(sids)}"/>')
        nid += 1
    pat = re.compile(r'(<Playlist id="\d+" name="%s(?:\.\d+)?" type="audio"[^>]*?)(/>|>)' % re.escape(track))
    m = pat.search(xml)
    assert m, f"playlist for {track} not found"
    if m.group(2) == "/>":
        xml = xml[:m.start()] + m.group(1) + ">" + regs + "</Playlist>" + xml[m.end():]
    else:
        xml = xml[:m.end()] + regs + xml[m.end():]
    return xml, nid


def spans_for(song, part_names, n, step_n):
    """Region spans: merged runs of sections in which the part has events (+ tails)."""
    secs = song["sections"]
    evs = []
    for p in part_names:
        evs += song["parts"].get(p, [])
    act = []
    for s in secs:
        a, b = s["start"] * 16, (s["start"] + s["bars"]) * 16
        if any(a - 0.5 <= e[6] < b for e in evs):
            act.append([s["start"], s["start"] + s["bars"], s["label"]])
    runs = []
    for a, b, lab in act:
        if runs and runs[-1][1] == a:
            runs[-1][1] = b
            runs[-1][3].append(lab)
        else:
            runs.append([a, b, lab, [lab]])
    out = []
    bar_n = 16 * step_n
    for i, (a, b, lab, labs) in enumerate(runs):
        s0 = max(0, int(a * bar_n - 0.06 * SR))
        if out:
            s0 = max(s0, out[-1][1])
        e0 = int(b * bar_n + bar_n)
        if i + 1 < len(runs):
            e0 = min(e0, int(runs[i + 1][0] * bar_n - 0.06 * SR))
        e0 = min(e0, n)
        name = labs[0] if len(labs) == 1 else f"{labs[0]}-{labs[-1]}"
        out.append((s0, e0, name))
    return out


def spans_from_song(song, stem, n):
    step_n = 60.0 / song["bpm"] / 4.0 * SR
    parts = {"808": ["BASS"], "BASS": ["BASS"], "VINYL": None}.get(stem, [stem])
    return [(0, n, "full")] if parts is None else spans_for(song, parts, n, step_n)


def markers_from_song(song):
    return [(s["label"], s["start"]) for s in song["sections"]]


def build(session_dir, name, bpm, stems, lead, n, markers=(), loop=None, muted=()):
    """stems: ordered {track: dict(file, mono, spans)}; audio files must already be (or later be) in
    interchange/<name>/audiofiles. markers: [(label, bar)]. loop: (a, b) samples."""
    order = list(stems)
    log = f"/tmp/opencode/copro/lua_{name}.log"
    os.makedirs("/tmp/opencode/copro", exist_ok=True)
    body = lua_session(session_dir, name, bpm, order, lead)
    for m in muted:
        body = body.replace('\nlocal m = Session:master_out()',
                            f'\nR[{A.lua_str(m)}]:mute_control():set_value(1, PBD.GroupControlDisposition.NoGroup)\nlocal m = Session:master_out()', 1)
    A.run_lua(body, log_path=log, timeout=600)
    ses = os.path.join(session_dir, f"{name}.ardour")
    xml = open(ses).read()
    nid = max(int(x) for x in re.findall(r'\bid="(\d+)"', xml)) + 100
    for st in order:
        sp = stems[st]["spans"]
        if sp:
            xml, nid = inject(xml, st, stems[st]["file"], stems[st]["mono"], sp, nid)
    xml = A.set_session_range(xml, n)
    locs = []
    for label, bar in markers:
        b = int(round(bar * 4 * 1920))
        locs.append(f'<Location id="{nid}" name="{label}" start="b{b}" end="b{b}" flags="IsMark" locked="0" timestamp="0" cue="0"/>')
        nid += 1
    if loop:
        locs.append(f'<Location id="{nid}" name="Loop" start="a{loop[0] * TPS}" end="a{loop[1] * TPS}" flags="IsAutoLoop,IsHidden" locked="0" timestamp="0" cue="0"/>')
    if locs:
        xml = xml.replace("</Locations>", "\n".join("    " + x for x in locs) + "\n  </Locations>", 1)
    open(ses, "w").write(xml)
    return ses


def export(session_dir, snapshot, out_wav):
    if os.path.exists(out_wav):
        os.remove(out_wav)
    r = subprocess.run([A.ARDOUR_EXPORT, "-b", "24", "-o", out_wav, session_dir, snapshot],
                       capture_output=True, text=True, timeout=600)
    if not os.path.exists(out_wav):
        raise RuntimeError("ardour export failed: " + (r.stderr or r.stdout)[-1200:])
    return out_wav


def copy_snapshot(build_dir, build_name, real_dir, snap_name):
    """Copy a freshly built session file into the real session dir as a new snapshot (never overwrites)."""
    dst = os.path.join(real_dir, f"{snap_name}.ardour")
    if os.path.exists(dst):
        raise FileExistsError(dst)
    shutil.copy(os.path.join(build_dir, f"{build_name}.ardour"), dst)
    pd = os.path.join(build_dir, "plugins")
    if os.path.isdir(pd):
        for root, dirs, files in os.walk(pd):
            rel = os.path.relpath(root, build_dir)
            os.makedirs(os.path.join(real_dir, rel), exist_ok=True)
            for f in files:
                t = os.path.join(real_dir, rel, f)
                if not os.path.exists(t):
                    shutil.copy(os.path.join(root, f), t)
    return dst
