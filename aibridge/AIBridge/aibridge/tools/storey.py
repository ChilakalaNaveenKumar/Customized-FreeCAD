"""Storey tools: repeat_storey, unlink_storey, shift_levels, storey_check, storey_fix, plus the IFC export expansion."""
import json
import math
import os
import re
import tempfile

import Arch
import Draft
import FreeCAD
import Part
from FreeCAD import Vector

from .. import units
from ..registry import ToolFailed, doc as _doc, obj as _obj, tool
from .bim import _guard, _level, _members, _shift

fl = units.fmt_len
CATS = ("walls", "openings", "slabs", "stairs", "railings", "furniture", "finishes", "rooms", "structure", "roof",
        "other")
DEFAULT_CATS = tuple(c for c in CATS if c != "roof")
BIM_TYPES = {"Wall": "walls", "Window": "openings", "Stairs": "stairs", "Space": "rooms", "Roof": "roof"}
IFC_KIND = {"Slab": "slabs", "Stair": "stairs", "Stair Flight": "stairs", "Railing": "railings",
            "Column": "structure", "Beam": "structure", "Footing": "structure", "Roof": "roof", "Covering": "finishes",
            "Furniture": "furniture", "Furnishing Element": "furniture", "Wall": "walls", "Door": "openings",
            "Window": "openings"}
TOL = 50.0


def _fail(msg, hint=None):
    raise ToolFailed(msg, hint)


# ------------------------------------------------------------------ helpers

def _storeys(d):
    return sorted([o for o in d.Objects if getattr(o, "IfcType", "") == "Building Storey"],
                  key=lambda o: o.Placement.Base.z)


def _z(s):
    return s.Placement.Base.z


def _f2f(S, k):
    """Floor-to-floor height of storey k (its own Height for the top storey)."""
    return _z(S[k + 1]) - _z(S[k]) if k + 1 < len(S) else S[k].Height.Value


def _typical(s):
    name = getattr(s, "AITypical", "") or ""
    return s.Document.getObject(name) if name else None


def _linked_floors(d, typ):
    return [s for s in _storeys(d) if getattr(s, "AITypical", "") == typ.Name]


def _set_prop(o, name, val, doc="repeat_storey data"):
    if name not in o.PropertiesList:
        o.addProperty("App::PropertyString", name, "AI", doc)
    setattr(o, name, val)


def _is_link(o):
    return o.TypeId == "App::Link"


def _src(o):
    return o.LinkedObject if _is_link(o) else o


def _kind(o):
    """Category of a building element, or None for helpers, 2D and site objects."""
    if _is_link(o):
        o = o.LinkedObject
        if o is None:
            return "other"
    if o.TypeId == "App::Part":
        return "furniture" if "AIKind" in o.PropertiesList else None
    if "AIFinish" in o.PropertiesList:
        return "finishes"
    t = Draft.getType(o)
    if t in BIM_TYPES:
        return BIM_TYPES[t]
    ifc = getattr(o, "IfcType", "") or ""
    if t in ("Structure", "Component", "Equipment", "Panel", "Frame", "CurtainWall", "Pipe", "Rebar", "Truss", "Fence"):
        return IFC_KIND.get(ifc, "other")
    return None


def _helper(o):
    """Base outline, void or body of another element: it travels with its owner."""
    for p in o.InList:
        if getattr(p, "Base", None) is o and not _is_link(p):
            return True
        for prop in ("Subtractions", "Additions", "Armatures", "Tool"):
            v = getattr(p, prop, None)
            if isinstance(v, list) and o in v:
                return True
    return False


def _shape(o):
    try:
        s = Part.getShape(o)
    except Exception:
        return None
    return None if s is None or s.isNull() else s


def _zref(o, sh):
    k = _kind(o)
    bb = sh.BoundBox
    if k in ("slabs", "roof") or (k == "finishes" and getattr(_src(o), "AIFinishPart", "") == "floor"):
        return bb.ZMax
    return bb.ZMin + min(bb.ZLength / 2.0, 300.0)   # stairs and sunken items reach a little below their floor


def _home(S, z):
    best = S[0]
    for s in S:
        if _z(s) <= z + TOL:
            best = s
    return best


def _continuous(o, sh, S):
    """Lift shafts and other elements that run through several storeys (never repeated, stretched on raise)."""
    tag = (getattr(_src(o), "AIBimx", "") or "") + " " + _src(o).Label
    if "shaft" in tag.lower() and _kind(o) in ("walls", "structure", "other"):
        return True
    k = S.index(_home(S, _zref(o, sh)))
    return _kind(o) in ("walls", "structure", "other") and sh.BoundBox.ZLength > 1.6 * max(_f2f(S, k), 1.0)


def _parent_storeys(o):
    out, seen = [], set()

    def up(x):
        for g in x.InList:
            if g.Name in seen or x not in (getattr(g, "Group", None) or []):
                continue
            seen.add(g.Name)
            if getattr(g, "IfcType", "") == "Building Storey":
                out.append(g)
            elif g.isDerivedFrom("App::DocumentObjectGroup"):
                up(g)
    up(o)
    return out


def _elements(d):
    """Every building element (real or link) that must sit in exactly one storey."""
    out = []
    for o in d.Objects:
        if getattr(o, "IfcType", "") in ("Building Storey", "Building", "Site"):
            continue
        if _kind(o) is None or (not _is_link(o) and _helper(o)):
            continue
        if any(p.TypeId == "App::Part" and o in p.Group for p in o.InList):
            continue   # a part of a furniture assembly
        out.append(o)
    return out


def _put(o, s):
    """Make o a member of storey s only (out of plain groups and other storeys)."""
    for g in list(o.InList):
        grp = getattr(g, "Group", None)
        if g is not s and isinstance(grp, list) and o in grp and (
                g.isDerivedFrom("App::DocumentObjectGroup") or getattr(g, "IfcType", "") == "Building Storey"):
            g.Group = [x for x in grp if x is not o]
    if o not in s.Group:
        s.Group = s.Group + [o]


def _free(d, base):
    n, k = base, 2
    while d.getObjectsByLabel(n):
        n, k = "%s (%d)" % (base, k), k + 1
    return n


def _names(v):
    if v is None:
        return []
    if isinstance(v, (list, tuple)):
        return [str(x).strip() for x in v if str(x).strip()]
    s = str(v).strip()
    if s.startswith("["):
        try:
            return [str(x).strip() for x in json.loads(s)]
        except ValueError:
            pass
    return [x.strip() for x in re.split(r"[;,]", s) if x.strip()]


def _cats(include):
    s = str(include or "all").strip().lower()
    if s in ("all", "*", ""):
        return set(DEFAULT_CATS)
    out = set()
    alias = {"wall": "walls", "doors": "openings", "windows": "openings", "door": "openings", "window": "openings",
             "slab": "slabs", "floors": "slabs", "stair": "stairs", "railing": "railings", "balcony": "railings",
             "room": "rooms", "spaces": "rooms", "finish": "finishes", "columns": "structure", "beams": "structure",
             "roofs": "roof", "furnishings": "furniture"}
    for c in _names(s):
        c = alias.get(c, c)
        if c == "all":
            out |= set(DEFAULT_CATS)
        elif c not in CATS:
            _fail("unknown include %r" % c, "use all or any of: " + ", ".join(CATS))
        else:
            out.add(c)
    return out


