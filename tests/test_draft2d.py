"""2D drafting tools (draft2d): offset, trim/extend, corner, mirror, rotate, scale, arrays, hatch, dimensions, leader,
layers, clone, blocks, measure, rename, group, align, revision cloud, scale bar, axis grid, north arrow."""
import json, os, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "AIBridge"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import _harness
import FreeCAD
import Part
from FreeCAD import Vector
from aibridge import replay, server
server.load_tools()
replay.ROOT = tempfile.mkdtemp()
bad = []
def rpc(_t, **a):
    return server.handle_line(json.dumps({"id": 1, "tool": _t, "args": a}))["result"]
def check(c, m):
    print(("ok   " if c else "FAIL ") + m)
    if not c: bad.append(m)
def S(r):
    return r.get("summary") or "%s | %s" % (r.get("error"), r.get("hint"))
def O(label):
    return FreeCAD.ActiveDocument.getObjectsByLabel(label)[0]
def near(a, b, tol=0.5):
    return abs(a - b) <= tol
def pts(label):
    o = O(label)
    t = o.Base if hasattr(o, "Base") and o.Base is not None else o
    return [t.Placement.multVec(p) for p in t.Points]

rpc("new_doc", name="Draft2d")
d = FreeCAD.ActiveDocument

# offset
rpc("polyline", points="0,0; 4m,0; 4m,3m")
L = d.Objects[-1].Label
r = rpc("offset", ref=L, distance="500mm", side="left")
check(r["ok"] and near(min(v.Point.y for v in O(r["id"]).Shape.Vertexes), 500) and
      near(max(v.Point.x for v in O(r["id"]).Shape.Vertexes), 3500), "open offset to the left (inside the turn): %s" % S(r))
r = rpc("offset", ref=L, distance="500mm", side="both")
check(r["ok"] and len(r["ids"]) == 2, "offset both sides gives two lines: %s" % S(r))
rpc("rect", corner="10m,0", width="2m", height="1m")
R = d.Objects[-1].Label
r = rpc("offset", ref=R, distance="250mm", side="outside")
bb = O(r["id"]).Shape.BoundBox if r["ok"] else None
check(r["ok"] and near(bb.XLength, 2500) and near(bb.YLength, 1500), "closed outline offset outside: %s" % S(r))
r = rpc("offset", ref=R, distance="250mm", side="left")
check(not r["ok"] and "outside" in r.get("hint", ""), "closed outline refuses side=left: %s" % S(r))
r = rpc("offset", ref=R, distance="2m", side="inside")
check(not r["ok"], "inside offset larger than the shape fails: %s" % S(r))
rpc("wall", points="0,10m; 6m,10m", thickness="200mm", height="3m", name="W1")
r = rpc("offset", ref="W1", distance="3m", side="right", as_wall=True, name="W2")
w2 = O("W2") if r["ok"] else None
check(r["ok"] and w2 is not None and near(w2.Shape.BoundBox.Center.y, 7000) and near(w2.Height.Value, 3000),
      "wall offset as a new wall 3 m to the right: %s" % S(r))

# trim / extend
rpc("line", start="0,20m", end="3m,20m")
LN = d.Objects[-1].Label
rpc("line", start="5m,18m", end="5m,22m")
B = d.Objects[-1].Label
r = rpc("trim_extend", ref=LN, boundary=B)
check(r["ok"] and near(pts(LN)[-1].x, 5000) and "extended" in r["summary"], "line extended to boundary: %s" % S(r))
rpc("line", start="4m,18m", end="4m,22m")
B2 = d.Objects[-1].Label
r = rpc("trim_extend", ref=LN, boundary=B2, end="end")
check(r["ok"] and near(pts(LN)[-1].x, 4000) and "trimmed" in r["summary"], "line trimmed back at a crossing: %s" % S(r))
rpc("line", start="0,25m", end="3m,25m")
P = d.Objects[-1].Label
r = rpc("trim_extend", ref=LN, boundary=P)
check(not r["ok"] and "parallel" in r.get("hint", ""), "parallel boundary fails: %s" % S(r))

