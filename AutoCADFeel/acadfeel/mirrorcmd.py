"""AutoCAD MIRROR: Draft_Mirror picks the line; the result is an independent object and the source stays (Erase? N)."""
import FreeCAD

QUESTION = "Mirror: Erase source objects? [Yes/No] <No>"
_s = {"cmd": None}


def hook(on_points):
    """Make the running Draft_Mirror hand its two points to `on_points(names, p1, p2, axis)` instead of committing."""
    c = getattr(FreeCAD, "activeDraftCommand", None)
    if getattr(c, "featureName", None) != "Mirror":
        return False

    def mirror(p1, p2, copy=False):
        names = [o.Name for o in (getattr(c, "sel", None) or [])]
        on_points(names, FreeCAD.Vector(p1), FreeCAD.Vector(p2), FreeCAD.Vector(c.wp.axis))
    c.mirror = mirror
    _s["cmd"] = c
    return True


def unhook():
    # the Draft command object is shared with the ribbon button: drop the patch once Mirror has ended
    c = _s["cmd"]
    if c is not None and getattr(FreeCAD, "activeDraftCommand", None) is not c:
        c.__dict__.pop("mirror", None)
        _s["cmd"] = None


def answer(text):
    """True = erase, False = keep, None = not a Yes/No answer."""
    t = (text or "").strip().upper()
    if t in ("", "N", "NO"):
        return False
    if t in ("Y", "YES"):
        return True
    return None


def _rebuild(doc, src, shp):
    import Part
    if shp.Solids or shp.Shells or not shp.Edges:
        o = doc.addObject("Part::Feature", "Mirror")
        o.Shape = shp
        return [o]
    from draftfunctions.draftify import draftify_shape
    out = []
    for cluster in Part.sortEdges(shp.Edges):
        w = Part.Wire(cluster)
        o = draftify_shape(w)  # Draft line / wire / circle / arc
        if o is None:
            o = doc.addObject("Part::Feature", "Mirror")
            o.Shape = w
        out.append(o)
    return out


def apply(doc, names, p1, p2, axis, erase=False):
    """Mirror the named objects about the line p1-p2 (in the plane with normal `axis`) in one undo step."""
    norm = (p2 - p1).cross(axis)
    if norm.Length < 1e-9:
        raise ValueError("the two mirror points are the same")
    norm.normalize()
    from draftutils import gui_utils
    made, skipped = [], []
    doc.openTransaction("Mirror")
    try:
        for n in names:
            src = doc.getObject(n)
            shape = getattr(src, "Shape", None)
            if shape is None or shape.isNull():
                skipped.append(n)
                continue
            new = _rebuild(doc, src, shape.mirror(p1, norm))
            for o in new:
                o.Label = src.Label + " (mirrored)"
                gui_utils.format_object(o, src)
                _same_parents(src, o)
            made += new
        for n in names if erase else ():
            if n not in skipped:
                doc.removeObject(n)
        doc.recompute()
    finally:
        doc.commitTransaction()
    return made, skipped


def _same_parents(src, o):
    # same layer and same group / level as the source
    from draftutils import utils
    for par in src.InList:
        try:
            if src in getattr(par, "Group", []):
                if utils.get_type(par) == "Layer":
                    par.Proxy.addObject(par, o)
                else:
                    par.addObject(o)
        except Exception:
            pass
