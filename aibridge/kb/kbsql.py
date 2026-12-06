"""Search over knowledge.sqlite: word index (FTS5 porter) + typo index (FTS5 trigram), fused by reciprocal rank.
find(query, k, kinds) -> [(ref_kind, ref_id, name, label)]. No model call, no network."""
import os
import re
import sqlite3
import threading
import urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(HERE, "knowledge.sqlite")
_local = threading.local()

STOP = set("""a an the and or but if then so to of in on at for with from by as is are was were be been being it its this
that these those i me my we our you your he she they them their there here what which who whom how why when where can
could should would will shall may might must do does did done just also very really please okay ok yeah yes no not now
want need like let lets make give get put go going gonna one some any all more most much many few lot lots thing things
way first next then same other another again still only even well actually basically right currently start
called named name call man dude bro""".split())

# how people say it -> the words the cards use (voice slips included)
SYN = {"desk": "furniture", "chair": "furniture", "sofa": "furniture", "couch": "furniture", "bed": "furniture",
       "table": "furniture", "wardrobe": "furniture", "shelf": "furniture", "cupboard": "furniture", "boq": "takeoff",
       "quantities": "takeoff", "quantity": "takeoff", "estimate": "takeoff", "cost": "takeoff", "bom": "bill",
       "stress": "fem", "deflection": "fem", "bolt": "fastener", "screw": "fastener", "drill": "hole",
       "led": "schematic", "resistor": "schematic", "circuit": "schematic", "capacitor": "schematic",
       "doorway": "door", "bedroom": "room", "kitchen": "room", "den": "room", "toilet": "room", "bath": "room",
       "room": "plan", "rooms": "plan",
       "chargers": "chajja", "charger": "chajja", "sunshade": "chajja", "lifter": "lift", "elevator": "lift",
       "staircase": "stairs", "steps": "stairs", "storey": "level", "story": "level", "floor": "level",
       "colour": "color", "paint": "color", "remove": "delete", "erase": "delete", "shift": "move",
       "rotate": "rotate", "texture": "material", "person": "asset", "people": "asset", "human": "asset",
       "woman": "asset", "women": "asset", "gentleman": "asset", "child": "asset", "kid": "asset",
       "kids": "asset", "family": "asset", "figure": "asset", "decor": "asset", "vase": "asset",
       "plant": "asset", "render": "render", "photo": "render", "picture": "render", "sheet": "drawing",
       "plan": "plan", "elevation": "drawing", "section": "drawing", "pcb": "pcb", "board": "pcb",
       "molecule": "molecule", "crystal": "crystal", "bearing": "std_part", "nut": "fastener", "washer": "fastener",
       "glassy": "glass", "rods": "railing", "railings": "railing", "combine": "boolean", "merge": "boolean",
       "join": "boolean", "font": "annotation", "fonts": "annotation", "readable": "annotation", "lighting": "light",
       "lightings": "light", "lights": "light", "recheck": "verify", "overlap": "clash", "overlapping": "clash",
       "interfering": "clash", "equal": "compare", "same": "compare", "widen": "edit", "increase": "edit",
       "enlarge": "edit", "bigger": "edit", "weigh": "mass", "weight": "mass", "gravity": "mass", "export": "export",
       "side": "sheet", "background": "background", "darker": "background", "blender": "blender", "drainage": "pipe",
       "sewage": "pipe", "pipelines": "pipe", "parking": "site", "garden": "site", "pool": "site", "grass": "site",
       "cars": "entourage", "car": "entourage", "trees": "site", "sunshades": "chajja", "chajjas": "chajja"}


def _db():
    c = getattr(_local, "c", None)
    if c is None:
        c = _local.c = sqlite3.connect("file:%s?mode=ro" % urllib.parse.quote(DB), uri=True, check_same_thread=False)
    return c


_vocab = []


def vocab():
    """Words the tool cards use, for correcting typos ("backgroiudn" -> background)."""
    if not _vocab:
        ws = set(SYN) | set(SYN.values())
        for name, words, label in _db().execute("SELECT name, words, label FROM kb_fts WHERE ref_kind='tool'"):
            ws.update(re.findall(r"[a-z][a-z]{3,}", ("%s %s %s" % (name, words, label)).lower().replace("_", " ")))
        _vocab.extend(sorted(ws))
    return _vocab


def _fix(w):
    if len(w) < 5 or w in SYN:
        return w
    v = vocab()
    if w in v:
        return w
    import difflib
    m = difflib.get_close_matches(w, v, n=1, cutoff=0.82)
    return m[0] if m else w


def terms(query):
    q = query.lower()
    q = re.sub(r"(\d)([a-z])", r"\1 \2", q)              # 5feet -> 5 feet, 3.5m -> 3.5 m
    words = [_fix(w) for w in re.findall(r"[a-z][a-z0-9_]+", q) if w not in STOP and len(w) > 1]
    out = []
    for w in words:
        for x in (w, SYN.get(w)):
            if x and x not in out:
                out.append(x)
    return out


def _fts(c, table, cols, ws, kinds, n, weights=None):
    if not ws:
        return []
    m = " OR ".join('"%s"' % w.replace('"', "") for w in ws)
    kq = (" AND ref_kind IN (%s)" % ",".join("?" * len(kinds))) if kinds else ""
    rank = "bm25(%s%s)" % (table, ("," + ",".join(str(x) for x in weights)) if weights else "")
    sql = "SELECT ref_kind, ref_id, name, label FROM %s WHERE %s MATCH ?%s ORDER BY %s LIMIT %d" % (
        table, table, kq, rank, n)
    try:
        return c.execute(sql, [m] + list(kinds or [])).fetchall()
    except sqlite3.OperationalError as e:
        if "fts5: syntax error" not in str(e):   # a missing table or damaged file must be seen, not read as no hits
            raise
        return []


def find(query, k=5, kinds=None, depth=200):
    """Top k (ref_kind, ref_id, name, label). kinds: e.g. ("tool",) or None for everything."""
    c = _db()
    ws = terms(query)
    a = _fts(c, "kb_fts", None, ws, kinds, depth, (0, 0, 10.0, 6.0, 3.0, 1.0))
    b = _fts(c, "kb_tri", None, [w for w in ws if len(w) >= 3], kinds, depth, (0, 0, 8.0, 3.0, 1.0))
    score, row = {}, {}
    for lst, wt in ((a, 1.0), (b, 0.6)):
        for r, x in enumerate(lst):
            key = (x[0], x[1])
            score[key] = score.get(key, 0.0) + wt / (60.0 + r)
            row[key] = x
    exact = {w for w in ws}
    for key, x in row.items():              # the tool named in the message wins
        n = (x[2] or "").lower()
        if n in exact:
            score[key] += 0.05
        elif "_" in n and all(p in exact for p in n.split("_")):
            score[key] += 0.012 * n.count("_")   # every word of a compound name was said (plan + room)
    best = sorted(score, key=lambda kk: -score[kk])[:k]
    return [row[kk] for kk in best]


def find_tools(query, k=5):
    return [x[2] for x in find(query, k, ("tool",))]
