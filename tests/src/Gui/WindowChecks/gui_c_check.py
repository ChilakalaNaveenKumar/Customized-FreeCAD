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
        try:
            tops = QtWidgets.QApplication.topLevelWidgets()
            state["tops"] = [w.metaObject().className() for w in tops if w.isVisible()]
            for w in tops:
                if (
                    w.metaObject().className() == "Gui::Dialog::DlgExpressionInput"
                    and w.isVisible()
                ):
                    w._expected = True
                    state["editor"] = True
                    bb = w.findChild(QtWidgets.QDialogButtonBox)
                    bb.button(QtWidgets.QDialogButtonBox.Reset).click()
        except Exception as e:
            state["error"] = repr(e)
        QtCore.QTimer.singleShot(600, close_datum)

    def close_datum():
        state["after_reset"] = [str(e[0]) for e in sk.ExpressionEngine]
        state["dlg"].reject()

    def drive():
        dlg = QtWidgets.QApplication.activeModalWidget()
        if dlg is None:
            state["tries"] = state.get("tries", 0) + 1
            if state["tries"] < 10:
                QtCore.QTimer.singleShot(300, drive)
            return
        dlg._expected = True
        state["dlg"] = dlg
        try:
            from PySide6 import QtTest

            spin = dlg.findChild(QtWidgets.QAbstractSpinBox, "labelEdit")
            label = spin.findChildren(QtWidgets.QLabel)[0]
            QtTest.QTest.mouseClick(label, QtCore.Qt.LeftButton)
            QtCore.QTimer.singleShot(600, reset_formula)
        except Exception as e:
            state["error"] = repr(e)
            dlg.reject()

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
        {k: v for k, v in state.items() if k != "dlg"},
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


