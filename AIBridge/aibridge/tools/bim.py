"""BIM tools: level, wall, walls_from_rect, door, window, slab, roof, room, stairs."""
import re
import contextlib
import math

import Arch
import Draft
import FreeCAD
import Part
from FreeCAD import Vector

from .. import units
from .. import registry
from ..registry import ToolFailed, doc as _doc, obj as _obj, tool

fl = units.fmt_len


def _fail(msg, hint=None):
    raise ToolFailed(msg, hint)


@contextlib.contextmanager
def _guard(d):
    """Delete objects created inside the block when it raises (backs up the transaction undo)."""
    before = {o.Name for o in d.Objects}
    try:
        yield
    except Exception:
        for o in reversed([x for x in d.Objects if x.Name not in before]):
            try:
                d.removeObject(o.Name)
            except Exception:
                pass
        raise


def _label(o, name, default):
    name = str(name).strip() if name is not None else ""
    if name and not registry.REPLAYING[0] and [x for x in o.Document.getObjectsByLabel(name) if x is not o]:
        _fail("an object named %r already exists" % name, "pick another name (e.g. %s-2) or edit the existing one" % name)
    o.Label = name or default
    if name and o.Label != name and not [x for x in o.Document.getObjectsByLabel(name) if x is not o]:
        # the GUI keeps labels of deleted objects reserved (Window -> Window002); the name is free, so take it
        pg = FreeCAD.ParamGet("User parameter:BaseApp/Preferences/Document")
        was = pg.GetBool("DuplicateLabels", False)
        pg.SetBool("DuplicateLabels", True)
        try:
            o.Label = name
        finally:
            pg.SetBool("DuplicateLabels", was)
    return o.Label


def _points(pts):
    """List of points ('x,y', [x,y] or one 'p;p;p' string) -> Vectors in mm."""
    if isinstance(pts, str) and pts.strip().startswith("["):
        # JSON list that failed to parse because an inch mark (") ended a string early
        body = pts.strip()[1:-1] if pts.strip().endswith("]") else pts.strip()[1:]
        pts = re.split(r'"\s*,\s*"', body.strip())
        pts[0] = pts[0][1:] if pts[0].startswith('"') else pts[0]
        pts[-1] = pts[-1][:-1] if pts[-1].endswith('"') else pts[-1]
    if isinstance(pts, str):
        pts = [p for p in pts.replace("|", ";").split(";") if p.strip()]
    if not isinstance(pts, (list, tuple)) or len(pts) < 2:
        _fail("need a list of at least 2 points", "e.g. points=\"0,0; 8m,0; 12'6\\\",6m\" (separate points with ;)")
    out = []
    for p in pts:
        if isinstance(p, (int, float)):
            _fail("each point must be 'x,y' or [x,y], got a bare number", "e.g. ['0,0','5m,0']")
        out.append(units.point(p))
    return out


def _level(ref):
    """(level object, elevation mm, height mm) or (None, None, None)."""
    if ref is None:
        return None, None, None
    lv = _obj(ref)
    if getattr(lv, "IfcType", "") != "Building Storey":
        _fail("%s is not a level" % lv.Label, "create one with level(name=..., elevation=...)")
    return lv, lv.Placement.Base.z, lv.Height.Value


def _join_level(lv, o):
    if lv is not None:
        lv.Group = lv.Group + [o]


def _parent_level(o):
    for g in o.InList:
        if getattr(g, "IfcType", "") == "Building Storey" and o in g.Group:
            return g
    return None


def _area_of(pts):
    a = 0.0
    for i in range(len(pts)):
        p, q = pts[i], pts[(i + 1) % len(pts)]
        a += p.x * q.y - q.x * p.y
    return abs(a) / 2.0


# ------------------------------------------------------------------ level

@tool("level", "Create a building level (storey) at an elevation; creates Site/Building if missing")
def level(name, elevation="0m", height="3m"):
    d = _doc()
    z, h = units.length(elevation), units.length(height)
    if h <= 0:
        _fail("height must be above 0")
    if d.getObjectsByLabel(name):
        _fail("an object named %r already exists" % name, "pick another name or use the existing level")
    with _guard(d):
        site = next((o for o in d.Objects if Draft.getType(o) == "Site"), None)
        bld = next((o for o in d.Objects if getattr(o, "IfcType", "") == "Building"), None)
        made = []
        if bld is None:
            bld = Arch.makeBuilding()
            bld.Label = "Building"
            made.append("Building")
        if site is None:
            site = Arch.makeSite()
            site.Label = "Site"
            made.append("Site")
        if bld not in site.Group:
            site.Group = site.Group + [bld]
        lv = Arch.makeBuildingPart()
        lv.IfcType = "Building Storey"
        lv.Height = h
        lv.Placement.Base = Vector(0, 0, z)
        lbl = _label(lv, name, "Level")
        bld.Group = bld.Group + [lv]
        d.recompute()
        if abs(lv.Placement.Base.z - z) > 1e-6 or lv not in bld.Group:
            _fail("level was not placed correctly")
    return {"id": lbl, "summary": "Level %s at %s, %s high%s" % (
        lbl, fl(z), fl(h), (" (created " + ", ".join(made) + ")") if made else ""), "elevation": fl(z)}


# ------------------------------------------------------------------ walls

