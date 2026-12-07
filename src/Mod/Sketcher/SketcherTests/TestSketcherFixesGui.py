# SPDX-License-Identifier: LGPL-2.1-or-later

import os
import tempfile

import FreeCAD
import Part
import Sketcher
import SketcherGui
from PySide import QtCore, QtGui

from SketcherTests.GuiTestCase import FreeCADGui, SketcherGuiTestCase


class TestSketcherFixesGui(SketcherGuiTestCase):
    """Window tests for Sketcher GUI fixes (commands, dialogs and view provider)."""

    def setUp(self):
        super().setUp()
        params = FreeCAD.ParamGet("User parameter:BaseApp/Preferences/NotificationArea")
        previous = params.GetBool("NonIntrusiveNotificationsEnabled", True)
        self.addCleanup(params.SetBool, "NonIntrusiveNotificationsEnabled", previous)
        params.SetBool("NonIntrusiveNotificationsEnabled", True)
        self.doc = FreeCAD.newDocument("SketcherFixesGui")
        self.sketch = self.doc.addObject("Sketcher::SketchObject", "Sketch")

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
            except Exception as exc:  # reported after the dialog has closed
                state["error"] = exc
                dialog.reject()

        timer.timeout.connect(poll)
        timer.start()
        QtCore.QTimer.singleShot(timeout_ms, timer.stop)
        trigger()
        timer.stop()
        self.flush_gui(50)
        if state["error"] is not None:
            raise state["error"]
        self.assertIsNotNone(state["seen"], "Expected a modal dialog")
        return state["seen"]

    def add_square(self):
        points = [(0, 0), (10, 0), (10, 10), (0, 10)]
        for i, start in enumerate(points):
            end = points[(i + 1) % 4]
            self.sketch.addGeometry(
                Part.LineSegment(FreeCAD.Vector(*start, 0), FreeCAD.Vector(*end, 0)), False
            )

    # GH-34015
    def test_entering_edit_does_not_mark_document_modified(self):
        self.add_square()
        self.doc.recompute()
        path = os.path.join(tempfile.mkdtemp(), "edit_modified.FCStd")
        self.doc.saveAs(path)
        gui_doc = FreeCADGui.getDocument(self.doc.Name)
        self.flush_gui(50)
        gui_doc.Modified = False
        self.assertFalse(gui_doc.Modified)
        gui_doc.setEdit(self.sketch.Name)
        self.flush_gui(100)
        self.assertFalse(gui_doc.Modified, "Opening the sketch alone modified the document")
        gui_doc.resetEdit()
        self.flush_gui(50)

    READ_ONLY = 24  # App::Property::PropReadOnly, the static Prop_ReadOnly flag

    # GH-12606, GH-12605
    def test_edit_display_switches_are_editable(self):
        vo = self.sketch.ViewObject
        for name in (
            "HideDependent",
            "ShowLinks",
            "ShowSupport",
            "RestoreCamera",
            "ForceOrtho",
            "SectionView",
        ):
            self.assertNotIn(self.READ_ONLY, vo.getPropertyStatus(name), name)
        vo.ShowLinks = False
        self.assertFalse(vo.ShowLinks)
        for name in ("TempoVis", "EditingWorkbench"):
            self.assertIn(self.READ_ONLY, vo.getPropertyStatus(name), name)

    # PIT-P0638, PIT-P0639
    def test_hexagon_profile_command_commits_its_transaction(self):
        FreeCADGui.activateWorkbench("SketcherWorkbench")
        self.assertIn("Sketcher_ProfilesHexagon1", FreeCADGui.listCommands())
        self.doc.recompute()
        FreeCADGui.ActiveDocument.setEdit(self.sketch.Name)
        self.flush_gui(100)
        FreeCADGui.runCommand("Sketcher_ProfilesHexagon1")
        self.flush_gui(100)
        self.assertEqual(self.sketch.GeometryCount, 6)
        self.assertFalse(self.doc.HasPendingTransaction, "Hexagon left its transaction open")
        self.assertIn("Create hexagon profile", self.doc.UndoNames)

    # PIT-P0678
    def test_mirror_sketch_keeps_axis_references(self):
        line = self.sketch.addGeometry(
            Part.LineSegment(FreeCAD.Vector(2, 1, 0), FreeCAD.Vector(8, 1, 0)), False
        )
        self.sketch.addConstraint(Sketcher.Constraint("Horizontal", line))
        self.sketch.addConstraint(Sketcher.Constraint("PointOnObject", line, 1, -2))
        self.doc.recompute()
        FreeCADGui.Selection.clearSelection()
        FreeCADGui.Selection.addSelection(self.sketch)

        def choose_x_axis(dialog):
            dialog.findChild(QtGui.QRadioButton, "XAxisRadioButton").setChecked(True)
            dialog.accept()

        self.run_with_modal(lambda: FreeCADGui.runCommand("Sketcher_MirrorSketch"), choose_x_axis)
        mirrored = [o for o in self.doc.Objects if o.Name.startswith("MirroredSketch")]
        self.assertEqual(len(mirrored), 1)
        self.assertEqual(mirrored[0].GeometryCount, 1)
        refs = [(c.Type, c.First, c.Second, c.Third) for c in mirrored[0].Constraints]
        self.assertIn(("Horizontal", 0, -2000, -2000), refs)
        for _, *ids in refs:
            for geo_id in ids:
                self.assertTrue(geo_id >= 0 or geo_id in (-1, -2, -2000), refs)

    # PIT-P0670
    def test_fix_degenerated_disables_its_own_button(self):
        self.add_square()
        self.sketch.addGeometry(
            Part.LineSegment(FreeCAD.Vector(20, 0, 0), FreeCAD.Vector(20 + 1e-9, 0, 0)), False
        )
        self.doc.recompute()
        FreeCADGui.Selection.clearSelection()
        FreeCADGui.Selection.addSelection(self.sketch)
        FreeCADGui.runCommand("Sketcher_ValidateSketch")
        self.flush_gui(100)
        panel = FreeCADGui.Control.activeDialog() and FreeCADGui.getMainWindow().findChild(
            QtGui.QPushButton, "fixDegenerated"
        )
        self.assertIsNotNone(panel, "Validation task panel did not open")
        mw = FreeCADGui.getMainWindow()
        mw.findChild(QtGui.QPushButton, "findDegenerated").click()
        self.flush_gui(50)
        fix = mw.findChild(QtGui.QPushButton, "fixDegenerated")
        self.assertTrue(fix.isEnabled())
        fix.click()
        self.flush_gui(50)
        self.assertEqual(self.sketch.GeometryCount, 4)
        self.assertFalse(fix.isEnabled(), "Fix button stays enabled after fixing")
        FreeCADGui.Control.closeDialog()
        self.flush_gui(50)

    # PIT-P0670
    def test_failing_degenerated_fix_is_reported_not_fatal(self):
        self.add_square()
        self.sketch.addGeometry(
            Part.LineSegment(FreeCAD.Vector(20, 0, 0), FreeCAD.Vector(20 + 1e-9, 0, 0)), False
        )
        self.doc.recompute()
        FreeCADGui.Selection.clearSelection()
        FreeCADGui.Selection.addSelection(self.sketch)
        FreeCADGui.runCommand("Sketcher_ValidateSketch")
        self.flush_gui(100)
        self.addCleanup(FreeCADGui.Control.closeDialog)
        mw = FreeCADGui.getMainWindow()
        mw.findChild(QtGui.QPushButton, "findDegenerated").click()
        self.flush_gui(50)
        fix = mw.findChild(QtGui.QPushButton, "fixDegenerated")
        undo_count = self.doc.UndoCount
        original = FreeCAD.getDocument

        def failing(name):
            # raises the C++ Base::RuntimeError the intermittent abort reported
            FreeCAD.setActiveDocument("NoSuchDocument_P0670")

        FreeCAD.getDocument = failing
        try:
            fix.click()
        finally:
            FreeCAD.getDocument = original
        self.flush_gui(50)
        self.assertEqual(self.sketch.GeometryCount, 5)
        self.assertTrue(fix.isEnabled(), "A failed fix must leave the button enabled")
        self.assertEqual(
            self.doc.UndoCount, undo_count, "A failed fix must not leave a transaction"
        )

    def set_param_bool(self, path, name, value):
        group = FreeCAD.ParamGet(path)
        previous = group.GetBool(name, False)
        self.addCleanup(group.SetBool, name, previous)
        group.SetBool(name, value)

    # PIT-P0669
    def test_unchecking_redundant_size_multiplier_turns_it_off(self):
        import re

        prefs = "User parameter:BaseApp/Preferences/Mod/Sketcher"
        self.set_param_bool(prefs, "ShowSolverAdvancedWidget", True)
        self.addCleanup(FreeCAD.ParamGet(prefs).RemGroup, "SolverAdvanced")
        self.set_param_bool("User parameter:BaseApp/Preferences/OutputWindow", "checkLogging", True)
        # a redundant horizontal constraint makes the solver run its redundant pass
        line = self.sketch.addGeometry(
            Part.LineSegment(FreeCAD.Vector(0, 0, 0), FreeCAD.Vector(10, 0, 0)), False
        )
        self.sketch.addConstraint(Sketcher.Constraint("Horizontal", line))
        self.sketch.addConstraint(Sketcher.Constraint("Horizontal", line))
        self.doc.recompute()
        FreeCADGui.ActiveDocument.setEdit(self.sketch.Name)
        self.flush_gui(150)
        mw = FreeCADGui.getMainWindow()
        box = mw.findChild(QtGui.QCheckBox, "checkBoxRedundantSketchSizeMultiplier")
        self.assertIsNotNone(box, "Advanced solver panel not shown")
        mw.findChild(QtGui.QSpinBox, "spinBoxMaxIter").setValue(100)
        mw.findChild(QtGui.QCheckBox, "checkBoxSketchSizeMultiplier").setChecked(False)
        mw.findChild(QtGui.QSpinBox, "spinBoxRedundantSolverMaxIterations").setValue(37)
        mw.findChild(QtGui.QComboBox, "comboBoxDebugMode").setCurrentIndex(2)
        report = mw.findChild(QtGui.QTextEdit, "Report view")

        def logged_max_iterations():
            report.clear()
            self.sketch.solve()
            self.flush_gui(100)
            return set(re.findall(r"maxIter: (\d+)", report.toPlainText()))

        box.setChecked(True)
        self.assertNotIn("37", logged_max_iterations(), "Checked: 37 times the sketch size")
        box.setChecked(False)
        self.assertEqual(logged_max_iterations(), {"37"})

    def edit_in_top_view(self):
        self.doc.recompute()
        FreeCADGui.ActiveDocument.setEdit(self.sketch.Name)
        self.flush_gui(150)
        self.view = FreeCADGui.ActiveDocument.ActiveView
        self.view.viewTop()
        self.view.setCameraType("Orthographic")
        self.view.fitAll()
        self.flush_gui(100)
        self.viewport = self.view.graphicsView().viewport()

    def world_pos(self, point):
        return self.viewport_to_qpoint(self.view, self.viewport, self.view.getPointOnScreen(point))

    def click_world(self, point):
        pos = self.world_pos(point)
        self.move(self.viewport, pos)
        self.click(self.viewport, pos)

    # PIT-P0683
    def test_split_at_a_preselected_knot_splits_the_spline(self):
        V = FreeCAD.Vector
        # lines first: a vertex index then differs from the geometry id of the same knot
        for i in range(4):
            self.sketch.addGeometry(Part.LineSegment(V(0, 60 + i, 0), V(5, 60 + i, 0)), False)
        poles = [V(x, y, 0) for x, y in ((0, 0), (10, 20), (20, -20), (30, 20), (40, -20), (50, 0))]
        spline = Part.BSplineCurve()
        spline.buildFromPolesMultsKnots(poles, [4, 1, 1, 4], [0, 1, 2, 3], False, 3)
        spline_id = self.sketch.addGeometry(spline, False)
        self.sketch.exposeInternalGeometry(spline_id)
        knot = spline.value(1.0)
        self.edit_in_top_view()
        FreeCADGui.runCommand("Sketcher_Split")
        self.flush_gui(100)
        pos = self.world_pos(knot)
        self.move(self.viewport, pos)
        hovered = FreeCADGui.Selection.getPreselection().SubElementNames
        self.assertTrue(hovered and hovered[0].startswith("Vertex"), hovered)
        self.click(self.viewport, pos)
        self.flush_gui(100)
        self.key_click(self.viewport, QtCore.Qt.Key_Escape)
        splines = [g for g in self.sketch.Geometry if isinstance(g, Part.BSplineCurve)]
        self.assertEqual(len(splines), 2, "the spline was not split at the knot")

    # PIT-P0679
    def test_dimension_tool_deselects_the_clicked_line(self):
        V = FreeCAD.Vector
        self.sketch.addGeometry(Part.LineSegment(V(0, 0, 0), V(20, 0, 0)), False)
        self.sketch.addGeometry(Part.LineSegment(V(30, 5, 0), V(30, 25, 0)), False)
        self.set_param_bool(
            "User parameter:BaseApp/Preferences/Mod/Sketcher",
            "ShowDialogOnDistanceConstraint",
            False,
        )
        self.edit_in_top_view()
        FreeCADGui.runCommand("Sketcher_Dimension")
        self.flush_gui(100)
        self.click_world(V(10, 0, 0))
        self.click_world(V(30, 15, 0))
        self.click_world(V(10, 0, 0))
        self.click_world(V(45, 40, 0))
        self.flush_gui(100)
        self.key_click(self.viewport, QtCore.Qt.Key_Escape)
        dimensions = [
            c
            for c in self.sketch.Constraints
            if c.Type in ("Distance", "Angle", "DistanceX", "DistanceY")
        ]
        self.assertEqual(len(dimensions), 1, [(c.Type, c.First, c.Second) for c in dimensions])
        self.assertEqual(dimensions[0].First, 1, "the dimension is on the deselected line")

    def find_icon_position(self, name, around, span=120, step=3):
        """Qt viewport position where the constraint icon of `name` is preselected, nearest to `around`."""
        scale = self.viewport.devicePixelRatioF()
        height = self.view.getSize()[1]
        best = None
        for dy in range(-span, span + 1, step):
            for dx in range(-span, span + 1, step):
                qt = QtCore.QPoint(around.x() + dx, around.y() + dy)
                coin = (int(qt.x() * scale), int(height - 1 - qt.y() * scale))
                info = SketcherGui.getActiveSketchPreselection(coin)
                if info and name in info.get("SubElementNames", []):
                    dist = dx * dx + dy * dy
                    if best is None or dist < best[0]:
                        best = (dist, qt)
        return None if best is None else best[1]

    # GH-31412
    def test_drag_released_over_an_icon_on_an_xz_sketch_keeps_the_height(self):
        V = FreeCAD.Vector
        self.sketch.Placement = FreeCAD.Placement(V(), FreeCAD.Rotation(V(1, 0, 0), 90))
        fixed = self.sketch.addGeometry(Part.LineSegment(V(20, 10, 0), V(20, 50, 0)), False)
        self.sketch.addConstraint(Sketcher.Constraint("Vertical", fixed))
        free = self.sketch.addGeometry(Part.LineSegment(V(-20, 0, 0), V(-20, 20, 0)), False)
        self.doc.recompute()
        FreeCADGui.ActiveDocument.setEdit(self.sketch.Name)
        self.flush_gui(150)
        self.view = FreeCADGui.ActiveDocument.ActiveView
        self.view.setCameraType("Orthographic")
        self.view.fitAll()
        self.flush_gui(100)
        self.viewport = self.view.graphicsView().viewport()
        place = self.sketch.Placement
        icon = self.find_icon_position(
            "Constraint1", self.world_pos(place.multVec(V(20, 30, 0))), span=90, step=2
        )
        self.assertIsNotNone(icon, "the Vertical icon cannot be preselected")
        # the point picked on an icon is global: the sketch plane is y = 0, the icon is at 30 mm
        scale = self.viewport.devicePixelRatioF()
        coin = (int(icon.x() * scale), int(self.view.getSize()[1] - 1 - icon.y() * scale))
        picked = SketcherGui.getActiveSketchPreselection(coin)["PickedPoints"][0]
        self.assertAlmostEqual(
            picked[1], 0, delta=0.1, msg="icon picked point %s is not global" % (picked,)
        )
        self.assertAlmostEqual(picked[2], 30, delta=2)
        # drag the free line by its middle and release the drag on the icon of the other line
        self.drag_between(self.world_pos(place.multVec(V(-20, 10, 0))), icon)
        moved = self.sketch.Geometry[free]
        # the grabbed point ends at the icon, 40 mm to the right and about 20 mm up
        self.assertGreater(moved.StartPoint.x, 10, "the line was not dragged")
        self.assertAlmostEqual(moved.StartPoint.y, 20, delta=2, msg="the line snapped to the axis")

    # GH-34161
    def test_rotate_copies_with_equal_get_one_equal_each(self):
        V = FreeCAD.Vector
        circle = self.sketch.addGeometry(Part.Circle(V(20, 10, 0), V(0, 0, 1), 3), False)
        self.sketch.addConstraint(Sketcher.Constraint("Radius", circle, 3))
        # dimensions from the circle centre to the sketch origin (the second element is external)
        self.sketch.addConstraint(Sketcher.Constraint("DistanceX", circle, 3, -1, 1, -20))
        self.sketch.addConstraint(Sketcher.Constraint("DistanceY", circle, 3, -1, 1, -10))
        self.edit_in_top_view()
        FreeCADGui.Selection.clearSelection()
        FreeCADGui.Selection.addSelection(self.sketch, "Edge1")
        FreeCADGui.runCommand("Sketcher_Rotate")
        self.flush_gui(150)
        mw = FreeCADGui.getMainWindow()
        mw.findChild(QtGui.QCheckBox, "checkBoxTS1").setChecked(True)
        copies = mw.findChild(QtGui.QAbstractSpinBox, "parameterOne")
        copies.setProperty("rawValue", 4)  # number of elements, the original included
        self.flush_gui(50)
        for point in (V(0, 0, 0), V(30, 0, 0), V(0, 30, 0)):
            self.click_world(point)
        self.flush_gui(150)
        self.key_click(self.viewport, QtCore.Qt.Key_Escape)
        circles = [g for g in self.sketch.Geometry if isinstance(g, Part.Circle)]
        self.assertEqual(len(circles), 4)
        equals = [c for c in self.sketch.Constraints if c.Type == "Equal"]
        self.assertEqual(len(equals), 3, [(c.First, c.Second) for c in equals])

    # GH-32374
    def test_rotate_copy_keeps_the_text_constraint(self):
        V = FreeCAD.Vector
        line = self.sketch.addGeometry(Part.LineSegment(V(10, 5, 0), V(30, 5, 0)), True)
        self.sketch.addConstraint(Sketcher.Constraint("Text", [line, 0], "A", "", True))
        self.edit_in_top_view()
        FreeCADGui.Selection.clearSelection()
        FreeCADGui.Selection.addSelection(self.sketch, "Edge1")
        FreeCADGui.runCommand("Sketcher_Rotate")
        self.flush_gui(150)
        copies = FreeCADGui.getMainWindow().findChild(QtGui.QAbstractSpinBox, "parameterOne")
        copies.setProperty("rawValue", 2)
        self.flush_gui(50)
        for point in (V(0, 0, 0), V(30, 0, 0), V(0, 30, 0)):
            self.click_world(point)
        self.flush_gui(150)
        self.key_click(self.viewport, QtCore.Qt.Key_Escape)
        self.assertEqual(self.sketch.GeometryCount, 2, "no copy made")
        texts = [c for c in self.sketch.Constraints if c.Type == "Text"]
        self.assertEqual(len(texts), 2, "the copy lost its text constraint")

    def open_text_dialog(self, handler):
        line = self.sketch.addGeometry(
            Part.LineSegment(FreeCAD.Vector(0, 0, 0), FreeCAD.Vector(20, 0, 0)), True
        )
        self.sketch.addConstraint(Sketcher.Constraint("Text", [line, 0], "Hello", "", True))
        self.doc.recompute()
        FreeCADGui.ActiveDocument.setEdit(self.sketch.Name)
        self.flush_gui(150)
        widget = FreeCADGui.getMainWindow().findChild(QtGui.QListWidget, "listWidgetConstraints")
        self.assertIsNotNone(widget)
        item = None
        for row in range(widget.count()):
            if "Hello" in widget.item(row).text() or widget.count() == 1:
                item = widget.item(row)
        self.assertIsNotNone(item, "Text constraint not listed")
        return self.run_with_modal(lambda: widget.itemActivated.emit(item), handler)

    # GH-33352
    def test_edit_text_dialog_preselects_the_text(self):
        seen = {}

        def inspect(dialog):
            edit = dialog.findChild(QtGui.QLineEdit, "lineEdit_text")
            seen["text"] = edit.text()
            seen["selected"] = edit.selectedText()
            seen["focus"] = dialog.focusWidget() is edit
            dialog.reject()

        self.open_text_dialog(inspect)
        self.assertEqual(seen["text"], "Hello")
        self.assertEqual(seen["selected"], "Hello")
        self.assertTrue(seen["focus"])

    # GH-34844
    def test_edit_text_dialog_font_list_shows_family_and_keeps_file_key(self):
        seen = {}

        def inspect(dialog):
            combo = dialog.findChild(QtGui.QComboBox, "comboBox_font")
            seen["items"] = [(combo.itemText(i), combo.itemData(i)) for i in range(combo.count())]
            dialog.reject()

        self.open_text_dialog(inspect)
        self.assertTrue(seen["items"], "No fonts listed")
        for label, key in seen["items"]:
            self.assertTrue(key, label)
            self.assertNotIn(".", key)
        self.assertTrue(any(label != key for label, key in seen["items"]))

    # PIT-P0666
    def test_regular_polygon_dialog_tooltip(self):
        self.doc.recompute()
        FreeCADGui.ActiveDocument.setEdit(self.sketch.Name)
        self.flush_gui(150)
        seen = {}

        def inspect(dialog):
            spin = dialog.findChild(QtGui.QSpinBox, "sidesQuantitySpinBox")
            seen["tip"] = spin.toolTip()
            dialog.reject()

        self.run_with_modal(lambda: FreeCADGui.runCommand("Sketcher_CreateRegularPolygon"), inspect)
        self.assertIn("sides", seen["tip"])
        self.assertNotIn("columns", seen["tip"])

    # GH-34415
    def test_cancelled_constraint_tool_removes_its_external_geometry(self):
        box = self.doc.addObject("Part::Box", "Box")
        box.Placement.Base = FreeCAD.Vector(20, 20, 0)
        self.doc.recompute()
        FreeCADGui.ActiveDocument.setEdit(self.sketch.Name)
        self.flush_gui(150)
        # Perpendicular needs a second pick, so one external edge leaves the tool waiting
        FreeCADGui.runCommand("Sketcher_ConstrainPerpendicular")
        self.flush_gui(100)
        FreeCADGui.Selection.addSelection(self.doc.Name, box.Name, "Edge1")
        self.flush_gui(100)
        self.assertEqual(len(self.sketch.ExternalGeometry), 1, "The pick made no external edge")
        viewport = FreeCADGui.ActiveDocument.ActiveView.graphicsView().viewport()
        self.key_click(viewport, QtCore.Qt.Key_Escape)
        self.flush_gui(100)
        self.assertEqual(len(self.sketch.ExternalGeometry), 0)
        self.assertEqual(len(self.sketch.Constraints), 0)
        self.assertTrue(FreeCADGui.ActiveDocument.getInEdit() is not None)

    def screen_point(self, view, viewport, x, y):
        return self.viewport_to_qpoint(
            view, viewport, view.getPointOnScreen(FreeCAD.Vector(x, y, 0))
        )

    # GH-21334, GH-30707
    def test_existing_redundancy_keeps_auto_constraints_of_new_line(self):
        line = self.sketch.addGeometry(
            Part.LineSegment(FreeCAD.Vector(0, 0, 0), FreeCAD.Vector(10, 0, 0)), False
        )
        self.sketch.addConstraint(Sketcher.Constraint("Horizontal", line))
        self.sketch.addConstraint(Sketcher.Constraint("Horizontal", line))
        self.doc.recompute()
        FreeCADGui.ActiveDocument.setEdit(self.sketch.Name)
        self.flush_gui(150)
        view = FreeCADGui.ActiveDocument.ActiveView
        view.viewTop()
        view.fitAll()
        self.flush_gui(150)
        viewport = view.graphicsView().viewport()
        FreeCADGui.runCommand("Sketcher_CreateLine")
        self.flush_gui(150)
        start = self.screen_point(view, viewport, 10, 0)
        end = self.screen_point(view, viewport, 14, 6)
        self.move(viewport, start)
        self.move(viewport, start)
        self.click(viewport, start)
        self.move(viewport, end)
        self.click(viewport, end)
        self.flush_gui(150)
        self.assertEqual(self.sketch.GeometryCount, 2)
        coincident = [
            {(c.First, c.FirstPos), (c.Second, c.SecondPos)}
            for c in self.sketch.Constraints
            if c.Type == "Coincident"
        ]
        self.assertIn({(0, 2), (1, 1)}, coincident)

    # GH-28276
    def test_group_refuses_text_and_groups(self):
        for y in (0, 5, 10, 15):
            self.sketch.addGeometry(
                Part.LineSegment(FreeCAD.Vector(0, y, 0), FreeCAD.Vector(10, y, 0)), True
            )
        self.sketch.addConstraint(Sketcher.Constraint("Text", [0, 0], "A", "", True))
        self.sketch.addConstraint(Sketcher.Constraint("Text", [1, 0], "B", "", True))
        self.doc.recompute()
        FreeCADGui.ActiveDocument.setEdit(self.sketch.Name)
        self.flush_gui(150)
        count = len(self.sketch.Constraints)

        def group(subs):
            FreeCADGui.Selection.clearSelection()
            for sub in subs:
                FreeCADGui.Selection.addSelection(self.doc.Name, self.sketch.Name, sub)
            FreeCADGui.runCommand("Sketcher_ConstrainGroup")
            self.flush_gui(100)

        group(["Edge1", "Edge2"])
        self.assertEqual(len(self.sketch.Constraints), count, "Grouped two texts")
        group(["Edge3", "Edge4"])
        self.assertEqual(len(self.sketch.Constraints), count + 1)
        self.assertEqual(self.sketch.Constraints[-1].Type, "Group")
        group(["Edge3", "Edge1"])
        self.assertEqual(len(self.sketch.Constraints), count + 1, "Nested a group")

    # GH-17864
    def test_refused_datum_edit_leaves_no_open_transaction(self):
        line = self.sketch.addGeometry(
            Part.LineSegment(FreeCAD.Vector(0, 0, 0), FreeCAD.Vector(10, 0, 0)), False
        )
        self.sketch.addConstraint(Sketcher.Constraint("DistanceX", line, 1, line, 2, 10.0))
        self.sketch.addConstraint(Sketcher.Constraint("DistanceX", line, 1, line, 2, 12.0))
        self.doc.recompute()
        FreeCADGui.ActiveDocument.setEdit(self.sketch.Name)
        self.flush_gui(150)
        widget = FreeCADGui.getMainWindow().findChild(QtGui.QListWidget, "listWidgetConstraints")
        self.assertGreater(widget.count(), 0)
        widget.itemActivated.emit(widget.item(0))
        self.flush_gui(100)
        self.assertIsNone(QtGui.QApplication.activeModalWidget(), "Datum dialog opened")
        self.assertFalse(self.doc.HasPendingTransaction, "Refused edit left its transaction open")

    # GH-32248
    def test_double_click_wire_selection_keeps_one_kind(self):
        self.add_square()
        self.sketch.addGeometry(
            Part.LineSegment(FreeCAD.Vector(0, 0, 0), FreeCAD.Vector(-6, -6, 0)), True
        )
        self.doc.recompute()
        FreeCADGui.ActiveDocument.setEdit(self.sketch.Name)
        self.flush_gui(150)
        view = FreeCADGui.ActiveDocument.ActiveView
        view.viewTop()
        view.fitAll()
        self.flush_gui(150)
        viewport = view.graphicsView().viewport()

        def double_click_at(x, y):
            FreeCADGui.Selection.clearSelection()
            self.flush_gui(50)
            point = self.screen_point(view, viewport, x, y)
            self.move(viewport, point)
            self.move(viewport, point)
            self.click(viewport, point)
            self.click(viewport, point)
            self.flush_gui(100)
            return sorted(FreeCADGui.Selection.getSelectionEx()[0].SubElementNames)

        self.assertEqual(double_click_at(5, 0), ["Edge1", "Edge2", "Edge3", "Edge4"])
        self.assertEqual(double_click_at(-3, -3), ["Edge5"])

    # GH-32362
    def test_pasted_elements_are_selected(self):
        self.sketch.addGeometry(
            Part.LineSegment(FreeCAD.Vector(0, 0, 0), FreeCAD.Vector(10, 0, 0)), False
        )
        self.sketch.addGeometry(Part.Point(FreeCAD.Vector(5, 5, 0)), False)
        self.doc.recompute()
        FreeCADGui.ActiveDocument.setEdit(self.sketch.Name)
        self.flush_gui(150)
        FreeCADGui.Selection.clearSelection()
        FreeCADGui.Selection.addSelection(self.doc.Name, self.sketch.Name, "Edge1")
        FreeCADGui.Selection.addSelection(self.doc.Name, self.sketch.Name, "Vertex3")
        FreeCADGui.runCommand("Sketcher_CopyClipboard")
        self.flush_gui(50)
        FreeCADGui.runCommand("Sketcher_Paste")
        self.flush_gui(100)
        self.assertEqual(self.sketch.GeometryCount, 4)
        selected = sorted(FreeCADGui.Selection.getSelectionEx()[0].SubElementNames)
        self.assertEqual(selected, ["Edge3", "Vertex6"])

    # GH-24934
    def test_range_selection_skips_rows_hidden_by_the_filter(self):
        try:
            from PySide6 import QtTest
        except ImportError:
            self.skipTest("QtTest is needed to send a shift-click")

        for y in (0, 5, 10):
            self.sketch.addGeometry(
                Part.LineSegment(FreeCAD.Vector(0, y, 0), FreeCAD.Vector(10, y, 0)), False
            )
        self.doc.recompute()
        FreeCADGui.ActiveDocument.setEdit(self.sketch.Name)
        self.flush_gui(150)
        widget = FreeCADGui.getMainWindow().findChild(QtGui.QListWidget, "listWidgetElements")
        self.assertIsNotNone(widget)
        self.assertEqual(widget.count(), 3)
        widget.item(1).setHidden(True)  # as the element filter does
        self.flush_gui(50)

        def click(row, modifier):
            rect = widget.visualItemRect(widget.item(row))
            QtTest.QTest.mouseClick(
                widget.viewport(), QtCore.Qt.LeftButton, modifier, rect.center()
            )
            self.flush_gui(100)

        click(0, QtCore.Qt.NoModifier)
        click(2, QtCore.Qt.ShiftModifier)
        selected = sorted(FreeCADGui.Selection.getSelectionEx()[0].SubElementNames)
        self.assertEqual(selected, ["Edge1", "Edge3"])

    # GH-33316
    def test_structure_toolbar_stays_available_in_edit_mode(self):
        FreeCADGui.activateWorkbench("SketcherWorkbench")
        self.doc.recompute()
        FreeCADGui.ActiveDocument.setEdit(self.sketch.Name)
        self.flush_gui(150)
        mw = FreeCADGui.getMainWindow()
        bars = [tb for tb in mw.findChildren(QtGui.QToolBar) if tb.objectName() == "Structure"]
        self.assertTrue(bars, "No Structure toolbar")
        self.assertFalse(bars[0].isHidden(), "Structure toolbar hidden while editing")

    # PIT-P0662
    def test_zero_snap_angle_draws_a_finite_line(self):
        import math

        try:
            from PySide6 import QtTest
        except ImportError:
            self.skipTest("QtTest is needed to hold Ctrl")
        params = FreeCAD.ParamGet("User parameter:BaseApp/Preferences/Mod/Sketcher/Snap")
        old = params.GetFloat("SnapAngle", 5.0)
        self.addCleanup(params.SetFloat, "SnapAngle", old)
        self.doc.recompute()
        FreeCADGui.ActiveDocument.setEdit(self.sketch.Name)
        self.flush_gui(150)
        view = FreeCADGui.ActiveDocument.ActiveView
        view.viewTop()
        view.setCameraType("Orthographic")
        self.flush_gui(100)
        viewport = view.graphicsView().viewport()
        ctrl = QtCore.Qt.ControlModifier

        def draw_with_ctrl(row):
            FreeCADGui.runCommand("Sketcher_CreateLine")
            self.flush_gui(150)
            y = viewport.height() * row // 4
            start = QtCore.QPoint(viewport.width() // 3, y)
            end = QtCore.QPoint(viewport.width() // 3 + 100, y - 30)
            self.move(viewport, start)
            self.click(viewport, start)
            QtTest.QTest.keyPress(viewport, QtCore.Qt.Key_Control, ctrl)
            QtTest.QTest.mouseMove(viewport, end)
            self.flush_gui(100)
            QtTest.QTest.mouseClick(viewport, QtCore.Qt.LeftButton, ctrl, end)
            QtTest.QTest.keyRelease(viewport, QtCore.Qt.Key_Control)
            self.flush_gui(150)
            self.key_click(viewport, QtCore.Qt.Key_Escape)
            line = self.sketch.Geometry[-1]
            return line, math.degrees(
                math.atan2(*reversed(tuple(line.EndPoint - line.StartPoint)[:2]))
            )

        # Ctrl snaps to the angle step: 45 degrees turns a ~17 degree line horizontal
        params.SetFloat("SnapAngle", 45.0)
        _, snapped = draw_with_ctrl(1)
        self.assertAlmostEqual(snapped % 45.0, 0.0, places=6)
        # a step of 0 means no snapping, not a division by zero
        params.SetFloat("SnapAngle", 0.0)
        line, free = draw_with_ctrl(3)
        for value in (line.StartPoint.x, line.StartPoint.y, line.EndPoint.x, line.EndPoint.y):
            self.assertTrue(math.isfinite(value), line)
        self.assertGreater(abs(free % 45.0), 1.0)

    # PIT-P0671
    def test_cursor_text_keeps_the_sign_of_negative_angles(self):
        from pivy import coin

        self.sketch.addGeometry(
            Part.LineSegment(FreeCAD.Vector(0, 0, 0), FreeCAD.Vector(10, 0, 0)), False
        )
        self.doc.recompute()
        FreeCADGui.ActiveDocument.setEdit(self.sketch.Name)
        self.flush_gui(150)
        view = FreeCADGui.ActiveDocument.ActiveView
        view.viewTop()
        view.fitAll()
        self.flush_gui(100)
        viewport = view.graphicsView().viewport()
        FreeCADGui.Selection.clearSelection()
        FreeCADGui.Selection.addSelection(self.doc.Name, self.sketch.Name, "Edge1")
        FreeCADGui.runCommand("Sketcher_Copy")
        self.flush_gui(150)
        # the copy tool measures from the line start; screen y grows downwards, so a point
        # below it has a negative angle
        start = self.screen_point(view, viewport, 0, 0)
        self.move(viewport, QtCore.QPoint(start.x() + 80, start.y() + 60))
        self.move(viewport, QtCore.QPoint(start.x() + 81, start.y() + 61))
        self.flush_gui(100)
        root = view.getViewer().getSoRenderManager().getSceneGraph()
        search = coin.SoSearchAction()
        search.setType(coin.SoText2.getClassTypeId())
        search.setInterest(coin.SoSearchAction.ALL)
        search.setSearchingAll(True)
        search.apply(root)
        texts = []
        for i in range(search.getPaths().getLength()):
            node = search.getPaths()[i].getTail()
            texts.extend(node.string[j].getString() for j in range(node.string.getNum()))
        texts = [t for t in texts if "°" in t]
        self.key_click(viewport, QtCore.Qt.Key_Escape)
        self.assertTrue(texts, "No angle shown at the cursor")
        self.assertTrue(any("-" in t.split(",")[-1] for t in texts), texts)

    # GH-34751
    def test_hidden_layer_geometry_is_not_preselected(self):
        for y in (0, 5):
            self.sketch.addGeometry(
                Part.LineSegment(FreeCAD.Vector(0, y, 0), FreeCAD.Vector(10, y, 0)), False
            )
        self.doc.recompute()
        FreeCADGui.ActiveDocument.setEdit(self.sketch.Name)
        self.flush_gui(150)
        # the visibility box at the left of the Edge1 row moves it to the hidden layer
        widget = FreeCADGui.getMainWindow().findChild(QtGui.QListWidget, "listWidgetElements")
        rect = widget.visualItemRect(widget.item(0))
        box = QtCore.QPoint(rect.left() + rect.height() // 2, rect.center().y())
        self.click(widget.viewport(), box)
        self.flush_gui(150)
        self.assertIn("Geometry Layer Change", self.doc.UndoNames)
        view = FreeCADGui.ActiveDocument.ActiveView
        view.viewTop()
        view.fitAll()
        self.flush_gui(150)
        viewport = view.graphicsView().viewport()

        def preselected_at(x, y):
            FreeCADGui.Selection.clearPreselection()
            point = self.screen_point(view, viewport, x, y)
            self.move(viewport, QtCore.QPoint(point.x() + 1, point.y()))
            self.move(viewport, point)
            return FreeCADGui.Selection.getPreselection().SubElementNames

        self.assertEqual(preselected_at(5, 5), ("Edge2",))
        self.assertNotIn("Edge1", preselected_at(5, 0))

    # PIT-P0681
    def test_polyline_auto_constraints_share_one_transaction(self):
        V = FreeCAD.Vector
        self.sketch.addGeometry(Part.LineSegment(V(40, -20, 0), V(40, 40, 0)), False)
        self.edit_in_top_view()
        FreeCADGui.runCommand("Sketcher_CreatePolylineLegacy")
        self.flush_gui(100)
        self.click_world(V(-20, 5, 0))
        # the end point lies on the first line, level with the start: PointOnObject and Horizontal
        self.click_world(V(40, 5, 0))
        self.flush_gui(100)
        self.key_click(self.viewport, QtCore.Qt.Key_Escape)
        self.key_click(self.viewport, QtCore.Qt.Key_Escape)
        kinds = sorted(c.Type for c in self.sketch.Constraints)
        self.assertEqual(kinds, ["Horizontal", "PointOnObject"], kinds)
        FreeCADGui.ActiveDocument.resetEdit()
        self.flush_gui(100)
        names = self.doc.UndoNames
        self.assertIn("Add Auto-Constraints", names)
        while self.doc.UndoNames[0] != "Add Auto-Constraints":
            self.doc.undo()
        self.doc.undo()
        kinds = sorted(c.Type for c in self.sketch.Constraints)
        self.assertEqual(kinds, [], "one undo must remove both auto-constraints %s" % (names,))

    # PIT-P0663
    def test_translated_copy_gets_the_expression_of_its_own_constraint(self):
        V = FreeCAD.Vector
        a = self.sketch.addGeometry(Part.LineSegment(V(0, 0, 0), V(10, 0, 0)), False)
        b = self.sketch.addGeometry(Part.LineSegment(V(0, 20, 0), V(15, 20, 0)), False)
        # two distances between the same two lines, on different end points
        self.sketch.addConstraint(Sketcher.Constraint("Distance", a, 1, b, 1, 20.0))
        self.sketch.addConstraint(Sketcher.Constraint("Distance", a, 2, b, 2, 25.0))
        self.sketch.setExpression("Constraints[0]", "20 mm")
        self.sketch.setExpression("Constraints[1]", "25 mm")
        self.edit_in_top_view()
        FreeCADGui.Selection.addSelection(self.doc.Name, self.sketch.Name, "Edge1")
        FreeCADGui.Selection.addSelection(self.doc.Name, self.sketch.Name, "Edge2")
        FreeCADGui.runCommand("Sketcher_Translate")
        self.flush_gui(150)
        copies = FreeCADGui.getMainWindow().findChild(QtGui.QAbstractSpinBox, "parameterOne")
        copies.findChild(QtGui.QLineEdit).setText("2")
        self.flush_gui(150)
        self.viewport.setFocus()
        self.click_world(V(-20, 30, 0))
        self.move(self.viewport, self.world_pos(V(40, 30, 0)))
        self.click_world(V(40, 30, 0))
        self.flush_gui(150)
        self.key_click(self.viewport, QtCore.Qt.Key_Escape)
        self.key_click(self.viewport, QtCore.Qt.Key_Escape)
        expressions = {path: expr for path, expr in self.sketch.ExpressionEngine}
        found = {}
        for i, c in enumerate(self.sketch.Constraints):
            if c.Type == "Distance":
                found[(c.FirstPos, c.SecondPos)] = expressions.get("Constraints[%d]" % i)
        self.assertEqual(found, {(1, 1): "20 mm", (2, 2): "25 mm"}, found)
        self.assertEqual(self.sketch.GeometryCount, 2, "the tool did not translate")

    def drag_between(self, start, end, steps=8):
        self.move(self.viewport, start)
        self.send_mouse(
            self.viewport,
            QtCore.QEvent.MouseButtonPress,
            start,
            QtCore.Qt.LeftButton,
            QtCore.Qt.LeftButton,
        )
        pos = QtCore.QPoint(start)
        for i in range(1, steps + 1):
            pos = QtCore.QPoint(
                start.x() + (end.x() - start.x()) * i // steps,
                start.y() + (end.y() - start.y()) * i // steps,
            )
            self.send_mouse(
                self.viewport,
                QtCore.QEvent.MouseMove,
                pos,
                QtCore.Qt.NoButton,
                QtCore.Qt.LeftButton,
            )
            self.pump(40)
        self.send_mouse(
            self.viewport,
            QtCore.QEvent.MouseButtonRelease,
            pos,
            QtCore.Qt.LeftButton,
            QtCore.Qt.NoButton,
        )
        self.flush_gui(100)

    # PIT-P0667
    def test_group_drag_leaves_internal_geometry_of_the_selection_alone(self):
        V = FreeCAD.Vector
        line = self.sketch.addGeometry(Part.LineSegment(V(0, 40, 0), V(30, 40, 0)), False)
        poles = [V(x, y, 0) for x, y in ((0, 0), (10, 20), (20, -20), (30, 20), (40, -20), (50, 0))]
        spline = Part.BSplineCurve()
        spline.buildFromPolesMultsKnots(poles, [4, 1, 1, 4], [0, 1, 2, 3], False, 3)
        spline_id = self.sketch.addGeometry(spline, False)
        self.sketch.exposeInternalGeometry(spline_id)
        before = [(p.x, p.y) for p in self.sketch.Geometry[spline_id].getPoles()]
        self.edit_in_top_view()
        FreeCADGui.Selection.addSelection(self.doc.Name, self.sketch.Name, "Edge%d" % (line + 1))
        # the first pole circle is internal geometry of the spline
        FreeCADGui.Selection.addSelection(
            self.doc.Name, self.sketch.Name, "Edge%d" % (spline_id + 2)
        )
        self.drag_between(self.world_pos(V(15, 40, 0)), self.world_pos(V(15, 60, 0)))
        moved = self.sketch.Geometry[line]
        self.assertGreater(moved.StartPoint.y, 45, "the selected line was not dragged")
        after = [(p.x, p.y) for p in self.sketch.Geometry[spline_id].getPoles()]
        for (x0, y0), (x1, y1) in zip(before, after):
            self.assertAlmostEqual(x0, x1, delta=0.1)
            self.assertAlmostEqual(y0, y1, delta=0.1)

    # PIT-P0684
    def test_offset_of_a_wire_with_a_spline_joins_the_converted_edges_by_their_own_ids(self):
        V = FreeCAD.Vector
        first = self.sketch.addGeometry(Part.LineSegment(V(0, 0, 0), V(10, 0, 0)), False)
        poles = [V(10, 0, 0), V(15, 8, 0), V(25, 8, 0), V(30, 0, 0)]
        spline = Part.BSplineCurve()
        spline.buildFromPolesMultsKnots(poles, [4, 4], [0, 1], False, 3)
        middle = self.sketch.addGeometry(spline, False)
        last = self.sketch.addGeometry(Part.LineSegment(V(30, 0, 0), V(40, 0, 0)), False)
        self.sketch.addConstraint(Sketcher.Constraint("Coincident", first, 2, middle, 1))
        self.sketch.addConstraint(Sketcher.Constraint("Coincident", middle, 2, last, 1))
        count = self.sketch.GeometryCount
        self.edit_in_top_view()
        for geo in (first, middle, last):
            FreeCADGui.Selection.addSelection(self.doc.Name, self.sketch.Name, "Edge%d" % (geo + 1))
        FreeCADGui.runCommand("Sketcher_Offset")
        self.flush_gui(150)
        self.click_world(V(20, -12, 0))
        self.flush_gui(150)
        self.key_click(self.viewport, QtCore.Qt.Key_Escape)
        self.key_click(self.viewport, QtCore.Qt.Key_Escape)
        self.assertGreater(self.sketch.GeometryCount, count, "no offset geometry was created")
        for c in self.sketch.Constraints:
            for geo in (c.First, c.Second):
                self.assertLess(geo, self.sketch.GeometryCount, (c.Type, c.First, c.Second))
        for c in self.sketch.Constraints:
            if c.Type == "Coincident" and c.First >= count and c.Second >= count:
                p = self.sketch.getPoint(c.First, c.FirstPos)
                q = self.sketch.getPoint(c.Second, c.SecondPos)
                self.assertLess((p - q).Length, 1e-3, (c.First, c.Second))

    def console_text(self):
        main = FreeCADGui.getMainWindow()
        for w in main.findChildren(QtGui.QTextEdit) + main.findChildren(QtGui.QPlainTextEdit):
            if w.objectName() == "Python console":
                return w.toPlainText()
        return ""

    # PIT-P0673
    def test_constraint_label_drag_is_recorded_as_commands(self):
        V = FreeCAD.Vector
        line = self.sketch.addGeometry(Part.LineSegment(V(0, 0, 0), V(40, 0, 0)), False)
        dim = self.sketch.addConstraint(Sketcher.Constraint("Distance", line, 40.0))
        self.sketch.setLabelDistance(dim, 5.0)
        self.edit_in_top_view()
        scale = self.viewport.devicePixelRatioF()
        height = self.view.getSize()[1]
        label = None
        for _ in range(4):
            self.view.fitAll()
            self.flush_gui(300)
            with tempfile.TemporaryDirectory() as folder:
                self.view.saveImage(os.path.join(folder, "view.png"), *self.view.getSize())
            self.flush_gui(150)
            for dy in range(-120, 121, 3):
                for dx in range(-120, 121, 3):
                    qt = self.world_pos(V(20, 5, 0)) + QtCore.QPoint(dx, dy)
                    coin = (int(qt.x() * scale), int(height - 1 - qt.y() * scale))
                    info = SketcherGui.getActiveSketchPreselection(coin)
                    if info and "Constraint1" in info.get("SubElementNames", []):
                        label = qt
                        break
                if label:
                    break
            if label:
                break
        q0 = self.world_pos(V(20, 0, 0))
        self.assertIsNotNone(
            label,
            "the dimension label cannot be preselected: %s %s %s"
            % (
                SketcherGui.getActiveSketchPreselection(
                    (int(q0.x() * scale), int(height - 1 - q0.y() * scale))
                ),
                self.view.getSize(),
                scale,
            ),
        )
        before = self.sketch.Constraints[dim].LabelDistance
        self.drag_between(label, QtCore.QPoint(label.x() + 30, label.y() - 60))
        self.assertNotAlmostEqual(self.sketch.Constraints[dim].LabelDistance, before, delta=0.5)
        self.assertIn("setLabelDistance(%d" % dim, self.console_text())

    # PIT-P0687
    def test_constraint_type_change_in_edit_mode_redraws_and_returns(self):
        V = FreeCAD.Vector
        line = self.sketch.addGeometry(Part.LineSegment(V(0, 0, 0), V(30, 0, 0)), False)
        circle = self.sketch.addGeometry(Part.Circle(V(0, 40, 0), V(0, 0, 1), 5), False)
        self.sketch.addConstraint(Sketcher.Constraint("Distance", line, 30.0))
        self.edit_in_top_view()
        constraints = list(self.sketch.Constraints)
        constraints[0] = Sketcher.Constraint("Radius", circle, 5.0)
        self.sketch.Constraints = constraints
        self.flush_gui(200)
        self.assertEqual([c.Type for c in self.sketch.Constraints], ["Radius"])
        # the constraint node of the new type can be picked: the redraw finished
        with tempfile.TemporaryDirectory() as folder:
            self.view.saveImage(os.path.join(folder, "view.png"), 200, 150)
        self.assertIsNotNone(FreeCADGui.ActiveDocument.getInEdit())

    # GH-27123
    def test_entering_edit_on_a_perspective_view_focuses_the_sketch_plane(self):
        from pivy import coin

        self.doc.recompute()
        view = FreeCADGui.ActiveDocument.ActiveView
        view.setCameraType("Perspective")
        view.viewIsometric()
        self.flush_gui(100)
        camera = view.getCameraNode()
        # a focal distance left over from earlier navigation
        camera.focalDistance.setValue(5.0)
        FreeCADGui.ActiveDocument.setEdit(self.sketch.Name)
        self.flush_gui(200)
        direction = camera.orientation.getValue().multVec(coin.SbVec3f(0, 0, -1))
        offset = coin.SbVec3f(0, 0, 0) - camera.position.getValue()
        self.assertAlmostEqual(camera.focalDistance.getValue(), direction.dot(offset), delta=1e-3)

    # GH-29122
    def test_second_button_press_cancels_a_started_box_selection(self):
        V = FreeCAD.Vector
        self.sketch.addGeometry(Part.LineSegment(V(-10, 3, 0), V(10, 3, 0)), False)
        self.edit_in_top_view()
        start = self.world_pos(V(-30, 25, 0))
        end = self.world_pos(V(30, -25, 0))
        buttons = QtCore.Qt.LeftButton | QtCore.Qt.RightButton
        self.move(self.viewport, start)
        self.send_mouse(
            self.viewport,
            QtCore.QEvent.MouseButtonPress,
            start,
            QtCore.Qt.LeftButton,
            QtCore.Qt.LeftButton,
        )
        self.send_mouse(
            self.viewport, QtCore.QEvent.MouseButtonPress, start, QtCore.Qt.RightButton, buttons
        )
        for i in range(1, 7):
            pos = QtCore.QPoint(
                start.x() + (end.x() - start.x()) * i // 6,
                start.y() + (end.y() - start.y()) * i // 6,
            )
            self.send_mouse(
                self.viewport, QtCore.QEvent.MouseMove, pos, QtCore.Qt.NoButton, buttons
            )
            self.pump(40)
        self.send_mouse(
            self.viewport,
            QtCore.QEvent.MouseButtonRelease,
            end,
            QtCore.Qt.RightButton,
            QtCore.Qt.LeftButton,
        )
        self.send_mouse(
            self.viewport,
            QtCore.QEvent.MouseButtonRelease,
            end,
            QtCore.Qt.LeftButton,
            QtCore.Qt.NoButton,
        )
        self.flush_gui(100)
        self.assertEqual(FreeCADGui.Selection.getSelectionEx(), [], "the drag selected the line")

    def accept_modals_during(self, trigger):
        timer = QtCore.QTimer()
        timer.setInterval(20)

        def poll():
            dialog = QtGui.QApplication.activeModalWidget()
            if dialog is not None:
                dialog.accept()

        timer.timeout.connect(poll)
        timer.start()
        try:
            trigger()
        finally:
            timer.stop()
        self.flush_gui(50)

    # GH-22341
    def test_new_sketch_on_a_face_of_a_linked_part_attaches_to_the_link(self):
        part = self.doc.addObject("App::Part", "Part")
        box = part.newObject("Part::Box", "Box")
        link = self.doc.addObject("App::Link", "Link")
        link.LinkedObject = part
        link.Placement.Base = FreeCAD.Vector(100, 0, 0)
        self.doc.recompute()
        FreeCADGui.Selection.clearSelection()
        FreeCADGui.Selection.addSelection(self.doc.Name, link.Name, box.Name + ".Face6")
        before = set(o.Name for o in self.doc.Objects)
        self.accept_modals_during(lambda: FreeCADGui.runCommand("Sketcher_NewSketch"))
        FreeCADGui.getDocument(self.doc.Name).resetEdit()
        self.flush_gui(50)
        created = [o for o in self.doc.Objects if o.Name not in before]
        self.assertEqual(len(created), 1)
        self.assertEqual(created[0].AttachmentSupport, [(link, (box.Name + ".Face6",))])
        self.assertAlmostEqual(created[0].Placement.Base.x, 100.0, places=6)

        # the same face picked on the original keeps the plain support
        FreeCADGui.Selection.clearSelection()
        FreeCADGui.Selection.addSelection(self.doc.Name, part.Name, box.Name + ".Face6")
        before = set(o.Name for o in self.doc.Objects)
        self.accept_modals_during(lambda: FreeCADGui.runCommand("Sketcher_NewSketch"))
        FreeCADGui.getDocument(self.doc.Name).resetEdit()
        self.flush_gui(50)
        created = [o for o in self.doc.Objects if o.Name not in before]
        self.assertEqual(created[0].AttachmentSupport, [(box, ("Face6",))])

    # GH-25608
    def test_cancelling_the_datum_dialog_keeps_an_expression_cleared_in_the_formula_editor(self):
        self.sketch.addGeometry(Part.Circle(FreeCAD.Vector(0, 0, 0), FreeCAD.Vector(0, 0, 1), 5))
        radius = self.sketch.addConstraint(Sketcher.Constraint("Radius", 0, 5.0))
        self.sketch.setExpression("Constraints[%d]" % radius, "2 mm + 3 mm")
        self.doc.recompute()
        self.assertEqual(len(self.sketch.ExpressionEngine), 1)
        FreeCADGui.ActiveDocument.setEdit(self.sketch.Name)
        self.flush_gui(150)
        FreeCADGui.Selection.clearSelection()
        FreeCADGui.Selection.addSelection(self.sketch, "Constraint%d" % (radius + 1))
        seen = {}

        def clear_then_cancel(dialog):
            spin = dialog.findChild(QtGui.QAbstractSpinBox, "labelEdit")
            icon = spin.findChild(QtGui.QLabel)
            self.click(icon, QtCore.QPoint(2, 2))
            self.flush_gui(100)
            editors = [
                w
                for w in QtGui.QApplication.topLevelWidgets()
                if w.isVisible() and w.metaObject().className() == "Gui::Dialog::DlgExpressionInput"
            ]
            seen["editor"] = len(editors)
            box = editors[0].findChild(QtGui.QDialogButtonBox)
            box.button(QtGui.QDialogButtonBox.Reset).click()
            self.flush_gui(100)
            seen["during"] = len(self.sketch.ExpressionEngine)
            dialog.reject()

        self.run_with_modal(
            lambda: FreeCADGui.runCommand("Sketcher_ChangeDimensionConstraint"), clear_then_cancel
        )
        self.assertEqual(seen["editor"], 1, "the formula editor did not open")
        self.assertEqual(seen["during"], 0, "Clear did not drop the expression")
        self.assertEqual(
            [e[1] for e in self.sketch.ExpressionEngine],
            ["2 mm + 3 mm"],
            "Cancel did not bring the expression back",
        )
        self.assertAlmostEqual(self.sketch.Constraints[radius].Value, 5.0)
        FreeCADGui.ActiveDocument.resetEdit()

    # GH-34139
    def test_polyline_typed_length_and_angle_on_the_axis_adds_its_constraints(self):
        V = FreeCAD.Vector
        tools = FreeCAD.ParamGet("User parameter:BaseApp/Preferences/Mod/Sketcher/Tools")
        previous = tools.GetInt("OnViewParameterVisibility", 1)
        self.addCleanup(tools.SetInt, "OnViewParameterVisibility", previous)
        tools.SetInt("OnViewParameterVisibility", 1)
        self.sketch.addGeometry(Part.LineSegment(V(-50, -40, 0), V(60, 40, 0)), True)
        self.edit_in_top_view()
        FreeCADGui.runCommand("Sketcher_CreatePolyline")
        self.flush_gui(100)
        self.click_world(V(10, 0, 0))
        self.flush_gui(100)
        self.move(self.viewport, self.world_pos(V(40, 0, 0)))
        self.pump(150)
        boxes = [
            box
            for box in FreeCADGui.getMainWindow().findChildren(QtGui.QAbstractSpinBox)
            if box.isVisible()
        ]
        self.assertEqual(len(boxes), 2, "length and angle parameters expected")
        boxes.sort(key=lambda box: "mm" not in box.text())
        for box, text in zip(boxes, ("25 mm", "0 deg")):
            box.setFocus(QtCore.Qt.OtherFocusReason)
            box.findChild(QtGui.QLineEdit).setText(text)
            self.pump(60)
            self.key_click(box, QtCore.Qt.Key_Return, "\r")
            self.pump(150)
        self.key_click(self.viewport, QtCore.Qt.Key_Escape)
        self.key_click(self.viewport, QtCore.Qt.Key_Escape)
        self.flush_gui(100)
        self.assertEqual(self.sketch.GeometryCount, 2, "exactly one new segment expected")
        line = self.sketch.Geometry[1]
        self.assertAlmostEqual(line.length(), 25.0, places=5)
        kinds = sorted(c.Type for c in self.sketch.Constraints)
        # typed length and angle, start on the axis; the end-on-axis and second horizontal
        # suggestions would be redundant and are left out
        self.assertEqual(kinds, ["Distance", "Horizontal", "PointOnObject"])
        self.assertEqual(self.sketch.solve(), 0, "the sketch does not solve")
        FreeCADGui.ActiveDocument.resetEdit()

    # GH-27997
    def test_expression_stored_in_a_variable_set_has_its_value_before_the_sketch_closes(self):
        varset = self.doc.addObject("App::VarSet", "VarSet")
        varset.addProperty("App::PropertyLength", "Length", "Base")
        varset.Length = 20
        self.sketch.addGeometry(
            Part.LineSegment(FreeCAD.Vector(0, 0, 0), FreeCAD.Vector(30, 0, 0)), False
        )
        distance = self.sketch.addConstraint(Sketcher.Constraint("Distance", 0, 30.0))
        self.doc.recompute()
        FreeCADGui.ActiveDocument.setEdit(self.sketch.Name)
        self.flush_gui(150)
        FreeCADGui.Selection.clearSelection()
        FreeCADGui.Selection.addSelection(self.sketch, "Constraint%d" % (distance + 1))
        seen = {}

        def store_in_varset(dialog):
            spin = dialog.findChild(QtGui.QAbstractSpinBox, "labelEdit")
            self.click(spin.findChild(QtGui.QLabel), QtCore.QPoint(2, 2))
            self.flush_gui(100)
            editor = [
                w
                for w in QtGui.QApplication.topLevelWidgets()
                if w.isVisible() and w.metaObject().className() == "Gui::Dialog::DlgExpressionInput"
            ][0]
            editor.findChild(QtGui.QPlainTextEdit, "expression").setPlainText("VarSet.Length / 2")
            self.flush_gui(100)
            editor.findChild(QtGui.QCheckBox, "checkBoxVarSets").setChecked(True)
            self.flush_gui(50)
            combo = editor.findChild(QtGui.QComboBox, "comboBoxVarSet")
            seen["varsets"] = [combo.itemText(i) for i in range(combo.count())]
            editor.findChild(QtGui.QLineEdit, "lineEditPropNew").setText("Height")
            self.flush_gui(100)
            ok = editor.findChild(QtGui.QDialogButtonBox).button(QtGui.QDialogButtonBox.Ok)
            seen["ok enabled"] = ok.isEnabled()
            ok.click()
            self.flush_gui(100)
            seen["height"] = getattr(varset, "Height", None)
            dialog.accept()

        self.run_with_modal(
            lambda: FreeCADGui.runCommand("Sketcher_ChangeDimensionConstraint"), store_in_varset
        )
        self.assertTrue(seen["ok enabled"], seen)
        self.assertIsNotNone(seen["height"], seen)
        self.assertAlmostEqual(seen["height"].Value, 10.0, msg="new property not initialised")
        self.assertAlmostEqual(self.sketch.Constraints[distance].Value, 10.0)
        self.assertAlmostEqual(self.sketch.Geometry[0].length(), 10.0, places=6)
        FreeCADGui.ActiveDocument.resetEdit()

    # GH-22652, GH-13224
    def test_offset_of_a_single_line_has_one_line_per_side(self):
        V = FreeCAD.Vector
        self.sketch.addGeometry(Part.LineSegment(V(0, 0, 0), V(30, 0, 0)), False)
        self.edit_in_top_view()
        FreeCADGui.Selection.addSelection(self.doc.Name, self.sketch.Name, "Edge1")
        FreeCADGui.runCommand("Sketcher_Offset")
        self.flush_gui(150)
        self.click_world(V(15, -8, 0))
        self.flush_gui(150)
        self.key_click(self.viewport, QtCore.Qt.Key_Escape)
        self.key_click(self.viewport, QtCore.Qt.Key_Escape)
        new = self.sketch.Geometry[1:]
        lines = [g for g in new if isinstance(g, Part.LineSegment)]
        arcs = [g for g in new if isinstance(g, Part.ArcOfCircle)]
        described = [(g.TypeId, g.StartPoint, g.EndPoint) for g in new]
        self.assertEqual(len(lines), 2, described)
        self.assertEqual(len(arcs), 2, described)
        for line in lines:
            self.assertAlmostEqual(line.length(), 30.0, places=5)
        self.assertEqual(self.sketch.solve(), 0)

    # GH-30300
    def test_offset_of_a_single_arc_with_constraints_is_not_redundant(self):
        import math

        V = FreeCAD.Vector
        circle = Part.Circle(V(0, 0, 0), V(0, 0, 1), 20)
        self.sketch.addGeometry(
            Part.ArcOfCircle(circle, math.radians(30), math.radians(120)), False
        )
        self.edit_in_top_view()
        FreeCADGui.Selection.addSelection(self.doc.Name, self.sketch.Name, "Edge1")
        FreeCADGui.runCommand("Sketcher_Offset")
        self.flush_gui(150)
        boxes = [
            box
            for box in FreeCADGui.getMainWindow().findChildren(QtGui.QCheckBox)
            if box.isVisible() and "constraint" in box.text().lower()
        ]
        self.assertEqual(len(boxes), 1, [box.text() for box in boxes])
        boxes[0].setChecked(True)
        self.flush_gui(50)
        self.click_world(V(0, 23, 0))
        self.flush_gui(150)
        self.key_click(self.viewport, QtCore.Qt.Key_Escape)
        self.key_click(self.viewport, QtCore.Qt.Key_Escape)
        arcs = [g for g in self.sketch.Geometry[1:] if isinstance(g, Part.ArcOfCircle)]
        radii = sorted(round(g.Radius, 3) for g in arcs)
        # two arcs concentric with the source and one cap at each end
        self.assertEqual(len(arcs), 4, radii)
        self.sketch.solve()
        kinds = [c.Type for c in self.sketch.Constraints]
        self.assertEqual(self.sketch.RedundantConstraints, [], kinds)
        self.assertEqual(self.sketch.PartiallyRedundantConstraints, [], kinds)
        self.assertEqual(self.sketch.ConflictingConstraints, [], kinds)
        # the free source arc has 5; the redundant centre pin of one end cap is left out
        self.assertLessEqual(self.sketch.DoF, 6)
        self.assertNotIn("Distance", kinds, "a distance of the source arc to itself")

    # GH-13224
    def test_offset_of_a_constrained_line_with_constraints_is_fully_constrained(self):
        V = FreeCAD.Vector
        self.sketch.addGeometry(Part.LineSegment(V(0, 0, 0), V(30, 0, 0)), False)
        self.sketch.addConstraint(Sketcher.Constraint("Coincident", 0, 1, -1, 1))
        self.sketch.addConstraint(Sketcher.Constraint("Horizontal", 0))
        self.sketch.addConstraint(Sketcher.Constraint("Distance", 0, 30.0))
        self.edit_in_top_view()
        self.assertEqual(self.sketch.DoF, 0)
        FreeCADGui.Selection.addSelection(self.doc.Name, self.sketch.Name, "Edge1")
        FreeCADGui.runCommand("Sketcher_Offset")
        self.flush_gui(150)
        boxes = [
            box
            for box in FreeCADGui.getMainWindow().findChildren(QtGui.QCheckBox)
            if box.isVisible() and "constraint" in box.text().lower()
        ]
        boxes[0].setChecked(True)
        self.flush_gui(50)
        self.click_world(V(15, -8, 0))
        self.flush_gui(150)
        self.key_click(self.viewport, QtCore.Qt.Key_Escape)
        self.key_click(self.viewport, QtCore.Qt.Key_Escape)
        self.assertGreater(self.sketch.GeometryCount, 1)
        kinds = [c.Type for c in self.sketch.Constraints]
        self.assertEqual(self.sketch.solve(), 0, kinds)
        self.assertEqual(self.sketch.RedundantConstraints, [], kinds)
        self.assertEqual(self.sketch.ConflictingConstraints, [], kinds)
        self.assertEqual(self.sketch.DoF, 0, kinds)

    # GH-27670
    def test_sketch_geometry_can_be_picked_while_the_sketch_is_transformed(self):
        V = FreeCAD.Vector
        self.sketch.addGeometry(Part.LineSegment(V(0, 0, 0), V(30, 0, 0)), False)
        self.sketch.addGeometry(Part.LineSegment(V(0, 0, 0), V(0, 20, 0)), False)
        self.doc.recompute()
        self.view = FreeCADGui.ActiveDocument.ActiveView
        self.view.viewTop()
        self.view.setCameraType("Orthographic")
        self.view.fitAll()
        self.viewport = self.view.graphicsView().viewport()
        gui_doc = FreeCADGui.getDocument(self.doc.Name)
        gui_doc.setEdit(self.sketch.Name, 1)  # Transform
        self.flush_gui(200)
        self.assertIsNotNone(gui_doc.getInEdit(), "the Transform edit did not start")
        with tempfile.TemporaryDirectory() as folder:
            self.view.saveImage(os.path.join(folder, "view.png"), 200, 150)
        FreeCADGui.Selection.clearSelection()
        FreeCADGui.Selection.clearPreselection()
        pos = self.world_pos(V(22, 0, 0))
        self.move(self.viewport, QtCore.QPoint(pos.x() + 1, pos.y()))
        self.move(self.viewport, pos)
        self.flush_gui(50)
        hovered = FreeCADGui.Selection.getPreselection()
        gui_doc.resetEdit()
        self.flush_gui(100)
        self.assertEqual(hovered.ObjectName, self.sketch.Name)
        self.assertEqual(len(hovered.SubElementNames), 1)
        edge = self.sketch.Shape.getElement(hovered.SubElementNames[0])
        self.assertAlmostEqual(edge.CenterOfMass.y, 0.0, places=6)

    # GH-18723
    def test_point_drawn_over_a_line_snaps_onto_it(self):
        V = FreeCAD.Vector
        self.sketch.addGeometry(Part.LineSegment(V(0, 10, 0), V(40, 25, 0)), False)
        self.doc.recompute()
        FreeCADGui.ActiveDocument.setEdit(self.sketch.Name)
        self.flush_gui(150)
        self.sketch.ViewObject.Autoconstraints = False
        self.view = FreeCADGui.ActiveDocument.ActiveView
        self.view.viewTop()
        self.view.setCameraType("Orthographic")
        self.view.fitAll()
        self.flush_gui(100)
        self.viewport = self.view.graphicsView().viewport()
        FreeCADGui.runCommand("Sketcher_CreatePoint")
        self.flush_gui(150)
        with tempfile.TemporaryDirectory() as folder:
            self.view.saveImage(os.path.join(folder, "view.png"), 200, 150)
        on_line = self.world_pos(self.sketch.Placement.multVec(V(24, 19, 0)))

        def hovers_line(dy):
            FreeCADGui.Selection.clearPreselection()
            pos = QtCore.QPoint(on_line.x(), on_line.y() + dy)
            self.move(self.viewport, QtCore.QPoint(pos.x() + 30, pos.y() + 30))
            self.move(self.viewport, QtCore.QPoint(pos.x() + 1, pos.y()))
            self.move(self.viewport, pos)
            return FreeCADGui.Selection.getPreselection().SubElementNames == ("Edge1",)

        # the lowest pixel row that still picks the line is beside it, not on it
        rows = [dy for dy in range(-8, 9) if hovers_line(dy)]
        self.assertGreaterEqual(len(rows), 3, "the line is not under the cursor")
        self.assertTrue(hovers_line(rows[-1]))
        pos = QtCore.QPoint(on_line.x(), on_line.y() + rows[-1])
        self.click(self.viewport, pos)
        self.flush_gui(150)
        self.key_click(self.viewport, QtCore.Qt.Key_Escape)
        self.assertEqual(self.sketch.GeometryCount, 2, "no point was drawn")
        point = self.sketch.Geometry[1]
        self.assertAlmostEqual(point.Y, 10 + point.X * 15 / 40, places=5)
        self.assertGreater(point.X, 5)
        self.assertLess(point.X, 35)

    def offset_external_arc_slot(self, placement, radius_at_click, shift=0.0):
        """Offset the four external arcs of an arc slot by clicking at a radius on its mid ray."""
        import math

        V = FreeCAD.Vector
        a0, a1 = math.radians(20), math.radians(70)

        def arc(centre, radius, first, last):
            return Part.ArcOfCircle(Part.Circle(centre, V(0, 0, 1), radius), first, last).toShape()

        def polar(radius, angle):
            return V(radius * math.cos(angle), radius * math.sin(angle), 0)

        slot = self.doc.addObject("Part::Feature", "Slot")
        slot.Shape = Part.Wire(
            [
                arc(V(0, 0, 0), 30, a0, a1),
                arc(polar(25, a1), 5, a1, a1 + math.pi),
                arc(V(shift, -shift, 0), 20, a0, a1).reversed(),
                arc(polar(25, a0), 5, a0 + math.pi, a0 + 2 * math.pi),
            ]
        )
        slot.Placement = placement
        self.sketch.Placement = placement
        self.doc.recompute()
        for i in range(4):
            self.sketch.addExternal(slot.Name, "Edge%d" % (i + 1))
        self.doc.recompute()
        self.assertEqual(len(self.sketch.ExternalGeo), 6)
        FreeCADGui.ActiveDocument.setEdit(self.sketch.Name)
        self.flush_gui(150)
        self.view = FreeCADGui.ActiveDocument.ActiveView
        self.view.setCameraType("Orthographic")
        self.view.setCameraOrientation(placement.Rotation)
        self.view.fitAll()
        self.flush_gui(100)
        self.viewport = self.view.graphicsView().viewport()
        for i in range(4):
            FreeCADGui.Selection.addSelection(
                self.doc.Name, self.sketch.Name, "ExternalEdge%d" % (i + 1)
            )
        FreeCADGui.runCommand("Sketcher_Offset")
        self.flush_gui(150)
        self.click_world(placement.multVec(polar(radius_at_click, math.radians(45))))
        self.flush_gui(150)
        self.key_click(self.viewport, QtCore.Qt.Key_Escape)
        self.key_click(self.viewport, QtCore.Qt.Key_Escape)
        new = self.sketch.Geometry
        described = [(g.TypeId, getattr(g, "Radius", None)) for g in new]
        self.assertTrue(all(isinstance(g, Part.ArcOfCircle) for g in new), described)
        return sorted(round(g.Radius, 4) for g in new), new

    # GH-23785, GH-24264
    def test_offset_of_external_arc_slot_on_a_tilted_sketch_is_a_closed_slot(self):
        tilted = FreeCAD.Placement(
            FreeCAD.Vector(3, 4, 5), FreeCAD.Rotation(FreeCAD.Vector(1, 2, 3), 37)
        )
        for placement, at, shift, expected in (
            (FreeCAD.Placement(), 28, 0.0, [3, 3, 22, 28]),
            (tilted, 28, 0.0, [3, 3, 22, 28]),
            (tilted, 32, 0.0, [7, 7, 18, 32]),
            # arcs of a real solid: centres and ends agree only to some 1e-8
            (FreeCAD.Placement(), 28, 3e-8, [3, 3, 22, 28]),
            (tilted, 28, 3e-8, [3, 3, 22, 28]),
            (tilted, 32, 3e-8, [7, 7, 18, 32]),
        ):
            with self.subTest(placement=placement, at=at, shift=shift):
                radii, arcs = self.offset_external_arc_slot(placement, at, shift)
                for radius, wanted in zip(radii, expected):
                    self.assertAlmostEqual(radius, wanted, delta=0.1)
                ends = [p for g in arcs for p in (g.StartPoint, g.EndPoint)]
                for point in ends:
                    near = [q for q in ends if (q - point).Length < 1e-6]
                    self.assertEqual(len(near), 2, "the offset is not closed at %s" % point)
            self.cleanup_gui_document(self.doc)
            self.doc = FreeCAD.newDocument("SketcherFixesGui")
            self.sketch = self.doc.addObject("Sketcher::SketchObject", "Sketch")

    # GH-24325
    def test_offset_of_an_arc_slot_with_constraints_is_not_partially_redundant(self):
        import math

        V = FreeCAD.Vector
        a0, a1 = math.radians(20), math.radians(70)

        def polar(radius, angle):
            return V(radius * math.cos(angle), radius * math.sin(angle), 0)

        def add_arc(centre, radius, first, last):
            circle = Part.Circle(centre, V(0, 0, 1), radius)
            return self.sketch.addGeometry(Part.ArcOfCircle(circle, first, last), False)

        outer = add_arc(V(0, 0, 0), 30, a0, a1)
        inner = add_arc(V(0, 0, 0), 20, a0, a1)
        cap1 = add_arc(polar(25, a1), 5, a1, a1 + math.pi)
        cap0 = add_arc(polar(25, a0), 5, a0 + math.pi, a0 + 2 * math.pi)
        for first, pos1, second, pos2 in (
            (outer, 2, cap1, 1),
            (cap1, 2, inner, 2),
            (inner, 1, cap0, 1),
            (cap0, 2, outer, 1),
        ):
            self.sketch.addConstraint(Sketcher.Constraint("Tangent", first, pos1, second, pos2))
        self.sketch.addConstraint(Sketcher.Constraint("Coincident", outer, 3, inner, 3))
        self.assertEqual(self.sketch.solve(), 0)
        self.edit_in_top_view()
        for i in range(4):
            FreeCADGui.Selection.addSelection(self.doc.Name, self.sketch.Name, "Edge%d" % (i + 1))
        FreeCADGui.runCommand("Sketcher_Offset")
        self.flush_gui(150)
        boxes = [
            box
            for box in FreeCADGui.getMainWindow().findChildren(QtGui.QCheckBox)
            if box.isVisible() and "constraint" in box.text().lower()
        ]
        self.assertEqual(len(boxes), 1, [box.text() for box in boxes])
        boxes[0].setChecked(True)
        self.flush_gui(50)
        self.click_world(polar(28, math.radians(45)))
        self.flush_gui(150)
        self.key_click(self.viewport, QtCore.Qt.Key_Escape)
        self.key_click(self.viewport, QtCore.Qt.Key_Escape)
        radii = sorted(round(g.Radius, 1) for g in self.sketch.Geometry[4:])
        self.assertEqual(radii, [3.0, 3.0, 22.0, 28.0])
        self.sketch.solve()
        kinds = [c.Type for c in self.sketch.Constraints]
        self.assertEqual(self.sketch.RedundantConstraints, [], kinds)
        self.assertEqual(self.sketch.PartiallyRedundantConstraints, [], kinds)
        self.assertEqual(self.sketch.ConflictingConstraints, [], kinds)

    # GH-26457
    def test_leaving_an_unchanged_sketch_recomputes_nothing(self):
        V = FreeCAD.Vector
        points = [V(0, 0, 0), V(30, 0, 0), V(30, 20, 0), V(0, 20, 0)]
        for i in range(4):
            self.sketch.addGeometry(Part.LineSegment(points[i], points[(i + 1) % 4]), False)
        for i in range(4):
            self.sketch.addConstraint(Sketcher.Constraint("Coincident", i, 2, (i + 1) % 4, 1))
        self.sketch.addConstraint(Sketcher.Constraint("DistanceX", 0, 1, 0, 2, 30))
        solid = self.doc.addObject("Part::Extrusion", "Extrude")
        solid.Base = self.sketch
        solid.Dir = V(0, 0, 10)
        solid.Solid = True
        self.doc.recompute()

        class Observer:
            def __init__(self):
                self.recomputed = []

            def slotRecomputedObject(self, obj):
                self.recomputed.append(obj.Name)

        observer = Observer()
        FreeCAD.addDocumentObserver(observer)
        self.addCleanup(FreeCAD.removeDocumentObserver, observer)
        FreeCADGui.ActiveDocument.setEdit(self.sketch.Name)
        self.flush_gui(200)
        FreeCADGui.ActiveDocument.resetEdit()
        self.flush_gui(200)
        self.assertEqual(observer.recomputed, [], "looking at a sketch recomputed the model")
        # a real change still recomputes the sketch and what depends on it
        FreeCADGui.ActiveDocument.setEdit(self.sketch.Name)
        self.flush_gui(200)
        self.sketch.setDatum(4, 40)
        FreeCADGui.ActiveDocument.resetEdit()
        self.flush_gui(200)
        self.assertIn("Extrude", observer.recomputed)
        self.assertAlmostEqual(solid.Shape.BoundBox.XLength, 40)

    # GH-20601
    def test_selected_line_under_the_cursor_uses_the_preference_colours(self):
        from pivy import coin

        params = FreeCAD.ParamGet("User parameter:BaseApp/Preferences/View")
        for name, packed in (("HighlightColor", 0xFF0000FF), ("SelectionColor", 0x00FF00FF)):
            if name in params.GetUnsigneds():
                self.addCleanup(params.SetUnsigned, name, params.GetUnsigned(name))
            else:
                self.addCleanup(params.RemUnsigned, name)
            params.SetUnsigned(name, packed)
        V = FreeCAD.Vector
        self.sketch.addGeometry(Part.LineSegment(V(0, 0, 0), V(30, 10, 0)), False)
        self.edit_in_top_view()
        with tempfile.TemporaryDirectory() as folder:
            self.view.saveImage(os.path.join(folder, "view.png"), 200, 150)
        FreeCADGui.Selection.addSelection(self.doc.Name, self.sketch.Name, "Edge1")
        pos = self.world_pos(V(15, 5, 0))
        self.move(self.viewport, QtCore.QPoint(pos.x() + 1, pos.y()))
        self.move(self.viewport, pos)
        self.assertEqual(FreeCADGui.Selection.getPreselection().SubElementNames, ("Edge1",))
        search = coin.SoSearchAction()
        search.setName("CurvesMaterials0")
        search.setSearchingAll(True)
        search.apply(self.view.getViewer().getSoRenderManager().getSceneGraph())
        material = search.getPath().getTail()
        colours = {
            tuple(round(c, 2) for c in material.diffuseColor[i].getValue())
            for i in range(material.diffuseColor.getNum())
        }
        # red preselection and green selection: the hovered selected line is between them
        self.assertEqual(colours, {(0.5, 0.5, 0.0)})

    # GH-18703
    def test_point_moved_from_python_is_redrawn_in_the_editor(self):
        from pivy import coin

        V = FreeCAD.Vector
        self.sketch.addGeometry(Part.LineSegment(V(0, 0, 0), V(30, 10, 0)), False)
        self.edit_in_top_view()

        def drawn_x():
            search = coin.SoSearchAction()
            search.setName("CurvesCoordinate0")
            search.setSearchingAll(True)
            search.apply(self.view.getViewer().getSoRenderManager().getSceneGraph())
            points = search.getPath().getTail().point
            return sorted(round(points[i].getValue()[0], 3) for i in range(points.getNum()))

        self.assertEqual(drawn_x(), [0.0, 30.0])
        self.sketch.moveGeometry(0, 2, V(50, 10, 0))
        self.flush_gui(100)
        self.assertAlmostEqual(self.sketch.Geometry[0].EndPoint.x, 50)
        self.assertEqual(drawn_x(), [0.0, 50.0], "the editor still shows the old position")

    # GH-9789
    def test_undo_during_a_polyline_takes_back_one_point(self):
        V = FreeCAD.Vector
        # something to fit the view to
        self.sketch.addGeometry(Part.LineSegment(V(-10, -10, 0), V(60, 50, 0)), True)
        self.edit_in_top_view()
        FreeCADGui.runCommand("Sketcher_CreatePolyline")
        self.flush_gui(150)
        corners = [V(0, 0, 0), V(20, 3, 0), V(35, 20, 0), V(15, 35, 0)]
        for corner in corners:
            self.click_world(corner)
            self.flush_gui(100)
        self.assertEqual(self.sketch.GeometryCount, 4)

        def press_undo():
            event = QtGui.QKeyEvent(
                QtCore.QEvent.ShortcutOverride, QtCore.Qt.Key_Z, QtCore.Qt.ControlModifier
            )
            QtGui.QApplication.sendEvent(self.viewport, event)
            self.flush_gui(100)
            return event.isAccepted()

        self.assertTrue(press_undo(), "Undo was not taken by the polyline tool")
        self.assertEqual(self.sketch.GeometryCount, 3, "not exactly the last segment was undone")
        # the polyline goes on from the corner before
        self.click_world(V(45, 40, 0))
        self.flush_gui(100)
        self.key_click(self.viewport, QtCore.Qt.Key_Escape)
        self.key_click(self.viewport, QtCore.Qt.Key_Escape)
        self.assertEqual(self.sketch.GeometryCount, 4)
        last = self.sketch.Geometry[3]
        self.assertLess((last.StartPoint - corners[2]).Length, 1.0)
        self.assertLess((last.EndPoint - V(45, 40, 0)).Length, 1.0)
        # with no tool running the shortcut is left to the application
        self.assertFalse(press_undo())

    # GH-33776
    def test_closing_the_view_with_the_context_menu_open_does_not_crash(self):
        V = FreeCAD.Vector
        self.sketch.addGeometry(Part.LineSegment(V(0, 0, 0), V(30, 10, 0)), False)
        self.edit_in_top_view()
        shown = []

        def close_document():
            shown.append(QtGui.QApplication.activePopupWidget())
            # quitting the application deletes the 3D view like this, menu still open
            FreeCAD.closeDocument(self.doc.Name)
            self.doc = None

        QtCore.QTimer.singleShot(300, close_document)
        self.right_click(self.viewport, self.world_pos(V(15, 30, 0)))
        self.pump(600)
        self.assertEqual(len(shown), 1)
        self.assertIsInstance(shown[0], QtGui.QMenu, "no context menu was open")
        self.assertNotIn("SketcherFixesGui", FreeCAD.listDocuments())
        self.assertIsNone(QtGui.QApplication.activePopupWidget())

    # GH-29514
    def test_line_drawn_on_an_external_line_keeps_its_start_point(self):
        V = FreeCAD.Vector
        edge = self.doc.addObject("Part::Line", "Guide")
        edge.X1, edge.Y1, edge.X2, edge.Y2 = -300, 0, 300, 0
        self.doc.recompute()
        self.sketch.addExternal("Guide", "Edge1")
        # the right line, already drawn on the external line
        right = self.sketch.addGeometry(Part.LineSegment(V(20, 0, 0), V(100, 0, 0)), False)
        self.sketch.addConstraint(Sketcher.Constraint("PointOnObject", right, 1, -3))
        self.sketch.addConstraint(Sketcher.Constraint("PointOnObject", right, 2, -3))
        self.sketch.addConstraint(Sketcher.Constraint("Distance", right, 80))
        self.edit_in_top_view()
        FreeCADGui.runCommand("Sketcher_CreateLine")
        self.flush_gui(150)
        # the left line starts on the start of the right line and ends on the external line
        start = self.world_pos(V(20, 0, 0))
        end = self.world_pos(V(-60, 0, 0))
        self.move(self.viewport, start)
        self.move(self.viewport, start)
        self.click(self.viewport, start)
        self.move(self.viewport, end)
        self.move(self.viewport, end)
        self.click(self.viewport, end)
        self.key_click(self.viewport, QtCore.Qt.Key_Escape)
        self.flush_gui(150)
        self.assertEqual(self.sketch.GeometryCount, 2)
        coincident = [
            {(c.First, c.FirstPos), (c.Second, c.SecondPos)}
            for c in self.sketch.Constraints
            if c.Type == "Coincident"
        ]
        self.assertIn({(0, 1), (1, 1)}, coincident, "the start point lost its constraint")
        self.assertEqual(self.sketch.solve(), 0)

    def offset_rectangle_with_constraint(self, mode):
        V = FreeCAD.Vector
        corners = [V(0, 0, 0), V(20, 0, 0), V(20, 10, 0), V(0, 10, 0)]
        for i in range(4):
            self.sketch.addGeometry(Part.LineSegment(corners[i], corners[(i + 1) % 4]), False)
        for i in range(4):
            self.sketch.addConstraint(Sketcher.Constraint("Coincident", i, 2, (i + 1) % 4, 1))
        for i in (0, 2):
            self.sketch.addConstraint(Sketcher.Constraint("Horizontal", i))
            self.sketch.addConstraint(Sketcher.Constraint("Vertical", i + 1))
        self.sketch.addConstraint(Sketcher.Constraint("Coincident", 0, 1, -1, 1))
        width = self.sketch.addConstraint(Sketcher.Constraint("DistanceX", 0, 1, 0, 2, 20))
        self.sketch.addConstraint(Sketcher.Constraint("DistanceY", 1, 1, 1, 2, 10))
        self.edit_in_top_view()
        for geo in range(4):
            FreeCADGui.Selection.addSelection(self.doc.Name, self.sketch.Name, "Edge%d" % (geo + 1))
        FreeCADGui.runCommand("Sketcher_Offset")
        self.flush_gui(150)
        main = FreeCADGui.getMainWindow()
        main.findChild(QtGui.QComboBox, "comboBox1").setCurrentIndex(mode)
        # "Add offset constraint": the offset follows the rectangle
        main.findChild(QtGui.QCheckBox, "checkBoxTS2").setChecked(True)
        self.click_world(V(10, -2, 0))
        self.flush_gui(150)
        self.key_click(self.viewport, QtCore.Qt.Key_Escape)
        self.key_click(self.viewport, QtCore.Qt.Key_Escape)
        self.flush_gui(150)
        self.assertGreater(self.sketch.GeometryCount, 4, "no offset geometry was created")
        self.assertIn("Distance", [c.Type for c in self.sketch.Constraints[12:]])
        for value in (60, 5, 200, 20):
            self.sketch.setDatum(width, FreeCAD.Units.Quantity(f"{value} mm"))
            self.assertEqual(self.sketch.solve(), 0, value)
            for geo in range(4, self.sketch.GeometryCount):
                if self.sketch.getConstruction(geo):
                    continue
                for pos in (1, 2):
                    p = self.sketch.getPoint(geo, pos)
                    inside = -1e-6 < p.x < value + 1e-6 and -1e-6 < p.y < 10 + 1e-6
                    self.assertFalse(inside, f"offset point {p} inside the {value} mm rectangle")

    # GH-29909
    def test_offset_rectangle_with_arcs_stays_outside_when_the_width_changes_a_lot(self):
        self.offset_rectangle_with_constraint(0)

    # GH-29909
    def test_offset_rectangle_with_corners_stays_outside_when_the_width_changes_a_lot(self):
        self.offset_rectangle_with_constraint(1)
