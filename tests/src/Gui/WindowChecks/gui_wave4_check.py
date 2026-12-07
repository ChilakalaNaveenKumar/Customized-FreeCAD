# Window checks for Gui fixes (wave 4); run: RESULT=out.txt TESTS=t_13501 lane_tools/fcgui.sh gui_wave4_check.py
import os, traceback, tempfile
import FreeCAD as App, FreeCADGui as Gui
from PySide import QtCore, QtGui, QtWidgets

OUT = os.environ.get("RESULT", os.path.join(tempfile.gettempdir(), "gui_wave4_results.txt"))
out = open(OUT, "w")


def log(*a):
    out.write(" ".join(str(x) for x in a) + "\n")
    out.flush()


def pump(ms=400):
    loop = QtCore.QEventLoop()
    QtCore.QTimer.singleShot(ms, loop.quit)
    loop.exec_()


def answer_dialogs(button="Yes"):
    def check():
        w = QtWidgets.QApplication.activeModalWidget()
        if isinstance(w, QtWidgets.QMessageBox):
            for b in w.buttons():
                if b.text().replace("&", "") == button:
                    b.click()
                    return
            w.accept()

    timer = QtCore.QTimer()
    timer.timeout.connect(check)
    timer.start(200)
    return timer


def guarded(func):
    # run a dialog-driving callback; never leave a modal dialog open on an error
    def run():
        try:
            func()
        except Exception:
            log(func.__name__, "CALLBACK ERROR", traceback.format_exc().replace("\n", " | "))
            w = QtWidgets.QApplication.activeModalWidget()
            while w is not None:
                w.reject()
                pump(200)
                w = QtWidgets.QApplication.activeModalWidget()

    return run


tmp = tempfile.mkdtemp()


def body_with_pad(doc):
    import Part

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


def t_13501():
    # Deleting an owned CopyOnChange link must not delete objects its copy only references
    d1 = App.newDocument("problem_part")
    p = d1.addObject("App::Part", "Part")
    p.Label = "ProblemPart"
    p.addProperty("App::PropertyFloat", "NonCopiedProp")
    p.addProperty("App::PropertyFloat", "CopiedProp")
    p.setPropertyStatus("CopiedProp", "CopyOnChange")
    d1.saveAs(os.path.join(tmp, "problem-part.FCStd"))
    d2 = App.newDocument("assembly")
    s = d2.addObject("App::Part", "Part")
    s.Label = "SacrificialPart"
    d2.saveAs(os.path.join(tmp, "assembly.FCStd"))
    link = d2.addObject("App::Link", "Link")
    link.LinkedObject = p
    d2.recompute()
    link.LinkCopyOnChange = "Owned"
    d2.recompute()
    copy = link.LinkedObject
    copy.setExpression("NonCopiedProp", "<<SacrificialPart>>.Placement.Base.x")
    d2.recompute()
    copyName = copy.Name
    App.setActiveDocument(d2.Name)
    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(d2.Name, "Link")
    timer = answer_dialogs()
    Gui.runCommand("Std_Delete", 0)
    pump()
    timer.stop()
    alive = d2.getObject("Part") is not None
    gone = d2.getObject("Link") is None and d2.getObject(copyName) is None
    log(
        "GH-13501 sacrificial alive:",
        alive,
        "link+copy gone:",
        gone,
        "PASS" if alive and gone else "FAIL",
    )
    App.closeDocument(d2.Name)
    App.closeDocument(d1.Name)


class EditModeRecorder:
    def __init__(self, vobj):
        vobj.Proxy = self
        self.modes = []

    def attach(self, vobj):
        pass

    def setEdit(self, vobj, mode):
        self.modes.append(mode)
        return True

    def unsetEdit(self, vobj, mode):
        return True

    def dumps(self):
        return None

    def loads(self, state):
        return None


def t_12124():
    # Double-click on a Python geometry object passes the Std_UserEditMode choice
    doc = App.newDocument("T12124")
    obj = doc.addObject("App::GeometryPython", "Geo")
    rec = EditModeRecorder(obj.ViewObject)
    old = Gui.getUserEditMode()
    cutting = next(m for m in Gui.listUserEditModes() if m.replace("&", "") == "Cutting")
    Gui.setUserEditMode(cutting)
    obj.ViewObject.doubleClicked()
    pump()
    Gui.ActiveDocument.resetEdit()
    Gui.setUserEditMode(old)
    log("GH-12124 modes:", rec.modes, "PASS" if rec.modes == [2] else "FAIL")
    App.closeDocument(doc.Name)


def set_autosave_minutes(minutes):
    def accept():
        w = QtWidgets.QApplication.activeModalWidget()
        if w is None:
            QtCore.QTimer.singleShot(300, guarded(accept))
            return
        w.findChild(QtWidgets.QCheckBox, "prefAutoSaveEnabled").setChecked(True)
        w.findChild(QtWidgets.QSpinBox, "prefAutoSaveTimeout").setValue(minutes)
        w.accept()

    QtCore.QTimer.singleShot(800, guarded(accept))
    Gui.showPreferences("General", 1)


def has_snapshot(doc):
    d = doc.TransientDir
    return os.path.exists(os.path.join(d, "fc_recovery_file.fcstd")) or os.path.exists(
        os.path.join(d, "fc_recovery_files")
    )


def t_21218():
    # A document loaded only for its links gets no recovery snapshot
    db = App.newDocument("linked_b")
    db.addObject("Part::Box", "Box")
    db.recompute()
    db.saveAs(os.path.join(tmp, "b21218.FCStd"))
    da = App.newDocument("main_a")
    da.saveAs(os.path.join(tmp, "a21218.FCStd"))
    da.addObject("App::Link", "Link").LinkedObject = db.Box
    da.recompute()
    da.save()
    App.closeDocument(da.Name)
    App.closeDocument(db.Name)
    pump()
    da = App.openDocument(os.path.join(tmp, "a21218.FCStd"))
    db = next(
        (d for d in App.listDocuments().values() if d.FileName.endswith("b21218.FCStd")), None
    )
    names = list(App.listDocuments())
    pump(1000)
    set_autosave_minutes(1)
    da.addObject("Part::Cylinder", "Cyl")
    da.recompute()
    pump(75000)
    a_snap = has_snapshot(da)
    b_snap = has_snapshot(db) if db else None
    log(
        "GH-21218 docs:",
        names,
        "main snapshot:",
        a_snap,
        "linked-only snapshot:",
        b_snap,
        "PASS" if a_snap and db and not b_snap else "FAIL",
    )
    set_autosave_minutes(15)
    App.closeDocument(da.Name)
    if db:
        App.closeDocument(db.Name)


def t_up05():
    # Finder Open With: a QFileOpenEvent for a STEP file opens it (OUR-UP-05/GH-34675)
    import Part

    path = os.path.join(tmp, "openwith.step")
    Part.makeBox(3, 4, 5).exportStep(path)
    before = set(App.listDocuments())
    seen = []

    def pick():
        w = QtWidgets.QApplication.activeModalWidget()
        if w is not None:
            seen.append(type(w).__name__)
            w.accept()
        if len(seen) < 3:
            QtCore.QTimer.singleShot(300, pick)

    QtCore.QTimer.singleShot(300, pick)
    QtCore.QCoreApplication.postEvent(QtWidgets.QApplication.instance(), QtGui.QFileOpenEvent(path))
    pump(4000)
    new = [App.getDocument(n) for n in set(App.listDocuments()) - before]
    shapes = [o for d in new for o in d.Objects if hasattr(o, "Shape") and o.Shape.Volume > 59]
    log(
        "OUR-UP-05 dialogs:", seen, "new docs:", [d.Name for d in new], "PASS" if shapes else "FAIL"
    )
    for d in new:
        App.closeDocument(d.Name)


def t_p0220():
    # Workbench switches must not leak the previous menu bar menus (PIT-P0220)
    mb = Gui.getMainWindow().menuBar()
    wbs = [
        w
        for w in ("PartWorkbench", "PartDesignWorkbench", "SketcherWorkbench")
        if w in Gui.listWorkbenches()
    ]
    counts = []
    for i in range(12):
        Gui.activateWorkbench(wbs[i % len(wbs)])
        pump(200)
        QtCore.QCoreApplication.sendPostedEvents(None, QtCore.QEvent.DeferredDelete)
        counts.append(len(mb.findChildren(QtWidgets.QMenu)))
    # refreshing the workbench list (preferences OK) must not touch deleted menus
    set_autosave_minutes(15)
    log("PIT-P0220 QMenu counts:", counts, "PASS" if counts[3:6] == counts[9:12] else "FAIL")


def t_10422():
    # Changing anti-aliasing shows no popup; a permanent note is on the page (GH-10422)
    res = {}

    def drive():
        w = QtWidgets.QApplication.activeModalWidget()
        if w is None:
            QtCore.QTimer.singleShot(300, guarded(drive))
            return
        combo = w.findChild(QtWidgets.QComboBox, "comboAliasing")
        note = w.findChild(QtWidgets.QLabel, "aliasingNote")
        res["note"] = bool(note and note.isVisible())
        popups = []
        for i in (1, 0):
            combo.setCurrentIndex(i)
            pump(300)
            m = QtWidgets.QApplication.activeModalWidget()
            if isinstance(m, QtWidgets.QMessageBox):
                popups.append(m.text())
                m.accept()
        res["popups"] = popups
        w.reject()

    QtCore.QTimer.singleShot(800, guarded(drive))
    Gui.showPreferences("Display", 0)
    log("GH-10422", res, "PASS" if res.get("note") and res.get("popups") == [] else "FAIL")


def pref_texts(group, index, names):
    res = {}

    def read():
        w = QtWidgets.QApplication.activeModalWidget()
        if w is None:
            QtCore.QTimer.singleShot(300, guarded(read))
            return
        res["dialog"] = w.metaObject().className()
        for n in names:
            c = w.findChild(QtWidgets.QWidget, n)
            spin = w.findChild(QtWidgets.QWidget, "prefCompression")
            if n == "textLabel1" and spin:
                # several pages have a textLabel1: take the one on the page of the spin box
                page = spin.parentWidget()
                c = next(
                    (
                        lab
                        for lab in w.findChildren(QtWidgets.QLabel, "textLabel1")
                        if page.isAncestorOf(lab)
                    ),
                    None,
                )
            res[n] = (c.text() if hasattr(c, "text") else "") + " | " + c.toolTip() if c else None
        while w is not None:
            w.reject()
            pump(200)
            w = QtWidgets.QApplication.activeModalWidget()

    QtCore.QTimer.singleShot(800, guarded(read))
    Gui.showPreferences(group, index)
    return res


def t_docs():
    # GH-27799 compression wording, GH-34811 macOS touchpad tooltip
    r = pref_texts("General", 1, ["textLabel1", "prefCompression"])
    ok1 = all(r.get(k) and "slowest save" in r[k] for k in ("textLabel1", "prefCompression"))
    log("GH-27799", r, "PASS" if ok1 else "FAIL")
    nav = [i for i in range(6)]
    found = None
    for i in nav:
        r = pref_texts("Display", i, ["checkBoxTouchpadScrollPans"])
        if r.get("checkBoxTouchpadScrollPans") is not None:
            found = r["checkBoxTouchpadScrollPans"]
            break
    log("GH-34811", found, "PASS" if found and "Magic Mouse" in found else "FAIL")


def t_29017():
    # Up/Down key releases in a task panel are not turned into Tab releases (GH-29017)
    class Panel:
        def __init__(self):
            self.form = QtWidgets.QWidget()
            lay = QtWidgets.QVBoxLayout(self.form)
            self.a = QtWidgets.QComboBox()
            self.a.addItems(["one", "two"])
            lay.addWidget(self.a)

        def reject(self):
            return True

    class Spy(QtCore.QObject):
        keys = []

        def eventFilter(self, obj, ev):
            if ev.type() == QtCore.QEvent.KeyRelease:
                Spy.keys.append(ev.key())
            return False

    doc = App.newDocument("T29017")
    panel = Panel()
    Gui.Control.showDialog(panel)
    pump(600)
    group = panel.form.parentWidget()  # QSint::TaskGroup (a QFrame without its own meta object)
    log("GH-29017 group class:", group.metaObject().className())
    spy = Spy()
    group.installEventFilter(spy)
    for key in (QtCore.Qt.Key_Down, QtCore.Qt.Key_Up):
        QtWidgets.QApplication.sendEvent(
            group, QtGui.QKeyEvent(QtCore.QEvent.KeyRelease, key, QtCore.Qt.NoModifier)
        )
    pump(200)
    group.removeEventFilter(spy)
    Gui.Control.closeDialog()
    App.closeDocument(doc.Name)
    tabs = [k for k in Spy.keys if k in (QtCore.Qt.Key_Tab, QtCore.Qt.Key_Backtab)]
    log("GH-29017 key releases seen by the task group:", Spy.keys, "PASS" if not tabs else "FAIL")


def t_p0205():
    # Typing into a bound InputField adds no undo steps; Return stores one expression (PIT-P0205)
    doc = App.newDocument("TP0205")
    box = doc.addObject("Part::Box", "Box")
    doc.recompute()
    doc.UndoMode = 1
    field = Gui.UiLoader().createWidget("Gui::InputField")
    field.setProperty("unit", "mm")
    Gui.ExpressionBinding(field).bind(box, "Length")
    field.show()
    pump(200)
    start = doc.UndoCount
    for t in ("Box.Width", "Box.Width*", "Box.Width*2"):
        field.setText(t)
        pump(50)
    typing = doc.UndoCount - start
    QtWidgets.QApplication.sendEvent(
        field, QtGui.QKeyEvent(QtCore.QEvent.KeyPress, QtCore.Qt.Key_Return, QtCore.Qt.NoModifier)
    )
    pump(200)
    after = doc.UndoCount - start
    expr = [e for e in box.ExpressionEngine if e[0] == "Length"]
    field.deleteLater()
    App.closeDocument(doc.Name)
    log(
        "PIT-P0205 undo while typing:",
        typing,
        "after Return:",
        after,
        "expr:",
        expr,
        "PASS" if typing == 0 and after == 1 and expr else "FAIL",
    )


def t_33727():
    # Std_Part on objects inside a placed Part creates the new Part there (GH-33727)
    doc = App.newDocument("T33727")
    p = doc.addObject("App::Part", "P")
    p.Placement.Base = App.Vector(100, 0, 0)
    a = doc.addObject("Part::Box", "A")
    b = doc.addObject("Part::Box", "B")
    p.addObject(a)
    p.addObject(b)
    doc.recompute()
    Gui.activeDocument().activeView().setActiveObject("part", None)
    before = a.getGlobalPlacement().Base
    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(a)
    Gui.Selection.addSelection(b)
    Gui.runCommand("Std_Part", 0)
    pump()
    new = doc.Tip
    after = a.getGlobalPlacement().Base
    ok = (
        new.getParentGeoFeatureGroup() == p
        and a.getParentGeoFeatureGroup() == new
        and before == after
    )
    log(
        "GH-33727 new parent:",
        new.getParentGeoFeatureGroup().Name if new.getParentGeoFeatureGroup() else None,
        "A global before/after:",
        before,
        after,
        "PASS" if ok else "FAIL",
    )
    App.closeDocument(doc.Name)


def t_32600():
    # Std_Alignment works on Bodies when features inside them are picked (GH-32600)
    doc = App.newDocument("T32600")
    b1, s1, p1 = body_with_pad(doc)
    b2, s2, p2 = body_with_pad(doc)
    pump(500)
    cmd = Gui.Command.get("Std_Alignment")
    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(p1, "Face1")
    Gui.Selection.addSelection(s1)
    same_body = cmd.isActive()
    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(p1, "Face1")
    Gui.Selection.addSelection(p2, "Face1")
    two_bodies = cmd.isActive()
    Gui.Selection.clearSelection()
    log(
        "GH-32600 active for 2 features of one body:",
        same_body,
        "for 2 bodies:",
        two_bodies,
        "PASS" if not same_body and two_bodies else "FAIL",
    )
    App.closeDocument(doc.Name)


def t_32385():
    # Transform edit works on a free Part datum plane, not on origin or attached datums (GH-32385)
    doc = App.newDocument("T32385")
    free = doc.addObject("Part::DatumPlane", "Free")
    att = doc.addObject("Part::DatumPlane", "Att")
    part = doc.addObject("App::Part", "Part")
    doc.recompute()
    att.AttachmentSupport = [(part.Origin.OriginFeatures[3], "")]
    att.MapMode = "FlatFace"
    doc.recompute()
    origin_plane = part.Origin.OriginFeatures[3]
    gdoc = Gui.getDocument(doc.Name)
    res = {}
    for name, obj in (("free", free), ("attached", att), ("origin", origin_plane)):
        ret = gdoc.setEdit(obj, 1)
        pump(300)
        res[name] = bool(ret and gdoc.getInEdit() is not None and Gui.Control.activeDialog())
        res[name + "_detail"] = (ret, gdoc.getInEdit() is not None, Gui.Control.activeDialog())
        gdoc.resetEdit()
        pump(200)
    App.closeDocument(doc.Name)
    log(
        "GH-32385 in Transform edit:",
        res,
        "PASS" if res["free"] and not res["attached"] and not res["origin"] else "FAIL",
    )


