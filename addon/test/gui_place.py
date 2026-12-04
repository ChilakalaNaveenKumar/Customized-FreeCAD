# GUI check for DO / WI: real mouse events on a copy of the sample house. Run: launch2.sh place dev <this file>
import os, shutil, time, traceback
exec(open(os.path.expanduser("~/workarea/ai-cad/humantest/common.py")).read())
from PySide import QtCore, QtGui, QtWidgets
from PySide6 import QtTest
import FreeCAD, FreeCADGui as Gui
from FreeCAD import Vector as V
SCREENS = os.path.expanduser("~/workarea/ai-cad/addon/screens")
for k, v in (("Mod/BIM", "FirstTime"), ("General", "FirstRun")):
    FreeCAD.ParamGet("User parameter:BaseApp/Preferences/" + k).SetBool(v, False)
src = os.path.expanduser("~/workarea/ai-cad/cases/04_house/house.FCStd")
dst = os.path.join(os.path.dirname(LOG), "house_place.FCStd"); shutil.copy(src, dst)
doc = FreeCAD.openDocument(dst)

def spin(n=6):
    for _ in range(n):
        QtWidgets.QApplication.processEvents(); Gui.updateGui(); time.sleep(0.03)
def check(label, ok, extra=""):
    log(("PASS " if ok else "FAIL ") + label, extra)

