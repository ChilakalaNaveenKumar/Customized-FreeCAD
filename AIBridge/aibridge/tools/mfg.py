"""Manufacturing and engineering: assemblies with joints, ISO fasteners, gears, sheet metal, engineering drawings,
FEM stress analysis, CAM toolpaths, 3D-print export, meshes and point clouds, steel frames, rebar, pipes, cable
runs, laser-cut boxes and woodworking cut lists."""
import csv
import datetime
import json
import math
import os
import re
import shutil
import tempfile
import zlib

import FreeCAD
import Part
from FreeCAD import Vector

from .. import units
from ..registry import ToolFailed, doc as _doc, obj as _obj, tool
from .bim import _label, _points

fl = units.fmt_len
MOD = os.path.join(FreeCAD.getUserAppDataDir(), "Mod")


def _fail(msg, hint=None):
    raise ToolFailed(msg, hint)


def _len(v, what, positive=True):
    try:
        x = units.length(v)
    except units.UnitError as e:
        _fail("%s: %s" % (what, e), e.hint)
    if positive and x <= 0:
        _fail("%s must be above 0, got %r" % (what, v), "give a size like '20mm' or '1.5m'")
    return x


def _num(v, what, lo=None, hi=None, integer=False):
    try:
        x = float(str(v).strip().rstrip("%"))
    except (TypeError, ValueError):
        _fail("%s must be a number, got %r" % (what, v), "e.g. %s=%s" % (what, lo if lo is not None else 1))
    if integer:
        x = int(round(x))
    if (lo is not None and x < lo) or (hi is not None and x > hi):
        _fail("%s=%g is out of range" % (what, x), "use %s to %s" % (lo, hi))
    return x


def _hide(*objs):
    for o in objs:
        vo = getattr(o, "ViewObject", None)
        if vo is not None:
            vo.Visibility = False


def _color(o, rgb):
    vo = getattr(o, "ViewObject", None)
    if vo is not None and hasattr(vo, "ShapeColor"):
        vo.ShapeColor = rgb


def _solid(ref, what="part"):
    o = _obj(ref)
    sh = getattr(o, "Shape", None)
    if sh is None or sh.isNull() or not sh.Solids:
        _fail("%s %r has no solid" % (what, o.Label), "give a solid part (box, pad, extrusion, boolean result)")
    return o


def _feature(d, label, shape, default):
    o = d.addObject("Part::Feature", "Part")
    o.Shape = shape
    _label(o, label, default)
    return o


def _group(d, name, default, members=()):
    g = d.addObject("App::DocumentObjectGroup", "Group")
    _label(g, name, default)
    for m in members:
        g.addObject(m)
    return g


def _out(path, default_name, ext):
    """Output file path: the given one (extension added), else next to the saved model, else a temp folder."""
    if path:
        p = os.path.expanduser(str(path))
        if not p.lower().endswith(ext):
            p += ext
    else:
        d = FreeCAD.ActiveDocument
        folder = os.path.dirname(d.FileName) if d is not None and d.FileName else os.path.join(
            tempfile.gettempdir(), "aibridge_out")
        p = os.path.join(folder, re.sub(r"[^\w.-]+", "_", default_name) + ext)
    os.makedirs(os.path.dirname(os.path.abspath(p)) or ".", exist_ok=True)
    return p


def _bin(name):
    """A solver binary: on PATH, else the one bundled next to freecadcmd."""
    p = shutil.which(name)
    if p:
        return p
    for folder in (os.path.join(FreeCAD.getHomePath(), "bin"), os.path.dirname(os.path.realpath(
            getattr(__import__("sys"), "executable", "") or "."))):
        c = os.path.join(folder, name)
        if os.path.isfile(c) and os.access(c, os.X_OK):
            return c
    return None


_DIRS = {"top": Vector(0, 0, 1), "bottom": Vector(0, 0, -1), "right": Vector(1, 0, 0), "left": Vector(-1, 0, 0),
         "back": Vector(0, 1, 0), "front": Vector(0, -1, 0), "+z": Vector(0, 0, 1), "-z": Vector(0, 0, -1),
         "+x": Vector(1, 0, 0), "-x": Vector(-1, 0, 0), "+y": Vector(0, 1, 0), "-y": Vector(0, -1, 0),
         "z": Vector(0, 0, 1), "x": Vector(1, 0, 0), "y": Vector(0, 1, 0), "up": Vector(0, 0, 1),
         "down": Vector(0, 0, -1)}
_FACE_HINT = "use FaceN (e.g. Face6) or a side: top, bottom, left, right, front, back (comma-separate several)"


def _direction(v, what="direction"):
    if isinstance(v, Vector):
        return Vector(v).normalize()
    s = str(v).strip().lower()
    if s in _DIRS:
        return Vector(_DIRS[s])
    try:
        p = Vector(*[float(x) for x in s.split(",")])
    except (TypeError, ValueError):
        p = None
    if p is None or p.Length < 1e-9:
        _fail("%s %r is not a direction" % (what, v), "use x, -z, down, up or a vector like '0,0,-1'")
    return p.normalize()


def _side_faces(sh, key):
    n = _DIRS[key]
    cands = []
    for i, f in enumerate(sh.Faces):
        try:
            if f.Surface.__class__.__name__ != "Plane":
                continue
            u0, u1, v0, v1 = f.ParameterRange
            nf = f.normalAt((u0 + u1) / 2, (v0 + v1) / 2)
        except Exception:
            continue
        if nf.dot(n) > 0.999:
            cands.append((f.CenterOfMass.dot(n), i))
    if not cands:
        return []
    top = max(c[0] for c in cands)
    return ["Face%d" % (i + 1) for c, i in cands if c > top - 1e-3]


def _faces(o, spec, what):
    """'Face3,Face5' or side words -> list of face names on o."""
    out = []
    n = len(o.Shape.Faces)
    for tok in [t.strip() for t in str(spec or "").split(",") if t.strip()]:
        low = tok.lower()
        m = re.match(r"^face(\d+)$", low)
        if m:
            if not 1 <= int(m.group(1)) <= n:
                _fail("%s: %s has only %d faces" % (what, o.Label, n), _FACE_HINT)
            out.append("Face%s" % m.group(1))
        elif low in _DIRS and low not in ("x", "y", "z", "up", "down"):
            got = _side_faces(o.Shape, low)
            if not got:
                _fail("%s: no flat face of %s points %s" % (what, o.Label, low), _FACE_HINT)
            out += got
        else:
            _fail("%s: cannot read face %r" % (what, tok), _FACE_HINT)
    if not out:
        _fail("%s: no faces given" % what, _FACE_HINT)
    return list(dict.fromkeys(out))


def _circles(sh):
    return [(i, e) for i, e in enumerate(sh.Edges) if e.Curve.__class__.__name__ == "Circle"]


# ---------------------------------------------------------------------------------------------------- assembly
_JOINTS = {"fixed": 0, "revolute": 1, "cylindrical": 2, "slider": 3, "ball": 4, "distance": 5}


def _assembly(ref):
    d = _doc()
    if ref:
        a = _obj(ref)
        if a.TypeId != "Assembly::AssemblyObject":
            _fail("%s is a %s, not an assembly" % (a.Label, a.TypeId), "create one: assembly_joint action=create")
        return a
    asms = [o for o in d.Objects if o.TypeId == "Assembly::AssemblyObject"]
    if len(asms) != 1:
        _fail("%s assemblies in the model" % ("no" if not asms else len(asms)),
              "create one with assembly_joint action=create parts=A,B" if not asms else
              "name it: assembly=%s" % " or ".join(a.Label for a in asms))
    return asms[0]


def _element(o, spec, what):
    """FaceN/EdgeN/VertexN, a side word (top...), or circle / circle:top / circle:bottom (a round edge)."""
    s = str(spec or "").strip()
    low = s.lower()
    m = re.match(r"^(face|edge|vertex)(\d+)$", low)
    if m:
        kind = m.group(1).capitalize()
        n = len(getattr(o.Shape, kind + ("es" if kind == "Vertex" else "s")))
        if not 1 <= int(m.group(2)) <= n:
            _fail("%s: %s has %d %ss" % (what, o.Label, n, m.group(1)), "pick one that exists")
        return kind + m.group(2)
    if low.startswith("circle") or low in ("hole", "axis"):
        cs = _circles(o.Shape)
        if not cs:
            _fail("%s: %s has no round edge" % (what, o.Label), "use a face side like top, or EdgeN")
        hi = low.endswith(":top")
        i, _e = (max if hi else min)(cs, key=lambda c: (round(c[1].Curve.Center.z, 6), -c[1].Curve.Radius))
        return "Edge%d" % (i + 1)
    if low in _DIRS and low not in ("x", "y", "z", "up", "down"):
        f = _side_faces(o.Shape, low)
        if not f:
            _fail("%s: no flat face of %s points %s" % (what, o.Label, low), _FACE_HINT)
        return f[0]
    _fail("%s: cannot read %r" % (what, spec), "use top/bottom/left/right/front/back, circle, circle:top, FaceN, "
                                                 "EdgeN or VertexN")


def _plc_snap(objs):
    return {o.Name: FreeCAD.Placement(o.Placement) for o in objs}


def _moved(objs, before):
    out = []
    for o in objs:
        b = before.get(o.Name)
        if b is None:
            continue
        dv = (o.Placement.Base - b.Base).Length
        da = math.degrees((o.Placement.Rotation.multiply(b.Rotation.inverted())).Angle)
        if dv > 1e-4 or da > 1e-3:
            p = o.Placement.Base
            out.append({"part": o.Label, "moved": round(dv, 3), "turned_deg": round(da, 2),
                        "to": "(%s, %s, %s)" % (fl(p.x), fl(p.y), fl(p.z))})
    return out


DOCS = {}

DOCS["assembly_joint"] = {
    "action": "create (new assembly from parts, first part grounded), joint (add a joint; part2 moves to meet "
              "part1), solve (re-solve, report what moved)",
    "assembly": "assembly label (default: the only assembly in the model)",
    "parts": "create: comma-separated part labels; the first is fixed to the ground",
    "joint": "fixed, revolute (hinge about a round edge or face normal), cylindrical, slider, ball, distance",
    "part1": "the part that stays (usually already placed)",
    "at1": "where on part1: top, bottom, left, right, front, back (a flat face), circle (lowest round edge), "
           "circle:top (highest round edge), or FaceN / EdgeN / VertexN",
    "part2": "the part that moves to part1",
    "at2": "where on part2 (same words as at1); part2's spot is put onto part1's spot",
    "distance": "distance joint: the gap between the two spots; slider/cylindrical: start offset (units ok)",
    "name": "joint label (default Joint, Joint001...)",
    "example": "assembly_joint action=create parts=Base,Pin ; assembly_joint joint=revolute part1=Base at1=top "
               "part2=Pin at2=circle",
}


@tool("assembly_joint", "Assembly (FreeCAD 1.1 Assembly): action=create parts=A,B (grounds A), action=joint "
      "joint=fixed|revolute|cylindrical|slider|ball|distance part1/at1 part2/at2 (part2 moves), action=solve; "
      "reports what moved")
def assembly_joint(action="joint", assembly=None, parts=None, joint="fixed", part1=None, at1=None, part2=None,
                   at2=None, distance=None, name=None):
    import JointObject
    d = _doc()
    act = str(action).strip().lower()
    if act not in ("create", "joint", "solve"):
        _fail("unknown action %r" % action, "use create, joint or solve")
    if act == "create":
        labels = [p.strip() for p in str(parts or "").split(",") if p.strip()]
        if not labels:
            _fail("no parts given", "parts=Base,Arm (the first one is grounded)")
        objs = [_solid(p) for p in labels]
        if len(set(o.Name for o in objs)) != len(objs):
            _fail("a part is listed twice", "list each part once")
        for o in objs:
            par = o.getParentGeoFeatureGroup()
            if par is not None and par.TypeId == "Assembly::AssemblyObject":
                _fail("%s is already in assembly %s" % (o.Label, par.Label), "add joints there instead")
        a = d.addObject("Assembly::AssemblyObject", "Assembly")
        a.Type = "Assembly"
        _label(a, assembly, "Assembly")
        jg = a.newObject("Assembly::JointGroup", "Joints")
        for o in objs:
            for g in o.InList:
                if g.TypeId == "App::DocumentObjectGroup" and o in g.Group:
                    g.removeObject(o)
            a.addObject(o)
        g = jg.newObject("App::FeaturePython", "GroundedJoint")
        JointObject.GroundedJoint(g, objs[0])
        g.Label = "Ground " + objs[0].Label
        return {"id": a.Label, "parts": [o.Label for o in objs],
                "summary": "assembly %s with %d parts; %s is fixed to the ground - add joints with "
                           "assembly_joint joint=... part1=%s part2=..." % (a.Label, len(objs), objs[0].Label,
                                                                            objs[0].Label)}
    a = _assembly(assembly)
    members = [o for o in a.Group if hasattr(o, "Shape") and o.TypeId != "Assembly::JointGroup"]
    before = _plc_snap(members)
    if act == "solve":
        rc = a.solve()
        d.recompute()
        mv = _moved(members, before)
        if rc != 0:
            _fail("the assembly did not solve (code %s)" % rc, "a joint contradicts another; delete the last joint "
                                                                "or loosen it (fixed -> revolute)")
        return {"id": a.Label, "moved": mv, "summary": "solved %s: %s" % (
            a.Label, "; ".join("%s moved %s" % (m["part"], fl(m["moved"])) for m in mv) or "nothing had to move")}
    jt = str(joint).strip().lower()
    if jt not in _JOINTS:
        _fail("unknown joint %r" % joint, "use: " + ", ".join(_JOINTS))
    if not part1 or not part2:
        _fail("a joint needs part1 and part2", "e.g. part1=Base at1=top part2=Pin at2=circle")
    o1, o2 = _solid(part1), _solid(part2)
    if o1 is o2:
        _fail("part1 and part2 are the same part", "join two different parts")
    for o in (o1, o2):
        if o not in members:
            _fail("%s is not in assembly %s" % (o.Label, a.Label), "parts in it: " + ", ".join(m.Label for m in members))
    e1, e2 = _element(o1, at1 or "top", "at1"), _element(o2, at2 or "bottom", "at2")
    jg = [o for o in a.Group if o.TypeId == "Assembly::JointGroup"]
    jg = jg[0] if jg else a.newObject("Assembly::JointGroup", "Joints")
    j = jg.newObject("App::FeaturePython", "Joint")
    JointObject.Joint(j, _JOINTS[jt])
    _label(j, name, "%s %s-%s" % (jt.capitalize(), o1.Label, o2.Label))
    if distance is not None:
        dist = _len(distance, "distance", positive=False)
        if jt == "distance":
            j.Distance = dist
        else:
            j.Offset2 = FreeCAD.Placement(Vector(0, 0, dist), FreeCAD.Rotation())
    j.Proxy.setJointConnectors(j, [[o1, [e1, e1]], [o2, [e2, e2]]])
    rc = a.solve()
    d.recompute()
    if rc != 0:
        _fail("joint %s could not be solved (code %s)" % (j.Label, rc),
              "the spots may contradict other joints; try other faces/edges or a looser joint")
    mv = _moved(members, before)
    return {"id": j.Label, "assembly": a.Label, "refs": ["%s.%s" % (o1.Label, e1), "%s.%s" % (o2.Label, e2)],
            "moved": mv, "summary": "%s joint %s: %s.%s to %s.%s; %s" % (
                jt, j.Label, o2.Label, e2, o1.Label, e1, "; ".join(
                    "%s moved %s to %s" % (m["part"], fl(m["moved"]), m["to"]) + (
                        ", turned %.1f deg" % m["turned_deg"] if m["turned_deg"] > 0.01 else "") for m in mv)
                or "already in place, nothing moved")}


# ---------------------------------------------------------------------------------------------------- fasteners
_FAST = {"screw": "ISO4762", "socket": "ISO4762", "bolt": "ISO4017", "hex": "ISO4017", "countersunk": "ISO10642",
         "button": "ISO7380-1", "nut": "ISO4032", "nyloc": "ISO7040", "washer": "ISO7089", "setscrew": "ISO4026"}
_ISO_M = [1.6, 2, 2.5, 3, 4, 5, 6, 8, 10, 12, 16, 20, 24, 30, 36]

DOCS["fastener"] = {
    "kind": "screw (ISO 4762 socket cap), bolt (ISO 4017 hex), countersunk (ISO 10642), button (ISO 7380), "
            "setscrew, nut (ISO 4032), nyloc (ISO 7040), washer (ISO 7089)",
    "standard": "any Fasteners add-on type instead of kind, e.g. DIN912, ISO4014, DIN934, ISO7090",
    "size": "thread size M1.6 ... M36 (e.g. M6); auto = picked from the hole it goes into",
    "length": "screw/bolt length (units ok; snapped to the nearest standard length, e.g. 20mm)",
    "at": "point for a free fastener 'x,y,z' (head on top, shank down -z unless direction is given)",
    "direction": "free fastener only: which way the shank points (down, up, x, -y, '0,0,-1')",
    "into": "part label: one fastener in every round hole of that part that fits the size; Part:EdgeN = one hole",
    "name": "label (several get -1, -2 ...)",
    "example": "fastener kind=screw size=M6 length=20mm into=Plate ; fastener kind=nut size=M8 at=0,0,10mm",
}


