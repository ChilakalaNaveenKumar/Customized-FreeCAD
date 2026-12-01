"""FreeCAD commands registered by the add-on (shortcuts are editable in Customize)."""
import FreeCADGui as Gui

from . import prefs, runner, state, viewhook


def _active():
    return True


class _Cmd:
    menu, tip, accel = "", "", ""

    def GetResources(self):
        r = {"MenuText": self.menu, "ToolTip": self.tip}
        if self.accel:
            r["Accel"] = self.accel
        return r

    def IsActive(self):
        return True


class Apply(_Cmd):
    menu = "Apply AutoCAD feel"
    tip = "Revit-style navigation, zoom at cursor, snaps on, window/crossing selection"

    def Activated(self):
        prefs.apply()
        state.put("WindowSelect", True)
        viewhook.set_enabled(True)


class Restore(_Cmd):
    menu = "Restore previous settings"
    tip = "Undo 'Apply AutoCAD feel' and put the saved preferences back"

    def Activated(self):
        prefs.restore()
        state.put("WindowSelect", False)
        viewhook.set_enabled(False)


class ToggleSelect(_Cmd):
    menu = "Window / crossing selection"
    tip = "Left-drag empty space: left-to-right = window (blue), right-to-left = crossing (green dashed)"

    def Activated(self):
        on = not viewhook.enabled()
        state.put("WindowSelect", on)
        viewhook.set_enabled(on)


class Search(_Cmd):
    menu = "Command search"
    tip = "Filter over every FreeCAD command"
    accel = "Ctrl+K"

    def Activated(self):
        from . import search
        search.show()


class Focus(_Cmd):
    menu = "Focus command line"
    tip = "Jump to the AutoCAD-style command line"
    accel = "Ctrl+Shift+Space"

    def Activated(self):
        from . import bootstrap
        bootstrap.focus_cmdline()


class Pan(_Cmd):
    menu = "Pan (hand)"
    tip = "Left-drag pans the view until toggled off"

    def Activated(self):
        from . import pan
        pan.toggle()


def _wrap(cmd, menu, accel):
    class W(_Cmd):
        def Activated(self):
            runner.run_command(cmd)
    W.menu, W.tip, W.accel = menu, "Runs " + cmd, accel
    return W


COMMANDS = {
    "ACADFeel_Apply": Apply,
    "ACADFeel_Restore": Restore,
    "ACADFeel_ToggleSelect": ToggleSelect,
    "ACADFeel_Search": Search,
    "ACADFeel_FocusCommandLine": Focus,
    "ACADFeel_Pan": Pan,
    "ACADFeel_Osnap": _wrap("Draft_Snap_Lock", "Object snap on/off (F3)", "F3"),
    "ACADFeel_Grid": _wrap("Draft_ToggleGrid", "Grid on/off (F7)", "F7"),
    "ACADFeel_Ortho": _wrap("Draft_Snap_Ortho", "Ortho on/off (F8)", "F8"),
}


def register():
    for name, cls in COMMANDS.items():
        Gui.addCommand(name, cls())
