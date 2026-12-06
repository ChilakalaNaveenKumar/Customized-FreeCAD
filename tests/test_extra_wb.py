"""Extra workbench tools: Curved Shapes, Curves, Defeaturing, Gridfinity, Lattice2, aligning, Reverse Engineering,
ThreadProfile, OpenSCAD, Robot, Woodworking."""
import json, math, os, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "AIBridge"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import _harness
import FreeCAD
import Part
from FreeCAD import Vector
from aibridge import replay, server
server.load_tools()
replay.ROOT = tempfile.mkdtemp()
bad = []
ONLY = set(os.environ["XWB_ONLY"].split(",")) if os.environ.get("XWB_ONLY") else None  # e.g. XWB_ONLY=thread,gridfinity


def rpc(_t, **a):
    return server.handle_line(json.dumps({"id": 1, "tool": _t, "args": a}))["result"]


def check(c, m):
    print(("ok   " if c else "FAIL ") + m)
    if not c:
        bad.append(m)


def S(r):
    return r.get("summary") or "%s | %s" % (r.get("error"), r.get("hint"))


def shp(label):
    return FreeCAD.ActiveDocument.getObjectsByLabel(label)[0].Shape


def feat(label, shape):
    o = FreeCAD.ActiveDocument.addObject("Part::Feature", label.replace(" ", "_"))
    o.Shape = shape
    o.Label = label
    FreeCAD.ActiveDocument.recompute()
    return o


SEEN = set()


def section(name):
    SEEN.add(name)
    if ONLY is None or name in ONLY:
        return True
    _harness.skip("section " + name)
    return False


from aibridge.tools import extra_wb
for t in [n for n in extra_wb.DOCS]:
    check("example" in extra_wb.DOCS[t], "DOCS example for %s" % t)
from aibridge import registry
import inspect
for n, t in registry.TOOLS.items():
    if t["module"].endswith("extra_wb"):
        miss = [a for a in t["args"] if a not in extra_wb.DOCS.get(n, {})]
        check(n in extra_wb.DOCS and not miss, "DOCS covers every arg of %s %s" % (n, miss or ""))

rpc("new_doc", name="ExtraWB")
d = FreeCAD.ActiveDocument

if section("curved"):
    feat("Rib", Part.makeCircle(50, Vector(0, 0, 0), Vector(1, 0, 0)))
    feat("Top hull", Part.Edge(Part.BSplineCurve([Vector(0, 0, 50), Vector(300, 0, 90), Vector(600, 0, 20)])))
    feat("Bottom hull", Part.Edge(Part.BSplineCurve([Vector(0, 0, -50), Vector(300, 0, -90), Vector(600, 0, -20)])))
    r = rpc("curved_array", profile="Rib", hull="Top hull,Bottom hull", axis="x", items=6)
    check(r["ok"] and shp(r["id"]).BoundBox.XLength > 500, "curved_array spans the hull: %s" % S(r))
    r = rpc("curved_array", profile="Rib", hull="", items=6)
    check(not r["ok"] and "hull" in r.get("hint", ""), "curved_array needs hull curves: %s" % S(r))
    feat("Section A", Part.makeCircle(40, Vector(0, 0, 0), Vector(0, 0, 1)))
    feat("Section B", Part.makeCircle(80, Vector(0, 0, 200), Vector(0, 0, 1)))
    r = rpc("curved_segment", profile1="Section A", profile2="Section B", items=3, solid=True)
    check(r["ok"] and shp(r["id"]).Solids and 200 <= shp(r["id"]).BoundBox.ZLength < 201,
          "curved_segment lofts a solid from A to B: %s" % S(r))
    r = rpc("curved_segment", profile1="Section A", profile2="Section A")
    check(not r["ok"], "curved_segment refuses one profile twice: %s" % S(r))
    r = rpc("interpolate_profile", profile1="Section A", profile2="Section B")
    bb = shp(r["id"]).BoundBox if r["ok"] else None
    check(r["ok"] and abs(bb.Center.z - 100) < 1 and 110 < bb.XLength < 130, "middle profile at z=100, d~120: %s" % S(r))
    r = rpc("interpolate_profile", profile1="Nope", profile2="Section B")
    check(not r["ok"], "interpolate_profile unknown label: %s" % S(r))

