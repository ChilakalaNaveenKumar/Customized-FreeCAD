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
import unittest

import FreeCAD
import Part
import TestSketcherApp


class TestPocket(unittest.TestCase):
    def setUp(self):
        self.Doc = FreeCAD.newDocument("PartDesignTestPocket")

    def testPocketDimensionCase(self):
        self.Body = self.Doc.addObject("PartDesign::Body", "Body")
        self.PadSketch = self.Doc.addObject("Sketcher::SketchObject", "PadSketch")
        self.Body.addObject(self.PadSketch)
        TestSketcherApp.CreateRectangleSketch(self.PadSketch, (0, 0), (10, 10))
        self.Doc.recompute()
        self.Pad = self.Doc.addObject("PartDesign::Pad", "Pad")
        self.Body.addObject(self.Pad)
        self.Pad.Profile = self.PadSketch
        self.Pad.Length = 1
        self.Pad.Reversed = 1
        self.Doc.recompute()
        self.PocketSketch = self.Doc.addObject("Sketcher::SketchObject", "PocketSketch")
        self.Body.addObject(self.PocketSketch)
        TestSketcherApp.CreateRectangleSketch(self.PocketSketch, (2.5, 2.5), (5, 5))
        self.Doc.recompute()
        self.Pocket = self.Doc.addObject("PartDesign::Pocket", "Pocket")
        self.Body.addObject(self.Pocket)
        self.Pocket.Profile = self.PocketSketch
        self.Pocket.Length = 1
        self.Doc.recompute()
        self.assertAlmostEqual(self.Pocket.Shape.Volume, 75.0)

    def testPocketPreservesTaperDirection(self):
        self.Body = self.Doc.addObject("PartDesign::Body", "Body")
        self.PadSketch = self.Doc.addObject("Sketcher::SketchObject", "PadSketch")
        self.Body.addObject(self.PadSketch)
        TestSketcherApp.CreateRectangleSketch(self.PadSketch, (-10, -10), (20, 20))

        self.Pad = self.Doc.addObject("PartDesign::Pad", "Pad")
        self.Body.addObject(self.Pad)
        self.Pad.Profile = self.PadSketch
        self.Pad.Length = 10
        self.Doc.recompute()

        self.PocketSketch = self.Doc.addObject("Sketcher::SketchObject", "PocketSketch")
        self.Body.addObject(self.PocketSketch)
        self.PocketSketch.Placement = FreeCAD.Placement(
            FreeCAD.Vector(), FreeCAD.Rotation(FreeCAD.Vector(1, 0, 0), 180)
        )
        self.PocketSketch.MakeInternals = False
        radius = 2.0
        self.PocketSketch.addGeometry(
            Part.Circle(FreeCAD.Vector(), FreeCAD.Vector(0, 0, 1), radius), False
        )

        self.Pocket = self.Doc.addObject("PartDesign::Pocket", "Pocket")
        self.Body.addObject(self.Pocket)
        self.Pocket.Profile = self.PocketSketch
        self.Pocket.Length = 5
        self.Pocket.TaperAngle = 20
        self.assertFalse(self.Pocket.UseLegacyTaperDirection)
        self.Doc.recompute()

        oneSidedVolume = self.Pocket.Shape.Volume
        expectedRadius = radius + self.Pocket.Length.Value * math.tan(math.radians(20))
        self.assertAlmostEqual(self.Pocket.AddSubShape.BoundBox.XMax, expectedRadius)

        self.Pocket.StartType = "Offset"
        self.Pocket.StartOffset = 1
        self.Doc.recompute()

        self.assertAlmostEqual(self.Pocket.AddSubShape.BoundBox.XMax, expectedRadius)

        self.Pocket.StartType = "Profile plane"
        self.Pocket.SideType = "Two sides"
        self.Pocket.Length2 = 5
        self.Doc.recompute()

        self.assertAlmostEqual(self.Pocket.AddSubShape.BoundBox.XMax, expectedRadius)
        self.assertAlmostEqual(self.Pocket.Shape.Volume, oneSidedVolume)

        self.Pocket.StartType = "Offset"
        self.Doc.recompute()

        self.assertAlmostEqual(self.Pocket.AddSubShape.BoundBox.XMax, expectedRadius)

        self.Pocket.UseLegacyTaperDirection = True
        self.Pocket.SideType = "One side"
        self.Doc.recompute()

        self.assertAlmostEqual(self.Pocket.AddSubShape.BoundBox.XMax, radius)

        self.Pocket.StartType = "Profile plane"
        self.Pocket.SideType = "Two sides"
        self.Doc.recompute()

        self.assertAlmostEqual(self.Pocket.AddSubShape.BoundBox.XMax, radius)

    def testStartOffset(self):
        self.Body = self.Doc.addObject("PartDesign::Body", "Body")
        self.PadSketch = self.Doc.addObject("Sketcher::SketchObject", "PadSketch")
        self.Body.addObject(self.PadSketch)
        TestSketcherApp.CreateRectangleSketch(self.PadSketch, (0, 0), (10, 10))
        self.Doc.recompute()
        self.Pad = self.Doc.addObject("PartDesign::Pad", "Pad")
        self.Body.addObject(self.Pad)
        self.Pad.Profile = self.PadSketch
        self.Pad.Length = 1
        self.Pad.Reversed = 1
        self.Doc.recompute()

        self.PocketSketch = self.Doc.addObject("Sketcher::SketchObject", "PocketSketch")
        self.Body.addObject(self.PocketSketch)
        TestSketcherApp.CreateRectangleSketch(self.PocketSketch, (2.5, 2.5), (5, 5))
        self.Doc.recompute()
        self.Pocket = self.Doc.addObject("PartDesign::Pocket", "Pocket")
        self.Body.addObject(self.Pocket)
        self.Pocket.Profile = self.PocketSketch
        self.Pocket.StartType = "Offset"
        self.Pocket.StartOffset = 0.5
        self.Pocket.Length = 0.25
        self.Doc.recompute()
        self.assertAlmostEqual(self.Pocket.Shape.Volume, 93.75)

    def testPocketThroughAllCase(self):
        self.Body = self.Doc.addObject("PartDesign::Body", "Body")
        self.PadSketch = self.Doc.addObject("Sketcher::SketchObject", "PadSketch")
        self.Body.addObject(self.PadSketch)
        TestSketcherApp.CreateRectangleSketch(self.PadSketch, (0, 0), (10, 10))
        self.Doc.recompute()
        self.Pad = self.Doc.addObject("PartDesign::Pad", "Pad")
        self.Body.addObject(self.Pad)
        self.Pad.Profile = self.PadSketch
        self.Pad.Length = 1
        self.Pad.Reversed = 1
        self.Doc.recompute()
        self.PocketSketch = self.Doc.addObject("Sketcher::SketchObject", "PocketSketch")
        self.Body.addObject(self.PocketSketch)
        TestSketcherApp.CreateRectangleSketch(self.PocketSketch, (2.5, 2.5), (5, 5))
        self.Doc.recompute()
        self.Pocket = self.Doc.addObject("PartDesign::Pocket", "Pocket")
        self.Body.addObject(self.Pocket)
        self.Pocket.Profile = self.PocketSketch
        self.Pocket.Length = 1
        self.Doc.recompute()
        self.PocketSketch1 = self.Doc.addObject("Sketcher::SketchObject", "PocketSketch")
        self.Body.addObject(self.PocketSketch1)
        self.PocketSketch1.MapMode = "FlatFace"
        self.PocketSketch1.AttachmentSupport = (self.Doc.XZ_Plane, [""])
        self.Doc.recompute()
        TestSketcherApp.CreateRectangleSketch(self.PocketSketch1, (2.5, -0.75), (5, 0.50))
        self.Doc.recompute()
        self.Pocket001 = self.Doc.addObject("PartDesign::Pocket", "Pocket001")
        self.Body.addObject(self.Pocket001)
        self.Pocket001.Profile = self.PocketSketch1
        self.Pocket001.Type = 1
        self.Doc.recompute()
        self.assertAlmostEqual(self.Pocket001.Shape.Volume, 62.5)

    def testPocketToFirstCase(self):
        self.Body = self.Doc.addObject("PartDesign::Body", "Body")
        self.PadSketch = self.Doc.addObject("Sketcher::SketchObject", "PadSketch")
        self.Body.addObject(self.PadSketch)
        TestSketcherApp.CreateRectangleSketch(self.PadSketch, (0, 0), (10, 10))
        self.Doc.recompute()
        self.Pad = self.Doc.addObject("PartDesign::Pad", "Pad")
        self.Body.addObject(self.Pad)
        self.Pad.Profile = self.PadSketch
        self.Pad.Length = 1
        self.Pad.Reversed = 1
        self.Doc.recompute()
        self.PocketSketch = self.Doc.addObject("Sketcher::SketchObject", "PocketSketch")
        self.Body.addObject(self.PocketSketch)
        TestSketcherApp.CreateRectangleSketch(self.PocketSketch, (2.5, 2.5), (5, 5))
        self.Doc.recompute()
        self.Pocket = self.Doc.addObject("PartDesign::Pocket", "Pocket")
        self.Body.addObject(self.Pocket)
        self.Pocket.Profile = self.PocketSketch
        self.Pocket.Length = 1
        self.Doc.recompute()
        self.PocketSketch1 = self.Doc.addObject("Sketcher::SketchObject", "PocketSketch")
        self.Body.addObject(self.PocketSketch1)
        self.PocketSketch1.MapMode = "FlatFace"
        self.PocketSketch1.AttachmentSupport = (self.Doc.XZ_Plane, [""])
        self.Doc.recompute()
        TestSketcherApp.CreateRectangleSketch(self.PocketSketch1, (2.5, -1), (5, 1))
        self.Doc.recompute()
        self.Pocket001 = self.Doc.addObject("PartDesign::Pocket", "Pocket001")
        self.Body.addObject(self.Pocket001)
        self.Pocket001.Profile = self.PocketSketch1
        self.Pocket001.Type = 2
        self.Doc.recompute()
        self.assertAlmostEqual(self.Pocket001.Shape.Volume, 62.5)

    def testPocketToFaceCase(self):
        self.Body = self.Doc.addObject("PartDesign::Body", "Body")
        self.PadSketch = self.Doc.addObject("Sketcher::SketchObject", "PadSketch")
        self.Body.addObject(self.PadSketch)
        TestSketcherApp.CreateRectangleSketch(self.PadSketch, (0, 0), (10, 10))
        self.Doc.recompute()
        self.Pad = self.Doc.addObject("PartDesign::Pad", "Pad")
        self.Body.addObject(self.Pad)
        self.Pad.Profile = self.PadSketch
        self.Pad.Length = 1
        self.Pad.Reversed = 1
        self.Doc.recompute()
        self.PocketSketch = self.Doc.addObject("Sketcher::SketchObject", "PocketSketch")
        self.Body.addObject(self.PocketSketch)
        TestSketcherApp.CreateRectangleSketch(self.PocketSketch, (2.5, 2.5), (5, 5))
        self.Doc.recompute()
        self.Pocket = self.Doc.addObject("PartDesign::Pocket", "Pocket")
        self.Body.addObject(self.Pocket)
        self.Pocket.Profile = self.PocketSketch
        self.Pocket.Length = 1
        self.Doc.recompute()
        self.PocketSketch1 = self.Doc.addObject("Sketcher::SketchObject", "PocketSketch")
        self.Body.addObject(self.PocketSketch1)
        self.PocketSketch1.MapMode = "FlatFace"
        self.PocketSketch1.AttachmentSupport = (self.Doc.XZ_Plane, [""])
        self.Doc.recompute()
        TestSketcherApp.CreateRectangleSketch(self.PocketSketch1, (0, -1), (10, 1))
        self.Doc.recompute()
        self.Pocket001 = self.Doc.addObject("PartDesign::Pocket", "Pocket001")
        self.Body.addObject(self.Pocket001)
        self.Pocket001.Profile = self.PocketSketch1
        self.Pocket001.Type = 3
        # the target is the pocket's side wall at y = 2.5, found by geometry, not by index
        walls = [
            i + 1
            for i, f in enumerate(self.Pocket.Shape.Faces)
            if f.Surface.__class__.__name__ == "Plane"
            and abs(abs(f.normalAt(0, 0).y) - 1) < 1e-9
            and abs(f.CenterOfMass.y - 2.5) < 1e-9
        ]
        self.assertEqual(len(walls), 1)
        self.Pocket001.UpToFace = (self.Pocket, ["Face%d" % walls[0]])
        self.Doc.recompute()
        self.assertNotIn("Invalid", self.Pocket001.State)
        self.assertAlmostEqual(self.Pocket001.Shape.Volume, 50.0)

    def testPocketWithoutBaseIsAnError(self):
        # GH-28712: a pocket whose base disappeared used to turn into an additive solid
        self.Body = self.Doc.addObject("PartDesign::Body", "Body")
        self.PadSketch = self.Doc.addObject("Sketcher::SketchObject", "PadSketch")
        self.Body.addObject(self.PadSketch)
        TestSketcherApp.CreateRectangleSketch(self.PadSketch, (0, 0), (10, 10))
        self.Doc.recompute()
        self.Pad = self.Doc.addObject("PartDesign::Pad", "Pad")
        self.Body.addObject(self.Pad)
        self.Pad.Profile = self.PadSketch
        self.Pad.Length = 5
        self.Doc.recompute()
        self.PocketSketch = self.Doc.addObject("Sketcher::SketchObject", "PocketSketch")
        self.Body.addObject(self.PocketSketch)
        TestSketcherApp.CreateRectangleSketch(self.PocketSketch, (2, 2), (4, 4))
        self.Doc.recompute()
        self.Pocket = self.Doc.addObject("PartDesign::Pocket", "Pocket")
        self.Body.addObject(self.Pocket)
        self.Pocket.Profile = self.PocketSketch
        self.Pocket.Length = 2
        self.Doc.recompute()
        self.assertTrue(self.Pocket.isValid())
        self.Body.removeObject(self.Pad)
        self.Doc.removeObject(self.Pad.Name)
        self.Doc.recompute()
        self.assertFalse(self.Pocket.isValid())

    def testPocketOnInsideOutBaseStillCuts(self):
        """A base solid with reversed orientation is cut, not left unchanged or padded (GH-18861)"""
        base = self.Doc.addObject("Part::Feature", "Reversed")
        base.Shape = Part.makeBox(40, 30, 10).reversed()
        body = self.Doc.addObject("PartDesign::Body", "Body")
        body.BaseFeature = base
        self.Doc.recompute()
        sketch = body.newObject("Sketcher::SketchObject", "Sketch")
        sketch.Placement.Base = FreeCAD.Vector(0, 0, 10)
        TestSketcherApp.CreateRectangleSketch(sketch, (5, 5), (10, 7))
        pocket = body.newObject("PartDesign::Pocket", "Pocket")
        pocket.Profile = sketch
        pocket.Length = 4
        self.Doc.recompute()
        self.assertTrue(pocket.isValid(), pocket.getStatusString())
        self.assertAlmostEqual(pocket.Shape.Volume, 40 * 30 * 10 - 10 * 7 * 4, 6)
        pad = body.newObject("PartDesign::Pad", "Pad")
        pad.Profile = sketch
        pad.Length = 4
        self.Doc.recompute()
        self.assertTrue(pad.isValid(), pad.getStatusString())
        self.assertAlmostEqual(pad.Shape.Volume, 40 * 30 * 10, 6)
        self.assertAlmostEqual(pad.Shape.BoundBox.ZMax, 14, 6)

    def testFirstPocketOnAFaceOfAnotherBodySaysWhy(self):
        """A first-feature pocket sketched on another body's face has nothing to cut (GH-15971)"""
        other = self.Doc.addObject("PartDesign::Body", "Other")
        box = other.newObject("PartDesign::AdditiveBox", "Box")
        box.Length, box.Width, box.Height = 40, 30, 10
        self.Doc.recompute()
        for mode in ("Length", "ThroughAll", "UpToFirst", "UpToFace"):
            body = self.Doc.addObject("PartDesign::Body", "Body")
            body.Placement.Base = FreeCAD.Vector(100, 0, 0)
            sketch = body.newObject("Sketcher::SketchObject", "Sketch")
            sketch.AttachmentSupport = (box, ["Face6"])
            sketch.MapMode = "FlatFace"
            TestSketcherApp.CreateRectangleSketch(sketch, (5, 5), (10, 7))
            pocket = body.newObject("PartDesign::Pocket", "Pocket")
            pocket.Profile = sketch
            pocket.Length = 4
            pocket.Type = mode
            self.Doc.recompute()
            self.assertFalse(pocket.isValid(), mode)
            self.assertIn("without a base feature", pocket.getStatusString(), mode)
            self.assertTrue(pocket.Shape.isNull(), mode)
            self.assertAlmostEqual(other.Shape.Volume, 40 * 30 * 10, 6)

    def testBodyFollowsItsTipWhenAnUnusedSketchFails(self):
        """A failing sketch nothing is built on does not freeze the Body shape (GH-25567)"""
        body = self.Doc.addObject("PartDesign::Body", "Body")
        box = body.newObject("PartDesign::AdditiveBox", "Box")
        box.Length, box.Width, box.Height = 40, 30, 10
        sketch = body.newObject("Sketcher::SketchObject", "Sketch")
        sketch.Placement.Base = FreeCAD.Vector(0, 0, 10)
        TestSketcherApp.CreateRectangleSketch(sketch, (5, 5), (10, 10))
        pocket = body.newObject("PartDesign::Pocket", "Pocket")
        pocket.Profile = sketch
        pocket.Length = 3
        self.Doc.recompute()
        floor = [
            "Face%d" % (i + 1)
            for i, face in enumerate(pocket.Shape.Faces)
            if abs(face.CenterOfMass.z - 7) < 1e-6
        ]
        unused = body.newObject("Sketcher::SketchObject", "Unused")
        unused.AttachmentSupport = (pocket, floor)
        unused.MapMode = "FlatFace"
        self.Doc.recompute()
        self.assertAlmostEqual(body.Shape.Volume, 40 * 30 * 10 - 10 * 10 * 3, 6)
        # the pocket floor the unused sketch sits on disappears
        pocket.Type = "ThroughAll"
        self.Doc.recompute()
        self.assertFalse(unused.isValid())
        self.assertTrue(pocket.isValid())
        self.assertAlmostEqual(pocket.Shape.Volume, 40 * 30 * 10 - 10 * 10 * 10, 6)
        self.assertAlmostEqual(body.Shape.Volume, pocket.Shape.Volume, 6)
        # a failing Tip still leaves the last good body shape
        sketch.delGeometries(list(range(sketch.GeometryCount)))
        self.Doc.recompute()
        self.assertFalse(pocket.isValid())
        self.assertAlmostEqual(body.Shape.Volume, 40 * 30 * 10 - 10 * 10 * 10, 6)

    def tearDown(self):
        # closing doc
        FreeCAD.closeDocument("PartDesignTestPocket")
        # print ("omit closing document for debugging")