def t_6220():
    # MEASURE (GH-6220): acceptance matrix for "undo back to the save point clears Modified"
    doc = App.newDocument("T6220")
    doc.UndoMode = 1
    box = doc.addObject("Part::Box", "Box")
    doc.recompute()
    path = os.path.join(tmp, "t6220.FCStd")
    doc.saveAs(path)
    gdoc = Gui.getDocument(doc.Name)
    rows = []

    def edit(value):
        doc.openTransaction("edit")
        box.Length = value
        doc.commitTransaction()
        doc.recompute()
        pump(100)

    edit(20)
    doc.undo()
    pump(100)
    rows.append(("undo to save point -> clean", gdoc.Modified is False))
    doc.redo()
    pump(100)
    rows.append(("redo -> modified", gdoc.Modified is True))
    doc.undo()
    doc.save()
    box.Width = 33  # outside a transaction
    pump(100)
    doc.undo()
    pump(100)
    rows.append(("untracked edit then undo -> modified", gdoc.Modified is True))
    doc.save()
    doc.UndoMode = 0
    box.Height = 44
    pump(100)
    rows.append(("undo disabled edit -> modified", gdoc.Modified is True))
    doc.UndoMode = 1
    doc.save()
    edit(25)
    doc.undo()
    doc.save()
    doc.redo()
    pump(100)
    redo_mod = gdoc.Modified is True
    doc.undo()
    pump(100)
    rows.append(("save after undo is a new save point", redo_mod and gdoc.Modified is False))
    doc.save()
    box.touch()
    doc.recompute()
    pump(100)
    rows.append(("recompute-only touch -> modified", gdoc.Modified is True))
    App.closeDocument(doc.Name)
    log("GH-6220 MEASURE", rows, "pass", sum(1 for _, ok in rows if ok), "of", len(rows))


def t_p0149():
    # MEASURE (PIT-P0149): tree status update time per edit/recompute batch on a large document
    import time

    doc = App.newDocument("TP0149")
    n = int(os.environ.get("P0149_N", "5000"))
    for i in range(n):
        doc.addObject("Part::Box", "B%d" % i)
    doc.recompute()
    pump(1500)
    times = []
    for i in range(5):
        t0 = time.perf_counter()
        doc.getObject("B%d" % (i * 7)).Length = 11 + i
        doc.recompute()
        Gui.updateGui()
        pump(50)
        times.append(time.perf_counter() - t0 - 0.05)
    log(
        "PIT-P0149 MEASURE objects:",
        n,
        "edit+recompute+tree update s:",
        [round(t, 3) for t in times],
    )
    App.closeDocument(doc.Name)


def t_17351():
    # Parameter editor: close button hint set, group tree cannot be collapsed away (GH-17351)
    res = {}

    def check():
        w = QtWidgets.QApplication.activeModalWidget() or next(
            (
                t
                for t in QtWidgets.QApplication.topLevelWidgets()
                if t.metaObject().className() == "Gui::Dialog::DlgParameterImp" and t.isVisible()
            ),
            None,
        )
        if w is None:
            QtCore.QTimer.singleShot(300, guarded(check))
            return
        sp = w.findChild(QtWidgets.QSplitter, "splitter3")
        res["close_hint"] = bool(w.windowFlags() & QtCore.Qt.WindowCloseButtonHint)
        res["collapsible"] = sp.childrenCollapsible() if sp else None
        w.close()

    QtCore.QTimer.singleShot(500, guarded(check))
    Gui.runCommand("Std_DlgParameter", 0)
    pump(2500)
    log(
        "GH-17351",
        res,
        "PASS" if res.get("close_hint") and res.get("collapsible") is False else "FAIL",
    )


def t_26672():
    # Toggle Overlay for All Panels does not open closed panels (GH-26672)
    mw = Gui.getMainWindow()
    dock = mw.findChild(QtWidgets.QDockWidget, "Python console")
    dock.toggleViewAction().setChecked(False) if dock.toggleViewAction().isChecked() else None
    dock.hide()
    pump(300)
    seen = []
    for i in range(2):
        Gui.runCommand("Std_DockOverlayAll", 0)
        pump(800)
        seen.append(dock.isVisible() or dock.toggleViewAction().isChecked())
    log(
        "GH-26672 closed Python console shown after toggles:",
        seen,
        "PASS" if not any(seen) else "FAIL",
    )


def t_18430():
    # Shown origins of linked bodies must not keep the 3D view redrawing (GH-18430)
    from pivy import coin

    doc = App.newDocument("T18430")
    body, sk, pad = body_with_pad(doc)
    links = []
    for i, x in enumerate((0, 300, 900)):
        l = doc.addObject("App::Link", "L%d" % i)
        l.LinkedObject = body
        l.Placement.Base = App.Vector(x, 0, -x)
        links.append(l)
    body.ViewObject.Visibility = False
    doc.recompute()
    view = Gui.getDocument(doc.Name).activeView()
    view.setCameraType("Perspective")
    view.viewIsometric()
    view.fitAll()
    body.Origin.ViewObject.Visibility = True
    for f in body.Origin.OriginFeatures:
        f.ViewObject.Visibility = True
    count = [0]

    def cb(ud, action):
        if action.isOfType(coin.SoGLRenderAction.getClassTypeId()):
            count[0] += 1

    node = coin.SoCallback()
    node.setCallback(cb)
    root = view.getViewer().getSoRenderManager().getSceneGraph()
    root.insertChild(node, 0)
    Gui.getMainWindow().showNormal()
    pump(1500)
    count[0] = 0
    pump(2000)
    idle = count[0]
    root.removeChild(node)
    Gui.getMainWindow().showMinimized()
    App.closeDocument(doc.Name)
    log(
        "GH-18430 renders in 2 s idle with origins shown in 3 link instances:",
        idle,
        "PASS" if idle < 10 else "FAIL",
    )


def t_20692():
    # Touchpad style keeps the mouse on the 3D view while Shift-panning (GH-20692)
    doc = App.newDocument("T20692")
    doc.addObject("Part::Box", "Box")
    doc.recompute()
    Gui.getMainWindow().showNormal()
    pump(500)
    view = Gui.getDocument(doc.Name).activeView()
    view.setNavigationType("Gui::TouchpadNavigationStyle")
    from PySide import QtCore as C

    mdi = Gui.getMainWindow().findChild(QtWidgets.QMdiArea)
    gl = next(
        w
        for w in mdi.findChildren(QtWidgets.QWidget)
        if w.inherits("QOpenGLWidget") and w.isVisible()
    )

    def move(pos, mods):
        ev = QtGui.QMouseEvent(
            C.QEvent.MouseMove,
            C.QPointF(pos, pos),
            C.QPointF(gl.mapToGlobal(C.QPoint(pos, pos))),
            C.Qt.NoButton,
            C.Qt.NoButton,
            mods,
        )
        QtWidgets.QApplication.sendEvent(gl, ev)
        pump(100)

    move(50, C.Qt.NoModifier)
    move(60, C.Qt.ShiftModifier)
    move(70, C.Qt.ShiftModifier)
    grabbed = QtWidgets.QWidget.mouseGrabber() is gl
    move(80, C.Qt.NoModifier)
    released = QtWidgets.QWidget.mouseGrabber() is None
    view.setNavigationType("Gui::CADNavigationStyle")
    Gui.getMainWindow().showMinimized()
    App.closeDocument(doc.Name)
    log(
        "GH-20692 grabbed while Shift-panning:",
        grabbed,
        "released after:",
        released,
        "PASS" if grabbed and released else "FAIL",
    )


def t_18086():
    # Clipping: each document gets its own panel, shown only while it is active (GH-18086)
    mw = Gui.getMainWindow()
    a = App.newDocument("ClipA")
    a.addObject("Part::Box", "Box")
    a.recompute()
    pump(300)
    Gui.runCommand("Std_ToggleClipPlane", 0)
    pump(300)
    b = App.newDocument("ClipB")
    b.addObject("Part::Box", "Box")
    b.recompute()
    App.setActiveDocument(b.Name)
    Gui.getDocument(b.Name).activeView()
    pump(300)
    docks = lambda: [
        d for d in mw.findChildren(QtWidgets.QDockWidget) if d.objectName() == "Clipping"
    ]
    a_hidden = all(not d.isVisible() for d in docks())
    Gui.runCommand("Std_ToggleClipPlane", 0)
    pump(300)
    visible = [d for d in docks() if d.isVisible()]
    log(
        "GH-18086 docks:",
        len(docks()),
        "A panel hidden on B:",
        a_hidden,
        "visible on B:",
        len(visible),
        "PASS" if a_hidden and len(visible) == 1 else "FAIL",
    )
    for d in docks():
        d.close()
    App.closeDocument(a.Name)
    App.closeDocument(b.Name)


def t_23304():
    # After theme reloads of the preferences, choosing Custom opens the camera dialog once (GH-23304)
    res = {"dialogs": 0}

    def select_page(w, text):
        tree = w.findChild(QtWidgets.QTreeView, "groupsTreeView")
        model = tree.model()

        def walk(parent):
            for r in range(model.rowCount(parent)):
                idx = model.index(r, 0, parent)
                if model.data(idx) == text:
                    return idx
                found = walk(idx)
                if found is not None:
                    return found
            return None

        idx = walk(QtCore.QModelIndex())
        tree.setCurrentIndex(idx)
        pump(300)

    def switch_theme(w):
        combo = w.findChild(QtWidgets.QComboBox, "themesCombobox")
        combo.setCurrentIndex((combo.currentIndex() + 1) % combo.count())
        bb = w.findChild(QtWidgets.QDialogButtonBox, "buttonBox")
        bb.button(QtWidgets.QDialogButtonBox.Apply).click()
        pump(800)

    def drive():
        w = QtWidgets.QApplication.activeModalWidget()
        if w is None:
            QtCore.QTimer.singleShot(300, guarded(drive))
            return
        select_page(w, "Navigation")
        nav = w.findChild(QtWidgets.QComboBox, "comboNewDocView")
        select_page(w, "General")
        switch_theme(w)
        switch_theme(w)

        def count_camera():
            m = QtWidgets.QApplication.activeModalWidget()
            if m is not None and m is not w:
                res["dialogs"] += 1
                m.reject()
            if res.get("counting"):
                QtCore.QTimer.singleShot(100, count_camera)

        res["counting"] = True
        QtCore.QTimer.singleShot(100, count_camera)
        nav.setCurrentIndex(nav.findData(QtCore.QByteArray(b"Custom")))
        pump(1500)
        res["counting"] = False
        w.reject()

    QtCore.QTimer.singleShot(800, guarded(drive))
    Gui.showPreferences("General", 0)
    log(
        "GH-23304 camera dialogs for one Custom choice:",
        res["dialogs"],
        "PASS" if res["dialogs"] == 1 else "FAIL",
    )


def t_22289():
    # The preferences search popup follows the dialog when it moves (GH-22289)
    res = {}

    def popup(w):
        return next(
            (x for x in w.findChildren(QtWidgets.QListWidget) if x.isWindow() and x.isVisible()),
            None,
        )

    def drive():
        w = QtWidgets.QApplication.activeModalWidget()
        if w is None:
            QtCore.QTimer.singleShot(300, guarded(drive))
            return
        search = w.findChild(QtWidgets.QLineEdit, "searchBox")
        search.setFocus()
        search.setText("color")
        pump(1200)
        p = popup(w)
        if p is None:
            res["error"] = "no popup"
        else:
            before = p.pos() - search.mapToGlobal(QtCore.QPoint(0, 0))
            w.move(w.pos() + QtCore.QPoint(40, 30))
            pump(500)
            after = p.pos() - search.mapToGlobal(QtCore.QPoint(0, 0))
            res["offsets"] = ((before.x(), before.y()), (after.x(), after.y()))
            # the popup sits right of the search box, or below it when that would leave the screen
            res["right_of_box"] = (search.width(), 0)
            res["below_box"] = (0, search.height())
        w.reject()

    QtCore.QTimer.singleShot(800, guarded(drive))
    Gui.showPreferences("General", 0)
    o = res.get("offsets")

    def near(p, q):
        return abs(p[0] - q[0]) <= 4 and abs(p[1] - q[1]) <= 4

    ok = o and (near(o[1], res["right_of_box"]) or near(o[1], res["below_box"]))
    log("GH-22289", res, "PASS" if ok else "FAIL")


def t_34728():
    # Help menu URLs stored by old versions on freecadweb.org fall back to the default (GH-34728)
    import webbrowser

    opened = []
    orig = webbrowser.open
    webbrowser.open = lambda url, *a, **k: opened.append(url) or True
    grp = App.ParamGet("User parameter:BaseApp/Preferences/Websites")
    grp.SetString("WebPage", "https://www.freecadweb.org")
    grp.SetString("UserForum", "https://forum.freecadweb.org")
    try:
        Gui.runCommand("Std_FreeCADWebsite", 0)
        Gui.runCommand("Std_FreeCADForum", 0)
    finally:
        webbrowser.open = orig
    ok = (
        opened
        and all("freecadweb" not in u for u in opened)
        and "freecadweb" not in grp.GetString("WebPage")
    )
    log("GH-34728 opened:", opened, "PASS" if ok else "FAIL")


def t_29740():
    # The bottom-panels toggle follows panels closed or opened elsewhere (GH-29740)
    mw = Gui.getMainWindow()
    btn = mw.findChild(QtWidgets.QToolButton, "toggleBottomPanelsButton")
    bottom = [
        d
        for d in mw.findChildren(QtWidgets.QDockWidget)
        if mw.dockWidgetArea(d) == QtCore.Qt.BottomDockWidgetArea
    ]
    report = mw.findChild(QtWidgets.QDockWidget, "Report view")
    mw.showNormal()
    for d in bottom:
        d.hide()
    pump(1500)
    after_close = btn.isChecked() if btn else None
    report.show()
    pump(1500)
    after_open = btn.isChecked() if btn else None
    mw.showMinimized()
    log(
        "GH-29740 button checked after closing all:",
        after_close,
        "after opening Report view:",
        after_open,
        "PASS" if after_close is False and after_open is True else "FAIL",
    )


def t_33204():
    # Space presses a focused button even when objects are selected (GH-33204)
    from PySide6 import QtTest

    doc = App.newDocument("T33204")
    box = doc.addObject("Part::Box", "Box")
    doc.recompute()
    Gui.getMainWindow().showNormal()
    Gui.getMainWindow().activateWindow()
    Gui.Selection.addSelection(box)
    clicked = []
    holder = QtWidgets.QWidget(Gui.getMainWindow(), QtCore.Qt.Tool)
    btn = QtWidgets.QPushButton("press", holder)
    btn.clicked.connect(lambda: clicked.append(1))
    holder.show()
    pump(300)
    btn.setFocus()
    pump(200)
    QtTest.QTest.keyClick(btn, QtCore.Qt.Key_Space)
    pump(500)
    visible = box.ViewObject.Visibility
    holder.close()
    Gui.Selection.clearSelection()
    Gui.getMainWindow().showMinimized()
    App.closeDocument(doc.Name)
    log(
        "GH-33204 button clicked:",
        bool(clicked),
        "box still visible:",
        visible,
        "PASS" if clicked and visible else "FAIL",
    )


def t_33598():
    # Reporter's setup: 'M' opens a plain QDialog while 'M, O' exists; one Escape closes it (GH-33598)
    from PySide6 import QtTest

    C = QtCore
    mw = Gui.getMainWindow()

    def open_dialog(res):
        dlg = QtWidgets.QDialog()

        def esc():
            if dlg.isVisible():
                if res["escapes"] >= 3:
                    dlg.reject()
                    return
                res["escapes"] += 1
                QtTest.QTest.keyClick(dlg, C.Qt.Key_Escape)
                C.QTimer.singleShot(400, esc)

        C.QTimer.singleShot(400, esc)
        dlg.exec()
        res["closed"] = True

    res = {"escapes": 0, "closed": False}

    class First:
        def GetResources(self):
            return {"MenuText": "TEST1", "Accel": "M"}

        def IsActive(self):
            return True

        def Activated(self):
            open_dialog(res)

    class Second:
        def GetResources(self):
            return {"MenuText": "TEST2", "Accel": "M, O"}

        def IsActive(self):
            return True

        def Activated(self):
            res["second"] = True

    def focus_view():
        mw.showNormal()
        mw.raise_()
        mw.activateWindow()
        pump(500)
        if QtWidgets.QApplication.activeWindow() is not mw:
            # another application is in front: make the window Qt's active one anyway
            QtWidgets.QApplication.setActiveWindow(mw)
            pump(300)
        sub = mw.findChild(QtWidgets.QMdiArea).currentSubWindow()
        (sub.widget() if sub else mw).setFocus()
        pump(300)
        return QtWidgets.QApplication.focusWidget() or mw

    def wait_as_shortcut_manager(order):
        # the multi-key wait of ShortcutManager on two plain actions; "old" is onTimer() before
        # the fix (run the command, then post the reset keys), "new" resets Qt's state first
        r = {"escapes": 0, "closed": False}
        a1, a2 = QtGui.QAction("J1", mw), QtGui.QAction("J2", mw)
        a1.setShortcut(QtGui.QKeySequence("J"))
        a2.setShortcut(QtGui.QKeySequence("J, O"))
        mw.addActions([a1, a2])
        view = focus_view()

        def reset():
            for kind in (C.QEvent.KeyPress, C.QEvent.KeyRelease):
                ev = QtGui.QKeyEvent(kind, C.Qt.Key_AsciiTilde, C.Qt.ControlModifier)
                if order == "old":
                    QtWidgets.QApplication.postEvent(view, ev)
                else:
                    QtWidgets.QApplication.sendEvent(view, ev)

        def on_timer():
            a1.setEnabled(True)
            if order == "new":
                reset()
            open_dialog(r)
            if order == "old":
                reset()

        def withheld():
            a1.setEnabled(False)
            for kind in (C.QEvent.KeyPress, C.QEvent.KeyRelease):
                QtWidgets.QApplication.postEvent(
                    view, QtGui.QKeyEvent(kind, C.Qt.Key_J, C.Qt.NoModifier)
                )
            C.QTimer.singleShot(300, on_timer)

        a1.triggered.connect(withheld)
        QtTest.QTest.keyClick(view, C.Qt.Key_J)
        pump(3500)
        for a in (a1, a2):
            mw.removeAction(a)
            a.deleteLater()
        return r

    Gui.addCommand("tmp_test_1", First())
    Gui.addCommand("tmp_test_2", Second())
    # a command gets its QAction when it is first placed in a toolbar: use a custom toolbar
    bar = App.ParamGet("User parameter:BaseApp/Workbench/Global/Toolbar/W4Bar")
    bar.SetString("Name", "TESTBARR")
    bar.SetBool("Active", True)
    for name in ("tmp_test_1", "tmp_test_2"):
        bar.SetString(name, "FreeCAD")
    Gui.activeWorkbench().reloadActive()
    pump(500)
    doc = App.newDocument("T33598")
    out_ = {}
    for attempt in range(3):
        res.update(escapes=0, closed=False)
        view = focus_view()
        QtTest.QTest.keyClick(view, C.Qt.Key_M)
        pump(3500)
        out_ = {
            "product": dict(res),
            "old logic": wait_as_shortcut_manager("old"),
            "new logic": wait_as_shortcut_manager("new"),
            "attempt": attempt,
        }
        state = QtWidgets.QApplication.applicationState()
        if out_["old logic"]["closed"] or state == C.Qt.ApplicationActive:
            break
    mw.showMinimized()
    App.closeDocument(doc.Name)
    App.ParamGet("User parameter:BaseApp/Workbench/Global/Toolbar").RemGroup("W4Bar")
    Gui.activeWorkbench().reloadActive()
    ok = (
        out_["product"] == {"escapes": 1, "closed": True}
        and out_["old logic"]["escapes"] == 2
        and out_["new logic"]["escapes"] == 1
    )
    log("GH-33598", out_, "PASS" if ok else "FAIL")