def t_22170():
    # mirrored links nested in containers or other links are lit like a plain link (GH-22170)
    doc = App.newDocument("gh22170")
    box = doc.addObject("Part::Box", "Box")

    def mk(name, target, **kw):
        link = doc.addObject("App::Link", name)
        link.LinkedObject = target
        for k, v in kw.items():
            setattr(link, k, v)
        return link

    plain = mk("Plain", box)
    part = doc.addObject("App::Part", "Part")
    part.addObject(mk("InPart", box, Scale=-1))
    mirror = mk("Mirror", box, Scale=-1)
    cases = [
        plain,
        mirror,
        mk("MirrorVec", box, ScaleVector=App.Vector(-1, 1, 1)),
        part,
        mk("ToPart", part),
        mk("MirrorOfPart", part, Scale=-1),
        mk("MirrorOfLink", plain, Scale=-1),
        mk("LinkOfMirror", mirror),
        mk("MirrorOfMirror", mirror, Scale=-1),
    ]
    doc.recompute()
    Gui.getMainWindow().showNormal()
    pump(500)
    grp = App.ParamGet("User parameter:BaseApp/Preferences/View")
    cube = grp.GetBool("ShowNaviCube", True)
    grp.SetBool("ShowNaviCube", False)
    view = Gui.ActiveDocument.ActiveView
    view.setCornerCrossVisible(False)
    view.viewIsometric()
    f = os.path.join(tempfile.gettempdir(), "gui_c_22170.png")
    keep = os.environ.get("KEEP_IMAGES")
    lum = {}
    for case in cases:
        for o in doc.RootObjects:
            o.ViewObject.Visibility = o is case
        view.fitAll()
        pump(200)
        view.saveImage(f, 160, 160, "White")
        img = QtGui.QImage(f)
        if keep:
            img.save(os.path.join(keep, case.Name + ".png"))
        vals = []
        for x in range(0, 160, 2):
            for y in range(0, 160, 2):
                c = QtGui.QColor(img.pixel(x, y))
                if c.lightness() < 250:
                    vals.append(c.lightness())
        # the median ignores the black edge lines
        lum[case.Name] = sorted(vals)[len(vals) // 2] if vals else 0
    grp.SetBool("ShowNaviCube", cube)
    Gui.getMainWindow().showMinimized()
    ref = lum["Plain"]
    bad = [n for n, v in lum.items() if abs(v - ref) > 0.15 * ref]
    log(
        "GH-22170 median lightness:",
        lum,
        "differs:",
        bad,
        "PASS" if ref > 0 and not bad else "FAIL",
    )
    App.closeDocument(doc.Name)


def t_29399():
    # Std_Placement is not offered for a body feature, whose hidden Placement the dialog skips (GH-29399)
    doc = App.newDocument("gh29399")
    body = doc.addObject("PartDesign::Body", "Body")
    feat = body.newObject("PartDesign::AdditiveBox", "Box")
    cube = doc.addObject("Part::Box", "Cube")
    doc.recompute()
    pump(300)
    cmd = Gui.Command.get("Std_Placement")
    active = {}
    for o in (feat, cube, body):
        Gui.Selection.clearSelection()
        Gui.Selection.addSelection(o)
        pump(100)
        active[o.Name] = cmd.isActive()
    Gui.Selection.clearSelection()
    ok = active == {"Box": False, "Cube": True, "Body": True}
    log("GH-29399 Std_Placement active:", active, "PASS" if ok else "FAIL")
    App.closeDocument(doc.Name)


def t_32259():
    # the sketch section view works in a document reopened from a non-ASCII file name (GH-32259)
    import Part

    f = os.path.join(tempfile.mkdtemp(), "\u4e2d\u6587\u8349\u56fe.FCStd")
    doc = App.newDocument("gh32259")
    doc.addObject("Part::Box", "Box")
    sk = doc.addObject("Sketcher::SketchObject", "Sketch")
    sk.addGeometry(Part.Circle(App.Vector(0, 0, 0), App.Vector(0, 0, 1), 5), False)
    doc.recompute()
    doc.saveAs(f)
    App.closeDocument(doc.Name)
    pump(300)
    doc = App.openDocument(f)
    pump(500)
    Gui.ActiveDocument.setEdit("Sketch")
    pump(800)
    Gui.runCommand("Sketcher_ViewSection")
    pump(400)
    on = doc.Sketch.ViewObject.SectionView
    report = " ".join(
        w.toPlainText() for w in Gui.getMainWindow().findChildren(QtWidgets.QTextEdit)
    )
    Gui.ActiveDocument.resetEdit()
    ok = on and "nknown document" not in report
    log("GH-32259 name:", ascii(doc.Name), "section view on:", on, "PASS" if ok else "FAIL")
    App.closeDocument(doc.Name)


def t_32124():
    # selecting thousands of objects marks the tree items in one go, not one by one (GH-32124)
    import math, time, Part

    n = 3000
    doc = App.newDocument("gh32124")
    for i in range(n):
        pts = [App.Vector(i * 0.5 + 0.1 * k, math.sin(k + i) * 5, 0) for k in range(20)]
        doc.addObject("Part::Feature", "L%d" % i).Shape = Part.makePolygon(pts)
    doc.recompute()
    pump(500)
    tree = [t for t in Gui.getMainWindow().findChildren(QtWidgets.QTreeWidget) if t.isVisible()]
    tree = tree[0] if tree else Gui.getMainWindow().findChildren(QtWidgets.QTreeWidget)[0]
    times = []
    for _ in range(2):
        t0 = time.time()
        Gui.runCommand("Std_SelectAll")
        QtWidgets.QApplication.processEvents()
        pump(100)
        times.append(round(time.time() - t0, 2))
        all_marked = len(tree.selectedItems())
        ranges = len(tree.selectionModel().selection())
        Gui.Selection.clearSelection()
        pump(100)
    cleared = len(tree.selectedItems())
    some = [doc.getObject("L%d" % i) for i in (3, 4, 5, 900, 2999)]
    for o in some:
        Gui.Selection.addSelection(o)
    pump(300)
    marked = sorted(it.text(0) for it in tree.selectedItems())
    ok = (
        all_marked == n and cleared == 0 and marked == sorted(o.Label for o in some) and ranges == 1
    )
    # one range for the 3000 rows; per item selection left 3000 ranges that Qt rescans per item
    log(
        "GH-32124 select all s:",
        times,
        "marked:",
        all_marked,
        "ranges:",
        ranges,
        "after clear:",
        cleared,
        "subset:",
        marked,
        "PASS" if ok else "FAIL",
    )
    Gui.Selection.clearSelection()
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
