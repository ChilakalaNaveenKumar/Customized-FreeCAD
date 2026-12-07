# SPDX-License-Identifier: LGPL-2.1-or-later

# ***************************************************************************
# *   Copyright (c) 2013 Yorik van Havre <yorik@uncreated.net>              *
# *   Copyright (c) 2019 Eliud Cabrera Castillo <e.cabrera-castillo@tum.de> *
# *   Copyright (c) 2025 FreeCAD Project Association                        *
# *                                                                         *
# *   This file is part of the FreeCAD CAx development system.              *
# *                                                                         *
# *   This program is free software; you can redistribute it and/or modify  *
# *   it under the terms of the GNU Lesser General Public License (LGPL)    *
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
# *                                                                         *
# ***************************************************************************

"""Unit tests for the Draft Workbench, GUI import tests."""

## @package test_import_gui
# \ingroup drafttests
# \brief Unit tests for the Draft Workbench, GUI import tests.

## \addtogroup drafttests
# @{

import os
import tempfile

import FreeCAD as App
import FreeCADGui as Gui
from drafttests import auxiliary as aux
from drafttests import test_base


class DraftGuiImport(test_base.DraftTestCaseNoDoc):
    """Import the Draft graphical modules."""

    def test_import_gui_draftgui(self):
        """Import Draft TaskView GUI tools."""
        module = "DraftGui"
        imported = aux.import_test(module)
        self.assertTrue(imported, "Problem importing '{}'".format(module))

    def test_import_gui_draft_snap(self):
        """Import Draft snapping."""
        module = "draftguitools.gui_snapper"
        imported = aux.import_test(module)
        self.assertTrue(imported, "Problem importing '{}'".format(module))

    def test_import_gui_draft_tools(self):
        """Import Draft graphical commands."""
        module = "DraftTools"
        imported = aux.import_test(module)
        self.assertTrue(imported, "Problem importing '{}'".format(module))

    def test_import_gui_draft_trackers(self):
        """Import Draft tracker utilities."""
        module = "draftguitools.gui_trackers"
        imported = aux.import_test(module)
        self.assertTrue(imported, "Problem importing '{}'".format(module))


class DraftGuiRegressions(test_base.DraftTestCaseNoDoc):
    """GUI behaviour of the import and the Draft tray."""

    def test_svg_text_is_shown_in_world_size(self):
        """Imported SVG texts use the World display mode, their size is in document units."""
        import importSVG

        svg = (
            '<svg xmlns="http://www.w3.org/2000/svg" width="100mm" height="100mm">'
            '<text x="10" y="20" font-size="5">Hello</text></svg>'
        )
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "text.svg")
            with open(path, "w", encoding="utf-8") as f:
                f.write(svg)
            doc = importSVG.open(path)
        try:
            texts = [o for o in doc.Objects if o.TypeId == "App::Annotation"]
            self.assertTrue(texts)
            self.assertEqual(texts[0].ViewObject.DisplayMode, "World")
        finally:
            App.closeDocument(doc.Name)

    def test_autogroup_follows_the_active_document(self):
        """The tray shows the autogroup of the active document, not of the previous one."""
        doc_a = App.newDocument("AutogroupA")
        doc_b = App.newDocument("AutogroupB")
        try:
            layer = doc_a.addObject("App::DocumentObjectGroup", "Group")
            App.setActiveDocument(doc_a.Name)
            Gui.draftToolBar.setAutoGroup(layer.Name)
            self.assertEqual(Gui.draftToolBar.autogroup, layer.Name)
            App.setActiveDocument(doc_b.Name)
            Gui.draftToolBar.slotActivateDocument(doc_b)
            self.assertIsNone(Gui.draftToolBar.autogroup)
            App.setActiveDocument(doc_a.Name)
            Gui.draftToolBar.slotActivateDocument(doc_a)
            self.assertEqual(Gui.draftToolBar.autogroup, layer.Name)
        finally:
            App.closeDocument(doc_a.Name)
            App.closeDocument(doc_b.Name)

    def test_scale_factor_fields_show_no_trailing_zeros(self):
        """A scale factor of 1 reads 1, so digits can be typed after the decimal point."""
        from drafttaskpanels.task_scale import ScaleTaskPanel

        panel = ScaleTaskPanel()
        panel.xValue.setValue(1)
        self.assertEqual(panel.xValue.text(), "1")
        panel.xValue.setValue(1.5)
        self.assertEqual(panel.xValue.text().replace(",", "."), "1.5")
        panel.xValue.setValue(0)
        self.assertEqual(panel.xValue.text(), "0")


## @}