if section("curves"):
    feat("Arc1", Part.Edge(Part.LineSegment(Vector(0, 0, 0), Vector(100, 0, 0))))
    feat("Arc2", Part.Edge(Part.LineSegment(Vector(200, 50, 0), Vector(300, 50, 0))))
    r = rpc("blend_curve", curve1="Arc1", curve2="Arc2", end1="end", end2="start", continuity="G2")
    e = shp(r["id"]).Edges[0] if r["ok"] else None
    check(r["ok"] and (e.valueAt(e.FirstParameter) - Vector(100, 0, 0)).Length < 1e-3 and
          (e.valueAt(e.LastParameter) - Vector(200, 50, 0)).Length < 1e-3, "blend curve joins the ends: %s" % S(r))
    if e:
        t1, t2 = e.tangentAt(e.FirstParameter), e.tangentAt(e.LastParameter)
        check(abs(t1.normalize().dot(Vector(1, 0, 0)) - 1) < 1e-3 and abs(t2.normalize().dot(Vector(1, 0, 0)) - 1) < 1e-3,
              "blend curve is tangent at both ends")
    r = rpc("blend_curve", curve1="Arc1", curve2="Arc2", continuity="G7")
    check(not r["ok"] and "G1" in r.get("hint", ""), "blend_curve bad continuity: %s" % S(r))

    feat("Rail L", Part.Edge(Part.LineSegment(Vector(0, 0, 0), Vector(0, 400, 0))))
    feat("Rail R", Part.Edge(Part.BSplineCurve([Vector(200, 0, 0), Vector(300, 200, 0), Vector(200, 400, 0)])))
    feat("Prof", Part.Edge(Part.Arc(Vector(0, 0, 0), Vector(100, 0, 60), Vector(200, 0, 0))))
    r = rpc("sweep_rails", rails="Rail L,Rail R", profiles="Prof")
    check(r["ok"] and shp(r["id"]).Faces and shp(r["id"]).BoundBox.YLength > 399, "two-rail sweep: %s" % S(r))
    r = rpc("sweep_rails", rails="Rail L", profiles="Prof")
    check(not r["ok"] and "2 rails" in r["error"], "sweep_rails needs 2 rails: %s" % S(r))

    for i, y in enumerate((0, 100, 200)):
        feat("GP%d" % i, Part.Edge(Part.BSplineCurve([Vector(0, y, 0), Vector(100, y, 30 + 10 * i), Vector(200, y, 0)])))
    for i, x in enumerate((0, 200)):
        feat("GG%d" % i, Part.Edge(Part.BSplineCurve([Vector(x, 0, 0), Vector(x, 100, 0), Vector(x, 200, 0)])))
    r = rpc("gordon_surface", profiles="GP0,GP1,GP2", guides="GG0,GG1")
    check(r["ok"] and shp(r["id"]).Faces and shp(r["id"]).BoundBox.ZLength > 20, "gordon surface: %s" % S(r))
    r = rpc("gordon_surface", profiles="GP0", guides="GG0,GG1")
    check(not r["ok"], "gordon needs 2 profiles: %s" % S(r))

    feat("Path", Part.Wire([Part.Edge(Part.LineSegment(Vector(0, 0, 0), Vector(0, 0, 300))),
                            Part.Edge(Part.Arc(Vector(0, 0, 300), Vector(29.289, 0, 370.711), Vector(100, 0, 400)))]))
    feat("Ring", Part.Wire(Part.makeCircle(20, Vector(0, 0, 0), Vector(0, 0, 1))))
    r = rpc("pipe_shell", path="Path", profiles="Ring", mode="frenet", transition="round")
    check(r["ok"] and shp(r["id"]).Solids and shp(r["id"]).Volume > 0, "pipe shell solid: %s" % S(r))
    r = rpc("pipe_shell", path="Path", profiles="Ring", mode="sideways")
    check(not r["ok"] and "frenet" in r.get("hint", ""), "pipe_shell bad mode: %s" % S(r))

    r = rpc("discretize", curve="Rail L", count=5)
    check(r["ok"] and r["count"] == 5 and len(shp(r["id"]).Vertexes) == 5, "discretize count: %s" % S(r))
    r = rpc("discretize", curve="Rail L", spacing="100mm")
    check(r["ok"] and r["count"] == 5, "discretize spacing 100mm on 400mm: %s" % S(r))
    r = rpc("discretize", curve="Rail L", count=5, spacing="1m")
    check(not r["ok"] and "exactly one" in r["error"], "discretize one mode only: %s" % S(r))

    r = rpc("iso_curves", face="Gordon surface:Face1", u=4, v=3)
    check(r["ok"] and len(shp(r["id"]).Edges) == 7, "iso curves 4+3: %s" % S(r))
    r = rpc("iso_curves", face="Gordon surface:Face1", u=0, v=0)
    check(not r["ok"], "iso_curves zero: %s" % S(r))

    feat("Pa", Part.makePlane(100, 100))
    feat("Pb", Part.makePlane(100, 100, Vector(0, 150, 50)))
    ea = [i + 1 for i, e in enumerate(shp("Pa").Edges) if abs(e.BoundBox.YMin - 100) < 1e-6 and e.BoundBox.YLength < 1e-6][0]
    eb = [i + 1 for i, e in enumerate(shp("Pb").Edges) if abs(e.BoundBox.YMin - 150) < 1e-6 and e.BoundBox.YLength < 1e-6][0]
    r = rpc("blend_surface", edge1="Pa:Edge%d" % ea, face1="Pa:Face1", edge2="Pb:Edge%d" % eb, face2="Pb:Face1",
            continuity="G2")
    check(r["ok"] and shp(r["id"]).Faces and shp(r["id"]).BoundBox.YLength > 49, "G2 blend surface: %s" % S(r))
    r = rpc("blend_surface", edge1="Pa:Edge%d" % ea, face1="Pb:Face1", edge2="Pb:Edge%d" % eb, face2="Pb:Face1")
    check(not r["ok"] and "face" in r.get("hint", ""), "blend_surface edge off its face: %s" % S(r))

