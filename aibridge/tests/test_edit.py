"""edit / typed edits / move_with / align_to on models built by our own tools: before -> after numbers and refusals."""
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
def check(c, m):
    print(("ok   " if c else "FAIL ") + m)
    if not c: bad.append(m)
def S(r):
    return r.get("summary") or "%s | %s" % (r.get("error"), r.get("hint"))
def O(lbl):
    return FreeCAD.ActiveDocument.getObjectsByLabel(lbl)[0]
def bb(lbl):
    return O(lbl).Shape.BoundBox

rpc("new_doc", name="Edit")
d = FreeCAD.ActiveDocument
rpc("level", name="Ground", elevation="0", height="3m")
rpc("level", name="First", elevation="3m", height="3m")
rpc("slab", outline="0,0; 10m,0; 10m,8m; 0,8m", level="Ground", elevation="0", top=False, name="Floor")
rpc("slab", outline="0,0; 10m,0; 10m,8m; 0,8m", level="First", name="First slab")
rpc("walls_from_rect", width="10m", depth="8m", level="Ground", name="Outer")

# ---- generic edit on an Arch wall: alias, hosted door follows, refusals, undo
import Draft
w = [o for o in d.Objects if Draft.getType(o) == "Wall"][0]
r = rpc("door", wall=w.Label, segment=0, offset="2m", width="900mm")
door = r.get("id")
check(r["ok"], "door in wall: %s" % S(r))
r = rpc("edit", ref=w.Label, values="thickness=300mm; height=3.2m")
check(r["ok"] and abs(w.Width.Value - 300) < 1e-6 and abs(w.Height.Value - 3200) < 1e-6,
      "edit wall thickness alias + height: %s" % S(r))
check(any(door in x for x in r.get("dependents", [])), "the door in the wall is reported as changed: %s" %
      r.get("dependents"))
check("volume" in S(r), "shape volume change reported")
r = rpc("edit", ref=w.Label, values="align=sideways")
check(not r["ok"] and "Left" in (r.get("hint") or ""), "bad choice refused with the options: %s" % S(r))
r = rpc("edit", ref=w.Label, values="thikness=200mm")
check(not r["ok"] and "Width" not in r.get("error", "") and "did you mean" in (r.get("hint") or ""),
      "typo suggests names: %s" % S(r))
r = rpc("edit", ref=w.Label, values="height=-1m")
check(not r["ok"] and abs(w.Height.Value - 3200) < 1e-6, "negative length refused, model unchanged: %s" % S(r))
r = rpc("edit", ref=w.Label, values="height=3.5m", dry_run=True)
check(r["ok"] and abs(w.Height.Value - 3200) < 1e-6 and "3.50" in S(r), "dry run changes nothing: %s" % S(r))
rpc("edit", ref=w.Label, prop="Height", value="3.6m")
rpc("undo")
check(abs(w.Height.Value - 3200) < 1e-6, "one undo restores the edit (%.0f)" % w.Height.Value)
r = rpc("edit_options", ref=w.Label, filter="width")
check(r["ok"] and any(x.startswith("Width") for x in r["settable"]), "edit_options lists Width: %s" %
      r.get("settable", [])[:2])

# ---- straight Arch stairs
r = rpc("stairs", start="1m,1m", width="1m", level="Ground", name="Stairs")
st = O("Stairs")
n0, run0 = st.NumberOfSteps, st.Length.Value
r = rpc("stairs_edit", ref="Stairs", width="1.2m", riser="165mm", structure="two stringers")
check(r["ok"] and st.NumberOfSteps == 18 and abs(st.Width.Value - 1200) < 1e-6 and st.Structure == "Two stringers",
      "stairs_edit width/riser/stringers: %s" % S(r))
check(abs(st.Height.Value - 3000) < 1e-6 and abs(st.TreadDepth.Value - 280) < 0.5,
      "total rise kept 3 m, tread kept 280 mm (%d -> %d risers)" % (n0, st.NumberOfSteps))
