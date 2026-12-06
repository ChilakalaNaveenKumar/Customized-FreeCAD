"""plan tools: rooms/labels/areas (feet + metric), overlaps refused, summary, show/hide, walls_from_plan dedupe."""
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
def walls():
    return [o for o in FreeCAD.ActiveDocument.Objects if o.TypeId.startswith("Part::FeaturePython") and "PlanWall" in o.PropertiesList]
def no_overlaps(ws):
    worst = 0.0
    for i in range(len(ws)):
        for j in range(i + 1, len(ws)):
            worst = max(worst, ws[i].Shape.common(ws[j].Shape).Volume)
    return worst

check("plan" in loaded, "plan module loaded (failed: %s)" % list(failed))
h = rpc("help", tool="walls_from_plan")
check(h["ok"] and "exterior_thickness" in h.get("meaning", {}), "help has argument meanings")

# ---- feet: 3 rooms, one long shared edge spanning two rooms
rpc("new_doc", name="PlanFt")
r = rpc("plan_room", name="Living", corner="0,0", width="16ft", depth="14ft")
check(r["ok"] and r["area"] == "224 sq ft", "living area: %s" % S(r))
r = rpc("plan_room", name="Kitchen", corner="16ft,0", width="12ft", depth="14ft")
check(r["ok"] and r["size"] == "12'-0\" x 14'-0\"" and r["area"] == "168 sq ft", "kitchen size/area in feet: %s" % S(r))
txt = G("Kitchen label").Text
check(txt == ["Kitchen", "12'-0\" x 14'-0\"", "168 sq ft"], "kitchen label text: %s" % txt)
lp = G("Kitchen label").Placement.Base
check(abs(lp.x - 22 * 304.8) < 1 and abs(lp.y - 7 * 304.8) < 1, "label at the centroid")
r = rpc("plan_room", name="Bedroom", polygon="0,14ft; 28ft,14ft; 28ft,26ft; 0,26ft")
check(r["ok"] and r["area"] == "336 sq ft", "polygon room: %s" % S(r))
g = G("Floor plan")
check(g.TypeId == "App::DocumentObjectGroup" and len(g.Group) == 6, "rooms + labels in Floor plan group (%d)" % len(g.Group))

r = rpc("plan_room", name="Den", corner="10ft,10ft", width="10ft", depth="10ft")
check(not r["ok"] and "overlaps" in r["error"] and "adjust the polygon" in r["hint"], "overlap refused: %s" % S(r))
r = rpc("plan_room", name="Bow", polygon="40ft,0; 50ft,10ft; 50ft,0; 40ft,10ft")
check(not r["ok"] and "crosses itself" in r["error"], "self-intersecting refused: %s" % S(r))
check(not FreeCAD.ActiveDocument.getObjectsByLabel("Den") and not FreeCAD.ActiveDocument.getObjectsByLabel("Bow"), "refused rooms left nothing")

r = rpc("plan_dimension", start="0,0", end="28ft,0", offset="-3ft")
check(r["ok"] and r["length"] == "28'-0\"" and G(r["id"]) in g.Group, "dimension: %s" % S(r))
r = rpc("plan_text", text="North\\nentry", at="10ft,27ft")
check(r["ok"] and G(r["id"]).Text == ["North", "entry"], "text: %s" % S(r))

r = rpc("plan_summary")
check(r["ok"] and r["total"] == "728 sq ft" and r["footprint"] == "28'-0\" x 26'-0\"" and not r["gaps"] and not r["overlaps"],
      "summary: %s" % S(r))

r = rpc("walls_from_plan", height="9ft", thickness="4in", exterior_thickness="6in")
ws = walls()
check(r["ok"] and len(r["exterior"]) == 1 and len(r["interior"]) == 2 and len(ws) == 3, "3 rooms -> 1 exterior + 2 interior walls: %s" % S(r))
check(all(w.Shape.isValid() and w.Shape.Solids for w in ws), "walls valid solids")
ov = no_overlaps(ws)
check(ov < 1e3, "no overlapping wall solids (worst %.1f mm3)" % ov)
ext = G(r["exterior"][0]).Shape.BoundBox
check(abs(ext.XLength - 29 * 304.8) < 1 and abs(ext.YLength - 27 * 304.8) < 1, "exterior outside the outline: %.0f x %.0f" % (ext.XLength, ext.YLength))
lens = sorted(round(G(n).Shape.BoundBox.XLength + G(n).Shape.BoundBox.YLength - 4 * 25.4) for n in r["interior"])
check(abs(lens[0] - 14 * 304.8 + 2 * 25.4) < 2 and abs(lens[1] - 28 * 304.8) < 2, "long shared edge is ONE 28' wall, short one trimmed at the T: %s" % lens)
check(abs(ws[0].Shape.BoundBox.ZLength - 9 * 304.8) < 1, "height 9'")
r2 = rpc("walls_from_plan", height="9ft")
check(not r2["ok"] and "already" in r2["error"], "second build refused: %s" % S(r2))

