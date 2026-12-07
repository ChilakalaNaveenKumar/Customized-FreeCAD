# SPDX-License-Identifier: LGPL-2.1-or-later

import unittest

import FreeCAD
import FreeCADGui
import Part
from PySide import QtCore, QtGui


class TestPartDesignReproGui(unittest.TestCase):
    """Window tests for PartDesign bugs rebuilt from issue reports."""

    def setUp(self):
        self.doc = FreeCAD.newDocument("PartDesignReproGui")
        FreeCADGui.activateWorkbench("PartDesignWorkbench")
        self.flush(50)

    def test_gh20078_moving_a_used_sketch_is_refused(self):
        """GH-20078: 'Move object to other body' of a sketch used by a pad left every
        feature of the source body outside any body."""
        body = self.doc.addObject("PartDesign::Body", "Body")
        sketch = body.newObject("Sketcher::SketchObject", "Sketch")
        corners = [(0, 0), (40, 0), (40, 20), (0, 20)]
        for index, (x, y) in enumerate(corners):
            nx, ny = corners[(index + 1) % 4]
            sketch.addGeometry(Part.LineSegment(FreeCAD.Vector(x, y, 0), FreeCAD.Vector(nx, ny, 0)))
        pad = body.newObject("PartDesign::Pad", "Pad")
        pad.Profile = sketch
        pad.Length = 10
        self.doc.recompute()
        self.doc.addObject("PartDesign::Body", "Body001")
        self.flush(100)
        seen = []

        def answer():
            dialog = QtGui.QApplication.activeModalWidget()
            if dialog:
                seen.append(type(dialog).__name__)
                if isinstance(dialog, QtGui.QInputDialog):
                    dialog.accept()
                else:
                    dialog.close()

        timer = QtCore.QTimer()
        timer.timeout.connect(answer)
        timer.start(20)
        try:
            FreeCADGui.Selection.clearSelection()
            FreeCADGui.Selection.addSelection(self.doc.Name, body.Name, sketch.Name + ".")
            FreeCADGui.runCommand("PartDesign_MoveFeature")
            self.flush(200)
        finally:
            timer.stop()
        self.doc.recompute()
        self.assertEqual(seen, ["QMessageBox"])
        self.assertEqual([obj.Name for obj in body.Group], ["Sketch", "Pad"])
        self.assertEqual(body.Tip, pad)
        self.assertEqual(self.doc.getObject("Body001").Group, [])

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
            loop.exec()

    def visible_spin_box(self, name):
        for box in FreeCADGui.getMainWindow().findChildren(QtGui.QAbstractSpinBox, name):
            if box.isVisible():
                return box
        return None

    # GH-34749
    def test_transform_of_feature_outside_a_body(self):
        feature = self.doc.addObject("PartDesign::Feature", "Loose")
        feature.Shape = Part.makeBox(1, 1, 1)
        self.flush(50)
        FreeCADGui.Selection.clearSelection()
        FreeCADGui.Selection.addSelection(feature)
        FreeCADGui.runCommand("Std_TransformManip")
        self.flush(100)
        self.assertIsNotNone(FreeCADGui.ActiveDocument.getInEdit())
        box = self.visible_spin_box("xPositionSpinBox")
        self.assertIsNotNone(box, "Transform panel did not open")
        box.stepUp()
        self.flush(100)
        self.assertAlmostEqual(feature.Placement.Base.x, 1.0)

    def count_textures(self, body):
        from pivy import coin

        search = coin.SoSearchAction()
        search.setType(coin.SoTexture2.getClassTypeId())
        search.setInterest(coin.SoSearchAction.ALL)
        search.apply(body.ViewObject.RootNode)
        return search.getPaths().getLength()

    # GH-34858
    def test_cosmetic_threads_shown_after_reopening(self):
        import os
        import tempfile

        body = self.doc.addObject("PartDesign::Body", "Body")
        box = body.newObject("PartDesign::AdditiveBox", "Box")
        box.Length, box.Width, box.Height = 60, 20, 20
        self.doc.recompute()
        for i, cut in enumerate(("None", "Counterbore", "Countersink")):
            sketch = body.newObject("Sketcher::SketchObject", "Sketch")
            sketch.AttachmentSupport = [(box, "Face6")]
            sketch.MapMode = "FlatFace"
            sketch.addGeometry(
                Part.Circle(FreeCAD.Vector(10 + 20 * i, 10, 0), FreeCAD.Vector(0, 0, 1), 4)
            )
            hole = body.newObject("PartDesign::Hole", "Hole")
            hole.Profile = sketch
            hole.Threaded = True
            hole.ThreadType = "ISOMetricProfile"
            hole.ThreadSize = "M10x1.5"
            hole.ModelThread = False
            hole.CosmeticThread = True
            hole.HoleCutType = cut
            hole.DepthType = "ThroughAll"
            self.doc.recompute()
        self.flush(100)
        self.assertEqual(self.count_textures(body), 3)

        path = os.path.join(tempfile.mkdtemp(), "cosmetic_holes.FCStd")
        self.doc.saveAs(path)
        FreeCAD.closeDocument(self.doc.Name)
        self.doc = FreeCAD.openDocument(path)
        self.flush(200)
        self.assertEqual(self.count_textures(self.doc.getObject("Body")), 3)

    # GH-33335
    def test_boolean_tip_bounding_box_is_the_result(self):
        body = self.doc.addObject("PartDesign::Body", "Body")
        base = body.newObject("PartDesign::AdditiveBox", "Long")
        base.Length, base.Width, base.Height = 100, 100, 1000
        tool = self.doc.addObject("PartDesign::Body", "Tool")
        tool_box = tool.newObject("PartDesign::AdditiveBox", "ToolBox")
        tool_box.Length = tool_box.Width = tool_box.Height = 20
        tool_box.Placement.Base = FreeCAD.Vector(40, 40, 990)
        self.doc.recompute()
        boolean = body.newObject("PartDesign::Boolean", "Boolean")
        boolean.Type = 1
        boolean.setObjects([tool])
        self.doc.recompute()
        for visible in (True, False):
            tool.ViewObject.Visibility = visible
            self.flush(100)
            for obj in (body, boolean):
                box = obj.ViewObject.getBoundingBox()
                self.assertTrue(box.isValid(), obj.Name)
                self.assertAlmostEqual(box.ZMin, 0, delta=1e-4)
                self.assertAlmostEqual(box.XMax, 100, delta=1e-4)

    # GH-14465 GH-30087
    def test_sketch_on_face_of_body_in_moved_part(self):
        # a cross reference from a body in another moved Part is placed by the Part attacher
        cases = [("radioXRef", 0)]
        cases += [(r, p) for r in ("radioDependent", "radioIndependent") for p in (0, 1)]
        for radio, in_part in cases:
            with self.subTest(radio=radio, in_part=in_part):
                part = self.doc.addObject("App::Part", "Part")
                part.Placement.Base = FreeCAD.Vector(100, 50, 20)
                source = self.doc.addObject("PartDesign::Body", "Body")
                part.addObject(source)
                box = source.newObject("PartDesign::AdditiveBox", "Box")
                box.Length = box.Width = box.Height = 10
                self.doc.recompute()
                body = self.doc.addObject("PartDesign::Body", "Body")
                FreeCADGui.activeView().setActiveObject("part", None)
                if in_part:
                    target = self.doc.addObject("App::Part", "Part")
                    target.Placement.Base = FreeCAD.Vector(-30, 5, 7)
                    target.addObject(body)
                    self.doc.recompute()
                FreeCADGui.activeView().setActiveObject("pdbody", body)
                top = [i for i, f in enumerate(box.Shape.Faces, 1) if f.CenterOfMass.z > 9.9][0]
                FreeCADGui.Selection.clearSelection()
                FreeCADGui.Selection.addSelection(
                    self.doc.Name, part.Name, f"{source.Name}.{box.Name}.Face{top}"
                )
                before = set(self.doc.Objects)
                state = {}

                def choose():
                    dialog = QtGui.QApplication.activeModalWidget()
                    if dialog and not state:
                        state["seen"] = True
                        dialog.findChild(QtGui.QRadioButton, radio).setChecked(True)
                        dialog.accept()

                timer = QtCore.QTimer()
                timer.timeout.connect(choose)
                timer.start(20)
                FreeCADGui.runCommand("PartDesign_NewSketch")
                self.flush(200)
                timer.stop()
                FreeCADGui.ActiveDocument.resetEdit()
                self.flush(100)
                self.doc.recompute()
                sketch = [
                    o
                    for o in set(self.doc.Objects) - before
                    if o.isDerivedFrom("Sketcher::SketchObject")
                ][0]
                origin = sketch.getGlobalPlacement().Base
                self.assertAlmostEqual(origin.z, 30, delta=1e-6)
                self.assertAlmostEqual(origin.x, 100, delta=1e-6)

    # GH-20185
    def test_multitransform_recompute_on_change_off_holds_sub_patterns(self):
        from PySide import QtWidgets

        body = self.doc.addObject("PartDesign::Body", "Body")
        FreeCADGui.activeView().setActiveObject("pdbody", body)
        disc = body.newObject("PartDesign::AdditiveCylinder", "Disc")
        disc.Radius, disc.Height = 30, 5
        hole = body.newObject("PartDesign::SubtractiveCylinder", "Hole")
        hole.Radius, hole.Height = 2, 5
        hole.Placement.Base = FreeCAD.Vector(20, 0, 0)
        self.doc.recompute()
        FreeCADGui.Selection.clearSelection()
        FreeCADGui.Selection.addSelection(hole)
        FreeCADGui.runCommand("PartDesign_MultiTransform")
        self.flush(200)
        window = FreeCADGui.getMainWindow()
        transforms = window.findChild(QtWidgets.QListWidget, "listTransformFeatures")
        [a for a in transforms.actions() if "Polar" in a.text()][0].trigger()
        self.flush(200)
        multi = [o for o in self.doc.Objects if o.isDerivedFrom("PartDesign::MultiTransform")][0]
        boxes = [
            b
            for b in window.findChildren(QtWidgets.QCheckBox, "checkBoxUpdateView")
            if b.isVisible()
        ]
        self.assertEqual(len(boxes), 1)
        boxes[0].setChecked(False)
        volume = multi.Shape.Volume
        spin = [
            s for s in window.findChildren(QtWidgets.QSpinBox, "spinOccurrences") if s.isVisible()
        ][0]
        spin.stepUp()
        self.flush(1500)
        self.assertAlmostEqual(multi.Shape.Volume, volume, places=6)
        boxes[0].setChecked(True)
        self.flush(1500)
        self.assertLess(multi.Shape.Volume, volume - 1)

    # GH-10533
    def test_mirrored_takes_a_clicked_origin_plane(self):
        body = self.doc.addObject("PartDesign::Body", "Body")
        FreeCADGui.activeView().setActiveObject("pdbody", body)
        box = body.newObject("PartDesign::AdditiveBox", "Box")
        box.Placement.Base = FreeCAD.Vector(5, 5, 0)
        self.doc.recompute()
        FreeCADGui.Selection.clearSelection()
        FreeCADGui.Selection.addSelection(box)
        FreeCADGui.runCommand("PartDesign_Mirrored")
        self.flush(200)
        mirrored = [o for o in self.doc.Objects if o.isDerivedFrom("PartDesign::Mirrored")][0]
        for role in ("XZ_Plane", "YZ_Plane"):
            plane = [f for f in body.Origin.OriginFeatures if f.Role == role][0]
            FreeCADGui.Selection.clearSelection()
            FreeCADGui.Selection.addSelection(self.doc.Name, body.Name, f"Origin.{plane.Name}.")
            self.flush(200)
            self.assertEqual(mirrored.MirrorPlane[0], plane)

    # GH-34086
    def test_all_edges_dressup_with_lost_edge_opens_for_edit(self):
        for kind in ("Chamfer", "Fillet"):
            with self.subTest(kind=kind):
                body = self.doc.addObject("PartDesign::Body", "Body")
                sketch = body.newObject("Sketcher::SketchObject", "Profile")
                pts = [(0, 0), (20, 0), (20, 15), (15, 20), (0, 20)]
                sketch.addGeometry(
                    [
                        Part.LineSegment(FreeCAD.Vector(*a, 0), FreeCAD.Vector(*b, 0))
                        for a, b in zip(pts, pts[1:] + pts[:1])
                    ],
                    False,
                )
                pad = body.newObject("PartDesign::Pad", "Pad")
                pad.Profile = sketch
                pad.Length = 10
                pad.Refine = True
                self.doc.recompute()
                diagonal = [
                    i
                    for i, e in enumerate(pad.Shape.Edges, 1)
                    if all(abs(v.Point.z - 10) < 1e-7 for v in e.Vertexes)
                    and abs(e.Vertexes[0].Point.x - e.Vertexes[1].Point.x) > 1e-7
                    and abs(e.Vertexes[0].Point.y - e.Vertexes[1].Point.y) > 1e-7
                ][0]
                feature = body.newObject("PartDesign::" + kind, kind)
                feature.Base = (pad, [f"Edge{diagonal}"])
                setattr(feature, "Size" if kind == "Chamfer" else "Radius", 0.5)
                feature.UseAllEdges = True
                self.doc.recompute()
                # replace the diagonal by a corner: the stored edge reference is lost
                sketch.delGeometry(2)
                sketch.addGeometry(
                    [
                        Part.LineSegment(FreeCAD.Vector(20, 15, 0), FreeCAD.Vector(20, 20, 0)),
                        Part.LineSegment(FreeCAD.Vector(20, 20, 0), FreeCAD.Vector(15, 20, 0)),
                    ],
                    False,
                )
                self.doc.recompute()
                self.assertTrue(feature.Base[1][0].startswith("?"))
                FreeCADGui.activeView().setActiveObject("pdbody", body)
                self.assertTrue(FreeCADGui.ActiveDocument.setEdit(feature.Name))
                self.flush(100)
                self.assertIsNotNone(FreeCADGui.Control.activeTaskDialog())
                FreeCADGui.Control.activeTaskDialog().reject()
                self.flush(100)

    def dragger_switches(self):
        from pivy import coin

        viewer = FreeCADGui.ActiveDocument.ActiveView.getViewer()
        search = coin.SoSearchAction()
        search.setType(coin.SoType.fromName("SoLinearDraggerContainer"))
        search.setInterest(coin.SoSearchAction.ALL)
        search.setSearchingAll(True)
        search.apply(viewer.getSoRenderManager().getSceneGraph())
        states = []
        for i in range(search.getPaths().getLength()):
            path = search.getPaths()[i]
            for j in range(path.getLength()):
                field = path.getNode(j).getField("on")
                if field is not None:
                    states.append(bool(field.getValue()))
                    break
        return states

    # GH-33588
    def test_dressup_gizmos_return_after_a_too_large_size(self):
        from PySide import QtWidgets

        params = FreeCAD.ParamGet("User parameter:BaseApp/Preferences/Gui/Gizmos")
        if not params.GetBool("EnableGizmos", True):
            self.skipTest("gizmos are disabled")
        for kind, spin_name in (("Chamfer", "chamferSize"), ("Fillet", "filletRadius")):
            with self.subTest(kind=kind):
                body = self.doc.addObject("PartDesign::Body", "Body")
                box = body.newObject("PartDesign::AdditiveBox", "Box")
                box.Length = box.Width = box.Height = 0.9
                self.doc.recompute()
                FreeCADGui.activeView().setActiveObject("pdbody", body)
                FreeCADGui.Selection.clearSelection()
                FreeCADGui.Selection.addSelection(box, "Edge1")
                FreeCADGui.runCommand("PartDesign_" + kind)
                self.flush(200)
                feature = [o for o in body.Group if o.TypeId == "PartDesign::" + kind][0]
                self.assertFalse(feature.isValid())  # 1 mm default is too large
                spin = FreeCADGui.getMainWindow().findChild(QtWidgets.QAbstractSpinBox, spin_name)
                spin.setProperty("rawValue", 0.3)
                self.flush(200)
                self.assertTrue(feature.isValid())
                states = self.dragger_switches()
                self.assertTrue(states and all(states), states)
                FreeCADGui.Control.activeTaskDialog().reject()
                self.flush(100)

    # GH-29587 (the sketch group carried the datum group's texts)
    def test_sketch_group_command_has_its_own_texts(self):
        info = FreeCADGui.Command.get("PartDesign_CompSketches").getInfo()
        self.assertNotIn("Datum", info["menuText"])
        self.assertNotIn("datum", info["toolTip"])
        self.assertEqual(info["whatsThis"], "PartDesign_CompSketches")

    # GH-31068
    def test_new_features_take_the_body_line_width_and_point_size(self):
        body = self.doc.addObject("PartDesign::Body", "Body")
        FreeCADGui.activeView().setActiveObject("pdbody", body)
        sketch = body.newObject("Sketcher::SketchObject", "Sketch")
        sketch.AttachmentSupport = [(body.Origin.OriginFeatures[3], "")]
        sketch.MapMode = "FlatFace"
        sketch.addGeometry(Part.Circle(FreeCAD.Vector(0, 0, 0), FreeCAD.Vector(0, 0, 1), 5))
        self.doc.recompute()
        body.ViewObject.LineWidth = 5
        body.ViewObject.PointSize = 7
        FreeCADGui.Selection.clearSelection()
        FreeCADGui.Selection.addSelection(sketch)
        FreeCADGui.runCommand("PartDesign_Pad")
        self.flush(100)
        FreeCADGui.Control.activeTaskDialog().accept()
        self.flush(100)
        FreeCADGui.runCommand("PartDesign_CompPrimitiveSubtractive", 0)
        self.flush(100)
        FreeCADGui.Control.activeTaskDialog().accept()
        self.flush(100)
        features = [o for o in body.Group if o.isDerivedFrom("PartDesign::Feature")]
        self.assertEqual(len(features), 2)
        for feature in features:
            self.assertEqual(feature.ViewObject.LineWidth, 5, feature.Name)
            self.assertEqual(feature.ViewObject.PointSize, 7, feature.Name)

    # GH-26419
    def test_pattern_ok_applies_changes_made_with_recompute_on_change_off(self):
        from PySide import QtWidgets

        body = self.doc.addObject("PartDesign::Body", "Body")
        FreeCADGui.activeView().setActiveObject("pdbody", body)
        disc = body.newObject("PartDesign::AdditiveCylinder", "Disc")
        disc.Radius, disc.Height = 30, 5
        hole = body.newObject("PartDesign::SubtractiveCylinder", "Hole")
        hole.Radius, hole.Height = 2, 5
        hole.Placement.Base = FreeCAD.Vector(20, 0, 0)
        pattern = body.newObject("PartDesign::PolarPattern", "Pattern")
        pattern.Originals = [hole]
        pattern.Axis = (body.Origin.OriginFeatures[2], [""])
        pattern.Occurrences = 2
        self.doc.recompute()
        two_holes = pattern.Shape.Volume
        FreeCADGui.ActiveDocument.setEdit(pattern.Name)
        self.flush(200)
        window = FreeCADGui.getMainWindow()
        [
            b
            for b in window.findChildren(QtWidgets.QCheckBox, "checkBoxUpdateView")
            if b.isVisible()
        ][0].setChecked(False)
        spin = [
            s for s in window.findChildren(QtWidgets.QSpinBox, "spinOccurrences") if s.isVisible()
        ][0]
        spin.stepUp()
        spin.stepUp()
        self.flush(200)
        FreeCADGui.Control.activeTaskDialog().accept()
        self.flush(200)
        self.assertEqual(pattern.Occurrences, 4)
        self.assertAlmostEqual(two_holes - pattern.Shape.Volume, 2 * 5 * 3.14159265 * 4, delta=0.01)

    def hole_thread_clipper(self, body):
        from pivy import coin

        search = coin.SoSearchAction()
        search.setType(coin.SoClipPlane.getClassTypeId())
        search.setInterest(coin.SoSearchAction.ALL)
        search.apply(body.ViewObject.RootNode)
        self.assertEqual(search.getPaths().getLength(), 1)
        path = search.getPaths().get(0)
        separator = path.getNodeFromTail(1)
        points = []
        for i in range(separator.getNumChildren()):
            child = separator.getChild(i)
            if child.isOfType(coin.SoCoordinate3.getClassTypeId()):
                points = [child.point[k].getValue() for k in range(child.point.getNum())]
        return path.getTail(), points

    # GH-33321
    def test_reversed_hole_cosmetic_thread_is_clipped_at_its_end(self):
        body = self.doc.addObject("PartDesign::Body", "Body")
        box = body.newObject("PartDesign::AdditiveBox", "Box")
        box.Length = box.Width = box.Height = 20
        sketch = body.newObject("Sketcher::SketchObject", "SketchHole")
        sketch.AttachmentSupport = [(body.Origin.OriginFeatures[3], "")]
        sketch.MapMode = "FlatFace"
        sketch.addGeometry(Part.Circle(FreeCAD.Vector(10, 10, 0), FreeCAD.Vector(0, 0, 1), 1))
        self.doc.recompute()
        # the sketch normal points out of the box: only the reversed hole goes into it
        hole = body.newObject("PartDesign::Hole", "Hole")
        hole.Profile = sketch
        hole.ThreadType = "ISOMetricProfile"
        hole.ThreadSize = "M6x1.0"
        hole.Threaded = True
        hole.CosmeticThread = True
        hole.Depth = 10
        hole.Reversed = True
        self.doc.recompute()
        self.flush(100)
        clipper, _ = self.hole_thread_clipper(body)
        self.assertFalse(clipper.on.getValue(), "Hole Depth threads are not clipped")

        hole.ThreadDepthType = "Dimension"
        hole.ThreadDepth = 4
        self.doc.recompute()
        self.flush(100)
        clipper, points = self.hole_thread_clipper(body)
        self.assertTrue(clipper.on.getValue())
        plane = clipper.plane.getValue()
        normal = plane.getNormal()
        distance = plane.getDistanceFromOrigin()

        def visible(p):
            return sum(n * c for n, c in zip(normal, p)) - distance >= -1e-6

        inside = [p for p in points if p[2] < 4 - 1e-3]
        beyond = [p for p in points if p[2] > 4 + 1e-3]
        self.assertTrue(inside and beyond)
        self.assertTrue(all(visible(p) for p in inside))
        self.assertFalse(any(visible(p) for p in beyond))

    def thread_texture_points(self, body):
        from pivy import coin

        search = coin.SoSearchAction()
        search.setType(coin.SoTexture2.getClassTypeId())
        search.setInterest(coin.SoSearchAction.ALL)
        search.apply(body.ViewObject.RootNode)
        if not search.getPaths().getLength():
            return []
        separator = search.getPaths()[0].getNodeFromTail(1)
        for i in range(separator.getNumChildren()):
            child = separator.getChild(i)
            if child.isOfType(coin.SoCoordinate3.getClassTypeId()):
                return [child.point[k].getValue() for k in range(child.point.getNum())]
        return []

    # GH-30353
    def test_cosmetic_thread_of_moved_box_and_its_xy_mirror(self):
        body = self.doc.addObject("PartDesign::Body", "Body")
        box = body.newObject("PartDesign::AdditiveBox", "Box")
        box.Length = box.Width = box.Height = 40
        box.Placement.Base = FreeCAD.Vector(-20, -20, -20)
        self.doc.recompute()
        sketch = body.newObject("Sketcher::SketchObject", "Sketch")
        sketch.AttachmentSupport = [(box, "Face6")]
        sketch.MapMode = "FlatFace"
        sketch.addGeometry(Part.Circle(FreeCAD.Vector(10, 10, 0), FreeCAD.Vector(0, 0, 1), 1))
        hole = body.newObject("PartDesign::Hole", "Hole")
        hole.Profile = sketch
        hole.ThreadType = "ISOMetricProfile"
        hole.ThreadSize = "M6x1.0"
        hole.Threaded = True
        hole.CosmeticThread = True
        hole.Depth = 8
        self.doc.recompute()
        self.flush(100)
        # the hole's placement is the box's: its locations must be moved into the body
        self.assertTrue(self.thread_texture_points(body))
        mirrored = body.newObject("PartDesign::Mirrored", "Mirrored")
        mirrored.Originals = [hole]
        mirrored.MirrorPlane = (body.Origin.OriginFeatures[3], [""])
        self.doc.recompute()
        self.flush(100)
        points = self.thread_texture_points(body)
        self.assertTrue(any(p[2] > 0 for p in points) and any(p[2] < 0 for p in points))

    # GH-28953
    def test_new_pipe_and_loft_do_not_report_missing_input(self):
        body = self.doc.addObject("PartDesign::Body", "Body")
        sketch = body.newObject("Sketcher::SketchObject", "Sketch")
        sketch.AttachmentSupport = [(body.Origin.OriginFeatures[3], "")]
        sketch.MapMode = "FlatFace"
        sketch.addGeometry(Part.Circle(FreeCAD.Vector(0, 0, 0), FreeCAD.Vector(0, 0, 1), 5))
        box = body.newObject("PartDesign::AdditiveBox", "Box")
        self.doc.recompute()
        for command, kind in (
            ("PartDesign_AdditivePipe", "PartDesign::AdditivePipe"),
            ("PartDesign_AdditiveLoft", "PartDesign::AdditiveLoft"),
            ("PartDesign_SubtractivePipe", "PartDesign::SubtractivePipe"),
            ("PartDesign_SubtractiveLoft", "PartDesign::SubtractiveLoft"),
        ):
            FreeCADGui.Selection.clearSelection()
            FreeCADGui.Selection.addSelection(sketch)
            FreeCADGui.runCommand(command)
            self.flush(100)
            feature = [o for o in self.doc.Objects if o.TypeId == kind][0]
            self.assertNotIn("Invalid", feature.State, kind)
            if FreeCADGui.Control.activeDialog():
                FreeCADGui.Control.closeDialog()
            self.flush(100)
            self.doc.removeObject(feature.Name)
            self.doc.recompute()

    # GH-22810
    def test_boolean_command_does_not_take_features_of_the_active_body_as_tools(self):
        def pad_body(name, low, high, height):
            body = self.doc.addObject("PartDesign::Body", name)
            sketch = body.newObject("Sketcher::SketchObject", name + "Sketch")
            sketch.AttachmentSupport = [(body.Origin.OriginFeatures[3], "")]
            sketch.MapMode = "FlatFace"
            points = [(low, low), (high, low), (high, high), (low, high)]
            for start, end in zip(points, points[1:] + points[:1]):
                sketch.addGeometry(
                    Part.LineSegment(FreeCAD.Vector(*start, 0), FreeCAD.Vector(*end, 0))
                )
            self.doc.recompute()
            pad = body.newObject("PartDesign::Pad", name + "Pad")
            pad.Profile = sketch
            pad.Length = height
            self.doc.recompute()
            return body, pad

        bottom, _ = pad_body("Bottom", 0, 20, 5)
        top, top_pad = pad_body("Top", 5, 15, 10)
        binder = top.newObject("PartDesign::SubShapeBinder", "Binder")
        binder.Support = [(bottom, "")]
        self.doc.recompute()
        FreeCADGui.ActiveDocument.ActiveView.setActiveObject("pdbody", top)
        FreeCADGui.Selection.clearSelection()
        FreeCADGui.Selection.addSelection(binder)
        FreeCADGui.Selection.addSelection(top_pad)
        FreeCADGui.runCommand("PartDesign_Boolean")
        self.flush(200)
        boolean = [o for o in self.doc.Objects if o.TypeId == "PartDesign::Boolean"][0]
        self.assertEqual([tool.Name for tool in boolean.Group], [binder.Name])
        self.assertEqual(boolean.BaseFeature, top_pad)
        self.assertIn(top_pad, top.Group)
        self.assertTrue(boolean.isValid())
        self.assertAlmostEqual(boolean.Shape.Volume, 20 * 20 * 5 + 10 * 10 * 5)
