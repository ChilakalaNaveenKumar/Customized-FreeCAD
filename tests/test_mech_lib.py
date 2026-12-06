"""Standard parts from bd_warehouse (dimensions against the size tables, valid solids, placement, undo, bad sizes,
BOM fields) and print_check (closed, wall thickness, overhangs, STL + 3MF). Run with freecadcmd."""
import json, os, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "AIBridge"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import _harness
import FreeCAD
import Part
from aibridge import registry, replay, server
from aibridge.tools import mech_lib
server.load_tools()
replay.ROOT = tempfile.mkdtemp()
OUT = tempfile.mkdtemp()
bad = []


def rpc(_t, **a):
    return server.handle_line(json.dumps({"id": 1, "tool": _t, "args": a}))["result"]


def check(c, m):
    print(("ok   " if c else "FAIL ") + m)
    if not c:
        bad.append(m)


def S(r):
    return r.get("summary") or "%s | %s" % (r.get("error"), r.get("hint"))


def row(table, size, typ):
    return mech_lib._rows(mech_lib._table(table), typ)[size]


def wshape(label):
    return Part.getShape(d.getObjectsByLabel(label)[0])


def obb(sh):
    return sh.optimalBoundingBox()


def near(a, b, tol=0.05):
    return abs(a - b) <= tol


rpc("new_doc", name="MechLib")
d = FreeCAD.ActiveDocument
check(all(n in registry.TOOLS for n in ("eng_drawing", "assembly_bom", "sheet_metal", "print_export")),
      "deliverable tools present: drawing, BOM, flat pattern, STL/3MF")

# ---------------------------------------------------------------- bearing
n0 = len(d.Objects)
r = rpc("std_part", kind="bearing", size="608", at="0,0,10mm")
check(r["ok"] and r.get("size") == "M8-22-7", "608 resolves to M8-22-7: %s" % S(r))
t = row("data/single_row_deep_groove_ball_bearing_parameters.csv", "M8-22-7", "SKT")
sh = wshape(r["id"])
bb = obb(sh)
check(near(bb.XLength, float(t["D"])) and near(bb.YLength, float(t["D"])) and near(bb.ZLength, float(t["B"])),
      "bearing OD %.2f x width %.2f = table %s x %s" % (bb.XLength, bb.ZLength, t["D"], t["B"]))
check(near(bb.ZMin, 10.0), "bearing sits at z=10 (%.3f)" % bb.ZMin)
rb = float(t["d"]) / 2
check(not sh.isInside(FreeCAD.Vector(rb - 0.1, 0, 13.5), 1e-4, True) and
      sh.isInside(FreeCAD.Vector(rb + 0.2, 0, 13.5), 1e-4, True), "bore is %s mm" % t["d"])
check(sh.isValid() and len(sh.Solids) > 3, "bearing is valid, %d solids (rings, balls, cage)" % len(sh.Solids))
asm = d.getObjectsByLabel(r["id"])[0]
check(asm.TypeId == "App::Part" and asm.AIKind == "bearing" and "M8-22-7" in asm.AISpec, "App::Part with AIKind/AISpec")
d.undo()
check(len(d.Objects) == n0, "std_part undoes in one step (%d -> %d objects)" % (n0, len(d.Objects)))

# ---------------------------------------------------------------- screw along x
r = rpc("std_part", kind="socket_head_screw", size="M6", length="20mm", at="50,0,0", axis="-x")
check(r["ok"] and r["size"] == "M6-1", "M6 picks coarse M6-1: %s" % S(r))
t = row("data/socket_head_cap_parameters.csv", "M6-1", "iso4762")
bb = obb(wshape(r["id"]))
check(near(bb.XLength, 20 + float(t["k"])) and near(bb.YLength, float(t["dk"]), 0.1),
      "screw 20 + head %s long, head dia %s: %.2f / %.2f" % (t["k"], t["dk"], bb.XLength, bb.YLength))
