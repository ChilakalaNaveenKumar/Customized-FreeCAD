import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "AIBridge"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import _harness
import FreeCAD
import Draft
from aibridge import registry
from aibridge.tools import bim, copy as cp  # noqa: F401

F = []


def check(n, c, d=""):
    print(("PASS " if c else "FAIL ") + n, d)
    c or F.append(n)


def new(undo=1):
    d = FreeCAD.newDocument("c%d" % len(FreeCAD.listDocuments()))
    d.UndoMode = undo
    return d


def G(d, label):
    h = d.getObjectsByLabel(label)
    return h[0] if h else None


def call(_t, **kw):
    r = registry.call(_t, kw)
    print("   ", _t, {k: v for k, v in r.items() if k != "ms"})
    return r


def near(a, b, tol=0.01):
    return abs(a - b) <= tol


def state(d):
    return sorted((o.Name, round(o.Shape.Volume, 3) if hasattr(o, "Shape") and not o.Shape.isNull() else 0) for o in d.Objects)


def openings(w):
    return [o for o in w.InList if Draft.getType(o) == "Window" and w in o.Hosts]


# ---- wall with 2 windows + a door, in a level
d = new()
call("level", name="L1")
call("wall", points=["0,0", "6m,0", "6m,4m"], name="W", level="L1")
call("window", wall="W", offset="1m", segment=0)
call("window", wall="W", offset="3.5m", segment=0, width="1.5m", sill="1m")
call("door", wall="W", offset="1m", segment=1)
W = G(d, "W")
vol0, bb0 = W.Shape.Volume, FreeCAD.BoundBox(W.Shape.BoundBox)
n0 = len(openings(W))
check("setup: 3 openings", n0 == 3, n0)
r = call("copy", refs="W", offset="10m,0")
C = G(d, r["id"])
check("copy ok", r["ok"] and C is not None, r.get("error"))
check("copy volume identical", near(C.Shape.Volume, vol0, vol0 * 1e-3), (C.Shape.Volume, vol0))
check("copy has same 3 openings", len(openings(C)) == 3, len(openings(C)))
check("copied openings host the copy, not the original", all(o.Hosts == [C] for o in openings(C)) and len(openings(W)) == 3)
check("copy bbox shifted by 10 m, same size", near(C.Shape.BoundBox.XMin, bb0.XMin + 10000) and near(C.Shape.BoundBox.XLength, bb0.XLength) and near(C.Shape.BoundBox.ZLength, bb0.ZLength))
check("original untouched", near(W.Shape.Volume, vol0, 1) and near(W.Shape.BoundBox.XMin, bb0.XMin))
check("copy joined the level", C in G(d, "L1").Group and all(o in G(d, "L1").Group for o in openings(C)))
check("summary names count + units", "3 hosted openings" in r["summary"] and "m3" in r["summary"] and "10.00 m" in r["summary"], r["summary"])
W.Height = 2500
d.recompute()
check("deep: editing the original does not change the copy", near(C.Shape.BoundBox.ZLength, 3000), C.Shape.BoundBox.ZLength)
W.Height = 3000
d.recompute()
check("copy has its own baseline", C.Base is not W.Base and C.Base.Name != W.Base.Name)
for o in openings(C):
    check("copied opening has own sketch: " + o.Label, o.Base is not None and all(o.Base is not x.Base for x in openings(W)))
d.undo()
check("one undo step removes the copy", G(d, "W001") is None and len(openings(W)) == 3, [o.Label for o in d.Objects][-3:])
d.redo()

# to= point
r = call("copy", refs="W", to="30m,20m")
C2 = G(d, r["id"])
check("to= puts lower-left corner on the point", r["ok"] and near(C2.Shape.BoundBox.XMin, 30000) and near(C2.Shape.BoundBox.YMin, 20000) and near(C2.Shape.BoundBox.ZMin, 0), (C2.Shape.BoundBox.XMin, C2.Shape.BoundBox.YMin))
r = call("copy", refs="W", to="30m,20m,5m")
check("to= with z", r["ok"] and near(G(d, r["id"]).Shape.BoundBox.ZMin, 5000))

# copy only a window
win = [o for o in openings(W) if near(o.Width.Value, 1200)][0]
r = call("copy", refs=win.Label, offset="0,0,500mm")
check("copy onto its own opening is refused (tools-38)", not r["ok"] and "overlap" in r["error"] and "larger offset" in r["hint"], r)
r = call("copy", refs=win.Label, offset="1250mm,0")
check("copy of a lone window", r["ok"] and r["ids"] and near(G(d, r["id"]).Shape.BoundBox.XMin, win.Shape.BoundBox.XMin + 1250)
      and near(G(d, r["id"]).Shape.BoundBox.ZMin, win.Shape.BoundBox.ZMin), r.get("summary"))

# other object kinds
d = new()
call("slab", outline=["0,0", "8m,0", "8m,6m", "0,6m"], name="S", elevation="0")
call("roof", outline=["0,0", "8m,0", "8m,6m", "0,6m"], name="R", elevation="3m")
call("room", name="Rm", polygon=["0,0", "4m,0", "4m,3m", "0,3m"])
call("stairs", start="1m,1m", name="St")
Draft.makeWire([FreeCAD.Vector(0, 0, 0), FreeCAD.Vector(2000, 0, 0), FreeCAD.Vector(2000, 1000, 0)]).Label = "Poly"
d.recompute()
for lbl, off in (("S", "20m,0"), ("R", "20m,0"), ("Rm", "20m,0"), ("St", "0,20m"), ("Poly", "5m,5m")):
    o = G(d, lbl)
    v0, c0 = (o.Shape.Volume if o.Shape.Solids else o.Shape.Length), FreeCAD.BoundBox(o.Shape.BoundBox)
    r = call("copy", refs=lbl, offset=off)
    c = G(d, r["id"]) if r.get("ok") else None
    ok = c is not None and near(c.Shape.Volume if c.Shape.Solids else c.Shape.Length, v0, v0 * 1e-3) and near(c.Shape.BoundBox.XLength, c0.XLength) and near(c.Shape.BoundBox.ZLength, c0.ZLength)
    check("copy %s identical" % lbl, ok, r.get("summary") or r.get("error"))
