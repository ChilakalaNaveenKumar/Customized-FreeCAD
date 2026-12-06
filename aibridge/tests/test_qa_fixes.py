"""Regression checks for the QA findings (qa/findings_tools.jsonl, gui-9, audit 15 units)."""
import json, os, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "AIBridge"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import _harness
import FreeCAD
from aibridge import replay, server, units
server.load_tools()
replay.ROOT = tempfile.mkdtemp()
bad = []
def rpc(_t, **a):
    return server.handle_line(json.dumps({"id": 1, "tool": _t, "args": a}))["result"]
def check(c, m):
    print(("ok   " if c else "FAIL ") + m)
    if not c: bad.append(m)
def near(a, b, tol=0.01):
    return abs(a - b) < tol
def G(label):
    d = FreeCAD.ActiveDocument
    h = d.getObjectsByLabel(label)
    return h[0] if h else d.getObject(label)
def err(r):
    return r.get("summary", "") if r.get("ok") else "%s | %s" % (r.get("error"), r.get("hint"))

# ---- units (tools-1, 2, 3, 4, 7, 31, audit 15)
L = units.length
check(near(L("12'-6\""), 3810) and near(L("12'6\""), 3810), "tools-1: 12'-6\" == 12'6\" == 3810 mm")
for s in ("3 metres", "1 metre", "1 met", "1 mtre", "3 furlongs"):
    try:
        v = L(s)
        check(s in ("3 metres", "1 metre"), "tools-2: %r read as %s" % (s, v))
    except units.UnitError as e:
        check(s not in ("3 metres", "1 metre") and e.hint, "tools-2: %r rejected with hint" % s)
check(near(L("3 metres"), 3000) and near(L("1 metre"), 1000), "tools-2: metre words read")
for s, mm in (('3 1/2"', 88.9), ("12' 6 1/2\"", 3822.7), ("12 feet", 3657.6), ("3 meters", 3000), ("10 inches", 254),
              ("1 yard", 914.4), ("-1'6\"", -457.2), ("-0'6\"", -152.4), ("-12'6\"", -3810), ("1,200mm", 1200),
              ("2,5m", 2500), ("1/2\"", 12.7), ("12 ft 6 in", 3810)):
    try:
        check(near(L(s), mm), "units %r = %s mm (%s)" % (s, mm, L(s)))
    except units.UnitError as e:
        check(False, "units %r raised %s" % (s, e))
for v in (float("nan"), float("inf"), True):
    try:
        L(v); check(False, "tools-3: %r accepted" % v)
    except units.UnitError:
        check(True, "tools-3: %r rejected" % v)
check(near(units.angle("6/12", ratio=True), 26.565, 0.001) and near(units.angle("6:12", ratio=True), 26.565, 0.001), "tools-7: pitch 6/12")
check(units.fmt_len(-0.0) == "0 mm" and units.fmt_len(999.96) == "1.00 m", "tools-31: %s / %s" % (units.fmt_len(-0.0), units.fmt_len(999.96)))
check(units.fmt_ftin(3810) == "12'-6\"" and units.fmt_ftin(88.9) == '3 1/2"' and units.fmt_ftin(6096) == "20'-0\"", "fmt_ftin")
for s in ("5m", "1m,2m,3m,4m", "1m 2m"):
    try:
        units.point(s); check(False, "tools-5: point %r accepted" % s)
    except units.UnitError:
        check(True, "tools-5: point %r rejected" % s)

rpc("new_doc", name="Q")
d = FreeCAD.ActiveDocument
r = rpc("wall", points="0,0; 5m,0", height="3 metres", name="M")
check(r["ok"] and near(G("M").Shape.BoundBox.ZLength, 3000, 1), "tools-2: wall height '3 metres': " + err(r))
r = rpc("wall", points="0,0; 5m,0", height="1 met")
check(not r["ok"] and "hint" in r, "tools-2: '1 met' -> UnitError with hint: " + err(r))
r = rpc("walls_from_rect", width="4m", depth="3m", origin="5m")
check(not r["ok"] and "x,y" in r["error"], "tools-5: 1-coordinate origin refused: " + err(r))
r = rpc("stairs", start="0,0", direction="north")
check(not r["ok"] and "45deg" in r.get("hint", ""), "tools-6: direction hint: " + err(r))
r = rpc("roof", outline="0,0; 10m,0; 10m,6m; 0,6m", pitch="6/12", name="PR")
check(r["ok"] and "26.57 deg" in r["summary"], "tools-7: roof pitch 6/12: " + err(r))
r = rpc("delete", refs="PR")
rpc("delete", refs="M")