if section("defeature"):
    blk = Part.makeBox(100, 60, 20)
    blk = blk.makeFillet(4, [e for e in blk.Edges if abs(e.BoundBox.ZLength - 20) < 1e-6])
    blk = blk.cut(Part.makeCylinder(4, 20, Vector(30, 30, 0))).cut(Part.makeCylinder(6, 20, Vector(70, 30, 0)))
    feat("Bracket", blk)
    r = rpc("defeature", target="Bracket", holes="10mm")
    check(r["ok"] and r["faces_after"] == r["faces_before"] - 1, "remove holes up to 10mm (one of two): %s" % S(r))
    r = rpc("defeature", target="Bracket", holes="20mm", fillets="5mm", name="Bracket clean")
    check(r["ok"] and r["faces_after"] == 6 and abs(shp("Bracket clean").Volume - 100 * 60 * 20) < 1,
          "holes + fillets gone -> plain box: %s" % S(r))
    r = rpc("defeature", target="Bracket", holes="1mm")
    check(not r["ok"] and "nothing matched" in r["error"], "defeature nothing matches: %s" % S(r))
    r = rpc("defeature", target="Bracket")
    check(not r["ok"], "defeature needs a choice: %s" % S(r))

if section("gridfinity"):
    r = rpc("gridfinity_bin", x=2, y=1, height=3, x_dividers=1, label_shelf=True)
    bb = shp(r["id"]).BoundBox if r["ok"] else None
    check(r["ok"] and 83 < bb.XLength < 84 and 41 < bb.YLength < 42, "2x1 bin is ~83.5 x 41.5 mm: %s" % S(r))
    r = rpc("gridfinity_bin", x=1, y=1, style="blank", x_dividers=2)
    check(not r["ok"] and "storage" in r.get("hint", ""), "blank bin has no dividers: %s" % S(r))
    r = rpc("gridfinity_baseplate", x=3, y=2, style="magnet")
    bb = shp(r["id"]).BoundBox if r["ok"] else None
    check(r["ok"] and abs(bb.XLength - 126) < 1 and abs(bb.YLength - 84) < 1, "3x2 baseplate 126 x 84: %s" % S(r))
    r = rpc("gridfinity_baseplate", x=0, y=2)
    check(not r["ok"], "baseplate x=0 refused: %s" % S(r))

