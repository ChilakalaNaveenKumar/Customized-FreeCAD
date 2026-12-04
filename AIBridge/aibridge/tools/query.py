"""Read-only model questions: levels, where, relation, objects_at, room_summary, compare_levels, describe."""
import json
import math
import os
import re
import sqlite3

import Draft
import FreeCAD
import Part
from FreeCAD import Vector

from .. import units
from ..registry import ToolFailed, obj as _obj, tool
from .observe import _kind as _bim_kind

fl = units.fmt_len
_GROUPISH = ("App::DocumentObjectGroup", "App::DocumentObjectGroupPython")
_ANNOT = ("Text", "DraftText", "Dimension", "LinearDimension", "AngularDimension", "Label", "ShapeString",
          "AnnotationStyle", "Layer", "LayerContainer")
_PLURAL = {"walls": "Wall", "doors": "Door", "windows": "Window", "rooms": "Room", "spaces": "Space",
           "slabs": "Slab", "roofs": "Roof", "stairs": "Stairs", "stair": "Stairs", "furniture": "Furniture",
           "columns": "Column", "beams": "Beam", "railings": "Railing", "openings": ("Door", "Window"),
           "finishes": "Finish", "solids": "Solid"}
_AXES = (("x", "west", "east"), ("y", "south", "north"), ("z", "below", "above"))


def _fail(msg, hint=None):
    raise ToolFailed(msg, hint)


def _ad():
    d = FreeCAD.ActiveDocument
    if d is None:
        _fail("no active document", "call new_doc or open_doc first")
    return d


def _limit(v, default, hi=500):
    try:
        n = int(v if v is not None else default)
    except (TypeError, ValueError):
        _fail("limit must be a whole number, got %r" % (v,), "e.g. limit=10")
    if n < 1 or n > hi:
        _fail("limit must be 1 to %d" % hi)
    return n


def _detail(v):
    s = str(v or "summary").strip().lower()
    if s not in ("summary", "full"):
        _fail("detail must be summary or full", "detail=full lists everything")
    return s


def _refs(v):
    if isinstance(v, (list, tuple)):
        return [str(x).strip() for x in v if str(x).strip()]
    s = str(v or "").strip()
    if s.startswith("["):
        try:
            return [str(x).strip() for x in json.loads(s) if str(x).strip()]
        except ValueError:
            pass
    d = FreeCAD.ActiveDocument
    if d is not None and (d.getObjectsByLabel(s) or d.getObject(s)):
        return [s]
    return [x.strip() for x in s.split(",") if x.strip()]


# ------------------------------------------------------------------ model snapshot

def _storeys(d):
    return sorted([o for o in d.Objects if getattr(o, "IfcType", "") == "Building Storey"],
                  key=lambda o: o.Placement.Base.z)


def _kind(o):
    pl = o.PropertiesList
    if "PlanRoom" in pl:
        return "Room"
    if "AIFinish" in pl:
        return "Finish"
    if o.TypeId == "App::Part":
        return "Furniture" if "AIKind" in pl else "Assembly"
    tag = getattr(o, "AIBimx", "") or ""
    if tag == "void":
        return None
    if tag:
        return "Stairs" if tag == "stairs" else tag[:1].upper() + tag[1:]
    t = Draft.getType(o)
    if t == "Stairs":
        return "Stairs"
    if t in _ANNOT or o.TypeId.startswith(("App::", "Sketcher::", "TechDraw::", "Spreadsheet::", "Mesh::")):
        return None
    k = _bim_kind(o)
    if k in ("Site", "Building", "Level"):
        return None
    if k:
        return {"Stair": "Stairs", "Stair Flight": "Stairs"}.get(k, k)
    sh = getattr(o, "Shape", None)
    if sh is None or sh.isNull():
        return None
    return "Solid" if sh.Solids else "Surface" if sh.Faces else "Curve" if sh.Edges else None


_INPUTS = ("Base", "Additions", "Subtractions", "Shapes", "Objects", "Source", "Links", "Tool", "Profile", "Spine",
           "Sections", "Armatures", "Shape2D")


def _consumed(o):
    """Inputs of other objects (wall baselines, slab outlines, stair bodies) and assembly parts are not things."""
    for p in o.InList:
        if p.TypeId == "App::Part":
            return True
        for prop in _INPUTS:
            v = getattr(p, prop, None) if prop in p.PropertiesList else None
            if v is o or (isinstance(v, (list, tuple)) and o in v):
                return True
    return False


def _bb(o):
    if o.TypeId == "App::Part":
        bb = FreeCAD.BoundBox()
        for c in o.Group:   # children are in the assembly's own coordinates
            sh = None if c.TypeId == "App::Part" else getattr(c, "Shape", None)
            cb = _bb(c) if c.TypeId == "App::Part" else (sh.BoundBox if sh is not None and not sh.isNull() else None)
            if cb is not None and cb.isValid():
                bb.add(cb)
        return bb.transformed(o.Placement.toMatrix()) if bb.isValid() else None
    return _shape_bb(o)


def _shape_bb(o):
    sh = getattr(o, "Shape", None)
    if sh is None or sh.isNull():
        return None
    bb = sh.BoundBox
    if not bb.isValid():
        return None
    par = o.getParentGeoFeatureGroup() if hasattr(o, "getParentGeoFeatureGroup") else None
    if par is not None and par.TypeId == "App::Part":
        bb = bb.transformed(par.getGlobalPlacement().toMatrix())
    return bb


class Item(object):
    __slots__ = ("o", "kind", "bb", "level")

    def __init__(self, o, kind, bb, level):
        self.o, self.kind, self.bb, self.level = o, kind, bb, level

    @property
    def label(self):
        return self.o.Label

    @property
    def lvname(self):
        return self.level.Label if self.level is not None else "(no level)"


def _level_for(d, o, bb, levels):
    k = getattr(o, "PlanLevel", "")
    if k:
        lv = d.getObject(k)
        if lv is not None:
            return lv
    for x in [o] + list(getattr(o, "Hosts", None) or []):
        for g in x.InList:
            if getattr(g, "IfcType", "") == "Building Storey" and x in g.Group:
                return g
    z = bb.ZMin + 200.0   # waists and plinths reach a little below their floor
    best = None
    for lv in levels:
        if lv.Placement.Base.z <= z:
            best = lv
    return best


def _snapshot(d):
    levels = _storeys(d)
    out = []
    for o in d.Objects:
        k = _kind(o)
        if k is None or _consumed(o):
            continue
        bb = _bb(o)
        if bb is None:
            continue
        out.append(Item(o, k, bb, _level_for(d, o, bb, levels)))
    return levels, out


def _find_level(d, ref, levels=None):
    levels = levels if levels is not None else _storeys(d)
    if not levels:
        _fail("this model has no levels", "create them with level(name=..., elevation=...)")
    s = str(ref).strip().lower()
    for lv in levels:
        if s in (lv.Label.lower(), lv.Name.lower()):
            return lv
    hits = [lv for lv in levels if s in lv.Label.lower()]
    if len(hits) == 1:
        return hits[0]
    _fail("no level %r" % ref, "levels: " + ", ".join(lv.Label for lv in levels))


def _kinds(v):
    if v in (None, "", "all"):
        return None
    out = set()
    for t in _refs(v):
        k = _PLURAL.get(t.lower(), t[:1].upper() + t[1:])
        out.update(k if isinstance(k, tuple) else (k,))
    return out


def _counts(items):
    c = {}
    for it in items:
        c[it.kind] = c.get(it.kind, 0) + 1
    return dict(sorted(c.items(), key=lambda kv: (-kv[1], kv[0])))


def _count_text(c):
    return ", ".join("%d %s" % (n, k.lower() + ("" if n == 1 or k.endswith("s") or k == "Furniture" else "s"))
                     for k, n in c.items()) or "nothing"


