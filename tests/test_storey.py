"""Storey tools on a 3-storey house: repeat the typical floor as links, edit it, unlink a floor, raise the ground
floor 5 ft (stairs re-fit, lift shaft stretches), storey_check, and IFC export read back per storey."""
import json, os, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "AIBridge"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import _harness
import FreeCAD
import Part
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
def G(label):
    h = d.getObjectsByLabel(label)
    return h[0] if h else None
def bb(o):
    return Part.getShape(o).BoundBox
def links(lv):
    return [o for o in G(lv).Group if o.TypeId == "App::Link"]
def near(a, b, tol=1.0):
    return abs(a - b) <= tol

rpc("new_doc", name="House3")
d = FreeCAD.ActiveDocument
check(rpc("level", name="Ground", elevation="0", height="3m")["ok"], "ground level")
for n, c, w, dp in [("Living", "0,0", "6m", "5m"), ("Kitchen", "6m,0", "6m", "5m"), ("Bedroom", "0,5m", "5m", "4m"),
                    ("Lobby", "5m,5m", "7m", "4m")]:
    rpc("plan_room", name=n, corner=c, width=w, depth=dp, level="Ground")
r = rpc("walls_from_plan", level="Ground")
check(r["ok"], "walls from plan on Ground: %s" % S(r))
r1 = rpc("door", wall="Exterior wall", at="3m,0", width="1m", height="2.1m", name="Front door")
r2 = rpc("window", wall="Exterior wall", at="9m,0", width="1.5m", height="1.2m", name="Kitchen window")
r3 = rpc("window", wall="Exterior wall", at="0,2.5m", width="1.2m", height="1.2m", name="Living window")
check(r1["ok"] and r2["ok"] and r3["ok"], "door + 2 windows: %s | %s | %s" % (S(r1), S(r2), S(r3)))
r = rpc("slab", ref="Exterior wall", level="Ground", name="Ground slab")
check(r["ok"], "slab: %s" % S(r))
r = rpc("stairs_shaped", shape="U", start="5.6m,5.75m", direction="+x", level="Ground", name="Stairs")
check(r["ok"], "U stairs: %s" % S(r))
r = rpc("railing", points="1m,-1.5m; 5m,-1.5m", kind="balcony", level="Ground", name="Balcony rail")
check(r["ok"], "balcony railing: %s" % S(r))
r1 = rpc("furniture", kind="sofa", at="3m,2m", name="Sofa")
r2 = rpc("furniture", kind="bed", at="2.5m,7m", facing="east", name="Bed")
check(r1["ok"] and r2["ok"], "furniture: %s | %s" % (S(r1), S(r2)))
ground_n = len(G("Ground").Group)

# ---- failure cases before repeating
r = rpc("repeat_storey", source="Ground")
check(not r["ok"] and "count" in r["error"], "repeat needs count or levels: %s" % S(r))
r = rpc("repeat_storey", source="Ground", count=2, include="walls,bogus")
check(not r["ok"] and "walls" in (r.get("hint") or ""), "unknown include lists the choices: %s" % S(r))
r = rpc("repeat_storey", source="Ground", count=2, exclude="Nope")
check(not r["ok"] and "typical floor" in r["error"], "exclude of an unknown label: %s" % S(r))
r = rpc("repeat_storey", source="Kitchen", count=2)
check(not r["ok"], "source must be a level: %s" % S(r))
check(len(d.getObjectsByLabel("Floor 1")) == 0, "failed calls left no storeys behind")

# ---- repeat the typical floor
r = rpc("repeat_storey", source="Ground", count=2, height="3m", exclude="Floor 2: Sofa")
check(r["ok"], "repeat Ground onto 2 new floors: %s" % S(r))
f1, f2 = G("Floor 1"), G("Floor 2")
check(f1 is not None and f2 is not None and near(f1.Placement.Base.z, 3000) and near(f2.Placement.Base.z, 6000),
      "Floor 1 at 3 m, Floor 2 at 6 m")
typ = [o for o in G("Ground").Group if o.TypeId != "App::Link"]
check(G("Sofa") in G("Ground").Group and G("Bed") in G("Ground").Group, "loose furniture put into Ground first")
n1, n2 = len(links("Floor 1")), len(links("Floor 2"))
check(n1 == r["elements"] and n2 == n1 - 1, "every typical element linked (%d on Floor 1, %d on Floor 2)" % (n1, n2))
check(not [l for l in links("Floor 2") if l.LinkedObject.Label == "Sofa"], "Sofa left out on Floor 2")
lw = G("Exterior wall @Floor 1")
check(lw is not None and near(bb(lw).ZMin, bb(G("Exterior wall")).ZMin + 3000) and
      near(bb(lw).XLength, bb(G("Exterior wall")).XLength), "linked wall sits 3 m above the typical wall")
check(G("Stairs @Floor 2") is not None and near(bb(G("Stairs @Floor 2")).ZMin, bb(G("Stairs")).ZMin + 6000),
      "linked stairs on Floor 2")
