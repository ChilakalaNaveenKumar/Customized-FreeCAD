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

    def test_rotated_boolean_keeps_its_placement(self):
        # Issue #33826 - a fusion of rotated cuts lost the rotation of the cuts
        doc = FreeCAD.newDocument("ExportCSGBoolean")
        box = doc.addObject("Part::Box", "Box")
        sphere = doc.addObject("Part::Sphere", "Sphere")
        cut = doc.addObject("Part::Cut", "Cut")
        cut.Base = box
        cut.Tool = sphere
        cut.Placement = FreeCAD.Placement(FreeCAD.Vector(0, 0, 0), FreeCAD.Rotation(0, 0, 45))
        doc.recompute()
        text = self._export(cut)
        self.assertIn("multmatrix", text)
        self.assertEqual(text.count("{"), text.count("}"))
        FreeCAD.closeDocument(doc.Name)
