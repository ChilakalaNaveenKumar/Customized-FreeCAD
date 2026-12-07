# Window checks that need a quit and a restart with the same private home.
# Run a phase with: FCGUI_HOME=<dir> RESULT=<file> CHECK=<name> PHASE=<a|b|...> lane_tools/fcgui.sh restart_cycle_check.py
# Phases ending in a normal quit save user.cfg; the last phase of a check logs PASS or FAIL.
import os, re, traceback
import FreeCAD as App, FreeCADGui as Gui
from PySide import QtCore, QtGui, QtWidgets

CHECK = os.environ["CHECK"]
PHASE = os.environ.get("PHASE", "a")
HOME = os.environ.get("FCGUI_HOME", "")
out = open(os.environ["RESULT"], "a")
mw = Gui.getMainWindow()


def log(*a):
    out.write(" ".join(str(x) for x in a) + "\n")
    out.flush()


def pump(ms=400):
    loop = QtCore.QEventLoop()
    QtCore.QTimer.singleShot(ms, loop.quit)
    loop.exec()


def _watchdog_fire():
    w = QtWidgets.QApplication.activeModalWidget()
    if w is not None:
        w.close()
    log("WATCHDOG: the phase ran longer than 120 s, quitting")
    os._exit(1)


_watchdog = QtCore.QTimer()
_watchdog.setSingleShot(True)
_watchdog.timeout.connect(_watchdog_fire)
_watchdog.start(120000)


def overlay_of(w):
    while w is not None and not w.inherits("Gui::OverlayTabWidget"):
        w = w.parentWidget()
    return w


def quit_saving():
    # a normal quit: the main window saves its settings and user.cfg is written
    out.close()
    QtCore.QTimer.singleShot(10000, lambda: os._exit(3))
    mw.close()


def quit_plain():
    mw.showMinimized()
    out.close()
    os._exit(0)


def stored(name):
    # a text parameter of BaseApp/MainWindow as user.cfg on disk has it
    cfg = open(os.path.join(HOME, "user.cfg"), encoding="utf-8").read()
    m = re.search(r'<FCText Name="%s">([^<]*)<' % name, cfg)
    return m.group(1) if m else None


def results(prefix):
    lines = open(os.environ["RESULT"]).read().splitlines()
    return [l for l in lines if l.startswith(prefix)]


def dock_width_a():
    # GH-18353: maximized window, a wide non-overlay dock, quit
    pump(1500)
    mw.showMaximized()
    pump(1500)
    docks = [
        d
        for d in mw.findChildren(QtWidgets.QDockWidget)
        if d.isVisible() and overlay_of(d) is None and not d.isFloating()
    ]
    side = (QtCore.Qt.LeftDockWidgetArea, QtCore.Qt.RightDockWidgetArea)
    d = next(x for x in docks if mw.dockWidgetArea(x) in side)
    mw.resizeDocks([d], [700], QtCore.Qt.Horizontal)
    pump(1500)
    log("GH-18353 a:", d.objectName(), d.width(), "window", mw.width(), mw.isMaximized())
    quit_saving()


def dock_width_b():
    # restart (the runner first sets a small stored Geometry, as X11 restores it): same width
    pump(3000)
    name, width = results("GH-18353 a:")[-1].split()[2:4]
    d = mw.findChild(QtWidgets.QDockWidget, name)
    got = d.width()
    # the start-up order before the fix: restore at the normal size, then maximize
    state = QtCore.QByteArray.fromBase64(QtCore.QByteArray(stored("MainWindowState").encode()))
    mw.showNormal()
    pump(1500)
    normal = mw.width()
    mw.restoreState(state)
    mw.showMaximized()
    pump(2000)
    old = d.width()
    ok = abs(got - int(width)) <= 2 and abs(old - int(width)) > 2
    log("GH-18353 saved", width, "restored", got, "normal window", normal, "old order", old)
    log("GH-18353", "PASS" if ok else "FAIL")
    quit_plain()


try:
    globals()["%s_%s" % (CHECK, PHASE)]()
except Exception:
    log(CHECK, PHASE, "ERROR", traceback.format_exc().replace("\n", " | "))
    quit_plain()