def _make_wall(pts, thickness, h, align, closed, lv, elev, name):
    d = _doc()
    t = units.length(thickness)
    if t <= 0 or h <= 0:
        _fail("thickness and height must be above 0")
    a = str(align).strip().capitalize()
    if a not in ("Left", "Center", "Right"):
        _fail("align must be left, center or right", "left = body on the left of the drawing direction (inside for a counter-clockwise outline)")
    ualign = a
    a = {"Left": "Right", "Right": "Left"}.get(a, a)  # FreeCAD names the baseline side, we name the body side
    if closed and (pts[0] - pts[-1]).Length < 1e-6:
        pts = pts[:-1]
    if elev is not None:
        pts = [Vector(p.x, p.y, elev) for p in pts]
    if len(pts) < (3 if closed else 2):
        _fail("not enough points", "a closed wall needs 3+ points")
    n = len(pts) if closed else len(pts) - 1
    segs = [(pts[i], pts[(i + 1) % len(pts)]) for i in range(n)]
    lens = [(b - a_).Length for a_, b in segs]
    if min(lens) < 1.0:
        _fail("two consecutive points coincide", "remove duplicate points")
    with _guard(d):
        wire = Draft.makeWire(pts, closed=closed, face=False)
        wl = Arch.makeWall(wire, width=t, height=h, align=a)
        lbl = _label(wl, name, "Wall")
        wire.Label = lbl + " baseline"
        _join_level(lv, wl)
        d.recompute()
        sh = wl.Shape
        corners = len(pts) if closed else len(pts) - 2
        nominal = sum(lens) * t * h
        if sh.isNull() or not sh.isValid() or not sh.Solids:
            _fail("wall shape is invalid", "check the points do not self-intersect")
        if abs(sh.Volume - nominal) > corners * t * t * h * 1.05 + 0.001 * nominal:
            _fail("wall volume %.3f m3 differs from expected %.3f m3" % (sh.Volume / 1e9, nominal / 1e9),
                  "check points and thickness")
        if abs(sh.BoundBox.ZLength - h) > 1.0:
            _fail("wall height is %s, expected %s" % (fl(sh.BoundBox.ZLength), fl(h)))
    total = sum(lens)
    cl = wl.Length.Value if hasattr(wl, "Length") else total
    # the total is the drawn line; state reports the centreline, so name both when they differ
    line = "%s total (drawn line)" % fl(total)
    if abs(cl - total) > 1.0:
        line += ", centreline %s" % fl(cl)
    if closed:
        line += ", outside %s x %s" % (fl(sh.BoundBox.XLength), fl(sh.BoundBox.YLength))
    return {"id": lbl, "summary": "Wall %d segment%s, %s, %s thick, %s high" % (
        len(segs), "" if len(segs) == 1 else "s", line, fl(t), fl(h)),
        "segments": [fl(x) for x in lens], "total": fl(total), "centreline": fl(cl), "align": ualign, "closed": bool(closed)}


@tool("wall", "Walls from a polyline (one wall object); align left/center/right, closed, level")
def wall(points, thickness=None, height=None, align="center", closed=False, level=None, name=None):
    thickness = thickness or units.default("200mm", "6in")
    pts = _points(points)
    lv, elev, lh = _level(level)
    h = units.length(height) if height is not None else (lh or units.length(units.default("3000mm", "8ft")))
    return _make_wall(pts, thickness, h, align, units.boolean(closed, "closed"), lv, elev, name)


@tool("walls_from_rect", "Closed rectangular walls; align inside/outside/center of the rectangle")
def walls_from_rect(width, depth, origin="0,0", thickness=None, height=None, align="center", level=None, name=None):
    thickness = thickness or units.default("200mm", "6in")
    o = units.point(origin)
    w, dp = units.length(width), units.length(depth)
    if w <= 0 or dp <= 0:
        _fail("width and depth must be above 0")
    a = {"inside": "left", "outside": "right"}.get(str(align).lower(), align)
    t = units.length(thickness)
    need = t * (2 if str(a).lower() == "left" else 1)
    if min(w, dp) <= need:
        _fail("rectangle %s x %s leaves no room inside %s thick walls" % (fl(w), fl(dp), fl(t)),
              "bare numbers are mm; give units, e.g. width='10m'")
    pts = [o, o + Vector(w, 0, 0), o + Vector(w, dp, 0), o + Vector(0, dp, 0)]
    lv, elev, lh = _level(level)
    h = units.length(height) if height is not None else (lh or units.length(units.default("3000mm", "8ft")))
    return _make_wall(pts, thickness, h, a, True, lv, elev, name)


# ------------------------------------------------------------------ openings

DEFAULTS = {"door": ("Simple door", "Door"), "window": ("Open 2-pane", "Window")}


def _segments(wall_obj):
    """Baseline segments (start, end) in global coordinates, in drawing order."""
    base = getattr(wall_obj, "Base", None)
    if base is None or not hasattr(base, "Shape") or base.Shape.isNull():
        _fail("%s has no baseline to measure from" % wall_obj.Label)
    out = []
    if Draft.getType(base) == "Wire" and hasattr(base, "Points"):
        pl = base.Placement
        p = [pl.multVec(v) for v in base.Points]
        sg = [(p[i], p[i + 1]) for i in range(len(p) - 1)]
        if base.Closed:
            sg.append((p[-1], p[0]))
        out = [(Vector(a), Vector(b)) for a, b in sg if (b - a).Length > 1e-6]
    else:
        for e in base.Shape.Edges:
            if e.Curve.TypeId.startswith("Part::GeomLine") and len(e.Vertexes) >= 2:
                out.append((Vector(e.Vertexes[0].Point), Vector(e.Vertexes[-1].Point)))
    if not out:
        _fail("%s has no straight baseline segment" % wall_obj.Label)
    return out


def _dir(a, b):
    v = Vector(b.x - a.x, b.y - a.y, 0)
    if v.Length < 1e-6:
        _fail("wall segment is vertical")
    v.normalize()
    return v


def _along(seg, pt):
    a, b = seg
    dd = _dir(a, b)
    return (pt.x - a.x) * dd.x + (pt.y - a.y) * dd.y