sp, spc = G(d, "Rm"), G(d, "Rm001")
check("room copy keeps area", spc is not None and near(float(spc.Area.getValueAs("mm^2")), 12e6, 12), spc and spc.Area)

# multiple refs at once
d = new()
call("walls_from_rect", width="5m", depth="4m", name="Box")
call("slab", ref="Box", name="Fl")
call("door", wall="Box", offset="1m", segment=0)
r = call("copy", refs=["Box", "Fl"], offset="10m,0")
check("copy of wall + slab together", r["ok"] and len(r["ids"]) == 2 and r["openings_copied"] == 1, r.get("summary"))
r = call("copy", refs="Box,Fl", offset="0,10m")
check("refs as comma string", r["ok"] and len(r["ids"]) == 2)

# array
d = new()
call("walls_from_rect", width="4m", depth="3m", name="Cell")
call("window", wall="Cell", offset="1m", segment=0)
call("window", wall="Cell", offset="1m", segment=2)
cell = G(d, "Cell")
v0 = cell.Shape.Volume
r = call("array", refs="Cell", rows=2, cols=3, dx="6m", dy="5m")
check("array 2x3 makes 5 copies", r["ok"] and r["copies"] == 5 and len(r["ids"]) == 5, r.get("summary"))
walls = [o for o in d.Objects if Draft.getType(o) == "Wall"]
check("6 walls, each with 2 openings, identical volume", len(walls) == 6 and all(len(openings(w)) == 2 and near(w.Shape.Volume, v0, v0 * 1e-3) for w in walls), [(w.Label, len(openings(w))) for w in walls])
xs = sorted((round(w.Shape.BoundBox.XMin), round(w.Shape.BoundBox.YMin)) for w in walls)
check("array positions", xs == sorted((c * 6000 - 100 + 100 - 100 + 100 if False else c * 6000 - 100, rr * 5000 - 100) for rr in range(2) for c in range(3)), xs)
check("array total windows 12", len([o for o in d.Objects if Draft.getType(o) == "Window"]) == 12)
r = call("array", refs="Cell", rows=1, cols=1)
check("1x1 array rejected", not r["ok"])
r = call("array", refs="Cell", rows=1, cols=3)
check("zero spacing rejected", not r["ok"] and "hint" in r, r.get("error"))
r = call("array", refs="Cell", rows=20, cols=20, dx="1m", dy="1m")
check("huge array rejected", not r["ok"])

# rejections leave the document unchanged (also with undo disabled)
for undo in (1, 0):
    d = new(undo)
    call("walls_from_rect", width="4m", depth="3m", name="Cell")
    snap = state(d)
    n = len(d.Objects)
    for kw, tag in (({"refs": "Cell"}, "no offset"), ({"refs": "Cell", "offset": "1m,0", "to": "2m,2m"}, "both"), ({"refs": "Cell", "offset": "0,0"}, "zero offset"), ({"refs": "Nope", "offset": "1m,0"}, "unknown ref"), ({"refs": "Building", "offset": "1m,0"}, "container")):
        if tag == "container":
            call("level", name="L1")
            snap, n = state(d), len(d.Objects)
        r = call("copy", **kw)
        check("copy rejected: %s (undo=%d)" % (tag, undo), not r["ok"] and state(d) == snap and len(d.Objects) == n, r.get("error"))

# verifier catches a bad copy
d = new()
call("wall", points=["0,0", "4m,0"], name="A")
call("wall", points=["0,5m", "5m,5m"], name="B")
bad = cp._verify([(G(d, "A"), G(d, "B"))], FreeCAD.Vector(0, 5000, 0))
check("verifier flags mismatching copy", len(bad[0]) >= 2, bad[0][:2])

# a failing post-check removes everything the copy created, even with undo disabled
import types
real = cp._verify
cp._verify = lambda pairs, v: (["forced mismatch"], False)
for undo in (1, 0):
    d = new(undo)
    call("walls_from_rect", width="4m", depth="3m", name="Cell")
    call("window", wall="Cell", offset="1m", segment=0)
    snap, n = state(d), len(d.Objects)
    r = call("copy", refs="Cell", offset="9m,0")
    check("failed post-check leaves doc unchanged (undo=%d)" % undo, not r["ok"] and "forced mismatch" in r["error"] and state(d) == snap and len(d.Objects) == n, (n, len(d.Objects)))
cp._verify = real

# colours: copied and compared through the view object (mocked, headless has no GUI)
mk = lambda col: types.SimpleNamespace(ViewObject=types.SimpleNamespace(ShapeColor=col, Transparency=10, LineWidth=2.0))
o, c = mk((1.0, 0.0, 0.0)), mk((0.5, 0.5, 0.5))
check("colour mismatch is detected", cp._color_diffs(o, c) == (["ShapeColor"], True), cp._color_diffs(o, c))
cp._copy_view(o, c)
check("colours copied over", cp._color_diffs(o, c) == ([], True) and c.ViewObject.ShapeColor == (1.0, 0.0, 0.0))

print("FAILS:", F)
_harness.finish(F)
