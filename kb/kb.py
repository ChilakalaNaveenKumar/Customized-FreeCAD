"""Pure-python BM25 search over kb/cards/*.jsonl. CLI: python3 kb.py "query" [-k 3] [--json]."""
import glob
import json
import math
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SYN = {"wide": "width", "tall": "height", "ft": "feet foot", "feet": "foot ft", "in": "inch inches", "inches": "inch", "mm": "millimetre millimeter", "convert": "conversion units quantity",
       "pitched": "pitch gable hip slope ridge", "windows": "window", "doors": "door", "rooms": "room space", "stairs": "stair stairs",
       "dimensions": "dimension", "corner": "offset position", "wall": "walls", "walls": "wall", "area": "areas", "export": "export save",
       "slab": "slab floor", "ceiling": "slab", "copy": "copy duplicate", "array": "array copies repeat", "level": "level storey", "storey": "level"}
KIND_BOOST = {"recipe": 1.35, "pitfall": 1.1, "object": 1.0, "command": 0.95, "api": 0.85}
_STOP = set("a an the of to in on for and or with how do does did i make add create me is it at by from this that what my which can should use get are be".split())
_idx = None


def tok(s):
    s = re.sub(r"([a-z])([A-Z])", r"\1 \2", s or "")
    out = []
    for w in re.findall(r"[a-z0-9]+", s.lower()):
        if (w in _STOP and w not in ("in",)) or len(w) < 2:
            continue
        if len(w) > 3 and w.endswith("s") and not w.endswith("ss"):
            w = w[:-1]
        out.append(w)
    return out


def _doc_tokens(c):
    t = tok(c["title"]) * 3 + tok(c.get("tags", "")) * 3 + tok(c["id"]) * 2 + tok(c.get("what", "")) + tok(c.get("when_to_use", ""))
    for p in c.get("properties", []):
        t += tok(p["name"]) if isinstance(p, dict) else tok(p)
    t += tok(" ".join(c.get("steps", []) if isinstance(c.get("steps"), list) else []))
    t += tok(" ".join(c.get("prop_names", [])))
    t += tok(c.get("fix", "")) + tok(c.get("bridge_tool", "") or "") * 2
    return t


def load(d=None):
    d = d or os.environ.get("AIBRIDGE_KB") or HERE
    cards = []
    for f in sorted(glob.glob(os.path.join(d, "cards", "*.jsonl"))):
        with open(f, encoding="utf8") as fh:
            for ln in fh:
                if ln.strip():
                    cards.append(json.loads(ln))
    return cards


def index():
    global _idx
    if _idx is not None:
        return _idx
    cards = load()
    tf, df, lens = [], {}, []
    for c in cards:
        toks = _doc_tokens(c)
        m = {}
        for w in toks:
            m[w] = m.get(w, 0) + 1
        tf.append(m)
        lens.append(len(toks))
        for w in m:
            df[w] = df.get(w, 0) + 1
    _idx = {"cards": cards, "tf": tf, "df": df, "avg": sum(lens) / max(1, len(lens)), "lens": lens, "byid": {c["id"]: i for i, c in enumerate(cards)}}
    return _idx


def _expand(q):
    ts = tok(q)
    ex = []
    for w in ts:
        ex += tok(SYN.get(w, ""))
    return ts, ex


