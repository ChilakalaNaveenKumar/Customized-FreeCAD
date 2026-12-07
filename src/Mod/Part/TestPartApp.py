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

import FreeCAD, unittest, Part
import copy
import math
import warnings
from FreeCAD import Units
from FreeCAD import Base

App = FreeCAD

from parttests.BindingFixTests import (
    PartBindingFixTests,
    PartPythonFixTests,
    PartBindingFixTests2,
    PartBiArcTests,
    PartScaleFailureTests,
    PartFaceCutHolesTests,
    PartMoreFixTests,
    PartShellAddTests,
    PartFilletAPITests,
    PartRefineFeatureTests,
    PartGeom2dErrorTests,
    PartShowAndFacetsTests,
    PartPlateSurfaceCurvesTests,
    PartCompoundConnectTests,
    PartSewShapeToleranceTests,
    PartEmptyShapeRestoreTests,
    PartMeasureSplineCircleTests,
    PartSurfaceToAnalyticTests,
    PartOffset2DOuterWireTests,
    PartAttachAcrossContainersTests,
)
from parttests.AttachFrameTests import (
    PartAttachContainerFrameTests,
    PartAttachWarningNameTests,
    PartAttachLcsDatumTests,
)
from parttests.StepWriteTests import PartStepWriteTests
from parttests.BRep_tests import BRepTests
from parttests.Geom2d_tests import Geom2dTests
from parttests.regression_tests import RegressionTests
from parttests.TopoShapeListTest import TopoShapeListTest
from parttests.TopoShapeTest import TopoShapeTest
from parttests.TestLinkArrayCircular import TestLinkArrayCircular
from parttests.TestLinkArrayLinear import TestLinkArrayLinear
from parttests.TestLinkArrayPath import TestLinkArrayPath
from parttests.TestLinkArrayPoint import TestLinkArrayPoint
from parttests.TestPartMirror import TestPartMirroringRegression
from parttests.TestFaceMakerUnifiedPlanar import *
from parttests.TestFaceMakerUnifiedNonPlanar import *


# ---------------------------------------------------------------------------
# define the test cases to test the FreeCAD Part module
# ---------------------------------------------------------------------------
def getCoincidentVertexes(vtx1, vtx2):
    pairs = []
    tol = Part.Precision.confusion()
    for i in vtx1:
        for j in vtx2:
            if i.Point.distanceToPoint(j.Point) < tol:
                pairs.append((i, j))

    return pairs


class PartTestCases(unittest.TestCase):
    def setUp(self):
        self.Doc = FreeCAD.newDocument("PartTest")

    def testBoxCase(self):
        self.Box = self.Doc.addObject("Part::Box", "Box")
        self.Doc.recompute()
        self.assertEqual(len(self.Box.Shape.Faces), 6)

    def testIssue2985(self):
        v1 = App.Vector(0.0, 0.0, 0.0)
        v2 = App.Vector(10.0, 0.0, 0.0)
        v3 = App.Vector(10.0, 0.0, 10.0)
        v4 = App.Vector(0.0, 0.0, 10.0)
        edge1 = Part.makeLine(v1, v2)
        edge2 = Part.makeLine(v2, v3)
        edge3 = Part.makeLine(v3, v4)
        edge4 = Part.makeLine(v4, v1)
        result = Part.makeFilledFace([edge1, edge2, edge3, edge4])
        self.Doc.addObject("Part::Feature", "Face").Shape = result
        self.assertTrue(isinstance(result.Surface, Part.BSplineSurface))

    def testDeprecatedInsertWarningDoesNotCreateDocument(self):
        document_name = "DeprecatedPartInsertTest"
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("error", DeprecationWarning)
                with self.assertRaises(DeprecationWarning):
                    Part.insert("missing.step", document_name)
            self.assertNotIn(document_name, FreeCAD.listDocuments())
        finally:
            if document_name in FreeCAD.listDocuments():
                FreeCAD.closeDocument(document_name)

    def testDeprecatedInsertWarningIncludesLifecycle(self):
        document_name = "DeprecatedPartInsertMessageTest"
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("error", DeprecationWarning)
                with self.assertRaises(DeprecationWarning) as caught:
                    Part.insert("missing.step", document_name)
            self.assertEqual(
                str(caught.exception),
                "Method 'Part.insert' is deprecated since FreeCAD 26.3 and will be removed in "
                "FreeCAD 27.2; use Import.insert instead.",
            )
        finally:
            if document_name in FreeCAD.listDocuments():
                FreeCAD.closeDocument(document_name)

    def tearDown(self):
        # closing doc
        FreeCAD.closeDocument("PartTest")
        # print ("omit closing document for debugging")


class PartTestBSplineCurve(unittest.TestCase):
    def setUp(self):
        self.Doc = FreeCAD.newDocument("PartTest")

        poles = [[0, 0, 0], [1, 1, 0], [2, 0, 0]]
        self.spline = Part.BSplineCurve()
        self.spline.buildFromPoles(poles)

        poles = [[0, 0, 0], [1, 1, 0], [2, 0, 0], [1, -1, 0]]
        self.nurbs = Part.BSplineCurve()
        self.nurbs.buildFromPolesMultsKnots(poles, (3, 1, 3), (0, 0.5, 1), False, 2)

    def testProperties(self):
        self.assertEqual(self.spline.Continuity, "CN")
        self.assertEqual(self.spline.Degree, 2)
        self.assertEqual(self.spline.EndPoint, App.Vector(2, 0, 0))
        self.assertEqual(self.spline.FirstParameter, 0.0)
        self.assertEqual(self.spline.FirstUKnotIndex, 1)
        self.assertEqual(self.spline.KnotSequence, [0.0, 0.0, 0.0, 1.0, 1.0, 1.0])
        self.assertEqual(self.spline.LastParameter, 1.0)
        self.assertEqual(self.spline.LastUKnotIndex, 2)
        max_degree = self.spline.MaxDegree
        self.assertEqual(self.spline.NbKnots, 2)
        self.assertEqual(self.spline.NbPoles, 3)
        self.assertEqual(self.spline.StartPoint, App.Vector(0.0, 0.0, 0.0))

    def testGetters(self):
        """only check if the function doesn't crash"""
        self.spline.getKnot(1)
        self.spline.getKnots()
        self.spline.getMultiplicities()
        self.spline.getMultiplicity(1)
        self.spline.getPole(1)
        self.spline.getPoles()
        self.spline.getPolesAndWeights()
        self.spline.getResolution(0.5)
        self.spline.getWeight(1)
        self.spline.getWeights()

    def testSetters(self):
        spline = copy.copy(self.spline)
        spline.setKnot(1, 0.1)
        spline.setPeriodic()
        spline.setNotPeriodic()
        # spline.setKnots()
        # spline.setOrigin(2)   # not working?
        self.spline.setPole(1, App.Vector([1, 0, 0]))  # first parameter 0 gives occ error

    def testIssue2671(self):
        if "BUILD_SPREADSHEET" in FreeCAD.__cmake__:
            self.Doc = App.newDocument("Issue2671")
            Box = self.Doc.addObject("Part::Box", "Box")
            Mirroring = self.Doc.addObject("Part::Mirroring", "Mirroring")
            Spreadsheet = self.Doc.addObject("Spreadsheet::Sheet", "Spreadsheet")
            Mirroring.Source = Box
            Mirroring.Base = (8, 5, 25)
            Mirroring.Normal = (0.5, 0.2, 0.9)
            Spreadsheet.set("A1", "=Mirroring.Base.x")
            Spreadsheet.set("B1", "=Mirroring.Base.y")
            Spreadsheet.set("C1", "=Mirroring.Base.z")
            Spreadsheet.set("A2", "=Mirroring.Normal.x")
            Spreadsheet.set("B2", "=Mirroring.Normal.y")
            Spreadsheet.set("C2", "=Mirroring.Normal.z")
            self.Doc.recompute()
            self.assertEqual(Spreadsheet.A1, Units.Quantity("8 mm"))
            self.assertEqual(Spreadsheet.B1, Units.Quantity("5 mm"))
            self.assertEqual(Spreadsheet.C1, Units.Quantity("25 mm"))
            self.assertEqual(Spreadsheet.A2, Units.Quantity("0.5 mm"))
            self.assertEqual(Spreadsheet.B2, Units.Quantity("0.2 mm"))
            self.assertEqual(Spreadsheet.C2, Units.Quantity("0.9 mm"))
            App.closeDocument("Issue2671")

    def testIssue2876(self):
        if "BUILD_SPREADSHEET" in FreeCAD.__cmake__:
            self.Doc = App.newDocument("Issue2876")
            Cylinder = self.Doc.addObject("Part::Cylinder", "Cylinder")
            Cylinder.Radius = 5
            Pipe = self.Doc.addObject("Part::Thickness", "Pipe")
            Pipe.Faces = (Cylinder, ["Face2", "Face3"])
            Pipe.Mode = 1
            Pipe.Value = -1  # negative wall thickness
            Spreadsheet = self.Doc.addObject("Spreadsheet::Sheet", "Spreadsheet")
            Spreadsheet.set("A1", "Pipe OD")
            Spreadsheet.set("B1", "Pipe WT")
            Spreadsheet.set("C1", "Pipe ID")
            Spreadsheet.set("A2", "=2*Cylinder.Radius")
            Spreadsheet.set("B2", "=-Pipe.Value")
            Spreadsheet.set("C2", "=2*(Cylinder.Radius + Pipe.Value)")
            self.Doc.recompute()
            self.assertEqual(Spreadsheet.B2, Units.Quantity("1 mm"))
            self.assertEqual(Spreadsheet.C2, Units.Quantity("8 mm"))
            App.closeDocument("Issue2876")

    def testSubElements(self):
        box = Part.makeBox(1, 1, 1)
        with self.assertRaises(ValueError):
            box.getElement("InvalidName")
        with self.assertRaises(ValueError):
            box.getElement("Face6_abc")
        # getSubTopoShape now catches this before it gets to OCC, so the error changes:
        # with self.assertRaises(Part.OCCError):
        with self.assertRaises(IndexError):
            box.getElement("Face7")

    def tearDown(self):
        # closing doc
        FreeCAD.closeDocument("PartTest")


