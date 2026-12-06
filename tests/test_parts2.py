"""parts2 tools (SolidWorks/Fusion part + product jobs); volumes and sizes checked against hand calculations."""
import json, math, os, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "AIBridge"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import _harness
import FreeCAD
from FreeCAD import Vector
from aibridge import replay, server
server.load_tools()
replay.ROOT = tempfile.mkdtemp()
TMP = tempfile.mkdtemp()
bad = []
PI = math.pi
ONLY = set(os.environ.get("P2_ONLY", "").split(",")) - {""}  # run some sections only: P2_ONLY=spring,drive
def rpc(_t, **a):
    return server.handle_line(json.dumps({"id": 1, "tool": _t, "args": a}))["result"]
def check(c, m):
    print(("ok   " if c else "FAIL ") + m)
    if not c: bad.append(m)
def S(r):
    return r.get("summary") or "%s | %s" % (r.get("error"), r.get("hint"))
def near(a, b, tol=1e-3):
    return a is not None and abs(a - b) <= tol * max(1.0, abs(b))
def O(label):
    return FreeCAD.ActiveDocument.getObjectsByLabel(label)[0]
def vol(label):
    return O(label).Shape.Volume
def fails(r, word=""):
    return not r["ok"] and word.lower() in S(r).lower()
def section(name):
    if ONLY and name not in ONLY:
        return False
    rpc("new_doc", name=name)
    return True

# ---------------------------------------------------------------- sketch_edit
if section("sketch_edit"):
    rpc("body", name="Plate")
    rpc("sketch", geometry="rect 0,0 40 20", constraints="coincident g1.start origin; distance g1 40 @width; "
        "distance g4 20 @height", full=True, name="PlateSk")
    rpc("pad", sketch="PlateSk", length=10, name="PlatePad")
    r = rpc("sketch_edit", sketch="PlateSk", action="list")
    check(r["ok"] and len(r["geometry"]) == 4 and any("@width" in c for c in r["constraints"]), "list: %s" % S(r))
    r = rpc("sketch_edit", sketch="PlateSk", action="dimension", set="width=50mm")
    check(r["ok"] and near(r["volume_mm3"], 50 * 20 * 10), "dimension width 40->50: 10000 mm3: %s" % S(r))
    r = rpc("sketch_edit", sketch="PlateSk", action="dimension", set="width=-5mm")
    check(fails(r, "above 0"), "negative width refused: %s" % S(r))
    r = rpc("sketch_edit", sketch="PlateSk", action="dimension", set="nosuch=5mm")
    check(fails(r, "no dimension named"), "unknown dimension refused: %s" % S(r))
    r = rpc("sketch_edit", sketch="PlateSk", action="fillet", at="g2.end", size="5mm")
    check(r["ok"] and near(r["volume_mm3"], (1000 - (25 - PI * 25 / 4)) * 10), "fillet r5 corner: %s" % S(r))
    r = rpc("sketch_edit", sketch="PlateSk", action="chamfer", at="0,0", size="4mm")
    check(r["ok"] and near(r["volume_mm3"], (1000 - (25 - PI * 25 / 4) - 8) * 10), "chamfer 4mm corner: %s" % S(r))
    r = rpc("sketch_edit", sketch="PlateSk", action="fillet", at="25,10", size="2mm")
    check(fails(r, "corner"), "fillet away from a corner refused: %s" % S(r))
    # offset + trim + delete in a separate sketch
    r = rpc("sketch", geometry="rect 0,0 20 10", name="Off")
    r = rpc("sketch_edit", sketch="Off", action="offset", geo="g1,g2,g3,g4", size="2mm", join="sharp")
    sk = O("Off")
    import Part
    areas = sorted(Part.Face(w).Area for w in sk.Shape.Wires)
    check(r["ok"] and r["geometry_added"] == 4 and near(areas[-1], 24 * 14), "offset sharp 2mm -> 24x14: %s" % S(r))
    r = rpc("sketch_edit", sketch="Off", action="offset", geo="g1,g2,g3,g4", size="-2mm")
    areas = sorted(Part.Face(w).Area for w in O("Off").Shape.Wires)
    check(r["ok"] and near(areas[0], 16 * 6), "inward offset -2mm -> 16x6: %s" % S(r))
    r = rpc("sketch_edit", sketch="Off", action="offset", geo="g1,g3", size="2mm")
    check(fails(r, "connected"), "offset of disjoint lines refused: %s" % S(r))
    r = rpc("sketch_edit", sketch="Off", action="delete", geo="g9,g10,g11,g12")
    check(r["ok"] and O("Off").GeometryCount == 8, "delete 4 curves: %s" % S(r))
    r = rpc("sketch_edit", sketch="Off", action="delete", geo="g99")
    check(fails(r, "not a sketch geometry"), "delete missing geometry refused: %s" % S(r))
    rpc("sketch", geometry="line 0,0 30,0; line 10,-5 10,5; line 20,-5 20,5", name="TrimSk")
    r = rpc("sketch_edit", sketch="TrimSk", action="trim", geo="g1", at="15,0")
    lens = sorted(e.Length for e in O("TrimSk").Shape.Edges)
    check(r["ok"] and near(sum(lens), 30 - 10 + 20), "trim middle of a line between 2 crossings: %s" % S(r))
    r = rpc("sketch_edit", sketch="TrimSk", action="split", geo="g2", at="10,0")
    check(r["ok"] and O("TrimSk").GeometryCount == 5, "split a line in two: %s" % S(r))
    r = rpc("sketch_edit", sketch="TrimSk", action="extend", geo="g1.start", size="5mm")
    check(r["ok"] and near(O("TrimSk").Geometry[0].length(), 15), "extend line 10->15: %s" % S(r))
    rpc("sketch", geometry="circle 10,5 3", name="MirSk")
    r = rpc("sketch_edit", sketch="MirSk", action="mirror", geo="g1", about="y_axis")
    g = O("MirSk").Geometry
    check(r["ok"] and len(g) == 2 and near(g[1].Center.x, -10), "mirror circle about y: %s" % S(r))
    r = rpc("sketch_edit", sketch="MirSk", action="array", geo="g1", spacing="10,0", count=3)
    check(r["ok"] and O("MirSk").GeometryCount == 4 and near(O("MirSk").Geometry[3].Center.x, 30),
          "array 3 along x: %s" % S(r))
    r = rpc("sketch_edit", sketch="MirSk", action="array", geo="g1", spacing="10,0", count=2, rows=2)
    check(r["ok"] and O("MirSk").GeometryCount == 7, "2x2 rectangular array: %s" % S(r))
    r = rpc("sketch_edit", sketch="MirSk", action="construction", geo="g2")
    check(r["ok"] and O("MirSk").getConstruction(1), "toggle construction: %s" % S(r))
    r = rpc("sketch_edit", sketch="MirSk", action="spin")
    check(fails(r, "unknown action"), "unknown action refused: %s" % S(r))
    rpc("sketch", geometry="line 0,0 10,0; line 10.05,0 10,10; line 10,10 0,0", name="GapSk")
    r = rpc("sketch_edit", sketch="GapSk", action="validate")
    check(r["ok"] and "1 gaps closed" in r["summary"] and "0 open ends" in r["summary"], "validate closes gap: %s" % S(r))
    rpc("sketch", plane="PlatePad:top", geometry="point 5,5", name="ExtSk")
    r = rpc("sketch_edit", sketch="ExtSk", action="external", edge="PlatePad:top")
    check(r["ok"] and "e1-e" in r["summary"], "project top-face edges: %s" % S(r))
    r = rpc("sketch", edit="ExtSk", constraints="coincident g1.start e1.start")
    check(r["ok"], "constraint to a projected edge (e1): %s" % S(r))