def _fs_obj(d, std, size, length):
    import FastenersCmd
    o = d.addObject("Part::FeaturePython", "Fastener")
    FastenersCmd.FSScrewObject(o, std, None)
    diams = list(o.getEnumerationsOfProperty("Diameter"))
    if size not in diams:
        d.removeObject(o.Name)
        _fail("%s has no size %s" % (std, size), "sizes: " + ", ".join(x for x in diams if x not in ("Auto", "Custom")))
    o.Diameter = size
    d.recompute()
    if length is not None and "Length" in o.PropertiesList:
        opts = [x for x in o.getEnumerationsOfProperty("Length") if x != "Custom"]
        best = min(opts, key=lambda x: abs(float(x) - length)) if opts else None
        if best is not None and abs(float(best) - length) < 0.51:
            o.Length = best
        elif "Custom" in o.getEnumerationsOfProperty("Length") and "LengthCustom" in o.PropertiesList:
            o.Length = "Custom"
            o.LengthCustom = length
        elif best is not None:
            o.Length = best
    return o


def _rot_to(src, dst):
    return FreeCAD.Rotation(src, dst)


@tool("fastener", "Real ISO fastener (Fasteners add-on): kind=screw|bolt|countersunk|button|setscrew|nut|nyloc|washer "
      "size=M6 length=20mm, at a point (at=x,y,z) or into=<part> (every hole that fits) or into=<part>:EdgeN")
def fastener(kind="screw", size="M6", length=None, at=None, into=None, direction="down", standard=None, name=None):
    try:
        import FastenersCmd
    except Exception as e:
        _fail("the Fasteners add-on does not load (%s)" % e, "install 'Fasteners' from the Addon Manager")
    d = _doc()
    std = str(standard).strip() if standard else _FAST.get(str(kind).strip().lower())
    if not std:
        _fail("unknown kind %r" % kind, "kinds: " + ", ".join(_FAST) + "; or standard=DIN912 ...")
    if std not in FastenersCmd.FSScrewCommandTable:
        near = [t for t in FastenersCmd.FSScrewCommandTable if t[:3] == std[:3].upper()][:15]
        _fail("unknown standard %r" % std, "e.g. " + ", ".join(near or list(FastenersCmd.FSScrewCommandTable)[:15]))
    sz = str(size).strip().upper()
    if sz != "AUTO" and not sz.startswith("M"):
        sz = "M" + sz
    L = _len(length, "length") if length is not None else None
    targets = []                                   # (position, shank direction, hole diameter)
    if into:
        ref, _, sub = str(into).partition(":")
        host = _solid(ref, "into")
        sh = host.Shape
        cs = _circles(sh)
        if sub:
            m = re.match(r"^edge(\d+)$", sub.strip().lower())
            if not m or not any(i + 1 == int(m.group(1)) for i, _e in cs):
                _fail("%s is not a round edge of %s" % (sub, host.Label), "round edges: " + ", ".join(
                    "Edge%d (d=%s)" % (i + 1, fl(2 * e.Curve.Radius)) for i, e in cs[:12]))
            cs = [c for c in cs if c[0] + 1 == int(m.group(1))]
        seen = {}
        for i, e in cs:
            c, ax, r = e.Curve.Center, Vector(e.Curve.Axis).normalize(), e.Curve.Radius
            if e.Length < 2 * math.pi * r * 0.99:
                continue
            probe = [c + ax * 0.2, c - ax * 0.2]
            ins = [sh.isInside(p, 1e-6, True) for p in probe]
            ring = [sh.isInside(c + _perp(ax) * (r * 1.3) + s, 1e-6, True) for s in (ax * 0.2, ax * -0.2)]
            if any(ins):
                continue                           # a boss/pin end, not a hole mouth
            if ring[0] == ring[1]:
                continue                           # material on both or neither side: not a mouth
            inward = ax if ring[0] else -ax
            axis_key = tuple(round(v, 1) for v in (c - inward * c.dot(inward)))
            prev = seen.get(axis_key)
            if prev is None or c.dot(-inward) > prev[0].dot(-inward):
                seen[axis_key] = (c, inward, 2 * r)
        targets = list(seen.values())
        if sz == "AUTO":
            if not targets:
                _fail("no round holes in %s" % host.Label, "drill holes first or give at=x,y,z")
            dia = targets[0][2]
            sz = "M%g" % max([m for m in _ISO_M if m <= dia * 0.96] or [_ISO_M[0]])
        nom = float(sz[1:].strip("()"))
        fit = [t for t in targets if nom <= t[2] <= nom * 1.35 + 0.6]
        if not fit:
            _fail("no hole in %s fits %s" % (host.Label, sz), "holes there: %s; pick a size that fits (clearance "
                  "hole about 1.1 x M)" % (", ".join(sorted(set(fl(t[2]) for t in targets))) or "none"))
        targets = fit[:50]
    else:
        if sz == "AUTO":
            _fail("size=auto needs into=<part with holes>", "give size=M6 for a free fastener")
        p = units.point(at) if at is not None else Vector()
        targets = [(p, _direction(direction), None)]
    made = []
    for k, (p, shank, _dia) in enumerate(targets):
        o = _fs_obj(d, std, sz, L)
        o.Placement = FreeCAD.Placement(p, _rot_to(Vector(0, 0, -1), shank))
        made.append(o)
    d.recompute()
    if name:  # the add-on names parts itself (M6x20-Screw); a given name replaces that
        for k, o in enumerate(made):
            _label(o, name + ("-%d" % (k + 1) if len(made) > 1 else ""), name)
    o = made[0]
    ln = ""
    if "Length" in o.PropertiesList:
        ln = " x %s" % fl(o.LengthCustom.Value if str(o.Length) == "Custom" else float(str(o.Length).split()[0]))
    where = ("into %d hole%s of %s" % (len(made), "s" if len(made) > 1 else "", str(into).split(":")[0])
             if into else "at (%s, %s, %s)" % (fl(targets[0][0].x), fl(targets[0][0].y), fl(targets[0][0].z)))
    return {"id": o.Label, "count": len(made), "labels": [m.Label for m in made][:20], "standard": std, "size": sz,
            "summary": "%d x %s %s%s %s" % (len(made), std, sz, ln, where)}


def _perp(ax):
    t = Vector(1, 0, 0) if abs(ax.x) < 0.9 else Vector(0, 1, 0)
    return ax.cross(t).normalize()


# ---------------------------------------------------------------------------------------------------- gears
_GEARS = ("spur", "helical", "bevel", "rack")

DOCS["gear"] = {
    "type": "spur, helical (helix angle), bevel (pitch cone, 90 deg shafts by default), rack (straight toothed bar)",
    "module": "tooth size m in mm (pitch diameter = m x teeth); common: 0.5, 1, 1.5, 2, 3",
    "teeth": "number of teeth (rack: teeth along the bar), at least 6",
    "width": "face width / gear thickness (units ok)",
    "helix": "helical only: helix angle, e.g. 20deg (mate gears get the opposite hand)",
    "bore": "optional shaft hole diameter (units ok)",
    "pitch_angle": "bevel only: cone half angle (default 45deg = 1:1 mitre pair)",
    "at": "centre of the gear face 'x,y,z' (default origin); the axis is +z",
    "name": "label",
    "example": "gear type=spur module=2 teeth=24 width=10mm bore=8mm",
}
DOCS["gear_pair"] = {
    "type": "spur or helical (parallel shafts)",
    "module": "tooth size in mm, same for both gears",
    "teeth1": "teeth of the first (driving) gear",
    "teeth2": "teeth of the second gear; ratio = teeth2/teeth1",
    "width": "face width (units ok)",
    "helix": "helical: helix angle; gear 2 gets the opposite hand",
    "at": "centre of gear 1 'x,y,z'; gear 2 goes along +x at the centre distance, turned so the teeth mesh",
    "bore": "optional shaft hole diameter for both",
    "name": "label prefix (default Gear)",
    "example": "gear_pair module=2 teeth1=20 teeth2=40 width=12mm",
}


def _gear_obj(d, typ, m, z, w, helix=0.0, bore=None, pitch_angle=45.0):
    from freecad.gears.involutegear import InvoluteGear
    from freecad.gears.bevelgear import BevelGear
    from freecad.gears.involutegearrack import InvoluteGearRack
    o = d.addObject("Part::FeaturePython", "Gear")
    if typ in ("spur", "helical"):
        InvoluteGear(o)
        o.helix_angle = helix
    elif typ == "bevel":
        BevelGear(o)
        o.pitch_angle = pitch_angle
    else:
        InvoluteGearRack(o)
    o.module = m
    o.num_teeth = z
    o.height = w
    if bore and "axle_hole" in o.PropertiesList:
        o.axle_hole = True
        o.axle_holesize = bore
    return o


def _gear_args(typ, module, teeth, width, helix):
    t = str(typ).strip().lower()
    if t not in _GEARS:
        _fail("unknown gear type %r" % typ, "use " + ", ".join(_GEARS))
    m = _len(module, "module")
    if m > 50:
        _fail("module %s is too big" % fl(m), "module is the tooth size in mm: 0.5 ... 10")
    z = _num(teeth, "teeth", 6, 1000, integer=True)
    w = _len(width, "width")
    h = units.angle(helix) if helix is not None else (20.0 if t == "helical" else 0.0)
    if abs(h) >= 60:
        _fail("helix angle %g deg is too steep" % h, "use 5deg ... 45deg")
    if t == "helical" and abs(h) < 1e-6:
        _fail("helical gear needs a helix angle", "e.g. helix=20deg")
    return t, m, z, w, h


@tool("gear", "Involute gear (freecad.gears add-on): type=spur|helical|bevel|rack module=2 teeth=24 width=10mm "
      "[helix=20deg] [bore=8mm] [at=x,y,z]; reports pitch/outside diameters")
def gear(type="spur", module=2, teeth=20, width="10mm", helix=None, bore=None, pitch_angle="45deg", at=None,
         name=None):
    d = _doc()
    t, m, z, w, h = _gear_args(type, module, teeth, width, helix)
    b = _len(bore, "bore") if bore else None
    if b and t != "rack" and b >= m * (z - 2.5):
        _fail("bore %s is bigger than the gear's root circle" % fl(b), "use a smaller bore or more teeth")
    pa = units.angle(pitch_angle)
    o = _gear_obj(d, t, m, z, w, h, b, pa)
    if at is not None:
        o.Placement.Base = units.point(at)
    _label(o, name, "%s gear m%g z%d" % (t.capitalize(), m, z) if t != "rack" else "Rack m%g" % m)
    d.recompute()
    if o.Shape.isNull() or not o.Shape.Solids:
        _fail("the gear could not be built", "check module/teeth/width")
    pd = m * z / (math.cos(math.radians(h)) if t == "helical" else 1.0)
    if t == "rack":
        s = "rack m%g, %d teeth over %s, %s thick" % (m, z, fl(math.pi * m * z), fl(w))
    else:
        s = "%s gear m%g, %d teeth: pitch dia %s, outside dia %s, width %s%s%s" % (
            t, m, z, fl(pd), fl(pd + 2 * m), fl(w), ", helix %g deg" % h if t == "helical" else "",
            ", bore %s" % fl(b) if b else "")
    return {"id": o.Label, "pitch_diameter": round(pd, 3), "summary": s}


@tool("gear_pair", "Two meshing involute gears at the correct centre distance (spur or helical, parallel shafts): "
      "module=2 teeth1=20 teeth2=40 width=12mm; gear 2 is placed along +x, turned to mesh; reports ratio")
def gear_pair(module=2, teeth1=20, teeth2=40, width="10mm", type="spur", helix=None, bore=None, at=None, name=None):
    d = _doc()
    t, m, z1, w, h = _gear_args(type, module, teeth1, width, helix)
    if t not in ("spur", "helical"):
        _fail("gear_pair makes parallel-shaft pairs (spur, helical)", "for a bevel or rack use gear type=bevel/rack")
    z2 = _num(teeth2, "teeth2", 6, 1000, integer=True)
    b = _len(bore, "bore") if bore else None
    c = units.point(at) if at is not None else Vector()
    k = math.cos(math.radians(h)) if t == "helical" else 1.0
    a = m * (z1 + z2) / 2.0 / k
    g1 = _gear_obj(d, t, m, z1, w, h, b)
    g2 = _gear_obj(d, t, m, z2, w, -h, b)
    g1.Placement = FreeCAD.Placement(c, FreeCAD.Rotation())
    turn = 180.0 / z2 if z2 % 2 == 0 else 0.0
    g2.Placement = FreeCAD.Placement(c + Vector(a, 0, 0), FreeCAD.Rotation(Vector(0, 0, 1), turn))
    pre = name or "Gear"
    _label(g1, "%s 1" % pre, "%s 1" % pre)
    _label(g2, "%s 2" % pre, "%s 2" % pre)
    for a_, b_ in ((g1, g2), (g2, g1)):   # gear_edit keeps the pair in mesh
        a_.addProperty("App::PropertyString", "AIMate", "AI", "the gear this one meshes with")
        a_.AIMate = b_.Name
    d.recompute()
    return {"id": g1.Label, "mate": g2.Label, "centre_distance": round(a, 3), "ratio": round(z2 / float(z1), 4),
            "summary": "%s pair m%g: %d/%d teeth (ratio %.3g:1), centre distance %s, pitch dias %s and %s" % (
                t, m, z1, z2, z2 / float(z1), fl(a), fl(m * z1 / k), fl(m * z2 / k))}


# ---------------------------------------------------------------------------------------------------- sheet metal
DOCS["sheet_metal"] = {
    "action": "base (flat plate), flange (bend a wall up on an edge), unfold (flat pattern + DXF)",
    "width": "base: plate size along x (units ok)",
    "depth": "base: plate size along y",
    "thickness": "base: sheet thickness (default 2mm); flanges and unfold follow it",
    "radius": "inside bend radius (default = thickness)",
    "at": "base: corner 'x,y,z' (default origin)",
    "on": "flange/unfold: the sheet-metal object (base, or the last flange)",
    "edge": "flange: front, back, left or right (that top edge of the plate) or EdgeN",
    "length": "flange: wall height (units ok)",
    "angle": "flange: bend angle (default 90deg)",
    "dxf": "unfold: DXF path for the flat pattern (default next to the model / temp folder)",
    "name": "label",
    "example": "sheet_metal action=base width=200mm depth=120mm thickness=2mm ; sheet_metal action=flange on=Sheet "
               "edge=front length=30mm ; sheet_metal action=unfold on=Flange",
}


@tool("sheet_metal", "Sheet metal (SheetMetal add-on): action=base width depth thickness | action=flange on=<sheet> "
      "edge=front|back|left|right length angle radius | action=unfold on=<sheet> [dxf=path] (flat pattern + DXF)")
