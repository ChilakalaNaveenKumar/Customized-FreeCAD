# Hand-curated recipes. python runs after PRE (import FreeCAD as App, Part, Draft, Arch; V; doc).
R = []
def r(id, title, what, python, steps=None, bridge=None, pitfalls=None, related=None, tags="", check=None, wb="BIM", when=None, gui=False):
    R.append(dict(id="recipe:" + id, title=title, what=what, python=python.strip("\n"), steps=steps or [], bridge=bridge,
                  pitfalls=pitfalls or [], related=related or [], tags=tags, check=check, workbench=wb, when_to_use=when or what, gui_only=gui))

r("wall_from_points", "Wall along a polyline of points", "Build one Arch Wall following a line or polyline through given points (mm).",
"""
pts = [V(0,0,0), V(6000,0,0), V(6000,4000,0)]
line = Draft.makeWire(pts, closed=False, face=False)
wall = Arch.makeWall(line, width=200, height=3000, align="Center")
""",
steps=["make an open Draft wire with face=False", "Arch.makeWall(wire, width=, height=, align=Left|Center|Right)", "doc.recompute()"],
bridge="wall(points=[...], thickness='200mm', height='3m', align='center')",
pitfalls=["pitfall:wire_makeface_solid", "pitfall:bare_numbers_mm"], related=["recipe:walls_closed_rect", "recipe:door_in_wall"], tags="wall polyline points line draw create build",
check="assert abs(wall.Shape.Volume - (6000+4000)*200*3000) < 0.05*wall.Shape.Volume, wall.Shape.Volume")

r("walls_closed_rect", "Closed rectangular walls (room outline)", "Four walls around a rectangle, centred on the outline, as one Wall object.",
"""
rect = Draft.makeRectangle(6000, 4000, face=False)
wall = Arch.makeWall(rect, width=200, height=3000, align="Center")
""",
bridge="walls_from_rect(width='6m', depth='4m', thickness='200mm', align='inside')",
pitfalls=["pitfall:wire_makeface_solid", "pitfall:wall_align_side"], related=["recipe:wall_from_points", "recipe:room_area"], tags="wall rectangle closed room box outline perimeter",
check="assert wall.Shape.isValid() and wall.Shape.Volume < 6000*4000*3000*0.3")

r("wall_align_inside", "Keep a wall inside or outside its line", "Align Left/Right moves the wall body to one side of the base line so inner dimensions stay exact.",
"""
line = Draft.makeWire([V(0,0,0), V(5000,0,0)], face=False)
wall = Arch.makeWall(line, width=200, height=2800, align="Left")
wall.Offset = 0
""",
steps=["Align=Left puts the wall to the left of the line direction", "use Offset to shift further", "for a closed CCW rectangle Left = inside"],
bridge="wall(points=..., align='left')", pitfalls=["pitfall:wall_align_side"], tags="wall align left right inside outside offset")

r("wall_from_sketch_face", "Wall from a sketch or a face", "Walls accept sketches (line walls) or flat faces (height only) as Base.",
"""
sk = doc.addObject("Sketcher::SketchObject", "WallSketch")
sk.addGeometry(Part.LineSegment(V(0,0,0), V(3000,0,0)))
sk.addGeometry(Part.LineSegment(V(3000,0,0), V(3000,2000,0)))
wall = Arch.makeWall(sk, width=150, height=2500)
""", bridge="wall(points=[...])", tags="wall sketch base face", related=["recipe:wall_from_points"])

r("door_in_wall", "Door in a wall at an exact position", "Place a door window-object hosted by a wall at a given distance from the wall start.",
"""
line = Draft.makeWire([V(0,0,0), V(6000,0,0)], face=False)
wall = Arch.makeWall(line, width=200, height=3000)
doc.recompute()
x = 1200  # mm from wall start to the door's left edge
pl = App.Placement(V(x, 0, 0), App.Rotation(V(1,0,0), 90))
door = Arch.makeWindowPreset("Simple door", width=900, height=2100, h1=50, h2=50, h3=0, w1=100, w2=40, o1=0, o2=0, placement=pl)
door.Hosts = [wall]
""",
steps=["measure along the wall base line, not by click", "rotate the preset 90 deg about X so it stands in the XZ plane (wall along X)", "Hosts=[wall] cuts the opening"],
bridge="door(wall='Wall', offset='1.2m', width='900mm', height='2100mm')",
pitfalls=["pitfall:click_placement_height", "pitfall:door_needs_hosts"], related=["recipe:window_in_wall"], tags="door opening wall offset position exact corner distance place add",
check="s=wall.Shape; assert door.Hosts and not s.isInside(V(1650,0,1000),1,True) and s.isInside(V(800,0,1000),1,True) and s.isInside(V(2400,0,1000),1,True)")

