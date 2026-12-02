# Headless checks for the OFFSET / COPY / MIRROR / ST / SE / status-bar fixes. Run: freecadcmd test_fixes.py
import sys, types
HERE = "/Users/chilakalanaveenkumar/workarea/ai-cad/addon"
sys.path.insert(0, HERE + "/AutoCADFeel")
import FreeCAD
from FreeCAD import Vector as V
sys.modules.setdefault("FreeCADGui", types.ModuleType("FreeCADGui"))
fails = []


def check(label, ok, extra=""):
    print(("PASS " if ok else "FAIL ") + label + (" " + str(extra) if extra else ""))
    if not ok:
        fails.append(label)


import Draft, Arch, Part
from acadfeel import aliases, offsetcmd, mirrorcmd, stairs, section

# aliases
check("ST / SE point at the add-on commands", aliases.ALIASES["ST"][1] == "ACADFeel_Stairs" and aliases.ALIASES["SE"][1] == "ACADFeel_Section",
      (aliases.ALIASES["ST"], aliases.ALIASES["SE"]))
check("O / CO / MI unchanged", aliases.ALIASES["O"][1] == "Draft_Offset" and aliases.ALIASES["CO"][:2] == ("copy", "Draft_Move") and aliases.ALIASES["MI"][1] == "Draft_Mirror")

# OFFSET: typed distance kept, typed side point drives Draft's offset direction
doc = FreeCAD.newDocument("OffT")
pl = Draft.make_wire([V(0, 3000, 0), V(4000, 3000, 0), V(4000, 5000, 0), V(0, 5000, 0)], closed=True, face=False)
doc.recompute()
calls = []


class FakeOffset:
    featureName = "Offset"
    running = True
    call = None
    mode = "Wire"
    dvec = None
    npts = None

    def __init__(self, obj):
        self.sel, self.shape = obj, obj.Shape
        self.wp = types.SimpleNamespace(axis=V(0, 0, 1))

    def numericRadius(self, rad):
        calls.append(rad)
        d = V(self.dvec); d.normalize(); d.multiply(rad)
        self.made = Draft.offset(self.sel, d, copy=True)
        doc.recompute()


fake = FakeOffset(pl)
FreeCAD.activeDraftCommand = fake
offsetcmd.tick()
check("offset: prompt asks for distance or side", "distance" in offsetcmd.prompt()[0].lower(), offsetcmd.prompt())
check("offset: 500mm is kept as the distance", offsetcmd.handle("500mm").startswith("offset distance") and offsetcmd._s["dist"] == 500.0)
check("offset: 1'6\" parses to 457.2 mm", offsetcmd.handle("1'6\"") and abs(offsetcmd._s["dist"] - 457.2) < 1e-6, offsetcmd._s["dist"])
check("offset: prompt now asks for the side", "side" in offsetcmd.prompt()[0].lower(), offsetcmd.prompt())
offsetcmd.handle("500")
msg = offsetcmd.handle("2000,6000")  # above the top edge -> outside
bb = fake.made.Shape.BoundBox
check("offset: outside side point -> 500 mm bigger all round", calls == [500.0] and abs(bb.XLength - 5000) < 1 and abs(bb.YLength - 3000) < 1, (calls, bb))
check("offset: original kept (copy)", doc.getObject(pl.Name) is not None and abs(pl.Shape.BoundBox.XLength - 4000) < 1)
calls.clear()
offsetcmd.handle("2000,4000")  # inside the rectangle
bb = fake.made.Shape.BoundBox
check("offset: inside side point -> 500 mm smaller", abs(bb.XLength - 3000) < 1 and abs(bb.YLength - 1000) < 1, bb)
offsetcmd._s["dist"] = None
calls.clear()
offsetcmd.handle("2000,5300")  # through point, no distance typed
check("offset: through point uses its distance (300)", calls and abs(calls[0] - 300) < 1e-6, calls)
try:
    offsetcmd.handle("@1,1"); ok = False
except ValueError:
    ok = True
check("offset: relative side point rejected with a message", ok)
try:
    offsetcmd.handle("0"); ok = False
except ValueError:
    ok = True
check("offset: zero distance rejected", ok)
fake.running = False
offsetcmd._s["dist"] = 500.0
check("offset: before an object is picked the prompt asks to select it", offsetcmd.prompt()[0].startswith("Select object"), offsetcmd.prompt())

