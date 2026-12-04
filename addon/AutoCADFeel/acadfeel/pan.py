"""Hand tool: left-drag pans the camera while active."""
from PySide import QtCore

_state = {"on": False}


def is_on():
    return _state["on"]


def set_on(flag):
    _state["on"] = bool(flag)
    from . import viewhook
    viewhook.set_cursor(QtCore.Qt.OpenHandCursor if flag else None)


def toggle():
    set_on(not _state["on"])


def pan_camera(view, dx, dy):
    """Shift the camera so scene content follows a drag of (dx, dy) device pixels."""
    from pivy import coin
    cam = view.getCameraNode()
    w, h = view.getSize()
    if cam.getTypeId() == coin.SoOrthographicCamera.getClassTypeId():
        upp = cam.height.getValue() / float(h)
    else:
        import math
        upp = 2.0 * cam.focalDistance.getValue() * math.tan(cam.heightAngle.getValue() / 2.0) / float(h)
    rot = cam.orientation.getValue()
    right = rot.multVec(coin.SbVec3f(1, 0, 0))
    up = rot.multVec(coin.SbVec3f(0, 1, 0))
    pos = cam.position.getValue()
    cam.position.setValue(pos - right * (dx * upp) - up * (dy * upp))


def exit_on_escape():
    """Esc leaves the hand tool; returns True when it was on."""
    if _state["on"]:
        set_on(False)
        return True
    return False
