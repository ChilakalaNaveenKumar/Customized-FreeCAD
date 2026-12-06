"""Event hub: idle = no work. A short tick runs only while a command or task dialog is active.

Kicks come from FreeCAD's task view (taskUpdate), command actions, workbench switches, view clicks and the
command line. Subscribers get tick(busy); the tick stops itself once FreeCAD has been idle for IDLE_TICKS."""
import FreeCAD
import FreeCADGui as Gui
from PySide import QtCore, QtWidgets

INTERVAL = 200
IDLE_TICKS = 8  # ~1.6 s after the last busy tick: covers the ribbon's finish linger and chained LINE/WALL restarts
_s = {"timer": None, "subs": [], "idle": 0, "views": [], "installed": False, "now": False}


def subscribe(fn):
    if fn not in _s["subs"]:
        _s["subs"].append(fn)


def unsubscribe(fn):
    if fn in _s["subs"]:
        _s["subs"].remove(fn)


def busy():
    try:
        if Gui.Control.activeDialog():
            return True
    except Exception:
        pass
    if getattr(FreeCAD, "activeDraftCommand", None) is not None:
        return True
    bar = getattr(Gui, "draftToolBar", None)
    try:
        if bar is not None and (getattr(bar, "sourceCmd", None) or getattr(bar, "pointcallback", None)):
            return True
    except RuntimeError:
        pass
    try:
        gd = Gui.ActiveDocument
        return gd is not None and gd.getInEdit() is not None
    except Exception:
        return False


def running():
    t = _s["timer"]
    return t is not None and t.isActive()


def kick(*_a):
    """Something happened that may start, change or end a command: tick now and keep ticking while busy."""
    t = _s["timer"]
    if t is None:
        t = _s["timer"] = QtCore.QTimer(interval=INTERVAL, timeout=_tick)
    _s["idle"] = 0
    if not t.isActive():
        t.start()
    if not _s["now"]:
        _s["now"] = True
        QtCore.QTimer.singleShot(0, _tick_now)


def _tick_now():
    _s["now"] = False
    _tick()


def _tick():
    b = busy()
    for fn in list(_s["subs"]):
        try:
            fn(b)
        except Exception as e:
            FreeCAD.Console.PrintLog("AutoCADFeel pulse: %s\n" % e)
    if b:
        _s["idle"] = 0
        return
    _s["idle"] += 1
    if _s["idle"] >= IDLE_TICKS and _s["timer"] is not None:
        _s["timer"].stop()


def _task_views(mw):
    return [w for w in mw.findChildren(QtWidgets.QWidget) if w.metaObject().className() == "Gui::TaskView::TaskView"]


def tasks_docks():
    """Cached Tasks dock(s) (refreshed on install and every workbench switch); None when not known yet."""
    out = []
    for d in _s.get("docks") or []:
        try:
            d.objectName()
            out.append(d)
        except RuntimeError:
            return None
    return out or None


def task_views():
    """Live task views already found (empty until install has run)."""
    out = []
    for v in _s["views"]:
        try:
            v.objectName()
            out.append(v)
        except RuntimeError:
            pass
    return out


def watch_task_views(mw=None):
    """Connect every task view's taskUpdate (dialog shown, watcher changed); FreeCAD may create one later."""
    mw = mw or Gui.getMainWindow()
    alive = []
    for v in _s["views"]:
        try:
            v.objectName()
            alive.append(v)
        except RuntimeError:
            pass
    _s["views"] = alive
    for tv in _task_views(mw):
        if any(tv is v for v in alive):
            continue
        try:
            QtCore.QObject.connect(tv, QtCore.SIGNAL("taskUpdate()"), kick)
        except Exception as e:
            FreeCAD.Console.PrintLog("AutoCADFeel pulse: taskUpdate not connectable (%s)\n" % e)
        _s["views"].append(tv)
    _s["docks"] = [d for d in mw.findChildren(QtWidgets.QDockWidget) if d.windowTitle() == "Tasks"]
    for d in _s["docks"]:
        # FreeCAD re-showing an empty Tasks dock wakes the tick, which hides it again when nothing needs it
        if d.windowTitle() == "Tasks" and not d.property("acadKick"):
            d.setProperty("acadKick", True)
            d.visibilityChanged.connect(kick)


def hook_actions(mw=None):
    """Any command action (menu, toolbar, shortcut) records its name for the prompt and kicks the tick."""
    mw = mw or Gui.getMainWindow()
    from . import runner
    names = set(Gui.listCommands())
    for a in mw.findChildren(QtWidgets.QAction) if hasattr(QtWidgets, "QAction") else mw.findChildren(__import__("PySide").QtGui.QAction):
        n = a.objectName()
        if n in names and not a.property("acadHook"):
            a.setProperty("acadHook", True)
            a.triggered.connect(lambda _=False, c=n: (runner.note_command(c), kick()))


def _on_workbench(_wb=None):
    mw = Gui.getMainWindow()
    QtCore.QTimer.singleShot(0, lambda: (hook_actions(mw), watch_task_views(mw), kick()))


def install(mw=None):
    if _s["installed"]:
        return
    mw = mw or Gui.getMainWindow()
    _s["installed"] = True
    mw.workbenchActivated.connect(_on_workbench)
    hook_actions(mw)
    watch_task_views(mw)
    kick()
