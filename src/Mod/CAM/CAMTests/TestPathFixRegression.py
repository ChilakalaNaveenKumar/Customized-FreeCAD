# SPDX-License-Identifier: LGPL-2.1-or-later
"""Regression tests for small CAM fixes that need no job: each calls the repaired function directly."""

import json
from types import SimpleNamespace
from unittest import mock

import FreeCAD
import Part
import Path
import Path.Log
import CAMTests.PathTestUtils as PathTestUtils


class TestPathFixRegression(PathTestUtils.PathTestBase):
    def test_findShape_resolves_a_vertex_to_its_wire(self):  # PIT-P0876
        import PathCommands

        wire = Part.makePolygon(
            [FreeCAD.Vector(0, 0, 0), FreeCAD.Vector(5, 0, 0), FreeCAD.Vector(5, 5, 0)]
        )
        found = PathCommands.findShape(Part.Compound([wire]), "Vertex2", "Wires")
        self.assertTrue(found.isSame(wire))

    def test_fixture_rapid_carries_a_z_word(self):  # PIT-P0979
        from Path.Main.Gui import Fixture

        job = SimpleNamespace(Stock=SimpleNamespace(Shape=Part.makeBox(10, 10, 7)))
        obj = SimpleNamespace(
            Active=True, Fixture="G54", Path=None, Label="", ViewObject=SimpleNamespace()
        )
        with mock.patch.object(Fixture.PathUtils, "findParentJob", return_value=job):
            Fixture.Fixture.execute(None, obj)
        rapid = obj.Path.Commands[1]
        self.assertEqual(rapid.Name, "G0")
        self.assertAlmostEqual(rapid.Parameters["Z"], 7.0)

    def test_camotics_export_skips_a_tool_that_is_not_rotary(self):  # PIT-P0936
        from Path.Tool.library.models.library import Library
        from Path.Tool.library.serializers.camotics import CamoticsLibrarySerializer

        library = Library("probe library")
        library._bit_nos = {1: SimpleNamespace(label="Touch probe")}
        data = json.loads(CamoticsLibrarySerializer.serialize(library))
        self.assertEqual(data, {})

    def test_blind_hole_check_visits_every_shared_edge(self):  # PIT-P0905
        from Path.Base.Drillable import checkForBlindHole

        cylinder = Part.makeCylinder(5, 10)
        side = [f for f in cylinder.Faces if isinstance(f.Surface, Part.Cylinder)][0]
        bottom = checkForBlindHole(cylinder, side)
        # both end discs share an edge with the side; the last match wins, not the first edge tried
        self.assertAlmostEqual(bottom.CenterOfMass.z, 0.0, places=6)
