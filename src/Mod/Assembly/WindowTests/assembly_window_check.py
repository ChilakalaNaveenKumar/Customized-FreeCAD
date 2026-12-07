# SPDX-License-Identifier: LGPL-2.1-or-later
"""Window checks for Assembly task panels and the assembly view provider. Run: FCGUI_PLATFORM=offscreen fcgui.sh assembly_window_check.py"""

import os
import tempfile
import threading
import time
import traceback

import FreeCAD as App
import FreeCADGui as Gui
from PySide import QtCore, QtGui

LOG = os.environ.get(
    "ASSEMBLY_WINDOW_LOG", os.path.join(tempfile.gettempdir(), "assembly_window_check.log")
)
out = open(LOG, "w", buffering=1)
bad = []


def check(cond, msg):
    out.write(("ok   " if cond else "FAIL ") + msg + "\n")
    if not cond:
        bad.append(msg)


def _watchdog():
    # a stuck modal dialog must never keep the owner's screen: close it, then end the run
    for _ in range(120):
        time.sleep(1)
    os._exit(1)


threading.Thread(target=_watchdog, daemon=True).start()


expected_dialog = []  # button text to press on a dialog the running test expects


def close_stray_modals():
    w = QtGui.QApplication.activeModalWidget()
    if w and expected_dialog:
        for b in w.buttons():
            if expected_dialog[0] in b.text():
                expected_dialog.append(w.text())
                b.click()
                return
    if w:
        out.write("FAIL unexpected modal dialog %r\n" % w.windowTitle())
        bad.append("unexpected modal dialog")
        w.close()


_modal_timer = QtCore.QTimer()
_modal_timer.timeout.connect(close_stray_modals)


def pump(n=3):
    for _ in range(n):
        QtGui.QApplication.processEvents()


def settle(ms=300):
    """Let the 3D view redraw and the scene settle."""
    end = time.time() + ms / 1000
    while time.time() < end:
        QtGui.QApplication.processEvents()
        time.sleep(0.01)


def tree_texts(widget):
    texts = []

    def walk(item):
        texts.append(item.text(0))
        for i in range(item.childCount()):
            walk(item.child(i))

    for i in range(widget.topLevelItemCount()):
        walk(widget.topLevelItem(i))
    return texts


def test_insert_component_lists_group_holding_the_assembly():  # GH-26537, GH-20042
    import CommandInsertLink

    doc = App.newDocument("AInsert")
    group = doc.addObject("App::DocumentObjectGroup", "Plates")
    asm = doc.addObject("Assembly::AssemblyObject", "Assembly")
    plate = doc.addObject("Part::Box", "PlateBox")
    plate.Label = "PlateOne"
    group.addObject(asm)
    group.addObject(plate)
    doc.recompute()
    task = CommandInsertLink.TaskAssemblyInsertLink(asm, Gui.ActiveDocument.ActiveView)
    Gui.Control.showDialog(task)
    pump()
    texts = tree_texts(task.form.partList)
    check(
        "PlateOne" in texts,
        "the part list shows a part that sits in a group holding the assembly (got %r)" % texts,
    )
    Gui.Control.closeDialog()
    App.closeDocument(doc.Name)


def test_explode_temporarily_skipped_while_dialog_open():  # GH-34120
    import CommandCreateView

    doc = App.newDocument("AExplode")
    asm = doc.addObject("Assembly::AssemblyObject", "Assembly")
    doc.recompute()
    group = doc.addObject("App::DocumentObjectGroup", "Views")
    ev = group.newObject("App::FeaturePython", "Exploded View")
    CommandCreateView.ExplodedView(ev)
    ev.Label = "EV"
    ev.Proxy.initialPlcs = None
    calls = []
    orig = CommandCreateView.ExplodedView.explodeTemporarily
    CommandCreateView.ExplodedView.explodeTemporarily = lambda self, o: calls.append(o.Name)
    try:
        Gui.getDocument(doc.Name).setEdit(asm)
        pump()

        class Dlg:
            def getStandardButtons(self):
                return 0

        Gui.Selection.clearSelection()
        Gui.Control.showDialog(Dlg())
        Gui.Selection.addSelection(doc.Name, ev.Name)
        pump()
        check(
            not calls, "selecting an exploded view while a task dialog is open does not explode it"
        )
        Gui.Control.closeDialog()
        Gui.Selection.clearSelection()
        Gui.Selection.addSelection(doc.Name, ev.Name)
        pump()
        check(bool(calls), "selecting an exploded view without a dialog explodes it temporarily")
    finally:
        CommandCreateView.ExplodedView.explodeTemporarily = orig
        Gui.Selection.clearSelection()
        Gui.Control.closeDialog()
        Gui.getDocument(doc.Name).resetEdit()
        App.closeDocument(doc.Name)


