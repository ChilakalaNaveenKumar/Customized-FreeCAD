# Window check for the Placement dialog centre of mass (GH-6172) and Finder open (GH-34675)
import os, traceback, tempfile
import FreeCAD as App, FreeCADGui as Gui
from PySide import QtCore, QtWidgets, QtGui

OUT = os.environ.get("RESULT", os.path.join(tempfile.gettempdir(), "gui_placement_results.txt"))
out = open(OUT, "w")


def log(*a):
    out.write(" ".join(str(x) for x in a) + "\n")
    out.flush()


def pump(ms=400):
    loop = QtCore.QEventLoop()
    QtCore.QTimer.singleShot(ms, loop.quit)
    loop.exec()


tmp = tempfile.mkdtemp()
mw = Gui.getMainWindow()


def find(cls, name):
    return [w for w in mw.findChildren(cls, name) if w.isVisible()] or mw.findChildren(cls, name)


def t_6172():
    doc = App.newDocument("T6172")
    box = doc.addObject("Part::Box", "Box")
    box.Placement.Base = App.Vector(0, 30, 0)
    doc.recompute()
    pump()
    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(box)
    pump()
    Gui.runCommand("Std_Placement")
    pump(800)
    find(QtWidgets.QCheckBox, "centerOfMass")[0].setChecked(True)
    pump()
    find(QtWidgets.QComboBox, "rotationInput")[0].setCurrentIndex(0)
    pump()
    for n, v in (("xAxis", 1), ("yAxis", 0), ("zAxis", 0), ("angle", 90)):
        find(QtWidgets.QAbstractSpinBox, n)[0].setProperty("rawValue", v)
        pump(200)
    Gui.Control.activeDialog() and Gui.Control.closeDialog  # keep
    ok_btn = [
        b
        for b in mw.findChildren(QtWidgets.QPushButton)
        if b.isVisible() and b.text().replace("&", "") in ("OK", "Ok")
    ]
    if ok_btn:
        ok_btn[0].click()
    pump(800)
    doc.recompute()
    com = box.Shape.CenterOfMass
    log(
        "GH-6172 placement:",
        box.Placement,
        "CoM:",
        com,
        (
            "PASS"
            if (com - App.Vector(5, 35, 5)).Length < 1e-6 and abs(box.Placement.Rotation.Angle) > 1
            else "FAIL"
        ),
    )
    App.closeDocument(doc.Name)


def t_up05():
    import Part

    path = os.path.join(tmp, "box_open_with.step")
    Part.makeBox(1, 2, 3).exportStep(path)
    before = len(App.listDocuments())
    QtCore.QCoreApplication.postEvent(QtWidgets.QApplication.instance(), QtGui.QFileOpenEvent(path))
    pump(2000)
    docs = App.listDocuments()
    shapes = [
        o
        for d in docs.values()
        for o in d.Objects
        if hasattr(o, "Shape") and abs(o.Shape.Volume - 6) < 1e-6
    ]
    log(
        "OUR-UP-05 docs before/after:",
        before,
        len(docs),
        "imported box found:",
        len(shapes),
        "PASS" if shapes else "FAIL",
    )


for t in (t_6172, t_up05):
    try:
        t()
    except Exception:
        log(t.__name__, "ERROR", traceback.format_exc().replace("\n", " | "))
out.close()
os._exit(0)
