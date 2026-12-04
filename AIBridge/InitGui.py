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
    # Add-ons whose package folder is on sys.path can hide Python's own modules (FrameForge ships profile.py, which
    # breaks cProfile). They import themselves by package name, so their folder can go once everything has loaded.
    import sys as _sys
    _sys.path[:] = [p for p in _sys.path if not p.replace("\\", "/").rstrip("/").endswith("/freecad/frameforge")]
    _m = _sys.modules.get("profile")
    if _m is not None and "frameforge" in (getattr(_m, "__file__", "") or ""):
        del _sys.modules["profile"]
    try:
        from aibridge import server
        server.start()
        from aibridge import chat
        chat.show()
        from aibridge import guards
        guards.install()
        from aibridge import view3d
        view3d.install()
    except Exception as e:
        import FreeCAD
        FreeCAD.Console.PrintError("AIBridge failed to start: %s\n" % e)
    # BIM's IFC observer imported IfcOpenShell on the first deleted object (9 s frozen UI). A warm-up thread did not
    # help (the import holds Python's lock: the UI froze ~10 s at start-up instead); guards answers it without the import.
    try:
        from aibridge import guards as _g
        _g.install_ifc_guard()
    except Exception:
        pass


from PySide import QtCore

# PySide6 crashes inside its own teardown (Shiboken BindingManager) after FreeCAD has quit and saved its settings:
# macOS then reports "FreeCAD quit unexpectedly" on every quit. Python's exit hooks run after that save; leave there.
import atexit as _ax
_ax.register(lambda: (__import__("sys").stdout.flush(), __import__("os")._exit(0)))

# FreeCAD hangs if Qt prints a warning while its notification popup window is being created (the warning goes back into
# the notification area, which already holds its own lock). macOS window-creation warnings are the trigger: mute them.
QtCore.QLoggingCategory.setFilterRules("qt.qpa.*=false\nqt.qpa.window=false")
# FreeCAD keeps 20 undo steps by default; an AI job easily makes 150+, and the step timeline walks undo/redo
_ud = __import__("FreeCAD").ParamGet("User parameter:BaseApp/Preferences/Document")
if _ud.GetInt("MaxUndoSize", 20) < 300:
    _ud.SetInt("MaxUndoSize", 300)
QtCore.QTimer.singleShot(1500, _start)
