# SPDX-License-Identifier: LGPL-2.1-or-later

# window tests for TechDraw commands, task panels and scene items

import unittest

import FreeCAD
import FreeCADGui
from PySide import QtCore, QtGui, QtWidgets

from .TechDrawTestUtilities import createPageWithSVGTemplate


def wait(ms):
    loop = QtCore.QEventLoop()
    QtCore.QTimer.singleShot(ms, loop.quit)
    loop.exec()


class ModalCloser:
    """Closes message boxes and modal dialogs that a command opens, and records their text"""

    def __init__(self, answer=None):
        self.answer = answer
        self.texts = []
        self.timer = QtCore.QTimer()
        self.timer.timeout.connect(self.close)
        self.timer.start(100)

    def close(self):
        w = QtWidgets.QApplication.activeModalWidget()
        if w:
            if isinstance(w, QtWidgets.QMessageBox):
                self.texts.append(w.text())
                if self.answer is not None and w.button(self.answer):
                    w.button(self.answer).click()
                    return
            w.reject()

    def stop(self):
        self.timer.stop()


class TechDrawGuiFixesTest(unittest.TestCase):
    def setUp(self):
        self.doc = FreeCAD.newDocument("TDGuiFixes")
        self.box = self.doc.addObject("Part::Box", "Box")
        self.page = createPageWithSVGTemplate(self.doc)
        self.view = self.doc.addObject("TechDraw::DrawViewPart", "View")
        self.page.addView(self.view)
        self.view.Source = [self.box]
        self.doc.recompute()
        self.page.ViewObject.show()
        self.waitForViews()
        FreeCADGui.Selection.clearSelection()

    def tearDown(self):
        FreeCADGui.Control.closeDialog()
        FreeCADGui.Selection.clearSelection()
        FreeCAD.closeDocument(self.doc.Name)

    def waitForViews(self):
        for _ in range(100):
            wait(100)
            parts = [v for v in self.page.Views if v.isDerivedFrom("TechDraw::DrawViewPart")]
            if all(v.getVisibleEdges() for v in parts):
                break
        wait(200)

    def runCommand(self, name, answer=None):
        closer = ModalCloser(answer)
        try:
            FreeCADGui.runCommand(name)
            wait(300)
        finally:
            closer.stop()
        return closer.texts

    def testEraserMissingVertex(self):
        """PIT-P0758: the cosmetic eraser skips a vertex the view does not have"""
        FreeCADGui.Selection.addSelection(self.doc.Name, self.view.Name, "Vertex999")
        sel = FreeCADGui.Selection.getSelectionEx()
        self.assertEqual(sel[0].SubElementNames, ("Vertex999",))
        self.runCommand("TechDraw_CosmeticEraser")
        self.assertTrue(self.view.isValid())

    def testCosmeticArcNoTransactionLeftOpen(self):
        """PIT-P0761: the cosmetic arc/circle tools leave no transaction open when they do nothing"""
        for cmd in ("TechDraw_ExtensionDrawCosmArc", "TechDraw_ExtensionDrawCosmCircle"):
            FreeCADGui.Selection.clearSelection()
            FreeCADGui.Selection.addSelection(self.doc.Name, self.view.Name, "Vertex0")
            self.assertEqual(len(FreeCADGui.Selection.getSelectionEx()), 1)
            self.runCommand(cmd)
            self.assertIsNone(FreeCAD.getActiveTransaction(), cmd)

    def testCosmeticArcFromThreeVertices(self):
        """PIT-P0761: with enough vertices the arc is made in one undoable step"""
        FreeCADGui.Selection.addSelection(self.view, ["Vertex0", "Vertex1", "Vertex2"])
        before = len(self.view.CosmeticEdges)
        self.runCommand("TechDraw_ExtensionDrawCosmArc")
        self.assertIsNone(FreeCAD.getActiveTransaction())
        self.assertEqual(len(self.view.CosmeticEdges), before + 1)
        self.doc.undo()
        self.assertEqual(len(self.view.CosmeticEdges), before)

    def addPartView(self, name):
        view = self.doc.addObject("TechDraw::DrawViewPart", name)
        self.page.addView(view)
        view.Source = [self.box]
        self.doc.recompute()
        return view

    def testPositionSectionViewIgnoresThreeViews(self):
        """PIT-P0786: three selected views do nothing instead of raising NameError"""
        from TechDrawTools.CommandPositionSectionView import CommandPositionSectionView

        views = [self.view, self.addPartView("View2"), self.addPartView("View3")]
        self.waitForViews()
        before = [(v.X.Value, v.Y.Value) for v in views]
        for v in views:
            FreeCADGui.Selection.addSelection(v)
        CommandPositionSectionView().Activated()
        self.assertEqual([(v.X.Value, v.Y.Value) for v in views], before)
        self.assertIsNone(FreeCAD.getActiveTransaction())

    def testMoveViewIsOneUndoStep(self):
        """PIT-P0783: moving a view to another page happens inside the transaction"""
        from TechDrawTools.TaskMoveView import TaskMoveView

        page2 = self.doc.addObject("TechDraw::DrawPage", "Page2")
        template2 = self.doc.addObject("TechDraw::DrawSVGTemplate", "Template2")
        template2.Template = self.doc.Template.Template
        page2.Template = template2
        self.doc.recompute()
        self.doc.UndoMode = 1
        task = TaskMoveView()
        task.setValues(self.view.Name, self.page.Name, page2.Name)
        task.accept()
        names = lambda page: [v.Name for v in page.Views]
        self.assertIn(self.view.Name, names(page2))
        self.assertNotIn(self.view.Name, names(self.page))
        self.doc.undo()
        self.assertIn(self.view.Name, names(self.page))
        self.assertNotIn(self.view.Name, names(page2))

    def testDecimalAndPrefixToolsTolerateFormatWithoutPrecision(self):
        """PIT-P0760: formats without '%.' are left alone, the others still change"""
        dims = []
        for name, spec in (("DimG", "%g"), ("DimF", "%.2f"), ("DimP", "R%.1f")):
            dim = self.doc.addObject("TechDraw::DrawViewDimension", name)
            dim.Type = "DistanceX"
            dim.References2D = [(self.view, "Edge0")]
            dim.FormatSpec = spec
            self.page.addView(dim)
            dims.append(dim)
        self.doc.recompute()
        for cmd in ("TechDraw_ExtensionIncreaseDecimal", "TechDraw_ExtensionRemovePrefixChar"):
            FreeCADGui.Selection.clearSelection()
            for dim in dims:
                FreeCADGui.Selection.addSelection(dim)
            self.runCommand(cmd)
            self.assertIsNone(FreeCAD.getActiveTransaction(), cmd)
        self.assertEqual([d.FormatSpec for d in dims], ["%g", "%.3f", "%.2f"])

    def testSectionRecoversAfterEmptyCut(self):
        """PIT-P0715: a section whose plane missed the shape updates once the plane is moved back"""
        section = self.doc.addObject("TechDraw::DrawViewSection", "Section")
        self.page.addView(section)
        section.Source = [self.box]
        section.BaseView = self.view
        section.Direction = (0.0, 1.0, 0.0)
        section.SectionNormal = (0.0, 1.0, 0.0)
        section.SectionOrigin = (5.0, -0.5, 5.0)  # the cutting prism covers the whole box
        self.doc.recompute()
        wait(2000)
        self.assertFalse(section.getVisibleEdges())
        section.SectionOrigin = (5.0, 5.0, 5.0)
        self.doc.recompute()
        self.waitForViews()
        self.assertTrue(section.getVisibleEdges())

    def testDeleteProjectionGroupWithBalloon(self):
        """PIT-P0797: deleting a projection group that owns a balloon only reads its items"""
        group = self.doc.addObject("TechDraw::DrawProjGroup", "ProjGroup")
        self.page.addView(group)
        group.Source = [self.box]
        group.addProjection("Front")
        self.doc.recompute()
        balloon = self.doc.addObject("TechDraw::DrawViewBalloon", "Balloon")
        balloon.SourceView = group
        self.page.addView(balloon)
        self.doc.recompute()
        self.waitForViews()
        self.assertIn(balloon.Name, [o.Name for o in group.ViewObject.claimChildren()])
        FreeCADGui.Selection.addSelection(group)
        self.runCommand("Std_Delete", QtWidgets.QMessageBox.Yes)
        self.assertIsNone(self.doc.getObject("ProjGroup"))

    def testBrokenViewTakesLinkedSourcesOfBaseView(self):
        """PIT-P0756: a broken view of a base view keeps its XSource links and recomputes"""
        link = self.doc.addObject("App::Link", "BoxLink")
        link.LinkedObject = self.box
        base = self.doc.addObject("TechDraw::DrawViewPart", "LinkView")
        self.page.addView(base)
        base.XSource = [link]
        lines = []
        for i, x in enumerate((3.0, 6.0)):
            line = self.doc.addObject("Part::Line", "Break%d" % i)
            line.X1, line.Y1, line.Z1 = x, -5.0, 5.0
            line.X2, line.Y2, line.Z2 = x, 15.0, 5.0
            lines.append(line)
        self.doc.recompute()
        self.waitForViews()
        FreeCADGui.Selection.addSelection(base)
        for line in lines:
            FreeCADGui.Selection.addSelection(line)
        self.runCommand("TechDraw_BrokenView")
        broken = [o for o in self.doc.Objects if o.isDerivedFrom("TechDraw::DrawBrokenView")]
        self.assertEqual(len(broken), 1)
        self.assertEqual([o.Name for o in broken[0].XSource], [link.Name])
        self.assertFalse(self.doc.RecomputesFrozen)
        self.assertIsNone(FreeCAD.getActiveTransaction())

    def sceneTexts(self):
        texts = []
        for g in FreeCADGui.getMainWindow().findChildren(QtWidgets.QGraphicsView):
            if g.scene() is None:
                continue
            for item in g.scene().items():
                obj = item.toGraphicsObject()
                if isinstance(obj, QtWidgets.QGraphicsTextItem):
                    texts.append(obj.toPlainText())
        return texts

    def testAnnotationKeepsRunsOfSpaces(self):
        """GH-33863: an annotation keeps several spaces in a row"""
        anno = self.doc.addObject("TechDraw::DrawViewAnnotation", "Anno")
        anno.Text = ["left    right"]
        self.page.addView(anno)
        self.doc.recompute()
        wait(500)
        texts = [t.replace("\u00a0", " ").strip() for t in self.sceneTexts()]
        self.assertIn("left    right", texts)

    def testComplexSectionPanelListsSources(self):
        """PIT-P0778: the complex section panel lists every source, separated by commas"""
        box2 = self.doc.addObject("Part::Box", "Box2")
        self.view.Source = [self.box, box2]
        profile = self.doc.addObject("Part::Line", "Profile")
        profile.X1, profile.Y1, profile.X2, profile.Y2 = -5.0, 5.0, 15.0, 5.0
        dcs = self.doc.addObject("TechDraw::DrawComplexSection", "Complex")
        self.page.addView(dcs)
        dcs.BaseView = self.view
        dcs.Source = self.view.Source
        dcs.CuttingToolWireObject = profile
        dcs.Direction = (0.0, 1.0, 0.0)
        dcs.SectionNormal = (0.0, 1.0, 0.0)
        self.doc.recompute()
        self.waitForViews()
        FreeCADGui.getDocument(self.doc).setEdit(dcs.Name)
        wait(300)
        edit = FreeCADGui.getMainWindow().findChild(QtWidgets.QLineEdit, "leSectionObjects")
        self.assertIsNotNone(edit)
        self.assertEqual(edit.text(), "Box / Box, Box2 / Box2")
        FreeCADGui.Control.closeDialog()

    def testExportPageOfInactiveDocument(self):
        """PIT-P0734: DXF and SVG export write the page of its own document, quotes in the name"""
        import os
        import tempfile

        import TechDrawGui

        tmp = tempfile.mkdtemp()
        other = FreeCAD.newDocument("TDOther")
        FreeCAD.setActiveDocument(other.Name)
        try:
            for ext in ("dxf", "svg"):
                target = os.path.join(tmp, "page 'a'." + ext)
                TechDrawGui.export([self.page], target)
                self.assertTrue(os.path.isfile(target), ext)
                self.assertGreater(os.path.getsize(target), 0, ext)
        finally:
            FreeCAD.closeDocument(other.Name)

    def testSectionPythonViewProvider(self):
        """PIT-P0719: a Python section feature gets the section view provider"""
        obj = self.doc.addObject("TechDraw::DrawViewSectionPython", "PySection")
        self.assertEqual(obj.ViewObject.TypeId, "TechDrawGui::ViewProviderViewSection")

    def testScreenModeAfterClosingAPageDocument(self):
        """OUR-TD-CLOSED-PAGE-OBSERVER: SVG export after closing another document with an open page"""
        import os
        import tempfile

        import TechDrawGui

        other = FreeCAD.newDocument("TDClosed")
        box = other.addObject("Part::Box", "Box")
        page = createPageWithSVGTemplate(other)
        view = other.addObject("TechDraw::DrawViewPart", "View")
        page.addView(view)
        view.Source = [box]
        other.recompute()
        page.ViewObject.show()
        wait(1000)
        FreeCAD.closeDocument(other.Name)
        target = os.path.join(tempfile.mkdtemp(), "after_close.svg")
        # the export toggles the screen mode preference, which every open page view observes
        TechDrawGui.export([self.page], target)
        self.assertTrue(os.path.isfile(target))

    def testRichTextEditorShowsDefaultSize(self):
        """PIT-P0763: the rich text editor's size box shows a real size for text without its own size"""
        anno = self.doc.addObject("TechDraw::DrawRichAnno", "RichAnno")
        anno.AnnoText = "<p>text</p>"
        self.page.addView(anno)
        self.doc.recompute()
        wait(300)
        FreeCADGui.getDocument(self.doc).setEdit(anno.Name)
        wait(300)
        boxes = [
            b
            for b in FreeCADGui.getMainWindow().findChildren(QtWidgets.QComboBox, "f_fontsize")
            if b.count()
        ]
        self.assertTrue(boxes)
        box = boxes[-1]
        self.assertGreater(float(box.currentText() or 0), 0.0, box.currentText())
        FreeCADGui.Control.closeDialog()

    def testRichTextEraseKeepsTypeface(self):
        """GH-28127: erasing all text in the rich text editor keeps the typeface"""
        from PySide6.QtTest import QTest

        anno = self.doc.addObject("TechDraw::DrawRichAnno", "RichAnno")
        anno.AnnoText = ""
        self.page.addView(anno)
        self.doc.recompute()
        wait(300)
        FreeCADGui.getDocument(self.doc).setEdit(anno.Name)
        wait(300)
        edits = FreeCADGui.getMainWindow().findChildren(QtWidgets.QTextEdit, "f_textedit")
        self.assertTrue(edits)
        edit = edits[-1]
        edit.setFocus()
        QTest.keyClicks(edit, "abc")
        typed = edit.currentFont().family()
        for _ in range(4):
            QTest.keyClick(edit, QtCore.Qt.Key_Backspace)
        QTest.keyClicks(edit, "d")
        after = edit.currentFont().family()
        import sys

        sys.stderr.write("GH-28127 families %r %r\n" % (typed, after))
        self.assertEqual(after, typed)
        FreeCADGui.Control.closeDialog()

    def selectedEdgeCount(self, view):
        import TechDrawGui

        scene = TechDrawGui.getSceneForPage(self.page)
        items = [i for i in scene.items() if i.data(0) == "QGIV" and i.data(1) == view.Name]
        self.assertEqual(len(items), 1)
        edges = [c for c in items[0].childItems() if c.type() == 65536 + 19]
        return sum(c.isSelected() for c in edges)

    def testSectionEdgeSelectionIsShown(self):
        """GH-31885: an edge of a section selected from Python is selected in the scene"""
        section = self.doc.addObject("TechDraw::DrawViewSection", "Section")
        self.page.addView(section)
        section.Source = [self.box]
        section.BaseView = self.view
        section.Direction = (0.0, 1.0, 0.0)
        section.SectionNormal = (0.0, 1.0, 0.0)
        section.SectionOrigin = (5.0, 5.0, 5.0)
        self.doc.recompute()
        self.waitForViews()
        for view in (self.view, section):
            FreeCADGui.Selection.clearSelection()
            wait(200)
            self.assertEqual(self.selectedEdgeCount(view), 0)
            FreeCADGui.Selection.addSelection(self.doc.Name, view.Name, "Edge0")
            wait(300)
            self.assertEqual(self.selectedEdgeCount(view), 1, view.Name)
        FreeCADGui.Selection.clearSelection()

    def cosmeticVertexName(self, view, tag):
        for i in range(200):
            cv = view.getCosmeticVertexBySelection("Vertex%d" % i)
            if cv and cv.Tag == tag:
                return "Vertex%d" % i
        return None

    def testDeleteKeyActsOnTheViewThatGetsIt(self):
        """PIT-P0766: Delete on a view removes that view's selected cosmetic vertex"""
        import TechDrawGui

        view2 = self.addPartView("View2")
        self.view.X, view2.X = 80.0, 200.0
        self.doc.recompute()
        self.waitForViews()
        tag1 = self.view.makeCosmeticVertex(FreeCAD.Vector(1, 1, 0))
        tag2 = view2.makeCosmeticVertex(FreeCAD.Vector(2, 2, 0))
        self.doc.recompute()
        self.waitForViews()
        name2 = None
        for _ in range(50):
            name2 = self.cosmeticVertexName(view2, tag2)
            if name2:
                break
            wait(100)
        self.assertIsNotNone(name2, [cv.Tag for cv in view2.CosmeticVertexes])
        FreeCADGui.Selection.addSelection(self.view, "Vertex0")
        FreeCADGui.Selection.addSelection(view2, name2)
        scene = TechDrawGui.getSceneForPage(self.page)
        item = [i for i in scene.items() if i.data(0) == "QGIV" and i.data(1) == view2.Name][0]
        event = QtGui.QKeyEvent(QtCore.QEvent.ShortcutOverride, QtCore.Qt.Key_Delete, QtCore.Qt.NoModifier)
        scene.sendEvent(item, event)
        wait(300)
        self.assertIsNone(view2.getCosmeticVertex(tag2))
        self.assertIsNotNone(self.view.getCosmeticVertex(tag1))
        self.assertIn("Delete cosmetic elements", self.doc.UndoNames)

    def clickTemplateField(self, item, button):
        opened = []

        def close():
            w = QtWidgets.QApplication.activeModalWidget()
            if w:
                opened.append(w.metaObject().className())
                w.reject()

        timer = QtCore.QTimer()
        timer.timeout.connect(close)
        timer.start(100)
        try:
            rect = item.childItems()[0]
            pos = rect.mapToParent(rect.boundingRect().center())
            for kind in (QtCore.QEvent.GraphicsSceneMousePress, QtCore.QEvent.GraphicsSceneMouseRelease):
                event = QtWidgets.QGraphicsSceneMouseEvent(kind)
                event.setButton(button)
                event.setButtons(button if kind == QtCore.QEvent.GraphicsSceneMousePress else QtCore.Qt.NoButton)
                event.setPos(pos)
                event.setScenePos(item.mapToScene(pos))
                item.scene().sendEvent(item, event)
            wait(300)
        finally:
            timer.stop()
        return opened

    def testTemplateFieldOpensOnLeftClickOnly(self):
        """GH-28631: releasing the middle button (end of a pan) over a template field opens nothing"""
        import TechDrawGui

        scene = TechDrawGui.getSceneForPage(self.page)
        fields = [i for i in scene.items() if i.toolTip() == "Updates the text"]
        self.assertTrue(fields)
        self.assertEqual(self.clickTemplateField(fields[0], QtCore.Qt.MiddleButton), [])
        self.assertTrue(self.clickTemplateField(fields[0], QtCore.Qt.LeftButton))

    def testTemplateWithoutFileYetIsQuiet(self):
        """OUR-LOG-09: a page shown before its template has a file reports no 'xml loading error'; fields come later"""
        import TechDrawGui

        report = FreeCADGui.getMainWindow().findChild(QtWidgets.QTextEdit, "Report view")
        before = report.toPlainText().count("xml loading error") if report else 0
        page = self.doc.addObject("TechDraw::DrawPage", "Bare")
        tpl = self.doc.addObject("TechDraw::DrawSVGTemplate", "BareTemplate")
        page.Template = tpl
        self.doc.recompute()
        page.ViewObject.show()
        wait(500)
        self.assertIsNotNone(report)
        self.assertEqual(report.toPlainText().count("xml loading error"), before)
        tpl.Template = self.page.Template.Template
        self.doc.recompute()
        wait(500)
        scene = TechDrawGui.getSceneForPage(page)
        self.assertTrue([i for i in scene.items() if i.toolTip() == "Updates the text"])
        self.doc.removeObject(page.Name)
        wait(300)

    def testDroppedImageIsWellFormedDataUri(self):
        """PIT-P0762: an image dropped into the rich text editor is stored as a PNG data URI"""
        anno = self.doc.addObject("TechDraw::DrawRichAnno", "RichAnno")
        anno.AnnoText = ""
        self.page.addView(anno)
        self.doc.recompute()
        wait(300)
        FreeCADGui.getDocument(self.doc).setEdit(anno.Name)
        wait(300)
        edit = FreeCADGui.getMainWindow().findChildren(QtWidgets.QTextEdit, "f_textedit")[-1]
        image = QtGui.QImage(4, 3, QtGui.QImage.Format_ARGB32)
        image.fill(QtGui.QColor(255, 0, 0, 128))
        data = QtCore.QByteArray()
        buf = QtCore.QBuffer(data)
        buf.open(QtCore.QIODevice.WriteOnly)
        image.save(buf, "JPG")
        buf.close()
        mime = QtCore.QMimeData()
        mime.setImageData(image)
        mime.setData("image/jpeg", data)
        pos = QtCore.QPointF(5, 5)
        for kind in (QtCore.QEvent.DragEnter, QtCore.QEvent.DragMove):
            cls = QtGui.QDragEnterEvent if kind == QtCore.QEvent.DragEnter else QtGui.QDragMoveEvent
            ev = cls(pos.toPoint(), QtCore.Qt.CopyAction, mime, QtCore.Qt.LeftButton, QtCore.Qt.NoModifier)
            QtWidgets.QApplication.sendEvent(edit.viewport(), ev)
        drop = QtGui.QDropEvent(pos, QtCore.Qt.CopyAction, mime, QtCore.Qt.LeftButton, QtCore.Qt.NoModifier)
        QtWidgets.QApplication.sendEvent(edit.viewport(), drop)
        wait(200)
        html = edit.toHtml()
        self.assertIn("data:image/png;base64,", html)
        FreeCADGui.Control.closeDialog()

    def testSectionHideDrawsEveryFace(self):
        """PIT-P0767: CutSurfaceDisplay Hide still draws every section face outline"""
        import Part
        import TechDrawGui

        two = self.doc.addObject("Part::Feature", "TwoBoxes")
        two.Shape = Part.makeCompound(
            [Part.makeBox(10, 10, 10), Part.makeBox(10, 10, 10, FreeCAD.Vector(20, 0, 0))]
        )
        self.view.Source = [two]
        section = self.doc.addObject("TechDraw::DrawViewSection", "Section")
        self.page.addView(section)
        section.Source = [two]
        section.BaseView = self.view
        section.Direction = (0.0, 1.0, 0.0)
        section.SectionNormal = (0.0, 1.0, 0.0)
        section.SectionOrigin = (5.0, 5.0, 5.0)
        section.CutSurfaceDisplay = "Hide"
        self.doc.recompute()
        self.waitForViews()
        wait(1000)
        scene = TechDrawGui.getSceneForPage(self.page)
        item = [i for i in scene.items() if i.data(0) == "QGIV" and i.data(1) == section.Name][0]
        faces = [c for c in item.childItems() if c.type() == 65536 + 20 and c.zValue() == 40]
        self.assertEqual(len(faces), 2)

    def testSectionThroughModelledNptThreadHasCutFace(self):
        """GH-34801: the cut face of a block with a modelled 1/4 NPT thread is found"""
        import Part
        import TechDrawGui

        V = FreeCAD.Vector
        body = self.doc.addObject("PartDesign::Body", "Body")
        sketch = body.newObject("Sketcher::SketchObject", "BlockSketch")
        sketch.AttachmentSupport = (self.doc.getObject("XY_Plane"), [""])
        sketch.MapMode = "FlatFace"
        corners = [V(-12, -12), V(12, -12), V(12, 12), V(-12, 12)]
        for i in range(4):
            sketch.addGeometry(Part.LineSegment(corners[i], corners[(i + 1) % 4]))
        pad = body.newObject("PartDesign::Pad", "Pad")
        pad.Profile = sketch
        pad.Length = 30
        self.doc.recompute()
        top = [i for i, f in enumerate(pad.Shape.Faces, 1) if abs(f.CenterOfMass.z - 30) < 1e-6]
        centre = body.newObject("Sketcher::SketchObject", "HoleSketch")
        centre.AttachmentSupport = (pad, ["Face%d" % top[0]])
        centre.MapMode = "FlatFace"
        centre.addGeometry(Part.Circle(V(0, 0, 0), V(0, 0, 1), 3))
        hole = body.newObject("PartDesign::Hole", "Hole")
        hole.Profile = centre
        hole.ThreadType = "NPT"
        hole.ThreadSize = "1/4"
        hole.Threaded = True
        hole.ModelThread = True
        hole.DepthType = "Dimension"
        hole.Depth = 14.2
        hole.DrillPoint = "Flat"
        self.doc.recompute()
        self.assertTrue(hole.Shape.isValid())

        self.view.Source = [body]
        self.view.Direction = (0.0, 0.0, 1.0)
        section = self.doc.addObject("TechDraw::DrawViewSection", "Section")
        self.page.addView(section)
        section.Source = [body]
        section.BaseView = self.view
        section.Direction = (0.0, 1.0, 0.0)
        section.SectionNormal = (0.0, 1.0, 0.0)
        section.SectionOrigin = (0.0, 0.0, 15.0)
        self.doc.recompute()
        self.waitForViews()
        wait(1500)
        scene = TechDrawGui.getSceneForPage(self.page)
        item = [i for i in scene.items() if i.data(0) == "QGIV" and i.data(1) == section.Name][0]
        faces = [c for c in item.childItems() if c.type() == 65536 + 20 and c.zValue() == 40]
        self.assertGreaterEqual(len(faces), 1)

    def testDimensionArrowStyleNoneDrawsNothing(self):
        """PIT-P0742: with the arrow style preference NONE the dimension arrows are empty"""
        import TechDrawGui

        grp = FreeCAD.ParamGet("User parameter:BaseApp/Preferences/Mod/TechDraw/Dimensions")
        old = grp.GetInt("ArrowStyle", 0)
        grp.SetInt("ArrowStyle", 7)
        try:
            dim = self.doc.addObject("TechDraw::DrawViewDimension", "Dim")
            dim.Type = "DistanceX"
            dim.References2D = [(self.view, "Edge0")]
            self.page.addView(dim)
            self.doc.recompute()
            wait(500)
            scene = TechDrawGui.getSceneForPage(self.page)
            arrows = [i for i in scene.items() if i.type() == 65536 + 9]
            self.assertTrue(arrows)
            for arrow in arrows:
                self.assertTrue(arrow.boundingRect().isEmpty() or arrow.boundingRect().width() < 1e-6,
                                arrow.boundingRect())
        finally:
            grp.SetInt("ArrowStyle", old)

    def testStackOrderReachesImageClipAndBalloon(self):
        """PIT-P0795, PIT-P0799: image, clip and balloon view providers pass StackOrder to the scene"""
        import os

        import TechDrawGui

        image = self.doc.addObject("TechDraw::DrawViewImage", "Image")
        image.ImageFile = os.path.join(os.path.dirname(__file__), "TestImage.png")
        self.page.addView(image)
        clip = self.doc.addObject("TechDraw::DrawViewClip", "Clip")
        self.page.addView(clip)
        balloon = self.doc.addObject("TechDraw::DrawViewBalloon", "Balloon")
        balloon.SourceView = self.view
        self.page.addView(balloon)
        self.doc.recompute()
        wait(500)
        scene = TechDrawGui.getSceneForPage(self.page)
        for obj in (image, clip, balloon):
            items = [i for i in scene.items() if i.data(0) == "QGIV" and i.data(1) == obj.Name]
            self.assertEqual(len(items), 1, obj.Name)
            obj.ViewObject.StackOrder = 7
            wait(100)
            self.assertEqual(items[0].zValue(), 7, obj.Name)

    def testHideViewWithoutPageTab(self):
        """PIT-P0796: hiding a view whose page tab is closed still makes it invisible"""
        page2 = createPageWithSVGTemplate(self.doc)
        view2 = self.doc.addObject("TechDraw::DrawViewPart", "Hidden")
        page2.addView(view2)
        view2.Source = [self.box]
        self.doc.recompute()
        wait(300)
        self.assertTrue(view2.ViewObject.Visibility)
        view2.ViewObject.hide()
        self.assertFalse(view2.ViewObject.Visibility)

    def testSymbolSizeFollowsScale(self):
        """PIT-P0768, PIT-P0738: a symbol is drawn at its scale and centred on its position"""
        import os

        import TechDrawGui

        with open(os.path.join(os.path.dirname(__file__), "TestSymbol.svg"), encoding="utf-8") as f:
            svg = f.read()
        symbols = []
        for name, scale in (("Sym1", 1.0), ("Sym2", 2.0)):
            sym = self.doc.addObject("TechDraw::DrawViewSymbol", name)
            sym.Symbol = svg
            sym.ScaleType = "Custom"
            sym.Scale = scale
            sym.X, sym.Y = (100.0, 100.0) if scale == 1.0 else (200.0, 100.0)
            self.page.addView(sym)
            symbols.append(sym)
        self.doc.recompute()
        wait(500)
        scene = TechDrawGui.getSceneForPage(self.page)
        rects = []
        for sym in symbols:
            item = [i for i in scene.items() if i.data(0) == "QGIV" and i.data(1) == sym.Name][0]
            svgs = [c for c in scene.items() if c.type() == 65536 + 5 and item.isAncestorOf(c)]
            self.assertEqual(len(svgs), 1, sym.Name)
            rect = svgs[0].sceneBoundingRect()
            rects.append(rect)
            centre = item.scenePos()
            self.assertAlmostEqual(rect.center().x(), centre.x(), delta=rect.width() * 0.05)
            self.assertAlmostEqual(rect.center().y(), centre.y(), delta=rect.height() * 0.05)
        self.assertAlmostEqual(rects[1].width() / rects[0].width(), 2.0, places=2)

    def testVectorEditCollapseHidesFields(self):
        """PIT-P0804: collapsing the view direction editor hides its fields; the read-out is read-only"""
        profile = self.doc.addObject("Part::Line", "Profile2")
        profile.X1, profile.Y1, profile.X2, profile.Y2 = -5.0, 5.0, 15.0, 5.0
        dcs = self.doc.addObject("TechDraw::DrawComplexSection", "Complex2")
        self.page.addView(dcs)
        dcs.BaseView = self.view
        dcs.Source = self.view.Source
        dcs.CuttingToolWireObject = profile
        dcs.Direction = (0.0, 1.0, 0.0)
        dcs.SectionNormal = (0.0, 1.0, 0.0)
        self.doc.recompute()
        self.waitForViews()
        FreeCADGui.getDocument(self.doc).setEdit(dcs.Name)
        wait(300)
        editor = FreeCADGui.getMainWindow().findChild(QtWidgets.QWidget, "VectorEdit")
        self.assertIsNotNone(editor)
        button = editor.findChild(QtWidgets.QToolButton, "tbExpand")
        readout = editor.findChild(QtWidgets.QLineEdit, "leVectorDisplay")
        self.assertTrue(readout.isReadOnly())
        button.setChecked(True)
        field = editor.findChild(QtWidgets.QWidget, "dsbX")
        self.assertIsNotNone(field)
        self.assertTrue(field.isVisibleTo(editor))
        button.setChecked(False)
        self.assertFalse(field.isVisibleTo(editor))
        FreeCADGui.Control.closeDialog()


    def viewItem(self, view):
        import TechDrawGui

        scene = TechDrawGui.getSceneForPage(self.pageOf(view))
        return [i for i in scene.items() if i.data(0) == "QGIV" and i.data(1) == view.Name][0]

    def pageOf(self, view):
        for o in view.InList:
            if o.isDerivedFrom("TechDraw::DrawPage"):
                return o
        return self.page

    def dragView(self, view, dx, dy):
        """Move the scene item as a drag does, then let go of it"""
        item = self.viewItem(view)
        item.setPos(item.pos() + QtCore.QPointF(dx, dy))
        event = QtWidgets.QGraphicsSceneMouseEvent(QtCore.QEvent.GraphicsSceneMouseRelease)
        event.setButton(QtCore.Qt.LeftButton)
        event.setButtons(QtCore.Qt.NoButton)
        item.scene().sendEvent(item, event)
        wait(200)

    def balloonLineGap(self, balloon):
        """Distance between the arrow tip and the end of the balloon leader line"""
        item = self.viewItem(balloon)
        paths = [c for c in item.childItems() if isinstance(c, QtWidgets.QGraphicsPathItem)]
        arrow = [c for c in paths if not c.pos().isNull()][0]
        lines = [c for c in paths if c.pos().isNull() and c.path().elementCount() == 3]
        gaps = []
        for pi in lines:
            path = pi.path()
            last = path.elementAt(path.elementCount() - 1)
            end = pi.mapToItem(item, QtCore.QPointF(last.x, last.y))
            tip = arrow.pos()
            gaps.append(((end.x() - tip.x()) ** 2 + (end.y() - tip.y()) ** 2) ** 0.5)
        return gaps

    def testBalloonLineTrimmedForEveryEndType(self):
        """PIT-P0749: the balloon leader stops short of the arrow body for every arrow type, not only the pyramid"""
        balloon = self.doc.addObject("TechDraw::DrawViewBalloon", "Balloon")
        balloon.SourceView = self.view
        self.page.addView(balloon)
        balloon.OriginX = 5.0
        balloon.OriginY = 5.0
        balloon.X = 40.0
        balloon.Y = 25.0
        self.doc.recompute()
        wait(300)
        gap = {}
        for name, end_type in (("tick", 2), ("open", 1), ("arrow", 0), ("triangle", 6)):
            balloon.EndType = end_type
            self.doc.recompute()
            wait(300)
            gaps = self.balloonLineGap(balloon)
            self.assertEqual(len(gaps), 1, (name, gaps))
            gap[name] = gaps[0]
        self.assertAlmostEqual(gap["tick"], 0.0, delta=0.01)
        self.assertGreater(gap["arrow"], 0.1)
        self.assertAlmostEqual(gap["open"] * 5, gap["arrow"], delta=0.05 * gap["arrow"])
        self.assertAlmostEqual(gap["triangle"], 2 * gap["arrow"], delta=0.05 * gap["arrow"])
        # dragging the balloon keeps the trim and writes the new position to the balloon
        balloon.EndType = 0
        self.doc.recompute()
        wait(300)
        x0 = balloon.X.Value
        item = self.viewItem(balloon)
        label = [c for c in item.childItems() if not isinstance(c, QtWidgets.QGraphicsPathItem) and not c.pos().isNull()][0]
        label.grabMouse()
        label.setPos(label.pos() + QtCore.QPointF(60.0, 0.0))
        event = QtWidgets.QGraphicsSceneMouseEvent(QtCore.QEvent.GraphicsSceneMouseRelease)
        event.setButton(QtCore.Qt.LeftButton)
        event.setButtons(QtCore.Qt.NoButton)
        event.setScreenPos(QtCore.QPoint(60, 0))
        event.setButtonDownScreenPos(QtCore.Qt.LeftButton, QtCore.QPoint(0, 0))
        item.scene().sendEvent(label, event)
        wait(300)
        self.assertNotAlmostEqual(balloon.X.Value, x0, delta=1.0)
        wait(300)
        gaps = self.balloonLineGap(balloon)
        self.assertEqual(len(gaps), 1)
        self.assertAlmostEqual(gaps[0], gap["arrow"], delta=0.05 * gap["arrow"])

    def testDragWritesToTheViewsOwnDocumentAndUndoes(self):
        """PIT-P0750, GH-28298: a drag moves the view of a page in a background document, and undo reverts it"""
        other = FreeCAD.newDocument("TDGuiOther")
        try:
            FreeCAD.setActiveDocument(other.Name)
            self.doc.UndoMode = 1
            x0, y0 = self.view.X.Value, self.view.Y.Value
            self.dragView(self.view, 60.0, 40.0)
            self.assertNotAlmostEqual(self.view.X.Value, x0, delta=1.0)
            self.assertNotAlmostEqual(self.view.Y.Value, y0, delta=1.0)
            self.assertIn("Drag view", self.doc.UndoNames)
            self.doc.undo()
            self.assertAlmostEqual(self.view.X.Value, x0, delta=0.01)
            self.assertAlmostEqual(self.view.Y.Value, y0, delta=0.01)
        finally:
            FreeCAD.closeDocument(other.Name)


    def circleEdgeName(self, view, tag):
        for i in range(200):
            try:
                ce = view.getCosmeticEdgeBySelection("Edge%d" % i)
            except ValueError:
                continue
            if ce and ce.Tag == tag:
                return "Edge%d" % i
        return None

    def testCosmeticCircleEditTask(self):
        """PIT-P0777: the cosmetic circle tool opens its panel on a cosmetic circle and accepts it"""
        tag = self.view.makeCosmeticCircle(FreeCAD.Vector(5, 5, 0), 3.0)
        self.doc.recompute()
        self.waitForViews()
        name = None
        for _ in range(50):
            name = self.circleEdgeName(self.view, tag)
            if name:
                break
            wait(100)
        self.assertIsNotNone(name)
        FreeCADGui.Selection.addSelection(self.view, name)
        texts = self.runCommand("TechDraw_CosmeticCircle")
        self.assertEqual(texts, [])
        self.assertTrue(FreeCADGui.Control.activeDialog())
        FreeCADGui.Control.activeTaskDialog().accept()
        wait(300)
        self.assertFalse(FreeCADGui.Control.activeDialog())
        self.assertEqual(len(self.view.CosmeticEdges), 1)

    def testDeletePageWarnsOnlyWhenNotEmpty(self):
        """PIT-P0800: deleting a page with only its template is silent, with a view it asks first"""
        page2 = self.doc.addObject("TechDraw::DrawPage", "PageWithView")
        template2 = self.doc.addObject("TechDraw::DrawSVGTemplate", "Template2")
        template2.Template = self.doc.Template.Template
        page2.Template = template2
        self.doc.recompute()
        view2 = self.doc.addObject("TechDraw::DrawViewPart", "ViewOnPage2")
        page2.addView(view2)
        view2.Source = [self.box]
        self.doc.recompute()
        FreeCADGui.Selection.clearSelection()
        FreeCADGui.Selection.addSelection(page2)
        texts = self.runCommand("Std_Delete", QtWidgets.QMessageBox.No)
        self.assertTrue(any("page is not empty" in t for t in texts), texts)
        self.assertIsNotNone(self.doc.getObject("PageWithView"))
        # an empty page (template only) goes without the question
        page3 = self.doc.addObject("TechDraw::DrawPage", "EmptyPage")
        template3 = self.doc.addObject("TechDraw::DrawSVGTemplate", "Template3")
        template3.Template = self.doc.Template.Template
        page3.Template = template3
        self.doc.recompute()
        FreeCADGui.Selection.clearSelection()
        FreeCADGui.Selection.addSelection(page3)
        texts = self.runCommand("Std_Delete", QtWidgets.QMessageBox.No)
        self.assertFalse(any("page is not empty" in t for t in texts), texts)
        self.assertIsNone(self.doc.getObject("EmptyPage"))

    def testCompassAdvanceEmitsOnce(self):
        """PIT-P0803: a click on the compass advance button reports the new angle once"""
        section = self.doc.addObject("TechDraw::DrawViewSection", "Section")
        self.page.addView(section)
        section.Source = [self.box]
        section.BaseView = self.view
        section.Direction = (0.0, 1.0, 0.0)
        section.SectionNormal = (0.0, 1.0, 0.0)
        section.SectionOrigin = (5.0, 5.0, 5.0)
        self.doc.recompute()
        self.waitForViews()
        FreeCADGui.getDocument(self.doc).setEdit(section.Name)
        wait(300)
        compass = FreeCADGui.getMainWindow().findChild(QtWidgets.QWidget, "Compass")
        self.assertIsNotNone(compass)
        got = []
        QtCore.QObject.connect(compass, QtCore.SIGNAL("angleChanged(double)"), got.append)
        compass.findChild(QtWidgets.QPushButton, "pbCWAdvance").click()
        wait(200)
        FreeCADGui.Control.closeDialog()
        self.assertEqual(len(got), 1, got)


    def makeComplexSection(self, name, profile):
        dcs = self.doc.addObject("TechDraw::DrawComplexSection", name)
        self.page.addView(dcs)
        dcs.BaseView = self.view
        dcs.Source = self.view.Source
        dcs.CuttingToolWireObject = profile
        dcs.Direction = (0.0, 1.0, 0.0)
        dcs.SectionNormal = (0.0, 1.0, 0.0)
        self.doc.recompute()
        self.waitForViews()
        wait(1000)
        return dcs

    def testComplexSectionProfileInsideAPartIsLocated(self):
        """GH-33766: a profile inside a placed App::Part cuts where it is drawn, not at its local position"""
        flat = self.doc.addObject("Part::Line", "FlatProfile")
        flat.X1, flat.Y1, flat.X2, flat.Y2 = -5.0, 5.0, 15.0, 5.0
        reference = self.makeComplexSection("RefSection", flat)
        part = self.doc.addObject("App::Part", "Holder")
        part.Placement = FreeCAD.Placement(FreeCAD.Vector(0, 5, 0), FreeCAD.Rotation())
        inner = self.doc.addObject("Part::Line", "InnerProfile")
        inner.X1, inner.Y1, inner.X2, inner.Y2 = -5.0, 0.0, 15.0, 0.0
        part.addObject(inner)
        self.doc.recompute()
        moved = self.makeComplexSection("PartSection", inner)
        self.assertGreater(len(reference.getVisibleEdges()), 0)
        self.assertEqual(len(moved.getVisibleEdges()), len(reference.getVisibleEdges()))


    def testBitmapHatchSetsNoQtBrushWarning(self):
        """GH-26802: a bitmap hatch on a face is drawn without Qt's invalid TexturePattern warning"""
        import os
        import TechDrawGui

        messages = []
        previous = QtCore.qInstallMessageHandler(lambda kind, ctx, text: messages.append(text))
        try:
            hatch = self.doc.addObject("TechDraw::DrawHatch", "Hatch")
            hatch.Source = (self.view, ["Face0"])
            image = QtGui.QImage(8, 8, QtGui.QImage.Format_RGB32)
            image.fill(QtGui.QColor("red"))
            png = os.path.join(FreeCAD.getUserCachePath(), "td_bitmap_hatch.png")
            self.assertTrue(image.save(png))
            hatch.HatchPattern = png
            self.doc.recompute()
            self.waitForViews()
            wait(1000)
            scene = TechDrawGui.getSceneForPage(self.page)
            item = [i for i in scene.items() if i.data(0) == "QGIV" and i.data(1) == self.view.Name][0]
            self.assertTrue(item.childItems())
            QtCore.qWarning("TexturePattern probe")
        finally:
            QtCore.qInstallMessageHandler(previous)
        self.assertEqual([m for m in messages if "TexturePattern" in m], ["TexturePattern probe"])


    def testAxoDimensionPlumbAngleAndPreferredUnit(self):
        """PIT-P0789, GH-30684: the axo dimension snaps -90 degrees to plumb and shows the user's length unit"""
        import math
        from TechDrawTools.CommandAxoLengthDimension import makePlumb

        self.assertAlmostEqual(makePlumb(-math.pi / 2 + 0.001), -math.pi / 2)
        self.assertAlmostEqual(makePlumb(math.pi / 2 - 0.001), math.pi / 2)
        schemas = FreeCAD.Units.listSchemas()
        imperial = [i for i, n in enumerate(schemas) if "Imperial" in n and "Decimal" in n]
        self.assertTrue(imperial, schemas)
        old = FreeCAD.Units.getSchema()
        try:
            FreeCAD.Units.setSchema(imperial[0])
            self.view.Direction = (1.0, 1.0, 1.0)
            self.view.Scale = 1.0
            self.doc.recompute()
            self.waitForViews()
            wait(500)
            FreeCADGui.Selection.clearSelection()
            names = []
            for i in range(self.view.getVisibleEdges().__len__()):
                names.append("Edge%d" % i)
            FreeCADGui.Selection.addSelection(self.view, names[:2])
            before = len(self.page.Views)
            FreeCADGui.runCommand("TechDraw_AxoLengthDimension")
            wait(500)
            dims = [v for v in self.page.Views if v.isDerivedFrom("TechDraw::DrawViewDimension")]
            self.assertTrue(dims, "no dimension made")
            self.assertTrue(any(d.Arbitrary for d in dims))
            text = [d.FormatSpec for d in dims if d.Arbitrary][0]
            self.assertTrue(text and "mm" not in text, text)
        finally:
            FreeCAD.Units.setSchema(old)


    def brokenWidth(self, direction):
        """x extent of the visible edges of a broken view of the box seen from direction"""
        import Part

        import Part

        sketch = self.doc.addObject("Sketcher::SketchObject", "Brk%d" % int(direction.y))
        sketch.Placement = FreeCAD.Placement(FreeCAD.Vector(0, 5, 0), FreeCAD.Rotation(FreeCAD.Vector(1, 0, 0), 90))
        for x in (3.0, 6.0):
            sketch.addGeometry(Part.LineSegment(FreeCAD.Vector(x, -5, 0), FreeCAD.Vector(x, 15, 0)))
        lines = [sketch]
        self.doc.recompute()
        FreeCADGui.Selection.clearSelection()
        FreeCADGui.Selection.addSelection(self.box)
        for line in lines:
            FreeCADGui.Selection.addSelection(line)
        self.runCommand("TechDraw_BrokenView")
        broken = [o for o in self.doc.Objects if o.isDerivedFrom("TechDraw::DrawBrokenView")][-1]
        broken.Direction = direction
        self.doc.recompute()
        for _ in range(50):
            wait(100)
            if broken.getVisibleEdges():
                break
        box = FreeCAD.BoundBox()
        for e in broken.getVisibleEdges():
            box.add(e.BoundBox)
        return box.XLength, broken

    def testBrokenViewWidthDoesNotDependOnTheViewSide(self):
        """PIT-P0697: seen from the back (X reversed) the broken view is as wide as seen from the front"""
        front, brokenFront = self.brokenWidth(FreeCAD.Vector(0, -1, 0))
        self.assertGreater(front, 0.0)
        self.assertAlmostEqual(front, 10.0 - 3.0 + brokenFront.Gap.Value, delta=0.01)
        FreeCADGui.Selection.clearSelection()
        back, brokenBack = self.brokenWidth(FreeCAD.Vector(0, 1, 0))
        self.assertAlmostEqual(back, 10.0 - 3.0 + brokenBack.Gap.Value, delta=0.01)


    def testRichAnnotationOfAViewSitsAtItsOffset(self):
        """PIT-P0765: a rich annotation that belongs to a view is a child of that view's item at (X, -Y)"""
        import TechDrawGui

        anno = self.doc.addObject("TechDraw::DrawRichAnno", "Anno")
        self.page.addView(anno)
        anno.AnnoParent = self.view
        anno.X, anno.Y = 20.0, 10.0
        anno.AnnoText = "note"
        self.doc.recompute()
        self.waitForViews()
        wait(500)
        scene = TechDrawGui.getSceneForPage(self.page)
        parentItem = self.viewItem(self.view)
        item = [i for i in scene.items() if i.data(0) == "QGIV" and i.data(1) == anno.Name][0]
        self.assertEqual(item.parentItem(), parentItem)
        # scene units are 1/Rez of a millimetre
        pos = item.pos()
        self.assertAlmostEqual(pos.x(), 20.0 * 10.0, delta=1.0, msg=str(pos))
        self.assertAlmostEqual(pos.y(), -10.0 * 10.0, delta=1.0, msg=str(pos))


    def testRichTextEditorStartsInTheLabelFont(self):
        """GH-28129: a rich text annotation is drawn in the label font of the preferences"""
        import TechDrawGui

        anno = self.doc.addObject("TechDraw::DrawRichAnno", "AnnoFont")
        self.page.addView(anno)
        anno.AnnoText = "note"
        self.doc.recompute()
        self.waitForViews()
        wait(500)
        family = FreeCAD.ParamGet("User parameter:BaseApp/Preferences/Mod/TechDraw/Labels").GetString(
            "LabelFont", "osifont"
        )
        scene = TechDrawGui.getSceneForPage(self.page)
        item = [i for i in scene.items() if i.data(0) == "QGIV" and i.data(1) == anno.Name][0]
        fams = []
        for child in item.childItems():
            obj = child.toGraphicsObject()
            if isinstance(obj, QtWidgets.QGraphicsTextItem):
                fams.append((obj.font().family(), obj.document().defaultFont().family(), obj.toPlainText()))
        self.assertIn((family, family, "note"), fams)


    def wheelScale(self, delta):
        """scale of the page view after one wheel click of the given direction"""
        import TechDrawGui

        scene = TechDrawGui.getSceneForPage(self.page)
        view = [v for v in FreeCADGui.getMainWindow().findChildren(QtWidgets.QGraphicsView) if v.scene() == scene][0]
        before = view.transform().m11()
        center = QtCore.QPointF(view.viewport().rect().center())
        event = QtGui.QWheelEvent(
            center,
            view.viewport().mapToGlobal(center.toPoint()),
            QtCore.QPoint(0, 0),
            QtCore.QPoint(0, delta),
            QtCore.Qt.NoButton,
            QtCore.Qt.NoModifier,
            QtCore.Qt.NoScrollPhase,
            False,
        )
        QtWidgets.QApplication.sendEvent(view.viewport(), event)
        wait(20)
        return view.transform().m11() / before

    def testInvertZoomPreferenceReachesThePageView(self):
        """PIT-P0770: changing View/InvertZoom turns the wheel direction of an open page"""
        group = FreeCAD.ParamGet("User parameter:BaseApp/Preferences/View")
        old = group.GetBool("InvertZoom", True)
        try:
            group.SetBool("InvertZoom", False)
            wait(100)
            plain = self.wheelScale(120)
            group.SetBool("InvertZoom", True)
            wait(100)
            inverted = self.wheelScale(120)
        finally:
            group.SetBool("InvertZoom", old)
        self.assertNotAlmostEqual(plain, 1.0, delta=0.001)
        self.assertEqual(plain > 1.0, inverted < 1.0, (plain, inverted))

    def testZoomInStopsAtAMaximumScale(self):
        """GH-29074: wheel zoom stops at a maximum magnification (Qt crashes drawing text far beyond it)"""
        import TechDrawGui

        scene = TechDrawGui.getSceneForPage(self.page)
        view = [v for v in FreeCADGui.getMainWindow().findChildren(QtWidgets.QGraphicsView) if v.scene() == scene][0]
        biggest = 0.0
        for delta in (120, -120):
            for _ in range(80):
                self.wheelScale(delta)
                biggest = max(biggest, view.transform().m11())
        self.assertLessEqual(biggest, 120.0)
        self.assertGreater(biggest, 20.0)


    def testLockUnlockToggleWorksOnAnySortOfView(self):
        """GH-25133: Lock/Unlock View toggles LockPosition of views that are not part views"""
        symbol = self.doc.addObject("TechDraw::DrawViewSymbol", "SymbolView")
        self.page.addView(symbol)
        self.doc.recompute()
        for view in (symbol, self.view):
            FreeCADGui.Selection.clearSelection()
            FreeCADGui.Selection.addSelection(view)
            before = view.LockPosition
            self.runCommand("TechDraw_ExtensionLockUnlockView")
            self.assertEqual(view.LockPosition, not before, view.Name)


    def testPdfExportOfAnUnopenedPageAndDeleteWithDimension(self):
        """OUR-BIM-10: a page that was never opened exports to PDF; deleting a page with a dimension works"""
        import os
        import tempfile

        import TechDrawGui

        page2 = self.doc.addObject("TechDraw::DrawPage", "Unopened")
        template2 = self.doc.addObject("TechDraw::DrawSVGTemplate", "UnopenedTemplate")
        template2.Template = self.doc.Template.Template
        page2.Template = template2
        view2 = self.doc.addObject("TechDraw::DrawViewPart", "UnopenedView")
        page2.addView(view2)
        view2.Source = [self.box]
        self.doc.recompute()
        dim = self.doc.addObject("TechDraw::DrawViewDimension", "UnopenedDim")
        dim.Type = "Distance"
        dim.References2D = [(view2, "Edge0")]
        page2.addView(dim)
        self.doc.recompute()
        target = os.path.join(tempfile.mkdtemp(), "unopened.pdf")
        TechDrawGui.exportPageAsPdf(page2, target)
        self.assertTrue(os.path.isfile(target))
        self.assertGreater(os.path.getsize(target), 0)
        svg = os.path.join(os.path.dirname(target), "unopened.svg")
        page3 = self.doc.addObject("TechDraw::DrawPage", "UnopenedToo")
        template3 = self.doc.addObject("TechDraw::DrawSVGTemplate", "UnopenedTemplate3")
        template3.Template = self.doc.Template.Template
        page3.Template = template3
        self.doc.recompute()
        TechDrawGui.exportPageAsSvg(page3, svg)
        self.assertTrue(os.path.isfile(svg))
        FreeCADGui.Selection.clearSelection()
        FreeCADGui.Selection.addSelection(page2)
        self.runCommand("Std_Delete", QtWidgets.QMessageBox.Yes)
        self.assertIsNone(self.doc.getObject("Unopened"))


    def testDeletingAViewRemovesItsHatchAndDimension(self):
        """OUR-BIM-10: removing a view takes its hatch and its dimensions with it (the removal commands used {} for %s)"""
        import os

        hatch = self.doc.addObject("TechDraw::DrawHatch", "ViewHatch")
        hatch.Source = (self.view, ["Face0"])
        hatch.HatchPattern = os.path.join(FreeCAD.getResourceDir(), "Mod", "TechDraw", "Patterns", "cross.svg")
        dim = self.doc.addObject("TechDraw::DrawViewDimension", "ViewDim")
        dim.Type = "Distance"
        dim.References2D = [(self.view, "Edge0")]
        self.page.addView(dim)
        self.doc.recompute()
        self.waitForViews()
        self.doc.removeObject(self.view.Name)
        wait(200)
        self.assertIsNone(self.doc.getObject("ViewHatch"))
        self.assertIsNone(self.doc.getObject("ViewDim"))


    def testDeletePageWhileViewsCompute(self):
        """GH-33900: removing a page right after opening, while its views still compute, does not abort"""
        import os
        import tempfile

        import Part

        plate = Part.makeBox(80, 60, 8)
        for x, y in ((15, 15), (65, 15), (15, 45), (65, 45), (40, 30)):
            plate = plate.cut(Part.makeCylinder(5, 8, FreeCAD.Vector(x, y, 0)))
        part = self.doc.addObject("Part::Feature", "Plate")
        part.Shape = plate
        for i, direction in enumerate(((0, 0, 1), (0, -1, 0), (0, 1, 0), (0, 0, -1), (1, 1, 1), (-1, -1, 1))):
            view = self.doc.addObject("TechDraw::DrawViewPart", f"Plate{i}")
            self.page.addView(view)
            view.Source = [part]
            view.Direction = FreeCAD.Vector(*direction)
        self.doc.recompute()
        self.waitForViews()
        path = os.path.join(tempfile.mkdtemp(), "gh33900.FCStd")
        self.doc.saveAs(path)
        pageName = self.page.Name
        FreeCAD.closeDocument(self.doc.Name)
        self.doc = FreeCAD.newDocument("TDGuiFixes")
        try:
            for delay in (0, 20, 50, 100, 200, 400):
                doc = FreeCAD.openDocument(path)
                doc.getObject(pageName).ViewObject.show()
                wait(delay)
                doc.removeObject(pageName)
                wait(50)
                self.assertIsNone(doc.getObject(pageName))
                FreeCAD.closeDocument(doc.Name)
                wait(50)
        finally:
            os.remove(path)
            os.rmdir(os.path.dirname(path))


    def testDimensionToolSurvivesDeletedView(self):
        """GH-30006: the dimension tool drops its dimension when its view is deleted while it runs"""
        import TechDrawGui

        verts = self.view.getVisibleVertexes()
        left = min(range(len(verts)), key=lambda i: (verts[i].x, verts[i].y))
        right = max(range(len(verts)), key=lambda i: (verts[i].x, verts[i].y))
        FreeCADGui.Selection.addSelection(self.view, [f"Vertex{left}", f"Vertex{right}"])
        scene = TechDrawGui.getSceneForPage(self.page)
        page = [v for v in FreeCADGui.getMainWindow().findChildren(QtWidgets.QGraphicsView) if v.scene() == scene][0]
        FreeCADGui.runCommand("TechDraw_Dimension")
        wait(300)
        self.assertTrue(self.doc.findObjects("TechDraw::DrawViewDimension"))
        self.doc.removeObject(self.view.Name)
        wait(100)
        for x in (50, 80, 120):
            pos = QtCore.QPointF(x, x)
            move = QtGui.QMouseEvent(
                QtCore.QEvent.MouseMove, pos, page.viewport().mapToGlobal(pos.toPoint()),
                QtCore.Qt.NoButton, QtCore.Qt.NoButton, QtCore.Qt.NoModifier,
            )
            QtWidgets.QApplication.sendEvent(page.viewport(), move)
            wait(50)
        key = QtGui.QKeyEvent(QtCore.QEvent.KeyPress, QtCore.Qt.Key_Escape, QtCore.Qt.NoModifier)
        QtWidgets.QApplication.sendEvent(page, key)
        wait(200)
        for dim in self.doc.findObjects("TechDraw::DrawViewDimension"):
            self.assertTrue(dim.isValid())

if __name__ == "__main__":
    unittest.main()