class PartTestCurveToNurbs(unittest.TestCase):
    def testCircleToNurbs(self):
        mat = Base.Matrix()
        mat.rotateX(1)
        mat.rotateY(1)
        mat.rotateZ(1)

        circle = Part.Circle()
        circle.Radius = 5

        circle.transform(mat)
        nurbs = circle.toNurbs()
        self.assertEqual(circle.value(0), nurbs.value(0))

        arc = circle.trim(0, 2)
        nurbs = arc.toNurbs()
        self.assertEqual(circle.value(0), nurbs.value(0))

        spline = circle.toBSpline()
        self.assertAlmostEqual(circle.value(0).distanceToPoint(spline.value(0)), 0)

    def testEllipseToNurbs(self):
        mat = Base.Matrix()
        mat.rotateX(1)
        mat.rotateY(1)
        mat.rotateZ(1)

        ellipse = Part.Ellipse()
        ellipse.MajorRadius = 5
        ellipse.MinorRadius = 3

        ellipse.transform(mat)
        nurbs = ellipse.toNurbs()
        self.assertEqual(ellipse.value(0), nurbs.value(0))

        arc = ellipse.trim(0, 2)
        nurbs = arc.toNurbs()
        self.assertEqual(ellipse.value(0), nurbs.value(0))

        spline = ellipse.toBSpline()
        self.assertAlmostEqual(ellipse.value(0).distanceToPoint(spline.value(0)), 0)


class PartTestBSplineSurface(unittest.TestCase):
    def testTorusToSpline(self):
        to = Part.Toroid()
        bs = to.toBSpline()
        bs.setUPeriodic()
        bs.setVPeriodic()
        self.assertGreater(len(bs.UKnotSequence), 0)
        self.assertGreater(len(bs.VKnotSequence), 0)

    def testBounds(self):
        to = Part.Toroid()
        bs = to.toBSpline()
        self.assertAlmostEqual(bs.bounds()[1], 2 * math.pi)
        self.assertAlmostEqual(bs.bounds()[3], 2 * math.pi)
        bs.scaleKnotsToBounds(0.0, 1.0, 0.0, 1.0)
        self.assertAlmostEqual(bs.bounds()[1], 1.0)
        self.assertAlmostEqual(bs.bounds()[3], 1.0)


class PartTestNormals(unittest.TestCase):
    def setUp(self):
        self.face = Part.makePlane(1, 1)

    def testFaceNormal(self):
        self.assertEqual(self.face.normalAt(0, 0), Base.Vector(0, 0, 1))
        self.assertEqual(self.face.Surface.normal(0, 0), Base.Vector(0, 0, 1))

    def testReverseOrientation(self):
        self.face.reverse()
        self.assertEqual(self.face.normalAt(0, 0), Base.Vector(0, 0, -1))
        self.assertEqual(self.face.Surface.normal(0, 0), Base.Vector(0, 0, 1))

    def testPlacement(self):
        self.face.reverse()
        self.face.Placement.Rotation.Angle = 1
        self.face.Placement.Rotation.Axis = (1, 1, 1)
        vec = Base.Vector(-0.63905, 0.33259, -0.69353)
        self.assertGreater(self.face.normalAt(0, 0).dot(vec), 0.9999)
        self.assertLess(self.face.Surface.normal(0, 0).dot(vec), -0.9999)

    def tearDown(self):
        pass


class PartTestShapeRotate(unittest.TestCase):
    def testPlacement(self):
        tol = 1e-12

        box = Part.makeBox(1, 1, 1)
        box.Placement.Base = Base.Vector(10, 10, 10)
        box.rotate((0, 0, 0), (0, 0, 1), 90)

        p1 = Base.Placement()
        p1.Base = Base.Vector(10, 10, 10)

        p2 = Base.Placement()
        p2.Rotation.Angle = math.radians(90)
        self.assertTrue(box.Placement.isSame(p2 * p1, tol))

        p3 = p1.copy()
        p3.rotate((0, 0, 0), (0, 0, 1), 90)
        self.assertTrue(p3.isSame(p1 * p2, tol))
        self.assertFalse(box.Placement.isSame(p3, tol))

        p4 = p1.copy()
        p4.rotate((0, 0, 0), (0, 0, 1), 90, True)
        self.assertTrue(p4.isSame(p2 * p1, tol))
        self.assertTrue(box.Placement.isSame(p4, tol))


class PartTestCircle2D(unittest.TestCase):
    def testValidCircle(self):
        p1 = App.Base.Vector2d(0.01, 0.01)
        p2 = App.Base.Vector2d(0.02, 0.02)
        p3 = App.Base.Vector2d(0.01, -0.01)
        Part.Geom2d.Circle2d.getCircleCenter(p1, p2, p3)

    def testCollinearPoints(self):
        p1 = App.Base.Vector2d(0.01, 0.01)
        p2 = App.Base.Vector2d(0.02, 0.02)
        p3 = App.Base.Vector2d(0.04, 0.0399)
        with self.assertRaises(ValueError):
            Part.Geom2d.Circle2d.getCircleCenter(p1, p2, p3)


class PartTestCone(unittest.TestCase):
    def testderivatives(self):
        def get_dn(surface, u, v):
            pos = surface.value(u, v)
            v10 = surface.getDN(u, v, 1, 0)
            v01 = surface.getDN(u, v, 0, 1)
            v11 = surface.getDN(u, v, 1, 1)
            return (pos, v10, v01, v11)

        cone = Part.Cone()
        cone.SemiAngle = 0.2
        cone.Radius = 2.0

        u, v = (5.0, 5.0)
        vp, v1, v2, v3 = get_dn(cone, u, v)

        shape = cone.toShape(0, 2 * math.pi, 0, 10)
        shape = shape.toNurbs()
        spline = shape.Face1.Surface

        u, v = spline.parameter(vp)
        wp, w1, w2, w3 = get_dn(spline, u, v)

        self.assertAlmostEqual(vp.distanceToPoint(wp), 0)
        self.assertAlmostEqual(v1.getAngle(w1), 0)
        self.assertAlmostEqual(v2.getAngle(w2), 0)
        self.assertAlmostEqual(v3.getAngle(w3), 0)


class PartTestChFi2dAlgos(unittest.TestCase):
    def testChFi2d_FilletAlgo(self):
        v = FreeCAD.Vector
        edge1 = Part.makeLine(v(0, 0, 0), v(0, 10, 0))
        edge2 = Part.makeLine(v(0, 10, 0), v(10, 10, 0))
        wire = Part.Wire([edge1, edge2])
        pln = Part.Plane()

        with self.assertRaises(TypeError):
            alg = Part.ChFi2d.FilletAlgo(pln)

        alg = Part.ChFi2d.FilletAlgo()
        with self.assertRaises(TypeError):
            alg.init()

        print(alg)
        # Test without shape
        with self.assertRaises(Base.CADKernelError):
            alg.perform(1)

        with self.assertRaises(TypeError):
            alg.perform()

        alg = Part.ChFi2d.FilletAlgo(wire, pln)
        alg.init(edge1, edge2, pln)
        alg.init(wire, pln)

        alg = Part.ChFi2d.FilletAlgo(edge1, edge2, pln)
        alg.perform(1.0)

        with self.assertRaises(TypeError):
            alg.numberOfResults()

        with self.assertRaises(TypeError):
            alg.result(1)

        self.assertEqual(alg.numberOfResults(Base.Vector(0, 10, 0)), 1)
        result = alg.result(Base.Vector(0, 10, 0))
        curve = result[0].Curve
        self.assertEqual(type(curve), Part.Circle)
        self.assertEqual(curve.Axis, pln.Axis)
        self.assertEqual(curve.Radius, 1.0)

    def testChFi2d_AnaFilletAlgo(self):
        v = FreeCAD.Vector
        edge1 = Part.makeLine(v(0, 0, 0), v(0, 10, 0))
        edge2 = Part.makeLine(v(0, 10, 0), v(10, 10, 0))
        wire = Part.Wire([edge1, edge2])
        pln = Part.Plane()

        with self.assertRaises(TypeError):
            alg = Part.ChFi2d.AnaFilletAlgo(pln)

        alg = Part.ChFi2d.AnaFilletAlgo()
        with self.assertRaises(TypeError):
            alg.init()

        print(alg)
        # Test without shape
        self.assertFalse(alg.perform(1))

        with self.assertRaises(TypeError):
            alg.perform()

        alg = Part.ChFi2d.AnaFilletAlgo(wire, pln)
        alg.init(edge1, edge2, pln)
        alg.init(wire, pln)

        alg = Part.ChFi2d.AnaFilletAlgo(edge1, edge2, pln)
        alg.perform(1.0)

        with self.assertRaises(TypeError):
            alg.result(1)

        result = alg.result()
        curve = result[0].Curve
        self.assertEqual(type(curve), Part.Circle)
        self.assertEqual(curve.Radius, 1.0)

    def testChFi2d_ChamferAPI(self):
        v = FreeCAD.Vector
        edge1 = Part.makeLine(v(0, 0, 0), v(0, 10, 0))
        edge2 = Part.makeLine(v(0, 10, 0), v(10, 10, 0))
        wire = Part.Wire([edge1, edge2])

        with self.assertRaises(TypeError):
            alg = Part.ChFi2d.ChamferAPI(edge1)

        alg = Part.ChFi2d.ChamferAPI(wire)
        with self.assertRaises(TypeError):
            alg.init()

        print(alg)

        with self.assertRaises(TypeError):
            alg.perform(1)

        alg = Part.ChFi2d.ChamferAPI(wire)
        alg.init(edge1, edge2)
        alg.init(wire)

        alg = Part.ChFi2d.ChamferAPI(edge1, edge2)
        alg.perform()

        with self.assertRaises(TypeError):
            alg.result(1)

        result = alg.result(1.0, 1.0)
        curve = result[0].Curve
        self.assertEqual(type(curve), Part.Line)