# ------------------------------------------------------------------ typical floor contents

def _typical_elements(d, src, cats, adopt=True):
    """(elements to repeat, adopted labels, skipped continuous labels) of the typical storey src."""
    S = _storeys(d)
    adopted, cont, out = [], [], []
    if adopt:
        for o in _elements(d):
            if _is_link(o) or _parent_storeys(o):
                continue
            sh = _shape(o)
            if sh is not None and _home(S, _zref(o, sh)) is src and not _continuous(o, sh, S):
                _put(o, src)
                adopted.append(o.Label)
    shafts = _shafts(d, S)
    for o in _members(src):
        if _is_link(o) or _kind(o) is None or _helper(o):
            continue
        sh = _shape(o)
        if sh is None:
            continue
        if _continuous(o, sh, S):
            cont.append(o.Label)
            continue
        c = sh.BoundBox.Center
        if any(b.XMin - 1 <= c.x <= b.XMax + 1 and b.YMin - 1 <= c.y <= b.YMax + 1 for b in shafts):
            continue   # lift car and landing doors belong to the shaft, which serves every floor already
        if _kind(o) in cats:
            out.append(o)
    return out, adopted, cont


def _shafts(d, S):
    out = []
    for o in _elements(d):
        sh = None if _is_link(o) else _shape(o)
        if sh is not None and _continuous(o, sh, S):
            out.append(sh.BoundBox)
    return out


def _excepts(exclude, targets, typical):
    """{storey name: set(typical labels)} from 'First: Sofa, Bed; Second: Stairs', a list (all floors) or JSON."""
    out = {t.Name: set() for t in targets}
    if exclude in (None, "", [], {}):
        return out
    ex = exclude
    if isinstance(ex, str) and ex.strip()[:1] in "{[":
        try:
            ex = json.loads(ex)
        except ValueError:
            _fail("exclude is not valid JSON", "e.g. exclude='First: Sofa; Second: Stairs, Bed' or a label list")
    if isinstance(ex, dict):
        items = list(ex.items())
    elif isinstance(ex, (list, tuple)):
        items = [("*", ex)]
    else:
        items = []
        for part in str(ex).split(";"):
            k, sep, v = part.partition(":")
            items.append((k, v) if sep else ("*", k))
    have = {o.Label for o in typical}
    for k, v in items:
        k = str(k).strip()
        if k.lower() in ("*", "all", ""):
            keys = list(out)
        else:
            s = _obj(k)
            if s.Name not in out:
                _fail("exclude names %s, which is not one of the target floors" % s.Label,
                      "targets: " + ", ".join(t.Label for t in targets))
            keys = [s.Name]
        for lab in _names(v):
            if lab not in have:
                _fail("%r is not on the typical floor" % lab, "typical floor elements: " + ", ".join(
                    sorted(have)[:25]))
            for key in keys:
                out[key].add(lab)
    for key, labs in out.items():
        for o in typical:   # a wall left out takes its doors and windows with it
            if Draft.getType(o) == "Window" and any(h.Label in labs for h in (o.Hosts or [])):
                labs.add(o.Label)
    return out


def _link(d, s, e, dz):
    lk = d.addObject("App::Link", "Link")
    lk.LinkedObject = e
    lk.LinkTransform = True
    lk.Placement = FreeCAD.Placement(Vector(0, 0, dz), FreeCAD.Rotation())
    lk.Label = _free(d, "%s @%s" % (e.Label, s.Label))
    s.Group = s.Group + [lk]
    return lk


def _sync(d, typ, s, elems, skip):
    """Links in s for every typical element not skipped; stale ones removed. Returns (added, removed)."""
    dz = _z(s) - _z(typ)
    want = {e.Name: e for e in elems if e.Label not in skip}
    have = {}
    removed = 0
    for lk in [m for m in s.Group if _is_link(m)]:
        src = lk.LinkedObject
        if src is None or (src.Name not in want and src in _members(typ)) or src.Name in have:
            d.removeObject(lk.Name)
            removed += 1
            continue
        have[src.Name] = lk
        pl = FreeCAD.Placement(lk.Placement)
        pl.Base = Vector(0, 0, dz)
        lk.Placement = pl
    added = 0
    for n, e in want.items():
        if n not in have:
            _link(d, s, e, dz)
            added += 1
    return added, removed


def _check_links(d, s, typ):
    dz = _z(s) - _z(typ)
    bad = []
    for lk in [m for m in s.Group if _is_link(m) and m.LinkedObject is not None]:
        a, b = _shape(lk), _shape(lk.LinkedObject)
        if a is None or b is None:
            continue
        if (a.BoundBox.Center - b.BoundBox.Center - Vector(0, 0, dz)).Length > 0.5:
            bad.append(lk.Label)
    return bad


# ------------------------------------------------------------------ repeat / unlink

def _new_storeys(d, src, count, height, name):
    from .bim import level as _mk_level
    n = int(count)
    if n < 1 or n > 60:
        _fail("count must be 1 to 60")
    fh = units.length(height) if height is not None else src.Height.Value
    if fh < 1500:
        _fail("floor height %s is too low" % fl(fh), "give height= the floor-to-floor height, e.g. 3m or 10ft")
    S = _storeys(d)
    out, made = [], []
    prefix = str(name).strip() if name else "Floor"
    above = [s for s in S if _z(s) > _z(src) + 1]
    for k in range(1, n + 1):
        z = _z(src) + k * fh
        hit = [s for s in S if abs(_z(s) - z) < 1.0]
        if hit:
            out.append(hit[0])
            continue
        clash = [s for s in above if _z(s) < z + fh - 1 and _z(s) + s.Height.Value > z + 1]
        if clash:
            _fail("a new floor at %s would overlap %s (%s)" % (fl(z), clash[0].Label, fl(_z(clash[0]))),
                  "use levels=<existing labels> to repeat onto existing floors, or give height= to stack differently")
        lab = "%s %d" % (prefix, len([x for x in _storeys(d) if _z(src) + 1 < _z(x) < z]) + 1)
        lab = _free(d, lab)
        _mk_level.__wrapped__(name=lab, elevation="%.4fmm" % z, height="%.4fmm" % fh)
        s = d.getObjectsByLabel(lab)[0]
        out.append(s)
        made.append(lab)
    return out, made


@tool("repeat_storey", "Typical floor: repeat one storey onto the storeys above (count=N new floors, or levels=...) "
      "as links that follow every edit of the typical floor (mode=copy: real copies); include=..., exclude per floor")
