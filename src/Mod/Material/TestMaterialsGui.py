# SPDX-License-Identifier: LGPL-2.1-or-later

#**************************************************************************
#   Copyright (c) 2023 David Carter <dcarter@davidcarter.ca>              *
#                                                                         *
#   This file is part of the FreeCAD CAx development system.              *
#                                                                         *
#   This program is free software; you can redistribute it and/or modify  *
#   it under the terms of the GNU Lesser General Public License (LGPL)    *
#   as published by the Free Software Foundation; either version 2 of     *
#   the License, or (at your option) any later version.                   *
#   for detail see the LICENCE text file.                                 *
#                                                                         *
#   FreeCAD is distributed in the hope that it will be useful,            *
#   but WITHOUT ANY WARRANTY; without even the implied warranty of        *
#   MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the         *
#   GNU Library General Public License for more details.                  *
#                                                                         *
#   You should have received a copy of the GNU Library General Public     *
#   License along with FreeCAD; if not, write to the Free Software        *
#   Foundation, Inc., 59 Temple Place, Suite 330, Boston, MA  02111-1307  *
#   USA                                                                   *
#**************************************************************************

from materialtests.TestMaterialDocument import DocumentTestCases


import unittest

import FreeCAD
import FreeCADGui
from PySide import QtCore, QtWidgets

ALUMINUM_UUID = "3c6d0407-66b3-48ea-a2e8-ee843edf0311"


def _pump(ms=50):
    loop = QtCore.QEventLoop()
    QtCore.QTimer.singleShot(ms, loop.quit)
    loop.exec_()


def _material_tree(_name):
    for widget in QtWidgets.QApplication.allWidgets():
        if widget.metaObject().className() == "MatGui::MaterialTreeWidget":
            return widget
    raise AssertionError("no material tree widget")


def _select_material(tree_widget, name):
    view = tree_widget.findChildren(QtWidgets.QTreeView)[0]
    model = view.model()

    def walk(parent):
        for row in range(model.rowCount(parent)):
            index = model.index(row, 0, parent)
            yield index
            yield from walk(index)

    for index in walk(QtCore.QModelIndex()):
        if model.data(index) == name and model.rowCount(index) == 0:
            view.setCurrentIndex(index)
            _pump()
            return
    raise AssertionError(f"material {name} not in the tree")


class MaterialDialogGuiCases(unittest.TestCase):
    def setUp(self):
        FreeCADGui.activateWorkbench("PartWorkbench")
        self.doc = FreeCAD.newDocument("MaterialGui")

    def tearDown(self):
        FreeCADGui.Control.closeDialog()
        _pump()
        FreeCAD.closeDocument(self.doc.Name)

    def openDialog(self, command, *objects):
        FreeCADGui.Selection.clearSelection()
        for obj in objects:
            FreeCADGui.Selection.addSelection(obj)
        _pump()
        FreeCADGui.runCommand(command)
        _pump()

    def testMaterialOfAMeshChangesItsAppearance(self):
        # GH-23372: meshes have no ShapeMaterial, so the appearance is set instead
        import Mesh

        mesh = self.doc.addObject("Mesh::Feature", "Mesh")
        mesh.Mesh = Mesh.createBox(5, 5, 5)
        self.doc.recompute()
        before = tuple(mesh.ViewObject.ShapeAppearance[0].DiffuseColor)
        self.openDialog("Std_SetMaterial", mesh)
        _select_material(_material_tree("widgetMaterial"), "Copper-Generic")
        after = tuple(mesh.ViewObject.ShapeAppearance[0].DiffuseColor)
        self.assertNotEqual(after, before)
        self.assertAlmostEqual(after[0], 0.5, places=3)

    def testShowingTheDisplayPropertiesKeepsACustomColour(self):
        # PIT-P1247, GH-12415: opening the dialog must not write a material back
        box = self.doc.addObject("Part::Box", "Box")
        self.doc.recompute()
        material = box.ViewObject.ShapeAppearance[0]
        material.DiffuseColor = (1.0, 0.0, 0.0, 1.0)
        box.ViewObject.ShapeAppearance = (material,)
        before = tuple(box.ViewObject.ShapeAppearance[0].DiffuseColor)
        self.assertEqual(before[:3], (1.0, 0.0, 0.0))
        self.openDialog("Std_SetAppearance", box)
        # a later property change must not reset the colour either
        box.ViewObject.Transparency = 20
        _pump()
        self.assertEqual(tuple(box.ViewObject.ShapeAppearance[0].DiffuseColor)[:3], before[:3])
