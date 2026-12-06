"""bimx: columns, beams, curtain walls, railings, openings, shaped stairs, multi-level plans, schedules, area
statement, section at any line, site, takeoff, sun study, textures, light fixtures, render arg checks, walkthrough."""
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
def G(lbl):
    return FreeCAD.ActiveDocument.getObjectsByLabel(lbl)[0]
def fails(r, word):
    return (not r["ok"]) and word.lower() in ("%s %s" % (r.get("error"), r.get("hint"))).lower()

check("bimx" in loaded, "bimx loaded (failed: %s)" % {k: v[-300:] for k, v in failed.items() if k in ("bimx", "plan", "render")})
from aibridge.tools import bimx, render as R
from aibridge import tooldocs, registry
NEW = ["column", "beam", "curtain_wall", "railing", "opening", "stairs_shaped", "schedule", "area_statement",
       "section_cut", "terrain", "compound_wall", "site_feature", "takeoff", "sun_study", "texture", "light_fixture",
       "walkthrough"]
for n in NEW:
    dd = tooldocs.for_tool(n)
    args = [a for a in registry.TOOLS.get(n, {"args": []})["args"]]
    miss = [a for a in args if a not in dd]
    check(n in registry.TOOLS and "example" in dd and not miss, "%s: docs for every argument + example (missing %s)" % (n, miss))

# ---- multi-level plan
rpc("new_doc", name="Villa")
rpc("level", name="Ground", elevation="0", height="3m")
rpc("level", name="First", elevation="3m", height="3m")
r = rpc("plan_room", name="Living", corner="0,0", width="6m", depth="5m", level="Ground")
check(r["ok"] and "on level Ground" in r["summary"], "ground room on its level: %s" % S(r))
rpc("plan_room", name="Kitchen", corner="6m,0", width="4m", depth="5m", level="Ground")
r = rpc("plan_room", name="Penthouse", corner="0,0", width="6m", depth="5m", level="First")
check(r["ok"] and abs(G("Penthouse").Shape.BoundBox.ZMin - 3000) < 1e-6, "upper room stacks over the ground room at 3 m: %s" % S(r))
check(abs(G("Penthouse label").Placement.Base.z - 3000) < 1e-6, "its label sits on the level too")
rpc("plan_room", name="Balcony", corner="6m,0", width="2m", depth="5m", level="First")
r = rpc("plan_room", name="Study", corner="1m,1m", width="2m", depth="2m", level="First")
check(fails(r, "overlaps Penthouse"), "same-level overlap still refused: %s" % S(r))
r = rpc("plan_summary")
check(r["ok"] and set(r.get("levels", {})) == {"Ground", "First"}, "summary per level: %s" % S(r))
r = rpc("walls_from_plan")
check(r["ok"] and "2 level" in r["summary"], "walls on both levels: %s" % S(r))
ws = [o for o in FreeCAD.ActiveDocument.Objects if "PlanWall" in o.PropertiesList]
zs = sorted({round(w.Shape.BoundBox.ZMin) for w in ws})
check(zs == [0, 3000], "walls stand at each level's elevation: %s" % zs)
check(all(w in G("First").Group for w in ws if round(w.Shape.BoundBox.ZMin) == 3000), "upper walls join First")
r = rpc("walls_from_plan", level="First")
check(fails(r, "already"), "rebuild on First refused: %s" % S(r))

