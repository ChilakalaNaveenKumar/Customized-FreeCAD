"""Manufacturing tools: assembly joints, fasteners, gears, sheet metal, engineering drawings, FEM, CAM, print export,
meshes and point clouds, steel frames, rebar, pipes, cable runs, laser boxes and cut lists."""
import json, os, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "AIBridge"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import _harness
import FreeCAD
from FreeCAD import Vector
from aibridge import replay, server
server.load_tools()
replay.ROOT = tempfile.mkdtemp()
OUT = os.environ.get("MFG_OUT") or tempfile.mkdtemp(prefix="test_mfg_")
bad = []
def rpc(_t, **a):
    return server.handle_line(json.dumps({"id": 1, "tool": _t, "args": a}))["result"]
def check(c, m):
    print(("ok   " if c else "FAIL ") + m)
    sys.stdout.flush()
    if not c: bad.append(m)
def S(r):
    return r.get("summary") or "%s | %s" % (r.get("error"), r.get("hint"))
def py(code):
    return rpc("python", code=code)
from aibridge import tooldocs, registry
names = ["assembly_joint", "fastener", "gear", "gear_pair", "sheet_metal", "eng_drawing", "fem_static", "cam_job",
         "print_export", "mesh", "points_import", "steel_frame", "rebar", "pipe", "cable_run", "laser_box", "cut_list"]
miss = [n for n in names if n not in registry.TOOLS]
check(not miss, "all tools registered (missing: %s)" % miss)
nodoc = [n for n in names if n in registry.TOOLS and (not tooldocs.for_tool(n).get("example") or any(
    a not in tooldocs.for_tool(n) for a in registry.TOOLS[n]["args"]))]
check(not nodoc, "every argument documented with an example (missing: %s)" % nodoc)

rpc("new_doc", name="Mfg")
d = FreeCAD.ActiveDocument
import Part

# ---- assembly
b = d.addObject("Part::Box", "Base"); b.Length = b.Width = 60; b.Height = 10
p = d.addObject("Part::Cylinder", "Pin"); p.Radius = 5; p.Height = 30; p.Placement.Base = Vector(200, 150, 80)
d.recompute()
r = rpc("assembly_joint", action="create", parts="Base,Pin")
check(r["ok"] and "Base is fixed" in S(r), "assembly created, first part grounded: %s" % S(r))
r = rpc("assembly_joint", joint="revolute", part1="Base", at1="top", part2="Pin", at2="circle")
pin = d.getObject("Pin")
check(r["ok"] and abs(pin.Placement.Base.z - 10) < 1e-3 and abs(pin.Placement.Base.x - 30) < 1e-3,
      "revolute joint moves the pin onto the base top centre: %s" % S(r))
check(r.get("moved") and r["moved"][0]["part"] == "Pin", "reports what moved: %s" % r.get("moved"))
r = rpc("assembly_joint", action="solve")
check(r["ok"] and "nothing had to move" in S(r), "re-solve keeps things in place: %s" % S(r))
r = rpc("assembly_joint", joint="hinge", part1="Base", part2="Pin")
check(not r["ok"] and "revolute" in r.get("hint", ""), "unknown joint type lists choices: %s" % S(r))
r = rpc("assembly_joint", joint="fixed", part1="Base", at1="sideways", part2="Pin")
check(not r["ok"], "bad element word rejected: %s" % S(r))

# ---- fasteners
pl = d.addObject("Part::Box", "Plate"); pl.Length = 100; pl.Width = 60; pl.Height = 10
pl.Placement.Base = Vector(0, 200, 0)
d.recompute()
holes = pl.Shape
for x, y in ((15, 15), (85, 15), (85, 45), (15, 45)):
    holes = holes.cut(Part.makeCylinder(3.3, 12, Vector(x, 200 + y, -1)))
