# SPDX-License-Identifier: LGPL-2.1-or-later

import unittest

import FreeCAD

try:
    import FreeCADGui
except ImportError:
    FreeCADGui = None


@unittest.skipIf(FreeCADGui is None or FreeCADGui.getMainWindow() is None, "GUI not available")
class TestAddSCADTask(unittest.TestCase):
    def setUp(self):
        self.doc = FreeCAD.newDocument("AddSCAD")

    def tearDown(self):
        FreeCAD.closeDocument(self.doc.Name)

    def testRefreshRemovesOnlyTheObjectsOfTheLastAdd(self):
        # PIT-P1331: refreshing an added element must not wipe the rest of the document
        from OpenSCADCommands import AddSCADTask

        keep = self.doc.addObject("Part::Box", "Keep")
        added = self.doc.addObject("Part::Box", "Added")
        task = AddSCADTask()
        task.added_names = [added.Name]
        calls = []
        task.addelement = lambda: calls.append("added again")
        task.refreshelement()
        self.assertIsNone(self.doc.getObject("Added"))
        self.assertIsNotNone(self.doc.getObject(keep.Name))
        self.assertEqual(calls, ["added again"])
