# SPDX-License-Identifier: LGPL-2.1-or-later

# regression tests for TechDraw bug fixes that need no Gui

import math
import os
import runpy
import sys
import tempfile
import zipfile
from xml.etree import ElementTree

import re

import FreeCAD
import Part
import TechDraw
import unittest
from PySide import QtCore
from .TechDrawTestUtilities import createPageWithSVGTemplate


def _wait(msec=1500):
    # without Gui the views are computed synchronously and there is no event loop
    if not QtCore.QCoreApplication.instance():
        return
    loop = QtCore.QEventLoop()
    timer = QtCore.QTimer()
    timer.setSingleShot(True)
    timer.timeout.connect(loop.quit)
    timer.start(msec)
    loop.exec_()


class TechDrawFixesTest(unittest.TestCase):
    def setUp(self):
        self.doc = FreeCAD.newDocument("TDFixes")
        FreeCAD.setActiveDocument("TDFixes")
        self.doc.addObject("Part::Box", "Box")
        self.page = createPageWithSVGTemplate(self.doc)
        self.view = self.doc.addObject("TechDraw::DrawViewPart", "View")
        self.page.addView(self.view)
        self.view.Source = [self.doc.Box]
        self.doc.recompute()
        _wait()

    def tearDown(self):
        for name in list(FreeCAD.listDocuments()):
            FreeCAD.closeDocument(name)

    def testDxfDimensionLineSideIgnoresReferenceOrder(self):
        """GH-25452: the exported dimension line is on the same side of its text for either reference order"""
        import tempfile, os, TechDraw

        verts = self.view.getVisibleVertexes()
        left = min(range(len(verts)), key=lambda i: (verts[i].x, verts[i].y))
        right = max(range(len(verts)), key=lambda i: (verts[i].x, verts[i].y))
        cases = (
            ("DistanceX", [f"Vertex{left}", f"Vertex{right}"]),
            ("DistanceX", [f"Vertex{right}", f"Vertex{left}"]),
            ("DistanceY", [f"Vertex{left}", f"Vertex{right}"]),
            ("DistanceY", [f"Vertex{right}", f"Vertex{left}"]),
        )
        for n, (kind, refs) in enumerate(cases):
            dim = self.doc.addObject("TechDraw::DrawViewDimension", f"Dim{n}")
            dim.Type = kind
            dim.References2D = [(self.view, r) for r in refs]
            self.page.addView(dim)
            dim.X, dim.Y = 3.0 + n, 12.0 + n
        self.doc.recompute()
        _wait()
        path = os.path.join(tempfile.mkdtemp(), "page.dxf")
        TechDraw.writeDXFPage(self.page, path)
        with open(path, encoding="utf-8", errors="replace") as fh:
            lines = [ln.strip() for ln in fh]
        found = {}
        for i, ln in enumerate(lines):
            if ln == "DIMENSION" and lines[i - 1] == "0":
                codes = {}
                k = i + 1
                while k + 1 < len(lines) and lines[k] != "0":
                    codes.setdefault(lines[k], lines[k + 1])
                    k += 2
                found[codes["8"]] = [float(codes[c]) for c in ("10", "20", "11", "21")]
        self.assertEqual(sorted(found), ["Dim0", "Dim1", "Dim2", "Dim3"])
        for name in ("Dim0", "Dim1"):
            line_x, line_y, text_x, text_y = found[name]
            self.assertLess(line_y, text_y, name)
            self.assertAlmostEqual(line_x, text_x, 6, name)
        for name in ("Dim2", "Dim3"):
            line_x, line_y, text_x, text_y = found[name]
            self.assertGreater(line_x, text_x, name)
            self.assertAlmostEqual(line_y, text_y, 6, name)

    def testFindParentPage(self):
        """PIT-P0721: findParentPage returns None for an orphan view and the page otherwise"""
        orphan = self.doc.addObject("TechDraw::DrawViewPart", "Orphan")
        self.assertIsNone(orphan.findParentPage())
        self.assertEqual(self.view.findParentPage().Name, self.page.Name)

    def testPageViewsKeepTheirOwnWrappers(self):
        """PIT-P0706: getViews/getAllViews return the views themselves, not base-type wrappers"""
        for views in (self.page.getViews(), self.page.getAllViews()):
            self.assertIn(self.view.Name, [v.Name for v in views])
            found = [v for v in views if v.Name == self.view.Name][0]
            self.assertIs(found, self.view)
            self.assertTrue(hasattr(found, "getVisibleEdges"))

    def _arcLengths(self):
        lengths = []
        index = 0
        while True:
            try:
                edge = self.view.getEdgeByIndex(index)
            except Exception:
                break
            if edge is None:
                break
            if hasattr(edge.Curve, "Radius"):
                lengths.append(edge.Length)
            index += 1
        return lengths

    def testCosmeticArcSettersKeepTheArc(self):
        """PIT-P0698: setting Radius or Center of a cosmetic arc keeps it an arc with its tag"""
        tag = self.view.makeCosmeticCircleArc(FreeCAD.Vector(0, 0, 0), 10, 0, 90)
        self.doc.recompute()
        edge = self.view.getCosmeticEdge(tag)
        edge.Radius = 20
        self.view.touch()
        self.doc.recompute()
        self.assertEqual(len(self._arcLengths()), 1)
        self.assertAlmostEqual(self._arcLengths()[0], math.pi * 10, 2)
        edge = self.view.getCosmeticEdge(tag)
        edge.Center = FreeCAD.Vector(5, 5, 0)
        self.view.touch()
        self.doc.recompute()
        self.assertAlmostEqual(self._arcLengths()[0], math.pi * 10, 2)
        edge = self.view.getCosmeticEdge(tag)
        self.assertEqual(edge.Tag, tag)
        self.assertAlmostEqual(edge.Radius, 20)
        self.assertAlmostEqual(edge.Center.x, 5)
        self.assertAlmostEqual(edge.Center.y, 5)
        with self.assertRaises(ValueError):
            edge.Radius = 0

    def testClipRefusesProjectionGroupItem(self):
        """GH-22161: a projection group item is not clipped on its own; the whole group can be"""
        group = self.doc.addObject("TechDraw::DrawProjGroup", "ProjGroup")
        self.page.addView(group)
        group.Source = [self.doc.Box]
        group.addProjection("Front")
        group.addProjection("Top")
        top = [v for v in group.Views if v.Type == "Top"][0]
        clip = self.doc.addObject("TechDraw::DrawViewClip", "Clip")
        self.page.addView(clip)
        self.doc.recompute()
        clip.addView(top)
        self.assertEqual(clip.Views, [])
        self.assertIn(top.Name, [v.Name for v in group.Views])
        clip.addView(group)
        self.assertEqual([v.Name for v in clip.Views], [group.Name])

    def testExtentDimUsesViewDocument(self):
        """PIT-P0705: helpers create objects in the view's document, not the active one"""
        FreeCAD.newDocument("TDOther")
        FreeCAD.setActiveDocument("TDOther")
        TechDraw.makeExtentDim(self.view, [], 0)
        self.assertEqual(len(FreeCAD.getDocument("TDOther").Objects), 0)
        self.assertEqual(
            len([o for o in self.doc.Objects if o.isDerivedFrom("TechDraw::DrawViewDimExtent")]), 1
        )

    def testLeaderUsesViewDocument(self):
        """PIT-P0705: makeLeader creates the leader in the view's document"""
        FreeCAD.newDocument("TDOther")
        FreeCAD.setActiveDocument("TDOther")
        pts = [FreeCAD.Vector(50, 50, 0), FreeCAD.Vector(80, 80, 0)]
        TechDraw.makeLeader(self.view, pts, 0, 0)
        self.assertEqual(len(FreeCAD.getDocument("TDOther").Objects), 0)
        self.assertEqual(
            len([o for o in self.doc.Objects if o.isDerivedFrom("TechDraw::DrawLeaderLine")]), 1
        )

    def testDetailComputedOnce(self):
        """PIT-P0707: detail without Gui is made once and reaches Up-to-date"""
        detail = self.doc.addObject("TechDraw::DrawViewDetail", "Detail")
        detail.BaseView = self.view
        detail.Direction = self.view.Direction
        detail.XDirection = self.view.XDirection
        self.page.addView(detail)
        self.doc.recompute()
        _wait()
        self.assertEqual(len(detail.getVisibleEdges()), 4)
        self.assertTrue("Up-to-date" in detail.State)

    def testCenterLineFlipSurvivesSaveLoad(self):
        """PIT-P0690: the Flip flag of a centre line is read back as saved"""
        tag = self.view.makeCenterLine(["Edge0", "Edge2"], 0)
        self.assertIsNotNone(tag)
        self.view.getCenterLine(tag).Flip = True
        self.doc.recompute()
        path = os.path.join(tempfile.mkdtemp(), "flip.FCStd")
        self.doc.saveAs(path)
        FreeCAD.closeDocument(self.doc.Name)
        doc = FreeCAD.openDocument(path)
        self.assertTrue(doc.View.CenterLines[0].Flip)
        doc.View.CenterLines[0].Flip = False
        doc.saveAs(path)
        FreeCAD.closeDocument(doc.Name)
        doc = FreeCAD.openDocument(path)
        self.assertFalse(doc.View.CenterLines[0].Flip)
        self.doc = doc

    def testGeomFormatCloneAndCopy(self):
        """PIT-P0725: GeomFormat.clone() and copy() return a new object"""
        self.view.formatGeometricEdge(0, 1, 0.5, (0.0, 0.0, 0.0, 1.0), 1)
        fmt = self.view.GeomFormats[0]
        for dup in (fmt.clone(), fmt.copy()):
            self.assertIsInstance(dup, type(fmt))

    def testMakeGeomHatchOptionalArgs(self):
        """PIT-P0692: TechDraw.makeGeomHatch(face) accepts omitted pattern arguments"""
        face = self.doc.Box.Shape.Faces[0]
        self.assertIsInstance(TechDraw.makeGeomHatch(face), Part.Compound)

    def testPageAddViewWithoutTemplate(self):
        """PIT-P0702: adding a view to a page that has no template does not throw"""
        page = self.doc.addObject("TechDraw::DrawPage", "NoTemplatePage")
        view = self.doc.addObject("TechDraw::DrawViewPart", "NoTemplateView")
        page.addView(view)
        self.assertEqual(len(page.Views), 1)

    def testProjGroupRejectsNonItemAnchor(self):
        """GH-32829: a projection group whose Anchor is not an item recomputes safely"""
        group = self.doc.addObject("TechDraw::DrawProjGroup", "Group")
        self.page.addView(group)
        group.Source = [self.doc.Box]
        group.Anchor = self.page
        self.doc.recompute()
        self.assertEqual(group.Anchor.Name, self.page.Name)

    def testBalloonOriginLockFollowsLock(self):
        """PIT-P0709: the balloon origin is read-only only while the view is locked"""
        balloon = self.doc.addObject("TechDraw::DrawViewBalloon", "Balloon")
        self.page.addView(balloon)
        balloon.LockPosition = True
        self.assertIn("ReadOnly", balloon.getPropertyStatus("OriginX"))
        balloon.LockPosition = False
        self.assertNotIn("ReadOnly", balloon.getPropertyStatus("OriginX"))
        self.assertNotIn("ReadOnly", balloon.getPropertyStatus("OriginY"))

    def testClipAddViewWithoutPage(self):
        """PIT-P0710: adding a view to a clip that is not on a page does not crash"""
        clip = self.doc.addObject("TechDraw::DrawViewClip", "Clip")
        clip.addView(self.view)
        clip.addView(self.view)  # a second add must not duplicate the view
        self.assertEqual(len(clip.Views), 1)

    def testIsoCountPreferenceIsInteger(self):
        """PIT-P0717: the IsoCount default comes from an integer preference"""
        group = FreeCAD.ParamGet("User parameter:BaseApp/Preferences/Mod/TechDraw/HLR")
        old = group.GetInt("IsoCount", 0)
        group.SetInt("IsoCount", 5)
        try:
            view = self.doc.addObject("TechDraw::DrawViewPart", "IsoView")
            self.assertEqual(view.IsoCount, 5)
        finally:
            group.SetInt("IsoCount", old)

    def testLandmarkDimensionWithoutView(self):
        """PIT-P0729: removing a landmark dimension that has no view does not crash"""
        dim = self.doc.addObject("TechDraw::LandmarkDimension", "Landmark")
        self.doc.removeObject(dim.Name)
        self.assertIsNone(self.doc.getObject("Landmark"))

    def testArchViewUsesItsOwnDocument(self):
        """PIT-P0711: an Arch view recomputes into its own document, not the active one"""
        import Arch

        plane = Arch.makeSectionPlane([self.doc.Box])
        self.doc.recompute()
        view = self.doc.addObject("TechDraw::DrawViewArch", "ArchView")
        self.page.addView(view)
        view.Source = plane
        FreeCAD.newDocument("TDOther")
        FreeCAD.setActiveDocument("TDOther")
        view.touch()
        self.doc.recompute()
        self.assertIn("<svg", view.Symbol)

    def testSvgDashArraysAreWellFormed(self):
        """PIT-P0726: stroke-dasharray values hold only numbers"""
        box = Part.makeBox(10, 10, 10)
        svg = TechDraw.projectToSVG(box, FreeCAD.Vector(1, 1, 1), type="ShowHiddenLines")
        values = re.findall(r'stroke-dasharray="([^"]*)"', svg)
        self.assertTrue(values)
        for value in values:
            self.assertRegex(value, r"^[0-9., ]+$")

    def testDecorateLineWithUnknownEdge(self):
        """decorateLine reports an unknown edge instead of crashing"""
        with self.assertRaises(ValueError):
            self.view.decorateLine("Edge9999", 1, 0.5, (0.0, 0.0, 0.0, 1.0), True)

    def testProjGroupPositionOfMissingView(self):
        """getXYPosition of a projection that is not in the group does not crash"""
        group = self.doc.addObject("TechDraw::DrawProjGroup", "PosGroup")
        self.page.addView(group)
        group.Source = [self.doc.Box]
        group.addProjection("Front")
        self.assertEqual(group.getXYPosition("Top"), FreeCAD.Vector())

    def testNullProjectionDirection(self):
        """a null projection direction raises instead of crashing"""
        box = Part.makeBox(1, 2, 3)
        null = FreeCAD.Vector(0, 0, 0)
        for call in (
            lambda: TechDraw.projectToSVG(box, null),
            lambda: TechDraw.projectToDXF(box, null),
            lambda: TechDraw.project(box, null),
            lambda: TechDraw.findCentroid(box, null),
        ):
            with self.assertRaises(Exception):
                call()

    def testCenterLineAndVertexCloneCopy(self):
        """clone() and copy() of centre lines and cosmetic vertices return new objects"""
        centerLine = self.view.getCenterLine(self.view.makeCenterLine(["Edge0", "Edge2"], 0))
        vertex = self.view.getCosmeticVertex(self.view.makeCosmeticVertex(FreeCAD.Vector(1, 1, 0)))
        for original in (centerLine, vertex):
            for dup in (original.clone(), original.copy()):
                self.assertIsInstance(dup, type(original))

    def testTemplateWithUnreadableSize(self):
        """a template whose size can not be parsed neither throws nor blocks loading"""
        folder = tempfile.mkdtemp()
        svg = os.path.join(folder, "bad.svg")
        with open(svg, "w") as f:
            f.write('<svg xmlns="http://www.w3.org/2000/svg" width="10foo" height="10bar"></svg>')
        page = self.doc.addObject("TechDraw::DrawPage", "BadPage")
        template = self.doc.addObject("TechDraw::DrawSVGTemplate", "BadTemplate")
        template.Template = svg
        page.Template = template
        self.doc.recompute()
        path = os.path.join(folder, "bad.FCStd")
        self.doc.saveAs(path)
        FreeCAD.closeDocument(self.doc.Name)
        self.doc = FreeCAD.openDocument(path)
        self.assertIsNotNone(self.doc.getObject("BadTemplate"))

    def testDraftViewUsesItsOwnDocument(self):
        """a Draft view recomputes into its own document, not the active one"""
        import Draft

        wire = Draft.make_wire([FreeCAD.Vector(0, 0, 0), FreeCAD.Vector(10, 0, 0)])
        self.doc.recompute()
        view = self.doc.addObject("TechDraw::DrawViewDraft", "DraftView")
        self.page.addView(view)
        view.Source = wire
        FreeCAD.newDocument("TDOther")
        FreeCAD.setActiveDocument("TDOther")
        view.touch()
        self.doc.recompute()
        self.assertIn("<svg", view.Symbol)

    def testToleranceUsesNominalUnit(self):
        """GH-29490: a 0.05 mm tolerance next to a 10 mm dimension reads 0.05, not 50"""
        dim = TechDraw.makeExtentDim(self.view, [], 0)
        self.doc.recompute()
        dim.EqualTolerance = True
        dim.OverTolerance = FreeCAD.Units.Quantity("0.05 mm")
        self.doc.recompute()
        text = dim.getText()
        self.assertIn("0.05", text)
        self.assertNotIn("50", text)

    def testMoveViewRecomputesItsOwnDocument(self):
        """moving a view to another page recomputes the view's document, not the active one"""
        _loadTools()
        movers = sys.modules["TechDrawTools.TDToolsMovers"]
        page2 = self.doc.addObject("TechDraw::DrawPage", "Page2")
        page2.Template = self.page.Template
        self.doc.recompute()
        FreeCAD.newDocument("TDOther")
        FreeCAD.setActiveDocument("TDOther")
        movers.moveView(self.view, self.page, page2)
        self.assertIn(self.view, page2.Views)
        self.assertNotIn(self.view, self.page.Views)
        touched = [o.Name for o in self.doc.Objects if "Touched" in o.State]
        self.assertEqual(touched, [])

    def testParametricTemplatePageAcceptsViews(self):
        """a page with a parametric template (no stored size) takes views without throwing"""
        page = self.doc.addObject("TechDraw::DrawPage", "ParamPage")
        page.Template = self.doc.addObject("TechDraw::DrawParametricTemplate", "ParamTemplate")
        view = self.doc.addObject("TechDraw::DrawViewPart", "ParamView")
        page.addView(view)
        self.assertEqual(len(page.Views), 1)

    def testSpreadsheetViewEscapesText(self):
        """PIT-P0720: markup characters in the label and cells are escaped in the SVG"""
        sheet = self.doc.addObject("Spreadsheet::Sheet", "Sheet")
        sheet.set("A1", '\'a<b & "c"')
        self.doc.recompute()
        view = self.doc.addObject("TechDraw::DrawViewSpreadsheet", "SheetView")
        self.page.addView(view)
        view.Source = sheet
        view.CellStart = "A1"
        view.CellEnd = "A1"
        view.Label = 'x<y & "z"'
        self.doc.recompute()
        ElementTree.fromstring(view.Symbol)  # raises if the markup is broken
        self.assertIn("a&lt;b &amp;", view.Symbol)

    def testUndoRestoresCenterLineEdit(self):
        """PIT-P0728: undo gives back the centre line offsets from before the edit"""
        self.doc.UndoMode = 1
        self.view.makeCenterLine(["Edge0", "Edge2"], 0)
        self.doc.recompute()
        self.doc.openTransaction("edit centre line")
        self.view.CenterLines = self.view.CenterLines
        self.view.CenterLines[0].HorizShift = 7.0
        self.doc.commitTransaction()
        self.assertAlmostEqual(self.view.CenterLines[0].HorizShift, 7.0)
        self.doc.undo()
        self.assertAlmostEqual(self.view.CenterLines[0].HorizShift, 0.0)

    def testUndoRestoresCosmeticEdgeEdit(self):
        """PIT-P0728: undo gives back the cosmetic edge format from before the edit"""
        self.doc.UndoMode = 1
        self.view.makeCosmeticLine(FreeCAD.Vector(0, 0, 0), FreeCAD.Vector(5, 5, 0))
        self.doc.recompute()
        weight = self.view.CosmeticEdges[0].Format["weight"]
        self.doc.openTransaction("edit cosmetic edge")
        self.view.CosmeticEdges = self.view.CosmeticEdges
        fmt = dict(self.view.CosmeticEdges[0].Format)
        fmt["weight"] = weight + 1.0
        self.view.CosmeticEdges[0].Format = fmt
        self.doc.commitTransaction()
        self.doc.undo()
        self.assertAlmostEqual(self.view.CosmeticEdges[0].Format["weight"], weight)

    def _lastEdgeEnds(self):
        edges = self.view.getVisibleEdges()
        self.assertEqual(len(edges), 5)
        return sorted(
            (round(p.x, 3), round(p.y, 3))
            for p in (edges[-1].Vertexes[0].Point, edges[-1].Vertexes[-1].Point)
        )

    def testTwoPointCenterLineFollowsMode(self):
        """PIT-P0691: a vertical or horizontal two point centre line is drawn vertical or horizontal"""
        # Vertex0 and Vertex3 are opposite corners of the box view
        tag = self.view.makeCenterLine(["Vertex0", "Vertex3"], 0)
        self.doc.recompute()
        (x1, y1), (x2, y2) = self._lastEdgeEnds()
        self.assertEqual(x1, x2)
        self.assertNotEqual(y1, y2)
        self.view.removeCenterLine(tag)
        self.view.makeCenterLine(["Vertex0", "Vertex3"], 1)
        self.doc.recompute()
        (x1, y1), (x2, y2) = self._lastEdgeEnds()
        self.assertEqual(y1, y2)
        self.assertNotEqual(x1, x2)

    def testOldTwoPointCenterLineKeepsGeometry(self):
        """PIT-P0691: a centre line saved without the format version keeps its old geometry"""
        self.view.makeCenterLine(["Vertex0", "Vertex3"], 0)
        self.doc.recompute()
        folder = tempfile.mkdtemp()
        path = os.path.join(folder, "cl.FCStd")
        self.doc.saveAs(path)
        with zipfile.ZipFile(path) as zin:
            self.assertIn(b'Version="2"', zin.read("Document.xml"))
        old = os.path.join(folder, "old.FCStd")
        with zipfile.ZipFile(path) as zin, zipfile.ZipFile(old, "w") as zout:
            for item in zin.infolist():
                data = zin.read(item.filename)
                if item.filename == "Document.xml":
                    data = data.replace(b' Version="2"', b"")
                zout.writestr(item, data)
        FreeCAD.closeDocument(self.doc.Name)
        self.doc = FreeCAD.openDocument(old)
        self.view = self.doc.View
        self.doc.recompute()
        _wait()
        # the old calculation draws the line perpendicular to the two points
        self.assertEqual(self._lastEdgeEnds(), [(-5.0, -5.0), (5.0, 5.0)])
        resaved = os.path.join(folder, "resaved.FCStd")
        self.doc.saveAs(resaved)
        with zipfile.ZipFile(resaved) as zin:
            self.assertNotIn(b'Version="2"', zin.read("Document.xml"))

    def testImageViewSizeIsLength(self):
        """GH-17066: Width and Height of an image view are lengths and old float files load"""
        image = self.doc.addObject("TechDraw::DrawViewImage", "Image")
        self.page.addView(image)
        image.Width = 42
        image.Height = 21
        self.assertEqual(image.getTypeIdOfProperty("Width"), "App::PropertyLength")
        self.assertEqual(image.getTypeIdOfProperty("Height"), "App::PropertyLength")
        self.assertEqual(image.Width.getValueAs("mm"), 42)
        folder = tempfile.mkdtemp()
        path = os.path.join(folder, "image.FCStd")
        self.doc.saveAs(path)
        old = os.path.join(folder, "old.FCStd")
        with zipfile.ZipFile(path) as zin, zipfile.ZipFile(old, "w") as zout:
            for item in zin.infolist():
                data = zin.read(item.filename)
                if item.filename == "Document.xml":
                    for name in (b"Width", b"Height"):
                        data = data.replace(
                            b'<Property name="%s" type="App::PropertyLength"' % name,
                            b'<Property name="%s" type="App::PropertyFloat"' % name,
                        )
                zout.writestr(item, data)
        FreeCAD.closeDocument(self.doc.Name)
        self.doc = FreeCAD.openDocument(old)
        self.assertEqual(self.doc.Image.Width.getValueAs("mm"), 42)
        self.assertEqual(self.doc.Image.Height.getValueAs("mm"), 21)