# ---- columns / beams
r = rpc("column", grid="3x2", spacing="5m,5m", size="230x450mm", level="Ground")
check(r["ok"] and len(r["ids"]) == 6 and r["ids"][0] == "C1", "column grid 3x2: %s" % S(r))
c1 = G("C1")
check(abs(c1.Shape.Volume - 230 * 450 * 3000) < 1 and c1.IfcType == "Column" and c1 in G("Ground").Group, "C1 size, type, level")
r = rpc("column", at="12m,8m", diameter="300mm", level="Ground")
check(r["ok"] and "300 mm dia" in r["summary"], "round column: %s" % S(r))
r = rpc("column", at="0,0", grid="2x2")
check(fails(r, "not both"), "at + grid refused: %s" % S(r))
r = rpc("beam", points="0,0; 10m,0", size="230x450mm", level="Ground")
check(r["ok"] and abs(G(r["id"]).Shape.BoundBox.ZMax - 3000) < 1e-6 and G(r["id"]).IfcType == "Beam", "beam top at slab line: %s" % S(r))
r = rpc("beam", points="0,0; 0,0")
check(fails(r, "no length"), "zero-length beam refused: %s" % S(r))

# ---- slab + openings
rpc("slab", outline="0,0; 10m,0; 10m,5m; 0,5m", thickness="150mm", level="First", name="First slab")
v0 = G("First slab").Shape.Volume
r = rpc("opening", host="First slab", kind="stair_void", at="8m,2.5m", width="1.5m", depth="3m")
check(r["ok"] and abs((v0 - G("First slab").Shape.Volume) - 1500 * 3000 * 150) < 10, "stair void cut through the slab: %s" % S(r))
r = rpc("opening", host="First slab", kind="skylight", at="3m,2.5m", width="1m")
check(r["ok"] and "glazed" in r["summary"], "skylight with glazing: %s" % S(r))
r = rpc("opening", host="First slab", at="40m,40m", width="1m")
check(fails(r, "misses"), "opening off the slab refused: %s" % S(r))
ext = [w for w in ws if round(w.Shape.BoundBox.ZMin) == 0 and w.Label.startswith("Exterior")][0]
v0 = ext.Shape.Volume
r = rpc("opening", host=ext.Label, at="3m,-100", width="2m", height="2.1m")
check(r["ok"] and ext.Shape.Volume < v0 - 2000 * 2100 * 150, "arch opening in the wall: %s" % S(r))
r = rpc("opening", host=ext.Label, kind="hole")
check(fails(r, "skylight"), "unknown opening kind lists choices: %s" % S(r))

# ---- curtain wall, railing
r = rpc("curtain_wall", points="0,-2m; 6m,-2m", height="3m", panel_width="1.5m", level="Ground")
check(r["ok"] and G(r["id"]).PanelNumber >= 4 and "glass" in r["summary"], "curtain wall: %s" % S(r))
r = rpc("curtain_wall", points="0,-3m; 6m,-3m", panel_width="100mm")
check(fails(r, "300 mm"), "tiny panels refused: %s" % S(r))
r = rpc("railing", ref="First slab", edges="0", kind="balcony")
check(r["ok"] and abs(G(r["id"]).Shape.BoundBox.ZMax - (3000 + 1050)) < 1 and len(r["ids"]) == 2, "balcony edge on the slab: %s" % S(r))
r = rpc("railing", points="0,6m; 4m,6m", kind="railing", elevation="0")
check(r["ok"] and G(r["id"]).Shape.isValid(), "railing on points: %s" % S(r))
r = rpc("railing", points="0,7m; 4m,7m", kind="parapet", elevation="6m")
check(r["ok"] and abs(G(r["id"]).Shape.BoundBox.ZMax - 7000) < 1, "parapet: %s" % S(r))
r = rpc("railing", points="0,8m; 4m,8m", kind="fence")
check(fails(r, "parapet"), "unknown railing kind refused: %s" % S(r))

# ---- shaped stairs
r = rpc("stairs_shaped", shape="L", start="20m,0", width="1m", level="Ground", steps=18)
check(r["ok"] and abs(G(r["id"]).Shape.BoundBox.ZMax - (3000 - 3000 / 18.0)) < 1, "L stairs: %s" % S(r))
r = rpc("stairs_shaped", shape="U", start="25m,0", direction="+y", width="1m", level="Ground", turn="right")
check(r["ok"] and G(r["id"]).Shape.isValid(), "U / dog-leg stairs: %s" % S(r))
r = rpc("stairs_shaped", shape="spiral", start="30m,2m", width="900mm", height="3m", steps=16)
check(r["ok"] and G(r["id"]).Shape.isValid() and "Spiral" in r["summary"], "spiral stairs: %s" % S(r))
r = rpc("stairs_shaped", shape="L", height="3m", steps=6)
check(fails(r, "steep"), "steep stairs refused: %s" % S(r))
r = rpc("stairs_shaped", shape="Z")
check(fails(r, "spiral"), "unknown shape refused: %s" % S(r))