class PartTestRuledSurface(unittest.TestCase):
    def setUp(self):
        self.Doc = FreeCAD.newDocument()

    def testRuledSurfaceFromTwoObjects(self):
        line1 = Part.makeLine(FreeCAD.Vector(-70, -30, 0), FreeCAD.Vector(-50, 40, 0))
        line2 = Part.makeLine(FreeCAD.Vector(-40, -30, 0), FreeCAD.Vector(-40, 10, 0))
        plm1 = FreeCAD.Placement()
        plm1.Rotation = FreeCAD.Rotation(0.7071067811865476, 0.0, 0.0, 0.7071067811865475)
        line1.Placement = plm1
        fea1 = self.Doc.addObject("Part::Feature")
        fea2 = self.Doc.addObject("Part::Feature")
        fea1.Shape = line1
        fea2.Shape = line2
        ruled = self.Doc.addObject("Part::RuledSurface")
        ruled.Curve1 = fea1
        ruled.Curve2 = fea2

        self.Doc.recompute()

        same1 = getCoincidentVertexes(fea1.Shape.Vertexes, ruled.Shape.Vertexes)
        same2 = getCoincidentVertexes(fea2.Shape.Vertexes, ruled.Shape.Vertexes)
        self.assertEqual(len(same1), 2)
        self.assertEqual(len(same2), 2)

    def testRuledSurfaceFromTwoObjectsWithSharedVertexs(self):
        """Test reproducing issue #15539"""

        # Arrange
        line = Part.makeLine(FreeCAD.Vector(0, 0, 50), FreeCAD.Vector(0, -50, 0))
        line1 = Part.makeLine(FreeCAD.Vector(0, 0, 50), FreeCAD.Vector(50, 0, 0))
        line2 = Part.makeLine(FreeCAD.Vector(0, 0, 0), FreeCAD.Vector(0, -50, 0))
        line3 = Part.makeLine(FreeCAD.Vector(0, 0, 0), FreeCAD.Vector(50, 0, 0))
        fea = self.Doc.addObject("Part::Feature")
        fea1 = self.Doc.addObject("Part::Feature")
        fea2 = self.Doc.addObject("Part::Feature")
        fea3 = self.Doc.addObject("Part::Feature")
        fea.Shape = line
        fea1.Shape = line1
        fea2.Shape = line2
        fea3.Shape = line3

        # Defining all the surfaces generated by 2 lines with one common vertex
        ruled = self.Doc.addObject("Part::RuledSurface")
        ruled.Curve1 = fea
        ruled.Curve2 = fea1

        ruled1 = self.Doc.addObject("Part::RuledSurface")
        ruled1.Curve1 = fea1
        ruled1.Curve2 = fea3

        ruled2 = self.Doc.addObject("Part::RuledSurface")
        ruled2.Curve1 = fea2
        ruled2.Curve2 = fea3

        ruled3 = self.Doc.addObject("Part::RuledSurface")
        ruled3.Curve1 = fea
        ruled3.Curve2 = fea2

        # Act
        self.Doc.recompute()

        # Assert
        same00 = getCoincidentVertexes(fea.Shape.Vertexes, ruled.Shape.Vertexes)
        same03 = getCoincidentVertexes(fea.Shape.Vertexes, ruled3.Shape.Vertexes)
        same10 = getCoincidentVertexes(fea1.Shape.Vertexes, ruled.Shape.Vertexes)
        same11 = getCoincidentVertexes(fea1.Shape.Vertexes, ruled1.Shape.Vertexes)
        same22 = getCoincidentVertexes(fea2.Shape.Vertexes, ruled2.Shape.Vertexes)
        same23 = getCoincidentVertexes(fea2.Shape.Vertexes, ruled3.Shape.Vertexes)
        same31 = getCoincidentVertexes(fea3.Shape.Vertexes, ruled1.Shape.Vertexes)
        same32 = getCoincidentVertexes(fea3.Shape.Vertexes, ruled2.Shape.Vertexes)

        # BRepFill::Face() seems creating faces with 4 vertexes
        # Therefore, in this case, every face shares 3 vertexes (1 counted twice as coincident) with the lines that generate that face
        self.assertEqual(len(same00), 3)
        self.assertEqual(len(same03), 3)
        self.assertEqual(len(same10), 3)
        self.assertEqual(len(same11), 3)
        self.assertEqual(len(same22), 3)
        self.assertEqual(len(same23), 3)
        self.assertEqual(len(same31), 3)
        self.assertEqual(len(same32), 3)

    def testRuledSurfaceFromOneObject(self):
        if "BUILD_SKETCHER" in FreeCAD.__cmake__:
            sketch = self.Doc.addObject("Sketcher::SketchObject", "Sketch")
            sketch.Placement = FreeCAD.Placement(
                FreeCAD.Vector(0.000000, 0.000000, 0.000000),
                App.Rotation(0.707107, 0.000000, 0.000000, 0.707107),
            )
            sketch.MapMode = "Deactivated"

            sketch.addGeometry(
                Part.LineSegment(
                    App.Vector(-43.475811, 34.364464, 0), App.Vector(-65.860519, -20.078733, 0)
                ),
                False,
            )
            sketch.addGeometry(
                Part.LineSegment(
                    App.Vector(14.004498, 27.390331, 0), App.Vector(33.577049, -27.952749, 0)
                ),
                False,
            )

            ruled = self.Doc.addObject("Part::RuledSurface", "Ruled Surface")
            ruled.Curve1 = (sketch, ["Edge1"])
            ruled.Curve2 = (sketch, ["Edge2"])
            self.Doc.recompute()

            same = getCoincidentVertexes(sketch.Shape.Vertexes, ruled.Shape.Vertexes)
            self.assertEqual(len(same), 4)

    def tearDown(self):
        FreeCAD.closeDocument(self.Doc.Name)


