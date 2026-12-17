"""copro CLI: new | vary | check | stems | list | styles."""
import argparse
import datetime as dt
import glob
import json
import os
import re
import shutil
import subprocess
import sys

import numpy as np
import soundfile as sf

from . import check as CK
from . import compose as C
from . import measure as M
from . import render as R
from . import session as SS
from . import styles as S
from . import theory as T
from . import sampler as SP

ROOT = os.path.expanduser("~/Music/CoPro")
ROOT_V2 = os.path.join(ROOT, "v2")
BUILD = "/tmp/opencode/copro/build"
SR = 48000
PART_SEED = {"drums": "drums", "kick": "drums", "hats": "hats", "808": "808", "bass": "808", "chords": "chords",
             "melody": "melody", "counter": "counter", "perc": "perc", "arrangement": "arrangement"}
STEM_OF_PART = {"KICK": "KICK", "DRUMS": "DRUMS", "HATS": "HATS", "BASS": None, "CHORDS": "CHORDS", "MELODY": "MELODY",
                "COUNTER": "COUNTER", "PERC": "PERC", "FX": "FX", "DRUMLOOP": "DRUMLOOP"}
ORDER = ["KICK", "DRUMS", "HATS", "DRUMLOOP", "808", "BASS", "CHORDS", "MELODY", "COUNTER", "PERC", "FX", "VINYL"]


def say(*a):
    print("[copro]", *a, flush=True)


def slug(s):
    return re.sub(r"[^A-Za-z0-9_-]+", "-", s).strip("-")[:60] or "beat"


def mmss(sec):
    return f"{int(sec // 60)}:{int(sec % 60):02d}"


def bar_time(bpm, bar):
    return bar * 4 * 60.0 / bpm


def load_meta(name_or_dir):
    d = name_or_dir
    if not os.path.isdir(d):
        d = os.path.join(ROOT_V2, name_or_dir)
        if not os.path.exists(os.path.join(d, "copro.json")):
            d = os.path.join(ROOT, name_or_dir)
    p = os.path.join(d, "copro.json")
    if not os.path.exists(p):
        return None, d
    return json.load(open(p)), d


def save_meta(d, meta):
    p = os.path.join(d, "copro.json")
    tmp = p + ".tmp"
    json.dump(meta, open(tmp, "w"), indent=1)
    os.replace(tmp, p)


def compose_from(meta, seeds, pin_loop=True):
    _, st = S.get(meta["style"])
    st = dict(st)
    st["name"] = meta["style"]
    if meta.get("engine") == "sample":
        loop = meta.get("loop", {}).get("grp") if pin_loop else None
        song, st, eng = SP.compose_v2(meta["style"], st, seeds, meta["bars"], key=meta.get("want_key"), loop=loop, log=say,
                                     name=meta["name"])
        return song, st, eng
    return C.compose(meta["style"], st, meta["bpm"], meta["key"], meta["bars"], seeds), st, None


def song_summary(song):
    bpm = song["bpm"]
    return dict(sections=[dict(label=s["label"], bar=s["start"] + 1, bars=s["bars"], time=mmss(bar_time(bpm, s["start"])))
                          for s in song["sections"]],
                progression=song["progression"], bridge_progression=song["bridge_progression"],
                instruments=song["instruments"], key=song["key"], bpm=bpm, bars=song["bars"],
                drops=[dict(at=mmss(a / 16 * 4 * 60 / bpm / 4), parts=p) for a, b, p in song["drops"]])


# ------------------------------------------------------------------ mastering
TONE_TARGET = {"gucci-trap": "hiphop", "migos-bounce": "hiphop", "memphis-hard": "hiphop", "drill": "hiphop",
               "cole-soul": "hiphop", "boom-bap": "hiphop", "trap-soul-rnb": "soul-rnb", "dnb": "dnb", "dub": "dub",
               "tech-house": "house", "west-coast": "funk", "roaring20s": "funk"}


def master_files(mix_wav, out_wav, out_mp3, style=None):
    x, sr = sf.read(mix_wav, dtype="float32", always_2d=True)
    if x.shape[1] == 1:
        x = np.repeat(x, 2, axis=1)
    tone = None
    tgt = TONE_TARGET.get(style or "")
    if tgt and os.environ.get("COPRO_TONE", "on") != "off":   # measured reference profile (profiles/<tgt>.json)
        from . import refprofile as RP
        x, tone = RP.tone_match(x, tgt, log=say)
    y, L, TP, gr = M.master(x)
    sf.write(out_wav, y, SR, subtype="PCM_24")
    r = M.ffmpeg_r128(out_wav)
    tries = 0
    while r["TP"] is not None and r["TP"] > -1.0 and tries < 3:   # ffmpeg disagrees: pull the ceiling down
        y, gr2 = M.limit(y, -1.6 - 0.3 * tries)
        sf.write(out_wav, y, SR, subtype="PCM_24")
        r = M.ffmpeg_r128(out_wav)
        tries += 1
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", out_wav, "-codec:a", "libmp3lame", "-b:a", "320k", out_mp3],
                   check=True)
    rm = M.ffmpeg_r128(out_mp3)
    return dict(lufs=r["I"], true_peak=r["TP"], lra=r["LRA"], max_gain_reduction_db=round(gr, 2),
                mp3_lufs=rm["I"], mp3_true_peak=rm["TP"], tone_target=tgt, tone_db=tone or None)


