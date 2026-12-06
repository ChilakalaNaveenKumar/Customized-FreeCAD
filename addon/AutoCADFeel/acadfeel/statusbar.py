"""Status bar: prompt echo (left); SNAP GRID ORTHO POLAR toggles, selection mode and count (right)."""
import FreeCAD
import FreeCADGui as Gui
from PySide import QtCore, QtWidgets

from . import prompts, runner, state

NAME = "AcadStatusToggles"
RIBBON = "AcadRibbonToolBar"
MOVE = ("Workbench", "Draft tray")
# label, key, command, tooltip
TOGGLES = (
    ("SNAP", "F3", "Draft_Snap_Lock", "Object snap"),
    ("GRID", "F7", "Draft_ToggleGrid", "Grid display"),
    ("ORTHO", "F8", "Draft_Snap_Ortho", "Ortho mode"),
    ("POLAR", "F10", "Draft_Snap_Angle", "Polar angle snap"),
)
_s = {"box": None, "btns": {}, "echo": None, "count": None, "sel": None, "moved": [], "wb": None, "orig": {},
      "obs": None, "watch": None}
STYLE = ("QToolButton{border:0;padding:2px 7px;color:#8a8a8a;font-weight:600;}"
         "QToolButton:checked{color:#ffffff;background:#2f6fb3;border-radius:3px;}")


def _snapper_state(label):
    sn = getattr(Gui, "Snapper", None)
    if sn is None:
        return False
    try:
        if label == "SNAP":
            return "Lock" in sn.active_snaps
        if label == "GRID":
            return bool(sn.grid.Visible)
        if label == "ORTHO":
            return "Ortho" in sn.active_snaps
        if label == "POLAR":
            return "Angle" in sn.active_snaps
    except Exception:
        pass
    return False


def toggle_states():
    return {label: _snapper_state(label) for label, *_ in TOGGLES}


def footprint(boxes):
    """Plan size (X, Y) in mm covering (xmin, ymin, xmax, ymax) boxes, or None."""
    if not boxes:
        return None
    return (max(b[2] for b in boxes) - min(b[0] for b in boxes), max(b[3] for b in boxes) - min(b[1] for b in boxes))


def _length(mm):
    try:
        return FreeCAD.Units.Quantity(mm, FreeCAD.Units.Length).UserString
    except Exception:
        return "%.0f mm" % mm


def selection_text():
    sel = Gui.Selection.getSelection()
    if not sel:
        return "0 selected"
    boxes = []
    for o in sel[:200]:
        sh = getattr(o, "Shape", None)
        try:
            if sh is not None and not sh.isNull() and sh.BoundBox.isValid():
                b = sh.BoundBox
                boxes.append((b.XMin, b.YMin, b.XMax, b.YMax))
        except Exception:
            pass
    fp = footprint(boxes)
    if fp is None or (fp[0] < 1e-6 and fp[1] < 1e-6):
        return "%d selected" % len(sel)
    return "%d selected  %s x %s" % (len(sel), _length(fp[0]), _length(fp[1]))


def _click(cmd):
    try:
        runner.run_command(cmd)
    except KeyError:
        FreeCAD.Console.PrintLog("AutoCADFeel statusbar: %s unavailable\n" % cmd)
    QtCore.QTimer.singleShot(0, _toggles)


def _sel_click(on):
    from . import viewhook
    state.put("WindowSelect", on)
    viewhook.set_enabled(on)
    QtCore.QTimer.singleShot(0, _toggles)


def _mk_button(text, tip, slot):
    b = QtWidgets.QToolButton()
    b.setText(text)
    b.setCheckable(True)
    b.setToolTip(tip)
    b.setAutoRaise(True)
    b.setStyleSheet(STYLE)
    b.clicked.connect(slot)
    return b


def _ribbon_present(mw):
    return mw.findChild(QtWidgets.QToolBar, RIBBON) is not None


def _adopt(mw):
    sb = mw.statusBar()
    _s["moved"] = [m for m in _s["moved"] if mw.toolBarArea(m[0]) == QtCore.Qt.NoToolBarArea]
    for name in MOVE:
        tb = mw.findChild(QtWidgets.QToolBar, name)
        if tb is None or mw.toolBarArea(tb) == QtCore.Qt.NoToolBarArea or any(m[0] == tb for m in _s["moved"]):
            continue
        area, was_visible = mw.toolBarArea(tb), tb.isVisible()
        spot = _s["orig"].get(name) or (area,) + _spot(mw, tb, area)
        area = spot[0]
        mw.removeToolBar(tb)
        tb.setMovable(False)
        if name == "Workbench":
            tb.setMaximumWidth(170)
            sb.addPermanentWidget(tb)
        else:
            # index-free: re-append the toggles after the tray (insertPermanentWidget warns "out of range")
            box = _s["box"]
            sb.removeWidget(box)
            sb.addPermanentWidget(tb)
            sb.addPermanentWidget(box)
            box.show()
        tb.setVisible(was_visible)
        _s["moved"].append((tb, area, was_visible, spot[1:]))


