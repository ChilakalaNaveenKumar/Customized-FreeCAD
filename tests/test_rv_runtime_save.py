"""Review fixes: a copy of the model (the hand-over to the AI's worker, an autosave, peek's copy) is not a save of
the model, so it does not mark the timeline as saved; opening peek's hidden copy shows no 'Opening' note."""
import json, os, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "AIBridge"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import _harness
import FreeCAD
from PySide import QtCore
from aibridge import opening, pipeline, replay, server
server.load_tools()
replay.ROOT = tempfile.mkdtemp()
TMP = tempfile.mkdtemp()
bad = []


def rpc(_t, **a):
    return server.handle_line(json.dumps({"id": 1, "tool": _t, "args": a}))["result"]


def check(c, m):
    print(("ok   " if c else "FAIL ") + m)
    if not c:
        bad.append(m)


def saved_steps(d):
    p = os.path.join(replay.replay_dir(d), "steps.jsonl.saved")
    return len(open(p).read().splitlines()) if os.path.exists(p) else None


rpc("new_doc", name="Save")
d = FreeCAD.ActiveDocument
check(rpc("level", name="Ground", elevation="0", height="3m").get("ok"), "one step made")
path = os.path.join(TMP, "model.FCStd")
d.saveAs(path)
n1 = saved_steps(d)
check(n1 == len(replay.steps(d)) and n1, "saving the model marks its timeline as saved (%s step(s))" % n1)
check(rpc("level", name="First", elevation="3m", height="3m").get("ok"), "a second step, not saved")
d.saveCopy(os.path.join(TMP, "copy.FCStd"))
check(saved_steps(d) == n1 and len(replay.steps(d)) == n1 + 1,
      "a copy of the model does not mark the unsaved step as saved (saved %s, timeline %d)"
      % (saved_steps(d), len(replay.steps(d))))
d.save()
check(saved_steps(d) == n1 + 1, "saving the model itself does (%s)" % saved_steps(d))

# a mutating call that makes no undo entry does not claim the entry of the step before it
from aibridge import registry


@registry.tool("rv_nothing", "test: a mutating tool that changes nothing")
def rv_nothing():
    return {"summary": "nothing"}


rpc("new_doc", name="Undo")
u = FreeCAD.ActiveDocument
u.UndoMode = 1
check(rpc("level", name="Ground", elevation="0", height="3m").get("ok") and rpc("rv_nothing").get("ok"),
      "a real step, then a step with no undo entry")
st = replay.steps(u)
real, empty = st[-2], st[-1]
check(real["undo_name"] == "AI: level" and empty["undo_name"] is None,
      "the empty step does not carry the real step's undo name (%r, %r)" % (real["undo_name"], empty["undo_name"]))
n_objs = len(u.Objects)
r = replay.goto(u, real["n"])
check(r.get("ok") and len(u.Objects) == n_objs, "going back over the empty step undoes nothing: %s"
      % (r.get("summary") or r.get("error")))
r = replay.goto(u, real["n"] - 1)
check(r.get("ok") and len(u.Objects) < n_objs, "going back one more undoes the real step: %s"
      % (r.get("summary") or r.get("error")))
r = replay.goto(u, empty["n"])
check(r.get("ok") and len(u.Objects) == n_objs, "and forward again redoes it once: %s" % (r.get("summary") or r.get("error")))

# opening peek's hidden copy: no note over the 3D view, nothing queued for 'after it opened'. This FreeCAD sends
# Python observers no restore signal (the slots are called here as FreeCAD would), so this is the slots' logic only.
notes, shots = [], []
pipeline.banner = lambda text: notes.append(text)
QtCore.QTimer.singleShot = staticmethod(lambda ms, fn: shots.append(fn))
peek_dir = tempfile.mkdtemp(prefix="aibridge_peek_")
hidden = os.path.join(peek_dir, "copy.FCStd")
d.saveCopy(hidden)
for path, shown in ((hidden, False), (os.path.join(TMP, "copy.FCStd"), True)):
    del notes[:], shots[:]
    x = FreeCAD.openDocument(path)
    opening._obs.slotStartRestoreDocument(x)
    opening._obs.slotFinishRestoreDocument(x)
    check(bool(notes) == shown and len(shots) == int(shown),
          "%s: 'Opening' note %s (notes %s, queued %d)" % ("a model the person opens" if shown else "peek's hidden copy",
                                                          "shown" if shown else "not shown", notes, len(shots)))
    FreeCAD.closeDocument(x.Name)
import shutil
shutil.rmtree(peek_dir, ignore_errors=True)
_harness.summary(bad, "FAILS: %s" % bad)