c = bb("Stairs").Center
check(abs(c.y - 1000) < 30, "width grew about the centre line (centre y %.0f)" % c.y)
r = rpc("edit", ref="Stairs", values="RiserHeight=150mm")
check(not r["ok"] and "computed" in r.get("error", ""), "read-only riser refused: %s" % S(r))
r = rpc("stairs_edit", ref="Stairs", steps=8)
check(not r["ok"] and "steep" in r.get("error", "") and st.NumberOfSteps == 18, "too steep refused: %s" % S(r))
r = rpc("stairs_edit", ref="Stairs", structure="floating")
check(not r["ok"] and "massive" in (r.get("hint") or ""), "unknown structure lists choices: %s" % S(r))
r = rpc("stairs_edit", ref="Stairs", landing="center")
check(r["ok"] and st.Landings == "At center", "landing at centre: %s" % S(r))
rpc("edit", ref="Ground", values="height=3.3m")
r = rpc("stairs_edit", ref="Stairs", to_level="true")
check(r["ok"] and abs(st.Height.Value - 3300) < 1e-6 and 150 <= st.Height.Value / st.NumberOfSteps <= 190,
      "to_level refits the rise to the level: %s" % S(r))
rpc("edit", ref="Ground", values="height=3m")

# ---- shaped (solid) stairs rebuilt from their own call
rpc("stairs_shaped", shape="L", start="6m,1m", direction="+y", width="1m", level="Ground", name="L stairs")
v0 = O("L stairs").Shape.Volume
r = rpc("stairs_edit", ref="L stairs", width="1.2m", steps=20)
ls = O("L stairs")
check(r["ok"] and abs(ls.AIStairWidth.Value - 1200) < 1e-6 and abs(ls.AIRiser.Value - 150) < 1e-6 and
      ls.Shape.Volume > v0, "L stairs rebuilt wider with 20 risers: %s" % S(r))
check(ls in O("Ground").Group, "rebuilt stairs stay on their level")
r = rpc("stairs_edit", ref="L stairs", structure="massive")
check(not r["ok"] and "solid" in r.get("error", ""), "Arch-only options refused on solid stairs: %s" % S(r))

# ---- balcony: slab + railing, swap rods -> glass, widen the edge, move it with what is on it
rpc("slab", outline="10m,2m; 12m,2m; 12m,6m; 10m,6m", level="First", name="Balcony")
r = rpc("railing", ref="Balcony", edges="0,1,2", kind="railing", name="Balcony rail")
rail0 = bb("Balcony rail")
r = rpc("railing_edit", ref="Balcony rail", kind="glass", height="1.1m")
ids = r.get("ids") or []
check(r["ok"] and any("glass" in x for x in ids) and abs(bb("Balcony rail").ZLength - 1100) < 2,
      "railing rods -> glass, 1.1 m: %s" % S(r))
r = rpc("railing_edit", ref="Balcony rail glass", kind="rods")
check(r["ok"] and not [o for o in d.Objects if o.Label == "Balcony rail glass"], "edit from the glass part, back "
      "to rods (glass removed): %s" % S(r))
r = rpc("railing_edit", ref="Balcony rail", kind="chains")
check(not r["ok"] and "glass" in (r.get("hint") or ""), "unknown railing kind lists choices: %s" % S(r))
a0 = O("Balcony").Shape.Volume
r = rpc("slab_edge", ref="Balcony", side="east", by="600mm")
check(r["ok"] and abs(bb("Balcony").XMax - 12600) < 1 and O("Balcony").Shape.Volume > a0 * 1.1,
      "balcony widened 600 mm east: %s" % S(r))
check(abs(bb("Balcony rail").XMax - 12600) < 60 and "railings rebuilt" in S(r),
      "railing followed the new edge (x max %.0f)" % bb("Balcony rail").XMax)
r = rpc("slab_edge", ref="Balcony", side="east", by="-5m")
check(not r["ok"] and abs(bb("Balcony").XMax - 12600) < 1, "edge folding the outline refused: %s" % S(r))
r = rpc("slab_edge", ref="Balcony", thickness="150mm")
check(r["ok"] and abs(bb("Balcony").ZLength - 150) < 1 and abs(bb("Balcony").ZMax - 3000) < 1,
      "thinner balcony keeps its top: %s" % S(r))
rpc("furniture", kind="armchair", at="11m,4m", elevation="3m", name="Chair on balcony")
c0 = O("Chair on balcony").Placement.Base.y
r = rpc("move_with", ref="Balcony", by="0,600mm")
check(r["ok"] and abs(O("Chair on balcony").Placement.Base.y - c0 - 600) < 1e-6 and
      abs(bb("Balcony").YMin - 2600) < 1 and abs(bb("Balcony rail").YMin - 2600) < 60,
      "move_with carries railing and the chair: %s" % S(r))
r = rpc("move_with", ref="Balcony", by="0,0")
check(not r["ok"], "zero move refused: %s" % S(r))