def _extent(wall_obj, p0, p1, offset, width):
    """(t0, t1, zmin, height): wall body across its thickness at the opening, t along the left normal."""
    d = _dir(p0, p1)
    nl = Vector(-d.y, d.x, 0)
    bb = wall_obj.Shape.BoundBox
    zmin, hgt = bb.ZMin, bb.ZLength
    half = 2 * max(wall_obj.Width.Value, 100.0) + 200
    c = p0 + d * (offset + width / 2.0)
    for f in (0.97, 0.03, 0.5):
        m = Vector(c.x, c.y, zmin + hgt * f)
        try:
            sec = wall_obj.Shape.common(Part.makeLine(m - nl * half, m + nl * half))
        except Exception:
            continue
        ts = [(v.Point - m).dot(nl) for v in sec.Vertexes]
        if len(ts) >= 2 and max(ts) - min(ts) > 1.0:
            return min(ts), max(ts), zmin, hgt
    w = wall_obj.Width.Value
    t0, t1 = {"Left": (-w, 0.0), "Right": (0.0, w)}.get(wall_obj.Align, (-w / 2.0, w / 2.0))
    return t0, t1, zmin, hgt


def _existing_overlap(wall_obj, p0, p1, offset, width, z0, z1, skip=None):
    """Label of an opening already in this wall that overlaps the new span, else None."""
    d = _dir(p0, p1)
    nl = Vector(-d.y, d.x, 0)
    length = (p1 - p0).Length
    band = wall_obj.Width.Value + 50.0
    for o in wall_obj.InList:
        if o is skip or Draft.getType(o) != "Window" or wall_obj not in (o.Hosts or []) or o.Shape.isNull():
            continue
        vs = [v.Point for v in o.Shape.Vertexes]
        if not vs:
            continue
        al = [(v - p0).dot(d) for v in vs]
        pp = [(v - p0).dot(nl) for v in vs]
        zs = [v.z for v in vs]
        if abs((max(pp) + min(pp)) / 2.0) > band or max(al) < 0 or min(al) > length:
            continue
        if min(al) < offset + width - 1 and max(al) > offset + 1 and min(zs) < z1 - 1 and max(zs) > z0 + 1:
            return o.Label
    return None


def overlapping_opening(win):
    """(other label, wall label, span along the wall) when win overlaps another opening in its host wall, else None."""
    if not hasattr(win, "Shape") or win.Shape.isNull():
        return None
    for wl in (getattr(win, "Hosts", None) or []):
        if Draft.getType(wl) != "Wall":
            continue
        segs = _segments(wl)
        c = win.Shape.BoundBox.Center
        p0, p1 = segs[min(range(len(segs)), key=lambda k: _plan_dist(segs[k], c))]
        dd = _dir(p0, p1)
        vs = [v.Point for v in win.Shape.Vertexes]
        al, zs = [(v - p0).dot(dd) for v in vs], [v.z for v in vs]
        hit = _existing_overlap(wl, p0, p1, min(al), max(al) - min(al), min(zs), max(zs), skip=win)
        if hit:
            return hit, wl.Label, max(al) - min(al)
    return None


def _clear_span(wl, segs, i):
    """(lo, hi) along segment i that the adjoining segments' wall bodies leave free (inner corner faces)."""
    p0, p1 = segs[i]
    L, n = (p1 - p0).Length, len(segs)
    closed = n > 2 and (segs[-1][1] - segs[0][0]).Length < 1e-3
    t0, t1 = _extent(wl, p0, p1, L / 2.0, 0.0)[:2]
    d = _dir(p0, p1)
    nl = Vector(-d.y, d.x, 0)

    def need(j, at_end):
        a, b = segs[j]
        dj = _dir(a, b)
        nj = Vector(-dj.y, dj.x, 0)
        k, c = d.dot(nj) * (-1.0 if at_end else 1.0), nl.dot(nj)
        if abs(k) < 0.05:
            return 0.0
        # the opening's corners must stay on this segment's side of the adjoining wall body
        return max(0.0, (t1 - min(t0 * c, t1 * c)) / k if k > 0 else (max(t0 * c, t1 * c) - t0) / -k)
    lo = need((i - 1) % n, False) if (i > 0 or closed) else 0.0
    hi = L - need((i + 1) % n, True) if (i < n - 1 or closed) else L
    return lo, hi


