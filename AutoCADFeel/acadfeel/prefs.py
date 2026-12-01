"""Apply / restore the AutoCAD-feel preference preset."""
import json
import FreeCAD

BASE = "User parameter:BaseApp/Preferences/"
OWN = BASE + "Mod/AutoCADFeel"
# group, name, type, value
PRESET = [
    ("View", "NavigationStyle", "String", "Gui::RevitNavigationStyle"),
    ("View", "ZoomAtCursor", "Bool", True),
    ("View", "InvertZoom", "Bool", True),
    ("View", "NewDocumentCameraOrientation", "String", "Top"),
    ("View", "PickRadius", "Float", 8.0),
    ("Mod/Draft", "snapModes", "String", "SNAPMODES"),
    ("Mod/Draft", "snapRange", "Int", 12),
    ("Mod/Draft", "maxSnapEdges", "Int", 0),
]
# indices follow Snapper.snaps: Lock, Near, Extension, Parallel, Grid, Endpoint, Midpoint,
# Perpendicular, Angle, Center, Ortho, Intersection, Special, Dimensions, WorkingPlane
SNAP_ON = (0, 5, 6, 9, 11)
SNAP_LEN = 15


def snap_string():
    return "".join("1" if i in SNAP_ON else "0" for i in range(SNAP_LEN))


def _get(group, name, kind):
    g = FreeCAD.ParamGet(BASE + group)
    present = any(c[1] == name for c in g.GetContents() or [])
    if not present:
        return None
    return getattr(g, "Get" + kind)(name)


def _set(group, name, kind, value):
    getattr(FreeCAD.ParamGet(BASE + group), "Set" + kind)(name, value)


def apply():
    own = FreeCAD.ParamGet(OWN)
    if not own.GetString("Saved"):
        saved = [[g, n, k, _get(g, n, k)] for g, n, k, _ in PRESET]
        own.SetString("Saved", json.dumps(saved))
    for g, n, k, v in PRESET:
        _set(g, n, k, snap_string() if v == "SNAPMODES" else v)
    own.SetBool("Active", True)
    _refresh_snapper()


def restore():
    own = FreeCAD.ParamGet(OWN)
    raw = own.GetString("Saved")
    if not raw:
        return False
    for g, n, k, v in json.loads(raw):
        if v is None:
            _remove(g, n, k)
        else:
            _set(g, n, k, v)
    own.RemString("Saved")
    own.SetBool("Active", False)
    _refresh_snapper()
    return True


def _remove(group, name, kind):
    getattr(FreeCAD.ParamGet(BASE + group), "Rem" + kind)(name)


def _refresh_snapper():
    try:
        import FreeCADGui as Gui
        if hasattr(Gui, "Snapper"):
            Gui.Snapper.init_active_snaps()
    except Exception:
        pass


def is_active():
    return FreeCAD.ParamGet(OWN).GetBool("Active", False)
