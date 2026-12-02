"""General modeling: line, polyline, arc, circle, curve, rect, extrude, revolve, boolean, fillet."""
import math

import Draft
import FreeCAD
import Part
from FreeCAD import Vector

from .. import units
from ..registry import ToolFailed, doc as _doc, obj as _obj, tool
from .bim import _guard, _label, _points

fl = units.fmt_len


def _fail(msg, hint=None):
    raise ToolFailed(msg, hint)


def _imp():
    return units._IMP[0]


def _area(mm2):
    return "%.2f ft2" % (mm2 / 92903.04) if _imp() else units.fmt_area(mm2)


def _vol(mm3):
    return "%.2f ft3" % (mm3 / 28316846.592) if _imp() else "%.3f m3" % (mm3 / 1e9)


def _pt(v):
    xs = [fl(v.x), fl(v.y)] + ([fl(v.z)] if abs(v.z) > 1e-6 else [])
    return "(" + ", ".join(xs) + ")"


def _hide(*objs):
    for o in objs:
        vo = getattr(o, "ViewObject", None)
        if vo is not None:
            vo.Visibility = False


def _check(o, what, closed=None, solid=False):
    """Recompute o and verify its shape; returns the shape."""
    o.Document.recompute()
    sh = getattr(o, "Shape", None)
    if "Invalid" in o.State or sh is None or sh.isNull():
        _fail("%s could not be built" % what, "check the inputs (points distinct, profile closed and flat, radius > 0)")
    if not sh.isValid():
        _fail("%s shape is invalid" % what, "simplify the input: avoid self-crossing or near-duplicate points")
    if closed is True and not (sh.Wires and all(w.isClosed() for w in sh.Wires)):
        _fail("%s is not closed" % what, "make the last point meet the first, or pass closed=true")
    if solid and (not sh.Solids or sh.Volume <= 1e-6):
        _fail("%s has no volume" % what, "use a closed, flat profile with an area")
    if not solid and sh.Length <= 1e-6:
        _fail("%s has zero length" % what, "use distinct points / a radius above 0")
    return sh


def _self_x(sh):
    """True when the (discretized) curve crosses or touches itself."""
    w = sh.Wires[0] if sh.Wires else Part.Wire(sh.Edges)
    closed = w.isClosed()
    p = w.discretize(Number=161)
    if closed and (p[-1] - p[0]).Length < 1e-6:
        p = p[:-1]
    segs = [(p[i], p[i + 1]) for i in range(len(p) - 1)] + ([(p[-1], p[0])] if closed else [])
    tol = max(1e-4 * sh.Length, 1e-3)
    n = len(segs)
    for i in range(n):
        for j in range(i + 2, n):
            if closed and i == 0 and j == n - 1:
                continue
            if _seg_dist(segs[i], segs[j]) < tol:
                return True
    return False


def _seg_dist(s, t):
    """Shortest distance between two 3D segments."""
    p1, q1 = s
    p2, q2 = t
    d1, d2, r = q1 - p1, q2 - p2, p1 - p2
    a, e, f = d1.dot(d1), d2.dot(d2), d2.dot(r)
    c, b = d1.dot(r), d1.dot(d2)
    den = a * e - b * b
    sc = min(max((b * f - c * e) / den, 0.0), 1.0) if den > 1e-12 else 0.0
    tc = (b * sc + f) / e if e > 1e-12 else 0.0
    if tc < 0.0:
        tc, sc = 0.0, min(max(-c / a, 0.0), 1.0) if a > 1e-12 else 0.0
    elif tc > 1.0:
        tc, sc = 1.0, min(max((b - c) / a, 0.0), 1.0) if a > 1e-12 else 0.0
    return ((p1 + d1 * sc) - (p2 + d2 * tc)).Length


def _distinct(pts, closed):
    for i in range(len(pts) - 1):
        if (pts[i + 1] - pts[i]).Length < 1e-6:
            _fail("points %d and %d are the same" % (i + 1, i + 2), "remove the repeated point")
    if closed and len(pts) > 2 and (pts[-1] - pts[0]).Length < 1e-6:
        pts = pts[:-1]  # closed=true already joins back to the start
    return pts


def _face(o, on):
    if on and hasattr(o, "MakeFace"):
        o.MakeFace = True


