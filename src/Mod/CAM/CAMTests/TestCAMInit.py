# SPDX-License-Identifier: LGPL-2.1-or-later

import os
import unittest
from unittest.mock import MagicMock

import FreeCAD
from CAMTests.PathTestUtils import PathTestBase


class FakeParamGroup:
    """Minimal stand-in for a FreeCAD parameter group that creates groups on GetGroup()."""

    def __init__(self, groups=(), strings=None):
        self.groups = {name: FakeParamGroup() for name in groups}
        self.strings = dict(strings or {})

    def HasGroup(self, name):
        return name in self.groups

    def GetGroup(self, name):
        return self.groups.setdefault(name, FakeParamGroup())

    def GetGroups(self):
        return list(self.groups)

    def GetContents(self):
        return list(self.strings.items()) or None

    def RenameGroup(self, old, new):
        self.groups[new] = self.groups.pop(old)

    def RemGroup(self, name):
        self.groups.pop(name, None)

    def SetString(self, key, value):
        self.strings[key] = value


class TestCAMInit(PathTestBase):
    """Parameter group handling in CAM/Init.py."""

    def runInit(self, mod_group):
        app = MagicMock()
        app.ParamGet.side_effect = lambda path: (
            mod_group if path == "User parameter:BaseApp/Preferences/Mod" else FakeParamGroup()
        )
        with open(os.path.join(FreeCAD.getHomePath(), "Mod", "CAM", "Init.py")) as f:
            code = compile(f.read(), "Init.py", "exec")
        exec(code, {"App": app, "FreeCAD": MagicMock(__unit_test__=[])})

    def test00(self):
        """Init does not create an empty Mod/Path group."""
        mod = FakeParamGroup(["CAM"])
        self.runInit(mod)
        self.assertNotIn("Path", mod.groups)

    def test10(self):
        """An empty leftover Mod/Path group is removed when Mod/CAM exists."""
        mod = FakeParamGroup(["CAM", "Path"])
        self.runInit(mod)
        self.assertNotIn("Path", mod.groups)

    def test20(self):
        """A Mod/Path group with settings is kept when Mod/CAM exists."""
        mod = FakeParamGroup(["CAM", "Path"])
        mod.groups["Path"].SetString("key", "value")
        self.runInit(mod)
        self.assertIn("Path", mod.groups)

    def test30(self):
        """Mod/Path is renamed to Mod/CAM when only the old group exists."""
        mod = FakeParamGroup(["Path"])
        self.runInit(mod)
        self.assertIn("CAM", mod.groups)
        self.assertNotIn("Path", mod.groups)
