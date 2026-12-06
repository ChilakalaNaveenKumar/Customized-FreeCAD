"""The stored spec is a real, undoable step that travels to the window and into the saved file; reading it is not
a step; check says when there is no spec to compare with; links are not IFC problems."""
import json, os, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "AIBridge"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import _harness
import FreeCAD
TMP = tempfile.mkdtemp()
os.environ["AIBRIDGE_PIPE_DIR"] = os.path.join(TMP, "pipe")
from aibridge import pipeline, registry, replay, server
from aibridge.tools import spec as spec_mod
server.load_tools()
replay.ROOT = tempfile.mkdtemp()
bad = []


def rpc(_t, **a):
    return server.handle_line(json.dumps({"id": 1, "tool": _t, "args": a}))["result"]


def check(c, m):
    print(("ok   " if c else "FAIL ") + m)
    if not c:
        bad.append(m)


def S(r):
    return r.get("summary") or "%s | %s" % (r.get("error"), r.get("hint"))


SP = {"domain": "residential", "locale": "india_nbc2016", "rooms": [{"name": "Living", "min_area": 12}]}
rpc("new_doc", name="SpecRV")
d = FreeCAD.ActiveDocument
rpc("level", name="Ground", elevation="0", height="3m")
ground = [o.Name for o in d.Objects]

# check with no spec stored: not silently clean
r = rpc("check")
check(r.get("ok") and "no spec" in r.get("summary", "") and any("no spec" in n for n in r.get("notes", [])),
      "check scope=all says that there is no spec to compare with: %s | notes %s" % (S(r), r.get("notes")))

# spec set is a step with its own undo entry
n_undo, n_steps = d.UndoCount, len(replay.steps(d))
r = rpc("spec", action="set", data=json.dumps(SP))
st = replay.steps(d)
check(r.get("ok") and d.UndoCount == n_undo + 1 and d.UndoNames[0] == "AI: spec" and len(st) == n_steps + 1
      and st[-1]["undo_name"] == "AI: spec", "spec set makes one undo entry and one step that names it: %s (undo %s, step undo_name %s)"
      % (S(r), list(d.UndoNames)[:2], st[-1].get("undo_name")))
check(spec_mod.get(d) == SP, "the spec reads back")
n_steps = len(replay.steps(d))
r = rpc("spec", action="set", data=json.dumps(SP))
check(not r.get("ok") and len(replay.steps(d)) == n_steps and d.UndoCount == n_undo + 1,
      "storing the same spec again is refused: no step without an undo entry: %s" % S(r))

# reading is not a step
check(registry.TOOLS.get("spec_show", {}).get("mutates") is False, "spec_show is registered read-only")
n_steps, n_undo = len(replay.steps(d)), d.UndoCount
r = rpc("spec_show")
check(r.get("ok") and r.get("spec") == SP and len(replay.steps(d)) == n_steps and d.UndoCount == n_undo,
      "spec_show gives the spec and adds no step: %s" % S(r))
r = rpc("spec", action="show")
check(not r.get("ok") and "spec_show" in S(r) and len(replay.steps(d)) == n_steps,
      "spec action=show is refused with the read-only tool named, and adds no step: %s" % S(r))

# walking the timeline over the spec step moves the spec and nothing else
last = replay.steps(d)[-1]["n"]
r = rpc("replay_goto", n=last - 1)
check(r.get("ok") and spec_mod.get(d) is None and all(d.getObject(n) is not None for n in ground),
      "back before the spec: no spec, the level is still there: %s" % S(r))
r = rpc("replay_goto", n=last)
check(r.get("ok") and spec_mod.get(d) == SP, "forward again: the spec is back: %s" % S(r))

# the step reaches the window: packed like any object
SP2 = dict(SP, locale="us_irc2021")
d.saveCopy(os.path.join(TMP, "window.FCStd"))   # the window's model: the same as the worker's before the step
win = FreeCAD.openDocument(os.path.join(TMP, "window.FCStd"), True)
FreeCAD.setActiveDocument(d.Name)
w = pipeline.Watch(d)
r = rpc("spec", action="set", data=json.dumps(SP2))
w.stop()
check(r.get("ok") and not w.empty() and spec_mod.get(win) == SP,
      "the worker's change watch sees spec set (it is packed for the window)")
if not w.empty():
    path = os.path.join(TMP, "1_000001.pkl")
    pipeline.pack(d, w, path, {"tool": "spec"})
    pipeline.apply_now(win, pipeline.load_step(path))
check(spec_mod.get(win) == SP2, "the window's model has the spec after the step lands: %s" % spec_mod.get(win))
copy = os.path.join(TMP, "saved.FCStd")
d.saveCopy(copy)
back = FreeCAD.openDocument(copy, True)
FreeCAD.setActiveDocument(d.Name)
check(spec_mod.get(back) == SP2, "the saved file carries the spec")

# clear
r = rpc("spec", action="clear")
check(r.get("ok") and spec_mod.get(d) is None and d.UndoNames[0] == "AI: spec", "clear removes it as a step: %s" % S(r))
n_steps = len(replay.steps(d))
r = rpc("spec", action="clear")
check(not r.get("ok") and len(replay.steps(d)) == n_steps, "clear with nothing stored is refused (no empty step): %s" % S(r))
d.undo()
check(spec_mod.get(d) == SP2, "undo brings the cleared spec back")
r = rpc("check", scope="spec")
check(r.get("ok") and any("Living" in p for p in r["problems"]["spec"]), "check scope=spec uses it: %s" % S(r))

# links (furniture, repeated storeys, people) are not IFC problems
rpc("python", code="b = doc.addObject('Part::Box', 'Chair')\nl = doc.addObject('App::Link', 'ChairLink')\nl.LinkedObject = b")
r = rpc("check", scope="ifc")
check(r.get("ok") and not any("link" in p.lower() for p in r["problems"]["ifc"]) and r.get("clean")
      and any("link" in n.lower() for n in r.get("notes", [])),
      "a linked element is a note, not a problem: problems %s notes %s" % (r.get("problems"), r.get("notes")))

_harness.summary(bad, "FAILED: %d" % len(bad))