def link_or_copy(src, dst):
    if os.path.exists(dst):
        return
    try:
        os.link(src, dst)
    except OSError:
        shutil.copy2(src, dst)


# ------------------------------------------------------------------ build one version
def build_version(meta, real, version, seeds, prev=None, changed=None, remix=False):
    sname = meta["name"]
    song, st, eng = compose_from(meta, seeds, pin_loop=not (changed and "melody" in changed))
    if eng is not None:
        meta["bpm"], meta["key"] = song["bpm"], song["key"]
        meta["loop"] = dict(grp=eng.g["grp"], pack=eng.g["pack"], loop_bpm=eng.g["bpm"], key=eng.key, bars=eng.loop_bars,
                            roots_from=eng.root_src)
    raw = os.path.join(BUILD, f"{sname}_v{version}_raw")
    bd = os.path.join(BUILD, f"v{version}", sname)   # dir basename must equal the session name
    shutil.rmtree(raw, ignore_errors=True)
    shutil.rmtree(bd, ignore_errors=True)
    say(f"rendering stems ({song['bars']} bars @ {song['bpm']} BPM, {song['key']}, A=432)")
    files, n, gain, rms, pk = R.render(song, st, raw, seeds["base"], sp=eng)
    if prev and not remix:
        gain = meta["gain"]
    hashes = {}
    for part, stem in STEM_OF_PART.items():
        stem = stem or ("808" if song["instruments"]["BASS"] == "808" else "BASS")
        if stem in files:
            hashes[stem] = C.part_hash(song, part)
    if "VINYL" in files:
        hashes["VINYL"] = "vinyl"
    stems = {}
    for stem in [s for s in ORDER if s in files]:
        reuse = prev and not remix and prev["stems"].get(stem, {}).get("hash") == hashes[stem]
        fn = prev["stems"][stem]["file"] if reuse else f"{stem}_v{version}.wav"
        stems[stem] = dict(file=fn, mono=stem in ("KICK", "808", "BASS"), hash=hashes[stem], new=not reuse,
                           spans=SS.spans_from_song(song, stem, n))
    say("building Ardour session (headless)")
    hook = next(s for s in song["sections"] if s["kind"] == "Hook")
    step_n = 60.0 / song["bpm"] / 4 * SR
    loop = (int(hook["start"] * 16 * step_n), int((hook["start"] + hook["bars"]) * 16 * step_n))
    SS.build(bd, sname, round(song["bpm"], 4), stems, st["lead"], n, SS.markers_from_song(song), loop)
    ad = os.path.join(bd, "interchange", sname, "audiofiles")
    os.makedirs(ad, exist_ok=True)
    real_ad = os.path.join(real, "interchange", sname, "audiofiles")
    for stem, s in stems.items():
        if s["new"]:
            x, _ = sf.read(files[stem], dtype="float32")
            x *= gain
            sf.write(os.path.join(ad, s["file"]), x[:, 0] if s["mono"] else x, SR, subtype="PCM_24")
            del x
        else:
            link_or_copy(os.path.join(real_ad, s["file"]), os.path.join(ad, s["file"]))
    say("exporting through Ardour (proves the session loads)")
    rend = os.path.join(bd, "_renders")
    os.makedirs(rend, exist_ok=True)
    mix = os.path.join(rend, f"mixdown_v{version}.wav")
    SS.export(bd, sname, mix)
    say("mastering preview to -11 LUFS / -1 dBTP")
    pw, pm = os.path.join(rend, f"preview_v{version}.wav"), os.path.join(rend, f"preview_v{version}.mp3")
    mst = master_files(mix, pw, pm, style=meta.get("style"))
    json.dump({k: v for k, v in song.items()}, open(os.path.join(rend, f"song_v{version}.json"), "w"))
    midi_tmp = os.path.join(rend, f"midi_v{version}")
    R.write_midi(song, midi_tmp)
    if eng is not None:
        for mp in eng.g["midi"]:
            shutil.copy2(mp, os.path.join(midi_tmp, "LOOP_440ref_" + os.path.basename(mp)))
    # ---- install into the real directory without overwriting anything
    snap = sname if version == 1 else f"{sname}_v{version}"
    if version == 1:
        os.makedirs(os.path.dirname(real), exist_ok=True)
        shutil.move(bd, real)
        os.rename(os.path.join(real, "_renders"), os.path.join(real, "renders"))
        os.rename(os.path.join(real, "renders", f"midi_v{version}"), os.path.join(real, f"midi_v{version}"))
    else:
        for stem, s in stems.items():
            if s["new"]:
                dst = os.path.join(real_ad, s["file"])
                if os.path.exists(dst):
                    raise FileExistsError(dst)
                shutil.copy2(os.path.join(ad, s["file"]), dst)
        SS.copy_snapshot(bd, sname, real, snap)
        os.makedirs(os.path.join(real, "renders"), exist_ok=True)
        for f in os.listdir(rend):
            src = os.path.join(rend, f)
            dst = os.path.join(real, f) if f.startswith("midi") else os.path.join(real, "renders", f)
            if os.path.exists(dst):
                raise FileExistsError(dst)
            shutil.move(src, dst)
        shutil.rmtree(bd, ignore_errors=True)
    shutil.rmtree(raw, ignore_errors=True)
    if version == 1 or remix:
        meta["gain"] = gain
        meta["frames"] = n
    rec = dict(version=version, snapshot=snap, created=dt.datetime.now().isoformat(timespec="seconds"),
               seeds=seeds, changed=changed or "initial", stems={k: dict(file=v["file"], hash=v["hash"]) for k, v in stems.items()},
               new_stems=[k for k, v in stems.items() if v["new"]], mixdown=f"renders/mixdown_v{version}.wav",
               preview=f"renders/preview_v{version}.wav", mp3=f"renders/preview_v{version}.mp3", midi=f"midi_v{version}",
               master=mst, summary=song_summary(song))
    if eng is not None:
        rec["samples"] = eng.prov
        rec["engine"] = "sample"
    meta.setdefault("versions", []).append(rec)
    save_meta(real, meta)
    return rec, song


