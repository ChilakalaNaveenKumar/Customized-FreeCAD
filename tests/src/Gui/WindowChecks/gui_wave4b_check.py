# Window checks for Gui fixes (wave 4b); run: RESULT=out.txt TESTS=t_34401 lane_tools/fcgui.sh gui_wave4b_check.py
import os, traceback, tempfile
import FreeCAD as App, FreeCADGui as Gui
from PySide import QtCore, QtGui, QtWidgets

OUT = os.environ.get("RESULT", os.path.join(tempfile.gettempdir(), "gui_wave4b_results.txt"))
out = open(OUT, "w")


_held = None  # lines of the running window test, written once the attempt counts


def log(*a):
    line = " ".join(str(x) for x in a) + "\n"
    if _held is not None:
        _held.append(line)
        return
    out.write(line)
    out.flush()


def pump(ms=400):
    loop = QtCore.QEventLoop()
    QtCore.QTimer.singleShot(ms, loop.quit)
    loop.exec_()


def _watchdog():
    # close any modal dialog nobody expects; never keep the window up longer than 120 s
    w = QtWidgets.QApplication.activeModalWidget()
    if w is not None and not getattr(w, "_expected", False):
        log("WATCHDOG closed", type(w).__name__, w.windowTitle())
        w.reject()


_wd = QtCore.QTimer()
_wd.timeout.connect(_watchdog)
_wd.start(3000)
QtCore.QTimer.singleShot(120000, lambda: (log("WATCHDOG timeout"), out.close(), os._exit(1)))


def same_icon(a, b):
    return a.pixmap(32, 32).toImage() == b.pixmap(32, 32).toImage()


def t_34401():
    # compact navigation indicator picks icons from the Theme parameter (GH-34401)
    import NavigationIndicatorGui as nav

    p = App.ParamGet("User parameter:BaseApp/Preferences/MainWindow")
    old = (p.GetString("Theme"), p.GetString("StyleSheet"))
    p.SetString("Theme", "FreeCAD Dark")
    p.SetString("StyleSheet", "FreeCAD.qss")
    nav.RePopulateIcons()
    light = same_icon(nav.a1.icon(), QtGui.QIcon(":/icons/NavigationBlender_light.svg"))
    p.SetString("Theme", "FreeCAD Light")
    nav.RePopulateIcons()
    dark = same_icon(nav.a1.icon(), QtGui.QIcon(":/icons/NavigationBlender_dark.svg"))
    p.SetString("Theme", old[0])
    p.SetString("StyleSheet", old[1])
    log(
        "GH-34401 dark theme->light icons:",
        light,
        "light theme->dark icons:",
        dark,
        "PASS" if light and dark else "FAIL",
    )


