"""Walking while the model closes: keys and stop() must clean up, not raise (view3d.Walk, no window needed)."""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "AIBridge"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import _harness
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import FreeCAD
from PySide import QtCore, QtWidgets
from aibridge import view3d

bad = []
def check(c, m):
    print(("ok   " if c else "FAIL ") + m)
    if not c: bad.append(m)

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


class View:
    def __init__(s): s.calls = []
    def setCameraType(s, t): s.calls.append(("type", t))
    def setCamera(s, c): s.calls.append(("cam", c))


def walker(doc):
    """A Walk as __init__ leaves it, without the window parts."""
    w = view3d.Walk.__new__(view3d.Walk)
    w.v, w.d, w.name = View(), doc, doc.Name
    w.cam0, w.type0, w.mdi, w.w = "CAM0", "Perspective", None, None
    w.cuts = []
    w.cut = lambda: w.cuts.append(1)
    w.spin = QtCore.QTimer()
    w.filter = QtCore.QObject()
    app.installEventFilter(w.filter)
    w.yaw = w.pitch = 0.0
    w.fov = 75.0
    w.aimed = []
    w.aim = lambda: w.aimed.append(1)
    view3d._walk = w
    return w


def quiet(f, *a):
    try:
        return f(*a), None
    except Exception as e:
        return None, e


Q = QtCore.Qt
# the model is open: keys work and Esc puts the camera and the cut back
d = FreeCAD.newDocument("RvWalkLive")
w = walker(d)
r, e = quiet(w.key, Q.Key_A)
check(e is None and r is True and w.aimed == [1] and view3d.walking(), "open model: a turn key is taken (%r)" % (e,))
r, e = quiet(w.key, Q.Key_Escape)
check(e is None and r is True and not view3d.walking(), "open model: Esc leaves walking (%r)" % (e,))
check(w.v.calls == [("type", "Perspective"), ("cam", "CAM0")] and w.cuts == [1] and w.filter is None,
      "open model: camera and dollhouse cut are put back, key filter removed")
FreeCAD.closeDocument("RvWalkLive")

# the model was closed under the walk: every key ends walking without an error
for k, name in ((Q.Key_W, "W"), (Q.Key_Escape, "Esc")):
    d = FreeCAD.newDocument("RvWalkGone")
    w = walker(d)
    FreeCAD.closeDocument("RvWalkGone")
    r, e = quiet(w.key, k)
    check(e is None and r is False, "closed model: %s does not raise (%r)" % (name, e))
    check(not view3d.walking() and w.filter is None, "closed model: %s ends walking and removes the key filter" % name)
    check(w.v.calls == [] and w.cuts == [] and w.aimed == [], "closed model: %s leaves the dead view alone" % name)

# stop() itself on a closed model
d = FreeCAD.newDocument("RvWalkStop")
w = walker(d)
FreeCAD.closeDocument("RvWalkStop")
r, e = quiet(w.stop)
check(e is None and not view3d.walking() and w.filter is None and not w.spin.isActive(),
      "closed model: stop() finishes its clean-up (%r)" % (e,))

# a new model that reuses the closed one's name is not taken for the walked one
d = FreeCAD.newDocument("RvWalkSame")
w = walker(d)
FreeCAD.closeDocument("RvWalkSame")
d2 = FreeCAD.newDocument("RvWalkSame")
r, e = quiet(w.key, Q.Key_A)
check(e is None and r is False and not view3d.walking() and w.aimed == [],
      "a new model with the same name does not keep the old walk going (%r)" % (e,))
FreeCAD.closeDocument("RvWalkSame")

# the close signal ends walking at once (no key needed)
d = FreeCAD.newDocument("RvWalkSig")
w = walker(d)
check(hasattr(w, "slotDeletedDocument"), "Walk listens for its model closing")
if hasattr(w, "slotDeletedDocument"):
    FreeCAD.addDocumentObserver(w)
    FreeCAD.closeDocument("RvWalkSig")
    check(not view3d.walking() and w.filter is None and w.v.calls == [] and w.cuts == [],
          "closing the model ends walking and does not touch the closing view")
else:
    FreeCAD.closeDocument("RvWalkSig")
check(not hasattr(view3d, "stop_walk"), "the unused stop_walk is gone")
_harness.summary(bad, "FAILS: %s" % bad)