# ---- doors/windows + schedules
gw = [w for w in ws if round(w.Shape.BoundBox.ZMin) == 0 and not w.Label.startswith("Exterior")][0]
rpc("door", wall=gw.Label, at="6m,2.5m", width="900mm")
rpc("window", wall=ext.Label, at="8m,-100", width="1.2m")
rpc("window", wall=ext.Label, at="10.1m,2.5m", width="1.2m")
r = rpc("schedule", kind="window")
check(r["ok"] and r["items"] == 2 and "W1" in r["summary"] and r["pages"], "window schedule (spreadsheet + page): %s" % S(r))
check(G(r["spreadsheet"]).get("A2") == "W1", "spreadsheet holds the marks")
r = rpc("schedule", kind="doors")
check(r["ok"] and r["items"] == 1, "door schedule: %s" % S(r))
r = rpc("schedule", kind="room")
check(r["ok"] and r["items"] == 4 and "TOTAL" in str(G(r["spreadsheet"]).get("B6")), "room schedule: %s" % S(r))
# a failing call after a Spreadsheet exists must not crash FreeCAD (1.1.4 crashes undoing a new sheet)
r = rpc("schedule", kind="stairs")
check(fails(r, "door, window or room"), "bad schedule kind refused: %s" % S(r))
r = rpc("column", at="1m,1m", size="0x0")
check(not r["ok"], "a failing mutating call after sheets exist: FreeCAD survives: %s" % S(r))
r = rpc("undo")
check(r["ok"], "undo after that still works: %s" % S(r))

# ---- area statement (no plot), then site
r = rpc("area_statement")
check(r["ok"] and set(r["levels"]) == {"Ground", "First"} and "Built-up" in r["summary"], "area statement per level: %s" % S(r))
lvl = r["levels"]
gb, gc = float(lvl["Ground"]["built_up"].split()[0]), float(lvl["Ground"]["carpet"].split()[0])
fb, fc = float(lvl["First"]["built_up"].split()[0]), float(lvl["First"]["carpet"].split()[0])
check(gb > 50.0 and 45.0 < gc < 50.0 and 25.0 < fc < 30.0 and fb > 40.0,
      "built-up incl. walls > carpet; balcony left out of First carpet: G %.2f/%.2f F %.2f/%.2f" % (gb, gc, fb, fc))
r = rpc("area_statement", fsi=1.5)
check(fails(r, "no plot"), "FSI without a plot refused: %s" % S(r))
r = rpc("terrain", plot="-3m,-6m; 15m,-6m; 15m,14m; -3m,14m", slope="2%", slope_dir="north")
check(r["ok"] and "2.0%" in r["summary"] and G("Terrain").Shape.isValid(), "sloped terrain: %s" % S(r))
r = rpc("terrain")
check(fails(r, "plot"), "terrain without a plot refused: %s" % S(r))
r = rpc("compound_wall", height="1.8m", gate_width="4m")
check(r["ok"] and len(r["ids"]) == 2 and "gate on edge" in r["summary"], "compound wall with gate: %s" % S(r))
r = rpc("compound_wall", gate_width="30m")
check(fails(r, "does not fit"), "too wide gate refused: %s" % S(r))
r = rpc("area_statement", fsi=1.5, coverage=60, setbacks="front:3m,rear:2m,side:1m")
check(r["ok"] and 0.2 < r["fsi"] < 0.4 and "setbacks" in r and len(r["setbacks"]) == 4, "FSI, coverage, setbacks: %s" % S(r))
check(any("front" in k for k in r["setbacks"]) and r["plot_area"] == "360.00 m2", "front edge from the gate, plot area")
r = rpc("area_statement", setbacks="front 3m")
check(fails(r, "front:3m"), "bad setbacks text refused: %s" % S(r))
for kind, a in (("driveway", dict(at="10m,-6m", width="3.5m", depth="6m")), ("path", dict(points="1m,-6m; 1m,-1m")),
                ("pool", dict(at="10m,8m", width="3m", depth="5m", height="1.4m")), ("lawn", dict(at="-3m,8m", width="4m", depth="5m")),
                ("tree", dict(at="-2m,12m; 0,12m")), ("parking", dict(at="-3m,-6m", count=2))):
    r = rpc("site_feature", kind=kind, **a)
    check(r["ok"] and all(G(i).Shape.isValid() for i in r["ids"]), "site %s: %s" % (kind, S(r)))
