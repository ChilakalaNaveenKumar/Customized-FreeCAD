# SPDX-License-Identifier: LGPL-2.1-or-later

import unittest
import FreeCAD
import FreeCADGui
import Mesh
from PySide import QtCore, QtWidgets
from pivy import coin


class PivyTestCases(unittest.TestCase):
    def setUp(self):
        self.planarMesh = []
        FreeCAD.newDocument("MeshTest")

    def testRayPick(self):
        self.planarMesh.append([-16.097176, -29.891157, 15.987688])
        self.planarMesh.append([-16.176304, -29.859991, 15.947966])
        self.planarMesh.append([-16.071451, -29.900553, 15.912505])
        self.planarMesh.append([-16.092241, -29.893408, 16.020439])
        self.planarMesh.append([-16.007210, -29.926180, 15.967641])
        self.planarMesh.append([-16.064457, -29.904951, 16.090832])
        planarMeshObject = Mesh.Mesh(self.planarMesh)

        Mesh.show(planarMeshObject)
        view = FreeCADGui.ActiveDocument.ActiveView.getViewer()
        rp = coin.SoRayPickAction(view.getSoRenderManager().getViewportRegion())
        rp.setRay(coin.SbVec3f(-16.05, 16.0, 16.0), coin.SbVec3f(0, -1, 0))
        rp.apply(view.getSoRenderManager().getSceneGraph())
        pp = rp.getPickedPoint()
        self.assertIsNotNone(pp)
        det = pp.getDetail()
        self.assertEqual(det.getTypeId(), coin.SoFaceDetail.getClassTypeId())
        det = coin.cast(det, det.getTypeId().getName().getString())
        self.assertEqual(det.getFaceIndex(), 1)

    def testPrimitiveCount(self):
        self.planarMesh.append([-16.097176, -29.891157, 15.987688])
        self.planarMesh.append([-16.176304, -29.859991, 15.947966])
        self.planarMesh.append([-16.071451, -29.900553, 15.912505])
        self.planarMesh.append([-16.092241, -29.893408, 16.020439])
        self.planarMesh.append([-16.007210, -29.926180, 15.967641])
        self.planarMesh.append([-16.064457, -29.904951, 16.090832])
        planarMeshObject = Mesh.Mesh(self.planarMesh)

        view = FreeCADGui.ActiveDocument.ActiveView
        view.setAxisCross(False)
        pc = coin.SoGetPrimitiveCountAction()
        pc.apply(view.getSceneGraph())
        pre_mesh_tc = pc.getTriangleCount()
        Mesh.show(planarMeshObject)
        pc.apply(view.getSceneGraph())
        mesh_tc = pc.getTriangleCount() - pre_mesh_tc
        self.assertEqual(mesh_tc, 2)

    def tearDown(self):
        FreeCAD.closeDocument("MeshTest")


def _pump(ms=30):
    loop = QtCore.QEventLoop()
    QtCore.QTimer.singleShot(ms, loop.quit)
    loop.exec_()


def _answer_modals(handler, timeout_ms=8000):
    """Start polling for modal dialogs; handler(widget) is called for each one. Returns a stop function."""
    errors = []
    timer = QtCore.QTimer()
    timer.setInterval(30)

    def poll():
        widget = QtWidgets.QApplication.activeModalWidget()
        if widget is not None:
            try:
                handler(widget)
            except Exception as exc:  # reported by stop()
                errors.append(exc)
                widget.reject()

    timer.timeout.connect(poll)
    timer.start()
    QtCore.QTimer.singleShot(
        timeout_ms,
        lambda: QtWidgets.QApplication.activeModalWidget()
        and QtWidgets.QApplication.activeModalWidget().reject(),
    )

    def stop():
        timer.stop()
        if errors:
            raise errors[0]

    return stop


def _press_task_button(role):
    """Click the Ok/Close button of the open task dialog."""
    for box in FreeCADGui.getMainWindow().findChildren(QtWidgets.QDialogButtonBox):
        if box.button(role) is not None and box.button(role).isEnabled():
            box.button(role).click()
            _pump()
            return True
    return False