# ---------------------------------------------------------------- config_table
if section("config_table"):
    rpc("body", name="Blk")
    rpc("params", set="length=40mm; width=20mm")
    rpc("sketch", geometry="rect 0,0 40 20", constraints="coincident g1.start origin; distance g1 40 @blk_l; "
        "distance g4 20 @blk_w", name="BlkSk")
    rpc("pad", sketch="BlkSk", length=10, name="BlkPad")
    r = rpc("params", bind="BlkSk.blk_l = Params.length; BlkSk.blk_w = Params.width")
    check(r["ok"], "model bound to Params: %s" % S(r))
    r = rpc("config_table", action="define", configs="S: length=30mm, width=10mm; M: length=40mm, width=20mm; "
            "L: length=60mm, width=30mm")
    check(r["ok"] and r["linked"] == ["length", "width"] and "S 3000.0 mm3" in r["summary"], "define S/M/L: %s" % S(r))
    check(near(vol("Blk"), 3000), "after define, S is active: 30x10x10")
    r = rpc("config_table", action="activate", name="L")
    check(r["ok"] and near(vol("Blk"), 60 * 30 * 10), "activate L: 18000 mm3: %s" % S(r))
    r = rpc("config_table", action="list")
    check(r["ok"] and r["active"] == "L" and len(r["configs"]) == 3, "list: %s" % S(r))
    r = rpc("config_table", action="export", folder=TMP)
    check(r["ok"] and len(r["files"]) == 3 and all(os.path.getsize(f) > 0 for f in r["files"]) and
          near(vol("Blk"), 18000), "export 3 STEP files, L restored: %s" % S(r))
    r = rpc("config_table", action="activate", name="XL")
    check(fails(r, "unknown configuration"), "unknown variant refused: %s" % S(r))
    r = rpc("config_table", action="define", configs="A: length=30mm; B: width=10mm", sheet="Cfg2")
    check(fails(r, "same parameters"), "mismatched params refused: %s" % S(r))
    check(not FreeCAD.ActiveDocument.getObjectsByLabel("Cfg2"), "no sheet made for a refused table")
    r = rpc("config_table", action="define", configs="A: length=30mm, width=10mm; B: length=40mm, width=0mm",
            sheet="Cfg3")
    check(not r["ok"] and not FreeCAD.ActiveDocument.getObjectsByLabel("Cfg3"),
          "variant that breaks the model refused before a sheet is made: %s" % S(r))

# ---------------------------------------------------------------- assembly_bom + part_info
if section("bom"):
    rpc("box", corner="0,0,0", length=100, width=50, height=10, name="Base")
    rpc("box", corner="0,0,10", length=10, width=10, height=10, name="Foot")
    rpc("box", corner="20,0,10", length=10, width=10, height=10, name="Foot001")
    rpc("material", ref="Base", density="1000kg/m3")
    rpc("material", ref="Foot", density="2000kg/m3")
    rpc("material", ref="Foot001", density="2000kg/m3")
    r = rpc("part_info", ref="Base", part_number="BASE-1", description="Base plate", cost="$12.50", vendor="Acme")
    check(r["ok"] and r["info"]["cost"] == "12.5", "part_info sets fields: %s" % S(r))
    r = rpc("part_info", ref="Base")
    check(r["ok"] and r["info"]["part_number"] == "BASE-1", "part_info reads back: %s" % S(r))
    r = rpc("part_info", ref="Base", cost="cheap")
    check(fails(r, "cost"), "bad cost refused: %s" % S(r))
    rpc("fastener", kind="screw", size="M3", length="8mm", at="5,5,20")
    rpc("fastener", kind="screw", size="M3", length="8mm", at="25,5,20")
    p = os.path.join(TMP, "bom.csv")
    r = rpc("assembly_bom", csv=p, sheet="BOM")
    rows = {x["name"]: x for x in r.get("rows", [])}
    check(r["ok"] and rows.get("Foot", {}).get("qty") == 2 and rows.get("Base", {}).get("part_number") == "BASE-1",
          "BOM groups 2 feet, keeps part number: %s" % S(r))
    check(any(x.get("qty") == 2 and "ISO4762" in x["name"] for x in r.get("rows", [])), "BOM counts 2 M3 screws")
    check(os.path.exists(p) and "Foot" in open(p).read(), "CSV written")
    check(O("BOM").getContents("B2") != "", "BOM spreadsheet filled")
    r = rpc("assembly_bom", ref="NoSuch")
    check(not r["ok"], "BOM of a missing ref refused: %s" % S(r))

# ---------------------------------------------------------------- enclosure
if section("enclosure"):
    r = rpc("enclosure", size="60x40", height="25mm", holes="3.5,3.5; 56.5,3.5; 3.5,36.5; 56.5,36.5", lid="screw",
            name="Box")
    rp, rc = 1.25, 1.7
    shell = 78 * 58 * 27 - 74 * 54 * 25
    posts = 4 * (36 * 25 - PI * rp ** 2 * 12)
    stand = 4 * PI * (9 - rp ** 2) * 5
    check(r["ok"] and near(r["volume_base_mm3"], shell + posts + stand), "screw enclosure base volume %.1f: %s" % (
        shell + posts + stand, S(r)))
    check(near(r["volume_lid_mm3"], 78 * 58 * 2 - 4 * PI * rc ** 2 * 2), "lid plate minus 4 clearance holes")
    check(r.get("outer") == [78, 58, 29], "outer size 78 x 58 x 29")
    lid, base = O("Box lid").Shape, O("Box base").Shape
    check(lid.common(base).Volume < 1e-3, "lid sits on the base without overlap")
    # PCB with holes and an overhanging USB connector, snap lid
    import Part
    brd = Part.makeBox(50, 30, 1.6, Vector(0, 0, 10))
    for x, y in ((4, 4), (46, 4), (4, 26), (46, 26)):
        brd = brd.cut(Part.makeCylinder(1.6, 2, Vector(x, y, 9.9)))
    d = FreeCAD.ActiveDocument
    g = d.addObject("App::DocumentObjectGroup", "PCB")
    for lab, s in (("Board", brd), ("USB", Part.makeBox(9, 7, 3.5, Vector(20, -1.5, 11.6))),
                   ("Chip", Part.makeBox(10, 10, 2, Vector(30, 15, 11.6)))):
        o = d.addObject("Part::Feature", lab); o.Shape = s; g.addObject(o)
    d.recompute()
    r = rpc("enclosure", pcb="PCB", lid="snap", vents="top", name="Case")
    b2, l2 = O("Case base").Shape, O("Case lid").Shape
    check(r["ok"] and "front for USB" in r["summary"] and "4 standoffs" in r["summary"], "PCB enclosure: %s" % S(r))
    check(b2.common(O("USB").Shape).Volume < 1e-3 and b2.common(O("Board").Shape).Volume < 1e-3,
          "USB passes through its cutout, board clears the walls")
    check(b2.common(l2).Volume < 0.05, "snap lid fits without clashing")
    check(near(r["inner"][0], 52) and near(r["inner"][1], 32), "inner = board + 2 x 1mm clearance")
    r = rpc("enclosure", size="60x40", screw="M7")
    check(fails(r, "unknown screw"), "unknown screw refused: %s" % S(r))
    r = rpc("enclosure", size="60x40", cutouts="top 3,3 5x5")
    check(fails(r, "cannot read cutout"), "bad cutout side refused: %s" % S(r))
    r = rpc("enclosure", size="60x40", lid_holes="some")
    check(fails(r, "lid_holes"), "bad lid_holes refused: %s" % S(r))