# corner
rpc("line", start="20m,0", end="23m,0")
A1 = d.Objects[-1].Label
rpc("line", start="25m,1m", end="25m,4m")
A2 = d.Objects[-1].Label
r = rpc("corner", refs="%s,%s" % (A1, A2), radius="0")
check(r["ok"] and (pts(A1)[-1] - Vector(25000, 0, 0)).Length < 0.5 and (pts(A2)[0] - Vector(25000, 0, 0)).Length < 0.5,
      "two lines joined sharp at (25 m, 0): %s" % S(r))
r = rpc("corner", refs="%s,%s" % (A1, A2), radius="500mm", kind="fillet")
arc = d.Objects[-1]
check(r["ok"] and near(pts(A1)[-1].x, 24500) and near(pts(A2)[0].y, 500) and near(arc.Shape.Edges[0].Curve.Radius, 500),
      "fillet r 500 trims both and adds the arc: %s" % S(r))
rpc("polyline", points="30m,0; 34m,0; 34m,3m; 30m,3m", closed=True)
PL = d.Objects[-1].Label
r = rpc("corner", refs=PL, radius="300mm", kind="chamfer", vertex=1)
check(r["ok"] and len(O(PL).Points) == 5, "chamfer one polyline corner: %s" % S(r))
r = rpc("corner", refs=PL, radius="400mm")
check(r["ok"] and abs(O(PL).FilletRadius.Value - 400) < 1e-6, "fillet every corner of a polyline: %s" % S(r))
r = rpc("corner", refs="%s,%s" % (LN, P), radius="0")
check(not r["ok"] and "parallel" in r["error"], "parallel lines cannot corner: %s" % S(r))
r = rpc("corner", refs="W1,W2", radius="1m")
check(not r["ok"] and "sharp" in r["error"], "walls refuse a radius: %s" % S(r))

# rotate / mirror / scale (walls keep openings)
rpc("wall", points="0,40m; 5m,40m", thickness="200mm", height="3m", name="RW")
rpc("door", wall="RW", offset="1m", name="RD")
r = rpc("rotate", refs="RW", angle="90deg", center="0,40m")
bb = O("RW").Shape.BoundBox
check(r["ok"] and near(bb.YLength, 5000, 1) and near(bb.XLength, 200, 1) and "RD" in r["summary"],
      "wall rotated 90 deg with its door: %s" % S(r))
check(near(O("RD").Shape.BoundBox.Center.x, 0, 150) and O("RD").Shape.BoundBox.Center.y > 40000, "door followed the wall")
r = rpc("rotate", refs="RW", angle="360deg")
check(not r["ok"], "full-turn rotate refused: %s" % S(r))
r = rpc("rotate", refs="RW", angle="90deg", center="0,40m", copy=True)
check(r["ok"] and r["id"] != "RW" and near(O(r["id"]).Shape.BoundBox.XLength, 5000, 1), "rotated copy: %s" % S(r))
r = rpc("mirror", refs="RW", p1="2m,0", p2="2m,50m", copy=True)
mw = O(r["id"]) if r["ok"] else None
check(r["ok"] and near(mw.Shape.BoundBox.Center.x, 4000, 1) and any(getattr(h, "Hosts", None) for h in mw.InList),
      "mirrored wall copy at x=4 m keeps a door: %s" % S(r))
rpc("box", corner="0,0", length="1m", width="1m", height="1m")
BX = d.Objects[-1].Label
r = rpc("mirror", refs=BX, plane="yz", at="5m,0,0", copy=True)
check(r["ok"] and near(O(r["id"]).Shape.BoundBox.XMin, 9000), "solid mirrored across x=5 m: %s" % S(r))
r = rpc("mirror", refs=BX, p1="1m,1m", p2="1m,1m")
check(not r["ok"], "mirror line of one point refused: %s" % S(r))
r = rpc("scale", refs=R, factor=2, center="10m,0")
check(r["ok"] and near(O(R).Shape.BoundBox.XLength, 4000) and near(O(R).Shape.BoundBox.YLength, 2000),
      "rectangle scaled x2 about its corner: %s" % S(r))