# ---- curtain wall
rpc("curtain_wall", points="0,-2m; 6m,-2m", height="3m", name="CW")
r = rpc("curtain_wall_edit", ref="CW", panel_width="1.5m", mullion="60x200mm", glass="30mm")
cw = O("CW")
check(r["ok"] and cw.VerticalSections == 4 and abs(cw.VerticalMullionWidth.Value - 60) < 1e-6 and
      abs(cw.PanelThickness.Value - 30) < 1e-6, "curtain wall 1.5 m panels, 60x200 mullions: %s" % S(r))
r = rpc("curtain_wall_edit", ref="CW", panel_width="100mm")
check(not r["ok"] and cw.VerticalSections == 4, "panel under 300 mm refused: %s" % S(r))

# ---- roof
rpc("roof", outline="0,0; 10m,0; 10m,8m; 0,8m", level="First", pitch="30deg", name="Roof")
top0 = bb("Roof").ZMax
r = rpc("roof_edit", ref="Roof", pitch="40deg", overhang="500mm")
check(r["ok"] and bb("Roof").ZMax > top0 + 500 and abs(bb("Roof").XMin + 500) < 30,
      "roof pitch 30 -> 40 deg raises the ridge (%.0f -> %.0f), 500 overhang: %s" % (top0, bb("Roof").ZMax, S(r)))
r = rpc("roof_edit", ref="Roof", style="gable")
check(r["ok"] and sum(abs(a - 90) < 1e-6 for a in O("Roof").Angles) == 2, "hip -> gable rebuild: %s" % S(r))
r = rpc("roof_edit", ref="Roof", pitch="95deg")
check(not r["ok"], "pitch over 90 refused: %s" % S(r))

# ---- lift through both slabs, then centred in the building
r = rpc("lift", at="2m,6m", name="Lift")
r = rpc("lift_edit", ref="Lift", center_in="Floor", car="1200x1500mm")
sh = O("Lift shaft").Shape.BoundBox
check(r["ok"] and abs(sh.Center.x - 5000) < 5 and abs(sh.Center.y - 4000) < 5,
      "lift centred on the floor slab: %s" % S(r))
voids = [o for o in d.Objects if o.Label.startswith("Shaft void")]
check(sorted(r.get("voids_in") or []) == ["First slab", "Floor"] and len(voids) == 2 and
      all(abs(v.Shape.BoundBox.Center.x - 5000) < 5 for v in voids), "shaft voids moved with it through both slabs")
check(abs(O("First slab").Shape.Volume - (16e9 - 2000 * 2100 * 200)) < 1e6 and
      abs(bb("Lift car").XLength - 1200) < 1, "slab re-cut for the 2.0 x 2.1 m shaft (%.3f m3), car 1200 wide" % (O("First slab").Shape.Volume / 1e9))
r = rpc("lift_edit", ref="Lift car", shaft="1000x1000mm")
check(not r["ok"] and abs(O("Lift shaft").Shape.BoundBox.Center.x - 5000) < 5, "tight shaft refused, lift kept: %s"
      % S(r))
r = rpc("align_to", ref="Lift", room="Nowhere")
check(not r["ok"], "unknown room refused: %s" % S(r))

# ---- furniture: resize keeps parts and the back against the wall
rpc("plan_room", name="Living", corner="0,0", width="5m", depth="4m")
r = rpc("furniture", kind="sofa", room="Living", against="north", name="Sofa")
sofa = O("Sofa")
from aibridge.tools import interior
b0 = interior.world(sofa, hardware=False).BoundBox
n0 = len(sofa.Group)
r = rpc("furniture_edit", ref="Sofa", width="2.4m", depth="1m", color="teal")
b1 = interior.world(sofa, hardware=False).BoundBox
check(r["ok"] and abs(b1.XLength - b0.XLength - 300) < 30 and abs(b1.YMax - b0.YMax) < 2,
      "sofa 2.1 -> 2.4 m wide, back stays at y=%.0f: %s" % (b1.YMax, S(r)))
