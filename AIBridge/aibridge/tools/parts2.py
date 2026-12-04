"""SolidWorks/Fusion part and product tools: sketch_edit, config_table, assembly_bom, enclosure, primitive, datum,
feature_tree, reference_geometry, plastic_feature, split_solid, spring, drive_part, hardware, mech_joint,
motion_study, part_info, airfoil, drone_calc, surface_analysis, attach, shape_fix, project_on_surface,
unfold_surface, trim_face, nurbs_patch, bottle_thread, mold, notch_slots."""
import csv as _csv
import math
import os
import re
import tempfile

import FreeCAD
import Part
from FreeCAD import Vector

from .. import units
from ..registry import ToolFailed, doc as _doc, obj as _obj, tool, broken as _broken
from .bim import _guard, _label
from .partdesign import (_area, _body, _body_of, _bodies, _bool, _cell_value, _density_of, _face_ids, _items,
                         _items_semis, _mass, _origin, _pt, _ref, _sketch, _vol, _vol_of, _ALIAS)

fl = units.fmt_len
DOCS = {}


def _fail(msg, hint=None):
    raise ToolFailed(msg, hint)


def _len(v, what, positive=True, zero=False):
    try:
        x = units.length(v)
    except units.UnitError as e:
        _fail("%s: %s" % (what, e), "give a size like 20mm, 1.5in or 0.2m")
    if positive and (x < 0 or (x == 0 and not zero)):
        _fail("%s must be above 0, got %r" % (what, v), "give a size like 20mm")
    return x


def _ang(v, what):
    try:
        return units.angle(v)
    except units.UnitError:
        _fail("%s: cannot read angle %r" % (what, v), "e.g. 30deg or 0.5rad")


def _num(v, what, lo=None, hi=None, integer=False):
    try:
        x = float(str(v).strip())
    except (TypeError, ValueError):
        _fail("%s must be a number, got %r" % (what, v), "e.g. %s=%s" % (what, lo if lo is not None else 1))
    if integer:
        if abs(x - round(x)) > 1e-9:
            _fail("%s must be a whole number, got %r" % (what, v), "e.g. %s=%d" % (what, round(x)))
        x = int(round(x))
    if (lo is not None and x < lo) or (hi is not None and x > hi):
        _fail("%s=%g is out of range" % (what, x), "use %s to %s" % (lo, hi))
    return x


def _pt3(v, what="at"):
    try:
        return units.point(v)
    except units.UnitError as e:
        _fail("%s: %s" % (what, e), "give a point like 10,20,0 (units ok: 1in,2in,0)")


_AX = {"x": (1, 0, 0), "+x": (1, 0, 0), "-x": (-1, 0, 0), "y": (0, 1, 0), "+y": (0, 1, 0), "-y": (0, -1, 0),
       "z": (0, 0, 1), "+z": (0, 0, 1), "-z": (0, 0, -1), "up": (0, 0, 1), "down": (0, 0, -1)}


def _dir(v, what="direction"):
    s = str(v).strip().lower()
    if s in _AX:
        return Vector(*_AX[s])
    try:
        p = Vector(*[float(x) for x in s.split(",")])
    except (TypeError, ValueError):
        p = None
    if p is None or p.Length < 1e-9:
        _fail("%s %r is not a direction" % (what, v), "use x, -y, z, up, down or a vector like 0,0,1")
    return p.normalize()


def _solid(ref, what="ref"):
    o = _obj(ref)
    sh = _shape(o)
    if sh is None or sh.isNull() or not sh.Solids:
        _fail("%s %s has no solid" % (what, o.Label), "give a solid part (body, box, pad, boolean result)")
    return o, sh


def _shape(o):
    sh = getattr(o, "Shape", None)
    if sh is None and o.TypeId == "App::Link":
        try:
            sh = Part.getShape(o)
        except Exception:
            sh = None
    return sh


def _feat(d, shape, name, default):
    o = d.addObject("Part::Feature", "Part")
    o.Shape = shape
    _label(o, name, default)
    return o


def _hide(*objs):
    for o in objs:
        try:
            o.Visibility = False
        except Exception:
            pass


def _sub(spec, kind="Face"):
    """'Obj:Face3' / 'Obj:top' / 'Obj:Edge2' -> (obj, sub name, sub shape)."""
    s = str(spec or "")
    if ":" not in s:
        _fail("%r needs an object and a %s" % (spec, kind.lower()), "e.g. Box:Face3 or Pad:top")
    lab, _, sub = s.rpartition(":")
    o = _obj(lab.strip())
    sh = _shape(o)
    if sh is None or sh.isNull():
        _fail("%s has no shape" % o.Label, "pick a solid or surface")
    sub = sub.strip()
    m = re.match(r"^(face|edge|vertex)(\d+)$", sub.lower())
    if m:
        k = m.group(1).capitalize()
        lst = getattr(sh, k + ("es" if k == "Vertex" else "s"))
        i = int(m.group(2))
        if not 1 <= i <= len(lst):
            _fail("%s has %d %ss, not %s" % (o.Label, len(lst), m.group(1), sub), "pick %s1..%s%d" % (k, k, len(lst)))
        if kind != "any" and k != kind:
            _fail("%s is not a %s" % (sub, kind.lower()), "give a %s like %s:%s1" % (kind.lower(), o.Label, kind))
        return o, "%s%d" % (k, i), lst[i - 1]
    if kind in ("Face", "any"):
        ids = _face_ids(sh, sub, o.Label)
        if len(ids) != 1:
            _fail("%r matches %d faces" % (spec, len(ids)), "give one face like %s:Face%d" % (o.Label, ids[0]))
        return o, "Face%d" % ids[0], sh.Faces[ids[0] - 1]
    _fail("cannot read %s %r" % (kind.lower(), sub), "e.g. %s:%s3" % (o.Label, kind))


def _box(x0, y0, z0, x1, y1, z1):
    return Part.makeBox(x1 - x0, y1 - y0, z1 - z0, Vector(x0, y0, z0))


# ==================================================================================================== sketch_edit
_SK_ACTIONS = ("list", "dimension", "delete", "trim", "split", "extend", "fillet", "chamfer", "offset", "mirror",
               "array", "external", "construction", "validate")


def _geo_text(sk, i):
    g = sk.Geometry[i]
    n = type(g).__name__
    c = " (construction)" if sk.getConstruction(i) else ""
    if n == "LineSegment":
        return "g%d line %s-%s%s" % (i + 1, _p2t(g.StartPoint), _p2t(g.EndPoint), c)
    if n == "Circle":
        return "g%d circle c%s r%s%s" % (i + 1, _p2t(g.Center), fl(g.Radius), c)
    if n == "ArcOfCircle":
        return "g%d arc c%s r%s %s-%s%s" % (i + 1, _p2t(g.Center), fl(g.Radius), _p2t(g.StartPoint),
                                            _p2t(g.EndPoint), c)
    if n == "Point":
        return "g%d point %s%s" % (i + 1, _p2t(Vector(g.X, g.Y, 0)), c)
    return "g%d %s%s" % (i + 1, n, c)


def _p2t(v):
    return "(%s,%s)" % (fl(v.x), fl(v.y))


def _con_text(sk, i):
    c = sk.Constraints[i]
    v = ""
    if c.Type in ("Distance", "DistanceX", "DistanceY", "Radius", "Diameter"):
        v = " " + fl(c.Value)
    elif c.Type == "Angle":
        v = " %g deg" % round(math.degrees(c.Value), 4)
    return "c%d %s%s%s%s" % (i + 1, c.Type, v, " @" + c.Name if c.Name else "", "" if c.Driving else " (reference)")


def _geo_ids(sk, spec, what="geo"):
    out = []
    for t in _items(spec):
        m = re.match(r"^g(\d+)$", t.strip().lower())
        if not m or not 1 <= int(m.group(1)) <= sk.GeometryCount:
            _fail("%s %r is not a sketch geometry" % (what, t), "use g1..g%d (sketch_edit action=list shows them)"
                  % sk.GeometryCount)
        out.append(int(m.group(1)) - 1)
    if not out:
        _fail("no geometry given", "e.g. geo=g1,g3 (sketch_edit action=list shows the numbers)")
    return sorted(set(out))


def _con_id(sk, tok):
    t = str(tok).strip()
    m = re.match(r"^(?:c|#)(\d+)$", t.lower())
    if m:
        i = int(m.group(1)) - 1
        if not 0 <= i < sk.ConstraintCount:
            _fail("constraint %s does not exist" % t, "this sketch has c1..c%d" % sk.ConstraintCount)
        return i
    for i, c in enumerate(sk.Constraints):
        if c.Name == t:
            return i
    names = [c.Name for c in sk.Constraints if c.Name]
    _fail("no dimension named %r" % t, "named: %s; or use c1..c%d" % (", ".join(names) or "none", sk.ConstraintCount))


def _vertex(sk, spec):
    """'g1.end' or a point 'x,y' (nearest line/arc end) -> (geo, pos)."""
    r = _ref(str(spec).strip(), sk.GeometryCount) if re.match(r"^g\d+\.", str(spec).strip(), re.I) else None
    if r and r[1] in (1, 2):
        return r
    try:
        p = units.point(spec)
    except units.UnitError:
        _fail("cannot read corner %r" % spec, "use g1.end or a point x,y near the corner")
    best = None
    for i, g in enumerate(sk.Geometry):
        for pos, q in ((1, getattr(g, "StartPoint", None)), (2, getattr(g, "EndPoint", None))):
            if q is not None and type(g).__name__ != "Circle":
                dd = math.hypot(q.x - p.x, q.y - p.y)
                if best is None or dd < best[0]:
                    best = (dd, i, pos)
    if best is None or best[0] > 1.0:
        _fail("no corner within 1 mm of %s" % spec, "give the corner as g1.end, or a point on it")
    return best[1], best[2]


def _join_ends(sk, first):
    import Sketcher
    ends = []
    for i in range(first, sk.GeometryCount):
        g = sk.Geometry[i]
        if type(g).__name__ in ("LineSegment", "ArcOfCircle"):
            ends += [(i, 1, g.StartPoint), (i, 2, g.EndPoint)]
    n = 0
    used = set()
    for a in range(len(ends)):
        for b in range(a + 1, len(ends)):
            (g1, p1, v1), (g2, p2, v2) = ends[a], ends[b]
            if g1 != g2 and (v1 - v2).Length < 1e-6 and (g2, p2) not in used and (g1, p1) not in used:
                sk.addConstraint(Sketcher.Constraint("Coincident", g1, p1, g2, p2))
                used.add((g2, p2))
                n += 1
    return n


def _sk_geom(e):
    """Edge of an offset result -> Sketcher geometry (lines and circular arcs)."""
    c = e.Curve
    n = type(c).__name__
    if n == "Line":
        return Part.LineSegment(e.Vertexes[0].Point, e.Vertexes[-1].Point)
    if n == "Circle":
        if e.isClosed():
            return Part.Circle(Vector(c.Center.x, c.Center.y, 0), Vector(0, 0, 1), c.Radius)
        u0, u1 = e.ParameterRange
        a, m, b = e.valueAt(u0), e.valueAt((u0 + u1) / 2), e.valueAt(u1)
        arc = Part.Arc(a, m, b).toShape().Curve
        if arc.Axis.z < 0:
            return Part.ArcOfCircle(Part.Arc(b, m, a))
        return Part.ArcOfCircle(Part.Arc(a, m, b))
    _fail("offset made a %s curve" % n, "offset works on lines, arcs and circles")


@tool("sketch_edit", "Change an existing sketch: action=list | dimension set='width=50mm' | delete g2/c5 | trim or "
      "split geo=g3 at=x,y | extend | fillet or chamfer at=g1.end size=3mm | offset | mirror | array | external "
      "(project Pad:Edge5) | construction | validate (close gaps); the body follows")
def sketch_edit(sketch, action="list", geo=None, set=None, at=None, size=None, about=None, spacing=None, count=2,
                rows=1, edge=None, defining=False, join="arc", fix=True):
    import Sketcher
    d = _doc()
    sk, b = _sketch(sketch)
    act = str(action).strip().lower()
    if act not in _SK_ACTIONS:
        _fail("unknown action %r" % action, "use: " + ", ".join(_SK_ACTIONS))
    vol0 = _vol_of(b)
    n0, c0 = sk.GeometryCount, sk.ConstraintCount
    if act == "list":
        return {"id": sk.Label, "summary": "Sketch %s: %d geometry, %d constraints, %d degrees of freedom." % (
            sk.Label, n0, c0, sk.solve() == 0 and sk.DoF),
            "geometry": [_geo_text(sk, i) for i in range(n0)][:60],
            "constraints": [_con_text(sk, i) for i in range(c0)][:80],
            "external": ["e%d %s" % (i + 1, "%s:%s" % (o.Label, s)) for i, (o, s) in enumerate(
                [(o, s) for o, subs in sk.ExternalGeometry for s in subs])][:30]}
    done = ""
    if act == "dimension":
        items = _items_semis(set) if set else []
        if not items:
            _fail("dimension needs set=", "e.g. set='width=50mm; c3=20mm' (names/numbers from action=list)")
        parts = []
        for it in items:
            k, eq, v = it.partition("=")
            if not eq:
                _fail("cannot read %r" % it, "use name=value, e.g. width=50mm or c3=30deg")
            i = _con_id(sk, k)
            c = sk.Constraints[i]
            if c.Type == "Angle":
                val = math.radians(_ang(v, k))
            elif c.Type in ("Distance", "DistanceX", "DistanceY", "Radius", "Diameter"):
                val = _len(v, k, positive=c.Type not in ("DistanceX", "DistanceY"))
            else:
                _fail("c%d is a %s constraint with no value" % (i + 1, c.Type), "pick a dimension (action=list)")
            if not c.Driving:
                _fail("c%d is a reference dimension" % (i + 1), "only driving dimensions can be changed")
            old = _con_text(sk, i)
            try:
                sk.setDatum(i, val)
            except Exception as e:
                _fail("cannot set %s to %s: %s" % (k.strip(), v.strip(), e), "the value does not fit the other "
                      "constraints; change those first or pick a closer value")
            parts.append("%s -> %s" % (old, _con_text(sk, i).split(" ", 2)[-1]))
        done = "set " + "; ".join(parts)
    elif act == "delete":
        toks = _items(geo)
        if not toks:
            _fail("delete needs geo=", "e.g. geo=g3 (geometry) or geo=c5 / geo=width (constraints)")
        gids = [t for t in toks if re.match(r"^g\d+$", t.lower())]
        cids = sorted({_con_id(sk, t) for t in toks if t not in gids}, reverse=True)
        gids = _geo_ids(sk, ",".join(gids)) if gids else []
        for i in cids:
            sk.delConstraint(i)
        if gids:
            sk.delGeometries(gids)
        done = "deleted %d geometry and %d constraints" % (len(gids), len(cids))
    elif act in ("trim", "split"):
        g = _geo_ids(sk, geo)
        if len(g) != 1 or at is None:
            _fail("%s needs one geo= and at=x,y" % act, "e.g. geo=g5 at=20,10 (the point picks the piece/place)")
        p = units.point(at)
        try:
            getattr(sk, act)(g[0], Vector(p.x, p.y, 0))
        except Exception as e:
            _fail("cannot %s g%d at %s: %s" % (act, g[0] + 1, at, e),
                  "the point must lie on that curve (trim: on the piece to remove, between two crossings)")
        done = "%s g%d at %s" % ("trimmed" if act == "trim" else "split", g[0] + 1, _p2t(p))
    elif act == "extend":
        g, pos = _vertex(sk, geo or at or "")
        L = _len(size, "size") if size is not None else _fail("extend needs size=", "e.g. geo=g1.end size=10mm")
        try:
            sk.extend(g, L, pos)
        except Exception as e:
            _fail("cannot extend g%d: %s" % (g + 1, e), "extend works on line and arc ends")
        done = "extended g%d %s by %s" % (g + 1, "start" if pos == 1 else "end", fl(L))
    elif act in ("fillet", "chamfer"):
        g, pos = _vertex(sk, at or geo or "")
        r = _len(size, "size") if size is not None else _fail("%s needs size=" % act, "e.g. at=g1.end size=3mm")
        try:
            sk.fillet(g, pos, r, True, False, act == "chamfer")
        except Exception as e:
            _fail("cannot %s the corner at g%d.%s: %s" % (act, g + 1, "start" if pos == 1 else "end", e),
                  "two lines must meet there and size must fit both lines")
        if sk.GeometryCount == n0:
            _fail("no %s was made at g%d" % (act, g + 1), "pick a corner where two lines meet")
        done = "%s %s at g%d.%s" % (act, fl(r), g + 1, "start" if pos == 1 else "end")
    elif act == "offset":
        gids = _geo_ids(sk, geo)
        dist = _len(size, "size", positive=False) if size is not None else _fail("offset needs size=", "size=2mm")
        if abs(dist) < 1e-9:
            _fail("offset size is 0", "positive = outward (closed) / left (open), negative = the other side")
        jn = {"arc": 0, "round": 0, "sharp": 2, "intersection": 2}.get(str(join).strip().lower())
        if jn is None:
            _fail("join must be arc or sharp", "join=sharp keeps square corners")
        edges = [sk.Geometry[i].toShape() for i in gids]
        try:
            chains = Part.sortEdges(edges)
            if len(chains) != 1:
                raise ValueError("several chains")
            w = Part.Wire(chains[0])
        except Exception:
            _fail("g%s do not form one connected chain" % ",g".join(str(i + 1) for i in gids),
                  "offset one closed outline or one connected chain at a time")
        closed = w.isClosed()
        try:
            res = w.makeOffset2D(dist, jn, False, not closed, False)
            if closed and dist > 0 and Part.Face(Part.Wire(res.Edges)).Area < Part.Face(w).Area:
                res = w.makeOffset2D(-dist, jn, False, False, False)
            elif closed and dist < 0 and Part.Face(Part.Wire(res.Edges)).Area > Part.Face(w).Area:
                res = w.makeOffset2D(dist * -1, jn, False, False, False)
        except Exception as e:
            _fail("offset failed: %s" % e, "use a smaller size (an inward offset must fit inside)")
        first = sk.GeometryCount
        for e in res.Edges:
            sk.addGeometry(_sk_geom(e), False)
        _join_ends(sk, first)
        done = "offset %d curves by %s (%s corners) as g%d-g%d" % (len(gids), fl(abs(dist)), "round" if jn == 0
                                                                   else "sharp", first + 1, sk.GeometryCount)
    elif act == "mirror":
        gids = _geo_ids(sk, geo)
        ax = str(about or "y_axis").strip().lower()
        if ax in ("x_axis", "h_axis", "x"):
            ref = (-1, 0)
        elif ax in ("y_axis", "v_axis", "y"):
            ref = (-2, 0)
        elif ax == "origin":
            ref = (-1, 1)
        else:
            r = _ref(ax, sk.GeometryCount)
            if r is None:
                _fail("cannot read about=%r" % about, "use x_axis, y_axis, origin, a line g3 or a point g3.end")
            ref = (r[0], r[1] or 0)
        try:
            sk.addSymmetric(gids, ref[0], ref[1])
        except Exception as e:
            _fail("mirror failed: %s" % e, "mirror about x_axis, y_axis, origin or another line (not one mirrored)")
        done = "mirrored %d curves about %s as g%d-g%d" % (len(gids), ax, n0 + 1, sk.GeometryCount)
    elif act == "array":
        gids = _geo_ids(sk, geo)
        if spacing is None:
            _fail("array needs spacing='dx,dy'", "e.g. spacing=20,0 count=4 (rows=2 adds rows at right angles)")
        sp = units.point(spacing)
        cols, rws = _num(count, "count", 1, 200, True), _num(rows, "rows", 1, 200, True)
        if cols * rws < 2 or Vector(sp.x, sp.y, 0).Length < 1e-6:
            _fail("array needs at least 2 copies and a non-zero spacing", "e.g. spacing=20,0 count=4")
        try:
            if rws == 1:
                for k in range(1, cols):
                    sk.addCopy(gids, Vector(sp.x * k, sp.y * k, 0), False)
            else:
                sk.addRectangularArray(gids, Vector(sp.x, sp.y, 0), False, cols, rws, False, 1.0)
        except Exception as e:
            _fail("array failed: %s" % e, "check spacing and counts")
        done = "array %d x %d of %d curves every %s, %s" % (cols, rws, len(gids), fl(sp.x), fl(sp.y))
    elif act == "external":
        if not edge:
            _fail("external needs edge=", "e.g. edge=Pad:Edge5 or edge=Pad:top (all edges of that face)")
        o, subn, s = _sub(edge, "any")
        subs = ["Edge%d" % (i + 1) for i, x in enumerate(_shape(o).Edges) if any(x.isSame(y) for y in s.Edges)] \
            if subn.startswith("Face") else [subn]
        e0 = sum(len(x) for _o, x in sk.ExternalGeometry)
        try:
            for sname in subs:
                sk.addExternal(o.Name, sname, _bool(defining, "defining"), False)
        except Exception as e:
            _fail("cannot project %s: %s" % (edge, e), "the object must be in the same body as the sketch (or "
                  "bring it over with reference_geometry first)")
        e1 = sum(len(x) for _o, x in sk.ExternalGeometry)
        done = "projected %d edge(s) of %s as e%d-e%d" % (len(subs), o.Label, e0 + 1, e1)
    elif act == "construction":
        gids = _geo_ids(sk, geo)
        for i in gids:
            sk.toggleConstruction(i)
        done = "toggled construction on g%s" % ",g".join(str(i + 1) for i in gids)
    elif act == "validate":
        deg = sk.removeDegeneratedGeometries(1e-6) if _bool(fix, "fix") else 0
        miss = sk.detectMissingPointOnPointConstraints(0.1)
        if miss and _bool(fix, "fix"):
            sk.makeMissingPointOnPointCoincident(True)
        sk.solve()
        red = list(sk.RedundantConstraints)
        if red and _bool(fix, "fix"):
            sk.autoRemoveRedundants(True)
        sk.solve()
        d.recompute()
        opens = _open_ends(sk)
        done = "%d gaps %s, %d degenerate curves removed, %d redundant constraints %s, %d open ends left" % (
            miss, "closed" if _bool(fix, "fix") else "found", deg, len(red), "removed" if _bool(fix, "fix") else
            "found", opens)
    rc = sk.solve()
    for what in ("Conflicting", "Malformed"):
        lst = list(getattr(sk, what + "Constraints", []) or [])
        if lst:
            _fail("the edit left %s constraints: %s" % (what.lower(), ", ".join("c%d" % i for i in lst)),
                  "delete or change one of them (sketch_edit action=delete geo=c%d)" % lst[0])
    if rc != 0:
        _fail("the sketch did not solve after the edit (code %d)" % rc, "pick a value closer to the current one")
    d.recompute()
    bad = [f.Label for f in b.Group if "Invalid" in f.State or "Error" in f.State]
    if bad:
        _fail("the edit broke %s" % ", ".join(bad[:4]), "the profile may be open or self-crossing now; it was undone")
    vol1 = _vol_of(b)
    closed = bool(sk.Shape.Wires) and all(w.isClosed() for w in sk.Shape.Wires)
    return {"id": sk.Label, "summary": "Sketch %s: %s; now %d geometry, %d constraints, %d DoF, %s; body %s "
            "volume %s%s." % (sk.Label, done, sk.GeometryCount, sk.ConstraintCount, sk.DoF,
                              "closed" if closed else "open", b.Label, _vol(vol1), "" if abs(vol1 - vol0) < 1e-6 else " (was %s)" % _vol(vol0)),
            "dof": sk.DoF, "volume_mm3": round(vol1, 3), "geometry_added": sk.GeometryCount - n0,
            "constraints_added": sk.ConstraintCount - c0}


def _open_ends(sk):
    cnt = {}
    for e in sk.Shape.Edges:
        if e.isClosed():
            continue
        for v in e.Vertexes:
            k = (round(v.X, 4), round(v.Y, 4), round(v.Z, 4))
            cnt[k] = cnt.get(k, 0) + 1
    return sum(1 for v in cnt.values() if v == 1)


DOCS["sketch_edit"] = {
    "sketch": "label of the sketch to change",
    "action": "list (geometry g1.., constraints c1.., projected e1..) | dimension (set=) | delete (geo=) | trim / "
              "split (geo= at=) | extend (geo=g1.end size=) | fillet / chamfer (at= size=) | offset (geo= size= "
              "join=) | mirror (geo= about=) | array (geo= spacing= count= rows=) | external (edge= defining=) | "
              "construction (geo=) | validate (fix=)",
    "geo": "geometry g1,g3 (list shows numbers); delete also takes constraints c5 or dimension names; extend takes "
           "an end like g1.end",
    "set": "dimension: 'name=value; c3=value' with units (width=50mm; c7=30deg); names are the @names given in sketch",
    "at": "trim/split: point x,y on the curve (trim removes the piece it is on); fillet/chamfer: corner as g1.end "
          "or a point x,y at the corner",
    "size": "fillet radius, chamfer setback, offset distance (positive = outward for a closed outline, left for an "
            "open chain), or extend length (units ok)",
    "about": "mirror line: x_axis, y_axis (default), origin, a sketch line g3 or a point g3.end",
    "spacing": "array step 'dx,dy' between copies (units ok)",
    "count": "array copies along spacing, original included (default 2)",
    "rows": "array rows at right angles to spacing, same step (default 1)",
    "edge": "external: Obj:EdgeN or Obj:top (every edge of that face), projected into the sketch as e1, e2 ...",
    "defining": "external: true makes projected edges real profile edges (default false = construction-like)",
    "join": "offset corners: arc (round, default) or sharp",
    "fix": "validate: true closes gaps under 0.1 mm, drops degenerate curves and redundant constraints",
    "example": "sketch_edit sketch=Base action=dimension set='width=50mm' ; sketch_edit sketch=Base action=fillet "
               "at=g1.end size=3mm ; sketch_edit sketch=Base action=offset geo=g1,g2,g3,g4 size=2mm join=sharp",
}


