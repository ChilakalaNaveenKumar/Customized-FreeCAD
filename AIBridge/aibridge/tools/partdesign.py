"""SolidWorks-style part modelling: sketch, body, pad, pocket, revolution, hole, chamfer, shell, draft, pattern,
loft, sweep, params, material, mass_props, clash, surface (PartDesign, Sketcher, Spreadsheet, Surface)."""
import math
import re

import FreeCAD
import Part
from FreeCAD import Vector

from .. import units
from ..registry import ToolFailed, doc as _doc, obj as _obj, tool
from .bim import _guard, _label

fl = units.fmt_len


def _fail(msg, hint=None):
    raise ToolFailed(msg, hint)


def _bool(v, name):
    return units.boolean(v, name)


def _vol(mm3):
    if units._IMP[0]:
        return "%.2f in3" % (mm3 / 16387.064) if mm3 < 28316846.592 else "%.2f ft3" % (mm3 / 28316846.592)
    if abs(mm3) < 1e5:
        return "%.1f mm3" % mm3
    return "%.2f cm3" % (mm3 / 1e3) if abs(mm3) < 1e9 else "%.3f m3" % (mm3 / 1e9)


def _area(mm2):
    if units._IMP[0]:
        return "%.2f in2" % (mm2 / 645.16)
    return "%.1f mm2" % mm2 if abs(mm2) < 1e6 else "%.3f m2" % (mm2 / 1e6)


def _mass(kg):
    if units._IMP[0]:
        return "%.3f lb" % (kg / 0.45359237)
    return "%.1f g" % (kg * 1000) if kg < 1 else "%.3f kg" % kg


def _pt(v):
    return "(%s)" % ", ".join(fl(c) for c in (v.x, v.y, v.z))


def _items(v):
    """'a, b; c' or [a, b] -> ['a', 'b', 'c']."""
    if isinstance(v, (list, tuple)):
        return [str(x).strip() for x in v if str(x).strip()]
    return [x.strip() for x in re.split(r"[;,\n]", str(v or "")) if x.strip()]


# ------------------------------------------------------------------ bodies and references

def _bodies(d):
    return [o for o in d.Objects if o.TypeId == "PartDesign::Body"]


def _body_of(o):
    if o.TypeId == "PartDesign::Body":
        return o
    for p in o.InList:
        if p.TypeId == "PartDesign::Body" and o in p.Group:
            return p
    return None


def _body(ref=None, create=True):
    d = _doc()
    if ref:
        o = _obj(ref)
        b = _body_of(o)
        if b is None:
            _fail("%s is not a PartDesign body or a feature in one" % o.Label,
                  "bodies: %s; make one with body name=..." % (", ".join(x.Label for x in _bodies(d)) or "none"))
        return b
    bs = _bodies(d)
    cur = d.Meta.get("AIBody")
    for b in bs:
        if b.Name == cur:
            return b
    if bs:
        return bs[-1]
    if not create:
        _fail("there is no body yet", "make one with body name=Part1, then sketch + pad")
    b = d.addObject("PartDesign::Body", "Body")
    _set_current(b)
    return b


def _set_current(b):
    m = dict(b.Document.Meta)
    m["AIBody"] = b.Name
    b.Document.Meta = m
    if FreeCAD.GuiUp:
        try:
            import FreeCADGui
            FreeCADGui.ActiveDocument.ActiveView.setActiveObject("pdbody", b)
        except Exception:
            pass


def _origin(b, role):
    for f in b.Origin.OriginFeatures:
        if f.Role == role:
            return f
    _fail("body %s has no %s" % (b.Label, role))


def _vol_of(b):
    sh = b.Shape
    return sh.Volume if not sh.isNull() and sh.Solids else 0.0


def _feature(o):
    """A body stands for its tip feature."""
    if o.TypeId == "PartDesign::Body":
        if o.Tip is None:
            _fail("body %s is empty" % o.Label, "pad a sketch first")
        return o.Tip
    return o


_DIRS = {"top": (0, 0, 1), "bottom": (0, 0, -1), "front": (0, -1, 0), "back": (0, 1, 0),
         "left": (-1, 0, 0), "right": (1, 0, 0)}


def _face_ids(sh, spec, owner="the solid"):
    """'top', 'Face6', '6', 'top,left' -> sorted 1-based face numbers of sh."""
    out = set()
    for s in _items(spec):
        k = s.lower()
        if k in _DIRS:
            dv = Vector(*_DIRS[k])
            cand = []
            for i, f in enumerate(sh.Faces):
                try:
                    u0, u1, v0, v1 = f.ParameterRange
                    n = f.normalAt((u0 + u1) / 2, (v0 + v1) / 2)
                except Exception:
                    continue
                if f.Surface.TypeId == "Part::GeomPlane" and n.dot(dv) > 0.999:
                    cand.append((f.CenterOfMass.dot(dv), i + 1))
            if not cand:
                _fail("%s has no flat %s face" % (owner, k), "use a face number like Face3 (1..%d)" % len(sh.Faces))
            top = max(c[0] for c in cand)
            out.update(i for c, i in cand if c > top - 1e-6)
            continue
        m = re.match(r"^(?:face)?(\d+)$", k)
        if not m or not 1 <= int(m.group(1)) <= len(sh.Faces):
            _fail("cannot read face %r of %s" % (s, owner),
                  "use top/bottom/front/back/left/right or Face1..Face%d" % len(sh.Faces))
        out.add(int(m.group(1)))
    if not out:
        _fail("no faces given", "e.g. faces=top or faces='Face3,Face5'")
    return sorted(out)


def _edge_ids(sh, spec, owner="the solid"):
    """'all', '1,3', 'Edge4', or face words ('top' = the edges around the top face) -> 1-based edge numbers."""
    if str(spec).strip().lower() == "all":
        return list(range(1, len(sh.Edges) + 1))
    out = set()
    for s in _items(spec):
        k = s.lower()
        m = re.match(r"^(?:edge)?(\d+)$", k)
        if m:
            if not 1 <= int(m.group(1)) <= len(sh.Edges):
                _fail("edge %s is out of range" % s, "%s has edges 1..%d" % (owner, len(sh.Edges)))
            out.add(int(m.group(1)))
            continue
        if k in _DIRS or re.match(r"^face\d+$", k):
            for fi in _face_ids(sh, k, owner):
                for e in sh.Faces[fi - 1].Edges:
                    out.update(i + 1 for i, x in enumerate(sh.Edges) if x.isSame(e))
            continue
        _fail("cannot read edge %r" % s, "use 'all', numbers like '1,3,5', or a face word like top (its edges)")
    if not out:
        _fail("no edges given", "use 'all' or numbers like '1,3,5'")
    return sorted(out)


def _face_ref(spec):
    """'Pad:top' / 'Body:Face6' -> (feature, 'FaceN')."""
    if ":" not in str(spec):
        _fail("face %r needs an object and a face" % (spec,), "e.g. Pad:top or Pad:Face6")
    lab, _, f = str(spec).rpartition(":")
    o = _feature(_obj(lab.strip()))
    sh = getattr(o, "Shape", None)
    if sh is None or sh.isNull() or not sh.Faces:
        _fail("%s has no faces" % o.Label, "pick a solid feature or body")
    ids = _face_ids(sh, f, o.Label)
    if len(ids) != 1:
        _fail("%r matches %d faces" % (spec, len(ids)), "give one face number, e.g. %s:Face%d" % (lab, ids[0]))
    return o, "Face%d" % ids[0]


def _axis_ref(b, spec, sk=None):
    """X/Y/Z body axes, H_Axis/V_Axis of the sketch, g3 (a sketch line), or Obj:EdgeN -> (obj, [sub])."""
    s = str(spec).strip()
    k = s.lower().replace("-", "_")
    if k in ("x", "y", "z", "x_axis", "y_axis", "z_axis"):
        return (_origin(b, k[0].upper() + "_Axis"), [""])
    if k in ("h", "v", "h_axis", "v_axis") and sk is not None:
        return (sk, [k[0].upper() + "_Axis"])
    m = re.match(r"^g(\d+)$", k)
    if m and sk is not None:
        return (sk, ["Edge%d" % int(m.group(1))])
    if ":" not in s and _datum(s, ("PartDesign::Line", "App::Line")):
        return (_datum(s, ("PartDesign::Line", "App::Line")), [""])
    if ":" in s:
        lab, _, sub = s.rpartition(":")
        o = _obj(lab.strip())
        sub = sub.strip()
        if sub.lower() in ("h_axis", "v_axis"):
            return (o, [sub[0].upper() + "_Axis"])
        if not re.match(r"^Edge\d+$", sub, re.I):
            _fail("cannot read axis %r" % s, "use X, Y, Z, H_Axis, V_Axis, g3 (sketch line) or Pad:Edge5")
        return (o, ["Edge" + sub[4:]])
    _fail("cannot read axis/direction %r" % s,
          "use X, Y, Z, H_Axis, V_Axis, g3 (a sketch line), Pad:Edge5 or a datum axis label")


def _datum(label, types):
    """A datum plane/line given by its label (made with the datum tool), else None."""
    d = FreeCAD.ActiveDocument
    hits = (d.getObjectsByLabel(str(label).strip()) or [d.getObject(str(label).strip())]) if d else []
    return next((o for o in hits if o is not None and o.TypeId in types), None)


def _plane_ref(b, spec):
    k = str(spec).strip().upper().replace("_PLANE", "")
    if k in ("XY", "XZ", "YZ"):
        return (_origin(b, k + "_Plane"), [""])
    if ":" not in str(spec) and _datum(spec, ("PartDesign::Plane", "App::Plane")):
        return (_datum(spec, ("PartDesign::Plane", "App::Plane")), [""])
    if ":" not in str(spec):
        _fail("cannot read plane %r" % (spec,), "use XY, XZ, YZ or a face like Pad:Face2 / Pad:left")
    o, f = _face_ref(spec)
    return (o, [f])


def _sketch(ref):
    o = _obj(ref)
    if o.TypeId != "Sketcher::SketchObject":
        _fail("%s is not a sketch" % o.Label, "make one with sketch plane=XY geometry=...")
    b = _body_of(o)
    if b is None:
        _fail("sketch %s is not inside a body" % o.Label, "make the sketch with the sketch tool (it puts it in a body)")
    return o, b


def _built(f, what, hint):
    f.Document.recompute()
    st = f.State
    sh = getattr(f, "Shape", None)
    if "Invalid" in st or "Error" in st or sh is None or sh.isNull():
        msg = ""
        try:
            msg = f.getStatusString()
        except Exception:
            pass
        _fail("%s failed%s" % (what, (": " + msg) if msg and msg != "Valid" else ""), hint)
    if not sh.isValid():
        _fail("%s made an invalid solid" % what, hint)
    return sh


def _hide(*objs):
    for o in objs:
        try:
            o.Visibility = False
        except Exception:
            pass


def _add(b, typ, name, default):
    old = b.Tip
    f = b.newObject(typ, default)
    if not typ.startswith("Sketcher::"):
        if b.Tip is not f:
            b.Tip = f  # patterns do not move the tip by themselves
        if old is not None:
            _hide(old)
    lbl = _label(f, name, default)
    return f, lbl


def _change(b, before, add, what, hint):
    after = _vol_of(b)
    dv = after - before
    n = len(b.Shape.Solids) if not b.Shape.isNull() else 0
    if n > 1:
        _fail("%s left the body in %d separate solids" % (what, n),
              "a body is one solid: make the new feature touch or overlap the existing one")
    if add and dv < 1e-6:
        _fail("%s added no material" % what, hint)
    if not add and dv > -1e-6:
        _fail("%s removed no material" % what, hint)
    return after, dv


# ------------------------------------------------------------------ sketch

_POS = {"start": 1, "s": 1, "1": 1, "end": 2, "e": 2, "2": 2, "center": 3, "centre": 3, "c": 3, "mid": 3, "3": 3}
_REF = re.compile(r"^(g\d+|e\d+|origin|x_axis|y_axis|h_axis|v_axis)(?:\.(\w+))?$", re.I)


