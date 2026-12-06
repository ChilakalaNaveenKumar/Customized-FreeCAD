"""PCB to fabrication: pcb_route, drc, gerber_export, kicad_board, pcb_edit, footprint_lib, chip_package,
kicad_model, spice_sim, wire_harness; plus pcb's real 3D packages (legs on their own pads), layer heights,
value->footprint table and background backup/restore."""
import csv, json, math, os, sys, tempfile, zipfile
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "AIBridge"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import _harness
import FreeCAD
from aibridge import replay, server
loaded, failed = server.load_tools()
replay.ROOT = tempfile.mkdtemp()
OUT = tempfile.mkdtemp()
bad = []
def rpc(_t, **a):
    return server.handle_line(json.dumps({"id": 1, "tool": _t, "args": a}))["result"]
def check(c, m):
    print(("ok   " if c else "FAIL ") + m)
    if not c: bad.append(m)
def S(r):
    return r.get("summary") or "%s | %s" % (r.get("error"), r.get("hint"))
def fails(r, word, m):
    check(not r["ok"] and word.lower() in (S(r) + " " + str(r.get("hint"))).lower(), "%s: %s" % (m, S(r)))

check("elec2" in loaded, "elec2 loaded (failed: %s)" % failed.get("elec2", ""))
from aibridge.tools import elec2, elec_io

# ------------------------------------------------------------------ 3D packages: each lead lands on its own pad only
def overlap(bb, q):
    return bb.XMin < q["x"] + q["w"] / 2 and q["x"] - q["w"] / 2 < bb.XMax and \
        bb.YMin < q["y"] + q["h"] / 2 and q["y"] - q["h"] / 2 < bb.YMax
wrong = []
for name in ["SOIC-8", "SOIC-14", "TSSOP-20", "MSOP-8", "LQFP-64", "LQFP-32", "QFN-32", "SOT-23", "SOT-23-5",
             "SOT-23-6", "SOT-223", "R-0402", "C-0603", "R-0805", "LED-0805", "SOD-123", "HC49-SD", "CP-ELEC-6.3X5.4",
             "SW-PUSH-6MM", "PINHEADER-1X04", "JST-PH-4", "JST-SH-8", "USB-C", "DIP-8", "BGA-64", "XT60"]:
    pk = elec2.package(name)
    part = {"pkg": pk["name"], "fid": pk["fid"], "body": list(pk["body"]), "value": "", "type": "ic"}
    _body, leads = elec2.model_shapes(part)
    pads = [q for q in pk["pads"] if not q.get("np")]
    if len(leads) != len(pads):
        wrong.append("%s: %d leads for %d pads" % (name, len(leads), len(pads)))
        continue
    for lead, q in zip(leads, pads):
        if not lead.isValid():
            wrong.append("%s pin %s invalid" % (name, q["n"]))
        bb = lead.BoundBox
        hits = [o for o in pads if overlap(bb, o)]
        if q not in hits or len([o for o in hits if o is not q]):
            wrong.append("%s pin %s touches %s" % (name, q["n"], [o["n"] for o in hits]))
check(not wrong, "every lead of 26 packages overlaps its own pad and no other: %s" % wrong[:4])
check(elec2.package("SOIC-8")["pitch"] == 1.27 and len(elec2.package("SOIC-8")["pads"]) == 8 and
      elec2.package("LQFP-64")["pads"][0]["h"] == 0.3, "land patterns: SOIC-8 8 pads at 1.27 mm, LQFP pads 0.3 mm")

# ------------------------------------------------------------------ value -> footprint table, schematic override
F = elec_io.footprint
check("SOT-23" in F({"type": "ic", "value": "MCP1700-3302E", "pins": [[1, "GND"], [2, "VOUT"], [3, "VIN"]]})[0]
      and "SOT-23-5" not in F({"type": "ic", "value": "MCP1700", "pins": [[1, "G"], [2, "O"], [3, "I"]]})[0],
      "MCP1700 is SOT-23-3")
check("MSOP-8" in F({"type": "ic", "value": "PAM8302A", "pins": [[i, "P%d" % i] for i in range(1, 9)]})[0],
      "PAM8302 is MSOP-8")
check("SOIC-8" in F({"type": "ic", "value": "MCP1700", "footprint": "SOIC-8", "pins": [[1, "A"]]})[0],
      "a part's own footprint overrides the table")