def _spot(mw, tb, area):
    # names of the toolbars after tb in its area (geometry order), and whether a break precedes tb
    vert = area in (QtCore.Qt.LeftToolBarArea, QtCore.Qt.RightToolBarArea)
    key = (lambda t: (t.geometry().x(), t.geometry().y())) if vert else (lambda t: (t.geometry().y(), t.geometry().x()))
    mates = sorted((t for t in mw.findChildren(QtWidgets.QToolBar) if mw.toolBarArea(t) == area), key=key)
    i = mates.index(tb)
    return [t.objectName() for t in mates[i + 1:]], mw.toolBarBreak(tb)


def snapshot(mw=None):
    """Remember where Workbench / Draft tray sit; must run while the native toolbars are still laid out (before the ribbon hides them)."""
    mw = mw or Gui.getMainWindow()
    if mw is None:
        return
    for name in MOVE:
        tb = mw.findChild(QtWidgets.QToolBar, name)
        if tb is not None and tb.isVisible() and mw.toolBarArea(tb) != QtCore.Qt.NoToolBarArea:
            area = mw.toolBarArea(tb)
            _s["orig"][name] = (area,) + _spot(mw, tb, area)


def _hook_ribbon():
    from . import ribbon
    if getattr(ribbon.install, "_acad_snap", False):
        return
    inner, inner_off = ribbon.install, ribbon.uninstall

    def install(mw=None, *a, **k):
        if not ribbon.enabled():
            snapshot(mw)
        r = inner(mw, *a, **k)
        QtCore.QTimer.singleShot(0, sync)
        return r

    def uninstall(mw=None, *a, **k):
        r = inner_off(mw, *a, **k)
        QtCore.QTimer.singleShot(0, sync)
        return r
    install._acad_snap = True
    ribbon.install, ribbon.uninstall = install, uninstall


_hook_ribbon()


def _release(mw):
    sb = mw.statusBar()
    for tb, area, _vis, (after, brk) in reversed(_s["moved"]):
        try:
            vis = tb.isVisible()
            sb.removeWidget(tb)
            nxt = next((n for n in after if (b := mw.findChild(QtWidgets.QToolBar, n)) is not None and mw.toolBarArea(b) == area and b is not tb), None)
            if nxt is not None:
                mw.insertToolBar(mw.findChild(QtWidgets.QToolBar, nxt), tb)
            else:
                mw.addToolBar(area, tb)
            if brk:
                mw.insertToolBarBreak(tb)
            tb.setMovable(True)
            tb.setVisible(vis)
        except RuntimeError:
            pass
    _s["moved"] = []
    _s["orig"] = {}


def _toggles():
    st = toggle_states()
    for label, b in _s["btns"].items():
        want = st.get(label, False) if label != "SEL" else _sel_state()
        if b.isChecked() != want:
            b.blockSignals(True)
            b.setChecked(want)
            b.blockSignals(False)


def _count():
    _s["pending"] = False
    if _s["count"] is not None:
        _s["count"].setText(selection_text())


def _echo():
    text = prompts.LAST["text"]
    if _s["echo"].text() == text:
        return
    _s["echo"].setText(text)
    _s["echo"].setToolTip(text)
    _s["box"].setMinimumWidth(_s["box"].sizeHint().width())


def _layout():
    _s["laying"] = False
    mw = Gui.getMainWindow()
    if _s["box"] is None or mw is None:
        return
    _s["box"].setMinimumWidth(_s["box"].sizeHint().width())
    _native_widgets(mw)
    if _ribbon_present(mw):
        _adopt(mw)
        # narrow windows: the drafting tray gives way so SNAP/GRID/... stay readable
        for tb, _a, _v, _s2 in _s["moved"]:
            if tb.objectName() != "Workbench":
                tb.setVisible(mw.width() >= 1200)
            else:
                tb.setMaximumWidth(170 if mw.width() >= 1200 else 64)
    elif _s["moved"]:
        _release(mw)


def sync():
    """Full refresh; runs on events (install, workbench switch, ribbon toggle), never on a timer."""
    mw = Gui.getMainWindow()
    if _s["box"] is None or mw is None:
        return
    _toggles()
    _count()
    _echo()
    _layout()


def _tick(_busy):
    # pulse: only while a command runs (and a short tail): snap toggles and the prompt echo follow it
    if _s["box"] is not None:
        _toggles()
        _echo()
        if not _busy:  # a command just ended (it may have moved the working plane): refresh the WP chip tip
            _native_widgets(Gui.getMainWindow())


def _later(key, fn):
    if not _s.get(key):
        _s[key] = True
        QtCore.QTimer.singleShot(0, fn)


class _SelObs:
    def _changed(self, *_a):
        _later("pending", _count)

    addSelection = removeSelection = setSelection = clearSelection = _changed


class _LayoutWatch(QtCore.QObject):
    """Main window resize / status bar relayout (a readout grew): re-pin widths, narrow-window tray."""

    def eventFilter(self, obj, ev):
        t = ev.type()
        if t == QtCore.QEvent.Resize:
            _later("laying", _layout)
        elif t == QtCore.QEvent.LayoutRequest:  # a readout grew: only the width pins and tooltips
            _later("pinning", _pins)
        return False


