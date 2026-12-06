"""Electronics editing (schematic storage, schematic_edit, erc, pcb, elec_bom, netlist), documents and files
(doc_list/switch/close, save_as, units, import_file, export_file, undo_steps), view control (focus_area,
named_view, clip_plane, background, isolate_view, inspect) and the fixes to delete/select/focus/schematic."""
import json, os, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "AIBridge"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import _harness
import FreeCAD
from aibridge import replay, server
server.load_tools()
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

# ------------------------------------------------------------------ schematic storage + re-run replaces
rpc("new_doc", name="Elec")
d = FreeCAD.ActiveDocument
parts = [{"ref": "BT1", "type": "battery", "value": "9V", "at": "0,0"},
         {"ref": "R1", "type": "resistor", "value": "1k", "at": "30mm,0"},
         {"ref": "D1", "type": "led", "value": "red", "at": "60mm,0"},
         {"ref": "R2", "type": "resistor", "value": "10k", "at": "30mm,-30mm"},
         {"ref": "R3", "type": "resistor", "value": "10k", "at": "30mm,-30mm"}]
nets = [["VBAT", ["BT1.+", "R1.1"]], ["LED_A", ["R1.2", "D1.A"]], ["GND", ["D1.K", "BT1.-"]],
        ["VCC", ["R2.1", "R3.1"]], ["LONE", ["R3.2"]]]
r = rpc("schematic", parts=json.dumps(parts), nets=json.dumps(nets), title="Blinky", name="Blinky")
check(r["ok"], "schematic drawn: %s" % S(r))
g = d.getObjectsByLabel("Blinky")[0]
data = json.loads(g.AISchematic)
check(len(data["parts"]) == 5 and len(data["nets"]) == 5 and data["pins"].get("R1.1"), "parts, nets and pin "
      "positions stored on the sheet group")
n1 = len(g.Group)
r = rpc("schematic", parts=json.dumps(parts), nets=json.dumps(nets), title="Blinky", name="Blinky")
check(r["ok"] and len(g.Group) == n1 and len(d.getObjectsByLabel("Blinky")) == 1,
      "same name again replaces the drawing (%d -> %d objects)" % (n1, len(g.Group)))
pages = [o for o in d.Objects if o.TypeId == "TechDraw::DrawPage"]
check(len(pages) == 1, "one page after re-running: %d" % len(pages))

# ------------------------------------------------------------------ schematic_edit
r = rpc("schematic_edit", value="R1=470")
texts = [o for o in g.Group if o.Label.startswith("sch text")]
check(r["ok"] and json.loads(g.AISchematic)["parts"][1]["value"] == "470" and any(o.Text == ["470"] for o in texts)
      and not any(o.Text == ["1k"] for o in texts), "value changed and redrawn: %s" % S(r))
check(len([o for o in d.Objects if o.TypeId == "TechDraw::DrawPage"]) == 1 and r.get("page"), "page kept in sync")
r = rpc("schematic_edit", rename_net="LED_A=LED_DRIVE", move="D1=70mm,0", rotate="R1=90")
dd = json.loads(g.AISchematic)
check(r["ok"] and any(n[0] == "LED_DRIVE" for n in dd["nets"]) and dd["parts"][2]["at"] == "70,0"
      and dd["parts"][1]["rotation"] == 90, "rename, move, rotate: %s" % S(r))
r = rpc("schematic_edit", move="D1+=5mm,0")
check(r["ok"] and json.loads(g.AISchematic)["parts"][2]["at"] == "75,0", "relative move")
r = rpc("schematic_edit", add='{"ref":"R9","type":"resistor","value":"1k","at":"90mm,-30mm"}',
        connect="LED_DRIVE=R9.1")
dd = json.loads(g.AISchematic)
check(r["ok"] and "R9.1" in [n for n in dd["nets"] if n[0] == "LED_DRIVE"][0][1], "add a part and connect it: %s" % S(r))
r = rpc("schematic_edit", disconnect="R9.1")
check(r["ok"] and "R9.1" not in str(json.loads(g.AISchematic)["nets"]), "disconnect")
r = rpc("schematic_edit", remove="R9")
check(r["ok"] and "R9" not in [p["ref"] for p in json.loads(g.AISchematic)["parts"]], "remove a part")
fails(rpc("schematic_edit", value="R77=1k"), "parts:", "unknown ref lists the parts")
fails(rpc("schematic_edit", connect="X=R1.9"), "R1 has pins", "bad pin is undone with the pins listed")
check(json.loads(g.AISchematic)["nets"] == dd["nets"] or "X" not in str(json.loads(g.AISchematic)["nets"]),
      "failed edit left the stored circuit unchanged")
fails(rpc("schematic_edit"), "nothing to change", "edit with nothing to do")

