# SPDX-License-Identifier: LGPL-2.1-or-later

import unittest

import FreeCAD as App
import Part

try:
    import FreeCADGui as Gui
except ImportError:
    Gui = None


@unittest.skipIf(Gui is None or Gui.getMainWindow() is None, "GUI not available")
class ShowGuiTest(unittest.TestCase):
    def setUp(self):
        self.doc = App.newDocument("ShowGui")
        self.box = self.doc.addObject("Part::Box", "Box")
        self.doc.recompute()

    def tearDown(self):
        App.closeDocument(self.doc.Name)

    def clipNode(self, obj):
        from Show.SceneDetails.ObjectClipPlane import getClipPlaneNode

        return getClipPlaneNode(obj.ViewObject, make_if_missing=False)

    def testObjectClipPlaneHelper(self):
        # PIT-P1403, PIT-P1404: the module level helper and the node lookup work
        from Show.SceneDetails.ObjectClipPlane import clipPlane

        tv = clipPlane(self.box, True, App.Placement(), 0.0)
        node = self.clipNode(self.box)
        self.assertIsNotNone(node)
        self.assertTrue(node.on.getValue())
        tv.restore()
        self.assertFalse(self.clipNode(self.box).on.getValue())

    def testRestoreDetailRestoresOneDetail(self):
        # PIT-P1402: restoreDetail calls the existing _restoreDetail
        from Show import TempoVis
        from Show.SceneDetails.VProperty import VProperty

        tv = TempoVis(self.doc)
        detail = VProperty(self.box, "Visibility", False)
        tv.modify(detail)
        self.assertFalse(self.box.ViewObject.Visibility)
        tv.restoreDetail(detail)
        self.assertTrue(self.box.ViewObject.Visibility)
        tv.forget()

    def testStackKeepsDocument(self):
        # PIT-P1404: TVStack remembers the document it belongs to
        from Show.TVStack import TVStack

        self.assertIs(TVStack(self.doc).document, self.doc)
