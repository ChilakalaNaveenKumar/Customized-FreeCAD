"""2D drafting and organising, AutoCAD-style: offset, trim/extend, corner, mirror, rotate, scale, polar/path arrays,
hatch, dimensions, leader, layers, clone, blocks, measure, rename, group, align and plan annotations."""
import json
import math
import os

import Draft
import FreeCAD
import Part
from FreeCAD import Placement, Rotation, Vector

from .. import units
from ..registry import ToolFailed, doc as _doc, obj as _obj, tool
from .bim import _guard, _hosted, _label, _make_wall, _members, _points, _uncut
from .copy import _copy_group
from .plan import _font, _style

fl = units.fmt_len
EPS = 1e-6
BIG = 1e7
Z = Vector(0, 0, 1)
ANNO = "Annotations"
BLOCKS = "Blocks"
DIM_TYPES = ("LinearDimension", "Dimension", "AngularDimension", "RadialDimension")


def _fail(msg, hint=None):
    raise ToolFailed(msg, hint)


def _bool(v, name):
    try:
        return units.boolean(v, name)
    except units.UnitError as e:
        _fail(str(e), e.hint)


def _one(ref):
    try:
        return _obj(ref)
    except LookupError as e:
        _fail(str(e), "use an exact label; `state` lists the model's objects")


def _list(v):
    """'a,b' / ['a','b'] / '["a","b"]' -> list of stripped strings."""
    if isinstance(v, str) and v.strip().startswith("["):
        try:
            v = json.loads(v)
        except ValueError:
            pass
    if isinstance(v, str):
        v = v.split(",")
    return [str(x).strip() for x in (v or []) if str(x).strip()]


def _refs(refs):
    d = _doc()
    if isinstance(refs, str) and (d.getObjectsByLabel(refs.strip()) or d.getObject(refs.strip())):
        refs = [refs.strip()]
    names = _list(refs) if not isinstance(refs, (list, tuple)) else [str(r).strip() for r in refs if str(r).strip()]
    if not names:
        _fail("give refs: a label or a list of labels", "e.g. refs='Wall' or refs='Wall,Desk'")
    out = []
    for r in names:
        o = _one(r)
        if o not in out:
            out.append(o)
    return out


def _targets(refs):
    """Objects to transform: plain groups expand to their members; levels/buildings are refused."""
    out = []
    for o in _refs(refs):
        if getattr(o, "IfcType", "") in ("Building Storey", "Building", "Site"):
            _fail("%s is a level/building" % o.Label, "pass the walls, slabs... inside it (or use move for a whole level)")
        items = [m for m in _members(o) if not m.isDerivedFrom("App::DocumentObjectGroup")] \
            if o.isDerivedFrom("App::DocumentObjectGroup") else [o]
        out += [m for m in items if m not in out]
    _unlocked(out)
    return out


def _unlocked(objs):
    locked = [g for g in _layers(objs[0].Document) if getattr(g, "Locked", False)] if objs else []
    for o in objs:
        for g in locked:
            if o in g.Group:
                _fail("%s is on locked layer %s" % (o.Label, g.Label), "unlock it first: layer name='%s' locked=false" % g.Label)


def _shape(o):
    sh = getattr(o, "Shape", None)
    if sh is None and o.TypeId == "App::Link":
        sh = Part.getShape(o)
    return sh if sh is not None and not sh.isNull() else None


def _size(sh):
    if sh.Solids:
        return "volume", sh.Volume
    if sh.Faces:
        return "area", sh.Area
    return "length", sh.Length


def _centroid(sh):
    vs = [v.Point for v in sh.Vertexes]
    if not vs:
        return sh.BoundBox.Center
    c = Vector()
    for p in vs:
        c += p
    return c * (1.0 / len(vs))


def _drop_hosted(objs):
    """Doors/windows travel with their wall: leave them out when the wall is in the list too."""
    hosted = {h.Name for o in objs for h in _hosted(o)}
    out = [o for o in objs if o.Name not in hosted]
    if not out:
        _fail("nothing to change", "pass the wall together with its doors/windows")
    return out


def _owner(o):
    """The object whose placement carries o's geometry: a wall's/slab's own baseline, else o."""
    base = getattr(o, "Base", None)
    if base is not None and hasattr(base, "Placement") and not [x for x in base.InList if x is not o]:
        return base
    return o


def _pts_target(o):
    """A Draft wire carrying o's geometry as Points (the wire itself or a wall's own baseline), else None."""
    t = _owner(o)
    if Draft.getType(t) == "Wire" and hasattr(t, "Points"):
        return t
    return None


def _gpts(t):
    return [t.Placement.multVec(p) for p in t.Points]


def _set_gpts(t, pts):
    inv = t.Placement.inverse()
    t.Points = [inv.multVec(p) for p in pts]


def _apply(o, M, done, moved):
    """Rigidly move o (walls with their doors/windows, dimensions by their points) by placement M."""
    if o.Name in done:
        return
    done.add(o.Name)
    moved.append(o.Label)
    if Draft.getType(o) in DIM_TYPES and hasattr(o, "Start") and not getattr(o, "LinkedGeometry", None):
        for p in ("Start", "End", "Dimline"):
            if hasattr(o, p):
                setattr(o, p, M.multVec(getattr(o, p)))
        return
    tgt = _owner(o)
    if hasattr(tgt, "Placement"):
        tgt.Placement = M.multiply(tgt.Placement)
    for h in _hosted(o):
        if h.Name not in done:
            h.Placement = M.multiply(h.Placement)
            done.add(h.Name)
            moved.append(h.Label)


def _recut(d, objs):
    """A moved door/window does not re-cut its wall by itself."""
    pairs = [(h, w) for o in objs for h in ([o] if Draft.getType(o) == "Window" else _hosted(o))
             for w in (getattr(h, "Hosts", None) or [])]
    for _, w in pairs:
        w.touch()
    d.recompute()
    stuck = ["%s in %s" % (h.Label, w.Label) for h, w in pairs if _uncut(h, w)]
    if stuck:
        _fail("wall was not re-cut: " + ", ".join(stuck), "transform the wall together with its openings")


def _snap(objs):
    return {o.Name: (_size(s), _centroid(s)) for o in objs for s in [_shape(o)] if s is not None}


def _rigid_check(objs, before, M):
    bad = []
    for o in objs:
        s, b = _shape(o), before.get(o.Name)
        if s is None or b is None:
            continue
        (k, a0), c0 = b
        a1 = _size(s)[1]
        if abs(a1 - a0) > 1e-3 * max(abs(a0), 1e-9) + 1e-6:
            bad.append("%s %s changed" % (o.Label, k))
        if (_centroid(s) - M.multVec(c0)).Length > 0.05:
            bad.append("%s did not land where expected" % o.Label)
    if bad:
        _fail("transform check failed: " + "; ".join(bad[:5]), "report this; the change was undone")


def _deep_copy(objs):
    pairs, _ = _copy_group(objs)
    objs[0].Document.recompute()
    return [c for o, c in pairs if o in objs]


def _axis(v):
    s = str(v).strip().lower()
    ax = {"x": Vector(1, 0, 0), "y": Vector(0, 1, 0), "z": Z}.get(s)
    if ax is None:
        try:
            ax = units.point(v)
        except units.UnitError:
            _fail("axis must be x, y, z or 'dx,dy,dz', got %r" % (v,), "e.g. axis=z (plan rotation)")
        if ax.Length < EPS:
            _fail("axis is zero", "e.g. axis=z")
    return Vector(ax).normalize()


def _anno(d):
    g = next((o for o in d.getObjectsByLabel(ANNO) if o.TypeId == "App::DocumentObjectGroup"), None)
    if g is None:
        g = d.addObject("App::DocumentObjectGroup", "Annotations")
        g.Label = ANNO
    return g


def _color(o, rgb, face=None):
    vo = getattr(o, "ViewObject", None)
    if vo is None:
        return
    for p in ("LineColor", "TextColor", "PointColor"):
        if hasattr(vo, p):
            setattr(vo, p, rgb)
    if face is not None and hasattr(vo, "ShapeColor"):
        vo.ShapeColor = face


def _text(d, lines, p, size, label):
    t = Draft.make_text(lines if isinstance(lines, list) else [lines], Placement(p, Rotation()))
    t.Label = label
    _style(t, size)
    return t


def _flat(v):
    return Vector(v.x, v.y, 0)


# ------------------------------------------------------------------ offset / trim / corner

def _outline(o):
    """o's planar wire in model coordinates (a wall gives its baseline)."""
    t = _owner(o)
    sh = _shape(t if t is not o and _shape(t) is not None else o)
    if sh is None or not sh.Edges:
        _fail("%s has no lines to offset" % o.Label, "offset works on lines, polylines, arcs, circles, rectangles and walls")
    if sh.Solids:
        _fail("%s is a solid" % o.Label, "offset a 2D outline or a wall (its baseline is used)")
    try:
        w = sh.Wires[0] if len(sh.Wires) == 1 else Part.Wire(Part.__sortEdges__(sh.Edges))
    except Exception:
        _fail("%s is not one connected line" % o.Label, "offset one connected line or outline at a time")
    if w.findPlane() is None and w.BoundBox.ZLength > 1e-6:
        _fail("%s is not flat" % o.Label, "offset works on flat (2D) outlines")
    return w


def _to_object(d, sh, closed, label):
    edges = sh.Edges
    if all(e.Curve.TypeId == "Part::GeomLine" for e in edges):
        pts = [v.Point for v in Part.Wire(Part.__sortEdges__(edges)).OrderedVertexes]
        if closed and len(pts) > 2 and (pts[0] - pts[-1]).Length < EPS:
            pts = pts[:-1]
        o = Draft.make_wire(pts, closed=closed, face=False)
    elif len(edges) == 1 and edges[0].Curve.TypeId == "Part::GeomCircle" and edges[0].isClosed():
        c = edges[0].Curve
        o = Draft.make_circle(c.Radius, Placement(c.Center, Rotation(Z, c.Axis)), face=False)
    else:
        o = d.addObject("Part::Feature", "Offset")
        o.Shape = sh
    o.Label = label
    return o


@tool("offset", "Parallel copy of a line, polyline, arc, circle, outline or wall baseline at distance; side "
      "left/right/both (open) or outside/inside/both (closed); as_wall=true builds a matching wall")
