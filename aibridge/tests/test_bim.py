import math
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "AIBridge"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import _harness
import FreeCAD
from aibridge import registry
from aibridge.tools import bim  # noqa: F401

F = []


def check(n, c, d=""):
    print(("PASS " if c else "FAIL ") + n, d)
    c or F.append(n)


def new():
    d = FreeCAD.newDocument("t%d" % len(FreeCAD.listDocuments()))
    d.UndoMode = 1
    return d


def call(_t, **kw):
    r = registry.call(_t, kw)
    print("   ", _t, {k: v for k, v in r.items() if k != "ms"})
    return r


def G(d, label):
    h = d.getObjectsByLabel(label)
    return h[0] if h else None


def near(a, b, tol=1.0):
    return abs(a - b) <= tol


def state(d):
    return sorted((o.Name, round(o.Shape.Volume, 3) if hasattr(o, "Shape") and not o.Shape.isNull() else 0) for o in d.Objects)


# ---- walls: units, directions, alignment
d = new()
r = call("wall", points=["0,0", "8m,0"], thickness="200mm", height="3m")
w = G(d, r["id"]) if r["ok"] else None
check("wall along X ok", r["ok"] and "8.00 m total" in r["summary"] and "200 mm thick" in r["summary"], r.get("summary"))
check("wall X volume", w and near(w.Shape.Volume, 8000 * 200 * 3000, 1e3), w and w.Shape.Volume)
r = call("wall", points=[[0, "1m"], [0, "5m"]], thickness="0.2m", height="10ft", name="WallY")
w = G(d, "WallY")
check("wall along Y, ft height", r["ok"] and near(w.Shape.BoundBox.ZLength, 3048, 0.5) and near(w.Shape.BoundBox.YLength, 4000), r.get("summary"))
r = call("wall", points="0,0;3m,4m", thickness="200mm", height="3m", name="Diag")
w = G(d, "Diag")
check("wall diagonal 5 m", r["ok"] and r["total"] == "5.00 m" and near(w.Shape.Volume, 5000 * 200 * 3000, 1e3), r.get("summary"))
r = call("wall", points=["0,0", "26'3\",0"], name="Imperial")
check("wall ft-in length", r["ok"] and r["total"] == "26'-3\"" and near(G(d, "Imperial").Base.Shape.Length, 8001.6), r.get("total"))  # ft-in input -> ft-in summary
r = call("wall", points=["0,0", "0,0"])
check("zero-length wall rejected", not r["ok"], r.get("error"))
r = call("wall", points=["0,0", "1m,0"], thickness="30deg")
check("bad unit rejected", not r["ok"] and "hint" in r, r.get("error"))

for al, ylo, yhi in (("left", 0, 200), ("center", -100, 100), ("right", -200, 0)):
    d = new()
    r = call("wall", points=["0,0", "4m,0"], align=al)
    bb = G(d, r["id"]).Shape.BoundBox
    check("align %s" % al, near(bb.YMin, ylo) and near(bb.YMax, yhi), (bb.YMin, bb.YMax))

# ---- closed rectangle
d = new()
r = call("walls_from_rect", width="8m", depth="6m", origin="1m,1m", name="House")
w = G(d, "House")
check("rect walls 28 m total", r["ok"] and r["total"] == "28.00 m" and len(r["segments"]) == 4, r.get("summary"))
check("rect volume", near(w.Shape.Volume, 28000 * 200 * 3000, 1e4), w.Shape.Volume)
check("rect base is non-face wire", not w.Base.Shape.Faces and w.Base.Closed)
r2 = call("walls_from_rect", width="8m", depth="6m", align="inside", name="In")
bb = G(d, "In").Shape.BoundBox
check("rect inside align keeps outer size", near(bb.XLength, 8000) and near(bb.YLength, 6000), (bb.XLength, bb.YLength))
r3 = call("walls_from_rect", width="8m", depth="6m", align="outside", name="Out")
bb = G(d, "Out").Shape.BoundBox
check("rect outside align grows", near(bb.XLength, 8400) and near(bb.YLength, 6400), (bb.XLength, bb.YLength))