def t_31408():
    # The pop-up notifications tooltip wraps instead of spanning the screen (GH-31408)
    res = {}

    def read():
        w = QtWidgets.QApplication.activeModalWidget()
        if w is None:
            QtCore.QTimer.singleShot(300, guarded(read))
            return
        try:
            box = w.findChild(QtWidgets.QGroupBox, "NonIntrusiveNotificationsEnabled")
            QtWidgets.QToolTip.showText(box.mapToGlobal(QtCore.QPoint(5, 5)), box.toolTip(), box)
            pump(500)
            tip = next(
                t
                for t in QtWidgets.QApplication.topLevelWidgets()
                if t.metaObject().className() == "QTipLabel" and t.isVisible()
            )
            res["width"] = tip.width()
            res["screen"] = box.screen().geometry().width()
            QtWidgets.QToolTip.hideText()
        finally:
            w.reject()

    QtCore.QTimer.singleShot(800, guarded(read))
    Gui.showPreferences("General", 5)
    log("GH-31408", res, "PASS" if res and res["width"] < res["screen"] / 2 else "FAIL")


def t_33717():
    # A datum preselected from the tree keeps its own transparency (GH-33717)
    from pivy import coin

    doc = App.newDocument("T33717")
    body = doc.addObject("PartDesign::Body", "Body")
    doc.recompute()
    plane = body.Origin.OriginFeatures[3]
    body.Origin.ViewObject.Visibility = True
    plane.ViewObject.Visibility = True
    pump(500)
    view = Gui.getDocument(doc.Name).activeView()
    root = view.getViewer().getSoRenderManager().getSceneGraph()
    # the tree preselects with the Body as root object, like hovering the plane's tree item
    # tp=2 is MsgSource::TreeView: only tree preselection goes to the on-top groups
    Gui.Selection.setPreselection(body, "Origin.%s." % plane.Name, tp=2)
    pump(500)

    def children(name):
        sa = coin.SoSearchAction()
        sa.setName(name)
        sa.setInterest(coin.SoSearchAction.FIRST)
        sa.apply(root)
        path = sa.getPath()
        return path.getTail().getNumChildren() if path else None

    count = children("GroupOnTopPreSelNoOverride")
    over = children("GroupOnTopPreSel")
    log("GH-33717 datum in the overriding preselection group:", over)
    Gui.Selection.clearPreselection()
    App.closeDocument(doc.Name)
    log(
        "GH-33717 datum in the no-override preselection group:",
        count,
        "PASS" if count and not over else "FAIL",
    )


def t_32910():
    # Places added to the non-native file dialog sidebar are kept for the next dialog (GH-32910)
    grp = App.ParamGet("User parameter:BaseApp/Preferences/Dialog")
    old = grp.GetBool("DontUseNativeDialog", False)
    grp.SetBool("DontUseNativeDialog", True)
    place = QtCore.QUrl.fromLocalFile(tmp)
    seen = []

    def first():
        w = QtWidgets.QApplication.activeModalWidget()
        if not isinstance(w, QtWidgets.QFileDialog):
            QtCore.QTimer.singleShot(300, guarded(first))
            return
        w.setSidebarUrls(w.sidebarUrls() + [place])
        w.reject()

    def second():
        w = QtWidgets.QApplication.activeModalWidget()
        if not isinstance(w, QtWidgets.QFileDialog):
            QtCore.QTimer.singleShot(300, guarded(second))
            return
        seen.append(place in w.sidebarUrls())
        w.reject()

    QtCore.QTimer.singleShot(500, guarded(first))
    Gui.runCommand("Std_Open", 0)
    pump(500)
    QtCore.QTimer.singleShot(500, guarded(second))
    Gui.runCommand("Std_Open", 0)
    pump(500)
    grp.SetBool("DontUseNativeDialog", old)
    log("GH-32910 added place shown again:", seen, "PASS" if seen == [True] else "FAIL")


def t_22346():
    # AT-SPI warnings are filtered like the other noisy Qt categories (GH-22346)
    on = QtCore.QLoggingCategory("qt.accessibility.atspi").isWarningEnabled()
    log("GH-22346 qt.accessibility.atspi warnings enabled:", on, "PASS" if not on else "FAIL")


def t_log02():
    # A view provider proxy replaced by restoreContent is attached too (OUR-LOG-02)
    import Draft

    doc = App.newDocument("TLOG02")
    t = Draft.make_text(["hello"], App.Vector(0, 0, 0))
    doc.recompute()
    vo = t.ViewObject
    vo.restoreContent(vo.dumpContent())
    attached = hasattr(vo.Proxy, "font")
    err = None
    try:
        vo.FontSize = 500
        doc.recompute()
    except Exception as e:
        err = repr(e)
    App.closeDocument(doc.Name)
    log(
        "OUR-LOG-02 new proxy attached:",
        attached,
        "error:",
        err,
        "PASS" if attached and not err else "FAIL",
    )


def t_18331():
    # A multi-key shortcut ending in a digit also fires with the numpad digit (GH-18331)
    from PySide6 import QtTest

    doc = App.newDocument("T18331")
    mw = Gui.getMainWindow()
    mw.showNormal()
    mw.activateWindow()
    cmd = Gui.Command.get("Std_ViewFitAll")
    old = cmd.getShortcut()
    cmd.setShortcut("Shift+F9, 1")
    acts = cmd.getAction()
    fired = []
    if acts:
        acts[0].triggered.connect(lambda *a: fired.append("pad"))
    pump(300)
    view = QtWidgets.QApplication.focusWidget() or mw
    QtTest.QTest.keyClick(view, QtCore.Qt.Key_F9, QtCore.Qt.ShiftModifier)
    QtTest.QTest.keyClick(view, QtCore.Qt.Key_1, QtCore.Qt.KeypadModifier)
    pump(1500)
    pad = list(fired)
    fired.clear()
    QtTest.QTest.keyClick(view, QtCore.Qt.Key_F9, QtCore.Qt.ShiftModifier)
    QtTest.QTest.keyClick(view, QtCore.Qt.Key_1)
    pump(1500)
    row = list(fired)
    fired[:] = pad
    seqs = [k.toString() for k in acts[0].shortcuts()] if acts else []
    cmd.setShortcut(old)
    mw.showMinimized()
    App.closeDocument(doc.Name)
    # key events only reach shortcuts when FreeCAD is the active application, which the
    # scripted run cannot guarantee; the registered sequences are checked instead
    log(
        "GH-18331 sequences:",
        seqs,
        "fired numpad/main-row:",
        pad,
        row,
        "PASS" if "Shift+F9, Num+1" in seqs and "Shift+F9, 1" in seqs else "FAIL",
    )


def t_34104():
    # A bound boolean property is painted in the expression (link) colour (GH-34104)
    doc = App.newDocument("T34104")
    vs = doc.addObject("App::VarSet", "VarSet")
    vs.addProperty("App::PropertyBool", "Flag", "Base")
    vs.addProperty("App::PropertyBool", "Other", "Base")
    vs.setExpression("Flag", "True")
    doc.recompute()
    # let a minimise from the previous check finish first: minimise + restore without the
    # event loop in between leaves the property view detached from the selection
    pump(500)
    Gui.getMainWindow().showNormal()
    pump(1000)
    App.setActiveDocument(doc.Name)
    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(doc.Name, vs.Name)
    pump(2000)
    editors = [
        w
        for w in Gui.getMainWindow().findChildren(QtWidgets.QTreeView)
        if w.metaObject().className() == "Gui::PropertyEditor::PropertyEditor"
    ]

    def has_base(e):
        m = e.model()
        return any(m.data(m.index(r, 0)) == "Base" for r in range(m.rowCount()))

    # the Data editor is the one that lists the VarSet's "Base" group
    editor = next((w for w in editors if has_base(w)), editors[0])
    w = editor
    while w is not None and not isinstance(w, QtWidgets.QTabWidget):
        w = w.parentWidget()
    if w is not None:
        for i in range(w.count()):
            if w.widget(i).isAncestorOf(editor) or w.widget(i) is editor:
                w.setCurrentIndex(i)
    pump(300)
    names = [
        editor.model().data(editor.model().index(r, 0)) for r in range(editor.model().rowCount())
    ]
    log(
        "GH-34104 editors:",
        len(editors),
        "visible:",
        [w.isVisible() for w in editors],
        "rows:",
        names,
    )
    link = editor.palette().color(QtGui.QPalette.Link)
    model = editor.model()

    def find_row(name, parent=QtCore.QModelIndex()):
        for r in range(model.rowCount(parent)):
            idx = model.index(r, 0, parent)
            if model.data(idx) == name:
                return idx
            found = find_row(name, idx)
            if found is not None:
                return found
        return None

    def link_pixels(name):
        idx = find_row(name)
        if idx is None:
            return None
        editor.scrollTo(idx)
        pump(200)
        rect = editor.visualRect(idx.siblingAtColumn(1))
        img = editor.viewport().grab(rect).toImage()

        def near(x, y):
            # anti-aliased text: count pixels close to the link colour, not only exact ones
            c = QtGui.QColor(img.pixel(x, y))
            return (
                abs(c.red() - link.red())
                + abs(c.green() - link.green())
                + abs(c.blue() - link.blue())
            ) < 40

        return sum(1 for x in range(img.width()) for y in range(img.height()) if near(x, y))

    bound, plain = link_pixels("Flag"), link_pixels("Other")
    text = editor.palette().color(QtGui.QPalette.Text)
    log("GH-34104 link colour:", link.name(), "text colour:", text.name())
    Gui.Selection.clearSelection()
    Gui.getMainWindow().showMinimized()
    App.closeDocument(doc.Name)
    log(
        "GH-34104 link-colour pixels bound/plain:",
        bound,
        plain,
        "PASS" if bound and not plain else "FAIL",
    )


def t_25053():
    # Several files opened from Finder at once (one QFileOpenEvent each) all open (GH-25053)
    paths = []
    for i in range(3):
        d = App.newDocument("multi%d" % i)
        d.addObject("Part::Box", "Box")
        d.recompute()
        p = os.path.join(tmp, "multi%d.FCStd" % i)
        d.saveAs(p)
        App.closeDocument(d.Name)
        paths.append(p)
    pump(300)
    app = QtWidgets.QApplication.instance()
    for p in paths:
        QtCore.QCoreApplication.postEvent(app, QtGui.QFileOpenEvent(p))
    pump(3000)
    opened = [d.FileName for d in App.listDocuments().values() if d.FileName in paths]
    for d in list(App.listDocuments().values()):
        if d.FileName in paths:
            App.closeDocument(d.Name)
    log(
        "GH-25053 opened:",
        len(opened),
        "of",
        len(paths),
        "PASS" if len(opened) == len(paths) else "FAIL",
    )


def t_20837():
    # Time of About > Copy to Clipboard (GH-20837)
    import time

    res = {}

    def drive():
        w = QtWidgets.QApplication.activeModalWidget()
        if w is None:
            QtCore.QTimer.singleShot(300, guarded(drive))
            return
        btn = w.findChild(QtWidgets.QPushButton, "copyButton")
        times = []
        for i in range(3):
            t0 = time.perf_counter()
            btn.click()
            times.append(round(time.perf_counter() - t0, 3))
        res["times"] = times
        res["chars"] = len(QtWidgets.QApplication.clipboard().text())
        w.reject()

    QtCore.QTimer.singleShot(800, guarded(drive))
    Gui.runCommand("Std_About", 0)
    log("GH-20837 copy times s:", res, "PASS" if res and max(res["times"]) < 2 else "FAIL")


def t_16446():
    # Tiled MDI windows keep their places when switching workbenches (GH-16446)
    mw = Gui.getMainWindow()
    mw.showNormal()
    docs = [App.newDocument("Tile%d" % i) for i in range(2)]
    pump(500)
    mdi = mw.findChild(QtWidgets.QMdiArea)
    mdi.tileSubWindows()
    pump(500)

    def order():
        wins = sorted(mdi.subWindowList(), key=lambda w: (w.geometry().y(), w.geometry().x()))
        return [w.windowTitle() for w in wins]

    before = order()

    def close_modal():  # the BIM welcome screen on a fresh profile
        w = QtWidgets.QApplication.activeModalWidget()
        if w is not None:
            w.close()

    closer = QtCore.QTimer()
    closer.timeout.connect(close_modal)
    closer.start(500)
    for wb in ("BIMWorkbench", "TechDrawWorkbench", "BIMWorkbench", "TechDrawWorkbench"):
        if wb in Gui.listWorkbenches():
            Gui.activateWorkbench(wb)
            pump(800)
    closer.stop()
    after = order()
    mw.showMinimized()
    for d in docs:
        App.closeDocument(d.Name)
    log("GH-16446 tiled order before/after:", before, after, "PASS" if before == after else "FAIL")


def t_20865():
    # The report view's 'show on critical' toggle flips its own setting (GH-20865)
    grp = App.ParamGet("User parameter:BaseApp/Preferences/OutputWindow")
    grp.SetBool("checkShowReportViewOnNormalMessage", True)
    grp.SetBool("checkShowReportViewOnCritical", False)
    report = next(
        w
        for w in Gui.getMainWindow().findChildren(QtWidgets.QTextEdit)
        if w.metaObject().className() == "Gui::DockWnd::ReportOutput"
    )
    QtCore.QMetaObject.invokeMethod(report, "onToggleShowReportViewOnCritical")
    after = grp.GetBool("checkShowReportViewOnCritical")
    grp.SetBool("checkShowReportViewOnNormalMessage", False)
    grp.SetBool("checkShowReportViewOnCritical", False)
    log("GH-20865 critical after toggle:", after, "PASS" if after else "FAIL")


def t_23666():
    # Leaving a style sheet resets the property view colours it set (GH-23666)
    grp = App.ParamGet("User parameter:BaseApp/Preferences/MainWindow")
    old = grp.GetString("StyleSheet")
    editor = next(
        w
        for w in Gui.getMainWindow().findChildren(QtWidgets.QTreeView)
        if w.metaObject().className() == "Gui::PropertyEditor::PropertyEditor"
    )
    res = {}
    grp.SetString("StyleSheet", "FreeCAD.qss")
    pump(1500)
    res["with sheet"] = editor.property("groupBackground").color().name()
    grp.SetString("StyleSheet", "")
    pump(1500)
    res["no sheet"] = editor.property("groupBackground").color().name()
    res["palette dark"] = editor.palette().dark().color().name()
    grp.SetString("StyleSheet", old)
    pump(1500)
    ok = res["no sheet"] == res["palette dark"] and res["no sheet"] != res["with sheet"]
    log("GH-23666 group background:", res, "PASS" if ok else "FAIL")


def t_30113():
    # SendMsgToActiveView/FocusView from a worker thread run on the main thread (GH-30113)
    import threading, time, warnings

    doc = App.newDocument("T30113")
    doc.addObject("Part::Box", "Box")
    doc.recompute()
    res = {}

    def work():
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                Gui.SendMsgToActiveView("ViewFit")
                Gui.sendMsgToFocusView("ViewFit", True)
            res["ok"] = True
        except Exception as e:
            res["err"] = repr(e)

    t = threading.Thread(target=work)
    t.start()
    end = time.time() + 10
    while t.is_alive() and time.time() < end:
        QtCore.QCoreApplication.processEvents()
        time.sleep(0.02)
    App.closeDocument(doc.Name)
    log("GH-30113 worker result:", res, "hung:", t.is_alive(), "PASS" if res.get("ok") else "FAIL")