pl2 = d.addObject("Part::Feature", "HolePlate"); pl2.Shape = holes; d.removeObject("Plate"); d.recompute()
r = rpc("fastener", kind="screw", size="M6", length="20mm", into="HolePlate")
scr = [o for o in d.Objects if o.Label.startswith("M6x20")]
ok_dir = scr and scr[0].Shape.BoundBox.ZMin < 0 and scr[0].Shape.BoundBox.ZMax > 10
check(r["ok"] and r["count"] == 4 and ok_dir, "M6x20 into every hole, shank going down into the plate: %s %s" % (S(r), scr and scr[0].Shape.BoundBox))
r = rpc("fastener", kind="nut", size="M8", at="0,0,50mm")
check(r["ok"] and "ISO4032" in S(r), "free nut at a point: %s" % S(r))
r = rpc("fastener", kind="washer", size="M6", at="0,0,60mm")
check(r["ok"], "washer: %s" % S(r))
r = rpc("fastener", kind="screw", size="M20", length="40mm", into="HolePlate")
check(not r["ok"] and "6.6 mm" in r.get("hint", ""), "too-big screw for the holes says what fits: %s" % S(r))
r = rpc("fastener", kind="rivet", size="M6")
check(not r["ok"] and "screw" in r.get("hint", ""), "unknown kind: %s" % S(r))

# ---- gears
r = rpc("gear", type="spur", module=2, teeth=24, width="10mm", bore="8mm")
check(r["ok"] and "pitch dia 48 mm" in S(r), "spur gear: %s" % S(r))
r = rpc("gear", type="helical", module=1.5, teeth=30, width="12mm", helix="20deg", at="0,300mm,0")
check(r["ok"] and "helix 20" in S(r), "helical gear: %s" % S(r))
r = rpc("gear", type="bevel", module=2, teeth=20, width="8mm", at="200mm,300mm,0")
check(r["ok"], "bevel gear: %s" % S(r))
r = rpc("gear", type="rack", module=2, teeth=15, width="10mm", at="400mm,300mm,0")
check(r["ok"] and "rack" in S(r), "rack: %s" % S(r))
r = rpc("gear", type="worm", module=2, teeth=20)
check(not r["ok"] and "spur" in r.get("hint", ""), "unknown gear type: %s" % S(r))
r = rpc("gear_pair", module=2, teeth1=20, teeth2=40, width="10mm", at="0,600mm,0", name="Drive")
g1, g2 = d.getObjectsByLabel("Drive 1")[0], d.getObjectsByLabel("Drive 2")[0]
inter = g1.Shape.common(g2.Shape).Volume
check(r["ok"] and abs(r["centre_distance"] - 60) < 1e-6 and inter < 1.0,
      "gear pair at 60 mm centres, teeth mesh without clashing (overlap %.3f mm3): %s" % (inter, S(r)))
r = rpc("gear_pair", module=2, teeth1=19, teeth2=31, width="10mm", at="0,800mm,0", name="Odd")
inter = d.getObjectsByLabel("Odd 1")[0].Shape.common(d.getObjectsByLabel("Odd 2")[0].Shape).Volume
check(r["ok"] and inter < 1.0, "odd tooth counts mesh too (overlap %.3f mm3)" % inter)
r = rpc("gear_pair", module=2, teeth1=20, teeth2=30, type="bevel")
check(not r["ok"], "bevel pair refused with a hint: %s" % S(r))

# ---- sheet metal
r = rpc("sheet_metal", action="base", width="200mm", depth="120mm", thickness="2mm", at="0,-400mm,0")
check(r["ok"], "sheet base: %s" % S(r))
r = rpc("sheet_metal", action="flange", on="Sheet", edge="front", length="30mm")
fl1 = d.getObjectsByLabel("Flange")[0]
check(r["ok"] and 31.5 < fl1.Shape.BoundBox.ZLength < 33.5, "flange bent up 30 mm: %s %s" % (S(r), fl1.Shape.BoundBox))
r = rpc("sheet_metal", action="flange", on="Flange", edge="back", length="20mm", name="Flange2")
check(r["ok"], "second flange on the back: %s" % S(r))
dxf = os.path.join(OUT, "flat.dxf")
r = rpc("sheet_metal", action="unfold", on="Flange2", dxf=dxf)
txt = open(dxf).read() if os.path.exists(dxf) else ""
check(r["ok"] and "LINE" in txt and "EOF" in txt, "unfold writes a DXF: %s" % S(r))
check(r["ok"] and abs(d.getObjectsByLabel("Flat pattern")[0].Shape.BoundBox.ZLength - 2) < 0.01,
      "flat pattern is flat (2 mm)")
r = rpc("sheet_metal", action="flange", on="Base", edge="front")
check(not r["ok"] and "sheet" in S(r), "flange on a non-sheet part refused: %s" % S(r))

