"""Nu-B beat catalogue: one row per release-candidate beat, using the same rights fields as the vault's Song Catalog.base.

Writes ~/Studio/CoPro/catalog/CATALOGUE.csv + CATALOGUE.md and (optionally) one note per beat into the vault
folder `04 Creative & Music/Beats`. Never touches the sessions. Status/rights data you fill in lives in
catalog/rights.json (edit it; re-running keeps your entries).
"""
import csv
import json
import os
import re

V2 = os.path.expanduser("~/Music/CoPro/v2")
OUT = os.path.expanduser("~/Studio/CoPro/catalog")
VAULT = os.path.expanduser("~/Obsidian Vault/04 Creative & Music/Beats")
SKIP = re.compile(r"^(test-|rec-test|vox-test)")
OWN = ("NSAI", "Gstompsound", "CoPro synth")      # yours or agent-made: no third-party licence to confirm
RIGHTS_DEFAULT = dict(status="draft", channel="unassigned", artist="Mr. NSA", master_owner="Not So Holdings LLC", pro="", publisher="", writer_ipi="", splits_signed=False, isrc="", iswc="",
                      mlc_registered=False, soundexchange_registered=False, content_id="do not register (non-exclusive leases)",
                      price_lease="", price_exclusive="", notes="")
PRODUCER, LABEL = "Nu-B", "NSAMG"


def _beats():
    for d in sorted(os.listdir(V2)):
        f = os.path.join(V2, d, "copro.json")
        if os.path.isfile(f) and not SKIP.match(d):
            yield d, json.load(open(f))


def build(vault=True, log=print):
    os.makedirs(OUT, exist_ok=True)
    rf = os.path.join(OUT, "rights.json")
    rights = json.load(open(rf)) if os.path.exists(rf) else {}
    rows = []
    for name, d in _beats():
        v = d["versions"][-1]
        packs = sorted({s["pack"] for s in v.get("samples", [])})
        confirm = [p for p in packs if not any(p.startswith(o) for o in OWN)]
        secs = v["summary"]["sections"]
        r = dict(RIGHTS_DEFAULT)
        r.update(rights.get(name, {}))
        rights[name] = r
        rows.append(dict(
            beat=name, producer=PRODUCER, label=LABEL, style=d["style"], bpm=round(d["bpm"], 1), key=d["key"],
            tuning="A=432", version=f"v{v['version']}", length=secs[-1]["time"] + "+", preview=os.path.join(V2, name, v["mp3"]),
            session=os.path.join(V2, name, v["snapshot"] + ".ardour"), packs="; ".join(packs),
            licences_to_confirm="; ".join(confirm), **r))
    json.dump(rights, open(rf, "w"), indent=1)
    cols = list(rows[0]) if rows else []
    with open(os.path.join(OUT, "CATALOGUE.csv"), "w", newline="") as fh:
        w = csv.DictWriter(fh, cols); w.writeheader(); w.writerows(rows)
    md = [f"# {PRODUCER} beat catalogue ({LABEL})", "", "Tag: *Produced by NU-B*. Tuned to A=432. Non-exclusive leases: no Content ID registration.", "",
          "| Beat | Style | BPM | Key | Ver | Channel | Status | Licences to confirm |", "|---|---|---|---|---|---|---|---|"]
    for x in rows:
        md.append(f"| {x['beat']} | {x['style']} | {x['bpm']} | {x['key']} | {x['version']} | {x['channel']} | {x['status']} | {x['licences_to_confirm'] or 'none'} |")
    open(os.path.join(OUT, "CATALOGUE.md"), "w").write("\n".join(md) + "\n")
    if vault and os.path.isdir(os.path.dirname(VAULT)):
        os.makedirs(VAULT, exist_ok=True)
        for x in rows:
            p = os.path.join(VAULT, x["beat"] + ".md")
            if os.path.exists(p):          # keep hand edits; only create missing notes
                continue
            fm = {k: x[k] for k in ("producer", "label", "style", "bpm", "key", "tuning", "version", "channel", "status", "pro", "publisher",
                                    "writer_ipi", "splits_signed", "isrc", "iswc", "mlc_registered", "soundexchange_registered", "content_id")}
            lines = ["---", "type: beat"] + [f"{k}: {json.dumps(v) if isinstance(v, (bool, int, float)) else repr(v) if v == '' else v}" for k, v in fm.items()]
            lines += ["---", f"# {x['beat']}", "", f"Preview: `{x['preview']}`", f"Session: `{x['session']}`", "",
                      f"Packs: {x['packs']}", f"Confirm licences: {x['licences_to_confirm'] or 'none'}", ""]
            open(p, "w").write("\n".join(lines))
    log(f"{len(rows)} beats -> {OUT}/CATALOGUE.csv, CATALOGUE.md" + (f" and notes in {VAULT}" if vault else ""))
    return rows
