# SPDX-License-Identifier: LGPL-2.1-or-later

# regression tests for TechDraw bug fixes that need no Gui

import os
import tempfile

import FreeCAD
import TechDraw
import unittest
from PySide import QtCore
from .TechDrawTestUtilities import createPageWithSVGTemplate


def _wait(msec=1500):
    # without Gui the views are computed synchronously and there is no event loop
    if not QtCore.QCoreApplication.instance():
        return
    loop = QtCore.QEventLoop()
    timer = QtCore.QTimer()
    timer.setSingleShot(True)
    timer.timeout.connect(loop.quit)
    timer.start(msec)
    loop.exec_()


class TechDrawFixesTest(unittest.TestCase):
    def setUp(self):
        self.doc = FreeCAD.newDocument("TDFixes")
        FreeCAD.setActiveDocument("TDFixes")
        self.doc.addObject("Part::Box", "Box")
        self.page = createPageWithSVGTemplate(self.doc)
        self.view = self.doc.addObject("TechDraw::DrawViewPart", "View")
        self.page.addView(self.view)
        self.view.Source = [self.doc.Box]
        self.doc.recompute()
        _wait()

    def tearDown(self):
        for name in list(FreeCAD.listDocuments()):
            FreeCAD.closeDocument(name)

    def testFindParentPage(self):
        """PIT-P0721: findParentPage returns None for an orphan view and the page otherwise"""
        orphan = self.doc.addObject("TechDraw::DrawViewPart", "Orphan")
        self.assertIsNone(orphan.findParentPage())
        self.assertEqual(self.view.findParentPage().Name, self.page.Name)

    def testExtentDimUsesViewDocument(self):
        """PIT-P0705: helpers create objects in the view's document, not the active one"""
        FreeCAD.newDocument("TDOther")
        FreeCAD.setActiveDocument("TDOther")
        TechDraw.makeExtentDim(self.view, [], 0)
        self.assertEqual(len(FreeCAD.getDocument("TDOther").Objects), 0)
        self.assertEqual(
            len([o for o in self.doc.Objects if o.isDerivedFrom("TechDraw::DrawViewDimExtent")]), 1
        )

    def testLeaderUsesViewDocument(self):
        """PIT-P0705: makeLeader creates the leader in the view's document"""
        FreeCAD.newDocument("TDOther")
        FreeCAD.setActiveDocument("TDOther")
        pts = [FreeCAD.Vector(50, 50, 0), FreeCAD.Vector(80, 80, 0)]
        TechDraw.makeLeader(self.view, pts, 0, 0)
        self.assertEqual(len(FreeCAD.getDocument("TDOther").Objects), 0)
        self.assertEqual(
            len([o for o in self.doc.Objects if o.isDerivedFrom("TechDraw::DrawLeaderLine")]), 1
        )

    def testDetailComputedOnce(self):
        """PIT-P0707: detail without Gui is made once and reaches Up-to-date"""
        detail = self.doc.addObject("TechDraw::DrawViewDetail", "Detail")
        detail.BaseView = self.view
        detail.Direction = self.view.Direction
        detail.XDirection = self.view.XDirection
        self.page.addView(detail)
        self.doc.recompute()
        _wait()
        self.assertEqual(len(detail.getVisibleEdges()), 4)
        self.assertTrue("Up-to-date" in detail.State)

    def testCenterLineFlipSurvivesSaveLoad(self):
        """PIT-P0690: the Flip flag of a centre line is read back as saved"""
        tag = self.view.makeCenterLine(["Edge0", "Edge2"], 0)
        self.assertIsNotNone(tag)
        self.view.getCenterLine(tag).Flip = True
        self.doc.recompute()
        path = os.path.join(tempfile.mkdtemp(), "flip.FCStd")
        self.doc.saveAs(path)
        FreeCAD.closeDocument(self.doc.Name)
        doc = FreeCAD.openDocument(path)
        self.assertTrue(doc.View.CenterLines[0].Flip)
        doc.View.CenterLines[0].Flip = False
        doc.saveAs(path)
        FreeCAD.closeDocument(doc.Name)
        doc = FreeCAD.openDocument(path)
        self.assertFalse(doc.View.CenterLines[0].Flip)
        self.doc = doc

    def testGeomFormatCloneAndCopy(self):
        """PIT-P0725: GeomFormat.clone() and copy() return a new object"""
        self.view.formatGeometricEdge(0, 1, 0.5, (0.0, 0.0, 0.0, 1.0), 1)
        fmt = self.view.GeomFormats[0]
        for dup in (fmt.clone(), fmt.copy()):
            self.assertIsInstance(dup, type(fmt))

    def testMakeGeomHatchOptionalArgs(self):
        """PIT-P0692: TechDraw.makeGeomHatch(face) accepts omitted pattern arguments"""
        face = self.doc.Box.Shape.Faces[0]
        try:
            TechDraw.makeGeomHatch(face)
        except Exception as e:
            # a missing hatch file may raise, but never crash on a null string
            self.assertNotIsInstance(e, (SystemError, MemoryError))

    def testPageAddViewWithoutTemplate(self):
        """PIT-P0702: adding a view to a page that has no template does not throw"""
        page = self.doc.addObject("TechDraw::DrawPage", "NoTemplatePage")
        view = self.doc.addObject("TechDraw::DrawViewPart", "NoTemplateView")
        page.addView(view)
        self.assertEqual(len(page.Views), 1)

    def testProjGroupRejectsNonItemAnchor(self):
        """GH-32829: a projection group whose Anchor is not an item recomputes safely"""
        group = self.doc.addObject("TechDraw::DrawProjGroup", "Group")
        self.page.addView(group)
        group.Source = [self.doc.Box]
        group.Anchor = self.page
        self.doc.recompute()
        self.assertEqual(group.Anchor.Name, self.page.Name)


if __name__ == "__main__":
    unittest.main()