check(near(bb.XMin, 50 - float(t["k"])) and near(bb.XMax, 70), "shank runs along +x from the head (axis=-x)")
check(r["part_number"] == "ISO 4762 M6-1x20", "part number %s" % r["part_number"])
r = rpc("std_part", kind="socket_head_screw", size="M6", length="21mm", at="0,40,0")
check(r["ok"] and "not a stock" in r["summary"], "odd length is built but flagged: %s" % S(r))

# ---------------------------------------------------------------- nut, washer, o-ring, snap ring
r = rpc("std_part", kind="hex_nut", size="M6-1", at="0,80,0")
t = row("data/hex_nut_parameters.csv", "M6-1", "iso4032")
bb = obb(wshape(r["id"]))
check(r["ok"] and near(bb.ZLength, float(t["m"])) and near(min(bb.XLength, bb.YLength), float(t["s"])),
      "hex nut m=%s s=%s: %.2f / %.2f" % (t["m"], t["s"], bb.ZLength, min(bb.XLength, bb.YLength)))
r = rpc("std_part", kind="washer", size="M6", at="0,100,0")
t = row("data/plain_washer_parameters.csv", "M6", "iso7089")
sh = wshape(r["id"])
bb = obb(sh)
check(r["ok"] and near(bb.XLength, float(t["d2"])), "washer OD %s (%.2f)" % (t["d2"], bb.XLength))
check(near(r["dims"]["thickness"], float(t["h"])) and bb.ZLength >= float(t["h"]) - 0.05,
      "washer table h=%s, model %.2f" % (t["h"], bb.ZLength))
r = rpc("std_part", kind="o_ring", size="10.82x1.78", at="0,130,0")
check(r["ok"], "O-ring by ID x W: %s" % S(r))
t = row("data/o-ring_parameters.csv", r["size"], "iso3601")
bb = obb(wshape(r["id"]))
check(near(bb.XLength, float(t["id"]) + 2 * float(t["w"])) and near(bb.ZLength, float(t["w"])),
      "O-ring %s: OD %.2f, section %.2f" % (r["size"], bb.XLength, bb.ZLength))
r = rpc("std_part", kind="external_snap_ring", size="10", at="0,160,0")
check(r["ok"] and wshape(r["id"]).isValid(), "DIN 471 snap ring 10: %s" % S(r))

# ---------------------------------------------------------------- pipe + flange
r = rpc("std_part", kind="pipe", size="1", length="100mm", at="100,0,0")
check(r["ok"], "NPS 1 pipe: %s" % S(r))
bb = obb(wshape(r["id"]))
check(near(bb.XLength, 33.401, 0.1) and near(bb.ZLength, 100), "pipe OD 33.4 x 100 long: %.2f x %.2f" % (
    bb.XLength, bb.ZLength))
r = rpc("std_part", kind="weld_neck_flange", size="1", at="100,100,0")
check(r["ok"], "class 150 weld neck flange: %s" % S(r))
bb = obb(wshape(r["id"]))
check(near(bb.XLength, 110, 0.1), "flange OD 110 (%.2f)" % bb.XLength)

# ---------------------------------------------------------------- errors
n0 = len(d.Objects)
r = rpc("std_part", kind="bearing", size="M8-22-9")
check(r["ok"] is False and "M8-22-7" in r.get("hint", ""), "bad bearing size lists valid ones: %s" % r.get("hint", "")[:80])
r = rpc("std_part", kind="socket_head_screw", size="M6")
check(r["ok"] is False and "length" in r["error"] and "20" in r.get("hint", ""), "screw without length: %s" % S(r))
r = rpc("std_part", kind="weld_neck_flange", size="1", flange_class=400)
check(r["ok"] is False and "valid sizes" in r.get("hint", ""), "flange size not in class 400: %s" % S(r))
r = rpc("std_part", kind="spaceship", size="1")
check(r["ok"] is False and "bearing" in r.get("hint", ""), "unknown kind lists kinds")
check(len(d.Objects) == n0, "failed calls leave nothing behind")
r = rpc("std_part_sizes", kind="bearing")
check(r["ok"] and r["designations"].get("M8-22-7") == "608", "std_part_sizes gives sizes + designations")
r = rpc("std_part_sizes", kind="socket_head_screw")
check(r["ok"] and 20.0 in r["nominal_lengths_mm"] and "M6-1" in r["sizes"], "screw sizes + nominal lengths")

