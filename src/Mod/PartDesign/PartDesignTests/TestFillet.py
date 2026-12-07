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

from __future__ import division
from math import pi
import unittest

import FreeCAD
import Part
import TestSketcherApp


class TestFillet(unittest.TestCase):
    def setUp(self):
        self.Doc = FreeCAD.newDocument("PartDesignTestFillet")

    def _create_box_with_fillet(self):
        body = self.Doc.addObject("PartDesign::Body", "Body")
        box = self.Doc.addObject("PartDesign::AdditiveBox", "Box")
        box.Length = 10.00
        box.Width = 10.00
        box.Height = 10.00
        body.addObject(box)
        self.Doc.recompute()

        fillet = self.Doc.addObject("PartDesign::Fillet", "Fillet")
        fillet.Base = (box, ["Edge1"])
        fillet.Radius = 1.0
        body.addObject(fillet)
        self.Doc.recompute()
        self.assertTrue(fillet.isValid())
        return body, box, fillet

    def _find_edge_with_match_count(self, source_shape, target_shape, match_count):
        for index in range(1, source_shape.countElement("Edge") + 1):
            source_name = "Edge" + str(index)
            source_edge = source_shape.getElement(source_name, True)
            matches = target_shape.findSubShapesWithSharedVertex(
                source_edge,
                needName=True,
                checkGeometry=True,
            )
            if len(matches) == match_count:
                return source_name, matches[0][0] if matches else None
        self.skipTest("Test model did not contain a suitable edge")

    def testFilletCubeToSphere(self):
        self.Body = self.Doc.addObject("PartDesign::Body", "Body")
        self.Box = self.Doc.addObject("PartDesign::AdditiveBox", "Box")
        self.Body.addObject(self.Box)
        self.Box.Length = 10.00
        self.Box.Width = 10.00
        self.Box.Height = 10.00
        self.Doc.recompute()
        self.Fillet = self.Doc.addObject("PartDesign::Fillet", "Fillet")
        self.Fillet.Base = (self.Box, ["Face" + str(i + 1) for i in range(6)])
        self.Fillet.Radius = 4.999999
        self.Body.addObject(self.Fillet)
        self.Doc.recompute()
        self.assertAlmostEqual(self.Fillet.Shape.Volume, 4 / 3 * pi * 5**3, places=3)
        # test UseAllEdges property
        self.Fillet.UseAllEdges = True
        self.Fillet.Base = (self.Box, [""])  # no subobjects, should still work
        self.Doc.recompute()
        self.assertAlmostEqual(self.Fillet.Shape.Volume, 4 / 3 * pi * 5**3, places=3)
        self.Fillet.Base = (self.Box, ["Face50"])  # non-existent face, topo naming resilience
        self.Doc.recompute()
        self.assertAlmostEqual(self.Fillet.Shape.Volume, 4 / 3 * pi * 5**3, places=3)
        self.Fillet.UseAllEdges = False
        self.Fillet.Base = (self.Box, ["Face1"])
        self.Doc.recompute()
        self.assertNotAlmostEqual(self.Fillet.Shape.Volume, 4 / 3 * pi * 5**3, places=3)

    def testDeletingPreviousFeatureRelinksUniqueMatchingBaseEdge(self):
        body, box, fillet = self._create_box_with_fillet()
        old_edge, new_edge = self._find_edge_with_match_count(fillet.Shape, box.Shape, 1)

        followup = self.Doc.addObject("PartDesign::Fillet", "FollowupFillet")
        followup.Base = (fillet, [old_edge])
        followup.Radius = 0.25
        body.addObject(followup)
        self.Doc.recompute()
        self.assertTrue(followup.isValid())

        body.removeObject(fillet)

        self.assertEqual(followup.Base[0].Name, box.Name)
        self.assertEqual(list(followup.Base[1]), [new_edge])

    def testDeletingPreviousFeatureLeavesUnmatchedBaseEdgeUnresolved(self):
        body, box, fillet = self._create_box_with_fillet()
        old_edge, _new_edge = self._find_edge_with_match_count(fillet.Shape, box.Shape, 0)

        followup = self.Doc.addObject("PartDesign::Fillet", "FollowupFillet")
        followup.Base = (fillet, [old_edge])
        followup.Radius = 0.25
        body.addObject(followup)
        self.Doc.recompute()

        body.removeObject(fillet)

        self.assertEqual(followup.BaseFeature.Name, box.Name)
        self.assertEqual(followup.Base[0].Name, box.Name)
        self.assertEqual(len(followup.Base[1]), 1)
        self.assertTrue(all(ref.startswith("?") for ref in followup.Base[1]))
        self.Doc.recompute()
        self.assertFalse(followup.isValid())

    def testMovePadAfterFilletLeavesMissingEdgeWithoutDependencyCycle(self):
        body = self.Doc.addObject("PartDesign::Body", "Body")
        box = body.newObject("PartDesign::AdditiveBox", "Box")
        box.Length = 10
        box.Width = 10
        box.Height = 10
        self.Doc.recompute()

        top_face = max(
            range(1, len(box.Shape.Faces) + 1),
            key=lambda index: box.Shape.Faces[index - 1].CenterOfMass.z,
        )
        sketch = body.newObject("Sketcher::SketchObject", "Sketch")
        sketch.AttachmentSupport = (box, [f"Face{top_face}"])
        sketch.MapMode = "FlatFace"
        TestSketcherApp.CreateRectangleSketch(sketch, (2, 2), (2, 2))
        pad = body.newObject("PartDesign::Pad", "Pad")
        pad.Profile = sketch
        pad.Length = 4
        self.Doc.recompute()
        side_edge = next(
            index
            for index, edge in enumerate(pad.Shape.Edges, 1)
            if edge.BoundBox.ZMin >= 10 - 1e-7
            and edge.BoundBox.ZLength > 1
            and edge.BoundBox.XLength < 1e-7
            and edge.BoundBox.YLength < 1e-7
        )
        fillet = body.newObject("PartDesign::Fillet", "Fillet")
        fillet.Base = (pad, [f"Edge{side_edge}"])
        fillet.Radius = 0.25
        self.Doc.recompute()
        self.assertTrue(fillet.isValid())

        body.removeObject(pad)
        body.insertObject(pad, fillet, True)

        self.assertEqual(fillet.BaseFeature.Name, box.Name)
        self.assertEqual(fillet.Base[0].Name, box.Name)
        self.assertEqual(pad.BaseFeature.Name, fillet.Name)
        self.assertNotIn(pad, fillet.OutList)
        self.assertEqual(len(fillet.Base[1]), 1)
        self.assertTrue(all(ref.startswith("?") for ref in fillet.Base[1]))
        self.Doc.recompute(None, False, True)
        self.assertFalse(fillet.isValid())

    def testInsertPadBeforeFilletPreservesBaseThroughEditAndUndo(self):
        body, box, fillet = self._create_box_with_fillet()
        original_volume = fillet.Shape.Volume

        self.Doc.openTransaction("Insert pad before fillet")
        body.Tip = box
        sketch = body.newObject("Sketcher::SketchObject", "InsertedSketch")
        sketch.Placement.Base = FreeCAD.Vector(0, 0, 2)
        TestSketcherApp.CreateRectangleSketch(sketch, (10, 3), (2, 4))
        pad = body.newObject("PartDesign::Pad", "InsertedPad")
        pad.Profile = sketch
        pad.Length = 4

        self.assertTrue(pad.Shape.isNull())
        self.assertEqual(fillet.BaseFeature.Name, pad.Name)
        self.assertEqual(fillet.Base[0].Name, pad.Name)
        self.Doc.recompute()
        self.assertTrue(pad.isValid())
        self.assertTrue(fillet.isValid())

        fillet.Base = (fillet.Base[0], list(fillet.Base[1]))
        body.Tip = fillet
        self.Doc.recompute()
        self.assertEqual(fillet.BaseFeature.Name, pad.Name)
        self.assertTrue(fillet.isValid())
        self.assertAlmostEqual(body.Shape.BoundBox.XMax, 12)
        self.assertGreater(body.Shape.Volume, original_volume)
        self.Doc.commitTransaction()

        self.Doc.undo()
        self.Doc.recompute()
        self.assertEqual(fillet.BaseFeature.Name, box.Name)
        self.assertEqual(fillet.Base[0].Name, box.Name)
        self.assertAlmostEqual(body.Shape.Volume, original_volume)

        self.Doc.redo()
        self.Doc.recompute()
        restored_pad = self.Doc.getObject("InsertedPad")
        self.assertIsNotNone(restored_pad)
        self.assertEqual(fillet.BaseFeature.Name, restored_pad.Name)
        self.assertEqual(fillet.Base[0].Name, restored_pad.Name)
        self.assertTrue(fillet.isValid())
        self.assertAlmostEqual(body.Shape.BoundBox.XMax, 12)

    def _touching_boxes(self):
        body = self.Doc.addObject("PartDesign::Body", "Body")
        body.AllowCompound = True
        boxes = []
        for i, corner in enumerate((FreeCAD.Vector(0, 0, 0), FreeCAD.Vector(-10, -10, -10))):
            box = body.newObject("PartDesign::AdditiveBox", "Box%d" % i)
            box.Length = box.Width = box.Height = 10.0
            box.Placement.Base = corner
            boxes.append(box)
            self.Doc.recompute()
        shape = boxes[-1].Shape
        face = [f for f in shape.Faces if abs(f.CenterOfMass.z) < 1e-6 and f.CenterOfMass.x > 0][0]
        edges = [
            "Edge%d" % i
            for i, e in enumerate(shape.Edges, 1)
            if any(e.isSame(x) for x in face.Edges)
        ]
        return body, boxes[-1], edges

    def testDressUpOfSolidsTouchingAtAVertex(self):
        """Fillet of a face whose corner touches a second solid works (GH-21937)."""
        body, last, edges = self._touching_boxes()
        dress = body.newObject("PartDesign::Fillet", "Fillet")
        dress.Base = (last, edges)
        dress.Radius = 1.0
        self.Doc.recompute()
        self.assertNotIn("Invalid", dress.State)
        self.assertEqual(len(dress.Shape.Solids), 2)
        self.assertLess(dress.Shape.Volume, 2000.0)

    def testFilletMovedBeforeItsEdgeIsCreatedGivesAnError(self):
        """A fillet moved before the feature that made its edge names the missing reference (GH-33838)."""
        body = self.Doc.addObject("PartDesign::Body", "Body")
        box = body.newObject("PartDesign::AdditiveBox", "Box")
        box.Length = box.Width = box.Height = 20
        self.Doc.recompute()
        cut = body.newObject("PartDesign::SubtractiveCylinder", "Cut")
        cut.Radius = 3
        cut.Height = 30
        cut.Placement.Base = FreeCAD.Vector(10, 10, -5)
        self.Doc.recompute()
        edge = [
            i
            for i, e in enumerate(cut.Shape.Edges, 1)
            if e.Curve.__class__.__name__ == "Circle" and abs(e.CenterOfMass.z - 20) < 1e-6
        ][0]
        fillet = body.newObject("PartDesign::Fillet", "Fillet")
        fillet.Base = (cut, ["Edge%d" % edge])
        fillet.Radius = 1
        self.Doc.recompute()
        self.assertTrue(fillet.isValid())
        body.removeObject(fillet)
        body.insertObject(fillet, box, True)
        self.Doc.recompute()
        self.assertIn("Invalid", fillet.State)
        self.assertIn("not found in", fillet.getStatusString())

    def testFilletTooLargeForAThinWallSaysSo(self):
        # GH-31048: OCC's bare "command not done" did not tell the user what to change
        body = self.Doc.addObject("PartDesign::Body", "ThinBody")
        box = body.newObject("PartDesign::AdditiveBox", "ThinWall")
        box.Length, box.Width, box.Height = 40, 3, 10
        self.Doc.recompute()
        edges = [
            "Edge" + str(index)
            for index, edge in enumerate(box.Shape.Edges, 1)
            if abs(edge.CenterOfMass.z - 10) < 1e-6
        ]
        dressUp = body.newObject("PartDesign::Fillet", "TooLarge")
        dressUp.Base = (box, edges)
        dressUp.Radius = 3.0
        self.Doc.recompute()
        self.assertFalse(dressUp.isValid())
        self.assertIn("too large", dressUp.getStatusString())

    def tearDown(self):
        # closing doc
        FreeCAD.closeDocument("PartDesignTestFillet")
        # print ("omit closing document for debugging")

    def testOverlappingFilletsOnRingAreRejected(self):
        # GH-27918: both rim fillets of a ring wider than the wall must give an error, not a hollow solid
        import Part

        body = self.Doc.addObject("PartDesign::Body", "RingBody")
        sketch = body.newObject("Sketcher::SketchObject", "RingSketch")
        sketch.AttachmentSupport = [(body.Origin.OriginFeatures[3], "")]
        sketch.MapMode = "FlatFace"
        sketch.addGeometry(Part.Circle(FreeCAD.Vector(0, 0, 0), FreeCAD.Vector(0, 0, 1), 10))
        sketch.addGeometry(Part.Circle(FreeCAD.Vector(0, 0, 0), FreeCAD.Vector(0, 0, 1), 6))
        pad = body.newObject("PartDesign::Pad", "RingPad")
        pad.Profile = sketch
        pad.Length = 10
        self.Doc.recompute()
        rim = [
            "Edge%d" % (i + 1)
            for i, e in enumerate(pad.Shape.Edges)
            if abs(e.Vertexes[0].Z - 10) < 1e-6 and e.Curve.TypeId == "Part::GeomCircle"
        ]
        fillet = body.newObject("PartDesign::Fillet", "RingFillet")
        fillet.Base = (pad, rim)
        fillet.Radius = 3
        self.Doc.recompute()
        self.assertIn("Invalid", fillet.State)
        fillet.Radius = 1.5
        self.Doc.recompute()
        self.assertNotIn("Invalid", fillet.State)
        self.assertTrue(fillet.Shape.isValid())

    def testFilletOnFacesOfSeparatePillars(self):
        # GH-33432: side faces of two pillars on one plate dress together like one by one
        import Part

        V = FreeCAD.Vector

        def rect(sketch, x, y, w, h):
            p = [V(x, y, 0), V(x + w, y, 0), V(x + w, y + h, 0), V(x, y + h, 0)]
            for i in range(4):
                sketch.addGeometry(Part.LineSegment(p[i], p[(i + 1) % 4]))

        body = self.Doc.addObject("PartDesign::Body", "PillarBody")
        plate = body.newObject("Sketcher::SketchObject", "PlateSketch")
        plate.AttachmentSupport = [(body.Origin.OriginFeatures[3], "")]
        plate.MapMode = "FlatFace"
        rect(plate, 0, 0, 100, 60)
        pad = body.newObject("PartDesign::Pad", "Plate")
        pad.Profile = plate
        pad.Length = 5
        pillars = body.newObject("Sketcher::SketchObject", "PillarSketch")
        pillars.AttachmentSupport = [(body.Origin.OriginFeatures[3], "")]
        pillars.MapMode = "FlatFace"
        pillars.AttachmentOffset = FreeCAD.Placement(V(0, 0, 5), FreeCAD.Rotation())
        for x in (10, 40, 70):
            rect(pillars, x, 10, 10, 10)
        pad2 = body.newObject("PartDesign::Pad", "Pillars")
        pad2.Profile = pillars
        pad2.Length = 30
        self.Doc.recompute()
        faces = [
            "Face%d" % (i + 1)
            for i, f in enumerate(pad2.Shape.Faces)
            if f.CenterOfMass.z > 6 and abs(f.normalAt(0, 0).y + 1) < 1e-6
        ]
        self.assertEqual(len(faces), 3)
        one = body.newObject("PartDesign::Fillet", "One")
        one.Base = (pad2, faces[:1])
        one.Radius = 1
        self.Doc.recompute()
        self.assertTrue(one.isValid())
        removed = pad2.Shape.Volume - one.Shape.Volume
        body.removeObject(one)
        self.Doc.removeObject(one.Name)
        dressUp = body.newObject("PartDesign::Fillet", "AllThree")
        dressUp.Base = (pad2, faces)
        dressUp.Radius = 1
        self.Doc.recompute()
        self.assertTrue(dressUp.isValid(), dressUp.getStatusString())
        self.assertTrue(dressUp.Shape.isValid())
        self.assertEqual(len(dressUp.Shape.Solids), 1)
        self.assertAlmostEqual(pad2.Shape.Volume - dressUp.Shape.Volume, 3 * removed, 4)

    def testBlendOnPatternedSlotsOfRevolvedDiscStaysInsideTheDisc(self):
        """GH-28544: OCC blends the top edges of a revolved disc with patterned slots into a
        'valid' solid with spikes far outside the disc; that is an error, not a result"""
        body = self.Doc.addObject("PartDesign::Body", "Body")
        profile = body.newObject("Sketcher::SketchObject", "Profile")
        profile.AttachmentSupport = (self.Doc.getObject("XZ_Plane"), [""])
        profile.MapMode = "FlatFace"

        def rectangle(sketch, x0, y0, x1, y1):
            corners = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
            for index, (x, y) in enumerate(corners):
                nx, ny = corners[(index + 1) % 4]
                sketch.addGeometry(
                    Part.LineSegment(FreeCAD.Vector(x, y, 0), FreeCAD.Vector(nx, ny, 0))
                )

        rectangle(profile, 0, 0, 20, 5)
        self.Doc.recompute()
        disc = body.newObject("PartDesign::Revolution", "Disc")
        disc.Profile = profile
        disc.ReferenceAxis = (profile, ["V_Axis"])
        slot = body.newObject("Sketcher::SketchObject", "Slot")
        slot.AttachmentSupport = (self.Doc.getObject("XY_Plane"), [""])
        slot.MapMode = "FlatFace"
        slot.AttachmentOffset = FreeCAD.Placement(FreeCAD.Vector(0, 0, 5), FreeCAD.Rotation())
        rectangle(slot, 15, -2, 23, 2)
        self.Doc.recompute()
        pocket = body.newObject("PartDesign::Pocket", "Pocket")
        pocket.Profile = slot
        pocket.Type = "ThroughAll"
        pattern = body.newObject("PartDesign::PolarPattern", "Pattern")
        pattern.Originals = [pocket]
        pattern.Axis = (self.Doc.getObject("Z_Axis"), [""])
        pattern.Angle = 360
        pattern.Occurrences = 6
        self.Doc.recompute()
        body.Tip = pattern
        self.assertTrue(pattern.Shape.isValid())
        top = [
            "Edge%d" % index
            for index, edge in enumerate(pattern.Shape.Edges, 1)
            if abs(edge.BoundBox.ZMin - 5) < 1e-6 and abs(edge.BoundBox.ZMax - 5) < 1e-6
        ]
        self.assertEqual(len(top), 24)
        for kind, prop in (("PartDesign::Fillet", "Radius"), ("PartDesign::Chamfer", "Size")):
            for size in (0.5, 1.0):
                with self.subTest(kind=kind, size=size):
                    blend = body.newObject(kind, "Blend")
                    blend.Base = (pattern, top)
                    setattr(blend, prop, size)
                    self.Doc.recompute()
                    if blend.isValid():
                        self.assertTrue(blend.Shape.isValid())
                        box = blend.Shape.optimalBoundingBox(True, False)
                        self.assertLess(box.ZMax, 5.01)
                        self.assertGreater(box.ZMin, -0.01)
                        self.assertLess(blend.Shape.Volume, pattern.Shape.Volume)
                        self.assertGreater(blend.Shape.Volume, 0.9 * pattern.Shape.Volume)
                    else:
                        self.assertIn("invalid shape", blend.getStatusString())
                    body.removeObject(blend)
                    self.Doc.removeObject(blend.Name)

    def testFilletInValleysBetweenTouchingArcs(self):
        """GH-33747: the valleys of a scalloped edge (semicircles that touch) are cusps; the fillet
        there adds material and must not be refused as a blend that changed the volume wrongly"""
        from math import acos, sqrt

        body = self.Doc.addObject("PartDesign::Body", "Body")
        sketch = body.newObject("Sketcher::SketchObject", "Sketch")
        sketch.AttachmentSupport = (self.Doc.getObject("XY_Plane"), [""])
        sketch.MapMode = "FlatFace"
        corners = [(0, 10), (0, 0), (40, 0), (40, 10)]
        for start, end in zip(corners, corners[1:]):
            sketch.addGeometry(Part.LineSegment(FreeCAD.Vector(*start), FreeCAD.Vector(*end)))
        for i in range(4):
            circle = Part.Circle(FreeCAD.Vector(5 + 10 * i, 10, 0), FreeCAD.Vector(0, 0, 1), 5)
            sketch.addGeometry(Part.ArcOfCircle(circle, 0, pi))
        pad = body.newObject("PartDesign::Pad", "Pad")
        pad.Profile = sketch
        pad.Length = 5
        mirrored = body.newObject("PartDesign::Mirrored", "Mirrored")
        mirrored.Originals = [pad]
        mirrored.MirrorPlane = (self.Doc.getObject("XY_Plane"), [""])
        self.Doc.recompute()
        for tip, height in ((pad, 5), (mirrored, 10)):
            valleys = [
                "Edge%d" % index
                for index, edge in enumerate(tip.Shape.Edges, 1)
                if edge.Curve.TypeId == "Part::GeomLine"
                and all(abs(v.Y - 10) < 1e-6 and 1 < v.X < 39 for v in edge.Vertexes)
            ]
            self.assertEqual(len(valleys), 3)
            for radius in (0.5, 1.0):
                with self.subTest(tip=tip.Name, radius=radius):
                    fillet = body.newObject("PartDesign::Fillet", "Fillet")
                    fillet.Base = (tip, valleys)
                    fillet.Radius = radius
                    self.Doc.recompute()
                    self.assertTrue(fillet.isValid(), fillet.getStatusString())
                    self.assertTrue(fillet.Shape.isValid())
                    # area between two touching circles (R = 5) under the circle that rounds them
                    rise = sqrt((5 + radius) ** 2 - 25)
                    angle = acos(5 / (5 + radius))
                    area = 5 * rise - 25 * angle - radius * radius * (pi - 2 * angle) / 2
                    added = fillet.Shape.Volume - tip.Shape.Volume
                    self.assertAlmostEqual(added, 3 * height * area, delta=0.01 * added)
                    body.removeObject(fillet)
                    self.Doc.removeObject(fillet.Name)

    def testBlendOfPacmanMouthAddsMaterial(self):
        """GH-27112: the bottom of a pacman's mouth is a concave edge from pole to pole of the
        sphere; OCC 'filleted' it into a valid solid that lost a tenth of the volume"""
        from math import radians

        body = self.Doc.addObject("PartDesign::Body", "Body")
        sketch = body.newObject("Sketcher::SketchObject", "Sketch")
        sketch.AttachmentSupport = (self.Doc.getObject("XZ_Plane"), [""])
        sketch.MapMode = "FlatFace"
        circle = Part.Circle(FreeCAD.Vector(0, 0, 0), FreeCAD.Vector(0, 0, 1), 10)
        sketch.addGeometry(Part.ArcOfCircle(circle, radians(-90), radians(90)))
        sketch.addGeometry(Part.LineSegment(FreeCAD.Vector(0, 10, 0), FreeCAD.Vector(0, -10, 0)))
        self.Doc.recompute()
        pacman = body.newObject("PartDesign::Revolution", "Pacman")
        pacman.Profile = sketch
        pacman.ReferenceAxis = (sketch, ["V_Axis"])
        pacman.Angle = 300
        self.Doc.recompute()
        self.assertAlmostEqual(pacman.Shape.Volume, 4 / 3 * pi * 1000 * 300 / 360, 2)
        mouth = [
            "Edge%d" % index
            for index, edge in enumerate(pacman.Shape.Edges, 1)
            if abs(edge.Length - 20) < 1e-6
        ]
        self.assertEqual(len(mouth), 1)
        for kind, prop in (("PartDesign::Fillet", "Radius"), ("PartDesign::Chamfer", "Size")):
            for size in (1.0, 3.0):
                with self.subTest(kind=kind, size=size):
                    blend = body.newObject(kind, "Blend")
                    blend.Base = (pacman, mouth)
                    setattr(blend, prop, size)
                    self.Doc.recompute()
                    if blend.isValid():
                        self.assertTrue(blend.Shape.isValid())
                        self.assertGreater(blend.Shape.Volume, pacman.Shape.Volume)
                        self.assertLess(blend.Shape.Volume, pacman.Shape.Volume + 20 * size * size)
                    else:
                        self.assertIn("invalid shape", blend.getStatusString())
                    body.removeObject(blend)
                    self.Doc.removeObject(blend.Name)