if section("lattice"):
    feat("Post", Part.makeBox(20, 20, 100))
    r = rpc("lattice_array", object="Post", kind="linear", count=5, spacing="200mm", direction="x")
    bb = shp(r["id"]).BoundBox if r["ok"] else None
    check(r["ok"] and r["count"] == 5 and abs(bb.XLength - 820) < 1e-6, "linear 5 x 200mm -> 820 mm: %s" % S(r))
    feat("Blade", Part.makeBox(100, 10, 10, Vector(50, -5, 0)))
    r = rpc("lattice_array", object="Blade", kind="polar", count=4, center="0,0,0")
    bb = shp(r["id"]).BoundBox if r["ok"] else None
    check(r["ok"] and r["count"] == 4 and abs(bb.XLength - 300) < 1e-3 and abs(bb.YLength - 300) < 1e-3,
          "polar 4 around origin -> 300 x 300: %s" % S(r))
    feat("Lamp", Part.makeSphere(10))
    feat("Curve path", Part.Edge(Part.Arc(Vector(0, 0, 0), Vector(500, 300, 0), Vector(1000, 0, 0))))
    r = rpc("lattice_array", object="Lamp", kind="path", path="Curve path", count=6, reference="origin")
    ch = shp(r["id"]).childShapes() if r["ok"] else []
    check(r["ok"] and len(ch) == 6 and abs(ch[-1].BoundBox.Center.x - 1000) < 1e-3, "path array ends at path end: %s" % S(r))
    sh = d.addObject("Spreadsheet::Sheet", "Positions")
    for i, (x, y) in enumerate(((0, 0), (300, 0), (300, 400))):
        sh.set("A%d" % (i + 2), str(x)); sh.set("B%d" % (i + 2), str(y)); sh.set("C%d" % (i + 2), "0")
    d.recompute()
    r = rpc("lattice_array", object="Lamp", kind="table", sheet="Positions", reference="origin")
    ch = shp(r["id"]).childShapes() if r["ok"] else []
    check(r["ok"] and len(ch) == 3 and abs(ch[2].BoundBox.Center.y - 400) < 1e-3, "table array from sheet rows: %s" % S(r))
    r = rpc("lattice_array", object="Lamp", kind="table", sheet="Positions", start_cell="F9")
    check(not r["ok"] and "no rows" in r["error"] and d.getObject("Positions"),
          "failing call after a sheet exists, FreeCAD survives: %s" % S(r))
    r = rpc("lattice_array", object="Lamp", kind="spiral")
    check(not r["ok"] and "linear" in r.get("hint", ""), "lattice bad kind: %s" % S(r))

