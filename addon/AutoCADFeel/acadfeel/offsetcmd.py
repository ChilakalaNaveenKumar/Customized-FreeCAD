"""AutoCAD OFFSET on top of Draft_Offset: typed distance is kept, then one click (or typed point) picks the side."""
import FreeCAD

from . import coords

_s = {"on": False, "dist": None, "wrapped": False}


def _cmd():
    c = getattr(FreeCAD, "activeDraftCommand", None)
    return c if getattr(c, "featureName", None) == "Offset" else None


def fmt(mm):
    try:
        return FreeCAD.Units.Quantity(mm, FreeCAD.Units.Length).UserString
    except Exception:
        return "%g mm" % mm


def tick():
    """Track the running Draft Offset (from any launcher); returns it or None."""
    c = _cmd()
    if c is None:
        if _s["on"]:
            _s.update(on=False, dist=None, wrapped=False)
        return None
    if not _s["on"]:
        _s.update(on=True, dist=None, wrapped=False)
    if getattr(c, "running", False) and not _s["wrapped"] and getattr(c, "call", None) is not None:
        _wrap(c)
        _s["wrapped"] = True
        try:
            c.ui.isCopy.setChecked(True)  # AutoCAD OFFSET always makes a copy
        except Exception:
            pass
    return c


def _wrap(c):
    # route the side click through numericRadius when a distance was typed, so Draft offsets by that distance
    orig = c.action

    def action(arg):
        if (_s["dist"] is not None and arg.get("Type") == "SoMouseButtonEvent" and arg.get("State") == "DOWN"
                and arg.get("Button") == "BUTTON1" and c.dvec):
            c.numericRadius(_s["dist"])
            return
        orig(arg)
    c.view.removeEventCallback("SoEvent", c.call)
    c.call = c.view.addEventCallback("SoEvent", action)


def prompt():
    """(text, options) for the command line, or None when no Offset runs."""
    c = _cmd()
    if c is None:
        return None
    d = _s["dist"]
    if not getattr(c, "running", False):
        return ("Select object to offset (distance %s)" % fmt(d) if d is not None
                else "Specify offset distance, or select object to offset", ())
    if d is None:
        return ("Specify offset distance, or click the side (through point)", ())
    return ("Specify point on side to offset (distance %s)" % fmt(d), ())


def side_vector(shape, p):
    """(unit offset vector for the first edge, in Draft offsetWire's convention, towards p's side; p's distance)."""
    import DraftGeomUtils
    import Part
    face_in = shape.ShapeType == "Face"  # offsetWire takes the face's outer wire and the face's normal
    edges = Part.__sortEdges__(shape.OuterWire.Edges if face_in else shape.Wires[0].Edges if shape.Wires else shape.Edges)
    wire = Part.Wire(edges)
    norm = DraftGeomUtils.get_normal(shape if face_in else wire) or FreeCAD.Vector(0, 0, 1)
    e = edges[0]
    v0 = (e.tangentAt(e.FirstParameter) if isinstance(e.Curve, (Part.Circle, Part.Ellipse)) else DraftGeomUtils.vec(e)).cross(norm)
    v0.normalize()
    pp = p - norm * (p - wire.Vertexes[0].Point).dot(norm)  # onto the wire's plane
    dist = wire.distToShape(Part.Vertex(pp))[0]
    if dist < 1e-9:
        return None, 0.0
    if wire.isClosed():
        # closed: inside / outside of the outline decides, as AutoCAD does
        face = Part.Face(wire)
        mid = e.valueAt((e.FirstParameter + e.LastParameter) / 2)
        v0_in = face.isInside(mid + v0 * max(1e-3, 1e-4 * e.Length), 1e-9, True)
        return (v0 if v0_in == face.isInside(pp, 1e-9, True) else v0.negative()), dist
    # open: side of the nearest segment, normals summed where the nearest point is a corner
    pts = wire.discretize(Deflection=0.1)
    best, near = None, []
    for i in range(len(pts) - 1):
        seg = Part.LineSegment(pts[i], pts[i + 1]).toShape()
        dd, pairs, _ = seg.distToShape(Part.Vertex(pp))
        if best is None or dd < best - 1e-6:
            best, near = dd, [(i, pairs[0][0])]
        elif abs(dd - best) <= 1e-6:
            near.append((i, pairs[0][0]))
    n = FreeCAD.Vector()
    for i, _q in near:
        t = pts[i + 1] - pts[i]
        n += t.cross(norm).normalize()
    side = 1 if (pp - near[0][1]).dot(n) > 0 else -1
    if (pts[1] - pts[0]).cross(norm).dot(v0) < 0:
        side = -side  # sorted first edge runs against the wire direction
    return (v0 if side > 0 else v0.negative()), dist


def side_from_point(c, p):
    """Set Draft's offset direction towards point `p`; returns p's distance or None."""
    import DraftGeomUtils
    import DraftVecUtils
    c.point = p
    if c.mode == "Circle":
        r = p.sub(c.center).Length
        c.dvec = r
        c.ghost.setRadius(r)
        return abs(r - c.shape.Edges[0].Curve.Radius)
    if c.mode == "BSpline":
        dist = DraftGeomUtils.findPerpendicular(p, c.shape.Edges)
        if not dist:
            return None
        d, axis = dist[0].negative(), c.wp.axis
        e = c.shape.Edges[0]
        base = DraftGeomUtils.getTangent(e, p)
        c.npts = []
        for q in c.sel.Points:
            a = -DraftVecUtils.angle(DraftGeomUtils.getTangent(e, q), base, axis)
            c.dvec = DraftVecUtils.rotate(d, a, axis)
            c.npts.append(q.add(c.dvec))
        return dist[0].Length
    v, dist = side_vector(c.shape, p)
    if v is None:
        return None
    c.dvec = v * dist
    c.constrainSeg = None
    return dist


def handle(text):
    """Command-line input while Offset runs: a distance, T(hrough) or a side point. Message, or None if not ours."""
    c = tick()
    if c is None:
        return None
    t = text.strip()
    if t.upper() in ("T", "THROUGH"):
        _s["dist"] = None
        return "offset through a point"
    p = coords.parse(t)
    if p is None:
        return None
    rel, vals = p
    if len(vals) == 1:
        if vals[0] <= 0:
            raise ValueError("offset distance must be above 0")
        _s["dist"] = vals[0]
        return "offset distance %s" % fmt(vals[0])
    if not getattr(c, "running", False):
        raise ValueError("select the object to offset first (click it)")
    if rel:
        raise ValueError("type the side point as absolute x,y (or click the side)")
    z = vals[2] if len(vals) > 2 else c.shape.BoundBox.ZMin
    through = side_from_point(c, FreeCAD.Vector(vals[0], vals[1], z))
    if through is None or through < 1e-6:
        raise ValueError("that point is not beside the object; click the side instead")
    d = _s["dist"] if _s["dist"] is not None else through
    c.numericRadius(d)
    return "offset %s towards %.0f,%.0f" % (fmt(d), vals[0], vals[1])