def offset(ref, distance, side=None, as_wall=False, name=None):
    d = _doc()
    o = _one(ref)
    dist = units.length(distance)
    if dist <= 0:
        _fail("distance must be above 0", "choose the side with side=, e.g. distance=1.2m side=left")
    w = _outline(o)
    closed = w.isClosed()
    sides = ("outside", "inside", "both") if closed else ("left", "right", "both")
    side = (str(side).strip().lower() if side is not None else sides[0])
    if side not in sides:
        _fail("side %r does not fit a%s line" % (side, " closed" if closed else "n open"),
              "use one of: %s" % ", ".join(sides))
    as_wall = _bool(as_wall, "as_wall")
    wall = o if Draft.getType(o) == "Wall" else None
    if as_wall and wall is None and closed:
        _fail("as_wall needs an open line or a wall", "make walls from a closed outline with wall closed=true")
    # makeOffset2D: open wires go right for +d, closed ones outward
    want = {"left": [-dist], "right": [dist], "outside": [dist], "inside": [-dist], "both": [dist, -dist]}[side]
    if side == "both" and not closed:
        want = [-dist, dist]
    made = []
    with _guard(d):
        for k, dd in enumerate(want):
            sh = None
            if w.findPlane() is None:  # one straight segment: no plane, shift it sideways
                u = (w.Vertexes[-1].Point - w.Vertexes[0].Point).normalize()
                sh = w.copy()
                sh.translate(Vector(u.y, -u.x, 0) * dd)
            else:
                try:
                    sh = w.makeOffset2D(dd, 2, False, not closed, False)
                except Exception:
                    sh = None
            if sh is None or sh.isNull() or not sh.Edges:
                _fail("offset of %s by %s failed" % (o.Label, fl(dist)), "a smaller distance (inside offsets must fit the shape)")
            base = name or "%s offset" % o.Label
            lbl = base if len(want) == 1 else "%s %d" % (base, k + 1)
            if as_wall:
                pts = [v.Point for v in sh.Wires[0].OrderedVertexes]
                if any(e.Curve.TypeId != "Part::GeomLine" for e in sh.Edges):
                    _fail("as_wall needs straight segments", "offset without as_wall, or use straight lines")
                t = wall.Width.Value if wall else units.length(units.default("200mm", "6in"))
                h = wall.Height.Value if wall and wall.Height.Value > 0 else units.length(units.default("3000mm", "8ft"))
                side_ = {"Left": "right", "Right": "left"}.get(getattr(wall, "Align", ""), "center")
                res = _make_wall(pts, t, h, side_, False, None, None, None if d.getObjectsByLabel(lbl) else lbl)
                made.append(d.getObjectsByLabel(res["id"])[0])
            else:
                c = _to_object(d, sh, closed, lbl)
                made.append(c)
        d.recompute()
        for m in made:
            s = _shape(m)
            if s is None or not s.isValid():
                _fail("offset result is invalid", "try a smaller distance")
    lens = ", ".join("%s %s long" % (m.Label, fl(_shape(m).Length if not as_wall else _outline(m).Length)) for m in made)
    return {"id": made[0].Label, "ids": [m.Label for m in made],
            "summary": "Offset %s by %s %s: %s" % (o.Label, fl(dist), "on both sides" if side == "both" else "to the " + side, lens)}


def _boundary_edges(b, z):
    t = _owner(b) if Draft.getType(b) == "Wall" else b
    sh = _shape(t)
    if sh is None or not sh.Edges:
        _fail("boundary %s has no edges" % b.Label, "use a line, wall, outline or solid as the boundary")
    out = []
    for e in sh.Edges:
        e = e.copy()
        bb = e.BoundBox
        if bb.ZLength < 1e-6 and abs(bb.ZMin - z) > 1e-6:
            e.translate(Vector(0, 0, z - bb.ZMin))  # a plan line at another height still bounds in plan
        out.append(e)
    return Part.Compound(out)


def _hits(a, b, bound):
    """Distances t along the ray a->b (from a) where its infinite line meets the boundary."""
    u = b - a
    L = u.Length
    u.normalize()
    line = Part.LineSegment(a - u * BIG, a + u * BIG).toShape()
    ts = []
    for v in line.section(bound).Vertexes:
        ts.append((v.Point - a).dot(u))
    return L, u, sorted(set(round(t, 6) for t in ts))


@tool("trim_extend", "Trim or extend a line/polyline/wall end to a boundary object (end=start|end|auto: the end nearer "
      "the boundary); walls use the boundary wall's centreline")
def trim_extend(ref, boundary, end="auto"):
    d = _doc()
    o = _one(ref)
    b = _one(boundary)
    if o is b:
        _fail("ref and boundary are the same object", "give a different boundary")
    _unlocked([o])
    t = _pts_target(o)
    if t is None:
        _fail("%s has no editable end points" % o.Label, "works on Draft lines/polylines and walls drawn from a line")
    end = str(end).strip().lower()
    if end not in ("start", "end", "auto"):
        _fail("end must be start, end or auto", "auto picks the end nearer the boundary")
    pts = _gpts(t)
    bound = _boundary_edges(b, pts[-1].z)
    options = []
    for which in (["start", "end"] if end == "auto" else [end]):
        a, p = (pts[1], pts[0]) if which == "start" else (pts[-2], pts[-1])
        L, u, ts = _hits(a, p, bound)
        inside = [x for x in ts if EPS < x < L - 1e-4]
        beyond = [x for x in ts if x > L + 1e-4]
        if inside:
            options.append((L - max(inside), which, a + u * max(inside), "trimmed"))
        elif beyond:
            options.append((min(beyond) - L, which, a + u * min(beyond), "extended"))
        elif any(abs(x - L) <= 1e-4 for x in ts):
            options.append((0.0, which, p, "already at"))
    if not options:
        _fail("%s does not reach %s, even extended" % ("neither end of " + o.Label if end == "auto" else
                                                          "the %s of %s" % (end, o.Label), b.Label),
              "pick a boundary that crosses the line's direction (parallel lines never meet)")
    change, which, newp, how = min(options, key=lambda x: x[0])
    if how != "already at":
        if which == "start":
            pts[0] = newp
        else:
            pts[-1] = newp
        _set_gpts(t, pts)
        d.recompute()
        _recut(d, [o])
    sh = _shape(t)
    return {"id": o.Label, "summary": "%s %s %s %s at %s (%s); now %s long" % (
        o.Label, which, how, b.Label, "(%s, %s)" % (fl(newp.x), fl(newp.y)), fl(change), fl(sh.Length)),
        "change": fl(change)}


def _corner_pair(o1, o2, r, kind):
    t1, t2 = _pts_target(o1), _pts_target(o2)
    if t1 is None or t2 is None:
        _fail("both objects need editable end points", "works on Draft lines/polylines and walls drawn from a line")
    p1, p2 = _gpts(t1), _gpts(t2)
    z = p1[-1].z
    a1, b1, a2, b2 = _flat(p1[0]), _flat(p1[-1]), _flat(p2[0]), _flat(p2[-1])
    # which end of each meets the other: the pair of ends closest together
    ends = min(((i, j) for i in (0, -1) for j in (0, -1)),
               key=lambda ij: ((b1 if ij[0] else a1) - (b2 if ij[1] else a2)).Length)
    seg1 = (_flat(p1[1]), a1) if ends[0] == 0 else (_flat(p1[-2]), b1)
    seg2 = (_flat(p2[1]), a2) if ends[1] == 0 else (_flat(p2[-2]), b2)
    u1, u2 = (seg1[1] - seg1[0]).normalize(), (seg2[1] - seg2[0]).normalize()
    den = u1.x * u2.y - u1.y * u2.x
    if abs(den) < 1e-9:
        _fail("%s and %s are parallel" % (o1.Label, o2.Label), "a corner needs two lines that meet at an angle")
    w = seg2[0] - seg1[0]
    s = (w.x * u2.y - w.y * u2.x) / den
    X = seg1[0] + u1 * s
    v1, v2 = (seg1[0] - X), (seg2[0] - X)
    if v1.Length < EPS or v2.Length < EPS:
        _fail("the corner falls on a line's other end", "pick lines that run toward each other")
    room = min(v1.Length, v2.Length)
    v1.normalize()
    v2.normalize()
    th = math.acos(max(-1.0, min(1.0, v1.dot(v2))))
    extra = None
    if r <= EPS:
        e1 = e2 = X
    else:
        dt = r / math.tan(th / 2) if kind == "fillet" else r
        if dt >= room - EPS:
            _fail("%s %s does not fit: it needs %s of each line, the shorter has %s" % (kind, fl(r), fl(dt), fl(room)),
                  "use a smaller radius/size")
        e1, e2 = X + v1 * dt, X + v2 * dt
        if kind == "fillet":
            bis = (v1 + v2).normalize()
            c = X + bis * (r / math.sin(th / 2))
            mid = c + (X - c).normalize() * r
            extra = Draft.make_arc_3points([e1 + Vector(0, 0, z), mid + Vector(0, 0, z), e2 + Vector(0, 0, z)])
        else:
            extra = Draft.make_line(e1 + Vector(0, 0, z), e2 + Vector(0, 0, z))
    for t, p, i, e in ((t1, p1, ends[0], e1), (t2, p2, ends[1], e2)):
        p[i] = Vector(e.x, e.y, p[i].z)
        _set_gpts(t, p)
    return X, th, extra


@tool("corner", "Fillet or chamfer: two lines/walls (radius 0 joins them sharp, trimming or extending both), or every "
      "corner of one polyline/wall baseline; kind=fillet|chamfer, radius = fillet radius or chamfer size")
def corner(refs, radius="0", kind="fillet", vertex=None):
    d = _doc()
    objs = _refs(refs)
    _unlocked(objs)
    r = units.length(radius)
    kind = str(kind).strip().lower()
    if kind not in ("fillet", "chamfer"):
        _fail("kind must be fillet or chamfer")
    if r < 0:
        _fail("radius must be 0 or more")
    if len(objs) == 2:
        if r > EPS and any(Draft.getType(o) == "Wall" for o in objs):
            _fail("walls can only be joined sharp (radius 0)", "for a curved wall: corner refs=<one wall> radius=...")
        with _guard(d):
            X, th, extra = _corner_pair(objs[0], objs[1], r, kind)
            if extra is not None:
                extra.Label = "%s %s-%s" % (kind, objs[0].Label, objs[1].Label)
            d.recompute()
            _recut(d, objs)
        what = "joined sharp" if r <= EPS else "%s %s" % (kind, fl(r))
        return {"id": extra.Label if extra is not None else objs[0].Label,
                "summary": "%s and %s %s at (%s, %s), %.1f deg between them" % (
                    objs[0].Label, objs[1].Label, what, fl(X.x), fl(X.y), math.degrees(th))}
    if len(objs) != 1:
        _fail("give one polyline/wall, or two lines/walls", "e.g. refs='Wall,Wall001' radius=0")
    o = objs[0]
    t = _pts_target(o)
    if t is None:
        _fail("%s has no polyline corners" % o.Label, "works on Draft polylines and walls drawn from a polyline")
    if r <= EPS:
        _fail("radius must be above 0 for a single polyline", "e.g. radius=500mm")
    if len(t.Points) < 3 and not getattr(t, "Closed", False):
        _fail("%s has no corners (2 points)" % o.Label, "to join two lines give refs='Line,Line001'")
    if vertex is not None:
        i = int(vertex)
        n = len(t.Points)
        if kind == "fillet":
            _fail("a single-corner fillet is not supported", "fillet all corners (leave vertex out), or chamfer that corner")
        closed = bool(getattr(t, "Closed", False))
        if not (0 <= i < n) or (not closed and i in (0, n - 1)):
            _fail("vertex %s is not a corner" % vertex, "corners are point indexes %s" % (
                "0..%d" % (n - 1) if closed else "1..%d" % (n - 2)))
        p = _gpts(t)
        a, c, b = p[i - 1], p[i], p[(i + 1) % n]
        if r >= min((a - c).Length, (b - c).Length):
            _fail("chamfer %s is longer than the corner's sides" % fl(r), "use a smaller size")
        p[i:i + 1] = [c + (a - c).normalize() * r, c + (b - c).normalize() * r]
        _set_gpts(t, p)
    else:
        if kind == "fillet":
            t.ChamferSize = 0
            t.FilletRadius = r
        else:
            t.FilletRadius = 0
            t.ChamferSize = r
    d.recompute()
    s = _shape(t)
    if s is None or not s.isValid() or ("Invalid" in t.State):
        _fail("%s %s does not fit %s's corners" % (kind, fl(r), o.Label), "use a smaller radius")
    _recut(d, [o])
    return {"id": o.Label, "summary": "%s: %s %s on %s; outline now %s long" % (
        o.Label, kind, fl(r), "corner %s" % vertex if vertex is not None else "every corner", fl(s.Length))}


