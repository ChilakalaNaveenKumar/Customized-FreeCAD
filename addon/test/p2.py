import os, json
exec(open(os.path.expanduser("~/workarea/ai-cad/humantest/common.py")).read())
from PySide import QtWidgets
FreeCAD.ParamGet("User parameter:BaseApp/Preferences/Mod/BIM").SetBool("FirstTime", False)
Gui = FreeCADGui
out = {}
def dump():
    FreeCAD.saveParameter()
    cfg = FreeCAD.ConfigGet("UserParameter") if False else None
def run():
    try:
        out["ovl"] = []
        for w in MW.findChildren(QtWidgets.QWidget):
            if w.metaObject().className() in ("Gui::OverlayTabWidget","Gui::OverlayProxyWidget"):
                out["ovl"].append((w.metaObject().className(), w.objectName(), w.isVisible(), [w.width(), w.height()],
                   [(a.objectName(), a.text(), a.isCheckable(), a.isChecked()) for a in w.actions()]))
        for w in MW.findChildren(QtWidgets.QDockWidget):
            out.setdefault("dock", []).append((w.objectName(), w.isVisible(), w.parent().metaObject().className(), w.parent().objectName()))
        out["props"] = {}
        for w in MW.findChildren(QtWidgets.QWidget):
            if w.metaObject().className() == "Gui::OverlayTabWidget":
                mo = w.metaObject()
                out["props"][w.objectName()] = [mo.property(i).name() for i in range(mo.propertyCount())]
                out["slots"] = [mo.method(i).methodSignature().data().decode() for i in range(mo.methodCount())][:60]
        out["cmds"] = [c for c in Gui.listCommands() if "Overlay" in c or "Dock" in c]
        out["cmdinfo"] = {c: Gui.Command.get(c).getInfo() for c in out["cmds"]}
        out["cfg"] = FreeCAD.ConfigGet("UserParameter")
    except Exception:
        import traceback; out["err"] = traceback.format_exc()
    json.dump(out, open(os.path.expanduser("~/workarea/ai-cad/addon/test/p2.json"), "w"), indent=1, default=str)
    log("DONE")
QtCore.QTimer.singleShot(4000, run)
ready("p2")
