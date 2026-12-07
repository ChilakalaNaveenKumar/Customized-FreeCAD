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


class MaterialEditorGuiCases(unittest.TestCase):
    def setUp(self):
        FreeCADGui.activateWorkbench("MaterialWorkbench")
        self.doc = FreeCAD.newDocument("MaterialEditorGui")
        FreeCADGui.runCommand("Material_Edit")
        _pump(100)
        self.editor = [
            w
            for w in QtWidgets.QApplication.allWidgets()
            if w.metaObject().className() == "MatGui::MaterialsEditor"
        ][0]

    def tearDown(self):
        self.editor.close()
        _pump()
        FreeCAD.closeDocument(self.doc.Name)

    def walk(self, model, parent=QtCore.QModelIndex()):
        for row in range(model.rowCount(parent)):
            index = model.index(row, 0, parent)
            yield index
            yield from self.walk(model, index)

    def selectMaterial(self, name):
        tree = self.editor.findChild(QtWidgets.QTreeView, "treeMaterials")
        model = tree.model()
        index = [i for i in self.walk(model) if model.data(i) == name and model.rowCount(i) == 0][0]
        tree.setCurrentIndex(index)
        _pump(100)

    def editPhysicalValue(self, property_name):
        tree = self.editor.findChild(QtWidgets.QTreeView, "treePhysicalProperties")
        tree.expandAll()
        model = tree.model()
        index = [
            model.index(i.row(), 1, i.parent())
            for i in self.walk(model)
            if model.data(i) == property_name
        ][0]
        tree.setCurrentIndex(index)
        tree.edit(index)
        _pump(100)
        spin_boxes = [
            w
            for w in tree.viewport().findChildren(QtWidgets.QWidget)
            if "SpinBox" in w.metaObject().className()
        ]
        tree.closePersistentEditor(index)
        return spin_boxes

    def testNumberEditorsAcceptZeroAndNegativeValues(self):
        # PIT-P1249: the lower limit is the lowest double, not the smallest positive one
        self.selectMaterial("Steel-Generic")
        for name in ("ChipThicknessExponent", "SurfaceSpeedCarbide"):
            with self.subTest(property=name):
                boxes = self.editPhysicalValue(name)
                self.assertTrue(boxes, f"no editor for {name}")
                for box in boxes:
                    self.assertLess(box.property("minimum"), -1e300)

    def testDoubleClickOnAFolderDoesNotAcceptTheModelDialog(self):
        # PIT-P1259: folders leave OK disabled, so a double click must not close the dialog
        self.selectMaterial("Steel-Generic")
        self.editor.findChild(QtWidgets.QTabWidget, "tabWidget").setCurrentIndex(1)
        results = []

        def drive():
            dialog = QtWidgets.QApplication.activeModalWidget()
            if dialog is None or results:
                return
            view = dialog.findChildren(QtWidgets.QTreeView)[0]
            folder = view.model().index(0, 0)
            view.setCurrentIndex(folder)
            ok_enabled = [
                b.isEnabled()
                for b in dialog.findChildren(QtWidgets.QDialogButtonBox)[0].buttons()
                if b.text().replace("&", "") == "OK"
            ]
            view.doubleClicked.emit(folder)
            _pump(50)
            results.append((ok_enabled, dialog.isVisible()))
            dialog.reject()

        timer = QtCore.QTimer()
        timer.setInterval(50)
        timer.timeout.connect(drive)
        timer.start()
        QtCore.QTimer.singleShot(6000, lambda: QtWidgets.QApplication.activeModalWidget() and QtWidgets.QApplication.activeModalWidget().reject())
        try:
            self.editor.findChild(QtWidgets.QPushButton, "buttonPhysicalAdd").click()
        finally:
            timer.stop()
        self.assertTrue(results, "the model dialog did not open")
        ok_enabled, still_open = results[0]
        self.assertEqual(ok_enabled, [False])
        self.assertTrue(still_open)


class MaterialTransparencyGuiCases(unittest.TestCase):
    def setUp(self):
        FreeCADGui.activateWorkbench("PartWorkbench")
        self.doc = FreeCAD.newDocument("MaterialTransparency")
        self.box = self.doc.addObject("Part::Box", "Box")
        self.doc.recompute()

    def tearDown(self):
        FreeCAD.closeDocument(self.doc.Name)

    def percentAfterApplying(self, value):
        import Materials

        material = Materials.Material()
        material.addAppearanceModel("f006c7e4-35b7-43d5-bbf9-c5d572309e6e")
        material.setAppearanceValue("Transparency", value)
        self.box.ShapeMaterial = material
        return self.box.ViewObject.Transparency

    def testTransparencyOfACardStaysInRange(self):
        # GH-21271: a card that wrote 80 instead of 0.8 showed 8000 percent
        self.assertEqual(self.percentAfterApplying("0.25"), 25)
        self.assertEqual(self.percentAfterApplying("80"), 80)
        self.assertEqual(self.percentAfterApplying("-3"), 0)
        self.assertEqual(self.percentAfterApplying("150"), 100)


class MaterialPreferencePageCases(unittest.TestCase):
    def testExpandedMaterialTreeDoesNotAddASecondScrollBar(self):
        # GH-15696: the expanded tree had a fixed 500 px minimum, so the page scrolled as well
        found = {}

        def inspect():
            dialog = QtWidgets.QApplication.activeModalWidget()
            if dialog is None:
                return
            try:
                trees = [
                    w
                    for w in dialog.findChildren(QtWidgets.QWidget)
                    if w.metaObject().className().endswith("MaterialTreeWidget") and w.isVisible()
                ]
                view = trees[0].findChild(QtWidgets.QTreeView)
                if not view.isVisible():
                    [b for b in trees[0].findChildren(QtWidgets.QPushButton) if b.isVisible()][
                        0
                    ].click()
                dialog.resize(900, 600)
                _pump(200)
                page = view.parentWidget()
                while page is not None and not isinstance(page, QtWidgets.QScrollArea):
                    page = page.parentWidget()
                found["tree visible"] = view.isVisible()
                found["page scroll"] = page.verticalScrollBar().maximum()
                found["tree height"] = view.height()
            finally:
                dialog.reject()

        QtCore.QTimer.singleShot(1000, inspect)
        FreeCADGui.showPreferences("Material", 1)
        self.assertTrue(found.get("tree visible"), found)
        self.assertEqual(found["page scroll"], 0, found)
        self.assertGreaterEqual(found["tree height"], 150, found)
