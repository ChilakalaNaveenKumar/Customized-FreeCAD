"""interior: furniture assemblies (parts + fixings), against-a-wall placement, furniture plan -> 3D, bill of
materials, palette/finish, roof styles, clear room sizes after walls, delete takes the parts."""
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

for m in ("interior", "finish"):
    check(m in loaded, "%s module loaded (failed: %s)" % (m, list(failed)))

rpc("new_doc", name="Flat")
rpc("plan_room", name="Living", corner="0,0", width="5m", depth="4m")
rpc("plan_room", name="Bath", corner="5m,0", width="2.4m", depth="2.2m")
r = rpc("walls_from_plan", height="2.7m")
check(r["ok"] and any("Bath 2.40 m x 2.20 m -> clear 2.35 m x 2.20 m" in c for c in r.get("changes", []))
      and any(c.startswith("Living") and "walls take" in c for c in r.get("changes", [])),
      "walls_from_plan reports the clear size the shared wall takes: %s" % r.get("changes"))
check(any("outside of the house" in c for c in r.get("changes", [])), "and the outside size growing")

# every kind builds as an assembly of named parts
from aibridge.tools import interior
x = 0
for k in sorted(interior.SIZES):
    r = rpc("furniture", kind=k, at="%dmm,-5000mm" % x)
    x += 2600
    a = G(r["id"]) if r["ok"] else None
    ok = r["ok"] and a.TypeId == "App::Part" and len(a.Group) >= 1 and all("AIPart" in c.PropertiesList for c in a.Group)
    check(ok, "%s is an assembly of named parts: %s" % (k, S(r)))

sofa = G("Sofa")
names = [c.AIPart for c in sofa.Group]
check(any(n.startswith("Seat cushion") for n in names) and any(c.AIHardware for c in sofa.Group),
      "sofa has cushions and fixings: %d parts" % len(names))
kc = G("KitchenCounter")
check(sum(1 for c in kc.Group if c.AIPart == "Hinge" or c.AIPart.startswith("Hinge")) >= 4,
      "kitchen doors hang on hinges")

# against a wall: flush but not inside it, facing into the room
r = rpc("furniture", kind="toilet", room="Bath", against="north", along="0.5m")
check(r["ok"] and not r["warnings"], "toilet against the north wall clears the wall: %s" % S(r))
r = rpc("furniture", kind="tv_unit", room="Living", against="east", name="TV")
check(r["ok"] and not r["warnings"], "tv unit against the shared (interior) wall steps clear of it: %s" % S(r))
r = rpc("furniture", kind="bed", room="Living", at="2m,2m", facing="north", width="3m", name="Huge")
check(r["ok"], "a piece can be placed by point")
r = rpc("furniture", kind="sofa", room="Living", at="2m,2m", name="Clash")
check(r["ok"] and any("overlaps Huge" in w for w in r["warnings"]), "a clash is reported: %s" % r.get("warnings"))
r = rpc("furniture", kind="sofa", at="0,0", facing="up")
check(not r["ok"] and "facing" in r["error"], "bad facing refused with a hint")
r = rpc("furniture", kind="spaceship", at="0,0")
check(not r["ok"] and "sofa" in (r.get("hint") or ""), "unknown kind lists the kinds")

# furniture plan -> 3D
r = rpc("furniture", kind="vanity", room="Bath", against="east", plan_only=1, name="Basin")
sym = G(r["id"]) if r["ok"] else None
check(r["ok"] and sym is not None and sym.Shape.BoundBox.ZLength < 1 and sym.Shape.Edges,
      "plan_only draws a flat symbol: %s" % S(r))
n0 = len(FreeCAD.ActiveDocument.Objects)
r = rpc("furnish_from_plan")
check(r["ok"] and G("Basin").TypeId == "App::Part" and sym.AIBuilt, "furnish_from_plan builds it: %s" % S(r))
r = rpc("furnish_from_plan")
check(not r["ok"], "nothing left to build the second time")

# bill of materials
r = rpc("bill_of_materials")
check(r["ok"] and os.path.exists(r["path"]) and r["rows"] > 50, "bill of materials CSV: %s" % S(r))
txt = open(r["path"]).read()
check("Seat cushion" in txt and "Confirmat screw" in txt, "it lists parts and fixings")

# delete takes the parts with it
r = rpc("delete", refs="Clash")
left = [o.Label for o in FreeCAD.ActiveDocument.Objects if o.Label.startswith("Clash")]
check(r["ok"] and not left, "deleting a piece removes its parts: left %s" % left[:3])

# palette + finish (headless: no colours, but the records and objects)
r = rpc("palette", name="scandinavian", overrides='{"accent":"teal"}')
check(r["ok"] and r["palette"]["accent"] == "teal", "palette with an override")
r = rpc("palette", name="gothic")
check(not r["ok"], "unknown palette refused")
r = rpc("finish", room="Living", floor="walnut", ceiling="beams", accent="sage", accent_side="north")
check(r["ok"] and G("Floor Living") and G("Ceiling Living"), "finish makes floor + ceiling: %s" % S(r))
check(G("Wall finish Living") is not None and G("Wall finish Living").Shape.Volume > 0,
      "an accent wall is a finish layer on the room's wall face")
r = rpc("finish", room="Living", ceiling="none")
check(r["ok"] and not FreeCAD.ActiveDocument.getObjectsByLabel("Ceiling Living"), "ceiling=none removes it")
r = rpc("finish", room="Nowhere")
check(not r["ok"] and "Living" in r.get("hint", ""), "unknown room lists the rooms")

# roof styles on a rectangle of walls
for st in ("gable", "shed", "flat", "hip"):
    rpc("new_doc", name="Roof_" + st)
    rpc("walls_from_rect", width="10m", depth="6m", height="2.7m", name="W")
    v0 = G("W").Shape.Volume
    r = rpc("roof", ref="W", style=st, pitch="30deg", overhang="0.5m")
    grew = G("W").Shape.Volume > v0 + 1e8
    check(r["ok"] and (grew if st in ("gable", "shed") else not grew),
          "%s roof%s: %s" % (st, " fills the end walls" if st in ("gable", "shed") else "", S(r)))
    if st == "gable":
        rpc("plan_room", name="R", corner="0,0", width="10m", depth="6m")
        rr = rpc("finish", room="R", ceiling="flat")
        check(rr["ok"] and "2.70 m" in rr["summary"], "ceiling at the eave height, not the gable top: %s" % S(rr))

print("FAILED: %s" % bad if bad else "ALL OK")
_harness.finish(bad)
