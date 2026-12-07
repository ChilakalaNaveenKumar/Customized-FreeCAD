# SPDX-License-Identifier: LGPL-2.1-or-later

"""Edge cases of operations and jobs that used to raise or give wrong results."""

import FreeCAD

import Path.Main.Job as PathJob
import Path.Op.Custom as PathCustom
import Path.Op.Probe as PathProbe
import CAMTests.PathTestUtils as PathTestUtils


class TestPathOpRobustness(PathTestUtils.PathTestBase):
    def setUp(self):
        self.doc = FreeCAD.newDocument("TestPathOpRobustness")
        self.box = self.doc.addObject("Part::Box", "Box")
        self.doc.recompute()
        self.job = PathJob.Create("Job", [self.box], None)
        self.doc.recompute()

    def tearDown(self):
        FreeCAD.closeDocument(self.doc.Name)

    def test00_cycle_time_with_operation_subgroup(self):
        """A group inside Job.Operations has no Path and must not break the cycle time."""
        op = PathCustom.Create("Op", parentJob=self.job)
        op.ToolController.Tool.Diameter = 5.0
        group = self.doc.addObject("App::DocumentObjectGroup", "OpGroup")
        self.job.Operations.addObject(group)
        self.doc.recompute()

        self.job.Proxy.getCycleTime()
        self.assertTrue(self.job.CycleTime.startswith("00:00:00"))

    def test10_probe_single_point_row(self):
        """Probing with one point per row must not divide by zero."""
        points = list(PathProbe.ObjectProbing.nextpoint(None, 0.0, 10.0, 1))
        self.assertEqual(points, [5.0])
        self.assertEqual(list(PathProbe.ObjectProbing.nextpoint(None, 0.0, 10.0, 0)), [])
        self.assertEqual(list(PathProbe.ObjectProbing.nextpoint(None, 0.0, 10.0, 3)), [0, 5, 10])