def t_32901():
    # grabFramebuffer renders the scene now instead of reading a stale/discarded FBO (GH-32901)
    from PySide6 import QtOpenGLWidgets

    doc = App.newDocument("T32901")
    view = Gui.ActiveDocument.ActiveView.getViewer()
    view.setGradientBackground("NONE")
    view.setBackgroundColor(0.0, 0.0, 1.0)
    pump(800)
    mdi = Gui.getMainWindow().findChild(QtWidgets.QMdiArea)
    sub = mdi.activeSubWindow() or mdi.subWindowList()[-1]
    gl = [w for w in sub.findChildren(QtOpenGLWidgets.QOpenGLWidget) if w.width() > 50][0]
    view.setBackgroundColor(1.0, 0.0, 0.0)  # no event processing before the grab
    img = gl.grabFramebuffer()
    c = QtGui.QColor(img.pixel(img.width() // 2, 5))
    App.closeDocument(doc.Name)
    log(
        "GH-32901 grab colour after change:",
        c.name(),
        "PASS" if c.red() > 200 and c.blue() < 50 else "FAIL",
    )


def t_29122():
    # Blender style: LMB released before RMB after an LMB+RMB pan must not reach the scene (GH-29122)
    from PySide6 import QtOpenGLWidgets

    doc = App.newDocument("T29122")
    view = Gui.ActiveDocument.ActiveView
    view.setNavigationType("Gui::BlenderNavigationStyle")
    pump(500)
    mdi = Gui.getMainWindow().findChild(QtWidgets.QMdiArea)
    gl = [w for w in mdi.findChildren(QtOpenGLWidgets.QOpenGLWidget) if w.width() > 50][0]
    seen = []

    def cb(info):
        if info["Type"] == "SoMouseButtonEvent":
            seen.append((info["Button"], info["State"]))

    cbid = view.addEventCallback("SoMouseButtonEvent", cb)
    L, R = QtCore.Qt.LeftButton, QtCore.Qt.RightButton

    def send(kind, pos, button, buttons):
        p = QtCore.QPointF(*pos)
        ev = QtGui.QMouseEvent(kind, p, gl.mapToGlobal(p), button, buttons, QtCore.Qt.NoModifier)
        QtWidgets.QApplication.sendEvent(gl, ev)
        pump(60)

    def gesture(first_up, second_up):
        seen.clear()
        send(QtCore.QEvent.MouseButtonPress, (100, 100), L, L)
        send(QtCore.QEvent.MouseButtonPress, (100, 100), R, L | R)
        for x in range(110, 200, 10):
            send(QtCore.QEvent.MouseMove, (x, 120), QtCore.Qt.NoButton, L | R)
        rest = R if first_up == L else L
        send(QtCore.QEvent.MouseButtonRelease, (200, 120), first_up, rest)
        send(QtCore.QEvent.MouseMove, (210, 125), QtCore.Qt.NoButton, rest)
        send(QtCore.QEvent.MouseButtonRelease, (210, 125), second_up, QtCore.Qt.NoButton)
        return [s for s in seen if s[1] == "UP"]

    right_first = gesture(R, L)
    left_first = gesture(L, R)
    view.removeEventCallback("SoMouseButtonEvent", cbid)
    App.closeDocument(doc.Name)
    log(
        "GH-29122 releases reaching the scene, RMB first:",
        right_first,
        "LMB first:",
        left_first,
        "PASS" if ("BUTTON1", "UP") not in left_first else "FAIL",
    )


def t_33704():
    # opening the image plane settings while the plane is in Transform edit ends that edit (GH-33704)
    img = QtGui.QImage(64, 32, QtGui.QImage.Format_RGB32)
    img.fill(QtGui.QColor("orange"))
    path = os.path.join(tempfile.mkdtemp(), "plane.png")
    img.save(path)
    doc = App.newDocument("T33704")
    plane = doc.addObject("Image::ImagePlane", "Plane")
    plane.ImageFile = path
    doc.recompute()
    pump(500)
    gdoc = Gui.getDocument(doc.Name)
    gdoc.setEdit(plane, 1)  # Transform
    pump(500)
    before = gdoc.getInEdit() is not None
    plane.ViewObject.doubleClicked()
    pump(500)
    after = gdoc.getInEdit()
    dlg = Gui.Control.activeDialog()
    Gui.Control.closeDialog()
    pump(300)
    gdoc.resetEdit()
    App.closeDocument(doc.Name)
    log(
        "GH-33704 in Transform before:",
        before,
        "still in edit after opening settings:",
        after is not None,
        "dialog open:",
        dlg,
        "PASS" if before and after is None and dlg else "FAIL",
    )


def t_17904():
    # an active Body reached through a collapsed link to another document shows in the tree (GH-17904)
    d = tempfile.mkdtemp()
    pdoc = App.newDocument("TreeLinkPart17904")
    part = pdoc.addObject("App::Part", "Part")
    body = pdoc.addObject("PartDesign::Body", "Body")
    part.addObject(body)
    pdoc.recompute()
    pdoc.saveAs(os.path.join(d, "TreeLinkPart17904.FCStd"))
    adoc = App.newDocument("TreeLinkAsm17904")
    adoc.saveAs(os.path.join(d, "TreeLinkAsm17904.FCStd"))
    link = adoc.addObject("App::Link", "Link")
    link.setLink(part)
    adoc.recompute()
    Gui.setActiveDocument(adoc.Name)
    pump(300)
    trees = [
        t
        for t in Gui.getMainWindow().findChildren(QtWidgets.QTreeWidget)
        if t.inherits("Gui::TreeWidget")
    ]

    def body_items():
        # (bold or coloured) of every Body item below the assembly document, read while walking
        found = []
        for tree in trees:
            for i in range(tree.topLevelItemCount()):
                top = tree.topLevelItem(i)
                if top.text(0) != adoc.Label:
                    continue
                stack = [top]
                while stack:
                    item = stack.pop()
                    for j in range(item.childCount()):
                        c = item.child(j)
                        if c.text(0) == body.Label:
                            found.append(
                                c.font(0).bold() or c.background(0).style() != QtCore.Qt.NoBrush
                            )
                        stack.append(c)
        return found

    before = len(body_items())
    view = Gui.getDocument(adoc.Name).ActiveView
    view.setActiveObject("pdbody", body)
    pump(300)
    items = body_items()
    shown = any(items)
    view.setActiveObject("pdbody", None)
    pump(200)
    App.closeDocument(adoc.Name)
    App.closeDocument(pdoc.Name)
    log(
        "GH-17904 items before:",
        before,
        "after:",
        len(items),
        "highlighted:",
        shown,
        "PASS" if before == 0 and shown else "FAIL",
    )


def t_13031():
    # saveImage right after showing an object in front of the fitted box draws it (GH-13031)
    doc = App.newDocument("T13031")
    rear = doc.addObject("Part::Box", "Rear")
    plate = doc.addObject("Part::Box", "Plate")
    plate.Length = plate.Width = 60
    plate.Height = 1
    d = App.Vector(1, -1, 1).normalize()
    rot = App.Rotation(App.Vector(0, 0, 1), d)
    plate.Placement = App.Placement(
        App.Vector(5, 5, 5) + d * 15 - rot.multVec(App.Vector(30, 30, 0)), rot
    )
    doc.recompute()
    plate.ViewObject.ShapeColor = (1.0, 0.0, 0.0)
    view = Gui.ActiveDocument.ActiveView
    path = os.path.join(tempfile.mkdtemp(), "t13031.png")
    res = {}
    for cam in ("Orthographic", "Perspective"):
        view.setCameraType(cam)
        plate.Visibility = False
        view.viewIsometric()
        view.fitAll()
        plate.Visibility = True
        view.saveImage(path, 300, 300, "#9D0A9D")
        im = QtGui.QImage(path)
        res[cam] = sum(
            1
            for y in range(0, 300, 3)
            for x in range(0, 300, 3)
            if QtGui.QColor(im.pixel(x, y)).red() > 150 and QtGui.QColor(im.pixel(x, y)).blue() < 60
        )
    App.closeDocument(doc.Name)
    log("GH-13031 red plate samples:", res, "PASS" if all(v > 50 for v in res.values()) else "FAIL")


def t_15873():
    # changing the tree icon size redraws existing object icons at the new size (GH-15873)
    doc = App.newDocument("T15873")
    doc.addObject("Part::Box", "Box")
    doc.recompute()
    pump(500)
    p = App.ParamGet("User parameter:BaseApp/Preferences/TreeView")
    old = p.GetInt("IconSize", 0)

    def heights():
        hs = []
        for tree in Gui.getMainWindow().findChildren(QtWidgets.QTreeWidget):
            if not tree.inherits("Gui::TreeWidget"):
                continue
            it = QtWidgets.QTreeWidgetItemIterator(tree)
            while it.value():
                item = it.value()
                if item.text(0) == "Box":
                    hs.append(item.icon(0).actualSize(QtCore.QSize(1000, 1000)).height())
                it += 1
        return hs

    before = heights()
    p.SetInt("IconSize", 40)
    pump(500)
    after = heights()
    p.SetInt("IconSize", old)
    pump(300)
    App.closeDocument(doc.Name)
    log(
        "GH-15873 icon heights before/after IconSize 40:",
        before,
        after,
        "PASS" if after and before and min(after) > max(before) else "FAIL",
    )


def t_31952():
    # the Customize dialog's Help button opens its documentation page, not What's This (GH-31952)
    import Help

    calls = []
    orig = Help.show
    Help.show = lambda *a, **k: calls.append(a)
    try:
        Gui.runCommand("Std_DlgCustomize")
        pump(800)
        dlg = [
            w
            for w in QtWidgets.QApplication.topLevelWidgets()
            if w.metaObject().className() == "Gui::Dialog::DlgCustomizeImp" and w.isVisible()
        ]
        btn = [
            b
            for b in dlg[0].findChildren(QtWidgets.QPushButton)
            if b.text().replace("&", "") == "Help"
        ]
        btn[0].click()
        pump(300)
        whats = QtWidgets.QWhatsThis.inWhatsThisMode()
        if whats:
            QtWidgets.QWhatsThis.leaveWhatsThisMode()
        dlg[0].close()
        pump(300)
    finally:
        Help.show = orig
    log(
        "GH-31952 help calls:",
        calls,
        "whats-this mode:",
        whats,
        "PASS" if calls and not whats else "FAIL",
    )


def t_30819():
    # the calibration length field gets keyboard focus back after the view is panned (GH-30819)
    from PySide6 import QtOpenGLWidgets

    img = QtGui.QImage(200, 100, QtGui.QImage.Format_RGB32)
    img.fill(QtGui.QColor("orange"))
    path = os.path.join(tempfile.mkdtemp(), "cal.png")
    img.save(path)
    doc = App.newDocument("T30819")
    plane = doc.addObject("Image::ImagePlane", "Plane")
    plane.ImageFile = path
    doc.recompute()
    view = Gui.ActiveDocument.ActiveView
    view.setNavigationType("Gui::RevitNavigationStyle")
    view.viewTop()
    view.fitAll()
    pump(500)
    plane.ViewObject.doubleClicked()
    pump(500)
    btn = [
        b
        for b in Gui.getMainWindow().findChildren(QtWidgets.QPushButton)
        if b.objectName() == "pushButtonScale"
    ]
    btn[0].click()
    pump(300)
    mdi = Gui.getMainWindow().findChild(QtWidgets.QMdiArea)
    sub = mdi.activeSubWindow() or mdi.subWindowList()[-1]
    gl = [w for w in sub.findChildren(QtOpenGLWidgets.QOpenGLWidget) if w.width() > 50][0]
    cx, cy = gl.width() // 2, gl.height() // 2
    L, M, N = QtCore.Qt.LeftButton, QtCore.Qt.MiddleButton, QtCore.Qt.NoButton

    def send(kind, pos, button, buttons):
        p = QtCore.QPointF(*pos)
        ev = QtGui.QMouseEvent(kind, p, gl.mapToGlobal(p), button, buttons, QtCore.Qt.NoModifier)
        QtWidgets.QApplication.sendEvent(gl, ev)
        pump(80)

    for x in (cx - 40, cx + 40):
        send(QtCore.QEvent.MouseMove, (x, cy), N, N)
        send(QtCore.QEvent.MouseButtonPress, (x, cy), L, L)
        send(QtCore.QEvent.MouseButtonRelease, (x, cy), L, N)
    spin = [w for w in sub.findChildren(QtWidgets.QAbstractSpinBox) if w.isVisible()]

    def focused():
        f = Gui.getMainWindow().focusWidget()
        return bool(spin) and f is not None and (f is spin[0] or spin[0].isAncestorOf(f))

    before = focused()
    send(QtCore.QEvent.MouseButtonPress, (cx, cy + 30), M, M)
    gl.setFocus(QtCore.Qt.MouseFocusReason)  # what Qt does on a real (spontaneous) press
    for dx in range(0, 60, 10):
        send(QtCore.QEvent.MouseMove, (cx + dx, cy + 30), N, M)
    send(QtCore.QEvent.MouseButtonRelease, (cx + 60, cy + 30), M, N)
    send(QtCore.QEvent.MouseMove, (cx + 65, cy + 32), N, N)
    after = focused()
    Gui.Control.closeDialog()
    pump(300)
    App.closeDocument(doc.Name)
    log(
        "GH-30819 length field:",
        bool(spin),
        "focused before pan:",
        before,
        "after pan:",
        after,
        "PASS" if spin and after else "FAIL",
    )


def t_25061():
    # a Body deleted and recreated with the same name inside a Part shows under the Part (GH-25061)
    doc = App.newDocument("T25061")
    boat = doc.addObject("App::Part", "boat")
    doc.recompute()

    def float_boat():
        if "hull" in [o.Label for o in doc.Objects]:
            doc.getObject("hull").removeObjectsFromDocument()
            doc.removeObject("hull")
            doc.recompute()
        hull = doc.addObject("PartDesign::Body", "hull")
        doc.recompute()
        boat.addObject(hull)
        doc.recompute()
        Gui.activateView("Gui::View3DInventor", True)
        Gui.activeView().setActiveObject("pdbody", hull)
        pump(300)

    def hull_parents():
        # parent label of every 'hull' row, via model indices (item wrappers go stale on reuse)
        res = []
        for tree in Gui.getMainWindow().findChildren(QtWidgets.QTreeWidget):
            if not tree.inherits("Gui::TreeWidget"):
                continue
            m = tree.model()
            stack = [(m.index(r, 0), None) for r in range(m.rowCount())]
            while stack:
                idx, parent_text = stack.pop()
                text = m.data(idx)
                if text == "hull":
                    res.append(parent_text)
                stack.extend((m.index(r, 0, idx), text) for r in range(m.rowCount(idx)))
        return res

    runs = []
    for _ in range(4):
        float_boat()
        runs.append(hull_parents())
    App.closeDocument(doc.Name)
    good = all(r and all(p == "boat" for p in r) for r in runs)
    log("GH-25061 hull tree parents per run:", runs, "PASS" if good else "FAIL")


def property_editors():
    return [
        w
        for w in Gui.getMainWindow().findChildren(QtWidgets.QTreeView)
        if w.metaObject().className() == "Gui::PropertyEditor::PropertyEditor"
    ]


def property_editor():
    # the Data tab of the property view, shown
    data = [w for w in property_editors() if w.objectName() == "propertyEditorData"][0]
    w, child = data.parentWidget(), data
    while w is not None:
        if isinstance(w, QtWidgets.QTabWidget):
            for i in range(w.count()):
                if w.widget(i) is child or w.widget(i).isAncestorOf(child):
                    w.setCurrentIndex(i)
        child, w = w, w.parentWidget()
    pump(800)
    eds = [w for w in property_editors() if w.objectName() == "propertyEditorData"]
    return next((w for w in eds if w.isVisible()), eds[0])


def find_row(model, path, parent=QtCore.QModelIndex()):
    for r in range(model.rowCount(parent)):
        idx = model.index(r, 0, parent)
        if model.data(idx) == path[0]:
            return idx if len(path) == 1 else find_row(model, path[1:], idx)
    log(
        "no row",
        path[0],
        "in",
        [model.data(model.index(r, 0, parent)) for r in range(model.rowCount(parent))],
    )
    return None


def edit_row(editor, path, text, key=QtCore.Qt.Key_Return):
    # type into the row's editor like a user and press Enter
    idx = find_row(editor.model(), path)
    if idx is None:
        return False
    for i in range(1, len(path)):
        editor.expand(find_row(editor.model(), path[:i]))
    editor.scrollTo(idx)
    editor.setCurrentIndex(idx.siblingAtColumn(1))
    editor.edit(idx.siblingAtColumn(1))
    pump(300)
    lines = [w for w in editor.viewport().findChildren(QtWidgets.QLineEdit) if w.isVisible()]
    line = lines[-1] if lines else None
    if line is None:
        log("no line edit; focus:", QtWidgets.QApplication.focusWidget())
        return False
    line.selectAll()
    for ch in text:  # typed key by key, as numeric editors apply while typing
        QtWidgets.QApplication.sendEvent(
            line, QtGui.QKeyEvent(QtCore.QEvent.KeyPress, 0, QtCore.Qt.NoModifier, ch)
        )
    pump(200)
    for t in (QtCore.QEvent.KeyPress, QtCore.QEvent.KeyRelease):
        QtWidgets.QApplication.sendEvent(line, QtGui.QKeyEvent(t, key, QtCore.Qt.NoModifier))
    pump(500)
    return True


def t_22847():
    # editing Position.z with two objects selected changes only z of each (GH-22847)
    doc = App.newDocument("T22847")
    b1 = doc.addObject("Part::Box", "B1")
    b2 = doc.addObject("Part::Box", "B2")
    b1.Placement = App.Placement(App.Vector(1, 2, 3), App.Rotation(App.Vector(0, 0, 1), 30))
    b2.Placement = App.Placement(App.Vector(10, 20, 30), App.Rotation(App.Vector(1, 0, 0), 45))
    doc.recompute()
    pump(500)
    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(doc.Name, "B1")
    Gui.Selection.addSelection(doc.Name, "B2")
    pump(500)
    editor = property_editor()
    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(doc.Name, "B1")
    Gui.Selection.addSelection(doc.Name, "B2")
    pump(1500)

    ok = edit_row(editor, ["Base", "Placement", "Position", "z"], "5 mm")
    p1, p2 = b1.Placement, b2.Placement
    good = (
        p1.Base.isEqual(App.Vector(1, 2, 5), 1e-9)
        and p2.Base.isEqual(App.Vector(10, 20, 5), 1e-9)
        and abs(p1.Rotation.Angle - 0.5235987756) < 1e-6
        and p2.Rotation.Axis.isEqual(App.Vector(1, 0, 0), 1e-9)
    )
    ok2 = edit_row(editor, ["Base", "Placement", "Angle"], "60 deg")
    q1, q2 = b1.Placement, b2.Placement
    log("after angle edit:", ok2, q1, q2)
    good = (
        good
        and q1.Base.isEqual(App.Vector(1, 2, 5), 1e-9)
        and q2.Base.isEqual(App.Vector(10, 20, 5), 1e-9)
        and abs(q1.Rotation.Angle - 1.0471975512) < 1e-6
        and abs(q2.Rotation.Angle - 1.0471975512) < 1e-6
        and q1.Rotation.Axis.isEqual(App.Vector(0, 0, 1), 1e-9)
        and q2.Rotation.Axis.isEqual(App.Vector(1, 0, 0), 1e-9)
    )
    Gui.Selection.clearSelection()
    App.closeDocument(doc.Name)
    log("GH-22847 edited:", ok, "B1:", p1, "B2:", p2, "PASS" if good else "FAIL")


def t_22847v():
    # the same for vector properties: only the edited coordinate changes on each object
    doc = App.newDocument("T22847v")
    vs = []
    for i, v in enumerate([App.Vector(1, 2, 3), App.Vector(10, 20, 30)]):
        o = doc.addObject("App::VarSet", "VS%d" % i)
        o.addProperty("App::PropertyVectorDistance", "Offset", "Base")
        o.Offset = v
        vs.append(o)
    doc.recompute()
    pump(500)
    editor = property_editor()
    Gui.Selection.clearSelection()
    for o in vs:
        Gui.Selection.addSelection(doc.Name, o.Name)
    pump(1500)
    ok = edit_row(editor, ["Base", "Offset", "y"], "7 mm")
    a, b = vs[0].Offset, vs[1].Offset
    Gui.Selection.clearSelection()
    App.closeDocument(doc.Name)
    good = a.isEqual(App.Vector(1, 7, 3), 1e-9) and b.isEqual(App.Vector(10, 7, 30), 1e-9)
    log("GH-22847 vector edited:", ok, a, b, "PASS" if good else "FAIL")


def t_30992():
    # Escape in a property editor restores the value, Return keeps it (GH-30992)
    doc = App.newDocument("T30992")
    vs = doc.addObject("App::VarSet", "VarSet")
    res = []
    for kind, initial, typed, expect in (
        ("Integer", 7, "42", 42),
        ("Float", 7.0, "42", 42.0),
        ("String", "original", "changed", "changed"),
    ):
        name = "Esc" + kind
        vs.addProperty("App::Property" + kind, name, "Base")
        vs.addProperty("App::Property" + kind, "Ret" + kind, "Base")
        setattr(vs, name, initial)
        setattr(vs, "Ret" + kind, initial)
    doc.recompute()
    pump(500)
    editor = property_editor()
    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(doc.Name, vs.Name)
    pump(1500)
    good = True
    for kind, initial, typed, expect in (
        ("Integer", 7, "42", 42),
        ("Float", 7.0, "42", 42.0),
        ("String", "original", "changed", "changed"),
    ):
        e = edit_row(editor, ["Base", "Esc " + kind], typed, QtCore.Qt.Key_Escape)
        r = edit_row(editor, ["Base", "Ret " + kind], typed, QtCore.Qt.Key_Return)
        esc, ret = getattr(vs, "Esc" + kind), getattr(vs, "Ret" + kind)
        res.append((kind, e, esc, r, ret))
        good = good and e and r and esc == initial and ret == expect
    Gui.Selection.clearSelection()
    App.closeDocument(doc.Name)
    log(
        "GH-30992 (kind, edited, after Esc, edited, after Return):", res, "PASS" if good else "FAIL"
    )


def t_17603():
    # typing 10/2 into a length row logs no unit error for the intermediate '10/' (GH-17603)
    doc = App.newDocument("T17603")
    c = doc.addObject("Part::Cylinder", "Cyl")
    doc.recompute()
    pump(500)
    editor = property_editor()
    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(doc.Name, "Cyl")
    pump(1500)

    rv = Gui.getMainWindow().findChild(QtWidgets.QTextEdit, "Report view")
    before = rv.toPlainText() if rv else ""
    ok = edit_row(editor, ["Cylinder", "Radius"], "10/2", QtCore.Qt.Key_Return)
    pump(500)
    after = rv.toPlainText() if rv else ""
    new = after[len(before) :]
    radius = c.Radius.Value
    App.closeDocument(doc.Name)
    log(
        "GH-17603 edited:",
        ok,
        "radius:",
        radius,
        "report:",
        repr(new[-200:]),
        "report view found:",
        rv is not None,
        (
            "PASS"
            if ok and abs(radius - 5) < 1e-9 and "Not matching Unit" not in new and rv is not None
            else "FAIL"
        ),
    )


def t_30841():
    # the parent Position row: typing a whole vector either applies it or the field is read-only (GH-30841)
    doc = App.newDocument("T30841")
    b = doc.addObject("Part::Box", "Box")
    doc.recompute()
    pump(500)
    editor = property_editor()
    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(doc.Name, "Box")
    pump(1500)
    idx = find_row(editor.model(), ["Base", "Placement", "Position"])
    editor.expand(find_row(editor.model(), ["Base", "Placement"]))
    editor.setCurrentIndex(idx.siblingAtColumn(1))
    editor.edit(idx.siblingAtColumn(1))
    pump(300)
    lines = [w for w in editor.viewport().findChildren(QtWidgets.QLineEdit) if w.isVisible()]
    ro = [l.isReadOnly() for l in lines]
    ok = edit_row(editor, ["Base", "Placement", "Position"], "[5 mm, 0 mm, 0 mm]")
    pos = b.Placement.Base
    App.closeDocument(doc.Name)
    log(
        "GH-30841 read-only:",
        ro,
        "typed:",
        ok,
        "position:",
        pos,
        "PASS" if (ro and all(ro)) or pos.isEqual(App.Vector(5, 0, 0), 1e-9) else "FAIL",
    )


def t_29011():
    # the expression dialog shows the result below the input, not hidden by the dropdown (GH-29011)
    doc = App.newDocument("T29011")
    doc.addObject("Part::Box", "Box")
    doc.recompute()
    editor = property_editor()
    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(doc.Name, "Box")
    pump(1500)
    editor.expand(find_row(editor.model(), ["Box"]))
    idx = find_row(editor.model(), ["Box", "Length"])
    editor.setCurrentIndex(idx.siblingAtColumn(1))
    editor.edit(idx.siblingAtColumn(1))
    pump(300)
    lines = [w for w in editor.viewport().findChildren(QtWidgets.QLineEdit) if w.isVisible()]
    QtWidgets.QApplication.sendEvent(
        lines[-1].parentWidget(),
        QtGui.QKeyEvent(QtCore.QEvent.KeyPress, QtCore.Qt.Key_Equal, QtCore.Qt.NoModifier, "="),
    )
    pump(800)
    dlg = next(
        (
            w
            for w in QtWidgets.QApplication.topLevelWidgets()
            if w.objectName() == "DlgExpressionInput" and w.isVisible()
        ),
        None,
    )
    if dlg is None:
        log("GH-29011 no expression dialog", "FAIL")
    else:
        edit = dlg.findChild(QtWidgets.QWidget, "expression")
        frame = dlg.findChild(QtWidgets.QFrame, "ctrlArea")
        below = (
            frame.mapTo(dlg, QtCore.QPoint(0, 0)).y()
            >= edit.mapTo(dlg, QtCore.QPoint(0, edit.height())).y() - 1
        )
        dlg._expected = True
        dlg.reject()
        log("GH-29011 result below input:", below, "PASS" if below else "FAIL")
    App.closeDocument(doc.Name)


def t_23741():
    # frame labels are drawn device-pixel-ratio times larger so they keep their size on HiDPI (GH-23741)
    from pivy import coin

    doc = App.newDocument("T23741")
    box = doc.addObject("Part::Box", "Box")
    doc.recompute()
    view = Gui.ActiveDocument.ActiveView
    Gui.getMainWindow().resize(1200, 800)
    view.viewIsometric()
    view.fitAll()
    pump(1500)

    def shot():
        view.redraw()
        pump(500)
        return Gui.getMainWindow().grab().toImage()

    base = shot()
    label = coin.SoType.fromName("SoFrameLabel").createInstance()
    label.string.setValue("Hi")
    label.name.setValue("Helvetica")
    label.size.setValue(20)
    label.textColor.setValue(1, 0, 1)
    label.backgroundColor.setValue(1, 0, 1)
    label.border.setValue(False)
    ann = coin.SoType.fromName("So3DAnnotation").createInstance()
    ann.addChild(label)
    box.ViewObject.RootNode.addChild(ann)
    img = shot()
    ys = [
        y
        for y in range(0, img.height(), 1)
        for x in range(0, img.width(), 3)
        if img.pixel(x, y) != base.pixel(x, y)
    ]
    h = (max(ys) - min(ys) + 1) if ys else 0
    dpr = img.devicePixelRatio()
    font = QtGui.QFont("Helvetica")
    font.setPointSizeF(20 * dpr)
    want = QtGui.QFontMetrics(font).height() + 2 * round(5 * dpr)
    box.ViewObject.RootNode.removeChild(ann)
    App.closeDocument(doc.Name)
    log(
        "GH-23741 dpr:",
        dpr,
        "label height px:",
        h,
        "expected about:",
        want,
        "PASS" if abs(h - want) <= 0.15 * want else "FAIL",
    )


def _gate_doc():
    doc = App.newDocument("TGate")
    import Part

    box = doc.addObject("Part::Feature", "Box")
    box.Shape = Part.makeBox(1, 1, 1)
    doc.recompute()
    return doc, box


def _allows(doc, sub):
    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(doc.Name, "Box", sub)
    ok = len(Gui.Selection.getSelectionEx()) > 0
    Gui.Selection.clearSelection()
    return ok


def t_16938():
    # a user filter survives a task gate that is added and removed (GH-16938)
    class AllowAll:
        def allow(self, doc, obj, sub):
            return True

    doc, box = _gate_doc()
    Gui.Selection.addSelectionGate("SELECT Part::Feature SUBELEMENT Edge")
    before = (_allows(doc, "Face1"), _allows(doc, "Edge1"))
    Gui.Selection.addSelectionGate(AllowAll())
    during = _allows(doc, "Face1")
    Gui.Selection.removeSelectionGate()
    after = (_allows(doc, "Face1"), _allows(doc, "Edge1"))
    Gui.Selection.removeSelectionGate()
    cleared = _allows(doc, "Face1")
    App.closeDocument(doc.Name)
    ok = before == (False, True) and during and after == (False, True) and cleared
    log(
        "GH-16938 before",
        before,
        "task gate",
        during,
        "after",
        after,
        "cleared",
        cleared,
        "PASS" if ok else "FAIL",
    )


def t_26645():
    # the Fillet task panel gives the user's selection filter back when it closes (GH-26645)
    Gui.activateWorkbench("PartDesignWorkbench")
    doc = App.newDocument("T26645")
    body = doc.addObject("PartDesign::Body", "Body")
    box = doc.addObject("PartDesign::AdditiveBox", "Box")
    body.addObject(box)
    doc.recompute()
    Gui.ActiveDocument.ActiveView.viewIsometric()
    Gui.runCommand("Part_SelectFilter", 1)  # edge filter, as picked in the toolbar
    pump(200)
    mw = Gui.getMainWindow()
    group = mw.findChild(QtGui.QAction, "Part_SelectFilter")
    edge_icon = (
        next(a for a in mw.findChildren(QtGui.QAction) if a.shortcut().toString() == "E, S")
        .icon()
        .pixmap(16, 16)
        .toImage()
    )

    def icon_edge():
        Gui.runCommand("Std_ViewFitAll")  # any command refreshes the command states
        pump(300)
        return group.icon().pixmap(16, 16).toImage() == edge_icon

    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(doc.Name, "Body", "Box.Edge1")
    Gui.runCommand("PartDesign_Fillet")
    pump(1500)
    opened = Gui.Control.activeDialog() is not None
    Gui.Control.closeDialog()
    pump(800)

    def face_ok():
        Gui.Selection.clearSelection()
        Gui.Selection.addSelection(doc.Name, "Body", "Box.Face1")
        r = len(Gui.Selection.getSelectionEx()) > 0
        Gui.Selection.clearSelection()
        return r

    face = face_ok()
    icon = icon_edge()
    Gui.Selection.removeSelectionGate()
    App.closeDocument(doc.Name)
    log(
        "GH-26645 panel opened",
        opened,
        "face selectable after panel",
        face,
        "edge icon",
        icon,
        "PASS" if opened and not face and icon else "FAIL",
    )


def tree_widget():
    return [
        w
        for w in Gui.getMainWindow().findChildren(QtWidgets.QTreeWidget)
        if w.metaObject().className() == "Gui::TreeWidget"
    ][0]


def tree_item(tree, label, nth=0):
    it = QtWidgets.QTreeWidgetItemIterator(tree)
    found = []
    while it.value():
        if it.value().text(0) == label:
            found.append(it.value())
        it += 1
    return found[nth]


def tree_drop(src_label, target_label, target_nth=0):
    # select the source row and drop it on the target row like a mouse drag would
    tree = tree_widget()
    tree.expandAll()
    pump(300)
    tree.clearSelection()
    tree_item(tree, src_label).setSelected(True)
    tgt = tree_item(tree, target_label, target_nth)
    pos = tree.visualItemRect(tgt).center()
    ev = QtGui.QDropEvent(
        QtCore.QPointF(pos),
        QtCore.Qt.MoveAction,
        QtCore.QMimeData(),
        QtCore.Qt.LeftButton,
        QtCore.Qt.NoModifier,
    )
    tree.dropEvent(ev)
    pump(500)


def t_19659():
    # sync placement also applies when dropping into a Group inside a Part (GH-19659)
    p = App.ParamGet("User parameter:BaseApp/Preferences/TreeView")
    old = p.GetBool("SyncPlacement", False)
    p.SetBool("SyncPlacement", True)
    doc = App.newDocument("T19659")
    part = doc.addObject("App::Part", "Part")
    part.Placement = App.Placement(App.Vector(100, 0, 0), App.Rotation())
    grp = doc.addObject("App::DocumentObjectGroup", "Group")
    part.addObject(grp)
    import Part

    box = doc.addObject("Part::Feature", "Box")
    box.Shape = Part.makeBox(1, 1, 1)
    box.Placement = App.Placement(App.Vector(10, 0, 0), App.Rotation())
    doc.recompute()
    pump(800)
    tree_drop("Box", "Group")
    world = box.getGlobalPlacement().Base
    local = box.Placement.Base
    dropped = box in grp.Group
    p.SetBool("SyncPlacement", old)
    App.closeDocument(doc.Name)
    log(
        "GH-19659 dropped into group:",
        dropped,
        "world:",
        world,
        "local:",
        local,
        "PASS" if dropped and world.isEqual(App.Vector(10, 0, 0), 1e-6) else "FAIL",
    )


def t_23824():
    # dragging a Body between a Part's children and its Origin leaves its Placement alone (GH-23824)
    p = App.ParamGet("User parameter:BaseApp/Preferences/TreeView")
    old = p.GetBool("SyncPlacement", False)
    res = {}
    for sync in (True, False):
        p.SetBool("SyncPlacement", sync)
        doc = App.newDocument("T23824")
        part = doc.addObject("App::Part", "Part")
        part.Placement = App.Placement(App.Vector(100, 0, 0), App.Rotation())
        body = doc.addObject("PartDesign::Body", "Body")
        part.addObject(body)
        body.Placement = App.Placement(App.Vector(0, 50, 0), App.Rotation())
        doc.recompute()
        pump(800)
        before = App.Placement(body.Placement)
        tree_drop("Body", "Origin", 0)
        res[sync] = (before.Base, App.Vector(body.Placement.Base), body in part.Group)
        App.closeDocument(doc.Name)
    p.SetBool("SyncPlacement", old)
    ok = all(b.isEqual(a, 1e-6) and inside for b, a, inside in res.values())
    log("GH-23824 sync->(before, after, in part):", res, "PASS" if ok else "FAIL")


def t_16824():
    # a modifier released outside the key events ends rotation instead of one more step (GH-16824)
    from PySide6 import QtOpenGLWidgets

    doc = App.newDocument("T16824")
    doc.addObject("Part::Box", "Box")
    doc.recompute()
    view = Gui.ActiveDocument.ActiveView
    view.viewIsometric()
    view.fitAll()
    old = view.getNavigationType()
    view.setNavigationType("Gui::TouchpadNavigationStyle")
    Gui.getMainWindow().resize(1200, 800)
    pump(1500)
    gl = max(
        (
            w
            for w in Gui.getMainWindow().findChildren(QtOpenGLWidgets.QOpenGLWidget)
            if w.isVisible()
        ),
        key=lambda w: w.width() * w.height(),
    )
    c = gl.rect().center()
    alt = QtCore.Qt.AltModifier
    none = QtCore.Qt.NoModifier

    def key(t, mod):
        QtWidgets.QApplication.sendEvent(gl, QtGui.QKeyEvent(t, QtCore.Qt.Key_Alt, mod))
        pump(100)

    def move(dx, mod):
        p = QtCore.QPointF(c.x() + dx, c.y())
        ev = QtGui.QMouseEvent(
            QtCore.QEvent.MouseMove,
            p,
            gl.mapToGlobal(p),
            QtCore.Qt.NoButton,
            QtCore.Qt.NoButton,
            mod,
        )
        QtWidgets.QApplication.sendEvent(gl, ev)
        pump(150)
        return view.getCameraOrientation().Q

    q0 = move(0, none)
    key(QtCore.QEvent.KeyPress, alt)
    move(10, alt)
    q1 = move(60, alt)
    q2 = move(120, none)
    key(QtCore.QEvent.KeyRelease, none)
    view.setNavigationType(old)
    App.closeDocument(doc.Name)
    rotated = q1 != q0
    log(
        "GH-16824 orientation while Alt held:",
        q1,
        "after release:",
        q2,
        "rotated:",
        rotated,
        "PASS" if rotated and q1 == q2 else "FAIL",
    )


def t_34623():
    # the VarSet fields of the expression dialog are as tall as ordinary input fields (GH-34623)
    doc = App.newDocument("T34623")
    doc.addObject("Part::Box", "Box")
    doc.addObject("App::VarSet", "VarSet")
    doc.recompute()
    editor = property_editor()
    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(doc.Name, "Box")
    pump(1500)
    editor.expand(find_row(editor.model(), ["Box"]))
    idx = find_row(editor.model(), ["Box", "Length"])
    editor.setCurrentIndex(idx.siblingAtColumn(1))
    editor.edit(idx.siblingAtColumn(1))
    pump(300)
    lines = [w for w in editor.viewport().findChildren(QtWidgets.QLineEdit) if w.isVisible()]
    QtWidgets.QApplication.sendEvent(
        lines[-1].parentWidget(),
        QtGui.QKeyEvent(QtCore.QEvent.KeyPress, QtCore.Qt.Key_Equal, QtCore.Qt.NoModifier, "="),
    )
    pump(800)
    dlg = next(
        (
            w
            for w in QtWidgets.QApplication.topLevelWidgets()
            if w.objectName() == "DlgExpressionInput" and w.isVisible()
        ),
        None,
    )
    cb = dlg.findChild(QtWidgets.QCheckBox, "checkBoxVarSets")
    cb.setChecked(True)
    pump(500)
    name = dlg.findChild(QtWidgets.QLineEdit, "lineEditPropNew")
    combo = dlg.findChild(QtWidgets.QComboBox, "comboBoxGroup")
    ref = QtWidgets.QLineEdit(dlg).sizeHint().height()
    fm = QtGui.QFontMetrics(name.font())
    res = (
        name.height(),
        combo.height(),
        dlg.findChild(QtWidgets.QComboBox, "comboBoxVarSet").height(),
        ref,
        fm.height(),
    )
    dlg._expected = True
    dlg.reject()
    App.closeDocument(doc.Name)
    log(
        "GH-34623 heights name/group/varset/ref/font:",
        res,
        "PASS" if min(res[:3]) >= ref else "FAIL",
    )


def t_15973():
    # a task dialog in a floating Tasks window activates that window so its input takes typing (GH-15973)
    Gui.activateWorkbench("PartDesignWorkbench")
    doc = App.newDocument("T15973")
    body = doc.addObject("PartDesign::Body", "Body")
    box = doc.addObject("PartDesign::AdditiveBox", "Box")
    body.addObject(box)
    doc.recompute()
    mw = Gui.getMainWindow()
    mw.resize(1200, 800)
    pump(500)
    combo = mw.findChild(QtWidgets.QDockWidget, "Tasks")
    combo.setFloating(True)
    combo.move(50, 50)
    pump(800)
    mw.activateWindow()
    pump(400)
    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(doc.Name, "Body", "Box.Edge1")
    Gui.runCommand("PartDesign_Fillet")
    pump(1500)
    active = QtWidgets.QApplication.activeWindow()
    fw = QtWidgets.QApplication.focusWidget()
    in_dock = combo.isAncestorOf(fw) if fw else False
    res = (active is combo, in_dock, type(fw).__name__)
    Gui.Control.closeDialog()
    pump(500)
    combo.setFloating(False)
    App.closeDocument(doc.Name)
    log(
        "GH-15973 floating window active / focus inside:",
        res,
        "PASS" if res[0] and res[1] else "FAIL",
    )


def t_34722():
    # a task panel keeps the keyboard focus when its handler reopens a hidden document (GH-34722)
    import pathlib

    ff = os.path.join(tempfile.mkdtemp(), "tmp_del_onopen.FCStd")
    main = App.newDocument("T34722")
    state = {"doc": App.newDocument("testme", hidden=True, temp=True)}
    state["doc"].saveAs(ff)
    App.setActiveDocument(main.Name)

    def foo():
        active = App.ActiveDocument.Name
        App.closeDocument(state["doc"].Name)
        state["doc"] = App.openDocument(ff, hidden=True, temporary=True)
        App.setActiveDocument(active)

    class TwoFieldPanel:
        def __init__(self):
            self.form = QtWidgets.QWidget()
            layout = QtWidgets.QFormLayout(self.form)
            self.first = QtWidgets.QLineEdit()
            self.second = QtWidgets.QLineEdit()
            self.first.editingFinished.connect(foo)
            self.second.editingFinished.connect(foo)
            layout.addRow("First:", self.first)
            layout.addRow("Second:", self.second)

        def accept(self):
            Gui.Control.closeDialog()
            return True

        def reject(self):
            Gui.Control.closeDialog()
            return True

    panel = TwoFieldPanel()
    Gui.Control.showDialog(panel)
    pump(800)
    panel.first.setFocus()
    pump(300)
    QtWidgets.QApplication.sendEvent(
        panel.first,
        QtGui.QKeyEvent(QtCore.QEvent.KeyPress, QtCore.Qt.Key_A, QtCore.Qt.NoModifier, "a"),
    )
    QtWidgets.QApplication.sendEvent(
        panel.first,
        QtGui.QKeyEvent(QtCore.QEvent.KeyPress, QtCore.Qt.Key_Tab, QtCore.Qt.NoModifier),
    )
    pump(800)
    fw = QtWidgets.QApplication.focusWidget()
    res = (fw is panel.second, type(fw).__name__)
    Gui.Control.closeDialog()
    pump(300)
    if state["doc"].Name in App.listDocuments():
        App.closeDocument(state["doc"].Name)
    App.closeDocument(main.Name)
    log("GH-34722 focus after tab (on second field, widget):", res, "PASS" if res[0] else "FAIL")


def _link_doc():
    doc = App.newDocument("TLink")
    part = doc.addObject("App::Part", "Part")
    lcs = doc.addObject("PartDesign::CoordinateSystem", "LCS")
    part.addObject(lcs)
    link = doc.addObject("App::Link", "Part_Linked")
    link.LinkedObject = part
    doc.recompute()
    return doc, part, lcs, link


def t_21823():
    # toggling visibility of an LCS selected inside a linked Part hides that LCS, not the link (GH-21823)
    doc, part, lcs, link = _link_doc()
    pump(500)
    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(doc.Name, "Part_Linked", "LCS.")
    Gui.runCommand("Std_ToggleVisibility")
    pump(300)
    res = (link.ViewObject.Visibility, lcs.ViewObject.Visibility)
    Gui.Selection.clearSelection()
    App.closeDocument(doc.Name)
    log(
        "GH-21823 (link visible, lcs visible) after toggling the LCS:",
        res,
        "PASS" if res == (True, False) else "FAIL",
    )


def t_16166():
    # an element of a link array that does not show its elements toggles the whole link (GH-16166)
    doc = App.newDocument("T16166")
    box = doc.addObject("Part::Box", "Box")
    link = doc.addObject("App::Link", "Array")
    link.LinkedObject = box
    link.ShowElement = False
    link.ElementCount = 3
    doc.recompute()
    pump(500)
    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(doc.Name, "Array", "0.")
    Gui.runCommand("Std_ToggleVisibility")
    pump(300)
    res = (link.ViewObject.Visibility, list(link.VisibilityList))
    Gui.Selection.clearSelection()
    App.closeDocument(doc.Name)
    log(
        "GH-16166 (link visible, VisibilityList) after toggling element 0:",
        res,
        "PASS" if res[0] is False and all(res[1]) else "FAIL",
    )


def t_qss_wave5():
    # resolved FreeCAD.qss: button hover (GH-20838), combo popup hover (GH-23202), luminance strip (GH-32695)
    import re

    p = App.ParamGet("User parameter:BaseApp/Preferences/MainWindow")
    old = (p.GetString("Theme"), p.GetString("StyleSheet"))
    out = {}
    for theme in ("FreeCAD Dark", "FreeCAD Light"):
        p.SetString("Theme", theme)
        p.SetString("StyleSheet", "FreeCAD.qss")
        pump(1500)
        ss = QtWidgets.QApplication.instance().styleSheet()

        def rule(sel):
            m = re.search(r"(?m)^" + re.escape(sel) + r"\s*\{([^}]*)\}", ss)
            return re.sub(r"\s+", " ", m.group(1)).strip() if m else None

        out[theme] = (
            rule("QPushButton:hover"),
            rule("QComboBox QAbstractItemView:selected"),
            rule("QColorDialog QColorLuminancePicker"),
            rule("QColorDialog"),
        )
    p.SetString("Theme", old[0])
    p.SetString("StyleSheet", old[1])
    dk, lt = out["FreeCAD Dark"], out["FreeCAD Light"]
    ok = (
        dk[0] != "background-color: #646464;"
        and dk[1] != dk[0]
        and dk[2] is not None
        and lt[2] is not None
        and dk[2].startswith(dk[3].split(";")[0])
    )
    log("GH-20838/23202/32695 resolved rules:", out, "PASS" if ok else "FAIL")


def t_17587():
    # the colour bar legend ignores the scene depth so it stays on top (GH-17587)
    from pivy import coin

    bar = coin.SoType.fromName("SoFCColorBar").createInstance()
    first = bar.getChild(0)
    ok = first.getTypeId().getName().getString() == "DepthBuffer"
    res = None
    if ok:
        res = (first.getField("test").getValue(), first.getField("write").getValue())
        ok = res == (False, False)
    log(
        "GH-17587 first child of the colour bar:",
        first.getTypeId().getName().getString(),
        res,
        "PASS" if ok else "FAIL",
    )


def t_29496():
    # the group prefix is only hidden when that leaves the row names unique (GH-29496)
    doc = App.newDocument("T29496")
    both = doc.addObject("App::VarSet", "Both")
    both.addProperty("App::PropertyLength", "Cam_Length", "Cam")
    both.addProperty("App::PropertyLength", "Length", "Cam")
    only = doc.addObject("App::VarSet", "Only")
    only.addProperty("App::PropertyLength", "Cam_Length", "Cam")
    doc.recompute()
    editor = property_editor()
    names = {}
    for obj in (both, only):
        Gui.Selection.clearSelection()
        Gui.Selection.addSelection(doc.Name, obj.Name)
        pump(1500)
        grp = find_row(editor.model(), ["Cam"])
        names[obj.Name] = [
            editor.model().data(editor.model().index(r, 0, grp))
            for r in range(editor.model().rowCount(grp))
        ]
    App.closeDocument(doc.Name)
    ok = sorted(names["Both"]) == ["Cam_Length", "Length"] and names["Only"] == ["Length"]
    log("GH-29496 rows of group Cam:", names, "PASS" if ok else "FAIL")


def t_16861():
    # the expression dialog says which unit a bare number gets (GH-16861)
    doc = App.newDocument("T16861")
    doc.addObject("Part::Box", "Box")
    doc.recompute()
    editor = property_editor()
    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(doc.Name, "Box")
    pump(1500)
    editor.expand(find_row(editor.model(), ["Box"]))
    idx = find_row(editor.model(), ["Box", "Length"])
    editor.setCurrentIndex(idx.siblingAtColumn(1))
    editor.edit(idx.siblingAtColumn(1))
    pump(300)
    lines = [w for w in editor.viewport().findChildren(QtWidgets.QLineEdit) if w.isVisible()]
    QtWidgets.QApplication.sendEvent(
        lines[-1].parentWidget(),
        QtGui.QKeyEvent(QtCore.QEvent.KeyPress, QtCore.Qt.Key_Equal, QtCore.Qt.NoModifier, "="),
    )
    pump(800)
    dlg = next(
        (
            w
            for w in QtWidgets.QApplication.topLevelWidgets()
            if w.objectName() == "DlgExpressionInput" and w.isVisible()
        ),
        None,
    )
    texts = {}
    for expr in ("2", "2 in"):
        dlg.findChild(QtWidgets.QWidget, "expression").setPlainText(expr)
        pump(600)
        texts[expr] = dlg.findChild(QtWidgets.QLabel, "msg").text()
    dlg._expected = True
    dlg.reject()
    App.closeDocument(doc.Name)
    ok = "no unit given" in texts["2"] and "no unit given" not in texts["2 in"]
    log("GH-16861 result lines:", texts, "PASS" if ok else "FAIL")


def t_26352():
    # ticking a folded Origin in the object selection dialog ticks its datum rows (GH-26352)
    Gui.activateWorkbench("PartDesignWorkbench")
    doc = App.newDocument("T26352")
    body = doc.addObject("PartDesign::Body", "Body")
    box = doc.addObject("PartDesign::AdditiveBox", "Box")
    body.addObject(box)
    doc.recompute()
    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(doc.Name, "Body")
    res = {}

    def step():
        dlg = QtWidgets.QApplication.activeModalWidget()
        if dlg is None or dlg.windowTitle() != "Object Selection":
            QtCore.QTimer.singleShot(300, step)
            return
        dlg._expected = True
        try:
            tree = dlg.findChild(QtWidgets.QTreeWidget, "treeWidget")
            dlg.findChild(QtWidgets.QCheckBox, "checkBoxAutoDeps").setChecked(False)
            pump(200)
            tree.collapseAll()
            it = QtWidgets.QTreeWidgetItemIterator(tree)
            items = []
            while it.value():
                items.append(it.value())
                it += 1
            for i in items:
                i.setCheckState(0, QtCore.Qt.Unchecked)
            pump(200)
            origin = next(i for i in items if i.text(0) == "Origin")

            def rows():
                tree.expandAll()
                pump(300)
                it = QtWidgets.QTreeWidgetItemIterator(tree)
                out = []
                while it.value():
                    out.append(it.value())
                    it += 1
                return [i for i in out if i.parent() is origin]

            origin.setCheckState(0, QtCore.Qt.Checked)
            pump(300)
            kids = rows()
            res["children"] = sorted(i.text(0) for i in kids)
            res["ticked"] = sorted(i.text(0) for i in kids if i.checkState(0) == QtCore.Qt.Checked)
            origin.setCheckState(0, QtCore.Qt.Unchecked)
            pump(300)
            res["after untick"] = sorted(
                i.text(0) for i in rows() if i.checkState(0) == QtCore.Qt.Checked
            )
        finally:
            dlg.reject()

    QtCore.QTimer.singleShot(500, step)
    Gui.runCommand("Std_DuplicateSelection")
    pump(500)
    App.closeDocument(doc.Name)
    ok = res.get("children") and res["ticked"] == res["children"] and res["after untick"] == []
    log("GH-26352 origin rows ticked / all rows / after untick:", res, "PASS" if ok else "FAIL")


def t_34102():
    # with resizable columns the last visible tree column stretches to the panel border (GH-34102)
    p = App.ParamGet("User parameter:BaseApp/Preferences/TreeView")
    old = (
        p.GetBool("ResizableColumn", False),
        p.GetBool("HideColumn", True),
        p.GetBool("HideInternalNames", True),
    )
    p.SetBool("HideColumn", False)
    p.SetBool("HideInternalNames", False)
    p.SetBool("ResizableColumn", True)
    doc = App.newDocument("T34102")
    doc.addObject("App::FeaturePython", "A_rather_long_internal_object_name")
    pump(800)
    tree = tree_widget()
    from PySide6 import QtWidgets as QW

    hdr = tree.header()
    modes = [hdr.sectionResizeMode(i).name for i in range(3)]
    tip = tree_item(tree, "A_rather_long_internal_object_name").data(2, QtCore.Qt.ToolTipRole)
    p.SetBool("ResizableColumn", old[0])
    p.SetBool("HideColumn", old[1])
    p.SetBool("HideInternalNames", old[2])
    App.closeDocument(doc.Name)
    log(
        "GH-34102 section modes:",
        modes,
        "internal-name tooltip:",
        tip,
        "PASS" if modes[2] == "Stretch" and tip else "FAIL",
    )


# the property view detaches from the selection while the window is minimised (macOS cannot
# restore it from a script), so these run first with the window shown
def t_27588():
    # a task box that was folded and unfolded is sized by its layout again (GH-27588)
    doc = App.newDocument("T27588")

    class Panel:
        def __init__(self):
            self.form = QtWidgets.QWidget()
            self.form.setWindowTitle("Fold")
            lay = QtWidgets.QVBoxLayout(self.form)
            lay.addWidget(QtWidgets.QLabel("top"))
            self.tall = QtWidgets.QLabel("tall")
            self.tall.setFixedHeight(200)
            lay.addWidget(self.tall)

        def reject(self):
            Gui.Control.closeDialog()
            return True

    panel = Panel()
    Gui.Control.showDialog(panel)
    pump(800)
    box = panel.form.parentWidget()
    while box is not None and not box.inherits("QSint::ActionGroup"):
        box = box.parentWidget()

    def heights():
        panel.tall.hide()
        pump(400)
        small = box.height()
        panel.tall.show()
        pump(400)
        return small, box.height()

    never = heights()
    for _ in range(2):
        QtCore.QMetaObject.invokeMethod(box, "showHide")
        pump(1500)
    folded = heights()
    res = (never, folded, box.minimumHeight())
    Gui.Control.closeDialog()
    App.closeDocument(doc.Name)
    ok = never[0] < never[1] and folded == never and res[2] == 0
    log(
        "GH-27588 (small, full) never folded / after fold+unfold / min height:",
        res,
        "PASS" if ok else "FAIL",
    )


def t_29246():
    # hidden tree items in the Dark theme are #aaaaaa, readable on the dark background (GH-29246)
    p = App.ParamGet("User parameter:BaseApp/Preferences/MainWindow")
    old = (p.GetString("Theme"), p.GetString("StyleSheet"))
    p.SetString("Theme", "FreeCAD Dark")
    p.SetString("StyleSheet", "FreeCAD.qss")
    pump(1500)
    doc = App.newDocument("T29246")
    box = doc.addObject("Part::Box", "Box")
    doc.recompute()
    pump(500)
    tree = tree_widget()
    shown = tree_item(tree, "Box").foreground(0).color().name()
    box.ViewObject.Visibility = False
    pump(800)
    item = tree_item(tree, "Box")
    hidden = item.foreground(0).color().name()
    back = tree.palette().color(QtGui.QPalette.Base).name()
    App.closeDocument(doc.Name)
    p.SetString("Theme", old[0])
    p.SetString("StyleSheet", old[1])
    pump(1000)
    log(
        "GH-29246 Dark: hidden item colour / tree background:",
        hidden,
        back,
        "PASS" if hidden == "#aaaaaa" else "FAIL",
    )


def t_9806():
    # Turntable: after a 90 degree roll, horizontal and vertical drags still turn about two axes (GH-9806)
    from PySide6 import QtOpenGLWidgets

    pv = App.ParamGet("User parameter:BaseApp/Preferences/View")
    old_orbit = pv.GetInt("OrbitStyle", 4)
    doc = App.newDocument("T9806")
    doc.addObject("Part::Box", "Box")
    doc.recompute()
    view = Gui.ActiveDocument.ActiveView
    old = view.getNavigationType()
    view.setNavigationType("Gui::TouchpadNavigationStyle")
    pv.SetInt("OrbitStyle", 0)
    Gui.getMainWindow().resize(1200, 800)
    view.viewFront()
    view.fitAll()
    pump(1500)
    gl = max(
        (
            w
            for w in Gui.getMainWindow().findChildren(QtOpenGLWidgets.QOpenGLWidget)
            if w.isVisible()
        ),
        key=lambda w: w.width() * w.height(),
    )
    c = gl.rect().center()
    alt = QtCore.Qt.AltModifier
    none = QtCore.Qt.NoModifier

    def move(dx, dy, mod):
        p = QtCore.QPointF(c.x() + dx, c.y() + dy)
        ev = QtGui.QMouseEvent(
            QtCore.QEvent.MouseMove,
            p,
            gl.mapToGlobal(p),
            QtCore.Qt.NoButton,
            QtCore.Qt.NoButton,
            mod,
        )
        QtWidgets.QApplication.sendEvent(gl, ev)
        pump(120)

    def drag(start, dx, dy):
        view.setCameraOrientation(start)
        pump(300)
        move(0, 0, none)
        QtWidgets.QApplication.sendEvent(
            gl, QtGui.QKeyEvent(QtCore.QEvent.KeyPress, QtCore.Qt.Key_Alt, alt)
        )
        pump(100)
        for k in (0.1, 0.4, 0.7, 1.0):
            move(dx * k, dy * k, alt)
        end = view.getCameraOrientation()
        move(dx, dy, none)
        QtWidgets.QApplication.sendEvent(
            gl, QtGui.QKeyEvent(QtCore.QEvent.KeyRelease, QtCore.Qt.Key_Alt, none)
        )
        pump(100)
        delta = end.multiply(start.inverted())
        a = delta.Axis
        return tuple(round(v, 3) for v in (a.x, a.y, a.z)), round(delta.Angle, 4)

    front = view.getCameraOrientation()
    rolled = front.multiply(App.Rotation(App.Vector(0, 0, 1), 90))
    res = {
        "front h": drag(front, 80, 0),
        "front v": drag(front, 0, 80),
        "rolled h": drag(rolled, 80, 0),
        "rolled v": drag(rolled, 0, 80),
    }
    view.setNavigationType(old)
    pv.SetInt("OrbitStyle", old_orbit)
    App.closeDocument(doc.Name)

    def par(a, b):
        return abs(sum(x * y for x, y in zip(a, b)))

    z, x = (0, 0, 1), (1, 0, 0)
    ok = (
        par(res["front h"][0], z) > 0.99
        and par(res["front v"][0], x) > 0.99
        and par(res["rolled v"][0], z) > 0.99
        and par(res["rolled h"][0], res["rolled v"][0]) < 0.1
        and all(v[1] > 0.01 for v in res.values())
    )
    log("GH-9806 world axis and angle of each drag:", res, "PASS" if ok else "FAIL")


def t_16233():
    # transparent-background Save Image: a translucent face over an opaque one stays opaque (GH-16233)
    import hashlib

    pv = App.ParamGet("User parameter:BaseApp/Preferences/View")
    old = pv.GetString("SavePicture", "")
    doc = App.newDocument("T16233")

    def box(name, x, y, length, colour, transparency=0):
        b = doc.addObject("Part::Box", name)
        b.Length = length
        b.Placement.Base = App.Vector(x, y, 0)
        b.ViewObject.ShapeColor = colour
        b.ViewObject.Transparency = transparency
        b.ViewObject.DisplayMode = "Shaded"
        return b

    box("Opaque", 0, 0, 10, (1.0, 0.0, 0.0))
    box("Glass", 5, -20, 20, (0.0, 0.0, 1.0), 50)
    box("White", 30, 0, 10, (1.0, 1.0, 1.0))
    doc.recompute()
    view = Gui.ActiveDocument.ActiveView
    view.setCameraType("Orthographic")
    view.viewFront()
    view.fitAll()
    pump(1500)
    w, h = view.getSize()
    spots = {"opaque": 2.5, "glass over opaque": 7.5, "glass": 20, "empty": 27.5, "white": 35}
    folder = tempfile.mkdtemp()
    res = {}
    for method in ("", "FramebufferObject"):
        pv.SetString("SavePicture", method)
        name = os.path.join(folder, "t" + method + ".png")
        view.saveImage(name, w, h, "Transparent")
        img = QtGui.QImage(name)
        alphas = {}
        for key, x in spots.items():
            px, py = view.getPointOnViewport(App.Vector(x, 0, 5))
            c = img.pixelColor(
                int(px * img.width() / w), img.height() - 1 - int(py * img.height() / h)
            )
            alphas[key] = c.alpha()
        name = os.path.join(folder, "w" + method + ".png")
        view.saveImage(name, w, h, "White")
        white = QtGui.QImage(name).convertToFormat(QtGui.QImage.Format_RGB32)
        alphas["opaque-background image"] = hashlib.md5(bytes(white.constBits())).hexdigest()[:8]
        res[method or "Default"] = alphas
    pv.SetString("SavePicture", old)
    App.closeDocument(doc.Name)
    ok = all(
        a["opaque"] == 255
        and a["glass over opaque"] == 255
        and 180 <= a["glass"] <= 200  # front and back face, 50% each: 1 - 0.5 * 0.5
        and a["empty"] == 0
        and a["white"] == 255
        for a in res.values()
    )
    log("GH-16233 alpha at each spot per save method:", res, "PASS" if ok else "FAIL")


def t_16983():
    # Placement Angle/Axis rows are read-only and marked while Yaw/Pitch/Roll expressions exist (GH-16983)
    doc = App.newDocument("T16983")
    box = doc.addObject("Part::Box", "Box")
    doc.recompute()
    pump(500)
    editor = property_editor()
    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(doc.Name, "Box")
    pump(1500)
    model = editor.model()

    def state():
        doc.recompute()
        pump(600)
        out = []
        for name in ("Angle", "Axis"):
            idx = find_row(model, ["Base", "Placement", name]).siblingAtColumn(1)
            out.append(
                (
                    bool(model.flags(idx) & QtCore.Qt.ItemIsEditable),
                    model.data(idx, QtCore.Qt.ForegroundRole) is not None,
                    model.data(idx, QtCore.Qt.ToolTipRole),
                )
            )
        return out

    res = {"plain": state()}
    for name, value in (("Yaw", "10"), ("Pitch", "20"), ("Roll", "30")):
        box.setExpression("Placement.Rotation." + name, value)
    res["euler"] = state()
    edited = edit_row(editor, ["Base", "Placement", "Angle"], "77")
    doc.recompute()
    res["typed into Angle"] = (edited, round(box.Placement.Rotation.getYawPitchRoll()[0], 3))
    for name in ("Yaw", "Pitch", "Roll"):
        box.setExpression("Placement.Rotation." + name, None)
    res["cleared"] = state()
    box.setExpression("Placement.Rotation.Angle", "45")
    res["angle expression"] = state()
    App.closeDocument(doc.Name)
    tip = res["euler"][0][2] or ""
    ok = (
        res["plain"] == [(True, False, None), (True, False, None)]
        and res["euler"][0][:2] == (False, True)
        and res["euler"][1][:2] == (False, True)
        and "Yaw = 10" in tip
        and "Roll = 30" in tip
        and res["typed into Angle"] == (False, 10.0)
        and res["cleared"] == res["plain"]
        and res["angle expression"][0][0] is True
        and res["angle expression"][0][2] is None
    )
    log("GH-16983 (editable, marked, tooltip) of Angle and Axis:", res, "PASS" if ok else "FAIL")


def t_32444():
    # Std_TreeDrag (T, D) then a click on a tree row drops the selection there (GH-32444, GH-33332)
    doc = App.newDocument("T32444")
    group = doc.addObject("App::DocumentObjectGroup", "Group")
    box = doc.addObject("Part::Box", "Box")
    cone = doc.addObject("Part::Cone", "Cone")
    doc.recompute()
    pump(800)
    tree = tree_widget()
    tree.expandAll()
    pump(300)

    def click(label, button=QtCore.Qt.LeftButton):
        pos = QtCore.QPointF(tree.visualItemRect(tree_item(tree, label)).center())
        for t in (QtCore.QEvent.MouseButtonPress, QtCore.QEvent.MouseButtonRelease):
            ev = QtGui.QMouseEvent(
                t, pos, tree.viewport().mapToGlobal(pos), button, button, QtCore.Qt.NoModifier
            )
            QtWidgets.QApplication.sendEvent(tree.viewport(), ev)
        pump(500)

    def start(obj):
        Gui.Selection.clearSelection()
        Gui.Selection.addSelection(doc.Name, obj.Name)
        pump(500)
        Gui.runCommand("Std_TreeDrag")
        pump(500)

    start(box)
    cursor = tree.viewport().cursor().shape() == QtCore.Qt.DragMoveCursor
    undo_before = doc.UndoCount
    click("Group")
    res = {
        "drag cursor": cursor,
        "box in group": [o.Name for o in group.Group],
        "undo steps": doc.UndoCount - undo_before,
        "cursor reset": tree.viewport().cursor().shape() != QtCore.Qt.DragMoveCursor,
    }
    start(cone)
    QtWidgets.QApplication.sendEvent(
        tree, QtGui.QKeyEvent(QtCore.QEvent.KeyPress, QtCore.Qt.Key_Escape, QtCore.Qt.NoModifier)
    )
    pump(300)
    click("Group")
    res["after Esc + click"] = [o.Name for o in group.Group]
    start(cone)
    click("Group", QtCore.Qt.RightButton)
    w = QtWidgets.QApplication.activePopupWidget()
    if w:
        w.close()
    pump(300)
    click("Group")
    res["after right click + click"] = [o.Name for o in group.Group]
    App.closeDocument(doc.Name)
    ok = (
        res["drag cursor"]
        and res["box in group"] == ["Box"]
        and res["undo steps"] == 1
        and res["cursor reset"]
        and res["after Esc + click"] == ["Box"]
        and res["after right click + click"] == ["Box"]
    )
    log("GH-32444/GH-33332 click-to-drop:", res, "PASS" if ok else "FAIL")


def _hover_view():
    # (3D view, its GL widget, hover(x, y) in widget pixels returning the preselected sub-name)
    from PySide6 import QtOpenGLWidgets

    mw = Gui.getMainWindow()
    view = Gui.ActiveDocument.ActiveView
    gl = max(
        (w for w in mw.findChildren(QtOpenGLWidgets.QOpenGLWidget) if w.isVisible()),
        key=lambda w: w.width() * w.height(),
    )

    def hover(x, y):
        p = QtCore.QPointF(x, y)
        ev = QtGui.QMouseEvent(
            QtCore.QEvent.MouseMove,
            p,
            gl.mapToGlobal(p),
            QtCore.Qt.NoButton,
            QtCore.Qt.NoButton,
            QtCore.Qt.NoModifier,
        )
        QtWidgets.QApplication.sendEvent(gl, ev)
        pump(120)
        names = Gui.Selection.getPreselection().SubElementNames
        return names[0] if names else ""

    return view, gl, hover


def t_26078():
    # the origin plane nearest to the camera is preselected, not the first one drawn (GH-26078)
    Gui.activateWorkbench("PartDesignWorkbench")
    doc = App.newDocument("G26078")
    body = doc.addObject("PartDesign::Body", "Body")
    doc.recompute()
    origin = body.Origin
    origin.ViewObject.Visibility = True
    for f in origin.OriginFeatures:
        f.ViewObject.Visibility = f.isDerivedFrom("App::Plane")
    view, gl, hover = _hover_view()
    view.setCameraType("Orthographic")
    view.viewIsometric()
    view.fitAll()
    # the planes take their size from the last rendering
    for _ in range(3):
        pump(500)
        view.redraw()
    boxes = {
        f.Role[:2]: f.ViewObject.getBoundingBox()
        for f in origin.OriginFeatures
        if f.isDerivedFrom("App::Plane")
    }
    H = gl.height()
    r = view.getSize()[0] / gl.width()
    d = view.getViewDirection()
    axis = {"XY": 2, "XZ": 1, "YZ": 0}

    def planes_under(x, y):
        # planes crossed by the view ray at this pixel, nearest first; None near a plane border
        base = view.getPoint(int(x * r), int((H - y) * r))
        hits = []
        for name, k in axis.items():
            q = base + d * (-base[k] / d[k])
            bb = boxes[name]
            m = 0.08 * bb.DiagonalLength
            spans = ((q.x, bb.XMin, bb.XMax), (q.y, bb.YMin, bb.YMax), (q.z, bb.ZMin, bb.ZMax))
            inner = all(lo + m <= v <= hi - m for i, (v, lo, hi) in enumerate(spans) if i != k)
            outer = all(lo - m <= v <= hi + m for i, (v, lo, hi) in enumerate(spans) if i != k)
            if inner != outer:
                return None
            if inner:
                hits.append((-base[k] / d[k], name))
        return [n for _, n in sorted(hits)]

    corners = [
        view.getPointOnViewport(App.Vector(x, y, z))
        for x in (boxes["XY"].XMin, boxes["XY"].XMax)
        for y in (boxes["XY"].YMin, boxes["XY"].YMax)
        for z in (boxes["XZ"].ZMin, boxes["XZ"].ZMax)
    ]
    x0, x1 = min(c[0] for c in corners) / r, max(c[0] for c in corners) / r
    y0, y1 = H - max(c[1] for c in corners) / r, H - min(c[1] for c in corners) / r
    N = 15
    stacked = wrong = single = single_wrong = missed = 0
    seen = set()
    for j in range(N):
        for i in range(N):
            x, y = x0 + (x1 - x0) * (i + 0.5) / N, y0 + (y1 - y0) * (j + 0.5) / N
            under = planes_under(x, y)
            if not under:
                continue
            # an empty answer can be a mouse move that came before the view was ready: ask again
            sub = hover(x, y) or hover(x + 0.5, y)
            if not sub:
                missed += 1  # nothing preselected at all: not a question of order
                continue
            got = sub.split(".")[-2][:2] if sub.count(".") >= 2 else sub
            if len(under) > 1:
                stacked += 1
                seen.add(">".join(under))
                wrong += got != under[0]
            else:
                single += 1
                single_wrong += got != under[0]
                if got != under[0]:
                    log("GH-26078 pixel", (round(x), round(y)), "over", under[0], "preselects", sub)
    ok = stacked >= 5 and wrong == 0 and single >= 10 and single_wrong == 0 and missed <= 2
    log(
        "GH-26078 pixels over two planes:",
        stacked,
        sorted(seen),
        "not the front plane:",
        wrong,
        "| over one plane:",
        single,
        "wrong:",
        single_wrong,
        "| no preselection:",
        missed,
        "PASS" if ok else "FAIL",
    )
    App.closeDocument(doc.Name)


def t_21711():
    # a vertex in a face is picked all around it, also at an inner corner; never through a face
    # (GH-21711)
    V = App.Vector
    doc = App.newDocument("G21711")
    wall = doc.addObject("Part::Box", "Wall")
    wall.Length, wall.Width, wall.Height = 4000, 200, 3000
    hole = doc.addObject("Part::Box", "Opening")
    hole.Length, hole.Width, hole.Height = 1000, 400, 1200
    hole.Placement.Base = V(1500, -100, 900)
    cut = doc.addObject("Part::Cut", "Cut")
    cut.Base, cut.Tool = wall, hole
    doc.recompute()
    cut.ViewObject.DisplayMode = "Flat Lines"
    view, gl, hover = _hover_view()
    view.setCameraType("Orthographic")
    view.viewIsometric()
    view.fitAll()
    pump(1200)
    H = gl.height()
    r = view.getSize()[0] / gl.width()

    def vertex_name(p):
        for i, v in enumerate(cut.Shape.Vertexes):
            if v.Point.distanceToPoint(p) < 1e-6:
                return "Vertex%d" % (i + 1)

    def count(p):
        # device pixels of the 7x7 grid around the projected point that preselect this vertex
        name = vertex_name(p)
        px, py = view.getPointOnViewport(p)
        cx, cy = px / r, H - py / r
        return sum(
            hover(cx + dx / r, cy + dy / r) == name for dx in range(-3, 4) for dy in range(-3, 4)
        )

    inner = [count(V(1500, 0, 2100)), count(V(2500, 0, 900))]
    outer = [count(V(0, 0, 3000)), count(V(4000, 0, 0))]
    # the back bottom corner lies behind the front face in this view
    hidden = count(V(0, 200, 0))
    ok = min(inner) >= 40 and min(outer) >= 40 and hidden == 0
    log(
        "GH-21711 pixels of 49 that pick the vertex: inner corners",
        inner,
        "outer corners",
        outer,
        "hidden behind the face",
        hidden,
        "PASS" if ok else "FAIL",
    )
    App.closeDocument(doc.Name)


def _matrix_31047(while_typing):
    # acceptance matrix of the DECISIONS row for the numeric property editors (GH-31047)
    grp = App.ParamGet("User parameter:BaseApp/Preferences/PropertyView")
    doc = App.newDocument("T31047")
    kinds = {
        "Int": "App::PropertyInteger",
        "Icn": "App::PropertyIntegerConstraint",
        "Flt": "App::PropertyFloat",
        "Fcn": "App::PropertyFloatConstraint",
        "Len": "App::PropertyLength",
    }
    sets = []
    for i in range(2):
        vs = doc.addObject("App::VarSet", "VS%d" % i)
        for name, typ in kinds.items():
            vs.addProperty(typ, name, "Base")
        vs.addProperty("App::PropertyFloat", "Exp", "Base")
        vs.Icn = (1, 0, 1000, 1)
        vs.Fcn = (1.0, 0.0, 1000.0, 1.0)
        sets.append(vs)
    sets[0].setExpression("Exp", "1 + 2")
    doc.recompute()
    pump(300)
    editor = property_editor()

    class Obs:
        def __init__(self):
            self.n = {}

        def slotChangedObject(self, obj, prop):
            self.n[(obj.Name, prop)] = self.n.get((obj.Name, prop), 0) + 1

    obs = Obs()
    App.addDocumentObserver(obs)

    def select(objs):
        Gui.Selection.clearSelection()
        for o in objs:
            Gui.Selection.addSelection(doc.Name, o.Name)
        pump(700)

    def begin(name, text):
        idx = find_row(editor.model(), ["Base", name])
        editor.expand(idx.parent())
        editor.scrollTo(idx)
        editor.setCurrentIndex(idx.siblingAtColumn(1))
        editor.edit(idx.siblingAtColumn(1))
        pump(150)
        lines = [w for w in editor.viewport().findChildren(QtWidgets.QLineEdit) if w.isVisible()]
        line = lines[-1]
        obs.n.clear()
        line.selectAll()
        for ch in text:
            QtWidgets.QApplication.sendEvent(
                line, QtGui.QKeyEvent(QtCore.QEvent.KeyPress, 0, QtCore.Qt.NoModifier, ch)
            )
        pump(100)
        return line

    def key(w, k):
        import shiboken6

        for t in (QtCore.QEvent.KeyPress, QtCore.QEvent.KeyRelease):
            if shiboken6.isValid(w):  # the key press can close and delete the editor
                QtWidgets.QApplication.sendEvent(w, QtGui.QKeyEvent(t, k, QtCore.Qt.NoModifier))
        pump(200)

    def val(o, name):
        v = getattr(o, name)
        return v.Value if hasattr(v, "Value") else v

    def changes(o, name):
        return obs.n.get((o.Name, name), 0)

    def matrix():
        a = sets[0]
        select([a])
        res = {}

        def row(label, name, ok):
            got = "%s=%s/%d" % (name, val(a, name), changes(a, name))
            res.setdefault(label, []).append(got if not ok else "")

        for name in kinds:
            setattr(a, name, 1)
            key(begin(name, "45"), QtCore.Qt.Key_Return)
            row("typed 45 + Enter: one change", name, val(a, name) == 45 and changes(a, name) == 1)
            key(begin(name, "46"), QtCore.Qt.Key_Tab)
            row("Tab commits", name, val(a, name) == 46)
            key(editor, QtCore.Qt.Key_Escape)
            begin(name, "47")
            Gui.getMainWindow().centralWidget().setFocus()
            pump(200)
            row("click-away commits", name, val(a, name) == 47)
            begin(name, "48")
            other = find_row(editor.model(), ["Base", "Exp"])
            pos = editor.visualRect(other).center()
            for t in (QtCore.QEvent.MouseButtonPress, QtCore.QEvent.MouseButtonRelease):
                QtWidgets.QApplication.sendEvent(
                    editor.viewport(),
                    QtGui.QMouseEvent(
                        t,
                        QtCore.QPointF(pos),
                        QtCore.QPointF(editor.viewport().mapToGlobal(pos)),
                        QtCore.Qt.LeftButton,
                        QtCore.Qt.LeftButton,
                        QtCore.Qt.NoModifier,
                    ),
                )
            pump(200)
            row("another row closes and commits", name, val(a, name) == 48)
            key(begin(name, "49"), QtCore.Qt.Key_Escape)
            row("Esc discards", name, val(a, name) == 48)
            line = begin(name, "")
            key(line.parentWidget(), QtCore.Qt.Key_Up)
            row("arrow key is live", name, val(a, name) == 49 and changes(a, name) == 1)
            p = QtCore.QPointF(line.rect().center())
            QtWidgets.QApplication.sendEvent(
                line.parentWidget(),
                QtGui.QWheelEvent(
                    p,
                    QtCore.QPointF(line.mapToGlobal(p.toPoint())),
                    QtCore.QPoint(),
                    QtCore.QPoint(0, 120),
                    QtCore.Qt.NoButton,
                    QtCore.Qt.NoModifier,
                    QtCore.Qt.NoScrollPhase,
                    False,
                ),
            )
            pump(150)
            row("wheel is live", name, val(a, name) == 50 and changes(a, name) == 2)
            key(line, QtCore.Qt.Key_Return)
        key(begin("Len", "10 mm"), QtCore.Qt.Key_Return)
        row("unit text 10 mm", "Len", val(a, "Len") == 10 and changes(a, "Len") == 1)
        key(begin("Len", "2 in"), QtCore.Qt.Key_Return)
        row("unit text 2 in", "Len", abs(val(a, "Len") - 50.8) < 1e-9)
        key(begin("Exp", "45"), QtCore.Qt.Key_Return)
        key(editor, QtCore.Qt.Key_Escape)
        bound = (val(a, "Exp"), [e for e in a.ExpressionEngine if e[0] == "Exp"])
        select(sets)
        for o in sets:
            o.Flt = 1
        key(begin("Flt", "45"), QtCore.Qt.Key_Return)
        multi = [(val(o, "Flt"), changes(o, "Flt")) for o in sets]
        return {k: [n for n in v if n] for k, v in res.items()}, bound, multi

    grp.RemBool("CommitWhileTyping")
    if while_typing:
        grp.SetBool("CommitWhileTyping", True)
    try:
        res, bound, multi = matrix()
    finally:
        grp.RemBool("CommitWhileTyping")
        App.removeDocumentObserver(obs)
        Gui.Selection.clearSelection()
        App.closeDocument(doc.Name)
    return {k: v for k, v in res.items() if v}, len(res), bound, multi


def t_31047():
    # numeric property editors apply a typed value once, not per keystroke (GH-31047)
    failing, rows, bound, multi = _matrix_31047(False)
    ok = not failing and bound[0] == 3.0 and bound[1] and multi == [(45.0, 1), (45.0, 1)]
    log(
        "GH-31047 default: rows",
        rows,
        "failing",
        failing,
        "expression row",
        bound,
        "two objects (value, changes)",
        multi,
        "PASS" if ok else "FAIL",
    )


def t_31047old():
    # CommitWhileTyping=true keeps the old per-keystroke behaviour, everything else the same
    failing, rows, bound, multi = _matrix_31047(True)
    ok = (
        sorted(failing) == ["typed 45 + Enter: one change", "unit text 10 mm"]
        and bound[0] == 3.0
        and bound[1]
        and multi == [(45.0, 2), (45.0, 2)]
    )
    log(
        "GH-31047 CommitWhileTyping=true: rows",
        rows,
        "more than one change in",
        failing,
        "expression row",
        bound,
        "two objects (value, changes)",
        multi,
        "PASS" if ok else "FAIL",
    )


def t_11665():
    # View/ColorBarPosition: the colour bar and its labels on the right (default) or left edge,
    # measured at the sizes of the DECISIONS row against the navigation cube corner (GH-11665)
    import Mesh

    grp = App.ParamGet("User parameter:BaseApp/Preferences/View")
    doc = App.newDocument("G11665")
    m = doc.addObject("Mesh::Feature", "Sphere")
    m.Mesh = Mesh.createSphere(1.0, 20)
    c = doc.addObject("Mesh::Curvature", "Curvature")
    c.Source = m
    doc.recompute()
    view = Gui.ActiveDocument.ActiveView
    view.viewFront()
    view.fitAll()
    pump(500)
    tmp = tempfile.mkdtemp()
    cube = 139  # the navigation cube takes this square in the top right corner

    def render(pos, w, h):
        grp.SetInt("ColorBarPosition", pos)
        pump(50)
        name = os.path.join(tmp, "bar.png")
        view.saveImage(name, w, h, "White")
        return QtGui.QImage(name).convertToFormat(QtGui.QImage.Format_RGB32)

    def region(a, b, x0, x1):
        # bounding box of the pixels in columns x0..x1 that differ between the two images
        import numpy

        def pixels(img):
            arr = numpy.frombuffer(img.constBits(), numpy.uint32)
            return arr.reshape(img.height(), img.bytesPerLine() // 4)[:, x0:x1]

        ys, xs = numpy.nonzero(pixels(a) != pixels(b))
        if not len(xs):
            return None
        return (int(xs.min()) + x0, int(ys.min()), int(xs.max()) + x0, int(ys.max()))

    rows = []
    bad = {"Right": [], "Left": []}
    try:
        for w, h in ((1920, 1080), (1366, 768), (800, 600), (600, 900)):
            for font in (8, 12, 20):
                grp.SetInt("CbLabelTextSize", font)
                right, left = render(0, w, h), render(1, w, h)
                lbox = region(right, left, 0, w // 2)
                rbox = region(right, left, w // 2, w)
                for side, box in (("Right", rbox), ("Left", lbox)):
                    inside = box is not None and box[0] > 0 and box[2] < w - 1
                    under_cube = box is not None and box[2] >= w - cube and box[1] < cube
                    same = lbox and rbox and abs((lbox[2] - lbox[0]) - (rbox[2] - rbox[0])) <= 2
                    if not (inside and same and not under_cube):
                        bad[side].append(
                            "%dx%d/%dpt:%s%s"
                            % (w, h, font, "" if inside and same else "clipped ", box)
                        )
                rows.append((w, h, font, rbox, lbox))
    finally:
        grp.RemInt("ColorBarPosition")
        grp.RemInt("CbLabelTextSize")
        for f in os.listdir(tmp):
            os.remove(os.path.join(tmp, f))
        os.rmdir(tmp)
        App.closeDocument(doc.Name)
    # the option works when the bar is drawn whole on the chosen side in every case
    ok = len(rows) == 12 and all(r[3] and r[4] for r in rows)
    ok = ok and not any("clipped" in b for b in bad["Left"])
    log(
        "GH-11665 cases",
        len(rows),
        "| Right: clipped or under the navigation cube:",
        bad["Right"],
        "| Left:",
        bad["Left"],
        "PASS" if ok else "FAIL",
    )


def t_18837():
    # the corner points of a large sketch can be picked in the 3D view from every side of the
    # point, not only where no line is hit first (GH-18837)
    import Part

    V = App.Vector
    doc = App.newDocument("G18837")
    sk = doc.addObject("Sketcher::SketchObject", "Sketch")
    pts = [V(0, 0, 0), V(1600, 0, 0), V(1100, 700, 0), V(400, 900, 0)]
    for a, b in zip(pts, pts[1:] + pts[:1]):
        sk.addGeometry(Part.LineSegment(a, b))
    sk.addGeometry(Part.LineSegment(pts[0], pts[2]))
    doc.recompute()
    view, gl, hover = _hover_view()
    view.setCameraType("Orthographic")
    view.viewTop()
    view.fitAll()
    pump(1000)
    H = gl.height()
    r = view.getSize()[0] / gl.width()
    counts = []
    for p in pts:
        name = next(
            "Vertex%d" % (i + 1)
            for i, v in enumerate(sk.Shape.Vertexes)
            if v.Point.distanceToPoint(p) < 1e-6
        )
        px, py = view.getPointOnViewport(p)
        cx, cy = px / r, H - py / r
        counts.append(
            sum(
                hover(cx + dx / r, cy + dy / r) == name
                for dx in range(-3, 4)
                for dy in range(-3, 4)
            )
        )
    ok = min(counts) >= 40
    log("GH-18837 pixels of 49 that pick each sketch corner:", counts, "PASS" if ok else "FAIL")
    App.closeDocument(doc.Name)


def t_27715():
    # a VRML export keeps the transparency given to single faces (GH-27715)
    import re

    doc = App.newDocument("G27715")
    box = doc.addObject("Part::Box", "Box")
    doc.recompute()
    pump(300)
    mats = []
    for i in range(6):
        m = App.Material()
        m.DiffuseColor = (0.2 + 0.1 * i, 0.3, 0.8)
        m.Transparency = 0.6 if i == 2 else 0.0
        mats.append(m)
    tmp = tempfile.mkdtemp()

    def face_shapes(ext):
        # (transparency, triangles) of every face shape in the exported file
        name = os.path.join(tmp, "box." + ext)
        Gui.export([box], name)
        text = open(name).read()
        os.remove(name)
        if ext == "x3d":
            return text.count("<IndexedFaceSet")
        shapes = []
        for block in text.split("Shape {")[1:]:
            if "IndexedFaceSet" not in block:
                continue
            t = re.search(r"transparency\s+([0-9.eE+-]+)", block)
            idx = re.search(r"coordIndex\s*\[([^\]]*)\]", block)
            triangles = idx.group(1).replace(",", " ").split().count("-1") if idx else 0
            shapes.append((round(float(t.group(1)), 3) if t else 0.0, triangles))
        return sorted(shapes)

    plain = face_shapes("wrl")
    box.ViewObject.ShapeAppearance = tuple(mats)
    pump(300)
    shapes = face_shapes("wrl")
    x3d = face_shapes("x3d")
    os.rmdir(tmp)
    App.closeDocument(doc.Name)
    ok = plain == [(0.0, 12)] and shapes == [(0.0, 10), (0.6, 2)] and x3d == 2
    log(
        "GH-27715 face shapes in the VRML file (transparency, triangles): one material",
        plain,
        "one face at 0.6",
        shapes,
        "face sets in the X3D file",
        x3d,
        "PASS" if ok else "FAIL",
    )


def t_24404():
    # saving the preferences with an unchanged default camera type leaves the camera of the
    # open view alone; a changed default is still applied (GH-24404)
    grp = App.ParamGet("User parameter:BaseApp/Preferences/View")
    doc = App.newDocument("G24404")
    view = Gui.ActiveDocument.ActiveView
    stored = grp.GetBool("Orthographic", True)
    other = "Perspective" if stored else "Orthographic"
    view.setCameraType(other)
    pump(200)
    grp.SetBool("Orthographic", stored)  # what the Preferences dialog does on Apply
    pump(200)
    kept = view.getCameraType()
    grp.SetBool("Orthographic", not stored)
    pump(200)
    grp.SetBool("Orthographic", stored)
    pump(200)
    changed = view.getCameraType()
    App.closeDocument(doc.Name)
    ok = kept == other and changed != other
    log(
        "GH-24404 camera set to",
        other,
        "| after saving the unchanged default:",
        kept,
        "| after changing the default and back:",
        changed,
        "PASS" if ok else "FAIL",
    )


def t_26480():
    # a clipboard change no longer queries the clipboard inside the owner's copy call; the
    # paste action still follows the clipboard once events run (GH-26480)
    cb = QtWidgets.QApplication.clipboard()
    action = Gui.Command.get("Std_Paste").getAction()[0]
    cb.setText("plain text")
    pump(300)
    before = action.isEnabled()
    seen = []
    slot = lambda: seen.append(action.isEnabled())
    cb.dataChanged.connect(slot)
    mime = QtCore.QMimeData()
    mime.setData("application/x-documentobject", QtCore.QByteArray(b"x"))
    cb.setMimeData(mime)
    cb.dataChanged.disconnect(slot)
    during = seen[0] if seen else None
    pump(300)
    after = action.isEnabled()
    cb.setText("")
    ok = before is False and during is False and after is True
    log(
        "GH-26480 paste enabled before:",
        before,
        "| inside dataChanged:",
        during,
        "| after events:",
        after,
        "PASS" if ok else "FAIL",
    )


NEEDS_WINDOW = {
    "t_18837",
    "t_11665",
    "t_31047",
    "t_31047old",
    "t_26078",
    "t_21711",
    "t_32444",
    "t_16983",
    "t_16233",
    "t_9806",
    "t_27588",
    "t_22847",
    "t_22847v",
    "t_30992",
    "t_17603",
    "t_30841",
    "t_29011",
    "t_23741",
    "t_19659",
    "t_23824",
    "t_16824",
    "t_34623",
    "t_15973",
    "t_34722",
    "t_29496",
    "t_16861",
    "t_34102",
}
# these need the window on screen but not the keyboard focus (mouse moves and renderings only)
SHOWN_ONLY = {"t_26078", "t_21711", "t_11665", "t_18837"}
names = os.environ.get("TESTS", "").split()
tests = [n for n in sorted(globals()) if n.startswith("t_") and (not names or n in names)]
_app = QtWidgets.QApplication.instance()
_lost = []
_app.applicationStateChanged.connect(
    lambda st: _lost.append(st) if st != QtCore.Qt.ApplicationActive else None
)


def _activate():
    # focus checks need this process to be the active application (other windows take it away)
    mw = Gui.getMainWindow()
    for _ in range(10):
        if _app.applicationState() == QtCore.Qt.ApplicationActive and not mw.isMinimized():
            break
        mw.showNormal()
        mw.raise_()
        mw.activateWindow()
        pump(500)
    del _lost[:]


for n in sorted(tests, key=lambda n: n not in NEEDS_WINDOW):
    t = globals()[n]
    if n not in NEEDS_WINDOW:
        if not Gui.getMainWindow().isMinimized():
            Gui.getMainWindow().showMinimized()
        try:
            t()
        except Exception:
            log(t.__name__, "ERROR", traceback.format_exc().replace("\n", " | "))
        continue
    # a run during which another application took the keyboard focus does not count: repeat it
    for attempt in range(4):
        _activate()
        _held = []
        try:
            t()
        except Exception:
            log(t.__name__, "ERROR", traceback.format_exc().replace("\n", " | "))
        lines, _held = _held, None
        if not _lost or attempt == 3 or n in SHOWN_ONLY:
            if _lost and n not in SHOWN_ONLY:
                log(n, "application lost the focus in all 4 attempts")
            out.write("".join(lines))
            out.flush()
            break
        log(n, "repeated: application lost the focus during the check")
        for d in list(App.listDocuments()):
            App.closeDocument(d)
        Gui.Control.closeDialog()
        pump(300)
out.close()
os._exit(0)
