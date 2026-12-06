"""KiCad backend on a real board (555 LED blinker, pin-header power): DSL -> .kicad_sch/.kicad_pcb -> ERC/DRC ->
Freerouting -> clean DRC -> fab zip -> 3D board with pads, ref-des and pin-1 marks. Needs KiCad 10.
Run with freecadcmd."""
import json, os, sys, tempfile, zipfile
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "AIBridge"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import _harness
import FreeCAD
from FreeCAD import Vector
from aibridge import replay, server
from aibridge.tools import kicad_backend as kb
server.load_tools()
replay.ROOT = tempfile.mkdtemp()
bad = []


def rpc(_t, **a):
    return server.handle_line(json.dumps({"id": 1, "tool": _t, "args": a}))["result"]


def check(c, m):
    print(("ok   " if c else "FAIL ") + m)
    if not c:
        bad.append(m)


av = kb.available()
check(av["kicad"] and av["freerouting"], "KiCad, pcbnew python, Java and Freerouting found: %s" % av)

PARTS = [
    {"ref": "J1", "type": "connector", "value": "5V in", "names": ["VCC", "GND"], "at": "-60mm,0"},
    {"ref": "U1", "type": "ic", "value": "NE555", "symbol": "Timer:NE555D",
     "footprint": "Package_SO:SOIC-8_3.9x4.9mm_P1.27mm", "at": "0,0",
     "pins": [[1, "GND", "L"], [2, "TR", "L"], [3, "Q", "R"], [4, "R", "L"], [5, "CV", "L"], [6, "THR", "L"],
              [7, "DIS", "L"], [8, "VCC", "R"]]},
    {"ref": "R1", "type": "resistor", "value": "1k", "at": "-30mm,20mm"},
    {"ref": "R2", "type": "resistor", "value": "47k", "at": "-30mm,10mm"},
    {"ref": "C1", "type": "capacitor", "value": "10uF", "at": "-30mm,-10mm"},
    {"ref": "C2", "type": "capacitor", "value": "10nF", "at": "-30mm,-20mm"},
    {"ref": "C3", "type": "capacitor", "value": "100nF", "at": "30mm,20mm"},
    {"ref": "R3", "type": "resistor", "value": "470", "at": "30mm,0"},
    {"ref": "D1", "type": "led", "value": "red", "at": "50mm,0"}]
NETS = [["VCC", ["J1.VCC", "U1.VCC", "U1.R", "R1.1", "C3.1"]],
        ["GND", ["J1.GND", "U1.GND", "C1.2", "C2.2", "C3.2", "D1.K"]],
        ["DIS", ["U1.DIS", "R1.2", "R2.1"]], ["THR", ["U1.THR", "U1.TR", "R2.2", "C1.1"]],
        ["CV", ["U1.CV", "C2.1"]], ["OUT", ["U1.Q", "R3.1"]], ["LED_A", ["R3.2", "D1.A"]]]

rpc("new_doc", name="Blinker")
r = rpc("schematic", parts=json.dumps(PARTS), nets=json.dumps(NETS), title="555 blinker")
check(r["ok"], "schematic: %s" % r.get("summary", r.get("error")))

# footprint resolver: real pads from the KiCad install, never invented
r = rpc("kicad_footprint", fid="Resistor_SMD:R_0805_2012Metric")
check(r["ok"] and len(r["pads"]) == 2 and r["step"] and os.path.exists(r["step"]),
      "0805 resistor: 2 pads + STEP: %s" % r.get("summary", r.get("error")))
p1 = [q for q in r.get("pads", []) if q["n"] == "1"]
check(p1 and abs(p1[0]["x"] + 0.9125) < 1e-3 and abs(p1[0]["w"] - 1.025) < 1e-3, "pad 1 read from the .kicad_mod")
r = rpc("kicad_footprint", fid="SOIC-8")
check(r["ok"] and r["fid"].startswith("Package_SO:SOIC-8") and len(r["pads"]) == 8, "package name SOIC-8 resolves: %s"
      % r.get("fid", r.get("error")))
r = rpc("kicad_footprint", query="PinHeader 1x02 P2.54mm Vertical")
check(r["ok"] and any("PinHeader_1x02_P2.54mm_Vertical" in h for h in r["footprints"]), "search finds the header")
r = rpc("kicad_footprint", fid="Resistor_SMD:R_0805_Invented")
check(not r["ok"] and "closest" in r.get("hint", ""), "an unknown footprint is refused with suggestions")

