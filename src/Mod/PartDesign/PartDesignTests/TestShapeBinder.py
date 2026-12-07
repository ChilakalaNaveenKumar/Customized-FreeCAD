# SPDX-License-Identifier: LGPL-2.1-or-later

# ***************************************************************************
# *   Copyright (c) 2011 Juergen Riegel <FreeCAD@juergen-riegel.net>        *
# *                                                                         *
# *   This program is free software; you can redistribute it and/or modify  *
# *   it under the terms of the GNU Lesser General Public License (LGPL)    *
# *   as published by the Free Software Foundation; either version 2 of     *
# *   the License, or (at your option) any later version.                   *
# *   for detail see the LICENCE text file.                                 *
# *                                                                         *
# *   This program is distributed in the hope that it will be useful,       *
# *   but WITHOUT ANY WARRANTY; without even the implied warranty of        *
# *   MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the         *
# *   GNU Library General Public License for more details.                  *
# *                                                                         *
# *   You should have received a copy of the GNU Library General Public     *
# *   License along with this program; if not, write to the Free Software   *
# *   Foundation, Inc., 59 Temple Place, Suite 330, Boston, MA  02111-1307  *
# *   USA                                                                   *
# *                                                                         *
# ***************************************************************************

import math
import os
import tempfile
import unittest

import FreeCAD
from FreeCAD import Base
import Part
import Sketcher


class TestShapeBinder(unittest.TestCase):
    def setUp(self):
        self.Doc = FreeCAD.newDocument("PartDesignTestShapeBinder")

    def testTwoBodyShapeBinderCase(self):
        self.Body = self.Doc.addObject("PartDesign::Body", "Body")
        self.Box = self.Doc.addObject("PartDesign::AdditiveBox", "Box")
        self.Box.Length = 1
        self.Box.Width = 1
        self.Box.Height = 1
        self.Body.addObject(self.Box)
        self.Doc.recompute()
        self.Body001 = self.Doc.addObject("PartDesign::Body", "Body001")
        self.ShapeBinder = self.Doc.addObject("PartDesign::ShapeBinder", "ShapeBinder")
        self.ShapeBinder.Support = [(self.Box, "Face1")]
        self.Body001.addObject(self.ShapeBinder)
        self.Doc.recompute()
        self.assertIn("Box", self.ShapeBinder.OutList[0].Label)
        self.assertIn("Body001", self.ShapeBinder.InList[0].Label)

    def testTraceSupportIgnoresRoundOffInPlacement(self):
        body = self.Doc.addObject("PartDesign::Body", "Body")
        box = self.Doc.addObject("PartDesign::AdditiveBox", "Box")
        body.addObject(box)
        self.Doc.recompute()
        body001 = self.Doc.addObject("PartDesign::Body", "Body001")
        binder = self.Doc.addObject("PartDesign::ShapeBinder", "ShapeBinder")
        binder.Support = [(box, "Face1")]
        binder.TraceSupport = True
        body001.addObject(binder)
        self.Doc.recompute()
        self.assertNotIn("Touched", binder.State)

        # a change far below any modelling tolerance is not a move
        body.Placement = FreeCAD.Placement(FreeCAD.Vector(1e-14, 0, 0), FreeCAD.Rotation())
        self.assertNotIn("Touched", binder.State)

        body.Placement = FreeCAD.Placement(FreeCAD.Vector(5, 0, 0), FreeCAD.Rotation())
        self.assertIn("Touched", binder.State)

    def tearDown(self):
        # closing doc
        FreeCAD.closeDocument("PartDesignTestShapeBinder")
        # print ("omit closing document for debugging")


