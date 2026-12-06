"""Fixed Finish | Cancel | Apply group; follows the active task dialog."""
import time

import FreeCAD
import FreeCADGui as Gui
from PySide import QtCore, QtWidgets

LINGER = 1.2
_OK = (QtWidgets.QDialogButtonBox.Ok, QtWidgets.QDialogButtonBox.Close, QtWidgets.QDialogButtonBox.Yes)


def _task_boxes(mw):
    # task dialogs put their buttons in a task view: search those, not the whole window (runs on every pulse tick)
    from .. import pulse
    roots = pulse.task_views() or [mw]
    return [b for r in roots for b in r.findChildren(QtWidgets.QDialogButtonBox) if b.isVisible()
            and b.window() is mw]


def _find(mw, roles):
    for box in _task_boxes(mw):
        for r in roles:
            btn = box.button(r)
            if btn is not None and btn.isEnabled():
                return btn
    return None


def active():
    try:
        return bool(Gui.Control.activeDialog()) or getattr(FreeCAD, "activeDraftCommand", None) is not None
    except Exception:
        return False


def _draft_call(name):
    bar = getattr(Gui, "draftToolBar", None)
    fn = getattr(bar, name, None)
    if fn:
        fn()
        return True
    return False


def finish(mw):
    # same path as Enter in the command line: Draft/BIM tools must end via draftToolBar.finish()
    from .. import prompts
    if prompts.finish():
        return None
    btn = _find(mw, _OK)
    if btn:
        return btn.click()
    dlg = Gui.Control.activeTaskDialog()
    if dlg is not None and hasattr(dlg, "accept"):
        return dlg.accept()
    cmd = getattr(FreeCAD, "activeDraftCommand", None)
    if cmd is not None and hasattr(cmd, "finish"):
        return cmd.finish()
    _draft_call("validatePoint") if False else _draft_call("escape")


def cancel(mw):
    # point-picking tools (Draft, BIM walls...) end cleanly only through Draft's own escape
    bar = getattr(Gui, "draftToolBar", None)
    if bar is not None and (getattr(bar, "sourceCmd", None) or getattr(bar, "pointcallback", None)):
        bar.escape()
        if not Gui.Control.activeDialog():
            return None
    btn = _find(mw, (QtWidgets.QDialogButtonBox.Cancel,))
    if btn:
        return btn.click()
    dlg = Gui.Control.activeTaskDialog()
    if dlg is not None and hasattr(dlg, "reject"):
        return dlg.reject()
    if not _draft_call("escape"):
        cmd = getattr(FreeCAD, "activeDraftCommand", None)
        if cmd is not None and hasattr(cmd, "finish"):
            cmd.finish()


def apply(mw):
    btn = _find(mw, (QtWidgets.QDialogButtonBox.Apply,))
    if btn:
        return btn.click()
    dlg = Gui.Control.activeTaskDialog()
    if dlg is not None and hasattr(dlg, "clicked"):
        try:
            dlg.clicked(QtWidgets.QDialogButtonBox.Apply)
        except Exception:
            pass


class State:
    """Polled enable state with a short linger after a task ends."""

    def __init__(self, mw):
        self.mw, self.last = mw, 0.0

    def enabled(self):
        if active():
            self.last = time.time()
            return True
        return time.time() - self.last < LINGER

    def can_apply(self):
        return active() and (_find(self.mw, (QtWidgets.QDialogButtonBox.Apply,)) is not None)