def _loadTools():
    """Import the TechDrawTools modules; Gui.addCommand does not exist without a window"""
    import FreeCADGui

    if not hasattr(FreeCADGui, "addCommand"):
        FreeCADGui.addCommand = lambda *args, **kwargs: None
    import importlib

    # the package re-exports classes under the module names, so go through sys.modules
    importlib.import_module("TechDrawTools.CommandAxoLengthDimension")
    importlib.import_module("TechDrawTools.TaskHoleShaftFit")
    importlib.import_module("TechDrawTools.TDToolsMovers")
    return (
        sys.modules["TechDrawTools.CommandAxoLengthDimension"],
        sys.modules["TechDrawTools.TaskHoleShaftFit"],
    )


class TechDrawToolsTest(unittest.TestCase):
    def setUp(self):
        self.axo, self.fit = _loadTools()

    def testIso286NFieldCoversAllRanges(self):
        """PIT-P0787: n6 values cover the whole 0-500 mm range"""
        iso = self.fit.ISO286()
        expected = {2: 0.010, 170: 0.052, 190: 0.060, 420: 0.080}
        for size, upper in expected.items():
            iso.calculate(size, "n", 6)
            self.assertAlmostEqual(iso.getValues()[0], upper, places=6, msg=str(size))
        with self.assertRaises(ValueError):
            iso.calculate(600, "n", 6)

    def testMakePlumbNegativeQuarterTurn(self):
        """PIT-P0784: a -90 degree dimension line is returned as exactly -pi/2"""
        self.assertEqual(self.axo.makePlumb(-math.pi / 2 + 0.001), -math.pi / 2)

    def testFormatValueToSpecWithoutPrecision(self):
        """PIT-P0785: a 'w' format spec without a precision still gives a string"""
        cmd = self.axo.CommandAxoLengthDimension()
        self.assertEqual(cmd._formatValueToSpec(1.5, "%w"), "1.500000")
        self.assertEqual(cmd._formatValueToSpec(1.5, "%.3w"), "1.5")

    def testUpdateLeaderLinesRunsOnce(self):
        """PIT-P0689: running the leader conversion twice only converts once"""
        script = os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            "ConversionUtilities",
            "updateLeaderLines.py",
        )
        if not os.path.exists(script):
            self.skipTest("conversion script is not in the build tree")
        doc = FreeCAD.newDocument("TDLeaders")
        FreeCAD.setActiveDocument(doc.Name)
        try:
            leader = doc.addObject("TechDraw::DrawLeaderLine", "Leader")
            leader.WayPoints = [FreeCAD.Vector(0, 0, 0), FreeCAD.Vector(100, 50, 0)]
            for _ in range(2):
                runpy.run_path(script, init_globals={"FreeCAD": FreeCAD})
            self.assertAlmostEqual(leader.WayPoints[1].x, 10.0)
            self.assertAlmostEqual(leader.WayPoints[1].y, 5.0)
        finally:
            FreeCAD.closeDocument(doc.Name)


if __name__ == "__main__":
    unittest.main()
