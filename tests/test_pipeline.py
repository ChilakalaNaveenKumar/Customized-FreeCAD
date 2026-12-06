"""AI pipeline: steps made in one document (the worker's) are packed and unpacked into an identical copy (the
person's window) with no rebuild there; names that differ between the two are translated; deletions travel; the
copy needs no recompute afterwards."""
import json, os, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "AIBridge"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import _harness
import FreeCAD
import Part
from aibridge import pipeline, replay, server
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


def solids(doc):
    out = {}
    for o in doc.Objects:
        s = getattr(o, "Shape", None)
        if s is not None and not s.isNull() and 1 < s.Volume < 1e15 and not pipeline.is_container(o):
            out[o.Label] = round(s.Volume)
    return out


# the shared starting point: a furnished ground floor, saved, opened twice
rpc("new_doc", name="Start")
rpc("level", name="Ground", elevation="0", height="3m")
rpc("level", name="First", elevation="3m", height="3m")
for n, c, w, dp in [("Living", "0,0", "6m", "5m"), ("Bedroom", "6m,0", "4m", "5m")]:
    rpc("plan_room", name=n, corner=c, width=w, depth=dp, level="Ground")
check(rpc("walls_from_plan", level="Ground")["ok"], "starting house built")
start = os.path.join(TMP, "start.FCStd")
FreeCAD.ActiveDocument.saveAs(start)
FreeCAD.closeDocument(FreeCAD.ActiveDocument.Name)
import shutil
shutil.copy(start, os.path.join(TMP, "start_worker.FCStd"))   # the same file opened twice is one document
win = FreeCAD.openDocument(start)
win.UndoMode = 1                    # the window's document (in the GUI undo is on; Pipeline.run_one makes sure)
win.recompute()
wk = FreeCAD.openDocument(os.path.join(TMP, "start_worker.FCStd"))
wk.recompute()
check(win.Name != wk.Name, "two copies open: %s and %s" % (win.Name, wk.Name))

# a scratch object made and removed in the worker frees a name the window never used: names drift apart
FreeCAD.setActiveDocument(wk.Name)
tmp = wk.addObject("App::Part", "Part")
wk.removeObject(tmp.Name)

names, sent = {}, 0
vol0 = {}
calls = [("furniture", dict(kind="sofa", room="Living")),
         ("furniture", dict(kind="bed", room="Bedroom")),
         ("door", dict(wall="Exterior wall", at="3m,0", width="1m", height="2.1m", name="Front door")),
         ("door", dict(wall="Exterior wall", at="8m,0", width="0.9m", height="2.1m", name="Side door")),
         ("delete", dict(refs="Side door")),
         ("edit", dict(ref="Exterior wall", values="height=3.2m")),
         ("repeat_storey", dict(source="Ground", levels="First"))]
for i, (t, a) in enumerate(calls):
    FreeCAD.setActiveDocument(wk.Name)
    w = pipeline.Watch(wk)
    r = rpc(t, **a)
    w.stop()
    check(r.get("ok"), "worker ran %s: %s" % (t, r.get("summary") or r.get("error")))
    if not r.get("ok") or w.empty():
        continue
    path = os.path.join(TMP, "s%02d.pkl" % i)
    n, nd = pipeline.pack(wk, w, path, {"tool": t, "args": a})
    data = pipeline.load_step(path)
    if t == "edit":
        vol0["wall"] = win.getObjectsByLabel("Exterior wall")[0].Shape.Volume
    win.openTransaction("AI: " + t)
    pipeline.apply_now(win, data, names)
    win.commitTransaction()
    sent += 1

check(sent == len(calls), "every step reached the window (%d of %d)" % (sent, len(calls)))
a, b = solids(wk), solids(win)
missing = sorted(set(a) - set(b))
extra = sorted(set(b) - set(a))
differ = sorted(k for k in a if k in b and abs(a[k] - b[k]) > max(1, 1e-6 * a[k]))
check(not missing and not extra and not differ,
      "window matches the worker: %d solids; missing %s extra %s differ %s" % (len(a), missing[:4], extra[:4], differ[:4]))
check(not win.getObjectsByLabel("Side door") and win.getObjectsByLabel("Front door"),
      "the deleted door is gone from the window too, the other one stays")
check(bool(names), "names that drifted are translated (%d)" % len(names))
touched = [o.Label for o in win.Objects if "Touched" in o.State and not pipeline.is_container(o)
           and o.TypeId not in ("App::Origin", "App::Line", "App::Plane", "App::Point")]
check(not touched, "nothing in the window waits to be rebuilt: %s" % touched[:5])
lw = [o for o in win.Objects if o.TypeId == "App::Link"]
targets = lambda doc: sorted((o.Label, getattr(o.LinkedObject, "Label", None)) for o in doc.Objects if o.TypeId == "App::Link")
check(lw and targets(win) == targets(wk), "the first floor's links point at the same objects as in the worker (%d)" % len(lw))
lk = len([o for o in win.Objects if o.TypeId == "App::Link"])
u = win.UndoCount
win.undo()
check(win.UndoCount == u - 1 and len([o for o in win.Objects if o.TypeId == "App::Link"]) < lk,
      "undo in the window takes the last AI step (the repeated floor) back off")
win.undo()   # the wall height change
wv = win.getObjectsByLabel("Exterior wall")[0]
check(abs(wv.Shape.Volume - vol0["wall"]) < 1 and abs(wv.Height.Value - 3000) < 1e-6,
      "undo of the height change puts the wall back: %.0f mm, %.3f m3" % (wv.Height.Value, wv.Shape.Volume / 1e9))
print("ALL OK" if not bad else "FAILS: %s" % bad)
_harness.finish(bad)
