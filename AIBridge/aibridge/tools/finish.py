"""Colours and finishes: palette (a style for the whole house), finish (floor, wall colour, accent wall, ceiling of
one room), paint (colour whole objects). Wall faces are coloured per side: outside, and each room's inside."""
import json
import math

import Draft
import FreeCAD
import Part
from FreeCAD import Vector

from .. import units
from ..registry import ToolFailed, doc as _doc, obj as _obj, tool

fl = units.fmt_len

COLORS = {
    "white": "#f4f3ef", "warm white": "#efe8dc", "cream": "#ece0c8", "linen": "#e2d8c6", "greige": "#cdc3b4",
    "light grey": "#c9cacb", "grey": "#9a9c9e", "charcoal": "#3b3e43", "black": "#1e1f21",
    "sage": "#a3b59b", "olive": "#7d7f4e", "forest": "#2f5d4e", "sky blue": "#a9c7dc", "navy": "#2c3d5b",
    "teal": "#2f7a7a", "terracotta": "#c0694a", "rust": "#a4512f", "mustard": "#d0a13a", "blush": "#e2b6ab",
    "maroon": "#6e2a2f", "cognac": "#9a5a2e", "lavender": "#b8a9cf",
    "oak": "#c39a6b", "light oak": "#d9bb90", "maple": "#e2c9a0", "walnut": "#6a4a33", "teak": "#9a6a3c",
    "bamboo": "#d6c08a", "ebony": "#2d2420",
    "marble": "#ecebe7", "white marble": "#f1efeb", "black granite": "#2a2a2c", "quartz": "#e6e3dd",
    "white tile": "#eeeeea", "grey tile": "#a8aaac", "slate": "#5a616a", "terrazzo": "#d8d2c8",
    "terracotta tile": "#b5603f", "concrete": "#9d9b97", "polished concrete": "#b4b2ad",
    "brick": "#9e523b", "sandstone": "#d5be93", "stucco": "#e4dccb", "stone": "#a39a8c",
    "clay roof": "#b0543a", "slate roof": "#4a5058", "metal roof": "#5c6872", "green roof": "#5f7a45",
    "stainless": "#c8cbcd", "brass": "#c8a14a", "chrome": "#d7dadc", "glass": "#a8c8d8",
    "leaf": "#4f7a3a", "soil": "#4a3828", "ceramic": "#f6f6f3", "pine": "#d8b47a",
}

# role -> colour name; a palette is the whole house's look
PALETTES = {
    "modern_warm": dict(exterior="warm white", trim="charcoal", roof="charcoal", interior="warm white",
                        accent="terracotta", floor="oak", wet_floor="grey tile", kitchen_floor="grey tile",
                        ceiling="white", fabric="greige", wood="walnut", cabinet="sage", counter="white marble",
                        metal="brass", rug="linen", plinth="concrete"),
    "scandinavian": dict(exterior="white", trim="black", roof="slate roof", interior="white", accent="sage",
                         floor="light oak", wet_floor="white tile", kitchen_floor="light oak", ceiling="white",
                         fabric="linen", wood="light oak", cabinet="white", counter="quartz", metal="black",
                         rug="greige", plinth="concrete"),
    "industrial": dict(exterior="brick", trim="black", roof="metal roof", interior="light grey", accent="brick",
                       floor="polished concrete", wet_floor="slate", kitchen_floor="polished concrete",
                       ceiling="charcoal", fabric="cognac", wood="walnut", cabinet="charcoal",
                       counter="black granite", metal="black", rug="grey", plinth="concrete"),
    "mediterranean": dict(exterior="stucco", trim="navy", roof="clay roof", interior="cream", accent="navy",
                          floor="terracotta tile", wet_floor="terrazzo", kitchen_floor="terracotta tile",
                          ceiling="white", fabric="linen", wood="teak", cabinet="sky blue", counter="marble",
                          metal="brass", rug="sky blue", plinth="stone"),
    "coastal": dict(exterior="white", trim="navy", roof="slate roof", interior="white", accent="sky blue",
                    floor="maple", wet_floor="white tile", kitchen_floor="maple", ceiling="white", fabric="linen",
                    wood="light oak", cabinet="white", counter="quartz", metal="chrome", rug="sky blue",
                    plinth="concrete"),
    "tropical": dict(exterior="cream", trim="teak", roof="clay roof", interior="cream", accent="olive",
                     floor="teak", wet_floor="terrazzo", kitchen_floor="terrazzo", ceiling="bamboo",
                     fabric="linen", wood="teak", cabinet="olive", counter="quartz", metal="brass", rug="mustard",
                     plinth="stone"),
    "minimal": dict(exterior="white", trim="black", roof="charcoal", interior="white", accent="light grey",
                    floor="maple", wet_floor="white tile", kitchen_floor="maple", ceiling="white",
                    fabric="light grey", wood="maple", cabinet="white", counter="white marble", metal="chrome",
                    rug="light grey", plinth="concrete"),
    "traditional": dict(exterior="cream", trim="walnut", roof="clay roof", interior="cream", accent="maroon",
                        floor="walnut", wet_floor="white tile", kitchen_floor="terracotta tile", ceiling="white",
                        fabric="maroon", wood="walnut", cabinet="cream", counter="black granite", metal="brass",
                        rug="maroon", plinth="brick"),
}
WET = ("bath", "wc", "toilet", "shower", "powder", "laundry", "utility", "ensuite", "en-suite")
KITCHEN = ("kitchen", "pantry", "scullery")


