"""The stored meshes of placed library assets: one set per asset however often it is placed, repaired or copied;
delete refuses to take the shape away from placed assets and removes it with the last one. Needs no library:
a two-part test asset is fed in place of the catalogue and the Blender conversion."""
import json, os, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "AIBridge"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import _harness
import FreeCAD
from aibridge import replay, server
from aibridge.tools import assets
server.load_tools()
replay.ROOT = tempfile.mkdtemp()
TMP = tempfile.mkdtemp()
bad = []


def rpc(_t, **a):
    return server.handle_line(json.dumps({"id": 1, "tool": _t, "args": a}))["result"]


def check(c, m):
    print(("ok   " if c else "FAIL ") + m)
    if not c:
        bad.append(m)


def S(r):
    return r.get("summary") or "%s | %s" % (r.get("error"), r.get("hint"))


PARTS = []
for i, col in enumerate(((1, 0, 0), (0, 1, 0))):
    f = os.path.join(TMP, "part%d.obj" % i)
    open(f, "w").write("v 0 0 %d\nv 1 0 %d\nv 0 1 %d\nv 0 0 %d\nf 1 2 3\nf 1 2 4\nf 2 3 4\nf 1 3 4\n" % (i, i, i, i + 1))
    PARTS.append((f, col))
ROW = {"id": "test:thing", "name": "Thing", "kind": "static_model", "file_path": os.path.join(TMP, "thing.gltf"),
       "source": "test", "licence": "CC0", "attribution": ""}
open(ROW["file_path"], "w").write("{}")
assets._row = lambda asset: ROW
assets.proxy = lambda gltf: PARTS


def sources(doc):
    return [o for o in doc.Objects if o.TypeId == "Mesh::Feature" and "AIAssetSource" in o.PropertiesList]


def placed(doc):
    return [o for o in doc.Objects if getattr(o, "AIAsset", "") == "test:thing"]


def shown(asm):
    return [k.LinkedObject.Name if k.LinkedObject is not None else None for k in asm.Group]


def place(name, at):
    r = rpc("asset_place", asset="test:thing", at=at, name=name)
    if not r.get("ok"):
        check(False, "place %s: %s" % (name, S(r)))
    return r


rpc("new_doc", name="AssetsRV")
d = FreeCAD.ActiveDocument
place("One", "1m,1m")
place("Two", "3m,1m")
one, two = d.getObjectsByLabel("One")[0], d.getObjectsByLabel("Two")[0]
check(len(sources(d)) == 2 and shown(one) == shown(two) and None not in shown(one),
      "two placements share one stored set of %d meshes" % len(sources(d)))
grp = [o for o in d.Objects if o.TypeId == "App::DocumentObjectGroup" and o.Label == "Asset sources"][0]

# delete cannot take the shape away from placed assets
r = rpc("delete", refs=sources(d)[0].Label)
check(not r.get("ok") and len(sources(d)) == 2 and "One" in S(r) and "Two" in S(r),
      "deleting one stored mesh is refused while assets show it: %s" % S(r))
r = rpc("delete", refs="Asset sources")
check(not r.get("ok") and len(sources(d)) == 2 and None not in shown(one),
      "deleting the hidden group is refused while assets show its meshes: %s" % S(r))

# a copy shows the same stored meshes
n_mesh = len(sources(d))
r = rpc("copy", refs="Two", offset="2m,0")
cp = [o for o in placed(d) if o not in (one, two)]
check(r.get("ok") and len(cp) == 1 and len(sources(d)) == n_mesh and shown(cp[0]) == shown(two),
      "a copied asset shares the stored meshes (%d stored, was %d): %s" % (len(sources(d)), n_mesh, S(r)))
r = rpc("delete", refs=cp[0].Label) if cp else {}
check(r.get("ok") and len(sources(d)) == 2 and None not in shown(two), "deleting the copy leaves the others their shape: %s" % S(r))

# a stored set with a mesh missing is completed, not doubled, and stays one set from then on
d.openTransaction("by hand")
d.removeObject(sources(d)[1].Name)
d.recompute()
d.commitTransaction()
place("Three", "5m,1m")
three = d.getObjectsByLabel("Three")[0]
check(len(sources(d)) == 2 and None not in shown(three) and shown(three)[0] == shown(two)[0],
      "a missing stored mesh is made again; the rest of the set is reused (%d stored)" % len(sources(d)))
place("Four", "7m,1m")
check(len(sources(d)) == 2 and shown(d.getObjectsByLabel("Four")[0]) == shown(three),
      "the next placement adds no meshes (%d stored)" % len(sources(d)))

# into another document: the stored meshes that came along are filed in its own hidden group, once
other = FreeCAD.newDocument("OtherRV")
other.copyObject([three], True)
other.copyObject([three], True)
check(len(sources(other)) == 4, "FreeCAD copies the stored meshes along with each copy (%d)" % len(sources(other)))
if hasattr(assets, "share"):
    assets.share(other)
og = [o for o in other.Objects if o.TypeId == "App::DocumentObjectGroup" and o.Label == "Asset sources"]
check(len(sources(other)) == 2 and len(og) == 1 and og[0].Visibility is False
      and all(s in og[0].Group and s.Visibility is False for s in sources(other))
      and len(placed(other)) == 2 and shown(placed(other)[0]) == shown(placed(other)[1]) and None not in shown(placed(other)[0]),
      "share() leaves one hidden stored set there, shown by both copies (%d stored, %d group)" % (len(sources(other)), len(og)))
FreeCAD.setActiveDocument(d.Name)

# the stored meshes go with the last placement, and come back with undo
r = rpc("delete", refs="One, Two, Three")
check(r.get("ok") and len(sources(d)) == 2, "deleting some placements keeps the stored meshes for the rest: %s" % S(r))
r = rpc("delete", refs="Four")
check(r.get("ok") and not sources(d) and grp.Name not in [o.Name for o in d.Objects],
      "deleting the last placement removes the stored meshes and their group: %s" % S(r))
d.undo()
four = d.getObjectsByLabel("Four")
check(len(four) == 1 and len(sources(d)) == 2 and None not in shown(four[0]), "undo brings the asset and its meshes back")
r = rpc("delete", refs="Asset sources, Four")
check(r.get("ok") and not sources(d) and not placed(d), "the group may go together with everything that shows it: %s" % S(r))

_harness.summary(bad, "FAILED: %d" % len(bad))
