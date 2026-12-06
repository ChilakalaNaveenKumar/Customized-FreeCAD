"""One application event filter for the whole add-on, installed only while a handler needs it.

Handlers register per event type; every other event (paint, mouse move, timers...) returns at the first line."""
from PySide import QtCore, QtWidgets

_handlers = {}  # QEvent.Type -> [fn(obj, ev) -> bool]
_s = {"filter": None}


class _Filter(QtCore.QObject):
    def eventFilter(self, obj, ev):
        fns = _handlers.get(ev.type())
        if fns:
            for fn in fns:
                if fn(obj, ev):
                    return True
        return False


def add(types, fn, first=False):
    for t in types:
        lst = _handlers.setdefault(t, [])
        if fn not in lst:
            lst.insert(0, fn) if first else lst.append(fn)
    if _s["filter"] is None:
        _s["filter"] = _Filter()
        QtWidgets.QApplication.instance().installEventFilter(_s["filter"])


def remove(fn):
    for t in list(_handlers):
        if fn in _handlers[t]:
            _handlers[t].remove(fn)
        if not _handlers[t]:
            del _handlers[t]
    if not _handlers and _s["filter"] is not None:
        QtWidgets.QApplication.instance().removeEventFilter(_s["filter"])
        _s["filter"] = None
