"""Regression checks for AUDIT_2026-12-02 timeline findings (4, 8, 9, 10, 11, 12, 19)."""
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
tmp = tempfile.mkdtemp()

# 4: saving over an existing file keeps the current timeline
rpc("new_doc", name="Old"); rpc("walls_from_rect", width="4m", depth="3m", height="3m")
p = os.path.join(tmp, "house.FCStd"); rpc("save_doc", path=p); FreeCAD.closeDocument("Old")
rpc("new_doc", name="New"); d = FreeCAD.ActiveDocument
rpc("walls_from_rect", width="8m", depth="6m", height="3m"); rpc("slab", ref="Wall"); rpc("roof", ref="Wall")
mine = tools(d)
rpc("save_doc", path=p)
check(tools(d) == mine, "save over existing file keeps this timeline: %s" % tools(d))
check(any(x.startswith("house.aireplay.overwritten-") for x in os.listdir(tmp)), "old file's timeline archived")
FreeCAD.closeDocument(d.Name)

# 8: a new unsaved doc with a reused name starts empty
rpc("new_doc", name="Reuse"); rpc("walls_from_rect", width="4m", depth="3m", height="3m"); FreeCAD.closeDocument("Reuse")
d = FreeCAD.newDocument("Reuse")
check(replay.steps(d) == [], "File > New with a reused name has no inherited steps")
FreeCAD.closeDocument("Reuse")

# 9: Save As outside the save_doc tool moves the timeline next to the file
rpc("new_doc", name="GuiSave"); d = FreeCAD.ActiveDocument; rpc("walls_from_rect", width="4m", depth="3m", height="3m")
n0 = len(replay.steps(d))
d.saveAs(os.path.join(tmp, "gui.FCStd"))
check(len(replay.steps(d)) == n0 and os.path.isdir(os.path.join(tmp, "gui.aireplay")), "GUI Save As keeps %d steps" % n0)
rpc("slab", ref="Wall")
check(replay.steps(d)[-1]["n"] == n0 + 1, "numbering continues after Save As")

# 19: Save As of a saved file copies the timeline; the original keeps its own
d.saveAs(os.path.join(tmp, "gui2.FCStd"))
check(os.path.exists(os.path.join(tmp, "gui.aireplay", "steps.jsonl")) and len(replay.steps(d)) == n0 + 1,
      "original file keeps its timeline after Save As")
FreeCAD.closeDocument(d.Name)

# 10: redoing a manual edit does not bring back an undone AI step
rpc("new_doc", name="Phantom"); d = FreeCAD.ActiveDocument
rpc("walls_from_rect", width="4m", depth="3m", height="3m"); rpc("slab", ref="Wall")
d.undo()
d.openTransaction("Manual box"); d.addObject("Part::Box", "Box"); d.commitTransaction()
d.undo(); d.redo()
check(tools(d)[-1] == "walls_from_rect" and d.getObject("Box") is not None, "no phantom slab step: %s" % tools(d))
FreeCAD.closeDocument(d.Name)

# 11 + 12: Ctrl+Z while viewing an earlier step, and a goto stopped by a manual edit, keep state.json true
rpc("new_doc", name="View"); d = FreeCAD.ActiveDocument
rpc("walls_from_rect", width="4m", depth="3m", height="3m"); rpc("slab", ref="Wall"); rpc("roof", ref="Wall")
rpc("replay_goto", n=3)
d.undo()
check(replay.rewound_at(d) == 2, "Ctrl+Z while at step 3 moves the timeline to 2: %s" % replay.rewound_at(d))
d.redo(); d.redo()
check(replay.rewound_at(d) is None, "redo back to the end clears the marker: %s" % replay.rewound_at(d))
d.openTransaction("Manual"); d.getObject("Wall").Height = 3500; d.commitTransaction(); d.recompute()
r = rpc("replay_goto", n=1)
check(not r["ok"] and r.get("code") != "history_gone", "manual edit stops goto without asking for a rebuild: %s" % r.get("error"))
print("FAILED: %s" % bad if bad else "ALL OK")
_harness.finish(bad)
