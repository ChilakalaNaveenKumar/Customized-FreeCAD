"""Project FreeCAD object geometry to viewport pixels as polylines."""
import FreeCAD

MAX_POINTS = 48


def _edge_points(edge):
    curve = getattr(edge, "Curve", None)
    if curve is not None and curve.TypeId == "Part::GeomLine":
        return [v.Point for v in edge.Vertexes]
    n = MAX_POINTS if edge.Length > 0 else 2
    try:
        return edge.discretize(Number=n)
    except Exception:
        return [v.Point for v in edge.Vertexes]


def object_polylines(obj, to_screen):
    shape = getattr(obj, "Shape", None)
    if shape is not None and not shape.isNull():
        if obj.isDerivedFrom("App::Part") or not hasattr(obj, "getGlobalPlacement"):
            pass
        else:
            shape = shape.copy()
            shape.Placement = obj.getGlobalPlacement()
        polys = [[to_screen(p) for p in _edge_points(e)] for e in shape.Edges]
        if not polys and shape.Vertexes:
            polys = [[to_screen(v.Point)] for v in shape.Vertexes]
        return polys
    kind = getattr(getattr(obj, "Proxy", None), "Type", "")
    if kind in ("Text", "Label", "DimensionAnnotation") and hasattr(obj, "Placement"):
        pos = getattr(obj, "Position", None) or obj.Placement.Base
        return [[to_screen(FreeCAD.Vector(pos))]]
    return []


def visible_objects(doc):
    import FreeCADGui as Gui
    gdoc = Gui.getDocument(doc.Name)
    out = []
    for o in doc.Objects:
        vo = getattr(o, "ViewObject", None) or gdoc.getObject(o.Name)
        if vo is None or not getattr(vo, "Visibility", False):
            continue
        if o.isDerivedFrom("App::DocumentObjectGroup") or o.isDerivedFrom("App::Origin"):
            continue
        out.append(o)
    return out
