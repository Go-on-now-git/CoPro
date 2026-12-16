#!/usr/bin/env python3
"""Symbol -> port index lookup for the LV2 plugins used in the BeatLab chains."""
import json
import os
from rdflib import Graph, Namespace, RDF, URIRef

LV2 = Namespace("http://lv2plug.in/ns/lv2core#")
CACHE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "plugdb_cache.json")

FILES = {
    "http://lsp-plug.in/plugins/lv2/para_equalizer_x8_mono": "/usr/lib/lv2/lsp-plugins.lv2/para_equalizer_x8_mono.ttl",
    "http://lsp-plug.in/plugins/lv2/compressor_mono": "/usr/lib/lv2/lsp-plugins.lv2/compressor_mono.ttl",
    "http://lsp-plug.in/plugins/lv2/gate_mono": "/usr/lib/lv2/lsp-plugins.lv2/gate_mono.ttl",
    "http://lsp-plug.in/plugins/lv2/limiter_mono": "/usr/lib/lv2/lsp-plugins.lv2/limiter_mono.ttl",
    "http://lsp-plug.in/plugins/lv2/limiter_stereo": "/usr/lib/lv2/lsp-plugins.lv2/limiter_stereo.ttl",
    "http://lsp-plug.in/plugins/lv2/compressor_stereo": "/usr/lib/lv2/lsp-plugins.lv2/compressor_stereo.ttl",
    "http://lsp-plug.in/plugins/lv2/clipper_mono": "/usr/lib/lv2/lsp-plugins.lv2/clipper_mono.ttl",
    "http://lsp-plug.in/plugins/lv2/clipper_stereo": "/usr/lib/lv2/lsp-plugins.lv2/clipper_stereo.ttl",
    "http://lsp-plug.in/plugins/lv2/filter_mono": "/usr/lib/lv2/lsp-plugins.lv2/filter_mono.ttl",
    "http://lsp-plug.in/plugins/lv2/para_equalizer_x8_stereo": "/usr/lib/lv2/lsp-plugins.lv2/para_equalizer_x8_stereo.ttl",
    "http://gareus.org/oss/lv2/fat1": "/usr/lib/lv2/fat1.lv2/fat1.ttl",
    "urn:dragonfly:room": "/usr/lib/lv2/DragonflyRoomReverb.lv2/DragonflyRoomReverb_dsp.ttl",
    "https://github.com/michaelwillis/dragonfly-reverb": "/usr/lib/lv2/DragonflyHallReverb.lv2/DragonflyHallReverb_dsp.ttl",
    "urn:dragonfly:plate": "/usr/lib/lv2/DragonflyPlateReverb.lv2/DragonflyPlateReverb_dsp.ttl",
}
for n in ("Deesser", "Saturator", "Exciter", "Crusher", "TapeSimulator", "MultiChorus",
          "Phaser", "VintageDelay", "BassEnhancer", "Pulsator", "RingModulator", "Vinyl",
          "Compressor", "Limiter", "StereoTools", "TransientDesigner", "Filter", "Equalizer5Band"):
    FILES[f"http://calf.sourceforge.net/plugins/{n}"] = f"/usr/lib/lv2/calf.lv2/{n}.ttl"


def _parse(uri):
    g = Graph()
    g.parse(FILES[uri], format="turtle")
    pl = URIRef(uri)
    allc = []
    for port in g.objects(pl, LV2.port):
        types = set(g.objects(port, RDF.type))
        idx = g.value(port, LV2["index"])
        if LV2.ControlPort in types and idx is not None:
            allc.append((int(idx), port, LV2.InputPort in types))
    allc.sort(key=lambda x: x[0])
    ports = {}
    for n, (idx, port, is_in) in enumerate(allc):
        if not is_in:
            continue
        sym = str(g.value(port, LV2.symbol))
        mn, mx, df = g.value(port, LV2.minimum), g.value(port, LV2.maximum), g.value(port, LV2.default)
        # 'i' = value passed to set_processor_param (rank among control ports), 'lv2' = real port index
        ports[sym] = {"i": n, "lv2": idx,
                      "min": float(mn) if mn is not None else None,
                      "max": float(mx) if mx is not None else None,
                      "def": float(df) if df is not None else None}
    return ports


def db():
    if os.path.exists(CACHE):
        d = json.load(open(CACHE))
    else:
        d = {}
    changed = False
    for uri in FILES:
        if uri not in d and os.path.exists(FILES[uri]):
            try:
                d[uri] = _parse(uri)
                changed = True
            except Exception as e:  # noqa
                print("plugdb: could not parse", uri, e)
    if changed:
        json.dump(d, open(CACHE, "w"))
    return d


_DB = None


def P(uri, **params):
    """Build a chain item: P(uri, sym=value, ...) -> {'uri':..., 'params': {index: value}}.

    Values are clamped to the plugin's declared range (and reported when clamped).
    """
    global _DB
    if _DB is None:
        _DB = db()
    ports = _DB[uri]
    out = {}
    for sym, val in params.items():
        if sym not in ports:
            raise KeyError(f"{uri} has no control port '{sym}'")
        p = ports[sym]
        v = float(val)
        if p["min"] is not None and v < p["min"] - 1e-9:
            print(f"  clamp {uri.split('/')[-1]}.{sym}: {v} -> {p['min']}")
            v = p["min"]
        if p["max"] is not None and v > p["max"] + 1e-9:
            print(f"  clamp {uri.split('/')[-1]}.{sym}: {v} -> {p['max']}")
            v = p["max"]
        out[p["i"]] = v
    return {"uri": uri, "params": out}


if __name__ == "__main__":
    d = db()
    for k, v in d.items():
        print(k, len(v))