r("window_in_wall", "Window in a wall at a given offset and sill height", "Place a window with sill height above floor at an exact offset along the wall.",
"""
line = Draft.makeWire([V(0,0,0), V(6000,0,0)], face=False)
wall = Arch.makeWall(line, width=200, height=3000)
doc.recompute()
pl = App.Placement(V(1200, 0, 900), App.Rotation(V(1,0,0), 90))  # x=offset, z=sill
win = Arch.makeWindowPreset("Open 1-pane", width=1200, height=1200, h1=50, h2=50, h3=0, w1=100, w2=40, o1=0, o2=50, placement=pl)
win.Hosts = [wall]
""",
bridge="window(wall='Wall', offset='1.2m', width='1200mm', height='1200mm', sill='900mm')",
pitfalls=["pitfall:click_placement_height", "pitfall:door_needs_hosts"], related=["recipe:door_in_wall"], tags="window opening wall sill offset 1.2 m from corner place add",
check="s=wall.Shape; assert win.Hosts and not s.isInside(V(1800,0,1500),1,True) and s.isInside(V(800,0,1500),1,True) and s.isInside(V(1800,0,500),1,True) and s.isInside(V(2700,0,1500),1,True)")

r("window_preset_list", "List window and door presets", "Names accepted by Arch.makeWindowPreset.",
"""
import ArchWindowPresets
names = ArchWindowPresets.WindowPresets
assert "Simple door" in names, names
""", tags="window door preset names types", related=["recipe:window_in_wall"])

r("roof_gable", "Gable (pitched) roof over a rectangle", "Roof rising to a ridge: slopes on the long sides, gable ends vertical.",
"""
outline = Draft.makeRectangle(8000, 5000, face=False)
doc.recompute()  # base must have a shape before makeRoof
roof = Arch.makeRoof(outline, angles=[30, 90, 30, 90], run=[2500, 0, 2500, 0], idrel=[-1]*4, thickness=[200]*4, overhang=[300, 0, 300, 0])
""",
steps=["edge i of the outline gets angle[i]; angle 90 = vertical gable edge", "run = horizontal distance to the ridge; set it to half the span so slopes meet", "thickness per edge"],
bridge="roof(outline=[...], pitch='30deg', thickness='200mm', overhang='300mm')",
pitfalls=["pitfall:roof_default_run"], related=["recipe:roof_hip"], tags="roof pitched gable ridge slope pitch make",
check="bb=roof.Shape.BoundBox; assert roof.Shape.isValid() and 1000 < bb.ZLength < 3500, bb.ZLength")

r("roof_hip", "Hip roof (all four sides sloping)", "Four equal slopes meeting at a ridge; run equals half the shorter span.",
"""
outline = Draft.makeRectangle(8000, 5000, face=False)
doc.recompute()  # base must have a shape before makeRoof
roof = Arch.makeRoof(outline, angles=[30]*4, run=[2500]*4, idrel=[-1]*4, thickness=[200]*4, overhang=[300]*4)
""", bridge="roof(outline=[...], pitch='30deg')", pitfalls=["pitfall:roof_default_run"], related=["recipe:roof_gable"], tags="roof hip hipped slope four sides",
check="assert roof.Shape.isValid() and roof.Shape.Volume > 0")

r("slab", "Floor or ceiling slab", "Slab = Arch Structure from a closed outline with IfcType Slab.",
"""
outline = Draft.makeRectangle(6000, 4000, face=True)
slab = Arch.makeStructure(outline, height=200)
slab.IfcType = "Slab"
slab.Placement.Base.z = -200  # top face at z=0
""", bridge="slab(outline=[...], thickness='200mm', top=True)", pitfalls=["pitfall:slab_needs_face"], tags="slab floor ceiling plate concrete",
check="assert abs(slab.Shape.Volume - 6000*4000*200) < 1e6")

