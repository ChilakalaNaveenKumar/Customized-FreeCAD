"""Review fix: CurvedShapes paths that had no test - extract inside CurvedArray / CurvedPathArray (makeRibs), and
NotchConnector giving its Proxy back when the direction search fails (PIT-P1501). Run with freecadcmd."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import _harness
import FreeCAD
bad = []


def check(c, m):
    print(("ok   " if c else "FAIL ") + m)
    if not c:
        bad.append(m)


import Part
from FreeCAD import Vector
import CurvedShapes, CurvedArray, CurvedPathArray

d = FreeCAD.newDocument("RvCurved")


def feat(name, shape):
    o = d.addObject("Part::Feature", name)
    o.Shape = shape
    return o


def ribs_extracted(o, make):
    """Run the array with extract on, as the constructor flag asks; True when the pieces exist and the array is hidden."""
    n = len(d.Objects)
    o.Visibility = True
    try:
        make()
    except Exception as e:
        return "raised %r" % (e,)
    return len(d.Objects) > n and o.Visibility is False


rib = feat("Rib", Part.Wire(Part.makePolygon([Vector(0, -1, 0), Vector(0, 1, 0), Vector(0, 1, 1), Vector(0, -1, 1), Vector(0, -1, 0)])))
hull = feat("Hull", Part.Edge(Part.LineSegment(Vector(0, 5, 0), Vector(30, 10, 0))))
arr = d.addObject("Part::FeaturePython", "Arr")
CurvedArray.CurvedArray(arr, rib, [hull], Vector(1, 0, 0), 3, [], 0, 0, 0.0, False, False, "linear", False, True)
check(arr.Proxy.extract is True, "CurvedArray constructor keeps extract")
r = ribs_extracted(arr, lambda: arr.Proxy.execute(arr))
check(r is True, "CurvedArray with extract explodes and hides the array headless: %r" % (r,))

path = feat("Path", Part.Edge(Part.LineSegment(Vector(0, 0, 0), Vector(30, 0, 0))))
parr = d.addObject("Part::FeaturePython", "PArr")
CurvedPathArray.CurvedPathArray(parr, rib, path, [], 3, 0, 0, 0.0, False, False, [], True)
check(parr.Proxy.extract is True, "CurvedPathArray constructor keeps extract")
r = ribs_extracted(parr, lambda: parr.Proxy.execute(parr))
check(r is True, "CurvedPathArray with extract explodes and hides the array headless: %r" % (r,))

# a Tools entry without a shape makes the direction search raise; the Proxy must come back
a = feat("PlateA", Part.makeBox(40, 2, 20, Vector(-20, -1, 0)))
b = feat("PlateB", Part.makeBox(2, 40, 20, Vector(-1, -20, 0)))
nc = CurvedShapes.makeNotchConnector(a, [b], CutDepth=50.0)
d.recompute()
proxy = nc.Proxy
nc.Tools = [d.addObject("App::FeaturePython", "NoShape")]
nc.CutDirection = Vector(0, 0, 0)
try:
    proxy.execute(nc)
    raised = False
except Exception:
    raised = True
check(raised, "NotchConnector.execute reports a tool without a shape")
check(nc.Proxy is proxy, "NotchConnector keeps its Proxy after a failed execute")

_harness.summary(bad, "FAILED: %s" % bad)