def _p2(s):
    v = units.point(s)
    return Vector(v.x, v.y, 0)


def _geometry(items):
    """Text items -> [(kind, [Part geometries], [auto constraints as tuples with local indices], construction)]."""
    out = []
    for raw in items:
        t = raw.split()
        if not t:
            continue
        kind = t[0].lower()
        cons = "construction" in [x.lower() for x in t[1:]]
        a = [x for x in t[1:] if x.lower() not in ("construction", "center", "centre")]
        centred = any(x.lower() in ("center", "centre") for x in t[1:])
        try:
            if kind == "line" and len(a) == 2:
                p, q = _p2(a[0]), _p2(a[1])
                if (p - q).Length < 1e-6:
                    _fail("line %r has zero length" % raw, "give two different points")
                out.append((kind, [Part.LineSegment(p, q)], [], cons))
            elif kind == "polyline" and len(a) >= 2:
                closed = a[-1].lower() == "closed"
                pts = [_p2(x) for x in (a[:-1] if closed else a)]
                n = len(pts) if closed else len(pts) - 1
                if len(pts) < (3 if closed else 2):
                    _fail("polyline %r needs more points" % raw, "e.g. polyline 0,0 40,0 40,20 closed")
                geos = [Part.LineSegment(pts[i], pts[(i + 1) % len(pts)]) for i in range(n)]
                if any(g.length() < 1e-6 for g in geos):
                    _fail("polyline %r repeats a point" % raw, "remove the repeated point")
                cc = [("Coincident", i, 2, (i + 1) % n, 1) for i in range(n if closed else n - 1)]
                out.append((kind, geos, cc, cons))
            elif kind == "rect" and len(a) == 3:
                c, w, h = _p2(a[0]), units.length(a[1]), units.length(a[2])
                if w <= 0 or h <= 0:
                    _fail("rect %r needs a positive width and height" % raw, "rect x,y width height")
                x, y = (c.x - w / 2, c.y - h / 2) if centred else (c.x, c.y)
                pts = [Vector(x, y, 0), Vector(x + w, y, 0), Vector(x + w, y + h, 0), Vector(x, y + h, 0)]
                geos = [Part.LineSegment(pts[i], pts[(i + 1) % 4]) for i in range(4)]
                cc = [("Coincident", i, 2, (i + 1) % 4, 1) for i in range(4)]
                cc += [("Horizontal", 0), ("Horizontal", 2), ("Vertical", 1), ("Vertical", 3)]
                out.append((kind, geos, cc, cons))
            elif kind == "circle" and len(a) == 2:
                c, r = _p2(a[0]), units.length(a[1])
                if r <= 0:
                    _fail("circle %r needs a positive radius" % raw, "circle cx,cy radius")
                out.append((kind, [Part.Circle(c, Vector(0, 0, 1), r)], [], cons))
            elif kind == "arc" and len(a) == 4:
                c, r = _p2(a[0]), units.length(a[1])
                a1, a2 = math.radians(units.angle(a[2])), math.radians(units.angle(a[3]))
                if r <= 0:
                    _fail("arc %r needs a positive radius" % raw, "arc cx,cy radius start_angle end_angle")
                while a2 <= a1:
                    a2 += 2 * math.pi
                out.append((kind, [Part.ArcOfCircle(Part.Circle(c, Vector(0, 0, 1), r), a1, a2)], [], cons))
            elif kind == "slot" and len(a) == 3:
                p, q, r = _p2(a[0]), _p2(a[1]), units.length(a[2])
                if r <= 0 or (q - p).Length < 1e-6:
                    _fail("slot %r needs two different centres and a positive radius" % raw, "slot x1,y1 x2,y2 radius")
                ang = math.atan2(q.y - p.y, q.x - p.x)
                nrm = Vector(-math.sin(ang), math.cos(ang), 0) * r
                geos = [Part.LineSegment(p - nrm, q - nrm),
                        Part.ArcOfCircle(Part.Circle(q, Vector(0, 0, 1), r), ang - math.pi / 2, ang + math.pi / 2),
                        Part.LineSegment(q + nrm, p + nrm),
                        Part.ArcOfCircle(Part.Circle(p, Vector(0, 0, 1), r), ang + math.pi / 2, ang + 3 * math.pi / 2)]
                cc = [("Tangent", 0, 2, 1, 1), ("Tangent", 1, 2, 2, 1), ("Tangent", 2, 2, 3, 1),
                      ("Tangent", 3, 2, 0, 1), ("Equal", 1, 3)]
                out.append((kind, geos, cc, cons))
            elif kind == "point" and len(a) == 1:
                out.append((kind, [Part.Point(_p2(a[0]))], [], cons))
            else:
                _fail("cannot read geometry %r" % raw, "use: line x,y x,y | polyline x,y x,y ... [closed] | rect x,y w h "
                      "[center] | circle cx,cy r | arc cx,cy r a1 a2 | slot x1,y1 x2,y2 r | point x,y")
        except units.UnitError as e:
            _fail("cannot read geometry %r: %s" % (raw, e), "points are x,y with no spaces; sizes may have units")
    return out


def _ends(g):
    if isinstance(g, (Part.LineSegment, Part.ArcOfCircle)):
        return [(1, g.StartPoint), (2, g.EndPoint)]
    return []


def _ref(tok, ngeo):
    m = _REF.match(tok)
    if not m:
        return None
    base, pos = m.group(1).lower(), m.group(2)
    if base == "origin":
        return (-1, 1)
    if base in ("x_axis", "h_axis"):
        geo = -1
    elif base in ("y_axis", "v_axis"):
        geo = -2
    elif base[0] == "e":
        geo = -2 - int(base[1:])  # external (projected) geometry e1, e2 ... is -3, -4 ...
    else:
        geo = int(base[1:]) - 1
        if not 0 <= geo < ngeo:
            _fail("%s does not exist" % tok, "this sketch has g1..g%d" % ngeo)
    if pos is None:
        return (geo, None)
    if pos.lower() not in _POS:
        _fail("cannot read point %r" % tok, "use .start, .end or .center")
    return (geo, _POS[pos.lower()])


def _constraint(sk, spec, ngeo):
    """One constraint text -> list of Sketcher.Constraint plus an optional name."""
    import Sketcher
    C = Sketcher.Constraint
    toks = spec.split()
    if not toks:
        return [], None
    kind = toks[0].lower()
    name = None
    refs, vals = [], []
    for t in toks[1:]:
        if t.startswith("@"):
            name = t[1:]
            continue
        r = _ref(t, ngeo)
        (refs if r else vals).append(r or t)
    pts = [r for r in refs if r[1] is not None]
    crv = [r for r in refs if r[1] is None]

    def val(i=0, ang=False):
        if len(vals) <= i:
            _fail("constraint %r needs a value" % spec, "e.g. 'distance g1 40mm' or 'angle g1 30deg'")
        return math.radians(units.angle(vals[i])) if ang else units.length(vals[i])

    shape = (len(pts), len(crv), len(vals))
    if kind == "coincident" and shape == (2, 0, 0):
        return [C("Coincident", pts[0][0], pts[0][1], pts[1][0], pts[1][1])], name
    if kind in ("coincident", "point_on", "on") and shape == (1, 1, 0):
        return [C("PointOnObject", pts[0][0], pts[0][1], crv[0][0])], name
    if kind in ("horizontal", "vertical"):
        K = kind.capitalize()
        if shape == (0, 1, 0):
            return [C(K, crv[0][0])], name
        if shape == (2, 0, 0):
            return [C(K, pts[0][0], pts[0][1], pts[1][0], pts[1][1])], name
    if kind in ("parallel", "perpendicular", "tangent") and shape == (0, 2, 0):
        return [C(kind.capitalize(), crv[0][0], crv[1][0])], name
    if kind == "tangent" and shape == (2, 0, 0):
        return [C("Tangent", pts[0][0], pts[0][1], pts[1][0], pts[1][1])], name
    if kind == "equal" and len(crv) >= 2 and not pts and not vals:
        return [C("Equal", crv[0][0], c[0]) for c in crv[1:]], name
    if kind in ("distance", "length"):
        if shape == (0, 1, 1):
            return [C("Distance", crv[0][0], val())], name
        if shape == (2, 0, 1):
            return [C("Distance", pts[0][0], pts[0][1], pts[1][0], pts[1][1], val())], name
        if shape == (1, 1, 1):
            return [C("Distance", pts[0][0], pts[0][1], crv[0][0], val())], name
    if kind in ("distance_x", "distance_y"):
        K = "DistanceX" if kind.endswith("x") else "DistanceY"
        if shape == (0, 1, 1):
            return [C(K, crv[0][0], val())], name
        if shape == (1, 0, 1):
            return [C(K, pts[0][0], pts[0][1], val())], name
        if shape == (2, 0, 1):
            return [C(K, pts[0][0], pts[0][1], pts[1][0], pts[1][1], val())], name
    if kind in ("radius", "diameter") and shape == (0, 1, 1):
        if val() <= 0:
            _fail("%s must be above 0" % kind, spec)
        return [C(kind.capitalize(), crv[0][0], val())], name
    if kind == "angle":
        if shape == (0, 1, 1):
            return [C("Angle", crv[0][0], val(ang=True))], name
        if shape == (0, 2, 1):
            return [C("Angle", crv[0][0], crv[1][0], val(ang=True))], name
    if kind == "symmetric":
        if shape == (2, 1, 0):
            return [C("Symmetric", pts[0][0], pts[0][1], pts[1][0], pts[1][1], crv[0][0])], name
        if shape == (3, 0, 0):
            return [C("Symmetric", pts[0][0], pts[0][1], pts[1][0], pts[1][1], pts[2][0], pts[2][1])], name
    if kind == "midpoint" and shape == (1, 1, 0):
        return [C("Symmetric", crv[0][0], 1, crv[0][0], 2, pts[0][0], pts[0][1])], name
    if kind in ("fix", "lock"):
        if shape == (1, 0, 0):
            p = sk.getPoint(pts[0][0], pts[0][1])
            return [C("DistanceX", pts[0][0], pts[0][1], p.x), C("DistanceY", pts[0][0], pts[0][1], p.y)], name
        if shape == (0, 1, 0):
            return [C("Block", crv[0][0])], name
    _fail("cannot read constraint %r" % spec,
          "forms: horizontal g1 | vertical g2 | coincident g1.end g2.start | point_on g1.start g5 | parallel g1 g3 | "
          "perpendicular g1 g2 | tangent g1 g5 | equal g1 g3 | distance g1 40 | distance g1.start g2.end 25 | "
          "distance_x g1.start 10 | distance_y g1 20 | radius g5 6 | diameter g5 12 | angle g1 30deg | "
          "symmetric g1.start g1.end y_axis | midpoint origin g1 | fix g1.start; refs: gN, gN.start/.end/.center, "
          "origin, x_axis, y_axis; '@name' names a dimension")


@tool("sketch", "Constrained 2D sketch on XY/XZ/YZ or a face (Pad:top): geometry 'rect 0,0 40 20; circle 20,10 5' "
      "+ constraints 'distance g1 40; radius g5 5'; reports degrees of freedom left, fails on conflicts")
