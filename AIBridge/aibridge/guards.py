"""Keep FreeCAD's C++ quantity fields from aborting the app on a unit typo (upstream #34752).

Gui::InputField parses its text on focus-out / Enter; '1 metre' or '1 m 5 s' throws inside C++ and FreeCAD aborts.
We check the text first (Draft's safe parser) and put the last good value back if it would crash."""
import FreeCAD
from PySide import QtCore, QtWidgets

_FIELDS = ("Gui::InputField", "Gui::QuantitySpinBox")
_filter = None


def _field(obj):
    """The quantity widget for obj (the field itself or the line edit inside a QuantitySpinBox), else None."""
    if not isinstance(obj, QtWidgets.QWidget):
        return None
    for w in (obj, obj.parentWidget()):
        if w is not None and w.metaObject().className() in _FIELDS:
            return w
    return None


def _edit(w):
    return w if isinstance(w, QtWidgets.QLineEdit) else w.findChild(QtWidgets.QLineEdit)


def _unsafe(text):
    try:
        from draftutils.units import check_quantity_string
    except Exception:
        return None
    try:
        check_quantity_string(text)
        return None
    except ValueError as e:
        return str(e)


class _Guard(QtCore.QObject):
    def eventFilter(self, obj, ev):
        t = ev.type()
        if t not in (QtCore.QEvent.FocusIn, QtCore.QEvent.FocusOut, QtCore.QEvent.KeyPress):
            return False
        if t == QtCore.QEvent.KeyPress and ev.key() not in (QtCore.Qt.Key_Return, QtCore.Qt.Key_Enter):
            return False
        w = _field(obj)
        e = _edit(w) if w is not None else None
        if e is None:
            return False
        if t == QtCore.QEvent.FocusIn:
            if not _unsafe(e.text()):
                w.setProperty("_aib_good", e.text())
            return False
        why = _unsafe(e.text())
        if why:
            good = w.property("_aib_good") or ""
            e.setText(good)  # the C++ parser would abort FreeCAD on this text
            FreeCAD.Console.PrintWarning("Not a valid value (%s); kept %s\n" % (why, good or "the previous value"))
        elif t == QtCore.QEvent.FocusOut:
            w.setProperty("_aib_good", e.text())
        return False


def install():
    global _filter
    if _filter is None:
        _filter = _Guard()
        QtWidgets.QApplication.instance().installEventFilter(_filter)
