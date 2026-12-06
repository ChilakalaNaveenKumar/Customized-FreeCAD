"""Precise door/window placement: click a wall, type offset / size / sill, Enter.
Geometry helpers (no Qt) are on top so they can run headless; the picker and panel are below."""
import math

import FreeCAD
from FreeCAD import Placement, Rotation, Vector

DEFAULTS = {
    "door": {"width": 900.0, "height": 2100.0, "sill": 0.0, "preset": "Simple door"},
    "window": {"width": 1200.0, "height": 1200.0, "sill": 900.0, "preset": "Open 2-pane"},
}
PRESETS = {
    "door": ["Simple door", "Glass door", "Sliding 4-pane", "Opening only"],
    "window": ["Open 2-pane", "Open 1-pane", "Fixed", "Sash 2-pane", "Sliding 2-pane", "Awning", "Opening only"],
}
TITLES = {"door": "Door", "window": "Window"}


class OpeningError(Exception):
    pass


def parse_mm(text):
    """'900' -> 900.0 (mm); '1.2m', '90cm', '3 metres', "3'", "3'6\\"", '10in' parsed here (never by FreeCAD.Units)."""
    import re
    t = str(text).strip().replace(",", ".").lower()
    if not t:
        raise OpeningError("empty value")
    try:
        return float(t)
    except ValueError:
        pass
    num = r"-?(?:\d+(?:\.\d*)?|\.\d+)"
    m = re.match(r"""^(%s)\s*(?:'|ft|feet|foot)\s*-?\s*(?:(%s)\s*(?:"|''|in|inch|inches)?)?$""" % (num, num[2:]), t)
    if m:
        v = abs(float(m.group(1))) * 304.8 + float(m.group(2) or 0) * 25.4
        return -v if t.startswith("-") else v
    mm = {"mm": 1.0, "cm": 10.0, "m": 1000.0, "metre": 1000.0, "metres": 1000.0, "meter": 1000.0, "meters": 1000.0,
          "in": 25.4, "inch": 25.4, "inches": 25.4, '"': 25.4, "yd": 914.4, "yard": 914.4, "yards": 914.4}
    m = re.match(r"""^(%s)\s*([a-z]+|")$""" % num, t)
    if m and m.group(2) in mm:
        return float(m.group(1)) * mm[m.group(2)]
    raise OpeningError("cannot read '%s' (use mm, 1.2m, 3 metres, 3'6\", 10in)" % text)


def is_wall(obj):
    try:
        import Draft
        return Draft.getType(obj) == "Wall"
    except Exception:
        return False


def wall_segments(wall):
    """Straight baseline segments of the wall as (start, end) global vectors, in edge order."""
    base = getattr(wall, "Base", None)
    if base is None or not hasattr(base, "Shape") or base.Shape.isNull():
        raise OpeningError("this wall has no baseline (Base) to measure from")
    out = []
    for e in base.Shape.Edges:
        if not e.Curve.TypeId.startswith("Part::GeomLine"):
            continue
        if len(e.Vertexes) < 2:
            continue
        a, b = e.Vertexes[0].Point, e.Vertexes[-1].Point
        if (b - a).Length > 1e-6:
            out.append((Vector(a), Vector(b)))
    if not out:
        raise OpeningError("the wall baseline has no straight segment")
    return out


def _flat_dir(p0, p1):
    d = Vector(p1.x - p0.x, p1.y - p0.y, 0)
    if d.Length < 1e-6:
        raise OpeningError("wall segment is vertical")
    d.normalize()
    return d


def wall_near(doc, pt, tol=500.0):
    """Wall whose baseline passes within tol (plan distance) of pt; lets a click through a roof or slab pick the wall."""
    best = None
    for o in doc.Objects:
        if not is_wall(o):
            continue
        try:
            for a, b in wall_segments(o):
                d = _flat_dir(a, b)
                c = min(max((pt.x - a.x) * d.x + (pt.y - a.y) * d.y, 0.0), math.hypot(b.x - a.x, b.y - a.y))
                dist = math.hypot(pt.x - a.x - d.x * c, pt.y - a.y - d.y * c)
                if dist <= tol and (best is None or dist < best[0]):
                    best = (dist, o)
        except OpeningError:
            continue
    return best[1] if best else None


