"""Apply / restore the AutoCAD-feel preference preset."""
import json
import FreeCAD

BASE = "User parameter:BaseApp/Preferences/"
OWN = BASE + "Mod/AutoCADFeel"
# group, name, type, value
PRESET = [
    ("View", "NavigationStyle", "String", "Gui::GestureNavigationStyle"),  # left-drag rotate, right-drag pan: any mouse or trackpad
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
    ("Units", "UserSchema", "Int", "REGION_UNITS"),  # feet-inches in the US, metres elsewhere (see region_schema)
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


BUILDING_US, METER_DECIMAL = 5, 9
IMPERIAL_REGIONS = ("US", "LR", "MM")  # countries that build in feet and inches


def region_schema():
    """Default unit system for new documents from the Mac's region (FreeCAD runs in the C locale, so ask macOS):
    Building US (6", 12' 6", sqft) where buildings are drawn in feet-inches, Meter decimal (3.81 m, m2) elsewhere.
    Both stay in one unit at every size, so drawing-sheet dimensions never switch mm -> m (#29259)."""
    import subprocess
    try:
        units = subprocess.run(["defaults", "read", "-g", "AppleMeasurementUnits"], capture_output=True, text=True,
                               timeout=3).stdout.strip()
        if units:
            return BUILDING_US if units == "Inches" else METER_DECIMAL
        loc = subprocess.run(["defaults", "read", "-g", "AppleLocale"], capture_output=True, text=True,
                             timeout=3).stdout.strip()
    except Exception:
        loc = ""
    country = loc.split("@")[0].split("_")[-1].upper() if "_" in loc else ""
    return BUILDING_US if country in IMPERIAL_REGIONS else METER_DECIMAL


# US building defaults for the BIM tools (FreeCAD's are 3000 x 200 mm walls, 1000 x 2100 doors): only where the
# region draws in feet, so a new wall is 8' x 6", not 9' 10" + 1/8" x 7" + 7/8"
IMPERIAL_BIM = [("Mod/Arch", "WallHeight", "Float", 2438.4), ("Mod/Arch", "WallWidth", "Float", 152.4),
                ("Mod/Arch", "DoorWidth", "Float", 914.4), ("Mod/Arch", "DoorHeight", "Float", 2032.0),
                ("Mod/Arch", "WindowWidth", "Float", 914.4), ("Mod/Arch", "WindowHeight", "Float", 1219.2),
                ("Mod/Arch", "WindowSill", "Float", 914.4)]


def _entries():
    return PRESET + EXTRA + (IMPERIAL_BIM if region_schema() == BUILDING_US else [])


def _value(v):
    return snap_string() if v == "SNAPMODES" else region_schema() if v == "REGION_UNITS" else v


def apply():
    own = FreeCAD.ParamGet(OWN)
    raw = own.GetString("Saved")
    saved = json.loads(raw) if raw else []
    have = {(g, n) for g, n, _k, _v in saved}
    entries = _entries()
    saved += [[g, n, k, _get(g, n, k)] for g, n, k, _ in entries if (g, n) not in have]
    own.SetString("Saved", json.dumps(saved))
    for g, n, k, v in entries:
        _set(g, n, k, _value(v))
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
    new = [(g, n, k, v) for g, n, k, v in _entries() if (g, n) not in have]
    for g, n, k, v in new:
        saved.append([g, n, k, _get(g, n, k)])
        _set(g, n, k, _value(v))
    # an earlier preset forced mm (6) for everyone, which shows room areas in mm2; move it to the regional default
    g = FreeCAD.ParamGet(_path("Units"))
    if g.GetInt("UserSchema", -1) == 6 and region_schema() != 6:
        g.SetInt("UserSchema", region_schema())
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
