# Proportional post-check (only objects a call touches), LAST, colour-refresh gating, replay notices headless.
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "AIBridge"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import _harness
import FreeCAD
import Part
from FreeCAD import Vector as V

from aibridge import registry, replay, server
from aibridge.registry import tool

fails = []


def check(c, msg):
    print(("ok   " if c else "FAIL ") + msg)
    if not c:
        fails.append(msg)


def rpc(t, **a):
    return server.handle_line(json.dumps({"id": 1, "tool": t, "args": a}))["result"]


BOWTIE = [V(0, 0, 0), V(10, 10, 0), V(10, 0, 0), V(0, 10, 0), V(0, 0, 0)]


@tool("_t_bad_shape", "test: adds an object with an invalid shape")
def _t_bad_shape():
    o = registry.doc().addObject("Part::Feature", "BadFace")
    o.Shape = Part.Face(Part.makePolygon(BOWTIE))
    return {"id": o.Label}


@tool("_t_bad_state", "test: adds a cut with no inputs (recompute error)")
def _t_bad_state():
    registry.doc().addObject("Part::Cut", "EmptyCut")
    return {}


@tool("_t_box", "test: adds a box")
def _t_box(name="B"):
    o = registry.doc().addObject("Part::Box", name)
    return {"id": o.Label}


@tool("_t_relabel", "test: relabels an object")
def _t_relabel(ref, label):
    registry.obj(ref).Label = label
    return {"id": label}


server.load_tools()
d = FreeCAD.newDocument("RW")
FreeCAD.setActiveDocument("RW")

n0 = len(d.Objects)
r = rpc("_t_bad_shape")
check(r["ok"] is False and "broken" in r["error"], "invalid shape made by a call is refused: %s" % r.get("error"))
check(len(d.Objects) == n0, "refused call is undone")
r = rpc("_t_bad_state")
check(r["ok"] is False and "broken" in r["error"], "recompute error made by a call is refused: %s" % r.get("error"))
check(d.getObject("EmptyCut") is None, "refused cut is undone")

# a broken object that was there before (made outside the bridge) never fails later calls
pre = d.addObject("Part::Feature", "OldBad")
pre.Shape = Part.Face(Part.makePolygon(BOWTIE))
d.recompute()
r = rpc("_t_box", name="Box1")
check(r["ok"], "untouched pre-existing invalid object: call succeeds")
check(registry.LAST["names"] >= {"Box1"} and "OldBad" not in registry.LAST["names"], "LAST holds only what the call touched: %s" % registry.LAST["names"])
r = rpc("_t_relabel", ref="OldBad", label="OldBad2")
check(r["ok"], "touched pre-existing invalid object (was invalid before): call succeeds: %s" % r.get("error"))
check("OldBad" in registry.LAST["names"], "relabel touches the object")

# full-model scan still available for review tools
check("OldBad2" in registry.broken(d), "broken(d) full scan still reports old problems")
check("OldBad2" not in registry.broken(d, only={"Box1"}), "broken(d, only) limits shape checks to those names")
check(registry.broken(d, only=set()) == {}, "only=set(): no shape checks, no state errors")

# colour refresh gating
rec = registry._Touched(d)
rec.names = {"Box1"}
check(not rec.colours_changed(d), "a plain box does not re-colour walls")
import Arch
import Draft
w = Arch.makeWall(Draft.makeLine(V(0, 0, 0), V(3000, 0, 0)), width=200, height=2500)
d.recompute()
rec.names = {w.Name}
check(rec.colours_changed(d), "a wall change re-colours walls")

# observers are detached after every call (failed ones too)
r = rpc("_t_bad_shape")
r2 = rpc("_t_box", name="Box2")
check(r2["ok"] and registry.LAST["names"] == {"Box2"},
      "after a refused call the next call starts clean: %s" % registry.LAST["names"])

# replay notices are a no-op headless and never raise
try:
    replay.changed(); raised = None
except Exception as e:
    raised = e
check(raised is None, "replay.changed headless")

# a big-ish model: the post-check cost does not grow with untouched objects
import time
for i in range(1500):
    b = d.addObject("Part::Box", "Bulk%d" % i)
    b.Placement.Base = V(i * 20, 0, 0)
d.recompute()
registry.broken(d)  # warm validity cache like a long session would
t = time.time()
r = rpc("_t_box", name="Box3")
ms_small = (time.time() - t) * 1000
t = time.time()
registry.broken(d)
ms_full = (time.time() - t) * 1000
check(r["ok"], "call on a 1500-object model: %.1f ms (full scan alone %.1f ms)" % (ms_small, ms_full))
# BIM's IFC observer: deleting in a plain model no longer imports IfcOpenShell (the GUI-only module is faked here)
import types
from aibridge import guards
calls = []


class _FakeObs:
    def slotDeletedObject(self, obj):
        calls.append(("del", obj.Name))

    def slotRemoveDynamicProperty(self, obj, prop):
        calls.append(("rm", prop))


pkg = types.ModuleType("nativeifc")
mod = types.ModuleType("nativeifc.ifc_observer")
mod.ifc_observer = _FakeObs
pkg.ifc_observer = mod
sys.modules["nativeifc"], sys.modules["nativeifc.ifc_observer"] = pkg, mod
check(guards.install_ifc_guard(), "IFC guard installed")
o = _FakeObs()
x = d.addObject("Part::Box", "DelMe")
o.slotDeletedObject(x)
o.slotRemoveDynamicProperty(x, "Tmp")
check(calls == [], "plain model: BIM's IFC code is not reached (no IfcOpenShell import): %s" % calls)
p = d.addObject("App::FeaturePython", "Proj")
p.addProperty("App::PropertyString", "Class")
p.Class = "IfcProject"
o.slotDeletedObject(p)
check(calls == [("del", "Proj")], "an IfcProject object is still handed to BIM: %s" % calls)
child = d.addObject("App::DocumentObjectGroup", "InProj")
p.addProperty("App::PropertyLinkList", "Kids")
p.Kids = [child]
check(not guards._no_ifc_project(child), "an object under an IfcProject is still handed to BIM")
del sys.modules["nativeifc"], sys.modules["nativeifc.ifc_observer"]
print("FAILS: %s" % fails if fails else "ALL OK")
_harness.finish(fails)
