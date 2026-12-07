# SPDX-License-Identifier: LGPL-2.1-or-later

import io
import unittest
from unittest import mock


class TestQtUnitTest(unittest.TestCase):
    def _runner(self, name):
        try:
            import qtunittest
        except ImportError:
            self.skipTest("qtunittest is only installed with the GUI")

        class Runner(qtunittest.BaseGUITestRunner):
            def initGUI(self, args, kwargs):
                self.stream = io.StringIO()
                self.errors = []
                self.dialogs = []

            def getSelectedTestName(self):
                return name

            def errorDialog(self, title, message):
                self.dialogs.append(title)

            def notifyTestErrored(self, test, err):
                self.errors.append(str(test))

        return Runner()

    def test_unloadable_test_is_reported_as_an_error(self):
        runner = self._runner("some.test.name")
        with mock.patch.object(
            unittest.defaultTestLoader, "loadTestsFromName", side_effect=RuntimeError("boom")
        ):
            runner.runClicked()
        self.assertEqual(len(runner.errors), 1)
        self.assertIn("some.test.name", runner.errors[0])
        self.assertEqual(runner.dialogs, [])
