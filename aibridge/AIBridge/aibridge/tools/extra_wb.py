"""Tools for the extra workbenches: Curved Shapes, Curves, Defeaturing, Gridfinity, Lattice2, Manipulator-style
aligning, Reverse Engineering, ThreadProfile, OpenSCAD, Robot and Woodworking. Add-ons load lazily."""
import math
import os
import re

import FreeCAD
import Part
from FreeCAD import Vector

from .. import units
from ..registry import ToolFailed, doc as _doc, obj as _obj, tool
from .bim import _guard, _label, _points

fl = units.fmt_len
ADDON_DIR = os.path.join(FreeCAD.getUserAppDataDir(), "Mod")


def _fail(msg, hint=None):
    raise ToolFailed(msg, hint)


def _addon(module, wb, folder=None):
    """Import an add-on module or fail with an install hint."""
    import importlib
    import sys
    if folder:
        p = os.path.join(ADDON_DIR, folder)
        if os.path.isdir(p) and p not in sys.path:
            sys.path.append(p)
    try:
        return importlib.import_module(module)
    except Exception as e:
        _fail("the %s add-on could not be loaded (%s: %s)" % (wb, type(e).__name__, e),
              "install %s from the Addon Manager, then restart FreeCAD" % wb)


def _int(v, name, lo=None, hi=None):
    try:
        n = int(float(v))
    except (TypeError, ValueError):
        _fail("%s must be a whole number, got %r" % (name, v), "e.g. %s=4" % name)
    if (lo is not None and n < lo) or (hi is not None and n > hi):
        _fail("%s must be %s, got %d" % (name, "between %s and %s" % (lo, hi) if hi is not None else ">= %s" % lo, n),
              "pick a value in range")
    return n


def _choice(v, name, options):
    s = str(v).strip().lower()
    if s not in options:
        _fail("unknown %s %r" % (name, v), "use one of: %s" % ", ".join(options))
    return s


def _refs(v):
    """'A,B' or JSON list -> list of label strings."""
    if isinstance(v, (list, tuple)):
        return [str(x).strip() for x in v if str(x).strip()]
    s = str(v or "").strip()
    if s.startswith("["):
        import json
        try:
            return [str(x).strip() for x in json.loads(s)]
        except ValueError:
            pass
    return [x.strip() for x in s.split(",") if x.strip()]


def _sub(ref, kind=None):
    """'Obj', 'Obj:Face2' or 'Obj.Edge1' -> (object, subshape or None)."""
    ref = str(ref).strip()
    m = re.match(r"^(.*?)[:.]((?:Face|Edge|Vertex)\d+)$", ref)
    o = _obj(m.group(1) if m and not _exists(ref) else ref)
    sh = getattr(o, "Shape", None)
    if sh is None or sh.isNull():
        _fail("%s has no shape" % o.Label, "pick an object with geometry")
    if not (m and not _exists(ref)):
        return o, None
    name = m.group(2)
    if kind and not name.startswith(kind):
        _fail("%s is not a %s" % (name, kind.lower()), "give %s:%s1" % (o.Label, kind))
    try:
        return o, sh.getElement(name)
    except Exception:
        n = {"Face": len(sh.Faces), "Edge": len(sh.Edges), "Vertex": len(sh.Vertexes)}[re.sub(r"\d+", "", name)]
        _fail("%s has no %s" % (o.Label, name), "%s has %d of them (numbered from 1)" % (o.Label, n))


def _exists(ref):
    d = FreeCAD.ActiveDocument
    return bool(d and (d.getObjectsByLabel(ref) or d.getObject(ref)))


def _edge_of(ref, what="curve"):
    o, s = _sub(ref, "Edge")
    if s is None:
        es = o.Shape.Edges
        if not es:
            _fail("%s has no edges" % o.Label, "give a line, curve or sketch as %s" % what)
        if len(es) > 1:
            w = o.Shape.Wires
            if len(w) == 1:
                return o, w[0]
            _fail("%s has %d edges" % (o.Label, len(es)), "pick one: %s:Edge1" % o.Label)
        s = es[0]
    return o, s


def _face_of(ref):
    o, s = _sub(ref, "Face")
    if s is None:
        fs = o.Shape.Faces
        if len(fs) != 1:
            _fail("%s has %d faces" % (o.Label, len(fs)), "pick one: %s:Face1" % o.Label)
        s = fs[0]
    return o, s


def _feature(label, shape, name, default):
    d = _doc()
    o = d.addObject("Part::Feature", default.replace(" ", "_"))
    o.Shape = shape
    return o, _label(o, name, label or default)


def _hide(*objs):
    for o in objs:
        vo = getattr(o, "ViewObject", None)
        if vo is not None and o is not None:
            vo.Visibility = False


def _solid_check(o, what):
    o.Document.recompute()
    sh = getattr(o, "Shape", None)
    if "Invalid" in o.State or sh is None or sh.isNull():
        _fail("%s could not be built" % what, "check the inputs and try again with simpler values")
    return sh


def _vol(mm3):
    return units.fmt_volume(mm3) if abs(mm3) >= 1e6 or units._IMP[0] else "%.1f cm3" % (mm3 / 1000.0)


def _size(sh):
    b = sh.BoundBox
    return "%s x %s x %s" % (fl(b.XLength), fl(b.YLength), fl(b.ZLength))


def _dir(v, name="direction"):
    s = str(v).strip().lower()
    axes = {"x": Vector(1, 0, 0), "y": Vector(0, 1, 0), "z": Vector(0, 0, 1),
            "-x": Vector(-1, 0, 0), "-y": Vector(0, -1, 0), "-z": Vector(0, 0, -1)}
    if s in axes:
        return axes[s]
    try:
        p = [float(x) for x in s.split(",")]
    except ValueError:
        p = []
    if len(p) != 3 or Vector(*p).Length < 1e-9:
        _fail("cannot read %s %r" % (name, v), "use x, y, z, -x... or a vector like '1,0,0'")
    return Vector(*p).normalize()


# ------------------------------------------------------------------ Curved Shapes

@tool("curved_array", "Curved Shapes: copies of a profile along an axis, each resized to fit between hull curves "
                      "(ribs of a wing or hull); items=, axis=x|y|z, surface/solid=true to skin them")
def curved_array(profile, hull, axis="x", items=5, surface=False, solid=False, twist="0deg", distribution="linear",
                 name=None):
    CS = _addon("CurvedShapes", "Curved Shapes")
    base = _obj(profile)
    hulls = [_obj(h) for h in _refs(hull)]
    if not hulls:
        _fail("give hull curves", "hull='Top curve,Bottom curve' (curves that bound the copies)")
    for h in hulls + [base]:
        if not getattr(h, "Shape", None) or not h.Shape.Edges:
            _fail("%s has no curves" % h.Label, "profile and hull must be lines, curves or sketches")
    n = _int(items, "items", 2, 500)
    dist = _choice(distribution, "distribution", ["linear", "parabolic", "sinusoidal", "asinusoidal", "elliptic"])
    sol = units.boolean(solid, "solid")
    surf = units.boolean(surface, "surface") or sol
    d = _doc()
    with _guard(d):
        o = CS.makeCurvedArray(Base=base, Hullcurves=hulls, Axis=_dir(axis, "axis"), Items=n, Twist=units.angle(twist),
                               Surface=surf, Solid=sol, Distribution=dist)
        lbl = _label(o, name, "Curved array")
        sh = _solid_check(o, "curved array")
        if not sh.Edges:
            _fail("the curved array came out empty", "the hull curves must span the profile along the axis; check "
                  "axis= and that the curves cross the planes of the copies")
        if sol and not sh.Solids:
            _fail("the ribs could not be skinned into a solid", "try surface=true, or fewer items")
        _hide(base)
    kind = "solid" if sol else "skin" if surf else "%d ribs" % n
    return {"id": lbl, "summary": "Curved array %s: %d copies of %s between %s, %s, %s" % (
        lbl, n, base.Label, ", ".join(h.Label for h in hulls), kind, _size(sh))}


@tool("curved_segment", "Curved Shapes: in-between profiles interpolated from profile1 to profile2 (items=), "
                        "optionally guided by hull curves; surface/solid=true lofts them into a skin or solid")
def curved_segment(profile1, profile2, items=3, hull=None, surface=False, solid=False, twist="0deg", name=None):
    CS = _addon("CurvedShapes", "Curved Shapes")
    a, b = _obj(profile1), _obj(profile2)
    if a is b:
        _fail("profile1 and profile2 are the same object", "give two different profiles")
    for o in (a, b):
        if not getattr(o, "Shape", None) or not o.Shape.Edges:
            _fail("%s has no curves" % o.Label, "profiles must be lines, curves, wires or sketches")
    hulls = [_obj(h) for h in _refs(hull)] if hull else []
    n = _int(items, "items", 0, 200)
    sol = units.boolean(solid, "solid")
    surf = units.boolean(surface, "surface") or sol
    d = _doc()
    with _guard(d):
        o = CS.makeCurvedSegment(Shape1=a, Shape2=b, Hullcurves=hulls, Items=n, Surface=surf, Solid=sol,
                                 Twist=units.angle(twist))
        lbl = _label(o, name, "Curved segment")
        sh = _solid_check(o, "curved segment")
        if not sh.Edges:
            _fail("no in-between profiles came out", "the two profiles must be separate, non-coplanar curves")
        if sol and not sh.Solids:
            _fail("the profiles could not be lofted into a solid", "close both profiles, or use surface=true")
    kind = "solid, volume %s" % _vol(sh.Volume) if sol else "skin" if surf else "%d profiles" % n
    return {"id": lbl, "summary": "Curved segment %s from %s to %s: %s, %s" % (lbl, a.Label, b.Label, kind, _size(sh))}


@tool("interpolate_profile", "Curved Shapes: one new profile interpolated halfway between profile1 and profile2")
def interpolate_profile(profile1, profile2, name=None):
    CS = _addon("CurvedShapes", "Curved Shapes")
    a, b = _obj(profile1), _obj(profile2)
    if a is b:
        _fail("profile1 and profile2 are the same object", "give two different profiles")
    for o in (a, b):
        if not getattr(o, "Shape", None) or not o.Shape.Edges:
            _fail("%s has no curves" % o.Label, "profiles must be lines, curves, wires or sketches")
    d = _doc()
    with _guard(d):
        o = CS.makeInterpolatedMiddle(Shape1=a, Shape2=b)
        lbl = _label(o, name, "Middle profile")
        sh = _solid_check(o, "middle profile")
        if not sh.Edges:
            _fail("no middle profile came out", "the two profiles must be separate curves")
    c = sh.BoundBox.Center
    return {"id": lbl, "summary": "Profile %s between %s and %s, centre (%s, %s, %s), length %s" % (
        lbl, a.Label, b.Label, fl(c.x), fl(c.y), fl(c.z), fl(sh.Length))}


# ------------------------------------------------------------------ Curves

def _end_param(edge, end):
    end = str(end).strip().lower()
    if end in ("start", "first", "0"):
        return edge.FirstParameter
    if end in ("end", "last", "1"):
        return edge.LastParameter
    _fail("unknown end %r" % end, "use start or end")


@tool("blend_curve", "Curves: smooth bridging curve between the ends of two curves with chosen continuity "
                     "(G1 tangent ... G4); curve1=Obj[:EdgeN] end1=start|end, same for curve2")
