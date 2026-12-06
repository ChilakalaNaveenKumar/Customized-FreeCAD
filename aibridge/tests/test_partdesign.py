"""PartDesign tools: sketch, body, pad, pocket, revolution, hole, chamfer, shell, draft, pattern, loft, sweep,
params, material, mass_props, clash, surface; volumes checked against hand calculations."""
import json, math, os, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "AIBridge"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import _harness
import FreeCAD
from aibridge import replay, server
server.load_tools()
replay.ROOT = tempfile.mkdtemp()
bad = []
PI = math.pi
def rpc(_t, **a):
    return server.handle_line(json.dumps({"id": 1, "tool": _t, "args": a}))["result"]
def check(c, m):
    print(("ok   " if c else "FAIL ") + m)
    if not c: bad.append(m)
def S(r):
    return r.get("summary") or "%s | %s" % (r.get("error"), r.get("hint"))
def near(a, b, tol=1e-3):
    return a is not None and abs(a - b) <= tol * max(1.0, abs(b))
def vol(label):
    return FreeCAD.ActiveDocument.getObjectsByLabel(label)[0].Shape.Volume
def fails(r, word=""):
    return not r["ok"] and word.lower() in S(r).lower()

rpc("new_doc", name="PD")
# ---- body + sketch
r = rpc("body", name="Base")
check(r["ok"] and r["created"], "body created: %s" % S(r))
r = rpc("sketch", geometry="rect 0,0 40 20", plane="XY", name="Loose")
check(r["ok"] and r["dof"] == 4, "rect alone leaves 4 DoF: %s" % S(r))
r = rpc("sketch", geometry="rect 0,0 40 20", constraints="coincident g1.start origin; distance g1 40 @width; "
        "distance g4 20", full=True, name="BaseSk")
check(r["ok"] and r["dof"] == 0 and r["geometry"] == ["rect g1-g4"], "fully constrained rect: %s" % S(r))
r = rpc("sketch", edit="Loose", constraints="horizontal g1")
check(fails(r, "redundant"), "redundant constraint refused: %s" % S(r))
r = rpc("sketch", edit="Loose", constraints="distance g1 40; distance g3 30")
check(fails(r, "conflicting"), "conflicting lengths refused: %s" % S(r))
check(FreeCAD.ActiveDocument.getObjectsByLabel("Loose")[0].ConstraintCount == 8, "failed edit was undone")
r = rpc("sketch", edit="Loose", constraints="coincident g1.start origin; distance g1 30; distance g2 10")
check(r["ok"] and r["dof"] == 0, "edit adds constraints to an existing sketch: %s" % S(r))
r = rpc("sketch", geometry="hexagon 0,0 5")
check(fails(r, "cannot read geometry"), "unknown geometry refused: %s" % S(r))
r = rpc("sketch", geometry="circle 0,0 5", constraints="radius g9 3")
check(fails(r, "does not exist"), "bad geometry ref refused: %s" % S(r))
r = rpc("sketch", geometry="slot 0,0 30,0 5", constraints="coincident g4.center origin; horizontal g1; "
        "distance g4.center g2.center 30; radius g2 5", name="SlotSk")
check(r["ok"] and r["dof"] == 0, "slot fully constrained: %s" % S(r))
r = rpc("sketch", geometry="polyline 0,0 10,0 10,10 closed; circle 5,5 2", name="Tri")
check(r["ok"] and "closed profile" in r["summary"], "closed polyline + circle: %s" % S(r))

# ---- pad
r = rpc("pad", sketch="BaseSk", length="10mm", name="Pad")
check(r["ok"] and near(r["volume_mm3"], 8000), "pad 40x20x10 = 8000 mm3: %s" % S(r))
r = rpc("sketch", geometry="line 0,0 10,10", name="OpenSk")
r = rpc("pad", sketch="OpenSk", length=5)
check(fails(r, "not a closed"), "open profile refused: %s" % S(r))
r = rpc("pad", sketch="BaseSk", length=5, through_all=True)
check(fails(r, "exactly one"), "length + through_all refused: %s" % S(r))