def sketch(geometry="", constraints="", plane="XY", offset=0, body=None, edit=None, full=False, name=None):
    import Sketcher
    d = _doc()
    full = _bool(full, "full")
    geo_items = _items_semis(geometry)
    con_items = _items_semis(constraints)
    if edit:
        sk, b = _sketch(edit)
    else:
        if not geo_items:
            _fail("a new sketch needs geometry", "e.g. geometry='rect 0,0 40 20; circle 20,10 5'")
        pk = str(plane).strip().upper().replace("_PLANE", "")
        dp = _datum(plane, ("PartDesign::Plane", "App::Plane")) if ":" not in str(plane) else None
        if pk in ("XY", "XZ", "YZ"):
            b = _body(body)
            sup = (_origin(b, pk + "_Plane"), "")
        elif dp is not None:
            b = _body_of(dp) or _body(body)
            sup = (dp, "")
        else:
            o, f = _face_ref(plane)
            b = _body_of(o)
            if b is None:
                _fail("%s is not in a body" % o.Label, "sketch on a face of a PartDesign feature (pad, pocket, ...)")
            if body and _body(body) is not b:
                _fail("face %s belongs to body %s, not %s" % (plane, b.Label, body), "drop body= or pick a face of it")
            sup = (o, f)
    with _guard(d):
        if not edit:
            sk, lbl = _add(b, "Sketcher::SketchObject", name, "Sketch")
            sk.AttachmentSupport = [sup]
            sk.MapMode = "FlatFace"
            off = units.length(offset)
            if off:
                sk.AttachmentOffset = FreeCAD.Placement(Vector(0, 0, off), FreeCAD.Rotation())
        n0 = sk.GeometryCount
        c0 = sk.ConstraintCount
        desc = {}
        made = []
        ends = []
        for kind, geos, auto, cons in _geometry(geo_items):
            first = sk.GeometryCount
            for g in geos:
                sk.addGeometry(g, cons)
            for c in auto:
                if c[0] in ("Horizontal", "Vertical"):
                    tup = (c[0], c[1] + first)
                elif c[0] == "Equal":
                    tup = (c[0], c[1] + first, c[2] + first)
                else:
                    tup = (c[0], c[1] + first, c[2], c[3] + first, c[4])
                desc[sk.addConstraint(Sketcher.Constraint(*tup))] = "%s (auto)" % kind
            rng = "g%d" % (first + 1) if len(geos) == 1 else "g%d-g%d" % (first + 1, first + len(geos))
            made.append("%s %s" % (kind, rng))
            if kind not in ("rect", "slot"):
                for gi, g in enumerate(geos):
                    ends += [(first + gi, p, v) for p, v in _ends(g)]
        joined = set()
        for i, (g1, p1, v1) in enumerate(ends):
            for g2, p2, v2 in ends[i + 1:]:
                if g1 != g2 and (v1 - v2).Length < 1e-6 and (g2, p2) not in joined \
                        and not _already_joined(sk, g1, p1, g2, p2):
                    desc[sk.addConstraint(Sketcher.Constraint("Coincident", g1, p1, g2, p2))] = "coincident (auto)"
                    joined.add((g2, p2))
        for spec in con_items:
            cs, cname = _constraint(sk, spec, sk.GeometryCount)
            for c in cs:
                i = sk.addConstraint(c)
                desc[i] = spec
                if cname and c is cs[0]:
                    try:
                        sk.renameConstraint(i, cname)
                    except Exception:
                        _fail("cannot name a dimension %r" % cname, "use letters, digits and _ only, unique per sketch")
        rc = sk.solve()
        bad = [("conflicting", sk.ConflictingConstraints), ("redundant", sk.RedundantConstraints),
               ("malformed", getattr(sk, "MalformedConstraints", []))]
        for what, lst in bad:
            if lst:
                names = ["#%d %s" % (i, desc.get(i - 1, "existing")) for i in lst]
                _fail("%s constraints: %s" % (what, "; ".join(names)),
                      "remove or change one of them (a %s constraint over-defines the sketch)" % what)
        if rc != 0:
            _fail("the sketch did not solve (code %d)" % rc, "check the constraint values fit the geometry")
        dof = sk.DoF
        if full and dof > 0:
            _fail("the sketch still has %d degrees of freedom" % dof,
                  "add dimensions/relations until 0 (e.g. coincident g1.start origin, distance g1 40)")
        sk.recompute()
        if "Invalid" in sk.State or "Error" in sk.State:
            _fail("the sketch could not be built", "check the geometry and constraints")
        lbl = sk.Label
    sh = sk.Shape
    closed = bool(sh.Wires) and all(w.isClosed() for w in sh.Wires)
    state = "fully constrained" if dof == 0 else "%d degrees of freedom left" % dof
    return {"id": lbl, "summary": "Sketch %s in %s: %d geometry (%s), %d constraints, %s, %s." % (
        lbl, b.Label, sk.GeometryCount, ", ".join(made) or "none added", sk.ConstraintCount, state,
        "closed profile" if closed else ("open" if sh.Edges else "points only")),
        "dof": dof, "geometry": made, "constraints_added": sk.ConstraintCount - c0,
        "geometry_added": sk.GeometryCount - n0, "body": b.Label}


def _already_joined(sk, g1, p1, g2, p2):
    for c in sk.Constraints:
        if c.Type == "Coincident" and {(c.First, c.FirstPos), (c.Second, c.SecondPos)} == {(g1, p1), (g2, p2)}:
            return True
    return False


def _items_semis(v):
    """Geometry/constraint lists split on ';' or newlines only (points contain commas)."""
    if isinstance(v, (list, tuple)):
        return [str(x).strip() for x in v if str(x).strip()]
    return [x.strip() for x in re.split(r"[;\n]", str(v or "")) if x.strip()]


# ------------------------------------------------------------------ body and features

@tool("body", "Create or pick the PartDesign body that later sketches/features go into; name=Bracket")
def body(name=None):
    d = _doc()
    if name:
        hits = [o for o in d.getObjectsByLabel(str(name).strip()) if o.TypeId == "PartDesign::Body"]
        if hits:
            b = hits[0]
            _set_current(b)
            feats = [o.Label for o in b.Group if o.TypeId.startswith(("PartDesign::", "Sketcher::"))]
            return {"id": b.Label, "summary": "Picked body %s: %d features (%s), tip %s, volume %s." % (
                b.Label, len(feats), ", ".join(feats[-8:]) or "empty", b.Tip.Label if b.Tip else "none",
                _vol(_vol_of(b))), "features": feats, "created": False}
    with _guard(d):
        b = d.addObject("PartDesign::Body", "Body")
        lbl = _label(b, name, "Body")
        _set_current(b)
    return {"id": lbl, "summary": "New empty body %s; sketches and features now go into it." % lbl, "created": True}


def _extrude(kind, sketch, length, up_to, through_all, symmetric, reversed, taper, name):
    d = _doc()
    sk, b = _sketch(sketch)
    through_all, symmetric, reversed = (_bool(through_all, "through_all"), _bool(symmetric, "symmetric"),
                                        _bool(reversed, "reversed"))
    tp = units.angle(taper)
    if abs(tp) >= 89:
        _fail("taper %g deg is too steep" % tp, "use an angle between -89deg and 89deg")
    if sum(map(bool, (length is not None, up_to, through_all))) != 1:
        _fail("give exactly one of length, up_to or through_all",
              "e.g. length=20mm, up_to=Pad:top, or through_all=true")
    if not sk.Shape.Wires or not all(w.isClosed() for w in sk.Shape.Wires):
        _fail("sketch %s is not a closed profile" % sk.Label, "close the outline (rect, circle, closed polyline)")
    before = _vol_of(b)
    if kind == "Pocket" and before <= 0:
        _fail("body %s has no solid to cut" % b.Label, "pad something first")
    with _guard(d):
        f, lbl = _add(b, "PartDesign::" + kind, name, kind)
        f.Profile = sk
        L = 0.0
        if length is not None:
            L = units.length(length)
            if L <= 0:
                _fail("length must be above 0", "flip the direction with reversed=true instead")
            f.Type = "Length"
            f.Length = L
        elif up_to:
            fo, fs = _face_ref(up_to)
            f.Type = "UpToFace"
            f.UpToFace = (fo, [fs])
        else:
            f.Type = "UpToLast" if kind == "Pad" else "ThroughAll"
        if symmetric:
            f.SideType = "Symmetric"
        f.Reversed = reversed
        f.TaperAngle = tp
        hint = ("pocket cuts into the face the sketch sits on: try reversed=true, a longer length, or check the profile "
                "overlaps the solid") if kind == "Pocket" else "try reversed=true, a smaller taper, or another face"
        _built(f, kind.lower(), hint)
        after, dv = _change(b, before, kind == "Pad", kind.lower(), hint)
        _hide(sk)
    how = ("%s" % fl(L)) if length is not None else ("up to %s" % up_to if up_to else "through all")
    extra = (", symmetric" if symmetric else "") + (", reversed" if reversed else "") + (
        ", taper %g deg" % tp if tp else "")
    return {"id": lbl, "summary": "%s %s of %s %s%s: body %s volume %s (%s%s)." % (
        kind, lbl, sk.Label, how, extra, b.Label, _vol(after), "+" if dv > 0 else "-", _vol(abs(dv))),
        "volume_mm3": round(after, 3), "body": b.Label}


@tool("pad", "PartDesign pad (extruded boss) of a closed sketch: length=20mm, or up_to=Pad:top, or through_all; "
      "symmetric, reversed, taper=5deg")
def pad(sketch, length=None, up_to=None, through_all=False, symmetric=False, reversed=False, taper=0, name=None):
    return _extrude("Pad", sketch, length, up_to, through_all, symmetric, reversed, taper, name)


@tool("pocket", "PartDesign pocket (extruded cut) of a closed sketch: length=5mm, up_to=face, or through_all; "
      "symmetric, reversed, taper")
def pocket(sketch, length=None, up_to=None, through_all=False, symmetric=False, reversed=False, taper=0, name=None):
    return _extrude("Pocket", sketch, length, up_to, through_all, symmetric, reversed, taper, name)


@tool("revolution", "PartDesign revolve of a sketch about an axis (V_Axis, H_Axis, X/Y/Z, g3): angle=360deg; "
      "cut=true makes a groove")
def revolution(sketch, axis="V_Axis", angle="360deg", symmetric=False, reversed=False, cut=False, name=None):
    d = _doc()
    sk, b = _sketch(sketch)
    cut, symmetric, reversed = _bool(cut, "cut"), _bool(symmetric, "symmetric"), _bool(reversed, "reversed")
    a = units.angle(angle)
    if not 0 < a <= 360:
        _fail("angle must be in (0, 360] deg", "e.g. angle=360deg or angle=90deg")
    if not sk.Shape.Wires or not all(w.isClosed() for w in sk.Shape.Wires):
        _fail("sketch %s is not a closed profile" % sk.Label, "close the outline first")
    before = _vol_of(b)
    if cut and before <= 0:
        _fail("body %s has no solid to cut" % b.Label, "pad or revolve something first")
    kind = "Groove" if cut else "Revolution"
    with _guard(d):
        f, lbl = _add(b, "PartDesign::" + kind, name, kind)
        f.Profile = sk
        f.ReferenceAxis = _axis_ref(b, axis, sk)
        f.Angle = a
        f.Midplane = symmetric
        f.Reversed = reversed
        hint = "the profile must lie on one side of the axis and not cross it; check axis (V_Axis/H_Axis/g3)"
        _built(f, kind.lower(), hint)
        after, dv = _change(b, before, not cut, kind.lower(), hint)
        _hide(sk)
    return {"id": lbl, "summary": "%s %s of %s about %s by %g deg: body %s volume %s (%s%s)." % (
        kind, lbl, sk.Label, axis, a, b.Label, _vol(after), "+" if dv > 0 else "-", _vol(abs(dv))),
        "volume_mm3": round(after, 3), "body": b.Label}


def _thread(size):
    s = str(size).strip().upper().replace(" ", "")
    m = re.match(r"^M(\d+(?:\.\d+)?)(?:X(\d+(?:\.\d+)?))?$", s)
    if not m:
        _fail("cannot read thread %r" % size, "use an ISO metric size like M6 (coarse) or M8x1 (fine)")
    return m.group(1), m.group(2)


@tool("hole", "PartDesign hole at sketch circle/point centres or at points on a face: diameter or thread=M6, "
      "depth or through; counterbore/countersink")