# ------------------------------------------------------------------ erc
r = rpc("erc")
k = r.get("counts", {})
txt = json.dumps(r.get("issues"))
check(r["ok"] and "R2.2 is not connected" in txt and "LONE" in txt and k.get("power without source") == 1
      and "VCC" in txt and k.get("overlapping labels", 0) >= 1, "erc finds each planted problem: %s" % S(r))
check(all(x.get("at") for x in r["issues"] if x["kind"] == "unconnected pin"), "issues carry locations")
fails(rpc("erc", ref="Nope"), "schematics:", "erc on an unknown sheet")

# ------------------------------------------------------------------ BOM + netlist
bom = os.path.join(OUT, "bom.csv")
r = rpc("elec_bom", path=bom)
rows = open(bom).read().splitlines() if os.path.exists(bom) else []
check(r["ok"] and rows[0].startswith("References") and any(l.startswith('"R2, R3",10k,Resistor_SMD:R_0805') and
                                                          l.endswith(",2,resistor") for l in rows),
      "BOM groups R2+R3 with footprint and qty: %s" % rows[1:3])
net = os.path.join(OUT, "blinky.net")
r = rpc("netlist", path=net)
t = open(net).read() if os.path.exists(net) else ""
check(r["ok"] and '(name "GND")' in t and '(node (ref "D1") (pin "1"))' in t and "LED_SMD:LED_0805" in t,
      "KiCad netlist with pins as KiCad numbers (LED K = 1): %s" % S(r))
r = rpc("netlist", path=os.path.join(OUT, "n.csv"), format="csv")
check(r["ok"] and "VBAT,BT1,1" in open(os.path.join(OUT, "n.csv")).read(), "csv netlist")
fails(rpc("netlist", format="xml"), "kicad", "unknown netlist format")

# ------------------------------------------------------------------ pcb
stp = os.path.join(OUT, "board.step")
r = rpc("pcb", step=stp)
pg = d.getObjectsByLabel("PCB Blinky")
check(r["ok"] and pg and os.path.getsize(stp) > 1000, "PCB with STEP: %s" % S(r))
if pg:
    kids = {o.Label: o for o in pg[0].Group}
    b = kids.get("board outline (FR-4)")
    check(b is not None and b.Shape.isValid() and b.Shape.Volume < b.Shape.BoundBox.XLength *
          b.Shape.BoundBox.YLength * 1.6 - 30, "board 1.6 mm with mounting holes cut")
    check(any(l.startswith("R1 R_0805") for l in kids) and any(l.startswith("trace") for l in kids) and
          "copper pads" in kids, "footprints, pads and traces")
    check("kicadStepUpMod" in r.get("kicad", ""), "KiCad add-on skip is reported")
n_pcb = len(pg[0].Group) if pg else 0
r = rpc("pcb")
check(r["ok"] and len(d.getObjectsByLabel("PCB Blinky")[0].Group) == n_pcb, "pcb again replaces the board")
fails(rpc("pcb", width="8mm"), "width", "board too narrow fails with the size to use")
fails(rpc("pcb", width="60mm", height="5mm"), "height=", "board too short fails with the height needed")

# ------------------------------------------------------------------ focus_area / named_view / clip / background
bb = FreeCAD.BoundBox()
for o in g.Group:
    if getattr(o, "Shape", None) is not None and not o.Shape.isNull():
        bb.add(o.Shape.BoundBox)
r = rpc("focus_area", area="top-left quarter of Blinky")
cx = float(r.get("center", "0").split(",")[0].replace("mm", "").replace(" m", "").strip() or 0)
check(r["ok"] and r["applied"] is False and "top-left quarter of Blinky" in S(r), "area worked out headless: %s" % S(r))
check(abs(cx - (bb.XMin + bb.XLength / 4)) < 2, "centre is a quarter in from the left: %g vs %g" %
      (cx, bb.XMin + bb.XLength / 4))