# ==================================================================================================== config_table
def _sheet(label):
    d = _doc()
    hits = [o for o in d.getObjectsByLabel(str(label).strip()) if o.TypeId == "Spreadsheet::Sheet"]
    return hits[0] if hits else None


def _conf_rows(sh):
    """[(name, row)] of an existing configuration table (names in column A from row 2)."""
    out, r = [], 2
    while sh.getContents("A%d" % r):
        out.append((str(sh.get("A%d" % r)), r))
        r += 1
    return out


def _conf_params(sh):
    out, c = [], 1
    while c < 27:
        col = chr(ord("A") + c)
        a = sh.getAlias("%s1" % col)
        if not a:
            break
        out.append((a, col))
        c += 1
    return out


def _parse_configs(text):
    confs = []
    for chunk in _items_semis(text):
        nm, colon, rest = chunk.partition(":")
        nm = nm.strip()
        if not colon or not nm or not rest.strip():
            _fail("cannot read configuration %r" % chunk, "use 'S: length=40mm, width=20mm; M: length=60mm, ...'")
        if not re.match(r"^[A-Za-z0-9_\-. ]+$", nm) or re.match(r"^-?\d+(\.\d+)?$", nm):
            _fail("configuration name %r must be a word" % nm, "e.g. S, M, Large, 2-cell (not a bare number)")
        vals = {}
        for kv in [x.strip() for x in rest.split(",") if x.strip()]:
            k, eq, v = kv.partition("=")
            k = k.strip()
            if not eq or not v.strip():
                _fail("cannot read %r in %s" % (kv, nm), "use name=value, e.g. length=40mm")
            if not _ALIAS.match(k) or re.match(r"^[A-Za-z]{1,2}\d+$", k):
                _fail("parameter name %r is not allowed" % k, "use a word like length or cells")
            vals[k] = _cell_value(v)
        confs.append((nm, vals))
    if len(confs) < 2:
        _fail("give at least 2 configurations", "e.g. configs='S: length=40mm; M: length=60mm'")
    names = [n for n, _v in confs]
    if len(set(names)) != len(names):
        _fail("a configuration name is used twice", "names: " + ", ".join(names))
    keys = list(confs[0][1])
    for n, v in confs:
        if sorted(v) != sorted(keys):
            _fail("configuration %s has parameters %s, not %s" % (n, ", ".join(sorted(v)), ", ".join(sorted(keys))),
                  "every configuration lists the same parameters")
    if len(keys) > 25:
        _fail("too many parameters (%d)" % len(keys), "up to 25 per table")
    return confs, keys


def _solids_state(d):
    return {o.Label: round(o.Shape.Volume, 3) for o in _parts(d) if not _shape(o).isNull()}


@tool("config_table", "Configurations / design table (SolidWorks-style): action=define configs='S: length=40mm, "
      "width=20mm; M: ...' links to the Params sheet | activate name=M | list | export (one STEP/STL per variant)")
def config_table(action="list", configs=None, name=None, sheet="Configs", params="Params", folder=None,
                 format="step", refs=None):
    d = _doc()
    act = str(action).strip().lower()
    if act not in ("define", "activate", "list", "export"):
        _fail("unknown action %r" % action, "use define, activate, list or export")
    lab = str(sheet).strip()
    sh = _sheet(lab)
    if act == "define":
        confs, keys = _parse_configs(configs)
        if not _ALIAS.match(lab):
            _fail("sheet name %r must be a plain word" % lab, "e.g. sheet=Configs")
        if sh is None and d.getObjectsByLabel(lab):
            _fail("%s is already used by another object" % lab, "pick another sheet name")
        psh = _sheet(params) if params else None
        linked = [k for k in keys if psh is not None and psh.getCellFromAlias(k)]
        # try every variant on the model first: a new spreadsheet must never be rolled back (FreeCAD 1.1.4 crash)
        vols = {}
        if linked:
            old = {k: psh.getContents(psh.getCellFromAlias(k)) for k in linked}
            bad0, st0 = _broken(d), _solids_state(d)
            for n, vals in confs:
                for k in linked:
                    psh.set(psh.getCellFromAlias(k), vals[k])
                d.recompute()
                st = _solids_state(d)
                nb = [x for x in _broken(d) if x not in bad0] + [k for k, v in st0.items() if v > 0 and
                                                                 st.get(k, 0) <= 1e-6]
                if nb:
                    for k in linked:
                        psh.set(psh.getCellFromAlias(k), old[k])
                    d.recompute()
                    _fail("configuration %s breaks %s" % (n, ", ".join(nb[:4])), "change its values so the model "
                          "still builds (e.g. holes must stay inside the plate)")
                vols[n] = sum(_solids_state(d).values())
        if sh is None:
            sh = d.addObject("Spreadsheet::Sheet", lab)
            _label(sh, lab, lab)
        else:
            for path, _e in list(sh.ExpressionEngine):
                if path.startswith(".cells.Bind") or path.startswith("Configuration"):
                    sh.setExpression(path, None)
            sh.clearAll()
        for c, k in enumerate(keys):
            col = chr(ord("B") + c)
            sh.set("%s1" % col, confs[0][1][k])
            sh.setAlias("%s1" % col, k)
            for r, (n, vals) in enumerate(confs):
                sh.set("%s%d" % (col, r + 2), vals[k])
        for r, (n, _v) in enumerate(confs):
            sh.set("A%d" % (r + 2), n)
        last = chr(ord("B") + len(keys) - 1)
        if "Configuration" not in sh.PropertiesList:
            sh.addProperty("App::PropertyEnumeration", "Configuration", "ConfTable", "Active configuration")
        sh.setExpression("Configuration.Enum", "%s.cells[<<A2:A%d>>]" % (sh.Name, len(confs) + 1))
        d.recompute()
        sh.set("A1", "=hiddenref(%s.Configuration.String)" % sh.Name)
        sh.setExpression(".cells.Bind.B1.%s1" % last, "tuple(.cells, <<B>> + str(hiddenref(%s.Configuration)+2), "
                         "<<%s>> + str(hiddenref(%s.Configuration)+2))" % (sh.Name, last, sh.Name))
        if confs[0][0] in (sh.getEnumerationsOfProperty("Configuration") or []):
            sh.Configuration = confs[0][0]
        else:
            sh.Configuration = 0
        for k in linked:
            psh.set(psh.getCellFromAlias(k), "=%s.%s" % (sh.Name, k))
        d.recompute()
        vtxt = (" Total solid volume per variant: %s." % ", ".join("%s %s" % (n, _vol(v)) for n, v in vols.items())
                ) if vols else ""
        return {"id": sh.Label, "configs": [n for n, _v in confs], "params": keys, "linked": linked,
                "summary": "Configuration table %s: %d variants (%s) x %d parameters (%s); %s; active %s.%s" % (
                    sh.Label, len(confs), ", ".join(n for n, _v in confs), len(keys), ", ".join(keys),
                    ("drives %s.%s" % (psh.Label, ", ".join(linked))) if linked else
                    "bind the model with params bind='Pad.Length = %s.%s'" % (sh.Name, keys[0]), confs[0][0], vtxt)}
    if sh is None or "Configuration" not in sh.PropertiesList:
        _fail("no configuration table %r" % lab, "make one: config_table action=define configs='S: length=40mm; "
              "M: length=60mm'")
    rows = _conf_rows(sh)
    names = [n for n, _r in rows]
    pars = _conf_params(sh)
    if act == "list":
        tab = {n: {a: sh.getContents("%s%d" % (col, r)) for a, col in pars} for n, r in rows}
        return {"id": sh.Label, "active": sh.Configuration, "configs": tab, "summary": "%s: %d variants (%s), "
                "active %s; parameters %s." % (sh.Label, len(rows), ", ".join(names), sh.Configuration,
                                               ", ".join(a for a, _c in pars))}
    if act == "activate":
        if name is None or str(name).strip() not in names:
            _fail("unknown configuration %r" % name, "configurations: " + ", ".join(names))
        before = _solids_state(d)
        sh.Configuration = str(name).strip()
        d.recompute()
        after = _solids_state(d)
        ch = ["%s %s" % (k, _vol(v)) for k, v in after.items() if abs(v - before.get(k, -1)) > 1e-6]
        vals = {a: _show(sh.get(a)) for a, _c in pars}
        return {"id": sh.Label, "active": sh.Configuration, "values": vals, "summary": "Configuration %s active: "
                "%s; %s." % (sh.Configuration, ", ".join("%s=%s" % kv for kv in vals.items()),
                             ("changed " + ", ".join(ch[:8])) if ch else "no solid changed")}
    fmt = str(format).strip().lower()
    if fmt not in ("step", "stl"):
        _fail("format must be step or stl", "format=step")
    objs = [_solid(x)[0] for x in _items(refs)] if refs else _parts(d)
    if not objs:
        _fail("no solids to export", "give refs=Body")
    out = folder or (os.path.dirname(d.FileName) if d.FileName else tempfile.gettempdir())
    try:
        os.makedirs(out, exist_ok=True)
    except OSError as e:
        _fail("cannot use folder %s: %s" % (out, e), "give folder= a writable path")
    keep = sh.Configuration
    files = []
    try:
        for n in names:
            sh.Configuration = n
            d.recompute()
            p = os.path.join(out, "%s_%s.%s" % (re.sub(r"\W+", "_", d.Label), re.sub(r"\W+", "_", n), fmt))
            if fmt == "step":
                import Import
                Import.export(objs, p)
            else:
                import Mesh
                Mesh.export(objs, p)
            files.append(p)
    finally:
        sh.Configuration = keep
        d.recompute()
    return {"id": sh.Label, "files": files, "summary": "Exported %d variants of %s as %s to %s." % (
        len(files), ", ".join(o.Label for o in objs[:4]), fmt.upper(), out)}


def _show(q):
    if hasattr(q, "Value") and hasattr(q, "Unit"):
        u = str(q.Unit)
        if "Length" in u or u.startswith("Unit: mm ("):
            return fl(q.Value)
        if "Angle" in u:
            return "%g deg" % q.Value
        return q.UserString
    return "%g" % q if isinstance(q, float) else str(q)


DOCS["config_table"] = {
    "action": "define (make/replace the table) | activate (switch variant) | list | export (one file per variant)",
    "configs": "define: 'Name: param=value, param=value; Name2: ...' - every variant lists the same parameters; "
               "values may carry units (40mm, 30deg) or be plain numbers",
    "name": "activate: the variant to switch to, e.g. M",
    "sheet": "label of the configuration spreadsheet (default Configs); its Configuration property switches the "
             "variant in the GUI too",
    "params": "parameters sheet (from the params tool, default Params) whose cells with the same names get linked "
              "to the table, so the model follows the active variant; every variant is test-built first",
    "folder": "export: output folder (default next to the model, else the temp folder)",
    "format": "export: step (default) or stl",
    "refs": "export: solids to write (default every visible top-level solid)",
    "example": "params set='length=40mm; width=20mm' ; params bind='Pad.Length = Params.length' ; config_table "
               "action=define configs='S: length=30mm, width=15mm; M: length=40mm, width=20mm; L: length=60mm, "
               "width=30mm' ; config_table action=activate name=L",
}


# ==================================================================================================== BOM, part info
_CONTAINERS = ("App::DocumentObjectGroup", "App::Part", "App::Origin", "Assembly::AssemblyObject",
               "Assembly::JointGroup", "App::LinkGroup", "Assembly::BomGroup", "Assembly::ViewGroup")
_INFO = (("part_number", "PartNumber"), ("description", "PartDescription"), ("vendor", "PartVendor"),
         ("cost", "PartCost"), ("finish", "PartFinish"))


def _parts(d, root=None):
    """Leaf solid parts: bodies, Part features, fasteners, links; not the inputs of booleans/fillets."""
    if root is not None:
        pool, seen = [], set()

        def walk(o):
            if o.Name in seen:
                return
            seen.add(o.Name)
            pool.append(o)
            for c in getattr(o, "Group", []) or []:
                walk(c)
        walk(root)
    else:
        pool = list(d.Objects)
    out = []
    for o in pool:
        if o.TypeId in _CONTAINERS or o.TypeId.startswith("Sketcher::") or (
                o.TypeId.startswith("PartDesign::") and o.TypeId != "PartDesign::Body"):
            continue
        sh = _shape(o)
        if sh is None or sh.isNull() or not sh.Solids:
            continue
        if any(_consumes(p, o) for p in o.InList):
            continue
        if root is None and not o.Visibility and not any(p.TypeId in _CONTAINERS[3:] for p in o.InList):
            continue
        out.append(o)
    return out


def _consumes(p, o):
    """True when p turns o into something else (boolean, fillet, body base); joints, views, binders don't."""
    if p.TypeId in _CONTAINERS or "Binder" in p.TypeId or p.TypeId.startswith("App::Link"):
        return False
    if o in (getattr(p, "Group", None) or []) or p in (getattr(o, "Group", None) or []):
        return False
    sh = getattr(p, "Shape", None)
    return sh is not None and not sh.isNull() and bool(sh.Solids)


def _info(o):
    return {k: getattr(o, p) for k, p in _INFO if p in o.PropertiesList and str(getattr(o, p))}


def _fastener_name(o):
    t = getattr(o, "Type", None)
    if not (t and "Diameter" in o.PropertiesList and hasattr(o, "Proxy")):
        return None
    dia = str(o.Diameter)
    ln = ""
    if "Length" in o.PropertiesList:
        L = o.Length
        if str(L) == "Custom" and "LengthCustom" in o.PropertiesList:
            L = o.LengthCustom.Value
        ln = "x%s" % (("%g" % L.Value) if hasattr(L, "Value") else str(L).replace(" mm", ""))
    return "%s %s%s" % (t, dia.replace(" ", ""), ln)


@tool("assembly_bom", "Bill of materials of an assembly or the whole model: every part and fastener grouped with "
      "quantity, size, material, mass, part number and cost; writes a CSV, sheet=BOM also makes a spreadsheet")
def assembly_bom(ref=None, csv=None, sheet=None):
    d = _doc()
    root = _obj(ref) if ref else None
    parts = _parts(d, root)
    if not parts:
        _fail("no solid parts found%s" % (" in %s" % root.Label if root else ""),
              "model some parts first, or give ref=<assembly or group>")
    if sheet and (not _ALIAS.match(str(sheet).strip()) or (_sheet(sheet) is None and d.getObjectsByLabel(sheet))):
        _fail("cannot use %r as the BOM sheet name" % sheet, "give a plain unused word, e.g. sheet=BOM")
    groups = {}
    for o in parts:
        sh = _shape(o)
        info = _info(o)
        fn = _fastener_name(o)
        bb = sh.BoundBox
        dims = sorted((bb.XLength, bb.YLength, bb.ZLength), reverse=True)
        if fn:
            key, name = ("F", fn), fn
        elif info.get("part_number"):
            key, name = ("P", info["part_number"]), re.sub(r"[-_ ]?\d+$", "", o.Label) or o.Label
        else:
            base = re.sub(r"([-_ ]?\d+|\s\(\d+\))$", "", o.Label) or o.Label
            key = ("S", base, round(sh.Volume, 1), tuple(round(x, 1) for x in dims))
            name = base
        rho, mat = _density_of(o)
        g = groups.setdefault(key, {"name": name, "qty": 0, "labels": [], "size": " x ".join(fl(x) for x in dims),
                                    "volume_mm3": round(sh.Volume, 2), "material": mat or "",
                                    "mass_kg": round(sh.Volume * 1e-9 * rho, 6) if rho else None,
                                    "kind": "fastener" if fn else "part"})
        g["qty"] += 1
        g["labels"].append(o.Label)
        for k, v in info.items():
            g.setdefault(k, v)
    rows = sorted(groups.values(), key=lambda r: (r["kind"] == "fastener", r["name"].lower()))
    tot_mass, mass_ok, tot_cost = 0.0, True, 0.0
    for i, r in enumerate(rows):
        r["item"] = i + 1
        if r["mass_kg"] is None:
            mass_ok = False
        else:
            tot_mass += r["mass_kg"] * r["qty"]
        try:
            tot_cost += float(str(r.get("cost", "0")).strip() or 0) * r["qty"]
        except ValueError:
            pass
    cols = ["item", "name", "qty", "part_number", "description", "size", "material", "mass_kg", "vendor", "cost",
            "finish", "labels"]
    path = csv or os.path.join(os.path.dirname(d.FileName) if d.FileName else tempfile.gettempdir(),
                               "%s_BOM.csv" % re.sub(r"\W+", "_", d.Label))
    try:
        with open(path, "w", newline="") as f:
            w = _csv.writer(f)
            w.writerow(cols)
            for r in rows:
                w.writerow([";".join(r[c]) if c == "labels" else ("" if r.get(c) is None else r.get(c, ""))
                            for c in cols])
    except OSError as e:
        _fail("cannot write %s: %s" % (path, e), "give csv= a writable path")
    if sheet:
        s = _sheet(sheet)
        if s is None:
            s = d.addObject("Spreadsheet::Sheet", str(sheet).strip())
            _label(s, sheet, sheet)
        else:
            s.clearAll()
        for c, h in enumerate(cols[:-1]):
            s.set("%s1" % chr(65 + c), h)
            for r, row in enumerate(rows):
                v = row.get(h)
                s.set("%s%d" % (chr(65 + c), r + 2), "" if v is None else "'%s" % v if isinstance(v, str) else
                      repr(v))
    nparts = sum(r["qty"] for r in rows if r["kind"] == "part")
    nfast = sum(r["qty"] for r in rows if r["kind"] == "fastener")
    return {"id": sheet or (root.Label if root else d.Label), "csv": path, "rows": [
        {k: r.get(k) for k in cols if r.get(k) not in (None, "")} for r in rows[:40]],
        "summary": "BOM of %s: %d line items, %d parts + %d fasteners%s%s; CSV %s%s." % (
            root.Label if root else "the model", len(rows), nparts, nfast,
            (", total mass %s" % _mass(tot_mass)) if mass_ok else ", mass incomplete (set material on every part)",
            (", total cost %.2f" % tot_cost) if tot_cost else "", path, (", sheet %s" % sheet) if sheet else "")}


DOCS["assembly_bom"] = {
    "ref": "assembly, App::Part or group to list (default: every visible top-level solid in the model); parts "
           "inside it are found recursively",
    "csv": "CSV path (default <model>_BOM.csv next to the saved model, else the temp folder)",
    "sheet": "also write the table into a spreadsheet with this label (e.g. BOM)",
    "example": "assembly_bom ref=Assembly sheet=BOM",
}


@tool("part_info", "Custom part properties used by BOMs and title blocks: part_number, description, vendor, cost, "
      "finish on a part (no values = read them back)")
def part_info(ref, part_number=None, description=None, vendor=None, cost=None, finish=None, clear=False):
    o = _obj(ref)
    if _shape(o) is None:
        _fail("%s is not a part" % o.Label, "give a solid part, body or fastener")
    given = {"part_number": part_number, "description": description, "vendor": vendor, "cost": cost,
             "finish": finish}
    if cost is not None:
        m = re.match(r"^\s*[^\d\-.]{0,3}\s*(-?\d+(?:\.\d+)?)\s*[A-Za-z]{0,3}\s*$", str(cost))
        if not m or float(m.group(1)) < 0:
            _fail("cannot read cost %r" % cost, "give a number like 12.50 (currency signs are dropped)")
        given["cost"] = "%g" % float(m.group(1))
    if _bool(clear, "clear"):
        for _k, p in _INFO:
            if p in o.PropertiesList:
                o.removeProperty(p)
    changed = []
    for k, p in _INFO:
        v = given[k]
        if v is None:
            continue
        if p not in o.PropertiesList:
            o.addProperty("App::PropertyString", p, "PartInfo", k.replace("_", " "))
        setattr(o, p, str(v).strip())
        changed.append(k)
    info = _info(o)
    return {"id": o.Label, "info": info, "summary": "%s: %s%s." % (
        o.Label, ", ".join("%s %s" % (k.replace("_", " "), v) for k, v in info.items()) or "no part info",
        "" if changed or _bool(clear, "clear") else " (unchanged)")}


DOCS["part_info"] = {
    "ref": "part label (body, solid, fastener)",
    "part_number": "part number text, e.g. BRK-001 (identical part numbers count as one BOM line)",
    "description": "short description, e.g. 'Motor mount bracket'",
    "vendor": "supplier name",
    "cost": "unit cost as a number (12.50; a currency sign is ignored); assembly_bom totals it",
    "finish": "surface finish / colour, e.g. 'black anodised'",
    "clear": "true removes all part info first",
    "example": "part_info ref=Bracket part_number=BRK-001 description='Motor mount' vendor=Acme cost=4.20 "
               "finish='black anodised'",
}


# ==================================================================================================== enclosure
_SCREW = {"M2": (1.6, 2.4), "M2.5": (2.0, 2.9), "M3": (2.5, 3.4), "M4": (3.3, 4.5), "M5": (4.2, 5.5)}
_SIDES = ("front", "back", "left", "right")


def _solids_under(o):
    out, seen = [], set()

    def walk(x):
        if x.Name in seen:
            return
        seen.add(x.Name)
        kids = getattr(x, "Group", None)
        if kids and x.TypeId in _CONTAINERS:
            for c in kids:
                walk(c)
            return
        sh = _shape(x)
        if sh is not None and not sh.isNull() and sh.Solids:
            out.append(x)
    walk(o)
    return out


def _board_holes(sh, parts=()):
    """Round through-holes in the board solid big enough for a screw (no pad or lead in them)."""
    pts = []
    bb = sh.BoundBox
    for e in sh.Edges:
        c = e.Curve
        if type(c).__name__ != "Circle" or abs(abs(c.Axis.z) - 1) > 1e-6 or c.Radius > 4 or \
                e.Length < 2 * math.pi * c.Radius * 0.99:
            continue
        p = c.Center
        if not (bb.XMin + c.Radius < p.x < bb.XMax - c.Radius and bb.YMin + c.Radius < p.y < bb.YMax - c.Radius):
            continue
        if c.Radius < 0.95 or sh.isInside(Vector(p.x, p.y, (bb.ZMin + bb.ZMax) / 2), 1e-6, True):
            continue  # vias and lead holes are smaller than an M2 clearance hole
        if any(q.XMin < p.x < q.XMax and q.YMin < p.y < q.YMax for q in parts):
            continue  # a pad or a lead sits in it
        if not any(abs(p.x - q.x) < 0.01 and abs(p.y - q.y) < 0.01 for q, _r in pts):
            pts.append((Vector(p.x, p.y, 0), c.Radius))
    return pts


_CONN_RE = re.compile(r"usb|xt\d|jst|pinheader|pinsocket|connector|conn_|barrel|jack|switch|button|terminalblock|"
                      r"molex|header", re.I)
_CONN_REF = re.compile(r"^(J|P|CN|SW|USB|XT|JST|K)\d+$", re.I)
_LED_REF = re.compile(r"^(D|LED)\d+$", re.I)
_NOT_PART = ("board", "copper", "trace", "vias", "pour", "silkscreen", "sch", "keepout", "zone")


def _board_data(root):
    """(group, board dict) when root is, holds or sits in a PCB group made by pcb/kicad_board, else (None, None)."""
    import json
    from .elec2 import KEY
    seen, todo = set(), [root] + [x for x in getattr(root, "InList", []) if x.TypeId in _CONTAINERS]
    while todo:
        o = todo.pop(0)
        if o.Name in seen:
            continue
        seen.add(o.Name)
        if KEY in o.PropertiesList and getattr(o, KEY, ""):
            try:
                return o, json.loads(getattr(o, KEY))
            except ValueError:
                return None, None
        if o.TypeId in _CONTAINERS:
            todo += list(getattr(o, "Group", []) or [])
    return None, None


def _part_kind(ref, info, label):
    """'connector', 'led' or None for one placed part (board data when there is some, else its label)."""
    text = " ".join(str((info or {}).get(k, "")) for k in ("type", "fid", "pkg", "value")) + " " + label
    typ = str((info or {}).get("type", "")).lower()
    if typ == "led" or (_LED_REF.match(ref) and "led" in text.lower()):
        return "led"
    if typ in ("connector", "switch", "button", "usb", "jack") or _CONN_REF.match(ref) or _CONN_RE.search(text):
        return "connector"
    return None


def _mount_holes(board, dx, dy):
    """Mounting holes from board data: the stored hole list plus MountingHole / NPTH-only footprints."""
    from .elec2 import abs_pads
    pts = [(Vector(x + dx, y + dy, 0), dia / 2) for x, y, dia in board.get("holes", [])]
    pads = abs_pads(board)
    for ref, p in board.get("parts", {}).items():
        mine = [q for q in pads if q["ref"] == ref]
        mh = "mountinghole" in (str(p.get("fid", "")) + str(p.get("pkg", ""))).lower()
        if mine and (mh or all(q["np"] for q in mine)):
            q = max(mine, key=lambda q: q["drill"] or max(q["w"], q["h"]))
            if mh or q["drill"] >= 2.0:
                pts.append((Vector(p["x"] + dx, p["y"] + dy, 0), (q["drill"] or max(q["w"], q["h"])) / 2))
    out = []
    for p, r in pts:
        if not any(abs(p.x - q.x) < 0.01 and abs(p.y - q.y) < 0.01 for q, _r in out):
            out.append((p, r))
    return out


