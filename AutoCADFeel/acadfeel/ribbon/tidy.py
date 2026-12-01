"""Idle clutter while the ribbon is on: empty Tasks header, BIM dock, BIM status icons, tiny new-document zoom."""
import FreeCADGui as Gui
from PySide import QtWidgets

from . import finish

_s = {"hidden": [], "zoomed": set()}
HIDE_DOCKS = ("BIM",)
HIDE_TOOLBARS = ("BIMStatusWidget",)
NEW_DOC_HEIGHT = 20000.0  # mm visible in a fresh plan view, like an architectural sheet


def _docks(mw, title):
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


def tick(mw):
    busy = finish.active()
    for d in _docks(mw, "Tasks"):
        if d.isVisible() != busy:
            d.setVisible(busy)
    for tb in mw.findChildren(QtWidgets.QToolBar):
        if tb.objectName() in HIDE_TOOLBARS and tb.isVisible():
            tb.setVisible(False)
            if tb not in _s["hidden"]:
                _s["hidden"].append(tb)
    _fresh_zoom()
