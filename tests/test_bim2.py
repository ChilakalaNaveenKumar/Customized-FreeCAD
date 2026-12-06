"""bim2: push/pull, reference image, massing, bylaw + vastu checks, submission set, wall sweeps, costs, door/window
edits, footings, slab/footing rebar + BBS, ramp, lift, tanks, facade, interior elevations, flooring, contours, site,
design options, modular kitchen, interior items, wall edits/layers, phases, trusses."""
import json, os, struct, sys, tempfile, zlib
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "AIBridge"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import _harness
import FreeCAD
from aibridge import replay, server
loaded, failed = server.load_tools()
replay.ROOT = tempfile.mkdtemp()
TMP = tempfile.mkdtemp()
bad = []
def rpc(_t, **a):
    return server.handle_line(json.dumps({"id": 1, "tool": _t, "args": a}))["result"]
def check(c, m):
    print(("ok   " if c else "FAIL ") + m)
    if not c: bad.append(m)
def S(r):
    return r.get("summary") or "%s | %s" % (r.get("error"), r.get("hint"))
def G(lbl):
    return FreeCAD.ActiveDocument.getObjectsByLabel(lbl)[0]
def fails(r, word):
    return (not r["ok"]) and word.lower() in ("%s %s" % (r.get("error"), r.get("hint"))).lower()

check("bim2" in loaded and "interior" in loaded and "bimx" in loaded,
      "modules load (failed: %s)" % {k: v[-400:] for k, v in failed.items()})
from aibridge import tooldocs, registry
NEW = ["push_pull", "ref_image", "massing", "bylaw_check", "vastu_check", "submission_drawing", "wall_sweep",
       "cost_estimate", "door_window_edit", "footing", "rebar_slab_footing", "bbs", "ramp", "lift", "water_tank",
       "facade_element", "interior_elevation", "flooring_layout", "terrain_contours", "site_setup", "design_option",
       "modular_kitchen", "interior_item", "wall_edit", "wall_layers", "phase", "truss"]
for n in NEW:
    dd = tooldocs.for_tool(n)
    miss = [a for a in registry.TOOLS.get(n, {}).get("args", {}) if a not in dd]
    check(n in registry.TOOLS and "example" in dd and not miss, "%s: docs for every argument + example (missing %s)" % (n, miss))

# ================================================================== house
rpc("new_doc", name="House")
r = rpc("site_setup", location="hyderabad", true_north="0deg", plot_no="42", survey_no="118/2", owner="K Rao")
check(r["ok"] and "17.39" in r["summary"] and "plot no 42" in r["summary"], "site_setup: %s" % S(r))
check(fails(rpc("site_setup"), "nothing to set"), "site_setup with nothing refused")
check(fails(rpc("site_setup", location="atlantis"), "unknown location"), "site_setup unknown city refused")
rpc("terrain", width="12m", depth="18m")
rpc("level", name="Ground", elevation="0", height="3m")
for nm, c, w, dp in (("Living", "2m,3m", "5m", "4m"), ("Kitchen", "7m,3m", "3m", "3m"), ("Toilet", "7m,6m", "3m", "1m"),
                     ("Master bedroom", "2m,7m", "5m", "3.5m"), ("Pooja", "7m,7m", "1.5m", "1.5m"),
                     ("Kids bedroom", "8.5m,7m", "1.5m", "2m")):
    rpc("plan_room", name=nm, corner=c, width=w, depth=dp, level="Ground")
r = rpc("walls_from_plan", level="Ground")
check(r["ok"], "walls built: %s" % S(r))
d = FreeCAD.ActiveDocument
walls = [o for o in d.Objects if "PlanWall" in o.PropertiesList]
south = min(walls, key=lambda w: w.Shape.BoundBox.YMin + (0 if w.Shape.BoundBox.XLength > 3000 else 1e6))
r = rpc("window", wall=south.Label, at="4.5m,3m", width="1.5m", height="1.2m", name="W1")
check(r["ok"], "window placed: %s" % S(r))
r = rpc("door", wall=south.Label, at="3m,3m", width="1m", name="Main door")
check(r["ok"], "door placed: %s" % S(r))

r = rpc("bylaw_check")
names = {f["where"] for f in r.get("failures", [])}
check(r["ok"] and "Kids bedroom" in names and "Master bedroom" not in [f["where"] for f in r["failures"]
                                                                       if f["check"] == "habitable area"],
      "bylaw_check flags the 1.5 m wide kids bedroom, not the master: %s" % S(r))