r = rpc("repeat_storey", source="Floor 1", count=1)
check(not r["ok"] and "linked copy" in r["error"], "a linked floor cannot be a source: %s" % S(r))
r = rpc("repeat_storey", source="Ground", levels="Floor 1, Floor 2", exclude="Floor 2: Sofa")
check(r["ok"] and len(links("Floor 1")) == n1 and len(links("Floor 2")) == n2, "re-running is a no-op sync")

# ---- lift through all floors, then the check
r = rpc("lift", at="10.5m,7m", door_side="west", name="Lift")
check(r["ok"], "lift: %s" % S(r))
r = rpc("storey_check")
check(r["ok"] and r["fixable"] >= 3 and any("loose" in p for p in r["problems"]),
      "check finds the lift parts loose: %s" % S(r)[:300])
r = rpc("storey_fix")
check(r["ok"] and not r["problems"], "storey_fix leaves no problems: %s" % S(r)[:400])
check(G("Lift shaft") in G("Ground").Group, "lift shaft belongs to Ground (where it starts)")
doors = [o for o in d.Objects if o.Label.startswith("Lift door")]
check(len(doors) == 3 and all(any(o in G(lv).Group for lv in ("Ground", "Floor 1", "Floor 2")) for o in doors),
      "lift landing doors each on their own floor")
check(not [l for l in links("Floor 1") if l.LinkedObject.Label.startswith("Lift")], "no lift parts repeated")

# ---- IFC with linked floors
n_obj = len(d.Objects)
ifc1 = os.path.join(OUT, "house_linked.ifc")
r = rpc("export_file", path=ifc1)
check(r["ok"] and r.get("verified"), "IFC export verified per storey: %s" % S(r)[:900])
print("    IFC #1 counts:", json.dumps([(s["name"], s["counts"]) for s in r.get("ifc", [])]))
got = {s["name"]: s["counts"] for s in r.get("ifc", [])}
check(len(got) == 3, "3 IfcBuildingStorey in the file")
g, a1, a2 = got.get("Ground", {}), got.get("Floor 1", {}), got.get("Floor 2", {})
check(a1.get("walls") == 4 and a2.get("walls") == 4 and g.get("walls") == 5,
      "linked floors written as real walls (Ground %s with the lift shaft, %s, %s)" % (
          g.get("walls"), a1.get("walls"), a2.get("walls")))
check(a1.get("doors", 0) >= 1 and a1.get("windows") == 2 and a1.get("stairs") == 1 and a1.get("railings", 0) >= 1
      and a1.get("slabs") == 1 and a1.get("furniture") == 2 and a2.get("furniture") == 1,
      "doors, windows, stairs, railing, slab, furniture per linked floor (Floor 2 without the sofa)")
check(len(d.Objects) == n_obj and len(links("Floor 1")) == n1 and FreeCAD.ActiveDocument is d,
      "the export did not change the model")
cls = sorted({c for s in r.get("ifc", []) for c in s.get("classes", [])})
print("    IFC classes:", cls)
check({"IfcWall", "IfcSlab", "IfcDoor", "IfcWindow", "IfcStair", "IfcRailing"} <= set(cls) and
      ({"IfcFurniture", "IfcFurnishingElement"} & set(cls)), "IFC classes: wall, slab, door, window, stair, railing, "
      "furnishing element")

# ---- edit the typical floor: every linked floor follows
x0 = bb(G("Kitchen window @Floor 2")).XMin
r = rpc("move", refs="Kitchen window", by="500mm,0")
check(r["ok"] and near(bb(G("Kitchen window @Floor 1")).XMin, x0 + 500) and
      near(bb(G("Kitchen window @Floor 2")).XMin, x0 + 500), "moving the typical window moves it on both floors")
r = rpc("wall", points="8m,1m; 8m,3m", thickness="100mm", level="Ground", name="Partition")
check(r["ok"], "new partition on the typical floor")
r = rpc("storey_check")
check(any("missing" in p and "Partition" in p for p in r["problems"]), "check sees it missing upstairs: %s" % S(r)[:300])
r = rpc("storey_fix")
check(r["ok"] and G("Partition @Floor 1") is not None and G("Partition @Floor 2") is not None and not r["problems"],
      "storey_fix links it onto both floors: %s" % S(r)[:200])

# ---- unlink one floor
r = rpc("unlink_storey", level="Floor 2")
check(r["ok"] and not links("Floor 2") and G("Exterior wall @Floor 2").TypeId != "App::Link",
      "Floor 2 independent: %s" % S(r))
check(near(bb(G("Exterior wall @Floor 2")).ZMin, 6000) and len(G("Floor 2").Group) >= n2,
      "real copies sit where the links were")
x1 = bb(G("Kitchen window @Floor 2")).XMin
rpc("move", refs="Kitchen window", by="-500mm,0")
check(near(bb(G("Kitchen window @Floor 1")).XMin, x0) and near(bb(G("Kitchen window @Floor 2")).XMin, x1),
      "typical edits reach Floor 1 but no longer Floor 2")
r = rpc("unlink_storey", level="Ground")
check(not r["ok"] and "not a linked floor" in r["error"], "unlink of the typical floor refused: %s" % S(r))