def _drag_freehand(fractions):
    """Drag a closed freehand polygon (fractions of the view size) over the active 3D view."""
    from PySide6 import QtTest

    viewer = [
        w
        for w in QtWidgets.QApplication.allWidgets()
        if w.metaObject().className() == "Gui::View3DInventorViewer" and w.isVisible()
    ][0]
    view = viewer.viewport()
    points = [(int(x * view.width()), int(y * view.height())) for x, y in fractions]
    left, none = QtCore.Qt.LeftButton, QtCore.Qt.NoModifier
    QtTest.QTest.mousePress(view, left, none, QtCore.QPoint(*points[0]))
    for point in points[1:] + points[:1]:
        _pump(50)
        QtTest.QTest.mouseMove(view, QtCore.QPoint(*point))
    QtTest.QTest.mouseRelease(view, left, none, QtCore.QPoint(*points[0]))
    _pump(300)
    return view


def _view_widget():
    viewer = [
        w
        for w in QtWidgets.QApplication.allWidgets()
        if w.metaObject().className() == "Gui::View3DInventorViewer" and w.isVisible()
    ][0]
    return viewer, viewer.viewport()


def _choose_popup_entry(text):
    """Pick an entry of the next popup menu with the keyboard, so its exec() returns it."""
    from PySide6 import QtTest

    def choose():
        menu = QtWidgets.QApplication.activePopupWidget()
        if menu is None:
            QtCore.QTimer.singleShot(30, choose)
            return
        for action in menu.actions():
            if action.text() == text:
                menu.setActiveAction(action)
                QtTest.QTest.keyClick(menu, QtCore.Qt.Key_Return)
                return
        menu.close()

    QtCore.QTimer.singleShot(30, choose)


def _tree_menu_entries(obj):
    """Texts of the tree view's context menu for obj."""
    from PySide import QtGui

    tree = [
        w
        for w in QtWidgets.QApplication.allWidgets()
        if w.metaObject().className() == "Gui::TreeWidget" and w.isVisible()
    ][0]
    item = tree.findItems(obj.Label, QtCore.Qt.MatchRecursive | QtCore.Qt.MatchExactly)[0]
    tree.setCurrentItem(item)
    FreeCADGui.Selection.clearSelection()
    FreeCADGui.Selection.addSelection(obj)
    _pump(100)
    entries = []

    def grab():
        menu = QtWidgets.QApplication.activePopupWidget()
        if menu is None:
            QtCore.QTimer.singleShot(30, grab)
            return
        entries.extend(a.text() for a in menu.actions())
        menu.close()

    QtCore.QTimer.singleShot(30, grab)
    center = tree.visualItemRect(item).center()
    event = QtGui.QContextMenuEvent(
        QtGui.QContextMenuEvent.Mouse, center, tree.viewport().mapToGlobal(center)
    )
    QtWidgets.QApplication.sendEvent(tree.viewport(), event)
    _pump(200)
    return entries


