import sys, os, json, shutil
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "AIBridge"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import _harness
import FreeCAD, Part, Arch, Draft
from aibridge import registry
from aibridge.tools import observe  # noqa: F401

F = []
def check(n, c, d=""):
    print(("PASS " if c else "FAIL ") + n, d); c or F.append(n)

def V(x, y, z=0): return FreeCAD.Vector(x, y, z)
def walls_of(doc, pts, h=3000, t=200):
    out = []
    for a, b in pts:
        out.append(Arch.makeWall(Draft.makeLine(V(*a), V(*b)), height=h, width=t, align="Center"))
    doc.recompute(); return out

def find(res, sub, level=None):
    return [f for f in res["findings"] if sub in f["what"] and (level is None or f["level"] == level)]

# ---- synthetic fixture
d = FreeCAD.newDocument("fx")
w1, w2, w3, w4 = walls_of(d, [((0, 0), (6000, 0)), ((6000, 0), (6000, 5000)), ((6000, 5000), (0, 5000)), ((0, 4500), (0, 0))])
w1.Label, w2.Label, w3.Label, w4.Label = "S", "E", "N", "W"
tiny = walls_of(d, [((8000, 0), (11000, 0))], h=3)[0]; tiny.Label = "Tiny"
# door/window presets (W,H,h1,h2,h3,w1,w2,o1,o2)
def opening(preset, w, h, x, z, host, label, y=0):
    o = Arch.makeWindowPreset(preset, w, h, 100, 100, 100, 50, 50, 0, 500,
                              FreeCAD.Placement(V(x, y, z), FreeCAD.Rotation(V(1, 0, 0), 90)))
    o.Hosts = [host]; o.Label = label; return o
door = opening("Simple door", 900, 2100, 1000, 0, w1, "Door1")
win_out = opening("Open 1-pane", 1200, 1200, 7000, 900, w1, "WinOut")
win_end = opening("Open 1-pane", 1200, 1200, 5500, 900, w1, "WinEnd")
nc = walls_of(d, [((0, 8000), (6000, 8000))])[0]; nc.Label = "NoCutWall"
uncut = nc.Shape.copy()
win_nocut = opening("Open 1-pane", 1200, 1200, 3000, 900, nc, "WinNoCut", y=8000)
def box(x, y, w, h, label):
    b = d.addObject("Part::Feature", "B"); b.Shape = Part.makeBox(w, h, 2700, V(x, y, 0))
    sp = Arch.makeSpace(b); sp.Label = label; return sp
room = box(100, 100, 5800, 4800, "Room")
small = box(9000, 1000, 1500, 1500, "Closet")
# two rooms joined only to each other
pw = walls_of(d, [((22000, 0), (22000, 3000))])[0]; pw.Label = "Partition"
box(20000, 0, 2000, 3000, "RoomB"); box(22000, 0, 2000, 3000, "RoomC")
pd = Arch.makeWindowPreset("Simple door", 900, 2100, 100, 100, 100, 50, 50, 0, 500,
        FreeCAD.Placement(V(22000, 1000, 0), FreeCAD.Rotation(V(0, 0, 1), 90).multiply(FreeCAD.Rotation(V(1, 0, 0), 90))))
pd.Hosts = [pw]; pd.Label = "InnerDoor"
rb = Draft.makeRectangle(5000, 4000); rb.Placement.Base = V(0, 0, 3000)
roof = Arch.makeStructure(rb, height=200); roof.IfcType = "Roof"; roof.Label = "ShortRoof"
sb = Draft.makeRectangle(4000, 4000); slab = Arch.makeStructure(sb, height=200); slab.IfcType = "Slab"; slab.Label = "ShortSlab"
d.recompute(); nc.Shape = uncut

s = registry.call("state", {})
print(json.dumps(s))
check("state ok", s.get("ok") and s["counts"].get("Wall") == 7, s.get("counts"))
check("state ref", registry.call("state", {"ref": "S"})["object"]["props"].get("Length") == "6.00 m")
check("state full", len(registry.call("state", {"detail": "full"})["objects"]) >= 8)
check("state bad ref", registry.call("state", {"ref": "nope"})["ok"] is False)

a = registry.call("analyze", {})
print(json.dumps(a, indent=1))
check("summary line", "error" in a["summary"] and "warning" in a["summary"], a["summary"])
check("gap found", find(a, "gap") and "W" in find(a, "gap")[0]["where"], find(a, "gap"))
check("unit error tiny wall height", find(a, "height", "error") and "Tiny" in find(a, "height", "error")[0]["where"])
check("window outside host", any("WinOut" in f["where"] and "outside" in f["what"] for f in a["findings"]))
check("window beyond end", any("WinEnd" in f["where"] and "beyond" in f["what"] for f in a["findings"]))
check("window not cutting", any("WinNoCut" in f["where"] and "does not cut" in f["what"] for f in a["findings"]), [f for f in a["findings"] if "WinNoCut" in f["where"]])
check("unreachable room", find(a, "unreachable", "error") and "RoomB" in find(a, "unreachable")[0]["where"] + find(a, "unreachable")[-1]["where"])
check("door ok (no door errors)", not any("Door1" in f["where"] and f["level"] == "error" for f in a["findings"]), [f for f in a["findings"] if "Door1" in f["where"]])
check("room no door", find(a, "no door") and any("Room" in f["where"] for f in find(a, "no door")))
check("small room", find(a, "small") and "Closet" in find(a, "small")[0]["where"])
check("roof short", find(a, "roof does not cover"))
check("slab short", find(a, "past the slab"))
check("ref filter", all("Tiny" in f["where"] for f in registry.call("analyze", {"ref": "Tiny"})["findings"]))
check("checks subset", registry.call("analyze", {"checks": ["units"]})["findings"] and not find(registry.call("analyze", {"checks": ["units"]}), "gap"))
check("bad check", registry.call("analyze", {"checks": "zzz"})["ok"] is False)
check("look headless", registry.call("look", {})["ok"] is False and "GUI" in registry.call("look", {})["error"])
FreeCAD.closeDocument("fx")

# ---- real house copy
src = os.path.expanduser("~/workarea/ai-cad/cases/04_house/house.FCStd")
dst = "/tmp/aibridge_house_copy.FCStd"; shutil.copy(src, dst)
h = FreeCAD.openDocument(dst); h.recompute()
s = registry.call("state", {})
print("HOUSE STATE", json.dumps(s, separators=(",", ":")))
print("TOKENS state ~", len(json.dumps(s, separators=(",", ":"))) // 4)
check("house state", s["counts"].get("Wall") == 4)
a = registry.call("analyze", {})
print("HOUSE ANALYZE", json.dumps(a, indent=1))
print("FAILS:", F)
_harness.finish(F)