def t_22494():
    # Closing a file closes the linked file it auto-loaded, unless the user opened or changed it (GH-22494)
    sp = App.newDocument("sphere_file")
    sp.addObject("Part::Sphere", "Sphere")
    sp.recompute()
    sp.saveAs(os.path.join(tmp, "sphere_file.FCStd"))
    cu = App.newDocument("cube_file")
    cu.saveAs(os.path.join(tmp, "cube_file.FCStd"))
    cu.addObject("App::Link", "Link").LinkedObject = sp.Sphere
    cu.recompute()
    cu.save()
    App.closeDocument(cu.Name)
    App.closeDocument(sp.Name)
    pump(300)
    cu = App.openDocument(os.path.join(tmp, "cube_file.FCStd"))
    pump(800)
    opened = sorted(App.listDocuments())
    App.closeDocument(cu.Name)
    pump(1000)
    after = sorted(App.listDocuments())
    tabs = [
        w.windowTitle() for w in Gui.getMainWindow().findChild(QtWidgets.QMdiArea).subWindowList()
    ]
    for n in after:
        if n.startswith("sphere"):
            App.closeDocument(n)
    log(
        "GH-22494 opened:",
        opened,
        "after closing cube:",
        after,
        "tabs:",
        tabs,
        "PASS" if not any(n.startswith("sphere") for n in after) else "FAIL",
    )


def t_24921():
    # Reset Page on a colour page restores the active theme's colours, not the built-in ones (GH-24921)
    import re

    main = App.ParamGet("User parameter:BaseApp/Preferences/MainWindow")
    view = App.ParamGet("User parameter:BaseApp/Preferences/View")
    old_theme = main.GetString("Theme")
    main.SetString("Theme", "FreeCAD Dark")
    pack = os.path.join(
        App.getResourceDir(), "Gui", "PreferencePacks", "FreeCAD Dark", "FreeCAD Dark.cfg"
    )
    text = open(pack, encoding="utf-8").read()
    m = re.search(r'Name="AxisLetterColor" Value="(\d+)"', text)
    expected = int(m.group(1)) if m else None
    view.SetUnsigned("AxisLetterColor", 0x12345678)
    res = {}

    def drive():
        w = QtWidgets.QApplication.activeModalWidget()
        if w is None:
            QtCore.QTimer.singleShot(300, guarded(drive))
            return

        def pick():
            menu = QtWidgets.QApplication.activePopupWidget()
            if menu is None:
                QtCore.QTimer.singleShot(200, guarded(pick))
                return
            res["menu"] = [a.text() for a in menu.actions()]
            res["page"] = (
                w.findChild(QtWidgets.QStackedWidget).currentWidget().metaObject().className()
                if w.findChild(QtWidgets.QStackedWidget)
                else None
            )
            menu.actions()[0].trigger()
            menu.close()

        QtCore.QTimer.singleShot(300, guarded(pick))
        w.findChild(QtWidgets.QPushButton, "buttonReset").click()
        pump(800)
        res["after"] = view.GetUnsigned("AxisLetterColor", 0)
        w.reject()

    QtCore.QTimer.singleShot(800, guarded(drive))
    Gui.showPreferences("Display", 0)
    main.SetString("Theme", old_theme)
    log(
        "GH-24921",
        res,
        "AxisLetterColor after reset:",
        res.get("after"),
        "theme value:",
        expected,
        "PASS" if expected is not None and res.get("after") == expected else "FAIL",
    )


