"""Idle clutter while the ribbon is on: empty Tasks header, BIM dock, BIM status icons, tiny new-document zoom."""
import time

import FreeCADGui as Gui
from PySide import QtWidgets

from . import finish

_s = {"hidden": [], "zoomed": set(), "until": time.time() + 6.0}
HIDE_DOCKS = ("BIM",)
HIDE_TOOLBARS = ("BIMStatusWidget",)
NEW_DOC_HEIGHT = 20000.0  # mm visible in a fresh plan view, like an architectural sheet


def _docks(mw, title):
    if title == "Tasks":
        from .. import pulse
        cached = pulse.tasks_docks()
        if cached is not None:
            return cached
    return [d for d in mw.findChildren(QtWidgets.QDockWidget) if d.windowTitle() == title]


def apply(mw):
    for t in HIDE_DOCKS:
        for d in _docks(mw, t):
            if d.isVisible():
                d.setVisible(False)
                _s["hidden"].append(d)
    for tb in mw.findChildren(QtWidgets.QToolBar):
        if tb.objectName() in HIDE_TOOLBARS and tb.isVisible():
            tb.setVisible(False)
            _s["hidden"].append(tb)


def undo(mw):
    for w in _s["hidden"]:
        try:
            w.setVisible(True)
        except RuntimeError:
            pass
    _s["hidden"] = []
    for d in _docks(mw, "Tasks"):
        d.setVisible(True)


def _fresh_zoom():
    gdoc = Gui.ActiveDocument
    if gdoc is None or gdoc.Document.Name in _s["zoomed"]:
        return
    _s["zoomed"].add(gdoc.Document.Name)
    if gdoc.Document.Objects:
        return
    try:
        cam = gdoc.ActiveView.getCameraNode()
        if hasattr(cam, "height"):
            cam.height.setValue(NEW_DOC_HEIGHT)
    except Exception:
        pass


def _busy():
    # any task dialog, Draft/BIM command, or object in edit (e.g. double-clicked sketch) needs the panel
    try:
        gdoc = Gui.ActiveDocument
        return finish.active() or bool(Gui.Control.activeDialog()) or (gdoc is not None and gdoc.getInEdit() is not None)
    except Exception:
        return True


def request_hide():
    """Hide the idle Tasks dock whenever FreeCAD shows it during the next ~6 s (workbench load)."""
    _s["until"] = time.time() + 6.0


def tick(mw):
    # Tasks is shown when busy; hidden on busy->idle and only inside the short window after a workbench switch
    busy = _busy()
    was = _s.get("busy")
    _s["busy"] = busy
    if busy:
        _s["until"] = 0.0
    pending = time.time() < _s["until"]
    edge = bool(was) and not busy
    for d in _docks(mw, "Tasks"):
        if busy and not d.isVisible():
            d.setVisible(True)
        elif not busy and d.isVisible() and (edge or pending):
            d.setVisible(False)
    _fresh_zoom()
