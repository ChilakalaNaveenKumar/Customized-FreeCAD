"""draft2: AutoCAD-style drafting extras (styles, snaps, shapes, wire edits, stretch, boundary, match, tables, text,
attributes, fields, replace, purge, legend, guides) and sheet editing (sheet set, views, dims, title block,
revisions, symbols, plotting, centre lines/notes). One success and one failure check per tool at least."""
import json, os, re, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "AIBridge"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import _harness
import FreeCAD, Draft, Part
from FreeCAD import Vector
from aibridge import replay, server
loaded, failed = server.load_tools()
replay.ROOT = tempfile.mkdtemp()
from aibridge.tools import sheetpage as sp
from aibridge.tools import draft2
from aibridge import registry
bad = []
OUT = tempfile.mkdtemp(prefix="d2test")


def rpc(_t, **a):
    return server.handle_line(json.dumps({"id": 1, "tool": _t, "args": a}))["result"]


def check(c, m):
    print(ascii(("ok   " if c else "FAIL ") + m)[1:-1])
    if not c:
        bad.append(m)


def S(r):
    return r.get("summary") or "%s | %s" % (r.get("error"), r.get("hint"))


def fails(r, word=""):
    return (not r["ok"]) and word.lower() in ("%s %s" % (r.get("error"), r.get("hint"))).lower()


def O(lbl):
    h = FreeCAD.ActiveDocument.getObjectsByLabel(lbl)
    return h[0] if h else None


check("draft2" in loaded, "draft2 module loaded (failed: %s)" % list(failed))
NEW = ["annotation_style", "snap_points", "shape2d", "wire_edit", "stretch", "boundary", "match_props", "draw_table",
       "text3d", "block_attributes", "field_text", "text_replace", "purge", "legend", "guide_line", "sheet_set",
       "sheet_view", "drawing_dim", "title_block", "revision", "drawing_symbol", "print_sheet", "drawing_annotate"]
import inspect
miss = []
for n in NEW:
    t = registry.TOOLS.get(n)
    if not t or t["module"] != "aibridge.tools.draft2":
        miss.append("%s not registered here" % n)
        continue
    doc = draft2.DOCS.get(n, {})
    for a in t["args"]:
        if a not in doc:
            miss.append("%s.%s undocumented" % (n, a))
    if "example" not in doc or not doc["example"].startswith(n + " "):
        miss.append("%s example" % n)
check(not miss, "23 tools registered with full DOCS: %s" % miss[:6])

d = FreeCAD.newDocument("D2")
rpc("new_doc", name="D2")
d = FreeCAD.ActiveDocument

# ---------------------------------------------------------------- annotation_style
t1 = Draft.make_text(["BED ROOM"], FreeCAD.Placement(Vector(1000, 1000, 0), FreeCAD.Rotation()))
t2 = Draft.make_text(["MASTER BED ROOM"], FreeCAD.Placement(Vector(5000, 1000, 0), FreeCAD.Rotation()))
d.recompute()
r = rpc("annotation_style", name="Plan 1:100", text_height="2.5mm", scale="1:100", arrow="tick", precision=0, all=True)
st = json.loads(d.Meta.get("Draft_Style_Plan 1:100", "{}"))
check(r["ok"] and st.get("ScaleMultiplier", [0, 0])[1] == 100 and st["ArrowTypeEnd"][2] == "Tick",
      "style saved in the doc (Draft format): %s" % S(r))
check(r.get("applied") == 2 and abs(sp._MEM[(d.Name, t1.Name)]["size"] - 250) < 1e-6,
      "applied: text shows 250 mm on the model at 1:100")
r = rpc("annotation_style", action="list")
check(r["ok"] and "Plan 1:100" in r["styles"], "list: %s" % S(r))
r = rpc("annotation_style", name="X", arrow="banana")
check(fails(r, "tick"), "unknown arrow named with choices: %s" % S(r))
r = rpc("annotation_style", action="apply", name="Nope")
check(fails(r, "no style"), "apply unknown style fails")

