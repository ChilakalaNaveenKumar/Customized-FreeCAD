"""SE: a plan-cut section plane at 4 ft / 1.2 m through all BIM objects (or the selection), sized to the model."""
import FreeCAD

NOT_CUT = {"SectionPlane", "Space", "BuildingPart", "Building", "Floor", "Site", "Project", "Axis", "AxisSystem",
           "Grid", "Layer", "LayerContainer"}


def _type(o):
    from draftutils import utils
    return utils.get_type(o)


def bim_objects(doc):
    """Solid BIM objects (walls, slabs, roofs, stairs, windows ...); containers and annotations are left out."""
    out = []
    for o in doc.Objects:
        if getattr(o, "IfcType", None) is None or _type(o) in NOT_CUT:
            continue
        sh = getattr(o, "Shape", None)
        if sh is not None and not sh.isNull() and sh.Solids:
            out.append(o)
    return out


def imperial():
    us = FreeCAD.Units.Quantity(1000.0, FreeCAD.Units.Length).UserString
    return any(u in us for u in ("'", '"', "ft", "in"))


def cut_height():
    return 1219.2 if imperial() else 1200.0  # 4 ft / 1.2 m above the floor


def floor_z(objs, box):
    walls = [o.Shape.BoundBox.ZMin for o in objs if _type(o) == "Wall"]
    return min(walls) if walls else box.ZMin


def plan_cut(doc, objs=None):
    """Section plane over `objs` (default: every BIM object); horizontal cut unless the working plane is vertical."""
    import Arch
    from WorkingPlane import get_working_plane
    objs = list(objs or bim_objects(doc))
    box = FreeCAD.BoundBox()
    for o in objs:
        sh = getattr(o, "Shape", None)
        if sh is not None and not sh.isNull():
            box.add(sh.BoundBox)
    if not objs or not box.isValid():
        raise ValueError("nothing to cut: draw walls / slabs first, or select objects")
    plan = abs(get_working_plane(update=False).axis.z) > 0.99
    doc.openTransaction("Section plane")
    try:
        s = Arch.makeSectionPlane(objs)
        if plan:
            z = floor_z(objs, box) + cut_height()
            s.Placement = FreeCAD.Placement(FreeCAD.Vector(box.Center.x, box.Center.y, z), FreeCAD.Rotation())
            if FreeCAD.GuiUp:
                m = max(500.0, 0.1 * max(box.XLength, box.YLength))
                s.ViewObject.DisplayLength = box.XLength + m
                s.ViewObject.DisplayHeight = box.YLength + m
        doc.recompute()
    finally:
        doc.commitTransaction()
    return s, plan


def run():
    import FreeCADGui as Gui
    from . import runner
    doc = FreeCAD.ActiveDocument
    if doc is None:
        return
    sel = Gui.Selection.getSelection()
    try:
        s, plan = plan_cut(doc, sel or None)
    except ValueError as ex:
        runner.tell("Section plane: %s" % ex)
        return
    what = "%d selected object(s)" % len(sel) if sel else "all %d BIM objects" % len(s.Objects)
    where = "plan cut at %s above the floor" % FreeCAD.Units.Quantity(cut_height(), FreeCAD.Units.Length).UserString \
        if plan else "on the working plane"
    runner.tell("Section plane: %s through %s. Change Objects / Placement in Properties." % (where, what))
