# SPDX-License-Identifier: LGPL-2.1-or-later

import unittest

import FreeCAD
import Points

try:
    import ReverseEngineering
except ImportError:
    ReverseEngineering = None


@unittest.skipIf(ReverseEngineering is None, "ReverseEngineering is not available")
class TestReverseEngineering(unittest.TestCase):
    def _points(self):
        cloud = Points.Points()
        cloud.addPoints(
            [FreeCAD.Vector(i, j, 0.01 * ((i * j) % 3)) for i in range(5) for j in range(5)]
        )
        return cloud

    def test_normal_estimation_default_neighbourhood(self):
        if not hasattr(ReverseEngineering, "normalEstimation"):
            self.skipTest("built without PCL features")
        normals = ReverseEngineering.normalEstimation(self._points())
        self.assertEqual(len(normals), 25)

    def test_view_triangulation_needs_the_image_size(self):
        if not hasattr(ReverseEngineering, "viewTriangulation"):
            self.skipTest("built without PCL surface")
        with self.assertRaises(TypeError):
            ReverseEngineering.viewTriangulation(self._points())
