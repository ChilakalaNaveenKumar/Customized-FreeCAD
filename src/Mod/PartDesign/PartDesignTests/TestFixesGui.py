# SPDX-License-Identifier: LGPL-2.1-or-later

import unittest

import FreeCAD
import FreeCADGui
import Part
import Sketcher
from PySide import QtCore, QtGui


class TestPartDesignFixesGui(unittest.TestCase):
    """Window tests for PartDesign GUI fixes (commands, task panels, dialogs)."""

    def setUp(self):
        self.doc = FreeCAD.newDocument("PartDesignFixesGui")
        FreeCADGui.activateWorkbench("PartDesignWorkbench")
        self.flush(50)

    def tearDown(self):
        gui_doc = FreeCADGui.getDocument(self.doc.Name)
        if gui_doc.getInEdit():
            gui_doc.resetEdit()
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

    def run_with_modal(self, trigger, handler, timeout_ms=5000):
        """Run trigger(); handler(dialog) is called once on the modal dialog it opens."""
        state = {"seen": None, "error": None}
        timer = QtCore.QTimer()
        timer.setInterval(20)

        def poll():
            dialog = QtGui.QApplication.activeModalWidget()
            if dialog is None or state["seen"] is not None:
                return
            state["seen"] = dialog
            timer.stop()
            try:
                handler(dialog)
            except Exception as exc:
                state["error"] = exc
                dialog.reject()

        timer.timeout.connect(poll)
        timer.start()
        QtCore.QTimer.singleShot(timeout_ms, timer.stop)
        result = trigger()
        timer.stop()
        self.flush(50)
        if state["error"] is not None:
            raise state["error"]
        return state["seen"], result

    def set_active_body(self, body):
        FreeCADGui.activeView().setActiveObject("pdbody", body)

    def make_padded_body(self, name="Body"):
        body = self.doc.addObject("PartDesign::Body", name)
        sketch = body.newObject("Sketcher::SketchObject", name + "Sketch")
        sketch.AttachmentSupport = (self.doc.getObject(body.Origin.OriginFeatures[3].Name), [""])
        sketch.MapMode = "FlatFace"
        pts = [(0, 0), (10, 0), (10, 10), (0, 10)]
        for i, p in enumerate(pts):
            q = pts[(i + 1) % 4]
            sketch.addGeometry(Part.LineSegment(FreeCAD.Vector(*p, 0), FreeCAD.Vector(*q, 0)))
        for i in range(4):
            sketch.addConstraint(Sketcher.Constraint("Coincident", i, 2, (i + 1) % 4, 1))
        pad = body.newObject("PartDesign::Pad", name + "Pad")
        pad.Profile = sketch
        pad.Length = 5
        self.doc.recompute()
        return body, sketch, pad

    def accept_datum_with_reference_choice(self, datum, radio_name):
        FreeCADGui.ActiveDocument.setEdit(datum.Name)
        self.flush(100)
        task = FreeCADGui.Control.activeTaskDialog()
        self.assertIsNotNone(task, "Datum task panel did not open")

        def choose(dialog):
            dialog.findChild(QtGui.QRadioButton, radio_name).setChecked(True)
            dialog.accept()

        dialog, _ = self.run_with_modal(task.accept, choose)
        self.assertIsNotNone(dialog, "Reference dialog was not shown")
        self.doc.recompute()

    # GH-34527
    def test_copy_of_datum_from_other_body_has_the_datum_type(self):
        for radio in ("radioIndependent", "radioDependent"):
            with self.subTest(radio=radio):
                body1 = self.doc.addObject("PartDesign::Body", "Body")
                z_axis = [f for f in body1.Origin.OriginFeatures if f.Role == "Z_Axis"][0]
                line = body1.newObject("PartDesign::Line", "DatumLine")
                line.AttachmentSupport = [(z_axis, "")]
                line.MapMode = "ObjectX"
                body2 = self.doc.addObject("PartDesign::Body", "Body")
                self.set_active_body(body2)
                self.doc.recompute()
                plane = body2.newObject("PartDesign::Plane", "DatumPlane")
                plane.AttachmentSupport = [(line, "")]
                plane.MapMode = "NormalToEdge"
                self.doc.recompute()
                before = set(o.Name for o in self.doc.Objects)
                self.accept_datum_with_reference_choice(plane, radio)
                new = [
                    self.doc.getObject(n) for n in set(o.Name for o in self.doc.Objects) - before
                ]
                copies = [o for o in new if o.TypeId == "PartDesign::Line"]
                self.assertEqual(len(copies), 1, [o.TypeId for o in new])
                self.assertIn(copies[0], body2.Group)
                self.assertEqual(plane.AttachmentSupport[0][0], copies[0])

    # GH-34533
    def test_independent_copy_of_other_body_face_given_as_path(self):
        body1, _, pad = self.make_padded_body("Body")
        top = [
            "Face%d" % (i + 1)
            for i, f in enumerate(pad.Shape.Faces)
            if abs(f.CenterOfMass.z - 5) < 1e-6
        ][0]
        body2 = self.doc.addObject("PartDesign::Body", "Body")
        self.set_active_body(body2)
        plane = body2.newObject("PartDesign::Plane", "DatumPlane")
        plane.AttachmentSupport = [(body1, pad.Name + "." + top)]
        plane.MapMode = "FlatFace"
        self.doc.recompute()
        before = set(o.Name for o in self.doc.Objects)
        self.accept_datum_with_reference_choice(plane, "radioIndependent")
        new = [self.doc.getObject(n) for n in set(o.Name for o in self.doc.Objects) - before]
        self.assertEqual(len(new), 1, [o.TypeId for o in new])
        self.assertEqual(len(new[0].Shape.Faces), 1)
        self.assertTrue(plane.isValid())
        self.assertAlmostEqual(plane.Placement.Base.z, 5, places=6)

    def select_body_tip(self, pad, subs):
        FreeCADGui.Selection.clearSelection()
        FreeCADGui.Selection.addSelection(self.doc.Name, pad.Name, subs[0])
        for sub in subs[1:]:
            FreeCADGui.Selection.addSelection(self.doc.Name, pad.Name, sub)

    # PIT-P0617
    def test_draft_and_thickness_drop_every_non_face_selection(self):
        body, _, pad = self.make_padded_body()
        self.set_active_body(body)
        for command, type_id in (
            ("PartDesign_Draft", "PartDesign::Draft"),
            ("PartDesign_Thickness", "PartDesign::Thickness"),
        ):
            with self.subTest(command=command):
                self.select_body_tip(pad, ["Face1", "Edge1", "Edge2", "Face2"])
                FreeCADGui.runCommand(command)
                self.flush(100)
                feature = [o for o in self.doc.Objects if o.TypeId == type_id][-1]
                self.assertEqual(sorted(feature.Base[1]), ["Face1", "Face2"])
                FreeCADGui.Control.closeDialog()
                self.flush(50)
                self.doc.removeObject(feature.Name)
                self.doc.recompute()

    def make_primitive_pattern(self):
        body = self.doc.addObject("PartDesign::Body", "Body")
        self.set_active_body(body)
        box = body.newObject("PartDesign::AdditiveBox", "Box")
        cyl = body.newObject("PartDesign::AdditiveCylinder", "Cylinder")
        cyl.Radius = 2
        cyl.Height = 20
        pattern = body.newObject("PartDesign::LinearPattern", "LinearPattern")
        pattern.Originals = [cyl, box]
        pattern.Direction = (body.Origin.OriginFeatures[0], [""])
        pattern.Length = 30
        pattern.Occurrences = 2
        self.doc.recompute()
        FreeCADGui.ActiveDocument.setEdit(pattern.Name)
        self.flush(150)
        return pattern, box, cyl

    def list_widget(self, name):
        widget = FreeCADGui.getMainWindow().findChild(QtGui.QListWidget, name)
        self.assertIsNotNone(widget, name)
        return widget

    def trigger_remove(self, widget, row):
        widget.setCurrentRow(row)
        actions = [a for a in widget.actions() if a.text() == "Remove"]
        self.assertEqual(len(actions), 1)
        actions[0].trigger()
        self.flush(100)

    # PIT-P0570
    def test_pattern_remove_row_removes_that_original(self):
        pattern, box, cyl = self.make_primitive_pattern()
        widget = self.list_widget("listWidgetFeatures")
        rows = [widget.item(i).data(QtCore.Qt.UserRole) for i in range(widget.count())]
        row = rows.index(box.Name)
        self.trigger_remove(widget, row)
        self.assertEqual([o.Name for o in pattern.Originals], [cyl.Name])

    # GH-32951
    def test_pattern_lists_originals_again_after_whole_shape_mode(self):
        pattern, box, cyl = self.make_primitive_pattern()
        widget = self.list_widget("listWidgetFeatures")
        self.assertEqual(widget.count(), 2)
        mw = FreeCADGui.getMainWindow()
        mw.findChild(QtGui.QRadioButton, "radioTransformBody").click()
        self.flush(100)
        self.assertEqual(widget.count(), 0)
        mw.findChild(QtGui.QRadioButton, "radioTransformToolShapes").click()
        self.flush(100)
        names = sorted(widget.item(i).data(QtCore.Qt.UserRole) for i in range(widget.count()))
        self.assertEqual(names, sorted([box.Name, cyl.Name]))

    # PIT-P0628
    def test_loft_remove_row_removes_only_that_section(self):
        body = self.doc.addObject("PartDesign::Body", "Body")
        self.set_active_body(body)
        sketches = []
        for z in (0, 10, 20):
            sk = body.newObject("Sketcher::SketchObject", "Sketch")
            sk.Placement.Base.z = z
            sk.addGeometry(Part.Circle(FreeCAD.Vector(), FreeCAD.Vector(0, 0, 1), 5 + z / 10))
            sketches.append(sk)
        loft = body.newObject("PartDesign::AdditiveLoft", "Loft")
        loft.Profile = sketches[0]
        loft.Sections = [sketches[1], sketches[2], sketches[1]]
        self.doc.recompute()
        FreeCADGui.ActiveDocument.setEdit(loft.Name)
        self.flush(150)
        widget = self.list_widget("listWidgetReferences")
        self.assertEqual(widget.count(), 3)
        self.trigger_remove(widget, 0)
        self.assertEqual([o[0].Name for o in loft.Sections], [sketches[2].Name, sketches[1].Name])

    # GH-34780, GH-34779
    def test_sprocket_panel_keeps_custom_values(self):
        import SprocketFeature

        body = self.doc.addObject("PartDesign::Body", "Body")
        self.set_active_body(body)
        sprocket = SprocketFeature.makeSprocket("Sprocket")
        sprocket.SprocketReference = "ANSI 40"
        self.doc.recompute()
        sprocket.RollerDiameter = 60  # above the old 50 mm cap of the panel
        sprocket.Thickness = 70
        sprocket.NumberOfTeeth = 21
        self.doc.recompute()
        pitch = sprocket.Pitch.Value
        FreeCADGui.ActiveDocument.setEdit(sprocket.Name, 1)
        self.flush(150)
        self.assertAlmostEqual(sprocket.Pitch.Value, pitch)
        self.assertAlmostEqual(sprocket.RollerDiameter.Value, 60)
        self.assertAlmostEqual(sprocket.Thickness.Value, 70)
        self.assertEqual(sprocket.NumberOfTeeth, 21)
        form = FreeCADGui.PySideUic.loadUi(
            FreeCAD.getHomePath() + "Mod/PartDesign/SprocketFeature.ui"
        )
        for name in ("Quantity_Pitch", "Quantity_RollerDiameter", "Quantity_Thickness"):
            self.assertGreaterEqual(getattr(form, name).property("maximum"), 100000, name)

    # PIT-P0594
    def test_segment_function_find_segment_below_first_start(self):
        from WizardShaft.SegmentFunction import SegmentFunction

        func = SegmentFunction()
        func.addSegment(0.0, 1.0)
        func.addSegment(10.0, 2.0)
        self.assertIs(func.findSegment(-1.0), func.segments[-1])

    # PIT-P0595, PIT-P0596
    def test_shaft_wizard_constraint_combo_uses_item_data(self):
        from WizardShaft.WizardShaft import TaskWizardShaft

        mw = FreeCADGui.getMainWindow()
        # the wizard looks for the active window, which a minimised test window is not
        active = QtGui.QApplication.activeWindow
        QtGui.QApplication.activeWindow = staticmethod(lambda: mw)
        self.addCleanup(setattr, QtGui.QApplication, "activeWindow", active)
        wizard = TaskWizardShaft(self.doc)
        table = wizard.table
        self.assertEqual(table.getConstraintType(0), "Fixed")
        self.assertEqual(table.getConstraintType(1), "Force")
        combo = table.widget.cellWidget(table.rowDict["ConstraintType"], 1)
        table.widget.setCurrentCell(table.rowDict["ConstraintType"], 1)
        combo.setCurrentIndex(combo.findData("Bearing"))
        self.flush(100)
        self.assertEqual(table.getConstraintType(1), "Bearing")
        self.assertTrue([o for o in self.doc.Objects if o.TypeId == "Fem::ConstraintBearing"])

    # GH-34793
    def test_new_sketch_mode_double_click_confirms(self):
        body = self.doc.addObject("PartDesign::Body", "Body")
        self.set_active_body(body)
        self.doc.recompute()
        FreeCADGui.Selection.clearSelection()
        dialogs = []

        def note(dialog):
            dialogs.append(dialog.windowTitle())
            dialog.reject()

        self.run_with_modal(lambda: FreeCADGui.runCommand("PartDesign_NewSketch"), note, 1500)
        self.flush(200)
        self.assertEqual(dialogs, [], "A modal dialog opened instead of the attachment panel")
        modes = FreeCADGui.getMainWindow().findChild(QtGui.QListWidget, "listOfModes")
        self.assertIsNotNone(modes, "Attachment panel did not open")
        usable = [
            modes.item(i)
            for i in range(modes.count())
            if modes.item(i).flags() & QtCore.Qt.ItemIsEnabled
        ]
        self.assertTrue(usable)
        modes.itemActivated.emit(usable[0])
        self.flush(300)
        sketches = [o for o in self.doc.Objects if o.TypeId == "Sketcher::SketchObject"]
        self.assertTrue(sketches)
        in_edit = FreeCADGui.ActiveDocument.getInEdit()
        self.assertIsNotNone(in_edit, "The double-click did not confirm the attachment")
        self.assertEqual(in_edit.Object, sketches[0])

    # PIT-P0619
    def test_add_all_edges_refreshes_the_list(self):
        body = self.doc.addObject("PartDesign::Body", "Body")
        self.set_active_body(body)
        box = body.newObject("PartDesign::AdditiveBox", "Box")
        chamfer = body.newObject("PartDesign::Chamfer", "Chamfer")
        chamfer.Base = (box, ["Edge1"])
        chamfer.Size = 0.5
        self.doc.recompute()
        FreeCADGui.ActiveDocument.setEdit(chamfer.Name)
        self.flush(150)
        widget = self.list_widget("listWidgetReferences")
        self.assertEqual(widget.count(), 1)
        actions = [a for a in widget.actions() if a.text() == "Add All Edges"]
        self.assertEqual(len(actions), 1)
        actions[0].trigger()
        self.flush(150)
        self.assertEqual(len(chamfer.Base[1]), 12)
        rows = sorted(widget.item(i).text() for i in range(widget.count()))
        self.assertEqual(rows, sorted(chamfer.Base[1]))

    # PIT-P0620
    def test_boolean_remove_without_current_row_keeps_bodies(self):
        body = self.doc.addObject("PartDesign::Body", "Body")
        tool = self.doc.addObject("PartDesign::Body", "Tool")
        tool.newObject("PartDesign::AdditiveBox", "ToolBox")
        self.set_active_body(body)
        body.newObject("PartDesign::AdditiveCylinder", "Cylinder")
        boolean = body.newObject("PartDesign::Boolean", "Boolean")
        boolean.addObject(tool)
        self.doc.recompute()
        FreeCADGui.ActiveDocument.setEdit(boolean.Name)
        self.flush(150)
        widget = self.list_widget("listWidgetBodies")
        widget.setCurrentRow(-1)
        actions = [a for a in widget.actions() if a.text() == "Remove"]
        self.assertEqual(len(actions), 1)
        actions[0].trigger()
        self.flush(100)
        self.assertEqual([o.Name for o in boolean.Group], [tool.Name])

    # PIT-P0631
    def test_shape_binder_accepts_a_typed_label(self):
        source = self.doc.addObject("Part::Box", "Box")
        source.Label = "Source block"
        body = self.doc.addObject("PartDesign::Body", "Body")
        self.set_active_body(body)
        binder = body.newObject("PartDesign::ShapeBinder", "ShapeBinder")
        self.doc.recompute()
        FreeCADGui.ActiveDocument.setEdit(binder.Name)
        self.flush(150)
        edit = FreeCADGui.getMainWindow().findChild(QtGui.QLineEdit, "baseEdit")
        self.assertIsNotNone(edit)
        edit.setText("Source block")
        FreeCADGui.Control.activeTaskDialog().accept()
        self.flush(150)
        self.assertTrue(binder.Support)
        self.assertEqual(binder.Support[0][0], source)

    # GH-33888
    def test_up_to_shape_face_button_reads_select_faces(self):
        body, _, pad = self.make_padded_body()
        self.set_active_body(body)
        FreeCADGui.ActiveDocument.setEdit(pad.Name)
        self.flush(150)
        button = FreeCADGui.getMainWindow().findChild(QtGui.QToolButton, "buttonShapeFace")
        self.assertIsNotNone(button)
        self.assertEqual(button.text(), "Select Faces")

    # GH-11011
    def test_clone_body_carries_the_colour(self):
        body, _, pad = self.make_padded_body()
        red = (1.0, 0.0, 0.0, 0.0)
        body.ViewObject.ShapeAppearance = [FreeCAD.Material(DiffuseColor=red)]
        pad.ViewObject.ShapeAppearance = [FreeCAD.Material(DiffuseColor=red)]
        source = body
        for _ in range(2):
            FreeCADGui.Selection.clearSelection()
            FreeCADGui.Selection.addSelection(source)
            FreeCADGui.runCommand("PartDesign_Clone")
            self.flush(100)
            clone_body = [o for o in self.doc.Objects if o.TypeId == "PartDesign::Body"][-1]
            self.assertIsNot(clone_body, source)
            color = clone_body.ViewObject.ShapeAppearance[0].DiffuseColor
            self.assertAlmostEqual(color[0], 1.0, places=3)
            self.assertAlmostEqual(color[1], 0.0, places=3)
            source = clone_body

    # GH-32031
    def test_pattern_reports_dropped_shapes_naming_allow_compound(self):
        body = self.doc.addObject("PartDesign::Body", "Body")
        self.set_active_body(body)
        box = body.newObject("PartDesign::AdditiveBox", "Box")
        box.Placement.Base = FreeCAD.Vector(5, 0, 0)
        body.AllowCompound = False
        mirror = body.newObject("PartDesign::Mirrored", "Mirrored")
        mirror.Originals = [box]
        yz_plane = [f for f in body.Origin.OriginFeatures if f.Role == "YZ_Plane"][0]
        mirror.MirrorPlane = (yz_plane, [""])  # the copy lands apart from the box
        self.doc.recompute()
        FreeCADGui.ActiveDocument.setEdit(mirror.Name)
        self.flush(150)
        mirror.touch()
        self.doc.recompute()
        self.flush(100)
        labels = [
            w.text()
            for w in FreeCADGui.getMainWindow().findChildren(
                QtGui.QLabel, "labelTransformationStatus"
            )
        ]
        self.assertTrue(any("Allow Compound" in t for t in labels), labels)

    # GH-7342
    def test_shape_binder_restores_old_source_colour_after_support_change(self):
        box1 = self.doc.addObject("Part::Box", "Box1")
        box2 = self.doc.addObject("Part::Box", "Box2")
        box2.Placement.Base = FreeCAD.Vector(20, 0, 0)
        body = self.doc.addObject("PartDesign::Body", "Body")
        self.set_active_body(body)
        binder = body.newObject("PartDesign::ShapeBinder", "ShapeBinder")
        binder.Support = [(box1, ["Face1"])]
        self.doc.recompute()
        original = [m.DiffuseColor for m in box1.ViewObject.ShapeAppearance]
        FreeCADGui.ActiveDocument.setEdit(binder.Name)
        self.flush(150)
        FreeCADGui.getMainWindow().findChild(QtGui.QToolButton, "buttonRefAdd").click()
        self.flush(100)
        self.assertNotEqual([m.DiffuseColor for m in box1.ViewObject.ShapeAppearance], original)
        binder.Support = [(box2, ["Face1"])]
        FreeCADGui.Control.activeTaskDialog().reject()
        self.flush(150)
        self.assertEqual([m.DiffuseColor for m in box1.ViewObject.ShapeAppearance], original)

    def make_three_sketches(self, body):
        sketches = []
        for z in (0, 10, 20):
            sk = body.newObject("Sketcher::SketchObject", "Sketch")
            sk.Placement.Base.z = z
            sk.addGeometry(Part.Circle(FreeCAD.Vector(), FreeCAD.Vector(0, 0, 1), 5 + z / 10))
            sketches.append(sk)
        return sketches

    # GH-33994
    def test_loft_add_section_mode_stays_on_for_several_picks(self):
        body = self.doc.addObject("PartDesign::Body", "Body")
        self.set_active_body(body)
        sketches = self.make_three_sketches(body)
        extra = body.newObject("Sketcher::SketchObject", "Sketch")
        extra.Placement.Base.z = 30
        extra.addGeometry(Part.Circle(FreeCAD.Vector(), FreeCAD.Vector(0, 0, 1), 4))
        loft = body.newObject("PartDesign::AdditiveLoft", "Loft")
        loft.Profile = sketches[0]
        self.doc.recompute()
        FreeCADGui.ActiveDocument.setEdit(loft.Name)
        self.flush(150)
        button = FreeCADGui.getMainWindow().findChild(QtGui.QToolButton, "buttonRefAdd")
        self.assertIsNotNone(button)
        button.click()
        self.flush(50)
        for sk in (sketches[1], sketches[2], extra):
            FreeCADGui.Selection.addSelection(self.doc.Name, sk.Name, "Edge1")
            self.flush(100)
        self.assertEqual(
            [s[0].Name for s in loft.Sections], [sketches[1].Name, sketches[2].Name, extra.Name]
        )
        self.assertTrue(button.isChecked())

    # GH-32016
    def test_loft_from_two_preselected_faces_of_one_solid(self):
        body = self.doc.addObject("PartDesign::Body", "Body")
        self.set_active_body(body)
        box = body.newObject("PartDesign::AdditiveBox", "Box")
        self.doc.recompute()
        faces = box.Shape.Faces
        top = [
            "Face%d" % (i + 1) for i, f in enumerate(faces) if abs(f.CenterOfMass.z - 10) < 1e-6
        ][0]
        bottom = ["Face%d" % (i + 1) for i, f in enumerate(faces) if abs(f.CenterOfMass.z) < 1e-6][
            0
        ]
        for order in ([top, bottom], [bottom, top]):
            with self.subTest(order=order):
                FreeCADGui.Selection.clearSelection()
                for sub in order:
                    FreeCADGui.Selection.addSelection(self.doc.Name, box.Name, sub)
                FreeCADGui.runCommand("PartDesign_AdditiveLoft")
                self.flush(150)
                loft = [o for o in body.Group if o.TypeId == "PartDesign::AdditiveLoft"][-1]
                self.assertEqual(list(loft.Profile[1]), [order[0]])
                self.assertEqual(
                    [(s[0].Name, list(s[1])) for s in loft.Sections], [(box.Name, [order[1]])]
                )
                FreeCADGui.Control.closeDialog()
                self.flush(50)
                body.removeObject(loft)
                self.doc.removeObject(loft.Name)
                self.doc.recompute()

    # GH-22910
    def test_sub_shape_binder_goes_into_the_active_part(self):
        part = self.doc.addObject("App::Part", "Part")
        box = self.doc.addObject("Part::Box", "Box")
        cyl = self.doc.addObject("Part::Cylinder", "Cylinder")
        part.addObject(box)
        part.addObject(cyl)
        self.doc.recompute()
        FreeCADGui.activeView().setActiveObject("part", part)
        FreeCADGui.Selection.clearSelection()
        FreeCADGui.Selection.addSelection(self.doc.Name, part.Name, "Cylinder.")
        FreeCADGui.runCommand("PartDesign_SubShapeBinder")
        self.flush(100)
        binder = [o for o in self.doc.Objects if o.TypeId == "PartDesign::SubShapeBinder"][0]
        self.assertIn(binder, part.Group)
        self.assertEqual(binder.Support[0][0], cyl)
        cut = self.doc.addObject("Part::Cut", "Cut")
        part.addObject(cut)
        cut.Base = box
        cut.Tool = binder
        self.doc.recompute()
        self.assertNotIn("Invalid", cut.State)
        self.assertLess(cut.Shape.Volume, box.Shape.Volume)

    # GH-25356
    def test_hidden_loft_is_hidden_again_after_edit(self):
        body = self.doc.addObject("PartDesign::Body", "Body")
        self.set_active_body(body)
        sketches = self.make_three_sketches(body)
        loft = body.newObject("PartDesign::AdditiveLoft", "Loft")
        loft.Profile = sketches[0]
        loft.Sections = [sketches[1]]
        cyl = body.newObject("PartDesign::AdditiveCylinder", "Cylinder")
        cyl.Placement.Base.z = 30
        self.doc.recompute()
        self.assertFalse(loft.ViewObject.Visibility)
        FreeCADGui.ActiveDocument.setEdit(loft.Name)
        self.flush(150)
        loft.Sections = [sketches[1], sketches[2]]
        FreeCADGui.Control.activeTaskDialog().accept()
        self.flush(150)
        self.assertFalse(loft.ViewObject.isVisible(), "Loft stays shown next to the Tip")
        self.assertTrue(cyl.ViewObject.Visibility)

    # PIT-P0575, PIT-P0578
    def test_sub_shape_binder_view_provider_type(self):
        box = self.doc.addObject("Part::Box", "Box")
        binder = self.doc.addObject("PartDesign::SubShapeBinder", "Binder")
        binder.Support = [(box, "")]
        self.doc.recompute()
        self.assertEqual(binder.ViewObject.TypeId, "PartDesignGui::ViewProviderSubShapeBinder")

    # PIT-P0577
    def test_shape_binder_face_highlight_has_one_colour_per_face(self):
        box = self.doc.addObject("Part::Box", "Box")
        body = self.doc.addObject("PartDesign::Body", "Body")
        self.set_active_body(body)
        binder = body.newObject("PartDesign::ShapeBinder", "ShapeBinder")
        binder.Support = [(box, ["Face1"])]
        self.doc.recompute()
        FreeCADGui.ActiveDocument.setEdit(binder.Name)
        self.flush(150)
        FreeCADGui.getMainWindow().findChild(QtGui.QToolButton, "buttonRefAdd").click()
        self.flush(100)
        self.assertEqual(len(box.ViewObject.ShapeAppearance), 6)
        self.assertEqual(len(box.ViewObject.LineColorArray), 12)

    # GH-31527
    def test_hole_head_depth_tooltip_names_the_cone_tip(self):
        body, sketch, pad = self.make_padded_body()
        self.set_active_body(body)
        hole_sketch = body.newObject("Sketcher::SketchObject", "HoleSketch")
        hole_sketch.Placement.Base.z = 5
        hole_sketch.addGeometry(Part.Circle(FreeCAD.Vector(5, 5, 0), FreeCAD.Vector(0, 0, 1), 1))
        hole = body.newObject("PartDesign::Hole", "Hole")
        hole.Profile = hole_sketch
        self.doc.recompute()
        FreeCADGui.ActiveDocument.setEdit(hole.Name)
        self.flush(150)
        spin = FreeCADGui.getMainWindow().findChild(QtGui.QWidget, "HoleCutDepth")
        self.assertIsNotNone(spin)
        self.assertIn("theoretical tip", spin.toolTip())

    # GH-34055
    def test_dress_up_on_a_non_tip_feature_warns(self):
        body = self.doc.addObject("PartDesign::Body", "Body")
        self.set_active_body(body)
        box = body.newObject("PartDesign::AdditiveBox", "Box")
        cyl = body.newObject("PartDesign::AdditiveCylinder", "Cylinder")
        cyl.Placement.Base.z = 10
        self.doc.recompute()
        self.assertEqual(body.Tip, cyl)
        report = FreeCADGui.getMainWindow().findChild(QtGui.QTextEdit, "Report view")
        before = report.toPlainText()
        FreeCADGui.Selection.clearSelection()
        FreeCADGui.Selection.addSelection(self.doc.Name, box.Name, "Edge1")
        FreeCADGui.runCommand("PartDesign_Fillet")
        self.flush(150)
        self.assertIn("are not in this result", report.toPlainText()[len(before) :])

    # PIT-P0624
    def test_draft_angle_change_ends_reference_selection(self):
        body, _, pad = self.make_padded_body()
        self.set_active_body(body)
        draft = body.newObject("PartDesign::Draft", "Draft")
        draft.Base = (pad, ["Face1"])
        draft.Angle = 2
        self.doc.recompute()
        FreeCADGui.ActiveDocument.setEdit(draft.Name)
        self.flush(150)
        mw = FreeCADGui.getMainWindow()
        button = mw.findChild(QtGui.QToolButton, "buttonPlane")
        button.click()
        self.flush(50)
        self.assertTrue(button.isChecked())
        mw.findChild(QtGui.QWidget, "draftAngle").setProperty("rawValue", 3.0)
        self.flush(100)
        self.assertAlmostEqual(draft.Angle.Value, 3.0)
        self.assertFalse(button.isChecked(), "Reference selection stayed on")

    # GH-16025
    def test_boolean_refuses_a_link_as_tool(self):
        body = self.doc.addObject("PartDesign::Body", "Body")
        tool = self.doc.addObject("PartDesign::Body", "Tool")
        tool.newObject("PartDesign::AdditiveBox", "ToolBox")
        link = self.doc.addObject("App::Link", "Link")
        link.LinkedObject = tool
        self.set_active_body(body)
        body.newObject("PartDesign::AdditiveCylinder", "Cylinder")
        boolean = body.newObject("PartDesign::Boolean", "Boolean")
        self.doc.recompute()
        FreeCADGui.ActiveDocument.setEdit(boolean.Name)
        self.flush(150)
        FreeCADGui.getMainWindow().findChild(QtGui.QToolButton, "buttonBodyAdd").click()
        self.flush(50)
        FreeCADGui.Selection.addSelection(link)
        self.flush(100)
        self.assertNotIn(link, boolean.Group)

    # PIT-P0590
    def test_gear_script_reports_generation_errors(self):
        from Scripts import Gear

        self.addCleanup(Gear.dialog.close)
        Gear.l1.setText("not a number")
        Gear.proceed()
        self.flush(50)
        self.assertIsNone(QtGui.QApplication.overrideCursor(), "Wait cursor left on")

        def failing_compute():
            QtGui.QApplication.setOverrideCursor(QtCore.Qt.WaitCursor)
            raise RuntimeError("gear test failure")

        compute = Gear.compute
        Gear.compute = failing_compute
        self.addCleanup(setattr, Gear, "compute", compute)
        report = FreeCADGui.getMainWindow().findChild(QtGui.QTextEdit, "Report view")
        before = report.toPlainText()
        Gear.proceed()
        self.flush(50)
        self.assertIn("gear test failure", report.toPlainText()[len(before) :])
        self.assertIsNone(QtGui.QApplication.overrideCursor())

    # PIT-P0554
    def test_cancelling_an_existing_sprocket_edit_keeps_it(self):
        import SprocketFeature

        body = self.doc.addObject("PartDesign::Body", "Body")
        self.set_active_body(body)
        sprocket = SprocketFeature.makeSprocket("Sprocket")
        self.doc.recompute()
        FreeCADGui.ActiveDocument.setEdit(sprocket.Name, 1)
        self.flush(150)
        FreeCADGui.Control.activeTaskDialog().reject()
        self.flush(100)
        self.assertIsNotNone(self.doc.getObject("Sprocket"), "Cancel deleted an existing sprocket")

    # PIT-P0569
    def test_migrate_relinks_link_sub_list_properties_to_the_body(self):
        sketch = self.doc.addObject("Sketcher::SketchObject", "Sketch")
        points = [(0, 0), (10, 0), (10, 10), (0, 10)]
        for i, start in enumerate(points):
            end = points[(i + 1) % 4]
            sketch.addGeometry(Part.LineSegment(FreeCAD.Vector(*start, 0), FreeCAD.Vector(*end, 0)))
        pad = self.doc.addObject("PartDesign::Pad", "Pad")  # legacy feature outside any body
        pad.Profile = sketch
        user = self.doc.addObject("App::FeaturePython", "User")
        user.addProperty("App::PropertyLinkSubList", "Refs")
        user.Refs = [(pad, ["Face1"])]
        self.doc.recompute()
        FreeCADGui.runCommand("PartDesign_Migrate")
        self.flush(100)
        bodies = [o for o in self.doc.Objects if o.isDerivedFrom("PartDesign::Body")]
        self.assertEqual(len(bodies), 1, "migration made no body")
        self.assertEqual(user.Refs[0][0], bodies[0])
