# Window checks for Gui fixes routed from other lanes (gui-c); run: RESULT=out.txt TESTS=t_30127 lane_tools/fcgui.sh gui_c_check.py
import os, traceback, tempfile
import FreeCAD as App, FreeCADGui as Gui
from PySide import QtCore, QtGui, QtWidgets

OUT = os.environ.get("RESULT", os.path.join(tempfile.gettempdir(), "gui_c_results.txt"))
out = open(OUT, "w")


_held = None  # lines of the running window test, written once the attempt counts


def log(*a):
    line = " ".join(str(x) for x in a) + "\n"
    if _held is not None:
        _held.append(line)
        return
    out.write(line)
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


def t_30127():
    # a mouse release swallowed while the progress bar is busy is delivered afterwards (GH-30127)
    got = []

    class W(QtWidgets.QWidget):
        def mouseReleaseEvent(self, e):
            got.append(e.button())

    w = W(Gui.getMainWindow())
    pos = QtCore.QPointF(5, 5)
    seq = App.Base.ProgressIndicator()
    seq.start("gui-c busy", 10)
    ev = QtGui.QMouseEvent(
        QtCore.QEvent.MouseButtonRelease,
        pos,
        pos,
        QtCore.Qt.LeftButton,
        QtCore.Qt.NoButton,
        QtCore.Qt.NoModifier,
    )
    QtWidgets.QApplication.sendEvent(w, ev)
    during = list(got)
    seq.stop()
    pump(200)
    w.deleteLater()
    ok = not during and got == [QtCore.Qt.LeftButton]
    log("GH-30127 release while busy:", during, "after:", len(got), "PASS" if ok else "FAIL")


def _sketch_with_radius_expr(name):
    import Part, Sketcher

    doc = App.newDocument(name)
    sk = doc.addObject("Sketcher::SketchObject", "Sketch")
    sk.addGeometry(Part.Circle(App.Vector(0, 0, 0), App.Vector(0, 0, 1), 5), False)
    sk.addConstraint(Sketcher.Constraint("Radius", 0, 5))
    sk.setExpression("Constraints[0]", "2 + 3")
    doc.recompute()
    return doc, sk


def t_25608():
    # Reset in the expression editor, then Cancel in the datum dialog keeps the expression (GH-25608)
    doc, sk = _sketch_with_radius_expr("gh25608")
    Gui.ActiveDocument.setEdit(sk.Name)
    pump(800)
    lists = [
        w
        for w in Gui.getMainWindow().findChildren(QtWidgets.QListWidget)
        if w.metaObject().className() == "SketcherGui::ConstraintView"
    ]
    state = {}

    def reset_formula():
        for w in QtWidgets.QApplication.topLevelWidgets():
            if w.metaObject().className() == "Gui::Dialog::DlgExpressionInput" and w.isVisible():
                w._expected = True
                state["editor"] = True
                bb = w.findChild(QtWidgets.QDialogButtonBox)
                bb.button(QtWidgets.QDialogButtonBox.Reset).click()
        QtCore.QTimer.singleShot(600, close_datum)

    def close_datum():
        state["after_reset"] = [str(e[0]) for e in sk.ExpressionEngine]
        state["dlg"].reject()

    def drive():
        dlg = QtWidgets.QApplication.activeModalWidget()
        if dlg is None:
            return
        dlg._expected = True
        state["dlg"] = dlg
        spin = dlg.findChild(QtWidgets.QAbstractSpinBox, "labelEdit")
        label = [c for c in spin.findChildren(QtWidgets.QLabel)][0]
        from PySide import QtTest

        QtTest.QTest.mouseClick(label, QtCore.Qt.LeftButton)
        QtCore.QTimer.singleShot(600, reset_formula)

    QtCore.QTimer.singleShot(600, drive)
    lists[0].itemActivated.emit(lists[0].item(0))
    pump(300)
    left = [str(e[0]) for e in sk.ExpressionEngine]
    Gui.ActiveDocument.resetEdit()
    pump(200)
    ok = state.get("editor") and left == ["Constraints[0]"]
    log(
        "GH-25608 after Reset:",
        state.get("after_reset"),
        "after Cancel:",
        left,
        "PASS" if ok else "FAIL",
    )
    App.closeDocument(doc.Name)


def t_24131():
    # the tree does not jump to a frozen object that is in error (GH-24131, item 2)
    doc = App.newDocument("gh24131")
    bad = doc.addObject("Part::Cut", "Bad")
    boxes = [doc.addObject("Part::Box", "Box%02d" % i) for i in range(80)]
    doc.recompute()
    pump(600)
    tree = [t for t in Gui.getMainWindow().findChildren(QtWidgets.QTreeWidget) if t.isVisible()][0]
    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(bad)
    Gui.runCommand("Std_ToggleFreeze")
    Gui.Selection.clearSelection()
    pump(300)
    bar = tree.verticalScrollBar()
    bar.setValue(bar.maximum())
    pump(200)
    before = bar.value()
    boxes[-1].Length = 12
    doc.recompute()
    pump(600)
    after = bar.value()
    state = bad.State
    ok = before > 0 and after == before and "Invalid" in state
    log("GH-24131 frozen:", state, "scroll before/after:", before, after, "PASS" if ok else "FAIL")
    App.closeDocument(doc.Name)


NEEDS_WINDOW = set()
names = os.environ.get("TESTS", "").split()
tests = [n for n in sorted(globals()) if n.startswith("t_") and (not names or n in names)]
_app = QtWidgets.QApplication.instance()
_lost = []
_app.applicationStateChanged.connect(
    lambda st: _lost.append(st) if st != QtCore.Qt.ApplicationActive else None
)


def _activate():
    # focus checks need this process to be the active application (other windows take it away)
    mw = Gui.getMainWindow()
    for _ in range(10):
        if _app.applicationState() == QtCore.Qt.ApplicationActive and not mw.isMinimized():
            break
        mw.showNormal()
        mw.raise_()
        mw.activateWindow()
        pump(500)
    del _lost[:]


for n in sorted(tests, key=lambda n: n not in NEEDS_WINDOW):
    t = globals()[n]
    if n not in NEEDS_WINDOW:
        if not Gui.getMainWindow().isMinimized():
            Gui.getMainWindow().showMinimized()
        try:
            t()
        except Exception:
            log(t.__name__, "ERROR", traceback.format_exc().replace("\n", " | "))
        continue
    # a run during which another application took the keyboard focus does not count: repeat it
    for attempt in range(4):
        _activate()
        _held = []
        try:
            t()
        except Exception:
            log(t.__name__, "ERROR", traceback.format_exc().replace("\n", " | "))
        lines, _held = _held, None
        if not _lost or attempt == 3:
            if _lost:
                log(n, "application lost the focus in all 4 attempts")
            out.write("".join(lines))
            out.flush()
            break
        log(n, "repeated: application lost the focus during the check")
        for d in list(App.listDocuments()):
            App.closeDocument(d)
        Gui.Control.closeDialog()
        pump(300)
out.close()
os._exit(0)
