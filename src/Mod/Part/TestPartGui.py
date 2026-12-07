# SPDX-License-Identifier: LGPL-2.1-or-later

# **************************************************************************
#   Copyright (c) 2011 Juergen Riegel <FreeCAD@juergen-riegel.net>        *
#                                                                         *
#   This file is part of the FreeCAD CAx development system.              *
#                                                                         *
#   This program is free software; you can redistribute it and/or modify  *
#   it under the terms of the GNU Lesser General Public License (LGPL)    *
#   as published by the Free Software Foundation; either version 2 of     *
#   the License, or (at your option) any later version.                   *
#   for detail see the LICENCE text file.                                 *
#                                                                         *
#   FreeCAD is distributed in the hope that it will be useful,            *
#   but WITHOUT ANY WARRANTY; without even the implied warranty of        *
#   MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the         *
#   GNU Library General Public License for more details.                  *
#                                                                         *
#   You should have received a copy of the GNU Library General Public     *
#   License along with FreeCAD; if not, write to the Free Software        *
#   Foundation, Inc., 59 Temple Place, Suite 330, Boston, MA  02111-1307  *
#   USA                                                                   *
# **************************************************************************

import os
import sys
import unittest
import FreeCAD
import FreeCADGui
import Part
import PartGui
import Sketcher
from PySide import QtCore, QtWidgets


def findDockWidget(name):
    """Get a dock widget by name"""
    mw = FreeCADGui.getMainWindow()
    dws = mw.findChildren(QtWidgets.QDockWidget)
    for dw in dws:
        if dw.objectName() == name:
            return dw
    return None


"""
#---------------------------------------------------------------------------
# define the test cases to test the FreeCAD Part module
#---------------------------------------------------------------------------
"""
from parttests.ColorPerFaceTest import ColorPerFaceTest
from parttests.ColorTransparencyTest import ColorTransparencyTest
from parttests.TaskFaceAppearancesTest import TaskFaceAppearancesGuiTest
from parttests.PartFixesGuiTest import PartFixesGuiTest  # noqa: F401


# class PartGuiTestCases(unittest.TestCase):
#    def setUp(self):
#        self.Doc = FreeCAD.newDocument("PartGuiTest")
#
#    def testBoxCase(self):
#        self.Box = self.Doc.addObject('Part::SketchObject','SketchBox')
#        self.Box.addGeometry(Part.LineSegment(App.Vector(-99.230339,36.960674,0),App.Vector(69.432587,36.960674,0)))
#        self.Box.addGeometry(Part.LineSegment(App.Vector(69.432587,36.960674,0),App.Vector(69.432587,-53.196629,0)))
#        self.Box.addGeometry(Part.LineSegment(App.Vector(69.432587,-53.196629,0),App.Vector(-99.230339,-53.196629,0)))
#        self.Box.addGeometry(Part.LineSegment(App.Vector(-99.230339,-53.196629,0),App.Vector(-99.230339,36.960674,0)))
#
#    def tearDown(self):
#        #closing doc
#        FreeCAD.closeDocument("PartGuiTest")
class PartGuiViewProviderTestCases(unittest.TestCase):
    def setUp(self):
        self.Doc = FreeCAD.newDocument("PartGuiTest")

    def testCanDropObject(self):
        # https://github.com/FreeCAD/FreeCAD/pull/6850
        box = self.Doc.addObject("Part::Box", "Box")
        with self.assertRaises(TypeError):
            box.ViewObject.canDragObject(0)
        with self.assertRaises(TypeError):
            box.ViewObject.canDropObject(0)
        box.ViewObject.canDropObject()
        with self.assertRaises(TypeError):
            box.ViewObject.dropObject(box, 0)

    def tearDown(self):
        # closing doc
        FreeCAD.closeDocument("PartGuiTest")