# ---- pocket on a face
r = rpc("sketch", plane="Pad:top", geometry="circle 20,10 5", name="PkSk")
check(r["ok"], "sketch on Pad:top: %s" % S(r))
r = rpc("pocket", sketch="PkSk", length="4mm", name="Pocket")
check(r["ok"] and near(r["volume_mm3"], 8000 - PI * 25 * 4), "pocket r5 x 4 removes 314.16: %s" % S(r))
r = rpc("sketch", plane="Pad:top", geometry="rect 2,2 4 4", name="SqSk")
r = rpc("pocket", sketch="SqSk", reversed=True, length=3)
check(fails(r, "removed no material"), "pocket into the air refused: %s" % S(r))
r = rpc("pocket", sketch="SqSk", through_all=True, name="Thru")
check(r["ok"] and near(r["volume_mm3"], 8000 - PI * 100 - 160), "through-all square pocket 4x4x10: %s" % S(r))

# ---- pad options in their own body
rpc("body", name="Opts")
rpc("sketch", geometry="rect 0,0 20 20", name="OptSk")
r = rpc("pad", sketch="OptSk", length=10, taper="-10deg", name="Tapered")
t = 10 * math.tan(math.radians(10)); a2 = (20 - 2 * t) ** 2
check(r["ok"] and near(r["volume_mm3"], 10 / 3 * (400 + a2 + math.sqrt(400 * a2))), "taper -10deg frustum: %s" % S(r))
d = FreeCAD.ActiveDocument
rpc("body", name="Sym")
rpc("sketch", geometry="rect 0,0 20 20", name="SymSk")
r = rpc("pad", sketch="SymSk", length=10, symmetric=True, name="SymPad")
bb = d.getObjectsByLabel("SymPad")[0].Shape.BoundBox
check(r["ok"] and near(bb.ZMin, -5) and near(bb.ZMax, 5), "symmetric pad spans z -5..5")
rpc("sketch", plane="XY", offset="-5mm", geometry="rect 0,0 20 20", name="LowSk")
r = rpc("pad", sketch="LowSk", length=5, reversed=True, name="Down")
bb = d.getObjectsByLabel("Pad" if not r["ok"] else "Down")[0].Shape.BoundBox
check(r["ok"] and near(r["volume_mm3"], 6000) and near(bb.ZMin, -10), "reversed pad from z=-5 down 5: %s" % S(r))
rpc("sketch", plane="XY", offset="15mm", geometry="rect 0,0 5 5", name="TowerSk")
r = rpc("pad", sketch="TowerSk", up_to="SymPad:top", reversed=True, name="UpTo")
check(r["ok"] and near(r["volume_mm3"], 6000 + 250), "pad from z=15 up to the top face (z=5): %s" % S(r))
rpc("sketch", plane="XY", offset="40mm", geometry="rect 0,0 5 5", name="FloatSk")
r = rpc("pad", sketch="FloatSk", length=5)
check(fails(r, "separate solids"), "pad not touching the body refused: %s" % S(r))

# ---- revolution
rpc("body", name="Ring")
rpc("sketch", plane="XZ", geometry="rect 10,0 5 20", name="RingSk")
r = rpc("revolution", sketch="RingSk", axis="V_Axis", name="Rev")
check(r["ok"] and near(r["volume_mm3"], PI * (225 - 100) * 20), "ring r10..15 h20 = 7853.98: %s" % S(r))
rpc("sketch", plane="XZ", geometry="rect 13,5 2 2", name="GrooveSk")
r = rpc("revolution", sketch="GrooveSk", axis="V_Axis", cut=True, name="Groove")
check(r["ok"] and near(r["volume_mm3"], PI * 125 * 20 - PI * (225 - 169) * 2), "groove r13..15 x 2: %s" % S(r))
rpc("sketch", plane="XZ", geometry="rect -5,30 10 5", name="CrossSk")
r = rpc("revolution", sketch="CrossSk", axis="V_Axis", angle="90deg")
check(not r["ok"], "profile across the axis refused: %s" % S(r))

# ---- hole
rpc("body", name="Plate")
rpc("sketch", geometry="rect 0,0 60 40", name="PlateSk")
rpc("pad", sketch="PlateSk", length=10, name="PlatePad")
r = rpc("hole", face="PlatePad:top", at="10,10; 50,10", diameter="6mm", depth="5mm", name="Blind")
check(r["ok"] and near(r["volume_mm3"], 24000 - 2 * PI * 9 * 5) and r["count"] == 2, "2 blind holes 6x5: %s" % S(r))
r = rpc("hole", face="PlatePad:top", at="10,30", thread="M6", through=True, name="Tapped")
check(r["ok"] and "M6" in r["summary"] and near(r["volume_mm3"], 24000 - 90 * PI - PI * 6.25 * 10),
      "M6 tapped through (5 mm drill): %s" % S(r))
