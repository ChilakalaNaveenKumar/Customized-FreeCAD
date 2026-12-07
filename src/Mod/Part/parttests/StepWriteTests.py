# SPDX-License-Identifier: LGPL-2.1-or-later

import os
import tempfile
import unittest

import FreeCAD
import Part
from FreeCAD import Base

V = Base.Vector


class PartStepWriteTests(unittest.TestCase):
    # GH-26161
    def test_round_corner_sweep_with_a_face_reaching_its_axis_keeps_its_volume_in_step(self):
        spine = Part.Wire(Part.makePolygon([V(-20, 0, 15), V(0, 0, 15), V(0, 0, 35)]))
        profile = Part.Wire(Part.makeCircle(4, V(-20, 0, 15), V(1, 0, 0)))
        pipe = Part.BRepOffsetAPI.MakePipeShell(spine)
        pipe.setTransitionMode(2)  # round corner
        pipe.add(profile)
        pipe.build()
        pipe.makeSolid()
        solid = pipe.shape()
        self.assertIn("SurfaceOfRevolution", [type(f.Surface).__name__ for f in solid.Faces])
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "bend.step")
            solid.exportStep(path)
            back = Part.read(path)
        self.assertAlmostEqual(back.Volume, solid.Volume, places=3)
        self.assertAlmostEqual(back.Area, solid.Area, places=3)
