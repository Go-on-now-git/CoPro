#!/usr/bin/env python3
"""Helpers for building Ardour sessions / route templates headlessly.

Pipeline: python writes a Lua script -> ardour9-lua (dummy engine) builds the
session or template -> python post-processes the XML (regions, ranges) ->
ardour9-export renders it for verification.
"""
import os
import re
import subprocess

ARDOUR_LUA = os.path.expanduser("~/.local/bin/ardour9-lua")
ARDOUR_EXPORT = os.path.expanduser("~/.local/bin/ardour9-export")
SUPER = 282240000          # superclock ticks per second in Ardour 9


def lua_str(s):
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'


def lua_val(v):
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return repr(float(v)) if isinstance(v, float) else str(v)
    if isinstance(v, str):
        return lua_str(v)
    if isinstance(v, (list, tuple)):
        return "{" + ",".join(lua_val(x) for x in v) + "}"
    if isinstance(v, dict):
        return "{" + ",".join(f"[{lua_val(k)}]={lua_val(x)}" for k, x in v.items()) + "}"
    raise TypeError(v)


LUA_PRELUDE = r'''
local LOGF = io.open(%(log)s, "w")
local function log(...) LOGF:write(table.concat({...}, " ") .. "\n"); LOGF:flush() end
AudioEngine:set_backend("None (Dummy)", "", ""); AudioEngine:start(false)

-- find a processor on a route by display name
local function find_proc(rt, name)
  for i = 0, 60 do
    local p = rt:nth_processor(i)
    if p:isnil() then return nil end
    if tostring(p:display_name()) == name then return p end
  end
end

-- Insert plugins (uri, {paramIndex=value}) before the Fader, in the given order.
local STD = {Recorder=1, Player=1, TriggerBox=1, Polarity=1, Trim=1, Fader=1, Meter=1, ["main outs"]=1, Return=1, Send=1, Amp=1}
local function is_std(n) return STD[n] ~= nil or n:sub(1, 7) == "latcomp" or n:sub(1, 6) == "meter-" end

local function add_chain(rt, chain)
  local pnames = {}
  for k, item in ipairs(chain) do
    local p = ARDOUR.LuaAPI.new_plugin(Session, item.uri, ARDOUR.PluginType.LV2, "")
    if p:isnil() then error("plugin not found: " .. item.uri) end
    rt:add_processor_by_index(p, 0, nil, true)
    pnames[k] = tostring(p:display_name())
  end
  local all = {}
  for i = 0, 80 do
    local p = rt:nth_processor(i)
    if p:isnil() then break end
    all[#all + 1] = p
  end
  local used, pl = {}, {}
  for k, nm in ipairs(pnames) do
    for i, p in ipairs(all) do
      if not used[i] and tostring(p:display_name()) == nm then used[i] = true; pl[k] = p; break end
    end
  end
  local fader_i
  for i, p in ipairs(all) do if tostring(p:display_name()) == "Fader" then fader_i = i end end
  local order = ARDOUR.ProcessorList()
  for i = 1, fader_i - 1 do if not used[i] then order:push_back(all[i]) end end
  for k = 1, #pl do order:push_back(pl[k]) end
  order:push_back(all[fader_i])
  for i = fader_i + 1, #all do if not used[i] then order:push_back(all[i]) end end
  rt:reorder_processors(order, nil)
  for k, item in ipairs(chain) do
    for idx, val in pairs(item.params or {}) do
      ARDOUR.LuaAPI.set_processor_param(pl[k], idx, val)
    end
    if item.active == false then pl[k]:deactivate() end
  end
end
'''


def run_lua(body, log_path="/tmp/opencode/tpl/lua.log", timeout=600):
    script = (LUA_PRELUDE % {"log": lua_str(log_path)}) + "\n" + body + '\nlog("LUA_DONE")\n'
    path = "/tmp/opencode/tpl/_run.lua"
    os.makedirs(os.path.dirname(path), exist_ok=True)
    open(path, "w").write(script)
    if os.path.exists(log_path):
        os.remove(log_path)
    r = subprocess.run([ARDOUR_LUA, path], capture_output=True, text=True, timeout=timeout)
    log = open(log_path).read() if os.path.exists(log_path) else ""
    if "LUA_DONE" not in log:
        raise RuntimeError(f"lua failed rc={r.returncode}\nlog:\n{log}\n{r.stderr[-1500:]}")
    return log