def sheet_metal(action="base", width=None, depth=None, thickness="2mm", radius=None, at=None, on=None, edge="front",
                length="20mm", angle="90deg", dxf=None, name=None):
    try:
        import SheetMetalBaseCmd
        import SheetMetalCmd
        import SheetMetalUnfoldCmd
    except Exception as e:
        _fail("the SheetMetal add-on does not load (%s)" % e, "install 'SheetMetal' from the Addon Manager")
    d = _doc()
    act = str(action).strip().lower()
    if act == "base":
        if width is None or depth is None:
            _fail("base needs width and depth", "e.g. width=200mm depth=120mm thickness=2mm")
        W, D, T = _len(width, "width"), _len(depth, "depth"), _len(thickness, "thickness")
        if T > min(W, D) / 2:
            _fail("thickness %s is too big for the plate" % fl(T), "sheet thickness is usually 0.5 ... 6 mm")
        p0 = units.point(at) if at is not None else Vector()
        prof = d.addObject("Part::Feature", "Profile")
        prof.Shape = Part.makePolygon([p0, p0 + Vector(W, 0, 0), p0 + Vector(W, D, 0), p0 + Vector(0, D, 0), p0])
        prof.Label = "sheet outline"
        _hide(prof)
        b = d.addObject("Part::FeaturePython", "BaseBend")
        SheetMetalBaseCmd.SMBaseBend(b, prof)
        b.Thickness = T
        b.Radius = _len(radius, "radius") if radius else T
        _label(b, name, "Sheet")
        d.recompute()
        return {"id": b.Label, "summary": "sheet %s x %s x %s thick" % (fl(W), fl(D), fl(T))}
    if act not in ("flange", "unfold"):
        _fail("unknown action %r" % action, "use base, flange or unfold")
    if not on:
        _fail("%s needs on=<sheet metal object>" % act, "e.g. on=Sheet")
    src = _solid(on, "on")
    if "Thickness" not in src.PropertiesList and "baseObject" not in src.PropertiesList:
        _fail("%s is not a sheet-metal object" % src.Label, "start with sheet_metal action=base")
    sh = src.Shape
    if act == "flange":
        e = str(edge).strip().lower()
        if re.match(r"^edge\d+$", e):
            en = "Edge" + e[4:]
            if int(e[4:]) > len(sh.Edges):
                _fail("%s has %d edges" % (src.Label, len(sh.Edges)), "use front/back/left/right")
        elif e in ("front", "back", "left", "right"):
            n = _DIRS[e]
            zt = sh.BoundBox.ZMax
            cands = [(ed.CenterOfMass.dot(n), ed.Length, i) for i, ed in enumerate(sh.Edges)
                     if ed.Curve.__class__.__name__ == "Line" and abs(ed.CenterOfMass.z - zt) < 1e-3
                     and abs(Vector(ed.Curve.Direction).dot(n)) < 1e-6 and abs(ed.Curve.Direction.z) < 1e-6]
            if not cands:
                _fail("no straight top edge on the %s side of %s" % (e, src.Label), "give EdgeN")
            best = max(cands, key=lambda c: (round(c[0], 3), c[1]))
            en = "Edge%d" % (best[2] + 1)
        else:
            _fail("cannot read edge %r" % edge, "use front, back, left, right or EdgeN")
        f = d.addObject("Part::FeaturePython", "Bend")
        SheetMetalCmd.SMBendWall(f, src, [en])
        f.length = _len(length, "length")
        f.angle = units.angle(angle)
        if radius:
            f.radius = _len(radius, "radius")
        _label(f, name, "Flange")
        _hide(src)
        d.recompute()
        if f.Shape.isNull() or not f.Shape.isValid() or f.Shape.Volume <= sh.Volume + 1e-6:
            _fail("the flange could not be bent on %s" % en, "pick another edge or a shorter length")
        return {"id": f.Label, "edge": en, "summary": "flange %s high at %g deg on %s of %s" % (
            fl(f.length.Value), f.angle.Value, en, src.Label)}
    flats = [(fc.Area, i) for i, fc in enumerate(sh.Faces) if fc.Surface.__class__.__name__ == "Plane"]
    if not flats:
        _fail("%s has no flat face to unfold from" % src.Label, "unfold a sheet-metal part")
    u = d.addObject("Part::FeaturePython", "Unfold")
    SheetMetalUnfoldCmd.SMUnfold(u, src, ["Face%d" % (max(flats)[1] + 1)])
    _label(u, name, "Flat pattern")
    d.recompute()
    us = u.Shape
    if us.isNull() or not us.Solids:
        _fail("unfold failed", "the part may not be a clean sheet (constant thickness, real bends)")
    t = min(us.BoundBox.XLength, us.BoundBox.YLength, us.BoundBox.ZLength)
    big = max(us.Faces, key=lambda fc: fc.Area)
    nrm = big.normalAt(0, 0)
    if abs(abs(nrm.z) - 1) > 1e-6:
        flat = big.copy()
        flat.Placement = FreeCAD.Placement(Vector(), FreeCAD.Rotation(nrm, Vector(0, 0, 1))).multiply(flat.Placement)
    else:
        flat = big.copy()
    bb = flat.BoundBox
    flat.translate(Vector(-bb.XMin, -bb.YMin, -bb.ZMin))
    path = _out(dxf, u.Label, ".dxf")
    _write_dxf(path, flat.Edges)
    _hide(src)
    return {"id": u.Label, "dxf": path, "summary": "flat pattern %s x %s (sheet %s) written to %s" % (
        fl(flat.BoundBox.XLength), fl(flat.BoundBox.YLength), fl(t), path)}


def _write_dxf(path, edges, layer="0"):
    """Minimal R12 DXF of edges in the XY plane: LINE, CIRCLE, ARC; other curves as short lines."""
    out = ["0", "SECTION", "2", "ENTITIES"]

    def line(a, b):
        out.extend(["0", "LINE", "8", layer, "10", "%.4f" % a.x, "20", "%.4f" % a.y, "30", "0",
                    "11", "%.4f" % b.x, "21", "%.4f" % b.y, "31", "0"])
    for e in edges:
        c = e.Curve.__class__.__name__
        if c == "Line" or (c == "LineSegment"):
            line(e.Vertexes[0].Point, e.Vertexes[-1].Point)
        elif c == "Circle" and abs(abs(e.Curve.Axis.z) - 1) < 1e-6:
            cc, r = e.Curve.Center, e.Curve.Radius
            if e.isClosed():
                out.extend(["0", "CIRCLE", "8", layer, "10", "%.4f" % cc.x, "20", "%.4f" % cc.y, "30", "0",
                            "40", "%.4f" % r])
                continue
            a0 = math.degrees(math.atan2(e.valueAt(e.FirstParameter).y - cc.y, e.valueAt(e.FirstParameter).x - cc.x))
            a1 = math.degrees(math.atan2(e.valueAt(e.LastParameter).y - cc.y, e.valueAt(e.LastParameter).x - cc.x))
            if e.Curve.Axis.z < 0:
                a0, a1 = a1, a0
            out.extend(["0", "ARC", "8", layer, "10", "%.4f" % cc.x, "20", "%.4f" % cc.y, "30", "0",
                        "40", "%.4f" % r, "50", "%.4f" % (a0 % 360), "51", "%.4f" % (a1 % 360)])
        else:
            pts = e.discretize(Deflection=0.05)
            for a, b in zip(pts, pts[1:]):
                line(a, b)
    out.extend(["0", "ENDSEC", "0", "EOF"])
    with open(path, "w") as fh:
        fh.write("\n".join(out) + "\n")


# ---------------------------------------------------------------------------------------------------- PDF writer
class _Pdf:
    """Tiny vector PDF: polylines and Helvetica text on one page, in mm with y up from the bottom-left."""
    K = 72.0 / 25.4

    def __init__(self, w, h):
        self.w, self.h, self.ops = w, h, []

    def poly(self, pts, width=0.25, dash=None, closed=False, gray=0.0):
        if len(pts) < 2:
            return
        k = self.K
        s = ["%.3f G" % gray, "%.3f w" % (width * k), ("[%s] 0 d" % " ".join("%.2f" % (x * k) for x in dash))
             if dash else "[] 0 d", "%.2f %.2f m" % (pts[0][0] * k, pts[0][1] * k)]
        s += ["%.2f %.2f l" % (x * k, y * k) for x, y in pts[1:]]
        s.append("s" if closed else "S")
        self.ops.append("\n".join(s))

    def circle(self, cx, cy, r, width=0.25, n=48):
        self.poly([(cx + r * math.cos(2 * math.pi * i / n), cy + r * math.sin(2 * math.pi * i / n))
                   for i in range(n)], width, closed=True)

    def text(self, x, y, s, size=3.5, anchor="left", bold=False):
        s = str(s)
        wmm = 0.5 * size * len(s)
        if anchor == "middle":
            x -= wmm / 2
        elif anchor == "right":
            x -= wmm
        esc = s.encode("cp1252", "replace").replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)")
        k = self.K
        self.ops.append("BT /%s %.2f Tf %.2f %.2f Td (%s) Tj ET" % (
            "F2" if bold else "F1", size * k * 1.4, x * k, y * k, esc.decode("latin-1")))

    def save(self, path):
        content = zlib.compress("\n".join(self.ops).encode("latin-1"))
        objs = ["<< /Type /Catalog /Pages 2 0 R >>",
                "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
                "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 %.2f %.2f] /Contents 4 0 R "
                "/Resources << /Font << /F1 5 0 R /F2 6 0 R >> >> >>" % (self.w * self.K, self.h * self.K),
                None,
                "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
                "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>"]
        out = bytearray(b"%PDF-1.4\n")
        offs = []
        for i, o in enumerate(objs):
            offs.append(len(out))
            out += b"%d 0 obj\n" % (i + 1)
            if o is None:
                out += b"<< /Length %d /Filter /FlateDecode >>\nstream\n" % len(content) + content + b"\nendstream"
            else:
                out += o.encode("latin-1")
            out += b"\nendobj\n"
        x = len(out)
        out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1)
        for o in offs:
            out += b"%010d 00000 n \n" % o
        out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, x)
        with open(path, "wb") as fh:
            fh.write(bytes(out))


# ---------------------------------------------------------------------------------------------------- drawings
_PAPER = {"A4": (297.0, 210.0), "A3": (420.0, 297.0), "A2": (594.0, 420.0), "A1": (841.0, 594.0)}
_SCALES = [10, 5, 2, 1, 0.5, 0.2, 0.1, 0.05, 0.02, 0.01]

DOCS["eng_drawing"] = {
    "part": "the part (or an assembly / App::Part / group of parts) to draw",
    "views": "projection views, comma list of front, top, right, left, bottom, rear, iso (default front,top,right,iso)",
    "section": "true = section A-A through the middle (cut faces hatched), false = none",
    "detail": "true = detail view B of a corner at 2x the view scale, false = none",
    "dimensions": "true = overall sizes on front/side views and diameters of round edges on the top view",
    "balloons": "auto = numbered balloons + parts list when the part is an assembly/group; true/false to force",
    "title": "title block title (default the part label)",
    "material": "title block material (default from the part's material)",
    "author": "drawn by (default AI Bridge)",
    "paper": "A4, A3 (default), A2 or A1 landscape",
    "scale": "auto (largest standard scale that fits) or 1:2, 2:1, 0.5 ...",
    "projection": "first (ISO, default) or third (ANSI) angle",
    "pdf": "PDF path (default next to the model / temp folder); the TechDraw page stays in the model",
    "name": "page label (default '<part> drawing')",
    "example": "eng_drawing part=Bracket material='Steel S235' pdf=~/Desktop/bracket.pdf",
}


def _scale_arg(v):
    s = str(v).strip().lower()
    m = re.match(r"^(\d+(?:\.\d+)?)\s*[:/]\s*(\d+(?:\.\d+)?)$", s)
    if m:
        return float(m.group(1)) / float(m.group(2))
    return _num(s, "scale", 0.001, 100)


def _scale_txt(s):
    return "%g:1" % s if s >= 1 else "1:%g" % round(1.0 / s, 3)


def _sources(o):
    """Solid objects a drawing shows (an assembly/group gives its solid children)."""
    if o.TypeId in ("Assembly::AssemblyObject", "App::Part", "App::DocumentObjectGroup"):
        kids = [k for k in (o.Group if hasattr(o, "Group") else [])
                if getattr(k, "Shape", None) is not None and not k.Shape.isNull() and k.Shape.Solids
                and k.TypeId != "Assembly::JointGroup"]
        if not kids:
            _fail("%s has no solid parts to draw" % o.Label, "add parts first")
        return kids
    _solid(o.Label)
    return [o]


def _vis(v, hidden=False):
    try:
        return v.getHiddenEdges(True) if hidden else v.getVisibleEdges(True)
    except Exception:
        return []


def _bbox2(edges):
    xs, ys = [], []
    for e in edges:
        for p in e.discretize(12):
            xs.append(p.x)
            ys.append(p.y)
    return (min(xs), min(ys), max(xs), max(ys)) if xs else (0, 0, 0, 0)


def _pos(v):
    x, y = float(v.X), float(v.Y)
    for g in v.InList:
        if g.TypeId == "TechDraw::DrawProjGroup":
            x += float(g.X)   # the front view is linked twice (Views + Anchor): count the group once
            y += float(g.Y)
            break
    return x, y


def _mapper(v, pts3):
    """3D point -> page position in view v (fits projected source points onto the view's own edges)."""
    s = float(v.getScale()) if hasattr(v, "getScale") else float(v.Scale)
    pp = [v.projectPoint(p) for p in pts3]
    if not pp:
        return None
    vb = _bbox2(_vis(v) + _vis(v, True))
    px = ((min(p.x for p in pp) + max(p.x for p in pp)) / 2, (min(p.y for p in pp) + max(p.y for p in pp)) / 2)
    ox, oy = (vb[0] + vb[2]) / 2 - px[0] * s, (vb[1] + vb[3]) / 2 - px[1] * s
    X, Y = _pos(v)

    def f(p):
        q = v.projectPoint(p)
        return X + ox + q.x * s, Y + oy + q.y * s
    return f


def _hatch(poly, step=2.5):
    """45 deg hatch segments inside a closed polygon (list of (x, y)), on the page."""
    out = []
    us = [x - y for x, y in poly]
    u = min(us) + step / 2
    while u < max(us):
        hits = []
        for (x1, y1), (x2, y2) in zip(poly, poly[1:] + poly[:1]):
            a, b = x1 - y1 - u, x2 - y2 - u
            if (a > 0) != (b > 0) and a != b:
                t = a / (a - b)
                hits.append(((x1 + t * (x2 - x1)), (y1 + t * (y2 - y1))))
        hits.sort()
        for i in range(0, len(hits) - 1, 2):
            out.append([hits[i], hits[i + 1]])
        u += step
    return out


def _geom_edges(v):
    """[(index, edge in view coords, scaled)] of visible edges a dimension can reference (EdgeN = index)."""
    s = float(v.getScale())
    key = lambda e: tuple(sorted(tuple(round(c, 2) for c in (vx.Point.x, vx.Point.y)) for vx in e.Vertexes)) + (
        round(e.Length, 2),)
    vis = {key(e): e for e in _vis(v)}
    out = []
    for i in range(2000):
        try:
            e = v.getEdgeByIndex(i)
        except Exception:
            break
        m = FreeCAD.Matrix()
        m.scale(s, s, s)
        e = e.transformGeometry(m).Edges[0]
        if key(e) in vis:
            out.append((i, vis[key(e)]))
    return out


def _choose_dims(v, kinds):
    picks = []
    ge = _geom_edges(v)
    lines = [(i, e) for i, e in ge if e.Curve.__class__.__name__ in ("Line", "LineSegment")]
    for k in kinds:
        if k == "DistanceX":
            c = [(e.Length, i, e) for i, e in lines if abs(e.Vertexes[0].Point.y - e.Vertexes[-1].Point.y) < 1e-6]
        elif k == "DistanceY":
            c = [(e.Length, i, e) for i, e in lines if abs(e.Vertexes[0].Point.x - e.Vertexes[-1].Point.x) < 1e-6]
        else:
            c = []
        if c:
            L, i, e = max(c, key=lambda t: (round(t[0], 3), -t[1]))
            picks.append((k, i, e))
    if "Diameter" in kinds:
        seen = set()
        for i, e in ge:
            if e.Curve.__class__.__name__ == "Circle" and round(e.Curve.Radius, 3) not in seen and len(seen) < 4:
                seen.add(round(e.Curve.Radius, 3))
                picks.append(("Diameter", i, e))
    return picks


@tool("eng_drawing", "Engineering drawing (TechDraw) of a part or assembly: projection views front/top/right/iso, "
      "section A-A with hatched cut faces, detail view, dimensions, balloons + parts list, filled title block; "
      "exports a PDF. part=<label> [paper=A3] [scale=auto] [pdf=path]")