def _closed_summary(sh):
    a = sum(f.Area for f in sh.Faces)
    return (", area %s" % _area(a)) if a > 0 else ""


def _place(center):
    return FreeCAD.Placement(units.point(center), FreeCAD.Rotation())


# ------------------------------------------------------------------ 2D

@tool("line", "Straight line (Draft) from start to end point, e.g. start='0,0' end='3m,0'")
def line(start, end, name=None):
    d = _doc()
    a, b = units.point(start), units.point(end)
    if (b - a).Length < 1e-6:
        _fail("start and end are the same point", "give two different points")
    with _guard(d):
        o = Draft.makeLine(a, b)
        lbl = _label(o, name, "Line")
        sh = _check(o, "line")
    return {"id": lbl, "summary": "Line %s %s from %s to %s, valid" % (lbl, fl(sh.Length), _pt(a), _pt(b)), "length": fl(sh.Length)}


@tool("polyline", "Polyline (Draft wire) through points='0,0; 4m,0; 4m,3m'; closed=true joins back and makes a face")
def polyline(points, closed=False, name=None):
    d = _doc()
    c = units.boolean(closed, "closed")
    pts = _distinct(_points(points), c)
    if c and len(pts) < 3:
        _fail("a closed polyline needs 3 or more points", "add a point, or pass closed=false")
    if c and _self_x(Part.makePolygon(pts + [pts[0]])):
        _fail("closed polyline crosses itself", "reorder the points so the outline does not cross")
    with _guard(d):
        o = Draft.makeWire(pts, closed=c)
        _face(o, c)
        lbl = _label(o, name, "Polyline")
        sh = _check(o, "polyline", closed=c or None)
        sx = _self_x(sh)
    return {"id": lbl, "summary": "%s polyline %s, %d points, length %s%s%s, valid" % (
        "Closed" if c else "Open", lbl, len(pts), fl(sh.Length), _closed_summary(sh) if c else "",
        ", crosses itself" if sx else ""), "length": fl(sh.Length), "self_intersects": sx}


def _radius(radius):
    r = units.length(radius)
    if r <= 0:
        _fail("radius must be above 0, got %s" % fl(r), "e.g. radius='500mm' or radius=\"2'\"")
    return r


@tool("arc", "Circular arc (Draft) around center, counter-clockwise from start_angle to end_angle (0deg = +x)")
def arc(center, radius, start_angle="0deg", end_angle="90deg", name=None):
    d = _doc()
    r = _radius(radius)
    a0, a1 = units.angle(start_angle), units.angle(end_angle)
    sweep = (a1 - a0) % 360.0
    if sweep < 1e-6:
        _fail("start and end angle are the same (sweep 0 or 360 deg)", "for a full circle use circle(); else change end_angle")
    with _guard(d):
        o = Draft.makeCircle(r, placement=_place(center), face=False, startangle=a0 % 360.0, endangle=(a0 + sweep) % 360.0)
        lbl = _label(o, name, "Arc")
        sh = _check(o, "arc")
    if abs(sh.Length - r * math.radians(sweep)) > 1e-3 * sh.Length + 0.01:
        _fail("arc length %s differs from expected" % fl(sh.Length), "check start_angle/end_angle")
    return {"id": lbl, "summary": "Arc %s radius %s at %s, %s sweep from %s, length %s, valid" % (
        lbl, fl(r), _pt(units.point(center)), units.fmt_angle(sweep), units.fmt_angle(a0 % 360.0), fl(sh.Length)),
        "length": fl(sh.Length)}


@tool("circle", "Full circle (Draft) with a face, around center")
def circle(center, radius, name=None):
    d = _doc()
    r = _radius(radius)
    with _guard(d):
        o = Draft.makeCircle(r, placement=_place(center), face=True)
        _face(o, True)
        lbl = _label(o, name, "Circle")
        sh = _check(o, "circle", closed=True)
    return {"id": lbl, "summary": "Circle %s radius %s at %s, circumference %s%s, valid" % (
        lbl, fl(r), _pt(units.point(center)), fl(sh.Length), _closed_summary(sh)), "length": fl(sh.Length)}


