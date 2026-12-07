# SPDX-License-Identifier: LGPL-2.1-or-later

"""
Test module for saving material cards
"""

import os
import tempfile
import unittest

import FreeCAD
import Materials

UUIDSteel = "92589471-a6cb-4bbc-b748-d425a17dea7d"


class MaterialSaveTestCases(unittest.TestCase):
    """Test class for saving material cards"""

    def setUp(self):
        self.MaterialManager = Materials.MaterialManager()
        self.dir = tempfile.mkdtemp()
        param = FreeCAD.ParamGet("User parameter:BaseApp/Preferences/Mod/Material/Resources")
        self.saved = (
            param.GetString("CustomMaterialsDir", ""),
            param.GetBool("UseMaterialsFromCustomDir", False),
        )
        param.SetString("CustomMaterialsDir", self.dir)
        param.SetBool("UseMaterialsFromCustomDir", True)
        self.MaterialManager.refresh()

    def tearDown(self):
        param = FreeCAD.ParamGet("User parameter:BaseApp/Preferences/Mod/Material/Resources")
        param.SetString("CustomMaterialsDir", self.saved[0])
        param.SetBool("UseMaterialsFromCustomDir", self.saved[1])
        self.MaterialManager.refresh()
        for name in os.listdir(self.dir):
            os.remove(os.path.join(self.dir, name))
        os.rmdir(self.dir)

    def testDerivedSaveKeepsParentLink(self):
        """A new version saved from an existing material records it as its parent"""
        steel = self.MaterialManager.getMaterial(UUIDSteel)
        self.MaterialManager.save(
            "Custom", steel, "Derived.FCMat", overwrite=False, saveInherited=True
        )
        with open(os.path.join(self.dir, "Derived.FCMat"), encoding="utf-8-sig") as f:
            text = f.read()
        self.assertIn("Inherits:", text)
        self.assertIn(UUIDSteel, text)
        self.assertNotIn('UUID: "' + UUIDSteel + '"\n  Name', text)
