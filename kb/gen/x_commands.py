import os, json, sys, traceback
import FreeCAD, FreeCADGui as Gui
OUT = "/Users/chilakalanaveenkumar/workarea/ai-cad/aibridge/kb/raw/commands_raw.json"
SKIP = {"Std_Expressions"}
res = {"workbenches": {}, "commands": {}}
def asc(s):
    return (s or "").encode("ascii", "replace").decode()
try:
    wbs = Gui.listWorkbenches()
    res["wb_names"] = sorted(wbs.keys())
    for wn in sorted(wbs):
        if wn in ("AutoCADFeelWorkbench","NoneWorkbench"): continue
        open("/tmp/kbfc/prog.txt","a").write("wb "+wn+"\n")
        try:
            Gui.activateWorkbench(wn)
        except Exception as e:
            res["workbenches"][wn] = {"error": asc(str(e))}
            continue
        wb = Gui.getWorkbench(wn)
        info = {"toolbars": {}, "menus": []}
        try:
            info["toolbars"] = {k: list(v) for k, v in wb.getToolbarItems().items()}
        except Exception as e:
            info["tb_err"] = asc(str(e))
        try:
            info["menus"] = list(wb.listMenus())
        except Exception as e:
            info["menu_err"] = asc(str(e))
        try:
            info["menu_items"] = {}
        except Exception: pass
        res["workbenches"][wn] = info
        print("WB", wn, len(info["toolbars"]))
    # activate Arch/BIM last handled above; collect commands after all loaded
    open("/tmp/kbfc/prog.txt","a").write("newdoc\n")
    doc = FreeCAD.newDocument("kb")
    import Part
    b = doc.addObject("Part::Box", "Box"); doc.recompute()
    for name in sorted(Gui.listCommands()):
        open("/tmp/kbfc/prog.txt","a").write("cmd "+name+"\n")
        try:
            c = Gui.Command.get(name)
            i = c.getInfo() or {}
        except Exception as e:
            i = {"error": asc(str(e))}
            c = None
        d = {k: asc(str(i.get(k, ""))) for k in ("menuText", "toolTip", "statusTip", "shortcut", "sourceFile") if k in i}
        d["pixmap"] = asc(str(i.get("pixmap", "")))
        d["shortcut"] = asc(str(c.getShortcut() if c and hasattr(c, "getShortcut") else d.get("shortcut", "")))
        act = {}
        for label, sel in ((("nosel", False), ("sel", True)) if name not in SKIP else ()):
            try:
                Gui.Selection.clearSelection()
                if sel: Gui.Selection.addSelection(doc.Name, "Box")
                act[label] = bool(c.isActive()) if c else None
            except Exception as e:
                act[label] = None
        Gui.Selection.clearSelection()
        d["active"] = act
        res["commands"][name] = d
except Exception:
    res["fatal"] = traceback.format_exc()
json.dump(res, open(OUT, "w"), indent=0)
print("DONE", len(res["commands"]))
sys.stdout.flush()
os._exit(0)
