"""Building tools beyond walls: columns, beams, curtain walls, railings, openings, shaped stairs, schedules, Indian
area statements (built-up/carpet/FSI/setbacks), sections at any line, site (terrain, compound wall, features),
quantity takeoff, sun study, textures, light fixtures and Blender walkthroughs."""
import csv
import datetime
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
from .bim import (RISER_MAX, _ccw, _direction, _extent, _footprint, _guard, _join_level, _label, _level,
                  _make_wall, _parent_level, _plan_dist, _points, _segments, _along, _dir, stair_warnings)
from . import finish

fl = units.fmt_len
SQFT = 92903.04
SITE_KINDS = ("terrain", "driveway", "path", "pool", "pool water", "coping", "lawn", "tree", "parking")


def _fail(msg, hint=None):
    raise ToolFailed(msg, hint)


# ------------------------------------------------------------------ helpers

def _pts_any(v, what="at"):
    """One point 'x,y' or several 'x,y; x,y' -> [Vector]."""
    if isinstance(v, (list, tuple)) and v and isinstance(v[0], (int, float)):
        return [units.point(v)]
    if isinstance(v, str) and ";" not in v and "|" not in v and not v.strip().startswith("["):
        return [units.point(v)]
    try:
        return _points(v)
    except ToolFailed:
        if isinstance(v, (list, tuple)) and len(v) == 1:
            return [units.point(v[0])]
        raise ToolFailed("cannot read %s=%r" % (what, v), "one point '2m,3m' or several '0,0; 4m,0; 8m,0'")


def _size2(v, what="size"):
    """'230x450mm', '9x18in', '0.3m x 0.6m', '300' -> (a, b) mm."""
    s = str(v).strip().lower().replace("×", "x").replace("*", "x")
    parts = [p.strip() for p in re.split(r"\s*x\s*", s) if p.strip()]
    if len(parts) == 1:
        parts = parts * 2
    if len(parts) != 2:
        _fail("cannot read %s %r" % (what, v), "give width x depth, e.g. '230x450mm' or '9in x 18in'")
    unit = re.search(r"[a-z'\"]+$", parts[1])
    if unit and not re.search(r"[a-z'\"]", parts[0]):
        parts[0] += unit.group(0)
    a, b = units.length(parts[0]), units.length(parts[1])
    if a <= 0 or b <= 0:
        _fail("%s must be above 0" % what)
    return a, b


def _tag(o, kind, material=None, color=None):
    for prop, val in (("AIBimx", kind), ("AIMaterial", material)):
        if val is None:
            continue
        if prop not in o.PropertiesList:
            o.addProperty("App::PropertyString", prop, "AI", "what this building element is / is made of")
        setattr(o, prop, str(val))
    if color is not None:
        if "AIColor" not in o.PropertiesList:
            o.addProperty("App::PropertyColor", "AIColor", "AI", "colour (also used by headless renders)")
        o.AIColor = tuple(color)
        vo = getattr(o, "ViewObject", None)
        if vo is not None and "ShapeColor" in vo.PropertiesList:
            vo.ShapeColor = tuple(color)


def stair_data(o, riser, tread, width):
    """Riser, tread and width kept on stairs built as solids (bylaw_check reads them)."""
    for prop, val in (("AIRiser", riser), ("AITread", tread), ("AIStairWidth", width)):
        if prop not in o.PropertiesList:
            o.addProperty("App::PropertyLength", prop, "AI", "stair dimension")
        setattr(o, prop, float(val))


def remember(o, args, made=None):
    """Keep the call that built o (and the other objects it made) so edit tools can rebuild it cleanly."""
    import json
    for prop, val in (("AIArgs", {k: v for k, v in args.items() if v is not None}), ("AIMade", made)):
        if val is None:
            continue
        if prop not in o.PropertiesList:
            o.addProperty("App::PropertyString", prop, "AI", "the call that made it / objects made with it")
        setattr(o, prop, json.dumps(val))


def _hide(o):
    o.Visibility = False
    vo = getattr(o, "ViewObject", None)
    if vo is not None:
        vo.Visibility = False


def _struct(d, shape, name, default, ifc, kind, material, lv=None, color=None):
    """Arch Structure holding a ready-made solid (its base is hidden)."""
    b = d.addObject("Part::Feature", "Body")
    b.Shape = shape
    s = Arch.makeStructure(b)
    s.IfcType = ifc
    lbl = _label(s, name, default)
    b.Label = lbl + " body"
    _hide(b)
    _tag(s, kind, material, color)
    _join_level(lv, s)
    return s, lbl


def _part(d, shape, name, default, kind, material, color=None):
    o = d.addObject("Part::Feature", "Site")
    o.Shape = shape
    lbl = _label(o, name, default)
    _tag(o, kind, material, color)
    return o, lbl


def _free_label(d, base):
    n, k = base, 2
    while d.getObjectsByLabel(n):
        n, k = "%s %d" % (base, k), k + 1
    return n


def _next_marks(d, prefix, n):
    used = {o.Label for o in d.Objects}
    out, k = [], 1
    while len(out) < n:
        if "%s%d" % (prefix, k) not in used:
            out.append("%s%d" % (prefix, k))
        k += 1
    return out


def _sq2(mm2):
    return "%.2f m2 (%.0f sq ft)" % (mm2 / 1e6, mm2 / SQFT)


def _lv_default(level, height=None, what="height"):
    lv, z, lh = _level(level)
    h = units.length(height) if height is not None else (lh or units.length(units.default("3000mm", "10ft")))
    if h <= 0:
        _fail("%s must be above 0" % what)
    return lv, (z or 0.0), h


def _face(pts):
    return Part.Face(Part.makePolygon([Vector(p.x, p.y, 0) for p in pts] + [Vector(pts[0].x, pts[0].y, 0)]))


def _levels(d):
    return sorted([o for o in d.Objects if getattr(o, "IfcType", "") == "Building Storey"],
                  key=lambda o: o.Placement.Base.z)


def _level_of(o, levels):
    """Label of the storey an object belongs to (membership, else by its base height); '' when none."""
    p = _parent_level(o)
    if p is not None:
        return p.Label
    try:
        z = o.Shape.BoundBox.ZMin
    except Exception:
        return ""
    for lv in reversed(levels):
        if z >= lv.Placement.Base.z - 1.0:
            return lv.Label
    return ""


def _all_rooms(d):
    """[{name, pts, z, level, top}] from plan rooms (with their level) and Arch spaces."""
    from .plan import _rooms, _room_level
    levels = _levels(d)
    out, seen = [], set()
    for o, pts in _rooms(d):
        k = _room_level(o)
        lv = d.getObject(k) if k else None
        z = lv.Placement.Base.z if lv is not None else 0.0
        h = lv.Height.Value if lv is not None else None
        out.append({"name": o.PlanRoom or o.Label, "pts": pts, "z": z, "top": z + (h or 0.0) if h else None,
                    "level": lv.Label if lv is not None else ""})
        seen.add(o.PlanRoom or o.Label)
    for o in d.Objects:
        if Draft.getType(o) == "Space" and o.Label not in seen and not o.Shape.isNull():
            bb = o.Shape.BoundBox
            f = [f for f in o.Shape.Faces if abs(f.normalAt(0, 0).z + 1) < 1e-3]
            if f:
                pts = _ccw([Vector(v.Point.x, v.Point.y, 0) for v in f[0].OuterWire.OrderedVertexes])
                out.append({"name": o.Label, "pts": pts, "z": bb.ZMin, "top": bb.ZMax, "level": _level_of(o, levels)})
    if not levels:
        walls = [w for w in d.Objects if Draft.getType(w) == "Wall" and not w.Shape.isNull()]
        if walls:   # plan rooms without levels stand on the walls' base
            z0 = min(w.Shape.BoundBox.ZMin for w in walls)
            top = min(w.Shape.BoundBox.ZMax for w in walls)
            for r in out:
                if r["top"] is None:
                    r["z"], r["top"] = z0, top
    return out


def _buildings(d):
    """Solid building elements (walls, slabs, columns, stairs, roofs, windows, railings...) - not bases or sheets."""
    types = ("Wall", "Structure", "Roof", "Window", "Stairs", "CurtainWall", "Rebar", "Panel", "Equipment")
    out = []
    for o in d.Objects:
        sh = getattr(o, "Shape", None)
        if sh is None or sh.isNull() or not sh.Solids:
            continue
        kind = getattr(o, "AIBimx", None)
        if kind == "void" or (kind is not None and not o.Visibility):
            continue
        if Draft.getType(o) in types or kind is not None:
            out.append(o)
    return out


def _spot(d):
    """Free place for a new sheet: right of everything in the document."""
    bb = FreeCAD.BoundBox()
    for o in d.Objects:
        if o.TypeId in ("App::Line", "App::Plane", "App::Origin", "App::Point"):
            continue   # an assembly's origin axes are infinite
        sh = getattr(o, "Shape", None)
        try:
            if sh is not None and not sh.isNull() and sh.BoundBox.isValid() and sh.BoundBox.DiagonalLength < 1e9:
                bb.add(sh.BoundBox)
        except Exception:
            pass
    if not bb.isValid():
        return Vector(0, 0, 0), 10000.0
    span = max(bb.XLength, bb.YLength, 5000.0)
    return Vector(bb.XMax + max(2000.0, span * 0.15), bb.YMin, 0), span


def _sheet(d, title):
    from .drawings import _S
    root = finish.group(d, "Drawings")
    lbl = _free_label(d, title)
    grp = d.addObject("App::DocumentObjectGroup", "Sheet")
    grp.Label = lbl
    grp.addProperty("App::PropertyString", "AISheetTitle", "AI", "title on the sheet's page")
    grp.AISheetTitle = lbl
    root.addObject(grp)
    return grp, _S


def _table(d, title, headers, rows, notes=(), doc_type="Schedule"):
    """A table drawn on a white sheet beside the model and put on a TechDraw page; returns (group, pages)."""
    from .sheetpage import pages_for
    grp, S = _sheet(d, title)
    at, _span = _spot(d)
    t = 250.0
    s = S(d, grp, at, t)
    cols = [max(len(str(h)), *(len(str(r[i])) for r in rows)) if rows else len(str(h)) for i, h in enumerate(headers)]
    ws = [max(4, c) * t * 0.62 + t * 1.2 for c in cols]
    rh = t * 1.8
    W = sum(ws)
    H = rh * (len(rows) + 1)
    y0 = 0.0
    s.text(title.upper(), Vector(0, H + t * 1.5, 0), t * 1.4, label="table title ")
    for i in range(len(rows) + 2):
        y = H - i * rh
        s.line([Vector(0, y, 0), Vector(W, y, 0)], (0.15, 0.15, 0.15), 2.0 if i in (0, 1, len(rows) + 1) else 1.0,
               label="table rule")
    x = 0.0
    for w in ws + [0]:
        s.line([Vector(x, y0, 0), Vector(x, H, 0)], (0.15, 0.15, 0.15), 1.0, label="table rule")
        x += w
    for r, row in enumerate([headers] + list(rows)):
        x = 0.0
        for c, w in zip(row, ws):
            s.text(str(c), Vector(x + t * 0.5, H - (r + 1) * rh + rh * 0.3, 0), t, label="cell ")
            x += w
    ny = -t * 2
    for n in notes:
        s.text(str(n), Vector(0, ny, 0), t * 0.9, (0.25, 0.25, 0.25), label="table note ")
        ny -= t * 1.5
    bb = FreeCAD.BoundBox(0, ny, 0, W, H + t * 3, 0)
    s.frame(bb, title, "Not to scale")
    d.recompute()
    pages = pages_for(d, [(grp, grp.AISheetTitle)], doc_type, true_scale=False)
    return grp, pages


def _spreadsheet(d, title, headers, rows):
    sh = d.addObject("Spreadsheet::Sheet", "Schedule")
    sh.Label = _free_label(d, title + " table")
    for r, row in enumerate([headers] + list(rows)):
        for c, v in enumerate(row):
            txt = str(v)
            try:
                float(txt)
            except ValueError:
                txt = "'" + txt   # plain text: never parsed as a formula or a unit
            sh.set("%s%d" % (_col(c), r + 1), txt)
    return sh


def _col(i):
    s = ""
    i += 1
    while i:
        i, r = divmod(i - 1, 26)
        s = chr(65 + r) + s
    return s


# ------------------------------------------------------------------ columns and beams

@tool("column", "Structural columns: at='x,y; x,y' or a grid (grid=4x3, spacing='4m,3.5m', origin); size "
      "'230x450mm' or diameter for round; height from the level; material (RCC, steel, timber); marks C1, C2...")
def column(at=None, grid=None, spacing="4m", origin="0,0", size="230x450mm", diameter=None, height=None, level=None,
           base=None, material="RCC", rotation="0", name=None):
    d = _doc()
    lv, z, h = _lv_default(level, height)
    if base is not None:
        z = units.length(base)
    if (at is None) == (grid is None):
        _fail("give at= points or grid=, not both or neither", "e.g. at='0,0; 4m,0' or grid=3x2 spacing=4m,3.5m")
    if grid is not None:
        m = re.match(r"^\s*(\d+)\s*[x×*,]\s*(\d+)\s*$", str(grid))
        if not m or int(m.group(1)) < 1 or int(m.group(2)) < 1:
            _fail("grid must be columns x rows, e.g. 4x3")
        nx, ny = int(m.group(1)), int(m.group(2))
        sp = [units.length(x) for x in str(spacing).split(",")] if not isinstance(spacing, (int, float)) else [float(spacing)]
        sx, sy = sp[0], sp[-1]
        if sx <= 0 or sy <= 0:
            _fail("spacing must be above 0")
        o = units.point(origin)
        pts = [Vector(o.x + i * sx, o.y + j * sy, 0) for j in range(ny) for i in range(nx)]
    else:
        pts = _pts_any(at)
    if diameter is not None:
        r = units.length(diameter) / 2.0
        if r <= 0:
            _fail("diameter must be above 0")
        sz = "%s dia" % fl(2 * r)
        area = math.pi * r * r
    else:
        a, b = _size2(size)
        sz = "%s x %s" % (fl(a), fl(b))
        area = a * b
    rot = units.angle(rotation)
    if len(pts) > 200:
        _fail("%d columns is too many for one call" % len(pts), "split the grid")
    marks = [name] if (name and len(pts) == 1) else _next_marks(d, (name or "C"), len(pts))
    made = []
    with _guard(d):
        for p, mk in zip(pts, marks):
            if diameter is not None:
                sh = Part.makeCylinder(r, h, Vector(p.x, p.y, z))
            else:
                sh = Part.makeBox(a, b, h, Vector(-a / 2.0, -b / 2.0, 0))
                sh.rotate(Vector(0, 0, 0), Vector(0, 0, 1), rot)
                sh.translate(Vector(p.x, p.y, z))
            s, lbl = _struct(d, sh, mk, mk, "Column", "column", material, lv, (0.72, 0.72, 0.7))
            made.append(s)
        d.recompute()
        for s in made:
            if s.Shape.isNull() or not s.Shape.isValid() or abs(s.Shape.Volume - area * h) > 0.01 * area * h:
                _fail("column %s came out wrong" % s.Label)
    vol = area * h * len(made)
    res = {"id": made[0].Label, "ids": [s.Label for s in made],
           "summary": "%d %s column%s %s, %s high from %s (%s); %s concrete/material" % (
               len(made), material, "" if len(made) == 1 else "s", sz, fl(h), fl(z),
               made[0].Label if len(made) == 1 else "%s-%s" % (made[0].Label, made[-1].Label), units.fmt_volume(vol)),
           "volume": units.fmt_volume(vol)}
    if grid is not None:
        res["summary"] += "; grid %d x %d at %s x %s" % (nx, ny, fl(sx), fl(sy))
    return res


