"""Start-up wiring: command registration, dock, menu, saved toggles."""
from PySide import QtCore, QtGui, QtWidgets

import FreeCADGui as Gui

from . import commands, state, viewhook

_ui = {"cmdline": None}
MENU_ORDER = ["ACADFeel_Apply", "ACADFeel_Restore", "ACADFeel_ToggleRibbon", "ACADFeel_ToggleSelect", None,
              "ACADFeel_FocusCommandLine", "ACADFeel_Search", "ACADFeel_Pan", "ACADFeel_Orbit", "ACADFeel_Cycle",
              "ACADFeel_SelectPrevious", None, "ACADFeel_Osnap", "ACADFeel_Grid", "ACADFeel_Ortho"]
MENU_ORDER_TOOLS = [c for c in MENU_ORDER if c]


def focus_cmdline():
    if _ui["cmdline"] is not None:
        _ui["cmdline"].focus()


def cmdline():
    return _ui["cmdline"]


def _build_menu(mw):
    menu = QtWidgets.QMenu("AutoCAD", mw)
    menu.setObjectName("AutoCADFeelMenu")
    for name in MENU_ORDER:
        if name is None:
            menu.addSeparator()
            continue
        cls = commands.COMMANDS[name]
        act = QtGui.QAction(cls.menu, mw)
        act.setObjectName(name)
        if cls.accel:
            act.setShortcut(QtGui.QKeySequence(cls.accel))
            act.setShortcutContext(QtCore.Qt.ApplicationShortcut)
        act.triggered.connect(lambda _c=False, n=name: Gui.runCommand(n))
        if name == "ACADFeel_ToggleSelect":
            act.setCheckable(True)
            menu.aboutToShow.connect(lambda a=act: a.setChecked(viewhook.enabled()))
        mw.addAction(act)
        menu.addAction(act)
    help_act = [a for a in mw.menuBar().actions() if "elp" in a.text()]
    if help_act:
        mw.menuBar().insertMenu(help_act[-1], menu)
    else:
        mw.menuBar().addMenu(menu)


def start():
    mw = Gui.getMainWindow()
    if mw is None or mw.findChild(QtWidgets.QDockWidget, "AutoCADFeelCommandLine"):
        return
    from .cmdline import CommandLine
    dock = CommandLine(mw)
    mw.addDockWidget(QtCore.Qt.BottomDockWidgetArea, dock)
    _ui["cmdline"] = dock
    _build_menu(mw)
    viewhook.watch_views()
    if state.get("WindowSelect"):
        viewhook.set_enabled(True)
    from . import ribbon, prefs, keys, statusbar
    ribbon.restore(mw)
    if prefs.is_active():
        keys.install(mw)
        statusbar.install(mw)


def register():
    commands.register()
    QtCore.QTimer.singleShot(1500, start)
