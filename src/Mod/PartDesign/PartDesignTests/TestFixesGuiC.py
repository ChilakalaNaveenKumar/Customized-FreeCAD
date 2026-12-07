# SPDX-License-Identifier: LGPL-2.1-or-later

import unittest

import FreeCAD
import FreeCADGui
import Part
import Sketcher
from PySide import QtCore, QtGui


class TestPartDesignFixesGuiC(unittest.TestCase):
    """More window tests for PartDesign GUI fixes (commands, task panels, dialogs)."""

    def setUp(self):
        self.doc = FreeCAD.newDocument("PartDesignFixesGuiC")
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
            loop.exec()

    # GH-14465 GH-30087
    def test_cross_reference_sketch_from_body_in_another_moved_part(self):
        part = self.doc.addObject("App::Part", "Part")
        part.Placement.Base = FreeCAD.Vector(100, 50, 20)
        source = self.doc.addObject("PartDesign::Body", "Body")
        part.addObject(source)
        box = source.newObject("PartDesign::AdditiveBox", "Box")
        box.Length = box.Width = box.Height = 10
        self.doc.recompute()
        body = self.doc.addObject("PartDesign::Body", "Body")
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
                dialog.findChild(QtGui.QRadioButton, "radioXRef").setChecked(True)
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
            o for o in set(self.doc.Objects) - before if o.isDerivedFrom("Sketcher::SketchObject")
        ][0]
        origin = sketch.getGlobalPlacement().Base
        self.assertAlmostEqual(origin.x, 100, delta=1e-6)
        self.assertAlmostEqual(origin.y, 50, delta=1e-6)
        self.assertAlmostEqual(origin.z, 30, delta=1e-6)

    def accept_choosing(self, radio, task=None):
        """Accept the active task panel and pick a radio button in the copy dialog it opens."""
        state = {"seen": 0}

        def choose():
            dialog = QtGui.QApplication.activeModalWidget()
            if dialog and not state["seen"]:
                state["seen"] = 1
                dialog.findChild(QtGui.QRadioButton, radio).setChecked(True)
                dialog.accept()

        timer = QtCore.QTimer()
        timer.timeout.connect(choose)
        timer.start(20)
        (task or FreeCADGui.Control.activeTaskDialog()).accept()
        self.flush(200)
        timer.stop()
        return state["seen"]

    # PIT-P0629
    def test_pipe_accept_copies_spine_and_auxiliary_spine_from_outside_the_body(self):
        body = self.doc.addObject("PartDesign::Body", "Body")
        profile = body.newObject("Sketcher::SketchObject", "Profile")
        profile.AttachmentSupport = (self.doc.getObject("XY_Plane"), [""])
        profile.MapMode = "FlatFace"
        profile.addGeometry(Part.Circle(FreeCAD.Vector(0, 0, 0), FreeCAD.Vector(0, 0, 1), 2))
        spine = self.doc.addObject("Sketcher::SketchObject", "Spine")
        spine.AttachmentSupport = (self.doc.getObject("XZ_Plane"), [""])
        spine.MapMode = "FlatFace"
        spine.addGeometry(Part.LineSegment(FreeCAD.Vector(0, 0, 0), FreeCAD.Vector(0, 20, 0)))
        aux = self.doc.addObject("Sketcher::SketchObject", "Aux")
        aux.AttachmentSupport = (self.doc.getObject("XZ_Plane"), [""])
        aux.MapMode = "FlatFace"
        aux.addGeometry(Part.LineSegment(FreeCAD.Vector(5, 0, 0), FreeCAD.Vector(5, 20, 0)))
        self.doc.recompute()
        FreeCADGui.activeView().setActiveObject("pdbody", body)
        FreeCADGui.Selection.clearSelection()
        FreeCADGui.Selection.addSelection(profile)
        FreeCADGui.runCommand("PartDesign_AdditivePipe")
        self.flush(200)
        pipe = [o for o in self.doc.Objects if o.isDerivedFrom("PartDesign::Pipe")][0]
        pipe.Spine = (spine, [])
        pipe.AuxiliarySpine = (aux, [])
        self.assertEqual(self.accept_choosing("radioIndependent"), 1, "no copy dialog")
        self.assertIsNotNone(pipe.Spine[0])
        self.assertIsNotNone(pipe.AuxiliarySpine[0])
        self.assertNotEqual(pipe.Spine[0].Name, spine.Name)
        self.assertNotEqual(pipe.AuxiliarySpine[0].Name, aux.Name)
        self.assertIn(pipe.Spine[0], body.Group)
        self.assertIn(pipe.AuxiliarySpine[0], body.Group)