@tool("curve", "Smooth curve: kind='bspline' passes through points, 'bezier' uses them as control points; closed optional")
def curve(points, kind="bspline", closed=False, name=None):
    d = _doc()
    k = str(kind).strip().lower().replace("-", "").replace(" ", "")
    if k not in ("bspline", "bezier", "bez", "spline"):
        _fail("unknown curve kind %r" % kind, "use kind='bspline' (through points) or 'bezier' (control points)")
    k = "bezier" if k.startswith("bez") else "bspline"
    c = units.boolean(closed, "closed")
    pts = _distinct(_points(points), c)
    if c and len(pts) < 3:
        _fail("a closed curve needs 3 or more points", "add a point, or pass closed=false")
    if k == "bezier" and len(pts) > 25:
        _fail("a bezier takes at most 25 control points", "use kind='bspline' for long curves")
    with _guard(d):
        o = Draft.makeBezCurve(pts, closed=c) if k == "bezier" else Draft.makeBSpline(pts, closed=c)
        _face(o, c)
        lbl = _label(o, name, "Curve")
        sh = _check(o, "curve", closed=c or None)
        sx = _self_x(sh)
    kn = "Bezier" if k == "bezier" else "B-spline"
    return {"id": lbl, "summary": "%s %s %s, %d points, length %s%s%s, valid" % (
        "Closed" if c else "Open", kn, lbl, len(pts), fl(sh.Length), _closed_summary(sh) if c and not sx else "",
        ", crosses itself" if sx else ", no self-crossing"), "length": fl(sh.Length), "self_intersects": sx}


@tool("rect", "Rectangle (Draft, with face) from its lower-left corner, width along +x and height along +y")
def rect(corner, width, height, name=None):
    d = _doc()
    w, h = units.length(width), units.length(height)
    if w <= 0 or h <= 0:
        _fail("width and height must be above 0 (got %s x %s)" % (fl(w), fl(h)), "give positive sizes and move the corner to the lower-left")
    with _guard(d):
        o = Draft.makeRectangle(w, h, placement=_place(corner), face=True)
        _face(o, True)
        lbl = _label(o, name, "Rectangle")
        sh = _check(o, "rectangle", closed=True)
    return {"id": lbl, "summary": "Rectangle %s %s x %s at %s%s, valid" % (
        lbl, fl(w), fl(h), _pt(units.point(corner)), _closed_summary(sh))}


# ------------------------------------------------------------------ solids

def _solid_input(ref, role):
    o = _obj(ref)
    sh = getattr(o, "Shape", None)
    if sh is None or sh.isNull() or not sh.Solids:
        _fail("%s %s is not a solid" % (role, o.Label), "make a solid first with extrude() or revolve()")
    return o, sh


def _profile(ref, solid):
    o = _obj(ref)
    sh = getattr(o, "Shape", None)
    if sh is None or sh.isNull() or not sh.Edges:
        _fail("%s has no profile edges" % o.Label, "pass a line/polyline/rect/circle/curve")
    if sh.Solids:
        _fail("%s is already a solid" % o.Label, "pass a 2D profile (rect, circle, closed polyline/curve)")
    if solid:
        ws = sh.Wires
        if not ws or not all(w.isClosed() for w in ws) or len(sh.Edges) != sum(len(w.Edges) for w in ws):
            _fail("profile %s is open, a solid needs a closed profile" % o.Label,
                  "use rect/circle or polyline/curve with closed=true, or pass solid=false for a surface")
    return o, sh


def _normal(sh):
    try:
        n = sh.Faces[0].normalAt(0, 0) if sh.Faces else Part.Face(sh.Wires[0]).normalAt(0, 0)
    except Exception:
        n = Vector(0, 0, 1)
    if n.z < -1e-9 or (abs(n.z) < 1e-9 and (n.y < -1e-9 or (abs(n.y) < 1e-9 and n.x < 0))):
        n = n.negative()
    return n