# ---------------------------------------------------------------- BOM
csvp = os.path.join(OUT, "bom.csv")
r = rpc("assembly_bom", csv=csvp)
txt = open(csvp).read() if r["ok"] else ""
check(r["ok"], "BOM: %s" % S(r))
check("ISO 4762 M6-1x20" in txt and "ISO 4032 M6-1" in txt, "BOM lists std parts by part number")

# ---------------------------------------------------------------- print_check
box = d.addObject("Part::Feature", "Plate")
box.Shape = Part.makeBox(40, 30, 3, FreeCAD.Vector(300, 0, 0))
box.Label = "Plate"
r = rpc("print_check", refs="Plate", min_wall="2mm")
p = r["parts"][0] if r.get("ok") else {}
check(r["ok"] and r["printable"] and near(p["min_wall_found"], 3.0, 0.02), "3 mm plate printable, wall %s" % (
    p.get("min_wall_found")))
check(p.get("overhang_area_mm2") == 0 and near(p.get("bed_contact_mm2", 0), 1200, 30), "plate: no overhang, "
      "1200 mm2 on the bed (%s)" % p.get("bed_contact_mm2"))
thin = d.addObject("Part::Feature", "Thin")
thin.Shape = Part.makeBox(40, 30, 5, FreeCAD.Vector(300, 100, 0)).cut(
    Part.makeBox(20, 10, 4.5, FreeCAD.Vector(310, 110, 0.5)))
thin.Label = "Thin"
r = rpc("print_check", refs="Thin", min_wall="0.8mm")
p = r["parts"][0]
check(r["ok"] and not r["printable"] and near(p["min_wall_found"], 0.5, 0.05) and p["thin_area_mm2"] > 100,
      "0.5 mm pocket floor fails min_wall 0.8: %s" % S(r))
mush = d.addObject("Part::Feature", "Mushroom")
mush.Shape = Part.makeCylinder(5, 10, FreeCAD.Vector(300, 200, 0)).fuse(
    Part.makeCylinder(15, 4, FreeCAD.Vector(300, 200, 10))).removeSplitter()
mush.Label = "Mushroom"
r = rpc("print_check", refs="Mushroom", export="stl,3mf", path=OUT)
p = r["parts"][0]
cap = 3.14159265 * (15 ** 2 - 5 ** 2)
check(r["ok"] and p["supports_needed"] and near(p["flat_ceiling_mm2"], cap, cap * 0.05) and
      p["max_overhang_deg"] > 89, "cap underside is a %.0f mm2 flat ceiling: %s" % (cap, p.get("flat_ceiling_mm2")))
check(r["printable"], "mushroom is still printable (supports are a report, not a failure)")
import Mesh
fs = r.get("files", [])
check(len(fs) == 2 and all(os.path.getsize(f) > 0 for f in fs) and Mesh.Mesh(fs[1]).CountFacets > 0,
      "STL + 3MF written and readable: %s" % fs)
op = d.addObject("Part::Feature", "OpenShell")
op.Shape = Part.Shell(Part.makeBox(10, 10, 10).Faces[:5])
op.Label = "OpenShell"
r = rpc("print_check", refs="OpenShell")
check(r["ok"] and not r["printable"] and not r["parts"][0]["closed"], "open shell reported as not closed")
r = rpc("print_check", refs="OpenShell", export="stl")
check(r["ok"] is False and "closed" in r["error"], "open shell is not exported: %s" % S(r))
sp = [o for o in d.Objects if getattr(o, "AIKind", "") == "hex_nut"][0]
r = rpc("print_check", refs=sp.Label)
check(r["ok"] and r["parts"][0]["closed"], "a std part can be checked too: %s" % S(r)[:120])

print("ALL OK" if not bad else "FAILED: %d" % len(bad))
_harness.finish(bad)
