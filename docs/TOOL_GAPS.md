# Missing AI tools (2026-12-02)

Today: 73 tools. Measured against what's been asked for: AutoCAD-style 2D drafting, SketchUp-style building design and Lumion-style visuals (for the architect friend), SolidWorks-level parts, and drones, chips and circuits. Evidence: the user's requests, the AI's 91 hand-written scripts across 20 sessions, and FreeCAD's 2,153 commands, which have no tool.

## A. 2D drafting (AutoCAD)
Have: line, arc, circle, rect, polyline, curve, plan_text, plan_dimension (linear only).
1. offset
2. trim / extend
3. fillet / chamfer of 2D corners
4. mirror
5. rotate
6. scale
7. polar and path arrays (array is rectangular only)
8. hatch: tile, concrete, brick, earth, insulation
9. angular, radial and aligned dimensions
10. leader / callout
11. layers: create, assign, colour, hide, lock
12. blocks / clones: reusable symbols, linked copies
13. measure: distance, angle, area, perimeter
14. import and export: DWG/DXF in and out, PDF, SVG, IFC, STEP, STL

## B. Buildings (SketchUp / AutoCAD Architecture)
15. columns and beams
16. curtain wall
17. railing, parapet, balcony
18. openings in walls and slabs: skylight, stair void, shaft
19. L-shaped, U-shaped and spiral stairs (stairs is straight only)
20. plans per level stacked on the right storey (the penthouse plan was drawn beside the ground floor)
21. door, window and room schedules
22. area statement: built-up / carpet area, FSI, setbacks
23. section at any cut line (drawing_set has one fixed section)
24. site: terrain, compound wall, gate, driveway, pool, landscaping
25. quantity takeoff / BOQ: concrete, brick, plaster, paint, tiles (bill_of_materials covers furniture only)
26. sun study and shadows by date, time and location
27. real textures on materials
28. walkthrough video export

## C. Parts (SolidWorks)
29. parametric sketch with constraints
30. PartDesign pad / pocket / revolution in a Body (extrude is Part only)
31. holes: counterbore, countersink, threaded
32. chamfer, shell, draft
33. feature patterns and mirror
34. loft and sweep
35. assembly with joints / mates
36. fasteners: real ISO screws, nuts, washers (inside component only today)
37. gears
38. sheet metal with flat pattern
39. engineering drawing: views, dimensions, tolerances, title block (parts_sheet isn't one)
40. stress analysis (FEM)
41. mass properties: mass, centre of gravity, volume by material
42. clash / interference check
43. parameters table driving the design
44. CNC toolpath / G-code
45. 3D-print export and checks

## D. Electronics
46. edit a schematic: change a value, rename a net, move, rotate, add or remove a part
47. electrical rules check: unconnected pins, single-pin nets, overlapping labels
48. multi-sheet schematics
49. PCB: board outline, footprints, traces; KiCad export
50. electronics BOM and netlist export

## E. Seeing and organising
51. focus on an area or point (focus targets objects only)
52. inspect a group: members with positions and sizes
53. delete a group with its contents
54. named views, section / clipping plane, background
55. isolate in the user's view
56. rename and group objects
57. align and distribute

## Also: explanations of existing tools
23 tools explain none of their arguments; 34 explain only some (furniture: 16 arguments unexplained).

## F. Found on the second pass
58. documents: list, switch, close, save as, templates
59. units: metric / imperial for the document and how results are reported
60. import any file: DWG, DXF, STEP, IGES, STL, OBJ, IFC, SVG, SKP (via import_file)
61. export: PDF of TechDraw pages, DXF/DWG, IFC, STEP, STL, OBJ, glTF
62. spreadsheet: set/get cells and drive properties with expressions
63. physical materials: density, assign from the library, used by mass/FEM
64. mesh: import, repair, decimate, mesh to solid (scans, STL downloads)
65. point clouds (scans) in
66. curved surfaces: fill, blend, ruled surface (Surface / Curves add-on)
67. structural steel profiles: I/H/C/angle/tube frames (FrameForge)
68. rebar in columns, beams and slabs (Reinforcement)
69. 3D plumbing pipes and fittings (dodo)
70. 3D electrical runs: boxes, conduits, wires (Cables)
71. laser-cut / finger-joint boxes (LCInterlocking)
72. woodworking cut lists and panels (Woodworking)
73. 3D lights that actually light the render (fixtures as Blender lights)
74. annotations: revision cloud, north arrow, scale bar, grid lines / axes
75. TechDraw pieces: projection group, section view, detail view, dimensions, balloons, hatch
76. undo several steps / jump to a step from chat (replay tools exist; no "undo 3")

Batches being built (2026-12-02): draft2d (A + rename/group/align), bimx (B), partdesign (C modelling), mfg (C assemblies/drawings/analysis/manufacturing + F 63-72), elec_io (D, E, F 58-62, 74-76).