# ---------------------------------------------------------------- snap_points
L1 = Draft.make_wire([Vector(0, 0, 0), Vector(4000, 0, 0)]); L1.Label = "L1"
L2 = Draft.make_wire([Vector(2000, -1000, 0), Vector(2000, 1000, 0)]); L2.Label = "L2"
d.recompute()
r = rpc("snap_points", refs="L1,L2", kinds="intersection")
check(r["ok"] and r["points"][0]["point"] == "2000,0", "intersection of the two lines: %s" % S(r))
r = rpc("snap_points", refs="L1", kinds="perpendicular,mid", from_point="1000,500")
pts = {p["kind"]: p["point"] for p in r.get("points", [])}
check(pts.get("perpendicular") == "1000,0" and pts.get("mid") == "2000,0", "perpendicular foot + midpoint: %s" % pts)
r = rpc("snap_points", refs="L1", kinds="perpendicular")
check(fails(r, "from_point"), "perpendicular without from_point: %s" % S(r))
r = rpc("snap_points", refs="L1", kinds="tangentish")
check(fails(r, "kinds"), "unknown kind lists kinds")

# ---------------------------------------------------------------- shape2d
r = rpc("shape2d", kind="polygon", at="10m,0", radius="600mm", sides=6, name="Hex")
check(r["ok"] and abs(O("Hex").Shape.Length - 3600) < 0.1, "hexagon side 600: %s" % S(r))
r = rpc("shape2d", kind="ellipse", at="12m,0", rx="1m", ry="400mm")
check(r["ok"] and abs(O("Ellipse").Shape.BoundBox.XLength - 2000) < 1, "ellipse 2 m x 0.8 m: %s" % S(r))
r = rpc("shape2d", kind="donut", at="14m,0", radius="150mm", inner="100mm")
dn = O("Donut")
check(r["ok"] and abs(dn.Shape.Area - 3.14159265 * (150 ** 2 - 100 ** 2)) < 1, "filled donut ring: %s" % S(r))
r = rpc("shape2d", kind="arc3", points="0,5m; 1m,6m; 2m,5m")
check(r["ok"] and "radius 1000 mm" in S(r).replace("1.00 m", "1000 mm"), "arc through 3 points: %s" % S(r))
r = rpc("shape2d", kind="arc3", points="0,0; 1m,0; 2m,0")
check(fails(r, "line"), "collinear arc points fail: %s" % S(r))
r = rpc("shape2d", kind="point", at="3m,3m")
check(r["ok"], "point")
r = rpc("shape2d", kind="star")
check(fails(r, "polygon"), "unknown shape kind")

# ---------------------------------------------------------------- wire_edit
a = Draft.make_wire([Vector(0, 10000, 0), Vector(3000, 10000, 0)]); a.Label = "Wa"
b = Draft.make_wire([Vector(3000, 10000, 0), Vector(3000, 13000, 0)]); b.Label = "Wb"
c = Draft.make_wire([Vector(3000, 13000, 0), Vector(0, 13000, 0)]); c.Label = "Wc"
d.recompute()
r = rpc("wire_edit", action="join", refs="Wa,Wb,Wc", name="Edge run")
er = O("Edge run")
check(r["ok"] and er is not None and len(er.Points) == 4 and O("Wa") is None, "3 lines joined: %s" % S(r))
r = rpc("wire_edit", action="split", refs="Edge run", at="3000,11000")
check(r["ok"] and len(r["made"]) == 2 and abs(sum(O(m).Shape.Length for m in r["made"]) - 9000) < 1e-3,
      "split at a point keeps the length: %s" % S(r))
r = rpc("wire_edit", action="explode", refs=(r.get("made") or ["?", "?"])[1])
check(r["ok"] and len(r["made"]) == 2, "explode into segments: %s" % S(r))
sq = Draft.make_wire([Vector(20000, 0, 0), Vector(22000, 0, 0), Vector(22000, 2000, 0), Vector(20000, 2000, 0)],
                     closed=True); sq.Label = "Sq"
