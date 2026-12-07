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

    def test_text_is_translated_before_it_is_formatted(self):  # GH-33385
        """translate() must get the literal text: formatted text is never found in a catalogue"""
        import ast
        import glob
        import os

        def literal(node):
            if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
                return literal(node.left) and literal(node.right)
            return isinstance(node, ast.Constant)

        found = []
        folder = os.path.dirname(os.path.abspath(os.path.dirname(__file__)))
        for path in glob.glob(os.path.join(folder, "**", "*.py"), recursive=True):
            with open(path, encoding="utf8") as source:
                tree = ast.parse(source.read())
            for node in ast.walk(tree):
                name = getattr(getattr(node, "func", None), "id", None) or getattr(
                    getattr(node, "func", None), "attr", None
                )
                if name not in ("translate", "QT_TRANSLATE_NOOP") or len(node.args) < 2:
                    continue
                text = node.args[1]
                formatted = isinstance(text, (ast.JoinedStr, ast.BinOp)) and not literal(text)
                if isinstance(text, ast.Call) and getattr(text.func, "attr", "") == "format":
                    formatted = True
                if formatted:
                    found.append("%s:%d" % (os.path.relpath(path, folder), node.lineno))
        self.assertEqual(found, [])


class DraftPointFrames(test_base.DraftTestCaseDoc):  # PIT-P0403
    """make_wire takes global points, make_bspline/make_bez_curve take local ones."""

    def test_point_frames_with_a_placement(self):
        import Draft

        pl = App.Placement(Vector(10, 0, 0), App.Rotation())
        pts = [Vector(10, 0, 0), Vector(20, 5, 0), Vector(30, 0, 0)]
        wire = Draft.make_wire(pts, placement=pl)
        self.assertAlmostEqual((wire.Points[0] - Vector(0, 0, 0)).Length, 0, places=6)
        for obj in (Draft.make_bspline(pts, placement=pl), Draft.make_bez_curve(pts, placement=pl)):
            self.assertAlmostEqual((obj.Points[0] - pts[0]).Length, 0, places=6)
        for f in (Draft.make_wire, Draft.make_bspline, Draft.make_bez_curve):
            self.assertIn("coordinates", f.__doc__)
