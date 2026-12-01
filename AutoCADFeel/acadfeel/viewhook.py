"""Coin event callbacks on 3D views: window/crossing drag-select and hand-tool pan."""
import FreeCAD
import FreeCADGui as Gui
from PySide import QtCore, QtWidgets

from . import overlay, pan, runner, selection

DRAG_PX = 5
_hooks = {}
_enabled = {"on": False}
DEBUG = {"events": 0, "error": ""}


def enabled():
    return _enabled["on"]


def set_enabled(flag):
    _enabled["on"] = bool(flag)
    if flag:
        install_active()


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


class ViewHook:
    def __init__(self, view):
        from pivy import coin
        self.coin = coin
        self.view = view
        self.start = None
        self.dragging = False
        self.mode = None
        self.saved_sel = None
        self.last = None
        self._want = None
        self.overlay = overlay.Overlay(view)
        self._cb = self.on_event
        view.addEventCallbackPivy(coin.SoMouseButtonEvent.getClassTypeId(), self._cb)
        view.addEventCallbackPivy(coin.SoLocation2Event.getClassTypeId(), self._cb)

    def remove(self):
        c = self.coin
        for t in (c.SoMouseButtonEvent, c.SoLocation2Event):
            try:
                self.view.removeEventCallbackPivy(t.getClassTypeId(), self._cb)
            except Exception:
                pass
        self.overlay.hide()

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
            if ev.getButton() != self.coin.SoMouseButtonEvent.BUTTON1:
                return
            if ev.getState() == self.coin.SoButtonEvent.DOWN:
                self.press(pos, ev)
            else:
                self.release(pos, ev)
        elif self.start is not None:
            self.move(pos)

    def _draw(self):
        if self._want is not None:
            self.overlay.show(*self._want)

    def press(self, pos, ev):
        self.start, self.dragging, self.last = pos, False, pos
        self.shift = bool(ev.wasShiftDown() or ev.wasCtrlDown())
        if pan.is_on():
            self.mode = "pan"
            self.saved_sel = [(o.Document.Name, o.Name) for o in Gui.Selection.getSelection()]
        elif _enabled["on"] and not _busy() and not ev.wasAltDown():
            self.mode = "select"
        else:
            self.mode = None
            self.start = None

    def move(self, pos):
        if self.mode == "pan":
            pan.pan_camera(self.view, pos[0] - self.last[0], pos[1] - self.last[1])
            self.last = pos
            self.dragging = True
            return
        if not self.dragging and max(abs(pos[0] - self.start[0]), abs(pos[1] - self.start[1])) < DRAG_PX:
            return
        self.dragging = True
        self._want = (self.start, pos, pos[0] < self.start[0])
        QtCore.QTimer.singleShot(0, self._draw)

    def release(self, pos, ev):
        start, mode, dragging, shift, saved = self.start, self.mode, self.dragging, self.shift, self.saved_sel
        self.start = self.mode = None
        self._want = None
        QtCore.QTimer.singleShot(0, self.overlay.hide)
        if not dragging or start is None:
            return
        if mode == "pan":
            QtCore.QTimer.singleShot(0, lambda: _restore_selection(saved))
        elif mode == "select":
            QtCore.QTimer.singleShot(0, lambda: selection.pick(self.view, start, pos, add=shift))


def _restore_selection(saved):
    Gui.Selection.clearSelection()
    for doc, name in saved or []:
        Gui.Selection.addSelection(doc, name)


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
            return
        except Exception:
            pass
    _hooks[key] = ViewHook(view)


def remove_all():
    for h in _hooks.values():
        h.remove()
    _hooks.clear()


def watch_views():
    area = Gui.getMainWindow().findChild(QtWidgets.QMdiArea)
    if area is not None:
        area.subWindowActivated.connect(lambda _w: QtCore.QTimer.singleShot(200, install_active))
