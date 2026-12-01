import os, json
exec(open(os.path.expanduser("~/workarea/ai-cad/humantest/common.py")).read())
from PySide import QtWidgets
FreeCAD.ParamGet("User parameter:BaseApp/Preferences/Mod/BIM").SetBool("FirstTime", False)
Gui = FreeCADGui
def run():
    out = {}
    try:
        FreeCAD.newDocument("a"); Gui.activateWorkbench("BIMWorkbench"); Gui.updateGui()
        
        ov = [w for w in MW.findChildren(QtWidgets.QWidget) if w.objectName()=="OverlayRight"][0]
        ov0 = [w for w in MW.findChildren(QtWidgets.QWidget) if w.objectName()=="OverlayRight"][0]; ov0.actions()[1].trigger(); Gui.updateGui()
        out["vis"] = [ov.isVisible(), ov.width(), ov.x(), ov.height(), ov.mapTo(MW, QtCore.QPoint(0,0)).x()]
        out["cls"] = [(type(ov).__name__)]
        # try hot-reload via params
        g = FreeCAD.ParamGet("User parameter:BaseApp/Preferences/MainWindow/DockWindows/OverlayRight")
        out["props"] = {p: ov.property(p) for p in ("effectWidth","animation")}
        # simulate drag on left edge
        def ev(t, x, y, btn=QtCore.Qt.LeftButton, buttons=QtCore.Qt.LeftButton):
            pt = QtCore.QPointF(x, y); gp = ov.mapToGlobal(pt.toPoint())
            e = QtGui.QMouseEvent(t, pt, QtCore.QPointF(gp), btn, buttons, QtCore.Qt.NoModifier)
            QtWidgets.QApplication.sendEvent(ov, e)
        w0 = ov.width(); y = ov.height()//2
        out["cursorbefore"] = 1
        ev(QtCore.QEvent.MouseMove, 2, y, QtCore.Qt.NoButton, QtCore.Qt.NoButton)
        ev(QtCore.QEvent.MouseButtonPress, 2, y)
        ev(QtCore.QEvent.MouseMove, 2+54, y)
        ev(QtCore.QEvent.MouseButtonRelease, 2+54, y, buttons=QtCore.Qt.NoButton)
        Gui.updateGui()
        out["drag"] = [w0, ov.width()]
        out["ovl"] = [(c.metaObject().className(), c.objectName(), c.isVisible(), [c.x(),c.y(),c.width(),c.height()], c.parent().objectName() if c.parent() else None) for c in MW.findChildren(QtWidgets.QWidget) if "Overlay" in c.metaObject().className() or "Drag" in c.metaObject().className()]
        out["handles"] = [(c.metaObject().className(), c.objectName(), [c.x(), c.y(), c.width(), c.height()]) for c in ov.findChildren(QtWidgets.QWidget) if "andle" in c.metaObject().className() or "Splitter" in c.metaObject().className()]
    except Exception:
        import traceback; out["err"] = traceback.format_exc()
    json.dump(out, open(os.path.expanduser("~/workarea/ai-cad/addon/test/p7.json"), "w"), indent=1, default=str)
    log("DONE")
from PySide import QtGui
QtCore.QTimer.singleShot(4000, run)
ready("p7")
