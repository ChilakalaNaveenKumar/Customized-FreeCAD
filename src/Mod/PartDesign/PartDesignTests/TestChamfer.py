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
import TestSketcherApp


class TestChamfer(unittest.TestCase):
    def setUp(self):
        self.Doc = FreeCAD.newDocument("PartDesignTestChamfer")

    def testChamferCubeToOctahedron(self):
        self.Body = self.Doc.addObject("PartDesign::Body", "Body")
        self.Box = self.Doc.addObject("PartDesign::AdditiveBox", "Box")
        self.Body.addObject(self.Box)
        self.Box.Length = 10.00
        self.Box.Width = 10.00
        self.Box.Height = 10.00
        self.Doc.recompute()
        self.Chamfer = self.Doc.addObject("PartDesign::Chamfer", "Chamfer")
        self.Chamfer.Base = (self.Box, ["Face" + str(i + 1) for i in range(6)])
        self.Chamfer.Size = 4.999999
        self.Body.addObject(self.Chamfer)
        self.Doc.recompute()
        self.MajorFaces = [face for face in self.Chamfer.Shape.Faces if face.Area > 1e-3]
        self.assertEqual(len(self.MajorFaces), 8)
        # test UseAllEdges property
        self.Chamfer.UseAllEdges = True
        self.Chamfer.Base = (self.Box, [""])  # no subobjects, should still work
        self.Doc.recompute()
        self.MajorFaces = [face for face in self.Chamfer.Shape.Faces if face.Area > 1e-3]
        self.assertEqual(len(self.MajorFaces), 8)
        self.Chamfer.Base = (self.Box, ["Face50"])  # non-existent face, test topo naming resilience
        self.Doc.recompute()
        self.MajorFaces = [face for face in self.Chamfer.Shape.Faces if face.Area > 1e-3]
        self.assertEqual(len(self.MajorFaces), 8)
        self.Chamfer.UseAllEdges = False
        self.Chamfer.Base = (self.Box, ["Face1"])
        self.Doc.recompute()
        self.MajorFaces = [face for face in self.Chamfer.Shape.Faces if face.Area > 1e-3]
        self.assertEqual(len(self.MajorFaces), 9)

    def testInsertPadBeforeChamferPreservesBaseThroughEdit(self):
        body = self.Doc.addObject("PartDesign::Body", "Body")
        box = body.newObject("PartDesign::AdditiveBox", "Box")
        box.Length = 10
        box.Width = 10
        box.Height = 10
        self.Doc.recompute()
        chamfer = body.newObject("PartDesign::Chamfer", "Chamfer")
        chamfer.Base = (box, ["Edge1"])
        chamfer.Size = 1
        self.Doc.recompute()
        self.assertTrue(chamfer.isValid())
        original_volume = chamfer.Shape.Volume

        body.Tip = box
        sketch = body.newObject("Sketcher::SketchObject", "InsertedSketch")
        sketch.Placement.Base = FreeCAD.Vector(0, 0, 2)
        TestSketcherApp.CreateRectangleSketch(sketch, (10, 3), (2, 4))
        pad = body.newObject("PartDesign::Pad", "InsertedPad")
        pad.Profile = sketch
        pad.Length = 4

        self.assertTrue(pad.Shape.isNull())
        self.assertEqual(chamfer.BaseFeature.Name, pad.Name)
        self.assertEqual(chamfer.Base[0].Name, pad.Name)
        self.Doc.recompute()
        self.assertTrue(pad.isValid())
        self.assertTrue(chamfer.isValid())

        chamfer.Base = (chamfer.Base[0], list(chamfer.Base[1]))
        body.Tip = chamfer
        self.Doc.recompute()
        self.assertEqual(chamfer.BaseFeature.Name, pad.Name)
        self.assertTrue(chamfer.isValid())
        self.assertAlmostEqual(body.Shape.BoundBox.XMax, 12)
        self.assertGreater(body.Shape.Volume, original_volume)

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
        """Chamfer of a face whose corner touches a second solid works (GH-21937)."""
        body, last, edges = self._touching_boxes()
        dress = body.newObject("PartDesign::Chamfer", "Chamfer")
        dress.Base = (last, edges)
        dress.Size = 1.0
        self.Doc.recompute()
        self.assertNotIn("Invalid", dress.State)
        self.assertEqual(len(dress.Shape.Solids), 2)
        self.assertLess(dress.Shape.Volume, 2000.0)

    def _roundedBlock(self):
        body = self.Doc.addObject("PartDesign::Body", "Body")
        box = body.newObject("PartDesign::AdditiveBox", "Box")
        box.Length = box.Width = 40
        box.Height = 12
        self.Doc.recompute()
        vertical = [
            "Edge%d" % i
            for i, e in enumerate(box.Shape.Edges, 1)
            if abs(e.Vertexes[0].Z - e.Vertexes[1].Z) > 1e-6
        ]
        fillet = body.newObject("PartDesign::Fillet", "Fillet")
        fillet.Base = (box, vertical)
        fillet.Radius = 5
        self.Doc.recompute()
        top = [
            "Edge%d" % i
            for i, e in enumerate(fillet.Shape.Edges, 1)
            if abs(e.Vertexes[0].Z - 12) < 1e-6 and abs(e.Vertexes[-1].Z - 12) < 1e-6
        ]
        return body, fillet, top

    def testChamferLargerThanTheCornerFilletIsAnError(self):
        """A chamfer that turns the valid rounded block invalid fails (GH-30230)."""
        body, fillet, top = self._roundedBlock()
        chamfer = body.newObject("PartDesign::Chamfer", "Chamfer")
        chamfer.Base = (fillet, top)
        chamfer.Size = 4
        self.Doc.recompute()
        self.assertTrue(chamfer.Shape.isValid())
        chamfer.Size = 6
        self.Doc.recompute()
        self.assertIn("Invalid", chamfer.State)
        self.assertIn("invalid shape", chamfer.getStatusString())

    def testChamferTooLargeForAThinWallSaysSo(self):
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
        dressUp = body.newObject("PartDesign::Chamfer", "TooLarge")
        dressUp.Base = (box, edges)
        dressUp.Size = 2.0
        self.Doc.recompute()
        self.assertFalse(dressUp.isValid())
        self.assertIn("too large", dressUp.getStatusString())

    def tearDown(self):
        # closing doc
        FreeCAD.closeDocument("PartDesignTestChamfer")
        # print ("omit closing document for debugging")

    def testChamferOnPillarFacesIsRightOrAnError(self):
        # GH-33432: side faces of pillars on a plate, edges that meet in convex and concave corners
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
        # OCC cannot chamfer every such corner: the result is right or an error, never a wrong solid
        removed = None
        for chosen in ([faces[0]], [faces[1]], [faces[2]], faces):
            dressUp = body.newObject("PartDesign::Chamfer", "Chamfer")
            dressUp.Base = (pad2, chosen)
            dressUp.Size = 1
            self.Doc.recompute()
            if dressUp.isValid():
                self.assertTrue(dressUp.Shape.isValid())
                self.assertGreater(dressUp.Shape.BoundBox.ZMin, -1e-6)
                volume = pad2.Shape.Volume - dressUp.Shape.Volume
                if removed is None:
                    removed = volume
                self.assertAlmostEqual(volume, len(chosen) * removed, 3)
            else:
                self.assertIn("Chamfer", dressUp.getStatusString())
            body.removeObject(dressUp)
            self.Doc.removeObject(dressUp.Name)
        self.assertAlmostEqual(removed, 29.391, 2)