def repeat_storey(source, count=None, levels=None, height=None, include="all", exclude=None, mode="link", name=None):
    d = _doc()
    src = _level(source)[0]
    if _typical(src) is not None:
        _fail("%s is itself a linked copy of %s" % (src.Label, _typical(src).Label),
              "repeat %s instead, or unlink_storey %s first" % (_typical(src).Label, src.Label))
    mode = str(mode).strip().lower()
    if mode not in ("link", "copy"):
        _fail("mode must be link or copy", "link = follows the typical floor; copy = independent real elements")
    if (count is None) == (levels is None):
        _fail("give count=N (new floors stacked above %s) or levels='First, Second'" % src.Label)
    cats = _cats(include)
    with _guard(d):
        if levels is not None:
            targets = [_level(x)[0] for x in _names(levels)]
            if not targets:
                _fail("levels is empty", "e.g. levels='First, Second'")
            made = []
        else:
            targets, made = _new_storeys(d, src, count, height, name)
        for t in targets:
            if t is src:
                _fail("%s cannot repeat onto itself" % src.Label)
            if _linked_floors(d, t):
                _fail("%s is the typical floor of %s" % (t.Label, ", ".join(x.Label for x in _linked_floors(d, t))),
                      "pick other target floors")
            other = _typical(t)
            if other is not None and other is not src:
                _fail("%s already repeats %s" % (t.Label, other.Label), "unlink_storey level=%s first" % t.Label)
        elems, adopted, cont = _typical_elements(d, src, cats)
        if not elems:
            _fail("%s has nothing to repeat for include=%s" % (src.Label, include),
                  "build the typical floor first (walls_from_plan level=%s), or widen include" % src.Label)
        skip = _excepts(exclude, targets, elems)
        per, total = [], 0
        for t in targets:
            dz = _z(t) - _z(src)
            if mode == "link":
                added, removed = _sync(d, src, t, elems, skip[t.Name])
                _set_prop(t, "AITypical", src.Name, "typical storey this floor links to (repeat_storey)")
                _set_prop(t, "AIRepeatInclude", ",".join(sorted(cats)))
                _set_prop(t, "AIRepeatExcept", json.dumps(sorted(skip[t.Name])))
                n = len([m for m in t.Group if _is_link(m)])
                total += added
                per.append("%s (%s, %d linked%s)" % (t.Label, "%+.3f m" % (dz / 1000.0) if not units.doc_imperial(d)
                                                   else fl(dz), n, (", %d stale removed" % removed) if removed else ""))
            else:
                n = _copy_onto(d, src, t, [e for e in elems if e.Label not in skip[t.Name]], dz)
                total += n
                per.append("%s (%s, %d copied)" % (t.Label, fl(dz), n))
        d.recompute()
        bad = [b for t in targets if mode == "link" for b in _check_links(d, t, src)]
        if bad:
            _fail("linked elements did not land at their floor: " + ", ".join(bad[:5]), "report this; it was undone")
    by = {}
    for e in elems:
        by[_kind(e)] = by.get(_kind(e), 0) + 1
    summ = "Typical floor %s (%d elements: %s) repeated as %s onto %s" % (
        src.Label, len(elems), ", ".join("%d %s" % (v, k) for k, v in sorted(by.items())),
        "links" if mode == "link" else "real copies", ", ".join(per))
    if made:
        summ += "; new storeys: " + ", ".join(made)
    ex = {t.Label: sorted(skip[t.Name]) for t in targets if skip[t.Name]}
    if ex:
        summ += "; left out: " + "; ".join("%s: %s" % (k, ", ".join(v)) for k, v in ex.items())
    if adopted:
        summ += "; put %d loose item%s into %s first (%s)" % (len(adopted), "" if len(adopted) == 1 else "s",
                                                              src.Label, ", ".join(adopted[:6]))
    if cont:
        summ += "; not repeated, they run through every floor: " + ", ".join(cont)
    if mode == "link":
        summ += ". Edits to %s now show on every linked floor; unlink_storey makes one floor independent" % src.Label
    return {"id": src.Label, "summary": summ, "storeys": [t.Label for t in targets], "elements": len(elems),
            "created": total, "new_storeys": made, "excluded": ex}


def _copy_onto(d, src, t, elems, dz):
    """Real verified copies of elems moved by dz into storey t (not in src). Returns how many."""
    from .copy import _one_copy
    if not elems:
        return 0
    pairs, _n, _c = _one_copy(elems, Vector(0, 0, dz), "floor height")
    n = 0
    for o, c in pairs:
        if o not in elems:
            d.removeObject(c.Name)   # an opening this floor leaves out
            continue
        n += 1
        _put(c, t)
        c.Label = _free(d, "%s @%s" % (o.Label, t.Label))
        _stair_args_to(o, c)
    return n


def _unlink(d, s):
    """Replace every link in storey s by a verified real copy; returns the number replaced."""
    typ = _typical(s)
    links = [m for m in s.Group if _is_link(m) and m.LinkedObject is not None]
    for lk in [m for m in s.Group if _is_link(m) and m.LinkedObject is None]:
        d.removeObject(lk.Name)
    groups = {}
    for lk in links:
        groups.setdefault(round(lk.Placement.Base.z, 3), []).append(lk)
    from .copy import _one_copy
    n = 0
    for dz, lks in groups.items():
        labels = {lk.LinkedObject.Name: lk.Label for lk in lks}
        srcs = [lk.LinkedObject for lk in lks]
        for lk in lks:
            d.removeObject(lk.Name)
        pairs, _n, _c = _one_copy(srcs, Vector(0, 0, dz), "floor height")
        for o, c in pairs:
            if o not in srcs:
                d.removeObject(c.Name)   # an opening the floor had left out
                continue
            _put(c, s)
            if Draft.getType(c) == "Window" and not any(h in [p[1] for p in pairs] for h in (c.Hosts or [])):
                c.Hosts = []
            c.Label = _free(d, labels.get(o.Name) or "%s @%s" % (o.Label, s.Label))
            _stair_args_to(o, c)
            n += 1
    d.recompute()
    _set_prop(s, "AITypical", "")
    if typ is not None:
        _set_prop(s, "AIUnlinkedFrom", typ.Name, "typical storey this floor was copied from (unlink_storey)")
    return n


@tool("unlink_storey", "Make one linked floor independent: its links to the typical floor become real copies "
      "you can change on their own (the other floors keep following the typical floor)")
def unlink_storey(level):
    d = _doc()
    s = _level(level)[0]
    typ = _typical(s)
    if typ is None:
        linked = [x.Label for x in _storeys(d) if _typical(x) is not None]
        _fail("%s is not a linked floor" % s.Label, ("linked floors: " + ", ".join(linked)) if linked else
              "no floor is linked; repeat_storey makes linked floors")
    with _guard(d):
        before = {lk.Label: _shape(lk).BoundBox for lk in s.Group if _is_link(lk) and _shape(lk) is not None}
        n = _unlink(d, s)
        d.recompute()
        moved = []
        for lab, bb in before.items():
            hit = d.getObjectsByLabel(lab)
            sh = _shape(hit[0]) if hit else None
            if sh is not None and (sh.BoundBox.Center - bb.Center).Length > 0.5:
                moved.append(lab)
        if moved:
            _fail("copies do not sit where the links were: " + ", ".join(moved[:5]), "report this; it was undone")
    return {"id": s.Label, "summary": "%s is now independent: %d linked element%s replaced by real copies in place "
            "(edits to %s no longer reach it)" % (s.Label, n, "" if n == 1 else "s", typ.Label), "copied": n}


