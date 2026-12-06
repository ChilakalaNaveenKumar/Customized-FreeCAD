import ctypes, ctypes.util, os, sys, traceback
import FreeCAD, FreeCADGui
from PySide import QtCore, QtWidgets
OUT = os.environ["OUT"]; lf = open(os.path.join(OUT, "trk.txt"), "w"); bad = []
def check(c, m):
    lf.write(("ok   " if c else "FAIL ") + m + "\n"); lf.flush()
    if not c: bad.append(m)
objc = ctypes.cdll.LoadLibrary(ctypes.util.find_library("objc"))
objc.objc_getClass.restype = ctypes.c_void_p; objc.sel_registerName.restype = ctypes.c_void_p
objc.objc_msgSend.restype = ctypes.c_void_p; objc.objc_msgSend.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
_app = objc.objc_msgSend(objc.objc_getClass(b"NSApplication"), objc.sel_registerName(b"sharedApplication"))
ctypes.CFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_long)(("objc_msgSend", objc))(_app, objc.sel_registerName(b"setActivationPolicy:"), 1)
mw = FreeCADGui.getMainWindow()
def pump(n=10):
    for _ in range(n): QtWidgets.QApplication.processEvents(QtCore.QEventLoop.AllEvents, 20)
def shown():
    from pivy import coin
    sg = FreeCADGui.ActiveDocument.ActiveView.getSceneGraph(); out = []
    for i in range(sg.getNumChildren()):
        c = sg.getChild(i)
        if c.isOfType(coin.SoSwitch.getClassTypeId()) and c.getName().getString().endswith("Tracker") and c.whichChild.getValue() != -1:
            out.append(c.getName().getString())
    return out
def run():
    try:
        mw.setWindowOpacity(0.0); mw.resize(1400, 900); mw.show(); pump()
        sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "AIBridge"))
        from aibridge import pipeline
        FreeCADGui.activateWorkbench("BIMWorkbench"); pump()
        d = FreeCAD.newDocument("T"); pump(); pipeline._activate_3d(); pump()
        FreeCADGui.runCommand("Draft_Line"); pump(10)
        live = shown()
        check(bool(live), "a running Draft line shows its markers: %s" % live)
        check(pipeline.hide_draft_helpers() == 0 and shown() == live, "a running command's markers are left alone")
        FreeCADGui.Control.closeDialog(); FreeCADGui.Snapper.off(); pump(5)
        S = FreeCADGui.Snapper
        lf.write("note " + "after end: dialog=%s running=%s isTaskOn=%s" % (bool(FreeCADGui.Control.activeDialog()), getattr(S, "running", None), getattr(FreeCADGui.draftToolBar, "isTaskOn", None)) + "\n")

        lf.write("note " + "after escape: dialog=%s running=%s isTaskOn=%s" % (bool(FreeCADGui.Control.activeDialog()), getattr(S, "running", None), getattr(FreeCADGui.draftToolBar, "isTaskOn", None)) + "\n")
        for t in (S.tracker, S.extLine, S.radiusTracker):   # a command that ended without cleaning up
            t.on()
        S.grid.on(); pump()
        left = shown()
        check(len(left) >= 3, "stray markers showing after the command: %s" % left)
        n = pipeline.hide_draft_helpers(); pump()
        check(n >= 3 and shown() == [], "hidden after a step lands (%d)" % n)
        FreeCAD.ParamGet("User parameter:BaseApp/Preferences/Mod/Draft").SetBool("alwaysShowGrid", True)
        S.grid.on(); pump(); pipeline.hide_draft_helpers()
        check(set(shown()) == {"gridTracker"}, "with 'always show grid' on, the grid stays: %s" % shown())
        FreeCAD.ParamGet("User parameter:BaseApp/Preferences/Mod/Draft").SetBool("alwaysShowGrid", False)
    except Exception:
        check(False, "ERROR " + traceback.format_exc()[-1500:])
    lf.write("ALL OK\n" if not bad else "FAILED %d\n" % len(bad)); lf.close(); os._exit(1 if bad else 0)
QtCore.QTimer.singleShot(3000, run)