def hole(sketch=None, face=None, at=None, diameter=None, depth=None, through=False, thread=None,
         cbore_diameter=None, cbore_depth=None, csink_diameter=None, csink_angle="90deg", drill_point="flat",
         name=None):
    d = _doc()
    through = _bool(through, "through")
    if bool(sketch) == bool(face):
        _fail("give sketch= (circles/points mark the centres) or face= with at=",
              "e.g. hole face=Pad:top at='10,10; 30,10' diameter=6mm depth=10mm")
    if face and not at:
        _fail("face= needs at= hole centres", "e.g. at='10,10; 30,10' (x,y on the face; x,y,z = global points)")
    if (depth is None) == (not through):
        _fail("give depth= or through=true (one of them)", "e.g. depth=12mm or through=true")
    if diameter is None and not thread:
        _fail("give diameter= or thread=", "e.g. diameter=6.6mm or thread=M6")
    if cbore_diameter and csink_diameter:
        _fail("a hole is either counterbored or countersunk", "drop cbore_* or csink_*")
    if bool(cbore_diameter) != bool(cbore_depth):
        _fail("a counterbore needs cbore_diameter and cbore_depth", "e.g. cbore_diameter=11mm cbore_depth=6.5mm")
    tsize = None
    if thread:
        major, pitch = _thread(thread)
    with _guard(d):
        if sketch:
            sk, b = _sketch(sketch)
        else:
            fo, fs = _face_ref(face)
            b = _body_of(fo)
            if b is None:
                _fail("%s is not in a body" % fo.Label, "holes go on faces of PartDesign features")
            sk, _ = _add(b, "Sketcher::SketchObject", None, "HoleSketch")
            sk.AttachmentSupport = [(fo, fs)]
            sk.MapMode = "FlatFace"
            d.recompute()
            inv = sk.getGlobalPlacement().inverse()
            for p in _items_semis(at):
                v = units.point(p)
                if len(p.split(",")) == 3:
                    v = inv.multVec(v)
                sk.addGeometry(Part.Circle(Vector(v.x, v.y, 0), Vector(0, 0, 1), 1.0))
        centres = [g for g in sk.Geometry if isinstance(g, (Part.Circle, Part.Point))]
        if not centres:
            _fail("sketch %s has no circles or points to drill" % sk.Label, "add 'circle x,y r' or 'point x,y' to it")
        before = _vol_of(b)
        if before <= 0:
            _fail("body %s has no solid to drill" % b.Label, "pad something first")
        f, lbl = _add(b, "PartDesign::Hole", name, "Hole")
        f.Profile = sk
        if thread:
            fine = pitch is not None
            f.Threaded = True
            f.ThreadType = "ISOMetricFineProfile" if fine else "ISOMetricProfile"
            sizes = f.getEnumerationsOfProperty("ThreadSize")
            hit = []
            for s in sizes:
                m = re.match(r"^M(\d+(?:\.\d+)?)x(\d+(?:\.\d+)?)$", s)
                if m and float(m.group(1)) == float(major) and (not fine or float(m.group(2)) == float(pitch)):
                    hit.append(s)
            if not hit:
                _fail("no ISO %s thread %s" % ("fine" if fine else "coarse", thread),
                      "sizes: %s" % ", ".join(s.split("x")[0] if not fine else s for s in sizes[:40]))
            f.ThreadSize = hit[0]
            tsize = hit[0]
        else:
            dia = units.length(diameter)
            if dia <= 0:
                _fail("diameter must be above 0", "e.g. diameter=6mm")
            f.Diameter = dia
        if through:
            f.DepthType = "ThroughAll"
        else:
            dep = units.length(depth)
            if dep <= 0:
                _fail("depth must be above 0", "or through=true")
            f.DepthType = "Dimension"
            f.Depth = dep
        dp = str(drill_point).strip().lower()
        if dp == "flat":
            f.DrillPoint = "Flat"
        else:
            f.DrillPoint = "Angled"
            f.DrillPointAngle = units.angle(dp)
        if cbore_diameter or csink_diameter:
            f.HoleCutType = "Counterbore" if cbore_diameter else "Countersink"
            f.HoleCutCustomValues = True
            cd = units.length(cbore_diameter or csink_diameter)
            if cd <= f.Diameter.Value:
                _fail("the %s diameter %s must be wider than the hole %s" % (
                    "counterbore" if cbore_diameter else "countersink", fl(cd), fl(f.Diameter.Value)),
                    "give a larger cbore_diameter/csink_diameter")
            f.HoleCutDiameter = cd
            if cbore_diameter:
                f.HoleCutDepth = units.length(cbore_depth)
            else:
                f.HoleCutCountersinkAngle = units.angle(csink_angle)
        hint = "the hole must start on the solid's face; sketch on a face (face=Pad:top) or check the centres"
        _built(f, "hole", hint)
        after, dv = _change(b, before, False, "hole", hint)
        _hide(sk)
        bore = f.Diameter.Value
    what = ("%s thread (%s tap drill)" % (tsize, fl(bore))) if tsize else "diameter %s" % fl(bore)
    cut = (", counterbore %s x %s" % (fl(f.HoleCutDiameter.Value), fl(f.HoleCutDepth.Value)) if cbore_diameter else
           ", countersink %s at %g deg" % (fl(f.HoleCutDiameter.Value), f.HoleCutCountersinkAngle.Value)
           if csink_diameter else "")
    return {"id": lbl, "summary": "Hole %s: %d x %s, %s%s: body %s volume %s (-%s)." % (
        lbl, len(centres), what, "through all" if through else "depth %s" % fl(f.Depth.Value), cut, b.Label,
        _vol(after), _vol(-dv)), "volume_mm3": round(after, 3), "count": len(centres), "sketch": sk.Label}


@tool("chamfer", "PartDesign chamfer of edges ('all', numbers '1,3', or face words 'top' = its edges): size=1mm, "
      "optional size2 or angle")
def chamfer(ref, size, edges="all", size2=None, angle=None, name=None):
    d = _doc()
    o = _obj(ref)
    b = _body_of(o)
    if b is None:
        _fail("%s is not a PartDesign body or feature" % o.Label, "use fillet for plain Part solids")
    base = _feature(o)
    sh = base.Shape
    idx = _edge_ids(sh, edges, base.Label)
    s = units.length(size)
    if s <= 0:
        _fail("size must be above 0", "e.g. size=1mm")
    if size2 is not None and angle is not None:
        _fail("give size2 or angle, not both", "size2 for two distances, angle for distance + angle")
    before = _vol_of(b)
    with _guard(d):
        f, lbl = _add(b, "PartDesign::Chamfer", name, "Chamfer")
        f.Base = (base, ["Edge%d" % i for i in idx])
        f.Size = s
        if size2 is not None:
            f.ChamferType = "Two distances"
            f.Size2 = units.length(size2)
        elif angle is not None:
            f.ChamferType = "Distance and Angle"
            f.Angle = units.angle(angle)
        hint = "size %s is likely too big for these edges; try a smaller size or fewer edges" % fl(s)
        _built(f, "chamfer", hint)
        after, dv = _change(b, before, False, "chamfer", hint)
    return {"id": lbl, "summary": "Chamfer %s on %s: %d edges x %s%s: volume %s (-%s)." % (
        lbl, base.Label, len(idx), fl(s), (" / " + fl(units.length(size2))) if size2 is not None else
        (" at %g deg" % units.angle(angle) if angle is not None else ""), _vol(after), _vol(-dv)),
        "volume_mm3": round(after, 3), "edges": len(idx)}


@tool("shell", "Hollow a PartDesign solid to a wall thickness, opening faces (open=top or 'Face3,Face5'); "
      "outward=true grows outside")
def shell(ref, thickness, open="top", outward=False, join="arc", name=None):
    d = _doc()
    o = _obj(ref)
    b = _body_of(o)
    if b is None:
        _fail("%s is not a PartDesign body or feature" % o.Label, "pad a sketch in a body first")
    base = _feature(o)
    faces = _face_ids(base.Shape, open, base.Label)
    t = units.length(thickness)
    if t <= 0:
        _fail("thickness must be above 0", "e.g. thickness=2mm")
    j = str(join).strip().lower()
    if j not in ("arc", "intersection"):
        _fail("join must be arc or intersection", "arc rounds outer corners, intersection keeps them sharp")
    before = _vol_of(b)
    with _guard(d):
        f, lbl = _add(b, "PartDesign::Thickness", name, "Shell")
        f.Base = (base, ["Face%d" % i for i in faces])
        f.Value = t
        f.Reversed = not _bool(outward, "outward")
        f.Join = "Arc" if j == "arc" else "Intersection"
        hint = "the wall %s may be too thick for the part, or the open faces leave nothing; try a thinner wall" % fl(t)
        sh = _built(f, "shell", hint)
        after = _vol_of(b)
        if not sh.Solids or after <= 0:
            _fail("shell left no solid", hint)
    bb = sh.BoundBox
    return {"id": lbl, "summary": "Shell %s of %s: wall %s, %d open face(s), %s: volume %s (was %s), outside %s x %s x %s." % (
        lbl, base.Label, fl(t), len(faces), "outward" if _bool(outward, "outward") else "inward", _vol(after),
        _vol(before), fl(bb.XLength), fl(bb.YLength), fl(bb.ZLength)), "volume_mm3": round(after, 3)}


@tool("draft", "Draft (taper) faces of a PartDesign solid by an angle about a neutral face: angle=3deg, "
      "faces=sides (default) or 'Face2,Face4', neutral=bottom")
def draft(ref, angle, faces="sides", neutral="bottom", outward=False, name=None):
    d = _doc()
    o = _obj(ref)
    b = _body_of(o)
    if b is None:
        _fail("%s is not a PartDesign body or feature" % o.Label, "pad a sketch in a body first")
    base = _feature(o)
    sh = base.Shape
    a = units.angle(angle)
    if not 0 < a < 89:
        _fail("draft angle must be between 0 and 89 deg", "e.g. angle=3deg")
    nf = _face_ids(sh, neutral, base.Label)
    if len(nf) != 1:
        _fail("neutral must be one face", "e.g. neutral=bottom or neutral=Face5")
    nrm = sh.Faces[nf[0] - 1].normalAt(0, 0)
    if str(faces).strip().lower() == "sides":
        ids = [i + 1 for i, f in enumerate(sh.Faces) if f.Surface.TypeId == "Part::GeomPlane"
               and abs(f.normalAt(0, 0).dot(nrm)) < 1e-6]
        if not ids:
            _fail("no flat side faces square to the neutral face", "list faces like faces='Face1,Face3'")
    else:
        ids = _face_ids(sh, faces, base.Label)
    before = _vol_of(b)
    with _guard(d):
        f, lbl = _add(b, "PartDesign::Draft", name, "Draft")
        f.Base = (base, ["Face%d" % i for i in ids])
        f.NeutralPlane = (base, ["Face%d" % nf[0]])
        f.Angle = a
        f.Reversed = _bool(outward, "outward")
        hint = "draft works on flat or cylindrical faces that meet the neutral face; try fewer faces or a smaller angle"
        _built(f, "draft", hint)
        after = _vol_of(b)
        if abs(after - before) < 1e-6:
            _fail("draft changed nothing", hint)
    return {"id": lbl, "summary": "Draft %s on %s: %d faces at %g deg about Face%d, %s: volume %s (was %s)." % (
        lbl, base.Label, len(ids), a, nf[0], "outward" if _bool(outward, "outward") else "inward", _vol(after),
        _vol(before)), "volume_mm3": round(after, 3), "faces": len(ids)}


@tool("pattern", "Pattern PartDesign features: kind=linear (direction, count, length or spacing), polar (axis, "
      "count, angle) or mirror (plane XY/XZ/YZ or a face)")