class PartTestShapeFix(unittest.TestCase):
    def testShapeFix_Root(self):
        with self.assertRaises(TypeError):
            Part.ShapeFix.Root([])

        fix = Part.ShapeFix.Root()
        print(fix)

        fix.Precision = 0.0
        self.assertEqual(fix.Precision, 0.0)

        fix.MinTolerance = 0.0
        self.assertEqual(fix.MinTolerance, 0.0)

        fix.MaxTolerance = 0.5
        self.assertEqual(fix.MaxTolerance, 0.5)

        self.assertEqual(fix.limitTolerance(0.25), 0.25)

    def testShapeFix_Shape(self):
        surface = Part.Plane()
        face = surface.toShape(-1, 1, -1, 1)

        with self.assertRaises(TypeError):
            Part.ShapeFix.Shape([])

        fix = Part.ShapeFix.Shape(face)
        fix.init(face)
        print(fix)
        fix.shape()
        fix.fixSolidTool()
        fix.fixShellTool()
        fix.fixFaceTool()
        fix.fixWireTool()
        fix.fixEdgeTool()

        fix.FixSolidMode = True
        self.assertEqual(fix.FixSolidMode, True)

        fix.FixFreeShellMode = True
        self.assertEqual(fix.FixFreeShellMode, True)

        fix.FixFreeFaceMode = True
        self.assertEqual(fix.FixFreeFaceMode, True)

        fix.FixFreeWireMode = True
        self.assertEqual(fix.FixFreeWireMode, True)

        fix.FixSameParameterMode = True
        self.assertEqual(fix.FixSameParameterMode, True)

        fix.FixVertexPositionMode = True
        self.assertEqual(fix.FixVertexPositionMode, True)

        fix.FixVertexTolMode = True
        self.assertEqual(fix.FixVertexTolMode, True)

        fix.perform()

    def testShapeFix_Edge(self):
        surface = Part.Plane()
        face = surface.toShape(-1, 1, -1, 1)

        with self.assertRaises(TypeError):
            Part.ShapeFix.Edge([])

        wirefix = Part.ShapeFix.Wire(face.OuterWire, face, 1e-7)
        fix = wirefix.fixEdgeTool()
        print(fix)

        fix.fixRemovePCurve(face.Edge1, face)
        fix.fixRemovePCurve(face.Edge1, face.Surface, face.Placement)
        with self.assertRaises(TypeError):
            fix.fixRemovePCurve(face)

        fix.fixRemoveCurve3d(face.Edge1)
        fix.fixAddCurve3d(face.Edge1)

        fix.fixAddPCurve(face.Edge1, face, False)
        fix.fixAddPCurve(face.Edge1, face.Surface, face.Placement, False)
        with self.assertRaises(TypeError):
            fix.fixAddPCurve(face)

        fix.fixVertexTolerance(face.Edge1)
        fix.fixVertexTolerance(face.Edge1, face)

        fix.fixReversed2d(face.Edge1, face)
        fix.fixReversed2d(face.Edge1, face.Surface, face.Placement)
        with self.assertRaises(TypeError):
            fix.fixReversed2d(face)

        fix.fixSameParameter(face.Edge1)
        fix.fixSameParameter(face.Edge1, face)
        with self.assertRaises(TypeError):
            fix.fixSameParameter(face)

    def testShapeFix_Face(self):
        surface = Part.Plane()
        face = surface.toShape(-1, 1, -1, 1)

        Part.ShapeFix.Face()
        Part.ShapeFix.Face(surface, 0.00001, True)
        with self.assertRaises(TypeError):
            Part.ShapeFix.Face([])

        fix = Part.ShapeFix.Face(face)
        print(fix)

        fix.fixOrientation()
        fix.fixAddNaturalBound()
        fix.fixMissingSeam()
        fix.fixSmallAreaWire(True)
        fix.fixLoopWire()
        fix.fixIntersectingWires()
        fix.fixWiresTwoCoincidentEdges()
        fix.fixPeriodicDegenerated()
        fix.perform()

        fix.add(face.OuterWire)
        current = fix.face()
        result = fix.result()
        fix.fixWireTool()

        fix.FixWireMode = True
        self.assertEqual(fix.FixWireMode, True)

        fix.FixOrientationMode = True
        self.assertEqual(fix.FixOrientationMode, True)

        fix.FixAddNaturalBoundMode = True
        self.assertEqual(fix.FixAddNaturalBoundMode, True)

        fix.FixMissingSeamMode = True
        self.assertEqual(fix.FixMissingSeamMode, True)

        fix.FixSmallAreaWireMode = True
        self.assertEqual(fix.FixSmallAreaWireMode, True)

        fix.RemoveSmallAreaFaceMode = True
        self.assertEqual(fix.RemoveSmallAreaFaceMode, True)

        fix.FixIntersectingWiresMode = True
        self.assertEqual(fix.FixIntersectingWiresMode, True)

        fix.FixLoopWiresMode = True
        self.assertEqual(fix.FixLoopWiresMode, True)

        fix.FixSplitFaceMode = True
        self.assertEqual(fix.FixSplitFaceMode, True)

        fix.AutoCorrectPrecisionMode = True
        self.assertEqual(fix.AutoCorrectPrecisionMode, True)

        fix.FixPeriodicDegeneratedMode = True
        self.assertEqual(fix.FixPeriodicDegeneratedMode, True)

        fix.clearModes()

    def testShapeFix_Shell(self):
        surface = Part.Plane()
        face = surface.toShape(-1, 1, -1, 1)
        shell = Part.Shell([face])

        Part.ShapeFix.Shell()
        with self.assertRaises(TypeError):
            Part.ShapeFix.Face([])

        fix = Part.ShapeFix.Shell(shell)
        fix.init(shell)
        print(fix)
        fix.perform()
        fix.shell()
        fix.shape()
        fix.fixFaceTool()

        fix.setNonManifoldFlag(True)
        fix.fixFaceOrientation(shell)

        self.assertEqual(len(fix.errorFaces().Faces), 0)

        self.assertEqual(fix.numberOfShells(), 1)

        fix.FixFaceMode = True
        self.assertEqual(fix.FixFaceMode, True)

        fix.FixOrientationMode = True
        self.assertEqual(fix.FixOrientationMode, True)

    def testShapeFix_Solid(self):
        box = Part.makeBox(1, 1, 1)
        with self.assertRaises(TypeError):
            Part.ShapeFix.Solid([])

        fix = Part.ShapeFix.Solid()
        fix.init(box)
        print(fix)

        fix.perform()
        fix.solid()
        fix.shape()
        fix.fixShellTool()
        fix.solidFromShell(box.Shells[0])

        fix.FixShellMode = True
        self.assertEqual(fix.FixShellMode, True)

        fix.FixShellOrientationMode = True
        self.assertEqual(fix.FixShellOrientationMode, True)

        fix.CreateOpenSolidMode = True
        self.assertEqual(fix.CreateOpenSolidMode, True)

    def testShapeFix_Wire(self):
        with self.assertRaises(TypeError):
            Part.ShapeFix.Wire([])

        surface = Part.Plane()
        face = surface.toShape(-1, 1, -1, 1)
        Part.ShapeFix.Wire(face.OuterWire, face, 1e-7)
        fix = Part.ShapeFix.Wire()
        fix.init(face.OuterWire, face, 1e-7)
        fix.load(face.OuterWire)
        fix.setSurface(surface)
        fix.setSurface(surface, face.Placement)
        fix.setFace(face)
        fix.setMaxTailAngle(math.pi)
        fix.setMaxTailWidth(10.0)
        fix.fixEdgeTool()

        self.assertEqual(fix.isLoaded(), True)
        self.assertEqual(fix.isReady(), True)
        self.assertEqual(fix.numberOfEdges(), 4)

        print(fix)
        fix.clearModes()
        fix.clearStatuses()

        fix.wire()
        fix.wireAPIMake()
        fix.face()

        fix.ModifyTopologyMode = True
        self.assertEqual(fix.ModifyTopologyMode, True)

        fix.ModifyGeometryMode = True
        self.assertEqual(fix.ModifyGeometryMode, True)

        fix.ModifyRemoveLoopMode = True
        self.assertEqual(fix.ModifyRemoveLoopMode, True)

        fix.ClosedWireMode = True
        self.assertEqual(fix.ClosedWireMode, True)

        fix.PreferencePCurveMode = True
        self.assertEqual(fix.PreferencePCurveMode, True)

        fix.FixGapsByRangesMode = True
        self.assertEqual(fix.FixGapsByRangesMode, True)

        fix.FixReorderMode = True
        self.assertEqual(fix.FixReorderMode, True)

        fix.FixSmallMode = True
        self.assertEqual(fix.FixSmallMode, True)

        fix.FixConnectedMode = True
        self.assertEqual(fix.FixConnectedMode, True)

        fix.FixEdgeCurvesMode = True
        self.assertEqual(fix.FixEdgeCurvesMode, True)

        fix.FixDegeneratedMode = True
        self.assertEqual(fix.FixDegeneratedMode, True)

        fix.FixSelfIntersectionMode = True
        self.assertEqual(fix.FixSelfIntersectionMode, True)

        fix.FixLackingMode = True
        self.assertEqual(fix.FixLackingMode, True)

        fix.FixGaps3dMode = True
        self.assertEqual(fix.FixGaps3dMode, True)

        fix.FixGaps2dMode = True
        self.assertEqual(fix.FixGaps2dMode, True)

        fix.FixReversed2dMode = True
        self.assertEqual(fix.FixReversed2dMode, True)

        fix.FixRemovePCurveMode = True
        self.assertEqual(fix.FixRemovePCurveMode, True)

        fix.FixAddPCurveMode = True
        self.assertEqual(fix.FixAddPCurveMode, True)

        fix.FixRemoveCurve3dMode = True
        self.assertEqual(fix.FixRemoveCurve3dMode, True)

        fix.FixAddCurve3dMode = True
        self.assertEqual(fix.FixAddCurve3dMode, True)

        fix.FixSeamMode = True
        self.assertEqual(fix.FixSeamMode, True)

        fix.FixShiftedMode = True
        self.assertEqual(fix.FixShiftedMode, True)

        fix.FixSameParameterMode = True
        self.assertEqual(fix.FixSameParameterMode, True)

        fix.FixVertexToleranceMode = True
        self.assertEqual(fix.FixVertexToleranceMode, True)

        fix.FixNotchedEdgesMode = True
        self.assertEqual(fix.FixNotchedEdgesMode, True)

        fix.FixSelfIntersectingEdgeMode = True
        self.assertEqual(fix.FixSelfIntersectingEdgeMode, True)

        fix.FixIntersectingEdgesMode = True
        self.assertEqual(fix.FixIntersectingEdgesMode, True)

        fix.FixNonAdjacentIntersectingEdgesMode = True
        self.assertEqual(fix.FixNonAdjacentIntersectingEdgesMode, True)

        fix.FixTailMode = True
        self.assertEqual(fix.FixTailMode, True)

        fix.perform()
        fix.fixReorder()
        fix.fixSmall(True)
        fix.fixSmall(1, True, 1e-7)
        fix.fixConnected()
        fix.fixConnected(1, True)
        fix.fixEdgeCurves()
        fix.fixDegenerated()
        fix.fixDegenerated(1)
        fix.fixSelfIntersection()
        fix.fixLacking()
        fix.fixLacking(1, False)
        fix.fixClosed()
        fix.fixGaps3d()
        fix.fixGaps2d()
        fix.fixSeam(1)
        fix.fixShifted()
        fix.fixNotchedEdges()
        fix.fixGap3d(1, False)
        fix.fixGap2d(1, False)
        fix.fixTails()


