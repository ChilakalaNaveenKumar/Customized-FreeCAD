# SPDX-License-Identifier: LGPL-2.1-or-later

import unittest
import FreeCAD
import Part
import Sketcher

from ProfileLib import Hexagon, RegularPolygon

App = FreeCAD


class TestSketcherPythonApi(unittest.TestCase):
    def setUp(self):
        self.doc = FreeCAD.newDocument("SketcherPythonApi")

    def tearDown(self):
        FreeCAD.closeDocument(self.doc.Name)

    def testConstraintInvalidPointPosRaises(self):
        c = Sketcher.Constraint("Coincident", 0, 1, 1, 1)
        for attr in ("FirstPos", "SecondPos", "ThirdPos"):
            with self.assertRaises(TypeError):
                setattr(c, attr, 99)

    def testExternalGeometryExtensionSetFlagWithoutArgumentRaises(self):
        ext = Sketcher.ExternalGeometryExtension()
        with self.assertRaises(TypeError):
            ext.setFlag()

    def testHexagonProfileIsClosedAtCreation(self):
        sketch = self.doc.addObject("Sketcher::SketchObject", "Sketch")
        Hexagon.makeHexagonSimple(sketch.Name)
        geo = sketch.Geometry
        self.assertEqual(len(geo), 6)
        for i in range(6):
            self.assertTrue(geo[i].EndPoint.isEqual(geo[(i + 1) % 6].StartPoint, 1e-6))

    def testHexagonProfileUnknownSketchRaises(self):
        with self.assertRaises(ValueError):
            Hexagon.makeHexagonSimple("NoSuchSketch")

    def testRegularPolygonStaysOnSketchPlane(self):
        sketch = self.doc.addObject("Sketcher::SketchObject", "Sketch")
        RegularPolygon.makeRegularPolygon(sketch, 5, App.Vector(1, 2, 7))
        for geo in sketch.Geometry:
            if isinstance(geo, Part.LineSegment):
                self.assertAlmostEqual(geo.StartPoint.z, 0)
                self.assertAlmostEqual(geo.EndPoint.z, 0)

    def testToPythonCommandsReproducesSketchWithInternalGeometry(self):
        sketch = self.doc.addObject("Sketcher::SketchObject", "Sketch")
        sketch.addGeometry(Part.LineSegment(App.Vector(0, 0, 0), App.Vector(5, 0, 0)))
        sketch.addGeometry(Part.Ellipse(App.Vector(10, 10, 0), 6, 3))
        sketch.exposeInternalGeometry(1)
        commands = sketch.toPythonCommands()
        self.assertFalse(any("exposeInternalGeometry" in c for c in commands))

        copy = self.doc.addObject("Sketcher::SketchObject", "Copy")
        scope = {"ActiveSketch": copy, "App": App, "Part": Part, "Sketcher": Sketcher}
        exec("\n".join(commands), scope)
        self.assertEqual(len(copy.Geometry), len(sketch.Geometry))
        self.assertEqual(len(copy.Constraints), len(sketch.Constraints))

    def testGeometryFacadeReplacesAndKeepsGeometry(self):
        facade = Sketcher.GeometryFacade(Part.LineSegment(App.Vector(0, 0, 0), App.Vector(1, 0, 0)))
        for i in range(1, 4):
            facade.Geometry = Part.Circle(App.Vector(i, 0, 0), App.Vector(0, 0, 1), i)
        self.assertAlmostEqual(facade.Geometry.Radius, 3)

    def testAddSymmetricCanAddSymmetryConstraints(self):
        sketch = self.doc.addObject("Sketcher::SketchObject", "Sketch")
        axis = sketch.addGeometry(Part.LineSegment(App.Vector(0, -5, 0), App.Vector(0, 5, 0)), True)
        line = sketch.addGeometry(Part.LineSegment(App.Vector(2, 0, 0), App.Vector(3, 1, 0)), False)
        sketch.addSymmetric([line], axis, 1, True)
        self.assertTrue(any(c.Type == "Symmetric" for c in sketch.Constraints))

    def testAddSymmetricDefaultAddsNoSymmetryConstraints(self):
        sketch = self.doc.addObject("Sketcher::SketchObject", "Sketch")
        axis = sketch.addGeometry(Part.LineSegment(App.Vector(0, -5, 0), App.Vector(0, 5, 0)), True)
        line = sketch.addGeometry(Part.LineSegment(App.Vector(2, 0, 0), App.Vector(3, 1, 0)), False)
        sketch.addSymmetric([line], axis, 1)
        self.assertFalse(any(c.Type == "Symmetric" for c in sketch.Constraints))

    def testFaceIsRefusedWhenOneOfItsEdgesIsAlreadyExternal(self):
        box = self.doc.addObject("Part::Box", "Box")
        self.doc.recompute()
        face = box.Shape.Face6
        edgeName = "Edge%d" % (
            1 + [i for i, e in enumerate(box.Shape.Edges) if e.isSame(face.Edges[0])][0]
        )
        sketch = self.doc.addObject("Sketcher::SketchObject", "Sketch")
        sketch.addExternal("Box", edgeName)
        count = len(sketch.ExternalGeo)
        with self.assertRaises(ValueError):
            sketch.addExternal("Box", "Face6")
        self.assertEqual(len(sketch.ExternalGeo), count)
        self.assertEqual(len(sketch.ExternalGeometry), 1)

    def testBSplineProjectionToPerpendicularSketchIsALine(self):
        spline = self.doc.addObject("Sketcher::SketchObject", "Spline")
        spline.Placement = App.Placement(App.Vector(), App.Rotation(0.5, 0.5, 0.5, 0.5))
        curve = Part.BSplineCurve()
        curve.interpolate(
            [App.Vector(x, y, 0) for x, y in ((0, 0), (5, 8), (10, 3), (15, 9), (20, 0))]
        )
        spline.addGeometry(curve)
        self.doc.recompute()
        bounds = spline.Shape.optimalBoundingBox(False, False)
        target = self.doc.addObject("Sketcher::SketchObject", "Target")
        target.Placement = App.Placement(App.Vector(), App.Rotation(App.Vector(1, 0, 0), 90))
        self.doc.recompute()
        target.addExternal("Spline", "Edge1")
        projected = target.ExternalGeo[-1]
        self.assertIsInstance(projected, Part.LineSegment)
        self.assertAlmostEqual(
            (projected.EndPoint - projected.StartPoint).Length, bounds.ZMax - bounds.ZMin, places=4
        )

    def testTrimDoesNotAddConstraintsImpliedBySymmetry(self):
        sketch = self.doc.addObject("Sketcher::SketchObject", "Sketch")
        circle = sketch.addGeometry(Part.Circle(App.Vector(), App.Vector(0, 0, 1), 10))
        lineA = sketch.addGeometry(Part.LineSegment(App.Vector(), App.Vector(6, 8, 0)))
        lineB = sketch.addGeometry(Part.LineSegment(App.Vector(), App.Vector(-6, 8, 0)))
        sketch.addConstraint(Sketcher.Constraint("Coincident", circle, 3, -1, 1))
        sketch.addConstraint(Sketcher.Constraint("Coincident", lineA, 1, circle, 3))
        sketch.addConstraint(Sketcher.Constraint("Coincident", lineB, 1, circle, 3))
        sketch.addConstraint(Sketcher.Constraint("Symmetric", lineA, 2, lineB, 2, -2))
        self.assertEqual(sketch.solve(), 0)
        sketch.trim(circle, App.Vector(0, -10, 0))
        self.assertEqual(sketch.solve(), 0)
        self.assertEqual(sketch.RedundantConstraints, [])

    def testRemoveAxesAlignmentKeepsHiddenState(self):
        sketch = self.doc.addObject("Sketcher::SketchObject", "Sketch")
        lineA = sketch.addGeometry(Part.LineSegment(App.Vector(0, 0, 0), App.Vector(10, 0, 0)))
        lineB = sketch.addGeometry(Part.LineSegment(App.Vector(0, 5, 0), App.Vector(10, 5, 0)))
        first = sketch.addConstraint(Sketcher.Constraint("Horizontal", lineA))
        second = sketch.addConstraint(Sketcher.Constraint("Horizontal", lineB))
        sketch.setVirtualSpace(first, True)
        sketch.setVirtualSpace(second, True)
        sketch.removeAxesAlignment([lineA, lineB])
        parallel = [c for c in sketch.Constraints if c.Type == "Parallel"]
        self.assertEqual(len(parallel), 1)
        self.assertTrue(parallel[0].InVirtualSpace)

    def testDrivenArcAngleKeepsArcSpan(self):
        sketch = self.doc.addObject("Sketcher::SketchObject", "Sketch")
        arc = sketch.addGeometry(
            Part.ArcOfCircle(Part.Circle(App.Vector(), App.Vector(0, 0, 1), 10), 0.3, 4.5)
        )
        index = sketch.addConstraint(Sketcher.Constraint("Angle", arc, 4.2))
        sketch.setDriving(index, False)
        sketch.solve()
        self.assertAlmostEqual(sketch.Constraints[index].Value, 4.2, places=6)

    def testExternalGeometryFromALinkToASketch(self):
        source = self.doc.addObject("Sketcher::SketchObject", "Source")
        source.addGeometry(Part.LineSegment(App.Vector(), App.Vector(10, 5, 0)))
        link = self.doc.addObject("App::Link", "Link")
        link.setLink(source)
        self.doc.recompute()
        target = self.doc.addObject("Sketcher::SketchObject", "Target")
        self.doc.recompute()
        target.addExternal("Link", "Edge1")
        self.doc.recompute()
        projected = target.ExternalGeo[-1]
        self.assertIsInstance(projected, Part.LineSegment)
        self.assertAlmostEqual(
            (projected.EndPoint - projected.StartPoint).Length, 11.1803, places=3
        )

    def testStandaloneSketchKeepsAddedConstraintsAlive(self):
        # PIT-P0657: the standalone Sketch must not keep a pointer to a freed Constraint
        import gc

        sketch = Sketcher.Sketch()
        sketch.addGeometry(Part.LineSegment(App.Vector(0, 0, 0), App.Vector(5, 0, 0)))
        sketch.addConstraint(Sketcher.Constraint("DistanceX", 0, 1, 0, 2, 5.0))
        sketch.addConstraint([Sketcher.Constraint("DistanceY", 0, 1, 0, 2, 0.0)])
        for _ in range(3):
            gc.collect()
            junk = [Sketcher.Constraint("DistanceX", 0, 1, 0, 2, 99.0) for _ in range(1000)]
            del junk
        self.assertEqual(sketch.solve(), 0)
        self.assertAlmostEqual(sketch.Geometries[0].EndPoint.x, 5.0)

    def testSetDatumReportsSolverFailureNotAnInvalidIndex(self):
        # GH-16012: a valid index whose new value cannot be solved was reported as an invalid index
        V = App.Vector
        sketch = self.doc.addObject("Sketcher::SketchObject", "Sketch")
        sketch.addGeometry(Part.LineSegment(V(0, 0, 0), V(3, 0, 0)), False)
        sketch.addGeometry(Part.LineSegment(V(3, 0, 0), V(3, 4, 0)), False)
        sketch.addGeometry(Part.LineSegment(V(3, 4, 0), V(0, 0, 0)), False)
        for i in range(3):
            sketch.addConstraint(Sketcher.Constraint("Coincident", i, 2, (i + 1) % 3, 1))
        lengths = [
            sketch.addConstraint(Sketcher.Constraint("Distance", i, v))
            for i, v in enumerate((3, 4, 5))
        ]
        with self.assertRaises(ValueError) as failed:
            sketch.setDatum(lengths[2], App.Units.Quantity("100 mm"))
        self.assertNotIn("Invalid constraint index", str(failed.exception))
        with self.assertRaises(ValueError) as invalid:
            sketch.setDatum(99, App.Units.Quantity("1 mm"))
        self.assertIn("Invalid constraint index", str(invalid.exception))
