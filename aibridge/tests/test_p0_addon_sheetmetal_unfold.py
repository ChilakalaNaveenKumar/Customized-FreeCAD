"""Phase 0 add-on fix: sheetmetal unfold sketches with bend labels must work without a window (PIT-P1831). Run with freecadcmd."""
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
import SheetMetalUnfoldCmd

d = FreeCAD.newDocument("P0Unfold")
a = Part.makeBox(20, 20, 1)
ring = Part.makeCylinder(2, 20, Vector(20, 0, 2), Vector(0, 1, 0)).cut(Part.makeCylinder(1, 20, Vector(20, 0, 2), Vector(0, 1, 0)))
bend = ring.common(Part.makeBox(2, 20, 2, Vector(20, 0, 0)))
b = Part.makeBox(1, 20, 10, Vector(21, 0, 2))
part = d.addObject("Part::Feature", "Bent")
part.Shape = a.fuse([bend, b]).removeSplitter()
d.recompute()
top = [i for i, f in enumerate(part.Shape.Faces)
       if f.Surface.TypeId == "Part::GeomPlane" and f.normalAt(0, 0).z > 0.9 and abs(f.CenterOfMass.z - 1) < 1e-6]
check(len(top) == 1, "test part has one flat top face")

for split in (False, True):
    u = d.addObject("Part::FeaturePython", "Unfold")
    SheetMetalUnfoldCmd.SMUnfold(u, part, ["Face%d" % (top[0] + 1)])
    u.GenerateSketch = True
    u.ShowBendAngles = True
    u.SeparateSketchLayers = split
    d.recompute()
    tag = "split layers" if split else "one sketch"
    check("Invalid" not in u.State, "unfold with bend labels recomputes headless, %s (state %s)" % (tag, u.State))
    check(not u.Shape.isNull(), "unfold has a shape, %s" % tag)
    names = list(u.UnfoldSketches)
    check(any("Bend_Labels" in (d.getObject(n).Label if d.getObject(n) else n) for n in names),
          "bend label sketch was made and recorded, %s (%s)" % (tag, names))

_harness.summary(bad, "FAILED: %s" % bad)
