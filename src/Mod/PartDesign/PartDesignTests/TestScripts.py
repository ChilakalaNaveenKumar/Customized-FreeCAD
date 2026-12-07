# SPDX-License-Identifier: LGPL-2.1-or-later

# Tests for the helper scripts shipped with PartDesign (Scripts, fcgear, fcsprocket,
# SprocketFeature).

import importlib.util
import math
import pathlib
import unittest

import FreeCAD
import Part
from FreeCAD import Vector

MOD_PATH = pathlib.Path(__file__).resolve().parent.parent


def loadScript(name):
    path = MOD_PATH / "Scripts" / f"{name}.py"
    spec = importlib.util.spec_from_file_location(f"PartDesignScripts_{name}", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class TestScripts(unittest.TestCase):
    def setUp(self):
        self.Doc = FreeCAD.newDocument("PartDesignTestScripts")

    def tearDown(self):
        FreeCAD.closeDocument(self.Doc.Name)

    def testParallelepipedEdgesFollowVectors(self):
        module = loadScript("Parallelepiped")
        obj = self.Doc.addObject("Part::FeaturePython", "Parallelepiped")
        module.Parallelepiped(obj)
        obj.A = Vector(2, 1, 0)
        obj.B = Vector(0, 3, 0)
        obj.C = Vector(0, 0, 1)
        self.assertAlmostEqual(obj.Shape.Volume, 6.0)
        for vec in (obj.A, obj.B, obj.C):
            self.assertTrue(
                any(v.Point.isEqual(vec, 1e-7) for v in obj.Shape.Vertexes),
                f"no vertex at {vec}",
            )

    def testEpitrochoidZeroRadius(self):
        module = loadScript("Epitrochoid")
        obj = self.Doc.addObject("Part::FeaturePython", "Epitrochoid")
        proxy = module.Epitrochoid(obj)
        obj.Radius2 = 0
        with self.assertRaises(ValueError):
            proxy.execute(obj)

    def testRadialCopyProperties(self):
        module = loadScript("RadialCopy")
        obj = self.Doc.addObject("Part::FeaturePython", "RadialCopy")
        proxy = module.RadialCopy(obj)
        self.assertEqual(obj.getTypeIdOfProperty("Angle"), "App::PropertyAngle")
        proxy.execute(obj)  # no source yet, must not fail
        with self.assertRaises(ValueError):
            module.makeCopy(Part.makeBox(1, 1, 1), 10, 0)

    def testRadialCopyCount(self):
        module = loadScript("RadialCopy")
        result = module.makeCopy(Part.makeBox(1, 1, 1), 10, 90)
        self.assertEqual(len(result.Solids), 4)
        self.assertAlmostEqual(result.Volume, 4.0)

    def testDistanceBoltLengthIsEdgeLength(self):
        module = loadScript("DistanceBolt")
        obj = self.Doc.addObject("Part::FeaturePython", "Bolt")
        proxy = module.DistanceBolt(obj)
        obj.Edges = 4
        obj.Length = 10
        obj.Radius = 4
        obj.Height = 20
        proxy.execute(obj)
        expected = (10 * 10 - math.pi * 4 * 4) * 20
        self.assertAlmostEqual(obj.Shape.Volume, expected, places=3)

    def testFilletArcRejectsCoincidentPoints(self):
        import PartDesign

        p = Vector(1, 0, 0)
        with self.assertRaises((ValueError, RuntimeError)):
            PartDesign.makeFilletArc(Vector(0, 0, 0), p, p, Vector(0, 0, 1), 1.0, True)
        module = loadScript("FilletArc")
        v = module.Vector(1, 0, 0)
        with self.assertRaises(ValueError):
            module.makeFilletArc(module.Vector(0, 0, 0), v, v, module.Vector(0, 0, 1), 1.0, True)

    def testFilletArcSelfTest(self):
        module = loadScript("FilletArc")
        module.test()  # used to raise NameError (makeArc)


class TestGearAndSprocketScripts(unittest.TestCase):
    def setUp(self):
        self.Doc = FreeCAD.newDocument("PartDesignTestSprocket")

    def tearDown(self):
        FreeCAD.closeDocument(self.Doc.Name)

    def testSvgGearIsImportable(self):
        import fcgear.svggear  # noqa: F401

    def testWireBuilderMoveAppliesTheta(self):
        from fcgear import fcgear

        builder = fcgear.FCWireBuilder()
        builder.theta = math.pi / 2
        builder.move((1, 0))
        self.assertTrue(builder.pos.isEqual(Vector(0, 1, 0), 1e-9))

    def testNewtonSolverReportsDomainErrors(self):
        from fcgear import involute

        with self.assertRaises(RuntimeError):
            involute.findRootNewton(lambda x: math.sqrt(x - 2), lambda x: 1.0, 0.0, 1.0)

    def makeSprocket(self, teeth):
        import SprocketFeature

        obj = SprocketFeature.makeSprocket("Sprocket")
        obj.NumberOfTeeth = teeth
        self.Doc.recompute()
        return obj

    def testSprocketCreatedWithoutGui(self):
        obj = self.makeSprocket(12)
        self.assertTrue(obj.isValid())
        self.assertGreater(len(obj.SprocketReference), 0)
        self.assertTrue(obj.Shape.isClosed())

    def testSprocketTeethAreIdentical(self):
        teeth = 12
        obj = self.makeSprocket(teeth)
        lengths = [e.Length for e in obj.Shape.OrderedEdges]
        self.assertEqual(len(lengths), 8 * teeth)
        for i in range(8, len(lengths)):
            self.assertAlmostEqual(lengths[i], lengths[i - 8], places=6, msg=f"edge {i}")

    def testSprocketPropertiesHaveDocumentation(self):
        obj = self.makeSprocket(12)
        self.assertTrue(obj.getDocumentationOfProperty("Pitch"))

    def testSprocketImpossibleProportionsGiveClearError(self):
        from fcsprocket import sprocket
        from fcsprocket.fcsprocket import FCWireBuilder

        with self.assertRaises(ValueError) as context:
            sprocket.CreateSprocket(FCWireBuilder(), 5.0, 8, 40.0)
        self.assertIn("can be built", str(context.exception))

    def testSprocketInvalidParameters(self):
        from fcsprocket import sprocket
        from fcsprocket.fcsprocket import FCWireBuilder

        for teeth, pitch, roller in ((2, 0.375, 0.2), (5.5, 0.375, 0.2), (12, 0, 0.2), (12, 1, -1)):
            with self.assertRaises(ValueError, msg=f"{teeth} {pitch} {roller}"):
                sprocket.CreateSprocket(FCWireBuilder(), pitch, teeth, roller)