class ProjectionOnSurfaceTestCases(unittest.TestCase):
    def setUp(self):
        self.Doc = FreeCAD.newDocument("ProjectionOnSurface")

    def testSketchInternalFaceAsSupportFace(self):
        sketch = self.Doc.addObject("Sketcher::SketchObject", "Sketch")
        sketch.MakeInternals = True
        sketch.addGeometry(
            [
                Part.LineSegment(FreeCAD.Vector(0, 0), FreeCAD.Vector(10, 0)),
                Part.LineSegment(FreeCAD.Vector(10, 0), FreeCAD.Vector(10, 10)),
                Part.LineSegment(FreeCAD.Vector(10, 10), FreeCAD.Vector(0, 10)),
                Part.LineSegment(FreeCAD.Vector(0, 10), FreeCAD.Vector(0, 0)),
            ],
            False,
        )
        self.Doc.recompute()

        FreeCADGui.activateWorkbench("PartWorkbench")
        FreeCADGui.updateGui()
        FreeCADGui.runCommand("Part_ProjectionOnSurface")
        FreeCADGui.updateGui()

        taskDialog = FreeCADGui.Control.activeTaskDialog()
        self.assertIsNotNone(taskDialog)
        supportButton = None
        for widget in taskDialog.getDialogContent():
            supportButton = widget.findChild(QtWidgets.QPushButton, "pushButtonAddProjFace")
            if supportButton:
                break
        self.assertIsNotNone(supportButton)
        supportButton.click()
        FreeCADGui.Selection.addSelection(sketch, "InternalFace1")

        projection = self.Doc.getObject("Projection")
        self.assertIsNotNone(projection)
        self.assertEqual(projection.SupportFace[0], sketch)
        self.assertEqual(projection.SupportFace[1], ["InternalFace1"])

    def tearDown(self):
        FreeCADGui.Selection.clearSelection()
        guiDocument = FreeCADGui.getDocument("ProjectionOnSurface")
        if FreeCADGui.Control.activeDialog(guiDocument):
            FreeCADGui.Control.closeDialog(guiDocument)
        FreeCAD.closeDocument("ProjectionOnSurface")


class PartMirrorGuiTestCases(unittest.TestCase):
    def setUp(self):
        self.Doc = FreeCAD.newDocument("PartMirrorGuiTest")

    def tearDown(self):
        if FreeCADGui.Control.activeDialog():
            FreeCADGui.Control.closeDialog()
        FreeCADGui.Selection.clearSelection()
        FreeCAD.closeDocument(self.Doc.Name)

    def mirrorBoxWithLabel(self, label):
        if not FreeCAD.GuiUp:
            self.skipTest("This test requires a graphical user interface (GUI).")

        box = self.Doc.addObject("Part::Box", "Box")
        box.Label = label
        self.Doc.recompute()

        FreeCADGui.Selection.clearSelection()
        FreeCADGui.Selection.addSelection(self.Doc.Name, box.Name)
        FreeCADGui.runCommand("Part_Mirror")
        self.assertTrue(FreeCADGui.Control.activeDialog(), "Part Mirror task dialog did not open.")

        FreeCADGui.Control.activeTaskDialog().accept()
        QtWidgets.QApplication.processEvents()

        mirrors = [obj for obj in self.Doc.Objects if obj.isDerivedFrom("Part::Mirroring")]
        self.assertEqual(1, len(mirrors))
        return mirrors[0].Label

    def testMirrorLabelWithUnicodeIsNotDoubleEscaped(self):
        self.assertEqual("caf\u00e9 (Mirror #1)", self.mirrorBoxWithLabel("caf\u00e9"))

    def testMirrorLabelEscapesQuotesBeforePythonCommand(self):
        label = 'a");print("Erasing your hard drive, please stand by....")'
        self.assertEqual(f"{label} (Mirror #1)", self.mirrorBoxWithLabel(label))

    def testMirrorLabelWithNewlinesIsNotMangled(self):
        label = "a\nb\nc"
        self.assertEqual(f"{label} (Mirror #1)", self.mirrorBoxWithLabel(label))


