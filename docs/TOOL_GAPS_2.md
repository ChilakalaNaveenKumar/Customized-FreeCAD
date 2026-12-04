# Missing AI tools, second sweep (2026-12-02)

Baseline: 190 `@tool` functions in `aibridge/tools/*.py` (bimx, mfg and extra_wb included, as written so far), plus everything listed in `TOOL_GAPS.md` (A-F and the batches being built), which counts as covered or in progress and is not repeated here.

Sweep: all 2,153 command cards in `kb/cards/commands.jsonl`, workbench by workbench (Std, Draft, BIM/Arch/IFC, Sketcher, Part, PartDesign, Assembly, TechDraw, FEM, CAM, Mesh/MeshPart, Points, Reverse Engineering, Robot, Spreadsheet, Surface, OpenSCAD, Material, Inspection, Test, AutoCADFeel). The add-on command registrations under `~/Library/Application Support/FreeCAD/v1-1/Mod/*` were checked too: 3D_Printing_Tools, A2plus, Cables, CurvedShapes, Curves, Defeaturing, ExplodedAssembly, FrameForge, Gridfinity, HistoryWorkbench, LCInterlocking, Manipulator, Reinforcement, Silk, ThreadProfile, dodo, fasteners, freecad.gears, kicadStepUpMod, lattice2, pcb, sheetmetal, symbols_library and woodworking. After that, the gaps were checked against the main features of AutoCAD, SketchUp, Lumion/Enscape, Revit, SolidWorks/Fusion and KiCad, and against app-level jobs: voice, selection, screen, preferences, macros, recovery and version comparison.

**Result: 128 gaps: 27 high, 61 medium, 40 low.** Each proposed name was checked against the 190 existing tool names and is unique. Where a gap only extends an existing tool, the row says so.

| Area | High | Medium | Low | Total |
|---|---|---|---|---|
| 1. Voice, view and app | 4 | 10 | 6 | 20 |
| 2. 2D drafting and annotation (AutoCAD) | 1 | 9 | 5 | 15 |
| 3. Building design (SketchUp / Revit / Indian practice) | 8 | 15 | 4 | 27 |
| 4. Drawings and sheets (TechDraw / layouts) | 3 | 4 | 1 | 8 |
| 5. Visualisation (Lumion / Enscape) | 3 | 3 | 1 | 7 |
| 6. Parts and products (SolidWorks / Fusion) | 4 | 12 | 12 | 28 |
| 7. Manufacturing and analysis | 0 | 6 | 7 | 13 |
| 8. Electronics (KiCad) | 4 | 2 | 4 | 10 |
| **Total** | **27** | **61** | **40** | **128** |

Priority: **high** means architects or product designers ask for it often, **medium** means a regular need, and **low** means occasional or niche.

---

## 1. Voice, view and app-level jobs

| Tool | Job | Wraps | Priority |
|---|---|---|---|
| `camera` | Move the user's camera by voice or chat: zoom in/out by a factor, fit all, fit the selection, pan, orbit by degrees, the standard views, perspective/orthographic, box zoom on an area, slow spin. `focus`/`focus_area` need a target; voice.py's fixed regex handles only about 10 exact phrases | Std_ViewZoomIn/Out, ViewFitAll, ViewFitSelection, ViewBoxZoom, ViewTop/Front/…/Isometric/Dimetric/Trimetric, ViewRotateLeft/Right, OrthographicCamera, PerspectiveCamera, DemoMode | high |
| `selection_info` | What the user has selected or clicked: full selection with sub-elements, picked point coordinates, and the face/edge geometry (area, normal, radius, length, owner wall or level), so the AI can act on "this" and "that wall". `state` lists only up to 8 labels and 2 sub-element names | core Python: Gui.Selection.getSelectionEx, PickedPoints | high |
| `find` | Search the whole document by type, property condition, level, layer, size or region ("all windows on the first floor wider than 1.2 m", "walls thicker than 200"); `inspect` only filters one group by kind or name | core Python; Std_SelectAll, SelectVisibleObjects, TreeSelectAllInstances, AutoCAD QSELECT | high |
| `set_many` | Change one property on many objects at once, chosen by a list or a `find` filter ("make all the walls 3.3 m tall", "all doors 2.4 m"); `set_prop` takes one ref | core Python (batched set_prop with units and BIM-aware recompute) | high |
| `appearance` | How things are drawn in the user's view: draw style (wireframe, hidden line, shaded, flat lines), transparency, line width, point size, per-face colour, show/hide edges; `paint` sets colour only | Std_DrawStyle, ToggleTransparency, SetAppearance, Part_ColorPerFace, 3D_Printing_Tools Transparency*/Line_Width | medium |
| `place_at` | Put an object at an absolute position and rotation, or snap its point (centre, corner, base) onto another object's point; `move` is relative only | Std_Placement, Std_TransformManip, Draft_Move with snaps, Manipulator Mover, Lattice2 Placement | medium |
| `window_shot` | Capture the whole FreeCAD window (task panel, dialogs, tree, report view, Blender window), so the AI can see what the user sees, including a dialog that blocks input; `look` renders only the 3D model | core Python: Qt QWidget.grab / QScreen.grabWindow | medium |
| `report_log` | Read the latest Report view and Python console messages (errors, warnings, recompute failures) on demand; `verify` sees only new errors at the end of a job | core Python: Report view widget, FreeCAD.Console observer | medium |
| `preferences` | Read and set user preferences: grid and snap, decimals, autosave and backup count, navigation style, default wall and text sizes, dark theme | Std_DlgPreferences, Std_DlgParameter (App.ParamGet) | medium |
| `macro` | List, run, save and remove user macros; save a working AI script as a named macro or a toolbar button ("make that a button") | Std_DlgMacroExecute, DlgMacroRecord, RecentMacros, OpenMacrosFolder | medium |
| `recover_files` | List auto-recovery files and .FCBak backups for a document with times and sizes; open one as a copy | core Python: the recovery folder under user data, the Document backup files | medium |
| `doc_diff` | Compare two versions (two .FCStd files, the saved file against the open document, or replay step N against now): objects added, removed or changed, property differences, volume and area changes, plus a side-by-side picture | core Python; HistoryWorkbench HistoryOpenDiffWindow, BIM_Diff, IFC_Diff (check against the in-progress History tool in extra_wb) | medium |
| `depends` | What depends on an object and what it depends on ("what breaks if I delete this sketch"), as a list or a graph image | Std_DependencyGraph, ExportDependencyGraph (InList/OutList) | medium |
| `xref` | External references: link objects or a whole .FCStd (survey, consultant drawings, a standard detail) into this model; list, reload, re-path, bind (copy in), detach | Std_LinkMake / LinkImport / LinkImportAll / LinkReplace / LinkUnlink, Arch_Reference, Std_MergeProjects, A2plus ImportPart | medium |
| `recent_files` | List recently opened files and open one by name ("open yesterday's villa") | Std_RecentFiles (RecentFiles parameter group) | low |
| `copy_to_doc` | Copy objects from one open document into another | Std_Copy/Paste between documents, Std_DuplicateSelection | low |
| `doc_info` | Read and set document metadata (project, client, author, company, comment, licence), used by title blocks | Std_ProjectInfo | low |
| `task_panel` | Read the open task panel or dialog and accept, cancel or close it when a command was left half done | core Python: Gui.Control.activeDialog / closeDialog | low |
| `workbench` | Switch the user's workbench by voice ("go to TechDraw") | Std_Workbench | low |
| `addons` | List installed add-ons and their versions, and check for updates; installing needs the user's go-ahead | Std_AddonMgr | low |

