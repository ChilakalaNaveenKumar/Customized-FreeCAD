"""Coin + Qt hooks on 3D views: box select (Ctrl adds, Shift removes), pan/orbit tools, cycling."""
import FreeCAD
import FreeCADGui as Gui
from PySide import QtCore, QtGui, QtWidgets

from . import orbit, overlay, pan, runner, selection, selhistory, state

DRAG_PX = 5
_hooks = {}
_enabled = {"on": False}
DEBUG = {"events": 0, "error": ""}
CYCLE_CMD = "Std_ClarifySelection"


def enabled():
    return _enabled["on"]


def set_enabled(flag):
    _enabled["on"] = bool(flag)
    if flag:
        install_active()


def selection_count():
    try:
        return len(Gui.Selection.getSelection())
    except Exception:
        return 0


def pick_add():
    return state.get("PickAdd", False)


def _view_widgets():
    mw = Gui.getMainWindow()
    return [w for w in mw.findChildren(QtWidgets.QWidget) if w.metaObject().className() == "Gui::View3DInventorViewer"]


def set_cursor(cursor):
    for w in _view_widgets():
        w.setCursor(cursor) if cursor is not None else w.unsetCursor()


def _busy():
    if runner.active_draft_command() is not None or Gui.Control.activeDialog():
        return True
    gdoc = Gui.ActiveDocument
    return gdoc is not None and gdoc.getInEdit() is not None


def cycle():
    """Clarify Selection at the cursor (AutoCAD selection cycling)."""
    if CYCLE_CMD in Gui.listCommands():
        Gui.runCommand(CYCLE_CMD)


def tool():
    return "pan" if pan.is_on() else "orbit" if orbit.is_on() else None


def op_for(shift, ctrl):
    """Selection edit for the modifier state: Shift removes, Ctrl (or PickAdd) adds, else replace."""
    if shift and not ctrl:
        return "remove"
    return "add" if ctrl or pick_add() else "replace"


_E = QtCore.QEvent
_KEYS = frozenset((_E.KeyPress, _E.ShortcutOverride))
_MOUSE = frozenset((_E.MouseButtonPress, _E.MouseButtonRelease, _E.MouseMove))


class _Filter(QtCore.QObject):
    """Qt-level filter: takes modifier/tool presses before FreeCAD's own click selection sees them."""

    def __init__(self, hook):
        super().__init__()
        self.hook, self.manual, self.replay_mods, self.replaying, self.press = hook, False, None, False, None

    def eventFilter(self, obj, e):
        t = e.type()  # paints, hovers, timers...: out at once
        if t not in _MOUSE and t not in _KEYS:
            return False
        if t == _E.MouseMove and not self.manual:
            return False
        if t == _E.MouseButtonRelease:
            from . import pulse
            pulse.kick()  # a click in the view may move a running command on (new prompt)
        try:
            return self._filter(obj, e)
        except Exception:
            import traceback
            DEBUG["error"] = traceback.format_exc()
            FreeCAD.Console.PrintError(DEBUG["error"])
            return False

    def _replay(self, obj, e, mods):
        """Re-send a swallowed click to FreeCAD (as Ctrl+click) so its own selection runs."""
        Q, E = QtCore.Qt, QtCore.QEvent
        pos, gpos = e.position(), e.globalPosition()
        self.replaying = True
        try:
            for t, btns in ((E.MouseButtonPress, Q.LeftButton), (E.MouseButtonRelease, Q.NoButton)):
                QtWidgets.QApplication.sendEvent(obj, QtGui.QMouseEvent(t, pos, gpos, Q.LeftButton, btns, mods))
        finally:
            self.replaying = False

    def _filter(self, obj, e):
        t, E, Q = e.type(), QtCore.QEvent, QtCore.Qt
        if t in (E.KeyPress, E.ShortcutOverride):
            mods = e.modifiers()
            if e.key() == Q.Key_Escape and (orbit.is_on() or pan.is_on()):
                if t == E.ShortcutOverride:
                    e.accept()
                    return True
                orbit.set_on(False)
                pan.set_on(False)
                return True
            if e.key() == Q.Key_Space and mods & Q.ShiftModifier and not mods & (Q.ControlModifier | Q.AltModifier | Q.MetaModifier):
                if t == E.KeyPress:
                    cycle()
                e.accept()
                return True
            return False
        if self.replaying or t not in (E.MouseButtonPress, E.MouseButtonRelease, E.MouseMove):
            return False
        h = self.hook
        if self.manual:
            pos = h.coin_pos(obj, e)
            if t == E.MouseMove:
                h.move(pos)
                return True
            if t == E.MouseButtonRelease and e.button() == Q.LeftButton:
                self.manual = False
                clicked = h.release(pos, True)
                if clicked == "add":
                    self._replay(obj, e, self.replay_mods)
                return True
            return False
        if t != E.MouseButtonPress or e.button() != Q.LeftButton or e.modifiers() & Q.AltModifier:
            return False
        mods, name = e.modifiers(), tool()
        shift, ctrl = bool(mods & Q.ShiftModifier), bool(mods & Q.ControlModifier)
        if name:
            self.manual = h.begin(h.coin_pos(obj, e), name, "replace", True)
        elif _enabled["on"] and not _busy() and (shift or ctrl or pick_add()):
            op = op_for(shift, ctrl)
            self.replay_mods = mods | Q.ControlModifier
            self.manual = h.begin(h.coin_pos(obj, e), "select", op, True)
        return self.manual