def blend_curve(curve1, curve2, end1="end", end2="start", continuity="G2", name=None):
    bc = _addon("freecad.Curves.blend_curve", "Curves")
    o1, e1 = _edge_of(curve1)
    o2, e2 = _edge_of(curve2)
    e1 = e1 if e1.ShapeType == "Edge" else _wire_end_edge(e1, end1)
    e2 = e2 if e2.ShapeType == "Edge" else _wire_end_edge(e2, end2)
    g = str(continuity).strip().upper().lstrip("G")
    if g not in ("1", "2", "3", "4"):
        _fail("unknown continuity %r" % continuity, "use G1 (tangent), G2 (curvature), G3 or G4")
    g = int(g)
    p1 = bc.PointOnEdge(e1, _end_param(e1, end1), g)
    p2 = bc.PointOnEdge(e2, _end_param(e2, end2), g)
    if p1.point.distanceToPoint(p2.point) < 1e-6:
        _fail("the two ends already touch", "pick the other end (end1/end2) or other curves")
    b = bc.BlendCurve(p1, p2)
    b.auto_scale()
    b.perform()
    edge = b.shape
    if edge.isNull() or edge.Length < 1e-6:
        _fail("the blend curve could not be built", "try a lower continuity (G1)")
    d = _doc()
    with _guard(d):
        o, lbl = _feature(None, edge, name, "Blend curve")
    return {"id": lbl, "summary": "Blend curve %s G%d from %s (%s) to %s (%s), length %s" % (
        lbl, g, o1.Label, end1, o2.Label, end2, fl(edge.Length)), "length": fl(edge.Length)}


def _wire_end_edge(w, end):
    es = Part.__sortEdges__(w.Edges) if hasattr(Part, "__sortEdges__") else w.OrderedEdges
    return es[0] if str(end).lower() in ("start", "first", "0") else es[-1]


@tool("sweep_rails", "Curves: sweep one or more profiles along two rails (the profiles stretch to touch both rails); "
                     "rails='Rail1,Rail2' profiles='P1,P2'")
def sweep_rails(rails, profiles, name=None):
    SO = _addon("freecad.Curves.SweepObject", "Curves")
    rl = [_edge_of(r, "rail")[1] for r in _refs(rails)]
    if len(rl) != 2:
        _fail("need exactly 2 rails, got %d" % len(rl), "rails='Left rail,Right rail'")
    pl = [_edge_of(p, "profile")[1] for p in _refs(profiles)]
    if not pl:
        _fail("need at least one profile", "profiles='Section1' (a curve touching both rails)")
    for p in pl:
        for r in rl:
            if p.distToShape(r)[0] > 1e-2 * max(1.0, p.Length):
                _fail("a profile does not touch both rails (gap %s)" % fl(p.distToShape(r)[0]),
                      "each profile must start on one rail and end on the other")
    try:
        sh = SO.TopoSweep2Rails(rl, pl).sweep()
    except Exception as e:
        _fail("the two-rail sweep failed: %s" % e, "use profiles that meet both rails at their ends")
    if sh is None or sh.isNull() or not sh.Faces:
        _fail("the two-rail sweep made no surface", "check that profiles meet both rails")
    d = _doc()
    with _guard(d):
        o, lbl = _feature(None, sh, name, "Sweep 2 rails")
    area = sum(f.Area for f in sh.Faces)
    return {"id": lbl, "summary": "Two-rail sweep %s of %d profile(s): surface area %s, %s" % (
        lbl, len(pl), units.fmt_area(area), _size(sh))}


@tool("gordon_surface", "Curves: smooth surface through a network of crossing curves (profiles one way, guides the "
                        "other way); profiles='P1,P2,P3' guides='G1,G2'")
def gordon_surface(profiles, guides, name=None):
    gd = _addon("freecad.Curves.gordon", "Curves")
    pr = [_edge_of(p, "profile")[1] for p in _refs(profiles)]
    gu = [_edge_of(g, "guide")[1] for g in _refs(guides)]
    if len(pr) < 2 or len(gu) < 2:
        _fail("need at least 2 profiles and 2 guides (got %d and %d)" % (len(pr), len(gu)),
              "profiles run one way, guides cross them the other way, and every pair must intersect")
    pr = [e if e.ShapeType == "Edge" else Part.Edge(e.approximate()) for e in pr]
    gu = [e if e.ShapeType == "Edge" else Part.Edge(e.approximate()) for e in gu]
    for p in pr:
        for g in gu:
            if p.distToShape(g)[0] > 1e-3 * max(1.0, p.Length):
                _fail("a profile and a guide do not intersect (gap %s)" % fl(p.distToShape(g)[0]),
                      "every profile must cross every guide")
    try:
        s = gd.InterpolateCurveNetwork([e.Curve.toBSpline(e.FirstParameter, e.LastParameter) for e in pr],
                                       [e.Curve.toBSpline(e.FirstParameter, e.LastParameter) for e in gu],
                                       1e-5, 1e-10).surface()
        face = s.toShape()
    except Exception as e:
        _fail("the curve network could not be interpolated: %s" % e, "make every profile cross every guide once")
    d = _doc()
    with _guard(d):
        o, lbl = _feature(None, face, name, "Gordon surface")
    return {"id": lbl, "summary": "Gordon surface %s through %d profiles x %d guides, area %s" % (
        lbl, len(pr), len(gu), units.fmt_area(face.Area))}


@tool("pipe_shell", "Sweep one or more profiles along a path with a chosen orientation mode (frenet, corrected, "
                    "binormal = keep upright to z) and transition (transformed, right, round); solid=true closes it")
def pipe_shell(path, profiles, mode="frenet", transition="transformed", solid=True, name=None):
    _, spine = _edge_of(path, "path")
    spine = spine if spine.ShapeType == "Wire" else Part.Wire([spine])
    prof = []
    for p in _refs(profiles):
        o, s = _sub(p)
        s = s or (o.Shape.Wires[0] if o.Shape.Wires else None)
        if s is None:
            _fail("%s has no wire to sweep" % p, "profiles must be closed or open curves")
        prof.append(s if s.ShapeType == "Wire" else Part.Wire(s.Edges if hasattr(s, "Edges") else [s]))
    if not prof:
        _fail("need at least one profile", "profiles='Circle1' or 'Start profile,End profile'")
    m = _choice(mode, "mode", ["frenet", "corrected", "binormal"])
    tr = {"transformed": 0, "right": 1, "round": 2}[_choice(transition, "transition", ["transformed", "right", "round"])]
    sol = units.boolean(solid, "solid")
    if sol and not all(w.isClosed() for w in prof):
        _fail("solid=true needs closed profiles", "close the profiles or pass solid=false for a surface")
    ps = Part.BRepOffsetAPI.MakePipeShell(spine)
    if m == "frenet":
        ps.setFrenetMode(True)
    elif m == "corrected":
        ps.setFrenetMode(False)
    elif m == "binormal":
        ps.setBiNormalMode(Vector(0, 0, 1))
    ps.setTransitionMode(tr)
    for w in prof:
        ps.add(w, False, False)
    try:
        ps.build()
        if sol:
            ps.makeSolid()
        sh = ps.shape()
    except Exception as e:
        _fail("the sweep failed: %s" % e, "move the profiles onto the path, or try mode=frenet / transition=round")
    if sh.isNull() or not sh.isValid():
        _fail("the sweep made an invalid shape", "simplify the path (no kinks) or use transition=round")
    d = _doc()
    with _guard(d):
        o, lbl = _feature(None, sh, name, "Pipe shell")
    what = "solid, volume %s" % _vol(sh.Volume) if sol and sh.Solids else "surface"
    return {"id": lbl, "summary": "Pipe shell %s: %d profile(s) along %s (%s mode), %s, %s" % (
        lbl, len(prof), fl(spine.Length), m, what, _size(sh))}


@tool("discretize", "Points along a curve: count=N evenly spaced, or spacing=100mm, or deflection= for a "
                    "curvature-based set; makes a point compound you can measure or array onto")
def discretize(curve, count=None, spacing=None, deflection=None, name=None):
    o, e = _edge_of(curve)
    given = [x is not None for x in (count, spacing, deflection)]
    if sum(given) != 1:
        _fail("give exactly one of count, spacing, deflection", "e.g. count=10 or spacing=250mm")
    if count is not None:
        pts = e.discretize(Number=_int(count, "count", 2, 10000))
    elif spacing is not None:
        s = units.length(spacing)
        if s <= 0 or e.Length / s > 10000:
            _fail("spacing %s gives too many or no points on a %s curve" % (fl(s), fl(e.Length)),
                  "use a spacing above %s" % fl(e.Length / 10000))
        pts = e.discretize(Distance=s)
    else:
        dv = units.length(deflection)
        if dv <= 0:
            _fail("deflection must be above 0", "e.g. deflection=0.5mm")
        pts = e.discretize(Deflection=dv)
    d = _doc()
    with _guard(d):
        p, lbl = _feature(None, Part.Compound([Part.Vertex(v) for v in pts]), name, "%s points" % o.Label)
    return {"id": lbl, "summary": "%d points on %s (%s long)" % (len(pts), o.Label, fl(e.Length)), "count": len(pts),
            "first": [round(pts[0].x, 3), round(pts[0].y, 3), round(pts[0].z, 3)],
            "last": [round(pts[-1].x, 3), round(pts[-1].y, 3), round(pts[-1].z, 3)]}


@tool("iso_curves", "Curves: U and V iso-parametric curves drawn on a face (face='Obj:Face1' u=5 v=5), "
                    "to show or split a surface")
def iso_curves(face, u=5, v=5, name=None):
    iso = _addon("freecad.Curves.isocurves", "Curves")
    o, f = _face_of(face)
    nu, nv = _int(u, "u", 0, 200), _int(v, "v", 0, 200)
    if nu + nv == 0:
        _fail("u and v are both 0", "give u=5 v=5 (number of curves in each direction)")
    m = iso.multiIso(f, nu, nv)
    m.computeU()
    m.computeV()
    sh = m.toShape()
    if not sh.Edges:
        _fail("no iso curves came out", "pick a curved or flat face with an area")
    d = _doc()
    with _guard(d):
        p, lbl = _feature(None, sh, name, "%s iso curves" % o.Label)
    return {"id": lbl, "summary": "%d U + %d V iso curves on %s (%d edges)" % (nu, nv, face, len(sh.Edges))}


@tool("blend_surface", "Curves: smooth bridging surface between an edge of one face and an edge of another, G1..G3 "
                       "continuity (G2 = curvature continuous, the Silk-style blend); edge1='A:Edge3' face1='A:Face1'")
def blend_surface(edge1, face1, edge2, face2, continuity="G2", name=None):
    bc = _addon("freecad.Curves.blend_curve", "Curves")
    o1, e1 = _sub(edge1, "Edge")
    o2, e2 = _sub(edge2, "Edge")
    _, f1 = _face_of(face1)
    _, f2 = _face_of(face2)
    if e1 is None or e2 is None:
        _fail("edges need an element name", "edge1='Surface1:Edge3' edge2='Surface2:Edge1'")
    def own(e, f, n):
        hit = [x for x in f.Edges if x.isSame(e)]
        if not hit:
            _fail("%s is not a boundary edge of its face" % n, "pick an edge that bounds the face you name")
        return hit[0]
    e1, e2 = own(e1, f1, "edge1"), own(e2, f2, "edge2")
    g = str(continuity).strip().upper().lstrip("G")
    if g not in ("0", "1", "2", "3"):
        _fail("unknown continuity %r" % continuity, "use G0, G1, G2 or G3")
    try:
        b = bc.BlendSurface(e1, f1, e2, f2)
        b.continuity = int(g)
        b.auto_scale()
        b.perform(20)
        face = b.face
    except Exception as e:
        _fail("the blend surface failed: %s" % e, "pick facing edges that do not touch, or lower the continuity")
    d = _doc()
    with _guard(d):
        p, lbl = _feature(None, face, name, "Blend surface")
    return {"id": lbl, "summary": "Blend surface %s G%s between %s and %s, area %s" % (
        lbl, g, edge1, edge2, units.fmt_area(face.Area))}


