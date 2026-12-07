# SPDX-License-Identifier: LGPL-2.1-or-later

import os
import unittest

import FreeCAD
import FreeCADGui
import Part
from PySide import QtCore, QtGui


class TestPartDesignReproGuiB(unittest.TestCase):
    """Window tests for PartDesign bugs rebuilt from issue reports (lane B)."""

    def setUp(self):
        self.doc = FreeCAD.newDocument("PartDesignReproGuiB")
        FreeCADGui.activateWorkbench("PartDesignWorkbench")
        # never leave a modal dialog on the screen
        self.ticks = 0
        self.watchdog = QtCore.QTimer()
        self.watchdog.timeout.connect(self.closeModal)
        self.watchdog.start(500)
        self.flush(50)

    def closeModal(self):
        self.ticks += 1
        modal = QtGui.QApplication.activeModalWidget()
        if modal:
            modal.close()
        if self.ticks > 240:
            os._exit(1)

    def tearDown(self):
        self.watchdog.stop()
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

    # GH-31587, GH-29052
    def test_new_sketch_on_a_face_picked_through_a_link_from_another_file(self):
        """The sketch attaches to the body's own face and opens for editing"""
        import tempfile

        folder = tempfile.mkdtemp()
        part = FreeCAD.newDocument("PartB")
        body = part.addObject("PartDesign::Body", "Body")
        sketch = body.newObject("Sketcher::SketchObject", "Sketch")
        sketch.AttachmentSupport = [(part.getObject("XY_Plane"), "")]
        sketch.MapMode = "FlatFace"
        pts = [FreeCAD.Vector(x, y, 0) for x, y in ((0, 0), (40, 0), (40, 30), (0, 30))]
        for i in range(4):
            sketch.addGeometry(Part.LineSegment(pts[i], pts[(i + 1) % 4]))
        pad = body.newObject("PartDesign::Pad", "Pad")
        pad.Profile = sketch
        pad.Length = 10
        part.recompute()
        part.saveAs(os.path.join(folder, "PartB.FCStd"))
        self.doc.saveAs(os.path.join(folder, "Asm.FCStd"))
        link = self.doc.addObject("App::Link", "Link")
        link.LinkedObject = body
        self.doc.recompute()
        try:
            FreeCADGui.setActiveDocument(self.doc.Name)
            view = FreeCADGui.ActiveDocument.ActiveView
            view.setActiveObject("pdbody", link, "")
            self.flush(50)
            top = max(range(len(pad.Shape.Faces)), key=lambda i: pad.Shape.Faces[i].CenterOfMass.z)
            FreeCADGui.Selection.clearSelection()
            FreeCADGui.Selection.addSelection(self.doc.Name, "Link", "Face%d" % (top + 1))
            before = [o.Name for o in part.Objects]
            FreeCADGui.runCommand("PartDesign_NewSketch", 0)
            self.flush(300)
            new = [o for o in part.Objects if o.Name not in before]
            self.assertEqual(len(new), 1)
            self.assertEqual(new[0].AttachmentSupport, [(pad, ("Face%d" % (top + 1),))])
            self.assertEqual(sketch.AttachmentSupport[0][0].Name, "XY_Plane")
            self.assertEqual(new[0].MapMode, "FlatFace")
            self.assertAlmostEqual(new[0].Placement.Base.z, 10, 6)
            edited = FreeCADGui.ActiveDocument.getInEdit()
            self.assertIsNotNone(edited)
            self.assertEqual(edited.Object, new[0])
        finally:
            gui_doc = FreeCADGui.getDocument(self.doc.Name)
            if gui_doc.getInEdit():
                gui_doc.resetEdit()
            if FreeCADGui.Control.activeDialog():
                FreeCADGui.Control.closeDialog()
            self.flush(100)
            self.doc.removeObject("Link")
            FreeCAD.closeDocument(part.Name)

    # GH-34593
    def test_ok_during_a_recompute_keeps_the_dialog(self):
        """OK pressed while the document recomputes does not close the dialog under it"""
        body = self.doc.addObject("PartDesign::Body", "Body")
        sketch = body.newObject("Sketcher::SketchObject", "Sketch")
        sketch.AttachmentSupport = (self.doc.getObject("XY_Plane"), [""])
        sketch.MapMode = "FlatFace"
        sketch.addGeometry(Part.Circle(FreeCAD.Vector(0, 0, 0), FreeCAD.Vector(0, 0, 1), 5))
        pad = body.newObject("PartDesign::Pad", "Pad")
        pad.Profile = sketch
        pad.Length = 10
        seen = []

        class PressOk:
            """Stands for the event loop that runs inside a long recompute"""

            armed = False

            def __init__(self, obj):
                obj.Proxy = self

            def execute(self, obj):
                if not PressOk.armed:
                    return
                PressOk.armed = False
                for box in FreeCADGui.getMainWindow().findChildren(QtGui.QDialogButtonBox):
                    ok = box.button(QtGui.QDialogButtonBox.Ok)
                    if ok and ok.isVisible():
                        ok.click()
                        seen.append(bool(FreeCADGui.Control.activeDialog()))

        late = self.doc.addObject("Part::FeaturePython", "Late")
        PressOk(late)
        late.addProperty("App::PropertyLink", "Source")
        late.Source = body
        self.doc.recompute()
        gui_doc = FreeCADGui.getDocument(self.doc.Name)
        gui_doc.setEdit(pad.Name)
        self.flush(300)
        self.assertTrue(FreeCADGui.Control.activeDialog())
        pad.Length = 12
        late.touch()
        PressOk.armed = True
        self.doc.recompute()
        self.flush(200)
        self.assertEqual(seen, [True], "OK closed the dialog inside the recompute")
        self.assertTrue(FreeCADGui.Control.activeDialog())
        self.assertIsNotNone(gui_doc.getInEdit())
        # outside the recompute OK works as usual
        for box in FreeCADGui.getMainWindow().findChildren(QtGui.QDialogButtonBox):
            ok = box.button(QtGui.QDialogButtonBox.Ok)
            if ok and ok.isVisible():
                ok.click()
                break
        self.flush(200)
        self.assertFalse(FreeCADGui.Control.activeDialog())
        self.assertTrue(pad.isValid())

    # GH-21699
    def test_transformed_pipe_with_a_sharp_corner_warns_once(self):
        body = self.doc.addObject("PartDesign::Body", "Body")
        profile = body.newObject("Sketcher::SketchObject", "Profile")
        profile.AttachmentSupport = (self.doc.XY_Plane, [""])
        profile.MapMode = "FlatFace"
        profile.addGeometry(Part.Circle(FreeCAD.Vector(), FreeCAD.Vector(0, 0, 1), 2))
        spine = body.newObject("Sketcher::SketchObject", "Spine")
        spine.AttachmentSupport = (self.doc.XZ_Plane, [""])
        spine.MapMode = "FlatFace"
        corner = FreeCAD.Vector(0, 40, 0)
        spine.addGeometry(Part.LineSegment(FreeCAD.Vector(), corner))
        spine.addGeometry(Part.LineSegment(corner, FreeCAD.Vector(40, 40, 0)))
        pipe = body.newObject("PartDesign::AdditivePipe", "Pipe")
        pipe.Profile = profile
        pipe.Spine = spine
        pipe.Transition = "Transformed"
        report = FreeCADGui.getMainWindow().findChild(QtGui.QTextEdit, "Report view")
        before = len(report.toPlainText())
        self.doc.recompute()
        self.flush(200)
        self.assertTrue(pipe.isValid(), pipe.getStatusString())
        self.assertEqual(report.toPlainText()[before:].count("is not turned at the corners"), 1)
        # a smooth path or a corner transition has nothing to warn about
        before = len(report.toPlainText())
        pipe.Transition = "Right corner"
        self.doc.recompute()
        self.flush(200)
        self.assertTrue(pipe.isValid(), pipe.getStatusString())
        self.assertNotIn("is not turned at the corners", report.toPlainText()[before:])

    # GH-10494
    def test_self_crossing_profile_warns_once(self):
        """A Pocket whose sketch crosses itself keeps its partial shape and says so once"""
        body = self.doc.addObject("PartDesign::Body", "Body")
        box = body.newObject("PartDesign::AdditiveBox", "Box")
        box.Length, box.Width, box.Height = 20, 20, 20
        sketch = body.newObject("Sketcher::SketchObject", "BowTie")
        sketch.AttachmentSupport = (self.doc.XY_Plane, [""])
        sketch.MapMode = "FlatFace"
        points = [(4, 4), (16, 16), (16, 4), (4, 16)]
        for i, start in enumerate(points):
            end = points[(i + 1) % 4]
            sketch.addGeometry(Part.LineSegment(FreeCAD.Vector(*start), FreeCAD.Vector(*end)))
        pocket = body.newObject("PartDesign::Pocket", "Pocket")
        pocket.Profile = sketch
        pocket.Length = 5
        pocket.Reversed = True
        report = FreeCADGui.getMainWindow().findChild(QtGui.QTextEdit, "Report view")
        before = len(report.toPlainText())
        self.doc.recompute()
        self.flush(200)
        self.assertTrue(pocket.isValid(), pocket.getStatusString())
        self.assertTrue(pocket.Shape.isValid())
        volume = pocket.Shape.Volume
        self.assertLess(volume, 8000 - 1)
        text = report.toPlainText()[before:]
        self.assertEqual(text.count("crosses itself"), 1, text)
        self.assertIn("BowTie", text)
        # a profile that does not cross itself has nothing to warn about
        sketch.delGeometries(list(range(sketch.GeometryCount)))
        points = [(4, 4), (16, 4), (16, 16), (4, 16)]
        for i, start in enumerate(points):
            end = points[(i + 1) % 4]
            sketch.addGeometry(Part.LineSegment(FreeCAD.Vector(*start), FreeCAD.Vector(*end)))
        before = len(report.toPlainText())
        self.doc.recompute()
        self.flush(200)
        self.assertTrue(pocket.isValid(), pocket.getStatusString())
        self.assertAlmostEqual(pocket.Shape.Volume, 8000 - 12 * 12 * 5, 6)
        self.assertNotIn("crosses itself", report.toPlainText()[before:])

    # GH-26179
    def test_new_sketch_through_a_link_keeps_the_body_placement(self):
        """A new sketch made while the body is active through a link does not move the body"""
        body = self.doc.addObject("PartDesign::Body", "target")
        box = body.newObject("PartDesign::AdditiveBox", "Box")
        box.Length, box.Width, box.Height = 10, 10, 10
        body.Placement.Base = FreeCAD.Vector(0, 0, 20)
        link = self.doc.addObject("App::Link", "target001")
        link.LinkedObject = body
        link.Placement.Base = FreeCAD.Vector(50, 30, 0)
        self.doc.recompute()
        self.flush(50)
        view = FreeCADGui.ActiveDocument.ActiveView
        for activate in (False, True):
            with self.subTest(activate=activate):
                # with one body and no active body the command activates it through its link
                view.setActiveObject("pdbody", link if activate else None)
                FreeCADGui.Selection.clearSelection()
                FreeCADGui.Selection.addSelection(link)
                FreeCADGui.runCommand("PartDesign_NewSketch", 0)
                self.flush(200)
                self.assertEqual(body.Placement.Base, FreeCAD.Vector(0, 0, 20))
                self.assertEqual(link.Placement.Base, FreeCAD.Vector(50, 30, 0))
                gui_doc = FreeCADGui.getDocument(self.doc.Name)
                if gui_doc.getInEdit():
                    gui_doc.resetEdit()
                if FreeCADGui.Control.activeDialog():
                    FreeCADGui.Control.closeDialog()
                self.flush(50)

    # GH-23505
    def test_new_pad_is_never_shown_finished_before_its_preview(self):
        """The finished pad is not on screen between its creation and the transparent preview"""
        body = self.doc.addObject("PartDesign::Body", "Body")
        FreeCADGui.ActiveDocument.ActiveView.setActiveObject("pdbody", body)
        shown = []

        class Watch:
            """Records what is displayed whenever a pad gets a shape"""

            def slotChangedObject(self, obj, prop):
                if obj.TypeId == "PartDesign::Pad" and prop == "Shape" and not obj.Shape.isNull():
                    base = obj.BaseFeature
                    shown.append((obj.ViewObject.Visibility, base and base.ViewObject.Visibility))

        for name, height in (("Pad", 0), ("Pad001", 10)):
            sketch = body.newObject("Sketcher::SketchObject", "Sketch")
            sketch.AttachmentSupport = (self.doc.getObject("XY_Plane"), [""])
            sketch.MapMode = "FlatFace"
            sketch.AttachmentOffset.Base = FreeCAD.Vector(0, 0, height)
            points = [(0, 0), (30, 0), (30, 20), (0, 20)]
            for i in range(4):
                a, b = points[i], points[(i + 1) % 4]
                sketch.addGeometry(Part.LineSegment(FreeCAD.Vector(*a, 0), FreeCAD.Vector(*b, 0)))
            self.doc.recompute()
            self.flush(100)
            del shown[:]
            watch = Watch()
            FreeCAD.addDocumentObserver(watch)
            try:
                FreeCADGui.Selection.clearSelection()
                FreeCADGui.Selection.addSelection(sketch)
                FreeCADGui.runCommand("PartDesign_Pad")
            finally:
                FreeCAD.removeDocumentObserver(watch)
            pad = self.doc.getObject(name)
            self.assertIsNotNone(pad)
            self.assertTrue(FreeCADGui.Control.activeDialog())
            self.assertTrue(shown, "the pad was never computed")
            self.assertFalse(any(new for new, _ in shown), "finished pad displayed: %s" % shown)
            if pad.BaseFeature:
                self.assertTrue(all(old for _, old in shown), "nothing displayed: %s" % shown)
            # the dialog shows the preview, and accepting it shows the finished pad
            self.assertFalse(pad.ViewObject.Visibility)
            FreeCADGui.Control.activeTaskDialog().accept()
            self.flush(100)
            self.assertTrue(pad.ViewObject.Visibility)
            self.assertFalse(sketch.ViewObject.Visibility)
