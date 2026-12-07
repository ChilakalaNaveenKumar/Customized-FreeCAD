# SPDX-License-Identifier: LGPL-2.1-or-later

"""Tests for Draft fixes that had no test when they were made."""

import FreeCAD as App
import Part
from FreeCAD import Vector

from drafttests import test_base


class DraftOcaRegressions(test_base.DraftTestCaseNoDoc):  # PIT-P0349
    """The OCA importer used functions that do not exist."""

    def setUp(self):
        super().setUp()
        import importOCA

        self.oca = importOCA
        self.saved = getattr(importOCA, "objects", None)

    def tearDown(self):
        self.oca.objects = self.saved
        super().tearDown()

    def test_point_on_a_curve_is_the_nearest_point(self):
        circle = Part.Circle()
        circle.Radius = 5
        self.oca.objects = {"P1": Vector(10, 0, 0), "C1": circle}
        point = self.oca.getpoint(["P1", "C1"])
        self.assertAlmostEqual((point - Vector(5, 0, 0)).Length, 0, places=5)

    def test_point_of_a_circle_is_its_centre(self):
        circle = Part.Circle()
        circle.Center = Vector(3, 4, 0)
        self.oca.objects = {"C1": circle.toShape()}
        point = self.oca.getpoint(["C1"])
        self.assertAlmostEqual((point - Vector(3, 4, 0)).Length, 0, places=5)

    def test_circle_from_two_points_has_their_distance_as_radius(self):
        self.oca.objects = {"P1": Vector(0, 0, 0), "P2": Vector(3, 4, 0)}
        arc = self.oca.getarc(["P1", "P2"])
        self.assertAlmostEqual(arc.Curve.Radius, 5, places=5)