check(G("Terrain").Subtractions, "pool dug into the terrain")
r = rpc("site_feature", kind="helipad", at="0,0", width="1m", depth="1m")
check(fails(r, "driveway"), "unknown site feature refused: %s" % S(r))

# ---- section at any line
r = rpc("section_cut", start="-2m,2m", end="14m,2m", name="B-B")
check(r["ok"] and r["cut_faces"] >= 2 and r["pages"], "section B-B: %s" % S(r))
r = rpc("section_cut", start="-2m,2m", end="-2m,2.01m")
check(fails(r, "too close"), "short cut line refused: %s" % S(r))
r = rpc("section_cut", start="100m,100m", end="120m,100m", name="Z-Z")
check(fails(r, "misses"), "cut line away from the building refused: %s" % S(r))

# ---- takeoff
r = rpc("takeoff", csv_path=os.path.join(replay.ROOT, "boq.csv"))
rows = list(open(os.path.join(replay.ROOT, "boq.csv"))) if r["ok"] else []
check(r["ok"] and "concrete" in r["summary"] and "bricks" in r["summary"], "takeoff summary: %s" % S(r))
txt = "".join(rows)
check("Concrete - Columns" in txt and "Concrete - Beams" in txt and "Concrete - Slabs" in txt and "Windows" in txt
      and "Tiles" in txt, "CSV has concrete by element, openings, tiles")
r = rpc("takeoff", brick="axb")
check(not r["ok"], "bad brick size refused: %s" % S(r))

# ---- sun, texture, lights
r = rpc("sun_study", location="Delhi", date="2026-06-21", time="12:20")
check(r["ok"] and r["positions"][0]["altitude"] > 80, "Delhi midsummer noon sun high: %s" % S(r))
r = rpc("sun_study", location="Hyderabad", date="winter", time="7:30,12:00,17:00")
alt = [p["altitude"] for p in r.get("positions", [])]
check(r["ok"] and alt[1] > alt[0] and alt[1] > alt[2] and 40 < alt[1] < 60, "winter day arc: %s" % alt)
az = r["positions"][0]["azimuth"]
check(100 < az < 130, "winter morning sun in the south-east (az %.0f)" % az)
check(json.loads(FreeCAD.ActiveDocument.Meta["AISun"])["time"] == "12:00", "middle time saved for renders")
r = rpc("sun_study", location="Atlantis")
check(fails(r, "lat,lon"), "unknown place refused: %s" % S(r))
r = rpc("texture", refs="Terrain", image="grass", size="2m")
p = r.get("image", "")
check(r["ok"] and os.path.exists(p) and open(p, "rb").read(8) == b"\x89PNG\r\n\x1a\n", "built-in grass texture PNG: %s" % S(r))
r = rpc("texture", refs=ext.Label, image="/nope/brick.jpg")
check(fails(r, "no image file"), "missing image refused: %s" % S(r))
r = rpc("light_fixture", kind="downlight", room="Living", watts=12)
check(r["ok"] and len(r["ids"]) >= 4, "downlight grid in Living: %s" % S(r))
r = rpc("light_fixture", kind="pendant", room="Penthouse")
check(r["ok"] and G(r["id"]).AILightPoint.z > 3000, "pendant on the upper level: %s" % S(r))
r = rpc("light_fixture", kind="chandelier", at="1m,1m")
check(fails(r, "downlight"), "unknown fixture refused: %s" % S(r))
d = FreeCAD.ActiveDocument
L = R._lights(d, False)
check(len([x for x in L if x["kind"] == "downlight"]) >= 4 and any(x["kind"] == "pendant" for x in L), "fixtures become Blender lights")
tx = R._textures(d)
check(any(v["path"].endswith("grass.png") for v in tx.values()), "textures go to Blender")
sun = R._sun(d)
check(sun and sun["el"] > 0, "saved sun is used by renders")

