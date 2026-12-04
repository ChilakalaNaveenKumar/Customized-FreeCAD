"""AutoCAD alias table. Kinds: cmd (run a command), copy (Draft_Move in copy mode), fn (python action)."""

# (aliases, kind, target, AutoCAD name)
TABLE = [
    (("L", "LINE"), "cmd", "Draft_Line", "Line"),
    (("PL", "PLINE"), "cmd", "Draft_Wire", "Polyline"),
    (("C", "CIRCLE"), "cmd", "Draft_Circle", "Circle"),
    (("A", "ARC"), "cmd", "Draft_Arc", "Arc"),
    (("REC", "RECTANG", "RECTANGLE"), "cmd", "Draft_Rectangle", "Rectangle"),
    (("POL", "POLYGON"), "cmd", "Draft_Polygon", "Polygon"),
    (("EL", "ELLIPSE"), "cmd", "Draft_Ellipse", "Ellipse"),
    (("SPL", "SPLINE"), "cmd", "Draft_BSpline", "Spline"),
    (("PO", "POINT"), "cmd", "Draft_Point", "Point"),
    (("M", "MOVE"), "cmd", "Draft_Move", "Move"),
    (("CO", "CP", "COPY"), "copy", "Draft_Move", "Copy"),
    (("RO", "ROTATE"), "cmd", "Draft_Rotate", "Rotate"),
    (("SC", "SCALE"), "cmd", "Draft_Scale", "Scale"),
    (("O", "OFFSET"), "cmd", "Draft_Offset", "Offset"),
    (("TR", "TRIM", "EX", "EXTEND"), "cmd", "Draft_Trimex", "Trim / Extend"),
    (("MI", "MIRROR"), "cmd", "Draft_Mirror", "Mirror"),
    (("AR", "ARRAY", "ARRAYRECT"), "cmd", "Draft_OrthoArray", "Rectangular array"),
    (("ARRAYPOLAR", "ARP"), "cmd", "Draft_PolarArray", "Polar array"),
    (("F", "FILLET"), "cmd", "Draft_Fillet", "Fillet"),
    (("S", "STRETCH"), "cmd", "Draft_Stretch", "Stretch"),
    (("BR", "BREAK"), "cmd", "Draft_Split", "Break"),
    (("J", "JOIN"), "cmd", "Draft_Join", "Join"),
    (("X", "EXPLODE"), "cmd", "Draft_Downgrade", "Explode"),
    (("CL", "CLONE"), "cmd", "Draft_Clone", "Clone"),
    (("DI", "DIST", "MEA", "MEASUREGEOM"), "cmd", "Std_Measure", "Measure distance"),
    (("DIM", "DLI", "DIMLINEAR"), "cmd", "Draft_Dimension", "Dimension"),
    (("T", "MT", "TEXT", "MTEXT"), "cmd", "Draft_Text", "Text"),
    (("H", "BH", "HATCH"), "cmd", "Draft_Hatch", "Hatch"),
    (("LA", "LAYER"), "cmd", "Draft_Layer", "Layer"),
    (("UCS", "PLAN"), "cmd", "Draft_SelectPlane", "Working plane"),
    (("E", "ERASE", "DEL", "DELETE"), "cmd", "Std_Delete", "Erase"),
    (("U", "UNDO"), "cmd", "Std_Undo", "Undo"),
    (("REDO",), "cmd", "Std_Redo", "Redo"),
    (("ORTHO",), "cmd", "Draft_Snap_Ortho", "Ortho mode"),
    (("OSNAP", "OS"), "cmd", "Draft_Snap_Lock", "Object snap on/off"),
    (("SNAP",), "cmd", "Draft_Snap_Grid", "Grid snap"),
    (("GRID", "GR"), "cmd", "Draft_ToggleGrid", "Grid display"),
    (("RE", "REGEN"), "cmd", "Std_Refresh", "Regen"),
    (("NEW", "N"), "cmd", "Std_New", "New"),
    (("OPEN",), "cmd", "Std_Open", "Open"),
    (("SAVE", "QSAVE"), "cmd", "Std_Save", "Save"),
    (("SAVEAS",), "cmd", "Std_SaveAs", "Save as"),
    (("PRINT", "PLOT"), "cmd", "Std_Print", "Plot"),
    (("PR", "PROPERTIES", "MO"), "cmd", "Std_Properties", "Properties"),
    (("ALL",), "cmd", "Std_SelectAll", "Select all"),
    (("TOP",), "cmd", "Std_ViewTop", "Top view"),
    (("FRONT",), "cmd", "Std_ViewFront", "Front view"),
    (("ISO", "SWISO"), "cmd", "Std_ViewIsometric", "Isometric view"),
    (("Z", "ZOOM"), "fn", "zoom", "Zoom (then E, A, W, S)"),
    (("ZE", "ZA"), "cmd", "Std_ViewFitAll", "Zoom extents"),
    (("ZW",), "cmd", "Std_ViewBoxZoom", "Zoom window"),
    (("ZS",), "cmd", "Std_ViewFitSelection", "Zoom selection"),
    (("P", "PAN"), "fn", "pan", "Pan (hand tool, drag with left button)"),
    (("HELP", "?"), "fn", "help", "List aliases"),
    (("FIND", "SEARCH"), "fn", "search", "Command search popup"),
    # BIM
    (("WA", "WALL"), "cmd", "Arch_Wall", "Wall"),
    (("WN", "WINDOW"), "cmd", "Arch_Window", "Window"),
    (("DR",), "cmd", "BIM_Door", "Door"),
    (("DO", "DOOR"), "cmd", "ACADFeel_PlaceDoor", "Door (precise)"),
    (("WI", "WIN"), "cmd", "ACADFeel_PlaceWindow", "Window (precise)"),
    (("SB", "SLAB"), "cmd", "BIM_Slab", "Slab"),
    (("BM", "BEAM"), "cmd", "BIM_Beam", "Beam"),
    (("COL", "COLUMN"), "cmd", "BIM_Column", "Column"),
    (("ST", "STAIRS"), "cmd", "ACADFeel_Stairs", "Stairs"),
    (("RF", "ROOF"), "cmd", "Arch_Roof", "Roof"),
    (("SE", "SECTION"), "cmd", "ACADFeel_Section", "Section plane"),
    (("LV", "LEVEL"), "cmd", "Arch_Level", "Level"),
    # CAM
    (("JOB",), "cmd", "CAM_Job", "CAM job"),
    (("PROF", "PROFILE"), "cmd", "CAM_Profile", "CAM profile"),
    (("POCKET",), "cmd", "CAM_Pocket_Shape", "CAM pocket"),
    (("DRILL",), "cmd", "CAM_Drilling", "CAM drilling"),
    (("ADAPTIVE",), "cmd", "CAM_Adaptive", "CAM adaptive"),
    (("FACE",), "cmd", "CAM_MillFace", "CAM face"),
    (("SIM",), "cmd", "CAM_Simulator", "CAM simulator"),
    (("POST",), "cmd", "CAM_Post", "CAM post-process"),
    # PartDesign
    (("PAD",), "cmd", "PartDesign_Pad", "Pad"),
    (("POC",), "cmd", "PartDesign_Pocket", "Pocket"),
    (("FIL",), "cmd", "PartDesign_Fillet", "PartDesign fillet"),
    (("CHA", "CHAMFER"), "cmd", "PartDesign_Chamfer", "Chamfer"),
    (("BODY",), "cmd", "PartDesign_Body", "Body"),
    (("SK", "SKETCH"), "cmd", "Sketcher_NewSketch", "Sketch"),
    # drafting modes and add-on commands
    (("POLAR",), "cmd", "Draft_Snap_Angle", "Polar tracking"),
    (("SP",), "cmd", "ACADFeel_SelectPrevious", "Select previous"),
    (("CY", "CYCLE"), "cmd", "ACADFeel_Cycle", "Cycle selection"),
    (("ORBIT", "3DO"), "cmd", "ACADFeel_Orbit", "Orbit"),
]