# ------------------------------------------------------------------ pcb: realistic parts, layer heights
rpc("new_doc", name="Fab")
d = FreeCAD.ActiveDocument
rpc("schematic", preset="flight_controller")
r = rpc("pcb")
check(r["ok"], "pcb of the flight controller: %s" % S(r))
grp = d.getObjectsByLabel("PCB Flight controller F405 - schematic")[0]
kids = {o.Label: o for o in grp.Group}
T = 1.6
board_top = kids["board outline (FR-4)"].Shape.BoundBox.ZMax
pads_z = kids["copper pads"].Shape.BoundBox.ZMin
traces = [o for l, o in kids.items() if l.startswith("trace") and l.endswith("top")]
check(pads_z > board_top + 1e-4 and all(o.Shape.BoundBox.ZMin > board_top + 1e-4 for o in traces),
      "copper sits above the board surface (no z-fighting): pads %.3f, board %.3f" % (pads_z, board_top))
zs = sorted(set(round(o.Shape.BoundBox.ZMin, 4) for o in traces))
check(len(zs) >= 3, "different nets' top traces sit at staggered heights: %s" % zs)
check(kids["silkscreen"].Shape.BoundBox.ZMin > kids["copper pads"].Shape.BoundBox.ZMax,
      "silkscreen above the copper")
check("U1 leads" in kids and "U3 leads" in kids and "Y1 Crystal_SMD_HC49-SD can" in kids and "J1 leads" in kids
      and len(kids["U1 leads"].Shape.Solids) == 64, "real packages: LQFP-64 with 64 legs, crystal can, USB-C")
b = json.loads(grp.AIBoard)
pads = [q for q in elec2.abs_pads(b) if q["ref"] == "U3"]
leg_bad = 0
for s_ in kids["U3 leads"].Shape.Solids:
    hits = [q for q in pads if overlap(s_.BoundBox, q)]
    leg_bad += len(hits) != 1
check(leg_bad == 0 and len(kids["U3 leads"].Shape.Solids) == 8, "on the board: each SOIC-8 leg on exactly one pad")
check(b["parts"]["J1"]["pkg"] == "USB-C" and b["parts"]["J2"]["pkg"] == "JST-SH-8" and
      sorted(n for r_, n in b["nets"]["5V"] if r_ == "J1") == ["11", "2"], "USB-C VBUS reaches both VBUS pads")
r = rpc("drc")
check(r["ok"] and not r["passed"] and r["counts"].get("short", 0) > 0, "drc catches the simple router's shorts: %s"
      % S(r))
fails(rpc("drc", ref="nope"), "boards", "drc on an unknown board")
fails(rpc("gerber_export", ref="nope"), "boards", "gerber_export on an unknown board")

# ------------------------------------------------------------------ pcb_route
r = rpc("pcb_route", plane="GND")
check(r["ok"] and r["routed"] == r["connections"] and not r["unrouted"], "flight controller fully routed with a GND "
      "plane: %s" % S(r))
r = rpc("drc")
check(r["ok"] and r["passed"], "routed board passes DRC: %s %s" % (S(r), r.get("issues", [])[:3]))
r = rpc("pcb_route", currents="VBAT=3A")
b = json.loads(grp.AIBoard)
vb = [t[6] for t in b["tracks"] if t[0] == "VBAT"]
check(r["ok"] and vb and max(vb) >= elec2.ipc_width(3) - 1e-6 and "widened" in S(r), "VBAT widened for 3 A "
      "(%.2f mm): %s" % (max(vb or [0]), S(r)))
r = rpc("drc", currents="VBAT=3A")
check(r["ok"] and r["passed"] and r["counts"].get("track width", 0) == 0, "DRC with the current rule (short necks at "
      "small pads are noted, not errors): %s" % S(r))
r = rpc("drc", currents="VBAT=20A")
check(r["ok"] and r["counts"].get("track width", 0) > 0, "20 A on VBAT flags thin tracks: %s" % S(r))
fails(rpc("pcb_route", nets="NOPE"), "nets:", "routing an unknown net")
fails(rpc("pcb_route", via="0.3mm/0.6mm"), "drill", "via drill bigger than its pad")
fails(rpc("pcb_route", plane="GND=In2"), "layers", "plane on a layer the 2-layer board does not have")
rpc("pcb_route", plane="GND")