d.recompute()
r = rpc("wire_edit", action="face", refs="Sq")
check(r["ok"] and abs(O("Sq").Shape.Area - 4e6) < 1, "closed outline filled: %s" % S(r))
r = rpc("wire_edit", action="bspline", refs="Hex")
check(r["ok"] and Draft.getType(O(r["id"])) == "BSpline", "polygon to smooth curve: %s" % S(r))
g1 = Draft.make_wire([Vector(0, 20000, 0), Vector(1000, 20000, 0)]); g1.Label = "G1"
g2 = Draft.make_wire([Vector(1003, 20000, 0), Vector(2000, 20000, 0)]); g2.Label = "G2"
d.recompute()
r = rpc("wire_edit", action="join", refs="G1,G2")
check(fails(r, "tolerance"), "join with a 3 mm gap fails with a hint: %s" % S(r))
r = rpc("wire_edit", action="heal", refs="G1,G2", tolerance="5mm")
check(r["ok"] and "gap" in S(r), "heal closes the gap: %s" % S(r))
r = rpc("wire_edit", action="join", refs="G1,G2")
check(r["ok"], "then join works: %s" % S(r))
r = rpc("wire_edit", action="glue", refs="L1")
check(fails(r, "join"), "unknown action")

# ---------------------------------------------------------------- stretch
pl = Draft.make_wire([Vector(30000, 0, 0), Vector(34000, 0, 0), Vector(34000, 3000, 0), Vector(30000, 3000, 0)],
                     closed=True); pl.Label = "Plan outline"
d.recompute()
r = rpc("stretch", window="33.5m,-0.5m; 35m,3.5m", offset="1m,0", refs="Plan outline")
check(r["ok"] and abs(O("Plan outline").Shape.BoundBox.XLength - 5000) < 1e-6, "right side stretched 1 m: %s" % S(r))
r = rpc("stretch", window="90m,90m; 91m,91m", offset="1m,0", refs="Plan outline")
check(fails(r, "window"), "window with no corners fails: %s" % S(r))

# ---------------------------------------------------------------- boundary
for i, (p, q) in enumerate([((40000, 0), (45000, 0)), ((45000, 0), (45000, 5000)), ((45000, 5000), (40000, 5000)),
                            ((40000, 5000), (40000, 0)), ((43000, 0), (43000, 5000))]):
    w = Draft.make_wire([Vector(p[0], p[1], 0), Vector(q[0], q[1], 0)]); w.Label = "B%d" % i
d.recompute()
r = rpc("boundary", at="41m,1m", refs="B0,B1,B2,B3,B4", name="Room A")
check(r["ok"] and abs(r["area"] - 15.0) < 1e-3, "outline of the left room 3 x 5 m: %s" % S(r))
r = rpc("boundary", at="99m,99m", refs="B0,B1,B2,B3,B4")
check(fails(r, "outside"), "point outside fails: %s" % S(r))

# ---------------------------------------------------------------- match_props
rpc("wall", points="0,30m; 4m,30m", thickness="230mm", height="3m", name="WA")
rpc("wall", points="0,35m; 4m,35m", thickness="115mm", height="2.4m", name="WB")
r = rpc("match_props", source="WA", targets="WB", props="wall")
check(r["ok"] and abs(O("WB").Width.Value - 230) < 1e-6 and abs(O("WB").Height.Value - 3000) < 1e-6,
      "wall width/height copied: %s" % S(r))
r = rpc("match_props", source="WA", targets="WB", props="smell")
check(fails(r, "props"), "unknown prop fails")

# ---------------------------------------------------------------- draw_table (model)
r = rpc("draw_table", rows="No|Room|Area; 1|Living|20 m2; 2|Kitchen|9 m2", at="50m,10m", title="AREA TABLE",
        name="Areas")
g = O("Areas")
check(r["ok"] and g is not None and sum(1 for o in g.Group if Draft.getType(o) == "Text") == 10,
      "model table: 9 cells + title: %s" % S(r))
r = rpc("draw_table", rows="[]")
check(fails(r, "rows"), "empty rows fail")

# ---------------------------------------------------------------- text3d
plate = d.addObject("Part::Box", "Nameplate"); plate.Length = 300; plate.Width = 100; plate.Height = 10
plate.Placement.Base = Vector(60000, 0, 0)
d.recompute()
r = rpc("text3d", text="AB", at="60m,0", size="80mm")
check(r["ok"] and O(r["id"]).Shape.Faces, "outline letters: %s" % S(r))
r = rpc("text3d", text="12", at="60.02m,0.02m", size="50mm", mode="engrave", depth="3mm", target="Nameplate")
eng = O(r.get("id", ""))
check(r["ok"] and eng is not None and eng.Shape.Volume < plate.Shape.Volume - 10, "engraved into the plate: %s" % S(r))
r = rpc("text3d", text="X", mode="emboss")
check(fails(r, "target"), "emboss without target fails")

