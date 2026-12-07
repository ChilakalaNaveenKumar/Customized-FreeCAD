# SPDX-License-Identifier: LGPL-2.1-or-later

import unittest

import FreeCAD as App
import Part

vec = App.Vector


class TestGeomFillSurface(unittest.TestCase):
    def setUp(self):
        self.doc = App.newDocument("GeomFillTest")

    def tearDown(self):
        App.closeDocument(self.doc.Name)

    def makeBody(self, name, lines):
        body = self.doc.addObject("PartDesign::Body", name)
        sketch = body.newObject("Sketcher::SketchObject", "Sketch" + name)
        sketch.AttachmentSupport = [(body.Origin.OriginFeatures[3], "")]
        sketch.MapMode = "FlatFace"
        for start, end in lines:
            sketch.addGeometry(Part.LineSegment(start, end))
        return body, sketch

    def testBodyPlacementIsHonoured(self):
        """Edges of sketches inside a moved body keep the body's position"""
        body1, sketch1 = self.makeBody(
            "B1", [(vec(0, 0, 0), vec(10, 0, 0)), (vec(10, 0, 0), vec(10, 10, 0))]
        )
        body2, sketch2 = self.makeBody(
            "B2", [(vec(10, 10, 0), vec(0, 10, 0)), (vec(0, 10, 0), vec(0, 0, 0))]
        )
        for body in (body1, body2):
            body.Placement = App.Placement(vec(0, 0, 5), App.Rotation())
        self.doc.recompute()

        fill = self.doc.addObject("Surface::GeomFillSurface", "Fill")
        fill.BoundaryList = [
            (sketch1, "Edge1"),
            (sketch1, "Edge2"),
            (sketch2, "Edge1"),
            (sketch2, "Edge2"),
        ]
        self.doc.recompute()
        self.assertFalse(fill.Shape.isNull())
        self.assertAlmostEqual(fill.Shape.BoundBox.ZMin, 5.0, places=6)
        self.assertAlmostEqual(fill.Shape.BoundBox.ZMax, 5.0, places=6)