# ------------------------------------------------------------------ stairs refit

def _stair_args(o):
    if "AIStairArgs" in o.PropertiesList and o.AIStairArgs:
        try:
            return json.loads(o.AIStairArgs)
        except ValueError:
            pass
    try:
        from .. import replay
        st = replay.steps(o.Document)
    except Exception:
        st = []
    names = {o.Label, re.sub(r" @.*$", "", o.Label)}
    for s in reversed(st):
        if s.get("tool") == "stairs_shaped" and (s.get("result") or {}).get("id") in names:
            return s.get("args") or {}
    return None


def _stair_args_to(o, c):
    if Draft.getType(o) == "Structure" and "AIRiser" in o.PropertiesList:
        a = _stair_args(o)
        if a is not None:
            _set_prop(c, "AIStairArgs", json.dumps(a), "stairs_shaped call that made the original (for refits)")


def _stair_rise(o, zfloor):
    if Draft.getType(o) == "Stairs":
        return o.Height.Value
    r = getattr(o, "AIRiser", None)
    return o.Shape.BoundBox.ZMax - zfloor + (r.Value if r is not None else 0.0)


def _is_stair(o):
    return not _is_link(o) and (Draft.getType(o) == "Stairs" or (
        Draft.getType(o) == "Structure" and getattr(o, "IfcType", "") in ("Stair", "Stair Flight")
        and "AIRiser" in o.PropertiesList))


def _refit(o, h, zfloor):
    """Re-fit stairs to a new floor-to-floor height h (more or fewer risers). Returns a sentence."""
    d = o.Document
    if Draft.getType(o) == "Stairs":
        n0, L = int(o.NumberOfSteps), o.Length.Value
        tread = L / (n0 - 1) if n0 > 1 else 280.0
        r0 = o.Height.Value / max(n0, 1)
        n = max(2, int(math.ceil(h / 180.0)))
        o.Height, o.NumberOfSteps, o.Length = h, n, (n - 1) * tread
        d.recompute()
        if o.Shape.isNull() or not o.Shape.isValid():
            _fail("%s became invalid when re-fitted" % o.Label)
        return "%s %d risers of %s -> %d of %s, run %s" % (o.Label, n0, fl(r0), n, fl(h / n), fl((n - 1) * tread))
    r0 = o.AIRiser.Value
    n0 = int(round(_stair_rise(o, zfloor) / r0)) if r0 > 0 else 0
    old = o.Shape.copy()
    args = _stair_args(o)
    new_sh, info = None, None
    from .bimx import stairs_shaped, stair_data
    if args:
        a = {k: v for k, v in args.items() if k not in ("level", "height", "steps", "split", "name")}
        a["height"] = "%.4fmm" % h
        a["name"] = _free(d, "AI stairs refit")
        before = {x.Name for x in d.Objects}
        try:
            res = stairs_shaped.__wrapped__(**a)
            tmp = d.getObjectsByLabel(res["id"])[0]
            new_sh = tmp.Shape.copy()
            info = (tmp.AIRiser.Value, tmp.AITread.Value, tmp.AIStairWidth.Value)
        except ToolFailed:
            new_sh = None
        finally:
            for x in reversed([x for x in d.Objects if x.Name not in before]):
                d.removeObject(x.Name)
        if new_sh is not None:
            new_sh.translate(Vector(0, 0, old.BoundBox.ZMin - new_sh.BoundBox.ZMin))
            ob, nb = old.BoundBox, new_sh.BoundBox
            ox = max(0.0, min(ob.XMax, nb.XMax) - max(ob.XMin, nb.XMin)) * max(
                0.0, min(ob.YMax, nb.YMax) - max(ob.YMin, nb.YMin))
            if ox < 0.4 * ob.XLength * ob.YLength:
                new_sh = None   # it was moved since it was made: scale instead
    if new_sh is None:   # no recorded call: stretch the flights about the floor
        f = h / max(_stair_rise(o, zfloor), 1.0)
        z0 = zfloor
        m = FreeCAD.Matrix()
        m.scale(1.0, 1.0, f)
        new_sh = old.translated(Vector(0, 0, -z0)).transformGeometry(m).translated(Vector(0, 0, z0))
        info = (r0 * f, getattr(o, "AITread", FreeCAD.Units.Quantity(0)).Value,
                getattr(o, "AIStairWidth", FreeCAD.Units.Quantity(0)).Value)
    base = o.Base
    base.Placement = FreeCAD.Placement()
    base.Shape = new_sh
    stair_data(o, *info)
    d.recompute()
    if o.Shape.isNull() or not o.Shape.isValid():
        _fail("%s became invalid when re-fitted" % o.Label)
    n = int(round(h / info[0])) if info[0] > 0 else 0
    out = "%s %d risers of %s -> %d of %s" % (o.Label, n0, fl(r0), n, fl(info[0]))
    if info[0] > 200.5:
        out += " (steep: rebuild it with stairs_shaped for more steps)"
    return out


# ------------------------------------------------------------------ shift levels

def _move_elem(o, dz, done):
    if o.Name in done or _is_link(o):
        return
    done.add(o.Name)
    _shift(o, Vector(0, 0, dz))
    for prop in ("Subtractions", "Additions"):
        for x in getattr(o, prop, None) or []:
            if x.Name not in done and _kind(x) is None and hasattr(x, "Placement"):
                done.add(x.Name)
                pl = FreeCAD.Placement(x.Placement)
                pl.Base = pl.Base + Vector(0, 0, dz)
                x.Placement = pl


@tool("shift_levels", "Raise or lower a storey by a distance: mode=with_above (it and every floor above), only "
      "(just it), taller (its floor-to-floor grows, floors above move up); walls, slabs, stairs (re-fitted), "
      "lift shafts and voids follow")
