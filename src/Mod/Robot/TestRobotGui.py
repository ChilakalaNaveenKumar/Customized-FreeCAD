# SPDX-License-Identifier: LGPL-2.1-or-later

import unittest

import FreeCAD

try:
    import FreeCADGui
    from PySide import QtCore, QtWidgets
    from pivy import coin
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
        # a native file dialog cannot be driven from the test
        dialogs = FreeCAD.ParamGet("User parameter:BaseApp/Preferences/Dialog")
        previous = dialogs.GetBool("DontUseNativeDialog", False)
        self.addCleanup(dialogs.SetBool, "DontUseNativeDialog", previous)
        dialogs.SetBool("DontUseNativeDialog", True)

    def tearDown(self):
        FreeCADGui.Control.closeDialog()
        FreeCADGui.Selection.clearSelection()
        FreeCAD.closeDocument(self.doc.Name)

    def pump(self):
        loop = QtCore.QEventLoop()
        QtCore.QTimer.singleShot(100, loop.quit)
        loop.exec_()

    def watcherSlider(self, enabled=True):
        # the task view updates its watchers a little later than the selection
        for _ in range(30):
            slider = [
                w
                for w in QtWidgets.QApplication.allWidgets()
                if isinstance(w, QtWidgets.QSlider)
                if w.objectName() == "horizontalSlider_Axis1"
            ][0]
            if enabled is None or slider.isEnabled() == enabled:
                return slider
            self.pump()
        return slider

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

    def testSliderDragIsOneUndoStep(self):
        # PIT-P1387: one drag of an axis slider in the task panel is one undo step
        # the axis panel shown by the selection watcher (an edit dialog would hide it)
        self.select(self.robot)
        slider = self.watcherSlider()
        before = self.robot.Axis1
        self.doc.clearUndos()
        for position in (slider.minimum(), slider.maximum()):
            slider.setSliderDown(True)
            slider.setSliderPosition(position)
            slider.setSliderDown(False)
        self.assertNotEqual(self.robot.Axis1, before)
        self.assertEqual(self.doc.UndoCount, 2)
        self.doc.undo()
        self.assertEqual(self.doc.UndoCount, 1)
        self.doc.undo()
        self.assertEqual(self.robot.Axis1, before)
        FreeCADGui.Control.closeDialog()

    def testAxisSliderWithoutRobotIsInert(self):
        # OUR-MSO-03: the selection watcher's panel kept the robot after deselection; its slider crashed
        def slider():
            return self.watcherSlider(enabled=None)

        def drag(position):
            s = slider()
            s.setSliderDown(True)
            s.setSliderPosition(position)
            s.setSliderDown(False)

        self.select(self.robot)
        self.assertTrue(self.watcherSlider().isEnabled())
        FreeCADGui.Selection.clearSelection()
        self.assertFalse(self.watcherSlider(enabled=False).isEnabled())
        before = self.robot.Axis1
        drag(slider().minimum() + 10)
        self.assertEqual(self.robot.Axis1, before)
        self.select(self.robot)
        self.watcherSlider()
        drag(slider().minimum() + 10)
        self.assertNotEqual(self.robot.Axis1, before)

    def testCreateRobotUsesFreeCADFileDialogs(self):
        # PIT-P1386: Robot_Create's file dialogs follow the FreeCAD dialog preference
        import os
        import tempfile

        folder = tempfile.mkdtemp()
        paths = [os.path.join(folder, "r.wrl"), os.path.join(folder, "r.csv")]
        for path in paths:
            open(path, "w").close()
        pending = list(paths)
        finished = []

        def answer():
            dialog = QtWidgets.QApplication.activeModalWidget()
            if isinstance(dialog, QtWidgets.QFileDialog) and dialog.isVisible() and pending:
                # the non-native dialog lists the folder asynchronously: accept once it holds the file
                dialog.selectFile(pending[0])
                if dialog.selectedFiles() == pending[:1]:
                    pending.pop(0)
                    dialog.accept()
            if pending and not finished:
                QtCore.QTimer.singleShot(100, answer)

        count = len(self.doc.Objects)
        QtCore.QTimer.singleShot(100, answer)
        FreeCADGui.runCommand("Robot_Create")
        finished.append(True)
        self.pump()
        self.assertEqual(pending, [])
        robots = self.doc.Objects[count:]
        self.assertEqual(len(robots), 1)
        self.assertEqual(os.path.basename(robots[0].RobotVrmlFile), "r.wrl")
        self.assertEqual(os.path.basename(robots[0].RobotKinematicFile), "r.csv")

    def pressTaskButton(self, role):
        for box in FreeCADGui.getMainWindow().findChildren(QtWidgets.QDialogButtonBox):
            button = box.button(role)
            if button is not None and button.isEnabled():
                button.click()
                self.pump()
                return True
        return False

    def testCompoundDialogCommitsOnOkAndAbortsOnCancel(self):
        # PIT-P1383: the edit dialogs open and close their transaction
        self.doc.clearUndos()
        count = len(self.doc.Objects)

        FreeCADGui.Selection.clearSelection()
        FreeCADGui.runCommand("Robot_TrajectoryCompound")
        self.pump()
        self.assertEqual(len(self.doc.Objects), count + 1)
        self.assertTrue(FreeCADGui.Control.activeDialog())
        self.assertTrue(self.pressTaskButton(QtWidgets.QDialogButtonBox.Cancel))
        self.assertFalse(FreeCADGui.Control.activeDialog())
        self.assertEqual(
            [o.Name for o in self.doc.Objects if o.Name not in ("Box", "Robot", "Trajectory")], []
        )
        self.assertEqual(self.doc.UndoCount, 0)

        FreeCADGui.Selection.clearSelection()
        FreeCADGui.runCommand("Robot_TrajectoryCompound")
        self.pump()
        self.select(self.trajectory)
        self.pump()
        self.assertTrue(self.pressTaskButton(QtWidgets.QDialogButtonBox.Ok))
        self.assertEqual(len(self.doc.Objects), count + 1)
        self.assertEqual(self.doc.UndoCount, 1)
        self.doc.undo()
        self.assertEqual(len(self.doc.Objects), count)

    def runWithModalRejected(self, command):
        """Run a command; every modal dialog it opens is cancelled. Returns the dialogs seen."""
        seen = []

        def reject_dialog():
            dialog = QtWidgets.QApplication.activeModalWidget()
            if dialog is not None:
                seen.append(dialog.metaObject().className())
                dialog.reject()

        timer = QtCore.QTimer()
        timer.setInterval(30)
        timer.timeout.connect(reject_dialog)
        timer.start()
        QtCore.QTimer.singleShot(8000, reject_dialog)
        try:
            FreeCADGui.runCommand(command)
        finally:
            timer.stop()
        return seen

    def testKukaExportFindsRobotAndTrajectoryBehindOtherObjects(self):
        # PIT-P1385: the export reads the robot and trajectory from anywhere in the selection
        self.select(self.box, self.robot, self.trajectory)
        self.pump()
        seen = self.runWithModalRejected("Robot_ExportKukaFull")
        self.assertTrue(seen, "no file dialog was opened")

    def testTrajectoryViewHasADrawStyleNode(self):
        # PIT-P1389: the trajectory lines are drawn with their own draw style
        search = coin.SoSearchAction()
        search.setType(coin.SoDrawStyle.getClassTypeId())
        search.setInterest(coin.SoSearchAction.ALL)
        search.apply(self.trajectory.ViewObject.RootNode)
        self.assertGreaterEqual(search.getPaths().getLength(), 1)

    def testDressUpWithoutSourceDoesNotCrash(self):
        # PIT-P1391: claiming the children of a dress-up object that has no source
        dress = self.doc.addObject("Robot::TrajectoryDressUpObject", "DressUp")
        self.doc.recompute()
        self.pump()
        self.assertIsNotNone(dress.ViewObject)
