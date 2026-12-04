"""ST: stairs from a start point and a direction point (typed or clicked); height from the level, else the wall height."""
import math

import FreeCAD

RISER = 180.0  # max riser in mm (about 7")
_s = {"p0": None}


def _arch(name, default):
    return FreeCAD.ParamGet("User parameter:BaseApp/Preferences/Mod/Arch").GetFloat(name, default)


def active_level():
    try:
        import FreeCADGui as Gui
        lv = Gui.ActiveDocument.ActiveView.getActiveObject("Arch")
    except Exception:
        return None
    return lv if lv is not None and getattr(lv, "Height", None) is not None else None


def default_height(level=None):
    """Level height when the active level has one, else the WA wall height (Mod/Arch WallHeight)."""
    h = getattr(getattr(level, "Height", None), "Value", 0.0) if level is not None else 0.0
    return h if h > 0 else _arch("WallHeight", 3000.0)


def layout(p0, p1, height, default_length):
    """(run length, angle in degrees, number of risers) for a straight flight from p0 towards p1."""
    dx, dy = p1[0] - p0[0], p1[1] - p0[1]
    run = math.hypot(dx, dy)
    ang = math.degrees(math.atan2(dy, dx)) if run > 1e-6 else 0.0
    return (run if run > 1.0 else default_length), ang, max(3, int(math.ceil(height / RISER - 1e-9)))


def make(p0, p1, height=None, level=None):
    """Create the stairs in one undo step; start point = middle of the first step."""
    import Arch
    import Draft
    doc = FreeCAD.ActiveDocument
    h = height or default_height(level)
    run, ang, steps = layout((p0.x, p0.y), (p1.x, p1.y), h, _arch("StairsLength", 4500.0))
    doc.openTransaction("Stairs")
    try:
        s = Arch.makeStairs(length=run, height=h, steps=steps)
        s.Align = "Center"
        s.Placement = FreeCAD.Placement(FreeCAD.Vector(p0.x, p0.y, p0.z), FreeCAD.Rotation(FreeCAD.Vector(0, 0, 1), ang))
        Draft.autogroup(s)
        doc.recompute()
    finally:
        doc.commitTransaction()
    return s


def start():
    """Ask for the start point, then the direction / end point, through Draft's point picker."""
    import FreeCADGui as Gui
    _s["p0"] = None
    Gui.Snapper.getPoint(callback=_first, title="Stairs")


def _first(p, _obj=None):
    import FreeCADGui as Gui
    if p is None:
        return
    _s["p0"] = p
    Gui.Snapper.getPoint(last=p, callback=_second, title="Stairs - next point")


def _second(p, _obj=None):
    import FreeCADGui as Gui
    p0, _s["p0"] = _s["p0"], None
    if p is None or p0 is None:
        return
    try:
        Gui.Snapper.off()
    except Exception:
        pass
    lv = active_level()
    s = make(p0, p, level=lv)
    from . import runner
    runner.tell("Stairs: run %s, height %s (%s), %d risers" % (
        s.Length.UserString, s.Height.UserString, "level" if lv is not None and default_height(lv) == s.Height.Value
        else "wall height", s.NumberOfSteps))
