"""Run FreeCAD commands for aliases; activates Draft when needed."""
import FreeCAD
import FreeCADGui as Gui

from . import aliases


def _wb():
    try:
        return Gui.activeWorkbench().name()
    except Exception:
        return ""


WB_BY_PREFIX = (("Draft_", "DraftWorkbench", ("DraftWorkbench", "BIMWorkbench")),
                ("Arch_", "BIMWorkbench", ("BIMWorkbench",)),
                ("BIM_", "BIMWorkbench", ("BIMWorkbench",)),
                ("CAM_", "CAMWorkbench", ("CAMWorkbench",)),
                ("PartDesign_", "PartDesignWorkbench", ("PartDesignWorkbench",)),
                ("Sketcher_", "SketcherWorkbench", ("SketcherWorkbench", "PartDesignWorkbench")))
_last = {"cmd": None}


def last_command():
    return _last["cmd"]


def note_command(name):
    """Record the command that is starting, whatever launched it."""
    _last["cmd"] = name


def ensure_workbench(cmd):
    for prefix, wb, ok in WB_BY_PREFIX:
        if cmd.startswith(prefix):
            if cmd not in Gui.listCommands() or _wb() not in ok:
                Gui.activateWorkbench(wb)
            break
    Gui.updateGui()


def set_copy(flag):
    FreeCAD.ParamGet("User parameter:BaseApp/Preferences/Mod/Draft").SetBool("CopyMode", bool(flag))


def run_command(name, copy=None):
    ensure_workbench(name)
    if name not in Gui.listCommands():
        raise KeyError(name)
    _last["cmd"] = name
    if copy is not None:
        set_copy(copy)
    Gui.runCommand(name)


def active_draft_command():
    return getattr(FreeCAD, "activeDraftCommand", None)


def cancel_active(clear_selection=True):
    cmd = active_draft_command()
    if cmd is not None:
        try:
            cmd.finish()
        except Exception:
            pass
        FreeCAD.activeDraftCommand = None
    if Gui.Control.activeDialog():
        Gui.Control.closeDialog()
    if clear_selection:
        Gui.Selection.clearSelection()


def zoom(option):
    cmd = aliases.ZOOM_OPTIONS.get(option.upper())
    if not cmd:
        return False
    Gui.runCommand(cmd)
    return True
