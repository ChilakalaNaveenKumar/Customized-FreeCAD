"""Reflected ceiling plan from drawing_set: works on the 2D plan before walls, takes ceiling styles per room,
draws tray edges/LED coves/beams, room-type fixtures, heights and a legend, and goes on a TechDraw page."""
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
rpc("new_doc", name="Rcp")
for n, c, w, dp in [("Living", "0,0", "7m", "5.5m"), ("Master bedroom", "7m,0", "5m", "4.5m"),
                    ("Kitchen", "0,5.5m", "4.5m", "3.5m"), ("Bath", "7m,4.5m", "2.5m", "2.5m"),
                    ("Entry", "4.5m,5.5m", "2.5m", "3m")]:
    rpc("plan_room", name=n, corner=c, width=w, depth=dp)
r = rpc("drawing_set", sheets="ceiling", ceilings="Living:beams,Master bedroom:tray,Entry:tray", ceiling_height="3.2m")
check(r["ok"], "ceiling plan from the 2D plan, no walls: %s" % S(r))
d = FreeCAD.ActiveDocument
g = d.getObjectsByLabel("Reflected ceiling plan")
objs = g[0].Group if g else []
import re
lab = [re.sub(r"\d{3}$", "", o.Label) for o in objs]
check(sum(l == "beam" for l in lab) >= 4, "living beams drawn: %d" % sum(l == "beam" for l in lab))
check(lab.count("LED cove") == 2 and lab.count("tray edge") == 2, "two trays with LED coves")
check("ceiling fan" in lab and "exhaust fan" in lab and lab.count("pendant") >= 3 * 2, "fan in bedroom, exhaust in "
      "bath, pendants (kitchen + living + entry)")
check(lab.count("downlight") >= 4, "downlights on a grid: %d" % lab.count("downlight"))
tags = [o for o in objs if o.Label.startswith("ceiling tag")]
txt = " ".join(" ".join(o.Text) for o in tags)
check("3.20" in txt.replace(" m", "") or "3200" in txt or "3.2" in txt, "heights from ceiling_height: %s" % txt[:160])
check(any(o.Label.startswith("ceiling legend") for o in objs), "legend")
check(r.get("pages"), "on a TechDraw page: %s" % r.get("pages"))
fin = json.loads(d.Meta.get("AIFinishes"))
check(fin["Living"]["ceiling"] == "beams", "styles saved for the 3D finish stage")
r = rpc("drawing_set", sheets="ceiling", ceilings="Nowhere:tray")
check(not r["ok"] and "rooms:" in (r.get("hint") or ""), "unknown room named: %s" % S(r))
r = rpc("drawing_set", sheets="ceiling", ceilings="Living:dome")
check(not r["ok"], "unknown style rejected: %s" % S(r))
r = rpc("drawing_set", sheets="plan")
check(not r["ok"] and "walls" in S(r), "the other sheets still need walls")
print("ALL OK" if not bad else "FAILS: %s" % bad)
_harness.finish(bad)