r = rpc("focus_area", at="120,40", width="300mm")
check(r["ok"] and r["width"] == "300 mm" and r["center"].startswith("120 mm, 40 mm"), "point + width: %s" % S(r))
fails(rpc("focus_area", area="upper-ish part of Blinky"), "top-left quarter", "unreadable area words")
fails(rpc("focus_area", area="top half of Nowhere"), "no object", "area of an unknown sheet")
fails(rpc("focus_area"), "at=", "nothing to look at")
r = rpc("named_view", action="save", name="leds", area="right half of Blinky")
check(r["ok"], "named view saved from an area: %s" % S(r))
r = rpc("named_view", action="list")
check(r["ok"] and r["views"] == ["leds"], "listed")
r = rpc("named_view", action="restore", name="leds")
check(r["ok"] and "right half of Blinky" in S(r), "restored: %s" % S(r))
fails(rpc("named_view", action="save", name="cam"), "no window", "saving a camera headless needs an area")
fails(rpc("named_view", action="restore", name="zzz"), "leds", "unknown view lists saved ones")
r = rpc("named_view", action="delete", name="leds")
check(r["ok"] and rpc("named_view")["views"] == [], "deleted")
r = rpc("clip_plane", state="on", at="1.2m", keep="below")
check(r["ok"] and "1.20 m" in S(r), "clip plane validated: %s" % S(r))
fails(rpc("clip_plane", state="on", at="1m", keep="up"), "below", "bad keep lists choices")
fails(rpc("clip_plane", state="on"), "at=", "clip without position")
check(rpc("clip_plane", state="off")["ok"], "clip off")
check(rpc("background", style="white")["ok"] and rpc("background", style="#203040")["ok"], "background styles")
fails(rpc("background", style="plaid"), "gradient", "unknown background")
fails(rpc("focus", target="Blinky", view="sideways"), "iso", "focus: unknown view lists choices")
fails(rpc("focus", target="Blinky", zoom=0), "above 0", "focus: zoom 0 refused")

# ------------------------------------------------------------------ inspect, isolate, delete
r = rpc("inspect", ref="Blinky", kind="Text", name="sch text R*")
check(r["ok"] and r["items"] and all(i["label"].startswith("sch text R") for i in r["items"]) and "pos" in r["items"][0],
      "inspect filters by kind and name: %s" % S(r))
r = rpc("inspect", ref="PCB Blinky")
row = [i for i in r.get("items", []) if i["label"].startswith("board")]
check(r["ok"] and row and "size" in row[0] and "1.6 mm" in row[0]["size"], "inspect gives sizes: %s" % row[:1])
rpc("python", code="import Part\nfor n in ('Alpha','Beta','Gamma'):\n o=doc.addObject('Part::Box',n)\n"
                   "g=doc.addObject('App::DocumentObjectGroup','Grp'); g.Label='Outer'\n"
                   "h=doc.addObject('App::DocumentObjectGroup','Inner'); h.Label='Inner'\n"
                   "g.addObject(doc.Alpha); g.addObject(h); h.addObject(doc.Beta)\n"
                   "c=doc.addObject('Part::Box','Comma'); c.Label='Box, big'")
fails(rpc("inspect", ref="Gamma"), "not a group", "inspect on a single object")
r = rpc("isolate_view", refs="Outer")
check(r["ok"] and d.Gamma.Visibility is False and d.Alpha.Visibility and d.Beta.Visibility, "isolate: %s" % S(r))
r = rpc("isolate_view", restore=1)
check(r["ok"] and d.Gamma.Visibility and g.Visibility, "restore shows all again: %s" % S(r))
fails(rpc("isolate_view"), "refs=", "isolate without refs")
fails(rpc("select", refs="Gamma,Nope"), "Nope", "select splits 'A,B' like copy does")
r = rpc("delete", refs="Outer")
check(r["ok"] and d.getObject("Alpha") is None and d.getObject("Beta") is None and d.getObject("Inner") is None
      and r.get("count") == 4, "delete group takes nested contents: %s" % S(r))
r = rpc("delete", refs="Gamma, Box, big")
check(not r["ok"], "comma list with an unknown piece fails: %s" % S(r))
r = rpc("delete", refs="Box, big")
check(r["ok"] and d.getObject("Comma") is None, "a label with a comma still resolves: %s" % S(r))
r = rpc("delete", refs="Gamma,PCB Blinky")
check(r["ok"] and d.getObject("Gamma") is None and not d.getObjectsByLabel("PCB Blinky"), "comma list deletes both")
r = rpc("delete", refs="Blinky")
check(r["ok"] and not [o for o in d.Objects if o.TypeId.startswith("TechDraw::")] and "page" in S(r),
      "deleting a sheet removes its page too: %s" % S(r))

# ------------------------------------------------------------------ preset circuit
r = rpc("schematic", preset="flight_controller")
r = rpc("erc")
check(r["ok"] and r["counts"].get("unconnected pin", 0) >= 1 and "unknown pin" not in r["counts"]
      and "power without source" not in r["counts"], "flight controller ERC: %s" % S(r))
r = rpc("pcb")
check(r["ok"] and "23 footprints" in S(r), "flight controller board: %s" % S(r))
r = rpc("netlist", path=os.path.join(OUT, "fc.net"))
check(r["ok"] and "LQFP-64" in open(os.path.join(OUT, "fc.net")).read(), "IC package read from its value")
pdf = os.path.join(OUT, "fc.pdf")
r = rpc("export_file", path=pdf, page="Flight controller F405 - schematic")
check(r["ok"] and open(pdf, "rb").read(5) == b"%PDF-", "PDF of the schematic page: %s" % S(r))
r = rpc("export_file", path=os.path.join(OUT, "fc.svg"), page="Flight controller F405 - schematic page")
check(r["ok"] and "<svg" in open(os.path.join(OUT, "fc.svg")).read(), "SVG of the page")