@tool("extrude", "Extrude a profile into a solid: height along its normal (+z for flat ones) or by='dx,dy,dz'; solid=false makes a surface")
def extrude(ref, height=None, by=None, solid=True, name=None):
    d = _doc()
    s = units.boolean(solid, "solid")
    base, sh = _profile(ref, s)
    if (height is None) == (by is None):
        _fail("give exactly one of height or by", "e.g. height='3m' or by='0,0,10ft'")
    if by is not None:
        v = units.point(by)
        dist, dirn = v.Length, Vector(v)
    else:
        h = units.length(height)
        dist, dirn = abs(h), _normal(sh) * (1 if h >= 0 else -1)
    if dist < 1e-6:
        _fail("extrusion length is 0", "give a non-zero height or by vector")
    dirn.normalize()
    if sh.Wires and len(sh.Faces) and abs(dirn.dot(_normal(sh))) < 1e-6:
        _fail("direction lies in the profile plane", "extrude across the profile, e.g. by='0,0,1m' for a flat profile")
    with _guard(d):
        o = d.addObject("Part::Extrusion", "Extrude")
        o.Base, o.DirMode, o.Dir, o.LengthFwd, o.Solid = base, "Custom", dirn, dist, s
        lbl = _label(o, name, "Extrusion")
        r = _check(o, "extrusion", solid=s)
        if not s and r.Area <= 1e-6:
            _fail("extruded surface has no area", "extrude across the profile, not along it")
        _hide(base)
    tail = "volume %s" % _vol(r.Volume) if s else "surface area %s" % _area(r.Area)
    out = {"id": lbl, "summary": "Extrusion %s of %s by %s, %s, valid" % (lbl, base.Label, fl(dist), tail)}
    out["volume" if s else "area"] = _vol(r.Volume) if s else _area(r.Area)
    return out


_AXES = {"x": Vector(1, 0, 0), "y": Vector(0, 1, 0), "z": Vector(0, 0, 1)}


@tool("revolve", "Revolve a profile around an axis (axis_point, axis_dir 'x'|'y'|'z'|'dx,dy,dz') by angle (default 360deg)")
def revolve(ref, axis_point="0,0,0", axis_dir="z", angle="360deg", solid=True, name=None):
    d = _doc()
    s = units.boolean(solid, "solid")
    base, sh = _profile(ref, s)
    ax = _AXES.get(str(axis_dir).strip().lower().lstrip("+")) if isinstance(axis_dir, str) else None
    if ax is None and isinstance(axis_dir, str) and str(axis_dir).strip().lower().startswith("-") and str(axis_dir).strip()[1:].lower() in _AXES:
        ax = _AXES[str(axis_dir).strip()[1:].lower()].negative()
    ax = Vector(ax) if ax is not None else units.point(axis_dir)
    if ax.Length < 1e-9:
        _fail("axis_dir is a zero vector", "use 'x', 'y', 'z' or a direction like '0,1,0'")
    ax.normalize()
    a = units.angle(angle)
    if not 0 < abs(a) <= 360:
        _fail("angle must be between 0 and 360 deg, got %s" % units.fmt_angle(a), "e.g. angle='360deg' for a full turn")
    p = units.point(axis_point)
    if sh.Faces and abs(ax.dot(_normal(sh))) > 1 - 1e-6:
        _fail("axis is perpendicular to the profile plane (it would only spin the profile)",
              "use an axis lying in the profile plane, e.g. axis_dir='y' for a profile drawn in XY")
    with _guard(d):
        o = d.addObject("Part::Revolution", "Revolve")
        o.Source, o.Base, o.Axis, o.Angle, o.Solid = base, p, ax, a, s
        lbl = _label(o, name, "Revolution")
        r = _check(o, "revolution", solid=s)
        _hide(base)
    tail = "volume %s" % _vol(r.Volume) if s else "surface area %s" % _area(r.Area)
    return {"id": lbl, "summary": "Revolution %s of %s, %s about axis through %s, %s, valid" % (
        lbl, base.Label, units.fmt_angle(a), _pt(p), tail), ("volume" if s else "area"): _vol(r.Volume) if s else _area(r.Area)}


