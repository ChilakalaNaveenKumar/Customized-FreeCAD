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
_s = {"box": None, "btns": {}, "echo": None, "count": None, "sel": None, "timer": None, "moved": [], "wb": None}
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


def selection_text():
    n = len(Gui.Selection.getSelection())
    return "%d selected" % n


def _click(cmd):
    try:
        runner.run_command(cmd)
    except KeyError:
        FreeCAD.Console.PrintLog("AutoCADFeel statusbar: %s unavailable\n" % cmd)


def _sel_click(on):
    from . import viewhook
    state.put("WindowSelect", on)
    viewhook.set_enabled(on)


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
        mw.removeToolBar(tb)
        tb.setMovable(False)
        if name == "Workbench":
            tb.setMaximumWidth(170)
            sb.addPermanentWidget(tb)
        else:
            sb.insertPermanentWidget(min(1, _perm_count(sb)), tb)
        tb.setVisible(was_visible)
        _s["moved"].append((tb, area, was_visible))


def _perm_count(sb):
    return len(sb.findChildren(QtWidgets.QWidget, options=QtCore.Qt.FindDirectChildrenOnly))


def _release(mw):
    sb = mw.statusBar()
    for tb, area, _vis in _s["moved"]:
        try:
            vis = tb.isVisible()
            sb.removeWidget(tb)
            mw.addToolBar(area, tb)
            tb.setMovable(True)
            tb.setVisible(vis)
        except RuntimeError:
            pass
    _s["moved"] = []


def sync():
    mw = Gui.getMainWindow()
    if _s["box"] is None or mw is None:
        return
    st = toggle_states()
    for label, b in _s["btns"].items():
        want = st.get(label, False) if label != "SEL" else _sel_state()
        if b.isChecked() != want:
            b.blockSignals(True)
            b.setChecked(want)
            b.blockSignals(False)
    _s["count"].setText(selection_text())
    text = prompts.LAST["text"]
    _s["echo"].setText(text)
    _s["echo"].setToolTip(text)
    _s["box"].setMinimumWidth(_s["box"].sizeHint().width())
    if _ribbon_present(mw):
        _adopt(mw)
        # narrow windows: the drafting tray gives way so SNAP/GRID/... stay readable
        for tb, _a, _v in _s["moved"]:
            if tb.objectName() != "Workbench":
                tb.setVisible(mw.width() >= 1200)
            else:
                tb.setMaximumWidth(170 if mw.width() >= 1200 else 64)
    elif _s["moved"]:
        _release(mw)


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
    cnt.setToolTip("Number of selected objects")
    _s["count"] = cnt
    lay.addWidget(cnt)
    echo = QtWidgets.QLabel("")
    echo.setObjectName("AcadPromptEcho")
    echo.setMinimumWidth(240)
    echo.setSizePolicy(QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Preferred)
    _s["echo"] = echo
    sb.insertPermanentWidget(min(1, _perm_count(sb)), echo, 3)
    sb.addPermanentWidget(box)
    _s["box"] = box
    _s["wb"] = lambda n: _after_wb(n)
    mw.workbenchActivated.connect(_s["wb"])
    t = QtCore.QTimer(box)
    t.timeout.connect(sync)
    t.start(300)
    _s["timer"] = t
    sync()


def uninstall(mw=None):
    mw = mw or Gui.getMainWindow()
    if _s["box"] is None:
        return
    _s["timer"].stop()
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
    _s.update(box=None, btns={}, echo=None, count=None, timer=None, wb=None)