# ------------------------------------------------------------------ mirror / rotate / scale

def _reflect(p, base, n):
    return p - n * (2 * (p - base).dot(n))


def _mirror_opening(h, base, n):
    """Reflect a door/window placement: hinge side flips, it stays in the mirrored wall."""
    R = h.Placement.Rotation
    x, y, zz = R.multVec(Vector(1, 0, 0)), R.multVec(Vector(0, 1, 0)), R.multVec(Vector(0, 0, 1))
    w = h.Width.Value if hasattr(h, "Width") else 0.0
    rx = lambda v: v - n * (2 * v.dot(n))
    nx, ny, nz = rx(x) * -1, rx(y), rx(zz)
    m = FreeCAD.Matrix(nx.x, ny.x, nz.x, 0, nx.y, ny.y, nz.y, 0, nx.z, ny.z, nz.z, 0, 0, 0, 0, 1)
    h.Placement = Placement(_reflect(h.Placement.Base + x * w, base, n), Rotation(m))


def _mirror_inplace(o, base, n):
    t = _pts_target(o)
    _set_gpts(t, [_reflect(p, base, n) for p in _gpts(t)])
    if Draft.getType(o) == "Wall" and getattr(o, "Align", "Center") in ("Left", "Right"):
        o.Align = {"Left": "Right", "Right": "Left"}[o.Align]  # the body stays on the mirrored side
    for h in _hosted(o):
        _mirror_opening(h, base, n)


@tool("mirror", "Mirror objects across a plan line p1-p2 (or plane=xz|yz|xy through at); copy=true keeps the original. "
      "Walls/lines are mirrored for real (doors flip hand); solids get a linked mirrored copy")
def mirror(refs, p1=None, p2=None, plane=None, at="0,0,0", copy=True):
    d = _doc()
    objs = _targets(refs)
    copy = _bool(copy, "copy")
    if plane is not None:
        n = {"xz": Vector(0, 1, 0), "yz": Vector(1, 0, 0), "xy": Z}.get(str(plane).strip().lower())
        if n is None:
            _fail("plane must be xz, yz or xy", "or give the mirror line p1, p2 in plan")
        base = units.point(at)
    else:
        if p1 is None or p2 is None:
            _fail("give the mirror line p1 and p2, or plane=", "e.g. p1='5m,0' p2='5m,10m' (a vertical mirror at x=5 m)")
        a, b = units.point(p1), units.point(p2)
        if (_flat(b) - _flat(a)).Length < EPS:
            _fail("p1 and p2 are the same point in plan", "give two different points on the mirror line")
        n = (b - a).cross(Z)
        n.z = 0
        n.normalize()
        base = a
    objs = _drop_hosted(objs)
    made, kept = [], []
    with _guard(d):
        exact = [o for o in objs if _pts_target(o) is not None]
        other = [o for o in objs if o not in exact]
        if exact:
            work = _deep_copy(exact) if copy else exact
            for o in work:
                _mirror_inplace(o, base, n)
            made += work
        for o in other:
            if _shape(o) is None:
                _fail("%s has no geometry to mirror" % o.Label)
            m = d.addObject("Part::Mirroring", "Mirror")
            m.Source, m.Base, m.Normal = o, base, n
            m.Label = "%s mirrored" % o.Label
            made.append(m)
            if not copy:
                o.Visibility = False
                kept.append(o.Label)
        d.recompute()
        _recut(d, made)
        for m in made:
            s = _shape(m)
            if s is None or not s.isValid():
                _fail("mirrored %s is invalid" % m.Label)
    note = ("; originals kept hidden as the source of: %s" % ", ".join(kept)) if kept else ""
    return {"id": made[0].Label, "ids": [m.Label for m in made], "summary": "Mirrored %s across the plane through (%s, %s) "
            "normal (%.2f, %.2f, %.2f)%s%s" % (", ".join(o.Label for o in objs), fl(base.x), fl(base.y), n.x, n.y, n.z,
                                              " as copies %s" % ", ".join(m.Label for m in made) if copy else "", note)}


@tool("rotate", "Rotate objects by angle about center (default 0,0) around axis z|x|y; walls keep their doors/windows; "
      "copy=true rotates a verified copy")
def rotate(refs, angle, center="0,0", axis="z", copy=False):
    d = _doc()
    objs = _targets(refs)
    a = units.angle(angle)
    if abs(math.remainder(a, 360.0)) < 1e-9:
        _fail("angle %s is a full turn: nothing would change" % angle, "e.g. angle=90deg (counter-clockwise; negative turns clockwise)")
    c = units.point(center)
    M = Placement(Vector(), Rotation(_axis(axis), a), c)
    copy = _bool(copy, "copy")
    with _guard(d):
        work = _deep_copy(objs) if copy else objs
        every = work + [h for o in work for h in _hosted(o) if h not in work]
        before = _snap(every)
        done, moved = set(), []
        for o in work:
            _apply(o, M, done, moved)
        d.recompute()
        _recut(d, work)
        _rigid_check(every, before, M)
    return {"id": work[0].Label, "ids": [o.Label for o in work], "summary": "Rotated %s%s by %g deg about (%s, %s)" % (
        ", ".join(moved), " (copies)" if copy else "", a, fl(c.x), fl(c.y))}


def _factors(v):
    parts = _list(v) if isinstance(v, str) else (list(v) if isinstance(v, (list, tuple)) else [v])
    try:
        f = [float(x) for x in parts]
    except (TypeError, ValueError):
        _fail("factor must be a number or 'sx,sy[,sz]', got %r" % (v,), "e.g. factor=2 or factor=0.5 or factor='2,1,1'")
    if len(f) == 1:
        f = f * 3
    elif len(f) == 2:
        f.append(1.0)
    if len(f) != 3 or any(x <= 0 for x in f):
        _fail("factor must be 1-3 numbers above 0", "e.g. factor=2 (uniform) or factor='1.5,1' (x and y)")
    return Vector(*f)


@tool("scale", "Scale objects about center by factor (2, 0.5, or per-axis 'sx,sy[,sz]'); walls scale their baseline "
      "and height (doors/windows keep their size, positions follow); copy=true scales a copy")
def scale(refs, factor, center="0,0", copy=False):
    d = _doc()
    objs = _targets(refs)
    f = _factors(factor)
    if (f - Vector(1, 1, 1)).Length < EPS:
        _fail("factor 1 changes nothing", "e.g. factor=2")
    c = units.point(center)
    copy = _bool(copy, "copy")
    uniform = abs(f.x - f.y) < EPS and abs(f.y - f.z) < EPS
    objs = _drop_hosted(objs)
    sp = lambda p: c + Vector((p.x - c.x) * f.x, (p.y - c.y) * f.y, (p.z - c.z) * f.z)
    out, notes = [], []
    with _guard(d):
        before = {o.Name: _size(_shape(o)) for o in objs if _shape(o) is not None}
        names = [o.Name for o in objs]
        for o in objs:
            if Draft.getType(o) == "Wall":
                w = _deep_copy([o])[0] if copy else o
                t = _pts_target(w)
                if t is None:
                    _fail("wall %s has no line baseline to scale" % o.Label, "scale works on walls drawn from a line")
                _set_gpts(t, [sp(p) for p in _gpts(t)])
                if w.Height.Value > 0:
                    w.Height = w.Height.Value * f.z
                if abs(f.x - f.y) < EPS:
                    w.Width = w.Width.Value * f.x
                else:
                    notes.append("%s keeps its thickness (x and y factors differ)" % w.Label)
                for h in _hosted(w):
                    h.Placement = Placement(sp(h.Placement.Base), h.Placement.Rotation)
                out.append(w)
                continue
            lbl, groups = o.Label, [g for g in o.InList if g.isDerivedFrom("App::DocumentObjectGroup")]
            r = Draft.scale([o], f, center=c, copy=copy)
            r = (r[0] if r else None) if isinstance(r, list) else r
            if r is None:
                _fail("%s could not be scaled" % lbl)
            if not copy and r is not o:
                r.Label = lbl  # Draft replaced the object by a plain shape
                for g in groups:
                    g.addObject(r)
                notes.append("%s is now a plain shape (no longer parametric)" % lbl)
            elif copy:
                r.Label = "%s scaled" % lbl
            out.append(r)
        d.recompute()
        _recut(d, out)
        for nm, r in zip(names, out):
            s = _shape(r)
            if s is None:
                continue
            if not s.isValid():
                _fail("scaled %s is invalid" % r.Label)
            k, v0 = before.get(nm, (None, None))
            if uniform and k and Draft.getType(r) != "Wall":
                want = v0 * f.x ** {"length": 1, "area": 2, "volume": 3}[k]
                if abs(_size(s)[1] - want) > 1e-3 * want + 1e-6:
                    _fail("%s %s is %.4g, expected %.4g" % (r.Label, k, _size(s)[1], want), "report this; undone")
    bb = FreeCAD.BoundBox()
    for r in out:
        if _shape(r) is not None:
            bb.add(_shape(r).BoundBox)
    fs = ("%g" % f.x) if uniform else "%g x %g x %g" % (f.x, f.y, f.z)
    return {"id": out[0].Label, "ids": [r.Label for r in out], "summary": "Scaled %s by %s about (%s, %s); now %s x %s%s" % (
        ", ".join(r.Label for r in out), fs, fl(c.x), fl(c.y), fl(bb.XLength), fl(bb.YLength),
        ("; " + "; ".join(notes)) if notes else "")}


# ------------------------------------------------------------------ arrays

@tool("array_polar", "Polar array: count copies of objects around center over angle (360 = full circle), copies turn "
      "with the array; one linked array object per input object")
