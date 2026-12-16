# CoPro

**A local, offline co-producer that builds mastered, vocal-ready 432 Hz beats and wires them into Ardour 9 recording sessions.**

No cloud APIs, no AI-generated audio, no subscriptions. CoPro composes the arrangement, builds the drums, 808 and loops from lawfully owned sample packs, and tunes everything to A=432 Hz. It then writes a full Ardour session with a vocal recording chain and exports a mastered preview. It runs on an 8 GB ThinkPad with no GPU.

> Built by [Justin Perry](https://github.com/Go-on-now-git) (Mr. NSA / NSAI). Part of the NSAI "operating layer for operators" stack.

## What it does

| Stage | What happens |
|---|---|
| **Compose** | 12 style definitions (trap, drill, boom bap, R&B, dub, DnB, tech house and more). Each is a 64 to 128 bar arrangement with an energy curve, drops, sparing fills, and a hook that has to lift over the verse. |
| **Sound** | A sample engine ranks pack loops by style, mode and tempo. It picks drum one-shots and re-pitches an 808 per note along the loop's root line, with exponential glides. |
| **432 Hz** | Every sample gets a plain resample (pitch x0.981818, no time-stretch). The project tempo is scaled by the same factor, so loops stay locked to the grid. |
| **Mix and master** | Mono safety on the low end, tone-match toward a measured reference profile, then a limiter to -11 LUFS with true peak at or below -1 dBTP. |
| **Session** | A headless Ardour 9 Lua build writes colored stems, a BEAT BUS with glue compression, plate and delay returns, markers and a loop range. |
| **Vocals** | A REC-only track at the top, then LEAD VOX, hard-panned L/R doubles, ADLIBS, L/R adlibs, and L/R BG harmonies. All share one mic input, so Ardour's native stacked takes drop to whichever tracks are armed. |
| **Library** | A searchable catalogue of the sample packs (type, BPM, key, tone, length). "Similar sounds" ranks by spectral centroid, length, level, key and tempo. A small read-only server binds to the Tailscale IP only, so it works from a phone. Audio can be dropped or uploaded in, and H6 recordings can be imported. Your own recordings go in a separate index and are never used as source material. |
| **Check** | A quality gate measures the result: mix and bass correlation, mono-sum loss, clipping, LUFS and true peak, and whether the hook lifts over the verse. It FAILs on bad numbers instead of claiming it sounds good. |

## Engineering notes

- **Never overwrites.** Every change is a new Ardour snapshot (`<name>_vN.ardour`) plus new renders. `copro vox` adds the vocal stack to an existing session as a new `-vox` snapshot.
- **Reference profiling, not model training.** `copro profile` measures spectrum, dynamics, tempo and transient density of lawfully owned or CC-licensed audio. These are properties only, and the audio is never sampled. Ten profiles ship in `profiles/`.
- **Ardour from Lua, headless.** Sessions are built through `ardour9-lua`. The repo includes workarounds for two Ardour 9.11 quirks. Route-group creation crashes from Lua, and presentation order set from Lua is unreliable, so the track order is fixed in the session XML afterwards.
- **Provenance and licence tracking.** Every sample used is recorded per beat in `copro.json`, and a licence checklist is generated before any commercial release.
- **Idempotent.** The same settings and seed produce the same beat, and re-running does nothing.
- **Stem splitting.** `copro stems` splits any owned beat with Demucs (htdemucs, CPU, RSS-capped) and builds a session around the stems.

## Layout

```
copro                 CLI entry point
copro_core/           composer, sampler, renderer, session builder, checker, profiler, vox stack
beatlab/              synth voices, Ardour helpers, plugin database, channel-strip chains
ardour/               Ardour Lua actions (REC/take setup, vocal stack)
profiles/             measured reference profiles (JSON)
docs/                 reference-data notes
systemd/              user unit for the library server
agent/copro.md        the OpenCode agent definition that drives the CLI
```

## Usage

Requirements: Python 3.10+ with `numpy`, `scipy`, `soundfile`; `ffmpeg`; Ardour 9.x with `ardour9-lua` and `ardour9-export` wrappers in `~/.local/bin`; your own sample packs indexed with `copro index`. Optional: a Python 3.12 venv from `requirements-demucs.lock.txt` for `copro stems`.

```bash
copro styles                                   # list the 12 styles
copro index                                    # catalog your sample packs
copro new gucci-trap --seed 3                  # compose, render, build session, master preview
copro vary <beat> --part 808                   # re-roll one part into a new snapshot
copro check <beat>                             # quality gate
copro vox ~/Music/CoPro/v2/<beat>              # add the vocal stack to an existing session
copro library serve                            # sample library on the Tailscale IP, port 8099
copro library h6                               # import takes from a mounted H6 card (tagged own)
```

## Licences

- **Code:** MIT.
- **Samples are not included.** CoPro works from packs you own. Check each pack's licence before releasing a beat commercially. The tool writes a per-beat provenance list to help with that.
- **Banned by design:** hyperpop and any "hyper-" genre, K-pop, metal, screamo, hardcore rock.

#StayAbove