def print_version(meta, real, rec):
    sm = rec["summary"]
    say(f"session: {real}/{rec['snapshot']}.ardour")
    say(f"preview: {real}/{rec['mp3']}  ({rec['master']['lufs']} LUFS, {rec['master']['true_peak']} dBTP)")
    say(f"midi:    {real}/{rec['midi']}/")
    say(f"stems this version: {', '.join(rec['stems'])}  (new: {', '.join(rec['new_stems']) or 'none'})")
    say("sections: " + " | ".join(f"{s['label']} {s['time']}" for s in sm["sections"]))
    if rec.get("engine") == "sample":
        say(f"loop: {meta['loop']['grp']} [{meta['loop']['pack']}]  808: {sm['instruments'].get('808')}")
        say("kit: " + ", ".join(f"{k}={v}" for k, v in sm["instruments"].get("KIT", {}).items() if k in ("kick", "snare", "clap", "hat", "ohat")))
    else:
        say(f"sounds: chords={sm['instruments']['CHORDS']} melody={sm['instruments']['MELODY']} "
            f"counter={sm['instruments']['COUNTER']} bass={sm['instruments']['BASS']}")


# ------------------------------------------------------------------ commands
def cmd_new(a):
    style, st = S.get(a.style)
    engine = a.engine or ("sample" if style in SP.PROFILES else "synth")
    if engine == "sample":
        if style not in SP.PROFILES:
            why = SP.UNSUPPORTED.get(style, "no matching loops profile")
            raise SystemExit(f"{style}: not supported by the sample library ({why}). Use --engine synth for the v1 synthesized version.")
        return cmd_new_sample(a, style, st)
    bpm = int(a.bpm or st["bpm"][2])
    if not (st["bpm"][0] <= bpm <= st["bpm"][1]):
        say(f"note: {bpm} BPM is outside the usual {st['bpm'][0]}-{st['bpm'][1]} for {style}")
    pc, mode, key = T.parse_key(a.key or st["key"])
    bars = int(a.bars or st["bars"])
    seed = int(a.seed if a.seed is not None else 1)
    sname = slug(a.name or f"{style}-{bpm}-{key.replace(' ', '').replace('#', 's')}-s{seed}")
    real = os.path.join(ROOT, sname)
    meta, _ = load_meta(real)
    want = dict(style=style, bpm=bpm, key=key, bars=bars, seed=seed)
    if meta:
        same = all(meta.get(k) == v for k, v in want.items())
        if same:
            say(f"'{sname}' already exists with these settings; nothing rebuilt (idempotent). Use `copro vary` for changes.")
            print_version(meta, real, meta["versions"][-1])
            return 0
        raise SystemExit(f"'{sname}' already exists with different settings. Pick another --name.")
    if os.path.exists(real):
        raise SystemExit(f"{real} exists but is not a CoPro session. Pick another --name.")
    meta = dict(kind="copro", name=sname, title=st["title"], family=st["family"], **want)
    seeds = {"base": seed, **{k: 0 for k in C.SEED_KEYS}}
    rec, song = build_version(meta, real, 1, seeds)
    print_version(meta, real, rec)
    return 0


