"""Library assets: find, place a person and a Poly Haven model (light window copy, original kept for renders),
material_apply with its maps, undo. Needs the downloaded library. Run with freecadcmd."""
import json, os, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "AIBridge"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import _harness
import FreeCAD
from aibridge import replay, server
from aibridge.tools import assets, render
server.load_tools()
replay.ROOT = tempfile.mkdtemp()
bad = []


def rpc(_t, **a):
    return server.handle_line(json.dumps({"id": 1, "tool": _t, "args": a}))["result"]


def check(c, m):
    print(("ok   " if c else "FAIL ") + m)
    if not c:
        bad.append(m)


rpc("new_doc", name="Assets")
d = FreeCAD.ActiveDocument
rpc("level", name="Ground", elevation="0", height="3m")
rpc("slab", outline="0,0; 6m,0; 6m,5m; 0,5m", level="Ground", name="Floor")
rpc("plan_room", name="Living", corner="0,0", width="6m", depth="5m", level="Ground")

r = rpc("asset_find", query="woman")
ids = [a["id"] for a in r.get("assets", [])]
check(ids[:3] and all(i.startswith("people:woman") for i in ids[:3]), "clothed women come first for 'woman': %s" % ids[:3])
r = rpc("asset_find", query="child sitting", kind="person")
check(r["assets"] and r["assets"][0]["id"] == "people:child_sitting", "child sitting: %s" % [a["id"] for a in r["assets"][:3]])
r = rpc("asset_find", query="armchair", kind="model")
check("polyhaven:ArmChair_01" in [a["id"] for a in r["assets"]], "armchair finds Poly Haven's ArmChair_01")
r = rpc("asset_find", query="sky", kind="hdri")
check(r["assets"] and all(os.path.exists(a["file"]) for a in r["assets"]), "hdri results give an existing file")
check(rpc("asset_find", query="")["ok"] is False, "empty query is refused")

r = rpc("asset_place", asset="people:man_casual", room="Living", facing="east", height="1.80m")
check(r["ok"], "place a man: %s" % r.get("summary", r.get("error")))
man = [o for o in d.Objects if getattr(o, "AIAsset", "") == "people:man_casual"][0]
bb = FreeCAD.BoundBox()
for k in man.Group:
    bb.add(k.LinkedObject.Mesh.BoundBox)
check(abs(bb.ZLength - 1800) < 2 and abs(man.Placement.Base.x - 3000) < 1 and abs(man.Placement.Base.y - 2500) < 1,
      "man is 1.80 m tall, centred in the room (%.0f mm)" % bb.ZLength)
check(abs(bb.ZMin) < 1 and abs(bb.Center.x) < 1 and abs(bb.Center.y) < 1, "his mesh stands on its base origin")
check(len(man.Group) >= 5 and len({tuple(k.AIColor) for k in man.Group}) >= 4, "skin, hair and clothes are separate coloured parts")
check(man.AIAssetFile.endswith("man_casual.glb") and os.path.exists(man.AIAssetFile), "render file is the full glb")

r = rpc("asset_place", asset="polyhaven:potted_plant_01", at="5m,4m")
check(r["ok"], "place a plant (glTF with scaled nodes): %s" % r.get("summary", r.get("error")))
plant = [o for o in d.Objects if getattr(o, "AIAsset", "") == "polyhaven:potted_plant_01"][0]
check(len(plant.Group) == 2 and all(k.LinkedObject.TypeId == "Mesh::Feature" for k in plant.Group), "plant = 2 coloured meshes")
check(len({tuple(k.AIColor) for k in plant.Group}) == 2, "leaves and pot have their own colours")
check(len({k.Label for k in plant.Group} | {plant.Label}) == 3 and plant.Label == "Potted Plant 01",
      "labels are unique without numbering: %s" % plant.Label)

a = {x["name"]: x for x in render._assets(d)}
m = a[man.Label]["m"]
sh = [-float(v) for v in man.AIAssetShift.split(",")]   # the base centre in the file's own coordinates
p = [sum(m[i][j] * (sh + [1.0])[j] for j in range(4)) for i in range(3)]
check(abs(p[0] - 3.0) < 1e-3 and abs(p[1] - 2.5) < 1e-3 and abs(p[2]) < 1e-3,
      "render puts his feet at (3.0, 2.5, 0) m: %s" % [round(v, 3) for v in p])
check(a[man.Label]["figure"] is True and a[plant.Label]["figure"] is False, "people get the figure finish")
check(render._asset_of(man.Group[0]) is man and render._asset_of(d.getObjectsByLabel("Floor")[0]) is None,
      "asset meshes are skipped by the OBJ export, nothing else is")

r = rpc("material_apply", refs="Floor", material="ambientcg:WoodFloor052", size="2m")
check(r["ok"], "material on the floor: %s" % r.get("summary", r.get("error")))
tx = render._textures(d)
fl = [v for v in tx.values() if "WoodFloor052" in v["path"]]
check(fl and fl[0].get("rough") and fl[0].get("normal"), "roughness and normal maps go to the render")
check(rpc("material_apply", refs="Floor", material="people:man_casual")["ok"] is False, "a person is no material")

# a second man of the same size shares the first one's stored meshes (file size); another size gets its own
nm = len([o for o in d.Objects if o.TypeId == "Mesh::Feature"])
r = rpc("asset_place", asset="people:man_casual", at="1m,1m", height="1.80m", name="Twin")
twin = d.getObjectsByLabel("Twin")[0] if r["ok"] else None
check(twin is not None and len([o for o in d.Objects if o.TypeId == "Mesh::Feature"]) == nm
      and [k.LinkedObject for k in twin.Group] == [k.LinkedObject for k in man.Group]
      and all(k.Placement.isIdentity() and k.LinkedObject.Placement.isIdentity() for k in twin.Group),
      "a second man shares the stored meshes: %s" % r.get("summary", r.get("error")))
r = rpc("asset_place", asset="people:man_casual", at="2m,1m", height="1.60m", name="Short")
check(r["ok"] and len([o for o in d.Objects if o.TypeId == "Mesh::Feature"]) == nm + len(man.Group)
      and "1.60 m tall" in r["summary"], "another height gets its own meshes: %s" % r.get("summary", r.get("error")))
d.undo(); d.undo()
# a proxy OBJ that cannot be read is refused instead of placing an invisible empty part
tmpd = tempfile.mkdtemp()
open(os.path.join(tmpd, "bad.obj"), "w").write("not an obj\n")
n0 = len(d.Objects)
try:
    assets._meshes(d, [(os.path.join(tmpd, "bad.obj"), (1, 0, 0))], None, "Bad", "test:bad")
    check(False, "an unreadable proxy OBJ is refused")
except Exception as e:
    check("could not be read" in str(e) and len(d.Objects) == n0, "an unreadable proxy OBJ is refused: %s" % e)

n = len(d.Objects)
d.undo()
check(not getattr(d.getObjectsByLabel("Floor")[0], "AITexture", ""),
      "material_apply undoes in one step")
d.undo()
check(not any(getattr(o, "AIAsset", "") == "polyhaven:potted_plant_01" for o in d.Objects), "the plant undoes")

print("ALL OK" if not bad else "FAILED: %d" % len(bad))
_harness.finish(bad)