@tool("beam", "Beams along points='x,y; x,y; ...' (one per segment) or start/end; size 'width x depth' e.g. "
      "'230x450mm'; top at the level's top (slab soffit line) or top=; material")
def beam(points=None, start=None, end=None, size="230x450mm", top=None, level=None, material="RCC", name=None):
    d = _doc()
    lv, z, h = _lv_default(level)
    if points is None:
        if start is None or end is None:
            _fail("give points='x,y; x,y' or start= and end=")
        pts = [units.point(start), units.point(end)]
    else:
        pts = _points(points)
    w, dp = _size2(size)
    zt = units.length(top) if top is not None else z + h
    segs = [(pts[i], pts[i + 1]) for i in range(len(pts) - 1)]
    for a, b in segs:
        if math.hypot(b.x - a.x, b.y - a.y) < 1.0:
            _fail("a beam segment has no length", "remove repeated points")
    marks = [name] if (name and len(segs) == 1) else _next_marks(d, (name or "B"), len(segs))
    made, total = [], 0.0
    with _guard(d):
        for (a, b), mk in zip(segs, marks):
            L = math.hypot(b.x - a.x, b.y - a.y)
            sh = Part.makeBox(L, w, dp, Vector(0, -w / 2.0, -dp))
            sh.rotate(Vector(0, 0, 0), Vector(0, 0, 1), math.degrees(math.atan2(b.y - a.y, b.x - a.x)))
            sh.translate(Vector(a.x, a.y, zt))
            s, lbl = _struct(d, sh, mk, mk, "Beam", "beam", material, lv, (0.7, 0.7, 0.68))
            made.append(s)
            total += L
        d.recompute()
        for s in made:
            if s.Shape.isNull() or not s.Shape.isValid() or abs(s.Shape.BoundBox.ZMax - zt) > 0.5:
                _fail("beam %s came out wrong" % s.Label)
    vol = total * w * dp
    return {"id": made[0].Label, "ids": [s.Label for s in made],
            "summary": "%d %s beam%s %s x %s deep, %s long in all, top at %s (soffit %s); %s" % (
                len(made), material, "" if len(made) == 1 else "s", fl(w), fl(dp), fl(total), fl(zt), fl(zt - dp),
                units.fmt_volume(vol)), "volume": units.fmt_volume(vol)}


# ------------------------------------------------------------------ curtain wall

@tool("curtain_wall", "Glass curtain wall with mullions along points (or a slab/outline ref = its whole edge): "
      "height, panel_width / panel_height (mullion spacing), mullion 'w x d', level")
def curtain_wall(points=None, ref=None, height=None, panel_width="1.2m", panel_height=None, mullion="50x150mm",
                 glass="24mm", level=None, closed=False, name=None):
    d = _doc()
    lv, z, h = _lv_default(level, height)
    closed = units.boolean(closed, "closed")
    if points is not None:
        pts = _points(points)
    elif ref is not None:
        pts, rz = _footprint(None, ref, top=True)
        closed = True
        if level is None and rz is not None:
            z = rz
    else:
        _fail("give points='x,y; x,y' or ref=<slab or outline>")
    pw = units.length(panel_width)
    ph = units.length(panel_height) if panel_height is not None else h
    mw, md = _size2(mullion, "mullion")
    gt = units.length(glass)
    if pw < 300 or ph < 300:
        _fail("panels must be at least 300 mm", "panel_width=1.2m is typical")
    n = len(pts) if closed else len(pts) - 1
    lens = [math.hypot(pts[(i + 1) % len(pts)].x - pts[i].x, pts[(i + 1) % len(pts)].y - pts[i].y) for i in range(n)]
    if min(lens) < 1.0:
        _fail("two consecutive points coincide")
    vs = max(1, int(round(sum(lens) / len(lens) / pw)))
    hs = max(1, int(round(h / ph)))
    with _guard(d):
        w = Draft.make_wire([Vector(p.x, p.y, z) for p in pts], closed=closed, face=False)
        cw = Arch.makeCurtainWall(w)
        cw.Height = h
        cw.VerticalSections, cw.HorizontalSections = vs, hs
        cw.VerticalMullionWidth = cw.HorizontalMullionWidth = mw
        cw.VerticalMullionHeight = cw.HorizontalMullionHeight = md
        cw.PanelThickness = gt
        lbl = _label(cw, name, "Curtain wall")
        w.Label = lbl + " baseline"
        _hide(w)
        _tag(cw, "curtain wall", "glass aluminium")
        _join_level(lv, cw)
        d.recompute()
        if cw.Shape.isNull() or not cw.Shape.isValid() or not cw.Shape.Solids:
            _fail("curtain wall shape is invalid", "check the points do not cross")
        if abs(cw.Shape.BoundBox.ZLength - h) > md + 1:
            _fail("curtain wall is %s high, expected %s" % (fl(cw.Shape.BoundBox.ZLength), fl(h)))
    L = sum(lens)
    return {"id": lbl, "summary": "Curtain wall %s long x %s high on %d segment(s): %d glass panels (%s glass), "
                                  "mullions %s x %s at about %s x %s; glazing %s" % (
                                      fl(L), fl(h), n, cw.PanelNumber, fl(gt), fl(mw), fl(md), fl(L / n / vs),
                                      fl(h / hs), _sq2(L * h)),
            "panels": cw.PanelNumber, "glass_area": "%.2f m2" % (L * h / 1e6)}


# ------------------------------------------------------------------ railing / parapet / balcony edge

def _edge_runs(pts, edges):
    """Selected outline edges -> runs of consecutive edge indices."""
    n = len(pts)
    if edges is None or str(edges).strip().lower() == "all":
        return [list(range(n))], True
    try:
        idx = sorted({int(x) for x in re.split(r"[,\s;]+", str(edges).strip("[] ")) if x != ""})
    except ValueError:
        _fail("edges must be 'all' or edge numbers like 0,1,2", "edge i runs from outline corner i to i+1")
    if not idx or idx[0] < 0 or idx[-1] >= n:
        _fail("edges must be between 0 and %d" % (n - 1))
    runs = []
    for i in idx:
        if runs and runs[-1][-1] == i - 1:
            runs[-1].append(i)
        else:
            runs.append([i])
    if len(runs) > 1 and runs[0][0] == 0 and runs[-1][-1] == n - 1:
        runs[0] = runs.pop() + runs[0]
    return runs, False


def _inset_run(pts, run, off, closed):
    """Polyline of outline edges `run` shifted `off` inward (CCW outline: inward = left)."""
    n = len(pts)
    lines = []
    for i in run:
        a, b = pts[i], pts[(i + 1) % n]
        u = Vector(b.x - a.x, b.y - a.y, 0)
        u.normalize()
        nl = Vector(-u.y, u.x, 0)
        lines.append((a + nl * off, b + nl * off, u))

    def meet(l1, l2):
        (a, _b, u), (c, _e, v) = l1, l2
        den = u.x * v.y - u.y * v.x
        if abs(den) < 1e-9:
            return Vector(_b)
        t = ((c.x - a.x) * v.y - (c.y - a.y) * v.x) / den
        return a + u * t
    if closed:
        return [meet(lines[i - 1], lines[i]) for i in range(len(lines))]
    out = [Vector(lines[0][0])]
    out += [meet(lines[i - 1], lines[i]) for i in range(1, len(lines))]
    out.append(Vector(lines[-1][1]))
    return out


@tool("railing", "Railing, parapet or balcony edge (kind) along points='x,y; ...' or the edge of a slab ref "
      "(edges='all' or '0,2'); height (default 1.0 m railing / 1.05 m balcony / 1.0 m parapet); level or elevation")
def railing(points=None, ref=None, edges="all", kind="railing", height=None, thickness=None, level=None,
            elevation=None, closed=False, material=None, name=None):
    call = dict(points=points, ref=ref, edges=edges, kind=kind, height=height, thickness=thickness, level=level,
                elevation=elevation, closed=closed, material=material, name=name)
    d = _doc()
    kind = str(kind).strip().lower().replace("balcony edge", "balcony")
    if kind not in ("railing", "parapet", "balcony"):
        _fail("kind must be railing, parapet or balcony")
    h = units.length(height) if height is not None else {"railing": 1000.0, "parapet": 1000.0, "balcony": 1050.0}[kind]
    t = units.length(thickness) if thickness is not None else (230.0 if kind == "parapet" else 50.0)
    if h <= 0 or t <= 0:
        _fail("height and thickness must be above 0")
    lv, z, _lh = _level(level)
    z = z or 0.0
    runs_pts, closed_runs = [], []
    if points is not None:
        pts = _points(points)
        closed = units.boolean(closed, "closed")
        runs_pts, closed_runs = [pts], [closed]
        if elevation is not None:
            z = units.length(elevation)
    elif ref is not None:
        host = _obj(ref)
        pts, _rz = _footprint(None, ref, top=True)
        sh = host.Shape
        z = units.length(elevation) if elevation is not None else sh.BoundBox.ZMax
        if lv is None:
            lv = _parent_level(host)
        runs, whole = _edge_runs(pts, edges)
        for run in runs:
            runs_pts.append(_inset_run(pts, run, t / 2.0, whole))
            closed_runs.append(whole)
    else:
        _fail("give points='x,y; x,y' or ref=<slab>")
    made, total = [], 0.0
    mat = material or {"railing": "steel", "parapet": "brick masonry", "balcony": "stainless steel and glass"}[kind]
    with _guard(d):
        for k, (pp, cl) in enumerate(zip(runs_pts, closed_runs)):
            lbl0 = name if (name and k == 0) else _free_label(d, name or kind.capitalize())
            segs = [(pp[i], pp[(i + 1) % len(pp)]) for i in range(len(pp) if cl else len(pp) - 1)]
            run_len = sum(math.hypot(b.x - a.x, b.y - a.y) for a, b in segs)
            total += run_len
            if kind == "parapet":
                res = _make_wall([Vector(p.x, p.y, 0) for p in pp], t, h, "center", cl, lv, z, lbl0)
                o = d.getObjectsByLabel(res["id"])[0]
                _tag(o, "parapet", mat)
                made.append(o)
                continue
            sh, glass = _railing_shape(segs, z, h, t, kind)
            s, lbl = _struct(d, sh, lbl0, "Railing", "Railing", kind, mat, lv, (0.25, 0.25, 0.27))
            made.append(s)
            if glass is not None:
                g, _gl = _struct(d, glass, lbl + " glass", "Glass", "Railing", "railing glass", "glass", lv,
                                 (0.7, 0.85, 0.9))
                made.append(g)
        d.recompute()
        for o in made:
            if o.Shape.isNull() or not o.Shape.isValid():
                _fail("%s came out invalid" % o.Label, "check the points")
            if abs(o.Shape.BoundBox.ZMax - (z + h)) > 2.0 and getattr(o, "AIBimx", "") != "railing glass":
                _fail("%s top is at %s, expected %s" % (o.Label, fl(o.Shape.BoundBox.ZMax), fl(z + h)))
        for o in made:
            remember(o, call, [x.Name for x in made])
    return {"id": made[0].Label, "ids": [o.Label for o in made],
            "summary": "%s %s long, %s high, top at %s (%s)%s" % (
                kind.capitalize(), fl(total), fl(h), fl(z + h), mat,
                "; %d run(s)" % len(runs_pts) if len(runs_pts) > 1 else ""), "length": fl(total)}


def _railing_shape(segs, z, h, t, kind):
    """Posts (corners + every <=1.5 m), top rail, bottom rail; balusters (railing) or glass panes (balcony)."""
    solids, panes = [], []
    post = max(t, 40.0)

    def bar(a, b, w, hh, z0):
        L = math.hypot(b.x - a.x, b.y - a.y)
        bx = Part.makeBox(L, w, hh, Vector(0, -w / 2.0, 0))
        bx.rotate(Vector(0, 0, 0), Vector(0, 0, 1), math.degrees(math.atan2(b.y - a.y, b.x - a.x)))
        bx.translate(Vector(a.x, a.y, z0))
        return bx
    for a, b in segs:
        L = math.hypot(b.x - a.x, b.y - a.y)
        u = Vector(b.x - a.x, b.y - a.y, 0) * (1.0 / L)
        n = max(1, int(math.ceil(L / 1500.0)))
        for i in range(n + 1):
            c = a + u * (L * i / n)
            solids.append(Part.makeBox(post, post, h, Vector(c.x - post / 2, c.y - post / 2, z)))
        solids.append(bar(a, b, post, 50.0, z + h - 50.0))
        solids.append(bar(a, b, post * 0.6, 40.0, z + 80.0))
        if kind == "railing":
            m = max(1, int(L / 125.0))
            for i in range(1, m):
                c = a + u * (L * i / m)
                solids.append(Part.makeBox(16, 16, h - 170.0, Vector(c.x - 8, c.y - 8, z + 120.0)))
        else:
            for i in range(n):
                p0 = a + u * (L * i / n + post / 2 + 10)
                p1 = a + u * (L * (i + 1) / n - post / 2 - 10)
                if (p1 - p0).dot(u) > 50:
                    panes.append(bar(p0, p1, 12.0, h - 50 - 120 - 20, z + 120.0 + 10))
    body = solids[0].fuse(solids[1:]).removeSplitter() if len(solids) > 1 else solids[0]
    glass = Part.makeCompound(panes) if panes else None
    return body, glass


# ------------------------------------------------------------------ openings (voids)

@tool("opening", "Void through a wall or slab/roof (host; several hosts 'Slab1,Slab2' for a shaft): kind skylight, "
      "stair_void, shaft, duct or void; slab: outline or at (centre) + width + depth; wall: at + width + height + sill")
