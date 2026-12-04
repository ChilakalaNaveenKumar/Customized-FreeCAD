"""Visualisation (entourage, render materials, environment, scenes, animations, panoramas, render camera) and
manufacturing/analysis extras (slicing, mesh editing, FEM studies and results, CAM ops/simulation/dressups/tools,
frames, sheet-metal features, pipe fittings, wood joinery, point clouds to meshes)."""
import csv
import json
import math
import os
import random
import re
import subprocess
import tempfile

import FreeCAD
import Part
from FreeCAD import Vector

from .. import units
from ..registry import doc as _doc, obj as _obj, tool
from .bim import _label, _points
from .mfg import _MATS, _direction, _fail, _faces, _force, _hide, _len, _num, _out, _pressure, _solid

fl = units.fmt_len
DOCS = {}


def _meta(d, key, default=None):
    from . import finish
    return finish._meta(d, key, default)


def _set_meta(d, key, val):
    from . import finish
    finish._set_meta(d, key, val)


def _refs(refs, what="refs"):
    items = refs if isinstance(refs, (list, tuple)) else str(refs or "").split(",")
    out = [_obj(str(r).strip()) for r in items if str(r).strip()]
    if not out:
        _fail("give %s=<labels>" % what, "comma-separate several, e.g. %s=Wall,Slab" % what)
    return out


def _flag(v, what):
    try:
        return units.boolean(v, what)
    except units.UnitError as e:
        _fail(str(e), e.hint)


def _rgb(v):
    from .finish import rgb
    return tuple(rgb(v))


def _choice(v, allowed, what):
    s = str(v).strip().lower().replace(" ", "_").replace("-", "_")
    if s not in allowed:
        _fail("unknown %s %r" % (what, v), "use one of: " + ", ".join(allowed))
    return s


def _size(size, default):
    from . import render as R
    return R._parse_size(size if size is not None else default)


def _show(path, show):
    if FreeCAD.GuiUp and _flag(show, "show"):
        subprocess.Popen(["open", path])


# ================================================================================================ entourage
ENTOURAGE = ("person", "child", "car", "scooter", "bicycle", "tree", "conifer", "palm", "shrub", "potted_plant",
             "hedge", "bench", "outdoor_table", "umbrella", "street_light")
_SHIRTS = [(0.8, 0.2, 0.2), (0.2, 0.35, 0.7), (0.9, 0.85, 0.75), (0.25, 0.5, 0.3), (0.95, 0.95, 0.95), (0.9, 0.6, 0.2),
           (0.5, 0.3, 0.55), (0.15, 0.15, 0.18)]
_PANTS = [(0.15, 0.18, 0.3), (0.2, 0.2, 0.22), (0.55, 0.5, 0.4), (0.3, 0.25, 0.2)]
_SKIN = [(0.87, 0.7, 0.58), (0.72, 0.53, 0.4), (0.55, 0.38, 0.27), (0.4, 0.28, 0.2)]
_PAINT = [(0.92, 0.92, 0.92), (0.7, 0.72, 0.74), (0.65, 0.08, 0.08), (0.1, 0.2, 0.45), (0.05, 0.05, 0.06),
          (0.35, 0.36, 0.38)]
_LEAF = [(0.2, 0.42, 0.16), (0.25, 0.48, 0.2), (0.17, 0.36, 0.14), (0.3, 0.5, 0.22)]
_BARK, _POT, _GLASS, _TYRE = (0.35, 0.25, 0.17), (0.72, 0.38, 0.24), (0.15, 0.2, 0.25), (0.06, 0.06, 0.06)
_FOOT = {"person": 300, "child": 250, "car": 2600, "scooter": 1000, "bicycle": 900, "tree": 2500, "conifer": 1800,
         "palm": 2200, "shrub": 700, "potted_plant": 400, "hedge": 400, "bench": 1000, "outdoor_table": 1300,
         "umbrella": 1300, "street_light": 500}

DOCS["entourage"] = {
    "kind": "what to place: " + ", ".join(ENTOURAGE) + " (stylised, model-style figures and plants with "
            "real colours and render materials)",
    "at": "exact spots 'x,y; x,y' (one item per point; units ok)",
    "area": "scatter over an area: 2 corners 'x1,y1; x2,y2' (rectangle) or an outline 'x,y; x,y; x,y; ...'; "
            "spots inside buildings are skipped",
    "along": "line 'x,y; x,y; ...': items every `spacing` along it (a row of trees, a queue of cars); "
             "a hedge always follows this line",
    "count": "with area: how many (default from the area and spacing, at most 200)",
    "spacing": "with along: gap between items; with area: least distance between items (default by kind)",
    "height": "item height (units ok); default real-world (person 1.6-1.85 m, tree 6 m, hedge 1.2 m...); "
              "items vary +-10% unless exact=true",
    "direction": "facing: random (default for people and plants), along (follow the line), x, -y, '30deg'",
    "z": "base elevation (default the site ground level)",
    "seed": "random seed: the same seed gives the same layout (default 1)",
    "exact": "true: no random size/colour variation",
    "name": "group label (default 'Entourage <kind>')",
    "example": "entourage kind=tree along='0,-3m; 20m,-3m' spacing=5m ; entourage kind=person area='2m,-6m; "
               "14m,-2m' count=8 ; entourage kind=car at='3m,-8m' direction=x",
}


def _paint_obj(d, parts, label, kind):
    """One Part::Feature from [(shape, rgb, hint)]; per-face colours in AIFacePaint (render) and DiffuseColor (GUI)."""
    pal, faces, shapes = [], [], []
    for sh, rgb, hint in parts:
        key = [round(c, 3) for c in rgb] + [hint]
        if key not in pal:
            pal.append(key)
        faces += [pal.index(key)] * len(sh.Faces)
        shapes.append(sh)
    o = d.addObject("Part::Feature", "Entourage")
    o.Shape = Part.makeCompound(shapes)
    o.Label = label
    for prop, typ, val in (("AIFacePaint", "App::PropertyString", json.dumps({"palette": pal, "faces": faces})),
                           ("AIEntourage", "App::PropertyString", kind)):
        o.addProperty(typ, prop, "AI", "entourage colours/kind for renders")
        setattr(o, prop, val)
    vo = getattr(o, "ViewObject", None)
    if vo is not None:
        vo.DiffuseColor = [tuple(pal[i][:3]) for i in faces]
    return o


def _cyl(r, h, base, axis=Vector(0, 0, 1)):
    return Part.makeCylinder(r, h, base, axis)


def _box_c(lx, ly, lz, cx, cy, z):
    return Part.makeBox(lx, ly, lz, Vector(cx - lx / 2.0, cy - ly / 2.0, z))


def _build(kind, h, rnd, exact):
    """[(shape, rgb, hint)] of one item at the origin, facing +x."""
    pick = (lambda xs: xs[0]) if exact else rnd.choice
    if kind in ("person", "child"):
        H = h
        shirt, pants, skin = pick(_SHIRTS), pick(_PANTS), pick(_SKIN)
        leg = [(_cyl(0.055 * H, 0.47 * H, Vector(0, s * 0.055 * H, 0)), pants, "fabric") for s in (-1, 1)]
        torso = (Part.makeCone(0.1 * H, 0.125 * H, 0.33 * H, Vector(0, 0, 0.46 * H)), shirt, "fabric")
        arms = [(_cyl(0.032 * H, 0.33 * H, Vector(0, s * 0.155 * H, 0.47 * H)), shirt, "fabric") for s in (-1, 1)]
        head = (Part.makeSphere(0.068 * H, Vector(0, 0, 0.9 * H)), skin, "skin")
        return leg + [torso] + arms + [head]
    if kind == "car":
        L, W = 4400.0 * h / 1450.0, 1800.0 * h / 1450.0
        paint = pick(_PAINT)
        body = Part.makeBox(L, W, 0.45 * h, Vector(-L / 2, -W / 2, 0.22 * h))
        try:
            body = body.makeFillet(0.08 * h, body.Edges)
        except Part.OCCError:
            pass
        prof = Part.makePolygon([Vector(-0.3 * L, -W / 2 + 60, 0.66 * h), Vector(0.22 * L, -W / 2 + 60, 0.66 * h),
                                 Vector(0.1 * L, -W / 2 + 60, h), Vector(-0.2 * L, -W / 2 + 60, h),
                                 Vector(-0.3 * L, -W / 2 + 60, 0.66 * h)])
        cabin = Part.Face(prof).extrude(Vector(0, W - 120, 0))
        out = [(body, paint, "carpaint"), (cabin, _GLASS, "glass")]
        for x in (-0.32 * L, 0.32 * L):
            for y in (-W / 2 + 10, W / 2 - 230):
                out.append((_cyl(0.23 * h, 220, Vector(x, y, 0.23 * h), Vector(0, 1, 0)), _TYRE, "rubber"))
        return out
    if kind == "scooter":
        s = h / 1150.0
        paint = pick(_PAINT)
        out = [(_cyl(230 * s, 100 * s, Vector(x, -50 * s, 230 * s), Vector(0, 1, 0)), _TYRE, "rubber")
               for x in (-620 * s, 620 * s)]
        out.append((_box_c(1000 * s, 300 * s, 260 * s, 0, 0, 300 * s), paint, "carpaint"))
        out.append((_box_c(600 * s, 280 * s, 120 * s, -250 * s, 0, 600 * s), (0.08, 0.08, 0.08), "rubber"))
        out.append((_cyl(30 * s, 600 * s, Vector(560 * s, 0, 450 * s)), (0.2, 0.2, 0.2), "metal"))
        out.append((_box_c(60 * s, 650 * s, 40 * s, 560 * s, 0, 1050 * s), (0.2, 0.2, 0.2), "metal"))
        return out
    if kind == "bicycle":
        s = h / 1000.0
        out = [(Part.makeTorus(320 * s, 18 * s, Vector(x, 0, 340 * s), Vector(0, 1, 0)), _TYRE, "rubber")
               for x in (-520 * s, 520 * s)]
        col = pick(_PAINT)
        for a, b in ((Vector(-520, 0, 340), Vector(0, 0, 340)), (Vector(0, 0, 340), Vector(-120, 0, 820)),
                     (Vector(0, 0, 340), Vector(420, 0, 820)), (Vector(-120, 0, 820), Vector(420, 0, 820)),
                     (Vector(420, 0, 820), Vector(520, 0, 340)), (Vector(420, 0, 820), Vector(450, 0, 1000))):
            a, b = a * s, b * s
            out.append((_cyl(16 * s, (b - a).Length, a, b - a), col, "metal"))
        out.append((_box_c(240 * s, 90 * s, 40 * s, -120 * s, 0, 830 * s), (0.1, 0.1, 0.1), "rubber"))
        return out
    if kind == "tree":
        leaf = pick(_LEAF)
        cr = 0.55 * h
        out = [(Part.makeCone(max(90.0, h / 35.0), max(60.0, h / 60.0), h - cr * 0.55, Vector()), _BARK, "wood")]
        n = 1 if exact else rnd.randint(3, 5)
        for i in range(n):
            ang = 2 * math.pi * i / n + (0 if exact else rnd.random())
            off = 0 if n == 1 else cr * 0.22
            r = cr / 2.0 * (1.0 if n == 1 else (0.7 + (0 if exact else 0.15 * rnd.random())))
            out.append((Part.makeSphere(r, Vector(off * math.cos(ang), off * math.sin(ang), h - cr / 2.0 - (
                0 if n == 1 else (0 if exact else rnd.uniform(-0.1, 0.1) * cr)))), leaf, "foliage"))
        return out
    if kind == "conifer":
        leaf = (0.12, 0.3, 0.15)
        out = [(_cyl(max(70.0, h / 45.0), h * 0.25, Vector()), _BARK, "wood")]
        for z0, r, hh in ((0.15, 0.3, 0.45), (0.4, 0.23, 0.38), (0.62, 0.15, 0.38)):
            out.append((Part.makeCone(r * h, 0, hh * h, Vector(0, 0, z0 * h)), leaf, "foliage"))
        return out
    if kind == "palm":
        leaf = pick(_LEAF)
        out = [(Part.makeCone(h / 32.0, h / 45.0, h * 0.92, Vector()), (0.55, 0.45, 0.33), "wood")]
        n = 7 if exact else rnd.randint(7, 10)
        for i in range(n):
            blade = Part.makeBox(h * 0.36, h * 0.05, 30, Vector(0, -h * 0.025, 0))
            blade.rotate(Vector(), Vector(0, 1, 0), 28)
            blade.rotate(Vector(), Vector(0, 0, 1), 360.0 * i / n)
            blade.translate(Vector(0, 0, h * 0.92))
            out.append((blade, leaf, "foliage"))
        return out
    if kind == "shrub":
        leaf = pick(_LEAF)
        n = 1 if exact else rnd.randint(2, 4)
        out = []
        for i in range(n):
            ang = 2 * math.pi * i / n
            r = h * 0.5 * (1.0 if n == 1 else 0.75)
            off = 0 if n == 1 else h * 0.25
            out.append((Part.makeSphere(r, Vector(off * math.cos(ang), off * math.sin(ang), h - r)), leaf, "foliage"))
        return out
    if kind == "potted_plant":
        pot = 0.42 * h
        return [(Part.makeCone(0.18 * h, 0.24 * h, pot, Vector()), _POT, "tile"),
                (Part.makeSphere(0.3 * h, Vector(0, 0, h - 0.3 * h)), pick(_LEAF), "foliage")]
    if kind == "bench":
        wood, metal = (0.6, 0.42, 0.26), (0.15, 0.15, 0.16)
        s = h / 800.0
        out = [(_box_c(1800 * s, 110 * s, 40 * s, 0, y * s, 430 * s), wood, "wood") for y in (-150, -20, 110)]
        out += [(_box_c(1800 * s, 30 * s, 110 * s, 0, 200 * s, z * s), wood, "wood") for z in (560, 690)]
        out += [(_box_c(50 * s, 450 * s, 430 * s, x * s, 0, 0), metal, "metal") for x in (-800, 800)]
        return out
    if kind == "outdoor_table":
        wood, metal = (0.62, 0.45, 0.28), (0.2, 0.2, 0.2)
        s = h / 740.0
        out = [(_cyl(450 * s, 35 * s, Vector(0, 0, 705 * s)), wood, "wood"), (_cyl(35 * s, 705 * s, Vector()), metal,
                                                                             "metal")]
        for i in range(4):
            a = math.pi / 2 * i
            cx, cy = 750 * s * math.cos(a), 750 * s * math.sin(a)
            seat = _box_c(440 * s, 440 * s, 40 * s, cx, cy, 430 * s)
            back = _box_c(440 * s, 40 * s, 420 * s, cx, cy + 200 * s, 470 * s)
            back.rotate(Vector(cx, cy, 0), Vector(0, 0, 1), math.degrees(a) - 90)
            out += [(seat, wood, "wood"), (back, wood, "wood")]
            out += [(_cyl(15 * s, 430 * s, Vector(cx + dx * s, cy + dy * s, 0)), metal, "metal")
                    for dx, dy in ((-190, -190), (190, -190), (190, 190), (-190, 190))]
        return out
    if kind == "umbrella":
        return [(_cyl(25, h - 300, Vector()), (0.85, 0.85, 0.85), "metal"),
                (Part.makeCone(0.55 * h, 30, 420, Vector(0, 0, h - 420)), pick([(0.95, 0.95, 0.9), (0.75, 0.2, 0.2),
                                                                                 (0.2, 0.4, 0.6)]), "fabric")]
    if kind == "street_light":
        grey = (0.3, 0.32, 0.34)
        return [(Part.makeCone(90, 50, h, Vector()), grey, "metal"),
                (_cyl(40, 1200, Vector(0, 0, h - 60), Vector(1, 0, 0)), grey, "metal"),
                (_box_c(500, 220, 90, 1150, 0, h - 120), grey, "metal"),
                (_box_c(420, 160, 20, 1150, 0, h - 140), (1.0, 0.92, 0.75), "emit")]
    _fail("unknown kind %r" % kind, ", ".join(ENTOURAGE))


_HEIGHTS = {"person": (1600, 1850), "child": (1050, 1350), "car": (1450, 1450), "scooter": (1150, 1150),
            "bicycle": (1000, 1000), "tree": (6000, 6000), "conifer": (7000, 7000), "palm": (7500, 7500),
            "shrub": (900, 900), "potted_plant": (900, 900), "hedge": (1200, 1200), "bench": (800, 800),
            "outdoor_table": (740, 740), "umbrella": (2500, 2500), "street_light": (6000, 6000)}


def _blockers(d, z):
    """XY boxes of buildings and solids that items must not land in."""
    out = []
    for o in d.Objects:
        if "AIEntourage" in o.PropertiesList or o.TypeId in ("App::DocumentObjectGroup", "App::Part", "App::Origin"):
            continue
        sh = getattr(o, "Shape", None)
        vo = getattr(o, "ViewObject", None)
        if sh is None or sh.isNull() or not sh.Solids or not o.Visibility or (vo is not None and not vo.Visibility):
            continue
        bb = sh.BoundBox
        if bb.ZLength > 300 and bb.ZMin < z + 1500 and bb.ZMax > z + 100:
            out.append(bb)
    return out


def _inside(pts, p):
    from .finish import inside
    return inside(pts, p)


def _ground(d, p, z):
    if z is not None:
        return z
    try:
        from .bimx import _ground_z
        return _ground_z(d, p)
    except Exception:
        return 0.0


@tool("entourage", "People, cars, scooters, bicycles, trees, palms, conifers, shrubs, potted plants, hedges, benches, "
      "outdoor tables, umbrellas and street lights for renders: kind at='x,y; ...' | area=<corners/outline> count | "
      "along=<line> spacing; avoids buildings, random sizes/colours (seed)")
def entourage(kind, at=None, area=None, along=None, count=None, spacing=None, height=None, direction=None, z=None,
              seed=1, exact=False, name=None):
    d = _doc()
    kind = _choice(kind, ENTOURAGE, "kind")
    if sum(x is not None for x in (at, area, along)) != 1:
        _fail("give exactly one of at=, area= or along=", "at='x,y; x,y' (spots), area='x1,y1; x2,y2' count=10 "
                                                          "(scatter) or along='x,y; x,y' spacing=5m (a row)")
    if kind == "hedge" and along is None:
        _fail("a hedge follows a line", "give along='x,y; x,y; ...'")
    exact = _flag(exact, "exact")
    rnd = random.Random(int(_num(seed, "seed", 0, 1e9, True)))
    lo, hi = _HEIGHTS[kind]
    if height is not None:
        lo = hi = _len(height, "height")
    if not 200 <= lo <= 40000:
        _fail("height %s is not sensible for a %s" % (fl(lo), kind), "e.g. height=6m for a tree, 1.7m for a person")
    sp = _len(spacing, "spacing") if spacing is not None else None
    z0 = units.length(z) if z is not None else None
    spots = []   # (point, angle deg or None)
    if at is not None:
        items = str(at).replace("|", ";").split(";") if isinstance(at, str) else list(at)
        pp = [units.point(p) for p in items if str(p).strip()]
        spots = [(p, None) for p in pp]
    elif along is not None:
        pts = _points(along)
        if kind == "hedge":
            spots = []
        else:
            gap = sp or {"tree": 5000, "palm": 5000, "conifer": 4000, "car": 5500, "street_light": 25000,
                         "person": 1500, "child": 1200, "bench": 3000}.get(kind, _FOOT[kind] * 2.0)
            carry = 0.0
            for a, b in zip(pts, pts[1:]):
                seg = Vector(b.x - a.x, b.y - a.y, 0)
                L = seg.Length
                if L < 1:
                    continue
                ang = math.degrees(math.atan2(seg.y, seg.x))
                s = carry
                while s <= L + 1e-6:
                    p = a + (b - a) * (s / L)
                    spots.append((Vector(p.x, p.y, 0), ang))
                    s += gap
                carry = s - L
            if not spots:
                _fail("the line has no length", "give 2+ distinct points")
    else:
        pts = _points(area)
        if len(pts) == 2:
            a, b = pts
            pts = [Vector(min(a.x, b.x), min(a.y, b.y), 0), Vector(max(a.x, b.x), min(a.y, b.y), 0),
                   Vector(max(a.x, b.x), max(a.y, b.y), 0), Vector(min(a.x, b.x), max(a.y, b.y), 0)]
        xs, ys = [p.x for p in pts], [p.y for p in pts]
        ar = abs(sum(pts[i].x * pts[i - 1].y - pts[i - 1].x * pts[i].y for i in range(len(pts)))) / 2.0
        if ar < 1e4:
            _fail("the area is too small (%s)" % units.fmt_area(ar), "give corners at least 100 mm apart")
        gap = sp or _FOOT[kind] * 1.5
        n = int(_num(count, "count", 1, 200, True)) if count is not None else max(1, min(200, int(ar / (gap * gap * 4))))
        zz = z0 if z0 is not None else _ground(d, Vector(sum(xs) / len(xs), sum(ys) / len(ys), 0), None)
        blk = _blockers(d, zz)
        r = _FOOT[kind] / 2.0
        tries = 0
        while len(spots) < n and tries < n * 200:
            tries += 1
            p = Vector(rnd.uniform(min(xs), max(xs)), rnd.uniform(min(ys), max(ys)), 0)
            if not _inside(pts, p) or any(bb.XMin - r < p.x < bb.XMax + r and bb.YMin - r < p.y < bb.YMax + r
                                          for bb in blk):
                continue
            if any((p - q).Length < gap for q, _a in spots):
                continue
            spots.append((p, None))
        if not spots:
            _fail("no free spot in the area (buildings fill it or spacing %s is too big)" % fl(gap),
                  "use a bigger area, a smaller spacing, or at= for exact spots")
    face_dir = None
    if direction is not None and str(direction).strip().lower() not in ("random", "along"):
        s = str(direction).strip().lower()
        if re.match(r"^-?[\d.]+\s*(deg|°)?$", s):
            face_dir = units.angle(s if s.endswith(("deg", "°")) else s + "deg")
        else:
            v = _direction(s, "direction")
            face_dir = math.degrees(math.atan2(v.y, v.x))
    follow = direction is None or str(direction).strip().lower() == "along"
    grp = d.addObject("App::DocumentObjectGroup", "Entourage")
    _label(grp, name, "Entourage %s" % kind.replace("_", " "))
    made = []
    if kind == "hedge":
        pts = _points(along)
        w = max(300.0, lo * 0.5)
        for i, (a, b) in enumerate(zip(pts, pts[1:])):
            seg = Vector(b.x - a.x, b.y - a.y, 0)
            if seg.Length < 1:
                continue
            gz = _ground(d, a, z0)
            box = Part.makeBox(seg.Length + w, w, lo, Vector(-w / 2, -w / 2, 0))
            box.rotate(Vector(), Vector(0, 0, 1), math.degrees(math.atan2(seg.y, seg.x)))
            box.translate(Vector(a.x, a.y, gz))
            o = _paint_obj(d, [(box, _LEAF[2], "foliage")], "Hedge %d" % (i + 1), kind)
            grp.addObject(o)
            made.append(o)
        if not made:
            _fail("the hedge line has no length", "give 2+ distinct points")
        L = sum((b - a).Length for a, b in zip(pts, pts[1:]))
        return {"id": grp.Label, "count": len(made), "summary": "hedge %s long, %s high, %s wide along %d point(s) "
                "in %s" % (fl(L), fl(lo), fl(w), len(pts), grp.Label)}
    for i, (p, ang) in enumerate(spots):
        h = lo if exact or lo == hi else rnd.uniform(lo, hi)
        if lo == hi and not exact and kind not in ("car", "scooter", "bicycle", "bench", "outdoor_table",
                                                  "street_light"):
            h = lo * rnd.uniform(0.9, 1.1)
        parts = _build(kind, h, rnd, exact)
        rot = face_dir if face_dir is not None else (ang if (ang is not None and follow) else (
            0.0 if exact else rnd.uniform(0, 360)))
        gz = _ground(d, p, z0)
        moved = []
        for sh, rgb, hint in parts:
            sh = sh.copy()
            sh.rotate(Vector(), Vector(0, 0, 1), rot)
            sh.translate(Vector(p.x, p.y, gz))
            moved.append((sh, rgb, hint))
        o = _paint_obj(d, moved, "%s %d" % (kind.replace("_", " ").capitalize(), i + 1), kind)
        grp.addObject(o)
        made.append(o)
    hs = [o.Shape.BoundBox.ZLength for o in made]
    return {"id": grp.Label, "count": len(made), "ids": [o.Label for o in made][:20],
            "summary": "%d %s placed in %s (%s high%s); they show in render, walkthrough and blender_live" % (
                len(made), kind.replace("_", " ") + ("s" if len(made) != 1 else ""), grp.Label,
                fl(min(hs)) if abs(max(hs) - min(hs)) < 1 else "%s to %s" % (fl(min(hs)), fl(max(hs))),
                ", %d asked, the rest had no free spot" % int(count) if count is not None and area is not None and
                len(made) < int(count) else "")}


# ================================================================================================ render material
_WOOD = {"oak": (0.66, 0.48, 0.3), "walnut": (0.36, 0.22, 0.13), "teak": (0.58, 0.38, 0.2), "maple": (0.88, 0.74, 0.55),
         "pine": (0.88, 0.7, 0.46), "cherry": (0.62, 0.33, 0.2), "ash": (0.82, 0.72, 0.56), "mahogany": (0.45, 0.2, 0.12),
         "bamboo": (0.84, 0.72, 0.46), "rosewood": (0.35, 0.16, 0.1), "plywood": (0.86, 0.74, 0.55)}
_METAL = {"steel": ((0.7, 0.7, 0.72), 0.3), "brushed_steel": ((0.72, 0.72, 0.74), 0.32), "stainless": ((0.8, 0.8, 0.82), 0.2),
          "chrome": ((0.95, 0.95, 0.95), 0.03), "aluminium": ((0.91, 0.92, 0.92), 0.25), "brass": ((0.9, 0.72, 0.38), 0.2),
          "copper": ((0.95, 0.6, 0.45), 0.2), "gold": ((1.0, 0.78, 0.34), 0.15), "bronze": ((0.7, 0.45, 0.25), 0.3),
          "black_metal": ((0.05, 0.05, 0.05), 0.4)}
RMAT = {
    "glass": dict(color=(0.92, 0.96, 0.97), rough=0.0, trans=1.0, ior=1.5),
    "frosted_glass": dict(color=(0.92, 0.95, 0.96), rough=0.35, trans=1.0, ior=1.5),
    "tinted_glass": dict(color=(0.45, 0.6, 0.62), rough=0.0, trans=1.0, ior=1.5),
    "mirror": dict(color=(0.95, 0.95, 0.95), rough=0.0, metal=1.0),
    "water": dict(color=(0.55, 0.78, 0.85), rough=0.02, trans=1.0, ior=1.33, bump=0.25, bump_scale=6.0),
    "marble": dict(color=(0.93, 0.92, 0.9), color2=(0.55, 0.55, 0.58), rough=0.08, coat=0.5, pattern="marble",
                   pattern_scale=3.0),
    "granite": dict(color=(0.45, 0.43, 0.42), color2=(0.12, 0.12, 0.12), rough=0.12, coat=0.4, pattern="granite",
                    pattern_scale=150.0),
    "slate": dict(color=(0.25, 0.27, 0.3), rough=0.6, bump=0.3, bump_scale=30.0),
    "sandstone": dict(color=(0.8, 0.68, 0.5), color2=(0.7, 0.58, 0.42), rough=0.85, bump=0.4, bump_scale=80.0,
                      pattern="noise", pattern_scale=20.0),
    "concrete": dict(color=(0.6, 0.6, 0.58), color2=(0.5, 0.5, 0.49), rough=0.8, bump=0.2, bump_scale=60.0,
                     pattern="noise", pattern_scale=12.0),
    "polished_concrete": dict(color=(0.62, 0.62, 0.6), color2=(0.52, 0.52, 0.5), rough=0.2, coat=0.3, pattern="noise",
                              pattern_scale=8.0),
    "fabric": dict(color=(0.6, 0.58, 0.55), rough=0.95, sheen=0.6, bump=0.15, bump_scale=400.0),
    "velvet": dict(color=(0.45, 0.12, 0.18), rough=1.0, sheen=1.0),
    "linen": dict(color=(0.85, 0.82, 0.75), rough=0.95, sheen=0.3, bump=0.2, bump_scale=500.0),
    "leather": dict(color=(0.35, 0.2, 0.12), rough=0.45, coat=0.2, bump=0.3, bump_scale=200.0),
    "plastic": dict(color=(0.8, 0.8, 0.8), rough=0.4),
    "glossy_plastic": dict(color=(0.8, 0.8, 0.8), rough=0.1, coat=0.5),
    "rubber": dict(color=(0.08, 0.08, 0.08), rough=0.9),
    "ceramic": dict(color=(0.95, 0.95, 0.93), rough=0.1, coat=0.6),
    "matte_paint": dict(color=(0.9, 0.9, 0.88), rough=0.85),
    "gloss_paint": dict(color=(0.9, 0.9, 0.88), rough=0.15, coat=0.5),
    "emissive": dict(color=(1.0, 0.95, 0.85), rough=0.5, emit=8.0),
}
RMAT.update({k: dict(color=c, rough=0.45, coat=0.25, pattern="wood", pattern_scale=12.0) for k, c in _WOOD.items()})
RMAT.update({k: dict(color=c, rough=r, metal=1.0, aniso=0.6 if k == "brushed_steel" else 0.0)
             for k, (c, r) in _METAL.items()})
