import os, json
exec(open(os.path.expanduser("~/workarea/ai-cad/humantest/common.py")).read())
from PySide import QtWidgets, QtGui
FreeCAD.ParamGet("User parameter:BaseApp/Preferences/Mod/BIM").SetBool("FirstTime", False)
Gui = FreeCADGui
def run():
    out = {}
    try:
        FreeCAD.newDocument("a"); Gui.activateWorkbench("BIMWorkbench"); Gui.updateGui()
        ov = [w for w in MW.findChildren(QtWidgets.QWidget) if w.objectName()=="OverlayRight"][0]
        ov.actions()[1].trigger(); Gui.updateGui()
        grip = [c for c in ov.findChildren(QtWidgets.QWidget) if c.metaObject().className()=="Gui::OverlaySizeGrip"][0]
        out["w0"] = [ov.width(), ov.x(), grip.isVisible()]
        def send(t, gx, gy, buttons):
            lp = grip.mapFromGlobal(QtCore.QPoint(gx, gy))
            e = QtGui.QMouseEvent(t, QtCore.QPointF(lp), QtCore.QPointF(gx, gy), QtCore.Qt.LeftButton if t != QtCore.QEvent.MouseMove else QtCore.Qt.NoButton, buttons, QtCore.Qt.NoModifier)
            QtWidgets.QApplication.sendEvent(grip, e)
        c = grip.mapToGlobal(QtCore.QPoint(3, 10)); gx, gy = c.x(), c.y()
        send(QtCore.QEvent.MouseButtonPress, gx, gy, QtCore.Qt.LeftButton)
        for k in range(1, 7):
            send(QtCore.QEvent.MouseMove, gx + 9*k, gy, QtCore.Qt.LeftButton)
        send(QtCore.QEvent.MouseButtonRelease, gx + 54, gy, QtCore.Qt.NoButton)
        Gui.updateGui(); 
        out["w1"] = [ov.width(), ov.x()]
        FreeCAD.saveParameter(); t = open(FreeCAD.ConfigGet("UserParameter")).read(); i = t.find('Name="OverlayRight"'); out["cfg"] = t[i:i+300]
    except Exception:
        import traceback; out["err"] = traceback.format_exc()
    json.dump(out, open(os.path.expanduser("~/workarea/ai-cad/addon/test/p8.json"), "w"), indent=1, default=str)
    log("DONE")
QtCore.QTimer.singleShot(4000, run)
ready("p8")
