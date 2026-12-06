"""Review fix: FrameForge cut-angle text of TrimmedProfile and ExtrudedCutout on a combined-bevel profile (PIT-P1567).
Their execute() hides the base through ViewObject and cannot recompute without a window, so each gets the base shape and
the text step is called directly.
Run with freecadcmd."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import _harness
import FreeCAD, Part
from FreeCAD import Vector
bad = []


def check(c, m):
    print(("ok   " if c else "FAIL ") + m)
    if not c:
        bad.append(m)


from freecad.frameforge.profile import Profile
from freecad.frameforge.trimmed_profile import TrimmedProfile
from freecad.frameforge.extruded_cutout import ExtrudedCutout

d = FreeCAD.newDocument("RvFrame")
axis = d.addObject("Part::Feature", "Axis")
axis.Shape = Part.makeLine(Vector(0, 0, 0), Vector(0, 0, 500))


def profile(combined):
    o = d.addObject("Part::FeaturePython", "Prof")
    o.addExtension("Part::AttachExtensionPython")
    Profile(o, 40.0, 40.0, 3.0, 3.0, 0.0, 0.0, 500.0, 1.0, 0.0, False, 1, 1, "Steel", "Square Hollow", "40x40x3", combined,
            link_sub=(axis, ("Edge1",)))
    o.recompute()
    return o


def text(o):
    try:
        o.Proxy._update_structure_data(o)
    except Exception as e:
        return repr(e)
    return (o.CuttingAngleA, o.CuttingAngleB)


prof = profile(True)
check("Invalid" not in prof.State and prof.Shape.Volume > 0, "combined-bevel profile on an edge recomputes (state %s)" % prof.State)

# a plate whose top face is 30 degrees off square to the profile axis
plate = d.addObject("Part::Feature", "Plate")
box = Part.makeBox(200, 200, 10, Vector(-100, -100, 440))
box.rotate(Vector(0, 0, 450), Vector(0, 1, 0), 30)
plate.Shape = box
top = next("Face%d" % (i + 1) for i, f in enumerate(box.Faces) if abs(f.normalAt(0.5, 0.5).z) > 0.8)



def trimmed(base):
    t = d.addObject("Part::FeaturePython", "Trim")
    TrimmedProfile(t)
    t.TrimmedBody = base
    t.TrimmingBoundary = [(plate, (top,))]
    t.TrimmedProfileType = "End Trim"
    t.CutType = "Simple fit"
    t.Shape = base.Shape
    return t


trim = trimmed(prof)
check(text(trim) == ("0.0", "@ 30.0"), "trimmed combined-bevel profile, no bevel: %r" % (text(trim),))
prof.BevelStartCut = 20.0
prof.recompute()
check(text(trim) == ("20.0", "@ 30.0"), "trimmed combined-bevel profile, start bevel 20: %r" % (text(trim),))

sketch = d.addObject("Part::Feature", "CutSketch")
sketch.Shape = Part.Wire(Part.makeCircle(5, Vector(0, 0, 250), Vector(1, 0, 0)))
cut2 = d.addObject("Part::FeaturePython", "Cut2")
ExtrudedCutout(cut2, sketch, [trim, "Face1"])
check(text(cut2) == ("20.0", "@ 30.0"), "cutout on a trimmed combined-bevel profile: %r" % (text(cut2),))
cut = d.addObject("Part::FeaturePython", "Cut")
ExtrudedCutout(cut, sketch, [prof, "Face1"])
prof.BevelEndCut = 45.0
prof.recompute()
check(text(cut) == ("20.0", "45.0"), "cutout on a combined-bevel profile reads its bevels: %r" % (text(cut),))

# rotation turns the bevel about the profile axis; alone it leaves a square end, so 0.0 is the right text
flat = profile(True)
square = flat.Shape.Volume
flat.BevelStartRotate = 30.0
flat.BevelEndRotate = 30.0
flat.recompute()
check(abs(flat.Shape.Volume - square) < 1e-6 * square and (flat.CuttingAngleA, flat.CuttingAngleB) == ("0.0", "0.0"),
      "rotation without a bevel keeps the ends square and reads 0.0 / 0.0: %r" % ((flat.CuttingAngleA, flat.CuttingAngleB),))

sep = profile(False)
sep.BevelACutY = 20.0
sep.recompute()
trim2 = trimmed(sep)
check(text(trim2) == ("20.0", "@ 30.0"), "trimmed separate-bevel profile unchanged: %r" % (text(trim2),))

_harness.summary(bad, "FAILED: %s" % bad)