r = rpc("scale", refs="W1", factor="2,1", center="0,10m")
check(r["ok"] and near(O("W1").Shape.BoundBox.XLength, 12000, 250), "wall baseline stretched x2 in x: %s" % S(r))
r = rpc("scale", refs=R, factor="0")
check(not r["ok"], "zero factor refused: %s" % S(r))

# arrays
rpc("circle", center="50m,0", radius="200mm")
C = d.Objects[-1].Label
r = rpc("array_polar", refs=C, count=6, center="50m,2m")
check(r["ok"] and near(O(r["id"]).Shape.Length, 6 * O(C).Shape.Length, 1), "polar array of 6: %s" % S(r))
r = rpc("array_polar", refs=C, count=1, center="50m,2m")
check(not r["ok"], "polar count 1 refused: %s" % S(r))
rpc("polyline", points="60m,0; 70m,0; 70m,10m")
PTH = d.Objects[-1].Label
r = rpc("array_path", ref=C, path=PTH, count=5)
check(r["ok"] and near(O(r["id"]).Shape.Length, 5 * O(C).Shape.Length, 1), "path array of 5: %s" % S(r))
r = rpc("array_path", ref=C, path=C, count=5)
check(not r["ok"], "path = ref refused: %s" % S(r))

# hatch
rpc("rect", corner="80m,0", width="3m", height="2m")
H = d.Objects[-1].Label
O(H).MakeFace = True
d.recompute()
r = rpc("hatch", ref=H, pattern="tile")
hb = O(r["id"]).Shape.BoundBox if r["ok"] else None
check(r["ok"] and len(O(r["id"]).Shape.Edges) >= 15 and hb.XMin >= 79999 and hb.XMax <= 83001, "tile hatch in a rect: %s" % S(r))
for pat in ("brick", "concrete", "earth", "insulation", "wood"):
    r = rpc("hatch", ref=H, pattern=pat, angle="30deg")
    check(r["ok"], "%s hatch: %s" % (pat, S(r)))
rpc("slab", outline="90m,0; 94m,0; 94m,3m; 90m,3m", thickness="200mm")
r = rpc("hatch", ref=d.Objects[-1].Label, pattern="concrete", scale=2)
check(r["ok"], "solid slab hatched on its top face: %s" % S(r))
r = rpc("hatch", ref=H, pattern="marble")
check(not r["ok"] and "tile" in r.get("hint", ""), "unknown pattern lists the choices: %s" % S(r))
r = rpc("hatch", ref=LN, pattern="tile")
check(not r["ok"], "open line cannot be hatched: %s" % S(r))

# dimensions + leader
r = rpc("dimension", kind="aligned", start="0,0", end="3m,4m")
check(r["ok"] and "5.00 m" in r["value"], "aligned dimension 5 m: %s" % S(r))
r = rpc("dimension", kind="horizontal", start="0,0", end="3m,4m")
check(r["ok"] and "3.00 m" in r["value"], "horizontal dimension 3 m: %s" % S(r))
r = rpc("dimension", kind="angular", center="0,0", start="2m,0", end="0,2m")
check(r["ok"] and "90.00" in r["value"], "angular 90 deg: %s" % S(r))
r = rpc("dimension", kind="diameter", ref=C)
check(r["ok"] and "400 mm" in r["value"], "diameter 400: %s" % S(r))
r = rpc("dimension", kind="radial", ref=C)
check(r["ok"] and "200 mm" in r["value"], "radius 200: %s" % S(r))
r = rpc("dimension", kind="radial", ref=LN)
check(not r["ok"] and "circular" in r["error"], "radial on a line refused: %s" % S(r))
r = rpc("dimension", kind="aligned", start="0,0")
check(not r["ok"], "aligned without end refused: %s" % S(r))
r = rpc("leader", target="1m,1m", at="3m,2m", text="Existing wall\\nto be removed")
check(r["ok"] and O(r["id"]).CustomText == ["Existing wall", "to be removed"], "leader with two lines: %s" % S(r))
r = rpc("leader", target="1m,1m", at="1m,1m", text="x")
check(not r["ok"], "leader onto itself refused: %s" % S(r))