def _opening(kind, wall_ref, offset, width, height, sill, segment, at, preset, name):
    d = _doc()
    wl = _obj(wall_ref)
    if Draft.getType(wl) != "Wall":
        _fail("%s is not a wall" % wl.Label)
    w, h, s = units.length(width), units.length(height), units.length(sill)
    preset = preset or DEFAULTS[kind][0]
    known = getattr(Arch, "WindowPresets", None)
    if known and preset not in known:
        _fail("unknown preset %r" % preset, "one of: " + ", ".join(known))
    segs = _segments(wl)
    if segment is None and at is None:
        if len(segs) != 1:
            _fail("%s has %d segments" % (wl.Label, len(segs)), "pass segment=0..%d or at='x,y'" % (len(segs) - 1))
        segment = 0
    if at is not None:
        pt = units.point(at)
        if segment is None:
            segment = min(range(len(segs)), key=lambda i: _plan_dist(segs[i], pt))
    segment = int(segment)
    if segment < 0 or segment >= len(segs):
        _fail("segment %d does not exist (wall has %d)" % (segment, len(segs)), "use 0..%d" % (len(segs) - 1))
    p0, p1 = segs[segment]
    length = (p1 - p0).Length
    if offset is None and at is not None:
        far = _plan_dist(segs[segment], pt)
        if far > wl.Width.Value + 500:
            _fail("point (%s, %s) is %s from wall %s" % (fl(pt.x), fl(pt.y), fl(far), wl.Label),
                  "give at= a point on the wall line, or use segment= and offset=")
        off = _along(segs[segment], pt) - w / 2.0
    elif offset is None:
        _fail("give offset (from segment start to the opening's near edge) or at='x,y'")
    else:
        off = units.length(offset)
    if w <= 0 or h <= 0:
        _fail("width and height must be above 0")
    if s < 0:
        _fail("sill cannot be negative")
    lo, hi = _clear_span(wl, segs, segment)
    if offset is None:
        off = min(max(off, lo), max(hi - w, lo))
    if hi - lo < w - 1e-6:
        _fail("%s does not fit: segment %d has only %s clear between the adjoining walls" % (kind, segment, fl(max(hi - lo, 0))),
              "make it at most %s wide or use a longer segment" % fl(max(hi - lo, 0)))
    if off < lo - 1e-6 or off + w > hi + 1e-6:
        _fail("%s does not fit: segment %d is %s long, clear %s to %s between the corner walls; opening spans %s to %s" % (
            kind, segment, fl(length), fl(lo), fl(hi), fl(off), fl(off + w)),
              "use offset from %s to %s (max offset %s for this width)" % (fl(lo), fl(hi - w), fl(hi - w)))
    wall_h = wl.Shape.BoundBox.ZLength
    if s + h > wall_h + 1e-6:
        _fail("%s does not fit: top at %s but wall is %s high" % (kind, fl(s + h), fl(wall_h)),
              "lower the sill or make it shorter")
    zb = wl.Shape.BoundBox.ZMin
    hit = _existing_overlap(wl, p0, p1, off, w, zb + s, zb + s + h)
    if hit:
        _fail("%s overlaps %s on segment %d" % (kind, hit, segment), "choose another offset")
    with _guard(d):
        t0, t1, zmin, hgt = _extent(wl, p0, p1, off, w)
        thick = t1 - t0
        dd = _dir(p0, p1)
        nl = Vector(-dd.y, dd.x, 0)
        o = p0 + dd * off + nl * t0
        o.z = zmin + s
        ang = math.degrees(math.atan2(dd.y, dd.x))
        rot = FreeCAD.Rotation(Vector(0, 0, 1), ang).multiply(FreeCAD.Rotation(Vector(1, 0, 0), 90))
        before = wl.Shape.Volume
        fh = max(10.0, min(100.0, w / 4.0, h / 4.0))
        w2 = min(100.0, thick / 2.0)
        two = preset in ("Sash 2-pane", "Sliding 2-pane", "Sliding 4-pane")
        o2 = max(0.0, (thick - (2 * w2 if two else w2)) / 2.0)
        FreeCAD.setActiveDocument(d.Name)
        win = Arch.makeWindowPreset(preset, w, h, fh, fh, fh, thick, w2, 0, o2, placement=FreeCAD.Placement(o, rot))
        if win is None:
            _fail("could not build preset %r" % preset)
        win.Hosts = [wl]
        win.IfcType = DEFAULTS[kind][1]
        lbl = _label(win, name, DEFAULTS[kind][1])
        _join_level(_parent_level(wl), win)
        d.recompute()
        drop = before - wl.Shape.Volume
        if drop < 0.5 * w * min(h, wall_h - s) * thick:
            _fail("wall was not cut (volume dropped %.4f m3, expected about %.4f m3)" % (
                drop / 1e9, w * h * thick / 1e9), "check the offset lies on the wall segment")
        if not wl.Shape.isValid():
            _fail("wall shape became invalid after cutting")
    return {"id": lbl, "wall": wl.Label, "summary": "%s %s x %s, sill %s, on %s segment %d at %s; wall lost %s" % (
        DEFAULTS[kind][1], fl(w), fl(h), fl(s), wl.Label, segment, fl(off), units.fmt_volume(drop)),
        "segment": segment, "offset": fl(off)}


def _plan_dist(seg, pt):
    a, b = seg
    c = min(max(_along(seg, pt), 0.0), (b - a).Length)
    dd = _dir(a, b)
    return math.hypot(pt.x - a.x - dd.x * c, pt.y - a.y - dd.y * c)


@tool("door", "Door in a wall: offset from segment start (or at='x,y'), width, height, sill, preset")
def door(wall, offset=None, width=None, height=None, sill="0", segment=None, at=None,
         preset="Simple door", name=None):
    width = width or units.default("900mm", "3ft")
    height = height or units.default("2100mm", "6ft 8in")
    return _opening("door", wall, offset, width, height, sill, segment, at, preset, name)


@tool("window", "Window in a wall: offset from segment start (or at='x,y'), width, height, sill, preset")
def window(wall, offset=None, width=None, height=None, sill=None, segment=None, at=None,
           preset="Open 2-pane", name=None):
    width = width or units.default("1200mm", "3ft")
    height = height or units.default("1200mm", "4ft")
    sill = sill if sill is not None else units.default("900mm", "3ft")
    return _opening("window", wall, offset, width, height, sill, segment, at, preset, name)


# ------------------------------------------------------------------ footprints, slab, roof, room

def _ordered_pts(wire):
    for e in wire.Edges:
        if not e.Curve.TypeId.startswith("Part::GeomLine"):
            _fail("outline has curved edges", "use a straight-sided outline")
    return [Vector(v.Point) for v in wire.OrderedVertexes]


def _bottom_face(o):
    sh = o.Shape
    z0 = sh.BoundBox.ZMin
    fs = [f for f in sh.Faces if abs(f.BoundBox.ZLength) < 1e-6 and abs(f.BoundBox.ZMin - z0) < 1e-6
          and abs(f.normalAt(0, 0).z + 1) < 1e-6]
    if not fs:
        _fail("%s has no flat bottom face" % o.Label)
    return max(fs, key=lambda f: f.Area)


def _top_face(o):
    # the top face is never split by doors (a floor-level door splits the bottom face)
    sh = o.Shape
    z1 = sh.BoundBox.ZMax
    fs = [f for f in sh.Faces if abs(f.BoundBox.ZLength) < 1e-6 and abs(f.BoundBox.ZMax - z1) < 1e-6
          and abs(f.normalAt(0, 0).z - 1) < 1e-6]
    if not fs:
        return _bottom_face(o)
    return max(fs, key=lambda f: f.Area)