# ------------------------------------------------------------------ gerber_export
fab = os.path.join(OUT, "fab")
r = rpc("gerber_export", path=fab)
check(r["ok"] and os.path.isfile(fab + ".zip") and len(r["files"]) == 13, "13 fabrication files + zip: %s" % S(r))
names = zipfile.ZipFile(fab + ".zip").namelist()
gtl = [n for n in names if n.endswith("F_Cu.gtl")]
g = elec2.parse_gerber(open(os.path.join(fab, gtl[0])).read())
b = json.loads(grp.AIBoard)
ntop = len([q for q in elec2.abs_pads(b) if "F" in q["layers"] and not q["np"]])
check(not g["errors"] and g["flashes"] >= ntop and g["draws"] > 100, "top copper reads back: %d flashes for %d pads"
      % (g["flashes"], ntop))
gbl = elec2.parse_gerber(open(os.path.join(fab, [n for n in names if n.endswith("B_Cu.gbl")][0])).read())
check(gbl["regions"] >= 1 and "%LPC*%" in open(os.path.join(fab, [n for n in names if n.endswith("B_Cu.gbl")][0])).read(),
      "bottom copper has the GND pour with clearances cut out")
dr = elec2.parse_excellon(open(os.path.join(fab, [n for n in names if n.endswith("-PTH.drl")][0])).read())
nth = len([q for q in elec2.abs_pads(b) if q["drill"] and not q["np"]])
check(not dr["errors"] and dr["hits"] == len(b["vias"]) + nth, "PTH drill: %d hits = %d vias + %d pins" % (
    dr["hits"], len(b["vias"]), nth))
npth = elec2.parse_excellon(open(os.path.join(fab, [n for n in names if n.endswith("NPTH.drl")][0])).read())
check(npth["hits"] == 4 and 3.2 in npth["tools"].values(), "NPTH: 4 M3 mounting holes")
cpl = list(csv.reader(open(os.path.join(fab, [n for n in names if n.endswith("CPL.csv")][0]))))
check(cpl[0] == ["Designator", "Mid X", "Mid Y", "Layer", "Rotation"] and len(cpl) == 24, "pick-and-place: 23 parts")
bom = list(csv.reader(open(os.path.join(fab, [n for n in names if n.endswith("BOM.csv")][0]))))
check(bom[0][:3] == ["Comment", "Designator", "Footprint"] and any("C1" in row[1].split(",") for row in bom),
      "JLCPCB BOM")
edge = elec2.parse_gerber(open(os.path.join(fab, [n for n in names if n.endswith("Edge_Cuts.gm1")][0])).read())
check(edge["bbox"] and abs(edge["bbox"][2] - b["w"]) < 0.01, "outline spans the board width")

# ------------------------------------------------------------------ kicad_board
kp = os.path.join(OUT, "fc.kicad_pcb")
r = rpc("kicad_board", action="write", path=kp)
txt = open(kp).read() if os.path.isfile(kp) else ""
check(r["ok"] and txt.startswith("(kicad_pcb") and '(net 1 "' in txt and "(segment" in txt and "(zone" in txt,
      "board written as .kicad_pcb: %s" % S(r))
r = rpc("kicad_board", action="open", path=kp, name="Reopened")
check(r["ok"] and "27 footprints" in S(r) and "fully routed" in S(r), "the file opens again (23 parts + 4 holes, "
      "routed): %s" % S(r))
r = rpc("drc", ref="Reopened")
check(r["ok"] and r["passed"], "the re-opened board passes DRC too: %s %s" % (S(r), r.get("issues", [])[:2]))
import Part
enc = d.addObject("Part::Feature", "Enclosure")
outer = Part.makeBox(80, 70, 20, FreeCAD.Vector(-10, -10, 0))
inner = Part.makeBox(70, 60, 20, FreeCAD.Vector(-5, -5, 2))
enc.Shape = outer.cut(inner).cut(Part.makeCylinder(1.6, 30, FreeCAD.Vector(0, 0, -5)))
d.recompute()
r = rpc("kicad_board", action="push", ref="Reopened", path=kp, outline="Enclosure", at_z="5mm",
        keepouts="10,10; 20,10; 20,20; 10,20")
back = elec2.board_from_kicad(elec2.sexp_parse(open(kp).read()), kp)
check(r["ok"] and abs(back["w"] - 70) < 0.05 and abs(back["h"] - 60) < 0.05 and back["keepouts"] and
      os.path.isfile(kp + ".bak"), "enclosure's inner wall pushed as the KiCad outline (70 x 60) + keep-out: %s" % S(r))
