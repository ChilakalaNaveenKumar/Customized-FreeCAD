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
        FreeCAD.Console.PrintLog("AIBridge failed to start: %s\n" % e)


from PySide import QtCore

QtCore.QTimer.singleShot(1500, _start)