def _footprint(outline, ref, top=False):
    """(points, z) from an outline or an object: walls give their outer outline at the top, solids their bottom (top) face."""
    if outline is not None:
        pts = _points(outline)
        if len(pts) < 3:
            _fail("an outline needs 3+ points")
        return _ccw(pts), None
    if ref is None:
        _fail("give outline=[points] or ref=<object>")
    o = _obj(ref)
    sh = getattr(o, "Shape", None)
    if sh is None or sh.isNull():
        _fail("%s has no shape" % o.Label)
    if Draft.getType(o) == "Wall":
        f = _top_face(o)
        if not [w for w in f.Wires if not w.isSame(f.OuterWire)]:
            _fail("%s does not enclose an area" % o.Label, "walls must form a closed ring, or give outline=[points]")
        return _ccw(_ordered_pts(f.OuterWire)), sh.BoundBox.ZMax
    if sh.Solids:
        f = _top_face(o) if top else _bottom_face(o)
        return _ccw(_ordered_pts(f.OuterWire)), f.BoundBox.ZMin
    if sh.Faces:
        f = sh.Faces[0]
        return _ccw(_ordered_pts(f.OuterWire)), f.BoundBox.ZMin
    ws = [w for w in sh.Wires if w.isClosed()]
    if not ws:
        _fail("%s is not a closed outline" % o.Label)
    return _ccw(_ordered_pts(ws[0])), ws[0].BoundBox.ZMin


def _ccw(pts):
    a = sum(p.x * q.y - q.x * p.y for p, q in zip(pts, pts[1:] + pts[:1]))
    return pts if a >= 0 else pts[::-1]


def _ref_level(ref, lv, lz, lh):
    """No level given: an object made from a ref on a level joins that level and uses its height."""
    if lv is not None or ref is None:
        return lv, lz, lh
    p = _parent_level(_obj(ref))
    return (p, p.Placement.Base.z, p.Height.Value) if p is not None else (None, None, None)


def _flat(pts, z):
    return [Vector(p.x, p.y, z) for p in pts]


@tool("slab", "Floor/ceiling slab from an outline or a reference; top at the level/elevation by default")
def slab(outline=None, ref=None, thickness=None, level=None, elevation=None, name=None, top=True):
    thickness = thickness or units.default("200mm", "6in")
    d = _doc()
    t = units.length(thickness)
    top = units.boolean(top, "top")
    if t <= 0:
        _fail("thickness must be above 0")
    lv, lz, lh = _ref_level(ref if outline is None else None, *_level(level))
    pts, rz = _footprint(outline, ref)
    if elevation is not None:
        z = units.length(elevation)
    elif lz is not None:
        z = lz
    elif ref is not None and Draft.getType(_obj(ref)) == "Wall":
        z = _obj(ref).Shape.BoundBox.ZMin  # a floor under walls: top at the wall base
    else:
        z = rz if rz is not None else pts[0].z
    zb = z - t if top else z
    with _guard(d):
        wf = Draft.makeWire(_flat(pts, zb), closed=True, face=True)
        s = Arch.makeStructure(wf, height=t)
        s.IfcType = "Slab"
        lbl = _label(s, name, "Slab")
        wf.Label = lbl + " outline"
        _join_level(lv, s)
        d.recompute()
        area = _area_of(pts)
        sh = s.Shape
        if sh.isNull() or not sh.isValid() or not sh.Solids:
            _fail("slab shape is invalid", "check the outline is closed and not self-intersecting")
        if abs(sh.Volume - area * t) > 0.001 * area * t or abs(sh.BoundBox.ZLength - t) > 0.5:
            _fail("slab size is off: volume %.3f m3, expected %.3f m3" % (sh.Volume / 1e9, area * t / 1e9))
    return {"id": lbl, "summary": "Slab %.2f m2, %s thick, from %s to %s" % (area / 1e6, fl(t), fl(zb), fl(zb + t)),
            "area": "%.2f m2" % (area / 1e6)}


def _inradius(wire):
    face = Part.Face(wire)
    lo, hi = 0.0, min(face.BoundBox.XLength, face.BoundBox.YLength) / 2 + 1.0
    for _ in range(40):
        mid = (lo + hi) / 2
        try:
            ok = face.makeOffset2D(-mid, join=2).Area > 1e-6
        except Exception:
            ok = False
        lo, hi = (mid, hi) if ok else (lo, mid)
    return lo


@tool("roof", "Roof from an outline or a wall ref: style hip (default), gable (walls fill the gable ends), shed "
      "(one slope, high_side=north/south/east/west) or flat; pitch, thickness, overhang")
