"""Orbit tool (SketchUp O): left-drag turns the camera around the selection or view centre."""
import math

from PySide import QtCore

_state = {"on": False}
RAD_PER_PX = 0.01
MIN_EL, MAX_EL = math.radians(-89.5), math.radians(10)  # looking down .. slightly from below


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


def _rot(v, axis, ang):
    c, s = math.cos(ang), math.sin(ang)
    d = sum(a * b for a, b in zip(axis, v))
    x = (axis[1] * v[2] - axis[2] * v[1], axis[2] * v[0] - axis[0] * v[2], axis[0] * v[1] - axis[1] * v[0])
    return tuple(v[i] * c + x[i] * s + axis[i] * d * (1 - c) for i in range(3))


def orbit_camera(view, dx, dy, center):
    """Turntable: yaw about world Z, pitch about the horizontal right axis (elevation clamped), both through `center`."""
    from pivy import coin
    cam = view.getCameraNode()
    pos, q = cam.position.getValue(), cam.orientation.getValue()
    rel = (pos[0] - center[0], pos[1] - center[1], pos[2] - center[2])
    r, u, f = (tuple(q.multVec(_vec(*a))) for a in ((1, 0, 0), (0, 1, 0), (0, 0, -1)))
    z = (0, 0, 1)
    ya = -dx * RAD_PER_PX
    rel, r, u, f = (_rot(v, z, ya) for v in (rel, r, u, f))
    el = math.asin(max(-1.0, min(1.0, f[2])))
    delta = max(MIN_EL, min(MAX_EL, el + dy * RAD_PER_PX)) - el
    h = math.hypot(r[0], r[1])
    if h > 1e-6 and abs(delta) > 1e-9:
        ax = (r[0] / h, r[1] / h, 0.0)
        rel, u, f = (_rot(v, ax, delta) for v in (rel, u, f))
    m = coin.SbMatrix(r[0], r[1], r[2], 0, u[0], u[1], u[2], 0, -f[0], -f[1], -f[2], 0, 0, 0, 0, 1)
    nq = coin.SbRotation()
    nq.setValue(m)
    cam.position.setValue(center[0] + rel[0], center[1] + rel[1], center[2] + rel[2])
    cam.orientation.setValue(nq)
    return math.degrees(math.asin(max(-1.0, min(1.0, f[2]))))