# layers
r = rpc("layer", name="A-WALL", refs="W1,W2", color="red")
ly = O("A-WALL")
check(r["ok"] and {o.Label for o in ly.Group} == {"W1", "W2"} and tuple(ly.LayerColor)[:3] == (1.0, 0.0, 0.0),
      "layer made, walls assigned, colour stored: %s" % S(r))
r = rpc("layer", name="A-WALL", visible=False)
check(r["ok"] and not O("W1").Visibility, "hiding the layer hides its walls: %s" % S(r))
rpc("layer", name="A-WALL", visible=True)
r = rpc("layer", name="A-WALL", locked=True)
check(r["ok"] and "ReadOnly" in O("W1").getEditorMode("Placement"), "layer locked: %s" % S(r))
r = rpc("rotate", refs="W1", angle="10deg")
check(not r["ok"] and "locked" in r["error"], "locked layer blocks rotate: %s" % S(r))
rpc("layer", name="A-WALL", locked=False)
r = rpc("layer", name="A-WALL", color="sparkly")
check(not r["ok"] and "#rrggbb" in r.get("hint", ""), "bad colour refused: %s" % S(r))

# clone + block
r = rpc("clone", refs=BX, offset="0,3m", count=2)
check(r["ok"] and len(r["ids"]) == 2 and near(O(r["ids"][1]).Shape.BoundBox.YMin, 6000), "two clones 3 m apart: %s" % S(r))
O(BX).Length = 2000
d.recompute()
check(near(O(r["ids"][0]).Shape.BoundBox.XLength, 2000), "clone follows the original's edit")
r = rpc("clone", refs=BX, offset="0,0")
check(not r["ok"], "zero-offset clone refused: %s" % S(r))
rpc("box", corner="100m,0", length="600mm", width="400mm", height="800mm")
WC = d.Objects[-1].Label
r = rpc("block", action="save", name="Toilet", refs=WC, base="100m,0")
check(r["ok"] and "instance" in r["summary"], "block saved with an instance in place: %s" % S(r))
r = rpc("block", action="insert", name="Toilet", at="110m,5m", rotation="90", scale="2")
sh = Part.getShape(O(r["id"])) if r["ok"] else None
check(r["ok"] and near(sh.Volume, 8 * 600 * 400 * 800, 1) and near(sh.BoundBox.XLength, 800) and near(sh.BoundBox.XMax, 110000),
      "block inserted rotated 90 and scaled x2: %s" % S(r))
r = rpc("block", action="insert", name="Sink", at="0,0")
check(not r["ok"] and "Toilet" in r.get("hint", ""), "unknown block lists the saved ones: %s" % S(r))
r = rpc("block", action="save", name="Toilet", refs=BX)
check(not r["ok"], "duplicate block name refused: %s" % S(r))

# measure
n0 = len(d.Objects)
r = rpc("measure", points="0,0; 3m,4m")
check(r["ok"] and r["distance"] == "5.00 m", "distance between points: %s" % S(r))
r = rpc("measure", points="1m,0; 0,0; 0,1m")
check(r["ok"] and r["angle"].startswith("90.00"), "angle at the middle point: %s" % S(r))
r = rpc("measure", refs=H)
check(r["ok"] and r["area"] == "6.00 m2" and r["perimeter"] == "10.00 m", "rect area + perimeter: %s" % S(r))
r = rpc("measure", refs="%s,%s" % (BX, WC))
check(r["ok"] and "gap" in r, "gap between two objects: %s" % S(r))
check(len(d.Objects) == n0, "measure changed nothing")
r = rpc("measure")
check(not r["ok"], "measure with nothing refused: %s" % S(r))

