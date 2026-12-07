# SPDX-License-Identifier: LGPL-2.1-or-later

# test script for DrawViewDetail
# creates a page, a view and a detail view


import FreeCAD
import unittest
from .TechDrawTestUtilities import createPageWithSVGTemplate
from PySide import QtCore

class DrawViewDetailTest(unittest.TestCase):
    def setUp(self):
        """Creates a page"""
        FreeCAD.newDocument("TDDetail")
        FreeCAD.setActiveDocument("TDDetail")
        FreeCAD.ActiveDocument = FreeCAD.getDocument("TDDetail")

        FreeCAD.ActiveDocument.addObject("Part::Box", "Box")

        self.page = createPageWithSVGTemplate()
        self.page.Scale = 5.0
        # page.ViewObject.show()    # unit tests run in console mode
        print("DrawViewDetail test: page created")

        self.view = FreeCAD.ActiveDocument.addObject("TechDraw::DrawViewPart", "View")
        self.page.addView(self.view)
        FreeCAD.ActiveDocument.View.Source = [FreeCAD.ActiveDocument.Box]
        FreeCAD.ActiveDocument.recompute()

        #wait for threads to complete before checking result
        loop = QtCore.QEventLoop()

        timer = QtCore.QTimer()
        timer.setSingleShot(True)
        timer.timeout.connect(loop.quit)

        timer.start(2000)   #2 second delay
        loop.exec_()
        print("DrawViewDetail test: view created")

    def tearDown(self):
        print("DrawViewDetail test finished")
        FreeCAD.closeDocument("TDDetail")

    def testMakeDrawViewDetail(self):
        """Tests if a view can be added to page"""
        print("testing DrawViewDetail")

        detail = FreeCAD.ActiveDocument.addObject(
            "TechDraw::DrawViewDetail", "Detail"
        )
        detail.BaseView = self.view
        detail.Direction = self.view.Direction
        detail.XDirection = self.view.XDirection
        self.page.addView(detail)
        FreeCAD.ActiveDocument.recompute()
        print("DrawViewDetail test: Detail created")

        #wait for threads to complete before checking result
        loop = QtCore.QEventLoop()

        timer = QtCore.QTimer()
        timer.setSingleShot(True)
        timer.timeout.connect(loop.quit)

        timer.start(2000)   #2 second delay
        loop.exec_()

        edges = detail.getVisibleEdges()

        self.assertEqual(len(edges), 4, "DrawViewDetail has wrong number of edges")
        self.assertTrue("Up-to-date" in detail.State, "DrawViewDetail is not Up-to-date")

    def testDeleteBaseWhileDetailRuns(self):
        """Removing the base view while the detail is still cut in its thread does not crash"""
        import Part

        doc = FreeCAD.ActiveDocument
        boxes = [
            Part.makeBox(1, 1, 1, FreeCAD.Vector((i % 40) * 1.5, (i // 40) * 1.5, 0))
            for i in range(1600)
        ]
        src = doc.addObject("Part::Feature", "ManyBoxes")
        src.Shape = Part.makeCompound(boxes)
        for undo in (False, True):
            doc.openTransaction("detail")
            base = doc.addObject("TechDraw::DrawViewPart", "Base")
            self.page.addView(base)
            base.Source = [src]
            doc.recompute()
            detail = doc.addObject("TechDraw::DrawViewDetail", "Detail")
            detail.BaseView = base
            detail.AnchorPoint = FreeCAD.Vector(10, 10, 0)
            detail.Radius = 40
            self.page.addView(detail)
            doc.recompute()
            self.assertTrue(detail.isDerivedFrom("TechDraw::DrawViewDetail"))
            if undo:
                doc.abortTransaction()
            else:
                doc.removeObject(base.Name)
                doc.commitTransaction()
            loop = QtCore.QEventLoop()
            QtCore.QTimer.singleShot(4000, loop.quit)
            loop.exec()
        self.assertIsNone(doc.getObject("Base"))

if __name__ == "__main__":
    unittest.main()
