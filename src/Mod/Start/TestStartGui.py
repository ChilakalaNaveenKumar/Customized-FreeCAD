# SPDX-License-Identifier: LGPL-2.1-or-later

import unittest

import FreeCAD as App

try:
    import FreeCADGui as Gui
    from PySide import QtCore, QtWidgets
except ImportError:
    Gui = None


def _pump(ms=50):
    loop = QtCore.QEventLoop()
    QtCore.QTimer.singleShot(ms, loop.quit)
    loop.exec_()


def _widgets(class_name):
    return [
        w for w in QtWidgets.QApplication.allWidgets() if w.metaObject().className() == class_name
    ]


class _Counter:
    def __init__(self):
        self.names = []

    def onChange(self, group, reason):
        self.names.append(reason)


@unittest.skipIf(Gui is None or Gui.getMainWindow() is None, "GUI not available")
class StartGuiTest(unittest.TestCase):
    def setUp(self):
        Gui.runCommand("Start_Start")
        _pump()

    def testRetranslatingDoesNotRewriteTheUnitAndNavigationPreferences(self):
        # PIT-P1414: refilling the combo boxes must not store their first entry as the choice
        settings = _widgets("StartGui::GeneralSettingsWidget")
        self.assertTrue(settings, "no general settings widget on the start page")
        units = App.ParamGet("User parameter:BaseApp/Preferences/Units")
        view = App.ParamGet("User parameter:BaseApp/Preferences/View")
        old_schema = units.GetInt("UserSchema", 0)
        old_style = view.GetString("NavigationStyle", "")
        self.addCleanup(units.SetInt, "UserSchema", old_schema)
        self.addCleanup(view.SetString, "NavigationStyle", old_style)
        units.SetInt("UserSchema", 3)
        view.SetString("NavigationStyle", "Gui::OpenCascadeNavigationStyle")
        counters = (_Counter(), _Counter())
        units.Attach(counters[0])
        view.Attach(counters[1])
        try:
            QtWidgets.QApplication.sendEvent(
                settings[0], QtCore.QEvent(QtCore.QEvent.LanguageChange)
            )
            _pump()
        finally:
            units.Detach(counters[0])
            view.Detach(counters[1])
        self.assertNotIn("UserSchema", counters[0].names)
        self.assertNotIn("NavigationStyle", counters[1].names)
        self.assertEqual(units.GetInt("UserSchema", -1), 3)

    def testSettingsLabelsSitAboveTheirComboBoxes(self):
        # GH-24390: labels over combo boxes keep the first-run panel narrow
        settings = _widgets("StartGui::GeneralSettingsWidget")[0]
        layout = settings.layout()
        self.assertEqual(layout.metaObject().className(), "QGridLayout")
        combos = settings.findChildren(QtWidgets.QComboBox)
        self.assertEqual(len(combos), 3)
        for combo in combos:
            row, column, _, _ = layout.getItemPosition(layout.indexOf(combo))
            self.assertEqual(row, 1)
        self.assertLess(settings.sizeHint().width(), 900)

    def draftButton(self):
        # created in the order PartDesign, Assembly, Draft, BIM, empty file, open file
        for widget in QtWidgets.QApplication.allWidgets():
            if isinstance(widget, QtWidgets.QPushButton) and widget.objectName() == "newFileButton":
                siblings = [
                    c
                    for c in widget.parentWidget().children()
                    if isinstance(c, QtWidgets.QPushButton) and c.objectName() == "newFileButton"
                ]
                if len(siblings) == 6:
                    return siblings[2]
        self.fail("no start page buttons")

    def testDraftButtonOpensTheViewOfTheDefaultWorkingPlane(self):
        # GH-16224: the 2D Draft start button follows Draft's defaultWP preference
        draft = App.ParamGet("User parameter:BaseApp/Preferences/Mod/Draft")
        self.addCleanup(draft.SetInt, "defaultWP", draft.GetInt("defaultWP", 0))
        orientations = {}
        for plane, view_command in ((1, "Std_ViewTop"), (2, "Std_ViewFront"), (3, "Std_ViewRight")):
            draft.SetInt("defaultWP", plane)
            # the click closes the start page, so it is sent from the event loop
            QtCore.QTimer.singleShot(0, self.draftButton().click)
            _pump(1200)  # the view change is animated
            view = Gui.ActiveDocument.ActiveView
            opened = view.getCameraOrientation().Q
            Gui.runCommand(view_command)
            _pump(1200)
            expected = view.getCameraOrientation().Q
            self.assertEqual([round(v, 4) for v in opened], [round(v, 4) for v in expected], plane)
            orientations[plane] = tuple(round(v, 3) for v in opened)
            App.closeDocument(Gui.ActiveDocument.Document.Name)
            Gui.runCommand("Start_Start")
            _pump()
        self.assertEqual(len(set(orientations.values())), 3)
