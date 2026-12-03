"""What each argument means, returned by `fcad help <tool>` so the AI doesn't learn it by trial and error."""

POINTS = "points as 'x,y; x,y; ...' (units ok: \"0,0; 30ft,0; 30ft,24ft\"); a JSON list of 'x,y' strings also works"
SEGMENT = ("wall segment index from 0, in the order the wall's points were given; walls_from_rect: 0 = along +x from "
           "the origin (south), 1 = east, 2 = north, 3 = west")

DOCS = {
    "render": {"view": "current (exactly what the user sees), iso, front, rear, left, right, top, inside (with room=), "
                       "dollhouse (roof and ceilings off)",
               "quality": "final = Blender Cycles on the GPU (5-20 s; the very first render compiles shaders, ~3 min), "
                          "draft = EEVEE (fast preview)",
               "materials": "from colours and names: glass is see-through, metals shine, fabric/wood/stone/tile get "
                            "their roughness; LED/glow parts emit light",
               "result": "PNG path (Read it to check) and it opens for the user in Preview (show=0 to skip)",
               "example": "render view=inside room=Living"},
    "python": {"code": "FreeCAD Python run in the open model; names ready: App, Gui, doc, Part, Draft, Arch, Vector",
               "stdin": "fcad python <<'EOF' ... EOF  (best for more than a line)",
               "result": "set result=... to return a value; print() output comes back; new objects are listed",
               "rules": "one call = one undoable step; an exception or a broken object undoes everything",
               "example": "fcad python code=\"b=doc.addObject('Part::Box','B'); b.Length=50\""},
    "schematic": {"parts": "JSON list: ref, type (resistor, capacitor, capacitor_polar, inductor, diode, led, zener, "
                           "crystal, fuse, switch, battery, motor, npn, mosfet_n, ic, connector), value, at 'x,y' (mm), "
                           "rotation; ic: pins [[number, name, side L/R/T/B]]; connector: names [...]",
                  "nets": "JSON list of [net name, [\"R1.1\", \"U1.PA5\", ...]]; GND/VCC/3V3/5V/VBAT get "
                          "ground/power symbols, two-pin nets a wire, others a net label at each pin. Pin names: "
                          "resistor/capacitor/inductor/crystal/fuse/switch/motor 1, 2; capacitor_polar/battery +, - "
                          "(or 1, 2); diode/led/zener A, K; npn B, C, E; mosfet_n G, D, S; ic its pin numbers or "
                          "names; connector 1..n",
                  "how": "JSON with braces can't go inline in Bash: write the line to a file and run `fcad batch < "
                         "file`",
                  "preset": "flight_controller: the drone board's full circuit (STM32F405, IMU, baro, crystal, "
                            "regulator, decoupling, USB, ESC and RX connectors) matching component flight_controller",
                  "result": "also a TechDraw page '<title> page' (A3/A2/A1, fitted, title block) in page",
                  "example": "schematic preset=flight_controller"},
    "drawing_set": {"sheets": "any of plan, elevations, section, electrical, plumbing, ceiling (default all); ceiling alone works on the 2D floor plan before walls exist",
                    "ceilings": "Living:beams,Entry:tray,... (or JSON) - flat|tray|beams|none per room: sets each room's ceiling style (the same styles finish builds in 3D)",
                    "ceiling_height": "slab underside for rooms without walls yet, e.g. 3.2m (default 2.7 m)",
                    "cut_height": "plan cut above the floor, default 1.2 m",
                    "result": "white sheets beside the model with title blocks: plan (cut walls, door swings, windows, "
                              "furniture, room tags, dimensions, north), elevations, section A-A, electrical "
                              "(lights, switches, sockets, circuits, legend), plumbing (fixtures, cold/hot, drains)",
                    "pages": "each sheet also goes on its own TechDraw page ('Floor plan page', ...): ISO A3/A2/A1 "
                             "paper, a standard scale (1:50, 1:100...) and a filled-in title block; returned in pages",
                    "example": "drawing_set sheets=plan,electrical"},
    "sheet_page": {"refs": "label of the sheet group (Draft wires/circles/rectangles, texts, linear dimensions, "
                           "Part edge outlines, filled faces); a group of sheet groups (Drawings) gives one page each",
                   "title": "title-block title and page label '<title> page' (default: the group label); "
                            "running it again replaces that page",
                   "true_scale": "true (default): a standard scale such as 1:50 or 2:1; false: fit the paper (NTS), "
                                 "for schematics and diagrams",
                   "svg": "also write the whole page (paper, title block, drawing) to this .svg path",
                   "doc_type": "title-block document type, default Drawing",
                   "skipped": "objects labelled *paper*, 'title block*', 'sch frame*'/'sch title*', white filled "
                              "faces and solids (the page has its own paper and title block)",
                   "result": "pages: page labels (paper size and scale in the summary); schematic, drawing_set, "
                             "parts_sheet and block_diagram make their pages themselves",
                   "example": "sheet_page refs='Bracket sheet' title='Bracket - top view' svg=/tmp/bracket.svg"},
    "component": {"kind": "frame, motor, propeller, flight_controller, esc, battery, receiver, capacitor, strap, screw",
                  "at": "'x,y,z' (mm)", "rotation": "degrees about z", "flip": "1 = upside down",
                  "frame result": "motor_mounts (x,y,z per arm), stack_base_z, top_z for placing the rest",
                  "example": "component kind=motor at=77.8,77.8,9"},
    "parts_sheet": {"kinds": "JSON list of component kinds to lay out without building them",
                    "refs": "or existing assemblies ('all')", "origin": "'x,y' where the sheet starts",
                    "example": "parts_sheet kinds='[\"motor\",\"flight_controller\"]'"},
    "explode": {"refs": "assembly labels or 'all'", "factor": "1 = apart, 0 = back together",
                "axis": "auto, z (stacked), radial", "example": "explode refs=Motor factor=1.2"},
    "wall": {"points": POINTS, "thickness": "default 200 mm (6in when you work in feet)",
             "height": "default: the level height, else 3 m (8' in a feet-inch model)", "align": "left/center/right of the drawn line",
             "closed": "true joins the last point to the first", "example": "wall points=\"0,0; 20ft,0; 20ft,12ft\" height=9ft"},
    "walls_from_rect": {"totals": "the summary's total is the drawn line (rectangle perimeter); it also names the centreline (what state reports) and the outside size",
                        "origin": "corner the rectangle starts from (its lower-left)",
                        "align": "inside: walls inside the rectangle (outside size = width x depth); outside; center",
                        "segments": SEGMENT, "example": "walls_from_rect width=30ft depth=24ft height=8ft align=inside"},
    "door": {"wall": "wall label", "segment": SEGMENT,
             "offset": "distance from the segment's start to the opening's START edge (not its centre); at a corner the "
                       "opening must stay clear of the adjoining wall (a refusal gives the max offset)",
             "at": "'x,y' point: the opening CENTRE is placed there, on the nearest segment. Give at OR offset: "
                   "if both are given, offset wins and at only picks the segment",
             "width": "default 900 mm (3' in a feet-inch model)", "height": "default 2100 mm (6'8\")", "sill": "height of the bottom above the wall base",
             "example": "door wall=Wall at=15ft,0 width=3ft height=6ft8in"},
    "window": {"wall": "wall label", "segment": SEGMENT,
               "offset": "distance from the segment's start to the opening's START edge",
               "at": "'x,y' point for the opening CENTRE; give at OR offset (offset wins if both)",
               "sill": "default 900 mm above the wall base (3' in a feet-inch model); width 1200 mm / 3', height 1200 mm / 4'", "example": "window wall=Wall at=6ft,0 width=3ft height=4ft sill=3ft"},
    "slab": {"ref": "wall/room/outline label: the slab covers its footprint", "outline": POINTS,
             "top": "true (default): the slab's TOP is at the level/elevation, so it hangs below the floor line",
             "elevation": "z of the top (or bottom when top=false); default the level, else 0",
             "example": "slab ref=Wall thickness=4in"},
    "roof": {"ref": "wall/outline label; with a wall the roof sits on the wall tops", "outline": POINTS,
             "style": "hip (slopes on every side), gable (two slopes; with ref=<wall> that wall rises to fill the "
                      "triangular ends), shed (one slope rising to high_side), flat (slab with overhang). Pick what "
                      "suits the design; a 4-sided outline is needed for gable/shed",
             "pitch": "angle ('30deg') or rise/run ('6/12')", "overhang": "eave overhang beyond the outline",
             "elevation": "eave height; default: wall top (ref=wall), else level top",
             "example": "roof ref='Exterior wall' style=gable pitch=6/12 overhang=1ft"},
    "furniture": {"kind": "sofa, armchair, coffee_table, side_table, tv_unit, rug, floor_lamp, plant, dining_table "
                          "(chairs included, seats=4/6/8), chair, kitchen_counter (sink + cooktop, uppers=1 adds wall "
                          "cabinets), kitchen_island, upper_cabinets, fridge, stove, toilet, vanity (basin + mirror), "
                          "shower (glass), bathtub, washer, bed (size=single/double/queen/king, headboard at the back), "
                          "nightstand (with lamp), wardrobe, desk, bookshelf",
                  "room + against": "easiest placement: room=Bath against=north puts the piece's back on that wall "
                                    "(it steps clear of the wall and faces into the room); along = distance of its "
                                    "centre from the room's west end (north/south walls) or south end (east/west)",
                  "at": "or the centre 'x,y' with facing=north/south/east/west (the way the FRONT faces)",
                  "checks": "the reply warns when a piece cuts into a wall or another piece, or leaves its room: move it",
                  "colours": "from the palette (fabric, wood, cabinet, counter); color= overrides, accent= the cushions/books",
                  "plan_only": "1 draws only its 2D symbol on the floor plan (the furnished plan for the design "
                               "stage); furnish_from_plan later builds every symbol in 3D at the same place",
                  "built as": "an assembly of named parts (panels, rails, legs, doors, cushions) and fixings (screws, "
                              "bolts, hinges, brackets); bill_of_materials lists them",
                  "example": "furniture kind=sofa room=Living against=south along=2.3m"},
    "furnish_from_plan": {"room": "optional: only this room's pieces", "example": "furnish_from_plan"},
    "bill_of_materials": {"ref": "optional: one piece", "returns": "per piece: parts with sizes and materials, "
                                                                  "fixings with counts; CSV path"},
    "palette": {"name": "modern_warm, scandinavian, industrial, mediterranean, coastal, tropical, minimal, traditional",
                "overrides": "JSON of roles to change: exterior, interior, accent, floor, wet_floor, kitchen_floor, "
                             "ceiling, roof, fabric, wood, cabinet, counter, metal, rug",
                "example": "palette name=scandinavian overrides='{\"accent\":\"teal\"}'"},
    "finish": {"room": "plan room name", "floor": "material: oak, walnut, light oak, maple, teak, white tile, grey tile, "
                                                  "terrazzo, terracotta tile, marble, polished concrete, slate ... "
                                                  "default from the palette by room type (wet rooms get tile)",
               "walls": "colour of this room's walls (inside faces only)",
               "accent + accent_side": "one feature wall in another colour, e.g. accent=terracotta accent_side=north",
               "ceiling": "flat, tray (dropped border with a lit edge), beams (wood beams across the short span), none",
               "example": "finish room=Living floor=walnut accent=sage accent_side=north ceiling=tray"},
    "paint": {"refs": "labels", "color": "name, '#rrggbb' or 'r,g,b'", "example": "paint refs=Door color=navy"},
    "room": {"ref": "closed wall or outline", "polygon": POINTS, "height": "default the level height"},
    "stairs": {"start": "'x,y' where the bottom riser stands (centre of the stair width)",
               "direction": "+x, -y, 45deg or 'dx,dy': the way you walk UP",
               "steps": "number of RISERS (default height / 180 mm); the top riser lands on the upper floor, so the "
                        "run = (steps - 1) x tread",
               "height": "total rise, default the level height", "tread": "going per step, default 280 mm",
               "rules": "risers outside 100-200 mm (4-8\") or treads outside 230-350 mm warn; risers over 250 mm are refused",
               "example": "to end at a deck edge x=30ft going -x with steps=3 tread=11in: run 22in, so start=31ft 10in,12ft"},
    "move": {"refs": "JSON list of labels, e.g. refs='[\"Wall\"]'", "by": "'dx,dy[,dz]' with units"},
    "reshape": {"points": POINTS + "; doors/windows keep their segment and offset"},
    "set_prop": {"value": "with units for lengths/angles; lists take one value for every element (Overhang=0.6m)"},
    "line": {"start": "'x,y[,z]'", "end": "'x,y[,z]'"},
    "polyline": {"points": POINTS, "closed": "true closes it and makes a face (reports area)"},
    "arc": {"start_angle": "0deg = +x, counter-clockwise", "end_angle": "counter-clockwise from start"},
    "curve": {"points": POINTS, "kind": "bspline: passes THROUGH the points; bezier: points are CONTROL points (the curve "
                                        "starts and ends on the first/last only)", "closed": "true makes a loop",
              "example": "curve kind=bezier points=\"15ft,-4ft; 15ft,-12ft; 20ft,-16ft; 28ft,-16ft\" name=GardenPath"},
    "extrude": {"ref": "closed profile (polyline closed=true, rect, circle) for a solid", "height": "along the profile normal",
                "by": "'dx,dy,dz' direction instead of height", "solid": "false makes a surface from an open profile",
                "example": "circle center=28ft,-15ft radius=3in name=PostProfile, then extrude ref=PostProfile height=8ft name=Post"},
    "revolve": {"axis_point": "'x,y,z' on the axis", "axis_dir": "x, y, z, -x... or 'dx,dy,dz'", "angle": "default 360deg"},
    "boolean": {"op": "cut / fuse / common", "base": "solid label", "tools": "label or JSON list of solids"},
    "band": {"ref": "curve/line/polyline label", "width": "total width, centred on the curve",
             "thickness": "optional: makes a slab of this thickness (else a flat strip)",
             "example": "band ref=GardenPath width=3ft thickness=2in name=PavedPath"},
    "box": {"corner": "lower-left-bottom 'x,y[,z]'", "example": "box corner=0,0 length=4ft width=2ft height=3ft"},
    "cylinder": {"center": "centre of the base 'x,y[,z]'", "radius": "or diameter (one of them)",
                 "example": "cylinder center=28ft,-15ft diameter=6in height=8ft name=Post"},
    "fillet": {"edges": "'all' or edge numbers '1,3,5'", "radius": "too big a radius is refused with a hint"},
    "step_edit": {"n": "step number from replay_list", "args": "JSON object of the arguments to change, e.g. args='{\"height\":\"9ft\"}'",
                  "dry_run": "1 lists later steps that name what step n made; nothing changes"},
    "step_delete": {"n": "step number", "dry_run": "1 lists the later steps that would fail"},
    "verify": {"views": "any of iso, iso_back, front, rear, left, right, top (aliases back/north/south/east/west/plan), "
                         "dollhouse (every room from above, roof off), inside:<room> (eye level in the room); default "
                         "all outside views, plus dollhouse once there is furniture",
               "section_z": "adds a plan cut at that height, e.g. 4ft", "target": "frame these labels only"},
    "plan_room": {"name": "room name; also the label text and the wall names later (unique)",
                  "polygon": POINTS + "; corners in order around the room (either direction)",
                  "corner": "lower-left 'x,y' of a rectangular room (with width along +x, depth along +y)",
                  "label": "true (default) puts name, size (rectangles) and area as text at the room's centre",
                  "rules": "2D only, no height. Rooms may share edges but not overlap (refused, >2 mm); corners within "
                           "10 mm of a neighbour's corner/edge snap onto it so shared edges match exactly",
                  "example": "plan_room name=Kitchen corner=0,0 width=12ft depth=14ft  ->  label 12'-0\" x 14'-0\" / 168 sq ft"},
    "plan_dimension": {"start": "'x,y' one end of what is measured", "end": "'x,y' the other end",
                       "offset": "distance of the dimension line from the measured line, to the LEFT of start->end when "
                                 "positive (negative = right); default 600 mm / 2'",
                       "example": "plan_dimension start=0,0 end=24ft,0 offset=-3ft  (below a south wall)"},
    "plan_text": {"text": "the note; '\\n' or a JSON list for several lines", "at": "'x,y' where the text starts",
                  "example": "plan_text text=\"Deck\" at=26ft,4ft"},
    "plan_summary": {"returns": "rooms (name, size, area), total area, footprint (overall size of all rooms), parts "
                                "(1 = all rooms connected), overlaps, gaps (enclosed holes, rooms under 300 mm / 1' apart)"},
    "show": {"refs": "a label, comma list or JSON list; a group or level also shows everything in it",
             "example": "show refs='Floor plan'"},
    "hide": {"refs": "a label, comma list or JSON list; a group or level also hides everything in it",
             "example": "hide refs='Floor plan'  (after walls_from_plan)"},
    "walls_from_plan": {"height": "default: the level height, else 3 m / 8'",
                        "thickness": "interior walls, default 100 mm / 4\"; centred on the shared edge, one wall per "
                                     "shared run even when it borders several rooms",
                        "exterior_thickness": "outline walls, default 200 mm / 6\"; built OUTSIDE the outline: the drawn "
                                              "outline is their inside face",
                        "level": "level label; walls join it and sit at its elevation",
                        "rules": "fix overlaps first (plan_summary); building twice on the same level is refused",
                        "example": "walls_from_plan height=9ft thickness=4in exterior_thickness=6in level=Ground"},
    "look": {"view": "iso, iso_back, front, rear, left, right, top, bottom (aliases back/north/south/east/west/plan), "
                     "dollhouse, inside (with room=)",
             "section_z": "plan cut height; objects wholly below it are hidden"},
}


def for_tool(name):
    return DOCS.get(name, {})