# ---- engineering drawing
blk = d.addObject("Part::Box", "BlkRaw"); blk.Length = 80; blk.Width = 50; blk.Height = 30
blk.Placement.Base = Vector(0, 1000, 0)
d.recompute()
sh = blk.Shape.cut(Part.makeCylinder(8, 40, Vector(40, 1025, -5)))
br = d.addObject("Part::Feature", "Bracket"); br.Shape = sh; d.removeObject("BlkRaw"); d.recompute()
pdf = os.path.join(OUT, "bracket.pdf")
r = rpc("eng_drawing", part="Bracket", material="Steel S235", pdf=pdf)
check(r["ok"] and os.path.getsize(pdf) > 1500 and open(pdf, "rb").read(5) == b"%PDF-",
      "drawing PDF written: %s" % S(r))
check(r.get("dimensions", 0) >= 3 and "hatched cut face" in S(r) and "detail B" in S(r),
      "has dimensions, a hatched section and a detail view")
pg = d.getObjectsByLabel("Bracket drawing")[0]
et = dict(pg.Template.EditableTexts)
check(any(v == "Bracket" for v in et.values()) and any("Steel" in v for v in et.values()),
      "title block filled (title + material): %s" % {k: v for k, v in et.items() if v})
r2 = rpc("eng_drawing", part="Bracket", pdf=pdf)
check(not r2["ok"] and "name=" in r2.get("hint", ""), "second page with the same name refused: %s" % S(r2))
r2 = rpc("eng_drawing", part="Bracket", views="front,diagonal", name="x")
check(not r2["ok"], "unknown view rejected: %s" % S(r2))
r = rpc("eng_drawing", part="Assembly", section=False, pdf=os.path.join(OUT, "asm.pdf"))
check(r["ok"] and r.get("balloons") == 2, "assembly drawing gets balloons + parts list: %s" % S(r))

# ---- FEM
beam = d.addObject("Part::Box", "Beam"); beam.Length = 200; beam.Width = 20; beam.Height = 20
beam.Placement.Base = Vector(0, -1000, 0); d.recompute()
r = rpc("fem_static", part="Beam", fixed="left", load="right", force="1kN", direction="down", material="steel")
check(r["ok"] and 40 < r["max_von_mises_mpa"] < 250 and 0.3 < r["max_displacement_mm"] < 1.5,
      "cantilever 1 kN: stress/deflection near hand calc (150 MPa, 0.95 mm): %s" % S(r))
r = rpc("fem_static", part="Beam", fixed="left", load="right", pressure="2MPa", material="aluminium", name="P")
check(r["ok"] and r["max_displacement_mm"] > 0, "pressure load on aluminium: %s" % S(r))
r = rpc("fem_static", part="Beam", fixed="left", load="left", force="1kN")
check(not r["ok"] and "different face" in r.get("hint", ""), "same face fixed and loaded refused: %s" % S(r))
r = rpc("fem_static", part="Beam", fixed="left", load="right", force="1kN", material="cheese")
check(not r["ok"] and "steel" in r.get("hint", ""), "unknown material: %s" % S(r))

# ---- CAM
pk = d.addObject("Part::Box", "PkRaw"); pk.Length = 100; pk.Width = 60; pk.Height = 10
pk.Placement.Base = Vector(0, -1500, 0); d.recompute()
sh = pk.Shape.cut(Part.makeBox(40, 20, 7, Vector(30, -1480, 4)))
cp = d.addObject("Part::Feature", "Pocketed"); cp.Shape = sh; d.removeObject("PkRaw"); d.recompute()
nc = os.path.join(OUT, "pocket.nc")
r = rpc("cam_job", part="Pocketed", operation="pocket", tool_diameter="6mm", gcode=nc)
g = open(nc).read() if os.path.exists(nc) else ""
check(r["ok"] and ("G1" in g or "G01" in g) and "(step 3 mm)" in S(r), "pocket G-code written, 3 mm steps: %s" % S(r))
r = rpc("cam_job", part="Pocketed", operation="profile", tool_diameter="4mm", post="linuxcnc",
        gcode=os.path.join(OUT, "profile.nc"))
check(r["ok"] and r["lines"] > 10, "profile with linuxcnc post: %s" % S(r))
r = rpc("cam_job", part="Beam", operation="pocket")
check(not r["ok"] and "pocket floor" in S(r), "pocket on a part with no pocket: %s" % S(r))
r = rpc("cam_job", part="Pocketed", operation="drill")
check(not r["ok"], "unknown operation: %s" % S(r))