# ------------------------------------------------------------------ Defeaturing

def _is_hole(f, rmax):
    s = f.Surface
    if not isinstance(s, (Part.Cylinder, Part.Cone)):
        return False
    r = s.Radius
    if r > rmax + 1e-6:
        return False
    u0, u1, v0, v1 = f.ParameterRange
    u, v = (u0 + u1) / 2, (v0 + v1) / 2
    c = f.valueAt(u, v)
    ax = s.Center if hasattr(s, "Center") else s.Apex
    n = f.normalAt(u, v)  # a hole face's normal points to its axis (concave)
    to_axis = (ax + s.Axis * (c - ax).dot(s.Axis)) - c
    return to_axis.Length > 1e-9 and n.dot(to_axis) > 0


def _is_fillet(f, rmax):
    s = f.Surface
    if isinstance(s, Part.Toroid):
        return s.MinorRadius <= rmax + 1e-6
    if isinstance(s, Part.Cylinder) and s.Radius <= rmax + 1e-6:
        span = f.ParameterRange[1] - f.ParameterRange[0]
        return span < math.pi * 0.75
    if isinstance(s, Part.Sphere):
        return s.Radius <= rmax + 1e-6
    return False


@tool("defeature", "Simplify a solid (e.g. an imported STEP) for analysis: remove faces=Face3,Face7, or all holes up "
                   "to holes=10mm diameter, or all fillets up to fillets=5mm radius; makes a new simplified copy")
def defeature(target, faces=None, holes=None, fillets=None, name=None):
    o = _obj(target)
    sh = getattr(o, "Shape", None)
    if sh is None or sh.isNull() or not sh.Solids:
        _fail("%s is not a solid" % o.Label, "pick a solid body or imported part")
    if faces is None and holes is None and fillets is None:
        _fail("say what to remove", "faces='Face3,Face7', holes=10mm (max diameter) or fillets=5mm (max radius)")
    pick, why = [], []
    if faces is not None:
        for n in _refs(faces):
            n = n.split(":")[-1].split(".")[-1]
            try:
                pick.append(sh.getElement(n))
            except Exception:
                _fail("%s has no %s" % (o.Label, n), "%s has faces Face1..Face%d" % (o.Label, len(sh.Faces)))
        why.append("%d named face(s)" % len(pick))
    if holes is not None:
        r = units.length(holes) / 2.0
        hs = [f for f in sh.Faces if _is_hole(f, r)]
        pick += hs
        why.append("%d hole face(s) up to %s" % (len(hs), fl(2 * r)))
    if fillets is not None:
        r = units.length(fillets)
        fs = [f for f in sh.Faces if _is_fillet(f, r)]
        pick += fs
        why.append("%d fillet face(s) up to R%s" % (len(fs), fl(r)))
    uniq = []
    for f in pick:
        if not any(f.isSame(g) for g in uniq):
            uniq.append(f)
    if not uniq:
        _fail("nothing matched to remove (%s)" % "; ".join(why), "raise the size limit or name faces directly")
    try:
        new = sh.defeaturing(uniq)
    except Exception as e:
        _fail("defeaturing failed: %s" % e, "remove fewer faces at a time; faces that carry the outer form can't go")
    if new.isNull() or not new.isValid() or not new.Solids or len(new.Faces) >= len(sh.Faces):
        _fail("defeaturing did not give a valid smaller solid", "remove fewer faces at a time, or name them directly")
    d = _doc()
    with _guard(d):
        p, lbl = _feature(None, new, name, "%s simplified" % o.Label)
        _hide(o)
    return {"id": lbl, "summary": "%s: removed %d faces from %s (%s); %d -> %d faces, volume %s -> %s" % (
        lbl, len(uniq), o.Label, ", ".join(why), len(sh.Faces), len(new.Faces), _vol(sh.Volume),
        _vol(new.Volume)), "faces_before": len(sh.Faces), "faces_after": len(new.Faces)}


# ------------------------------------------------------------------ Gridfinity

def _gridfinity(cls_name, x, y, name, default, at=None, **props):
    feats = _addon("freecad.gridfinity_workbench.features", "Gridfinity")
    nx, ny = _int(x, "x", 1, 30), _int(y, "y", 1, 30)
    d = _doc()
    with _guard(d):
        o = d.addObject("Part::FeaturePython", default.replace(" ", ""))
        getattr(feats, cls_name)(o)
        o.xGridUnits, o.yGridUnits = nx, ny
        for k, v in props.items():
            if v is not None:
                setattr(o, k, v)
        if at is not None:
            o.Placement.Base = units.point(at)
        if FreeCAD.GuiUp:
            try:
                from freecad.gridfinity_workbench import commands
                commands.ViewProviderGridfinity(o.ViewObject, str(getattr(commands, "ICONDIR", "")))
            except Exception:
                pass
        lbl = _label(o, name, default)
        sh = _solid_check(o, default)
        if not sh.Solids:
            _fail("the %s came out without a solid" % default, "use smaller options (fewer dividers, no scoop)")
    return o, lbl, sh


@tool("gridfinity_bin", "Gridfinity storage bin by grid size and height: x=2 y=1 units (42 mm), height=6 units "
                        "(7 mm); style=storage|blank|parts|eco, dividers, magnets, label shelf, scoop")
def gridfinity_bin(x=1, y=1, height=6, style="storage", x_dividers=0, y_dividers=0, magnets=False, label_shelf=False,
                   scoop=False, stacking_lip=True, at=None, name=None):
    st = _choice(style, "style", ["storage", "blank", "parts", "eco"])
    cls = {"storage": "SimpleStorageBin", "blank": "BinBlank", "parts": "PartsBin", "eco": "EcoBin"}[st]
    h = _int(height, "height", 1, 50)
    xd, yd = _int(x_dividers, "x_dividers", 0, 20), _int(y_dividers, "y_dividers", 0, 20)
    props = {"HeightUnits": h, "MagnetHoles": units.boolean(magnets, "magnets"),
             "StackingLip": units.boolean(stacking_lip, "stacking_lip")}
    if st in ("storage", "parts", "eco"):
        props.update(xDividers=xd, yDividers=yd)
    elif xd or yd:
        _fail("a blank bin has no compartments", "use style=storage for dividers")
    if st in ("storage", "parts"):
        props.update(LabelShelfStyle="Standard" if units.boolean(label_shelf, "label_shelf") else "Off",
                     Scoop=units.boolean(scoop, "scoop"))
    elif units.boolean(label_shelf, "label_shelf") or units.boolean(scoop, "scoop"):
        _fail("label shelf and scoop need style=storage or parts", "use style=storage")
    o, lbl, sh = _gridfinity(cls, x, y, name, "Gridfinity bin", at, **props)
    extras = [s for s, on in (("%d x-dividers" % xd, xd), ("%d y-dividers" % yd, yd), ("magnet holes", props["MagnetHoles"]),
              ("label shelf", props.get("LabelShelfStyle") == "Standard"), ("scoop", props.get("Scoop"))) if on]
    return {"id": lbl, "summary": "Gridfinity %s bin %s: %dx%d grid, %d units high, %s%s" % (
        st, lbl, o.xGridUnits, o.yGridUnits, h, _size(sh), (", " + ", ".join(extras)) if extras else "")}


@tool("gridfinity_baseplate", "Gridfinity baseplate x by y grid units (42 mm each); style=simple|magnet|screw")
def gridfinity_baseplate(x=3, y=3, style="simple", at=None, name=None):
    st = _choice(style, "style", ["simple", "magnet", "screw"])
    cls = {"simple": "Baseplate", "magnet": "MagnetBaseplate", "screw": "ScrewTogetherBaseplate"}[st]
    o, lbl, sh = _gridfinity(cls, x, y, name, "Gridfinity baseplate", at)
    return {"id": lbl, "summary": "Gridfinity %s baseplate %s: %dx%d grid, %s" % (
        st, lbl, o.xGridUnits, o.yGridUnits, _size(sh))}


# ------------------------------------------------------------------ Lattice2

def _lattice(module, cls, label):
    m = _addon(module, "Lattice2")
    d = _doc()
    if FreeCAD.GuiUp:
        import lattice2BaseFeature as B
        vp = getattr(m, "ViewProvider" + cls, None)
        o = B.makeLatticeFeature(label, getattr(m, cls), vp, no_body=True)
    else:
        o = d.addObject("Part::FeaturePython", label)
        getattr(m, cls)(o)
    return o


def _stations(plms, label):
    vs = []
    for p in plms:
        v = Part.Vertex(Vector())
        v.Placement = p
        vs.append(v)
    st = _doc().addObject("Part::Feature", "Stations")
    st.Shape = Part.Compound(vs)
    st.Label = label
    _hide(st)
    return st


def _path_plms(edge, count, spacing, align):
    w = edge if edge.ShapeType == "Wire" else Part.Wire([edge])
    if spacing is not None:
        s = units.length(spacing)
        if s <= 0 or w.Length / s > 2000:
            _fail("spacing %s does not fit a %s path" % (fl(s), fl(w.Length)), "use a larger spacing")
        pts = w.discretize(Distance=s)
    else:
        pts = w.discretize(Number=_int(count, "count", 2, 2000))
    out = []
    for p in pts:
        rot = FreeCAD.Rotation()
        if align:
            e = min(w.Edges, key=lambda x: x.distToShape(Part.Vertex(p))[0])
            t = e.tangentAt(e.Curve.parameter(p))
            if e.Orientation == "Reversed":
                t = -t
            rot = FreeCAD.Rotation(Vector(1, 0, 0), t)
        out.append(FreeCAD.Placement(p, rot))
    return out


def _sheet_plms(sheet, start_cell):
    sh = _obj(sheet)
    if not sh.isDerivedFrom("Spreadsheet::Sheet"):
        _fail("%s is not a spreadsheet" % sh.Label, "give the label of a Spreadsheet with x, y, z[, angle] columns")
    m = re.match(r"^([A-Z]+)(\d+)$", str(start_cell).strip().upper())
    if not m:
        _fail("cannot read start_cell %r" % start_cell, "e.g. start_cell=A2 (first x value)")
    col0, row = m.group(1), int(m.group(2))

    def colname(i):
        n, out = sum((ord(c) - 64) * 26 ** k for k, c in enumerate(reversed(col0))) + i, ""
        while n:
            n, r = divmod(n - 1, 26)
            out = chr(65 + r) + out
        return out

    def val(cell, is_angle=False):
        try:
            v = sh.get(cell)
        except Exception:
            return None
        if hasattr(v, "Value"):
            v = v.Value
        if isinstance(v, str):
            return units.angle(v) if is_angle else units.length(v)
        return float(v)

    out = []
    while len(out) < 2000:
        x = val(colname(0) + str(row))
        if x is None:
            break
        y, z = val(colname(1) + str(row)) or 0.0, val(colname(2) + str(row)) or 0.0
        a = val(colname(3) + str(row), True) or 0.0
        out.append(FreeCAD.Placement(Vector(x, y, z), FreeCAD.Rotation(Vector(0, 0, 1), a)))
        row += 1
    if not out:
        _fail("no rows found in %s from %s" % (sh.Label, start_cell), "put x, y, z (and angle) in columns from %s down" % start_cell)
    return out


