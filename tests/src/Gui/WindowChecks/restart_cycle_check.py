# Window checks that need a quit and a restart with the same private home.
# Run a phase with: FCGUI_HOME=<dir> RESULT=<file> CHECK=<name> PHASE=<a|b|...> lane_tools/fcgui.sh restart_cycle_check.py
# Phases ending in a normal quit save user.cfg; the last phase of a check logs PASS or FAIL.
import os, re, traceback
import FreeCAD as App, FreeCADGui as Gui
from PySide import QtCore, QtGui, QtWidgets

CHECK = os.environ["CHECK"]
PHASE = os.environ.get("PHASE", "a")
HOME = os.environ.get("FCGUI_HOME", "")
out = open(os.environ["RESULT"], "a")
mw = Gui.getMainWindow()


def log(*a):
    out.write(" ".join(str(x) for x in a) + "\n")
    out.flush()


def pump(ms=400):
    loop = QtCore.QEventLoop()
    QtCore.QTimer.singleShot(ms, loop.quit)
    loop.exec()


def _watchdog_fire():
    w = QtWidgets.QApplication.activeModalWidget()
    if w is not None:
        w.close()
    log("WATCHDOG: the phase ran longer than 120 s, quitting")
    os._exit(1)


_watchdog = QtCore.QTimer()
_watchdog.setSingleShot(True)
_watchdog.timeout.connect(_watchdog_fire)
_watchdog.start(120000)


def overlay_of(w):
    while w is not None and not w.inherits("Gui::OverlayTabWidget"):
        w = w.parentWidget()
    return w


def quit_saving():
    # a normal quit: the main window saves its settings and user.cfg is written
    out.close()
    QtCore.QTimer.singleShot(10000, lambda: os._exit(3))
    mw.close()


def quit_plain():
    mw.showMinimized()
    out.close()
    os._exit(0)


def stored(name):
    # a text parameter of BaseApp/MainWindow as user.cfg on disk has it
    cfg = open(os.path.join(HOME, "user.cfg"), encoding="utf-8").read()
    m = re.search(r'<FCText Name="%s">([^<]*)<' % name, cfg)
    return m.group(1) if m else None


def results(prefix):
    lines = open(os.environ["RESULT"]).read().splitlines()
    return [l for l in lines if l.startswith(prefix)]


def dock_width_a():
    # GH-18353: maximized window, a wide non-overlay dock, quit
    pump(1500)
    mw.showMaximized()
    pump(1500)
    docks = [
        d
        for d in mw.findChildren(QtWidgets.QDockWidget)
        if d.isVisible() and overlay_of(d) is None and not d.isFloating()
    ]
    side = (QtCore.Qt.LeftDockWidgetArea, QtCore.Qt.RightDockWidgetArea)
    d = next(x for x in docks if mw.dockWidgetArea(x) in side)
    mw.resizeDocks([d], [700], QtCore.Qt.Horizontal)
    pump(1500)
    log("GH-18353 a:", d.objectName(), d.width(), "window", mw.width(), mw.isMaximized())
    quit_saving()


def dock_width_b():
    # restart (the runner first sets a small stored Geometry, as X11 restores it): same width
    pump(3000)
    name, width = results("GH-18353 a:")[-1].split()[2:4]
    d = mw.findChild(QtWidgets.QDockWidget, name)
    got = d.width()
    # the start-up order before the fix: restore at the normal size, then maximize
    state = QtCore.QByteArray.fromBase64(QtCore.QByteArray(stored("MainWindowState").encode()))
    mw.showNormal()
    pump(1500)
    normal = mw.width()
    mw.restoreState(state)
    mw.showMaximized()
    pump(2000)
    old = d.width()
    ok = abs(got - int(width)) <= 2 and abs(old - int(width)) > 2
    log("GH-18353 saved", width, "restored", got, "normal window", normal, "old order", old)
    log("GH-18353", "PASS" if ok else "FAIL")
    quit_plain()


AREAS = {1: "left", 2: "right", 4: "top", 8: "bottom", 0: "none"}


def area_of(tb):
    a = mw.toolBarArea(tb)
    return AREAS.get(getattr(a, "value", a), str(a))


def toolbar_layout():
    # visible main-window toolbars as "area:row:name", rows and order from their geometry
    rows = {}
    for tb in mw.findChildren(QtWidgets.QToolBar):
        if tb.parentWidget() is mw and tb.isVisible() and not tb.isFloating():
            a = area_of(tb)
            line = tb.y() if a in ("top", "bottom") else tb.x()
            along = tb.x() if a in ("top", "bottom") else tb.y()
            rows.setdefault((a, line), []).append((along, tb.objectName()))
    res = []
    for a in ("top", "left", "right", "bottom"):
        lines = sorted(k[1] for k in rows if k[0] == a)
        for i, line in enumerate(lines):
            names = [n for _, n in sorted(rows[(a, line)])]
            if mw.layoutDirection() == QtCore.Qt.RightToLeft and a in ("top", "bottom"):
                names.reverse()
            res.append("%s%d: %s" % (a, i, ", ".join(names)))
    return " | ".join(res)


def toolbar(name):
    return next(t for t in mw.findChildren(QtWidgets.QToolBar) if t.objectName() == name)


def dropped(*names):
    # a toolbar dragged by the user ends with this signal (the Tux toolbar persistence saves on it)
    pump(500)
    for name in names:
        toolbar(name).topLevelChanged.emit(False)
    pump(1000)


def switch(wb):
    Gui.activateWorkbench(wb)
    pump(2500)