if section("align"):
    feat("Base block", Part.makeBox(200, 200, 50))
    feat("Cap", Part.makeBox(50, 50, 20, Vector(500, 300, 200)))
    top = [i + 1 for i, f in enumerate(shp("Base block").Faces) if abs(f.CenterOfMass.z - 50) < 1e-6][0]
    bot = [i + 1 for i, f in enumerate(shp("Cap").Faces) if abs(f.CenterOfMass.z - 200) < 1e-6][0]
    r = rpc("align_face", face="Cap:Face%d" % bot, target="Base block:Face%d" % top)
    bb = shp("Cap").BoundBox
    check(r["ok"] and abs(bb.ZMin - 50) < 1e-6 and abs(bb.Center.x - 100) < 1e-6 and abs(r["gap"]) < 1e-6,
          "cap sits centred on the block top: %s" % S(r))
    side = [i + 1 for i, f in enumerate(shp("Cap").Faces) if abs(f.CenterOfMass.x - bb.XMin) < 1e-6][0]
    r = rpc("align_face", face="Cap:Face%d" % side, target="Base block:Face%d" % top, offset="10mm")
    bb = shp("Cap").BoundBox
    check(r["ok"] and abs(bb.ZMin - 60) < 1e-6 and abs(bb.ZLength - 50) < 1e-6, "turned side face down, 10mm gap: %s" % S(r))
    r = rpc("align_face", face="Cap:Face1", target="Cap:Face2")
    check(not r["ok"] and "same object" in r["error"], "align_face same object: %s" % S(r))
    feat("Other", Part.makeBox(50, 50, 50, Vector(400, 0, 0)))
    r = rpc("place_by_measure", object="Other", target="Base block", distance="75mm")
    check(r["ok"] and abs(shp("Other").BoundBox.XMin - 275) < 1e-6 and abs(r["distance"] - 75) < 1e-6,
          "place 75mm from the block: %s" % S(r))
    r = rpc("place_by_measure", object="Other", target="Base block", distance="30mm", along="z")
    check(r["ok"] and abs(shp("Other").BoundBox.ZMin - 80) < 1e-6, "30mm above along z: %s" % S(r))
    r = rpc("place_by_measure", object="Other", target="Base block", distance="-5mm")
    check(not r["ok"], "negative distance refused: %s" % S(r))

if section("fit"):
    import math, random
    random.seed(1)
    pts = ";".join("%g,%g,%g" % (x, y, 5 + 0.01 * random.random()) for x in range(0, 100, 20) for y in range(0, 60, 20))
    r = rpc("fit_surface", points=pts, kind="plane")
    check(r["ok"] and abs(abs(r["normal"][2]) - 1) < 1e-3 and r["rms"] < 0.01, "plane fit z=5: %s" % S(r))
    sp = [Vector(10 + 40 * math.sin(a) * math.cos(b), 20 + 40 * math.sin(a) * math.sin(b), 30 + 40 * math.cos(a))
          for a in (0.3, 0.9, 1.5, 2.2) for b in (0, 1.3, 2.6, 4.0, 5.2)]
    feat("Sphere scan", Part.Compound([Part.Vertex(p) for p in sp]))
    r = rpc("fit_surface", points="Sphere scan", kind="sphere")
    check(r["ok"] and abs(r["radius"] - 40) < 1e-6 and abs(r["center"][2] - 30) < 1e-6, "sphere fit r=40: %s" % S(r))
    cp = [Vector(25 * math.cos(t), 25 * math.sin(t), z) for t in (0, 1, 2, 3, 4, 5) for z in (0, 40, 80)]
    feat("Cyl scan", Part.Compound([Part.Vertex(p) for p in cp]))
    r = rpc("fit_surface", points="Cyl scan", kind="cylinder")
    check(r["ok"] and abs(r["radius"] - 25) < 0.01 and abs(abs(r["axis"][2]) - 1) < 1e-3 and
          abs(shp(r["id"]).BoundBox.ZLength - 80) < 0.1, "cylinder fit r=25 along z: %s" % S(r))
    bp = [Vector(x * 10, y * 10, 0.002 * (x * 10) ** 2) for x in range(10) for y in range(10)]
    feat("Sheet scan", Part.Compound([Part.Vertex(p) for p in bp]))
    r = rpc("fit_surface", points="Sheet scan", kind="bspline")
    check(r["ok"] and r["max_dev"] < 1.0, "bspline fit to curved sheet: %s" % S(r))
    r = rpc("fit_surface", points="0,0,0; 1,0,0", kind="sphere")
    check(not r["ok"] and "too few" in r["error"], "too few points: %s" % S(r))

