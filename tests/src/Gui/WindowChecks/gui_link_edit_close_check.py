# Window check GH-31587: a sketch edited through an App::Link from another document must close its
# task panel when the edit ends. Run: RESULT=out.txt lane_tools/fcgui.sh gui_link_edit_close_check.py
import os, shutil, tempfile, traceback
import FreeCAD as App, FreeCADGui as Gui, Part
from PySide import QtCore, QtWidgets

OUT = os.environ.get("RESULT", os.path.join(tempfile.gettempdir(), "gui_link_edit_close.txt"))
out = open(OUT, "w")


def log(*a):
    out.write(" ".join(str(x) for x in a) + "\n")
    out.flush()


def pump(ms=500):
    loop = QtCore.QEventLoop()
    QtCore.QTimer.singleShot(ms, loop.quit)
    loop.exec_()


def _watchdog():
    w = QtWidgets.QApplication.activeModalWidget()
    if w is not None:
        log("WATCHDOG closed", type(w).__name__, w.windowTitle())
        w.reject()


_wd = QtCore.QTimer()
_wd.timeout.connect(_watchdog)
_wd.start(3000)
QtCore.QTimer.singleShot(120000, lambda: (log("WATCHDOG timeout"), out.close(), os._exit(1)))


def make_part(name):
    doc = App.newDocument(name)
    body = doc.addObject("PartDesign::Body", "Body")
    sk = body.newObject("Sketcher::SketchObject", "Sketch")
    sk.AttachmentSupport = [(body.Origin.OriginFeatures[3], "")]
    sk.MapMode = "FlatFace"
    V = App.Vector
    pts = [V(0, 0, 0), V(20, 0, 0), V(20, 20, 0), V(0, 20, 0)]
    for i in range(4):
        sk.addGeometry(Part.LineSegment(pts[i], pts[(i + 1) % 4]))
    pad = body.newObject("PartDesign::Pad", "Pad")
    pad.Profile = sk
    pad.Length = 10
    doc.recompute()
    return doc, body


def edit_and_reset(gdoc, obj, sub):
    ok = gdoc.setEdit(obj, 0, sub)
    pump()
    opened = Gui.Control.activeDialog()
    gdoc.resetEdit()
    pump()
    return ok, opened, Gui.Control.activeDialog(), gdoc.getInEdit()


failed = False
tmp = tempfile.mkdtemp(prefix="gh31587_")
try:
    Gui.getMainWindow().showMinimized()
    Gui.activateWorkbench("PartDesignWorkbench")
    # same document: reference behaviour
    one, body1 = make_part("One31587")
    Gui.setActiveDocument(one.Name)
    pump()
    r = edit_and_reset(Gui.getDocument(one.Name), one.getObject("Sketch"), "")
    log("same-doc setEdit", r[0], "opened", r[1], "after", r[2], "inEdit", r[3])
    if not r[1] or r[2]:
        failed = True
    Gui.Control.closeDialog()
    pump()
    # sketch edited through a link in another document
    part, body = make_part("Part31587")
    part.saveAs(os.path.join(tmp, "Part31587.FCStd"))
    asm = App.newDocument("Asm31587")
    asm.saveAs(os.path.join(tmp, "Asm31587.FCStd"))
    link = asm.addObject("App::Link", "Link")
    link.LinkedObject = body
    asm.recompute()
    asm.saveAs(os.path.join(tmp, "Asm31587.FCStd"))
    Gui.setActiveDocument(asm.Name)
    pump()
    r = edit_and_reset(Gui.getDocument(asm.Name), link, "Sketch.")
    log("link setEdit", r[0], "opened", r[1], "after", r[2], "inEdit", r[3])
    if not r[1] or r[2]:
        failed = True
    Gui.Control.closeDialog()
    pump()
except Exception:
    log(traceback.format_exc())
    failed = True
log("FAIL" if failed else "PASS")
out.close()
for n in list(App.listDocuments()):
    App.closeDocument(n)
shutil.rmtree(tmp, ignore_errors=True)
os._exit(1 if failed else 0)
