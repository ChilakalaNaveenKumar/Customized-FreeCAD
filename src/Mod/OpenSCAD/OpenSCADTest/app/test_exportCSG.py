# SPDX-License-Identifier: LGPL-2.1-or-later

import os
import tempfile
import unittest

import FreeCAD
import exportCSG


class TestExportCSG(unittest.TestCase):
    def _export(self, obj):
        with tempfile.TemporaryDirectory() as tmp:
            filename = os.path.join(tmp, "out.csg")
            exportCSG.export([obj], filename)
            with open(filename, encoding="utf-8") as f:
                return f.read()

    def test_placed_sphere_closes_its_multmatrix_block(self):
        doc = FreeCAD.newDocument("ExportCSG")
        sphere = doc.addObject("Part::Sphere", "Sphere")
        sphere.Placement = FreeCAD.Placement(FreeCAD.Vector(10, 0, 0), FreeCAD.Rotation(0, 0, 30))
        doc.recompute()
        text = self._export(sphere)
        self.assertEqual(text.count("{"), text.count("}"))
        FreeCAD.closeDocument(doc.Name)
