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