# ---------------------------------------------------------------- block_attributes
dr = Draft.make_wire([Vector(70000, 0, 0), Vector(70900, 0, 0)]); dr.Label = "door leaf"
d.recompute()
rpc("block", action="save", name="DoorTag", refs="door leaf", base="70m,0", keep=False)
rpc("block", action="insert", name="DoorTag", at="80m,0")
inst = [o for o in d.Objects if o.TypeId == "App::Link"][0]
r = rpc("block_attributes", action="define", block="DoorTag", tags="MARK,TYPE")
check(r["ok"] and "MARK" in S(r), "tags defined: %s" % S(r))
r = rpc("block_attributes", action="set", instance=inst.Label, values='{"MARK": "D3", "TYPE": "Flush 900"}')
txt = [o for o in d.Objects if Draft.getType(o) == "Text" and o.Label.startswith(inst.Label)]
check(r["ok"] and inst.Attr_MARK == "D3" and any(o.Text == ["D3"] for o in txt), "values shown as text: %s" % S(r))
r = rpc("block_attributes", action="list", block="DoorTag")
check(r["ok"] and r["rows"][1][1] == "D3", "list rows: %s" % S(r))
r = rpc("block_attributes", action="set", instance=inst.Label, values='{"COLOUR": "red"}')
check(fails(r, "MARK"), "unknown tag lists the tags: %s" % S(r))

# ---------------------------------------------------------------- field_text
bx = d.addObject("Part::Box", "Room box"); bx.Length = 4000; bx.Width = 5000; bx.Height = 10
bx.Label = "Roombox"
d.recompute()
r = rpc("field_text", text="LEN {Roombox.Length:m} m", at="1m,40m", name="LenField")
f = O("LenField")
check(r["ok"] and f.Text[0].startswith("LEN 4"), "field reads: %s" % S(r))
bx.Length = 6000
d.recompute()
check(f is not None and f.Text[0].startswith("LEN 6"), "field updated with the model: %s" % (f.Text if f else None))
r = rpc("field_text", text="A {Roombox.Smell}", at="0,0")
check(fails(r, "properties"), "bad property lists properties")

# ---------------------------------------------------------------- text_replace
r = rpc("text_replace", find="BED ROOM", replace="BEDROOM", dry_run=True)
check(r["ok"] and r["count"] == 2 and t1.Text == ["BED ROOM"], "dry run counts 2: %s" % S(r))
r = rpc("text_replace", find="BED ROOM", replace="BEDROOM")
check(r["ok"] and t1.Text == ["BEDROOM"] and t2.Text == ["MASTER BEDROOM"], "replaced: %s" % S(r))
r = rpc("text_replace", find="GARAGE", replace="CARPORT")
check(fails(r, "not found"), "missing text fails")

# ---------------------------------------------------------------- purge
lay = Draft.make_layer("Unused layer")
eg = d.addObject("App::DocumentObjectGroup", "EmptyG"); eg.Label = "Empty folder"
d.recompute()
r = rpc("purge", dry_run=True)
check(r["ok"] and "Unused layer" in str(r["removed"]) and O("Empty folder") is not None, "dry run lists: %s" % S(r))
r = rpc("purge", what="layers,groups")
check(r["ok"] and O("Unused layer") is None and O("Empty folder") is None, "purged: %s" % S(r))
r = rpc("purge", what="ghosts")
check(fails(r, "layers"), "unknown purge kind")

# ---------------------------------------------------------------- legend (model)
r = rpc("legend", items="socket,switch,light,hatch:brick", at="90m,10m", name="Elec legend")
check(r["ok"] and "4 entries" in S(r), "legend on the model: %s" % S(r))
r = rpc("legend", items="socket,plasma_cannon")
check(fails(r, "symbols"), "unknown symbol lists symbols")