def roof(outline=None, ref=None, pitch="30deg", thickness=None, overhang="0", level=None, elevation=None, name=None,
         style="hip", high_side="north"):
    thickness = thickness or units.default("200mm", "8in")
    d = _doc()
    a = units.angle(pitch, ratio=True)
    t, ov = units.length(thickness), units.length(overhang)
    if not 0 < a < 90:
        _fail("pitch must be between 0 and 90 degrees")
    if t <= 0 or ov < 0:
        _fail("thickness must be above 0 and overhang cannot be negative")
    lv, lz, lh = _ref_level(ref if outline is None else None, *_level(level))
    pts, rz = _footprint(outline, ref, top=True)
    if elevation is not None:
        z = units.length(elevation)
    elif rz is not None:
        z = rz
    elif lz is not None:
        z = lz + lh
    else:
        z = pts[0].z
    style = str(style).strip().lower()
    if style not in ("hip", "gable", "shed", "flat"):
        _fail("style must be hip, gable, shed or flat")
    if style == "flat":
        return _flat_roof(d, pts, z, t, ov, lv, name)
    with _guard(d):
        wire = Draft.makeWire(_flat(pts, z), closed=True, face=False)
        d.recompute()
        run = _inradius(wire.Shape)
        if run < 1.0:
            _fail("outline is too narrow for a roof")
        r = Arch.makeRoof(wire)
        n = len(r.Angles)
        r.Angles, r.Runs, r.Thickness, r.Overhang = [a] * n, [run] * n, [t] * n, [ov] * n
        if style in ("gable", "shed"):
            if n != 4:
                _fail("%s roofs need a 4-sided outline" % style, "use style=hip, or split the house into rectangles")
            lens = [(pts[(i + 1) % 4] - pts[i]).Length for i in range(4)]
            if style == "gable":
                ends = sorted(range(4), key=lambda i: lens[i])[:2]  # gable ends on the short sides
                r.Angles = [90.0 if i in ends else a for i in range(4)]
            else:
                want = {"north": Vector(0, 1, 0), "south": Vector(0, -1, 0), "east": Vector(1, 0, 0),
                        "west": Vector(-1, 0, 0)}.get(str(high_side).lower())
                if want is None:
                    _fail("high_side must be north, south, east or west")
                c = sum(pts, Vector()) * 0.25
                # the slope starts at the low eave: the edge on the side opposite high_side
                low = min(range(4), key=lambda i: ((pts[i] + pts[(i + 1) % 4]) * 0.5 - c).dot(want))
                depth = lens[(low + 1) % 4]
                run = depth
                r.Angles = [a if i == low else 90.0 for i in range(4)]
                r.Runs = [depth if i == low else run for i in range(4)]
        lbl = _label(r, name, "Roof")
        wire.Label = lbl + " outline"
        _join_level(lv, r)
        d.recompute()
        sh = r.Shape
        if sh.isNull() or not sh.isValid() or not sh.Solids:
            _fail("roof shape is invalid", "use a simple closed outline")
        rise = run * math.tan(math.radians(a))
        topz = z + rise + t / math.cos(math.radians(a))
        if style == "hip" and abs(sh.BoundBox.ZMax - topz) > 1.0:
            _fail("roof top is %s, expected %s" % (fl(sh.BoundBox.ZMax), fl(topz)))
        topz = sh.BoundBox.ZMax
        filled = ""
        if style in ("gable", "shed") and ref is not None and outline is None and Draft.getType(_obj(ref)) == "Wall":
            # the end walls rise into the gable: walls up to the ridge, cut by the roof's underside
            w = _obj(ref)
            base = w.Shape.BoundBox.ZMin
            if "AIEaveHeight" not in w.PropertiesList:
                w.addProperty("App::PropertyFloat", "AIEaveHeight", "AI", "wall height at the eaves before it was "
                              "raised to fill the gable ends")
                w.AIEaveHeight = w.Height.Value
            w.Height = topz - base + 50.0
            w.Subtractions = list(w.Subtractions) + [r]
            d.recompute()
            if w.Shape.isNull() or not w.Shape.isValid():
                _fail("could not fill the gable ends of %s" % w.Label, "give style=hip or close them by hand")
            filled = "; %s now fills the gable ends up to the roof" % w.Label
    return {"id": lbl, "summary": "%s roof %s pitch, %s thick, ridge %s above eave, top at %s, overhang %s%s" % (
        style.capitalize(), units.fmt_angle(a), fl(t), fl(rise), fl(topz), fl(ov), filled),
        "ridge_rise": fl(rise), "top_z": fl(topz)}


def _flat_roof(d, pts, z, t, ov, lv, name):
    with _guard(d):
        face = Part.Face(Part.makePolygon(_flat(pts, z) + [_flat(pts, z)[0]]))
        if ov > 0:
            face = face.makeOffset2D(ov, join=2)
        wire = Draft.makeWire(_ordered_pts(face.OuterWire), closed=True, face=True)
        r = Arch.makeStructure(wire, height=t)
        r.IfcType = "Roof"
        lbl = _label(r, name, "Roof")
        wire.Label = lbl + " outline"
        if wire.ViewObject is not None:
            wire.ViewObject.Visibility = False
        _join_level(lv, r)
        d.recompute()
        if r.Shape.isNull() or not r.Shape.Solids:
            _fail("flat roof shape is invalid", "use a simple closed outline")
    return {"id": lbl, "summary": "Flat roof %s thick at %s, overhang %s" % (fl(t), fl(z), fl(ov)),
            "top_z": fl(z + t)}


@tool("room", "Room (Arch Space) from a polygon or a closed wall/outline reference; reports area")
def room(name, polygon=None, ref=None, level=None, height=None):
    d = _doc()
    lv, lz, lh = _ref_level(ref if polygon is None else None, *_level(level))
    h = units.length(height) if height is not None else (lh or 2500.0)
    if polygon is not None:
        pts = _ccw(_points(polygon))
        z = lz if lz is not None else pts[0].z
    elif ref is not None:
        o = _obj(ref)
        if Draft.getType(o) == "Wall":
            f = _top_face(o)
            inner = [w for w in f.Wires if not w.isSame(f.OuterWire)]
            if not inner:
                _fail("%s does not enclose an area" % o.Label, "walls must form a closed ring")
            pts = _ccw(_ordered_pts(max(inner, key=lambda w: Part.Face(w).Area)))
            z = o.Shape.BoundBox.ZMin
        else:
            pts, z = _footprint(None, ref)
    else:
        _fail("give polygon=[points] or ref=<wall or outline>")
    if len(pts) < 3:
        _fail("a room needs 3+ points")
    with _guard(d):
        wf = Draft.makeWire(_flat(pts, z), closed=True, face=True)
        ex = d.addObject("Part::Extrusion", "RoomVolume")
        ex.Base, ex.DirMode, ex.Dir, ex.LengthFwd, ex.Solid = wf, "Custom", Vector(0, 0, 1), h, True
        sp = Arch.makeSpace(ex)
        lbl = _label(sp, name, "Room")
        wf.Label, ex.Label = lbl + " outline", lbl + " volume"
        _join_level(lv, sp)
        d.recompute()
        area = _area_of(pts)
        got = float(sp.Area.getValueAs("mm^2")) if hasattr(sp.Area, "getValueAs") else float(sp.Area)
        if sp.Shape.isNull() or abs(got - area) > 0.001 * area:
            _fail("room area %.2f m2 differs from outline %.2f m2" % (got / 1e6, area / 1e6))
    return {"id": lbl, "summary": "Room %s %.2f m2, %s high" % (lbl, area / 1e6, fl(h)), "area": "%.2f m2" % (area / 1e6)}


# ------------------------------------------------------------------ stairs

