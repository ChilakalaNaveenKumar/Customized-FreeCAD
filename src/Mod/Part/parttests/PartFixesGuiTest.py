# SPDX-License-Identifier: LGPL-2.1-or-later

import unittest

import FreeCAD
import FreeCADGui
from PySide import QtCore, QtGui


class PartFixesGuiTest(unittest.TestCase):
    """Window tests for Part GUI fixes (commands, dialogs and view providers)."""

    def setUp(self):
        self.doc = FreeCAD.newDocument("PartFixesGui")
        FreeCADGui.activateWorkbench("PartWorkbench")
        self.flush(50)

    def tearDown(self):
        FreeCADGui.Selection.clearSelection()
        if FreeCADGui.Control.activeDialog():
            FreeCADGui.Control.closeDialog()
        self.flush(50)
        FreeCAD.closeDocument(self.doc.Name)

    def flush(self, ms=0):
        QtGui.QApplication.processEvents()
        FreeCADGui.updateGui()
        if ms:
            loop = QtCore.QEventLoop()
            QtCore.QTimer.singleShot(ms, loop.quit)
            loop.exec_()

    def run_watching_modals(self, trigger, handler=None, timeout_ms=5000):
        """Run trigger(); every modal dialog it opens is recorded, then handled or rejected."""
        seen = []
        timer = QtCore.QTimer()
        timer.setInterval(20)

        def poll():
            dialog = QtGui.QApplication.activeModalWidget()
            if dialog is None or (seen and seen[-1] is dialog):
                return
            seen.append(dialog)
            if handler:
                handler(dialog)
            else:
                dialog.reject()

        timer.timeout.connect(poll)
        timer.start()
        QtCore.QTimer.singleShot(timeout_ms, timer.stop)
        trigger()
        timer.stop()
        self.flush(50)
        return seen

    def set_policy(self, value):
        params = FreeCAD.ParamGet("User parameter:BaseApp/Preferences/Mod/Part/General")
        old = params.GetInt("DeleteContentPolicy", 0)
        self.addCleanup(params.SetInt, "DeleteContentPolicy", old)
        params.SetInt("DeleteContentPolicy", value)

    def make_cut(self):
        base = self.doc.addObject("Part::Box", "Base")
        tool = self.doc.addObject("Part::Cylinder", "Tool")
        cut = self.doc.addObject("Part::Cut", "Cut")
        cut.Base = base
        cut.Tool = tool
        self.doc.recompute()
        return cut

    def delete_selected(self, obj):
        FreeCADGui.Selection.clearSelection()
        FreeCADGui.Selection.addSelection(obj)
        return self.run_watching_modals(lambda: FreeCADGui.runCommand("Std_Delete"))

    # GH-33538, PIT-P0523
    def test_delete_content_policy_answers_without_asking(self):
        self.set_policy(1)
        cut = self.make_cut()
        self.assertEqual(self.delete_selected(cut), [], "Asked although the policy says delete")
        self.assertEqual([o.Name for o in self.doc.Objects], [])

        self.set_policy(2)
        cut = self.make_cut()
        self.assertEqual(self.delete_selected(cut), [], "Asked although the policy says keep")
        self.assertEqual(
            sorted(o.TypeId for o in self.doc.Objects), ["Part::Box", "Part::Cylinder"]
        )

        for obj in list(self.doc.Objects):
            self.doc.removeObject(obj.Name)
        self.set_policy(1)
        box = self.doc.addObject("Part::Box", "B")
        comp = self.doc.addObject("Part::Compound", "Compound")
        comp.Links = [box]
        self.doc.recompute()
        self.assertEqual(self.delete_selected(comp), [])
        self.assertEqual([o.Name for o in self.doc.Objects], [])

    # PIT-P0531, PIT-P0552
    def test_face_and_multifuse_refuse_objects_without_shape(self):
        box = self.doc.addObject("Part::Box", "Box")
        sheet = self.doc.addObject("Spreadsheet::Sheet", "Sheet")
        fuse = self.doc.addObject("Part::MultiFuse", "Fusion")
        face = self.doc.addObject("Part::Face", "Face")
        self.doc.recompute()
        for target in (fuse, face):
            with self.subTest(target=target.TypeId):
                self.assertTrue(target.ViewObject.canDropObject(box))
                self.assertFalse(target.ViewObject.canDropObject(sheet))

    def select_subs(self, obj, subs):
        FreeCADGui.Selection.clearSelection()
        for sub in subs:
            FreeCADGui.Selection.addSelection(self.doc.Name, obj.Name, sub)

    # PIT-P0533
    def test_ruled_surface_refuses_faces(self):
        box = self.doc.addObject("Part::Box", "Box")
        self.doc.recompute()
        self.select_subs(box, ["Face1", "Face2"])
        dialogs = self.run_watching_modals(lambda: FreeCADGui.runCommand("Part_RuledSurface"))
        self.assertEqual(len(dialogs), 1, "Expected the wrong selection warning")
        self.assertFalse([o for o in self.doc.Objects if o.TypeId == "Part::RuledSurface"])

    # PIT-P0534
    def test_thickness_checks_every_selected_sub_element(self):
        box = self.doc.addObject("Part::Box", "Box")
        self.doc.recompute()
        self.select_subs(box, ["Face1", "Edge1"])
        dialogs = self.run_watching_modals(lambda: FreeCADGui.runCommand("Part_Thickness"))
        self.assertEqual(len(dialogs), 1, "Expected the wrong selection warning")
        self.assertFalse([o for o in self.doc.Objects if o.TypeId == "Part::Thickness"])

    # GH-33067
    def test_convert_to_solid_reports_objects_without_shape(self):
        import Mesh

        mesh = self.doc.addObject("Mesh::Feature", "Mesh")
        mesh.Mesh = Mesh.createBox(1, 1, 1)
        self.doc.recompute()
        report = FreeCADGui.getMainWindow().findChild(QtGui.QTextEdit, "Report view")
        self.assertIsNotNone(report)
        before = report.toPlainText()
        FreeCADGui.Selection.clearSelection()
        FreeCADGui.Selection.addSelection(mesh)
        FreeCADGui.runCommand("Part_MakeSolid")
        self.flush(100)
        added = report.toPlainText()[len(before) :]
        self.assertIn("Mesh is ignored because it has no shape", added)

    # PIT-P0524
    def test_fillet_and_chamfer_view_with_empty_base_appearance(self):
        box = self.doc.addObject("Part::Box", "Box")
        self.doc.recompute()
        box.ViewObject.ShapeAppearance = []
        for type_id in ("Part::Fillet", "Part::Chamfer"):
            with self.subTest(type_id=type_id):
                feature = self.doc.addObject(type_id, type_id.split(":")[-1])
                feature.Base = box
                feature.Edges = [(1, 1.0, 1.0)]
                self.doc.recompute()
                self.flush(50)
                self.assertTrue(feature.Shape.isValid())

    # PIT-P0481
    def test_failed_explode_leaves_no_transaction(self):
        import CompoundTools._CommandExplodeCompound as explode

        box = self.doc.addObject("Part::Box", "Box")
        self.doc.recompute()
        FreeCADGui.Selection.clearSelection()
        FreeCADGui.Selection.addSelection(box)
        FreeCADGui.Selection.addSelection(self.doc.addObject("Part::Box", "Box2"))
        explode.cmdExplode()
        self.flush(50)
        self.assertFalse(self.doc.HasPendingTransaction)
        self.assertNotIn("Explode", self.doc.UndoNames)

    # PIT-P0477
    def test_show_compound_from_points_without_shape(self):
        from BasicShapes import Utils

        sheet = self.doc.addObject("Spreadsheet::Sheet", "Sheet")
        self.assertIsNone(Utils.showCompoundFromPoints(sheet))
        self.assertEqual(len(self.doc.Objects), 1)

    # GH-31754
    def test_extrude_dialog_checks_create_solid_for_faces(self):
        plane = self.doc.addObject("Part::Plane", "Plane")
        line = self.doc.addObject("Part::Line", "Line")
        self.doc.recompute()
        for obj, expected in ((plane, True), (line, False)):
            with self.subTest(obj=obj.TypeId):
                FreeCADGui.Selection.clearSelection()
                FreeCADGui.Selection.addSelection(obj)
                FreeCADGui.runCommand("Part_Extrude")
                self.flush(150)
                box = FreeCADGui.getMainWindow().findChild(QtGui.QCheckBox, "chkSolid")
                self.assertIsNotNone(box)
                self.assertEqual(box.isChecked(), expected)
                FreeCADGui.Control.closeDialog()
                self.flush(100)

    # PIT-P0542
    def test_scale_dialog_stays_open_without_shapes(self):
        self.doc.addObject("Part::Box", "Box")
        self.doc.recompute()
        FreeCADGui.Selection.clearSelection()
        FreeCADGui.runCommand("Part_Scale")
        self.flush(150)
        tree = FreeCADGui.getMainWindow().findChild(QtGui.QTreeWidget, "treeWidget")
        self.assertIsNotNone(tree)
        tree.clearSelection()
        task = FreeCADGui.Control.activeTaskDialog()
        self.assertIsNotNone(task)
        dialogs = self.run_watching_modals(task.accept)
        self.assertEqual(len(dialogs), 1, "Expected the no-shapes message")
        self.assertTrue(FreeCADGui.Control.activeDialog(), "Scale panel closed without scaling")
        self.assertFalse([o for o in self.doc.Objects if o.TypeId == "Part::Scale"])

    # GH-15642
    def test_compound_and_cut_keep_source_face_colours(self):
        red = (1.0, 0.0, 0.0, 0.0)
        box = self.doc.addObject("Part::Box", "Box")
        cyl = self.doc.addObject("Part::Cylinder", "Cylinder")
        cyl.Radius = 2
        cyl.Placement.Base = FreeCAD.Vector(10, 10, -1)
        cyl.Height = 12
        self.doc.recompute()
        box.ViewObject.ShapeAppearance = [FreeCAD.Material(DiffuseColor=red)]
        compound = self.doc.addObject("Part::Compound", "Compound")
        compound.Links = [box, cyl]
        cut = self.doc.addObject("Part::Cut", "Cut")
        box2 = self.doc.addObject("Part::Box", "Box2")
        box2.ViewObject.ShapeAppearance = [FreeCAD.Material(DiffuseColor=red)]
        cyl2 = self.doc.addObject("Part::Cylinder", "Cylinder2")
        cyl2.Radius = 2
        cyl2.Height = 12
        cyl2.Placement.Base = FreeCAD.Vector(10, 10, -1)
        cut.Base = box2
        cut.Tool = cyl2
        self.doc.recompute()
        self.flush(100)
        for result, plane_faces in ((compound, 6), (cut, 6)):
            with self.subTest(result=result.TypeId):
                colours = [m.DiffuseColor for m in result.ViewObject.ShapeAppearance]
                self.assertEqual(len(colours), len(result.Shape.Faces))
                planar_red = [
                    c
                    for f, c in zip(result.Shape.Faces, colours)
                    if f.Surface.__class__.__name__ == "Plane"
                    and abs(f.Area) > 50
                    and c[0] > 0.99
                    and c[1] < 0.01
                ]
                self.assertGreaterEqual(len(planar_red), plane_faces - 2)

    # GH-8016
    def test_face_colours_after_face_count_change_survive_reload(self):
        import os
        import tempfile

        red = (1.0, 0.0, 0.0, 0.0)
        box = self.doc.addObject("Part::Box", "Box")
        self.doc.recompute()
        box.ViewObject.ShapeAppearance = [
            FreeCAD.Material(DiffuseColor=red if i == 0 else (0.0, 0.0, 1.0, 0.0)) for i in range(6)
        ]
        box.ViewObject.ShapeAppearance = box.ViewObject.ShapeAppearance[:4]  # stale face count
        self.flush(50)
        binding_before = self._face_binding(box)
        path = os.path.join(tempfile.mkdtemp(), "colours.FCStd")
        self.doc.saveAs(path)
        name = self.doc.Name
        FreeCAD.closeDocument(name)
        self.doc = FreeCAD.openDocument(path)
        self.flush(100)
        self.assertEqual(self._face_binding(self.doc.getObject("Box")), binding_before)

    def _face_binding(self, obj):
        from pivy import coin

        root = obj.ViewObject.RootNode
        search = coin.SoSearchAction()
        search.setType(coin.SoMaterial.getClassTypeId())
        search.setInterest(coin.SoSearchAction.ALL)
        search.apply(root)
        colours = []
        for i in range(search.getPaths().getLength()):
            node = search.getPaths()[i].getTail()
            if node.diffuseColor.getNum():
                colours.append(tuple(round(v, 3) for v in node.diffuseColor[0].getValue()))
        return colours

    # PIT-P0535
    def test_fillet_dialog_keeps_radius_precision_and_opens_no_stray_transaction(self):
        box = self.doc.addObject("Part::Box", "Box")
        self.doc.recompute()
        FreeCADGui.Selection.clearSelection()
        FreeCADGui.Selection.addSelection(box)
        FreeCADGui.runCommand("Part_Fillet")
        self.flush(200)
        mw = FreeCADGui.getMainWindow()
        mw.findChild(QtGui.QPushButton, "selectNoneButton").click()
        self.flush(50)
        task = FreeCADGui.Control.activeTaskDialog()
        self.assertIsNotNone(task)
        dialogs = self.run_watching_modals(task.accept)
        self.assertEqual(len(dialogs), 1, "Expected the no-edges message")
        self.assertFalse(self.doc.HasPendingTransaction, "Refused fillet left a transaction open")
        mw.findChild(QtGui.QPushButton, "selectAllButton").click()
        mw.findChild(QtGui.QWidget, "filletStartRadius").setProperty("rawValue", 1.23456789)
        self.flush(50)
        FreeCADGui.Control.activeTaskDialog().accept()
        self.flush(150)
        fillets = [o for o in self.doc.Objects if o.TypeId == "Part::Fillet"]
        self.assertEqual(len(fillets), 1)
        self.assertAlmostEqual(fillets[0].Edges[0][1], 1.23456789, places=8)

    # PIT-P0538, PIT-P0546
    def test_box_selection_keeps_a_foreign_selection_gate(self):
        box = self.doc.addObject("Part::Box", "Box")
        self.doc.recompute()
        view = FreeCADGui.ActiveDocument.ActiveView
        view.viewTop()
        view.fitAll()
        self.flush(100)
        FreeCADGui.Selection.addSelectionGate("SELECT Part::Feature SUBELEMENT Face")
        self.addCleanup(FreeCADGui.Selection.removeSelectionGate)
        FreeCADGui.runCommand("Part_BoxSelection")
        self.flush(100)
        viewport = view.graphicsView().viewport()

        def send(kind, pos, button, buttons):
            event = QtGui.QMouseEvent(
                kind, pos, viewport.mapToGlobal(pos), button, buttons, QtCore.Qt.NoModifier
            )
            QtGui.QApplication.sendEvent(viewport, event)
            self.flush(30)

        left = QtCore.Qt.LeftButton
        start, end = QtCore.QPoint(5, 5), QtCore.QPoint(viewport.width() - 5, viewport.height() - 5)
        send(QtCore.QEvent.MouseButtonPress, start, left, left)
        send(QtCore.QEvent.MouseMove, end, QtCore.Qt.NoButton, left)
        send(QtCore.QEvent.MouseButtonRelease, end, left, QtCore.Qt.NoButton)
        self.flush(100)
        picked = FreeCADGui.Selection.getSelectionEx()
        self.assertTrue(picked and picked[0].SubElementNames, "The box selection picked nothing")
        FreeCADGui.Selection.clearSelection()
        FreeCADGui.Selection.addSelection(self.doc.Name, box.Name, "Edge1")
        self.assertEqual(FreeCADGui.Selection.getSelectionEx(), [], "The gate was removed")
        FreeCADGui.Selection.addSelection(self.doc.Name, box.Name, "Face1")
        self.assertEqual(len(FreeCADGui.Selection.getSelectionEx()), 1)

    # PIT-P0539
    def test_cross_section_keeps_full_precision(self):
        box = self.doc.addObject("Part::Box", "Box")
        self.doc.recompute()
        FreeCADGui.Selection.clearSelection()
        FreeCADGui.Selection.addSelection(box)
        FreeCADGui.runCommand("Part_CrossSections")
        self.flush(150)
        mw = FreeCADGui.getMainWindow()
        mw.findChild(QtGui.QRadioButton, "xyPlane").setChecked(True)
        mw.findChild(QtGui.QWidget, "position").setProperty("rawValue", 1.23456789)
        self.flush(50)
        FreeCADGui.Control.activeTaskDialog().accept()
        self.flush(150)
        sections = [o for o in self.doc.Objects if o is not box and o.Shape.Edges]
        self.assertTrue(sections, "No cross-section made")
        self.assertAlmostEqual(sections[-1].Shape.BoundBox.ZMin, 1.23456789, places=8)

    # PIT-P0536
    def test_primitive_edit_keeps_full_precision_placement(self):
        plane = self.doc.addObject("Part::Plane", "Plane")
        plane.Placement = FreeCAD.Placement(
            FreeCAD.Vector(1.23456789, 2.3456789, 3.456789),
            FreeCAD.Rotation(FreeCAD.Vector(0, 0, 1), 12.3456789),
        )
        self.doc.recompute()
        FreeCADGui.ActiveDocument.setEdit(plane.Name)
        self.flush(200)
        task = FreeCADGui.Control.activeTaskDialog()
        self.assertIsNotNone(task, "Primitive edit panel did not open")
        task.accept()
        self.flush(150)
        base = plane.Placement.Base
        self.assertAlmostEqual(base.x, 1.23456789, places=8)
        self.assertAlmostEqual(base.y, 2.3456789, places=8)
        self.assertAlmostEqual(base.z, 3.456789, places=8)
        self.assertAlmostEqual(
            plane.Placement.Rotation.Angle * 180 / 3.141592653589793, 12.3456789, places=6
        )

    # PIT-P0551
    def test_sweep_path_checks_every_sub_element(self):
        circle = self.doc.addObject("Part::Circle", "Circle")
        box = self.doc.addObject("Part::Box", "Box")
        box.Placement.Base = FreeCAD.Vector(20, 0, 0)
        self.doc.recompute()
        FreeCADGui.Selection.clearSelection()
        FreeCADGui.runCommand("Part_Sweep")
        self.flush(150)
        mw = FreeCADGui.getMainWindow()
        available = mw.findChild(QtGui.QTreeWidget, "availableTreeWidget")
        selected = mw.findChild(QtGui.QTreeWidget, "selectedTreeWidget")
        for i in range(available.topLevelItemCount()):
            if available.topLevelItem(i).data(0, QtCore.Qt.UserRole) == circle.Name:
                selected.addTopLevelItem(available.takeTopLevelItem(i))
                break
        self.assertEqual(selected.topLevelItemCount(), 1)
        FreeCADGui.Selection.addSelection(self.doc.Name, box.Name, "Edge1")
        FreeCADGui.Selection.addSelection(self.doc.Name, box.Name, "Face1")
        task = FreeCADGui.Control.activeTaskDialog()
        dialogs = self.run_watching_modals(task.accept)
        self.assertEqual(len(dialogs), 1, "Expected the invalid selection message")
        self.assertFalse([o for o in self.doc.Objects if o.TypeId == "Part::Sweep"])

    # PIT-P0471
    def test_attachment_editor_whole_object_pick_after_empty_reference(self):
        box = self.doc.addObject("Part::Box", "Box")
        target = self.doc.addObject("Part::Box", "Target")
        self.doc.recompute()
        from AttachmentEditor import Commands

        Commands.editAttachment(box)  # what Part_EditAttachment runs
        self.flush(150)
        panel = Commands.taskd  # the open editor, exposed by editAttachment for debugging
        self.assertTrue(hasattr(panel, "addSelection"), "Attachment editor panel not reachable")
        panel.refLines[0].setText("")
        panel.i_active_ref = 1
        panel.auto_next = True
        panel.addSelection(self.doc.Name, target.Name, "", (0, 0, 0))
        self.flush(50)
        self.assertIn(target.Name, panel.refLines[1].text())

    # PIT-P0476
    def test_tube_command_without_an_active_view(self):
        # the active window can be a non-3D view (or none) while a document is active
        original = FreeCADGui.activeView
        FreeCADGui.activeView = lambda *args: None
        try:
            FreeCADGui.runCommand("Part_Tube")
            self.flush(100)
        finally:
            FreeCADGui.activeView = original
        tubes = [o for o in self.doc.Objects if o.Name.startswith("Tube")]
        self.assertEqual(len(tubes), 1)
        self.assertNotIn("Touched", tubes[0].State, "the command stopped before its recompute")
        self.assertTrue(tubes[0].Shape.isValid())
