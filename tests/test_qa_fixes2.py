"""Regression checks for QA findings pass 2: tools-11/25/30/32/33/36/38 and headless bim-17/29/30/39."""
import json, os, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "AIBridge"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import _harness
import FreeCAD
from aibridge import replay, server
server.load_tools()
replay.ROOT = tempfile.mkdtemp()
bad = []
def rpc(_t, **a):
    return server.handle_line(json.dumps({"id": 1, "tool": _t, "args": a}))["result"]
def check(c, m, extra=None):
    print(("ok   " if c else "FAIL ") + m + ("" if c or extra is None else "  -> %s" % (extra,)))
    if not c: bad.append(m)
def G(label):
    d = FreeCAD.ActiveDocument
    h = d.getObjectsByLabel(label)
    return h[0] if h else d.getObject(label)

# ---- tools-11: openings stay clear of the adjoining wall at a corner
rpc("new_doc", name="C11")
rpc("walls_from_rect", width="6m", depth="4m", name="R")
r = rpc("door", wall="R", segment=1, offset="3.1m", name="End")
check(not r["ok"] and "max offset 3.00 m" in r["hint"], "tools-11: door into the corner refused with max offset", r)
r = rpc("door", wall="R", segment=1, offset="3m", name="End")
check(r["ok"], "tools-11: door at the max offset fits", r)
r = rpc("door", wall="R", segment=0, offset="50mm")
check(not r["ok"] and "100 mm" in r["hint"], "tools-11: door at the segment start refused (corner body)", r)
r = rpc("window", wall="R", segment=0, at="6m,0", name="AtEnd")
check(r["ok"] and abs(G("AtEnd").Shape.BoundBox.XMax - 5900) < 1, "tools-11: at= near a corner is clamped clear of it", r)
rpc("walls_from_rect", width="6m", depth="4m", name="In", align="inside", origin="10m,0")
r = rpc("door", wall="In", segment=1, offset="3m")
check(not r["ok"] and "max offset 2.90 m" in r["hint"], "tools-11: inside walls: clear length ends at the inner face", r)
rpc("walls_from_rect", width="6m", depth="4m", name="Out", align="outside", origin="20m,0")
r = rpc("door", wall="Out", segment=1, offset="3.1m")
check(r["ok"], "tools-11: outside walls: the full drawn length is clear", r)
r = rpc("wall", points="0,10m; 5m,10m", name="Open")
r = rpc("door", wall="Open", offset="0")
check(r["ok"], "tools-11: open wall end has no corner", r)

# ---- tools-25: slab/roof/room from a wall on a level join that level
rpc("new_doc", name="C25")
rpc("level", name="L0", elevation="1m", height="3.2m")
rpc("walls_from_rect", width="6m", depth="4m", name="H", level="L0")
s, rf, rm = rpc("slab", ref="H", name="S"), rpc("roof", ref="H", name="Rf"), rpc("room", name="Rm", ref="H")
grp = [o.Label for o in G("L0").Group]
check(all(x in grp for x in ("H", "S", "Rf", "Rm")), "tools-25: S, Rf, Rm are in level L0", grp)
check(rm["ok"] and "3.20 m high" in rm["summary"], "tools-25: room takes the level height", rm)
check(s["ok"] and abs(G("S").Shape.BoundBox.ZMax - 1000) < 1, "tools-25: slab top at the level elevation", s)
st = json.dumps(rpc("state")["tree"])
check("(ungrouped)" not in st, "tools-25: state lists nothing ungrouped", st[:300])
r = rpc("slab", outline="30m,0; 34m,0; 34m,3m", name="Free")
check("Free" not in [o.Label for o in G("L0").Group], "tools-25: outline-made slab is not pulled into a level")

# ---- tools-30: get_prop uses the shared unit formatting
rpc("new_doc", name="C30")
rpc("walls_from_rect", width="6m", depth="4m", name="H")
rpc("door", wall="H", segment=0, offset="1m")
rpc("room", name="Rm", polygon="0,0; 4m,0; 4m,3m; 0,3m")
r = rpc("get_prop", ref="Rm", prop="Area")
check(r["value"] == "12.00 m2", "tools-30: area as m2", r)
r = rpc("get_prop", ref="H", prop="Placement")
check(r["value"] == "pos 0 mm, 0 mm, 0 mm", "tools-30: placement with units", r)
r = rpc("get_prop", ref="Door")
txt = json.dumps(r["props"])
check(r["props"].get("Area") == "1.89 m2" and " at 0x" not in txt and "IfcData" not in txt and "mm^2" not in txt,
      "tools-30: listing has no addresses, IfcData or raw mm^2", txt[:400])
