"""Window / crossing selection driven by projecting object geometry to the viewport."""
import FreeCAD
import FreeCADGui as Gui

from . import geometry, projection


def pick(view, p0, p1, add=False, doc=None):
    """Select by rectangle given two viewport points. Left-to-right = window, right-to-left = crossing."""
    doc = doc or FreeCAD.ActiveDocument
    crossing = p1[0] < p0[0]
    rect = geometry.norm_rect(p0, p1)

    def to_screen(v):
        p = view.getPointOnViewport(v)
        return (float(p[0]), float(p[1]))

    polys = {}
    for o in projection.visible_objects(doc):
        try:
            polys[o.Name] = projection.object_polylines(o, to_screen)
        except Exception:
            continue
    names = geometry.select(polys, rect, crossing)
    if not add:
        Gui.Selection.clearSelection()
    for n in names:
        Gui.Selection.addSelection(doc.Name, n)
    return names, crossing