# ---------------------------------------------------------------- enclosure around a routed pcb (bench R2 board)
if section("enclosure_pcb"):
    rpc("schematic", title="LED indicator", parts=json.dumps([
        {"ref": "J1", "type": "connector", "value": "5V IN", "names": ["5V", "GND"], "at": "0,0"},
        {"ref": "R1", "type": "resistor", "value": "330", "at": "30,10"},
        {"ref": "D1", "type": "led", "value": "Red", "at": "55,0", "rotation": -90}]),
        nets=json.dumps([["5V", ["J1.1", "R1.1"]], ["LED_A", ["R1.2", "D1.A"]], ["GND", ["D1.K", "J1.2"]]]))
    r = rpc("pcb", ref="LED indicator")
    check(r["ok"], "pcb: %s" % S(r))
    r = rpc("pcb_route", plane="GND", clearance="0.2mm")
    check(r["ok"], "pcb_route with a GND pour: %s" % S(r))
    brd = json.loads(O("PCB LED indicator").AIBoard)
    want = sorted((round(x, 3), round(y, 3)) for x, y, _d in brd["holes"])
    r = rpc("enclosure", pcb="PCB LED indicator", lid="snap")
    check(r["ok"], "enclosure lid=snap: %s" % S(r))
    got = sorted((round(x, 3), round(y, 3)) for x, y in r.get("standoffs", []))
    check(len(want) == 4 and got == want, "standoffs only at the 4 mounting holes, not pads/vias: %s" % got)
    check("cutouts" not in S(r), "no wall slot for the ground pour or other copper: %s" % S(r))
    check(sorted(r.get("lid_openings", [])) == ["light pipe D1", "opening J1"], "lid opens over J1 and D1: %s"
          % r.get("lid_openings"))
    lid, base = O("Enclosure lid").Shape, O("Enclosure base").Shape
    parts = [o for o in O("PCB LED indicator").Group if o.Label.split()[0] in ("J1", "D1", "R1")]
    jb = FreeCAD.BoundBox()
    for o in parts:
        if o.Label.startswith("J1"):
            jb.add(o.Shape.BoundBox)
    check(not lid.isInside(Vector(jb.Center.x, jb.Center.y, lid.BoundBox.ZMax - 0.5), 1e-6, True),
          "lid is open over the pin header")
    led = next(o for o in parts if o.Label.startswith("D1 LED")).Shape.BoundBox
    check(not lid.isInside(Vector(led.Center.x, led.Center.y, lid.BoundBox.ZMax - 0.5), 1e-6, True),
          "light-pipe hole over the LED")
    gap = min(lid.distToShape(o.Shape)[0] for o in parts)
    check(gap >= 0.99, "lid clears every part by 1 mm (closest %.2f mm)" % gap)
    check(all(base.common(o.Shape).Volume < 1e-3 for o in parts), "base clears every part")
    r = rpc("enclosure", pcb="PCB LED indicator", lid="snap", lid_holes="none", name="Closed")
    check(r["ok"] and r.get("lid_openings") == [] and O("Closed lid").Shape.isInside(
        Vector(led.Center.x, led.Center.y, O("Closed lid").Shape.BoundBox.ZMax - 0.5), 1e-6, True),
        "lid_holes=none keeps the lid closed: %s" % S(r))
    r = rpc("enclosure", pcb="PCB LED indicator", lid="snap", height="4mm", name="Low")
    check(fails(r, "no room"), "height that would hit the parts refused: %s" % S(r))
    # explode understands the enclosure group; factor 0 puts base and lid back
    l0, b0 = O("Enclosure lid").Shape.BoundBox, O("Enclosure base").Shape.BoundBox
    r = rpc("explode", refs="Enclosure", factor=1.5, axis="z")
    l1, b1 = O("Enclosure lid").Shape.BoundBox, O("Enclosure base").Shape.BoundBox
    check(r["ok"] and "Exploded 2 parts of 1" in S(r) and abs((l1.ZMin - b1.ZMin) - (l0.ZMin - b0.ZMin)) > 1,
          "explode pulls base and lid apart: %s" % S(r))
    r = rpc("explode", refs="Enclosure", factor=0)
    l2, b2 = O("Enclosure lid").Shape.BoundBox, O("Enclosure base").Shape.BoundBox
    check(r["ok"] and abs(l2.ZMin - l0.ZMin) < 1e-6 and abs(b2.ZMin - b0.ZMin) < 1e-6, "factor 0 puts them back")

# ---------------------------------------------------------------- primitive
if section("primitive"):
    r = rpc("primitive", kind="cone", radius=20, radius2=5, height=30)
    check(r["ok"] and near(r["volume_mm3"], PI * 30 / 3 * (400 + 100 + 25)), "cone frustum: %s" % S(r))
    r = rpc("primitive", kind="torus", radius=40, radius2=5)
    check(r["ok"] and near(r["volume_mm3"], 2 * PI ** 2 * 40 * 25), "torus 2pi^2 R r^2: %s" % S(r))
    r = rpc("primitive", kind="wedge", length=40, width=20, height=30, radius=10, at="5,5,0", name="W")
    bb = O("W").Shape.BoundBox
    check(r["ok"] and near(r["volume_mm3"], 25 * 30 * 20) and near(bb.ZLength, 30) and near(bb.YMin, 5) and
          near(bb.ZMin, 0), "wedge (40+10)/2 x 30 x 20 standing on z=0: %s" % S(r))
    r = rpc("primitive", kind="prism", sides=6, radius=10, height=5)
    check(r["ok"] and near(r["volume_mm3"], 1.5 * math.sqrt(3) * 100 * 5), "hexagonal prism: %s" % S(r))
    r = rpc("primitive", kind="tube", radius=10, radius2=8, height=20)
    check(r["ok"] and near(r["volume_mm3"], PI * 36 * 20), "tube: %s" % S(r))
    r = rpc("primitive", kind="ellipsoid", radius=10, radius2=20, radius3=30, name="Ell")
    bb = O("Ell").Shape.optimalBoundingBox()
    check(r["ok"] and near(r["volume_mm3"], 4 / 3 * PI * 6000) and near(bb.XLength, 20) and near(bb.ZLength, 60),
          "ellipsoid 10/20/30: %s" % S(r))
    r = rpc("primitive", kind="helix", radius=10, pitch=5, turns=4)
    check(r["ok"] and near(r["length_mm"], 4 * math.hypot(2 * PI * 10, 5), 2e-3), "helix length: %s" % S(r))
    r = rpc("primitive", kind="spiral", radius=5, pitch=5, turns=3)
    check(r["ok"] and r["length_mm"] > 2 * PI * 5 * 3, "spiral: %s" % S(r))
    r = rpc("primitive", kind="torus", radius=5, radius2=6)
    check(fails(r, "smaller"), "torus tube bigger than ring refused: %s" % S(r))
    r = rpc("primitive", kind="pyramid")
    check(fails(r, "unknown primitive"), "unknown kind refused: %s" % S(r))

