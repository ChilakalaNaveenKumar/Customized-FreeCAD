import os, json
exec(open(os.path.expanduser("~/workarea/ai-cad/humantest/common.py")).read())
from PySide import QtWidgets
FreeCAD.ParamGet("User parameter:BaseApp/Preferences/Mod/BIM").SetBool("FirstTime", False)
Gui = FreeCADGui
out = {}
def run():
    try:
        for wb in ["DraftWorkbench","BIMWorkbench","CAMWorkbench","SketcherWorkbench","PartDesignWorkbench"]:
            try: Gui.activateWorkbench(wb); Gui.updateGui()
            except Exception as e: log("wbfail", wb, e)
        cmds = set(Gui.listCommands()); out["ncmds"] = len(cmds)
        want = "Arch_Wall Arch_Window BIM_Door Arch_Door BIM_Slab BIM_Beam BIM_Column Arch_Stairs Arch_Roof Arch_SectionPlane Arch_Level BIM_Level CAM_Job CAM_Profile CAM_Pocket_Shape CAM_Pocket CAM_Drilling CAM_Adaptive CAM_MillFace CAM_Simulator CAM_SimulatorGL CAM_Post PartDesign_Pad PartDesign_Pocket PartDesign_Fillet PartDesign_Chamfer PartDesign_Body Sketcher_NewSketch Draft_Snap_Lock Draft_Snap_Grid Draft_ToggleGrid Draft_Snap_Ortho Draft_Snap_Angle Draft_Snap_Dimensions Std_ToggleVisibility Std_Measure BIM_TogglePanels Std_PropertyView Std_SelectionView Std_ComboView Std_TreeView Std_TaskView Std_DockOverlayToggleRight Std_DockOverlayAll Arch_Space Std_DlgMacroExecute Std_MacroStepOver Std_MacroStepInto Std_MacroStopDebug Draft_Snap_Near".split()
        out["want"] = {w: (w in cmds) for w in want}
        out["shortcuts"] = {w: Gui.Command.get(w).getShortcut() for w in want if w in cmds}
        out["f"] = {c: Gui.Command.get(c).getShortcut() for c in cmds if Gui.Command.get(c).getShortcut() and any(k in Gui.Command.get(c).getShortcut() for k in ("F3","F7","F8","F10","F12","Ctrl+1","Ctrl+0","Space"))}
        out["docks"] = [(d.objectName(), d.isVisible(), d.width()) for d in MW.findChildren(QtWidgets.QDockWidget)]
        out["sb"] = [(w.metaObject().className(), w.objectName()) for w in MW.statusBar().children() if isinstance(w, QtWidgets.QWidget)]
        out["sigs"] = [m for m in dir(MW) if "orkbench" in m]
        g = FreeCAD.ParamGet("User parameter:BaseApp/Preferences/Shortcut")
        out["shortcutparams"] = g.GetContents()
        for p in ["View","DockWindows","MainWindow","Mod/BIM","Mod/Draft"]:
            try: out["P_"+p] = FreeCAD.ParamGet("User parameter:BaseApp/Preferences/"+p).GetContents()
            except Exception as e: out["P_"+p]=str(e)
        out["groups_prefs"] = FreeCAD.ParamGet("User parameter:BaseApp/Preferences").GetGroups()
        out["groups_dockw"] = FreeCAD.ParamGet("User parameter:BaseApp/Preferences/DockWindows").GetGroups()
        out["groups_dockw_sub"] = {g: FreeCAD.ParamGet("User parameter:BaseApp/Preferences/DockWindows/"+g).GetContents() for g in FreeCAD.ParamGet("User parameter:BaseApp/Preferences/DockWindows").GetGroups()}
        from draftutils import params
        out["incmd"] = {k: params.get_param("inCommandShortcut"+k) for k in "Relative Global Length RestrictX RestrictY RestrictZ Copy Exit Close AddHold Recenter Snap MakeFace Continue SetWP SelectEdge SubelementMode Wipe Undo IncreaseRadius DecreaseRadius".split()}
    except Exception:
        import traceback; out["err"] = traceback.format_exc()
    json.dump(out, open(os.path.expanduser("~/workarea/ai-cad/addon/test/p1.json"), "w"), indent=1, default=str)
    log("DONE")
QtCore.QTimer.singleShot(4000, run)
ready("p1")