def cmd_new_sample(a, style, st):
    seed = int(a.seed if a.seed is not None else 1)
    bars = int(a.bars or st["bars"])
    seeds = {"base": seed, **{k: 0 for k in C.SEED_KEYS}}
    eng = SP.SampleEngine(style, dict(st), seeds, key=a.key, loop=a.loop, log=say)
    key = eng.key
    sname = slug(a.name or f"{style}-{int(round(eng.bpm))}-{key.replace(' ', '').replace('#', 's')}-s{seed}")
    real = os.path.join(ROOT_V2, sname)
    meta, _ = load_meta(real)
    if meta:
        say(f"'{sname}' already exists; nothing rebuilt (idempotent). Use `copro vary` for changes.")
        print_version(meta, real, meta["versions"][-1])
        return 0
    if os.path.exists(real):
        raise SystemExit(f"{real} exists but is not a CoPro session. Pick another --name.")
    say(f"sample engine: loop '{eng.g['grp']}' [{eng.g['pack']}] {eng.g['bpm']:g} BPM -> {eng.bpm:.2f} BPM at A=432, {key}")
    meta = dict(kind="copro", engine="sample", name=sname, title=st["title"], family=st["family"], style=style,
                bpm=eng.bpm, key=key, bars=bars, seed=seed, want_key=a.key,
                loop=dict(grp=eng.g["grp"], pack=eng.g["pack"], loop_bpm=eng.g["bpm"], key=key))
    rec, song = build_version(meta, real, 1, seeds)
    print_version(meta, real, rec)
    SP.write_provenance(ROOT_V2)
    return 0


def cmd_vary(a):
    meta, real = load_meta(a.name)
    if not meta or meta.get("kind") != "copro":
        raise SystemExit(f"no CoPro session called '{a.name}' in {ROOT}")
    prev = meta["versions"][-1]
    seeds = dict(prev["seeds"])
    parts = [p.strip().lower() for p in a.part.split(",")]
    remix = "remix" in parts
    parts = [p for p in parts if p != "remix"] or (["remix"] if remix else [])
    for p in [p for p in parts if p != "remix"]:
        if p not in PART_SEED:
            raise SystemExit(f"unknown part '{p}'. Use: {', '.join(PART_SEED)}")
        k = PART_SEED[p]
        seeds[k] = int(a.seed) if a.seed is not None else seeds.get(k, 0) + 1
    v = max(x["version"] for x in meta["versions"]) + 1
    say(f"varying {', '.join(parts)} -> snapshot v{v} (your existing files are left alone)")
    rec, song = build_version(meta, real, v, seeds, prev, changed=",".join(parts + (["remix"] if remix and "remix" not in parts else [])), remix=remix)
    print_version(meta, real, rec)
    return 0


def _safe_copy_session(sdir, tag):
    """Copy a (possibly open) session to scratch: audio hardlinked read-only use, everything else copied."""
    dst = os.path.join(BUILD, f"check_{tag}", os.path.basename(os.path.normpath(sdir)))
    shutil.rmtree(dst, ignore_errors=True)
    for root, dirs, fs in os.walk(sdir):
        rel = os.path.relpath(root, sdir)
        if rel.split(os.sep)[0] in ("peaks", "analysis", "export", "dead", "renders"):
            continue
        os.makedirs(os.path.join(dst, rel), exist_ok=True)
        for f in fs:
            s, t = os.path.join(root, f), os.path.join(dst, rel, f)
            if "audiofiles" in rel or "midifiles" in rel:
                link_or_copy(s, t)
            else:
                shutil.copy2(s, t)
    return dst


def _windows(n, bpm):
    if bpm:
        w = int(8 * 4 * 60.0 / bpm * SR)
        return [(f"bars {i * 8 + 1}-{i * 8 + 8}", a, min(n, a + w)) for i, a in enumerate(range(0, n, w))]
    w = 20 * SR
    return [(f"{mmss(a / SR)}-{mmss(min(n, a + w) / SR)}", a, min(n, a + w)) for a in range(0, n, w)]


