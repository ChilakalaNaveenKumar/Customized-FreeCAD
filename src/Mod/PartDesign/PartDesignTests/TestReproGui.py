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
