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

import unittest

import FreeCAD
import Part
from FreeCAD import Base
import TestSketcherApp


class TestPad(unittest.TestCase):
    def setUp(self):
        self.Doc = FreeCAD.newDocument("PartDesignTestPad")

    def testBoxCase(self):
        self.PadSketch = self.Doc.addObject("Sketcher::SketchObject", "SketchPad")
        TestSketcherApp.CreateSlotPlateSet(self.PadSketch)
        self.Doc.recompute()
        self.Pad = self.Doc.addObject("PartDesign::Pad", "Pad")
        self.Pad.Profile = self.PadSketch
        self.Doc.recompute()
        self.assertEqual(len(self.Pad.Shape.Faces), 6)

    def testSketchOnBasePlane(self):
        self.Body = self.Doc.addObject("PartDesign::Body", "Body")
        self.PadSketch = self.Doc.addObject("Sketcher::SketchObject", "SketchPad")
        self.PadSketch.AttachmentSupport = (self.Doc.XY_Plane, [""])
        self.PadSketch.MapMode = "FlatFace"
        self.Body.addObject(self.PadSketch)
        TestSketcherApp.CreateSlotPlateSet(self.PadSketch)
        self.Doc.recompute()
        self.Pad = self.Doc.addObject("PartDesign::Pad", "Pad")
        self.Pad.Profile = self.PadSketch
        self.Body.addObject(self.Pad)
        self.Doc.recompute()
        self.assertEqual(len(self.Pad.Shape.Faces), 6)

    def testSketchOnDatumPlane(self):
        self.Body = self.Doc.addObject("PartDesign::Body", "Body")
        self.DatumPlane = self.Doc.addObject("PartDesign::Plane", "DatumPlane")
        self.DatumPlane.AttachmentSupport = (self.Doc.XY_Plane, [""])
        self.DatumPlane.MapMode = "FlatFace"
        self.Body.addObject(self.DatumPlane)
        self.PadSketch = self.Doc.addObject("Sketcher::SketchObject", "SketchPad")
        self.PadSketch.AttachmentSupport = (self.DatumPlane, [""])
        self.PadSketch.MapMode = "FlatFace"
        self.Body.addObject(self.PadSketch)
        TestSketcherApp.CreateSlotPlateSet(self.PadSketch)
        self.Doc.recompute()
        self.Pad = self.Doc.addObject("PartDesign::Pad", "Pad")
        self.Pad.Profile = self.PadSketch
        self.Body.addObject(self.Pad)
        self.Doc.recompute()
        self.assertEqual(len(self.Pad.Shape.Faces), 6)

    def testSketchAttachmentDoesNotImportExternalBody(self):
        source_body = self.Doc.addObject("PartDesign::Body", "SourceBody")
        source_box = source_body.newObject("PartDesign::AdditiveBox", "SourceBox")
        source_box.Length = 1
        source_box.Width = 1
        source_box.Height = 1

        target_body = self.Doc.addObject("PartDesign::Body", "TargetBody")
        sketch = target_body.newObject("Sketcher::SketchObject", "SketchPad")
        sketch.AttachmentSupport = (source_body, [""])
        sketch.MapMode = "ObjectXY"
        TestSketcherApp.CreateRectangleSketch(sketch, (2, 0), (1, 1))

        pad = target_body.newObject("PartDesign::Pad", "Pad")
        pad.Profile = sketch
        pad.Length = 1
        self.Doc.recompute()

        self.assertIsNone(pad.BaseFeature)
        self.assertEqual(len(pad.Shape.Solids), 1)
        self.assertAlmostEqual(pad.Shape.Volume, 1)

    def testStartOffsetAndReference(self):
        self.PadSketch = self.Doc.addObject("Sketcher::SketchObject", "SketchPad")
        TestSketcherApp.CreateRectangleSketch(self.PadSketch, (0, 0), (1, 1))
        self.Doc.recompute()

        self.Pad = self.Doc.addObject("PartDesign::Pad", "Pad")
        self.Pad.Profile = self.PadSketch
        self.Pad.StartType = "Offset"
        self.Pad.StartOffset = 2
        self.Pad.Length = 3
        self.Doc.recompute()
        self.assertAlmostEqual(self.Pad.Shape.BoundBox.ZMin, 2.0)
        self.assertAlmostEqual(self.Pad.Shape.BoundBox.ZMax, 5.0)

        reference = self.Doc.addObject("Part::Feature", "Reference")
        outer = Part.makeCylinder(2, 1, Base.Vector(0, 0, 10))
        inner = Part.makeCylinder(1, 1, Base.Vector(0, 0, 10))
        reference.Shape = outer.cut(inner)
        top_face = max(
            range(1, len(reference.Shape.Faces) + 1),
            key=lambda index: reference.Shape.Faces[index - 1].CenterOfMass.z,
        )
        self.Pad.StartReference = (reference, [f"Face{top_face}"])
        self.Pad.StartType = "Reference"
        self.Pad.StartOffset = 2
        self.Doc.recompute()
        self.assertAlmostEqual(self.Pad.Shape.BoundBox.ZMin, 13.0)
        self.assertAlmostEqual(self.Pad.Shape.BoundBox.ZMax, 16.0)

    def testStartReferenceInternalSketchFace(self):
        self.PadSketch = self.Doc.addObject("Sketcher::SketchObject", "SketchPad")
        TestSketcherApp.CreateRectangleSketch(self.PadSketch, (0, 0), (1, 1))
        self.Doc.recompute()

        reference = self.Doc.addObject("Sketcher::SketchObject", "Reference")
        reference.MakeInternals = True
        reference.Placement.Base = Base.Vector(0, 0, 10)
        TestSketcherApp.CreateRectangleSketch(reference, (0, 0), (1, 1))
        self.Doc.recompute()

        self.Pad = self.Doc.addObject("PartDesign::Pad", "Pad")
        self.Pad.Profile = self.PadSketch
        self.Pad.Length = 3
        self.Pad.StartReference = (reference, ["InternalFace1"])
        self.Pad.StartType = "Reference"
        self.Pad.StartOffset = 2
        self.Doc.recompute()
        self.assertAlmostEqual(self.Pad.Shape.BoundBox.ZMin, 12.0)
        self.assertAlmostEqual(self.Pad.Shape.BoundBox.ZMax, 15.0)

    def testStartOffsetForTwoSidedAndSymmetricPad(self):
        self.PadSketch = self.Doc.addObject("Sketcher::SketchObject", "SketchPad")
        TestSketcherApp.CreateRectangleSketch(self.PadSketch, (0, 0), (1, 1))
        self.Doc.recompute()

        self.Pad = self.Doc.addObject("PartDesign::Pad", "Pad")
        self.Pad.Profile = self.PadSketch
        self.Pad.StartType = "Offset"
        self.Pad.StartOffset = 2
        self.Pad.SideType = "Two sides"
        self.Pad.Length = 1
        self.Pad.Length2 = 1
        self.Doc.recompute()
        self.assertAlmostEqual(self.Pad.Shape.BoundBox.ZMin, 1.0)
        self.assertAlmostEqual(self.Pad.Shape.BoundBox.ZMax, 3.0)

        self.Pad.SideType = "Symmetric"
        self.Pad.Length = 4
        self.Doc.recompute()
        self.assertAlmostEqual(self.Pad.Shape.BoundBox.ZMin, 0.0)
        self.assertAlmostEqual(self.Pad.Shape.BoundBox.ZMax, 4.0)

    def testPadToFirstCase(self):
        self.Body = self.Doc.addObject("PartDesign::Body", "Body")
        # Make first offset cube Pad
        self.PadSketch = self.Doc.addObject("Sketcher::SketchObject", "SketchPad")
        self.Body.addObject(self.PadSketch)
        TestSketcherApp.CreateRectangleSketch(self.PadSketch, (0, 1), (1, 1))
        self.Doc.recompute()
        self.Pad = self.Doc.addObject("PartDesign::Pad", "Pad")
        self.Body.addObject(self.Pad)
        self.Pad.Profile = self.PadSketch
        self.Pad.Length = 1
        self.Doc.recompute()
        # Make second pad on different plane and pad to first
        self.PadSketch1 = self.Doc.addObject("Sketcher::SketchObject", "SketchPad1")
        self.Body.addObject(self.PadSketch1)
        self.PadSketch1.MapMode = "FlatFace"
        self.PadSketch1.AttachmentSupport = (self.Doc.XZ_Plane, [""])
        self.Doc.recompute()
        TestSketcherApp.CreateRectangleSketch(self.PadSketch1, (0, 0), (1, 1))
        self.Doc.recompute()
        self.Pad1 = self.Doc.addObject("PartDesign::Pad", "Pad1")
        self.Body.addObject(self.Pad1)
        self.Pad1.Profile = self.PadSketch1
        self.Pad1.Type = 2
        self.Pad1.Reversed = 1
        self.Doc.recompute()
        self.assertAlmostEqual(self.Pad1.Shape.Volume, 2.0)

    def testPadtoLastCase(self):
        self.Body = self.Doc.addObject("PartDesign::Body", "Body")
        # Make first offset cube Pad
        self.PadSketch = self.Doc.addObject("Sketcher::SketchObject", "SketchPad")
        self.Body.addObject(self.PadSketch)
        TestSketcherApp.CreateRectangleSketch(self.PadSketch, (0.5, 1), (0.5, 2))
        self.Doc.recompute()
        self.Pad = self.Doc.addObject("PartDesign::Pad", "Pad")
        self.Body.addObject(self.Pad)
        self.Pad.Profile = self.PadSketch
        self.Pad.Length = 1
        self.Doc.recompute()
        # Make second pad on different plane and pad to first
        self.PadSketch1 = self.Doc.addObject("Sketcher::SketchObject", "SketchPad1")
        self.Body.addObject(self.PadSketch1)
        self.PadSketch1.MapMode = "FlatFace"
        self.PadSketch1.AttachmentSupport = (self.Doc.XZ_Plane, [""])
        self.Doc.recompute()
        TestSketcherApp.CreateRectangleSketch(self.PadSketch1, (0, 0), (1, 1))
        self.Doc.recompute()
        self.Pad1 = self.Doc.addObject("PartDesign::Pad", "Pad1")
        self.Body.addObject(self.Pad1)
        self.Pad1.Profile = self.PadSketch1
        self.Pad1.Type = 1
        self.Pad1.Reversed = 1
        self.Doc.recompute()
        self.assertAlmostEqual(self.Pad1.Shape.Volume, 3.0)

    def testPadToFaceCase(self):
        self.Body = self.Doc.addObject("PartDesign::Body", "Body")
        # Make first offset cube Pad
        self.PadSketch = self.Doc.addObject("Sketcher::SketchObject", "SketchPad")
        self.Body.addObject(self.PadSketch)
        TestSketcherApp.CreateRectangleSketch(self.PadSketch, (0, 1), (1, 1))
        self.Doc.recompute()
        self.Pad = self.Doc.addObject("PartDesign::Pad", "Pad")
        self.Body.addObject(self.Pad)
        self.Pad.Profile = self.PadSketch
        self.Pad.Length = 1
        self.Doc.recompute()
        # Make second pad on different plane and pad to face on first
        self.PadSketch1 = self.Doc.addObject("Sketcher::SketchObject", "SketchPad1")
        self.Body.addObject(self.PadSketch1)
        self.PadSketch1.MapMode = "FlatFace"
        self.PadSketch1.AttachmentSupport = (self.Doc.XZ_Plane, [""])
        self.Doc.recompute()
        TestSketcherApp.CreateRectangleSketch(self.PadSketch1, (0, 0), (1, 1))
        self.Doc.recompute()
        self.Pad1 = self.Doc.addObject("PartDesign::Pad", "Pad1")
        self.Body.addObject(self.Pad1)
        self.Pad1.Profile = self.PadSketch1
        self.Pad1.Type = 3
        self.Pad1.UpToFace = (self.Pad, ["Face3"])
        self.Pad1.Reversed = 1
        self.Doc.recompute()
        self.assertAlmostEqual(self.Pad1.Shape.Volume, 2.0)

    def testPadTwoDimensionsCase(self):
        self.Body = self.Doc.addObject("PartDesign::Body", "Body")
        # Make first offset cube Pad
        self.PadSketch = self.Doc.addObject("Sketcher::SketchObject", "SketchPad")
        self.Body.addObject(self.PadSketch)
        TestSketcherApp.CreateRectangleSketch(self.PadSketch, (0, 1), (1, 1))
        self.Doc.recompute()
        self.Pad = self.Doc.addObject("PartDesign::Pad", "Pad")
        self.Body.addObject(self.Pad)
        self.Pad.Profile = self.PadSketch
        self.Pad.Length = 1
        self.Doc.recompute()
        # Make second pad on different plane and pad to face on first
        self.PadSketch1 = self.Doc.addObject("Sketcher::SketchObject", "SketchPad1")
        self.Body.addObject(self.PadSketch1)
        self.PadSketch1.MapMode = "FlatFace"
        self.PadSketch1.AttachmentSupport = (self.Doc.XZ_Plane, [""])
        self.Doc.recompute()
        TestSketcherApp.CreateRectangleSketch(self.PadSketch1, (0, 0), (1, 1))
        self.Doc.recompute()
        self.Pad1 = self.Doc.addObject("PartDesign::Pad", "Pad1")
        self.Body.addObject(self.Pad1)
        self.Pad1.Profile = self.PadSketch1
        self.Pad1.SideType = 1
        self.Pad1.Length = 1.0
        self.Pad1.Length2 = 2.0
        self.Pad1.Reversed = 1
        self.Doc.recompute()
        self.assertAlmostEqual(self.Pad1.Shape.Volume, 4.0)

    def testPadToConcaveCase(self):
        self.Body = self.Doc.addObject("PartDesign::Body", "Body")
        # Make a half revolution
        self.RevolutionSketch = self.Doc.addObject("Sketcher::SketchObject", "SketchPad")
        self.Body.addObject(self.RevolutionSketch)
        TestSketcherApp.CreateRectangleSketch(self.RevolutionSketch, (9, 0), (10, 5))
        self.Doc.recompute()
        self.Revolution = self.Doc.addObject("PartDesign::Revolution", "Revolution")
        self.Body.addObject(self.Revolution)
        self.Revolution.Profile = self.RevolutionSketch
        self.Revolution.ReferenceAxis = (self.RevolutionSketch, ["V_Axis"])
        self.Revolution.Angle = 180
        self.Doc.recompute()
        # Make a sketch and pad to first
        self.PadSketch = self.Doc.addObject("Sketcher::SketchObject", "SketchPad")
        self.Body.addObject(self.PadSketch)
        self.Doc.recompute()
        TestSketcherApp.CreateRectangleSketch(self.PadSketch, (0, 0), (1, 1))
        self.Doc.recompute()
        self.Pad = self.Doc.addObject("PartDesign::Pad", "Pad")
        self.Body.addObject(self.Pad)
        self.Pad.Profile = self.PadSketch
        self.Pad.Type = 2
        self.Pad.Reversed = True
        self.Doc.recompute()
        self.assertAlmostEqual(self.Pad.Shape.Volume, 2208.0963, places=4)

    def testPadToShapeCase(self):
        self.Body = self.Doc.addObject("PartDesign::Body", "Body")
        # Make first offset cube Pad
        self.PadSketch = self.Doc.addObject("Sketcher::SketchObject", "SketchPad")
        self.Body.addObject(self.PadSketch)
        TestSketcherApp.CreateRectangleSketch(self.PadSketch, (0, 1), (1, 1))
        self.Doc.recompute()
        self.Pad = self.Doc.addObject("PartDesign::Pad", "Pad")
        self.Body.addObject(self.Pad)
        self.Pad.Profile = self.PadSketch
        self.Pad.Length = 1
        self.Doc.recompute()
        # Make second pad on different plane and pad to first
        self.PadSketch1 = self.Doc.addObject("Sketcher::SketchObject", "SketchPad1")
        self.Body.addObject(self.PadSketch1)
        self.PadSketch1.MapMode = "FlatFace"
        self.PadSketch1.AttachmentSupport = (self.Doc.XZ_Plane, [""])
        self.PadSketch1.AttachmentOffset.Rotation.Axis = Base.Vector(0, 1, 0)
        self.PadSketch1.AttachmentOffset.Rotation.Angle = 0.436332  # 25°
        self.PadSketch1.AttachmentOffset.Base.z = 1
        self.Doc.recompute()
        TestSketcherApp.CreateRectangleSketch(self.PadSketch1, (1, 0), (1, 1))
        self.Doc.recompute()
        self.Pad1 = self.Doc.addObject("PartDesign::Pad", "Pad1")
        self.Body.addObject(self.Pad1)
        self.Pad1.Profile = self.PadSketch1
        self.Pad1.Type = 5
        self.Doc.recompute()
        self.assertAlmostEqual(self.Pad1.Shape.Volume, 2.58787, places=4)

    def testPadToPlaneCustomDir(self):
        self.Body = self.Doc.addObject("PartDesign::Body", "Body")
        # Make first offset cube Pad
        self.PadSketch = self.Doc.addObject("Sketcher::SketchObject", "SketchPad")
        self.Body.addObject(self.PadSketch)
        TestSketcherApp.CreateRectangleSketch(self.PadSketch, (0, 1), (1, 1))
        self.Doc.recompute()
        self.Pad = self.Doc.addObject("PartDesign::Pad", "Pad")
        self.Body.addObject(self.Pad)
        self.Pad.Profile = self.PadSketch
        self.Pad.Type = 3
        self.Doc.Pad.UseCustomVector = True
        self.Doc.Pad.Direction = Base.Vector(0, 1, 1)
        self.Pad.UpToFace = (self.Doc.XZ_Plane, [""])
        self.Doc.recompute()
        self.assertAlmostEqual(self.Pad.Shape.Volume, 1.5)

    def testPadUpToUnreachableShapeSaysToSelectFaces(self):
        """Up to Shape on a multi-face shape the profile cannot reach explains what to do (GH-23154)."""
        body = self.Doc.addObject("PartDesign::Body", "Body")
        body.AllowCompound = True
        for i, x in enumerate((-27, 13)):
            box = body.newObject("PartDesign::AdditiveBox", "Box%d" % i)
            box.Length = box.Width = 14
            box.Height = 5
            box.Placement.Base = Base.Vector(x, -7, 20)
            self.Doc.recompute()
        sketch = body.newObject("Sketcher::SketchObject", "Sketch")
        sketch.AttachmentSupport = (self.Doc.XY_Plane, [""])
        sketch.MapMode = "FlatFace"
        sketch.addGeometry(Part.Circle(Base.Vector(-20, 0, 0), Base.Vector(0, 0, 1), 5))
        sketch.addGeometry(Part.Circle(Base.Vector(20, 0, 0), Base.Vector(0, 0, 1), 5))
        self.Doc.recompute()
        pad = body.newObject("PartDesign::Pad", "Pad")
        pad.Profile = sketch
        pad.Type = "UpToShape"
        pad.UpToShape = [(box, "")]
        self.Doc.recompute()
        self.assertIn("Invalid", pad.State)
        self.assertIn("please select faces", pad.getStatusString())

    def testPadToFirstFaceOnlyPartlyOverProfile(self):
        # GH-16297: the face the profile overlaps does not lie under the profile centre
        body = self.Doc.addObject("PartDesign::Body", "Body")

        def circles(name, z, *circles):
            sketch = body.newObject("Sketcher::SketchObject", name)
            sketch.AttachmentSupport = [(body.Origin.OriginFeatures[3], "")]
            sketch.MapMode = "FlatFace"
            sketch.AttachmentOffset = FreeCAD.Placement(Base.Vector(0, 0, z), FreeCAD.Rotation())
            for x, radius in circles:
                sketch.addGeometry(Part.Circle(Base.Vector(x, 0, 0), Base.Vector(0, 0, 1), radius))
            return sketch

        ring = body.newObject("PartDesign::Pad", "Ring")
        ring.Profile = circles("RingSketch", 20, (0, 30), (0, 29))
        ring.Length = 1
        self.Doc.recompute()
        boss = body.newObject("PartDesign::Pad", "Boss")
        boss.Profile = circles("BossSketch", 0, (27, 3))
        boss.Type = "UpToFirst"
        self.Doc.recompute()
        self.assertNotIn("Invalid", boss.State)
        self.assertAlmostEqual(boss.Shape.Volume - ring.Shape.Volume, 9 * 20 * 3.141592653589793, 3)

    def testTwoSidedPadKeepsTheNameOfItsTopFace(self):
        # GH-24915: a sketch on the top face jumped to the bottom when the pad got a second side
        body = self.Doc.addObject("PartDesign::Body", "Body")
        sketch = body.newObject("Sketcher::SketchObject", "Sketch")
        sketch.AttachmentSupport = [(body.Origin.OriginFeatures[3], "")]
        sketch.MapMode = "FlatFace"
        TestSketcherApp.CreateRectangleSketch(sketch, (-10, -10), (20, 20))
        pad = body.newObject("PartDesign::Pad", "Pad")
        pad.Profile = sketch
        pad.Length = 20
        self.Doc.recompute()
        top = [i for i, f in enumerate(pad.Shape.Faces, 1) if abs(f.CenterOfMass.z - 20) < 1e-6][0]
        sketch2 = body.newObject("Sketcher::SketchObject", "Sketch2")
        sketch2.AttachmentSupport = [(pad, "Face%d" % top)]
        sketch2.MapMode = "FlatFace"
        self.Doc.recompute()
        pad.SideType = "Two sides"
        pad.Length2 = 20
        self.Doc.recompute()
        self.assertAlmostEqual(sketch2.Placement.Base.z, 20.0)

    def testFailedFuseSuggestsAutomaticFuzzy(self):
        # GH-33814: a failing fuse names the automatic fuzzy tolerance while none is set
        body = self.Doc.addObject("PartDesign::Body", "Body")
        body.AllowCompound = False
        body.newObject("PartDesign::AdditiveBox", "Box")
        sketch = body.newObject("Sketcher::SketchObject", "Sketch")
        sketch.Placement.Base = FreeCAD.Vector(50, 0, 0)
        p = [(0, 0), (5, 0), (5, 5), (0, 5)]
        for i in range(4):
            sketch.addGeometry(
                Part.LineSegment(FreeCAD.Vector(*p[i], 0), FreeCAD.Vector(*p[(i + 1) % 4], 0))
            )
        pad = body.newObject("PartDesign::Pad", "Pad")
        pad.Profile = sketch
        pad.Length = 5
        self.Doc.recompute()
        self.assertIn("Invalid", pad.State)
        self.assertIn("Fuzzy Tolerance = -1", pad.getStatusString())
        pad.FuzzyTolerance = -1
        self.Doc.recompute()
        self.assertNotIn("Fuzzy Tolerance", pad.getStatusString())

    def testPadUpToCylinderNarrowerThanProfileIsRefused(self):
        """A profile wider than the cylinder it should end on gives an error, not a long prism (GH-18987)"""
        for width, reaches in ((60, True), (128, True), (131, False), (140, False)):
            body = self.Doc.addObject("PartDesign::Body", "Body")
            origin = {f.Role: f for f in body.Origin.OriginFeatures}
            ring = body.newObject("Sketcher::SketchObject", "Ring")
            ring.AttachmentSupport = (origin["XZ_Plane"], [""])
            ring.MapMode = "FlatFace"
            ring.addGeometry(Part.Circle(FreeCAD.Vector(0, 0, 0), FreeCAD.Vector(0, 0, 1), 64))
            shell = body.newObject("PartDesign::Pad", "Shell")
            shell.Profile = ring
            shell.Length = 70
            shell.Midplane = True
            self.Doc.recompute()
            cylinder = [
                i + 1
                for i, f in enumerate(shell.Shape.Faces)
                if f.Surface.TypeId == "Part::GeomCylinder"
            ][0]
            sketch = body.newObject("Sketcher::SketchObject", "Sketch")
            sketch.AttachmentSupport = (origin["XY_Plane"], [""])
            sketch.MapMode = "FlatFace"
            sketch.AttachmentOffset = FreeCAD.Placement(
                FreeCAD.Vector(0, 0, 150), FreeCAD.Rotation()
            )
            pts = [(-width / 2, -15), (width / 2, -15), (width / 2, 15), (-width / 2, 15)]
            for i in range(4):
                a, b = pts[i], pts[(i + 1) % 4]
                sketch.addGeometry(
                    Part.LineSegment(FreeCAD.Vector(a[0], a[1], 0), FreeCAD.Vector(b[0], b[1], 0))
                )
            pad = body.newObject("PartDesign::Pad", "Pad")
            pad.Profile = sketch
            pad.Type = "UpToFace"
            pad.UpToFace = (shell, ["Face%d" % cylinder])
            pad.Reversed = True
            self.Doc.recompute()
            if reaches:
                self.assertTrue(pad.isValid(), pad.getStatusString())
                self.assertTrue(pad.Shape.isValid())
                self.assertGreater(pad.Shape.BoundBox.ZMin, -64.001)
                self.assertAlmostEqual(pad.Shape.BoundBox.ZMax, 150, places=4)
            else:
                self.assertFalse(pad.isValid())
                self.assertIn("wider than the selected face", pad.getStatusString())
                self.assertAlmostEqual(body.Shape.Volume, shell.Shape.Volume, places=3)

    def testPadUpToFirstOnObliqueCylinder(self):
        """Up To First towards a pad with a custom direction ends on its surface (GH-33879)"""
        for radius, offset, reaches in ((3, 0, True), (3, 8, False), (12, 0, False)):
            body = self.Doc.addObject("PartDesign::Body", "Body")
            origin = {f.Role: f for f in body.Origin.OriginFeatures}
            circle = body.newObject("Sketcher::SketchObject", "Circle")
            circle.AttachmentSupport = (origin["XY_Plane"], [""])
            circle.MapMode = "FlatFace"
            circle.addGeometry(Part.Circle(FreeCAD.Vector(0, 0, 0), FreeCAD.Vector(0, 0, 1), 10))
            oblique = body.newObject("PartDesign::Pad", "Oblique")
            oblique.Profile = circle
            oblique.Length = 60
            oblique.UseCustomVector = True
            oblique.Direction = FreeCAD.Vector(0.4, 0, 1)
            oblique.AlongSketchNormal = False
            side = body.newObject("Sketcher::SketchObject", "Side")
            side.AttachmentSupport = (origin["YZ_Plane"], [""])
            side.MapMode = "FlatFace"
            side.AttachmentOffset = FreeCAD.Placement(FreeCAD.Vector(0, 0, -60), FreeCAD.Rotation())
            side.addGeometry(
                Part.Circle(FreeCAD.Vector(offset, 20, 0), FreeCAD.Vector(0, 0, 1), radius)
            )
            self.Doc.recompute()
            pad = body.newObject("PartDesign::Pad", "Pad")
            pad.Profile = side
            pad.Type = "UpToFirst"
            self.Doc.recompute()
            if reaches:
                self.assertTrue(pad.isValid(), pad.getStatusString())
                profile = Part.Face(Part.Wire(side.Shape.Edges))
                pieces = profile.extrude(FreeCAD.Vector(200, 0, 0)).cut(oblique.Shape).Solids
                expected = min(pieces, key=lambda s: s.BoundBox.XMin).Volume
                added = pad.Shape.Volume - oblique.Shape.Volume
                self.assertAlmostEqual(added / expected, 1.0, places=3)
                self.assertAlmostEqual(
                    pad.Shape.BoundBox.XMax, oblique.Shape.BoundBox.XMax, places=3
                )
            else:
                self.assertFalse(pad.isValid())
                self.assertIn("does not project completely", pad.getStatusString())
                self.assertAlmostEqual(body.Shape.Volume, oblique.Shape.Volume, places=3)

    def testFirstPadOnAFaceOfAnotherBodyIsOnlyThePad(self):
        """A sketch attached to another body's face does not pull that body in (GH-15971)"""
        other = self.Doc.addObject("PartDesign::Body", "Other")
        box = other.newObject("PartDesign::AdditiveBox", "Box")
        box.Length, box.Width, box.Height = 40, 30, 10
        self.Doc.recompute()
        body = self.Doc.addObject("PartDesign::Body", "Body")
        body.Placement.Base = FreeCAD.Vector(100, 0, 0)
        sketch = body.newObject("Sketcher::SketchObject", "Sketch")
        sketch.AttachmentSupport = (box, ["Face6"])
        sketch.MapMode = "FlatFace"
        TestSketcherApp.CreateRectangleSketch(sketch, (5, 5), (10, 7))
        pad = body.newObject("PartDesign::Pad", "Pad")
        pad.Profile = sketch
        pad.Length = 7
        self.Doc.recompute()
        self.assertTrue(pad.isValid(), pad.getStatusString())
        self.assertEqual(len(pad.Shape.Solids), 1)
        self.assertAlmostEqual(pad.Shape.Volume, 10 * 7 * 7, 6)
        self.assertAlmostEqual(other.Shape.Volume, 40 * 30 * 10, 6)
        # in the same body the support feature is still the implicit base (legacy files)
        sketch2 = other.newObject("Sketcher::SketchObject", "Sketch2")
        sketch2.AttachmentSupport = (box, ["Face6"])
        sketch2.MapMode = "FlatFace"
        TestSketcherApp.CreateRectangleSketch(sketch2, (5, 5), (10, 7))
        pad2 = other.newObject("PartDesign::Pad", "Pad2")
        pad2.Profile = sketch2
        pad2.Length = 7
        pad2.BaseFeature = None
        self.Doc.recompute()
        self.assertTrue(pad2.isValid(), pad2.getStatusString())
        self.assertAlmostEqual(pad2.Shape.Volume, 40 * 30 * 10 + 10 * 7 * 7, 6)

    def testPadUpToFirstOnTorusWiderThanTheTube(self):
        """A profile wider than the torus it should end on gives an error, not a pad that
        runs far past the body (GH-17228)"""
        for width, fits in ((4, True), (10, False)):
            with self.subTest(width=width):
                body = self.Doc.addObject("PartDesign::Body", "Body")
                ring = body.newObject("Sketcher::SketchObject", "Ring")
                ring.AttachmentSupport = (self.Doc.getObject("XZ_Plane"), [""])
                ring.MapMode = "FlatFace"
                ring.addGeometry(Part.Circle(Base.Vector(20, 0, 0), Base.Vector(0, 0, 1), 3))
                self.Doc.recompute()
                torus = body.newObject("PartDesign::Revolution", "Torus")
                torus.Profile = ring
                torus.ReferenceAxis = (ring, ["V_Axis"])
                self.Doc.recompute()
                sketch = body.newObject("Sketcher::SketchObject", "Sketch")
                sketch.AttachmentSupport = (self.Doc.getObject("XY_Plane"), [""])
                sketch.MapMode = "FlatFace"
                sketch.AttachmentOffset = FreeCAD.Placement(
                    Base.Vector(0, 0, 20), FreeCAD.Rotation()
                )
                half = width / 2
                corners = [
                    (20 - half, -half),
                    (20 + half, -half),
                    (20 + half, half),
                    (20 - half, half),
                ]
                for index, (x, y) in enumerate(corners):
                    nx, ny = corners[(index + 1) % 4]
                    sketch.addGeometry(
                        Part.LineSegment(Base.Vector(x, y, 0), Base.Vector(nx, ny, 0))
                    )
                self.Doc.recompute()
                pad = body.newObject("PartDesign::Pad", "Pad")
                pad.Profile = sketch
                pad.Type = "UpToFirst"
                pad.Reversed = True
                self.Doc.recompute()
                if fits:
                    self.assertTrue(pad.isValid())
                    # from z=20 down to the tube top at z=3 and a little into its curvature
                    self.assertGreater(pad.AddSubShape.Volume, width * width * 17)
                    self.assertLess(pad.AddSubShape.Volume, width * width * 18)
                else:
                    self.assertFalse(pad.isValid())
                    self.assertIn("wider than the selected face", pad.getStatusString())

    def testTwoSidedUpToFacePadKeepsItsNamesWhenAWallMoves(self):
        """Both sides come from one profile; side 2 must not get geometry dependent names
        (GH-31651)"""
        V = FreeCAD.Vector
        body = self.Doc.addObject("PartDesign::Body", "Body")
        plate = body.newObject("PartDesign::AdditiveBox", "Plate")
        plate.Length, plate.Width, plate.Height = 60, 20, 10
        plate.Placement.Base = V(0, -20, 0)
        wall1 = body.newObject("PartDesign::AdditiveBox", "Wall1")
        wall1.Length, wall1.Width, wall1.Height = 10, 20, 20
        wall1.Placement.Base = V(0, -20, 10)
        wall2 = body.newObject("PartDesign::AdditiveBox", "Wall2")
        wall2.Length, wall2.Width, wall2.Height = 10, 20, 20
        wall2.Placement.Base = V(50, -20, 10)
        self.Doc.recompute()

        def inner(x):
            return [
                "Face%d" % (i + 1)
                for i, face in enumerate(wall2.Shape.Faces)
                if abs(face.CenterOfMass.x - x) < 1e-6
                and face.CenterOfMass.z > 10
                and face.BoundBox.XLength < 1e-6
            ]

        sketch = body.newObject("Sketcher::SketchObject", "Sketch")
        sketch.AttachmentSupport = (self.Doc.getObject("YZ_Plane"), [""])
        sketch.MapMode = "FlatFace"
        sketch.AttachmentOffset = FreeCAD.Placement(V(0, 0, 25), FreeCAD.Rotation())
        TestSketcherApp.CreateRectangleSketch(sketch, (5, 15), (10, 8))
        pad = body.newObject("PartDesign::Pad", "Bridge")
        pad.Profile = sketch
        pad.Refine = False
        pad.SideType = "Two sides"
        pad.Type = "UpToFace"
        pad.UpToFace = (wall2, inner(50))
        pad.Type2 = "UpToFace"
        pad.UpToFace2 = (wall2, inner(10))
        self.Doc.recompute()
        self.assertAlmostEqual(pad.Shape.Volume, 20000 + 40 * 80, 6)
        lower = [
            "Edge%d" % (i + 1)
            for i, edge in enumerate(pad.Shape.Edges)
            if abs(edge.BoundBox.ZMin - 15) < 1e-6
            and abs(edge.BoundBox.ZMax - 15) < 1e-6
            and edge.BoundBox.XLength > 5
        ]
        self.assertEqual(len(lower), 4)
        fillet = body.newObject("PartDesign::Fillet", "Fillet")
        fillet.Base = (pad, lower)
        fillet.Radius = 1
        self.Doc.recompute()
        self.assertTrue(fillet.isValid(), fillet.getStatusString())
        blend = pad.Shape.Volume - fillet.Shape.Volume
        for length in (70, 55, 60):
            plate.Length = length
            wall2.Placement.Base = V(length - 10, -20, 10)
            self.Doc.recompute()
            self.assertTrue(fillet.isValid(), fillet.getStatusString())
            self.assertFalse([name for name in fillet.Base[1] if name.startswith("?")])
            bridge = (length - 20) * 80
            self.assertAlmostEqual(pad.Shape.Volume, length * 200 + 2 * 4000 + bridge, 6)
            self.assertAlmostEqual(
                pad.Shape.Volume - fillet.Shape.Volume, blend * (length - 20) / 40, 6
            )

    def testRecomputeDoesNotGrowTheProfileShape(self):
        """GH-33926: changing the length must not add geometry to the sketch or the pad"""
        import re

        body = self.Doc.addObject("PartDesign::Body", "Body")
        sketch = body.newObject("Sketcher::SketchObject", "Sketch")
        pts = [(0, 0), (20, 0), (20, 10), (0, 10)]
        for i in range(4):
            sketch.addGeometry(
                Part.LineSegment(FreeCAD.Vector(*pts[i], 0), FreeCAD.Vector(*pts[(i + 1) % 4], 0))
            )
        sketch.addGeometry(Part.Circle(FreeCAD.Vector(10, 5, 0), FreeCAD.Vector(0, 0, 1), 2))
        pad = body.newObject("PartDesign::Pad", "Pad")
        pad.Profile = sketch
        pad.Length = 5
        self.Doc.recompute()

        def counts(shape):
            brep = shape.exportBrepToString()
            return [
                int(re.search(r"^%s (\d+)" % key, brep, re.M).group(1))
                for key in ("Surfaces", "Curve2ds", "Locations")
            ]

        before = (counts(sketch.Shape), counts(pad.Shape))
        names = sorted(pad.Shape.ElementReverseMap.keys())
        for i in range(1, 11):
            pad.Length = 5 + i * 0.5
            self.Doc.recompute()
        pad.Length = 5
        self.Doc.recompute()
        self.assertEqual((counts(sketch.Shape), counts(pad.Shape)), before)
        self.assertEqual(sorted(pad.Shape.ElementReverseMap.keys()), names)
        self.assertAlmostEqual(pad.Shape.Volume, 20 * 10 * 5 - 3.141592653589793 * 4 * 5, 6)

    def tearDown(self):
        # closing doc
        FreeCAD.closeDocument("PartDesignTestPad")
        # print ("omit closing document for debugging")