# ---------------------------------------------------------------- datum
if section("datum"):
    rpc("body", name="DB")
    r = rpc("datum", kind="plane", on="XY", offset="25mm", name="Mid")
    check(r["ok"] and near(r["origin"][2], 25), "offset plane at z=25: %s" % S(r))
    rpc("sketch", plane="Mid", geometry="rect 0,0 10 10", name="MidSk")
    r = rpc("pad", sketch="MidSk", length=5)
    bb = O("DB").Shape.BoundBox
    check(r["ok"] and near(r["volume_mm3"], 500) and near(bb.ZMin, 25), "sketch on datum plane, pad 5: %s" % S(r))
    r = rpc("datum", kind="plane", on="XY", angle="90deg", name="Tilt")
    check(r["ok"] and near(abs(r["normal"][1]), 1), "plane tilted 90deg about x is vertical: %s" % S(r))
    r = rpc("datum", kind="plane", through="0,0,0; 10,0,0; 20,0,0")
    check(fails(r, "in a line"), "collinear points refused: %s" % S(r))
    r = rpc("datum", kind="plane", through="0,0,0; 10,0,0; 0,10,10", name="P3")
    check(r["ok"] and near(r["normal"][1], -r["normal"][2]), "plane through 3 points: %s" % S(r))
    rpc("body", name="Cyl")
    rpc("sketch", geometry="circle 20,20 5", name="CylSk")
    rpc("pad", sketch="CylSk", length=10, name="CylPad")
    ce = next(i + 1 for i, e in enumerate(O("CylPad").Shape.Edges) if type(e.Curve).__name__ == "Circle")
    r = rpc("datum", kind="axis", on="CylPad:Edge%d" % ce, name="HoleAx")
    check(r["ok"] and near(r["origin"][0], 20) and near(r["origin"][1], 20) and near(abs(r["normal"][2]), 1),
          "axis of a round edge: %s" % S(r))
    r = rpc("datum", kind="axis", on="CylPad:Face1", name="FaceAx")
    check(r["ok"] and near(r["origin"][0], 20) and near(r["origin"][1], 20), "axis of a cylinder face: %s" % S(r))
    rpc("body", name="Rev")
    r = rpc("datum", kind="axis", on="Z", name="ZAx")
    check(r["ok"] and near(r["normal"][2], 1), "axis on Z: %s" % S(r))
    rpc("sketch", plane="XZ", geometry="rect 30,0 5 5", name="RevSk")
    r = rpc("revolution", sketch="RevSk", axis="ZAx", angle="360deg")
    check(r["ok"] and near(r["volume_mm3"], PI * (35 ** 2 - 30 ** 2) * 5, 2e-3),
          "revolution about the datum axis: %s" % S(r))
    r = rpc("datum", kind="point", at="1,2,3")
    check(r["ok"] and r["origin"] == [1, 2, 3], "point at 1,2,3: %s" % S(r))
    r = rpc("datum", kind="blob")
    check(fails(r, "unknown datum"), "unknown kind refused: %s" % S(r))

# ---------------------------------------------------------------- feature_tree
if section("feature_tree"):
    rpc("body", name="FT")
    rpc("sketch", geometry="rect 0,0 40 20", name="FTSk")
    rpc("pad", sketch="FTSk", length=10, name="Pad")
    rpc("sketch", plane="Pad:top", geometry="circle 20,10 5", name="PkSk")
    rpc("pocket", sketch="PkSk", length=4, name="Pocket")
    rpc("sketch", plane="Pocket:top", geometry="rect 0,0 10 10", name="BossSk")
    r = rpc("pad", sketch="BossSk", length=5, name="Boss")
    full = 8000 - PI * 25 * 4 + 500
    check(r["ok"] and near(r["volume_mm3"], full), "setup volume: %s" % S(r))
    r = rpc("feature_tree", action="list")
    check(r["ok"] and r["tip"] == "Boss" and len(r["features"]) == 6, "list: %s" % r.get("features"))
    r = rpc("feature_tree", action="suppress", feature="Pocket")
    check(r["ok"] and near(r["volume_mm3"], 8500), "suppress pocket: %s" % S(r))
    r = rpc("feature_tree", action="unsuppress", feature="Pocket")
    check(r["ok"] and near(r["volume_mm3"], full), "unsuppress: %s" % S(r))
    r = rpc("feature_tree", action="rollback", to="Pad")
    check(r["ok"] and near(r["volume_mm3"], 8000) and r["tip"] == "Pad", "rollback to Pad: %s" % S(r))
    r = rpc("feature_tree", action="rollback", to="end")
    check(r["ok"] and near(r["volume_mm3"], full), "roll forward: %s" % S(r))
    r = rpc("feature_tree", action="reorder", feature="Boss", before="Pocket")
    check(fails(r, "needs"), "reorder before what it sits on refused: %s" % S(r))
    r = rpc("feature_tree", action="delete", feature="Pad")
    check(fails(r, "nothing before"), "deleting the first feature with sketches on it refused: %s" % S(r))
    r = rpc("feature_tree", action="delete", feature="Pocket")
    check(r["ok"] and near(r["volume_mm3"], 8500) and "re-attached BossSk" in r["summary"],
          "delete pocket, boss sketch re-attached to Pad top: %s" % S(r))
    r = rpc("feature_tree", action="suppress", feature="Nope")
    check(not r["ok"], "unknown feature refused: %s" % S(r))

# ---------------------------------------------------------------- reference_geometry
if section("reference"):
    rpc("body", name="Case")
    rpc("sketch", geometry="rect 0,0 40 20", constraints="coincident g1.start origin; distance g1 40 @cw; "
        "distance g4 20", name="CaseSk")
    rpc("pad", sketch="CaseSk", length=10, name="CasePad")
    rpc("body", name="Lid")
    r = rpc("reference_geometry", source="Case:top", body="Lid", name="CaseTop")
    check(r["ok"] and near(O("CaseTop").Shape.Area, 800), "binder of the case top: %s" % S(r))
    rpc("sketch_edit", sketch="CaseSk", action="dimension", set="cw=50mm")
    FreeCAD.ActiveDocument.recompute()
    check(near(O("CaseTop").Shape.Area, 1000), "binder follows the case (50x20)")
    r = rpc("reference_geometry", source="Case", body="CaseSk")
    check(fails(r, "not a body"), "target must be a body: %s" % S(r))