def array_polar(refs, count, center="0,0", angle="360deg"):
    d = _doc()
    objs = _targets(refs)
    n = int(count)
    if n < 2 or n > 360:
        _fail("count must be 2..360", "count includes the original, e.g. count=8")
    a = units.angle(angle)
    if abs(a) < EPS or abs(a) > 360:
        _fail("angle must be between 0 and 360 degrees (not 0)", "360 = full circle")
    c = units.point(center)
    made = []
    with _guard(d):
        for o in objs:
            if _shape(o) is None:
                _fail("%s has no geometry to array" % o.Label)
            arr = Draft.make_polar_array(o, number=n, angle=a, center=c, use_link=False)
            arr.Label = "%s polar array" % o.Label
            made.append(arr)
        d.recompute()
        for arr, o in zip(made, objs):
            s, s0 = _shape(arr), _shape(o)
            k, v0 = _size(s0)
            if s is None or abs(_size(s)[1] - n * v0) > 1e-3 * n * v0 + 1e-6 and k != "length":
                _fail("%s does not hold %d copies of %s" % (arr.Label, n, o.Label), "copies may overlap; use fewer or a larger radius")
            if k == "length" and abs(s.Length - n * v0) > 1e-3 * n * v0 + 1e-6:
                _fail("%s does not hold %d copies of %s" % (arr.Label, n, o.Label))
    step = a / (n if abs(a) >= 360 - EPS else n - 1)
    return {"id": made[0].Label, "ids": [m.Label for m in made], "summary": "%s: %d copies around (%s, %s), %g deg apart" % (
        ", ".join(m.Label for m in made), n, fl(c.x), fl(c.y), step)}


@tool("array_path", "Path array: count copies of an object spaced evenly along a path curve (line, polyline, arc, "
      "spline, wall baseline); align=true turns copies with the path")
def array_path(ref, path, count, align=True):
    d = _doc()
    o = _targets(ref)[0]
    p = _one(path)
    if p is o:
        _fail("ref and path are the same object", "give the object to repeat and a separate path")
    pth = _owner(p) if Draft.getType(p) == "Wall" else p
    sh = _shape(pth)
    if sh is None or not sh.Edges:
        _fail("%s has no curve to follow" % p.Label, "draw a line/polyline/arc/curve first")
    n = int(count)
    if n < 2 or n > 500:
        _fail("count must be 2..500", "count includes both ends of the path")
    if _shape(o) is None:
        _fail("%s has no geometry to array" % o.Label)
    with _guard(d):
        arr = Draft.make_path_array(o, pth, count=n, align=_bool(align, "align"), use_link=False)
        arr.Label = "%s along %s" % (o.Label, p.Label)
        d.recompute()
        s = _shape(arr)
        k, v0 = _size(_shape(o))
        if s is None or abs(_size(s)[1] - n * v0) > 1e-3 * n * v0 + 1e-6:
            _fail("%s does not hold %d copies" % (arr.Label, n), "copies may overlap along a tight curve; use fewer")
    return {"id": arr.Label, "summary": "%s: %d copies of %s along %s (%s long, every %s)" % (
        arr.Label, n, o.Label, p.Label, fl(sh.Length), fl(sh.Length / (n - 1 if not sh.isClosed() else n)))}


# ------------------------------------------------------------------ hatch

# real-size architectural patterns in mm (scale 1): angle, x0, y0, shift, spacing[, dash, gap...]
PATTERNS = {
    "tile": "Floor/wall tile grid 300 x 300", "brick": "Brick courses 225 x 75, half bond",
    "concrete": "Concrete speckle", "earth": "Earth / soil", "insulation": "Batt insulation zigzag",
    "wood": "Wood grain", "diagonal": "45 degree lines, 100 apart", "cross": "Diagonal crosshatch, 100 apart",
}
_PAT = """*tile, Floor tile 300 x 300
0,0,0,0,300
90,0,0,0,300
*brick, Brick 225 x 75 half bond
0,0,0,0,75
90,0,0,75,112.5,75,-75
*concrete, Concrete speckle
50,0,0,60,80,20,-100
355,0,0,-30,95,12,-150
100.45,10,0,60,70,8,-130
*earth, Earth
0,0,0,100,100,100,-100
0,0,37.5,100,100,100,-100
0,0,75,100,100,100,-100
90,12.5,87.5,100,100,100,-100
90,50,87.5,100,100,100,-100
90,87.5,87.5,100,100,100,-100
*insulation, Batt insulation
75.964,0,0,-12.127,48.507,103.078,-103.078
104.036,50,0,12.127,48.507,103.078,-103.078
*wood, Wood grain
0,0,0,170,22,500,-70,300,-50
*diagonal, 45 degree lines
45,0,0,0,100
*cross, Diagonal crosshatch
45,0,0,0,100
135,0,0,0,100
"""


def _pat_file():
    folder = os.path.join(FreeCAD.getUserAppDataDir(), "AIBridge")
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, "aibridge_hatch.pat")
    try:
        same = open(path).read() == _PAT
    except OSError:
        same = False
    if not same:
        with open(path, "w") as fh:
            fh.write(_PAT)
    return path


def _hatch_base(d, o):
    """An object with flat faces to hatch: o itself, a face from its closed outline, or a solid's top face."""
    sh = _shape(o)
    if sh is None:
        _fail("%s has no geometry" % o.Label)
    if sh.Solids:
        top = max(sh.Faces, key=lambda f: (f.BoundBox.ZMax if f.findPlane() and abs(abs(f.normalAt(0, 0).z) - 1) < 1e-6
                                            else -BIG, f.Area))
        if not top.findPlane() or abs(abs(top.normalAt(0, 0).z) - 1) > 1e-6:
            _fail("%s has no flat top face" % o.Label, "hatch a 2D outline instead")
        f = d.addObject("Part::Feature", "HatchArea")
        f.Shape = top
        f.Label = "%s top face" % o.Label
        f.Visibility = False
        return f, top.Area
    if sh.Faces:
        return o, sum(x.Area for x in sh.Faces)
    if sh.Wires and all(w.isClosed() for w in sh.Wires):
        f = d.addObject("Part::Face", "HatchArea")
        f.Sources = [o]
        f.Label = "%s area" % o.Label
        f.Visibility = False
        d.recompute()
        fs = _shape(f)
        if fs is None or not fs.Faces:
            _fail("%s's outline could not be filled" % o.Label, "use a flat closed outline")
        return f, fs.Area
    _fail("%s is not a closed area" % o.Label, "hatch a closed outline (rect, closed polyline, plan room, slab)")


@tool("hatch", "Fill a closed area or a solid's top face with a pattern: tile, brick, concrete, earth, insulation, wood, "
      "diagonal, cross; scale multiplies the real-size pattern, angle turns it")
def hatch(ref, pattern, scale="1", angle="0", name=None):
    d = _doc()
    o = _one(ref)
    pat = str(pattern).strip().lower()
    if pat not in PATTERNS:
        _fail("unknown pattern %r" % pattern, "patterns: %s" % ", ".join(PATTERNS))
    try:
        sc = float(scale)
    except (TypeError, ValueError):
        sc = 0
    if not sc > 0:
        _fail("scale must be a number above 0", "1 = real size (tile 300 mm); 2 = twice as large")
    ang = units.angle(angle)
    with _guard(d):
        base, area = _hatch_base(d, o)
        h = Draft.make_hatch(base, _pat_file(), pat, sc, ang)
        _label(h, name, "%s %s hatch" % (o.Label, pat))
        d.recompute()
        s = _shape(h)
        if s is None or not s.Edges:
            _fail("the %s pattern left no lines in %s" % (pat, o.Label), "the area may be smaller than one pattern "
                  "repeat; use a smaller scale")
        if len(s.Edges) > 20000:
            _fail("hatch has %d lines (too dense)" % len(s.Edges), "use a larger scale")
    return {"id": h.Label, "summary": "%s: %s pattern (%s) in %s, area %s, scale %g, angle %g deg, %d lines" % (
        h.Label, pat, PATTERNS[pat], o.Label, units.fmt_area(area), sc, ang, len(s.Edges))}


# ------------------------------------------------------------------ dimensions / leader

def _dim_val(dm):
    for p in ("Distance", "Angle"):
        v = getattr(dm, p, None)
        if v is not None:
            return getattr(v, "Value", v)
    return None


@tool("dimension", "Dimension: kind aligned|horizontal|vertical (start, end, offset), angular (center, start, end), "
      "radial|diameter (ref = circle/arc object); goes in the Annotations group")
def dimension(kind="aligned", start=None, end=None, offset=None, center=None, ref=None, edge=None, size=None):
    d = _doc()
    kind = str(kind).strip().lower()
    kinds = ("aligned", "horizontal", "vertical", "angular", "radial", "diameter")
    if kind not in kinds:
        _fail("unknown kind %r" % kind, "kinds: %s" % ", ".join(kinds))
    fs = _font(d, size)
    with _guard(d):
        if kind in ("aligned", "horizontal", "vertical"):
            if start is None or end is None:
                _fail("%s needs start and end" % kind, "e.g. dimension kind=%s start='0,0' end='4m,0'" % kind)
            a, b = units.point(start), units.point(end)
            if (b - a).Length < EPS:
                _fail("start and end are the same point")
            off = units.length(offset) if offset is not None else fs * 4
            u = (b - a).normalize()
            n = {"horizontal": Vector(0, 1, 0), "vertical": Vector(-1, 0, 0)}.get(kind, Vector(-u.y, u.x, 0))
            dm = Draft.make_linear_dimension(a, b, (a + b) * 0.5 + n * off)
            if kind != "aligned":
                dm.Direction = Vector(1, 0, 0) if kind == "horizontal" else Vector(0, 1, 0)
            want = {"aligned": (b - a).Length, "horizontal": abs(b.x - a.x), "vertical": abs(b.y - a.y)}[kind]
            if want < EPS:
                _fail("the %s distance between start and end is 0" % kind, "use kind=aligned, or points apart in %s" % (
                    "x" if kind == "horizontal" else "y"))
            text = fl(want)
        elif kind == "angular":
            if center is None or start is None or end is None:
                _fail("angular needs center, start and end points", "e.g. center='0,0' start='2m,0' end='0,2m' (90 deg, "
                      "measured counter-clockwise from start to end)")
            c, a, b = units.point(center), units.point(start), units.point(end)
            if (a - c).Length < EPS or (b - c).Length < EPS:
                _fail("start and end must differ from center")
            a1 = math.degrees(math.atan2(a.y - c.y, a.x - c.x))
            a2 = math.degrees(math.atan2(b.y - c.y, b.x - c.x))
            want = (a2 - a1) % 360
            if want < 1e-6:
                _fail("start and end lie in the same direction from center", "the angle would be 0")
            rad = units.length(offset) if offset is not None else min((a - c).Length, (b - c).Length) * 0.6
            mid = math.radians(a1 + want / 2)
            dm = Draft.make_angular_dimension(c, [a1, a2], c + Vector(math.cos(mid), math.sin(mid), 0) * rad, Z)
            text = "%.2f deg" % want
        else:
            if ref is None:
                _fail("%s needs ref: a circle or arc object" % kind, "e.g. dimension kind=%s ref=Column" % kind)
            o = _one(ref)
            sh = _shape(o)
            circ = [i for i, e in enumerate(sh.Edges if sh else []) if e.Curve.TypeId == "Part::GeomCircle"]
            if not circ:
                _fail("%s has no circular edge" % o.Label, "use a circle, arc, cylinder or round column")
            i = int(edge) - 1 if edge is not None else circ[0]
            if i not in circ:
                _fail("edge %s is not circular" % edge, "circular edges: %s" % ", ".join(str(x + 1) for x in circ[:12]))
            e = sh.Edges[i]
            ang = math.radians(45)
            p = e.Curve.Center + Vector(math.cos(ang), math.sin(ang), 0) * e.Curve.Radius * 0.6
            dm = Draft.make_radial_dimension_obj(o, i + 1, "radius" if kind == "radial" else "diameter", p)
            want = e.Curve.Radius * (1 if kind == "radial" else 2)
            text = ("R " if kind == "radial" else "dia ") + fl(want)
        dm.Label = "%s dimension" % kind.capitalize()
        _anno(d).addObject(dm)
        _style(dm, fs)
        vo = getattr(dm, "ViewObject", None)
        if vo is not None and units._IMP[0] and not units.doc_imperial(d) and "Override" in vo.PropertiesList \
                and kind != "angular":
            vo.Override = ("R " if kind == "radial" else "dia " if kind == "diameter" else "") + units.fmt_ftin(want)
        d.recompute()
        got = _dim_val(dm)
        if kind in ("horizontal", "vertical"):  # the view shows the length projected on Direction
            got = abs((dm.End - dm.Start).dot(dm.Direction))
        if got is None or abs(got - want) > 0.01:
            _fail("dimension measured %s, expected %s" % (got, text), "report this; undone")
    return {"id": dm.Label, "summary": "%s %s" % (dm.Label, text), "value": text}


