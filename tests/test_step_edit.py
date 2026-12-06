"""step_edit / step_delete: change or drop an earlier step, later steps follow and differences are reported."""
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
def tools(d):
    return [s["tool"] for s in replay.steps(d)]

rpc("new_doc", name="SE"); d = FreeCAD.ActiveDocument
rpc("walls_from_rect", width="8m", depth="6m", height="3m")            # 2
rpc("door", wall="Wall", offset="1m", segment=0)                       # 3
rpc("window", wall="Wall", offset="5m", segment=0)                     # 4
rpc("slab", ref="Wall"); rpc("roof", ref="Wall")                       # 5, 6
roof_top0 = d.getObjectsByLabel("Roof")[0].Shape.BoundBox.ZMax
r = rpc("step_edit", n=2, args={"height": "3.5m"}, dry_run=1)
check(r["ok"] and len(r["affected"]) >= 4 and d.getObjectsByLabel("Wall")[0].Height.Value == 3000,
      "dry run lists dependent steps, changes nothing: %s" % r.get("summary"))
r = rpc("step_edit", n=2, args={"height": "3.5m"})
check(r["ok"] and abs(d.getObjectsByLabel("Wall")[0].Height.Value - 3500) < 1e-6, "step 2 edited: %s" % r.get("summary", r.get("error")))
check(tools(d) == ["new_doc", "walls_from_rect", "door", "window", "slab", "roof"], "same steps, same order: %s" % tools(d))
check(d.getObjectsByLabel("Roof")[0].Shape.BoundBox.ZMax > roof_top0 + 400, "roof followed the taller walls")
check(any(c["tool"] == "roof" for c in r.get("changed", [])), "difference reported for the roof")
check(len(d.getObjectsByLabel("Door")) == 1 and len(d.getObjectsByLabel("Window")) == 1, "no duplicated openings")
r = rpc("step_edit", n=3, args={"width": "1.2m"})
check(r["ok"] and abs(d.getObjectsByLabel("Door")[0].Width.Value - 1200) < 1e-6, "door step edited: %s" % r.get("summary", r.get("error")))
r = rpc("step_edit", n=3, args={"widht": "1m"})
check(not r["ok"] and "takes" in r.get("hint", ""), "unknown argument refused with the valid list")
r = rpc("step_edit", n=3, args={"offset": "30m"})
check(not r["ok"] and len(d.getObjectsByLabel("Door")) == 1 and d.getObjectsByLabel("Roof"),
      "edit that cannot work is refused and the model put back: %s" % r.get("error", "")[:120])
r = rpc("step_delete", n=4, dry_run=1)
check(r["ok"], "delete dry run: %s" % r.get("summary"))
r = rpc("step_delete", n=4)
check(r["ok"] and not d.getObjectsByLabel("Window") and d.getObjectsByLabel("Roof"), "window step removed, rest kept: %s" % r.get("summary", r.get("error")))
check(tools(d) == ["new_doc", "walls_from_rect", "door", "slab", "roof"], "timeline without it: %s" % tools(d))
r = rpc("step_delete", n=2)
check(not r["ok"] and r.get("waiting"), "deleting the walls stops at the first step that needs them: %s" % r.get("error", "")[:120])
print("--- edit while the user is viewing an earlier step; at/offset swap")
rpc("new_doc", name="SE2"); d = FreeCAD.ActiveDocument
rpc("walls_from_rect", width="8m", depth="6m", height="3m")      # 2
rpc("window", wall="Wall", at="2m,0", width="1m")                # 3
rpc("slab", ref="Wall"); rpc("roof", ref="Wall")                 # 4, 5
rpc("replay_goto", n=3)
check("viewing step 3 of 5" in rpc("replay_list")["summary"], "replay_list says where the model is")
r = rpc("step_edit", n=3, args={"offset": "4m"})
w = d.getObjectsByLabel("Window")[0]
check(r["ok"] and d.getObjectsByLabel("Roof") and abs(w.Shape.BoundBox.XMin - 4000) < 50,
      "edit from an earlier view brings the model back and applies offset (at dropped): %s" % r.get("summary", r.get("error"))[:160])
check("at the latest step" in rpc("replay_list")["summary"], "back at the latest step")
print("FAILED: %s" % bad if bad else "ALL OK")
_harness.finish(bad)
