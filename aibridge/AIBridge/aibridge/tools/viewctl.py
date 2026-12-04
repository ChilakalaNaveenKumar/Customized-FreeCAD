"""focus: steer the user's own 3D view - face-on to a sheet or part, zoomed so it fills the screen."""
import FreeCAD

from ..registry import ToolFailed, tool
from .observe import _frame, _resolve

VIEWS = {"top": "viewTop", "front": "viewFront", "rear": "viewRear", "left": "viewLeft", "right": "viewRight",
         "iso": "viewIsometric", "bottom": "viewBottom", "dimetric": "viewDimetric", "trimetric": "viewTrimetric"}


def check_view(view):
    v = str(view).strip().lower()
    if v not in VIEWS:
        raise ToolFailed("unknown view %r" % view, "views: " + ", ".join(VIEWS))
    return v


def zoom_camera(cam, z):
    """Bring the camera z times closer: smaller height (orthographic) or a shorter walk to the focal point."""
    if z <= 0 or z == 1.0:
        return
    if hasattr(cam, "height"):
        cam.height.setValue(cam.height.getValue() / z)
        return
    from pivy import coin
    pos = cam.position.getValue()
    look = cam.orientation.getValue().multVec(coin.SbVec3f(0, 0, -1))
    fd = cam.focalDistance.getValue()
    target = pos + look * fd
    cam.position.setValue(target - look * (fd / z))
    cam.focalDistance.setValue(fd / z)


@tool("focus", "Point the USER'S view at something and zoom so it fills the screen: target = labels (a part, a "
      "sheet group, a component), view = top (face-on for drawings and circuits), front, rear, left, right, bottom, "
      "iso, dimetric, trimetric; zoom = extra factor (2 = twice as close). For an area or a point use focus_area", mutates=False)
def focus(target, view="top", zoom=1.0):
    view = check_view(view)
    z = float(zoom)
    if z <= 0:
        raise ToolFailed("zoom must be above 0", "e.g. zoom=2 for twice as close, 0.5 for further away")
    d = FreeCAD.ActiveDocument
    if d is None:
        raise ToolFailed("no document open")
    objs = _resolve(d, target)
    if not objs:
        raise ToolFailed("nothing called %r" % target)
    if not FreeCAD.GuiUp:
        raise ToolFailed("needs the FreeCAD window", "the user's view only exists in the app; use look for a picture")
    import FreeCADGui as Gui
    expanded = []
    for o in objs:  # a sheet or folder: its contents
        expanded += list(getattr(o, "Group", []) or []) if o.TypeId == "App::DocumentObjectGroup" else [o]
    v = Gui.ActiveDocument.ActiveView
    if v.getCameraType() != "Orthographic" and view == "top":
        v.setCameraType("Orthographic")
    getattr(v, VIEWS[view])()
    w, h = v.getSize()
    _frame(v, expanded, w / float(max(h, 1)))
    zoom_camera(v.getCameraNode(), z)
    return {"summary": "the user's view now shows %s %s-on, zoom %gx" % (", ".join(o.Label for o in objs[:3]),
                                                                          view, z)}