def layouts(tag):
    pump(2500)
    log("layout", tag, "start:", Gui.activeWorkbench().name(), toolbar_layout())
    for wb in ("PartWorkbench", "SketcherWorkbench", "PartDesignWorkbench"):
        switch(wb)
        log("layout", tag, wb + ":", toolbar_layout())


def layout_a():
    # toolbar layout of a fresh home in the start workbench and three others, then quit
    layouts("fresh")
    quit_saving()


def layout_b():
    # the same with the user.cfg that the first run left (MainWindowState, no stored placement)
    layouts("oldcfg")
    quit_plain()


GENERAL = "User parameter:BaseApp/Preferences/General"
T = QtCore.Qt


def toolbars_a():
    # GH-14525: move PartDesign toolbars to the left area and a Sketcher toolbar into
    # the first row, then make Part the start workbench and quit
    pump(2500)
    helper, dress = toolbar("Part Design Helper Features"), toolbar("Part Design Dress-Up Features")
    mw.addToolBar(T.LeftToolBarArea, helper)
    mw.addToolBarBreak(T.LeftToolBarArea)
    mw.addToolBar(T.LeftToolBarArea, dress)
    dropped(helper.objectName(), dress.objectName())
    log("toolbars PartDesign moved:", toolbar_layout())
    switch("SketcherWorkbench")
    mw.insertToolBar(toolbar("Edit"), toolbar("Sketcher"))
    dropped("Sketcher")
    switch("PartWorkbench")
    switch("SketcherWorkbench")
    log("toolbars Sketcher moved:", toolbar_layout())
    App.ParamGet(GENERAL).SetString("AutoloadModule", "PartWorkbench")
    quit_saving()


def toolbars_b():
    # a session that opens neither PartDesign nor Sketcher; Help goes to the status bar
    pump(2500)
    log("toolbars b start:", Gui.activeWorkbench().name(), toolbar_layout())
    App.ParamGet("User parameter:BaseApp/MainWindow/StatusBar").SetInt("Help", 0)
    quit_saving()


def toolbars_c():
    # next session: both workbenches get their toolbars back where they were left
    pump(2500)
    ok = Gui.activeWorkbench().name() == "PartWorkbench"
    for wb, tag in (("PartDesignWorkbench", "PartDesign"), ("SketcherWorkbench", "Sketcher")):
        switch(wb)
        want = results("toolbars %s moved:" % tag)[-1].split(": ", 1)[1].replace(", Help", "")
        got = toolbar_layout()
        log("toolbars c", tag, "kept" if got == want else "CHANGED", got)
        ok = ok and got == want
    help_ = toolbar("Help")
    in_status_bar = help_.parentWidget() is not mw and help_.isVisible()
    log("toolbars c Help in the status bar:", in_status_bar)
    log("GH-10177 GH-14525", "PASS" if ok and in_status_bar else "FAIL")
    quit_plain()


def locked_a():
    # GH-10177: a workbench opened after the start one keeps the order and row of its toolbars,
    # also with locked toolbars
    general = App.ParamGet(GENERAL)
    pump(2500)
    switch("PartWorkbench")
    mw.insertToolBar(toolbar("Solids"), toolbar("Boolean Tools"))
    dropped("Boolean Tools")
    log("locked Part moved:", toolbar_layout())
    switch("PartDesignWorkbench")
    general.SetBool("LockToolBars", not os.environ.get("NOLOCK"))
    quit_saving()


def locked_b():
    pump(2500)
    switch("PartWorkbench")
    want = results("locked Part moved:")[-1].split(": ", 1)[1]
    got = toolbar_layout()
    movable = [t.objectName() for t in mw.findChildren(QtWidgets.QToolBar) if t.isMovable()]
    log("locked b:", "kept" if got == want else "CHANGED", got, "movable:", movable)
    log("GH-10177 locked", "PASS" if got == want and not movable else "FAIL")
    quit_plain()


def rtl_a():
    # GH-7882: right-to-left start (-reverse); reorder top-row toolbars of the start workbench
    # and of Part, quit
    pump(2500)
    log("rtl direction:", mw.layoutDirection())
    mw.insertToolBar(toolbar("File"), toolbar("View"))
    mw.insertToolBar(
        toolbar("Part Design Helper Features"), toolbar("Part Design Dress-Up Features")
    )
    dropped("View", "Part Design Dress-Up Features")
    log("rtl PartDesign moved:", toolbar_layout())
    switch("PartWorkbench")
    mw.insertToolBar(toolbar("Solids"), toolbar("Boolean Tools"))
    dropped("Boolean Tools")
    log("rtl Part moved:", toolbar_layout())
    switch("PartDesignWorkbench")
    quit_saving()


def rtl_b():
    pump(2500)
    rtl = mw.layoutDirection() == T.RightToLeft
    got = toolbar_layout()
    ok = got == results("rtl PartDesign moved:")[-1].split(": ", 1)[1]
    log("rtl b PartDesign", "kept" if ok else "CHANGED", got)
    switch("PartWorkbench")
    got = toolbar_layout()
    ok2 = got == results("rtl Part moved:")[-1].split(": ", 1)[1]
    log("rtl b Part", "kept" if ok2 else "CHANGED", got)
    log("GH-7882", "PASS" if rtl and ok and ok2 else "FAIL")
    quit_plain()


try:
    globals()["%s_%s" % (CHECK, PHASE)]()
except Exception:
    log(CHECK, PHASE, "ERROR", traceback.format_exc().replace("\n", " | "))
    quit_plain()
