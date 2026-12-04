import os, sys, time, traceback
import FreeCAD, FreeCADGui as Gui
from PySide6 import QtWidgets, QtCore, QtGui
HERE = "/Users/chilakalanaveenkumar/workarea/ai-cad/addon"
SCREENS = HERE + "/screens"
out = open(HERE + "/test/gui_out.txt", "w")
import faulthandler; _fh = open(HERE + "/test/fault.txt", "w"); faulthandler.enable(_fh)
def p(*a):
    out.write(" ".join(str(x) for x in a) + "\n"); out.flush()
def check(label, ok, extra=""):
    p(("PASS " if ok else "FAIL ") + label + ((" | " + str(extra)) if extra != "" else ""))
def spin(n=6):
    for _ in range(n):
        QtWidgets.QApplication.processEvents(); Gui.updateGui(); time.sleep(0.03)

def wait_ready(tries=0):
    from acadfeel import bootstrap
    if bootstrap.cmdline() is None and tries < 60:
        return QtCore.QTimer.singleShot(500, lambda: wait_ready(tries + 1))
    try:
        run()
    except Exception:
        p(traceback.format_exc())
    out.close()
    QtCore.QTimer.singleShot(300, lambda: Gui.getMainWindow().close())

def run():
    from acadfeel import bootstrap, prefs, viewhook, pan, aliases, runner, selection
    mw = Gui.getMainWindow()
    cl = bootstrap.cmdline()
    check("command line dock exists at bottom", mw.dockWidgetArea(cl) == QtCore.Qt.BottomDockWidgetArea, mw.dockWidgetArea(cl))
    check("AutoCAD menu exists", mw.findChild(QtWidgets.QMenu, "AutoCADFeelMenu") is not None)
    for c, sc in [("ACADFeel_Search", "Ctrl+K"), ("ACADFeel_Osnap", "F3"), ("ACADFeel_Grid", "F7"), ("ACADFeel_Ortho", "F8"), ("ACADFeel_FocusCommandLine", "Ctrl+Shift+Space")]:
        act = mw.findChild(QtGui.QAction, c)
        check("shortcut %s bound in main window" % c, act is not None and act.shortcut().toString() == QtGui.QKeySequence(sc).toString(), act.shortcut().toString() if act else None)
    from PySide6 import QtTest
    from acadfeel import search
    QtTest.QTest.keyClick(mw, QtCore.Qt.Key_K, QtCore.Qt.ControlModifier); spin()
    check("Ctrl+K key press opens command search", search._dlg is not None and search._dlg.isVisible())
    search._dlg.close(); spin()
    QtTest.QTest.keyClick(mw, QtCore.Qt.Key_Space, QtCore.Qt.ControlModifier | QtCore.Qt.ShiftModifier); spin()
    check("Ctrl+Shift+Space focuses command line", cl.edit.hasFocus() or QtWidgets.QApplication.focusWidget() is cl.edit, QtWidgets.QApplication.focusWidget())
    missing = [t for t in aliases.command_targets() if t not in Gui.listCommands()]
    p("alias targets not yet registered (lazy Draft):", len(missing))

    doc = FreeCAD.newDocument("plan"); spin()
    # --- preference preset
    View = FreeCAD.ParamGet("User parameter:BaseApp/Preferences/View")
    Gui.runCommand("ACADFeel_Apply"); spin()
    check("Apply command: Revit nav in param", View.GetString("NavigationStyle") == "Gui::RevitNavigationStyle")
    check("Apply command: window select on", viewhook.enabled())
    Gui.runCommand("ACADFeel_Restore"); spin()
    check("Restore command: nav param back", View.GetString("NavigationStyle") != "Gui::RevitNavigationStyle", View.GetString("NavigationStyle"))
    Gui.runCommand("ACADFeel_Apply"); spin()
    # live nav style on the open view
    v = Gui.ActiveDocument.ActiveView
    p("view nav type now:", v.getNavigationType() if hasattr(v, "getNavigationType") else "n/a")

    # --- command line: draw with aliases
    cl.run("L"); spin()
    act = getattr(FreeCAD, "activeDraftCommand", None)
    check("L activates Draft workbench + Draft_Line", Gui.activeWorkbench().name() == "DraftWorkbench" and act is not None, (Gui.activeWorkbench().name(), getattr(act, "featureName", act)))
    cl.run("0,0"); spin(); cl.run("4000,0"); spin(); cl.run("4000,3000"); spin(); cl.run("0,3000"); spin()
    runner.cancel_active(); spin()
    lines = [o for o in doc.Objects if o.Name.startswith(("Line", "Wire"))]
    p("objects after typed coords:", [(o.Name, [tuple(round(c) for c in v.Point) for v in o.Shape.Vertexes]) for o in lines])
    check("typed coordinates created the 0,0 -> 4000,0 line", any([tuple(round(c) for c in v.Point) for v in o.Shape.Vertexes] == [(0, 0, 0), (4000, 0, 0)] for o in lines))
    check("Esc/cancel ends the Draft command", getattr(FreeCAD, "activeDraftCommand", None) is None)
    import Draft
    A = Draft.make_line(FreeCAD.Vector(500, 500, 0), FreeCAD.Vector(1500, 500, 0)); A.Label = "A_inside"
    B = Draft.make_line(FreeCAD.Vector(3000, 1000, 0), FreeCAD.Vector(6000, 1000, 0)); B.Label = "B_straddle"
    C = Draft.make_line(FreeCAD.Vector(8000, 2000, 0), FreeCAD.Vector(9000, 2000, 0)); C.Label = "C_outside"
    circ = Draft.make_circle(400, placement=FreeCAD.Placement(FreeCAD.Vector(2500, 2000, 0), FreeCAD.Rotation())); circ.Label = "D_circle"
    for o_ in (A, B, C, circ):
        o_.ViewObject.LineColor = (0.92, 0.92, 0.92); o_.ViewObject.LineWidth = 3
    doc.recompute(); spin()
    cl.run("ZE"); spin(); cl.run("Z"); cl.run("E"); spin()
    check("Z then E prompt works", cl.ctrl.pending is None)
    cl.run("L"); cl.run(""); spin()
    check("Enter on empty line repeats last command", cl.log.toPlainText().count("Command: L") >= 1, cl.ctrl.last)
    runner.cancel_active(); spin()
    cl.run("CO"); spin()
    cp = FreeCAD.ParamGet("User parameter:BaseApp/Preferences/Mod/Draft").GetBool("CopyMode")
    check("CO runs Draft_Move with CopyMode on", cp is True and getattr(FreeCAD, "activeDraftCommand", None) is not None, cp)
    runner.cancel_active(); spin()
    cl.run("M"); spin()
    check("M runs Draft_Move with CopyMode off", FreeCAD.ParamGet("User parameter:BaseApp/Preferences/Mod/Draft").GetBool("CopyMode") is False)
    runner.cancel_active(); spin()
    cl.run("recangle"); spin()
    check("unknown text offers fuzzy matches", len(cl.ctrl.suggest) > 0 and cl.ctrl.suggest[0][0] == "Draft_Rectangle", [s[0] for s in cl.ctrl.suggest])
    cl.run("1"); spin()
    check("typing 1 runs top suggestion", getattr(FreeCAD, "activeDraftCommand", None) is not None, getattr(getattr(FreeCAD, "activeDraftCommand", None), "featureName", None))
    runner.cancel_active(); spin()
    # Esc key through the real widget
    cl.run("PL"); spin()
    cl.edit.setFocus(); spin()
    QtWidgets.QApplication.sendEvent(cl.edit, QtGui.QKeyEvent(QtCore.QEvent.KeyPress, QtCore.Qt.Key_Escape, QtCore.Qt.NoModifier)); spin()
    check("Esc in command line cancels active command", getattr(FreeCAD, "activeDraftCommand", None) is None)
    # history
    cl.edit.setText(""); cl._history(-1); a = cl.edit.text(); cl._history(-1); b = cl.edit.text()
    check("Up arrow walks history", a != "" and b != "" and a != b, (a, b))
    cl.run("ZE"); spin()
    cl.run("HELP")
    # --- command search popup
    from acadfeel import search
    search.show(); spin(); search._dlg.edit.setText("hatch"); spin()
    first = search._dlg.list.item(0).data(QtCore.Qt.UserRole) if search._dlg.list.count() else None
    check("command search finds Draft_Hatch", first == "Draft_Hatch", [search._dlg.list.item(i).data(QtCore.Qt.UserRole) for i in range(min(4, search._dlg.list.count()))])
    search._dlg.grab().save(SCREENS + "/search_popup.png"); search._dlg.close(); spin()

    # --- selection routine with synthetic rectangles
    Gui.Selection.clearSelection(); spin()
    v = Gui.ActiveDocument.ActiveView
    w, h = v.getSize()
    P = lambda x, y: tuple(v.getPointOnViewport(FreeCAD.Vector(x, y, 0)))
    pA0, pA1 = P(300, 300), P(1700, 800)    # contains A only fully; clips nothing else
    nm = lambda names: sorted(doc.getObject(n).Label for n in names)
    n1, c1 = selection.pick(v, (P(300, 200)[0], P(300, 200)[1]), P(1700, 800))
    p("synthetic window  L->R", nm(n1), "crossing" if c1 else "window")
    check("window selects A only", nm(n1) == ["A_inside"] and not c1)
    n2, c2 = selection.pick(v, P(5000, 2200), P(2000, 600))  # drag right->left touching A? rect spans x 1900..3500
    p("synthetic crossing R->L", nm(n2), "crossing" if c2 else "window")
    n3, c3 = selection.pick(v, P(5000, 2200), P(2000, 600))  # R->L over B (starts x3000) and circle (2100..2900,1600..2400)
    p("synthetic crossing R->L big", nm(n3), "crossing" if c3 else "window")
    check("crossing selects touched B and circle, not A or C", set(nm(n3)) >= {"B_straddle", "D_circle"} and "C_outside" not in nm(n3) and c3)
    n5, _c = selection.pick(v, P(300, 200), P(1700, 800), add=True)
    check("add=True keeps previous selection (Shift behaviour)", sorted(o.Label for o in Gui.Selection.getSelection()) == ["A_inside", "B_straddle", "D_circle"])
    p("selection after add:", sorted(o.Label for o in Gui.Selection.getSelection()))
    n4, c4 = selection.pick(v, P(2000, 600), P(5000, 2200))  # L->R window same rect
    p("synthetic window same rect", nm(n4))
    check("same rect as window drag selects neither B nor circle", "B_straddle" not in nm(n4) and "D_circle" not in nm(n4) and not c4)

    # --- real mouse events through Qt into the Coin callback
    Gui.Selection.clearSelection(); viewhook.install_active(); spin()
    p("hooks installed:", list(viewhook._hooks))
    viewer = [x for x in mw.findChildren(QtWidgets.QWidget) if x.metaObject().className() == "Gui::View3DInventorViewer"][0]
    cands = {"viewport": viewer.viewport(), "viewer": viewer}
    gl = None
    for nm_, wdg in cands.items():
        n0 = viewhook.DEBUG["events"]
        pos = QtCore.QPointF(300, 300)
        QtWidgets.QApplication.sendEvent(wdg, QtGui.QMouseEvent(QtCore.QEvent.MouseMove, pos, wdg.mapToGlobal(pos), QtCore.Qt.NoButton, QtCore.Qt.LeftButton, QtCore.Qt.NoModifier)); spin(3)
        p("target", nm_, wdg.metaObject().className(), "events +", viewhook.DEBUG["events"] - n0)
        if gl is None and viewhook.DEBUG["events"] > n0: gl = wdg
    gl = gl or viewer
    dpr = gl.devicePixelRatioF()
    Lq = lambda pt: QtCore.QPointF(pt[0] / dpr, (h - pt[1]) / dpr)
    def send(typ, pt, btn, btns, mod=QtCore.Qt.NoModifier):
        pos = Lq(pt) if not isinstance(pt, QtCore.QPointF) else pt
        QtWidgets.QApplication.sendEvent(gl, QtGui.QMouseEvent(typ, pos, gl.mapToGlobal(pos), btn, btns, mod)); spin(2)
    T = QtCore.QEvent; Lb = QtCore.Qt.LeftButton; Nb = QtCore.Qt.NoButton
    def drag(p0, p1, hold=False, shot=None, mod=QtCore.Qt.NoModifier):
        send(T.MouseButtonPress, p0, Lb, Lb, mod)
        for i in range(1, 9):
            q = (p0[0] + (p1[0] - p0[0]) * i / 8.0, p0[1] + (p1[1] - p0[1]) * i / 8.0)
            send(T.MouseMove, q, Nb, Lb, mod)
        if shot: v.saveImage(SCREENS + "/" + shot, 1600, 900, "Current"); spin()
        if not hold:
            send(T.MouseButtonRelease, p1, Lb, Nb, mod); spin(8)
    p("events before drag:", viewhook.DEBUG)
    sel = lambda: sorted(o.Label for o in Gui.Selection.getSelection())
    drag(P(300, 200), P(1700, 800), shot="window_drag_blue.png")
    p("events after:", viewhook.DEBUG)
    check("REAL drag left->right = window", sel() == ["A_inside"], sel())
    drag(P(5000, 2200), P(2000, 600), shot="crossing_drag_green.png")
    check("REAL drag right->left = crossing", set(sel()) == {"B_straddle", "D_circle"}, sel())
    # normal click still selects, empty click clears
    mid = P(500, 500); mid = (mid[0] + 40, mid[1])
    send(T.MouseButtonPress, mid, Lb, Lb); send(T.MouseButtonRelease, mid, Lb, Nb); spin(8)
    check("click on a line still selects it", sel() == ["A_inside"], sel())
    empty = P(7000, 4000)
    send(T.MouseButtonPress, empty, Lb, Lb); send(T.MouseButtonRelease, empty, Lb, Nb); spin(8)
    check("click on empty space still clears selection", sel() == [], sel())
    # disabled when toggled off / Draft command running
    Gui.runCommand("ACADFeel_ToggleSelect"); spin()
    drag(P(300, 200), P(1700, 800))
    check("toggle off: drag selects nothing", sel() == [] and not viewhook.enabled(), sel())
    Gui.runCommand("ACADFeel_ToggleSelect"); spin()
    cl.run("L"); spin()
    drag(P(300, 200), P(1700, 800))
    check("while a Draft command runs, drag does not select", sel() == [], sel())
    runner.cancel_active(); spin()
    # shift adds
    drag(P(300, 200), P(1700, 800)); drag(P(5000, 2200), P(2000, 600), mod=QtCore.Qt.ShiftModifier)
    p("shift-add selection:", sel())
    Gui.Selection.clearSelection(); spin()

    # --- pan tool
    cam = v.getCameraNode()
    before = tuple(cam.position.getValue().getValue())
    Gui.Selection.addSelection(doc.Name, A.Name); spin()
    cl.run("P"); spin()
    check("P turns hand tool on", pan.is_on())
    drag(P(2000, 1500), (P(2000, 1500)[0] + 200, P(2000, 1500)[1] - 100))
    after = tuple(cam.position.getValue().getValue())
    p("camera pos before/after pan:", [round(x, 1) for x in before], [round(x, 1) for x in after])
    check("left-drag in pan mode moves the camera", max(abs(a - b) for a, b in zip(before, after)) > 1)
    check("pan does not change selection", sel() == ["A_inside"], sel())
    cl.run("P"); spin()
    check("P again turns hand tool off", not pan.is_on())
    cl.run("ZE"); spin()
    Gui.Selection.clearSelection()
    # screenshots
    mw.resize(1500, 950); spin(10)
    cl.say("screenshot state"); mw.grab().save(SCREENS + "/main_window.png")
    v.saveImage(SCREENS + "/view_plan.png", 1600, 900, "Current")
    p("done")
    for d in list(FreeCAD.listDocuments().values()): FreeCAD.closeDocument(d.Name)
QtCore.QTimer.singleShot(2500, wait_ready)