# ---------------------------------------------------------------- plastic_feature
if section("plastic"):
    rpc("box", corner="0,0,0", length=50, width=50, height=3, name="Plate")
    r = rpc("plastic_feature", kind="boss", on="Plate", at="25,25,3", height=10, diameter=6, hole=2.5, name="P1")
    check(r["ok"] and near(r["change_mm3"], PI * (9 - 1.5625) * 10), "boss: %s" % S(r))
    r = rpc("plastic_feature", kind="rib", on="P1", at="5,5,3", to="45,5,3", height=10, thickness=1.5, name="P2")
    check(r["ok"] and near(r["change_mm3"], 600), "rib 40x1.5x10: %s" % S(r))
    r = rpc("plastic_feature", kind="snap", on="P2", at="10,40,3", length=12, thickness=1.5, width=6, depth=1,
            name="P3")
    check(r["ok"] and near(r["change_mm3"], 1.5 * 6 * 12 + 6), "snap arm + hook: %s" % S(r))
    r = rpc("plastic_feature", kind="boss", on="P3", at="40,40,3", diameter=3, hole=2.5)
    check(fails(r, "no wall"), "boss with no wall refused: %s" % S(r))
    rpc("box", corner="0,100,0", length=60, width=30, height=3, name="VentPlate")
    r = rpc("plastic_feature", kind="vent", on="VentPlate", face="top", count=3, length=20, width=2, pitch=5, depth=3)
    check(r["ok"] and near(r["change_mm3"], -3 * 3 * (18 * 2 + PI)), "3 vent slots through 3mm: %s" % S(r))
    rpc("box", corner="0,200,0", length=100, width=40, height=3, name="Hinge")
    r = rpc("plastic_feature", kind="hinge", on="Hinge", at="50,0,0", length=20, width=0.5, pitch=2, depth=3)
    check(r["ok"] and near(r["change_mm3"], -(5 * 34 * 0.5 + 5 * 2 * 18.5 * 0.5) * 3), "living hinge: %s" % S(r))
    rpc("body", name="Shelled")
    rpc("sketch", geometry="rect 0,300 40 30", name="ShSk")
    rpc("pad", sketch="ShSk", length=20)
    rpc("shell", ref="Shelled", thickness=2, open="top")
    r = rpc("plastic_feature", kind="lip", on="Shelled", width=1, height=2)
    check(r["ok"] and near(r["change_mm3"], (38 * 28 - 36 * 26) * 2), "lip 1mm x 2mm inside the rim: %s" % S(r))
    r = rpc("plastic_feature", kind="lip", on="Plate", width=1, height=2)
    check(fails(r, "open top"), "lip on a closed plate refused: %s" % S(r))

# ---------------------------------------------------------------- split_solid
if section("split"):
    rpc("box", corner="0,0,0", length=100, width=50, height=20, name="Blk")
    r = rpc("split_solid", ref="Blk", mode="plane", axis="z", at="5mm")
    check(r["ok"] and sorted(round(v) for v in r["volumes_mm3"]) == [25000, 75000], "plane split: %s" % S(r))
    r = rpc("split_solid", ref="Blk", mode="layers", thickness="6mm", name="Layers")
    check(r["ok"] and [round(v) for v in r["volumes_mm3"]] == [30000, 30000, 30000, 10000], "layers: %s" % S(r))
    r = rpc("split_solid", ref="Blk", mode="bed", bed="40x40x40")
    check(r["ok"] and len(r["pieces"]) == 6 and near(sum(r["volumes_mm3"]), 100000), "bed pieces: %s" % S(r))
    rpc("box", corner="50,-10,-10", length=100, width=100, height=100, name="Cutter")
    r = rpc("split_solid", ref="Blk", mode="tool", tool="Cutter")
    check(r["ok"] and sorted(round(v) for v in r["volumes_mm3"]) == [50000, 50000], "split by a solid: %s" % S(r))
    r = rpc("split_solid", ref="Blk", mode="plane", at="50mm")
    check(fails(r, "misses"), "plane outside refused: %s" % S(r))

# ---------------------------------------------------------------- spring
if section("spring"):
    wl = 5 * math.hypot(10 * PI, 3)
    r = rpc("spring", kind="compression", wire="1mm", diameter="11mm", pitch="3mm", turns=5, name="Sp")
    check(r["ok"] and near(r["wire_length_mm"], wl, 1e-3) and near(r["volume_mm3"], PI / 4 * wl, 1e-2) and
          near(r["rate_n_mm"], 79300 / (8 * 1000 * 5), 1e-3), "compression spring: %s" % S(r))
    r = rpc("spring", kind="torsion", wire="1mm", diameter="11mm", turns=4, leg="10mm")
    coil = PI / 4 * 4 * math.hypot(10 * PI, 1.1)
    check(r["ok"] and near(r["volume_mm3"], coil + 2 * PI / 4 * 10, 3e-2), "torsion spring coil + legs: %s" % S(r))
    r = rpc("spring", kind="extension", wire="1mm", diameter="11mm", turns=6, name="Ext")
    bb = O("Ext").Shape.optimalBoundingBox()
    v = PI / 4 * 6 * math.hypot(10 * PI, 1.1) + 2 * 2 * PI ** 2 * 5 * 0.25
    check(r["ok"] and near(bb.ZLength, 6 * 1.1 + 10 + 1, 2e-2) and near(r["volume_mm3"], v, 2e-2),
          "extension spring with end loops (%.2f high): %s" % (bb.ZLength, S(r)))
    r = rpc("spring", kind="compression", wire="2mm", diameter="12mm", pitch="1.5mm", turns=5)
    check(fails(r, "overlap"), "pitch below wire refused: %s" % S(r))

# ---------------------------------------------------------------- drive_part
if section("drive"):
    r = rpc("drive_part", kind="pulley", belt="gt2", teeth=20, width="7mm", bore="5mm", name="Pul")
    bb = O("Pul").Shape.optimalBoundingBox()
    check(r["ok"] and near(r["pitch_diameter"], 40 / PI) and abs(bb.XLength - (40 / PI - 0.508)) < 0.2 and
          near(bb.ZLength, 7), "GT2 20T pulley OD ~12.22: %s (bbox %.3f)" % (S(r), bb.XLength))
    import Part
    zc = Vector(bb.Center.x, bb.Center.y, bb.ZMin)
    ring = Part.makeCylinder(2.6, 7, zc).common(O("Pul").Shape).Volume   # just outside the 5 mm hole: solid
    check(Part.makeCylinder(2.4, 7, zc).common(O("Pul").Shape).Volume < 1e-6 and near(ring, PI * (2.6 ** 2 - 2.5 ** 2) * 7, 2e-2),
          "5 mm bore is cut through the pulley (ring outside it %.3f mm3, hand: %.3f)" % (ring, PI * (2.6 ** 2 - 2.5 ** 2) * 7))
    r = rpc("drive_part", kind="sprocket", chain="25", teeth=12, name="Spr")
    bb = O("Spr").Shape.BoundBox
    pd = 6.35 / math.sin(PI / 12)
    check(r["ok"] and near(r["pitch_diameter"], pd) and pd < bb.XLength < pd + 6.35 and near(bb.ZLength, 2.79),
          "#25 12T sprocket: %s" % S(r))
    r = rpc("drive_part", kind="planetary", teeth=24, planet_teeth=12, planets=3, module=1, width="5mm")
    check(r["ok"] and near(r["ratio"], 3.0) and r["ring_teeth"] == 48 and r["overlap_mm3"] < 0.5,
          "planetary 24/12/48 meshes: %s" % S(r))
    r = rpc("drive_part", kind="planetary", teeth=24, planet_teeth=12, planets=5)
    check(fails(r, "divisible"), "uneven planet count refused: %s" % S(r))
    r = rpc("drive_part", kind="worm", teeth=1, module=1, diameter="10mm", width="20mm")
    check(r["ok"] and near(r["lead_angle_deg"], math.degrees(math.atan(0.1))), "worm lead angle: %s" % S(r))
    r = rpc("drive_part", kind="internal", teeth=60, module=1, name="Ring")
    check(r["ok"] and O("Ring").Shape.BoundBox.XLength > 60, "internal gear: %s" % S(r))
    r = rpc("drive_part", kind="cycloid", teeth=15, module=1)
    check(r["ok"], "cycloid gear: %s" % S(r))
    r = rpc("drive_part", kind="pulley", belt="xl")
    check(fails(r, "unknown belt"), "unknown belt refused: %s" % S(r))