# ---- copy onto another floor joins that floor
r = rpc("copy", refs="Partition", offset="0,500mm,6m")
cp = G(r.get("id", "")) if r["ok"] else None
check(r["ok"] and cp is not None and cp in G("Floor 2").Group and cp not in G("Ground").Group,
      "a copy lifted onto Floor 2 joins Floor 2: %s" % S(r))

# ---- raise the ground floor 5 ft
r = rpc("shift_levels", level="Ground", by="0")
check(not r["ok"], "zero distance refused")
r = rpc("shift_levels", level="Ground", by="-2m", mode="taller")
check(not r["ok"] and ("high" in r["error"] or "linked" in r["error"]), "too low refused: %s" % S(r))
r = rpc("shift_levels", level="Ground", by="5ft", mode="sideways")
check(not r["ok"] and "mode" in r["error"], "unknown mode refused")
r = rpc("shift_levels", level="Ground", by="5ft", mode="taller")
check(not r["ok"] and "linked=" in (r.get("hint") or ""), "typical floor height change asks about links: %s" % S(r))
before = {o.Label: bb(o).ZMin for o in G("Floor 2").Group if o.TypeId != "App::Link"}
shaft0, wall0 = bb(G("Lift shaft")), G("Exterior wall").Height.Value
r = rpc("shift_levels", level="Ground", by="5ft", mode="taller", linked="unlink")
check(r["ok"], "ground floor 5 ft taller: %s" % S(r)[:700])
check(near(G("Floor 1").Placement.Base.z, 3000 + 1524) and near(G("Floor 2").Placement.Base.z, 6000 + 1524) and
      near(G("Ground").Height.Value, 4524), "levels: Floor 1 at 4.524 m, Floor 2 at 7.524 m, Ground 4.524 m high")
check(all(near(bb(G(k)).ZMin, v + 1524) for k, v in before.items() if G(k) is not None),
      "everything on Floor 2 moved up 5 ft (%d elements)" % len(before))
check(near(G("Exterior wall").Height.Value, wall0 + 1524), "ground walls reach the floor above")
st = G("Stairs")
rise = st.Shape.BoundBox.ZMax - 0 + st.AIRiser.Value
check(near(rise, 4524, 2) and st.AIRiser.Value <= 200.5 and r["stairs_refit"], "stairs re-fit: %s" % r["stairs_refit"])
check(near(bb(G("Lift shaft")).ZMax, shaft0.ZMax + 1524) and near(bb(G("Lift shaft")).ZMin, shaft0.ZMin),
      "lift shaft stretched through the raised floors")
check(not links("Floor 1") and r["unlinked"] == ["Floor 1"], "Floor 1 made independent first")
r = rpc("shift_levels", level="Floor 2", by="-1ft")
check(r["ok"] and near(G("Floor 2").Placement.Base.z, 7524 - 304.8) and near(G("Floor 1").Height.Value, 3000 - 304.8),
      "lower Floor 2 by 1 ft (Floor 1 shorter): %s" % S(r)[:400])
st1 = G("Stairs @Floor 1")
check(st1 is not None and near(st1.Shape.BoundBox.ZMax - 4524 + st1.AIRiser.Value, 3000 - 304.8, 2),
      "Floor 1 stairs re-fit to 2.695 m")
r = rpc("storey_check")
check(r["ok"] and not r["problems"], "storeys consistent after raising: %s" % S(r)[:400])

# ---- IFC of the raised model
ifc2 = os.path.join(OUT, "house_raised.ifc")
r = rpc("export_file", path=ifc2)
check(r["ok"] and r.get("verified"), "IFC after raising verified: %s" % S(r)[:600])
el = [round(s["elevation"]) for s in r.get("ifc", [])]
check(el == [0, 4524, 7219], "IFC storey elevations %s" % el)
print("    IFC #2 counts:", json.dumps([(s["name"], s["counts"]) for s in r.get("ifc", [])]))

# ---- mode=copy, and storey_check on a model without storeys
rpc("new_doc", name="CopyMode")
d = FreeCAD.ActiveDocument
rpc("level", name="A", elevation="0", height="3m")
rpc("walls_from_rect", width="5m", depth="4m", level="A", name="Box walls")
rpc("door", wall="Box walls", segment=0, offset="1m")
r = rpc("repeat_storey", source="A", count=1, mode="copy", name="B")
nb = [o for o in G("B 1").Group] if G("B 1") else []
check(r["ok"] and len(nb) == 2 and not [o for o in nb if o.TypeId == "App::Link"] and
      near(bb(G("Box walls @B 1")).ZMin, 3000), "mode=copy makes real walls + door on the new floor: %s" % S(r))
r = rpc("unlink_storey", level="B 1")
check(not r["ok"], "a copied floor is not linked: %s" % S(r))
rpc("new_doc", name="NoLevels")
rpc("box", corner="0,0", length="1m", width="1m", height="1m")
r = rpc("storey_check")
check(not r["ok"] and "level" in (r.get("hint") or ""), "no storeys: %s" % S(r))
print("ALL OK" if not bad else "FAILS: %s" % bad)
_harness.finish(bad)
