# SPDX-License-Identifier: LGPL-2.1-or-later

import unittest

import FreeCAD as App
import Inspection  # noqa: F401
import Mesh
import Points


class InspectionHeadless(unittest.TestCase):
    def setUp(self):
        self.doc = App.newDocument("InspectionAppTest")

    def tearDown(self):
        App.closeDocument(self.doc.Name)

    def testRunsWithoutQtApplication(self):
        """FreeCADCmd has no Qt application; the threaded distance run used to hang (OUR-MSO-01)"""
        nom = self.doc.addObject("Mesh::Feature", "Nominal")
        nom.Mesh = Mesh.createBox(10, 10, 10)
        act = self.doc.addObject("Points::Feature", "Actual")
        act.Points = Points.Points([(0.0, 0.0, 7.0), (0.0, 0.0, 5.5), (20.0, 0.0, 0.0)])
        insp = self.doc.addObject("Inspection::Feature", "Inspection")
        insp.Actual = act
        insp.Nominals = [nom]
        insp.SearchRadius = 5.0
        self.doc.recompute()
        dist = list(insp.Distances)
        self.assertEqual(len(dist), 3)
        self.assertAlmostEqual(dist[0], 2.0, places=3)
        self.assertAlmostEqual(dist[1], 0.5, places=3)
        self.assertGreater(abs(dist[2]), 1e3)