rpc("pcb_edit", ref="Reopened", move="R1+=1mm,0")
r = rpc("kicad_board", action="push_positions", ref="Reopened", path=kp)
check(r["ok"] and r["moved"] == ["R1"], "moved R1 written back to KiCad: %s" % S(r))
rb = json.loads(d.getObjectsByLabel("Reopened")[0].AIBoard)
x_new = rb["parts"]["R1"]["x"]
rpc("pcb_edit", ref="Reopened", move="R1+=-1mm,0")
r = rpc("kicad_board", action="pull_positions", ref="Reopened", path=kp)
rb = json.loads(d.getObjectsByLabel("Reopened")[0].AIBoard)
check(r["ok"] and "R1" in r["moved"] and abs(rb["parts"]["R1"]["x"] - x_new) < 1e-3, "positions pulled from KiCad")
fails(rpc("kicad_board", action="open", path=os.path.join(OUT, "missing.kicad_pcb")), "full path", "open a missing file")
fails(rpc("kicad_board", action="sync"), "actions", "unknown action")
junk = os.path.join(OUT, "junk.kicad_pcb")
open(junk, "w").write("(kicad_pcb (version 1)")
fails(rpc("kicad_board", action="open", path=junk), "cut short", "a truncated file is refused")

# ------------------------------------------------------------------ pcb_edit
r = rpc("pcb_edit", ref="Reopened", remove_holes="all")
rb = json.loads(d.getObjectsByLabel("Reopened")[0].AIBoard)
FC = "PCB Flight controller F405 - schematic"
r = rpc("pcb_edit", ref=FC, move="R5=65mm,65mm", text="FC F405 V1 @ 3mm,2mm", color="black")
b = json.loads(grp.AIBoard)
check(r["ok"] and "BOOT0" in r["rerouting"] and not [t for t in b["tracks"] if t[0] == "BOOT0"] and
      b["texts"] and b["mask"] == "black", "move rips the part's nets, text and black mask: %s" % S(r))
r = rpc("pcb_edit", ref=FC, size="70mm x 70mm", corner="4mm", layers=4, holes="4mm,35mm")
b = json.loads(grp.AIBoard)
check(r["ok"] and b["layers"] == 4 and len(b["outline"]) > 4 and len(b["holes"]) == 5, "4 layers, rounded 70x70 "
      "outline, extra hole: %s" % S(r))
r = rpc("pcb_route", ref=FC, plane="GND=In1; 3V3=In2")
check(r["ok"] and r["routed"] == r["connections"], "4-layer board routed with GND and 3V3 inner planes: %s" % S(r))
r = rpc("drc", ref=FC)
check(r["ok"] and r["passed"], "4-layer board passes DRC: %s %s" % (S(r), r.get("issues", [])[:3]))
fails(rpc("pcb_edit", ref=FC, move="Q9=1,1"), "parts:", "moving an unknown part")
fails(rpc("pcb_edit", ref=FC, color="pink"), "colours", "unknown mask colour")
fails(rpc("pcb_edit", ref=FC), "nothing", "no change asked")
fails(rpc("pcb_edit", move="U1=1,1"), "ref=", "two boards and no ref")

# ------------------------------------------------------------------ footprint_lib
r = rpc("footprint_lib", query="0603")
check(r["ok"] and any(x["package"] == "R-0603" for x in r["results"]), "search 0603: %s" % S(r))
r = rpc("footprint_lib", query="JST-XH")
check(r["ok"] and r["results"][0]["kicad"].startswith("Connector_JST:JST_XH"), "search JST-XH")
r = rpc("footprint_lib", action="assign", ref="R1", package="R-0603", board=FC)
b = json.loads(grp.AIBoard)
check(r["ok"] and b["parts"]["R1"]["pkg"] == "R-0603" and "R_0603" in b["parts"]["R1"]["fid"] and
      any(l.startswith("R1 R_0603") for l in (o.Label for o in grp.Group)), "R1 assigned 0603 on schematic and board: "
      "%s" % S(r))
fails(rpc("footprint_lib", action="assign", ref="U1", package="SOIC-8", board=FC), "pins", "a package with too few pins")
fails(rpc("footprint_lib", query="ZZTOP"), "family", "search with no match")