# ---- booleans (tools-8)
r = rpc("wall", points="0,0; 5m,0; 5m,3m", closed="false", name="W8")
check(r["ok"] and not G("W8").Base.Closed, "tools-8: closed='false' stays open")
r = rpc("slab", outline="20m,0; 24m,0; 24m,4m; 20m,4m", top="false", name="S8")
check(r["ok"] and near(G("S8").Shape.BoundBox.ZMin, 0, 1), "tools-8: top='false' puts slab above z: " + err(r))

# ---- refs and names (tools-9, 14, 43, 28)
r = rpc("door", wall=123)
check(not r["ok"] and "label" in r["error"] and "hint" in r, "tools-9: non-string ref: " + err(r))
r = rpc("wall", points="0,10m; 5m,10m", name=123)
check(r["ok"] and r["id"] == "123", "tools-9: numeric name becomes text: " + err(r))
r = rpc("wall", points="0,12m; 5m,12m", name="123")
check(not r["ok"] and "already exists" in r["error"], "tools-14: duplicate name refused: " + err(r))
r = rpc("wall", points="0,14m; 5m,14m", name=" Kitchen ")
check(r["ok"] and r["id"] == "Kitchen" and rpc("get_prop", ref="Kitchen")["ok"], "tools-43: name trimmed")

# ---- door at far point (tools-10)
rpc("walls_from_rect", width="6m", depth="4m", origin="40m,0", name="R")
r = rpc("door", wall="R", at="90m,50m")
check(not r["ok"] and "from wall R" in r["error"], "tools-10: far at= refused: " + err(r))
r = rpc("door", wall="R", at="43m,0")
check(r["ok"], "tools-10: at= on the wall still works: " + err(r))

# ---- roof/slab refs (tools-12, 13)
r = rpc("roof", ref="W8")
check(not r["ok"] and "enclose" in r["error"], "tools-12: roof on open wall refused: " + err(r))
r = rpc("slab", ref="W8")
check(not r["ok"] and "enclose" in r["error"], "tools-12: slab on open wall refused: " + err(r))
rpc("walls_from_rect", width="8m", depth="6m", origin="60m,0", name="H13")
rpc("room", name="Rm13", ref="H13")
rpc("slab", ref="H13", name="S13")
r = rpc("slab", ref="Rm13", name="FromRoom")
check(r["ok"] and "45.24 m2" in r["summary"], "tools-13: slab from room: " + err(r))
r = rpc("slab", ref="S13", name="FromSlab", elevation="3m")
check(r["ok"] and "50.84 m2" in r["summary"], "tools-13: slab from slab: " + err(r))
r = rpc("roof", ref="Rm13", name="RoofRm")
check(r["ok"], "tools-13: roof from room: " + err(r))

# ---- set_prop (tools-15, 24, 27, gui-9)
r = rpc("wall", points="0,20m; 5m,20m", name="Kit")
rpc("wall", points="0,25m; 5m,25m", name="Wall")
r = rpc("set_prop", ref="Kit", prop="Height", value="2.5m")
check(r["ok"] and r["id"] == "Kit", "tools-15: set_prop returns the label: %s" % r.get("id"))
r = rpc("set_prop", ref="Kit", prop="Width", value="-300mm")
check(not r["ok"], "tools-24: negative width refused: " + err(r))
r = rpc("set_prop", ref="Kit", prop="Height", value="0")
check(not r["ok"], "tools-24: zero height refused: " + err(r))
r = rpc("set_prop", ref="Kit", prop="Base", value=None)
check(not r["ok"] and "Base" in r["error"], "tools-27: Base=None refused: " + err(r))
r = rpc("delete", refs="Kit baseline")
check(not r["ok"] and "used by Kit" in r["error"], "tools-27: deleting a used baseline refused: " + err(r))
r = rpc("set_prop", ref="RoofRm", prop="Overhang", value="0.6m")
check(r["ok"] and all(near(x, 600) for x in G("RoofRm").Overhang), "gui-9: list property from '0.6m': " + err(r))

