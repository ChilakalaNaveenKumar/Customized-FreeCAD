"""Orbit tool (SketchUp O): left-drag turns the camera around the selection or view centre."""
import math

from PySide import QtCore

_state = {"on": False}
RAD_PER_PX = 0.01


def is_on():
    return _state["on"]


def set_on(flag):
    _state["on"] = bool(flag)
    from . import pan, viewhook
    if flag and pan.is_on():
        pan.set_on(False)
    viewhook.set_cursor(QtCore.Qt.SizeAllCursor if flag else None)


def toggle():
    set_on(not _state["on"])


def selection_center():
    """Centre of the selected objects' bounding boxes, or None."""
    import FreeCAD
    import FreeCADGui as Gui
    box = None
    for o in Gui.Selection.getSelection():
        shape = getattr(o, "Shape", None)
        if shape is None or shape.isNull():
            continue
        if hasattr(o, "getGlobalPlacement") and not o.isDerivedFrom("App::Part"):
            shape = shape.copy()
            shape.Placement = o.getGlobalPlacement()
        if box is None:
            box = FreeCAD.BoundBox(shape.BoundBox)
        else:
            box.add(shape.BoundBox)
    return None if box is None or not box.isValid() else box.Center


def pivot(view):
    """Orbit centre as (x, y, z): selection centre, else the point the camera looks at."""
    c = selection_center()
    if c is not None:
        return (c.x, c.y, c.z)
    cam = view.getCameraNode()
    p = cam.position.getValue()
    f = cam.orientation.getValue().multVec(_vec(0, 0, -1)) * cam.focalDistance.getValue()
    return (p[0] + f[0], p[1] + f[1], p[2] + f[2])


def _vec(x, y, z):
    from pivy import coin
    return coin.SbVec3f(x, y, z)


def orbit_camera(view, dx, dy, center):
    """(Coin: a*b applies a first.) Yaw about world Z and pitch about the camera's right axis, both through `center`."""
    from pivy import coin
    cam = view.getCameraNode()
    c = _vec(*center)
    pos, q = cam.position.getValue(), cam.orientation.getValue()
    yaw = coin.SbRotation(_vec(0, 0, 1), -dx * RAD_PER_PX)
    q2 = q * yaw
    right = q2.multVec(_vec(1, 0, 0))
    pitch = coin.SbRotation(right, dy * RAD_PER_PX)
    q3 = q2 * pitch
    if q3.multVec(_vec(0, 1, 0))[2] < -1e-6:
        pitch, q3 = coin.SbRotation(_vec(0, 0, 1), 0), q2
    rel = pos - c
    rel = pitch.multVec(yaw.multVec(rel))
    cam.position.setValue(c + rel)
    cam.orientation.setValue(q3)
    return math.degrees(math.asin(max(-1.0, min(1.0, q3.multVec(_vec(0, 0, -1))[2]))))
