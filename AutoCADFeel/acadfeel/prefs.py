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
    ("Mod/Draft", "MakeFaceMode", "Bool", False),  # AutoCAD polylines are outlines, not filled faces
    # dark 3D view: black dimension text was invisible; 1:50 annotation scale makes 3.5 mm text readable on buildings
    ("Mod/Draft", "DefaultTextColor", "Unsigned", 0xE6E6E6FF),
    ("Mod/Draft", "DefaultAnnoLineColor", "Unsigned", 0xE6E6E6FF),
    ("Mod/Draft", "DefaultAnnoScaleMultiplier", "Float", 50.0),
    # floating notification popups can deadlock FreeCAD on macOS; messages still reach the Report view / status area
    ("NotificationArea", "NonIntrusiveNotificationsEnabled", "Bool", False),
    # 6 = Metric small parts (mm): lengths stay mm at any size; Standard switched TechDraw dims >10 m to m (#29259)
    ("Units", "UserSchema", "Int", 6),
]
# Tasks as right overlay in Auto-task mode (OverlayRight: Width, TaskShow), combo view, task watchers off, colours
EXTRA = [
    ("@MainWindow/DockWindows/OverlayRight", "Width", "Int", 380),
    ("@MainWindow/DockWindows/OverlayRight", "TaskShow", "Bool", True),
    ("DockWindows/ComboView", "Enabled", "Bool", True),
    ("DockWindows/TreeView", "Enabled", "Bool", False),
    ("DockWindows/PropertyView", "Enabled", "Bool", False),
    ("DockWindows/TaskWatcher", "Enabled", "Bool", False),
    ("View", "DefaultShapeLineColor", "Unsigned", 3772834047),
]
# indices follow Snapper.snaps: Lock, Near, Extension, Parallel, Grid, Endpoint, Midpoint,
# Perpendicular, Angle, Center, Ortho, Intersection, Special, Dimensions, WorkingPlane
SNAP_ON = (0, 5, 6, 9, 11)
SNAP_LEN = 15


def snap_string():
    return "".join("1" if i in SNAP_ON else "0" for i in range(SNAP_LEN))


def _path(group):
    return "User parameter:BaseApp/" + group[1:] if group.startswith("@") else BASE + group


def _get(group, name, kind):
    g = FreeCAD.ParamGet(_path(group))
    present = any(c[1] == name for c in g.GetContents() or [])
    if not present:
        return None
    return getattr(g, "Get" + kind)(name)


def _set(group, name, kind, value):
    getattr(FreeCAD.ParamGet(_path(group)), "Set" + kind)(name, value)


def apply():
    own = FreeCAD.ParamGet(OWN)
    raw = own.GetString("Saved")
    saved = json.loads(raw) if raw else []
    have = {(g, n) for g, n, _k, _v in saved}
    saved += [[g, n, k, _get(g, n, k)] for g, n, k, _ in PRESET + EXTRA if (g, n) not in have]
    own.SetString("Saved", json.dumps(saved))
    for g, n, k, v in PRESET + EXTRA:
        _set(g, n, k, snap_string() if v == "SNAPMODES" else v)
    own.SetBool("Active", True)
    _refresh_snapper()
    suppress_watchers()


def top_up():
    """Preset entries added in a newer version reach profiles where the preset is already applied."""
    own = FreeCAD.ParamGet(OWN)
    if not own.GetBool("Active", False):
        return 0
    saved = json.loads(own.GetString("Saved") or "[]")
    have = {(g, n) for g, n, _k, _v in saved}
    new = [(g, n, k, v) for g, n, k, v in PRESET + EXTRA if (g, n) not in have]
    for g, n, k, v in new:
        saved.append([g, n, k, _get(g, n, k)])
        _set(g, n, k, snap_string() if v == "SNAPMODES" else v)
    if new:
        own.SetString("Saved", json.dumps(saved))
    return len(new)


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
    getattr(FreeCAD.ParamGet(_path(group)), "Rem" + kind)(name)


def _refresh_snapper():
    try:
        import FreeCADGui as Gui
        if hasattr(Gui, "Snapper"):
            Gui.Snapper.init_active_snaps()
    except Exception:
        pass


def suppress_watchers():
    """BIM adds idle task watchers on activation and has no parameter; drop them when idle."""
    try:
        import FreeCADGui as Gui
        if is_active() and Gui.activeWorkbench().name() == "BIMWorkbench" and not Gui.Control.activeDialog():
            Gui.Control.clearTaskWatcher()
            return True
    except Exception:
        pass
    return False


def is_active():
    return FreeCAD.ParamGet(OWN).GetBool("Active", False)