# ---- level
d = new()
r = call("level", name="L1", elevation="0m", height="3m")
check("level created w/ site+building", r["ok"] and "Site" in r["summary"] and "Building" in r["summary"], r.get("summary"))
r = call("level", name="L2", elevation="3m", height="2.8m")
check("2nd level, no new site", r["ok"] and "created" not in r["summary"], r.get("summary"))
r = call("level", name="L2")
check("duplicate level rejected", not r["ok"], r.get("error"))
r = call("walls_from_rect", width="5m", depth="4m", level="L2", name="Up")
up = G(d, "Up")
check("wall on L2 at 3 m, height from level", r["ok"] and near(up.Shape.BoundBox.ZMin, 3000) and near(up.Shape.BoundBox.ZLength, 2800), (up.Shape.BoundBox.ZMin, up.Shape.BoundBox.ZLength))
check("wall is in level group", up in G(d, "L2").Group)
check("levels in building, building in site", G(d, "L2") in G(d, "Building").Group and G(d, "Building") in G(d, "Site").Group)
r = call("wall", points=["0,0", "1m,0"], level="NoSuchLevel")
check("unknown level rejected", not r["ok"], r.get("error"))
r = call("wall", points=["0,0", "1m,0"], level="Up")
check("non-level rejected as level", not r["ok"], r.get("error"))

# ---- doors / windows
d = new()
call("wall", points=["0,0", "8m,0", "8m,6m"], name="W")
w = G(d, "W")
v0 = w.Shape.Volume
r = call("window", wall="W", offset="1m", segment=0)
check("window seg0", r["ok"], r.get("summary"))
v1 = w.Shape.Volume
check("window cut wall by ~1.2x1.2x200", near(v0 - v1, 1200 * 1200 * 200, 5e4), v0 - v1)
r = call("door", wall="W", offset="3m", segment=0)
v2 = w.Shape.Volume
check("door cut wall by ~0.9x2.1x200", r["ok"] and near(v1 - v2, 900 * 2100 * 200, 5e4), v1 - v2)
r = call("window", wall="W", offset="1.5m", segment=1, width="1m", height="1m", sill="1m")
check("window seg1 (Y direction)", r["ok"], r.get("summary"))
win = G(d, r["id"])
bb = win.Shape.BoundBox
check("seg1 window sits at x=8m, y=1.5..2.5m", near(bb.YMin, 1500, 2) and near(bb.YMax, 2500, 2) and 7800 <= bb.XMin and bb.XMax <= 8100, (bb.XMin, bb.XMax, bb.YMin, bb.YMax))
check("window sill 1 m", near(bb.ZMin, 1000, 2) and near(bb.ZMax, 2000, 2), (bb.ZMin, bb.ZMax))
r = call("window", wall="W", at="6m,0", width="1m")
check("window by at= point on seg0 centred", r["ok"] and r["segment"] == 0 and r["offset"] == "5.50 m", r.get("summary"))
r = call("window", wall="W", at="8m,5m", width="1m")
check("at= picks segment 1", r["ok"] and r["segment"] == 1, r.get("summary"))

snap = state(d)
n0 = len(d.Objects)
r = call("window", wall="W", offset="1.5m", segment=0)
check("overlap rejected", not r["ok"] and "overlaps" in r["error"], r.get("error"))
check("overlap leaves doc unchanged", state(d) == snap and len(d.Objects) == n0)
r = call("door", wall="W", offset="3.5m", segment=0, width="1m")
check("door overlapping door rejected", not r["ok"])
r = call("window", wall="W", offset="7.5m", segment=0)
check("too wide for segment rejected", not r["ok"] and "does not fit" in r["error"], r.get("error"))
r = call("window", wall="W", offset="4m", segment=0, height="2.5m", sill="900mm")
check("too tall for wall rejected", not r["ok"] and "does not fit" in r["error"], r.get("error"))
r = call("window", wall="W", offset="-1m", segment=0)
check("negative offset rejected", not r["ok"])
r = call("window", wall="W", offset="1m", segment=7)
check("bad segment rejected", not r["ok"] and "hint" in r, r.get("error"))
r = call("window", wall="W", offset="1m")
check("multi-seg wall needs segment", not r["ok"] and "hint" in r, r.get("error"))
r = call("window", wall="W", offset="1m", segment=0, preset="Nonsense")
check("bad preset rejected", not r["ok"], r.get("error"))
check("rejections left doc unchanged", state(d) == snap and len(d.Objects) == n0)