@tool("leader", "Leader/callout: arrow from target point to a note at 'at' (text: \\n or a JSON list for lines); "
      "in the Annotations group")
def leader(target, at, text, size=None):
    d = _doc()
    t, p = units.point(target), units.point(at)
    if (t - p).Length < EPS:
        _fail("target and at are the same point", "put the note away from what it points at, e.g. at='3m,2m'")
    lines = text if isinstance(text, list) else _list(text) if str(text).strip().startswith("[") else \
        str(text).replace("\\n", "\n").split("\n")
    lines = [str(x) for x in lines if str(x).strip()]
    if not lines:
        _fail("text is empty", "e.g. text='Existing wall to be removed'")
    fs = _font(d, size)
    with _guard(d):
        lb = Draft.make_label(target_point=t, placement=p, custom_text=lines, label_type="Custom",
                              direction="Horizontal", distance=(-fs * 2 if t.x < p.x else fs * 2))
        lb.Label = "Leader"
        _anno(d).addObject(lb)
        _style(lb, fs)
        d.recompute()
        if not lb.Points or (lb.Points[-1] - t).Length > 0.01:
            _fail("leader does not start at the target", "report this; undone")
    return {"id": lb.Label, "summary": "%s from (%s, %s) to note '%s' at (%s, %s)" % (
        lb.Label, fl(t.x), fl(t.y), " / ".join(lines)[:60], fl(p.x), fl(p.y))}


# ------------------------------------------------------------------ layers, clone, blocks

_COLORS = {"black": (0, 0, 0), "white": (1, 1, 1), "red": (1, 0, 0), "green": (0, 0.6, 0), "blue": (0, 0, 1),
           "yellow": (1, 1, 0), "cyan": (0, 1, 1), "magenta": (1, 0, 1), "orange": (1, 0.5, 0), "grey": (0.5, 0.5, 0.5),
           "gray": (0.5, 0.5, 0.5), "brown": (0.55, 0.35, 0.2), "purple": (0.5, 0, 0.5)}


def _rgb(v):
    s = str(v).strip().lower()
    if s in _COLORS:
        return tuple(float(x) for x in _COLORS[s])
    if s.startswith("#") and len(s) == 7:
        try:
            return tuple(int(s[i:i + 2], 16) / 255.0 for i in (1, 3, 5))
        except ValueError:
            pass
    parts = _list(s)
    if len(parts) == 3:
        try:
            f = [float(x) for x in parts]
            if all(0 <= x <= 255 for x in f):
                return tuple(x / 255.0 for x in f) if max(f) > 1 else tuple(f)
        except ValueError:
            pass
    _fail("cannot read colour %r" % (v,), "a name (%s), '#rrggbb' or 'r,g,b'" % ", ".join(sorted(_COLORS)))


def _layers(d):
    return [o for o in d.Objects if Draft.getType(o) == "Layer"]


@tool("layer", "Layer: create (name), assign refs, set color/line_width, visible=false hides its objects, locked=true "
      "protects them from the drafting tools; one call can do several")
def layer(name, refs=None, color=None, line_width=None, visible=None, locked=None):
    d = _doc()
    name = str(name or "").strip()
    if not name:
        _fail("give the layer a name", "e.g. layer name=A-WALL refs='Wall,Wall001' color=red")
    ly = next((o for o in _layers(d) if o.Label == name), None)
    other = [o for o in d.getObjectsByLabel(name) if Draft.getType(o) != "Layer"]
    if ly is None and other:
        _fail("%r is already the label of a %s" % (name, other[0].TypeId), "pick another layer name")
    objs = _refs(refs) if refs is not None else []
    if any(Draft.getType(o) in ("Layer", "LayerContainer") for o in objs):
        _fail("a layer cannot go on a layer", "pass model objects in refs")
    rgb = _rgb(color) if color is not None else None
    lw = units.length(line_width) if line_width is not None else None
    if lw is not None and lw <= 0:
        _fail("line_width must be above 0", "screen pixels, e.g. line_width=2")
    done = []
    with _guard(d):
        if ly is None:
            ly = Draft.make_layer(name)
            ly.Label = name
            done.append("created")
        for p, t in (("Locked", "App::PropertyBool"), ("LayerColor", "App::PropertyColor")):
            if p not in ly.PropertiesList:
                ly.addProperty(t, p, "AI", "set by the layer tool")
        for o in objs:
            ly.Proxy.addObject(ly, o)
        if objs:
            done.append("assigned %s" % ", ".join(o.Label for o in objs))
        members = list(ly.Group)
        if rgb is not None:
            ly.LayerColor = rgb
            vo = getattr(ly, "ViewObject", None)
            if vo is not None:
                vo.LineColor = rgb
                vo.ShapeColor = rgb
            for o in members:
                _color(o, rgb, rgb)
            done.append("colour %s" % (color,))
        if lw is not None:
            vo = getattr(ly, "ViewObject", None)
            if vo is not None and hasattr(vo, "LineWidth"):
                vo.LineWidth = lw
            done.append("line width %g" % lw)
        if visible is not None:
            vis = _bool(visible, "visible")
            ly.Visibility = vis
            for o in members:
                o.Visibility = vis
            done.append("shown" if vis else "hidden")
        if locked is not None:
            lk = _bool(locked, "locked")
            ly.Locked = lk
            for o in members:
                for p in ("Placement", "Points", "Length", "Width", "Height", "Radius"):
                    if p in o.PropertiesList:
                        o.setEditorMode(p, ["ReadOnly"] if lk else [])
            done.append("locked" if lk else "unlocked")
    return {"id": ly.Label, "summary": "Layer %s: %s; %d object(s) on it%s" % (
        ly.Label, ", ".join(done) or "no change", len(ly.Group), ", locked" if ly.Locked else ""),
        "members": [o.Label for o in ly.Group][:30]}


@tool("clone", "Linked copy that follows the original (edit the original, every clone updates); offset moves it, "
      "count makes a row of clones")
def clone(refs, offset, count=1):
    d = _doc()
    objs = _targets(refs)
    v = units.point(offset)
    n = int(count)
    if n < 1 or n > 100:
        _fail("count must be 1..100")
    if v.Length < EPS:
        _fail("offset is zero; the clone would sit on the original", "e.g. offset='5m,0'")
    made = []
    with _guard(d):
        for k in range(1, n + 1):
            for o in objs:
                if _shape(o) is None:
                    _fail("%s has no geometry to clone" % o.Label)
                c = Draft.make_clone(o, v * k)
                c.Label = "%s clone" % o.Label
                made.append((o, c))
        d.recompute()
        for o, c in made:
            s0, s1 = _shape(o), _shape(c)
            if s1 is None or abs(_size(s1)[1] - _size(s0)[1]) > 1e-3 * _size(s0)[1] + 1e-6:
                _fail("clone of %s does not match it" % o.Label, "report this; undone")
    return {"id": made[0][1].Label, "ids": [c.Label for _, c in made][:20], "summary": "%d clone(s) of %s, every %s, %s; "
            "they follow the original" % (len(made), ", ".join(o.Label for o in objs), fl(v.Length),
                                          "(%s, %s)" % (fl(v.x), fl(v.y)))}


def _blocks(d):
    g = next((o for o in d.getObjectsByLabel(BLOCKS) if o.TypeId == "App::DocumentObjectGroup"), None)
    return g, ([o for o in g.Group if o.TypeId == "App::Part"] if g else [])


@tool("block", "Reusable symbol: action=save puts refs into a named block (base = insertion point; keep=true leaves an "
      "instance in place); action=insert places it at a point with rotation and scale; action=list")
def block(action, name=None, refs=None, base="0,0", at=None, rotation="0", scale="1", keep=True):
    d = _doc()
    action = str(action).strip().lower()
    g, defs = _blocks(d)
    names = [b.Label for b in defs]
    if action == "list":
        return {"id": BLOCKS, "summary": "Blocks: %s" % (", ".join(names) or "none yet"), "blocks": names}
    if action not in ("save", "insert"):
        _fail("action must be save, insert or list")
    name = str(name or "").strip()
    if not name:
        _fail("give the block a name", "e.g. block action=save name=Toilet refs='Bowl,Tank' base='0,0'")
    if action == "save":
        if name in names or d.getObjectsByLabel(name):
            _fail("%r is already taken" % name, "pick another block name; blocks: %s" % (", ".join(names) or "none"))
        if refs is None:
            _fail("save needs refs: the objects that make the block")
        objs = _targets(refs)
        objs = [o for o in objs if o.Name not in {h.Name for x in objs for h in _hosted(x)}]
        b0 = units.point(base)
        with _guard(d):
            if g is None:
                g = d.addObject("App::DocumentObjectGroup", "Blocks")
                g.Label = BLOCKS
            part = d.addObject("App::Part", "Block")
            part.Label = name
            g.addObject(part)
            M = Placement(b0 * -1, Rotation())
            done, moved = set(), []
            for o in objs:
                _apply(o, M, done, moved)
                for h in [o] + _hosted(o):
                    if h.Name not in {x.Name for x in part.Group}:
                        part.addObject(h)
            part.Visibility = False
            d.recompute()
            sh = Part.getShape(part)
            if sh.isNull():
                _fail("block %s has no geometry" % name)
            inst = None
            if _bool(keep, "keep"):
                inst = _insert(d, part, b0, 0.0, Vector(1, 1, 1))
        return {"id": name, "summary": "Block %s saved from %s (%s x %s), insertion point (%s, %s)%s" % (
            name, ", ".join(moved), fl(sh.BoundBox.XLength), fl(sh.BoundBox.YLength), fl(b0.x), fl(b0.y),
            "; instance %s left in place" % inst.Label if inst else "")}
    part = next((b for b in defs if b.Label == name), None)
    if part is None:
        _fail("no block %r" % name, "blocks: %s (make one with action=save)" % (", ".join(names) or "none yet"))
    if at is None:
        _fail("insert needs at: the insertion point", "e.g. at='4m,2m'")
    f = _factors(scale)
    p = units.point(at)
    with _guard(d):
        inst = _insert(d, part, p, units.angle(rotation), f)
    bb = Part.getShape(inst).BoundBox
    return {"id": inst.Label, "summary": "%s: block %s at (%s, %s), rotated %s, scale %s; %s x %s" % (
        inst.Label, name, fl(p.x), fl(p.y), rotation, scale, fl(bb.XLength), fl(bb.YLength))}