def eng_drawing(part, views="front,top,right,iso", section=True, detail=True, dimensions=True, balloons="auto",
                title=None, material=None, author=None, paper="A3", scale="auto", projection="first", pdf=None,
                name=None):
    import TechDraw  # noqa: F401  (registers the TechDraw types)
    d = _doc()
    src_obj = _obj(part)
    srcs = _sources(src_obj)
    pap = str(paper).strip().upper()
    if pap not in _PAPER:
        _fail("unknown paper %r" % paper, "use " + ", ".join(_PAPER))
    PW, PH = _PAPER[pap]
    vmap = {"front": "Front", "top": "Top", "right": "Right", "left": "Left", "bottom": "Bottom", "rear": "Rear",
            "iso": "FrontTopRight"}
    want = [w.strip().lower() for w in str(views).split(",") if w.strip()]
    bad = [w for w in want if w not in vmap]
    if bad or not want:
        _fail("unknown view(s) %s" % ", ".join(bad) or "none", "views: " + ", ".join(vmap))
    if "front" not in want:
        want.insert(0, "front")
    proj = str(projection).strip().lower()
    if proj not in ("first", "third"):
        _fail("projection must be first or third", "first = ISO (Europe), third = ANSI (US)")
    sec_on, det_on, dim_on = (units.boolean(section, "section"), units.boolean(detail, "detail"),
                              units.boolean(dimensions, "dimensions"))
    multi = len(srcs) > 1
    bal_on = multi if str(balloons).strip().lower() == "auto" else units.boolean(balloons, "balloons")
    bb = FreeCAD.BoundBox()
    for s in srcs:
        bb.add(s.Shape.BoundBox)
    L, D, H = max(bb.XLength, 1e-3), max(bb.YLength, 1e-3), max(bb.ZLength, 1e-3)
    area_w, area_h = PW - 30.0, PH - 20.0 - 50.0
    if str(scale).strip().lower() == "auto":
        need_w = (L + D + (L + D) * 0.8 * ("iso" in want)) * 1.25 + (max(L, D) * 1.2 if sec_on or det_on else 0)
        need_h = (H + D) * 1.35 + 20
        fit = min(area_w / need_w, (area_h + 40) / need_h)
        sc = next((s for s in _SCALES if s <= fit), _SCALES[-1])
    else:
        sc = _scale_arg(scale)
    label = name or "%s drawing" % src_obj.Label
    old = [o for o in d.Objects if o.TypeId == "TechDraw::DrawPage" and o.Label == label]
    if old:
        _fail("a page named %r already exists" % label, "give name=... or delete the old page")
    page = d.addObject("TechDraw::DrawPage", "Page")
    page.Label = label
    tpl = d.addObject("TechDraw::DrawSVGTemplate", "Template")
    tdir = os.path.join(FreeCAD.getResourceDir(), "share", "Mod", "TechDraw", "Templates", "ISO")
    tp = os.path.join(tdir, "%s_Landscape_ISO5457_advanced.svg" % pap)
    if not os.path.exists(tp):
        from .sheetpage import _template_path
        tp = _template_path(pap)
    tpl.Template = tp
    page.Template = tpl
    mat = material or ""
    if not mat:
        sm = getattr(srcs[0], "ShapeMaterial", None)
        mat = getattr(sm, "Name", "") if sm is not None and getattr(sm, "Name", "") not in ("", "Default") else ""
    ttl = title or src_obj.Label
    today = datetime.date.today().isoformat()
    vals = {"title": ttl, "scale": _scale_txt(sc), "material": mat, "author": author or "AI Bridge",
            "drawn": author or "AI Bridge", "creator": author or "AI Bridge", "date": today, "sheet": "1 / 1",
            "document_type": "Part drawing" if not multi else "Assembly drawing", "paper": pap,
            "weight": "%.3f kg" % (sum(s.Shape.Volume for s in srcs) * 7.85e-6) if "steel" in mat.lower() else ""}
    et = dict(tpl.EditableTexts)
    for k in et:
        lk = k.lower()
        hit = next((v for kk, v in vals.items() if kk in lk), None)
        if hit is not None:
            et[k] = hit
        elif "date" not in lk:
            et[k] = ""
    tpl.EditableTexts = et
    pg = d.addObject("TechDraw::DrawProjGroup", "ProjGroup")
    page.addView(pg)
    pg.Source = srcs
    pg.ProjectionType = "First angle" if proj == "first" else "Third angle"
    pg.ScaleType = "Custom"
    pg.Scale = sc
    for w in want:
        pg.addProjection(vmap[w])
    pg.X, pg.Y = 15 + area_w * 0.32, 20 + 50 + area_h * 0.55
    pg.AutoDistribute = False
    d.recompute()
    items = {v.Type: v for v in pg.Views}
    front = items["Front"]
    # lay the views out ourselves: TechDraw's auto spacing is not final until the GUI draws them
    bx = {k: _bbox2(_vis(v) + _vis(v, True)) for k, v in items.items()}
    wh = {k: (b[2] - b[0], b[3] - b[1]) for k, b in bx.items()}
    gap = 18.0
    lay = {}
    fw, fh = wh["Front"]
    sgn = 1 if proj == "first" else -1
    off = {"Front": (0, 0), "Top": (0, -sgn), "Bottom": (0, sgn), "Right": (-sgn, 0), "Left": (sgn, 0),
           "Rear": (2 * sgn, 0), "FrontTopRight": (-sgn, -sgn)}
    for k, v in items.items():
        ox, oy = off.get(k, (0, 0))
        w2, h2 = wh[k]
        if k == "FrontTopRight":
            w2 = max(w2, wh.get("Right" if sgn > 0 else "Left", (0, 0))[0])
            h2 = max(h2, wh.get("Top" if sgn > 0 else "Bottom", (0, 0))[1])
        x = 0.0 if ox == 0 else math.copysign(fw / 2 + gap + w2 / 2, ox)
        if abs(ox) == 2:
            x += math.copysign(wh.get("Left", (0, 0))[0] + gap, ox)
        y = 0.0 if oy == 0 else math.copysign(fh / 2 + gap + h2 / 2, oy)
        lay[k] = (x, y)
        v.X, v.Y = x, y
    # shift the group so all its views sit inside the left part of the sheet
    boxes = []
    for k, v in items.items():
        x, y = _pos(v)
        b = bx[k]
        boxes.append((x + b[0], y + b[1], x + b[2], y + b[3]))
    gx0, gy0 = min(b[0] for b in boxes), min(b[1] for b in boxes)
    gx1, gy1 = max(b[2] for b in boxes), max(b[3] for b in boxes)
    right_col = (max(L, D) * sc * 1.3 + 20) if (sec_on or det_on) else 0
    left_w = PW - 30 - right_col
    pg.X = float(pg.X) + (15 + (left_w - (gx1 - gx0)) / 2 - gx0)
    pg.Y = float(pg.Y) + (20 + 45 + (PH - 30 - 45 - (gy1 - gy0)) / 2 - gy0)
    gxy = (float(pg.X), float(pg.Y))

    def relayout():  # later recomputes (section, dimensions) re-spread the group: put it back
        pg.X, pg.Y = gxy
        for k, v in items.items():
            v.X, v.Y = lay[k]
    extra = []
    colx = PW - 15 - right_col / 2
    sec = det = None
    if sec_on:
        base = items.get("Top") or front
        sec = d.addObject("TechDraw::DrawViewSection", "Section")
        page.addView(sec)
        sec.BaseView = base
        sec.Source = srcs
        sec.ScaleType = "Custom"
        sec.Scale = sc
        c = bb.Center
        nrm = Vector(0, -1, 0) if base is not front else Vector(-1, 0, 0)
        sec.SectionNormal = nrm
        sec.Direction = nrm
        sec.SectionOrigin = c
        sec.SectionSymbol = "A"
        sec.CutSurfaceDisplay = "SvgHatch"
        sec.X, sec.Y = colx, PH - 20 - (H if base is not front else H) * sc / 2 - 15
        sec.Label = "Section A-A"
        extra.append(sec)
    if det_on:
        r = max(min(L, H) * 0.22, 1.0)
        c0 = bb.Center
        vx = max((v.Point for s in srcs for v in s.Shape.Vertexes), key=lambda q: (q.z - c0.z) - (q.x - c0.x))
        anc = (vx.x - c0.x + r * 0.3, vx.z - c0.z - r * 0.3)      # the top-left corner of the front view
        if FreeCAD.GuiUp:
            det = d.addObject("TechDraw::DrawViewDetail", "Detail")
            page.addView(det)
            det.BaseView = front
            det.AnchorPoint = Vector(anc[0], anc[1], 0)
            det.Radius = r
            det.Reference = "B"
            det.Source = srcs
        else:
            # headless 1.1.4 DrawViewDetail runs its cut twice (sync + thread) and crashes: clip the part ourselves
            wp = bb.Center + Vector(anc[0], 0, anc[1])
            cyl = Part.makeCylinder(r, D + 2, wp - Vector(0, D / 2 + 1, 0), Vector(0, 1, 0))
            clip = Part.makeCompound([s.Shape.common(cyl) for s in srcs])
            if not clip.isNull() and clip.Solids:
                reg = _feature(d, None, clip, "detail B region")
                _hide(reg)
                det = d.addObject("TechDraw::DrawViewPart", "Detail")
                page.addView(det)
                det.Source = [reg]
                det.Direction = front.Direction
                det.XDirection = front.XDirection
        if det is not None:
            det.ScaleType = "Custom"
            det.Scale = sc * 2
            det.X, det.Y = colx, 20 + 50 + r * sc * 2 + 10
            det.Label = "Detail B"
            extra.append(det)
    d.recompute()
    if sec is not None and det is not None:
        sb = _bbox2(_vis(sec))
        top_of_det = float(det.Y) + r * sc * 2 + 8
        if float(sec.Y) + sb[1] < top_of_det:
            sec.Y = top_of_det - sb[1]
    dims = []
    if dim_on:
        plan = [(front, ["DistanceX", "DistanceY"])]
        side = items.get("Right") or items.get("Left")
        if side is not None:
            plan.append((side, ["DistanceX"]))
        if "Top" in items:
            plan.append((items["Top"], ["Diameter"] if side is not None else ["DistanceY", "Diameter"]))
        for v, kinds in plan:
            for k, i, e in _choose_dims(v, kinds):
                dm = d.addObject("TechDraw::DrawViewDimension", "Dimension")
                dm.Type = k
                dm.MeasureType = "Projected"
                dm.References2D = [(v, "Edge%d" % i)]
                page.addView(dm)
                dims.append((dm, v, k, e))
    bals = []
    if bal_on:
        iso = items.get("FrontTopRight") or front
        for n, s in enumerate(srcs):
            b = d.addObject("TechDraw::DrawViewBalloon", "Balloon")
            b.SourceView = iso
            b.Text = str(n + 1)
            page.addView(b)
            bals.append((b, s))
    d.recompute()
    if not _vis(front):
        _fail("TechDraw made an empty front view", "check the part has a solid")
    bad_dims = [dm.Label for dm, _v, _k, _e in dims if "Invalid" in dm.State or "Error" in dm.State]
    for lbl in bad_dims:
        for dm, _v, _k, _e in list(dims):
            if dm.Label == lbl:
                dims.remove((dm, _v, _k, _e))
                page.removeView(dm)
                d.removeObject(dm.Name)
    relayout()
    d.recompute()
    relayout()
    # ---- PDF (vector, same geometry TechDraw computed)
    pdfp = _out(pdf, label, ".pdf")
    P = _Pdf(PW, PH)
    P.poly([(10, 10), (PW - 10, 10), (PW - 10, PH - 10), (10, PH - 10)], 0.7, closed=True)
    for v in list(pg.Views) + extra:
        X, Y = _pos(v)
        for e in _vis(v, True):
            P.poly([(X + p.x, Y + p.y) for p in e.discretize(Deflection=0.05)], 0.18, dash=(1.5, 1.0), gray=0.35)
        for e in _vis(v):
            P.poly([(X + p.x, Y + p.y) for p in e.discretize(Deflection=0.05)], 0.5)
        b = _bbox2(_vis(v))
        cap = {"Front": "FRONT", "Top": "TOP", "Right": "RIGHT", "Left": "LEFT", "Bottom": "BOTTOM", "Rear": "REAR",
               "FrontTopRight": "ISOMETRIC"}.get(getattr(v, "Type", ""), "")
        if v is sec:
            cap = "SECTION A-A"
        elif v is det:
            cap = "DETAIL B (%s)" % _scale_txt(sc * 2)
        if cap:
            P.text(X + (b[0] + b[2]) / 2, Y + b[1] - 7, cap, 3.0, "middle", bold=True)
    hatched = 0
    if sec is not None:
        c = bb.Center
        nrm = Vector(sec.SectionNormal)
        try:
            pts3 = []
            faces3 = []
            for s in srcs:
                for w in s.Shape.slice(nrm, c.dot(nrm)):
                    f = Part.Face(w)
                    faces3.append(f)
            keep = []
            for s in srcs:
                big = max(L, D, H) * 4
                hb = Part.makeBox(big, big, big)
                hb.translate(Vector(-big / 2, -big / 2, -big / 2))
                hb.translate(c - nrm * (big / 2))
                keep.append(s.Shape.common(hb))
            pts3 = [vx.Point for k in keep for vx in k.Vertexes]
            f = _mapper(sec, pts3)
            for w in [f2.OuterWire for f2 in faces3]:
                poly = [f(p) for p in w.discretize(Deflection=0.05)]
                for seg in _hatch(poly):
                    P.poly(seg, 0.13)
                hatched += 1
        except Exception as ex:
            FreeCAD.Console.PrintWarning("section hatch skipped: %s\n" % ex)
        base = sec.BaseView
        f = _mapper(base, [vx.Point for s in srcs for vx in s.Shape.Vertexes])
        if f:
            ax = Vector(1, 0, 0) if abs(nrm.y) > 0.5 else Vector(0, 1, 0)
            span = max(L, D) * 0.6
            a, b2 = f(c - ax * span), f(c + ax * span)
            P.poly([a, b2], 0.35, dash=(6, 1.5, 1, 1.5))
            P.text(a[0] - 3, a[1] + 2, "A", 4, bold=True)
            P.text(b2[0] + 1, b2[1] + 2, "A", 4, bold=True)
    if det is not None:
        f = _mapper(front, [vx.Point for s in srcs for vx in s.Shape.Vertexes])
        cx, cy = f(bb.Center + Vector(anc[0], 0, anc[1]))
        P.circle(cx, cy, r * sc, 0.3)
        P.text(cx + r * sc + 1, cy + r * sc, "B", 4, bold=True)
    for dm, v, k, e in dims:
        X, Y = _pos(v)
        vb = _bbox2(_vis(v))
        val = e.Length / float(v.getScale())
        if k == "Diameter":
            cc, r = e.Curve.Center, e.Curve.Radius
            a = (X + cc.x + r * 0.7071, Y + cc.y + r * 0.7071)
            b2 = (a[0] + 8, a[1] + 8)
            P.poly([(X + cc.x - r * 0.7071, Y + cc.y - r * 0.7071), a, b2, (b2[0] + 10, b2[1])], 0.18)
            P.text(b2[0] + 1, b2[1] + 1, "\u00d8%g" % round(2 * r / float(v.getScale()), 2), 3.0)
            continue
        p0, p1 = e.Vertexes[0].Point, e.Vertexes[-1].Point
        if k == "DistanceX":
            yv = vb[3] + 8
            a, b2 = (X + min(p0.x, p1.x), Y + yv), (X + max(p0.x, p1.x), Y + yv)
            for p in (p0, p1):
                P.poly([(X + p.x, Y + p.y + 1), (X + p.x, Y + yv + 1.5)], 0.13)
            P.text((a[0] + b2[0]) / 2, yv + Y + 1, "%g" % round(val, 2), 3.0, "middle")
        else:
            xv = vb[2] + 8
            a, b2 = (X + xv, Y + min(p0.y, p1.y)), (X + xv, Y + max(p0.y, p1.y))
            for p in (p0, p1):
                P.poly([(X + p.x + 1, Y + p.y), (X + xv + 1.5, Y + p.y)], 0.13)
            P.text(X + xv + 1.5, (a[1] + b2[1]) / 2 - 1, "%g" % round(val, 2), 3.0)
        P.poly([a, b2], 0.18)
        for tip, other in ((a, b2), (b2, a)):
            dx, dy = other[0] - tip[0], other[1] - tip[1]
            n = math.hypot(dx, dy) or 1
            ux, uy = dx / n, dy / n
            P.poly([(tip[0] + 2.5 * ux - 0.8 * uy, tip[1] + 2.5 * uy + 0.8 * ux), tip,
                    (tip[0] + 2.5 * ux + 0.8 * uy, tip[1] + 2.5 * uy - 0.8 * ux)], 0.18, closed=True)
    if bals:
        iso = bals[0][0].SourceView
        f = _mapper(iso, [vx.Point for s in srcs for vx in s.Shape.Vertexes])
        X, Y = _pos(iso)
        ib = _bbox2(_vis(iso))
        fx, fy = _pos(front)
        icx, icy = X + (ib[0] + ib[2]) / 2, Y + (ib[1] + ib[3]) / 2
        away = math.atan2(icy - fy, icx - fx) if iso is not front else math.radians(225)
        for n, (b, s) in enumerate(bals):   # balloons fan out on the side away from the other views
            ox, oy = f(s.Shape.BoundBox.Center)
            ang = away + math.radians(-60 + 120 * (n + 0.5) / len(bals))
            rr = max(ib[2] - ib[0], ib[3] - ib[1]) / 2 + 10
            bx = X + (ib[0] + ib[2]) / 2 + rr * math.cos(ang)
            by = Y + (ib[1] + ib[3]) / 2 + rr * math.sin(ang)
            b.OriginX, b.OriginY = ox - X, oy - Y
            b.X, b.Y = bx - X, by - Y
            P.poly([(ox, oy), (bx - 4 * math.cos(ang), by - 4 * math.sin(ang))], 0.18)
            P.circle(bx, by, 4, 0.3)
            P.text(bx, by - 1.2, b.Text, 3.5, "middle", bold=True)
        rows = [("ITEM", "PART", "QTY")] + [(str(i + 1), s.Label[:28], "1") for i, (_b, s) in enumerate(bals)]
        ann = d.addObject("TechDraw::DrawViewAnnotation", "PartsList")
        ann.Text = ["%s  %s  %s" % r for r in rows]
        ann.X, ann.Y = PW - 105, 60 + 5 * len(rows)
        page.addView(ann)
        ann.Label = "Parts list"
        y0 = 58 + 5 * len(rows)
        for i, r in enumerate(rows):
            yy = y0 - i * 5
            P.poly([(PW - 190, yy - 1.5), (PW - 10, yy - 1.5)], 0.18)
            P.text(PW - 187, yy, r[0], 2.8, bold=i == 0)
            P.text(PW - 170, yy, r[1], 2.8, bold=i == 0)
            P.text(PW - 30, yy, r[2], 2.8, bold=i == 0)
    tx, ty = PW - 190, 10
    P.poly([(tx, ty), (PW - 10, ty), (PW - 10, ty + 40), (tx, ty + 40)], 0.5, closed=True)
    for yy in (ty + 10, ty + 20, ty + 30):
        P.poly([(tx, yy), (PW - 10, yy)], 0.18)
    P.poly([(tx + 110, ty), (tx + 110, ty + 30)], 0.18)
    P.text(tx + 3, ty + 33, ttl[:48], 5, bold=True)
    for (lab, val, x, y) in (("MATERIAL", mat or "-", tx + 3, ty + 23), ("SCALE", _scale_txt(sc), tx + 113, ty + 23),
                             ("DRAWN", vals["author"], tx + 3, ty + 13), ("DATE", today, tx + 113, ty + 13),
                             ("PART", src_obj.Label[:40], tx + 3, ty + 3),
                             ("SHEET", "1/1 %s %s" % (pap, "1st angle" if proj == "first" else "3rd angle"),
                              tx + 113, ty + 3)):
        P.text(x, y + 4, lab, 1.8)
        P.text(x + 22, y + 1.5, val, 3.0)
    P.save(pdfp)
    return {"id": page.Label, "pdf": pdfp, "views": [v.Label for v in list(pg.Views) + extra],
            "dimensions": len(dims), "balloons": len(bals),
            "summary": "%s %s page at %s: %d views%s%s, %d dimensions%s; PDF %s" % (
                pap, page.Label, _scale_txt(sc), len(pg.Views) + len(extra),
                ", section A-A (%d hatched cut face%s)" % (hatched, "" if hatched == 1 else "s") if sec else "",
                ", detail B" if det else "", len(dims), ", %d balloons + parts list" % len(bals) if bals else "",
                pdfp)}