r("room_area", "Room (Space) and its floor area", "Arch Space from a solid room volume (a flat face gives an empty Space); read Area.",
"""
vol = doc.addObject("Part::Box", "RoomVolume")  # a solid, not a flat face
vol.Length, vol.Width, vol.Height = 5000, 4000, 2500
doc.recompute()
space = Arch.makeSpace(vol)
space.Label = "Living"
doc.recompute()
area_m2 = float(space.Area.getValueAs("m^2"))
""", bridge="room(name='Living', polygon=[...])", tags="room space area floor area m2 rooms", related=["recipe:units_convert"],
check="assert abs(area_m2 - 20.0) < 0.1, area_m2")

r("levels", "Building levels (storeys)", "BuildingPart with IfcType Building Storey holds elements at an elevation.",
"""
floor0 = Arch.makeFloor(); floor0.Label = "Level 0"
floor1 = Arch.makeFloor(); floor1.Label = "Level 1"
floor1.Placement.Base.z = 3000
line = Draft.makeWire([V(0,0,0), V(4000,0,0)], face=False)
wall = Arch.makeWall(line, width=200, height=2800)
floor0.Group = [wall]
""", bridge="level(name='Level 1', elevation='3m', height='3m')", pitfalls=["pitfall:level_group_placement"], related=["recipe:site_building_hierarchy"], tags="level storey floor elevation height building part")

r("site_building_hierarchy", "Site > Building > Level hierarchy", "Group containers for IFC export.",
"""
site = Arch.makeSite()
bld = Arch.makeBuilding()
lvl = Arch.makeFloor()
bld.Group = [lvl]
site.Group = [bld]
""", bridge="level(...) creates Site/Building if missing", tags="site building ifc hierarchy project structure", related=["recipe:levels", "recipe:export_ifc"])

r("copy_object", "Copy an object reliably (no clone)", "doc.copyObject deep-copies a BIM object with its Base and hosted openings; set the new Placement.",
"""
line = Draft.makeWire([V(0,0,0), V(4000,0,0)], face=False)
wall = Arch.makeWall(line, width=200, height=3000)
doc.recompute()
new = doc.copyObject(wall, True)
new.Placement.Base = new.Placement.Base + V(0, 5000, 0)
new.Base.Placement.Base = new.Base.Placement.Base + V(0, 5000, 0) if new.Base else None
""", bridge="copy(refs=['Wall'], offset='0,5m')", pitfalls=["pitfall:clones_unreliable", "pitfall:copy_base_moves"], related=["recipe:array_ortho"], tags="copy duplicate clone move another floor same")

r("array_ortho", "Rectangular array of an object", "Draft ortho array: N x M x K copies at fixed spacing.",
"""
box = doc.addObject("Part::Box", "Box")
arr = Draft.make_ortho_array(box, V(1500,0,0), V(0,1500,0), V(0,0,1000), 3, 2, 1)
""", bridge="array(refs=['Wall'], rows=2, cols=3, dx='4m', dy='6m')", pitfalls=["pitfall:clones_unreliable"], related=["recipe:copy_object"], tags="array grid repeat rows columns copies", wb="Draft")

r("array_polar", "Polar array", "Copies rotated around a centre.",
"""
box = doc.addObject("Part::Box", "Box")
arr = Draft.make_polar_array(box, 6, 360, V(500,500,0))
""", tags="array polar circular rotate copies", wb="Draft", related=["recipe:array_ortho"])

r("dimension", "Linear dimension", "Draft Dimension between two points; third point sets the dimension line offset.",
"""
dim = Draft.makeDimension(V(0,0,0), V(5000,0,0), V(2500,-500,0))
doc.recompute()
length_mm = dim.Distance.Value if hasattr(dim.Distance, "Value") else dim.Distance
""", tags="dimension measure annotation distance length", wb="Draft", check="assert abs(length_mm-5000)<1")

r("text_label", "Text annotation", "Draft Text at a point.",
"""
t = Draft.makeText(["Kitchen", "12.5 m2"], V(1000, 1000, 0))
""", tags="text label annotation note", wb="Draft")

r("section_plane_2d", "Section plane and 2D view", "Cut the building with a Section Plane, then project to a 2D view for plans/elevations.",
"""
line = Draft.makeWire([V(0,0,0), V(6000,0,0)], face=False)
wall = Arch.makeWall(line, width=200, height=3000)
doc.recompute()
sec = Arch.makeSectionPlane([wall])
sec.Placement = App.Placement(V(0,0,1200), App.Rotation())
view = Draft.make_shape2dview(sec)
""", steps=["section plane horizontal at z=1200 gives a plan", "make_shape2dview(section) -> editable 2D linework"], pitfalls=["pitfall:section_objects_list"], tags="section plan 2d elevation cut drawing view", related=["recipe:techdraw_page"])

