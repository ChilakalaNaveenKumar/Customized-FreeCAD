"""New BIM roofs get usable defaults (ArchRoof's 250 mm run only makes a rim); existing roofs are never touched."""
import FreeCAD

ANGLE, THICKNESS, MAX_OVERHANG = 30.0, 200.0, 500.0
FACTORY = ([45.0], [250.0], [50.0], [100.0])  # Arch.makeRoof defaults: angles, runs, thickness, overhang
_obs = None


def _base_wire(obj):
    sh = obj.Base.Shape if getattr(obj, "Base", None) is not None and hasattr(obj.Base, "Shape") else None
    if sh is None or sh.Solids:
        return None
    w = sh.Faces[obj.Face - 1].Wires[0] if sh.Faces and obj.Face else (sh.Wires[0] if sh.Wires else None)
    return w if w is not None and w.isClosed() else None


def _is_factory(obj):
    # Runs are left out: FreeCAD now works the run out from the footprint instead of a fixed 250 mm
    got = (obj.Angles, obj.Thickness, obj.Overhang)
    want = (FACTORY[0], FACTORY[2], FACTORY[3])
    return all(len(v) > 0 and all(abs(x - f[0]) < 1e-9 for x in v) for v, f in zip(got, want))


def inradius(wire):
    """Largest inward offset that still leaves area: a run that reaches the ridge on every slope."""
    import Part
    face = Part.Face(wire)
    lo, hi = 0.0, min(face.BoundBox.XLength, face.BoundBox.YLength) / 2 + 1.0
    for _ in range(40):
        mid = (lo + hi) / 2
        try:
            ok = face.makeOffset2D(-mid, join=2).Area > 1e-6
        except Exception:
            ok = False
        lo, hi = (mid, hi) if ok else (lo, mid)
    return lo


def eave_overhang(obj, wire):
    """0 keeps the drawn outline as the eave; a base wholly inside existing walls overhangs by the wall width."""
    bb = wire.BoundBox
    walls = [o for o in obj.Document.Objects if getattr(getattr(o, "Proxy", None), "Type", "") == "Wall"
             and hasattr(o, "Shape") and not o.Shape.isNull()]
    if not walls:
        return 0.0
    box = FreeCAD.BoundBox()
    for w in walls:
        box.add(w.Shape.BoundBox)
    inside = (box.XMin < bb.XMin - 1 and box.XMax > bb.XMax + 1 and box.YMin < bb.YMin - 1 and box.YMax > bb.YMax + 1)
    if not inside:
        return 0.0
    widths = [float(w.Width) for w in walls if hasattr(w, "Width") and float(w.Width) > 0]
    return min(max(widths), MAX_OVERHANG) if widths else 0.0


def wall_top_lift(obj, wire):
    """A roof drawn on a floor outline belongs on the walls standing on it: height to raise it by (0 = leave)."""
    bb = wire.BoundBox
    tops = [o.Shape.BoundBox.ZMax for o in obj.Document.Objects
            if getattr(getattr(o, "Proxy", None), "Type", "") == "Wall" and hasattr(o, "Shape") and not o.Shape.isNull()
            and o.Shape.BoundBox.XMax > bb.XMin and o.Shape.BoundBox.XMin < bb.XMax
            and o.Shape.BoundBox.YMax > bb.YMin and o.Shape.BoundBox.YMin < bb.YMax
            and o.Shape.BoundBox.ZMin <= bb.ZMin + 1]
    top = max(tops) if tops else None
    return top - bb.ZMin if top is not None and top > bb.ZMin + 1 else 0.0


def apply_defaults(obj):
    wire = _base_wire(obj)
    if wire is None:
        return False
    lift = wall_top_lift(obj, wire)
    if lift:  # any new roof drawn on a floor outline goes onto the walls, whatever its slope defaults
        p = obj.Placement
        p.Base.z += lift
        obj.Placement = p
    if not _is_factory(obj):
        return bool(lift)
    if abs(wire.BoundBox.ZLength) > 1e-3:
        return False
    run = inradius(wire)
    if run < 1.0:
        return False
    n = len(obj.Angles)
    obj.Angles = [ANGLE] * n
    obj.Runs = [run] * n
    obj.Thickness = [THICKNESS] * n
    obj.Overhang = [eave_overhang(obj, wire)] * n
    return True


class _Observer:
    """Only roofs being made are tracked (makeRoof names them Roof*); the entry goes once Face is set."""

    def __init__(self):
        self.new, self.busy = set(), False

    def slotCreatedObject(self, obj):
        if obj.Name.startswith("Roof") and not obj.Document.Restoring:
            self.new.add((obj.Document.Name, obj.Name))

    def slotDeletedObject(self, obj):
        if self.new:
            self.new.discard((obj.Document.Name, obj.Name))

    def slotChangedObject(self, obj, prop):
        # makeRoof sets Face last; by then Base and the factory lists are in place
        if prop != "Face" or self.busy or not self.new:
            return
        key = (obj.Document.Name, obj.Name)
        if key not in self.new or obj.Document.Restoring:
            return
        self.new.discard(key)
        if getattr(getattr(obj, "Proxy", None), "Type", "") != "Roof":
            return
        from . import prefs
        if not prefs.is_active():  # only while the AutoCAD feel is applied
            return
        self.busy = True
        try:
            apply_defaults(obj)
        except Exception as e:
            FreeCAD.Console.PrintWarning("AutoCAD feel roofs: %s\n" % e)
        finally:
            self.busy = False


def install():
    global _obs
    if _obs is None:
        _obs = _Observer()
        FreeCAD.addDocumentObserver(_obs)


def uninstall():
    global _obs
    if _obs is not None:
        FreeCAD.removeDocumentObserver(_obs)
        _obs = None