r = rpc("hole", face="PlatePad:top", at="30,30", diameter=6, through=True, cbore_diameter="10mm", cbore_depth="4mm",
        name="Cbore")
check(r["ok"] and near(r["volume_mm3"], 24000 - 90 * PI - 62.5 * PI - PI * (90 + 64)), "counterbore 10x4 on 6 thru: %s" % S(r))
r = rpc("hole", face="PlatePad:top", at="30,15", diameter=6, depth=10, csink_diameter="12mm", name="Csink")
check(r["ok"] and near(24000 - 90 * PI - 62.5 * PI - 154 * PI - r["volume_mm3"], 90 * PI + 63 * PI - 27 * PI),
      "countersink 12 @90 on 6x10: %s" % S(r))
r = rpc("hole", face="PlatePad:top", at="5,5", thread="M7")
check(fails(r, "depth"), "missing depth refused: %s" % S(r))
r = rpc("hole", face="PlatePad:top", at="5,5", thread="M5.5", depth=5)
check(fails(r, "thread"), "unknown thread size refused: %s" % S(r))

# ---- chamfer, shell, draft on 40x40x20 blocks
def block(n):
    rpc("body", name=n)
    rpc("sketch", geometry="rect 0,0 40 40", name=n + "Sk")
    return rpc("pad", sketch=n + "Sk", length=20, name=n + "Pad")
block("Ch")
r = rpc("chamfer", ref="Ch", edges="top", size="2mm", name="Chamfer")
check(r["ok"] and r["edges"] == 4 and near(r["volume_mm3"], 32000 - (160 * 2 - 4 * 8 / 3)), "chamfer top 2mm: %s" % S(r))
r = rpc("chamfer", ref="Ch", edges="1,2", size="30mm")
check(not r["ok"], "oversized chamfer refused: %s" % S(r))
r = rpc("chamfer", ref="Ch", edges="999", size=1)
check(fails(r, "out of range"), "bad edge number refused: %s" % S(r))
block("Sh")
r = rpc("shell", ref="Sh", thickness="2mm", open="top", join="intersection", name="Shell")
check(r["ok"] and near(r["volume_mm3"], 32000 - 36 * 36 * 18), "shell 2mm open top = 8672: %s" % S(r))
r = rpc("shell", ref="ShPad", thickness="2mm", open="nowhere")
check(fails(r, "face"), "bad face word refused: %s" % S(r))
block("Dr")
r = rpc("draft", ref="Dr", angle="5deg", name="Draft")
t = 20 * math.tan(math.radians(5)); a2 = (40 - 2 * t) ** 2
check(r["ok"] and r["faces"] == 4 and near(r["volume_mm3"], 20 / 3 * (1600 + a2 + 40 * (40 - 2 * t))),
      "draft 5deg sides about bottom: %s" % S(r))
r = rpc("draft", ref="Dr", angle="95deg")
check(fails(r, "angle"), "draft angle out of range refused: %s" % S(r))

# ---- patterns
rpc("body", name="Pat")
rpc("sketch", geometry="rect 0,0 60 20", name="PatSk")
rpc("pad", sketch="PatSk", length=10, name="PatPad")
rpc("sketch", plane="PatPad:top", geometry="circle 10,10 2", name="PatHoleSk")
rpc("pocket", sketch="PatHoleSk", length=5, name="PatPocket")
r = rpc("pattern", kind="linear", features="PatPocket", direction="X", spacing="20mm", count=3, name="Row")
check(r["ok"] and near(r["volume_mm3"], 12000 - 3 * PI * 4 * 5), "linear 3 x pocket at 20 mm: %s" % S(r))
r = rpc("pattern", kind="linear", features="PatPocket", count=1, spacing=10)
check(fails(r, "count"), "count 1 refused: %s" % S(r))
rpc("body", name="Disk")
rpc("sketch", geometry="circle 0,0 30", name="DiskSk")
rpc("pad", sketch="DiskSk", length=5, name="DiskPad")
rpc("sketch", plane="DiskPad:top", geometry="circle 20,0 2", name="BoltSk")
rpc("pocket", sketch="BoltSk", through_all=True, name="Bolt")
r = rpc("pattern", kind="polar", features="Bolt", count=6, axis="Z", name="Bolts")
check(r["ok"] and near(r["volume_mm3"], PI * 900 * 5 - 6 * PI * 4 * 5), "polar 6 bolt holes: %s" % S(r))
rpc("body", name="Mir")
rpc("sketch", geometry="rect 0,0 10 10", name="MirSk")
rpc("pad", sketch="MirSk", length=10, name="MirPad")
r = rpc("pattern", kind="mirror", features="MirPad", plane="QQ")
check(fails(r, "plane"), "bad mirror plane refused: %s" % S(r))
r = rpc("pattern", kind="mirror", features="MirPad", plane="YZ", name="Mirror")
bb = d.getObjectsByLabel("Mirror")[0].Shape.BoundBox if r["ok"] else None
check(r["ok"] and near(r["volume_mm3"], 2000) and near(bb.XMin, -10), "mirror about YZ doubles: %s" % S(r))
r = rpc("pattern", kind="spiral", features="MirPad")
check(fails(r, "kind"), "unknown kind refused: %s" % S(r))