def cmd_check(a):
    tgt = a.target
    meta, real = load_meta(tgt) if not tgt.lower().endswith((".wav", ".mp3", ".flac", ".ardour")) else (None, None)
    rep = {}
    if meta and meta.get("kind") == "copro":
        vers = meta["versions"]
        rec = vers[-1] if a.version is None else next(v for v in vers if v["version"] == a.version)
        _, st = S.get(meta["style"])
        sp = os.path.join(real, "renders", f"song_v{rec['version']}.json")
        song = json.load(open(sp)) if os.path.exists(sp) else compose_from(meta, rec["seeds"])[0]
        step_n = 60.0 / song["bpm"] / 4 * SR
        secs = [(s["label"], int(s["start"] * 16 * step_n), int((s["start"] + s["bars"]) * 16 * step_n)) for s in song["sections"]]
        rep, x = CK.analyze_mix(os.path.join(real, rec["preview"]), secs)
        rep["preview"] = M.ffmpeg_r128(os.path.join(real, rec["preview"]))
        mx, _ = sf.read(os.path.join(real, rec["mixdown"]), dtype="float32", always_2d=True)
        mm = CK.mix_metrics(mx if mx.shape[1] == 2 else np.repeat(mx, 2, axis=1))
        rep["mixdown"] = dict(peak_dbfs=mm["peak_dbfs"], clipped_samples=mm["clipped_samples"], crest_db=mm["crest_db"])
        rep["mix"]["clipped_samples"] = mm["clipped_samples"]
        del mx, x
        rep["events"] = CK.event_metrics(song)
        ad = os.path.join(real, "interchange", meta["name"], "audiofiles")
        bstem = "808" if "808" in rec["stems"] else "BASS"
        if "KICK" in rec["stems"] and bstem in rec["stems"]:
            k, _ = sf.read(os.path.join(ad, rec["stems"]["KICK"]["file"]), dtype="float32")
            b, _ = sf.read(os.path.join(ad, rec["stems"][bstem]["file"]), dtype="float32")
            rep["kick_808"] = CK.kick_808(k, b)
        rep["mono_stems"] = {}
        for stn in ("KICK", "808", "BASS"):
            if stn in rec["stems"]:
                rep["mono_stems"][stn] = sf.info(os.path.join(ad, rec["stems"][stn]["file"])).channels == 1
        rep["target"] = f"{real} v{rec['version']}"
        rep["timestamps"] = {s[0]: mmss(s[1] / SR) for s in secs}
        feel = st["feel"]
        out_json = os.path.join(real, "renders", f"check_v{rec['version']}.json")
    else:
        feel = "half"
        path = tgt
        tmpcopy = None
        if meta and meta.get("kind") == "stems":          # a `copro stems` session: measure its preview
            path = os.path.join(real, "renders", "preview_v1.wav")
            a.bpm = a.bpm or meta.get("bpm")
        elif os.path.isdir(tgt) or tgt.endswith(".ardour"):
            sdir = tgt if os.path.isdir(tgt) else os.path.dirname(os.path.abspath(tgt))
            snaps = glob.glob(os.path.join(sdir, "*.ardour"))
            if not snaps:
                raise SystemExit(f"no .ardour file in {sdir}")
            snap = os.path.basename(tgt)[:-7] if tgt.endswith(".ardour") else os.path.basename(os.path.normpath(sdir))
            if not os.path.exists(os.path.join(sdir, snap + ".ardour")):
                snap = os.path.basename(sorted(snaps, key=os.path.getmtime)[-1])[:-7]
            say(f"exporting a scratch copy of {sdir} ({snap}); the original is not touched")
            tmpcopy = _safe_copy_session(sdir, slug(snap))
            path = os.path.join(BUILD, f"check_{slug(snap)}.wav")
            SS.export(tmpcopy, snap, path)
        elif not os.path.exists(tgt):
            raise SystemExit(f"not found: {tgt} (and no CoPro session by that name in {ROOT})")
        if not path.lower().endswith(".wav"):
            conv = os.path.join(BUILD, "check_in.wav")
            os.makedirs(BUILD, exist_ok=True)
            subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", path, "-ar", "48000", "-c:a", "pcm_f32le", conv], check=True)
            path = conv
        n = sf.info(path).frames * SR // sf.info(path).samplerate
        rep, x = CK.analyze_mix(path, _windows(n, a.bpm))
        rep["preview"] = M.ffmpeg_r128(path)
        rep["target"] = tgt
        del x
        if tmpcopy:
            shutil.rmtree(os.path.dirname(tmpcopy), ignore_errors=True)
        out_json = None
    rep["warnings"] = CK.warnings(rep, feel)
    rep["gate"] = CK.gate(rep)
    rep["gate_result"] = "FAIL" if any(g[3] == "FAIL" for g in rep["gate"]) else ("WARN" if any(g[3] == "WARN" for g in rep["gate"]) else "PASS")
    if out_json:
        json.dump(rep, open(out_json, "w"), indent=1)
    if a.json:
        print(json.dumps(rep, indent=1))
        return 0
    print_check(rep)
    return 0