def _insert(d, part, p, ang, f):
    lk = d.addObject("App::Link", "BlockRef")
    lk.LinkedObject = part
    lk.Placement = Placement(p, Rotation(Z, ang))
    lk.ScaleVector = f
    lk.Label = "%s ref" % part.Label
    d.recompute()
    s0, s1 = Part.getShape(part), Part.getShape(lk)
    k, v0 = _size(s0)
    want = v0 * {"length": f.x, "area": f.x * f.y, "volume": f.x * f.y * f.z}[k]
    if s1.isNull() or abs(_size(s1)[1] - want) > 1e-3 * want + 1e-6:
        _fail("block instance does not match the block", "report this; undone")
    return lk


# ------------------------------------------------------------------ measure / rename / group / align

@tool("measure", "Measure without changing anything: points (2 = distance, 3 = angle at the middle one, 3+ = polygon "
      "area/perimeter) or refs (1 = length/area/perimeter/volume, 2 = gap between them)", mutates=False)
def measure(points=None, refs=None):
    if (points is None) == (refs is None):
        _fail("give points or refs", "e.g. measure points='0,0; 4m,3m' or measure refs='Living'")
    if points is not None:
        p = _points(points)
        out = {}
        if len(p) == 2:
            v = p[1] - p[0]
            out.update(distance=fl(v.Length), dx=fl(v.x), dy=fl(v.y), dz=fl(v.z))
            s = "distance %s (dx %s, dy %s%s)" % (fl(v.Length), fl(v.x), fl(v.y), ", dz %s" % fl(v.z) if abs(v.z) > EPS else "")
            return dict(out, id="measure", summary=s)
        parts = []
        if len(p) == 3:
            a, b = p[0] - p[1], p[2] - p[1]
            if a.Length < EPS or b.Length < EPS:
                _fail("the middle point repeats a neighbour", "give three different points")
            ang = math.degrees(a.getAngle(b))
            out["angle"] = "%.2f deg" % ang
            parts.append("angle %.2f deg at point 2" % ang)
        flat = [_flat(x) for x in p]
        area = abs(sum(flat[i].x * flat[i - 1].y - flat[i - 1].x * flat[i].y for i in range(len(flat)))) / 2
        per = sum((p[i] - p[i - 1]).Length for i in range(len(p)))
        out.update(area=units.fmt_area(area), perimeter=fl(per))
        parts.append("closed polygon area %s, perimeter %s" % (units.fmt_area(area), fl(per)))
        return dict(out, id="measure", summary="; ".join(parts))
    objs = _refs(refs)
    if len(objs) > 2:
        _fail("give one or two refs", "one = its sizes, two = the gap between them")
    shapes = []
    for o in objs:
        s = _shape(o)
        if s is None:
            _fail("%s has no geometry" % o.Label)
        shapes.append(s)
    if len(objs) == 2:
        dist, pairs, _ = shapes[0].distToShape(shapes[1])
        cc = (shapes[1].BoundBox.Center - shapes[0].BoundBox.Center).Length
        a, b = pairs[0]
        return {"id": objs[0].Label, "gap": fl(dist), "summary": "gap between %s and %s: %s%s (nearest points (%s, %s) and "
                "(%s, %s)); centres %s apart" % (objs[0].Label, objs[1].Label, fl(dist), " (they touch or overlap)" if
                                                   dist < 1e-6 else "", fl(a.x), fl(a.y), fl(b.x), fl(b.y), fl(cc))}
    o, s = objs[0], shapes[0]
    bb = s.BoundBox
    out = {"size": "%s x %s x %s" % (fl(bb.XLength), fl(bb.YLength), fl(bb.ZLength))}
    parts = ["size %s" % out["size"]]
    if s.Solids:
        out["volume"] = units.fmt_volume(s.Volume)
        out["surface"] = units.fmt_area(s.Area)
        parts += ["volume %s" % out["volume"], "surface %s" % out["surface"]]
        bot = [f for f in s.Faces if f.findPlane() and abs(f.normalAt(0, 0).z + 1) < 1e-6]
        if bot:
            fa = sum(f.Area for f in bot)
            out["footprint"] = units.fmt_area(fa)
            parts.append("footprint %s" % out["footprint"])
    elif s.Faces:
        out["area"] = units.fmt_area(s.Area)
        out["perimeter"] = fl(sum(w.Length for f in s.Faces for w in f.Wires))
        parts += ["area %s" % out["area"], "perimeter %s" % out["perimeter"]]
    else:
        out["length"] = fl(s.Length)
        parts.append("length %s" % out["length"])
        if s.Wires and all(w.isClosed() for w in s.Wires):
            try:
                fa = sum(Part.Face(w).Area for w in s.Wires)
                out["area"] = units.fmt_area(fa)
                parts.append("enclosed area %s" % out["area"])
            except Part.OCCError:
                pass
    return dict(out, id=o.Label, summary="%s: %s" % (o.Label, ", ".join(parts)))


@tool("rename", "Give objects new labels: refs and names in the same order (lists or comma-separated)")
def rename(refs, names):
    d = _doc()
    objs = _refs(refs)
    new = _list(names) if not isinstance(names, (list, tuple)) else [str(x).strip() for x in names]
    if len(new) != len(objs) or not all(new):
        _fail("%d object(s) but %d name(s)" % (len(objs), len(new)), "give one non-empty name per object, same order")
    if len(set(new)) != len(new):
        _fail("names repeat", "every object needs its own name")
    for o, n in zip(objs, new):
        taken = [x for x in d.getObjectsByLabel(n) if x is not o and x not in objs]
        if taken:
            _fail("%r is already used by another object" % n, "pick another name or rename that one too")
    old = [o.Label for o in objs]
    for o in objs:
        o.Label = "__rename_%s" % o.Name  # frees every old label first, so names can swap
    for o, was, n in zip(objs, old, new):
        _label(o, n, n)
        t = _owner(o)
        if t is not o and t.Label == "%s baseline" % was:
            t.Label = "%s baseline" % o.Label
    bad = [n for o, n in zip(objs, new) if o.Label != n]
    if bad:
        _fail("could not set label(s): %s" % ", ".join(bad))
    return {"id": objs[0].Label, "summary": "Renamed " + ", ".join("%s -> %s" % (a, o.Label) for a, o in zip(old, objs))}


@tool("group", "Put objects into a named folder (made if missing; parent= nests it in another folder); an object "
      "lives in one folder at a time")
def group(name, refs, parent=None):
    d = _doc()
    name = str(name or "").strip()
    if not name:
        _fail("give the folder a name", "e.g. group name='Furniture' refs='Sofa,Desk'")
    g = next((o for o in d.getObjectsByLabel(name) if o.TypeId == "App::DocumentObjectGroup"), None)
    if g is None and d.getObjectsByLabel(name):
        _fail("%r is the label of a %s, not a folder" % (name, d.getObjectsByLabel(name)[0].TypeId), "pick another folder name")
    objs = _refs(refs)
    if g is not None and g in objs:
        _fail("a folder cannot hold itself")
    pg = None
    if parent is not None:
        pg = _one(parent)
        if pg.TypeId != "App::DocumentObjectGroup":
            _fail("parent %s is not a folder" % pg.Label, "make it with group first")
        if pg in objs or (g is not None and pg is g):
            _fail("parent cannot be the folder itself or one of the refs")
    hosted = [o.Label for o in objs if Draft.getType(o) == "Window" and getattr(o, "Hosts", None)]
    with _guard(d):
        made = g is None
        if made:
            g = d.addObject("App::DocumentObjectGroup", "Group")
            g.Label = name
        for o in objs:
            if o.isDerivedFrom("App::DocumentObjectGroup") and g in _members(o):
                _fail("%s contains %s; that would loop" % (o.Label, g.Label))
            g.addObject(o)
        if pg is not None:
            pg.addObject(g)
        missing = [o.Label for o in objs if o not in g.Group]
        if missing:
            _fail("could not put %s in %s" % (", ".join(missing), g.Label), "some objects (levels, Arch parts) manage "
                  "their own containers")
    return {"id": g.Label, "summary": "%s %s now holds %d object(s): %s%s%s" % (
        "Made folder" if made else "Folder", g.Label, len(g.Group), ", ".join(o.Label for o in g.Group[:12]),
        " (in %s)" % pg.Label if pg else "", "; note: %s stay in their walls" % ", ".join(hosted) if hosted else "")}


_SIDES = {"left": ("x", 0), "right": ("x", 1), "center_x": ("x", 0.5), "bottom": ("y", 0), "top": ("y", 1),
          "center_y": ("y", 0.5), "base": ("z", 0), "center_z": ("z", 0.5)}


def _edge(bb, ax, k):
    lo, hi = getattr(bb, ax.upper() + "Min"), getattr(bb, ax.upper() + "Max")
    return lo + (hi - lo) * k


@tool("align", "Line objects up: side left|right|center_x|bottom|top|center_y|base (plan: bottom = -y) to a ref's edge, "
      "a coordinate or the selection's extreme; or distribute=x|y for equal gaps")
def align(refs, side=None, to=None, distribute=None):
    d = _doc()
    objs = _targets(refs)
    objs = _drop_hosted(objs)
    if (side is None) == (distribute is None):
        _fail("give side or distribute", "e.g. align refs='Desk,Chair' side=left, or distribute=x")
    boxes = {}
    for o in objs:
        s = _shape(o)
        if s is None:
            _fail("%s has no geometry to align" % o.Label)
        boxes[o.Name] = s.BoundBox
    moves = []
    if side is not None:
        side = str(side).strip().lower()
        if side not in _SIDES:
            _fail("unknown side %r" % side, "sides: %s" % ", ".join(_SIDES))
        ax, k = _SIDES[side]
        if to is None:
            if len(objs) < 2:
                _fail("aligning one object needs to=", "to=<object label> or a coordinate like to=2m")
            vals = [_edge(boxes[o.Name], ax, k) for o in objs]
            goal = min(vals) if k == 0 else max(vals) if k == 1 else vals[0]
            what = "the selection's %s" % side if k != 0.5 else "%s's centre" % objs[0].Label
        else:
            hit = d.getObjectsByLabel(str(to)) or ([d.getObject(str(to))] if d.getObject(str(to)) else [])
            if hit:
                s = _shape(hit[0])
                if s is None:
                    _fail("%s has no geometry" % hit[0].Label)
                goal, what = _edge(s.BoundBox, ax, k), "%s's %s" % (hit[0].Label, side)
            else:
                try:
                    goal = units.length(to)
                except units.UnitError:
                    _fail("to=%r is neither an object nor a length" % (to,), "to=<label> or to=2.5m")
                what = "%s = %s" % (ax, fl(goal))
        for o in objs:
            moves.append((o, goal - _edge(boxes[o.Name], ax, k)))
    else:
        ax = str(distribute).strip().lower()
        if ax not in ("x", "y"):
            _fail("distribute must be x or y")
        if len(objs) < 3:
            _fail("distribute needs 3 or more objects", "the first and last stay, the ones between get equal gaps")
        if to is not None:
            _fail("distribute does not take to=", "it keeps the outer objects where they are")
        objs.sort(key=lambda o: _edge(boxes[o.Name], ax, 0.5))
        lo, hi = _edge(boxes[objs[0].Name], ax, 1), _edge(boxes[objs[-1].Name], ax, 0)
        sizes = [_edge(boxes[o.Name], ax, 1) - _edge(boxes[o.Name], ax, 0) for o in objs[1:-1]]
        gap = (hi - lo - sum(sizes)) / (len(objs) - 1)
        pos = lo + gap
        for o, sz in zip(objs[1:-1], sizes):
            moves.append((o, pos - _edge(boxes[o.Name], ax, 0)))
            pos += sz + gap
        what = "equal gaps of %s along %s" % (fl(gap), ax)
        if gap < 0:
            _fail("the objects do not fit between the outer two (gap would be %s)" % fl(gap), "move the outer ones apart first")
    done, moved = set(), []
    with _guard(d):
        for o, dv in moves:
            if abs(dv) < 1e-6:
                continue
            v = Vector(dv if ax == "x" else 0, dv if ax == "y" else 0, dv if ax == "z" else 0)
            _apply(o, Placement(v, Rotation()), done, moved)
        d.recompute()
        _recut(d, objs)
    shifted = ["%s %s" % (o.Label, fl(dv)) for o, dv in moves if abs(dv) >= 1e-6]
    return {"id": objs[0].Label, "summary": "%s %s: %s" % ("Aligned to" if side is not None else "Distributed with", what,
                                                           ", ".join(shifted) if shifted else "nothing had to move")}


