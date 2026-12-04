import os, json
exec(open(os.path.expanduser("~/workarea/ai-cad/humantest/common.py")).read())
from PySide import QtWidgets
FreeCAD.ParamGet("User parameter:BaseApp/Preferences/Mod/BIM").SetBool("FirstTime", False)
Gui = FreeCADGui
def snap():
    FreeCAD.saveParameter()
    t = open(FreeCAD.ConfigGet("UserParameter")).read()
    i = t.find('Name="OverlayRight"'); return t[i:i+500]
def run():
    out = {}
    try:
        log('s0'); FreeCAD.newDocument("a"); Gui.activateWorkbench("BIMWorkbench"); Gui.updateGui()
        ov = [w for w in MW.findChildren(QtWidgets.QWidget) if w.objectName()=="OverlayRight"][0]
        log('s1'); out["before"] = snap(); out["w0"] = [ov.width(), ov.isVisible()]
        acts = ov.actions()
        log('s2'); acts[1].trigger(); Gui.updateGui(); log('s3')
        out["after_auto"] = snap(); out["w1"] = [ov.width(), ov.isVisible()]
        acts[1].trigger(); Gui.updateGui()
        out["after_auto2"] = snap()
        log('s4')
        g = FreeCAD.ParamGet("User parameter:BaseApp/Preferences/MainWindow/DockWindows/OverlayRight")
        g.SetInt("Width", 380)
        log('s5'); Gui.runCommand("Std_DockOverlayToggleRight"); Gui.updateGui(); log('s6'); Gui.runCommand("Std_DockOverlayToggleRight"); Gui.updateGui()
        out["w2"] = [ov.width(), ov.isVisible()]
        out["after_param"] = snap()
        out["cmds"] = [c for c in Gui.listCommands() if "Task" in c or "View" in c and "Std_" in c and ("Combo" in c or "Prop" in c or "Tree" in c)]
        out["wbsig"] = str(MW.workbenchActivated)
    except Exception:
        import traceback; out["err"] = traceback.format_exc()
    json.dump(out, open(os.path.expanduser("~/workarea/ai-cad/addon/test/p5.json"), "w"), indent=1, default=str)
    log("DONE")
QtCore.QTimer.singleShot(4000, run)
ready("p5")