def opening(host, kind="void", outline=None, at=None, width=None, depth=None, height=None, sill=None, name=None):
    d = _doc()
    kind = str(kind).strip().lower().replace(" ", "_")
    if kind not in ("skylight", "stair_void", "shaft", "duct", "void"):
        _fail("unknown kind %r" % kind, "skylight, stair_void, shaft, duct or void")
    hosts = [_obj(h.strip()) for h in (host if isinstance(host, (list, tuple)) else str(host).split(",")) if h.strip()]
    if not hosts:
        _fail("give host=<wall or slab label>")
    walls = [h for h in hosts if Draft.getType(h) == "Wall"]
    if walls and len(hosts) > 1:
        _fail("a wall opening takes one wall", "give one host wall, or several slabs for a shaft")
    for h in hosts:
        if Draft.getType(h) not in ("Wall", "Structure", "Roof"):
            _fail("%s is a %s; openings cut walls, slabs and roofs" % (h.Label, Draft.getType(h)))
    if walls:
        return _wall_void(d, walls[0], kind, at, width, height, sill, name)
    if outline is not None:
        pts = _ccw(_points(outline))
    elif at is not None and width is not None:
        c = units.point(at)
        w = units.length(width)
        dp = units.length(depth) if depth is not None else w
        if w <= 0 or dp <= 0:
            _fail("width and depth must be above 0")
        pts = [Vector(c.x - w / 2, c.y - dp / 2, 0), Vector(c.x + w / 2, c.y - dp / 2, 0),
               Vector(c.x + w / 2, c.y + dp / 2, 0), Vector(c.x - w / 2, c.y + dp / 2, 0)]
    else:
        _fail("give outline='x,y; ...' or at='x,y' (centre) with width (and depth)")
    f = _face(pts)
    lbl0 = _label_free(d, name, {"skylight": "Skylight", "stair_void": "Stair void", "shaft": "Shaft",
                                 "duct": "Duct", "void": "Opening"}[kind])
    made, cut = [], 0.0
    with _guard(d):
        for h in hosts:
            bb = h.Shape.BoundBox
            prism = f.extrude(Vector(0, 0, bb.ZLength + 20)).translated(Vector(0, 0, bb.ZMin - 10))
            hit = h.Shape.common(prism).Volume
            if hit < 1.0:
                _fail("the opening misses %s" % h.Label, "it spans x %s..%s, y %s..%s; the outline is at %s,%s" % (
                    fl(bb.XMin), fl(bb.XMax), fl(bb.YMin), fl(bb.YMax), fl(f.BoundBox.XMin), fl(f.BoundBox.YMin)))
            v = d.addObject("Part::Feature", "Void")
            v.Shape = prism
            v.Label = _free_label(d, "%s void in %s" % (lbl0, h.Label))
            _tag(v, "void")
            _hide(v)
            before = h.Shape.Volume
            h.Subtractions = list(h.Subtractions) + [v]
            d.recompute()
            drop = before - h.Shape.Volume
            if drop < 0.95 * hit or not h.Shape.isValid():
                _fail("%s was not cut (volume dropped %s, expected %s)" % (h.Label, units.fmt_volume(drop),
                                                                        units.fmt_volume(hit)))
            cut += drop
            made.append(v)
        if kind == "skylight":
            top = max(h.Shape.BoundBox.ZMax for h in hosts)
            g = f.makeOffset2D(50.0, join=2).extrude(Vector(0, 0, 12)).translated(Vector(0, 0, top + 150))
            curb = f.makeOffset2D(50.0, join=2).cut(f).extrude(Vector(0, 0, 150)).translated(Vector(0, 0, top))
            gl, _l = _struct(d, g, lbl0 + " glazing", "Glazing", "Window", "skylight glass", "glass", None, (0.7, 0.85, 0.9))
            cb, _l = _struct(d, curb, lbl0 + " curb", "Curb", "Slab", "skylight curb", "concrete", None)
            made += [gl, cb]
            d.recompute()
    return {"id": made[0].Label, "ids": [o.Label for o in made],
            "summary": "%s %s x %s (%s) through %s; removed %s%s" % (
                kind.replace("_", " ").capitalize(), fl(f.BoundBox.XLength), fl(f.BoundBox.YLength), _sq2(f.Area),
                ", ".join(h.Label for h in hosts), units.fmt_volume(cut),
                "; glazed on a 150 mm curb" if kind == "skylight" else ""), "area": "%.2f m2" % (f.Area / 1e6)}


def _label_free(d, name, default):
    if name:
        if d.getObjectsByLabel(name):
            _fail("an object named %r already exists" % name, "pick another name")
        return str(name)
    return _free_label(d, default)


def _wall_void(d, wl, kind, at, width, height, sill, name):
    if at is None or width is None:
        _fail("a wall opening needs at='x,y' (a point on the wall) and width", "e.g. at=3m,0 width=1.5m height=2.1m")
    pt = units.point(at)
    w = units.length(width)
    h = units.length(height) if height is not None else 2100.0
    s = units.length(sill) if sill is not None else 0.0
    if w <= 0 or h <= 0 or s < 0:
        _fail("width and height must be above 0, sill 0 or more")
    segs = _segments(wl)
    i = min(range(len(segs)), key=lambda k: _plan_dist(segs[k], pt))
    if _plan_dist(segs[i], pt) > wl.Width.Value + 500:
        _fail("point is %s from %s" % (fl(_plan_dist(segs[i], pt)), wl.Label), "give a point on the wall line")
    p0, p1 = segs[i]
    off = _along(segs[i], pt) - w / 2.0
    L = (p1 - p0).Length
    if off < 0 or off + w > L:
        _fail("the opening runs past the end of segment %d (%s long)" % (i, fl(L)), "move at= along the wall")
    t0, t1, zmin, hgt = _extent(wl, p0, p1, off, w)
    if s + h > hgt + 1e-6:
        _fail("opening top %s is above the wall (%s high)" % (fl(s + h), fl(hgt)), "lower it")
    dd = _dir(p0, p1)
    lbl0 = _label_free(d, name, "Opening")
    with _guard(d):
        bx = Part.makeBox(w, (t1 - t0) + 40, h, Vector(0, t0 - 20, 0))
        bx.rotate(Vector(0, 0, 0), Vector(0, 0, 1), math.degrees(math.atan2(dd.y, dd.x)))
        bx.translate(Vector(p0.x, p0.y, zmin + s) + dd * off)
        v = d.addObject("Part::Feature", "Void")
        v.Shape = bx
        v.Label = lbl0
        _tag(v, "void")
        _hide(v)
        before = wl.Shape.Volume
        wl.Subtractions = list(wl.Subtractions) + [v]
        d.recompute()
        drop = before - wl.Shape.Volume
        if drop < 0.8 * w * h * (t1 - t0) or not wl.Shape.isValid():
            _fail("%s was not cut" % wl.Label, "check at= lies on the wall")
    return {"id": lbl0, "summary": "%s %s x %s, sill %s, in %s segment %d at %s; wall lost %s" % (
        kind.replace("_", " ").capitalize(), fl(w), fl(h), fl(s), wl.Label, i, fl(off), units.fmt_volume(drop))}


# ------------------------------------------------------------------ shaped stairs

def _flight_boxes(n_treads, z0, riser, tread, w, waist):
    """Steps of one straight flight in local coords: x along the flight from 0, y centred, tops z0+riser*(i+1)."""
    out = []
    for i in range(n_treads):
        top = z0 + riser * (i + 1)
        out.append(Part.makeBox(tread, w, riser + waist, Vector(i * tread, -w / 2.0, top - riser - waist)))
    return out


def _place(shapes, origin, ang, flip=False):
    out = []
    for s in shapes:
        s = s.copy()
        if flip:
            s = s.mirror(Vector(0, 0, 0), Vector(0, 1, 0))
        s.rotate(Vector(0, 0, 0), Vector(0, 0, 1), math.degrees(ang))
        s.translate(origin)
        out.append(s)
    return out


@tool("stairs_shaped", "L-shaped (with landing), U-shaped/dog-leg or spiral stairs: shape=L|U|spiral, start (bottom "
      "step's front edge centre; spiral: the centre), direction, width, height or level, steps, tread, turn left/right")
def stairs_shaped(shape, start="0,0", direction="+x", width="1m", height=None, steps=None, tread="280mm",
                  turn="left", split=None, landing=None, gap="100mm", radius=None, inner="150mm", rotation=None,
                  level=None, material="RCC", name=None):
    call = dict(shape=shape, start=start, direction=direction, width=width, height=height, steps=steps, tread=tread,
                turn=turn, split=split, landing=landing, gap=gap, radius=radius, inner=inner, rotation=rotation,
                level=level, material=material, name=name)
    d = _doc()
    shape = str(shape).strip().upper().replace("DOG-LEG", "U").replace("DOGLEG", "U")
    if shape not in ("L", "U", "SPIRAL"):
        _fail("shape must be L, U (dog-leg) or spiral")
    lv, z, h = _lv_default(level, height)
    p = units.point(start)
    p.z = z
    w, tr, gp = units.length(width), units.length(tread), units.length(gap)
    n = int(steps) if steps is not None else max(3, math.ceil(h / 175.0))
    if w <= 0 or tr <= 0 or n < 3:
        _fail("width and tread must be above 0 and steps at least 3")
    riser = h / n
    if riser > RISER_MAX:
        _fail("riser %s is too steep (%d risers for %s)" % (fl(riser), n, fl(h)),
              "use at least %d steps" % math.ceil(h / 190.0))
    ang = _direction(direction)
    t = str(turn).strip().lower()
    if t not in ("left", "right"):
        _fail("turn must be left or right")
    flip = t == "right"
    waist = 150.0
    if shape == "SPIRAL":
        res = _spiral(d, p, ang, n, riser, h, w, radius, inner, rotation, flip, lv, material, name)
        remember(d.getObjectsByLabel(res["id"])[0], call)
        return res
    k1 = int(split) if split is not None else n // 2
    k2 = n - k1
    if k1 < 2 or k2 < 2:
        _fail("split must leave at least 2 risers in each flight", "split between 2 and %d" % (n - 2))
    lw = units.length(landing) if landing is not None else w
    if lw < w * 0.9:
        _fail("landing %s is smaller than the stair width %s" % (fl(lw), fl(w)), "landing at least the stair width")
    x1 = (k1 - 1) * tr
    parts = _flight_boxes(k1 - 1, 0.0, riser, tr, w, waist)
    zl = k1 * riser
    if shape == "L":
        parts.append(Part.makeBox(lw, w, waist, Vector(x1, -w / 2.0, zl - waist)))
        f2 = _place(_flight_boxes(k2 - 1, zl, riser, tr, w, waist), Vector(x1 + lw / 2.0, w / 2.0, 0), math.pi / 2)
        foot = (x1 + lw, w / 2.0 + (k2 - 1) * tr)
    else:
        parts.append(Part.makeBox(lw, 2 * w + gp, waist, Vector(x1, -w / 2.0, zl - waist)))
        f2 = _place(_flight_boxes(k2 - 1, zl, riser, tr, w, waist), Vector(x1, w + gp, 0), math.pi)
        foot = (x1 + lw, 2 * w + gp)
    parts += f2
    solid = parts[0].fuse(parts[1:]).removeSplitter()
    solid = _place([solid], p, ang, flip)[0]
    warn = stair_warnings(riser, tr, h)
    with _guard(d):
        s, lbl = _struct(d, solid, name, "Stairs", "Stair", "stairs", material, lv, (0.78, 0.76, 0.72))
        stair_data(s, riser, tr, w)
        remember(s, call)
        d.recompute()
        if s.Shape.isNull() or not s.Shape.isValid() or not s.Shape.Solids:
            _fail("stairs shape is invalid")
        if abs(s.Shape.BoundBox.ZMax - (z + h - riser)) > 1.0:
            _fail("stairs top is %s, expected %s" % (fl(s.Shape.BoundBox.ZMax - z), fl(h - riser)))
    res = {"id": lbl, "summary": "%s-shaped stairs turning %s: %d risers of %s (%d + %d), treads %s, %s wide, landing "
                                 "%s at %s, rises %s; footprint about %s x %s" % (
                                     shape, t, n, fl(riser), k1, k2, fl(tr), fl(w), fl(lw), fl(zl), fl(h),
                                     fl(foot[0]), fl(foot[1])),
           "riser": fl(riser), "landing_z": fl(z + zl)}
    if warn:
        res["summary"] += "; warning: " + "; ".join(warn)
        res["warnings"] = warn
    return res


def _spiral(d, c, ang, n, riser, h, w, radius, inner, rotation, flip, lv, material, name):
    ri = units.length(inner)
    R = units.length(radius) if radius is not None else ri + w
    if R <= ri + 300:
        _fail("radius %s leaves under 300 mm of tread outside the %s column" % (fl(R), fl(2 * ri)),
              "radius at least %s" % fl(ri + 600))
    rw = ri + (R - ri) * 0.6   # walk line
    if rotation is not None:
        tot = units.angle(rotation)
    else:
        tot = math.degrees(250.0 / rw) * (n - 1)
    if not 90 <= tot <= 720:
        _fail("rotation %s is outside 90-720 degrees" % units.fmt_angle(tot), "use rotation=360deg or more steps")
    step = tot / (n - 1)
    sgn = -1.0 if flip else 1.0
    parts = [Part.makeCylinder(ri, h - riser + 50.0, Vector(0, 0, 0))]
    for i in range(n - 1):
        top = riser * (i + 1)
        wedge = Part.makeCylinder(R, 60.0 + riser * 0.5, Vector(0, 0, top - 60.0 - riser * 0.5), Vector(0, 0, 1), step)
        if sgn < 0:
            wedge.rotate(Vector(0, 0, 0), Vector(0, 0, 1), -step)
        wedge.rotate(Vector(0, 0, 0), Vector(0, 0, 1), sgn * step * i)
        parts.append(wedge)
    solid = parts[0].fuse(parts[1:]).removeSplitter()
    solid.rotate(Vector(0, 0, 0), Vector(0, 0, 1), math.degrees(ang))
    solid.translate(c)
    tw = math.radians(step) * rw
    warn = stair_warnings(riser, tw, h)
    with _guard(d):
        s, lbl = _struct(d, solid, name, "Spiral stairs", "Stair", "stairs", material, lv, (0.78, 0.76, 0.72))
        stair_data(s, riser, tw, R - ri)
        d.recompute()
        if s.Shape.isNull() or not s.Shape.isValid() or not s.Shape.Solids:
            _fail("spiral stairs shape is invalid", "try another radius or step count")
    res = {"id": lbl, "summary": "Spiral stairs %s across (column %s): %d risers of %s turning %s %s, tread %s at the "
                                 "walk line, rises %s" % (fl(2 * R), fl(2 * ri), n, fl(riser),
                                                          "clockwise" if flip else "anticlockwise",
                                                          units.fmt_angle(tot), fl(tw), fl(h)),
           "riser": fl(riser), "rotation": units.fmt_angle(tot)}
    if warn:
        res["summary"] += "; warning: " + "; ".join(warn)
        res["warnings"] = warn
    return res


# ------------------------------------------------------------------ schedules

def _windows(d, door):
    out = []
    for o in d.Objects:
        if Draft.getType(o) != "Window" or o.Shape.isNull():
            continue
        is_door = getattr(o, "IfcType", "") == "Door" or "door" in o.Label.lower()
        if is_door == door:
            out.append(o)
    return out


def _wtype(o):
    pr = getattr(o, "Preset", None)
    names = getattr(Arch, "WindowPresets", None) or []
    if isinstance(pr, int) and 0 < pr <= len(names):
        return names[pr - 1]
    return getattr(o, "IfcType", "") or "Window"


@tool("schedule", "Door, window or room schedule (kind): a FreeCAD spreadsheet plus a table sheet on a TechDraw page; "
      "doors/windows grouped into marks D1/W1 (size, type, sill, count, where), rooms with level, size, area")