def print_check(rep):
    m, p = rep["mix"], rep.get("preview", {})
    print(f"\n### copro check: {rep['target']}")
    print(f"loudness {p.get('I')} LUFS-I | true peak {p.get('TP')} dBTP | LRA {p.get('LRA')} LU | "
          f"crest {m['crest_db']} dB | low-end corr {m['low_corr']} (side {m['low_side_db']} dB)")
    if "mixdown" in rep:
        md = rep["mixdown"]
        print(f"pre-master session export: peak {md['peak_dbfs']} dBFS, clipped samples {md['clipped_samples']}, crest {md['crest_db']} dB")
    if "kick_808" in rep:
        print(f"kick/808 low band: overlap {rep['kick_808']['overlap_pct']}% of time, sum vs parts {rep['kick_808']['cancel_db']} dB")
    if rep.get("sections"):
        print(f"\n{'section':<16}{'time':>6}{'LUFS':>7}{'1-4k dB':>9}{'1-4k rel':>9}{'hits/s':>8}{'1-4k hits/s':>12}"
              + ("   hats/bar  rolls/8b  parts  mel/bar" if "events" in rep else ""))
        for k, v in rep["sections"].items():
            if not v:
                continue
            row = f"{k:<16}{rep.get('timestamps', {}).get(k, ''):>6}{v['lufs']:>7}{v['pocket_db']:>9}{v['pocket_rel_db']:>9}{v['onsets_s']:>8}{v['pocket_onsets_s']:>12}"
            if "events" in rep and k in rep["events"]["sections"]:
                e = rep["events"]["sections"][k]
                row += f"   {e['hats_per_bar']:>8}{e['fast_hat_hits_per_8bars']:>10}{e['parts']:>7}{e['melody_notes_per_bar']:>9}"
            print(row)
    if "verse_vs_hook" in rep:
        vh = rep["verse_vs_hook"]
        print(f"\nhook vs verse: {vh['lufs_diff']:+.1f} LU louder, {vh['pocket_diff_db']:+.1f} dB more 1-4 kHz, "
              f"transients {vh['onsets_verse']}/s verse vs {vh['onsets_hook']}/s hook")
    if "events" in rep:
        print(f"bass notes flamming against kicks: {rep['events']['bass_kick_flams']}")
    if rep.get("gate"):
        print(f"\nquality gate: {rep['gate_result']}")
        for n, v, lim, res in rep["gate"]:
            print(f"  [{res:<4}] {n:<44} {v!s:<16} ({lim})")
    print("\nwarnings:" if rep["warnings"] else "\nwarnings: none")
    for w in rep["warnings"]:
        print(" -", w)
    print()