r("techdraw_page", "TechDraw page with a view", "A4 page and a projected view of a solid.",
"""
box = doc.addObject("Part::Box", "Box")
page = doc.addObject("TechDraw::DrawPage", "Page")
tpl = doc.addObject("TechDraw::DrawSVGTemplate", "Template")
tpl.Template = App.getResourceDir() + "Mod/TechDraw/Templates/Default_Template_A4_Landscape.svg"
page.Template = tpl
view = doc.addObject("TechDraw::DrawViewPart", "View")
page.addView(view)
view.Source = [box]
view.Direction = V(0,0,1)
""", tags="techdraw page drawing sheet print view", wb="TechDraw")

r("export_ifc", "Export to IFC", "importIFC.export writes selected objects (or all BIM objects) to an .ifc file.",
"""
from importers import importIFC
line = Draft.makeWire([V(0,0,0), V(4000,0,0)], face=False)
wall = Arch.makeWall(line, width=200, height=3000)
doc.recompute()
importIFC.export([wall], "$TMP/out.ifc")
""", pitfalls=["pitfall:ifc_hierarchy"], tags="export ifc bim save interchange", related=["recipe:site_building_hierarchy"],
check="import os; assert os.path.getsize('$TMP/out.ifc') > 500")

r("export_dxf", "Export to DXF", "importDXF.export for 2D drawings.",
"""
import importDXF
line = Draft.makeWire([V(0,0,0), V(4000,0,0), V(4000,3000,0)], face=False)
doc.recompute()
importDXF.export([line], "$TMP/out.dxf")
""", tags="export dxf autocad 2d drawing", wb="Draft", check="import os; assert os.path.getsize('$TMP/out.dxf') > 200")

r("export_step", "Export to STEP", "Import.export or Part.export writes STEP for CAD exchange.",
"""
import Import
box = doc.addObject("Part::Box", "Box")
doc.recompute()
Import.export([box], "$TMP/out.step")
""", tags="export step stp cad solid", wb="Part", check="import os; assert os.path.getsize('$TMP/out.step') > 500")

r("export_stl", "Export to STL", "Mesh.export for 3D printing.",
"""
import Mesh
box = doc.addObject("Part::Box", "Box")
doc.recompute()
Mesh.export([box], "$TMP/out.stl")
""", tags="export stl mesh 3d print obj", wb="Mesh", check="import os; assert os.path.getsize('$TMP/out.stl') > 100")

r("units_convert", "Convert units (feet, inches, mm, m)", "Quantity parses and converts; plain numbers in FreeCAD APIs are mm and degrees.",
"""
q = App.Units.Quantity("10 ft")
mm = q.getValueAs("mm")
m = App.Units.Quantity("4500 mm").getValueAs("m")
ftin = App.Units.Quantity("5 ft 6 in")
""", steps=["10 ft = 3048 mm", "1 in = 25.4 mm", "areas: m^2, volumes: m^3"], pitfalls=["pitfall:bare_numbers_mm", "pitfall:units_spreadsheet_mm", "pitfall:us_units_properties"],
tags="convert units feet foot ft inches mm meters quantity imperial", wb="Core", bridge="all bridge tools accept strings like '10ft' or '3m'",
check="assert abs(mm-3048)<1e-6 and abs(m-4.5)<1e-9")

r("set_property_units", "Set a length property with units", "Assign strings with units to keep intent explicit.",
"""
wall = Arch.makeWall(None, length=4000, width=200, height=3000)
wall.Height = App.Units.Quantity("2.7 m")
wall.Width = "150 mm"
""", bridge="set_prop(ref='Wall', prop='Height', value='2.7m')", pitfalls=["pitfall:bare_numbers_mm"], tags="property set height width units quantity change edit", wb="Core",
check="assert abs(wall.Height.Value-2700)<1e-6 and abs(wall.Width.Value-150)<1e-6")