## 2. 2D drafting and annotation (AutoCAD)

| Tool | Job | Wraps | Priority |
|---|---|---|---|
| `annotation_style` | Text and dimension styles: font, text height, arrow type and size, unit precision, scale per drawing (1:100 / 1:50); apply to existing annotation (AutoCAD DIMSTYLE/STYLE) | Draft_AnnotationStyleEditor, Draft_SetStyle, Draft_ApplyStyle | high |
| `snap_points` | The AI's OSNAP: list endpoints, midpoints, centres, intersections, perpendicular feet and nearest points of objects, so it draws exactly from existing geometry | Draft_Snap_* logic in core Python (Part edge/vertex queries); TechDraw_ExtensionVertexAtIntersection | medium |
| `shape2d` | 2D shapes not in geom: regular polygon (hexagon…), ellipse, point, 3-point arc, donut | Draft_Polygon, Draft_Ellipse, Draft_Point, Draft_Arc_3Points | medium |
| `wire_edit` | Join lines into one polyline, split or break at a point, explode a polyline, lines to a face, to a sketch, to a B-spline, heal | Draft_Join, Draft_Split, Draft_Upgrade/Downgrade, Draft_Draft2Sketch, Draft_WireToBSpline, Draft_Heal | medium |
| `stretch` | AutoCAD STRETCH: move the vertices inside a window by an offset, so a corner of the plan grows without redrawing | Draft_Stretch | medium |
| `boundary` | AutoCAD BPOLY/REGION: closed outline around a picked point from the lines and walls around it (room outline from walls, area to hatch) | core Python (Part face from edges / Draft upgrade) | medium |
| `match_props` | AutoCAD MATCHPROP: copy layer, colour, line width, text/dimension style, or wall thickness/height from one object to others | core Python over ViewObject and object properties | medium |
| `draw_table` | Table on a plan or sheet from given rows (notes, legend, area table, door/window legend), with borders, column widths and text size | TechDraw_SpreadsheetView, Spreadsheet_CreateSheet, Draft texts | medium |
| `text3d` | Text as geometry: outline text for plans and signage, or 3D text extruded, engraved or embossed on a face (product labels, house nameplate, logo) | Draft_ShapeString, Lattice2_ShapeString, PartDesign Pad/Pocket, Part_ProjectionOnSurface | medium |
| `block_attributes` | Block attributes: tags inside a block (door mark, room number, title fields) that each instance fills differently, and a table of the values | core Python (App::Link with properties), AutoCAD ATTDEF/ATTEXT | medium |
| `field_text` | Text that updates itself from a property (room area, level height, sheet number, date) | core Python expressions on Draft text; TechDraw template fields | low |
| `text_replace` | Find and replace text across all notes, labels and sheets ("BED ROOM" → "BEDROOM") | core Python over Draft Text/Label and TechDraw annotations | low |
| `purge` | Remove unused layers, blocks, empty groups, orphan hidden helper objects and broken links; report what went | core Python; BIM_EmptyTrash, Arch_Check | low |
| `legend` | Symbol legend for electrical, plumbing or hatch symbols used on a sheet | symbols_library macro, TechDraw_Symbol, Draft texts | low |
| `guide_line` | Construction or guide lines and points that don't print (SketchUp tape measure, AutoCAD XLINE) | Draft_ToggleConstructionMode, Draft_AddConstruction | low |

## 3. Building design (SketchUp / Revit / Indian residential practice)