def rgb(v):
    """'oak' / '#c39a6b' / '195,154,107' -> (r, g, b) floats."""
    s = str(v).strip().lower().replace("_", " ")
    s = COLORS.get(s, s)
    try:
        if s.startswith("#") and len(s) == 7:
            return tuple(int(s[i:i + 2], 16) / 255.0 for i in (1, 3, 5))
        parts = [float(x) for x in s.split(",")]
        if len(parts) == 3:
            return tuple(x / 255.0 if max(parts) > 1 else x for x in parts)
    except ValueError:
        pass
    raise ToolFailed("unknown colour %r" % v, "a name (%s ...), '#rrggbb' or 'r,g,b'" % ", ".join(sorted(COLORS)[:40]))


def _meta(d, key, default=None):
    try:
        return json.loads(d.Meta.get(key, "")) if d.Meta.get(key) else default
    except ValueError:
        return default


def _set_meta(d, key, val):
    m = dict(d.Meta)
    m[key] = json.dumps(val)
    d.Meta = m


def role(d, name, fallback):
    """Colour of a palette role for this document (furniture asks for 'fabric', 'wood', ...)."""
    p = PALETTES.get(_meta(d, "AIPalette", {}).get("name", ""), {}) if _meta(d, "AIPalette") else {}
    over = (_meta(d, "AIPalette", {}) or {}).get("overrides", {})
    return rgb(over.get(name) or p.get(name) or fallback)


def role_name(d, name, fallback):
    """Material/colour name of a palette role (for parts lists)."""
    pal = _meta(d, "AIPalette") or {}
    return (pal.get("overrides") or {}).get(name) or PALETTES.get(pal.get("name", ""), {}).get(name) or fallback


# ------------------------------------------------------------------ rooms
def rooms(d):
    """{name: (points, floor z, height)} from plan rooms, else Arch spaces."""
    from .plan import _rooms
    out = {}
    for o, pts in _rooms(d):
        out[o.PlanRoom or o.Label] = (pts, 0.0, None)
    for o in d.Objects:
        if Draft.getType(o) == "Space" and o.Label not in out and not o.Shape.isNull():
            bb = o.Shape.BoundBox
            f = [f for f in o.Shape.Faces if abs(f.normalAt(0, 0).z + 1) < 1e-3]
            if f:
                pts = [v.Point for v in f[0].OuterWire.OrderedVertexes]
                out[o.Label] = ([Vector(p.x, p.y, 0) for p in pts], bb.ZMin, bb.ZLength)
    # floor z from the level the walls stand on: plan rooms have none, so use the lowest wall base
    walls = [o for o in d.Objects if Draft.getType(o) == "Wall" and not o.Shape.isNull()]
    if walls:
        z0 = min(w.Shape.BoundBox.ZMin for w in walls)
        # storey height: a gable wall rises to the ridge, so take the eave height it had before
        hs = [w.AIEaveHeight if "AIEaveHeight" in w.PropertiesList else w.Height.Value for w in walls]
        hs = [x for x in hs if x > 0]
        h = min(hs) if hs else max(w.Shape.BoundBox.ZMax for w in walls) - z0
        out = {k: (p, z if z else z0, hh or h) for k, (p, z, hh) in out.items()}
    # a plan room drawn on an upper level stands on that level, up to its ceiling
    for o, _pts in _rooms(d):
        lv = d.getObject(getattr(o, "PlanLevel", "") or "") if getattr(o, "PlanLevel", "") else None
        key = o.PlanRoom or o.Label
        if lv is not None and key in out and lv.Placement.Base.z > 1.0:
            out[key] = (out[key][0], lv.Placement.Base.z, lv.Height.Value or out[key][2])
    return out


