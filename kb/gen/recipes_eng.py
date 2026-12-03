"""Engineering and add-on recipes: PartDesign, Sketcher, TechDraw, FEM, CAM, Spreadsheet, measuring, exchange
formats, Fasteners, Gears, SheetMetal, Reinforcement, Cables, dodo pipes, Lattice2, Curves. Each snippet is run and
checked during the build; a failing one is reported in COVERAGE.md. Run inside the app with `fcad python`."""


def add(r):
    r("pd_body_pad", "PartDesign body from a constrained sketch, padded", "Parametric solid: a Body, a fully "
      "constrained rectangle sketch on XY, padded to a thickness. Edit the sketch/pad later and everything updates.",
      """
import Sketcher
body = doc.addObject("PartDesign::Body", "Body")
sk = body.newObject("Sketcher::SketchObject", "Sketch")
sk.AttachmentSupport = (body.Origin.OriginFeatures[3], [""])   # XY_Plane
sk.MapMode = "FlatFace"
p = [V(0, 0, 0), V(60, 0, 0), V(60, 40, 0), V(0, 40, 0)]
for i in range(4):
    sk.addGeometry(Part.LineSegment(p[i], p[(i + 1) % 4]), False)
for i in range(4):
    sk.addConstraint(Sketcher.Constraint("Coincident", i, 2, (i + 1) % 4, 1))
sk.addConstraint(Sketcher.Constraint("Horizontal", 0)); sk.addConstraint(Sketcher.Constraint("Horizontal", 2))
sk.addConstraint(Sketcher.Constraint("Vertical", 1)); sk.addConstraint(Sketcher.Constraint("Vertical", 3))
sk.addConstraint(Sketcher.Constraint("DistanceX", 0, 1, 0, 2, 60))
sk.addConstraint(Sketcher.Constraint("DistanceY", 1, 1, 1, 2, 40))
sk.addConstraint(Sketcher.Constraint("Coincident", 0, 1, -1, 1))       # corner on the origin
pad = body.newObject("PartDesign::Pad", "Pad")
pad.Profile = sk
pad.Length = 10
doc.recompute()
""", steps=["Body = doc.addObject('PartDesign::Body')", "sketch = body.newObject('Sketcher::SketchObject'), attach "
            "to XY_Plane, MapMode FlatFace", "add geometry + constraints until solve() == 0 and DoF 0",
            "pad = body.newObject('PartDesign::Pad'); pad.Profile = sketch; pad.Length"],
      tags="partdesign part design body sketch pad extrude parametric constrained block plate mechanical",
      check="assert abs(pad.Shape.Volume - 60*40*10) < 1 and sk.solve() == 0", wb="PartDesign",
      related=["recipe:pd_pocket_hole", "recipe:pd_fillet_chamfer"])

    r("pd_pocket_hole", "Pocket a through hole into a PartDesign pad", "Cut a round hole through a padded plate with a "
      "sketch on its top face and a Pocket (Type ThroughAll).", """
import Sketcher
body = doc.addObject("PartDesign::Body", "Body")
base = body.newObject("PartDesign::AdditiveBox", "Plate")
base.Length, base.Width, base.Height = 60, 40, 10
doc.recompute()
top = [i for i, f in enumerate(base.Shape.Faces, 1) if abs(f.normalAt(0, 0).z - 1) < 1e-6][0]
sk = body.newObject("Sketcher::SketchObject", "HoleSketch")
sk.AttachmentSupport = (base, ["Face%d" % top]); sk.MapMode = "FlatFace"
doc.recompute()
sk.addGeometry(Part.Circle(V(30, 20, 0), V(0, 0, 1), 4), False)
sk.addConstraint(Sketcher.Constraint("Diameter", 0, 8))
pocket = body.newObject("PartDesign::Pocket", "Hole")
pocket.Profile = sk; pocket.Type = "ThroughAll"
doc.recompute()
""", tags="pocket hole cut drill through partdesign plate", wb="PartDesign",
      check="assert pocket.Shape.isValid() and abs(pocket.Shape.Volume - (60*40*10 - 3.14159265*16*10)) < 2",
      pitfalls=["sketch on a face: AttachmentSupport=(feature, ['FaceN']), find N by the face normal; face numbers "
                "change when earlier features change (topological naming) - prefer datum planes for robust models"])

    r("pd_fillet_chamfer", "Fillet and chamfer edges of a PartDesign solid", "Round the vertical edges and chamfer the "
      "top edges of a block.", """
body = doc.addObject("PartDesign::Body", "Body")
box = body.newObject("PartDesign::AdditiveBox", "Block")
box.Length, box.Width, box.Height = 50, 30, 20
doc.recompute()
vert = ["Edge%d" % i for i, e in enumerate(box.Shape.Edges, 1) if abs(e.tangentAt(e.FirstParameter).z) > 0.99]
fil = body.newObject("PartDesign::Fillet", "Fillet")
fil.Base = (box, vert); fil.Radius = 4
doc.recompute()
top = ["Edge%d" % i for i, e in enumerate(fil.Shape.Edges, 1)
       if abs(e.BoundBox.ZMin - 20) < 1e-6 and abs(e.BoundBox.ZMax - 20) < 1e-6 and e.Curve.TypeId == "Part::GeomLine"]
ch = body.newObject("PartDesign::Chamfer", "Chamfer")
ch.Base = (fil, top); ch.Size = 1
doc.recompute()
""", tags="fillet round chamfer bevel edges partdesign", wb="PartDesign",
      check="assert ch.Shape.isValid() and ch.Shape.Volume < 50*30*20")

    r("pd_revolution", "Revolve a sketch profile into a turned part", "A lathe-style part (shaft with a collar) from a "
      "half profile sketched on XZ and revolved about the Z axis.", """
body = doc.addObject("PartDesign::Body", "Body")
sk = body.newObject("Sketcher::SketchObject", "Profile")
sk.AttachmentSupport = (body.Origin.OriginFeatures[4], [""]); sk.MapMode = "FlatFace"   # XZ_Plane
pts = [V(0, 0, 0), V(10, 0, 0), V(10, 20, 0), V(16, 20, 0), V(16, 26, 0), V(10, 26, 0), V(10, 60, 0), V(0, 60, 0)]
for i in range(len(pts)):
    sk.addGeometry(Part.LineSegment(pts[i], pts[(i + 1) % len(pts)]), False)
rev = body.newObject("PartDesign::Revolution", "Turned")
rev.Profile = sk; rev.ReferenceAxis = (sk, ["V_Axis"]); rev.Angle = 360
doc.recompute()
""", tags="revolve revolution lathe turned shaft axis partdesign", wb="PartDesign",
      check="assert rev.Shape.isValid() and abs(rev.Shape.BoundBox.ZLength - 60) < 1e-3")

    r("pd_polar_pattern", "Polar pattern of a hole around a flange", "Six bolt holes around a disc with "
      "PartDesign::PolarPattern.", """
body = doc.addObject("PartDesign::Body", "Body")
disc = body.newObject("PartDesign::AdditiveCylinder", "Disc")
disc.Radius, disc.Height = 40, 8
hole = body.newObject("PartDesign::SubtractiveCylinder", "Bolt")
hole.Radius, hole.Height = 3.3, 8
hole.Placement.Base = V(30, 0, 0)
doc.recompute()
pat = body.newObject("PartDesign::PolarPattern", "Holes")
pat.Originals = [hole]; pat.Axis = (body.Origin.OriginFeatures[2], [""]); pat.Angle = 360; pat.Occurrences = 6
doc.recompute()
""", tags="pattern polar circular array holes flange bolt circle partdesign", wb="PartDesign",
      check="assert pat.Shape.isValid() and len([f for f in pat.Shape.Faces if f.Surface.TypeId=='Part::GeomCylinder']) >= 7")

    r("techdraw_sheet_dxf", "2D engineering drawing: TechDraw page, three views, a dimension, DXF out",
      "Put a part on an A4 drawing sheet with front/top/right projections and a dimension, then export DXF. "
      "PDF export runs inside the app (TechDrawGui.exportPageAsPdf).", """
import TechDraw, os, tempfile
box = doc.addObject("Part::Box", "Part"); box.Length, box.Width, box.Height = 80, 50, 30
page = doc.addObject("TechDraw::DrawPage", "Page")
tpl = doc.addObject("TechDraw::DrawSVGTemplate", "Template")
tdir = os.path.join(App.getResourceDir(), "Mod", "TechDraw", "Templates", "ISO", "A4_Landscape_TD.svg")
if not os.path.exists(tdir):
    tdir = os.path.join(App.getResourceDir(), "share", "Mod", "TechDraw", "Templates", "ISO", "A4_Landscape_TD.svg")
tpl.Template = tdir; page.Template = tpl
grp = doc.addObject("TechDraw::DrawProjGroup", "Views"); page.addView(grp)
grp.Source = [box]
for v in ("Front", "Top", "Right"):
    grp.addProjection(v)
grp.Scale = 1.0
doc.recompute()
front = [v for v in grp.Views if v.Type == "Front"][0]
dim = TechDraw.makeDistanceDim(front, "DistanceX", V(0, 0, 0), V(80, 0, 0))
doc.recompute()
out = os.path.join(tempfile.gettempdir(), "kb_drawing.dxf")
TechDraw.writeDXFPage(page, out)
""", tags="techdraw drawing blueprint sheet views projection dimension dxf pdf engineering 2d plan", wb="TechDraw",
      check="assert os.path.getsize(out) > 1000 and len(grp.Views) == 3")

    r("fem_static_ccx", "Stress test: FEM static analysis with CalculiX", "Fix one end of a steel beam, push the "
      "other with 1 kN, mesh with gmsh, solve with CalculiX (bundled), read max displacement and von Mises stress.",
      """
import ObjectsFem
from femmesh.gmshtools import GmshTools
from femtools import ccxtools
beam = doc.addObject("Part::Box", "Beam"); beam.Length, beam.Width, beam.Height = 100, 10, 10
doc.recompute()
an = ObjectsFem.makeAnalysis(doc, "Analysis")
sol = ObjectsFem.makeSolverCalculiXCcxTools(doc, "Solver"); an.addObject(sol)
mat = ObjectsFem.makeMaterialSolid(doc, "Steel")
mat.Material = {"Name": "Steel", "YoungsModulus": "210000 MPa", "PoissonRatio": "0.3", "Density": "7900 kg/m^3"}
an.addObject(mat)
xmin = [i for i, f in enumerate(beam.Shape.Faces, 1) if abs(f.CenterOfMass.x) < 1e-6][0]
xmax = [i for i, f in enumerate(beam.Shape.Faces, 1) if abs(f.CenterOfMass.x - 100) < 1e-6][0]
fix = ObjectsFem.makeConstraintFixed(doc, "Fixed"); fix.References = [(beam, "Face%d" % xmin)]; an.addObject(fix)
load = ObjectsFem.makeConstraintForce(doc, "Load"); load.References = [(beam, "Face%d" % xmax)]
load.Force = 1000; load.Direction = (beam, ["Edge1"]); load.Reversed = False; an.addObject(load)
mesh = ObjectsFem.makeMeshGmsh(doc, "Mesh"); mesh.Shape = beam; mesh.CharacteristicLengthMax = 5; an.addObject(mesh)
doc.recompute()
GmshTools(mesh).create_mesh()
fea = ccxtools.FemToolsCcx(an, sol)
fea.update_objects(); fea.setup_working_dir(); fea.setup_ccx()
msg = fea.check_prerequisites()
fea.write_inp_file(); fea.ccx_run(); fea.load_results()
res = [o for o in an.Group if o.isDerivedFrom("Fem::FemResultObject")][0]
max_disp = max(res.DisplacementLengths); max_vm = max(res.vonMises)
""", tags="fem simulation stress strain displacement load force fixed calculix ccx gmsh mesh von mises strength",
      wb="Fem", check="assert not msg and max_disp > 0 and max_vm > 0",
      pitfalls=["References are (object, 'FaceN'): pick faces by position, numbers change when the shape changes",
                "units: the solver works in mm, N, MPa; give Young's modulus as '210000 MPa'"])

    r("cam_profile_job", "CNC: CAM job with a profile cut around a part", "Create a CAM Job for a plate (default "
      "5 mm end mill) and a Profile operation that cuts its outline; the operation's Path holds the G-code moves.",
      """
from Path.Main import Job as PathJob
from Path.Op import Profile as PathProfile
plate = doc.addObject("Part::Box", "Plate"); plate.Length, plate.Width, plate.Height = 80, 50, 6
doc.recompute()
job = PathJob.Create("Job", [plate])
op = PathProfile.Create("Profile")
doc.recompute()
moves = [c for c in op.Path.Commands if c.Name in ("G0", "G1", "G2", "G3")]
""", tags="cam cnc gcode milling router toolpath profile job endmill machining", wb="CAM",
      check="assert len(moves) > 5")

    r("spreadsheet_parameters", "Parameter table driving a model (Spreadsheet + expressions)", "Keep the main "
      "dimensions in a spreadsheet with aliases and bind object properties to them, so one edit resizes the model.",
      """
sheet = doc.addObject("Spreadsheet::Sheet", "Params")
sheet.set("A1", "Length"); sheet.set("B1", "120 mm"); sheet.setAlias("B1", "length")
sheet.set("A2", "Width"); sheet.set("B2", "45 mm"); sheet.setAlias("B2", "width")
box = doc.addObject("Part::Box", "Part")
box.setExpression("Length", "Params.length"); box.setExpression("Width", "Params.width")
doc.recompute()
sheet.set("B1", "150 mm"); doc.recompute()
""", tags="spreadsheet parameters table expression variables parametric design driven dimensions",
      wb="Spreadsheet", check="assert abs(box.Length.Value - 150) < 1e-6 and abs(box.Width.Value - 45) < 1e-6")

    r("measure_mass_cog", "Measure volume, mass, centre of gravity, bounding box, distance", "Read physical "
      "properties of a solid and the clearance between two parts.", """
a = doc.addObject("Part::Cylinder", "Shaft"); a.Radius, a.Height = 10, 100
b = doc.addObject("Part::Box", "Block"); b.Placement.Base = V(30, 0, 0)
doc.recompute()
density = 7.85e-6          # steel, kg/mm^3
mass = a.Shape.Volume * density
cog = a.Shape.CenterOfMass
gap = a.Shape.distToShape(b.Shape)[0]
bb = a.Shape.BoundBox
""", tags="measure mass weight volume area centre of gravity center of mass distance clearance bounding box",
      wb="Part", check="assert abs(gap - 20) < 1e-6 and abs(cog.z - 50) < 1e-6 and mass > 0.2")

    r("exchange_step_stl", "Export STEP/STL/IGES and import STEP", "Save parts for other CAD tools (STEP), 3D "
      "printing (STL) or old systems (IGES); bring STEP models in.", """
import Import, Mesh, tempfile, os
p = doc.addObject("Part::Box", "Part"); doc.recompute()
d = tempfile.gettempdir()
Import.export([p], os.path.join(d, "kb_part.step"))
Mesh.export([p], os.path.join(d, "kb_part.stl"))
p.Shape.exportIges(os.path.join(d, "kb_part.iges"))
n0 = len(doc.Objects)
Import.insert(os.path.join(d, "kb_part.step"), doc.Name)
""", tags="export import step stp stl iges 3d print exchange file format cad", wb="Part",
      check="assert len(doc.Objects) > n0 and os.path.getsize(os.path.join(d,'kb_part.stl')) > 100")

    # ------------------------------------------------------------ add-ons
    r("fasteners_screw_nut", "Real threaded ISO screw and nut (Fasteners add-on)", "Standard fasteners with true "
      "threads from the Fasteners workbench: ISO 4762 socket cap screw M3x8 and an ISO 4032 hex nut.", """
import FastenersCmd
s = doc.addObject("Part::FeaturePython", "Screw")
FastenersCmd.FSScrewObject(s, "ISO4762", None)
s.Diameter = "M3"; s.Length = "8"; s.Thread = True
n = doc.addObject("Part::FeaturePython", "Nut")
FastenersCmd.FSScrewObject(n, "ISO4032", None)
n.Diameter = "M3"; n.Placement.Base = V(0, 0, -8)
doc.recompute()
""", tags="fastener screw bolt nut washer thread iso din m3 m4 m5 standard hardware fasteners addon",
      wb="Fasteners", check="assert s.Shape.isValid() and n.Shape.isValid() and s.Shape.Volume > 50",
      pitfalls=["types are standard codes: ISO4762 socket cap, ISO4017 hex bolt, ISO7380 button head, ISO10642 "
                "countersunk, ISO4032 nut, ISO7089 washer, DIN985 nyloc"])

    r("gears_involute_pair", "Meshing involute spur gears (Gears add-on)", "Two spur gears, module 1, 20 and 40 "
      "teeth, placed at the right centre distance (m*(z1+z2)/2 = 30 mm).", """
from freecad.gears.involutegear import InvoluteGear
g1 = doc.addObject("Part::FeaturePython", "Pinion"); InvoluteGear(g1)
g1.num_teeth = 20; g1.module = "1 mm"; g1.height = "8 mm"
g2 = doc.addObject("Part::FeaturePython", "Wheel"); InvoluteGear(g2)
g2.num_teeth = 40; g2.module = "1 mm"; g2.height = "8 mm"
g2.Placement.Base = V(30, 0, 0)
doc.recompute()
""", tags="gear gears spur involute module teeth pinion wheel transmission gearbox addon", wb="Gears",
      check="assert g1.Shape.isValid() and g2.Shape.isValid() and abs(g2.Shape.BoundBox.XLength - 42) < 1.5",
      pitfalls=["other kinds: freecad.gears.bevelgear.BevelGear, rackgear.RackGear, wormgear.WormGear, "
                "cycloidgear.CycloidGear, timinggear.TimingGear, crowngear.CrownGear"])

    r("rebar_straight_column", "Reinforcement bars in a concrete beam (Reinforcement add-on)", "Straight rebars along "
      "a structural beam face with covers and spacing.", """
import StraightRebar
beam = Arch.makeStructure(length=3000, width=300, height=500)
doc.recompute()
face = [i for i, f in enumerate(beam.Shape.Faces, 1) if abs(f.normalAt(0, 0).y + 1) < 1e-6][0]
bar = StraightRebar.makeStraightRebar(40, ("Bottom Side", 40), 40, 40, 16, True, 4, "Horizontal", beam,
                                      "Face%d" % face)
doc.recompute()
""", tags="rebar reinforcement concrete beam column structural steel bars reinforced", wb="Reinforcement",
      check="assert bar is not None and bar.Amount == 4")

    r("dodo_pipe_line", "Pipes for plumbing / process lines (dodo add-on)", "A straight DN50 steel pipe 1 m long, "
      "the dodo workbench's pipe object (it also makes elbows, flanges, reductions and frame beams).", """
import pCmd
p = pCmd.makePipe(["DN50", 60.3, 3, 1000])
doc.recompute()
""", tags="pipe piping plumbing tube elbow flange dn process line water drain dodo addon", wb="dodo", gui=True,
      check="assert p.Shape.isValid() and abs(p.Shape.BoundBox.ZLength - 1000) < 1")

    r("cables_wire_box", "Electrical installation: cable box and cable (Cables add-on)", "An electrical box and a "
      "cable for building wiring plans, from the Cables workbench.", """
from freecad.cables import archCableBox
box = archCableBox.makeCableBox(diameter=60, depth=45, height=60)
doc.recompute()
""", tags="electrical cable wiring box socket switch light conduit installation building mep cables addon",
      wb="Cables", gui=True, check="assert box is not None and not box.Shape.isNull()")

    r("sheetmetal_base", "Sheet metal part from a sketch (SheetMetal add-on)", "A sheet metal base wall from a "
      "closed sketch; add flanges with SheetMetal walls and unfold to a flat pattern for laser cutting.", """
import SheetMetalBaseCmd, Sketcher
sk = doc.addObject("Sketcher::SketchObject", "Profile")
pts = [V(0, 0, 0), V(100, 0, 0), V(100, 60, 0), V(0, 60, 0)]
for i in range(4):
    sk.addGeometry(Part.LineSegment(pts[i], pts[(i + 1) % 4]), False)
doc.recompute()
base = doc.addObject("Part::FeaturePython", "BaseBend")
SheetMetalBaseCmd.SMBaseBend(base, sk)
doc.recompute()                      # its parameters (Thickness, Radius, Length...) appear on the first recompute
base.Thickness = 2
doc.recompute()
""", tags="sheet metal bend flange unfold flat pattern laser cut enclosure bracket sheetmetal addon",
      wb="SheetMetal", check="assert base.Shape.isValid() and abs(base.Shape.Volume - 100*60*2) < 1")

    r("lattice_array", "Arrays of placements (Lattice2 add-on)", "A polar array of placements, used to repeat a part "
      "around an axis (Lattice2 separates placements from shapes).", """
import lattice2PolarArray as PA
arr = PA.makePolarArray(name="PolarArray")
arr.NumberPolar = 8; arr.Radius = 50
doc.recompute()
""", tags="lattice array pattern repeat placements polar linear lattice2 addon", wb="Lattice2", gui=True,
      check="assert len(arr.Shape.childShapes()) == 8")