class MeshFixesGuiTests(unittest.TestCase):
    def setUp(self):
        FreeCADGui.activateWorkbench("MeshWorkbench")
        self.docs = []

    def tearDown(self):
        for doc in self.docs:
            FreeCAD.closeDocument(doc.Name)

    def newDoc(self, name):
        doc = FreeCAD.newDocument(name)
        self.docs.append(doc)
        return doc

    def addBox(self, doc, name="Box", size=10):
        obj = doc.addObject("Mesh::Feature", name)
        obj.Mesh = Mesh.createBox(size, size, size)
        doc.recompute()
        return obj

    def testFacetIndicesOfSelectionAreRangeChecked(self):
        # PIT-P1348
        doc = self.newDoc("MeshSel")
        vp = self.addBox(doc).ViewObject
        for name in ("setSelection", "addSelection", "removeSelection"):
            with self.subTest(method=name):
                getattr(vp, name)([0, 1])
                with self.assertRaises(IndexError):
                    getattr(vp, name)([0, 12])
                with self.assertRaises(IndexError):
                    getattr(vp, name)([-1])

    def testWorkbenchToolbarsOnlyNameExistingCommands(self):
        # PIT-P1351: no 'Mesh Test Suite' bar naming commands that do not exist
        wb = FreeCADGui.getWorkbench("MeshWorkbench")
        bars = wb.listToolbars()
        self.assertNotIn("Mesh Test Suite", bars)
        for command in (c for bar in bars for c in wb.getToolbarItems()[bar] if c != "Separator"):
            self.assertIn(command, FreeCADGui.listCommands(), command)

    def testSegmentationGoesIntoDocumentOfMesh(self):
        # PIT-P1346
        docA = self.newDoc("SegA")
        docB = self.newDoc("SegB")
        box = self.addBox(docA)
        FreeCADGui.setActiveDocument(docA.Name)
        FreeCADGui.Selection.clearSelection()
        FreeCADGui.Selection.addSelection(docA.Name, box.Name)
        count_b = len(docB.Objects)
        FreeCADGui.runCommand("Mesh_Segmentation")
        _pump()
        self.assertTrue(_press_task_button(QtWidgets.QDialogButtonBox.Ok))
        self.assertGreater(len(docA.Objects), 1)
        self.assertEqual(len(docB.Objects), count_b)

    def testFromGeometryIsOneUndoStep(self):
        # PIT-P1345
        import Part

        doc = self.newDoc("FromGeo")
        for i in range(2):
            obj = doc.addObject("Part::Feature", f"Shape{i}")
            obj.Shape = Part.makeBox(5 + i, 5, 5)
        doc.recompute()
        FreeCADGui.Selection.clearSelection()
        for obj in list(doc.Objects):
            FreeCADGui.Selection.addSelection(doc.Name, obj.Name)
        seen = []

        def handler(widget):
            seen.append(type(widget).__name__)
            widget.accept()

        stop = _answer_modals(handler)
        try:
            FreeCADGui.runCommand("Mesh_FromGeometry")
        finally:
            stop()
        meshes = [o for o in doc.Objects if o.isDerivedFrom("Mesh::Feature")]
        self.assertEqual(len(meshes), 2, seen)
        doc.undo()
        meshes = [o for o in doc.Objects if o.isDerivedFrom("Mesh::Feature")]
        self.assertEqual(len(meshes), 0)

    def testUnwrapCommandsAreInactiveWithoutSuitableSelection(self):
        # PIT-P1341: IsActive answers False instead of asserting
        doc = self.newDoc("Unwrap")
        box = self.addBox(doc)
        mesh_command = FreeCADGui.Command.get("MeshPart_CreateFlatMesh")
        face_command = FreeCADGui.Command.get("MeshPart_CreateFlatFace")
        if mesh_command is None or face_command is None:
            self.skipTest("the unwrap commands need the flatmesh module")
        FreeCADGui.Selection.clearSelection()
        _pump()
        self.assertFalse(mesh_command.isActive())
        self.assertFalse(face_command.isActive())
        FreeCADGui.Selection.addSelection(box)
        _pump()
        self.assertTrue(mesh_command.isActive())
        self.assertFalse(face_command.isActive())

    def testCrossSectionsAreOneUndoStep(self):
        # PIT-P1339
        doc = self.newDoc("Sections")
        box = self.addBox(doc)
        FreeCADGui.Selection.clearSelection()
        FreeCADGui.Selection.addSelection(box)
        _pump()
        FreeCADGui.runCommand("MeshPart_CrossSections")
        _pump()
        count = len(doc.Objects)
        doc.clearUndos()
        self.assertTrue(_press_task_button(QtWidgets.QDialogButtonBox.Apply))
        _pump()
        self.assertGreater(len(doc.Objects), count)
        self.assertEqual(doc.UndoCount, 1)
        doc.undo()
        self.assertEqual(len(doc.Objects), count)
        FreeCADGui.Control.closeDialog()

    def testTessellationAppliesShapeColoursToTheNewMesh(self):
        # PIT-P1340: the colours go to the mesh that was just created
        doc = self.newDoc("Tessellation")
        box = doc.addObject("Part::Box", "Box")
        doc.addObject("Part::Sphere", "Sphere")
        doc.recompute()
        materials = []
        for color in [
            (1, 0, 0, 1),
            (0, 1, 0, 1),
            (0, 0, 1, 1),
            (1, 1, 0, 1),
            (1, 0, 1, 1),
            (0, 1, 1, 1),
        ]:
            material = FreeCAD.Material()
            material.DiffuseColor = color
            materials.append(material)
        box.ViewObject.ShapeAppearance = tuple(materials)
        FreeCADGui.Selection.clearSelection()
        FreeCADGui.Selection.addSelection(box)
        _pump()
        FreeCADGui.runCommand("MeshPart_Mesher")
        _pump()
        checkbox = [
            w
            for w in QtWidgets.QApplication.allWidgets()
            if w.objectName() == "meshShapeColors" and w.isEnabled()
        ][0]
        checkbox.setChecked(True)
        self.assertTrue(_press_task_button(QtWidgets.QDialogButtonBox.Ok))
        _pump()
        meshes = [o for o in doc.Objects if o.isDerivedFrom("Mesh::Feature")]
        self.assertEqual(len(meshes), 1)
        face_colors = meshes[0].FaceColors
        self.assertEqual(len(face_colors), meshes[0].Mesh.CountFacets)
        self.assertEqual(len({tuple(c)[:3] for c in face_colors}), 6)

    def testVisibleOnlyRegionSelectionIncludesFacetZero(self):
        # PIT-P1347: facet 0 was drawn in the background colour by the visibility pass
        doc = self.newDoc("MeshVisible")
        mesh = doc.addObject("Mesh::Feature", "Mesh")
        mesh.Mesh = Mesh.Mesh(
            [[(0, 0, 0), (10, 0, 0), (0, 10, 0)], [(10, 0, 0), (10, 10, 0), (0, 10, 0)]]
        )
        doc.recompute()
        view = FreeCADGui.ActiveDocument.ActiveView
        view.viewTop()
        view.fitAll()
        _pump(300)
        FreeCADGui.Selection.clearSelection()
        FreeCADGui.Selection.addSelection(mesh)
        FreeCADGui.runCommand("Mesh_RemoveComponents")
        _pump(300)
        panel = FreeCADGui.getMainWindow()
        panel.findChild(QtWidgets.QCheckBox, "visibleTriangles").setChecked(True)
        panel.findChild(QtWidgets.QPushButton, "selectRegion").click()
        _pump()
        _drag_freehand([(0.01, 0.01), (0.99, 0.01), (0.99, 0.99), (0.01, 0.99)])
        self.assertTrue(_press_task_button(QtWidgets.QDialogButtonBox.Ok))
        self.assertEqual(mesh.Mesh.CountFacets, 0)
        _press_task_button(QtWidgets.QDialogButtonBox.Close)

    def testCancelledPolygonLeavesTheMeshEditMode(self):
        # PIT-P1350: a polygon cut or trim cancelled before three points kept the mesh in edit mode
        from PySide6 import QtTest

        doc = self.newDoc("MeshPolyCancel")
        mesh = self.addBox(doc, "Mesh")
        FreeCADGui.ActiveDocument.ActiveView.fitAll()
        for command in ("Mesh_PolyCut", "Mesh_PolyTrim"):
            FreeCADGui.Selection.clearSelection()
            FreeCADGui.Selection.addSelection(mesh)
            FreeCADGui.runCommand(command)
            _pump(100)
            self.assertFalse(FreeCADGui.Command.get(command).isActive())
            viewer, view = _view_widget()
            center = QtCore.QPoint(view.width() // 2, view.height() // 2)
            _choose_popup_entry("Cancel")
            QtTest.QTest.mousePress(view, QtCore.Qt.RightButton, QtCore.Qt.NoModifier, center)
            _pump(50)
            QtTest.QTest.mouseRelease(view, QtCore.Qt.RightButton, QtCore.Qt.NoModifier, center)
            _pump(200)
            self.assertNotIn("Finish Editing", _tree_menu_entries(mesh), command)
            self.assertTrue(FreeCADGui.Command.get(command).isActive(), command)

    def curveSegments(self, splitAngle):
        from PySide6 import QtTest

        doc = self.newDoc("CurveOnMesh")
        plane = doc.addObject("Mesh::Feature", "Plane")
        facets = []
        for i in range(20):
            for j in range(20):
                a, b = (i * 5, j * 5, 0), ((i + 1) * 5, j * 5, 0)
                c, d = ((i + 1) * 5, (j + 1) * 5, 0), (i * 5, (j + 1) * 5, 0)
                facets += [[a, b, c], [a, c, d]]
        plane.Mesh = Mesh.Mesh(facets)
        doc.recompute()
        view = FreeCADGui.ActiveDocument.ActiveView
        view.viewTop()
        view.fitAll()
        _pump(200)
        FreeCADGui.runCommand("MeshPart_CurveOnMesh")
        _pump(200)
        window = FreeCADGui.getMainWindow()
        window.findChild(QtWidgets.QWidget, "groupBox_2").setChecked(False)
        window.findChild(QtWidgets.QWidget, "splitAngle").setProperty("rawValue", splitAngle)
        window.findChild(QtWidgets.QPushButton, "startButton").click()
        _pump(100)
        viewer, widget = _view_widget()
        cx, cy = widget.width() // 2, widget.height() // 2
        # two strokes meeting at 45 degrees
        for x, y in ((cx - 150, cy), (cx, cy), (cx + 106, cy - 106)):
            QtTest.QTest.mouseClick(
                widget, QtCore.Qt.LeftButton, QtCore.Qt.NoModifier, QtCore.QPoint(x, y)
            )
            _pump(100)
        _choose_popup_entry("Create")
        QtTest.QTest.mousePress(
            widget, QtCore.Qt.RightButton, QtCore.Qt.NoModifier, QtCore.QPoint(cx, cy)
        )
        QtTest.QTest.mouseRelease(
            widget, QtCore.Qt.RightButton, QtCore.Qt.NoModifier, QtCore.QPoint(cx, cy)
        )
        _pump(500)
        _press_task_button(QtWidgets.QDialogButtonBox.Close)
        return len([o for o in doc.Objects if o.isDerivedFrom("Part::Feature")])

    def testCurveOnMeshSplitAngleIsInDegrees(self):
        # PIT-P1338: the split angle from the panel was used as radians
        self.assertEqual(self.curveSegments(30.0), 2)
        self.assertEqual(self.curveSegments(60.0), 1)

    def consoleText(self):
        consoles = [
            w
            for w in QtWidgets.QApplication.allWidgets()
            if w.metaObject().className() == "Gui::PythonConsole"
        ]
        return "\n".join(c.toPlainText() for c in consoles)

    def testMeshEditCommandsRunAsPythonAndUndo(self):
        # PIT-P1345: Scale, Merge and Split edited kernels in C++, unseen by macros and the console
        doc = self.newDoc("MeshPyCommands")
        a = self.addBox(doc, "A", 2)
        b = self.addBox(doc, "B", 2)
        b.Placement.Base = FreeCAD.Vector(10, 0, 0)
        doc.recompute()

        FreeCADGui.Selection.clearSelection()
        FreeCADGui.Selection.addSelection(a)
        FreeCADGui.Selection.addSelection(b)
        FreeCADGui.runCommand("Mesh_Merge")
        _pump()
        merged = doc.Objects[-1]
        self.assertEqual(merged.Mesh.CountFacets, 24)
        self.assertAlmostEqual(merged.Mesh.BoundBox.XMax, b.Mesh.BoundBox.XMax, 5)
        self.assertGreater(b.Mesh.BoundBox.XMax, 10.0)
        self.assertIn("merged.addMesh(part)", self.consoleText())

        FreeCADGui.Selection.clearSelection()
        FreeCADGui.Selection.addSelection(merged)
        count = len(doc.Objects)
        FreeCADGui.runCommand("Mesh_SplitComponents")
        _pump()
        self.assertEqual(len(doc.Objects), count + 2)
        self.assertIn("getSeparateComponents()", self.consoleText())
        doc.undo()
        self.assertEqual(len(doc.Objects), count)

        def answer(widget):
            if isinstance(widget, QtWidgets.QInputDialog):
                widget.setDoubleValue(3.0)
                widget.accept()

        FreeCADGui.Selection.clearSelection()
        FreeCADGui.Selection.addSelection(a)
        stop = _answer_modals(answer)
        FreeCADGui.runCommand("Mesh_Scale")
        _pump()
        stop()
        self.assertAlmostEqual(a.Mesh.BoundBox.XLength, 6.0, 5)
        self.assertIn("scaled.transform(", self.consoleText())
        doc.undo()
        self.assertAlmostEqual(a.Mesh.BoundBox.XLength, 2.0, 5)

        FreeCADGui.Selection.clearSelection()
        FreeCADGui.Selection.addSelection(a)
        FreeCADGui.runCommand("Mesh_Smoothing")
        _pump()
        self.assertTrue(_press_task_button(QtWidgets.QDialogButtonBox.Ok))
        self.assertIn("smoothed.smooth(Method=", self.consoleText())