def pattern(features, kind="linear", count=2, direction="X", length=None, spacing=None, axis="Z",
            angle="360deg", plane="YZ", reversed=False, name=None):
    d = _doc()
    labels = _items(features)
    if not labels:
        _fail("give features to pattern", "e.g. features=Pocket or features='Pocket,Hole'")
    feats = [_obj(x) for x in labels]
    bs = {(_body_of(f).Name if _body_of(f) else None) for f in feats}
    if None in bs or len(bs) != 1:
        _fail("features must be PartDesign features of one body", "e.g. features=Pocket (not a sketch or body)")
    b = _body_of(feats[0])
    if any(f.TypeId in ("PartDesign::Body", "Sketcher::SketchObject") for f in feats):
        _fail("pattern features, not sketches or bodies", "give the pad/pocket/hole label")
    k = str(kind).strip().lower()
    if k not in ("linear", "polar", "mirror"):
        _fail("unknown kind %r" % kind, "kind=linear, polar or mirror")
    before = _vol_of(b)
    n0 = len(b.Shape.Solids) if not b.Shape.isNull() else 0
    with _guard(d):
        if k == "mirror":
            f, lbl = _add(b, "PartDesign::Mirrored", name, "Mirrored")
            f.Originals = feats
            f.MirrorPlane = _plane_ref(b, plane)
            how = "mirrored about %s" % plane
        else:
            n = int(count)
            if n < 2:
                _fail("count must be 2 or more", "count includes the original")
            if k == "linear":
                f, lbl = _add(b, "PartDesign::LinearPattern", name, "LinearPattern")
                f.Originals = feats
                f.Direction = _axis_ref(b, direction, _profile_sketch(feats[0]))
                if (length is None) == (spacing is None):
                    _fail("give length (first to last) or spacing (between copies)", "e.g. spacing=20mm count=4")
                L = units.length(length) if length is not None else units.length(spacing) * (n - 1)
                if L <= 0:
                    _fail("length/spacing must be above 0", "flip with reversed=true")
                f.Length = L
                f.Occurrences = n
                f.Reversed = _bool(reversed, "reversed")
                how = "%d along %s over %s" % (n, direction, fl(L))
            else:
                f, lbl = _add(b, "PartDesign::PolarPattern", name, "PolarPattern")
                f.Originals = feats
                f.Axis = _axis_ref(b, axis, _profile_sketch(feats[0]))
                a = units.angle(angle)
                if not 0 < a <= 360:
                    _fail("angle must be in (0, 360] deg", "360deg spaces copies evenly round the circle")
                f.Angle = a
                f.Occurrences = n
                f.Reversed = _bool(reversed, "reversed")
                how = "%d round %s over %g deg" % (n, axis, a)
        hint = "copies must land on the solid and not leave it in pieces; check direction/axis/plane and sizes"
        sh = _built(f, "%s pattern" % k, hint)
        if len(sh.Solids) > max(n0, 1):
            _fail("the pattern left the body in %d separate solids" % len(sh.Solids), hint)
        after = _vol_of(b)
    dv = after - before
    note = "" if abs(dv) > 1e-6 else " (no volume change: copies may overlap the original or miss the solid)"
    return {"id": lbl, "summary": "Pattern %s: %s %s: volume %s (%s%s)%s." % (
        lbl, ", ".join(x.Label for x in feats), how, _vol(after), "+" if dv >= 0 else "-", _vol(abs(dv)), note),
        "volume_mm3": round(after, 3)}


def _profile_sketch(f):
    p = getattr(f, "Profile", None)
    p = p[0] if isinstance(p, tuple) else p
    return p if getattr(p, "TypeId", "") == "Sketcher::SketchObject" else None


def _sketch_list(v):
    out = []
    for x in _items(v):
        sk, b = _sketch(x)
        out.append((sk, b))
    return out


@tool("loft", "PartDesign loft through 2+ closed sketches in order (sections='Base,Mid,Top'); ruled, closed; "
      "cut=true subtracts")
def loft(sections, ruled=False, closed=False, cut=False, name=None):
    d = _doc()
    sks = _sketch_list(sections)
    if len(sks) < 2:
        _fail("a loft needs at least 2 sections", "e.g. sections='Bottom,Top'")
    b = sks[0][1]
    if any(x[1] is not b for x in sks):
        _fail("all sections must be in one body", "make them with sketch body=%s" % b.Label)
    for sk, _ in sks:
        if not sk.Shape.Wires or not all(w.isClosed() for w in sk.Shape.Wires):
            _fail("section %s is not closed" % sk.Label, "loft sections are closed profiles")
    cut = _bool(cut, "cut")
    before = _vol_of(b)
    if cut and before <= 0:
        _fail("body %s has no solid to cut" % b.Label, "pad something first")
    kind = "SubtractiveLoft" if cut else "AdditiveLoft"
    with _guard(d):
        f, lbl = _add(b, "PartDesign::" + kind, name, "Loft")
        f.Profile = sks[0][0]
        f.Sections = [x[0] for x in sks[1:]]
        f.Ruled = _bool(ruled, "ruled")
        f.Closed = _bool(closed, "closed")
        hint = "sections need the same number of edges and must not lie in one plane; order them along the loft"
        _built(f, "loft", hint)
        after, dv = _change(b, before, not cut, "loft", hint)
        _hide(*[x[0] for x in sks])
    return {"id": lbl, "summary": "Loft %s through %s%s%s: body %s volume %s (%s%s)." % (
        lbl, " -> ".join(x[0].Label for x in sks), ", ruled" if f.Ruled else "", ", cut" if cut else "", b.Label,
        _vol(after), "+" if dv > 0 else "-", _vol(abs(dv))), "volume_mm3": round(after, 3)}


@tool("sweep", "PartDesign sweep of a closed profile sketch along a path sketch or edges (path=Path or "
      "'Path:Edge1,Edge2'); frenet; cut=true subtracts")
def sweep(profile, path, frenet=False, cut=False, name=None):
    d = _doc()
    sk, b = _sketch(profile)
    if not sk.Shape.Wires or not all(w.isClosed() for w in sk.Shape.Wires):
        _fail("profile %s is not closed" % sk.Label, "sweep a closed profile")
    ps = str(path).strip()
    if ":" in ps:
        lab, _, subs = ps.partition(":")
        po = _obj(lab.strip())
        n = len(po.Shape.Edges)
        subs = ["Edge%d" % i for i in _edge_ids(po.Shape, subs, po.Label)]
    else:
        po = _obj(ps)
        n = len(getattr(po, "Shape", Part.Shape()).Edges)
        subs = ["Edge%d" % i for i in range(1, n + 1)]
    if not n:
        _fail("path %s has no edges" % po.Label, "draw the path as a sketch (line/arc) first")
    if po is sk:
        _fail("the path cannot be the profile", "make the path in its own sketch on a crossing plane (e.g. XZ)")
    cut = _bool(cut, "cut")
    before = _vol_of(b)
    if cut and before <= 0:
        _fail("body %s has no solid to cut" % b.Label, "pad something first")
    kind = "SubtractivePipe" if cut else "AdditivePipe"
    with _guard(d):
        f, lbl = _add(b, "PartDesign::" + kind, name, "Sweep")
        f.Profile = sk
        f.Spine = (po, subs)
        if _bool(frenet, "frenet"):
            f.Mode = "Frenet"
        hint = "the path should start on the profile plane and the profile must not self-intersect along tight bends"
        _built(f, "sweep", hint)
        after, dv = _change(b, before, not cut, "sweep", hint)
        _hide(sk, po)
    plen = sum(po.Shape.Edges[int(s[4:]) - 1].Length for s in subs)
    return {"id": lbl, "summary": "Sweep %s of %s along %s (%s path)%s: body %s volume %s (%s%s)." % (
        lbl, sk.Label, po.Label, fl(plen), ", cut" if cut else "", b.Label, _vol(after), "+" if dv > 0 else "-",
        _vol(abs(dv))), "volume_mm3": round(after, 3)}


# ------------------------------------------------------------------ parameters

_ALIAS = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def _cell_text(v):
    s = str(v).strip()
    if s.startswith("="):
        return s
    try:
        return repr(float(s)) if re.match(r"^-?\d+(\.\d+)?$", s) else None
    except ValueError:
        return None


def _cell_value(v):
    s = str(v).strip()
    plain = _cell_text(s)
    if plain is not None:
        return plain
    try:
        return "%r mm" % units.length(s)
    except units.UnitError:
        pass
    try:
        return "%r deg" % units.angle(s)
    except units.UnitError:
        _fail("cannot read value %r" % v, "use a number, a length (40mm, 2in), an angle (30deg) or =expression")


def _show(q):
    if hasattr(q, "Value") and hasattr(q, "Unit"):
        u = str(q.Unit)
        if "Length" in u or u.startswith("Unit: mm ("):
            return fl(q.Value)
        if "Angle" in u:
            return "%g deg" % q.Value
        return q.UserString
    return "%g" % q if isinstance(q, float) else str(q)


@tool("params", "Parameters spreadsheet: set='length=40mm; holes=4', get='length' or all, bind='Pad.Length = "
      "Params.length * 2' (model follows cell changes)")
def params(set=None, get=None, bind=None, sheet="Params"):
    d = _doc()
    if not (set or get or bind):
        _fail("nothing to do", "give set=, get= and/or bind=")
    name = str(sheet).strip()
    hits = [o for o in d.getObjectsByLabel(name) if o.TypeId == "Spreadsheet::Sheet"]
    sh = hits[0] if hits else None
    done = []
    # no _guard: deleting a new spreadsheet before the undo crashes FreeCAD; the undo alone removes it
    if sh is None:
        if not set:
            _fail("no parameters sheet %r yet" % name, "create it with params set='length=40mm'")
        if not _ALIAS.match(name):
            _fail("sheet name %r must be a plain word" % name, "e.g. sheet=Params")
        sh = d.addObject("Spreadsheet::Sheet", name)
        _label(sh, name, name)
        sh.set("A1", "Parameter")
        sh.set("B1", "Value")
    for item in _items_semis(set):
        k, eq, v = item.partition("=")
        k = k.strip()
        if not eq or not k or not v.strip():
            _fail("cannot read %r" % item, "use name=value, e.g. set='length=40mm; count=4'")
        if not _ALIAS.match(k) or re.match(r"^[A-Za-z]{1,2}\d+$", k):
            _fail("parameter name %r is not allowed" % k, "use a word like length or hole_dia (not a cell like A1)")
        cell = sh.getCellFromAlias(k)
        if not cell:
            row = 2
            while sh.getContents("A%d" % row) or sh.getContents("B%d" % row):
                row += 1
            cell = "B%d" % row
            sh.set("A%d" % row, k)
            sh.set(cell, _cell_value(v))
            try:
                sh.setAlias(cell, k)
            except Exception:
                _fail("cannot use %r as a parameter name" % k, "pick another word")
        else:
            sh.set(cell, _cell_value(v))
        done.append(k)
    d.recompute()
    if any(x in str(sh.State) for x in ("Invalid", "Error")):
        _fail("a cell expression is wrong", "check =expressions only use existing parameter names")
    bound = []
    for item in _items_semis(bind):
        lhs, eq, expr = item.partition("=")
        if not eq or "." not in lhs:
            _fail("cannot read binding %r" % item, "use Object.Property = expression, e.g. Pad.Length = Params.L*2")
        olab, _, prop = lhs.strip().rpartition(".")
        o = _obj(olab.strip())
        prop = prop.strip()
        if prop not in o.PropertiesList:
            names = [c.Name for c in getattr(o, "Constraints", []) if c.Name]
            if prop in names:
                prop = "Constraints." + prop
            else:
                shown = [p for p in o.PropertiesList if p[0].isupper()][:25]
                _fail("%s has no property or named dimension %r" % (o.Label, prop),
                      "properties: %s%s" % (", ".join(shown), ("; dimensions: " + ", ".join(names)) if names else ""))
        try:
            o.setExpression(prop, expr.strip() or None)
        except Exception as e:
            _fail("cannot bind %s.%s: %s" % (o.Label, prop, e), "reference cells as %s.<name>" % sh.Label)
        bound.append((o, prop))
    d.recompute()
    for o, prop in bound:
        if any(x in o.State for x in ("Invalid", "Error")):
            try:
                why = o.getStatusString()
            except Exception:
                why = ""
            _fail("binding %s.%s broke the model%s" % (o.Label, prop, (": " + why) if why else ""),
                  "check units match (Params.w + 10 mm, not + 10) and the value is sensible")
    vals = {}
    want = None if get is None else _items(get)
    aliases = []
    row = 2
    while sh.getContents("A%d" % row) or sh.getContents("B%d" % row):
        if sh.getAlias("B%d" % row):
            aliases.append(sh.getAlias("B%d" % row))
        row += 1
    if want and want != ["all"]:
        miss = [w for w in want if w not in aliases]
        if miss:
            _fail("unknown parameter(s) %s" % ", ".join(miss), "parameters: %s" % (", ".join(aliases) or "none"))
        aliases = want
    if get is not None or set:
        for a in aliases:
            vals[a] = _show(sh.get(a))
    res_bound = {}
    for o, prop in bound:
        if prop.startswith("Constraints."):
            c = [c for c in o.Constraints if c.Name == prop[12:]][0]
            shown = "%g deg" % math.degrees(c.Value) if c.Type == "Angle" else fl(c.Value)
        else:
            shown = _show(o.getPropertyByName(prop))
        res_bound["%s.%s" % (o.Label, prop)] = shown
    parts = []
    if done:
        parts.append("set %s" % ", ".join("%s=%s" % (k, vals.get(k, "?")) for k in done))
    if res_bound:
        parts.append("bound %s" % ", ".join("%s now %s" % kv for kv in res_bound.items()))
    if get is not None:
        parts.append("values %s" % ", ".join("%s=%s" % kv for kv in vals.items()))
    return {"id": sh.Label, "summary": "Parameters %s: %s." % (sh.Label, "; ".join(parts) or "no change"),
            "values": vals, "bound": res_bound}