# opening on a diagonal wall
call("wall", points=["0,10m", "6m,18m"], name="Dg")
r = call("window", wall="Dg", offset="2m", segment=0)
dg = G(d, "Dg")
check("window on diagonal cuts wall", r["ok"] and near(dg.Shape.Volume, 10000 * 200 * 3000 - 1200 * 1200 * 200, 5e4), dg.Shape.Volume)

# opening on a levelled wall joins the level
d = new()
call("level", name="L1")
call("walls_from_rect", width="5m", depth="4m", level="L1", name="R")
r = call("door", wall="R", offset="1m", segment=0)
check("door joins the wall's level", r["ok"] and G(d, r["id"]) in G(d, "L1").Group)

# ---- slab, roof, room, stairs
d = new()
call("level", name="L1", elevation="0m", height="3m")
call("walls_from_rect", width="8m", depth="6m", level="L1", name="Shell", align="inside")
r = call("slab", ref="Shell", thickness="200mm", level="L1")
s = G(d, r["id"])
check("slab 48 m2 x 200 mm, top at level", r["ok"] and r["area"] == "48.00 m2" and near(s.Shape.Volume, 48e6 * 200, 1e4) and near(s.Shape.BoundBox.ZMax, 0), (s.Shape.Volume, s.Shape.BoundBox.ZMax))
r = call("slab", outline=["0,0", "4m,0", "4m,3m", "0,3m"], thickness="150mm", elevation="3m", top=False, name="Deck")
s = G(d, "Deck")
check("slab bottom at 3 m", r["ok"] and near(s.Shape.BoundBox.ZMin, 3000) and near(s.Shape.BoundBox.ZMax, 3150), (s.Shape.BoundBox.ZMin, s.Shape.BoundBox.ZMax))
r = call("slab", outline=["0,0", "1m,0"])
check("2-point slab rejected", not r["ok"])

r = call("roof", outline=["0,0", "8m,0", "8m,6m", "0,6m"], pitch="30deg", thickness="200mm", elevation="3m", name="Rf")
rf = G(d, "Rf")
exp_top = 3000 + 3000 * math.tan(math.radians(30)) + 200 / math.cos(math.radians(30))
check("roof ridge height as expected", r["ok"] and near(rf.Shape.BoundBox.ZMax, exp_top, 1.0), (rf.Shape.BoundBox.ZMax, exp_top))
check("roof ridge rise 1.73 m", r["ridge_rise"] == "1.73 m", r.get("ridge_rise"))
check("roof footprint = outline (no overhang)", near(rf.Shape.BoundBox.XLength, 8000, 2) and near(rf.Shape.BoundBox.YLength, 6000, 2), (rf.Shape.BoundBox.XLength, rf.Shape.BoundBox.YLength))
r = call("roof", ref="Shell", pitch="45deg", name="Rf2")
rf2 = G(d, "Rf2")
check("roof from wall ref sits on wall top", r["ok"] and near(rf2.Shape.BoundBox.ZMin, 3000, 1) and near(rf2.Shape.BoundBox.ZMax, 3000 + 3000 + 200 / math.cos(math.radians(45)), 1.5), (rf2.Shape.BoundBox.ZMin, rf2.Shape.BoundBox.ZMax))
r = call("roof", outline=["0,0", "8m,0", "8m,6m", "0,6m"], overhang="500mm", elevation="3m", name="Rf3")
rf3 = G(d, "Rf3")
check("roof overhang widens eave", r["ok"] and near(rf3.Shape.BoundBox.XLength, 9000, 5), rf3.Shape.BoundBox.XLength)
r = call("roof", outline=["0,0", "8m,0", "8m,6m", "0,6m"], pitch="95deg")
check("pitch 95 rejected", not r["ok"])
r = call("roof", outline=["0,0", "8m,0", "8m,6m", "0,6m"], pitch="0.5rad", elevation="3m", name="Rf4")
check("pitch in rad accepted", r["ok"], r.get("summary"))

