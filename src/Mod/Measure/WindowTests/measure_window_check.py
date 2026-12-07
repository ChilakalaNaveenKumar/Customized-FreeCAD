# SPDX-License-Identifier: LGPL-2.1-or-later
"""Window checks for the Measure task panel and view provider. Run: FCGUI_PLATFORM=offscreen fcgui.sh measure_window_check.py (offscreen gives the keyboard focus the key test needs)"""

import os
import sys
import tempfile
import threading
import time
import traceback

import FreeCAD as App
import FreeCADGui as Gui
from PySide import QtCore, QtGui

LOG = os.environ.get(
    "MEASURE_WINDOW_LOG", os.path.join(tempfile.gettempdir(), "measure_window_check.log")
)
out = open(LOG, "w", buffering=1)
bad = []


def check(cond, msg):
    out.write(("ok   " if cond else "FAIL ") + msg + "\n")
    if not cond:
        bad.append(msg)


def _watchdog():
    # a stuck modal dialog must never keep the owner's screen: end the run
    time.sleep(120)
    os._exit(1)


threading.Thread(target=_watchdog, daemon=True).start()


def pump(n=3):
    for _ in range(n):
        QtGui.QApplication.processEvents()


def new_box_doc(name):
    doc = App.newDocument(name)
    box = doc.addObject("Part::Box", "Box")
    doc.recompute()
    App.setActiveDocument(doc.Name)
    return doc, box


def start_measure(doc):
    Gui.Selection.clearSelection()
    Gui.runCommand("Std_Measure")
    Gui.Selection.addSelection(doc.Name, "Box", "Vertex1", 0, 0, 0)
    Gui.Selection.addSelection(doc.Name, "Box", "Vertex2", 0, 0, 0)
    pump()
    found = [o for o in doc.Objects if o.TypeId == "Measure::MeasureDistance"]
    return found[0] if found else None


def test_unit_dropdown_default():  # GH-30513
    doc, box = new_box_doc("MUnit")
    param = App.ParamGet("User parameter:BaseApp/Preferences/Units")
    old = param.GetInt("UserSchema", 0)
    try:
        param.SetInt("UserSchema", 5)  # Building US
        m = start_measure(doc)
        check(m is not None, "a distance measurement is created from two vertices")
        combos = [
            c
            for c in Gui.getMainWindow().findChildren(QtGui.QComboBox)
            if c.count() and c.itemText(0) == "Default"
        ]
        check(
            bool(combos) and combos[0].currentIndex() == 0,
            "the unit dropdown starts on the schema default entry",
        )
        check(
            m is not None and m.DisplayUnit == "",
            "DisplayUnit stays empty so the active schema formats the result",
        )
    finally:
        param.SetInt("UserSchema", old)
        Gui.Control.closeDialog()
        App.closeDocument(doc.Name)


def test_typed_label_kept():  # GH-14119
    doc, box = new_box_doc("MLabel")
    m = start_measure(doc)
    m.Label = "MyGap"
    box.Placement = App.Placement(App.Vector(5, 0, 0), App.Rotation())
    doc.recompute()
    pump()
    check(
        m.Label.startswith("MyGap:"),
        "label keeps the typed name before the result (got %r)" % m.Label,
    )
    Gui.Control.closeDialog()
    App.closeDocument(doc.Name)


def test_runaway_label_position_repaired():  # GH-34614
    doc, box = new_box_doc("MLabelPos")
    m = start_measure(doc)
    m.ViewObject.LabelPosition = App.Vector(1e30, 2e30, 0)
    path = os.path.join(tempfile.mkdtemp(), "labelpos.FCStd")
    doc.saveAs(path)
    Gui.Control.closeDialog()
    App.closeDocument(doc.Name)
    doc2 = App.openDocument(path)
    m2 = [o for o in doc2.Objects if o.TypeId == "Measure::MeasureDistance"][0]
    p = m2.ViewObject.LabelPosition
    check(
        abs(p.x) <= 1e9 and abs(p.y) <= 1e9 and abs(p.z) <= 1e9,
        "a runaway label position is reset on load (got %s)" % (p,),
    )
    App.closeDocument(doc2.Name)


def test_close_document_with_task_open():  # GH-30932, PIT-P1274
    doc, box = new_box_doc("MClose")
    m = start_measure(doc)
    App.closeDocument(doc.Name)
    pump(5)
    check(
        not Gui.Control.activeDialog(), "closing the document ends the measure task without a crash"
    )


def test_object_removed_behind_task():  # GH-33759
    doc, box = new_box_doc("MRemoved")
    m = start_measure(doc)
    doc.removeObject(m.Name)
    pump()
    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(doc.Name, "Box", "Vertex3", 0, 0, 0)
    Gui.Selection.addSelection(doc.Name, "Box", "Vertex4", 0, 0, 0)
    pump(5)
    Gui.Control.closeDialog()
    pump()
    check(True, "removing the measurement behind the task and selecting again does not crash")
    App.closeDocument(doc.Name)


def test_unresolvable_selection_while_task_open():  # PIT-P1274
    doc, box = new_box_doc("MBadSel")
    m = start_measure(doc)
    Gui.Selection.addSelection(doc.Name, "Box", "Missing.Vertex1", 0, 0, 0)
    pump(5)
    check(
        bool(Gui.Control.activeDialog()), "a selection that does not resolve leaves the task open"
    )
    Gui.Control.closeDialog()
    App.closeDocument(doc.Name)