class PartBOPTestContainer(unittest.TestCase):
    def setUp(self):
        self.Doc = FreeCAD.newDocument()

    def testMakeFuse(self):
        box = self.Doc.addObject("Part::Box", "Box")
        cyl = self.Doc.addObject("Part::Cylinder", "Cylinder")
        part = self.Doc.addObject("App::Part", "Part")
        part.addObject(box)
        part.addObject(cyl)
        from BOPTools import BOPFeatures

        bp = BOPFeatures.BOPFeatures(self.Doc)
        fuse = bp.make_multi_fuse([cyl.Name, box.Name])
        self.assertEqual(part, fuse.getParent())

    def testMakeCut(self):
        box = self.Doc.addObject("Part::Box", "Box")
        cyl = self.Doc.addObject("Part::Cylinder", "Cylinder")
        part = self.Doc.addObject("App::Part", "Part")
        part.addObject(box)
        part.addObject(cyl)
        from BOPTools import BOPFeatures

        bp = BOPFeatures.BOPFeatures(self.Doc)
        fuse = bp.make_cut([cyl.Name, box.Name])
        self.assertEqual(part, fuse.getParent())

    def testMakeCommon(self):
        box = self.Doc.addObject("Part::Box", "Box")
        cyl = self.Doc.addObject("Part::Cylinder", "Cylinder")
        part = self.Doc.addObject("App::Part", "Part")
        part.addObject(box)
        part.addObject(cyl)
        from BOPTools import BOPFeatures

        bp = BOPFeatures.BOPFeatures(self.Doc)
        fuse = bp.make_multi_common([cyl.Name, box.Name])
        self.assertEqual(part, fuse.getParent())

    def testMakeCutWithBodyBaseFeature(self):
        # An object used as a PartDesign Body's BaseFeature reports the Body
        # as its parent, but the Body neither lists it in Group nor accepts
        # Part features. The boolean must not try to move anything into it.
        box = self.Doc.addObject("Part::Box", "Box")
        cyl = self.Doc.addObject("Part::Cylinder", "Cylinder")
        body = self.Doc.addObject("PartDesign::Body", "Body")
        body.BaseFeature = box
        self.Doc.recompute()
        from BOPTools import BOPFeatures

        bp = BOPFeatures.BOPFeatures(self.Doc)
        cut = bp.make_cut([cyl.Name, box.Name])
        self.assertIsNone(cut.getParent())
        self.assertEqual(box, body.BaseFeature)

    def testMakeCutWithBodyBaseFeatureAndGroup(self):
        box = self.Doc.addObject("Part::Box", "Box")
        cyl = self.Doc.addObject("Part::Cylinder", "Cylinder")
        part = self.Doc.addObject("App::Part", "Part")
        part.addObject(box)
        body = self.Doc.addObject("PartDesign::Body", "Body")
        body.BaseFeature = cyl
        self.Doc.recompute()
        from BOPTools import BOPFeatures

        bp = BOPFeatures.BOPFeatures(self.Doc)
        cut = bp.make_cut([box.Name, cyl.Name])
        self.assertEqual(part, cut.getParent())
        self.assertEqual(cyl, body.BaseFeature)

    def testMakeCutWithBaseFeatureInPart(self):
        # The input is held by an App::Part and is also a Body's BaseFeature.
        # getParent() may return the Body (first in InList), but the result
        # must go into the Part, the group that actually holds the input.
        box = self.Doc.addObject("Part::Box", "Box")
        cyl = self.Doc.addObject("Part::Cylinder", "Cylinder")
        body = self.Doc.addObject("PartDesign::Body", "Body")
        body.BaseFeature = box
        self.Doc.recompute()
        part = self.Doc.addObject("App::Part", "Part")
        part.addObject(box)
        self.Doc.recompute()
        from BOPTools import BOPFeatures

        bp = BOPFeatures.BOPFeatures(self.Doc)
        cut = bp.make_cut([box.Name, cyl.Name])
        self.assertEqual(part, cut.getParent())
        self.assertEqual(box, body.BaseFeature)

    def tearDown(self):
        FreeCAD.closeDocument(self.Doc.Name)


class BSplineCurve2d(unittest.TestCase):
    def setUp(self):
        vec2 = FreeCAD.Base.Vector2d
        self.pts = [vec2(0, 0), vec2(1, 0)]
        self.bs = Part.Geom2d.BSplineCurve2d()

    def testInterpolate(self):
        self.bs.interpolate(Points=self.pts)

    def testApproximate(self):
        self.bs.approximate(Points=self.pts)


class GeometryCurve(unittest.TestCase):
    def testProject(self):
        line = Part.Line()
        line.projectPoint(FreeCAD.Vector())


class EmptyEdge(unittest.TestCase):
    def testParameterByLength(self):
        with self.assertRaises(ValueError):
            edge = Part.Edge()
            edge.getParameterByLength(0)

    def testValueAt(self):
        with self.assertRaises(ValueError):
            edge = Part.Edge()
            edge.valueAt(0)

    def testParameters(self):
        with self.assertRaises(ValueError):
            edge = Part.Edge()
            face = Part.Face()
            edge.parameters(face)

    def testParameterAt(self):
        with self.assertRaises(ValueError):
            edge = Part.Edge()
            vertex = Part.Vertex(0, 0, 0)
            edge.parameterAt(vertex)

    def testTangentAt(self):
        with self.assertRaises(ValueError):
            edge = Part.Edge()
            edge.tangentAt(0)

    def testCurvatureAt(self):
        with self.assertRaises(ValueError):
            edge = Part.Edge()
            edge.curvatureAt(0)

    def testCenterOfCurvatureAt(self):
        with self.assertRaises(ValueError):
            edge = Part.Edge()
            edge.centerOfCurvatureAt(0)

    def testDerivative1At(self):
        with self.assertRaises(ValueError):
            edge = Part.Edge()
            edge.derivative1At(0)

    def testDerivative2At(self):
        with self.assertRaises(ValueError):
            edge = Part.Edge()
            edge.derivative2At(0)

    def testDerivative3At(self):
        with self.assertRaises(ValueError):
            edge = Part.Edge()
            edge.derivative3At(0)

    def testNormalAt(self):
        with self.assertRaises(ValueError):
            edge = Part.Edge()
            edge.normalAt(0)

    def testFirstVertex(self):
        with self.assertRaises(ValueError):
            edge = Part.Edge()
            edge.firstVertex()

    def testLastVertex(self):
        with self.assertRaises(ValueError):
            edge = Part.Edge()
            edge.lastVertex()

    def testGetTolerance(self):
        with self.assertRaises(ValueError):
            edge = Part.Edge()
            edge.Tolerance

    def testSetTolerance(self):
        with self.assertRaises(ValueError):
            edge = Part.Edge()
            edge.Tolerance = 0.01

    def testLength(self):
        with self.assertRaises(ValueError):
            edge = Part.Edge()
            edge.Length

    def testCurve(self):
        with self.assertRaises(ValueError):
            edge = Part.Edge()
            edge.Curve

    def testParameterRange(self):
        with self.assertRaises(ValueError):
            edge = Part.Edge()
            edge.ParameterRange

    def testFirstParameter(self):
        with self.assertRaises(ValueError):
            edge = Part.Edge()
            edge.FirstParameter

    def testLastParameter(self):
        with self.assertRaises(ValueError):
            edge = Part.Edge()
            edge.LastParameter


class EmptyFace(unittest.TestCase):
    def testMakeOffset(self):
        with self.assertRaises(ValueError):
            face = Part.Face()
            face.makeOffset(1)

    def testValueAt(self):
        with self.assertRaises(ValueError):
            face = Part.Face()
            face.valueAt(0, 0)

    def testNormalAt(self):
        with self.assertRaises(ValueError):
            face = Part.Face()
            face.normalAt(0, 0)

    def testTangentAt(self):
        with self.assertRaises(ValueError):
            face = Part.Face()
            face.tangentAt(0, 0)

    def testCurvatureAt(self):
        with self.assertRaises(ValueError):
            face = Part.Face()
            face.curvatureAt(0, 0)

    def testDerivative1At(self):
        with self.assertRaises(ValueError):
            face = Part.Face()
            face.derivative1At(0, 0)

    def testDerivative2At(self):
        with self.assertRaises(ValueError):
            face = Part.Face()
            face.derivative2At(0, 0)

    def testCutHoles(self):
        with self.assertRaises(ValueError):
            face = Part.Face()
            circle = Part.Circle()
            wire = Part.Wire(Part.Edge(circle))
            face.cutHoles([wire])

    def testUVNodes(self):
        with self.assertRaises(ValueError):
            face = Part.Face()
            face.getUVNodes()

    def testGetTolerance(self):
        with self.assertRaises(ValueError):
            face = Part.Face()
            face.Tolerance

    def testSetTolerance(self):
        with self.assertRaises(ValueError):
            face = Part.Face()
            face.Tolerance = 0.01

    def testParameterRange(self):
        with self.assertRaises(ValueError):
            face = Part.Face()
            face.ParameterRange


