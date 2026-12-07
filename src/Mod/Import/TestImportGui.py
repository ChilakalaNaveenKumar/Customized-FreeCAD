# SPDX-License-Identifier: LGPL-2.1-or-later

# **************************************************************************
#   Copyright (c) 2024 Werner Mayer <wmayer[at]users.sourceforge.net>     *
#                                                                         *
#   This file is part of FreeCAD.                                         *
#                                                                         *
#   FreeCAD is free software: you can redistribute it and/or modify it    *
#   under the terms of the GNU Lesser General Public License as           *
#   published by the Free Software Foundation, either version 2.1 of the  *
#   License, or (at your option) any later version.                       *
#                                                                         *
#   FreeCAD is distributed in the hope that it will be useful, but        *
#   WITHOUT ANY WARRANTY; without even the implied warranty of            *
#   MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See the GNU      *
#   Lesser General Public License for more details.                       *
#                                                                         *
#   You should have received a copy of the GNU Lesser General Public      *
#   License along with FreeCAD. If not, see                               *
#   <https://www.gnu.org/licenses/>.                                      *
#                                                                         *
# **************************************************************************

import os
import tempfile
import unittest
import FreeCAD as App
import ImportGui
from pivy import coin


class ExportImportTest(unittest.TestCase):
    def setUp(self):
        TempPath = tempfile.gettempdir()
        self.fileName = TempPath + os.sep + "ColorPerFaceTest.step"
        self.doc = App.newDocument()

    def tearDown(self):
        App.closeDocument(self.doc.Name)

    def testSaveLoadStepFile(self):
        """
        Create a STEP file with color per face
        """
        part = self.doc.addObject("App::Part", "Part")
        box = part.newObject("Part::Box", "Box")
        self.doc.recompute()

        box.ViewObject.DiffuseColor = [
            (1.0, 0.0, 0.0, 1.0),
            (1.0, 0.0, 0.0, 1.0),
            (1.0, 0.0, 0.0, 1.0),
            (1.0, 0.0, 0.0, 1.0),
            (1.0, 1.0, 0.0, 1.0),
            (1.0, 1.0, 0.0, 1.0),
        ]

        ImportGui.export([part], self.fileName)

        self.doc.clearDocument()
        ImportGui.insert(name=self.fileName, docName=self.doc.Name, merge=False, useLinkGroup=True)

        part_features = list(filter(lambda x: x.isDerivedFrom("Part::Feature"), self.doc.Objects))
        self.assertEqual(len(part_features), 1)
        feature = part_features[0]

        self.assertEqual(len(feature.ViewObject.DiffuseColor), 6)
        self.assertEqual(feature.ViewObject.DiffuseColor[0], (1.0, 0.0, 0.0, 1.0))
        self.assertEqual(feature.ViewObject.DiffuseColor[1], (1.0, 0.0, 0.0, 1.0))
        self.assertEqual(feature.ViewObject.DiffuseColor[2], (1.0, 0.0, 0.0, 1.0))
        self.assertEqual(feature.ViewObject.DiffuseColor[3], (1.0, 0.0, 0.0, 1.0))
        self.assertEqual(feature.ViewObject.DiffuseColor[4], (1.0, 1.0, 0.0, 1.0))
        self.assertEqual(feature.ViewObject.DiffuseColor[5], (1.0, 1.0, 0.0, 1.0))

        sa = coin.SoSearchAction()
        sa.setType(coin.SoMaterialBinding.getClassTypeId())
        # We need an easier way to access nodes of a display mode
        sa.setInterest(coin.SoSearchAction.ALL)
        sa.apply(feature.ViewObject.RootNode)
        paths = sa.getPaths()

        bind = paths.get(1).getTail()
        self.assertEqual(bind.value.getValue(), bind.PER_PART)

        sa = coin.SoSearchAction()
        sa.setType(coin.SoMaterial.getClassTypeId())
        # We need an easier way to access nodes of a display mode
        sa.setInterest(coin.SoSearchAction.ALL)
        sa.apply(feature.ViewObject.RootNode)
        paths = sa.getPaths()

        mat = paths.get(1).getTail()
        self.assertEqual(mat.diffuseColor.getNum(), 6)