# ---- loft + sweep
rpc("body", name="LoftB")
rpc("sketch", geometry="rect -10,-10 20 20", name="L1")
rpc("sketch", geometry="rect -5,-5 10 10", offset="30mm", name="L2")
r = rpc("loft", sections="L1,L2", ruled=True, name="Loft")
check(r["ok"] and near(r["volume_mm3"], 7000), "ruled loft 20->10 square over 30 = 7000: %s" % S(r))
r = rpc("loft", sections="L1")
check(fails(r, "at least 2"), "one-section loft refused: %s" % S(r))
rpc("body", name="Tube")
rpc("sketch", geometry="circle 0,0 5", name="Prof")
rpc("sketch", plane="XZ", geometry="line 0,0 0,50", name="Path")
r = rpc("sweep", profile="Prof", path="Path", name="Sweep")
check(r["ok"] and near(r["volume_mm3"], PI * 25 * 50), "sweep r5 along 50 = 3926.99: %s" % S(r))
rpc("sketch", geometry="circle 0,0 2", offset="0", name="Bore")
rpc("sketch", plane="XZ", geometry="line 0,0 0,20", name="BorePath")
r = rpc("sweep", profile="Bore", path="BorePath", cut=True, name="BoreCut")
check(r["ok"] and near(r["volume_mm3"], PI * 25 * 50 - PI * 4 * 20), "subtractive sweep r2 x 20: %s" % S(r))
r = rpc("sweep", profile="Prof", path="Prof")
check(fails(r, "path"), "profile as its own path refused: %s" % S(r))

# ---- params
r = rpc("params", set="thick=10mm; width=40mm; count=4")
check(r["ok"] and r["values"].get("thick") == "10 mm" and r["values"].get("count") == "4", "params set: %s" % S(r))
r = rpc("params", bind="Pad.Length = Params.thick * 2; BaseSk.width = Params.width + 10 mm")
check(r["ok"] and r["bound"].get("Pad.Length") == "20 mm" and r["bound"].get("BaseSk.Constraints.width") == "50 mm", "bind pad length to 2*thick: %s" % S(r))
check(near(vol("Pad"), 50 * 20 * 20), "pad length + named sketch width follow: %.1f" % vol("Pad"))
r = rpc("params", set="thick=5mm")
check(r["ok"] and near(vol("Pad"), 50 * 20 * 10), "changing a cell updates the model: %.1f" % vol("Pad"))
r = rpc("params", get="all")
check(r["ok"] and set(r["values"]) == {"thick", "width", "count"}, "params get all: %s" % S(r))
r = rpc("params", bind="Pad.Length = Params.thick + 3")
check(fails(r, "broke the model"), "unit mismatch in a binding refused: %s" % S(r))
r = rpc("params", bind="Pad.Lenght = Params.thick")
check(fails(r, "no property"), "unknown property refused: %s" % S(r))
r = rpc("params", get="nothere")
check(fails(r, "unknown parameter"), "unknown parameter refused: %s" % S(r))
rpc("params", bind="Pad.Length = ; BaseSk.width = ")