# ---------------------------------------------------------------------------------------------------- FEM
_MATS = {  # E MPa, Poisson, density kg/m3, yield MPa
    "steel": (210000, 0.30, 7850, 235), "stainless": (193000, 0.29, 8000, 210), "aluminium": (70000, 0.33, 2700, 240),
    "aluminum": (70000, 0.33, 2700, 240), "titanium": (114000, 0.34, 4430, 880), "brass": (100000, 0.34, 8500, 200),
    "copper": (117000, 0.34, 8960, 70), "cast_iron": (110000, 0.26, 7200, 200), "abs": (2300, 0.35, 1050, 40),
    "pla": (3500, 0.36, 1240, 50), "nylon": (2700, 0.39, 1140, 70), "wood": (11000, 0.30, 600, 40),
    "concrete": (30000, 0.20, 2400, 25),
}

DOCS["fem_static"] = {
    "part": "solid part to analyse",
    "fixed": "faces held still: top, bottom, left, right, front, back or FaceN (comma list)",
    "load": "faces the load acts on (same words)",
    "force": "total force on the load faces, e.g. 1000N, 2.5kN (give force or pressure)",
    "direction": "force direction: down, up, x, -y, '0,0,-1' (default down); pressure always pushes into the face",
    "pressure": "pressure on the load faces, e.g. 2MPa, 500kPa, 10bar",
    "material": "steel, stainless, aluminium, titanium, brass, copper, cast_iron, abs, pla, nylon, wood, concrete",
    "mesh_size": "max element size (units ok; default about a third of the thinnest part size)",
    "name": "analysis label",
    "example": "fem_static part=Beam fixed=left load=right force=1kN direction=down material=steel",
}


def _force(v):
    s = str(v).strip().lower().replace(" ", "")
    m = re.match(r"^(-?\d+(?:\.\d*)?)(n|kn|mn|lbf)?$", s)
    if not m:
        _fail("cannot read force %r" % v, "e.g. 1000N, 2.5kN")
    return float(m.group(1)) * {"n": 1, None: 1, "kn": 1e3, "mn": 1e6, "lbf": 4.44822}[m.group(2)]


def _pressure(v):
    s = str(v).strip().lower().replace(" ", "")
    m = re.match(r"^(-?\d+(?:\.\d*)?)(mpa|kpa|pa|bar|psi|n/mm2|n/mm\^2)?$", s)
    if not m:
        _fail("cannot read pressure %r" % v, "e.g. 2MPa, 500kPa, 10bar, 100psi")
    return float(m.group(1)) * {"mpa": 1, None: 1, "n/mm2": 1, "n/mm^2": 1, "kpa": 1e-3, "pa": 1e-6, "bar": 0.1,
                                "psi": 0.00689476}[m.group(2)]


@tool("fem_static", "Static stress analysis (FEM, CalculiX + Gmsh): part fixed=<faces> load=<faces> force=1kN "
      "direction=down (or pressure=2MPa) material=steel; reports max von Mises stress, max displacement, safety factor")
def fem_static(part, fixed="left", load="right", force=None, direction="down", pressure=None, material="steel",
               mesh_size=None, name=None):
    import ObjectsFem
    from femtools import ccxtools
    from femmesh import gmshtools
    d = _doc()
    o = _solid(part)
    if (force is None) == (pressure is None):
        _fail("give either force or pressure", "force=1kN direction=down, or pressure=2MPa")
    mk = str(material).strip().lower().replace(" ", "_")
    if mk not in _MATS:
        _fail("unknown material %r" % material, "use " + ", ".join(_MATS))
    E, nu, rho, fy = _MATS[mk]
    ff = _faces(o, fixed, "fixed")
    lf = _faces(o, load, "load")
    if set(ff) & set(lf):
        _fail("the same face is fixed and loaded (%s)" % ", ".join(sorted(set(ff) & set(lf))),
              "load a different face from the fixed one")
    ccx, gmsh = _bin("ccx"), _bin("gmsh")
    if not ccx or not gmsh:
        _fail("%s not found" % " and ".join(x for x, p in (("CalculiX (ccx)", ccx), ("Gmsh", gmsh)) if not p),
              "install them (e.g. brew install calculix gmsh) or put them on PATH; FreeCAD's bundle has both in "
              "Contents/Resources/bin")
    old_path = os.environ.get("PATH", "")
    os.environ["PATH"] = os.pathsep.join([os.path.dirname(ccx), os.path.dirname(gmsh), old_path])
    try:
        an = ObjectsFem.makeAnalysis(d, "Analysis")
        _label(an, name, "Stress %s" % o.Label)
        sol = ObjectsFem.makeSolverCalculiXCcxTools(d, "CalculiX")
        sol.WorkingDir = tempfile.mkdtemp(prefix="aibridge_fem_")
        an.addObject(sol)
        m = ObjectsFem.makeMaterialSolid(d, "Material")
        mm = m.Material
        mm.update({"Name": mk, "YoungsModulus": "%g MPa" % E, "PoissonRatio": str(nu),
                   "Density": "%g kg/m^3" % rho})
        m.Material = mm
        an.addObject(m)
        fx = ObjectsFem.makeConstraintFixed(d, "Fixed")
        fx.References = [(o, f) for f in ff]
        an.addObject(fx)
        helper = None
        if force is not None:
            F = _force(force)
            dv = _direction(direction)
            helper = d.addObject("Part::Feature", "LoadDirection")
            helper.Shape = Part.makeLine(Vector(), dv * 10)
            helper.Label = "load direction"
            _hide(helper)
            ld = ObjectsFem.makeConstraintForce(d, "Force")
            ld.References = [(o, f) for f in lf]
            ld.Force = "%g N" % abs(F)
            ld.Direction = (helper, ["Edge1"])
            ld.Reversed = F < 0
            load_txt = "%g N %s" % (abs(F), str(direction))
        else:
            P = _pressure(pressure)
            ld = ObjectsFem.makeConstraintPressure(d, "Pressure")
            ld.References = [(o, f) for f in lf]
            ld.Pressure = "%g MPa" % abs(P)
            if "Reversed" in ld.PropertiesList:
                ld.Reversed = P < 0
            load_txt = "%g MPa" % P
        an.addObject(ld)
        bbx = o.Shape.BoundBox
        thin = min(bbx.XLength, bbx.YLength, bbx.ZLength)
        hmax = _len(mesh_size, "mesh_size") if mesh_size else max(min(thin / 3.0, max(bbx.XLength, bbx.YLength,
                                                                                         bbx.ZLength) / 12.0), 0.2)
        mesh = ObjectsFem.makeMeshGmsh(d, "Mesh")
        mesh.Shape = o
        mesh.CharacteristicLengthMax = "%g mm" % hmax
        an.addObject(mesh)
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
            _fail("CalculiX cannot start: %s" % msg.strip(), "check the fixed/load faces and material")
        fea.purge_results()
        fea.write_inp_file()
        fea.ccx_run()
        fea.load_results()
    finally:
        os.environ["PATH"] = old_path
    res = [r for r in an.Group if r.isDerivedFrom("Fem::FemResultObject")]
    if not res or not res[0].vonMises:
        _fail("CalculiX gave no result", "the part may not be held: fix at least one face; see %s" % sol.WorkingDir)
    r = res[0]
    r.Label = "%s results" % an.Label
    vm, dmax = max(r.vonMises), max(r.DisplacementLengths)
    sf = fy / vm if vm > 1e-12 else float("inf")
    return {"id": an.Label, "max_von_mises_mpa": round(vm, 3), "max_displacement_mm": round(dmax, 5),
            "safety_factor": round(sf, 2), "nodes": nodes, "workdir": sol.WorkingDir,
            "summary": "%s, %s on %s, fixed %s: max von Mises %.1f MPa, max displacement %s, safety factor %.2f "
                       "vs %s yield %g MPa (%d nodes, element size %s)" % (
                           mk, load_txt, ",".join(lf), ",".join(ff), vm, fl(dmax) if dmax >= 0.1 else
                           "%.4f mm" % dmax, sf, mk, fy, nodes, fl(hmax))}


# ---------------------------------------------------------------------------------------------------- CAM
DOCS["cam_job"] = {
    "part": "solid to machine (its top is the stock top)",
    "operation": "profile (cut around the outside) or pocket (clear the pocket floors)",
    "tool_diameter": "end mill diameter (units ok, default 6mm)",
    "faces": "pocket: floor faces (FaceN list); default = every upward flat face below the top",
    "stepdown": "depth per pass (default half the tool diameter)",
    "feed": "cutting feed in mm/min (default 600)",
    "spindle": "spindle rpm (default 12000)",
    "post": "grbl (default) or linuxcnc G-code dialect",
    "gcode": "output .nc path (default next to the model / temp folder)",
    "name": "job label",
    "example": "cam_job part=Plate operation=pocket tool_diameter=6mm gcode=~/Desktop/plate.nc",
}


@tool("cam_job", "CAM toolpath for a part: operation=profile|pocket tool_diameter=6mm [stepdown feed spindle] "
      "[post=grbl|linuxcnc] -> job + G-code file; reports moves, depths and cycle time")
def cam_job(part, operation="profile", tool_diameter="6mm", faces=None, stepdown=None, feed=600, spindle=12000,
            post="grbl", gcode=None, name=None):
    import Path.Main.Job as PathJob
    from Path.Post.Processor import PostProcessorFactory
    d = _doc()
    o = _solid(part)
    op = str(operation).strip().lower()
    if op not in ("profile", "pocket"):
        _fail("unknown operation %r" % operation, "use profile or pocket")
    ps = {"grbl": "refactored_grbl", "linuxcnc": "refactored_linuxcnc"}.get(str(post).strip().lower())
    if not ps:
        _fail("unknown post %r" % post, "use grbl or linuxcnc")
    td = _len(tool_diameter, "tool_diameter")
    bbx = o.Shape.BoundBox
    if td >= min(bbx.XLength, bbx.YLength):
        _fail("tool %s is wider than the part" % fl(td), "use a smaller tool_diameter")
    fd = _num(feed, "feed", 1, 100000)
    rpm = _num(spindle, "spindle", 100, 100000)
    job = PathJob.Create("Job", [o], None)
    _label(job, name, "CAM %s" % o.Label)
    tc = job.Tools.Group[0]
    tc.Tool.Diameter = td
    tc.Label = "TC: %g mm endmill" % td
    tc.HorizFeed = "%g mm/min" % fd
    tc.VertFeed = "%g mm/min" % (fd / 3.0)
    tc.SpindleSpeed = rpm
    model = job.Model.Group[0]
    if op == "profile":
        import Path.Op.Profile as Op
        p = Op.Create("Profile", parentJob=job)
        p.Side = "Outside"
    else:
        import Path.Op.PocketShape as Op
        p = Op.Create("Pocket", parentJob=job)
        ms = model.Shape
        if faces:
            fs = _faces(model, faces, "faces")
        else:
            top = ms.BoundBox.ZMax
            fs = ["Face%d" % (i + 1) for i, f in enumerate(ms.Faces) if f.Surface.__class__.__name__ == "Plane"
                  and f.normalAt(0, 0).z > 0.999 and f.CenterOfMass.z < top - 1e-3]
        if not fs:
            d.removeObject(p.Name)
            _fail("%s has no pocket floor" % o.Label, "a pocket needs an upward flat face below the top; use "
                                                     "operation=profile or give faces=FaceN")
        p.Base = [(model, fs)]
    d.recompute()                      # the op's first run fills its defaults (depths, step) from the job
    p.setExpression("StepDown", None)  # the default ties the step to the tool diameter
    p.StepDown = _len(stepdown, "stepdown") if stepdown else td / 2.0
    d.recompute()
    cmds = p.Path.Commands
    cuts = [c for c in cmds if c.Name in ("G1", "G01", "G2", "G02", "G3", "G03")]
    if not cuts:
        _fail("no toolpath came out for %s" % op, "the tool may be too big for the pocket: use a smaller "
                                                 "tool_diameter")
    job.PostProcessorArgs = "--no-show-editor"
    out = PostProcessorFactory.get_post_processor(job, ps).export()
    text = "\n".join(x[1] for x in out if x and x[1]) if out else ""
    if not text.strip():
        _fail("the post processor wrote no G-code", "try post=linuxcnc")
    path = _out(gcode, job.Label, ".nc")
    with open(path, "w") as fh:
        fh.write(text)
    lines = [ln for ln in text.splitlines() if ln.strip() and not ln.startswith("(")]
    return {"id": job.Label, "operation": p.Label, "gcode": path, "lines": len(lines),
            "summary": "%s %s of %s with a %s end mill from %s down to %s (step %s): %d cutting moves, %d G-code "
                       "lines, cycle time %s -> %s" % (
                           ps.split("_")[1], op, o.Label, fl(td), fl(p.StartDepth.Value), fl(p.FinalDepth.Value),
                           fl(p.StepDown.Value), len(cuts), len(lines), getattr(p, "CycleTime", "?") or "?", path)}


# ---------------------------------------------------------------------------------------------------- 3D printing
DOCS["print_export"] = {
    "refs": "part label(s) to print, comma list",
    "path": "output file (.stl or .3mf; default next to the model / temp folder)",
    "format": "stl (default) or 3mf",
    "bed": "printer volume WxDxH (default 220x220x250mm)",
    "layer": "layer height for the time estimate (default 0.2mm)",
    "infill": "infill percent for the time estimate (default 20)",
    "material": "pla (default), petg, abs - for the weight",
    "example": "print_export refs=Bracket format=3mf bed=256x256x256mm",
}


@tool("print_export", "Export parts for 3D printing (STL or 3MF) with checks: watertight, fits the bed, volume, "
      "weight and a rough print time. refs=<labels> [format=stl|3mf] [bed=220x220x250mm]", mutates=False)