def shift_levels(level, by, mode="with_above", linked=None):
    d = _doc()
    lv = _level(level)[0]
    v = units.length(by)
    if abs(v) < 0.5:
        _fail("by is zero", "e.g. by=5ft or by=-300mm")
    m = str(mode).strip().lower().replace("-", "_").replace(" ", "_")
    m = {"above": "with_above", "and_above": "with_above", "height": "taller", "floor_height": "taller",
         "this": "only", "alone": "only"}.get(m, m)
    if m not in ("with_above", "only", "taller"):
        _fail("mode must be with_above, only or taller",
              "taller = this floor gets higher (e.g. 'ground floor 5 ft higher'); with_above = lift this floor and "
              "all above; only = move just this floor")
    lk_mode = None if linked is None else str(linked).strip().lower()
    if lk_mode not in (None, "unlink", "follow"):
        _fail("linked must be unlink or follow")
    S = _storeys(d)
    n, i = len(S), S.index(lv)
    delta, base = [0.0] * n, 0.0
    if m == "taller":
        delta[i] = v
    elif m == "with_above":
        if i > 0:
            delta[i - 1] = v
        else:
            base = v
    else:
        if i > 0:
            delta[i - 1] = v
        else:
            base = v
        if i < n - 1:
            delta[i] = -v
    _heights_ok(S, delta)
    with _guard(d):
        unlinked = []
        for k in range(n):
            if abs(delta[k]) < 1e-6:
                continue
            typ = _typical(S[k]) or (S[k] if _linked_floors(d, S[k]) else None)
            if typ is None:
                continue
            group = [typ] + _linked_floors(d, typ)
            if lk_mode is None:
                _fail("%s would change height, but it %s" % (S[k].Label, (
                    "is linked to the typical floor %s" % typ.Label) if typ is not S[k] else
                    "is the typical floor of %s" % ", ".join(x.Label for x in group[1:])),
                      "pass linked=unlink (make %s independent first; they keep their look) or linked=follow "
                      "(every floor of the group gets the same height change)" % ", ".join(
                          x.Label for x in (group[1:] if typ is S[k] else [S[k]])))
            if lk_mode == "unlink":
                for s in (group[1:] if typ is S[k] else [S[k]]):
                    if _typical(s) is not None:
                        _unlink(d, s)
                        unlinked.append(s.Label)
            else:
                for s in group:
                    j = S.index(s)
                    if abs(delta[j]) > 1e-6 and abs(delta[j] - delta[k]) > 1e-6:
                        _fail("linked floors %s and %s would need different height changes" % (s.Label, S[k].Label),
                              "use linked=unlink")
                    delta[j] = delta[k]
        z = [_z(s) for s in S]
        H = [s.Height.Value for s in S]
        F = [_f2f(S, k) for k in range(n)]
        zn = [z[0] + base]
        for k in range(n - 1):
            zn.append(zn[k] + (z[k + 1] - z[k]) + delta[k])
        Fn = [F[k] + delta[k] for k in range(n)]
        _heights_ok(S, delta)
        dz = [zn[k] - z[k] for k in range(n)]
        # what belongs where, measured before anything moves
        mem = {s.Name: [o for o in _members(s) if not _is_link(o) and _kind(o) is not None and not _helper(o)]
               for s in S}
        loose = [o for o in _elements(d) if not _is_link(o) and not _parent_storeys(o)]
        cont, homes, boxes = {}, {}, {}
        for o in [x for s in S for x in mem[s.Name]] + loose:
            sh = _shape(o)
            if sh is None:
                continue
            boxes[o.Name] = FreeCAD.BoundBox(sh.BoundBox)
            if _continuous(o, sh, S):
                kb = S.index(_home(S, sh.BoundBox.ZMin))
                kt = S.index(_home(S, sh.BoundBox.ZMax - TOL - 1))
                cont[o.Name] = (o, kb, kt)
        for o in loose:
            if o.Name in boxes:
                homes[o.Name] = S.index(_home(S, _zref(o, _shape(o))))
        done, moved, grown, stretched = set(), 0, [], []
        for k, s in enumerate(S):
            if abs(dz[k]) > 1e-6:
                was = {o.Name: FreeCAD.Placement(o.Placement) for o in mem[s.Name] if hasattr(o, "Placement")}
                pl = FreeCAD.Placement(s.Placement)
                pl.Base = pl.Base + Vector(0, 0, dz[k])
                s.Placement = pl
                for o in mem[s.Name]:
                    if o.Name in cont:
                        continue
                    if o.Name in was and not o.Placement.isSame(was[o.Name], 1e-7):
                        done.add(o.Name)   # the storey moved it already (MoveWithHost)
                        moved += 1
                        continue
                    _move_elem(o, dz[k], done)
                    moved += 1
        for o in loose:
            k = homes.get(o.Name)
            if k is not None and o.Name not in cont and abs(dz[k]) > 1e-6:
                _move_elem(o, dz[k], done)
                moved += 1
        for name, (o, kb, kt) in cont.items():
            if abs(dz[kb]) > 1e-6:
                _move_elem(o, dz[kb], done)
            extra = dz[kt] + (delta[kt] if kt == n - 1 else 0.0) - dz[kb]
            if abs(extra) > 1e-6 and hasattr(o, "Height") and o.Height.Value > 0:
                o.Height = o.Height.Value + extra
                stretched.append("%s %s" % (o.Label, ("+" if extra > 0 else "") + fl(extra)))
        d.recompute()
        refits = []
        for k, s in enumerate(S):
            if abs(delta[k]) > 1e-6:
                top_old = z[k] + F[k]
                for o in mem[s.Name]:
                    if o.Name in cont:
                        continue
                    if Draft.getType(o) == "Wall" and o.Height.Value > 0 and boxes.get(o.Name) and \
                            boxes[o.Name].ZMax >= top_old - TOL:
                        o.Height = o.Height.Value + delta[k]
                        grown.append(o.Label)
                    elif Draft.getType(o) == "Space" and getattr(o.Base, "TypeId", "") == "Part::Extrusion" and \
                            abs(o.Base.LengthFwd.Value - H[k]) < 1.0:
                        o.Base.LengthFwd = H[k] + delta[k]
                s.Height = H[k] + delta[k]
        d.recompute()
        for k, s in enumerate(S):
            for o in mem[s.Name] if abs(Fn[k] - F[k]) > 1e-6 else []:
                if _is_stair(o) and abs(_stair_rise(o, zn[k]) - Fn[k]) > 5.0:
                    refits.append(_refit(o, Fn[k], zn[k]))
        for s in S:
            typ = _typical(s)
            if typ is not None:
                _sync_offsets(s, typ)
        d.recompute()
        off = []
        for k, s in enumerate(S):
            for o in mem[s.Name]:
                b0, sh = boxes.get(o.Name), _shape(o)
                if b0 is None or sh is None or o.Name in cont or _is_stair(o):
                    continue
                if abs(sh.BoundBox.ZMin - b0.ZMin - dz[k]) > 1.0:
                    off.append(o.Label)
        if off:
            _fail("these did not move with their floor: " + ", ".join(off[:6]), "report this; it was undone")
    lines = []
    for k, s in enumerate(S):
        part = ["at %s -> %s" % (fl(z[k]), fl(zn[k]))] if abs(dz[k]) > 1e-6 else []
        if abs(delta[k]) > 1e-6:
            part.append("height %s -> %s" % (fl(H[k]), fl(H[k] + delta[k])))
        if part:
            lines.append("%s %s" % (s.Label, ", ".join(part)))
    summ = "%s %s by %s (%s): %s; %d element%s moved" % (
        "Raised" if v > 0 else "Lowered", lv.Label, fl(abs(v)), m.replace("_", " "), "; ".join(lines), moved,
        "" if moved == 1 else "s")
    if grown:
        summ += "; %d wall%s resized to reach the floor above" % (len(grown), "" if len(grown) == 1 else "s")
    if stretched:
        summ += "; stretched through the floors: " + ", ".join(stretched)
    if refits:
        summ += "; stairs re-fitted: " + "; ".join(refits)
    if unlinked:
        summ += "; made independent first: " + ", ".join(unlinked)
    return {"id": lv.Label, "summary": summ, "levels": {s.Label: fl(zn[k]) for k, s in enumerate(S)},
            "moved": moved, "walls_changed": len(grown), "stairs_refit": refits, "unlinked": unlinked}


