import os, json
exec(open(os.path.expanduser("~/workarea/ai-cad/humantest/common.py")).read())
from PySide import QtWidgets
FreeCAD.ParamGet("User parameter:BaseApp/Preferences/Mod/BIM").SetBool("FirstTime", False)
Gui = FreeCADGui
out = {}
def inspect_dlg():
    log('tops', [w.metaObject().className() for w in QtWidgets.QApplication.topLevelWidgets() if w.isVisible()])
    try:
        for w in QtWidgets.QApplication.topLevelWidgets():
            if "Preferences" in w.metaObject().className() and w.isVisible():
                for c in w.findChildren(QtWidgets.QWidget):
                    n = c.objectName()
                    if n in ("showTaskWatcherCheckBox","overlayAutoHideCheckBox","hideTabBarCheckBox"):
                        out[n] = {"prefPath": c.property("prefPath"), "prefEntry": c.property("prefEntry"), "checked": c.isChecked()}
                out['n']=len(w.findChildren(QtWidgets.QCheckBox)); out['names']=[c.objectName() for c in w.findChildren(QtWidgets.QCheckBox)][:80]
                json.dump(out, open(os.path.expanduser('~/workarea/ai-cad/addon/test/p3.json'), 'w'), indent=1, default=str); log('DONE')
                w.reject() if hasattr(w,'reject') else w.close()
    except Exception:
        import traceback; out["err2"] = traceback.format_exc()
def run():
    try:
        QtCore.QTimer.singleShot(2500, inspect_dlg)
        Gui.showPreferences("Display", 1) if False else None
    except Exception:
        import traceback; out["err"] = traceback.format_exc()
def step2():
    try:
        Gui.runCommand("Std_DockOverlayToggleRight")
        Gui.runCommand("Std_DockOverlayToggleRight")
        FreeCAD.saveParameter()
        out["cfgtext"] = open(FreeCAD.ConfigGet("UserParameter")).read()
    except Exception:
        import traceback; out["err3"] = traceback.format_exc()
    json.dump(out, open(os.path.expanduser("~/workarea/ai-cad/addon/test/p3.json"), "w"), indent=1, default=str)
    log("DONE")
def prefs():
    QtCore.QTimer.singleShot(3000, inspect_dlg)
    QtCore.QTimer.singleShot(5500, step2)
    try: Gui.showPreferences("Display")
    except Exception as e: out["pe"]=str(e)
QtCore.QTimer.singleShot(4000, prefs)
ready("p3")