def print_export(refs, path=None, format="stl", bed="220x220x250mm", layer="0.2mm", infill=20, material="pla"):
    import Mesh
    import MeshPart
    objs = [_solid(r.strip()) for r in str(refs).split(",") if r.strip()]
    if not objs:
        _fail("no parts given", "refs=Part1,Part2")
    fmt = str(format).strip().lower().lstrip(".")
    if fmt not in ("stl", "3mf"):
        _fail("unknown format %r" % format, "use stl or 3mf")
    dims = re.split(r"\s*[x*]\s*", str(bed).strip().lower())
    unit = re.search(r"[a-z]+$", dims[-1])
    if len(dims) != 3:
        _fail("bed must be WxDxH", "e.g. bed=220x220x250mm")
    bw = [_len(x if re.search(r"[a-z]", x) else x + (unit.group(0) if unit else "mm"), "bed") for x in dims]
    lh = _len(layer, "layer")
    inf = _num(infill, "infill", 0, 100) / 100.0
    dens = {"pla": 1.24, "petg": 1.27, "abs": 1.04}.get(str(material).strip().lower())
    if dens is None:
        _fail("unknown material %r" % material, "use pla, petg or abs")
    meshes, problems = [], []
    shape = Part.makeCompound([o.Shape for o in objs])
    for o in objs:
        m = MeshPart.meshFromShape(Shape=o.Shape, LinearDeflection=0.05, AngularDeflection=0.3, Relative=False)
        if not m.isSolid():
            problems.append("%s is not watertight" % o.Label)
        if m.hasNonManifolds():
            problems.append("%s has non-manifold edges" % o.Label)
        meshes.append(m)
    if problems:
        _fail("; ".join(problems), "repair the model (fuse overlapping parts, close open shells) or run mesh "
                                   "action=repair on an imported mesh")
    bb = shape.BoundBox
    fits = all(a <= b + 1e-6 for a, b in zip(sorted([bb.XLength, bb.YLength]), sorted(bw[:2]))) and \
        bb.ZLength <= bw[2] + 1e-6
    vol = sum(o.Shape.Volume for o in objs)
    area = sum(o.Shape.Area for o in objs)
    shell = min(vol, area * 0.8)          # two 0.4 mm perimeters / skins
    extruded = shell + (vol - shell) * inf
    secs = extruded / 8.0 * (0.2 / lh) ** 0.3 + (bb.ZLength / lh) * 6.0
    p = _out(path, objs[0].Label if len(objs) == 1 else "print", "." + fmt)
    total = Mesh.Mesh()
    for m in meshes:
        total.addMesh(m)
    if fmt == "stl":
        total.write(p)
    else:
        Mesh.export(objs, p)
    if not os.path.exists(p) or os.path.getsize(p) == 0:
        _fail("nothing was written to %s" % p, "check the folder is writable")
    h, mnt = divmod(int(secs / 60), 60)
    return {"id": objs[0].Label, "path": p, "watertight": True, "fits_bed": bool(fits),
            "volume_cm3": round(vol / 1000.0, 2), "weight_g": round(vol / 1000.0 * dens, 1),
            "print_time_min": int(secs / 60), "facets": total.CountFacets,
            "summary": "%s written (%d facets): %s x %s x %s, watertight, %s the %s bed; %.1f cm3, ~%.0f g %s, "
                       "rough print time %dh%02d at %s layers, %d%% infill" % (
                           p, total.CountFacets, fl(bb.XLength), fl(bb.YLength), fl(bb.ZLength),
                           "fits" if fits else "DOES NOT FIT", str(bed), vol / 1000.0, vol / 1000.0 * dens,
                           str(material).upper(), h, mnt, fl(lh), inf * 100)}


# ---------------------------------------------------------------------------------------------------- meshes
DOCS["mesh"] = {
    "action": "import (read a mesh file), repair (fix holes, flipped normals, duplicates, non-manifolds), "
              "decimate (fewer triangles), to_solid (mesh -> Part solid for CAD booleans)",
    "path": "import: .stl, .obj, .ply, .off, .amf or .3mf file",
    "ref": "repair/decimate/to_solid: the mesh object label",
    "reduction": "decimate: share of triangles to remove, 0.1 ... 0.95 (default 0.5)",
    "tolerance": "decimate: max surface deviation (units ok, default 0.1mm)",
    "name": "label for the new object",
    "example": "mesh action=import path=~/scan.stl ; mesh action=repair ref=scan ; mesh action=to_solid ref=scan",
}
DOCS["points_import"] = {
    "path": ".xyz / .asc (x y z per line), .ply, .pcd or .e57 point cloud",
    "name": "label (default the file name)",
    "example": "points_import path=~/scan.xyz",
}


@tool("mesh", "Mesh work: action=import path=<stl/obj/ply/3mf> | repair ref | decimate ref reduction=0.5 | "
      "to_solid ref (mesh -> Part solid); reports triangle counts and whether it is watertight")
def mesh(action="import", path=None, ref=None, reduction=0.5, tolerance="0.1mm", name=None):
    import Mesh
    d = _doc()
    act = str(action).strip().lower()
    if act == "import":
        if not path:
            _fail("import needs path", "path=~/part.stl")
        p = os.path.expanduser(str(path))
        if not os.path.isfile(p):
            _fail("no file %s" % p, "give the full path to an .stl/.obj/.ply/.3mf")
        if os.path.splitext(p)[1].lower() not in (".stl", ".obj", ".ply", ".off", ".amf", ".3mf", ".bms", ".smf"):
            _fail("%s is not a mesh file" % os.path.basename(p), "use .stl, .obj, .ply, .off, .amf or .3mf")
        try:
            m = Mesh.Mesh(p)
        except Exception as e:
            _fail("cannot read %s: %s" % (os.path.basename(p), e), "the file may be damaged")
        if m.CountFacets == 0:
            _fail("%s has no triangles" % os.path.basename(p), "check the file")
        o = d.addObject("Mesh::Feature", "Mesh")
        o.Mesh = m
        _label(o, name, os.path.splitext(os.path.basename(p))[0])
        bb = m.BoundBox
        return {"id": o.Label, "facets": m.CountFacets, "watertight": m.isSolid(),
                "summary": "mesh %s: %d triangles, %s x %s x %s, %s" % (
                    o.Label, m.CountFacets, fl(bb.XLength), fl(bb.YLength), fl(bb.ZLength),
                    "watertight" if m.isSolid() else "open (run action=repair)")}
    if act not in ("repair", "decimate", "to_solid"):
        _fail("unknown action %r" % action, "use import, repair, decimate or to_solid")
    if not ref:
        _fail("%s needs ref=<mesh label>" % act, "import one first: mesh action=import path=...")
    o = _obj(ref)
    if not hasattr(o, "Mesh"):
        _fail("%s is not a mesh" % o.Label, "use a Mesh object (from mesh action=import)")
    m = o.Mesh.copy()
    n0 = m.CountFacets
    if act == "repair":
        was = m.isSolid()
        m.removeDuplicatedPoints()
        m.removeDuplicatedFacets()
        m.fixDegenerations(1e-6)
        m.removeNonManifolds()
        m.fixIndices()
        try:
            m.fixSelfIntersections()
        except Exception:
            pass
        m.harmonizeNormals()
        m.fillupHoles(1000, 1)
        if m.Volume < 0:
            m.flipNormals()
        o.Mesh = m
        return {"id": o.Label, "facets": m.CountFacets, "watertight": m.isSolid(),
                "summary": "repaired %s: %d -> %d triangles, %s -> %s" % (
                    o.Label, n0, m.CountFacets, "watertight" if was else "open",
                    "watertight" if m.isSolid() else "still open (big holes need manual work)")}
    if act == "decimate":
        r = _num(reduction, "reduction", 0.05, 0.95)
        m.decimate(_len(tolerance, "tolerance"), r)
        if m.CountFacets >= n0:      # tolerance too tight for this mesh: aim at a triangle count instead
            m.decimate(int(n0 * (1 - r)))
        if m.CountFacets >= n0:
            _fail("nothing could be removed", "raise tolerance (e.g. 0.5mm) or reduction")
        o.Mesh = m
        return {"id": o.Label, "facets": m.CountFacets,
                "summary": "decimated %s: %d -> %d triangles (%.0f%% fewer)" % (
                    o.Label, n0, m.CountFacets, 100.0 * (n0 - m.CountFacets) / n0)}
    if n0 > 200000:
        _fail("%d triangles is too many for a solid" % n0, "decimate first: mesh action=decimate ref=%s" % o.Label)
    sh = Part.Shape()
    sh.makeShapeFromMesh(m.Topology, 0.05)
    try:
        so = Part.Solid(Part.Shell(sh.Faces))
        so = so.removeSplitter()
    except Exception as e:
        _fail("the mesh does not close into a solid (%s)" % e, "repair it first: mesh action=repair ref=%s" % o.Label)
    if so.Volume < 0:
        so.complement()
    if not so.isValid() or so.Volume <= 0:
        _fail("the mesh does not close into a solid", "repair it first: mesh action=repair ref=%s" % o.Label)
    s = _feature(d, name, so, o.Label + " solid")
    _hide(o)
    return {"id": s.Label, "faces": len(so.Faces), "summary": "solid %s from %s: %d faces, volume %s" % (
        s.Label, o.Label, len(so.Faces), "%.2f cm3" % (so.Volume / 1000.0))}


@tool("points_import", "Import a point cloud (.xyz/.asc/.ply/.pcd/.e57) as a Points object; reports point count "
      "and size")
def points_import(path, name=None):
    import Points
    d = _doc()
    p = os.path.expanduser(str(path))
    if not os.path.isfile(p):
        _fail("no file %s" % p, "give the full path to a .xyz/.asc/.ply/.pcd/.e57 file")
    ext = os.path.splitext(p)[1].lower()
    if ext not in (".xyz", ".asc", ".ply", ".pcd", ".e57", ".txt"):
        _fail("%s is not a point cloud file" % os.path.basename(p), "use .xyz, .asc, .ply, .pcd or .e57")
    before = {o.Name for o in d.Objects}
    if ext in (".xyz", ".txt"):           # FreeCAD reads .asc but not .xyz: same text format, read it here
        pts = []
        with open(p, errors="replace") as fh:
            for ln in fh:
                v = re.split(r"[\s,;]+", ln.strip())
                try:
                    pts.append(Vector(float(v[0]), float(v[1]), float(v[2])))
                except (ValueError, IndexError):
                    continue
        if pts:
            po = d.addObject("Points::Feature", "Points")
            po.Points = Points.Points(pts)
    else:
        try:
            Points.insert(p, d.Name)
        except Exception as e:
            _fail("cannot read %s: %s" % (os.path.basename(p), e), "x y z per line for .xyz/.asc")
    new = [o for o in d.Objects if o.Name not in before]
    if not new or new[0].Points.CountPoints == 0:
        for o in new:
            d.removeObject(o.Name)
        _fail("no points in %s" % os.path.basename(p), "check the file: x y z per line")
    o = new[0]
    _label(o, name, os.path.splitext(os.path.basename(p))[0])
    bb = o.Points.BoundBox
    return {"id": o.Label, "points": o.Points.CountPoints, "summary": "point cloud %s: %d points over %s x %s x %s" % (
        o.Label, o.Points.CountPoints, fl(bb.XLength), fl(bb.YLength), fl(bb.ZLength))}


# ---------------------------------------------------------------------------------------------------- steel frame
_FF_FAM = [("IPE", "IPE"), ("IPN", "IPN"), ("HEA", "HEA"), ("HEB", "HEB"), ("HEM", "HEM"), ("UPN", "UPN"),
           ("UPE", "UPE"), ("SHS", "Square Hollow"), ("RHS", "Rectangular Hollow"), ("CHS", "Pipe"),
           ("PIPE", "Pipe"), ("TUBE", "Pipe"), ("L", "Equal Leg Angles"), ("FLAT", "Flat Sections"),
           ("BAR", "Round Bar")]
_SHAPE_WORDS = {"i": "IPE", "h": "HEA", "c": "UPN", "channel": "UPN", "angle": "L", "box": "SHS", "tube": "CHS"}

DOCS["steel_frame"] = {
    "points": "member centre lines as a polyline 'x,y,z; x,y,z; ...' (each segment = one member)",
    "lines": "or existing line/wire labels (comma list); every edge becomes a member",
    "profile": "section + size: IPE200, HEA160, HEB200, IPN120, UPN100 (C channel), UPE120, L50x50x5 (angle; "
               "unequal L100x50x8), SHS50x5 (square box), RHS100x50x4 (rectangular box), CHS42 (round tube, "
               "outside dia), FLAT50x10, BAR20; or I200 / H200 / C100 / angle50x5 / box50x5 / tube42",
    "closed": "true = also join the last point back to the first",
    "name": "group label (default Steel frame)",
    "example": "steel_frame points='0,0,0; 0,0,3m; 4m,0,3m; 4m,0,0' profile=HEA160",
}


def _ff_data():
    p = os.path.join(MOD, "FrameForge", "freecad", "frameforge", "resources", "profiles", "metal.json")
    if not os.path.exists(p):
        _fail("FrameForge profile tables not found", "install 'FrameForge' from the Addon Manager")
    with open(p) as fh:
        return json.load(fh)


def _ff_pick(profile, data):
    s = str(profile).strip().upper().replace(" ", "").replace("X", "x")
    for w, fam in _SHAPE_WORDS.items():
        if s.lower().startswith(w) and not any(s.startswith(k) for k, _f in _FF_FAM if k != "L"):
            rest = s[len(w):]
            if rest and (rest[0].isdigit()):
                s = fam + rest
            break
    for key, fam in sorted(_FF_FAM, key=lambda t: -len(t[0])):
        if s.startswith(key) and (len(s) > len(key) and (s[len(key)].isdigit())):
            want = s[len(key):]
            sizes = data[fam]["sizes"]
            if fam == "Equal Leg Angles" and want.count("x") == 2 and want.split("x")[0] != want.split("x")[1]:
                fam, sizes = "Unequal Leg Angles", data["Unequal Leg Angles"]["sizes"]
            if fam == "Equal Leg Angles" and want.count("x") == 1:
                a, t = want.split("x")
                want = "%sx%sx%s" % (a, a, t)
            if fam == "Pipe":
                best = min(sizes, key=lambda k: abs(float(sizes[k]["Height"]) - float(want.split("x")[0])))
                if abs(float(sizes[best]["Height"]) - float(want.split("x")[0])) > 3:
                    _fail("no tube near %s mm outside diameter" % want, "tubes: " + ", ".join(
                        "CHS%s" % sizes[k]["Height"] for k in sizes))
                return fam, best, sizes[best]
            norm = {re.sub(r"\.0\b", "", k): k for k in sizes}
            k = sizes.get(want) and want or norm.get(re.sub(r"\.0\b", "", want))
            if k is None:
                close = [x for x in sizes if x.split("x")[0] == want.split("x")[0]] or list(sizes)
                _fail("no %s size %s" % (key, want), "sizes: " + ", ".join("%s%s" % (key, x) for x in close[:20]))
            return fam, k, sizes[k]
    _fail("cannot read profile %r" % profile, "e.g. IPE200, HEA160, UPN100, L50x50x5, SHS50x5, RHS100x50x4, CHS42")


@tool("steel_frame", "Structural steel members along lines (FrameForge add-on, EN tables): points='p; p; ...' or "
      "lines=<labels>, profile=IPE200|HEA160|UPN100|L50x50x5|SHS50x5|RHS100x50x4|CHS42; reports length and weight")
def steel_frame(profile="IPE200", points=None, lines=None, closed=False, name=None):
    try:
        from freecad.frameforge.profile import Profile
    except Exception as e:
        _fail("the FrameForge add-on does not load (%s)" % e, "install 'FrameForge' from the Addon Manager")
    d = _doc()
    data = _ff_data()
    fam, size, row = _ff_pick(profile, data)
    edges = []
    if points is not None:
        pts = _points(points)
        if units.boolean(closed, "closed"):
            pts = pts + [pts[0]]
        edges = [Part.makeLine(a, b) for a, b in zip(pts, pts[1:]) if (b - a).Length > 1e-6]
    elif lines:
        for lb in [x.strip() for x in str(lines).split(",") if x.strip()]:
            lo = _obj(lb)
            sh = getattr(lo, "Shape", None)
            if sh is None or not sh.Edges:
                _fail("%s has no edges" % lo.Label, "give lines or wires")
            edges += [e for e in sh.Edges if e.Curve.__class__.__name__ in ("Line", "LineSegment")]
    if not edges:
        _fail("no member lines", "points='0,0,0; 0,0,3m; 4m,0,3m' or lines=<line labels>")
    f = lambda k: float(row.get(k, 0) or 0)
    members, axes = [], []
    for i, e in enumerate(edges):
        base = d.addObject("Part::Feature", "FrameLine")
        base.Shape = e
        base.Label = "member axis %d" % (i + 1)
        _hide(base)
        axes.append(base)
        o = d.addObject("Part::FeaturePython", "Profile")
        o.addExtension("Part::AttachExtensionPython")
        o.MapMode = "NormalToEdge"
        o.AttachmentSupport = (base, "Edge1")
        o.MapPathParameter = 1
        Profile(o, f("Width"), f("Height"), f("Thickness"), f("Flange Thickness"), f("Radius1"), f("Radius2"),
                1000, f("Weight"), 0, fam not in ("HEA", "HEB", "HEM"), 1, 1, "Steel", fam, size, False,
                (base, "Edge1"))     # FrameForge has no rounded-root outline for HE sections
        o.Label = "%s %s-%d" % (fam if fam not in ("Square Hollow", "Rectangular Hollow", "Pipe", "Equal Leg Angles",
                                                   "Unequal Leg Angles") else
                                {"Square Hollow": "SHS", "Rectangular Hollow": "RHS", "Pipe": "CHS",
                                 "Equal Leg Angles": "L", "Unequal Leg Angles": "L"}[fam], size, i + 1)
        members.append(o)
    g = _group(d, name, "Steel frame", axes + members)
    d.recompute()
    bad = [m.Label for m in members if m.Shape.isNull() or not m.Shape.Solids]
    if bad:
        _fail("members could not be built: %s" % ", ".join(bad), "check the lines are not zero length")
    total = sum(e.Length for e in edges)
    kg = sum(float(getattr(m, "ApproxWeight", 0) or 0) for m in members)
    return {"id": g.Label, "members": [m.Label for m in members][:30], "length_mm": round(total, 1),
            "weight_kg": round(kg, 1), "summary": "%d %s %s members, %s total, about %.1f kg (%s kg/m)" % (
                len(members), fam, size, fl(total), kg, row.get("Weight", "?"))}