# ---------------------------------------------------------------- hardware
if section("hardware"):
    r = rpc("hardware", kind="dowel", size="6mm", length="20mm", name="Dw")
    check(r["ok"] and near(r["size"][0], 6, 1e-2) and near(r["size"][2], 20, 1e-2) and
          r["volume_mm3"] < PI * 9 * 20, "dowel 6x20: %s" % S(r))
    r = rpc("hardware", kind="threaded_rod", size="M8", length="50mm", at="20,0,0")
    check(r["ok"] and near(r["size"][2], 50, 1e-2), "M8 rod 50 long: %s" % S(r))
    r = rpc("hardware", kind="heat_insert", size="M3", direction="up")
    check(r["ok"] and r["size"][0] < 6, "M3 heat insert: %s" % S(r))
    r = rpc("hardware", kind="standoff", size="M3", length="10mm")
    check(r["ok"] and "PCBStandoff" in r["summary"], "M3 standoff: %s" % S(r))
    r = rpc("hardware", kind="circlip", size="12mm")
    check(r["ok"] and r["size"][0] > 12, "DIN471 12mm circlip: %s" % S(r))
    rs = (3.5 ** 2 + 2.4 ** 2) / 4.8
    r = rpc("hardware", kind="rivet", size="4mm", length="10mm")
    check(r["ok"] and near(r["volume_mm3"], PI * 4 * 10 + PI * 2.4 ** 2 * (3 * rs - 2.4) / 3), "rivet: %s" % S(r))
    r = rpc("hardware", kind="dowel", size="7mm")
    check(fails(r, "no size"), "missing size refused: %s" % S(r))

# ---------------------------------------------------------------- mech_joint + motion_study
if section("motion"):
    import Part
    d = FreeCAD.ActiveDocument
    def feat(lab, s):
        o = d.addObject("Part::Feature", lab); o.Shape = s; return o
    feat("Base", Part.makeBox(100, 100, 10).fuse(Part.makeCylinder(5, 20, Vector(50, 50, 10))))
    feat("Arm", Part.makeBox(40, 6, 4, Vector(0, -3, 0)).cut(Part.makeCylinder(1, 4, Vector(3, 0, 0))))
    feat("Stop", Part.makeBox(10, 10, 15, Vector(45, 75, 25)))
    feat("G1", Part.makeCylinder(10, 5, Vector(150, 0, 0)))
    feat("G2", Part.makeCylinder(20, 5, Vector(190, 0, 0)))
    d.recompute()
    r = rpc("assembly_joint", action="create", parts="Base,Arm,Stop,G1,G2")
    r = rpc("assembly_joint", joint="revolute", part1="Base", at1="circle:top", part2="Arm", at2="circle")
    jl = r.get("id")
    check(r["ok"], "revolute set up: %s" % S(r))
    r = rpc("mech_joint", kind="gears", part1="G1", part2="G2", radius1="10mm", radius2="20mm")
    check(r["ok"] and "radius" not in S(r).lower() or r["ok"], "gears joint: %s" % S(r))
    r = rpc("mech_joint", kind="gears", part1="G1", part2="G2", radius1="10mm")
    check(fails(r, "radius2"), "gears without radius2 refused: %s" % S(r))
    r = rpc("mech_joint", kind="limits", joint=jl, min="0deg", max="315deg")
    check(r["ok"] and O(jl).EnableAngleMax and near(O(jl).AngleMax.Value, 315), "limits: %s" % S(r))
    r = rpc("mech_joint", kind="limits", joint=jl, min="90deg", max="10deg")
    check(fails(r, "below"), "min above max refused: %s" % S(r))
    keep = FreeCAD.Placement(O("Arm").Placement)
    r = rpc("motion_study", joint=jl, steps=7)
    clear = [s for s in r.get("steps", []) if not s["clash"]]
    check(r["ok"] and r["collisions"] and any("Stop" in c for c in r["collisions"]) and len(clear) >= 4,
          "arm sweep 0-315deg hits the stop: %s" % S(r))
    check(O("Arm").Placement.isSame(keep, 1e-6), "arm put back after the study")
    p0 = r["steps"][0]["centre"]; p4 = r["steps"][4]["centre"]
    check(abs(math.hypot(p0[0] - 50, p0[1] - 50) - math.hypot(p4[0] - 50, p4[1] - 50)) < 0.01,
          "arm centre stays on its circle about the post")
    r = rpc("motion_study", joint=jl, start="0deg", end="0deg")
    check(fails(r, "same"), "empty range refused: %s" % S(r))

# ---------------------------------------------------------------- airfoil + drone
if section("airfoil"):
    k = 10 * (0.2969 * 2 / 3 - 0.126 / 2 - 0.3516 / 3 + 0.2843 / 4 - 0.1036 / 5)
    r = rpc("airfoil", naca="0012", chord="100mm")
    check(r["ok"] and near(r["area_mm2"], k * 0.12 * 1e4, 5e-3), "NACA 0012 section area %.1f: %s" % (
        k * 1200, S(r)))
    r = rpc("airfoil", naca="0012", chord="200mm", span="500mm", tip_chord="100mm", sweep="5deg", dihedral="3deg",
            name="Wing")
    v = k * 0.12 * 40000 * 500 * 1.75 / 3
    check(r["ok"] and near(r["volume_mm3"], v, 5e-3) and near(r["mac_mm"], 2 / 3 * 200 * 1.75 / 1.5),
          "tapered wing volume %.0f: %s" % (v, S(r)))
    r = rpc("airfoil", naca="2412", chord="150mm", span="300mm", twist="2deg", mirror=True, name="Wing2")
    check(r["ok"] and near(r["wing_area_mm2"], 2 * 300 * 150) and O("Wing2").Shape.BoundBox.YLength > 599,
          "mirrored cambered wing: %s" % S(r))
    r = rpc("airfoil", naca="99")
    check(fails(r, "4-digit"), "bad NACA refused: %s" % S(r))
if section("drone"):
    rpc("box", corner="0,0,0", length=100, width=100, height=10, name="Frame")
    rpc("material", ref="Frame", density="1000kg/m3")
    for i, (x, y) in enumerate(((0, 0), (90, 0), (0, 90), (90, 90))):
        rpc("box", corner="%d,%d,10" % (x, y), length=10, width=10, height=10, name="Motor%d" % (i + 1))
    r = rpc("drone_calc", refs="Frame", weight="400g", motors=4, thrust="500g", battery="4S 1500mAh", efficiency=5)
    I = 500 / 5 / 14.8
    check(r["ok"] and near(r["auw_g"], 500) and near(r["thrust_to_weight"], 4) and
          near(r["flight_time_min"], 1.5 * 0.8 / I * 60) and near(r["cg_offset_mm"] + 1, 1),
          "drone 500 g, T/W 4, %.2f min: %s" % (1.5 * 0.8 / I * 60, S(r)))
    r = rpc("drone_calc", refs="Frame", battery="big")
    check(fails(r, "battery"), "bad battery refused: %s" % S(r))
    r = rpc("drone_calc", refs="Motor1")
    check(fails(r, "material"), "part without material refused: %s" % S(r))

def part(lab, s):
    o = FreeCAD.ActiveDocument.addObject("Part::Feature", lab); o.Shape = s
    FreeCAD.ActiveDocument.recompute(); return o

