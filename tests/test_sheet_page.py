"""TechDraw pages for 2D sheets: schematic, drawing set, block diagram and a hand-built sheet each get a page with
the drawing as one vector SVG, a fitting paper/scale and a filled title block; paper sits well below the lines."""
import json, os, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "AIBridge"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import _harness
import FreeCAD
from aibridge import replay, server
loaded, failed = server.load_tools()
replay.ROOT = tempfile.mkdtemp()
bad = []
def rpc(_t, **a):
    return server.handle_line(json.dumps({"id": 1, "tool": _t, "args": a}))["result"]
def check(c, m):
    print(("ok   " if c else "FAIL ") + m)
    if not c: bad.append(m)
def S(r):
    return r.get("summary") or "%s | %s" % (r.get("error"), r.get("hint"))
def page(lbl):
    hits = [o for o in FreeCAD.ActiveDocument.Objects if o.TypeId == "TechDraw::DrawPage" and o.Label == lbl]
    return hits[0] if hits else None

check("sheetpage" in loaded, "sheetpage module loaded (failed: %s)" % list(failed))
rpc("new_doc", name="Sch")
r = rpc("schematic", preset="flight_controller")
pg = page(r.get("page") or "")
check(r["ok"] and pg is not None, "schematic makes its page: %s" % S(r))
sym = pg.Views[0].Symbol if pg else ""
et = pg.Template.EditableTexts if pg else {}
check(et.get("title", "").startswith("Flight controller") and et.get("scale") == "NTS" and et.get("creator") == "AI Bridge",
      "title block filled: %s" % {k: et.get(k) for k in ("title", "scale", "creator")})
check(">U1</text>" in sym and ">STM32F405RGT6 (LQFP-64)</text>" in sym, "part references and values are SVG text")
check('stroke="#1a59bf"' in sym and 'fill="#bf261a"' in sym, "net wires stay blue, power labels red")
check(">Flight controller F405 - schematic</text>" not in sym and "sch paper" not in sym,
      "the old paper and title block are left off the page")
d = FreeCAD.ActiveDocument
paper = d.getObjectsByLabel("sch paper")[0]
check(paper.Placement.Base.z <= -20, "schematic paper 20 mm or more below the lines: z=%.1f" % paper.Placement.Base.z)
n = len([o for o in d.Objects if o.TypeId == "TechDraw::DrawPage"])
out = os.path.join(tempfile.mkdtemp(), "sch.svg")
r = rpc("sheet_page", refs="Flight controller F405 - schematic", title="Flight controller F405 - schematic",
        true_scale="false", svg=out)
check(r["ok"] and len([o for o in d.Objects if o.TypeId == "TechDraw::DrawPage"]) == n,
      "sheet_page again replaces the page instead of adding one: %s" % S(r))
txt = open(out).read() if os.path.exists(out) else ""
check("drawing_space_frame" in txt and ">U1</text>" in txt and "Flight controller F405 - schematic" in txt,
      "svg export holds paper, title block and drawing")

r = rpc("block_diagram", nodes='["Battery","ESC","Motor"]', links='[["Battery","ESC","XT60"],["ESC","Motor","3ph"]]')
pg = page(r.get("page") or "")
check(r["ok"] and pg is not None and "<path" in pg.Views[0].Symbol, "block diagram page with arrows: %s" % S(r))

# a sheet drawn by hand: Draft wire, circle, text, dimension in a group
import Draft
from FreeCAD import Vector
rpc("new_doc", name="Hand")
d = FreeCAD.ActiveDocument
g = d.addObject("App::DocumentObjectGroup", "Hand")
g.Label = "Bracket sheet"
g.addObject(Draft.make_wire([Vector(0, 0, 0), Vector(120, 0, 0), Vector(120, 60, 0), Vector(0, 60, 0)], closed=True))
g.addObject(Draft.make_circle(10, FreeCAD.Placement(Vector(60, 30, 0), FreeCAD.Rotation())))
g.addObject(Draft.make_text(["BRACKET 6 mm AL"], Vector(0, -15, 0)))
g.addObject(Draft.make_linear_dimension(Vector(0, 0, 0), Vector(120, 0, 0), Vector(60, -8, 0)))
d.recompute()
r = rpc("sheet_page", refs="Bracket sheet")
pg = page("Bracket sheet page")
sym = pg.Views[0].Symbol if pg else ""
check(r["ok"] and pg is not None and ">BRACKET 6 mm AL</text>" in sym and " A " in sym and "120 mm" in sym,
      "hand-built sheet: outline, circle arc path, text and dimension value: %s" % S(r))
