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
    except Exception as e:
        import FreeCAD
        FreeCAD.Console.PrintError("AIBridge failed to start: %s\n" % e)
    # BIM's IFC observer imports IfcOpenShell on the first deleted object (9 s frozen UI); load it off the UI thread.
    # (FreeCAD runs InitGui so module-level helpers aren't visible here, hence inline.)
    import threading
    threading.Thread(target=lambda: __import__("ifcopenshell"), daemon=True).start()


from PySide import QtCore

QtCore.QTimer.singleShot(1500, _start)
