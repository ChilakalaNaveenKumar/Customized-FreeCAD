"""finish on upper levels: floor, ceiling and wall finish sit on the room's own level; ground floor unchanged."""
import json, os, sys, tempfile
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
    if not c: bad.append(m)
def S(r):
    return r.get("summary") or "%s | %s" % (r.get("error"), r.get("hint"))
def G(lbl):
    return FreeCAD.ActiveDocument.getObjectsByLabel(lbl)[0]

rpc("new_doc", name="Three")
for n, z in (("Ground", "0m"), ("First", "3m"), ("Second", "6m")):
    r = rpc("level", name=n, elevation=z, height="3m")
    check(r["ok"], "level %s: %s" % (n, S(r)))
for lv, nm in (("Ground", "Hall"), ("First", "Bed"), ("Second", "Loft")):
    r = rpc("plan_room", name=nm, corner="0,0", width="6m", depth="5m", level=lv)
    check(r["ok"], "plan_room %s on %s: %s" % (nm, lv, S(r)))
r = rpc("walls_from_plan", height="3m")
check(r["ok"], "walls_from_plan: %s" % S(r))
for nm in ("Hall", "Bed", "Loft"):
    r = rpc("finish", room=nm, floor="oak", ceiling="tray", accent="terracotta", accent_side="north")
    check(r["ok"], "finish %s: %s" % (nm, S(r)))
for nm, z in (("Hall", 0.0), ("Bed", 3000.0), ("Loft", 6000.0)):
    fl, ce, wl = (G(p + " " + nm).Shape.BoundBox for p in ("Floor", "Ceiling", "Wall finish"))
    check(abs(fl.ZMin - z) < 1 and abs(fl.ZMax - z - 15) < 1, "%s floor finish at z=%.0f (%.0f..%.0f)" % (nm, z, fl.ZMin, fl.ZMax))
    check(abs(ce.ZMax - (z + 3000)) < 1, "%s ceiling top at z=%.0f (%.0f)" % (nm, z + 3000, ce.ZMax))
    check(wl.ZMin >= z - 1 and abs(wl.ZMax - (z + 3000)) < 5 and wl.ZLength > 2500,
          "%s accent wall panel %.0f..%.0f" % (nm, wl.ZMin, wl.ZMax))
r = rpc("finish", room="Nowhere", floor="oak")
check(not r.get("ok", True) or "error" in r, "unknown room fails")
print("ALL OK" if not bad else "FAILS: %s" % bad)
_harness.finish(bad)
