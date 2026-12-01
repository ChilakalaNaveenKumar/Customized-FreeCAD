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
        out["ov_children"] = [(c.metaObject().className(), c.objectName()) for c in ov.findChildren(QtWidgets.QWidget)][:40]
        out["menus"] = []
        for m in ov.findChildren(QtWidgets.QMenu):
            out["menus"].append([(a.text(), a.isCheckable(), a.isChecked()) for a in m.actions()])
        for c in ov.findChildren(QtWidgets.QToolButton):
            out.setdefault("tb", []).append((c.objectName(), c.toolTip(), [(a.text(), a.isCheckable(), a.isChecked()) for a in c.actions()]))
        for a in ov.actions(): out.setdefault("acts", []).append((a.text(), a.toolTip(), a.isCheckable(), a.isChecked()))
        for d in MW.findChildren(QtWidgets.QDockWidget):
            if d.objectName()=="Tasks":
                out["tasksdock"] = [d.isVisible(), d.width(), d.parent().metaObject().className()]
                tb = d.titleBarWidget()
                if tb: out["titlebar"] = [(c.metaObject().className(), c.toolTip(), [(a.text(), a.isCheckable(), a.isChecked()) for a in c.actions()]) for c in tb.findChildren(QtWidgets.QWidget)]
        FreeCAD.saveParameter()
        t = open(FreeCAD.ConfigGet("UserParameter")).read()
        out["cfg"] = t
    except Exception:
        import traceback; out["err"] = traceback.format_exc()
    json.dump(out, open(os.path.expanduser("~/workarea/ai-cad/addon/test/p4.json"), "w"), indent=1, default=str)
    log("DONE")
QtCore.QTimer.singleShot(4000, run)
ready("p4")