# ---------------------------------------------------------------- guide_line
r = rpc("guide_line", kind="xline", through="2m,0", angle="90deg")
check(r["ok"] and O(r["id"]).Shape.BoundBox.YLength > 10000, "vertical construction line: %s" % S(r))
r = rpc("guide_line", kind="offset", ref="L1", distance="1.2m")
gl = O(r.get("id", ""))
check(r["ok"] and gl is not None and abs(gl.Shape.BoundBox.YMin - 1200) < 1e-6, "parallel guide 1.2 m off: %s" % S(r))
r = rpc("guide_line", action="clear")
check(r["ok"] and O("Guides") is None, "guides cleared: %s" % S(r))
r = rpc("guide_line", action="hide")
check(fails(r, "no guides"), "hiding with no guides fails")

# ================================================================ sheets
blk = d.addObject("Part::Box", "PBlock"); blk.Length = 100; blk.Width = 50; blk.Height = 30
hole = d.addObject("Part::Cylinder", "PHole"); hole.Radius = 10; hole.Height = 40
hole.Placement.Base = Vector(50, 25, -5)
part = d.addObject("Part::Cut", "Part"); part.Base = blk; part.Tool = hole; part.Label = "Bracket"
bar = d.addObject("Part::Box", "Bar"); bar.Length = 800; bar.Width = 20; bar.Height = 30
bar.Placement.Base = Vector(0, 200, 0)
d.recompute()
r = rpc("sheet_set", action="new", name="P1 Bracket", paper="A3")
check(r["ok"] and O("P1 Bracket").Template is not None, "new blank A3 page: %s" % S(r))
r = rpc("sheet_set", action="new", name="P2 Bar", paper="A3", orientation="portrait")
check(fails(r, "portrait"), "A3 portrait has no template: %s" % S(r))
rpc("sheet_set", action="new", name="P2 Bar", paper="A3")

# ---------------------------------------------------------------- sheet_view
r = rpc("sheet_view", page="P1 Bracket", action="add", source="Bracket", direction="front", scale="1:1", at="120,180",
        name="Front")
fr = O("Front")
check(r["ok"] and fr is not None and len(fr.getVisibleEdges()) >= 4, "front view added: %s" % S(r))
r = rpc("sheet_view", page="P1 Bracket", action="add", source="Bracket", direction="top", scale="1:1", at="120,100",
        name="Top")
check(r["ok"], "top view: %s" % S(r))
r = rpc("sheet_view", page="P1 Bracket", action="move", view="Top", by="10,0")
check(r["ok"] and abs(float(O("Top").X) - 130) < 1e-6, "moved by 10 mm: %s" % S(r))
r = rpc("sheet_view", page="P1 Bracket", action="scale", view="Top", scale="1:2")
check(r["ok"] and abs(float(O("Top").Scale) - 0.5) < 1e-9, "rescaled 1:2: %s" % S(r))
rpc("sheet_view", page="P1 Bracket", action="scale", view="Top", scale="1:1")
r = rpc("sheet_view", page="P1 Bracket", action="section", view="Front", origin="50,25,15", normal="y")
sec = O(r.get("id", ""))
check(r["ok"] and sec is not None and sec.getVisibleEdges(), "section A-A: %s" % S(r))
r = rpc("sheet_view", page="P1 Bracket", action="detail", view="Front", origin="0,0,30", radius="15mm")
check(r["ok"] and "Detail" in r["id"], "detail view: %s" % S(r))
r = rpc("sheet_view", page="P2 Bar", action="add", source="Bar", direction="front", scale="1:2", name="BarFront")
w0 = float(O("BarFront").getVisibleEdges()[0].BoundBox.XLength) if r["ok"] else 0
r = rpc("sheet_view", page="P2 Bar", action="broken", view="BarFront", start="200,200,15", end="600,200,15")
bv = O(r.get("id", ""))
check(r["ok"] and bv is not None and "400 mm removed" in S(r), "broken view shortens the bar: %s" % S(r))
try:
    from PIL import Image
    png = os.path.join(OUT, "logo.png")
    Image.new("RGB", (200, 100), (200, 30, 30)).save(png)
    r = rpc("sheet_view", page="P1 Bracket", action="image", image=png, width="30mm", at="380,80")
    check(r["ok"] and "30.0 x 15.0" in S(r), "logo image keeps its aspect: %s" % S(r))