# ------------------------------------------------------------------ files
rpc("new_doc", name="Files")
f = FreeCAD.ActiveDocument
rpc("box", corner="0,0", length="100mm", width="50mm", height="20mm")
outs = {}
for ext in ("step", "stl", "obj", "glb", "dxf", "svg", "ifc", "iges"):
    p = os.path.join(OUT, "box." + ext)
    r = rpc("export_file", path=p)
    outs[ext] = r["ok"] and os.path.getsize(p) > 100
check(all(outs.values()), "export step/stl/obj/glb/dxf/svg/ifc/iges: %s" % outs)
fails(rpc("export_file", path=os.path.join(OUT, "box.xyz")), "glb", "unknown export extension")
fails(rpc("export_file", path=os.path.join(OUT, "x.pdf")), "page", "pdf without a page")
for ext in ("step", "stl", "dxf", "svg"):
    r = rpc("import_file", path=os.path.join(OUT, "box." + ext), group="in " + ext)
    check(r["ok"] and f.getObjectsByLabel("in " + ext) and f.getObjectsByLabel("in " + ext)[0].Group,
          "import %s into its group: %s" % (ext, S(r)))
dwg = os.path.join(OUT, "a.dwg")
open(dwg, "w").write("x")
import importDWG
r = rpc("import_file", path=dwg)
if importDWG.get_oda_converter():
    _harness.skip("ODA converter present; DWG import not exercised with a fake file")
else:
    fails(r, "ODA", "DWG without the ODA converter gives the install hint")
fails(rpc("import_file", path=os.path.join(OUT, "missing.step")), "full path", "missing file")
open(dwg.replace(".dwg", ".skp"), "w").write("x")
fails(rpc("import_file", path=dwg.replace(".dwg", ".skp")), "OBJ", "skp refused with the SketchUp hint")

# ------------------------------------------------------------------ units, undo_steps, documents
r = rpc("units", system="imperial")
check(r["ok"] and f.UnitSystem.startswith("Building US") and "9'-10" in S(r), "imperial units: %s" % S(r))
r = rpc("units", system="metric")
check(r["ok"] and f.UnitSystem.startswith("Standard") and "3.00 m" in S(r), "back to metric: %s" % S(r))
fails(rpc("units", system="cubits"), "imperial", "unknown unit system")
n0 = len(f.Objects)
for i in range(3):
    rpc("box", corner="0,0", length="10mm", width="10mm", height="10mm")
r = rpc("undo_steps", n=2)
check(r["ok"] and len(f.Objects) == n0 + 1, "undo 2 steps: %s" % S(r))
r = rpc("undo_steps", n=2, redo=1)
check(r["ok"] and len(f.Objects) == n0 + 3, "redo 2 steps")
fails(rpc("undo_steps", n=999), "or fewer", "more steps than exist")
r = rpc("doc_list")
check(r["ok"] and {x["label"] for x in r["docs"]} >= {"Elec", "Files"} and
      [x for x in r["docs"] if x["active"]][0]["label"] == "Files", "doc_list: %s" % S(r))
r = rpc("doc_switch", doc="Elec")
check(r["ok"] and FreeCAD.ActiveDocument.Label == "Elec", "doc_switch")
fails(rpc("doc_switch", doc="Nope"), "Files", "switch to unknown doc lists open ones")
fails(rpc("doc_close", doc="Files"), "unsaved", "close refuses unsaved changes")
fails(rpc("doc_close", doc="Files", save=1), "save_as", "save=1 on a never-saved doc")
rpc("doc_switch", doc="Files")
fp = os.path.join(OUT, "files_doc.FCStd")
r = rpc("save_as", path=fp)
check(r["ok"] and os.path.exists(fp), "save_as: %s" % S(r))
cp = os.path.join(OUT, "copy.FCStd")
r = rpc("save_as", path=cp, copy=1)
check(r["ok"] and os.path.exists(cp) and FreeCAD.ActiveDocument.FileName == fp, "save_as copy keeps the file")
fails(rpc("save_as", path=""), "path", "save_as without a path")
r = rpc("doc_close", doc="Files")
check(r["ok"] and "Files" not in [x.Label for x in FreeCAD.listDocuments().values()], "saved doc closes: %s" % S(r))
r = rpc("doc_close", doc="Elec", discard=1)
check(r["ok"] and not FreeCAD.listDocuments(), "discard=1 closes with changes")
_harness.summary(bad, "FAILS: %s" % bad)
