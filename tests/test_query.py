"""query tools on a real 3-level house built by our tools: levels, where, relation, objects_at, room_summary,
compare_levels, describe - read-only, answers in the document's units, failures give hints."""
import json, os, sys, tempfile, time
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "AIBridge"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import _harness
import FreeCAD
from aibridge import replay, server, registry
server.load_tools()
replay.ROOT = tempfile.mkdtemp()
bad = []
SHOW = os.environ.get("QUERY_SHOW")
def rpc(_t, **a):
    r = server.handle_line(json.dumps({"id": 1, "tool": _t, "args": a}))["result"]
    if SHOW:
        print("EXAMPLE %s %s -> %s" % (_t, a, json.dumps(r)[:1800]))
    return r
def check(c, m):
    print(("ok   " if c else "FAIL ") + m)
    if not c: bad.append(m)
def S(r):
    return r.get("summary") or "%s | %s" % (r.get("error"), r.get("hint"))
def must(r, what):
    if not r.get("ok"):
        print("FAIL setup %s: %s" % (what, S(r))); bad.append(what)
    return r

for t in ("levels", "where", "relation", "objects_at", "room_summary", "compare_levels", "describe"):
    check(t in registry.TOOLS and registry.TOOLS[t]["mutates"] is False, "%s registered read-only" % t)
from aibridge.tools import query
for t, spec in query.DOCS.items():
    args = [a for a in registry.TOOLS[t]["args"]]
    check(all(a in spec for a in args) and spec.get("example", "").startswith(t), "%s DOCS explain every arg + example" % t)

r = rpc("levels")
check(not r["ok"] and "new_doc" in (r.get("hint") or ""), "no document: %s" % S(r))

rpc("new_doc", name="QueryHouse")
rpc("units", system="imperial")
r = rpc("levels")
check(r["ok"] and r["count"] == 0 and "No levels" in S(r), "no levels yet: %s" % S(r))
must(rpc("level", name="Ground Floor", elevation="0ft", height="10ft"), "level G")
must(rpc("level", name="First Floor", elevation="10ft", height="10ft"), "level F")
must(rpc("level", name="Second Floor", elevation="20ft", height="9ft"), "level S")
plan = [("Living", "0,0", "16ft", "14ft"), ("Bedroom", "16ft,0", "12ft", "14ft"),
        ("Kitchen", "0,14ft", "12ft", "10ft"), ("Stair hall", "12ft,14ft", "16ft", "10ft")]
for lv, p in (("Ground Floor", ""), ("First Floor", "FF ")):
    for n, c, w, dp in plan:
        must(rpc("plan_room", name=p + n, corner=c, width=w, depth=dp, level=lv), "room " + p + n)
must(rpc("plan_room", name="SF Study", corner="0,0", width="16ft", depth="24ft", level="Second Floor"), "SF study")
must(rpc("plan_room", name="SF Stair hall", corner="16ft,0", width="12ft", depth="24ft", level="Second Floor"), "SF hall")
must(rpc("walls_from_plan", thickness="4.5in", exterior_thickness="9in"), "walls")
must(rpc("door", wall="Exterior wall", at="6ft,0", width="3ft", height="7ft", name="Main door"), "main door")
must(rpc("window", wall="Exterior wall", at="22ft,0", width="5ft", height="4ft", sill="3ft", name="W1"), "W1")
must(rpc("door", wall="Wall Bedroom-Living", at="16ft,7ft", width="2ft 8in", height="7ft", name="Bed door"), "bed door")
must(rpc("window", wall="Exterior wall 2", at="22ft,0", width="4ft", height="4ft", sill="2ft 6in", name="FF W1"), "FF W1")
must(rpc("window", wall="Exterior wall 2", at="6ft,0", width="5ft", height="4ft", sill="2ft 6in", name="FF W2"), "FF W2")
must(rpc("stairs_shaped", shape="L", start="14ft,16ft", direction="+x", width="3ft", level="Ground Floor",
         name="Stair G-1"), "stair G")
must(rpc("stairs_shaped", shape="L", start="14ft,16ft", direction="+x", width="3ft 6in", level="First Floor",
         name="Stair 1-2"), "stair F")
must(rpc("slab", ref="Exterior wall", thickness="6in", level="First Floor", name="FF slab"), "slab")
must(rpc("furniture", kind="bed", room="Bedroom", against="north", name="Bed"), "bed")
must(rpc("furniture", kind="sofa", room="Living", against="south", name="Sofa"), "sofa")
must(rpc("furniture", kind="bed", room="FF Bedroom", against="north", elevation="10ft", name="FF Bed"), "FF bed")
d = FreeCAD.ActiveDocument
n_before, undo_before = len(d.Objects), d.UndoCount

