"""paint, component and parts_sheet (no other test calls them): results against sizes worked out by hand from the
part definitions (capacitor: can r5 x 16, sleeve r5.1, seal 1 below, leads 20 long; ISO 4762 M3 head 5.5 x 3)."""
import json, math, os, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "AIBridge"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import _harness
import FreeCAD, Part
from FreeCAD import Vector
from aibridge import replay, server
server.load_tools()
replay.ROOT = tempfile.mkdtemp()
bad = []
PI = math.pi


def rpc(_t, **a):
    return server.handle_line(json.dumps({"id": 1, "tool": _t, "args": a}))["result"]


def check(c, m):
    print(("ok   " if c else "FAIL ") + m)
    if not c:
        bad.append(m)


def S(r):
    return r.get("summary") or "%s | %s" % (r.get("error"), r.get("hint"))


def fails(r, word):
    return not r["ok"] and word.lower() in S(r).lower()


def O(lbl):
    return FreeCAD.ActiveDocument.getObjectsByLabel(lbl)[0]


def near(a, b, tol=1e-6):
    return abs(a - b) <= tol


def col(o, want):
    """An object's painted colour against 0..1 floats (colours are stored in 8 bits)."""
    return "AIPaint" in o.PropertiesList and all(abs(a - b) <= 0.5 / 255 for a, b in zip(tuple(o.AIPaint)[:3], want))


# ------------------------------------------------------------------ paint
rpc("new_doc", name="RvPaint")
d = FreeCAD.ActiveDocument
for lbl in ("A", "B", "C"):
    o = d.addObject("Part::Feature", lbl)
    o.Shape = Part.makeBox(10, 10, 10)
    o.Label = lbl
d.recompute()
r = rpc("paint", refs="A", color="#ff8000")
check(r["ok"] and col(O("A"), (1.0, 128 / 255.0, 0.0)) and "AIPaint" not in O("B").PropertiesList,
      "paint #ff8000 on A only: %s" % S(r))
check(r["ok"] and "A" in S(r) and "#ff8000" in S(r), "the summary names the object and the colour")
r = rpc("paint", refs="A, B", color="0,128,255")
check(r["ok"] and col(O("A"), (0.0, 128 / 255.0, 1.0)) and col(O("B"), (0.0, 128 / 255.0, 1.0)),
      "comma list and r,g,b in 0..255: both repainted: %s" % S(r))
r = rpc("paint", refs='["B", "C"]', color="0.2,0.4,0.6")
check(r["ok"] and col(O("B"), (0.2, 0.4, 0.6)) and col(O("C"), (0.2, 0.4, 0.6)) and col(O("A"), (0.0, 128 / 255.0, 1.0)),
      "JSON list and r,g,b in 0..1; A keeps its colour: %s" % S(r))
r = rpc("undo")
check(r["ok"] and col(O("B"), (0.0, 128 / 255.0, 1.0)) and "AIPaint" not in O("C").PropertiesList,
      "undo takes the last paint back")
r = rpc("paint", refs="A", color="not a colour")
check(fails(r, "unknown colour") and "#rrggbb" in str(r.get("hint")) and col(O("A"), (0.0, 128 / 255.0, 1.0)),
      "unknown colour refused, nothing changed: %s" % S(r))
r = rpc("paint", refs="A, Nobody", color="#00ff00")
check(not r["ok"] and col(O("A"), (0.0, 128 / 255.0, 1.0)), "unknown object refused and A is not left half-painted: %s" % S(r))

# ------------------------------------------------------------------ component
rpc("new_doc", name="RvComp")
d = FreeCAD.ActiveDocument


def world(lbl):
    return Part.getShape(O(lbl)).BoundBox


def kids(lbl):
    return [c for c in O(lbl).Group if "AIPart" in c.PropertiesList]


r = rpc("component", kind="capacitor", name="C1")
bb = world("C1")
check(r["ok"] and r["parts"] == 5 and r["fixings"] == 0, "capacitor: can, sleeve, seal, two leads: %s" % S(r))
check(near(bb.XLength, 10.2, 1e-3) and near(bb.YLength, 10.2, 1e-3) and near(bb.ZMin, -21) and near(bb.ZMax, 16),
      "capacitor is 10.2 x 10.2, from 21 below to 16 above its seat (%.2f x %.2f, z %.2f..%.2f)" % (
          bb.XLength, bb.YLength, bb.ZMin, bb.ZMax))
names = sorted(c.AIPart for c in kids("C1"))
check(names == ["Can (aluminium)", "Lead +", "Lead -", "Rubber seal", "Sleeve"], "part names: %s" % names)
vol = {c.AIPart: Part.getShape(c).Volume for c in kids("C1")}
check(near(vol["Can (aluminium)"], PI * 25 * 16, 0.01) and near(vol["Lead +"], PI * 0.09 * 20, 1e-3)
      and near(vol["Sleeve"], PI * (5.1 ** 2 - 5.0 ** 2) * 15, 0.01),
      "can %.2f, lead %.3f, sleeve %.2f mm3 match the hand volumes" % (vol["Can (aluminium)"], vol["Lead +"], vol["Sleeve"]))
