"""Edit at an earlier step keeps later steps (replay_goto -> change -> replay_apply)."""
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
r = rpc("replay_goto", n=0)
check(not r["ok"] and d.Objects, "goto 0 after reopen must not claim success with the model untouched: %s" % r.get("error"))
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
check(len(st) == n_saved and st[-1] != "open_doc" and not replay.pending(d), "reopened file has the saved timeline, no extra step: %s" % st[-3:])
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
print("--- step forward one waiting step at a time (Play / > in the panel)")
rpc("new_doc", name="Play"); d = FreeCAD.ActiveDocument
rpc("walls_from_rect", width="8m", depth="6m", height="3m")
rpc("door", wall="Wall", offset="1m", segment=0)
rpc("window", wall="Wall", offset="5m", segment=0)
rpc("slab", ref="Wall"); rpc("roof", ref="Wall")
rpc("replay_goto", n=2); rpc("set_prop", ref="Wall", prop="Height", value="3.5m")
check(len(replay.pending(d)) == 4, "4 steps waiting after the edit")
for k, lab in enumerate(["Door", "Window", "Slab", "Roof"]):
    r = rpc("replay_apply", count=1)
    check(r["ok"] and d.getObjectsByLabel(lab) and len(replay.pending(d)) == 3 - k, "count=1 brings back %s: %s" % (lab, r.get("summary", r.get("error"))))
check([s["tool"] for s in replay.steps(d)] == ["new_doc", "walls_from_rect", "set_prop", "door", "window", "slab", "roof"], "timeline in order")
check(not os.path.exists(os.path.join(replay.replay_dir(d), "idmap.json")) or replay._jread(d, "idmap.json", {}) == {}, "id map cleared when nothing waits")
print("FAILED: %s" % bad if bad else "ALL OK")
print("--- a later step that names an object by its old internal Name still re-applies")
rpc("new_doc", name="Nm"); d = FreeCAD.ActiveDocument
rpc("walls_from_rect", width="8m", depth="6m", height="3m")
rpc("roof", ref="Wall"); rpc("set_prop", ref="Roof", prop="Label", value="Roof old"); rpc("roof", ref="Wall"); rpc("delete", refs=["Roof old"])
rn = [o.Name for o in d.Objects if o.Name.startswith("Roof") and hasattr(o, "Angles")][0]
r = rpc("set_prop", ref=rn, prop="Angles", value=[30.0]*4)
check(r["ok"] and rn != "Roof", "set_prop by internal name %s: %s" % (rn, r.get("summary", r.get("error"))))
rpc("replay_goto", n=2); rpc("set_prop", ref="Wall", prop="Height", value="3.2m")
r = rpc("replay_apply")
check(r["ok"], "re-apply resolves %s: %s" % (rn, r.get("summary", r.get("error"))))
print("FAILED: %s" % bad if bad else "ALL OK")

print("--- rebuild keeps step numbers (new_doc stays step 1)")
rpc("new_doc", name="Num"); d = FreeCAD.ActiveDocument
rpc("walls_from_rect", width="6m", depth="4m", height="3m"); rpc("slab", ref="Wall"); rpc("roof", ref="Wall")
p = os.path.join(tempfile.mkdtemp(), "num.FCStd"); rpc("save_doc", path=p); FreeCAD.closeDocument(d.Name)
rpc("open_doc", path=p); d = FreeCAD.ActiveDocument
r = rpc("replay_goto", n=3, rebuild=1)
st = [(s["n"], s["tool"]) for s in replay.steps(d)]
check(r["ok"] and st[:3] == [(1, "new_doc"), (2, "walls_from_rect"), (3, "slab")], "numbers unchanged after rebuild: %s" % st)
r = rpc("replay_apply")
check(r["ok"] and [s["tool"] for s in replay.steps(d)][-1] == "roof" and replay.steps(d)[-1]["n"] == 4, "roof back as step 4")
print("FAILED: %s" % bad if bad else "ALL OK")
_harness.finish(bad)
