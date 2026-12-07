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
import Sketcher
import TestSketcherApp

App = FreeCAD


class TestPipe(unittest.TestCase):
    def setUp(self):
        self.Doc = FreeCAD.newDocument("PartDesignTestPipe")

    def testSimpleAdditivePipeCase(self):
        self.Body = self.Doc.addObject("PartDesign::Body", "Body")
        self.ProfileSketch = self.Doc.addObject("Sketcher::SketchObject", "ProfileSketch")
        self.Body.addObject(self.ProfileSketch)
        TestSketcherApp.CreateCircleSketch(self.ProfileSketch, (0, 0), 1)
        self.Doc.recompute()
        self.SpineSketch = self.Doc.addObject("Sketcher::SketchObject", "SpineSketch")
        self.Body.addObject(self.SpineSketch)
        self.SpineSketch.MapMode = "FlatFace"
        self.SpineSketch.AttachmentSupport = (self.Doc.XZ_Plane, [""])
        self.Doc.recompute()
        self.SpineSketch.addGeometry(
            Part.LineSegment(App.Vector(0.0, 0.0, 0), App.Vector(0, 1, 0)), False
        )
        self.SpineSketch.addConstraint(Sketcher.Constraint("Coincident", 0, 1, -1, 1))
        self.SpineSketch.addConstraint(Sketcher.Constraint("PointOnObject", 0, 2, -2))
        self.SpineSketch.addConstraint(Sketcher.Constraint("DistanceY", 0, 1, 0, 2, 1))
        self.Doc.recompute()
        self.AdditivePipe = self.Doc.addObject("PartDesign::AdditivePipe", "AdditivePipe")
        self.Body.addObject(self.AdditivePipe)
        self.AdditivePipe.Profile = self.ProfileSketch
        self.AdditivePipe.Spine = self.SpineSketch
        self.Doc.recompute()
        self.assertAlmostEqual(self.AdditivePipe.Shape.Volume, 3.14159265)

    def testSimpleSubtractivePipeCase(self):
        self.Body = self.Doc.addObject("PartDesign::Body", "Body")
        self.ProfileSketch = self.Doc.addObject("Sketcher::SketchObject", "ProfileSketch")
        self.Body.addObject(self.ProfileSketch)
        TestSketcherApp.CreateCircleSketch(self.ProfileSketch, (0, 0), 1)
        self.Doc.recompute()
        self.SpineSketch = self.Doc.addObject("Sketcher::SketchObject", "SpineSketch")
        self.Body.addObject(self.SpineSketch)
        self.SpineSketch.MapMode = "FlatFace"
        self.SpineSketch.AttachmentSupport = (self.Doc.XZ_Plane, [""])
        self.Doc.recompute()
        self.SpineSketch.addGeometry(
            Part.LineSegment(App.Vector(0.0, 0.0, 0), App.Vector(0, 1, 0)), False
        )
        self.SpineSketch.addConstraint(Sketcher.Constraint("Coincident", 0, 1, -1, 1))
        self.SpineSketch.addConstraint(Sketcher.Constraint("PointOnObject", 0, 2, -2))
        self.SpineSketch.addConstraint(Sketcher.Constraint("DistanceY", 0, 1, 0, 2, 1))
        self.Doc.recompute()
        self.PadSketch = self.Doc.addObject("Sketcher::SketchObject", "PadSketch")
        self.Body.addObject(self.PadSketch)
        TestSketcherApp.CreateRectangleSketch(self.PadSketch, (-5, -5), (10, 10))
        self.Doc.recompute()
        self.Pad = self.Doc.addObject("PartDesign::Pad", "Pad")
        self.Body.addObject(self.Pad)
        self.Pad.Profile = self.PadSketch
        self.Pad.Length = 1.0
        self.Doc.recompute()
        self.SubtractivePipe = self.Doc.addObject("PartDesign::SubtractivePipe", "SubtractivePipe")
        self.Body.addObject(self.SubtractivePipe)
        self.SubtractivePipe.Profile = self.ProfileSketch
        self.SubtractivePipe.Spine = self.SpineSketch
        self.Doc.recompute()
        self.assertAlmostEqual(self.SubtractivePipe.Shape.Volume, 100 - 3.14159265)

    def createSquarePipe(self):
        self.Body = self.Doc.addObject("PartDesign::Body", "Body")
        self.ProfileSketch = self.Doc.addObject("Sketcher::SketchObject", "ProfileSketch")
        self.Body.addObject(self.ProfileSketch)
        TestSketcherApp.CreateRectangleSketch(self.ProfileSketch, (-1, -1), (2, 2))
        self.SectionSketch = self.Doc.addObject("Sketcher::SketchObject", "SectionSketch")
        self.Body.addObject(self.SectionSketch)
        TestSketcherApp.CreateRectangleSketch(self.SectionSketch, (-0.5, -0.5), (1, 1))
        self.SectionSketch.Placement = App.Placement(App.Vector(0, 0, 1), App.Rotation())
        self.SpineSketch = self.Doc.addObject("Sketcher::SketchObject", "SpineSketch")
        self.Body.addObject(self.SpineSketch)
        self.SpineSketch.MapMode = "FlatFace"
        self.SpineSketch.AttachmentSupport = (self.Doc.XZ_Plane, [""])
        self.Doc.recompute()
        self.SpineSketch.addGeometry(
            Part.LineSegment(App.Vector(0.0, 0.0, 0), App.Vector(0, 1, 0)), False
        )
        self.Doc.recompute()
        self.AdditivePipe = self.Doc.addObject("PartDesign::AdditivePipe", "AdditivePipe")
        self.Body.addObject(self.AdditivePipe)
        self.AdditivePipe.Spine = self.SpineSketch

    def testPipeSketchEdgeProfile(self):
        self.createSquarePipe()
        self.AdditivePipe.Profile = (self.ProfileSketch, ["Edge1"])
        self.Doc.recompute()
        self.assertTrue(self.AdditivePipe.isValid())
        self.assertAlmostEqual(self.AdditivePipe.Shape.Volume, 4.0)

    def testMultisectionPipeSketchEdgeSection(self):
        self.createSquarePipe()
        self.AdditivePipe.Profile = self.ProfileSketch
        self.AdditivePipe.Transformation = "Multisection"
        self.AdditivePipe.Sections = [(self.SectionSketch, [""])]
        self.Doc.recompute()
        wholeVolume = self.AdditivePipe.Shape.Volume
        self.AdditivePipe.Sections = [(self.SectionSketch, ["Edge2"])]
        self.Doc.recompute()
        self.assertTrue(self.AdditivePipe.isValid())
        self.assertAlmostEqual(self.AdditivePipe.Shape.Volume, wholeVolume)

    def testMultisectionPipeSketchVertexSection(self):
        self.createSquarePipe()
        self.AdditivePipe.Profile = self.ProfileSketch
        self.AdditivePipe.Transformation = "Multisection"
        self.AdditivePipe.Sections = [(self.SectionSketch, ["Vertex1"])]
        self.Doc.recompute()
        self.assertTrue(self.AdditivePipe.isValid())
        self.assertAlmostEqual(self.AdditivePipe.Shape.Volume, 4.0 / 3.0)

    def testRightCornerPipeWithInvalidShapeIsAnError(self):
        """A right corner sweep along a line and a non tangent arc is not accepted as valid (GH-21119)."""
        body = self.Doc.addObject("PartDesign::Body", "Body")
        spine = body.newObject("Sketcher::SketchObject", "Spine")
        spine.AttachmentSupport = (self.Doc.XY_Plane, [""])
        spine.MapMode = "FlatFace"
        spine.addGeometry(Part.LineSegment(App.Vector(0, 0, 0), App.Vector(30, 0, 0)))
        circle = Part.Circle(App.Vector(20, 10, 0), App.Vector(0, 0, 1), 10 * 2**0.5)
        spine.addGeometry(Part.ArcOfCircle(circle, -0.25 * math.pi, 0.25 * math.pi))
        profile = body.newObject("Sketcher::SketchObject", "Profile")
        profile.AttachmentSupport = (self.Doc.YZ_Plane, [""])
        profile.MapMode = "FlatFace"
        profile.addGeometry(Part.Circle(App.Vector(0, 0, 0), App.Vector(0, 0, 1), 3))
        self.Doc.recompute()
        pipe = body.newObject("PartDesign::AdditivePipe", "Pipe")
        pipe.Profile = profile
        pipe.Spine = (spine, ["Edge1", "Edge2"])
        pipe.Transition = "Right corner"
        self.Doc.recompute()
        self.assertTrue(pipe.Shape.isNull() or pipe.Shape.isValid())
        self.assertIn("Invalid", pipe.State)

    def testClosedPathKeepsTheHoleOfTheProfile(self):
        """A closed sweep path keeps the island (hole) of the profile like an open one (GH-24996)."""
        volumes = []
        for closed in (False, True):
            body = self.Doc.addObject("PartDesign::Body", "Body%d" % closed)
            spine = body.newObject("Sketcher::SketchObject", "Spine%d" % closed)
            spine.AttachmentSupport = (self.Doc.XZ_Plane, [""])
            spine.MapMode = "FlatFace"
            corners = [App.Vector(x, y, 0) for x, y in ((0, 0), (0, 30), (30, 30), (30, 0))]
            count = 4 if closed else 3
            for i in range(count):
                spine.addGeometry(Part.LineSegment(corners[i], corners[(i + 1) % 4]))
            profile = body.newObject("Sketcher::SketchObject", "Profile%d" % closed)
            profile.AttachmentSupport = (self.Doc.XY_Plane, [""])
            profile.MapMode = "FlatFace"
            profile.addGeometry(Part.Circle(App.Vector(0, 0, 0), App.Vector(0, 0, 1), 5))
            profile.addGeometry(Part.Circle(App.Vector(0, 0, 0), App.Vector(0, 0, 1), 3))
            self.Doc.recompute()
            pipe = body.newObject("PartDesign::AdditivePipe", "Pipe%d" % closed)
            pipe.Profile = profile
            pipe.Spine = (spine, ["Edge%d" % (i + 1) for i in range(count)])
            pipe.Transition = "Right corner"
            self.Doc.recompute()
            self.assertTrue(pipe.isValid())
            volumes.append(pipe.Shape.Volume / (count * 30))
        # the cross section is the annulus (16 pi) for both
        self.assertAlmostEqual(volumes[0], 16 * math.pi, 3)
        self.assertAlmostEqual(volumes[1], 16 * math.pi, 3)

    def testIsolatedSketchPointsInSpineAreIgnored(self):
        """Defining points next to a closed spine wire do not break the pipe (GH-26853)."""
        body = self.Doc.addObject("PartDesign::Body", "Body")
        spine = body.newObject("Sketcher::SketchObject", "Spine")
        spine.AttachmentSupport = (self.Doc.XZ_Plane, [""])
        spine.MapMode = "FlatFace"
        corners = [App.Vector(x, y, 0) for x, y in ((0, 0), (0, 30), (30, 30), (30, 0))]
        for i in range(4):
            spine.addGeometry(Part.LineSegment(corners[i], corners[(i + 1) % 4]))
        spine.addGeometry(Part.Point(App.Vector(10, 30, 0)))
        spine.addGeometry(Part.Point(App.Vector(20, 30, 0)))
        profile = body.newObject("Sketcher::SketchObject", "Profile")
        profile.AttachmentSupport = (self.Doc.XY_Plane, [""])
        profile.MapMode = "FlatFace"
        profile.addGeometry(Part.Circle(App.Vector(0, 0, 0), App.Vector(0, 0, 1), 5))
        self.Doc.recompute()
        pipe = body.newObject("PartDesign::AdditivePipe", "Pipe")
        pipe.Profile = profile
        pipe.Spine = (spine, [])
        pipe.Transition = "Right corner"
        self.Doc.recompute()
        self.assertTrue(pipe.isValid())
        self.assertAlmostEqual(pipe.Shape.Volume / (120 * 25 * math.pi), 1.0, 2)

    def testFirstFeaturePipeAgainstTheProfileNormalCanBeFilleted(self):
        """A pipe swept against the profile normal is a forward solid for fillets (GH-21369)"""
        body = self.Doc.addObject("PartDesign::Body", "Body")
        profile = body.newObject("Sketcher::SketchObject", "Profile")
        profile.AttachmentSupport = (self.Doc.XY_Plane, [""])
        profile.MapMode = "FlatFace"
        profile.addGeometry(Part.Circle(FreeCAD.Vector(0, 0, 0), FreeCAD.Vector(0, 0, 1), 3))
        spine = body.newObject("Sketcher::SketchObject", "Spine")
        spine.AttachmentSupport = (self.Doc.XZ_Plane, [""])
        spine.MapMode = "FlatFace"
        spine.addGeometry(Part.LineSegment(FreeCAD.Vector(0, 0, 0), FreeCAD.Vector(0, -30, 0)))
        pipe = body.newObject("PartDesign::AdditivePipe", "Pipe")
        pipe.Profile = profile
        pipe.Spine = spine
        self.Doc.recompute()
        solid = pipe.AddSubShape.Solids[0]
        # the shell had to be turned: the flip sits on the shell, not on the solid
        self.assertEqual(solid.Shells[0].Orientation, "Reversed")
        self.assertEqual(solid.Orientation, "Forward")
        self.assertEqual(pipe.Shape.Solids[0].Orientation, "Forward")
        volume = 30 * 9 * math.pi
        self.assertAlmostEqual(pipe.Shape.Volume, volume, 3)
        rims = [
            f"Edge{i + 1}"
            for i, edge in enumerate(pipe.Shape.Edges)
            if abs(edge.Length - 6 * math.pi) < 1e-6
        ]
        fillet = body.newObject("PartDesign::Fillet", "Fillet")
        fillet.Base = (pipe, rims[:1])
        fillet.Radius = 0.5
        self.Doc.recompute()
        self.assertTrue(fillet.isValid(), fillet.getStatusString())
        self.assertTrue(fillet.Shape.isValid())
        self.assertLess(fillet.Shape.Volume, volume)
        self.assertGreater(fillet.Shape.Volume, 0.99 * volume)

    def testSubtractivePipeAlongSineWaveIsValidOrAnError(self):
        # GH-34300: the cut along a closed sine wave left an invalid shape reported as valid
        body = self.Doc.addObject("PartDesign::Body", "Body")
        cylinder = body.newObject("PartDesign::AdditiveCylinder", "Cylinder")
        cylinder.Radius = 20
        cylinder.Height = 40
        self.Doc.recompute()
        count = 200
        points = [
            App.Vector(
                20 * math.cos(2 * math.pi * i / count),
                20 * math.sin(2 * math.pi * i / count),
                20 + 5 * math.sin(8 * math.pi * i / count),
            )
            for i in range(count)
        ]
        curve = Part.BSplineCurve()
        curve.interpolate(points, PeriodicFlag=True)
        path = self.Doc.addObject("Part::Feature", "Path")
        path.Shape = curve.toShape()
        binder = body.newObject("PartDesign::SubShapeBinder", "PathBinder")
        binder.Support = [(path, "")]
        sketch = body.newObject("Sketcher::SketchObject", "ProfileSketch")
        sketch.AttachmentSupport = [(self.Doc.getObject("XZ_Plane"), "")]
        sketch.MapMode = "FlatFace"
        sketch.addGeometry(Part.Circle(App.Vector(20, 20, 0), App.Vector(0, 0, 1), 3))
        self.Doc.recompute()
        pipe = body.newObject("PartDesign::SubtractivePipe", "SineCut")
        pipe.Profile = sketch
        pipe.Spine = (binder, ["Edge1"])
        for mode in ("Standard", "Fixed", "Frenet"):
            pipe.Mode = mode
            self.Doc.recompute()
            if pipe.isValid():
                self.assertTrue(pipe.Shape.isValid(), mode)
                self.assertLess(pipe.Shape.Volume, cylinder.Shape.Volume - 100, mode)
            else:
                self.assertIn("invalid shape", pipe.getStatusString(), mode)

    def testPathThatReturnsToTheProfilePlaneIsAnError(self):
        """A 'Transformed' pipe up and back down sweeps no volume: an error (GH-21699)"""
        body = self.Doc.addObject("PartDesign::Body", "Body")
        profile = body.newObject("Sketcher::SketchObject", "Profile")
        profile.AttachmentSupport = (self.Doc.XY_Plane, [""])
        profile.MapMode = "FlatFace"
        profile.addGeometry(Part.Circle(FreeCAD.Vector(-20, 0, 0), FreeCAD.Vector(0, 0, 1), 2))
        spine = body.newObject("Sketcher::SketchObject", "Spine")
        spine.AttachmentSupport = (self.Doc.XZ_Plane, [""])
        spine.MapMode = "FlatFace"
        points = [FreeCAD.Vector(x, y, 0) for x, y in ((-20, 0), (0, 40), (20, 0))]
        spine.addGeometry(Part.LineSegment(points[0], points[1]))
        spine.addGeometry(Part.LineSegment(points[1], points[2]))
        pipe = body.newObject("PartDesign::AdditivePipe", "Pipe")
        pipe.Profile = profile
        pipe.Spine = spine
        pipe.Transition = "Transformed"
        self.Doc.recompute()
        self.assertFalse(pipe.isValid())
        self.assertIn("no volume", pipe.getStatusString())
        # ending the path above the profile plane leaves a real solid
        spine.delGeometry(1)
        spine.addGeometry(Part.LineSegment(points[1], FreeCAD.Vector(20, 20, 0)))
        self.Doc.recompute()
        self.assertTrue(pipe.isValid(), pipe.getStatusString())
        self.assertAlmostEqual(pipe.Shape.Volume, math.pi * 4 * 20, 3)

    def tearDown(self):
        # closing doc
        FreeCAD.closeDocument("PartDesignTestPipe")
        # print ("omit closing document for debugging")
