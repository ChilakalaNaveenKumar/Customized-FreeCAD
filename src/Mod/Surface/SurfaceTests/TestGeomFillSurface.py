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

    def testReversedListFollowsTheBoundaryList(self):
        """PIT-P1421: a reversed flag belongs to its boundary, however the wire gets reordered"""
        corners = [vec(0, 0, 0), vec(10, 0, 3), vec(12, 9, 0), vec(-1, 10, 6)]
        near = self.doc.addObject("Part::Feature", "Near")
        near.Shape = Part.makeLine(corners[0], corners[1])
        far = self.doc.addObject("Part::Feature", "Far")
        far.Shape = Part.makeLine(corners[2], corners[3])

        def normalWithReversed(boundaries, reversedObject):
            fill = self.doc.addObject("Surface::GeomFillSurface", "Fill")
            fill.BoundaryList = [(obj, "Edge1") for obj in boundaries]
            fill.ReversedList = [obj is reversedObject for obj in boundaries]
            self.doc.recompute()
            face = fill.Shape.Faces[0]
            u0, u1, v0, v1 = face.ParameterRange
            return face.normalAt((u0 + u1) / 2, (v0 + v1) / 2)

        for reversedObject in (near, far):
            first = normalWithReversed([near, far], reversedObject)
            second = normalWithReversed([far, near], reversedObject)
            self.assertGreater(first.dot(second), 0.99, reversedObject.Name)