# ---------------------------------------------------------------- surface_analysis
if section("surface"):
    import Part
    rpc("body", name="Tp")
    rpc("sketch", geometry="rect 0,0 40 20", name="TpSk")
    rpc("pad", sketch="TpSk", length=10, taper="-5deg")
    r = rpc("surface_analysis", ref="Tp", mode="draft")
    check(r["ok"] and near(r["min_draft_deg"], 5, 1e-2) and "all side faces release" in r["summary"],
          "tapered pad: 5 deg draft everywhere: %s" % S(r))
    part("Bx", Part.makeBox(20, 20, 20, Vector(100, 0, 0)))
    r = rpc("surface_analysis", ref="Bx", mode="draft")
    check(r["ok"] and "4 faces need work" in r["summary"], "box: 4 vertical faces need draft: %s" % S(r))
    part("Cy", Part.makeCylinder(7, 10, Vector(200, 0, 0)))
    r = rpc("surface_analysis", ref="Cy", mode="curvature")
    check(r["ok"] and near(r["min_radius_mm"], 7), "cylinder curvature radius 7: %s" % S(r))
    b = Part.makeBox(20, 20, 20, Vector(300, 0, 0))
    part("Rounded", b.makeFillet(3, b.Edges))
    r = rpc("surface_analysis", ref="Rounded", mode="continuity")
    check(r["ok"] and r["smooth_edges"] >= 24 and not r["creases"], "all-round fillets are tangent: %s" % S(r))
    r = rpc("surface_analysis", ref="Bx", mode="zebra")
    check(r["ok"] and len(r["creases"]) == 12 and r["creases"][0]["angle_deg"] == 90, "box: 12 creases: %s" % S(r))
    r = rpc("surface_analysis", ref="Bx", mode="xray")
    check(fails(r, "unknown mode"), "unknown mode refused: %s" % S(r))

# ---------------------------------------------------------------- attach
if section("attach"):
    d = FreeCAD.ActiveDocument
    base = d.addObject("Part::Box", "Base"); base.Length = 50; base.Width = 50; base.Height = 10
    peg = d.addObject("Part::Cylinder", "Peg"); peg.Radius = 3; peg.Height = 10
    d.recompute()
    r = rpc("attach", ref="Peg", to="Base:top", offset="10,10,0")
    check(r["ok"] and near(O("Peg").Shape.BoundBox.ZMin, 10), "peg on the top face: %s" % S(r))
    base.Height = 25; d.recompute()
    check(near(O("Peg").Shape.BoundBox.ZMin, 25), "peg follows when the base grows")
    part("Lump", __import__("Part").makeSphere(4, Vector(0, 0, 60)))
    r = rpc("attach", ref="Lump", to="Base:Vertex1")
    check(r["ok"] and near((O("Lump").Placement.Base - O("Base").Shape.Vertexes[0].Point).Length, 0), "plain Part feature attached to a vertex: %s" % S(r))
    r = rpc("attach", ref="Peg", detach=True)
    check(r["ok"] and O("Peg").MapMode == "Deactivated" and near(O("Peg").Shape.BoundBox.ZMin, 25),
          "detach keeps it in place: %s" % S(r))
    r = rpc("attach", ref="Peg", to="Peg:top")
    check(fails(r, "itself"), "attach to itself refused: %s" % S(r))

# ---------------------------------------------------------------- shape_fix
if section("shapefix"):
    import Part
    part("Fu", Part.makeBox(10, 10, 10).fuse(Part.makeBox(10, 10, 10, Vector(10, 0, 0))))
    r = rpc("shape_fix", ref="Fu", action="refine", name="FuR")
    check(r["ok"] and len(O("FuR").Shape.Faces) == 6 and near(O("FuR").Shape.Volume, 2000),
          "refine 10 faces -> 6: %s" % S(r))
    r = rpc("shape_fix", ref="Fu", action="check")
    check(r["ok"] and r["valid"] and r["free_edges"] == 0, "check: %s" % S(r))
    part("Sh", Part.Shell(Part.makeBox(10, 10, 10, Vector(50, 0, 0)).Faces))
    r = rpc("shape_fix", ref="Sh", action="solid", name="ShS")
    check(r["ok"] and near(O("ShS").Shape.Volume, 1000), "closed shell -> solid 1000: %s" % S(r))
    part("Open", Part.Shell(Part.makeBox(10, 10, 10, Vector(80, 0, 0)).Faces[:5]))
    r = rpc("shape_fix", ref="Open", action="solid")
    check(fails(r, "not closed"), "open shell refused: %s" % S(r))
    part("Three", Part.makeCompound([Part.makeBox(5, 5, 5, Vector(200 + 10 * i, 0, 0)) for i in range(3)]))
    r = rpc("shape_fix", ref="Three", action="explode")
    check(r["ok"] and len(r["parts"]) == 3, "explode compound into 3: %s" % S(r))
    r = rpc("shape_fix", ref="Fu", action="tolerance", value="0.01mm")
    check(r["ok"], "tolerance: %s" % S(r))

# ---------------------------------------------------------------- project_on_surface
if section("project"):
    import Part
    part("Cyl", Part.makeCylinder(10, 40))
    fi = next(i + 1 for i, f in enumerate(O("Cyl").Shape.Faces) if f.Surface.TypeId == "Part::GeomCylinder")
    part("Line", Part.Wire(Part.makeLine(Vector(0, 0, 0), Vector(10 * PI, 0, 0))))
    r = rpc("project_on_surface", onto="Cyl:Face%d" % fi, ref="Line", mode="wrap", at="0,10", name="Wrapped")
    e = O("Wrapped").Shape.Edges[0]
    check(r["ok"] and near(r["length_mm"], 10 * PI, 2e-3) and near((e.Vertexes[0].Point - e.Vertexes[-1].Point).Length,
          20, 2e-3) and near(e.Vertexes[0].Point.z, 10), "wrap a 31.4 line half way round, 10 up: %s" % S(r))
    part("Top", Part.makeBox(50, 50, 20, Vector(100, 0, 0)))
    part("Sq", Part.makePolygon([Vector(110, 10, 50), Vector(120, 10, 50), Vector(120, 20, 50), Vector(110, 20, 50),
                                 Vector(110, 10, 50)]))
    r = rpc("project_on_surface", onto="Top:top", ref="Sq", name="Proj")
    check(r["ok"] and near(r["length_mm"], 40) and near(O("Proj").Shape.BoundBox.ZMax, 20),
          "project square onto the top: %s" % S(r))
    r = rpc("project_on_surface", onto="Top:top", text="A", size="10mm")
    check(r["ok"] and r["edges"] > 0 or "font" in S(r), "text projected: %s" % S(r))
    r = rpc("project_on_surface", onto="Top:top", ref="Line", mode="wrap")
    check(fails(r, "cylindrical"), "wrap onto a flat face refused: %s" % S(r))