def _heights_ok(S, delta):
    for k, s in enumerate(S):
        h = min(_f2f(S, k), s.Height.Value) + delta[k]
        if h < 1800:
            _fail("%s would be only %s high" % (s.Label, fl(h)), "use a smaller distance")


def _sync_offsets(s, typ):
    dz = _z(s) - _z(typ)
    for lk in s.Group:
        if _is_link(lk) and abs(lk.Placement.Base.z - dz) > 1e-6:
            pl = FreeCAD.Placement(lk.Placement)
            pl.Base = Vector(pl.Base.x, pl.Base.y, dz)
            lk.Placement = pl


# ------------------------------------------------------------------ storey check

def _issues(d):
    """[(text, fix callable or None)] for the storey structure."""
    S = _storeys(d)
    out = []
    if not S:
        return out
    blds = [o for o in d.Objects if getattr(o, "IfcType", "") == "Building"]
    for s in S:
        if not any(s in b.Group for b in blds):
            b = blds[0] if blds else None
            out.append(("%s is not in a building" % s.Label,
                        (lambda s=s, b=b: setattr(b, "Group", b.Group + [s])) if b is not None else None))
    for b in blds:
        mine = [x for x in b.Group if getattr(x, "IfcType", "") == "Building Storey"]
        if mine != sorted(mine, key=_z):
            out.append(("storeys of %s are not listed bottom to top" % b.Label,
                        lambda b=b, mine=mine: setattr(b, "Group", [x for x in b.Group if x not in mine] +
                                                       sorted(mine, key=_z))))
    for k in range(len(S) - 1):
        a, b = S[k], S[k + 1]
        gap = _z(b) - _z(a)
        if gap < 1.0:
            out.append(("%s and %s share elevation %s" % (a.Label, b.Label, fl(_z(a))), None))
        elif abs(a.Height.Value - gap) > 1.0:
            out.append(("%s is %s high but %s starts %s above it (%s)" % (
                a.Label, fl(a.Height.Value), b.Label, fl(gap), "overlap" if a.Height.Value > gap else "gap"),
                lambda a=a, gap=gap: setattr(a, "Height", gap)))
    for o in _elements(d):
        ps = _parent_storeys(o)
        sh = _shape(o)
        if sh is None:
            if _is_link(o) and o.LinkedObject is None:
                out.append(("link %s points to nothing (its source was deleted)" % o.Label,
                            lambda o=o: d.removeObject(o.Name)))
            continue
        h = _home(S, _zref(o, sh))
        cont = _continuous(o, sh, S)
        if cont:
            h = _home(S, sh.BoundBox.ZMin)
        if not ps:
            out.append(("%s is loose (in no storey); it sits on %s" % (o.Label, h.Label), lambda o=o, h=h: _put(o, h)))
        elif len(ps) > 1:
            out.append(("%s is in %d storeys (%s)" % (o.Label, len(ps), ", ".join(p.Label for p in ps)),
                        lambda o=o, h=h: _put(o, h)))
        elif ps[0] is not h and not (_is_link(o) and _typical(ps[0]) is not None):
            out.append(("%s is in %s but sits at %s, on %s" % (o.Label, ps[0].Label, fl(_zref(o, sh)), h.Label),
                        lambda o=o, h=h: _put(o, h)))
    for s in S:
        typ = _typical(s)
        if getattr(s, "AITypical", "") and typ is None:
            out.append(("%s links to a typical floor that no longer exists" % s.Label,
                        lambda s=s: _set_prop(s, "AITypical", "")))
            continue
        if typ is None:
            continue
        bad = [lk for lk in s.Group if _is_link(lk) and lk.LinkedObject is not None
               and abs(lk.Placement.Base.z - (_z(s) - _z(typ))) > 0.5]
        if bad:
            out.append(("%d link%s on %s are not at the floor's height offset (%s)" % (
                len(bad), "" if len(bad) == 1 else "s", s.Label, fl(_z(s) - _z(typ))),
                lambda s=s, typ=typ: _sync_offsets(s, typ)))
        cats = set(_names(getattr(s, "AIRepeatInclude", "") or ",".join(DEFAULT_CATS)))
        try:
            skip = set(json.loads(getattr(s, "AIRepeatExcept", "") or "[]"))
        except ValueError:
            skip = set()
        elems, _a, _c = _typical_elements(d, typ, cats, adopt=False)
        have = {lk.LinkedObject.Name for lk in s.Group if _is_link(lk) and lk.LinkedObject is not None}
        miss = [e for e in elems if e.Name not in have and e.Label not in skip]
        if miss:
            out.append(("%s is missing %d element%s added to the typical floor %s: %s" % (
                s.Label, len(miss), "" if len(miss) == 1 else "s", typ.Label, ", ".join(e.Label for e in miss[:5])),
                lambda s=s, typ=typ, elems=elems, skip=skip: _sync(d, typ, s, elems, skip)))
    for k, s in enumerate(S):
        f = _f2f(S, k)
        for o in _members(s):
            if _is_stair(o):
                r = _stair_rise(o, _z(s))
                if abs(r - f) > 10.0:
                    out.append(("%s rises %s but %s is %s floor to floor" % (o.Label, fl(r), s.Label, fl(f)),
                                lambda o=o, f=f, s=s: _refit(o, f, _z(s))))
    out += _shaft_issues(d, S)
    return out


def _shaft_issues(d, S):
    out = []
    top = _z(S[-1])
    slabs = [o for o in _elements(d) if _kind(o) == "slabs" and _shape(o) is not None]
    for o in _elements(d):
        sh = _shape(o)
        if sh is None or _is_link(o) or not _continuous(o, sh, S):
            continue
        bb = sh.BoundBox
        if bb.ZMax < top + 1000.0:
            out.append(("%s stops at %s, below the top floor %s (%s)" % (o.Label, fl(bb.ZMax), S[-1].Label, fl(top)),
                        None))
        w = getattr(o, "Width", None)
        t = w.Value if w is not None else 200.0
        if bb.XLength <= 2 * t + 10 or bb.YLength <= 2 * t + 10:
            continue
        core = Part.makeBox(bb.XLength - 2 * t - 20, bb.YLength - 2 * t - 20, bb.ZLength,
                            Vector(bb.XMin + t + 10, bb.YMin + t + 10, bb.ZMin))
        for s in slabs:
            ss = _shape(s)
            if ss.BoundBox.ZMax < bb.ZMin or ss.BoundBox.ZMin > bb.ZMax:
                continue
            try:
                v = ss.common(core).Volume
            except Exception:
                continue
            if v > 1e6:
                src = s.LinkedObject.Label if _is_link(s) else s.Label
                out.append(("slab %s blocks %s at %s (no void); cut it with opening host='%s' kind=shaft" % (
                    s.Label, o.Label, fl(ss.BoundBox.ZMax), src), None))
    return out