def cmd_stems(a):
    from . import stems as ST
    wav = os.path.abspath(a.wav)
    if not os.path.exists(wav):
        raise SystemExit(f"not found: {wav}")
    sname = slug(a.name or ("stems-" + os.path.splitext(os.path.basename(wav))[0]))
    real = os.path.join(ROOT, sname)
    meta, _ = load_meta(real)
    if meta:
        say(f"'{sname}' already exists; nothing rebuilt.")
        say(f"session: {real}/{sname}.ardour")
        return 0
    if os.path.exists(real):
        raise SystemExit(f"{real} exists. Pick another --name.")
    dm = os.path.join(BUILD, f"demucs_{sname}")
    shutil.rmtree(dm, ignore_errors=True)
    say("separating with Demucs htdemucs on CPU (segment 7 s, RSS guard 3000 MB); this takes a few minutes")
    try:
        out, peak = ST.separate(wav, dm)
    except MemoryError as e:
        say(f"SKIPPED: {e}. Close other apps or split the file and retry.")
        return 2
    bpm = ST.guess_bpm(wav, a.bpm)
    say(f"tempo {bpm} BPM")
    bd = os.path.join(BUILD, "stems", sname)
    shutil.rmtree(bd, ignore_errors=True)
    arrays = {"DRUMS": ST.to48(out["drums"]), "BASS": ST.to48(out["bass"], mono=True), "OTHER": ST.to48(out["other"]),
              "VOCALS REF": ST.to48(out["vocals"]), "ORIGINAL": ST.to48(wav)}
    n = max(len(v) for v in arrays.values())
    voc_rms = 20 * np.log10(max(1e-9, float(np.sqrt(np.mean(arrays["VOCALS REF"] ** 2)))))
    if voc_rms < -45:
        arrays.pop("VOCALS REF")
    stems = {k: dict(file=f"{slug(k)}.wav", mono=k == "BASS", spans=[(0, len(v), "full")]) for k, v in arrays.items()}
    w = int(8 * 4 * 60.0 / bpm * SR)
    markers = [(f"Bar {b + 1}", b) for b in range(0, int(n / (4 * 60.0 / bpm * SR)), 8)]
    SS.build(bd, sname, int(round(bpm)), stems, "VOX 02 UPFRONT RAP", n, markers, (0, min(n, 2 * w)),
             muted=[k for k in ("VOCALS REF", "ORIGINAL") if k in arrays])
    ad = os.path.join(bd, "interchange", sname, "audiofiles")
    os.makedirs(ad, exist_ok=True)
    for k, v in arrays.items():
        sf.write(os.path.join(ad, stems[k]["file"]), v[:, 0] if stems[k]["mono"] else v, SR, subtype="PCM_24")
    del arrays
    os.makedirs(os.path.join(bd, "renders"), exist_ok=True)
    mix = os.path.join(bd, "renders", "mixdown_v1.wav")
    say("exporting through Ardour")
    SS.export(bd, sname, mix)
    mst = master_files(mix, os.path.join(bd, "renders", "preview_v1.wav"), os.path.join(bd, "renders", "preview_v1.mp3"))
    shutil.move(bd, real)
    shutil.rmtree(dm, ignore_errors=True)
    meta = dict(kind="stems", name=sname, source=wav, bpm=bpm, demucs=dict(model="htdemucs", segment=7, device="cpu",
                peak_rss_mb=round(peak)), tracks=list(stems), master=mst, frames=n)
    save_meta(real, meta)
    say(f"session: {real}/{sname}.ardour  (tracks: {', '.join(stems)}; muted: {', '.join(k for k in ("VOCALS REF", "ORIGINAL") if k in stems)})")
    say(f"preview: {real}/renders/preview_v1.mp3  ({mst['lufs']} LUFS, {mst['true_peak']} dBTP); demucs peak RSS {peak:.0f} MB")
    return 0


def cmd_index(a):
    from . import catalog as CAT
    r = CAT.index(log=say)
    say(f"catalog {CAT.DB}: {r['new']} new/changed, {r['unchanged']} unchanged, {r['removed']} removed, "
        f"{r['flagged']} flagged (phase/clip), {r['unreadable']} unreadable, {r['seconds']} s")
    for t, c in r["types"]:
        print(f"  {t:<12} {c}")
    return 0


def cmd_library(a):
    from . import library as L
    if a.action == "serve":
        return L.serve(a.host, a.port)
    if a.action == "h6":
        L.import_h6(log=say)
        return 0
    if a.action == "add":
        for f in a.files:
            say("added " + L.ingest_file(f))
        return 0
    if a.action == "reindex":
        L.reindex_recorded(log=say)
        return 0
    return 1


def cmd_listing(a):
    from . import listing as LS
    LS.build(vault=not a.no_vault, log=say)
    return 0


def cmd_taste(a):
    from . import taste as TS
    d = TS.run(log=say)
    say(f"wrote {TS.OUT}: avg {d['average'].get('lufs')} LUFS, corr {d['average'].get('corr')}, balance {d['average'].get('balance_db')}")
    return 0


def cmd_vox(a):
    from . import vox_stack
    dst, order = vox_stack.add_vox_stack(a.session, a.snapshot, a.name)
    say(f"vocal stack snapshot: {dst}")
    say("track order: " + ", ".join(order[:12]))


def cmd_profile(a):
    from . import refprofile as RP
    RP.main(a.args)
    return 0


def cmd_loops(a):
    style, st = S.get(a.style)
    if style not in SP.PROFILES:
        raise SystemExit(f"{style}: {SP.UNSUPPORTED.get(style, 'no sample profile')}")
    c = SP.loop_candidates(style, SP.PROFILES[style], st, a.key)
    for g in c[: a.n]:
        roles = sorted({s["part"] for s in g["stems"]})
        print(f"{g['score']:>6}  {g['grp']:<40} {g['pack']:<34} {g['bpm']:g}->{g['project_bpm']:.1f}  stems: {', '.join(roles) or 'full only'}")
    print(f"{len(c)} candidates")
    return 0