def test_label_shrinks_with_a_shorter_multi_line_value():  # PIT-P1277
    from pivy import coin  # noqa: F401

    doc, box = new_box_doc("MShrink")
    m = doc.addObject("Measure::MeasurePython", "Multi")

    class Proxy:
        lines = 3

        def __init__(self, obj):
            obj.Proxy = self

        def execute(self, obj):
            pass

        def getResultString(self, obj):
            return "\n".join("line%d" % i for i in range(Proxy.lines))

        def getSubject(self, obj=None):
            return [box]

        def getInputProps(self, obj=None):
            return ()

        def getResultProp(self, obj=None):
            return None

    Proxy(m)
    pump(10)

    def labels(node, found):
        if node.getTypeId().getName().getString().endswith("FrameLabel"):
            found.append(node)
        for i in range(node.getNumChildren() if hasattr(node, "getNumChildren") else 0):
            labels(node.getChild(i), found)
        return found

    found = labels(m.ViewObject.RootNode, [])
    check(len(found) == 1, "the measurement has one text label (got %d)" % len(found))
    m.Label = "first"
    pump(10)
    check(found[0].string.getNum() == 3, "a three-line result gives three label lines")
    Proxy.lines = 1
    m.Label = "second"
    pump(10)
    check(
        found[0].string.getNum() == 1,
        "a one-line result leaves one label line (got %d)" % found[0].string.getNum(),
    )
    App.closeDocument(doc.Name)


def test_unsupported_selection_cleared_deferred():  # GH-19709
    doc, box = new_box_doc("MUnsupported")
    Gui.Selection.clearSelection()
    Gui.runCommand("Std_Measure")
    plane = doc.addObject("App::Plane", "Plane")
    Gui.Selection.addSelection(doc.Name, plane.Name, "")
    pump(5)
    check(True, "selecting an object without a measure handler does not crash")
    Gui.Control.closeDialog()
    App.closeDocument(doc.Name)


def test_delta_label_background_uses_blue():  # PIT-P1276
    from pivy import coin  # noqa: F401

    doc, box = new_box_doc("MColour")
    m = start_measure(doc)
    m.ViewObject.TextBackgroundColor = (0.2, 0.4, 0.9)

    def walk(node, found):
        if node.getTypeId().getName().getString() == "DimensionLinear":
            found.append(node)
        for i in range(node.getNumChildren() if hasattr(node, "getNumChildren") else 0):
            walk(node.getChild(i), found)
        return found

    nodes = walk(m.ViewObject.RootNode, [])
    check(
        len(nodes) == 3,
        "the distance measurement has three delta dimension nodes (got %d)" % len(nodes),
    )
    for n in nodes:
        r, g, b = n.getField("backgroundColor").getValue().getValue()
        check(
            abs(b - 0.9) < 1e-3 and abs(g - 0.4) < 1e-3,
            "delta label background keeps the blue channel (got %.2f %.2f %.2f)" % (r, g, b),
        )
    Gui.Control.closeDialog()
    App.closeDocument(doc.Name)


def test_measurement_hides_with_either_measured_object():  # PIT-P1272
    doc = App.newDocument("MeasTwoSubjects")
    first = doc.addObject("Part::Box", "First")
    second = doc.addObject("Part::Box", "Second")
    second.Placement.Base = App.Vector(40, 0, 0)
    doc.recompute()
    for kind, sub in (("Measure::MeasureDistance", "Face2"), ("Measure::MeasureAngle", "Edge1")):
        measure = doc.addObject(kind, "M")
        measure.Element1 = (first, [sub])
        measure.Element2 = (second, ["Face1" if sub == "Face2" else "Edge2"])
        doc.recompute()
        pump()
        check(measure.ViewObject.isVisible(), kind + " is shown while both objects are shown")
        for obj in (second, first):
            obj.ViewObject.Visibility = False
            pump()
            hidden = not measure.ViewObject.isVisible()
            obj.ViewObject.Visibility = True
            pump()
            check(hidden, "%s hides with %s" % (kind, obj.Name))
            check(measure.ViewObject.isVisible(), "%s comes back with %s" % (kind, obj.Name))
    App.closeDocument(doc.Name)


def test_return_escape_forwarded_to_foreign_editor():  # GH-16482
    doc, box = new_box_doc("MKeys")
    Gui.Selection.clearSelection()
    Gui.runCommand("Std_Measure")
    pump()
    got = []

    class Edit(QtGui.QLineEdit):
        def keyPressEvent(self, e):
            got.append(e.key())

    mw = Gui.getMainWindow()
    mw.show()
    edit = Edit(mw)
    edit.show()
    edit.setFocus()
    mw.activateWindow()
    pump()
    shortcuts = mw.findChildren(QtGui.QShortcut)
    if QtGui.QApplication.focusWidget() is not edit:
        out.write("SKIP no keyboard focus in this session\n")
    else:
        for sc in shortcuts:
            if sc.key().toString() in ("Return", "Esc", "Escape", "Enter"):
                sc.activated.emit()
        pump()
        check(
            bool(got), "Return/Escape shortcuts reach a text editor outside the task (got %r)" % got
        )
        check(
            bool(Gui.Control.activeDialog()),
            "the measure task stays open while a foreign editor has the focus",
        )
    edit.deleteLater()
    Gui.Control.closeDialog()
    App.closeDocument(doc.Name)


Gui.getMainWindow().showMinimized()
for t in [v for k, v in sorted(globals().items()) if k.startswith("test_")]:
    try:
        t()
    except Exception:
        check(False, t.__name__ + " raised " + traceback.format_exc())
out.write("FAILED %d\n" % len(bad) if bad else "ALL OK\n")
out.close()
os._exit(1 if bad else 0)