def inside(pts, p):
    """Point in polygon (plan coords)."""
    x, y, c = p.x, p.y, False
    for i in range(len(pts)):
        a, b = pts[i], pts[i - 1]
        if (a.y > y) != (b.y > y) and x < (b.x - a.x) * (y - a.y) / ((b.y - a.y) or 1e-12) + a.x:
            c = not c
    return c


def kind_of(name):
    n = name.lower()
    if any(w in n for w in WET):
        return "wet"
    if any(w in n for w in KITCHEN):
        return "kitchen"
    return "dry"


def _footprint(d, z):
    """Outer outline of all walls at height z, for telling outside from inside when there are no rooms."""
    best = None
    for w in [o for o in d.Objects if Draft.getType(o) == "Wall" and not o.Shape.isNull()]:
        try:
            for wire in w.Shape.slice(Vector(0, 0, 1), z):
                if wire.isClosed():
                    f = Part.Face(wire)
                    if best is None or f.Area > best.Area:
                        best = f
        except Exception:
            pass
    return best


# ------------------------------------------------------------------ painting walls per side
def refresh(d):
    """Re-colour every wall face from the palette and room finishes. Safe to call after any change."""
    pal = _meta(d, "AIPalette")
    fin = _meta(d, "AIFinishes", {}) or {}
    if not pal and not fin or not FreeCAD.GuiUp:
        return
    ext = role(d, "exterior", "white")
    intr = role(d, "interior", "white")
    rs = rooms(d)
    walls = [o for o in d.Objects if Draft.getType(o) == "Wall" and not o.Shape.isNull()]
    for w in walls:
        vo = getattr(w, "ViewObject", None)
        if vo is None:
            continue
        if getattr(w, "AIPaint", None):   # the person or AI painted this wall: their colour stays
            try:
                vo.DiffuseColor = [tuple(w.AIPaint)[:3]] * len(w.Shape.Faces)
            except Exception:
                pass
            continue
        z = w.Shape.BoundBox.ZMin + 1000.0
        fp = None if rs else _footprint(d, z)
        cols = []
        for f in w.Shape.Faces:
            c = ext
            try:
                u0, u1, v0, v1 = f.ParameterRange
                n = f.normalAt((u0 + u1) / 2, (v0 + v1) / 2)
            except Exception:
                n = Vector(0, 0, 1)
            if abs(n.z) < 0.5:
                p = f.CenterOfMass + Vector(n.x, n.y, 0).normalize() * 60.0
                zc = f.CenterOfMass.z
                hit = next((k for k, (pts, rz, rh) in rs.items()
                            if inside(pts, p) and rz - 1.0 <= zc <= rz + (rh or 1e9) + 1.0), None)
                if hit is not None:
                    c = intr
                    spec = fin.get(hit, {})
                    if spec.get("walls"):
                        c = rgb(spec["walls"])
                    side = spec.get("accent_side")
                    if side and spec.get("accent") and _faces_side(n, side):
                        c = rgb(spec["accent"])
                elif fp is not None and fp.isInside(Vector(p.x, p.y, fp.BoundBox.ZMin), 1.0, True):
                    c = intr
            cols.append(c)
        try:
            vo.DiffuseColor = cols
        except Exception:
            pass
    # roof and slab edges follow the palette too
    if pal:
        for o in d.Objects:
            t = Draft.getType(o)
            vo = getattr(o, "ViewObject", None)
            if vo is None or "AIFinish" in o.PropertiesList or "AIKind" in o.PropertiesList or \
                    getattr(o, "AIPaint", None):
                continue
            try:
                if t == "Roof":
                    vo.ShapeColor = role(d, "roof", "charcoal")
                elif t in ("Structure", "Slab"):
                    vo.ShapeColor = role(d, "plinth", "concrete")
            except Exception:
                pass


