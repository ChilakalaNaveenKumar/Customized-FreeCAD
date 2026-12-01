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


def _busy():
    # any task dialog, Draft/BIM command, or object in edit (e.g. double-clicked sketch) needs the panel
    try:
        gdoc = Gui.ActiveDocument
        return finish.active() or bool(Gui.Control.activeDialog()) or (gdoc is not None and gdoc.getInEdit() is not None)
    except Exception:
        return True


def tick(mw):
    # only ever SHOW Tasks when busy; hide it only on the busy->idle edge, so we never fight FreeCAD
    busy = _busy()
    was = _s.get("busy")
    _s["busy"] = busy
    for d in _docks(mw, "Tasks"):
        if busy and not d.isVisible():
            d.setVisible(True)
        elif was and not busy and d.isVisible():
            d.setVisible(False)
    _fresh_zoom()