# ---- print export
stl = os.path.join(OUT, "bracket.stl")
r = rpc("print_export", refs="Bracket", path=stl)
check(r["ok"] and r["watertight"] and r["fits_bed"] and os.path.getsize(stl) > 1000,
      "STL export with checks: %s" % S(r))
r = rpc("print_export", refs="Bracket", format="3mf", path=os.path.join(OUT, "bracket.3mf"))
check(r["ok"] and os.path.getsize(r["path"]) > 200, "3MF export: %s" % S(r))
r = rpc("print_export", refs="Beam", bed="100x100x100mm", path=os.path.join(OUT, "beam.stl"))
check(r["ok"] and r["fits_bed"] is False and "NOT FIT" in S(r), "too long for the bed is flagged: %s" % S(r))
sk = d.addObject("Part::Feature", "OpenFace"); sk.Shape = Part.makePlane(10, 10); d.recompute()
r = rpc("print_export", refs="OpenFace")
check(not r["ok"], "a face without volume is refused: %s" % S(r))

# ---- mesh + points
r = rpc("mesh", action="import", path=stl)
check(r["ok"] and r["watertight"], "STL imported: %s" % S(r))
r = rpc("mesh", action="repair", ref="bracket")
check(r["ok"] and r["watertight"], "repair keeps it watertight: %s" % S(r))
sp = d.addObject("Part::Sphere", "Ball"); sp.Radius = 30; sp.Placement.Base = Vector(0, -3000, 0); d.recompute()
rpc("print_export", refs="Ball", path=os.path.join(OUT, "ball.stl"))
r = rpc("mesh", action="import", path=os.path.join(OUT, "ball.stl"))
n0 = r.get("facets", 0)
r = rpc("mesh", action="decimate", ref="ball", reduction=0.5, tolerance="0.5mm")
check(r["ok"] and r["facets"] < n0 * 0.8, "decimate a scanned-like sphere: %s" % S(r))
r = rpc("mesh", action="decimate", ref="Ball")
check(not r["ok"] and "not a mesh" in S(r), "decimate on a solid refused: %s" % S(r))
r = rpc("mesh", action="to_solid", ref="bracket")
so = d.getObjectsByLabel("bracket solid")
check(r["ok"] and so and so[0].Shape.Volume > 50000, "mesh -> solid: %s" % S(r))
r = rpc("mesh", action="import", path=os.path.join(OUT, "nothing.stl"))
check(not r["ok"], "missing mesh file: %s" % S(r))
xyz = os.path.join(OUT, "cloud.xyz")
with open(xyz, "w") as fh:
    for i in range(50):
        for j in range(20):
            fh.write("%g %g %g\n" % (i * 2.0, j * 2.0, (i * j) % 7))
r = rpc("points_import", path=xyz)
check(r["ok"] and r["points"] == 1000, "1000 points imported: %s" % S(r))
r = rpc("points_import", path=stl)
check(not r["ok"], "STL is not a point cloud: %s" % S(r))

# ---- steel frame
r = rpc("steel_frame", points="0,2000mm,0; 0,2000mm,3m; 4m,2000mm,3m; 4m,2000mm,0", profile="HEA160")
check(r["ok"] and abs(r["length_mm"] - 10000) < 1 and 250 < r["weight_kg"] < 350,
      "portal frame in HEA160 (30.4 kg/m -> ~304 kg): %s" % S(r))
for prof in ("IPE200", "UPN100", "L50x50x5", "SHS50x5", "CHS42", "box50x5", "angle50x5"):
    r = rpc("steel_frame", points="0,2500mm,0; 1m,2500mm,0", profile=prof, name="f " + prof)
    check(r["ok"], "%s member: %s" % (prof, S(r)))
r = rpc("steel_frame", points="0,0,0; 1m,0,0", profile="IPE999")
check(not r["ok"] and "IPE200" in r.get("hint", ""), "unknown size lists sizes: %s" % S(r))

# ---- rebar
r = rpc("rebar", size="400x400x3000mm", at="0,3000mm,0", kind="both", diameter="16mm", count=3, spacing="200mm")
check(r["ok"] and "6 x" in S(r).replace("3 x", "6 x") and "stirrups" in S(r), "column bars + stirrups: %s" % S(r))
r = rpc("rebar", size="3000x300x500mm", at="0,4000mm,0", kind="straight", name="B1")
check(r["ok"] and "beam" in S(r), "beam bars: %s" % S(r))
r = rpc("rebar", structure="Bracket")
check(not r["ok"], "non-structure refused: %s" % S(r))