SIDES = {"north": Vector(0, 1, 0), "south": Vector(0, -1, 0), "east": Vector(1, 0, 0), "west": Vector(-1, 0, 0)}


def _faces_side(n, side):
    """A wall face on the room's north side faces south (into the room)."""
    v = SIDES.get(side)
    return v is not None and Vector(n.x, n.y, 0).dot(-v) > 0.7


# ------------------------------------------------------------------ tools
@tool("palette", "Colour style for the whole house: modern_warm, scandinavian, industrial, mediterranean, coastal, "
      "tropical, minimal, traditional; overrides='{\"accent\":\"teal\"}'. Colours walls (outside/inside), roof, "
      "floors and the furniture made after it")
def palette(name, overrides=None):
    d = _doc()
    name = str(name).strip().lower().replace(" ", "_").replace("-", "_")
    if name not in PALETTES:
        raise ToolFailed("unknown palette %r" % name, "one of " + ", ".join(PALETTES))
    ov = overrides or {}
    if isinstance(ov, str):
        try:
            ov = json.loads(ov)
        except ValueError:
            raise ToolFailed("overrides must be JSON", "e.g. overrides='{\"accent\":\"teal\",\"floor\":\"walnut\"}'")
    for k, v in ov.items():
        rgb(v)
    _set_meta(d, "AIPalette", {"name": name, "overrides": ov})
    refresh(d)
    _recolor_floors(d)
    p = dict(PALETTES[name], **ov)
    return {"summary": "Palette %s: %s" % (name, ", ".join("%s %s" % kv for kv in p.items())), "palette": p}


def _recolor_floors(d):
    for o in d.Objects:
        if "AIFinish" in o.PropertiesList and getattr(o, "ViewObject", None) is not None and o.AIFinishPart == "floor":
            spec = (_meta(d, "AIFinishes", {}) or {}).get(o.AIFinish, {})
            if not spec.get("floor"):
                o.ViewObject.ShapeColor = _floor_color(d, o.AIFinish, None)


def _floor_color(d, rname, given):
    if given:
        return rgb(given)
    k = kind_of(rname)
    return role(d, {"wet": "wet_floor", "kitchen": "kitchen_floor"}.get(k, "floor"), "oak")


def _thing(d, rname, part):
    for o in d.Objects:
        if "AIFinish" in o.PropertiesList and o.AIFinish == rname and o.AIFinishPart == part:
            return o
    return None


def _put(d, rname, part, shape, color, label):
    o = _thing(d, rname, part)
    if o is None:
        o = d.addObject("Part::Feature", "Finish")
        o.addProperty("App::PropertyString", "AIFinish", "AI", "room this finish belongs to")
        o.addProperty("App::PropertyString", "AIFinishPart", "AI", "floor / ceiling")
        o.AIFinish, o.AIFinishPart = rname, part
        o.Label = label
        grp = group(d, "Finishes")
        grp.addObject(o)
    o.Shape = shape
    vo = getattr(o, "ViewObject", None)
    if vo is not None:
        if isinstance(color, list):
            vo.DiffuseColor = color
        else:
            vo.ShapeColor = color
    return o


def group(d, label):
    for o in d.Objects:
        if o.TypeId == "App::DocumentObjectGroup" and o.Label == label:
            return o
    g = d.addObject("App::DocumentObjectGroup", label + "Group")
    g.Label = label
    return g


CEILINGS = ("flat", "tray", "beams", "none")


