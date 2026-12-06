"""Walk inside on a real villa with real mouse/keys: room jump, drag-look in place, wheel = view width, walls stop
you, double-click walks, L spins, Esc restores; plus the AutoCAD-feel selection box that lost its release.
env OUT=<dir> MODEL=<FCStd copy>. Pictures: OUT/walk_*.png"""
import ctypes, ctypes.util, math, os, sys, time, traceback
import FreeCAD, FreeCADGui
from PySide import QtCore, QtWidgets, QtGui
try:
    from PySide import QtTest
except ImportError:
    from PySide6 import QtTest
HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.environ["OUT"]; lf = open(os.path.join(OUT, "walk2.txt"), "w")
bad = []; skips = []


def check(c, m):
    lf.write(("ok   " if c else "FAIL ") + m + "\n"); lf.flush()
    if not c:
        bad.append(m)


mw = FreeCADGui.getMainWindow()


def pump(n=10):
    for _ in range(n):
        QtWidgets.QApplication.processEvents(QtCore.QEventLoop.AllEvents, 20)


def cam(v):
    c = v.getCameraNode()
    p = FreeCAD.Vector(*c.position.getValue().getValue())
    return p, math.degrees(c.heightAngle.getValue())


def shot(v, name):
    v.saveImage(os.path.join(OUT, "walk_%s.png" % name), 1200, 800, "Current")


def run():
    try:
        mw.resize(1400, 900); mw.show(); mw.raise_(); mw.activateWindow(); pump(20)
        sys.path.insert(0, os.path.join(HERE, "..", "AIBridge"))
        from aibridge import view3d
        from aibridge.tools import finish
        d = FreeCAD.openDocument(os.environ["MODEL"]); pump(40)
        v = FreeCADGui.ActiveDocument.ActiveView
        room = "Bedroom 2" if "Bedroom 2" in finish.rooms(d) else sorted(finish.rooms(d))[0]
        view3d.walk(room); pump(5)
        w = view3d._walk.w
        check(view3d.walking() and w is not None, "walking in %s" % room)
        _n, c, _y = view3d.room_centre(d, room)
        p0, fov0 = cam(v)
        check((p0 - c).Length < 2500 and view3d._walk.free(p0, p0 + FreeCAD.Vector(1, 0, 0)),
              "stands at a clear spot near the middle (%.0f mm from it)" % (p0 - c).Length)
        shot(v, "0_start")
        y0 = view3d._walk.yaw
        mid = QtCore.QPoint(w.width() // 2, w.height() // 2)
        QtTest.QTest.mousePress(w, QtCore.Qt.LeftButton, QtCore.Qt.NoModifier, mid); pump(2)
        for i in range(1, 21):
            QtTest.QTest.mouseMove(w, mid + QtCore.QPoint(i * 15, 0)); pump(1)
        QtTest.QTest.mouseRelease(w, QtCore.Qt.LeftButton, QtCore.Qt.NoModifier, mid + QtCore.QPoint(300, 0)); pump(2)
        p1, _f = cam(v)
        turned = math.degrees(view3d._walk.yaw - y0)
        check(abs(turned) > 15 and (p1 - p0).Length < 1, "mouse drag looks around in place (%.0f deg, moved %.0f mm)"
              % (turned, (p1 - p0).Length))
        shot(v, "1_dragged")
        for _ in range(3):
            ev = QtGui.QWheelEvent(QtCore.QPointF(mid), QtCore.QPointF(w.mapToGlobal(mid)), QtCore.QPoint(0, 0),
                                   QtCore.QPoint(0, -120), QtCore.Qt.NoButton, QtCore.Qt.NoModifier,
                                   QtCore.Qt.ScrollUpdate, False)
            QtWidgets.QApplication.sendEvent(w, ev); pump(1)
        _p, fov1 = cam(v)
        check(fov1 > fov0 + 10, "wheel widens the view (%.0f -> %.0f deg)" % (fov0, fov1))
        shot(v, "2_wide")
        f = QtWidgets.QApplication.focusWidget() or w
        for _ in range(40):
            QtTest.QTest.keyClick(f, QtCore.Qt.Key_W); pump(1)
        p2, _f = cam(v)
        pts = finish.rooms(d)[room][0]
        inside = min(q.x for q in pts) - 50 < p2.x < max(q.x for q in pts) + 50 and \
            min(q.y for q in pts) - 50 < p2.y < max(q.y for q in pts) + 50
        check(inside and (p2 - p1).Length > 300, "40 steps forward walk %.0f mm and stop at the wall, still in %s"
              % ((p2 - p1).Length, room))
        shot(v, "3_at_wall")
        yaws = []
        QtTest.QTest.keyClick(f, QtCore.Qt.Key_L)
        t0 = time.time()
        while time.time() - t0 < 1.0:
            pump(1); yaws.append(view3d._walk.yaw)
        QtTest.QTest.keyClick(f, QtCore.Qt.Key_L); pump(2)
        check(len(yaws) > 2 and yaws[-1] - yaws[0] > math.radians(15), "L turns slowly in place (%.0f deg in 1 s)"
              % math.degrees(yaws[-1] - yaws[0]))
        view3d.walk(room); pump(3)   # back to the middle for the all-round pictures
        for i, a in enumerate((0, 90, 180, 270)):
            view3d._walk.yaw = math.radians(a); view3d._walk.pitch = -0.05; view3d._walk.aim(); pump(2)
            shot(v, "4_round_%d" % a)
        other = next((r for r in sorted(finish.rooms(d)) if r != room), None)
        if other:
            view3d.walk(other); pump(3)
            _n, c2, _y = view3d.room_centre(d, other)
            p3, _f = cam(v)
            check((p3 - c2).Length < 2500, "room list jumps to %s while walking" % other)
            shot(v, "5_other_room")
        else:
            skips.append("room jump"); lf.write("SKIP room jump (the model has one room)\n")
        QtTest.QTest.keyClick(QtWidgets.QApplication.focusWidget() or w, QtCore.Qt.Key_Escape); pump(3)
        check(not view3d.walking(), "Esc leaves")
        # AutoCAD-feel selection box whose release never arrived
        try:
            sys.path.insert(0, os.path.join(HERE, "..", "..", "addon", "AutoCADFeel"))
            from acadfeel import overlay
            ov = overlay.Overlay(v)
            ov.show((100, 100), (400, 300), True); pump(2)
            shown = ov.root is not None
            t0 = time.time()
            while time.time() - t0 < 0.6:
                pump(1)
            check(shown and ov.root is None, "a selection box with no mouse button held goes away by itself")
        except Exception:
            check(False, "overlay test: " + traceback.format_exc()[-300:])
    except Exception:
        check(False, traceback.format_exc()[-1500:])
    lf.write("FAILS: %d\n" % len(bad) if bad else "SKIP: %s\n" % skips if skips else "ALL OK\n"); lf.close()
    os._exit(1 if bad else 0)


QtCore.QTimer.singleShot(5000, run)
