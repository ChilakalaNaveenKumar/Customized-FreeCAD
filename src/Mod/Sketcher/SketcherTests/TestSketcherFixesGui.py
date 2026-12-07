# SPDX-License-Identifier: LGPL-2.1-or-later

import os
import tempfile

import FreeCAD
import Part
import Sketcher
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