def nearest_segment(wall, pt):
    """(index, start, end, distance along from start) of the baseline segment closest to pt in plan."""
    best = None
    for i, (a, b) in enumerate(wall_segments(wall)):
        d = _flat_dir(a, b)
        along = (pt.x - a.x) * d.x + (pt.y - a.y) * d.y
        length = math.hypot(b.x - a.x, b.y - a.y)
        c = min(max(along, 0.0), length)
        dist = math.hypot(pt.x - (a.x + d.x * c), pt.y - (a.y + d.y * c))
        if best is None or dist < best[0] - 1e-6:
            best = (dist, i, a, b, along)
    return best[1], best[2], best[3], best[4]


def wall_extent(wall, p0, p1, offset, width):
    """(t0, t1, zmin, height): body of the wall across its thickness at the opening, t along the left normal."""
    import Part
    d = _flat_dir(p0, p1)
    nl = Vector(-d.y, d.x, 0)
    bb = wall.Shape.BoundBox
    zmin, hgt = bb.ZMin, bb.ZLength
    wmax = max([wall.Width.Value] + [abs(float(v)) for v in (getattr(wall, "OverrideWidth", None) or [])] + [100.0])
    half = 2 * wmax + 200
    c = p0 + d * (offset + width / 2.0)
    for f in (0.97, 0.03, 0.5):
        m = Vector(c.x, c.y, zmin + hgt * f)
        try:
            sec = wall.Shape.common(Part.makeLine(m - nl * half, m + nl * half))
        except Exception:
            continue
        ts = [(v.Point - m).dot(nl) for v in sec.Vertexes]
        if len(ts) >= 2 and max(ts) - min(ts) > 1.0:
            return min(ts), max(ts), zmin, hgt
    w = wall.Width.Value
    t0, t1 = {"Left": (-w, 0.0), "Right": (0.0, w)}.get(wall.Align, (-w / 2.0, w / 2.0))
    return t0, t1, zmin, hgt


def opening_placement(wall, p0, p1, offset, sill, width):
    """(Placement, wall thickness at the opening, wall height); origin = opening's lower corner on the wall's right face."""
    d = _flat_dir(p0, p1)
    nl = Vector(-d.y, d.x, 0)
    t0, t1, zmin, hgt = wall_extent(wall, p0, p1, offset, width)
    o = p0 + d * offset + nl * t0
    o.z = zmin + sill
    ang = math.degrees(math.atan2(d.y, d.x))
    rot = Rotation(Vector(0, 0, 1), ang).multiply(Rotation(Vector(1, 0, 0), 90))
    return Placement(o, rot), t1 - t0, hgt


def check(p0, p1, offset, width, height, sill, wall_h):
    length = math.hypot(p1.x - p0.x, p1.y - p0.y)
    if width <= 0 or height <= 0:
        raise OpeningError("width and height must be above 0")
    if sill < 0:
        raise OpeningError("sill cannot be negative")
    if offset < 0 or offset + width > length + 1e-6:
        raise OpeningError("opening runs off the segment (length %.0f mm, it ends at %.0f)" % (length, offset + width))
    if sill + height > wall_h + 1e-6:
        raise OpeningError("opening is taller than the wall (top at %.0f, wall %.0f mm)" % (sill + height, wall_h))


def place_opening(wall, p0, p1, offset, width, height, sill, preset, kind="door"):
    """Create the door/window, host it in `wall`, recompute, and verify the wall lost volume. One undo step."""
    import Arch
    doc = wall.Document
    pl, thick, hgt = opening_placement(wall, p0, p1, offset, sill, width)
    check(p0, p1, offset, width, height, sill, hgt)
    before = wall.Shape.Volume
    h = max(10.0, min(100.0, width / 4.0, height / 4.0))
    w2 = min(100.0, thick / 2.0)
    o2 = max(0.0, (thick - (2 * w2 if preset in ("Sash 2-pane", "Sliding 2-pane", "Sliding 4-pane") else w2)) / 2.0)
    doc.openTransaction("Place " + kind)
    try:
        FreeCAD.setActiveDocument(doc.Name)
        win = Arch.makeWindowPreset(preset, width, height, h, h, h, thick, w2, 0, o2, placement=pl)
        if win is None:
            raise OpeningError("could not build the '%s' preset" % preset)
        win.Hosts = [wall]
        win.Label = TITLES.get(kind, "Window")
        doc.recompute()
        if not wall.Shape.Volume < before - 1.0:
            raise OpeningError("the wall did not get a hole (volume unchanged)")
    except Exception:
        doc.abortTransaction()
        raise
    doc.commitTransaction()
    return win