class SectionCutTestCases(unittest.TestCase):
    def setUp(self):
        self.Doc = FreeCAD.newDocument("SectionCut")

    def testOpenDialog(self):
        box = self.Doc.addObject("Part::Box", "SectionCutBoxX")
        comp = self.Doc.addObject("Part::Compound", "SectionCutCompound")
        comp.Links = box
        grp = self.Doc.addObject("App::DocumentObjectGroup", "SectionCutX")
        grp.addObject(comp)
        self.Doc.recompute()

        self.closePanel(self.openPanel())

    def openPanel(self):
        FreeCADGui.runCommand("Part_SectionCut")
        QtWidgets.QApplication.processEvents()
        dw = findDockWidget("Section cutting")
        self.assertIsNotNone(dw, "No section cutting panel found")
        return dw

    def closePanel(self, dw):
        box = dw.findChild(QtWidgets.QDialogButtonBox)
        box.button(QtWidgets.QDialogButtonBox.Close).click()
        QtWidgets.QApplication.processEvents()
        QtCore.QCoreApplication.sendPostedEvents(None, QtCore.QEvent.DeferredDelete)
        self.assertIsNone(findDockWidget("Section cutting"))

    def testOpenDialogForBoxAndReopenWithCut(self):
        self.Doc.addObject("Part::Box", "Box")
        self.Doc.recompute()
        dw = self.openPanel()
        dw.findChild(QtWidgets.QGroupBox, "groupBoxX").setChecked(True)
        QtWidgets.QApplication.processEvents()
        self.assertIsNotNone(self.Doc.getObject("SectionCutX"))
        self.closePanel(dw)
        self.closePanel(self.openPanel())

    # PIT-P0545
    def testCutLinkGetsNestedContainerPlacements(self):
        outer = self.Doc.addObject("App::Part", "Outer")
        inner = self.Doc.addObject("App::Part", "Inner")
        outer.addObject(inner)
        box = self.Doc.addObject("Part::Box", "Box")
        inner.addObject(box)
        outer.Placement = FreeCAD.Placement(FreeCAD.Vector(10, 0, 0), FreeCAD.Rotation())
        inner.Placement = FreeCAD.Placement(FreeCAD.Vector(0, 5, 0), FreeCAD.Rotation(0, 0, 90))
        self.Doc.recompute()
        dw = self.openPanel()
        dw.findChild(QtWidgets.QGroupBox, "groupBoxX").setChecked(True)
        QtWidgets.QApplication.processEvents()
        links = [
            o for o in self.Doc.Objects if o.isDerivedFrom("App::Link") and o.LinkedObject == box
        ]
        self.assertEqual(len(links), 1)
        expected = outer.Placement.multiply(inner.Placement)
        self.assertTrue(links[0].Placement.isSame(expected, 1e-9), links[0].Placement)
        self.closePanel(dw)

    def tearDown(self):
        FreeCAD.closeDocument("SectionCut")


class ActivePartGuiTestCases(unittest.TestCase):
    def setUp(self):
        self.Doc = FreeCAD.newDocument("ActivePart")
        FreeCADGui.activateWorkbench("PartWorkbench")

    def testResultOfOperandsInActivePartJoinsIt(self):
        """GH-22797: results of Part commands were left at the document root"""
        doc = self.Doc
        part = doc.addObject("App::Part", "Part")
        inside = [doc.addObject("Part::Box", "In") for _ in range(4)]
        for box in inside:
            part.addObject(box)
        outside = [doc.addObject("Part::Box", "Out") for _ in range(2)]
        doc.recompute()
        FreeCADGui.activeView().setActiveObject("part", part)

        def run(command, operands):
            known = set(doc.Objects)
            FreeCADGui.Selection.clearSelection()
            for operand in operands:
                FreeCADGui.Selection.addSelection(operand)
            FreeCADGui.runCommand(command)
            doc.recompute()
            return [o for o in doc.Objects if o not in known]

        cut = run("Part_Cut", inside[:2])
        self.assertEqual(len(cut), 1)
        self.assertIn(cut[0], part.Group)
        compound = run("Part_Compound", inside[2:])
        self.assertEqual(len(compound), 1)
        self.assertIn(compound[0], part.Group)
        # one step back takes the result out again and removes it
        doc.undo()
        self.assertEqual(len([o for o in part.Group if o.TypeId == "Part::Compound"]), 0)
        # a sketch on a plane of the Part's own origin belongs to the Part too
        plane = [o for o in part.Origin.OriginFeatures if o.Role == "XY_Plane"][0]
        doc.openTransaction("Sketch")
        sketch = doc.addObject("Sketcher::SketchObject", "Sketch")
        sketch.AttachmentSupport = [(plane, "")]
        sketch.MapMode = "FlatFace"
        doc.commitTransaction()
        self.assertIn(sketch, part.Group)
        # operands outside the active Part: the result stays where they are
        fuse = run("Part_Fuse", outside)
        self.assertEqual(len(fuse), 1)
        self.assertNotIn(fuse[0], part.Group)
        self.assertEqual(fuse[0].InList, [])

    def tearDown(self):
        FreeCADGui.Selection.clearSelection()
        FreeCAD.closeDocument(self.Doc.Name)


