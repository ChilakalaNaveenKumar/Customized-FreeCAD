"""The AI's undo and undo_steps take off AI steps only; the person's own edit on top of the stack is refused."""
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
    if not c:
        bad.append(m)


rpc("new_doc", name="U")
d = FreeCAD.ActiveDocument
rpc("box", corner="0,0,0", length="10mm", width="10mm", height="10mm")
rpc("box", corner="50mm,0,0", length="20mm", width="20mm", height="20mm")
n_ai = len(d.Objects)
r = rpc("undo")
check(r.get("ok") is not False and len(d.Objects) == n_ai - 1, "an AI step is undone: %s" % r.get("summary"))
rpc("redo")
check(len(d.Objects) == n_ai, "and redone")

d.openTransaction("Move")   # the person's own edit
d.addObject("Part::Sphere", "Mine")
d.commitTransaction()
top, count = d.UndoNames[0], d.UndoCount
r = rpc("undo")
check(r.get("ok") is False and "user" in (r.get("error") or "") and d.UndoCount == count
      and d.getObject("Mine") is not None, "undo refuses the person's edit and changes nothing: %s" % r.get("error"))
r = rpc("undo_steps", n=2)
check(r.get("ok") is False and d.UndoCount == count and d.getObject("Mine") is not None and len(d.Objects) == n_ai + 1,
      "undo_steps refuses before undoing anything when a person's edit is in range: %s" % r.get("error"))

d.undo()   # the person takes their own edit back
r = rpc("undo_steps", n=2)
check(r.get("ok") is not False and len(d.Objects) == n_ai - 2, "with only AI steps on top, undo_steps n=2 works")
r = rpc("undo_steps", n=2, redo=1)
check(r.get("ok") is not False and len(d.Objects) == n_ai, "redo is not restricted")
_harness.summary(bad, "FAILS: %s" % bad)
