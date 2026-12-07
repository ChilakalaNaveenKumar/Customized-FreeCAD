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

App = FreeCAD


class TestDraft(unittest.TestCase):
    def setUp(self):
        self.Doc = FreeCAD.newDocument("PartDesignTestDraft")

    def testSimpleDraft(self):
        # fix: create datum plane on YZ. create datum line on Z + 10i
        # find top face by first making list comprehension of Z-normal faces
        # and then find which has the higher center of mass Z-value
        self.Body = self.Doc.addObject("PartDesign::Body", "Body")
        self.Box = self.Doc.addObject("PartDesign::AdditiveBox", "Box")
        self.Body.addObject(self.Box)
        self.Box.Length = 10.00
        self.Box.Width = 10.00
        self.Box.Height = 10.00
        self.Doc.recompute()
        self.DatumPlane = self.Doc.addObject("PartDesign::Plane", "DatumPlane")
        self.DatumPlane.AttachmentSupport = [(self.Doc.YZ_Plane, "")]
        self.DatumPlane.MapMode = "FlatFace"
        self.Body.addObject(self.DatumPlane)
        self.Doc.recompute()
        self.DatumLine = self.Doc.addObject("PartDesign::Line", "DatumLine")
        self.DatumLine.AttachmentSupport = [(self.Doc.X_Axis, "")]
        self.DatumLine.MapMode = "TwoPointLine"
        self.Body.addObject(self.DatumLine)
        self.Doc.recompute()
        self.Draft = self.Doc.addObject("PartDesign::Draft", "Draft")
        # Draft.Base needs to be top face
        self.Faces = self.Box.Shape.Faces
        # Grab the two faces with Z-normals and find the higher one
        self.ZFaceIndexes = [
            i for i in range(len(self.Faces)) if self.Faces[i].Surface.Axis == App.Vector(0, 0, 1)
        ]
        if (
            self.Faces[self.ZFaceIndexes[0]].CenterOfMass.z
            > self.Faces[self.ZFaceIndexes[1]].CenterOfMass.z
        ):
            self.TopFaceIndex = self.ZFaceIndexes[0]
        else:
            self.TopFaceIndex = self.ZFaceIndexes[1]
        self.Draft.Base = (self.Box, ["Face" + str(self.TopFaceIndex + 1)])
        self.Draft.NeutralPlane = (self.DatumPlane, [""])
        self.Draft.PullDirection = (self.DatumLine, [""])
        self.Draft.Angle = 45.0
        self.Draft.Reversed = 1
        self.Body.addObject(self.Draft)
        self.Doc.recompute()
        if "Invalid" in self.Draft.State:
            self.Draft.Reversed = 0
            self.Doc.recompute()
        self.assertAlmostEqual(self.Draft.Shape.Volume, 1500)

    def testDraftFailureOnTaperedFaceIsExplained(self):
        # GH-28887: drafting the B-spline side of a tapered pad failed with an empty message
        body = self.Doc.addObject("PartDesign::Body", "Body")
        sketch = body.newObject("Sketcher::SketchObject", "Sketch")
        sketch.AttachmentSupport = (self.Doc.XY_Plane, [""])
        sketch.MapMode = "FlatFace"
        TestSketcherApp.CreateRectangleSketch(sketch, (0, 0), (20, 20))
        pad = body.newObject("PartDesign::Pad", "Pad")
        pad.Profile = sketch
        pad.Length = 10
        pad.TaperAngle = -30
        self.Doc.recompute()
        side = [
            i + 1
            for i, f in enumerate(pad.Shape.Faces)
            if f.Surface.__class__.__name__ == "BSplineSurface"
        ][0]
        draft = body.newObject("PartDesign::Draft", "Draft")
        draft.Base = (pad, ["Face%d" % side])
        draft.NeutralPlane = (self.Doc.XY_Plane, [""])
        draft.PullDirection = (self.Doc.Z_Axis, [""])
        draft.Angle = 10
        self.Doc.recompute()
        if not draft.isValid():
            self.assertTrue(draft.getStatusString().strip())

    def testGuessedNeutralPlaneFollowsThePlacement(self):
        """The guessed neutral plane uses the frame of the feature like an explicit one (PIT-P0560)."""
        volumes = []
        for rotated in (False, True):
            body = self.Doc.addObject("PartDesign::Body", "Body")
            box = body.newObject("PartDesign::AdditiveBox", "Box")
            box.Length = box.Width = box.Height = 10
            if rotated:
                box.Placement = App.Placement(
                    App.Vector(5, 6, 7), App.Rotation(App.Vector(1, 0, 0), 90)
                )
            self.Doc.recompute()
            xmax = box.Shape.BoundBox.XMax
            face = [
                i + 1 for i, f in enumerate(box.Shape.Faces) if abs(f.CenterOfMass.x - xmax) < 1e-6
            ][0]
            draft = body.newObject("PartDesign::Draft", "Draft")
            draft.Base = (box, ["Face%d" % face])
            draft.Angle = 5
            self.Doc.recompute()
            self.assertTrue(draft.isValid())
            volumes.append(draft.Shape.Volume)
        self.assertAlmostEqual(volumes[0], volumes[1], 3)

    def testDraftOfARoundedPadThatBecomesInvalidIsAnError(self):
        # GH-34293: OCC returned an invalid shape for a large draft angle and it was accepted
        body = self.Doc.addObject("PartDesign::Body", "Body")
        sketch = body.newObject("Sketcher::SketchObject", "Sketch")
        sketch.AttachmentSupport = [(body.Origin.OriginFeatures[4], "")]
        sketch.MapMode = "FlatFace"
        h, r = 25, 4
        V = FreeCAD.Vector
        sketch.addGeometry(
            [
                Part.LineSegment(V(-h + r, -h, 0), V(h - r, -h, 0)),
                Part.LineSegment(V(h, -h + r, 0), V(h, h - r, 0)),
                Part.LineSegment(V(h - r, h, 0), V(-h + r, h, 0)),
                Part.LineSegment(V(-h, h - r, 0), V(-h, -h + r, 0)),
            ]
        )
        for cx, cy, a in ((1, -1, -90), (1, 1, 0), (-1, 1, 90), (-1, -1, 180)):
            circle = Part.Circle(V(cx * (h - r), cy * (h - r), 0), V(0, 0, 1), r)
            sketch.addGeometry(Part.ArcOfCircle(circle, math.radians(a), math.radians(a + 90)))
        pad = body.newObject("PartDesign::Pad", "Pad")
        pad.Profile = sketch
        pad.Length = 250
        self.Doc.recompute()
        faces = pad.Shape.Faces
        caps = [
            i
            for i, f in enumerate(faces, 1)
            if f.Surface.TypeId == "Part::GeomPlane" and abs(abs(f.Surface.Axis.y) - 1) < 1e-6
        ]
        sides = ["Face%d" % i for i in range(1, len(faces) + 1) if i not in caps]
        draft = body.newObject("PartDesign::Draft", "Draft")
        draft.Base = (pad, sides)
        draft.NeutralPlane = (pad, ["Face%d" % caps[0]])
        draft.Angle = 15
        self.Doc.recompute()
        self.assertTrue(draft.Shape.isValid())
        draft.Angle = 45
        self.Doc.recompute()
        self.assertIn("Invalid", draft.State)

    def tearDown(self):
        # closing doc
        FreeCAD.closeDocument("PartDesignTestDraft")
        # print ("omit closing document for debugging")