r = rpc("hide", refs="Floor plan")
check(r["ok"] and not g.Visibility and not any(o.Visibility for o in g.Group), "hide group: %s" % S(r))
r = rpc("show", refs="Floor plan")
check(r["ok"] and g.Visibility and all(o.Visibility for o in g.Group), "show group: %s" % S(r))
r = rpc("hide", refs='["Kitchen", "Living"]')
check(r["ok"] and not G("Kitchen").Visibility and G("Bedroom").Visibility, "hide list: %s" % S(r))
r = rpc("hide", refs="Nope")
check(not r["ok"], "hide unknown refused: %s" % S(r))

uc = FreeCAD.ActiveDocument.UndoCount
rpc("hide", refs="Floor plan")
check(FreeCAD.ActiveDocument.UndoCount == uc, "hide adds no undo step")
r = rpc("undo")
check(r["ok"] and not walls(), "undo removes walls_from_plan in one step: %s" % S(r))
r = rpc("walls_from_plan", height="9ft", thickness="4in", exterior_thickness="6in")
check(r["ok"] and len(walls()) == 3, "rebuild after undo: %s" % S(r))

# ---- metric: T junction where interior walls do not merge, plus a level
rpc("new_doc", name="PlanM")
rpc("level", name="Ground", elevation="0m", height="2.7m")
r = rpc("plan_room", name="A", corner="0,0", width="4m", depth="5m")
check(r["ok"] and r["area"] == "20.0 m2" and r["size"] == "4.00 m x 5.00 m", "metric area/size: %s" % S(r))
check(G("A label").Text == ["A", "4.00 m x 5.00 m", "20.0 m\u00b2"], "metric label with the squared sign: %a" % G("A label").Text)
r = rpc("plan_room", name="B", corner="4m,0", width="4m", depth="3m")
r = rpc("plan_room", name="C", polygon="4005mm,3m; 8m,3m; 8m,5m; 4m,5m")
check(r["ok"] and "snapped" in r["summary"], "near corner snapped: %s" % S(r))
r = rpc("walls_from_plan", level="Ground")
ws = walls()
check(r["ok"] and len(ws) == 3 and "on Ground" in r["summary"], "metric T plan -> 3 walls: %s" % S(r))
check(all(w in G("Ground").Group for w in ws) and abs(ws[0].Shape.BoundBox.ZLength - 2700) < 1, "walls on level, level height")
ov = no_overlaps(ws)
check(ov < 1e3, "no overlapping wall solids at T (worst %.1f mm3)" % ov)
r = rpc("plan_summary")
check(r["ok"] and r["total"] == "40.0 m2" and r["parts"] == 1, "metric summary: %s" % S(r))

# ---- gaps and an L corner of interior walls
rpc("new_doc", name="PlanGap")
rpc("plan_room", name="P", corner="0,0", width="3m", depth="3m")
rpc("plan_room", name="Q", corner="3.1m,0", width="3m", depth="3m")
r = rpc("plan_summary")
check(r["ok"] and any("P/Q" in x and "100 mm" in x for x in r["gaps"]), "near gap reported: %s" % S(r))
rpc("new_doc", name="PlanL")
rpc("plan_room", name="Big", polygon="0,0; 6m,0; 6m,2m; 2m,2m; 2m,6m; 0,6m")
rpc("plan_room", name="Small", polygon="2m,2m; 6m,2m; 6m,6m; 2m,6m")
r = rpc("walls_from_plan")
ws = walls()
check(r["ok"] and len(ws) == 3 and no_overlaps(ws) < 1e3, "L-shaped shared edge -> 2 interior walls, no overlap: %s" % S(r))

# ---- four rooms meeting at one point (an X of interior walls)
rpc("new_doc", name="PlanX")
for n, c in (("A", "0,0"), ("B", "4m,0"), ("C", "0,3m"), ("D", "4m,3m")):
    rpc("plan_room", name=n, corner=c, width="4m", depth="3m")
r = rpc("walls_from_plan")
ws = walls()
check(r["ok"] and no_overlaps(ws) < 1e3, "X junction: one wall runs through, the other butts into it: %s" % S(r))

print("FAILED: %s" % bad if bad else "ALL OK")
_harness.finish(bad)
