"""gear_edit on a gear that already carries a helix near 90 deg: refused with a hint, nothing changed."""
import json, math, os, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "AIBridge"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import _harness
import FreeCAD
from aibridge import replay, server
server.load_tools()
replay.ROOT = tempfile.mkdtemp()
bad = []


def rpc(_t, **a):
    return server.handle_line(json.dumps({"id": 1, "tool": _t, "args": a}))["result"]


def check(c, m):
    print(("ok   " if c else "FAIL ") + m)
    if not c:
        bad.append(m)


def S(r):
    return r.get("summary") or "%s | %s" % (r.get("error"), r.get("hint"))


def O(lbl):
    return FreeCAD.ActiveDocument.getObjectsByLabel(lbl)[0]


rpc("new_doc", name="RvGear")
r = rpc("gear_pair", module=2, teeth1=20, teeth2=40, width="10mm", type="helical", helix="20deg", name="H")
check(r["ok"], "helical pair made: %s" % S(r))
g1, g2 = O("H 1"), O("H 2")
c20 = math.cos(math.radians(20))

# a sound helical gear: centre distance and pitch diameter are m z / cos(helix)
r = rpc("gear_edit", ref="H 1", teeth=30)
dist = (g2.Placement.Base - g1.Placement.Base).Length
check(r["ok"] and abs(dist - 2 * 70 / 2 / c20) < 1e-6 and abs(r["pitch_diameter"] - 2 * 30 / c20) < 1e-3,
      "20 deg helix: centre %.3f (hand: %.3f), pitch dia %s (hand: %.3f)" % (dist, 70 / c20, r.get("pitch_diameter"),
                                                                            60 / c20))

for bad_hx in (90.0, -90.0, 89.9):
    g1.helix_angle = bad_hx
    at0, z0, w0 = FreeCAD.Vector(g2.Placement.Base), g1.num_teeth, g1.height.Value
    r = rpc("gear_edit", ref="H 1", teeth=24, width="14mm", bore="5mm")
    check(not r["ok"] and "helix" in (r.get("error") or "") and "helix=" in (r.get("hint") or ""),
          "carried helix %g deg: refused with a hint: %s" % (bad_hx, S(r)))
    check(g1.num_teeth == z0 and abs(g1.height.Value - w0) < 1e-9 and not g1.axle_hole
          and (g2.Placement.Base - at0).Length < 1e-9, "carried helix %g deg: gear and mate untouched" % bad_hx)

# the same call with a real helix repairs the gear
r = rpc("gear_edit", ref="H 1", teeth=24, helix="15deg")
c15 = math.cos(math.radians(15))
dist = (g2.Placement.Base - g1.Placement.Base).Length
check(r["ok"] and abs(g1.helix_angle.Value - 15) < 1e-9 and abs(g2.helix_angle.Value + 15) < 1e-9
      and abs(dist - 2 * 64 / 2 / c15) < 1e-6 and abs(r["pitch_diameter"] - 2 * 24 / c15) < 1e-3,
      "helix=15deg in the same call is accepted: centre %.3f (hand: %.3f): %s" % (dist, 64 / c15, S(r)))
_harness.summary(bad, "FAILS: %s" % bad)