def _ceiling(pts, top, style, color, wood, glow):
    face = Part.Face(Part.makePolygon(pts + [pts[0]]))
    t = 25.0
    plate = face.extrude(Vector(0, 0, t)).translated(Vector(0, 0, top - t))
    if style == "flat":
        return plate, color
    if style == "tray":
        band = 450.0
        drop = 160.0
        try:
            inner = face.makeOffset2D(-band, join=2)
        except Exception:
            inner = None
        if inner is None or inner.Area < 1e5:
            return plate, color
        ring = face.cut(inner).extrude(Vector(0, 0, drop)).translated(Vector(0, 0, top - t - drop))
        lip = inner.makeOffset2D(40.0, join=2).cut(inner).extrude(Vector(0, 0, 30)).translated(
            Vector(0, 0, top - t - drop - 30))
        shapes = [(plate, color), (ring, color), (lip, glow)]
    else:  # beams across the short span every ~900 mm
        bb = face.BoundBox
        along_x = bb.XLength <= bb.YLength
        span = bb.YLength if along_x else bb.XLength
        n = max(2, int(span / 900.0))
        shapes = [(plate, color)]
        for i in range(1, n):
            c = (bb.YMin if along_x else bb.XMin) + span * i / n
            if along_x:
                b = Part.makeBox(bb.XLength, 120, 180, Vector(bb.XMin, c - 60, top - t - 180))
            else:
                b = Part.makeBox(120, bb.YLength, 180, Vector(c - 60, bb.YMin, top - t - 180))
            b = b.common(face.extrude(Vector(0, 0, 10000)).translated(Vector(0, 0, top - 5000)))
            if b.Volume > 1:
                shapes.append((b, wood))
    comp = Part.makeCompound([s for s, _c in shapes])
    cols = [c for s, c in shapes for _f in s.Faces]
    return comp, cols


@tool("finish", "Finish one room: floor material, wall colour, an accent wall (accent_side=north/south/east/west + "
      "accent colour) and a ceiling style (flat, tray, beams, none)")
def finish(room, floor=None, walls=None, accent=None, accent_side=None, ceiling=None, ceiling_color=None):
    d = _doc()
    rname, (pts, z, h) = _room(d, room)
    for v in (floor, walls, accent, ceiling_color):
        if v:
            rgb(v)
    if bool(accent) != bool(accent_side) and not (_meta(d, "AIFinishes", {}) or {}).get(rname, {}).get(
            "accent" if accent_side else "accent_side"):
        raise ToolFailed("an accent wall needs both accent (colour) and accent_side", "e.g. accent=terracotta accent_side=north")
    if accent_side and accent_side not in SIDES:
        raise ToolFailed("accent_side must be north, south, east or west")
    if ceiling and ceiling not in CEILINGS:
        raise ToolFailed("unknown ceiling %r" % ceiling, "one of " + ", ".join(CEILINGS))
    fin = _meta(d, "AIFinishes", {}) or {}
    spec = fin.get(rname, {})
    for k, v in (("floor", floor), ("walls", walls), ("accent", accent), ("accent_side", accent_side),
                 ("ceiling", ceiling), ("ceiling_color", ceiling_color)):
        if v is not None:
            spec[k] = v
    fin[rname] = spec
    _set_meta(d, "AIFinishes", fin)
    face = Part.Face(Part.makePolygon(pts + [pts[0]]))
    fz = z or 0.0
    out = []
    fo = _put(d, rname, "floor", face.extrude(Vector(0, 0, 15)).translated(Vector(0, 0, fz)),
              _floor_color(d, rname, spec.get("floor")), "Floor " + rname)
    out.append("floor %s" % (spec.get("floor") or "palette"))
    ids = [fo.Label]
    cst = spec.get("ceiling")
    if cst and cst != "none":
        top = fz + (h or units.length(units.default("2700mm", "8ft")))
        col = rgb(spec.get("ceiling_color")) if spec.get("ceiling_color") else role(d, "ceiling", "white")
        sh, cols = _ceiling(pts, top, cst, col, role(d, "wood", "oak"), rgb("#fff1c9"))
        co = _put(d, rname, "ceiling", sh, cols, "Ceiling " + rname)
        ids.append(co.Label)
        out.append("%s ceiling at %s" % (cst, fl(top)))
    elif cst == "none" and _thing(d, rname, "ceiling") is not None:
        d.removeObject(_thing(d, rname, "ceiling").Name)
    if spec.get("walls") or (spec.get("accent") and spec.get("accent_side")):
        top = fz + (h or units.length(units.default("2700mm", "8ft")))
        sh, cols, n = _wall_panels(d, pts, fz, top, spec)
        if sh is not None:
            wo = _put(d, rname, "walls", sh, cols, "Wall finish " + rname)
            ids.append(wo.Label)
            out.append("wall finish on %d face(s)" % n)
    if walls:
        out.append("walls %s" % walls)
    if accent and accent_side:
        out.append("%s accent wall on the %s side" % (accent, accent_side))
    refresh(d)
    return {"id": ids[0], "ids": ids[1:], "summary": "Finished %s: %s" % (rname, ", ".join(out))}


