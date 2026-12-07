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
