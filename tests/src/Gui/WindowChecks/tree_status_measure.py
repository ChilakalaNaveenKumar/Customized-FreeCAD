# run: RESULT=out.txt P0149_N=5000 lane_tools/fcgui.sh tests/src/Gui/WindowChecks/tree_status_measure.py
# PIT-P0149 MEASURE: TreeWidget::onUpdateStatus cost per batch on 5000 objects (Tree log level)
import os, re, time, traceback
import FreeCAD as App, FreeCADGui as Gui
from PySide import QtCore, QtWidgets

out = open(os.environ["RESULT"], "w")


def log(*a):
    out.write(" ".join(str(x) for x in a) + "\n")
    out.flush()


def pump(ms):
    loop = QtCore.QEventLoop()
    QtCore.QTimer.singleShot(ms, loop.quit)
    loop.exec()


def wd():
    w = QtWidgets.QApplication.activeModalWidget()
    if w is not None:
        w.reject()


_wd = QtCore.QTimer()
_wd.timeout.connect(wd)
_wd.start(3000)
QtCore.QTimer.singleShot(220000, lambda: (log("WATCHDOG timeout"), out.close(), os._exit(1)))


def report_text():
    for w in Gui.getMainWindow().findChildren(QtWidgets.QTextEdit):
        if w.metaObject().className() == "Gui::DockWnd::ReportOutput":
            return w.toPlainText(), w
    return "", None


def main():
    mw = Gui.getMainWindow()
    mw.showNormal()
    App.ParamGet("User parameter:BaseApp/Preferences/OutputWindow").SetBool("checkLogging", True)
    doc = App.newDocument("P0149")
    n = int(os.environ.get("P0149_N", "5000"))
    groups = [doc.addObject("App::DocumentObjectGroup", "G%d" % g) for g in range(50)]
    boxes = []
    for i in range(n):
        b = doc.addObject("Part::Box", "B%d" % i)
        b.Placement.Base = App.Vector(i % 100 * 12, i // 100 * 12, 0)
        groups[i % 50].addObject(b)
        boxes.append(b)
    doc.recompute()
    pump(3000)
    App.setLogLevel("Tree", "Log")
    txt, rep = report_text()
    log("report view found", rep is not None)
    if rep:
        rep.clear()
    for k in range(10):
        boxes[k * 37].Length = 11 + k
        doc.recompute()
        pump(800)
    txt, rep = report_text()
    vals = [
        (int(a), int(b))
        for a, b in re.findall(r"done update status in (\d+) us, item status (\d+) us", txt)
    ]
    log("objects", n + 50, "batches logged", len(vals))
    for a, b in vals:
        log("onUpdateStatus %.2f ms, testStatus %.2f ms" % (a / 1000, b / 1000))
    App.setLogLevel("Tree", "Warning")


try:
    main()
except Exception:
    log("ERROR", traceback.format_exc())
out.close()
os._exit(0)
