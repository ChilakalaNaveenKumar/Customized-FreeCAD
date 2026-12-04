P = []
def p(id, title, what, fix, python=None, check=None, source="project experience + FreeCAD 1.1.4 runtime", tags="", related=None, wb="BIM"):
    P.append(dict(id="pitfall:" + id, title=title, what=what, fix=fix, python=(python or "").strip("\n"), check=check, source=source, tags=tags, related=related or [], workbench=wb))

p("wire_makeface_solid", "Closed polyline with a face turns walls into a solid block",
  "Draft wires made with face=True (MakeFaceMode on) give the wall a Face base, so Arch builds a solid slab of the whole footprint instead of wall strips.",
  "Create the base with face=False (Draft.makeWire(pts, closed=True, face=False) / makeRectangle(face=False)); in the GUI turn off 'Make face' in the Draft tray before drawing.",
  """
bad = Arch.makeWall(Draft.makeRectangle(6000, 4000, face=True), width=200, height=3000)
good = Arch.makeWall(Draft.makeRectangle(6000, 4000, face=False), width=200, height=3000)
doc.recompute()
ratio = bad.Shape.Volume / good.Shape.Volume
""", "assert ratio > 5, ratio", tags="wall solid block face makeface polyline rectangle filled", related=["recipe:walls_closed_rect"])
p("roof_default_run", "Default roof run (250 mm) makes a rim, not a roof",
  "Arch.makeRoof defaults to run=250 mm per edge and idrel=-1: each slope is only 250 mm wide, giving a thin pitched rim with an open middle.",
  "Pass run = horizontal distance to the ridge (half the span) for every sloping edge, angles 90 for gable edges; recompute the base first.",
  """
base = Draft.makeRectangle(8000, 5000, face=False)
doc.recompute()
rim = Arch.makeRoof(base)
full = Arch.makeRoof(base, angles=[30]*4, run=[2500]*4, idrel=[-1]*4, thickness=[200]*4, overhang=[0]*4)
doc.recompute()
""", "assert full.Shape.Volume > 3*rim.Shape.Volume, (full.Shape.Volume, rim.Shape.Volume)", tags="roof run rim ridge default 250 hollow", related=["recipe:roof_gable", "recipe:roof_hip"])
p("click_placement_height", "Clicked door/window placement lands at cursor height",
  "Placing a door/window by clicking in the 3D view puts its origin at the picked point, so the sill height and position come from the cursor, not from your numbers.",
  "Do not click for exact work: create with Arch.makeWindowPreset and a Placement whose z is the sill, or use the bridge door()/window() tools with offset and sill.",
  tags="door window click place cursor height sill position", related=["recipe:door_in_wall", "recipe:window_in_wall"])
p("draft_fields_focus", "Draft toolbar fields are only read when focused",
  "In the Draft tray the X/Y/Z and length fields only take effect if the field has keyboard focus when Enter is pressed; typed values in unfocused fields are ignored.",
  "Focus the field first (set toolbar.x/y/z through the Draft UI object) or avoid the interactive tool and call Draft.make* with coordinates.",
  tags="draft toolbar fields focus x y z input typed values enter gui")
p("esc_focus", "Esc and focus: key presses go to the wrong widget",
  "Esc cancels the active Draft command, but when the 3D view lacks focus the key goes elsewhere (or the command stays active and swallows clicks).",
  "Click the 3D view (or call Gui.updateGui()) before sending Esc; verify no command is active before the next tool.",
  tags="escape esc cancel focus command active gui keyboard")
p("clones_unreliable", "Clones and clone-of-clone are unreliable",
  "BIM/Draft clones lose or mis-update data: BIM clone implementation is unfinished (#32003); PartDesign clones of Boolean ops do not update (#26371); clone of a clone does not inherit colors (#11011).",
  "Use doc.copyObject(obj, True) for independent copies (then move Base and Placement) or the bridge copy() tool; avoid Draft clones for walls with openings.",
  source="FreeCAD issues #32003 #26371 #11011", tags="clone copy duplicate unreliable bim draft partdesign colors", related=["recipe:copy_object"])
p("copy_base_moves", "Copying a wall does not move its base line",
  "A Wall copy keeps pointing at its Base wire; setting only the wall Placement is ignored when the wall is built on a base.",
  "Move the copied Base (new.Base.Placement) or use Draft.move on the base; with MoveBase/offsets verify with BoundBox afterwards.",
  tags="copy move wall base placement ignored", related=["recipe:copy_object"])
p("bare_numbers_mm", "Bare numbers are millimetres and degrees",
  "FreeCAD APIs treat plain numbers as mm (angles as degrees) regardless of the document unit schema; strings carry units.",
  "Convert explicitly: App.Units.Quantity('10 ft').getValueAs('mm'); pass '2.7 m' strings to properties.",
  """
q = App.Units.Quantity("2.7 m")
mm = q.getValueAs("mm")
""", "assert abs(mm-2700)<1e-6", tags="units mm meters feet number length conversion", related=["recipe:units_convert"], wb="Core")
p("units_spreadsheet_mm", "Spreadsheet cells default to mm",
  "Spreadsheet values without a unit are unit-less numbers; units default to mm even when the project uses another schema (#29114).",
  "Write units into cells ('=3 m') and bind with expressions; check the resulting property value.",
  source="FreeCAD issue #29114", tags="spreadsheet units mm default expression alias", related=["recipe:spreadsheet_param"], wb="Spreadsheet")