check("structure kept" in S(r) and len(sofa.Group) >= n0, "part structure kept (%d -> %d)" % (n0, len(sofa.Group)))
r = rpc("furniture_edit", ref="Sofa", kind="spaceship")
check(not r["ok"] and "sofa" in (r.get("hint") or ""), "unknown kind refused: %s" % S(r))
rpc("wall", points="0,10m; 0,14m", name="WA")
rpc("wall", points="6m,10m; 6m,14m", name="WB")
rpc("furniture", kind="bed", at="1.5m,12m", name="Bed")
r = rpc("align_to", ref="Bed", between="WA,WB", axis="x")
cx = interior.world(O("Bed"), hardware=False).BoundBox.Center.x
check(r["ok"] and abs(cx - 3000) < 5, "bed centred between two walls (x %.0f): %s" % (cx, S(r)))

# ---- gears keep meshing
rpc("gear_pair", module=2, teeth1=20, teeth2=40, width="10mm", name="Gear")
r = rpc("gear_edit", ref="Gear 1", teeth=30, module="2.5mm")
g1, g2 = O("Gear 1"), O("Gear 2")
dist = (g2.Placement.Base - g1.Placement.Base).Length
check(r["ok"] and g1.num_teeth == 30 and abs(g2.module.Value - 2.5) < 1e-9 and abs(dist - 2.5 * 70 / 2) < 1e-6,
      "gear 20 -> 30 teeth, m2.5, mate moved to %.2f: %s" % (dist, S(r)))
r = rpc("gear_edit", ref="Gear 1", teeth=3)
check(not r["ok"] and g1.num_teeth == 30, "3 teeth refused: %s" % S(r))
r = rpc("edit", ref="Gear 2", values="teeth=44")
check(r["ok"] and g2.num_teeth == 44, "generic edit alias teeth -> num_teeth: %s" % S(r))

# ---- a timing pulley has no module: gear_edit still changes its teeth and width
r = rpc("drive_part", kind="pulley", belt="gt2", teeth=20, width="7mm", name="Pul")
r = rpc("gear_edit", ref="Pul", teeth=24, width="9mm")
check(r["ok"] and O("Pul").num_teeth == 24 and abs(O("Pul").height.Value - 9) < 1e-9 and "z24" in S(r),
      "gear_edit on a timing pulley: %s" % S(r))
r = rpc("gear_edit", ref="Pul", module=2)
check(not r["ok"] and "no module" in S(r) and "teeth" in S(r), "a pulley has no module: %s" % S(r))

# ---- steel frame profiles
r = rpc("steel_frame", profile="IPE200", points="20m,0,0; 20m,0,3m; 24m,0,3m", name="Frame")
kg0 = r.get("weight_kg")
r = rpc("profile_edit", ref="Frame", size="240")
check(r["ok"] and r.get("weight_kg", 0) > kg0 and all("240" in m for m in r.get("members", [])),
      "frame IPE200 -> IPE240, weight %.1f -> %s kg: %s" % (kg0, r.get("weight_kg"), S(r)))
r = rpc("profile_edit", ref="Frame", size="IPE999")
check(not r["ok"] and "IPE" in (r.get("hint") or ""), "unknown size lists sizes: %s" % S(r))

# ---- furniture in a room on an upper level stands on that level (3-level house)
rpc("new_doc", name="Storeys")
for nm, z in (("G", "0"), ("F1", "3m"), ("F2", "6m")):
    rpc("level", name=nm, elevation=z, height="3m")
for nm, lv in (("Bed G", "G"), ("Bed F1", "F1"), ("Bed F2", "F2")):
    rpc("plan_room", name=nm, corner="0,0", width="4m", depth="4m", level=lv)
rpc("walls_from_rect", width="4m", depth="4m", level="G", name="Shell")
zs = []
for nm in ("Bed G", "Bed F1", "Bed F2"):
    r = rpc("furniture", kind="bed", room=nm, against="north", name="B " + nm)
    zs.append(O("B " + nm).Placement.Base.z if r["ok"] else None)
check(zs == [0.0, 3000.0, 6000.0], "beds stand on their own levels: %s" % zs)
r = rpc("finish", room="Bed G", floor="oak")
r = rpc("furniture", kind="nightstand", room="Bed G", at="3m,3m", name="NS")
fz = FreeCAD.ActiveDocument
fl_ = [o for o in fz.Objects if getattr(o, "AIFinish", "") == "Bed G" and o.AIFinishPart == "floor"]
check(fl_ and abs(O("NS").Placement.Base.z - fl_[0].Shape.BoundBox.ZMax) < 1e-6,
      "piece in a finished room stands on the floor finish (z %.0f)" % O("NS").Placement.Base.z)

print("ALL OK" if not bad else "FAILS: %s" % bad)
_harness.finish(bad)