def test_simulation_panel_without_assembly():  # PIT-P0863
    import CommandCreateSimulation

    doc = App.newDocument("ASim")
    Gui.Selection.clearSelection()
    try:
        CommandCreateSimulation.TaskAssemblyCreateSimulation()
        check(True, "the simulation panel can be created without an active assembly")
    except Exception as e:
        check(False, "simulation panel without an assembly raised %r" % (e,))
    App.closeDocument(doc.Name)


def test_assembly_import_has_freecad_name():  # PIT-P0862
    import AssemblyImport

    check(hasattr(AssemblyImport, "App"), "AssemblyImport imports FreeCAD as App")


def make_two_slider_assembly(name):
    """Grounded Box1 with sliders to Box2 and Box3; returns doc, assembly, boxes and joints."""
    import JointObject

    doc = App.newDocument(name)
    asm = doc.addObject("Assembly::AssemblyObject", "Assembly")
    jg = asm.newObject("Assembly::JointGroup", "Joints")
    b1 = asm.newObject("Part::Box", "Box1")
    b2 = asm.newObject("Part::Box", "Box2")
    b3 = asm.newObject("Part::Box", "Box3")
    doc.recompute()
    ground = jg.newObject("App::FeaturePython", "Ground")
    JointObject.GroundedJoint(ground, b1)
    joints = []
    for box, off in ((b2, 25), (b3, -25)):
        j = jg.newObject("App::FeaturePython", "Slider" + box.Name)
        JointObject.Joint(j, JointObject.JointTypes.index("Slider"))
        JointObject.ViewProviderJoint(j.ViewObject)
        j.Proxy.setJointConnectors(j, [[b1, ["Edge2", "Vertex1"]], [box, ["Edge2", "Vertex1"]]])
        j.Offset1 = App.Placement(App.Vector(off, 0, 0), App.Rotation())
        joints.append(j)
    asm.solve()
    doc.recompute()
    App.setActiveDocument(doc.Name)
    Gui.ActiveDocument = Gui.getDocument(doc.Name)
    settle(300)
    return doc, asm, (b1, b2, b3), joints