class PartExtrusionTests(unittest.TestCase):

    def setUp(self):
        self.Doc = FreeCAD.newDocument("PartExtrusionTest")

    def _make_face_with_hole(self):
        """Create a 10x10 face with a 6x6 centered hole."""
        outer = Part.makePolygon(
            [
                Base.Vector(-5, -5, 0),
                Base.Vector(5, -5, 0),
                Base.Vector(5, 5, 0),
                Base.Vector(-5, 5, 0),
                Base.Vector(-5, -5, 0),
            ]
        )
        inner = Part.makePolygon(
            [
                Base.Vector(-3, -3, 0),
                Base.Vector(3, -3, 0),
                Base.Vector(3, 3, 0),
                Base.Vector(-3, 3, 0),
                Base.Vector(-3, -3, 0),
            ]
        )
        return Part.makeFace([outer, inner], "Part::FaceMakerBullseye")

    @staticmethod
    def _frustum_volume(height, bottom_area, top_area):
        """Volume of a frustum: h/3 * (A1 + A2 + sqrt(A1*A2))."""
        return height / 3 * (bottom_area + top_area + math.sqrt(bottom_area * top_area))

    def testExtrudeTaperInverted(self):
        """With Inverted taper (Part::Extrusion default), the outer grows
        while the hole shrinks."""
        base_feature = self.Doc.addObject("Part::Feature", "Base")
        base_feature.Shape = self._make_face_with_hole()
        extrusion = self.Doc.addObject("Part::Extrusion", "Extrude")
        extrusion.Base = base_feature
        extrusion.LengthFwd = 10
        extrusion.Solid = True
        extrusion.TaperAngle = 10
        self.Doc.recompute()

        self.assertTrue(extrusion.Shape.isValid())
        offset = 10 * math.tan(math.radians(10))
        outer = self._frustum_volume(10, 10 * 10, (10 + 2 * offset) * (10 + 2 * offset))
        hole = self._frustum_volume(10, 6 * 6, (6 - 2 * offset) * (6 - 2 * offset))
        expected_volume = outer - hole  # ~1204
        self.assertAlmostEqual(extrusion.Shape.Volume, expected_volume, places=1)

    def testExtrudeTaperSameAsOuter(self):
        """Regression test for issue #28709: with SameAsOuter taper (the
        PartDesign path), both wires must taper in the same direction."""
        base_feature = self.Doc.addObject("Part::Feature", "Base")
        base_feature.Shape = self._make_face_with_hole()
        extrusion = self.Doc.addObject("Part::Extrusion", "Extrude")
        extrusion.Base = base_feature
        extrusion.LengthFwd = 10
        extrusion.Solid = True
        extrusion.TaperAngle = 10
        extrusion.InnerWireTaper = "SameAsOuter"
        self.Doc.recompute()

        self.assertTrue(extrusion.Shape.isValid())
        offset = 10 * math.tan(math.radians(10))
        outer = self._frustum_volume(10, 10 * 10, (10 + 2 * offset) * (10 + 2 * offset))
        hole = self._frustum_volume(10, 6 * 6, (6 + 2 * offset) * (6 + 2 * offset))
        expected_volume = outer - hole  # ~781
        self.assertAlmostEqual(extrusion.Shape.Volume, expected_volume, places=1)

    def tearDown(self):
        FreeCAD.closeDocument("PartExtrusionTest")


class PartFaceMakerBuildFaceTests(unittest.TestCase):
    """Regression: a Sketch with MakeInternals=True containing two concentric
    ellipses and two short line segments joining them on the right side fails
    to build the internal face. The direct FaceMakerBuildFace call succeeds,
    but SketchObject::buildInternals also calls Part::WireJoiner::getOpenWires,
    which currently throws ('failed to close some wire in iteration N') and
    leaves InternalShape null."""

    def setUp(self):
        self.Doc = FreeCAD.newDocument("FaceMakerBuildFaceTest")

    def tearDown(self):
        FreeCAD.closeDocument("FaceMakerBuildFaceTest")

    def _add_geometry(self, sk):
        outer = Part.Ellipse(Base.Vector(0, 0, 0), 100, 60)
        inner = Part.Ellipse(Base.Vector(0, 0, 0), 50, 30)
        u1, u2 = -math.radians(15), math.radians(15)
        sk.addGeometry(outer, False)
        sk.addGeometry(inner, False)
        sk.addGeometry(Part.LineSegment(outer.value(u1), inner.value(u1)), False)
        sk.addGeometry(Part.LineSegment(outer.value(u2), inner.value(u2)), False)

    def testBuildFaceDirectMakeFace(self):
        """Direct FaceMakerBuildFace on the same wires must produce faces."""
        outer = Part.Ellipse(Base.Vector(0, 0, 0), 100, 60)
        inner = Part.Ellipse(Base.Vector(0, 0, 0), 50, 30)
        u1, u2 = -math.radians(15), math.radians(15)
        wires = [
            Part.Wire([outer.toShape()]),
            Part.Wire([inner.toShape()]),
            Part.Wire([Part.LineSegment(outer.value(u1), inner.value(u1)).toShape()]),
            Part.Wire([Part.LineSegment(outer.value(u2), inner.value(u2)).toShape()]),
        ]
        result = Part.makeFace(wires, "Part::FaceMakerBuildFace")
        self.assertFalse(result.isNull())
        self.assertGreaterEqual(len(result.Faces), 2)

    def testSketchMakeInternalsBuildsFaces(self):
        """The full SketchObject MakeInternals path must produce a non-null
        InternalShape with at least two faces (the annulus regions split by
        the two connecting line segments)."""
        sk = self.Doc.addObject("Sketcher::SketchObject", "Sketch")
        sk.MakeInternals = True
        self._add_geometry(sk)
        self.Doc.recompute()
        self.assertFalse(
            sk.InternalShape.isNull(),
            "SketchObject.InternalShape is null - buildInternals failed",
        )
        self.assertGreaterEqual(
            len(sk.InternalShape.Faces),
            2,
            f"Expected >=2 faces in InternalShape, got {len(sk.InternalShape.Faces)}",
        )


class PartOffsetAwayFromOrigin(unittest.TestCase):
    # OCCT's offset failed for a sphere away from the origin (GH-11617)
    def testOffsetOfTranslatedSphere(self):
        sphere = Part.makeSphere(10)
        sphere.translate(FreeCAD.Vector(5, 5, 0))
        result = sphere.makeOffsetShape(2.0, 1e-6)
        self.assertTrue(result.isValid())
        self.assertAlmostEqual(result.Volume, 4 / 3 * math.pi * 12**3, delta=1e-3 * result.Volume)
        self.assertTrue(result.BoundBox.Center.isEqual(FreeCAD.Vector(5, 5, 0), 1e-6))

    def testOffsetFeatureOfPlacedSphere(self):
        doc = FreeCAD.newDocument("OffsetPlacedSphere")
        try:
            sphere = doc.addObject("Part::Sphere", "Sphere")
            sphere.Radius = 10
            sphere.Placement.Base = FreeCAD.Vector(5, 5, 0)
            offset = doc.addObject("Part::Offset", "Offset")
            offset.Source = sphere
            offset.Value = 2.0
            doc.recompute()
            self.assertNotIn("Invalid", offset.State)
            self.assertAlmostEqual(
                offset.Shape.Volume, 4 / 3 * math.pi * 12**3, delta=1e-3 * offset.Shape.Volume
            )
        finally:
            FreeCAD.closeDocument(doc.Name)


