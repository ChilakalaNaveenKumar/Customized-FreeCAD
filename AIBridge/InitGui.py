# Starts the AI bridge server once the GUI event loop runs.
import FreeCADGui as Gui


class AIBridgeWorkbench(Gui.Workbench):
    MenuText = "AI Bridge"
    ToolTip = "Localhost RPC bridge so an AI can drive FreeCAD"

    def Initialize(self):
        pass

    def GetClassName(self):
        return "Gui::PythonWorkbench"


Gui.addWorkbench(AIBridgeWorkbench())


def _start():
    try:
        from aibridge import server
        server.start()
        from aibridge import chat
        chat.show()
        from aibridge import guards
        guards.install()
    except Exception as e:
        import FreeCAD
        FreeCAD.Console.PrintError("AIBridge failed to start: %s\n" % e)
    # BIM's IFC observer imports IfcOpenShell on the first deleted object (9 s frozen UI); load it off the UI thread.
    # (FreeCAD runs InitGui so module-level helpers aren't visible here, hence inline.)
    import threading
    threading.Thread(target=lambda: __import__("ifcopenshell"), daemon=True).start()


from PySide import QtCore

# FreeCAD hangs if Qt prints a warning while its notification popup window is being created (the warning goes back into
# the notification area, which already holds its own lock). macOS window-creation warnings are the trigger: mute them.
QtCore.QLoggingCategory.setFilterRules("qt.qpa.*=false\nqt.qpa.window=false")
# FreeCAD keeps 20 undo steps by default; an AI job easily makes 150+, and the step timeline walks undo/redo
_ud = __import__("FreeCAD").ParamGet("User parameter:BaseApp/Preferences/Document")
if _ud.GetInt("MaxUndoSize", 20) < 300:
    _ud.SetInt("MaxUndoSize", 300)
QtCore.QTimer.singleShot(1500, _start)