# an IC with no library symbol gets a box symbol from its own pins; ERC still clean
import copy
gen = copy.deepcopy({"parts": PARTS, "nets": NETS})
del gen["parts"][1]["symbol"]
e = kb.erc_schematic(gen)
check(e is not None and e["errors"] == 0 and e["warnings"] == 0, "ERC with a generated NE555 symbol: %s %s"
      % (e and e["by_type"], e and e["issues"]))

# DSL -> KiCad project
out = os.path.join(tempfile.mkdtemp(), "blinker")
r = rpc("kicad_write", path=out, name="blinker")
check(r["ok"], "kicad_write: %s" % r.get("summary", r.get("error")))
pcb, schf = r.get("pcb"), r.get("sch")
check(pcb and os.path.exists(pcb) and schf and os.path.exists(schf), "board and schematic files written")
place = r.get("placement", {})
check(place.get("J1", (9, 9))[0] < 3.5, "connector J1 sits on the left board edge: %s" % (place.get("J1"),))
info = {k: kb.footprint_data(v) for k, v in r.get("footprints", {}).items()}
if place:
    u8 = [q for q in info["U1"]["pads"] if q["n"] == "8"][0]
    c1 = [q for q in info["C3"]["pads"] if q["n"] == "1"][0]
    dist = ((place["U1"][0] + u8["x"] - place["C3"][0] - c1["x"]) ** 2 +
            (place["U1"][1] + u8["y"] - place["C3"][1] - c1["y"]) ** 2) ** 0.5
    check(dist < 4.0, "decoupling C3 is %.1f mm from U1 VCC pin 8" % dist)

r = rpc("kicad_check", path=out)
check(r["ok"], "kicad_check: %s" % r.get("summary", r.get("error")))
erc, drc = r.get("erc", {}), r.get("drc", {})
check(erc.get("errors") == 0 and erc.get("warnings") == 0, "ERC clean: %s %s" % (erc.get("by_type"), erc.get("issues")))
check(drc.get("errors") == 0 and drc.get("warnings") == 0 and drc.get("parity") == 0,
      "DRC before routing: no errors/warnings, board matches schematic: %s %s" % (drc.get("by_type"),
                                                                                 drc.get("issues")))
check(drc.get("unrouted", 0) > 0, "before routing only unrouted connections remain (%s)" % drc.get("unrouted"))

r = rpc("kicad_route", path=out, passes=20)
check(r["ok"] and r.get("tracks", 0) > 0, "kicad_route: %s" % r.get("summary", r.get("error")))
drc = r.get("drc", {})
check(drc.get("clean"), "DRC after Freerouting clean: %s %s" % (drc.get("by_type"), drc.get("issues")))

kstep = None
r = rpc("kicad_fab", path=out)
check(r["ok"], "kicad_fab: %s" % r.get("summary", r.get("error")))
if r["ok"]:
    names = zipfile.ZipFile(r["zip"]).namelist()
    for need in ("F_Cu", "B_Cu", "F_Mask", "F_Silkscreen", "Edge_Cuts"):
        check(any(need in n for n in names), "fab zip has %s: %s" % (need, [n for n in names if need in n]))
    check(any(n.endswith(".drl") for n in names), "fab zip has an Excellon drill file")
    check(any(n.endswith("-pos.csv") for n in names) and any(n.endswith("-bom.csv") for n in names), "pos + BOM")
    kstep = r.get("step")
    check(kstep and os.path.getsize(kstep) > 10000, "kicad-cli STEP of the assembled board written")

r = rpc("board_3d", path=out, mask="green")
check(r["ok"], "board_3d: %s" % r.get("summary", r.get("error")))
d = FreeCAD.ActiveDocument
top = [o for o in d.Objects if o.TypeId == "App::Part" and "AIKicadPcb" in o.PropertiesList]
check(len(top) == 1, "one App::Part for the board")
refs = [p["ref"] for p in PARTS]
by = {}
for o in d.Objects:
    if "AIRef" in o.PropertiesList and o.TypeId == "Part::Feature":
        by.setdefault(o.AIRef, {})[o.Label.split(" ", 1)[1]] = o