# ---- material + mass_props
r = rpc("material", ref="Ch", name="Aluminum-6061-T6")
check(r["ok"] and near(r["density_kg_m3"], 2700), "library aluminium 2700 kg/m3: %s" % S(r))
r = rpc("mass_props", refs="Sh")
check(not r["ok"] or "mass_kg" not in r, "no material -> mass unknown")
r = rpc("material", ref="Sh", density="7.85g/cm3")
check(r["ok"] and near(r["density_kg_m3"], 7850), "custom density: %s" % S(r))
r = rpc("material", ref="Ch", name="Unobtainium")
check(fails(r, "no material"), "unknown material refused: %s" % S(r))
r = rpc("material", ref="Ch", density="heavy")
check(fails(r, "density"), "bad density refused: %s" % S(r))
r = rpc("mass_props", refs="Sh")
check(r["ok"] and near(r["mass_kg"], 8672e-9 * 7850), "shell mass from density: %s" % S(r))
rpc("body", name="MP")
rpc("sketch", geometry="rect 0,0 40 20", name="MPSk")
rpc("pad", sketch="MPSk", length=10, name="MPPad")
rpc("material", ref="MP", name="Steel-Generic")
r = rpc("mass_props", refs="MP", density="1000kg/m3")
check(r["ok"] and near(r["mass_kg"], 0.008) and near(r["area_mm2"], 2800) and
      all(near(a, b) for a, b in zip(r["cog_mm"], [20, 10, 5])) and r["bbox_mm"] == [0, 0, 0, 40, 20, 10],
      "mass props of 40x20x10 at 1000 kg/m3: %s" % S(r))
r = rpc("mass_props", refs="MPSk")
check(fails(r, "not a solid"), "sketch refused for mass_props: %s" % S(r))

# ---- clash
rpc("new_doc", name="Clash")
rpc("box", corner="0,0,0", length=10, width=10, height=10, name="A")
rpc("box", length=10, width=10, height=10, corner="5,5,5", name="B")
rpc("box", length=10, width=10, height=10, corner="100,0,0", name="C")
names = [o.Label for o in FreeCAD.ActiveDocument.Objects]
r = rpc("clash", refs="all")
check(r["ok"] and r["count"] == 1 and near(r["clashes"][0]["volume_mm3"], 125), "A x B overlap 125, C clear: %s | %s" % (S(r), names))
r = rpc("clash", refs="A,C")
check(r["ok"] and r["count"] == 0, "no interference A,C: %s" % S(r))
r = rpc("clash", refs="A")
check(fails(r, "at least 2"), "one solid refused: %s" % S(r))

# ---- surface
r = rpc("surface", mode="fill", points="0,0,0; 10,0,0; 10,10,0; 0,10,0", name="Patch")
check(r["ok"] and near(r["area_mm2"], 100), "fill 10x10 boundary = 100 mm2: %s" % S(r))
rpc("line", start="0,0,0", end="10,0,0", name="La")
rpc("line", start="0,0,5", end="10,0,5", name="Lb")
rpc("line", start="0,5,0", end="10,5,0", name="Lc")
rpc("line", start="0,10,0", end="10,10,0", name="Ld")
r = rpc("surface", mode="ruled", edges="La,Lb", name="Ruled")
check(r["ok"] and near(r["area_mm2"], 50), "ruled between lines 5 apart = 50: %s" % S(r))
r = rpc("surface", mode="loft", edges="La,Lc,Ld", name="Flat")
check(r["ok"] and near(r["area_mm2"], 100), "loft through 3 coplanar lines = 100: %s" % S(r))
rpc("line", start="0,5,3", end="10,5,3", name="Le")
r = rpc("surface", mode="loft", edges="La,Le,Ld", name="Curved")
check(r["ok"] and 2 * 10 * math.hypot(5, 3) < r["area_mm2"] < 130, "curved loft wider than ruled: %s" % S(r))
r = rpc("surface", mode="fill", edges="La,Lc,Ld")
check(fails(r, "closed loop"), "open boundary refused: %s" % S(r))
r = rpc("surface", mode="ruled", edges="La")
check(fails(r, "exactly 2"), "ruled with one curve refused: %s" % S(r))

# ---- docs
from aibridge import tooldocs
for t in ("sketch", "body", "pad", "pocket", "revolution", "hole", "chamfer", "shell", "draft", "pattern", "loft",
          "sweep", "params", "material", "mass_props", "clash", "surface"):
    spec = server.registry.TOOLS[t]
    dd = tooldocs.for_tool(t)
    miss = [a for a in spec["args"] if a not in dd]
    check(not miss and dd.get("example", "").startswith(t + " "), "DOCS for %s complete %s" % (t, miss or ""))
print("ALL OK" if not bad else "FAILS: %s" % bad)
_harness.finish(bad)