except ImportError:
    _harness.skip("logo image (no PIL)")
r = rpc("sheet_view", page="P1 Bracket", action="list")
check(r["ok"] and len(r["views"]) >= 4, "list views: %s" % S(r))
r = rpc("sheet_view", page="P1 Bracket", action="move", view="Nope", at="1,1")
check(fails(r, "views:"), "unknown view lists views: %s" % S(r))
r = rpc("sheet_view", page="P1 Bracket", action="add", source="Bracket", direction="sideways")
check(fails(r, "direction"), "bad direction")

# ---------------------------------------------------------------- drawing_dim
r = rpc("drawing_dim", view="Front", kind="horizontal")
dm = O(r.get("id", ""))
check(r["ok"] and dm is not None and abs(dm.getRawValue() - 100) < 1e-6, "overall width 100: %s" % S(r))
r = rpc("drawing_dim", view="Front", kind="vertical", tolerance="+-0.1")
dv = O(r.get("id", ""))
check(r["ok"] and abs(dv.getRawValue() - 30) < 1e-6 and dv.EqualTolerance and abs(dv.OverTolerance.Value - 0.1) < 1e-9,
      "height 30 +-0.1: %s" % ascii(S(r)))
r = rpc("drawing_dim", view="Top", kind="diameter", fit="H7")
dd = O(r.get("id", ""))
check(r["ok"] and abs(dd.getRawValue() - 20) < 1e-6 and abs(dd.OverTolerance.Value - 0.021) < 1e-9
      and abs(dd.UnderTolerance.Value) < 1e-9, "hole 20 H7 = +0.021/0: %s" % ascii(S(r)))
check(abs(draft2.iso_fit("g6", 20)[0] + 0.007) < 1e-9 and abs(draft2.iso_fit("g6", 20)[1] + 0.020) < 1e-9,
      "ISO 286 g6 at 20 mm = -0.007/-0.020")
r = rpc("drawing_dim", view="Top", kind="hole")
check(r["ok"] and "THRU" in O(r["id"]).FormatSpec, "hole callout: %s" % ascii(S(r)))
r = rpc("drawing_dim", view="Front", kind="chain")
check(r["ok"] and len(r["dims"]) >= 1, "chain dims: %s" % ascii(S(r)))
r = rpc("drawing_dim", view="Front", action="edit", dim=dm.Label, precision=1, tolerance="+0.2/-0.1")
check(r["ok"] and not dm.EqualTolerance and abs(dm.UnderTolerance.Value + 0.1) < 1e-9, "edited: %s" % ascii(S(r)))
r = rpc("drawing_dim", view="Front", action="edges")
check(r["ok"] and r["edges"][0].startswith("Edge0"), "edges listed: %s" % ascii(S(r))[:120])
r = rpc("drawing_dim", view="Front", action="list")
check(r["ok"] and len(r["dims"]) >= 3, "dims listed: %s" % ascii(S(r))[:160])
r = rpc("drawing_dim", view="BarFront broken", kind="diameter")
check(fails(r, "edge"), "diameter on a view with no circles fails: %s" % S(r))
r = rpc("drawing_dim", view="Top", kind="diameter", fit="Q9")
check(fails(r, "fit"), "unknown fit fails: %s" % S(r))
r = rpc("drawing_dim", view="Front", action="remove", dim=O(rpc("drawing_dim", view="Front", kind="length")["id"]).Label)
check(r["ok"], "remove a dim: %s" % S(r))

