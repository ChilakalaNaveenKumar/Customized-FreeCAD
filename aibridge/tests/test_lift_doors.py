"""Lift landing doors keep cutting the shaft through lift_edit, generic move/edit and a stray Python move; the shaft
keeps its name. Run with freecadcmd."""
import json, os, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "AIBridge"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import _harness
import FreeCAD, Draft
from aibridge import replay, server
from aibridge.tools import bim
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


def doors(d):
    out = []
    for o in d.Objects:
        if Draft.getType(o) == "Window" and o.Label.startswith("Lift door"):
            h = (o.Hosts or [None])[0]
            out.append((o.Label, h.Label if h else None, h is not None and not bim._uncut(o, h)))
    return out


def all_cut(tag):
    ds = doors(d)
    sh = d.getObjectsByLabel("Lift shaft")
    check(len(ds) == 4 and all(c and h == "Lift shaft" for _l, h, c in ds) and sh,
          "%s: 4 doors cut the shaft named 'Lift shaft': %s" % (tag, ds))


rpc("new_doc", name="LiftDoors")
d = FreeCAD.ActiveDocument
for i in range(4):
    rpc("level", name="L%d" % i, elevation="%dm" % (3 * i), height="3m")
    rpc("slab", outline="0,0; 12m,0; 12m,10m; 0,10m", level="L%d" % i, name="Slab %d" % i)
r = rpc("lift", at="6m,5m", name="Lift", door_side="west", machine_room=1)
check(r["ok"], "lift: %s" % S(r))
all_cut("new lift")
for k, a in (("move by", dict(by="0mm,162mm")), ("overrun", dict(overrun="1162mm")),
             ("no machine room", dict(machine_room=False, overrun="3.6m")), ("door side", dict(door_side="south"))):
    r = rpc("lift_edit", ref="Lift shaft", **a)
    check(r["ok"], "lift_edit %s: %s" % (k, S(r)))
    all_cut("after lift_edit " + k)

r = rpc("move", refs="Lift car", by="500mm,0")
check(r["ok"] and "lift_edit" in S(r), "generic move of a lift part moves the whole lift: %s" % S(r))
all_cut("after generic move")
x0 = d.getObjectsByLabel("Lift shaft")[0].Shape.BoundBox.Center.x
check(abs(d.getObjectsByLabel("Lift car")[0].Shape.BoundBox.Center.x - x0) < 5, "car stays centred in the shaft")

sh = d.getObjectsByLabel("Lift shaft")[0]   # what the AI did with Python: shift the shaft alone
sh.Placement.Base = sh.Placement.Base + FreeCAD.Vector(0, 300, 0)
d.recompute()
r = rpc("analyze")
txt = json.dumps(r)
check("lift_edit" in txt, "the checker points at lift_edit for a lift that came apart: %s" % txt[:300])
r = rpc("lift_edit", ref="Lift shaft")
check(r["ok"], "lift_edit with no changes rebuilds it: %s" % S(r))
all_cut("after rebuild")

print("ALL OK" if not bad else "FAILS: %d" % len(bad))
_harness.finish(bad)