r("sketch_pad", "Sketch and Pad (PartDesign)", "Rectangle sketch on XY padded 20 mm inside a Body.",
"""
import Sketcher
body = doc.addObject("PartDesign::Body", "Body")
sk = body.newObject("Sketcher::SketchObject", "Sketch")
sk.AttachmentSupport = [(doc.getObject("XY_Plane"), "")]
sk.MapMode = "FlatFace"
pts = [V(0,0,0), V(40,0,0), V(40,20,0), V(0,20,0)]
for i in range(4):
    sk.addGeometry(Part.LineSegment(pts[i], pts[(i+1) % 4]))
for i in range(4):
    sk.addConstraint(Sketcher.Constraint("Coincident", i, 2, (i+1) % 4, 1))
pad = body.newObject("PartDesign::Pad", "Pad")
pad.Profile = sk
pad.Length = 20
""", tags="sketch pad extrude partdesign body profile solid", wb="PartDesign",
check="assert abs(pad.Shape.Volume - 40*20*20) < 1")

r("sketch_constraints", "Sketch with dimensional constraints", "Lock a rectangle to 40 x 20 with Horizontal/Vertical and distance constraints.",
"""
import Sketcher
sk = doc.addObject("Sketcher::SketchObject", "Sketch")
pts = [V(0,0,0), V(40,0,0), V(40,20,0), V(0,20,0)]
for i in range(4):
    sk.addGeometry(Part.LineSegment(pts[i], pts[(i+1) % 4]))
for i in range(4):
    sk.addConstraint(Sketcher.Constraint("Coincident", i, 2, (i+1) % 4, 1))
sk.addConstraint(Sketcher.Constraint("Horizontal", 0))
sk.addConstraint(Sketcher.Constraint("Horizontal", 2))
sk.addConstraint(Sketcher.Constraint("Vertical", 1))
sk.addConstraint(Sketcher.Constraint("Vertical", 3))
sk.addConstraint(Sketcher.Constraint("DistanceX", 0, 1, 0, 2, 40))
sk.addConstraint(Sketcher.Constraint("DistanceY", 1, 1, 1, 2, 20))
sk.addConstraint(Sketcher.Constraint("Coincident", 0, 1, -1, 1))
""", tags="sketch constraint dimension parametric solver", wb="Sketcher", check="assert sk.solve() == 0")

r("pocket", "Pocket a hole in a pad", "Subtractive feature from a sketch.",
"""
body = doc.addObject("PartDesign::Body", "Body")
base = body.newObject("PartDesign::AdditiveBox", "Box")
base.Length = 40; base.Width = 40; base.Height = 20
sk = body.newObject("Sketcher::SketchObject", "Sketch")
sk.AttachmentSupport = [(doc.getObject("XY_Plane"), "")]
sk.MapMode = "FlatFace"
sk.AttachmentOffset = App.Placement(V(0,0,20), App.Rotation())
sk.addGeometry(Part.Circle(V(20,20,0), V(0,0,1), 5))
pk = body.newObject("PartDesign::Pocket", "Pocket")
pk.Profile = sk
pk.Length = 10
""", tags="pocket hole cut partdesign subtract", wb="PartDesign", check="assert pk.Shape.Volume < 40*40*20 - 100")

r("boolean_cut", "Boolean cut of two solids", "Subtract one solid from another with Part Cut.",
"""
a = doc.addObject("Part::Box", "A"); a.Length = a.Width = a.Height = 20
b = doc.addObject("Part::Cylinder", "B"); b.Radius = 5; b.Height = 40; b.Placement.Base = V(10,10,-5)
cut = doc.addObject("Part::Cut", "Cut"); cut.Base = a; cut.Tool = b
""", tags="boolean cut subtract hole difference union fuse common", wb="Part", check="assert cut.Shape.Volume < 8000")

r("fillet_edges", "Fillet or chamfer edges", "Part Fillet with edge indices and a radius.",
"""
box = doc.addObject("Part::Box", "Box")
fil = doc.addObject("Part::Fillet", "Fillet")
fil.Base = box
fil.Edges = [(i, 2.0, 2.0) for i in range(1, 13)]
""", tags="fillet round edges chamfer radius", wb="Part", check="assert fil.Shape.Volume < 1000")

r("extrude_face", "Extrude a face with Part", "Part.Face from a wire, extruded along a vector, shown as a document object.",
"""
w = Part.makePolygon([V(0,0,0), V(100,0,0), V(100,50,0), V(0,50,0), V(0,0,0)])
solid = Part.Face(w).extrude(V(0,0,30))
obj = doc.addObject("Part::Feature", "Prism")
obj.Shape = solid
""", tags="extrude face wire polygon solid shape prism", wb="Part", check="assert abs(obj.Shape.Volume-150000)<1")