# ---------------------------------------------------------------- unfold_surface
if section("unfold"):
    import Part
    part("Tube", Part.makeCylinder(10, 30))
    fi = next(i + 1 for i, f in enumerate(O("Tube").Shape.Faces) if f.Surface.TypeId == "Part::GeomCylinder")
    r = rpc("unfold_surface", face="Tube:Face%d" % fi, at="0,-100,0")
    check(r["ok"] and near(r["size"][0], 20 * PI) and near(r["size"][1], 30) and abs(r["stretch_pct"]) < 1e-3,
          "cylinder unrolls to 62.83 x 30 exactly: %s" % S(r))
    part("Cone", Part.makeCone(20, 10, 20, Vector(100, 0, 0)))
    fi = next(i + 1 for i, f in enumerate(O("Cone").Shape.Faces) if f.Surface.TypeId == "Part::GeomCone")
    r = rpc("unfold_surface", face="Cone:Face%d" % fi)
    check(r["ok"] and abs(r["stretch_pct"]) < 1.0, "cone flattens with <1%% stretch: %s" % S(r))
    r = rpc("unfold_surface", face="Tube")
    check(fails(r, "needs an object and a face"), "missing face refused: %s" % S(r))

# ---------------------------------------------------------------- trim_face
if section("trim"):
    import Part
    d = FreeCAD.ActiveDocument
    pl = d.addObject("Part::Plane", "Panel"); pl.Length = 100; pl.Width = 100
    part("Circ", Part.Wire(Part.makeCircle(20, Vector(50, 50, 10))))
    r = rpc("trim_face", face="Panel:Face1", by="Circ", keep="outside")
    check(r["ok"] and near(r["area_mm2"], 10000 - PI * 400), "trim a 20mm hole: %s" % S(r))
    r = rpc("trim_face", face="Panel:Face1", by="Circ", keep="inside")
    check(r["ok"] and near(r["area_mm2"], PI * 400), "keep the disc: %s" % S(r))
    r = rpc("trim_face", action="extend", face="Panel:Face1", size="10mm")
    check(r["ok"] and near(r["area_mm2"], 14400), "extend 10mm each side: %s" % S(r))
    r = rpc("trim_face", action="extend", face="Panel:Face1")
    check(fails(r, "size"), "extend without size refused: %s" % S(r))
    part("P2", Part.makePlane(100, 100, Vector(100, 0, 0)))
    r = rpc("trim_face", action="join", faces="Panel:Face1, P2:Face1")
    check(r["ok"] and near(r["area_mm2"], 20000) and r["open_edges"] == 6, "join 2 panels: %s" % S(r))
    part("Faces", Part.makeCompound(Part.makeBox(10, 10, 10, Vector(0, 300, 0)).Faces))
    r = rpc("trim_face", action="join", faces="Faces", solid=True)
    check(r["ok"] and "volume 1000.0 mm3" in r["summary"], "6 faces -> solid: %s" % S(r))

# ---------------------------------------------------------------- nurbs_patch
if section("nurbs"):
    g = "0,0,0 50,0,0 100,0,0; 0,50,0 50,50,%s 100,50,0; 0,100,0 50,100,0 100,100,0"
    r = rpc("nurbs_patch", grid=g % 0, thickness="2mm")
    check(r["ok"] and near(r["area_mm2"], 10000) and near(r["volume_mm3"], 20000), "flat patch 2mm thick: %s" % S(r))
    r = rpc("nurbs_patch", grid=g % 20, name="Dome")
    check(r["ok"] and r["area_mm2"] > 10000 and near(O("Dome").Shape.Faces[0].Surface.value(0.5, 0.5).z, 5), "poles: centre rises 20 x 1/4 = 5: %s" % S(r))
    r = rpc("nurbs_patch", grid=g % 20, mode="through", name="Thru")
    check(r["ok"] and near(O("Thru").Shape.Faces[0].Surface.value(0.5, 0.5).z, 20), "through: passes the 20mm point: %s" % S(r))
    r = rpc("nurbs_patch", grid="0,0,0 1,0,0; 0,1,0")
    check(fails(r, "same length"), "ragged grid refused: %s" % S(r))

# ---------------------------------------------------------------- bottle_thread
if section("thread"):
    P, h = 2.0, 1.2
    wc, wb = 0.2, 0.2 + 1.2 * (1 + math.tan(math.radians(7)))
    A = (wc + wb) / 2 * h
    xc = h * (wb + 2 * wc) / (3 * (wb + wc))
    v = PI * 8.8 ** 2 * 20 + A * 2 * PI * (8.8 + xc) * (20 - wb) / P
    r = rpc("bottle_thread", kind="buttress", diameter="20mm", pitch="2mm", length="20mm", name="Btr")
    check(r["ok"] and near(r["volume_mm3"], v, 1e-2) and near(O("Btr").Shape.optimalBoundingBox().XLength, 20, 1e-2),
          "buttress M20x2 volume %.0f: %s" % (v, S(r)))
    r = rpc("bottle_thread", kind="pco1881", length="10mm", name="Neck")
    check(r["ok"] and near(O("Neck").Shape.optimalBoundingBox().XLength, 27.43, 1e-2), "PCO 1881 neck: %s" % S(r))
    r = rpc("bottle_thread", kind="pco1881", length="10mm", internal=True, name="Cap", at="0,0,0")
    check(r["ok"] and O("Cap").Shape.common(O("Neck").Shape).Volume < 1.0, "PCO cap thread clears the neck: %s" % S(r))
    r = rpc("bottle_thread", kind="pipe", size="1/2", length="15mm")
    check(r["ok"] and near(r["pitch_mm"], 25.4 / 14), "BSP 1/2 pipe thread: %s" % S(r))
    r = rpc("bottle_thread", kind="bsw", size="9/16")
    check(fails(r, "unknown bsw size"), "unknown size refused: %s" % S(r))

# ---------------------------------------------------------------- mold
if section("mold"):
    import Part
    part("Puck", Part.makeBox(20, 20, 10))
    r = rpc("mold", ref="Puck", margin="10mm")
    check(r["ok"] and near(r["parting"], 5) and near(r["volume_core_mm3"], 22000) and
          near(r["volume_cavity_mm3"], 22000) and "4 faces have less" in r["summary"], "box mould: %s" % S(r))
    part("Ball", Part.makeSphere(10, Vector(100, 0, 0)))
    r = rpc("mold", ref="Ball", margin="5mm")
    vb = 30 * 30 * 15 - 2 / 3 * PI * 1000
    check(r["ok"] and abs(r["parting"]) < 0.5 and near(r["volume_core_mm3"], vb, 5e-3),
          "sphere parts at its equator: %s" % S(r))
    r = rpc("mold", ref="Puck", parting="50mm")
    check(fails(r, "outside"), "parting outside the part refused: %s" % S(r))

# ---------------------------------------------------------------- notch_slots
if section("notch"):
    import Part
    part("RibA", Part.makeBox(100, 3, 40, Vector(-50, -1.5, 0)))
    part("RibB", Part.makeBox(3, 100, 40, Vector(-1.5, -50, 0)))
    r = rpc("notch_slots", refs="RibA; RibB")
    a, b = O("RibA notched").Shape, O("RibB notched").Shape
    check(r["ok"] and near(a.Volume, 12000 - 180) and near(b.Volume, 12000 - 180) and a.common(b).Volume < 1e-6,
          "egg-crate half-depth notches: %s" % S(r))
    check(near(a.BoundBox.ZMax, 40) and a.isInside(Vector(0, 0, 10), 1e-6, True) and not a.isInside(
        Vector(0, 0, 30), 1e-6, True), "RibA slotted from the top")
    part("Far", Part.makeBox(3, 3, 3, Vector(500, 0, 0)))
    r = rpc("notch_slots", refs="RibA, Far")
    check(fails(r, "cross"), "plates that do not cross refused: %s" % S(r))

print("ALL OK" if not bad else "FAILS: %s" % bad)
_harness.finish(bad)
