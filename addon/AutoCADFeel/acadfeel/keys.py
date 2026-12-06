"""AutoCAD key map: install(mw) on Apply, uninstall(mw) on Restore. Saved shortcuts are put back exactly."""
import json

import FreeCAD
import FreeCADGui as Gui
from PySide import QtCore, QtGui, QtWidgets

_OWN = "User parameter:BaseApp/Preferences/Mod/AutoCADFeel"
# command -> new shortcut; the originals are saved first and restored on uninstall
REBIND = {
    "Std_ToggleVisibility": "H, H",
    "Std_MacroStepOver": "Alt+F10",
    "Draft_ToggleDisplayMode": "T, W",
    "BIM_TogglePanels": "Ctrl+Shift+0",
}
# own actions: key -> (object name, text); F3/F7/F8 are skipped when commands.py already owns the key
ACTIONS = {
    "F3": ("ACADFeel_K_Osnap", "Draft_Snap_Lock"),
    "F7": ("ACADFeel_K_Grid", "Draft_ToggleGrid"),
    "F8": ("ACADFeel_K_Ortho", "Draft_Snap_Ortho"),
    "F10": ("ACADFeel_K_Polar", "Draft_Snap_Angle"),
    "F12": ("ACADFeel_K_CursorInput", None),
    "Ctrl+1": ("ACADFeel_K_PropertyView", None),
    "Ctrl+0": ("ACADFeel_K_CleanScreen", None),
}
OWNED_BY_COMMANDS = {"F3": "ACADFeel_Osnap", "F7": "ACADFeel_Grid", "F8": "ACADFeel_Ortho"}
_s = {"on": False, "actions": [], "filter": None, "slot": None, "pv": None, "clean": None, "log": []}


def note(msg):
    _s["log"].append(msg)
    FreeCAD.Console.PrintLog("AutoCADFeel keys: %s\n" % msg)


def _saved():
    raw = FreeCAD.ParamGet(_OWN).GetString("KeysSaved")
    return json.loads(raw) if raw else {}


def _put(saved):
    FreeCAD.ParamGet(_OWN).SetString("KeysSaved", json.dumps(saved))


def _shortcut_param():
    return FreeCAD.ParamGet("User parameter:BaseApp/Preferences/Shortcut")


def _has_param(name):
    return any(c[1] == name for c in _shortcut_param().GetContents() or [])


def rebind_available():
    """Rebind each REBIND command that is registered now (others are picked up when their workbench loads)."""
    saved = _saved()
    have = set(Gui.listCommands())
    for name, new in REBIND.items():
        if name in saved or name not in have:
            continue
        cmd = Gui.Command.get(name)
        saved[name] = {"sc": cmd.getShortcut(), "param": _shortcut_param().GetString(name) if _has_param(name) else None}
        _put(saved)
        cmd.setShortcut(new)
    return saved


def restore_shortcuts():
    saved = _saved()
    have = set(Gui.listCommands())
    for name in [n for n in saved if n in have]:
        old = saved.pop(name)
        cmd = Gui.Command.get(name)
        if old["param"] is None:
            cmd.resetShortcut()
        else:
            cmd.setShortcut(old["param"])
    if saved:
        _put(saved)
    else:
        FreeCAD.ParamGet(_OWN).RemString("KeysSaved")


def snapshot():
    """{command: shortcut} for every REBIND command that exists; used by tests to compare before/after."""
    have = set(Gui.listCommands())
    return {n: Gui.Command.get(n).getShortcut() for n in sorted(REBIND) if n in have}


def _run(cmd):
    from . import runner
    try:
        runner.run_command(cmd)
    except KeyError:
        note("%s is not available" % cmd)


def _toggle_property_view(mw):
    dock = mw.findChild(QtWidgets.QDockWidget, "Property view")
    if dock is not None:
        dock.setVisible(not dock.isVisible())
        return
    pv = next((w for w in mw.findChildren(QtWidgets.QWidget) if w.metaObject().className() == "Gui::PropertyView"), None)
    if pv is not None:
        pv.setVisible(not pv.isVisible())
        _s["pv"] = None if pv.isVisible() else pv


def property_view_visible(mw):
    dock = mw.findChild(QtWidgets.QDockWidget, "Property view")
    if dock is not None:
        return dock.isVisible()
    pv = next((w for w in mw.findChildren(QtWidgets.QWidget) if w.metaObject().className() == "Gui::PropertyView"), None)
    return pv is not None and pv.isVisible()