r = call("room", name="Living", ref="Shell")
check("room from walls = interior area", r["ok"] and r["area"] == "42.56 m2", r.get("area"))
r = call("room", name="Study", polygon=["0,0", "3m,0", "3m,4m", "0,4m"], level="L1")
check("room from polygon 12 m2", r["ok"] and r["area"] == "12.00 m2", r.get("area"))
check("room in level", G(d, "Study") in G(d, "L1").Group)
r = call("room", name="Bad")
check("room without geometry rejected", not r["ok"])

r = call("stairs", start="1m,1m", direction="+x", width="1m", height="3m", name="St")
st = G(d, "St")
bb = st.Shape.BoundBox
check("stairs run 4.48 m rise to 2.82 m", r["ok"] and near(bb.XLength, 4480, 1) and near(bb.ZMax, 3000 - 3000 / 17.0, 1) and near(bb.XMin, 1000, 1), (bb.XMin, bb.XLength, bb.ZMax))
check("stairs centred on start line (y 0.5..1.5 m)", near(bb.YMin, 500, 1) and near(bb.YMax, 1500, 1), (bb.YMin, bb.YMax))
r = call("stairs", start="0,0", direction="90deg", width="1m", height="2.5m", steps=14, name="St2")
bb = G(d, "St2").Shape.BoundBox
check("stairs toward +y 90deg", r["ok"] and near(bb.YLength, 13 * 280, 1) and near(bb.XMin, -500, 1), (bb.YLength, bb.XMin))
r = call("stairs", start="0,0", direction="-1,-1", height="3m", name="St3")
check("stairs diagonal vector", r["ok"], r.get("summary"))

# undo: one tool call = one undo step; failures leave nothing behind even with undo disabled
d = new()
n = len(d.Objects)
call("walls_from_rect", width="4m", depth="3m", name="U")
call("window", wall="U", offset="1m", segment=0)
d.undo()
check("undo removes only the window", G(d, "Window") is None and G(d, "U") is not None)
d.undo()
check("second undo removes the wall", len(d.Objects) == n, len(d.Objects))
for undo in (1, 0):
    d = FreeCAD.newDocument("u%d" % undo)
    d.UndoMode = undo
    call("walls_from_rect", width="4m", depth="3m", name="U")
    call("window", wall="U", offset="1m", segment=0)
    snap = state(d)
    for kw in ({"offset": "1.5m", "segment": 0}, {"offset": "3.5m", "segment": 0, "width": "1m"}, {"offset": "1m", "segment": 0, "height": "5m"}):
        r = call("window", wall="U", **kw)
        check("rejected window leaves doc unchanged (undo=%d)" % undo, not r["ok"] and state(d) == snap)
# a failure after objects were built is cleaned up by the guard
real = bim._area_of
bim._area_of = lambda pts: 1.0
d = FreeCAD.newDocument("g")
d.UndoMode = 0
r = call("slab", outline=["0,0", "4m,0", "4m,3m", "0,3m"])
check("slab post-check failure cleans up (undo=0)", not r["ok"] and len(d.Objects) == 0, [o.Label for o in d.Objects])
bim._area_of = real

print("FAILS:", F)


# regression: a floor-level door must not shrink slab/roof/room made from the wall (found in live test)
def _door_split_regression():
    from aibridge import registry as R
    R.call("new_doc", {"name": "DoorSplit"}) if "new_doc" in R.TOOLS else FreeCAD.newDocument("DoorSplit")
    R.call("walls_from_rect", {"width": "10m", "depth": "8m", "align": "inside"})
    R.call("door", {"wall": "Wall", "segment": 0, "offset": "1.5m", "width": "1m"})
    s = R.call("slab", {"ref": "Wall"}); r = R.call("roof", {"ref": "Wall", "pitch": "30deg"})
    m = R.call("room", {"name": "All", "ref": "Wall"})
    check("door split: slab still 80 m2 under the walls", s.get("area") == "80.00 m2" and "to 0 mm" in s.get("summary",""), s)
    check("door split: roof rises ~2.3 m", r.get("ok") and r.get("ridge_rise", "").endswith(" m") and float(r["ridge_rise"].split()[0]) > 2, r)
    check("door split: room is the full interior", m.get("ok") and abs(float(m["area"].split()[0]) - 9.6 * 7.6) < 0.05, m)
_door_split_regression()
print("FAILS:", F)
_harness.finish(F)