check("Living window area 1.80 m2 (1 window)" in r["summary"], "living's 1.5x1.2 window is counted against 1/10 of its floor")
r2 = rpc("bylaw_check", rules="habitable_width:1.4m, window_ratio:0")
check(r2["ok"] and "Kids bedroom habitable width" not in r2["summary"], "rules override relaxes the width: %s" % S(r2))
check(fails(rpc("bylaw_check", rules="lounge_size:4"), "unknown rule"), "unknown rule refused")
r = rpc("bylaw_check", fsi="0.1")
check(r["ok"] and any(f["check"] == "FSI" for f in r["failures"]), "FSI limit checked when given: %s" % S(r))

r = rpc("vastu_check")
check(r["ok"] and r["grid"] == "Vastu grid" and (any(f_["item"] == "kitchen" for f_ in r["findings"]) is False or
      "kitchen" in r["summary"]), "vastu_check runs + grid: %s" % S(r))
check(r["ok"] and ("Main door" in r["summary"] or "entrance" in json.dumps(r)), "entrance judged")
check(fails(rpc("vastu_check", rules="kitchen:XX"), "unknown zone"), "vastu bad zone refused")

r = rpc("massing", setbacks="front:3m,rear:2m,side:1.5m", fsi="1.5", height="10m", name="Mass")
check(r["ok"] and r["floors"] >= 1 and abs(r["fsi"] - 1.5) < 0.02, "massing stops at FSI 1.5: %s" % S(r))
check(fails(rpc("massing", fsi="1.5", height="10m"), "setbacks"), "massing without setbacks refused")
check(fails(rpc("massing", setbacks="all:7m", height="9m"), "no buildable"), "massing setbacks too big refused")
rpc("delete", refs=json.dumps(["Mass", "Mass envelope"])) if "delete" in registry.TOOLS else None

r = rpc("wall_sweep", kind="chajja")
check(r["ok"] and r["pieces"] == 1 and G(r["id"]).Shape.BoundBox.ZMin > 2000, "chajja over W1 above the lintel: %s" % S(r))
r = rpc("wall_sweep", kind="cornice")
check(r["ok"] and abs(G(r["id"]).Shape.BoundBox.ZMax - 3000) < 5, "cornice at the wall top: %s" % S(r))
r = rpc("wall_sweep", kind="skirting", room="Living")
check(r["ok"] and G(r["id"]).Shape.BoundBox.ZLength <= 101, "skirting in Living: %s" % S(r))
check(fails(rpc("wall_sweep", kind="gargoyle"), "unknown kind"), "wall_sweep bad kind refused")

r = rpc("door_window_edit", ref="W1", kind="sliding", width="1.8m", grill=1)
check(r["ok"] and abs(G("W1").Width.Value - 1800) < 1 and "grill" in r["summary"], "window resized to sliding + grill: %s" % S(r))
r = rpc("door_window_edit", ref="Main door", flip="hinge")
check(r["ok"] and "flipped hinge" in r["summary"] and G("Main door").Shape.isValid(), "door hinge flipped: %s" % S(r))
check(fails(rpc("door_window_edit", ref="W1"), "nothing to change"), "edit with nothing refused")
check(fails(rpc("door_window_edit", ref="W1", width="40m"), "fit"), "too-wide window refused")

r = rpc("interior_item", kind="ceiling_fan", room="Living")
check(r["ok"] and abs(G(r["id"]).Placement.Base.z + 450 - 3000) < 20, "fan hangs from the 3 m ceiling: %s" % S(r))
r = rpc("interior_item", kind="pooja_unit", room="Pooja", against="east", width="900mm", depth="450mm")
check(r["ok"], "pooja unit: %s" % S(r))
for k in ("ac_indoor", "curtains", "indian_wc", "shoe_rack", "crockery_unit", "dressing_table", "loft", "swing",
          "wall_panelling", "blinds", "ac_outdoor"):
    r = rpc("interior_item", kind=k, at="-5m,-5m")
    check(r["ok"], "interior_item %s builds: %s" % (k, S(r)))
check(fails(rpc("interior_item", kind="sofa", at="0,0"), "unknown item"), "interior_item refuses plain furniture")

r = rpc("modular_kitchen", room="Kitchen", layout="L", elevation=1)
check(r["ok"] and len(r["ids"]) == 2 and "elevation" in r, "L kitchen two runs + elevation: %s" % S(r))
check(fails(rpc("modular_kitchen", room="Kitchen", layout="Z"), "unknown layout"), "bad layout refused")

