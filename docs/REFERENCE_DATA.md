# Reference data (analysis only; never sampled, never in a beat)

**Source:** Free Music Archive dataset (FMA, mdeff/fma, ISMIR 2017). Metadata is CC BY 4.0. Audio is under each artist's own Creative Commons license.
- Clips: 30 s MP3s from `fma_large.zip`, pulled by HTTP range request (only the selected files).
- Filter: licenses **without NonCommercial** (CC BY, BY-SA, PD and similar). Tracks with NC or unclear licenses were skipped.
- Local copy: `~/Music/References/_free/<style>/` plus `MANIFEST.csv` (style, FMA id, artist, title, license).
- Styles: hiphop-beats (genre 811), hiphop (21), rap (539), soul-rnb (14), funk (19), dub (79), dnb (337), house (182), techno (181).
- Fetcher: `~/.local/state/nsai/refdata/fetch_fma.py` (seed 432, 50 per style).

**What is derived:** aggregate measurements only (spectrum, loudness, stereo, hat density, 808 decay), in `~/Studio/CoPro/profiles/<style>.json`. No audio, melody, drum pattern or sample is copied.

**Caveats**
- These are indie CC artists, not chart records. The profiles show a typical independent hip-hop/dub/DnB sound. They do not show the sound of a Gucci Mane or Migos master. Many hip-hop clips have vocals.
- Genre labels are user-chosen on FMA and noisy.
- Attribution: if a profile is ever published, credit FMA and cite Defferrard et al. 2017.
