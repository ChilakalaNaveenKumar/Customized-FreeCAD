# SPDX-License-Identifier: LGPL-2.1-or-later

import unittest

try:
    import FreeCADGui
except ImportError:
    FreeCADGui = None

try:
    import Plot
except ImportError:
    Plot = None


@unittest.skipIf(
    FreeCADGui is None or FreeCADGui.getMainWindow() is None or Plot is None,
    "GUI or matplotlib not available",
)
class TestPlotGui(unittest.TestCase):
    def tearDown(self):
        Plot.closePlot()

    def testRemoveSerieRemovesTheLineFromTheAxes(self):
        # PIT-P0822: Line2D.remove() instead of editing the read-only axes.lines
        Plot.figure("remove serie")
        Plot.plot([1, 2, 3], [1, 4, 9], "first")
        Plot.plot([1, 2, 3], [2, 3, 4], "second")
        axes = Plot.axes()
        self.assertEqual(len(axes.lines), 2)
        Plot.removeSerie(0)
        self.assertEqual(len(axes.lines), 1)
        self.assertEqual(len(Plot.series()), 1)