@tool("lattice_array", "Lattice2 placement array of an object: kind=linear (count, spacing, direction), polar "
                       "(count, angle, center, axis), path (along a curve, count or spacing) or table (x,y,z,angle rows "
                       "of a spreadsheet); copies follow the original")
def lattice_array(object, kind="linear", count=4, spacing=None, direction="x", center="0,0,0", axis="z", angle="360deg",
                  path=None, sheet=None, start_cell="A2", align=True, reference="first", name=None):
    _addon("lattice2PopulateCopies", "Lattice2")
    src = _obj(object)
    if getattr(src, "Shape", None) is None or src.Shape.isNull():
        _fail("%s has no shape to copy" % src.Label, "pick a solid or shape")
    k = _choice(kind, "kind", ["linear", "polar", "path", "table"])
    ref = _choice(reference, "reference", ["first", "origin"])
    d = _doc()
    with _guard(d):
        if k == "linear":
            n = _int(count, "count", 2, 2000)
            step = units.length(spacing if spacing is not None else "100mm")
            if abs(step) < 1e-6:
                _fail("spacing is 0", "give spacing=500mm")
            a = _lattice("lattice2LinearArray", "LinearArray", "LinearArray")
            a.Dir, a.Point = _dir(direction), Vector()
            a.GeneratorMode, a.SpanStart, a.EndInclusive = "StepN", 0.0, True
            a.Step, a.Count = step, n
            what = "in a row %s apart along %s" % (fl(step), direction)
        elif k == "polar":
            n = _int(count, "count", 2, 2000)
            span = units.angle(angle)
            if abs(span) < 1e-6 or abs(span) > 360:
                _fail("angle must be in 0..360 degrees", "angle=360deg for a full circle, 90deg for a quarter")
            a = _lattice("lattice2PolarArray2", "PolarArray", "PolarArray")
            a.Radius = 0
            a.GeneratorMode, a.SpanStart, a.SpanEnd, a.Count = "SpanN", 0.0, span, n
            a.EndInclusive = abs(abs(span) - 360) > 1e-6
            a.Placement = FreeCAD.Placement(units.point(center), FreeCAD.Rotation(Vector(0, 0, 1), _dir(axis, "axis")))
            what = "around %s over %g deg" % (center, span)
        else:
            if k == "path":
                if path is None:
                    _fail("kind=path needs path=", "path='Rail' (a line, arc, wire or sketch)")
                po, e = _edge_of(path, "path")
                plms = _path_plms(e, count if spacing is None else None, spacing, units.boolean(align, "align"))
                what = "along %s (%s)" % (po.Label, fl(e.Length))
            else:
                if sheet is None:
                    _fail("kind=table needs sheet=", "sheet='Positions' (a Spreadsheet with x, y, z[, angle] rows)")
                plms = _sheet_plms(sheet, start_cell)
                what = "at the %s rows" % sheet
            st = _stations(plms, "%s stations" % src.Label)
            a = _lattice("lattice2ArrayFromShape", "LatticeArrayFromShape", "ArrayFromShape")
            a.ShapeLink, a.TranslateMode, a.OrientMode = st, "child", "child"
        p = _lattice("lattice2PopulateCopies", "LatticePopulateCopies", "LatticeArray")
        p.Object, p.PlacementsTo = src, a
        p.Referencing = "First item" if ref == "first" else "Origin"
        lbl = _label(p, name, "%s array" % src.Label)
        _hide(a)
        sh = _solid_check(p, "lattice array")
        if not sh.childShapes():
            _fail("the lattice array came out empty", "check count/spacing and the path or sheet")
        _hide(src)
    return {"id": lbl, "summary": "Lattice array %s: %d copies of %s %s, %s overall" % (
        lbl, len(sh.childShapes()), src.Label, what, _size(sh)),
            "count": len(sh.childShapes()), "placements": a.Label}


# ------------------------------------------------------------------ aligning (Manipulator-style)

def _movable(o):
    """The object whose Placement moves o: its PartDesign Body when it is a feature."""
    body = getattr(o, "_Body", None) or (o.getParentGeoFeatureGroup() if hasattr(o, "getParentGeoFeatureGroup") else None)
    tgt = body if body is not None and body.isDerivedFrom("PartDesign::Body") else o
    if getattr(tgt, "MapMode", "Deactivated") != "Deactivated":
        _fail("%s is attached (MapMode %s), so its placement is driven" % (tgt.Label, tgt.MapMode),
              "set its attachment MapMode to Deactivated first, or align the object it is attached to")
    if not hasattr(tgt, "Placement"):
        _fail("%s cannot be moved" % o.Label, "pick a solid or body")
    return tgt


def _plane(face, what):
    s = face.Surface
    if not isinstance(s, Part.Plane):
        _fail("%s is not flat" % what, "pick a planar face")
    u0, u1, v0, v1 = face.ParameterRange
    n = face.normalAt((u0 + u1) / 2, (v0 + v1) / 2)
    return face.CenterOfMass, n


@tool("align_face", "Move an object so its face mates a target face (faces touch, pointing at each other), or lies "
                    "flush beside it (mode=flush); offset= leaves a gap; center= puts the face centres on one line")
def align_face(face, target, mode="mate", offset="0mm", center=None):
    mo, mf = _sub(face, "Face")
    to, tf = _sub(target, "Face")
    if mf is None or tf is None:
        _fail("give faces as Object:FaceN", "face='Shelf:Face5' target='Side:Face2'")
    if mo is to:
        _fail("face and target are on the same object", "pick a face of another object as target")
    md = _choice(mode, "mode", ["mate", "flush"])
    pm, nm = _plane(mf, "face")
    pt, nt = _plane(tf, "target")
    goal = -nt if md == "mate" else nt
    mov = _movable(mo)
    rot = FreeCAD.Rotation(nm, goal)
    pm2 = rot.multVec(pm)
    ctr = (md == "mate") if center is None else units.boolean(center, "center")
    dest = (pt if ctr else pm2 - nt * (pm2 - pt).dot(nt)) + nt * units.length(offset)
    move = FreeCAD.Placement(dest - pm2, FreeCAD.Rotation()).multiply(FreeCAD.Placement(Vector(), rot))
    old = mov.Placement
    mov.Placement = move.multiply(old)
    mov.Document.recompute()
    _, nf = _sub(face, "Face")
    gap = (nf.CenterOfMass - pt).dot(nt)
    turned = math.degrees(rot.Angle)
    return {"id": mov.Label, "summary": "%s moved: %s now %s %s (gap %s), turned %.1f deg, moved %s" % (
        mov.Label, face, "faces" if md == "mate" else "is flush with", target, fl(gap), turned,
        fl((mov.Placement.Base - old.Base).Length)), "gap": round(gap, 4)}


@tool("place_by_measure", "Move an object so its distance to a target is exactly distance= (closest-point gap, or "
                          "along=x|y|z); refs can be whole objects or Object:Face2 / Edge1 / Vertex3")
def place_by_measure(object, target, distance, along=None):
    mo, ms = _sub(object)
    to, ts = _sub(target)
    if mo is to:
        _fail("object and target are the same object", "measure against another object")
    want = units.length(distance)
    if want < 0:
        _fail("distance must be 0 or more", "e.g. distance=50mm")
    mov = _movable(mo)
    a = ms or mo.Shape
    b = ts or to.Shape
    if along is None:
        dist, pairs, _ = a.distToShape(b)
        if dist < 1e-6:
            _fail("the two already touch or overlap, so there is no direction to move in",
                  "give along=x|y|z to set the gap along an axis")
        v = (pairs[0][0] - pairs[0][1]).normalize()
        shift = v * (want - dist)
    else:
        ax = _choice(along, "along", ["x", "y", "z"])
        i = "xyz".index(ax)
        ab, bb = a.BoundBox, b.BoundBox
        amin, amax = (ab.XMin, ab.YMin, ab.ZMin)[i], (ab.XMax, ab.YMax, ab.ZMax)[i]
        bmin, bmax = (bb.XMin, bb.YMin, bb.ZMin)[i], (bb.XMax, bb.YMax, bb.ZMax)[i]
        sign = 1 if (amin + amax) >= (bmin + bmax) else -1
        gap = amin - bmax if sign > 0 else bmin - amax
        shift = Vector(*[(want - gap) * sign if j == i else 0 for j in range(3)])
    old = mov.Placement
    mov.Placement = FreeCAD.Placement(old.Base + shift, old.Rotation)
    mov.Document.recompute()
    a2 = (_sub(object)[1] or mo.Shape)
    got = a2.distToShape(b)[0] if along is None else want
    return {"id": mov.Label, "summary": "%s moved %s; distance to %s is now %s%s" % (
        mov.Label, fl(shift.Length), target, fl(got), " along %s" % along if along else ""), "distance": round(got, 4)}


# ------------------------------------------------------------------ Reverse Engineering

def _cloud(src):
    """Points from a Points/Mesh/Part object or a 'x,y,z; ...' list -> list of Vectors."""
    if isinstance(src, (list, tuple)) or (isinstance(src, str) and ";" in src):
        return _points(src)
    o = _obj(src)
    if hasattr(o, "Points") and hasattr(o.Points, "Points"):
        return [Vector(p) for p in o.Points.Points]
    if hasattr(o, "Mesh"):
        return [Vector(p.x, p.y, p.z) for p in o.Mesh.Points]
    sh = getattr(o, "Shape", None)
    if sh is not None and not sh.isNull():
        if sh.Faces:
            return [Vector(p) for p in sh.tessellate(0.5)[0]]
        return [v.Point for v in sh.Vertexes]
    _fail("%s has no points" % o.Label, "give a point cloud, mesh, shape or points='x,y,z; ...'")


@tool("fit_surface", "Reverse Engineering: best-fit a plane, sphere, cylinder or B-spline surface to a point cloud, "
                     "mesh or point list; reports the size and the RMS / max deviation")
