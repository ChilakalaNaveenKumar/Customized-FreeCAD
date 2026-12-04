"""Select Previous: remembers the last non-empty selection set per document."""
import FreeCAD

_last = {}
_before = {}
_attached = {"on": False}


def record(doc, names):
    """Store a selection set; empty sets and repeats are ignored."""
    names = list(names)
    if not names or names == _last.get(doc):
        return
    if doc in _last:
        _before[doc] = _last[doc]
    _last[doc] = names


def previous(doc, current=()):
    """Names to reselect: the last set, or the one before when that is already selected."""
    cur = sorted(current)
    for pool in (_last, _before):
        names = pool.get(doc)
        if names and sorted(names) != cur:
            return list(names)
    return []


def clear():
    _last.clear()
    _before.clear()


def snapshot():
    import FreeCADGui as Gui
    doc = FreeCAD.ActiveDocument
    if doc is not None:
        record(doc.Name, [o.Name for o in Gui.Selection.getSelection(doc.Name)])


def restore():
    """Reselect the previous set in the active document; returns the names selected."""
    import FreeCADGui as Gui
    doc = FreeCAD.ActiveDocument
    if doc is None:
        return []
    current = [o.Name for o in Gui.Selection.getSelection(doc.Name)]
    names = [n for n in previous(doc.Name, current) if doc.getObject(n) is not None]
    if names:
        Gui.Selection.clearSelection()
        for n in names:
            Gui.Selection.addSelection(doc.Name, n)
    return names


_due = {"on": False}


def _snap_once():
    _due["on"] = False
    snapshot()


class _Observer:
    def _poke(self, *a):
        # one snapshot per burst: selecting 500 objects is 500 notifications, not 500 full re-reads
        if not _due["on"]:
            _due["on"] = True
            from PySide import QtCore
            QtCore.QTimer.singleShot(0, _snap_once)

    addSelection = removeSelection = setSelection = clearSelection = _poke


_obs = _Observer()


def attach():
    if not _attached["on"]:
        import FreeCADGui as Gui
        Gui.Selection.addObserver(_obs)
        _attached["on"] = True