# ------------------------------------------------------------------ plan annotations

@tool("revision_cloud", "Revision cloud (scalloped red outline) around points 'x,y; x,y; ...' or around ref with a margin; "
      "arc = scallop size; in the Annotations group")
def revision_cloud(points=None, ref=None, arc=None, margin=None, name=None):
    d = _doc()
    if (points is None) == (ref is None):
        _fail("give points or ref", "e.g. revision_cloud ref=Kitchen, or points='0,0; 4m,0; 4m,3m; 0,3m'")
    if ref is not None:
        o = _one(ref)
        s = _shape(o)
        if s is None:
            _fail("%s has no geometry" % o.Label)
        bb = s.BoundBox
        m = units.length(margin) if margin is not None else max(bb.XLength, bb.YLength) * 0.05 + 100
        z = bb.ZMax if bb.ZLength < 1e-6 else bb.ZMin
        pts = [Vector(bb.XMin - m, bb.YMin - m, z), Vector(bb.XMax + m, bb.YMin - m, z),
               Vector(bb.XMax + m, bb.YMax + m, z), Vector(bb.XMin - m, bb.YMax + m, z)]
    else:
        pts = _points(points)
        if len(pts) > 2 and (pts[0] - pts[-1]).Length < EPS:
            pts = pts[:-1]
        if len(pts) < 3:
            _fail("a cloud needs 3 or more points", "e.g. points='0,0; 4m,0; 4m,3m; 0,3m'")
    per = sum((pts[i] - pts[i - 1]).Length for i in range(len(pts)))
    c = units.length(arc) if arc is not None else min(max(per / 40.0, _font(d) * 2), per / 8.0)
    if c <= 0 or c > per / 3:
        _fail("arc size %s does not fit a %s outline" % (fl(c), fl(per)), "arc between 0 and a third of the perimeter")
    area2 = sum(pts[i - 1].x * pts[i].y - pts[i].x * pts[i - 1].y for i in range(len(pts)))
    if abs(area2) < EPS:
        _fail("the points do not enclose an area", "give a polygon around the change")
    sgn = 1 if area2 > 0 else -1
    edges = []
    for i in range(len(pts)):
        a, b = pts[i], pts[(i + 1) % len(pts)]
        L = (b - a).Length
        if L < EPS:
            _fail("points %d and %d are the same" % (i + 1, (i + 1) % len(pts) + 1))
        n = max(1, int(round(L / c)))
        u = (b - a) * (1.0 / n)
        out = Vector(u.y, -u.x, 0).normalize() * sgn
        for k in range(n):
            p, q = a + u * k, a + u * (k + 1)
            edges.append(Part.Arc(p, (p + q) * 0.5 + out * (u.Length * 0.35), q).toShape())
    with _guard(d):
        cl = d.addObject("Part::Feature", "RevisionCloud")
        cl.Shape = Part.Wire(edges)
        _label(cl, name, "Revision cloud")
        _color(cl, (0.85, 0, 0))
        _anno(d).addObject(cl)
        d.recompute()
        if not _shape(cl).isValid():
            _fail("cloud outline is invalid", "use points that do not cross")
    return {"id": cl.Label, "summary": "%s: %d scallops of %s around %s, perimeter %s" % (
        cl.Label, len(edges), fl(c), ref or "%d points" % len(pts), fl(per))}


@tool("scale_bar", "Graphic scale bar at a point: total length, divisions (alternating filled), optional title like "
      "'1:100'; in the Annotations group")