class DxfAci7ColorTest(unittest.TestCase):
    """ACI colour 7 is black on a bright 3D view background and white on a dark one (GH-19281)"""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.params = App.ParamGet("User parameter:BaseApp/Preferences/View")
        self.saved = (
            self.params.GetBool("Gradient", False),
            self.params.GetUnsigned("BackgroundColor", 0x333333FF),
        )
        self.params.SetBool("Gradient", False)
        # without layers the colour of the entity itself is what shows
        self.draft = App.ParamGet("User parameter:BaseApp/Preferences/Mod/Draft")
        self.savedLayers = self.draft.GetBool("dxfUseDraftVisGroups", True)
        self.draft.SetBool("dxfUseDraftVisGroups", False)

    def tearDown(self):
        self.draft.SetBool("dxfUseDraftVisGroups", self.savedLayers)
        self.params.SetBool("Gradient", self.saved[0])
        self.params.SetUnsigned("BackgroundColor", self.saved[1])
        for name in list(App.listDocuments()):
            App.closeDocument(name)

    def lineColor(self, background):
        self.params.SetUnsigned("BackgroundColor", background)
        path = os.path.join(self.tmp, "aci7.dxf")
        lines = [
            "0", "SECTION", "2", "ENTITIES",
            "0", "LINE", "8", "0", "62", "7",
            "10", "0.0", "20", "0.0", "30", "0.0",
            "11", "10.0", "21", "0.0", "31", "0.0",
            "0", "ENDSEC", "0", "EOF",
        ]  # fmt: skip
        with open(path, "w") as f:
            f.write("\n".join(lines) + "\n")
        doc = App.newDocument("DxfAci7")
        ImportGui.readDXF(path, doc.Name)
        shapes = [o for o in doc.Objects if hasattr(o, "Shape") and not o.Shape.isNull()]
        self.assertEqual(len(shapes), 1)
        color = shapes[0].ViewObject.LineColor
        App.closeDocument(doc.Name)
        return color[:3]

    def testBrightBackgroundGivesBlack(self):
        self.assertEqual(self.lineColor(0xFFFFFFFF), (0.0, 0.0, 0.0))

    def testDarkBackgroundGivesWhite(self):
        self.assertEqual(self.lineColor(0x000000FF), (1.0, 1.0, 1.0))


class ImportGuiErrorPathsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.doc = App.newDocument("ImportGuiErr")

    def tearDown(self):
        App.closeDocument(self.doc.Name)

    def testExportToUnsupportedExtensionRaises(self):
        # PIT-P1244: an unsupported extension is an error, not a silent success
        box = self.doc.addObject("Part::Box", "Box")
        self.doc.recompute()
        path = os.path.join(self.tmp, "box.unknown")
        with self.assertRaises(IOError):
            ImportGui.export([box], path)
        self.assertFalse(os.path.exists(path))

    def testRepeatedFailedExportsDoNotLeakTheXcafDocument(self):
        # PIT-P1244: every exit path closes the document, so repeating the failure stays fine
        box = self.doc.addObject("Part::Box", "Box")
        self.doc.recompute()
        for _ in range(20):
            with self.assertRaises(IOError):
                ImportGui.export([box], os.path.join(self.tmp, "box.unknown"))
        ImportGui.export([box], os.path.join(self.tmp, "box.step"))
        self.assertTrue(os.path.exists(os.path.join(self.tmp, "box.step")))


class ImportGuiStdoutTest(unittest.TestCase):
    def testStepImportDoesNotDumpLabelsToStdout(self):
        # PIT-P1246: every label used to be dumped to std::cout
        import tempfile

        source = App.newDocument("StepStdoutSource")
        part = source.addObject("App::Part", "Part")
        part.newObject("Part::Box", "Box1")
        part.newObject("Part::Cylinder", "Cylinder1")
        source.recompute()
        path = os.path.join(tempfile.mkdtemp(), "labels.step")
        ImportGui.export([part], path)
        App.closeDocument(source.Name)
        doc = App.newDocument("StepStdout")
        self.addCleanup(App.closeDocument, doc.Name)
        with tempfile.TemporaryFile() as captured:
            saved = os.dup(1)
            os.dup2(captured.fileno(), 1)
            try:
                ImportGui.insert(path, doc.Name)
                os.fsync(1)
            finally:
                os.dup2(saved, 1)
                os.close(saved)
            captured.seek(0)
            output = captured.read().decode("utf-8", "replace")
        self.assertGreater(len(doc.Objects), 1)
        self.assertNotIn("0:1:1", output)
        self.assertLess(len(output), 2000)
