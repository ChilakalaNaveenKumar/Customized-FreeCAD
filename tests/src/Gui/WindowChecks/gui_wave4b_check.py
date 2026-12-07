# Window checks for Gui fixes (wave 4b); run: RESULT=out.txt TESTS=t_34401 lane_tools/fcgui.sh gui_wave4b_check.py
import os, traceback, tempfile
import FreeCAD as App, FreeCADGui as Gui
from PySide import QtCore, QtGui, QtWidgets

OUT = os.environ.get("RESULT", os.path.join(tempfile.gettempdir(), "gui_wave4b_results.txt"))
out = open(OUT, "w")


def log(*a):
    out.write(" ".join(str(x) for x in a) + "\n")
    out.flush()


def pump(ms=400):
    loop = QtCore.QEventLoop()
    QtCore.QTimer.singleShot(ms, loop.quit)
    loop.exec_()


def _watchdog():
    # close any modal dialog nobody expects; never keep the window up longer than 120 s
    w = QtWidgets.QApplication.activeModalWidget()
    if w is not None and not getattr(w, "_expected", False):
        log("WATCHDOG closed", type(w).__name__, w.windowTitle())
        w.reject()


_wd = QtCore.QTimer()
_wd.timeout.connect(_watchdog)
_wd.start(3000)
QtCore.QTimer.singleShot(120000, lambda: (log("WATCHDOG timeout"), out.close(), os._exit(1)))


def same_icon(a, b):
    return a.pixmap(32, 32).toImage() == b.pixmap(32, 32).toImage()


def t_34401():
    # compact navigation indicator picks icons from the Theme parameter (GH-34401)
    import NavigationIndicatorGui as nav

    p = App.ParamGet("User parameter:BaseApp/Preferences/MainWindow")
    old = (p.GetString("Theme"), p.GetString("StyleSheet"))
    p.SetString("Theme", "FreeCAD Dark")
    p.SetString("StyleSheet", "FreeCAD.qss")
    nav.RePopulateIcons()
    light = same_icon(nav.a1.icon(), QtGui.QIcon(":/icons/NavigationBlender_light.svg"))
    p.SetString("Theme", "FreeCAD Light")
    nav.RePopulateIcons()
    dark = same_icon(nav.a1.icon(), QtGui.QIcon(":/icons/NavigationBlender_dark.svg"))
    p.SetString("Theme", old[0])
    p.SetString("StyleSheet", old[1])
    log(
        "GH-34401 dark theme->light icons:",
        light,
        "light theme->dark icons:",
        dark,
        "PASS" if light and dark else "FAIL",
    )


def t_32901():
    # grabFramebuffer renders the scene now instead of reading a stale/discarded FBO (GH-32901)
    from PySide6 import QtOpenGLWidgets

    doc = App.newDocument("T32901")
    view = Gui.ActiveDocument.ActiveView.getViewer()
    view.setGradientBackground("NONE")
    view.setBackgroundColor(0.0, 0.0, 1.0)
    pump(800)
    mdi = Gui.getMainWindow().findChild(QtWidgets.QMdiArea)
    gl = [w for w in mdi.findChildren(QtOpenGLWidgets.QOpenGLWidget) if w.width() > 50][0]
    view.setBackgroundColor(1.0, 0.0, 0.0)  # no event processing before the grab
    img = gl.grabFramebuffer()
    c = QtGui.QColor(img.pixel(img.width() // 2, 5))
    App.closeDocument(doc.Name)
    log(
        "GH-32901 grab colour after change:",
        c.name(),
        "PASS" if c.red() > 200 and c.blue() < 50 else "FAIL",
    )


Gui.getMainWindow().showMinimized()
names = os.environ.get("TESTS", "").split()
for t in [
    f for n, f in sorted(globals().items()) if n.startswith("t_") and (not names or n in names)
]:
    try:
        t()
    except Exception:
        log(t.__name__, "ERROR", traceback.format_exc().replace("\n", " | "))
out.close()
os._exit(0)