def schedule(kind="door"):
    d = _doc()
    kind = str(kind).strip().lower().rstrip("s")
    if kind not in ("door", "window", "room"):
        _fail("kind must be door, window or room")
    levels = _levels(d)
    notes = []
    if kind == "room":
        rooms = _all_rooms(d)
        if not rooms:
            _fail("no rooms in the model", "draw them with plan_room or room")
        headers = ["No.", "Room", "Level", "Size", "Area m2", "Area sq ft", "Perimeter"]
        rows, tot = [], 0.0
        for i, r in enumerate(sorted(rooms, key=lambda r: (r["z"], r["name"]))):
            f = _face(r["pts"])
            bb = f.BoundBox
            tot += f.Area
            rows.append([i + 1, r["name"], r["level"] or "-", "%s x %s" % (fl(bb.XLength), fl(bb.YLength)),
                         "%.2f" % (f.Area / 1e6), "%.0f" % (f.Area / SQFT), fl(f.OuterWire.Length)])
        rows.append(["", "TOTAL", "", "", "%.2f" % (tot / 1e6), "%.0f" % (tot / SQFT), ""])
        title = "Room schedule"
        n_items = len(rooms)
        summary = "%d rooms, %s in all" % (len(rooms), _sq2(tot))
    else:
        objs = _windows(d, kind == "door")
        cws = [o for o in d.Objects if Draft.getType(o) == "CurtainWall"] if kind == "window" else []
        if not objs and not cws:
            _fail("no %ss in the model" % kind, "add them with %s wall=... first" % kind)
        groups = {}
        for o in objs:
            host = (getattr(o, "Hosts", None) or [None])[0]
            sill = o.Shape.BoundBox.ZMin - (host.Shape.BoundBox.ZMin if host is not None else 0.0)
            key = (round(o.Width.Value), round(o.Height.Value), _wtype(o), round(max(sill, 0.0) / 10.0) * 10)
            groups.setdefault(key, []).append(o)
        pre = "D" if kind == "door" else "W"
        headers = ["Mark", "Width", "Height", "Sill", "Type", "Count", "Levels", "Where"]
        rows = []
        for i, (key, os_) in enumerate(sorted(groups.items(), key=lambda kv: (-kv[0][0] * kv[0][1], kv[0]))):
            mark = "%s%d" % (pre, i + 1)
            for o in os_:
                if "Tag" in o.PropertiesList:
                    o.Tag = mark
            where = sorted({(getattr(o, "Hosts", None) or [o])[0].Label for o in os_})
            lvls = sorted({_level_of(o, levels) or "-" for o in os_})
            rows.append([mark, fl(key[0]), fl(key[1]), fl(key[3]), key[2], len(os_), ", ".join(lvls),
                         ", ".join(where)[:40]])
        for j, cw in enumerate(cws):
            L = sum(e.Length for e in cw.Base.Shape.Edges) if cw.Base is not None else 0.0
            rows.append(["CW%d" % (j + 1), fl(L), fl(cw.Height.Value), "-", "Curtain wall %d panels" % cw.PanelNumber,
                         1, _level_of(cw, levels) or "-", cw.Label])
        rows.append(["", "", "", "", "TOTAL", len(objs) + len(cws), "", ""])
        title = "%s schedule" % kind.capitalize()
        n_items = len(objs)
        summary = "%d %s%s in %d type(s): %s" % (len(objs), kind, "" if len(objs) == 1 else "s", len(groups),
                                                 "; ".join("%s %s x %s x%d" % (r[0], r[1], r[2], r[5])
                                                           for r in rows[:len(groups)]))
        notes.append("Sizes are structural openings; marks are also written to each %s's Tag." % kind)
    grp, pages = _table(d, title, headers, rows, notes)
    sh = _spreadsheet(d, title, headers, rows)   # last: undoing a new Spreadsheet after a failure crashes FreeCAD 1.1
    return {"id": grp.Label, "summary": "%s: %s; spreadsheet %s, page %s" % (
        title, summary, sh.Label, ", ".join(pages) or "none"), "rows": len(rows) - 1, "items": n_items,
            "spreadsheet": sh.Label, "pages": pages}


# ------------------------------------------------------------------ area statement

BALCONY = ("balcony", "verandah", "veranda", "sit-out", "sitout", "terrace", "deck", "utility balcony")


def _plot(d, plot):
    """(CCW points, ground z, source) for the plot: given outline/label, else the terrain's plot."""
    if plot is not None:
        if isinstance(plot, str) and (";" in plot or plot.strip().startswith("[")) or isinstance(plot, (list, tuple)):
            return _ccw(_points(plot)), 0.0, "given outline"
        pts, z = _footprint(None, plot)
        return pts, z or 0.0, plot
    meta = finish._meta(d, "AIPlot")
    if meta:
        return _ccw([Vector(x, y, 0) for x, y in meta["pts"]]), meta.get("z", 0.0), meta.get("terrain") or "terrain"
    return None, 0.0, None


def _wall_cuts(walls, z):
    faces = []
    for w in walls:
        try:   # a wall ring slices to an outer and an inner wire: one face with a hole
            ws = [x for x in w.Shape.slice(Vector(0, 0, 1), z) if x.isClosed()]
            if ws:
                f = Part.makeFace(ws, "Part::FaceMakerBullseye")
                f.translate(Vector(0, 0, -f.BoundBox.ZMin))
                faces += f.Faces
        except Exception:
            pass
    return faces


def _level_areas(d):
    """{level: {built, carpet, balcony, walls, footprint face, rooms}} for every level with rooms or walls."""
    levels = _levels(d)
    rooms = _all_rooms(d)
    walls = [w for w in d.Objects if Draft.getType(w) == "Wall" and not w.Shape.isNull()
             and getattr(w, "AIBimx", "") not in ("parapet", "compound wall")]
    keys = {r["level"] for r in rooms} | {_level_of(w, levels) for w in walls}
    out = {}
    for k in sorted(keys, key=lambda k: next((lv.Placement.Base.z for lv in levels if lv.Label == k), 0.0)):
        rs = [r for r in rooms if r["level"] == k]
        ws = [w for w in walls if _level_of(w, levels) == k]
        cuts = []
        for w in ws:
            bb = w.Shape.BoundBox
            cuts += _wall_cuts([w], bb.ZMin + min(1000.0, bb.ZLength / 2.0))
        rfs = [(r, _face(r["pts"])) for r in rs]
        allf = cuts + [f for _r, f in rfs]
        if not allf:
            continue
        u = allf[0] if len(allf) == 1 else allf[0].fuse(allf[1:]).removeSplitter()
        outer = [Part.Face(f.OuterWire) for f in u.Faces]
        built = sum(f.Area for f in outer)
        wall_u = cuts[0].fuse(cuts[1:]).removeSplitter() if len(cuts) > 1 else (cuts[0] if cuts else None)
        carpet = balc = 0.0
        per_room = []
        for r, f in rfs:
            clear = f.cut(wall_u).Area if wall_u is not None else f.Area
            per_room.append((r["name"], clear))
            if any(b in r["name"].lower() for b in BALCONY):
                balc += clear
            else:
                carpet += clear
        if not rfs and wall_u is not None:   # walls but no rooms: the enclosed floor
            carpet = built - wall_u.Area
        foot = outer[0] if len(outer) == 1 else (outer[0].fuse(outer[1:]) if outer else None)
        out[k] = {"built": built, "carpet": carpet, "balcony": balc, "walls": wall_u.Area if wall_u is not None else 0.0,
                  "foot": foot, "rooms": per_room, "has_walls": bool(ws)}
    return out