r = rpc("interior_elevation", room="Toilet", walls="north,south")
check(r["ok"] and len(r["sheets"]) == 2 and "tiles" in r["summary"], "toilet elevations with tiles: %s" % S(r))
check(fails(rpc("interior_elevation", room="Toilet", walls="up"), "unknown wall"), "bad wall side refused")

r = rpc("flooring_layout", room="Living", tile="600x600mm")
fl_ = json.loads(G(r["id"]).AIFlooring) if r["ok"] else {}
check(r["ok"] and fl_.get("full", 0) + fl_.get("cut", 0) >= 55 and r["buy"] > r["full"], "living 5x4 m in 600 tiles: %s" % S(r))
r = rpc("flooring_layout", room="Master bedroom", tile="600x150mm", pattern="herringbone", border="150mm")
check(r["ok"] and r["full"] > 50, "herringbone with border: %s" % S(r))
check(fails(rpc("flooring_layout", room="Living", tile="600x250mm", pattern="herringbone"), "whole number"),
      "herringbone with odd plank refused")

r = rpc("cost_estimate", rates="concrete:7500/m3; brick:9/nos; plaster:350/m2; flooring:1200/m2; paint:180/m2; "
        "door:12000/nos; window:9000/nos; furniture:15000/nos", contingency="5%", source="test rates")
check(r["ok"] and r["total"] > 0 and "per sq ft" in r["summary"], "cost estimate priced: %s" % S(r))
check(fails(rpc("cost_estimate"), "no rates"), "estimate without rates refused")
check(fails(rpc("cost_estimate", rates="brick:9/m3"), "measured in"), "rate unit mismatch refused")

r = rpc("phase", refs=south.Label, phase="existing", plan=1)
check(r["ok"] and "existing 1" in r["summary"] and r.get("sheet"), "phase + plan: %s" % S(r))
check(fails(rpc("phase", refs=south.Label, phase="maybe"), "existing"), "bad phase refused")

r = rpc("design_option", action="create", option="A", refs="Living,Kitchen")
check(r["ok"], "option A: %s" % S(r))
r = rpc("design_option", action="create", option="B", copy_from="A")
check(r["ok"] and "copied" in r["summary"], "option B copied: %s" % S(r))
r = rpc("design_option", action="switch", option="B")
check(r["ok"] and not G("Living").Visibility, "switch hides A: %s" % S(r))
r = rpc("design_option", action="compare")
check(r["ok"] and set(r["options"]) == {"A", "B"}, "compare: %s" % S(r))
check(fails(rpc("design_option", action="switch", option="Q"), "no option"), "unknown option refused")
rpc("design_option", action="switch", option="A")

r = rpc("submission_drawing", owner="K Rao", architect="A Mehta", plot_no="42", road_width="9m")
check(r["ok"] and "Site plan" in r["sheets"] and "Submission title block" in r["sheets"] and len(r["pages"]) >= 5,
      "submission set: %s" % S(r))
check(fails(rpc("submission_drawing", owner="x", architect="y", sheets="site,poster"), "unknown sheet"),
      "submission bad sheet refused")