def side_case(label, pts, closed, face, pt, outward):
    o = Draft.make_wire([V(x, y, 0) for x, y in pts], closed=closed, face=face); doc.recompute()
    f = FakeOffset(o)
    FreeCAD.activeDraftCommand = f
    offsetcmd.tick()
    offsetcmd.handle("500mm")
    offsetcmd.handle("%g,%g" % pt)
    ob, nb = o.Shape.BoundBox, f.made.Shape.BoundBox
    grew = nb.XMin < ob.XMin - 1 and nb.YMin < ob.YMin - 1 and nb.XMax > ob.XMax + 1 and nb.YMax > ob.YMax + 1
    shrank = nb.XMin > ob.XMin + 1 and nb.YMin > ob.YMin + 1 and nb.XMax < ob.XMax - 1 and nb.YMax < ob.YMax - 1
    check("offset side: %s -> %s" % (label, "outward" if outward else "inward"), grew if outward else shrank, nb)


TRI = [(0, 3000), (4000, 3000), (4000, 5000)]
RECT = [(0, 3000), (4000, 3000), (4000, 5000), (0, 5000)]
for face in (False, True):
    tag = " (face)" if face else ""
    side_case("triangle, point above hypotenuse -1000,4000" + tag, TRI, True, face, (-1000, 4000), True)
    side_case("triangle, point beyond corner -500,2500" + tag, TRI, True, face, (-500, 2500), True)
    side_case("triangle, point right of 4000,4000 edge" + tag, TRI, True, face, (4600, 4000), True)
    side_case("triangle, inside 3000,3500" + tag, TRI, True, face, (3000, 3500), False)
    side_case("rectangle, beyond corner -1000,2000" + tag, RECT, True, face, (-1000, 2000), True)
    side_case("rectangle, above 2000,6000" + tag, RECT, True, face, (2000, 6000), True)
    side_case("rectangle, inside 2000,4000" + tag, RECT, True, face, (2000, 4000), False)
    side_case("rectangle reversed, inside 3500,3300" + tag, RECT[::-1], True, face, (3500, 3300), False)
# open L: the offset copy should land on the side of the typed point, also near the corner
for label, pt, above in (("outside corner -300,-300", (-300, -300), False), ("inside corner 300,300", (300, 300), True),
                         ("below first leg 2000,-400", (2000, -400), False), ("left of 2nd leg reversed", (-400, 2000), False)):
    pts = [(3000, 0), (0, 0), (0, 3000)] if "reversed" not in label else [(0, 3000), (0, 0), (3000, 0)]
    o = Draft.make_wire([V(x, y, 0) for x, y in pts], closed=False, face=False); doc.recompute()
    f = FakeOffset(o); FreeCAD.activeDraftCommand = f; offsetcmd.tick()
    offsetcmd.handle("500"); offsetcmd.handle("%g,%g" % pt)
    nb = f.made.Shape.BoundBox
    check("offset side: open L, %s" % label, (nb.XMin > 400 and nb.YMin > 400) if above else (nb.XMin < -400 and nb.YMin < -400), nb)

FreeCAD.activeDraftCommand = None
offsetcmd.tick()
check("offset: state cleared when Offset ends", offsetcmd._s["dist"] is None and offsetcmd.prompt() is None)
FreeCAD.closeDocument(doc.Name)

# MIRROR: independent Draft object, source kept, one undo step; Y erases
check("mirror: Enter / N keep, Y erases, other re-asks", [mirrorcmd.answer(x) for x in ("", "n", "No", "y", "YES", "maybe")] == [False, False, False, True, True, None])
doc = FreeCAD.newDocument("MirT"); doc.UndoMode = 1
ln = Draft.make_line(V(0, 0, 0), V(3200, 0, 0)); doc.recompute()
n0 = len(doc.Objects)
made, skipped = mirrorcmd.apply(doc, [ln.Name], V(0, -1000, 0), V(1000, -1000, 0), V(0, 0, 1))
m = made[0]
ys = sorted(round(v.Point.y) for v in m.Shape.Vertexes)
check("mirror: result is a Draft wire, not Part::Mirroring", Draft.get_type(m) in ("Wire", "Line") and m.TypeId != "Part::Mirroring", (Draft.get_type(m), m.TypeId))
check("mirror: geometry mirrored about y=-1000", ys == [-2000, -2000] and abs(m.Shape.Length - 3200) < 1e-6, ys)
check("mirror: source kept and untouched", doc.getObject(ln.Name) is not None and abs(ln.Shape.BoundBox.YMin) < 1e-9 and not ln.InList)
doc.undo()
check("mirror: undo removes it in one step", len(doc.Objects) == n0, len(doc.Objects))
ln_name = ln.Name
box = doc.addObject("Part::Box", "B"); box.Placement.Base = V(100, 0, 0); doc.recompute()
made, _ = mirrorcmd.apply(doc, [box.Name, ln.Name], V(0, 0, 0), V(0, 10, 0), V(0, 0, 1), erase=True)
check("mirror Y: solids become Part::Feature, sources erased", any(o.TypeId == "Part::Feature" and abs(o.Shape.BoundBox.XMax + 100) < 1e-6 for o in made)
      and doc.getObject("B") is None and doc.getObject(ln_name) is None, [(o.TypeId, o.Shape.BoundBox) for o in made])