# ---- move / delete (tools-16, 17, 18, 19, 26, 39)
rpc("walls_from_rect", width="6m", depth="4m", origin="0,40m", name="H")
x0 = G("H").Shape.BoundBox.XMin
r = rpc("move", refs=["H", "H"], by="1m,0")
check(r["ok"] and near(G("H").Shape.BoundBox.XMin - x0, 1000, 1), "tools-16: duplicate refs move once")
r = rpc("move", refs="H", by="0,0,1m")
check(r["ok"] and r["summary"].endswith("1.00 m"), "tools-17: z in summary: " + err(r))
rpc("move", refs="H", by="0,0,-1m")
r = rpc("move", refs=[], by="1m,0")
check(not r["ok"] and "refs" in r["error"], "tools-18: empty move refused")
n0 = len(replay.steps(d))
r = rpc("delete", refs=[])
check(not r["ok"] and not [s for s in replay.steps(d)[n0:] if s["result"].get("ok")], "tools-18: empty delete refused, nothing recorded as done")
r = rpc("door", wall="H", segment=0, offset="1m", name="D19")
w = G("H")
old, new = FreeCAD.Vector(2450, 40000, 1000), FreeCAD.Vector(4450, 40000, 1000)  # H was moved 1 m in x above
r = rpc("move", refs="D19", by="2m,0")
check(r["ok"] and w.Shape.isInside(old, 0.1, True) and not w.Shape.isInside(new, 0.1, True),
      "tools-19: moving a door re-cuts the wall: " + err(r))
r = rpc("window", wall="H", segment=2, offset="1m", name="W26")
r = rpc("delete", refs=["H", "H"])
left = [o.Label for o in d.Objects if o.Label in ("D19", "W26", "H", "H baseline")]
check(r["ok"] and not left and "D19" in r["summary"], "tools-16/26: delete dedups and takes hosted openings: %s %s" % (err(r), left))
rpc("level", name="L1", elevation="3m")
rpc("wall", points="0,60m; 4m,60m", level="L1", name="LW")
r = rpc("move", refs="L1", by="0,0,1m")
check(r["ok"] and near(G("L1").Placement.Base.z, 4000) and near(G("LW").Shape.BoundBox.ZMin, 4000, 1), "tools-39: level move carries its walls: " + err(r))

# ---- reshape (tools-21, 22, 23)
rpc("walls_from_rect", width="6m", depth="4m", origin="0,70m", name="H21")
rpc("door", wall="H21", segment=0, offset="1m", name="D21")
r = rpc("reshape", ref="H21", points="10m,80m; 14m,80m; 14m,83m; 10m,83m")
c = G("D21").Shape.BoundBox.Center
a21 = rpc("analyze", checks="openings", ref="D21")
check(r["ok"] and near(c.x, 11450, 5) and near(c.y, 80000, 5) and not [x for x in a21["findings"] if x["level"] == "error"],
      "tools-21: door follows its segment on reshape: %s %s %s" % (err(r), c, a21["findings"]))
rpc("window", wall="H21", segment=3, offset="1m", name="W21")
r = rpc("reshape", ref="H21", points="10m,80m; 14m,80m; 14m,83m")
check(not r["ok"] and "W21" in r["error"], "tools-21: reshape removing an opening's segment refused: " + err(r))
rpc("walls_from_rect", width="6m", depth="4m", origin="0,90m", name="H22")
r = rpc("reshape", ref="H22", points="0,90m; 3m,90m; 3m,93m")
check(r["ok"] and "10.24 m" in r["summary"], "tools-22: closed length counts the closing segment: " + err(r))
rpc("wall", points="0,100m; 5m,100m", name="W23")
r = rpc("reshape", ref="W23", points="0,0; 0,0")
check(not r["ok"] and "coincide" in r["error"], "tools-23: coincident points refused: " + err(r))

