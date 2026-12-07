# SPDX-License-Identifier: LGPL-2.1-or-later

import unittest

import FreeCAD as App
import Part

vec = App.Vector


class TestSurfaceFeatures(unittest.TestCase):
    """Filling, Sections, Extend, Sewing and Cut had no tests (PIT-P1417)"""

    def setUp(self):
        self.doc = App.newDocument("SurfaceFeatures")

    def tearDown(self):
        App.closeDocument(self.doc.Name)

    def feature(self, shape, name):
        obj = self.doc.addObject("Part::Feature", name)
        obj.Shape = shape
        return obj

    def testFillingOfAPlanarBoundary(self):
        square = self.feature(
            Part.makePolygon(
                [vec(0, 0, 0), vec(10, 0, 0), vec(10, 10, 0), vec(0, 10, 0), vec(0, 0, 0)]
            ),
            "Square",
        )
        filling = self.doc.addObject("Surface::Filling", "Filling")
        filling.BoundaryEdges = [(square, "Edge%d" % i) for i in range(1, 5)]
        self.doc.recompute()
        self.assertTrue(filling.isValid())
        self.assertEqual(len(filling.Shape.Faces), 1)
        self.assertAlmostEqual(filling.Shape.Area, 100.0, 1)
        self.assertAlmostEqual(filling.Shape.BoundBox.ZLength, 0.0, 3)

    def testSectionsLoftThroughTwoLines(self):
        first = self.feature(Part.makeLine(vec(0, 0, 0), vec(10, 0, 0)), "First")
        second = self.feature(Part.makeLine(vec(0, 0, 5), vec(10, 0, 5)), "Second")
        sections = self.doc.addObject("Surface::Sections", "Sections")
        sections.NSections = [(first, "Edge1"), (second, "Edge1")]
        self.doc.recompute()
        self.assertTrue(sections.isValid())
        self.assertAlmostEqual(sections.Shape.Area, 50.0, 3)

    def testExtendGrowsTheFace(self):
        plane = self.feature(Part.makePlane(10, 10), "Plane")
        extend = self.doc.addObject("Surface::Extend", "Extend")
        extend.Face = (plane, ["Face1"])
        extend.ExtendUNeg = 0.1
        extend.ExtendVNeg = 0.1
        self.doc.recompute()
        self.assertTrue(extend.isValid())
        box = extend.Shape.BoundBox
        self.assertAlmostEqual(box.XLength, 12.0, 2)
        self.assertAlmostEqual(box.YLength, 12.0, 2)

    def testSewingMakesAClosedShell(self):
        faces = Part.makeBox(10, 10, 10).Faces
        objs = [self.feature(face, "Face%d" % i) for i, face in enumerate(faces)]
        sewing = self.doc.addObject("Surface::Sewing", "Sewing")
        sewing.ShapeList = [(obj, "Face1") for obj in objs]
        self.doc.recompute()
        self.assertTrue(sewing.isValid())
        shells = sewing.Shape.Shells
        self.assertEqual(len(shells), 1)
        self.assertTrue(shells[0].isClosed())

    def testCutNeedsTwoShapesAndCuts(self):
        plane = self.feature(Part.makePlane(10, 10), "Plane")
        tool = self.feature(Part.makeBox(5, 5, 4, vec(0, 0, -2)), "Tool")
        cut = self.doc.addObject("Surface::Cut", "Cut")
        cut.ShapeList = [plane, tool]
        self.doc.recompute()
        self.assertTrue(cut.isValid())
        self.assertAlmostEqual(cut.Shape.Area, 75.0, 3)
        cut.ShapeList = [plane]
        self.doc.recompute()
        self.assertFalse(cut.isValid())
