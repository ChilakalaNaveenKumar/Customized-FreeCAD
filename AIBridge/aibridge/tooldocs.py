"""What each argument means, returned by `fcad help <tool>` so the AI doesn't learn it by trial and error."""

POINTS = "points as 'x,y; x,y; ...' (units ok: \"0,0; 30ft,0; 30ft,24ft\"); a JSON list of 'x,y' strings also works"
SEGMENT = ("wall segment index from 0, in the order the wall's points were given; walls_from_rect: 0 = along +x from "
           "the origin (south), 1 = east, 2 = north, 3 = west")

DOCS = {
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
             "pitch": "angle ('30deg') or rise/run ('6/12')", "overhang": "eave overhang beyond the outline",
             "elevation": "eave height; default: wall top (ref=wall), else level top", "example": "roof ref=Wall pitch=6/12 overhang=1ft"},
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
    "verify": {"views": "any of iso, iso_back, front, rear, left, right, top (aliases back/north/south/east/west/plan); default all",
               "section_z": "adds a plan cut at that height, e.g. 4ft", "target": "frame these labels only"},
    "look": {"view": "iso, iso_back, front, rear, left, right, top, bottom (aliases back/north/south/east/west/plan)",
             "section_z": "plan cut height; objects wholly below it are hidden"},
}


def for_tool(name):
    return DOCS.get(name, {})