| Tool | Job | Wraps | Priority |
|---|---|---|---|
| `push_pull` | SketchUp push/pull: pull or push any face of a solid, wall, slab or box by a distance ("pull that face out 500"), adding or cutting | core Python (face extrude + fuse/cut, Arch additions/subtractions) | high |
| `ref_image` | Put a scanned plan, hand sketch, site survey, photo or PDF page into the model at true scale (two points + known distance) to trace over; opacity, lock | BIM_ImagePlane (Image::ImagePlane), pdftocairo for PDF pages | high |
| `massing` | Buildable envelope and massing from the plot, setbacks, height limit and FSI: the largest allowed volume, and floors that fit the FSI, for feasibility | core Python on the terrain/plot from `terrain`, Arch Structure/Space | high |
| `bylaw_check` | Building rules check: minimum room sizes and widths (NBC 2016 / local bylaws), window area ≥ 1/10 floor area for ventilation, stair width/riser/tread, headroom, parking count, open space, height; each failure with where and the fix | core Python on Arch walls, spaces, windows and stairs | high |
| `vastu_check` | Vastu review against north: entrance direction, kitchen SE, master bedroom SW, pooja NE, toilets and staircase placement, brahmasthan, slopes and water tanks; a grid overlay on the plan and a findings list | core Python (rooms by name + compass zones from the north angle) | high |
| `submission_drawing` | Municipal sanction drawing set: site plan with setbacks marked, key/location plan, floor plans, elevation, section, area statement, door/window schedule and the bylaw title block (owner/architect signature boxes) on submission sheets | composes drawing_set, section_cut, area_statement, schedule, TechDraw pages | high |
| `wall_sweep` | A profile run along walls or edges: chajja (window sunshade), cornice, plinth band, drip mould, skirting, coping | Arch Structure from profile along edges, Part Sweep | high |
| `cost_estimate` | Cost from the takeoff using rates (CPWD DSR or the user's own rate list) per item, with totals and a per-sq-ft figure; also cost of furniture and parts | core Python on `takeoff` / `bill_of_materials` output, Spreadsheet | high |
| `door_window_edit` | Edit an existing door or window: resize, slide along the wall, change sill, flip hinge side or opening direction, change type (sliding, French, casement, ventilator, grill) | Arch Window properties, BIM_Windows | medium |
| `footing` | Foundations: isolated, combined or strip footings under columns, plinth beam, footing schedule and marks | Arch Structure, Reinforcement FootingRebars | medium |
| `rebar_slab_footing` | Rebar in slabs and footings, and bent, L, U and helical bars; the column/beam tool covers straight bars and stirrups only | Reinforcement SlabRebars, FootingRebars, LShapeRebar, UShapeRebar, BentShapeRebar, HelicalRebar | medium |
| `bbs` | Bar bending schedule: every bar's shape, cut length, count and weight per member, as a table and CSV (standard in Indian structural drawings) | Reinforcement BarBendingSchedule, BarShapeCutList, BillOfMaterial | medium |
| `ramp` | Ramps: accessibility ramp at 1:12 with landings and railings, or a car ramp to stilt or basement parking | Arch Stairs/Structure + railing logic, core Python | medium |
| `lift` | Lift: shaft void through every slab, lift car, machine room or overrun on the terrace, lift lobby | Arch Equipment, opening logic | medium |
| `water_tank` | Overhead tank on the terrace, underground sump, septic tank, rainwater-harvesting pit: sized by occupants, placed, with connections | Arch Equipment, core Python | medium |
| `facade_element` | Facade elements: vertical fins, louvres, jaali screens, pergola, cladding panels, elevation features | Arch Panel/PanelCut, Arch Frame, array tools | medium |
| `interior_elevation` | Interior wall elevations per room (kitchen, toilet tiling up to dado, TV wall, wardrobe) with dimensions, tile layout and fixture heights: the working drawings | TechDraw ArchView/ProjectionGroup, Arch SectionPlane per wall | medium |
| `flooring_layout` | Tile/stone layout plan: tile size, start point, joints, borders, inlays, pattern (straight, diagonal, herringbone), cut tiles and count per room | core Python, Draft hatch/arrays | medium |
| `terrain_contours` | Terrain from contour lines or survey levels (sloped hilly plots); building pad cut, cut/fill volumes, drape paths onto the ground | Points, ReverseEngineering ApproxSurface, Mesh, Part | medium |
| `site_setup` | Site geolocation and true north angle (separate from the drawing north arrow), address, survey and plot number; used by sun, vastu and the title block | Arch Site properties (Latitude, Longitude, Declination) | medium |
| `design_option` | Design options A/B/C of a plan or room kept side by side in one file, switch between them, compare their areas | core Python (option groups + visibility), Lattice2 ParaSeries | medium |
| `modular_kitchen` | Full Indian modular kitchen: straight/L/U/parallel layout, base and wall units, tall unit, loft, hob, chimney, sink, appliance garage, shutter finish; plus a kitchen elevation | extends interior.furniture parts code | medium |
| `interior_item` | Interior kinds missing from furniture: pooja unit, ceiling fan, AC indoor/outdoor units, curtains and blinds, Indian WC, shoe rack, crockery unit, dressing table, lofts, swing (jhula), wall panelling | extends interior.py | medium |
| `wall_edit` | Merge two walls into one, split a wall at a point, add/subtract a solid to a wall (niches, arches) | Arch_MergeWalls, Arch_Add, Arch_Remove, Arch_SplitMesh | low |
| `wall_layers` | Wall build-up layers (brick + plaster + cladding + insulation) and named wall types used by takeoff and sections | Arch_MultiMaterial | low |
| `phase` | Renovation phases: mark walls as existing, to demolish or new, drawn dashed/hatched on plans | core Python property + drawing_set styles | low |
| `truss` | Roof truss or space-frame trusses for sheds and large spans | Arch_Truss | low |

## 4. Drawings and sheets (TechDraw / AutoCAD layouts / Revit sheets)

| Tool | Job | Wraps | Priority |
|---|---|---|---|
| `sheet_set` | The sheet set: list pages, renumber, sheet index, paper size and orientation, one multi-page PDF of every sheet, DXF/DWG per sheet | TechDraw_PageTemplate, PageDefault, PrintAll, ExportPageSVG/DXF; Std_PrintPdf | high |
| `drawing_dim` | Add or edit a dimension on a drawing view: length, horizontal/vertical, radius, diameter, angle, chain, baseline/coordinate, hole callout, chamfer; tolerance and fit (H7/g6) | TechDraw_LengthDimension … AngleDimension, Extension*Chain/Coord/Chamfer, HoleShaftFit, ExtensionInsertDiameter | high |
| `sheet_view` | Edit what's on a page: add a view of an object, move, scale or rotate a view, remove a view, add a detail/section/broken view, add an image (logo) | TechDraw_View, ProjectionGroup, SectionView, ComplexSection, DetailView, BrokenView, Image, MoveView, ShareView | high |
| `title_block` | Fill or change title block fields: project, client, drawing number, scale, date, drawn/checked, revision, sheet x of y | TechDraw_FillTemplateFields (EditableTexts) | medium |
| `revision` | Revisions: bump the drawing revision, add a revision table row (rev, date, note), cloud the change, keep a log | TechDraw texts/spreadsheet view, revision_cloud; core Python | medium |
| `drawing_symbol` | Engineering symbols: GD&T frames and datums, surface finish, weld symbols, section markers | TechDraw_SurfaceFinishSymbols, WeldSymbol, Symbol | medium |
| `print_sheet` | Print or plot a sheet to a printer at scale: paper, monochrome/line weights by layer (plot styles) | Std_Print, Std_PrintPreview, TechDraw print | medium |
| `drawing_annotate` | Centre lines, centre marks, cosmetic lines/circles, thread representation, notes and rich text on drawing views | TechDraw CenterLine*, Cosmetic*, ExtensionThread*, RichTextAnnotation, LeaderLine | low |

## 5. Visualisation (Lumion / Enscape)

| Tool | Job | Wraps | Priority |
|---|---|---|---|
| `entourage` | People, cars, scooters, trees, shrubs, potted plants and hedges, plus outdoor furniture, placed or scattered over an area for renders | Blender asset scatter (via the render pipeline), site_feature trees | high |
| `render_material` | Physical render materials: glass, water, polished stone, metal, fabric, leather, wood species, emissive; roughness, bump, reflectivity | Render_MaterialCreator/Applier, Render_MaterialAmbientCGLibrary, Blender principled BSDF | high |
| `render_env` | Render environment: HDRI sky, clear/overcast/cloudy, dusk and night (lights on), fog, rain, exposure; render style (clay/white model, sketch, watercolour) | Render_SunskyLight, ImageLight, Blender world nodes | high |
| `scene` | SketchUp/Revit scenes: camera + visible layers + display style + section + sun time saved together; render every scene in one go | extends named_view; Std_StoreWorkingView | medium |
| `animate` | Video other than a walkthrough: orbit/turntable, drone fly-over, sun moving through a day, exploded-assembly animation, a mechanism moving | ExplodedAssembly (CreateEdgeCamera, PlayForward…), Blender camera paths | medium |
| `panorama` | 360° panorama from a point in a room or outside, for clients to view on a phone or VR | Blender Cycles equirectangular camera | medium |
| `render_camera` | Lens (focal length), depth of field, two-point perspective (vertical lines kept straight), aspect ratio for render and look | Render_Camera, Blender camera settings | low |

## 6. Parts and products (SolidWorks / Fusion)

| Tool | Job | Wraps | Priority |
|---|---|---|---|
| `sketch_edit` | Change an existing sketch: change a dimension value, delete geometry or constraints, trim/extend/split, sketch fillet/chamfer, offset, mirror, array, external geometry projection, toggle construction, validate and fix | Sketcher_Trimming, Extend, Split, CreateFillet, Offset, Symmetry, RectangularArray, External/Projection, ChangeDimensionConstraint, ValidateSketch, ToggleConstruction | high |
| `enclosure` | Enclosure around a PCB or parts: box + lid with wall thickness, PCB standoffs/bosses, screw posts, connector cutouts from the board's edge parts, vents, lip/groove, snap or screw lid | PartDesign + fasteners + kicadStepUp board outline | high |
| `config_table` | Configurations / design table: named variants (S/M/L, 2-cell/4-cell) from a table of parameter values; switch the active one, export each | Spreadsheet configuration table (setConfiguration), Lattice2 ParaSeries | high |
| `assembly_bom` | Assembly bill of materials: every part and fastener with quantity, material, mass, part number, as table and CSV (`bill_of_materials` is for furniture only) | Assembly_CreateBom, Fasteners_BOM, FrameForge_CreateBOM, A2plus CreatePartlist | high |
| `primitive` | Solids beyond box/cylinder/sphere: cone, torus, wedge, prism, tube, ellipsoid, helix, spiral | Part_Cone, Torus, Wedge, Prism, Tube, Ellipsoid, Helix, Spiral; PartDesign additive primitives | medium |
| `datum` | Reference planes, axes, points and coordinate systems (offset or angled plane, plane through 3 points, axis through a hole) to sketch and pattern on | PartDesign_Plane/Line/Point/CoordinateSystem, Part datums, Manipulator DatumLCS | medium |
| `feature_tree` | Fusion timeline: list features in order, suppress/unsuppress, roll back (move tip), reorder, delete a feature with re-attachment | PartDesign_MoveTip, MoveFeatureInTree, Suppressed property | medium |
| `reference_geometry` | Use one part's geometry in another (top-down design: a lid that follows the box, holes that follow the PCB) | PartDesign_ShapeBinder, SubShapeBinder, Part attachment | medium |
| `plastic_feature` | Plastic-part features: screw boss, rib/web, snap-fit hook, lip/groove, vent grille, living hinge | PartDesign + Lattice2 arrays, LCInterlocking livinghinge | medium |
| `split_solid` | Split a solid by a plane or another shape, slice into layers or contours (stacked laser-cut layers, cut a print to fit the bed), split a body into two | Part_Slice, SliceApart, BooleanFragments, CrossSections, Section, XOR | medium |
| `spring` | Springs and coils: compression, extension, torsion; a general helix sweep | PartDesign_AdditiveHelix/SubtractiveHelix, Part_Helix | medium |
| `drive_part` | Power-transmission parts not covered by gear: GT2/HTD timing pulleys, worm gear, planetary set, internal gear, chain sprocket, cycloidal | freecad.gears TimingGear, WormGear, PlanetaryGear, InternalInvoluteGear, CycloidGear; PartDesign_Sprocket | medium |
| `hardware` | Hardware not in fastener: heat-set inserts, PCB standoffs and spacers, threaded rod, dowel pins, circlips, rivets, T-slot nuts, PEM inserts | fasteners FSIUTHeatInsert, FSPCBStandoff/Spacer, FSThreadedRod, ISO2338, DIN471/472, FSPEM* | medium |
| `mech_joint` | The kinematic joints missing from assembly_joint: gears, belt, rack-and-pinion, screw, angle, parallel, perpendicular; limits on joints | Assembly_CreateJointGears, JointBelt, JointRackPinion, JointScrew, JointAngle, JointParallel, JointPerpendicular | medium |
| `motion_study` | Drive a joint through its range (hinge 0–110°, slider stroke), report positions and collisions along the way, record a video | Assembly_CreateSimulation, ExplodedAssembly playback | medium |
| `part_info` | Custom part properties: part number, description, vendor, cost, finish; used by BOMs and title blocks | core Python (App::PropertyString on parts) | medium |
| `airfoil` | NACA/Selig airfoil sections and wings: span, taper, sweep, dihedral, twist (fixed-wing drones) | CurvedShapes Horten/FlyingWing examples, Curves, core Python | low |
| `drone_calc` | Drone sizing: all-up weight from mass_props, thrust/weight per motor-prop-battery, flight time, CG vs. thrust centre | core Python | low |
| `surface_analysis` | Surface quality and moulding checks: zebra stripes, curvature comb, draft-angle map for injection moulding | Curves SurfaceAnalysis, ZebraTool, DraftAnalysis, ParametricComb | low |
| `attach` | Attach an object to a face/edge/vertex of another, so it follows when that changes | Part_EditAttachment, Lattice2 AttachedPlacement | low |
| `shape_fix` | Clean up solids: refine seams after booleans, fix tolerance, reverse, shell to solid, compound/explode | Part_RefineShape, ToleranceSet, ReverseShape, MakeSolid, ExplodeCompound | low |
| `project_on_surface` | Wrap or project a curve, logo or text onto a curved face | Part_ProjectionOnSurface, Curves MapOnFace | low |
| `unfold_surface` | Flatten a curved face or mesh to a flat pattern (papercraft, fabric, bent plywood) | Curves FlattenFace, MeshPart CreateFlatMesh/CreateFlatFace | low |
| `trim_face` | Trim, extend or join surfaces by curves | Curves Trim/TruncateExtend/JoinSurface, Surface_ExtendFace | low |
| `nurbs_patch` | Class-A style NURBS patches from control grids (car/consumer-product surfacing) | Silk ControlGrid*, CubicSurface* | low |
| `bottle_thread` | Bottle-cap (PCO/GPI), buttress, BSW and pipe threads | ThreadProfile CreateBottleObject, CreateButtressObject, CreateBSWObject, CreatePGObject | low |
| `mold` | Mould tooling: parting line, core and cavity from a part with draft | core Python (Part booleans), Curves DraftAnalysis | low |
| `notch_slots` | Egg-crate notches where crossing ribs meet (laser-cut ribs, wing ribs) | CurvedShapes NotchConnector, LCInterlocking crosspiece | low |

## 7. Manufacturing and analysis

| Tool | Job | Wraps | Priority |
|---|---|---|---|
| `slice_print` | Slice a part with PrusaSlicer/Cura/OrcaSlicer CLI for real print time, filament, supports and G-code; auto-orient to lay a face flat | external slicer CLI; 3D_Printing_Tools | medium |
| `mesh_edit` | STL editing: boolean, cut by plane, smooth, scale, fill holes, flip normals, split shells, cross sections, compare deviation to a solid | Mesh_Union/Difference/Intersection, TrimByPlane, Smoothing, FillupHoles, HarmonizeNormals, SplitComponents, CrossSections; Inspection_VisualInspection | medium |
| `fem_study` | Simulation types beyond static: modal/frequency (frame vibration), thermal (heat sinks, enclosures), buckling, thermo-mechanical; self-weight, bearing, centrifugal and temperature loads; mesh refinement | FEM_EquationHeat/Elasticity, ConstraintSelfWeight/Bearing/Centrif/Temperature/HeatFlux, MeshRegion, SolverCalculiX/Elmer | medium |
| `fem_results` | Results after a run: value at a point, plot along a line, contour picture, clip, report | FEM_PostFilterDataAtPoint/DataAlongLine/Contours/ClipRegion, PostVisualization* | medium |
| `cam_op` | More CAM operations: drilling, adaptive clearing, facing, engraving/V-carve (signs, PCB isolation), 3D surface, helix, slot, thread milling, tapping | CAM_Drilling, Adaptive, MillFace, Engrave, Vcarve, Pocket3D, Helix, Slot, ThreadMilling, Tapping | medium |
| `cam_simulate` | Simulate the toolpath on stock: gouges, rapids into stock, remaining material, real cycle time | CAM_Simulator, SimulatorGL, Inspect, Sanity | medium |
| `cam_dressup` | Toolpath dressups: holding tabs, dogbones (CNC furniture), ramp entry, lead in/out, boundary | CAM_DressupTag, DressupDogbone, DressupRampEntry, DressupLeadInOut, DressupPathBoundary | low |
| `cam_tools` | Tool library and stock/fixture setup: create/load bits, multiple setups and work offsets | CAM_ToolBitLibraryOpen/Create/Load, Fixture, ToolController | low |
| `frame_edit` | Finish steel or aluminium frames: mitre/trim member ends, T-slot 2020/2040 aluminium profiles, frame cut list and balloons | FrameForge EndMiter, TrimProfiles, CreateCustomProfiles, CreateBOM, CreateBalloons; dodo frame tools | low |
| `sheet_metal_feature` | Sheet-metal features beyond base/flange/unfold: hem, relief, corner relief, cutout across bends, louvres/dimples (forming), convert a solid to sheet metal, fold along a line | SheetMetal AddHem, AddRelief, AddCornerRelief, AddCutout, Forming, FromSolid, AddFoldWall, ExtendBySketch | low |
| `pipe_fitting` | Fittings on a pipe run: valves, flanges, reducers, caps, U-bolts, tanks; pipe BOM | dodo insertValve, insertFlange, insertReduct, insertCap, insertUbolt, insertTank, pipeQM | low |
| `wood_joinery` | Woodworking joints beyond dowels/pocket screws: mortise and tenon, edge router profiles (round-over, cove, chamfer), edge banding, grain direction | woodworking jointMortiseCut/TenonCut, router*, addVeneer, grainH/V | low |
| `points_to_mesh` | Point cloud to mesh (Poisson), segmentation of a scan into planes/cylinders | Reen_PoissonReconstruction, Segmentation*, Points_Structure | low |

## 8. Electronics (KiCad)

| Tool | Job | Wraps | Priority |
|---|---|---|---|
| `pcb_route` | Route and reroute traces with width per net class (power vs signal), choose layers, copper pour / ground plane, vias; `pcb` lays fixed horizontal/vertical traces | core Python on the pcb objects; KiCad export via netlist | high |
| `drc` | PCB design rules check: clearance, track width for current, annular ring, drill sizes, unrouted nets, parts outside the board, courtyard overlaps | core Python on pcb geometry; kicadStepUp ksuToolsCollisions | high |
| `gerber_export` | Fabrication output: Gerbers (RS-274X), Excellon drill, pick-and-place CSV, fab BOM, zipped for JLCPCB/PCBWay | core Python writer; pcb add-on PCBexportHoles, PCBexportDrillingMap, PCBexportBOM | high |
| `kicad_board` | Open a real KiCad board (.kicad_pcb) as 3D with parts; push an outline, mounting holes and keep-outs from the enclosure back to KiCad; sync part positions both ways | kicadStepUp ksuToolsOpenBoard, PushPCB, PullPCB, PushMoved, PullMoved, Sync3DModels; pcb add-on importers (KiCad, Eagle, gEDA, LibrePCB, IDF) | high |
| `pcb_edit` | Change a board after `pcb`: move/rotate a footprint, reshape the outline, 4 layers, add mounting holes, silkscreen text/logo, board thickness/colour | core Python; kicadStepUp ksuToolsAddTracks/AddSilks, pcb cmdPartMoveModel | medium |
| `footprint_lib` | Real footprints and symbols: search packages (0603, SOIC-8, QFN, JST-XH, XT60), assign to parts, place their 3D models | kicadStepUp ksuToolsLoadFootprint/ImportFootprint, pcb cmdPartAssignModel/FindModel/UpdateModel | medium |
| `spice_sim` | Simulate a schematic with ngspice: operating point, transient (scope traces), AC sweep; values per node | external ngspice CLI from the schematic netlist | low |
| `kicad_model` | Turn a FreeCAD part into a KiCad 3D model (STEP + coloured VRML) or a footprint from a sketch | kicadStepUp ksuToolsExportModel, ksuToolsFootprintGen, ksuToolsExport3DStep | low |
| `chip_package` | IC package 3D models with real pins (SOIC, QFP, QFN, BGA, DIP, SOT) by pin count and pitch | core Python (component-style builder) | low |
| `wire_harness` | Wiring harness: connectors, wire gauges, colours and lengths between parts (drone builds), as a harness drawing and cut list | Cables add-on reports, block_diagram data | low |

---

## Most important 15

1. `camera`: voice "zoom in a bit, look from the left" needs it; today only fixed phrases work.
2. `selection_info`: lets the AI act on "this" and "that wall" the user clicked.
3. `set_many` (with `find`): "make the walls taller" in one call, not one call per wall.
4. `push_pull`: the core SketchUp gesture for the architect.
5. `sketch_edit`: SolidWorks/Fusion users change dimensions all the time; today a sketch can only be added to.
6. `ref_image`: trace over the client's hand sketch, survey or old plan at true scale.
7. `submission_drawing`: the municipal sanction set Indian architects produce on every job.
8. `bylaw_check`: NBC/bylaw room sizes, ventilation, stairs and parking before submission.
9. `vastu_check`: asked about on nearly every Indian residential job.
10. `massing`: FSI/setback envelope at feasibility stage.
11. `entourage`: people, cars and plants; renders look empty without them (Lumion's core).
12. `render_env` + `render_material`: sky, night and fog, plus glass, water and stone, to match Lumion/Enscape output.
13. `sheet_set` + `sheet_view` + `drawing_dim`: editing and plotting sheets after they are generated (AutoCAD layouts).
14. `enclosure`: the most common hobby/pro product job (box around a PCB with standoffs and cutouts).
15. `gerber_export` + `drc` + `pcb_route`: without them the PCB can't go to a fab.

---

## Checked and not needed

These command groups were reviewed and skipped: they are GUI-only, already covered by a tool or in-progress batch, or are documentation and example files.

- **Std window/UI (≈110):** Activate/Cascade/Tile/Close windows, Dock overlays (DockOverlay*), DockViewMenu, ToolBarMenu, ToggleToolBarLock, ViewStatusBar, MainFullscreen, ViewFullscreen/Dock/Undock, DlgCustomize, UserInterface, ReloadStyleSheet, WhatsThis, About/AboutQt, the help, forum, website and donation links (OnlineHelp, FreeCADForum, FreeCADUserHub, FreeCADWebsite, FreeCADDonation, ReportBug, DevHandbook, PythonHelp), MDITest*, Test1–6, TestCmdFuncs, TestConsoleOutput, TestProgress*, TestQM/TestReloadQM, the macro debugger (MacroAttachDebugger, MacroStartDebug, MacroStepInto/Over, MacroStopDebug, ToggleBreakpoint), RestartInSafeMode, SendToPythonConsole, SceneInspector, the stereo views (ViewIvStereo*, ViewVR), ViewIvIssueCamPos, ViewExample1–3, ViewLoadImage, ViewCreate, FreezeViews, the tree view commands (TreeCollapse/Expand/Drag/MultiDocument/SingleDocument/Sync*/PreSelection/RecordSelection), ToggleNavigation, ToggleSelectability, ToggleSkipRecompute, ToggleFreeze, UserEditMode, Edit, Properties, TextDocument, ProjectUtil, Quit, Windows/WindowsMenu.
- **Std covered by tools:** New/Open/Save/SaveAs/SaveCopy/SaveAll/Revert/CloseActiveWindow (doc tools, save_as, doc_close), Undo/Redo (undo, redo, undo_steps), Delete, Recompute/Refresh, Group, Hide/Show/ToggleVisibility, Measure, SetMaterial, Expressions/VarSet (params), Link* (clone; external files go to `xref`), Import/Export, ToggleClipPlane (clip_plane), ViewScreenShot (look path=), StoreWorkingView/RecallWorkingView/ViewSaveCamera/ViewRestoreCamera (named_view), RandomColor (paint), Copy/Cut/Paste/DuplicateSelection (copy), SelectAll/BoxSelection/SelBack/SelForward/ClarifySelection (select; queries go to `find`), Placement/Transform (move/rotate; absolute goes to `place_at`), UnitsCalculator (AI computes), TextureMapping (texture).
- **AutoCADFeel (18):** UI behaviour only (Apply/Restore feel, Grid, Ortho, Osnap, Orbit, Pan, PickAdd, SelectPrevious, ToggleRibbon, ToggleSelect, Cycle, FocusCommandLine, Search, Section). PlaceDoor/PlaceWindow/Stairs are covered by door, window and stairs.
- **Draft (83):** the Snap_* buttons, ShowSnapBar, ToggleGrid, SelectPlane, WorkingPlaneProxy, ToggleConstructionMode, ToggleDisplayMode, SubelementHighlight and SelectGroup are interactive aids (the AI-side need is `snap_points`). Line, Wire, Arc, Circle, Rectangle, BSpline, BezCurve, CubicBezCurve, Text, Dimension, Label, Move, Rotate, Scale, Offset, Trimex, Fillet, Mirror, Array/OrthoArray/PolarArray/CircularArray/PathArray/PathLinkArray/PointArray/PointLinkArray, Clone, Hatch, Layer/LayerManager/AddToLayer, AddNamedGroup/AddToGroup/AutoGroup, Edit and Shape2DView are covered. PathTwistedArray, Facebinder, Slope and FlipDimension were judged too niche (set_prop covers flipping).
- **BIM/Arch/IFC (135):** Welcome, Tutorial, Help, Examples, Setup, ProjectManager, Views, TogglePanels, Trash/EmptyTrash, ResetCloneColors, ToggleSubs, ToggleIfcBrepFlag, IfcExplorer, IFC_UpdateIOS and SelectNonSolidMeshes are GUI or maintenance. Wall, Window, Door, Slab, Roof, Stairs, Space, Level, Building, Site, Project, Structure, Column, Beam, CurtainWall, Axis/AxisSystem/Grid, SectionPlane/CutPlane, Schedule, Rebar, Pipe/PipeConnector, Profile/Frame (steel_frame), Equipment (furniture, plus `water_tank`/`lift`), Fence (compound_wall), Layers, Leader, Dimension*, Text, Box, Extrude, Offset2D, Copy, Clone, Nudge*, Background, TDPage, TDView, Create2DViews, Shape2DView/Shape2DCut (drawing_set, section_cut), Material (finish/material), Builder/Fuse/Cut/Common/Compound (boolean) and IFC Save/SaveAs/ConvertDocument/MakeProject (export_file ifc) are covered. Classification, IfcProperties, IfcQuantities, IfcElements, IfcSpreadsheet, Preflight and Arch_Check (IFC handover data) were judged low and left out; they can be added if IFC exchange with consultants becomes a request. Panel, PanelCut, PanelSheet and Nest are folded into `facade_element`. Survey is covered by measure and takeoff. Reextrude, Rewire, Glue, Convert, Unclone, Reorder, MoveView, SimpleCopy, StructuresFromSelection and StructuralSystem are minor variants of covered tools.
- **Sketcher (135):** creation commands are covered by `sketch` (line, polyline, rect, circle, arc, slot, point, constraints). Editing goes to `sketch_edit`. Selection helpers (Select*Constraints, SelectElementsWithDoFs, SelectOrigin/Axes, SelectConflicting/Redundant/Malformed), view toggles (ViewSketch, ViewSection, Grid, Snap, RenderingOrder, SwitchVirtualSpace, CompBSplineShowHideGeometryInformation, BSplineComb/Polygon display), EditSketch/LeaveSketch/StopOperation, CopyClipboard and Paste are GUI-only. Conic arcs (hyperbola, parabola) and the B-spline degree, knot and weight editors are niche.
- **Part (73):** BoxSelection/EdgeSelection/FaceSelection/VertexSelection/SelectFilter/RemoveSelectionGate are GUI aids. Box, Cylinder, Sphere, Extrude, Revolve, Fillet, Chamfer, Mirror, Scale, Boolean/Cut/Fuse/Common, Loft, Sweep, RuledSurface, Import/Export, Offset2D (offset), ShapeFromMesh/PointsFromMesh (mesh), Defeaturing (defeature), CheckGeometry (analyze/verify), Thickness (shell), CoordinateSystem/Datum* (`datum`) and ShapeInfo (get_prop/inspect) are covered. JoinConnect/JoinEmbed/JoinCutout and ElementCopy/TransformedCopy/SimpleCopy are niche variants.
- **PartDesign (42):** Body, Pad, Pocket, Revolution, Groove (revolution cut=true), Hole, Chamfer, Fillet (fillet), Draft, Thickness (shell), LinearPattern/PolarPattern/Mirrored (pattern), Loft/Pipe (loft, sweep), NewSketch, InvoluteGear (gear) and Boolean are covered. MultiTransform, Clone, DuplicateSelection, Migrate, WizardShaft/WizardShaftCallBack and CompPrimitive menus are niche or GUI.
- **Assembly (25):** Create/Activate/Insert/InsertLink/InsertNewPart/Solve/ToggleGrounded and the fixed, revolute, cylindrical, slider, ball and distance joints are covered by assembly_joint. CreateView is covered by explode. ExportASMT is niche. The other joint kinds, BOM and simulation are listed above.
- **TechDraw (127):** StackTop/Bottom/Up/Down, ClipGroup*, ToggleFrame, RedrawPage, ShowAll, ActiveView, ExtensionLockUnlockView, Increase/DecreaseDecimal, Insert/RemovePrefix, CustomizeFormat, Select/ChangeLineAttributes, DimensionRepair, Extent dims, Align vertexes, Midpoints/Quadrants and CosmeticEraser are fine-grained GUI editing (the useful ones are rolled into `drawing_dim`/`drawing_annotate`). ProjectionGroup, SectionView, DetailView, Balloon, Hatch/GeometricHatch, SpreadsheetView and ArchView are covered by eng_drawing, drawing_set, section_cut and schedule.
- **FEM (94):** ClippingPlaneAdd/RemoveAll, ResultShow, ResultsPurge, PostApplyChanges, PostBranchFilter, PostCreateFunctions, MeshDisplayInfo, MeshClear, Examples, SolverControl and SolverCalculiXCcxTools are GUI or housekeeping. Static analysis is covered by fem_static. Electromagnetic (Magnetodynamic, Electrostatic, CurrentDensity, Magnetization, Electricforce), fluid (Flow, FluidBoundary, Fluid1D), contact/tie/spring/transform constraints, nodes/elements sets, Mystran/Z88 solvers and nonlinear/reinforced materials are folded into `fem_study` or are specialist.
- **CAM (56):** ToolBitDock, OpActiveToggle, SelectLoop, SetStartPoint, Comment, Stop, Custom, Probe, PropertyBag, ExportTemplate, Array, Compound, SimpleCopy, OperationCopy, Area/Area_Workplane, Shape/PathShapeTC, DressupAxisMap/ZCorrect/DragKnife/Array and Deburr are internal or specialist. Job, Profile, Pocket_Shape and Post are covered by cam_job.
- **Mesh/MeshPart (43):** Import, Export, FromPartShape, FromGeometry, Evaluation, EvaluateSolid, Decimating, RemeshGmsh, BuildRegularSolid and BoundingBox are covered by mesh and print_export. AddFacet, EvaluateFacet, FillInteractiveHole, RemoveCompByHand, PolyCut/PolySegm/PolySplit/PolyTrim and VertexCurvature/CurvatureInfo are interactive picking tools.
- **Points (6), Reverse Engineering (12), Inspection (2):** Points Import (points_import), Approx* (fit_surface) and the rest fold into `points_to_mesh` or `mesh_edit`. Points Export/Merge/Convert and ViewTriangulation/MeshBoundary are minor.
- **Robot (15):** covered by robot_arm and robot_trajectory (in progress). RestoreHomePos/SetHomePos/SetDefaultOrientation/SetDefaultValues/Simulate are GUI. ExportKukaCompact/Full (KRL program export) is niche.
- **Spreadsheet (15):** cell formatting (Align*, Style*, Merge/SplitCell) is GUI. CreateSheet, SetAlias and cells are covered by params. Import/Export CSV is low and can be a `params` option.
- **Surface (6):** Filling, GeomFillSurface and Sections are covered by surface. BlendCurve is covered by blend_curve. CurveOnMesh and ExtendFace fold into `trim_face`.
- **OpenSCAD (15):** covered by openscad_run, scad_hull and scad_minkowski. ColorCodeShape, ExplodeGroup, ExpandPlacements, RemoveSubtree, ReplaceObject, IncreaseToleranceFeature, the mesh-feature variants and Edgestofaces are internals.
- **Material (3):** the editor and inspect dialogs are GUI. Assignment is covered by material.
- **Test (11):** test runners.
- **Lattice2 (96):** lattice_array covers the arrays. RecomputeLocker*, Help_*, Inspect*, the Downgrade*/CompoundFilter/ArrayFilter* internals, Placement* helpers, ViewFromPlacement, ExposeLinkSub and SubLink were skipped. ShapeString is covered by `text3d`. ParaSeries/TopoSeries are covered by `config_table`/`design_option`.
- **fasteners (≈190 one-per-standard commands + 11 tools):** the per-standard buttons are all the same job, covered by fastener; the extra kinds are in `hardware`. Fasteners_BOM goes to `assembly_bom`. ScrewCalculator, 3dPrintSettings, Flip, Move, MatchType*, ChangeParameters, RestoreProperties, Search and Simplify are fine-grained edits via set_prop/move.
- **3D_Printing_Tools (29):** the colour buttons (paint), Transparency*/Line width (`appearance`), Hide/Show, Scale_* and ReScale/Descale/Scale50 (scale, units), and Bed/Die length and Bounding box (measure, print_export).
- **A2plus (48):** superseded by FreeCAD 1.1 Assembly (assembly_joint). Its constraint variants, isolate/transparency/tree-repair/debug and part-info commands are covered or legacy. CreateCutListOptimizerPartlist is covered by cut_list.
- **kicadStepUp (≈80):** documentation, demo files (.pdf, .odp, .odg, .FCStd, .kicad, .step, launch scripts) and cheat sheets are not commands. Tree/visibility/highlight/transparency toggles, EditPrefs, StepImportMode*, RemoveSuffix/RemoveTimeStamp, ColoredBinder/ColoredClone, ResetPlacement, CopyPlacement, LoopSelection, Selection2Edges, Caliper, Aligner, Mover and TurnTable are GUI helpers or covered by measure, align_face and move. Collisions is covered by clash. DXF import/export is covered by import/export_file. Board, model and footprint work is listed in section 8.
- **pcb add-on (6 commands + format importers):** ScriptCmd_OpenSketcherWorkbench and cmdExplodeEdit are GUI. The importers and model assignment are in `kicad_board`/`footprint_lib`.
- **ExplodedAssembly (20):** GoToStart/End, PlayForward/Backward, StopAnimation, ToggleTrajectoryVisibility and Rotate15 are playback buttons. Trajectory and camera creation is in `animate`.
- **Cables (24):** Cable, CableConduit, CableBox, WireFlex, Profile and Material are covered by cable_run. Attach/Detach*/AddVertex/DelVertex/SupportLine/SupportPoint/CompoundPath/Edit are route-editing details. ElectricalDevice, CableLightPoint, CableConnector and CreateReports are minor (the drawing_set electrical sheet covers device symbols; harness reports are in `wire_harness`). LayersExtended and PartsLibrary are GUI.
- **dodo (≈55):** insertPipe/insertRoute/insertPath/insertPypeLine/insertElbow/insertBranch/makeHeader/breakPipe/joinPype/extend* are covered by pipe. The fittings are in `pipe_fitting`. frameIt/levelBeam/pivotBeam/shiftBeam/stretchBeam/rotJoin/spinSect/reverseBeam are covered by steel_frame and `frame_edit`. The workplane helpers (moveWorkPlane, offsetWorkPlane, rotateWorkPlane), selectSolids, queryModel, point2point, mateEdges, alignEdge/alignFlange, laydown/raiseup, flat and dpCalc are GUI or niche.
- **woodworking (≈100):** the panel* copy/move/resize/side/face/between variants are covered by wood_panel, move and align. The magic* manager/start/settings/view/colors commands are GUI. Drill*, dowels, cutDowels and magicDowels are covered by wood_joint. The joints and router profiles are in `wood_joinery`. magicCNC goes to `cam_op`. getDimensions/scanObjects/sheet2export/DOCS* are covered by cut_list and export_file.
- **Manipulator (13), Silk (~30), ThreadProfile (9), CurvedShapes (6), Curves (~25), Gridfinity (12), Defeaturing (6), LCInterlocking (6), FrameForge (14), Reinforcement (14), SheetMetal (19), freecad.gears (14), HistoryWorkbench (10):** the main jobs are covered by the existing or in-progress tools (align_face, place_by_measure, blend_surface, thread, curved_*, blend_curve, sweep_rails, gordon_surface, gridfinity_*, defeature, laser_box, steel_frame, rebar, sheet_metal, gear/gear_pair, and the in-progress History tool). The rest are in the rows above (`nurbs_patch`, `bottle_thread`, `notch_slots`, `frame_edit`, `rebar_slab_footing`, `bbs`, `sheet_metal_feature`, `drive_part`, `surface_analysis`, `unfold_surface`, `trim_face`). Reload_Silk, AddNewCommand, the settings dialogs and the online calculator are GUI.
- **Render add-on (26):** the Povray/Luxcore/Appleseed/Ospray/Pbrt renderer choices and Projects/Settings/Help are superseded by the Blender Cycles pipeline (render, blender_live, walkthrough, light_fixture, texture). Material and sky items are in `render_material` and `render_env`.
- **symbols_library (macro):** compass roses, projection symbols and section marks are covered by north_arrow and section_cut. Anything else is in `legend`.
- **Out of scope for now:** Revit worksets (multi-user sharing; FreeCAD is single-user, so History/git is the stand-in), topology optimisation / generative design, energy analysis, ASIC/chip layout (only package models are in `chip_package`), native SKP/F3D/SLDPRT import (no open readers; would need an external converter, which would extend import_file).
