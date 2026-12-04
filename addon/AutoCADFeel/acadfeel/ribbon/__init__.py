"""AutoCAD-style ribbon: install(mw) / uninstall(mw); state key "Ribbon"."""
import FreeCADGui as Gui
from PySide import QtCore, QtWidgets

from .. import state

NAME = "AcadRibbonToolBar"
KEEP = {"Workbench", "Draft tray", "BIMStatusWidget"}
GENERAL = {"File", "Edit", "View", "Help"}
_s = {"tb": None, "ribbon": None, "hidden": [], "movable": {}, "slot": None}


def enabled():
    return state.get("Ribbon", False)


def ribbon():
    return _s["ribbon"]


def _natives(mw):
    return [t for t in mw.findChildren(QtWidgets.QToolBar) if t.objectName() != NAME]


def _wb_toolbars(name):
    try:
        return set(Gui.getWorkbench(name).listToolbars())
    except Exception:
        return set()


def _restore(wb):
    names = _wb_toolbars(wb) if wb else set()
    keep = []
    for t in _s["hidden"]:
        if t.objectName() in names or t.windowTitle() in names:
            t.setVisible(True)
        else:
            keep.append(t)
    _s["hidden"] = keep


def _defer_restore(mw):
    pend = list(_s["hidden"])

    def slot(wb):
        _s["hidden"] = pend[:]
        _restore(wb)
        pend[:] = _s["hidden"]
        _s["hidden"] = []
        if not pend:
            mw.workbenchActivated.disconnect(slot)
    mw.workbenchActivated.connect(slot)


def _lock(mw, on):
    for t in _natives(mw):
        if on:
            _s["movable"].setdefault(t, t.isMovable())
            t.setMovable(False)
        elif t in _s["movable"]:
            t.setMovable(_s["movable"][t])


def _on_wb(mw, wb):
    from . import layouts
    r = _s["ribbon"]
    if r is None:
        return
    if wb in layouts.BY_WB:
        for t in _natives(mw):
            if t.isVisible() and t.objectName() not in KEEP and t.windowTitle() not in KEEP:
                _s["hidden"].append(t)
                t.setVisible(False)
    else:
        _restore(wb)
        # other workbenches keep their own tools, but FreeCAD's general bars repeat the ribbon (quick access + View tab)
        for t in _natives(mw):
            if t.isVisible() and (t.objectName() in GENERAL or t.windowTitle() in GENERAL):
                _s["hidden"].append(t)
                t.setVisible(False)
    _lock(mw, True)
    r.set_workbench(wb)


def _current():
    try:
        return Gui.activeWorkbench().name()
    except Exception:
        return ""


def install(mw=None, persist=True):
    mw = mw or Gui.getMainWindow()
    if _s["tb"] is not None:
        return _s["ribbon"]
    from .widget import Ribbon
    r = Ribbon(mw)
    tb = QtWidgets.QToolBar("Ribbon", mw)
    tb.setObjectName(NAME)
    tb.setMovable(False)
    tb.setFloatable(False)
    tb.addWidget(r)
    first = next((t for t in _natives(mw) if mw.toolBarArea(t) == QtCore.Qt.TopToolBarArea), None)
    if first is not None:
        mw.insertToolBar(first, tb)
        mw.insertToolBarBreak(first)
    else:
        mw.addToolBar(QtCore.Qt.TopToolBarArea, tb)
    _s.update(tb=tb, ribbon=r, hidden=[], movable={})
    _s["slot"] = lambda wb, m=mw: _on_wb(m, wb)
    mw.workbenchActivated.connect(_s["slot"])
    if persist:
        state.put("Ribbon", True)
    _on_wb(mw, _current())
    from . import tidy
    tidy.apply(mw)
    return r


def uninstall(mw=None, persist=True):
    mw = mw or Gui.getMainWindow()
    if _s["tb"] is None:
        return
    try:
        mw.workbenchActivated.disconnect(_s["slot"])
    except Exception:
        pass
    _restore(_current())
    if _s["hidden"]:
        _defer_restore(mw)
    _lock(mw, False)
    _s["ribbon"].timer.stop()
    from . import tidy
    tidy.undo(mw)
    mw.removeToolBar(_s["tb"])
    _s["tb"].deleteLater()
    _s.update(tb=None, ribbon=None, hidden=[], movable={}, slot=None)
    if persist:
        state.put("Ribbon", False)


def restore(mw=None):
    if enabled():
        install(mw, persist=False)