if section("thread"):
    r = rpc("thread", size="M6", length="6mm")
    check(r["ok"] and abs(r["pitch"] - 1) < 1e-9 and shp(r["id"]).Solids and abs(shp(r["id"]).BoundBox.ZLength - 6) < 0.01,
          "M6 rod, pitch 1: %s" % S(r))
    o = d.addObject("Part::Cylinder", "Shank"); o.Label = "Bolt shank"; o.Radius = 4; o.Height = 20; d.recompute()
    cf = [i + 1 for i, f in enumerate(o.Shape.Faces) if isinstance(f.Surface, Part.Cylinder)][0]
    r = rpc("thread", size="M8", on="Bolt shank:Face%d" % cf, length="8mm")
    check(r["ok"] and r["kind"] == "external" and shp(r["id"]).Solids and abs(shp(r["id"]).BoundBox.ZLength - 20) < 0.01,
          "M8 external thread on an 8mm shank: %s" % S(r))
    nut = Part.makeCylinder(8, 6).cut(Part.makeCylinder(2.46, 6))
    feat("Nut blank", nut)
    hf = [i + 1 for i, f in enumerate(nut.Faces) if isinstance(f.Surface, Part.Cylinder) and f.Surface.Radius < 3][0]
    r = rpc("thread", size="M6", on="Nut blank:Face%d" % hf)
    check(r["ok"] and r["kind"] == "internal" and shp(r["id"]).Volume < nut.Volume, "M6 internal thread in a hole: %s" % S(r))
    r = rpc("thread", size="1/4-20 UNC", length="5mm")
    check(r["ok"] and abs(r["pitch"] - 25.4 / 20) < 1e-6, "UNC 1/4-20 rod: %s" % S(r))
    r = rpc("thread", size="M20", on="Bolt shank:Face%d" % cf)
    check(not r["ok"] and "needs" in r["error"], "M20 on an 8mm shank refused: %s" % S(r))
    r = rpc("thread", size="Q9", length="5mm")
    check(not r["ok"] and "M6" in r.get("hint", ""), "bad size: %s" % S(r))

if section("scad"):
    r = rpc("openscad_run", code="cube(10);")
    if not r["ok"] and "not installed" in r["error"]:
        _harness.skip("openscad_run (OpenSCAD is not installed): %s" % S(r))
    else:
        check(r["ok"], "openscad_run runs or says the program is missing: %s" % S(r))
    r = rpc("openscad_run")
    check(not r["ok"] and "code=" in r["error"], "openscad_run needs code or file: %s" % S(r))
    feat("Ball A", Part.makeSphere(10))
    feat("Ball B", Part.makeSphere(10, Vector(50, 0, 0)))
    r = rpc("scad_hull", objects="Ball A,Ball B")
    s_ = shp(r["id"]) if r["ok"] else None
    capsule = math.pi * 100 * 50 + 4 / 3.0 * math.pi * 1000
    check(r["ok"] and s_.isValid() and abs(s_.BoundBox.XLength - 70) < 0.5 and abs(abs(s_.Volume) - capsule) / capsule < 0.03,
          "hull of two balls is a capsule: %s" % S(r))
    r = rpc("scad_hull", objects="")
    check(not r["ok"], "hull needs objects: %s" % S(r))
    feat("Cube", Part.makeBox(10, 10, 10))
    r = rpc("scad_minkowski", object="Cube", radius="2mm")
    check(r["ok"] and abs(shp(r["id"]).BoundBox.XLength - 14) < 1e-3, "minkowski cube+sphere r2 -> 14: %s" % S(r))
    feat("Square", Part.Face(Part.makePolygon([Vector(0, 0, 0), Vector(10, 0, 0), Vector(10, 10, 0), Vector(0, 10, 0), Vector(0, 0, 0)])))
    r = rpc("scad_minkowski", object="Square", radius="1mm")
    check(r["ok"] and abs(shp(r["id"]).BoundBox.XLength - 12) < 1e-3, "2D minkowski with circle: %s" % S(r))
    r = rpc("scad_minkowski", object="Cube", radius="0")
    check(not r["ok"], "radius 0 refused: %s" % S(r))