# ---- levels
r = rpc("levels")
check(r["ok"] and r["count"] == 3 and [x["level"] for x in r["levels"]] == ["Ground Floor", "First Floor", "Second Floor"],
      "levels in order: %s" % S(r))
g = r["levels"][0]
check(g["elevation"] == '0"' and g["height"] == "10'-0\"" and g["floor_to_floor"] == "10'-0\"", "feet-inch heights: %s" % g)
check(g["counts"].get("Wall") == 4 and g["counts"].get("Door") == 2 and g["counts"].get("Window") == 1 and
      g["counts"].get("Stairs") == 1 and g["counts"].get("Room") == 4 and g["counts"].get("Furniture") == 2,
      "ground floor counts by kind: %s" % g["counts"])
f = r["levels"][1]
check(f["counts"].get("Furniture") == 1 and f["counts"].get("Window") == 2 and f["counts"].get("Slab") == 1,
      "first floor: raised bed, 2 windows, the slab: %s" % f["counts"])
check(r["levels"][2]["height"] == "9'-0\"" and "floor_to_floor" not in r["levels"][2] and "Study" not in
      str(r["levels"][1].get("rooms")), "top level height, rooms kept per level")
r2 = rpc("levels", detail="full", limit=5)
check(r2["ok"] and len(r2["levels"][0]["objects"]) == 5, "detail=full lists objects, capped by limit")
r2 = rpc("levels", detail="everything")
check(not r2["ok"] and "summary or full" in S(r2), "bad detail refused: %s" % S(r2))

# ---- where
r = rpc("where", refs="W1")
w = r["objects"][0] if r["ok"] else {}
check(r["ok"] and w["level"] == "Ground Floor" and w["height"].startswith("sill 3'-0\" above Ground Floor") and
      "head 7'-0\"" in w["height"], "window sill above its floor: %s" % S(r))
check(w.get("wall") == "Exterior wall" and w.get("rooms") == ["Bedroom"] and w.get("faces") == "south",
      "window wall, room, facing: %s" % w)
r = rpc("where", refs="FF W1")
check(r["ok"] and "sill 2'-6\" above First Floor" in r["objects"][0]["height"], "upper window measured from its own "
      "floor: %s" % S(r))
r = rpc("where", refs="Bed door")
check(r["ok"] and sorted(r["objects"][0].get("rooms", [])) == ["Bedroom", "Living"] and "between" in S(r),
      "interior door between two rooms: %s" % S(r))
r = rpc("where", refs="Bed, FF Bed", limit=2)
b0, b1 = (r["objects"] + [{}, {}])[:2] if r["ok"] else ({}, {})
check(r["ok"] and b0.get("room") == "Bedroom" and b0["level"] == "Ground Floor" and b1.get("room") == "FF Bedroom"
      and b1["level"] == "First Floor", "beds: room and level each: %s" % S(r))
check(b0.get("walls") and len(b0["walls"]) == 2 and b0["walls"][0]["id"] == "Wall Bedroom-Kitchen-Living-Stair hall" and
      b0.get("openings"), "nearest walls with distances, openings: %s" % b0.get("walls"))
check("base at the floor of Ground Floor" in b0.get("height", ""), "bed stands on the floor: %s" % b0.get("height"))
r = rpc("where", refs="Nowhere")
check(not r["ok"] and "existing" in S(r), "unknown label: %s" % S(r))

# ---- relation
r = rpc("relation", a="FF Bed", b="Bed")
check(r["ok"] and r.get("above") is True and "directly above" in S(r) and r["axes"]["z"].get("gap"),
      "upper bed is directly above the lower one: %s" % S(r))
check("west edges" in r["aligned"] and "south edges" in r["aligned"], "same plan position -> aligned edges: %s" % r["aligned"])
r = rpc("relation", a="Bed", b="Bedroom")
check(r["ok"] and "is in room Bedroom" in S(r), "object in a room: %s" % S(r))
r = rpc("relation", a="Sofa", b="Bed")
check(r["ok"] and r["state"] == "separate" and r["axes"]["x"].get("gap") and r["axes"]["x"]["a_is"] == "west",
      "gap with direction words: %s" % S(r))
r = rpc("relation", a="Stair G-1", b="First Floor")
check(r["ok"] and "z" in r["axes"], "stairs vs a whole level (group): %s" % S(r))
r = rpc("relation", a="Bed door", b="Wall Bedroom-Living")
check(r["ok"] and r["state"] != "separate" and "lies within" in S(r), "door inside its wall: %s" % S(r))
r = rpc("relation", a="Bed", b="Bed")
check(not r["ok"] and "same" in S(r), "same thing twice refused: %s" % S(r))
r = rpc("relation", a="Bed", b="Ghost")
check(not r["ok"], "unknown b: %s" % S(r))

