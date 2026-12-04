# GUI entry point: registers commands at start-up; the dock and menu appear once the window exists.
import FreeCADGui as Gui
from acadfeel import bootstrap

bootstrap.register()


class AutoCADFeelWorkbench(Gui.Workbench):
    MenuText = "AutoCAD Feel"
    ToolTip = "AutoCAD-style helpers: command line, window/crossing select, pan, search"

    def Initialize(self):
        from acadfeel import bootstrap  # FreeCAD runs InitGui so its top-level names aren't visible in methods
        self.appendToolbar("AutoCAD Feel", bootstrap.MENU_ORDER_TOOLS)
        self.appendMenu("AutoCAD", [c for c in bootstrap.MENU_ORDER if c])

    def GetClassName(self):
        return "Gui::PythonWorkbench"


Gui.addWorkbench(AutoCADFeelWorkbench())