class TestSubShapeBinder(unittest.TestCase):
    def setUp(self):
        self.Doc = FreeCAD.newDocument("PartDesignTestSubShapeBinder")

    def testBinderOfNestedWiresKeepsTheHole(self):
        # GH-34522: the hole of a sketch used to be filled by a second face
        body = self.Doc.addObject("PartDesign::Body", "Body")
        sketch = body.newObject("Sketcher::SketchObject", "Sketch")
        sketch.AttachmentSupport = [(body.Origin.OriginFeatures[3], "")]
        sketch.MapMode = "FlatFace"
        for w in (20, 10):
            p = [(-w, -w), (w, -w), (w, w), (-w, w)]
            for i in range(4):
                sketch.addGeometry(
                    Part.LineSegment(FreeCAD.Vector(*p[i], 0), FreeCAD.Vector(*p[(i + 1) % 4], 0))
                )
        binder = self.Doc.addObject("PartDesign::SubShapeBinder", "Binder")
        binder.Support = [(sketch, ("",))]
        binder.MakeFace = True
        self.Doc.recompute()
        self.assertEqual([round(f.Area) for f in binder.Shape.Faces], [1200])

    def testBinderWithMakeFaceKeepsOpenLines(self):
        # GH-34630: an open line selected with a circle was dropped when MakeFace is on
        body = self.Doc.addObject("PartDesign::Body", "Body")
        sketch = body.newObject("Sketcher::SketchObject", "Sketch")
        sketch.AttachmentSupport = [(body.Origin.OriginFeatures[3], "")]
        sketch.MapMode = "FlatFace"
        sketch.addGeometry(Part.Circle(FreeCAD.Vector(0, 0, 0), FreeCAD.Vector(0, 0, 1), 5))
        sketch.addGeometry(Part.LineSegment(FreeCAD.Vector(10, 0, 0), FreeCAD.Vector(20, 0, 0)))
        binder = self.Doc.addObject("PartDesign::SubShapeBinder", "Binder")
        binder.Support = [(sketch, ("Edge1", "Edge2"))]
        binder.MakeFace = True
        self.Doc.recompute()
        self.assertEqual(len(binder.Shape.Faces), 1)
        self.assertEqual(sorted(round(e.Length) for e in binder.Shape.Edges), [10, 31])

    def testBinderOfOverlappingWiresKeepsAllRegions(self):
        body = self.Doc.addObject("PartDesign::Body", "Body")
        sketch = body.newObject("Sketcher::SketchObject", "Sketch")
        sketch.AttachmentSupport = [(body.Origin.OriginFeatures[3], "")]
        sketch.MapMode = "FlatFace"
        sketch.addGeometry(Part.Circle(FreeCAD.Vector(-5, 0, 0), FreeCAD.Vector(0, 0, 1), 8))
        sketch.addGeometry(Part.Circle(FreeCAD.Vector(5, 0, 0), FreeCAD.Vector(0, 0, 1), 8))
        binder = self.Doc.addObject("PartDesign::SubShapeBinder", "Binder")
        binder.Support = [(sketch, ("",))]
        binder.MakeFace = True
        self.Doc.recompute()
        self.assertEqual(len(binder.Shape.Faces), 3)

    def testBinderOfASketchKeepsItsPoints(self):
        # GH-15671: a binder of a whole sketch dropped the points next to its lines
        body = self.Doc.addObject("PartDesign::Body", "Body")
        sketch = body.newObject("Sketcher::SketchObject", "Sketch")
        sketch.AttachmentSupport = [(body.Origin.OriginFeatures[3], "")]
        sketch.MapMode = "FlatFace"
        sketch.addGeometry(Part.Point(FreeCAD.Vector(1, 2, 0)))
        sketch.addGeometry(Part.Point(FreeCAD.Vector(5, 6, 0)))
        sketch.addGeometry(Part.LineSegment(FreeCAD.Vector(0, 0, 0), FreeCAD.Vector(3, 0, 0)))
        self.Doc.recompute()
        for makeFace in (False, True):
            binder = self.Doc.addObject("PartDesign::SubShapeBinder", "Binder")
            binder.Support = [(sketch, ("",))]
            binder.MakeFace = makeFace
            self.Doc.recompute()
            self.assertEqual(len(binder.Shape.Vertexes), 4)
            self.assertEqual(len(binder.Shape.Edges), 1)

    def testFailedOffsetIsAnError(self):
        """A binder whose 2D offset fails is invalid instead of showing the unoffset shape (GH-21702)."""
        sketch = self.Doc.addObject("Sketcher::SketchObject", "Sketch")
        for x0, y0, x1, y1 in ((0, 0, 20, 20), (5, 5, 10, 10)):
            corners = [Base.Vector(x, y, 0) for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1))]
            for i in range(4):
                sketch.addGeometry(Part.LineSegment(corners[i], corners[(i + 1) % 4]))
        body = self.Doc.addObject("PartDesign::Body", "Body")
        binder = body.newObject("PartDesign::SubShapeBinder", "Binder")
        binder.Support = [(sketch, "")]
        binder.MakeFace = True
        binder.OffsetJoinType = "Intersection"
        binder.Offset = -2
        self.Doc.recompute()
        self.assertIn("Invalid", binder.State)

    def testCopyOnChangeLeavesNoTemporaryDocument(self):
        """The copy a binder keeps lives in a temporary document that is closed with the copy (PIT-P0613)."""
        import tempfile, os

        body = self.Doc.addObject("PartDesign::Body", "Body")
        box = body.newObject("PartDesign::AdditiveBox", "Box")
        box.Length = box.Width = box.Height = 10
        other = self.Doc.addObject("PartDesign::Body", "Other")
        binder = other.newObject("PartDesign::SubShapeBinder", "Binder")
        self.Doc.recompute()
        path = os.path.join(tempfile.mkdtemp(), "binder.FCStd")
        self.Doc.saveAs(path)
        binder.Support = [(box, "")]
        binder.BindCopyOnChange = "Mutated"
        self.Doc.recompute()
        self.assertIn("_tmp_binder", FreeCAD.listDocuments())
        self.Doc.removeObject(binder.Name)
        self.assertNotIn("_tmp_binder", FreeCAD.listDocuments())

    def testPadOfBinderOfFlippedSketchFollowsTheSketchNormal(self):
        # GH-29458: a binder of a flipped sketch padded along +Z instead of the sketch normal
        group = self.Doc.addObject("App::DocumentObjectGroup", "Group")
        sketch = self.Doc.addObject("Sketcher::SketchObject", "Sketch")
        group.addObject(sketch)
        sketch.Placement = FreeCAD.Placement(
            FreeCAD.Vector(0, 0, 10), FreeCAD.Rotation(FreeCAD.Vector(0, 1, 0), 180)
        )
        p = [(0, 0), (4, 0), (4, 4), (0, 4)]
        for i in range(4):
            sketch.addGeometry(
                Part.LineSegment(FreeCAD.Vector(*p[i], 0), FreeCAD.Vector(*p[(i + 1) % 4], 0))
            )
        body = self.Doc.addObject("PartDesign::Body", "Body")
        binder = body.newObject("PartDesign::SubShapeBinder", "Binder")
        binder.Support = [(sketch, "")]
        pad = body.newObject("PartDesign::Pad", "Pad")
        pad.Profile = binder
        pad.Length = 5
        self.Doc.recompute()
        self.assertTrue(pad.isValid())
        # the sketch normal points to -Z, as a pad of the sketch itself would go
        self.assertAlmostEqual(pad.Shape.BoundBox.ZMin, 5)
        self.assertAlmostEqual(pad.Shape.BoundBox.ZMax, 10)

    def testBinderOfFeatureFollowsItsBody(self):
        # GH-28416: a support given as Pad (not Body.Pad) follows its body as well
        source = self.Doc.addObject("PartDesign::Body", "Source")
        box = source.newObject("PartDesign::AdditiveBox", "Box")
        target = self.Doc.addObject("PartDesign::Body", "Target")
        self.Doc.recompute()
        top = [i for i, f in enumerate(box.Shape.Faces, 1) if abs(f.CenterOfMass.z - 10) < 1e-6][0]
        by_feature = target.newObject("PartDesign::SubShapeBinder", "ByFeature")
        by_feature.Support = [(box, f"Face{top}")]
        by_path = target.newObject("PartDesign::SubShapeBinder", "ByPath")
        by_path.Support = [(source, f"Box.Face{top}")]
        same_body = source.newObject("PartDesign::SubShapeBinder", "SameBody")
        same_body.Support = [(box, f"Face{top}")]
        self.Doc.recompute()
        source.Placement.Base = FreeCAD.Vector(0, 0, 50)
        self.Doc.recompute()
        self.assertAlmostEqual(by_feature.Shape.BoundBox.ZMin, 60, delta=1e-6)
        self.assertAlmostEqual(by_path.Shape.BoundBox.ZMin, 60, delta=1e-6)
        self.assertAlmostEqual(same_body.Shape.BoundBox.ZMin, 10, delta=1e-6)

        path = os.path.join(tempfile.mkdtemp(), "PartDesignTestSubShapeBinder.FCStd")
        self.Doc.saveAs(path)
        FreeCAD.closeDocument(self.Doc.Name)
        self.Doc = FreeCAD.openDocument(path)
        self.Doc.getObject("Source").Placement.Base = FreeCAD.Vector(0, 0, 80)
        self.Doc.recompute()
        self.assertAlmostEqual(self.Doc.getObject("ByFeature").Shape.BoundBox.ZMin, 90, delta=1e-6)
        self.assertAlmostEqual(self.Doc.getObject("SameBody").Shape.BoundBox.ZMin, 10, delta=1e-6)

    def testBinderOfFaceKeepsItsReferenceWhenTheFaceIsRenamed(self):
        # GH-23454: a taper angle renames the pad's faces; the binder turned into the whole pad
        body = self.Doc.addObject("PartDesign::Body", "Body")
        sketch = body.newObject("Sketcher::SketchObject", "Sketch")
        sketch.AttachmentSupport = [(self.Doc.getObject("XY_Plane"), "")]
        sketch.MapMode = "FlatFace"
        corners = [(0, 0), (40, 0), (40, 20), (0, 20)]
        for index, (x, y) in enumerate(corners):
            nextX, nextY = corners[(index + 1) % 4]
            sketch.addGeometry(
                Part.LineSegment(FreeCAD.Vector(x, y, 0), FreeCAD.Vector(nextX, nextY, 0))
            )
        pad = body.newObject("PartDesign::Pad", "Pad")
        pad.Profile = sketch
        pad.Length = 10
        self.Doc.recompute()
        top = next(
            index
            for index, face in enumerate(pad.Shape.Faces, 1)
            if abs(face.CenterOfMass.z - 10) < 1e-6
        )
        other = self.Doc.addObject("PartDesign::Body", "Body001")
        binder = other.newObject("PartDesign::SubShapeBinder", "Binder")
        binder.Support = [(body, "Pad.Face" + str(top))]
        self.Doc.recompute()
        self.assertEqual(len(binder.Shape.Faces), 1)
        for angle in (10, 0, -5, 0):
            pad.TaperAngle = angle
            self.Doc.recompute()
            if not binder.isValid():
                self.assertIn("Missing element", binder.getStatusString())
            self.assertEqual(len(binder.Shape.Faces), 1, angle)
            self.assertAlmostEqual(binder.Shape.BoundBox.ZLength, 0, 6)
            self.assertEqual(len(binder.Support[0][1]), 1)
            self.assertTrue(binder.Support[0][1][0].endswith("Face" + str(top)))
        self.assertTrue(binder.isValid(), binder.getStatusString())
        self.assertAlmostEqual(binder.Shape.Area, 800, 6)

    def testExternalEdgeAndVertexFollowTheOffset(self):
        """Sketch references to a binder survive Offset 0 <-> non-zero (GH-27709)"""
        body = self.Doc.addObject("PartDesign::Body", "Source")
        source = body.newObject("Sketcher::SketchObject", "Outline")
        points = [(0, 0), (20, 0), (20, 10), (0, 10)]
        for i in range(4):
            a, b = points[i], points[(i + 1) % 4]
            source.addGeometry(Part.LineSegment(Base.Vector(*a, 0), Base.Vector(*b, 0)))
        for i in range(4):
            source.addConstraint(Sketcher.Constraint("Coincident", i, 2, (i + 1) % 4, 1))
        self.Doc.recompute()
        for start in (0.0, 1.0):
            with self.subTest(start=start):
                other = self.Doc.addObject("PartDesign::Body", "Other")
                binder = other.newObject("PartDesign::SubShapeBinder", "Binder")
                binder.Support = [(source, "")]
                binder.Offset = start
                binder.OffsetJoinType = "Intersection"
                self.Doc.recompute()
                self.assertIsNotNone(binder.Shape.Hasher)
                sketch = other.newObject("Sketcher::SketchObject", "Sketch")
                self.Doc.recompute()
                vertexes, edges = binder.Shape.Vertexes, binder.Shape.Edges
                corner = min(range(len(vertexes)), key=lambda k: (vertexes[k].Y, vertexes[k].X))
                bottom = min(range(len(edges)), key=lambda k: edges[k].BoundBox.YMax)
                sketch.addExternal(binder.Name, "Vertex%d" % (corner + 1))
                sketch.addExternal(binder.Name, "Edge%d" % (bottom + 1))
                for offset in (1.0, 0.0, 2.0, 0.0, start):
                    binder.Offset = offset
                    self.Doc.recompute()
                    self.assertTrue(sketch.isValid(), sketch.getStatusString())
                    point, line = sketch.ExternalGeo[2:4]
                    self.assertAlmostEqual(point.X, -offset, 6)
                    self.assertAlmostEqual(point.Y, -offset, 6)
                    self.assertAlmostEqual(line.StartPoint.y, -offset, 6)
                    self.assertAlmostEqual(line.EndPoint.y, -offset, 6)

    def tearDown(self):
        FreeCAD.closeDocument("PartDesignTestSubShapeBinder")

    def testOffsetBinder(self):
        # See PR 7445
        body = self.Doc.addObject("PartDesign::Body", "Body")
        box = self.Doc.addObject("PartDesign::AdditiveBox", "Box")
        body.addObject(box)

        box.Length = 10.00000
        box.Width = 10.00000
        box.Height = 10.00000

        binder = body.newObject("PartDesign::SubShapeBinder", "Binder")
        binder.Support = [(box, ("Edge2", "Edge12", "Edge6", "Edge10"))]
        self.Doc.recompute()

        self.assertAlmostEqual(binder.Shape.Length, 40)

        binder.OffsetJoinType = "Tangent"
        binder.Offset = 5.00000
        self.Doc.recompute()

        self.assertAlmostEqual(binder.Shape.Length, 80)

    def testBinderBeforeOrAfterPad(self):
        """Test case for PR #8763"""
        body = self.Doc.addObject("PartDesign::Body", "Body")
        sketch = body.newObject("Sketcher::SketchObject", "Sketch")
        sketch.AttachmentSupport = (self.Doc.XZ_Plane, [""])
        sketch.MapMode = "FlatFace"
        self.Doc.recompute()

        geoList = []
        geoList.append(
            Part.LineSegment(
                Base.Vector(-21.762587, 19.904083, 0), Base.Vector(32.074337, 19.904083, 0)
            )
        )
        geoList.append(
            Part.LineSegment(
                Base.Vector(32.074337, 19.904083, 0), Base.Vector(32.074337, -27.458027, 0)
            )
        )
        geoList.append(
            Part.LineSegment(
                Base.Vector(32.074337, -27.458027, 0), Base.Vector(-21.762587, -27.458027, 0)
            )
        )
        geoList.append(
            Part.LineSegment(
                Base.Vector(-21.762587, -27.458027, 0), Base.Vector(-21.762587, 19.904083, 0)
            )
        )
        sketch.addGeometry(geoList, False)

        conList = []
        conList.append(Sketcher.Constraint("Coincident", 0, 2, 1, 1))
        conList.append(Sketcher.Constraint("Coincident", 1, 2, 2, 1))
        conList.append(Sketcher.Constraint("Coincident", 2, 2, 3, 1))
        conList.append(Sketcher.Constraint("Coincident", 3, 2, 0, 1))
        conList.append(Sketcher.Constraint("Horizontal", 0))
        conList.append(Sketcher.Constraint("Horizontal", 2))
        conList.append(Sketcher.Constraint("Vertical", 1))
        conList.append(Sketcher.Constraint("Vertical", 3))
        sketch.addConstraint(conList)
        del geoList, conList

        self.Doc.recompute()

        binder1 = body.newObject("PartDesign::SubShapeBinder", "Binder")
        binder1.Support = sketch
        self.Doc.recompute()
        pad = body.newObject("PartDesign::Pad", "Pad")
        pad.Profile = sketch
        pad.Length = 10
        self.Doc.recompute()
        pad.ReferenceAxis = (sketch, ["N_Axis"])
        sketch.Visibility = False
        self.Doc.recompute()

        binder2 = body.newObject("PartDesign::SubShapeBinder", "Binder001")
        binder2.Support = [pad, "Sketch."]
        self.Doc.recompute()

        self.assertAlmostEqual(binder1.Shape.BoundBox.XLength, binder2.Shape.BoundBox.XLength, 2)
        self.assertAlmostEqual(binder1.Shape.BoundBox.YLength, binder2.Shape.BoundBox.YLength, 2)
        self.assertAlmostEqual(binder1.Shape.BoundBox.ZLength, binder2.Shape.BoundBox.ZLength, 2)

        nor1 = binder1.Shape.Face1.normalAt(0, 0)
        nor2 = binder2.Shape.Face1.normalAt(0, 0)
        self.assertAlmostEqual(nor1.getAngle(nor2), 0.0, 2)

    def testBinderWithRevolution(self):
        doc = self.Doc
        body = doc.addObject("PartDesign::Body", "Body")
        doc.recompute()
        sketch = body.newObject("Sketcher::SketchObject", "Sketch")
        geoList = []
        geoList.append(Part.LineSegment(Base.Vector(10, 10, 0), Base.Vector(30, 10, 0)))
        geoList.append(Part.LineSegment(Base.Vector(30, 10, 0), Base.Vector(30, 15, 0)))
        geoList.append(Part.LineSegment(Base.Vector(30, 15, 0), Base.Vector(10, 15, 0)))
        geoList.append(Part.LineSegment(Base.Vector(10, 15, 0), Base.Vector(10, 10, 0)))
        sketch.addGeometry(geoList, False)
        del geoList
        constraintList = []
        constraintList.append(Sketcher.Constraint("Coincident", 0, 2, 1, 1))
        constraintList.append(Sketcher.Constraint("Coincident", 1, 2, 2, 1))
        constraintList.append(Sketcher.Constraint("Coincident", 2, 2, 3, 1))
        constraintList.append(Sketcher.Constraint("Coincident", 3, 2, 0, 1))
        constraintList.append(Sketcher.Constraint("Horizontal", 0))
        constraintList.append(Sketcher.Constraint("Horizontal", 2))
        constraintList.append(Sketcher.Constraint("Vertical", 1))
        constraintList.append(Sketcher.Constraint("Vertical", 3))
        sketch.addConstraint(constraintList)
        del constraintList
        doc.recompute()
        binder = body.newObject("PartDesign::SubShapeBinder", "Binder")
        binder.Support = sketch
        revolution = body.newObject("PartDesign::Revolution", "Revolution")
        revolution.Profile = (
            binder,
            [
                "",
            ],
        )
        revolution.ReferenceAxis = (doc.getObject("Y_Axis"), [""])
        revolution.Angle = 360.0
        revolution.Reversed = 1
        doc.recompute()
        revolution.Angle2 = 60.0
        doc.recompute()
        self.assertAlmostEqual(binder.Shape.Area, 100)
        volume = 100 * math.pi * 2 * 20
        self.assertAlmostEqual(revolution.Shape.Volume, volume)