def _report(d, found, fixed, fix_hint):
    S = _storeys(d)
    rows = []
    for k, s in enumerate(S):
        mem = [o for o in _members(s) if _kind(o) is not None]
        typ = _typical(s)
        rows.append("%s %s (%d element%s%s)" % (s.Label, fl(_z(s)), len(mem), "" if len(mem) == 1 else "s",
                                               (", linked to %s" % typ.Label) if typ is not None else ""))
    left = [t for t, _f in found]
    safe = [t for t, f in found if f is not None]
    summ = "%d storeys: %s. " % (len(S), "; ".join(rows))
    if fixed:
        summ += "Fixed %d: %s. " % (len(fixed), "; ".join(fixed[:6]) + (" ..." if len(fixed) > 6 else ""))
    summ += ("No problems left." if not left else "%d problem%s%s: %s" % (
        len(left), "" if len(left) == 1 else "s", (" (%d fixable with storey_fix)" % len(safe)) if safe and fix_hint
        else "", "; ".join(left[:8]) + (" ..." if len(left) > 8 else "")))
    return {"id": S[0].Label, "summary": summ, "problems": left[:40], "fixable": len(safe), "fixed": fixed[:40],
            "storeys": [s.Label for s in S]}


@tool("storey_check", "Check storeys (report only, changes nothing): every BIM element in exactly one storey, "
      "nothing loose, links resolve, elevations ascending, stairs rise = floor-to-floor, lift shafts/voids "
      "continuous; storey_fix applies the safe fixes", mutates=False)
def storey_check():
    d = _doc()
    if not _storeys(d):
        _fail("this model has no storeys", "create them with level name=Ground elevation=0 height=3m")
    return _report(d, _issues(d), [], True)


@tool("storey_fix", "Apply the safe fixes storey_check reports: loose elements into their storey, broken links "
      "deleted, link offsets reset, missing typical-floor elements added, level heights and order, stairs re-fit")
def storey_fix():
    d = _doc()
    if not _storeys(d):
        _fail("this model has no storeys", "create them with level name=Ground elevation=0 height=3m")
    fixed = []
    with _guard(d):
        for text, f in _issues(d):
            if f is None:
                continue
            try:
                f()
            except ToolFailed as e:
                fixed.append("could not fix (%s): %s" % (e, text))
                continue
            d.recompute()
            fixed.append(text)
    return _report(d, _issues(d), fixed, False)


# ------------------------------------------------------------------ IFC export with expanded links

IFC_GROUP = {"IfcWall": "walls", "IfcWallStandardCase": "walls", "IfcSlab": "slabs", "IfcDoor": "doors",
             "IfcWindow": "windows", "IfcStair": "stairs", "IfcStairFlight": "stairs", "IfcRailing": "railings",
             "IfcFurniture": "furniture", "IfcFurnishingElement": "furniture", "IfcSpace": "spaces",
             "IfcCovering": "coverings", "IfcColumn": "columns", "IfcBeam": "beams", "IfcRoof": "roofs",
             "IfcTransportElement": "transport", "IfcBuildingElementProxy": "proxies"}
COMPARE = ("walls", "slabs", "doors", "windows", "stairs", "railings", "furniture")


def _ifc_type(o):
    """IfcType for the real element that stands in for o (o may be a link source)."""
    k = _kind(o)
    t = Draft.getType(o)
    if t == "Window":
        return "Door" if getattr(o, "IfcType", "") == "Door" else "Window"
    if t == "Wall":
        return "Wall"
    if t == "Stairs":
        return "Stair"
    if k == "furniture":
        return "Furniture"
    if k == "finishes":
        return "Covering"
    ifc = getattr(o, "IfcType", "") or ""
    return ifc if ifc and ifc != "Undefined" else "Building Element Proxy"


def _ifc_group(o):
    t = _ifc_type(_src(o))
    return {"Wall": "walls", "Slab": "slabs", "Door": "doors", "Window": "windows", "Stair": "stairs",
            "Stair Flight": "stairs", "Railing": "railings", "Furniture": "furniture"}.get(t)


def expected_counts(d):
    """{storey label: {group: n}} of what an IFC file of d should hold per storey."""
    out, moved = {}, []
    S = _storeys(d)
    for s in S:
        c = {}
        for o in _members(s):
            if _kind(o) is None or (not _is_link(o) and _helper(o)) or (_is_link(o) and o.LinkedObject is None):
                continue
            g = _ifc_group(o)
            host = (getattr(o, "Hosts", None) or [None])[0] if not _is_link(o) else None
            ps = _parent_storeys(host) if host is not None else []
            if g and ps and ps[0] is not s:
                moved.append((ps[0].Label, g))   # the exporter files a door/window with its wall
            elif g:
                c[g] = c.get(g, 0) + 1
        out[s.Label] = c
    for lab, g in moved:
        out[lab][g] = out[lab].get(g, 0) + 1
    for o in _elements(d):
        if not _parent_storeys(o) and _shape(o) is not None and S:
            g = _ifc_group(o)
            lab = _home(S, _zref(o, _shape(o))).Label
            if g:
                out[lab][g] = out[lab].get(g, 0) + 1
    return out


def _real(t, o, shape, label):
    base = t.addObject("Part::Feature", "IfcBody")
    base.Shape = shape
    if Draft.getType(_src(o)) == "Space":
        r = Arch.makeSpace(base)
    else:
        r = Arch.makeStructure(base)
        r.IfcType = _ifc_type(_src(o))
    r.Label = label
    return r


def _expand(t):
    """In the scratch copy t: links, furniture parts and finishes become real IFC elements in their storey."""
    S = _storeys(t)
    made = 0
    if not S:
        return 0, 0
    for o in _elements(t):
        if not _parent_storeys(o) and _shape(o) is not None:
            _put(o, _home(S, _zref(o, _shape(o))))
    for s in S:
        for o in list(_members(s)):
            if not (_is_link(o) or o.TypeId == "App::Part" or "AIFinish" in o.PropertiesList):
                continue
            sh = _shape(o)
            grp = [g for g in o.InList if o in (getattr(g, "Group", None) or [])]
            if sh is None or (_is_link(o) and o.LinkedObject is None):
                for g in grp:
                    g.Group = [x for x in g.Group if x is not o]
                continue
            r = _real(t, o, sh.copy(), o.Label)
            for g in grp:
                g.Group = [r if x is o else x for x in g.Group]
            made += 1
    t.recompute()
    return made, len(S)