check(r["props"].get("Height") == "2.10 m" and r["props"].get("Hosts") == ["H"], "tools-30: lengths and links stay readable", r["props"])
rot = rpc("get_prop", ref=G("Door").Base.Name, prop="Placement")["value"]
check(rot.startswith("pos ") and "rot " in rot and "deg" in rot, "tools-30: rotated placement shows its angle", rot)

# ---- tools-32: wall tool and state name the same lines
rpc("new_doc", name="C32")
a = rpc("walls_from_rect", width="10m", depth="8m", align="inside", name="In")
b = rpc("walls_from_rect", width="10m", depth="8m", align="outside", name="Out", origin="20m,0")
check("36.00 m total (drawn line), centreline 35.20 m, outside 10.00 m x 8.00 m" in a["summary"], "tools-32: inside summary", a["summary"])
check("centreline 36.80 m, outside 10.40 m x 8.40 m" in b["summary"] and b["centreline"] == "36.80 m", "tools-32: outside summary", b["summary"])
items = rpc("state")["tree"]["items"]
check(any("In: 35.20 m long (centreline), outside 10.00 m x 8.00 m" in x for x in items)
      and any("Out: 36.80 m long (centreline), outside 10.40 m x 8.40 m" in x for x in items), "tools-32: state matches", items)

# ---- tools-33: roof/slab coverage per connected house
rpc("new_doc", name="C33")
for nm, org in (("A", "0,0"), ("B", "20m,0")):
    rpc("walls_from_rect", width="10m", depth="8m", name=nm, origin=org)
    rpc("roof", ref=nm, overhang="300mm")
    rpc("slab", ref=nm)
r = rpc("analyze", checks="roof_slab")
check(r["summary"].startswith("0 errors, 0 warnings"), "tools-33: two houses, no false warnings", r)
rpc("walls_from_rect", width="6m", depth="4m", name="C", origin="40m,0")
rpc("roof", outline="40m,0; 44m,0; 44m,4m; 40m,4m", name="Short", elevation="3m")
r = rpc("analyze", checks="roof_slab")
check(any(x["where"] == "Short" and "+X" in x["what"] for x in r["findings"]), "tools-33: a roof short of its own house still warns", r)
rpc("wall", points="10m,4m; 14m,4m", name="Link")  # touches A: same house
r = rpc("analyze", checks="roof_slab")
check(any(x["where"] == "Roof" and "+X" in x["what"] for x in r["findings"]), "tools-33: walls touching a house belong to it", r)

# ---- tools-36: stair riser/tread rules
rpc("new_doc", name="C36")
r = rpc("stairs", start="0,0", steps=2, height="3m")
check(not r["ok"] and "too steep" in r["error"] and "15 steps" in r["hint"], "tools-36: 1.5 m risers refused", r)
r = rpc("stairs", start="0,5m", steps=50, height="3m", name="Fifty")
check(r["ok"] and r.get("warnings") and "riser 60 mm" in r["summary"], "tools-36: 60 mm risers warn in the result", r)
r = rpc("stairs", start="5m,0", height="3m", name="Good")
check(r["ok"] and "warning" not in r["summary"], "tools-36: default stairs have no warning", r)
r = rpc("stairs", start="10m,0", height="3m", tread="400mm", name="Long")
check(r["ok"] and "tread 400 mm" in r["summary"], "tools-36: long treads warn", r)
r = rpc("analyze")
w = [x for x in r["findings"] if x["what"].startswith("stair")]
check({x["where"] for x in w} == {"Fifty", "Long"}, "tools-36: analyze reports the bad stairs only", w)
r = rpc("stairs", start="0,10m", steps=5, height="1m", tread="11in")
check(r["ok"] and "warning" not in r["summary"], "tools-36: 8\" risers, 11\" treads accepted", r)