def run():
    from acadfeel import bootstrap, openings
    Gui.activateWorkbench("BIMWorkbench"); Gui.runCommand("ACADFeel_Apply"); spin(20)
    for w in MW.findChildren(QtWidgets.QMdiSubWindow):
        if "house" in w.windowTitle(): w.mdiArea().setActiveSubWindow(w)
    v = Gui.ActiveDocument.ActiveView; v.viewTop(); v.fitAll(); spin(10)
    cl = bootstrap.cmdline()
    viewer = [x for x in MW.findChildren(QtWidgets.QWidget) if x.metaObject().className() == "Gui::View3DInventorViewer"][0]
    gl = viewer
    for x in (viewer.viewport(), viewer):
        n0 = __import__("acadfeel.viewhook", fromlist=["x"]).DEBUG["events"]
        QtWidgets.QApplication.sendEvent(x, QtGui.QMouseEvent(QtCore.QEvent.MouseMove, QtCore.QPointF(300, 300), x.mapToGlobal(QtCore.QPointF(300, 300)), QtCore.Qt.NoButton, QtCore.Qt.LeftButton, QtCore.Qt.NoModifier)); spin(3)
        if __import__("acadfeel.viewhook", fromlist=["x"]).DEBUG["events"] > n0: gl = x; break
    dpr = gl.devicePixelRatioF(); h = v.getSize()[1]
    def click(pt3):
        p = v.getPointOnViewport(pt3); pos = QtCore.QPointF(p[0] / dpr, (h - p[1]) / dpr)
        for t, b, bs in ((QtCore.QEvent.MouseButtonPress, QtCore.Qt.LeftButton, QtCore.Qt.LeftButton), (QtCore.QEvent.MouseButtonRelease, QtCore.Qt.LeftButton, QtCore.Qt.NoButton)):
            QtWidgets.QApplication.sendEvent(gl, QtGui.QMouseEvent(t, pos, gl.mapToGlobal(pos), b, bs, QtCore.Qt.NoModifier)); spin(3)
        spin(10)
    def typed(field, text):
        field.setFocus(); field.selectAll(); QtTest.QTest.keyClicks(field, text); spin(2)
    def shots(tag):
        for name, fn in (("top", v.viewTop), ("front", v.viewFront), ("left", v.viewLeft), ("iso", v.viewIsometric)):
            fn(); v.fitAll(); spin(8); v.saveImage(SCREENS + "/place_%s_%s.png" % (tag, name), 1400, 900, "Current"); spin(3)
        v.viewTop(); v.fitAll(); spin(5)
    wall, win_ = doc.Wall, None
    ev = lambda: len([o for o in doc.Objects if o.Label.startswith(("Door", "Window"))])
    n_before = len(doc.Objects); vol0 = wall.Shape.Volume
    # 1. DO from the command line, click the front wall, Enter at once = defaults
    cl.run("DO"); spin(5)
    check("DO waits for a wall click", openings._session["obs"] is not None and openings._session["hint"] is not None)
    click(V(5850, 0, 3000)); panel = openings._session["panel"]
    log("DBG gl", gl.metaObject().className(), "sel", [o.Name for o in Gui.Selection.getSelection()], "obs", openings._session["obs"], v.getPointOnViewport(V(5850, 0, 3000)), v.getSize(), dpr)
    check("click on wall opens the panel", panel is not None and panel.isVisible())
    if panel is None: return
    f = panel.fields
    check("offset prefilled so the door is centred on the click", abs(float(f["offset"].text()) - 5400) < 40, f["offset"].text())
    check("door defaults 900 x 2100, sill 0", (f["width"].text(), f["height"].text(), f["sill"].text()) == ("900", "2100", "0"))
    panel.grab().save(SCREENS + "/place_panel.png")
    QtTest.QTest.keyClick(f["offset"], QtCore.Qt.Key_Return); spin(15)
    d1 = [o for o in doc.Objects if o.Label.startswith("Door")]
    b = d1[-1].Shape.BoundBox if d1 else None
    check("Enter placed the door at 5400..6300, z 0..2100 inside the wall", b is not None and abs(b.XMin - float(f["offset"].text())) < 2 and abs(b.XMax - b.XMin - 900) < 2 and abs(b.ZMin) < 2 and abs(b.ZMax - 2100) < 2 and b.YMin >= -101 and b.YMax <= 101, b)
    check("front wall lost volume and panel closed", wall.Shape.Volume < vol0 - 900 * 2100 * 190 and openings._session["panel"] is None, vol0 - wall.Shape.Volume)
    names0 = [o.Name for o in doc.Objects]
    # 2. WI: left wall, offset typed as 2.8m (from the segment start)
    cl.run("WI"); spin(5); click(V(0, 5600, 3000)); panel = openings._session["panel"]
    check("WI opens panel with window defaults", panel is not None and (panel.fields["width"].text(), panel.fields["height"].text(), panel.fields["sill"].text()) == ("1200", "1200", "900"))
    if panel is None: return
    typed(panel.fields["offset"], "2.8m")
    panel.grab().save(SCREENS + "/place_panel_window.png")
    QtTest.QTest.keyClick(panel.fields["offset"], QtCore.Qt.Key_Return); spin(15)
    wins = [o for o in doc.Objects if o.Name not in names0 and o.Label.startswith("Window")]
    b = wins[-1].Shape.BoundBox if wins else None
    check("window at y 5000..6200 (2.8 m from start), sill 900, top 2100, centred in the 200 wall", b is not None and abs(b.YMin - 5000) < 2 and abs(b.YMax - 6200) < 2 and abs(b.ZMin - 900) < 2 and abs(b.ZMax - 2100) < 2 and b.XMin >= -101 and b.XMax <= 101, b)
    shots("done")
    # 3. one undo step each
    n_now = len(doc.Objects); doc.undo(); spin(5); doc.undo(); spin(5)
    check("two undos remove both openings", len(doc.Objects) == n_before and abs(wall.Shape.Volume - vol0) < 1, (len(doc.Objects), n_before))
    # 4. Esc cancels (waiting state and panel state)
    cl.run("DOOR"); spin(5)
    QtTest.QTest.keyClick(MW, QtCore.Qt.Key_Escape); spin(5)
    check("Esc while waiting cancels", openings._session["obs"] is None and openings._session["hint"] is None)
    cl.run("DO"); spin(5); click(V(5850, 0, 3000)); p = openings._session["panel"]
    QtTest.QTest.keyClick(p.fields["width"], QtCore.Qt.Key_Escape); spin(5)
    check("Esc in panel cancels, nothing added", openings._session["panel"] is None and len(doc.Objects) == n_before)
    # 5. bad input keeps the panel open with a message
    cl.run("DO"); spin(5); click(V(5850, 0, 3000)); p = openings._session["panel"]
    typed(p.fields["sill"], "1500"); QtTest.QTest.keyClick(p.fields["sill"], QtCore.Qt.Key_Return); spin(5)
    check("taller-than-wall rejected, panel stays", openings._session["panel"] is not None and "taller" in p.status.text(), p.status.text())
    p.grab().save(SCREENS + "/place_panel_error.png"); openings.cancel()
    MW.grab().save(SCREENS + "/place_ribbon.png")
    log("DONE")

def go():
    try: run()
    except Exception: log("ERR " + traceback.format_exc())
QtCore.QTimer.singleShot(3500, go)
ready("place")
