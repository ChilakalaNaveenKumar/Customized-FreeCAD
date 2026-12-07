# SPDX-License-Identifier: LGPL-2.1-or-later

import unittest

import FreeCAD

TEST_GROUP = "User parameter:BaseApp/Preferences/Mod/StartMigratorTest"


class TestStartMigrator(unittest.TestCase):
    def setUp(self):
        import StartMigrator

        self.migrator = StartMigrator.StartMigrator2024()
        self.migrator.start_prefs = FreeCAD.ParamGet(TEST_GROUP)
        self.migrator.start_prefs.Clear()

    def tearDown(self):
        FreeCAD.ParamGet(TEST_GROUP).Clear()

    def test_close_start_survives_migration(self):
        prefs = self.migrator.start_prefs
        prefs.SetBool("closeStart", True)
        self.migrator._remove_deprecated_parameters()
        # The preferences page and StartView read the same key
        self.assertTrue(prefs.GetBool("closeStart", False))