@tool("boolean", "Solid boolean: op='cut' (base minus tools), 'fuse' (union), 'common' (intersection); tools is a label or list")
def boolean(op, base, tools, name=None):
    d = _doc()
    op = str(op).strip().lower()
    op = {"subtract": "cut", "difference": "cut", "union": "fuse", "intersect": "common", "intersection": "common"}.get(op, op)
    if op not in ("cut", "fuse", "common"):
        _fail("unknown op %r" % op, "use op='cut', 'fuse' or 'common'")
    refs = [t for t in (tools if isinstance(tools, (list, tuple)) else str(tools).replace(";", ",").split(",")) if str(t).strip()]
    if not refs:
        _fail("no tools given", "e.g. tools=['Hole'] or tools='Hole,Slot'")
    b, bs = _solid_input(base, "base")
    ts = [_solid_input(t, "tool") for t in refs]
    if any(t[0] is b for t in ts):
        _fail("base %s is also listed as a tool" % b.Label, "remove it from tools")
    touch = [t[0].Label for t in ts if bs.common(t[1]).Volume > 1e-6]
    if op in ("cut", "common") and not touch:
        _fail("tools do not overlap base %s, %s would be %s" % (b.Label, op, "unchanged" if op == "cut" else "empty"),
              "move the tools so they intersect the base (check positions with state ref=...)")
    with _guard(d):
        if op == "cut":
            tool_o = ts[0][0]
            if len(ts) > 1:
                tool_o = d.addObject("Part::MultiFuse", "CutTools")
                tool_o.Shapes = [t[0] for t in ts]
                tool_o.Label = (name or "Cut") + "_tools"
                _hide(tool_o)
            o = d.addObject("Part::Cut", "Cut")
            o.Base, o.Tool = b, tool_o
        else:
            o = d.addObject("Part::MultiFuse" if op == "fuse" else "Part::MultiCommon", op.capitalize())
            o.Shapes = [b] + [t[0] for t in ts]
        if hasattr(o, "Refine"):
            o.Refine = True
        lbl = _label(o, name, {"cut": "Cut", "fuse": "Fusion", "common": "Common"}[op])
        r = _check(o, "%s result" % op, solid=True)
        _hide(b, *[t[0] for t in ts])
    n = len(r.Solids)
    return {"id": lbl, "summary": "%s %s = %s %s %s: volume %s (base was %s)%s, valid" % (
        op.capitalize(), lbl, b.Label, {"cut": "-", "fuse": "+", "common": "&"}[op], ", ".join(t[0].Label for t in ts),
        _vol(r.Volume), _vol(bs.Volume), ", %d separate solids" % n if n > 1 else ""), "volume": _vol(r.Volume)}


@tool("fillet", "Round solid edges with a radius; edges='all' or edge numbers like '1,3,5' (Edge1 = 1)")
def fillet(ref, radius, edges="all", name=None):
    d = _doc()
    b, bs = _solid_input(ref, "solid")
    r = _radius(radius)
    n = len(bs.Edges)
    if str(edges).strip().lower() == "all":
        idx = list(range(1, n + 1))
    else:
        try:
            idx = [int(str(e).strip().lower().replace("edge", "")) for e in (edges if isinstance(edges, (list, tuple)) else str(edges).split(",")) if str(e).strip()]
        except ValueError:
            _fail("cannot read edges %r" % (edges,), "use 'all' or numbers like '1,3,5'")
        if not idx or any(i < 1 or i > n for i in idx):
            _fail("edge numbers must be 1..%d" % n, "use 'all' or numbers from 1 to %d" % n)
    hint = "radius %s is likely too big for these edges; try a smaller radius or fewer edges" % fl(r)
    try:
        test = bs.makeFillet(r, [bs.Edges[i - 1] for i in idx])
        if test.isNull() or not test.isValid():
            raise ValueError
    except Exception:
        _fail("fillet of radius %s failed" % fl(r), hint)
    with _guard(d):
        o = d.addObject("Part::Fillet", "Fillet")
        o.Base = b
        o.Edges = [(i, r, r) for i in idx]
        lbl = _label(o, name, "Fillet")
        try:
            res = _check(o, "fillet", solid=True)
        except ToolFailed as e:
            raise ToolFailed(str(e), hint)
        if abs(res.Volume - bs.Volume) < 1e-9 * bs.Volume:
            _fail("fillet did not change the solid", "pick edges of the solid itself, or a larger radius")
        _hide(b)
    return {"id": lbl, "summary": "Fillet %s on %s: %d edges radius %s, volume %s (was %s), valid" % (
        lbl, b.Label, len(idx), fl(r), _vol(res.Volume), _vol(bs.Volume)), "volume": _vol(res.Volume)}


# ------------------------------------------------------------------ primitives

def _positive(**kw):
    out = {}
    for k, v in kw.items():
        out[k] = units.length(v)
        if out[k] <= 0:
            _fail("%s must be above 0 (got %s)" % (k, fl(out[k])), "give a positive size with units, e.g. 6in")
    return out


