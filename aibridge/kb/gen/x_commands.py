"""Dump workbenches, toolbars and commands of the running FreeCAD to kb/raw/commands_raw.json (needs the GUI:
run through gen/run.sh gui). Progress goes to $KB_TMP/prog.txt so a hang can be traced to its workbench or command."""
import json
import os
import sys
import traceback

KB = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKIP = {"Std_Expressions"}


def asc(s):
    return (s or "").encode("ascii", "replace").decode()


def note(line):
    d = os.environ.get("KB_TMP", "/tmp/kbfc")
    os.makedirs(d, exist_ok=True)   # a fresh machine has no progress folder yet
    with open(os.path.join(d, "prog.txt"), "a") as f:
        f.write(line + "\n")


def collect(FreeCAD, Gui):
    res = {"workbenches": {}, "commands": {}}
    try:
        wbs = Gui.listWorkbenches()
        res["wb_names"] = sorted(wbs.keys())
        for wn in sorted(wbs):
            if wn in ("AutoCADFeelWorkbench","NoneWorkbench"): continue
            if wn in os.environ.get("KB_SKIP_WB", "").split(","): continue
            if os.environ.get("KB_ONLY_WB") and wn not in os.environ["KB_ONLY_WB"].split(","): continue
            note("wb " + wn)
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
        note("newdoc")
        doc = FreeCAD.newDocument("kb")
        import Part
        b = doc.addObject("Part::Box", "Box"); doc.recompute()
        for name in sorted(Gui.listCommands()):
            note("cmd " + name)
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
    return res


# FreeCAD runs a script as a module named after its file
if __name__ in ("__main__", "x_commands"):
    import FreeCAD
    import FreeCADGui
    from PySide import QtCore, QtWidgets
    FreeCAD.TestEnvironment = True  # no first-run welcome dialogs

    def _close_modal():
        w = QtWidgets.QApplication.activeModalWidget()
        if w is not None:
            (w.reject if hasattr(w, "reject") else w.close)()
    _closer = QtCore.QTimer(); _closer.timeout.connect(_close_modal); _closer.start(700)
    out = collect(FreeCAD, FreeCADGui)
    json.dump(out, open(os.environ.get("KB_CMD_OUT", os.path.join(KB, "raw/commands_raw.json")), "w"), indent=0)
    print("DONE", len(out["commands"]))
    sys.stdout.flush()
    os._exit(0)