# ================================================================== structure
rpc("new_doc", name="Frame")
rpc("level", name="Ground", elevation="0", height="3m")
rpc("level", name="First", elevation="3m", height="3m")
rpc("column", grid="2x2", spacing="4m,4m", size="300x300mm", level="Ground")
r = rpc("footing", size="1.5m x 1.5m")
check(r["ok"] and len(r["ids"]) == 4 and len(r["beams"]) == 4, "4 footings + 4 plinth beams: %s" % S(r))
fz = G(r["ids"][0]).Shape.BoundBox
check(abs(fz.ZMin + 1500) < 1, "footing bottom 1.5 m below ground")
check(fails(rpc("footing", kind="raft"), "unknown kind"), "bad footing kind refused")
check(fails(rpc("footing", depth="300mm"), "depth"), "footing shallower than thick refused")
r = rpc("slab", outline="-0.5m,-0.5m; 4.5m,-0.5m; 4.5m,4.5m; -0.5m,4.5m", thickness="150mm", level="First", name="S1")
check(r["ok"], "slab: %s" % S(r))
r = rpc("rebar_slab_footing", host="S1", kind="slab", diameter="10mm", spacing="150mm", top=1)
check(r["ok"] and len(r["ids"]) == 4, "slab: bottom + top meshes both ways: %s" % S(r))
f1 = rpc("footing", columns="C1", kind="isolated", size="1.2m x 1.2m", name="G", plinth_beam=0)
r = rpc("rebar_slab_footing", host=f1["ids"][0], kind="footing", diameter="12mm", spacing="150mm")
check(r["ok"] and "U" in r["summary"], "footing mesh with legs: %s" % S(r))
r = rpc("rebar_slab_footing", host="S1", kind="bent", diameter="10mm", spacing="150mm")
check(r["ok"] and "cranked" in r["summary"], "cranked bars: %s" % S(r))
check(fails(rpc("rebar_slab_footing", host="S1", kind="helical"), "round column"), "helical in a slab refused")
r = rpc("cylinder", center="20m,20m,0", radius="200mm", height="3m", name="RC") if "cylinder" in registry.TOOLS else None
rr = rpc("rebar_slab_footing", host="RC", kind="helical", diameter="8mm", spacing="100mm") if r and r["ok"] else {"ok": False, "summary": "no cylinder"}
check(rr["ok"] and "helical" in rr["summary"], "helical ties in a round column: %s" % S(rr))
r = rpc("bbs")
check(r["ok"] and r["total_kg"] > 50 and os.path.exists(r["csv"]), "BBS totals: %s" % S(r))
check(fails(rpc("bbs", refs="Nothing"), "no bars"), "bbs with no matching bars refused")

r = rpc("truss", start="0,0", end="12m,0", kind="howe", pitch="20deg", count=3, spacing="3m", purlins=1, elevation="6m")
check(r["ok"] and r["members"] > 30, "howe trusses: %s" % S(r))
for k in ("king_post", "queen_post", "pratt", "fink"):
    r = rpc("truss", start="0,20m", end="9m,20m", kind=k)
    check(r["ok"], "truss %s: %s" % (k, S(r)))
check(fails(rpc("truss", start="0,0", end="0.5m,0"), "too short"), "short truss refused")

r = rpc("lift", at="2m,2m", car="1100x1400mm")
check(r["ok"] and "S1" in r["summary"] and G("S1").Subtractions, "lift shaft voids the slab: %s" % S(r))
check(fails(rpc("lift", at="9m,9m", shaft="1000x1000mm"), "too tight"), "tight shaft refused")

r = rpc("ramp", start="6m,0", rise="450mm")
check(r["ok"] and "1:12" in r["summary"] and "5.40 m" in r["summary"].replace("5,40", "5.40"), "accessible ramp: %s" % S(r))
r = rpc("ramp", start="6m,5m", rise="1.2m", kind="accessible")
check(r["ok"] and "2 flights" in r["summary"], "long ramp gets a landing: %s" % S(r))
check(fails(rpc("ramp", start="0,0", rise="450mm", kind="escalator"), "unknown kind"), "bad ramp kind refused")

r = rpc("water_tank", kind="overhead", occupants=5)
check(r["ok"] and r["litres"] == 675 and abs(G(r["id"]).Shape.BoundBox.ZMin - 3000) < 1, "OHT 675 L on the slab S1: %s" % S(r))
r = rpc("water_tank", kind="sump", occupants=5, at="-3m,-3m", connect=1)
check(r["ok"] and "pumping main" in r["summary"] and G(r["id"]).Shape.BoundBox.ZMax <= 1, "sump below ground + pipe: %s" % S(r))
r = rpc("water_tank", kind="septic", occupants=5, at="-6m,-3m")
check(r["ok"], "septic: %s" % S(r))
check(fails(rpc("water_tank", kind="rwh", at="-9m,0"), "rainfall"), "rwh without rainfall refused")
check(fails(rpc("water_tank", kind="sump", occupants=5), "at="), "sump without position refused")

# ================================================================== modelling
rpc("new_doc", name="Model")
rpc("box", corner="0,0,0", length="2m", width="1m", height="1m", name="B") if "box" in registry.TOOLS else None
r = rpc("push_pull", ref="B", face="top", distance="500mm")
check(r["ok"] and abs(G("B").Height.Value - 1500) < 1e-6, "pull box top 500: %s" % S(r))
r = rpc("push_pull", ref="B", face="west", distance="-300mm")
check(r["ok"] and abs(G("B").Length.Value - 1700) < 1e-6 and abs(G("B").Placement.Base.x - 300) < 1e-6, "push west face: %s" % S(r))
rpc("walls_from_rect", width="6m", depth="4m", name="Room")
r = rpc("push_pull", ref="Room", face="top", distance="600mm")
check(r["ok"] and abs(G("Room").Shape.BoundBox.ZMax - 3600) < 1, "wall top pulled up: %s" % S(r))
check(fails(rpc("push_pull", ref="B", face="sideways", distance="1m"), "cannot read face"), "bad face refused")
check(fails(rpc("push_pull", ref="B", face="top", distance="0"), "zero"), "zero distance refused")