try:
    mirrorcmd.apply(doc, [], V(1, 1, 0), V(1, 1, 0), V(0, 0, 1)); ok = False
except ValueError:
    ok = True
check("mirror: coincident points rejected", ok)
FreeCAD.closeDocument(doc.Name)

# STAIRS: start + direction, height = level / wall height
run, ang, n = stairs.layout((0, 0), (0, 4000), 3000, 4500)
check("stairs layout: run 4000 along +Y, 17 risers for 3000", abs(run - 4000) < 1e-9 and abs(ang - 90) < 1e-9 and n == 17, (run, ang, n))
check("stairs layout: zero-length direction falls back to default run", stairs.layout((5, 5), (5, 5), 2438.4, 4500)[0] == 4500)
arch = FreeCAD.ParamGet("User parameter:BaseApp/Preferences/Mod/Arch")
old = arch.GetFloat("WallHeight", 3000.0)
arch.SetFloat("WallHeight", 2438.4)
check("stairs height: WA wall height when no level", stairs.default_height(None) == 2438.4)
check("stairs height: level height wins", stairs.default_height(types.SimpleNamespace(Height=FreeCAD.Units.Quantity(2800, FreeCAD.Units.Length))) == 2800)
doc = FreeCAD.newDocument("StT"); doc.UndoMode = 1
s = stairs.make(V(1000, 2000, 0), V(1000, 6000, 0))
bb = s.Shape.BoundBox
check("stairs: starts at the picked point, runs towards the second", abs(bb.YMin - 2000) < 300 and abs(bb.YMax - 6000) < 300 and abs(bb.Center.x - 1000) < 1, bb)
check("stairs: height from the wall height, not at the origin", abs(s.Height.Value - 2438.4) < 1e-6 and abs(bb.ZMax - 2438.4) < 200 and bb.XMin > 0, (s.Height, bb))
doc.undo()
check("stairs: one undo step", len(doc.Objects) == 0, [o.Name for o in doc.Objects])
arch.SetFloat("WallHeight", old)
FreeCAD.closeDocument(doc.Name)

# SECTION: plan cut through all BIM objects
doc = FreeCAD.newDocument("SeT"); doc.UndoMode = 1
w = Draft.make_wire([V(0, 0, 0), V(6000, 0, 0), V(6000, 4000, 0), V(0, 4000, 0)], closed=True, face=False)
wall = Arch.makeWall(w, width=200, height=3000)
rect = Draft.make_rectangle(6000, 4000); slab = Arch.makeStructure(rect, height=200); slab.IfcType = "Slab"
slab.Placement.Base = V(0, 0, -200)
doc.recompute()
objs = section.bim_objects(doc)
check("section: BIM objects found (wall + slab), wire / rectangle left out", sorted(o.Name for o in objs) == sorted([wall.Name, slab.Name]), [o.Name for o in objs])
sp, plan = section.plan_cut(doc)
check("section: horizontal plan cut at floor + 1.2 m", plan and abs(sp.Placement.Base.z - 1200) < 1e-6 and sp.Placement.Rotation.isIdentity(), sp.Placement)
check("section: centred on the model, cuts all BIM objects", abs(sp.Placement.Base.x - 3000) < 150 and set(sp.Objects) == set(objs), sp.Placement.Base)
sp2, _ = section.plan_cut(doc, [wall])
check("section: selection is respected", list(sp2.Objects) == [wall])
doc2 = FreeCAD.newDocument("SeEmpty")
try:
    section.plan_cut(doc2); ok = False
except ValueError:
    ok = True
check("section: empty model gives a message, no empty plane", ok and not doc2.Objects)
FreeCAD.closeDocument(doc2.Name)
FreeCAD.closeDocument(doc.Name)

# status bar footprint (pure)
try:
    from acadfeel import statusbar
    fp = statusbar.footprint([(0, 0, 6096, 1000), (500, -500, 2000, 4572)])
    check("status bar: footprint spans all selected boxes", fp == (6096, 5072), fp)
    check("status bar: no boxes -> no footprint", statusbar.footprint([]) is None)
except ImportError as ex:
    print("SKIP status bar (needs Qt):", ex)

print("FAILS_FIXES:", fails)
