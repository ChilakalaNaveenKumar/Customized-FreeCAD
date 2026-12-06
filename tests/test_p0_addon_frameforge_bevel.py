"""Phase 0 add-on fix: FrameForge cut-angle text for combined ("Centered Bevel") profiles (PIT-P1567). Run with freecadcmd."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import _harness
import FreeCAD
bad = []


def check(c, m):
    print(("ok   " if c else "FAIL ") + m)
    if not c:
        bad.append(m)


from freecad.frameforge.profile import Profile

d = FreeCAD.newDocument("P0Frame")


def make(combined):
    o = d.addObject("Part::FeaturePython", "Prof")
    o.addExtension("Part::AttachExtensionPython")
    Profile(o, 40.0, 40.0, 3.0, 3.0, 0.0, 0.0, 500.0, 1.0, 0.0, False, 1, 1, "Steel", "Square Hollow", "40x40x3", combined)
    d.recompute()
    return o


c = make(True)
check("Invalid" not in c.State, "combined-bevel profile recomputes (state %s)" % c.State)
check((c.CuttingAngleA, c.CuttingAngleB) == ("0.0", "0.0"), "no bevel reads 0.0 / 0.0: %r %r" % (c.CuttingAngleA, c.CuttingAngleB))
c.BevelStartCut = 30.0
c.BevelEndCut = 45.0
d.recompute()
check("Invalid" not in c.State, "combined-bevel profile with bevels recomputes (state %s)" % c.State)
check((c.CuttingAngleA, c.CuttingAngleB) == ("30.0", "45.0"), "combined bevels read 30.0 / 45.0: %r %r" % (c.CuttingAngleA, c.CuttingAngleB))

s = make(False)
s.BevelACutY = 30.0
s.BevelBCutY = 45.0
d.recompute()
check((s.CuttingAngleA, s.CuttingAngleB) == ("30.0", "45.0"), "separate bevels unchanged: %r %r" % (s.CuttingAngleA, s.CuttingAngleB))

_harness.summary(bad, "FAILED: %s" % bad)
