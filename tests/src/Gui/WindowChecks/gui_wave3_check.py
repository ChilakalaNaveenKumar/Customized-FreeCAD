# Window checks for Gui fixes; run: lane_tools/fcgui.sh gui_wave3_check.py (writes RESULT file)
import os, traceback, tempfile
import FreeCAD as App, FreeCADGui as Gui
from PySide import QtCore, QtWidgets

OUT = os.environ.get("RESULT", os.path.join(tempfile.gettempdir(), "gui_wave3_results.txt"))
out = open(OUT, "w")


def log(*a):
    out.write(" ".join(str(x) for x in a) + "\n")
    out.flush()


def pump(ms=400):
    loop = QtCore.QEventLoop()
    QtCore.QTimer.singleShot(ms, loop.quit)
    loop.exec_()


tmp = tempfile.mkdtemp()


def body_with_pad(doc):
    import Part, Sketcher

    body = doc.addObject("PartDesign::Body", "Body")
    sk = body.newObject("Sketcher::SketchObject", "Sketch")
    sk.MapMode = "Deactivated"
    pts = [App.Vector(0, 0, 0), App.Vector(10, 0, 0), App.Vector(10, 10, 0), App.Vector(0, 10, 0)]
    for i in range(4):
        sk.addGeometry(Part.LineSegment(pts[i], pts[(i + 1) % 4]))
    pad = body.newObject("PartDesign::Pad", "Pad")
    pad.Profile = sk
    pad.Length = 5
    doc.recompute()
    return body, sk, pad


def t_25245():
    doc = App.newDocument("T25245")
    body, sk, pad = body_with_pad(doc)
    pump(800)
    sk.ViewObject.Visibility = True
    pad.ViewObject.Visibility = False
    pump(800)
    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(sk, "Edge1")
    pump()
    sel = Gui.Selection.getSelectionEx("", 0)
    script = (sel[0].ObjectName, sel[0].SubElementNames[0], len(sel[0].SubObjects))
    Gui.Selection.clearSelection()
    pump()
    items = []
    for tree in Gui.getMainWindow().findChildren(QtWidgets.QTreeWidget):
        items += tree.findItems(sk.Label, QtCore.Qt.MatchExactly | QtCore.Qt.MatchRecursive, 0)
    items[0].treeWidget().setCurrentItem(items[0])
    pump()
    tsel = Gui.Selection.getSelectionEx("", 0)
    tree_path = (tsel[0].ObjectName, tsel[0].SubElementNames[0]) if tsel else None
    hl = sk.ViewObject.isSelected() if hasattr(sk.ViewObject, "isSelected") else None
    ok = (
        script[0] == "Body"
        and script[2] == 1
        and tree_path
        and tree_path[1] == script[1].split(";")[0]
    )
    log("GH-25245 script:", script, "tree click:", tree_path, "PASS" if ok else "FAIL")
    App.closeDocument(doc.Name)


def t_13279():
    doc = App.newDocument("T13279")
    v = doc.addObject("App::VRMLObject", "V")
    doc.recompute()
    pump()
    Gui.ActiveDocument.setEdit(v.Name, 1)
    pump(800)
    dlg = Gui.Control.activeDialog()
    log("GH-13279 transform dialog:", dlg, "PASS" if dlg else "FAIL")
    Gui.ActiveDocument.resetEdit()
    pump()
    App.closeDocument(doc.Name)


def t_13755():
    doc = App.newDocument("T13755")
    td = doc.addObject("App::TextDocument", "Text")
    td.Text = "hello"
    path = os.path.join(tmp, "t13755.FCStd")
    doc.saveAs(path)
    App.closeDocument(doc.Name)
    pump()
    doc = App.openDocument(path)
    pump(600)
    gdoc = Gui.getDocument(doc.Name)
    before = gdoc.Modified
    doc.getObject("Text").ViewObject.doubleClicked()
    pump(800)
    log(
        "GH-13755 modified before/after open:",
        before,
        gdoc.Modified,
        "PASS" if not gdoc.Modified else "FAIL",
    )
    for w in Gui.getMainWindow().findChild(QtWidgets.QMdiArea).subWindowList():
        if "Text" in w.windowTitle():
            w.close()
    App.closeDocument(doc.Name)


def t_16237():
    path = os.path.join(tmp, "macro_title.py")
    open(path, "w").write("x = 1\n")
    Gui.open(path)
    pump(800)
    titles = [
        w.windowTitle() for w in Gui.getMainWindow().findChild(QtWidgets.QMdiArea).subWindowList()
    ]
    t = [x for x in titles if "macro_title" in x]
    log("GH-16237 titles:", t, "PASS" if t and tmp not in t[0] else "FAIL")
    for w in Gui.getMainWindow().findChild(QtWidgets.QMdiArea).subWindowList():
        if "macro_title" in w.windowTitle():
            w.close()


def t_32543():
    doc = App.newDocument("T32543")
    body, sk, pad = body_with_pad(doc)
    pump(800)
    pad.Suppressed = True
    doc.recompute()
    pump(1000)
    items = []
    for tree in Gui.getMainWindow().findChildren(QtWidgets.QTreeWidget):
        items += tree.findItems(pad.Label, QtCore.Qt.MatchExactly | QtCore.Qt.MatchRecursive, 0)
    struck = [i.font(0).strikeOut() for i in items]
    log("GH-32543 strikeOut:", struck, "PASS" if struck and all(struck) else "FAIL")
    App.closeDocument(doc.Name)


def t_8924():
    doc = App.newDocument("T8924")
    b = doc.addObject("Part::Box", "Box")
    doc.recompute()
    path = os.path.join(tmp, "t8924.FCStd")
    doc.saveAs(path)
    pump()
    with open(path, "ab") as f:
        f.write(b"changed by another program")
    b.Length = 22
    doc.recompute()
    pump()
    seen = []

    def click():
        w = QtWidgets.QApplication.activeModalWidget()
        if isinstance(w, QtWidgets.QMessageBox):
            seen.append(w.windowTitle())
            for btn in w.buttons():
                if btn.text().replace("&", "") == "Overwrite":
                    btn.click()
                    return
        QtCore.QTimer.singleShot(300, click)

    QtCore.QTimer.singleShot(500, click)
    Gui.runCommand("Std_Save")
    pump(800)
    App.closeDocument(doc.Name)
    d2 = App.openDocument(path)
    length = d2.getObject("Box").Length.Value
    log(
        "GH-8924 dialog:",
        seen,
        "reopened length:",
        length,
        "PASS" if seen and abs(length - 22) < 1e-9 else "FAIL",
    )
    App.closeDocument(d2.Name)


for t in (t_25245, t_13279, t_13755, t_16237, t_32543, t_8924):
    try:
        t()
    except Exception:
        log(t.__name__, "ERROR", traceback.format_exc().replace("\n", " | "))
out.close()
os._exit(0)