def inject_region(xml, track_name, wav_files, length_samples, sample_rate=48000,
                  start_samples=0, region_name=None, next_id=None, chans=None, starts=None):
    """Put whole-file region(s) onto an audio track's playlist.

    wav_files: list of 1 or 2 file names (relative to the session audiofiles dir), one per
    track channel.  chans: optional per-file channel index inside the file (use [0, 1] with
    the same name twice for one stereo WAV).  starts: optional list of start positions
    (samples); the sources are shared and one region is created per start.
    Returns (new_xml, next_id).
    """
    if next_id is None:
        next_id = max(int(x) for x in re.findall(r'\bid="(\d+)"', xml)) + 100
    chans = chans or [0] * len(wav_files)
    starts = starts if starts is not None else [start_samples]
    sids, lines = [], []
    for f, ch in zip(wav_files, chans):
        sid = next_id
        next_id += 1
        lines.append(
            f'    <Source name="{f}" take-id="" type="audio" flags="" id="{sid}" '
            f'natural-position="a0" channel="{ch}" origin="" gain="1"/>')
        sids.append(sid)
    if "<Sources/>" in xml:
        xml = xml.replace("<Sources/>", "<Sources>\n" + "\n".join(lines) + "\n  </Sources>", 1)
    else:
        xml = xml.replace("  </Sources>", "\n".join(lines) + "\n  </Sources>", 1)
    ticks = length_samples * (SUPER // sample_rate)
    nm = region_name or track_name
    srcs = " ".join(f'source-{i}="{s}"' for i, s in enumerate(sids))
    msrcs = " ".join(f'master-source-{i}="{s}"' for i, s in enumerate(sids))
    regions = ""
    for k, st in enumerate(starts):
        rid = next_id
        next_id += 1
        pos = st * (SUPER // sample_rate)
        regions += (
            f'<Region name="{nm}.{k + 1}" muted="0" opaque="1" locked="0" video-locked="0" automatic="0" '
            f'whole-file="0" import="0" external="1" sync-marked="0" left-of-split="0" '
            f'right-of-split="0" hidden="0" position-locked="0" valid-transients="0" '
            f'start="a0" length="a{ticks}@a{pos}" position="a{pos}" sync-position="a0" '
            f'ancestral-start="a0" ancestral-length="a0@a0" stretch="1" shift="1" '
            f'layering-index="0" tags="" contents="0" rgroup="0" envelope-active="0" '
            f'default-fade-in="0" default-fade-out="0" fade-in-active="1" fade-out-active="1" '
            f'scale-amplitude="1" id="{rid}" type="audio" first-edit="nothing" '
            f'{srcs} {msrcs} channels="{len(sids)}"/>')
    pat = re.compile(r'(<Playlist id="\d+" name="%s(?:\.\d+)?" type="audio"[^>]*?)(/>|>)' % re.escape(track_name))
    m = pat.search(xml)
    assert m, f"playlist for {track_name} not found"
    if m.group(2) == "/>":
        xml = xml[:m.start()] + m.group(1) + ">" + regions + "</Playlist>" + xml[m.end():]
    else:
        xml = xml[:m.end()] + regions + xml[m.end():]
    return xml, next_id


def set_session_range(xml, end_samples, start_samples=0, sample_rate=48000):
    ticks_s = start_samples * (SUPER // sample_rate)
    ticks_e = end_samples * (SUPER // sample_rate)
    loc = (f'<Location id="9001" name="session" start="a{ticks_s}" end="a{ticks_e}" '
           f'flags="IsSessionRange" locked="0" timestamp="0" cue="0"/>')
    if re.search(r'<Location [^>]*IsSessionRange', xml):
        xml = re.sub(r'<Location [^>]*IsSessionRange[^>]*/>', loc, xml, count=1)
    else:
        if "<Locations/>" in xml:
            xml = xml.replace("<Locations/>", f"<Locations>\n    {loc}\n  </Locations>", 1)
        else:
            xml = xml.replace("<Locations>", f"<Locations>\n    {loc}", 1)
    return xml


def export_session(session_dir, name, out_wav, bits=24, timeout=900):
    if os.path.exists(out_wav):
        os.remove(out_wav)
    r = subprocess.run([ARDOUR_EXPORT, "-b", str(bits), "-o", out_wav, session_dir, name],
                       capture_output=True, text=True, timeout=timeout)
    if not os.path.exists(out_wav):
        raise RuntimeError("export failed: " + r.stderr[-800:])
    return out_wav