# ------------------------------------------------------------------ material, mass, clash

_DENS = {"kg/m3": 1.0, "kg/m^3": 1.0, "g/cm3": 1000.0, "g/cm^3": 1000.0, "g/cc": 1000.0, "g/ml": 1000.0,
         "t/m3": 1000.0, "kg/l": 1000.0, "lb/in3": 27679.9047, "lb/in^3": 27679.9047, "lb/ft3": 16.0184634,
         "lb/ft^3": 16.0184634}


def _density(v):
    s = str(v).strip().lower().replace(" ", "")
    m = re.match(r"^(\d+(?:\.\d*)?|\.\d+)(.*)$", s)
    u = m.group(2) if m else None
    if not m or (u and u not in _DENS):
        _fail("cannot read density %r" % v, "e.g. 7850kg/m3, 7.85g/cm3, 0.284lb/in3 (a bare number is kg/m3)")
    rho = float(m.group(1)) * _DENS.get(u or "kg/m3")
    if rho <= 0:
        _fail("density must be above 0", "e.g. 2700kg/m3")
    return rho


def _library():
    import Materials
    out = {}
    for m in Materials.MaterialManager().Materials.values():
        try:
            if m.hasPhysicalProperty("Density") and m.PhysicalProperties.get("Density"):
                out.setdefault(m.Name, m)
        except Exception:
            pass
    return out


def _norm_mat(s):
    return re.sub(r"[^a-z0-9]", "", s.lower().replace("aluminium", "aluminum"))


def _find_material(name):
    lib = _library()
    want = _norm_mat(name)
    exact = [n for n in lib if _norm_mat(n) == want]
    hits = exact or [n for n in lib if _norm_mat(n).startswith(want)] or [n for n in lib if want in _norm_mat(n)]
    if not hits:
        _fail("no material %r in the library" % name, "e.g. %s; or give density=7850kg/m3" % ", ".join(
            sorted(n for n in lib if any(w in n for w in ("Steel", "Alumin", "PLA", "ABS", "Brass", "Copper",
                                                           "Wood", "Titan")))[:18]))
    if len(hits) > 1 and not exact:
        g = [n for n in hits if n.lower().endswith("generic")]
        if len(g) == 1:
            hits = g
        else:
            _fail("material %r matches %d: %s" % (name, len(hits), ", ".join(sorted(hits)[:12])), "give the full name")
    m = lib[hits[0]]
    rho = FreeCAD.Units.Quantity(m.PhysicalProperties["Density"]).getValueAs("kg/m^3").Value
    return m, rho


def _solid_obj(ref):
    o = _obj(ref)
    sh = getattr(o, "Shape", None)
    if sh is None or sh.isNull() or not sh.Solids:
        _fail("%s is not a solid" % o.Label, "pick a body or solid part")
    return o, sh


@tool("material", "Assign a physical material to a solid/body from FreeCAD's library (name=Steel, "
      "Aluminum-6061-T6, PLA) or by density=7850kg/m3; used by mass_props")
def material(ref, name=None, density=None):
    o, sh = _solid_obj(ref)
    if bool(name) == (density is not None):
        _fail("give name= (library material) or density= (custom)", "e.g. name=Steel or density=1240kg/m3")
    if name:
        m, rho = _find_material(name)
        label = m.Name
    else:
        rho, label, m = _density(density), "custom", None
    if "AIDensity" not in o.PropertiesList:
        o.addProperty("App::PropertyFloat", "AIDensity", "AI", "Density in kg/m3 used by mass_props")
        o.addProperty("App::PropertyString", "AIMaterial", "AI", "Material name")
    o.AIDensity = rho
    o.AIMaterial = label
    if m is not None and "ShapeMaterial" in o.PropertiesList:
        try:
            o.ShapeMaterial = m
        except Exception:
            pass
    kg = sh.Volume * 1e-9 * rho
    return {"id": o.Label, "summary": "%s is %s (%g kg/m3): mass %s for volume %s." % (
        o.Label, label, round(rho, 2), _mass(kg), _vol(sh.Volume)), "density_kg_m3": round(rho, 3),
        "mass_kg": round(kg, 6)}


def _density_of(o):
    if getattr(o, "AIDensity", 0):
        return o.AIDensity, getattr(o, "AIMaterial", "custom")
    m = getattr(o, "ShapeMaterial", None)
    try:
        if m is not None and m.hasPhysicalProperty("Density") and m.Name not in ("Default", "None"):
            return FreeCAD.Units.Quantity(m.PhysicalProperties["Density"]).getValueAs("kg/m^3").Value, m.Name
    except Exception:
        pass
    return None, None


@tool("mass_props", "Mass, volume, surface area, centre of gravity and bounding box of solids (refs='Body,Bracket'); "
      "uses the assigned material or density=", mutates=False)
def mass_props(refs, density=None):
    labels = _items(refs)
    if not labels:
        _fail("give refs", "e.g. refs=Body")
    rows, tot_v, tot_m, mom, mass_ok = [], 0.0, 0.0, Vector(), True
    vol_mom = Vector()
    shapes = []
    for lab in labels:
        o, sh = _solid_obj(lab)
        rho, mname = (_density(density), "given") if density is not None else _density_of(o)
        v = sum(s.Volume for s in sh.Solids)
        c = Vector()
        for s in sh.Solids:
            c += s.CenterOfMass * s.Volume
        c = c * (1.0 / v)
        tot_v += v
        vol_mom += c * v
        shapes.append(sh)
        if rho is None:
            mass_ok = False
            rows.append({"id": o.Label, "volume_mm3": round(v, 3), "area_mm2": round(sh.Area, 3)})
        else:
            kg = v * 1e-9 * rho
            tot_m += kg
            mom += c * kg
            rows.append({"id": o.Label, "volume_mm3": round(v, 3), "area_mm2": round(sh.Area, 3),
                         "mass_kg": round(kg, 6), "material": mname})
    cog = (mom * (1.0 / tot_m)) if mass_ok and tot_m > 0 else vol_mom * (1.0 / tot_v)
    bb = shapes[0].BoundBox
    for s in shapes[1:]:
        bb.add(s.BoundBox)
    area = sum(s.Area for s in shapes)
    mtxt = ("mass %s, " % _mass(tot_m)) if mass_ok else "mass unknown (set material or pass density=), "
    res = {"id": labels[0], "summary": "%s: %svolume %s, area %s, centre of gravity %s, box %s x %s x %s." % (
        ", ".join(labels), mtxt, _vol(tot_v), _area(area), _pt(cog), fl(bb.XLength), fl(bb.YLength),
        fl(bb.ZLength)), "volume_mm3": round(tot_v, 3), "area_mm2": round(area, 3),
        "cog_mm": [round(cog.x, 4), round(cog.y, 4), round(cog.z, 4)],
        "bbox_mm": [round(x, 4) for x in (bb.XMin, bb.YMin, bb.ZMin, bb.XMax, bb.YMax, bb.ZMax)]}
    if mass_ok:
        res["mass_kg"] = round(tot_m, 6)
    if len(rows) > 1:
        res["parts"] = rows
    return res


_GROUPS = ("App::DocumentObjectGroup", "App::Part", "App::Origin")
# link properties through which a solid feature consumes its inputs (they are hidden parts of it, not objects)
_CONSUME = ("Base", "Tool", "Tools", "Shapes", "Additions", "Subtractions", "Profile", "Spine", "Sections",
            "BaseFeature", "Armatures", "Source", "Sources", "Links")
_NOT_PHYSICAL = ("Space", "Site", "Building", "BuildingPart", "Floor", "Zone", "SectionPlane", "Survey")
_STRUCT = ("wall", "opening", "slab", "frame", "stair")
CLASH_MAX_PAIRS = 2000   # hard cap on booleans per call, whatever max_pairs says


def _solid_shape(o):
    sh = getattr(o, "Shape", None)
    try:
        return sh if sh is not None and not sh.isNull() and sh.Solids else None
    except Exception:
        return None


def _consumed(o):
    for p in o.InList:
        if p.TypeId in _GROUPS or o in (getattr(p, "Group", None) or []) or _solid_shape(p) is None:
            continue
        for prop in _CONSUME:
            v = getattr(p, prop, None)
            if v is o or (isinstance(v, (list, tuple)) and any(x is o or (isinstance(x, tuple) and x and x[0] is o)
                                                                 for x in v)):
                return True
    return False


def _top_solids(d):
    out = []
    for o in d.Objects:
        if o.TypeId.startswith(("PartDesign::", "Sketcher::")) and o.TypeId != "PartDesign::Body":
            continue
        if _container(o) or _solid_shape(o) is None or _consumed(o):
            continue
        out.append(o)
    return out


def _container(o):
    """Groups and App::Parts carry their members' shape (FreeCAD 1.1); the members are what gets checked."""
    return o.TypeId in _GROUPS or (hasattr(o, "Group") and not o.TypeId.startswith("PartDesign::"))


def _members(o, depth=0):
    out = []
    for x in getattr(o, "Group", None) or []:
        if _container(x) and depth < 20:
            out += _members(x, depth + 1)
        elif not x.TypeId.startswith(("PartDesign::Feature", "Sketcher::")) and _solid_shape(x) is not None \
                and not _consumed(x):
            out.append(x)
    return out


def _kit_owner(o):
    """The furniture/fixture assembly (App::Part with AIKind) a part belongs to, else None."""
    p, seen = o, 0
    while seen < 20:
        try:
            p = p.getParentGeoFeatureGroup()
        except Exception:
            return None
        if p is None:
            return None
        if p.TypeId == "App::Part" and "AIKind" in p.PropertiesList:
            return p
        seen += 1
    return None


def _clash_kind(o, owner):
    if "AIFinish" in o.PropertiesList:
        return "slab"
    if getattr(o, "AIHardware", False):
        return "hardware"
    if owner is not None:
        return "rug" if getattr(owner, "AIKind", "") == "rug" else "furniture"
    try:
        import Draft
        t = Draft.getType(o)
    except Exception:
        t = ""
    if t in _NOT_PHYSICAL:
        return "space"
    if t in ("Wall", "CurtainWall"):
        return "wall"
    if t in ("Window", "Door"):
        return "opening"
    if t in ("Roof", "Covering", "Floor") or (t == "Structure" and str(getattr(o, "IfcType", "")) in (
            "Slab", "Footing", "Roof", "Ramp", "Plate", "Covering")):
        return "slab"
    if t in ("Structure", "Column", "Beam", "Panel", "Frame"):
        return "frame"
    if t in ("Stairs", "Railing"):
        return "stair"
    return "other"