if section("robot"):
    r = rpc("robot_arm", at="0,0,0")
    check(r["ok"] and d.getObjectsByLabel(r["model"]) and r["tcp"][2] > 0, "robot arm with model: %s" % S(r))
    rob = d.getObjectsByLabel(r["id"])[0] if r["ok"] else None
    if rob:
        from aibridge.tools import extra_wb as X
        tip = X._joints(X.KUKA_KR500, [rob.Axis1, rob.Axis2, rob.Axis3, rob.Axis4, rob.Axis5, rob.Axis6])[-1]
        check((tip - rob.Tcp.Base).Length < 1e-3, "model tip matches the robot TCP: %s vs %s" % (tip, rob.Tcp.Base))
    r = rpc("robot_arm", axes="0,0,0")
    check(not r["ok"] and "6 angles" in r["error"], "robot needs 6 axes: %s" % S(r))
    r = rpc("robot_arm", axes="0,90,0,0,0,0")
    check(not r["ok"] and "range" in r["error"], "axis out of range: %s" % S(r))
    t = rob.Tcp.Base if rob else Vector()
    pts = "; ".join("%.3f,%.3f,%.3f" % (t.x - 200, t.y + dy, t.z - 300) for dy in (-200, 0, 200))
    r = rpc("robot_trajectory", robot="Robot", points=pts, motion="LIN", speed="500mm")
    check(r["ok"] and r["waypoints"] == 3 and r["duration_s"] > 0, "trajectory of 3 points: %s" % S(r))
    r = rpc("robot_trajectory", robot="Robot", points="20000,0,0; 20000,100,0")
    check(not r["ok"] and "reach" in r["error"], "unreachable point refused: %s" % S(r))

if section("wood"):
    r = rpc("wood_panel", length="720mm", width="500mm", plane="YZ", name="Left side")
    r2 = rpc("wood_panel", length="720mm", width="500mm", plane="YZ", at="582mm,0,0", name="Right side")
    check(r["ok"] and r2["ok"] and r["size"] == [720, 500, 18], "two side panels: %s" % S(r))
    r = rpc("wood_panel", between="Left side,Right side", name="Shelf")
    bb = shp("Shelf").BoundBox if r["ok"] else None
    check(r["ok"] and abs(bb.XLength - 564) < 1e-6 and abs(bb.ZLength - 18) < 1e-6 and abs(bb.YLength - 720) < 1e-6,
          "shelf fills the 564 mm gap: %s" % S(r))
    r = rpc("wood_panel", length="0", width="10mm")
    check(not r["ok"], "zero panel refused: %s" % S(r))
    v0 = shp("Shelf").Volume
    r = rpc("wood_joint", panel1="Shelf", panel2="Left side", kind="dowels")
    check(r["ok"] and r["count"] >= 2 and shp("Shelf").Volume < v0 and len(shp(r["id"]).Solids) == r["count"],
          "dowels join shelf to side, holes drilled: %s" % S(r))
    r = rpc("wood_joint", panel1="Shelf", panel2="Right side", kind="pocket_screws", count=3)
    check(r["ok"] and r["count"] == 3, "pocket screws: %s" % S(r))
    r = rpc("wood_joint", panel1="Left side", panel2="Right side")
    check(not r["ok"] and "touch" in r["error"], "panels apart refused: %s" % S(r))

check(ONLY is None or ONLY <= SEEN, "XWB_ONLY names real sections: %s" % sorted((ONLY or set()) - SEEN))
_harness.summary(bad, "FAILS: %s" % bad)
