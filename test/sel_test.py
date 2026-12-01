import os, traceback
exec(open(os.path.expanduser("~/workarea/ai-cad/humantest/common.py")).read())
import time
from PySide6 import QtWidgets, QtCore, QtGui
import Draft
from FreeCAD import Vector as V
SHOTS = os.path.expanduser("~/workarea/ai-cad/addon/screens")
def spin(n=4):
    for _ in range(n):
        QtWidgets.QApplication.processEvents(); FreeCADGui.updateGui(); time.sleep(0.03)
def check(label, ok, extra=""):
    log(("PASS " if ok else "FAIL ") + label + ((" | " + str(extra)) if extra != "" else ""))
def go():
    try:
        run()
    except Exception:
        log("EXC", traceback.format_exc())
    ready("sel_test done")
def run():
    from acadfeel import viewhook, orbit, pan, selhistory, state
    viewhook.set_enabled(False); state.put("PickAdd", False)
    d = FreeCAD.newDocument("p"); FreeCADGui.activateWorkbench("DraftWorkbench")
    A = Draft.make_line(V(0,0,0), V(100,0,0)); B = Draft.make_line(V(0,50,0), V(100,50,0))
    C = Draft.make_line(V(0,100,0), V(100,100,0)); A.Label, B.Label, C.Label = "A", "B", "C"
    D = Draft.make_line(V(40,20,0), V(160,20,0)); D.Label = "D_wide"
    for o in (A,B,C,D): o.ViewObject.LineWidth = 4; o.ViewObject.LineColor = (1,1,1)
    d.recompute(); v = FreeCADGui.ActiveDocument.ActiveView; v.viewTop(); FreeCADGui.SendMsgToActiveView("ViewFit"); spin(10)
    viewhook.set_enabled(True); viewhook.install_active(); spin()
    log("hooks", list(viewhook._hooks), "filters on", len(viewhook._hooks["p"].widgets))
    w, h = v.getSize()
    viewer = [x for x in MW.findChildren(QtWidgets.QWidget) if x.metaObject().className() == "Gui::View3DInventorViewer"][0]
    gl = viewer; dpr = gl.devicePixelRatioF()
    def P(x, y):
        p = v.getPointOnViewport(V(x, y, 0)); return QtCore.QPointF(p[0] / dpr, (h - p[1]) / dpr)
    T = QtCore.QEvent; L = QtCore.Qt.LeftButton; N = QtCore.Qt.NoButton; M = QtCore.Qt
    def send(t, pos, btn, btns, mod):
        QtWidgets.QApplication.sendEvent(gl, QtGui.QMouseEvent(t, pos, gl.mapToGlobal(pos), btn, btns, mod)); spin(2)
    def click(pt, mod=M.NoModifier):
        pos = P(*pt); send(T.MouseMove, pos, N, N, mod)
        send(T.MouseButtonPress, pos, L, L, mod); send(T.MouseButtonRelease, pos, L, N, mod); spin(8)
    def drag(p0, p1, mod=M.NoModifier, shot=None, hold=False):
        a, b = P(*p0), P(*p1)
        send(T.MouseButtonPress, a, L, L, mod)
        for i in range(1, 9):
            send(T.MouseMove, QtCore.QPointF(a.x() + (b.x() - a.x()) * i / 8.0, a.y() + (b.y() - a.y()) * i / 8.0), N, L, mod)
        if shot: v.saveImage(SHOTS + "/" + shot, 1600, 900, "Current"); spin()
        if not hold: send(T.MouseButtonRelease, b, L, N, mod); spin(8)
    sel = lambda: sorted(o.Label for o in FreeCADGui.Selection.getSelection())
    clear = lambda: (FreeCADGui.Selection.clearSelection(), spin())
    _h = []; _real = viewhook.cycle; viewhook.cycle = lambda: _h.append(1)
    def _k(): QtWidgets.QApplication.sendEvent(gl, QtGui.QKeyEvent(T.KeyPress, M.Key_Space, M.ShiftModifier)); spin(3)
    ks = QtGui.QKeySequence("Shift+Space")
    log("shift+space actions", [(a.objectName(), a.text()) for a in MW.findChildren(QtGui.QAction) if a.shortcut() == ks or ks in a.shortcuts()])
    log("shift+space QShortcuts", [(s.parent().metaObject().className() if s.parent() else None) for s in MW.findChildren(QtGui.QShortcut) if s.key() == ks])
    class _F(QtCore.QObject):
        def eventFilter(s, o, ev):
            if ev.type() in (QtCore.QEvent.KeyPress, QtCore.QEvent.ShortcutOverride): log("saw", int(ev.type()), o.metaObject().className(), ev.isAccepted())
            return False
    _f = _F(); QtWidgets.QApplication.instance().installEventFilter(_f)
    _k(); QtWidgets.QApplication.instance().removeEventFilter(_f); log("early key hits", len(_h), viewhook.DEBUG.get("key"), "widgets", [w.metaObject().className() for w in viewhook._hooks["p"].widgets], gl.metaObject().className(), [w is gl for w in viewhook._hooks["p"].widgets])
    # -- clicks
    clear(); click((50, 0)); check("plain click selects A", sel() == ["A"], sel())
    click((50, 50)); check("plain click on B replaces", sel() == ["B"], sel())
    click((20, 100), M.ControlModifier); check("Ctrl+click adds C", sel() == ["B", "C"], sel())
    check("selection_count helper", viewhook.selection_count() == 2, viewhook.selection_count())
    click((50, 50), M.ShiftModifier); check("Shift+click removes B", sel() == ["C"], sel())
    click((50, 50), M.ShiftModifier); check("Shift+click on unselected leaves set alone", sel() == ["C"], sel())
    click((250, 250), M.ShiftModifier); check("Shift+click on empty space keeps selection", sel() == ["C"], sel())
    click((250, 250)); check("plain click on empty clears", sel() == [], sel())
    # -- boxes (plain-box start on empty space left of the lines)
    clear(); drag((-20, -10), (115, 60), shot="sel_window_blue.png")
    check("window L->R selects A,B (strict)", sel() == ["A", "B"], sel())
    clear(); drag((-20, 10), (115, 60))
    check("window L->R rejects D_wide poking out of rect and A (y=0 outside)", sel() == ["B"], sel())
    clear(); drag((200, 60), (-20, 10), shot="sel_crossing_green.png")
    check("crossing R->L selects touched B and D_wide only", sel() == ["B", "D_wide"], sel())
    drag((-20, 95), (115, 105), mod=M.ControlModifier); check("Ctrl+box adds C", sel() == ["B", "C", "D_wide"], sel())
    drag((-20, 40), (115, 60), mod=M.ShiftModifier); check("Shift+box removes B", sel() == ["C", "D_wide"], sel())
    drag((-20, -10), (115, 10)); check("plain box replaces with A", sel() == ["A"], sel())
    # -- tree selection still works
    trees = [t for t in MW.findChildren(QtWidgets.QTreeWidget) if t.findItems("B", QtCore.Qt.MatchExactly | QtCore.Qt.MatchRecursive)]
    tree = trees[0] if trees else None
    it = tree.findItems("B", QtCore.Qt.MatchExactly | QtCore.Qt.MatchRecursive) if tree else []
    if it:
        tree.scrollToItem(it[0]); r = tree.visualItemRect(it[0]); vp = tree.viewport()
        from PySide6 import QtTest
        QtTest.QTest.mouseClick(vp, L, M.NoModifier, r.center()); spin(8)
        check("tree click still selects B", sel() == ["B"], sel())
    else:
        log("tree item B not found")
    # -- PickAdd
    state.put("PickAdd", True); clear()
    click((50, 0)); click((50, 50)); check("PickAdd: plain clicks accumulate", sel() == ["A", "B"], sel())
    click((250, 250)); check("PickAdd: empty click keeps selection", sel() == ["A", "B"], sel())
    drag((-20, 95), (115, 105)); check("PickAdd: plain box adds C", sel() == ["A", "B", "C"], sel())
    click((50, 50), M.ShiftModifier); check("PickAdd: Shift+click still removes", sel() == ["A", "C"], sel())
    state.put("PickAdd", False)
    # -- previous selection
    clear(); click((50, 0)); click((20, 100), M.ControlModifier); clear()
    check("selection cleared", sel() == [], sel())
    FreeCADGui.runCommand("ACADFeel_SelectPrevious"); spin(6)
    check("ACADFeel_SelectPrevious restores last non-empty set", sel() == ["A", "C"], sel())
    viewhook.cycle = _real; _k(); log("mid key (real cycle) ok")
    # -- cycling
    from acadfeel import commands
    check("commands registered", all(c in commands.COMMANDS for c in ("ACADFeel_Cycle", "ACADFeel_SelectPrevious", "ACADFeel_Orbit")))
    check("Std_ClarifySelection exists", "Std_ClarifySelection" in FreeCADGui.listCommands())
    hits = []; real = viewhook.cycle; viewhook.cycle = lambda: hits.append(1)
    QtWidgets.QApplication.sendEvent(gl, QtGui.QKeyEvent(T.KeyPress, M.Key_Space, M.ShiftModifier)); spin(4)
    for wdg in (gl, gl.viewport()):
        wdg.setFocus(); spin(3); log("focus after setFocus on", wdg.metaObject().className(), "->", QtWidgets.QApplication.focusWidget().metaObject().className() if QtWidgets.QApplication.focusWidget() else None)
    log("gl focusPolicy", gl.focusPolicy())
    check("Shift+Space in the view runs cycle()", len(hits) == 1, hits)
    QtWidgets.QApplication.sendEvent(gl, QtGui.QKeyEvent(T.KeyPress, M.Key_Space, M.NoModifier)); spin(2)
    check("plain Space does not", len(hits) == 1, hits)
    viewhook.cycle = real
    def closepop():
        pw = QtWidgets.QApplication.activePopupWidget()
        log("clarify popup:", pw.metaObject().className() if pw else None, [a.text() for a in pw.actions()][:6] if pw else "")
        if pw: pw.close()
    QtCore.QTimer.singleShot(700, closepop)
    try:
        FreeCADGui.runCommand("ACADFeel_Cycle"); spin(6); check("ACADFeel_Cycle ran Std_ClarifySelection without error", True)
    except Exception as ex:
        check("ACADFeel_Cycle ran", False, ex)
    # -- orbit
    clear(); FreeCADGui.Selection.addSelection(d.Name, A.Name); spin(); keep = sel()
    check("selection set for orbit", keep == ["A"], keep)
    check("orbit pivot is selection centre", abs(orbit.pivot(v)[0] - 50) < 1e-3, orbit.pivot(v))
    cmdres = FreeCADGui.listCommands() and [FreeCADGui.Command.get(n).getInfo()["pixmap"] for n in ("ACADFeel_Orbit", "ACADFeel_Pan")]
    log("icons", cmdres)
    check("orbit/pan have real icons", all(p and os.path.exists(p) for p in cmdres), cmdres)
    cam = v.getCameraNode(); q0 = cam.orientation.getValue().getValue(); p0 = cam.position.getValue().getValue()
    FreeCADGui.runCommand("ACADFeel_Orbit"); spin()
    check("orbit.is_on after command", orbit.is_on() and not pan.is_on())
    check("orbit cursor is set", gl.cursor().shape() == M.SizeAllCursor, gl.cursor().shape())
    drag((20, 20), (60, 60), shot=None)
    drag((20, 20), (-30, 5)); spin(4)
    q1 = cam.orientation.getValue().getValue(); p1 = cam.position.getValue().getValue()
    check("orbit drag changed camera", max(abs(a - b) for a, b in zip(q0 + p0, q1 + p1)) > 0.01, (tuple(round(x, 2) for x in p0), tuple(round(x, 2) for x in p1)))
    check("orbit does not change selection", sel() == keep, sel())
    click((50, 50)); check("click in orbit mode does not select", sel() == keep, sel())
    v.saveImage(SHOTS + "/sel_orbit.png", 1600, 900, "Current")
    QtWidgets.QApplication.sendEvent(gl, QtGui.QKeyEvent(T.KeyPress, M.Key_Escape, M.NoModifier)); spin(3)
    check("Esc exits orbit and restores cursor", not orbit.is_on() and gl.cursor().shape() != M.SizeAllCursor, gl.cursor().shape())
    FreeCADGui.runCommand("ACADFeel_Orbit"); FreeCADGui.runCommand("ACADFeel_Orbit"); spin()
    check("command toggles off again", not orbit.is_on())
    # -- draft command gates box
    clear(); import Draft as _d
    FreeCADGui.runCommand("Draft_Line"); spin(6)
    drag((-20, -10), (115, 60)); check("box select disabled while a Draft command runs", sel() == [], sel())
    from acadfeel import runner; runner.cancel_active(); spin()
    log("DEBUG error:", viewhook.DEBUG["error"][:300])
QtCore.QTimer.singleShot(2500, go)
