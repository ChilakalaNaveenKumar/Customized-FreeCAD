# SPDX-License-Identifier: LGPL-2.1-or-later

import unittest

import FreeCAD as App
import Inspection  # noqa: F401
import Points

try:
    import FreeCADGui
except ImportError:
    FreeCADGui = None


@unittest.skipIf(FreeCADGui is None or FreeCADGui.getMainWindow() is None, "GUI not available")
class InspectionAgainstPointCloud(unittest.TestCase):
    # the distance calculation runs through Qt concurrency, which needs the application event loop

    def setUp(self):
        self.doc = App.newDocument("InspectionTest")

    def tearDown(self):
        App.closeDocument(self.doc.Name)

    def distances(self, actual, nominal, radius):
        act = self.doc.addObject("Points::Feature", "Actual")
        act.Points = Points.Points(actual)
        nom = self.doc.addObject("Points::Feature", "Nominal")
        nom.Points = Points.Points(nominal)
        insp = self.doc.addObject("Inspection::Feature", "Inspection")
        insp.Actual = act
        insp.Nominals = [nom]
        insp.SearchRadius = radius
        self.doc.recompute()
        return list(insp.Distances)

    def testNominalPointInANeighbouringCellIsFound(self):
        # PIT-P1196: the nominal search looks beyond the grid cell of the actual point
        nominal = [(float(i), float(j), 0.0) for i in range(0, 40, 2) for j in range(0, 40, 2)]
        actual = [(5.0, 5.0, 3.0)]
        result = self.distances(actual, nominal, 10.0)
        self.assertEqual(len(result), 1)
        self.assertAlmostEqual(result[0], (1.0 + 1.0 + 9.0) ** 0.5, delta=0.5)

    def testNominalPointFartherThanTheSearchRadiusIsNotUsed(self):
        # PIT-P1196: the search radius limits the search
        nominal = [(0.0, 0.0, 0.0), (100.0, 0.0, 0.0)]
        near = self.distances([(1.0, 0.0, 0.0)], nominal, 5.0)
        self.assertAlmostEqual(near[0], 1.0, places=3)
        far = self.distances([(50.0, 0.0, 0.0)], nominal, 5.0)
        self.assertGreater(abs(far[-1]), 1e3)

    def testDistancesSurviveCopyAndPaste(self):
        # PIT-P1195: values written inline by a forced XML export are read back
        import FreeCADGui
        from PySide import QtCore, QtWidgets

        act = self.doc.addObject("Points::Feature", "Actual")
        act.Points = Points.Points([(1.0, 0, 0), (2.0, 0, 0), (3.5, 0, 0)])
        nom = self.doc.addObject("Points::Feature", "Nominal")
        nom.Points = Points.Points([(0.0, 0, 0)])
        insp = self.doc.addObject("Inspection::Feature", "Inspection")
        insp.Actual = act
        insp.Nominals = [nom]
        insp.SearchRadius = 10.0
        self.doc.recompute()
        distances = list(insp.Distances)
        self.assertEqual(len(distances), 3)

        FreeCADGui.Selection.clearSelection()
        FreeCADGui.Selection.addSelection(insp)

        def accept_dialog():
            dialog = QtWidgets.QApplication.activeModalWidget()
            if dialog is not None:
                dialog.accept()  # the dialog offers the objects the copy depends on

        timer = QtCore.QTimer()
        timer.setInterval(50)
        timer.timeout.connect(accept_dialog)
        timer.start()
        QtCore.QTimer.singleShot(5000, accept_dialog)
        try:
            FreeCADGui.runCommand("Std_Copy")
        finally:
            timer.stop()
        FreeCADGui.runCommand("Std_Paste")
        loop = QtCore.QEventLoop()
        QtCore.QTimer.singleShot(200, loop.quit)
        loop.exec_()
        copies = [
            o for o in self.doc.Objects if o.TypeId == "Inspection::Feature" and o.Name != insp.Name
        ]
        self.assertEqual(len(copies), 1)
        self.assertEqual(
            [round(d, 4) for d in copies[0].Distances], [round(d, 4) for d in distances]
        )