RMAT["polished_stone"] = RMAT["marble"]

DOCS["render_material"] = {
    "refs": "objects to dress (labels, comma list)",
    "kind": "physical material: " + ", ".join(sorted(RMAT)),
    "color": "override the colour: a name (oak, white, navy...), '#rrggbb' or 'r,g,b'",
    "roughness": "0 (mirror-polished) ... 1 (fully matte); default from the kind",
    "bump": "surface relief 0 ... 1 (0 = smooth); default from the kind",
    "reflectivity": "specular level 0 ... 1 (0.5 is normal for most materials)",
    "emission": "glow strength for lamps/LED strips/screens, e.g. 5 (0 = none)",
    "clear": "true: remove the render material (the object goes back to its colour + name hints)",
    "example": "render_material refs=Pool kind=water ; render_material refs=Counter kind=granite ; "
               "render_material refs=Table kind=walnut roughness=0.3",
}


@tool("render_material", "Physical render material on objects: kind = glass, frosted_glass, water, mirror, marble, "
      "granite, concrete, metals (steel, chrome, brass, copper, gold...), fabric, velvet, leather, woods (oak, walnut, "
      "teak...), ceramic, emissive...; optional color, roughness, bump, reflectivity, emission")
def render_material(refs, kind=None, color=None, roughness=None, bump=None, reflectivity=None, emission=None,
                    clear=False):
    objs = _refs(refs)
    for o in objs:
        sh = getattr(o, "Shape", None)
        if sh is None or sh.isNull() or not sh.Faces:
            _fail("%s has no surfaces to dress" % o.Label, "give solid objects (walls, slabs, furniture...)")
    if _flag(clear, "clear"):
        for o in objs:
            if "AIRenderMaterial" in o.PropertiesList:
                o.AIRenderMaterial = ""
        return {"id": objs[0].Label, "summary": "render material removed from %s" % ", ".join(o.Label for o in objs)}
    if kind is None:
        _fail("give kind=", "one of: " + ", ".join(sorted(RMAT)))
    k = _choice(kind, sorted(RMAT), "kind")
    p = dict(RMAT[k])
    p["kind"] = k
    if color is not None:
        c = _rgb(color)
        if p.get("color2"):
            p["color2"] = [x * 0.6 for x in c]
        p["color"] = c
    if roughness is not None:
        p["rough"] = _num(roughness, "roughness", 0, 1)
    if bump is not None:
        p["bump"] = _num(bump, "bump", 0, 1)
    if reflectivity is not None:
        p["spec"] = _num(reflectivity, "reflectivity", 0, 1)
    if emission is not None:
        p["emit"] = _num(emission, "emission", 0, 1000)
    raw = json.dumps(p)
    for o in objs:
        if "AIRenderMaterial" not in o.PropertiesList:
            o.addProperty("App::PropertyString", "AIRenderMaterial", "AI", "render_material settings (JSON)")
        o.AIRenderMaterial = raw
        vo = getattr(o, "ViewObject", None)
        if vo is not None and hasattr(vo, "ShapeColor") and p.get("color"):
            vo.ShapeColor = tuple(p["color"])
            if p.get("trans"):
                vo.Transparency = 60
    bits = ["roughness %.2f" % p["rough"]]
    for key, txt in (("metal", "metallic"), ("trans", "transparent, IOR %.2f" % p.get("ior", 1.45)),
                     ("bump", "bump %.2f" % p.get("bump", 0)), ("emit", "glow %g" % p.get("emit", 0)),
                     ("pattern", "%s grain/veining" % p.get("pattern"))):
        if p.get(key):
            bits.append(txt)
    return {"id": objs[0].Label, "kind": k, "summary": "%s render material on %s (%s); shows in render, scene, "
            "panorama, animate, walkthrough and blender_live" % (k.replace("_", " "), ", ".join(
                o.Label for o in objs), ", ".join(bits))}


# ================================================================================================ render environment
SKIES = ("clear", "cloudy", "overcast", "dusk", "night", "hdri")
STYLES = ("photo", "clay", "white", "sketch", "watercolour")

DOCS["render_env"] = {
    "sky": "clear (sun + blue sky, default), cloudy, overcast (soft, no hard shadows), dusk (low warm sun), night "
           "(dark sky, every light fixture and room light on), hdri (use the hdri image)",
    "hdri": "path to an .hdr/.exr/.jpg equirectangular sky image (sets sky=hdri)",
    "hdri_strength": "HDRI brightness multiplier (default 1)",
    "rotation": "turn the HDRI around the vertical axis, e.g. 90deg",
    "fog": "haze/fog amount 0 (none) ... 1 (thick)",
    "rain": "true: rainy look (overcast, wet reflective ground, light haze)",
    "exposure": "brighter/darker in stops, e.g. 0.5 or -1",
    "style": "photo (default), clay/white (white model), sketch (white + black outlines), watercolour (pastel + "
             "soft outlines)",
    "reset": "true: back to the default clear-sky photo look",
    "example": "render_env sky=dusk fog=0.2 ; render_env sky=night ; render_env style=clay ; render_env reset=true",
}


@tool("render_env", "Render environment for render/scene/panorama/animate/walkthrough: sky=clear|cloudy|overcast|dusk|"
      "night (lights on)|hdri hdri=<image>, fog=0..1, rain=true, exposure=+-stops, style=photo|clay|sketch|watercolour; "
      "reset=true for the default")
def render_env(sky=None, hdri=None, hdri_strength=None, rotation=None, fog=None, rain=None, exposure=None, style=None,
               reset=False):
    d = _doc()
    E = {} if _flag(reset, "reset") else dict(_meta(d, "AIRenderEnv", {}) or {})
    if sky is not None:
        E["sky"] = _choice(sky, SKIES, "sky")
        if E["sky"] != "hdri":
            E.pop("hdri", None)
    if hdri is not None:
        p = os.path.abspath(os.path.expanduser(str(hdri)))
        if not os.path.isfile(p):
            _fail("no image file %s" % p, "give an existing .hdr/.exr/.jpg/.png equirectangular image")
        if not p.lower().endswith((".hdr", ".exr", ".jpg", ".jpeg", ".png", ".tif", ".tiff")):
            _fail("%s is not an image" % os.path.basename(p), "use .hdr, .exr, .jpg or .png")
        E["hdri"], E["sky"] = p, "hdri"
    if E.get("sky") == "hdri" and not E.get("hdri"):
        _fail("sky=hdri needs an image", "add hdri=~/skies/park.hdr")
    if hdri_strength is not None:
        E["hdri_strength"] = _num(hdri_strength, "hdri_strength", 0, 100)
    if rotation is not None:
        E["rotation"] = units.angle(rotation)
    if fog is not None:
        E["fog"] = _num(fog, "fog", 0, 1)
    if rain is not None:
        E["rain"] = _flag(rain, "rain")
    if exposure is not None:
        E["exposure"] = _num(exposure, "exposure", -10, 10)
    if style is not None:
        st = _choice(style, STYLES, "style")
        E["style"] = "clay" if st == "white" else st
    _set_meta(d, "AIRenderEnv", E)
    parts = ["sky %s" % E.get("sky", "clear")]
    if E.get("hdri"):
        parts.append("HDRI %s" % os.path.basename(E["hdri"]))
    for key, txt in (("fog", "fog %.2f"), ("exposure", "exposure %+.1f")):
        if E.get(key):
            parts.append(txt % E[key])
    if E.get("rain"):
        parts.append("rain (wet ground)")
    parts.append("style %s" % E.get("style", "photo"))
    if E.get("sky") == "night":
        from . import render as R
        parts.append("%d lights on" % len(R._lights(d, True)))
    return {"id": "render environment", "env": E, "summary": "render environment: %s; used by render, scene, "
                                                              "panorama, animate and walkthrough" % ", ".join(parts)}


# ================================================================================================ render camera
_ASPECTS = {"16:9": 16 / 9.0, "4:3": 4 / 3.0, "3:2": 1.5, "1:1": 1.0, "21:9": 21 / 9.0, "9:16": 9 / 16.0,
            "4:5": 0.8, "2:1": 2.0, "a4": 297 / 210.0, "a3": 420 / 297.0}

DOCS["render_camera"] = {
    "lens": "focal length (35 mm film equivalent), e.g. 24mm (wide, interiors), 35mm, 50mm (natural), 85mm (tight)",
    "focus": "depth of field focus: an object label or a distance like '4m' (needs fstop)",
    "fstop": "aperture for depth of field, e.g. 2.8 (strong blur) ... 16 (almost none); 0 turns DOF off",
    "two_point": "true: two-point perspective (camera kept level, vertical lines stay vertical; architecture)",
    "aspect": "picture shape for renders without a size: " + ", ".join(_ASPECTS) + " or 'w:h'",
    "eye": "camera position 'x,y,z' (units ok); with target it is the camera that render view=camera and "
           "scene/panorama use (the window view moves there too)",
    "target": "point the camera looks at 'x,y,z'",
    "reset": "true: forget all render camera settings",
    "example": "render_camera lens=24mm two_point=true aspect=16:9 ; render_camera eye='12m,-9m,1.7m' "
               "target='4m,3m,1.5m' focus=Sofa fstop=2.8",
}


@tool("render_camera", "Render camera settings: lens=24mm, depth of field (focus=<object or distance> fstop=2.8), "
      "two_point=true (vertical lines straight), aspect=16:9, eye/target (a named render camera for view=camera)")
def render_camera(lens=None, focus=None, fstop=None, two_point=None, aspect=None, eye=None, target=None, reset=False):
    d = _doc()
    C = {} if _flag(reset, "reset") else dict(_meta(d, "AIRenderCamera", {}) or {})
    if lens is not None:
        L = _len(lens, "lens")
        if not 6 <= L <= 600:
            _fail("lens %s is out of range" % fl(L), "use 12mm ... 300mm (35 mm equivalent)")
        C["lens"] = L
    if fstop is not None:
        f = _num(fstop, "fstop", 0, 64)
        if f == 0:
            for k in ("fstop", "focus_point", "focus_distance", "focus_label"):
                C.pop(k, None)
        else:
            C["fstop"] = max(0.7, f)
    if focus is not None:
        s = str(focus).strip()
        hits = d.getObjectsByLabel(s) or ([d.getObject(s)] if d.getObject(s) else [])
        C.pop("focus_point", None)
        C.pop("focus_distance", None)
        if hits and getattr(hits[0], "Shape", None) is not None and not hits[0].Shape.isNull():
            c = hits[0].Shape.BoundBox.Center
            C["focus_point"], C["focus_label"] = [c.x / 1000.0, c.y / 1000.0, c.z / 1000.0], hits[0].Label
        else:
            try:
                C["focus_distance"] = units.length(s) / 1000.0
            except units.UnitError:
                _fail("focus %r is neither an object nor a distance" % focus, "give a label or e.g. focus=4m")
            C.pop("focus_label", None)
            if C["focus_distance"] <= 0:
                _fail("focus distance must be above 0")
        if "fstop" not in C:
            C["fstop"] = 4.0
    if two_point is not None:
        C["two_point"] = _flag(two_point, "two_point")
    if aspect is not None:
        s = str(aspect).strip().lower()
        if s in _ASPECTS:
            C["aspect"] = _ASPECTS[s]
        else:
            m = re.match(r"^(\d+(?:\.\d+)?)\s*[:x/]\s*(\d+(?:\.\d+)?)$", s)
            if not m or float(m.group(2)) == 0:
                _fail("cannot read aspect %r" % aspect, "use " + ", ".join(_ASPECTS) + " or 'w:h'")
            C["aspect"] = float(m.group(1)) / float(m.group(2))
        if not 0.2 <= C["aspect"] <= 5:
            _fail("aspect %.2f is out of range" % C["aspect"], "between 1:5 and 5:1")
    if (eye is None) != (target is None):
        _fail("give eye and target together", "eye='12m,-9m,1.7m' target='4m,3m,1.5m'")
    if eye is not None:
        e, t = units.point(eye), units.point(target)
        if (e - t).Length < 10:
            _fail("eye and target are the same point", "move the target away from the eye")
        C["eye"], C["target"] = [e.x / 1000.0, e.y / 1000.0, e.z / 1000.0], [t.x / 1000.0, t.y / 1000.0, t.z / 1000.0]
        if FreeCAD.GuiUp:
            try:
                import FreeCADGui as Gui
                from pivy import coin
                cam = Gui.ActiveDocument.ActiveView.getCameraNode()
                cam.position.setValue(e.x, e.y, e.z)
                cam.pointAt(coin.SbVec3f(t.x, t.y, t.z), coin.SbVec3f(0, 0, 1))
            except Exception:
                pass
    _set_meta(d, "AIRenderCamera", C)
    bits = []
    if C.get("lens"):
        bits.append("%g mm lens" % C["lens"])
    if C.get("fstop"):
        bits.append("depth of field f/%g focused on %s" % (C["fstop"], C.get("focus_label") or (
            fl(C["focus_distance"] * 1000) if C.get("focus_distance") else "the view centre")))
    if C.get("two_point"):
        bits.append("two-point perspective")
    if C.get("aspect"):
        bits.append("aspect %.2f:1" % C["aspect"])
    if C.get("eye"):
        bits.append("camera at %s looking at %s (render view=camera)" % (
            ", ".join(fl(x * 1000) for x in C["eye"]), ", ".join(fl(x * 1000) for x in C["target"])))
    return {"id": "render camera", "camera": C, "summary": "render camera: %s" % ("; ".join(bits) or
                                                                                 "default (no settings)")}


# ================================================================================================ panorama
DOCS["panorama"] = {
    "at": "camera point 'x,y' or 'x,y,z' (units ok); z defaults to floor + eye height",
    "room": "or a room name: the panorama is taken from its centre",
    "eye": "eye height above the floor (default 1.6m)",
    "look": "direction at the centre of the image: x, -y, '30deg' (default +y, north)",
    "size": "image size, 2:1 (default 4096x2048; '2048' = 2048x1024)",
    "quality": "final (Cycles, needed for 360) - draft is the same engine with few samples",
    "samples": "Cycles samples (default 64 final, 16 draft)",
    "out": "PNG path (default next to the model)",
    "show": "open the picture when done (window only)",
    "example": "panorama room=Living ; panorama at='5m,-12m' eye=1.7m size=4096x2048",
}


@tool("panorama", "360-degree equirectangular panorama (Blender Cycles) from a point or a room centre at eye height, "
      "for phone/VR viewers: at='x,y[,z]' | room=Living, eye=1.6m, size=4096x2048", mutates=False)
def panorama(at=None, room=None, eye="1.6m", look="+y", size=None, quality="final", samples=None, out=None,
             show=True):
    d = _doc()
    from . import render as R
    if (at is None) == (room is None):
        _fail("give at='x,y' or room=<name>", "e.g. panorama room=Living")
    eh = _len(eye, "eye")
    q = _choice(quality, ("draft", "final"), "quality")
    if size is not None and re.match(r"^\s*\d+\s*$", str(size)):
        w = int(str(size).strip())
        h = w // 2
    else:
        w, h = _size(size, "4096x2048")
    if abs(w - 2 * h) > 1:
        _fail("a 360 panorama must be 2:1, got %dx%d" % (w, h), "e.g. size=4096x2048 or size=2048")
    lv = _direction(look, "look")
    if room is not None:
        from . import finish
        rooms = finish.rooms(d)
        if room not in rooms:
            _fail("no room %r" % room, "rooms: " + (", ".join(sorted(rooms)) or "none (give at='x,y')"))
        pts, z, _h = rooms[room]
        p = Vector(sum(q_.x for q_ in pts) / len(pts), sum(q_.y for q_ in pts) / len(pts), (z or 0.0) + eh)
        where = "room %s" % room
    else:
        p = units.point(at)
        if len(str(at).split(",")) < 3:
            p.z = _ground(d, p, None) + eh
        where = "(%s, %s, %s)" % (fl(p.x), fl(p.y), fl(p.z))
    t = p + Vector(lv.x, lv.y, 0) * 1000.0
    cam = {"pos": [p.x / 1000.0, p.y / 1000.0, p.z / 1000.0], "target": [t.x / 1000.0, t.y / 1000.0, p.z / 1000.0],
           "pano": True, "persp": True}
    res = R.render_still(d, cam, w, h, q, samples or (16 if q == "draft" else 64), out and os.path.expanduser(out),
                         interior=room is not None, tag="panorama")
    _show(res["path"], show)
    return {"id": os.path.basename(res["path"]), "path": res["path"],
            "summary": "360 panorama %dx%d from %s (Cycles, %d objects, %d lights) in %.0f s: %s; open it in a 360 "
                       "viewer (phone/VR) - it is a standard equirectangular image; %s" % (
                           w, h, where, res["objects"], res["lights"], res["seconds"], res["path"], res["fidelity"])}


# ================================================================================================ scenes
DOCS["scene"] = {
    "action": "save (camera + visible objects + display + section + sun + look), apply (show it in the window), "
              "render (one scene, or every scene when name is empty), list, delete",
    "name": "scene name; render without a name renders all scenes",
    "view": "save: camera = current (the window view), iso, front, rear, left, right, top, inside (room=), "
            "dollhouse, camera (render_camera eye)",
    "room": "with view=inside: the room",
    "eye": "save: explicit camera position 'x,y,z' (with target)",
    "target": "save: point the explicit camera looks at",
    "hide": "save: labels/groups/layers hidden in this scene (comma list), on top of what is hidden now",
    "show": "save: labels/groups/layers shown in this scene even if hidden now",
    "display": "save: window draw style as_is, shaded, flat_lines, wireframe, hidden_line, points",
    "section": "save: section cut height ('1.2m') or point 'x,y,z' (renders cut the model there)",
    "keep": "with section: which side stays: below (plan cut), above, north, south, east, west",
    "location": "save: sun location (city or 'lat,lon') - with date and time",
    "date": "save: sun date (e.g. 2025-06-21, summer, winter)",
    "time": "save: sun time (e.g. 16:30)",
    "style": "save: render look for this scene: photo, clay, sketch, watercolour (default the render_env style)",
    "quality": "render: draft (EEVEE, quick) or final (Cycles)",
    "size": "render: picture size, e.g. 1280x800",
    "samples": "render: samples (default 24 draft, 64 final)",
    "folder": "render: output folder (default next to the model)",
    "example": "scene action=save name=Entrance view=iso hide=Roof time=17:00 location=Pune ; scene action=render",
}
_DRAW = {"as_is": 0, "points": 1, "wireframe": 2, "hidden_line": 3, "no_shading": 4, "shaded": 5, "flat_lines": 6}
_KEEP = {"below": (0, 0, -1), "above": (0, 0, 1), "north": (0, 1, 0), "south": (0, -1, 0), "east": (1, 0, 0),
         "west": (-1, 0, 0)}


def _expand(d, labels):
    out = []
    for o in _refs(labels, "hide/show"):
        out.append(o.Label)
        stack = list(getattr(o, "Group", []) or [])
        while stack:
            x = stack.pop()
            out.append(x.Label)
            stack += list(getattr(x, "Group", []) or [])
    return out


def _visible(o):
    vo = getattr(o, "ViewObject", None)
    return vo.Visibility if vo is not None else o.Visibility


def _set_visible(o, v):
    vo = getattr(o, "ViewObject", None)
    if vo is not None:
        vo.Visibility = v
    else:
        o.Visibility = v


def _geom(d):
    return [o for o in d.Objects if getattr(o, "Shape", None) is not None and o.TypeId not in (
        "App::Origin", "App::Line", "App::Plane")]


@tool("scene", "SketchUp/Revit-style scenes: action=save name= (camera view/eye, hidden objects/layers, display "
      "style, section, sun time, render look) | apply | render (one, or all scenes in one go) | list | delete",
      mutates=False)
def scene(action="list", name=None, view="current", room=None, eye=None, target=None, hide=None, show=None,
          display=None, section=None, keep="below", location=None, date=None, time=None, style=None,
          quality="draft", size="1280x800", samples=None, folder=None):
    from . import render as R
    d = FreeCAD.ActiveDocument
    if d is None:
        _fail("no document open", "open or create a model first")
    act = _choice(action, ("save", "apply", "render", "list", "delete"), "action")
    scenes = _meta(d, "AIScenes", {}) or {}
    if act == "list":
        return {"scenes": sorted(scenes), "summary": ("%d scenes: %s" % (len(scenes), ", ".join(sorted(scenes))))
                if scenes else "no scenes; save one with scene action=save name=..."}
    if act == "save":
        if not name:
            _fail("give name=", "e.g. scene action=save name=Entrance")
        v = R._check_view(view)
        S = {"view": v, "room": room}
        if (eye is None) != (target is None):
            _fail("give eye and target together", "eye='12m,-9m,1.7m' target='4m,3m,1.5m'")
        if eye is not None:
            e, t = units.point(eye), units.point(target)
            S["camera"] = {"pos": [e.x / 1000.0, e.y / 1000.0, e.z / 1000.0],
                           "target": [t.x / 1000.0, t.y / 1000.0, t.z / 1000.0], "persp": True, "angle": math.radians(40)}
        elif v == "camera":
            S["camera"] = R.cam_for(d, "camera", None, 1.6, FreeCAD.BoundBox())
        elif FreeCAD.GuiUp:
            import FreeCADGui as Gui
            S["camera"] = R._camera(v, room)
            S["gui"] = Gui.ActiveDocument.ActiveView.getCamera() if v == "current" else None
        hidden = {o.Label for o in _geom(d) if not _visible(o)}
        if hide:
            hidden |= set(_expand(d, hide))
        if show:
            hidden -= set(_expand(d, show))
        S["hidden"] = sorted(hidden)
        S["shown"] = sorted(o.Label for o in _geom(d) if o.Label not in hidden)
        if display is not None:
            S["display"] = _choice(display, list(_DRAW), "display")
        if section is not None:
            s = str(section)
            p = units.point(section) if "," in s else Vector(0, 0, units.length(section))
            k = _choice(keep, list(_KEEP), "keep")
            S["section"] = {"at": [p.x, p.y, p.z], "keep": k}
        if location is not None or date is not None or time is not None:
            S["sun"] = R._sun(d, location, date, time)
        if style is not None:
            st = _choice(style, STYLES, "style")
            S["style"] = "clay" if st == "white" else st
        scenes[name] = S
        _set_meta(d, "AIScenes", scenes)
        bits = [("camera %s" % v) if "camera" in S or FreeCAD.GuiUp else "camera %s (computed at render)" % v,
                "%d hidden" % len(S["hidden"])]
        for key in ("display", "style"):
            if S.get(key):
                bits.append("%s %s" % (key, S[key]))
        if S.get("section"):
            bits.append("section at %s keep %s" % (fl(S["section"]["at"][2]) if "," not in str(section) else section,
                                                   S["section"]["keep"]))
        if S.get("sun"):
            bits.append("sun %s %s" % (S["sun"]["date"], S["sun"]["time"]))
        return {"id": name, "summary": "scene %r saved: %s" % (name, ", ".join(bits))}
    if act in ("apply", "delete") and not name:
        _fail("give name=", "scenes: " + (", ".join(sorted(scenes)) or "none"))
    if name and name not in scenes:
        _fail("no scene %r" % name, "scenes: " + (", ".join(sorted(scenes)) or "none; save one first"))
    if act == "delete":
        del scenes[name]
        _set_meta(d, "AIScenes", scenes)
        return {"id": name, "summary": "scene %r deleted; %d left" % (name, len(scenes))}
    if act == "apply":
        S = scenes[name]
        n = _apply_vis(d, S)
        done = ["%d objects hidden" % n]
        if FreeCAD.GuiUp:
            import FreeCADGui as Gui
            v = Gui.ActiveDocument.ActiveView
            if S.get("gui"):
                v.setCamera(S["gui"])
            if S.get("display") is not None:
                Gui.runCommand("Std_DrawStyle", _DRAW[S["display"]])
            done.append("camera and display set")
        if S.get("section"):
            from ..registry import call
            sec = S["section"]
            call("clip_plane", {"state": "on", "at": "%g,%g,%g" % tuple(sec["at"]), "keep": sec["keep"]})
            done.append("section on")
        if S.get("sun"):
            _set_meta(d, "AISun", S["sun"])
            done.append("sun %s" % S["sun"]["time"])
        return {"id": name, "summary": "scene %r applied: %s" % (name, ", ".join(done))}
    q = _choice(quality, ("draft", "final"), "quality")
    w, h = _size(size, "1280x800")
    names = [name] if name else sorted(scenes)
    if not names:
        _fail("no scenes to render", "save one: scene action=save name=...")
    outdir = os.path.expanduser(folder) if folder else None
    if outdir:
        os.makedirs(outdir, exist_ok=True)
    rows = []
    for nm in names:
        S = scenes[nm]
        before = {o.Name: _visible(o) for o in _geom(d)}
        try:
            _apply_vis(d, S)
            meshes = R._mesh_objects(d, skip_covers=S["view"] == "dollhouse")
            cam = S.get("camera") or R.view_camera(d, S["view"], S.get("room"), w / float(h), R._bounds(meshes))
            sec = None
            if S.get("section"):
                sec = {"point": [x / 1000.0 for x in S["section"]["at"]], "normal": list(_KEEP[S["section"]["keep"]])}
            env = dict(R._env(d))
            if S.get("style"):
                env["style"] = S["style"]
            out = os.path.join(outdir, "%s.png" % re.sub(r"[^\w.-]+", "_", nm)) if outdir else None
            res = R.render_still(d, cam, w, h, q, samples, out, skip_covers=S["view"] == "dollhouse",
                                 interior=S["view"] in ("inside", "dollhouse"), sun=S.get("sun"), section=sec,
                                 env=env, tag="scene_" + re.sub(r"[^\w]+", "_", nm), ground=S["view"] != "inside")
        finally:
            for o in _geom(d):
                if o.Name in before:
                    _set_visible(o, before[o.Name])
        rows.append({"scene": nm, "path": res["path"], "seconds": round(res["seconds"], 1), "look": res["applied"],
                     "fidelity": res["fidelity"]})
    return {"id": names[0], "renders": rows, "path": rows[0]["path"],
            "summary": "rendered %d scene(s) %dx%d %s: %s" % (len(rows), w, h, "EEVEE" if q == "draft" else "Cycles",
                                                              "; ".join("%s -> %s (%s)" % (r["scene"], r["path"],
                                                                                           r["fidelity"]) for r in rows))}


def _apply_vis(d, S):
    hidden = set(S.get("hidden", []))
    shown = set(S.get("shown", []))
    n = 0
    for o in _geom(d):
        if o.Label in hidden:
            _set_visible(o, False)
            n += 1
        elif o.Label in shown:
            _set_visible(o, True)
    return n


# ================================================================================================ animate
ANIMS = ("orbit", "turntable", "flyover", "sun", "explode", "mechanism")