# ---- objects_at
r = rpc("objects_at", at="15ft,18ft", level="Ground Floor")
bk = r.get("by_kind", {})
check(r["ok"] and "Stair G-1" in bk.get("Stairs", []) and "Stair hall" in bk.get("Room", []) and "Stair 1-2" not in
      str(bk), "point on a level -> stairs + room, not the upper stair: %s" % S(r))
r = rpc("objects_at", at="15ft,18ft,12ft")
check(r["ok"] and "Stair 1-2" in str(r["by_kind"]) and "Stair G-1" not in str(r["by_kind"]), "z picks the level: %s" % S(r))
r = rpc("objects_at", room="Bedroom")
bk = r.get("by_kind", {})
check(r["ok"] and bk.get("Furniture") == ["Bed"] and "W1 (edge)" in bk.get("Window", []) and
      "Bed door (edge)" in bk.get("Door", []) and len(bk.get("Wall", [])) >= 2, "room contents + edge walls/openings: %s" % S(r))
r = rpc("objects_at", region="0,0; 16ft,14ft", level="Ground Floor", kind="furniture")
check(r["ok"] and r["by_kind"].get("Furniture") == ["Sofa"], "region + kind filter: %s" % S(r))
r = rpc("objects_at", at="1ft,1ft", room="Living")
check(not r["ok"] and "exactly one" in S(r), "two places refused: %s" % S(r))
r = rpc("objects_at", at="1ft,1ft", level="Basement")
check(not r["ok"] and "Ground Floor" in (r.get("hint") or ""), "unknown level lists levels: %s" % S(r))

# ---- room_summary
r = rpc("room_summary", room="Bedroom")
check(r["ok"] and r["level"] == "Ground Floor" and r["area"] == "168.0 ft2" and r["size"] == "12'-0\" x 14'-0\"",
      "area/size in feet: %s" % S(r))
ops = {o["id"]: o for o in r.get("openings", [])}
check(ops.get("W1", {}).get("side") == "south" and ops["W1"]["to"] == "outside" and ops["W1"].get("sill") == "3'-0\""
      and ops["W1"]["size"] == "5'-0\" x 4'-0\"", "window with side, size, sill: %s" % ops.get("W1"))
check(ops.get("Bed door", {}).get("to") == "Living" and ops["Bed door"]["side"] == "west", "door to the next room: %s"
      % ops.get("Bed door"))
check(r.get("furniture") and r["furniture"][0].startswith("Bed (bed"), "furniture listed: %s" % r.get("furniture"))
check("clear_area" in r and "underside of FF slab" in r.get("ceiling", ""), "clear area and ceiling from the slab "
      "above: %s / %s" % (r.get("clear_area"), r.get("ceiling")))
chk = {c["check"]: c for c in r.get("checks", [])}
check(chk.get("area", {}).get("ok") is True and "window area" in chk and chk["window area"]["ok"] is True,
      "NBC checks run: %s" % r.get("checks"))
r = rpc("room_summary", room="Kitchen", rules="none")
check(r["ok"] and "checks" not in r and r.get("openings") == [], "rules=none skips checks; no openings: %s" % S(r))
r = rpc("room_summary", room="Kitchen", rules="kitchen_area=20")
check(r["ok"] and any(c["check"] == "area" and not c["ok"] for c in r.get("checks", [])) and "FAIL" in S(r),
      "override rule fails the kitchen: %s" % S(r))
r = rpc("room_summary", room="Garage")
check(not r["ok"] and "Bedroom" in (r.get("hint") or ""), "unknown room lists rooms: %s" % S(r))
r = rpc("room_summary", room="Stair")
check(not r["ok"] and "several" in S(r), "ambiguous name refused: %s" % S(r))

# ---- compare_levels
r = rpc("compare_levels", kind="stairs")
diffs = " ".join(r.get("differences", []))
check(r["ok"] and "stair width" in diffs and "3'-0\"" in diffs and "3'-6\"" in diffs, "stair width differs: %s" % S(r))
check(any(s.startswith("stair tread") for s in r.get("same", [])) or "stair tread" in diffs, "tread compared")
check("stairs: Ground Floor 1; First Floor 1; Second Floor 0" in diffs and "stair riser" not in diffs,
      "missing stair only in the count; riser the same where there are stairs: %s" % diffs)
