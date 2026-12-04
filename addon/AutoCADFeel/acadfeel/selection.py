"""Window / crossing selection driven by projecting object geometry to the viewport."""
import FreeCAD
import FreeCADGui as Gui

from . import geometry, projection


def pick(view, p0, p1, add=False, doc=None, remove=False):
    """Box select from two viewport points: L->R strict window, R->L crossing; add / remove edit the set."""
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
    if remove:
        for n in names:
            Gui.Selection.removeSelection(doc.Name, n)
        return names, crossing
    if not add:
        Gui.Selection.clearSelection()
    for n in names:
        Gui.Selection.addSelection(doc.Name, n)
    return names, crossing


def remove_at(view, pos):
    """Shift+click: drop the object under pos (viewport pixels) from the selection."""
    info = view.getObjectInfo((int(pos[0]), int(pos[1])))
    if not info:
        return None
    for s in Gui.Selection.getSelectionEx(info["Document"]):
        if s.Object.Name == info["Object"]:
            Gui.Selection.removeSelection(s.Object)
            for sub in s.SubElementNames:
                Gui.Selection.removeSelection(s.Object, sub)
    return info["Object"]
