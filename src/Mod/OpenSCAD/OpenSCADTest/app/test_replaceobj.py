# SPDX-License-Identifier: LGPL-2.1-or-later
# SPDX-FileCopyrightText: 2026 FreeCAD project contributors
# SPDX-FileNotice: Part of the FreeCAD project.

################################################################################
#                                                                              #
#   FreeCAD is free software: you can redistribute it and/or modify            #
#   it under the terms of the GNU Lesser General Public License as             #
#   published by the Free Software Foundation, either version 2.1              #
#   of the License, or (at your option) any later version.                     #
#                                                                              #
#   FreeCAD is distributed in the hope that it will be useful,                 #
#   but WITHOUT ANY WARRANTY; without even the implied warranty                #
#   of MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.                    #
#   See the GNU Lesser General Public License for more details.                #
#                                                                              #
#   You should have received a copy of the GNU Lesser General Public           #
#   License along with FreeCAD. If not, see https://www.gnu.org/licenses       #
#                                                                              #
################################################################################

import unittest

import FreeCAD
import replaceobj


class TestReplaceObject(unittest.TestCase):

    def setUp(self):
        self.doc = FreeCAD.newDocument("ReplaceObjectTest")
        self.doc.UndoMode = 1
        self.box = self.doc.addObject("Part::Box", "Box")
        self.cylinder = self.doc.addObject("Part::Cylinder", "Cylinder")
        self.cone = self.doc.addObject("Part::Cone", "Cone")
        self.fusion = self.doc.addObject("Part::MultiFuse", "Fusion")
        self.fusion.Shapes = [self.box, self.cylinder]
        self.doc.recompute()

    def tearDown(self):
        FreeCAD.closeDocument(self.doc.Name)

    def test_replace_is_one_undoable_step(self):
        replaceobj.replaceobjfromselection([self.box, self.cone, self.fusion])
        self.assertEqual(self.fusion.Shapes, [self.cone, self.cylinder])
        self.assertIn("Replace object", self.doc.UndoNames)

        self.doc.undo()
        self.assertEqual(self.fusion.Shapes, [self.box, self.cylinder])
        self.assertIsNotNone(self.doc.getObject("Cone"))