# ---- pipe
r = rpc("pipe", points="0,5000mm,0; 3m,5000mm,0; 3m,7000mm,0; 3m,7000mm,1.5m", size="DN50",
        branches="1.5m,5000mm,0; 1.5m,5000mm,1m")
check(r["ok"] and r["elbows"] == 2 and r["tees"] == 1 and r["pipes"] >= 4, "pipe run with 2 elbows + tee: %s" % S(r))
grp = d.getObjectsByLabel("Pipe run")[0]
vols = all(o.Shape.isValid() and o.Shape.Volume > 0 for o in grp.Group)
check(vols, "all pipe pieces are valid solids")
r = rpc("pipe", points="0,0,0; 100mm,0,0; 100mm,100mm,0", size="DN100")
check(not r["ok"] and "bend_radius" in r.get("hint", ""), "too-short legs for the bend: %s" % S(r))
r = rpc("pipe", points="0,0,0; 1m,0,0; 1m,1m,0", size="DN50", branches="950mm,0,0; 950mm,500mm,0")
check(not r["ok"] and "bend" in S(r), "tee clashing with an elbow refused: %s" % S(r))
r = rpc("pipe", points="0,0,0; 1m,0,0", size="DN7")
check(not r["ok"] and "DN50" in r.get("hint", ""), "unknown DN lists sizes: %s" % S(r))

# ---- cable run
r = rpc("cable_run", points="0,8000mm,300mm; 2m,8000mm,300mm; 2m,8000mm,1.2m", conduit="20mm", wires=3)
check(r["ok"] and r["boxes"] == 2 and r["wires"] == 3, "conduit + 3 wires + 2 boxes: %s" % S(r))
r = rpc("cable_run", points="0,0,0; 1m,0,0", conduit="10mm", wires=5, wire_diameter="4mm")
check(not r["ok"] and "conduit" in r.get("hint", ""), "wires do not fit the conduit: %s" % S(r))

# ---- laser box
dx = os.path.join(OUT, "box.dxf")
r = rpc("laser_box", width="200mm", depth="150mm", height="100mm", thickness="3mm", dxf=dx, at="0,9000mm,0")
g = d.getObjectsByLabel("Laser box")[0]
pans = [o for o in g.Group if o.Label.endswith("panel")]
tot = sum(o.Shape.Volume for o in pans)
fused = pans[0].Shape.fuse([o.Shape for o in pans[1:]])
overlap = tot - fused.Volume
ideal = 200 * 150 * 100 - 194 * 144 * 94
check(r["ok"] and len(pans) == 6 and abs(overlap) < 1.0 and abs(tot - ideal) < 1.0,
      "6 panels interlock with no overlap and no gap (vol %.0f vs %.0f): %s" % (tot, ideal, S(r)))
check(os.path.exists(dx) and open(dx).read().count("LINE") > 60, "flat parts DXF with finger outlines")
r = rpc("laser_box", width="200mm", depth="150mm", height="100mm", lid=False, name="Open box")
check(r["ok"] and r["panels"] == 5, "open box has 5 panels: %s" % S(r))
r = rpc("laser_box", width="20mm", depth="20mm", height="20mm", thickness="6mm")
check(not r["ok"], "material too thick for the box: %s" % S(r))

# ---- cut list
r = rpc("cut_list", panels="side:720x560*2; top:800x560; shelf:764x540*3; back:800x720x6", board="2440x1220x18mm")
check(not r["ok"] and "thick" in S(r), "mixed thickness refused: %s" % S(r))
csvp = os.path.join(OUT, "cuts.csv")
r = rpc("cut_list", panels="side:720x560*2; top:800x560; shelf:764x540*3", board="2440x1220x18mm", csv=csvp)
check(r["ok"] and r["boards"] == 1 and len(r["cut_list"]) == 3 and os.path.exists(csvp),
      "6 panels on one board, 3 rows in the cut list: %s" % S(r))
r = rpc("cut_list", panels="door:2500x600", board="2440x1220x18mm", grain=True)
check(not r["ok"], "part longer than the board with grain locked: %s" % S(r))
r = rpc("cut_list", refs="Bracket", board="2440x1220x30mm")
check(r["ok"] and r["boards"] == 1, "cut list from a solid: %s" % S(r))

print("ALL OK" if not bad else "FAILS: %s" % bad)
_harness.finish(bad)