# ---------------------------------------------------------------------------------------------------- rebar
DOCS["rebar"] = {
    "structure": "Arch structure label (column or beam); or leave empty and give size= to make a concrete column",
    "size": "new column/beam when structure is empty: 'WxDxH' (e.g. 400x400x3000mm; long in x = beam)",
    "at": "new structure: base centre 'x,y,z'",
    "kind": "straight (main bars), stirrup (links), or both (default)",
    "diameter": "main bar diameter (units ok, default 16mm)",
    "count": "main bars per face (default 3; front and back faces both get them)",
    "cover": "concrete cover to the bars (default 40mm)",
    "stirrup_diameter": "stirrup bar diameter (default 8mm)",
    "spacing": "stirrup spacing (default 200mm)",
    "name": "label prefix",
    "example": "rebar size=400x400x3000mm kind=both diameter=16mm count=3 spacing=150mm",
}


@tool("rebar", "Reinforcement bars (Reinforcement add-on) in a concrete column or beam: kind=straight|stirrup|both "
      "diameter=16mm count=3 cover=40mm stirrup_diameter=8mm spacing=200mm; structure=<label> or size=WxDxH")
def rebar(structure=None, size=None, at=None, kind="both", diameter="16mm", count=3, cover="40mm",
          stirrup_diameter="8mm", spacing="200mm", name=None):
    try:
        import StraightRebar
        import Stirrup
    except Exception as e:
        _fail("the Reinforcement add-on does not load (%s)" % e, "install 'Reinforcement' from the Addon Manager")
    import Arch
    d = _doc()
    k = str(kind).strip().lower()
    if k not in ("straight", "stirrup", "both"):
        _fail("unknown kind %r" % kind, "use straight, stirrup or both")
    dia, cov = _len(diameter, "diameter"), _len(cover, "cover")
    sd, sp = _len(stirrup_diameter, "stirrup_diameter"), _len(spacing, "spacing")
    n = _num(count, "count", 2, 30, integer=True)
    if structure:
        st = _obj(structure)
        if getattr(getattr(st, "Proxy", None), "Type", "") != "Structure":
            _fail("%s is not an Arch structure" % st.Label, "use a column/beam made with Arch, or give size=WxDxH")
    else:
        if not size:
            _fail("give structure=<label> or size=WxDxH", "e.g. size=400x400x3000mm")
        parts = re.split(r"\s*[x*]\s*", str(size).strip().lower())
        unit = re.search(r"[a-z]+$", parts[-1])
        if len(parts) != 3:
            _fail("size must be WxDxH", "e.g. size=400x400x3000mm")
        W, D, H = [_len(x if re.search(r"[a-z]", x) else x + (unit.group(0) if unit else "mm"), "size")
                   for x in parts]
        st = Arch.makeStructure(length=W, width=D, height=H)
        if at is not None:
            st.Placement.Base = units.point(at)
        _label(st, name, "Column" if H >= max(W, D) else "Beam")
        d.recompute()
    sh = st.Shape
    bb = sh.BoundBox
    if min(bb.XLength, bb.YLength, bb.ZLength) <= 2 * cov + 2 * sd + 2 * dia:
        _fail("%s is too small for %s cover and %s bars" % (st.Label, fl(cov), fl(dia)), "reduce cover or diameter")
    column = bb.ZLength >= max(bb.XLength, bb.YLength)
    made = []
    pre = name or st.Label

    def face(key):
        f = _side_faces(sh, key)
        if not f:
            _fail("%s has no %s face" % (st.Label, key), "use a box-shaped column or beam")
        return f[0]
    if k in ("straight", "both"):
        for side in ("front", "back"):
            if column:
                r = StraightRebar.makeStraightRebar(cov, ("Left Side", cov), cov, cov, dia, True, n, "Vertical", st,
                                                    face(side))
            else:
                r = StraightRebar.makeStraightRebar(cov, ("Bottom Side", cov) if side == "front" else ("Top Side", cov),
                                                    cov, cov, dia, True, n, "Horizontal", st, face("front"))
            if r is None:
                _fail("the Reinforcement add-on made no straight bars", "check cover and size")
            r.Label = "%s main bars %s" % (pre, side if column else ("bottom" if side == "front" else "top"))
            made.append(r)
    if k in ("stirrup", "both"):
        s = Stirrup.makeStirrup(cov, cov, cov, cov, cov, 135, 2, sd, 2, False, sp, st,
                                face("top" if column else "right"))
        if s is None:
            _fail("the Reinforcement add-on made no stirrups", "check cover, spacing and size")
        s.Label = "%s stirrups" % pre
        made.append(s)
    d.recompute()
    bad = [r.Label for r in made if r.Shape.isNull()]
    if bad:
        _fail("bars could not be built: %s" % ", ".join(bad), "reduce cover or bar diameter")
    total = sum(float(getattr(r, "TotalLength", 0) or 0) for r in made)
    kg = sum(float(getattr(r, "TotalLength", 0) or 0) * math.pi * (float(r.Diameter) / 2) ** 2 * 7.85e-6
             for r in made)
    desc = ["%d x %s %s" % (int(r.Amount), "dia %g mm" % float(r.Diameter), "stirrups @ %s" % fl(sp)
                            if "stirrup" in r.Label else "bars") for r in made]
    return {"id": st.Label, "rebars": [r.Label for r in made], "total_length_mm": round(total, 1),
            "weight_kg": round(kg, 1), "summary": "%s %s: %s; %s of bar, about %.1f kg steel" % (
                "column" if column else "beam", st.Label, ", ".join(desc), fl(total), kg)}


# ---------------------------------------------------------------------------------------------------- pipes
DOCS["pipe"] = {
    "points": "pipe centre line 'x,y,z; x,y,z; ...' (elbows at every corner)",
    "size": "nominal size DN15 ... DN600 (schedule STD, from the dodo add-on tables) or an outside diameter like 60mm",
    "thickness": "wall thickness when size is a diameter (default 10% of it)",
    "bend_radius": "elbow centre-line radius (default 1.5 x outside diameter)",
    "branches": "tee branches: one or more 'x,y,z; x,y,z' runs separated by |; each starts on the main run",
    "name": "group label (default Pipe run)",
    "example": "pipe points='0,0,0; 3m,0,0; 3m,2m,0; 3m,2m,1.5m' size=DN50 branches='1.5m,0,0; 1.5m,0,1m'",
}


def _pipe_table():
    p = os.path.join(MOD, "dodo", "tablez", "Pipe_SCH-STD.csv")
    out = {}
    if os.path.exists(p):
        with open(p) as fh:
            for row in csv.DictReader(fh, delimiter=";"):
                try:
                    out[row["PSize"].upper()] = (float(row["OD"]), float(row["thk"]))
                except (KeyError, ValueError):
                    pass
    return out or {"DN15": (21.34, 2.77), "DN20": (26.67, 2.87), "DN25": (33.4, 3.38), "DN32": (42.16, 3.56),
                   "DN40": (48.26, 3.68), "DN50": (60.32, 3.91), "DN65": (73.02, 5.16), "DN80": (88.9, 5.49),
                   "DN100": (114.3, 6.02), "DN150": (168.27, 7.11), "DN200": (219.07, 8.18)}


def _tube(a, b, ro, ri):
    v = b - a
    sh = Part.makeCylinder(ro, v.Length, a, v)
    if ri > 0:
        sh = sh.cut(Part.makeCylinder(ri, v.Length + 0.02, a - v.normalize() * 0.01, v))
    return sh


def _elbow(p, u, w, t, R, ro, ri):
    """Bend at corner p from direction u to w; t = tangent length, R = centre-line radius."""
    s = p - u * t
    nrm = w - u * u.dot(w)
    nrm.normalize()
    ctr = s + nrm * R
    axis = u.cross(w)
    axis.normalize()
    ang = math.degrees(math.acos(max(-1.0, min(1.0, u.dot(w)))))
    rings = [Part.Wire(Part.makeCircle(ro, s, u))]
    face = Part.Face(rings[0])
    if ri > 0:
        face = face.cut(Part.Face(Part.Wire(Part.makeCircle(ri, s, u))))
    sol = face.revolve(ctr, axis, ang)
    end = s.sub(ctr)
    end = FreeCAD.Rotation(axis, ang).multVec(end).add(ctr)
    if (end - (p + w * t)).Length > 1e-3 * max(1.0, R):
        sol = face.revolve(ctr, axis * -1, ang)
    return Part.Solid(sol) if sol.ShapeType != "Solid" else sol


def _run(pts, ro, ri, R, cuts=None):
    """Straight pieces + elbows along a polyline; cuts = {segment index: [(param, half length)]} gaps for tees."""
    pieces, elbows = [], []
    segs = list(zip(pts, pts[1:]))
    trims = [[0.0, 0.0] for _s in segs]
    for i in range(1, len(pts) - 1):
        u = (pts[i] - pts[i - 1]).normalize()
        w = (pts[i + 1] - pts[i]).normalize()
        if abs(u.dot(w)) > 1 - 1e-9:
            if u.dot(w) < 0:
                _fail("the line doubles back at point %d" % (i + 1), "remove the back-and-forth point")
            continue
        ang = math.acos(max(-1.0, min(1.0, u.dot(w))))
        t = R * math.tan(ang / 2)
        trims[i - 1][1] = t
        trims[i][0] = t
        elbows.append(_elbow(pts[i], u, w, t, R, ro, ri))
    for i, (a, b) in enumerate(segs):
        if trims[i][0] + trims[i][1] > (b - a).Length + 1e-6:
            _fail("segment %d is too short for a %s bend radius" % (i + 1, fl(R)),
                  "use longer runs or a smaller bend_radius")
    for i, (a, b) in enumerate(segs):
        v = (b - a)
        L = v.Length
        v.normalize()
        gaps = sorted((cuts or {}).get(i, []))
        for (prm, half) in gaps:
            if prm - half < trims[i][0] - 1e-6 or prm + half > L - trims[i][1] + 1e-6:
                _fail("a tee on segment %d runs into a bend or the pipe end" % (i + 1),
                      "start the branch at least %s from corners and ends" % fl(half + trims[i][0]))
        s0 = trims[i][0]
        for (prm, half) in gaps:
            if prm - half > s0 + 1e-6:
                pieces.append(_tube(a + v * s0, a + v * (prm - half), ro, ri))
            s0 = prm + half
        if L - trims[i][1] > s0 + 1e-6:
            pieces.append(_tube(a + v * s0, a + v * (L - trims[i][1]), ro, ri))
    return pieces, elbows


@tool("pipe", "3D pipe run with elbows and tees: points='p; p; ...' size=DN50 (STD schedule, dodo tables) or 60mm "
      "[bend_radius] [branches='p; p | p; p'] - straight pipes, bends at corners, tees where branches start")
def pipe(points, size="DN50", thickness=None, bend_radius=None, branches=None, name=None):
    d = _doc()
    tab = _pipe_table()
    key = str(size).strip().upper().replace(" ", "")
    if key in tab:
        od, wt = tab[key]
    elif key.startswith("DN"):
        _fail("no pipe size %s" % key, "sizes: " + ", ".join(k for k in tab if k.startswith("DN")))
    else:
        od = _len(size, "size")
        wt = _len(thickness, "thickness") if thickness else od * 0.1
    if wt >= od / 2:
        _fail("wall %s is too thick for %s pipe" % (fl(wt), fl(od)), "use a thinner wall")
    ro, ri = od / 2.0, od / 2.0 - wt
    R = _len(bend_radius, "bend_radius") if bend_radius else 1.5 * od
    if R < ro * 1.01:
        _fail("bend radius %s is smaller than the pipe radius" % fl(R), "use at least %s" % fl(od))
    pts = _points(points)
    pts = [p for i, p in enumerate(pts) if i == 0 or (p - pts[i - 1]).Length > 1e-6]
    if len(pts) < 2:
        _fail("a pipe needs two distinct points", "points='0,0,0; 2m,0,0'")
    runs = []
    for br in [b for b in str(branches or "").split("|") if b.strip()]:
        bp = _points(br)
        runs.append(bp)
    cuts, tees = {}, []
    half = od * 1.0
    for bp in runs:
        j = bp[0]
        hit = None
        for i, (a, b) in enumerate(zip(pts, pts[1:])):
            v = b - a
            L = v.Length
            prm = (j - a).dot(v) / L
            if -1e-6 <= prm <= L + 1e-6 and (a + v * (prm / L) - j).Length < 1e-3:
                hit = (i, prm, v * (1.0 / L), L)
                break
        if hit is None:
            _fail("branch start (%s, %s, %s) is not on the main run" % (fl(j.x), fl(j.y), fl(j.z)),
                  "start each branch on a straight part of points")
        i, prm, v, L = hit
        bdir = (bp[1] - j)
        if bdir.Length < 1e-6:
            _fail("branch has zero length", "give a second point away from the run")
        bdir.normalize()
        if abs(bdir.dot(v)) > 1e-3:
            _fail("branch must leave the run at 90 deg", "make the branch's first segment square to the main pipe")
        cuts.setdefault(i, []).append((prm, half))
        body = Part.makeCylinder(ro, 2 * half, j - v * half, v).fuse(Part.makeCylinder(ro, half, j, bdir))
        body = body.cut(Part.makeCylinder(ri, 2 * half + 0.02, j - v * (half + 0.01), v)).cut(
            Part.makeCylinder(ri, half + 0.01, j, bdir))
        tees.append(body.removeSplitter())
        bp[0] = j + bdir * half
    pieces, elbows = _run(pts, ro, ri, R, cuts)
    for bp in runs:
        p2, e2 = _run(bp, ro, ri, R)
        pieces += p2
        elbows += e2
    objs = []
    for lab, shapes in (("pipe", pieces), ("elbow", elbows), ("tee", tees)):
        for n, s in enumerate(shapes):
            o = d.addObject("Part::Feature", "Pipe")
            o.Shape = s
            o.Label = "%s %d" % (lab, n + 1)
            _color(o, (0.75, 0.75, 0.78) if lab == "pipe" else (0.55, 0.57, 0.6))
            objs.append(o)
    g = _group(d, name, "Pipe run", objs)
    total = sum(p.Volume for p in pieces) / (math.pi * (ro * ro - ri * ri)) + sum(
        e.Volume for e in elbows) / (math.pi * (ro * ro - ri * ri))
    return {"id": g.Label, "pipes": len(pieces), "elbows": len(elbows), "tees": len(tees),
            "summary": "pipe run %s: %s (OD %s, wall %s), %d straight pieces, %d elbows (R %s), %d tees, %s of pipe" % (
                g.Label, key if key in tab else "custom", fl(od), fl(wt), len(pieces), len(elbows), fl(R), len(tees),
                fl(total))}


# ---------------------------------------------------------------------------------------------------- cables
DOCS["cable_run"] = {
    "points": "route 'x,y,z; x,y,z; ...' of the conduit (bends at corners)",
    "conduit": "conduit outside diameter (units ok, default 20mm); 0 = bare cable, no conduit",
    "wires": "number of wires inside (default 3: L, N, PE coloured brown, blue, green-yellow)",
    "wire_diameter": "wire diameter incl. insulation (default 3.5mm)",
    "boxes": "where junction/switch boxes go: ends (default), none, or points 'x,y,z; x,y,z'",
    "box_size": "box W x H x D (default 75x75x45mm)",
    "name": "group label (default Cable run)",
    "example": "cable_run points='0,0,300mm; 2m,0,300mm; 2m,0,1.2m' conduit=20mm wires=3 boxes=ends",
}


@tool("cable_run", "Electrical run: conduit along a route with bends, wires inside (L/N/PE colours) and junction "
      "boxes at the ends or given points. points='p; p; ...' [conduit=20mm] [wires=3] [boxes=ends|none|'p; p']")