check("polarity" in S(r) and "10.2 mm x 10.2 mm x 37 mm" in S(r), "summary gives size and the polarity note: %s" % S(r))

r = rpc("component", kind="screw", size="M3", length="10mm", name="S1")
bb = world("S1")
check(r["ok"] and r["parts"] == 0 and r["fixings"] == 1 and near(bb.XLength, 5.5, 1e-3) and near(bb.ZMax, 3)
      and near(bb.ZMin, -10), "M3x10 socket screw: head 5.5 x 3 above, 10 below (%.2f, z %.2f..%.2f): %s" % (
          bb.XLength, bb.ZMin, bb.ZMax, S(r)))
check(r["ok"] and kids("S1")[0].AISpec == "ISO 4762 socket cap M3x10, pitch 0.5 mm" and kids("S1")[0].AIHardware,
      "screw spec text: %s" % (kids("S1")[0].AISpec if r["ok"] else ""))
r = rpc("component", kind="screw", size="M4", length="12mm", head="flat", name="S2")
bb = world("S2")
check(r["ok"] and near(bb.XLength, 8.0, 1e-3) and near(bb.ZLength, 12, 1e-3),
      "M4x12 countersunk: 8 mm head, 12 long overall (%.2f x %.2f): %s" % (bb.XLength, bb.ZLength, S(r)))
r = rpc("component", kind="screw", head="pan")
check(fails(r, "unknown head") and "socket" in str(r.get("hint")), "unknown head refused: %s" % S(r))

n0 = len(d.Objects)
r = rpc("component", kind="strap", at="100,50,20", rotation=90, name="St")
bb = world("St")
check(r["ok"] and near(bb.XLength, 24, 1e-3) and near(bb.YLength, 250, 1e-3) and near(bb.ZLength, 3, 1e-3),
      "strap turned 90 deg: 24 x 250 x 3 (%.1f x %.1f x %.1f): %s" % (bb.XLength, bb.YLength, bb.ZLength, S(r)))
check(near(bb.XMin, 88) and near(bb.YMin, -75) and near(bb.ZMin, 20),
      "strap placed at 100,50,20 (corner %.1f, %.1f, %.1f; hand: 88, -75, 20)" % (bb.XMin, bb.YMin, bb.ZMin))
r = rpc("undo")
check(r["ok"] and len(d.Objects) == n0 and not d.getObjectsByLabel("St"), "undo removes the strap")
r = rpc("component", kind="cap", flip=1, name="C2")
bb = world("C2")
check(r["ok"] and O("C2").AIKind == "capacitor" and near(bb.ZMin, -16) and near(bb.ZMax, 21),
      "alias cap, flipped: 16 below to 21 above (z %.2f..%.2f)" % (bb.ZMin, bb.ZMax))
r = rpc("component", kind="battery", name="Bat")
cells = [c for c in kids("Bat") if c.AIPart.startswith("Cell") and "tab" not in c.AIPart] if r["ok"] else []
check(len(cells) == 4 and all(near(Part.getShape(c).Volume, 72 * 35 * 6.5, 0.01) for c in cells),
      "battery has 4 cells of 72 x 35 x 6.5: %s" % S(r))
r = rpc("component", kind="warp core")
check(fails(r, "unknown component") and "capacitor" in str(r.get("hint")), "unknown kind lists the kinds: %s" % S(r))

# ------------------------------------------------------------------ parts_sheet
rpc("new_doc", name="RvSheet")
d = FreeCAD.ActiveDocument


TOL = 0.06   # round outlines are drawn as chords within diagonal/400 (0.053 mm for the 10 x 10 x 16 can)


def sheets():
    return [o for o in d.Objects if o.Label.endswith("(sheet)")]


