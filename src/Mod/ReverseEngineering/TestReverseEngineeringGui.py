# SPDX-License-Identifier: LGPL-2.1-or-later

import unittest

import FreeCAD

try:
    import FreeCADGui
    import Mesh
    from PySide import QtCore, QtWidgets
except ImportError:
    FreeCADGui = None


def _pump(ms=30):
    loop = QtCore.QEventLoop()
    QtCore.QTimer.singleShot(ms, loop.quit)
    loop.exec_()


@unittest.skipIf(FreeCADGui is None or FreeCADGui.getMainWindow() is None, "GUI not available")
class ReverseEngineeringGuiTest(unittest.TestCase):
    def setUp(self):
        FreeCADGui.activateWorkbench("ReverseEngineeringWorkbench")
        self.meshDoc = FreeCAD.newDocument("ReenMesh")
        self.otherDoc = FreeCAD.newDocument("ReenOther")
        # two separate triangles: two components, and open borders
        self.mesh = self.meshDoc.addObject("Mesh::Feature", "Mesh")
        self.mesh.Mesh = Mesh.Mesh(
            [
                [(0, 0, 0), (10, 0, 0), (0, 10, 0)],
                [(20, 0, 0), (30, 0, 0), (20, 10, 0)],
            ]
        )
        self.meshDoc.recompute()
        FreeCADGui.setActiveDocument(self.meshDoc.Name)
        FreeCADGui.Selection.clearSelection()
        FreeCADGui.Selection.addSelection(self.meshDoc.Name, self.mesh.Name)

    def tearDown(self):
        FreeCADGui.Selection.clearSelection()
        FreeCAD.closeDocument(self.meshDoc.Name)
        FreeCAD.closeDocument(self.otherDoc.Name)

    def testSegmentationFromComponentsUsesDocumentOfMesh(self):
        # PIT-P1382
        FreeCADGui.runCommand("Reen_SegmentationFromComponents")
        self.assertTrue(any(o.TypeId == "App::DocumentObjectGroup" for o in self.meshDoc.Objects))
        self.assertEqual(len(self.otherDoc.Objects), 0)

    def testMeshBoundaryUsesDocumentOfMesh(self):
        # PIT-P1382
        FreeCADGui.runCommand("Reen_MeshBoundary")
        self.assertEqual(len(self.meshDoc.Objects), 2)
        self.assertEqual(len(self.otherDoc.Objects), 0)