r = rpc("compare_levels", kind="windows", levels="Ground Floor, First Floor")
check(r["ok"] and any(x.startswith("windows:") for x in r["differences"]) and any(
    x.startswith("window sills") for x in r["differences"]), "window count + sill differ: %s" % S(r))
r = rpc("compare_levels", kind="walls", levels="Ground Floor, First Floor")
check(r["ok"] and any(x.startswith("wall height") for x in r["same"]), "same wall height: %s" % S(r))
r = rpc("compare_levels", kind="pipes")
check(not r["ok"] and "stairs" in (r.get("hint") or ""), "unknown kind: %s" % S(r))
r = rpc("compare_levels", levels="Ground Floor")
check(not r["ok"] and "at least 2" in S(r), "one level refused: %s" % S(r))

# ---- describe
r = rpc("describe", ref="Exterior wall")
props = {p["name"]: p for p in r.get("properties", [])}
check(r["ok"] and r["type"] == "Arch::Wall" and r["level"] == "Ground Floor", "wall type from the knowledge DB: %s" % S(r))
check(props.get("Align", {}).get("allowed") == ["Left", "Right", "Center"] and props["Align"].get("doc"),
      "enum allowed values + doc: %s" % props.get("Align"))
check(props.get("Width", {}).get("value") == "9\"" and props["Width"].get("unit") == "length" and
      props["Width"].get("effect", "").startswith("shape"), "width in inches, shape input: %s" % props.get("Width"))
names = [p["name"] for p in r["properties"]]
check(names.index("Width") < names.index("Material") and props["Material"].get("from") == "Arch::Component",
      "own properties before inherited ones")
check("wall_edit" in r["tools"]["create"] and any(x.startswith("stretch") for x in r["tools"]["edit"]) and
      "set_prop" in r["tools"]["generic"], "tools that create/edit it: %s" % r.get("tools"))
r = rpc("describe", ref="Stair G-1")
props = {p["name"]: p for p in r.get("properties", [])}
check(r["ok"] and props.get("AIRiser", {}).get("from") == "added by a tool" and "AIBimx" not in props and
      r.get("tags", {}).get("AIBimx") == "stairs", "stair: AI dimensions shown: %s" % S(r))
check("stairs_shaped shape=L" in r.get("made_by", ""), "made_by names the timeline step: %s" % r.get("made_by"))
r = rpc("describe", ref="Bed")
check(r["ok"] and r["type"] == "App::Part" and "furniture kind=bed" in r.get("made_by", "") and
      "furniture" in r["tools"]["create"], "furniture: made_by its call: %s" % S(r))
r = rpc("describe", ref="W1", prop="height")
check(r["ok"] and r["property"]["name"] == "Height" and r["property"]["value"] == "4'-0\"" and
      "scale" in r["property"].get("edited_by", []), "one property explained: %s" % S(r))
r = rpc("describe", ref="W1", prop="Colour")
check(not r["ok"] and "Width" in (r.get("hint") or ""), "unknown property lists properties: %s" % S(r))
r = rpc("describe", ref="Exterior wall", detail="full", limit=400)
check(r["ok"] and len(r["properties"]) > 30, "detail=full gives every property: %d" % len(r.get("properties", [])))

# ---- read-only, quick on a bigger model
check(len(d.Objects) == n_before and d.UndoCount == undo_before, "nothing changed, no undo steps")
from aibridge.tools import query as q
t0 = time.time()
lv_, items_ = q._snapshot(d)
check(time.time() - t0 < 2.0, "snapshot of %d objects in %.2f s" % (len(d.Objects), time.time() - t0))
import Part
grp = d.addObject("App::DocumentObjectGroup", "Clutter")
for i in range(1200):
    b = d.addObject("Part::Feature", "Clutter")
    b.Shape = Part.makeBox(100, 100, 100, FreeCAD.Vector(30000 + (i % 40) * 200, (i // 40) * 200, 0))
    grp.addObject(b)
d.recompute()
for t, a in (("levels", {}), ("where", {"refs": "Bed"}), ("objects_at", {"at": "15ft,18ft"}),
             ("room_summary", {"room": "Bedroom"}), ("compare_levels", {}), ("relation", {"a": "Bed", "b": "Sofa"}),
             ("describe", {"ref": "Exterior wall"})):
    r = rpc(t, **a)
    check(r["ok"] and r["ms"] < 4000, "%s on %d objects: %d ms" % (t, len(d.Objects), r.get("ms", -1)))
check(len(json.dumps(rpc("levels"))) < 6000, "levels output stays compact with 1200 extra solids")
print("ALL OK" if not bad else "FAILS: %s" % bad)
_harness.finish(bad)