class ControlPointsGuiTestCases(unittest.TestCase):
    def setUp(self):
        self.Doc = FreeCAD.newDocument("ControlPoints")

    def testControlPointsFollowLocationOfSubShape(self):
        """PIT-P0528: control points of a placed edge inside a compound were drawn unplaced"""
        from pivy import coin

        curve = Part.BSplineCurve()
        curve.buildFromPoles(
            [FreeCAD.Vector(0, 0, 0), FreeCAD.Vector(1, 2, 0), FreeCAD.Vector(3, 0, 0)]
        )
        edge = curve.toShape()
        edge.Placement.Base = FreeCAD.Vector(100, 0, 0)
        spline = self.Doc.addObject("Part::Spline", "Spline")
        spline.Shape = Part.Compound([edge])
        spline.Placement.Base = FreeCAD.Vector(0, 50, 0)
        self.Doc.recompute()
        spline.ViewObject.ControlPoints = True
        search = coin.SoSearchAction()
        search.setType(coin.SoType.fromName("SoFCControlPoints"))
        search.setSearchingAll(True)
        search.apply(spline.ViewObject.RootNode)
        path = search.getPath()
        self.assertIsNotNone(path)
        coordinates = path.getNodeFromTail(1).getChild(0)
        first = coordinates.point.getValues()[0].getValue()
        # in the coordinate system of the object: the edge's own location, not the object's
        self.assertAlmostEqual(first[0], 100.0, places=5)
        self.assertAlmostEqual(first[1], 0.0, places=5)

    def tearDown(self):
        FreeCAD.closeDocument(self.Doc.Name)


class SplitFeaturesGuiTestCases(unittest.TestCase):
    def setUp(self):
        self.Doc = FreeCAD.newDocument("SplitFeatures")

    def testDatumOperandsStayVisible(self):
        """GH-32651: Slice, Boolean fragments and XOR hid the datum plane used for the cut"""
        import BOPTools.SplitFeatures as SplitFeatures

        commands = (
            (SplitFeatures.cmdCreateSliceFeature, {"name": "Slice", "mode": "Split"}),
            (SplitFeatures.cmdCreateBooleanFragmentsFeature, {"name": "BF", "mode": "Standard"}),
            (SplitFeatures.cmdCreateXORFeature, {"name": "XOR"}),
        )
        for command, arguments in commands:
            box = self.Doc.addObject("Part::Box", "Box")
            datum = self.Doc.addObject("Part::DatumPlane", "DatumPlane")
            datum.Placement.Base = FreeCAD.Vector(0, 0, 5)
            self.Doc.recompute()
            FreeCADGui.Selection.clearSelection()
            FreeCADGui.Selection.addSelection(box)
            FreeCADGui.Selection.addSelection(datum)
            command(**arguments)
            self.Doc.recompute()
            self.assertFalse(box.ViewObject.Visibility, arguments["name"])
            self.assertTrue(datum.ViewObject.Visibility, arguments["name"])

    def tearDown(self):
        FreeCADGui.Selection.clearSelection()
        FreeCAD.closeDocument("SplitFeatures")
