import os, time, traceback, json
import FreeCAD, FreeCADGui
from PySide import QtCore, QtWidgets
OUT = os.environ["OUT"]; lf = open(os.path.join(OUT, "open.txt"), "w")
def log(*a): lf.write(" ".join(str(x) for x in a) + "\n"); lf.flush()
mw = FreeCADGui.getMainWindow(); mw.setWindowOpacity(0.0)
T0 = time.time()
def state(tag):
    mdi = mw.findChild(QtWidgets.QMdiArea); sw = mdi.activeSubWindow()
    gd = FreeCADGui.ActiveDocument
    tasks = [w for w in mw.findChildren(QtWidgets.QDockWidget) if w.objectName() in ("Tasks", "Combo View", "ComboView") and w.isVisible()]
    log(tag, "| t=%.1fs" % (time.time() - T0), "| front tab:", sw.windowTitle() if sw else None, "| workbench:", FreeCADGui.activeWorkbench().name(),
        "| modified:", gd.Modified if gd else None, "| touched:", sum(1 for o in gd.Document.Objects if "Touched" in o.State) if gd else None,
        "| task docks visible:", [w.objectName() for w in tasks], "| dialog:", bool(FreeCADGui.Control.activeDialog()),
        "| status:", mw.statusBar().currentMessage()[:80])
def first():
    try:
        state("after start-up open")
        mw.grab().save(os.path.join(OUT, "open1.png"))
        t = time.time(); FreeCAD.openDocument(os.path.join(OUT, "Second.FCStd"))
        log("openDocument %.1fs" % (time.time() - t))
        QtCore.QTimer.singleShot(1500, second)
    except Exception:
        log(traceback.format_exc()); os._exit(1)
def second():
    try:
        state("after File>Open of a 2nd model")
        mw.grab().save(os.path.join(OUT, "open2.png"))
    except Exception:
        log(traceback.format_exc()); lf.close(); os._exit(1)
    lf.close(); os._exit(0)
QtCore.QTimer.singleShot(25000, first)
