"""FreeCAD commands registered by the add-on (shortcuts are editable in Customize)."""
import os

import FreeCADGui as Gui

from . import prefs, runner, state, viewhook


def _active():
    return True


_ICONS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "icons")


class _Cmd:
    menu, tip, accel, icon = "", "", "", ""

    def GetResources(self):
        r = {"MenuText": self.menu, "ToolTip": self.tip}
        if self.icon:
            r["Pixmap"] = os.path.join(_ICONS, self.icon)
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
        from . import ribbon, keys, statusbar, roofs
        mw = Gui.getMainWindow()
        ribbon.install(mw)
        keys.install(mw)
        statusbar.install(mw)
        roofs.install()
        from . import taskpanel
        taskpanel.install()


class Restore(_Cmd):
    menu = "Restore previous settings"
    tip = "Undo 'Apply AutoCAD feel' and put the saved preferences back"

    def Activated(self):
        prefs.restore()
        state.put("WindowSelect", False)
        viewhook.set_enabled(False)
        from . import ribbon, keys, statusbar, roofs
        mw = Gui.getMainWindow()
        roofs.uninstall()
        statusbar.uninstall(mw)
        from . import taskpanel
        taskpanel.uninstall()
        keys.uninstall(mw)
        ribbon.uninstall(mw)


class ToggleRibbon(_Cmd):
    menu = "Ribbon on/off"
    tip = "Switch between the AutoCAD-style ribbon and FreeCAD's normal toolbars"

    def Activated(self):
        from . import ribbon
        mw = Gui.getMainWindow()
        ribbon.uninstall(mw) if ribbon.enabled() else ribbon.install(mw)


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
    icon = "acadfeel_pan.svg"

    def Activated(self):
        from . import pan
        pan.toggle()


class Orbit(_Cmd):
    menu = "Orbit"
    tip = "Left-drag orbits around the selection or view centre; Esc or O again exits"
    icon = "acadfeel_orbit.svg"

    def Activated(self):
        from . import orbit
        orbit.toggle()


class Cycle(_Cmd):
    menu = "Cycle selection"
    tip = "Clarify Selection at the cursor (Shift+Space in the 3D view)"

    def Activated(self):
        viewhook.cycle()


class SelectPrevious(_Cmd):
    menu = "Select previous"
    tip = "Reselect the last non-empty selection set"

    def Activated(self):
        from . import selhistory
        selhistory.restore()


class PickAdd(_Cmd):
    menu = "Plain clicks add to selection"
    tip = "PickAdd: plain clicks and boxes add instead of replace (Shift still removes)"

    def Activated(self):
        state.put("PickAdd", not state.get("PickAdd", False))


class _Opening(_Cmd):
    kind = ""

    def IsActive(self):
        return Gui.ActiveDocument is not None

    def Activated(self):
        from . import openings
        openings.start(self.kind)


class PlaceDoor(_Opening):
    kind, menu, icon = "door", "Door (precise)", "acadfeel_door.svg"
    tip = "Click a wall, then type offset from the corner, width, height and sill"


class PlaceWindow(_Opening):
    kind, menu, icon = "window", "Window (precise)", "acadfeel_window.svg"
    tip = "Click a wall, then type offset from the corner, width, height and sill"


class Stairs(_Cmd):
    menu = "Stairs (start + direction)"
    tip = "Click or type the start point, then the direction / end point; height = level or wall height"

    def IsActive(self):
        return Gui.ActiveDocument is not None

    def Activated(self):
        runner.ensure_workbench("Arch_Stairs")
        if Gui.Selection.getSelection():
            runner.run_command("Arch_Stairs")  # stairs on the selected line / sketch, as before
            return
        from . import stairs
        stairs.start()


class Section(_Cmd):
    menu = "Section plane (plan cut)"
    tip = "Cuts all BIM objects (or the selection) at 4 ft / 1.2 m above the floor"

    def IsActive(self):
        return Gui.ActiveDocument is not None

    def Activated(self):
        runner.ensure_workbench("Arch_SectionPlane")
        from . import section
        section.run()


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
    "ACADFeel_ToggleRibbon": ToggleRibbon,
    "ACADFeel_Search": Search,
    "ACADFeel_FocusCommandLine": Focus,
    "ACADFeel_Pan": Pan,
    "ACADFeel_Orbit": Orbit,
    "ACADFeel_Cycle": Cycle,
    "ACADFeel_SelectPrevious": SelectPrevious,
    "ACADFeel_PickAdd": PickAdd,
    "ACADFeel_PlaceDoor": PlaceDoor,
    "ACADFeel_PlaceWindow": PlaceWindow,
    "ACADFeel_Stairs": Stairs,
    "ACADFeel_Section": Section,
    "ACADFeel_Osnap": _wrap("Draft_Snap_Lock", "Object snap on/off (F3)", "F3"),
    "ACADFeel_Grid": _wrap("Draft_ToggleGrid", "Grid on/off (F7)", "F7"),
    "ACADFeel_Ortho": _wrap("Draft_Snap_Ortho", "Ortho on/off (F8)", "F8"),
}


def register():
    for name, cls in COMMANDS.items():
        Gui.addCommand(name, cls())
