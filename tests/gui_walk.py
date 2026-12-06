import ctypes, ctypes.util, json, os, sys, time, traceback
import FreeCAD, FreeCADGui
from PySide import QtCore, QtWidgets
try:
    from PySide import QtTest
except ImportError:
    from PySide6 import QtTest
HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.environ["OUT"]; lf = open(os.path.join(OUT, "walk.txt"), "w")
bad = []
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
def run():
    try:
        ctypes.CFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_long)(("objc_msgSend", objc))(_app, objc.sel_registerName(b"setActivationPolicy:"), 0)
        mw.setWindowOpacity(0.0); mw.resize(1400, 900); mw.show(); mw.raise_(); mw.activateWindow(); pump(20)
        sys.path.insert(0, os.path.join(HERE, "..", "AIBridge"))
        from aibridge import server, pipeline, view3d, showcase
        server.load_tools(); view3d.install()
        def call(t, **a): return server.dispatch({"id": 1, "tool": t, "args": a})["result"]
        d = FreeCAD.newDocument("WalkA"); pump(); pipeline._activate_3d()
        call("level", name="Ground", elevation="0", height="3m")
        call("plan_room", name="Living", corner="0,0", width="6m", depth="5m", level="Ground")
        call("plan_room", name="Bed", corner="6m,0", width="4m", depth="5m", level="Ground")
        r = call("walls_from_plan", height="3m"); check(r["ok"], "walls: " + str(r.get("summary", r.get("error")))[:80])
        view3d.dollhouse(True, cut=1200.0, d=d); pump()
        z0 = view3d._state[d.Name]["z"]
        check(abs(z0 - (view3d.floor_z(d) + 1200)) < 1, "dollhouse cut at 1.2 m")
        cmd = next((w for w in mw.findChildren(QtWidgets.QLineEdit) if "alias" in (w.placeholderText() or "").lower()), None)
        check(cmd is not None, "AutoCAD-feel command line found")
        mw.activateWindow(); cmd.setFocus(); pump(10)
        check(QtWidgets.QApplication.focusWidget() is cmd, "focus starts in the command line (as after clicking around)")
        v = FreeCADGui.ActiveDocument.ActiveView
        view3d.walk(); pump()
        check(view3d.walking(), "walking")
        check(not view3d.is_dollhouse(d), "walls whole while walking")
        p0 = v.getCameraNode().position.getValue().getValue()
        f = QtWidgets.QApplication.focusWidget() or cmd
        for k in (QtCore.Qt.Key_W, QtCore.Qt.Key_W, QtCore.Qt.Key_D, QtCore.Qt.Key_W):
            QtTest.QTest.keyClick(f, k); pump(2)
        p1 = v.getCameraNode().position.getValue().getValue()
        moved = sum((a - b) ** 2 for a, b in zip(p0, p1)) ** 0.5
        check(moved > 500, "W/D keys walk the camera (%.0f mm)" % moved)
        check(cmd.text() == "", "nothing typed into the command line: %r" % cmd.text())
        view3d.dollhouse(True, d=d); pump()   # what the AI's showcase would do
        check(view3d.walking() and not view3d.is_dollhouse(d), "an AI dollhouse call waits while walking")
        check(not showcase.enabled(), "the AI's camera animation stands back while walking")
        r = call("plan_room", name="Study", corner="0,5m", width="3m", depth="3m", level="Ground"); pump()
        check(r["ok"] and view3d.walking(), "an AI edit lands and walking goes on")
        QtTest.QTest.keyClick(QtWidgets.QApplication.focusWidget() or mw, QtCore.Qt.Key_Escape); pump()
        check(not view3d.walking(), "Esc leaves")
        check(view3d.is_dollhouse(d) and abs(view3d._state[d.Name]["z"] - z0) < 1, "the same 1.2 m cut comes back")
        # a tab switch ends walking
        view3d.walk(); pump()
        d2 = FreeCAD.newDocument("WalkB"); pump(5)
        check(not view3d.walking(), "opening another model's tab ends walking")
        FreeCAD.closeDocument("WalkB"); pump(5); pipeline._activate_3d(d); pump()
        check(FreeCADGui.ActiveDocument.Document is d, "back on WalkA")
        # the Dollhouse button while walking
        view3d.walk(); pump()
        tb = mw.findChild(QtWidgets.QToolBar, "AIViewBar"); act = [a for a in tb.actions() if a.text() == "Dollhouse"][0]
        act.trigger(); pump()   # person clicks it: dollhouse was on before walking -> button shows off -> turning on
        check(not view3d.walking(), "Dollhouse button ends walking")
        check(act.isChecked() == view3d.is_dollhouse(d), "button matches the model (%s)" % act.isChecked())
        # the model closes while walking
        view3d.walk(); pump()
        FreeCAD.closeDocument("WalkA"); pump(5)
        try:
            QtTest.QTest.keyClick(mw, QtCore.Qt.Key_W); pump()
            check(not view3d.walking(), "closing the model ends walking without errors")
        except Exception as e:
            check(False, "key after close raised %s" % e)
    except Exception:
        check(False, "ERROR " + traceback.format_exc()[-1500:])
    lf.write("ALL OK\n" if not bad else "FAILED %d\n" % len(bad)); lf.close(); os._exit(1 if bad else 0)
QtCore.QTimer.singleShot(3000, run)