r = rpc("wall_edit", action="niche", walls="Room", at="3m,0", width="900mm", height="1.2m", depth="100mm")
check(r["ok"] and "-" in r["summary"], "niche cut: %s" % S(r))
r = rpc("wall_edit", action="arch", walls="Room", at="6m,2m", width="1m", height="2.1m", sill="0")
check(r["ok"], "arched opening: %s" % S(r))
check(fails(rpc("wall_edit", action="melt", walls="Room"), "unknown action"), "bad wall_edit refused")
rpc("wall", points="10m,0; 14m,0", name="WA")
rpc("wall", points="14m,0; 18m,0", name="WB")
r = rpc("wall_edit", action="merge", walls="WA,WB")
check(r["ok"] and not FreeCAD.ActiveDocument.getObjectsByLabel("WB") and abs(G("WA").Shape.BoundBox.XLength - 8000) < 300,
      "merge WA+WB: %s" % S(r))
r = rpc("wall_edit", action="split", walls="WA", at="12m,0", name="WC")
check(r["ok"] and G("WC").Shape.BoundBox.XMin > 11900, "split WA at 12 m: %s" % S(r))

r = rpc("wall_layers", walls="WA", layers="plaster:12mm, brick:230mm, plaster:12mm", type="EXT")
check(r["ok"] and abs(G("WA").Width.Value - 254) < 1e-6, "wall layers 254 mm: %s" % S(r))
r = rpc("takeoff")
check(r["ok"] and any("Wall layer - brick" in l for l in open(r["csv"]).read().splitlines()), "takeoff lists layers")
check(fails(rpc("wall_layers", walls="WC", type="NOPE"), "saved"), "unknown wall type refused")

r = rpc("facade_element", kind="fins", wall="WC", spacing="600mm")
check(r["ok"] and r["pieces"] >= 6, "fins on WC: %s" % S(r))
for k in ("louvres", "jaali", "cladding"):
    r = rpc("facade_element", kind=k, points="20m,0; 23m,0", height="2m")
    check(r["ok"] and r["pieces"] > 2, "facade %s: %s" % (k, S(r)))
r = rpc("facade_element", kind="pergola", outline="0,10m; 4m,10m; 4m,13m; 0,13m")
check(r["ok"], "pergola: %s" % S(r))
check(fails(rpc("facade_element", kind="fins"), "wall="), "facade without a place refused")

png = os.path.join(TMP, "plan.png")
raw = b"".join(b"\x00" + b"\xff\xff\xff" * 400 for _ in range(200))
def chunk(t, b):
    return struct.pack(">I", len(b)) + t + b + struct.pack(">I", zlib.crc32(t + b) & 0xffffffff)
open(png, "wb").write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 400, 200, 8, 2, 0, 0, 0)) +
                      chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))
r = rpc("ref_image", file=png, p1="0,100", p2="400,100", distance="10m", at="0,0")
check(r["ok"] and abs(G(r["id"]).XSize.Value - 10000) < 1e-6 and abs(G(r["id"]).YSize.Value - 5000) < 1e-6,
      "ref image 400 px = 10 m: %s" % S(r))
check(fails(rpc("ref_image", file=png, scale="1:100"), "dpi"), "scale without dpi refused")
check(fails(rpc("ref_image", file="/nope.png", width="1m"), "not found"), "missing file refused")

r = rpc("terrain_contours", points="0,0,100; 30m,0,99; 30m,40m,97.5; 0,40m,98.2; 15m,20m,99.4",
        pad="10m,10m; 20m,10m; 20m,25m; 10m,25m", drape="2m,2m; 28m,38m")
check(r["ok"] and G(r["id"]).Shape.isValid() and "cut" in r["summary"], "TIN terrain with pad + path: %s" % S(r))
check(fails(rpc("terrain_contours", points="0,0,1; 1m,0,1"), "at least 3"), "two levels refused")

print("ALL OK" if not bad else "FAILS: %s" % bad)
_harness.finish(bad)
