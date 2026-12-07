# SPDX-License-Identifier: LGPL-2.1-or-later

# ***************************************************************************
# *   Copyright (c) 2021 Chris Hennes <chennes@pioneerlibrarysystem.org>    *
# *                                                                         *
# *   This program is free software; you can redistribute it and/or modify  *
# *   it under the terms of the GNU General Public License (GPL)            *
# *   as published by the Free Software Foundation; either version 2 of     *
# *   the License, or (at your option) any later version.                   *
# *   for detail see the LICENCE text file.                                 *
# *                                                                         *
# *   FreeCAD is distributed in the hope that it will be useful,            *
# *   but WITHOUT ANY WARRANTY; without even the implied warranty of        *
# *   MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the         *
# *   GNU Library General Public License for more details.                  *
# *                                                                         *
# *   You should have received a copy of the GNU Library General Public     *
# *   License along with FreeCAD; if not, write to the Free Software        *
# *   Foundation, Inc., 59 Temple Place, Suite 330, Boston, MA  02111-1307  *
# *   USA                                                                   *
# ***************************************************************************/

import unittest
import FreeCAD

import os
import tempfile

from PySide import QtCore, QtGui, QtWidgets
import FreeCADGui

# ----------------------------------------------------------------------------------
# define the functions to test the FreeCAD Spreadsheet GUI
# ----------------------------------------------------------------------------------


class SpreadsheetGuiCases(unittest.TestCase):
    def setUp(self):
        self.doc = FreeCAD.newDocument()
        self.sheet = self.doc.addObject("Spreadsheet::Sheet", "Spreadsheet")
        self.view_provider = self.sheet.ViewObject

    def getTableView(self):
        return self.view_provider.getView()

    def tearDown(self):
        FreeCAD.closeDocument(self.doc.Name)

    def injectSimpleData(self):
        """A utility function to initialize a blank sheet with some known data"""
        self.sheet.clearAll()
        self.sheet.set("A1", "1")
        self.sheet.set("A2", "2")
        self.sheet.set("A3", "3")
        self.sheet.set("A4", "4")
        self.sheet.set("B1", "5")
        self.sheet.set("B2", "6")
        self.sheet.set("B3", "7")
        self.sheet.set("B4", "8")
        self.sheet.set("C1", "9")
        self.sheet.set("C2", "10")
        self.sheet.set("C3", "11")
        self.sheet.set("C4", "12")
        self.sheet.set("D1", "13")
        self.sheet.set("D2", "14")
        self.sheet.set("D3", "15")
        self.sheet.set("D4", "16")
        self.doc.recompute()

    def testCopySingleCell(self):
        self.injectSimpleData()
        self.view_provider.doubleClicked()
        view = self.getTableView()
        view.select("A1", QtCore.QItemSelectionModel.SelectCurrent)
        view.setCurrentIndex("A1")
        FreeCAD.Gui.runCommand("Std_Copy", 0)
        view.select("E5", QtCore.QItemSelectionModel.SelectCurrent)
        view.setCurrentIndex("E5")
        FreeCAD.Gui.runCommand("Std_Paste", 0)
        self.doc.recompute()
        self.assertEqual(self.sheet.get("A1"), self.sheet.get("E5"))

    def getTable(self):
        self.view_provider.doubleClicked()
        for widget in QtWidgets.QApplication.allWidgets():
            if widget.metaObject().className() == "SpreadsheetGui::SheetTableView":
                if widget.model().rowCount() > 0 and widget.window().isAncestorOf(widget):
                    return widget
        self.fail("no sheet table view")

    def selectCell(self, table, row, column):
        index = table.model().index(row, column)
        table.setCurrentIndex(index)
        table.selectionModel().select(index, QtCore.QItemSelectionModel.ClearAndSelect)

    def pump(self):
        loop = QtCore.QEventLoop()
        QtCore.QTimer.singleShot(50, loop.quit)
        loop.exec_()

    def testPasteDoesNotUseStaleCopyRange(self):
        # PIT-P1465: text copied elsewhere after a sheet copy is what gets pasted
        self.injectSimpleData()
        table = self.getTable()
        self.selectCell(table, 0, 0)
        QtCore.QMetaObject.invokeMethod(table, "copySelection")
        QtWidgets.QApplication.clipboard().setText("hello")
        self.selectCell(table, 4, 4)
        QtCore.QMetaObject.invokeMethod(table, "pasteClipboard")
        self.pump()
        self.assertEqual(self.sheet.get("E5"), "hello")

    def testPropertiesDialogDoesNotCreateEmptyCell(self):
        # PIT-P1467: only looking at the cell properties must not create the cell
        self.injectSimpleData()
        table = self.getTable()
        self.selectCell(table, 8, 7)
        action = [a for a in table.actions() if a.text().startswith("Properties")][0]

        seen = []

        def reject_dialog():
            dialog = QtWidgets.QApplication.activeModalWidget()
            if dialog is not None:
                seen.append(dialog)
                dialog.reject()

        timer = QtCore.QTimer()
        timer.setInterval(30)
        timer.timeout.connect(reject_dialog)
        timer.start()
        QtCore.QTimer.singleShot(5000, reject_dialog)
        try:
            action.trigger()
        finally:
            timer.stop()
        self.assertTrue(seen, "the properties dialog did not open")
        self.assertNotIn("H9", self.sheet.getUsedCells())

    def testOpenCsvUsesDelimiterPreference(self):
        # PIT-P1463: File > Open of a CSV honours the import/export delimiter preference
        import SpreadsheetGui

        params = FreeCAD.ParamGet("User parameter:BaseApp/Preferences/Mod/Spreadsheet")
        old = params.GetString("ImportExportDelimiter", "tab")
        self.addCleanup(params.SetString, "ImportExportDelimiter", old)
        params.SetString("ImportExportDelimiter", ";")
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "semi.csv")
            with open(path, "w") as f:
                f.write("a;b;c\n1;2;3\n")
            SpreadsheetGui.open(path)
            doc = FreeCAD.ActiveDocument
            self.addCleanup(FreeCAD.closeDocument, doc.Name)
            sheet = doc.Objects[0]
            self.assertEqual(sheet.get("B1"), "b")
            self.assertEqual(sheet.get("C2"), 3)