# rename + group
rpc("box", corner="0,0", length="1m", width="1m", height="1m")
rpc("box", corner="0,0", length="1m", width="1m", height="1m")
b1, b2 = d.Objects[-2].Label, d.Objects[-1].Label
r = rpc("rename", refs="%s,%s" % (b1, b2), names="Sofa,Desk")
check(r["ok"] and O("Sofa") and O("Desk"), "two objects renamed: %s" % S(r))
r = rpc("rename", refs="Sofa,Desk", names="Desk,Sofa")
check(r["ok"], "names can swap: %s" % S(r))
r = rpc("rename", refs="Sofa", names="W1")
check(not r["ok"] and "already used" in r["error"], "taken name refused: %s" % S(r))
r = rpc("rename", refs="Sofa,Desk", names="Only one")
check(not r["ok"], "count mismatch refused: %s" % S(r))
r = rpc("group", name="Furniture", refs="Sofa,Desk")
check(r["ok"] and len(O("Furniture").Group) == 2, "folder made with two objects: %s" % S(r))
r = rpc("group", name="W1", refs="Sofa")
check(not r["ok"], "folder name taken by a wall refused: %s" % S(r))

# align / distribute
O("Sofa").Placement.Base = Vector(0, 60000, 0)
O("Desk").Placement.Base = Vector(3000, 61000, 0)
rpc("box", corner="0,0", length="1m", width="1m", height="1m")
ch = d.Objects[-1].Label
O(ch).Placement.Base = Vector(9000, 62500, 0)
d.recompute()
r = rpc("align", refs="Sofa,Desk,%s" % ch, side="bottom")
check(r["ok"] and all(near(O(x).Shape.BoundBox.YMin, 60000) for x in ("Sofa", "Desk", ch)), "aligned bottoms: %s" % S(r))
r = rpc("align", refs="Sofa,%s,Desk" % ch, distribute="x")
check(r["ok"] and near(O("Desk").Shape.BoundBox.XMin, 4500), "distributed with equal gaps: %s" % S(r))
r = rpc("align", refs="Sofa,Desk", side="up")
check(not r["ok"] and "left" in r.get("hint", ""), "unknown side lists choices: %s" % S(r))

# annotations
r = rpc("revision_cloud", ref=H)
check(r["ok"] and O(r["id"]).Shape.Wires[0].isClosed(), "revision cloud around the rect: %s" % S(r))
r = rpc("revision_cloud", points="0,0; 1m,0")
check(not r["ok"], "two-point cloud refused: %s" % S(r))
r = rpc("scale_bar", at="0,-5m", length="10m", divisions=5, title="1:100")
check(r["ok"] and "10.00 m" in r["summary"], "scale bar: %s" % S(r))
r = rpc("scale_bar", at="0,-5m", length="0")
check(not r["ok"], "zero-length scale bar refused: %s" % S(r))
r = rpc("axis_grid", x="3*6m", y="5m,5m", origin="0,0")
ax = [o for o in d.Objects if o.Label.startswith("Grid")]
check(r["ok"] and r["lines"] == 7 and any(list(a.Labels) == ["A", "B", "C"] for a in ax), "grid 1-4 x A-C: %s" % S(r))
gy = [a for a in ax if list(a.Labels) == ["A", "B", "C"]][0] if ax else None
check(gy is not None and near(gy.Shape.BoundBox.XMin, -1500) and near(gy.Shape.BoundBox.YMax, 10000),
      "lettered lines run along x and stack up y")
r = rpc("axis_grid", x="abc")
check(not r["ok"], "bad spacing refused: %s" % S(r))
r = rpc("north_arrow", at="20m,15m", angle="-15deg", size="2m")
check(r["ok"] and "east" in r["summary"], "north arrow turned 15 deg east: %s" % S(r))
r = rpc("north_arrow", at="20m,15m", size="-1m")
check(not r["ok"], "negative size refused: %s" % S(r))

# docs: every argument of every tool explained, with an example
from aibridge import registry, tooldocs
import inspect
for n, t in registry.TOOLS.items():
    if t["module"].endswith("draft2d"):
        doc = tooldocs.for_tool(n)
        miss = [a for a in t["args"] if a not in doc]
        check(not miss and "example" in doc, "docs for %s%s" % (n, (": missing %s" % miss) if miss else ""))
print("ALL OK" if not bad else "FAILS: %s" % bad)
_harness.finish(bad)