def _pins():
    _s["pinning"] = False
    mw = Gui.getMainWindow()
    if _s["box"] is not None and mw is not None:
        _native_widgets(mw)


DIM_TIP = ("Size of the visible 3D view area (width x height), from FreeCAD.\n"
           "It changes with zoom; it is not the size of the selection (that is shown next to the selection count).\n"
           "Click to choose the unit system.")
WP_TIP = "Working plane: %s. The plane new geometry is drawn on (click to change); it does not follow the view."


def _native_widgets(mw):
    # FreeCAD's own size readout and Draft's working-plane chip: full width, and a tooltip saying what they show
    sb = mw.statusBar()
    for w in sb.findChildren(QtWidgets.QWidget):
        try:
            cls, name = w.metaObject().className(), w.objectName()
        except RuntimeError:
            continue
        if cls == "Gui::DimensionWidget":
            if w.toolTip() != DIM_TIP:
                w.setToolTip(DIM_TIP)
            want = w.sizeHint().width()
        elif name == "wplabel":
            tip = WP_TIP % (w.text().strip() or "Auto")
            if w.toolTip() != tip:
                w.setToolTip(tip)
            continue  # Draft gives it a fixed width
        elif name == "NavigationIndicator":
            want = w.sizeHint().width()
        else:
            continue
        # hover messages ("Preselected: ...") must clip, not squeeze these
        if want > 0 and w.isVisible() and w.minimumWidth() != want:
            w.setMinimumWidth(want)


def _pin_widths(mw):
    # long hover messages must not squeeze the controls; the message area gives way instead
    for w in mw.statusBar().findChildren(QtWidgets.QWidget, options=QtCore.Qt.FindDirectChildrenOnly):
        if w is _s["echo"] or not w.isVisible():
            continue
        want = w.sizeHint().width()
        if want > 0 and w.minimumWidth() < want:
            w.setMinimumWidth(want)


def _sel_state():
    from . import viewhook
    return viewhook.enabled()


def _after_wb(_name):
    from . import prefs
    QtCore.QTimer.singleShot(0, sync)
    if prefs.is_active():
        QtCore.QTimer.singleShot(400, prefs.suppress_watchers)


def install(mw=None):
    mw = mw or Gui.getMainWindow()
    if _s["box"] is not None:
        return
    sb = mw.statusBar()
    box = QtWidgets.QWidget()
    box.setObjectName(NAME)
    lay = QtWidgets.QHBoxLayout(box)
    lay.setContentsMargins(0, 0, 6, 0)
    lay.setSpacing(2)
    for label, key, cmd, tip in TOGGLES:
        b = _mk_button(label, "%s (%s). Click or press %s." % (tip, cmd, key), lambda _c=False, c=cmd: _click(c))
        _s["btns"][label] = b
        lay.addWidget(b)
    sel = _mk_button("SELECT", "Window / crossing drag selection on or off", lambda on: _sel_click(bool(on)))
    _s["btns"]["SEL"] = sel
    lay.addWidget(sel)
    cnt = QtWidgets.QLabel(selection_text())
    cnt.setMinimumWidth(80)
    cnt.setToolTip("Selected objects and their plan size (X by Y extent) in the document's units")
    _s["count"] = cnt
    lay.addWidget(cnt)
    echo = QtWidgets.QLabel("")
    echo.setObjectName("AcadPromptEcho")
    echo.setMinimumWidth(240)
    echo.setSizePolicy(QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Preferred)
    _s["echo"] = echo
    sb.addPermanentWidget(echo, 3)
    sb.addPermanentWidget(box)
    _s["box"] = box
    _s["wb"] = lambda n: _after_wb(n)
    mw.workbenchActivated.connect(_s["wb"])
    _s["obs"] = _SelObs()
    Gui.Selection.addObserver(_s["obs"])
    _s["watch"] = _LayoutWatch(box)
    mw.installEventFilter(_s["watch"])
    sb.installEventFilter(_s["watch"])
    from . import pulse
    pulse.subscribe(_tick)
    pulse.install(mw)
    sync()


def uninstall(mw=None):
    mw = mw or Gui.getMainWindow()
    if _s["box"] is None:
        return
    from . import pulse
    pulse.unsubscribe(_tick)
    try:
        Gui.Selection.removeObserver(_s["obs"])
    except Exception:
        pass
    try:
        mw.removeEventFilter(_s["watch"])
        mw.statusBar().removeEventFilter(_s["watch"])
    except Exception:
        pass
    try:
        mw.workbenchActivated.disconnect(_s["wb"])
    except Exception:
        pass
    _release(mw)
    sb = mw.statusBar()
    sb.removeWidget(_s["box"])
    sb.removeWidget(_s["echo"])

    _s["box"].deleteLater()
    _s["echo"].deleteLater()
    _s.update(box=None, btns={}, echo=None, count=None, wb=None, obs=None, watch=None)
