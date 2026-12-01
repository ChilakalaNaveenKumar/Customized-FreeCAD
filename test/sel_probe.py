import os
exec(open(os.path.expanduser("~/workarea/ai-cad/humantest/common.py")).read())
import time
from PySide6 import QtWidgets, QtCore, QtGui
import Draft
from FreeCAD import Vector as V
def spin(n=4):
    for _ in range(n):
        QtWidgets.QApplication.processEvents(); FreeCADGui.updateGui(); time.sleep(0.03)
def go():
    d = FreeCAD.newDocument("p"); FreeCADGui.activateWorkbench("DraftWorkbench")
    A = Draft.make_line(V(0,0,0), V(100,0,0)); B = Draft.make_line(V(0,50,0), V(100,50,0))
    for o in (A,B): o.ViewObject.LineWidth = 4
    d.recompute(); v = FreeCADGui.ActiveDocument.ActiveView; v.viewTop(); FreeCADGui.SendMsgToActiveView("ViewFit"); spin(10)
    w, h = v.getSize()
    viewer = [x for x in MW.findChildren(QtWidgets.QWidget) if x.metaObject().className() == "Gui::View3DInventorViewer"][0]
    gl = viewer
    dpr = gl.devicePixelRatioF()
    def P(x,y): p = v.getPointOnViewport(V(x,y,0)); return QtCore.QPointF(p[0]/dpr, (h-p[1])/dpr)
    def send(t, pos, btn, btns, mod):
        QtWidgets.QApplication.sendEvent(gl, QtGui.QMouseEvent(t, pos, gl.mapToGlobal(pos), btn, btns, mod)); spin(2)
    sel = lambda: sorted(o.Name for o in FreeCADGui.Selection.getSelection())
    T = QtCore.QEvent; L = QtCore.Qt.LeftButton; N = QtCore.Qt.NoButton
    log("cmds", [c for c in FreeCADGui.listCommands() if "larif" in c or "SelectionCycl" in c or "Select" in c and "Std" in c])
    c = FreeCADGui.Command.get("Std_SelBack") if False else None
    log("snapper", hasattr(FreeCADGui, "Snapper"), [a for a in dir(FreeCADGui.Snapper) if "act" in a.lower()] if hasattr(FreeCADGui, "Snapper") else None)
    for pt in (P(50,0), ):
        for yy in (pt.y()*dpr, h - pt.y()*dpr):
            log("objinfo", (pt.x()*dpr, yy), v.getObjectInfo((int(pt.x()*dpr), int(yy))))
        log("objinfoQt", v.getObjectInfo((int(pt.x()), int(pt.y()))))
        log("size", v.getSize(), dpr, gl.size(), gl.viewport().size() if hasattr(gl,"viewport") else None)
    ready("probe")
QtCore.QTimer.singleShot(2500, go)