def ifc_counts(path):
    """Parse an IFC file back: storeys with elevation and element counts by group, and the reader used."""
    try:
        import ifcopenshell
    except ImportError:
        ifcopenshell = None
    if ifcopenshell is not None:
        f = ifcopenshell.open(path)
        try:
            import ifcopenshell.util.unit
            mm = ifcopenshell.util.unit.calculate_unit_scale(f) * 1000.0
        except Exception:
            mm = 1000.0
        out = []
        for st in f.by_type("IfcBuildingStorey"):
            els = [e for rel in (st.ContainsElements or []) for e in rel.RelatedElements]
            for rel in (st.IsDecomposedBy or []):
                els += [e for e in rel.RelatedObjects if e.is_a("IfcSpace")]
            c = {}
            for e in els:
                g = IFC_GROUP.get(e.is_a(), e.is_a())
                c[g] = c.get(g, 0) + 1
            out.append({"name": st.Name, "elevation": float(st.Elevation or 0.0) * mm, "counts": c,
                        "classes": sorted({e.is_a() for e in els})})
        out.sort(key=lambda r: r["elevation"])
        return {"reader": "ifcopenshell %s" % getattr(ifcopenshell, "version", ""), "storeys": out,
                "schema": f.schema}
    txt = open(path, encoding="utf-8", errors="replace").read()
    tot = {}
    for m in re.finditer(r"^#\d+\s*=\s*(IFC\w+)\(", txt, re.M):
        cls = m.group(1)
        key = next((v for k, v in IFC_GROUP.items() if k.upper() == cls), None)
        if key:
            tot[key] = tot.get(key, 0) + 1
    return {"reader": "text", "storeys": [{"name": "?", "elevation": 0.0, "counts": {}}] * len(
        re.findall(r"^#\d+\s*=\s*IFCBUILDINGSTOREY\(", txt, re.M)), "totals": tot}


def ifc_export(d, path, names=None):
    """Export d to IFC from a scratch copy whose linked floors are expanded; parse the file back and compare."""
    from importers import exportIFC
    want = expected_counts(d)
    cur = d.Name
    tmpdir = tempfile.mkdtemp(prefix="aiifc")
    tf = os.path.join(tmpdir, "scratch.FCStd")
    d.saveCopy(tf)
    t = FreeCAD.openDocument(tf, True)
    try:
        t.recompute()
        made, ns = _expand(t)
        if names:
            objs = [t.getObject(n) for n in names if t.getObject(n) is not None]
        else:
            objs = [o for o in t.Objects if Draft.getType(o) == "Site"] or \
                   [o for o in t.Objects if getattr(o, "IfcType", "") == "Building"] or \
                   [o for o in t.Objects if not o.InList and getattr(o, "Shape", None) is not None]
        exportIFC.export(objs, path)
    finally:
        FreeCAD.closeDocument(t.Name)
        FreeCAD.setActiveDocument(cur)
        for f in os.listdir(tmpdir):
            os.unlink(os.path.join(tmpdir, f))
        os.rmdir(tmpdir)
    if not os.path.exists(path) or os.path.getsize(path) == 0:
        raise ToolFailed("the IFC exporter wrote nothing", "check the model has storeys with solid elements")
    got = ifc_counts(path)
    problems = []
    by_name = {r["name"]: r for r in got["storeys"]}
    if got["reader"] != "text":
        for lab, c in want.items():
            r = by_name.get(lab)
            if r is None:
                problems.append("storey %s missing from the file" % lab)
                continue
            for g in COMPARE:
                if c.get(g, 0) != r["counts"].get(g, 0):
                    problems.append("%s: %d %s in the model, %d in the file" % (lab, c.get(g, 0), g,
                                                                               r["counts"].get(g, 0)))
    rows = ["%s %s: %s" % (r["name"], fl(r["elevation"]), ", ".join("%d %s" % (r["counts"][g], g) for g in sorted(
        r["counts"]))) for r in got["storeys"]]
    summ = "exported IFC (%s) to %s (%d KB): %d storeys%s; %s" % (
        got.get("schema", "?"), path, max(1, os.path.getsize(path) // 1024), len(got["storeys"]),
        (", %d linked/assembled element%s written as real elements" % (made, "" if made == 1 else "s")) if made else "",
        " | ".join(rows) if rows else "totals " + json.dumps(got.get("totals", {})))
    summ += ". Read back with %s: %s" % (got["reader"], "counts match the model" if not problems and want else
                                         ("; ".join(problems[:6]) if problems else "no storeys to compare"))
    return {"path": path, "summary": summ, "ifc": got["storeys"], "expected": want, "problems": problems,
            "expanded": made, "reader": got["reader"], "verified": not problems and bool(want)}


DOCS = {
    "repeat_storey": {
        "source": "the typical floor (a level label); it stays the one you edit",
        "count": "make N new storeys stacked above source, each height apart (existing storeys at those "
                 "elevations are reused); give count or levels",
        "levels": "instead of count: existing storeys to fill, e.g. 'First, Second' (list or comma text)",
        "height": "floor-to-floor height for new storeys (units ok, e.g. 10ft); default the source's height",
        "include": "what to repeat: all (default: everything but roofs) or any of walls, openings (doors and "
                   "windows), slabs, stairs, railings, furniture, finishes, rooms, structure (columns/beams), roof, "
                   "other",
        "exclude": "per-floor leave-outs: 'First: Sofa, Bed; Second: Stairs' (labels on the typical floor), a plain "
                   "list for every floor, or JSON {\"Second\": [\"Sofa\"]}; a wall left out takes its doors/windows",
        "mode": "link (default: App::Link per element, follows every edit of the typical floor) or copy (real "
                "independent copies)",
        "name": "label prefix for new storeys (default Floor -> Floor 1, Floor 2)",
        "result": "loose items lying on the typical floor are put into it first; lift shafts that run through "
                  "every floor are not repeated; run again after adding to the typical floor, or storey_fix",
        "example": "repeat_storey source=Ground count=2 height=10ft exclude='Floor 2: Sofa'"},
    "unlink_storey": {
        "level": "a linked floor (made by repeat_storey); its links become real copies in place so it can differ",
        "example": "unlink_storey level='Floor 2'"},
    "shift_levels": {
        "level": "the storey to raise or lower",
        "by": "distance, units ok; negative lowers, e.g. 5ft, 1.5m, -300mm",
        "mode": "with_above (default: this storey and every storey above move; the one below gets taller), only "
                "(just this storey moves; the one below gets taller, this one shorter), taller (this storey's "
                "floor-to-floor grows and every storey above moves up; 'ground floor 5 ft higher')",
        "linked": "needed when a linked or typical floor would change height: unlink (make the linked floors "
                  "independent first) or follow (every floor of that typical group gets the same change)",
        "result": "walls reaching the floor above grow/shrink, stairs re-fit to the new floor-to-floor (more or "
                  "fewer risers), lift shafts stretch, slab voids move with their slabs, linked floors keep their "
                  "offsets",
        "example": "shift_levels level=Ground by=5ft mode=taller"},
    "storey_check": {
        "result": "report only, changes nothing: storeys with element counts, the problems found and how many "
                  "storey_fix can fix (shafts not reaching the top, slabs blocking a shaft need you: opening "
                  "host=<slab> kind=shaft)",
        "example": "storey_check"},
    "storey_fix": {
        "result": "puts loose/misplaced elements into the storey they sit on, deletes broken links, resets link "
                  "offsets, adds typical-floor elements missing on linked floors, matches level heights to "
                  "floor-to-floor, orders storeys, re-fits stairs; returns what was fixed and the problems left "
                  "(same report as storey_check)",
        "example": "storey_fix"},
}