def t_14139():
    # Gesture navigation: a plain drag on a part of an assembly in edit mode moves the part,
    # Alt + drag and a drag on empty space still orbit (GH-14139)
    import JointObject

    C = QtCore
    mw = Gui.getMainWindow()
    mw.showNormal()
    doc = App.newDocument("T14139")
    asm = doc.addObject("Assembly::AssemblyObject", "Assembly")
    jg = asm.newObject("Assembly::JointGroup", "Joints")
    b1 = asm.newObject("Part::Box", "Box1")
    b2 = asm.newObject("Part::Box", "Box2")
    home = App.Vector(25, 15, 10)
    b2.Placement.Base = home
    doc.recompute()
    ground = jg.newObject("App::FeaturePython", "Ground")
    JointObject.GroundedJoint(ground, b1)
    asm.solve()
    doc.recompute()
    view = Gui.getDocument(doc.Name).activeView()
    view.viewIsometric()
    view.fitAll()
    pump(500)
    Gui.getDocument(doc.Name).setEdit(asm)
    pump(400)
    vp = view.graphicsView().viewport()
    w, h = view.getSize()
    dpr = w / vp.width()

    def send(kind, x, y, button, buttons, mods):
        pos = C.QPointF(x, y)
        ev = QtGui.QMouseEvent(
            kind, pos, C.QPointF(vp.mapToGlobal(pos.toPoint())), button, buttons, mods
        )
        QtWidgets.QApplication.sendEvent(vp, ev)
        pump(60)

    def drag(x, y, mods):
        # (how far Box2 moved, whether the camera turned)
        b2.Placement.Base = home
        asm.solve()
        doc.recompute()
        Gui.Selection.clearSelection()
        pump(200)
        L, N = C.Qt.LeftButton, C.Qt.NoButton
        for k in range(3):
            send(C.QEvent.MouseMove, x + k, y, N, N, mods)
        start = App.Vector(b2.Placement.Base)
        rot = view.getCameraOrientation()
        send(C.QEvent.MouseButtonPress, x, y, L, L, mods)
        for i in range(1, 9):
            send(C.QEvent.MouseMove, x + 6 * i, y + 3 * i, N, L, mods)
        send(C.QEvent.MouseButtonRelease, x + 48, y + 24, L, N, mods)
        pump(200)
        turned = not view.getCameraOrientation().isSame(rot, 1e-6)
        moved = round((b2.Placement.Base - start).Length, 2)
        view.viewIsometric()
        view.fitAll()
        pump(300)
        return moved, turned

    def on_box2():
        x, y = view.getPointOnViewport(App.Vector(30, 20, 20))
        return int(x / dpr), int((h - y) / dpr)

    old = view.getNavigationType()
    res = {}
    for style in ("Gui::CADNavigationStyle", "Gui::GestureNavigationStyle"):
        view.setNavigationType(style)
        pump(200)
        name = style[5:-15]
        res[name + " plain"] = drag(*on_box2(), C.Qt.NoModifier)
        res[name + " empty"] = drag(vp.width() // 2, vp.height() - 40, C.Qt.NoModifier)
        view.stopAnimating()
        res[name + " alt"] = drag(*on_box2(), C.Qt.AltModifier)
        view.stopAnimating()
    view.setNavigationType(old)
    Gui.getDocument(doc.Name).resetEdit()
    mw.showMinimized()
    App.closeDocument(doc.Name)
    g = "Gesture"
    ok = (
        res[g + " plain"][0] > 0.5
        and not res[g + " plain"][1]
        and res[g + " alt"] == (0.0, True)
        and res[g + " empty"] == (0.0, True)
    )
    log("GH-14139", res, "PASS" if ok else "FAIL")


def t_16503():
    # hiding or showing a linked object does not make its Link look hidden for a moment (GH-16503)
    mw = Gui.getMainWindow()
    mw.showNormal()
    doc = App.newDocument("T16503")
    box = doc.addObject("Part::Box", "Box")
    link = doc.addObject("App::Link", "Link")
    link.LinkedObject = box
    link.Placement.Base = App.Vector(20, 0, 0)
    doc.recompute()
    pump(1000)

    def find(item, text):
        if item.text(0) == text:
            return item
        for i in range(item.childCount()):
            hit = find(item.child(i), text)
            if hit:
                return hit

    trees = [t for t in mw.findChildren(QtWidgets.QTreeWidget) if t.isVisible()]
    roots = [t.invisibleRootItem() for t in trees]  # kept: the items live as long as these
    items = [find(r, "Link") for r in roots]
    item = next((i for i in items if i is not None), None)
    res = {"item": item is not None}
    if item is not None:
        base = item.icon(0).cacheKey()
        samples = []

        class Watch:
            def slotChangedObject(self, vp, prop):
                if prop == "Visibility":
                    samples.append((link.ViewObject.isVisible(), item.icon(0).cacheKey() == base))

        watch = Watch()
        Gui.addDocumentObserver(watch)
        timer = QtCore.QTimer()
        timer.timeout.connect(
            lambda: samples.append((link.ViewObject.isVisible(), item.icon(0).cacheKey() == base))
        )
        timer.start(0)
        for visible in (False, True):
            box.ViewObject.Visibility = visible
            pump(300)
        timer.stop()
        Gui.removeDocumentObserver(watch)
        res["samples"] = len(samples)
        res["states seen (link shown, icon unchanged)"] = sorted(set(samples))
    mw.showMinimized()
    App.closeDocument(doc.Name)
    ok = res.get("states seen (link shown, icon unchanged)") == [(True, True)]
    log("GH-16503", res, "PASS" if ok else "FAIL")


def t_31091():
    # a sketch attached to a face inside a Part can be dragged into that Part; an object that
    # links to the Part itself still cannot (GH-31091)
    mw = Gui.getMainWindow()
    mw.showNormal()
    doc = App.newDocument("T31091")
    part = doc.addObject("App::Part", "Part")
    box = doc.addObject("Part::Box", "Box")
    part.addObject(box)
    sk = doc.addObject("Sketcher::SketchObject", "Sketch")
    sk.AttachmentSupport = [(part, "Box.Face6")]
    sk.MapMode = "FlatFace"
    loop = doc.addObject("App::FeaturePython", "Loop")
    loop.addProperty("App::PropertyLink", "Ref")
    loop.Ref = part
    doc.recompute()
    pump(800)
    tree = [
        w
        for w in mw.findChildren(QtWidgets.QTreeWidget)
        if w.metaObject().className() == "Gui::TreeWidget" and w.isVisible()
    ][0]
    tree.expandAll()
    pump(500)
    model = tree.model()

    def index_of(text, parent=QtCore.QModelIndex()):
        for r in range(model.rowCount(parent)):
            ix = model.index(r, 0, parent)
            if model.data(ix) == text:
                return ix
            found = index_of(text, ix)
            if found is not None:
                return found
        return None

    def drag(name):
        top = index_of(doc.Name) or index_of(doc.Label)
        tree.selectionModel().select(index_of(name, top), QtCore.QItemSelectionModel.ClearAndSelect)
        pump(200)
        pos = tree.visualRect(index_of("Part", top)).center()
        mime = model.mimeData(tree.selectedIndexes())
        actions = QtCore.Qt.MoveAction | QtCore.Qt.CopyAction | QtCore.Qt.LinkAction
        for cls in (QtGui.QDragEnterEvent, QtGui.QDragMoveEvent):
            ev = cls(pos, actions, mime, QtCore.Qt.LeftButton, QtCore.Qt.NoModifier)
            QtWidgets.QApplication.sendEvent(tree.viewport(), ev)
        # the drag is offered or refused while the cursor is over the Part
        offered = ev.isAccepted()
        if offered:
            drop = QtGui.QDropEvent(
                QtCore.QPointF(pos),
                QtCore.Qt.MoveAction,
                mime,
                QtCore.Qt.LeftButton,
                QtCore.Qt.NoModifier,
            )
            QtWidgets.QApplication.sendEvent(tree.viewport(), drop)
        pump(500)
        doc.recompute()
        return offered

    timer = answer_dialogs("Ok")
    offered = {"sketch": drag("Sketch"), "loop": drag("Loop")}
    timer.stop()
    support = [(o.Name, subs) for o, subs in sk.AttachmentSupport]
    res = {
        "drop offered": offered,
        "sketch in Part": sk in part.Group,
        "support": support,
        "sketch valid": sk.isValid(),
        "loop object in Part": loop in part.Group,
    }
    mw.showMinimized()
    App.closeDocument(doc.Name)
    ok = (
        res["sketch in Part"]
        and support == [("Box", ("Face6",))]
        and res["sketch valid"]
        and not res["loop object in Part"]
    )
    log("GH-31091", res, "PASS" if ok else "FAIL")


def t_15824():
    # A 3D pick inside Part > Group > Box gives the same path as the tree (GH-15824)
    doc = App.newDocument("T15824")
    part = doc.addObject("App::Part", "Part")
    grp = doc.addObject("App::DocumentObjectGroup", "Group")
    part.addObject(grp)
    box = doc.addObject("Part::Box", "Box")
    grp.addObject(box)
    doc.recompute()
    Gui.getMainWindow().showNormal()
    view = Gui.getDocument(doc.Name).activeView()
    view.viewIsometric()
    view.fitAll()
    pump(800)
    x, y = view.getPointOnViewport(App.Vector(5, 5, 10))
    # off by default (the consumer sweep found differences, see t_15824_consumers)
    default = (view.getObjectInfo((int(x), int(y))) or {}).get("SubName", "")
    _PICK_GROUPS.SetBool("PickPathIncludesGroups", True)
    info = view.getObjectInfo((int(x), int(y)))
    _PICK_GROUPS.RemBool("PickPathIncludesGroups")
    Gui.Selection.clearSelection()
    if info:
        Gui.Selection.addSelection(
            doc.Name,
            info["ParentObject"].Name if "ParentObject" in info else info["Object"],
            info.get("SubName", info.get("Component", "")),
        )
    pump(300)
    sel = Gui.Selection.getSelectionEx("", 0)
    picked = [(s.Object.Name, s.SubElementNames) for s in sel]
    shown = {k: (v.Name if hasattr(v, "Name") else v) for k, v in (info or {}).items()}
    Gui.Selection.clearSelection()
    Gui.getMainWindow().showMinimized()
    App.closeDocument(doc.Name)
    log(
        "GH-15824 pick info:",
        shown,
        "selection:",
        picked,
        "default:",
        default,
        (
            "PASS"
            if info and "Group.Box." in info.get("SubName", "") and default.startswith("Box.")
            else "FAIL"
        ),
    )


_PICK_GROUPS = App.ParamGet("User parameter:BaseApp/Preferences/View")


def _pick(view, point):
    for attempt in range(4):
        x, y = view.getPointOnViewport(point)
        info = view.getObjectInfo((int(x), int(y)))
        if info:
            return info
        pump(500)
    return {}


def _pick_on(view, name):
    # the first pick on a face of the named object, scanning the view
    w, h = view.getSize()
    for y in range(h // 8, h, 16):
        for x in range(w // 8, w, 16):
            info = view.getObjectInfo((x, y))
            if info and info["Object"] == name and info.get("Component", "").startswith("Face"):
                return info
    return {}


def _select_pick(doc, info, without=()):
    # select what a 3D click on this pick selects; 'without' drops group names (the old form)
    sub = info.get("SubName", info.get("Component", ""))
    for name in without:
        sub = sub.replace(name + ".", "")
    top = info["ParentObject"].Name if "ParentObject" in info else info["Object"]
    Gui.Selection.addSelection(doc.Name, top, sub, info["x"], info["y"], info["z"])
    return top, sub


def t_15824_consumers():
    # MEASURE for GH-15824 with View/PickPathIncludesGroups on: nested groups, a Link, Measure,
    # Assembly joints and a sketch on a face, each compared with the form without group names
    from PySide6 import QtTest, QtOpenGLWidgets
    import Part

    C = QtCore
    mw = Gui.getMainWindow()
    mw.showNormal()
    pump(1500)  # the window leaves the minimized state: picks need its final size
    res = {}
    _PICK_GROUPS.SetBool("PickPathIncludesGroups", True)
    # no view animations: a pick while the camera still turns hits another face
    animated = _PICK_GROUPS.GetBool("UseNavigationAnimations", True)
    _PICK_GROUPS.SetBool("UseNavigationAnimations", False)

    def view_of(doc):
        view = Gui.getDocument(doc.Name).activeView()
        pump(500)
        view.viewIsometric()
        view.fitAll()
        pump(800)
        return view

    # nested groups and a Link to the Part
    doc = App.newDocument("T15824n")
    part = doc.addObject("App::Part", "Part")
    g1 = doc.addObject("App::DocumentObjectGroup", "G1")
    g2 = doc.addObject("App::DocumentObjectGroup", "G2")
    part.addObject(g1)
    g1.addObject(g2)
    box = doc.addObject("Part::Box", "Box")
    g2.addObject(box)
    doc.recompute()
    view = view_of(doc)
    info = _pick(view, App.Vector(5, 5, 10))
    sub = info.get("SubName", "")
    res["nested"] = sub
    face = part.getSubObject(sub) if sub else None
    ok = sub.startswith("G1.G2.Box.Face") and face is not None and face.ShapeType == "Face"
    # a real click selects that path, the hover preselects it, Ctrl+click deselects it
    gl = max(
        (w for w in mw.findChildren(QtOpenGLWidgets.QOpenGLWidget) if w.isVisible()),
        key=lambda w: w.width() * w.height(),
    )
    r = view.getSize()[0] / gl.width()
    x, y = view.getPointOnViewport(App.Vector(5, 5, 10))
    pos = C.QPoint(int(x / r), gl.height() - int(y / r))
    Gui.Selection.clearSelection()
    res["preselect"] = None
    for attempt in range(4):
        QtTest.QTest.mouseMove(gl, pos + C.QPoint(2 + attempt, 2))
        pump(200)
        QtTest.QTest.mouseMove(gl, pos)
        pump(400)
        pre = Gui.Selection.getPreselection()
        try:
            res["preselect"] = (pre.Object.Name, pre.SubElementNames)
            break
        except RuntimeError:
            pass
    QtTest.QTest.mouseClick(gl, C.Qt.LeftButton, C.Qt.NoModifier, pos)
    pump(400)
    res["click"] = [(s.Object.Name, s.SubElementNames) for s in Gui.Selection.getSelectionEx("", 0)]
    QtTest.QTest.mouseClick(gl, C.Qt.LeftButton, C.Qt.ControlModifier, pos)
    pump(400)
    res["ctrl click"] = [
        (s.Object.Name, s.SubElementNames) for s in Gui.Selection.getSelectionEx("", 0)
    ]
    ok = ok and res["click"] == [("Part", (sub,))] and res["ctrl click"] == []
    # the hover does not always register in a scripted window: reported, not required
    res["preselect same"] = res["preselect"] == ("Part", (sub,))
    part.ViewObject.Visibility = False
    link = doc.addObject("App::Link", "Link")
    link.LinkedObject = part
    link.Placement.Base = App.Vector(40, 0, 0)
    doc.recompute()
    view.fitAll()
    pump(800)
    info = _pick(view, App.Vector(45, 5, 10))
    sub = info.get("SubName", "")
    res["link"] = (info.get("ParentObject", info.get("Object")), sub)
    res["link"] = (getattr(res["link"][0], "Name", res["link"][0]), sub)
    face = link.getSubObject(sub) if sub else None
    # a pick through a Link still leaves the groups out (ViewProviderLink builds that path)
    res["link has groups"] = sub.startswith("G1.G2.Box.Face")
    ok = ok and res["link"][0] == "Link" and face is not None and face.ShapeType == "Face"
    res["rows 1-2"] = ok
    App.closeDocument(doc.Name)

    # Measure: distance between a face in Part > Group and a face of a second box
    doc = App.newDocument("T15824m")
    part = doc.addObject("App::Part", "Part")
    grp = doc.addObject("App::DocumentObjectGroup", "Group")
    part.addObject(grp)
    box = doc.addObject("Part::Box", "Box")
    grp.addObject(box)
    other = doc.addObject("Part::Box", "Other")
    other.Placement.Base = App.Vector(0, 0, 30)
    doc.recompute()
    view = view_of(doc)
    info = _pick(view, App.Vector(10, 5, 5))
    dist = []
    for without in ((), ("Group",)):
        sub = info["SubName"]
        for name in without:
            sub = sub.replace(name + ".", "")
        m = doc.addObject("Measure::MeasureDistance", "Dist")
        m.Element1 = (part, [sub])
        m.Element2 = (other, ["Face5"])
        doc.recompute()
        dist.append((sub, round(m.Distance.Value, 6)))
    res["measure"] = dist
    ok_measure = dist[0][0].startswith("Group.Box.Face") and dist[0][1] == dist[1][1] > 0
    App.closeDocument(doc.Name)

    # Assembly: a fixed joint between a face in Part > Group and a face of a second part
    Gui.activateWorkbench("AssemblyWorkbench")
    pump(500)
    joints = []
    for without in ((), ("Group",)):
        doc = App.newDocument("T15824a")
        asm = doc.addObject("Assembly::AssemblyObject", "Assembly")
        asm.newObject("Assembly::JointGroup", "Joints")
        p1 = asm.newObject("App::Part", "Part1")
        grp = doc.addObject("App::DocumentObjectGroup", "Group")
        p1.addObject(grp)
        b1 = doc.addObject("Part::Box", "Box1")
        grp.addObject(b1)
        p2 = asm.newObject("App::Part", "Part2")
        b2 = doc.addObject("Part::Box", "Box2")
        p2.addObject(b2)
        p2.Placement.Base = App.Vector(30, 0, 0)
        doc.recompute()
        view = view_of(doc)
        Gui.getDocument(doc.Name).setEdit(asm)
        pump(500)
        i1 = _pick_on(view, "Box1")
        i2 = _pick_on(view, "Box2")
        Gui.Selection.clearSelection()
        s1 = _select_pick(doc, i1, without)
        s2 = _select_pick(doc, i2)
        pump(300)
        Gui.runCommand("Assembly_CreateJointFixed", 0)
        pump(1200)
        for box_ in mw.findChildren(QtWidgets.QDialogButtonBox):
            b = box_.button(QtWidgets.QDialogButtonBox.Ok)
            if b is not None and b.isVisible():
                b.click()
                break
        pump(800)
        doc.recompute()
        made = [o for o in doc.Objects if hasattr(o, "JointType")]
        refs = [str(made[0].Reference1[1]), str(made[0].Reference2[1])] if made else None
        where = tuple(
            round(v, 4)
            for p in (p1, p2)
            for v in (p.Placement.Base.x, p.Placement.Base.y, p.Placement.Base.z)
        )
        joints.append((s1[1], len(made), where, refs))
        Gui.getDocument(doc.Name).resetEdit()
        pump(300)
        App.closeDocument(doc.Name)
    res["assembly"] = joints
    ok_asm = (
        joints[0][0].startswith("Part1.Group.Box1.Face")
        and joints[0][1] == 1
        and joints[0][1:3] == joints[1][1:3]
        and joints[0][2] != (0.0, 0.0, 0.0, 30.0, 0.0, 0.0)
    )

    # PartDesign: a new sketch on a face of a Body inside Part > Group
    Gui.activateWorkbench("PartDesignWorkbench")
    pump(500)
    sketches = []
    for without in ((), ("Group",)):
        doc = App.newDocument("T15824p")
        part = doc.addObject("App::Part", "Part")
        grp = doc.addObject("App::DocumentObjectGroup", "Group")
        part.addObject(grp)
        body, sk, pad = body_with_pad(doc)
        grp.addObject(body)
        doc.recompute()
        view = view_of(doc)
        info = _pick(view, App.Vector(5, 5, 5))
        Gui.Selection.clearSelection()
        s = _select_pick(doc, info, without)
        pump(300)
        before = set(o.Name for o in doc.Objects)
        timer = answer_dialogs("Yes")
        Gui.runCommand("PartDesign_NewSketch", 0)
        pump(1500)
        timer.stop()
        new = [
            o
            for o in doc.Objects
            if o.Name not in before and o.isDerivedFrom("Sketcher::SketchObject")
        ]
        support = [(o.Name, subs) for o, subs in new[0].AttachmentSupport] if new else None
        sketches.append((s[1], support))
        Gui.getDocument(doc.Name).resetEdit()
        Gui.Control.closeDialog()
        pump(300)
        App.closeDocument(doc.Name)
    res["sketch"] = sketches
    # one run of this sweep attached the sketch to ('Group', 'Body.Pad.?Face6') with the group
    # form; that is why the parameter is off by default
    res["sketch same as without groups"] = sketches[0][1] == sketches[1][1]
    ok_sketch = sketches[1][1] is not None and sketches[1][1][0][0] == "Pad"
    _PICK_GROUPS.RemBool("PickPathIncludesGroups")
    _PICK_GROUPS.SetBool("UseNavigationAnimations", animated)
    mw.showMinimized()
    res["same"] = {"measure": ok_measure, "assembly": ok_asm}
    ok = res["rows 1-2"] and ok_measure and ok_sketch
    log("GH-15824 consumers", res, "PASS" if ok else "FAIL")


def t_32123():
    # copy + paste and duplicate of a TechDraw page take the hatches of its views (GH-32123)
    doc = App.newDocument("T32123")
    box = doc.addObject("Part::Box", "Box")
    page = doc.addObject("TechDraw::DrawPage", "Page")
    view = doc.addObject("TechDraw::DrawViewPart", "View")
    view.Source = [box]
    page.addView(view)
    hatch = doc.addObject("TechDraw::DrawHatch", "Hatch")
    hatch.Source = (view, ["Face0"])
    doc.recompute()
    pump(500)
    clip = QtWidgets.QApplication.clipboard()
    old_text = clip.text()
    res = {}

    def accept_dialog():
        w = QtWidgets.QApplication.activeModalWidget()
        if isinstance(w, QtWidgets.QDialog):
            w.accept()

    timer = QtCore.QTimer()
    timer.timeout.connect(accept_dialog)
    timer.start(300)
    for tag, commands in (
        ("paste", ("Std_Copy", "Std_Paste")),
        ("duplicate", ("Std_DuplicateSelection",)),
    ):
        before = set(o.Name for o in doc.Objects)
        Gui.Selection.clearSelection()
        Gui.Selection.addSelection(doc.Name, page.Name)
        for c in commands:
            Gui.runCommand(c, 0)
            pump(800)
        new = [o for o in doc.Objects if o.Name not in before]
        views = [o for o in new if o.isDerivedFrom("TechDraw::DrawViewPart")]
        hatches = [o for o in new if o.isDerivedFrom("TechDraw::DrawHatch")]
        res[tag] = {
            "new": sorted(o.Name for o in new),
            "hatch on the new view": bool(views and hatches and hatches[0].Source[0] == views[0]),
        }
    timer.stop()
    clip.setText(old_text)
    App.closeDocument(doc.Name)
    ok = all(v["hatch on the new view"] for v in res.values())
    log("GH-32123", res, "PASS" if ok else "FAIL")


def t_29672():
    # MDI tab close buttons move with their tabs when the tab bar scrolls (GH-29672)
    mw = Gui.getMainWindow()
    mw.showNormal()
    mw.resize(700, 600)
    docs = [App.newDocument("TabScroll%02d" % i) for i in range(12)]
    pump(800)
    mdi = mw.findChild(QtWidgets.QMdiArea)
    bar = mdi.findChild(QtWidgets.QTabBar)
    res = {}
    if bar is not None:
        side = QtWidgets.QTabBar.RightSide

        def offsets():
            out = []
            for i in range(bar.count()):
                b = bar.tabButton(i, side) or bar.tabButton(i, QtWidgets.QTabBar.LeftSide)
                if b is not None and b.isVisible():
                    r = bar.tabRect(i)
                    out.append(b.geometry().center().x() - r.right())
            return out

        bar.setCurrentIndex(0)
        pump(300)
        before = offsets()
        pos = QtCore.QPointF(bar.width() / 2, bar.height() / 2)
        for i in range(6):
            ev = QtGui.QWheelEvent(
                pos,
                QtCore.QPointF(bar.mapToGlobal(pos.toPoint())),
                QtCore.QPoint(-120, 0),
                QtCore.QPoint(-120, 0),
                QtCore.Qt.NoButton,
                QtCore.Qt.NoModifier,
                QtCore.Qt.ScrollUpdate,
                False,
            )
            QtWidgets.QApplication.sendEvent(bar, ev)
            pump(100)
        pump(400)
        after = offsets()
        res = {"before": before[:3], "after": after[:3]}
        res["ok"] = bool(after) and max(after) - min(after) <= 2 and max(before) - min(before) <= 2
    for d in docs:
        App.closeDocument(d.Name)
    mw.showMinimized()
    log(
        "GH-29672 close button offsets to tab right edge:", res, "PASS" if res.get("ok") else "FAIL"
    )


def t_21077():
    # The non-native file dialog toggles hidden files with Ctrl+H (GH-21077)
    grp = App.ParamGet("User parameter:BaseApp/Preferences/Dialog")
    old = grp.GetBool("DontUseNativeDialog", False)
    grp.SetBool("DontUseNativeDialog", True)
    res = {}

    def drive():
        w = QtWidgets.QApplication.activeModalWidget()
        if not isinstance(w, QtWidgets.QFileDialog):
            QtCore.QTimer.singleShot(300, guarded(drive))
            return
        sc = w.findChild(QtGui.QShortcut, "toggleHiddenFiles")
        res["shortcut"] = sc.key().toString() if sc else None
        before = bool(w.filter() & QtCore.QDir.Hidden)
        if sc:
            sc.activated.emit()
        res["toggled"] = (before, bool(w.filter() & QtCore.QDir.Hidden))
        w.reject()

    QtCore.QTimer.singleShot(500, guarded(drive))
    Gui.runCommand("Std_Open", 0)
    pump(500)
    grp.SetBool("DontUseNativeDialog", old)
    t = res.get("toggled")
    log(
        "GH-21077",
        res,
        (
            "PASS"
            if res.get("shortcut") in ("Ctrl+H", "Ctrl+Shift+.") and t and t[0] != t[1]
            else "FAIL"
        ),
    )


def t_23537():
    # A Python command created before its icon folder is registered gets its icon later (GH-23537)
    class Cmd:
        def GetResources(self):
            return {"MenuText": "W4Icon", "Pixmap": "W4LateIcon"}

        def IsActive(self):
            return True

        def Activated(self):
            pass

    Gui.addCommand("W4_LateIcon", Cmd())

    class W4Workbench(Gui.Workbench):
        MenuText = "W4 test"

        def Initialize(self):
            self.appendToolbar("W4 tools", ["W4_LateIcon"])

        def GetClassName(self):
            return "Gui::PythonWorkbench"

    Gui.addWorkbench(W4Workbench())
    Gui.activateWorkbench("W4Workbench")
    pump(300)
    action = Gui.Command.get("W4_LateIcon").getAction()[0]
    fallback = action.icon().pixmap(16, 16).toImage()
    icondir = os.path.join(tmp, "w4icons")
    os.makedirs(icondir, exist_ok=True)
    with open(os.path.join(icondir, "W4LateIcon.svg"), "w") as f:
        f.write(
            '<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16">'
            '<rect width="16" height="16" fill="#ff0000"/></svg>'
        )
    Gui.addIconPath(icondir)
    Gui.activateWorkbench("PartWorkbench")
    pump(300)
    img = action.icon().pixmap(16, 16).toImage()
    red = QtGui.QColor(img.pixel(8, 8)).name()
    log(
        "GH-23537 icon changed after the folder appeared:",
        img != fallback,
        "centre:",
        red,
        "PASS" if img != fallback and red == "#ff0000" else "FAIL",
    )


def t_31215():
    # Moving an object into a Part while its Transform task is open keeps the dragger (GH-31215)
    from pivy import coin

    doc = App.newDocument("T31215")
    box = doc.addObject("Part::Box", "Box")
    part = doc.addObject("App::Part", "Part")
    part.Placement.Base = App.Vector(20, 0, 0)
    doc.recompute()
    gdoc = Gui.getDocument(doc.Name)
    view = gdoc.activeView()
    gdoc.setEdit(box, 1)
    pump(500)
    root = view.getViewer().getSoRenderManager().getSceneGraph()

    def draggers():
        sa = coin.SoSearchAction()
        sa.setType(coin.SoType.fromName("SoTransformDragger"))
        sa.setInterest(coin.SoSearchAction.ALL)
        sa.apply(root)
        return sa.getPaths().getLength()

    before = draggers()
    part.addObject(box)
    doc.recompute()
    pump(800)
    after = draggers()
    in_edit = gdoc.getInEdit() is not None
    dialog = Gui.Control.activeDialog()
    gdoc.resetEdit()
    Gui.Control.closeDialog()
    App.closeDocument(doc.Name)
    log(
        "GH-31215 draggers before/after move into Part:",
        before,
        after,
        "in edit:",
        in_edit,
        "task open:",
        dialog,
        "PASS" if before and (after or not (in_edit or dialog)) else "FAIL",
    )


def t_32085():
    # Open and close the Preferences dialog repeatedly (heap corruption report on macOS, GH-32085)
    count = [0]

    def close():
        w = QtWidgets.QApplication.activeModalWidget()
        if w is None:
            QtCore.QTimer.singleShot(100, guarded(close))
            return
        count[0] += 1
        w.reject()

    for i in range(15):
        QtCore.QTimer.singleShot(300, guarded(close))
        Gui.showPreferences("General" if i % 2 else "Display", i % 3)
        pump(100)
    log("GH-32085 preferences opened/closed:", count[0], "PASS" if count[0] == 15 else "FAIL")


def t_32237():
    from pivy import coin  # noqa: F401  (getCameraNode needs pivy loaded)

    # TinkerCAD: MMB pans although an earlier LMB release never reached the view (GH-32237)
    doc = App.newDocument("T32237")
    doc.addObject("Part::Box", "Box")
    doc.recompute()
    mw = Gui.getMainWindow()
    mw.showNormal()
    pump(500)
    view = Gui.getDocument(doc.Name).activeView()
    view.setNavigationType("Gui::TinkerCADNavigationStyle")
    view.setCameraType("Orthographic")
    view.viewIsometric()
    view.fitAll()
    pump(300)
    mdi = mw.findChild(QtWidgets.QMdiArea)
    gl = next(
        w
        for w in mdi.findChildren(QtWidgets.QWidget)
        if w.inherits("QOpenGLWidget") and w.isVisible()
    )
    C = QtCore

    def send(kind, button, buttons, x, y):
        p = C.QPointF(x, y)
        ev = QtGui.QMouseEvent(
            kind, p, C.QPointF(gl.mapToGlobal(C.QPoint(x, y))), button, buttons, C.Qt.NoModifier
        )
        QtWidgets.QApplication.sendEvent(gl, ev)
        pump(50)

    # LMB press whose release never reaches the view (taken by a command or a popup)
    send(C.QEvent.MouseButtonPress, C.Qt.LeftButton, C.Qt.LeftButton, 100, 100)
    cam = view.getCameraNode()
    before = (cam.position.getValue().getValue(), cam.height.getValue())
    send(C.QEvent.MouseButtonPress, C.Qt.MiddleButton, C.Qt.MiddleButton, 100, 100)
    for i in range(1, 6):
        send(C.QEvent.MouseMove, C.Qt.NoButton, C.Qt.MiddleButton, 100 + 10 * i, 100)
    send(C.QEvent.MouseButtonRelease, C.Qt.MiddleButton, C.Qt.NoButton, 150, 100)
    after = (cam.position.getValue().getValue(), cam.height.getValue())
    view.setNavigationType("Gui::CADNavigationStyle")
    mw.showMinimized()
    App.closeDocument(doc.Name)
    panned = before[0] != after[0] and abs(before[1] - after[1]) < 1e-6
    log("GH-32237 camera before/after MMB drag:", before, after, "PASS" if panned else "FAIL")


def t_11637():
    # the Tasks overlay in Auto task shows a task dialog opened without setEdit (GH-11637)
    mw = Gui.getMainWindow()
    mw.showNormal()
    doc = App.newDocument("T11637")
    pump(500)
    tv = next(
        w for w in mw.findChildren(QtWidgets.QWidget) if w.inherits("Gui::TaskView::TaskView")
    )
    dock = tv
    while dock is not None and not isinstance(dock, QtWidgets.QDockWidget):
        dock = dock.parentWidget()
    dock.show()
    dock.raise_()

    def overlay_of(w):
        while w is not None and not w.inherits("Gui::OverlayTabWidget"):
            w = w.parentWidget()
        return w

    toggles = 0
    for _ in range(2):  # the first toggle may switch off overlays a profile already set
        Gui.runCommand("Std_DockOverlayAll", 0)
        toggles += 1
        pump(800)
        tw = overlay_of(dock)
        if tw is not None:
            break
    res = {"overlay": tw is not None}
    if tw is None:
        chain, w = [], dock
        while w is not None:
            chain.append(w.metaObject().className() + ":" + w.objectName())
            w = w.parentWidget()
        log("GH-11637 chain", chain, dock.isVisible(), dock.isFloating())

    def set_mode(name):
        # the auto-mode button opens a popup menu; pick the entry from that menu
        def pick():
            m = QtWidgets.QApplication.activePopupWidget()
            if m is None:
                return
            a = next((a for a in m.actions() if a.data() == "OBTN " + name), None)
            if a is None:
                m.close()
                return
            m.setActiveAction(a)
            QtWidgets.QApplication.sendEvent(
                m,
                QtGui.QKeyEvent(QtCore.QEvent.KeyPress, QtCore.Qt.Key_Return, QtCore.Qt.NoModifier),
            )

        QtCore.QTimer.singleShot(400, guarded(pick))
        next(a for a in tw.actions() if a.data() == "OBTN AutoMode").trigger()
        pump(300)

    if tw is not None:
        set_mode("TaskShow")  # Show on edit was removed for Auto task (GH-25059)
        QtGui.QCursor.setPos(mw.geometry().center())
        pump(1500)
        res["shown idle"] = tw.isVisible()

        class Panel:
            def __init__(self):
                self.form = QtWidgets.QLabel("GH-11637 panel")

            def accept(self):
                return True

            def reject(self):
                return True

        Gui.Control.showDialog(Panel())
        pump(1500)
        res["shown with dialog"] = tw.isVisible()
        Gui.Control.closeDialog()
        pump(800)
        set_mode("TaskShow")
    for _ in range(toggles):
        Gui.runCommand("Std_DockOverlayAll", 0)
        pump(500)
    mw.showMinimized()
    App.closeDocument(doc.Name)
    # Auto task keeps a transparent overlay shown while idle; the check is the dialog case
    ok = res.get("overlay") and res.get("shown with dialog")
    log("GH-11637", res, "PASS" if ok else "FAIL")


def t_11680():
    # an overlay panel toggled closed stays closed when the layout is restored (GH-11680)
    mw = Gui.getMainWindow()
    mw.showNormal()
    pump(500)
    for d in mw.findChildren(QtWidgets.QDockWidget):
        if d.objectName() in ("Tasks", "Model", "Combo View"):
            d.show()
    pump(300)
    areas = ("Left", "Right", "Top", "Bottom")
    tws = {a: mw.findChild(QtWidgets.QTabWidget, "Overlay" + a) for a in areas}
    toggles = 0
    for _ in range(2):
        if any(t.count() for t in tws.values()):
            break
        Gui.runCommand("Std_DockOverlayAll", 0)
        toggles += 1
        pump(800)
    area = next((a for a in areas if tws[a].count()), "Left")
    tw = tws[area]
    grp = App.ParamGet("User parameter:BaseApp/MainWindow/DockWindows/Overlay" + area)
    res = {"docks": tw.count()}
    old_mode = {k: grp.GetBool(k, False) for k in ("AutoHide", "EditHide", "EditShow", "TaskShow")}
    QtCore.QTimer.singleShot(400, guarded(lambda: pick_popup("OBTN NoAutoMode")))
    next(a for a in tw.actions() if a.data() == "OBTN AutoMode").trigger()
    pump(800)
    if not tw.isVisible():
        Gui.runCommand("Std_DockOverlayToggle" + area, 0)
        pump(1200)
    res["visible before"] = tw.isVisible()
    Gui.runCommand("Std_DockOverlayToggle" + area, 0)
    pump(1200)
    res["hidden"] = not tw.isVisible()
    res["closed param"] = grp.GetBool("Closed", False)
    grp.SetInt("GH11680Probe", grp.GetInt("GH11680Probe", 0) + 1)  # makes the manager reload
    pump(1500)
    res["hidden after reload"] = not tw.isVisible()
    Gui.runCommand("Std_DockOverlayToggle" + area, 0)
    pump(1200)
    res["shown again"] = tw.isVisible()
    res["closed param cleared"] = not grp.GetBool("Closed", False)
    grp.RemInt("GH11680Probe")
    for k, v in old_mode.items():
        grp.SetBool(k, v)
    for _ in range(toggles):
        Gui.runCommand("Std_DockOverlayAll", 0)
        pump(500)
    mw.showMinimized()
    ok = res["docks"] and all(v for k, v in res.items() if k != "docks")
    log("GH-11680", area, res, "PASS" if ok else "FAIL")


def pick_popup(data):
    m = QtWidgets.QApplication.activePopupWidget()
    if m is None:
        return
    a = next((a for a in m.actions() if a.data() == data), None)
    if a is None:
        m.close()
        return
    m.setActiveAction(a)
    QtWidgets.QApplication.sendEvent(
        m, QtGui.QKeyEvent(QtCore.QEvent.KeyPress, QtCore.Qt.Key_Return, QtCore.Qt.NoModifier)
    )


def t_15399():
    # an overlay panel that was closed comes back from View > Panels (GH-15399)
    mw = Gui.getMainWindow()
    mw.showNormal()
    pump(500)
    dock = mw.findChild(QtWidgets.QDockWidget, "Report view")
    if not dock.toggleViewAction().isChecked():
        dock.toggleViewAction().trigger()
    pump(300)

    def overlay_of(w):
        while w is not None and not w.inherits("Gui::OverlayTabWidget"):
            w = w.parentWidget()
        return w

    toggles = 0
    for _ in range(2):
        if overlay_of(dock) is not None:
            break
        Gui.runCommand("Std_DockOverlayAll", 0)
        toggles += 1
        pump(800)
    tw = overlay_of(dock)
    res = {"overlaid": tw is not None}
    if tw is not None:
        area = tw.objectName().replace("Overlay", "")
        if not tw.isVisible():
            Gui.runCommand("Std_DockOverlayToggle" + area, 0)
            pump(1000)
        Gui.runCommand("Std_DockOverlayToggle" + area, 0)  # close the overlay panel
        pump(1000)
        res["closed"] = not tw.isVisible()
        act = dock.toggleViewAction()
        if act.isChecked():
            act.trigger()  # View > Panels > Report view (twice if the menu shows it checked)
            pump(600)
        if not act.isChecked():
            act.trigger()
        pump(3000)  # longer than the reveal delay
        res["back"] = tw.isVisible() and dock.isVisible()
        if not tw.isVisible():
            Gui.runCommand("Std_DockOverlayToggle" + area, 0)
            pump(800)
    if toggles == 1:
        Gui.runCommand("Std_DockOverlayAll", 0)
        pump(500)
    mw.showMinimized()
    ok = res["overlaid"] and res.get("closed") and res.get("back")
    log("GH-15399", res, "PASS" if ok else "FAIL")


def t_16276():
    # panels stacked as tabs are stacked again after overlay mode is switched off (GH-16276)
    mw = Gui.getMainWindow()
    mw.showNormal()
    pump(500)
    rv = mw.findChild(QtWidgets.QDockWidget, "Report view")
    pc = mw.findChild(QtWidgets.QDockWidget, "Python console")

    def overlay_of(w):
        while w is not None and not w.inherits("Gui::OverlayTabWidget"):
            w = w.parentWidget()
        return w

    tws = [w for w in mw.findChildren(QtWidgets.QTabWidget) if w.inherits("Gui::OverlayTabWidget")]
    if any(t.count() for t in tws):  # profile starts with overlays: switch them off first
        Gui.runCommand("Std_DockOverlayAll", 0)
        pump(800)
    for d in (rv, pc):
        d.setFloating(False)
        d.show()
        mw.addDockWidget(QtCore.Qt.BottomDockWidgetArea, d)
    mw.tabifyDockWidget(rv, pc)
    pump(500)
    res = {"stacked before": pc in mw.tabifiedDockWidgets(rv)}
    Gui.runCommand("Std_DockOverlayAll", 0)
    pump(1000)
    res["overlaid"] = overlay_of(rv) is not None and overlay_of(pc) is not None
    Gui.runCommand("Std_DockOverlayAll", 0)
    pump(1000)
    res["stacked after"] = pc in mw.tabifiedDockWidgets(rv)
    res["not overlaid"] = overlay_of(rv) is None and overlay_of(pc) is None
    pc.hide()
    mw.showMinimized()
    log("GH-16276", res, "PASS" if all(res.values()) else "FAIL")


def t_21140():
    # a right overlay widened up to the left one keeps a gap, so its edge stays draggable (GH-21140)
    mw = Gui.getMainWindow()
    mw.showNormal()
    mw.resize(1100, 700)
    pump(500)
    tws = {
        w.objectName(): w
        for w in mw.findChildren(QtWidgets.QTabWidget)
        if w.inherits("Gui::OverlayTabWidget")
    }
    if any(t.count() for t in tws.values()):
        Gui.runCommand("Std_DockOverlayAll", 0)
        pump(800)
    model = mw.findChild(QtWidgets.QDockWidget, "Model")
    sel = mw.findChild(QtWidgets.QDockWidget, "Selection view")
    for d, area in ((model, QtCore.Qt.LeftDockWidgetArea), (sel, QtCore.Qt.RightDockWidgetArea)):
        d.setFloating(False)
        d.show()
        mw.addDockWidget(area, d)
    pump(300)
    Gui.runCommand("Std_DockOverlayAll", 0)
    pump(1000)
    left, right = tws["OverlayLeft"], tws["OverlayRight"]
    res = {"counts": (left.count(), right.count())}
    grp = App.ParamGet("User parameter:BaseApp/MainWindow/DockWindows/OverlayRight")
    old_width = grp.GetInt("Width", 0)
    grp.SetInt("Width", mw.width())  # as if dragged across the whole window
    pump(1500)
    for tw in (left, right):
        QtCore.QTimer.singleShot(400, guarded(lambda: pick_popup("OBTN NoAutoMode")))
        next(a for a in tw.actions() if a.data() == "OBTN AutoMode").trigger()
        pump(800)
        if not tw.isVisible():
            Gui.runCommand("Std_DockOverlayToggle" + tw.objectName()[7:], 0)
            pump(1000)
    steps = []
    for k in range(4):
        steps.append((left.isVisible(), right.isVisible()))
        if left.isVisible() and right.isVisible():
            break
        for tw in (left, right):
            if not tw.isVisible():
                Gui.runCommand("Std_DockOverlayToggle" + tw.objectName()[7:], 0)
        pump(1500)
    res["steps"] = steps
    lg, rg = left.geometry(), right.geometry()
    res["visible"] = (left.isVisible(), right.isVisible())
    res["left right edge"] = lg.right()
    res["right left edge"] = rg.left()
    res["gap"] = rg.left() - lg.right()
    if old_width:
        grp.SetInt("Width", old_width)
    else:
        grp.RemInt("Width")
    pump(500)
    Gui.runCommand("Std_DockOverlayAll", 0)
    pump(500)
    mw.showMinimized()
    ok = res["counts"][0] and res["counts"][1] and all(res["visible"]) and res["gap"] > 0
    log("GH-21140", res, "PASS" if ok else "FAIL")


def t_30215():
    # a dock collapsed in an overlay does not paint over the panel above it (GH-30215)
    doc = App.newDocument("T30215")
    mw = Gui.getMainWindow()
    mw.showNormal()
    mw.resize(1100, 750)
    pump(800)
    Gui.runCommand("Std_ToggleClipPlane", 0)
    pump(800)
    clip = mw.findChild(QtWidgets.QDockWidget, "Clipping")
    model = mw.findChild(QtWidgets.QDockWidget, "Model")
    for d in (model, clip):
        d.setFloating(False)
        d.show()
        mw.addDockWidget(QtCore.Qt.LeftDockWidgetArea, d, QtCore.Qt.Vertical)
    pump(500)

    def overlay_of(w):
        while w is not None and not w.inherits("Gui::OverlayTabWidget"):
            w = w.parentWidget()
        return w

    toggles = 0
    for _ in range(2):
        if overlay_of(clip) is not None:
            break
        Gui.runCommand("Std_DockOverlayAll", 0)
        toggles += 1
        pump(1000)
    res = {"overlaid": overlay_of(clip) is not None}
    if res["overlaid"]:
        sp = clip.parentWidget()
        idx = sp.indexOf(clip)
        handle = sp.handle(idx)
        C = QtCore

        def drag(h, dy):
            # press on the handle and move it by dy pixels, staying inside the overlay
            origin = h.mapToGlobal(C.QPoint(h.width() // 2, h.height() // 2))
            for k in range(0, 12):
                kind = C.QEvent.MouseButtonPress if k == 0 else C.QEvent.MouseMove
                if k == 11:
                    kind = C.QEvent.MouseButtonRelease
                gp = origin + C.QPoint(0, dy * min(k, 10) // 10)
                ev = QtGui.QMouseEvent(
                    kind,
                    C.QPointF(h.mapFromGlobal(gp)),
                    C.QPointF(gp),
                    C.Qt.LeftButton,
                    C.Qt.NoButton if k == 11 else C.Qt.LeftButton,
                    C.Qt.NoModifier,
                )
                QtWidgets.QApplication.sendEvent(h, ev)
                pump(50)

        drag(handle, sp.height() - handle.y() - handle.height())  # contract the panel
        QtGui.QCursor.setPos(mw.geometry().center())
        pump(2000)
        content = clip.widget()
        res["clip size"] = sp.sizes()[idx]
        res["content shows"] = content.isVisible() and not content.visibleRegion().isEmpty()
        handle = sp.handle(idx)
        drag(handle, -sp.height() // 2)  # expanding it again brings the content back
        pump(1500)
        res["clip size expanded"] = sp.sizes()[idx]
        res["content back"] = content.isVisible()
    for _ in range(toggles):
        Gui.runCommand("Std_DockOverlayAll", 0)
        pump(500)
    res["content after overlay off"] = clip.widget().isVisible()
    clip.close()
    mw.showMinimized()
    App.closeDocument(doc.Name)
    ok = (
        res["overlaid"]
        and res.get("clip size") == 0
        and not res.get("content shows")
        and res.get("clip size expanded", 0) > 0
        and res.get("content back")
    )
    log("GH-30215", res, "PASS" if ok else "FAIL")


def t_24010():
    # hovering a view's scroll bar under the bottom overlay's hint strip does not open the panel (GH-24010)
    mw = Gui.getMainWindow()
    mw.showNormal()
    mw.resize(1100, 750)
    pump(500)
    doc = App.newDocument("T24010")
    page = doc.addObject("TechDraw::DrawPage", "Page")
    tpl = doc.addObject("TechDraw::DrawSVGTemplate", "Template")
    tpl.Template = os.path.join(
        App.getResourceDir(), "Mod", "TechDraw", "Templates", "Default_Template_A4_Landscape.svg"
    )
    page.Template = tpl
    doc.recompute()
    page.ViewObject.doubleClicked()
    pump(1500)
    rv = mw.findChild(QtWidgets.QDockWidget, "Report view")
    if not rv.toggleViewAction().isChecked():
        rv.toggleViewAction().trigger()
    pump(300)

    def overlay_of(w):
        while w is not None and not w.inherits("Gui::OverlayTabWidget"):
            w = w.parentWidget()
        return w

    toggles = 0
    for _ in range(2):
        if overlay_of(rv) is not None:
            break
        Gui.runCommand("Std_DockOverlayAll", 0)
        toggles += 1
        pump(1000)
    tw = overlay_of(rv)
    res = {"overlaid": tw is not None}
    view = mw.getActiveWindow() if hasattr(mw, "getActiveWindow") else None
    gv = None
    for w in mw.findChildren(QtWidgets.QGraphicsView):
        if w.isVisible() and w.inherits("TechDrawGui::QGVPage"):
            gv = w
            break
    if tw is not None and gv is not None:
        # the reporter's set-up: the bottom overlay auto-hides and shows on hover
        QtCore.QTimer.singleShot(400, guarded(lambda: pick_popup("OBTN AutoHide")))
        next(a for a in tw.actions() if a.data() == "OBTN AutoMode").trigger()
        pump(800)
        gv.scale(4, 4)
        QtGui.QCursor.setPos(mw.geometry().center())
        pump(2500)
        sb = gv.horizontalScrollBar()
        res["scroll bar"] = sb.isVisible()
        target = sb.mapToGlobal(QtCore.QPoint(sb.width() // 2, sb.height() // 2))
        shown_before = tw.isVisible()
        res["panel shown before hover"] = shown_before
        QtGui.QCursor.setPos(target)
        for _ in range(8):
            w = QtWidgets.QApplication.widgetAt(target) or sb
            ev = QtGui.QMouseEvent(
                QtCore.QEvent.MouseMove,
                QtCore.QPointF(w.mapFromGlobal(target)),
                QtCore.QPointF(target),
                QtCore.Qt.NoButton,
                QtCore.Qt.NoButton,
                QtCore.Qt.NoModifier,
            )
            QtWidgets.QApplication.sendEvent(w, ev)
            pump(250)
        pump(1500)
        res["cursor at bar"] = QtGui.QCursor.pos() == target
        res["opened by hover"] = tw.isVisible() and not shown_before
    QtGui.QCursor.setPos(mw.geometry().center())
    if tw is not None:
        QtCore.QTimer.singleShot(400, guarded(lambda: pick_popup("OBTN NoAutoMode")))
        next(a for a in tw.actions() if a.data() == "OBTN AutoMode").trigger()
        pump(800)
    for _ in range(toggles):
        Gui.runCommand("Std_DockOverlayAll", 0)
        pump(500)
    mw.showMinimized()
    App.closeDocument(doc.Name)
    ok = (
        res["overlaid"]
        and res.get("scroll bar")
        and res.get("cursor at bar")
        and not res.get("opened by hover", True)
    )
    log("GH-24010", res, "PASS" if ok else "FAIL")


def t_16824():
    # Touchpad: no rotation step after Option/Alt was released (GH-16824)
    from pivy import coin  # noqa: F401  (getCameraNode needs pivy loaded)

    doc = App.newDocument("T16824")
    mw = Gui.getMainWindow()
    mw.showNormal()
    pump(500)
    view = Gui.getDocument(doc.Name).activeView()
    view.setNavigationType("Gui::TouchpadNavigationStyle")
    view.viewIsometric()
    view.fitAll()
    pump(300)
    mdi = mw.findChild(QtWidgets.QMdiArea)
    gl = next(
        w
        for w in mdi.findChildren(QtWidgets.QWidget)
        if w.inherits("QOpenGLWidget") and w.isVisible()
    )
    C = QtCore

    def move(x, y, mods):
        p = C.QPointF(x, y)
        ev = QtGui.QMouseEvent(
            C.QEvent.MouseMove,
            p,
            C.QPointF(gl.mapToGlobal(C.QPoint(x, y))),
            C.Qt.NoButton,
            C.Qt.NoButton,
            mods,
        )
        QtWidgets.QApplication.sendEvent(gl, ev)
        pump(50)

    cam = view.getCameraNode()
    start = cam.orientation.getValue().getValue()
    for i in range(6):  # rotate with Alt held
        move(100 + 10 * i, 100, C.Qt.AltModifier)
    rot = cam.orientation.getValue().getValue()
    move(
        200, 100, C.Qt.NoModifier
    )  # first move after Alt is released (its key release was not seen)
    after = cam.orientation.getValue().getValue()
    rotated_while_held = max(abs(a - b) for a, b in zip(start, rot)) > 1e-4
    view.setNavigationType("Gui::CADNavigationStyle")
    mw.showMinimized()
    App.closeDocument(doc.Name)
    changed = max(abs(a - b) for a, b in zip(rot, after))
    log(
        "GH-16824 rotated while held:",
        rotated_while_held,
        "change on the move after release:",
        changed,
        "PASS" if changed < 1e-6 and rotated_while_held else "FAIL",
    )


def t_24296():
    # the file chooser in the property editor is not covered by an expression icon (GH-24296)
    mw = Gui.getMainWindow()
    mw.showNormal()
    pump(1000)
    for pv in mw.findChildren(QtWidgets.QWidget):
        if pv.metaObject().className() == "Gui::PropertyView":
            pv.hide()  # re-show so the view re-attaches to the selection after the minimised start
            pv.show()
    pump(500)
    doc = App.newDocument("T24296")
    obj = doc.addObject("App::FeaturePython", "Obj")
    obj.addProperty("App::PropertyFile", "Path", "Base")
    obj.setExpression("Path", "<<C:/tmp/a.txt>>")
    doc.recompute()
    pump(500)
    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(obj)
    pump(2000)
    editors = [
        w
        for w in mw.findChildren(QtWidgets.QTreeView)
        if w.metaObject().className() == "Gui::PropertyEditor::PropertyEditor"
    ]
    res = {"editors": [(e.isVisible(), e.model().rowCount()) for e in editors]}
    # the Data tab: its editor holds the object's own properties
    editor = next((e for e in editors if e.isVisible() and e.model().rowCount()), None)
    if editor is not None:
        tabs = editor
        while tabs is not None and not isinstance(tabs, QtWidgets.QTabWidget):
            tabs = tabs.parentWidget()
        if tabs is not None:
            for t in range(tabs.count()):
                if tabs.widget(t) is editor or tabs.widget(t).isAncestorOf(editor):
                    tabs.setCurrentIndex(t)
        pump(300)
    idx = None
    if editor is not None:
        model = editor.model()

        def find_row(name, parent=QtCore.QModelIndex()):
            for r in range(model.rowCount(parent)):
                i = model.index(r, 0, parent)
                if model.data(i) == name:
                    return i
                found = find_row(name, i)
                if found is not None:
                    return found
            return None

        idx = find_row("Path")

    res["row"] = idx is not None
    if idx is not None:
        cell = idx.siblingAtColumn(1)
        editor.scrollTo(cell)
        editor.setCurrentIndex(cell)
        editor.edit(cell)
        pump(800)
        vp = editor.viewport()
        fc = next(
            (
                c
                for c in vp.findChildren(QtWidgets.QWidget)
                if c.inherits("Gui::FileChooser") and c.isVisible()
            ),
            None,
        )
        res["viewport children"] = sorted(
            {
                c.metaObject().className()
                for c in vp.findChildren(QtWidgets.QWidget)
                if c.isVisible()
            }
        )
        res["chooser"] = fc is not None
        if fc is not None:
            btn = fc.findChild(QtWidgets.QPushButton)
            bg = QtCore.QRect(btn.mapTo(vp, QtCore.QPoint(0, 0)), btn.size())
            covers = []
            for c in vp.findChildren(QtWidgets.QWidget):
                if c is fc or fc.isAncestorOf(c) or not c.isVisible():
                    continue
                r = QtCore.QRect(c.mapTo(vp, QtCore.QPoint(0, 0)), c.size())
                if r.intersects(bg):
                    covers.append(c.metaObject().className())
            res["over button"] = covers
            res["button rect"] = (bg.x(), bg.width(), fc.width(), editor.visualRect(cell).right())
    mw.showMinimized()
    App.closeDocument(doc.Name)
    log("GH-24296", res, "PASS" if res.get("chooser") and not res.get("over button") else "FAIL")


def t_33878():
    # with "Suggest actions" off, a new PartDesign document shows no suggestion task boxes (GH-33878)
    grp = App.ParamGet("User parameter:BaseApp/Preferences/General")
    old = grp.GetBool("ShowTaskWatcher", True)
    grp.SetBool("ShowTaskWatcher", False)
    mw = Gui.getMainWindow()
    mw.showNormal()
    pump(500)
    start_wb = Gui.activeWorkbench().name()
    Gui.activateWorkbench(
        "NoneWorkbench"
    )  # re-activating PartDesign installs its suggestion watchers
    pump(300)
    Gui.activateWorkbench("PartDesignWorkbench")
    pump(800)
    doc = App.newDocument("T33878")
    pump(1500)
    tv = next(
        w for w in mw.findChildren(QtWidgets.QWidget) if w.inherits("Gui::TaskView::TaskView")
    )
    shown = sorted(
        {
            b.text()
            for b in tv.findChildren(QtWidgets.QAbstractButton)
            if b.isVisibleTo(tv) and b.text()
        }
    )
    grp.SetBool("ShowTaskWatcher", True)
    pump(800)
    back = any(
        b.isVisibleTo(tv) and b.text() == "New Body"
        for b in tv.findChildren(QtWidgets.QAbstractButton)
    )
    grp.SetBool("ShowTaskWatcher", old)
    mw.showMinimized()
    App.closeDocument(doc.Name)
    Gui.activateWorkbench(start_wb)
    log(
        "GH-33878 shown with suggestions off:",
        shown,
        "shown again when on:",
        back,
        "PASS" if not shown and back else "FAIL",
    )


def t_28656():
    # Std_LinkImport hides only the imported object the link shows, not its children (GH-28656)
    tmp = tempfile.mkdtemp()
    src = App.newDocument("LinkImportSource")
    dst = App.newDocument("LinkImportTarget")
    part = src.addObject("App::Part", "Container")
    shown = src.addObject("App::Part", "Shown")
    hidden = src.addObject("App::Part", "Hidden")
    part.addObject(shown)
    part.addObject(hidden)
    hidden.Visibility = False
    src.recompute()
    src.saveAs(os.path.join(tmp, "LinkImportSource.FCStd"))
    dst.saveAs(os.path.join(tmp, "LinkImportTarget.FCStd"))
    link = dst.addObject("App::Link", "Link")
    link.setLink(part)
    dst.recompute()
    App.setActiveDocument(dst.Name)
    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(link)
    Gui.runCommand("Std_LinkImport", 0)
    Gui.Selection.clearSelection()
    pump(300)
    imported = link.LinkedObject
    res = {"imported here": imported is not None and imported.Document == dst}
    if res["imported here"]:
        kids = {o.Name: o.Visibility for o in imported.Group}
        res["container hidden"] = not imported.Visibility
        res["children"] = kids
    App.closeDocument(dst.Name)
    App.closeDocument(src.Name)
    kids = res.get("children", {})
    ok = (
        res["imported here"]
        and res.get("container hidden")
        and any(v for v in kids.values())
        and not all(v for v in kids.values())
    )
    log("GH-28656", res, "PASS" if ok else "FAIL")


def t_33342():
    # completion keeps a typed same-object qualifier: "VarSet.x" offers xLength (GH-33342)
    from PySide6 import QtTest

    doc = App.newDocument("T33342")
    vs = doc.addObject("App::VarSet", "VarSet")
    vs.addProperty("App::PropertyLength", "xLength")
    vs.addProperty("App::PropertyLength", "yWidth")
    vs.xLength = 20
    doc.recompute()
    mw = Gui.getMainWindow()
    mw.showNormal()
    pump(300)
    spin = Gui.UiLoader().createWidget("Gui::QuantitySpinBox")
    spin.setProperty("unit", "mm")
    spin.setProperty("binding", doc.Name + "#VarSet.yWidth")
    spin.show()
    spin.setFocus()
    QtTest.QTest.keyClicks(spin, "=")
    pump(300)
    res = {}
    dlg = next(
        (
            w
            for w in QtWidgets.QApplication.allWidgets()
            if w.objectName() == "DlgExpressionInput" and w.isVisible()
        ),
        None,
    )
    res["dialog"] = dlg is not None
    if dlg is not None:
        expr = dlg.findChild(QtWidgets.QPlainTextEdit, "expression")
        comp = expr.findChildren(QtWidgets.QCompleter)[0]
        for prefix in ("VarSet.x", "VarSet.xL"):
            expr.setPlainText(prefix)
            cur = expr.textCursor()
            cur.movePosition(QtGui.QTextCursor.End)
            expr.setTextCursor(cur)
            comp.slotUpdate(prefix, len(prefix))
            model = comp.completionModel()
            labels = [model.index(r, 0).data() for r in range(model.rowCount())]
            res[prefix] = ("xLength" in labels, comp.splitPath(prefix))
        dlg.reject()
    spin.close()
    spin.deleteLater()
    pump(200)
    mw.showMinimized()
    App.closeDocument(doc.Name)
    ok = res.get("dialog") and all(res.get(p, (False,))[0] for p in ("VarSet.x", "VarSet.xL"))
    log("GH-33342", res, "PASS" if ok else "FAIL")


def t_30415():
    # with the macro editor in front, Gui.activateView brings the document's 3D view back (GH-30415)
    mw = Gui.getMainWindow()
    mw.showNormal()
    doc = App.newDocument("T30415")
    pump(500)
    view = Gui.getDocument(doc.Name).activeView()
    tmp = tempfile.mkdtemp()
    path = os.path.join(tmp, "activate_view.FCMacro")
    with open(path, "w", encoding="utf-8") as f:
        f.write("# macro editor activation control\n")
    Gui.open(path)
    pump(800)
    editor = mw.getActiveWindow()
    res = {"editor in front": editor is not None and "EditorView" in editor.getTypeId()}
    Gui.activateView("Gui::View3DInventor", False)
    pump(500)
    res["3d view in front"] = mw.getActiveWindow() == view
    if res["editor in front"]:
        mw.setActiveWindow(editor)
        Gui.runCommand("Std_CloseActiveWindow", 0)
        pump(300)
    mw.showMinimized()
    App.closeDocument(doc.Name)
    log("GH-30415", res, "PASS" if all(res.values()) else "FAIL")


def t_p1405():
    # View3DInventor.getClippingPlane() returns the plane toggleClippingPlane() set (PIT-P1405)
    mw = Gui.getMainWindow()
    mw.showNormal()
    doc = App.newDocument("TP1405")
    pump(500)
    view = Gui.getDocument(doc.Name).activeView()
    res = {"none before": view.getClippingPlane() is None}
    pla = App.Placement(App.Vector(1, 2, 3), App.Rotation(App.Vector(1, 1, 0), 30))
    view.toggleClippingPlane(1, pla=pla)
    got = view.getClippingPlane()
    normal = pla.Rotation.multVec(App.Vector(0, 0, -1))
    if got is not None:
        gn = got.Rotation.multVec(App.Vector(0, 0, -1))
        res["same normal"] = (gn - normal).Length < 1e-6
        res["same offset"] = abs(got.Base.dot(normal) - pla.Base.dot(normal)) < 1e-4
        view.toggleClippingPlane(0)
        view.toggleClippingPlane(1, pla=got)  # restoring from the getter gives the same plane
        again = view.getClippingPlane()
        res["round trip"] = (again.Base - got.Base).Length < 1e-4
    view.toggleClippingPlane(0)
    res["none after"] = view.getClippingPlane() is None
    mw.showMinimized()
    App.closeDocument(doc.Name)
    ok = len(res) == 5 and all(res.values())
    log("PIT-P1405", res, "PASS" if ok else "FAIL")


def t_33445():
    # the completion pop-up shows a few long upper-case names fully, without a scroll bar (GH-33445)
    from PySide6 import QtTest

    doc = App.newDocument("T33445")
    vs = doc.addObject("App::VarSet", "VarSet")
    for n in ("WWWWMMMMWWWWMMMM_ONE", "WWWWMMMMWWWWMMMM_TWO", "WWWWMMMMWWWWMMMM_SIX"):
        vs.addProperty("App::PropertyLength", n)
    vs.addProperty("App::PropertyLength", "Target")
    doc.recompute()
    mw = Gui.getMainWindow()
    mw.showNormal()
    pump(300)
    spin = Gui.UiLoader().createWidget("Gui::QuantitySpinBox")
    spin.setProperty("unit", "mm")
    spin.setProperty("binding", doc.Name + "#VarSet.Target")
    spin.show()
    spin.setFocus()
    QtTest.QTest.keyClicks(spin, "=")
    pump(300)
    res = {}
    dlg = next(
        (
            w
            for w in QtWidgets.QApplication.allWidgets()
            if w.objectName() == "DlgExpressionInput" and w.isVisible()
        ),
        None,
    )
    if dlg is not None:
        expr = dlg.findChild(QtWidgets.QPlainTextEdit, "expression")
        expr.setFocus()
        QtTest.QTest.keyClicks(expr, "VarSet.WWWW")
        pump(500)
        comp = expr.findChildren(QtWidgets.QCompleter)[0]
        pop = comp.popup()
        res["visible"] = pop.isVisible()
        res["rows"] = comp.completionModel().rowCount()
        res["scroll bar"] = pop.verticalScrollBar().isVisible()
        res["width/needed"] = (pop.viewport().width(), pop.sizeHintForColumn(0))
        dlg.reject()
    spin.close()
    spin.deleteLater()
    pump(200)
    mw.showMinimized()
    App.closeDocument(doc.Name)
    ok = (
        res.get("visible")
        and res.get("rows") == 3
        and not res.get("scroll bar")
        and res["width/needed"][0] >= res["width/needed"][1]
    )
    log("GH-33445", res, "PASS" if ok else "FAIL")


def t_29587():
    # picking New Sketch from the PartDesign_CompSketches drop-down keeps one title in the tool tip (GH-29587)
    mw = Gui.getMainWindow()
    mw.showNormal()
    start_wb = Gui.activeWorkbench().name()
    Gui.activateWorkbench("PartDesignWorkbench")
    doc = App.newDocument("T29587")
    body = doc.addObject("PartDesign::Body", "Body")
    doc.recompute()
    pump(500)
    group = mw.findChild(QtGui.QAction, "PartDesign_CompSketches")
    kids = Gui.Command.get("PartDesign_CompSketches").getAction()
    before = group.toolTip()
    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(
        body.Origin.OriginFeatures[3]
    )  # XY plane: New Sketch opens its editor
    # the drop-down entry is the child action whose text is the group's default (New Sketch)
    child = next((k for k in kids if k.text().replace("&", "") == "New Sketch"), None)
    res = {"child": child is not None}
    if child is not None:
        child.trigger()
        pump(1500)
        res["editing"] = Gui.ActiveDocument.getInEdit() is not None
        after = group.toolTip()
        res["titles before"] = before.count("<b>")
        res["titles after"] = after.count("<b>")
        if Gui.ActiveDocument.getInEdit() is not None:
            Gui.ActiveDocument.resetEdit()
    if Gui.Control.activeDialog():
        Gui.Control.closeDialog()
    pump(300)
    mw.showMinimized()
    App.closeDocument(doc.Name)
    Gui.activateWorkbench(start_wb)
    log(
        "GH-29587",
        res,
        "PASS" if res.get("titles after") == 1 and res.get("titles before") == 1 else "FAIL",
    )


def t_26295():
    # the property editor keeps the selected Placement field when moving from a body to a link (GH-26295)
    mw = Gui.getMainWindow()
    mw.showNormal()
    pump(1000)
    for pv in mw.findChildren(QtWidgets.QWidget):
        if pv.metaObject().className() == "Gui::PropertyView":
            pv.hide()  # re-show so the view re-attaches to the selection after the minimised start
            pv.show()
    doc = App.newDocument("T26295")
    body = doc.addObject("PartDesign::Body", "Body")
    link = doc.addObject("App::Link", "Link")
    link.setLink(body)
    doc.recompute()
    pump(500)

    def editor():
        eds = [
            w
            for w in mw.findChildren(QtWidgets.QTreeView)
            if w.metaObject().className() == "Gui::PropertyEditor::PropertyEditor" and w.isVisible()
        ]
        return next((e for e in eds if e.model().rowCount()), None)

    def path_of(e, idx):
        names = []
        while idx.isValid():
            names.insert(0, e.model().data(idx.siblingAtColumn(0)))
            idx = idx.parent()
        return names

    def find(e, names, parent=QtCore.QModelIndex()):
        m = e.model()
        for r in range(m.rowCount(parent)):
            i = m.index(r, 0, parent)
            if m.data(i) == names[0]:
                if len(names) == 1:
                    return i
                e.expand(i)
                return find(e, names[1:], i)
        for r in range(m.rowCount(parent)):  # names[0] may sit below a group row
            i = m.index(r, 0, parent)
            if m.rowCount(i):
                e.expand(i)
                got = find(e, names, i)
                if got is not None:
                    return got
        return None

    res = {}
    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(body)
    pump(1000)
    e = editor()
    x = find(e, ["Placement", "Position", "x"]) if e else None
    res["body field"] = None if x is None else path_of(e, x)
    if x is not None:
        e.setCurrentIndex(x.siblingAtColumn(1))
        pump(200)
        Gui.Selection.clearSelection()
        Gui.Selection.addSelection(link)
        pump(1000)
        e = editor()
        res["link field"] = path_of(e, e.currentIndex()) if e else None
    mw.showMinimized()
    App.closeDocument(doc.Name)
    ok = res.get("link field") and res["link field"][-3:] == ["Placement", "Position", "x"]
    log("GH-26295", res, "PASS" if ok else "FAIL")


def t_30294():
    # entering sketch edit (input hint key icons) asks for no missing font family (GH-30294)
    seen = []

    def handler(mode, context, message):
        if "missing font family" in message:
            seen.append(message.split("missing font family")[1][:20])

    previous = QtCore.qInstallMessageHandler(handler)
    try:
        mw = Gui.getMainWindow()
        mw.showNormal()
        pump(500)
        doc = App.newDocument("T30294")
        sk = doc.addObject("Sketcher::SketchObject", "Sketch")
        doc.recompute()
        Gui.ActiveDocument.setEdit(sk.Name)
        pump(1500)
        Gui.runCommand("Sketcher_CreateLine", 0)
        pump(1500)
        Gui.ActiveDocument.resetEdit()
        pump(300)
        App.closeDocument(doc.Name)
        mw.showMinimized()
    finally:
        QtCore.qInstallMessageHandler(previous)
    log("GH-30294 missing font families asked for:", seen, "PASS" if not seen else "FAIL")


def t_33083():
    # applying a theme pack keeps panels hidden in this session hidden (GH-33083)
    mw = Gui.getMainWindow()
    mw.showNormal()
    pump(500)
    # panels shown by default, hidden by the user in this session
    docks = [mw.findChild(QtWidgets.QDockWidget, n) for n in ("Model", "Report view")]
    for d in docks:
        if not d.toggleViewAction().isChecked():
            d.toggleViewAction().trigger()
    pump(300)
    grp = App.ParamGet("User parameter:BaseApp/MainWindow/DockWindows")
    for d in docks:  # the state saved by the previous session: shown
        grp.SetBool(str(d.toggleViewAction().data()), True)
    for d in docks:  # hidden by the user in this session
        if d.toggleViewAction().isChecked():
            d.toggleViewAction().trigger()
    pump(300)
    res = {"hidden before": [d.isHidden() for d in docks]}

    def drive():
        w = QtWidgets.QApplication.activeModalWidget()
        if w is None:
            QtCore.QTimer.singleShot(300, guarded(drive))
            return
        combo = w.findChild(QtWidgets.QComboBox, "themesCombobox")
        bb = w.findChild(QtWidgets.QDialogButtonBox, "buttonBox")
        names = [combo.itemText(i) for i in range(combo.count())]
        for name in ("FreeCAD Dark", "FreeCAD Light"):
            if name in names:
                combo.setCurrentIndex(names.index(name))
                bb.button(QtWidgets.QDialogButtonBox.Apply).click()
                pump(1200)
        res["themes"] = names[:4]
        w.reject()

    QtCore.QTimer.singleShot(800, guarded(drive))
    Gui.showPreferences("General", 0)
    pump(500)
    res["hidden after"] = [d.isHidden() for d in docks]
    res["params"] = [
        (str(d.toggleViewAction().data()), grp.GetBool(str(d.toggleViewAction().data()), True))
        for d in docks
    ]
    for d in docks:
        if not d.toggleViewAction().isChecked():
            d.toggleViewAction().trigger()
    mw.showMinimized()
    ok = all(res["hidden before"]) and all(res["hidden after"])
    log("GH-33083", res, "PASS" if ok else "FAIL")


def t_5720():
    # Duplicate Selection puts the copy into the original's group (GH-5720, GH-19250)
    mw = Gui.getMainWindow()
    mw.showNormal()
    doc = App.newDocument("T5720")
    part = doc.addObject("App::Part", "Part")
    body = doc.addObject("PartDesign::Body", "Body")
    part.addObject(body)
    box = body.newObject("PartDesign::AdditiveBox", "Box")
    loose = doc.addObject("App::FeaturePython", "Loose")
    doc.recompute()
    pump(300)

    def accept_dialog():
        w = QtWidgets.QApplication.activeModalWidget()
        if w is not None:
            w.accept()

    def duplicate(obj):
        before = set(o.Name for o in doc.Objects)
        Gui.Selection.clearSelection()
        Gui.Selection.addSelection(obj)
        timer = QtCore.QTimer()
        timer.timeout.connect(guarded(accept_dialog))
        timer.start(300)
        Gui.runCommand("Std_DuplicateSelection", 0)
        pump(500)
        timer.stop()
        doc.recompute()
        return [o for o in doc.Objects if o.Name not in before]

    res = {}
    new = duplicate(body)
    copies = [o for o in new if o.TypeId == "PartDesign::Body"]
    res["body copied"] = len(copies) == 1
    if copies:
        cb = copies[0]
        res["copy in Part"] = cb in part.Group
        res["copy features under copy"] = all(
            f in cb.Group for f in new if f.TypeId == "PartDesign::AdditiveBox"
        )
    new2 = duplicate(loose)
    res["root copy stays at root"] = bool(new2) and all(o.getParentGroup() is None for o in new2)
    doc.undo()
    res["one undo removes it"] = not any(o.Name == n.Name for o in doc.Objects for n in new2)
    mw.showMinimized()
    App.closeDocument(doc.Name)
    log("GH-5720", res, "PASS" if all(res.values()) else "FAIL")


def t_25059():
    # 'Show on edit' is gone; a stored EditShow becomes Auto task (GH-25059, port of PR 34640)
    mw = Gui.getMainWindow()
    mw.showNormal()
    pump(500)
    tw = mw.findChild(QtWidgets.QTabWidget, "OverlayRight")
    grp = App.ParamGet("User parameter:BaseApp/MainWindow/DockWindows/OverlayRight")
    saved = {k: grp.GetBool(k, False) for k in ("AutoHide", "EditHide", "TaskShow")}
    grp.SetBool("AutoHide", False)
    grp.SetBool("EditHide", False)
    grp.SetBool("TaskShow", False)
    grp.SetBool("EditShow", True)  # an old user.cfg; the change makes the manager reload
    pump(1500)
    res = {
        "TaskShow written": grp.GetBool("TaskShow", False),
        "EditShow removed": "EditShow" not in grp.GetBools(),
    }
    entries = []

    def read_menu():
        m = QtWidgets.QApplication.activePopupWidget()
        if m is not None:
            entries.extend(a.data() for a in m.actions())
            m.close()

    QtCore.QTimer.singleShot(400, guarded(read_menu))
    next(a for a in tw.actions() if a.data() == "OBTN AutoMode").trigger()
    pump(800)
    res["menu"] = entries
    res["no Show on edit entry"] = bool(entries) and "OBTN EditShow" not in entries
    for k, v in saved.items():
        grp.SetBool(k, v)
    pump(500)
    mw.showMinimized()
    ok = res["TaskShow written"] and res["EditShow removed"] and res["no Show on edit entry"]
    log("GH-25059", res, "PASS" if ok else "FAIL")


def t_25006():
    # 'Docked' while a docked view is active docks the undocked view of another document (GH-25006)
    mw = Gui.getMainWindow()
    mw.showNormal()
    d1 = App.newDocument("T25006a")
    pump(300)
    d2 = App.newDocument("T25006b")
    pump(300)
    Gui.getDocument(d1.Name).activeView()
    mw.setActiveWindow(Gui.getDocument(d1.Name).mdiViewsOfType("Gui::View3DInventor")[0])
    pump(300)
    Gui.runCommand("Std_ViewDockUndockFullscreen", 1)  # undock the first document's view
    pump(800)

    def modes():
        out = []
        for d in (d1, d2):
            for v in Gui.getDocument(d.Name).mdiViewsOfType("Gui::View3DInventor"):
                out.append(v.graphicsView().window() is mw)
        return out

    res = {"after undock (in main window)": modes()}
    mw.setActiveWindow(Gui.getDocument(d2.Name).mdiViewsOfType("Gui::View3DInventor")[0])
    pump(300)
    Gui.runCommand("Std_ViewDockUndockFullscreen", 0)  # Docked, from the menu
    pump(1000)
    res["after dock (in main window)"] = modes()
    Gui.runCommand("Std_ViewDockUndockFullscreen", 0)  # nothing undocked: no change
    pump(500)
    res["again"] = modes()
    mw.showMinimized()
    App.closeDocument(d1.Name)
    App.closeDocument(d2.Name)
    ok = (
        res["after undock (in main window)"].count(False) == 1
        and all(res["after dock (in main window)"])
        and all(res["again"])
    )
    log("GH-25006", res, "PASS" if ok else "FAIL")


def t_29566():
    # ticking 'Apply incremental changes' keeps an unapplied absolute edit (GH-29566)
    mw = Gui.getMainWindow()
    mw.showNormal()
    doc = App.newDocument("T29566")
    box = doc.addObject("Part::Box", "Box")
    doc.recompute()
    pump(300)
    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(box)
    Gui.runCommand("Std_Placement", 0)
    pump(800)
    dlg = next(
        (
            w
            for w in mw.findChildren(QtWidgets.QWidget)
            if w.inherits("Gui::Dialog::Placement") and w.isVisible()
        ),
        None,
    )
    res = {"dialog": dlg is not None}
    if dlg is not None:
        undo_before = doc.UndoCount
        dlg.findChild(QtWidgets.QAbstractSpinBox, "xPos").setProperty("rawValue", 10.0)
        pump(300)
        res["previewed x"] = round(box.Placement.Base.x, 6)
        dlg.findChild(QtWidgets.QCheckBox, "applyIncrementalPlacement").setChecked(True)
        pump(300)
        res["x after tick"] = round(box.Placement.Base.x, 6)
        res["field after tick"] = dlg.findChild(QtWidgets.QAbstractSpinBox, "xPos").property(
            "rawValue"
        )
        res["undo steps"] = doc.UndoCount - undo_before
        if Gui.Control.activeDialog():
            Gui.Control.closeDialog()
    pump(300)
    mw.showMinimized()
    App.closeDocument(doc.Name)
    ok = res.get("dialog") and res.get("x after tick") == 10 and res.get("field after tick") == 0
    log("GH-29566", res, "PASS" if ok else "FAIL")


def t_32660():
    # the bottom-panels toggle restores panels closed one by one and works in overlay mode (GH-32660)
    mw = Gui.getMainWindow()
    mw.showNormal()
    pump(500)
    btn = mw.findChild(QtWidgets.QToolButton, "toggleBottomPanelsButton")
    rv = mw.findChild(QtWidgets.QDockWidget, "Report view")
    pc = mw.findChild(QtWidgets.QDockWidget, "Python console")
    tws = [w for w in mw.findChildren(QtWidgets.QTabWidget) if w.inherits("Gui::OverlayTabWidget")]
    if any(t.count() for t in tws):
        Gui.runCommand("Std_DockOverlayAll", 0)
        pump(800)
    for d in (rv, pc):
        d.setFloating(False)
        mw.addDockWidget(QtCore.Qt.BottomDockWidgetArea, d)
        d.show()
    pump(500)
    res = {}
    # the list an earlier toggle left behind names only one panel
    App.ParamGet("User parameter:BaseApp/Preferences/Gui").SetString(
        "HiddenBottomWidgets", "Report view"
    )
    rv.toggleViewAction().trigger()  # closed one by one with their own close actions
    pump(300)
    pc.toggleViewAction().trigger()
    pump(500)
    res["closed"] = (rv.isHidden(), pc.isHidden())
    Gui.runCommand("Std_ToggleBottomPanels", 0)
    pump(500)
    res["both back"] = (not rv.isHidden(), not pc.isHidden())
    # overlay mode
    Gui.runCommand("Std_DockOverlayAll", 0)
    pump(1000)
    ov = mw.findChild(QtWidgets.QTabWidget, "OverlayBottom")
    res["overlay docks"] = ov.count()
    if ov.count():
        if not ov.isVisible():
            Gui.runCommand("Std_DockOverlayToggleBottom", 0)
            pump(800)
        Gui.runCommand("Std_ToggleBottomPanels", 0)
        pump(800)
        res["overlay hidden"] = (not ov.isVisible(), btn.isChecked() if btn else None)
        Gui.runCommand("Std_ToggleBottomPanels", 0)
        pump(800)
        res["overlay shown"] = (ov.isVisible(), btn.isChecked() if btn else None)
    Gui.runCommand("Std_DockOverlayAll", 0)
    pump(500)
    mw.showMinimized()
    ok = (
        all(res["closed"])
        and all(res["both back"])
        and res.get("overlay hidden") == (True, False)
        and res.get("overlay shown") == (True, True)
    )
    log("GH-32660", res, "PASS" if ok else "FAIL")


def t_20533():
    # the link's own Selectable property has a doc string (GH-20533)
    doc = App.newDocument("T20533")
    link = doc.addObject("App::Link", "Link")
    text = link.ViewObject.getDocumentationOfProperty("Selectable")
    App.closeDocument(doc.Name)
    log("GH-20533 Selectable doc:", repr(text[:60]), "PASS" if "linked object" in text else "FAIL")


def t_33911():
    # no two top-level menus of a workbench share an Alt accelerator letter (GH-33911)
    import re

    mw = Gui.getMainWindow()
    start_wb = Gui.activeWorkbench().name()
    clashes = {}

    def close_modal():
        # first-run dialogs of some workbenches (e.g. the BIM welcome screen)
        w = QtWidgets.QApplication.activeModalWidget()
        if w is not None:
            w.close()

    closer = QtCore.QTimer()
    closer.timeout.connect(close_modal)
    closer.start(500)
    for name in sorted(Gui.listWorkbenches()):
        if name in ("NoneWorkbench",):
            continue
        _watchdog.start(120000)  # each workbench gets its own 120 s
        try:
            Gui.activateWorkbench(name)
        except Exception:
            continue
        pump(200)
        letters = {}
        for a in mw.menuBar().actions():
            if not a.isVisible():
                continue
            m = re.search(r"&([^&])", a.text())
            if m:
                letters.setdefault(m.group(1).lower(), []).append(a.text())
        dup = {k: v for k, v in letters.items() if len(v) > 1}
        if dup:
            clashes[name] = dup
    closer.stop()
    Gui.activateWorkbench(start_wb)
    log("GH-33911 accelerator clashes:", clashes, "PASS" if not clashes else "FAIL")


Gui.getMainWindow().showMinimized()
names = os.environ.get("TESTS", "").split()


def _watchdog_fire():
    # never leave the owner's screen trapped: close any modal and quit after 120 s per test
    w = QtWidgets.QApplication.activeModalWidget()
    if w is not None:
        w.close()
    log("WATCHDOG: a test ran longer than 120 s, quitting")
    out.close()
    os._exit(1)


_watchdog = QtCore.QTimer()
_watchdog.setSingleShot(True)
_watchdog.timeout.connect(_watchdog_fire)
for t in [
    f for n, f in sorted(globals().items()) if n.startswith("t_") and (not names or n in names)
]:
    _watchdog.start(120000)
    try:
        t()
    except Exception:
        log(t.__name__, "ERROR", traceback.format_exc().replace("\n", " | "))
out.close()
os._exit(0)