# ------------------------------------------------------------------ chip_package
r = rpc("chip_package", package="qfp", pins=48, at="0,0,20mm", pads=1)
check(r["ok"] and r["pitch"] == 0.5, "LQFP-48 model: %s" % S(r))
pg = d.getObjectsByLabel(r.get("id"))[0]
kk = {o.Label: o for o in pg.Group}
pins = [o for l, o in kk.items() if l.endswith("pins")][0].Shape.Solids
check(len(pins) == 48, "48 gull-wing legs")
r = rpc("chip_package", package="soic", pins=16, pitch="1.0mm", name="SOIC16 custom")
check(r["ok"] and "1 mm pitch" in S(r), "custom pitch SOIC-16: %s" % S(r))
r = rpc("chip_package", package="bga", pins=100, name="BGA test")
check(r["ok"] and len([o for o in d.getObjectsByLabel("BGA test")[0].Group if o.Label.endswith("balls")][0]
                     .Shape.Solids) == 100, "BGA-100 with 100 balls")
fails(rpc("chip_package", package="qfn", pins=30), "divisible", "QFN with 30 pins")
fails(rpc("chip_package", package="plcc"), "packages", "unknown package family")

# ------------------------------------------------------------------ kicad_model
r = rpc("kicad_model", ref="LQFP-48 P0.5", path=os.path.join(OUT, "3d"), name="lqfp48")
wrl = os.path.join(OUT, "3d", "lqfp48.wrl")
check(r["ok"] and os.path.getsize(os.path.join(OUT, "3d", "lqfp48.step")) > 1000 and
      open(wrl).read().startswith("#VRML V2.0") and "diffuseColor" in open(wrl).read(), "STEP + coloured VRML: %s" % S(r))
sk = d.addObject("Sketcher::SketchObject", "TabSketch")
sk.Label = "Tab footprint"
for k in range(3):
    sk.addGeometry(Part.Circle(FreeCAD.Vector(k * 2.54, 0, 0), FreeCAD.Vector(0, 0, 1), 0.5))
pts = [FreeCAD.Vector(*v) for v in ((-1, 3, 0), (1, 3, 0), (1, 5, 0), (-1, 5, 0))]
for a_, b_ in zip(pts, pts[1:] + pts[:1]):
    sk.addGeometry(Part.LineSegment(a_, b_))
d.recompute()
r = rpc("kicad_model", sketch="Tab footprint", path=os.path.join(OUT, "my.pretty"))
mod = open(r.get("path", os.devnull)).read() if r["ok"] else ""
check(r["ok"] and r["pads"] == 4 and mod.count("thru_hole") == 3 and mod.count(" smd ") == 1,
      "footprint from a sketch: 3 through-hole + 1 SMD pad: %s" % S(r))
fails(rpc("kicad_model"), "sketch=", "kicad_model with nothing to export")

# ------------------------------------------------------------------ spice_sim
rpc("new_doc", name="Sim")
parts = [{"ref": "BT1", "type": "battery", "value": "9V", "at": "0,0"},
         {"ref": "R1", "type": "resistor", "value": "1k", "at": "30mm,0"},
         {"ref": "D1", "type": "led", "value": "red", "at": "60mm,0"},
         {"ref": "R2", "type": "resistor", "value": "1k", "at": "30mm,-30mm"},
         {"ref": "C1", "type": "capacitor", "value": "1uF", "at": "60mm,-30mm"}]
nets = [["VBAT", ["BT1.+", "R1.1"]], ["LED_A", ["R1.2", "D1.A"]], ["GND", ["D1.K", "BT1.-", "C1.2"]],
        ["VIN", ["R2.1"]], ["VOUT", ["R2.2", "C1.1"]]]
rpc("schematic", parts=json.dumps(parts), nets=json.dumps(nets), title="Sim", name="Sim")
d = FreeCAD.ActiveDocument
r = rpc("spice_sim", analysis="op", sources="VIN=5V")
v = r.get("voltages", {})
i_led = (v.get("VBAT", 0) - v.get("LED_A", 0)) / 1000.0
check(r["ok"] and abs(v.get("VBAT", 0) - 9) < 1e-3 and 1.6 < v.get("LED_A", 0) < 2.2 and 0.006 < i_led < 0.0075
      and abs(v.get("VOUT", 0) - 5) < 1e-3, "DC: red LED at %.2f V, %.1f mA; RC settles to 5 V: %s" % (
          v.get("LED_A", 0), i_led * 1000, S(r)))
