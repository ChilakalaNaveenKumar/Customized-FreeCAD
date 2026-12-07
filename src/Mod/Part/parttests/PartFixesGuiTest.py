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

    # GH-22839
    def test_delete_content_removes_nested_boolean_content(self):
        self.set_policy(1)
        shared = self.doc.addObject("Part::Box", "Shared")
        links = []
        for name in ("A", "B"):
            box = self.doc.addObject("Part::Box", name)
            link = self.doc.addObject("App::Link", "Link" + name)
            link.LinkedObject = box
            links.append(link)
        comp = self.doc.addObject("Part::Compound", "CutCompound")
        comp.Links = links
        inner = self.doc.addObject("Part::Cut", "CutZ")
        inner.Base = comp
        inner.Tool = shared
        outer = self.doc.addObject("Part::Cut", "CutX")
        outer.Base = inner
        outer.Tool = self.doc.addObject("Part::Box", "BoxX")
        user = self.doc.addObject("Part::Compound", "UsesShared")
        user.Links = [shared]
        self.doc.recompute()
        self.assertEqual(self.delete_selected(outer), [])
        self.assertEqual(
            sorted(o.Name for o in self.doc.Objects), ["A", "B", "Shared", "UsesShared"]
        )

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

    # PIT-P0525
    def test_offset_and_thickness_delete_with_a_source_without_view_provider(self):
        for type_id, prop in (("Part::Offset", "Source"), ("Part::Thickness", "Faces")):
            with self.subTest(type_id=type_id):
                source = self.doc.addObject("App::DocumentObject", "NoView")
                self.assertIsNone(FreeCADGui.ActiveDocument.getObject(source.Name))
                feature = self.doc.addObject(type_id, type_id.split(":")[-1])
                setattr(feature, prop, (source, ["Face1"]) if prop == "Faces" else source)
                FreeCADGui.Selection.clearSelection()
                FreeCADGui.Selection.addSelection(feature)
                name = feature.Name
                FreeCADGui.runCommand("Std_Delete")
                self.flush(50)
                self.assertIsNone(self.doc.getObject(name))

    # PIT-P0547
    def test_attacher_resets_every_plane_after_one_was_deleted(self):
        from pivy import coin

        lone = self.doc.addObject("App::Plane", "Lone")
        body = self.doc.addObject("PartDesign::Body", "Body")
        datum = body.newObject("PartDesign::Plane", "DatumPlane")
        self.doc.recompute()
        planes = [o for o in body.Origin.OriginFeatures if o.isDerivedFrom("App::Plane")]

        def scale(obj):
            search = coin.SoSearchAction()
            search.setType(coin.SoType.fromName("SoShapeScale"))
            search.setSearchingAll(True)
            search.apply(obj.ViewObject.RootNode)
            return float(search.getPath().getTail().getField("scaleFactor").get().getString())

        before = [scale(p) for p in planes]
        FreeCADGui.ActiveDocument.setEdit(datum.Name)
        self.flush(100)
        self.assertNotEqual([scale(p) for p in planes], before, "attacher did not enlarge planes")
        self.doc.UndoMode = 0  # nothing keeps the deleted plane's view provider alive
        self.doc.removeObject(lone.Name)
        self.flush(50)
        QtCore.QCoreApplication.sendPostedEvents(None, QtCore.QEvent.DeferredDelete)
        FreeCADGui.Control.closeDialog()
        FreeCADGui.ActiveDocument.resetEdit()
        self.flush(100)
        self.assertEqual([scale(p) for p in planes], before)

    # PIT-P0527
    def test_curve_net_shows_a_shape_with_a_degenerated_edge(self):
        import os
        import tempfile

        import Part

        path = os.path.join(tempfile.mkdtemp(), "sphere.brep")
        Part.makeSphere(5).exportBrep(path)
        net = self.doc.addObject("Part::CurveNet", "CurveNet")
        self.assertEqual(net.ViewObject.TypeId, "PartGui::ViewProviderCurveNet")
        net.FileName = path
        self.doc.recompute()
        self.flush(50)
        self.assertTrue(any(e.Degenerated for e in net.Shape.Edges))
        self.assertTrue(net.ViewObject.Visibility)

    # PIT-P0530
    def test_custom_feature_view_shows_its_own_shape(self):
        from pivy import coin

        import Part

        custom = self.doc.addObject("Part::CustomFeature", "Custom")
        custom.Shape = Part.makeBox(1, 1, 1)
        self.doc.recompute()
        FreeCADGui.ActiveDocument.ActiveView.fitAll()
        self.flush(50)
        search = coin.SoSearchAction()
        search.setType(coin.SoType.fromName("SoBrepFaceSet"))
        search.setInterest(coin.SoSearchAction.ALL)
        search.setSearchingAll(True)
        search.apply(custom.ViewObject.RootNode)
        paths = search.getPaths()
        root = custom.ViewObject.RootNode
        child = root.getChild(root.getNumChildren() - 1)  # provider made for the Shape property
        own = [
            paths[i].getTail()
            for i in range(paths.getLength())
            if paths[i].getTail().getField("coordIndex").getNum() > 0
            and paths[i].getNode(1) != child
        ]
        self.assertTrue(own, "the custom view provider did not build its own faces")

    # PIT-P0550
    def test_check_geometry_result_selects_object_with_dotted_label(self):
        import Part

        bowtie = Part.makePolygon(
            [
                FreeCAD.Vector(*p)
                for p in ((0, 0, 0), (10, 10, 0), (10, 0, 0), (0, 10, 0), (0, 0, 0))
            ]
        )
        feature = self.doc.addObject("Part::Feature", "Bowtie")
        feature.Label = "v1.2.bowtie"
        feature.Shape = Part.Face(Part.Plane(), bowtie)
        self.doc.recompute()
        FreeCADGui.Selection.clearSelection()
        FreeCADGui.Selection.addSelection(feature)
        params = FreeCAD.ParamGet("User parameter:BaseApp/Preferences/Mod/Part/CheckGeometry")
        self.addCleanup(params.SetBool, "AutoRun", params.GetBool("AutoRun", False))
        params.SetBool("AutoRun", True)
        FreeCADGui.runCommand("Part_CheckGeometry")
        self.flush(100)

        def in_results(widget):
            while widget is not None:
                if widget.metaObject().className() == "PartGui::TaskCheckGeometryResults":
                    return True
                widget = widget.parent()
            return False

        views = [
            v
            for v in FreeCADGui.getMainWindow().findChildren(QtGui.QTreeView)
            if in_results(v) and v.model() is not None and v.model().rowCount() > 0
        ]
        self.assertTrue(views, "no check geometry results")
        view = views[-1]
        model = view.model()
        indexes = []

        def collect(parent):
            for row in range(model.rowCount(parent)):
                index = model.index(row, 0, parent)
                indexes.append(index)
                collect(index)

        collect(QtCore.QModelIndex())
        selected = False
        for index in indexes:
            FreeCADGui.Selection.clearSelection()
            view.setCurrentIndex(index)
            self.flush()
            if any(
                s.Object == feature and s.SubElementNames
                for s in FreeCADGui.Selection.getSelectionEx()
            ):
                selected = True
                break
        self.assertTrue(selected, "no result row selected a sub-element of the object")

    # GH-26645
    def test_selection_filter_icon_resets_when_another_gate_replaces_it(self):
        mw = FreeCADGui.getMainWindow()
        FreeCADGui.runCommand("Part_SelectFilter", 1)  # edge filter
        self.flush(100)
        group = mw.findChild(QtGui.QAction, "Part_SelectFilter")
        actions = {a.shortcut().toString(): a for a in mw.findChildren(QtGui.QAction)}

        def shows(shortcut):
            image = actions[shortcut].icon().pixmap(16, 16).toImage()
            return group.icon().pixmap(16, 16).toImage() == image

        self.assertTrue(shows("E, S"))
        # a task panel (e.g. a PartDesign fillet) installs its own gate
        FreeCADGui.Selection.addSelectionGate("SELECT Part::Feature SUBELEMENT Face")
        self.addCleanup(FreeCADGui.Selection.removeSelectionGate)
        FreeCADGui.runCommand("Std_ViewFitAll")  # any command refreshes the command states
        self.flush(400)
        self.assertTrue(shows("C, S"), "the edge filter icon stays on although its gate is gone")

    # GH-10468
    def test_mirror_of_an_object_in_a_group_is_added_to_that_group(self):
        group = self.doc.addObject("App::DocumentObjectGroup", "Group")
        box = self.doc.addObject("Part::Box", "Box")
        group.addObject(box)
        self.doc.recompute()
        FreeCADGui.Selection.clearSelection()
        FreeCADGui.runCommand("Part_Mirror")
        self.flush(150)
        tree = FreeCADGui.getMainWindow().findChild(QtGui.QTreeWidget, "shapes")
        self.assertIsNotNone(tree)
        items = [tree.topLevelItem(i) for i in range(tree.topLevelItemCount())]
        [i for i in items if i.data(0, QtCore.Qt.UserRole) == box.Name][0].setSelected(True)
        FreeCADGui.Control.activeTaskDialog().accept()
        self.flush(150)
        mirror = [o for o in self.doc.Objects if o.TypeId == "Part::Mirroring"][0]
        self.assertIn(mirror, group.Group)

    # OUR-UP-07
    def test_no_curve_net_command_without_function(self):
        # Part_PickCurveNet was an empty stub; Part_ImportCurveNet is the working command
        self.assertNotIn("Part_PickCurveNet", FreeCADGui.Command.listAll())
        self.assertIn("Part_ImportCurveNet", FreeCADGui.Command.listAll())

    # GH-23937
    def test_scale_factor_fields_show_no_trailing_zeros(self):
        self.doc.addObject("Part::Box", "Box")
        self.doc.recompute()
        FreeCADGui.Selection.clearSelection()
        FreeCADGui.runCommand("Part_Scale")
        self.flush(150)
        window = FreeCADGui.getMainWindow()
        spin = window.findChild(QtGui.QDoubleSpinBox, "dsbUniformScale")
        self.assertIsNotNone(spin)
        self.assertEqual(spin.text(), "1")
        spin.setValue(1.5)
        self.assertEqual(spin.text(), "1.5")
        spin.setValue(1.25)
        self.assertEqual(spin.text(), "1.25")

    def _view_colour_at(self, view, point):
        """Colour of the pixel showing a 3D point, from an image of the view."""
        import os
        import tempfile

        vw, vh = view.getSize()
        width, height = max(vw // 4, 100), max(vh // 4, 100)
        path = os.path.join(tempfile.mkdtemp(), "view.png")
        view.saveImage(path, width, height, "White")
        image = QtGui.QImage(path)
        os.remove(path)
        px, py = view.getPointOnViewport(point)
        x = min(int(px * width / vw), width - 1)
        y = min(int(height - 1 - py * height / vh), height - 1)
        colour = QtGui.QColor(image.pixel(x, y))
        return colour.red(), colour.green(), colour.blue()

    def test_emissive_and_specular_colour_per_face(self):
        """GH-15181: only the faces that have an emissive colour glow"""
        box = self.doc.addObject("Part::Box", "Box")
        self.doc.recompute()
        dark = FreeCAD.Material()
        dark.DiffuseColor = (0.0, 0.0, 0.3, 1.0)
        dark.AmbientColor = (0.0, 0.0, 0.0, 1.0)
        dark.SpecularColor = (0.0, 0.0, 0.0, 1.0)
        glow = FreeCAD.Material()
        glow.DiffuseColor = (0.0, 0.0, 0.3, 1.0)
        glow.AmbientColor = (0.0, 0.0, 0.0, 1.0)
        glow.SpecularColor = (0.0, 0.0, 0.0, 1.0)
        glow.EmissiveColor = (1.0, 1.0, 0.0, 1.0)
        view = FreeCADGui.ActiveDocument.ActiveView
        view.viewIsometric()
        view.fitAll()
        FreeCADGui.updateGui()
        # isometric view: Face2 (+X), Face3 (-Y) and Face6 (top) are visible
        on_x = FreeCAD.Vector(10, 5, 5)
        on_front = FreeCAD.Vector(5, 0, 5)

        # the glowing face is the first one (not visible): the others must stay dark
        box.ViewObject.ShapeAppearance = (glow,) + (dark,) * 5
        FreeCADGui.updateGui()
        for point in (on_x, on_front):
            r, g, b = self._view_colour_at(view, point)
            self.assertLess(r, 60, (r, g, b))
            self.assertLess(g, 60, (r, g, b))

        # the glowing face is the second one (+X): it is yellow, the front is not
        box.ViewObject.ShapeAppearance = (dark, glow) + (dark,) * 4
        FreeCADGui.updateGui()
        r, g, b = self._view_colour_at(view, on_x)
        self.assertGreater(r, 200, (r, g, b))
        self.assertGreater(g, 200, (r, g, b))
        r, g, b = self._view_colour_at(view, on_front)
        self.assertLess(r, 60, (r, g, b))
        self.assertLess(g, 60, (r, g, b))