class ViewHook:
    def __init__(self, view):
        from pivy import coin
        self.coin = coin
        self.view = view
        self.start = None
        self.dragging = False
        self.mode = self.op = None
        self.manual = False
        self.pivot = None
        self.saved_sel = None
        self.last = None
        self._want = None
        self.overlay = overlay.Overlay(view, on_lost=self._lost)
        self.filter = _Filter(self)
        self.widgets = []
        self.attach_widgets()
        self._cb = self.on_event
        view.addEventCallbackPivy(coin.SoMouseButtonEvent.getClassTypeId(), self._cb)
        # mouse moves reach Python only during a drag this hook started (box select, pan/orbit tool)
        self._moves = self._loc_on = False

    def _want_moves(self, on):
        if on != self._moves:
            self._moves = on
            QtCore.QTimer.singleShot(0, self._sync_moves)  # never change Coin's callback list mid-dispatch

    def _sync_moves(self):
        t = self.coin.SoLocation2Event.getClassTypeId()
        try:
            if self._moves and not self._loc_on:
                self.view.addEventCallbackPivy(t, self._cb)
                self._loc_on = True
            elif not self._moves and self._loc_on:
                self.view.removeEventCallbackPivy(t, self._cb)
                self._loc_on = False
        except Exception:
            pass

    def attach_widgets(self):
        # the view's Qt widgets may not exist yet (e.g. Start page in front at install time)
        alive = []
        for w in self.widgets:
            try:
                w.objectName()
                alive.append(w)
            except RuntimeError:
                pass
        self.widgets = alive
        for w in _active_widgets():
            if all(w is not x for x in self.widgets):
                w.installEventFilter(self.filter)
                self.widgets.append(w)

    def remove(self):
        c = self.coin
        for t in (c.SoMouseButtonEvent,) + ((c.SoLocation2Event,) if self._loc_on else ()):
            try:
                self.view.removeEventCallbackPivy(t.getClassTypeId(), self._cb)
            except Exception:
                pass
        self._moves = self._loc_on = False
        for w in self.widgets:
            try:
                w.removeEventFilter(self.filter)
            except Exception:
                pass
        self.overlay.hide()

    def coin_pos(self, widget, e):
        """Qt event position -> Coin viewport pixels (device pixels, origin bottom-left)."""
        dpr = widget.devicePixelRatioF()
        h = self.view.getSize()[1]
        p = e.position()
        return (p.x() * dpr, h - p.y() * dpr)

    def on_event(self, info):
        try:
            self._on_event(info)
        except Exception:
            import traceback
            DEBUG["error"] = traceback.format_exc()
            FreeCAD.Console.PrintError(DEBUG["error"])

    def _on_event(self, info):
        DEBUG["events"] += 1
        ev = info.getEvent()
        pos = tuple(ev.getPosition().getValue())
        if isinstance(ev, self.coin.SoMouseButtonEvent):
            if ev.getButton() != self.coin.SoMouseButtonEvent.BUTTON1 or self.manual:
                return
            if ev.getState() == self.coin.SoButtonEvent.DOWN:
                self.press(pos, ev)
            else:
                self.release(pos, False)
        elif self.start is not None and not self.manual:
            self.move(pos)

    def _lost(self):
        """The drag ended where this hook never heard the release: forget it, select nothing."""
        self.start = self.mode = None
        self.dragging = self.manual = False
        self._want = None
        self._want_moves(False)

    def _draw(self):
        if self._want is not None:
            self.overlay.show(*self._want)

    def press(self, pos, ev):
        name = tool()
        if name:
            self.begin(pos, name, "replace", False)
        elif _enabled["on"] and not _busy() and not ev.wasAltDown():
            self.begin(pos, "select", op_for(ev.wasShiftDown(), ev.wasCtrlDown()), False)
        else:
            self.start = self.mode = None

    def begin(self, pos, mode, op, manual):
        self.start, self.dragging, self.last = pos, False, pos
        self.mode, self.op, self.manual = mode, op, manual
        self.pivot = orbit.pivot(self.view) if mode == "orbit" else None
        self.saved_sel = None
        if mode in ("pan", "orbit") and not manual:
            self.saved_sel = [(o.Document.Name, o.Name) for o in Gui.Selection.getSelection()]
        if not manual:
            self._want_moves(True)
        return True

    def move(self, pos):
        if self.start is None:
            return
        if self.mode in ("pan", "orbit"):
            dx, dy = pos[0] - self.last[0], pos[1] - self.last[1]
            if self.mode == "pan":
                pan.pan_camera(self.view, dx, dy)
            else:
                orbit.orbit_camera(self.view, dx, dy, self.pivot)
            self.last = pos
            self.dragging = True
            return
        if not self.dragging and max(abs(pos[0] - self.start[0]), abs(pos[1] - self.start[1])) < DRAG_PX:
            return
        self.dragging = True
        self._want = (self.start, pos, pos[0] < self.start[0])
        QtCore.QTimer.singleShot(0, self._draw)

    def release(self, pos, manual):
        start, mode, op, dragging, saved = self.start, self.mode, self.op, self.dragging, self.saved_sel
        self.start = self.mode = None
        self.manual = False
        self._want = None
        self._want_moves(False)
        QtCore.QTimer.singleShot(0, self.overlay.hide)
        if start is None:
            return
        if not dragging:
            if manual and mode == "select" and op == "remove":
                QtCore.QTimer.singleShot(0, lambda: selection.remove_at(self.view, pos))
            return op if manual and mode == "select" else None
        if mode in ("pan", "orbit"):
            if not manual:
                QtCore.QTimer.singleShot(0, lambda: _restore_selection(saved))
        elif mode == "select":
            QtCore.QTimer.singleShot(0, lambda: selection.pick(self.view, start, pos, add=op == "add", remove=op == "remove"))


