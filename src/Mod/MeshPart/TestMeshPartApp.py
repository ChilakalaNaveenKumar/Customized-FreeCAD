# SPDX-License-Identifier: LGPL-2.1-or-later

import os
import tempfile
import unittest

import FreeCAD as App
import Mesh
import MeshPart
import Part


class MeshPartBareShape(unittest.TestCase):
    def testMeshFromBareShape(self):
        # PIT-P1332: a lone shape argument reaches the bare-shape mesher
        mesh = MeshPart.meshFromShape(Part.makeBox(1, 2, 3))
        self.assertGreaterEqual(mesh.CountFacets, 12)
        self.assertAlmostEqual(mesh.Volume, 6.0, places=3)

    def testProjectionLeavesNoDebugFilesBehind(self):
        # PIT-P1337: projecting a curve onto a mesh writes nothing into the current directory
        mesh = Mesh.createBox(10, 10, 10)
        edge = Part.makeLine(App.Vector(-1, 5, 11), App.Vector(11, 5, 11))
        previous = os.getcwd()
        with tempfile.TemporaryDirectory() as tmp:
            os.chdir(tmp)
            try:
                MeshPart.projectShapeOnMesh(edge, mesh, 2.0)
                self.assertEqual([n for n in os.listdir(tmp) if n.endswith(".asc")], [])
            finally:
                os.chdir(previous)