def _primitive(d, typ, base, default, name, props):
    with _guard(d):
        o = d.addObject(typ, default)
        for k, v in props.items():
            setattr(o, k, v)
        p = o.Placement
        p.Base = base
        o.Placement = p
        lbl = _label(o, name, default)
        sh = _check(o, default.lower(), solid=True)
    return lbl, sh


@tool("box", "Solid box from its lower-left-bottom corner: length along +x, width along +y, height along +z")
def box(corner, length, width, height, name=None):
    d = _doc()
    s = _positive(length=length, width=width, height=height)
    lbl, sh = _primitive(d, "Part::Box", units.point(corner), "Box", name,
                         {"Length": s["length"], "Width": s["width"], "Height": s["height"]})
    return {"id": lbl, "summary": "Box %s %s x %s x %s at %s, volume %s, valid" % (
        lbl, fl(s["length"]), fl(s["width"]), fl(s["height"]), _pt(units.point(corner)), _vol(sh.Volume))}


@tool("cylinder", "Solid cylinder standing on its base centre (center 'x,y[,z]'), radius or diameter, height along +z")
def cylinder(center, height, radius=None, diameter=None, name=None):
    d = _doc()
    if (radius is None) == (diameter is None):
        _fail("give radius or diameter (one of them)", "e.g. cylinder center=28ft,-15ft diameter=6in height=8ft")
    r = units.length(radius) if radius is not None else units.length(diameter) / 2.0
    s = _positive(height=height)
    if r <= 0:
        _fail("radius must be above 0", "e.g. radius=3in")
    lbl, sh = _primitive(d, "Part::Cylinder", units.point(center), "Cylinder", name, {"Radius": r, "Height": s["height"]})
    return {"id": lbl, "summary": "Cylinder %s diameter %s, %s tall at %s, volume %s, valid" % (
        lbl, fl(2 * r), fl(s["height"]), _pt(units.point(center)), _vol(sh.Volume))}


@tool("sphere", "Solid sphere around center 'x,y,z' with a radius")
def sphere(center, radius, name=None):
    d = _doc()
    s = _positive(radius=radius)
    lbl, sh = _primitive(d, "Part::Sphere", units.point(center), "Sphere", name, {"Radius": s["radius"]})
    return {"id": lbl, "summary": "Sphere %s radius %s at %s, volume %s, valid" % (
        lbl, fl(s["radius"]), _pt(units.point(center)), _vol(sh.Volume))}


@tool("band", "Give a curve/line a width: a path, kerb or strip centred on it (width), optionally a slab of thickness; "
      "stays linked to the curve, so editing the curve moves the band")
def band(ref, width, thickness=None, name=None):
    d = _doc()
    src = _obj(ref)
    sh = getattr(src, "Shape", None)
    if sh is None or sh.isNull() or not sh.Edges or sh.Faces:
        _fail("%s is not a curve or line" % getattr(src, "Label", ref), "give a line, polyline, arc or curve label")
    w = units.length(width)
    t = units.length(thickness) if thickness not in (None, "", 0, "0") else 0.0
    if w <= 0 or t < 0:
        _fail("width must be above 0 and thickness cannot be negative", "e.g. width=3ft thickness=2in")
    with _guard(d):
        sides = []
        for v in (w / 2.0, -w / 2.0):  # one-sided strips either side of the curve, fused: centred and parametric
            o = d.addObject("Part::Offset2D", "BandSide")
            o.Source, o.Value, o.Mode, o.Fill, o.Intersection = src, v, "Skin", True, False
            sides.append(o)
        parts = sides
        if t:
            parts = []
            for s0 in sides:
                x = d.addObject("Part::Extrusion", "BandPart")
                x.Base, x.Dir, x.Solid = s0, Vector(0, 0, t), True
                parts.append(x)
        out = d.addObject("Part::MultiFuse", "Band")
        out.Shapes, out.Refine = parts, True
        lbl = _label(out, name, "Band")
        d.recompute()
        _hide(*(sides + ([p for p in parts if p not in sides])))
        res = _check(out, "band", solid=bool(t))
        if not t and res.Area <= 1e-6:
            _fail("band has no area", "check the curve is not self-crossing tighter than half the width")
    size = ("%s thick, volume %s" % (fl(t), _vol(res.Volume))) if t else "area %s" % _area(res.Area)
    return {"id": lbl, "summary": "Band %s %s wide along %s (%s long), %s, valid" % (
        lbl, fl(w), src.Label, fl(sh.Length), size)}
