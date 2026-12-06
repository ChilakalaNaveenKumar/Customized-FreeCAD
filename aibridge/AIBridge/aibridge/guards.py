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


def _focus(old, new):
    # filter only the quantity field that has focus (not every event of the app); it sees that field's
    # Enter and focus-out, which is where the C++ parser runs
    for w in (new,):
        f = _field(w)
        if f is None:
            continue
        e = _edit(f)
        for x in (w, e):
            if x is not None and not x.property("_aib_guard"):
                x.setProperty("_aib_guard", True)
                x.installEventFilter(_filter)
        if e is not None and not _unsafe(e.text()):
            f.setProperty("_aib_good", e.text())


def install():
    global _filter
    if _filter is None:
        _filter = _Guard()
        app = QtWidgets.QApplication.instance()
        app.focusChanged.connect(_focus)
        f = app.focusWidget()
        if f is not None:
            _focus(None, f)


# ------------------------------------------------------------------ BIM's IFC observer
# On a model with no IFC project, deleting an object or removing a property made BIM import IfcOpenShell just to learn
# that (3 s of import that holds Python's lock, ~9 s cold). Answer that question without the import; IFC models
# (IfcOpenShell already loaded) go straight to BIM's own code.
_IFC_PROJ = ("IfcProject", "IfcProjectLibrary")


def _no_ifc_project(obj):
    """Same answer as nativeifc.ifc_tools.get_project(obj) is None, for a document object."""
    if hasattr(obj, "IfcFilePath") or hasattr(getattr(obj, "Document", None), "IfcFilePath"):
        return False
    if getattr(obj, "Class", None) in _IFC_PROJ:
        return False
    return not any(getattr(p, "Class", None) in _IFC_PROJ for p in getattr(obj, "InListRecursive", None) or ())


def install_ifc_guard():
    import sys
    try:
        from nativeifc import ifc_observer as m
    except Exception:
        return False
    cls = m.ifc_observer
    if getattr(cls, "_aib_guarded", False):
        return True
    on_del, on_rm = cls.slotDeletedObject, cls.slotRemoveDynamicProperty

    def slotDeletedObject(self, obj):
        if "nativeifc.ifc_tools" not in sys.modules and _no_ifc_project(obj):
            return
        return on_del(self, obj)

    def slotRemoveDynamicProperty(self, obj, prop):
        if "nativeifc.ifc_tools" not in sys.modules and _no_ifc_project(obj):
            return
        return on_rm(self, obj, prop)
    cls.slotDeletedObject, cls.slotRemoveDynamicProperty = slotDeletedObject, slotRemoveDynamicProperty
    cls._aib_guarded = True
    obs = getattr(FreeCAD, "BIMobserver", None)
    if obs is not None:  # FreeCAD binds an observer's slots when it is added: add the running one again
        FreeCAD.removeDocumentObserver(obs)
        FreeCAD.addDocumentObserver(obs)
    return True
