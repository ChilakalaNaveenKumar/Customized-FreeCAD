"""Phase 0 add-on fixes: CurvedShapes NormalShape2 typo (PIT-P1500) and GUI calls in recompute (PIT-P1501). Run with freecadcmd."""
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
import CurvedShapes

d = FreeCAD.newDocument("P0Curved")


def feat(name, shape):
    o = d.addObject("Part::Feature", name)
    o.Shape = shape
    return o


c1 = feat("C1", Part.Wire(Part.makeCircle(5, Vector(0, 0, 0))))
c2 = feat("C2", Part.Wire(Part.makeCircle(8, Vector(0, 0, 20))))
n1, n2 = Vector(0, 0, 1), Vector(0, 0.6, 0.8)
seg = CurvedShapes.makeCurvedSegment(c1, c2, [], NormalShape1=n1, NormalShape2=n2, Items=2)
check(seg.NormalShape1.isEqual(n1, 1e-9), "CurvedSegment keeps NormalShape1")
check(seg.NormalShape2.isEqual(n2, 1e-9), "CurvedSegment stores NormalShape2")
mid = CurvedShapes.makeInterpolatedMiddle(c1, c2, NormalShape1=n1, NormalShape2=n2)
check(mid.NormalShape1.isEqual(n1, 1e-9), "InterpolatedMiddle keeps NormalShape1")
check(mid.NormalShape2.isEqual(n2, 1e-9), "InterpolatedMiddle stores NormalShape2")

a = feat("PlateA", Part.makeBox(40, 2, 20, Vector(-20, -1, 0)))
b = feat("PlateB", Part.makeBox(2, 40, 20, Vector(-1, -20, 0)))
nc = CurvedShapes.makeNotchConnector(a, [b], CutDepth=50.0)
d.recompute()
check("Invalid" not in nc.State, "NotchConnector recomputes headless (state %s)" % nc.State)
check(nc.Proxy is not None, "NotchConnector keeps its Proxy")
check(not nc.Shape.isNull() and nc.Shape.Volume < a.Shape.Volume, "NotchConnector cut a notch")
check(a.Visibility is False, "NotchConnector hides its base")

rib = feat("Rib", Part.Wire(Part.makePolygon([Vector(0, -1, 0), Vector(0, 1, 0), Vector(0, 1, 1), Vector(0, -1, 1), Vector(0, -1, 0)])))
hull = feat("Hull", Part.Edge(Part.LineSegment(Vector(0, 5, 0), Vector(30, 10, 0))))
n = len(d.Objects)
try:
    out = CurvedShapes.makeCurvedArray(rib, [hull], Axis=Vector(1, 0, 0), Items=3, extract=True)
    check(out is not None and len(d.Objects) > n + 1, "makeCurvedArray(extract=True) works headless")
    arr = d.getObject("CurvedArray")
    check(arr is not None and arr.Visibility is False, "extracted CurvedArray is hidden")
except Exception as e:
    check(False, "makeCurvedArray(extract=True) headless: %r" % (e,))

_harness.summary(bad, "FAILED: %s" % bad)