def pixel_on(view, name):
    """Widget coordinates of a point on the named object (the 3D view reports bottom-left device pixels)."""
    view.fitAll()
    settle()
    w, h = view.getSize()
    vp = view.graphicsView().viewport()
    dpr = w / vp.width()
    hits = []
    for y in range(0, h, 8):
        for x in range(0, w, 8):
            info = view.getObjectInfo((x, y))
            if info and info["Object"] == name and info.get("Component", "").startswith("Face"):
                hits.append((x, y))
    if not hits:
        seen = {
            view.getObjectInfo((x, y))["Object"]
            for x in range(0, w, 16)
            for y in range(0, h, 16)
            if view.getObjectInfo((x, y))
        }
        out.write("no pixel on %s, view shows %s\n" % (name, sorted(seen)))
        return None
    x, y = hits[len(hits) // 2]
    return int(x / dpr), int((h - y) / dpr)


def send_mouse(view, kind, x, y, button, buttons):
    vp = view.graphicsView().viewport()
    pos = QtCore.QPointF(x, y)
    ev = QtGui.QMouseEvent(
        kind, pos, vp.mapToGlobal(pos.toPoint()), button, buttons, QtCore.Qt.NoModifier
    )
    QtGui.QApplication.sendEvent(vp, ev)
    settle(60)


def drag_part(view, name, dx, dy, steps=8):
    """Press on the named part, move the mouse with the button down, release."""
    pos = pixel_on(view, name)
    if pos is None:
        return False
    x, y = pos
    left, none = QtCore.Qt.LeftButton, QtCore.Qt.NoButton
    for k in range(3):  # the drag starts from the preselected part
        send_mouse(view, QtCore.QEvent.MouseMove, x + k, y, none, none)
    pre = Gui.Selection.getPreselection()
    out.write("preselection before the press: %s %s\n" % (pre.ObjectName, pre.SubElementNames))
    send_mouse(view, QtCore.QEvent.MouseButtonPress, x, y, left, left)
    for i in range(1, steps + 1):
        send_mouse(view, QtCore.QEvent.MouseMove, x + dx * i, y + dy * i, none, left)
    send_mouse(view, QtCore.QEvent.MouseButtonRelease, x + dx * steps, y + dy * steps, left, none)
    return True


def test_joint_hidden_during_drag_is_redrawn():  # GH-34741, GH-31506
    doc, asm, (b1, b2, b3), (j2, j3) = make_two_slider_assembly("ADragRedraw")
    view = Gui.ActiveDocument.ActiveView
    view.viewIsometric()
    view.fitAll()
    pump(10)
    marks = []
    for j in (j2, j3):
        proxy = j.ViewObject.Proxy
        orig = proxy.setJCSPosition

        def logged(*a, _o=orig, _j=j, **k):
            marks.append((_j.Name, _j.Visibility))
            return _o(*a, **k)

        proxy.setJCSPosition = logged
    Gui.ActiveDocument.setEdit(asm)
    pump()
    start = b2.Placement.Base
    check(drag_part(view, "Box2", 15, 10), "found Box2 in the 3D view to drag")
    check(
        (b2.Placement.Base - start).Length > 0.1,
        "dragging Box2 with the mouse moved it (%s)" % (b2.Placement.Base,),
    )
    check(j3.Visibility, "the joint hidden during the drag is visible again after the release")
    hidden_calls = [v for n, v in marks if n == j3.Name]
    out.write("redraws of the hidden joint (visibility at each): %r\n" % (hidden_calls,))
    check(
        bool(hidden_calls) and hidden_calls[-1] is True,
        "the last redraw of the joint hidden during the drag happened once it was shown again (%r)"
        % (hidden_calls[-3:],),
    )
    Gui.ActiveDocument.resetEdit()
    App.closeDocument(doc.Name)


def test_drag_on_gear_joint_of_straight_edges():  # GH-33405
    import JointObject

    doc, asm, (b1, b2, b3), (j2, j3) = make_two_slider_assembly("AGearDrag")
    doc.removeObject(j3.Name)
    j2.JointType = "Gears"
    j2.Proxy.setJointConnectors(j2, [[b1, ["Edge2", "Vertex1"]], [b2, ["Edge2", "Vertex1"]]])
    doc.recompute()
    view = Gui.ActiveDocument.ActiveView
    view.viewIsometric()
    view.fitAll()
    pump(10)
    Gui.ActiveDocument.setEdit(asm)
    pump()
    try:
        out.write("solve result of the gear joint of two straight edges: %r\n" % (asm.solve(),))
        drag_part(view, "Box2", 12, 8)
        check(True, "dragging a part held by a gear joint of two straight edges does not crash")
    finally:
        Gui.ActiveDocument.resetEdit()
        App.closeDocument(doc.Name)


def test_dragger_accessors_outside_edit_mode():  # PIT-P0870
    doc, asm, boxes, joints = make_two_slider_assembly("ADragger")
    vp = asm.ViewObject
    check(not vp.isInEditMode(), "the assembly is not in edit mode")
    try:
        vis = vp.DraggerVisibility
        vp.DraggerVisibility = True
        plc = vp.DraggerPlacement
        vp.DraggerPlacement = App.Placement(App.Vector(1, 2, 3), App.Rotation())
        check(vis is False, "dragger visibility outside edit mode is False")
        check(plc.isIdentity(), "dragger placement outside edit mode is the identity")
    except Exception as e:
        check(False, "dragger accessors outside edit mode raised %r" % (e,))
    App.closeDocument(doc.Name)


def test_edit_cycles_and_joint_highlight():  # PIT-P0871, PIT-P0872
    doc, asm, boxes, (j2, j3) = make_two_slider_assembly("AEditCycle")
    gui = Gui.ActiveDocument
    for _ in range(3):
        gui.setEdit(asm)
        pump()
        Gui.Selection.clearSelection()
        Gui.Selection.addSelection(doc.Name, "Assembly", "Joints." + j2.Name + ".")
        pump(5)
        Gui.Selection.clearSelection()
        pump(5)
        gui.resetEdit()
        pump()
        asm.solve()
        pump()
    check(not asm.ViewObject.isInEditMode(), "the assembly left edit mode after three edit cycles")
    gui.setEdit(asm)
    pump()
    App.closeDocument(doc.Name)
    pump()
    check(True, "closing the document while the assembly is in edit mode does not crash")


def test_drag_out_of_assembly_removes_joints_in_own_document():  # PIT-P0873
    doc, asm, (b1, b2, b3), (j2, j3) = make_two_slider_assembly("ADropOut")
    joint_name = j2.Name
    group = doc.addObject("App::DocumentObjectGroup", "Grp")
    doc.recompute()
    other = App.newDocument("ADropOther")
    App.setActiveDocument(other.Name)
    pump(20)
    tree = [
        w
        for w in Gui.getMainWindow().findChildren(QtGui.QTreeWidget)
        if w.metaObject().className() == "Gui::TreeWidget"
    ][0]
    settle(500)
    tree.expandAll()
    settle(300)
    model = tree.model()

    def index_of(text, parent=QtCore.QModelIndex()):
        for r in range(model.rowCount(parent)):
            ix = model.index(r, 0, parent)
            if model.data(ix) == text:
                return ix
            found = index_of(text, ix)
            if found is not None:
                return found

    doc_index = index_of(doc.Name)
    check(doc_index is not None, "the tree shows the document (%s)" % doc.Name)
    tree.selectionModel().select(
        index_of("Box2", doc_index), QtCore.QItemSelectionModel.ClearAndSelect
    )
    pump(5)
    pos = tree.visualRect(index_of("Grp", doc_index)).center()
    mime = model.mimeData(tree.selectedIndexes())
    actions = QtCore.Qt.MoveAction | QtCore.Qt.CopyAction | QtCore.Qt.LinkAction
    for cls in (QtGui.QDragEnterEvent, QtGui.QDragMoveEvent):
        ev = cls(pos, actions, mime, QtCore.Qt.LeftButton, QtCore.Qt.NoModifier)
        QtGui.QApplication.sendEvent(tree.viewport(), ev)
    expected_dialog[:] = ["Yes"]
    drop = QtGui.QDropEvent(
        QtCore.QPointF(pos), QtCore.Qt.MoveAction, mime, QtCore.Qt.LeftButton, QtCore.Qt.NoModifier
    )
    QtGui.QApplication.sendEvent(tree.viewport(), drop)
    pump(20)
    asked = len(expected_dialog) > 1
    expected_dialog[:] = []
    check(asked, "dragging a jointed part out of the assembly asks about its joints")
    check(
        doc.getObject(joint_name) is None,
        "the joint of the dragged part is removed from the assembly's own document",
    )
    check(b2 in group.Group, "the part was dropped into the group")
    expected_dialog[:] = []
    App.closeDocument(other.Name)
    App.closeDocument(doc.Name)


def test_pressing_a_delta_label_does_not_drag_the_part_behind():  # GH-34646 GH-34297
    if QtGui.QGuiApplication.platformName() == "offscreen":
        out.write("skip the delta label press (the offscreen platform cannot pick text)\n")
        return
    import JointObject

    doc = App.newDocument("ADeltaLabel")
    asm = doc.addObject("Assembly::AssemblyObject", "Assembly")
    jg = asm.newObject("Assembly::JointGroup", "Joints")
    b1 = asm.newObject("Part::Box", "Box1")
    b2 = asm.newObject("Part::Box", "Box2")
    b2.Placement.Base = App.Vector(25, 15, 10)
    doc.recompute()
    ground = jg.newObject("App::FeaturePython", "Ground")
    JointObject.GroundedJoint(ground, b1)
    asm.solve()
    doc.recompute()
    App.setActiveDocument(doc.Name)
    Gui.ActiveDocument = Gui.getDocument(doc.Name)
    view = Gui.ActiveDocument.ActiveView
    view.viewIsometric()
    view.fitAll()
    settle(400)
    measure = doc.addObject("Measure::MeasureDistance", "Measure")
    measure.Element1 = (asm, ["Box1.Vertex7"])
    measure.Element2 = (asm, ["Box2.Vertex1"])
    doc.recompute()
    measure.ViewObject.ShowDelta = True
    view.fitAll()
    settle(400)
    Gui.ActiveDocument.setEdit(asm)
    pump()
    p1, p2 = measure.Position1, measure.Position2
    w, h = view.getSize()
    dpr = w / view.graphicsView().viewport().width()
    # the Z delta label sits between (p2.x, p2.y, p1.z) and p2, over Box2
    x, y = view.getPointOnViewport((App.Vector(p2.x, p2.y, p1.z) + p2) * 0.5)
    x, y = int(x / dpr), int(y / dpr)
    left, none = QtCore.Qt.LeftButton, QtCore.Qt.NoButton
    Gui.Selection.clearSelection()
    for k in range(3):
        send_mouse(view, QtCore.QEvent.MouseMove, x + k, y, none, none)
    start = App.Vector(b2.Placement.Base)
    out.write(
        "preselection over the delta label: %s\n" % (Gui.Selection.getPreselection().ObjectName,)
    )
    send_mouse(view, QtCore.QEvent.MouseButtonPress, x, y, left, left)
    for i in range(1, 9):
        send_mouse(view, QtCore.QEvent.MouseMove, x + 6 * i, y + 3 * i, none, left)
    send_mouse(view, QtCore.QEvent.MouseButtonRelease, x + 48, y + 24, left, none)
    check(
        (b2.Placement.Base - start).Length < 1e-6,
        "pressing and dragging a delta label does not move Box2 behind it (%s)"
        % (b2.Placement.Base,),
    )
    Gui.ActiveDocument.resetEdit()
    App.closeDocument(doc.Name)


def solver_panels():
    settle(100)
    QtCore.QCoreApplication.sendPostedEvents(
        None, QtCore.QEvent.DeferredDelete
    )  # panels use deleteLater
    return [
        w
        for w in Gui.getMainWindow().findChildren(QtGui.QWidget)
        if w.metaObject().className().endswith("TaskAssemblyMessages") and w.isVisible()
    ]


def test_solver_messages_only_for_the_active_assembly():  # GH-34492
    doc = App.newDocument("ASolverPanels")
    top = doc.addObject("Assembly::AssemblyObject", "Top")
    subs = [top.newObject("Assembly::AssemblyObject", "Sub%d" % i) for i in (1, 2)]
    doc.recompute()
    App.setActiveDocument(doc.Name)
    Gui.ActiveDocument = Gui.getDocument(doc.Name)
    Gui.activateWorkbench("AssemblyWorkbench")
    settle(300)
    baseline = len(solver_panels())
    for asm in subs + [top]:
        Gui.ActiveDocument.setEdit(asm)
        settle(200)
        for _ in range(5):  # leaving a sub-assembly returns to its parent
            Gui.ActiveDocument.resetEdit()
            settle(200)
            if Gui.ActiveDocument.getInEdit() is None:
                break
        out.write(
            "panels after leaving %s: %d (in edit: %s)\n"
            % (asm.Name, len(solver_panels()), Gui.ActiveDocument.getInEdit())
        )
    Gui.activateWorkbench("PartWorkbench")
    settle(300)
    out.write("panels in the Part workbench: %d\n" % len(solver_panels()))
    Gui.activateWorkbench("AssemblyWorkbench")
    settle(500)
    after = len(solver_panels())
    check(
        after <= baseline + 1,
        "only the assembly still in edit shows a solver messages panel (%d, was %d)"
        % (after, baseline),
    )
    Gui.ActiveDocument.setEdit(top)
    settle(300)
    editing = len(solver_panels())
    check(
        editing <= baseline + 1,
        "one solver messages panel for the assembly in edit (%d, was %d)" % (editing, baseline),
    )
    Gui.ActiveDocument.resetEdit()
    App.closeDocument(doc.Name)


def test_leaving_edit_restores_what_isolation_changed():  # GH-33478
    doc = App.newDocument("AIsolateLeave")
    asm = doc.addObject("Assembly::AssemblyObject", "Assembly")
    b1 = asm.newObject("Part::Box", "Box1")
    b2 = asm.newObject("Part::Box", "Box2")
    doc.recompute()
    App.setActiveDocument(doc.Name)
    Gui.ActiveDocument = Gui.getDocument(doc.Name)
    settle(300)
    Gui.ActiveDocument.setEdit(asm)
    pump()
    asm.ViewObject.isolateComponents([b1], 0)
    check(not b2.ViewObject.Selectable, "isolating Box1 makes Box2 unselectable")
    Gui.ActiveDocument.resetEdit()
    pump()
    check(b2.ViewObject.Selectable, "Box2 is selectable again after the assembly left edit mode")
    App.closeDocument(doc.Name)


def test_solver_message_links_do_not_change_the_joint_dialog_selection():  # GH-34738
    import JointObject

    doc = App.newDocument("ALinkClick")
    asm = doc.addObject("Assembly::AssemblyObject", "Assembly")
    jg = asm.newObject("Assembly::JointGroup", "Joints")
    b1 = asm.newObject("Part::Box", "Box1")
    b2 = asm.newObject("Part::Box", "Box2")
    b2.Placement.Base = App.Vector(30, 0, 0)
    doc.recompute()
    ground = jg.newObject("App::FeaturePython", "Ground")
    JointObject.GroundedJoint(ground, b1)
    for name in ("FixedA", "FixedB"):  # two identical joints are redundant
        j = jg.newObject("App::FeaturePython", name)
        JointObject.Joint(j, JointObject.JointTypes.index("Fixed"))
        JointObject.ViewProviderJoint(j.ViewObject)
        j.Proxy.setJointConnectors(j, [[b1, ["Face1", "Vertex1"]], [b2, ["Face1", "Vertex1"]]])
    asm.solve()
    doc.recompute()
    App.setActiveDocument(doc.Name)
    Gui.ActiveDocument = Gui.getDocument(doc.Name)
    Gui.activateWorkbench("AssemblyWorkbench")
    settle(300)
    Gui.ActiveDocument.setEdit(asm)
    settle(300)
    asm.solve()
    settle(300)
    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(doc.Name, "Assembly", "Box1.Edge1", 0, 0, 0)
    Gui.Selection.addSelection(doc.Name, "Assembly", "Box2.Edge1", 5, 0, 0)
    Gui.runCommand("Assembly_CreateJointRevolute")
    settle(500)
    task = JointObject.activeTask
    check(task is not None and len(task.refs) == 2, "the joint dialog starts with two references")
    clicked = 0
    for panel in solver_panels():
        for label in panel.findChildren(QtGui.QLabel):
            # the links are Gui::UrlLabel: they act on a mouse release, not on linkActivated
            if label.metaObject().className() == "Gui::UrlLabel" and label.isVisible():
                release = QtGui.QMouseEvent(
                    QtCore.QEvent.MouseButtonRelease,
                    QtCore.QPointF(3, 3),
                    QtCore.Qt.LeftButton,
                    QtCore.Qt.NoButton,
                    QtCore.Qt.NoModifier,
                )
                QtGui.QApplication.sendEvent(label, release)
                clicked += 1
        settle(300)
    check(clicked > 0, "the solver messages panel shows a link to click (%d)" % clicked)
    check(
        task is not None and len(task.refs) == 2,
        "clicking the solver message links keeps the joint dialog references (%s)"
        % (len(task.refs) if task else None,),
    )
    if task:
        task.reject()
    settle(200)
    Gui.ActiveDocument.resetEdit()
    App.closeDocument(doc.Name)


def test_declined_delete_keeps_the_joints():  # GH-30601
    doc, asm, (b1, b2, b3), (j2, j3) = make_two_slider_assembly("ADeleteNo")
    joints = ("Ground", j2.Name, j3.Name)
    for answer in ("No", "Yes"):
        Gui.Selection.clearSelection()
        Gui.Selection.addSelection(doc.Name, "Assembly", "Box1.Face1")
        expected_dialog[:] = [answer]
        Gui.runCommand("Std_Delete")
        settle(500)
        asked = len(expected_dialog) > 1
        expected_dialog[:] = []
        check(asked, "deleting the grounded part asks about its joints (%s)" % answer)
        kept = [n for n in joints if doc.getObject(n)]
        if answer == "No":
            check(doc.getObject("Box1") is not None, "answering No keeps the part")
            check(len(kept) == 3, "answering No keeps the part's joints (kept %s)" % kept)
        else:
            check(doc.getObject("Box1") is None, "answering Yes deletes the part")
            check(not kept, "answering Yes deletes the part's joints (kept %s)" % kept)
    App.closeDocument(doc.Name)


_modal_timer.start(200)
Gui.getMainWindow().showMinimized()
for t in [v for k, v in sorted(globals().items()) if k.startswith("test_")]:
    try:
        t()
    except Exception:
        check(False, t.__name__ + " raised " + traceback.format_exc())
out.write("FAILED %d\n" % len(bad) if bad else "ALL OK\n")
out.close()
os._exit(1 if bad else 0)