def _expected(ka, kb):
    """Contacts that are part of a normal model: walls meeting slabs, a door in its wall, a sofa on the floor."""
    if ka in _STRUCT and kb in _STRUCT:
        return True
    if "rug" in (ka, kb):
        return True
    return "slab" in (ka, kb) and (ka in ("furniture", "hardware", "other") or kb in ("furniture", "hardware", "other"))


def _world(o, sh):
    try:
        gp = o.getGlobalPlacement() if hasattr(o, "getGlobalPlacement") else _chain(o)
        if hasattr(o, "Placement") and not gp.isSame(o.Placement, 1e-9):
            sh = sh.copy()
            sh.Placement = gp.multiply(o.Placement.inverse()).multiply(sh.Placement)
    except Exception:
        pass
    return sh


def _chain(o):
    """Global placement of an object without getGlobalPlacement (App::Link): its own times its parents'."""
    pl, p = FreeCAD.Placement(o.Placement), o
    for _ in range(20):
        p = p.getParentGeoFeatureGroup()
        if p is None:
            break
        pl = p.Placement.multiply(pl)
    return pl


def _clash_items(d, refs, hardware):
    """[(obj, owner, kind, world shape, bbox)] for refs ('all' or labels; an assembly or group expands to its solids)."""
    items = []
    if str(refs).strip().lower() == "all":
        for o in _top_solids(d):
            own = _kit_owner(o)
            items.append((o, own or o, _clash_kind(o, own)))
    else:
        for lab in _items(refs):
            r = _obj(lab)
            kids = _members(r) if _container(r) else None
            if kids is None:
                if _solid_shape(r) is None:
                    _fail("%s is not a solid" % r.Label, "pick a body, solid part or furniture assembly")
                own = _kit_owner(r)
                items.append((r, r, _clash_kind(r, own)))
            elif kids:
                for x in kids:
                    items.append((x, r, _clash_kind(x, _kit_owner(x))))
            else:
                _fail("%s is not a solid" % r.Label, "pick a body, solid part or furniture assembly")
    out = []
    for o, own, k in items:
        if k == "space" or (k == "hardware" and not hardware):
            continue
        sh = _world(o, _solid_shape(o))
        out.append((o, own, k, sh, sh.BoundBox))
    return out


_VOLU = {"mm3": 1.0, "cm3": 1e3, "ml": 1e3, "l": 1e6, "m3": 1e9, "in3": 16387.064, "ft3": 28316846.592}


def _volume_arg(v):
    s = str(v).strip().lower().replace(" ", "").replace("^", "")
    m = re.match(r"^(\d+(?:\.\d*)?|\.\d+)(mm3|cm3|ml|l|m3|in3|ft3)?$", s)
    if not m:
        _fail("cannot read min_volume %r" % v, "e.g. 500 (mm3), 2cm3, 0.5L, 1in3")
    return float(m.group(1)) * _VOLU[m.group(2) or "mm3"]


def _box_overlap(a, b):
    dx = min(a.XMax, b.XMax) - max(a.XMin, b.XMin)
    dy = min(a.YMax, b.YMax) - max(a.YMin, b.YMin)
    dz = min(a.ZMax, b.ZMax) - max(a.ZMin, b.ZMin)
    return dx * dy * dz if dx > 0 and dy > 0 and dz > 0 else 0.0


@tool("clash", "Interference check between solids (refs='A,B,C', furniture assemblies, or all): box test first, "
      "skips parts of one assembly and expected contacts (furniture on floors, doors in walls, walls on slabs), "
      "reports overlaps above min_volume within a time/pair budget", mutates=False)
def clash(refs="all", min_volume=None, contacts=False, hardware=False, max_pairs=1000, time_limit="20s"):
    import time
    d = FreeCAD.ActiveDocument
    if d is None:
        _fail("no active document", "open or create one first")
    t0 = time.time()
    with_contacts, with_hw = _bool(contacts, "contacts"), _bool(hardware, "hardware")
    try:
        cap = int(max_pairs)
        tl = float(str(time_limit).strip().lower().rstrip("s"))
    except ValueError:
        _fail("max_pairs must be a whole number and time_limit seconds", "e.g. max_pairs=1000 time_limit=20s")
    if cap < 1 or tl <= 0:
        _fail("max_pairs and time_limit must be above 0", "e.g. max_pairs=1000 time_limit=20s")
    cap = min(cap, CLASH_MAX_PAIRS)
    vmin = _volume_arg(min_volume) if min_volume not in (None, "") else None
    items = _clash_items(d, refs, with_hw)
    owners = {id(it[1]) for it in items}
    if len(items) < 2 or len(owners) < 2:
        seen = []
        for o in _top_solids(d):
            k = (_kit_owner(o) or o).Label
            if k not in seen and not getattr(o, "AIHardware", False):
                seen.append(k)
        _fail("need at least 2 solids to check", "solids and assemblies: %s" % (", ".join(seen[:30]) or "none"))
    n = len(items)
    # broad phase: sweep along x over the boxes, then keep pairs whose boxes really overlap
    order = sorted(range(n), key=lambda i: items[i][4].XMin)
    tol = 1e-6
    cand, same, expected, total, steps, stop = [], 0, 0, 0, 0, None
    for oi, i in enumerate(order):
        bi = items[i][4]
        if stop:
            break
        for j in order[oi + 1:]:
            steps += 1
            if steps % 5000 == 0 and time.time() - t0 > tl:
                stop = "time budget (time_limit=%gs) while pairing boxes" % tl
                break
            bj = items[j][4]
            if bj.XMin > bi.XMax + tol:
                break
            if not bi.intersect(bj):
                continue
            total += 1
            if items[i][1] is items[j][1]:
                same += 1
                continue
            if not with_contacts and _expected(items[i][2], items[j][2]):
                expected += 1
                continue
            cand.append((_box_overlap(bi, bj), i, j))
    vol = {}

    def V(i):
        if i not in vol:
            vol[i] = items[i][3].Volume
        return vol[i]

    def thr(i, j):
        return vmin if vmin is not None else max(1.0, 1e-3 * min(V(i), V(j)))
    # a common volume can never exceed the boxes' overlap: those pairs are cleared without a boolean
    cand = [c for c in cand if c[0] > thr(c[1], c[2])]
    cand.sort(key=lambda c: -c[0])
    hits, checked = {}, 0
    for bv, i, j in cand:
        if stop:
            break
        if checked >= cap:
            stop = "pair budget (max_pairs=%d)" % cap
            break
        if time.time() - t0 > tl:
            stop = "time budget (time_limit=%gs)" % tl
            break
        checked += 1
        try:
            v = items[i][3].common(items[j][3]).Volume
        except Exception:
            continue
        if v <= thr(i, j):
            continue
        a, b = (i, j) if items[i][1].Label <= items[j][1].Label else (j, i)
        key = (id(items[a][1]), id(items[b][1]))
        h = hits.setdefault(key, {"a": items[a][1].Label, "b": items[b][1].Label, "volume_mm3": 0.0, "parts": []})
        h["volume_mm3"] += v
        h["parts"].append((v, items[a][0].Label, items[b][0].Label))
    own_vol = {}
    for i, it in enumerate(items):
        if any(id(it[1]) in k for k in hits):
            own_vol[id(it[1])] = own_vol.get(id(it[1]), 0.0) + V(i)
    pairs = []
    for (ka, kb), h in hits.items():
        h["parts"].sort(reverse=True)
        top = h.pop("parts")[0]
        p = {"a": h["a"], "b": h["b"], "volume_mm3": round(h["volume_mm3"], 3),
             "pct_of_smaller": round(100 * h["volume_mm3"] / max(min(own_vol[ka], own_vol[kb]), 1e-9), 2)}
        if (top[1], top[2]) != (h["a"], h["b"]):
            p["worst"] = "%s x %s" % (top[1], top[2])
        pairs.append(p)
    pairs.sort(key=lambda p: -p["volume_mm3"])
    txt = "; ".join("%s x %s overlap %s (%g%%)" % (p["a"], p["b"], _vol(p["volume_mm3"]), p["pct_of_smaller"])
                    for p in pairs[:8])
    skipped = []
    if same:
        skipped.append("%d inside one assembly" % same)
    if expected:
        skipped.append("%d expected contacts (contacts=1 to include)" % expected)
    head = "Checked %d of %d candidate pairs among %d solids (%d box-overlapping pairs%s)" % (
        checked, len(cand), n, total, ("; skipped " + ", ".join(skipped)) if skipped else "")
    if stop:
        head += "; stopped at the %s, %d%s pairs NOT checked: narrow refs or raise the budget" % (
            stop, len(cand) - checked, "+" if "pairing" in stop else "")
    res = {"id": items[0][1].Label, "summary": "%s: %s." % (head, ("%d clash(es): %s" % (len(pairs), txt)) if pairs
                                                            else "no interference found" + (" in the pairs checked" if stop else "")),
           "clashes": pairs[:20], "count": len(pairs), "checked": checked, "candidates": len(cand),
           "complete": stop is None, "seconds": round(time.time() - t0, 2)}
    return res


# ------------------------------------------------------------------ surfaces

def _edge_refs(spec):
    out = []
    for s in _items(spec):
        if ":" in s:
            lab, _, sub = s.rpartition(":")
            o = _obj(lab.strip())
            for i in _edge_ids(o.Shape, sub, o.Label):
                out.append((o, "Edge%d" % i))
        else:
            o = _obj(s)
            sh = getattr(o, "Shape", None)
            if sh is None or sh.isNull() or not sh.Edges:
                _fail("%s has no edges" % o.Label, "pass lines, arcs, curves, sketches or wires")
            out += [(o, "Edge%d" % (i + 1)) for i in range(len(sh.Edges))]
    return out


@tool("surface", "Surface from curves: mode=fill (patch a closed boundary of edges or points), ruled (between 2 "
      "curves) or loft (through 2+ curves in order)")
def surface(mode="fill", edges=None, points=None, name=None):
    d = _doc()
    k = str(mode).strip().lower()
    if k not in ("fill", "ruled", "loft"):
        _fail("unknown mode %r" % mode, "mode=fill, ruled or loft")
    if bool(edges) == bool(points):
        _fail("give edges= or points=", "e.g. edges='L1,L2,L3,L4' or points='0,0,0; 10,0,0; 10,10,5; 0,10,0'")
    if points and k != "fill":
        _fail("points= only works with mode=fill", "for ruled/loft pass curve labels in edges=")
    import Surface  # noqa: F401
    with _guard(d):
        if points:
            from .bim import _points
            pts = _points(points)
            if len(pts) < 3:
                _fail("a boundary needs at least 3 points", "e.g. points='0,0,0; 10,0,0; 0,10,0'")
            poly = d.addObject("Part::Polygon", "Boundary")
            poly.Nodes = pts
            poly.Close = True
            d.recompute()
            refs = [(poly, "Edge%d" % (i + 1)) for i in range(len(poly.Shape.Edges))]
        else:
            refs = _edge_refs(edges)
        es = [o.Shape.Edges[int(s[4:]) - 1] for o, s in refs]
        if k == "fill":
            try:
                ok = Part.Wire(Part.__sortEdges__(es)).isClosed()
            except Exception:
                ok = False
            if not ok:
                _fail("the %d boundary edges do not form one closed loop" % len(es),
                      "list edges that meet end to end and close (e.g. 4 sides of a patch)")
            f = d.addObject("Surface::Filling", "Fill")
            f.BoundaryEdges = refs
            default = "Fill"
        elif k == "ruled":
            if len(refs) != 2:
                _fail("ruled needs exactly 2 curves, got %d edges" % len(refs), "e.g. edges='Line1,Line2'")
            f = d.addObject("Part::RuledSurface", "Ruled")
            f.Curve1 = (refs[0][0], [refs[0][1]])
            f.Curve2 = (refs[1][0], [refs[1][1]])
            default = "Ruled"
        else:
            if len(refs) < 2:
                _fail("loft needs 2 or more curves", "e.g. edges='Arc1,Arc2,Arc3' in order")
            f = d.addObject("Surface::Sections", "SurfaceLoft")
            f.NSections = refs
            default = "SurfaceLoft"
        lbl = _label(f, name, default)
        d.recompute()
        sh = f.Shape
        if "Invalid" in f.State or "Error" in f.State or sh.isNull() or not sh.Faces or not sh.isValid():
            _fail("the %s surface could not be built" % k,
                  "curves should not cross; for loft keep them in order and running the same way")
        _hide(*{o for o, _ in refs})
    return {"id": lbl, "summary": "Surface %s (%s) from %d edges: area %s." % (lbl, k, len(refs), _area(sh.Area)),
            "area_mm2": round(sh.Area, 3)}