DOCS["animate"] = {
    "kind": "orbit/turntable (camera circles the model), flyover (drone pass over the model, or along points), "
            "sun (sun moving through a day, fixed camera), explode (parts fly apart from the centre), mechanism "
            "(parts turn or slide: a door swinging, a gate sliding, a lever)",
    "refs": "explode/mechanism: the parts that move (labels, comma list); explode default all visible solids",
    "motion": "mechanism: rotate or slide",
    "axis": "mechanism: turn axis / slide direction: z, x, -y or 'x,y,z' (default z)",
    "pivot": "mechanism rotate: point on the turn axis 'x,y,z' (default the first part's centre; a door's hinge "
             "edge for a swing)",
    "amount": "mechanism: total turn (e.g. 90deg) or slide (e.g. 1.2m); explode: spread factor (default 1)",
    "points": "flyover: camera path 'x,y; x,y; ...' instead of the automatic pass",
    "height": "flyover: flying height above the ground (default above the model)",
    "location": "sun: city or 'lat,lon' (default the sun_study location)",
    "date": "sun: date (default the sun_study date, else the equinox)",
    "start": "sun: first time of day (default 7:00)",
    "end": "sun: last time of day (default 18:00)",
    "view": "camera for sun/explode/mechanism: iso, front, rear, left, right, top, camera (render_camera eye)",
    "seconds": "video length (default 6 s)",
    "fps": "frames per second (default 24)",
    "frames": "exact frame count instead of seconds x fps",
    "size": "video size (default 640x360)",
    "samples": "EEVEE samples per frame (default 8)",
    "out": "MP4 path (default next to the model)",
    "show": "open the video when done (window only)",
    "example": "animate kind=orbit seconds=8 ; animate kind=sun location=Chennai date=2025-12-21 ; animate "
               "kind=mechanism refs=Door motion=rotate amount=90deg pivot='1m,0,0' axis=z",
}


def _ease(t):
    return t * t * (3 - 2 * t)


@tool("animate", "Video besides walkthroughs: kind = orbit/turntable, flyover (drone), sun (sun through a day), "
      "explode (assembly flies apart), mechanism (parts rotate/slide); rendered with Blender EEVEE to MP4",
      mutates=False)
def animate(kind="orbit", refs=None, motion="rotate", axis="z", pivot=None, amount=None, points=None, height=None,
            location=None, date=None, start="7:00", end="18:00", view="iso", seconds=6, fps=24, frames=None,
            size="640x360", samples=8, out=None, show=True):
    from . import render as R
    d = _doc()
    k = _choice(kind, ANIMS, "kind")
    k = "orbit" if k == "turntable" else k
    w, h = _size(size, "640x360")
    if w % 2 or h % 2:
        _fail("video size must be even, got %dx%d" % (w, h), "e.g. 640x360 or 1280x720")
    fp = int(_num(fps, "fps", 1, 60, True))
    n = int(_num(frames, "frames", 2, 3000, True)) if frames is not None else max(2, int(_num(seconds, "seconds", 0.1,
                                                                                               120) * fp))
    vw = R._check_view(view)
    meshes = R._mesh_objects(d, skip_covers=False)
    if not meshes:
        _fail("nothing visible to animate", "show some objects first")
    bb = R._bounds(meshes)
    c = bb.Center
    r = max(bb.DiagonalLength / 2.0, 200.0)
    M = lambda v: [v.x / 1000.0, v.y / 1000.0, v.z / 1000.0]
    cams, moves, suns, what = [], [], [], ""

    def fixed():
        cm = R.cam_for(d, vw, None, w / float(h), bb)
        return [dict(cm) for _ in range(n)]
    if k == "orbit":
        dist = r / math.sin(math.radians(20)) * 1.05
        for i in range(n):
            a = 2 * math.pi * i / n - math.pi / 2
            p = c + Vector(math.cos(a) * dist * 0.9, math.sin(a) * dist * 0.9, dist * 0.42)
            cams.append({"pos": M(p), "target": M(c)})
        what = "orbit around the model at %s" % fl(dist * 0.9)
    elif k == "flyover":
        H = (_len(height, "height") + bb.ZMin) if height is not None else bb.ZMax + r * 0.8
        if points is not None:
            pts = [Vector(p.x, p.y, H) for p in _points(points)]
            cams = [{"pos": cm["pos"], "target": [cm["target"][0], cm["target"][1], c.z / 1000.0]}
                    for cm in R.camera_track(pts, n, ahead=r)]
            what = "flight along %d points at %s" % (len(pts), fl(H))
        else:
            for i in range(n):
                t = i / float(max(1, n - 1))
                p = Vector(c.x - 1.6 * r + 3.2 * r * t, c.y - 1.8 * r + 1.4 * r * t, H)
                cams.append({"pos": M(p), "target": M(c)})
            what = "drone pass over the model at %s" % fl(H)
    elif k == "sun":
        from .bimx import sun_from_args, _time
        saved = R._sun(d) or {}
        loc = location if location is not None else ("%s,%s" % (saved["lat"], saved["lon"]) if saved.get("lat")
                                                     is not None else None)
        if loc is None:
            _fail("sun animation needs a location", "add location=Hyderabad (or run sun_study first)")
        dt = date if date is not None else (saved.get("date") or "equinox")
        t0, _tz = _time(start, 0)
        t1, _tz = _time(end, 0)
        if t1 <= t0:
            _fail("end %s is not after start %s" % (end, start), "e.g. start=7:00 end=18:00")
        for i in range(n):
            hr = t0 + (t1 - t0) * i / float(max(1, n - 1))
            suns.append(sun_from_args(loc, dt, "%d:%02d" % (int(hr), int(round(hr % 1 * 60)) % 60)))
        cams = fixed()
        what = "sun %s to %s on %s (altitude %.0f to %.0f deg)" % (start, end, suns[0]["date"],
                                                                   min(s["el"] for s in suns), max(s["el"] for s in suns))
    elif k == "explode":
        objs = _refs(refs) if refs else [o for o in d.Objects if getattr(o, "Shape", None) is not None and
                                         not o.Shape.isNull() and o.Shape.Solids and _visible(o) and
                                         "AIEntourage" not in o.PropertiesList and o.TypeId != "App::Part"]
        if len(objs) < 2:
            _fail("explode needs at least 2 parts", "give refs=A,B,C")
        f = _num(amount, "amount", 0.1, 10) if amount is not None else 1.0
        cc = FreeCAD.BoundBox()
        for o in objs:
            cc.add(o.Shape.BoundBox)
        for o in objs:
            dv = o.Shape.BoundBox.Center - cc.Center
            if dv.Length < 1e-6:
                dv = Vector(0, 0, 1) * (cc.ZLength / 2.0 + 1)
            off = dv * f
            keys = []
            for i in range(n):
                t = _ease(min(1.0, i / max(1.0, 0.7 * (n - 1))))
                keys.append([off.x * t / 1000.0, off.y * t / 1000.0, off.z * t / 1000.0, 0, 0, 1, 0])
            moves.append({"objs": [o.Name], "pivot": M(o.Shape.BoundBox.Center), "keys": keys})
        cams = fixed()
        what = "%d parts exploding x%g from the centre" % (len(objs), f)
    else:
        objs = _refs(refs)
        mo = _choice(motion, ("rotate", "slide"), "motion")
        ax = _direction(axis, "axis")
        if mo == "rotate":
            tot = units.angle(amount) if amount is not None else 90.0
            pv = units.point(pivot) if pivot is not None else objs[0].Shape.BoundBox.Center
            keys = [[0, 0, 0, ax.x, ax.y, ax.z, tot * _ease(i / float(max(1, n - 1)))] for i in range(n)]
            what = "%s turning %g deg about %s through (%s)" % (", ".join(o.Label for o in objs), tot, axis,
                                                              ", ".join(fl(x) for x in (pv.x, pv.y, pv.z)))
        else:
            tot = _len(amount, "amount") if amount is not None else 500.0
            pv = objs[0].Shape.BoundBox.Center
            keys = []
            for i in range(n):
                s = tot * _ease(i / float(max(1, n - 1))) / 1000.0
                keys.append([ax.x * s, ax.y * s, ax.z * s, 0, 0, 1, 0])
            what = "%s sliding %s along %s" % (", ".join(o.Label for o in objs), fl(tot), axis)
        moves.append({"objs": [o.Name for o in objs], "pivot": M(pv), "keys": keys})
        cams = fixed()
    for cm in cams:
        cm.pop("persp", None)
        cm.pop("angle", None)
    res = R.run_walk(d, cams, w, h, fp, int(_num(samples, "samples", 1, 256, True)),
                     os.path.expanduser(out) if out else None, moves=moves, suns=suns, interior=False, fov=50,
                     tag="anim_" + k)
    _show(res["path"], show)
    return {"id": os.path.basename(res["path"]), "path": res["path"], "frames": n, "blender": res["animated"],
            "summary": "%s animation: %s; %d frames at %d fps (%.1f s), %dx%d EEVEE, in %.0f s: %s" % (
                k, what, n, fp, n / float(fp), w, h, res["seconds"], res["path"])}


# ================================================================================================ 3D print slicing
_SLICERS = (("prusa", ["prusa-slicer", "PrusaSlicer", "/Applications/PrusaSlicer.app/Contents/MacOS/PrusaSlicer",
                       "/Applications/Original Prusa Drivers/PrusaSlicer.app/Contents/MacOS/PrusaSlicer"]),
            ("orca", ["orca-slicer", "OrcaSlicer", "/Applications/OrcaSlicer.app/Contents/MacOS/OrcaSlicer"]),
            ("cura", ["CuraEngine", "/Applications/UltiMaker Cura.app/Contents/MacOS/CuraEngine"]))
_DENS = {"pla": 1.24, "petg": 1.27, "abs": 1.04, "asa": 1.07, "tpu": 1.21, "nylon": 1.14}

DOCS["slice_print"] = {
    "part": "solid to print",
    "slicer": "auto (PrusaSlicer/OrcaSlicer CLI if installed, else the built-in slicer), prusa, orca, builtin",
    "layer": "layer height (default 0.2mm)",
    "infill": "infill percent 0-100 (default 20)",
    "perimeters": "wall loops (default 2)",
    "nozzle": "nozzle diameter (default 0.4mm)",
    "supports": "auto (under overhangs steeper than 45 deg), none, everywhere",
    "orient": "auto (lay the face that needs the least support flat), none (as modelled) or a face like Face3 to "
              "put on the bed",
    "material": ", ".join(_DENS) + " (weight + temperatures)",
    "speed": "print speed in mm/s (default 60; travel 150)",
    "bed": "printer volume WxDxH (default 220x220x250mm)",
    "gcode": "output .gcode path (default next to the model / temp folder)",
    "example": "slice_print part=Bracket layer=0.2mm infill=20 supports=auto orient=auto",
}


def _orientations(sh):
    """[(label, rotation)] candidates: as modelled + each large flat face turned to face down."""
    out = [("as modelled", FreeCAD.Rotation())]
    flats = sorted([(f.Area, i, f) for i, f in enumerate(sh.Faces) if f.Surface.__class__.__name__ == "Plane"],
                   key=lambda x: -x[0])[:8]
    for _a, i, f in flats:
        u0, u1, v0, v1 = f.ParameterRange
        n = f.normalAt((u0 + u1) / 2, (v0 + v1) / 2)
        out.append(("Face%d down" % (i + 1), FreeCAD.Rotation(n, Vector(0, 0, -1))))
    return out


def _overhang(sh, minz):
    """Overhang area (mm2) and support volume (mm3) estimate: faces pointing down > 45 deg, not on the bed."""
    area = vol = 0.0
    for f in sh.Faces:
        try:
            v, tris = f.tessellate(0.5)
        except Exception:
            continue
        for a, b, c in tris:
            p, q, r = v[a], v[b], v[c]
            n = (q - p).cross(r - p)
            A = n.Length / 2.0
            if A < 1e-9:
                continue
            n.normalize()
            zc = (p.z + q.z + r.z) / 3.0
            if n.z < -0.7072 and zc > minz + 0.3:
                area += A * -n.z
                vol += A * -n.z * (zc - minz)
    return area, vol


def _place(sh, rot):
    s = sh.copy()
    s.rotate(Vector(), rot.Axis, math.degrees(rot.Angle))
    bb = s.BoundBox
    s.translate(Vector(-bb.Center.x, -bb.Center.y, -bb.ZMin))
    return s


def _ext_slicer(which):
    import shutil
    for key, cands in _SLICERS:
        if which not in ("auto", key):
            continue
        for c in cands:
            p = shutil.which(c) if not c.startswith("/") else (c if os.path.exists(c) else None)
            if p:
                return key, p
    return None, None


@tool("slice_print", "Slice a part for FDM printing: PrusaSlicer/OrcaSlicer CLI if installed, else a built-in "
      "slicer; auto-orients (least support), writes G-code, reports print time, filament length/weight and support; "
      "part layer=0.2mm infill=20 supports=auto", mutates=False)