def _wall_panels(d, pts, z0, z1, spec):
    """Paint/cladding layer on every wall face that bounds this room (4 mm, floor to ceiling), openings left
    open. Works on long walls shared by several rooms, where colouring the wall's own face can't."""
    face = Part.Face(Part.makePolygon(pts + [pts[0]]))
    clear = face.extrude(Vector(0, 0, z1 - z0)).translated(Vector(0, 0, z0))
    walls = [o for o in d.Objects if Draft.getType(o) == "Wall" and not o.Shape.isNull()]
    for w in walls:
        if clear.BoundBox.intersect(w.Shape.BoundBox):
            try:
                clear = clear.cut(w.Shape)
            except Exception:
                pass
    holes = []
    for o in d.Objects:
        if Draft.getType(o) == "Window" and not o.Shape.isNull():
            bb = o.Shape.BoundBox
            bb.enlarge(30.0)
            holes.append(Part.makeBox(bb.XLength, bb.YLength, bb.ZLength, Vector(bb.XMin, bb.YMin, bb.ZMin)))
    base = rgb(spec["walls"]) if spec.get("walls") else role(d, "interior", "white")
    acc = rgb(spec["accent"]) if spec.get("accent") and spec.get("accent_side") else None
    side = SIDES.get(spec.get("accent_side") or "")
    panels, cols, n = [], [], 0
    for f in clear.Faces:
        try:
            u0, u1, v0, v1 = f.ParameterRange
            nv = f.normalAt((u0 + u1) / 2, (v0 + v1) / 2)
        except Exception:
            continue
        if abs(nv.z) > 0.1 or f.Area < 1e4:
            continue
        nv = Vector(nv.x, nv.y, 0)
        nv.normalize()
        is_acc = acc is not None and side is not None and nv.dot(side) > 0.95
        if not spec.get("walls") and not is_acc:
            continue
        try:
            pnl = f.extrude(nv * -4.0)
            for hb in holes:
                if pnl.BoundBox.intersect(hb.BoundBox):
                    pnl = pnl.cut(hb)
        except Exception:
            continue
        if pnl.isNull() or pnl.Volume < 1:
            continue
        panels.append(pnl)
        cols += [acc if is_acc else base] * len(pnl.Faces)
        n += 1
    if not panels:
        return None, None, 0
    return Part.makeCompound(panels), cols, n


def _room(d, name):
    rs = rooms(d)
    for k in rs:
        if k.lower() == str(name).strip().lower():
            return k, rs[k]
    raise ToolFailed("no room %r" % name, "rooms: %s (plan_room or room create them)" % (", ".join(rs) or "none yet"))


@tool("paint", "Colour whole objects: refs (label or list) and color (name, '#rrggbb' or 'r,g,b')")
def paint(refs, color):
    d = _doc()
    c = rgb(color)
    if isinstance(refs, str) and refs.strip().startswith("["):
        refs = json.loads(refs)
    names = refs if isinstance(refs, list) else [r.strip() for r in str(refs).split(",") if r.strip()]
    done = []
    for r in names:
        o = _obj(r)
        vo = getattr(o, "ViewObject", None)
        if vo is not None:
            vo.ShapeColor = c
            try:
                vo.DiffuseColor = [c] * len(o.Shape.Faces)
            except Exception:
                pass
        if "AIPaint" not in o.PropertiesList:
            o.addProperty("App::PropertyColor", "AIPaint", "AI", "colour chosen with paint (palette refresh keeps it)")
        o.AIPaint = tuple(c)[:3]
        done.append(o.Label)
    return {"summary": "Painted %s %s" % (", ".join(done), color)}