# ---------------------------------------------------------------- drawing_annotate
nce = len(fr.CosmeticEdges)
r = rpc("drawing_annotate", view="Front", kind="centerlines")
check(r["ok"] and len(fr.CosmeticEdges) == nce + 1, "hole axis centre line on the front view: %s" % S(r))
top = O("Top")
r = rpc("drawing_annotate", view="Top", kind="centermark")
check(r["ok"] and r["count"] == 1, "centre mark on the hole circle: %s" % S(r))
r = rpc("drawing_annotate", view="Front", kind="thread", diameter="20mm")
check(r["ok"] and "internal" in S(r), "thread marks on the hole (internal): %s" % S(r))
r = rpc("drawing_annotate", page="P1 Bracket", kind="note", text="ALL EDGES 0.5 x 45 deg", at="40,60")
check(r["ok"], "page note: %s" % S(r))
r = rpc("drawing_annotate", view="Front", kind="rich_text", text="Material: <b>S235</b>", at="40,50")
check(r["ok"], "rich text: %s" % S(r))
r = rpc("drawing_annotate", view="Front", kind="leader", to="0,0,30", at="60,230", text="SHARP CORNER")
check(r["ok"], "leader: %s" % S(r))
r = rpc("drawing_annotate", view="Front", kind="thread")
check(fails(r, "diameter"), "thread needs a diameter")

# ---------------------------------------------------------------- title_block
r = rpc("title_block", page="all", project="Villa 12", client="R. Sharma", number="A-101", date="today", sheet="auto",
        scale="1:1")
et = O("P1 Bracket").Template.EditableTexts
check(r["ok"] and et["legal_owner_1"] == "R. Sharma" and et["drawing_number"] == "A-101" and "/" in et["sheet_number"]
      and et["scale"] == "1 : 1", "fields filled on every page: %s" % S(r))
r = rpc("title_block", page="P1 Bracket")
check(r["ok"] and "drawing_number" in r["fields"], "list fields")
r = rpc("title_block", page="P1 Bracket", fields='{"colour_scheme": "x"}')
check(fails(r, "fields:"), "unknown raw field lists fields")

# ---------------------------------------------------------------- revision
r = rpc("revision", page="P1 Bracket", note="First issue")
r = rpc("revision", page="P1 Bracket", note="Hole moved", cloud="Front")
et = O("P1 Bracket").Template.EditableTexts
check(r["ok"] and et["revision_index"] == "B" and O("P1 Bracket rev B cloud") is not None, "rev B + cloud: %s" % S(r))
r = rpc("revision", page="P1 Bracket", action="list")
check(r["ok"] and [x["rev"] for x in r["revisions"]] == ["A", "B"], "log: %s" % S(r))
r = rpc("revision", page="P1 Bracket")
check(fails(r, "note"), "add without note fails")

# ---------------------------------------------------------------- drawing_symbol
r = rpc("drawing_symbol", page="P1 Bracket", kind="gdt", characteristic="position", tolerance="0.1", diameter=True,
        datums="A,B", at="200,250", to="180,240")
check(r["ok"] and "position" in S(r), "GD&T frame: %s" % ascii(S(r)))
for kw in (dict(kind="datum", letter="A", at="60,140"), dict(kind="surface", ra="1.6", at="250,200"),
           dict(kind="weld", weld="fillet", size="6mm", side="both", all_around=True, at="300,150", to="280,130"),
           dict(kind="section_marker", points="40,120; 200,120", letter="C", looking="up")):
    r = rpc("drawing_symbol", page="P1 Bracket", **kw)
    check(r["ok"], "%s symbol: %s" % (kw["kind"], ascii(S(r))))
r = rpc("drawing_symbol", page="P1 Bracket", kind="gdt", characteristic="wobble", at="10,10")
check(fails(r, "flatness"), "unknown characteristic lists them")

# ---------------------------------------------------------------- draw_table / legend on a page
r = rpc("draw_table", page="P1 Bracket", rows="ITEM|PART|QTY; 1|Bracket|2", at="250,120", title="PARTS")
check(r["ok"], "table on the page: %s" % S(r))
r = rpc("draw_table", page="P1 Bracket", rows="A|B", at="500,500")
check(fails(r, "fit"), "table off the paper fails")
r = rpc("legend", page="P1 Bracket", items="socket,light")
check(r["ok"], "legend on the page: %s" % S(r))

# ---------------------------------------------------------------- page export picks everything up
d.recompute()
svg = sp.page_svg(O("P1 Bracket"))
print("svg parts", svg.count("<path") > 20, "100" in svg, "SECTION A-A" in svg, "REVISIONS" in svg, "R. Sharma" in svg)
check(svg.count("<path") > 20 and "100" in svg and "SECTION A-A" in svg and "REVISIONS" in svg and "R. Sharma" in svg,
      "page SVG has views, dims, section caption, revision table, title block")
