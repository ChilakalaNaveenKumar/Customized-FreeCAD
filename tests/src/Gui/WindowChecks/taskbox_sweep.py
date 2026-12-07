# Task box height sweep (GH-27175): RESULT=out.txt [PANELS="Part_Box Pad"] lane_tools/fcgui.sh taskbox_sweep.py
# For every task panel and dock width: each task box's height against its size hint, and
# whether the task view shows a vertical scroll bar.
import os, traceback
import FreeCAD as App, FreeCADGui as Gui
from PySide import QtCore, QtWidgets

out = open(os.environ["RESULT"], "w")


def log(*a):
    out.write(" ".join(str(x) for x in a) + "\n")
    out.flush()


def pump(ms=300):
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
_wd.start(2000)
QtCore.QTimer.singleShot(115000, lambda: (log("WATCHDOG timeout"), out.close(), os._exit(1)))

mw = Gui.getMainWindow()
V = App.Vector


def pd_base(doc):
    import Part, Sketcher

    body = doc.addObject("PartDesign::Body", "Body")
    sk = body.newObject("Sketcher::SketchObject", "Sketch")
    sk.AttachmentSupport = (body.Origin.OriginFeatures[3], [""])
    sk.MapMode = "FlatFace"
    for a, b in (((0, 0), (20, 0)), ((20, 0), (20, 10)), ((20, 10), (0, 10)), ((0, 10), (0, 0))):
        sk.addGeometry(Part.LineSegment(V(a[0], a[1], 0), V(b[0], b[1], 0)))
    pad = body.newObject("PartDesign::Pad", "Pad")
    pad.Profile = sk
    pad.Length = 5
    doc.recompute()
    return body, sk, pad


def edit(obj):
    Gui.ActiveDocument.setEdit(obj.Name)


def p_part_box(doc):
    b = doc.addObject("Part::Box", "Box")
    doc.recompute()
    edit(b)


def p_pad(doc):
    edit(pd_base(doc)[2])


def p_sketch(doc):
    edit(pd_base(doc)[1])


def pd_feature(typ, setup):
    def run(doc):
        body, sk, pad = pd_base(doc)
        f = body.newObject(typ, typ.split("::")[1])
        setup(f, body, sk, pad)
        doc.recompute()
        edit(f)

    return run


def dressup(f, body, sk, pad):
    f.Base = (pad, ["Edge1"])


def pattern(f, body, sk, pad):
    f.Originals = [pad]


def command(wb, name, select=None):
    def run(doc):
        Gui.activateWorkbench(wb)
        if select:
            o = doc.addObject(select, "Obj")
            doc.recompute()
            Gui.Selection.addSelection(doc.Name, o.Name)
        Gui.runCommand(name)

    return run


def p_wall(doc):
    Gui.activateWorkbench("BIMWorkbench")
    import Arch

    w = Arch.makeWall(None, length=2000, width=200, height=3000)
    doc.recompute()
    edit(w)


PANELS = {
    "Part_Box": p_part_box,
    "Pad": p_pad,
    "Sketch": p_sketch,
    "Fillet": pd_feature("PartDesign::Fillet", dressup),
    "Chamfer": pd_feature("PartDesign::Chamfer", dressup),
    "Thickness": pd_feature(
        "PartDesign::Thickness", lambda f, b, s, p: setattr(f, "Base", (p, ["Face6"]))
    ),
    "LinearPattern": pd_feature("PartDesign::LinearPattern", pattern),
    "PolarPattern": pd_feature("PartDesign::PolarPattern", pattern),
    "Mirrored": pd_feature("PartDesign::Mirrored", pattern),
    "Placement": command("PartWorkbench", "Std_Placement", "Part::Box"),
    "Appearance": command("PartWorkbench", "Std_SetAppearance", "Part::Box"),
    "Attachment": command("PartWorkbench", "Part_EditAttachment", "Part::Box"),
    "Measure": command("PartWorkbench", "Std_Measure", "Part::Box"),
    "Draft_Line": command("DraftWorkbench", "Draft_Line"),
    "BIM_Wall": p_wall,
    "BIM_Report": command("BIMWorkbench", "BIM_Report"),
}


def task_view():
    return [w for w in mw.findChildren(QtWidgets.QWidget) if w.inherits("Gui::TaskView::TaskView")][
        0
    ]


def boxes(tv):
    res = []
    for w in tv.findChildren(QtWidgets.QWidget):
        if w.inherits("QSint::ActionGroup") and w.isVisible():
            labels = [l.text() for l in w.findChildren(QtWidgets.QLabel) if l.text()]
            res.append((labels[0] if labels else "", w.height(), w.sizeHint().height()))
    return res


def scrollbar(tv):
    areas = [a for a in tv.findChildren(QtWidgets.QScrollArea) if a.isVisible()]
    return any(
        a.verticalScrollBar().isVisible() and a.verticalScrollBar().maximum() > 0 for a in areas[:1]
    )


mw.showNormal()
mw.resize(1500, 950)
pump(500)
names = os.environ.get("PANELS", "").split() or list(PANELS)
for name in names:
    doc = App.newDocument("Sweep")
    try:
        PANELS[name](doc)
        pump(700)
        tv = task_view()
        dock = tv.parentWidget()
        while dock is not None and not isinstance(dock, QtWidgets.QDockWidget):
            dock = dock.parentWidget()
        for width in (280, 380, 520):
            if dock is not None:
                mw.resizeDocks([dock], [width], QtCore.Qt.Horizontal)
            pump(400)
            if abs(tv.width() - width) > 60:
                continue  # the dock did not take this width (tabbed or overlaid)
            bx = boxes(tv)
            grown = [(t, h, hint) for t, h, hint in bx if h > hint + 2]
            cut = [(t, h, hint) for t, h, hint in bx if h < hint - 2]
            log(
                name,
                "dock",
                width if dock is not None else None,
                "view",
                (tv.width(), tv.height()),
                "boxes",
                len(bx),
                "taller than hint",
                grown,
                "shorter than hint",
                cut,
                "scroll bar",
                scrollbar(tv),
                "all",
                bx,
            )
    except Exception:
        log(name, "ERROR", traceback.format_exc().replace("\n", " | "))
    Gui.Control.closeDialog()
    try:
        Gui.ActiveDocument.resetEdit()
    except Exception:
        pass
    pump(200)
    App.closeDocument(doc.Name)
    pump(200)
out.close()
os._exit(0)