ZOOM_OPTIONS = {
    "E": "Std_ViewFitAll",
    "A": "Std_ViewFitAll",
    "W": "Std_ViewBoxZoom",
    "S": "Std_ViewFitSelection",
    "O": "Std_ViewFitSelection",
    "I": "Std_ViewZoomIn",
    "OUT": "Std_ViewZoomOut",
}


import os

PGP = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "aliases.pgp")
CORE = ("Draft_", "Std_")
missing_log = []


def build():
    out = {}
    for names, kind, target, label in TABLE:
        for n in names:
            out[n] = (kind, target, label)
    return out


def parse_pgp(text):
    """Lines `ALIAS, *Target [+copy]  ; label`; `*@zoom` is a built-in function. Last definition wins."""
    out = {}
    for raw in text.splitlines():
        body, _, comment = raw.partition(";")
        if "," not in body:
            continue
        alias, _, target = body.partition(",")
        alias, target = alias.strip().upper(), target.strip().lstrip("*").strip()
        if not alias or not target:
            continue
        kind = "cmd"
        if target.startswith("@"):
            kind, target = "fn", target[1:]
        elif target.endswith("+copy"):
            kind, target = "copy", target[:-5].strip()
        out[alias] = (kind, target, comment.strip() or target)
    return out


def load(path=None):
    table = build()
    try:
        with open(path or PGP, encoding="utf-8") as f:
            table.update(parse_pgp(f.read()))
    except OSError:
        pass
    return table


def reload():
    ALIASES.clear()
    ALIASES.update(load())
    return ALIASES


def export_pgp():
    """Text of the built-in table in alias-file format."""
    lines = [";  ALIAS, *Command_Name  [+copy]  ; label   (*@name = built-in function). Last definition wins."]
    for names, kind, target, label in TABLE:
        t = "@" + target if kind == "fn" else target + (" +copy" if kind == "copy" else "")
        for n in names:
            lines.append("%s, *%s  ; %s" % (n, t, label))
    return "\n".join(lines) + "\n"


def check_targets(have):
    """Log alias targets that are not registered commands; `have` is a set of command names."""
    del missing_log[:]
    for k, (kind, t, _l) in sorted(ALIASES.items()):
        if kind in ("cmd", "copy") and t not in have:
            missing_log.append((k, t))
    return list(missing_log)


ALIASES = load()


def command_targets():
    return sorted({t for _, k, t, _ in TABLE if k in ("cmd", "copy") and t.startswith(CORE)} | set(ZOOM_OPTIONS.values()))


def extra_targets():
    return sorted({t for _, k, t, _ in TABLE if k in ("cmd", "copy") and not t.startswith(CORE)})