def _bbtext(bb):
    return {"min": "%s, %s, %s" % (fl(bb.XMin), fl(bb.YMin), fl(bb.ZMin)),
            "max": "%s, %s, %s" % (fl(bb.XMax), fl(bb.YMax), fl(bb.ZMax)),
            "size": "%s x %s x %s" % (fl(bb.XLength), fl(bb.YLength), fl(bb.ZLength))}


def _elev(lv):
    return lv.Placement.Base.z if lv is not None else 0.0


# ------------------------------------------------------------------ plan geometry

def _inside(p, pts):
    x, y, hit = p.x, p.y, False
    n = len(pts)
    for i in range(n):
        a, b = pts[i], pts[(i + 1) % n]
        if (a.y > y) != (b.y > y) and x < a.x + (y - a.y) * (b.x - a.x) / (b.y - a.y):
            hit = not hit
    return hit


def _area(pts):
    return abs(sum(pts[i].x * pts[(i + 1) % len(pts)].y - pts[(i + 1) % len(pts)].x * pts[i].y
                   for i in range(len(pts)))) / 2.0


def _seg_dist(p, a, b):
    ab = Vector(b.x - a.x, b.y - a.y, 0)
    L2 = ab.x * ab.x + ab.y * ab.y
    t = 0.0 if L2 < 1e-9 else max(0.0, min(1.0, ((p.x - a.x) * ab.x + (p.y - a.y) * ab.y) / L2))
    return math.hypot(p.x - a.x - ab.x * t, p.y - a.y - ab.y * t)