class PartDecisionTests(unittest.TestCase):
    def setUp(self):
        self.doc = FreeCAD.newDocument("PartDecisionTests")

    def tearDown(self):
        FreeCAD.closeDocument(self.doc.Name)

    def testTaperedExtrusionKeepsPlanarSideFaces(self):
        # PIT-P0455: the offset join of a tapered prism is Intersection (sharp corners)
        sketch = self.doc.addObject("Part::Feature", "Square")
        V = FreeCAD.Vector
        sketch.Shape = Part.Face(
            Part.makePolygon([V(0, 0, 0), V(10, 0, 0), V(10, 10, 0), V(0, 10, 0), V(0, 0, 0)])
        )
        ext = self.doc.addObject("Part::Extrusion", "Extrude")
        ext.Base = sketch
        ext.DirMode = "Normal"
        ext.LengthFwd = 5
        ext.LengthRev = 3
        ext.TaperAngle = 5
        ext.TaperAngleRev = 5
        ext.Solid = True
        self.doc.recompute()
        self.assertNotIn("Invalid", ext.State)
        self.assertEqual(len(ext.Shape.Faces), 10)
        for face in ext.Shape.Faces:
            n1 = face.normalAt(0.2, 0.2)
            n2 = face.normalAt(0.8, 0.7)
            self.assertAlmostEqual((n1 - n2).Length, 0, places=6)

    def testProjectedFaceAcrossCylinderSeamKeepsItsArea(self):
        # PIT-P0431: the wire is split at the seam in parametric space
        V = FreeCAD.Vector
        cyl = self.doc.addObject("Part::Cylinder", "Cyl")
        cyl.Radius = 10
        cyl.Height = 20
        face = self.doc.addObject("Part::Feature", "Face")
        face.Shape = Part.Face(
            Part.makePolygon([V(5, -4, 2), V(5, 4, 2), V(5, 4, 12), V(5, -4, 12), V(5, -4, 2)])
        )
        proj = self.doc.addObject("Part::ProjectOnSurface", "Proj")
        proj.Projection = [(face, "Face1")]
        proj.SupportFace = (cyl, ["Face1"])
        proj.Mode = "Faces"
        proj.Direction = V(1, 0, 0)
        self.doc.recompute()
        self.assertNotIn("Invalid", proj.State)
        arc = 2 * 10 * math.asin(0.4)
        self.assertAlmostEqual(proj.Shape.Area, arc * 10, delta=0.5)

    def testMergeShapesDimensionOfCompounds(self):
        # PIT-P0474
        from BOPTools import ShapeMerge

        V = FreeCAD.Vector

        def square(x):
            return Part.Face(
                Part.makePolygon(
                    [V(x, 0, 0), V(x + 1, 0, 0), V(x + 1, 1, 0), V(x, 1, 0), V(x, 0, 0)]
                )
            )

        faces = [Part.Compound([square(0), square(1)]), Part.Compound([square(5)])]
        self.assertEqual(ShapeMerge.dimensionOfShapes(faces), 2)
        self.assertEqual(ShapeMerge.dimensionOfShapes([Part.Compound([])]), -1)
        with self.assertRaises(ValueError):
            ShapeMerge.dimensionOfShapes([faces[0], Part.makeBox(1, 1, 1)])
        with self.assertRaises(ValueError):
            ShapeMerge.mergeShapes([Part.Compound([])])

    def testCompoundFilterKeepsPlacementOfChildren(self):
        # GH-29413: the single filtered child gets its placement baked in
        V = FreeCAD.Vector
        box1 = Part.makeBox(1, 2, 3)
        box1.Placement = FreeCAD.Placement(V(10, 0, 0), FreeCAD.Rotation(V(0, 0, 1), 90))
        box2 = Part.makeBox(4, 5, 6)
        box2.Placement = FreeCAD.Placement(V(0, 20, 0), FreeCAD.Rotation())
        comp = self.doc.addObject("Part::Feature", "Comp")
        comp.Shape = Part.Compound([box1, box2])
        from CompoundTools.CompoundFilter import makeCompoundFilter

        for index, box in enumerate((box1, box2)):
            filt = makeCompoundFilter(name="Filter")
            filt.Base = comp
            filt.FilterType = "specific items"
            filt.items = str(index)
            self.doc.recompute()
            self.assertNotIn("Invalid", filt.State)
            for attr in ("XMin", "XMax", "YMin", "YMax", "ZMin", "ZMax"):
                self.assertAlmostEqual(
                    getattr(filt.Shape.BoundBox, attr), getattr(box.BoundBox, attr), places=6
                )
            self.assertEqual(filt.Shape.Solids[0].Faces[0].Surface.TypeId, "Part::GeomPlane")

    def testToleranceSetPropertiesAreCapitalised(self):
        # GH-24362: the old lower camel case names migrate on restore
        import BOPTools.ToleranceFeatures as TF

        obj = TF.makeToleranceSet("Tol")
        self.assertTrue(hasattr(obj, "MinTolerance") and hasattr(obj, "MaxTolerance"))
        self.assertFalse(hasattr(obj, "minTolerance"))
        for name in ("MinTolerance", "MaxTolerance"):
            obj.setPropertyStatus(name, "-LockDynamic")
            obj.removeProperty(name)
        obj.addProperty("App::PropertyLength", "minTolerance", "ToleranceSet", locked=True)
        obj.addProperty("App::PropertyLength", "maxTolerance", "ToleranceSet", locked=True)
        obj.minTolerance = 0.25
        obj.maxTolerance = 0.5
        obj.Proxy.onDocumentRestored(obj)
        self.assertFalse(hasattr(obj, "minTolerance") or hasattr(obj, "maxTolerance"))
        self.assertAlmostEqual(obj.MinTolerance.Value, 0.25)
        self.assertAlmostEqual(obj.MaxTolerance.Value, 0.5)

    def testExplodeCompoundOfNestedCompoundGivesOneObjectPerPiece(self):
        # GH-30143: a compound wrapped in a compound stayed one object
        from CompoundTools import Explode

        V = FreeCAD.Vector
        nested = Part.Compound(
            [Part.Compound([Part.makeBox(1, 1, 1), Part.makeBox(1, 1, 1, V(5, 0, 0))])]
        )
        obj = self.doc.addObject("Part::Feature", "Nested")
        obj.Shape = nested
        group, pieces = Explode.explodeCompound(obj)
        self.doc.recompute()
        self.assertEqual(len(pieces), 2)
        for piece in pieces:
            self.assertEqual(len(piece.Shape.Solids), 1)

    def testExtrusionOfSketchBinderGoesTheSameWayAsOfSketch(self):
        # GH-19012: the normal of a binder of a rotated sketch was guessed from its wires
        V = FreeCAD.Vector
        for angle in (20, 60, 100, 170):
            sketch = self.doc.addObject("Sketcher::SketchObject", "Sketch")
            points = [V(0, 0, 0), V(4, 0, 0), V(4, 3, 0), V(0, 3, 0)]
            for i in range(4):
                sketch.addGeometry(Part.LineSegment(points[i], points[(i + 1) % 4]))
            sketch.Placement = FreeCAD.Placement(V(1, 2, 3), FreeCAD.Rotation(V(1, 0, 0), angle))
            binder = self.doc.addObject("PartDesign::SubShapeBinder", "Binder")
            binder.Support = [(sketch, "")]
            self.doc.recompute()
            centers = []
            for source in (sketch, binder):
                extrusion = self.doc.addObject("Part::Extrusion", "Extrude")
                extrusion.Base = source
                extrusion.DirMode = "Normal"
                extrusion.LengthFwd = 5
                extrusion.Solid = True
                self.doc.recompute()
                centers.append(extrusion.Shape.BoundBox.Center)
            self.assertAlmostEqual((centers[0] - centers[1]).Length, 0, places=6)

    def testThreePointsPlaneFromTwoEdgesMeetingInAPoint(self):
        # GH-34687: the shared end point counts once, the other end of the 2nd edge is used
        V = FreeCAD.Vector
        line1 = self.doc.addObject("Part::Line", "Line1")
        line1.X2 = 10
        line1.Y2 = 0
        line1.Z2 = 0
        line2 = self.doc.addObject("Part::Line", "Line2")
        line2.X2 = 0
        line2.Y2 = 10
        line2.Z2 = 5
        self.doc.recompute()
        for refs in ([(line1, "Edge1"), (line2, "Edge1")], [(line2, "Edge1"), (line1, "Edge1")]):
            sketch = self.doc.addObject("Sketcher::SketchObject", "Sketch")
            sketch.AttachmentSupport = refs
            sketch.MapMode = "ThreePointsPlane"
            self.doc.recompute()
            self.assertNotIn("Invalid", sketch.State)
            normal = sketch.Placement.Rotation.multVec(V(0, 0, 1))
            self.assertAlmostEqual(abs(normal.dot(V(0, -5, 10).normalize())), 1, places=6)

    def testSliceWarnsWhenTheBaseIsNotASolid(self):
        # GH-22438: a plane as base and a solid as tool gives faces, say so
        import BOPTools.SplitFeatures as SF

        base = self.doc.addObject("Part::Feature", "Plane")
        base.Shape = Part.makePlane(30, 30, FreeCAD.Vector(-10, -10, 5))
        tool = self.doc.addObject("Part::Feature", "Box")
        tool.Shape = Part.makeBox(10, 10, 10)
        sliced = SF.makeSlice("Slice")
        sliced.Base = base
        sliced.Tools = [tool]
        sliced.Mode = "Split"
        messages = []
        original = FreeCAD.Console.PrintWarning
        FreeCAD.Console.PrintWarning = messages.append
        try:
            self.doc.recompute()
        finally:
            FreeCAD.Console.PrintWarning = original
        self.assertTrue(any("not a solid" in message for message in messages))
        self.assertFalse(sliced.Shape.Solids)

    def testPatternDirectionAxisOutOfRangeIsAnError(self):
        # PIT-P0566: an Axis index the sketch does not have used to fall back to a default axis
        V = FreeCAD.Vector
        body = self.doc.addObject("PartDesign::Body", "Body")
        box = body.newObject("PartDesign::AdditiveBox", "Box")
        sketch = body.newObject("Sketcher::SketchObject", "Direction")
        sketch.addGeometry(Part.LineSegment(V(0, 0, 0), V(10, 0, 0)), True)
        self.doc.recompute()
        pattern = body.newObject("PartDesign::LinearPattern", "Pattern")
        pattern.Originals = [box]
        pattern.Occurrences = 3
        pattern.Length = 20
        pattern.Direction = (sketch, ["Axis0"])
        self.doc.recompute()
        self.assertNotIn("Invalid", pattern.State)
        pattern.Direction = (sketch, ["Axis99"])
        self.doc.recompute()
        self.assertIn("Invalid", pattern.State)

    def testSolidLoftOfOpenSectionsIsAnError(self):
        # GH-31307: no error was reported for an invalid solid made from open sections
        V = FreeCAD.Vector

        def arc(z):
            return Part.ArcOfCircle(Part.Circle(V(0, 0, z), V(0, 0, 1), 5), 0, math.pi).toShape()

        sections = []
        for i, z in enumerate((0, 10)):
            section = self.doc.addObject("Part::Feature", "Arc%d" % i)
            section.Shape = arc(z)
            sections.append(section)
        loft = self.doc.addObject("Part::Loft", "Loft")
        loft.Sections = sections
        loft.Solid = True
        self.doc.recompute()
        self.assertIn("Invalid", loft.State)
        loft.Solid = False
        self.doc.recompute()
        self.assertNotIn("Invalid", loft.State)

    def testShapeFixModesAcceptTriStateInts(self):
        # PIT-P0465: the OCCT default -1 can be set again from Python
        box = Part.makeBox(1, 1, 1)
        fixers = (
            (Part.ShapeFix.Shape(box), "FixSolidMode"),
            (Part.ShapeFix.Face(box.Faces[0]), "FixOrientationMode"),
            (Part.ShapeFix.Wire(box.Faces[0].OuterWire, box.Faces[0], 1e-7), "FixReorderMode"),
        )
        for fixer, attr in fixers:
            setattr(fixer, attr, 0)
            self.assertFalse(getattr(fixer, attr))
            setattr(fixer, attr, -1)
            setattr(fixer, attr, True)
            self.assertTrue(getattr(fixer, attr))
            setattr(fixer, attr, False)
            self.assertFalse(getattr(fixer, attr))
            with self.assertRaises(TypeError):
                setattr(fixer, attr, "yes")


