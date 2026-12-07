# SPDX-License-Identifier: LGPL-2.1-or-later

import os
import shutil
import tempfile
import unittest

import FreeCAD as App

try:
    import FreeCADGui as Gui
    from PySide import QtCore, QtWidgets
    from pivy import coin
except ImportError:
    Gui = None


def _pump(ms=30):
    loop = QtCore.QEventLoop()
    QtCore.QTimer.singleShot(ms, loop.quit)
    loop.exec_()


def _run_with_modal(trigger, handler, timeout_ms=8000):
    """Run trigger(); handler(widget) is called once for the modal dialog it opens."""
    state = {"seen": False, "error": None}
    timer = QtCore.QTimer()
    timer.setInterval(30)

    def poll():
        widget = QtWidgets.QApplication.activeModalWidget()
        if widget is not None and not state["seen"]:
            state["seen"] = True
            try:
                handler(widget)
            except Exception as exc:  # reported after the dialog closed
                state["error"] = exc
                widget.reject()

    timer.timeout.connect(poll)
    timer.start()
    QtCore.QTimer.singleShot(
        timeout_ms,
        lambda: QtWidgets.QApplication.activeModalWidget()
        and QtWidgets.QApplication.activeModalWidget().reject(),
    )
    try:
        trigger()
    finally:
        timer.stop()
    if state["error"]:
        raise state["error"]
    return state["seen"]


@unittest.skipIf(Gui is None or Gui.getMainWindow() is None, "GUI not available")
class PointsGuiTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.doc = App.newDocument("PointsGui")
        Gui.activateWorkbench("PointsWorkbench")

    def tearDown(self):
        App.closeDocument(self.doc.Name)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _find_colors(self, vp):
        """All diffuse colours of the SoMaterial nodes below the root node of the view provider."""
        search = coin.SoSearchAction()
        search.setType(coin.SoMaterial.getClassTypeId())
        search.setInterest(coin.SoSearchAction.ALL)
        search.apply(vp.RootNode)
        result = []
        for path in search.getPaths():
            mat = path.getTail()
            result.append(
                [mat.diffuseColor[i].getValue() for i in range(mat.diffuseColor.getNum())]
            )
        return result

    def testIntensityModeScalesGreyValues(self):
        # PIT-P1366: grey values outside 0..1 are scaled instead of all being white
        obj = self.doc.addObject("Points::Feature", "Cloud")
        obj.Points = __import__("Points").Points([(0, 0, 0), (1, 0, 0), (0, 1, 0)])
        obj.addProperty("Points::PropertyGreyValueList", "Intensity", "Points", "")
        obj.Intensity = [10.0, 100.0, 200.0]
        self.doc.recompute()
        vp = obj.ViewObject
        vp.DisplayMode = "Intensity"
        _pump()
        greys = [c for c in self._find_colors(vp) if len(c) == 3]
        self.assertTrue(greys, "no material with three colours found")
        values = [round(c[0], 4) for c in greys[0]]
        self.assertEqual(values[0], 0.0)
        self.assertEqual(values[2], 1.0)
        self.assertAlmostEqual(values[1], 90.0 / 190.0, places=3)

    def testIntensityInRangeIsKept(self):
        obj = self.doc.addObject("Points::Feature", "Cloud")
        obj.Points = __import__("Points").Points([(0, 0, 0), (1, 0, 0), (0, 1, 0)])
        obj.addProperty("Points::PropertyGreyValueList", "Intensity", "Points", "")
        obj.Intensity = [0.25, 0.5, 0.75]
        self.doc.recompute()
        obj.ViewObject.DisplayMode = "Intensity"
        _pump()
        greys = [c for c in self._find_colors(obj.ViewObject) if len(c) == 3]
        self.assertEqual([round(c[0], 3) for c in greys[0]], [0.25, 0.5, 0.75])

    def testImportMoveToOriginIsUndoableOnItsOwn(self):
        # PIT-P1364: the move to the origin is its own undo step
        path = os.path.join(self.tmp, "far.asc")
        with open(path, "w") as f:
            f.write("100 100 100\n102 100 100\n100 102 100\n100 100 102\n")
        params = App.ParamGet("User parameter:BaseApp/Preferences/Dialog")
        old = params.GetBool("DontUseNativeDialog", False)
        self.addCleanup(params.SetBool, "DontUseNativeDialog", old)
        params.SetBool("DontUseNativeDialog", True)
        seen = []

        def file_dialog(dlg):
            dlg.selectFile(path)
            dlg.findChild(QtWidgets.QLineEdit, "fileNameEdit").setText(path)
            dlg.findChild(QtWidgets.QDialogButtonBox).button(
                QtWidgets.QDialogButtonBox.Open
            ).click()
            seen.append("file")

        def question(box):
            seen.append("question")
            box.button(QtWidgets.QMessageBox.Yes).click()

        # the question box opens after the file dialog closed; chain both handlers
        state = {"n": 0}
        timer = QtCore.QTimer()
        timer.setInterval(30)

        def poll():
            widget = QtWidgets.QApplication.activeModalWidget()
            if widget is None:
                return
            if isinstance(widget, QtWidgets.QMessageBox):
                question(widget)
            elif isinstance(widget, QtWidgets.QFileDialog) and "file" not in seen:
                file_dialog(widget)

        timer.timeout.connect(poll)
        timer.start()
        QtCore.QTimer.singleShot(
            8000,
            lambda: QtWidgets.QApplication.activeModalWidget()
            and QtWidgets.QApplication.activeModalWidget().reject(),
        )
        try:
            Gui.runCommand("Points_Import")
        finally:
            timer.stop()
        self.assertEqual(len(self.doc.Objects), 1, seen)
        self.assertEqual(seen, ["file", "question"])
        obj = self.doc.Objects[0]
        self.assertAlmostEqual(obj.Points.BoundBox.Center.x, 0.0, places=3)
        self.doc.undo()
        self.assertEqual(len(self.doc.Objects), 1, "undo must only revert the move")
        self.assertAlmostEqual(self.doc.Objects[0].Points.BoundBox.Center.x, 101.0, places=3)