def fit_surface(points, kind="plane", name=None):
    import numpy as np
    k = _choice(kind, "kind", ["plane", "sphere", "cylinder", "bspline"])
    pts = _cloud(points)
    need = {"plane": 3, "sphere": 4, "cylinder": 6, "bspline": 16}[k]
    if len(pts) < need:
        _fail("%d points is too few for a %s (need %d+)" % (len(pts), k, need), "give more points")
    P = np.array([[p.x, p.y, p.z] for p in pts])
    c0 = P.mean(axis=0)
    if k == "plane":
        _, _, vt = np.linalg.svd(P - c0)
        n = vt[2]
        res = (P - c0) @ n
        uv = np.c_[(P - c0) @ vt[0], (P - c0) @ vt[1]]
        lo, hi = uv.min(axis=0), uv.max(axis=0)
        corners = [Vector(*(c0 + a * vt[0] + b * vt[1])) for a, b in ((lo[0], lo[1]), (hi[0], lo[1]), (hi[0], hi[1]), (lo[0], hi[1]))]
        sh = Part.Face(Part.makePolygon(corners + [corners[0]]))
        info = "normal (%.3f, %.3f, %.3f) through (%s, %s, %s), %s x %s" % (
            n[0], n[1], n[2], fl(c0[0]), fl(c0[1]), fl(c0[2]), fl(hi[0] - lo[0]), fl(hi[1] - lo[1]))
        extra = {"normal": [round(float(x), 5) for x in n]}
    elif k == "sphere":
        A = np.c_[2 * P, np.ones(len(P))]
        sol = np.linalg.lstsq(A, (P ** 2).sum(axis=1), rcond=None)[0]
        c, r = sol[:3], math.sqrt(max(sol[3] + (sol[:3] ** 2).sum(), 0))
        if r <= 1e-6:
            _fail("no sphere fits these points", "the points look flat; try kind=plane")
        res = np.linalg.norm(P - c, axis=1) - r
        sh = Part.makeSphere(r, Vector(*c))
        info = "radius %s at (%s, %s, %s)" % (fl(r), fl(c[0]), fl(c[1]), fl(c[2]))
        extra = {"radius": round(r, 4), "center": [round(float(x), 4) for x in c]}
    elif k == "cylinder":
        from scipy.optimize import least_squares
        _, _, vt = np.linalg.svd(P - c0)

        def resid(x):
            a = np.array([math.sin(x[0]) * math.cos(x[1]), math.sin(x[0]) * math.sin(x[1]), math.cos(x[0])])
            q = P - (c0 + x[2:5])
            return np.linalg.norm(q - np.outer(q @ a, a), axis=1) - x[5]
        best = None
        for ax in vt:
            th, ph = math.acos(max(-1, min(1, ax[2]))), math.atan2(ax[1], ax[0])
            q = P - c0
            r0 = float(np.linalg.norm(q - np.outer(q @ ax, ax), axis=1).mean())
            f = least_squares(resid, [th, ph, 0, 0, 0, r0])
            if best is None or f.cost < best.cost:
                best = f
        x = best.x
        a = np.array([math.sin(x[0]) * math.cos(x[1]), math.sin(x[0]) * math.sin(x[1]), math.cos(x[0])])
        p0, r = c0 + x[2:5], abs(x[5])
        t = (P - p0) @ a
        base = p0 + a * t.min()
        h = float(t.max() - t.min())
        if r <= 1e-6 or h <= 1e-6:
            _fail("no cylinder fits these points", "give points spread around and along a cylinder")
        res = resid(x)
        sh = Part.makeCylinder(r, h, Vector(*base), Vector(*a))
        info = "radius %s, length %s, axis (%.3f, %.3f, %.3f)" % (fl(r), fl(h), a[0], a[1], a[2])
        extra = {"radius": round(r, 4), "axis": [round(float(v), 5) for v in a]}
    else:
        import ReverseEngineering as RE
        try:
            srf = RE.approxSurface([tuple(p) for p in pts], UDegree=3, VDegree=3, NbUPoles=6, NbVPoles=6)
        except Exception as e:
            _fail("B-spline fit failed: %s" % e, "the points must form one sheet that is not folded over")
        sh = srf.toShape()
        res = np.array([sh.distToShape(Part.Vertex(p))[0] for p in pts[:: max(1, len(pts) // 400)]])
        info = "6x6 poles, area %s" % units.fmt_area(sh.Area)
        extra = {}
    rms, mx = float(np.sqrt((res ** 2).mean())), float(np.abs(res).max())
    d = _doc()
    with _guard(d):
        o, lbl = _feature(None, sh, name, "Fitted %s" % k)
    out = {"id": lbl, "summary": "Fitted %s %s to %d points: %s; RMS deviation %s, max %s" % (
        k, lbl, len(pts), info, fl(rms), fl(mx)), "rms": round(rms, 4), "max_dev": round(mx, 4)}
    out.update(extra)
    return out


# ------------------------------------------------------------------ ThreadProfile

def _thread_spec(size, presets):
    """'M6', 'M8x1', '1/4-20 UNC', '#10-24' -> preset name, or (major mm, pitch mm) for a custom V thread."""
    s = re.sub(r"\s+", " ", str(size).strip())
    m = re.match(r"^[mM]\s*(\d+(?:\.\d+)?)(?:\s*[xX]\s*(\d+(?:\.\d+)?))?$", s)
    if m:
        dia, pitch = float(m.group(1)), m.group(2) and float(m.group(2))
        hits = [n for n in presets if re.match(r"^M%s x " % re.escape("%g" % dia), n)]
        if pitch:
            hits = [n for n in hits if re.match(r"^M%g x %g " % (dia, pitch), n)]
        else:
            hits = [n for n in hits if n.endswith("Coarse")] or hits
        if hits:
            return hits[0]
        if pitch:
            return dia, pitch
        _fail("no metric preset for %s" % s, "give the pitch too, e.g. size=M%gx1.5" % dia)
    m = re.match(r"^(#\d+|\d+(?:/\d+)?|\d+ \d+/\d+)(?: ?in)?\s*-\s*(\d+)\s*(UNC|UNF|UNS)?$", s, re.I)
    if m:
        sz, tpi, fam = m.group(1), m.group(2), (m.group(3) or "").upper()
        head = "%s - %s " % (sz if sz.startswith("#") else sz + " in", tpi)
        hits = [n for n in presets if n.startswith(head) and (not fam or n.endswith(fam))]
        if hits:
            return hits[0]
        _fail("no UTS preset %s" % s, "examples: 1/4-20 UNC, 3/8-24 UNF, #10-24; or metric M6, M8x1")
    _fail("cannot read thread size %r" % size, "use M6, M8x1, 1/4-20 UNC or #10-24")


def _cyl_face(f):
    s = f.Surface
    if not isinstance(s, Part.Cylinder):
        _fail("that face is not cylindrical", "pick the round face of a rod or a hole")
    u0, u1, v0, v1 = f.ParameterRange
    u, v = (u0 + u1) / 2, (v0 + v1) / 2
    p, n = f.valueAt(u, v), f.normalAt(u, v)
    a = s.Axis
    foot = s.Center + a * (p - s.Center).dot(a)
    internal = n.dot(foot - p) > 0
    ts = [(q.Point - s.Center).dot(a) for q in f.Vertexes] or [v0, v1]
    return s.Radius, a, s.Center, min(ts), max(ts), internal


@tool("thread", "ThreadProfile: real modelled screw thread, metric or UNC/UNF; on='Rod:Face1' threads a rod "
                "(external) or a hole (internal) found from the face; without on= makes a threaded rod at at=")
def thread(size="M6", on=None, length=None, at="0,0,0", axis="z", name=None):
    T = _addon("ThreadProfileCmd", "ThreadProfile")
    d = _doc()
    host = None
    if on is not None:
        host, f = _face_of(on)
        r, ax, c, t0, t1, internal = _cyl_face(f)
        start = c + ax * t0
        full = t1 - t0
    else:
        internal, ax, start, full = False, _dir(axis, "axis"), units.point(at), None
    ln = units.length(length) if length is not None else full
    if ln is None or ln <= 0:
        _fail("give the thread length", "length=20mm")
    if full is not None and ln > full + 1e-6:
        _fail("length %s is longer than the %s face" % (fl(ln), fl(full)), "use length up to %s" % fl(full))
    with _guard(d):
        prof = T.ThreadProfileCreateObjectCommandClass().makeThreadProfile(name="ThreadProfile")
        spec = _thread_spec(size, list(prof.preset_names))
        prof.InternalOrExternal = "Internal" if internal else "External"
        if isinstance(spec, tuple):
            dia, pitch = spec
            h = pitch / (2 * math.tan(math.radians(30)))
            prof.Pitch = pitch
            prof.MinorDiameter = dia - 2 * (5.0 / 8 if internal else 0.7085) * h
            label = "M%g x %g" % spec
        else:
            prof.Presets = spec
            label = spec
        d.recompute()
        pitch = prof.Pitch.Value
        major = prof.MinorDiameter.Value + 2 * (5.0 / 8 if internal else 0.7085) * pitch / (2 * math.tan(math.radians(30)))
        if host is not None:
            want = major if not internal else prof.MinorDiameter.Value
            if abs(2 * r - want) > max(0.15 * want, 0.3):
                _fail("the %s is %s across but %s needs %s" % ("hole" if internal else "rod", fl(2 * r), label, fl(want)),
                      "make the %s %s diameter first, or pick another size" % ("hole" if internal else "rod", fl(want)))
        pl = FreeCAD.Placement(start, FreeCAD.Rotation(Vector(0, 0, 1), ax))
        prof.Placement = pl
        hx = d.addObject("Part::Helix", "Helix")
        hx.Pitch, hx.Height, hx.Radius, hx.SegmentLength = pitch, ln, 1.0, 1.0
        hx.Placement = pl
        d.recompute()
        sw = d.addObject("Part::Sweep", "ThreadSweep")
        sw.Sections, sw.Spine = [prof], (hx, ["Edge%d" % (i + 1) for i in range(len(hx.Shape.Edges))])
        sw.Solid, sw.Frenet = True, True
        prof.Helix = hx.Name
        _hide(prof, hx)
        sh = _solid_check(sw, "thread sweep")
        if not sh.Solids or not sh.isValid():
            _fail("the thread sweep failed", "try a shorter length or another size")
        if host is None:
            res = sw
        elif internal:
            res = d.addObject("Part::Cut", "Threaded")
            res.Base, res.Tool = host, sw
            _hide(host, sw)
        else:
            band = d.addObject("Part::Cylinder", "ThreadBand")
            band.Radius, band.Height, band.Placement = r + 1.0, ln, pl
            cut = d.addObject("Part::Cut", "Unthreaded")
            cut.Base, cut.Tool = host, band
            res = d.addObject("Part::Fuse", "Threaded")
            res.Base, res.Tool, res.Refine = cut, sw, True
            _hide(host, band, cut, sw)
        lbl = _label(res, name, ("%s %s" % (host.Label, label)) if host is not None else "%s rod" % label)
        sh = _solid_check(res, "threaded part")
        if not sh.Solids:
            _fail("the threaded part has no solid", "check that the thread fits on the face")
    kind = "internal" if internal else "external"
    where = "in %s" % on if host is not None else "rod at %s" % at
    return {"id": lbl, "summary": "%s: %s %s thread, %s long, pitch %s, major dia %s (%s)" % (
        lbl, label, kind, fl(ln), fl(pitch), fl(major), where), "pitch": round(pitch, 4), "kind": kind}


# ------------------------------------------------------------------ OpenSCAD

@tool("openscad_run", "OpenSCAD: run OpenSCAD code (code='minkowski(){cube(10);sphere(2);}') or a .scad file into "
                      "solids; needs the openscad program installed")
def openscad_run(code=None, file=None, name=None):
    if (code is None) == (file is None):
        _fail("give code= or file=, not both", "code='cube([20,10,5]);' or file='/path/part.scad'")
    if file is not None and not os.path.isfile(os.path.expanduser(str(file))):
        _fail("no file %s" % file, "give the full path of a .scad file")
    try:
        from OpenSCAD import OpenSCADUtils as OU
    except Exception:
        OU = _addon("OpenSCADUtils", "OpenSCAD")
    exe = None
    try:
        exe = OU.getopenscadexe()
    except Exception:
        pass
    if not exe or not os.path.isfile(exe):
        _fail("the openscad program is not installed",
              "install it (brew install --cask openscad) and set its path in Preferences > OpenSCAD; until then use "
              "scad_hull, scad_minkowski or the boolean/fillet tools")
    src = open(os.path.expanduser(str(file))).read() if file is not None else str(code)
    d = _doc()
    before = {o.Name for o in d.Objects}
    with _guard(d):
        try:
            csg = OU.callopenscadstring(src, "csg")
            import importCSG
            importCSG.insert(csg, d.Name)
        except Exception as e:
            _fail("OpenSCAD failed: %s" % e, "check the code in OpenSCAD itself")
        new = [o for o in d.Objects if o.Name not in before]
        tops = [o for o in new if not [p for p in o.InList if p in new]]
        if not tops:
            _fail("OpenSCAD made nothing", "the code must create at least one object")
        d.recompute()
        lbl = _label(tops[0], name, "OpenSCAD result") if len(tops) == 1 else tops[0].Label
    vol = sum(getattr(o, "Shape", Part.Shape()).Volume for o in tops if getattr(o, "Shape", None))
    return {"id": lbl, "summary": "OpenSCAD made %d object(s) (%s), volume %s" % (
        len(tops), ", ".join(o.Label for o in tops[:6]), _vol(vol))}


@tool("scad_hull", "Convex hull of one or more objects (OpenSCAD hull() with core FreeCAD), e.g. objects='A,B'")
def scad_hull(objects, deflection="0.2mm", name=None):
    from scipy.spatial import ConvexHull
    objs = [_obj(o) for o in _refs(objects)]
    if not objs:
        _fail("give objects", "objects='Sphere,Box'")
    tol = units.length(deflection)
    if tol <= 0:
        _fail("deflection must be above 0", "deflection=0.2mm")
    pts = []
    for o in objs:
        sh = getattr(o, "Shape", None)
        if sh is None or sh.isNull():
            _fail("%s has no shape" % o.Label, "pick solids or shapes")
        pts += [Vector(p) for p in (sh.tessellate(tol)[0] if sh.Faces else [v.Point for v in sh.Vertexes])]
        if sh.Edges and not sh.Faces:
            for e in sh.Edges:
                pts += e.discretize(Deflection=tol)
    import numpy as np
    P = np.array([[p.x, p.y, p.z] for p in pts])
    try:
        hull = ConvexHull(P)
    except Exception:
        _fail("the points are flat or too few for a 3D hull", "use objects with volume, not a single flat sketch")
    faces = []
    for tri in hull.simplices:
        a, b, c = (Vector(*P[i]) for i in tri)
        if ((b - a).cross(c - a)).Length > 1e-9:
            faces.append(Part.Face(Part.makePolygon([a, b, c, a])))
    try:
        solid = Part.Solid(Part.Shell(faces)).removeSplitter()
        if solid.Volume < 0:
            solid.reverse()
    except Exception as e:
        _fail("could not close the hull: %s" % e, "try a larger deflection")
    d = _doc()
    with _guard(d):
        o, lbl = _feature(None, solid, name, "Hull")
        _hide(*objs)
    return {"id": lbl, "summary": "Hull %s of %s: volume %s, %s, %d faces" % (
        lbl, ", ".join(x.Label for x in objs), _vol(abs(solid.Volume)), _size(solid), len(solid.Faces))}


@tool("scad_minkowski", "Minkowski sum with a sphere (3D solid) or circle (flat profile) of radius= (OpenSCAD "
                        "minkowski() with core FreeCAD): grows the shape and rounds every corner")
def scad_minkowski(object, radius, name=None):
    o = _obj(object)
    sh = getattr(o, "Shape", None)
    if sh is None or sh.isNull():
        _fail("%s has no shape" % o.Label, "pick a solid or a closed profile")
    r = units.length(radius)
    if r <= 0:
        _fail("radius must be above 0", "radius=2mm")
    try:
        if sh.Solids:
            new = sh.makeOffsetShape(r, 1e-6, join=0, fill=False)
            new = Part.Solid(new.Shells[0]) if not new.Solids and new.Shells else new
            what = "sphere"
        elif sh.Wires or sh.Faces:
            base = sh if sh.Faces else Part.Face(sh.Wires[0])
            new = base.makeOffset2D(r, join=0, fill=False, openResult=False)
            new = Part.Face(new.Wires[0]) if not new.Faces and new.Wires else new
            what = "circle"
        else:
            _fail("%s is not a solid or profile" % o.Label, "pick a solid or a closed flat profile")
    except ToolFailed:
        raise
    except Exception as e:
        _fail("the offset failed: %s" % e, "use a smaller radius")
    if new.isNull() or not new.isValid():
        _fail("the minkowski result is invalid", "use a smaller radius")
    d = _doc()
    with _guard(d):
        p, lbl = _feature(None, new, name, "%s minkowski" % o.Label)
        _hide(o)
    size = _vol(new.Volume) if new.Solids else units.fmt_area(new.Area)
    return {"id": lbl, "summary": "Minkowski %s: %s grown by a %s of radius %s, now %s (%s)" % (
        lbl, o.Label, what, fl(r), _size(new), size)}


# ------------------------------------------------------------------ Robot

KUKA_KR500 = [(500, -90, 1045, 0, -1, 185, -185, 156), (1300, 0, 0, 0, 1, 35, -155, 156),
              (55, 90, 0, -90, 1, 154, -130, 156), (0, -90, -1025, 0, 1, 350, -350, 330),
              (0, 90, 0, 0, 1, 130, -130, 330), (0, 180, -300, 0, 1, 350, -350, 615)]


def _kin_rows(path):
    if path is None:
        return KUKA_KR500
    p = os.path.expanduser(str(path))
    if not os.path.isfile(p):
        _fail("no kinematic file %s" % path, "give a .csv with a header and 6 rows a,alpha,d,theta,rotDir,max,min,velocity")
    rows = []
    for ln in open(p).read().splitlines()[1:]:
        f = [x for x in ln.split(",") if x.strip()]
        if len(f) >= 8:
            rows.append(tuple(float(x) for x in f[:8]))
    if len(rows) != 6:
        _fail("%s has %d axis rows, need 6" % (path, len(rows)), "a,alpha,d,theta,rotDir,max,min,velocity per axis")
    return rows


def _joints(rows, angles):
    """World joint origins of a DH chain (KDL convention: Rz(q+theta) Tz(d) Tx(a) Rx(alpha))."""
    pl, out = FreeCAD.Placement(), [Vector()]
    for (a, al, dd, th, rd, _, _, _), q in zip(rows, angles):
        pl = pl.multiply(FreeCAD.Placement(Vector(), FreeCAD.Rotation(Vector(0, 0, 1), rd * q + th)))
        pl = pl.multiply(FreeCAD.Placement(Vector(0, 0, dd), FreeCAD.Rotation()))
        pl = pl.multiply(FreeCAD.Placement(Vector(a, 0, 0), FreeCAD.Rotation(Vector(1, 0, 0), al)))
        out.append(pl.Base)
    return out


def _arm_shape(rows, angles):
    js = _joints(rows, angles)
    parts = [Part.makeCylinder(250, 300, Vector(0, 0, -300))]
    for i, (p, q) in enumerate(zip(js, js[1:])):
        r = max(60, 160 - 20 * i)
        parts.append(Part.makeSphere(r * 1.15, p))
        if (q - p).Length > 1e-6:
            parts.append(Part.makeCylinder(r, (q - p).Length, p, q - p))
    parts.append(Part.makeSphere(50, js[-1]))
    return Part.makeCompound(parts), js[-1]


@tool("robot_arm", "Robot: a 6-axis industrial arm (KUKA KR 500 kinematics, or a kinematics .csv) with a simple "
                   "visible model; axes='0,-90,90,0,0,0' in degrees; reports the tool point")
def robot_arm(at="0,0,0", axes="0,-90,90,0,0,0", kinematics=None, name=None):
    _addon("Robot", "Robot")
    rows = _kin_rows(kinematics)
    try:
        q = [float(x) for x in str(axes).replace(";", ",").split(",") if x.strip()]
    except ValueError:
        q = []
    if len(q) != 6:
        _fail("axes needs 6 angles, got %r" % axes, "axes='0,-90,90,0,0,0' (degrees, axis 1 to 6)")
    for i, (v, row) in enumerate(zip(q, rows)):
        if not row[6] <= v <= row[5]:
            _fail("axis %d = %g deg is outside its range %g..%g" % (i + 1, v, row[6], row[5]), "pick an angle in range")
    d = _doc()
    base = FreeCAD.Placement(units.point(at), FreeCAD.Rotation())
    with _guard(d):
        r = d.addObject("Robot::RobotObject", "Robot")
        if kinematics is not None:
            r.RobotKinematicFile = os.path.expanduser(str(kinematics))
        r.Placement = base
        for i, v in enumerate(q):
            setattr(r, "Axis%d" % (i + 1), v)
        lbl = _label(r, name, "Robot")
        shape, tcp = _arm_shape(rows, q)
        m = d.addObject("Part::Feature", "RobotModel")
        m.Shape, m.Placement = shape, base
        m.Label = "%s model" % lbl
        d.recompute()
    t = base.multVec(r.Tcp.Base) if r.Tcp.Base.Length > 1e-9 else base.multVec(tcp)
    return {"id": lbl, "summary": "Robot %s (%s) at %s, tool point at (%s, %s, %s); model %s" % (
        lbl, "KUKA KR 500" if kinematics is None else os.path.basename(str(kinematics)), at, fl(t.x), fl(t.y), fl(t.z),
        m.Label), "tcp": [round(t.x, 2), round(t.y, 2), round(t.z, 2)], "model": m.Label}


@tool("robot_trajectory", "Robot: a trajectory of waypoints for a robot_arm through points='x,y,z; ...' or along a "
                          "path curve (spacing=); motion=LIN|PTP, speed=; checks every point is reachable")
def robot_trajectory(robot, points=None, path=None, spacing="100mm", motion="LIN", speed="1000mm", name=None):
    Robot = _addon("Robot", "Robot")
    r = _obj(robot)
    if r.TypeId != "Robot::RobotObject":
        _fail("%s is not a robot" % r.Label, "make one with robot_arm first")
    if (points is None) == (path is None):
        _fail("give points= or path=, not both", "points='1500,0,1000; 1500,500,1000' or path='Weld seam'")
    mv = _choice(motion, "motion", ["lin", "ptp"]).upper()
    v = units.length(speed)
    if v <= 0:
        _fail("speed must be above 0", "speed=500mm (per second)")
    if path is not None:
        po, e = _edge_of(path, "path")
        s = units.length(spacing)
        if s <= 0 or e.Length / s > 2000:
            _fail("spacing %s does not fit a %s path" % (fl(s), fl(e.Length)), "use a larger spacing")
        pts = e.discretize(Distance=s)
    else:
        pts = _points(points)
    sim = Robot.Robot6Axis()
    if r.RobotKinematicFile:
        _fail("trajectory checks support the built-in KUKA KR 500 kinematics only",
              "make the robot without kinematics= to check reach")
    for i, ax in enumerate((r.Axis1, r.Axis2, r.Axis3, r.Axis4, r.Axis5, r.Axis6)):
        setattr(sim, "Axis%d" % (i + 1), ax)
    rot = sim.Tcp.Rotation
    inv = r.Placement.inverse()
    wps = []
    for i, p in enumerate(pts):
        local = inv.multVec(p)
        try:
            sim.Tcp = FreeCAD.Placement(local, rot)
        except Exception:
            _fail("point %d (%s, %s, %s) is out of the robot's reach" % (i + 1, fl(p.x), fl(p.y), fl(p.z)),
                  "move the points closer to the robot (its base is at %s, %s, %s)" % tuple(
                      fl(c) for c in r.Placement.Base))
        wps.append(Robot.Waypoint(FreeCAD.Placement(local, rot), mv, "Pt%d" % (i + 1), v))
    tr = Robot.Trajectory(wps)
    d = _doc()
    with _guard(d):
        t = d.addObject("Robot::TrajectoryObject", "Trajectory")
        t.Trajectory, t.Base = tr, r.Placement
        lbl = _label(t, name, "%s trajectory" % r.Label)
    return {"id": lbl, "summary": "Trajectory %s for %s: %d %s waypoints, path %s, about %.1f s at %s/s" % (
        lbl, r.Label, len(wps), mv, fl(tr.Length), tr.Duration, fl(v)), "waypoints": len(wps),
        "duration_s": round(tr.Duration, 2)}


# ------------------------------------------------------------------ Woodworking

WOOD_COLOR = (0.9686, 0.7255, 0.4235)


def _wood_color(o):
    vo = getattr(o, "ViewObject", None)
    if vo is not None:
        try:
            vo.ShapeColor = WOOD_COLOR
        except Exception:
            pass


@tool("wood_panel", "Woodworking: a furniture panel (board) length x width x thickness lying in plane=XY|XZ|YZ at "
                    "at=; or between='Left side,Right side' fills the gap between two parallel panels (a shelf)")
def wood_panel(length=None, width=None, thickness="18mm", plane="XY", at="0,0,0", between=None, name=None):
    t = units.length(thickness)
    if t <= 0:
        _fail("thickness must be above 0", "thickness=18mm")
    d = _doc()
    if between is not None:
        ab = [_obj(x) for x in _refs(between)]
        if len(ab) != 2:
            _fail("between needs two panels", "between='Left side,Right side'")
        b1, b2 = ab[0].Shape.BoundBox, ab[1].Shape.BoundBox
        gaps = [(b2.XMin - b1.XMax, b1.XMax, 0), (b1.XMin - b2.XMax, b2.XMax, 0), (b2.YMin - b1.YMax, b1.YMax, 1),
                (b1.YMin - b2.YMax, b2.YMax, 1), (b2.ZMin - b1.ZMax, b1.ZMax, 2), (b1.ZMin - b2.ZMax, b2.ZMax, 2)]
        g, start, i = max(gaps, key=lambda x: x[0])
        if g <= 1e-6:
            _fail("%s and %s touch or overlap; there is no gap to fill" % (ab[0].Label, ab[1].Label),
                  "pick two panels with a space between them")
        lo = [max(b1.XMin, b2.XMin), max(b1.YMin, b2.YMin), max(b1.ZMin, b2.ZMin)]
        hi = [min(b1.XMax, b2.XMax), min(b1.YMax, b2.YMax), min(b1.ZMax, b2.ZMax)]
        others = [j for j in range(3) if j != i]
        span = [hi[j] - lo[j] for j in others]
        if min(span) <= 1e-6:
            _fail("the two panels do not face each other", "pick two parallel panels opposite each other")
        dims = [0, 0, 0]
        dims[i] = g
        thin = others[span.index(min(span))] if min(span) < 3 * t else None
        k = others[1] if thin is None else thin
        dims[others[0] if k == others[1] else others[1]] = span[0] if k == others[1] else span[1]
        dims[k] = t
        org = [0, 0, 0]
        org[i] = start
        for j in others:
            org[j] = lo[j]
        if at != "0,0,0":
            org[k] = units.point(at)[k]
        else:
            org[k] = (lo[k] + hi[k] - t) / 2.0
        size, pos = dims, Vector(*org)
        where = "between %s and %s" % (ab[0].Label, ab[1].Label)
    else:
        if length is None or width is None:
            _fail("give length and width (or between=)", "wood_panel length=800mm width=400mm")
        L, W = units.length(length), units.length(width)
        if L <= 0 or W <= 0:
            _fail("length and width must be above 0", "length=800mm width=400mm")
        p = _choice(plane, "plane", ["xy", "xz", "yz"])
        size = {"xy": [L, W, t], "xz": [L, t, W], "yz": [t, L, W]}[p]
        pos = units.point(at)
        where = "in the %s plane at %s" % (p.upper(), at)
    with _guard(d):
        o = d.addObject("Part::Box", "Panel")
        o.Length, o.Width, o.Height = size
        o.Placement.Base = pos
        _wood_color(o)
        lbl = _label(o, name, "Panel")
        _solid_check(o, "panel")
    s = sorted(size, reverse=True)
    return {"id": lbl, "summary": "Panel %s %s x %s x %s %s" % (lbl, fl(s[0]), fl(s[1]), fl(s[2]), where),
            "size": [round(x, 3) for x in s]}


def _contact(a, b):
    """(face of a, face of b, area) where a's face touches b's face flat-on; prefers a's small (end) face."""
    best = None
    for fa in a.Shape.Faces:
        if not isinstance(fa.Surface, Part.Plane):
            continue
        for fb in b.Shape.Faces:
            if not isinstance(fb.Surface, Part.Plane) or fa.distToShape(fb)[0] > 1e-3:
                continue
            if abs(_plane(fa, "face")[1].dot(_plane(fb, "face")[1]) + 1) > 1e-6:
                continue
            try:
                area = fa.common(fb).Area
            except Exception:
                area = 0
            if area > 1e-3 and (best is None or area > best[2]):
                best = (fa, fb, area)
    return best


@tool("wood_joint", "Woodworking: join two touching panels with dowels or pocket screws; the holes are drilled in "
                    "both panels and the dowels/screws are added (count= or auto, size from the panels)")
def wood_joint(panel1, panel2, kind="dowels", count=None, diameter=None, length=None, name=None):
    a, b = _obj(panel1), _obj(panel2)
    if a is b:
        _fail("panel1 and panel2 are the same", "give two panels that touch")
    for o in (a, b):
        if not getattr(o, "Shape", None) or not o.Shape.Solids:
            _fail("%s is not a solid panel" % o.Label, "make panels with wood_panel")
    k = _choice(kind, "kind", ["dowels", "pocket_screws"])
    hit = _contact(a, b)
    if hit is None:
        hit, (a, b) = _contact(b, a), (b, a)
    if hit is None:
        _fail("%s and %s do not touch face to face" % (b.Label, a.Label),
              "place one panel's edge flat against the other (align_face can do it)")
    fa, fb, _ = hit
    edge_panel, face_panel = (a, b) if fa.Area <= fb.Area + 1e-6 else (b, a)
    if edge_panel is not a:
        fa, fb = fb, fa
    common = fa.common(fb)
    c, n = common.CenterOfMass, _plane(fa, "face")[1]  # n points from the edge panel into the face panel
    bb = common.BoundBox
    dims = sorted([(bb.XLength, Vector(1, 0, 0)), (bb.YLength, Vector(0, 1, 0)), (bb.ZLength, Vector(0, 0, 1))],
                  key=lambda x: -x[0])
    long_len, long_dir = dims[0]
    short_len, short_dir = dims[1]
    tk = min(short_len, min(edge_panel.Shape.BoundBox.XLength, edge_panel.Shape.BoundBox.YLength,
                            edge_panel.Shape.BoundBox.ZLength))
    face_t = min(face_panel.Shape.BoundBox.XLength, face_panel.Shape.BoundBox.YLength, face_panel.Shape.BoundBox.ZLength)
    if k == "dowels":
        dia = units.length(diameter) if diameter is not None else (8.0 if tk >= 16 else 6.0)
        ln = units.length(length) if length is not None else (35.0 if dia >= 8 else 30.0)
        if dia >= tk - 4:
            _fail("a %s dowel is too thick for a %s panel edge" % (fl(dia), fl(tk)), "use diameter=%s" % fl(max(tk / 2, 3)))
    else:
        dia = units.length(diameter) if diameter is not None else 4.0
        ln = units.length(length) if length is not None else 32.0
    edge_min = 50.0 if long_len >= 150 else long_len * 0.2
    n_auto = max(2, int((long_len - 2 * edge_min) // 200) + 2)
    cnt = _int(count, "count", 1, 50) if count is not None else n_auto
    if long_len < 2 * dia:
        _fail("the joint is only %s long" % fl(long_len), "panels must touch along more than %s" % fl(2 * dia))
    if cnt == 1:
        stations = [c]
    else:
        span = long_len - 2 * edge_min
        stations = [c + long_dir * (-span / 2 + span * i / (cnt - 1)) for i in range(cnt)]
    d = _doc()
    parts, cuts_a, cuts_b = [], [], []
    if k == "dowels":
        into_face = min(ln / 2, face_t - 3)
        into_edge = ln - into_face
        for p in stations:
            parts.append(Part.makeCylinder(dia / 2, ln, p - n * into_edge, n))
            cuts_a.append(Part.makeCylinder(dia / 2 + 0.1, into_edge + 1, p - n * (into_edge + 1), n))
            cuts_b.append(Part.makeCylinder(dia / 2 + 0.1, into_face + 1, p, n))
        what = "%d dowels %s x %s" % (cnt, fl(dia), fl(ln))
    else:
        side = short_dir if (c + short_dir).distanceToPoint(edge_panel.Shape.BoundBox.Center) < \
            (c - short_dir).distanceToPoint(edge_panel.Shape.BoundBox.Center) else -short_dir
        drill = (n * math.cos(math.radians(15)) + side * math.sin(math.radians(15))).normalize()
        into_face = min(ln * 0.5, (face_t - 3) / math.cos(math.radians(15)))
        for p in stations:
            tip = p + drill * into_face
            head = p - drill * (ln - into_face)
            parts.append(Part.makeCylinder(dia / 2, ln, head, drill))
            cuts_a.append(Part.makeCylinder(dia / 2 + 0.3, ln - into_face + 0.5, head, drill))
            cuts_a.append(Part.makeCylinder(4.75, 200, head - drill * 200, drill))
            cuts_b.append(Part.makeCylinder(dia / 2 - 0.5, into_face, p, drill))
        what = "%d pocket screws %s x %s at 15 deg" % (cnt, fl(dia), fl(ln))
    with _guard(d):
        res = []
        for panel, tools in ((edge_panel, cuts_a), (face_panel, cuts_b)):
            tool_o = d.addObject("Part::Feature", "Drill")
            tool_o.Shape = Part.makeCompound(tools)
            tool_o.Label = "%s holes" % panel.Label
            cut = d.addObject("Part::Cut", "Drilled")
            cut.Base, cut.Tool = panel, tool_o
            old = panel.Label
            panel.Label = "%s blank" % old
            cut.Label = old
            _wood_color(cut)
            _hide(panel, tool_o)
            res.append(cut)
        fx = d.addObject("Part::Feature", "Joint")
        fx.Shape = Part.makeCompound(parts)
        lbl = _label(fx, name, "%s-%s %s" % (res[0].Label, res[1].Label, k.replace("_", " ")))
        for o in res:
            if not _solid_check(o, "drilled panel").Solids:
                _fail("drilling %s failed" % o.Label, "use a smaller diameter")
    return {"id": lbl, "summary": "%s: %s join %s (edge) to %s (face), joint %s long; both panels drilled" % (
        lbl, what, res[0].Label, res[1].Label, fl(long_len)), "count": cnt}


NAME = "label for the new object; refused if that label already exists (default: an automatic label)"
CURVE = "a line, arc, curve, wire or sketch label; one edge of an object as 'Obj:Edge2'"
DOCS = {
    "curved_array": {"profile": "the shape to copy (a rib profile, e.g. a circle or sketch across the axis)",
                     "hull": "bounding curves the copies are scaled to fit, comma list: 'Top curve,Bottom curve'",
                     "axis": "direction the copies march along: x, y, z or a vector '1,0,0'",
                     "items": "number of copies, 2..500 (default 5)",
                     "surface": "true lofts the copies into a skin (default false)",
                     "solid": "true lofts the copies into a closed solid (needs closed profiles)",
                     "twist": "total twist from the first to the last copy, e.g. '30deg' (default 0)",
                     "distribution": "spacing of the copies: linear, parabolic, sinusoidal, asinusoidal, elliptic",
                     "name": NAME,
                     "example": "curved_array profile=Rib hull='Top hull,Bottom hull' axis=x items=8 solid=true"},
    "curved_segment": {"profile1": "first profile curve (label)", "profile2": "last profile curve (label)",
                       "items": "number of in-between profiles, 0..200 (default 3)",
                       "hull": "optional guide curves that bound the in-between profiles, comma list",
                       "surface": "true lofts the profiles into a skin", "solid": "true lofts them into a solid",
                       "twist": "rotation compensated between the two profiles, e.g. '15deg'", "name": NAME,
                       "example": "curved_segment profile1='Section A' profile2='Section B' items=4 solid=true"},
    "interpolate_profile": {"profile1": "first profile curve (label)", "profile2": "second profile curve (label)",
                            "name": NAME, "example": "interpolate_profile profile1=Root profile2=Tip"},
    "blend_curve": {"curve1": CURVE, "curve2": CURVE,
                    "end1": "which end of curve1 to start from: start or end (default end)",
                    "end2": "which end of curve2 to reach: start or end (default start)",
                    "continuity": "G1 (tangent), G2 (curvature, default), G3 or G4", "name": NAME,
                    "example": "blend_curve curve1=Rail1 curve2=Rail2 end1=end end2=start continuity=G2"},
    "sweep_rails": {"rails": "exactly two rail curves, comma list 'Left rail,Right rail'",
                    "profiles": "one or more profile curves, each touching both rails, comma list", "name": NAME,
                    "example": "sweep_rails rails='Rail L,Rail R' profiles='Section1,Section2'"},
    "gordon_surface": {"profiles": "2+ curves running one way, comma list",
                       "guides": "2+ curves crossing every profile, comma list", "name": NAME,
                       "example": "gordon_surface profiles='P1,P2,P3' guides='G1,G2'"},
    "pipe_shell": {"path": "the sweep path: " + CURVE,
                   "profiles": "one or more profiles along the path (comma list), first at the path start",
                   "mode": "frenet (follows the curve, default), corrected (less twist), binormal (stays upright to z)",
                   "transition": "how corners are joined: transformed (default), right, round",
                   "solid": "true (default) closes the ends into a solid; needs closed profiles", "name": NAME,
                   "example": "pipe_shell path=Handrail profiles=Ring mode=frenet transition=round"},
    "discretize": {"curve": CURVE, "count": "number of evenly spaced points (give only one of count/spacing/deflection)",
                   "spacing": "distance between points along the curve, e.g. 250mm",
                   "deflection": "max gap between curve and chord, e.g. 0.5mm (more points where it bends)",
                   "name": NAME, "example": "discretize curve=Path spacing=250mm"},
    "iso_curves": {"face": "a face as 'Obj:Face1' (or an object with one face)",
                   "u": "number of curves in the U direction (default 5)",
                   "v": "number of curves in the V direction (default 5)", "name": NAME,
                   "example": "iso_curves face='Gordon surface:Face1' u=6 v=4"},
    "blend_surface": {"edge1": "boundary edge of the first surface, 'Obj:Edge3'", "face1": "the face it bounds, 'Obj:Face1'",
                      "edge2": "boundary edge of the second surface", "face2": "the face it bounds",
                      "continuity": "G0 (touch), G1 (tangent), G2 (curvature, default), G3", "name": NAME,
                      "example": "blend_surface edge1='Pa:Edge4' face1='Pa:Face1' edge2='Pb:Edge2' face2='Pb:Face1'"},
    "defeature": {"target": "the solid to simplify (label); the original is kept and hidden",
                  "faces": "faces to remove by name, comma list 'Face3,Face7'",
                  "holes": "remove every round hole up to this diameter, e.g. 10mm",
                  "fillets": "remove every fillet/round up to this radius, e.g. 5mm", "name": NAME,
                  "example": "defeature target=Bracket holes=12mm fillets=3mm"},
    "gridfinity_bin": {"x": "grid units along x (42 mm each), 1..30", "y": "grid units along y, 1..30",
                       "height": "height in 7 mm units (default 6 = 42 mm)",
                       "style": "storage (default, open bin), blank (solid), parts (compartments, label, scoop), eco",
                       "x_dividers": "dividers across x (storage/parts/eco)", "y_dividers": "dividers across y",
                       "magnets": "true adds magnet holes in the base", "label_shelf": "true adds a label shelf",
                       "scoop": "true adds a finger scoop", "stacking_lip": "false removes the stacking lip",
                       "at": "position 'x,y[,z]' (default origin)", "name": NAME,
                       "example": "gridfinity_bin x=2 y=1 height=6 x_dividers=1 label_shelf=true"},
    "gridfinity_baseplate": {"x": "grid units along x (42 mm each)", "y": "grid units along y",
                             "style": "simple (default), magnet, screw (screw-together)",
                             "at": "position 'x,y[,z]'", "name": NAME,
                             "example": "gridfinity_baseplate x=5 y=4 style=magnet"},
    "lattice_array": {"object": "the object to copy (it stays; copies are one lattice object)",
                      "kind": "linear, polar, path or table", "count": "number of copies (linear, polar, path)",
                      "spacing": "linear: distance between copies (default 100mm); path: distance along the path "
                                 "instead of count",
                      "direction": "linear direction: x, y, z or '1,1,0'", "center": "polar centre point 'x,y[,z]'",
                      "axis": "polar axis: z (default), x, y or a vector", "angle": "polar span, 360deg = full circle",
                      "path": "kind=path: " + CURVE,
                      "sheet": "kind=table: Spreadsheet label with rows x, y, z, angle(deg) (values in mm or with units)",
                      "start_cell": "kind=table: cell of the first x value (default A2, row 1 = headers)",
                      "align": "kind=path: true turns each copy's x axis along the path (default true)",
                      "reference": "first (default): the original is copy 1 and the others move relative to it; "
                                   "origin: the object's origin is moved onto each placement (path/table)",
                      "name": NAME,
                      "example": "lattice_array object=Post kind=linear count=6 spacing=1.2m direction=x"},
    "align_face": {"face": "face of the object to move, 'Shelf:Face5'", "target": "face to align to, 'Side:Face2'",
                   "mode": "mate (faces touch, facing each other; default) or flush (same plane, same direction)",
                   "offset": "gap left between the faces, e.g. 3mm (default 0)",
                   "center": "true puts the face centres on one line; default true for mate, false for flush",
                   "example": "align_face face='Cap:Face5' target='Base block:Face6'"},
    "place_by_measure": {"object": "object to move, or one of its faces/edges/vertices 'Obj:Face2'",
                         "target": "what to measure to: an object or 'Obj:Face1'",
                         "distance": "wanted distance, e.g. 75mm or 3in",
                         "along": "x, y or z: set the gap along that axis instead of the closest-point gap",
                         "example": "place_by_measure object=Cabinet target=Wall distance=50mm along=y"},
    "fit_surface": {"points": "a point cloud, mesh or shape label, or points 'x,y,z; x,y,z; ...'",
                    "kind": "plane (default), sphere, cylinder or bspline", "name": NAME,
                    "example": "fit_surface points=Scan kind=cylinder"},
    "thread": {"size": "M6, M8x1 (fine), M10x1.25, 1/4-20 UNC, 3/8-24 UNF, #10-24; any Md x pitch is made as a 60 deg "
                       "V thread",
               "on": "round face to thread, 'Rod:Face1' (outside of a rod = external) or the wall of a hole "
                     "(internal); the rod/hole must already have the right diameter",
               "length": "thread length from the start of the face (default the whole face)",
               "at": "without on=: start point of a threaded rod 'x,y,z'",
               "axis": "without on=: rod direction x, y, z (default) or a vector", "name": NAME,
               "example": "thread size=M8 on='Bolt shank:Face1' length=20mm"},
    "openscad_run": {"code": "OpenSCAD source text, e.g. 'difference(){cube(20,center=true);sphere(12);}'",
                     "file": "path of a .scad file instead of code", "name": NAME,
                     "example": "openscad_run code='hull(){sphere(5);translate([30,0,0])sphere(5);}'"},
    "scad_hull": {"objects": "objects to wrap, comma list 'Ball A,Ball B'",
                  "deflection": "faceting tolerance for curved parts (default 0.2mm; smaller = finer)", "name": NAME,
                  "example": "scad_hull objects='Ball A,Ball B'"},
    "scad_minkowski": {"object": "a solid (summed with a sphere) or a flat closed profile (summed with a circle)",
                       "radius": "sphere/circle radius, e.g. 2mm", "name": NAME,
                       "example": "scad_minkowski object=Cube radius=2mm"},
    "robot_arm": {"at": "base position 'x,y[,z]'", "axes": "6 joint angles in degrees 'a1,a2,a3,a4,a5,a6' "
                  "(default 0,-90,90,0,0,0); each within the robot's limits",
                  "kinematics": "optional .csv kinematics file (header + 6 rows a,alpha,d,theta,rotDir,max,min,"
                                "velocity); default KUKA KR 500", "name": NAME,
                  "example": "robot_arm at=0,0,0 axes='0,-90,90,0,45,0'"},
    "robot_trajectory": {"robot": "robot label (from robot_arm)",
                         "points": "waypoints in world coordinates 'x,y,z; x,y,z; ...' (give points or path)",
                         "path": "a curve to follow instead of points: " + CURVE,
                         "spacing": "with path=: distance between waypoints (default 100mm)",
                         "motion": "LIN (straight moves, default) or PTP (joint moves)",
                         "speed": "tool speed per second, e.g. 500mm", "name": NAME,
                         "example": "robot_trajectory robot=Robot points='1500,0,1000; 1500,400,1000' speed=500mm"},
    "wood_panel": {"length": "panel length, e.g. 800mm", "width": "panel width, e.g. 400mm",
                   "thickness": "board thickness (default 18mm)",
                   "plane": "XY (lying flat, default), XZ (upright facing y), YZ (upright facing x, a side)",
                   "at": "corner position 'x,y,z'; with between= only the height/offset part is used",
                   "between": "two parallel panels 'Left side,Right side': the new panel fills the gap (a shelf)",
                   "name": NAME,
                   "example": "wood_panel between='Left side,Right side' name=Shelf"},
    "wood_joint": {"panel1": "a panel (label)", "panel2": "a panel touching it edge-to-face",
                   "kind": "dowels (default) or pocket_screws",
                   "count": "number of dowels/screws (default: one per ~200 mm, at least 2)",
                   "diameter": "dowel/screw diameter (default 8 mm dowel, 6 mm for thin panels; 4 mm screw)",
                   "length": "dowel/screw length (default 35 mm dowel, 32 mm screw)", "name": NAME,
                   "example": "wood_joint panel1=Shelf panel2='Left side' kind=dowels count=3"},
}