check(pg is not None and ":" in pg.Template.EditableTexts.get("scale", ""), "true scale on the title block: %s" % (
    pg.Template.EditableTexts.get("scale") if pg else None))
# another sheet with the same title keeps the first sheet's page; a re-run still replaces its own
g2 = d.addObject("App::DocumentObjectGroup", "OtherSheet")
g2.Label = "Other sheet"
g2.addObject(Draft.make_wire([Vector(0, 200, 0), Vector(50, 200, 0), Vector(50, 230, 0)], closed=True))
d.recompute()
r = rpc("sheet_page", refs="Other sheet", title="Bracket sheet")
both = [o for o in d.Objects if o.TypeId == "TechDraw::DrawPage" and o.Label.startswith("Bracket sheet page")]
check(r["ok"] and len(both) == 2 and page("Bracket sheet page") is pg and {o.AISheet for o in both} == {g.Name, g2.Name},
      "a second sheet with the same title gets its own page: %s" % S(r))
r = rpc("sheet_page", refs="Other sheet", title="Bracket sheet")
both = [o for o in d.Objects if o.TypeId == "TechDraw::DrawPage" and o.Label.startswith("Bracket sheet page")]
check(r["ok"] and len(both) == 2, "and running it again does not pile up pages: %s" % [o.Label for o in both])
r = rpc("sheet_page", refs="Nope")
check(not r["ok"], "unknown group refused")

rpc("new_doc", name="House")
rpc("plan_room", name="Living", corner="0,0", width="5m", depth="4m")
rpc("plan_room", name="Bed", corner="5m,0", width="3.5m", depth="4m")
rpc("walls_from_plan", height="2.7m")
rpc("door", wall="Exterior wall", at="2.5m,0")
rpc("window", wall="Exterior wall", at="6.5m,0")
r = rpc("drawing_set")
pages = r.get("pages") or []
check(r["ok"] and pages == ["Floor plan page", "Elevations page", "Section A-A page", "Electrical plan page",
                            "Plumbing plan page", "Reflected ceiling plan page"], "drawing set: one page per sheet: %s" % pages)
pg = page("Floor plan page")
sym = pg.Views[0].Symbol if pg else ""
et = pg.Template.EditableTexts if pg else {}
check(et.get("scale", "").startswith("1 : ") and et.get("sheet_number") == "1 / 6", "plan at a standard scale, "
      "sheet 1 of 6: %s %s" % (et.get("scale"), et.get("sheet_number")))
check('fill="#404045"' in sym, "cut walls filled grey on the page")
check(">LIVING</text>" in sym, "room tags on the page")
d = FreeCAD.ActiveDocument
papers = [o for o in d.Objects if o.Label.startswith("sheet paper")]
cuts = [o for o in d.Objects if o.Label.startswith("wall cut")]
lines = [o for o in d.Objects if o.Label.startswith("door leaf")]
check(papers and all(p.Placement.Base.z <= -20 for p in papers), "sheet paper well below: %s" % [
    round(p.Placement.Base.z) for p in papers])
check(cuts and lines and min(l.Shape.BoundBox.ZMin for l in lines) > max(c.Shape.BoundBox.ZMax for c in cuts),
      "door lines sit above the filled wall cuts")

# polarised parts take KiCad numbers (1 = +), and a wrong pin names the part's real pins
parts = json.dumps([{"ref": "C1", "type": "capacitor_polar", "value": "470uF", "at": "0,0"},
                    {"ref": "R1", "type": "resistor", "value": "10k", "at": "30,0"}])
r = rpc("schematic", parts=parts, nets=json.dumps([["VBAT", ["C1.1", "R1.1"]], ["GND", ["C1.2", "R1.2"]]]),
        title="Polar", name="Polar")
check(r["ok"], "C1.1 / C1.2 accepted on a polarised capacitor: %s" % S(r))
r = rpc("schematic", parts=parts, nets=json.dumps([["X", ["C1.3", "R1.1"]]]), title="Polar2", name="Polar2")
check(not r["ok"] and "C1 has pins" in (r.get("hint") or "") and "+" in (r.get("hint") or ""),
      "unknown pin lists the part's pins: %s" % S(r))
from aibridge.tools import observe
check(observe._parse_size("1800") == (1800, 1200) and observe._parse_size("800x500") == (800, 500),
      "look size takes one number (3:2) or WxH")
print("ALL OK" if not bad else "FAILS: %s" % bad)
_harness.finish(bad)