def _direction(v):
    s = str(v).strip().lower()
    named = {"x": 0, "+x": 0, "y": 90, "+y": 90, "-x": 180, "-y": 270}
    if s in named:
        return math.radians(named[s])
    hint = "use +x, -x, +y, -y, an angle like '45deg', or a vector 'dx,dy'"
    try:
        if "," in s:
            p = units.point(s)
            if math.hypot(p.x, p.y) < 1e-9:
                _fail("direction vector is zero", hint)
            return math.atan2(p.y, p.x)
        return math.radians(units.angle(s))
    except units.UnitError as e:
        raise units.UnitError("cannot read direction %r (%s)" % (v, e), hint)


RISER_MAX = 250.0


def _stair_ranges():
    # same rule, shown as 4"-8" / 9"-14" in feet-inch calls
    return units.default(((100.0, 200.0), (230.0, 350.0)), ((101.6, 203.2), (228.6, 355.6)))


def stair_warnings(riser, tread, height):
    """Plain-words warnings for risers outside 100-200 mm (4-8") or treads outside 230-350 mm."""
    (r0, r1), (t0, t1) = _stair_ranges()
    out = []
    if not r0 - 2.0 <= riser <= r1 + 0.5:
        out.append("riser %s is outside %s-%s; use about %d steps" % (fl(riser), fl(r0), fl(r1), max(2, round(height / 175.0))))
    if not t0 - 0.5 <= tread <= t1 + 0.5:
        out.append("tread %s is outside %s-%s" % (fl(tread), fl(t0), fl(t1)))
    return out


@tool("stairs", "Straight stairs from a start point toward a direction (+x, -y, 45deg or 'dx,dy')")
def stairs(start, direction="+x", width="1m", height=None, steps=None, tread="280mm", level=None, name=None):
    d = _doc()
    lv, lz, lh = _level(level)
    p = units.point(start)
    if lz is not None:
        p.z = lz
    w, tr = units.length(width), units.length(tread)
    h = units.length(height) if height is not None else (lh or units.length(units.default("3000mm", "8ft")))
    n = int(steps) if steps is not None else max(2, math.ceil(h / 180.0))
    if min(w, h, tr) <= 0 or n < 2:
        _fail("width, height, tread must be above 0 and steps at least 2")
    ang = _direction(direction)
    length = (n - 1) * tr
    riser = h / n
    if riser > RISER_MAX:
        _fail("riser %s is too steep to climb (%d risers for %s)" % (fl(riser), n, fl(h)),
              "use at least %d steps (risers of %s-%s)" % (math.ceil(h / 200.0), *map(fl, _stair_ranges()[0])))
    warn = stair_warnings(riser, tr, h)
    with _guard(d):
        st = Arch.makeStairs(length=length, width=w, height=h, steps=n)
        lbl = _label(st, name, "Stairs")
        rot = FreeCAD.Rotation(Vector(0, 0, 1), math.degrees(ang))
        st.Placement = FreeCAD.Placement(p + rot.multVec(Vector(0, w / 2.0, 0)), rot)
        _join_level(lv, st)
        d.recompute()
        sh = st.Shape
        if sh.isNull() or not sh.isValid() or not sh.Solids:
            _fail("stairs shape is invalid")
        dv = Vector(math.cos(ang), math.sin(ang), 0)
        al = [(v.Point - p).dot(dv) for v in sh.Vertexes]
        if abs(max(al) - length) > 1.0 or abs(min(al)) > 1.0:
            _fail("stairs run %s, expected %s" % (fl(max(al) - min(al)), fl(length)))
        if abs(sh.BoundBox.ZMax - p.z - (h - riser)) > 1.0:
            _fail("stairs top is %s, expected %s" % (fl(sh.BoundBox.ZMax - p.z), fl(h - riser)))
    res = {"id": lbl, "summary": "Stairs %d risers of %s, run %s, %s wide, rises %s" % (
        n, fl(riser), fl(length), fl(w), fl(h)), "run": fl(length), "riser": fl(riser)}
    if warn:
        res["summary"] += "; warning: " + "; ".join(warn)
        res["warnings"] = warn
    return res


def _hosted(o):
    return [x for x in o.InList if o in (getattr(x, "Hosts", None) or [])]


def _shift(o, v):
    """Move o by v: a wall/slab moves its own baseline/outline, anything else its Placement."""
    base = getattr(o, "Base", None)
    own_base = base is not None and hasattr(base, "Placement") and [x for x in base.InList if x is not o] == []
    tgt = base if own_base else o
    pl = FreeCAD.Placement(tgt.Placement)
    pl.Base = pl.Base + v
    tgt.Placement = pl


def _frame(a, b):
    dd = _dir(a, b)
    return FreeCAD.Placement(a, FreeCAD.Rotation(Vector(0, 0, 1), math.degrees(math.atan2(dd.y, dd.x))))


def _members(g):
    out = []
    for x in getattr(g, "Group", []) or []:
        out.append(x)
        if x.isDerivedFrom("App::DocumentObjectGroup") or getattr(x, "IfcType", "") == "Building Storey":
            out += _members(x)
    return out


def _uncut(win, wall):
    """True when the wall is still solid where the opening sits (hole not cut there)."""
    try:
        sv = win.Proxy.getSubVolume(win, host=wall)   # through this wall only, as Arch cuts it
        if sv is None or sv.isNull():
            return False
        hole = win.Width.Value * win.Height.Value * max(wall.Width.Value, 1.0)
        return wall.Shape.common(sv).Volume > 0.25 * hole
    except Exception:
        return False


def _refs(refs):
    if isinstance(refs, str):
        refs = [refs]
    if not refs:
        _fail("give refs: a label or a list of labels", "e.g. refs=['Wall'] or refs='Wall'")
    out = []
    for r in refs:
        o = _obj(r)
        if o not in out:
            out.append(o)
    return out