class PartFaceFromOffsetWire(unittest.TestCase):
    # GH-17708: Part.Face of a wire made of offset curves was invalid
    X = [
        4.0,
        4.00222799,
        4.00891543,
        4.02007274,
        4.03571724,
        4.05587304,
        4.0805709,
        4.10984812,
        4.14374827,
        4.18232098,
        4.22562162,
        4.27371098,
        4.32665483,
        4.38452351,
        4.44739137,
        4.51533622,
        4.58843867,
        4.66678142,
        4.75044842,
        4.83952405,
        4.93409208,
        5.0342347,
        5.14003128,
        5.25155722,
        5.36888254,
        5.4920705,
        5.62117606,
        5.75624426,
        5.89730852,
        6.04438884,
        6.19748998,
        6.35659948,
        6.5216857,
        6.69269582,
        6.86955379,
        7.05215823,
        7.24038049,
        7.4340626,
        7.63301538,
        7.83701659,
        8.0458093,
        8.25910031,
        8.47655885,
        8.69781545,
        8.92246115,
        9.15004697,
        9.38008368,
        9.61204203,
        9.84535332,
        10.07941043,
        10.31356926,
        10.54715073,
        10.77944313,
        11.00970512,
        11.23716912,
        11.46104518,
        11.68052538,
        11.89478861,
        12.10300579,
        12.30434548,
        12.49797972,
        12.68309018,
        12.85887452,
        13.02455282,
        13.17937404,
        13.32262248,
        13.45362404,
        13.57175231,
        13.67643434,
        13.76715599,
        13.84346687,
        13.90498464,
        13.9513988,
        13.98247371,
        13.99805097,
        13.99805097,
        13.98247371,
        13.9513988,
        13.90498464,
        13.84346687,
        13.76715599,
        13.67643434,
        13.57175231,
        13.45362404,
        13.32262248,
        13.17937404,
        13.02455282,
        12.85887452,
        12.68309018,
        12.49797972,
        12.30434548,
        12.10300579,
        11.89478861,
        11.68052538,
        11.46104518,
        11.23716912,
        11.00970512,
        10.77944313,
        10.54715073,
        10.31356926,
        10.07941043,
        9.84535332,
        9.61204203,
        9.38008368,
        9.15004697,
        8.92246115,
        8.69781545,
        8.47655885,
        8.25910031,
        8.0458093,
        7.83701659,
        7.63301538,
        7.4340626,
        7.24038049,
        7.05215823,
        6.86955379,
        6.69269582,
        6.5216857,
        6.35659948,
        6.19748998,
        6.04438884,
        5.89730852,
        5.75624426,
        5.62117606,
        5.4920705,
        5.36888254,
        5.25155722,
        5.14003128,
        5.0342347,
        4.93409208,
        4.83952405,
        4.75044842,
        4.66678142,
        4.58843867,
        4.51533622,
        4.44739137,
        4.38452351,
        4.32665483,
        4.27371098,
        4.22562162,
        4.18232098,
        4.14374827,
        4.10984812,
        4.0805709,
        4.05587304,
        4.03571724,
        4.02007274,
        4.00891543,
        4.00222799,
        4.0,
    ]
    Z = [
        -4.84194705,
        -4.94759094,
        -5.05316445,
        -5.15859646,
        -5.26381438,
        -5.3687434,
        -5.47330575,
        -5.57741995,
        -5.68100008,
        -5.783955,
        -5.88618763,
        -5.98759416,
        -6.08806333,
        -6.18747563,
        -6.28570261,
        -6.38260607,
        -6.47803738,
        -6.57183674,
        -6.66383247,
        -6.75384038,
        -6.84166311,
        -6.92708951,
        -7.00989417,
        -7.08983686,
        -7.16666221,
        -7.24009931,
        -7.30986154,
        -7.37564643,
        -7.43713571,
        -7.49399542,
        -7.54587626,
        -7.59241405,
        -7.6332304,
        -7.6679336,
        -7.69611969,
        -7.71737375,
        -7.73127151,
        -7.73738111,
        -7.73526515,
        -7.72448306,
        -7.70459361,
        -7.67515783,
        -7.63574207,
        -7.58592132,
        -7.52528284,
        -7.45342988,
        -7.36998567,
        -7.27459755,
        -7.16694115,
        -7.04672474,
        -6.91369352,
        -6.76763396,
        -6.60837797,
        -6.43580706,
        -6.24985614,
        -6.05051721,
        -5.8378426,
        -5.6119479,
        -5.37301441,
        -5.12129106,
        -4.85709578,
        -4.58081629,
        -4.29291017,
        -3.99390429,
        -3.68439353,
        -3.36503877,
        -3.03656411,
        -2.69975349,
        -2.35544645,
        -2.00453343,
        -1.64795025,
        -1.28667222,
        -0.92170761,
        -0.55409078,
        -0.18487501,
        0.18487501,
        0.55409078,
        0.92170761,
        1.28667222,
        1.64795025,
        2.00453343,
        2.35544645,
        2.69975349,
        3.03656411,
        3.36503877,
        3.68439353,
        3.99390429,
        4.29291017,
        4.58081629,
        4.85709578,
        5.12129106,
        5.37301441,
        5.6119479,
        5.8378426,
        6.05051721,
        6.24985614,
        6.43580706,
        6.60837797,
        6.76763396,
        6.91369352,
        7.04672474,
        7.16694115,
        7.27459755,
        7.36998567,
        7.45342988,
        7.52528284,
        7.58592132,
        7.63574207,
        7.67515783,
        7.70459361,
        7.72448306,
        7.73526515,
        7.73738111,
        7.73127151,
        7.71737375,
        7.69611969,
        7.6679336,
        7.6332304,
        7.59241405,
        7.54587626,
        7.49399542,
        7.43713571,
        7.37564643,
        7.30986154,
        7.24009931,
        7.16666221,
        7.08983686,
        7.00989417,
        6.92708951,
        6.84166311,
        6.75384038,
        6.66383247,
        6.57183674,
        6.47803738,
        6.38260607,
        6.28570261,
        6.18747563,
        6.08806333,
        5.98759416,
        5.88618763,
        5.783955,
        5.68100008,
        5.57741995,
        5.47330575,
        5.3687434,
        5.26381438,
        5.15859646,
        5.05316445,
        4.94759094,
        4.84194705,
    ]

    def testFaceOfOffsetWireIsValid(self):
        points = [FreeCAD.Vector(x, 0, z) for x, z in zip(self.X, self.Z)]
        curve = Part.BSplineCurve()
        curve.interpolate(points, PeriodicFlag=False)
        wire = Part.Wire(curve.toShape())
        vertexes = wire.OrderedVertexes
        closure = Part.makePolygon([vertexes[-1].Point, vertexes[0].Point])
        closed = Part.Wire([wire, closure])
        offset = Part.Shape(closed).makeOffset2D(0.5, 0, fill=False, intersection=True)
        self.assertTrue(Part.Face(offset).isValid())
        self.assertTrue(Part.Face(closed).isValid())
