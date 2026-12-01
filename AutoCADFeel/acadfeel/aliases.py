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


def build():
    out = {}
    for names, kind, target, label in TABLE:
        for n in names:
            out[n] = (kind, target, label)
    return out


ALIASES = build()


def command_targets():
    return sorted({t for _, k, t, _ in TABLE if k in ("cmd", "copy")} | set(ZOOM_OPTIONS.values()))
