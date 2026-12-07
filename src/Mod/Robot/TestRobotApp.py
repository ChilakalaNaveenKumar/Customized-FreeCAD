# SPDX-License-Identifier: LGPL-2.1-or-later

import os
import re
import shutil
import tempfile
import unittest
import zipfile

import FreeCAD
import Robot
from FreeCAD import Placement, Rotation, Vector


def make_trajectory(count):
    trajectory = Robot.Trajectory()
    for i in range(count):
        waypoint = Robot.Waypoint(
            Placement(Vector(i * 100, 0, 0), Rotation()),
            name=f"P{i}",
            type="LIN",
            vel=100.0,
            cont=False,
            tool=0,
            base=0,
        )
        trajectory.insertWaypoints(waypoint)
    return trajectory


class TestRobotTrajectory(unittest.TestCase):
    def test_delete_last_removes_n_waypoints(self):
        trajectory = make_trajectory(5)
        self.assertAlmostEqual(trajectory.Length, 400.0)
        trajectory.deleteLast(1)
        self.assertEqual(len(trajectory.Waypoints), 4)
        # The path is regenerated for the remaining waypoints
        self.assertAlmostEqual(trajectory.Length, 300.0)

    def test_delete_last_more_than_available(self):
        trajectory = make_trajectory(2)
        trajectory.deleteLast(5)
        self.assertEqual(len(trajectory.Waypoints), 0)


class TestRobotSaveRestore(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def tcp_after_reload(self, rot_dir):
        doc = FreeCAD.newDocument("RobotRestore")
        # Move once so the stored Tcp property matches the pose
        doc.addObject("Robot::RobotObject", "Robot").Axis2 = 10
        doc.recompute()
        path = os.path.join(self.tmp, f"robot{rot_dir}.FCStd")
        doc.saveAs(path)
        FreeCAD.closeDocument(doc.Name)

        # Change the stored rotation direction of the first axis
        edited = os.path.join(self.tmp, f"edited{rot_dir}.FCStd")
        with zipfile.ZipFile(path) as src, zipfile.ZipFile(edited, "w") as dst:
            for item in src.namelist():
                data = src.read(item)
                if item == "Document.xml":
                    xml = data.decode()
                    xml = re.sub(r'rotDir="-?1\.0+"', f'rotDir="{rot_dir}.0"', xml, count=1)
                    data = xml.encode()
                dst.writestr(item, data)

        doc = FreeCAD.openDocument(edited)
        robot = doc.getObject("Robot")
        robot.Axis1 = 30
        doc.recompute()
        tcp = robot.Tcp.Base
        FreeCAD.closeDocument(doc.Name)
        return tcp

    def test_rot_dir_is_restored(self):
        default_tcp = self.tcp_after_reload(-1)
        flipped_tcp = self.tcp_after_reload(1)
        self.assertGreater((default_tcp - flipped_tcp).Length, 1.0)


class TestEdge2Trac(unittest.TestCase):
    def test_zero_segment_value_does_not_hang(self):
        import Part

        doc = FreeCAD.newDocument("Edge2Trac")
        circle = doc.addObject("Part::Feature", "Circle")
        circle.Shape = Part.makeCircle(10)
        trac = doc.addObject("Robot::Edge2TracObject", "Edge2Trac")
        trac.Source = (circle, ["Edge1"])
        trac.SegValue = 0
        doc.recompute()
        self.assertGreaterEqual(len(trac.Trajectory.Waypoints), 1)
        FreeCAD.closeDocument(doc.Name)


class TestRobotUnreachableTcp(unittest.TestCase):
    def setUp(self):
        self.doc = FreeCAD.newDocument("RobotTcp")
        self.robot = self.doc.addObject("Robot::RobotObject", "Robot")
        self.doc.recompute()

    def tearDown(self):
        FreeCAD.closeDocument(self.doc.Name)

    def test_unreachable_tcp_sets_error_and_keeps_axes(self):
        axes = [self.robot.Axis1, self.robot.Axis2, self.robot.Axis3]
        self.robot.Tcp = Placement(Vector(1e5, 0, 0), Rotation())
        self.assertEqual(self.robot.Error, "Can not reach Tcp")
        self.assertEqual([self.robot.Axis1, self.robot.Axis2, self.robot.Axis3], axes)
        # the stored Tcp is the pose of the unchanged axes
        self.assertLess(self.robot.Tcp.Base.x, 1e4)

    def test_reachable_tcp_clears_error(self):
        self.robot.Tcp = Placement(Vector(1e5, 0, 0), Rotation())
        reachable = Robot.Robot6Axis().Tcp
        self.robot.Tcp = reachable
        self.assertEqual(self.robot.Error, "")

    def test_matrix_tcp_that_cannot_be_reached_raises(self):
        arm = Robot.Robot6Axis()
        far = Placement(Vector(1e5, 0, 0), Rotation()).toMatrix()
        with self.assertRaises(RuntimeError):
            arm.Tcp = far


class TestRobotUnimplementedExports(unittest.TestCase):
    # calls that would write a file but are not implemented must not succeed silently (PIT-P1371, PIT-P1367)
    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_simulate_to_file_raises(self):
        path = os.path.join(self.tmp, "sim.txt")
        with self.assertRaises(NotImplementedError):
            Robot.simulateToFile(Robot.Robot6Axis(), make_trajectory(3), 0.1, path)
        self.assertFalse(os.path.exists(path))

    def test_kuka_export_full_reports_failure(self):
        import KukaExporter

        path = os.path.join(self.tmp, "full.src")
        self.assertIs(KukaExporter.ExportFullSub(None, make_trajectory(3), path), False)
        self.assertFalse(os.path.exists(path))