def _restore_selection(saved):
    Gui.Selection.clearSelection()
    for doc, name in saved or []:
        Gui.Selection.addSelection(doc, name)


def _active_widgets():
    area = Gui.getMainWindow().findChild(QtWidgets.QMdiArea)
    sub = area.activeSubWindow() if area is not None else None
    root = sub if sub is not None else Gui.getMainWindow()
    out = []
    for w in root.findChildren(QtWidgets.QWidget):
        if w.metaObject().className() == "Gui::View3DInventorViewer":
            out.append(w)
            vp = w.viewport() if hasattr(w, "viewport") else None
            if vp is not None and vp is not w:
                out.append(vp)
    return out


def install_active():
    gdoc = Gui.ActiveDocument
    if gdoc is None:
        return
    view = gdoc.ActiveView
    if view is None or not hasattr(view, "addEventCallbackPivy"):
        return
    key = gdoc.Document.Name
    old = _hooks.get(key)
    if old is not None:
        try:
            old.view.getSize()
            old.attach_widgets()
            return
        except Exception:
            pass
    _hooks[key] = ViewHook(view)


def remove_all():
    for h in _hooks.values():
        h.remove()
    _hooks.clear()


def watch_views():
    selhistory.attach()
    install_active()
    area = Gui.getMainWindow().findChild(QtWidgets.QMdiArea)
    if area is not None:
        area.subWindowActivated.connect(lambda _w: QtCore.QTimer.singleShot(200, install_active))
