# SPDX-License-Identifier: LGPL-2.1-or-later
# SPDX-FileCopyrightText: 2026 The FreeCAD project association AISBL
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

__title__ = "FEM App security unit tests"

__title__ = "FEM robustness regression tests"

import unittest

import FreeCAD

from .support_utils import fcc_print


class TestExamplesUnknownSolver(unittest.TestCase):
    def setUp(self):
        self.doc_name = self.__class__.__name__

    def tearDown(self):
        for name in list(FreeCAD.listDocuments()):
            FreeCAD.closeDocument(name)

    def test_examples_with_unknown_solver_type(self):
        # an unknown solver type must give a warning, not an unbound variable
        import pkgutil
        import importlib
        import femexamples

        failed = []
        for info in pkgutil.iter_modules(femexamples.__path__):
            module = importlib.import_module("femexamples." + info.name)
            if not hasattr(module, "setup") or info.name == "manager":
                continue
            doc = FreeCAD.newDocument(self.doc_name)
            try:
                module.setup(doc=doc, solvertype="not_a_solver", test_mode=True)
            except (UnboundLocalError, NameError) as e:
                failed.append("{}: {}".format(info.name, e))
            except Exception:
                # other failures (e.g. GUI only code) are not the subject here
                pass
            FreeCAD.closeDocument(doc.Name)
        fcc_print(failed)
        self.assertEqual(failed, [])

    def test_example_manager_names_exist(self):
        import importlib
        import re
        import inspect
        from femexamples import manager

        source = inspect.getsource(manager.setup_all) + inspect.getsource(manager.run_all)
        for name in set(re.findall(r'run_example\("([^"]+)"', source)):
            importlib.import_module("femexamples." + name)