# ---- tools-38: copy/array may not stack openings
rpc("new_doc", name="C38")
rpc("walls_from_rect", width="8m", depth="6m", name="H")
rpc("door", wall="H", segment=0, offset="1m")
r = rpc("copy", refs="Door", offset="500mm,0")
check(not r["ok"] and "overlap" in r["error"] and "larger offset" in r["hint"] and "900 mm" in r["hint"], "tools-38: overlapping copy refused", r)
n0 = len(FreeCAD.ActiveDocument.Objects)
r = rpc("array", refs="Door", cols=3, dx="500mm")
check(not r["ok"] and "spacing" in r["hint"] and len(FreeCAD.ActiveDocument.Objects) == n0, "tools-38: overlapping array refused, nothing left", r)
r = rpc("array", refs="Door", cols=3, dx="1m")
check(r["ok"], "tools-38: array with room between doors works", r)
r = rpc("copy", refs="Door", offset="0,6m")
check(r["ok"], "tools-38: copy to the opposite wall works", r)
r = rpc("analyze", checks="openings")
check(not [x for x in r["findings"] if "overlap" in x["what"]], "tools-38: no overlapping openings", r)

# ---- bim-17: angular dimension Angle without the GUI
import Draft
d = FreeCAD.newDocument("B17")
ad = Draft.make_angular_dimension(FreeCAD.Vector(0, 0, 0), [30, 120], FreeCAD.Vector(500, 500, 0))
d.recompute()
check(abs(ad.Angle.Value - 90) < 1e-6, "bim-17: angular dimension Angle 90 deg headless", ad.Angle)
ad.FirstAngle, ad.LastAngle = 300, 30
d.recompute()
check(abs(ad.Angle.Value - 90) < 1e-6, "bim-17: angle across 0 deg", ad.Angle)

# ---- bim-29: WebGL export without the GUI, unsaved and saved
import Arch
from importers import importWebGL
d = FreeCAD.newDocument("B29")
w = Arch.makeWall(Draft.make_line(FreeCAD.Vector(0, 0, 0), FreeCAD.Vector(4000, 0, 0)), width=200, height=3000)
d.recompute()
tmp = tempfile.mkdtemp()
for saved in (False, True):
    if saved:
        d.saveAs(os.path.join(tmp, "w.FCStd"))
    out = os.path.join(tmp, "w%d.html" % saved)
    try:
        ok = importWebGL.export([w], out) and os.path.getsize(out) > 1000 and '"position_x"' in open(out).read()
    except Exception as e:
        ok = False
        print("   ", type(e).__name__, e)
    check(ok, "bim-29: WebGL export headless (saved=%s)" % saved)

# ---- bim-30: SH3D import without the GUI (+ the headless door/window inversion)
from importers import importSH3D, importSH3DHelper
d = FreeCAD.newDocument("B30")
try:
    importSH3D.insert(os.path.join(os.path.dirname(importSH3D.__file__), "Sample.sh3d"), d.Name)
    walls = [o for o in d.Objects if Draft.getType(o) == "Wall"]
    check(len(walls) > 10, "bim-30: SH3D sample imports headless (%d walls)" % len(walls))
except Exception as e:
    check(False, "bim-30: SH3D import raised %s: %s" % (type(e).__name__, e))
FreeCAD.setActiveDocument(d.Name)
win = Arch.makeWindowPreset("Simple door", 900, 2100, 100, 100, 100, 200, 100, 0, 50)
d.recompute()
parts0 = list(win.WindowParts)
importSH3DHelper._headless_window_vp(win).invertOpening()
check(win.ViewObject is None and win.WindowParts != parts0, "bim-30: door opening inverted without a view provider")

# ---- bim-39: TechDraw BIM view in Solid mode without the GUI
d = FreeCAD.newDocument("B39")
w = Arch.makeWall(Draft.make_rectangle(6000, 4000, face=False), width=200, height=3000)
d.recompute()
sec = Arch.makeSectionPlane([w])
sec.Placement = FreeCAD.Placement(FreeCAD.Vector(0, 0, 1500), FreeCAD.Rotation())
d.recompute()
page = d.addObject("TechDraw::DrawPage", "Page")
t = d.addObject("TechDraw::DrawSVGTemplate", "T")
t.Template = os.path.join(FreeCAD.getResourceDir(), "Mod/TechDraw/Templates/ISO/A3_Landscape_ISO5457_minimal.svg")
page.Template = t
v = d.addObject("TechDraw::DrawViewArch", "AV")
v.Source, v.RenderMode = sec, "Solid"
page.addView(v)
d.recompute()
check("Invalid" not in v.State and "<path" in v.Symbol and "fill:#cccccc" in v.Symbol, "bim-39: Solid render headless", (v.State, len(v.Symbol)))

print("FAILS:", bad)
print("ALL OK" if not bad else "SOME FAILED")
_harness.finish(bad)