p("us_units_properties", "Imperial/Building US schema leaves custom properties and tools in default units",
  "With the Building US unit system custom object properties stay in default units (#26456), Measure shows wrong units (#30513), TechDraw auto-converts then drops units (#29490), Chamfer ignores unit change (#18657).",
  "Work in mm internally (the bridge does) and format only at the edge; verify numbers read back from properties with .Value / getValueAs.",
  source="FreeCAD issues #26456 #30513 #29490 #18657", tags="units imperial building us feet inches measure techdraw chamfer", related=["recipe:units_convert"], wb="Core")
p("console_non_ascii", "Printing non-ASCII breaks the FreeCAD console",
  "print() or Console.PrintMessage with non-ASCII characters (degree, plus-minus, curly quotes) can raise UnicodeEncodeError or garble output in freecadcmd and the report view.",
  "Keep output ASCII: use 'deg', 'mm2', or text.encode('ascii','replace').decode().",
  tags="print unicode ascii console encoding error degree symbol", wb="Core")
p("door_needs_hosts", "Doors and windows only cut a wall after Hosts is set",
  "A window/door object sitting in a wall does not cut it until the wall is in Window.Hosts (or the window has the wall as parent) and the document recomputes.",
  "window.Hosts = [wall]; doc.recompute(); verify the wall volume decreased.", tags="door window hosts opening cut wall not cutting", related=["recipe:door_in_wall"])
p("wall_align_side", "Wall Align decides which side of the line the wall sits on",
  "Center straddles the base line; Left/Right put the whole thickness on one side relative to the line direction. Orientation of the line (CW/CCW) flips inside/outside.",
  "Decide the reference (finished face or centreline) first; draw rooms counter-clockwise and use Align=Left for inside, check the BoundBox.", tags="wall align left right center inside outside thickness direction", related=["recipe:wall_align_inside"])
p("slab_needs_face", "Slab base must be a closed face",
  "An Arch Structure built on an open wire or face=False wire extrudes nothing useful.",
  "Use Draft.makeRectangle/makeWire(closed=True, face=True) for slab outlines, then Arch.makeStructure(base, height=thickness) and set IfcType=Slab.", tags="slab floor face closed outline structure", related=["recipe:slab"])
p("level_group_placement", "Level (storey) elevation does not move members automatically unless grouped",
  "A BuildingPart level's Placement moves its group members; objects created outside the group stay at their own z.",
  "Add elements to level.Group (or use the bridge level() tool) and set Placement.Base.z on the level only.", tags="level storey elevation group placement building part", related=["recipe:levels"])
p("section_objects_list", "Section plane cuts only the objects it lists",
  "Arch.makeSectionPlane(objs) cuts only those objects; new walls added later are not included.",
  "Add new objects to section.Objects before generating the 2D view.", tags="section plane objects list cut missing", related=["recipe:section_plane_2d"])
p("ifc_hierarchy", "IFC export needs a Site/Building/Storey hierarchy and IfcType",
  "Objects outside a Building/Storey hierarchy are exported flat or as proxies; wrong IfcType gives IfcBuildingElementProxy.",
  "Group elements under Site > Building > Level and set IfcType on every object before importIFC.export.", tags="ifc export hierarchy proxy site building storey", related=["recipe:export_ifc", "recipe:site_building_hierarchy"])
p("recompute_before_use", "Shape is empty until recompute",
  "Objects created from Python have no Shape until doc.recompute(); reading BoundBox/Volume or using them as bases (makeRoof, makeSpace) before that gives empty or wrong results.",
  "Call doc.recompute() after creating a base and before building on it; check obj.State has no 'Invalid'.",
  tags="recompute shape empty null state invalid python", wb="Core")
p("space_needs_solid", "Arch Space from a flat face has no shape",
  "makeSpace(face) yields Area 0 and a null shape; spaces are volumes.",
  "Base the space on a solid (Part::Box or extruded face) or on wall boundaries; the bridge room() tool does this.", tags="space room area zero null face volume", related=["recipe:room_area"])
p("sketch_attachment_support", "Sketch.Support was renamed AttachmentSupport",
  "In FreeCAD 1.x sketch.Support raises AttributeError; use AttachmentSupport with a list of (object, subname) tuples.",
  "sk.AttachmentSupport = [(plane, '')]; sk.MapMode = 'FlatFace'.", tags="sketch support attachment error attribute rename 1.0 1.1", wb="Sketcher")
p("importer_module_path", "importIFC lives in the importers package",
  "In 1.1 import importIFC fails; the module is BIM/importers.",
  "from importers import importIFC (importDXF and Import work as top-level modules).", tags="importifc import error module importers export ifc", related=["recipe:export_ifc"])
p("headless_no_gui", "Gui-only functionality does not exist in freecadcmd",
  "FreeCADGui view/selection/camera calls and workbench commands fail headless; Gui.runCommand also needs a GUI document.",
  "Use Python APIs for geometry in scripts; keep view work to the GUI process; test headless with freecadcmd.", tags="gui headless freecadcmd view camera selection command", wb="Core")