# ---------------------------------------------------------------- interactive part

_session = {"obs": None, "panel": None, "hint": None, "filter": None}


def _qt():
    from PySide import QtCore, QtGui, QtWidgets
    return QtCore, QtGui, QtWidgets


def cancel():
    """Drop the picker and the panel."""
    import FreeCADGui as Gui
    s = _session
    if s["obs"] is not None:
        try:
            Gui.Selection.removeObserver(s["obs"])
        except Exception:
            pass
    if s["filter"] is not None:
        try:
            from . import appfilter
            appfilter.remove(s["filter"])
        except Exception:
            pass
    for k in ("panel", "hint"):
        if s[k] is not None:
            try:
                s[k].close()
                s[k].deleteLater()
            except Exception:
                pass
    s.update(obs=None, panel=None, hint=None, filter=None)


def start(kind):
    """Command entry: wait for a click on a wall, then open the value panel next to the cursor."""
    import FreeCADGui as Gui
    QtCore, QtGui, QtWidgets = _qt()
    cancel()
    if Gui.ActiveDocument is None:
        FreeCAD.Console.PrintWarning("Open a document with a wall first.\n")
        return
    Gui.Selection.clearSelection()
    mw = Gui.getMainWindow()

    hint = QtWidgets.QLabel("Click a wall to place a %s (Esc cancels)" % kind, mw)
    hint.setWindowFlags(QtCore.Qt.ToolTip)
    hint.setStyleSheet("QLabel{background:#2b2b30;color:#e8e8ea;border:1px solid #E8B04A;padding:5px 9px;}")
    hint.adjustSize()
    hint.move(mw.mapToGlobal(QtCore.QPoint(mw.width() // 2 - hint.width() // 2, 120)))
    hint.show()
    _session["hint"] = hint

    class Obs:
        def addSelection(self, doc, name, sub, pnt):
            obj = FreeCAD.getDocument(doc).getObject(name)
            if obj is None:
                return
            if not is_wall(obj):
                obj = wall_near(obj.Document, Vector(*pnt))
            if obj is None:
                hint.setText("That is not a wall - click a wall (Esc cancels)")
                hint.adjustSize()
                return
            QtCore.QTimer.singleShot(0, lambda o=obj: _picked(kind, o, Vector(*pnt)))

    class Esc(QtCore.QObject):
        def eventFilter(self, o, e):
            if e.type() in (QtCore.QEvent.KeyPress, QtCore.QEvent.ShortcutOverride) and e.key() == QtCore.Qt.Key_Escape:
                if e.type() == QtCore.QEvent.KeyPress:
                    cancel()
                e.accept()
                return True
            return False

    _session["obs"] = Obs()
    Gui.Selection.addObserver(_session["obs"])
    from . import appfilter  # the add-on's one app filter; key events only, while placing
    _session["filter"] = Esc().eventFilter
    appfilter.add((QtCore.QEvent.KeyPress, QtCore.QEvent.ShortcutOverride), _session["filter"], first=True)


def _picked(kind, wall, pt):
    import FreeCADGui as Gui
    try:
        idx, p0, p1, along = nearest_segment(wall, pt)
    except OpeningError as ex:
        FreeCAD.Console.PrintWarning("%s\n" % ex)
        if _session["hint"] is not None:
            _session["hint"].setText(str(ex))
            _session["hint"].adjustSize()
        return
    Gui.Selection.clearSelection()
    s = _session
    if s["obs"] is not None:
        Gui.Selection.removeObserver(s["obs"])
        s["obs"] = None
    if s["hint"] is not None:
        s["hint"].close()
        s["hint"] = None
    panel = OpeningPanel(kind, wall, idx, p0, p1, along)
    s["panel"] = panel
    panel.show_near_cursor()


def _make_panel_class():
    QtCore, QtGui, QtWidgets = _qt()

    class Panel(QtWidgets.QWidget):
        def __init__(self, kind, wall, idx, p0, p1, along):
            import FreeCADGui as Gui
            super().__init__(Gui.getMainWindow(), QtCore.Qt.Tool | QtCore.Qt.WindowStaysOnTopHint)
            self.kind, self.wall, self.idx, self.p0, self.p1, self.along = kind, wall, idx, p0, p1, along
            self.length = math.hypot(p1.x - p0.x, p1.y - p0.y)
            dflt = DEFAULTS[kind]
            self.setWindowTitle("Place " + kind)
            form = QtWidgets.QFormLayout(self)
            self.fields = {}
            for key, label in (("offset", "Offset from segment start"), ("width", "Width"), ("height", "Height"),
                               ("sill", "Sill")):
                e = QtWidgets.QLineEdit(self)
                e.setObjectName("op_" + key)
                e.returnPressed.connect(self.place)
                if key != "offset":
                    e.setText(self._fmt(dflt[key]))
                    e.textEdited.connect(lambda _t: self.refresh_offset())
                else:
                    e.textEdited.connect(lambda _t: self._offset_edited())
                self.fields[key] = e
                form.addRow(label + " (mm)", e)
            self.preset = QtWidgets.QComboBox(self)
            self.preset.setObjectName("op_preset")
            self.preset.addItems(PRESETS[kind])
            self.preset.setCurrentText(dflt["preset"])
            form.addRow("Preset", self.preset)
            self.info = QtWidgets.QLabel(self)
            self.info.setWordWrap(True)
            self.info.setMinimumWidth(300)
            form.addRow(self.info)
            self.status = QtWidgets.QLabel("Enter places it, Esc cancels", self)
            form.addRow(self.status)
            self.edited = False
            self.refresh_offset()
            QtGui.QShortcut(QtGui.QKeySequence(QtCore.Qt.Key_Escape), self, activated=cancel)

        @staticmethod
        def _fmt(v):
            return ("%.1f" % v).rstrip("0").rstrip(".")

        def _offset_edited(self):
            self.edited = True
            self.update_info()

        def refresh_offset(self):
            """Until the offset is typed, keep the opening centred on the click."""
            if not self.edited:
                try:
                    w = parse_mm(self.fields["width"].text())
                except OpeningError:
                    w = 0.0
                off = min(max(self.along - w / 2.0, 0.0), max(self.length - w, 0.0))
                self.fields["offset"].setText(self._fmt(off))
            self.update_info()

        def update_info(self):
            try:
                off, w = parse_mm(self.fields["offset"].text()), parse_mm(self.fields["width"].text())
                tail = "ends %.0f mm from the far end" % (self.length - off - w)
            except OpeningError:
                tail = ""
            self.info.setText("%s, segment %d, %.0f mm long, starts at (%.0f, %.0f). %s" % (
                self.wall.Label, self.idx + 1, self.length, self.p0.x, self.p0.y, tail))

        def show_near_cursor(self):
            self.adjustSize()
            pos = QtGui.QCursor.pos()
            scr = QtGui.QGuiApplication.screenAt(pos) or QtGui.QGuiApplication.primaryScreen()
            g = scr.availableGeometry()
            x = min(max(pos.x() + 16, g.left()), g.right() - self.width())
            y = min(max(pos.y() + 16, g.top()), g.bottom() - self.height())
            self.move(x, y)
            self.show()
            self.raise_()
            self.activateWindow()
            self.fields["offset"].setFocus()
            self.fields["offset"].selectAll()

        def values(self):
            return {k: parse_mm(e.text()) for k, e in self.fields.items()}

        def place(self):
            try:
                v = self.values()
                win = place_opening(self.wall, self.p0, self.p1, v["offset"], v["width"], v["height"], v["sill"],
                                    self.preset.currentText(), self.kind)
            except Exception as ex:
                self.status.setText("<span style='color:#E06C6C'>%s</span>" % ex)
                return
            import FreeCADGui as Gui
            cancel()
            Gui.Selection.clearSelection()
            Gui.Selection.addSelection(win.Document.Name, win.Name)
            FreeCAD.Console.PrintMessage("%s placed: offset %.0f, width %.0f, height %.0f, sill %.0f mm\n" % (
                TITLES[self.kind], v["offset"], v["width"], v["height"], v["sill"]))

    return Panel


def OpeningPanel(*a):
    return _make_panel_class()(*a)
