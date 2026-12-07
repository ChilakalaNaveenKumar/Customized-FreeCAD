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

import os
import stat
import tempfile
import unittest
from unittest.mock import MagicMock, patch

from OpenSCADPath import resolve_openscad_exe


class TestPipeTransfer(unittest.TestCase):

    def _export_format_used(self, extension):
        import OpenSCADUtils

        with tempfile.TemporaryDirectory() as tmp:
            scad = os.path.join(tmp, "a.scad")
            with open(scad, "w") as f:
                f.write("cube(1);")
            process = MagicMock()
            process.communicate.return_value = (b"data", b"")
            process.returncode = 0
            with patch("OpenSCADUtils.subprocess.Popen", return_value=process) as popen, patch(
                "OpenSCADUtils.getopenscadexe", return_value="openscad"
            ):
                OpenSCADUtils.call_openscad_with_pipes(scad, os.path.join(tmp, "o"), extension, True)
            args = popen.call_args[0][0]
            return args[args.index("--export-format") + 1]

    def test_requested_format_is_exported(self):
        self.assertEqual(self._export_format_used("csg"), "csg")
        self.assertEqual(self._export_format_used("dxf"), "dxf")
        self.assertEqual(self._export_format_used("stl"), "asciistl")


class TestOwnModule(unittest.TestCase):
    def test_add_on_module_with_the_same_name_does_not_shadow(self):
        import sys
        import OpenSCADUtils

        with tempfile.TemporaryDirectory() as tmp:
            with open(os.path.join(tmp, "OpenSCAD2Dgeom.py"), "w") as f:
                f.write("marker = 'add-on copy'\n")
            sys.path.insert(0, tmp)
            try:
                sys.modules.pop("OpenSCAD2Dgeom", None)
                module = OpenSCADUtils.own_module("OpenSCAD2Dgeom")
            finally:
                sys.path.remove(tmp)
                sys.modules.pop("OpenSCAD2Dgeom", None)
        self.assertTrue(hasattr(module, "importDXFface"))
        self.assertFalse(hasattr(module, "marker"))


class TestOpenSCADPath(unittest.TestCase):

    def test_resolve_app_bundle(self):
        with tempfile.TemporaryDirectory() as tmp:
            app = os.path.join(tmp, "OpenSCAD.app")
            exe = os.path.join(app, "Contents", "MacOS", "OpenSCAD")
            os.makedirs(os.path.dirname(exe))
            with open(exe, "w") as f:
                f.write("#!/bin/sh\n")
            os.chmod(exe, stat.S_IRWXU)
            self.assertEqual(resolve_openscad_exe(app), exe)
            self.assertEqual(resolve_openscad_exe(app + os.sep), exe)
            self.assertEqual(resolve_openscad_exe(exe), exe)

    def test_resolve_invalid(self):
        with tempfile.TemporaryDirectory() as tmp:
            os.makedirs(os.path.join(tmp, "Empty.app"))
            self.assertIsNone(resolve_openscad_exe(os.path.join(tmp, "Empty.app")))
            self.assertIsNone(resolve_openscad_exe(os.path.join(tmp, "missing")))
            self.assertIsNone(resolve_openscad_exe(tmp))
            self.assertIsNone(resolve_openscad_exe(""))