r = rpc("parts_sheet")
check(fails(r, "nothing to lay out"), "empty model, no kinds: refused: %s" % S(r))
r = rpc("parts_sheet", kinds='["capacitor"]', origin="100,200")
sh = sorted(sheets(), key=lambda o: o.Shape.BoundBox.XMin)
check(r["ok"] and r["parts"] == 5 and len(sh) == 5, "capacitor sheet: 5 different parts drawn: %s" % S(r))
if len(sh) == 5:
    order = [o.Label.replace(" (sheet)", "") for o in sh]
    check(order[:3] == ["Sleeve", "Can (aluminium)", "Rubber seal"] and sorted(order[3:]) == ["Lead +", "Lead -"],
          "biggest outline first: %s" % order)
    size = {o.Label: (o.Shape.BoundBox.XLength, o.Shape.BoundBox.YLength, o.Shape.BoundBox.ZLength) for o in sh}
    can, lead = size["Can (aluminium) (sheet)"], size["Lead + (sheet)"]
    check(near(can[0], 10, TOL) and near(can[1], 10, TOL) and can[2] < 1e-6,
          "the can is drawn flat at true size, a 10 mm circle (%.2f x %.2f)" % can[:2])
    check(near(size["Sleeve (sheet)"][0], 10.2, TOL) and near(lead[0], 0.6, TOL) and near(lead[1], 0.6, TOL),
          "sleeve 10.2 and lead 0.6 across (%.2f, %.2f)" % (size["Sleeve (sheet)"][0], lead[0]))
    check(near(sh[0].Shape.BoundBox.XMin, 100, TOL) and all(near(o.Shape.BoundBox.YMax, 200, TOL) for o in sh[:3]),
          "the sheet starts at origin 100,200 and the row hangs from y=200 (x %.3f)" % sh[0].Shape.BoundBox.XMin)
    check(all(near(o.Shape.BoundBox.YMin, 199, TOL) for o in sh[3:]),
          "parts under 1 mm get a 1 mm cell: the 0.6 mm leads sit on y=199")
    gaps = [b.Shape.BoundBox.XMin - a.Shape.BoundBox.XMax for a, b in zip(sh, sh[1:])]
    check(min(gaps) >= 4 - 0.01, "parts are apart by at least the 4 mm default gap: %s" % [round(g, 1) for g in gaps])
r = rpc("parts_sheet", kinds="capacitor", origin="100,200", gap="30mm")
sh = sorted(sheets(), key=lambda o: o.Shape.BoundBox.XMin)
check(r["ok"] and len(sh) == 5, "drawn again: the old sheet is replaced, not doubled (%d outlines)" % len(sh))
if len(sh) == 5:
    rows = {}
    for o in sh:
        rows.setdefault(round(o.Shape.BoundBox.YMax, 1), []).append(o)
    gaps = [b.Shape.BoundBox.XMin - a.Shape.BoundBox.XMax for row in rows.values() for a, b in zip(row, row[1:])]
    check(gaps and min(gaps) >= 30 - 0.01, "gap=30mm is kept between neighbours: %s" % [round(g, 1) for g in gaps])
r = rpc("undo")
check(r["ok"] and len(sheets()) == 5, "undo of the second sheet leaves the first (%d outlines)" % len(sheets()))

r = rpc("parts_sheet", kinds='["battery"]', origin="0,0")
lab = [o.Label for o in sheets()]
check(r["ok"] and lab.count("Foam separator x3 (sheet)") == 1 and lab.count("XT60 contact x2 (sheet)") == 1,
      "repeated parts are drawn once with their count: %s" % S(r))
foam = [o for o in sheets() if o.Label.startswith("Foam separator")]
check(len(foam) == 1 and near(foam[0].Shape.BoundBox.XLength, 68, 0.01) and near(foam[0].Shape.BoundBox.YLength, 31, 0.01),
      "foam separator outline is 68 x 31")
cells = [o for o in sheets() if o.Label.startswith("Cell") and "tab" not in o.Label]
check(len(cells) == 4 and all(near(o.Shape.BoundBox.XLength, 72, 0.01) and near(o.Shape.BoundBox.YLength, 35, 0.01)
                              for o in cells), "four cell outlines, each 72 x 35")
r = rpc("parts_sheet", kinds='["warp_core"]')
check(fails(r, "unknown component"), "unknown kind refused: %s" % S(r))

# from assemblies that are in the model
rpc("new_doc", name="RvSheet2")
d = FreeCAD.ActiveDocument
rpc("component", kind="capacitor", name="C1", at="500,0,0")
rpc("component", kind="strap", name="St")
r = rpc("parts_sheet", refs="C1", origin="0,-300")
check(r["ok"] and r["parts"] == 5 and len(sheets()) == 5, "refs=C1: only the capacitor's 5 parts: %s" % S(r))
r = rpc("parts_sheet", origin="0,-300")
lab = sorted(o.Label for o in sheets())
check(r["ok"] and r["parts"] == 7 and "Strap (sheet)" in lab and "Buckle (sheet)" in lab,
      "no refs: every assembly in the model (5 + 2 parts): %s" % S(r))
strap = [o for o in sheets() if o.Label == "Strap (sheet)"]
check(len(strap) == 1 and near(strap[0].Shape.BoundBox.XLength, 250, 0.01) and near(strap[0].Shape.BoundBox.YLength, 20, 0.01),
      "strap outline is 250 x 20")
r = rpc("parts_sheet", refs="Nobody")
check(not r["ok"], "unknown assembly refused: %s" % S(r))
_harness.summary(bad, "FAILS: %s" % bad)
