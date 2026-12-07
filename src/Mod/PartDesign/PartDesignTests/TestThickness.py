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
import TestSketcherApp


class TestThickness(unittest.TestCase):
    def setUp(self):
        self.Doc = FreeCAD.newDocument("PartDesignTestThickness")

    def _create_case_5829(self):
        """Create the rotated wedge/box/fillet model from issue case 5829."""
        body = self.Doc.addObject("PartDesign::Body", "Body")

        wedge = self.Doc.addObject("PartDesign::AdditiveWedge", "Wedge")
        wedge.Xmin = 0.0
        wedge.X2min = 10.0
        wedge.Xmax = 96.0
        wedge.X2max = 86.0
        wedge.Zmin = 0.0
        wedge.Z2min = 10.0
        wedge.Zmax = 126.0
        wedge.Z2max = 116.0
        wedge.Ymin = 0.0
        wedge.Ymax = 25.0
        body.addObject(wedge)

        box = self.Doc.addObject("PartDesign::AdditiveBox", "Box")
        box.Length = 96.0
        box.Width = 126.0
        box.Height = 10.0
        box.Placement = FreeCAD.Placement(
            FreeCAD.Vector(),
            FreeCAD.Rotation(0.0, 0.0, 90.0),
        )
        body.addObject(box)
        self.Doc.recompute()

        fillet = self.Doc.addObject("PartDesign::Fillet", "Fillet")
        fillet.Base = (
            box,
            [
                "Edge15",
                "Edge13",
                "Edge12",
                "Edge11",
                "Edge4",
                "Edge5",
                "Edge3",
                "Edge2",
                "Face4",
                "Edge19",
                "Edge9",
                "Edge7",
            ],
        )
        fillet.Radius = 8.0
        body.addObject(fillet)
        self.Doc.recompute()
        return body, fillet

    def _find_case_5829_opening_face_name(self, shape):
        candidates = [
            (index, face)
            for index, face in enumerate(shape.Faces, 1)
            if isinstance(face.Surface, Part.Plane) and abs(face.CenterOfMass.y + 10.0) < 1.0e-7
        ]
        self.assertTrue(candidates)
        index, _face = max(candidates, key=lambda item: item[1].Area)
        return "Face" + str(index)

    def testReversedThickness(self):
        self.Body = self.Doc.addObject("PartDesign::Body", "Body")
        self.Box = self.Doc.addObject("PartDesign::AdditiveBox", "Box")
        self.Body.addObject(self.Box)
        self.Box.Length = 10.00
        self.Box.Width = 10.00
        self.Box.Height = 10.00
        self.Doc.recompute()
        self.Thickness = self.Doc.addObject("PartDesign::Thickness", "Thickness")
        self.Thickness.Base = (self.Box, ["Face1"])
        self.Body.addObject(self.Thickness)
        self.Doc.recompute()
        self.Thickness.Value = 1.0
        self.Thickness.Reversed = 1
        self.Thickness.Mode = 0
        self.Thickness.Join = 0
        self.Thickness.Base = (self.Box, ["Face1"])
        self.Doc.recompute()
        self.assertEqual(len(self.Thickness.Shape.Faces), 11)
        # 6 faces of outer box + 4 faces of inner box + 16 edges outer, 8 inner,
        # + 8 vertexes outer, 8 inner + 1 solid = 51
        self.assertEqual(self.Thickness.Shape.ElementMapSize, 51)

    def testInvalidThicknessResultIsAnError(self):
        # GH-23765: thickness outwards on a tapered pad gave an invalid solid marked valid, later
        # features then failed with "Null shape"
        body = self.Doc.addObject("PartDesign::Body", "Body")
        sketch = body.newObject("Sketcher::SketchObject", "Sketch")
        sketch.AttachmentSupport = (self.Doc.XY_Plane, [""])
        sketch.MapMode = "FlatFace"
        TestSketcherApp.CreateRectangleSketch(sketch, (0, 0), (40, 20))
        pad = body.newObject("PartDesign::Pad", "Pad")
        pad.Profile = sketch
        pad.Length = 20
        pad.TaperAngle = -2
        self.Doc.recompute()
        bottom = [i + 1 for i, f in enumerate(pad.Shape.Faces) if abs(f.CenterOfMass.z) < 1e-6][0]
        thickness = body.newObject("PartDesign::Thickness", "Thickness")
        thickness.Base = (pad, ["Face%d" % bottom])
        thickness.Value = 2
        thickness.Reversed = False
        self.Doc.recompute()
        if thickness.isValid():
            self.assertTrue(thickness.Shape.isValid())
        else:
            self.assertIn("invalid", thickness.getStatusString().lower())

    def testThicknessAsLargeAsTheHeightIsAnError(self):
        # GH-25050: a thickness equal to the pad height used to give an invalid shape marked valid
        body = self.Doc.addObject("PartDesign::Body", "Body")
        sketch = body.newObject("Sketcher::SketchObject", "Sketch")
        sketch.AttachmentSupport = (self.Doc.XY_Plane, [""])
        sketch.MapMode = "FlatFace"
        sketch.addGeometry(Part.Circle(FreeCAD.Vector(0, 0, 0), FreeCAD.Vector(0, 0, 1), 20), False)
        pad = body.newObject("PartDesign::Pad", "Pad")
        pad.Profile = sketch
        pad.Length = 10
        self.Doc.recompute()
        top = [i + 1 for i, f in enumerate(pad.Shape.Faces) if abs(f.CenterOfMass.z - 10) < 1e-6][0]
        thickness = body.newObject("PartDesign::Thickness", "Thickness")
        thickness.Base = (pad, ["Face%d" % top])
        thickness.Reversed = True
        thickness.Value = 10
        self.Doc.recompute()
        self.assertFalse(thickness.isValid())

    def testSecondSolidIsThickenedOnItsOwn(self):
        # Only the second of two solids has an opening; the first used to be thickened
        # as the whole shape without any opening
        self.Body = self.Doc.addObject("PartDesign::Body", "Body")
        self.Body.AllowCompound = True
        first = self.Doc.addObject("PartDesign::AdditiveBox", "Box1")
        self.Body.addObject(first)
        second = self.Doc.addObject("PartDesign::AdditiveBox", "Box2")
        second.Placement.Base = FreeCAD.Vector(50, 0, 0)
        self.Body.addObject(second)
        self.Doc.recompute()
        solids = second.Shape.Solids
        self.assertEqual(len(solids), 2)
        index = [i for i, s in enumerate(solids) if s.BoundBox.XMin > 40][0]
        face = [
            i
            for i, f in enumerate(second.Shape.Faces)
            if f.BoundBox.XMin > 40 and abs(f.CenterOfMass.z - 10) < 1e-6
        ][0]
        thickness = self.Doc.addObject("PartDesign::Thickness", "Thickness")
        thickness.Base = (second, ["Face" + str(face + 1)])
        thickness.Value = 1.0
        thickness.Reversed = True
        self.Body.addObject(thickness)
        self.Doc.recompute()
        self.assertTrue(thickness.isValid())
        volumes = sorted(s.Volume for s in thickness.Shape.Solids)
        self.assertEqual(len(volumes), 2)
        self.assertAlmostEqual(volumes[1], 1000.0)  # the untouched box stays solid
        self.assertLess(volumes[0], 1000.0)

    def testCase5829ThicknessOnRotatedFillet(self):
        """Verify thickness succeeds on the rotated fillet from issue 5829."""
        body, fillet = self._create_case_5829()
        self.assertTrue(fillet.Shape.isValid())
        self.assertEqual(len(fillet.Shape.Solids), 1)
        self.assertNotEqual(fillet.Placement, FreeCAD.Placement())
        opening = self._find_case_5829_opening_face_name(fillet.Shape)

        thickness = self.Doc.addObject("PartDesign::Thickness", "Thickness")
        thickness.Base = (fillet, [opening])
        thickness.Value = 1.0
        thickness.Reversed = True
        body.addObject(thickness)
        self.Doc.recompute()

        self.assertTrue(thickness.isValid())
        self.assertTrue(thickness.Shape.isValid())
        self.assertEqual(len(thickness.Shape.Solids), 1)
        self.assertEqual(thickness.Placement, fillet.Placement)

    def testCase5829RectoVersoThicknessOnRotatedFillet(self):
        """Verify recto-verso thickness processes the issue 5829 geometry locally."""
        body, fillet = self._create_case_5829()
        self.assertTrue(fillet.Shape.isValid())
        self.assertEqual(len(fillet.Shape.Solids), 1)
        self.assertNotEqual(fillet.Placement, FreeCAD.Placement())
        opening = self._find_case_5829_opening_face_name(fillet.Shape)

        thickness = self.Doc.addObject("PartDesign::Thickness", "RectoVersoThickness")
        thickness.Base = (fillet, [opening])
        thickness.Value = 1.0
        thickness.Mode = "RectoVerso"
        body.addObject(thickness)
        self.Doc.recompute()

        self.assertTrue(thickness.isValid())
        self.assertTrue(thickness.Shape.isValid())
        self.assertEqual(len(thickness.Shape.Solids), 1)
        self.assertEqual(thickness.Placement, fillet.Placement)

    def testTransformedStandaloneThicknessUsesBasePlacement(self):
        """Keep standalone Thickness aligned with its transformed Base fallback."""
        base = self.Doc.addObject("PartDesign::Feature", "StandaloneBase")
        base.Shape = Part.makeBox(40, 30, 10)
        base.Placement = FreeCAD.Placement(
            FreeCAD.Vector(12, 23, 34),
            FreeCAD.Rotation(FreeCAD.Vector(0, 0, 1), 25),
        )
        self.Doc.recompute()

        thickness = self.Doc.addObject("PartDesign::Thickness", "StandaloneThickness")
        thickness.Base = (base, ["Face6"])
        thickness.Value = 1.0
        self.Doc.recompute()

        self.assertIsNone(thickness.BaseFeature)
        self.assertTrue(thickness.isValid())
        self.assertTrue(thickness.Shape.isValid())
        self.assertEqual(len(thickness.Shape.Solids), 1)
        self.assertEqual(thickness.Placement, base.Placement)

    def _create_box_with_sphere(self, sphereCenter):
        body = self.Doc.addObject("PartDesign::Body", "Body")
        box = self.Doc.addObject("PartDesign::AdditiveBox", "Box")
        box.Length = 20.0
        box.Width = 10.0
        box.Height = 5.0
        box.Placement = FreeCAD.Placement(FreeCAD.Vector(-10, -5, -5), FreeCAD.Rotation())
        body.addObject(box)
        sphere = self.Doc.addObject("PartDesign::SubtractiveSphere", "Sphere")
        sphere.Radius = 3.0
        sphere.Placement = FreeCAD.Placement(sphereCenter, FreeCAD.Rotation())
        body.addObject(sphere)
        self.Doc.recompute()
        return body, sphere

    def _add_thickness_on_bottom_face(self, body, base, bottomZ, join="Arc"):
        bottom = max(
            (
                index
                for index, face in enumerate(base.Shape.Faces, 1)
                if isinstance(face.Surface, Part.Plane)
                and abs(face.CenterOfMass.z - bottomZ) < 1.0e-7
            ),
            key=lambda index: base.Shape.Faces[index - 1].Area,
        )
        thickness = self.Doc.addObject("PartDesign::Thickness", "Thickness")
        thickness.Base = (base, ["Face" + str(bottom)])
        thickness.Value = 0.5
        thickness.Reversed = True
        thickness.Join = join
        body.addObject(thickness)
        self.Doc.recompute()
        return thickness

    def _assert_one_valid_solid(self, thickness):
        self.assertTrue(thickness.isValid(), thickness.getStatusString())
        self.assertTrue(thickness.Shape.isValid())
        self.assertEqual(len(thickness.Shape.Solids), 1)

    def testThicknessOnPatternedSphere(self):
        # GH-33974, port of upstream PR 34030
        body, sphere = self._create_box_with_sphere(FreeCAD.Vector(-6, 0, 0))
        pattern = self.Doc.addObject("PartDesign::LinearPattern", "LinearPattern")
        pattern.Originals = [sphere]
        pattern.Direction = (self.Doc.getObject("X_Axis"), [""])
        pattern.Length = 12.0
        pattern.Occurrences = 2
        body.addObject(pattern)
        self.Doc.recompute()
        self.assertTrue(pattern.isValid())
        self._assert_one_valid_solid(self._add_thickness_on_bottom_face(body, pattern, -5.0))

    def testThicknessOnPathPatternedSphere(self):
        # GH-33974: the reported steps, sphere radius 3, two copies 12 mm apart along a sketch
        body, sphere = self._create_box_with_sphere(FreeCAD.Vector(-6, 0, 0))
        sketch = body.newObject("Sketcher::SketchObject", "Sketch001")
        sketch.AttachmentSupport = [(self.Doc.getObject("XY_Plane"), "")]
        sketch.MapMode = "FlatFace"
        sketch.addGeometry(Part.LineSegment(FreeCAD.Vector(-6, 0, 0), FreeCAD.Vector(8, 0, 0)))
        self.Doc.recompute()
        pattern = body.newObject("PartDesign::PathPattern", "PathPattern")
        pattern.Originals = [sphere]
        pattern.Path = (sketch, ["Edge1"])
        pattern.SpacingMode = "Fixed count and spacing"
        pattern.Count = 2
        pattern.Spacing = 12.0
        self.Doc.recompute()
        self.assertTrue(pattern.isValid(), pattern.getStatusString())
        self.assertLess(pattern.Shape.Volume, sphere.Shape.Volume - 1)
        # with the Arc join OCC still fails on these two sphere caps (reported as an error)
        thickness = self._add_thickness_on_bottom_face(body, pattern, -5.0, "Intersection")
        self._assert_one_valid_solid(thickness)
        self.assertLess(thickness.Shape.Volume, pattern.Shape.Volume / 2)

    def testThicknessUnhollowedResultIsAnError(self):
        # GH-33974: with the Arc join OCC returned the full solid here, reported as valid
        body = self.Doc.addObject("PartDesign::Body", "Body")
        box = body.newObject("PartDesign::AdditiveBox", "Box")
        box.Length, box.Width, box.Height = 60.0, 20.0, 10.0
        sphere = body.newObject("PartDesign::SubtractiveSphere", "Sphere")
        sphere.Radius = 3.0
        sphere.Placement = FreeCAD.Placement(FreeCAD.Vector(10, 10, 10), FreeCAD.Rotation())
        sketch = body.newObject("Sketcher::SketchObject", "Sketch001")
        sketch.AttachmentSupport = [(self.Doc.getObject("XY_Plane"), "")]
        sketch.MapMode = "FlatFace"
        sketch.addGeometry(Part.LineSegment(FreeCAD.Vector(10, 10, 0), FreeCAD.Vector(50, 10, 0)))
        pattern = body.newObject("PartDesign::PathPattern", "PathPattern")
        pattern.Originals = [sphere]
        pattern.Path = (sketch, ["Edge1"])
        pattern.SpacingMode = "Fixed count and spacing"
        pattern.Count = 2
        pattern.Spacing = 20.0
        self.Doc.recompute()
        self.assertTrue(pattern.isValid(), pattern.getStatusString())
        thickness = self._add_thickness_on_bottom_face(body, pattern, 0.0, "Intersection")
        self._assert_one_valid_solid(thickness)
        hollow = thickness.Shape.Volume
        self.assertLess(hollow, pattern.Shape.Volume / 2)
        thickness.Join = "Arc"
        self.Doc.recompute()
        if thickness.isValid():
            self.assertLess(thickness.Shape.Volume, pattern.Shape.Volume / 2)
        else:
            self.assertIn("invalid shape", thickness.getStatusString())
            self.assertAlmostEqual(thickness.Shape.Volume, hollow, 6)

    def testThicknessOnSphereFollowedByPlacedFeature(self):
        # GH-33974, port of upstream PR 34030
        body, sphere = self._create_box_with_sphere(FreeCAD.Vector())
        box = self.Doc.addObject("PartDesign::AdditiveBox", "LowerBox")
        box.Length = 20.0
        box.Width = 10.0
        box.Height = 3.0
        box.Placement = FreeCAD.Placement(FreeCAD.Vector(-10, -5, -8), FreeCAD.Rotation())
        body.addObject(box)
        self.Doc.recompute()
        self.assertTrue(box.isValid())
        self._assert_one_valid_solid(self._add_thickness_on_bottom_face(body, box, -8.0))

    def testThicknessOfFilletedConeIsValidOrAnError(self):
        """Arc join on a filleted tapered pad must not hand a broken solid to the next feature
        (GH-27755); the Intersection join works"""
        for join in ("Arc", "Intersection"):
            with self.subTest(join=join):
                body = self.Doc.addObject("PartDesign::Body", "Body")
                sketch = body.newObject("Sketcher::SketchObject", "Sketch")
                sketch.addGeometry(
                    Part.Circle(FreeCAD.Vector(0, 0, 0), FreeCAD.Vector(0, 0, 1), 20)
                )
                pad = body.newObject("PartDesign::Pad", "Pad")
                pad.Profile = sketch
                pad.Length = 30
                pad.TaperAngle = 10
                self.Doc.recompute()
                rim = [
                    "Edge%d" % (i + 1)
                    for i, edge in enumerate(pad.Shape.Edges)
                    if abs(edge.BoundBox.ZMin - 30) < 1e-6
                ]
                fillet = body.newObject("PartDesign::Fillet", "Fillet")
                fillet.Base = (pad, rim)
                fillet.Radius = 3
                self.Doc.recompute()
                bottom = [
                    "Face%d" % (i + 1)
                    for i, face in enumerate(fillet.Shape.Faces)
                    if abs(face.BoundBox.ZMax) < 1e-6
                ]
                thickness = body.newObject("PartDesign::Thickness", "Thickness")
                thickness.Base = (fillet, bottom)
                thickness.Value = 2
                thickness.Join = join
                self.Doc.recompute()
                if thickness.isValid():
                    self.assertTrue(thickness.Shape.isValid())
                    self.assertEqual(len(thickness.Shape.Solids), 1)
                    self.assertLess(thickness.Shape.Volume, fillet.Shape.Volume + 1e-6)
                else:
                    self.assertIn("invalid shape", thickness.getStatusString())
                if join == "Intersection":
                    self.assertTrue(thickness.isValid(), thickness.getStatusString())

    def testInwardThicknessOverARoundSmallerThanTheWall(self):
        """GH-22031: a fillet smaller than the wall cannot be offset inwards by OCC; the inside
        of such a corner is sharp, so the wall is built from the solid without those rounds"""
        for radius in (0.1, 0.5, 1.0):
            for join in ("Arc", "Intersection"):
                with self.subTest(radius=radius, join=join):
                    body = self.Doc.addObject("PartDesign::Body", "Body")
                    prism = body.newObject("PartDesign::AdditivePrism", "Prism")
                    prism.Polygon = 3
                    prism.Circumradius = 10
                    prism.Height = 10
                    self.Doc.recompute()
                    uprights = [
                        (edge.Vertexes[0].X + edge.Vertexes[0].Y, index)
                        for index, edge in enumerate(prism.Shape.Edges, 1)
                        if abs(edge.Vertexes[0].Z - edge.Vertexes[1].Z) > 5
                    ]
                    corner = prism.Shape.Edges[min(uprights)[1] - 1]

                    def opposite(shape):
                        sides = [
                            (face.distToShape(corner)[0], index)
                            for index, face in enumerate(shape.Faces, 1)
                            if face.Surface.TypeId == "Part::GeomPlane"
                            and abs(face.normalAt(0, 0).z) < 1e-6
                        ]
                        return "Face%d" % max(sides)[1]

                    sharp = body.newObject("PartDesign::Thickness", "Sharp")
                    sharp.Base = (prism, [opposite(prism.Shape)])
                    sharp.Value = 1
                    sharp.Join = join
                    sharp.Reversed = True
                    self.Doc.recompute()
                    self.assertTrue(sharp.isValid(), sharp.getStatusString())
                    wall = sharp.Shape.Volume
                    body.removeObject(sharp)
                    self.Doc.removeObject(sharp.Name)
                    fillet = body.newObject("PartDesign::Fillet", "Fillet")
                    fillet.Base = (prism, ["Edge%d" % min(uprights)[1]])
                    fillet.Radius = radius
                    self.Doc.recompute()
                    rounded = prism.Shape.Volume - fillet.Shape.Volume
                    thickness = body.newObject("PartDesign::Thickness", "Thickness")
                    thickness.Base = (fillet, [opposite(fillet.Shape)])
                    thickness.Value = 1
                    thickness.Join = join
                    thickness.Reversed = True
                    self.Doc.recompute()
                    self.assertTrue(thickness.isValid(), thickness.getStatusString())
                    self.assertTrue(thickness.Shape.isValid())
                    self.assertEqual(len(thickness.Shape.Solids), 1)
                    self.assertAlmostEqual(thickness.Shape.Volume, wall - rounded, 4)

    def tearDown(self):
        FreeCAD.closeDocument("PartDesignTestThickness")

    def makeThickness(
        self,
        shape,
        closingFaces,
        value=2.0,
        reversed=False,
        join="Intersection",
    ):
        suffix = str(len(self.Doc.Objects))
        body = self.Doc.addObject("PartDesign::Body", "Body" + suffix)
        base = self.Doc.addObject("PartDesign::Feature", "Base" + suffix)
        body.addObject(base)
        base.Shape = shape
        self.Doc.recompute()

        thickness = self.Doc.addObject("PartDesign::Thickness", "Thickness" + suffix)
        body.addObject(thickness)
        thickness.Base = (base, closingFaces)
        thickness.Value = value
        thickness.Reversed = reversed
        thickness.Mode = "RectoVerso"
        thickness.Join = join
        self.Doc.recompute()
        return thickness.Shape.copy()

    def assertValidSolid(self, shape):
        self.assertFalse(shape.isNull())
        self.assertTrue(shape.isValid())
        self.assertEqual(len(shape.Solids), 1)
        self.assertGreater(shape.ElementMapSize, 0)

    def assertShapesEquivalent(self, first, second, tolerance=1e-7):
        self.assertAlmostEqual(first.Volume, second.Volume, delta=tolerance)
        self.assertLess(first.cut(second).Volume, tolerance)
        self.assertLess(second.cut(first).Volume, tolerance)

    def testPlanarOpenShellIsCenteredOnRetainedFaces(self):
        # A 40 x 30 x 10 box opened at the top.  Value=2 means one
        # millimetre on each side of the retained shell, two total.
        result = self.makeThickness(Part.makeBox(40, 30, 10), ["Face6"])
        self.assertValidSolid(result)
        self.assertAlmostEqual(result.Volume, 5208.0, delta=1e-7)
        bounds = result.BoundBox
        self.assertAlmostEqual(bounds.XMin, -1.0, delta=1e-7)
        self.assertAlmostEqual(bounds.XMax, 41.0, delta=1e-7)
        self.assertAlmostEqual(bounds.YMin, -1.0, delta=1e-7)
        self.assertAlmostEqual(bounds.YMax, 31.0, delta=1e-7)
        self.assertAlmostEqual(bounds.ZMin, -1.0, delta=1e-7)
        self.assertAlmostEqual(bounds.ZMax, 10.0, delta=1e-7)

    def testReversedDoesNotChangeRectoVersoResult(self):
        box = Part.makeBox(40, 30, 10)
        forward = self.makeThickness(box, ["Face6"], reversed=False)
        reversedResult = self.makeThickness(box, ["Face6"], reversed=True)
        self.assertValidSolid(forward)
        self.assertValidSolid(reversedResult)
        self.assertShapesEquivalent(forward, reversedResult)

    def testSourceSolidOrientationDoesNotChangeResult(self):
        box = Part.makeBox(40, 30, 10)
        normal = self.makeThickness(box, ["Face6"])
        reversedBox = box.copy()
        reversedBox.reverse()
        reversedSource = self.makeThickness(reversedBox, ["Face6"])
        self.assertValidSolid(normal)
        self.assertValidSolid(reversedSource)
        self.assertShapesEquivalent(normal, reversedSource)

    def testCurvedOpenShellIsCenteredRadiallyAndAxially(self):
        cylinder = Part.makeCylinder(20, 10)
        topFace = max(
            range(len(cylinder.Faces)),
            key=lambda index: cylinder.Faces[index].CenterOfMass.z,
        )
        result = self.makeThickness(cylinder, ["Face" + str(topFace + 1)])
        self.assertValidSolid(result)
        self.assertAlmostEqual(result.Volume, 1602.0 * 3.141592653589793, delta=1e-6)
        bounds = result.BoundBox
        self.assertAlmostEqual(bounds.XMin, -21.0, delta=1e-7)
        self.assertAlmostEqual(bounds.XMax, 21.0, delta=1e-7)
        self.assertAlmostEqual(bounds.ZMin, -1.0, delta=1e-7)
        self.assertAlmostEqual(bounds.ZMax, 10.0, delta=1e-7)

    def testArcJoinProducesValidCenteredCurvedWall(self):
        cylinder = Part.makeCylinder(20, 10)
        topFace = max(
            range(len(cylinder.Faces)),
            key=lambda index: cylinder.Faces[index].CenterOfMass.z,
        )
        result = self.makeThickness(
            cylinder,
            ["Face" + str(topFace + 1)],
            join="Arc",
        )
        reversedResult = self.makeThickness(
            cylinder,
            ["Face" + str(topFace + 1)],
            reversed=True,
            join="Arc",
        )
        self.assertValidSolid(result)
        self.assertValidSolid(reversedResult)
        self.assertShapesEquivalent(result, reversedResult)

    def testTwoOpeningsCreateCenteredThroughWall(self):
        # Removing the two opposite caps leaves only the four side faces.
        result = self.makeThickness(Part.makeBox(40, 30, 10), ["Face5", "Face6"])
        self.assertValidSolid(result)
        self.assertAlmostEqual(result.Volume, 2800.0, delta=1e-7)
        bounds = result.BoundBox
        self.assertAlmostEqual(bounds.XMin, -1.0, delta=1e-7)
        self.assertAlmostEqual(bounds.XMax, 41.0, delta=1e-7)
        self.assertAlmostEqual(bounds.YMin, -1.0, delta=1e-7)
        self.assertAlmostEqual(bounds.YMax, 31.0, delta=1e-7)
        self.assertAlmostEqual(bounds.ZMin, 0.0, delta=1e-7)
        self.assertAlmostEqual(bounds.ZMax, 10.0, delta=1e-7)

    def testMixedPlanarAndCylindricalFacesRemainCentered(self):
        box = Part.makeBox(36, 28, 14)
        verticalEdges = [
            edge
            for edge in box.Edges
            if abs(edge.Vertexes[-1].Point.z - edge.Vertexes[0].Point.z) > 13.9
        ]
        filletedBox = box.makeFillet(3.0, verticalEdges)
        surfaceTypes = {face.Surface.TypeId for face in filletedBox.Faces}
        self.assertIn("Part::GeomPlane", surfaceTypes)
        self.assertIn("Part::GeomCylinder", surfaceTypes)

        topFace = max(
            range(len(filletedBox.Faces)),
            key=lambda index: (
                filletedBox.Faces[index].CenterOfMass.z,
                filletedBox.Faces[index].Area,
            ),
        )
        result = self.makeThickness(
            filletedBox,
            ["Face" + str(topFace + 1)],
            value=1.25,
        )
        self.assertValidSolid(result)
        bounds = result.BoundBox
        self.assertAlmostEqual(bounds.XMin, -0.625, delta=1e-7)
        self.assertAlmostEqual(bounds.XMax, 36.625, delta=1e-7)
        self.assertAlmostEqual(bounds.YMin, -0.625, delta=1e-7)
        self.assertAlmostEqual(bounds.YMax, 28.625, delta=1e-7)
        self.assertAlmostEqual(bounds.ZMin, -0.625, delta=1e-7)
        self.assertAlmostEqual(bounds.ZMax, 14.0, delta=1e-7)