def scale_bar(at, length="5m", divisions=5, title=None, size=None):
    d = _doc()
    p = units.point(at)
    L = units.length(length)
    n = int(divisions)
    if L <= 0:
        _fail("length must be above 0", "e.g. length=10m")
    if n < 1 or n > 20:
        _fail("divisions must be 1..20")
    fs = _font(d, size)
    h = max(L / 25.0, fs * 0.5)
    parts = []
    with _guard(d):
        g = d.addObject("App::DocumentObjectGroup", "ScaleBar")
        _label(g, None, "Scale bar")
        _anno(d).addObject(g)
        seg = L / n
        for k in range(n):
            r = Draft.make_rectangle(seg, h, Placement(p + Vector(seg * k, 0, 0), Rotation()), face=(k % 2 == 0))
            r.Label = "scale bar %d" % (k + 1)
            _color(r, (0, 0, 0), (0, 0, 0) if k % 2 == 0 else (1, 1, 1))
            parts.append(r)
        for k in sorted({0, n // 2, n} if n > 2 else {0, n}):
            parts.append(_text(d, fl(seg * k).replace(".00 m", " m"), p + Vector(seg * k, -h - fs * 1.2, 0), fs,
                               "scale bar tick"))
        if title:
            parts.append(_text(d, str(title), p + Vector(L / 2, h + fs * 0.8, 0), fs, "scale bar title"))
        for x in parts:
            g.addObject(x)
        d.recompute()
        bb = FreeCAD.BoundBox()
        for r in parts[:n]:
            bb.add(_shape(r).BoundBox)
        if abs(bb.XLength - L) > 0.01:
            _fail("scale bar is %s long, expected %s" % (fl(bb.XLength), fl(L)), "report this; undone")
    return {"id": g.Label, "summary": "%s at (%s, %s): %s in %d divisions of %s%s" % (
        g.Label, fl(p.x), fl(p.y), fl(L), n, fl(L / n), ", title %s" % title if title else "")}


def _spacings(v, what):
    if v is None:
        return []
    out = []
    for x in _list(v) if not isinstance(v, (list, tuple)) else v:
        s = str(x).strip()
        rep = 1
        if "*" in s:
            a, b = s.split("*", 1)
            try:
                rep = int(a)
                s = b
            except ValueError:
                _fail("cannot read %s spacing %r" % (what, x), "e.g. '6m,6m,4.5m' or '3*6m'")
        mm = units.length(s)
        if mm <= 0:
            _fail("%s spacings must be above 0" % what)
        out += [mm] * rep
    return out


def _letters(n):
    out = []
    for i in range(n):
        s, k = "", i
        while True:
            s = "ABCDEFGHJKLMNPQRSTUVWXYZ"[k % 24] + s  # I and O skipped, as on drawings
            k = k // 24 - 1
            if k < 0:
                break
        out.append(s)
    return out


@tool("axis_grid", "Structural grid: x spacings (lines 1,2,3 across x) and y spacings (lines A,B,C up y) from origin, "
      "e.g. x='6m,6m,4.5m' y='3*5m'; Arch axes with numbered bubbles")
def axis_grid(x=None, y=None, origin="0,0", extension="1.5m", name=None):
    d = _doc()
    import Arch
    xs, ys = _spacings(x, "x"), _spacings(y, "y")
    if not xs and not ys:
        _fail("give x and/or y spacings", "e.g. axis_grid x='6m,6m,4.5m' y='5m,5m'")
    o = units.point(origin)
    ext = units.length(extension)
    if ext < 0:
        _fail("extension must be 0 or more")
    W, H = sum(xs), sum(ys)
    made = []
    with _guard(d):
        if xs:
            ax = Arch.makeAxis(len(xs) + 1, 1000)
            ax.Distances = [0.0] + xs
            ax.Angles = [0.0] * (len(xs) + 1)
            ax.Length = H + 2 * ext
            ax.Labels = [str(i + 1) for i in range(len(xs) + 1)]
            ax.Placement = Placement(o + Vector(0, -ext, 0), Rotation())
            ax.Label = "Grid 1-%d" % (len(xs) + 1)
            made.append(ax)
        if ys:
            ay = Arch.makeAxis(len(ys) + 1, 1000)
            ay.Distances = [0.0] + ys
            ay.Angles = [0.0] * (len(ys) + 1)
            ay.Length = W + 2 * ext
            ay.Labels = _letters(len(ys) + 1)
            # an Arch axis draws lines up +y spaced along +x: turned -90 deg they run along +x, spaced up +y
            ay.Placement = Placement(o + Vector(W + ext, 0, 0), Rotation(Z, 90))
            ay.Label = "Grid A-%s" % ay.Labels[-1]
            made.append(ay)
        if FreeCAD.GuiUp:
            for a in made:
                vo = a.ViewObject
                for p, v in (("BubbleSize", max(_font(d) * 3, 300)), ("ShowLabel", False), ("NumberingStyle", "1,2,3")):
                    try:
                        if hasattr(vo, p):
                            setattr(vo, p, v)
                    except Exception:
                        pass
                if hasattr(vo, "BubblePosition"):
                    vo.BubblePosition = "Both"
        sysobj = Arch.makeAxisSystem(made)
        _label(sysobj, name, "Structural grid")
        d.recompute()
        for a in made:
            if _shape(a) is None or len(_shape(a).Edges) != len(a.Distances):
                _fail("grid %s has %d lines, expected %d" % (a.Label, len(_shape(a).Edges) if _shape(a) else 0,
                                                            len(a.Distances)))
    return {"id": sysobj.Label, "summary": "%s: %s%s, origin (%s, %s), lines run %s past the outermost" % (
        sysobj.Label, "grid 1-%d across %s" % (len(xs) + 1, fl(W)) if xs else "",
        ("; grid A-%s up %s" % (_letters(len(ys) + 1)[-1], fl(H))) if ys else "", fl(o.x), fl(o.y), fl(ext)),
        "lines": sum(len(a.Distances) for a in made)}


@tool("north_arrow", "North arrow symbol at a point; angle turns it from straight up (counter-clockwise positive, "
      "e.g. -15deg = north 15 deg east of up); size = diameter; in the Annotations group")
def north_arrow(at, angle="0", size=None):
    d = _doc()
    p = units.point(at)
    a = units.angle(angle)
    r = units.length(size) / 2 if size is not None else _font(d) * 3
    if r <= 0:
        _fail("size must be above 0", "size is the symbol's diameter, e.g. size=2m")
    rot = Rotation(Z, a)
    loc = lambda x, y: p + rot.multVec(Vector(x, y, 0))
    with _guard(d):
        g = d.addObject("App::DocumentObjectGroup", "NorthArrow")
        _label(g, None, "North arrow")
        _anno(d).addObject(g)
        c = Draft.make_circle(r, Placement(p, Rotation()), face=False)
        c.Label = "north circle"
        left = Draft.make_wire([loc(0, r * 0.95), loc(-r * 0.45, -r * 0.7), loc(0, -r * 0.35)], closed=True, face=True)
        left.Label = "north arrow fill"
        _color(left, (0, 0, 0), (0, 0, 0))
        right = Draft.make_wire([loc(0, r * 0.95), loc(0, -r * 0.35), loc(r * 0.45, -r * 0.7)], closed=True, face=False)
        right.Label = "north arrow outline"
        n = _text(d, "N", loc(0, r * 1.15), r * 0.5, "north letter")
        for x in (c, left, right, n):
            g.addObject(x)
        d.recompute()
        tip = loc(0, r * 0.95) - p
    bearing = math.degrees(math.atan2(-tip.x, tip.y))
    return {"id": g.Label, "summary": "%s at (%s, %s), %s across, north points %s" % (
        g.Label, fl(p.x), fl(p.y), fl(2 * r), "straight up" if abs(a) < 1e-9 else "%.1f deg %s of up" % (
            abs(bearing), "west" if bearing > 0 else "east"))}


# ------------------------------------------------------------------ argument docs

POINT = "'x,y' (units ok, e.g. '3m,2m' or \"10ft,4ft\")"
REFS = "object label, comma-separated labels or a JSON list; a folder means its contents"
DOCS = {
    "offset": {"ref": "line, polyline, arc, circle, rectangle, closed outline or wall (its baseline is offset)",
               "distance": "how far, above 0 (units ok, e.g. 1.2m)",
               "side": "open lines: left (default) | right | both (left/right of the drawing direction); closed "
                       "outlines: outside (default) | inside | both",
               "as_wall": "true: build a wall on the offset line (same thickness/height/align as the source wall, or "
                          "the default wall); needs straight segments",
               "name": "label for the result (default '<ref> offset'; both sides get ' 1' and ' 2')",
               "example": "offset ref=Wall distance=3m side=left as_wall=true"},
    "trim_extend": {"ref": "Draft line/polyline or wall drawn from a line (its baseline end moves)",
                    "boundary": "object to trim/extend to: line, outline, solid; a wall boundary uses its centreline",
                    "end": "start | end | auto (default: the end nearer the boundary). If the boundary crosses the "
                           "line, the part past it on that end is cut off; else the end is extended to it",
                    "example": "trim_extend ref=Wall001 boundary=Wall end=auto"},
    "corner": {"refs": "two lines/walls to join (their nearest ends), or one polyline/wall for its corners",
               "radius": "fillet radius or chamfer size (units ok); 0 with two refs = sharp corner (trim/extend both)",
               "kind": "fillet (round, default) | chamfer (cut straight); with two lines the arc/cut is a new object",
               "vertex": "one polyline only, chamfer only: point index of the corner to cut (default: every corner)",
               "example": "corner refs='Wall,Wall001' radius=0"},
    "mirror": {"refs": REFS,
               "p1": "first point of the mirror line in plan, " + POINT,
               "p2": "second point of the mirror line (the mirror is the vertical plane through p1-p2)",
               "plane": "instead of p1/p2: xz | yz | xy, through at",
               "at": "point the plane passes through (with plane), default 0,0,0",
               "copy": "true (default) keeps the original and adds a mirrored copy; false mirrors in place (solids: "
                       "the original is hidden and kept as the mirror's source)",
               "result": "walls and Draft lines are really mirrored (doors swap hinge side); other solids become "
                         "linked Part mirrors that follow the original",
               "example": "mirror refs='Wall,Door' p1='6m,0' p2='6m,10m' copy=true"},
    "rotate": {"refs": REFS, "angle": "degrees, counter-clockwise positive ('30deg', '-90', '0.5rad')",
               "center": "pivot point, default 0,0; " + POINT,
               "axis": "z (plan, default) | x | y | 'dx,dy,dz'",
               "copy": "true rotates a verified deep copy (walls with their doors/windows) and leaves the original",
               "example": "rotate refs=Desk angle=90deg center='2m,3m'"},
    "scale": {"refs": REFS, "factor": "2, 0.5, or per-axis 'sx,sy' / 'sx,sy,sz' (all above 0)",
              "center": "fixed point of the scale, default 0,0; " + POINT,
              "copy": "true scales a copy and keeps the original",
              "result": "Draft lines/rectangles/circles/texts stay editable; walls scale baseline, height and (uniform "
                        "x/y) thickness, doors/windows keep their size; other solids become plain shapes",
              "example": "scale refs='Plan outline' factor=2 center='0,0'"},
    "array_polar": {"refs": REFS, "count": "number of items in the ring including the original, 2..360",
                    "center": "centre of the ring, " + POINT, "angle": "sweep, default 360deg (full circle); "
                    "less spreads count items from the original over that angle",
                    "example": "array_polar refs=Chair count=8 center='3m,3m'"},
    "array_path": {"ref": "object to repeat", "path": "line, polyline, arc, spline or wall (its baseline)",
                   "count": "items along the path including both ends, 2..500",
                   "align": "true (default) turns each copy with the path direction",
                   "example": "array_path ref=Tree path='Driveway edge' count=12"},
    "hatch": {"ref": "closed area: rectangle, closed polyline, plan room, face, or a solid (slab: its top face)",
              "pattern": "tile (300 grid) | brick (225x75 half bond) | concrete | earth | insulation | wood | "
                         "diagonal | cross",
              "scale": "multiplies the real-size pattern: 1 = real size, 2 = twice as big",
              "angle": "turn the pattern, degrees", "name": "label (default '<ref> <pattern> hatch')",
              "example": "hatch ref=Kitchen pattern=tile scale=2 angle=45deg"},
    "dimension": {"kind": "aligned (default, true length) | horizontal | vertical | angular | radial | diameter",
                  "start": "aligned/horizontal/vertical: first point; angular: point on the first arm",
                  "end": "aligned/horizontal/vertical: second point; angular: point on the second arm "
                         "(angle runs counter-clockwise from start to end)",
                  "offset": "linear: distance of the dimension line from the measured points (positive = left of "
                            "start->end); angular: radius of the arc",
                  "center": "angular: vertex of the angle", "ref": "radial/diameter: circle, arc or round object",
                  "edge": "radial/diameter: edge number (default: first circular edge)",
                  "size": "text height (default scaled to the drawing)",
                  "example": "dimension kind=angular center='0,0' start='3m,0' end='0,3m'"},
    "leader": {"target": "point the arrow touches, " + POINT, "at": "where the note text sits",
               "text": "note text; '\\n' or a JSON list for several lines",
               "size": "text height (default scaled to the drawing)",
               "example": "leader target='2m,1m' at='4m,3m' text='Remove existing wall'"},
    "layer": {"name": "layer name (made if it does not exist), e.g. A-WALL",
              "refs": "objects to put on the layer (they leave their previous layer)",
              "color": "name (red, blue, grey...), '#rrggbb' or 'r,g,b'; colours the layer and its objects",
              "line_width": "line width in screen pixels", "visible": "false hides every object on it, true shows",
              "locked": "true: rotate/scale/mirror/align... refuse its objects and the property editor greys their "
                        "geometry; false unlocks",
              "example": "layer name=A-FURN refs='Sofa,Desk' color=blue locked=true"},
    "clone": {"refs": REFS, "offset": "where the clone goes relative to the original, 'dx,dy[,dz]'",
              "count": "number of clones in a row (each one offset further), default 1",
              "example": "clone refs=Column offset='6m,0' count=3"},
    "block": {"action": "save | insert | list",
              "name": "block name (save: new; insert: an existing block)",
              "refs": "save: objects that make the block (they move into it)",
              "base": "save: insertion point of the block, default 0,0",
              "keep": "save: true (default) leaves one instance where the objects were",
              "at": "insert: insertion point, " + POINT, "rotation": "insert: degrees, counter-clockwise",
              "scale": "insert: 1 (default), 0.5, or 'sx,sy[,sz]'",
              "example": "block action=insert name=Toilet at='2m,1m' rotation=90"},
    "measure": {"points": "'x,y; x,y' distance; three points = angle at the middle one plus polygon area; more = "
                          "polygon area and perimeter",
                "refs": "one object: length / area + perimeter / volume + footprint; two objects: the gap between them",
                "example": "measure refs='Sofa,Wall'"},
    "rename": {"refs": REFS, "names": "new labels in the same order (comma-separated or a JSON list); names can swap",
               "example": "rename refs='Wall,Wall001' names='North wall,South wall'"},
    "group": {"name": "folder label (made if missing)", "refs": REFS,
              "parent": "optional folder to put this folder in",
              "example": "group name=Furniture refs='Sofa,Desk,Chair'"},
    "align": {"refs": REFS, "side": "left | right | center_x | bottom | top | center_y | base (bottom/top = -y/+y in "
                                    "plan, base = lowest z)",
              "to": "an object label (its same side), a coordinate like 2m, or leave out: the selection's own "
                    "extreme (center: the first object's)",
              "distribute": "x | y instead of side: first and last stay, the rest get equal gaps (3+ objects)",
              "example": "align refs='Chair,Chair001,Chair002' distribute=x"},
    "revision_cloud": {"points": "outline 'x,y; x,y; ...' to cloud (3+ points)",
                       "ref": "or an object to cloud around (its plan box plus margin)",
                       "arc": "scallop size (default from the outline)", "margin": "with ref: clearance around it",
                       "name": "label (default Revision cloud)",
                       "example": "revision_cloud ref=Kitchen"},
    "scale_bar": {"at": "lower-left corner, " + POINT, "length": "total length, default 5m",
                  "divisions": "segments, 1..20 (default 5)", "title": "text above, e.g. '1:100'",
                  "size": "text height", "example": "scale_bar at='0,-2m' length=10m divisions=5 title='1:100'"},
    "axis_grid": {"x": "spacings between the numbered lines along x, e.g. '6m,6m,4.5m' or '3*6m'",
                  "y": "spacings between the lettered lines up y (letters skip I and O)",
                  "origin": "position of grid lines 1 and A, " + POINT,
                  "extension": "how far lines run past the outer grid lines, default 1.5m",
                  "name": "label of the grid system (default Structural grid)",
                  "example": "axis_grid x='3*6m' y='5m,5m' origin='0,0'"},
    "north_arrow": {"at": "centre of the symbol, " + POINT,
                    "angle": "turn from straight up, counter-clockwise positive (-15deg = north 15 deg east of up)",
                    "size": "diameter (default from the drawing)", "example": "north_arrow at='20m,15m' angle=-15deg"},
}
