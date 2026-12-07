# SPDX-License-Identifier: LGPL-2.1-or-later

"""
Test module for the old (INI) FCMat card format
"""

import os
import tempfile
import unittest

import FreeCAD
import Materials

_CARD = """[General]
Name=Compact
Description=no spaces around the equals sign
ReferenceSource=Some handbook
SourceURL=https://example.org/compact

[Mechanical]
Density=1190.0 kg/m^3
"""


class MaterialIniCardTestCases(unittest.TestCase):
    """Test class for old-format material cards"""

    def setUp(self):
        self.MaterialManager = Materials.MaterialManager()
        self.dir = tempfile.mkdtemp()
        with open(os.path.join(self.dir, "Compact.FCMat"), "w") as f:
            f.write(_CARD)

        param = FreeCAD.ParamGet("User parameter:BaseApp/Preferences/Mod/Material/Resources")
        self.saved = (
            param.GetString("CustomMaterialsDir", ""),
            param.GetBool("UseBuiltInMaterials", True),
            param.GetBool("UseMaterialsFromWorkbenches", True),
            param.GetBool("UseMaterialsFromConfigDir", True),
            param.GetBool("UseMaterialsFromCustomDir", False),
        )
        param.SetString("CustomMaterialsDir", self.dir)
        param.SetBool("UseBuiltInMaterials", False)
        param.SetBool("UseMaterialsFromWorkbenches", False)
        param.SetBool("UseMaterialsFromConfigDir", False)
        param.SetBool("UseMaterialsFromCustomDir", True)
        self.MaterialManager.refresh()

    def tearDown(self):
        param = FreeCAD.ParamGet("User parameter:BaseApp/Preferences/Mod/Material/Resources")
        param.SetString("CustomMaterialsDir", self.saved[0])
        param.SetBool("UseBuiltInMaterials", self.saved[1])
        param.SetBool("UseMaterialsFromWorkbenches", self.saved[2])
        param.SetBool("UseMaterialsFromConfigDir", self.saved[3])
        param.SetBool("UseMaterialsFromCustomDir", self.saved[4])
        self.MaterialManager.refresh()
        os.remove(os.path.join(self.dir, "Compact.FCMat"))
        os.rmdir(self.dir)

    def findCompact(self):
        for uuid, material in self.MaterialManager.Materials.items():
            if material.Name == "Compact":
                return uuid, material
        self.fail("card not loaded")

    def testValueWithoutSpacesAroundEquals(self):
        """Keys and values are read when there are no spaces around '='"""
        uuid, material = self.findCompact()
        self.assertTrue(material.hasPhysicalProperty("Density"))
        self.assertEqual(material.getPhysicalValue("Density").UserString, "1190 kg/m^3")

    def testGeneralSectionKeysAreRead(self):
        """Description, source and URL come from the [General] section"""
        uuid, material = self.findCompact()
        self.assertEqual(material.Description, "no spaces around the equals sign")
        self.assertEqual(material.Reference, "Some handbook")
        self.assertEqual(material.URL, "https://example.org/compact")

    def testUUIDIsStableAcrossReloads(self):
        """An old-format card keeps its UUID when the libraries are loaded again"""
        first, _ = self.findCompact()
        self.MaterialManager.refresh()
        second, _ = self.findCompact()
        self.assertEqual(first, second)

    def testDeletedCardDoesNotComeBack(self):
        """A card removed from disk is gone after the libraries are loaded again"""
        self.findCompact()
        os.remove(os.path.join(self.dir, "Compact.FCMat"))
        self.MaterialManager.refresh()
        names = [m.Name for m in self.MaterialManager.Materials.values()]
        self.assertNotIn("Compact", names)
        # recreate it so tearDown can clean up
        with open(os.path.join(self.dir, "Compact.FCMat"), "w") as f:
            f.write(_CARD)

    def testOpeningACardExplainsTheEmptyDocument(self):
        """PIT-P1278: File > Open/Import of a card says why the document stays empty"""
        import importFCMat

        path = os.path.join(self.dir, "Compact.FCMat")
        messages = []
        original = FreeCAD.Console.PrintWarning
        FreeCAD.Console.PrintWarning = messages.append
        try:
            doc = importFCMat.open(path)
            importFCMat.insert(path, doc.Name)
        finally:
            FreeCAD.Console.PrintWarning = original
            FreeCAD.closeDocument(doc.Name)
        hits = [m for m in messages if "Material editor" in m and path in m]
        self.assertEqual(len(hits), 2)

    def testCardOutsideEveryLibraryIsRead(self):
        """An old-format card outside the libraries loads (it crashed on the missing library)"""
        other = tempfile.mkdtemp()
        path = os.path.join(other, "Loose.FCMat")
        with open(path, "w") as f:
            f.write(_CARD)
        try:
            first = self.MaterialManager.getMaterialByPath(path)
            second = self.MaterialManager.getMaterialByPath(path)
        finally:
            os.remove(path)
            os.rmdir(other)
        self.assertEqual(first.Name, "Loose")
        self.assertEqual(first.getPhysicalValue("Density").UserString, "1190 kg/m^3")
        self.assertEqual(first.UUID, second.UUID)