def _compass(dx, dy):
    a = (math.degrees(math.atan2(dx, dy)) + 360) % 360
    return ("north", "north-east", "east", "south-east", "south", "south-west", "west", "north-west")[
        int((a + 22.5) // 45) % 8]


def _rooms(d):
    """[{name, pts, z, top, level}] from plan rooms and Arch spaces (bimx's reader)."""
    from .bimx import _all_rooms
    return _all_rooms(d)


def _room_at(rooms, p, lvname):
    for r in rooms:
        if (r["level"] or "(no level)") == lvname and _inside(p, r["pts"]):
            return r
    return None


def _plan_gap(a, b):
    dx = max(a.XMin - b.XMax, b.XMin - a.XMax, 0.0)
    dy = max(a.YMin - b.YMax, b.YMin - a.YMax, 0.0)
    return math.hypot(dx, dy)


def _box_gap(a, b):
    dz = max(a.ZMin - b.ZMax, b.ZMin - a.ZMax, 0.0)
    return math.hypot(_plan_gap(a, b), dz)


def _probe(bb):
    """A solid (or face) standing in for an object's box, for exact distances to walls."""
    lx, ly, lz = max(bb.XLength, 0.0), max(bb.YLength, 0.0), max(bb.ZLength, 0.0)
    if min(lx, ly) < 0.01:
        return Part.Vertex(bb.Center)
    if lz < 0.01:
        return Part.makePlane(lx, ly, Vector(bb.XMin, bb.YMin, bb.ZMin))
    return Part.makeBox(lx, ly, lz, Vector(bb.XMin, bb.YMin, bb.ZMin))


def _hosts(o):
    h = getattr(o, "Hosts", None) or [getattr(o, "Host", None)]
    return [x for x in h if x is not None]


def _wall_dir(host, bb):
    """Plan direction of the host wall segment an opening sits in (its baseline edge nearest the opening)."""
    c = bb.Center
    try:
        es = host.Base.Shape.Edges
        v = Part.Vertex(Vector(c.x, c.y, es[0].Vertexes[0].Point.z))
        e = min(es, key=lambda x: x.distToShape(v)[0])
        a, b = e.Vertexes[0].Point, e.Vertexes[-1].Point
        dv = Vector(b.x - a.x, b.y - a.y, 0)
        if dv.Length > 1e-6:
            return dv.normalize()
    except Exception:
        pass
    return Vector(1, 0, 0) if bb.XLength >= bb.YLength else Vector(0, 1, 0)


def _opening_sides(it, rooms):
    """(room on one side, room on the other, outward compass or None) for a door/window."""
    o = it.o
    host = (_hosts(o) or [None])[0]
    dvec = _wall_dir(host, it.bb)
    n = Vector(-dvec.y, dvec.x, 0)
    t = host.Width.Value if host is not None and hasattr(host, "Width") else min(it.bb.XLength, it.bb.YLength)
    c = it.bb.Center
    a = _room_at(rooms, c + n * (t / 2.0 + 150.0), it.lvname)
    b = _room_at(rooms, c - n * (t / 2.0 + 150.0), it.lvname)
    facing = None
    if a is None and b is not None:
        facing = _compass(n.x, n.y)
    elif b is None and a is not None:
        facing = _compass(-n.x, -n.y)
    return a, b, facing


def _size(o, bb):
    w = getattr(o, "Width", None)
    h = getattr(o, "Height", None)
    if hasattr(w, "Value") and hasattr(h, "Value") and w.Value > 0 and h.Value > 0:
        return w.Value, h.Value
    return max(bb.XLength, bb.YLength), bb.ZLength


def _vert(it):
    """Plain words for where an object sits in height on its level."""
    z0 = _elev(it.level)
    on = it.level.Label if it.level is not None else "z=0"
    base, top = it.bb.ZMin - z0, it.bb.ZMax - z0

    def rel(v):
        return ("at the floor of %s" % on) if abs(v) < 1.0 else "%s %s %s" % (fl(abs(v)), "above" if v > 0 else "below", on)
    if it.kind == "Window":
        return "sill %s, head %s" % (rel(base), rel(top))
    if it.kind == "Door":
        return "threshold %s, head %s" % (rel(base), rel(top))
    return "base %s, top %s" % (rel(base), rel(top))


def _nearest(it, pool, limit, exact=True):
    """[(distance mm, item)] nearest first. Box distances pick candidates; exact shape distance for the few kept."""
    cand = sorted(((_box_gap(it.bb, x.bb), x) for x in pool if x.o is not it.o), key=lambda t: t[0])[:limit + 3]
    if exact:
        pr = None
        out = []
        for g, x in cand:
            try:
                pr = pr or _probe(it.bb)
                g = x.o.Shape.distToShape(pr)[0] if x.o.TypeId != "App::Part" else g
            except Exception:
                pass
            out.append((g, x))
        cand = sorted(out, key=lambda t: t[0])
    return cand[:limit]


# ------------------------------------------------------------------ levels

@tool("levels", "Every storey with elevation, height, floor-to-floor and what is on it (counts by kind, rooms); "
      "lengths in the document's units; detail=full lists the rooms and objects per level", mutates=False)
def levels(detail="summary", limit=30):
    d = _ad()
    det, n = _detail(detail), _limit(limit, 30)
    lvls, items = _snapshot(d)
    if not lvls:
        return {"summary": "No levels in this model (%d object(s) in total); create them with level" % len(items),
                "levels": [], "count": 0}
    rooms = _rooms(d)
    rows, parts = [], []
    for i, lv in enumerate(lvls):
        z, h = _elev(lv), lv.Height.Value
        f2f = (_elev(lvls[i + 1]) - z) if i + 1 < len(lvls) else None
        on = [it for it in items if it.level is lv]
        c = _counts(on)
        row = {"level": lv.Label, "elevation": fl(z), "height": fl(h), "counts": c}
        if f2f is not None:
            row["floor_to_floor"] = fl(f2f)
            if abs(f2f - h) > 1.0:
                row["note"] = "height %s but the next level starts %s higher" % (fl(h), fl(f2f))
        rn = [r["name"] for r in rooms if r["level"] == lv.Label]
        if rn:
            row["rooms"] = rn[:n]
        if det == "full":
            row["objects"] = ["%s (%s)" % (it.label, it.kind) for it in on if it.kind != "Room"][:n]
        rows.append(row)
        parts.append("%s at %s, %s high%s: %s" % (lv.Label, fl(z), fl(h), (", floor-to-floor %s" % fl(f2f))
                                                  if f2f is not None else "", _count_text(c)))
    loose = [it for it in items if it.level is None]
    res = {"id": lvls[0].Label, "count": len(lvls), "levels": rows}
    tail = ""
    if loose:
        res["no_level"] = _counts(loose)
        tail = "; not on a level: %s" % _count_text(res["no_level"])
    top = max(_elev(lv) + lv.Height.Value for lv in lvls)
    res["summary"] = "%d level(s), top at %s. %s%s" % (len(lvls), fl(top), " | ".join(parts), tail)
    return res


# ------------------------------------------------------------------ where

def _where_one(it, items, rooms, n):
    r = {"id": it.label, "kind": it.kind, "level": it.lvname, "height": _vert(it), "box": _bbtext(it.bb)}
    c = it.bb.Center
    bits = ["%s %s on %s, %s" % (it.kind, it.label, it.lvname, r["height"])]
    if it.kind in ("Door", "Window"):
        w, h = _size(it.o, it.bb)
        r["size"] = "%s x %s" % (fl(w), fl(h))
        host = (_hosts(it.o) or [None])[0]
        a, b, facing = _opening_sides(it, rooms)
        if host is not None:
            r["wall"] = host.Label
        names = [x["name"] for x in (a, b) if x is not None]
        if names:
            r["rooms"] = names
        if facing:
            r["faces"] = facing
        bits.append("%s in %s%s%s" % (r["size"], r.get("wall", "no wall"),
                                      (", between " + " and ".join(names)) if len(names) == 2 else
                                      (", from " + names[0] if names else ""),
                                      (", facing " + facing) if facing else ""))
    elif it.kind != "Room":
        rm = _room_at(rooms, c, it.lvname)
        if rm is not None:
            r["room"] = rm["name"]
            bits.append("in %s" % rm["name"])
    same = [x for x in items if x.level is it.level and x is not it]
    hosts = {h.Name for h in _hosts(it.o)}
    walls = [x for x in same if x.kind == "Wall" and x.o.Name not in hosts]
    if walls:
        r["walls"] = [{"id": x.label, "distance": fl(g)} for g, x in _nearest(it, walls, n)]
        bits.append("nearest walls " + ", ".join("%s %s" % (w["id"], w["distance"]) for w in r["walls"]))
    ops = [x for x in same if x.kind in ("Door", "Window")]
    if ops:
        r["openings"] = [{"id": x.label, "kind": x.kind, "distance": fl(g)} for g, x in _nearest(it, ops, n, False)]
        bits.append("nearest openings " + ", ".join("%s %s" % (w["id"], w["distance"]) for w in r["openings"]))
    r["text"] = "; ".join(bits)
    return r


@tool("where", "Where things are: refs (one label or several) -> level, height above that level's floor (sill, "
      "threshold, base/top), box, room it is in (doors/windows: wall, rooms each side, facing), nearest walls and "
      "openings with distances", mutates=False)
def where(refs, limit=3, detail="summary"):
    d = _ad()
    n = _limit(limit, 3, 20)
    det = _detail(detail)
    names = _refs(refs)
    if not names:
        _fail("give refs: one label or several", "e.g. where refs='Main door, Bed'")
    objs = [_obj(x) for x in names]
    _lv, items = _snapshot(d)
    by = {it.o.Name: it for it in items}
    rooms = _rooms(d)
    out = []
    for o in objs:
        it = by.get(o.Name)
        if it is None:
            bb = _bb(o)
            if bb is None:
                _fail("%s has no shape or position" % o.Label, "ask about a wall, door, room, furniture or solid")
            it = Item(o, _kind(o) or o.TypeId, bb, _level_for(d, o, bb, _lv))
        out.append(_where_one(it, items, rooms, n))
    if det == "summary" and len(out) > 3:
        for r in out:
            r.pop("box", None)
    return {"id": out[0]["id"], "count": len(out), "objects": out, "summary": " | ".join(r["text"] for r in out)}


# ------------------------------------------------------------------ relation

def _group(d, ref, items):
    """(name, [items]) for a label, a group/level/assembly label or a comma list of them."""
    names = _refs(ref)
    if not names:
        _fail("give two objects or groups", "e.g. relation a='Stairs' b='First Floor slab'")
    by = {it.o.Name: it for it in items}
    got = []
    for nm in names:
        o = _obj(nm)
        if o.Name in by:
            got.append(by[o.Name])
            continue
        kids = [x for x in getattr(o, "OutListRecursive", []) if x.Name in by] if (
            o.TypeId in _GROUPISH or getattr(o, "IfcType", "") in ("Building Storey", "Building", "Site")) else []
        kids += [it.o for it in items if it.level is o and it.o not in kids]
        if kids:
            got += [by[k.Name] for k in kids if k.Name in by]
            continue
        bb = _bb(o)
        if bb is None:
            _fail("%s has no shape" % o.Label, "give objects with geometry, or a group/level holding some")
        got.append(Item(o, _kind(o) or o.TypeId, bb, None))
    seen, uniq = set(), []
    for it in got:
        if it.o.Name not in seen:
            seen.add(it.o.Name)
            uniq.append(it)
    if not uniq:
        _fail("%s holds nothing with a shape" % ref)
    return " + ".join(names) if len(names) <= 3 else "%s + %d more" % (names[0], len(names) - 1), uniq


def _union(its):
    bb = FreeCAD.BoundBox()
    for it in its:
        bb.add(it.bb)
    return bb


@tool("relation", "How two objects or groups sit relative to each other: gap or overlap per axis (east-west, "
      "north-south, up-down), touching or not, aligned edges and centres, above/below, inside, closest distance; "
      "a and b can be labels, comma lists or a group/level label; tol = alignment tolerance", mutates=False)
def relation(a, b, tol="5mm"):
    d = _ad()
    t = units.length(tol)
    if t < 0:
        _fail("tol must be 0 or more", "e.g. tol=1/4in or tol=5mm")
    _lv, items = _snapshot(d)
    na, ia = _group(d, a, items)
    nb, ib = _group(d, b, items)
    if {x.o.Name for x in ia} == {x.o.Name for x in ib}:
        _fail("a and b are the same thing", "give two different objects or groups")
    A, B = _union(ia), _union(ib)
    axes, phr, sep, overl = {}, [], False, 0
    lo = {"x": (A.XMin, A.XMax, B.XMin, B.XMax), "y": (A.YMin, A.YMax, B.YMin, B.YMax),
          "z": (A.ZMin, A.ZMax, B.ZMin, B.ZMax)}
    for ax, neg, pos in _AXES:
        a0, a1, b0, b1 = lo[ax]
        g = max(b0 - a1, a0 - b1)
        side = neg if a1 <= b0 + t else pos
        if g > t:
            sep = True
            axes[ax] = {"gap": fl(g), "a_is": side}
            phr.append("%s: %s apart (%s is %s)" % (ax, fl(g), na, side if ax == "z" else side + " of " + nb))
        elif g >= -t:
            axes[ax] = {"touching": True, "a_is": side}
            how = {"below": "top meets the bottom of", "above": "bottom meets the top of", "west": "is against the "
                   "west side of", "east": "is against the east side of", "south": "is against the south side of",
                   "north": "is against the north side of"}[side]
            phr.append("%s: touching (%s %s %s)" % (ax, na, how, nb))
        else:
            ov = min(a1, b1) - max(a0, b0)
            overl += 1
            axes[ax] = {"overlap": fl(ov)}
            phr.append("%s: overlap %s" % (ax, fl(ov)))
    aligned = []
    words = {"x": ("west edges", "east edges", "centres east-west"), "y": ("south edges", "north edges",
             "centres north-south"), "z": ("bottoms", "tops", "mid-heights")}
    for ax, _n, _p in _AXES:
        a0, a1, b0, b1 = lo[ax]
        w = words[ax]
        if abs(a0 - b0) <= t:
            aligned.append(w[0])
        if abs(a1 - b1) <= t:
            aligned.append(w[1])
        if abs((a0 + a1) - (b0 + b1)) / 2.0 <= t and abs(a0 - b0) > t:
            aligned.append(w[2])
    plan_over = all("overlap" in axes[k] or axes[k].get("touching") for k in ("x", "y"))
    res = {"id": na, "a": na, "b": nb, "axes": axes, "aligned": aligned}
    stack = ""
    if plan_over and "overlap" not in axes["z"]:
        stack = "%s is %s %s" % (na, "directly above" if A.ZMin >= B.ZMax - t else "directly below", nb)
        g = max(A.ZMin - B.ZMax, B.ZMin - A.ZMax)
        stack += " (clear gap %s)" % fl(g) if g > t else " (resting on it)" if A.ZMin >= B.ZMax - t else " (touching)"
        res["above"] = A.ZMin >= B.ZMax - t
    inside = None
    if all(x0 >= y0 - t and x1 <= y1 + t for x0, x1, y0, y1 in ((A.XMin, A.XMax, B.XMin, B.XMax),
                                                               (A.YMin, A.YMax, B.YMin, B.YMax),
                                                               (A.ZMin, A.ZMax, B.ZMin, B.ZMax))):
        inside = "%s lies within %s's box" % (na, nb)
    elif all(y0 >= x0 - t and y1 <= x1 + t for x0, x1, y0, y1 in ((A.XMin, A.XMax, B.XMin, B.XMax),
                                                                 (A.YMin, A.YMax, B.YMin, B.YMax),
                                                                 (A.ZMin, A.ZMax, B.ZMin, B.ZMax))):
        inside = "%s lies within %s's box" % (nb, na)
    rooms_b = [x for x in ib if x.kind == "Room"]
    if len(rooms_b) == 1 and len(ia) == 1 and ia[0].kind != "Room":
        pts = next((r["pts"] for r in _rooms(d) if r["name"] in (rooms_b[0].o.PlanRoom, rooms_b[0].label)), None)
        if pts:
            inn = _inside(A.Center, pts) and (ia[0].level is rooms_b[0].level)
            inside = "%s is %sin room %s" % (na, "" if inn else "not ", nb)
    if inside:
        res["inside"] = inside
    if not sep:
        dist = 0.0 if overl == 3 or any(axes[k].get("touching") for k in axes) else None
    else:
        dist = math.sqrt(sum(max(max(lo[k][2] - lo[k][1], lo[k][0] - lo[k][3]), 0.0) ** 2 for k in lo))
    if len(ia) == 1 and len(ib) == 1 and "App::Part" not in (ia[0].o.TypeId, ib[0].o.TypeId):
        try:
            dist = ia[0].o.Shape.distToShape(ib[0].o.Shape)[0]
        except Exception:
            pass
    state = "overlapping" if overl == 3 else "separate" if sep else "touching"
    if dist is not None:
        res["distance"] = fl(dist)
        if state == "overlapping" and dist > t:
            state = "boxes overlap but the shapes are %s apart" % fl(dist)
    res["state"] = state
    s = "%s vs %s: %s" % (na, nb, state)
    if dist is not None and state in ("separate",):
        s += ", closest %s" % fl(dist)
    s += ". " + "; ".join(phr)
    if aligned:
        s += ". Aligned: " + ", ".join(aligned)
    if stack:
        s += ". " + stack
    if inside:
        s += ". " + inside
    res["summary"] = s
    return res


# ------------------------------------------------------------------ objects_at

@tool("objects_at", "What is at a point, in a rectangle or in a room on a level: at='x,y' (+ radius), region="
      "'x1,y1; x2,y2' or room=<name>; level narrows to one storey; kind filters (walls, doors, furniture ...)",
      mutates=False)
def objects_at(at=None, region=None, room=None, level=None, kind=None, radius="0", limit=30):
    d = _ad()
    n = _limit(limit, 30)
    if sum(x is not None for x in (at, region, room)) != 1:
        _fail("give exactly one of at, region or room", "e.g. objects_at at='12ft,16ft' level='Ground Floor'")
    lvls, items = _snapshot(d)
    lv = _find_level(d, level, lvls) if level is not None else None
    want = _kinds(kind)
    rad = units.length(radius)
    if rad < 0:
        _fail("radius must be 0 or more")
    rooms = _rooms(d)
    pool = [it for it in items if (lv is None or it.level is lv) and (want is None or it.kind in want)]
    hits, where_txt = [], ""
    if at is not None:
        p = units.point(at)
        if lv is None and len(str(at).split(",")) == 3:
            zl = [x for x in lvls if _elev(x) <= p.z + 1.0]
            lv = zl[-1] if zl else None
            pool = [it for it in pool if lv is None or it.level is lv]
        where_txt = "(%s, %s)" % (fl(p.x), fl(p.y))
        for it in pool:
            bb = it.bb
            if not (bb.XMin - rad - 1 <= p.x <= bb.XMax + rad + 1 and bb.YMin - rad - 1 <= p.y <= bb.YMax + rad + 1):
                continue
            if it.kind == "Room":
                r = next((r for r in rooms if r["name"] in (getattr(it.o, "PlanRoom", ""), it.label)), None)
                if r is not None and not _inside(p, r["pts"]) and min(_seg_dist(p, r["pts"][i], r["pts"][(
                        i + 1) % len(r["pts"])]) for i in range(len(r["pts"]))) > rad:
                    continue
            elif it.kind == "Wall":
                try:
                    if Part.Vertex(Vector(p.x, p.y, bb.Center.z)).distToShape(it.o.Shape)[0] > rad + 1:
                        continue
                except Exception:
                    pass
            hits.append((it, False))
    elif region is not None:
        from .bim import _points
        ps = _points(region)
        if len(ps) != 2:
            _fail("region needs two opposite corners", "e.g. region='0,0; 12ft,10ft'")
        x0, x1 = sorted((ps[0].x, ps[1].x))
        y0, y1 = sorted((ps[0].y, ps[1].y))
        if x1 - x0 < 1 or y1 - y0 < 1:
            _fail("region has no area", "give two opposite corners of a rectangle")
        where_txt = "(%s, %s)-(%s, %s)" % (fl(x0), fl(y0), fl(x1), fl(y1))
        for it in pool:
            bb = it.bb
            if bb.XMax >= x0 and bb.XMin <= x1 and bb.YMax >= y0 and bb.YMin <= y1:
                it_part = not (bb.XMin >= x0 - 1 and bb.XMax <= x1 + 1 and bb.YMin >= y0 - 1 and bb.YMax <= y1 + 1)
                hits.append((it, it_part))
    else:
        rm = _pick_room(d, room, rooms)
        lv = _find_level(d, rm["level"], lvls) if rm["level"] else None
        where_txt = "room %s" % rm["name"]
        pts = rm["pts"]
        ring = Part.makePolygon([Vector(q.x, q.y, 0) for q in pts + [pts[0]]])
        for it in items:
            if it.level is not lv or it.kind == "Room" or (want is not None and it.kind not in want):
                continue
            if it.kind == "Wall":
                t = it.o.Width.Value / 2.0 + 50 if hasattr(it.o, "Width") else 300.0
                try:
                    if it.o.Shape.distToShape(ring.translated(Vector(0, 0, it.bb.Center.z)))[0] <= t:
                        hits.append((it, True))
                except Exception:
                    pass
                continue
            if it.kind in ("Door", "Window"):
                a, b, _f = _opening_sides(it, rooms)
                if rm in (a, b):
                    hits.append((it, True))
                continue
            c = it.bb.Center
            if _inside(c, pts):
                hits.append((it, False))
    by_kind = {}
    for it, edge in hits:
        tag = it.label + (" (edge)" if edge and room is not None else " (partly)" if edge else "")
        by_kind.setdefault(it.kind, []).append(tag)
    by_kind = {k: v[:n] for k, v in sorted(by_kind.items(), key=lambda kv: (-len(kv[1]), kv[0]))}
    lvt = (" on " + lv.Label) if lv is not None else ""
    res = {"count": len(hits), "by_kind": by_kind}
    if hits:
        res["id"] = hits[0][0].label
    res["summary"] = "%d thing(s) at %s%s%s" % (len(hits), where_txt, lvt, (": " + "; ".join(
        "%s: %s" % (k, ", ".join(v[:8]) + (" ..." if len(v) > 8 else "")) for k, v in by_kind.items())) if hits else "")
    return res


# ------------------------------------------------------------------ room_summary

def _pick_room(d, ref, rooms=None):
    rooms = rooms if rooms is not None else _rooms(d)
    if not rooms:
        _fail("this model has no rooms", "draw them with plan_room (or room for Arch spaces)")
    s = str(ref).strip().lower()
    hit = [r for r in rooms if r["name"].lower() == s]
    if not hit:
        hit = [r for r in rooms if s in r["name"].lower()]
    if len(hit) == 1 or (hit and all(r["name"] == hit[0]["name"] for r in hit)):
        return hit[0]
    names = [r["name"] for r in (hit or rooms)]
    _fail("%s room %r" % ("several rooms match" if hit else "no", ref), "rooms: " + ", ".join(names[:40]))


def _edge_side(pts, p):
    """Compass side of the room edge closest to p (rooms are counter-clockwise: outside is to the right)."""
    best, side = None, None
    for i in range(len(pts)):
        a, b = pts[i], pts[(i + 1) % len(pts)]
        g = _seg_dist(p, a, b)
        if best is None or g < best:
            best, side = g, _compass(b.y - a.y, -(b.x - a.x))
    return side


def _code_checks(d, r, area, width, height, win_area, rules):
    from . import bim2
    rs, _f = bim2._ruleset(rules, None)
    t = bim2._rtype(r["name"])
    if t is None:
        return None, "no room-type rules for %s (not a habitable room, kitchen, bath or WC)" % r["name"]
    out = []

    def add(check, found, need, ok, key):
        out.append({"check": check, "found": found, "need": need, "ok": bool(ok), "source": rs[key][2][:70]})
    if t == "habitable":
        others = [x for x in _rooms(d) if bim2._rtype(x["name"]) == "habitable" and x["name"] != r["name"]]
        key = "habitable_area" if all(_area(x["pts"]) <= _area(r["pts"]) for x in others) else "habitable_area_other"
        a_need, w_key = rs[key][0], "habitable_width"
    else:
        key, w_key = t + "_area", t + "_width"
        a_need = rs[key][0]
    add("area", units.fmt_area(area), ">= " + units.fmt_area(a_need * 1e6), area / 1e6 >= a_need - 1e-3, key)
    add("width", fl(width), ">= " + fl(rs[w_key][0] * 1000), width / 1000 >= rs[w_key][0] - 1e-3, w_key)
    hk = {"habitable": "habitable_height", "kitchen": "kitchen_height"}.get(t, "bath_height")
    if height:
        add("clear height", fl(height), ">= " + fl(rs[hk][0] * 1000), height / 1000 >= rs[hk][0] - 1e-3, hk)
    if t in ("habitable", "kitchen"):
        need = rs["window_ratio"][0] * area
        add("window area", units.fmt_area(win_area), ">= " + units.fmt_area(need), win_area >= need - 1e3,
            "window_ratio")
    return out, None


@tool("room_summary", "One room or space: area, size, level, clear height and ceiling, doors and windows with sizes "
      "and which wall/side, furniture, finishes, and building-code checks (NBC 2016 by default; rules=none skips, "
      "rules='habitable_area=10' overrides like bylaw_check)", mutates=False)
def room_summary(room, rules="nbc2016", limit=20):
    d = _ad()
    n = _limit(limit, 20)
    rooms = _rooms(d)
    r = _pick_room(d, room, rooms)
    lvls, items = _snapshot(d)
    lv = next((x for x in lvls if x.Label == r["level"]), None)
    lvname = lv.Label if lv is not None else "(no level)"
    pts, z = r["pts"], r["z"]
    area = _area(pts)
    xs, ys = [p.x for p in pts], [p.y for p in pts]
    from .bim2 import _min_width
    width = _min_width(pts)
    res = {"id": r["name"], "level": lvname, "area": units.fmt_area(area),
           "size": "%s x %s" % (fl(max(xs) - min(xs)), fl(max(ys) - min(ys))),
           "perimeter": fl(sum((pts[i] - pts[(i + 1) % len(pts)]).Length for i in range(len(pts))))}
    on = [it for it in items if it.level is lv]
    walls = [it for it in on if it.kind == "Wall" and _plan_gap(it.bb, _bbox2(pts)) < 500]
    clear = None
    if walls:
        from .bimx import _wall_cuts
        cuts = _wall_cuts([w.o for w in walls], z + 1000.0)
        if cuts:
            try:
                clear = _face(pts).cut(cuts).Area
            except Exception:
                clear = None
    if clear is not None and clear < area - 1.0:
        res["clear_area"] = units.fmt_area(clear)
    c = Vector(sum(xs) / len(xs), sum(ys) / len(ys), z)
    slabs = [it for it in items if it.kind in ("Slab", "Roof") and it.bb.ZMin > z + 1500 and
             it.bb.XMin <= c.x <= it.bb.XMax and it.bb.YMin <= c.y <= it.bb.YMax]
    if slabs:
        s = min(slabs, key=lambda it: it.bb.ZMin)
        height, ceil_src = s.bb.ZMin - z, "underside of %s" % s.label
    elif r.get("top") is not None:
        height, ceil_src = r["top"] - z, "level height" if lv is not None else "wall top"
    else:
        height, ceil_src = None, None
    from .finish import _meta
    spec = (_meta(d, "AIFinishes", {}) or {}).get(r["name"], {})
    if height is not None:
        res["ceiling"] = "%s clear (%s)%s" % (fl(height), ceil_src, (", %s ceiling" % spec["ceiling"])
                                             if spec.get("ceiling") else "")
    ops, win_area = [], 0.0
    for it in on:
        if it.kind not in ("Door", "Window"):
            continue
        a, b, _f = _opening_sides(it, rooms)
        if r not in (a, b):
            continue
        w, h = _size(it.o, it.bb)
        other = b if a is r else a
        host = (_hosts(it.o) or [None])[0]
        row = {"id": it.label, "kind": it.kind, "size": "%s x %s" % (fl(w), fl(h)),
               "wall": host.Label if host is not None else None, "side": _edge_side(pts, it.bb.Center),
               "to": other["name"] if other is not None else "outside"}
        if it.kind == "Window":
            row["sill"] = fl(it.bb.ZMin - z)
            win_area += w * h
        ops.append(row)
    res["openings"] = ops[:n]
    inside = [it for it in on if it.kind not in ("Wall", "Door", "Window", "Room", "Finish", "Slab", "Roof", "Space")
              and _inside(it.bb.Center, pts)]
    furn = [it for it in inside if it.kind == "Furniture"]
    res["furniture"] = ["%s (%s, %s x %s)" % (it.label, str(getattr(it.o, "AIKind", "")).replace("_", " "),
                                               fl(it.bb.XLength), fl(it.bb.YLength)) for it in furn][:n]
    other = [it for it in inside if it.kind != "Furniture"]
    if other:
        res["also"] = ["%s (%s)" % (it.label, it.kind) for it in other][:n]
    fins = {k: v for k, v in spec.items() if v}
    built = [o.Label for o in d.Objects if getattr(o, "AIFinish", None) == r["name"]]
    if fins or built:
        res["finishes"] = dict(fins, **({"objects": built} if built else {}))
    checks_txt = ""
    if str(rules or "").strip().lower() not in ("none", "off", "no", "0", "false"):
        rows, note = _code_checks(d, r, clear or area, width, height, win_area, rules)
        if rows is not None:
            res["checks"] = rows
            bad = [x for x in rows if not x["ok"]]
            checks_txt = "; code: %s" % ("all %d checks pass" % len(rows) if not bad else ", ".join(
                "%s %s (need %s)" % (x["check"], x["found"], x["need"]) for x in bad) + " FAIL")
        else:
            res["checks_note"] = note
    door_t = ", ".join("%s %s %s on %s side to %s" % (o["kind"].lower(), o["id"], o["size"], o["side"], o["to"])
                       for o in ops[:6])
    res["summary"] = "%s on %s: %s (%s)%s, %s; %s; furniture: %s%s" % (
        r["name"], lvname, res["area"], res["size"], (", clear " + res["clear_area"]) if "clear_area" in res else "",
        res.get("ceiling", "no ceiling height known"), door_t or "no doors or windows",
        ", ".join(it.label for it in furn[:8]) or "none", checks_txt)
    return res


def _bbox2(pts):
    bb = FreeCAD.BoundBox()
    for p in pts:
        bb.add(p)
    return bb


def _face(pts):
    return Part.Face(Part.makePolygon([Vector(p.x, p.y, 0) for p in pts] + [Vector(pts[0].x, pts[0].y, 0)]))


# ------------------------------------------------------------------ compare_levels

def _stair_dims(o):
    if "AIRiser" in o.PropertiesList:
        return o.AIRiser.Value, o.AITread.Value, o.AIStairWidth.Value
    if Draft.getType(o) == "Stairs":
        return o.RiserHeight.Value, o.TreadDepth.Value, o.Width.Value
    return None


def _vals(xs, fmt=fl):
    v = sorted({round(x, 1) for x in xs})
    return ", ".join(fmt(x) for x in v) if v else "-"


def _metrics(kind, its, rooms, lvname):
    m = {}
    if kind in ("stairs", "all"):
        st = [x for x in its if x.kind == "Stairs"]
        dims = [x for x in (_stair_dims(s.o) for s in st) if x]
        m["stairs"] = str(len(st))
        if dims:
            m["stair riser"] = _vals([x[0] for x in dims])
            m["stair tread"] = _vals([x[1] for x in dims])
            m["stair width"] = _vals([x[2] for x in dims])
            m["stair rise"] = _vals([s.bb.ZLength for s in st])
    if kind in ("walls", "all"):
        ws = [x for x in its if x.kind == "Wall"]
        m["walls"] = str(len(ws))
        if ws:
            m["wall height"] = _vals([w.bb.ZLength for w in ws])
            m["wall thickness"] = _vals([w.o.Width.Value for w in ws if hasattr(w.o, "Width")])
            if kind == "walls":
                m["wall length"] = fl(sum(w.o.Length.Value for w in ws if hasattr(w.o, "Length")))
    for k, label in (("windows", "Window"), ("doors", "Door")):
        if kind in (k, "all"):
            ws = [x for x in its if x.kind == label]
            m[k] = str(len(ws))
            if ws and kind == k:
                sz = {}
                for w in ws:
                    a, b = _size(w.o, w.bb)
                    t = "%s x %s" % (fl(a), fl(b))
                    sz[t] = sz.get(t, 0) + 1
                m[k[:-1] + " sizes"] = ", ".join("%d of %s" % (c, t) for t, c in sorted(sz.items()))
                if label == "Window":
                    m["window sills"] = _vals([w.bb.ZMin - _elev(w.level) for w in ws])
    if kind in ("rooms", "all"):
        rs = [r for r in rooms if (r["level"] or "(no level)") == lvname]
        m["rooms"] = str(len(rs))
        if rs:
            m["room area"] = units.fmt_area(sum(_area(r["pts"]) for r in rs))
            if kind == "rooms":
                m["room names"] = ", ".join(sorted(r["name"] for r in rs))
    if kind in ("slabs", "all"):
        ss = [x for x in its if x.kind == "Slab"]
        m["slabs"] = str(len(ss))
        if ss and kind == "slabs":
            m["slab thickness"] = _vals([s.bb.ZLength for s in ss])
    if kind in ("furniture", "all"):
        fs = [x for x in its if x.kind == "Furniture"]
        m["furniture"] = str(len(fs))
        if fs and kind == "furniture":
            c = {}
            for f in fs:
                k2 = str(getattr(f.o, "AIKind", "item"))
                c[k2] = c.get(k2, 0) + 1
            m["furniture kinds"] = ", ".join("%d %s" % (v, k2) for k2, v in sorted(c.items()))
    return m


_CMP_KINDS = ("all", "stairs", "walls", "windows", "doors", "rooms", "slabs", "furniture")


@tool("compare_levels", "Compare the same kind of element across storeys and report what differs: kind=stairs "
      "(riser/tread/width/rise), walls (count/height/thickness/length), windows, doors (counts, sizes, sills), "
      "rooms, slabs, furniture, or all; levels='A, B' picks some", mutates=False)
def compare_levels(kind="all", levels=None):
    d = _ad()
    k = str(kind or "all").strip().lower()
    k = {"stair": "stairs", "wall": "walls", "window": "windows", "door": "doors", "room": "rooms",
         "slab": "slabs"}.get(k, k)
    if k not in _CMP_KINDS:
        _fail("unknown kind %r" % kind, "one of " + ", ".join(_CMP_KINDS))
    lvls, items = _snapshot(d)
    pick = [_find_level(d, x, lvls) for x in _refs(levels)] if levels else lvls
    if len(pick) < 2:
        _fail("need at least 2 levels to compare (found %d)" % len(pick),
              "create levels with level(...)" if len(lvls) < 2 else "levels: " + ", ".join(x.Label for x in lvls))
    rooms = _rooms(d)
    rows = {lv.Label: _metrics(k, [it for it in items if it.level is lv], rooms, lv.Label) for lv in pick}
    keys = []
    for m in rows.values():
        keys += [x for x in m if x not in keys]
    diffs, same = [], []
    for key in keys:   # a level without the element only shows in the count line
        vals = {lv: rows[lv][key] for lv in rows if rows[lv].get(key, "-") != "-"}
        if len(set(vals.values())) > 1:
            diffs.append("%s: %s" % (key, "; ".join("%s %s" % (lv, v) for lv, v in vals.items())))
        else:
            same.append("%s %s" % (key, next(iter(vals.values()))))
    res = {"id": pick[0].Label, "kind": k, "levels": rows, "differences": diffs, "same": same}
    res["summary"] = "%s across %s: %s%s" % (
        k, ", ".join(rows), ("%d difference(s): " % len(diffs) + " | ".join(diffs)) if diffs else "no differences",
        (". Same on all: " + ", ".join(same)) if same else "")
    return res


# ------------------------------------------------------------------ describe

_KB = [None]
_NOISE = {"Proxy", "ExpressionEngine", "_ElementMapVersion", "Shape", "Label2", "Visibility", "ShapeMaterial",
          "IfcData", "IfcProperties", "Content", "Group", "_GroupTouched", "ArchSketchData", "ArchSketchEdges",
          "ArchSketchPropertySet"}
_UNIT = {"Length": "length", "Distance": "length", "VectorDistance": "length", "Angle": "angle", "Area": "area",
         "Volume": "volume", "Percent": "percent", "Enumeration": "choice", "Bool": "true/false", "Integer": "count",
         "Float": "number", "Link": "object", "LinkList": "objects", "Placement": "position + rotation",
         "Vector": "vector", "String": "text", "Color": "colour", "Speed": "speed", "Force": "force"}


def _kb():
    if _KB[0] is None:
        here = os.path.dirname(os.path.realpath(__file__))
        for p in (os.environ.get("AIBRIDGE_KB_DB"), os.path.join(here, "..", "..", "..", "kb", "knowledge.sqlite")):
            if p and os.path.exists(p):
                c = sqlite3.connect("file:%s?mode=ro" % os.path.normpath(p), uri=True, check_same_thread=False)
                cols = [r[1] for r in c.execute("PRAGMA table_info(object_property)")]
                _KB[0] = (c, "effect" in cols)
                break
        else:
            _KB[0] = (None, False)
    return _KB[0]


def _type_row(c, o):
    px = getattr(o, "Proxy", None)
    if px is not None and not isinstance(px, (str, int, float)):
        full = "%s.%s" % (type(px).__module__, type(px).__name__)
        rows = c.execute("SELECT * FROM object_type WHERE proxy_class = ? OR proxy_class LIKE ?",
                         (full, "%." + type(px).__name__)).fetchall()
        rows = [r for r in rows if full == r["proxy_class"] or full.endswith("." + r["proxy_class"])]
        if rows:
            return max(rows, key=lambda r: len(r["proxy_class"]))
    return c.execute("SELECT * FROM object_type WHERE id = ?", (o.TypeId,)).fetchone()


def _short_type(t):
    return (t or "").split("::")[-1].replace("Property", "") or "?"


def _fmt_val(o, name, ptype):
    try:
        v = getattr(o, name)
    except Exception:
        return None
    t = _short_type(ptype)
    if v is None:
        return "none"
    if hasattr(v, "Value") and hasattr(v, "Unit"):
        if t in ("Length", "Distance") or str(v.Unit) == "Unit: mm (1,0,0,0,0,0,0,0) [Length]":
            return fl(v.Value)
        if t == "Angle":
            return units.fmt_angle(v.Value)
        if t == "Area":
            return units.fmt_area(v.Value)
        if t == "Volume":
            return units.fmt_volume(v.Value)
        return v.UserString
    if isinstance(v, FreeCAD.Placement):
        b, r = v.Base, v.Rotation
        s = "at (%s, %s, %s)" % (fl(b.x), fl(b.y), fl(b.z))
        if abs(r.Angle) > 1e-9:
            ax = r.Axis
            s += ", turned %s about (%g, %g, %g)" % (units.fmt_angle(math.degrees(r.Angle)), round(ax.x, 3),
                                                      round(ax.y, 3), round(ax.z, 3))
        return s
    if isinstance(v, FreeCAD.Vector):
        if t == "VectorDistance":
            return "(%s, %s, %s)" % (fl(v.x), fl(v.y), fl(v.z))
        return "(%g, %g, %g)" % (round(v.x, 4), round(v.y, 4), round(v.z, 4))
    if hasattr(v, "TypeId") and hasattr(v, "Label"):
        return v.Label
    if isinstance(v, (list, tuple)):
        if t == "Color" or (len(v) in (3, 4) and all(isinstance(x, float) for x in v)):
            return "(%s)" % ", ".join("%.2f" % x for x in v)
        lab = [x.Label if hasattr(x, "Label") else str(x) for x in v[:6]]
        return "[%s%s]" % (", ".join(lab), ", +%d more" % (len(v) - 6) if len(v) > 6 else "")
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return "%g" % v
    if isinstance(v, str):
        return v if len(v) <= 80 else v[:77] + "..."
    if isinstance(v, dict):
        return "{%d entries}" % len(v)
    return type(v).__name__


def _made_by(d, o):
    """The timeline step whose result named this object: 'step 12: stairs_shaped shape=L ...'."""
    try:
        from .. import replay
        for st in reversed(replay.steps(d)):
            r = st.get("result") or {}
            if o.Label == r.get("id") or o.Label in (r.get("ids") or []) or o.Label in (r.get("made") or []):
                args = " ".join("%s=%s" % (k, v) for k, v in (st.get("args") or {}).items())
                return ("step %s: %s %s" % (st.get("n"), st.get("tool"), args))[:200]
    except Exception:
        pass
    if "AIArgs" in o.PropertiesList:
        try:
            return "furniture " + " ".join("%s=%s" % kv for kv in json.loads(o.AIArgs).items())
        except ValueError:
            pass
    return None


def _doc_line(s, n=140):
    s = re.sub(r"\s+", " ", (s or "")).strip()
    cut = s.find(". ")
    s = s[:cut + 1] if 0 < cut < n else s
    return s if len(s) <= n else s[:n - 3] + "..."


def _ops(c, tid, parents):
    """{create: [...], edit: ['tool (props)'], generic: [...], api: [...], gui: [...]} from operation_applies."""
    out = {}
    ids = [tid] + parents
    q = "SELECT type_id, cap_id, op, via, properties_json FROM operation_applies WHERE type_id IN (%s)" % ",".join(
        "?" * len(ids))
    for t, cap, op, via, pj in c.execute(q, ids).fetchall() + c.execute(
            "SELECT type_id, cap_id, op, via, properties_json FROM operation_applies WHERE type_id = '*'").fetchall():
        kind, _s, name = cap.partition(":")
        props = json.loads(pj) if pj else []
        if op == "create" and t == tid:
            out.setdefault("create", []).append(name)
        elif op == "edit" and t == tid:
            out.setdefault("edit", []).append("%s (%s)" % (name, ", ".join(props)) if props else name)
        elif op == "generic_edit":
            out.setdefault("generic", []).append(name)
        elif op == "api_create" and t == tid:
            out.setdefault("api", []).append(via)
        elif op == "gui_create" and t == tid:
            out.setdefault("gui", []).append(name)
    return {k: sorted(set(v)) for k, v in out.items()}


def _maker_props(c, tid):
    s = set()
    for (pj,) in c.execute("SELECT properties_json FROM operation_applies WHERE type_id = ? AND op = 'api_create'",
                           (tid,)).fetchall():
        s.update(json.loads(pj) if pj else [])
    return s - {"Label", "Placement", "Base"}


def _editors(c, tid, prop):
    return sorted({cap.partition(":")[2] for cap, pj in c.execute(
        "SELECT cap_id, properties_json FROM operation_applies WHERE type_id = ? AND op IN ('edit', 'create')",
        (tid,)).fetchall() if pj and prop in json.loads(pj)})


@tool("describe", "What an object is and what can be done with it: type and docs, editable properties with current "
      "values, units, allowed values and short docs (own first, then inherited), which tools create/edit it and which "
      "operations apply; prop=<name> explains one property; detail=full lists every property", mutates=False)
def describe(ref, prop=None, detail="summary", limit=40):
    d = _ad()
    o = _obj(ref)
    det, n = _detail(detail), _limit(limit, 40, 400)
    c, has_effect = _kb()
    row = None
    if c is not None:
        c.row_factory = sqlite3.Row
        row = _type_row(c, o)
    tid = row["id"] if row is not None else o.TypeId
    kind = _kind(o) or _short_type(o.TypeId)
    res = {"id": o.Label, "kind": kind, "type": tid}
    what = "%s %s is a %s" % (kind, o.Label, tid)
    if row is not None:
        res["workbench"] = row["workbench"]
        dl = _doc_line(row["describe"] or row["wiki_text"] or "", 160)
        if dl and not dl.lower().startswith(("the %s class" % row["name"].lower(),)):
            res["what"] = dl
    tags = {p: getattr(o, p) for p in ("AIBimx", "AIKind", "AISize", "AIMaterial", "AIFinish") if p in o.PropertiesList}
    if tags:
        res["tags"] = {k: str(v) for k, v in tags.items()}
    made = _made_by(d, o)
    if made:
        res["made_by"] = made
    bb = _bb(o)
    if bb is not None:
        lv = _level_for(d, o, bb, _storeys(d))
        res["level"] = lv.Label if lv is not None else "(no level)"
        res["size"] = "%s x %s x %s" % (fl(bb.XLength), fl(bb.YLength), fl(bb.ZLength))
    parents = []
    db_props = {}
    if row is not None:
        p = row["parent_id"]
        while p and len(parents) < 8:
            parents.append(p)
            r2 = c.execute("SELECT parent_id FROM object_type WHERE id = ?", (p,)).fetchone()
            p = r2["parent_id"] if r2 is not None else None
        cols = "name, prop_type, grp, doc, enum_json, defined_in, inherited" + (", effect" if has_effect else "")
        for r2 in c.execute("SELECT %s FROM object_property WHERE type_id = ? ORDER BY inherited, name" % cols, (tid,)):
            db_props[r2["name"]] = r2
    maker = _maker_props(c, tid) if row is not None else set()
    live = list(o.PropertiesList)

    def entry(name, full=False):
        try:
            ptype = o.getTypeIdOfProperty(name)
        except Exception:
            return None
        e = {"name": name}
        val = _fmt_val(o, name, ptype)
        if val is not None:
            e["value"] = val
        st = _short_type(ptype)
        e["type"] = st
        u = _UNIT.get(st)
        if u:
            e["unit"] = u
        if st == "Enumeration":
            try:
                e["allowed"] = list(o.getEnumerationsOfProperty(name))
            except Exception:
                pass
        r2 = db_props.get(name)
        doc = (r2["doc"] if r2 is not None else None) or o.getDocumentationOfProperty(name)
        if doc:
            e["doc"] = doc.strip() if full else _doc_line(doc, 110)
        if r2 is None:
            e["from"] = "added by a tool" if name.startswith("AI") or name.startswith("Plan") else "this object"
        elif r2["inherited"]:
            e["from"] = r2["defined_in"]
        mode = o.getEditorMode(name) or []
        if "ReadOnly" in mode:
            e["effect"] = "read-only (computed)"
        elif has_effect and r2 is not None and r2["effect"]:
            e["effect"] = r2["effect"]
        elif name in maker:
            e["effect"] = "shape (maker input)"
        return e
    if prop is not None:
        if prop not in live:
            cand = [x for x in live if x.lower() == str(prop).lower()]
            if not cand:
                _fail("%s has no property %r" % (o.Label, prop), "properties: " + ", ".join(
                    x for x in live if x not in _NOISE)[:600])
            prop = cand[0]
        e = entry(prop, True)
        if row is not None:
            e["edited_by"] = _editors(c, tid, prop) + ["set_prop"]
        res["property"] = e
        res["summary"] = "%s.%s = %s (%s%s)%s" % (o.Label, prop, e.get("value"), e["type"], (
            ", one of " + "/".join(e["allowed"])) if e.get("allowed") else "", (": " + _doc_line(e.get("doc", ""), 160))
            if e.get("doc") else "")
        return res
    own = [x for x in live if x in db_props and not db_props[x]["inherited"]]
    added = [x for x in live if x not in db_props]
    ifc = [x for x in added if o.getGroupOfProperty(x) == "IFC Attributes"]
    ai = [x for x in added if x not in ifc and x.startswith(("AI", "Plan"))]
    rest = [x for x in added if x not in ifc and x not in ai]
    inh = [x for x in live if x in db_props and db_props[x]["inherited"]]
    rows = []
    for name in sorted(ai) + sorted(own) + sorted(rest) + sorted(inh) + sorted(ifc):
        if name in tags or name == "AIArgs":
            continue
        mode = o.getEditorMode(name) or []
        if det == "summary" and (name in _NOISE or "Hidden" in mode or (
                name in inh and db_props[name]["grp"] in ("Base", None) and name not in ("Label", "Placement"))):
            continue
        e = entry(name)
        if e is not None:
            rows.append(e)
    shown = rows[:n]
    res["properties"] = shown
    if len(rows) > n:
        res["more"] = "%d more properties: limit=%d or prop=<name>" % (len(rows) - n, len(rows))
    if FreeCAD.GuiUp and det == "full" and getattr(o, "ViewObject", None) is not None:
        vo = o.ViewObject
        res["display"] = [{"name": x, "value": _fmt_val(vo, x, vo.getTypeIdOfProperty(x)), "effect": "display only"}
                          for x in ("Visibility", "DisplayMode", "ShapeColor", "Transparency", "LineWidth")
                          if x in vo.PropertiesList]
    if row is not None:
        ops = _ops(c, tid, parents)
        res["tools"] = {"create": sorted(set(json.loads(row["tools_create_json"] or "[]")) | set(ops.get("create", []))),
                        "edit": ops.get("edit", []) or json.loads(row["tools_edit_json"] or "[]"),
                        "generic": ops.get("generic", [])}
        if ops.get("api"):
            res["api"] = ops["api"][:4]
        if ops.get("gui"):
            res["gui_commands"] = ops["gui"][:6]
        res["inherits"] = parents
    else:
        res["note"] = "knowledge DB not found or type unknown: live properties only"
    shape_p = [e["name"] for e in shown if str(e.get("effect", "")).startswith("shape")]
    edit_t = [x.split(" (")[0] for x in res.get("tools", {}).get("edit", [])]
    res["summary"] = "%s%s. %d editable properties shown (%s)%s. Create with: %s. Edit with: %s" % (
        what, (" (%s)" % res["what"]) if res.get("what") else "", len(shown),
        ", ".join(e["name"] + ("=" + str(e["value"]) if "value" in e and len(str(e["value"])) < 24 else "")
                  for e in shown[:10]) + (" ..." if len(shown) > 10 else ""),
        ("; shape inputs: " + ", ".join(shape_p[:8])) if shape_p else "",
        ", ".join(res.get("tools", {}).get("create", [])[:8]) or "-",
        ", ".join(edit_t[:8] + res.get("tools", {}).get("generic", [])[:2]) or "set_prop")
    return res


DOCS = {
    "levels": {
        "detail": "summary (counts per level) or full (also every object's label per level)",
        "limit": "most rooms/objects listed per level (default 30)",
        "example": "levels detail=full"},
    "where": {
        "refs": "one label, or several as 'A, B' or a JSON list; walls, doors, windows, rooms, furniture, stairs, "
                "solids",
        "limit": "how many nearest walls and openings to list (default 3, max 20)",
        "detail": "summary or full (full keeps the bounding box for every object)",
        "example": "where refs='Main door, Bed'"},
    "relation": {
        "a": "first object, comma list, or a group/level/assembly label (its members count as one block)",
        "b": "second object or group, same forms as a",
        "tol": "tolerance for touching and alignment, units ok (default 5mm)",
        "example": "relation a='Stairs' b='First Floor' tol=1/4in"},
    "objects_at": {
        "at": "a point 'x,y' (or 'x,y,z': z picks the level); things whose footprint contains it",
        "region": "instead of at: rectangle by two opposite corners 'x1,y1; x2,y2'",
        "room": "instead of at: a room name; lists what stands in it and the walls/openings on its edge",
        "level": "storey label; only things on that level (default: all levels for at/region)",
        "kind": "filter: walls, doors, windows, openings, rooms, furniture, stairs, slabs, columns ... (comma list)",
        "radius": "search radius around at, units ok (default 0)",
        "limit": "most labels listed per kind (default 30)",
        "example": "objects_at at='14ft,16ft' level='Ground Floor' radius=1ft"},
    "room_summary": {
        "room": "room name (plan_room or room/Arch space); a unique part of the name is enough",
        "rules": "nbc2016 (default) runs the room's area/width/height/window checks; 'none' skips; "
                 "'habitable_area=10, riser_max=0.18' overrides values like bylaw_check",
        "limit": "most openings/furniture listed (default 20)",
        "example": "room_summary room='Bedroom' rules=nbc2016"},
    "compare_levels": {
        "kind": "all (counts + wall height + stairs), stairs, walls, windows, doors, rooms, slabs or furniture",
        "levels": "optional comma list of level labels to compare (default every level)",
        "example": "compare_levels kind=stairs"},
    "describe": {
        "ref": "object label or name",
        "prop": "optional: one property to explain in full (value, unit, allowed values, doc, tools that edit it)",
        "detail": "summary (editable, own first, noise hidden) or full (every property; display props in the GUI)",
        "limit": "most properties listed (default 40)",
        "example": "describe ref='Exterior wall' prop=Align"},
}