r("structure_column_beam", "Column and beam", "Arch Structure from dimensions; beam is a long thin one.",
"""
col = Arch.makeStructure(length=300, width=300, height=3000)
col.IfcType = "Column"
beam = Arch.makeStructure(length=4000, width=200, height=400)
beam.IfcType = "Beam"
beam.Placement.Base = V(0, 0, 3000)
""", tags="column beam structure post pillar", related=["recipe:slab"], check="assert abs(col.Shape.Volume-300*300*3000)<1")

r("stairs", "Straight stairs", "Arch Stairs by length, width, height and step count.",
"""
st = Arch.makeStairs(length=4000, width=1000, height=3000, steps=17)
""", bridge="stairs(start='0,0', direction='+x', width='1m', height='3m')", tags="stairs steps staircase flight", check="assert st.Shape.isValid()")

r("axis_grid", "Structural axes", "Arch Axis with equally spaced lines.",
"""
ax = Arch.makeAxis(num=4, size=3000)
""", tags="axis grid structural grid lines", check="assert ax")

r("material_assign", "Assign a material", "Arch Material and link to an object.",
"""
mat = Arch.makeMaterial("Concrete")
wall = Arch.makeWall(None, length=4000, width=200, height=3000)
wall.Material = mat
""", tags="material concrete assign finish", check="assert wall.Material is mat")

r("spreadsheet_param", "Spreadsheet-driven parameter", "Alias a cell and bind a property by expression.",
"""
sh = doc.addObject("Spreadsheet::Sheet", "Params")
sh.set("A1", "Width"); sh.set("B1", "=200 mm"); sh.setAlias("B1", "wall_w")
doc.recompute()
wall = Arch.makeWall(None, length=4000, width=100, height=3000)
wall.setExpression("Width", "Params.wall_w")
doc.recompute()
""", pitfalls=["pitfall:units_spreadsheet_mm"], tags="spreadsheet parameter alias expression bind parametric", wb="Spreadsheet", check="assert abs(wall.Width.Value-200)<1e-6")

r("move_rotate", "Move and rotate objects", "Draft.move/rotate on live objects, or set Placement directly.",
"""
box = doc.addObject("Part::Box", "Box")
Draft.move(box, V(1000, 0, 0))
Draft.rotate(box, 90, V(0,0,0), V(0,0,1))
box.Placement = App.Placement(V(0,0,0), App.Rotation(V(0,0,1), 45))
""", tags="move rotate translate placement position angle", wb="Draft")

r("mirror_offset", "Mirror and offset", "Mirror about a line, offset a wire.",
"""
w = Draft.makeWire([V(0,0,0), V(1000,0,0), V(1000,500,0)], face=False)
doc.recompute()
m = Draft.mirror(w, V(0,0,0), V(0,1,0))
off = Draft.offset(w, V(0, 100, 0), copy=True)
""", tags="mirror offset parallel flip", wb="Draft")

r("measure_shape", "Measure volume, area, bounding box", "Read geometry numbers from any object's Shape.",
"""
box = doc.addObject("Part::Box", "Box")
doc.recompute()
vol_m3 = box.Shape.Volume / 1e9
bb = box.Shape.BoundBox
size = (bb.XLength, bb.YLength, bb.ZLength)
""", tags="measure volume area bounding box size dimensions geometry", wb="Part", check="assert abs(vol_m3-1e-6)<1e-9")

r("find_objects", "Find objects by type", "Filter doc.Objects by TypeId, IfcType or Label.",
"""
line = Draft.makeWire([V(0,0,0), V(4000,0,0)], face=False)
wall = Arch.makeWall(line, width=200, height=3000)
doc.recompute()
walls = [o for o in doc.Objects if getattr(o, "IfcType", "") == "Wall"]
by_label = doc.getObjectsByLabel(wall.Label)
""", tags="find select search list objects type label ifc", wb="Core", check="assert walls and by_label")

r("transaction_undo", "Group edits into one undo step", "openTransaction / commitTransaction; undo with doc.undo().",
"""
doc.UndoMode = 1
doc.openTransaction("my edit")
box = doc.addObject("Part::Box", "Box")
doc.commitTransaction()
doc.undo()
""", bridge="undo()", tags="undo redo transaction history", wb="Core", check="assert not doc.getObject('Box')")