@tool("move", "Move objects by='dx,dy[,dz]' (units ok: \"2ft,0\"); walls move with their doors/windows, levels with their members")
def move(refs, by):
    d = _doc()
    objs = _refs(refs)
    v = units.point(by)
    if v.Length == 0:
        _fail("by is zero", "e.g. by=\"2ft,0\"")
    from . import edit
    lifts = {}
    for o in objs:   # a lift part moves the whole lift, so its doors keep cutting the shaft
        lf = edit._lift_of(o, quiet=True)
        if lf is not None:
            lifts[lf.Name] = lf
    if lifts:
        if abs(v.z) > 1e-6:
            _fail("a lift cannot move up or down", "lift_edit changes its pit or overrun")
        rest = [o for o in objs if edit._lift_of(o, quiet=True) is None]
        sums = [edit.lift_edit.__wrapped__(ref=lf.Label, by="%fmm,%fmm" % (v.x, v.y))["summary"] for lf in lifts.values()]
        if rest:
            sums.append(move.__wrapped__([o.Label for o in rest], by)["summary"])
        return {"id": objs[0].Label, "summary": "via lift_edit (whole lift, doors and slab voids): " + "; ".join(sums)}
    moved, done = [], set()
    for lv in [o for o in objs if getattr(o, "IfcType", "") == "Building Storey"]:
        mem = [m for m in _members(lv) if hasattr(m, "Placement")]
        was = {m.Name: FreeCAD.Placement(m.Placement) for m in mem}
        _shift(lv, v)
        done.add(lv.Name)
        moved.append(lv.Label)
        for m in mem:
            if m.Name not in done and m.Placement.isSame(was[m.Name], 1e-7):
                _shift(m, v)  # BuildingPart only moves some children itself
            done.add(m.Name)
    for o in objs:
        if o.Name in done:
            continue
        _shift(o, v)
        done.add(o.Name)
        moved.append(o.Label)
        for h in _hosted(o):
            if h.Name not in done:
                pl = FreeCAD.Placement(h.Placement)
                pl.Base = pl.Base + v
                h.Placement = pl
                done.add(h.Name)
                moved.append(h.Label)
    d.recompute()
    # a moved door/window does not re-cut its wall by itself
    pairs = [(o, h) for o in objs if Draft.getType(o) == "Window" for h in (o.Hosts or [])]
    for o, h in pairs:
        h.touch()
    if pairs:
        d.recompute()
    bad = [o.Label for o in objs if hasattr(o, "Shape") and not o.Shape.isNull() and not o.Shape.isValid()]
    if bad:
        _fail("invalid after move: " + ", ".join(bad))
    stuck = ["%s in %s" % (o.Label, h.Label) for o, h in pairs if _uncut(o, h)]
    if stuck:
        _fail("wall was not re-cut after the move: " + ", ".join(stuck), "move the wall with its openings, or check the opening is on the wall")
    by_s = "%s, %s" % (units.fmt_len(v.x), units.fmt_len(v.y)) + (", %s" % units.fmt_len(v.z) if abs(v.z) > 1e-9 else "")
    return {"id": objs[0].Label, "summary": "moved %s by %s" % (", ".join(moved), by_s)}


@tool("reshape", "Give a wall (or outline) new baseline points, e.g. points=\"24'11\\\",24'10\\\"; 31'8\\\",24'10\\\"\"")
def reshape(ref, points):
    d = _doc()
    o = _obj(ref)
    base = getattr(o, "Base", None) if hasattr(o, "Base") else None
    tgt = base if base is not None and hasattr(base, "Points") else (o if hasattr(o, "Points") else None)
    if tgt is None:
        _fail("%s has no editable baseline" % o.Label, "works on walls made from a line/polyline")
    pts = _points(points)
    closed = bool(getattr(tgt, "Closed", False))
    if closed and len(pts) > 2 and (pts[0] - pts[-1]).Length < 1e-6:
        pts = pts[:-1]
    if closed and len(pts) < 3:
        _fail("%s is closed and needs 3+ points" % o.Label)
    n = len(pts) if closed else len(pts) - 1
    lens = [(pts[(i + 1) % len(pts)] - pts[i]).Length for i in range(n)]
    if min(lens) < 1.0:
        _fail("two consecutive points coincide", "remove duplicate points")
    hosted = _hosted(o)
    # doors/windows keep their segment index and offset along it
    keep = []
    if hosted:
        segs0 = _segments(o)
        for h in hosted:
            c = h.Shape.BoundBox.Center
            i = min(range(len(segs0)), key=lambda k: _plan_dist(segs0[k], c))
            keep.append((h, i, _frame(*segs0[i]).inverse().multiply(h.Placement), _along(segs0[i], c)))
    inv = tgt.Placement.inverse()
    old = len(tgt.Points)
    tgt.Points = [inv.multVec(p) for p in pts]
    d.recompute()
    if keep:
        segs1 = _segments(o)
        for h, i, rel, c in keep:
            w = getattr(h, "Width", None)
            half = (w.Value if w is not None else 0.0) / 2.0
            if i >= len(segs1) or c - half < -1.0 or c + half > (segs1[i][1] - segs1[i][0]).Length + 1.0:
                _fail("%s sat on segment %d, which the new points remove or make too short" % (h.Label, i),
                      "move or delete %s first, or keep that segment" % h.Label)
            h.Placement = _frame(*segs1[i]).multiply(rel)
        d.recompute()
        for h in hosted:
            h.touch()
        d.recompute()
    if hasattr(o, "Shape") and (o.Shape.isNull() or not o.Shape.isValid()):
        _fail("%s became invalid" % o.Label)
    if hosted:
        segs = _segments(o)
        tol = getattr(o, "Width", None)
        tol = (tol.Value if tol is not None else 200.0) + 1.0
        off = [h.Label for h in hosted if h.Shape.isNull()
               or min(_plan_dist(sg, h.Shape.BoundBox.Center) for sg in segs) > tol]
        if off:
            _fail("reshape would leave %s off the wall" % ", ".join(off),
                  "move or delete those openings first, or keep the segment they sit on")
    L = sum(lens)
    return {"id": o.Label, "summary": "%s now %d points (was %d), %s long%s" % (
        o.Label, len(pts), old, units.fmt_len(L), ", closed" if closed else "")}
