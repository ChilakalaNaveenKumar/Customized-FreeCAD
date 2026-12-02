"""Tasks panel only while something needs it: FreeCAD keeps an empty Tasks overlay over the view otherwise."""
import FreeCADGui as Gui
from PySide import QtCore, QtWidgets

_timer = None


def needed():
    if Gui.Control.activeDialog():
        return True
    bar = getattr(Gui, "draftToolBar", None)
    try:
        if bar is not None and (getattr(bar, "sourceCmd", None) or getattr(bar, "pointcallback", None)):
            return True
    except RuntimeError:
        pass
    return False


def _tick():
    mw = Gui.getMainWindow()
    tasks = mw.findChild(QtWidgets.QDockWidget, "Tasks") if mw else None
    if tasks is None:
        return
    want = needed()
    if tasks.isVisible() != want:
        tasks.setVisible(want)
        if want:
            tasks.raise_()
    if want:
        _stretch(mw, tasks)


def _stretch(mw, tasks):
    """FreeCAD's right overlay is 357 px tall and bottom-aligned, so task panels overflow and scroll:
    run it from the top of the 3D view to its current bottom."""
    split = tasks.parentWidget()
    ov = split.parentWidget() if split is not None else None
    cw = mw.centralWidget()
    if ov is None or cw is None or "OverlayTabWidget" not in ov.metaObject().className():
        return
    top = cw.mapTo(ov.parentWidget(), QtCore.QPoint(0, 0)).y() + 8
    g = ov.geometry()
    if abs(g.top() - top) > 2 and g.bottom() - top > 200:
        ov.setGeometry(g.left(), top, g.width(), g.bottom() - top + 1)


def install():
    global _timer
    if _timer is None:
        _timer = QtCore.QTimer(interval=250, timeout=_tick)
        _timer.start()


def uninstall():
    global _timer
    if _timer is not None:
        _timer.stop()
        _timer = None
    mw = Gui.getMainWindow()
    tasks = mw.findChild(QtWidgets.QDockWidget, "Tasks") if mw else None
    if tasks is not None:
        tasks.setVisible(True)