def search(query, k=3):
    ix = index()
    ts, ex = _expand(query)
    n = len(ix["cards"])
    scores = []
    for i, m in enumerate(ix["tf"]):
        s = 0.0
        for w, wt in [(w, 1.0) for w in ts] + [(w, 0.4) for w in ex]:
            f = m.get(w)
            if not f:
                continue
            idf = math.log(1 + (n - ix["df"][w] + 0.5) / (ix["df"][w] + 0.5))
            s += wt * idf * f * 2.2 / (f + 1.2 * (0.25 + 0.75 * ix["lens"][i] / ix["avg"]))
        if s:
            s *= KIND_BOOST.get(ix["cards"][i]["kind"], 1.0)
            if "propert" in query.lower() and ix["cards"][i]["kind"] == "object":
                s *= 1.4
            if ix["cards"][i]["kind"] != "pitfall" and ix["cards"][i].get("verified"):
                s *= 1.05
            scores.append([s, i, ""])
    for mname in re.findall(r"[A-Za-z]+[_.][A-Za-z0-9_.]+", query):
        for i, c in enumerate(ix["cards"]):
            if c["id"].lower().endswith(":" + mname.lower()) or c["id"].lower().endswith(mname.lower().replace(".", "_")) or c["id"].lower().split(":", 1)[1] == mname.lower():
                for sc in scores:
                    if sc[1] == i:
                        sc[0] += 50; break
                else:
                    scores.append([50.0, i, ""])
    scores.sort(key=lambda x: -x[0])
    top = scores[:max(k, 1)]
    seen = {x[1] for x in top}
    for s, i, _ in list(top[:2]):
        for rid in [r for r in ix["cards"][i].get("pitfalls", []) + ix["cards"][i].get("related", []) if not r.startswith("api:")][:4]:
            j = ix["byid"].get(rid)
            if j is not None and j not in seen:
                top.append([s * 0.55, j, "related"]); seen.add(j)
    top.sort(key=lambda x: -x[0])
    return [(round(s, 2), ix["cards"][i], via) for s, i, via in top[:k]]


def _code(py, n):
    lines = [l for l in (py or "").split("\n") if l.strip()]
    out, size = [], 0
    for l in lines:
        if size + len(l) > n:
            out.append("  ..."); break
        out.append(l); size += len(l) + 1
    return "\n".join("    " + l for l in out)


def render(hits, budget=2400):
    ix = index()
    per = max(500, budget // max(1, len(hits)))
    parts = []
    for s, c, via in hits:
        t = ["[%s] %s" % (c["id"], c["title"]), "  " + (c.get("what") or c.get("fix", ""))[:200]]
        if c.get("steps"):
            t.append("  steps: " + "; ".join(x[:70] for x in c["steps"][:3]))
        if c.get("bridge_tool"):
            t.append("  bridge: " + c["bridge_tool"])
        if c["kind"] == "pitfall":
            t.append("  fix: " + c["fix"][:220])
        elif c["kind"] == "api" and c.get("inputs"):
            t.append("  sig: " + str(c["inputs"])[:160])
        elif c["kind"] == "object" and c.get("properties"):
            t.append("  props: " + ", ".join("%s(%s)" % (p["name"], (p["type"].split("::")[-1]).replace("Property", "")) for p in c["properties"][:10]))
        pre = "\n".join(t)
        used = len(pre)
        if c.get("python") and c.get("python_kind") != "gui-only":
            pre += "\n  py (after: import FreeCAD as App, Part, Draft, Arch; V=App.Vector; doc=App.ActiveDocument):\n" + _code(c["python"], max(120, per - used - 160))
        w = []
        for pid in c.get("pitfalls", [])[:2]:
            j = ix["byid"].get(pid)
            if j is not None:
                w.append(ix["cards"][j]["title"][:80])
        if w:
            pre += "\n  watch: " + " | ".join(w)
        parts.append(pre[:per + 160])
    return "\n".join(parts)


def how_to(query, k=3, budget=2400):
    hits = search(query, k)
    return {"ids": [c["id"] for _, c, _ in hits], "text": render(hits, budget)}


if __name__ == "__main__":
    a = sys.argv[1:]
    k = 3
    if "-k" in a:
        k = int(a[a.index("-k") + 1]); del a[a.index("-k"):a.index("-k") + 2]
    js = "--json" in a
    a = [x for x in a if x != "--json"]
    hits = search(" ".join(a), k)
    if js:
        print(json.dumps([c for _, c, _ in hits], indent=1))
    else:
        print(render(hits, 2400 if k <= 3 else 700 * k))