def cmd_list(a):
    for d in sorted(glob.glob(os.path.join(ROOT, "*", "copro.json")) + glob.glob(os.path.join(ROOT_V2, "*", "copro.json"))):
        m = json.load(open(d))
        if m.get("kind") == "copro":
            v = m["versions"][-1]
            tag = "v2 " if m.get("engine") == "sample" else ""
            print(f"{tag}{m['name']:<40} {m['style']:<14} {m['bpm']:>6.1f} BPM  {m['key']:<9} v{v['version']}  {v['master']['lufs']} LUFS")
        else:
            print(f"{m['name']:<40} stems          {m['bpm']:>4} BPM  from {os.path.basename(m['source'])}")
    return 0


def cmd_styles(a):
    for k, st in S.STYLES.items():
        print(f"{k:<14} {st['title']:<44} {st['bpm'][0]}-{st['bpm'][1]} BPM (default {st['bpm'][2]}), {st['key']}, {st['bars']} bars")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(prog="copro", description="CoPro: local 432 Hz co-producer for Ardour 9")
    sp = ap.add_subparsers(dest="cmd", required=True)
    p = sp.add_parser("new", help="compose + render + build an Ardour session")
    p.add_argument("style")
    p.add_argument("--bpm", type=int)
    p.add_argument("--key")
    p.add_argument("--bars", type=int)
    p.add_argument("--seed", type=int)
    p.add_argument("--name")
    p.add_argument("--engine", choices=["sample", "synth"], help="sample (v2, real packs; default where the library supports the style) or synth (v1)")
    p.add_argument("--loop", help="sample engine: pick the melody loop whose name contains this text")
    p.set_defaults(fn=cmd_new)
    p = sp.add_parser("vary", help="re-roll one part into a new snapshot")
    p.add_argument("name")
    p.add_argument("--part", required=True, help="hats|drums|808|melody|chords|counter|perc|arrangement|remix (comma list ok; remix = same notes, re-render every stem with the current mix engine)")
    p.add_argument("--seed", type=int)
    p.set_defaults(fn=cmd_vary)
    p = sp.add_parser("check", help="measure a CoPro session, an Ardour session dir, or an audio file")
    p.add_argument("target")
    p.add_argument("--version", type=int)
    p.add_argument("--bpm", type=float, help="for plain audio: analyse in 8-bar windows")
    p.add_argument("--json", action="store_true")
    p.set_defaults(fn=cmd_check)
    p = sp.add_parser("stems", help="split a beat with Demucs and build a session")
    p.add_argument("wav")
    p.add_argument("--name")
    p.add_argument("--bpm", type=float)
    p.set_defaults(fn=cmd_stems)
    p = sp.add_parser("index", help="(re)build the sample catalog ~/Studio/CoPro/samples.db (incremental)")
    p.set_defaults(fn=cmd_index)
    sp.add_parser("taste", help="measure Justin's own masters -> ~/Studio/CoPro/taste.json").set_defaults(fn=cmd_taste)
    p = sp.add_parser("listing", help="Nu-B beat catalogue: CSV + MD + vault notes with PRO/ISRC/splits fields")
    p.add_argument("--no-vault", action="store_true")
    p.set_defaults(fn=cmd_listing)
    p = sp.add_parser("library", help="sample library: serve (phone/web), h6 (import from H6 card), add <files>, reindex")
    p.add_argument("action", choices=["serve", "h6", "add", "reindex"])
    p.add_argument("files", nargs="*")
    p.add_argument("--host")
    p.add_argument("--port", type=int, default=8099)
    p.set_defaults(fn=cmd_library)
    p = sp.add_parser("profile", help="reference profiling: build | show [NAME] | compare BEAT [--vs NAME]")
    p.add_argument("args", nargs=argparse.REMAINDER)
    p.set_defaults(fn=cmd_profile)
    p = sp.add_parser("vox", help="add REC + vocal stacks (doubles L/R, adlib L/R, harmonies L/R) to an existing session as a NEW snapshot")
    p.add_argument("session", help="session directory")
    p.add_argument("--snapshot", default=None, help="source snapshot (default: first .ardour)")
    p.add_argument("--name", default=None, help="new snapshot name (default <snapshot>-vox)")
    p.set_defaults(fn=cmd_vox)
    p = sp.add_parser("loops", help="show the melody loops the sample engine would pick for a style")
    p.add_argument("style")
    p.add_argument("--key")
    p.add_argument("-n", type=int, default=12)
    p.set_defaults(fn=cmd_loops)
    sp.add_parser("list", help="list CoPro sessions").set_defaults(fn=cmd_list)
    sp.add_parser("styles", help="list styles").set_defaults(fn=cmd_styles)
    a = ap.parse_args(argv)
    os.makedirs(BUILD, exist_ok=True)
    return a.fn(a)
