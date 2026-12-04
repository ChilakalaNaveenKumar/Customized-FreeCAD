import os, sys, traceback, time, math
exec(open(os.path.expanduser("~/workarea/ai-cad/humantest/common.py")).read())
FreeCAD.ParamGet("User parameter:BaseApp/Preferences/Mod/BIM").SetBool("FirstTime", False)
sys.path.insert(0, os.path.expanduser("~/workarea/ai-cad/addon/AutoCADFeel"))
from PySide6 import QtWidgets, QtCore, QtGui
G = FreeCADGui
SHOTS = os.path.expanduser("~/workarea/ai-cad/addon/screens")
def spin(n=6):
    for _ in range(n):
        QtWidgets.QApplication.processEvents(); G.updateGui(); time.sleep(0.03)
def mark(m): log("MARK", m)
def check(l, ok, x=""): log(("PASS " if ok else "FAIL ") + l + ((" | " + str(x)) if x != "" else ""))
def tbs():
    out = {}
    for t in MW.findChildren(QtWidgets.QToolBar):
        a = MW.toolBarArea(t)
        if a == QtCore.Qt.NoToolBarArea or not t.isVisible(): continue
        g = t.geometry(); out[t.objectName()] = (a.value, g.y(), g.x(), MW.toolBarBreak(t))
    return out
def wbtest():
    from acadfeel import commands
    commands.register(); spin()
    mark("pre-draft"); G.activateWorkbench("DraftWorkbench"); spin(20); mark("draft-active")
    before = tbs(); log("before", sorted(before.items(), key=lambda kv: (kv[1][0], kv[1][1], kv[1][2])))
    mark("apply"); G.runCommand("ACADFeel_Apply"); spin(30); mark("applied")
    log("applied; toolbars", sorted(tbs()))
    for wb in ("AssemblyWorkbench", "DraftWorkbench", "CAMWorkbench", "BIMWorkbench", "DraftWorkbench"):
        mark(wb)
        try: G.activateWorkbench(wb)
        except Exception as e: log("wb fail", wb, e)
        spin(30); time.sleep(0.5); spin(10)
    G.activateWorkbench("DraftWorkbench"); spin(30)
    mark("restore"); G.runCommand("ACADFeel_Restore"); spin(30); time.sleep(0.5); spin(20)
    after = tbs(); log("after", sorted(after.items(), key=lambda kv: (kv[1][0], kv[1][1], kv[1][2])))
    for n in ("Workbench", "Draft tray"):
        check("restore %s same place" % n, n not in before or before.get(n) == after.get(n) or (before[n][:2] == after.get(n, (0, 0))[:2] and abs(before[n][2] - after[n][2]) < 8), (before.get(n), after.get(n)))
    check("all toolbars same order", sorted(before, key=lambda k: before[k][:3]) == sorted(after, key=lambda k: after[k][:3]))
    for k in before:
        if before[k][:2] != after.get(k, (0, 0))[:2]: log("DIFF", k, before[k], after.get(k))
def orbittest():
    from acadfeel import orbit, viewhook, commands
    d = FreeCAD.newDocument("o"); b = d.addObject("Part::Box", "Box"); d.recompute()
    v = G.ActiveDocument.ActiveView; v.viewIsometric(); G.SendMsgToActiveView("ViewFit"); spin(10)
    viewhook.set_enabled(True); viewhook.install_active(); spin()
    gl = [x for x in MW.findChildren(QtWidgets.QWidget) if x.metaObject().className() == "Gui::View3DInventorViewer"][0]
    dpr = gl.devicePixelRatioF(); w, h = v.getSize()
    T = QtCore.QEvent; L = QtCore.Qt.LeftButton; N = QtCore.Qt.NoButton; M = QtCore.Qt
    def send(t, pos, btn, btns):
        QtWidgets.QApplication.sendEvent(gl, QtGui.QMouseEvent(t, pos, gl.mapToGlobal(pos), btn, btns, M.NoModifier)); spin(2)
    def drag(dx, dy):
        a = QtCore.QPointF(w / 2 / dpr, h / 2 / dpr); b = QtCore.QPointF(a.x() + dx, a.y() + dy)
        send(T.MouseButtonPress, a, L, L)
        for i in range(1, 9): send(T.MouseMove, QtCore.QPointF(a.x() + dx * i / 8, a.y() + dy * i / 8), N, L)
        send(T.MouseButtonRelease, b, L, N); spin(6)
    cam = v.getCameraNode()
    def cs():
        p = cam.position.getValue(); q = cam.orientation.getValue()
        up = q.multVec(__import__("pivy.coin", fromlist=["x"]).SbVec3f(0, 1, 0))
        return [round(x, 2) for x in p], [round(x, 3) for x in up]
    G.runCommand("ACADFeel_Orbit"); spin()
    c0 = cs(); log("start", c0); v.saveImage(SHOTS + "/orbit_0_start.png", 1000, 700, "Current")
    for name, dx, dy in (("h+", 120, 0), ("h-", -240, 0), ("v-up", 0, -80), ("v-down", 0, 400), ("v-up2", 0, -900)):
        drag(dx, dy); c = cs(); log(name, c); v.saveImage(SHOTS + "/orbit_%s.png" % name, 1000, 700, "Current")
        r = math.sqrt(sum((a - b) ** 2 for a, b in zip(c[0], [5, 5, 5])))
        log("  radius to box centre", round(r, 2), "up z", c[1][2])
        check("up not flipped after " + name, c[1][2] >= -0.01)
    for cm in ("persp", "ortho"):
        G.runCommand("ACADFeel_Orbit"); spin()
        (v.setCameraType("Orthographic") if cm == "ortho" else v.setCameraType("Perspective")); v.viewIsometric(); spin(40)
        cam = v.getCameraNode(); G.runCommand("ACADFeel_Orbit"); spin()
        a = cs(); drag(150, 0); b = cs(); log(cm, "h drag", a, b)
        check(cm + " horizontal drag keeps height", abs(a[0][2] - b[0][2]) < 0.05 and abs(a[1][2] - b[1][2]) < 0.01, (a, b))
        check(cm + " horizontal drag moved camera", a[0] != b[0])
    G.runCommand("ACADFeel_Orbit")
def go():
    try: wbtest()
    except Exception: log("EXC wb", traceback.format_exc())
    try: orbittest()
    except Exception: log("EXC orbit", traceback.format_exc())
    log("DONE")
MW.showMaximized(); MW.resize(1496, 900)
QtCore.QTimer.singleShot(3000, go)
ready("fixb")
