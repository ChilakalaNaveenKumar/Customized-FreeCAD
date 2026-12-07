# SPDX-License-Identifier: LGPL-2.1-or-later

import unittest

import FreeCAD

try:
    import FreeCADGui
except ImportError:
    FreeCADGui = None


@unittest.skipIf(FreeCADGui is None or FreeCADGui.getMainWindow() is None, "GUI not available")
class TestRobotGui(unittest.TestCase):
    def setUp(self):
        FreeCADGui.activateWorkbench("RobotWorkbench")
        self.doc = FreeCAD.newDocument("RobotGui")
        self.box = self.doc.addObject("Part::Box", "Box")
        self.robot = self.doc.addObject("Robot::RobotObject", "Robot")
        self.trajectory = self.doc.addObject("Robot::TrajectoryObject", "Trajectory")
        self.doc.recompute()
        FreeCADGui.Selection.clearSelection()

    def tearDown(self):
        FreeCADGui.Selection.clearSelection()
        FreeCAD.closeDocument(self.doc.Name)

    def select(self, *objs):
        for obj in objs:
            FreeCADGui.Selection.addSelection(obj)

    def testInsertWaypointFindsRobotAndTrajectoryAnywhereInSelection(self):
        # PIT-P1384: the robot and the trajectory may be preceded by other selected objects
        self.select(self.box, self.robot, self.trajectory)
        FreeCADGui.runCommand("Robot_InsertWaypoint")
        self.assertEqual(len(self.trajectory.Trajectory.Waypoints), 1)

    def testInsertWaypointWithTrajectoryFirst(self):
        self.select(self.trajectory, self.box, self.robot)
        FreeCADGui.runCommand("Robot_InsertWaypoint")
        self.assertEqual(len(self.trajectory.Trajectory.Waypoints), 1)