def slice_print(part, slicer="auto", layer="0.2mm", infill=20, perimeters=2, nozzle="0.4mm", supports="auto",
                orient="auto", material="pla", speed=60, bed="220x220x250mm", gcode=None):
    o = _solid(part)
    sl = _choice(slicer, ("auto", "prusa", "orca", "builtin"), "slicer")
    lh = _len(layer, "layer")
    nz = _len(nozzle, "nozzle")
    if not 0.04 <= lh <= nz * 0.85:
        _fail("layer %s does not suit a %s nozzle" % (fl(lh), fl(nz)), "use 0.05 ... %s" % fl(nz * 0.8))
    inf = _num(infill, "infill", 0, 100) / 100.0
    per = int(_num(perimeters, "perimeters", 1, 10, True))
    sup = _choice(supports, ("auto", "none", "everywhere"), "supports")
    mat = _choice(material, list(_DENS), "material")
    spd = _num(speed, "speed", 5, 500)
    dims = [x for x in re.split(r"\s*[x*]\s*", str(bed).strip().lower()) if x]
    if len(dims) != 3:
        _fail("bed must be WxDxH", "e.g. bed=220x220x250mm")
    unit = re.search(r"[a-z]+$", dims[-1])
    bw = [_len(x if re.search(r"[a-z]", x) else x + (unit.group(0) if unit else "mm"), "bed") for x in dims]
    sh = o.Shape
    cands = _orientations(sh)
    ov = str(orient).strip().lower()
    if ov == "none":
        cands = cands[:1]
    elif ov != "auto":
        m = re.match(r"^face(\d+)$", ov)
        if not m or not 1 <= int(m.group(1)) <= len(sh.Faces):
            _fail("orient must be auto, none or FaceN (1-%d), got %r" % (len(sh.Faces), orient), "e.g. orient=Face3")
        f = sh.Faces[int(m.group(1)) - 1]
        u0, u1, v0, v1 = f.ParameterRange
        cands = [("Face%s down" % m.group(1), FreeCAD.Rotation(f.normalAt((u0 + u1) / 2, (v0 + v1) / 2),
                                                               Vector(0, 0, -1)))]
    best = None
    for lab, rot in cands:
        s = _place(sh, rot)
        bb = s.BoundBox
        a, v = _overhang(s, 0.0)
        score = v + bb.ZLength * bb.XLength * bb.YLength * 0.002
        if best is None or score < best[0] - 1e-6:
            best = (score, lab, rot, s, a, v)
    _score, olab, rot, s, ov_area, sup_vol = best
    bb = s.BoundBox
    fits = all(a <= b + 1e-6 for a, b in zip(sorted([bb.XLength, bb.YLength]), sorted(bw[:2]))) and \
        bb.ZLength <= bw[2] + 1e-6
    if not fits:
        _fail("%s (%s x %s x %s laid %s) does not fit the %s bed" % (o.Label, fl(bb.XLength), fl(bb.YLength),
                                                                    fl(bb.ZLength), olab, bed),
              "scale the part, split it, or give a bigger bed=")
    if sup == "none":
        sup_vol = 0.0
    path = _out(gcode, o.Label, ".gcode")
    kind, exe = (None, None) if sl == "builtin" else _ext_slicer(sl)
    if sl in ("prusa", "orca") and not exe:
        _fail("%s slicer is not installed" % sl, "install it (brew install --cask %s) or use slicer=builtin" % (
            "prusaslicer" if sl == "prusa" else "orcaslicer"))
    dens = _DENS[mat]
    if exe:
        import Mesh
        import MeshPart
        stl = os.path.join(tempfile.mkdtemp(prefix="aibridge_slice_"), "part.stl")
        MeshPart.meshFromShape(Shape=s, LinearDeflection=0.02, AngularDeflection=0.2, Relative=False).write(stl)
        cmd = [exe, "--export-gcode", "--layer-height", str(lh), "--fill-density", "%d%%" % int(inf * 100),
               "--perimeters", str(per), "--nozzle-diameter", str(nz), "-o", path, stl]
        if sup != "none":
            cmd[1:1] = ["--support-material"] + (["--support-material-auto"] if sup == "auto" else [])
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
        if not os.path.exists(path):
            _fail("%s failed: %s" % (kind, (p.stderr or p.stdout).strip()[-300:]), "try slicer=builtin")
        txt = open(path, errors="replace").read()
        tm = re.search(r"estimated printing time.*?=\s*(.+)", txt)
        fm = re.search(r"filament used \[mm\]\s*=\s*([\d.]+)", txt)
        fil = float(fm.group(1)) if fm else 0.0
        secs_txt = tm.group(1).strip() if tm else "?"
        layers = txt.count(";LAYER_CHANGE") or int(bb.ZLength / lh)
        engine = kind
    else:
        res = _builtin_slice(s, lh, nz, inf, per, sup, spd, mat, path)
        fil, layers, secs = res["filament"], res["layers"], res["seconds"]
        secs_txt = "%dh%02dm" % (int(secs // 3600), int(secs % 3600 // 60))
        engine = "built-in slicer"
    grams = fil * math.pi * (1.75 / 2) ** 2 / 1000.0 * dens
    return {"id": o.Label, "gcode": path, "layers": layers, "filament_m": round(fil / 1000.0, 2),
            "weight_g": round(grams, 1), "time": secs_txt, "orientation": olab,
            "support_cm3": round(sup_vol / 1000.0, 2),
            "summary": "%s sliced with the %s: %s, %d layers of %s, %d%% infill, %d walls; print time %s, filament "
                       "%.2f m (%.1f g %s), support %s (%.1f cm3 under %.0f mm2 of overhang) -> %s" % (
                           o.Label, engine, olab, layers, fl(lh), inf * 100, per, secs_txt, fil / 1000.0, grams,
                           mat.upper(), sup, sup_vol / 1000.0, ov_area, path)}


def _wire_pts(w, step):
    pts = w.discretize(Distance=max(step, 0.2)) if w.Length > step else [v.Point for v in w.Vertexes]
    if w.isClosed() and pts and (pts[0] - pts[-1]).Length > 1e-6:
        pts.append(pts[0])
    return pts


def _builtin_slice(s, lh, nz, inf, per, sup, spd, mat, path):
    """Perimeters + rectilinear infill + simple supports per layer; returns {filament mm, layers, seconds}."""
    temps = {"pla": (205, 60), "petg": (235, 80), "abs": (245, 100), "asa": (250, 100), "tpu": (225, 50),
             "nylon": (255, 80)}[mat]
    efac = lh * nz * 1.05 / (math.pi * (1.75 / 2) ** 2)
    bb = s.BoundBox
    n_layers = max(1, int(math.ceil(bb.ZLength / lh - 1e-6)))
    solid_n = max(1, int(round(0.8 / lh)))
    sup_faces = []
    if sup != "none":
        for f in s.Faces:
            try:
                v, tris = f.tessellate(0.5)
            except Exception:
                continue
            polys, zmin = [], None
            for a, b, c in tris:
                p, q, r = v[a], v[b], v[c]
                n = (q - p).cross(r - p)
                if n.Length < 1e-9:
                    continue
                n.normalize()
                zc = (p.z + q.z + r.z) / 3.0
                if (n.z < -0.7072 or (sup == "everywhere" and n.z < -0.05)) and zc > 0.3:
                    try:
                        polys.append(Part.Face(Part.makePolygon([Vector(p.x, p.y, 0), Vector(q.x, q.y, 0),
                                                                 Vector(r.x, r.y, 0), Vector(p.x, p.y, 0)])))
                    except Part.OCCError:
                        continue
                    zmin = zc if zmin is None else min(zmin, zc)
            if polys:
                reg = polys[0].fuse(polys[1:]).removeSplitter() if len(polys) > 1 else polys[0]
                sup_faces.append((zmin, reg))
    out = ["; generated by AIBridge built-in slicer", "; layer_height = %g, infill = %d%%" % (lh, inf * 100),
           "M140 S%d" % temps[1], "M104 S%d" % temps[0], "G28", "M190 S%d" % temps[1], "M109 S%d" % temps[0],
           "G90", "M83", "G92 E0", "G1 Z5 F3000"]
    E = travel = cut = 0.0
    pos = Vector(0, 0, 0)
    ext_f, inf_f, trv_f = spd * 60, spd * 1.3 * 60, 150 * 60

    def emit(pts, feed, region_z):
        nonlocal E, travel, cut, pos
        if len(pts) < 2:
            return
        p0 = Vector(pts[0].x, pts[0].y, region_z)
        travel += (p0 - pos).Length
        out.append("G0 X%.3f Y%.3f F%d" % (p0.x, p0.y, trv_f))
        prev = p0
        for q in pts[1:]:
            q = Vector(q.x, q.y, region_z)
            L = (q - prev).Length
            if L < 1e-4:
                continue
            e = L * efac
            E += e
            cut += L / (feed / 60.0)
            out.append("G1 X%.3f Y%.3f E%.5f F%d" % (q.x, q.y, e, feed))
            prev = q
        pos = prev

    def hatch(face, spacing, ang, z):
        if spacing <= 0 or face is None or face.isNull() or face.Area < 1e-6:
            return
        fb = face.BoundBox
        c = fb.Center
        R = fb.DiagonalLength / 2 + 1
        d = Vector(math.cos(math.radians(ang)), math.sin(math.radians(ang)), 0)
        nrm = Vector(-d.y, d.x, 0)
        k = -R
        flip = False
        while k <= R:
            a, b = c + nrm * k - d * R, c + nrm * k + d * R
            a.z = b.z = z
            try:
                seg = Part.makeLine(a, b).common(face)
            except Part.OCCError:
                seg = None
            if seg is not None:
                for e in seg.Edges:
                    p, q = e.Vertexes[0].Point, e.Vertexes[-1].Point
                    emit([q, p] if flip else [p, q], inf_f, z)
            flip = not flip
            k += spacing
    for li in range(n_layers):
        z = bb.ZMin + lh * (li + 0.5)
        zt = bb.ZMin + lh * (li + 1)
        out.append(";LAYER:%d" % li)
        out.append("G1 Z%.3f F600" % zt)
        try:
            wires = s.slice(Vector(0, 0, 1), z)
        except Part.OCCError:
            wires = []
        face = None
        if wires:
            try:
                face = Part.makeFace(wires, "Part::FaceMakerBullseye")
            except Part.OCCError:
                face = None
        if face is not None and face.Area > 1e-6:
            inner = face
            for k in range(per):
                try:
                    off = face.makeOffset2D(-(nz / 2.0 + k * nz), join=0)
                except Part.OCCError:
                    break
                if off.isNull() or not off.Faces:
                    break
                for w in off.Wires:
                    emit(_wire_pts(w, nz), ext_f, zt)
                inner = off
            try:
                inner = face.makeOffset2D(-(per * nz), join=0)
            except Part.OCCError:
                inner = None
            dense = li < solid_n or li >= n_layers - solid_n
            fill = 1.0 if dense else inf
            if inner is not None and not inner.isNull() and inner.Faces and fill > 0:
                hatch(inner, nz / fill, 45 if li % 2 else -45, zt)
        regs = [reg for zmin, reg in sup_faces if zmin > zt + lh]
        if regs:
            reg = regs[0].fuse(regs[1:]) if len(regs) > 1 else regs[0]
            reg.translate(Vector(0, 0, zt))
            if face is not None:
                try:
                    grow = face.makeOffset2D(nz * 1.5)
                    grow.translate(Vector(0, 0, zt - face.BoundBox.ZMin))
                    reg = reg.cut(grow)
                except Part.OCCError:
                    pass
            for f in reg.Faces:
                hatch(f, nz / 0.15, 0, zt)
    out += ["M104 S0", "M140 S0", "G91", "G1 Z10 F600", "G90", "G28 X Y", "M84"]
    secs = cut + travel / 150.0 + n_layers * 1.5
    out.insert(2, "; estimated printing time = %dh %dm" % (int(secs // 3600), int(secs % 3600 // 60)))
    out.insert(3, "; filament used [mm] = %.1f" % E)
    with open(path, "w") as fh:
        fh.write("\n".join(out) + "\n")
    return {"filament": E, "layers": n_layers, "seconds": secs}


# ================================================================================================ mesh editing
MESH_ACTIONS = ("union", "difference", "intersection", "cut", "smooth", "scale", "fill_holes", "flip_normals",
                "split", "sections", "compare")

DOCS["mesh_edit"] = {
    "action": "union / difference / intersection (with other), cut (by a plane, keep one side), smooth, scale, "
              "fill_holes, flip_normals (make outward and consistent; all=true flips everything), split (separate "
              "shells into objects), sections (cross-section outlines), compare (deviation from a CAD solid)",
    "ref": "the mesh (or solid, meshed on the fly) label",
    "other": "union/difference/intersection: second mesh or solid; compare: the CAD solid to compare against",
    "point": "cut: a point on the plane 'x,y,z' (default the mesh centre)",
    "normal": "cut: plane normal x, y, z, -z or 'x,y,z'; sections: the stacking direction (default z)",
    "keep": "cut: which side stays: below (opposite the normal, default) or above",
    "iterations": "smooth: passes (default 3)",
    "factor": "scale: uniform factor, e.g. 0.5 or 25.4 (inch -> mm)",
    "size": "scale: instead of factor, the target size of the longest side (units ok)",
    "max_hole": "fill_holes: largest hole to close, in boundary edges (default 1000)",
    "all": "flip_normals: true flips every facet instead of harmonising",
    "step": "sections: distance between section planes (default 1/10 of the size)",
    "name": "label for the new object",
    "example": "mesh_edit action=cut ref=scan normal=z point=0,0,5mm ; mesh_edit action=compare ref=scan other=Part",
}


def _mesh_of(ref, what="ref"):
    import Mesh
    import MeshPart
    o = _obj(ref)
    if hasattr(o, "Mesh"):
        return o, o.Mesh.copy()
    sh = getattr(o, "Shape", None)
    if sh is None or sh.isNull() or not sh.Faces:
        _fail("%s %s is neither a mesh nor a solid" % (what, o.Label), "import one with mesh action=import")
    return o, MeshPart.meshFromShape(Shape=sh, LinearDeflection=0.05, AngularDeflection=0.3, Relative=False)


def _new_mesh(d, m, name, default):
    o = d.addObject("Mesh::Feature", "Mesh")
    o.Mesh = m
    _label(o, name, default)
    return o


@tool("mesh_edit", "STL/mesh editing: action=union|difference|intersection other=..., cut (plane, keep side), smooth, "
      "scale, fill_holes, flip_normals, split (shells), sections (outlines), compare (deviation to a solid)")
def mesh_edit(action, ref, other=None, point=None, normal="z", keep="below", iterations=3, factor=None, size=None,
              max_hole=1000, all=False, step=None, name=None):
    d = _doc()
    act = _choice(action, MESH_ACTIONS, "action")
    o, m = _mesh_of(ref)
    n0 = m.CountFacets
    if act in ("union", "difference", "intersection"):
        if not other:
            _fail("%s needs other=<mesh or solid>" % act, "e.g. mesh_edit action=%s ref=%s other=Part" % (act, o.Label))
        o2, m2 = _mesh_of(other, "other")
        r = {"union": m.unite, "difference": m.difference, "intersection": m.intersect}[act](m2)
        if r.CountFacets == 0:
            _fail("the %s is empty" % act, "the meshes may not overlap, or one is open: repair with mesh action=repair")
        no = _new_mesh(d, r, name, "%s %s %s" % (o.Label, act, o2.Label))
        _hide(o, o2)
        return {"id": no.Label, "facets": r.CountFacets, "summary": "%s of %s and %s: %d triangles, %s" % (
            act, o.Label, o2.Label, r.CountFacets, "watertight" if r.isSolid() else "open")}
    if not hasattr(o, "Mesh") and act not in ("sections", "compare"):
        _fail("%s is a solid, not a mesh" % o.Label, "convert first: mesh_edit works on Mesh objects (mesh action="
                                                     "import, or union with a solid)")
    bb = m.BoundBox
    if act == "cut":
        nv = _direction(normal, "normal")
        p = units.point(point) if point is not None else bb.Center
        k = _choice(keep, ("below", "above"), "keep")
        if k == "above":
            nv = -nv
        m.trimByPlane(p, nv)
        if m.CountFacets == 0:
            _fail("nothing is left on the %s side" % k, "move point= or flip keep=")
        o.Mesh = m
        b2 = m.BoundBox
        return {"id": o.Label, "facets": m.CountFacets, "summary": "cut %s by the plane through (%s) keeping %s: %d -> %d "
                "triangles, now %s x %s x %s (open cut; fill_holes closes it)" % (
                    o.Label, ", ".join(fl(x) for x in (p.x, p.y, p.z)), k, n0, m.CountFacets, fl(b2.XLength),
                    fl(b2.YLength), fl(b2.ZLength))}
    if act == "smooth":
        it = int(_num(iterations, "iterations", 1, 100, True))
        m.smooth(Method="Taubin", Iteration=it)
        o.Mesh = m
        return {"id": o.Label, "summary": "smoothed %s with %d passes (%d triangles)" % (o.Label, it, m.CountFacets)}
    if act == "scale":
        if (factor is None) == (size is None):
            _fail("give factor= or size=", "factor=0.5, factor=25.4, or size=100mm for the longest side")
        f = _num(factor, "factor", 1e-6, 1e6) if factor is not None else _len(size, "size") / max(
            bb.XLength, bb.YLength, bb.ZLength)
        mat = FreeCAD.Matrix()
        mat.scale(f, f, f)
        c = bb.Center
        m.translate(-c.x, -c.y, -c.z)
        m.transform(mat)
        m.translate(c.x, c.y, c.z)
        o.Mesh = m
        b2 = m.BoundBox
        return {"id": o.Label, "factor": f, "summary": "scaled %s x%.4g about its centre: %s x %s x %s" % (
            o.Label, f, fl(b2.XLength), fl(b2.YLength), fl(b2.ZLength))}
    if act == "fill_holes":
        was = m.isSolid()
        m.fillupHoles(int(_num(max_hole, "max_hole", 3, 1e7, True)), 1)
        o.Mesh = m
        return {"id": o.Label, "facets": m.CountFacets, "watertight": m.isSolid(),
                "summary": "filled holes in %s: %d -> %d triangles, %s -> %s" % (
                    o.Label, n0, m.CountFacets, "watertight" if was else "open",
                    "watertight" if m.isSolid() else "still open (raise max_hole)")}
    if act == "flip_normals":
        bad = m.countNonUniformOrientedFacets()
        if _flag(all, "all"):
            m.flipNormals()
            what = "flipped every facet"
        else:
            m.harmonizeNormals()
            if m.isSolid() and m.Volume < 0:
                m.flipNormals()
            what = "made %d wrongly-facing facets consistent and outward" % bad
        o.Mesh = m
        return {"id": o.Label, "summary": "%s: %s (volume %.2f cm3)" % (o.Label, what, abs(m.Volume) / 1000.0)}
    if act == "split":
        comps = m.getSeparateComponents()
        if len(comps) < 2:
            _fail("%s is one shell" % o.Label, "nothing to split")
        made = []
        g = d.addObject("App::DocumentObjectGroup", "Shells")
        _label(g, name, "%s shells" % o.Label)
        for i, c in enumerate(sorted(comps, key=lambda x: -x.CountFacets)):
            no = _new_mesh(d, c, None, "%s shell %d" % (o.Label, i + 1))
            g.addObject(no)
            made.append(no.Label)
        _hide(o)
        return {"id": g.Label, "shells": made[:30], "summary": "split %s into %d shells (largest %d triangles) in %s"
                % (o.Label, len(made), max(c.CountFacets for c in comps), g.Label)}
    if act == "sections":
        nv = _direction(normal, "normal")
        span = max(bb.XLength, bb.YLength, bb.ZLength)
        st = _len(step, "step") if step is not None else span / 10.0
        lo = min(p.dot(nv) for p in (Vector(bb.XMin, bb.YMin, bb.ZMin), Vector(bb.XMax, bb.YMax, bb.ZMax),
                                      Vector(bb.XMin, bb.YMax, bb.ZMin), Vector(bb.XMax, bb.YMin, bb.ZMax),
                                      Vector(bb.XMin, bb.YMin, bb.ZMax), Vector(bb.XMax, bb.YMax, bb.ZMin),
                                      Vector(bb.XMin, bb.YMax, bb.ZMax), Vector(bb.XMax, bb.YMin, bb.ZMin)))
        hi = lo + abs(nv.x) * bb.XLength + abs(nv.y) * bb.YLength + abs(nv.z) * bb.ZLength
        planes, t = [], lo + st / 2.0
        while t < hi and len(planes) < 400:
            planes.append((nv * t, nv))
            t += st
        secs = m.crossSections(planes, 1e-3)
        edges, rows = [], []
        for polys in secs:
            L = 0.0
            for poly in polys:
                if len(poly) >= 2:
                    w = Part.makePolygon(list(poly))
                    edges.append(w)
                    L += w.Length
            rows.append(round(L, 1))
        if not edges:
            _fail("no section crosses %s" % o.Label, "check normal= and step=")
        so = d.addObject("Part::Feature", "Sections")
        so.Shape = Part.makeCompound(edges)
        _label(so, name, "%s sections" % o.Label)
        return {"id": so.Label, "count": len(planes), "summary": "%d cross-sections of %s every %s along %s: %d "
                "outlines in %s" % (len(planes), o.Label, fl(st), normal, len(edges), so.Label)}
    if not other:
        _fail("compare needs other=<CAD solid>", "e.g. mesh_edit action=compare ref=scan other=Part")
    so = _solid(other, "other")
    pts = [Vector(p.x, p.y, p.z) for p in m.Points]
    stepn = max(1, len(pts) // 400)
    devs = []
    for p in pts[::stepn]:
        dist = so.Shape.distToShape(Part.Vertex(p))[0]
        devs.append(dist if not so.Shape.isInside(p, 1e-6, True) else -dist)
    a = [abs(x) for x in devs]
    mean = sum(a) / len(a)
    worst = max(range(len(devs)), key=lambda i: a[i])
    wp = pts[::stepn][worst]
    return {"id": o.Label, "max_mm": round(a[worst], 4), "mean_mm": round(mean, 4),
            "summary": "%s vs %s over %d sample points: mean deviation %s, max %s (%s the solid) at (%s); %d%% "
                       "within 0.1 mm" % (o.Label, so.Label, len(devs), fl(mean) if mean >= 0.1 else "%.3f mm" % mean,
                                          fl(a[worst]) if a[worst] >= 0.1 else "%.3f mm" % a[worst],
                                          "inside" if devs[worst] < 0 else "outside",
                                          ", ".join(fl(x) for x in (wp.x, wp.y, wp.z)),
                                          100 * sum(1 for x in a if x <= 0.1) // len(a))}


# ================================================================================================ FEM studies
_THERM = {  # conductivity W/m/K, specific heat J/kg/K, expansion 1/K
    "steel": (50, 490, 12e-6), "stainless": (16, 500, 17e-6), "aluminium": (205, 900, 23e-6),
    "aluminum": (205, 900, 23e-6), "titanium": (7, 520, 8.6e-6), "brass": (110, 380, 19e-6),
    "copper": (390, 385, 17e-6), "cast_iron": (52, 460, 11e-6), "abs": (0.17, 1400, 90e-6), "pla": (0.13, 1800, 68e-6),
    "nylon": (0.25, 1700, 80e-6), "wood": (0.12, 1700, 5e-6), "concrete": (1.7, 880, 10e-6)}
STUDIES = ("modal", "thermal", "buckling", "thermomech", "static")

DOCS["fem_study"] = {
    "part": "solid part to analyse",
    "study": "modal (natural frequencies, e.g. frame vibration), thermal (steady heat: heat sinks, enclosures), "
             "buckling (critical load factor), thermomech (heat + stress from expansion), static (stress, with the "
             "extra loads below)",
    "fixed": "faces held still: top, bottom, left, right, front, back or FaceN (comma list)",
    "load": "faces the force/pressure acts on",
    "force": "total force on the load faces, e.g. 1kN (buckling uses it as the reference load)",
    "direction": "force direction: down, up, x, -y, '0,0,-1' (default down)",
    "pressure": "pressure on the load faces, e.g. 2MPa",
    "self_weight": "true: add the part's own weight (gravity -z)",
    "bearing": "round faces carrying a bearing load (the force/direction above acts as a shaft load there)",
    "rpm": "centrifugal load: spin speed in rev/min about axis= through the part centre",
    "axis": "spin axis for rpm: z (default), x, y",
    "temperature": "fixed temperatures 'faces:value', e.g. 'bottom:80C' or 'Face3:350K; top:20C'",
    "heat_flux": "heat flowing in 'faces:W/m2', e.g. 'bottom:5000'",
    "convection": "faces cooled by air 'faces:h' with h in W/m2K (default 10 = still air), e.g. 'top,left:15'",
    "ambient": "air / start temperature (default 20C)",
    "modes": "modal: how many natural frequencies (default 6)",
    "material": ", ".join(sorted(_MATS)),
    "mesh_size": "max element size (default about a third of the thinnest size)",
    "refine": "local mesh refinement 'faces:size', e.g. 'Face5:0.5mm; top:1mm'",
    "name": "analysis label",
    "example": "fem_study part=Bracket study=modal fixed=left modes=6 ; fem_study part=Sink study=thermal "
               "heat_flux=bottom:20000 convection=top:15 material=aluminium",
}


def _temp(v):
    s = str(v).strip().lower().replace(" ", "")
    m = re.match(r"^(-?\d+(?:\.\d*)?)(c|k|f|degc)?$", s)
    if not m:
        _fail("cannot read temperature %r" % v, "e.g. 80C, 350K or 176F")
    x = float(m.group(1))
    u = m.group(2) or "c"
    return x if u == "k" else (x + 273.15 if u in ("c", "degc") else (x - 32) * 5 / 9.0 + 273.15)


def _pairs(spec, what):
    """'faces:value; faces:value' -> [(faces spec, value text)]."""
    out = []
    for part in [x for x in re.split(r"[;|]", str(spec)) if x.strip()]:
        if ":" not in part:
            _fail("%s needs 'faces:value', got %r" % (what, part), "e.g. %s='bottom:80C'" % what)
        f, v = part.rsplit(":", 1)
        out.append((f.strip(), v.strip()))
    return out


def _dat_values(work, header):
    vals = []
    for fn in os.listdir(work):
        if fn.endswith(".dat"):
            txt = open(os.path.join(work, fn), errors="replace").read()
            i = txt.find(header)
            if i >= 0:
                for ln in txt[i:].splitlines()[1:]:
                    nums = re.findall(r"-?\d+\.\d*(?:[eE][-+]?\d+)?", ln)
                    if len(nums) >= 1 and re.match(r"^\s*\d+\s", ln):
                        vals.append(float(nums[0]))
                    elif vals and not ln.strip():
                        break
    return vals


@tool("fem_study", "FEM beyond plain static (CalculiX): study=modal (natural frequencies) | thermal (heat flux, "
      "convection, fixed temperatures) | buckling (load factor) | thermomech | static with self_weight, bearing, "
      "rpm (centrifugal); local mesh refinement")
def fem_study(part, study="modal", fixed=None, load=None, force=None, direction="down", pressure=None,
              self_weight=False, bearing=None, rpm=None, axis="z", temperature=None, heat_flux=None,
              convection=None, ambient="20C", modes=6, material="steel", mesh_size=None, refine=None, name=None):
    import ObjectsFem
    from femtools import ccxtools
    from femmesh import gmshtools
    from .mfg import _bin
    d = _doc()
    o = _solid(part)
    st = _choice(study, STUDIES, "study")
    mk = _choice(material, sorted(_MATS), "material")
    E, nu, rho, fy = _MATS[mk]
    kth, cp, alpha = _THERM.get(mk, (50, 500, 12e-6))
    mech = st in ("modal", "buckling", "thermomech", "static")
    therm = st in ("thermal", "thermomech")
    sw = _flag(self_weight, "self_weight")
    if mech and st != "modal" and not fixed:
        _fail("a %s study needs fixed= faces" % st, "e.g. fixed=left")
    if st == "buckling" and force is None and pressure is None:
        _fail("buckling needs a reference load", "give load=top force=1kN direction=down")
    if st in ("static", "thermomech") and not any([force, pressure, sw, bearing, rpm, temperature, heat_flux]):
        _fail("no load given", "add force/pressure on load=, self_weight=true, bearing=, rpm= or temperatures")
    if therm and not (temperature or heat_flux):
        _fail("a thermal study needs a heat source or fixed temperature", "e.g. heat_flux=bottom:5000 or "
                                                                          "temperature=bottom:80C")
    if (force is not None or pressure is not None) and not (load or bearing):
        _fail("force/pressure needs load= faces (or bearing=)", "e.g. load=right force=1kN")
    ccx, gmsh = _bin("ccx"), _bin("gmsh")
    if not ccx or not gmsh:
        _fail("CalculiX or Gmsh not found", "install them (brew install calculix gmsh) or put them on PATH")
    T0 = _temp(ambient)
    old_path = os.environ.get("PATH", "")
    os.environ["PATH"] = os.pathsep.join([os.path.dirname(ccx), os.path.dirname(gmsh), old_path])
    loads = []
    try:
        an = ObjectsFem.makeAnalysis(d, "Analysis")
        _label(an, name, "%s %s" % (st.capitalize(), o.Label))
        sol = ObjectsFem.makeSolverCalculiXCcxTools(d, "CalculiX")
        sol.WorkingDir = tempfile.mkdtemp(prefix="aibridge_fem_")
        sol.AnalysisType = {"modal": "frequency", "thermal": "thermomech", "thermomech": "thermomech",
                            "buckling": "buckling", "static": "static"}[st]
        if st == "modal":
            sol.EigenmodesCount = int(_num(modes, "modes", 1, 50, True))
        if therm:
            sol.ThermoMechType = "pure heat transfer" if st == "thermal" else "uncoupled"
            sol.ThermoMechSteadyState = True
        an.addObject(sol)
        m = ObjectsFem.makeMaterialSolid(d, "Material")
        mm = m.Material
        mm.update({"Name": mk, "YoungsModulus": "%g MPa" % E, "PoissonRatio": str(nu), "Density": "%g kg/m^3" % rho,
                   "ThermalConductivity": "%g W/m/K" % kth, "SpecificHeat": "%g J/kg/K" % cp,
                   "ThermalExpansionCoefficient": "%g mm/mm/K" % alpha})
        m.Material = mm
        an.addObject(m)

        def add(c):
            an.addObject(c)
            return c
        if fixed:
            fx = ObjectsFem.makeConstraintFixed(d, "Fixed")
            fx.References = [(o, f) for f in _faces(o, fixed, "fixed")]
            add(fx)
            loads.append("fixed %s" % fixed)
        if force is not None or pressure is not None:
            tgt = _faces(o, bearing if bearing else load, "bearing" if bearing else "load")
            if force is not None:
                F = _force(force)
                dv = _direction(direction)
                helper = d.addObject("Part::Feature", "LoadDirection")
                helper.Shape = Part.makeLine(Vector(), dv * 10)
                helper.Label = "load direction"
                _hide(helper)
                if bearing:
                    ld = ObjectsFem.makeConstraintBearing(d, "Bearing")
                    ld.References = [(o, f) for f in tgt]
                    ld.Force = abs(F)
                    if "Direction" in ld.PropertiesList:
                        ld.Direction = (helper, ["Edge1"])
                    loads.append("bearing %g N on %s" % (abs(F), bearing))
                else:
                    ld = ObjectsFem.makeConstraintForce(d, "Force")
                    ld.References = [(o, f) for f in tgt]
                    ld.Force = "%g N" % abs(F)
                    ld.Direction = (helper, ["Edge1"])
                    ld.Reversed = F < 0
                    loads.append("%g N %s on %s" % (abs(F), direction, load))
            else:
                P = _pressure(pressure)
                ld = ObjectsFem.makeConstraintPressure(d, "Pressure")
                ld.References = [(o, f) for f in tgt]
                ld.Pressure = "%g MPa" % abs(P)
                loads.append("%g MPa on %s" % (P, load))
            add(ld)
        if sw:
            add(ObjectsFem.makeConstraintSelfWeight(d, "SelfWeight"))
            loads.append("self weight")
        if rpm is not None:
            w = _num(rpm, "rpm", 1, 1e6)
            av = _direction(axis, "axis")
            c = o.Shape.BoundBox.Center
            ax = d.addObject("Part::Feature", "SpinAxis")
            ax.Shape = Part.makeLine(c - av * 10, c + av * 10)
            ax.Label = "spin axis"
            _hide(ax)
            cf = ObjectsFem.makeConstraintCentrif(d, "Centrif")
            cf.References = [(o, "Solid1")]
            cf.RotationFrequency = "%g 1/s" % (w / 60.0)
            cf.RotationAxis = [(ax, "Edge1")]
            add(cf)
            loads.append("%g rpm about %s" % (w, axis))
        if therm or temperature:
            it = ObjectsFem.makeConstraintInitialTemperature(d, "InitialTemperature")
            it.initialTemperature = T0
            add(it)
        for spec, val in (_pairs(temperature, "temperature") if temperature else []):
            tc = ObjectsFem.makeConstraintTemperature(d, "Temperature")
            tc.References = [(o, f) for f in _faces(o, spec, "temperature")]
            tc.Temperature = _temp(val)
            add(tc)
            loads.append("%s at %s" % (spec, val))
        for spec, val in (_pairs(heat_flux, "heat_flux") if heat_flux else []):
            hf = ObjectsFem.makeConstraintHeatflux(d, "HeatFlux")
            hf.References = [(o, f) for f in _faces(o, spec, "heat_flux")]
            hf.ConstraintType = "DFlux"
            hf.DFlux = "%g W/m^2" % _num(val.lower().replace("w/m2", ""), "heat_flux", -1e9, 1e9)
            add(hf)
            loads.append("%s W/m2 into %s" % (val, spec))
        for spec, val in (_pairs(convection, "convection") if convection else []):
            cv = ObjectsFem.makeConstraintHeatflux(d, "Convection")
            cv.References = [(o, f) for f in _faces(o, spec, "convection")]
            cv.ConstraintType = "Convection"
            cv.AmbientTemp = T0
            cv.FilmCoef = "%g W/m^2/K" % _num(val.lower().replace("w/m2k", "") or 10, "convection", 0.01, 1e6)
            add(cv)
            loads.append("convection h=%s on %s" % (val, spec))
        bbx = o.Shape.BoundBox
        thin = min(bbx.XLength, bbx.YLength, bbx.ZLength)
        hmax = _len(mesh_size, "mesh_size") if mesh_size else max(min(thin / 3.0, max(
            bbx.XLength, bbx.YLength, bbx.ZLength) / 12.0), 0.2)
        mesh = ObjectsFem.makeMeshGmsh(d, "Mesh")
        mesh.Shape = o
        mesh.CharacteristicLengthMax = "%g mm" % hmax
        an.addObject(mesh)
        for spec, val in (_pairs(refine, "refine") if refine else []):
            mr = ObjectsFem.makeMeshRegion(d, mesh, _len(val, "refine size"), "MeshRegion")
            mr.References = [(o, f) for f in _faces(o, spec, "refine")]
        d.recompute()
        err = gmshtools.GmshTools(mesh).create_mesh()
        nodes = mesh.FemMesh.NodeCount if mesh.FemMesh else 0
        if err or nodes == 0:
            _fail("meshing failed: %s" % (err or "no nodes"), "try a larger mesh_size or simplify the part")
        if nodes > 400000:
            _fail("mesh has %d nodes, too many to solve here" % nodes, "give a larger mesh_size")
        fea = ccxtools.FemToolsCcx(an, sol)
        fea.update_objects()
        fea.setup_working_dir(sol.WorkingDir)
        fea.setup_ccx(ccx)
        msg = fea.check_prerequisites()
        if msg:
            _fail("CalculiX cannot start: %s" % msg.strip(), "check the faces, loads and material")
        fea.purge_results()
        fea.write_inp_file()
        fea.ccx_run()
        fea.load_results()
    finally:
        os.environ["PATH"] = old_path
    res = [r for r in an.Group if r.isDerivedFrom("Fem::FemResultObject")]
    out = {"id": an.Label, "nodes": nodes, "workdir": sol.WorkingDir, "study": st}
    what = "; ".join(loads)
    if st == "modal":
        fr = sorted((r.EigenmodeFrequency, r.Eigenmode) for r in res if getattr(r, "Eigenmode", 0) > 0)
        if not fr:
            _fail("CalculiX gave no frequencies", "see %s" % sol.WorkingDir)
        for r in res:
            r.Label = "%s mode %d" % (an.Label, r.Eigenmode)
        out["frequencies_hz"] = [round(f, 2) for f, _m in fr]
        out["summary"] = "%s, %s (%s): natural frequencies %s Hz (%d nodes, element %s)" % (
            o.Label, mk, what or "free-free", ", ".join("%.1f" % f for f, _m in fr), nodes, fl(hmax))
        return out
    if st == "buckling":
        bf = _dat_values(sol.WorkingDir, "B U C K L I N G   F A C T O R")
        if not bf:
            _fail("CalculiX gave no buckling factor", "see %s" % sol.WorkingDir)
        out["buckling_factors"] = [round(x, 3) for x in bf]
        out["summary"] = "%s, %s, %s: first buckling factor %.2f -> it buckles at about %.2f x the given load%s" % (
            o.Label, mk, what, bf[0], bf[0], " (SAFE margin)" if bf[0] > 3 else " (low margin: stiffen it)")
        return out
    if not res:
        _fail("CalculiX gave no result", "the part may not be held or heated; see %s" % sol.WorkingDir)
    r = res[0]
    r.Label = "%s results" % an.Label
    bits = []
    if therm and r.Temperature:
        tmin, tmax = min(r.Temperature) - 273.15, max(r.Temperature) - 273.15
        out.update({"t_min_c": round(tmin, 2), "t_max_c": round(tmax, 2)})
        bits.append("temperature %.1f to %.1f C" % (tmin, tmax))
    if st != "thermal" and r.vonMises:
        vm, dmax = max(r.vonMises), max(r.DisplacementLengths)
        sf = fy / vm if vm > 1e-12 else float("inf")
        out.update({"max_von_mises_mpa": round(vm, 3), "max_displacement_mm": round(dmax, 5),
                    "safety_factor": round(sf, 2)})
        bits.append("max von Mises %.1f MPa, max displacement %s, safety factor %.2f vs yield %g MPa" % (
            vm, fl(dmax) if dmax >= 0.1 else "%.4f mm" % dmax, sf, fy))
    out["summary"] = "%s %s, %s (%s): %s (%d nodes); see fem_results for values at points, lines, pictures" % (
        st, o.Label, mk, what, "; ".join(bits) or "no values", nodes)
    return out


# ================================================================================================ FEM results
FIELDS = {"von_mises": ("vonMises", "MPa"), "displacement": ("DisplacementLengths", "mm"),
          "temperature": ("Temperature", "C"), "max_shear": ("MaxShear", "MPa"),
          "principal_max": ("PrincipalMax", "MPa"), "principal_min": ("PrincipalMin", "MPa")}
QUERIES = ("max", "point", "line", "contour", "clip", "report")

DOCS["fem_results"] = {
    "result": "analysis or result label (default the newest result in the model)",
    "query": "max (peak value and where), point (value at a point), line (values along a line + plot), contour "
             "(colour picture PNG), clip (peak/mean inside a box or one side of a plane), report (text file)",
    "field": ", ".join(FIELDS) + " (default von_mises; temperature for thermal results)",
    "mode": "modal results: mode number (1 = lowest frequency)",
    "point": "point: 'x,y,z' (units ok); clip: a point on the plane",
    "start": "line: start point 'x,y,z'",
    "end": "line: end point 'x,y,z'",
    "samples": "line: number of points (default 20)",
    "box": "clip: two corners 'x1,y1,z1; x2,y2,z2'",
    "keep": "clip with point: which side: above, below, north, south, east, west",
    "view": "contour: iso, top, front, right ...",
    "path": "output file (PNG for contour/line, .txt for report, .csv for line values)",
    "example": "fem_results query=max ; fem_results query=line start=0,10,5 end=100,10,5 ; fem_results "
               "query=contour view=iso",
}


def _result(ref, mode):
    d = _doc()
    rs = [o for o in d.Objects if o.isDerivedFrom("Fem::FemResultObject")]
    if ref:
        o = _obj(ref)
        if o.isDerivedFrom("Fem::FemResultObject"):
            rs = [o]
        else:
            rs = [r for r in o.Group if r.isDerivedFrom("Fem::FemResultObject")] if hasattr(o, "Group") else []
    if not rs:
        _fail("no FEM results%s" % (" in %s" % ref if ref else ""), "run fem_static or fem_study first")
    modal = [r for r in rs if getattr(r, "Eigenmode", 0) > 0]
    if modal:
        n = int(_num(mode, "mode", 1, 100, True)) if mode is not None else 1
        hit = [r for r in modal if r.Eigenmode == n]
        if not hit:
            _fail("no mode %d" % n, "modes: %s" % ", ".join(str(r.Eigenmode) for r in modal))
        return hit[0]
    return rs[-1]


def _field(r, field):
    f = field
    if f is None:
        f = "von_mises" if r.vonMises else ("temperature" if getattr(r, "Temperature", None) else "displacement")
    f = _choice(f, list(FIELDS), "field")
    attr, unit = FIELDS[f]
    vals = list(getattr(r, attr, []) or [])
    if not vals:
        _fail("%s has no %s values" % (r.Label, f), "fields here: " + ", ".join(
            k for k, (a, _u) in FIELDS.items() if getattr(r, a, None)))
    if f == "temperature":
        vals = [v - 273.15 for v in vals]
    nodes = r.Mesh.FemMesh.Nodes
    ids = list(r.NodeNumbers)
    pts = [nodes[i] for i in ids]
    return f, unit, pts, vals


def _nearest(pts, vals, p):
    import numpy as np
    a = np.array([[q.x, q.y, q.z] for q in pts])
    dd = np.linalg.norm(a - np.array([p.x, p.y, p.z]), axis=1)
    i = int(dd.argmin())
    return vals[i], float(dd[i]), pts[i]


@tool("fem_results", "Read FEM results: query=max | point (value at x,y,z) | line (values along start-end, CSV + "
      "plot) | contour (colour picture PNG) | clip (inside a box / one side of a plane) | report (text); "
      "field=von_mises|displacement|temperature|...", mutates=False)
def fem_results(result=None, query="max", field=None, mode=None, point=None, start=None, end=None, samples=20,
                box=None, keep="above", view="iso", path=None):
    q = _choice(query, QUERIES, "query")
    r = _result(result, mode)
    f, unit, pts, vals = _field(r, field)
    out = {"id": r.Label, "field": f}
    mtxt = " (mode %d, %.1f Hz)" % (r.Eigenmode, r.EigenmodeFrequency) if getattr(r, "Eigenmode", 0) > 0 else ""

    def fmt(v):
        return "%.4g %s" % (v, unit)
    if q == "max":
        i = max(range(len(vals)), key=lambda k: vals[k])
        j = min(range(len(vals)), key=lambda k: vals[k])
        p, pm = pts[i], pts[j]
        out.update({"max": vals[i], "min": vals[j]})
        out["summary"] = "%s%s %s: max %s at (%s), min %s at (%s) over %d nodes" % (
            r.Label, mtxt, f, fmt(vals[i]), ", ".join(fl(x) for x in (p.x, p.y, p.z)), fmt(vals[j]),
            ", ".join(fl(x) for x in (pm.x, pm.y, pm.z)), len(vals))
        return out
    if q == "point":
        if point is None:
            _fail("point needs point='x,y,z'", "e.g. point=50mm,10mm,5mm")
        p = units.point(point)
        v, dist, n = _nearest(pts, vals, p)
        bb = r.Mesh.FemMesh.BoundBox
        if dist > bb.DiagonalLength * 0.05:
            _fail("(%s) is %s away from the part" % (", ".join(fl(x) for x in (p.x, p.y, p.z)), fl(dist)),
                  "give a point on or in the part; it spans %s .. %s" % (
                      ", ".join(fl(x) for x in (bb.XMin, bb.YMin, bb.ZMin)),
                      ", ".join(fl(x) for x in (bb.XMax, bb.YMax, bb.ZMax))))
        out["value"] = v
        out["summary"] = "%s%s %s at (%s): %s (nearest node %s away)" % (
            r.Label, mtxt, f, ", ".join(fl(x) for x in (p.x, p.y, p.z)), fmt(v), fl(dist))
        return out
    if q == "line":
        if start is None or end is None:
            _fail("line needs start= and end=", "e.g. start=0,10,5 end=100,10,5")
        a, b = units.point(start), units.point(end)
        n = int(_num(samples, "samples", 2, 500, True))
        rows = []
        for k in range(n):
            p = a + (b - a) * (k / float(n - 1))
            v, dist, _q = _nearest(pts, vals, p)
            rows.append(((p - a).Length, v, dist))
        csvp = _out(path if path and str(path).lower().endswith(".csv") else None, "%s %s line" % (r.Label, f),
                    ".csv")
        with open(csvp, "w", newline="") as fh:
            wr = csv.writer(fh)
            wr.writerow(["distance_mm", "%s_%s" % (f, unit), "nearest_node_mm"])
            for row in rows:
                wr.writerow(["%.3f" % row[0], "%.6g" % row[1], "%.3f" % row[2]])
        png = _out(path if path and str(path).lower().endswith(".png") else None, "%s %s line" % (r.Label, f), ".png")
        try:
            import matplotlib
            matplotlib.use("Agg")
            import matplotlib.pyplot as plt
            fig, ax = plt.subplots(figsize=(6, 3.2), dpi=110)
            ax.plot([x[0] for x in rows], [x[1] for x in rows], "-o", ms=3)
            ax.set_xlabel("distance along the line (mm)")
            ax.set_ylabel("%s (%s)" % (f.replace("_", " "), unit))
            ax.grid(alpha=0.3)
            fig.tight_layout()
            fig.savefig(png)
            plt.close(fig)
        except Exception:
            png = None
        vs = [x[1] for x in rows]
        out.update({"csv": csvp, "plot": png, "values": [round(v, 6) for v in vs]})
        out["summary"] = "%s%s %s along %s: %s .. %s (max %s at %s along) -> %s%s" % (
            r.Label, mtxt, f, fl((b - a).Length), fmt(vs[0]), fmt(vs[-1]), fmt(max(vs)),
            fl(rows[vs.index(max(vs))][0]), csvp, (" and plot " + png) if png else "")
        return out
    if q == "clip":
        if box is not None:
            c = _points(box)
            lo = Vector(min(c[0].x, c[1].x), min(c[0].y, c[1].y), min(c[0].z, c[1].z))
            hi = Vector(max(c[0].x, c[1].x), max(c[0].y, c[1].y), max(c[0].z, c[1].z))
            sel = [v for p, v in zip(pts, vals) if lo.x <= p.x <= hi.x and lo.y <= p.y <= hi.y and lo.z <= p.z <= hi.z]
            where = "inside the box"
        elif point is not None:
            p0 = units.point(point)
            nv = _direction({"above": "up", "below": "down", "north": "+y", "south": "-y", "east": "+x",
                             "west": "-x"}.get(str(keep).lower(), keep), "keep")
            sel = [v for p, v in zip(pts, vals) if (p - p0).dot(nv) >= 0]
            where = "on the %s side of (%s)" % (keep, ", ".join(fl(x) for x in (p0.x, p0.y, p0.z)))
        else:
            _fail("clip needs box= or point= + keep=", "e.g. box='0,0,0; 50mm,20mm,10mm'")
        if not sel:
            _fail("no result nodes %s" % where, "widen the box / move the plane")
        out.update({"max": max(sel), "mean": sum(sel) / len(sel), "nodes": len(sel)})
        out["summary"] = "%s%s %s %s: max %s, mean %s, min %s over %d nodes" % (
            r.Label, mtxt, f, where, fmt(max(sel)), fmt(sum(sel) / len(sel)), fmt(min(sel)), len(sel))
        return out
    if q == "contour":
        png = _out(path, "%s %s contour" % (r.Label, f), ".png")
        _contour(r, pts, vals, f, unit, view, png, mtxt)
        out["path"] = png
        out["summary"] = "%s%s %s contour picture (%s view, %s .. %s) -> %s" % (
            r.Label, mtxt, f, view, fmt(min(vals)), fmt(max(vals)), png)
        return out
    txt = _out(path, "%s report" % r.Label, ".txt")
    lines = ["FEM report: %s%s" % (r.Label, mtxt), "nodes: %d" % len(pts)]
    for k, (attr, u) in FIELDS.items():
        vv = list(getattr(r, attr, []) or [])
        if vv:
            if k == "temperature":
                vv = [v - 273.15 for v in vv]
            i = max(range(len(vv)), key=lambda x: vv[x])
            p = r.Mesh.FemMesh.Nodes[list(r.NodeNumbers)[i]]
            lines.append("%-14s max %.5g %s at (%.2f, %.2f, %.2f) mm, min %.5g %s" % (k, vv[i], u, p.x, p.y, p.z,
                                                                                    min(vv), u))
    an = [x for x in r.InList if x.isDerivedFrom("Fem::FemAnalysis")]
    if an and r.vonMises:
        mats = [m for m in an[0].Group if hasattr(m, "Material")]
        name_ = (mats[0].Material.get("Name", "") if mats else "").lower()
        if name_ in _MATS:
            fy = _MATS[name_][3]
            lines.append("material %s, yield %g MPa, safety factor %.2f" % (name_, fy, fy / max(r.vonMises)))
        for x in an[0].Group:
            if getattr(x, "Eigenmode", 0) > 0:
                lines.append("mode %d: %.3f Hz" % (x.Eigenmode, x.EigenmodeFrequency))
    with open(txt, "w") as fh:
        fh.write("\n".join(lines) + "\n")
    out.update({"path": txt, "lines": len(lines)})
    out["summary"] = "report for %s written to %s: %s" % (r.Label, txt, "; ".join(lines[2:5]))
    return out


def _contour(r, pts, vals, f, unit, view, png, mtxt):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.collections import PolyCollection
    from . import render as R
    fm = r.Mesh.FemMesh
    nid = {n: i for i, n in enumerate(r.NodeNumbers)}
    count = {}
    for e in fm.Volumes:     # outer faces of the tetrahedra: the ones only one element uses
        c = fm.getElementNodes(e)[:4]
        for tri in ((c[0], c[1], c[2]), (c[0], c[1], c[3]), (c[0], c[2], c[3]), (c[1], c[2], c[3])):
            k = tuple(sorted(tri))
            count[k] = (count[k][0] + 1, tri) if k in count else (1, tri)
    tris = [[nid[n] for n in tri] for n_, tri in count.values() if n_ == 1 and all(n in nid for n in tri)]
    if not tris:
        _fail("no surface triangles in the result mesh", "use query=max/point/line instead")
    dv = Vector(*R.VIEW_DIRS.get(str(view).lower(), R.VIEW_DIRS["iso"])).normalize()
    fw = -dv
    rt = fw.cross(Vector(0, 0, 1))
    rt = rt.normalize() if rt.Length > 1e-9 else Vector(1, 0, 0)
    up = rt.cross(fw)
    P = [(p.dot(rt), p.dot(up), p.dot(fw)) for p in pts]
    tris.sort(key=lambda t: -sum(P[i][2] for i in t))      # far first: nearer faces paint over them
    polys = [[(P[i][0], P[i][1]) for i in t] for t in tris]
    cv = [sum(vals[i] for i in t) / 3.0 for t in tris]
    fig, ax = plt.subplots(figsize=(7, 5), dpi=110)
    pc = PolyCollection(polys, array=cv, cmap="jet", edgecolors="none")
    ax.add_collection(pc)
    ax.autoscale_view()
    ax.set_aspect("equal")
    ax.axis("off")
    fig.colorbar(pc, ax=ax, label="%s (%s)" % (f.replace("_", " "), unit))
    ax.set_title("%s%s - %s" % (r.Label, mtxt, f.replace("_", " ")))
    fig.tight_layout()
    fig.savefig(png)
    plt.close(fig)


# ================================================================================================ CAM
_BITS = {"endmill": "endmill.fcstd", "ballend": "ballend.fcstd", "bullnose": "bullnose.fcstd", "drill": "drill.fcstd",
         "vbit": "v-bit.fcstd", "chamfer": "chamfer.fcstd", "threadmill": "thread-mill.fcstd", "tap": "tap.fcstd",
         "reamer": "reamer.fcstd", "dovetail": "dovetail.fcstd", "slittingsaw": "slittingsaw.fcstd",
         "radius": "radius.fcstd"}
CAM_OPS = {"drilling": ("Path.Op.Drilling", "drill"), "adaptive": ("Path.Op.Adaptive", "endmill"),
           "facing": ("Path.Op.MillFace", "endmill"), "engrave": ("Path.Op.Engrave", "vbit"),
           "vcarve": ("Path.Op.Vcarve", "vbit"), "surface": ("Path.Op.Surface", "ballend"),
           "helix": ("Path.Op.Helix", "endmill"), "slot": ("Path.Op.Slot", "endmill"),
           "thread_milling": ("Path.Op.ThreadMilling", "threadmill"), "tapping": ("Path.Op.Tapping", "tap")}
_HOLE_OPS = ("drilling", "helix", "thread_milling", "tapping")
_FONT = ["/System/Library/Fonts/Supplemental/Arial.ttf", "/Library/Fonts/Arial.ttf",
         "/System/Library/Fonts/Supplemental/Verdana.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"]


def _job(ref, part=None):
    d = _doc()
    jobs = [o for o in d.Objects if getattr(o, "Proxy", None) is not None and type(o.Proxy).__name__ == "ObjectJob"]
    if ref:
        j = _obj(ref)
        if j not in jobs:
            _fail("%s is not a CAM job" % j.Label, "jobs: " + (", ".join(x.Label for x in jobs) or "none"))
        return j
    if part is not None:
        mine = [j for j in jobs if any(getattr(m, "Objects", [None])[0] is part or getattr(m, "Label", "") ==
                                       part.Label or part.Label in m.Label for m in j.Model.Group)]
        if mine:
            return mine[-1]
        import Path.Main.Job as PathJob
        j = PathJob.Create("Job", [part], None)
        j.Label = "CAM %s" % part.Label
        d.recompute()
        return j
    if len(jobs) == 1:
        return jobs[0]
    _fail("%s CAM jobs" % ("no" if not jobs else len(jobs)), "give job=<label> or part=<solid>" + (
        ": " + ", ".join(x.Label for x in jobs) if jobs else ""))


def _new_tc(job, kind, dia, feed=None, spindle=None, number=None, extra=None):
    """Tool bit + tool controller in the job; returns the controller."""
    from Path.Tool.toolbit import ToolBit
    import Path.Tool.Controller as TC
    d = job.Document
    tb = ToolBit.from_shape_id(_BITS[kind])
    t = tb.attach_to_doc(d)
    t.Diameter = dia
    for k, v in (extra or {}).items():
        if k in t.PropertiesList:
            setattr(t, k, v)
    t.Label = "%g mm %s" % (dia, kind)
    _hide(t)
    n = number or (max([c.ToolNumber for c in job.Tools.Group] or [0]) + 1)
    c = TC.Create("TC: %g mm %s" % (dia, kind), tool=t, toolNumber=n)
    fd = feed if feed is not None else 600.0
    c.HorizFeed = "%g mm/min" % fd
    c.VertFeed = "%g mm/min" % (fd / 3.0)
    c.SpindleSpeed = spindle if spindle is not None else 12000
    job.Proxy.addToolController(c)
    return c


def _tool_kind(tc):
    sid = str(getattr(tc.Tool, "ShapeID", "") or getattr(tc.Tool, "ShapeType", "")).lower()
    for k, v in _BITS.items():
        if v.split(".")[0].replace("-", "") in sid.replace("-", "").replace(".fcstd", ""):
            return k
    return "endmill"


def _post(job, post, path):
    from Path.Post.Processor import PostProcessorFactory
    ps = {"grbl": "refactored_grbl", "linuxcnc": "refactored_linuxcnc"}.get(str(post).strip().lower())
    if not ps:
        _fail("unknown post %r" % post, "use grbl or linuxcnc")
    job.PostProcessorArgs = "--no-show-editor"
    out = PostProcessorFactory.get_post_processor(job, ps).export()
    text = "\n".join(x[1] for x in out if x and x[1]) if out else ""
    if not text.strip():
        _fail("the post processor wrote no G-code", "try post=linuxcnc")
    with open(path, "w") as fh:
        fh.write(text)
    return len([ln for ln in text.splitlines() if ln.strip() and not ln.startswith("(")])


def _cuts(op):
    return [c for c in (op.Path.Commands if op.Path else []) if c.Name in ("G1", "G01", "G2", "G02", "G3", "G03",
                                                                           "G81", "G82", "G83", "G84", "G73")]


DOCS["cam_op"] = {
    "operation": ", ".join(CAM_OPS) + " (drilling/helix/thread_milling/tapping find the round holes; adaptive "
                 "clears pocket floors; facing skims the top; engrave/vcarve cut text= into the top; surface is 3D "
                 "finishing; slot cuts along a straight edge)",
    "part": "solid to machine (a CAM job is made for it if it has none)",
    "job": "existing CAM job label (from cam_job / cam_tools) instead of part",
    "tool_diameter": "cutter diameter (default: hole size for hole ops, 6mm, 60deg 6mm V-bit, 3mm ball)",
    "faces": "faces to machine (FaceN list); default chosen by the operation",
    "text": "engrave/vcarve: the text to cut",
    "size": "engrave/vcarve: text height (default 10mm)",
    "at": "engrave/vcarve: text start 'x,y' on the top (default near the part's corner)",
    "depth": "engrave/vcarve/slot depth below the top (default 1mm engrave, 3mm slot)",
    "stepdown": "depth per pass (default from the job)",
    "thread": "thread_milling/tapping: thread like M6 (pitch from the ISO table) or pitch= for others",
    "pitch": "thread pitch (default ISO coarse for M sizes)",
    "feed": "cutting feed mm/min (default 600; drilling 200)",
    "spindle": "spindle rpm (default 12000)",
    "post": "grbl (default) or linuxcnc for the G-code",
    "gcode": "write the whole job's G-code here (default next to the model / temp folder)",
    "name": "operation label",
    "example": "cam_op part=Plate operation=drilling ; cam_op part=Sign operation=vcarve text='EXIT' size=40mm ; "
               "cam_op job='CAM Plate' operation=adaptive tool_diameter=4mm",
}
_ISO_PITCH = {2: 0.4, 2.5: 0.45, 3: 0.5, 4: 0.7, 5: 0.8, 6: 1.0, 8: 1.25, 10: 1.5, 12: 1.75, 16: 2.0, 20: 2.5}


@tool("cam_op", "More CAM operations on a part's job: drilling, adaptive (clearing), facing, engrave / vcarve "
      "(text), surface (3D), helix, slot, thread_milling, tapping; makes the right tool bit, writes the job's G-code")
def cam_op(operation, part=None, job=None, tool_diameter=None, faces=None, text=None, size="10mm", at=None,
           depth=None, stepdown=None, thread=None, pitch=None, feed=None, spindle=12000, post="grbl", gcode=None,
           name=None):
    from PathScripts import PathUtils
    d = _doc()
    op = _choice(operation, list(CAM_OPS), "operation")
    if part is None and job is None:
        _fail("give part=<solid> or job=<CAM job>", "e.g. cam_op part=Plate operation=%s" % op)
    o = _solid(part) if part is not None else None
    j = _job(job, o)
    model = j.Model.Group[0]
    ms = model.Shape
    top = ms.BoundBox.ZMax
    holes = []
    for i, f in enumerate(ms.Faces):
        if f.Surface.__class__.__name__ == "Cylinder" and abs(f.Surface.Axis.z) > 0.999:
            cen = f.Surface.Center
            inner = ms.isInside(cen + Vector(0, 0, (f.BoundBox.ZMin + f.BoundBox.ZMax) / 2 - cen.z) +
                                Vector(f.Surface.Radius * 0.5, 0, 0), 1e-6, False) is False
            if inner:
                holes.append(("Face%d" % (i + 1), f.Surface.Radius * 2))
    mod, kind = CAM_OPS[op]
    base = None
    extra = {}
    th_d = th_p = None
    if thread is not None or op in ("thread_milling", "tapping"):
        m = re.match(r"^m(\d+(?:\.\d+)?)$", str(thread or "").strip().lower())
        if thread is not None and not m and pitch is None:
            _fail("cannot read thread %r" % thread, "e.g. thread=M6, or give pitch=1mm")
        th_d = float(m.group(1)) if m else None
        th_p = _len(pitch, "pitch") if pitch is not None else (_ISO_PITCH.get(th_d) if th_d else None)
    if op in _HOLE_OPS:
        if faces:
            base = _faces(model, faces, "faces")
            sizes = [2 * ms.getElement(f).Surface.Radius for f in base
                     if ms.getElement(f).Surface.__class__.__name__ == "Cylinder"]
        else:
            if not holes:
                _fail("%s has no round vertical holes" % model.Label, "drill holes first (hole tool) or give faces=")
            if th_d:
                pick = [h for h in holes if abs(h[1] - (th_d - (th_p or 1.0))) < 0.6 or abs(h[1] - th_d) < 0.3]
                holes = pick or holes
            base = [h[0] for h in holes]
            sizes = [h[1] for h in holes]
        hd = min(sizes) if sizes else 5.0
        if op == "drilling":
            dia = _len(tool_diameter, "tool_diameter") if tool_diameter else hd
            if dia > hd + 1e-6:
                _fail("drill %s is bigger than the %s holes" % (fl(dia), fl(hd)), "use tool_diameter=%s" % fl(hd))
        elif op == "helix":
            dia = _len(tool_diameter, "tool_diameter") if tool_diameter else round(hd * 0.6, 2)
            if dia >= hd:
                _fail("tool %s does not fit the %s holes" % (fl(dia), fl(hd)), "helix needs a tool smaller than the hole")
        elif op == "tapping":
            dia = th_d or hd
            extra["Pitch"] = th_p or 1.0
        else:
            dia = _len(tool_diameter, "tool_diameter") if tool_diameter else max(1.0, round(hd * 0.6, 2))
    elif op == "vcarve" or op == "engrave":
        dia = _len(tool_diameter, "tool_diameter") if tool_diameter else 6.0
        extra["CuttingEdgeAngle"] = 60.0
        if not text:
            _fail("%s needs text=" % op, "e.g. text='EXIT' size=30mm")
    elif op == "surface":
        dia = _len(tool_diameter, "tool_diameter") if tool_diameter else 3.0
    else:
        dia = _len(tool_diameter, "tool_diameter") if tool_diameter else 6.0
    fd = _num(feed, "feed", 1, 100000) if feed is not None else (200.0 if op in ("drilling", "tapping") else 600.0)
    tc = _new_tc(j, kind, dia, fd, _num(spindle, "spindle", 50, 100000), extra=extra)
    ss = None
    if op in ("engrave", "vcarve"):
        import Draft
        font = next((f for f in _FONT if os.path.exists(f)), None)
        if font is None:
            _fail("no font found for the text", "install Arial or DejaVuSans")
        bb = ms.BoundBox
        p0 = units.point(at) if at is not None else Vector(bb.XMin + 5, bb.YMin + 5, 0)
        ss = Draft.make_shapestring(String=str(text), FontFile=font, Size=_len(size, "size"))
        ss.Placement.Base = Vector(p0.x, p0.y, top)
        ss.Label = "text %s" % text
        d.recompute()
        sb = ss.Shape.BoundBox
        if sb.XMax > bb.XMax + 1e-6 or sb.YMax > bb.YMax + 1e-6:
            d.removeObject(ss.Name)
            _fail("the text (%s x %s) runs off the part" % (fl(sb.XLength), fl(sb.YLength)),
                  "smaller size=, or move at= (part top spans %s x %s)" % (fl(bb.XLength), fl(bb.YLength)))
        _hide(ss)
    elif op == "adaptive" and not faces:
        base = ["Face%d" % (i + 1) for i, f in enumerate(ms.Faces) if f.Surface.__class__.__name__ == "Plane"
                and f.normalAt(0, 0).z > 0.999 and f.CenterOfMass.z < top - 1e-3]
        if not base:
            _fail("%s has no pocket floor to clear" % model.Label, "adaptive clears flat floors below the top; "
                                                                   "use facing, or give faces=")
    elif op == "facing" and not faces:
        base = ["Face%d" % (i + 1) for i, f in enumerate(ms.Faces) if f.Surface.__class__.__name__ == "Plane"
                and f.normalAt(0, 0).z > 0.999 and abs(f.CenterOfMass.z - top) < 1e-3]
    elif op == "slot":
        if not faces:
            ed = [i for i, e in enumerate(ms.Edges) if e.Curve.__class__.__name__ == "Line" and
                  abs(e.Curve.Direction.z) < 1e-6 and abs(e.CenterOfMass.z - top) < 1e-3]
            if not ed:
                _fail("no straight top edge for the slot", "give faces=EdgeN")
            base = ["Edge%d" % (max(ed, key=lambda i: ms.Edges[i].Length) + 1)]
    elif faces:
        base = _faces(model, faces, "faces")

    class _Pick:   # the CAM code asks the user to pick a tool controller; answer with ours
        def selectedToolController(self):
            return tc

        def chooseToolController(self, cs):
            return tc
    old_ui = PathUtils.UserInput
    PathUtils.UserInput = _Pick()
    try:
        M = __import__(mod, fromlist=["Create"])
        p = M.Create(op.capitalize(), parentJob=j)
    finally:
        PathUtils.UserInput = old_ui
    p.ToolController = tc
    _label(p, name, "%s %s" % (op.replace("_", " "), model.Label))
    if ss is not None:
        if op == "engrave":
            p.BaseShapes = [ss]
        else:
            p.Base = [(ss, ["Face%d" % (i + 1) for i in range(len(ss.Shape.Faces))])]
    elif base:
        p.Base = [(model, base)]
    d.recompute()
    if op in ("engrave", "slot") or depth is not None:
        dep = _len(depth, "depth") if depth is not None else (1.0 if op == "engrave" else 3.0)
        for prop in ("FinalDepth",):
            p.setExpression(prop, None)
            setattr(p, prop, top - dep)
        if "StartDepth" in p.PropertiesList:
            p.setExpression("StartDepth", None)
            p.StartDepth = top
    if stepdown is not None and "StepDown" in p.PropertiesList:
        p.setExpression("StepDown", None)
        p.StepDown = _len(stepdown, "stepdown")
    if op == "thread_milling" and th_d:
        for k, v in (("MajorDiameter", th_d), ("MinorDiameter", th_d - 1.0825 * (th_p or 1.0)), ("Pitch", th_p)):
            if k in p.PropertiesList and v:
                try:
                    p.setExpression(k, None)
                    setattr(p, k, v)
                except Exception:
                    pass
    d.recompute()
    cuts = _cuts(p)
    if not cuts:
        _fail("no toolpath came out for %s" % op, "the tool (%s) may not fit the features; try a smaller "
                                                  "tool_diameter or give faces=" % fl(dia))
    path = _out(gcode, j.Label, ".nc")
    nl = _post(j, post, path)
    return {"id": p.Label, "job": j.Label, "tool": tc.Label, "gcode": path, "moves": len(cuts),
            "summary": "%s in %s with %s: %d cutting moves%s, cycle time %s; job G-code (%d lines, %s) -> %s" % (
                p.Label, j.Label, tc.Label, len(cuts), (" over %d holes" % len(base)) if op in _HOLE_OPS else "",
                getattr(p, "CycleTime", "?") or "?", nl, post, path)}


# ---- simulation
DOCS["cam_simulate"] = {
    "job": "CAM job label (default the only job)",
    "resolution": "grid cell for the stock height map (default about 1/150 of the stock, at least 0.25 mm)",
    "rapid": "rapid feed in mm/min for the cycle time (default 5000)",
    "tolerance": "how deep below the part counts as a gouge / how much left counts as remaining (default 0.05mm)",
    "image": "PNG of remaining material (green) and gouges (red) (default next to the model; 'none' to skip)",
    "example": "cam_simulate job='CAM Plate'",
}


def _moves(job):
    """[(kind 'rapid'|'cut', a, b, tool dia, tool kind, feed mm/min)] of every active op, arcs split into lines."""
    ops = [o for o in job.Operations.Group if getattr(o, "Active", True)]
    bases = {getattr(o, "Base", None) for o in ops if hasattr(o, "Base") and getattr(o.Base, "Path", None) is not None}
    out = []
    pos = Vector(0, 0, job.Stock.Shape.BoundBox.ZMax + 5 if job.Stock else 50)
    for op in ops:
        if op in bases or op.Path is None:
            continue
        tc = getattr(op, "ToolController", None)
        if tc is None:
            continue
        dia = float(tc.Tool.Diameter)
        kind = _tool_kind(tc)
        feed = float(tc.HorizFeed.getValueAs("mm/min")) or 600.0
        for c in op.Path.Commands:
            pr = c.Parameters
            nm = c.Name
            if nm in ("G0", "G00", "G1", "G01", "G2", "G02", "G3", "G03"):
                tgt = Vector(pr.get("X", pos.x), pr.get("Y", pos.y), pr.get("Z", pos.z))
                if nm in ("G2", "G02", "G3", "G03"):
                    cc = Vector(pos.x + pr.get("I", 0), pos.y + pr.get("J", 0), pos.z)
                    a0 = math.atan2(pos.y - cc.y, pos.x - cc.x)
                    a1 = math.atan2(tgt.y - cc.y, tgt.x - cc.x)
                    cw = nm in ("G2", "G02")
                    sweep = (a0 - a1) if cw else (a1 - a0)
                    while sweep <= 1e-9:
                        sweep += 2 * math.pi
                    R = (pos - cc).Length
                    n = max(2, int(sweep * R / 0.5))
                    prev = pos
                    for k in range(1, n + 1):
                        a = a0 - sweep * k / n if cw else a0 + sweep * k / n
                        q = Vector(cc.x + R * math.cos(a), cc.y + R * math.sin(a), pos.z + (tgt.z - pos.z) * k / n)
                        out.append(("cut", prev, q, dia, kind, feed))
                        prev = q
                else:
                    out.append(("rapid" if nm in ("G0", "G00") else "cut", pos, tgt, dia, kind, feed))
                pos = tgt
            elif nm in ("G81", "G82", "G83", "G73", "G84", "G85"):
                x, y = pr.get("X", pos.x), pr.get("Y", pos.y)
                rz, z = pr.get("R", pos.z), pr.get("Z", pos.z)
                out.append(("rapid", pos, Vector(x, y, rz), dia, kind, feed))
                out.append(("cut", Vector(x, y, rz), Vector(x, y, z), dia, kind, feed / 3.0))
                out.append(("rapid", Vector(x, y, z), Vector(x, y, rz), dia, kind, feed))
                pos = Vector(x, y, rz)
    return out


def _heightmap(shape, x0, y0, nx, ny, cell, empty):
    """Top surface height of shape on the grid (numpy), empty where it has no material."""
    import numpy as np
    import MeshPart
    hm = np.full((ny, nx), empty, dtype=float)
    m = MeshPart.meshFromShape(Shape=shape, LinearDeflection=max(cell / 4, 0.02), AngularDeflection=0.3,
                               Relative=False)
    P = m.Topology[0]
    X = x0 + (np.arange(nx) + 0.5) * cell
    Y = y0 + (np.arange(ny) + 0.5) * cell
    for a, b, c in m.Topology[1]:
        pa, pb, pc = P[a], P[b], P[c]
        xs, ys = (pa.x, pb.x, pc.x), (pa.y, pb.y, pc.y)
        i0, i1 = np.searchsorted(X, min(xs)), np.searchsorted(X, max(xs), "right")
        j0, j1 = np.searchsorted(Y, min(ys)), np.searchsorted(Y, max(ys), "right")
        if i0 >= i1 or j0 >= j1:
            continue
        den = (pb.y - pc.y) * (pa.x - pc.x) + (pc.x - pb.x) * (pa.y - pc.y)
        if abs(den) < 1e-12:
            continue
        gx, gy = np.meshgrid(X[i0:i1], Y[j0:j1])
        l1 = ((pb.y - pc.y) * (gx - pc.x) + (pc.x - pb.x) * (gy - pc.y)) / den
        l2 = ((pc.y - pa.y) * (gx - pc.x) + (pa.x - pc.x) * (gy - pc.y)) / den
        l3 = 1 - l1 - l2
        ins = (l1 >= -1e-9) & (l2 >= -1e-9) & (l3 >= -1e-9)
        z = l1 * pa.z + l2 * pb.z + l3 * pc.z
        sub = hm[j0:j1, i0:i1]
        upd = ins & ((sub == empty) | (z > sub))
        sub[upd] = z[upd]
    return hm


@tool("cam_simulate", "Simulate a CAM job on its stock (height map): gouges into the part, rapids into material, "
      "remaining material volume, cutting/rapid distances and real cycle time; PNG of what is left", mutates=False)
def cam_simulate(job=None, resolution=None, rapid=5000, tolerance="0.05mm", image=None):
    import numpy as np
    j = _job(job)
    if j.Stock is None or j.Stock.Shape.isNull():
        _fail("%s has no stock" % j.Label, "set one: cam_tools action=stock job=%s" % j.Label)
    mv = _moves(j)
    cuts = [m for m in mv if m[0] == "cut"]
    if not cuts:
        _fail("%s has no toolpaths" % j.Label, "add operations: cam_job or cam_op")
    sb = j.Stock.Shape.BoundBox
    cell = _len(resolution, "resolution") if resolution else max(0.25, max(sb.XLength, sb.YLength) / 150.0)
    nx, ny = int(math.ceil(sb.XLength / cell)), int(math.ceil(sb.YLength / cell))
    if nx * ny > 2_000_000:
        _fail("grid %dx%d is too fine" % (nx, ny), "give a bigger resolution=")
    tol = _len(tolerance, "tolerance")
    stock = _heightmap(j.Stock.Shape, sb.XMin, sb.YMin, nx, ny, cell, sb.ZMin)
    model = j.Model.Group[0].Shape
    part = _heightmap(model, sb.XMin, sb.YMin, nx, ny, cell, -1e9)
    stamps = {}

    def stamp(dia, kind):
        key = (round(dia, 4), kind)
        if key not in stamps:
            r = dia / 2.0
            k = int(math.ceil(r / cell))
            oy, ox = np.mgrid[-k:k + 1, -k:k + 1]
            dd = np.hypot(ox * cell, oy * cell)
            inside = dd <= r + 1e-9
            if kind == "ballend":
                lift = r - np.sqrt(np.clip(r * r - dd * dd, 0, None))
            elif kind in ("vbit", "chamfer", "drill"):
                lift = dd / math.tan(math.radians(30 if kind == "vbit" else 59))
            else:
                lift = np.zeros_like(dd)
            stamps[key] = (k, oy[inside], ox[inside], lift[inside])
        return stamps[key]
    rapid_hits, cut_len, rapid_len, secs = 0, 0.0, 0.0, 0.0
    rf = _num(rapid, "rapid", 10, 100000)
    for kind, a, b, dia, tk, feed in mv:
        L = (b - a).Length
        if kind == "rapid":
            rapid_len += L
            secs += L / rf * 60.0
        else:
            cut_len += L
            secs += L / max(feed, 1.0) * 60.0
        n = max(1, int(L / (cell * 0.5)))
        k, oy, ox, lift = stamp(dia, tk)
        for s in range(n + 1):
            p = a + (b - a) * (s / float(n))
            ci, cj = int((p.x - sb.XMin) / cell), int((p.y - sb.YMin) / cell)
            ii, jj = ci + ox, cj + oy
            ok = (ii >= 0) & (ii < nx) & (jj >= 0) & (jj < ny)
            if not ok.any():
                continue
            ii, jj, zz = ii[ok], jj[ok], p.z + lift[ok]
            if kind == "rapid":
                if (stock[jj, ii] > zz + tol).any():
                    rapid_hits += 1
                    stock[jj, ii] = np.minimum(stock[jj, ii], zz)
            else:
                stock[jj, ii] = np.minimum(stock[jj, ii], zz)
    target = np.where(part > -1e8, part, sb.ZMin)
    has = part > -1e8
    core = has.copy()      # cells on the part's outline are partly outside it: judge gouges inside only
    core[1:, :] &= has[:-1, :]
    core[:-1, :] &= has[1:, :]
    core[:, 1:] &= has[:, :-1]
    core[:, :-1] &= has[:, 1:]
    gouge = core & (stock < part - tol)
    left = stock - target
    rem = left > tol
    rem_vol = float(left[rem].sum() * cell * cell)
    stock_vol = float(((stock * 0 + sb.ZMax) - target).clip(0).sum() * cell * cell)
    img = None
    if str(image).lower() != "none":
        try:
            import matplotlib
            matplotlib.use("Agg")
            import matplotlib.pyplot as plt
            pic = np.zeros((ny, nx, 3))
            pic[...] = 0.85
            pic[rem] = [0.3, 0.75, 0.3]
            pic[gouge] = [0.9, 0.1, 0.1]
            img = _out(image if image else None, "%s simulation" % j.Label, ".png")
            fig, ax = plt.subplots(figsize=(6, 6 * ny / max(nx, 1) + 0.5), dpi=100)
            ax.imshow(pic, origin="lower", extent=(sb.XMin, sb.XMax, sb.YMin, sb.YMax))
            ax.set_title("%s: green = left over, red = gouge" % j.Label)
            fig.tight_layout()
            fig.savefig(img)
            plt.close(fig)
        except Exception:
            img = None
    h, rest = divmod(int(secs), 3600)
    return {"id": j.Label, "gouges": int(gouge.sum()), "rapids_into_stock": rapid_hits,
            "remaining_cm3": round(rem_vol / 1000.0, 3), "cycle_s": round(secs, 1), "image": img,
            "summary": "%s simulated on a %s grid: %s, %s; %.2f cm3 left over (%.0f%% of the material to remove), "
                       "cutting %s + rapids %s, cycle time %dh%02dm%02ds%s" % (
                           j.Label, fl(cell), "NO gouges" if not gouge.any() else "%d gouged cells (%.2f mm2) - "
                           "the tool cuts into the part" % (int(gouge.sum()), gouge.sum() * cell * cell),
                           "no rapids into material" if not rapid_hits else "%d RAPID moves hit material" % rapid_hits,
                           rem_vol / 1000.0, 100.0 * rem_vol / max(stock_vol, 1e-9), fl(cut_len), fl(rapid_len), h,
                           rest // 60, rest % 60, (" -> " + img) if img else "")}


# ---- dressups
DRESSUPS = ("tags", "dogbone", "ramp", "leadinout", "boundary")
DOCS["cam_dressup"] = {
    "op": "the CAM operation (profile/pocket...) to dress",
    "kind": "tags (holding tabs so the part stays in the sheet), dogbone (round inside corners for CNC furniture "
            "joints), ramp (ramp entry instead of plunging), leadinout (arc lead in/out), boundary (keep the path "
            "inside the stock)",
    "count": "tags: number of tabs (default 4)",
    "width": "tags: tab width (default 6mm)",
    "height": "tags: tab height (default 2mm)",
    "angle": "ramp: ramp angle (default 5deg)",
    "radius": "leadinout: lead arc radius (default the tool radius)",
    "style": "dogbone: dogbone, tbone_h, tbone_v, tbone_long, tbone_short",
    "gcode": "re-write the job's G-code here (default next to the model)",
    "post": "grbl (default) or linuxcnc",
    "example": "cam_dressup op='profile Plate' kind=tags count=4 width=8mm ; cam_dressup op=Pocket kind=dogbone",
}


@tool("cam_dressup", "Toolpath dressups on a CAM operation: tags (holding tabs), dogbone (inside corners), ramp "
      "(ramp entry), leadinout (arcs), boundary (stay inside the stock); re-writes the job G-code")
def cam_dressup(op, kind="tags", count=4, width="6mm", height="2mm", angle="5deg", radius=None, style="dogbone",
                gcode=None, post="grbl"):
    d = _doc()
    base = _obj(op)
    root = base
    while root is not None and not hasattr(root, "ToolController") and getattr(getattr(root, "Base", None), "Path",
                                                                              None) is not None:
        root = root.Base
    if getattr(base, "Path", None) is None or root is None or not hasattr(root, "ToolController"):
        _fail("%s is not a CAM operation" % base.Label, "give the profile/pocket operation label (see cam_job)")
    k = _choice(kind, DRESSUPS, "kind")
    from PathScripts import PathUtils
    j = PathUtils.findParentJob(base) or PathUtils.findParentJob(root)
    if j is None:
        _fail("%s is not in a CAM job" % base.Label, "dress an operation made by cam_job / cam_op")
    n0 = len(base.Path.Commands)
    if k == "tags":
        import Path.Dressup.Tags as M
        x = M.Create(base)
        d.recompute()
        x.Width = _len(width, "width")
        x.Height = _len(height, "height")
        cnt = int(_num(count, "count", 1, 64, True))
        try:
            x.Proxy.setup(x, cnt)
        except Exception:
            pass
        what = "%d holding tabs %s wide, %s high" % (len(getattr(x, "Positions", []) or []) or cnt, fl(x.Width.Value),
                                                     fl(x.Height.Value))
    elif k == "dogbone":
        import Path.Dressup.DogboneII as M
        x = M.Create(base)
        st = _choice(style, ("dogbone", "tbone_h", "tbone_v", "tbone_long", "tbone_short"), "style")
        try:
            x.Style = {"dogbone": "Dogbone", "tbone_h": "T-bone horizontal", "tbone_v": "T-bone vertical",
                       "tbone_long": "T-bone long edge", "tbone_short": "T-bone short edge"}[st]
        except Exception:
            pass
        what = "%s at inside corners" % st
    elif k in ("ramp", "leadinout"):
        from Path.Dressup.Gui import RampEntry, LeadInOut
        M = RampEntry if k == "ramp" else LeadInOut
        x = d.addObject("Path::FeaturePython", "DressupRamp" if k == "ramp" else "DressupLeadInOut")
        dr = M.ObjectDressup(x)
        x.Base = base
        j.Proxy.addOperation(x, base)
        if hasattr(dr, "setup"):
            dr.setup(x)
        if k == "ramp":
            x.Angle = units.angle(angle)
            what = "ramp entry at %g deg" % x.Angle.Value
        else:
            rr = _len(radius, "radius") if radius else float(root.ToolController.Tool.Diameter) / 2.0
            for pn in ("RadiusIn", "RadiusOut", "LeadIn", "LeadOut"):
                if pn in x.PropertiesList:
                    try:
                        setattr(x, pn, rr if pn.startswith("Radius") else True)
                    except Exception:
                        pass
            what = "arc lead in/out radius %s" % fl(rr)
    else:
        import Path.Dressup.Boundary as M
        x = M.Create(base)
        what = "kept inside the stock"
    _hide(base)
    d.recompute()
    n1 = len(x.Path.Commands) if x.Path else 0
    if n1 == 0:
        _fail("the %s dressup produced no path" % k, "check the base operation has a toolpath")
    x.Label = "%s %s" % (k, base.Label)
    path = _out(gcode, j.Label, ".nc")
    nl = _post(j, post, path)
    return {"id": x.Label, "commands": n1, "gcode": path,
            "summary": "%s on %s: %s; path %d -> %d commands; job G-code (%d lines) -> %s" % (
                k, base.Label, what, n0, n1, nl, path)}


# ---- tools, stock, setups
DOCS["cam_tools"] = {
    "action": "list (the job's tools and the bit shapes), add (a tool bit + controller), load (a .fctb tool file), "
              "stock (box margins / size or cylinder), fixtures (work offsets G54..G59), setup (another job of the "
              "same part, e.g. flipped for the back side)",
    "job": "CAM job label (default the only job)",
    "part": "setup/add: the solid (a job is made for it if needed)",
    "shape": "add: " + ", ".join(_BITS),
    "diameter": "add: tool diameter (units ok)",
    "number": "add: tool number T (default next free)",
    "feed": "add: feed mm/min (default 600)",
    "spindle": "add: rpm (default 12000)",
    "path": "load: .fctb tool bit file",
    "margin": "stock: extra material around the part, e.g. 2mm or '2mm,2mm,1mm' (x, y, top)",
    "size": "stock: fixed box 'LxWxH' instead of margins",
    "cylinder": "stock: true for round bar stock (diameter from the part + margin)",
    "offsets": "fixtures: work offsets 'G54,G55' (each repeats the whole job)",
    "flip": "setup: true to machine the part upside down (second setup for the back)",
    "name": "label for the new job/controller",
    "example": "cam_tools action=add shape=ballend diameter=3mm ; cam_tools action=stock margin=3mm ; "
               "cam_tools action=setup part=Plate flip=true offsets=G55",
}


@tool("cam_tools", "CAM tool library and setups: action=list | add (bit shape + diameter -> tool controller) | "
      "load (.fctb) | stock (margins/size/cylinder) | fixtures (G54..G59 work offsets) | setup (second job, flip)")
def cam_tools(action="list", job=None, part=None, shape="endmill", diameter="6mm", number=None, feed=600,
              spindle=12000, path=None, margin=None, size=None, cylinder=False, offsets=None, flip=False, name=None):
    d = _doc()
    act = _choice(action, ("list", "add", "load", "stock", "fixtures", "setup"), "action")
    if act == "setup":
        o = _solid(part) if part is not None else None
        if o is None:
            _fail("setup needs part=<solid>", "e.g. cam_tools action=setup part=Plate flip=true")
        import Path.Main.Job as PathJob
        j = PathJob.Create("Job", [o], None)
        _label(j, name, "CAM %s setup %d" % (o.Label, 1 + sum(1 for x in d.Objects if getattr(x, "Proxy", None)
                                                              is not None and type(x.Proxy).__name__ == "ObjectJob")))
        d.recompute()
        if _flag(flip, "flip"):
            mdl = j.Model.Group[0]
            c = mdl.Shape.BoundBox.Center
            mdl.Placement = FreeCAD.Placement(Vector(), FreeCAD.Rotation(Vector(1, 0, 0), 180), c).multiply(
                mdl.Placement)
            d.recompute()
        if offsets:
            j.Fixtures = [x.strip().upper() for x in str(offsets).split(",") if x.strip()]
        return {"id": j.Label, "summary": "new setup %s for %s%s, work offsets %s; add operations with cam_op job=%s"
                % (j.Label, o.Label, " (flipped for the back side)" if _flag(flip, "flip") else "",
                   ",".join(j.Fixtures), j.Label)}
    j = _job(job, _solid(part) if part is not None else None)
    if act == "list":
        rows = ["T%d %s (%s, %g mm, %g mm/min, %g rpm)" % (c.ToolNumber, c.Label, _tool_kind(c),
                                                           float(c.Tool.Diameter), c.HorizFeed.getValueAs("mm/min"),
                                                           c.SpindleSpeed) for c in j.Tools.Group]
        sb = j.Stock.Shape.BoundBox if j.Stock else None
        return {"id": j.Label, "tools": rows, "shapes": list(_BITS),
                "summary": "%s: %d tools: %s; stock %s; work offsets %s; bit shapes you can add: %s" % (
                    j.Label, len(rows), "; ".join(rows) or "none", "%s x %s x %s" % (
                        fl(sb.XLength), fl(sb.YLength), fl(sb.ZLength)) if sb else "none", ",".join(j.Fixtures),
                    ", ".join(_BITS))}
    if act == "add":
        k = _choice(shape, list(_BITS), "shape")
        c = _new_tc(j, k, _len(diameter, "diameter"), _num(feed, "feed", 1, 100000), _num(spindle, "spindle", 50,
                                                                                            100000),
                    int(_num(number, "number", 1, 999, True)) if number is not None else None)
        if name:
            c.Label = str(name)
        return {"id": c.Label, "summary": "T%d %s added to %s (%g mm/min, %g rpm)" % (
            c.ToolNumber, c.Label, j.Label, feed if feed else 600, c.SpindleSpeed)}
    if act == "load":
        from Path.Tool.toolbit import ToolBit
        import Path.Tool.Controller as TC
        p = os.path.expanduser(str(path or ""))
        if not p or not os.path.isfile(p) or not p.lower().endswith(".fctb"):
            _fail("give path=<tool bit .fctb file>", "e.g. path=~/tools/6mm_endmill.fctb")
        try:
            t = ToolBit.from_file(p).attach_to_doc(d)
        except Exception as e:
            _fail("cannot read %s: %s" % (os.path.basename(p), e), "use a FreeCAD CAM .fctb tool bit file")
        _hide(t)
        c = TC.Create("TC: %s" % t.Label, tool=t, toolNumber=max([x.ToolNumber for x in j.Tools.Group] or [0]) + 1)
        j.Proxy.addToolController(c)
        return {"id": c.Label, "summary": "loaded %s (%g mm) into %s as T%d" % (t.Label, float(t.Diameter), j.Label,
                                                                             c.ToolNumber)}
    if act == "stock":
        import Path.Main.Stock as PathStock
        mb = j.Model.Group[0].Shape.BoundBox
        old = j.Stock
        if size is not None:
            dims = [x for x in re.split(r"\s*[x*]\s*", str(size).strip().lower()) if x]
            if len(dims) != 3:
                _fail("size must be LxWxH", "e.g. size=110x70x22mm")
            unit = re.search(r"[a-z]+$", dims[-1])
            L, W, H = [_len(x if re.search(r"[a-z]", x) else x + (unit.group(0) if unit else "mm"), "size")
                       for x in dims]
            if L < mb.XLength or W < mb.YLength or H < mb.ZLength:
                _fail("stock %s x %s x %s is smaller than the part (%s x %s x %s)" % (
                    fl(L), fl(W), fl(H), fl(mb.XLength), fl(mb.YLength), fl(mb.ZLength)), "give a bigger size=")
            st = PathStock.CreateBox(j, Vector(L, W, H), FreeCAD.Placement(
                Vector(mb.Center.x - L / 2, mb.Center.y - W / 2, mb.ZMax - H), FreeCAD.Rotation()))
        elif _flag(cylinder, "cylinder"):
            mg = _len(margin, "margin") if margin else 2.0
            R = math.hypot(mb.XLength, mb.YLength) / 2 + mg
            st = PathStock.CreateCylinder(j, R, mb.ZLength + mg, FreeCAD.Placement(
                Vector(mb.Center.x, mb.Center.y, mb.ZMin), FreeCAD.Rotation()))
        else:
            vals = [_len(x, "margin", positive=False) for x in str(margin or "2mm").split(",")]
            mx, my, mz = (vals + vals[-1:] * 3)[:3]
            st = PathStock.CreateFromBase(j, neg=Vector(mx, my, 0), pos=Vector(mx, my, mz))
        j.Stock = st
        if old is not None and old != st:
            try:
                d.removeObject(old.Name)
            except Exception:
                pass
        d.recompute()
        sb = st.Shape.BoundBox
        return {"id": j.Label, "summary": "stock of %s: %s x %s x %s%s" % (j.Label, fl(sb.XLength), fl(sb.YLength),
                                                                          fl(sb.ZLength), " (round bar)" if _flag(
                                                                              cylinder, "cylinder") else "")}
    fx = [x.strip().upper() for x in str(offsets or "").split(",") if x.strip()]
    bad = [x for x in fx if x not in ("G54", "G55", "G56", "G57", "G58", "G59", "G59.1", "G59.2", "G59.3")]
    if not fx or bad:
        _fail("give offsets= from G54..G59 (bad: %s)" % ", ".join(bad) if bad else "give offsets=",
              "e.g. offsets=G54,G55 (the job repeats at each)")
    j.Fixtures = fx
    return {"id": j.Label, "summary": "%s now runs at work offsets %s (the whole job repeats at each)" % (
        j.Label, ", ".join(fx))}


# ================================================================================================ frames
def _member_axis(sh):
    """(centre, unit axis, min proj, max proj) of a long straight member (smallest moment of inertia)."""
    import numpy as np
    s = sh.Solids[0] if sh.Solids and len(sh.Solids) == 1 else sh
    try:
        M = s.MatrixOfInertia
        A = np.array([[M.A11, M.A12, M.A13], [M.A21, M.A22, M.A23], [M.A31, M.A32, M.A33]])
        w, v = np.linalg.eigh(A)
        ax = Vector(*v[:, int(np.argmin(w))])
        c = s.CenterOfMass
    except Exception:
        bb = sh.BoundBox
        L = [bb.XLength, bb.YLength, bb.ZLength]
        ax = [Vector(1, 0, 0), Vector(0, 1, 0), Vector(0, 0, 1)][L.index(max(L))]
        c = bb.Center
    ax.normalize()
    pr = [(vx.Point - c).dot(ax) for vx in sh.Vertexes] or [0.0]
    return c, ax, min(pr), max(pr)


def _halfspace(p, n, size):
    """Solid on the +n side of the plane through p."""
    u = n.cross(Vector(0, 0, 1))
    if u.Length < 1e-6:
        u = n.cross(Vector(1, 0, 0))
    u.normalize()
    v = n.cross(u)
    corner = p - u * size - v * size
    f = Part.makePlane(2 * size, 2 * size, corner, n, u)
    return f.extrude(n * size)


def _replace(d, o, shape, suffix):
    """Keep the original (hidden, '<label> blank') and give its label to a new feature with the edited shape."""
    nf = d.addObject("Part::Feature", "Edited")
    nf.Shape = shape
    old = o.Label
    o.Label = "%s %s" % (old, suffix)
    nf.Label = old
    for prop in ("AIFrameProfile", "AIGrain", "AIMaterial"):
        if prop in o.PropertiesList:
            nf.addProperty(o.getTypeIdOfProperty(prop), prop, "AI", "copied")
            setattr(nf, prop, getattr(o, prop))
    vo, nvo = getattr(o, "ViewObject", None), getattr(nf, "ViewObject", None)
    if vo is not None and nvo is not None:
        nvo.ShapeColor = vo.ShapeColor
    _hide(o)
    o.Visibility = False
    return nf


def _tslot(series, cells):
    """T-slot aluminium profile cross-section (series 20/30/40/45 mm, cells 1 or 2 along y) in the XY plane."""
    s = float(series)
    W, H = s, s * cells
    face = Part.Face(Part.makePolygon([Vector(-W / 2, -H / 2, 0), Vector(W / 2, -H / 2, 0), Vector(W / 2, H / 2, 0),
                                       Vector(-W / 2, H / 2, 0), Vector(-W / 2, -H / 2, 0)]))
    op, neck, wide, deep = 0.31 * s, 0.09 * s, 0.55 * s, 0.3 * s
    cuts = []
    centres = [(-H / 2 + s / 2 + i * s) for i in range(cells)]
    for cy in centres:
        for sx in (-1, 1):        # slots on the two long sides
            x0 = sx * W / 2
            cuts.append(Part.makeBox(neck + 0.01, op, 1, Vector(x0 - (neck if sx > 0 else 0.01), cy - op / 2, -0.5)))
            cuts.append(Part.makeBox(deep - neck, wide, 1, Vector(x0 - sx * neck - (deep - neck if sx > 0 else 0),
                                                                  cy - wide / 2, -0.5)))
        cuts.append(Part.makeCylinder(0.105 * s, 1, Vector(0, cy, -0.5)))
    for sy in (-1, 1):            # slots on the two ends
        y0 = sy * H / 2
        cuts.append(Part.makeBox(op, neck + 0.01, 1, Vector(-op / 2, y0 - (neck if sy > 0 else -0.01), -0.5)))
        cuts.append(Part.makeBox(wide, deep - neck, 1, Vector(-wide / 2, y0 - sy * neck - (deep - neck if sy > 0 else 0),
                                                              -0.5)))
    return face.cut(Part.makeCompound(cuts)).Faces[0]


FRAME_ACTIONS = ("miter", "trim", "tslot", "cutlist")
DOCS["frame_edit"] = {
    "action": "miter (mitre two members meeting at a corner), trim (cut/extend member up to another member's face: "
              "a butt joint), tslot (aluminium T-slot extrusions along points), cutlist (lengths, end angles and "
              "quantities of all members, CSV + optional balloons)",
    "member": "miter/trim: the member to cut",
    "other": "miter/trim: the member it meets",
    "points": "tslot: centre line 'x,y,z; x,y,z; ...' (one profile per segment)",
    "profile": "tslot: 2020, 2040, 3030, 3060, 4040, 4080, 4545 (series + cells)",
    "closed": "tslot: join the last point back to the first",
    "refs": "cutlist: members (default every frame member: steel_frame, FrameForge and tslot profiles)",
    "balloons": "cutlist: true to place item numbers next to each member",
    "csv": "cutlist: CSV path (default next to the model)",
    "name": "label for new profiles / balloon group",
    "example": "frame_edit action=tslot profile=2020 points='0,0,0; 500mm,0,0; 500mm,300mm,0; 0,300mm,0' "
               "closed=true ; frame_edit action=miter member='2020 profile 1' other='2020 profile 2' ; "
               "frame_edit action=cutlist balloons=true",
}


def _frame_members(d):
    out = []
    for o in d.Objects:
        if "AIFrameProfile" in o.PropertiesList and o.Visibility:
            out.append(o)
        elif type(getattr(o, "Proxy", None)).__name__ in ("Profile", "ProfileTaskPanel") and o.Visibility:
            out.append(o)
    return [o for o in out if getattr(o, "Shape", None) is not None and not o.Shape.isNull() and o.Shape.Solids]


def _profile_name(o):
    for p in ("AIFrameProfile", "ProfileName", "SizeName"):
        if p in o.PropertiesList and getattr(o, p):
            return str(getattr(o, p))
    fam = getattr(o, "Family", "")
    return str(fam) or "member"


@tool("frame_edit", "Finish steel/aluminium frames: action=miter member other (mitre corner) | trim member other "
      "(butt to the other's face) | tslot points profile=2020|2040|4040... (T-slot extrusions) | cutlist (lengths, "
      "end angles, qty, CSV, balloons)")
def frame_edit(action="cutlist", member=None, other=None, points=None, profile="2020", closed=False, refs=None,
               balloons=False, csv=None, name=None):
    d = _doc()
    act = _choice(action, FRAME_ACTIONS, "action")
    if act == "tslot":
        m = re.match(r"^(20|30|40|45)(20|30|40|45|60|80|90)$", str(profile).strip())
        if not m or int(m.group(2)) not in (int(m.group(1)), 2 * int(m.group(1))):
            _fail("unknown T-slot profile %r" % profile, "2020, 2040, 3030, 3060, 4040, 4080, 4545, 4590")
        s, cells = int(m.group(1)), int(m.group(2)) // int(m.group(1))
        if points is None:
            _fail("tslot needs points='x,y,z; x,y,z'", "one profile per segment")
        pts = _points(points)
        if _flag(closed, "closed"):
            pts.append(pts[0])
        sec = _tslot(s, cells)
        grp = d.addObject("App::DocumentObjectGroup", "Frame")
        _label(grp, name, "%s frame" % profile)
        made, total = [], 0.0
        for i, (a, b) in enumerate(zip(pts, pts[1:])):
            v = b - a
            if v.Length < 1:
                continue
            u = Vector(v).normalize()
            rot = FreeCAD.Rotation(Vector(0, 0, 1), u)
            up = rot.multVec(Vector(0, 1, 0))
            ref = Vector(0, 0, 1) if abs(u.z) < 0.99 else Vector(1, 0, 0)
            want = ref - u * ref.dot(u)
            ang = math.degrees(math.atan2(up.cross(want).dot(u), up.dot(want)))
            rot = FreeCAD.Rotation(u, ang).multiply(rot)       # profile's long side faces up
            f = sec.copy()
            f.Placement = FreeCAD.Placement(a, rot)
            sol = f.extrude(v)
            o = d.addObject("Part::Feature", "TSlot")
            o.Shape = sol
            o.Label = "%s profile %d" % (profile, i + 1)
            o.addProperty("App::PropertyString", "AIFrameProfile", "AI", "frame profile")
            o.AIFrameProfile = str(profile)
            o.addProperty("App::PropertyString", "AIMaterial", "AI", "material")
            o.AIMaterial = "aluminium"
            vo = getattr(o, "ViewObject", None)
            if vo is not None:
                vo.ShapeColor = (0.78, 0.8, 0.82)
            grp.addObject(o)
            made.append(o.Label)
            total += v.Length
        return {"id": grp.Label, "members": made, "summary": "%d %s T-slot profiles (%s x %s) in %s, %s in total"
                % (len(made), profile, fl(s), fl(s * cells), grp.Label, fl(total))}
    if act in ("miter", "trim"):
        if not member or not other:
            _fail("%s needs member= and other=" % act, "e.g. member='2020 profile 1' other='2020 profile 2'")
        a, b = _solid(member, "member"), _solid(other, "other")
        ca, ua, a0, a1 = _member_axis(a.Shape)
        cb, ub, b0, b1 = _member_axis(b.Shape)
        w = ua.cross(ub)
        if w.Length < 1e-6:
            _fail("%s and %s are parallel" % (a.Label, b.Label), "mitre/trim members that meet at an angle")
        # closest points of the two axis lines = the corner
        n = w
        t = (cb - ca).dot(ub.cross(n)) / ua.dot(ub.cross(n))
        P = ca + ua * t
        da = ua if (ca - P).dot(ua) > 0 else -ua
        db = ub if (cb - P).dot(ub) > 0 else -ub
        big = (a.Shape.BoundBox.DiagonalLength + b.Shape.BoundBox.DiagonalLength) * 2
        ext = max(b.Shape.BoundBox.DiagonalLength, a.Shape.BoundBox.DiagonalLength)

        def extended(o, c, u, d_):
            """Member grown past the corner by extruding its near end face."""
            sh = o.Shape
            near = min((f for f in sh.Faces if f.Surface.__class__.__name__ == "Plane"),
                       key=lambda f: (f.CenterOfMass - P).dot(d_))
            nn = near.normalAt(0, 0)
            if abs(nn.dot(u)) < 0.5:
                return sh
            try:
                return sh.fuse(near.extrude(-d_ * ext)).removeSplitter()
            except Part.OCCError:
                return sh
        if act == "miter":
            nrm = (da - db)
            nrm.normalize()
            sa = extended(a, ca, ua, da).common(_halfspace(P, nrm, big))
            sb = extended(b, cb, ub, db).common(_halfspace(P, -nrm, big))
            if not sa.Solids or not sb.Solids:
                _fail("the mitre cut left nothing", "the members must meet at a corner")
            na = _replace(d, a, sa.Solids[0] if len(sa.Solids) == 1 else sa, "uncut")
            nb = _replace(d, b, sb.Solids[0] if len(sb.Solids) == 1 else sb, "uncut")
            ang = math.degrees(math.acos(max(-1, min(1, da.dot(db)))))
            return {"id": na.Label, "summary": "mitred %s and %s at %.1f deg each (corner angle %.1f deg) at (%s)" % (
                na.Label, nb.Label, (180 - ang) / 2.0, ang, ", ".join(fl(x) for x in (P.x, P.y, P.z)))}
        # trim: cut member at the face of other nearest the member's start (butt joint)
        cand = [f for f in b.Shape.Faces if f.Surface.__class__.__name__ == "Plane" and
                abs(f.normalAt(0, 0).dot(da)) > 0.7]
        if not cand:
            _fail("%s has no flat face across %s" % (b.Label, a.Label), "trim against a member with flat sides")
        face = min(cand, key=lambda f: (f.CenterOfMass - ca).dot(-da) if (f.CenterOfMass - ca).dot(-da) > 0 else 1e18)
        fn = face.normalAt(0, 0)
        if fn.dot(da) < 0:
            fn = -fn
        sa = extended(a, ca, ua, da).common(_halfspace(face.CenterOfMass, fn, big))
        if not sa.Solids:
            _fail("trimming left nothing of %s" % a.Label, "pick the member that runs into the other")
        na = _replace(d, a, sa.Solids[0] if len(sa.Solids) == 1 else sa, "uncut")
        return {"id": na.Label, "summary": "trimmed %s to the face of %s (butt joint); new length %s" % (
            na.Label, b.Label, fl(_member_axis(na.Shape)[3] - _member_axis(na.Shape)[2]))}
    mem = _refs(refs, "refs") if refs else _frame_members(d)
    if not mem:
        _fail("no frame members found", "make some with steel_frame or frame_edit action=tslot, or give refs=")
    rows = []
    for o in mem:
        c, u, lo, hi = _member_axis(o.Shape)
        angs = []
        for end in (lo, hi):
            ends = [f for f in o.Shape.Faces if f.Surface.__class__.__name__ == "Plane" and
                    abs((f.CenterOfMass - c).dot(u) - end) < max(5.0, (hi - lo) * 0.05) and
                    abs(f.normalAt(0, 0).dot(u)) > 0.3]
            if ends:
                f = max(ends, key=lambda x: x.Area)
                angs.append(round(math.degrees(math.acos(min(1.0, abs(f.normalAt(0, 0).dot(u))))), 1))
            else:
                angs.append(0.0)
        rows.append((_profile_name(o), round(hi - lo, 1), angs[0], angs[1], o))
    groups = {}
    for pn, L, a0, a1, o in rows:
        groups.setdefault((pn, L, tuple(sorted((a0, a1)))), []).append(o)
    items = sorted(groups.items(), key=lambda kv: (kv[0][0], -kv[0][1]))
    path = _out(csv, "frame cut list", ".csv")
    import csv as _csv
    with open(path, "w", newline="") as fh:
        wr = _csv.writer(fh)
        wr.writerow(["item", "profile", "length_mm", "end_cut_1_deg", "end_cut_2_deg", "qty", "members"])
        for i, ((pn, L, (e1, e2)), os_) in enumerate(items):
            wr.writerow([i + 1, pn, "%.1f" % L, e1, e2, len(os_), " ".join(x.Label for x in os_)])
    nb = 0
    if _flag(balloons, "balloons"):
        import Draft
        g = d.addObject("App::DocumentObjectGroup", "Balloons")
        _label(g, name, "frame balloons")
        for i, (_k, os_) in enumerate(items):
            for o in os_:
                bb = o.Shape.BoundBox
                t = Draft.make_text([str(i + 1)], Vector(bb.Center.x, bb.Center.y, bb.ZMax + 20))
                t.Label = "balloon %d %s" % (i + 1, o.Label)
                g.addObject(t)
                nb += 1
    total = sum(r[1] for r in rows)
    return {"id": os.path.basename(path), "csv": path, "items": len(items), "members": len(rows),
            "summary": "frame cut list: %d members in %d items, %s in total; %s%s -> %s" % (
                len(rows), len(items), fl(total), "; ".join("#%d %d x %s %s (cuts %g/%g deg)" % (
                    i + 1, len(os_), pn, fl(L), e1, e2) for i, ((pn, L, (e1, e2)), os_) in enumerate(items[:8])),
                ("; %d balloons placed" % nb) if nb else "", path)}


# ================================================================================================ sheet metal
SM_ACTIONS = ("hem", "relief", "corner_relief", "cutout", "form", "from_solid", "fold")
DOCS["sheet_metal_feature"] = {
    "action": "hem (fold an edge back on itself), relief (round bend reliefs at the ends of every bend), "
              "corner_relief (hole where two bends meet at a corner), cutout (rectangle/circle/outline cut straight "
              "through, across bends), form (dimple, emboss, louvre pressed into a face), from_solid (turn a solid "
              "box into a sheet-metal part, open faces removed), fold (bend a flat sheet along a line)",
    "on": "the sheet-metal object (from sheet_metal) or, for from_solid, a solid",
    "edge": "hem: front, back, left, right or EdgeN (like sheet_metal flange)",
    "width": "hem: hem length (default 8mm); relief/corner_relief: relief size (default 2x thickness); "
             "cutout: rectangle width; form: tool size",
    "depth": "cutout: rectangle depth; form: press depth (default 2x thickness)",
    "hem_type": "hem: flat, open, teardrop, rolled",
    "at": "cutout/form: centre 'x,y' on the face (default the face centre)",
    "diameter": "cutout: a circle of this diameter instead of a rectangle",
    "outline": "cutout: polygon 'x,y; x,y; ...' instead of a rectangle",
    "shape": "form: dimple (round), emboss (rectangle), louvre (long rounded bump)",
    "faces": "from_solid: faces to leave open (default top); cutout/form: the face (default the largest flat face)",
    "thickness": "from_solid: sheet thickness (default 1.5mm)",
    "radius": "from_solid / fold / hem: bend radius (default = thickness)",
    "line": "fold: the bend line 'x,y; x,y' on the sheet's top face",
    "angle": "fold: bend angle (default 90deg)",
    "name": "label",
    "example": "sheet_metal_feature action=hem on=Flange edge=back ; sheet_metal_feature action=cutout on=Flange "
               "diameter=10mm ; sheet_metal_feature action=from_solid on=Box faces=top thickness=1.5mm",
}


def _sm(name):
    try:
        return __import__(name)
    except Exception as e:
        _fail("the SheetMetal add-on does not load (%s)" % e, "install 'SheetMetal' from the Addon Manager")


def _sm_thickness(o):
    for p in ("Thickness", "thickness"):
        v = getattr(o, p, None)
        if v is not None:
            return float(getattr(v, "Value", v))
    base = getattr(o, "baseObject", None)
    if base:
        return _sm_thickness(base[0] if isinstance(base, tuple) else base)
    sh = o.Shape
    fs = [f for f in sh.Faces if f.Surface.__class__.__name__ == "Plane"]
    big = max(fs, key=lambda f: f.Area)
    n = big.normalAt(0, 0)
    ds = [abs((f.CenterOfMass - big.CenterOfMass).dot(n)) for f in fs if abs(abs(f.normalAt(0, 0).dot(n)) - 1) < 1e-6
          and f is not big]
    ds = [x for x in ds if x > 1e-6]
    return min(ds) if ds else 1.0


def _big_face(sh, spec=None, o=None):
    if spec:
        return _faces(o, spec, "faces")[0]
    fs = [(round(f.Area, 3), f.normalAt(0, 0).z, i) for i, f in enumerate(sh.Faces)
          if f.Surface.__class__.__name__ == "Plane"]
    if not fs:
        _fail("no flat face", "use a sheet-metal part")
    return "Face%d" % (max(fs)[2] + 1)     # the largest, upward-facing one first


@tool("sheet_metal_feature", "Sheet-metal features (SheetMetal add-on): action=hem edge | relief | corner_relief | "
      "cutout (rect/circle/outline, through bends) | form shape=dimple|emboss|louvre | from_solid (box -> sheet) | "
      "fold line=... angle")
def sheet_metal_feature(action, on, edge="front", width=None, depth=None, hem_type="flat", at=None, diameter=None,
                        outline=None, shape="dimple", faces=None, thickness="1.5mm", radius=None, line=None,
                        angle="90deg", name=None):
    d = _doc()
    act = _choice(action, SM_ACTIONS, "action")
    src = _solid(on, "on")
    sh = src.Shape
    if act == "from_solid":
        M = _sm("SheetMetalFromSolid")
        T = _len(thickness, "thickness")
        open_f = _faces(src, faces or "top", "faces")
        o = d.addObject("Part::FeaturePython", "FromSolid")
        M.SMFromSolid(o, src, open_f)
        o.Thickness = T
        o.Radius = _len(radius, "radius") if radius else T
        _label(o, name, "%s sheet" % src.Label)
        d.recompute()
        if o.Shape.isNull() or not o.Shape.Solids:
            _fail("could not turn %s into sheet metal" % src.Label, "use a box-like solid with flat sides")
        _hide(src)
        return {"id": o.Label, "summary": "%s turned into %s sheet metal (%s open, bend radius %s): %.1f cm3 of "
                "sheet" % (src.Label, fl(T), ",".join(open_f), fl(o.Radius.Value), o.Shape.Volume / 1000.0)}
    T = _sm_thickness(src)
    if act == "hem":
        M = _sm("SheetMetalHem")
        e = str(edge).strip().lower()
        if re.match(r"^edge\d+$", e):
            en = "Edge" + e[4:]
            if int(e[4:]) > len(sh.Edges):
                _fail("%s has %d edges" % (src.Label, len(sh.Edges)), "use front/back/left/right")
        elif e in ("front", "back", "left", "right"):
            nv = {"front": Vector(0, -1, 0), "back": Vector(0, 1, 0), "left": Vector(-1, 0, 0),
                  "right": Vector(1, 0, 0)}[e]
            cands = []
            for zt in (sh.BoundBox.ZMin + T, sh.BoundBox.ZMax):     # the base plate's top first
                cands = [(ed.CenterOfMass.dot(nv), ed.Length, i) for i, ed in enumerate(sh.Edges)
                         if ed.Curve.__class__.__name__ == "Line" and abs(ed.Curve.Direction.dot(nv)) < 1e-6 and
                         abs(ed.Curve.Direction.z) < 1e-6 and abs(ed.CenterOfMass.z - zt) < 1e-3]
                if cands:
                    break
            if not cands:
                _fail("no straight top edge on the %s side" % e, "give EdgeN")
            en = "Edge%d" % (max(cands, key=lambda c: (round(c[0], 3), c[1]))[2] + 1)
        else:
            _fail("cannot read edge %r" % edge, "front, back, left, right or EdgeN")
        o = d.addObject("Part::FeaturePython", "Hem")
        M.SMHem(o, src, [en])
        o.HemType = _choice(hem_type, ("flat", "open", "teardrop", "rolled"), "hem_type").capitalize()
        o.width = _len(width, "width") if width else 8.0
        if radius:
            o.radius = _len(radius, "radius")
        _label(o, name, "Hem")
        d.recompute()
        if o.Shape.isNull() or not o.Shape.isValid() or o.Shape.Volume <= sh.Volume + 1e-6:
            d.removeObject(o.Name)
            _fail("the hem could not be made on %s" % en, "try another edge (an outer edge of a flat wall)")
        _hide(src)
        return {"id": o.Label, "edge": en, "summary": "%s hem %s long on %s of %s (sheet %s)" % (
            o.HemType.lower(), fl(o.width.Value), en, src.Label, fl(T))}
    if act in ("relief", "corner_relief"):
        bends = [f for f in sh.Faces if f.Surface.__class__.__name__ == "Cylinder"]
        if not bends:
            _fail("%s has no bends" % src.Label, "add a flange first (sheet_metal action=flange)")
        size = _len(width, "width") if width else 2 * T
        tools, where = [], []
        if act == "relief":
            seen = []
            for f in bends:
                ax, c0 = Vector(f.Surface.Axis).normalize(), f.Surface.Center
                pr = [(v.Point - c0).dot(ax) for v in f.Vertexes]
                for t in (min(pr), max(pr)):
                    p = c0 + ax * t
                    if any((p - q).Length < size for q in seen):
                        continue
                    seen.append(p)
                    reach = 2 * (f.Surface.Radius + T) + size
                    tools.append(Part.makeCylinder(size / 2.0, 2 * reach, p - Vector(0, 0, reach), Vector(0, 0, 1)))
            where = "%d bend ends" % len(seen)
        else:
            axes = [(Vector(f.Surface.Axis).normalize(), f.Surface.Center) for f in bends]
            for i in range(len(axes)):
                for k in range(i + 1, len(axes)):
                    (ua, pa), (ub, pb) = axes[i], axes[k]
                    w = ua.cross(ub)
                    if w.Length < 0.5:
                        continue
                    t = (pb - pa).dot(ub.cross(w)) / ua.dot(ub.cross(w))
                    p = pa + ua * t
                    if any((p - q).Length < size for q in where):
                        continue
                    where.append(p)
                    tools.append(Part.makeCylinder(size / 2.0 + T, 10 * T + 4 * size, p - w.normalize() *
                                                   (5 * T + 2 * size), w.normalize()))
            if not where:
                _fail("no corner where two bends meet on %s" % src.Label, "corner reliefs need two flanges at 90 deg "
                                                                          "on neighbouring edges")
            where = "%d corner(s)" % len(where)
        cut = sh.cut(Part.makeCompound(tools))
        if abs(cut.Volume - sh.Volume) < 1e-6:
            _fail("the reliefs missed %s" % src.Label, "give a bigger width=")
        o = _replace(d, src, cut, "before relief")
        return {"id": o.Label, "summary": "%s %s at %s of %s (removed %.1f mm3)" % (
            fl(size), "bend reliefs" if act == "relief" else "corner reliefs", where, o.Label, sh.Volume - cut.Volume)}
    if act == "cutout":
        M = _sm("ExtrudedCutout")
        fname = _big_face(sh, faces, src)
        f = sh.getElement(fname)
        n = f.normalAt(0, 0)
        c = units.point(at) if at is not None else f.CenterOfMass
        if at is not None and len(str(at).split(",")) < 3:
            c = Vector(c.x, c.y, f.CenterOfMass.z)
        import Sketcher
        sk = d.addObject("Sketcher::SketchObject", "CutoutSketch")
        rot = FreeCAD.Rotation(Vector(0, 0, 1), n)
        sk.Placement = FreeCAD.Placement(f.CenterOfMass, rot)
        inv = sk.Placement.inverse()
        if diameter is not None:
            sk.addGeometry(Part.Circle(inv.multVec(c), Vector(0, 0, 1), _len(diameter, "diameter") / 2.0))
            what = "%s round" % fl(_len(diameter, "diameter"))
        else:
            if outline is not None:
                pts = [inv.multVec(p) for p in _points(outline)]
            else:
                w_, h_ = _len(width or "20mm", "width"), _len(depth or width or "20mm", "depth")
                lc = inv.multVec(c)
                pts = [lc + Vector(-w_ / 2, -h_ / 2, 0), lc + Vector(w_ / 2, -h_ / 2, 0), lc + Vector(w_ / 2, h_ / 2, 0),
                       lc + Vector(-w_ / 2, h_ / 2, 0)]
            pts = [Vector(p.x, p.y, 0) for p in pts]
            for a, b in zip(pts, pts[1:] + pts[:1]):
                sk.addGeometry(Part.LineSegment(a, b))
            what = "%d-sided" % len(pts)
        _hide(sk)
        o = d.addObject("Part::FeaturePython", "Cutout")
        M.ExtrudedCutout(o, sk, (src, [fname]))
        _label(o, name, "Cutout")
        d.recompute()
        if o.Shape.isNull() or o.Shape.Volume >= sh.Volume - 1e-6:
            d.removeObject(o.Name)
            d.removeObject(sk.Name)
            _fail("the cutout missed %s" % src.Label, "put at= on the part's face")
        _hide(src)
        return {"id": o.Label, "summary": "%s cutout through %s (removed %.1f mm3, cuts across bends too)" % (
            what, src.Label, sh.Volume - o.Shape.Volume)}
    if act == "form":
        M = _sm("SheetMetalFormingCmd")
        fname = _big_face(sh, faces, src)
        f = sh.getElement(fname)
        n = f.normalAt(0, 0)
        c = units.point(at) if at is not None else f.CenterOfMass
        if at is not None and len(str(at).split(",")) < 3:
            c = Vector(c.x, c.y, f.CenterOfMass.z)
        kind = _choice(shape, ("dimple", "emboss", "louvre"), "shape")
        sz = _len(width, "width") if width else 15.0
        dp = _len(depth, "depth") if depth else (sz / 2.0 if kind == "dimple" else 2 * T)
        u = n.cross(Vector(1, 0, 0)) if abs(n.x) < 0.9 else n.cross(Vector(0, 1, 0))
        u.normalize()
        w = n.cross(u)
        top = _halfspace(c, n, 4 * sz)     # geometry built in place: the forming code dislikes moved tools
        if kind == "dimple":
            R = sz / 2.0
            dp = min(dp, R)
            tool_ = Part.makeSphere(R, c + n * (dp - R)).common(top)
        elif kind == "emboss":
            tool_ = Part.makeBox(sz * 0.6, sz, dp, c - u * (sz * 0.3) - w * (sz / 2), n)
            tool_ = tool_.common(top)
            try:
                tool_ = tool_.makeFillet(min(dp, sz * 0.25) * 0.9, [e for e in tool_.Edges
                                                                     if (e.CenterOfMass - c).dot(n) > dp - 1e-6])
            except Part.OCCError:
                pass
        else:
            tool_ = Part.makeCylinder(dp, sz, c - w * (sz / 2), w).common(top)
        to = d.addObject("Part::Feature", "FormTool")
        to.Shape = tool_
        to.Label = "%s form tool" % kind
        tf = [i for i, ff in enumerate(tool_.Faces) if ff.Surface.__class__.__name__ == "Plane" and
              abs(ff.normalAt(0, 0).dot(n) + 1) < 1e-6]
        if not tf:
            d.removeObject(to.Name)
            _fail("could not build the %s tool" % kind, "try another width/depth")
        o = d.addObject("Part::FeaturePython", "Form")
        M.SMBendWall(o, src, [fname], to, ["Face%d" % (tf[0] + 1)])
        _label(o, name, kind.capitalize())
        _hide(to)
        d.recompute()
        if o.Shape.isNull() or not o.Shape.isValid() or abs(o.Shape.Volume - sh.Volume) < 1e-6:
            d.removeObject(o.Name)
            d.removeObject(to.Name)
            _fail("the %s could not be pressed into %s" % (kind, src.Label), "use a smaller width/depth, away from "
                                                                            "edges and bends")
        _hide(src)
        return {"id": o.Label, "summary": "%s %s wide, %s deep pressed into %s of %s" % (
            kind, fl(sz), fl(dp), fname, src.Label)}
    M = _sm("SheetMetalFoldCmd")
    if line is None:
        _fail("fold needs line='x,y; x,y' across the sheet", "e.g. line='50mm,0; 50mm,60mm'")
    pts = _points(line)
    fname = _big_face(sh, faces, src)
    f = sh.getElement(fname)
    z = f.CenterOfMass.z
    import Sketcher
    sk = d.addObject("Sketcher::SketchObject", "BendLine")
    sk.Placement = FreeCAD.Placement(Vector(0, 0, z), FreeCAD.Rotation())
    sk.addGeometry(Part.LineSegment(Vector(pts[0].x, pts[0].y, 0), Vector(pts[1].x, pts[1].y, 0)))
    _hide(sk)
    o = d.addObject("Part::FeaturePython", "Fold")
    M.SMFoldWall(o, src, [fname], sk)
    o.angle = units.angle(angle)
    o.radius = _len(radius, "radius") if radius else T
    _label(o, name, "Fold")
    d.recompute()
    if o.Shape.isNull() or not o.Shape.isValid() or abs(o.Shape.BoundBox.ZLength - sh.BoundBox.ZLength) < 1e-3:
        d.removeObject(o.Name)
        d.removeObject(sk.Name)
        _fail("the sheet could not be folded on that line", "the line must cross the flat sheet from edge to edge")
    _hide(src)
    return {"id": o.Label, "summary": "%s folded %g deg along the line (%s) with bend radius %s; now %s high" % (
        src.Label, o.angle.Value, line, fl(o.radius.Value), fl(o.Shape.BoundBox.ZLength))}


# ================================================================================================ pipe fittings
FITTINGS = ("valve", "ball_valve", "gate_valve", "butterfly_valve", "flange", "reducer", "cap", "ubolt", "tank", "bom")
DOCS["pipe_fitting"] = {
    "kind": "valve / ball_valve / gate_valve / butterfly_valve (in line, the pipe is cut for it), flange (at a pipe end, "
            "or a flange pair mid-run), reducer (at a pipe end, to size=), cap (closes a pipe end), ubolt (clamp + base "
            "plate), tank (vertical or horizontal vessel), bom (pipe lengths, fittings and counts -> CSV)",
    "on": "the pipe piece (from the pipe tool) or a pipe run group; bom: the run group (default every pipe)",
    "at": "point on the pipe 'x,y,z' (default: the free end nearest the run's start for end fittings, the middle "
          "for valves); tank: its base centre",
    "size": "reducer: the smaller size (DN32 or 42mm); tank: diameter",
    "length": "tank: shell length (default 2x diameter); reducer: cone length",
    "orientation": "tank: vertical (default) or horizontal (along x)",
    "csv": "bom: CSV path (default next to the model)",
    "name": "label",
    "example": "pipe_fitting kind=ball_valve on='pipe 1' ; pipe_fitting kind=flange on='pipe 3' ; pipe_fitting "
               "kind=bom on='Pipe run'",
}


def _dodo_table(name):
    p = os.path.join(FreeCAD.getUserAppDataDir(), "Mod", "dodo", "tablez", name)
    rows = []
    if os.path.exists(p):
        with open(p) as fh:
            rows = list(csv.DictReader(fh, delimiter=";"))
    return rows


def _pipe_geom(o):
    """(axis start, unit dir, length, outside radius, inside radius) of a straight pipe piece."""
    cyl = [f for f in o.Shape.Faces if f.Surface.__class__.__name__ == "Cylinder"]
    if not cyl:
        _fail("%s is not a straight pipe" % o.Label, "pick a straight 'pipe N' piece of a pipe run")
    ro = max(f.Surface.Radius for f in cyl)
    ri = min(f.Surface.Radius for f in cyl)
    f = max(cyl, key=lambda x: x.Surface.Radius)
    u = Vector(f.Surface.Axis).normalize()
    c0 = f.Surface.Center
    pr = [(v.Point - c0).dot(u) for v in o.Shape.Vertexes]
    a = c0 + u * min(pr)
    return a, u, max(pr) - min(pr), ro, (ri if ri < ro - 1e-6 else 0.0)


def _dn_for(od):
    best = None
    for r in _dodo_table("Pipe_SCH-STD.csv"):
        try:
            dv = abs(float(r["OD"]) - od)
        except (KeyError, ValueError):
            continue
        if best is None or dv < best[0]:
            best = (dv, r["PSize"])
    return best[1] if best and best[0] < 1.0 else None


def _fit_obj(d, shape, label, kind, size, color):
    o = d.addObject("Part::Feature", "Fitting")
    o.Shape = shape
    o.Label = label
    for prop, val in (("AIFitting", kind), ("AIFittingSize", size or "")):
        o.addProperty("App::PropertyString", prop, "AI", "pipe fitting")
        setattr(o, prop, val)
    o.addProperty("App::PropertyString", "AIMaterial", "AI", "material")
    o.AIMaterial = "steel"
    vo = getattr(o, "ViewObject", None)
    if vo is not None:
        vo.ShapeColor = color
    return o


@tool("pipe_fitting", "Fittings on a pipe run (dodo tables): kind=valve|ball_valve|gate_valve|butterfly_valve "
      "(in line), flange, reducer, cap, ubolt, tank; kind=bom lists pipe lengths and fittings to CSV")
def pipe_fitting(kind, on=None, at=None, size=None, length=None, orientation="vertical", csv=None, name=None):
    d = _doc()
    k = _choice(kind, FITTINGS, "kind")
    k = "ball_valve" if k == "valve" else k
    if k == "bom":
        items = []
        objs = [o for o in (_obj(on).Group if on and hasattr(_obj(on), "Group") else d.Objects)]
        pipes, fits = {}, {}
        for o in objs:
            if "AIFitting" in o.PropertiesList:
                key = (o.AIFitting, o.AIFittingSize)
                fits[key] = fits.get(key, 0) + 1
            elif o.Label.startswith(("pipe ", "elbow ", "tee ")) and getattr(o, "Shape", None) is not None:
                kind_ = o.Label.split()[0]
                try:
                    _a, _u, L, ro, _ri = _pipe_geom(o) if kind_ == "pipe" else (None, None, 0.0, max(
                        f.Surface.Radius for f in o.Shape.Faces if hasattr(f.Surface, "Radius")), 0)
                except Exception:
                    continue
                sz = _dn_for(2 * ro) or fl(2 * ro)
                p = pipes.setdefault((kind_, sz), [0, 0.0])
                p[0] += 1
                p[1] += L
        if not pipes and not fits:
            _fail("no pipes or fittings found", "make a run with the pipe tool first")
        path = _out(csv, "pipe bom", ".csv")
        import csv as _csv
        with open(path, "w", newline="") as fh:
            wr = _csv.writer(fh)
            wr.writerow(["item", "size", "qty", "length_mm"])
            for (kd, sz), (n, L) in sorted(pipes.items()):
                wr.writerow([kd, sz, n, "%.0f" % L if kd == "pipe" else ""])
                items.append("%s %s: %d%s" % (kd, sz, n, (" (%s)" % fl(L)) if kd == "pipe" else ""))
            for (kd, sz), n in sorted(fits.items()):
                wr.writerow([kd, sz, n, ""])
                items.append("%s %s: %d" % (kd.replace("_", " "), sz, n))
        return {"id": os.path.basename(path), "csv": path, "rows": len(items),
                "summary": "pipe BOM (%d lines): %s -> %s" % (len(items), "; ".join(items), path)}
    if k == "tank":
        if at is None or size is None:
            _fail("tank needs at='x,y,z' and size=<diameter>", "e.g. pipe_fitting kind=tank at=0,0,0 size=1.2m")
        D = _len(size, "size")
        L = _len(length, "length") if length else 2 * D
        ori = _choice(orientation, ("vertical", "horizontal"), "orientation")
        p = units.point(at)
        ax = Vector(0, 0, 1) if ori == "vertical" else Vector(1, 0, 0)
        shell = Part.makeCylinder(D / 2, L, p, ax)
        bottom = Part.makeSphere(D / 2, p).common(Part.makeCylinder(D / 2, D / 4, p - ax * (D / 4), ax))
        top = Part.makeSphere(D / 2, p + ax * L).common(Part.makeCylinder(D / 2, D / 4, p + ax * L, ax))
        body = shell.fuse([bottom, top]).removeSplitter()
        o = _fit_obj(d, body, name or "Tank", "tank", "%s x %s" % (fl(D), fl(L)), (0.8, 0.82, 0.85))
        vol = body.Volume / 1e9
        return {"id": o.Label, "summary": "%s tank %s dia x %s shell with dished heads at (%s): about %.0f litres" % (
            ori, fl(D), fl(L), ", ".join(fl(x) for x in (p.x, p.y, p.z)), vol * 1000.0)}
    if not on:
        _fail("%s needs on=<pipe piece>" % k, "e.g. on='pipe 1' (a straight piece of a pipe run)")
    pipe = _solid(on, "on")
    a, u, L, ro, ri = _pipe_geom(pipe)
    od = 2 * ro
    dn = _dn_for(od) or "OD%g" % round(od, 1)
    if at is not None:
        q = units.point(at)
        s = (q - a).dot(u)
        if (a + u * s - q).Length > ro * 1.5 or not -1 <= s <= L + 1:
            _fail("(%s) is not on %s" % (at, pipe.Label), "give a point on the pipe's centre line")
    else:
        s = L / 2.0 if k.endswith("valve") or k == "ubolt" else L
    end = s <= 1.0 or s >= L - 1.0
    c = a + u * max(0.0, min(L, s))
    out_dir = u if s >= L / 2 else -u
    if k.endswith("valve"):
        rows = {"ball_valve": "Valve_ball.csv", "butterfly_valve": "Valve_butterfly.csv",
                "gate_valve": "Valve_globePN16.csv"}[k]
        row = next((r for r in _dodo_table(rows) if r.get("PSize") == dn), None)
        H = float(row["H"]) * 2 if row and row.get("H") else od * 1.6
        body_d = float(row["OD"]) if row and row.get("OD") else od * 1.5
        if k == "butterfly_valve":
            H = max(H / 2, od * 0.5)
        if L - 2 < H:
            _fail("%s is too short (%s) for a %s valve %s long" % (pipe.Label, fl(L), dn, fl(H)),
                  "use a longer straight piece")
        s = max(H / 2 + 1, min(L - H / 2 - 1, s))
        c = a + u * s
        gap = Part.makeCylinder(ro + 0.5, H, c - u * (H / 2), u)
        newp = pipe.Shape.cut(gap)
        st = c - u * (H / 2)
        if k == "ball_valve":
            body = Part.makeCylinder(od * 0.65, H, st, u).fuse(Part.makeSphere(body_d * 0.6, c))
        elif k == "gate_valve":
            body = Part.makeCylinder(od * 0.65, H, st, u).fuse(
                Part.makeCylinder(od * 0.45, od * 1.2, c, Vector(0, 0, 1) if abs(u.z) < 0.9 else Vector(1, 0, 0)))
        else:
            body = Part.makeCylinder(body_d / 2 + od * 0.2, H, st, u)
        up = Vector(0, 0, 1) if abs(u.z) < 0.9 else Vector(1, 0, 0)
        stem = Part.makeCylinder(od * 0.08, od * (1.0 if k != "gate_valve" else 1.9), c, up)
        handle = (Part.makeBox(od * 1.6, od * 0.12, od * 0.06, c + up * od * 1.0 - Vector(od * 0.2, od * 0.06, 0))
                  if k != "gate_valve" else Part.makeTorus(od * 0.5, od * 0.05, c + up * od * 1.9, up))
        bore = Part.makeCylinder(ri if ri > 0 else ro * 0.8, H + 2, st - u, u)
        shape = body.fuse([stem, handle]).cut(bore).removeSplitter()
        np_ = _replace(d, pipe, newp, "before valve")
        o = _fit_obj(d, shape, name or "%s %s" % (k.replace("_", " "), dn), k, dn, (0.75, 0.15, 0.12))
        for g in pipe.InList:
            if g.isDerivedFrom("App::DocumentObjectGroup"):
                g.addObject(o)
                g.addObject(np_)
        return {"id": o.Label, "summary": "%s %s (%s long) in %s at %s along it; the pipe is cut for it" % (
            k.replace("_", " "), dn, fl(H), np_.Label, fl(s))}
    if k == "flange":
        row = next((r for r in _dodo_table("Flange_DIN-PN16.csv") if r.get("PSize") == dn), None)
        D = float(row["D"]) if row else od * 2.2
        t = float(row["t"]) if row else max(12.0, od * 0.2)
        nb = int(float(row["n"])) if row else 4
        dfc = float(row["df"]) if row else (od + D) / 2
        fb = float(row["f"]) if row else max(10.0, od * 0.15)
        def one(p0, dirn):
            disc = Part.makeCylinder(D / 2, t, p0, dirn).cut(Part.makeCylinder(ro + 0.2, t + 2, p0 - dirn, dirn))
            rad = dirn.cross(Vector(0, 0, 1) if abs(dirn.z) < 0.9 else Vector(1, 0, 0)).normalize()
            holes = []
            for i in range(nb):
                hv = FreeCAD.Rotation(dirn, 360.0 * i / nb).multVec(rad) * (dfc / 2)
                holes.append(Part.makeCylinder(fb / 2, t + 2, p0 + hv - dirn, dirn))
            return disc.cut(Part.makeCompound(holes))
        if end:
            pe = a + u * L if out_dir == u else a
            shape = one(pe - out_dir * t, out_dir)
            what = "at the end of %s" % pipe.Label
        else:
            shape = one(c - u * t, u).fuse(one(c, u))
            what = "pair at %s along %s" % (fl(s), pipe.Label)
        o = _fit_obj(d, shape, name or "flange %s" % dn, "flange", dn + " PN16", (0.6, 0.6, 0.62))
        return {"id": o.Label, "summary": "PN16 flange %s (%s dia, %s thick, %d bolts) %s" % (
            dn, fl(D), fl(t), nb, what)}
    if k in ("reducer", "cap"):
        if not end:
            _fail("a %s goes on a pipe end" % k, "leave at= empty (the far end) or give an end point")
        pe = a + u * L if out_dir == u else a
        if k == "cap":
            dome = Part.makeSphere(ro, pe).common(Part.makeCylinder(ro, ro, pe, out_dir))
            if ri > 0:
                dome = dome.cut(Part.makeSphere(ri, pe))
            o = _fit_obj(d, dome, name or "cap %s" % dn, "cap", dn, (0.55, 0.57, 0.6))
            return {"id": o.Label, "summary": "dished cap %s on the end of %s" % (dn, pipe.Label)}
        if size is None:
            _fail("reducer needs size= (the smaller pipe)", "e.g. size=DN32 or size=42mm")
        sk = str(size).strip().upper()
        tab = {r["PSize"]: r for r in _dodo_table("Pipe_SCH-STD.csv")}
        od2 = float(tab[sk]["OD"]) if sk in tab else _len(size, "size")
        if od2 >= od:
            _fail("reducer size %s is not smaller than %s" % (fl(od2), dn), "give a smaller size")
        H = _len(length, "length") if length else max(38.0, (od - od2) * 2.5)
        wt = ro - ri if ri > 0 else od * 0.06
        outer = Part.makeCone(ro, od2 / 2, H, pe, out_dir)
        inner = Part.makeCone(max(ro - wt, 0.1), max(od2 / 2 - wt, 0.05), H + 0.02, pe - out_dir * 0.01, out_dir)
        o = _fit_obj(d, outer.cut(inner), name or "reducer %s x %s" % (dn, sk), "reducer", "%s x %s" % (dn, sk),
                     (0.55, 0.57, 0.6))
        return {"id": o.Label, "summary": "concentric reducer %s -> %s (%s long) on the end of %s" % (
            dn, sk if sk in tab else fl(od2), fl(H), pipe.Label)}
    row = next((r for r in _dodo_table("Clamp_DIN-UBolt.csv") if r.get("PSize") == dn), None)
    rod = float(row["d"]) if row else max(8.0, od * 0.12)
    down = Vector(0, 0, -1) if abs(u.z) < 0.9 else Vector(1, 0, 0)
    side = u.cross(down).normalize()
    R = ro + rod / 2 + 0.5
    arc = Part.makeTorus(R, rod / 2, c, u).common(_halfspace(c, -down, 4 * R))
    legs = [Part.makeCylinder(rod / 2, ro + rod * 3, c + side * sgn * R, down) for sgn in (-1, 1)]
    pc = c + down * (ro + rod * 2)
    plate = Part.Face(Part.makePolygon([pc + side * (R + 3 * rod) + u * 2 * rod, pc - side * (R + 3 * rod) + u * 2 * rod,
                                        pc - side * (R + 3 * rod) - u * 2 * rod, pc + side * (R + 3 * rod) - u * 2 * rod,
                                        pc + side * (R + 3 * rod) + u * 2 * rod])).extrude(down * rod)
    o = _fit_obj(d, arc.fuse(legs + [plate]).removeSplitter(), name or "U-bolt %s" % dn, "ubolt", dn, (0.4, 0.4, 0.42))
    return {"id": o.Label, "summary": "U-bolt M%g clamp with base plate around %s at %s along it" % (
        round(rod), pipe.Label, fl(s))}


# ================================================================================================ wood joinery
JOINERY = ("mortise_tenon", "roundover", "cove", "chamfer", "rabbet", "edge_band", "grain")
DOCS["wood_joinery"] = {
    "kind": "mortise_tenon (rail end into a leg: tenon on part, mortise cut in other), roundover / cove / chamfer / "
            "rabbet (router edge profiles), edge_band (veneer strips on edges), grain (record grain direction)",
    "part": "the board (mortise_tenon: the rail that gets the tenon)",
    "other": "mortise_tenon: the leg/stile that gets the mortise (the rail's end must touch it)",
    "edges": "router profiles: edges as EdgeN list, or top / bottom (all edges of that face), all; edge_band: faces "
             "as front, back, left, right or FaceN",
    "size": "router: radius / chamfer size / rabbet width (default 6mm); edge_band: band thickness (default 1mm)",
    "depth": "rabbet depth; mortise_tenon: tenon length (default 2/3 of the other's depth)",
    "thickness": "mortise_tenon: tenon thickness (default 1/3 of the rail)",
    "shoulder": "mortise_tenon: shoulder on each side of the tenon width (default 10mm)",
    "direction": "grain: along x, y or z (default the longest side)",
    "name": "label",
    "example": "wood_joinery kind=mortise_tenon part=Rail other=Leg ; wood_joinery kind=roundover part=Top "
               "edges=top size=6mm ; wood_joinery kind=edge_band part=Shelf edges=front",
}


def _edges_spec(o, spec):
    sh = o.Shape
    s = str(spec or "top").strip().lower()
    if s == "all":
        return list(range(len(sh.Edges)))
    if s in ("top", "bottom"):
        f = _faces(o, s, "edges")[0]
        fe = sh.getElement(f).Edges
        return [i for i, e in enumerate(sh.Edges) if any(e.isSame(x) for x in fe)]
    out = []
    for tok in [t.strip() for t in s.split(",") if t.strip()]:
        m = re.match(r"^edge(\d+)$", tok)
        if not m or not 1 <= int(m.group(1)) <= len(sh.Edges):
            _fail("cannot read edge %r" % tok, "use top, bottom, all or EdgeN (1-%d)" % len(sh.Edges))
        out.append(int(m.group(1)) - 1)
    return out


@tool("wood_joinery", "Woodworking: kind=mortise_tenon part=<rail> other=<leg> | roundover / cove / chamfer / rabbet "
      "(router edge profiles, edges= size=) | edge_band (veneer on edges) | grain (direction)")
def wood_joinery(kind, part, other=None, edges=None, size="6mm", depth=None, thickness=None, shoulder="10mm",
                 direction=None, name=None):
    d = _doc()
    k = _choice(kind, JOINERY, "kind")
    o = _solid(part)
    sh = o.Shape
    if k == "grain":
        bb = sh.BoundBox
        L = {"x": bb.XLength, "y": bb.YLength, "z": bb.ZLength}
        g = _choice(direction, ("x", "y", "z"), "direction") if direction else max(L, key=L.get)
        if "AIGrain" not in o.PropertiesList:
            o.addProperty("App::PropertyString", "AIGrain", "AI", "wood grain direction")
        o.AIGrain = g
        return {"id": o.Label, "summary": "%s grain runs along %s (%s); cut_list grain=true keeps it" % (
            o.Label, g, fl(L[g]))}
    if k == "mortise_tenon":
        if not other:
            _fail("mortise_tenon needs other=<leg>", "e.g. part=Rail other=Leg")
        b = _solid(other, "other")
        hit = None
        for f in sh.Faces:
            if f.Surface.__class__.__name__ != "Plane":
                continue
            n = f.normalAt(0, 0)
            p = f.CenterOfMass
            if b.Shape.distToShape(Part.Vertex(p))[0] < 1e-3 and b.Shape.isInside(p + n * 0.5, 1e-6, True):
                hit = (f, n)
                break
        if hit is None:
            _fail("the end of %s does not touch %s" % (o.Label, b.Label), "butt the rail's end face against the leg")
        f, n = hit
        es = [e for e in f.Edges if e.Curve.__class__.__name__ == "Line"]
        if len(es) < 4:
            _fail("the rail end is not rectangular", "mortise and tenon needs a square-cut rail end")
        e1 = max(es, key=lambda e: e.Length)
        u = Vector(e1.Curve.Direction).normalize()
        v = n.cross(u).normalize()
        W = max(abs((x.Point - f.CenterOfMass).dot(u)) for x in f.Vertexes) * 2
        Hh = max(abs((x.Point - f.CenterOfMass).dot(v)) for x in f.Vertexes) * 2
        sd = _len(shoulder, "shoulder", positive=False)
        tw = W - 2 * sd
        tt = _len(thickness, "thickness") if thickness else Hh / 3.0
        bb = b.Shape.BoundBox
        span = abs(n.x) * bb.XLength + abs(n.y) * bb.YLength + abs(n.z) * bb.ZLength
        tl = _len(depth, "depth") if depth else span * 2 / 3.0
        if tw <= 0 or tt <= 0 or tt >= Hh or tl >= span:
            _fail("tenon %s x %s x %s does not fit (rail end %s x %s, leg %s deep)" % (
                fl(tw), fl(tt), fl(tl), fl(W), fl(Hh), fl(span)), "smaller shoulder/thickness/depth")
        c = f.CenterOfMass
        corner = c - u * (tw / 2) - v * (tt / 2)
        ten = Part.Face(Part.makePolygon([corner, corner + u * tw, corner + u * tw + v * tt, corner + v * tt,
                                          corner])).extrude(n * tl)
        mort = Part.Face(Part.makePolygon([corner - u * 0.2 - v * 0.2, corner + u * (tw + 0.2) - v * 0.2,
                                           corner + u * (tw + 0.2) + v * (tt + 0.2), corner - u * 0.2 + v * (tt + 0.2),
                                           corner - u * 0.2 - v * 0.2])).extrude(n * (tl + 1.0))
        na = _replace(d, o, sh.fuse(ten).removeSplitter(), "before tenon")
        nb = _replace(d, b, b.Shape.cut(mort), "before mortise")
        return {"id": na.Label, "summary": "tenon %s wide x %s thick x %s long on %s, matching mortise cut in %s "
                "(0.2 mm glue clearance)" % (fl(tw), fl(tt), fl(tl), na.Label, nb.Label)}
    if k == "edge_band":
        fs = _faces(o, edges or "front,back,left,right", "edges")
        t = _len(size if size != "6mm" else "1mm", "size")
        bands = []
        for fn in fs:
            f = sh.getElement(fn)
            if f.Surface.__class__.__name__ != "Plane":
                continue
            bands.append(f.extrude(f.normalAt(0, 0) * t))
        if not bands:
            _fail("no flat edge faces to band", "give edges=front,back or FaceN")
        bo = d.addObject("Part::Feature", "EdgeBand")
        bo.Shape = Part.makeCompound(bands)
        _label(bo, name, "%s edge banding" % o.Label)
        bo.addProperty("App::PropertyString", "AIMaterial", "AI", "material")
        bo.AIMaterial = "wood veneer"
        Lb = sum(max(e.Length for e in sh.getElement(fn).Edges) for fn in fs)
        return {"id": bo.Label, "summary": "%s edge banding on %d edge(s) of %s, about %s of tape" % (
            fl(t), len(bands), o.Label, fl(Lb))}
    idx = _edges_spec(o, edges)
    r = _len(size, "size")
    es = [sh.Edges[i] for i in idx]
    if k in ("roundover", "chamfer"):
        try:
            new = sh.makeFillet(r, es) if k == "roundover" else sh.makeChamfer(r, es)
        except Part.OCCError as e:
            _fail("the %s failed (%s)" % (k, e), "use a smaller size= than the board thickness")
    else:
        tools = []
        for e in es:
            if e.Curve.__class__.__name__ != "Line":
                continue
            a_, b_ = e.Vertexes[0].Point, e.Vertexes[-1].Point
            dv = b_ - a_
            if k == "cove":
                tools.append(Part.makeCylinder(r, dv.Length + 0.2, a_ - Vector(dv).normalize() * 0.1, dv))
            else:
                fs_ = [f for f in sh.Faces if any(x.isSame(e) for x in f.Edges)]
                if len(fs_) != 2 or any(f.Surface.__class__.__name__ != "Plane" for f in fs_):
                    continue
                n1, n2 = fs_[0].normalAt(0, 0), fs_[1].normalAt(0, 0)
                rd = _len(depth, "depth") if depth else r
                corner = a_ - n1 * rd - n2 * r
                prof = Part.Face(Part.makePolygon([corner, corner + n2 * (r + 1), corner + n2 * (r + 1) + n1 * (rd + 1),
                                                   corner + n1 * (rd + 1), corner]))
                tools.append(prof.extrude(dv))
        if not tools:
            _fail("no straight edges for the %s" % k, "pick straight edges (EdgeN, top, bottom)")
        new = sh.cut(Part.makeCompound(tools))
    if abs(new.Volume - sh.Volume) < 1e-6:
        _fail("the %s did not change %s" % (k, o.Label), "pick outside edges")
    no = _replace(d, o, new, "before %s" % k)
    return {"id": no.Label, "summary": "%s %s on %d edge(s) of %s (removed %.1f cm3)" % (
        fl(r), k, len(es), no.Label, (sh.Volume - new.Volume) / 1000.0)}


# ================================================================================================ point clouds
DOCS["points_to_mesh"] = {
    "ref": "the point cloud (from points_import)",
    "method": "poisson (closed surface, objects/rooms; default), delaunay (2.5D height field: terrain, floors, "
              "survey points), segment (find planes and cylinders in the scan)",
    "depth": "poisson: octree depth 5-12 (higher = more detail, default 8)",
    "max_edge": "delaunay: drop triangles with edges longer than this (default 5x the average spacing)",
    "count": "segment: how many shapes to find at most (default 6)",
    "shapes": "segment: plane, cylinder or both (default both)",
    "name": "label",
    "example": "points_to_mesh ref=scan method=poisson depth=8 ; points_to_mesh ref=survey method=delaunay ; "
               "points_to_mesh ref=scan method=segment",
}


@tool("points_to_mesh", "Point cloud -> mesh: method=poisson (closed surface) | delaunay (2.5D terrain/floors) | "
      "segment (planes and cylinders found in the scan, as new point groups + fitted shapes)")
def points_to_mesh(ref, method="poisson", depth=8, max_edge=None, count=6, shapes="both", name=None):
    import Mesh
    import Points
    import numpy as np
    d = _doc()
    o = _obj(ref)
    if not hasattr(o, "Points"):
        _fail("%s is not a point cloud" % o.Label, "import one with points_import")
    P = o.Points
    n = P.CountPoints
    if n < 10:
        _fail("%s has only %d points" % (o.Label, n), "need at least 10")
    mt = _choice(method, ("poisson", "delaunay", "segment"), "method")
    A = np.array([[p.x, p.y, p.z] for p in P.Points])
    if mt == "poisson":
        try:
            import ReverseEngineering as RE
        except Exception as e:
            _fail("ReverseEngineering module missing (%s)" % e, "use method=delaunay")
        dp = int(_num(depth, "depth", 4, 12, True))
        try:
            m = RE.poissonReconstruction(P, OctreeDepth=dp)
        except TypeError:
            m = RE.poissonReconstruction(P)
        if m is None or m.CountFacets == 0:
            _fail("Poisson gave no surface", "the cloud may be too sparse or flat; try method=delaunay")
        mo = _new_mesh(d, m, name, "%s mesh" % o.Label)
        _hide(o)
        return {"id": mo.Label, "facets": m.CountFacets, "summary": "Poisson surface from %d points: %d triangles, "
                "%s" % (n, m.CountFacets, "closed" if m.isSolid() else "open")}
    if mt == "delaunay":
        from scipy.spatial import Delaunay
        tri = Delaunay(A[:, :2])
        sp = float(np.sqrt((np.ptp(A[:, 0]) * np.ptp(A[:, 1])) / max(n, 1)))
        me = _len(max_edge, "max_edge") if max_edge else 5 * sp
        facets = []
        for t in tri.simplices:
            pa, pb, pc = A[t[0]], A[t[1]], A[t[2]]
            if max(np.linalg.norm(pa[:2] - pb[:2]), np.linalg.norm(pb[:2] - pc[:2]),
                   np.linalg.norm(pc[:2] - pa[:2])) > me:
                continue
            facets.append([Vector(*pa), Vector(*pb), Vector(*pc)])
        if not facets:
            _fail("all triangles were longer than max_edge %s" % fl(me), "raise max_edge=")
        m = Mesh.Mesh(facets)
        m.harmonizeNormals()
        mo = _new_mesh(d, m, name, "%s surface" % o.Label)
        return {"id": mo.Label, "facets": m.CountFacets, "summary": "2.5D surface from %d points: %d triangles "
                "(edges up to %s), %s x %s" % (n, m.CountFacets, fl(me), fl(m.BoundBox.XLength),
                                                fl(m.BoundBox.YLength))}
    want = _choice(shapes, ("plane", "cylinder", "both"), "shapes")
    from scipy.spatial import cKDTree
    nb = cKDTree(A).query(A, k=min(12, n))[1]
    Nb = A[nb] - A[nb].mean(1, keepdims=True)
    NRM = np.linalg.eigh(np.einsum("nki,nkj->nij", Nb, Nb))[1][:, :, 0]    # PCA normal per point
    left = np.arange(n)
    diag = float(np.linalg.norm(A.max(0) - A.min(0)))
    tol = diag * 0.01
    rng = np.random.default_rng(1)
    found = []
    g = d.addObject("App::DocumentObjectGroup", "Segments")
    _label(g, name, "%s segments" % o.Label)
    for _it in range(int(_num(count, "count", 1, 50, True))):
        if len(left) < max(10, n * 0.03):
            break
        B, NB = A[left], NRM[left]
        best = cyl = None
        if want in ("plane", "both"):
            for _t in range(300):
                s3 = B[rng.choice(len(B), 3, replace=False)]
                nv = np.cross(s3[1] - s3[0], s3[2] - s3[0])
                if np.linalg.norm(nv) < 1e-12:
                    continue
                nv /= np.linalg.norm(nv)
                inl = (np.abs((B - s3[0]) @ nv) < tol) & (np.abs(NB @ nv) > 0.9)
                if best is None or inl.sum() > best[0].sum():
                    best = (inl, nv, s3[0])
        if want in ("cylinder", "both"):
            for _t in range(300):
                i, k = rng.choice(len(B), 2, replace=False)
                ax = np.cross(NB[i], NB[k])
                if np.linalg.norm(ax) < 0.2:
                    continue
                ax /= np.linalg.norm(ax)
                P2 = lambda v: v - np.outer(v @ ax, ax) if v.ndim > 1 else v - (v @ ax) * ax
                pi, pk, ni, nk = P2(B[i]), P2(B[k]), P2(NB[i]), P2(NB[k])
                M_ = np.c_[ni, -nk]
                t_, *_r = np.linalg.lstsq(M_, pk - pi, rcond=None)
                cc = pi + ni * t_[0]
                R = float(np.linalg.norm(pi - cc))
                if not tol < R < diag:
                    continue
                rad = P2(B) - cc
                dist = np.linalg.norm(rad, axis=1)
                inl = (np.abs(dist - R) < tol) & (np.abs(np.einsum("ij,ij->i", NB, rad) / np.maximum(dist, 1e-9)) > 0.8)
                if cyl is None or inl.sum() > cyl[0].sum():
                    cyl = (inl, ax, cc, R)
        use_cyl = cyl is not None and (best is None or cyl[0].sum() > best[0].sum() * 1.2)
        if not use_cyl:
            if best is None or best[0].sum() < max(10, n * 0.03):
                break
            inl = best[0]
            desc = "plane, normal (%.2f, %.2f, %.2f)" % tuple(best[1])
        else:
            if cyl[0].sum() < max(10, n * 0.03):
                break
            inl = cyl[0]
            desc = "cylinder r %s, axis (%.2f, %.2f, %.2f)" % (fl(cyl[3]), *cyl[1])
        pts = B[inl]
        po = d.addObject("Points::Feature", "Segment")
        po.Points = Points.Points([Vector(*p) for p in pts])
        po.Label = "%s segment %d (%s)" % (o.Label, len(found) + 1, desc.split(",")[0])
        g.addObject(po)
        found.append("%s: %d points" % (desc, len(pts)))
        left = left[~inl]
    if not found:
        d.removeObject(g.Name)
        _fail("no plane or cylinder found in %s" % o.Label, "the scan may be too noisy or curved; try "
                                                            "method=poisson")
    return {"id": g.Label, "segments": found, "summary": "%d shapes found in %s (%d of %d points left over): %s" % (
        len(found), o.Label, len(left), n, "; ".join(found))}
