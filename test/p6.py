import os, json
exec(open(os.path.expanduser("~/workarea/ai-cad/humantest/common.py")).read())
from PySide import QtWidgets
FreeCAD.ParamGet("User parameter:BaseApp/Preferences/Mod/BIM").SetBool("FirstTime", False)
Gui = FreeCADGui
def cfg():
    FreeCAD.saveParameter(); return open(FreeCAD.ConfigGet("UserParameter")).read()
def run():
    out = {}
    try:
        FreeCAD.newDocument("a"); Gui.activateWorkbench("BIMWorkbench"); Gui.updateGui()
        ov = [w for w in MW.findChildren(QtWidgets.QWidget) if w.objectName()=="OverlayRight"][0]
        log("a"); base = cfg(); log("b")
        out["act_states0"] = [(a.toolTip()[:40], a.isCheckable(), a.isChecked()) for a in ov.actions()]
        ov.actions()[1].trigger(); Gui.updateGui()
        log("c"); t = cfg(); log("d")
        out["act_states1"] = [(a.toolTip()[:40], a.isCheckable(), a.isChecked()) for a in ov.actions()]
        import difflib
        out["diff"] = [l for l in difflib.unified_diff(base.splitlines(), t.splitlines(), lineterm="", n=0)][:60]
        ov.actions()[1].trigger(); Gui.updateGui()
        out["vis_after2"] = [ov.isVisible(), ov.width()]
        log("e")
        g = FreeCAD.ParamGet("User parameter:BaseApp/Preferences/MainWindow/DockWindows/OverlayRight")
        g.SetInt("Width", 380)
        for c in ("Std_DockOverlayAll","Std_DockOverlayAll"):
            Gui.runCommand(c); Gui.updateGui(); out.setdefault("wexp", []).append([c, ov.isVisible(), ov.width()])
        log("f")
        dock = [d for d in MW.findChildren(QtWidgets.QDockWidget) if d.objectName()=="Tasks"][0]
        tv = dock.widget()
        def boxes(): return [(w.metaObject().className()) for w in tv.findChildren(QtWidgets.QWidget) if w.metaObject().className()=="Gui::TaskView::TaskBox"] 
        log("g"); out["boxes_default"] = len(boxes())
        gg = FreeCAD.ParamGet("User parameter:BaseApp/Preferences/General"); gg.SetBool("ShowTaskWatcher", False)
        Gui.updateGui(); Gui.activateWorkbench("DraftWorkbench"); Gui.activateWorkbench("BIMWorkbench"); Gui.updateGui()
        out["boxes_off"] = len(boxes())
        out["gen_contents"] = [c for c in gg.GetContents() if "Watcher" in c[1]]
        out["wb_signal_test"] = "ok"
    except Exception:
        import traceback; out["err"] = traceback.format_exc()
    json.dump(out, open(os.path.expanduser("~/workarea/ai-cad/addon/test/p6.json"), "w"), indent=1, default=str)
    log("DONE")
QtCore.QTimer.singleShot(4000, run)
ready("p6")
