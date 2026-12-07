# SPDX-License-Identifier: LGPL-2.1-or-later

import unittest

import FreeCAD as App
import Part

try:
    import FreeCADGui as Gui
    from PySide import QtCore, QtWidgets
except ImportError:
    Gui = None


def _pump(ms=50):
    loop = QtCore.QEventLoop()
    QtCore.QTimer.singleShot(ms, loop.quit)
    loop.exec_()


@unittest.skipIf(Gui is None or Gui.getMainWindow() is None, "GUI not available")
class SurfaceGuiTest(unittest.TestCase):
    def setUp(self):
        Gui.activateWorkbench("SurfaceWorkbench")
        self.doc = App.newDocument("SurfaceGui")

    def tearDown(self):
        Gui.Control.closeDialog()
        Gui.ActiveDocument.resetEdit()
        _pump()
        App.closeDocument(self.doc.Name)

    def addLine(self, name, start, end):
        obj = self.doc.addObject("Part::Feature", name)
        obj.Shape = Part.makeLine(App.Vector(*start), App.Vector(*end))
        return obj

    def addSquare(self):
        sides = [
            ((0, 0, 0), (10, 0, 0)),
            ((10, 0, 0), (10, 10, 0)),
            ((10, 10, 0), (0, 10, 0)),
            ((0, 10, 0), (0, 0, 0)),
        ]
        return [self.addLine(f"Side{i}", a, b) for i, (a, b) in enumerate(sides)]

    def listWidgetItems(self):
        """Item count of the section list of the open task panel."""
        lists = Gui.getMainWindow().findChildren(QtWidgets.QListWidget)
        return [w.count() for w in lists if w.objectName() == "listSections"]

    def testSectionsPanelListsEachEdgeOnce(self):
        # PIT-P1427: the section list is cleared before it is refilled
        lines = [self.addLine(f"Line{i}", (i, 0, 0), (i, 5, 0)) for i in range(2)]
        sections = self.doc.addObject("Surface::Sections", "Sections")
        sections.NSections = [(line, "Edge1") for line in lines]
        self.doc.recompute()
        Gui.ActiveDocument.setEdit(sections.Name)
        _pump()
        self.assertTrue(Gui.Control.activeDialog())
        self.assertIn(2, self.listWidgetItems())
        Gui.Control.closeDialog()
        Gui.ActiveDocument.resetEdit()
        _pump()
        Gui.ActiveDocument.setEdit(sections.Name)
        _pump()
        self.assertIn(2, self.listWidgetItems())
        self.assertNotIn(4, self.listWidgetItems())

    def testGeomFillPanelSurvivesStaleEdgeName(self):
        # PIT-P1424: an edge name beyond the number of edges is ignored when highlighting
        sides = self.addSquare()
        fill = self.doc.addObject("Surface::GeomFillSurface", "Fill")
        fill.BoundaryList = [(s, "Edge1") for s in sides]
        self.doc.recompute()
        fill.BoundaryList = [(sides[0], "Edge1"), (sides[1], "Edge77"), (sides[2], "Edge1")]
        Gui.ActiveDocument.setEdit(fill.Name)
        _pump()
        self.assertTrue(Gui.Control.activeDialog())

    def testBlendCurvePanelWithoutEdges(self):
        # PIT-P1426: the panel of a feature with empty edge links does not dereference them
        blend = self.doc.addObject("Surface::FeatureBlendCurve", "Blend")
        Gui.ActiveDocument.setEdit(blend.Name)
        _pump()
        self.assertTrue(Gui.Control.activeDialog())
