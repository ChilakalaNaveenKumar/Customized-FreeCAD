# SPDX-License-Identifier: LGPL-2.1-or-later

"""
Testing functions for VCarve operation module
"""

# ***************************************************************************
# *   Copyright (c) 2020 sliptonic <shopinthewoods@gmail.com>               *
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

import FreeCAD
import Part
import Path
import Path.Main.Job as PathJob
import Path.Op.Vcarve as PathVcarve
import hashlib
import math
from CAMTests.PathTestUtils import PathTestWithAssets

# pylint: disable=too-few-public-methods, protected-access


class VbitTool:
    """Faked out vcarve tool"""

    def __init__(self, dia, angle, tipDia):
        self.Diameter = FreeCAD.Units.Quantity(dia, FreeCAD.Units.Length)
        self.CuttingEdgeAngle = FreeCAD.Units.Quantity(angle, FreeCAD.Units.Angle)
        self.TipDiameter = FreeCAD.Units.Quantity(tipDia, FreeCAD.Units.Length)


Scale45 = 2.414214
Scale60 = math.sqrt(3)


class TestPathVcarve(PathTestWithAssets):
    """Test Vcarve milling basics."""

    def tearDown(self):
        super().tearDown()
        if hasattr(self, "doc"):
            FreeCAD.closeDocument(self.doc.Name)

    def testFinishingPass(self):
        """Check if enabling finishing pass adds another path with required z-depth"""
        self.doc = FreeCAD.newDocument()
        part1 = FreeCAD.ActiveDocument.addObject("Part::Feature", "TestShape")
        part2 = FreeCAD.ActiveDocument.addObject("Part::Feature", "TestShape")
        rect = Part.makePolygon(
            [(20, 20, 10), (25, 20, 10), (25, 30, 10), (20, 30, 10), (20, 20, 10)]
        )
        box = Part.makeBox(100, 100, 10)
        part1.Shape = box
        part2.Shape = Part.makeFace(rect, "Part::FaceMakerSimple")
        job = PathJob.Create("Job", [part1, part2])

        toolbit = self.assets.get("toolbit://60degree_Vbit")
        loaded_tool = toolbit.attach_to_doc(doc=job.Document)
        job.Tools.Group[0].Tool = loaded_tool

        op = PathVcarve.Create("TestVCarve")
        op.BaseShapes = job.Model.Group[1]

        op.FinishingPass = False
        op.Proxy.execute(op)
        # the path bounding box also holds the origin, so read Z from the cutting moves
        min_z_no_finish = min(
            c.Parameters["Z"] for c in op.Path.Commands if c.Name == "G1" and "Z" in c.Parameters
        )

        finishing_offset = -0.1
        op.FinishingPass = True
        op.FinishingPassZOffset = finishing_offset
        op.Proxy.execute(op)
        min_z_with_finish = min(
            c.Parameters["Z"] for c in op.Path.Commands if c.Name == "G1" and "Z" in c.Parameters
        )

        self.assertRoughly(min_z_with_finish - min_z_no_finish, finishing_offset, 0.01)

    def testCornerTransitionDepth(self):
        """The cutter never carves wider than the outline next to a mitred corner (GH-31474)"""
        self.doc = FreeCAD.newDocument()

        def rectangle(x0, y0, x1, y1):
            points = [(x0, y0, 10), (x1, y0, 10), (x1, y1, 10), (x0, y1, 10), (x0, y0, 10)]
            return Part.Face(Part.makePolygon(points))

        part = self.doc.addObject("Part::Feature", "Stock")
        part.Shape = Part.makeBox(100, 100, 10, FreeCAD.Vector(-20, -20, 0))
        frame = self.doc.addObject("Part::Feature", "Frame")
        frame.Shape = rectangle(0, 0, 60, 40).cut(rectangle(6, 6, 54, 34))
        job = PathJob.Create("Job", [part, frame])
        toolbit = self.assets.get("toolbit://90degree_Vbit")
        job.Tools.Group[0].Tool = toolbit.attach_to_doc(doc=job.Document)
        op = PathVcarve.Create("TestVCarve")
        op.BaseShapes = job.Model.Group[1]
        op.Proxy.execute(op)

        tip = float(job.Tools.Group[0].Tool.TipDiameter) / 2
        outline = Part.makeCompound(frame.Shape.Edges)
        x = y = z = None
        tooWide = tooNarrow = 0.0
        deepest = 10.0
        for command in op.Path.Commands:
            x = command.Parameters.get("X", x)
            y = command.Parameters.get("Y", y)
            z = command.Parameters.get("Z", z)
            if command.Name == "G1" and z < 10:
                radius = tip + (10 - z)  # 90 degree cone
                distance = outline.distToShape(Part.Vertex(FreeCAD.Vector(x, y, 10)))[0]
                tooWide = max(tooWide, radius - distance)
                tooNarrow = max(tooNarrow, distance - radius)
                deepest = min(deepest, z)
        # the deepest point is where the mitre meets the middle line: 6 - 6 / sqrt(2) wide
        self.assertRoughly(10 - deepest + tip, 6 * (2 - math.sqrt(2)), 0.01)
        self.assertLess(tooWide, 0.01)
        self.assertLess(tooNarrow, 0.01)

    def _carve(self, face, bit):
        """Carve a face at z 10; return the commands, the outline and the cutter half angle"""
        if hasattr(self, "doc"):
            FreeCAD.closeDocument(self.doc.Name)
        self.doc = FreeCAD.newDocument()
        part = self.doc.addObject("Part::Feature", "Stock")
        part.Shape = Part.makeBox(150, 150, 10, FreeCAD.Vector(-75, -75, 0))
        outline = self.doc.addObject("Part::Feature", "Outline")
        outline.Shape = face
        job = PathJob.Create("Job", [part, outline])
        toolbit = self.assets.get("toolbit://" + bit)
        job.Tools.Group[0].Tool = toolbit.attach_to_doc(doc=job.Document)
        op = PathVcarve.Create("TestVCarve")
        op.BaseShapes = job.Model.Group[1]
        op.Proxy.execute(op)
        tool = job.Tools.Group[0].Tool
        return op.Path.Commands, float(tool.TipDiameter) / 2, float(tool.CuttingEdgeAngle) / 2

    @staticmethod
    def _polygon(points):
        points = [FreeCAD.Vector(x, y, 10) for x, y in points]
        return Part.Face(Part.makePolygon(points + points[:1]))

    @staticmethod
    def _disc(radius, x=0):
        return Part.Face(Part.Wire(Part.makeCircle(radius, FreeCAD.Vector(x, 4, 10))))

    def testReflexCornersAreNotOvercut(self):
        """Outlines with reflex corners are carved with no overcut at all (GH-31474)"""
        shapes = {
            "frame": self._polygon([(0, 0), (60, 0), (60, 40), (0, 40)]).cut(
                self._polygon([(6, 6), (54, 6), (54, 34), (6, 34)])
            ),
            "L": self._polygon([(0, 0), (12, 0), (12, 4), (4, 4), (4, 20), (0, 20)]),
            "T": self._polygon(
                [(0, 0), (20, 0), (20, 4), (12, 4), (12, 20), (8, 20), (8, 4), (0, 4)]
            ),
        }
        for bit in ("90degree_Vbit", "60degree_Vbit"):
            for name, face in shapes.items():
                commands, tip, half = self._carve(face, bit)
                outline = Part.makeCompound(face.Edges)
                x = y = z = None
                overcut = 0.0
                cuts = 0
                for command in commands:
                    x = command.Parameters.get("X", x)
                    y = command.Parameters.get("Y", y)
                    z = command.Parameters.get("Z", z)
                    if command.Name == "G1" and z < 10:
                        radius = tip + (10 - z) * math.tan(math.radians(half))
                        point = Part.Vertex(FreeCAD.Vector(x, y, 10))
                        overcut = max(overcut, radius - outline.distToShape(point)[0])
                        cuts += 1
                self.assertGreater(cuts, 10, f"{name} {bit}")
                self.assertEqual(f"{overcut:.3f}", "0.000", f"{name} {bit}")

    def testOutlinesWithoutReflexCornersKeepTheirGCode(self):
        """The corner depth fix leaves the G-code of every other outline as it was"""
        hexagon = [
            (10 * math.cos(math.radians(60 * i)), 10 * math.sin(math.radians(60 * i)))
            for i in range(6)
        ]
        slot = self._polygon([(0, 0), (30, 0), (30, 8), (0, 8)])
        slot = slot.fuse(self._disc(4)).fuse(self._disc(4, 30)).removeSplitter()
        shapes = {
            "rectangle": self._polygon([(0, 0), (30, 0), (30, 12), (0, 12)]),
            "triangle": self._polygon([(0, 0), (40, 0), (15, 25)]),
            "hexagon": self._polygon(hexagon),
            "disc": self._disc(8),
            "slot": slot,
        }
        # sha256 of the commands (3 decimals) made by the code before the corner depth fix
        expected = {
            "90degree_Vbit": {
                "rectangle": "ccc912c1bba1c4bc",
                "triangle": "3a39d248595bee76",
                "hexagon": "a4c34e9f74fec6bb",
                "disc": "634ecccbcdbd9f5b",
                "slot": "158f9f81231aa9f3",
            },
            "60degree_Vbit": {
                "rectangle": "47bebd82871bf8a8",
                "triangle": "cc97ba5fa82d0cab",
                "hexagon": "60412e58d7d3a522",
                "disc": "25f4720d7976675c",
                "slot": "8f44d91e726539ad",
            },
        }
        for bit, hashes in expected.items():
            for name, face in shapes.items():
                digest = hashlib.sha256()
                for command in self._carve(face, bit)[0]:
                    words = [
                        "%s%.3f" % (key, command.Parameters[key] + 0.0)
                        for key in sorted(command.Parameters)
                    ]
                    digest.update((command.Name + " " + " ".join(words) + "\n").encode())
                self.assertEqual(digest.hexdigest()[:16], hashes[name], f"{name} {bit}")

    def test00(self):
        """Verify 90 deg depth calculation"""
        tool = VbitTool(10, 90, 0)
        geom = PathVcarve._Geometry.FromTool(tool, 0, -10)
        self.assertRoughly(geom.start, 0)
        self.assertRoughly(geom.stop, -5)
        self.assertRoughly(geom.scale, 1)

    def test01(self):
        """Verify 90 deg depth limit"""
        tool = VbitTool(10, 90, 0)
        geom = PathVcarve._Geometry.FromTool(tool, 0, -3)
        self.assertRoughly(geom.start, 0)
        self.assertRoughly(geom.stop, -3)
        self.assertRoughly(geom.scale, 1)

    def test02(self):
        """Verify 60 deg depth calculation"""
        tool = VbitTool(10, 60, 0)
        geom = PathVcarve._Geometry.FromTool(tool, 0, -10)
        self.assertRoughly(geom.start, 0)
        self.assertRoughly(geom.stop, -5 * Scale60)
        self.assertRoughly(geom.scale, Scale60)

    def test03(self):
        """Verify 60 deg depth limit"""
        tool = VbitTool(10, 60, 0)
        geom = PathVcarve._Geometry.FromTool(tool, 0, -3)
        self.assertRoughly(geom.start, 0)
        self.assertRoughly(geom.stop, -3)
        self.assertRoughly(geom.scale, Scale60)

    def test10(self):
        """Verify 90 deg with tip dia depth calculation"""
        tool = VbitTool(10, 90, 2)
        geom = PathVcarve._Geometry.FromTool(tool, 0, -10)
        # in order for the width to be correct the height needs to be shifted
        self.assertRoughly(geom.start, 1)
        self.assertRoughly(geom.stop, -4)
        self.assertRoughly(geom.scale, 1)

    def test11(self):
        """Verify 90 deg with tip dia depth limit calculation"""
        tool = VbitTool(10, 90, 2)
        geom = PathVcarve._Geometry.FromTool(tool, 0, -3)
        # in order for the width to be correct the height needs to be shifted
        self.assertRoughly(geom.start, 1)
        self.assertRoughly(geom.stop, -3)
        self.assertRoughly(geom.scale, 1)

    def test12(self):
        """Verify 45 deg with tip dia depth calculation"""
        tool = VbitTool(10, 45, 2)
        geom = PathVcarve._Geometry.FromTool(tool, 0, -10)
        # in order for the width to be correct the height needs to be shifted
        self.assertRoughly(geom.start, Scale45)
        self.assertRoughly(geom.stop, -4 * Scale45)
        self.assertRoughly(geom.scale, Scale45)

    def test13(self):
        """Verify 45 deg with tip dia depth limit calculation"""
        tool = VbitTool(10, 45, 2)
        geom = PathVcarve._Geometry.FromTool(tool, 0, -3)
        # in order for the width to be correct the height needs to be shifted
        self.assertRoughly(geom.start, Scale45)
        self.assertRoughly(geom.stop, -3)
        self.assertRoughly(geom.scale, Scale45)

    def test14(self):
        """Verify if max dept is calculated properly when step-down is disabled"""

        tool = VbitTool(10, 45, 2)
        geom = PathVcarve._Geometry.FromTool(tool, zStart=0, zFinal=-3, zStepDown=0)

        self.assertEqual(geom.maximumDepth, -3)
        self.assertEqual(geom.maximumDepth, geom.stop)

    def test15(self):
        """Verify if step-down sections match final max depth"""

        tool = VbitTool(10, 45, 2)
        geom = PathVcarve._Geometry.FromTool(tool, zStart=0, zFinal=-3, zStepDown=0.13)

        while geom.incrementStepDownDepth(maximumUsableDepth=-3):
            pass

        self.assertEqual(geom.maximumDepth, -3)

    def test16(self):
        """Verify 90 deg with tip dia depth calculation with step-down enabled"""
        tool = VbitTool(10, 90, 2)
        geom = PathVcarve._Geometry.FromTool(tool, zStart=0, zFinal=-10, zStepDown=0.13)

        while geom.incrementStepDownDepth(maximumUsableDepth=-10):
            pass

        # in order for the width to be correct the height needs to be shifted
        self.assertRoughly(geom.start, 1)
        self.assertRoughly(geom.stop, -4)
        self.assertRoughly(geom.scale, 1)
        self.assertRoughly(geom.maximumDepth, -4)

    def test17(self):
        """Verify if canSkipRepositioning allows to skip if new point is < 0.5 mm"""

        positionHistory = [
            FreeCAD.Base.Vector(0, 0, 0),  # previous position
            FreeCAD.Base.Vector(0, 1, 5),  # current position
        ]

        newPosition = FreeCAD.Base.Vector(0, 1.4, 3)
        assert PathVcarve.canSkipRepositioning(positionHistory, newPosition, 0.01)

        newPosition = FreeCAD.Base.Vector(0, 1.7, 3)
        assert not PathVcarve.canSkipRepositioning(positionHistory, newPosition, 0.01)

    def test18(self):
        """Verify if canSkipRepositioning allows to skip if new edge ends in current position"""

        defaultTolerance = Path.Preferences.defaultGeometryTolerance()

        positionHistory = [
            FreeCAD.Base.Vector(0, 0, 0),  # previous position
            FreeCAD.Base.Vector(0, 1, 5),  # current position
        ]

        # new position is same as previous position so we can G1 from (0,1,5) to (0,0,0) because
        # we already travelled this path before and it's carved - no need to raise toolbit
        newPosition = FreeCAD.Base.Vector(0, 0, 0)
        assert PathVcarve.canSkipRepositioning(positionHistory, newPosition, defaultTolerance)

        # same but should fail because we are out of tolerance
        newPosition = FreeCAD.Base.Vector(0, 0.1, 0)
        assert not PathVcarve.canSkipRepositioning(positionHistory, newPosition, defaultTolerance)

        # same but is OK because we are within tolerance
        newPosition = FreeCAD.Base.Vector(0, 0.1, 0)
        assert PathVcarve.canSkipRepositioning(positionHistory, newPosition, 0.1)

    def test19(self):
        """Verify virtualBackTrackEdges() various scenarios"""

        defaultTolerance = Path.Preferences.defaultGeometryTolerance()

        # test scenario 1 - refer to function comments for explanation

        positionHistory = [
            FreeCAD.Base.Vector(0, 0, 0),  # previous position
            FreeCAD.Base.Vector(0, 1, 5),  # current position
        ]

        # new edge ends at current position
        newEdge = Part.Edge(
            Part.LineSegment(FreeCAD.Base.Vector(1, 2, 3), FreeCAD.Base.Vector(0, 1, 5))
        )

        virtualEdges = PathVcarve.generateVirtualBackTrackEdges(
            positionHistory, newEdge, defaultTolerance
        )

        assert len(virtualEdges) == 1

        virtualEdge = virtualEdges[0]
        # virtualEdge is essentially a reversed newEdge
        assert virtualEdge.valueAt(virtualEdge.FirstParameter) == newEdge.valueAt(
            newEdge.LastParameter
        )
        assert virtualEdge.valueAt(virtualEdge.LastParameter) == newEdge.valueAt(
            newEdge.FirstParameter
        )

        # test scenario 2 - refer to function comments for explanation

        positionHistory = [
            FreeCAD.Base.Vector(0, 0, 0),  # previous position
            FreeCAD.Base.Vector(0, 1, 5),  # current position
        ]

        # new edge ends at previous position
        newEdge = Part.Edge(
            Part.LineSegment(FreeCAD.Base.Vector(1, 2, 3), FreeCAD.Base.Vector(0, 0, 0))
        )

        virtualEdges = PathVcarve.generateVirtualBackTrackEdges(
            positionHistory, newEdge, defaultTolerance
        )

        assert len(virtualEdges) == 2

        virtualEdge1 = virtualEdges[0]
        virtualEdge2 = virtualEdges[1]

        # 2 virtual edges (current position, previous position) and
        # (previous position, new edge start)

        assert virtualEdge1.valueAt(virtualEdge1.FirstParameter) == positionHistory[-1]
        assert virtualEdge1.valueAt(virtualEdge1.LastParameter) == positionHistory[-2]

        assert virtualEdge2.valueAt(virtualEdge2.FirstParameter) == positionHistory[-2]
        assert virtualEdge2.valueAt(virtualEdge2.LastParameter) == newEdge.valueAt(
            newEdge.FirstParameter
        )