def cable_run(points, conduit="20mm", wires=3, wire_diameter="3.5mm", boxes="ends", box_size="75x75x45mm",
              name=None):
    d = _doc()
    pts = _points(points)
    cd = _len(conduit, "conduit", positive=False)
    nw = _num(wires, "wires", 0, 12, integer=True)
    wd = _len(wire_diameter, "wire_diameter")
    if cd > 0 and nw and wd * (1 if nw == 1 else 2.2) > cd * 0.8:
        _fail("%d wires of %s do not fit a %s conduit" % (nw, fl(wd), fl(cd)), "use a bigger conduit or fewer wires")
    if cd <= 0 and nw == 0:
        _fail("nothing to draw: no conduit and no wires", "give conduit=20mm or wires=3")
    R = max(cd, wd * 2) * 3
    objs = []
    if cd > 0:
        pieces, bends = _run(pts, cd / 2, cd / 2 - max(1.0, cd * 0.08), R)
        sh = Part.makeCompound(pieces + bends)
        o = _feature(d, None, sh, "conduit")
        _color(o, (0.85, 0.85, 0.82))
        objs.append(o)
    cols = [((0.45, 0.25, 0.1), "L"), ((0.1, 0.3, 0.8), "N"), ((0.3, 0.7, 0.2), "PE"), ((0.1, 0.1, 0.1), "L2"),
            ((0.5, 0.5, 0.5), "L3")]
    wire_len = 0.0
    if nw:
        u0 = (pts[1] - pts[0]).normalize()
        side = _perp(u0)
        up = u0.cross(side)
        ring = 0 if nw == 1 else wd * 0.6
        for k in range(nw):
            a = 2 * math.pi * k / nw
            off = side * (ring * math.cos(a)) + up * (ring * math.sin(a))
            wp = [p + off for p in pts]
            pieces, bends = _run(wp, wd / 2, 0, R)
            o = _feature(d, None, Part.makeCompound(pieces + bends), "wire %s" % cols[k % len(cols)][1])
            _color(o, cols[k % len(cols)][0])
            objs.append(o)
            wire_len += sum((b - a2).Length for a2, b in zip(wp, wp[1:]))
    bw = re.split(r"\s*[x*]\s*", str(box_size).strip().lower())
    unit = re.search(r"[a-z]+$", bw[-1])
    if len(bw) != 3:
        _fail("box_size must be WxHxD", "e.g. 75x75x45mm")
    W, H, D = [_len(x if re.search(r"[a-z]", x) else x + (unit.group(0) if unit else "mm"), "box_size") for x in bw]
    bmode = str(boxes).strip().lower()
    places = [] if bmode in ("none", "no", "false", "0") else (
        [(pts[0], (pts[0] - pts[1]).normalize()), (pts[-1], (pts[-1] - pts[-2]).normalize())] if bmode == "ends"
        else [(p, None) for p in _points(boxes)] if ";" in str(boxes) or "|" in str(boxes) else
        [(units.point(boxes), None)])
    nb = 0
    for p, out in places:
        b = Part.makeBox(W, D, H, Vector(-W / 2, -D / 2, -H / 2))
        b = b.cut(Part.makeBox(W - 4, D - 2, H - 4, Vector(-W / 2 + 2, -D / 2 + 2, -H / 2 + 2)))
        if out is not None:
            b.Placement = FreeCAD.Placement(p + out * (D / 2), FreeCAD.Rotation(Vector(0, 1, 0), out))
        else:
            b.translate(p)
        nb += 1
        o = _feature(d, None, b, "box %d" % nb)
        _color(o, (0.95, 0.95, 0.92))
        objs.append(o)
    g = _group(d, name, "Cable run", objs)
    run_len = sum((b - a).Length for a, b in zip(pts, pts[1:]))
    return {"id": g.Label, "length_mm": round(run_len, 1), "boxes": nb, "wires": nw,
            "summary": "cable run %s: %s route%s, %d wire%s (%s total), %d box%s" % (
                g.Label, fl(run_len), " in %s conduit" % fl(cd) if cd > 0 else "", nw, "" if nw == 1 else "s",
                fl(wire_len), nb, "" if nb == 1 else "es")}


# ---------------------------------------------------------------------------------------------------- laser box
DOCS["laser_box"] = {
    "width": "outside size along x (units ok)",
    "depth": "outside size along y",
    "height": "outside size along z",
    "thickness": "material thickness (default 3mm)",
    "finger": "finger width (default about 3 x thickness; counts are made odd so corners close)",
    "lid": "true = closed box with a top panel (default), false = open top",
    "kerf": "laser kerf; the flat parts grow by kerf/2 so joints stay tight (default 0)",
    "dxf": "DXF path for the flat parts (default next to the model / temp folder)",
    "at": "corner 'x,y,z' of the assembled box",
    "name": "group label (default Laser box)",
    "example": "laser_box width=200mm depth=150mm height=100mm thickness=3mm lid=false",
}


@tool("laser_box", "Finger-jointed laser-cut box: width depth height thickness=3mm [lid=true] [finger] [kerf]; "
      "builds the assembled panels plus flat cutting parts and a DXF")
def laser_box(width, depth, height, thickness="3mm", finger=None, lid=True, kerf=0, dxf=None, at=None, name=None):
    d = _doc()
    W, D, H, T = _len(width, "width"), _len(depth, "depth"), _len(height, "height"), _len(thickness, "thickness")
    if T * 6 > min(W, D, H):
        _fail("thickness %s is too big for a %s box" % (fl(T), fl(min(W, D, H))), "use thinner material or a "
                                                                                  "bigger box")
    fw = _len(finger, "finger") if finger else 3 * T
    if fw < T:
        _fail("finger %s is narrower than the material" % fl(fw), "use at least %s" % fl(T))
    k = _len(kerf, "kerf", positive=False) if kerf else 0.0
    has_lid = units.boolean(lid, "lid")
    p0 = units.point(at) if at is not None else Vector()
    slabs = {"bottom": Part.makeBox(W, D, T), "front": Part.makeBox(W, T, H), "back": Part.makeBox(W, T, H,
                                                                                                    Vector(0, D - T, 0)),
             "left": Part.makeBox(T, D, H), "right": Part.makeBox(T, D, H, Vector(W - T, 0, 0))}
    if has_lid:
        slabs["top"] = Part.makeBox(W, D, T, Vector(0, 0, H - T))
    names = list(slabs)
    rank = {"bottom": 0, "top": 0, "front": 1, "back": 1, "left": 2, "right": 2}
    cut = {n: [] for n in names}
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            ov = slabs[a].common(slabs[b])
            if ov.isNull() or ov.Volume < 1e-6:
                continue
            ob = ov.BoundBox
            ext = [ob.XLength, ob.YLength, ob.ZLength]
            ax = ext.index(max(ext))
            lo = [ob.XMin, ob.YMin, ob.ZMin][ax] + T
            hi = [ob.XMax, ob.YMax, ob.ZMax][ax] - T
            span = hi - lo
            nf = max(3, int(round(span / fw)))
            nf += (nf % 2 == 0)
            step = span / nf
            keep_a = rank[a] <= rank[b]
            for c in range(-1, nf + 1):
                s0 = lo + c * step if c >= 0 else lo - T
                s1 = lo + (c + 1) * step if c < nf else hi + T
                if c == -1 or c == nf:
                    owner = a if keep_a else b       # corner cubes stay with the higher-ranked panel
                else:
                    owner = a if (c % 2 == 0) == keep_a else b
                mn = [ob.XMin, ob.YMin, ob.ZMin]
                sz = [ob.XLength, ob.YLength, ob.ZLength]
                mn[ax], sz[ax] = s0, s1 - s0
                piece = Part.makeBox(sz[0], sz[1], sz[2], Vector(*mn))
                cut[b if owner == a else a].append(piece)
    panels = {}
    for n in names:
        s = slabs[n]
        for c in cut[n]:
            s = s.cut(c)
        panels[n] = s.removeSplitter()
    grp_objs, flats = [], []
    for n in names:
        sh = panels[n].copy()
        sh.translate(p0)
        o = _feature(d, None, sh, "%s panel" % n)
        _color(o, (0.86, 0.72, 0.52))
        grp_objs.append(o)
    x_off = 0.0
    lay_y = p0.y - max(W, D, H) - 30
    for n in names:
        s = panels[n].copy()
        bb = s.BoundBox
        ext = [bb.XLength, bb.YLength, bb.ZLength]
        thin = ext.index(min(ext))
        if thin == 1:
            s.rotate(Vector(), Vector(1, 0, 0), 90)
        elif thin == 0:
            s.rotate(Vector(), Vector(0, 1, 0), -90)
        bb = s.BoundBox
        s.translate(Vector(-bb.XMin, -bb.YMin, -bb.ZMin))
        f = max(s.Faces, key=lambda fc: fc.Area if abs(fc.normalAt(0, 0).z) > 0.99 and fc.CenterOfMass.z < 1e-6
                else 0)
        f = f.copy()
        if k:
            f = f.makeOffset2D(k / 2.0, join=2)
        f.translate(Vector(p0.x + x_off, lay_y, p0.z))
        flats.append((n, f))
        x_off += f.BoundBox.XLength + 10
    flat_objs = []
    for n, f in flats:
        o = _feature(d, None, f, "%s flat" % n)
        flat_objs.append(o)
    fg = _group(d, None, "Laser box flat parts", flat_objs)
    g = _group(d, name, "Laser box", grp_objs + [fg])
    path = _out(dxf, g.Label, ".dxf")
    edges = []
    for _n, f in flats:
        ff = f.copy()
        ff.translate(Vector(-p0.x, -lay_y, -p0.z))
        edges += ff.Edges
    _write_dxf(path, edges)
    sheet_w = x_off - 10
    sheet_h = max(f.BoundBox.YLength for _n, f in flats)
    return {"id": g.Label, "panels": len(names), "dxf": path,
            "summary": "%s box %s x %s x %s in %s material, %d finger-jointed panels (fingers ~%s); flat parts "
                       "need a %s x %s sheet; DXF %s" % (
                           "closed" if has_lid else "open", fl(W), fl(D), fl(H), fl(T), len(names), fl(fw),
                           fl(sheet_w), fl(sheet_h), path)}


# ---------------------------------------------------------------------------------------------------- cut list
DOCS["cut_list"] = {
    "panels": "parts as 'name:LxW[xT][*qty]; ...' e.g. 'side:720x560x18*2; shelf:764x540*3'; T defaults to the "
              "board thickness",
    "refs": "or solid labels (comma list): each part's two largest sizes become the panel, the smallest its "
            "thickness",
    "board": "stock board L x W x T (default 2440x1220x18mm)",
    "kerf": "saw blade width between parts (default 3mm)",
    "grain": "true = parts keep their length along the board length (no rotating)",
    "csv": "optional CSV path for the cut list",
    "name": "group label for the board layouts (default Cut list)",
    "example": "cut_list panels='side:720x560*2; top:800x560; shelf:764x540*3' board=2440x1220x18mm",
}


def _dims3(s, default_t, what):
    parts = re.split(r"\s*[x*]\s*", s.strip().lower())
    unit = re.search(r"[a-z]+$", parts[-1])
    vals = [_len(x if re.search(r"[a-z]", x) else x + (unit.group(0) if unit else "mm"), what) for x in parts]
    if len(vals) == 2:
        vals.append(default_t)
    if len(vals) != 3:
        _fail("%s must be LxW or LxWxT, got %r" % (what, s), "e.g. 720x560 or 720x560x18mm")
    return vals


@tool("cut_list", "Woodworking cut list: panels='name:LxW[xT][*qty]; ...' or refs=<solids>, board=2440x1220x18mm "
      "kerf=3mm -> parts packed onto boards (layouts drawn in the model), cut list with sizes and counts, boards "
      "needed, waste %")
def cut_list(panels=None, refs=None, board="2440x1220x18mm", kerf="3mm", grain=False, csv=None, name=None):
    d = _doc()
    BL, BW, BT = _dims3(str(board), 18.0, "board")
    kf = _len(kerf, "kerf", positive=False)
    keep_grain = units.boolean(grain, "grain")
    parts = []
    if panels:
        for tok in [t for t in str(panels).split(";") if t.strip()]:
            nm, _, spec = tok.partition(":")
            if not spec:
                nm, spec = "part %d" % (len(parts) + 1), nm
            qty = 1
            if "*" in spec:
                spec, q = spec.rsplit("*", 1)
                qty = _num(q, "qty", 1, 1000, integer=True)
            L, W, T = _dims3(spec, BT, "panel %s" % nm.strip())
            if W > L:
                L, W = W, L
            parts += [(nm.strip(), L, W, T)] * qty
    elif refs:
        for r in [x.strip() for x in str(refs).split(",") if x.strip()]:
            o = _solid(r)
            ext = sorted([o.Shape.BoundBox.XLength, o.Shape.BoundBox.YLength, o.Shape.BoundBox.ZLength])
            parts.append((o.Label, ext[2], ext[1], ext[0]))
    if not parts:
        _fail("no parts given", "panels='side:720x560*2; shelf:764x540' or refs=Side,Shelf")
    for nm, L, W, T in parts:
        fits = (L <= BL and W <= BW) or (not keep_grain and L <= BW and W <= BL)
        if not fits:
            _fail("%s (%s x %s) is bigger than the board %s x %s" % (nm, fl(L), fl(W), fl(BL), fl(BW)),
                  "use a bigger board or split the part")
        if abs(T - BT) > 0.01:
            _fail("%s is %s thick but the board is %s" % (nm, fl(T), fl(BT)), "list parts of each thickness "
                                                                              "separately with their own board")
    order = sorted(parts, key=lambda p: (-p[2], -p[1]))
    boards = []                                    # each: list of shelves [y, height, x_used, items]

    def place(p):
        nm, L, W, _T = p
        for bi, shelves in enumerate(boards):
            for sh in shelves:
                for (pl, pw, rot) in ((L, W, False), (W, L, True)):
                    if rot and keep_grain:
                        continue
                    if pw <= sh[1] + 1e-6 and sh[2] + pl <= BL + 1e-6:
                        sh[3].append((nm, sh[2], sh[0], pl, pw))
                        sh[2] += pl + kf
                        return
            y = (shelves[-1][0] + shelves[-1][1] + kf) if shelves else 0.0
            if y + W <= BW + 1e-6 and L <= BL + 1e-6:
                shelves.append([y, W, L + kf, [(nm, 0.0, y, L, W)]])
                return
            if not keep_grain and y + L <= BW + 1e-6 and W <= BL + 1e-6:
                shelves.append([y, L, W + kf, [(nm, 0.0, y, W, L)]])
                return
        boards.append([])
        place(p)
    for p in order:
        place(p)
    objs = []
    gap = BW * 0.15 + 100
    for bi, shelves in enumerate(boards):
        oy = -(bi + 1) * (BW + gap)
        b = Part.makePlane(BL, BW, Vector(0, oy, 0))
        bo = _feature(d, None, b, "board %d" % (bi + 1))
        _color(bo, (0.93, 0.88, 0.78))
        objs.append(bo)
        for sh in shelves:
            for (nm, x, y, pl, pw) in sh[3]:
                f = Part.makePlane(pl, pw, Vector(x, oy + y, 0.5))
                po = _feature(d, None, f, "%s %gx%g" % (nm, round(pl, 1), round(pw, 1)))
                _color(po, (0.78, 0.6, 0.38))
                objs.append(po)
    g = _group(d, name, "Cut list", objs)
    rows = {}
    for nm, L, W, T in parts:
        k = (nm, round(L, 1), round(W, 1), round(T, 1))
        rows[k] = rows.get(k, 0) + 1
    used = sum(L * W for _n, L, W, _t in parts)
    waste = 100.0 * (1 - used / (len(boards) * BL * BW))
    table = [{"part": k[0], "length": k[1], "width": k[2], "thickness": k[3], "qty": q} for k, q in rows.items()]
    res = {"id": g.Label, "boards": len(boards), "waste_pct": round(waste, 1), "cut_list": table[:40],
           "summary": "%d parts (%d different) from %d board%s %s x %s x %s, kerf %s, %.0f%% waste: %s" % (
               len(parts), len(rows), len(boards), "" if len(boards) == 1 else "s", fl(BL), fl(BW), fl(BT), fl(kf),
               waste, "; ".join("%d x %s %gx%g" % (q, k[0], k[1], k[2]) for k, q in list(rows.items())[:10]))}
    if csv:
        p = _out(csv, g.Label, ".csv")
        with open(p, "w") as fh:
            fh.write("part,length_mm,width_mm,thickness_mm,qty\n")
            for t in table:
                fh.write('"%s",%g,%g,%g,%d\n' % (t["part"].replace('"', "'"), t["length"], t["width"],
                                                  t["thickness"], t["qty"]))
        res["csv"] = p
    return res