def _compass(v):
    a = (math.degrees(math.atan2(v.x, v.y)) + 360) % 360
    names = ["north", "north-east", "east", "south-east", "south", "south-west", "west", "north-west"]
    return names[int((a + 22.5) // 45) % 8]


def _parse_req(v, what):
    if v is None:
        return {}
    out = {}
    for part in re.split(r"[,;]", str(v)):
        if not part.strip():
            continue
        if ":" not in part:
            _fail("%s must look like front:3m,rear:2m,sides:1.5m" % what, "keys: front, rear, side(s), all, or "
                                                                          "north/south/east/west")
        k, val = part.split(":", 1)
        k = k.strip().lower().rstrip("s") if k.strip().lower() != "sides" else "side"
        out[k] = units.length(val.strip())
    return out


@tool("area_statement", "Area statement (Indian bylaw style): built-up and carpet area per level and total (m2 and sq "
      "ft), balconies, FSI/FAR and ground coverage against the plot, setbacks per side against the plot outline; "
      "fsi=, coverage=, setbacks='front:3m,rear:2m,side:1.5m' check the limits; a table + spreadsheet")
def area_statement(plot=None, fsi=None, coverage=None, setbacks=None, front=None):
    d = _doc()
    lv_areas = _level_areas(d)
    if not lv_areas:
        _fail("no rooms or walls to measure", "draw the plan (plan_room) or build walls first")
    pts, gz, src = _plot(d, plot)
    req = _parse_req(setbacks, "setbacks")
    headers = ["Level", "Built-up m2", "Built-up sq ft", "Carpet m2", "Carpet sq ft", "Balcony m2", "Walls m2"]
    rows = []
    tb = tc = tbal = 0.0
    for k, a in lv_areas.items():
        tb, tc, tbal = tb + a["built"], tc + a["carpet"], tbal + a["balcony"]
        rows.append([k or "Ground (no level)", "%.2f" % (a["built"] / 1e6), "%.0f" % (a["built"] / SQFT),
                     "%.2f" % (a["carpet"] / 1e6), "%.0f" % (a["carpet"] / SQFT), "%.2f" % (a["balcony"] / 1e6),
                     "%.2f" % (a["walls"] / 1e6)])
    rows.append(["TOTAL", "%.2f" % (tb / 1e6), "%.0f" % (tb / SQFT), "%.2f" % (tc / 1e6), "%.0f" % (tc / SQFT),
                 "%.2f" % (tbal / 1e6), ""])
    notes, res, issues = [], {}, []
    if not any(a["has_walls"] for a in lv_areas.values()):
        notes.append("Walls not built yet: built-up = room outlines; carpet = room areas.")
    notes.append("Carpet area = clear floor inside the walls, balconies/verandahs/terraces excluded (RERA).")
    first = list(lv_areas.values())[0]
    if pts is not None:
        pf = _face(pts)
        pa = pf.Area
        ratio = tb / pa
        cov = first["built"] / pa * 100.0
        notes.append("Plot %s: %s. FSI (FAR) = %.2f. Ground coverage = %.1f%%." % (src, _sq2(pa), ratio, cov))
        res.update({"plot_area": "%.2f m2" % (pa / 1e6), "fsi": round(ratio, 3), "coverage": round(cov, 1)})
        if fsi is not None:
            lim = float(fsi)
            ok = ratio <= lim + 1e-9
            notes.append("FSI allowed %.2f: %s (max built-up %s)" % (lim, "OK" if ok else "EXCEEDED", _sq2(lim * pa)))
            if not ok:
                issues.append("FSI %.2f > %.2f" % (ratio, lim))
        if coverage is not None:
            lim = float(str(coverage).rstrip("% "))
            ok = cov <= lim + 1e-9
            notes.append("Coverage allowed %.0f%%: %s" % (lim, "OK" if ok else "EXCEEDED"))
            if not ok:
                issues.append("coverage %.1f%% > %.0f%%" % (cov, lim))
        foot = None
        for a in lv_areas.values():
            if a["foot"] is not None:
                foot = a["foot"] if foot is None else foot.fuse(a["foot"])
        sides = _setbacks(pts, foot, front, d) if foot is not None else []
        res["setbacks"] = {}
        for i, (role, comp, dist) in enumerate(sides):
            need = req.get(role, req.get(comp, req.get("all")))
            if role == "side" and need is None:
                need = req.get("left", req.get("right"))
            st = ""
            if need is not None:
                st = " (need %s: %s)" % (fl(need), "OK" if dist >= need - 1 else "SHORT")
                if dist < need - 1:
                    issues.append("%s setback %s < %s" % (role, fl(dist), fl(need)))
            notes.append("Setback edge %d %s (%s): %s%s" % (i, role, comp, fl(dist), st))
            res["setbacks"]["%d %s %s" % (i, role, comp)] = fl(dist)
    elif fsi is not None or setbacks is not None or coverage is not None:
        _fail("no plot to check FSI/coverage/setbacks against", "give plot='0,0; 15m,0; 15m,30m; 0,30m' or make the "
                                                                "site with terrain plot=...")
    grp, pages = _table(d, "Area statement", headers, rows, notes, "Area statement")
    s = "Built-up %s, carpet %s (%d level%s)" % (_sq2(tb), _sq2(tc), len(lv_areas), "" if len(lv_areas) == 1 else "s")
    if "fsi" in res:
        s += "; plot %s, FSI %.2f, coverage %.1f%%" % (res["plot_area"], res["fsi"], res["coverage"])
    if res.get("setbacks"):
        s += "; setbacks " + ", ".join("%s %s" % (k.split(" ", 1)[1], v) for k, v in res["setbacks"].items())
    s += ("; ISSUES: " + "; ".join(issues)) if issues else (" - all limits met" if (fsi or coverage or setbacks) else "")
    sh = _spreadsheet(d, "Area statement", headers, rows + [[n] for n in notes])   # last: see schedule
    res.update({"id": grp.Label, "summary": s, "built_up": "%.2f m2" % (tb / 1e6), "carpet": "%.2f m2" % (tc / 1e6),
                "levels": {k or "-": {"built_up": "%.2f m2" % (a["built"] / 1e6), "carpet": "%.2f m2" % (a["carpet"] / 1e6)}
                           for k, a in lv_areas.items()}, "issues": issues, "spreadsheet": sh.Label, "pages": pages})
    return res


def _setbacks(pts, foot, front, d):
    """[(front/rear/side, compass, clear distance)] per plot edge (CCW plot: outward normal on the right)."""
    n = len(pts)
    normals = []
    for i in range(n):
        a, b = pts[i], pts[(i + 1) % n]
        u = Vector(b.x - a.x, b.y - a.y, 0)
        u.normalize()
        normals.append(Vector(u.y, -u.x, 0))
    if front is not None:
        s = str(front).strip().lower()
        if s.isdigit():
            fi = int(s)
            if fi >= n:
                _fail("front edge %d does not exist (plot has %d edges)" % (fi, n))
        else:
            want = {"north": Vector(0, 1, 0), "south": Vector(0, -1, 0), "east": Vector(1, 0, 0),
                    "west": Vector(-1, 0, 0)}.get(s)
            if want is None:
                _fail("front must be an edge number or north/south/east/west")
            fi = max(range(n), key=lambda i: normals[i].dot(want))
    else:
        meta = finish._meta(d, "AIPlot") or {}
        fi = meta.get("gate_edge")
        if fi is None or fi >= n:
            fi = max(range(n), key=lambda i: normals[i].dot(Vector(0, -1, 0)))
    ri = min(range(n), key=lambda i: normals[i].dot(normals[fi]))
    out = []
    for i in range(n):
        e = Part.makeLine(Vector(pts[i].x, pts[i].y, 0), Vector(pts[(i + 1) % n].x, pts[(i + 1) % n].y, 0))
        dist = e.distToShape(foot)[0]
        out.append(("front" if i == fi else "rear" if i == ri else "side", _compass(normals[i]), dist))
    return out


# ------------------------------------------------------------------ section at any line

@tool("section_cut", "Section drawing sheet at any cut line start->end (looking left of it, or look=right): cut "
      "walls/slabs/roofs filled dark, what lies beyond in outline, level lines with heights; also a TechDraw page")
def section_cut(start, end, name="B-B", look="left", depth=None, origin=None):
    from .drawings import _facing, _project
    from .sheetpage import paint, pages_for
    d = _doc()
    a, b = units.point(start), units.point(end)
    u = Vector(b.x - a.x, b.y - a.y, 0)
    if u.Length < 100:
        _fail("start and end are too close", "draw the cut line across the building")
    u.normalize()
    lk = str(look).strip().lower()
    if lk not in ("left", "right"):
        _fail("look must be left or right (of the start->end line)")
    v = Vector(-u.y, u.x, 0) if lk == "left" else Vector(u.y, -u.x, 0)
    objs = [o for o in _buildings(d) if getattr(o, "AIBimx", "") not in SITE_KINDS]
    if not objs:
        _fail("nothing to cut", "build walls, slabs or roofs first")
    theta = 90.0 - math.degrees(math.atan2(v.y, v.x))
    bb = FreeCAD.BoundBox()
    for o in objs:
        bb.add(o.Shape.BoundBox)
    big = bb.DiagonalLength * 2 + 10000
    dep = units.length(depth) if depth is not None else big
    title = "Section %s" % name
    grp, S = _sheet(d, title)
    at = units.point(origin) if origin else _spot(d)[0]
    span = max(bb.XLength, bb.YLength, bb.ZLength)
    t = max(span / 70.0, 60.0)
    s = S(d, grp, at, t)

    def turned(sh):
        c = sh.copy()
        c.translate(Vector(-a.x, -a.y, 0))
        c.rotate(Vector(0, 0, 0), Vector(0, 0, 1), theta)
        return c
    box = Part.makeBox(big * 2, dep, bb.ZLength + 4000, Vector(-big, 0.5, bb.ZMin - 2000))
    kept, poche = [], []
    for o in objs:
        try:
            sh = turned(o.Shape)
            if not sh.BoundBox.intersect(box.BoundBox):
                continue
            k = sh.common(box)
            if not k.isNull() and k.Volume > 1.0:
                kept.append(k)
            for w in sh.slice(Vector(0, 1, 0), 0.5):
                if w.isClosed():
                    poche.append(Part.Face(w))
        except Exception:
            continue
    if not kept:
        d.removeObject(grp.Name)
        _fail("the cut line misses the building", "the building spans x %s..%s, y %s..%s" % (
            fl(bb.XMin), fl(bb.XMax), fl(bb.YMin), fl(bb.YMax)))
    solid = d.addObject("Part::Feature", "SectionSolid")
    solid.Shape = Part.makeCompound(kept)
    solid.Label = title + " solid"
    _hide(solid)
    s.add(solid)
    p = _project(s, [solid], Vector(0, 1, 0), color=(0.05, 0.05, 0.05), width=1.4, label="section " + name)
    if p is None:
        _fail("could not project the section")
    pb = p.Shape.BoundBox
    p.Placement.Base = s.off + Vector(-pb.XMin, 0, 0)
    if poche:
        ps = _facing(Part.makeCompound(poche), Vector(0, 1, 0))
        ps.translate(s.off + Vector(-pb.XMin, 0, t * 0.01 - ps.BoundBox.ZMin))
        po = d.addObject("Part::Feature", "SectionCut")
        po.Shape = ps
        paint(po, fill=(0.25, 0.25, 0.27), line=(0.05, 0.05, 0.05))
        po.Label = "section cut"
        s.add(po)
    W = pb.XLength
    s.line([Vector(-t, bb.ZMin, 0), Vector(W + t, bb.ZMin, 0)], (0.2, 0.2, 0.2), 2.0, label="ground line")
    for lv in _levels(d):
        zz = lv.Placement.Base.z
        s.line([Vector(-t * 3, zz, 0), Vector(W + t, zz, 0)], (0.4, 0.4, 0.4), 0.8, dashed=True, label="level line")
        s.text("%s %s%s" % (lv.Label, "+" if zz >= 0 else "", fl(zz)), Vector(W + t * 1.5, zz, 0), t * 0.8,
               label="level ")
    s.text("SECTION %s (looking %s)" % (name, _compass(v)), Vector(0, pb.YMin - t * 2.5, 0), t)
    s.frame(FreeCAD.BoundBox(0, min(pb.YMin, bb.ZMin), 0, W, pb.YMax, 0), title, "Scale 1:50")
    mark_grp = finish.group(d, "Section lines")
    ln = Draft.make_wire([Vector(a.x, a.y, bb.ZMin), Vector(b.x, b.y, bb.ZMin)])
    paint(ln, line=(0.8, 0.1, 0.1), width=2.0, dashed=True)
    ln.Label = _free_label(d, "Section %s line" % name)
    mark_grp.addObject(ln)
    d.recompute()
    pages = pages_for(d, [(grp, grp.AISheetTitle)], "Section")
    return {"id": grp.Label, "summary": "%s: cut %s long from (%s, %s) to (%s, %s), looking %s; %d element(s) shown, "
                                        "%d cut face(s) filled; page %s" % (
                                            title, fl((b - a).Length), fl(a.x), fl(a.y), fl(b.x), fl(b.y), _compass(v),
                                            len(kept), len(poche), ", ".join(pages) or "none"),
            "pages": pages, "cut_faces": len(poche)}


# ------------------------------------------------------------------ site

def _slope(v):
    """'2%', '1:20', '3deg', 2 (percent) -> rise per run."""
    s = str(v).strip().lower()
    try:
        if s.endswith("%"):
            return float(s[:-1]) / 100.0
        if ":" in s:
            a, b = s.split(":")
            return float(a) / float(b)
        if s.endswith(("deg", "°")):
            return math.tan(math.radians(units.angle(s)))
        return float(s) / 100.0
    except (ValueError, ZeroDivisionError, units.UnitError):
        _fail("cannot read slope %r" % v, "e.g. slope=2% or 1:40 or 3deg")


def _dir_vec(v):
    s = str(v).strip().lower()
    named = {"north": (0, 1), "south": (0, -1), "east": (1, 0), "west": (-1, 0)}
    if s in named:
        return Vector(named[s][0], named[s][1], 0)
    a = _direction(v)
    return Vector(math.cos(a), math.sin(a), 0)


@tool("terrain", "Site ground: flat or sloped (slope=2% falling toward slope_dir) under a plot boundary (plot "
      "points or width+depth from origin); thickness; remembered as the plot for compound_wall and area_statement")
def terrain(plot=None, width=None, depth=None, origin="0,0", slope="0", slope_dir="south", elevation="0",
            thickness="500mm", margin="0", name=None):
    d = _doc()
    if plot is not None:
        pts = _ccw(_points(plot))
    elif width is not None and depth is not None:
        o = units.point(origin)
        w, dp = units.length(width), units.length(depth)
        if w <= 0 or dp <= 0:
            _fail("width and depth must be above 0")
        pts = [o, o + Vector(w, 0, 0), o + Vector(w, dp, 0), o + Vector(0, dp, 0)]
    else:
        _fail("give plot='x,y; ...' or width + depth", "e.g. terrain width=30ft depth=40ft (a 30x40 site)")
    if len(pts) < 3:
        _fail("a plot needs 3+ corners")
    pf = _face(pts)
    if pf.Area < 1e6:
        _fail("plot is under 1 m2", "bare numbers are mm; give units, e.g. width=12m")
    g = _slope(slope)
    if abs(g) > 1.0:
        _fail("slope steeper than 100%", "ground slopes are usually under 10%")
    dv = _dir_vec(slope_dir)
    z0, th, mg = units.length(elevation), units.length(thickness), units.length(margin)
    if th <= 0 or mg < 0:
        _fail("thickness must be above 0, margin 0 or more")
    ground = pf.makeOffset2D(mg, join=2) if mg > 0 else pf
    gp = [Vector(v.Point.x, v.Point.y, 0) for v in ground.OuterWire.OrderedVertexes]
    c = pf.CenterOfMass

    def zat(p):   # falls toward slope_dir
        return z0 - g * ((p.x - c.x) * dv.x + (p.y - c.y) * dv.y)
    zb = min(zat(p) for p in gp) - th
    top = [Vector(p.x, p.y, zat(p)) for p in gp]
    bot = [Vector(p.x, p.y, zb) for p in gp]
    faces = [Part.Face(Part.makePolygon(top + [top[0]])), Part.Face(Part.makePolygon(bot + [bot[0]]))]
    for i in range(len(gp)):
        j = (i + 1) % len(gp)
        faces.append(Part.Face(Part.makePolygon([bot[i], bot[j], top[j], top[i], bot[i]])))
    solid = Part.Solid(Part.Shell(faces))
    if solid.Volume < 0:
        solid.reverse()
    with _guard(d):
        s, lbl = _struct(d, solid, name, "Terrain", "Geographic Element", "terrain", "earth grass", None,
                         (0.42, 0.55, 0.3))
        bnd = Draft.make_wire([Vector(p.x, p.y, zat(p) + 5) for p in pts], closed=True, face=False)
        bnd.Label = lbl + " plot boundary"
        from .sheetpage import paint
        paint(bnd, line=(0.8, 0.1, 0.1), width=2.0, dashed=True)
        d.recompute()
        if s.Shape.isNull() or not s.Shape.isValid():
            _fail("terrain shape is invalid", "check the plot points do not cross")
        finish._set_meta(d, "AIPlot", {"pts": [[p.x, p.y] for p in pts], "z": z0, "terrain": lbl, "slope": g,
                                       "dir": [dv.x, dv.y]})
    fall = g * max((p - c).dot(dv) for p in pts) - g * min((p - c).dot(dv) for p in pts)
    return {"id": lbl, "summary": "Terrain under a %s plot (%s x %s), %s at the centre%s, %s thick" % (
        _sq2(pf.Area), fl(pf.BoundBox.XLength), fl(pf.BoundBox.YLength), fl(z0),
        ", sloping %.1f%% down toward %s (falls %s across the plot)" % (g * 100, _compass(dv), fl(fall)) if g else
        ", flat", fl(th)), "plot_area": "%.2f m2" % (pf.Area / 1e6)}


def _ground_z(d, p=None):
    meta = finish._meta(d, "AIPlot") or {}
    z = meta.get("z", 0.0)
    if p is not None and meta.get("slope"):
        pts = [Vector(x, y, 0) for x, y in meta["pts"]]
        c = _face(pts).CenterOfMass
        dv = Vector(meta["dir"][0], meta["dir"][1], 0)
        z -= meta["slope"] * ((p.x - c.x) * dv.x + (p.y - c.y) * dv.y)
    return z


@tool("compound_wall", "Boundary (compound) wall around the plot (or outline=) with a gate opening: height, "
      "thickness, gate_width, gate_side (edge number or north/south/east/west), gate_offset; gate leaf of steel")
def compound_wall(outline=None, height="1.8m", thickness="230mm", gate_width="3.5m", gate_side=None,
                  gate_offset=None, gate=True, name=None):
    d = _doc()
    if outline is not None:
        pts = _ccw(_points(outline))
    else:
        meta = finish._meta(d, "AIPlot")
        if not meta:
            _fail("no plot to wall in", "make the site with terrain plot=... first, or give outline=")
        pts = _ccw([Vector(x, y, 0) for x, y in meta["pts"]])
    n = len(pts)
    h, t, gw = units.length(height), units.length(thickness), units.length(gate_width)
    if h <= 0 or t <= 0 or gw < 0:
        _fail("height and thickness must be above 0")
    normals = []
    for i in range(n):
        a, b = pts[i], pts[(i + 1) % n]
        u = Vector(b.x - a.x, b.y - a.y, 0)
        u.normalize()
        normals.append(Vector(u.y, -u.x, 0))
    if gate_side is None:
        k = max(range(n), key=lambda i: normals[i].dot(Vector(0, -1, 0)))
    elif str(gate_side).strip().isdigit():
        k = int(gate_side)
        if k >= n:
            _fail("edge %d does not exist" % k, "edges 0..%d (edge i runs from corner i to i+1)" % (n - 1))
    else:
        want = _dir_vec(gate_side)
        k = max(range(n), key=lambda i: normals[i].dot(want))
    a, b = pts[k], pts[(k + 1) % n]
    L = (b - a).Length
    u = (b - a)
    u.normalize()
    off = units.length(gate_offset) if gate_offset is not None else (L - gw) / 2.0
    if gw > L - 2 * t:
        _fail("gate %s does not fit on edge %d (%s long)" % (fl(gw), k, fl(L)),
              "gate_width at most %s on this edge, or pick another gate_side" % fl(L - 2 * t))
    if gw > 0 and (off < t or off + gw > L - t):
        _fail("gate at %s does not fit on edge %d (%s long)" % (fl(off), k, fl(L)),
              "gate_offset between %s and %s" % (fl(t), fl(L - t - gw)))
    zs = [_ground_z(d, p) for p in pts]
    zb, zt = min(zs), max(zs)
    hh = h + (zt - zb)
    if gw > 0:
        g0, g1 = a + u * off, a + u * (off + gw)
        path = [g1] + [pts[(k + 1 + i) % n] for i in range(n)] + [g0]
        path = [p for i, p in enumerate(path) if i == 0 or (p - path[i - 1]).Length > 1.0]
    else:
        path = list(pts)
    with _guard(d):
        res = _make_wall(path, t, hh, "left", gw <= 0, None, zb, name or _free_label(d, "Compound wall"))
        wl = d.getObjectsByLabel(res["id"])[0]
        _tag(wl, "compound wall", "brick masonry plastered")
        made = [res["id"]]
        if gw > 0 and units.boolean(gate, "gate"):
            nin = Vector(-u.y, u.x, 0)
            leaf = Part.makeBox(gw - 40, 40, h - 250, Vector(20, 0, 100))
            leaf.rotate(Vector(0, 0, 0), Vector(0, 0, 1), math.degrees(math.atan2(u.y, u.x)))
            leaf.translate(Vector(a.x, a.y, _ground_z(d, (g0 + g1) * 0.5)) + u * off + nin * (t / 2.0 - 20))
            gt, gl = _struct(d, leaf, _free_label(d, "Gate"), "Gate", "Door", "gate", "steel", None, (0.2, 0.2, 0.22))
            made.append(gl)
        meta = finish._meta(d, "AIPlot") or {}
        if outline is None:
            meta["gate_edge"] = k
            finish._set_meta(d, "AIPlot", meta)
        d.recompute()
    return {"id": res["id"], "ids": made, "summary": "Compound wall %s long, %s high, %s thick around the plot%s" % (
        fl(sum((path[i + 1] - path[i]).Length for i in range(len(path) - 1))), fl(h), fl(t),
        "; %s gate on edge %d (%s side) at %s" % (fl(gw), k, _compass(normals[k]), fl(off)) if gw > 0 else ""),
            "gate_edge": k}


FEATURES = ("driveway", "path", "pool", "lawn", "tree", "parking")


@tool("site_feature", "Landscape and site items: kind = driveway, path (points + width), pool (depth), lawn, tree "
      "(at points, height, crown), parking (bays at a corner, count, direction); outline or at (corner) + width + depth")
def site_feature(kind, outline=None, at=None, width=None, depth=None, points=None, height=None, diameter=None,
                 count=None, direction="+x", bay="2.5x5m", name=None):
    d = _doc()
    kind = str(kind).strip().lower()
    if kind not in FEATURES:
        _fail("unknown kind %r" % kind, "one of: " + ", ".join(FEATURES))

    def rect_or_outline(default_depth=None):
        if outline is not None:
            return _ccw(_points(outline))
        if at is None or width is None:
            _fail("give outline='x,y; ...' or at (corner) + width + depth", "e.g. site_feature kind=%s at=2m,1m "
                                                                             "width=3m depth=6m" % kind)
        o = units.point(at)
        w = units.length(width)
        dp = units.length(depth) if depth is not None else default_depth
        if dp is None or w <= 0 or dp <= 0:
            _fail("width and depth must be above 0")
        return [o, o + Vector(w, 0, 0), o + Vector(w, dp, 0), o + Vector(0, dp, 0)]
    made, extra = [], ""
    with _guard(d):
        if kind in ("driveway", "lawn"):
            pts = rect_or_outline()
            f = _face(pts)
            gz = _ground_z(d, f.CenterOfMass)
            th = 150.0 if kind == "driveway" else 40.0
            sh = f.extrude(Vector(0, 0, th)).translated(Vector(0, 0, gz - th + 20))
            o, lbl = _part(d, sh, name, kind.capitalize(), kind, "concrete pavers" if kind == "driveway" else "grass",
                           (0.6, 0.58, 0.55) if kind == "driveway" else (0.3, 0.55, 0.22))
            made.append(o)
            extra = _sq2(f.Area)
        elif kind == "path":
            if points is None:
                _fail("a path needs points='x,y; x,y' (its centre line) and width")
            pp = _points(points)
            w = units.length(width) if width is not None else 1200.0
            wire = Part.makePolygon([Vector(p.x, p.y, 0) for p in pp])
            if w <= 0:
                _fail("path width must be above 0")
            fs = []
            for a, b in zip(pp, pp[1:]):
                u = Vector(b.x - a.x, b.y - a.y, 0)
                if u.Length < 1.0:
                    continue
                nl = Vector(-u.y, u.x, 0).normalize() * (w / 2.0)
                a0, b0 = Vector(a.x, a.y, 0), Vector(b.x, b.y, 0)
                fs.append(Part.Face(Part.makePolygon([a0 - nl, b0 - nl, b0 + nl, a0 + nl, a0 - nl])))
            fs += [Part.Face(Part.Wire(Part.makeCircle(w / 2.0, Vector(p.x, p.y, 0)))) for p in pp[1:-1]]
            if not fs:
                _fail("the path has no length", "give 2+ distinct points")
            f = fs[0].fuse(fs[1:]).removeSplitter() if len(fs) > 1 else fs[0]
            gz = _ground_z(d, pp[0])
            sh = f.extrude(Vector(0, 0, 75)).translated(Vector(0, 0, gz - 55))
            o, lbl = _part(d, sh, name, "Path", "path", "stone pavers", (0.7, 0.66, 0.6))
            made.append(o)
            extra = "%s long, %s wide" % (fl(wire.Length), fl(w))
        elif kind == "pool":
            pts = rect_or_outline()
            f = _face(pts)
            dp = units.length(height) if height is not None else 1500.0
            gz = _ground_z(d, f.CenterOfMass)
            water = f.extrude(Vector(0, 0, dp - 150)).translated(Vector(0, 0, gz - dp))
            cop = f.makeOffset2D(300.0, join=2).cut(f).extrude(Vector(0, 0, 50)).translated(Vector(0, 0, gz))
            o, lbl = _part(d, water, name, "Pool", "pool water", "pool water glass", (0.25, 0.6, 0.8))
            c, _l = _part(d, cop, lbl + " coping", "Coping", "coping", "stone", (0.85, 0.83, 0.78))
            made += [o, c]
            meta = finish._meta(d, "AIPlot") or {}
            ter = d.getObjectsByLabel(meta.get("terrain", "")) if meta.get("terrain") else []
            if ter and Draft.getType(ter[0]) == "Structure":
                v = d.addObject("Part::Feature", "Void")
                v.Shape = f.extrude(Vector(0, 0, dp + 50)).translated(Vector(0, 0, gz - dp))
                v.Label = lbl + " cavity"
                _tag(v, "void")
                _hide(v)
                ter[0].Subtractions = list(ter[0].Subtractions) + [v]
                extra = ", dug into %s" % ter[0].Label
            extra = "%s, %s deep, water %s%s" % (_sq2(f.Area), fl(dp), units.fmt_volume(water.Volume), extra)
        elif kind == "tree":
            if at is None and points is None:
                _fail("a tree needs at='x,y' (or several 'x,y; x,y')")
            pp = _pts_any(at if at is not None else points)
            hh = units.length(height) if height is not None else 6000.0
            cr = units.length(diameter) if diameter is not None else hh * 0.6
            if hh <= 500 or cr <= 0:
                _fail("height must be over 500 mm and the crown above 0")
            for p in pp:
                gz = _ground_z(d, p)
                trunk = Part.makeCylinder(max(80.0, hh / 40.0), hh - cr * 0.6, Vector(p.x, p.y, gz))
                crown = Part.makeSphere(cr / 2.0, Vector(p.x, p.y, gz + hh - cr / 2.0))
                sh = Part.makeCompound([trunk, crown])
                o, lbl = _part(d, sh, name if (name and len(pp) == 1) else None, "Tree", "tree", "tree foliage",
                               (0.25, 0.45, 0.2))
                vo = getattr(o, "ViewObject", None)
                if vo is not None:
                    vo.DiffuseColor = [(0.4, 0.28, 0.18)] * len(trunk.Faces) + [(0.25, 0.45, 0.2)] * len(crown.Faces)
                made.append(o)
            extra = "%d tree(s) %s high, crown %s" % (len(pp), fl(hh), fl(cr))
        else:
            if at is None:
                _fail("parking needs at='x,y' (a corner of the first bay) and count")
            o0 = units.point(at)
            n = int(count) if count is not None else 1
            if not 1 <= n <= 60:
                _fail("count must be 1 to 60")
            bw, bl = _size2(bay, "bay")
            dv = _dir_vec(direction)
            ang = math.degrees(math.atan2(dv.y, dv.x))
            gz = _ground_z(d, o0)
            pave = Part.makeBox(bw * n, bl, 150, Vector(0, 0, -130))
            lines = [Part.makeBox(100, bl * 0.9, 25, Vector(i * bw - 50, 0, 20)) for i in range(n + 1)]
            for s_ in [pave] + lines:
                s_.rotate(Vector(0, 0, 0), Vector(0, 0, 1), ang)
                s_.translate(Vector(o0.x, o0.y, gz))
            o, lbl = _part(d, pave, name, "Parking", "parking", "asphalt", (0.3, 0.3, 0.32))
            m, _l = _part(d, Part.makeCompound(lines), lbl + " markings", "Markings", "parking", "white paint",
                          (0.95, 0.95, 0.95))
            made += [o, m]
            extra = "%d bay(s) %s x %s (%s)" % (n, fl(bw), fl(bl), _sq2(bw * n * bl))
        d.recompute()
        for o in made:
            if o.Shape.isNull() or not o.Shape.isValid():
                _fail("%s came out invalid" % o.Label, "check the outline")
    meta = finish._meta(d, "AIPlot")
    warn = ""
    if meta:
        pf = _face([Vector(x, y, 0) for x, y in meta["pts"]])
        bbm = made[0].Shape.BoundBox
        if not pf.isInside(Vector(bbm.Center.x, bbm.Center.y, 0), 1.0, True):
            warn = "; warning: it lies outside the plot"
    return {"id": made[0].Label, "ids": [o.Label for o in made],
            "summary": "%s %s%s" % (kind.capitalize(), extra, warn)}


# ------------------------------------------------------------------ quantity takeoff

def _vert_area(sh):
    return sum(f.Area for f in sh.Faces if abs(f.normalAt(*_mid_uv(f)).z) < 0.1)


def _mid_uv(f):
    u0, u1, v0, v1 = f.ParameterRange
    return (u0 + u1) / 2.0, (v0 + v1) / 2.0


def takeoff_rows(d, brick="190x90x90mm", mortar="10mm", dado="2.1m"):
    """(rows [item, qty, unit, note], concrete dict, walls, rooms) of the model; cost_estimate prices these."""
    rows = []
    bl, bw = _size2(brick.rsplit("x", 1)[0] if str(brick).count("x") == 2 else brick, "brick")
    bh = units.length(str(brick).rsplit("x", 1)[1]) if str(brick).count("x") == 2 else bw
    m = units.length(mortar)
    dado_h = units.length(dado)
    conc = {}
    for o in d.Objects:
        if getattr(o, "AIBimx", "") in SITE_KINDS + ("void", "railing glass", "skylight glass", "gate"):
            continue
        sh = getattr(o, "Shape", None)
        if sh is None or sh.isNull() or not sh.Solids:
            continue
        t = Draft.getType(o)
        ifc = getattr(o, "IfcType", "")
        if t == "Structure" and ifc in ("Slab", "Column", "Beam", "Stair", "Footing", "Roof"):
            conc.setdefault(ifc, [0, 0.0])
            conc[ifc][0] += 1
            conc[ifc][1] += sh.Volume
        elif t == "Roof":
            conc.setdefault("Roof", [0, 0.0])
            conc["Roof"][0] += 1
            conc["Roof"][1] += sh.Volume
        elif t == "Stairs":
            conc.setdefault("Stair", [0, 0.0])
            conc["Stair"][0] += 1
            conc["Stair"][1] += sh.Volume
    names = {"Slab": "Slabs", "Column": "Columns", "Beam": "Beams", "Stair": "Stairs", "Footing": "Footings",
             "Roof": "Roof"}
    total_c = 0.0
    for k in ("Slab", "Column", "Beam", "Stair", "Footing", "Roof"):
        if k in conc:
            n, v = conc[k]
            total_c += v
            rows.append(["Concrete - %s" % names[k], "%.3f" % (v / 1e9), "m3", "%d item(s)" % n])
    if conc:
        rows.append(["Concrete - total", "%.3f" % (total_c / 1e9), "m3", "RCC/PCC as modelled"])
    walls = [w for w in d.Objects if Draft.getType(w) == "Wall" and not w.Shape.isNull() and w.Shape.Solids]
    wv = sum(w.Shape.Volume for w in walls)
    wl = sum(getattr(w, "Length", None).Value if getattr(w, "Length", None) is not None else 0.0 for w in walls)
    plaster = sum(_vert_area(w.Shape) for w in walls)
    if walls:
        per = (bl + m) * (bw + m) * (bh + m)
        bricks = wv / per
        rows += [["Walls - masonry volume (net of openings)", "%.3f" % (wv / 1e9), "m3", "%d wall(s)" % len(walls)],
                 ["Walls - length", "%.2f" % (wl / 1e3), "m", "centrelines"],
                 ["Bricks/blocks %s x %s x %s" % (fl(bl), fl(bw), fl(bh)), "%d" % math.ceil(bricks), "nos",
                  "with %s joints, no wastage" % fl(m)],
                 ["Mortar", "%.3f" % ((wv - bricks * bl * bw * bh) / 1e9), "m3", "joints"],
                 ["Plaster - walls, both faces", "%.2f" % (plaster / 1e6), "m2", "incl. reveals"]]
    layered = {}
    for w in walls:   # wall build-ups from wall_layers: volume per layer material
        mm = getattr(w, "Material", None)
        if mm is not None and Draft.getType(mm) == "MultiMaterial" and sum(mm.Thicknesses or [0]) > 0:
            tot = float(sum(mm.Thicknesses))
            for m, t in zip(mm.Materials, mm.Thicknesses):
                nm = m.Label if m is not None else "layer"
                layered[nm] = layered.get(nm, 0.0) + w.Shape.Volume * t / tot
    for nm, v in sorted(layered.items()):
        rows.append(["Wall layer - %s" % nm, "%.3f" % (v / 1e9), "m3", "wall_layers build-up"])
    rooms = _all_rooms(d)
    lv_areas = _level_areas(d) if (rooms or walls) else {}
    floor = sum(c for a in lv_areas.values() for _n, c in a["rooms"])
    wet = [r for r in rooms if finish.kind_of(r["name"]) in ("wet", "kitchen")]
    clear = {n: c for a in lv_areas.values() for n, c in a["rooms"]}
    tile_floor = sum(clear.get(r["name"], _face(r["pts"]).Area) for r in wet)
    tile_wall = sum(_face(r["pts"]).OuterWire.Length * dado_h for r in wet if finish.kind_of(r["name"]) == "wet")
    if rooms:
        rows += [["Flooring - all rooms", "%.2f" % (floor / 1e6), "m2", "clear floor"],
                 ["Tiles - wet room and kitchen floors", "%.2f" % (tile_floor / 1e6), "m2", "%d room(s)" % len(wet)],
                 ["Tiles - wet room walls (dado %s)" % fl(dado_h), "%.2f" % (tile_wall / 1e6), "m2", "before openings"],
                 ["Paint - walls and ceilings", "%.2f" % ((plaster + floor - tile_wall) / 1e6), "m2",
                  "plastered faces + ceilings - tiled dado"]]
    for door in (True, False):
        ws = _windows(d, door)
        if ws:
            kinds = {}
            for o in ws:
                k = "%s x %s" % (fl(o.Width.Value), fl(o.Height.Value))
                kinds[k] = kinds.get(k, 0) + 1
            rows.append(["Doors" if door else "Windows", "%d" % len(ws), "nos",
                         ", ".join("%s x%d" % kv for kv in sorted(kinds.items()))])
    cws = [o for o in d.Objects if Draft.getType(o) == "CurtainWall" and not o.Shape.isNull()]
    if cws:
        ga = sum(sum(e.Length for e in c.Base.Shape.Edges) * c.Height.Value for c in cws if c.Base is not None)
        rows.append(["Curtain wall glazing", "%.2f" % (ga / 1e6), "m2", "%d wall(s)" % len(cws)])
    rails = [o for o in d.Objects if getattr(o, "AIBimx", "") in ("railing", "balcony")]
    if rails:
        rows.append(["Railings", "%d" % len(rails), "runs", ", ".join(o.Label for o in rails)[:60]])
    if not rows:
        _fail("nothing to measure", "build walls, slabs, columns or rooms first")
    return rows, conc, walls, rooms


@tool("takeoff", "Quantity takeoff / BOQ: concrete of slabs, columns, beams, stairs; wall volume, area and brick/"
      "block count; plaster and paint area; flooring and tile area; door/window counts; writes a CSV + spreadsheet")
def takeoff(brick="190x90x90mm", mortar="10mm", dado="2.1m", csv_path=None):
    d = _doc()
    rows, conc, walls, rooms = takeoff_rows(d, brick, mortar, dado)
    headers = ["Item", "Quantity", "Unit", "Note"]
    path = csv_path or os.path.join(os.path.dirname(d.FileName) if d.FileName else tempfile.gettempdir(),
                                    "%s_takeoff.csv" % d.Name)
    with open(path, "w", newline="") as fh:
        wr = csv.writer(fh)
        wr.writerow(headers)
        wr.writerows(rows)
    q = {r[0]: r[1] for r in rows}
    parts = []
    if conc:
        parts.append("concrete %s m3" % q["Concrete - total"])
    if walls:
        parts.append("masonry %s m3 (~%s bricks), plaster %s m2" % (
            q["Walls - masonry volume (net of openings)"], next(r[1] for r in rows if r[0].startswith("Bricks")),
            q["Plaster - walls, both faces"]))
    if rooms:
        parts.append("flooring %s m2, tiles %s m2" % (q["Flooring - all rooms"], q["Tiles - wet room and kitchen floors"]))
    sh = _spreadsheet(d, "Quantity takeoff", headers, rows)   # last: undoing a new Spreadsheet after a failure crashes
    return {"id": sh.Label, "summary": "Takeoff (%d lines): %s; CSV %s" % (len(rows), "; ".join(parts) or "openings only",
                                                                         path), "csv": path, "lines": len(rows)}


# ------------------------------------------------------------------ sun study

CITIES = {"delhi": (28.61, 77.21, 5.5), "new delhi": (28.61, 77.21, 5.5), "mumbai": (19.08, 72.88, 5.5),
          "bengaluru": (12.97, 77.59, 5.5), "bangalore": (12.97, 77.59, 5.5), "chennai": (13.08, 80.27, 5.5),
          "hyderabad": (17.39, 78.49, 5.5), "kolkata": (22.57, 88.36, 5.5), "pune": (18.52, 73.86, 5.5),
          "ahmedabad": (23.02, 72.57, 5.5), "jaipur": (26.91, 75.79, 5.5), "kochi": (9.93, 76.27, 5.5),
          "lucknow": (26.85, 80.95, 5.5), "chandigarh": (30.73, 76.78, 5.5), "goa": (15.49, 73.83, 5.5),
          "visakhapatnam": (17.69, 83.22, 5.5), "vijayawada": (16.51, 80.65, 5.5), "nellore": (14.44, 79.99, 5.5),
          "tirupati": (13.63, 79.42, 5.5), "coimbatore": (11.02, 76.96, 5.5), "london": (51.51, -0.13, 0.0),
          "new york": (40.71, -74.01, -5.0), "jacksonville": (30.33, -81.66, -5.0), "dubai": (25.2, 55.27, 4.0),
          "singapore": (1.35, 103.82, 8.0), "sydney": (-33.87, 151.21, 10.0), "tokyo": (35.68, 139.69, 9.0),
          "san francisco": (37.77, -122.42, -8.0)}


def _location(v):
    s = str(v).strip().lower()
    if s in CITIES:
        return CITIES[s]
    m = re.match(r"^\s*(-?[\d.]+)\s*([ns])?\s*,\s*(-?[\d.]+)\s*([ew])?\s*$", s)
    if not m:
        _fail("unknown location %r" % v, "give 'lat,lon' (e.g. 17.39,78.49) or a city: " + ", ".join(sorted(CITIES)))
    lat = float(m.group(1)) * (-1 if m.group(2) == "s" else 1)
    lon = float(m.group(3)) * (-1 if m.group(4) == "w" else 1)
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        _fail("latitude must be -90..90 and longitude -180..180")
    tz = 5.5 if (6 <= lat <= 37 and 68 <= lon <= 98) else round(lon / 15.0)
    return lat, lon, tz


def _date(v):
    s = str(v).strip().lower()
    year = datetime.date.today().year
    named = {"summer": (6, 21), "summer solstice": (6, 21), "winter": (12, 21), "winter solstice": (12, 21),
             "equinox": (3, 21), "spring equinox": (3, 21), "autumn equinox": (9, 23)}
    if s in named:
        return datetime.date(year, *named[s])
    for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%d %b %Y", "%d %B %Y", "%b %d %Y", "%B %d %Y", "%d %b", "%d %B",
                "%b %d", "%B %d"):
        try:
            dt = datetime.datetime.strptime(s.replace(",", ""), fmt)
            return datetime.date(dt.year if "%Y" in fmt else year, dt.month, dt.day)
        except ValueError:
            pass
    _fail("cannot read date %r" % v, "e.g. 2026-06-21, '21 Jun', summer, winter or equinox")


def _time(v, tz):
    s = str(v).strip().lower().replace(".", ":")
    m = re.match(r"^(\d{1,2})(?::(\d{2}))?\s*(am|pm)?\s*(?:(?:utc|gmt)?([+-]\d{1,2})(?::?(\d{2}))?)?$", s)
    if not m:
        _fail("cannot read time %r" % v, "e.g. 14:30, 9am, 16:00+05:30")
    hh, mm = int(m.group(1)), int(m.group(2) or 0)
    if m.group(3) == "pm" and hh < 12:
        hh += 12
    if m.group(3) == "am" and hh == 12:
        hh = 0
    if hh > 23 or mm > 59:
        _fail("time %r is not a clock time" % v)
    if m.group(4):
        sg = -1 if m.group(4).startswith("-") else 1
        tz = sg * (abs(int(m.group(4))) + int(m.group(5) or 0) / 60.0)
    return hh + mm / 60.0, tz


def sun_position(lat, lon, tz, date, hour):
    """(azimuth from north clockwise, elevation) in degrees - NOAA approximation, good to ~0.5 deg."""
    n = date.timetuple().tm_yday
    g = 2 * math.pi / 365.0 * (n - 1 + (hour - 12) / 24.0)
    eq = 229.18 * (0.000075 + 0.001868 * math.cos(g) - 0.032077 * math.sin(g) - 0.014615 * math.cos(2 * g)
                   - 0.040849 * math.sin(2 * g))
    dec = (0.006918 - 0.399912 * math.cos(g) + 0.070257 * math.sin(g) - 0.006758 * math.cos(2 * g)
           + 0.000907 * math.sin(2 * g) - 0.002697 * math.cos(3 * g) + 0.00148 * math.sin(3 * g))
    tst = hour * 60 + eq + 4 * lon - 60 * tz
    ha = math.radians(tst / 4.0 - 180.0)
    la = math.radians(lat)
    cz = math.sin(la) * math.sin(dec) + math.cos(la) * math.cos(dec) * math.cos(ha)
    zen = math.acos(max(-1.0, min(1.0, cz)))
    az = math.degrees(math.atan2(math.sin(ha), math.cos(ha) * math.sin(la) - math.tan(dec) * math.cos(la))) + 180.0
    return az % 360.0, 90.0 - math.degrees(zen)


def sun_from_args(location, date, time):
    """Sun dict for render.py, or None when no location is given."""
    if location is None:
        return None
    lat, lon, tz = _location(location)
    dt = _date(date or "equinox")
    hr, tz = _time(time or "12:00", tz)
    az, el = sun_position(lat, lon, tz, dt, hr)
    return {"lat": lat, "lon": lon, "tz": tz, "date": dt.isoformat(), "time": "%02d:%02d" % (int(hr), round(hr % 1 * 60)),
            "az": az, "el": el}


@tool("sun_study", "Sun position for a location (city or 'lat,lon'), date and time(s): azimuth, altitude, shadow "
      "direction and length; remembered so render / blender_live / walkthrough light the model with that sun")
def sun_study(location, date="equinox", time="9:00,12:00,15:00", use=None):
    d = _doc()
    lat, lon, tz0 = _location(location)
    dt = _date(date)
    times = [x.strip() for x in str(time).split(",") if x.strip()]
    if not times:
        _fail("give time=, e.g. 9:00,12:00,15:00")
    bb = FreeCAD.BoundBox()
    for o in _buildings(d):
        bb.add(o.Shape.BoundBox)
    hgt = bb.ZMax - bb.ZMin if bb.isValid() else 3000.0
    rows, out = [], []
    for tm in times:
        hr, tz = _time(tm, tz0)
        az, el = sun_position(lat, lon, tz, dt, hr)
        if el > 0.5:
            ln = hgt / math.tan(math.radians(el))
            sdir = _compass(Vector(-math.sin(math.radians(az)), -math.cos(math.radians(az)), 0))
            sh = "%s shadow toward %s" % (fl(ln), sdir)
        else:
            ln, sh = None, "sun below the horizon"
        rows.append({"time": tm, "azimuth": round(az, 1), "altitude": round(el, 1), "shadow": sh})
        out.append("%s: sun %s at %.0f deg up (az %.0f), %s" % (tm, _compass(Vector(math.sin(math.radians(az)),
                                                                                     math.cos(math.radians(az)), 0)),
                                                             el, az, sh))
    if use is not None and use not in times:
        _fail("use=%r is not one of the times %s" % (use, ", ".join(times)))
    pick = times.index(use) if use is not None else len(times) // 2
    hr, tz = _time(times[pick], tz0)
    az, el = sun_position(lat, lon, tz, dt, hr)
    finish._set_meta(d, "AISun", {"lat": lat, "lon": lon, "tz": tz, "date": dt.isoformat(), "time": times[pick],
                                  "az": az, "el": el})
    return {"id": "sun", "summary": "Sun at %.2f, %.2f on %s (UTC%+g), for a %s tall building: %s. Renders use the %s "
                                    "sun." % (lat, lon, dt.isoformat(), tz0, fl(hgt), "; ".join(out), times[pick]),
            "positions": rows}


# ------------------------------------------------------------------ textures

BUILTIN_TEXTURES = ("brick", "tile", "wood", "stone", "grass", "concrete", "marble", "terracotta")


@tool("texture", "Image texture on objects for the Blender render: image = a .png/.jpg path or built-in brick, tile, "
      "wood, stone, grass, concrete, marble, terracotta; size = real size of one image repeat (e.g. 600mm tile)")
def texture(refs, image, size="1m"):
    d = _doc()
    objs = [_obj(r.strip()) for r in (refs if isinstance(refs, (list, tuple)) else str(refs).split(","))
            if str(r).strip()]
    if not objs:
        _fail("give refs=<labels>")
    sz = units.length(size)
    if sz <= 0:
        _fail("size must be above 0")
    img = str(image).strip()
    if img.lower() in BUILTIN_TEXTURES:
        from .render import texture_file
        path = texture_file(img.lower())
        key = "builtin:" + img.lower()
    else:
        path = os.path.abspath(os.path.expanduser(img))
        if not os.path.isfile(path):
            _fail("no image file %s" % path, "give an existing .png/.jpg or one of: " + ", ".join(BUILTIN_TEXTURES))
        if not path.lower().endswith((".png", ".jpg", ".jpeg", ".tif", ".tiff", ".exr", ".webp")):
            _fail("%s is not an image" % os.path.basename(path), "use .png or .jpg")
        key = path
    for o in objs:
        sh = getattr(o, "Shape", None)
        if sh is None or sh.isNull() or not sh.Faces:
            _fail("%s has no surfaces to texture" % o.Label)
    for o in objs:
        for prop, typ, val in (("AITexture", "App::PropertyString", key), ("AITextureSize", "App::PropertyFloat", sz)):
            if prop not in o.PropertiesList:
                o.addProperty(typ, prop, "AI", "image texture for renders (path or builtin:name) and its repeat size")
            setattr(o, prop, val)
    return {"id": objs[0].Label, "summary": "%s texture (one repeat = %s) on %s; it shows in render, blender_live and "
                                            "walkthrough" % (os.path.basename(path), fl(sz),
                                                             ", ".join(o.Label for o in objs)), "image": path}


# ------------------------------------------------------------------ light fixtures

LIGHTS = {"downlight": 10.0, "pendant": 40.0, "panel": 36.0, "wall": 12.0, "spot": 7.0, "strip": 20.0}


@tool("light_fixture", "Light fixtures that light the Blender render: kind downlight, pendant, panel, wall, spot, "
      "strip; at='x,y; x,y' or room=<name> (laid out on a ~1.5 m grid); watts, kelvin (2700-6500), ceiling height")
def light_fixture(kind="downlight", at=None, room=None, watts=None, kelvin=3000, ceiling=None, level=None, name=None):
    d = _doc()
    kind = str(kind).strip().lower()
    if kind not in LIGHTS:
        _fail("unknown kind %r" % kind, "one of: " + ", ".join(LIGHTS))
    w = float(watts) if watts is not None else LIGHTS[kind]
    k = float(str(kelvin).lower().rstrip("k"))
    if w <= 0 or not 1500 <= k <= 10000:
        _fail("watts must be above 0 and kelvin 1500-10000")
    lv, z, lh = _level(level)
    z = z or 0.0
    top = None
    if room is not None:
        rs = [r for r in _all_rooms(d) if r["name"] == room]
        if not rs:
            _fail("no room %r" % room, "rooms: " + ", ".join(r["name"] for r in _all_rooms(d)))
        r = rs[0]
        z = r["z"]
        top = r["top"]
        f = _face(r["pts"])
        if at is None:
            c = f.CenterOfMass
            pts = [Vector(c.x, c.y, 0)]
            if f.Area > 9e6 and kind in ("downlight", "spot"):
                ib = f.makeOffset2D(-700.0, join=2).BoundBox
                nx, ny = max(1, int(ib.XLength / 1500)), max(1, int(ib.YLength / 1500))
                pts = [Vector(ib.XMin + ib.XLength * i / nx, ib.YMin + ib.YLength * j / ny, 0)
                       for i in range(nx + 1) for j in range(ny + 1)]
                pts = [p for p in pts if finish.inside(r["pts"], p)]
        else:
            pts = _pts_any(at)
    elif at is not None:
        pts = _pts_any(at)
    else:
        _fail("give at='x,y' or room=<name>")
    ch = units.length(ceiling) if ceiling is not None else ((top - z) if top else (lh or 2700.0))
    if ch <= 300:
        _fail("ceiling height must be over 300 mm")
    grp = finish.group(d, "Light fixtures")
    made = []
    with _guard(d):
        for p in pts:
            zc = z + ch
            if kind == "downlight" or kind == "spot":
                sh = Part.makeCylinder(60 if kind == "downlight" else 40, 25, Vector(p.x, p.y, zc - 25))
                lz = zc - 30
            elif kind == "panel":
                sh = Part.makeBox(600, 600, 20, Vector(p.x - 300, p.y - 300, zc - 20))
                lz = zc - 25
            elif kind == "strip":
                sh = Part.makeBox(1200, 60, 30, Vector(p.x - 600, p.y - 30, zc - 30))
                lz = zc - 35
            elif kind == "pendant":
                rod = Part.makeCylinder(5, 600, Vector(p.x, p.y, zc - 600))
                shade = Part.makeCone(180, 60, 220, Vector(p.x, p.y, zc - 820))
                sh = rod.fuse(shade)
                lz = zc - 760
            else:
                sh = Part.makeBox(200, 100, 150, Vector(p.x - 100, p.y - 50, z + 2000))
                lz = z + 2075
            o, lbl = _part(d, sh, name if (name and len(pts) == 1) else None, kind.capitalize() + " light", "light",
                           "led glow", (1.0, 0.95, 0.8))
            for prop, typ, val in (("AILight", "App::PropertyString", kind), ("AILightWatts", "App::PropertyFloat", w),
                                   ("AILightKelvin", "App::PropertyFloat", k),
                                   ("AILightPoint", "App::PropertyVector", Vector(p.x, p.y, lz))):
                o.addProperty(typ, prop, "AI", "render light")
                setattr(o, prop, val)
            grp.addObject(o)
            _join_level(lv, o)
            made.append(o)
        d.recompute()
    return {"id": made[0].Label, "ids": [o.Label for o in made],
            "summary": "%d %s light(s), %g W %gK each, at %s ceiling%s; they light render, blender_live and "
                       "walkthrough" % (len(made), kind, w, k, fl(ch), (" in " + room) if room else "")}


# ------------------------------------------------------------------ walkthrough

def _door_between(d, ra, rb):
    """Centre of a door on the shared wall of two rooms, else None."""
    fa, fb = _face(ra["pts"]), _face(rb["pts"])
    best = None
    for o in _windows(d, True):
        c = o.Shape.BoundBox.Center
        p = Part.Vertex(Vector(c.x, c.y, 0))
        da, db = fa.distToShape(p)[0], fb.distToShape(p)[0]
        if da < 400 and db < 400 and (best is None or da + db < best[0]):
            best = (da + db, Vector(c.x, c.y, 0))
    return best[1] if best else None


def walk_path(d, rooms=None, level=None, points=None, eye=1600.0):
    """Camera path points (mm) through room centres, passing doors between rooms."""
    if points is not None:
        pts = _points(points)
        lv, z, _h = _level(level)
        return [Vector(p.x, p.y, (z or 0.0) + eye) for p in pts], None
    allr = _all_rooms(d)
    if not allr:
        _fail("no rooms to walk through", "give points='x,y; x,y' or draw rooms first")
    if level is not None:
        lv = _obj(level)
        allr = [r for r in allr if r["level"] == lv.Label]
        if not allr:
            _fail("no rooms on %s" % lv.Label)
    if rooms is not None:
        want = [x.strip() for x in (rooms if isinstance(rooms, (list, tuple)) else str(rooms).split(","))]
        by = {r["name"]: r for r in allr}
        miss = [w for w in want if w not in by]
        if miss:
            _fail("no room %s" % ", ".join(miss), "rooms: " + ", ".join(sorted(by)))
        seq = [by[w] for w in want]
    else:
        zmin = min(r["z"] for r in allr)
        left = [r for r in allr if abs(r["z"] - zmin) < 1.0]
        seq = [min(left, key=lambda r: (_face(r["pts"]).CenterOfMass.y, _face(r["pts"]).CenterOfMass.x))]
        left.remove(seq[0])
        while left:
            c = _face(seq[-1]["pts"]).CenterOfMass
            nx = min(left, key=lambda r: (_face(r["pts"]).CenterOfMass - c).Length)
            seq.append(nx)
            left.remove(nx)
    if len(seq) < 2 and points is None:
        f = _face(seq[0]["pts"])
        bb = f.BoundBox
        c = f.CenterOfMass
        pts = [Vector(bb.XMin + bb.XLength * 0.2, c.y, 0), Vector(bb.XMax - bb.XLength * 0.2, c.y, 0)]
        return [Vector(p.x, p.y, seq[0]["z"] + eye) for p in pts], [seq[0]["name"]]
    path = []
    for i, r in enumerate(seq):
        c = _face(r["pts"]).CenterOfMass
        if i:
            door = _door_between(d, seq[i - 1], r)
            if door is not None:
                path.append(Vector(door.x, door.y, r["z"] + eye))
        path.append(Vector(c.x, c.y, r["z"] + eye))
    return path, [r["name"] for r in seq]


@tool("walkthrough", "Walkthrough video: a Blender camera path at eye height through rooms (in order, passing doors) "
      "or points, rendered with EEVEE to an MP4; short and low-res by default (640x360, 24 fps, max 20 s)", mutates=False)
def walkthrough(rooms=None, points=None, level=None, eye="1.6m", speed="1.2", size="640x360", fps=24, seconds=20,
                frames=None, samples=8, out=None, show=True):
    from . import render as R
    d = _doc()
    e = units.length(eye)
    if not 500 <= e <= 3000:
        _fail("eye height must be 0.5-3 m")
    path, names = walk_path(d, rooms, level, points, e)
    if len(path) < 2:
        _fail("the path needs at least 2 points")
    try:
        w, h = [int(x) for x in str(size).lower().split("x")]
        fps, sp, secs = int(fps), float(speed), float(seconds)
    except ValueError:
        _fail("size must look like 640x360, fps a whole number, speed in m/s")
    if not (16 <= w <= 3840 and 16 <= h <= 2160) or not 1 <= fps <= 60 or sp <= 0 or secs <= 0:
        _fail("size 16x16..3840x2160, fps 1-60, speed and seconds above 0")
    L = sum((path[i + 1] - path[i]).Length for i in range(len(path) - 1))
    n = int(frames) if frames is not None else max(2, min(int(secs * fps), int(L / 1000.0 / sp * fps)))
    if n < 2:
        _fail("frames must be at least 2")
    cams = R.camera_track(path, n)
    res = R.run_walk(d, cams, w, h, fps, int(samples), out)
    if units.boolean(show, "show") and FreeCAD.GuiUp:
        import subprocess
        subprocess.Popen(["open", res["path"]])
    return {"id": os.path.basename(res["path"]), "path": res["path"], "frames": n,
            "summary": "Walkthrough %s: %d frames at %d fps (%.1f s), %dx%d EEVEE, path %s through %s; %s" % (
                os.path.basename(res["path"]), n, fps, n / float(fps), w, h, fl(L),
                ", ".join(names) if names else "%d points" % len(path), res["path"])}


# ------------------------------------------------------------------ docs

DOCS = {
    "column": {"at": "column centres: one 'x,y' or several 'x,y; x,y' (units ok)",
               "grid": "instead of at: columns x rows, e.g. 4x3", "spacing": "grid spacing 'sx,sy' or one value, "
               "e.g. '4m,3.5m'", "origin": "first grid column centre, default 0,0",
               "size": "rectangular section width x depth, e.g. 230x450mm or 9x18in", "diameter": "round column "
               "instead of size, e.g. 300mm", "height": "default: the level height, else 3 m",
               "level": "storey label; columns stand on its elevation and join it", "base": "base elevation if no level",
               "material": "RCC (default), steel, timber... (render looks)", "rotation": "turn of the section, degrees",
               "name": "mark/prefix: one column gets this label, several get <name>1, <name>2 (default C1, C2...)",
               "example": "column grid=3x2 spacing=4m,3.5m size=230x450mm level=Ground"},
    "beam": {"points": "beam line 'x,y; x,y; ...': one beam per segment", "start": "or start + end of one beam",
             "end": "end of one beam", "size": "width x depth, e.g. 230x450mm", "top": "top elevation; default the "
             "level's top (elevation + height), i.e. flush with the slab above", "level": "storey label",
             "material": "RCC (default), steel, timber", "name": "label/mark prefix (default B1, B2...)",
             "example": "beam points='0,0; 8m,0; 8m,7m' size=230x450mm level=Ground"},
    "curtain_wall": {"points": "base line 'x,y; x,y; ...' at the level's elevation", "ref": "or a slab/outline label: "
                     "the wall runs all round its edge", "height": "default the level height, else 3 m",
                     "panel_width": "mullion spacing along the wall, default 1.2 m (rounded to fit)",
                     "panel_height": "transom spacing, default the full height", "mullion": "mullion width x depth, "
                     "default 50x150mm", "glass": "glass thickness, default 24mm (DGU)", "level": "storey label",
                     "closed": "true: join the last point to the first", "name": "label",
                     "example": "curtain_wall points='0,0; 9m,0' height=6m panel_width=1.5m"},
    "railing": {"points": "line 'x,y; x,y; ...' at the level/elevation", "ref": "or a slab label: the railing runs "
                "along its top edge, set in by half its thickness", "edges": "with ref: all (default) or edge numbers "
                "'0,1' (edge i from outline corner i to i+1)", "kind": "railing (posts + balusters), balcony "
                "(posts + glass panes) or parapet (230 mm masonry wall)", "height": "default 1.0 m railing/parapet, "
                "1.05 m balcony", "thickness": "post/wall thickness, default 50 mm (parapet 230 mm)",
                "level": "storey label", "elevation": "base height instead of the level/slab top",
                "closed": "with points: close the loop", "material": "override the material name", "name": "label",
                "example": "railing ref=Terrace slab edges=0,1 kind=balcony"},
    "opening": {"host": "wall, slab or roof label; several slabs 'Slab1,Slab2' cut a shaft through all",
                "kind": "skylight (adds a glazed curb), stair_void, shaft, duct or void", "outline": "slab: void "
                "outline 'x,y; ...'", "at": "slab: centre of a rectangular void; wall: a point on the wall line",
                "width": "void width (x for slabs, along the wall for walls)", "depth": "slab: void size in y "
                "(default = width)", "height": "wall: opening height, default 2.1 m", "sill": "wall: height above the "
                "wall base, default 0", "name": "label", "example": "opening host='First floor slab' kind=stair_void "
                "at=5m,2m width=2.4m depth=3.2m"},
    "stairs_shaped": {"shape": "L (two flights at right angles with a landing), U / dog-leg (two flights side by "
                      "side, half landing) or spiral", "start": "centre of the bottom step's front edge; spiral: the "
                      "centre column", "direction": "first flight direction +x, -y, 45deg or 'dx,dy'; spiral: start "
                      "angle", "width": "flight width (spiral: tread length), default 1 m",
                      "height": "floor to floor; default the level height", "steps": "number of risers (default "
                      "about 175 mm each)", "tread": "going, default 280 mm", "turn": "left or right",
                      "split": "risers in the first flight (default half)", "landing": "landing length (default the "
                      "width)", "gap": "U: gap between the flights, default 100 mm", "radius": "spiral outer radius "
                      "(default inner + width)", "inner": "spiral column radius, default 150 mm",
                      "rotation": "spiral total turn, default so the walk-line tread is ~250 mm",
                      "level": "storey label", "material": "RCC (default), steel, timber", "name": "label",
                      "example": "stairs_shaped shape=U start=6m,1m direction=+y width=1m level=Ground"},
    "schedule": {"kind": "door, window or room", "result": "spreadsheet '<Kind> schedule table', a table sheet in "
                 "Drawings and its TechDraw page; door/window marks D1, W1... are written to each object's Tag",
                 "example": "schedule kind=window"},
    "area_statement": {"plot": "plot outline 'x,y; ...' or a label; default the terrain's plot",
                       "fsi": "allowed FSI/FAR, e.g. 1.75 (checked)", "coverage": "allowed ground coverage %, e.g. 60",
                       "setbacks": "required setbacks 'front:3m,rear:2m,side:1.5m' (or north:/south:/east:/west:/all:)",
                       "front": "front edge of the plot: edge number or north/south/east/west (default the gate edge, "
                                "else the south edge)",
                       "areas": "built-up = floor area to the outer face of the walls (plan outline before walls); "
                                "carpet = clear floor inside the walls, balcony/verandah/terrace rooms excluded; both "
                                "in m2 and sq ft per level and in total",
                       "example": "area_statement fsi=1.75 coverage=60 setbacks='front:3m,rear:1.5m,side:1m'"},
    "section_cut": {"start": "one end of the cut line 'x,y'", "end": "the other end", "name": "section name, default "
                    "B-B (sheet 'Section B-B')", "look": "left (default) or right of the start->end direction",
                    "depth": "how far beyond the cut to show (default everything)", "origin": "sheet place 'x,y' "
                    "(default right of the model)", "result": "sheet in Drawings with cut faces filled, elevations "
                    "beyond, level lines; a dashed cut line in 'Section lines'; a TechDraw page",
                    "example": "section_cut start=-1m,4m end=13m,4m name=B-B"},
    "terrain": {"plot": "plot corners 'x,y; ...'", "width": "or a rectangular plot width (x) from origin",
                "depth": "rectangular plot depth (y)", "origin": "plot corner, default 0,0",
                "slope": "ground fall: 2%, 1:40, 3deg or a number in % (default 0 = flat)",
                "slope_dir": "direction the ground falls toward: north/south/east/west, +x, 45deg",
                "elevation": "ground height at the plot centre, default 0", "thickness": "earth block depth, "
                "default 500 mm", "margin": "ground beyond the plot edge, default 0", "name": "label (default Terrain)",
                "example": "terrain width=30ft depth=40ft slope=2% slope_dir=north"},
    "compound_wall": {"outline": "wall line 'x,y; ...' (default the terrain's plot)", "height": "above ground, "
                      "default 1.8 m", "thickness": "default 230 mm", "gate_width": "gate opening, default 3.5 m "
                      "(0 = no gate)", "gate_side": "edge number or north/south/east/west (default the south edge)",
                      "gate_offset": "from the edge's start corner to the gate (default centred)",
                      "gate": "true: a steel gate leaf in the opening", "name": "label",
                      "example": "compound_wall height=1.8m gate_side=south gate_width=4m"},
    "site_feature": {"kind": "driveway, path, pool, lawn, tree or parking", "outline": "driveway/pool/lawn outline "
                     "'x,y; ...'", "at": "rect corner (driveway/pool/lawn), tree position(s) 'x,y; x,y', parking "
                     "first bay corner", "width": "rect width / path width (default 1.2 m)", "depth": "rect depth",
                     "points": "path centre line 'x,y; ...'", "height": "tree height (default 6 m) or pool depth "
                     "(default 1.5 m)", "diameter": "tree crown (default 0.6 x height)", "count": "parking bays",
                     "direction": "parking row direction +x, +y, 45deg", "bay": "parking bay size, default 2.5x5m",
                     "name": "label", "example": "site_feature kind=pool at=2m,20m width=4m depth=8m height=1.5m"},
    "takeoff": {"brick": "brick/block size LxWxH, default 190x90x90mm (modular); 230x115x75mm for traditional",
                "mortar": "joint thickness, default 10 mm", "dado": "wall tile height in wet rooms, default 2.1 m",
                "csv_path": "CSV file to write (default next to the saved model, else the temp folder)",
                "result": "concrete m3 by element, wall m3/length, brick count, mortar, plaster/paint/floor/tile m2, "
                          "door/window counts, glazing; spreadsheet 'Quantity takeoff table' + CSV",
                "example": "takeoff brick=230x115x75mm"},
    "sun_study": {"location": "city (Delhi, Mumbai, Bengaluru, Hyderabad, Chennai, ... London, New York) or "
                  "'lat,lon' e.g. 17.39,78.49", "date": "2026-06-21, '21 Jun', summer, winter or equinox",
                  "time": "one or more local times '9:00,12:00,15:00' (add +05:30 to force a time zone)",
                  "use": "which time the renders use (default the middle one)", "north": "+y is north",
                  "example": "sun_study location=Hyderabad date=summer time=8:00,12:00,17:00"},
    "texture": {"refs": "object label(s), comma separated", "image": "a .png/.jpg path or built-in brick, tile, wood, "
                "stone, grass, concrete, marble, terracotta", "size": "real-world size of one image repeat, "
                "e.g. 600mm for a 2x2 tile image, 1m default", "example": "texture refs='Exterior wall' image=brick "
                "size=600mm"},
    "light_fixture": {"kind": "downlight, pendant, panel (600x600), wall, spot or strip", "at": "positions 'x,y; x,y'",
                      "room": "room name: one light at the centre, downlights/spots on a ~1.5 m grid in rooms over "
                      "9 m2", "watts": "LED watts (default downlight 10, pendant 40, panel 36, wall 12, spot 7, "
                      "strip 20)", "kelvin": "colour temperature, 2700 warm - 6500 daylight (default 3000)",
                      "ceiling": "ceiling height above the floor (default the room/level height, else 2.7 m)",
                      "level": "storey label for at= positions", "name": "label for a single fixture",
                      "example": "light_fixture kind=downlight room=Living watts=12 kelvin=3000"},
    "walkthrough": {"rooms": "room names in walking order 'Living,Kitchen,Bedroom' (default: every ground room, "
                    "nearest first); the camera passes doors between rooms", "points": "or the path 'x,y; x,y; ...'",
                    "level": "walk the rooms of this storey", "eye": "camera height, default 1.6 m",
                    "speed": "walking speed in m/s, default 1.2", "size": "video size, default 640x360",
                    "fps": "frames per second, default 24", "seconds": "longest video, default 20",
                    "frames": "exact frame count (overrides speed/seconds; 2 = quick check)",
                    "samples": "EEVEE samples per frame, default 8", "out": "MP4 path (default next to the model)",
                    "show": "open the video when done (GUI only)",
                    "example": "walkthrough rooms=Living,Kitchen,Bedroom size=640x360"},
}