class TestSubShapeBinderEmptySupport(unittest.TestCase):
    def setUp(self):
        self.doc = FreeCAD.newDocument("PartDesignTestBinderEmptySupport")
        self.doc.saveAs(os.path.join(tempfile.mkdtemp(), "BinderEmptySupport.FCStd"))

    def tearDown(self):
        FreeCAD.closeDocument(self.doc.Name)

    def makeTemplate(self):
        template = self.doc.addObject("PartDesign::Body", "TemplateBody")
        for i in range(2):
            flag = f"Flag{i}"
            template.addProperty("App::PropertyBool", flag, "Flags")
            setattr(template, flag, True)
            template.setPropertyStatus(flag, "CopyOnChange")
            box = template.newObject("PartDesign::AdditiveBox", f"Box{i}")
            box.Length = box.Width = box.Height = 10
            box.Placement.Base = FreeCAD.Vector(5 * i, 0, 0)
            box.setExpression("Suppressed", f"hiddenref(TemplateBody.{flag}) == 0")
        self.doc.recompute()
        return template

    def testBinderFollowsSupportThatBecomesEmpty(self):
        # GH-23624: the binder kept the last shape when every feature was switched off
        template = self.makeTemplate()
        body = self.doc.addObject("PartDesign::Body", "Other")
        binder = body.newObject("PartDesign::SubShapeBinder", "Binder")
        binder.Support = [(template, "")]
        self.doc.recompute()
        self.assertAlmostEqual(binder.Shape.Volume, 1500)
        template.Flag0 = template.Flag1 = False
        self.doc.recompute()
        self.assertTrue(binder.isValid())
        self.assertTrue(binder.Shape.isNull())
        template.Flag1 = True
        self.doc.recompute()
        self.assertAlmostEqual(binder.Shape.Volume, 1000)

    def testCopyOnChangeBinderWithAllFeaturesOff(self):
        # GH-23624
        template = self.makeTemplate()
        body = self.doc.addObject("PartDesign::Body", "Other")
        binder = body.newObject("PartDesign::SubShapeBinder", "Binder")
        binder.BindCopyOnChange = "Enabled"
        binder.Support = [(template, "")]
        self.doc.recompute()
        self.assertAlmostEqual(binder.Shape.Volume, 1500)
        binder.Flag0 = False
        self.doc.recompute()
        self.assertAlmostEqual(binder.Shape.Volume, 1000)
        binder.Flag1 = False
        self.doc.recompute()
        self.assertTrue(binder.isValid(), binder.getStatusString())
        self.assertTrue(binder.Shape.isNull())
        binder.Flag0 = True
        self.doc.recompute()
        self.assertAlmostEqual(binder.Shape.Volume, 1000)
        self.assertAlmostEqual(template.Shape.Volume, 1500)

    def testCopyOnChangeBindersOfSeveralBodiesOfOnePart(self):
        """Each binder of a body inside one Part follows its own copy (GH-24715)"""
        part = self.doc.addObject("App::Part", "Original")
        part.addProperty("App::PropertyLength", "Radius")
        part.Radius = 5
        part.setPropertyStatus("Radius", "CopyOnChange")
        varset = self.doc.addObject("App::VarSet", "VarSet")
        part.addObject(varset)
        varset.addProperty("App::PropertyLength", "R")
        varset.setExpression("R", "href(Original.Radius)")
        binders = []
        for i, name in enumerate(("Inner", "Outer", "Crown")):
            body = self.doc.addObject("PartDesign::Body", "Body" + name)
            part.addObject(body)
            cylinder = body.newObject("PartDesign::AdditiveCylinder", "Cylinder" + name)
            cylinder.Height = 10 * (i + 1)
            cylinder.setExpression("Radius", "VarSet.R")
            binder = self.doc.addObject("PartDesign::SubShapeBinder", "Binder" + name)
            binder.Support = [(part, body.Name + ".")]
            binder.BindCopyOnChange = "Enabled"
            binders.append(binder)
        self.doc.recompute()
        for i, (binder, radius) in enumerate(zip(binders, (7, 8, 9))):
            binder.Radius = radius
            self.doc.recompute()
            self.assertTrue(binder.isValid(), binder.getStatusString())
            self.assertFalse(binder.Shape.isNull(), binder.Name)
            self.assertAlmostEqual(binder.Shape.Volume, math.pi * radius**2 * 10 * (i + 1), 3)
        # the earlier binders kept their own values, a later change still arrives
        self.assertAlmostEqual(binders[0].Shape.Volume, math.pi * 49 * 10, 3)
        binders[1].Radius = 3
        self.doc.recompute()
        self.assertAlmostEqual(binders[1].Shape.Volume, math.pi * 9 * 20, 3)
        self.assertAlmostEqual(binders[2].Shape.Volume, math.pi * 81 * 30, 3)
