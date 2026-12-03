"""focus: steer the user's own 3D view - face-on to a sheet or part, zoomed so it fills the screen."""
import FreeCAD

from ..registry import ToolFailed, tool
from .observe import _frame, _resolve


@tool("focus", "Point the USER'S view at something and zoom so it fills the screen: target = labels (a part, a "
      "sheet group, a component), view = top (face-on for drawings and circuits), front, iso...; zoom = extra factor "
      "(2 = twice as close); text = also frame the texts near it", mutates=False)
def focus(target, view="top", zoom=1.0):
    if not FreeCAD.GuiUp:
        raise ToolFailed("needs the FreeCAD window")
    import FreeCADGui as Gui
    d = FreeCAD.ActiveDocument
    if d is None:
        raise ToolFailed("no document open")
    objs = _resolve(d, target)
    if not objs:
        raise ToolFailed("nothing called %r" % target)
    expanded = []
    for o in objs:  # a sheet or folder: its contents
        expanded += list(getattr(o, "Group", []) or []) if o.TypeId == "App::DocumentObjectGroup" else [o]
    v = Gui.ActiveDocument.ActiveView
    if v.getCameraType() != "Orthographic" and view == "top":
        v.setCameraType("Orthographic")
    getattr(v, {"top": "viewTop", "front": "viewFront", "rear": "viewRear", "left": "viewLeft", "right": "viewRight",
                "iso": "viewIsometric"}.get(str(view), "viewTop"))()
    w, h = v.getSize()
    _frame(v, expanded, w / float(max(h, 1)))
    cam = v.getCameraNode()
    z = float(zoom)
    if z > 0 and z != 1.0:
        if hasattr(cam, "height"):
            cam.height.setValue(cam.height.getValue() / z)
        else:
            cam.position.setValue(*(cam.position.getValue() * 1.0))
    return {"summary": "the user's view now shows %s %s-on, zoom %gx" % (", ".join(o.Label for o in objs[:3]),
                                                                          view, z)}