check("ALL EDGES" in svg and "SHARP CORNER" in svg and "Material:" in svg, "notes, leader text, rich text drawn")

# ---------------------------------------------------------------- sheet_set
r = rpc("sheet_set", action="list")
check(r["ok"] and len(r["pages"]) == 2, "list sheets: %s" % S(r))
r = rpc("sheet_set", action="renumber", order="P2 Bar,P1 Bracket", prefix="A-1")
check(r["ok"] and O("P2 Bar").Template.EditableTexts["drawing_number"] == "A-101"
      and O("P1 Bracket").Template.EditableTexts["sheet_number"] == "2 / 2", "renumbered: %s" % S(r))
r = rpc("sheet_set", action="index")
check(r["ok"] and O("Sheet index") is not None, "index page: %s" % S(r))
r = rpc("sheet_set", action="paper", pages="P2 Bar", paper="A2")
check(r["ok"] and abs(float(O("P2 Bar").Template.Width) - 594) < 1e-6
      and O("P2 Bar").Template.EditableTexts["drawing_number"] == "A-101", "P2 to A2 keeps the title block: %s" % S(r))
pdf = os.path.join(OUT, "set.pdf")
r = rpc("sheet_set", action="pdf", path=pdf)
npg = 0
if r["ok"]:
    try:
        import pypdf
        npg = len(pypdf.PdfReader(pdf).pages)
    except Exception:
        import subprocess
        out = subprocess.run(["pdfinfo", pdf], capture_output=True, text=True).stdout
        m = re.search(r"Pages:\s+(\d+)", out)
        npg = int(m.group(1)) if m else -1
check(r["ok"] and os.path.getsize(pdf) > 3000 and npg == 3, "one 3-page PDF: %s (%s pages)" % (S(r), npg))
r = rpc("sheet_set", action="dxf", path=os.path.join(OUT, "dxf"))
check(r["ok"] and len(r["files"]) == 3 and all(os.path.getsize(f) > 100 for f in r["files"]), "DXF per sheet: %s" % S(r))
r = rpc("sheet_set", action="svg", path=os.path.join(OUT, "svg"))
check(r["ok"] and len(r["files"]) == 3, "SVG per sheet")
r = rpc("sheet_set", action="burn")
check(fails(r, "renumber"), "unknown action lists actions")

# ---------------------------------------------------------------- print_sheet (never sends to a real printer here)
r = rpc("print_sheet", pages="P1 Bracket", path=os.path.join(OUT, "plot.pdf"), preview=os.path.join(OUT, "p.png"))
check(r["ok"] and os.path.exists(r["pdf"]) and os.path.getsize(r["preview"]) > 1000 and "not printed" in S(r),
      "plot PDF + preview, nothing printed: %s" % S(r))
r = rpc("print_sheet", pages="P1 Bracket", weights='{"Nope": 0.5}')
check(fails(r, "layer"), "weights for an unknown layer fail")
r = rpc("print_sheet", pages="P1 Bracket", printer="No_Such_Printer_XYZ")
check(fails(r, "printers"), "unknown printer fails before printing: %s" % S(r))

# ---------------------------------------------------------------- annotation layer weights on a group sheet page
grp = d.addObject("App::DocumentObjectGroup", "SheetG"); grp.Label = "Mini sheet"
wl = Draft.make_wire([Vector(0, 0, 0), Vector(4000, 0, 0), Vector(4000, 3000, 0)]); wl.Label = "mini wall"
grp.addObject(wl)
lw = Draft.make_layer("Walls"); lw.Group = [wl]
d.recompute()
rp = rpc("sheet_page", refs="Mini sheet")
r = rpc("print_sheet", pages=rp["pages"][0], weights='{"Walls": 0.7}', path=os.path.join(OUT, "w.pdf"))
check(r["ok"] and "pen widths" in S(r), "pen width by layer: %s" % S(r))
syms = draft2._plot_symbols(O(rp["pages"][0]), '{"Walls": 0.7}')
check(any('stroke-width="0.700"' in s for s in syms.values()), "the layer's lines plot at 0.7 mm")
_harness.summary(bad, ascii("FAILS: %s" % bad))