DOCS = {
    "sketch": {
        "geometry": "items separated by ';' (points are x,y without spaces, sizes may carry units): line x,y x,y | "
                    "polyline x,y x,y ... [closed] | rect x,y w h [center] | circle cx,cy r | arc cx,cy r a1 a2 "
                    "(counter-clockwise, degrees) | slot x1,y1 x2,y2 r | point x,y; add 'construction' to make it "
                    "construction geometry. Numbered g1, g2 ... in order (a rect is 4 lines bottom, right, top, left; "
                    "a slot is line, arc, line, arc). rect/polyline/slot get their own coincident/H/V/tangent "
                    "constraints; touching line/arc ends are joined automatically",
        "constraints": "items separated by ';': horizontal g1 | vertical g2 | coincident g1.end g2.start | point_on "
                       "g1.start g5 | parallel g1 g3 | perpendicular g1 g2 | tangent g1 g5 | equal g1 g3 | distance g1 "
                       "40 (line length) | distance g1.start g2.end 25 | distance_x g1.start 10 | distance_y g1 20 | "
                       "radius g5 6 | diameter g5 12 | angle g1 30deg | symmetric g1.start g1.end y_axis | midpoint "
                       "origin g1 | fix g1.start. Refs: gN, gN.start/.end/.center, eN (projected edge from sketch_edit "
                       "action=external), origin, x_axis, y_axis. Add "
                       "'@name' to name a dimension so params can drive it (distance g1 40 @width)",
        "plane": "XY (default), XZ or YZ of the body, a face 'Pad:top' / 'Pad:Face6' (top/bottom/front/back/left/"
                 "right pick the outermost flat face), or a datum plane label (made with datum kind=plane). On XZ "
                 "sketch y is global Z; on YZ sketch x,y are global Y,Z",
        "offset": "shift the sketch along the plane normal, e.g. 30mm (default 0)",
        "body": "body label to put the sketch in (default: the current body, made if none)",
        "edit": "label of an existing sketch to add geometry/constraints to instead of making a new one",
        "full": "true fails unless the sketch ends fully constrained (0 degrees of freedom)",
        "name": "label for the new sketch",
        "example": "sketch plane=XY geometry='rect 0,0 40 20; circle 20,10 5' constraints='coincident g1.start "
                   "origin; distance g1 40 @width; distance g4 20; distance_x g5.center 20; distance_y g5.center 10; "
                   "radius g5 5' full=true name=Base",
    },
    "body": {
        "name": "label of a body to pick (made current) or to create; omit to create a new 'Body'",
        "example": "body name=Bracket",
    },
    "pad": {
        "sketch": "closed sketch to extrude (in a body)",
        "length": "extrusion length, e.g. 20mm (give one of length / up_to / through_all)",
        "up_to": "end on a face, e.g. Pad:top or Pad:Face6",
        "through_all": "true pads up to the last face of the existing solid",
        "symmetric": "true extrudes half the length to each side of the sketch",
        "reversed": "true extrudes the other way",
        "taper": "draft of the side walls, e.g. 5deg (negative narrows, positive widens)",
        "name": "label for the feature",
        "example": "pad sketch=Base length=10mm",
    },
    "pocket": {
        "sketch": "closed sketch to cut (usually on a face, e.g. made with plane=Pad:top)",
        "length": "cut depth, e.g. 5mm (give one of length / up_to / through_all)",
        "up_to": "cut down to a face, e.g. Pad:bottom",
        "through_all": "true cuts through the whole solid",
        "symmetric": "true cuts half the depth each side",
        "reversed": "true cuts the other way (use when nothing was removed)",
        "taper": "wall draft angle, e.g. 3deg",
        "name": "label for the feature",
        "example": "pocket sketch=Slot through_all=true",
    },
    "revolution": {
        "sketch": "closed profile sketch on one side of the axis",
        "axis": "V_Axis / H_Axis of the sketch, X/Y/Z of the body, g3 (a sketch line), Obj:Edge5 or a datum axis label",
        "angle": "sweep angle, default 360deg",
        "symmetric": "true spreads the angle half each side of the sketch",
        "reversed": "true turns the other way",
        "cut": "true removes material (groove) instead of adding",
        "name": "label for the feature",
        "example": "revolution sketch=Profile axis=V_Axis angle=360deg",
    },
    "hole": {
        "sketch": "sketch whose circles/points mark the hole centres (circle size is ignored)",
        "face": "instead of sketch: a face to drill into, e.g. Pad:top (needs at=)",
        "at": "hole centres on that face, 'x,y; x,y' in the face sketch's coordinates (on a top face = global x,y), "
              "or x,y,z global points",
        "diameter": "drill diameter, e.g. 6.6mm (not needed with thread)",
        "depth": "hole depth, e.g. 12mm (or through=true)",
        "through": "true drills through all",
        "thread": "ISO metric thread: M6 (coarse) or M8x1 (fine); the bore is the tap drill size, thread is cosmetic",
        "cbore_diameter": "counterbore diameter, e.g. 11mm (with cbore_depth)",
        "cbore_depth": "counterbore depth, e.g. 6.5mm",
        "csink_diameter": "countersink top diameter, e.g. 12mm",
        "csink_angle": "countersink included angle, default 90deg",
        "drill_point": "flat (default) or a tip angle like 118deg",
        "name": "label for the hole",
        "example": "hole face=Plate:top at='10,10; 50,10' diameter=6.6mm through=true cbore_diameter=11mm "
                   "cbore_depth=6.5mm",
    },
    "chamfer": {
        "ref": "PartDesign feature or body (its last feature) whose edges to bevel",
        "size": "chamfer distance, e.g. 1mm",
        "edges": "'all', edge numbers '1,3,5' (Edge1 = 1) or face words like top (all edges round the top face)",
        "size2": "second distance for an unequal chamfer, e.g. 2mm",
        "angle": "instead of size2: chamfer angle, e.g. 30deg",
        "name": "label for the feature",
        "example": "chamfer ref=Body edges=top size=1mm",
    },
    "shell": {
        "ref": "PartDesign feature or body to hollow",
        "thickness": "wall thickness, e.g. 2mm",
        "open": "faces to remove: top/bottom/front/back/left/right or 'Face3,Face5' (default top)",
        "outward": "true keeps the inside size and grows the wall outwards (default inward)",
        "join": "arc (rounded outer corners) or intersection (sharp)",
        "name": "label for the feature",
        "example": "shell ref=Body thickness=2mm open=top",
    },
    "draft": {
        "ref": "PartDesign feature or body",
        "angle": "draft angle, e.g. 3deg",
        "faces": "sides (default: every flat face square to the neutral face) or 'Face1,Face3' / face words",
        "neutral": "face that keeps its size, default bottom",
        "outward": "true widens away from the neutral face instead of narrowing",
        "name": "label for the feature",
        "example": "draft ref=Body angle=3deg neutral=bottom",
    },
    "pattern": {
        "features": "feature labels to copy, e.g. Pocket or 'Pocket,Hole'",
        "kind": "linear, polar or mirror",
        "count": "number of instances including the original (linear/polar), e.g. 4",
        "direction": "linear direction: X, Y, Z, H_Axis/V_Axis or g3 of the feature's sketch, Pad:Edge5 or a datum axis",
        "length": "linear: distance from first to last copy, e.g. 60mm",
        "spacing": "linear: distance between copies, e.g. 20mm (instead of length)",
        "axis": "polar axis: Z (default), X, Y, Obj:Edge3 or a datum axis label",
        "angle": "polar: total angle, default 360deg (copies spread evenly)",
        "plane": "mirror plane: YZ (default), XZ, XY or a face like Pad:Face2",
        "reversed": "true runs the linear/polar pattern the other way",
        "name": "label for the pattern",
        "example": "pattern kind=polar features=Hole count=6 axis=Z angle=360deg",
    },
    "loft": {
        "sections": "2+ closed sketches in order, e.g. 'Bottom,Middle,Top' (same body, different planes)",
        "ruled": "true makes straight (ruled) sides between sections",
        "closed": "true joins the last section back to the first",
        "cut": "true removes material (subtractive loft)",
        "name": "label for the feature",
        "example": "loft sections='Square,Small' ruled=true",
    },
    "sweep": {
        "profile": "closed profile sketch",
        "path": "path sketch/curve label (all its edges) or 'Path:Edge1,Edge2'",
        "frenet": "true keeps the profile twist-free along helices and 3D curves",
        "cut": "true removes material (subtractive sweep)",
        "name": "label for the feature",
        "example": "sweep profile=Circle path=Path",
    },
    "params": {
        "set": "'name=value; ...' adds or updates cells (value: number, length 40mm, angle 30deg, or =expression)",
        "get": "parameter names 'length,width' or all",
        "bind": "'Object.Property = expression; ...' e.g. 'Pad.Length = Params.length * 2' or a named sketch "
                "dimension 'Base.width = Params.width'; an empty expression removes the binding",
        "sheet": "spreadsheet label, default Params",
        "example": "params set='length=40mm; thick=8mm' bind='Pad.Length = Params.thick'",
    },
    "material": {
        "ref": "solid or body label",
        "name": "library material, e.g. Steel, Steel-Generic, Aluminum-6061-T6, PLA-Generic, ABS, Brass, HardWood",
        "density": "instead of name: a density, e.g. 7850kg/m3, 1.24g/cm3, 0.284lb/in3 (bare number = kg/m3)",
        "example": "material ref=Body name=Aluminum-6061-T6",
    },
    "mass_props": {
        "refs": "one or more solids/bodies, e.g. 'Body' or 'Body,Bracket'",
        "density": "override density for all, e.g. 7850kg/m3 (otherwise each part's material)",
        "example": "mass_props refs=Body",
    },
    "clash": {
        "refs": "solids to check against each other, 'A,B,C', or all (every top-level solid and body); a furniture "
                "assembly or group label counts as one piece made of its solids",
        "min_volume": "smallest overlap worth reporting, in mm3 (default: 1 mm3 or 0.1% of the smaller solid)",
        "contacts": "1 = also check expected contacts (walls/slabs/doors meeting, furniture on the floor, rugs)",
        "hardware": "1 = include screws, hinges and other fixings (skipped by default)",
        "max_pairs": "most boolean checks to run (default 1000, never more than 2000); the summary says how many were left",
        "time_limit": "seconds to spend before stopping with a partial result, e.g. 20s (default)",
        "example": "clash refs=all",
    },
    "surface": {
        "mode": "fill (patch inside a closed boundary), ruled (straight lines between 2 curves) or loft (smooth "
                "surface through 2+ curves in order)",
        "edges": "curve labels, or 'Obj:Edge1,Edge2' picks edges; a label alone takes all its edges",
        "points": "fill only: boundary corners 'x,y,z; x,y,z; ...' (closed automatically)",
        "name": "label for the surface",
        "example": "surface mode=fill points='0,0,0; 100,0,0; 100,100,20; 0,100,0'",
    },
}