r("save_load", "Save and reopen a document", "saveAs / openDocument.",
"""
box = doc.addObject("Part::Box", "Box")
doc.recompute()
doc.saveAs("$TMP/t.FCStd")
App.closeDocument(doc.Name)
doc = App.openDocument("$TMP/t.FCStd")
""", bridge="save_doc(path=...) / open_doc(path=...)", tags="save load open file fcstd", wb="Core", check="assert doc.getObject('Box')")

r("vector_math", "Vector and angle math", "Vector arithmetic, length, dot/cross, angle between vectors.",
"""
a = V(1000, 0, 0); b = V(0, 2000, 0)
d = (a - b).Length
ang_deg = a.getAngle(b) * 180 / 3.141592653589793
mid = (a + b) * 0.5
""", tags="vector math angle distance midpoint dot cross", wb="Core", check="assert abs(ang_deg-90)<1e-6")

r("curtain_wall_panel", "Panel and curtain wall", "Flat panel from a rectangle; curtain wall from a line.",
"""
base = Draft.makeRectangle(1200, 2400, face=True)
panel = Arch.makePanel(base, thickness=20)
""", tags="panel curtain wall glass sheet board", check="assert abs(panel.Shape.Volume-1200*2400*20)<10")

r("remove_opening_manual", "Cut an opening with a box", "Subtract any solid from a wall with Arch.removeComponents (no window needed).",
"""
line = Draft.makeWire([V(0,0,0), V(4000,0,0)], face=False)
wall = Arch.makeWall(line, width=200, height=3000)
doc.recompute()
hole = doc.addObject("Part::Box", "Hole")
hole.Length = 1000; hole.Width = 400; hole.Height = 1200
hole.Placement.Base = V(1000, -200, 800)
import ArchCommands
ArchCommands.removeComponents(hole, wall)
""", tags="opening hole cut subtract wall niche", check="assert wall.Shape.Volume < 4000*200*3000 - 100000")

r("working_with_gui_view", "Fit view and set camera (GUI only)", "Only in the GUI process: view fitting and camera.",
"""
import FreeCADGui as Gui
Gui.SendMsgToActiveView("ViewFit")
Gui.activeDocument().activeView().viewIsometric()
""", tags="view camera zoom fit isometric gui", wb="Core", gui=True)

r("polyline_to_face", "Closed polyline to a face or slab outline", "Make a Draft wire closed with a face, for slabs/spaces.",
"""
w = Draft.makeWire([V(0,0,0), V(5000,0,0), V(5000,3000,0), V(0,3000,0)], closed=True, face=True)
doc.recompute()
area = w.Shape.Area
""", tags="polyline closed face outline polygon", wb="Draft", pitfalls=["pitfall:wire_makeface_solid"], check="assert abs(area-15e6)<1")

r("array_walls_floors", "Repeat a floor upward (same plan on several floors)",
  "Typical floors are linked storeys: fcad repeat_storey (mode=link, the default) places App::Links of the floor's "
  "walls, doors, windows, slabs and furniture on each level. They follow every edit of the typical floor, cost "
  "almost no memory, and expand into real elements on IFC export. Never deep-copy floors with copyObject or "
  "mode=copy: every copy is recomputed and stored again (a 3-storey furnished house went from 1 GB to 4.5 GB). "
  "If one floor must differ, unlink only that floor with fcad unlink_storey level=... and edit it.",
"""
line = Draft.makeWire([V(0,0,0), V(4000,0,0)], face=False)
wall = Arch.makeWall(line, width=200, height=3000)
doc.recompute()
up = doc.addObject("App::Link", "WallFirstFloor")
up.LinkedObject = wall
up.Placement.Base = V(0, 0, 3000)
doc.recompute()
""", steps=["fcad repeat_storey source=Ground levels='First floor, Second floor' (mode=link is the default)",
            "edit the typical floor once: every linked floor follows",
            "a floor that must differ: fcad unlink_storey level='Second floor', then edit it"],
bridge="repeat_storey(source='Ground', levels='First floor, Second floor')", pitfalls=["pitfall:clones_unreliable"],
tags="copy floor storey upward repeat level multi same plan all floors typical floor link", related=["recipe:copy_object"],
check="assert up.Shape.BoundBox.ZMin > 2999 and abs(up.Shape.Volume - wall.Shape.Volume) < 1",
when="the same floor plan on several floors (G+1, G+2, an apartment block); any request to repeat or copy a floor")


# engineering workbenches and add-ons
import recipes_eng
recipes_eng.add(r)