for ref in refs:
    k = by.get(ref, {})
    ok = all(n in k and not k[n].Shape.isNull() for n in ("pads", "ref-des", "pin-1 mark", "body"))
    check(ok, "%s has pads, ref-des, pin-1 mark and a STEP body: %s" % (ref, sorted(k)))
check("plated holes" in by.get("J1", {}), "J1 (through-hole header) has plated holes")
sub = [o for o in d.Objects if o.Label == "substrate (FR-4)"]
check(sub and len(sub[0].Shape.Solids) == 1 and abs(sub[0].Shape.BoundBox.ZLength - 1.6) < 1e-6,
      "substrate is one 1.6 mm solid")
check(sub and sub[0].Shape.Volume < sub[0].Shape.BoundBox.XLength * sub[0].Shape.BoundBox.YLength * 1.6 - 1,
      "substrate has the header's drilled holes")
mask = [o for o in d.Objects if o.Label.startswith("solder mask top")]
check(mask and mask[0].Shape.Area < sub[0].Shape.BoundBox.XLength * sub[0].Shape.BoundBox.YLength * 2,
      "solder mask has pad openings")
tr = [o for o in d.Objects if o.Label.startswith("tracks ")]
check(tr, "routed tracks are drawn")
# our 3D bodies sit where KiCad's own STEP export puts them
if r["ok"] and kstep:
    import Part
    ks = Part.read(kstep).BoundBox
    bb = FreeCAD.BoundBox()
    for o in d.Objects:
        if o.TypeId == "Part::Feature" and (o.Label.endswith(" body") or o.Label.endswith(" leads") or
                                            o.Label == "substrate (FR-4)"):
            bb.add(o.Shape.BoundBox)
    dims = [(round(a, 2), round(b, 2)) for a, b in ((bb.XLength, ks.XLength), (bb.YLength, ks.YLength),
                                                     (bb.ZLength, ks.ZLength))]
    check(all(abs(a - b) < 0.3 for a, b in dims), "3D extents match KiCad's STEP export (ours, KiCad's): %s" % dims)
    shift = Vector(ks.XMin - bb.XMin, ks.YMin - bb.YMin, ks.ZMin - bb.ZMin)
    theirs = [x.BoundBox.Center for x in Part.read(kstep).Solids]
    miss = []
    for o in d.Objects:
        if o.TypeId == "Part::Feature" and o.Label.endswith(" body"):
            c = o.Shape.BoundBox.Center + shift
            if min((c - t).Length for t in theirs) > 0.2:
                miss.append(o.Label)
    check(not miss, "every STEP body sits where KiCad's export puts it (off: %s)" % miss)
r = rpc("undo")
check(r["ok"] and not [o for o in FreeCAD.ActiveDocument.Objects if "AIKicadPcb" in o.PropertiesList],
      "undo removes the 3D board")

# a second route keeps the first (unrouted) backup; Freerouting and pcbnew are stood in for here
fake = os.path.join(tempfile.mkdtemp(), "b.kicad_pcb")
open(fake, "w").write("(kicad_pcb\n)\n")
real = (kb._pcbnew, kb._run, kb.java, kb.freerouting_jar)
def _fake_pcbnew(mode, brd, f):
    if mode == "ses":
        open(brd, "w").write("(kicad_pcb\n\t(segment (start 0 0))\n)\n")
def _fake_run(cmd, **kw):
    open(cmd[cmd.index("-do") + 1], "w").write("ses")
    return 0, "done"
kb._pcbnew, kb._run, kb.java, kb.freerouting_jar = _fake_pcbnew, _fake_run, lambda: "java", lambda: "x.jar"
try:
    r1 = kb.route(fake)
    b1 = open(fake + ".unrouted").read()
    r2 = kb.route(fake)
    check(r1["tracks"] == 1 and "segment" not in b1 and open(fake + ".unrouted").read() == b1,
          "routing twice keeps the unrouted backup")
    open(fake, "w").write("(kicad_pcb\n(fresh)\n)\n")
    kb.route(fake)
    check("(fresh)" in open(fake + ".unrouted").read(), "a new unrouted board replaces the old backup")
finally:
    kb._pcbnew, kb._run, kb.java, kb.freerouting_jar = real

print("ALL OK" if not bad else "FAILS: %d" % len(bad))
_harness.finish(bad)