def _cutout_box(side, u0, u1, z0, z1, xo0, yo0, xo1, yo1, xi0, yi0, xi1, yi1):
    if side == "front":
        return _box(u0, yo0 - 1, z0, u1, yi0 + 1, z1)
    if side == "back":
        return _box(u0, yi1 - 1, z0, u1, yo1 + 1, z1)
    if side == "left":
        return _box(xo0 - 1, u0, z0, xi0 + 1, u1, z1)
    return _box(xi1 - 1, u0, z0, xo1 + 1, u1, z1)


@tool("enclosure", "Box + lid around a PCB (pcb=<board or group>) or a size: wall, floor, clearance, standoffs at "
      "the board's mounting holes, wall cutouts for connectors at the board edge (plus cutouts=), lid openings over "
      "tall connectors and LEDs (lid_holes=auto|none), vents, lid=screw|snap|none")
def enclosure(pcb=None, size=None, wall="2mm", floor="2mm", clearance="1mm", height=None, standoff="5mm",
              boss="6mm", screw="M3", holes=None, cutouts=None, vents="none", lid="screw", lip="3mm", name=None,
              lid_holes="auto"):
    d = _doc()
    W, F, C, S, B = (_len(wall, "wall"), _len(floor, "floor"), _len(clearance, "clearance", zero=True),
                     _len(standoff, "standoff"), _len(boss, "boss"))
    sz = str(screw).strip().upper()
    if sz not in _SCREW:
        _fail("unknown screw %r" % screw, "use " + ", ".join(_SCREW))
    pilot, clear = _SCREW[sz]
    if B < pilot + 1.6:
        _fail("boss %s is too thin for an %s pilot hole" % (fl(B), sz), "boss at least %s" % fl(pilot + 1.6))
    lk = str(lid).strip().lower()
    if lk not in ("screw", "snap", "none"):
        _fail("lid must be screw, snap or none", "lid=screw puts screw posts in the corners")
    vk = str(vents).strip().lower()
    if vk not in ("none", "top", "sides", "both"):
        _fail("vents must be none, top, sides or both", "vents=top cuts slots in the lid")
    if lk == "none" and vk in ("top", "both"):
        _fail("top vents need a lid", "use vents=sides or a lid")
    lh = str(lid_holes).strip().lower()
    if lh not in ("auto", "none"):
        _fail("lid_holes must be auto or none", "auto opens the lid over tall connectors and LEDs")
    M = 1.0  # air between the lid (and a snap lid's lip) and every part under it
    edge_parts, others, parts = [], [], {}
    if pcb:
        root = _obj(pcb)
        sols = _solids_under(root)
        if not sols:
            _fail("%s has no solids" % root.Label, "give the PCB board or its group")
        board = max(sols, key=lambda o: _shape(o).BoundBox.XLength * _shape(o).BoundBox.YLength)
        bsh = _shape(board)
        bb = bsh.BoundBox
        if bb.ZLength > 6:
            _fail("%s is %s thick: not a flat board" % (board.Label, fl(bb.ZLength)), "give the PCB (lying flat)")
        bx0, by0, bx1, by1, bz0, bz1 = bb.XMin, bb.YMin, bb.XMax, bb.YMax, bb.ZMin, bb.ZMax
        top = max(_shape(o).BoundBox.ZMax for o in sols)
        others = [o for o in sols if o is not board]
        _g, bdata = _board_data(root)
        info = (bdata or {}).get("parts", {})
        for o in others:  # placed parts by reference: "J1 PinHeader...", "J1 leads"; copper and pours are not parts
            ref = o.Label.split()[0] if o.Label.split() else ""
            if ref.lower() in _NOT_PART or (bdata is not None and ref not in info):
                continue
            k = _part_kind(ref, info.get(ref), o.Label)
            e = parts.setdefault(ref, {"kind": k, "objs": [], "bb": FreeCAD.BoundBox()})
            e["objs"].append(o)
            e["bb"].add(_shape(o).BoundBox)
        if bdata is not None:
            ol = bdata.get("outline") or [[0, 0]]
            hp = [p for p, _r in _mount_holes(bdata, bx0 - min(q[0] for q in ol), by0 - min(q[1] for q in ol))]
        else:
            pads = [sd.BoundBox for o in others if (o.Label.split() or [""])[0].lower() not in
                    ("pour", "silkscreen", "trace", "zone", "keepout") for sd in (_shape(o).Solids or [_shape(o)])]
            hp = [p for p, _r in _board_holes(bsh, pads)]
        for ref, e in sorted(parts.items()):
            q = e["bb"]
            gaps = {"front": q.YMin - by0, "back": by1 - q.YMax, "left": q.XMin - bx0, "right": bx1 - q.XMax}
            side, gap = min(gaps.items(), key=lambda kv: kv[1])
            e["edge"] = side if e["kind"] == "connector" and gap < 1.0 else None
            if e["edge"]:
                edge_parts.append((ref, side, q))
        what = "PCB %s (%s x %s)" % (board.Label, fl(bx1 - bx0), fl(by1 - by0))
    else:
        if not size:
            _fail("give pcb=<board or group> or size='LxW[xH]'", "e.g. size=60x40x15 (board 60x40, parts 15 high)")
        dims = [x for x in re.split(r"\s*[x*]\s*", str(size).strip().lower()) if x]
        if len(dims) not in (2, 3):
            _fail("cannot read size %r" % size, "size='60x40' or '60x40x15mm' (board L x W [x part height])")
        L, Wb = _len(dims[0], "size"), _len(dims[1], "size")
        ph = _len(dims[2], "size") if len(dims) == 3 else 15.0
        bx0, by0, bx1, by1, bz0, bz1 = 0.0, 0.0, L, Wb, S, S + 1.6
        top = bz1 + ph
        hp = []
        what = "board %s x %s" % (fl(L), fl(Wb))
    if holes:
        hp = [Vector(p.x + bx0, p.y + by0, 0) for p in (_pt3(x, "holes") for x in _items_semis(holes))]
    elif not hp:
        hp = [Vector(x, y, 0) for x in (bx0 + 3.5, bx1 - 3.5) for y in (by0 + 3.5, by1 - 3.5)]
    for p in hp:
        if not (bx0 <= p.x <= bx1 and by0 <= p.y <= by1):
            _fail("hole %s is off the board" % _pt(p), "holes are 'x,y' from the board's lower-left corner")
    zf = bz0 - S
    extra = B if lk == "screw" else 0.0
    xi0, yi0, xi1, yi1 = bx0 - C - extra, by0 - C - extra, bx1 + C + extra, by1 + C + extra
    openings = []  # (ref, kind, bound box): what the lid opens over
    if lk != "none" and lh == "auto":
        for ref, e in sorted(parts.items()):
            if e["kind"] == "led" or (e["kind"] == "connector" and e["bb"].ZMax - bz1 >= 4.0):
                openings.append((ref, e["kind"], e["bb"]))
    through = {r for r, k, _q in openings if k == "connector"}  # these may stand up through the lid
    need = max([bz1] + [e["bb"].ZMax for r, e in parts.items() if r not in through]) + M
    if not parts:
        need = max(need, top + M)
    LP = _len(lip, "lip") if lk == "snap" else 0.0
    band = max(1.0, W * 0.75) + 0.2
    for r, e in parts.items():  # a snap lid's lip hangs down along the walls: parts under it stay clear
        q = e["bb"]
        if lk == "snap" and r not in through and (q.XMin < xi0 + band or q.XMax > xi1 - band or
                                                  q.YMin < yi0 + band or q.YMax > yi1 - band):
            need = max(need, q.ZMax + LP + M)
    ztop = zf + _len(height, "height") if height is not None else max(top + 2.0, need)
    if ztop < need - 1e-6:
        _fail("height leaves no room for the parts (they need %s above the floor with %s air under the lid)"
              % (fl(need - zf), fl(M)), "height at least %s" % fl(need - zf))
    xo0, yo0, xo1, yo1 = xi0 - W, yi0 - W, xi1 + W, yi1 + W
    H = ztop - zf
    base = _box(xo0, yo0, zf - F, xo1, yo1, ztop).cut(_box(xi0, yi0, zf, xi1, yi1, ztop + 1))
    adds, cuts = [], []
    for p in hp:
        adds.append(Part.makeCylinder(B / 2, S, Vector(p.x, p.y, zf)))
        cuts.append(Part.makeCylinder(pilot / 2, S + 0.01, Vector(p.x, p.y, zf)))
    posts = []
    if lk == "screw":
        hd = min(12.0, H - 1)
        for x, y in ((xi0, yi0), (xi1 - B, yi0), (xi0, yi1 - B), (xi1 - B, yi1 - B)):
            adds.append(_box(x, y, zf, x + B, y + B, ztop))
            c = Vector(x + B / 2, y + B / 2, 0)
            posts.append(c)
            cuts.append(Part.makeCylinder(pilot / 2, hd + 0.01, Vector(c.x, c.y, ztop - hd)))
    for a in adds:
        base = base.fuse(a)
    holes_made = []
    for ref, side_word, q in edge_parts:
        m = 0.5
        if side_word in ("front", "back"):
            box = _cutout_box(side_word, q.XMin - m, q.XMax + m, q.ZMin - m, q.ZMax + m, xo0, yo0, xo1, yo1,
                              xi0, yi0, xi1, yi1)
        else:
            box = _cutout_box(side_word, q.YMin - m, q.YMax + m, q.ZMin - m, q.ZMax + m, xo0, yo0, xo1, yo1,
                              xi0, yi0, xi1, yi1)
        cuts.append(box)
        holes_made.append("%s for %s" % (side_word, ref))
    for spec in _items_semis(cutouts):
        t = spec.split()
        if len(t) != 3 or t[0].lower() not in _SIDES:
            _fail("cannot read cutout %r" % spec, "use 'front 12,4 9x3.5' (side, position along the wall from the "
                  "board corner,height above the board top, then WxH or d8 for a round hole)")
        side_word = t[0].lower()
        uz = units.point(t[1])
        u = uz.x + (bx0 if side_word in ("front", "back") else by0)
        zc = bz1 + uz.y
        if t[2].lower().startswith("d"):
            r = _len(t[2][1:], "cutout diameter") / 2
            nv = {"front": Vector(0, 1, 0), "back": Vector(0, 1, 0), "left": Vector(1, 0, 0), "right": Vector(1, 0, 0)}
            n = nv[side_word]
            if side_word in ("front", "back"):
                y0 = (yo0 - 1) if side_word == "front" else (yi1 - 1)
                cuts.append(Part.makeCylinder(r, W + 2, Vector(u, y0, zc), n))
            else:
                x0 = (xo0 - 1) if side_word == "left" else (xi1 - 1)
                cuts.append(Part.makeCylinder(r, W + 2, Vector(x0, u, zc), n))
        else:
            wh = [x for x in re.split(r"\s*x\s*", t[2].lower()) if x]
            if len(wh) != 2:
                _fail("cannot read cutout size %r" % t[2], "use WxH like 9x3.5 or d8")
            cw, ch = _len(wh[0], "cutout width"), _len(wh[1], "cutout height")
            cuts.append(_cutout_box(side_word, u - cw / 2, u + cw / 2, zc - ch / 2, zc + ch / 2, xo0, yo0, xo1, yo1,
                                    xi0, yi0, xi1, yi1))
        if zc > ztop or zc < zf - F:
            _fail("cutout %r is above or below the box" % spec, "its height is measured from the board top")
        holes_made.append(side_word)
    if vk in ("sides", "both"):
        n = max(1, int((H * 0.5) // 4))
        sl = (yi1 - yi0) * 0.6
        ym = (yi0 + yi1) / 2
        for k in range(n):
            z = ztop - 3 - k * 4
            for x0 in (xo0 - 1, xi1 - 1):
                cuts.append(_box(x0, ym - sl / 2, z - 2, x0 + W + 2, ym + sl / 2, z))
    for c in cuts:
        base = base.cut(c)
    base = base.removeSplitter()
    lid_sh = None
    if lk != "none":
        lid_sh = _box(xo0, yo0, ztop, xo1, yo1, ztop + W)
        if lk == "screw":
            for c in posts:
                lid_sh = lid_sh.cut(Part.makeCylinder(clear / 2, W + 0.02, Vector(c.x, c.y, ztop - 0.01)))
        else:
            g, lw = 0.2, max(1.0, W * 0.75)
            ring = _box(xi0 + g, yi0 + g, ztop - LP, xi1 - g, yi1 - g, ztop).cut(
                _box(xi0 + g + lw, yi0 + g + lw, ztop - LP - 1, xi1 - g - lw, yi1 - g - lw, ztop + 1))
            lid_sh = lid_sh.fuse(ring)
            zb = ztop - LP / 2
            span = (xi1 - xi0) / 3
            for y, sgn in ((yi0 + g, -1), (yi1 - g, 1)):
                bump = Part.makeCylinder(0.5, span, Vector((xi0 + xi1) / 2 - span / 2, y, zb), Vector(1, 0, 0))
                lid_sh = lid_sh.fuse(bump.cut(_box(xi0, y - 1 if sgn > 0 else y, zb - 1, xi1, y if sgn > 0 else
                                                   y + 1, zb + 1)))
                groove = Part.makeCylinder(0.6, span + 1, Vector((xi0 + xi1) / 2 - span / 2 - 0.5, y, zb),
                                           Vector(1, 0, 0))
                base = base.cut(groove)
        for ref, kind, q in openings:
            if kind == "led":  # light-pipe hole over the LED
                dia = max(3.0, max(q.XLength, q.YLength) + 1.0)
                lid_sh = lid_sh.cut(Part.makeCylinder(dia / 2, W + LP + 2, Vector(q.Center.x, q.Center.y,
                                                                                  ztop - LP - 1)))
            else:
                m = 0.5
                lid_sh = lid_sh.cut(_box(max(q.XMin - m, xi0), max(q.YMin - m, yi0), ztop - LP - 1,
                                         min(q.XMax + m, xi1), min(q.YMax + m, yi1), ztop + W + 1))
        if vk in ("top", "both"):
            n = max(1, int(((xi1 - xi0) * 0.6) // 4))
            sl = (yi1 - yi0) * 0.5
            xm, ym = (xi0 + xi1) / 2, (yi0 + yi1) / 2
            for k in range(n):
                x = xm + (k - (n - 1) / 2) * 4
                lid_sh = lid_sh.cut(_box(x - 1, ym - sl / 2, ztop - 10, x + 1, ym + sl / 2, ztop + W + 1))
        lid_sh = lid_sh.removeSplitter()
    with _guard(d):
        pre = (name or "Enclosure").strip()
        g = d.addObject("App::DocumentObjectGroup", "Enclosure")
        _label(g, name, "Enclosure")
        bo = _feat(d, base, pre + " base", pre + " base")
        g.addObject(bo)
        lo = None
        if lid_sh is not None:
            lo = _feat(d, lid_sh, pre + " lid", pre + " lid")
            g.addObject(lo)
        if not base.isValid() or (lid_sh is not None and not lid_sh.isValid()):
            _fail("the enclosure came out invalid", "try a thicker wall or fewer cutouts")
    return {"id": g.Label, "base": bo.Label, "lid": lo.Label if lo else None,
            "inner": [round(xi1 - xi0, 3), round(yi1 - yi0, 3), round(H, 3)],
            "outer": [round(xo1 - xo0, 3), round(yo1 - yo0, 3), round(H + F + (W if lo else 0), 3)],
            "volume_base_mm3": round(base.Volume, 3), "volume_lid_mm3": round(lid_sh.Volume, 3) if lid_sh else 0,
            "standoffs": [[round(p.x, 3), round(p.y, 3)] for p in hp],
            "lid_openings": ["%s %s" % ("light pipe" if k == "led" else "opening", r) for r, k, _q in openings]
            if lo else [],
            "summary": "Enclosure %s for %s: outside %s x %s x %s, inside %s x %s x %s, wall %s, %d standoffs "
                       "(%s pilot), %s lid%s%s%s; base %s, lid %s." % (
                           g.Label, what, fl(xo1 - xo0), fl(yo1 - yo0), fl(H + F + (W if lo else 0)), fl(xi1 - xi0),
                           fl(yi1 - yi0), fl(H), fl(W), len(hp), fl(pilot), lk,
                           (", cutouts: " + ", ".join(holes_made)) if holes_made else "",
                           (", lid openings: " + ", ".join("%s %s" % ("light pipe" if k == "led" else "opening", r)
                                                           for r, k, _q in openings)) if lo and openings else "",
                           (", vents " + vk) if vk != "none" else "", _vol(base.Volume),
                           _vol(lid_sh.Volume) if lid_sh else "none")}


DOCS["enclosure"] = {
    "pcb": "board or group holding the board and its parts (e.g. the PCB group from the pcb tool); the box is "
           "built around it in place, standoffs go under its mounting holes, connectors at the board edge get wall "
           "cutouts (copper, pours and other parts never do)",
    "size": "instead of pcb: board 'LxW' or 'LxWxH' (H = tallest part above the board, default 15mm)",
    "wall": "wall thickness (default 2mm); also the lid thickness",
    "floor": "floor thickness (default 2mm)",
    "clearance": "gap between board edge and inner wall (default 1mm)",
    "height": "inside height from floor to the top of the walls (default: tallest part + 2mm)",
    "standoff": "height of the board's underside above the floor (default 5mm)",
    "boss": "standoff diameter and corner screw-post size (default 6mm)",
    "screw": "M2, M2.5, M3 (default), M4 or M5: sets pilot holes in standoffs/posts and lid clearance holes",
    "holes": "board mounting holes 'x,y; x,y' from the board's lower-left corner (default: the board's own "
             "mounting holes - the pcb hole list and MountingHole footprints, or round 2mm+ holes with no pad in "
             "them - else 3.5mm in from each corner; pads and vias are never used)",
    "cutouts": "extra wall openings 'side u,z WxH' or 'side u,z dD': side front/back/left/right, u along the wall "
               "from the board corner, z above the board top, e.g. 'front 12,4 9x3.5; left 20,6 d8'",
    "vents": "none (default), top (slots in the lid), sides (slots in left/right walls) or both",
    "lid": "screw (corner posts + clearance holes, default), snap (lip with snap bumps and grooves) or none",
    "lip": "snap lid: lip depth into the box (default 3mm)",
    "name": "label prefix (makes '<name> base' and '<name> lid' in a group; explode pulls them apart)",
    "lid_holes": "auto (default): the lid opens over connectors standing 4mm+ above the board (they may reach "
                 "through it) and gets a light-pipe hole over each LED; none: a closed lid",
    "example": "enclosure pcb=PCB wall=2mm standoff=5mm lid=snap vents=top ; enclosure size=60x40x15 lid=screw "
               "cutouts='front 10,3 9x4'",
}


# ==================================================================================================== primitive
_PRIMS = ("cone", "torus", "wedge", "prism", "tube", "ellipsoid", "helix", "spiral")


@tool("primitive", "Solid or curve primitives beyond box/cylinder/sphere: kind=cone|torus|wedge|prism|tube|"
      "ellipsoid|helix|spiral with radius, radius2, height, sides, pitch, turns at a point")
def primitive(kind, at="0,0,0", radius=None, radius2=None, radius3=None, height=None, length=None, width=None,
              sides=6, pitch=None, turns=None, name=None):
    d = _doc()
    k = str(kind).strip().lower()
    if k not in _PRIMS:
        _fail("unknown primitive %r" % kind, "use " + ", ".join(_PRIMS) + " (box/cylinder/sphere have own tools)")
    p = _pt3(at)

    def need(v, what):
        if v is None:
            _fail("%s needs %s" % (k, what), "see: fcad help primitive")
        return _len(v, what)
    with _guard(d):
        if k == "cone":
            r1, h = need(radius, "radius"), need(height, "height")
            r2 = _len(radius2, "radius2", zero=True) if radius2 is not None else 0.0
            if abs(r1 - r2) < 1e-9:
                _fail("radius and radius2 are equal: that is a cylinder", "use the cylinder tool")
            o = d.addObject("Part::Cone", "Cone")
            o.Radius1, o.Radius2, o.Height = r1, r2, h
            desc = "cone r%s to r%s, %s high" % (fl(r1), fl(r2), fl(h))
        elif k == "torus":
            R, r = need(radius, "radius"), need(radius2, "radius2")
            if r >= R:
                _fail("tube radius2 %s must be smaller than radius %s" % (fl(r), fl(R)), "e.g. radius=20 radius2=4")
            o = d.addObject("Part::Torus", "Torus")
            o.Radius1, o.Radius2 = R, r
            desc = "torus R%s, tube r%s" % (fl(R), fl(r))
        elif k == "wedge":
            L, Wd, h = need(length, "length"), need(width, "width"), need(height, "height")
            L2 = _len(radius, "radius (top length)", zero=True) if radius is not None else 0.0
            if L2 > L:
                _fail("top length %s is longer than the base %s" % (fl(L2), fl(L)), "radius= is the top length")
            o = d.addObject("Part::Wedge", "Wedge")
            o.Xmin, o.Xmax, o.Ymin, o.Ymax, o.Zmin, o.Zmax = 0, L, 0, h, 0, Wd
            o.X2min, o.X2max, o.Z2min, o.Z2max = 0, L2, 0, Wd
            p = p + Vector(0, Wd, 0)
            desc = "wedge %s x %s base, %s top, %s high" % (fl(L), fl(Wd), fl(L2), fl(h))
        elif k == "prism":
            n = _num(sides, "sides", 3, 100, True)
            r, h = need(radius, "radius"), need(height, "height")
            o = d.addObject("Part::Prism", "Prism")
            o.Polygon, o.Circumradius, o.Height = n, r, h
            desc = "%d-sided prism r%s (corner), %s high" % (n, fl(r), fl(h))
        elif k == "tube":
            R, h = need(radius, "radius"), need(height, "height")
            r = need(radius2, "radius2 (inner)")
            if r >= R:
                _fail("inner radius2 %s must be smaller than radius %s" % (fl(r), fl(R)), "e.g. radius=10 radius2=8")
            o = _feat(d, Part.makeCylinder(R, h).cut(Part.makeCylinder(r, h)), name, "Tube")
            desc = "tube %s outside, %s inside, %s long" % (fl(2 * R), fl(2 * r), fl(h))
        elif k == "ellipsoid":
            a = need(radius, "radius")
            b = _len(radius2, "radius2") if radius2 is not None else a
            c = _len(radius3, "radius3") if radius3 is not None else b
            o = d.addObject("Part::Ellipsoid", "Ellipsoid")
            o.Radius1, o.Radius2, o.Radius3 = c, a, b
            desc = "ellipsoid semi-axes %s, %s, %s" % (fl(a), fl(b), fl(c))
        elif k == "helix":
            r, P = need(radius, "radius"), need(pitch, "pitch")
            h = _len(height, "height") if height is not None else P * _num(turns, "turns", 0.1, 1000) \
                if turns is not None else _fail("helix needs height or turns", "e.g. pitch=5mm turns=10")
            o = d.addObject("Part::Helix", "Helix")
            o.Radius, o.Pitch, o.Height = r, P, h
            desc = "helix r%s, pitch %s, %s high (%.3g turns)" % (fl(r), fl(P), fl(h), h / P)
        else:
            r = need(radius, "radius")
            P = need(pitch, "pitch (growth per turn)")
            n = _num(turns, "turns", 0.1, 1000) if turns is not None else 3.0
            o = d.addObject("Part::Spiral", "Spiral")
            o.Radius, o.Growth, o.Rotations = r, P, n
            desc = "spiral from r%s growing %s per turn, %.3g turns" % (fl(r), fl(P), n)
        if k != "tube":
            _label(o, name, k.capitalize())
        pl = FreeCAD.Placement(p, FreeCAD.Rotation(Vector(1, 0, 0), 90) if k == "wedge" else FreeCAD.Rotation())
        o.Placement = pl
        d.recompute()
        sh = o.Shape
        if sh.isNull() or (k not in ("helix", "spiral") and not sh.Solids):
            _fail("the %s could not be built" % k, "check the sizes")
    shown = p - Vector(0, sh.BoundBox.YLength, 0) if k == "wedge" else p
    res = {"id": o.Label, "summary": "%s %s at %s: %s." % (k.capitalize(), o.Label, _pt(shown), desc)}
    if sh.Solids:
        res["volume_mm3"] = round(sh.Volume, 3)
        res["summary"] = res["summary"][:-1] + ", volume %s." % _vol(sh.Volume)
    else:
        res["length_mm"] = round(sh.Length, 3)
        res["summary"] = res["summary"][:-1] + ", curve length %s." % fl(sh.Length)
    return res


DOCS["primitive"] = {
    "kind": "cone (radius, radius2 top, height) | torus (radius ring, radius2 tube) | wedge (length x, width y, "
            "height z, radius = top length, 0 = ramp) | prism (sides, radius to a corner, height) | tube (radius "
            "outer, radius2 inner, height) | ellipsoid (radius x, radius2 y, radius3 z) | helix (radius, pitch, "
            "height or turns; a curve) | spiral (radius start, pitch = growth per turn, turns; a flat curve)",
    "at": "base point 'x,y,z' (centre of the base; wedge: its lower-left corner)",
    "radius": "main radius (see kind); wedge: top length",
    "radius2": "second radius (cone top, torus tube, tube inner, ellipsoid y)",
    "radius3": "ellipsoid z semi-axis (default = radius2)",
    "height": "height along +z",
    "length": "wedge length along x",
    "width": "wedge width along y",
    "sides": "prism: number of sides (default 6)",
    "pitch": "helix rise per turn / spiral growth per turn",
    "turns": "helix/spiral number of turns",
    "name": "label",
    "example": "primitive kind=cone radius=20mm radius2=5mm height=30mm ; primitive kind=torus radius=40 radius2=5 "
               "at=0,0,10",
}


# ==================================================================================================== datum
@tool("datum", "Reference geometry in a body: kind=plane (on=XY|face, offset, angle; or through 3 points), axis "
      "(on=Pad:Edge5 hole/edge, or through 2 points), point, lcs; sketch, revolution and pattern can use it")
def datum(kind="plane", on=None, offset="0", angle="0deg", rotate="x", through=None, at=None, body=None, name=None):
    d = _doc()
    k = str(kind).strip().lower()
    typ = {"plane": "PartDesign::Plane", "axis": "PartDesign::Line", "line": "PartDesign::Line",
           "point": "PartDesign::Point", "lcs": "PartDesign::CoordinateSystem"}.get(k)
    if typ is None:
        _fail("unknown datum kind %r" % kind, "use plane, axis, point or lcs")
    b = _body(body)
    off = _len(offset, "offset", positive=False)
    ang = _ang(angle, "angle")
    rax = _dir(rotate, "rotate")
    sup, mode, plc = None, "Deactivated", None
    pts = [_pt3(x, "through") for x in _items_semis(through)] if through else []
    if pts:
        if k == "plane":
            if len(pts) != 3:
                _fail("a plane through points needs 3 points", "through='0,0,0; 10,0,0; 0,10,5'")
            n = (pts[1] - pts[0]).cross(pts[2] - pts[0])
            if n.Length < 1e-6:
                _fail("the 3 points are in a line", "pick 3 points that make a triangle")
            plc = FreeCAD.Placement(pts[0], FreeCAD.Rotation(Vector(0, 0, 1), n))
        elif k in ("axis", "line"):
            if len(pts) != 2 or (pts[1] - pts[0]).Length < 1e-6:
                _fail("an axis through points needs 2 different points", "through='0,0,0; 0,0,10'")
            plc = FreeCAD.Placement(pts[0], FreeCAD.Rotation(Vector(0, 0, 1), pts[1] - pts[0]))
        else:
            _fail("through= is for planes and axes", "use at=x,y,z for a point or lcs")
    elif on:
        s = str(on).strip()
        u = s.upper().replace("_PLANE", "").replace("_AXIS", "")
        if u in ("XY", "XZ", "YZ"):
            sup, mode = [(_origin(b, u + "_Plane"), "")], "FlatFace"
        elif u in ("X", "Y", "Z"):
            if k == "plane":
                _fail("a plane cannot sit on an axis", "use on=XY/XZ/YZ, a face, or through= 3 points")
            plc = FreeCAD.Placement(Vector(), FreeCAD.Rotation(Vector(0, 0, 1), Vector(*_AX[u.lower()])))
        else:
            o, subn, sub = _sub(s, "any")
            if subn.startswith("Face") and k in ("axis", "line", "point") and \
                    type(sub.Surface).__name__ in ("Cylinder", "Cone"):
                circ = [e for e in sub.Edges if type(e.Curve).__name__ == "Circle"]
                if not circ:
                    _fail("%s has no round edge to take the axis from" % s, "pick a round edge Obj:EdgeN instead")
                subn = "Edge%d" % next(i + 1 for i, e in enumerate(_shape(o).Edges) if e.isSame(circ[0]))
                sub = circ[0]
            if subn.startswith("Face"):
                if k in ("axis", "line"):
                    _fail("an axis needs a round face, an edge or 2 points", "e.g. on=Pad:Face3 (a hole) or "
                          "on=Pad:Edge5")
                mode = {"plane": "FlatFace", "lcs": "FlatFace", "point": "CenterOfMass"}[k]
            elif subn.startswith("Edge"):
                circ = type(sub.Curve).__name__ == "Circle"
                mode = {"plane": "NormalToEdge", "lcs": "NormalToEdge"}.get(
                    k, ("AxisOfCurvature" if circ else "TwoPointLine") if k in ("axis", "line") else
                    ("CenterOfCurvature" if circ else "CenterOfMass"))
            else:
                mode = "Vertex" if k == "point" else "Translate"
            sup = [(o, subn)]
    elif at is not None:
        plc = FreeCAD.Placement(_pt3(at), FreeCAD.Rotation())
    else:
        _fail("say where: on=, through= or at=", "e.g. on=XY offset=20mm, on=Pad:top, on=Pad:Edge5, "
              "through='0,0,0; 10,0,0; 0,10,0'")
    with _guard(d):
        f = b.newObject(typ, "Datum")
        _label(f, name, {"plane": "DatumPlane", "point": "DatumPoint", "lcs": "LCS"}.get(k, "DatumAxis"))
        if sup:
            f.AttachmentSupport = sup
            try:
                f.MapMode = mode
            except Exception:
                _fail("cannot attach a %s to %s" % (k, on), "try another face/edge, or give through= points")
            f.AttachmentOffset = FreeCAD.Placement(Vector(0, 0, off), FreeCAD.Rotation(rax, ang))
        else:
            f.MapMode = "Deactivated"
            f.Placement = plc.multiply(FreeCAD.Placement(Vector(0, 0, off), FreeCAD.Rotation(rax, ang)))
        d.recompute()
        if "Invalid" in f.State or "Error" in f.State:
            _fail("the datum could not be placed on %s" % on, "for an axis pick a round edge/hole or a straight "
                  "edge; for a plane a flat face")
    pl = f.Placement
    n = pl.Rotation.multVec(Vector(0, 0, 1))
    where = "origin %s, %s %s" % (_pt(pl.Base), "normal" if k == "plane" else "direction",
                                  "(%.3g, %.3g, %.3g)" % (n.x, n.y, n.z))
    return {"id": f.Label, "body": b.Label, "origin": [round(c, 4) for c in pl.Base],
            "normal": [round(c, 6) for c in n],
            "summary": "Datum %s %s in %s: %s%s." % (k, f.Label, b.Label, where,
                                                    (", follows %s" % on) if sup else "")}


DOCS["datum"] = {
    "kind": "plane, axis, point or lcs (local coordinate system)",
    "on": "what to attach to (it follows changes): XY/XZ/YZ or X/Y/Z of the body, a face Pad:top / Pad:Face3, an "
          "edge Pad:Edge5 (a round edge gives its axis/centre), or a vertex Pad:Vertex2",
    "offset": "shift along the datum's own normal/z, e.g. 20mm (plane offset from a face)",
    "angle": "tilt about the rotate axis, e.g. 30deg (angled plane)",
    "rotate": "axis of the tilt in the datum's own frame: x (default), y or z",
    "through": "instead of on: 3 points 'x,y,z; x,y,z; x,y,z' for a plane or 2 points for an axis (fixed, not "
               "following anything)",
    "at": "point/lcs position 'x,y,z' (fixed)",
    "body": "body label (default: the current body)",
    "name": "label (use it as sketch plane=<name>, revolution axis=<name>, pattern direction=<name>)",
    "example": "datum kind=plane on=XY offset=25mm name=Mid ; datum kind=plane on=Pad:top angle=30deg ; datum "
               "kind=axis on=Pad:Edge12 name=HoleAxis",
}


# ==================================================================================================== feature_tree
def _pd_feats(b):
    return [o for o in b.Group if o.TypeId.startswith(("PartDesign::", "Sketcher::")) and o.TypeId not in (
        "PartDesign::Body",)]


def _solid_feats(b):
    return [o for o in b.Group if o.isDerivedFrom("PartDesign::Feature")]


@tool("feature_tree", "Fusion-style timeline of a PartDesign body: action=list | suppress / unsuppress feature= | "
      "rollback to=<feature> (move the tip) | reorder feature= before=/after= | delete feature= (re-attaches sketches)")
def feature_tree(action="list", body=None, feature=None, to=None, before=None, after=None):
    d = _doc()
    b = _body(body, create=False)
    act = str(action).strip().lower()
    if act not in ("list", "suppress", "unsuppress", "rollback", "reorder", "delete"):
        _fail("unknown action %r" % action, "use list, suppress, unsuppress, rollback, reorder or delete")

    def feat(ref, what="feature"):
        if not ref:
            _fail("%s needs %s=" % (act, what), "features: " + ", ".join(o.Label for o in _pd_feats(b)))
        o = _obj(ref)
        if o not in b.Group or o.TypeId == "App::Origin":
            _fail("%s is not in body %s" % (o.Label, b.Label), "features: " + ", ".join(o.Label for o in _pd_feats(b)))
        return o
    v0 = _vol_of(b)
    done = ""
    if act in ("suppress", "unsuppress"):
        f = feat(feature)
        if "Suppressed" not in f.PropertiesList:
            _fail("%s cannot be suppressed" % f.Label, "only solid features (pad, pocket, hole...) can")
        f.Suppressed = act == "suppress"
        done = "%s %s" % (act + "ed", f.Label)
    elif act == "rollback":
        if str(to or "").strip().lower() in ("end", "last"):
            f = _solid_feats(b)[-1]
        else:
            f = feat(to, "to")
        if not f.isDerivedFrom("PartDesign::Feature"):
            _fail("the tip must be a solid feature, not %s" % f.Label, "pick a pad/pocket/... or to=end")
        b.Tip = f
        for x in _solid_feats(b):
            x.Visibility = x is f
        done = "rolled back to %s (features after it are not applied; to=end rolls forward)" % f.Label
    elif act == "reorder":
        f = feat(feature)
        tgt = feat(before or after, "before or after")
        if tgt is f:
            _fail("a feature cannot move next to itself", "pick another feature")
        tip_last = b.Tip is _solid_feats(b)[-1]
        b.removeObject(f)
        b.insertObject(f, tgt, bool(after))
        if tip_last:
            b.Tip = _solid_feats(b)[-1]
        order = {o.Name: i for i, o in enumerate(b.Group)}
        for o in b.Group:
            for dep in o.OutList:
                if dep.Name in order and order[dep.Name] > order[o.Name] and dep.TypeId != "App::Origin":
                    _fail("%s needs %s, which would come after it" % (o.Label, dep.Label),
                          "move it to a place after the features it uses")
        done = "moved %s %s %s" % (f.Label, "after" if after else "before", tgt.Label)
    elif act == "delete":
        f = feat(feature)
        if not f.isDerivedFrom("PartDesign::Feature"):
            _fail("%s is not a solid feature" % f.Label, "delete sketches with the delete tool")
        sf = _solid_feats(b)
        prev = sf[sf.index(f) - 1] if sf.index(f) > 0 else None
        moved = []
        for o in list(f.InList):
            sup = list(getattr(o, "AttachmentSupport", []) or [])
            if not any(s[0] is f for s in sup):
                continue
            if prev is None:
                _fail("%s is attached to %s, which has nothing before it" % (o.Label, f.Label),
                      "re-attach it first (sketch on XY), then delete")
            new = []
            for so, subs in sup:
                if so is not f:
                    new.append((so, subs))
                    continue
                subs2 = []
                for s in subs:
                    fid = _same_face(f.Shape, s, prev.Shape)
                    if fid is None:
                        _fail("%s sits on %s:%s, which only exists because of %s" % (o.Label, f.Label, s, f.Label),
                              "re-attach %s first (sketch on another face), then delete" % o.Label)
                    subs2.append(fid)
                new.append((prev, tuple(subs2)))
            o.AttachmentSupport = new
            moved.append(o.Label)
        was_tip = b.Tip is f
        b.removeObject(f)
        d.removeObject(f.Name)
        if was_tip and prev is not None:
            b.Tip = prev
        done = "deleted %s%s" % (f.Label, (", re-attached " + ", ".join(moved)) if moved else "")
    if act != "list":
        d.recompute()
        bad = [o.Label for o in b.Group if "Invalid" in o.State or "Error" in o.State]
        if bad:
            _fail("that breaks %s" % ", ".join(bad[:4]), "it was undone; fix or move the features that depend on it")
    rows = []
    for o in _pd_feats(b):
        sh = getattr(o, "Shape", None)
        v = sh.Volume if o.isDerivedFrom("PartDesign::Feature") and sh is not None and not sh.isNull() and \
            sh.Solids else None
        rows.append("%s%s (%s)%s%s" % ("> " if o is b.Tip else "", o.Label, o.TypeId.split("::")[1],
                                       " suppressed" if getattr(o, "Suppressed", False) else "",
                                       (" " + _vol(v)) if v is not None else ""))
    v1 = _vol_of(b)
    return {"id": b.Label, "tip": b.Tip.Label if b.Tip else None, "features": rows[:60], "volume_mm3": round(v1, 3),
            "summary": "Body %s%s: %d features, tip %s, volume %s%s." % (
                b.Label, (": " + done) if done else "", len(rows), b.Tip.Label if b.Tip else "none", _vol(v1),
                "" if abs(v1 - v0) < 1e-6 else " (was %s)" % _vol(v0))}


def _same_face(old_sh, sub, new_sh):
    m = re.match(r"^Face(\d+)$", str(sub))
    if not m:
        return None
    of = old_sh.Faces[int(m.group(1)) - 1]
    if of.Surface.TypeId != "Part::GeomPlane":
        return None
    n = of.normalAt(*of.Surface.parameter(of.CenterOfMass))
    for i, f in enumerate(new_sh.Faces):
        if f.Surface.TypeId != "Part::GeomPlane":
            continue
        n2 = f.normalAt(*f.Surface.parameter(f.CenterOfMass))
        if n2.dot(n) > 0.9999 and abs((f.CenterOfMass - of.CenterOfMass).dot(n)) < 1e-6:
            return "Face%d" % (i + 1)
    return None


DOCS["feature_tree"] = {
    "action": "list (features in order, > marks the tip) | suppress | unsuppress | rollback (move the tip: later "
              "features stop applying) | reorder | delete",
    "body": "body label (default: the current body)",
    "feature": "the feature to suppress / unsuppress / reorder / delete",
    "to": "rollback: feature that becomes the tip, or end",
    "before": "reorder: put feature just before this one",
    "after": "reorder: put feature just after this one",
    "example": "feature_tree action=list ; feature_tree action=suppress feature=Fillet ; feature_tree action=rollback "
               "to=Pad ; feature_tree action=delete feature=Pocket",
}


# ============================================================================================ reference_geometry
@tool("reference_geometry", "Use one part's geometry in another body (top-down design): source='Box' or "
      "'Box:Face6,Face3' -> a SubShapeBinder in body= that follows the source when it changes")
def reference_geometry(source, body, name=None):
    d = _doc()
    s = str(source).strip()
    lab, colon, subs = s.partition(":")
    o = _obj(lab.strip())
    sh = _shape(o)
    if sh is None or sh.isNull():
        _fail("%s has no geometry" % o.Label, "pick a solid, body, sketch or face")
    tb = _obj(body)
    if tb.TypeId != "PartDesign::Body":
        _fail("%s is not a body" % tb.Label, "bodies: " + ", ".join(x.Label for x in _bodies(d)))
    if _body_of(o) is tb or o is tb:
        _fail("%s is already in body %s" % (o.Label, tb.Label), "reference geometry from another part")
    names = []
    for x in _items(subs) if colon else []:
        _o, nm, _s = _sub("%s:%s" % (o.Label, x), "any")
        names.append(nm)
    with _guard(d):
        f = tb.newObject("PartDesign::SubShapeBinder", "Binder")
        _label(f, name, "Ref " + o.Label)
        f.Support = [(o, tuple(names) if names else ("",))]
        d.recompute()
        bs = f.Shape
        if bs.isNull() or "Invalid" in f.State:
            _fail("the reference to %s could not be made" % s, "check the face/edge names")
    what = ("volume %s" % _vol(bs.Volume)) if bs.Solids else ("area %s" % _area(bs.Area)) if bs.Faces else \
        ("%d edges" % len(bs.Edges))
    return {"id": f.Label, "body": tb.Label, "summary": "Reference %s in %s follows %s%s: %s. Sketch on it or "
            "project its edges (sketch_edit action=external edge=%s:Edge1)." % (
                f.Label, tb.Label, o.Label, (" " + ", ".join(names)) if names else "", what, f.Label)}


DOCS["reference_geometry"] = {
    "source": "object to reference, whole ('Box') or chosen faces/edges ('Box:Face6' / 'Box:top,Edge3')",
    "body": "the body that uses it (the binder goes in there; e.g. the lid body)",
    "name": "label of the binder (default 'Ref <source>')",
    "example": "reference_geometry source=Case:top body=Lid name=CaseTop",
}


# ==================================================================================================== plastic_feature
_PF = ("boss", "rib", "snap", "lip", "groove", "vent", "hinge")


@tool("plastic_feature", "Plastic-part features on a solid: kind=boss (screw boss) | rib | snap (cantilever hook) | "
      "lip / groove (around the open top) | vent (slot grille) | hinge (living-hinge cut pattern); at=, sizes")
def plastic_feature(kind, on, at=None, to=None, height=None, diameter="6mm", hole="2.5mm", thickness="1.5mm",
                    width=None, length=None, count=5, pitch=None, depth=None, face="top", name=None):
    d = _doc()
    k = str(kind).strip().lower()
    if k not in _PF:
        _fail("unknown kind %r" % kind, "use " + ", ".join(_PF))
    base, bsh = _solid(on, "on")
    T = _len(thickness, "thickness")
    add = k in ("boss", "rib", "snap", "lip")
    if k == "boss":
        p, h = _pt3(at or _fail("boss needs at=x,y,z (its foot)", "e.g. at=10,10,2")), _len(height or "10mm", "height")
        D, dh = _len(diameter, "diameter"), _len(hole, "hole", zero=True)
        if dh >= D - 0.8:
            _fail("hole %s leaves no wall in a %s boss" % (fl(dh), fl(D)), "boss diameter >= hole + 0.8mm")
        tool_sh = Part.makeCylinder(D / 2, h, p)
        cut_sh = Part.makeCylinder(dh / 2, h + 0.01, p) if dh > 0 else None
        desc = "boss %s x %s high, %s hole" % (fl(D), fl(h), fl(dh))
    elif k == "rib":
        a, b = _pt3(at or _fail("rib needs at= and to=", "at=0,10,2 to=40,10,2"), "at"), _pt3(to or "", "to")
        h = _len(height or "10mm", "height")
        v = Vector(b.x - a.x, b.y - a.y, 0)
        if v.Length < 1e-6:
            _fail("rib start and end are the same", "give two different points")
        n = Vector(-v.y, v.x, 0).normalize() * (T / 2)
        prof = Part.Face(Part.makePolygon([a + n, b + n, b - n, a - n, a + n]))
        tool_sh, cut_sh = prof.extrude(Vector(0, 0, h)), None
        desc = "rib %s long, %s thick, %s high" % (fl(v.Length), fl(T), fl(h))
    elif k == "snap":
        p = _pt3(at or _fail("snap needs at=x,y,z (root of the arm)", "e.g. at=0,0,10"), "at")
        L, Wd = _len(length or "12mm", "length"), _len(width or "6mm", "width")
        o_ = _len(depth or "1mm", "depth (hook overhang)")
        beam = _box(p.x - T / 2, p.y - Wd / 2, p.z, p.x + T / 2, p.y + Wd / 2, p.z + L)
        hook = Part.Face(Part.makePolygon([Vector(p.x + T / 2, p.y - Wd / 2, p.z + L - 2 * o_),
                                           Vector(p.x + T / 2 + o_, p.y - Wd / 2, p.z + L - 2 * o_),
                                           Vector(p.x + T / 2, p.y - Wd / 2, p.z + L),
                                           Vector(p.x + T / 2, p.y - Wd / 2, p.z + L - 2 * o_)])).extrude(
            Vector(0, Wd, 0))
        tool_sh, cut_sh = beam.fuse(hook), None
        desc = "snap arm %s long, %s thick, %s wide, hook %s (+x)" % (fl(L), fl(T), fl(Wd), fl(o_))
    elif k in ("lip", "groove"):
        tops = [f for f in bsh.Faces if f.Surface.TypeId == "Part::GeomPlane" and len(f.Wires) > 1 and
                abs(f.normalAt(0, 0).z - 1) < 1e-6]
        if not tops:
            _fail("%s has no open top rim" % base.Label, "shell the box first (shell open=top)")
        rim = max(tops, key=lambda f: f.CenterOfMass.z)
        inner = sorted(rim.Wires, key=lambda w: Part.Face(w).Area)[0]
        wdt = _len(width, "width") if width else T
        h = _len(height or "2mm", "height")
        try:
            grown = inner.makeOffset2D(wdt, 2)
            ring = Part.Face(grown).cut(Part.Face(inner))
        except Exception as e:
            _fail("cannot offset the rim: %s" % e, "use a smaller width")
        if Part.Face(grown).Area < Part.Face(inner).Area:
            grown = inner.makeOffset2D(-wdt, 2)
            ring = Part.Face(grown).cut(Part.Face(inner))
        if k == "lip":
            tool_sh, cut_sh = ring.extrude(Vector(0, 0, h)), None
        else:
            tool_sh, cut_sh = None, ring.extrude(Vector(0, 0, -h))
        desc = "%s %s wide x %s around the rim" % (k, fl(wdt), fl(h))
    elif k == "vent":
        _fo, fname, fc = _sub("%s:%s" % (base.Label, face), "Face")
        if fc.Surface.TypeId != "Part::GeomPlane":
            _fail("vents go on a flat face", "pick a flat face")
        n = fc.normalAt(*fc.Surface.parameter(fc.CenterOfMass))
        c = _pt3(at, "at") if at else fc.CenterOfMass
        L, Wd = _len(length or "20mm", "length"), _len(width or "2mm", "width")
        cnt = _num(count, "count", 1, 200, True)
        P = _len(pitch, "pitch") if pitch else Wd * 2
        if P <= Wd:
            _fail("pitch %s must be larger than the slot width %s" % (fl(P), fl(Wd)), "e.g. width=2mm pitch=4mm")
        dep = _len(depth, "depth") if depth else T
        ax = Vector(1, 0, 0) if abs(n.x) < 0.9 else Vector(0, 1, 0)
        ax = (ax - n * ax.dot(n)).normalize()
        across = n.cross(ax)
        if L < Wd:
            _fail("slot length %s is shorter than its width %s" % (fl(L), fl(Wd)), "length >= width")
        s0 = Part.makeCylinder(Wd / 2, dep, Vector(-(L - Wd) / 2, 0, -dep)).fuse(
            Part.makeCylinder(Wd / 2, dep, Vector((L - Wd) / 2, 0, -dep)))
        if L > Wd:
            s0 = s0.fuse(_box(-(L - Wd) / 2, -Wd / 2, -dep, (L - Wd) / 2, Wd / 2, 0))
        cut_sh = None
        for i in range(cnt):
            cc = c + across * ((i - (cnt - 1) / 2) * P)
            mx = FreeCAD.Matrix(ax.x, across.x, n.x, cc.x, ax.y, across.y, n.y, cc.y, ax.z, across.z, n.z, cc.z)
            sl = s0.copy()
            sl.transformShape(mx)
            cut_sh = sl if cut_sh is None else cut_sh.fuse(sl)
        tool_sh = None
        desc = "vent %d slots %s x %s every %s, %s deep in %s" % (cnt, fl(L), fl(Wd), fl(P), fl(dep), fname)
    else:
        bb = bsh.BoundBox
        x0 = _pt3(at, "at").x if at else (bb.XMin + bb.XMax) / 2
        B = _len(length or "20mm", "length (band width along x)")
        cw = _len(width or "0.5mm", "width (cut width)")
        P = _len(pitch, "pitch") if pitch else 2.0
        g = _len(depth or "3mm", "depth (bridge length)")
        if P <= cw:
            _fail("pitch must be larger than the cut width", "e.g. width=0.5mm pitch=2mm")
        nc = int(B // P)
        Wy = bb.YLength
        if Wy <= 2 * g:
            _fail("the plate is too narrow for %s bridges" % fl(g), "use a smaller depth=")
        cut_sh = None
        for i in range(nc):
            x = x0 - B / 2 + (i + 0.5) * P
            if i % 2 == 0:
                cs = [_box(x - cw / 2, bb.YMin + g, bb.ZMin - 1, x + cw / 2, bb.YMax - g, bb.ZMax + 1)]
            else:
                cs = [_box(x - cw / 2, bb.YMin - 1, bb.ZMin - 1, x + cw / 2, bb.YMin + (Wy - g) / 2, bb.ZMax + 1),
                      _box(x - cw / 2, bb.YMax - (Wy - g) / 2, bb.ZMin - 1, x + cw / 2, bb.YMax + 1, bb.ZMax + 1)]
            for c in cs:
                cut_sh = c if cut_sh is None else cut_sh.fuse(c)
        tool_sh = None
        desc = "living hinge %d cuts %s wide every %s over %s, bridges %s" % (nc, fl(cw), fl(P), fl(B), fl(g))
    v0 = bsh.Volume
    with _guard(d):
        res = bsh
        if tool_sh is not None:
            res = res.fuse(tool_sh)
        if cut_sh is not None:
            res = res.cut(cut_sh)
        res = res.removeSplitter()
        if len(res.Solids) != 1 or not res.isValid():
            _fail("the %s would leave %d pieces" % (k, len(res.Solids)) if len(res.Solids) != 1 else
                  "the %s made an invalid solid" % k, "place it so it touches the part (and stays inside for cuts)")
        dv = res.Volume - v0
        if add and dv <= 1e-6:
            _fail("the %s added no material" % k, "it lies inside the part; move at= onto a face")
        if not add and dv >= -1e-6:
            _fail("the %s removed no material" % k, "place it on the part (face=, at=)")
        out = _feat(d, res, name, "%s %s" % (base.Label, k))
        _hide(base)
    return {"id": out.Label, "volume_mm3": round(res.Volume, 3), "change_mm3": round(dv, 3),
            "summary": "%s: %s on %s; volume %s (%s%s)." % (out.Label, desc, base.Label, _vol(res.Volume),
                                                          "+" if dv > 0 else "-", _vol(abs(dv)))}


DOCS["plastic_feature"] = {
    "kind": "boss (round screw boss with pilot hole) | rib (wall from at to to) | snap (cantilever arm with a hook "
            "pointing +x) | lip (raised ring on the inside of an open top rim) | groove (matching cut ring) | vent "
            "(row of slots in a flat face) | hinge (living-hinge cut pattern across a flat plate)",
    "on": "the solid to add to / cut from; the result is a new solid '<on> <kind>' and the original is hidden",
    "at": "boss/snap foot 'x,y,z'; rib start; vent centre (default face centre); hinge band centre x",
    "to": "rib end 'x,y,z'",
    "height": "boss/rib height (default 10mm), lip/groove height (default 2mm)",
    "diameter": "boss outside diameter (default 6mm)",
    "hole": "boss pilot hole (default 2.5mm for M3; 0 = solid)",
    "thickness": "rib / snap arm thickness, lip width when width is not given (default 1.5mm)",
    "width": "snap arm width (6mm), lip width, vent slot width (2mm), hinge cut width (0.5mm)",
    "length": "snap arm length (12mm), vent slot length (20mm), hinge band width along x (20mm)",
    "count": "vent: number of slots (default 5)",
    "pitch": "vent slot spacing (default 2 x width); hinge cut spacing (default 2mm)",
    "depth": "snap hook overhang (1mm), vent cut depth (default thickness), hinge bridge length (3mm)",
    "face": "vent: face of 'on' (top, bottom, front... or FaceN)",
    "name": "label of the result",
    "example": "plastic_feature kind=boss on=Case at=10,10,2 height=8mm diameter=6mm hole=2.5mm ; plastic_feature "
               "kind=vent on=Lid face=top count=8 length=30mm width=2mm depth=2mm",
}


# ==================================================================================================== split_solid
@tool("split_solid", "Split a solid: mode=plane (axis=z at=20mm), tool=<shape> (cut along another solid/surface), "
      "layers (thickness=3mm slices, stacked laser-cut layers) or bed (bed=220x220x250 pieces that fit a printer)")
def split_solid(ref, mode="plane", axis="z", at=None, tool=None, thickness=None, bed=None, name=None):
    d = _doc()
    o, sh = _solid(ref)
    m = str(mode).strip().lower()
    if m not in ("plane", "tool", "layers", "bed"):
        _fail("unknown mode %r" % mode, "use plane, tool, layers or bed")
    ax = str(axis).strip().lower()
    if ax not in ("x", "y", "z"):
        _fail("axis must be x, y or z", "axis=z splits horizontally")
    bb = sh.BoundBox
    lo = {"x": bb.XMin, "y": bb.YMin, "z": bb.ZMin}[ax]
    hi = {"x": bb.XMax, "y": bb.YMax, "z": bb.ZMax}[ax]

    def slab(a, b):
        mn = [bb.XMin - 5, bb.YMin - 5, bb.ZMin - 5]
        mx = [bb.XMax + 5, bb.YMax + 5, bb.ZMax + 5]
        i = "xyz".index(ax)
        mn[i], mx[i] = a, b
        return _box(*(mn + mx))
    pieces = []
    if m == "plane":
        c = _len(at, "at", positive=False) if at is not None else (lo + hi) / 2
        if not lo + 1e-6 < c < hi - 1e-6:
            _fail("%s=%s misses the solid (it spans %s to %s)" % (ax, fl(c), fl(lo), fl(hi)), "pick a level inside")
        pieces = [sh.common(slab(lo - 1, c)), sh.common(slab(c, hi + 1))]
        how = "at %s=%s" % (ax, fl(c))
    elif m == "tool":
        t, tsh = _obj(tool or _fail("mode=tool needs tool=<object>", "a solid or surface crossing the part")), None
        tsh = _shape(t)
        if tsh is None or tsh.isNull():
            _fail("%s has no shape" % t.Label, "give a solid or surface")
        from BOPTools import SplitAPI
        res = SplitAPI.slice(sh, [tsh], "Split")
        pieces = list(res.Solids)
        how = "by %s" % t.Label
        if len(pieces) < 2 and tsh.Solids:
            pieces = [sh.cut(tsh), sh.common(tsh)]
    elif m == "layers":
        T = _len(thickness or _fail("layers needs thickness=", "e.g. thickness=3mm"), "thickness")
        n = int(math.ceil((hi - lo) / T - 1e-9))
        if n > 200:
            _fail("that makes %d layers" % n, "use a thicker layer")
        pieces = [sh.common(slab(lo + i * T, min(hi, lo + (i + 1) * T))) for i in range(n)]
        how = "into %d layers of %s along %s" % (n, fl(T), ax)
    else:
        dims = [x for x in re.split(r"\s*[x*]\s*", str(bed or "").strip().lower()) if x]
        if len(dims) != 3:
            _fail("bed needs 'XxYxZ'", "e.g. bed=220x220x250mm")
        bx, by, bz = (_len(x, "bed") for x in dims)
        nx, ny, nz = (max(1, int(math.ceil(L / B - 1e-9))) for L, B in ((bb.XLength, bx), (bb.YLength, by),
                                                                      (bb.ZLength, bz)))
        if nx * ny * nz > 64:
            _fail("that needs %d pieces" % (nx * ny * nz), "use a bigger bed")
        sx, sy, sz = bb.XLength / nx, bb.YLength / ny, bb.ZLength / nz
        for i in range(nx):
            for j in range(ny):
                for k in range(nz):
                    pieces.append(sh.common(_box(bb.XMin + i * sx - (5 if i == 0 else 0),
                                                 bb.YMin + j * sy - (5 if j == 0 else 0),
                                                 bb.ZMin + k * sz - (5 if k == 0 else 0),
                                                 bb.XMin + (i + 1) * sx + (5 if i == nx - 1 else 0),
                                                 bb.YMin + (j + 1) * sy + (5 if j == ny - 1 else 0),
                                                 bb.ZMin + (k + 1) * sz + (5 if k == nz - 1 else 0))))
        how = "into %d x %d x %d pieces of at most %s x %s x %s" % (nx, ny, nz, fl(sx), fl(sy), fl(sz))
    pieces = [p for p in pieces if not p.isNull() and p.Solids and p.Volume > 1e-6]
    if len(pieces) < 2:
        _fail("the cut does not split %s" % o.Label, "the plane/tool must pass through the solid")
    with _guard(d):
        g = d.addObject("App::DocumentObjectGroup", "Split")
        _label(g, name, "%s pieces" % o.Label)
        labs = []
        for i, p in enumerate(pieces):
            f = _feat(d, p, None, "%s %d" % (o.Label, i + 1))
            g.addObject(f)
            labs.append(f.Label)
        _hide(o)
    vols = [p.Volume for p in pieces]
    return {"id": g.Label, "pieces": labs[:40], "volumes_mm3": [round(v, 3) for v in vols[:40]],
            "summary": "Split %s %s: %d pieces (%s), total %s." % (o.Label, how, len(pieces), ", ".join(
                _vol(v) for v in vols[:8]) + (" ..." if len(vols) > 8 else ""), _vol(sum(vols)))}


DOCS["split_solid"] = {
    "ref": "the solid to split (it is hidden; the pieces go in a group)",
    "mode": "plane (one cut at axis=at) | tool (split along another solid or surface) | layers (equal slices of "
            "thickness, for stacked laser-cut layers) | bed (grid of pieces that each fit the printer bed)",
    "axis": "plane/layers direction: x, y or z (default z)",
    "at": "plane: cut level along axis (units ok; default the middle)",
    "tool": "mode=tool: label of the cutting solid or surface",
    "thickness": "mode=layers: slice thickness, e.g. 3mm",
    "bed": "mode=bed: printer build volume 'XxYxZ', e.g. 220x220x250mm",
    "name": "label of the group of pieces",
    "example": "split_solid ref=Hull mode=plane axis=z at=20mm ; split_solid ref=Model mode=layers thickness=3mm ; "
               "split_solid ref=Case mode=bed bed=220x220x250mm",
}


# ==================================================================================================== spring
def _fuse_all(parts):
    """Fuse, falling back to a compound when OCC cannot merge (swept coils touching tori)."""
    try:
        f = parts[0].fuse(parts[1:])
        if f.isValid() and len(f.Solids) == 1 and f.Volume > 0.9 * parts[0].Volume:
            return f
    except Exception:
        pass
    return Part.makeCompound(parts)


def _coil(Dm, dw, pitch, h):
    hx = Part.makeHelix(pitch, h, Dm / 2)
    e = hx.Edges[0]
    p0 = e.valueAt(e.FirstParameter)
    prof = Part.Wire(Part.makeCircle(dw / 2, p0, e.tangentAt(e.FirstParameter)))
    return Part.Wire(hx.Edges).makePipeShell([prof], True, True), hx


@tool("spring", "Coil springs: kind=compression|extension|torsion|helix (sweep), wire=1mm diameter=10mm (outside), "
      "pitch and turns or length; reports wire length and the spring rate for steel")
def spring(kind="compression", wire="1mm", diameter="10mm", pitch=None, turns=None, length=None, leg="10mm",
           at="0,0,0", name=None):
    d = _doc()
    k = str(kind).strip().lower()
    if k not in ("compression", "extension", "torsion", "helix"):
        _fail("unknown spring kind %r" % kind, "use compression, extension, torsion or helix")
    dw, OD = _len(wire, "wire"), _len(diameter, "diameter")
    Dm = OD - dw
    if Dm < 2 * dw:
        _fail("diameter %s is too small for %s wire" % (fl(OD), fl(dw)), "outside diameter at least 3 x wire")
    if k in ("extension", "torsion"):
        P = dw * 1.1  # close-wound with a small gap (touching coils would make an invalid sweep)
    else:
        P = _len(pitch, "pitch") if pitch is not None else None
    n = _num(turns, "turns", 0.5, 500) if turns is not None else None
    if k in ("compression", "helix"):
        if P is None and n is not None and length is not None:
            P = _len(length, "length") / n
        if P is None:
            _fail("give pitch (or length and turns)", "e.g. pitch=3mm turns=8")
        if P <= dw * 1.01:
            _fail("pitch %s is not more than the wire %s: coils would overlap" % (fl(P), fl(dw)),
                  "pitch > wire, e.g. pitch=%s" % fl(dw * 3))
    if n is None:
        if length is None:
            _fail("give turns or length", "e.g. turns=8")
        n = _len(length, "length") / P
    h = P * n
    p = _pt3(at)
    sol, hx = _coil(Dm, dw, P, h)
    extra = ""
    if k == "extension":
        parts = [sol]
        for z, e_pt in ((0.0, hx.Edges[0].valueAt(hx.Edges[0].FirstParameter)),
                        (h, hx.Edges[-1].valueAt(hx.Edges[-1].LastParameter))):
            rad = Vector(e_pt.x, e_pt.y, 0).normalize()
            parts.append(Part.makeTorus(Dm / 2, dw / 2, Vector(0, 0, z), Vector(0, 0, 1).cross(rad)))
        sol = _fuse_all(parts)
        extra = ", loops at both ends"
    elif k == "torsion":
        Lg = _len(leg, "leg")
        e0, e1 = hx.Edges[0], hx.Edges[-1]
        a0, t0 = e0.valueAt(e0.FirstParameter), e0.tangentAt(e0.FirstParameter)
        a1, t1 = e1.valueAt(e1.LastParameter), e1.tangentAt(e1.LastParameter)
        path = Part.Wire([Part.makeLine(a0 - t0 * Lg, a0)] + hx.Edges + [Part.makeLine(a1, a1 + t1 * Lg)])
        prof = Part.Wire(Part.makeCircle(dw / 2, a0 - t0 * Lg, t0))
        sol = path.makePipeShell([prof], True, False)
        extra = ", legs %s" % fl(Lg)
    if not sol.Solids:
        _fail("the coil could not be swept", "try a larger pitch or diameter")
    sol.translate(p)
    with _guard(d):
        o = _feat(d, sol, name, k.capitalize() + "Spring" if k != "helix" else "Coil")
    wl = hx.Length
    G = 79300.0
    rate = G * dw ** 4 / (8 * Dm ** 3 * n)
    return {"id": o.Label, "volume_mm3": round(sol.Volume, 3), "wire_length_mm": round(wl, 3),
            "rate_n_mm": round(rate, 4), "free_length_mm": round(sol.BoundBox.ZLength, 3),
            "summary": "%s %s: wire %s, OD %s (mean %s), pitch %s, %.3g turns, coil length %s%s; wire %s long, "
                       "volume %s, rate %.3g N/mm for steel (G 79.3 GPa)." % (
                           k.capitalize() + " spring" if k != "helix" else "Helix sweep", o.Label, fl(dw), fl(OD),
                           fl(Dm), fl(P), n, fl(h), extra, fl(wl), _vol(sol.Volume), rate)}


DOCS["spring"] = {
    "kind": "compression (open coil, pitch), extension (close-wound, 10% gap, + a loop at each end), torsion "
            "(close-wound + two straight legs), helix (plain helical sweep of a round wire)",
    "wire": "wire diameter (default 1mm)",
    "diameter": "outside coil diameter (default 10mm)",
    "pitch": "compression/helix: rise per turn (> wire); extension/torsion are close-wound",
    "turns": "number of active turns",
    "length": "instead of turns (or of pitch with turns): coil length",
    "leg": "torsion: length of each straight leg (default 10mm)",
    "at": "base centre 'x,y,z'; the axis is +z",
    "name": "label",
    "example": "spring kind=compression wire=1.2mm diameter=12mm pitch=4mm turns=8",
}


# ==================================================================================================== drive_part
_CHAIN = {"25": (6.35, 3.30, 2.79), "35": (9.525, 5.08, 4.27), "40": (12.7, 7.92, 7.21), "50": (15.875, 10.16, 8.71),
          "60": (19.05, 11.91, 11.66), "06b": (9.525, 6.35, 5.3), "08b": (12.7, 8.51, 7.11),
          "10b": (15.875, 10.16, 9.1), "bike": (12.7, 7.75, 2.8)}
_BELTS = ("gt2", "gt3", "gt5", "gt8", "htd3", "htd5", "htd8", "gt1.5")


def _gear_mod(name):
    try:
        import importlib
        return importlib.import_module("freecad.gears." + name)
    except Exception as e:
        _fail("the freecad.gears add-on does not load (%s)" % e, "install 'FreeCAD Gears' from the Addon Manager")


def _with_bore(d, o, bore, h, name, default):
    if not bore:
        _label(o, name, default)
        return o
    b = _len(bore, "bore")
    d.recompute()
    bb = o.Shape.BoundBox
    if b >= min(bb.XLength, bb.YLength) * 0.8:
        _fail("bore %s is too big for this part" % fl(b), "use a smaller bore")
    c = d.addObject("Part::Cylinder", "Bore")
    c.Radius, c.Height = b / 2, h + 2
    c.Placement = FreeCAD.Placement(o.Placement.Base + Vector(0, 0, -1), FreeCAD.Rotation())
    cut = d.addObject("Part::Cut", "Bored")
    cut.Base, cut.Tool = o, c
    _hide(o, c)
    _label(o, None, default + " blank")
    _label(cut, name, default)
    return cut


@tool("drive_part", "Power-transmission parts: kind=pulley (GT2/HTD timing, teeth) | worm | internal (ring gear) | "
      "planetary (sun, planets, ring, meshed) | sprocket (chain 25/35/40/06B..., teeth) | cycloid; width, bore")
def drive_part(kind="pulley", teeth=20, module=1, belt="gt2", chain="25", planets=3, planet_teeth=None,
               width="8mm", bore=None, diameter=None, at="0,0,0", name=None):
    d = _doc()
    k = str(kind).strip().lower()
    if k not in ("pulley", "worm", "internal", "planetary", "sprocket", "cycloid"):
        _fail("unknown kind %r" % kind, "use pulley, worm, internal, planetary, sprocket or cycloid")
    z = _num(teeth, "teeth", 1, 500, True)
    m = _len(module, "module")
    Wd = _len(width, "width")
    p = _pt3(at)
    with _guard(d):
        if k == "pulley":
            bt = str(belt).strip().lower()
            if bt not in _BELTS:
                _fail("unknown belt %r" % belt, "use " + ", ".join(_BELTS))
            if z < 8:
                _fail("a timing pulley needs at least 8 teeth", "teeth=20 is common for GT2")
            o = d.addObject("Part::FeaturePython", "Pulley")
            _gear_mod("timinggear").TimingGear(o)
            o.type, o.num_teeth, o.height = bt, z, Wd
            o.Placement.Base = p
            pitch = {"gt2": 2, "gt3": 3, "gt5": 5, "gt8": 8, "htd3": 3, "htd5": 5, "htd8": 8, "gt1.5": 1.5}[bt]
            pd = pitch * z / math.pi
            o = _with_bore(d, o, bore, Wd, name, "%s pulley %dT" % (bt.upper(), z))
            desc = "%s pulley %d teeth, pitch dia %s, %s wide" % (bt.upper(), z, fl(pd), fl(Wd))
            res = {"pitch_diameter": round(pd, 3)}
        elif k == "worm":
            if z > 6:
                _fail("a worm has 1 to 6 starts (teeth), not %d" % z, "teeth=1 for a single-start worm")
            D = _len(diameter or m * 10, "diameter")
            o = d.addObject("Part::FeaturePython", "Worm")
            _gear_mod("wormgear").WormGear(o)
            o.num_teeth, o.module, o.diameter, o.height = z, m, D, Wd
            o.Placement.Base = p
            lead = math.degrees(math.atan(z * m / D))
            o = _with_bore(d, o, bore, Wd, name, "Worm m%g x%d" % (m, z))
            desc = "worm m%g, %d start(s), pitch dia %s, %s long, lead angle %.2f deg (mate: gear type=helical " \
                   "helix=%.2fdeg)" % (m, z, fl(D), fl(Wd), lead, lead)
            res = {"lead_angle_deg": round(lead, 3)}
        elif k == "internal":
            if z < 12:
                _fail("an internal gear needs at least 12 teeth", "e.g. teeth=60")
            o = d.addObject("Part::FeaturePython", "Ring")
            _gear_mod("internalinvolutegear").InternalInvoluteGear(o)
            o.module, o.num_teeth, o.height = m, z, Wd
            o.thickness = max(2.5 * m, 3.0)
            o.Placement.Base = p
            _label(o, name, "Ring gear m%g z%d" % (m, z))
            desc = "internal gear m%g, %d teeth, pitch dia %s, %s wide" % (m, z, fl(m * z), fl(Wd))
            res = {"pitch_diameter": round(m * z, 3)}
        elif k == "planetary":
            n = _num(planets, "planets", 2, 8, True)
            zp = _num(planet_teeth, "planet_teeth", 8, 300, True) if planet_teeth is not None else max(12, z // 2)
            zr = z + 2 * zp
            if (z + zr) % n:
                ok = [q for q in range(2, 9) if (z + zr) % q == 0]
                _fail("%d planets cannot be spaced evenly: sun %d + ring %d teeth = %d is not divisible by %d" % (
                    n, z, zr, z + zr, n), "use planets=%s, or change teeth/planet_teeth" % (
                    " or ".join(map(str, ok)) if ok else "another count"))
            a = m * (z + zp) / 2.0
            if 2 * a * math.sin(math.pi / n) <= m * (zp + 2):
                _fail("%d planets of %d teeth would touch each other" % (n, zp), "use fewer or smaller planets")
            inv = _gear_mod("involutegear").InvoluteGear
            g = d.addObject("App::DocumentObjectGroup", "Planetary")
            _label(g, name, "Planetary")
            sun = d.addObject("Part::FeaturePython", "Sun")
            inv(sun)
            sun.module, sun.num_teeth, sun.height = m, z, Wd
            sun.Placement.Base = p
            g.addObject(sun)
            _label(sun, None, "%s sun" % g.Label)
            d.recompute()
            worst = 0.0
            pls = []
            for i in range(n):
                th = 360.0 * i / n
                pl = d.addObject("Part::FeaturePython", "Planet")
                inv(pl)
                pl.module, pl.num_teeth, pl.height = m, zp, Wd
                base_rot = th * (1 + float(z) / zp)
                best = None
                for extra in (0.0, 180.0 / zp):
                    pl.Placement = FreeCAD.Placement(p + Vector(a * math.cos(math.radians(th)),
                                                                a * math.sin(math.radians(th)), 0),
                                                     FreeCAD.Rotation(Vector(0, 0, 1), base_rot + extra))
                    d.recompute()
                    ov = pl.Shape.common(sun.Shape).Volume
                    if best is None or ov < best[0]:
                        best = (ov, extra)
                pl.Placement.Rotation = FreeCAD.Rotation(Vector(0, 0, 1), base_rot + best[1])
                worst = max(worst, best[0])
                g.addObject(pl)
                _label(pl, None, "%s planet %d" % (g.Label, i + 1))
                pls.append(pl)
            ring = d.addObject("Part::FeaturePython", "Ring")
            _gear_mod("internalinvolutegear").InternalInvoluteGear(ring)
            ring.module, ring.num_teeth, ring.height = m, zr, Wd
            ring.thickness = max(2.5 * m, 3.0)
            best = None
            for extra in (0.0, 180.0 / zr):
                ring.Placement = FreeCAD.Placement(p, FreeCAD.Rotation(Vector(0, 0, 1), extra))
                d.recompute()
                ov = sum(ring.Shape.common(q.Shape).Volume for q in pls)
                if best is None or ov < best[0]:
                    best = (ov, extra)
            ring.Placement.Rotation = FreeCAD.Rotation(Vector(0, 0, 1), best[1])
            worst = max(worst, best[0])
            g.addObject(ring)
            _label(ring, None, "%s ring" % g.Label)
            d.recompute()
            o = g
            ratio = 1 + float(zr) / z
            desc = "planetary m%g: sun %d, %d planets x %d, ring %d teeth; carrier radius %s; ratio %.4g:1 (sun in, " \
                   "carrier out, ring fixed); tooth overlap %.3g mm3" % (m, z, n, zp, zr, fl(a), ratio, worst)
            res = {"ratio": round(ratio, 5), "ring_teeth": zr, "carrier_radius": round(a, 4),
                   "overlap_mm3": round(worst, 4)}
        elif k == "sprocket":
            c = str(chain).strip().lower()
            if c not in _CHAIN:
                _fail("unknown chain %r" % chain, "use " + ", ".join(_CHAIN))
            if z < 6:
                _fail("a sprocket needs at least 6 teeth", "e.g. teeth=12")
            P, Dr, T = _CHAIN[c]
            from fcsprocket import fcsprocket, sprocket as _spk
            w = fcsprocket.FCWireBuilder()
            _spk.CreateSprocket(w, P, z, Dr)
            face = Part.Face(Part.Wire([x.toShape() for x in w.wire]))
            sh = face.extrude(Vector(0, 0, T))
            sh.translate(p)
            o = d.addObject("Part::Feature", "Sprocket")
            o.Shape = sh
            pd = P / math.sin(math.pi / z)
            o = _with_bore(d, o, bore, T, name, "Sprocket %s %dT" % (c.upper(), z))
            desc = "sprocket for chain %s (pitch %s, roller %s), %d teeth, pitch dia %s, %s thick" % (
                c.upper(), fl(P), fl(Dr), z, fl(pd), fl(T))
            res = {"pitch_diameter": round(pd, 3)}
        else:
            o = d.addObject("Part::FeaturePython", "Cycloid")
            _gear_mod("cycloidgear").CycloidGear(o)
            o.module, o.num_teeth, o.height = m, z, Wd
            o.Placement.Base = p
            o = _with_bore(d, o, bore, Wd, name, "Cycloid gear m%g z%d" % (m, z))
            desc = "cycloid gear m%g, %d teeth, pitch dia %s, %s wide" % (m, z, fl(m * z), fl(Wd))
            res = {"pitch_diameter": round(m * z, 3)}
        d.recompute()
        if k != "planetary" and (o.Shape.isNull() or not o.Shape.Solids):
            _fail("the %s could not be built" % k, "check teeth/module/width")
    res.update({"id": o.Label, "summary": "%s: %s." % (o.Label, desc)})
    return res


DOCS["drive_part"] = {
    "kind": "pulley (timing belt pulley) | worm | internal (ring gear) | planetary (sun + planets + ring, placed "
            "meshing) | sprocket (roller chain) | cycloid (cycloidal gear); spur/helical/bevel/rack are in gear",
    "teeth": "teeth (pulley/sprocket/gear), starts for a worm (1-6), sun teeth for planetary",
    "module": "tooth size in mm for worm/internal/planetary/cycloid (default 1)",
    "belt": "pulley belt profile: gt2 (default), gt3, gt5, gt8, htd3, htd5, htd8, gt1.5",
    "chain": "sprocket chain: 25, 35, 40, 50, 60 (ANSI), 06b, 08b, 10b (ISO), bike",
    "planets": "planetary: number of planets (default 3); (sun + ring) must divide by it",
    "planet_teeth": "planetary: planet teeth (default sun/2, at least 12); ring = sun + 2 x planet",
    "width": "face width / length along +z (default 8mm; sprockets use the chain's standard thickness)",
    "bore": "shaft hole diameter (pulley, worm, sprocket, cycloid)",
    "diameter": "worm pitch diameter (default 10 x module)",
    "at": "centre of the bottom face 'x,y,z'",
    "name": "label",
    "example": "drive_part kind=pulley belt=gt2 teeth=20 width=7mm bore=5mm ; drive_part kind=planetary teeth=24 "
               "planet_teeth=12 planets=3 module=1",
}


# ==================================================================================================== hardware
_HW = {"heat_insert": "IUTHeatInsert", "insert": "IUTHeatInsert", "standoff": "PCBStandoff", "spacer": "PCBSpacer",
       "threaded_rod": "ThreadedRod", "rod": "ThreadedRod", "dowel": "ISO2338", "pin": "ISO8734",
       "circlip": "DIN471", "circlip_bore": "DIN472", "tslot_nut": "GN505", "pem_nut": "PEMPressNut",
       "pem_standoff": "PEMStandoff", "pem_stud": "PEMStud", "rivet": None}


def _size_key(s):
    t = re.sub(r"[()\s]|mm", "", str(s)).lower().lstrip("m")
    try:
        return float(t)
    except ValueError:
        return None


@tool("hardware", "Hardware not covered by fastener: kind=heat_insert|standoff|spacer|threaded_rod|dowel|pin|circlip|"
      "circlip_bore|tslot_nut|pem_nut|pem_standoff|pem_stud|rivet, size=M3 or 6mm, length, at=, direction")
def hardware(kind, size="M3", length=None, at="0,0,0", direction="down", name=None):
    d = _doc()
    k = str(kind).strip().lower()
    if k not in _HW:
        _fail("unknown hardware %r" % kind, "use " + ", ".join(_HW))
    p = _pt3(at)
    dv = _dir(direction)
    L = _len(length, "length") if length is not None else None
    want = _size_key(size)
    if want is None:
        _fail("cannot read size %r" % size, "e.g. size=M3 or size=6mm")
    with _guard(d):
        if k == "rivet":
            dd = want
            if L is None:
                _fail("a rivet needs length=", "e.g. size=4mm length=10mm")
            R, hh = 0.875 * dd, 0.6 * dd
            rs = (R ** 2 + hh ** 2) / (2 * hh)
            head = Part.makeSphere(rs, Vector(0, 0, hh - rs)).common(Part.makeCylinder(R, hh))
            sh = head.fuse(Part.makeCylinder(dd / 2, L, Vector(0, 0, -L))).removeSplitter()
            o = _feat(d, sh, None, "Rivet")
            std, desc = "round-head rivet", "rivet %s x %s, head %s" % (fl(dd), fl(L), fl(2 * R))
        else:
            try:
                import FastenersCmd
            except Exception as e:
                _fail("the Fasteners add-on does not load (%s)" % e, "install 'Fasteners' from the Addon Manager")
            std = _HW[k]
            o = d.addObject("Part::FeaturePython", "Hardware")
            FastenersCmd.FSScrewObject(o, std, None)
            dia = [x for x in o.getEnumerationsOfProperty("Diameter") if x not in ("Auto", "Custom")]
            hit = [x for x in dia if _size_key(x) is not None and abs(_size_key(x) - want) < 1e-6]
            if not hit:
                _fail("%s has no size %s" % (std, size), "sizes: " + ", ".join(dia))
            o.Diameter = hit[0]
            if L is not None:
                if "Length" not in o.PropertiesList:
                    _fail("%s has no length to set" % k, "leave length out")
                en = o.getEnumerationsOfProperty("Length")
                if en:
                    d.recompute()
                    en = o.getEnumerationsOfProperty("Length")
                    opts = [x for x in en if x != "Custom"]
                    best = min(opts, key=lambda x: abs(float(x) - L)) if opts else None
                    if best is not None and abs(float(best) - L) < 0.51:
                        o.Length = best
                    elif "Custom" in en and "LengthCustom" in o.PropertiesList:
                        o.Length = "Custom"
                        o.LengthCustom = L
                    else:
                        _fail("%s %s comes in lengths %s" % (std, hit[0], ", ".join(opts)), "pick one of those")
                else:
                    o.Length = L
            d.recompute()
            if o.Shape.isNull() or not o.Shape.Solids:
                _fail("the %s could not be built" % k, "try another size")
            desc = "%s %s%s" % (std, hit[0], (" x %s" % fl(L)) if L else "")
        o.Placement = FreeCAD.Placement(p, FreeCAD.Rotation(Vector(0, 0, -1), dv))
        if k == "rivet" or name:
            _label(o, name, o.Label)
        d.recompute()
    bb = o.Shape.BoundBox
    return {"id": o.Label, "standard": std, "volume_mm3": round(o.Shape.Volume, 3),
            "size": [round(bb.XLength, 3), round(bb.YLength, 3), round(bb.ZLength, 3)],
            "summary": "%s: %s at %s, envelope %s x %s x %s." % (o.Label, desc, _pt(p), fl(bb.XLength),
                                                               fl(bb.YLength), fl(bb.ZLength))}


DOCS["hardware"] = {
    "kind": "heat_insert (brass insert for plastic), standoff (male-female PCB standoff), spacer (female-female), "
            "threaded_rod, dowel (ISO 2338), pin (hardened ISO 8734), circlip (shaft, DIN 471), circlip_bore (DIN "
            "472), tslot_nut (GN 505), pem_nut / pem_standoff / pem_stud (sheet-metal press-ins), rivet",
    "size": "thread M3 or diameter 6mm (circlips: the shaft/bore diameter)",
    "length": "length where the part has one (standoff, spacer, rod, dowel, pin, rivet); snapped to stock lengths",
    "at": "insertion point 'x,y,z' (head/top sits here)",
    "direction": "which way the body points from at (default down; up, x, -y or '0,0,-1')",
    "name": "label",
    "example": "hardware kind=heat_insert size=M3 at=10,10,5 ; hardware kind=dowel size=6mm length=20mm ; hardware "
               "kind=standoff size=M3 length=10mm direction=up",
}


# ==================================================================================================== mech_joint
_MJ = {"parallel": 6, "perpendicular": 7, "angle": 8, "rack_pinion": 9, "screw": 10, "gears": 11, "belt": 12}


@tool("mech_joint", "Assembly joints beyond assembly_joint: kind=gears|belt (radius1, radius2) | rack_pinion "
      "(radius) | screw (pitch) | angle (angle) | parallel | perpendicular between part1/at1 and part2/at2; "
      "kind=limits joint=<revolute/slider> min max")
def mech_joint(kind, part1=None, at1=None, part2=None, at2=None, radius1=None, radius2=None, pitch=None, angle=None,
               joint=None, min=None, max=None, assembly=None, name=None):
    from . import mfg
    d = _doc()
    k = str(kind).strip().lower().replace("-", "_")
    if k == "limits":
        if not joint:
            _fail("limits needs joint=<label>", "e.g. joint='Revolute Base-Lid' min=0deg max=110deg")
        j = _obj(joint)
        jt = getattr(j, "JointType", None)
        if jt not in ("Revolute", "Slider", "Cylindrical"):
            _fail("%s is a %s joint" % (j.Label, jt or "non"), "limits apply to revolute, slider or cylindrical")
        if min is None and max is None:
            _fail("give min and/or max", "revolute: min=0deg max=110deg; slider: min=0mm max=50mm")
        rot = jt == "Revolute"
        conv = (lambda v: _ang(v, "limit")) if rot else (lambda v: _len(v, "limit", positive=False))
        lo = conv(min) if min is not None else None
        hi = conv(max) if max is not None else None
        if lo is not None and hi is not None and lo >= hi:
            _fail("min must be below max", "e.g. min=0deg max=90deg")
        pre = "Angle" if rot else "Length"
        if lo is not None:
            setattr(j, "Enable%sMin" % pre, True)
            setattr(j, "%sMin" % pre, lo)
        if hi is not None:
            setattr(j, "Enable%sMax" % pre, True)
            setattr(j, "%sMax" % pre, hi)
        f = (lambda v: "%g deg" % v) if rot else fl
        return {"id": j.Label, "summary": "%s limits: %s to %s." % (
            j.Label, f(lo) if lo is not None else "free", f(hi) if hi is not None else "free")}
    if k not in _MJ:
        _fail("unknown kind %r" % kind, "use " + ", ".join(list(_MJ) + ["limits"]))
    import JointObject
    a = mfg._assembly(assembly)
    if not part1 or not part2:
        _fail("a joint needs part1 and part2", "e.g. part1=Gear1 at1=circle part2=Gear2 at2=circle")
    o1, o2 = mfg._solid(part1), mfg._solid(part2)
    members = [o for o in a.Group if hasattr(o, "Shape") and o.TypeId != "Assembly::JointGroup"]
    for o in (o1, o2):
        if o not in members:
            _fail("%s is not in assembly %s" % (o.Label, a.Label), "parts: " + ", ".join(x.Label for x in members))
    if o1 is o2:
        _fail("part1 and part2 are the same", "pick two parts")
    vals = {}
    if k in ("gears", "belt"):
        if radius1 is None or radius2 is None:
            _fail("%s needs radius1 and radius2 (pitch radii)" % k, "e.g. radius1=20mm radius2=40mm (ratio 2:1)")
        vals = {"Distance": _len(radius1, "radius1"), "Distance2": _len(radius2, "radius2")}
    elif k == "rack_pinion":
        vals = {"Distance": _len(radius1 or _fail("rack_pinion needs radius1 (pinion pitch radius)", "radius1=10mm"),
                                 "radius1")}
    elif k == "screw":
        vals = {"Distance": _len(pitch or _fail("screw needs pitch=", "e.g. pitch=2mm (advance per turn)"), "pitch")}
    elif k == "angle":
        vals = {"Angle": _ang(angle if angle is not None else _fail("angle needs angle=", "angle=30deg"), "angle")}
    e1 = mfg._element(o1, at1 or ("circle" if k in ("gears", "belt", "rack_pinion", "screw") else "top"), "at1")
    e2 = mfg._element(o2, at2 or ("circle" if k in ("gears", "belt", "screw") else "top"), "at2")
    before = mfg._plc_snap(members)
    jg = [o for o in a.Group if o.TypeId == "Assembly::JointGroup"]
    jg = jg[0] if jg else a.newObject("Assembly::JointGroup", "Joints")
    j = jg.newObject("App::FeaturePython", "Joint")
    JointObject.Joint(j, _MJ[k])
    _label(j, name, "%s %s-%s" % (k.replace("_", " ").capitalize(), o1.Label, o2.Label))
    for p_, v in vals.items():
        setattr(j, p_, v)
    j.Proxy.setJointConnectors(j, [[o1, [e1, e1]], [o2, [e2, e2]]])
    rc = a.solve()
    d.recompute()
    if rc != 0:
        _fail("joint %s could not be solved (code %s)" % (j.Label, rc), "the spots contradict other joints; try "
              "other faces/edges")
    mv = mfg._moved(members, before)
    vt = ", ".join("%s %s" % (p_.lower(), ("%g deg" % v) if p_ == "Angle" else fl(v)) for p_, v in vals.items())
    return {"id": j.Label, "assembly": a.Label, "moved": mv, "summary": "%s joint %s between %s.%s and %s.%s%s; %s." % (
        k.replace("_", "-"), j.Label, o1.Label, e1, o2.Label, e2, (" (%s)" % vt) if vt else "",
        "; ".join("%s moved %s" % (m_["part"], fl(m_["moved"])) for m_ in mv) or "nothing had to move")}


DOCS["mech_joint"] = {
    "kind": "gears (two parts turn together, ratio radius2/radius1, opposite ways) | belt (same, same direction) "
            "| rack_pinion | screw (turning moves along, pitch per turn) | angle | parallel | perpendicular | limits "
            "(min/max on an existing revolute/slider/cylindrical joint)",
    "part1": "first part (in an assembly made with assembly_joint action=create)",
    "at1": "where on part1: top/bottom/left/right/front/back, circle, circle:top, FaceN/EdgeN/VertexN (default "
           "circle for gears/belt/rack/screw, top otherwise)",
    "part2": "second part",
    "at2": "where on part2 (same words)",
    "radius1": "gears/belt: pitch radius of part1; rack_pinion: pinion pitch radius",
    "radius2": "gears/belt: pitch radius of part2",
    "pitch": "screw: advance per turn",
    "angle": "angle joint: angle between the two spots' normals",
    "joint": "limits: label of the joint to limit",
    "min": "limits: lowest angle (revolute) or position (slider)",
    "max": "limits: highest angle or position",
    "assembly": "assembly label (default the only one)",
    "name": "joint label",
    "example": "mech_joint kind=gears part1=Gear1 part2=Gear2 radius1=20mm radius2=40mm ; mech_joint kind=limits "
               "joint='Revolute Base-Lid' min=0deg max=110deg",
}


# ==================================================================================================== motion_study
@tool("motion_study", "Drive an assembly joint through its range (revolute: start=0deg end=110deg, slider: 0mm..50mm) "
      "in steps; reports where the moving part goes and any collisions; frames=folder saves pictures (GUI)")
def motion_study(joint, start=None, end=None, steps=8, frames=None, assembly=None):
    import UtilsAssembly
    d = _doc()
    j = _obj(joint)
    jt = getattr(j, "JointType", None)
    if jt not in ("Revolute", "Slider", "Cylindrical"):
        _fail("%s is a %s joint" % (j.Label, jt or "non"), "drive a revolute, slider or cylindrical joint")
    n = _num(steps, "steps", 1, 200, True)
    rot = jt != "Slider"
    conv = (lambda v: _ang(v, "start/end")) if rot else (lambda v: _len(v, "start/end", positive=False))
    pre = "Angle" if rot else "Length"
    lo = conv(start) if start is not None else (getattr(j, pre + "Min") if getattr(j, "Enable%sMin" % pre, False)
                                                 else 0.0)
    hi = conv(end) if end is not None else (getattr(j, pre + "Max") if getattr(j, "Enable%sMax" % pre, False)
                                             else None)
    if hi is None:
        _fail("give end= (or set limits with mech_joint kind=limits)", "e.g. start=0deg end=110deg")
    if hasattr(lo, "Value"):
        lo = lo.Value
    if hasattr(hi, "Value"):
        hi = hi.Value
    if abs(hi - lo) < 1e-9:
        _fail("start and end are the same", "give a range")
    jcs = UtilsAssembly.getJcsGlobalPlc(j.Placement1, j.Reference1)
    mover = UtilsAssembly.getMovingPart(j.Reference2) if hasattr(UtilsAssembly, "getMovingPart") else None
    if mover is None:
        mover = j.Reference2[0]
    asm = None
    for x in mover.InList:
        if x.TypeId == "Assembly::AssemblyObject":
            asm = x
    asm = asm or (_obj(assembly) if assembly else None)
    others = [o for o in (asm.Group if asm else d.Objects) if o is not mover and hasattr(o, "Shape") and
              o.TypeId not in _CONTAINERS and not o.Shape.isNull() and o.Shape.Solids]
    axis = jcs.Rotation.multVec(Vector(0, 0, 1))
    ctr = jcs.Base
    keep = FreeCAD.Placement(mover.Placement)
    rows, hits, pics = [], [], []
    try:
        for i in range(n + 1):
            v = lo + (hi - lo) * i / n
            if rot:
                mv = FreeCAD.Placement(Vector(), FreeCAD.Rotation(axis, v), ctr)
            else:
                mv = FreeCAD.Placement(axis * v, FreeCAD.Rotation())
            mover.Placement = mv.multiply(keep)
            d.recompute()
            c = mover.Shape.BoundBox.Center
            clash = []
            mb = mover.Shape.BoundBox
            for o in others:
                if not mb.intersect(o.Shape.BoundBox):  # box test first: a whole house must not mean 1000 booleans
                    continue
                ov = mover.Shape.common(o.Shape).Volume
                if ov > 1e-3:
                    clash.append("%s %s" % (o.Label, _vol(ov)))
            val = ("%g deg" % round(v, 4)) if rot else fl(v)
            rows.append({"at": val, "centre": [round(x, 3) for x in c], "clash": clash})
            if clash:
                hits.append("%s: %s" % (val, ", ".join(clash)))
            if frames and FreeCAD.GuiUp:
                import FreeCADGui
                os.makedirs(frames, exist_ok=True)
                f = os.path.join(frames, "frame_%03d.png" % i)
                FreeCADGui.ActiveDocument.ActiveView.saveImage(f, 1280, 720, "White")
                pics.append(f)
    finally:
        mover.Placement = keep
        d.recompute()
    note = ""
    if frames and not FreeCAD.GuiUp:
        note = " Frames need the FreeCAD window; none saved."
    elif pics:
        note = " %d frames in %s." % (len(pics), frames)
    f = (lambda x: "%g deg" % x) if rot else fl
    return {"id": j.Label, "moving": mover.Label, "steps": rows[:60], "collisions": hits[:30], "frames": pics[:5],
            "summary": "%s moved %s from %s to %s in %d steps about/along %s joint %s: %s.%s" % (
                mover.Label, "turning" if rot else "sliding", f(lo), f(hi), n, jt.lower(), j.Label,
                ("collides at " + "; ".join(hits[:6])) if hits else "no collisions", note)}


DOCS["motion_study"] = {
    "joint": "label of a revolute, slider or cylindrical joint (from assembly_joint)",
    "start": "start angle (revolute, e.g. 0deg) or position (slider, e.g. 0mm); default the joint's min limit or 0",
    "end": "end angle / position; default the joint's max limit",
    "steps": "number of steps (default 8); each step is checked for collisions with every other part",
    "frames": "folder for PNG frames of each step (only with the FreeCAD window open)",
    "assembly": "assembly label if the part is not in one directly",
    "example": "motion_study joint='Revolute Base-Lid' start=0deg end=110deg steps=11",
}


# ==================================================================================================== airfoil
def _naca(code, n=60):
    s = str(code).strip().upper().replace("NACA", "").strip()
    if not re.match(r"^\d{4}$", s):
        _fail("cannot read NACA %r" % code, "use a 4-digit section like 2412 or 0012 (or file= a Selig .dat)")
    m, p, t = int(s[0]) / 100.0, int(s[1]) / 10.0, int(s[2:]) / 100.0
    if t <= 0:
        _fail("NACA %s has zero thickness" % s, "the last two digits are thickness in %, e.g. 0012")
    up, lo = [], []
    for i in range(n + 1):
        x = 0.5 * (1 - math.cos(math.pi * i / n))
        yt = 5 * t * (0.2969 * math.sqrt(x) - 0.1260 * x - 0.3516 * x ** 2 + 0.2843 * x ** 3 - 0.1036 * x ** 4)
        if m and p:
            yc = m / p ** 2 * (2 * p * x - x * x) if x < p else m / (1 - p) ** 2 * ((1 - 2 * p) + 2 * p * x - x * x)
            dy = 2 * m / p ** 2 * (p - x) if x < p else 2 * m / (1 - p) ** 2 * (p - x)
        else:
            yc, dy = 0.0, 0.0
        th = math.atan(dy)
        up.append((x - yt * math.sin(th), yc + yt * math.cos(th)))
        lo.append((x + yt * math.sin(th), yc - yt * math.cos(th)))
    return list(reversed(up)) + lo[1:], "NACA " + s


def _selig(path):
    if not os.path.isfile(str(path)):
        _fail("no airfoil file %s" % path, "give a Selig .dat file (name line, then x y rows TE->upper->LE->lower)")
    pts = []
    for ln in open(path, errors="replace").read().splitlines()[1:]:
        q = ln.split()
        if len(q) >= 2:
            try:
                pts.append((float(q[0]), float(q[1])))
            except ValueError:
                pass
    if len(pts) < 10:
        _fail("%s has too few points" % path, "a Selig file lists 30+ x y pairs")
    return pts, os.path.basename(str(path))


def _section(pts, chord, twist, at):
    """Section in the XZ plane (chord along x, thickness along z), twisted about the quarter chord."""
    a = math.radians(-twist)
    vs = []
    for x, y in pts:
        x0, z0 = (x - 0.25) * chord, y * chord
        vs.append(Vector(at.x + 0.25 * chord + x0 * math.cos(a) - z0 * math.sin(a), at.y,
                         at.z + x0 * math.sin(a) + z0 * math.cos(a)))
    if (vs[0] - vs[-1]).Length > 1e-6:
        vs.append(vs[0])
    else:
        vs[-1] = vs[0]
    c = Part.BSplineCurve()
    c.interpolate(vs[:-1] + [vs[0]])
    # lofts of fine BSpline sections give wrong volumes in OCC: use a dense polygon of the curve
    q = c.toShape().discretize(241)
    q[-1] = q[0]
    return Part.makePolygon(q)


@tool("airfoil", "Airfoil section or wing: naca=2412 (or file=Selig .dat), chord; with span: a lofted wing with "
      "tip_chord (taper), sweep, dihedral, twist (washout); mirror=true makes both halves")
def airfoil(naca="0012", file=None, chord="200mm", span=None, tip_chord=None, sweep="0deg", dihedral="0deg",
            twist="0deg", mirror=False, at="0,0,0", name=None):
    d = _doc()
    pts, nm = _selig(file) if file else _naca(naca)
    c = _len(chord, "chord")
    p = _pt3(at)
    root = _section(pts, c, 0.0, p)
    if span is None:
        f = Part.Face(root)
        with _guard(d):
            o = _feat(d, f, name, nm.replace(" ", ""))
        return {"id": o.Label, "area_mm2": round(f.Area, 3), "summary": "%s section, chord %s: area %s, thickness "
                "%s." % (nm, fl(c), _area(f.Area), fl(f.BoundBox.ZLength))}
    b = _len(span, "span")
    ct = _len(tip_chord, "tip_chord") if tip_chord is not None else c
    sw, dh, tw = _ang(sweep, "sweep"), _ang(dihedral, "dihedral"), _ang(twist, "twist")
    if abs(sw) >= 70 or abs(dh) >= 45 or abs(tw) >= 20:
        _fail("sweep/dihedral/twist out of range", "sweep < 70deg, dihedral < 45deg, twist < 20deg")
    tp = p + Vector(b * math.tan(math.radians(sw)) + 0.25 * (c - ct), b, b * math.tan(math.radians(dh)))
    tip = _section(pts, ct, tw, tp)
    wing = Part.makeLoft([root, tip], True, True)
    if _bool(mirror, "mirror"):
        m = wing.mirror(p, Vector(0, 1, 0))
        wing = wing.fuse(m).removeSplitter()
    if not wing.Solids:
        _fail("the wing loft failed", "check the airfoil file / sizes")
    with _guard(d):
        o = _feat(d, wing, name, "Wing")
    lam = ct / c
    area = b * (c + ct) / 2 * (2 if _bool(mirror, "mirror") else 1)
    full_span = b * (2 if _bool(mirror, "mirror") else 1)
    mac = 2.0 / 3 * c * (1 + lam + lam ** 2) / (1 + lam)
    return {"id": o.Label, "volume_mm3": round(wing.Volume, 3), "wing_area_mm2": round(area, 3),
            "aspect_ratio": round(full_span ** 2 / area, 4), "mac_mm": round(mac, 3),
            "summary": "%s wing %s: span %s, root %s, tip %s (taper %.2f), sweep %g, dihedral %g, twist %g deg; wing "
                       "area %s, aspect ratio %.2f, MAC %s, volume %s." % (
                           nm, o.Label, fl(full_span), fl(c), fl(ct), lam, sw, dh, tw, _area(area),
                           full_span ** 2 / area, fl(mac), _vol(wing.Volume))}


DOCS["airfoil"] = {
    "naca": "4-digit NACA section, e.g. 0012 (symmetric 12%), 2412, 4415",
    "file": "instead of naca: a Selig-format .dat file (name line, then x y pairs)",
    "chord": "root chord (default 200mm); the section lies in the XZ plane, leading edge at at",
    "span": "half-span along +y; omit for a flat 2D section face",
    "tip_chord": "tip chord (default = chord, no taper)",
    "sweep": "leading-edge sweep angle (quarter-chord based), e.g. 10deg",
    "dihedral": "dihedral angle, e.g. 5deg",
    "twist": "tip washout (nose down), e.g. 2deg",
    "mirror": "true mirrors across the root to make both wing halves",
    "at": "leading edge of the root 'x,y,z'",
    "name": "label",
    "example": "airfoil naca=2412 chord=180mm span=600mm tip_chord=120mm sweep=5deg dihedral=3deg twist=2deg "
               "mirror=true",
}


# ==================================================================================================== drone_calc
@tool("drone_calc", "Drone sizing: all-up weight from solids with materials (refs) + extra weight, thrust/weight with "
      "motors x thrust, hover current and flight time from battery='4S 1500mAh', CG vs. thrust centre", mutates=False)
def drone_calc(refs=None, weight=None, motors=4, thrust=None, battery=None, efficiency="6", current=None,
               usable="0.8", motor_refs=None):
    d = _doc()
    nm = _num(motors, "motors", 1, 16, True)
    mass_g, mom = 0.0, Vector()
    missing = []
    for lab in _items(refs):
        o, sh = _solid(lab)
        rho, _m = _density_of(o)
        if rho is None:
            missing.append(o.Label)
            continue
        kg = sh.Volume * 1e-9 * rho
        mass_g += kg * 1000
        mom += sh.CenterOfMass * (kg * 1000)
    if missing:
        _fail("no material on %s" % ", ".join(missing), "set one: material ref=%s name=PLA (or density=)" % missing[0])
    extra = 0.0
    if weight is not None:
        m = re.match(r"^\s*(\d+(?:\.\d+)?)\s*(g|kg|lb|oz)?\s*$", str(weight).lower())
        if not m:
            _fail("cannot read weight %r" % weight, "e.g. weight=350g (battery, electronics not modelled)")
        extra = float(m.group(1)) * {"g": 1, None: 1, "kg": 1000, "lb": 453.592, "oz": 28.3495}[m.group(2)]
    auw = mass_g + extra
    if auw <= 0:
        _fail("all-up weight is 0", "give refs= (solids with material) and/or weight=")
    out = {"auw_g": round(auw, 2)}
    lines = ["all-up weight %.1f g" % auw]
    if thrust is not None:
        m = re.match(r"^\s*(\d+(?:\.\d+)?)\s*(g|kg|n|gf)?\s*$", str(thrust).lower())
        if not m:
            _fail("cannot read thrust %r" % thrust, "max thrust per motor, e.g. thrust=800g or 7.8N")
        t = float(m.group(1)) * {"g": 1, None: 1, "gf": 1, "kg": 1000, "n": 101.97}[m.group(2)]
        tw = nm * t / auw
        out["thrust_to_weight"] = round(tw, 3)
        lines.append("thrust/weight %.2f:1 (%d x %.0f g)%s" % (tw, nm, t, " - underpowered, aim for 2:1 or more"
                                                               if tw < 2 else ""))
    if battery is not None:
        m = re.match(r"^\s*(\d+)\s*s\s*(\d+(?:\.\d+)?)\s*(mah|ah)\s*$", str(battery).lower().replace(" ", ""))
        if not m:
            _fail("cannot read battery %r" % battery, "e.g. battery='4S 1500mAh'")
        cells, cap = int(m.group(1)), float(m.group(2)) * (1 if m.group(3) == "ah" else 1e-3)
        V = cells * 3.7
        u = _num(usable, "usable", 0.1, 1.0)
        if current is not None:
            I = _num(current, "current", 0.01, 1000)
            how = "given hover current"
        else:
            eff = _num(efficiency, "efficiency", 1, 30)
            I = auw / eff / V
            how = "hover at %g g/W" % eff
        tmin = cap * u / I * 60
        out.update({"hover_current_a": round(I, 3), "flight_time_min": round(tmin, 2), "battery_v": round(V, 2)})
        lines.append("hover %.2f A at %.1f V (%s), flight time %.1f min using %d%% of %g mAh" % (
            I, V, how, tmin, u * 100, cap * 1000))
    mot = [_obj(x) for x in _items(motor_refs)] if motor_refs else [
        o for o in d.Objects if "motor" in o.Label.lower() and _shape(o) is not None and not _shape(o).isNull()
        and _shape(o).Solids and not any(p.TypeId not in _CONTAINERS for p in o.InList)]
    if mass_g > 0 and mot:
        cg = mom * (1.0 / mass_g)
        tc = Vector()
        for o in mot:
            tc += _shape(o).BoundBox.Center
        tc = tc * (1.0 / len(mot))
        off = math.hypot(cg.x - tc.x, cg.y - tc.y)
        span = max((_shape(o).BoundBox.Center - tc).Length for o in mot) or 1.0
        out.update({"cg_mm": [round(x, 3) for x in cg], "thrust_centre_mm": [round(x, 3) for x in tc],
                    "cg_offset_mm": round(off, 3)})
        warn = " - rebalance (more than 5% of the arm)" if off > 0.05 * span else ""
        lines.append("CG %s is %s from the thrust centre%s" % (_pt(cg), fl(off), warn))
    out.update({"id": (_items(refs) or ["drone"])[0], "summary": "Drone: " + "; ".join(lines) + "."})
    return out


DOCS["drone_calc"] = {
    "refs": "modelled parts with a material/density (frame, arms...); their mass and CG count",
    "weight": "extra weight not modelled: 350g, 0.4kg, 12oz (battery, electronics)",
    "motors": "number of motors (default 4)",
    "thrust": "max static thrust per motor from the motor/prop chart: 800g, 1.2kg or 7.8N",
    "battery": "LiPo pack 'cells S capacity': '4S 1500mAh' (3.7 V per cell)",
    "efficiency": "hover efficiency in g/W from the motor chart (default 6) when current is not given",
    "current": "measured/known total hover current in A (overrides efficiency)",
    "usable": "fraction of capacity used (default 0.8)",
    "motor_refs": "motor parts for the thrust centre (default: solids whose label contains 'motor')",
    "example": "drone_calc refs=Frame,Arms weight=420g motors=4 thrust=900g battery='4S 1500mAh' efficiency=5",
}


# ==================================================================================================== surface_analysis
def _samples(f, n=5):
    u0, u1, v0, v1 = f.ParameterRange
    out = []
    for i in range(n):
        for j in range(n):
            u = u0 + (u1 - u0) * (i + 0.5) / n
            v = v0 + (v1 - v0) * (j + 0.5) / n
            try:
                p = f.Surface.value(u, v)
                if f.isInside(p, 1e-4, True):
                    out.append((u, v))
            except Exception:
                pass
    return out or [((u0 + u1) / 2, (v0 + v1) / 2)]


def _draft_faces(sh, pull, mn):
    rows = []
    for i, f in enumerate(sh.Faces):
        angs = []
        for u, v in _samples(f):
            try:
                n = f.normalAt(u, v)
            except Exception:
                continue
            angs.append(90.0 - math.degrees(math.acos(max(-1.0, min(1.0, n.dot(pull))))))
        if not angs:
            continue
        worst = min(angs, key=abs)
        cls = "flat" if min(abs(a) for a in angs) > 89.9 else ("ok" if worst >= mn else "undercut" if worst <= -mn
                                                               else "needs draft")
        rows.append((i + 1, cls, worst, f.Area))
    return rows


@tool("surface_analysis", "Surface checks: mode=draft (draft angle of every face vs. pull direction, for moulding) | "
      "curvature (smallest radii) | continuity / zebra (which edges are smooth G1 and which are creases)",
      mutates=False)
def surface_analysis(ref, mode="draft", direction="z", min_draft="1deg"):
    o = _obj(ref)
    sh = _shape(o)
    if sh is None or sh.isNull() or not sh.Faces:
        _fail("%s has no faces" % o.Label, "pick a solid or surface")
    m = str(mode).strip().lower()
    if m not in ("draft", "curvature", "continuity", "zebra"):
        _fail("unknown mode %r" % mode, "use draft, curvature, continuity or zebra")
    if m == "draft":
        pull = _dir(direction)
        mn = _ang(min_draft, "min_draft")
        rows = _draft_faces(sh, pull, mn)
        area = {}
        for _i, c, _a, ar in rows:
            area[c] = area.get(c, 0.0) + ar
        bad = [r for r in rows if r[1] in ("needs draft", "undercut")]
        sides = [r for r in rows if r[1] != "flat"]
        mind = min((abs(r[2]) for r in sides), default=None)
        if FreeCAD.GuiUp:
            try:
                col = {"ok": (0.2, 0.75, 0.3), "flat": (0.6, 0.6, 0.6), "needs draft": (0.95, 0.8, 0.1),
                       "undercut": (0.9, 0.2, 0.2)}
                cls = {i: c for i, c, _a, _r in rows}
                o.ViewObject.DiffuseColor = [col.get(cls.get(i + 1, "flat")) for i in range(len(sh.Faces))]
            except Exception:
                pass
        return {"id": o.Label, "faces": [{"face": "Face%d" % i, "class": c, "draft_deg": round(a, 3)}
                                         for i, c, a, _r in rows][:80],
                "min_draft_deg": round(mind, 3) if mind is not None else None,
                "summary": "Draft of %s pulled along %s (min %g deg): %s; %s." % (
                    o.Label, direction, mn, ", ".join("%s %s" % (k, _area(v)) for k, v in sorted(area.items())),
                    ("%d faces need work: %s" % (len(bad), ", ".join("Face%d (%.2f deg)" % (i, a) for i, _c, a, _r in
                                                                     bad[:10]))) if bad else "all side faces release")}
    if m == "curvature":
        rows = []
        for i, f in enumerate(sh.Faces):
            kmax = 0.0
            for u, v in _samples(f):
                try:
                    k = f.curvatureAt(u, v)
                    kmax = max(kmax, abs(k[0]), abs(k[1]))
                except Exception:
                    pass
            if kmax > 1e-9:
                rows.append((i + 1, 1.0 / kmax, f.Surface.TypeId.split("::")[-1].replace("Geom", "")))
        rows.sort(key=lambda r: r[1])
        return {"id": o.Label, "faces": [{"face": "Face%d" % i, "min_radius_mm": round(r, 4), "type": t}
                                         for i, r, t in rows][:60],
                "min_radius_mm": round(rows[0][1], 4) if rows else None,
                "summary": "Curvature of %s: %d curved faces%s." % (
                    o.Label, len(rows), (", tightest radius %s on Face%d (%s); next %s" % (
                        fl(rows[0][1]), rows[0][0], rows[0][2], ", ".join("Face%d %s" % (i, fl(r)) for i, r, _t in
                                                                          rows[1:5]) or "none")) if rows else
                    ", all flat")}
    smooth, creases = 0, []
    for ei, e in enumerate(sh.Edges):
        try:
            fs = sh.ancestorsOfType(e, Part.Face)
        except Exception:
            continue
        if len(fs) != 2 or e.Length < 1e-6:
            continue
        worst = 0.0
        for t in (0.25, 0.5, 0.75):
            p = e.valueAt(e.FirstParameter + (e.LastParameter - e.FirstParameter) * t)
            ns = []
            for f in fs:
                u, v = f.Surface.parameter(p)
                ns.append(f.normalAt(u, v))
            worst = max(worst, math.degrees(ns[0].getAngle(ns[1])))
        if worst < 1.0:
            smooth += 1
        else:
            creases.append((ei + 1, worst))
    return {"id": o.Label, "smooth_edges": smooth, "creases": [{"edge": "Edge%d" % i, "angle_deg": round(a, 2)}
                                                               for i, a in creases][:60],
            "summary": "Continuity of %s: %d edges smooth (tangent, zebra stripes run through), %d creases%s.%s" % (
                o.Label, smooth, len(creases), (" (sharpest %.1f deg at Edge%d)" % (
                    max(creases, key=lambda c: c[1])[1], max(creases, key=lambda c: c[1])[0])) if creases else "",
                " Zebra stripes are not drawn; this is the edge-by-edge check they show." if m == "zebra" else "")}


DOCS["surface_analysis"] = {
    "ref": "solid or surface to check",
    "mode": "draft (each face's draft angle vs the pull direction: ok / needs draft / undercut / flat; faces are "
            "coloured in the window) | curvature (smallest radius of every curved face) | continuity or zebra "
            "(each edge: smooth G1 or a crease with its angle)",
    "direction": "draft: mould pull direction (default z; x, -y, '0,0,1')",
    "min_draft": "draft: smallest acceptable draft (default 1deg)",
    "example": "surface_analysis ref=Housing mode=draft direction=z min_draft=1deg ; surface_analysis ref=Shell "
               "mode=continuity",
}


# ==================================================================================================== attach
@tool("attach", "Attach an object to a face, edge, vertex or another object so it follows when that changes: "
      "to='Base:top', offset='x,y,z' in the attached frame, rotate=deg about its normal; detach=true releases it")
def attach(ref, to=None, offset="0,0,0", rotate="0deg", mode="auto", detach=False):
    d = _doc()
    o = _obj(ref)
    if _bool(detach, "detach"):
        if "MapMode" not in o.PropertiesList:
            _fail("%s is not attached" % o.Label, "nothing to detach")
        plc = FreeCAD.Placement(o.Placement)
        o.MapMode = "Deactivated"
        o.AttachmentSupport = []
        o.Placement = plc
        return {"id": o.Label, "summary": "%s detached; it stays at %s." % (o.Label, _pt(plc.Base))}
    if not to:
        _fail("attach needs to=", "e.g. to=Base:top, to=Base:Edge3, to=Base:Vertex2 or to=Base")
    s = str(to).strip()
    if ":" in s:
        t, subn, sub = _sub(s, "any")
    else:
        t, subn, sub = _obj(s), "", None
    if t is o:
        _fail("an object cannot attach to itself", "pick another object")
    if o in t.OutListRecursive:
        _fail("%s already depends on %s" % (t.Label, o.Label), "that would make a loop")
    mk = str(mode).strip()
    if mk.lower() == "auto":
        if not subn:
            mk = "ObjectXY"
        elif subn.startswith("Face"):
            mk = "FlatFace" if sub.Surface.TypeId == "Part::GeomPlane" else "Concentric" if type(
                sub.Surface).__name__ in ("Cylinder", "Cone") else "TangentPlane"
        elif subn.startswith("Edge"):
            mk = "Concentric" if type(sub.Curve).__name__ == "Circle" else "NormalToEdge"
        else:
            mk = "Translate"
    if "MapMode" not in o.PropertiesList:
        try:
            o.addExtension("Part::AttachExtensionPython")
        except Exception as e:
            _fail("%s cannot be attached (%s)" % (o.Label, e), "attach a Part object (box, cylinder, feature)")
    modes = o.getEnumerationsOfProperty("MapMode") or []
    if mk not in modes:
        _fail("unknown mode %r" % mode, "auto, or one of: " + ", ".join(modes[:30]))
    off = _pt3(offset, "offset")
    rot = _ang(rotate, "rotate")
    o.AttachmentSupport = [(t, subn)]
    o.MapMode = mk
    o.AttachmentOffset = FreeCAD.Placement(off, FreeCAD.Rotation(Vector(0, 0, 1), rot))
    d.recompute()
    if "Invalid" in o.State or "Error" in o.State:
        _fail("%s cannot be attached to %s in mode %s" % (o.Label, s, mk), "try another face/edge or mode")
    return {"id": o.Label, "mode": mk, "at": [round(c, 4) for c in o.Placement.Base],
            "summary": "%s attached to %s (%s), now at %s; it follows when %s changes." % (
                o.Label, s, mk, _pt(o.Placement.Base), t.Label)}


DOCS["attach"] = {
    "ref": "object to attach (box, cylinder, Part feature, datum...)",
    "to": "target: Obj:top / Obj:Face3 (flat face: lies on it; round face: on its axis), Obj:Edge2 (round edge: "
          "centred on it; straight: normal to it), Obj:Vertex1 (moved to it) or Obj (follows its placement)",
    "offset": "shift 'x,y,z' in the attached frame (z = away from the face)",
    "rotate": "turn about the attached z axis, e.g. 45deg",
    "mode": "auto (default) or a FreeCAD attachment mode name (FlatFace, Concentric, ObjectXY, Translate ...)",
    "detach": "true releases the object and keeps it where it is",
    "example": "attach ref=Peg to=Base:top offset=10,10,0 ; attach ref=Knob to=Shaft:Edge1",
}


# ==================================================================================================== shape_fix
@tool("shape_fix", "Clean up a shape: action=check | refine (merge seam faces after booleans) | fix (heal "
      "tolerances/gaps) | tolerance (value=0.01mm) | reverse | solid (closed shell -> solid) | explode (one part per "
      "solid)")
def shape_fix(ref, action="check", value=None, name=None):
    d = _doc()
    o = _obj(ref)
    sh = _shape(o)
    if sh is None or sh.isNull():
        _fail("%s has no shape" % o.Label, "pick a solid or surface")
    act = str(action).strip().lower()
    if act not in ("check", "refine", "fix", "tolerance", "reverse", "solid", "explode"):
        _fail("unknown action %r" % action, "use check, refine, fix, tolerance, reverse, solid or explode")

    def stat(s):
        return "%d solids, %d faces, %s, max tolerance %s" % (len(s.Solids), len(s.Faces), "valid" if s.isValid()
                                                             else "INVALID", fl(s.getTolerance(1)))
    if act == "check":
        msgs = []
        try:
            sh.check(True)
        except Exception as e:
            msgs = [x.strip() for x in str(e).splitlines() if x.strip()][:10]
        free = len([e for e in sh.Edges if len(sh.ancestorsOfType(e, Part.Face)) == 1]) if sh.Faces else 0
        return {"id": o.Label, "valid": sh.isValid(), "problems": msgs, "free_edges": free,
                "summary": "%s: %s, %d open edges%s." % (o.Label, stat(sh), free,
                                                          ("; problems: " + "; ".join(msgs[:3])) if msgs else "")}
    with _guard(d):
        if act == "refine":
            r = d.addObject("Part::Refine", "Refine")
            r.Source = o
            _label(r, name, "%s refined" % o.Label)
            d.recompute()
            new = r.Shape
            out = [r]
        elif act == "reverse":
            r = d.addObject("Part::Reverse", "Reverse")
            r.Source = o
            _label(r, name, "%s reversed" % o.Label)
            d.recompute()
            new = r.Shape
            out = [r]
        elif act in ("fix", "tolerance"):
            new = sh.copy()
            if act == "fix":
                new.fix(1e-7, 1e-7, 1e-3)
                try:
                    new = new.removeSplitter()
                except Exception:
                    pass
            else:
                tol = _len(value or _fail("tolerance needs value=", "e.g. value=0.01mm"), "value")
                new.fixTolerance(tol)
            out = [_feat(d, new, name, "%s fixed" % o.Label)]
        elif act == "solid":
            shells = sh.Shells or ([Part.Shell(sh.Faces)] if sh.Faces else [])
            if not shells:
                _fail("%s has no faces to close" % o.Label, "give a shell or a set of faces")
            try:
                if not shells[0].isClosed():
                    sw = sh.copy()
                    sw.sewShape()
                    shells = sw.Shells
                new = Part.Solid(shells[0])
                if new.Volume < 0:
                    new.reverse()
            except Exception as e:
                _fail("cannot make a solid: %s" % e, "the faces must close up with no gaps (check open edges)")
            if not shells[0].isClosed() or not new.isValid():
                _fail("%s is not closed (%d open edges)" % (o.Label, len([e for e in sh.Edges if len(
                    sh.ancestorsOfType(e, Part.Face)) == 1])), "fill the holes first (surface mode=fill)")
            out = [_feat(d, new, name, "%s solid" % o.Label)]
        else:
            parts = sh.Solids or sh.Shells or sh.Faces
            if len(parts) < 2:
                _fail("%s is a single piece" % o.Label, "nothing to explode")
            g = d.addObject("App::DocumentObjectGroup", "Exploded")
            _label(g, name, "%s parts" % o.Label)
            out = []
            for i, p in enumerate(parts):
                f = _feat(d, p, None, "%s %d" % (o.Label, i + 1))
                g.addObject(f)
                out.append(f)
            new = Part.makeCompound(parts)
        _hide(o)
    return {"id": out[0].Label if act != "explode" else g.Label, "parts": [x.Label for x in out][:40],
            "summary": "%s %s: before %s; after %s%s." % (
                o.Label, act, stat(sh), stat(new), (", volume %s" % _vol(new.Volume)) if new.Solids else "")}


DOCS["shape_fix"] = {
    "ref": "the object to check or clean",
    "action": "check (validity, problems, open edges) | refine (Part Refine: merge coplanar faces after booleans) | "
              "fix (heal gaps and tolerances, merge seams) | tolerance (set the tolerance to value) | reverse (flip "
              "faces) | solid (turn a closed shell or faces into a solid) | explode (one part per solid/shell)",
    "value": "tolerance: target tolerance, e.g. 0.01mm",
    "name": "label of the result (the original is hidden)",
    "example": "shape_fix ref=Fusion action=refine ; shape_fix ref=Import action=check",
}


# ============================================================================================ project_on_surface
_FONTS = ("/System/Library/Fonts/Supplemental/Arial.ttf", "/Library/Fonts/Arial.ttf",
          "/System/Library/Fonts/Supplemental/Verdana.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
          "C:/Windows/Fonts/arial.ttf")


def _text_wires(text, size, font):
    fp = font or next((f for f in _FONTS if os.path.isfile(f)), None)
    if not fp or not os.path.isfile(fp):
        _fail("no font file found", "give font=/path/to/font.ttf")
    chars = Part.makeWireString(str(text), fp, size, 0)
    return [w for ch in chars for w in ch]


@tool("project_on_surface", "Project or wrap a curve, sketch, logo or text onto a curved face: ref=<sketch/curve> "
      "or text='ABC', onto='Body:Face3', mode=project (along direction) | wrap (rolled around a cylinder face)")
def project_on_surface(onto, ref=None, text=None, size="10mm", font=None, mode="project", direction=None,
                       at="0,0", name=None):
    d = _doc()
    t, subn, face = _sub(onto, "Face")
    m = str(mode).strip().lower()
    if m not in ("project", "wrap"):
        _fail("mode must be project or wrap", "wrap rolls it around a cylinder; project shoots it along direction")
    if bool(ref) == bool(text):
        _fail("give ref= (a sketch/curve) or text=", "e.g. text=LOGO size=8mm")
    if text:
        edges = [e for w in _text_wires(text, _len(size, "size"), font) for e in w.Edges]
        src = "text %r" % text
    else:
        so = _obj(ref)
        ssh = _shape(so)
        if ssh is None or ssh.isNull() or not ssh.Edges:
            _fail("%s has no curves" % so.Label, "give a sketch, wire or curve")
        edges = list(ssh.Edges)
        src = so.Label
    if m == "project":
        if text:
            off = _pt3(at, "at")
            bb = face.BoundBox
            n = face.normalAt(*face.Surface.parameter(face.CenterOfMass))
            lift = face.CenterOfMass + n * (bb.DiagonalLength + 10)
            ax = Vector(1, 0, 0) if abs(n.x) < 0.9 else Vector(0, 1, 0)
            ax = (ax - n * ax.dot(n)).normalize()
            mx = FreeCAD.Matrix(ax.x, n.cross(ax).x, n.x, lift.x + ax.x * off.x + n.cross(ax).x * off.y,
                                ax.y, n.cross(ax).y, n.y, lift.y + ax.y * off.x + n.cross(ax).y * off.y,
                                ax.z, n.cross(ax).z, n.z, lift.z + ax.z * off.x + n.cross(ax).z * off.y)
            comp = Part.makeCompound(edges)
            comp.transformShape(mx)
            edges = comp.Edges
        dv = _dir(direction) if direction else -face.normalAt(*face.Surface.parameter(face.CenterOfMass))
        out = []
        for grp in Part.sortEdges(edges):
            try:
                res = face.makeParallelProjection(Part.Wire(grp), dv)
            except Exception:
                continue
            out += [e for e in res.Edges if e.Length > 1e-6]
    else:
        if type(face.Surface).__name__ != "Cylinder":
            _fail("wrap needs a cylindrical face", "use mode=project for other faces")
        R = face.Surface.Radius
        u0, _u1, v0, _v1 = face.ParameterRange
        off = _pt3(at, "at")
        out = []
        for e in edges:
            npt = max(8, int(e.Length / 0.5))
            pts = [face.Surface.value(u0 + (p.x + off.x) / R, v0 + p.y + off.y) for p in e.discretize(npt)]
            if (pts[0] - pts[-1]).Length < 1e-7:
                pts = pts[:-1]
                c = Part.BSplineCurve()
                c.interpolate(pts, PeriodicFlag=True)
            else:
                c = Part.BSplineCurve()
                c.interpolate(pts)
            out.append(c.toShape())
    if not out:
        _fail("nothing landed on %s" % onto, "move the curve over the face or change direction")
    comp = Part.makeCompound(out)
    with _guard(d):
        o = _feat(d, comp, name, "%s on %s" % ("Text" if text else src, t.Label))
    return {"id": o.Label, "edges": len(out), "length_mm": round(comp.Length, 3),
            "summary": "%s %s onto %s %s: %d curves, %s long." % (
                "Projected" if m == "project" else "Wrapped", src, t.Label, subn, len(out), fl(comp.Length))}


DOCS["project_on_surface"] = {
    "onto": "target face 'Obj:Face3' (curved or flat)",
    "ref": "curves to put on it: a sketch, wire, Draft shape or curve",
    "text": "instead of ref: text to put on the face",
    "size": "text height (default 10mm)",
    "font": "text font file (default Arial on macOS)",
    "mode": "project (shoot along direction onto the face) | wrap (roll flat curves around a cylinder face: x runs "
            "around, y along the axis, lengths kept)",
    "direction": "project: direction to shoot along (default: towards the face, against its normal)",
    "at": "text/wrap: 'x,y' shift of the curves on the face (wrap: x around, y along the axis)",
    "name": "label of the result curves",
    "example": "project_on_surface onto=Bottle:Face2 text=AQUA size=8mm mode=wrap at=5,20 ; project_on_surface "
               "onto=Dome:Face1 ref=LogoSketch",
}


# ==================================================================================================== unfold_surface
@tool("unfold_surface", "Flatten a curved face to a flat pattern (papercraft, fabric, bent plywood): face='Obj:Face2'; "
      "cylinders/cones unroll exactly, other faces by least-squares flattening with the stretch reported")
def unfold_surface(face, at="0,0,0", name=None):
    d = _doc()
    o, subn, f = _sub(face, "Face")
    p = _pt3(at)
    typ = type(f.Surface).__name__
    how = "exact"
    flat = None
    if typ == "Plane":
        flat = f.copy()
        n = f.normalAt(*f.Surface.parameter(f.CenterOfMass))
        flat.rotate(f.CenterOfMass, n.cross(Vector(0, 0, 1)) if n.cross(Vector(0, 0, 1)).Length > 1e-9 else
                    Vector(1, 0, 0), math.degrees(n.getAngle(Vector(0, 0, 1))))
        bb = flat.BoundBox
        flat.translate(Vector(-bb.XMin, -bb.YMin, -bb.ZMin))
    elif typ == "Cylinder":
        u0, u1, v0, v1 = f.ParameterRange
        R = f.Surface.Radius
        rect = R * (u1 - u0) * (v1 - v0)
        if abs(rect - f.Area) < 1e-3 * f.Area:
            flat = Part.Face(Part.makePolygon([Vector(0, 0, 0), Vector(R * (u1 - u0), 0, 0),
                                               Vector(R * (u1 - u0), v1 - v0, 0), Vector(0, v1 - v0, 0),
                                               Vector(0, 0, 0)]))
    if flat is None:
        import flatmesh
        how = "least-squares"
        fc = f.copy()
        fc.tessellate(max(0.02, math.sqrt(f.Area) / 400))
        try:
            fu = flatmesh.FaceUnwrapper(fc)
            fu.findFlatNodes(5, 0.95)
            loops = fu.getFlatBoundaryNodes()
        except Exception as e:
            _fail("cannot flatten %s: %s" % (face, e), "try a simpler face, or split it first")
        wires = []
        for lp in loops:
            q = [Vector(float(a[0]), float(a[1]), 0) for a in lp]
            if len(q) > 2:
                wires.append(Part.makePolygon(q + [q[0]]))
        if not wires:
            _fail("flattening gave no outline", "try another face")
        wires.sort(key=lambda w: -Part.Face(w).Area)
        flat = Part.Face(wires[0])
        for w in wires[1:]:
            flat = flat.cut(Part.Face(w))
        bb = flat.BoundBox
        flat.translate(Vector(-bb.XMin, -bb.YMin, 0))
    flat.translate(p)
    with _guard(d):
        out = _feat(d, flat, name, "%s %s flat" % (o.Label, subn))
    st = (flat.Area - f.Area) / f.Area * 100
    bb = flat.BoundBox
    return {"id": out.Label, "area_3d_mm2": round(f.Area, 3), "area_flat_mm2": round(flat.Area, 3),
            "size": [round(bb.XLength, 3), round(bb.YLength, 3)], "stretch_pct": round(st, 3),
            "summary": "Flat pattern %s of %s:%s (%s, %s): %s x %s, area %s vs %s on the part (%+.2f%%)." % (
                out.Label, o.Label, subn, typ.lower(), how, fl(bb.XLength), fl(bb.YLength), _area(flat.Area),
                _area(f.Area), st)}


DOCS["unfold_surface"] = {
    "face": "the face to flatten 'Obj:FaceN' (flat, cylindrical, conical or free-form)",
    "at": "where the flat pattern goes 'x,y,z' (its lower-left corner)",
    "name": "label of the flat face",
    "example": "unfold_surface face=Tube:Face1 at=0,-100,0",
}


# ==================================================================================================== trim_face
@tool("trim_face", "Trim, extend or join surfaces: action=trim face='S:Face1' by=<closed curve/sketch> keep=inside|"
      "outside | extend face= size=10mm | join faces='A:Face1, B:Face2' (sew into one shell, solid=true closes it)")
def trim_face(action="trim", face=None, by=None, keep="outside", size=None, faces=None, solid=False, name=None):
    d = _doc()
    act = str(action).strip().lower()
    if act not in ("trim", "extend", "join"):
        _fail("unknown action %r" % action, "use trim, extend or join")
    if act == "join":
        fl_ = []
        for s in _items(faces):
            if ":" in s:
                fl_.append(_sub(s, "Face")[2])
            else:
                x = _shape(_obj(s))
                if x is None or not x.Faces:
                    _fail("%s has no faces" % s, "give faces 'A:Face1, B:Face2' or surface objects")
                fl_ += x.Faces
        if len(fl_) < 2:
            _fail("join needs 2 or more faces", "faces='A:Face1, B:Face2'")
        sew = Part.makeCompound(fl_)
        sew.sewShape()
        shells = sew.Shells
        if len(shells) != 1:
            _fail("the faces do not meet along their edges (%d separate pieces)" % len(shells),
                  "faces must share edges (within 0.001 mm) to be joined")
        res = shells[0]
        free = len([e for e in res.Edges if len(res.ancestorsOfType(e, Part.Face)) == 1])
        if _bool(solid, "solid"):
            if free:
                _fail("the shell still has %d open edges" % free, "add the missing faces first")
            res = Part.Solid(res)
            if res.Volume < 0:
                res.reverse()
        with _guard(d):
            o = _feat(d, res, name, "Joined")
        return {"id": o.Label, "open_edges": free, "area_mm2": round(res.Area, 3),
                "summary": "Joined %d faces into %s: %s, %d open edges%s." % (
                    len(fl_), o.Label, "solid" if res.Solids else "one shell", free,
                    (", volume %s" % _vol(res.Volume)) if res.Solids else ", area %s" % _area(res.Area))}
    o, subn, f = _sub(face, "Face")
    if act == "extend":
        L = _len(size or _fail("extend needs size=", "e.g. size=10mm"), "size")
        u0, u1, v0, v1 = f.ParameterRange
        nat = f.Surface.toShape(u0, u1, v0, v1)
        if abs(nat.Area - f.Area) > 1e-4 * f.Area:
            _fail("%s is trimmed by curves; only untrimmed faces can be extended" % face, "extend before trimming")
        uc, vc = (u0 + u1) / 2, (v0 + v1) / 2
        su = max((f.Surface.value(uc + 1e-3, vc) - f.Surface.value(uc, vc)).Length / 1e-3, 1e-9)
        sv = max((f.Surface.value(uc, vc + 1e-3) - f.Surface.value(uc, vc)).Length / 1e-3, 1e-9)
        U0, U1, V0, V1 = u0 - L / su, u1 + L / su, v0 - L / sv, v1 + L / sv
        if f.Surface.isUPeriodic():
            U0, U1 = u0, u1
        try:
            res = f.Surface.toShape(U0, U1, V0, V1)
        except Exception as e:
            _fail("cannot extend: %s" % e, "use a smaller size")
        desc = "extended %s by %s" % (subn, fl(L))
    else:
        if not by:
            _fail("trim needs by=<closed curve or sketch>", "e.g. by=CutSketch keep=outside")
        bo = _obj(by)
        bsh = _shape(bo)
        if bsh is None or not bsh.Edges:
            _fail("%s has no curves" % bo.Label, "give a closed sketch or wire")
        kp = str(keep).strip().lower()
        if kp not in ("inside", "outside"):
            _fail("keep must be inside or outside", "keep=outside cuts the hole out")
        n = f.normalAt(*f.Surface.parameter(f.CenterOfMass))
        try:
            prj = f.makeParallelProjection(Part.Wire(Part.sortEdges(bsh.Edges)[0]), n)
        except Exception:
            prj = None
        if prj is None or not prj.Edges:
            _fail("%s does not land on %s" % (bo.Label, face), "place the curve over the face")
        inner_w = Part.Wire(Part.sortEdges(prj.Edges)[0])
        if not inner_w.isClosed():
            _fail("%s is not closed on the face" % bo.Label, "use a closed outline")
        try:
            region = Part.Face(f.Surface, inner_w)
            res = f.common(region) if kp == "inside" else f.cut(region)
        except Exception as e:
            _fail("trim failed: %s" % e, "the curve must lie on the face")
        if res.isNull() or not res.Faces or abs(res.Area - f.Area) < 1e-6 * f.Area:
            _fail("the curve does not split %s" % face, "it must lie inside the face or cross its edges")
        res = res.Faces[0] if len(res.Faces) == 1 else res
        desc = "trimmed %s by %s, kept %s" % (subn, bo.Label, kp)
    with _guard(d):
        out = _feat(d, res, name, "%s %s" % (o.Label, act + "ed" if act == "extend" else "trimmed"))
    return {"id": out.Label, "area_mm2": round(res.Area, 3), "summary": "%s: %s; area %s (was %s)." % (
        out.Label, desc, _area(res.Area), _area(f.Area))}


DOCS["trim_face"] = {
    "action": "trim (cut a face with a closed curve) | extend (grow an untrimmed face on all sides) | join (sew "
              "faces that share edges into one shell or solid)",
    "face": "trim/extend: the face 'Obj:FaceN'",
    "by": "trim: closed curve or sketch over the face (projected along the face normal)",
    "keep": "trim: outside (default: cut the curve's area out) or inside (keep only that area)",
    "size": "extend: distance to grow each side (units ok)",
    "faces": "join: 'A:Face1, B:Face2' or whole surface objects",
    "solid": "join: true turns a closed result into a solid",
    "name": "label of the result",
    "example": "trim_face action=trim face=Panel:Face1 by=HoleSketch keep=outside ; trim_face action=join "
               "faces='Top:Face1, Side:Face1' ; trim_face action=extend face=Skin:Face1 size=5mm",
}


# ==================================================================================================== nurbs_patch
@tool("nurbs_patch", "Class-A style NURBS patch from a grid of points: grid='x,y,z x,y,z ...; next row ...', "
      "mode=poles (control points, smooth) | through (passes through the points); degree; thickness makes a solid")
def nurbs_patch(grid, mode="poles", degree=3, thickness=None, name=None):
    d = _doc()
    rows = []
    for row in _items_semis(grid):
        rows.append([_pt3(t, "grid") for t in row.split()])
    if len(rows) < 2 or len(set(len(r) for r in rows)) != 1 or len(rows[0]) < 2:
        _fail("the grid must have 2+ rows of the same length (2+ points each)", "rows separated by ';', points by "
              "spaces: '0,0,0 50,0,0 100,0,0; 0,50,0 50,50,20 100,50,0; 0,100,0 50,100,0 100,100,0'")
    m = str(mode).strip().lower()
    if m not in ("poles", "through"):
        _fail("mode must be poles or through", "poles = control points (surface stays inside them)")
    nu, nv = len(rows), len(rows[0])
    deg = _num(degree, "degree", 1, 9, True)
    du, dv = min(deg, nu - 1), min(deg, nv - 1)
    s = Part.BSplineSurface()
    try:
        if m == "poles":
            def knots(n, dg):
                k = n - dg + 1
                return [i / float(k - 1) for i in range(k)], [dg + 1] + [1] * (k - 2) + [dg + 1]
            uk, um = knots(nu, du)
            vk, vm = knots(nv, dv)
            s.buildFromPolesMultsKnots(rows, um, vm, uk, vk, False, False, du, dv)
        else:
            s.interpolate(rows)
    except Exception as e:
        _fail("cannot build the patch: %s" % e, "check the points form a proper grid (no repeats in a row)")
    sh = s.toShape()
    desc = "%d x %d %s, degree %d x %d, area %s" % (nu, nv, "control points" if m == "poles" else
                                                     "points interpolated", du, dv, _area(sh.Area))
    if thickness is not None:
        T = _len(thickness, "thickness")
        try:
            sol = sh.makeOffsetShape(T, 1e-4, fill=True)
        except Exception as e:
            _fail("cannot thicken: %s" % e, "use a thinner thickness than the tightest bend radius")
        if not sol.Solids:
            sol = Part.Solid(sol.Shells[0]) if sol.Shells else sol
        if not sol.isValid() or not sol.Solids:
            _fail("thickening made an invalid solid", "use a thinner thickness")
        sh = sol
        desc += ", thickened %s: volume %s" % (fl(T), _vol(sol.Volume))
    with _guard(d):
        o = _feat(d, sh, name, "Patch")
    res = {"id": o.Label, "area_mm2": round(s.toShape().Area, 3), "summary": "NURBS patch %s: %s." % (o.Label, desc)}
    if sh.Solids:
        res["volume_mm3"] = round(sh.Volume, 3)
    return res


DOCS["nurbs_patch"] = {
    "grid": "rows of points separated by ';', points in a row by spaces 'x,y,z' (units ok); all rows equal length",
    "mode": "poles (points are control points: smooth, Class-A style; the surface touches only the corners) | "
            "through (the surface passes through every point)",
    "degree": "surface degree (default 3, capped at points-1 per direction)",
    "thickness": "optional: thicken to a solid of this thickness (along the normal)",
    "name": "label",
    "example": "nurbs_patch grid='0,0,0 50,0,0 100,0,0; 0,50,0 50,50,20 100,50,0; 0,100,0 50,100,0 100,100,0' "
               "mode=poles thickness=2mm",
}


# ==================================================================================================== bottle_thread
_BSW = {"1/4": (6.35, 20), "5/16": (7.94, 18), "3/8": (9.53, 16), "7/16": (11.11, 14), "1/2": (12.7, 12),
        "5/8": (15.88, 11), "3/4": (19.05, 10), "1": (25.4, 8)}
_BSP = {"1/8": (9.728, 28), "1/4": (13.157, 19), "3/8": (16.662, 19), "1/2": (20.955, 14), "3/4": (26.441, 14),
        "1": (33.249, 11), "1-1/4": (41.91, 11), "1-1/2": (47.803, 11), "2": (59.614, 11)}


def _thread_spec(kind, diameter, size, pitch):
    k = str(kind).strip().lower()
    if k in ("pco1881", "pco"):
        D, P, h, lo, up, wc = 27.43, 2.7, 1.18, 30.0, 10.0, 0.5
    elif k == "gpi":
        if diameter is None:
            _fail("gpi needs diameter= (thread outside diameter T)", "e.g. diameter=28mm for a 28-400 neck")
        D = _len(diameter, "diameter")
        P = 3.175 if D <= 24 else 4.233 if D <= 89 else 5.08
        h, lo, up, wc = 0.3 * P, 30.0, 10.0, 0.3 * P
    elif k == "buttress":
        if diameter is None:
            _fail("buttress needs diameter=", "e.g. diameter=40mm pitch=4mm")
        D = _len(diameter, "diameter")
        P = _len(pitch, "pitch") if pitch else max(1.0, round(D / 10, 1))
        h, lo, up, wc = 0.6 * P, 45.0, 7.0, 0.1 * P
    elif k in ("bsw", "pipe", "bsp"):
        tab = _BSW if k == "bsw" else _BSP
        s = str(size or "").strip().replace('"', "").replace("in", "")
        if s not in tab:
            _fail("unknown %s size %r" % (k, size), "sizes: " + ", ".join(tab))
        D, tpi = tab[s]
        P = 25.4 / tpi
        h, lo, up, wc = 0.640327 * P, 27.5, 27.5, 0.1667 * P
    else:
        _fail("unknown thread kind %r" % kind, "use pco1881, gpi, buttress, bsw or pipe")
    if pitch and k in ("pco1881", "pco", "gpi", "bsw", "pipe", "bsp"):
        P = _len(pitch, "pitch")
    wb = wc + h * (math.tan(math.radians(lo)) + math.tan(math.radians(up)))
    if wb >= P:
        _fail("pitch %s is too fine for this profile" % fl(P), "use a larger pitch")
    return k, D, P, h, lo, up, wc, wb


@tool("bottle_thread", "Bottle and pipe threads: kind=pco1881 (28mm PET neck) | gpi (diameter=) | buttress "
      "(diameter, pitch) | bsw / pipe (size='1/2'), length; external neck or internal=true for the cap")
def bottle_thread(kind="pco1881", diameter=None, size=None, pitch=None, length="12mm", internal=False,
                  wall="2mm", at="0,0,0", name=None):
    d = _doc()
    k, D, P, h, lo, up, wc, wb = _thread_spec(kind, diameter, size, pitch)
    L = _len(length, "length")
    if L < 2 * P:
        _fail("length %s is under two turns" % fl(L), "length at least %s" % fl(2 * P))
    inn = _bool(internal, "internal")
    W = _len(wall, "wall")
    ov = 0.15 * h
    # flanks run on past the base into the core, so no profile corner lies on the core surface (OCC fuse fails)
    tl, tu = math.tan(math.radians(lo)), math.tan(math.radians(up))
    if not inn:
        rb = D / 2 - h
        prof = [(rb - ov, -ov * tl), (D / 2, h * tl), (D / 2, h * tl + wc), (rb - ov, wb + ov * tu)]
        core = Part.makeCylinder(rb, L)
    else:
        rb = D / 2 + 0.2
        prof = [(rb + ov, -ov * tu), (rb - h, h * tu), (rb - h, h * tu + wc), (rb + ov, wb + ov * tl)]
        core = Part.makeCylinder(rb + W, L).cut(Part.makeCylinder(rb, L))
    z0 = P / 2 if inn else 0.0  # the internal ridge sits in the external groove: half a pitch up
    pts = [Vector(r, 0, z + z0) for r, z in prof]
    wire = Part.makePolygon(pts + [pts[0]])
    hx = Part.makeHelix(P, L - wb - z0, rb)
    try:
        ridge = Part.Wire(hx.Edges).makePipeShell([wire], True, True)
        sol = core.fuse(ridge).common(Part.makeCylinder(D, L, Vector(0, 0, 0)))
    except Exception as e:
        _fail("the thread could not be swept: %s" % e, "try a longer length or a coarser pitch")
    if not sol.isValid() or len(sol.Solids) != 1:
        _fail("the thread came out invalid", "try another length")
    sol.translate(_pt3(at))
    with _guard(d):
        o = _feat(d, sol, name, "%s %s" % (k.upper(), "cap thread" if inn else "neck"))
    turns = (L - wb) / P
    return {"id": o.Label, "volume_mm3": round(sol.Volume, 3), "pitch_mm": round(P, 4), "depth_mm": round(h, 4),
            "summary": "%s %s thread %s: major dia %s, pitch %s (%.2f turns), depth %s, %s long%s, volume %s." % (
                k.upper(), "internal" if inn else "external", o.Label, fl(D), fl(P), turns, fl(h), fl(L),
                (", wall %s" % fl(W)) if inn else "", _vol(sol.Volume))}


DOCS["bottle_thread"] = {
    "kind": "pco1881 (28mm PET bottle neck, pitch 2.7) | gpi (GPI 400-style closure thread, needs diameter) | "
            "buttress (7/45 deg, diameter + pitch) | bsw (British Whitworth, size) | pipe (BSP parallel, size)",
    "diameter": "thread outside diameter for gpi/buttress (e.g. 38mm)",
    "size": "bsw: 1/4, 5/16, 3/8, 7/16, 1/2, 5/8, 3/4, 1; pipe: 1/8, 1/4, 3/8, 1/2, 3/4, 1, 1-1/4, 1-1/2, 2",
    "pitch": "override the standard pitch (units ok)",
    "length": "threaded length along +z (default 12mm)",
    "internal": "true makes the matching internal thread in a ring (cap / nut) with 0.2mm radial clearance",
    "wall": "internal: ring wall thickness outside the thread (default 2mm)",
    "at": "base centre 'x,y,z'",
    "name": "label",
    "example": "bottle_thread kind=pco1881 length=10mm ; bottle_thread kind=pco1881 internal=true wall=1.5mm ; "
               "bottle_thread kind=pipe size=1/2 length=15mm",
}


# ==================================================================================================== mold
@tool("mold", "Two-part mould from a part: block with margin around it, split at the parting plane (auto = widest "
      "section) into core (below) and cavity (above), each with the part's shape cut out; flags faces without draft")
def mold(ref, margin="10mm", direction="z", parting=None, min_draft="1deg", name=None):
    d = _doc()
    o, sh = _solid(ref)
    M = _len(margin, "margin")
    ax = str(direction).strip().lower().lstrip("+")
    if ax not in ("x", "y", "z"):
        _fail("direction must be x, y or z", "the mould opens along it (default z)")
    i = "xyz".index(ax)
    bb = sh.BoundBox
    lo = [bb.XMin, bb.YMin, bb.ZMin][i]
    hi = [bb.XMax, bb.YMax, bb.ZMax][i]
    dv = Vector(*_AX[ax])
    if parting is not None:
        c = _len(parting, "parting", positive=False)
        if not lo < c < hi:
            _fail("parting %s=%s is outside the part (%s to %s)" % (ax, fl(c), fl(lo), fl(hi)), "pick a level "
                  "inside it, or parting=auto")
        how = "given"
    else:
        lev = [lo + (hi - lo) * (k + 0.5) / 40 for k in range(40)]
        areas = []
        for z in lev:
            try:
                ws = sh.slice(dv, z)
                areas.append(sum(abs(Part.Face(w).Area) for w in ws if w.isClosed()))
            except Exception:
                areas.append(0.0)
        top = max(areas)
        best = [z for z, a in zip(lev, areas) if a > top * 0.999]
        c = (best[0] + best[-1]) / 2
        how = "widest section"
    mn = [bb.XMin - M, bb.YMin - M, bb.ZMin - M]
    mx = [bb.XMax + M, bb.YMax + M, bb.ZMax + M]
    m1 = list(mx)
    m1[i] = c
    m2 = list(mn)
    m2[i] = c
    core = _box(*(mn + m1)).cut(sh)
    cav = _box(*(m2 + mx)).cut(sh)
    rows = _draft_faces(sh, dv, _ang(min_draft, "min_draft"))
    need = [r for r in rows if r[1] == "needs draft"]
    with _guard(d):
        g = d.addObject("App::DocumentObjectGroup", "Mold")
        _label(g, name, "%s mould" % o.Label)
        co = _feat(d, core, None, "%s core" % g.Label)
        ca = _feat(d, cav, None, "%s cavity" % g.Label)
        g.addObject(co)
        g.addObject(ca)
    return {"id": g.Label, "core": co.Label, "cavity": ca.Label, "parting": round(c, 4),
            "volume_core_mm3": round(core.Volume, 3), "volume_cavity_mm3": round(cav.Volume, 3),
            "summary": "Mould %s for %s: block %s x %s x %s, parting %s=%s (%s); core %s, cavity %s; %s." % (
                g.Label, o.Label, fl(mx[0] - mn[0]), fl(mx[1] - mn[1]), fl(mx[2] - mn[2]), ax, fl(c), how,
                _vol(core.Volume), _vol(cav.Volume), ("%d faces have less than %s draft: %s - add draft before "
                                                      "moulding" % (len(need), min_draft, ", ".join(
                                                          "Face%d" % r[0] for r in need[:8]))) if need else
                "every side face has draft")}


DOCS["mold"] = {
    "ref": "the part to mould",
    "margin": "block wall around the part on every side (default 10mm)",
    "direction": "opening direction x, y or z (default z)",
    "parting": "parting plane level along direction (default: the widest cross-section)",
    "min_draft": "faces with less draft than this are reported (default 1deg)",
    "name": "label of the group (core = below the parting plane, cavity = above)",
    "example": "mold ref=Knob margin=8mm direction=z",
}


# ==================================================================================================== notch_slots
@tool("notch_slots", "Egg-crate notches where crossing plates meet (laser-cut ribs, wing ribs): refs='A1,A2; B1,B2' "
      "(first group gets slots from the top, second from the bottom), clearance for the fit")
def notch_slots(refs, axis="z", clearance="0mm", name=None):
    d = _doc()
    groups = [_items(g) for g in _items_semis(refs)]
    if len(groups) == 1:
        labs = groups[0]
        groups = [[x] for x in labs]
    labs = [x for g in groups for x in g]
    if len(labs) < 2:
        _fail("give at least two crossing plates", "refs='RibA1,RibA2; RibB1,RibB2'")
    ax = str(axis).strip().lower()
    if ax not in ("x", "y", "z"):
        _fail("axis must be x, y or z", "the direction the slots run in (default z = up)")
    i = "xyz".index(ax)
    cl = _len(clearance, "clearance", zero=True)
    objs = {lab: _solid(lab) for lab in labs}
    shapes = {lab: s.copy() for lab, (_o, s) in objs.items()}
    rank = {lab: gi for gi, g in enumerate(groups) for lab in g}
    made = 0
    for a_i, a in enumerate(labs):
        for b in labs[a_i + 1:]:
            if rank[a] == rank[b]:
                continue
            top, bot = (a, b) if rank[a] < rank[b] else (b, a)
            if not objs[top][1].BoundBox.intersect(objs[bot][1].BoundBox):
                continue
            inter = objs[top][1].common(objs[bot][1])
            if inter.isNull() or inter.Volume < 1e-6:
                continue
            ib = inter.BoundBox
            mid = ([ib.XMin, ib.YMin, ib.ZMin][i] + [ib.XMax, ib.YMax, ib.ZMax][i]) / 2
            mn = [ib.XMin - cl / 2, ib.YMin - cl / 2, ib.ZMin - cl / 2]
            mx = [ib.XMax + cl / 2, ib.YMax + cl / 2, ib.ZMax + cl / 2]
            up, dn = list(mn), list(mx)
            up[i], dn[i] = mid, mid
            mx2, mn2 = list(mx), list(mn)
            mx2[i] += 1
            mn2[i] -= 1
            shapes[top] = shapes[top].cut(_box(*(up + mx2)))
            shapes[bot] = shapes[bot].cut(_box(*(mn2 + dn)))
            made += 1
    if not made:
        _fail("none of the plates cross each other", "the plates must overlap where they meet")
    with _guard(d):
        g = d.addObject("App::DocumentObjectGroup", "Notched")
        _label(g, name, "Notched")
        outs = []
        for lab in labs:
            f = _feat(d, shapes[lab].removeSplitter(), None, "%s notched" % objs[lab][0].Label)
            g.addObject(f)
            outs.append(f.Label)
            _hide(objs[lab][0])
    return {"id": g.Label, "parts": outs, "joints": made, "summary": "%d crossings notched (half depth each, %s "
            "clearance): %s." % (made, fl(cl), ", ".join("%s %s" % (lab, _vol(shapes[lab].Volume)) for lab in
                                                        labs[:8]))}


DOCS["notch_slots"] = {
    "refs": "crossing plates: 'A1,A2; B1,B2' - group 1 is slotted from the top, group 2 from the bottom; a plain "
            "list 'A,B,C' slots each earlier plate from the top where it meets a later one",
    "axis": "direction the slots run (default z, up)",
    "clearance": "extra slot width for the fit (e.g. 0.1mm for laser kerf)",
    "name": "label of the group of notched plates (originals are hidden)",
    "example": "notch_slots refs='Rib1,Rib2,Rib3; Spar1,Spar2' clearance=0.1mm",
}
