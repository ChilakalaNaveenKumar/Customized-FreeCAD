"""Edit at an earlier step keeps later steps (replay_goto -> change -> replay_apply)."""
import json, os, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "AIBridge"))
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
rpc("new_doc", name="Edit")
rpc("walls_from_rect", width="8m", depth="6m", height="3m")
rpc("door", wall="Wall", offset="1m", segment=0)
rpc("window", wall="Wall", offset="5m", segment=0)
rpc("slab", ref="Wall"); rpc("roof", ref="Wall")
d = FreeCAD.ActiveDocument
r = rpc("replay_goto", n=4)
check(r["ok"] and "replay_apply" in r.get("note", ""), "goto back notes later steps are kept")
check(rpc("set_prop", ref="Window", prop="Width", value="2m")["ok"], "edit at step 4")
check(not d.getObjectsByLabel("Roof") and len(replay.pending(d)) == 2, "later steps parked, not lost")
r = rpc("replay_apply")
check(r["ok"] and d.getObjectsByLabel("Roof") and d.getObjectsByLabel("Slab"), "slab+roof re-applied: %s" % r.get("summary"))
check(abs(d.getObjectsByLabel("Window")[0].Width.Value - 2000) < 1e-6, "edit survived")
check([s["tool"] for s in replay.steps(d)][-3:] == ["set_prop", "slab", "roof"], "timeline: edit inserted, later steps follow")
rpc("replay_goto", n=2); rpc("delete", refs=["Wall"])
r = rpc("replay_apply")
check(not r["ok"] and "no longer fits" in r["error"] and len(replay.pending(d)) == 5, "conflict reported, steps kept waiting")
r = rpc("undo"); r = rpc("replay_apply")
check(r["ok"] and d.getObjectsByLabel("Roof"), "after undoing the conflicting change, apply works: %s" % r.get("summary", r.get("error")))
print("FAILED: %s" % bad if bad else "ALL OK")
print("--- reopen: undo history gone, rebuild from record")
p = os.path.join(tempfile.mkdtemp(), "re.FCStd")
print("timeline before save:", [(s["n"], s["tool"], s.get("undo_count")) for s in replay.steps(d)], d.UndoCount)
print("save:", rpc("save_doc", path=p)); print("after save:", [(s["n"], s["tool"]) for s in replay.steps(d)], os.listdir(replay.replay_dir(d)))
FreeCAD.closeDocument(d.Name)
rpc("open_doc", path=p); d = FreeCAD.ActiveDocument
n_last = replay.steps(d)[-1]["n"]
print("timeline after reopen:", [(s["n"], s["tool"]) for s in replay.steps(d)], replay.replay_dir(d))
r = rpc("replay_goto", n=3)
check(not r["ok"], "plain goto after reopen fails: %s" % r.get("error"))
r = rpc("replay_goto", n=3, rebuild=1)
check(r["ok"] and d.getObjectsByLabel("Wall") and not d.getObjectsByLabel("Roof"), "rebuild to step 3: %s" % r.get("summary", r.get("error")))
check(rpc("set_prop", ref="Wall", prop="Height", value="3.5m")["ok"], "edit after rebuild")
r = rpc("replay_apply")
check(r["ok"] and d.getObjectsByLabel("Roof") and abs(d.getObjectsByLabel("Wall")[0].Height.Value - 3500) < 1e-6, "later steps back on top: %s" % r.get("summary", r.get("error")))
print("FAILED: %s" % bad if bad else "ALL OK")
print("--- closed without saving: the timeline follows the file")
rpc("save_doc"); n_saved = len(replay.steps(d))
rpc("wall", points="0,0; 3m,0", name="Unsaved")
check(len(replay.steps(d)) == n_saved + 1, "unsaved step on the timeline")
FreeCAD.closeDocument(d.Name); rpc("open_doc", path=p); d = FreeCAD.ActiveDocument
st = [s["tool"] for s in replay.steps(d)]
check(len(st) == n_saved + 1 and st[-1] == "open_doc" and not replay.pending(d), "reopened file has the saved timeline: %s" % st[-3:])
print("FAILED: %s" % bad if bad else "ALL OK")
print("--- undo / redo keep the timeline in step")
rpc("new_doc", name="UR"); d = FreeCAD.ActiveDocument
rpc("walls_from_rect", width="8m", depth="6m", height="3m"); rpc("delete", refs=["Wall"])
rpc("undo")
check([s["tool"] for s in replay.steps(d)][-1] == "walls_from_rect", "undo takes the step off")
rpc("redo")
check([s["tool"] for s in replay.steps(d)][-1] == "delete", "redo puts it back")
rpc("undo"); rpc("slab", ref="Wall")
check([s["tool"] for s in replay.steps(d)][-2:] == ["walls_from_rect", "slab"], "new change after undo: undone step gone for good")
print("FAILED: %s" % bad if bad else "ALL OK")