# ---- render argument checks (coordinator review)
r = rpc("render", quality="ultra")
check(fails(r, "draft"), "render quality validated: %s" % S(r))
r = rpc("render", size="big")
check(fails(r, "size"), "render size validated: %s" % S(r))
r = rpc("render", size="1200")
check(fails(r, "FreeCAD window") and R._parse_size("1200") == (1200, 800), "one number = width, 3:2: %s" % S(r))
r = rpc("render", location="Mumbai", date="summer", time="25:00")
check(fails(r, "time"), "bad render time refused: %s" % S(r))
r = rpc("blender_live", view="sideways")
check(fails(r, "dollhouse"), "blender_live view validated: %s" % S(r))

# ---- reflected ceiling plan fixtures light the render
rpc("new_doc", name="Rcp")
rpc("plan_room", name="Living", corner="0,0", width="7m", depth="5m")
rpc("plan_room", name="Bedroom", corner="7m,0", width="4m", depth="5m")
rpc("drawing_set", sheets="ceiling")
L = R._lights(FreeCAD.ActiveDocument, False)
check(L and all(-0.1 < x["pos"][0] < 11.1 and -0.1 < x["pos"][1] < 5.1 for x in L) and any(x["kind"] == "fan" for x in L),
      "ceiling-plan fixtures mapped back onto the rooms (%d lights)" % len(L))

# ---- walkthrough (tiny 2-frame EEVEE render)
rpc("new_doc", name="Walk")
rpc("plan_room", name="Hall", corner="0,0", width="4m", depth="4m")
rpc("plan_room", name="Bed", corner="4m,0", width="4m", depth="4m")
rpc("walls_from_plan", height="2.8m")
wi = [o for o in FreeCAD.ActiveDocument.Objects if "PlanWall" in o.PropertiesList and not o.Label.startswith("Exterior")][0]
rpc("door", wall=wi.Label, at="4m,2m")
path, names = bimx.walk_path(FreeCAD.ActiveDocument, "Hall,Bed")
check(len(path) == 3 and abs(path[1].x - 4000) < 200 and abs(path[0].z - 1600) < 1, "path passes the door: %s" % [(round(p.x), round(p.y)) for p in path])
cams = R.camera_track(path, 5)
check(len(cams) == 5 and cams[0]["target"][0] > cams[0]["pos"][0], "camera keys look along the path")
rpc("texture", refs=wi.Label, image="brick", size="600mm")
out = os.path.join(replay.ROOT, "walk.mp4")
r = rpc("walkthrough", rooms="Hall,Bed", frames=2, size="96x54", samples=1, out=out, show=False)
check(r["ok"] and os.path.exists(out) and os.path.getsize(out) > 500, "2-frame MP4 rendered: %s" % S(r))
r = rpc("walkthrough", rooms="Hall,Garage", frames=2)
check(fails(r, "no room Garage"), "unknown room refused: %s" % S(r))

print("ALL OK" if not bad else "FAILS: %s" % bad)
_harness.finish(bad)