# ---- stairs, rect (tools-35, 37)
rpc("level", name="L2", elevation="10m", height="2.6m")
r = rpc("stairs", start="0,120m", level="L2", name="St")
check(r["ok"] and near(G("St").Shape.BoundBox.ZMax - 10000, 2600 - 2600 / 15.0, 2), "tools-35: stairs take the level height: " + err(r))
r = rpc("walls_from_rect", width=10, depth=8, name="Tiny")
check(not r["ok"] and "room inside" in r["error"], "tools-37: rect smaller than the walls refused: " + err(r))

# ---- analyze / state (tools-20, 34, 42)
rpc("walls_from_rect", width="6m", depth="4m", origin="0,130m", name="H20")
rpc("door", wall="H20", segment=0, offset="1m", name="D20")
dr = G("D20")
pl = FreeCAD.Placement(dr.Base.Placement); pl.Base = pl.Base + FreeCAD.Vector(2000, 0, 0); dr.Base.Placement = pl
d.recompute()  # wall keeps its old hole (what tools-19 used to do)
r = rpc("analyze", checks="openings", ref="D20")
check(any("does not cut" in x["what"] for x in r["findings"]), "tools-20: uncut opening reported: %s" % r["findings"])
rpc("wall", points="0,140m; 5m,140m", name="X", height="3mm")
rpc("wall", points="0,145m; 5m,145m", name="X2", height="3mm")
r = rpc("analyze", checks="units", ref="X")
check([x["where"] for x in r["findings"]] == ["X"], "tools-34: ref filter is exact: %s" % [x["where"] for x in r["findings"]])
r = rpc("state")
check("Pipe Segment" not in r["counts"] and r["counts"].get("Railing") == 2, "tools-42: railings counted as Railing: %s" % r["counts"])

# ---- documents (tools-28, 29, 40, 41)
r = rpc("replay_list", last=0)
check(not r["ok"], "tools-41: last=0 refused")
p = os.path.join(tempfile.mkdtemp(), "house.fcstd")
r = rpc("save_doc", path=p)
check(r["ok"] and os.path.exists(p) and not os.path.exists(p + ".FCStd"), "tools-40: lower-case .fcstd kept: " + err(r))
r = rpc("select", refs=[])
check(not r["ok"] and "GUI" in r["error"] and "hint" in r, "tools-29: select headless has a hint")
for n in list(FreeCAD.listDocuments()):
    FreeCAD.closeDocument(n)
r = rpc("get_prop", ref="Wall")
check(not r["ok"] and "new_doc" in r.get("hint", "") and not FreeCAD.listDocuments(), "tools-28: get_prop without a doc creates none: " + err(r))
r = rpc("state")
check(not r["ok"] and "new_doc" in r.get("hint", ""), "tools-29: state without a doc has a hint")

# ---- imperial summaries (tools-44)
rpc("new_doc", name="Imp")
r = rpc("walls_from_rect", width="20'", depth="15'", height="9'", thickness="6\"", name="HI")
check(r["ok"] and r["segments"][0] == "20'-0\"" and "6\" thick" in r["summary"], "tools-44: wall summary in ft-in: " + err(r))
r = rpc("door", wall="HI", segment=0, offset="4'", width="3'", height="6'8\"")
check(r["ok"] and "3'-0\" x 6'-8\"" in r["summary"], "tools-44: door summary in ft-in: " + err(r))
r = rpc("walls_from_rect", width="4m", depth="3m", origin="20m,0", name="HM")
check(r["ok"] and "4.00 m" in r["summary"], "metric call right after stays metric: " + err(r))
FreeCAD.ActiveDocument.UnitSystem = "Building US (ft-in, sqft, cft)"
r = rpc("state")
check("13'-1 1/2\"" in json.dumps(r["tree"]) or "'-" in json.dumps(r["tree"]), "tools-44: imperial doc schema -> state in ft-in")

print("FAILED: %s" % bad if bad else "ALL OK")
_harness.finish(bad)