r = rpc("spice_sim", analysis="tran", sources="VIN=pulse(0 5 0 1n 1n 50m 100m)", stop="5ms", step="10us", probe="VOUT")
tr = r.get("samples", [])
at1ms = min(tr, key=lambda s_: abs(s_[0] - 1e-3)) if tr else [0, 0]
check(r["ok"] and abs(at1ms[1] - 5 * (1 - math.exp(-1))) < 0.15 and r["traces"]["VOUT"]["final"] > 4.9,
      "RC step: %.2f V after one time constant (expect 3.16): %s" % (at1ms[1], S(r)))
r = rpc("spice_sim", analysis="ac", sources="VIN=ac", probe="VOUT", fstart="1Hz", fstop="100kHz", points=40)
f3 = r.get("response", {}).get("VOUT", {}).get("f_minus3dB_hz") or 0
check(r["ok"] and abs(f3 - 159.2) / 159.2 < 0.08 and open(r["deck"]).read().count(".ac dec") == 1,
      "RC low-pass -3 dB at %.0f Hz (expect 159): %s" % (f3, S(r)))
fails(rpc("spice_sim", ground="AGND"), "ground", "no such ground net")
fails(rpc("spice_sim", analysis="noise"), "tran", "unknown analysis")

# ------------------------------------------------------------------ wire_harness
fc = d.addObject("Part::Box", "FC")
fc.Label = "FC"
esc = d.addObject("Part::Box", "ESC")
esc.Label = "ESC"
esc.Placement.Base = FreeCAD.Vector(100, 0, 0)
d.recompute()
r = rpc("wire_harness", wires="FC.1>ESC.+ red 20A; FC.2>ESC.- black 20A; FC.3>ESC.S 26AWG white 150mm",
        route3d=1, path=os.path.join(OUT, "cut.csv"))
rows = list(csv.reader(open(os.path.join(OUT, "cut.csv")))) if r["ok"] else []
check(r["ok"] and rows[1][4] == "16AWG" and abs(float(rows[1][7]) - (100 * 1.1 + 10)) < 0.5 and rows[3][7] == "150.0"
      and "3D" in S(r) and r.get("page"), "harness: 20 A -> 16AWG, length from the model + 10%% + strip: %s" % S(r))
fails(rpc("wire_harness", wires="FC.1>ESC.+ 30AWG 10A", name="H2"), "AWG", "gauge too thin for its current")
fails(rpc("wire_harness", wires="X.1>Y.1", name="H3"), "length", "unknown ends without a length")

# ------------------------------------------------------------------ background: backup and restore of the user's own
cfg = FreeCAD.ConfigGet("UserParameter")
check(".testcfg" in cfg, "tests use the throwaway user.cfg: %s" % cfg)
bk = elec_io._bg_backup_path()
if ".testcfg" in bk and os.path.isfile(bk):
    os.remove(bk)
p = FreeCAD.ParamGet("User parameter:BaseApp/Preferences/View")
p.SetBool("Gradient", False)
p.SetUnsigned("BackgroundColor", 0x123456FF)
p.RemUnsigned("BackgroundColor4")
fails(rpc("background", style="restore"), "nothing to restore", "restore with no earlier change")
r = rpc("background", style="default")
check(r["ok"] and p.GetBool("Gradient") and p.GetUnsigned("BackgroundColor2") == 859006463 and
      p.GetUnsigned("BackgroundColor3") == 2880160255 and os.path.isfile(bk), "default = factory gradient, user's "
      "settings backed up next to user.cfg")
rpc("background", style="grey")
check(p.GetBool("Gradient") and p.GetUnsigned("BackgroundColor2") != p.GetUnsigned("BackgroundColor3"),
      "grey is a gradient")
rpc("background", style="dark")
c2 = p.GetUnsigned("BackgroundColor2") >> 24
check(p.GetBool("Gradient") and c2 < 30, "dark is a near-black gradient")
r = rpc("background", style="previous")
check(r["ok"] and not p.GetBool("Gradient") and p.GetUnsigned("BackgroundColor") == 0x123456FF and
      "BackgroundColor4" not in p.GetUnsigneds() and not os.path.isfile(bk), "previous puts back exactly the user's own")

print("ALL OK" if not bad else "FAILS: %s" % bad)
_harness.finish(bad)