def _toggle_clean(mw):
    if _s["clean"]:
        for w in _s["clean"]:
            try:
                w.setVisible(True)
            except RuntimeError:
                pass
        _s["clean"] = None
        return
    hide = [d for d in mw.findChildren(QtWidgets.QDockWidget) if d.isVisible() and d.objectName() != "AutoCADFeelCommandLine"]
    hide += [t for t in mw.findChildren(QtWidgets.QToolBar) if t.isVisible() and mw.toolBarArea(t) != QtCore.Qt.NoToolBarArea]
    for w in hide:
        w.setVisible(False)
    _s["clean"] = hide


def clean_on():
    return bool(_s["clean"])


def _cursor_input(mw):
    from . import bootstrap
    cl = bootstrap.cmdline()
    if cl is not None:
        cl.say("Cursor input (F12) is not available in this FreeCAD; type values on the command line.")
    note("F12 cursor input: stub")


def _mk_action(mw, key, name, fn):
    act = QtGui.QAction(name, mw)
    act.setObjectName(name)
    act.setShortcut(QtGui.QKeySequence(key))
    act.setShortcutContext(QtCore.Qt.ApplicationShortcut)
    act.triggered.connect(lambda _c=False: fn())
    mw.addAction(act)
    _s["actions"].append(act)
    return act


def _in_view(w):
    while w is not None:
        if "View3DInventor" in w.metaObject().className():
            return True
        w = w.parentWidget()
    return False


class _Filter(QtCore.QObject):
    def eventFilter(self, obj, ev):
        t = ev.type()
        if t not in (QtCore.QEvent.KeyPress, QtCore.QEvent.ShortcutOverride):
            return False
        k = ev.key()
        from . import pan
        if k == QtCore.Qt.Key_Escape and pan.is_on():
            if t == QtCore.QEvent.ShortcutOverride:
                ev.accept()
                return False
            pan.exit_on_escape()
            return True
        if k == QtCore.Qt.Key_Space and ev.modifiers() == QtCore.Qt.NoModifier and isinstance(obj, QtWidgets.QWidget) and _in_view(obj):
            if t == QtCore.QEvent.ShortcutOverride:
                ev.accept()
                return False
            if not ev.isAutoRepeat():
                repeat_last()
            return True
        return False


def repeat_last():
    """Space in the 3D view: same as Enter on an empty command line."""
    from . import bootstrap
    cl = bootstrap.cmdline()
    if cl is not None:
        QtCore.QTimer.singleShot(0, lambda: cl.run(""))


def enabled():
    return _s["on"]


def install(mw=None):
    mw = mw or Gui.getMainWindow()
    if _s["on"]:
        return
    rebind_available()
    _s["slot"] = lambda _wb: rebind_available()
    mw.workbenchActivated.connect(_s["slot"])
    fns = {"F10": lambda: _run("Draft_Snap_Angle"), "F12": lambda: _cursor_input(mw),
           "Ctrl+1": lambda: _toggle_property_view(mw), "Ctrl+0": lambda: _toggle_clean(mw)}
    for key, (name, cmd) in ACTIONS.items():
        owner = OWNED_BY_COMMANDS.get(key)
        if owner and owner in Gui.listCommands():
            note("%s is provided by %s" % (key, owner))
            continue
        _mk_action(mw, key, name, fns.get(key) or (lambda c=cmd: _run(c)))
    from . import appfilter
    _s["filter"] = _Filter(mw)
    appfilter.add((QtCore.QEvent.KeyPress, QtCore.QEvent.ShortcutOverride), _s["filter"].eventFilter, first=True)
    _s["on"] = True
    _refresh_catalog()


def _refresh_catalog():
    # shortcuts changed: rebuild the command catalog on its next use, not now (start-up)
    from . import catalog
    catalog.invalidate()


def uninstall(mw=None):
    mw = mw or Gui.getMainWindow()
    if _s["slot"] is not None:
        try:
            mw.workbenchActivated.disconnect(_s["slot"])
        except Exception:
            pass
        _s["slot"] = None
    if _s["filter"] is not None:
        from . import appfilter
        appfilter.remove(_s["filter"].eventFilter)
        _s["filter"] = None
    for a in _s["actions"]:
        mw.removeAction(a)
        a.deleteLater()
    _s["actions"] = []
    if _s["clean"]:
        _toggle_clean(mw)
    if _s["pv"] is not None:
        _s["pv"].setVisible(True)
        _s["pv"] = None
    restore_shortcuts()
    _s["on"] = False
    _refresh_catalog()
