"""More AI steps than FreeCAD's undo limit: Play / goto must not mis-step (state mismatch) but rebuild."""
import json, os, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "AIBridge"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import _harness
import FreeCAD
FreeCAD.ParamGet("User parameter:BaseApp/Preferences/Document").SetInt("MaxUndoSize", 5)
from aibridge import replay, server
server.load_tools()
replay.ROOT = tempfile.mkdtemp()
bad = []
def rpc(_t, **a):
    return server.handle_line(json.dumps({"id": 1, "tool": _t, "args": a}))["result"]
def check(c, m):
    print(("ok   " if c else "FAIL ") + m)
    if not c: bad.append(m)
rpc("new_doc", name="Long"); d = FreeCAD.ActiveDocument
rpc("walls_from_rect", width="8m", depth="6m", height="3m")
for i in range(6):
    rpc("box", corner="%dm,10m" % (i * 2), length="1m", width="1m", height="1m", name="B%d" % i)
    if i == 2:
        d.clearUndos()  # what FreeCAD's undo limit does to the oldest steps
rpc("slab", ref="Wall")
print("undo count", d.UndoCount, "steps", len(replay.steps(d)))
r = rpc("replay_goto", n=8)
check(r["ok"] and not d.getObjectsByLabel("Slab") and d.getObjectsByLabel("B5"), "one step back works: %s" % r.get("summary", r.get("error")))
r = rpc("replay_goto", n=9)
check(r["ok"] and d.getObjectsByLabel("Slab"), "and forward again")
r = rpc("replay_goto", n=1)
check(not r["ok"] and r.get("code") == "history_gone" and d.getObjectsByLabel("Slab"),
      "too far back for undo: refused as history_gone, model untouched: %s" % r.get("error"))
r = rpc("replay_goto", n=1, rebuild=1)
check(r["ok"] and not d.getObjectsByLabel("Wall") and not d.getObjectsByLabel("B0"), "rebuild reaches step 1: %s" % r.get("summary", r.get("error")))
r = rpc("replay_apply")
check(r["ok"] and d.getObjectsByLabel("Slab") and len([o for o in d.Objects if o.Label.startswith("B")]) == 6,
      "everything back after re-apply: %s" % r.get("summary", r.get("error")))
print("FAILED: %s" % bad if bad else "ALL OK")
_harness.finish(bad)
