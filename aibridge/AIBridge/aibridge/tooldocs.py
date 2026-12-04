"""What each argument means, returned by `fcad help <tool>` so the AI doesn't learn it by trial and error."""

POINTS = "points as 'x,y; x,y; ...' (units ok: \"0,0; 30ft,0; 30ft,24ft\"); a JSON list of 'x,y' strings also works"
SEGMENT = ("wall segment index from 0, in the order the wall's points were given; walls_from_rect: 0 = along +x from "
           "the origin (south), 1 = east, 2 = north, 3 = west")
NAME = "label for the new object; refused if that label already exists (default: an automatic label)"
LEVEL = "level label (from level): the object joins that storey and sits at its elevation"
REFS = "a label or a JSON list of labels, e.g. refs='[\"Wall\",\"Door\"]' (a comma string counts as ONE label)"
COPY_REFS = ("a label, comma list ('Wall,Slab') or JSON list; walls bring their doors/windows; levels/groups are "
             "refused")
VIEW_REFS = ("labels (comma or JSON list) or group words: walls, doors, windows, openings, slabs, roofs, "
             "rooms/spaces, levels")

DOCS = {
    "render": {"style": "auto (default: studio look for models under 0.5 m, architecture otherwise), studio (close-up, key/fill/rim lights, neutral backdrop), architecture (sun and sky)",
               "location": "city or 'lat,lon'; with date and time sets the sun; default is the sun saved by sun_study",
               "date": "e.g. 2026-06-21, summer, winter, equinox",
               "time": "local time, e.g. 15:30 or 9am",
               "size": "WxH, or one number for the width (3:2 height)",
               "view": "current (exactly what the user sees), iso, front, rear, left, right, top, inside (with room=), "
                       "dollhouse (roof and ceilings off)",
               "quality": "draft (EEVEE, fast) or final (Cycles); anything else fails. final = Blender Cycles on the GPU "
                          "(5-20 s; the very first render compiles shaders, ~3 min)",
               "materials": "from colours and names: glass is see-through, metals shine, fabric/wood/stone/tile get "
                            "their roughness; LED/glow parts emit light",
               "result": "PNG path (Read it to check) and it opens for the user in Preview (show=0 to skip)",
               "example": "render view=inside room=Living",
               "room": "room for view=inside (default the largest room)",
               "size": "'WxH' pixels, default 1600x1000",
               "samples": "Cycles samples; default 24 for draft, 64 for final (more = less noise, slower)",
               "show": "1 (default) opens the PNG in Preview for the user; 0 only returns the path"},
    "python": {"code": "FreeCAD Python run in the open model; names ready: App, Gui, doc, Part, Draft, Arch, Vector",
               "stdin": "fcad python <<'EOF' ... EOF  (best for more than a line)",
               "result": "set result=... to return a value; print() output comes back; new objects are listed",
               "rules": "one call = one undoable step; an exception or a broken object undoes everything",
               "example": "fcad python code=\"b=doc.addObject('Part::Box','B'); b.Length=50\"",
               "file": "path of a .py file to run instead of code"},
    "schematic": {"name": "sheet group label; drawing the same name again replaces that schematic (the circuit is stored for schematic_edit, erc, pcb, elec_bom, netlist)",
                  "parts": "JSON list: ref, type (resistor, capacitor, capacitor_polar, inductor, diode, led, zener, "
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
                  "example": "schematic preset=flight_controller",
                  "title": "title shown on the sheet and its TechDraw page (default 'Schematic', or the preset's "
                           "title)",
                  "origin": "'x,y' (mm) added to every part's at, to move the whole schematic; default 0,0",
                  "name": "label of the schematic group (default the title); an existing group of that name gets "
                          "drawn into"},
    "drawing_set": {"sheets": "any of plan, elevations, section, electrical, plumbing, ceiling (default all); ceiling alone works on the 2D floor plan before walls exist",
                    "ceilings": "Living:beams,Entry:tray,... (or JSON) - flat|tray|beams|none per room: sets each room's ceiling style (the same styles finish builds in 3D)",
                    "ceiling_height": "slab underside for rooms without walls yet, e.g. 3.2m (default 2.7 m)",
                    "cut_height": "plan cut above the floor, default 1.2 m",
                    "result": "white sheets beside the model with title blocks: plan (cut walls, door swings, windows, "
                              "furniture, room tags, dimensions, north), elevations, section A-A, electrical "
                              "(lights, switches, sockets, circuits, legend), plumbing (fixtures, cold/hot, drains)",
                    "pages": "each sheet also goes on its own TechDraw page ('Floor plan page', ...): ISO A3/A2/A1 "
                             "paper, a standard scale (1:50, 1:100...) and a filled-in title block; returned in pages",
                    "example": "drawing_set sheets=plan,electrical",
                    "origin": "'x,y' where the first sheet goes (the model's lower-left lands there); default to the "
                              "right of the model; sheets run left to right"},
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
                  "example": "component kind=motor at=77.8,77.8,9",
                  "name": "label of the assembly (default from kind)",
                  "size": "kind=screw only: M2, M2.5, M3 (default), M4 or M5",
                  "length": "kind=screw only: shank length, default 8 mm",
                  "head": "kind=screw only: socket (default, ISO 4762), button (ISO 7380) or flat (countersunk ISO "
                          "10642)",
                  "internals": "kind=flight_controller only: 0 leaves out the MCU's die, lead frame and bond wires; "
                               "default 1"},
    "parts_sheet": {"kinds": "JSON list of component kinds to lay out without building them",
                    "refs": "or existing assemblies ('all')", "origin": "'x,y' where the sheet starts",
                    "example": "parts_sheet kinds='[\"motor\",\"flight_controller\"]'",
                    "gap": "space between the part outlines (units ok); default 12% of the largest part, at least 4 "
                           "mm"},
    "explode": {"refs": "assembly labels or 'all'", "factor": "1 = apart, 0 = back together",
                "axis": "auto, z (stacked), radial", "example": "explode refs=Motor factor=1.2"},
    "wall": {"points": POINTS, "thickness": "default 200 mm (6in when you work in feet)",
             "height": "default: the level height, else 3 m (8' in a feet-inch model)", "align": "left/center/right of the drawn line",
             "closed": "true joins the last point to the first", "example": "wall points=\"0,0; 20ft,0; 20ft,12ft\" height=9ft",
             "level": LEVEL + "; height defaults to the level height",
             "name": NAME},
    "walls_from_rect": {"totals": "the summary's total is the drawn line (rectangle perimeter); it also names the centreline (what state reports) and the outside size",
                        "origin": "corner the rectangle starts from (its lower-left)",
                        "align": "inside: walls inside the rectangle (outside size = width x depth); outside; center",
                        "segments": SEGMENT, "example": "walls_from_rect width=30ft depth=24ft height=8ft align=inside",
                        "width": "rectangle size along +x",
                        "depth": "rectangle size along +y",
                        "thickness": "default 200 mm (6\" in a feet-inch model)",
                        "height": "default: the level height, else 3 m (8' in a feet-inch model)",
                        "level": LEVEL,
                        "name": NAME},
    "door": {"wall": "wall label", "segment": SEGMENT,
             "offset": "distance from the segment's start to the opening's START edge (not its centre); at a corner the "
                       "opening must stay clear of the adjoining wall (a refusal gives the max offset)",
             "at": "'x,y' point: the opening CENTRE is placed there, on the nearest segment. Give at OR offset: "
                   "if both are given, offset wins and at only picks the segment",
             "width": "default 900 mm (3' in a feet-inch model)", "height": "default 2100 mm (6'8\")", "sill": "height of the bottom above the wall base",
             "example": "door wall=Wall at=15ft,0 width=3ft height=6ft8in",
             "preset": "Simple door (default), Glass door; any FreeCAD window preset works: Fixed, Open 1-pane, Open "
                       "2-pane, Sash 2-pane, Sliding 2-pane, Sliding 4-pane, Awning, Opening only",
             "name": NAME},
    "window": {"wall": "wall label", "segment": SEGMENT,
               "offset": "distance from the segment's start to the opening's START edge",
               "at": "'x,y' point for the opening CENTRE; give at OR offset (offset wins if both)",
               "sill": "default 900 mm above the wall base (3' in a feet-inch model); width 1200 mm / 3', height 1200 mm / 4'", "example": "window wall=Wall at=6ft,0 width=3ft height=4ft sill=3ft",
               "width": "default 1200 mm (3' in a feet-inch model)",
               "height": "default 1200 mm (4' in a feet-inch model)",
               "preset": "Open 2-pane (default), Open 1-pane, Fixed, Sash 2-pane, Sliding 2-pane, Sliding 4-pane, "
                         "Awning, Opening only, Simple door, Glass door",
               "name": NAME},
    "slab": {"ref": "wall/room/outline label: the slab covers its footprint", "outline": POINTS,
             "top": "true (default): the slab's TOP is at the level/elevation, so it hangs below the floor line",
             "elevation": "z of the top (or bottom when top=false); default the level, else 0",
             "example": "slab ref=Wall thickness=4in",
             "thickness": "default 200 mm (6\" in a feet-inch model)",
             "level": LEVEL + "; its top goes at the level elevation",
             "name": NAME},
    "roof": {"ref": "wall/outline label; with a wall the roof sits on the wall tops", "outline": POINTS,
             "style": "hip (slopes on every side), gable (two slopes; with ref=<wall> that wall rises to fill the "
                      "triangular ends), shed (one slope rising to high_side), flat (slab with overhang). Pick what "
                      "suits the design; a 4-sided outline is needed for gable/shed",
             "pitch": "angle ('30deg') or rise/run ('6/12')", "overhang": "eave overhang beyond the outline",
             "elevation": "eave height; default: wall top (ref=wall), else level top",
             "example": "roof ref='Exterior wall' style=gable pitch=6/12 overhang=1ft",
             "thickness": "roof slab thickness, default 200 mm (8\" in a feet-inch model)",
             "level": LEVEL + "; without ref/elevation the eave is at the level's top (elevation + height)",
             "name": NAME,
             "high_side": "style=shed only: north (default), south, east or west, the side the slope rises to"},
    "furniture": {"kind": "sofa, armchair, coffee_table, side_table, tv_unit, rug, floor_lamp, plant, dining_table "
                          "(chairs included, seats=4/6/8), chair, kitchen_counter (sink + cooktop, uppers=1 adds wall "
                          "cabinets), kitchen_island, upper_cabinets, fridge, stove, toilet, vanity (basin + mirror), "
                          "shower (glass), bathtub, washer, bed (size=single/double/queen/king, headboard at the back), "
                          "nightstand (with lamp), wardrobe, desk, bookshelf; Indian interiors: pooja_unit (mandir, pooja), "
                          "ceiling_fan (fan; hangs from the ceiling), ac_indoor (ac, split_ac; mounted at 2.2 m), "
                          "ac_outdoor (outdoor_unit), curtains (curtain), blinds (blind; sill at 0.9 m), indian_wc "
                          "(squat_toilet, indian_toilet), shoe_rack (shoe_cabinet), crockery_unit (crockery), "
                          "dressing_table (dresser), loft (mounted at 2.1 m), swing (jhula; hangs to the room height), "
                          "wall_panelling (panelling, paneling), kitchen_run (a full counter run)",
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
                  "example": "furniture kind=sofa room=Living against=south along=2.3m",
                  "facing": "the way the FRONT faces when placed with at=: north, south (default), east, west, +x, "
                            "-x, +y, -y or an angle (0deg = south, 90deg = east); against= sets it automatically",
                  "room": "plan/finish room name: needed for against=; with neither at nor against the piece goes to "
                          "the room's centre; also sets the floor height",
                  "against": "north, south, east or west: back on that wall of room= (rugs keep 300 mm off it); "
                             "overrides facing",
                  "along": "with against: distance of the centre from the room's west end (north/south walls) or "
                           "south end (east/west walls); default the wall's middle",
                  "width": "left-right size as you face the front; default per kind (sofa 2100 mm, bed by size, ...)",
                  "depth": "front-to-back size; default per kind",
                  "height": "default per kind",
                  "size": "kind=bed only: single (990 wide), double (1370), queen (1520, default), king (1930)",
                  "seats": "sofa: seat cushions (default 3 if 1.9 m+ wide, else 2); dining_table: chairs (default 6 "
                           "if 1.7 m+ long, else 4; 6+ puts one at each end)",
                  "sink": "kitchen_counter/kitchen_island: 1 = sink + tap (default 1 on a counter, 0 on an island)",
                  "stove": "kitchen_counter/kitchen_island: 1 = cooktop + oven (default 1 on a counter 1.8 m+ wide, "
                           "else 0)",
                  "uppers": "kitchen_counter/kitchen_island: 1 adds wall cabinets above (default 0)",
                  "color": "main colour (fabric, cabinet or rug) as a name, '#rrggbb' or 'r,g,b'; default from the "
                           "palette",
                  "accent": "colour of cushions, pillows, chair seats, books",
                  "elevation": "z of the piece's bottom; default the room floor (+15 mm on a finished floor), "
                               "upper_cabinets +1450 mm",
                  "name": NAME},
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
               "example": "finish room=Living floor=walnut accent=sage accent_side=north ceiling=tray",
               "accent": "colour of one feature wall: a colour name, '#rrggbb' or 'r,g,b'; needs accent_side",
               "accent_side": "north, south, east or west: which of the room's walls gets the accent colour",
               "ceiling_color": "colour of the ceiling (name, '#rrggbb' or 'r,g,b'); default the palette's ceiling "
                                "colour"},
    "paint": {"refs": "labels", "color": "name, '#rrggbb' or 'r,g,b'", "example": "paint refs=Door color=navy"},
    "room": {"ref": "closed wall or outline", "polygon": POINTS, "height": "default the level height",
             "name": "room label, must be new",
             "level": LEVEL + "; height defaults to the level height, else 2500 mm",
             "example": "room name=Living ref='Exterior wall'"},
    "stairs": {"start": "'x,y' where the bottom riser stands (centre of the stair width)",
               "direction": "+x, -y, 45deg or 'dx,dy': the way you walk UP",
               "steps": "number of RISERS (default height / 180 mm); the top riser lands on the upper floor, so the "
                        "run = (steps - 1) x tread",
               "height": "total rise, default the level height", "tread": "going per step, default 280 mm",
               "rules": "risers outside 100-200 mm (4-8\") or treads outside 230-350 mm warn; risers over 250 mm are refused",
               "example": "to end at a deck edge x=30ft going -x with steps=3 tread=11in: run 22in, so start=31ft 10in,12ft",
               "width": "stair width, default 1 m, centred on start",
               "level": LEVEL + "; height defaults to the level height",
               "name": NAME},
    "move": {"refs": "JSON list of labels, e.g. refs='[\"Wall\"]'", "by": "'dx,dy[,dz]' with units"},
    "reshape": {"points": POINTS + "; doors/windows keep their segment and offset",
                "ref": "wall label (or a Draft line/wire); a closed wall needs 3+ points",
                "example": "reshape ref=Wall points=\"0,0; 30ft,0; 30ft,20ft\""},
    "set_prop": {"value": "with units for lengths/angles; lists take one value for every element (Overhang=0.6m)",
                 "ref": "object label or internal name",
                 "prop": "FreeCAD property name, case-sensitive (Height, Width, Placement, Length...); get_prop "
                         "ref=X lists them",
                 "example": "set_prop ref=Wall prop=Height value=9ft"},
    "line": {"start": "'x,y[,z]'", "end": "'x,y[,z]'",
             "name": NAME,
             "example": "line start=0,0 end=3m,0 name=Edge"},
    "polyline": {"points": POINTS, "closed": "true closes it and makes a face (reports area)",
                 "name": NAME,
                 "example": "polyline points=\"0,0; 4m,0; 4m,3m\" closed=true name=Patio"},
    "arc": {"start_angle": "0deg = +x, counter-clockwise", "end_angle": "counter-clockwise from start",
            "center": "'x,y[,z]' centre of the circle the arc lies on",
            "radius": "with units, above 0",
            "name": NAME,
            "example": "arc center=0,0 radius=2m start_angle=0deg end_angle=180deg name=Arch"},
    "curve": {"points": POINTS, "kind": "bspline: passes THROUGH the points; bezier: points are CONTROL points (the curve "
                                        "starts and ends on the first/last only)", "closed": "true makes a loop",
              "example": "curve kind=bezier points=\"15ft,-4ft; 15ft,-12ft; 20ft,-16ft; 28ft,-16ft\" name=GardenPath",
              "name": NAME},
    "extrude": {"ref": "closed profile (polyline closed=true, rect, circle) for a solid", "height": "along the profile normal",
                "by": "'dx,dy,dz' direction instead of height", "solid": "false makes a surface from an open profile",
                "example": "circle center=28ft,-15ft radius=3in name=PostProfile, then extrude ref=PostProfile height=8ft name=Post",
                "name": NAME},
    "revolve": {"axis_point": "'x,y,z' on the axis", "axis_dir": "x, y, z, -x... or 'dx,dy,dz'", "angle": "default 360deg",
                "ref": "2D profile label (rect, circle, closed polyline/curve; open profiles need solid=false); it "
                       "is hidden after",
                "solid": "true (default) makes a solid; false makes a surface",
                "name": NAME,
                "example": "revolve ref=VaseProfile axis_point=0,0,0 axis_dir=y angle=360deg name=Vase"},
    "boolean": {"op": "cut / fuse / common", "base": "solid label", "tools": "label or JSON list of solids",
                "name": NAME,
                "example": "boolean op=cut base=Plate tools='Hole1,Hole2' name=Bracket"},
    "band": {"ref": "curve/line/polyline label", "width": "total width, centred on the curve",
             "thickness": "optional: makes a slab of this thickness (else a flat strip)",
             "example": "band ref=GardenPath width=3ft thickness=2in name=PavedPath",
             "name": NAME},
    "box": {"corner": "lower-left-bottom 'x,y[,z]'", "example": "box corner=0,0 length=4ft width=2ft height=3ft",
            "length": "size along +x, with units, above 0",
            "width": "size along +y, above 0",
            "height": "size along +z, above 0",
            "name": NAME},
    "cylinder": {"center": "centre of the base 'x,y[,z]'", "radius": "or diameter (one of them)",
                 "example": "cylinder center=28ft,-15ft diameter=6in height=8ft name=Post",
                 "height": "along +z from the base, above 0",
                 "diameter": "instead of radius (give exactly one)",
                 "name": NAME},
    "fillet": {"edges": "'all' or edge numbers '1,3,5'", "radius": "too big a radius is refused with a hint",
               "ref": "label of a solid (box, cylinder, extrusion, boolean result...)",
               "name": NAME,
               "example": "fillet ref=Box radius=5mm edges=1,3"},
    "step_edit": {"n": "step number from replay_list", "args": "JSON object of the arguments to change, e.g. args='{\"height\":\"9ft\"}'",
                  "dry_run": "1 lists later steps that name what step n made; nothing changes"},
    "step_delete": {"n": "step number", "dry_run": "1 lists the later steps that would fail"},
    "verify": {"views": "any of iso, iso_back, front, rear, left, right, top (aliases back/north/south/east/west/plan), "
                         "dollhouse (every room from above, roof off), inside:<room> (eye level in the room); default "
                         "all outside views, plus dollhouse once there is furniture",
               "section_z": "adds a plan cut at that height, e.g. 4ft", "target": "frame these labels only",
               "checks": "which model checks run, as in analyze: all (default) or geometry, openings, rooms, "
                         "roof_slab, units, stairs",
               "example": "verify views=iso,dollhouse section_z=4ft"},
    "plan_room": {"name": "room name; also the label text and the wall names later (unique)",
                  "polygon": POINTS + "; corners in order around the room (either direction)",
                  "corner": "lower-left 'x,y' of a rectangular room (with width along +x, depth along +y)",
                  "label": "true (default) puts name, size (rectangles) and area as text at the room's centre",
                  "rules": "2D only, no height. Rooms may share edges but not overlap (refused, >2 mm); corners within "
                           "10 mm of a neighbour's corner/edge snap onto it so shared edges match exactly",
                  "example": "plan_room name=Kitchen corner=0,0 width=12ft depth=14ft  ->  label 12'-0\" x 14'-0\" / 168 sq ft",
                  "width": "with corner: size along +x",
                  "depth": "with corner: size along +y",
                  "level": "storey label; the room is drawn at its elevation, upper floors stack over the ground floor; overlaps are checked per level"},
    "plan_dimension": {"start": "'x,y' one end of what is measured", "end": "'x,y' the other end",
                       "offset": "distance of the dimension line from the measured line, to the LEFT of start->end when "
                                 "positive (negative = right); default 600 mm / 2'",
                       "example": "plan_dimension start=0,0 end=24ft,0 offset=-3ft  (below a south wall)",
                       "size": "text height (arrows are a third of it); default scaled to the plan (150-300 mm for a "
                               "house)"},
    "plan_text": {"text": "the note; '\\n' or a JSON list for several lines", "at": "'x,y' anchor point; the text is centred on it",
                  "example": "plan_text text=\"Deck\" at=26ft,4ft",
                  "name": NAME,
                  "size": "text height; default scaled to the plan (150-300 mm for a house)"},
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
                        "level": "rooms drawn with level= get walls on each level automatically; giving level builds only that level's rooms (or un-levelled rooms on it)",
                        "rules": "fix overlaps first (plan_summary); building twice on the same level is refused",
                        "example": "walls_from_plan height=9ft thickness=4in exterior_thickness=6in level=Ground"},
    "look": {"view": "iso, iso_back, front, rear, left, right, top, bottom (aliases back/north/south/east/west/plan), "
                     "dollhouse, inside (with room=)",
             "section_z": "plan cut height; objects wholly below it are hidden",
             "target": VIEW_REFS + "; the camera frames them",
             "hide": VIEW_REFS + "; hidden for this picture only",
             "size": "'WxH' pixels (default 800x500); one number is the width at 3:2",
             "style": "as_is (default), wireframe, hidden (flat lines), shaded; outside views only",
             "return_path": "1 (default) returns the PNG path; 0 returns it as base64 png_b64 (outside views only)",
             "path": "where to save the PNG (default a new file in the temp folder aibridge_looks/)",
             "room": "room for view=inside (default the largest room)",
             "isolate": "1 hides everything except target (a part is shown with the rest of its assembly)",
             "example": "look view=iso target=roofs hide=Site size=1200x800"},
    "analyze": {"checks": "all (default) or a comma list of geometry, openings, rooms, roof_slab (roof/slab work "
                          "too), units, stairs; no spaces after the commas",
                "ref": "label: keep only the findings that mention this object",
                "min_room_m2": "rooms smaller than this many m2 get a 'room is small' warning; default 6",
                "example": "analyze checks=openings,rooms min_room_m2=4"},
    "array": {"refs": COPY_REFS,
              "rows": "number of rows along +y (default 1); rows x cols makes 2 to 100 cells, the original is row "
                      "0/col 0",
              "cols": "number of columns along +x (default 1)",
              "dx": "spacing between columns along +x (units ok; needed when cols > 1; negative goes -x)",
              "dy": "spacing between rows along +y (needed when rows > 1; negative goes -y)",
              "example": "array refs=Post rows=1 cols=5 dx=6ft"},
    "blender_live": {"style": "auto (default: studio look for models under 0.5 m, architecture otherwise), studio (close-up, key/fill/rim lights, neutral backdrop), architecture (sun and sky)",
                     "location": "city or 'lat,lon'; with date and time sets the sun; default is the sun saved by sun_study",
                     "date": "e.g. 2026-06-21, summer, winter, equinox",
                     "time": "local time, e.g. 15:30 or 9am",
                     "view": "starting camera only, validated: current (default), iso, front, rear, left, right, top, "
                             "inside (with room=), dollhouse; anything else fails; GUI only",
                     "room": "room for view=inside (default: the largest room)",
                     "close": "1 closes the live Blender window",
                     "example": "blender_live view=inside room=Living"},
    "block_diagram": {"nodes": "JSON list of block names, or objects {\"name\": ..., \"at\": \"x,y\"} to place a "
                               "block's lower-left; unplaced blocks go in a grid (about sqrt(n) per row, rows going "
                               "down from origin)",
                      "links": "JSON list of [from, to] or [from, to, label] using block names; drawn as arrows box "
                               "edge to box edge",
                      "origin": "'x,y' (mm) of the first block in the grid; default 0,0",
                      "size": "block width (default 60 mm); height is 0.45 x width and the text scales with it",
                      "name": "label of the diagram group (default 'Wiring diagram'); an existing group of that name "
                              "gets the new blocks added to it",
                      "example": "block_diagram nodes='[\"Battery 4S\",\"ESC\",\"Motor\"]' links='[[\"Battery "
                                 "4S\",\"ESC\",\"XT60\"],[\"ESC\",\"Motor\"]]'"},
    "circle": {"center": "'x,y[,z]' centre",
               "radius": "with units, above 0",
               "name": NAME,
               "example": "circle center=28ft,-15ft radius=3in name=PostProfile"},
    "copy": {"refs": COPY_REFS,
             "offset": "'dx,dy[,dz]' shift of the copy; give offset OR to",
             "to": "'x,y[,z]': the lower-left corner of the selection's bounding box lands there (z only moves when "
                   "given)",
             "example": "copy refs=Wall offset=40ft,0"},
    "delete": {"refs": REFS + "; also 'A,B'. Doors/windows go with their wall, a furniture piece with its parts, a "
                              "wall with its baseline, a group/sheet with everything inside it and its TechDraw page",
               "example": "delete refs='[\"Window001\"]'"},
    "focus": {"target": VIEW_REFS + "; a group (sheet) frames everything in it",
              "view": "top (default, orthographic), front, rear, left, right, bottom, iso; anything else fails; GUI only",
              "zoom": "extra factor after framing: 2 = twice as close; above 0",
              "example": "focus target='Floor plan' view=top zoom=1.5"},
    "get_prop": {"ref": "object label or internal name",
                 "prop": "FreeCAD property name, case-sensitive (Height, Width, Placement, Length...); omit for "
                         "every simple property",
                 "example": "get_prop ref=Wall prop=Height"},
    "how_to": {"query": "what you want to do in plain words, e.g. 'pad a sketch' or 'TechDraw dimension'",
               "k": "number of cards to return, 1-6 (default 3)",
               "example": "how_to query=\"fillet edges of a PartDesign body\" k=4"},
    "level": {"name": "level label, must be new (e.g. Ground, First floor)",
              "elevation": "z of the level's floor; default 0m",
              "height": "storey height, default 3m; walls, rooms and stairs on this level default to it, roofs sit "
                        "on top",
              "example": "level name=First elevation=10ft height=9ft"},
    "new_doc": {"name": "document name (default Untitled)",
                "example": "new_doc name=Cabin"},
    "open_doc": {"path": "path to a .FCStd file (~ ok)",
                 "example": "open_doc path=~/models/cabin.FCStd"},
    "present": {"view": "dollhouse (default: roof and ceilings off), exterior (roof on, iso), inside (standing in "
                        "room=); changes the user's own view, GUI only",
                "room": "room for view=inside (default the largest room)",
                "example": "present view=inside room=Kitchen"},
    "rect": {"corner": "lower-left 'x,y[,z]'",
             "width": "size along +x, above 0",
             "height": "size along +y, above 0",
             "name": NAME,
             "example": "rect corner=0,0 width=4ft height=2ft name=Plate"},
    "replay_apply": {"skip": "drop this many of the first waiting steps instead of re-running them (default 0)",
                     "count": "re-run only the next N waiting steps and leave the rest waiting (default 0 = all)",
                     "example": "replay_apply skip=1"},
    "replay_goto": {"n": "step number from replay_list; 0 = before the first step",
                    "rebuild": "1 rebuilds the model from the recorded steps when undo history is gone (file "
                               "reopened); later steps then wait for replay_apply",
                    "example": "replay_goto n=5"},
    "replay_list": {"last": "how many of the latest steps to list (default 20, at least 1)",
                    "example": "replay_list last=50"},
    "save_doc": {"path": "where to save; .FCStd is added if missing and folders are created; omit to save an "
                         "already-saved document in place",
                 "example": "save_doc path=~/models/cabin.FCStd"},
    "select": {"refs": REFS + "; also 'A,B'; [] clears the selection; GUI only",
               "example": "select refs='[\"Wall\",\"Door\"]'"},
    "sphere": {"center": "'x,y,z' centre",
               "radius": "with units, above 0",
               "name": NAME,
               "example": "sphere center=0,0,1m radius=300mm name=Ball"},
    "stage": {"name": "brief, plan, design, model or review",
              "note": "short note shown with the stage (up to 200 characters)",
              "waiting": "1 when you stop for the user's approval; default 0",
              "example": "stage name=plan note=\"3-bed floor plan ready\" waiting=1"},
    "state": {"detail": "summary (default: counts, tree with sizes, GUI info) or full (every BIM object's properties)",
              "ref": "label: every property, placement, bounding box and hosts of that one object",
              "example": "state ref=Wall"},
}


def for_tool(name):
    """Argument meanings: here, or in a DOCS dict in the tool's own module (new tool modules keep theirs local)."""
    if name in DOCS:
        return DOCS[name]
    import sys
    from . import registry
    t = registry.TOOLS.get(name)
    mod = sys.modules.get(t.get("module")) if t else None
    return (getattr(mod, "DOCS", None) or {}).get(name, {})
