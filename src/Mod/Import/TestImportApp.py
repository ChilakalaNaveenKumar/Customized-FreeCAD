# SPDX-License-Identifier: LGPL-2.1-or-later

# **************************************************************************
#                                                                         *
#   This file is part of FreeCAD.                                         *
#                                                                         *
#   FreeCAD is free software: you can redistribute it and/or modify it    *
#   under the terms of the GNU Lesser General Public License as           *
#   published by the Free Software Foundation, either version 2.1 of the  *
#   License, or (at your option) any later version.                       *
#                                                                         *
#   FreeCAD is distributed in the hope that it will be useful, but        *
#   WITHOUT ANY WARRANTY; without even the implied warranty of            *
#   MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See the GNU      *
#   Lesser General Public License for more details.                       *
#                                                                         *
#   You should have received a copy of the GNU Lesser General Public      *
#   License along with FreeCAD. If not, see                               *
#   <https://www.gnu.org/licenses/>.                                      *
#                                                                         *
# **************************************************************************

import math
import os
import re
import shutil
import tempfile
import unittest
import FreeCAD as App
import Import


class StepExportColorTest(unittest.TestCase):
    def setUp(self):
        self.fileName = os.path.join(tempfile.gettempdir(), "ImportStepExportColorTest.step")
        self.doc = App.newDocument()

    def tearDown(self):
        App.closeDocument(self.doc.Name)
        if os.path.exists(self.fileName):
            os.remove(self.fileName)

    def testOutOfRangeAlphaIsClamped(self):
        """An out-of-range alpha must not reach OCCT unchecked (#33758)"""
        box = self.doc.addObject("Part::Box", "Box")
        self.doc.recompute()

        # Alpha of 1 - 60 (a transparency given in percent instead of 0..1)
        Import.export([(box, [(0.6, 0.62, 0.7, -59.0)] * 6)], self.fileName)

        with open(self.fileName, encoding="utf-8") as f:
            content = f.read()
        values = [float(v) for v in re.findall(r"SURFACE_STYLE_TRANSPARENT\(([^)]*)\)", content)]
        self.assertTrue(values)
        for value in values:
            self.assertGreaterEqual(value, 0.0)
            self.assertLessEqual(value, 1.0)

    def testExportWithNothingToWriteRaises(self):
        """GH-20641: a STEP export that transfers no shape is an error, not a missing file"""
        empty = self.doc.addObject("Part::Feature", "Empty")
        with self.assertRaises(Exception):
            Import.export([empty], self.fileName)
        self.assertFalse(os.path.exists(self.fileName))


class StepNestedAssemblyBudgetTest(unittest.TestCase):
    """GH-31724: a few kilobytes of nested assemblies must not expand without bound."""

    def setUp(self):
        self.fileName = os.path.join(tempfile.gettempdir(), "ImportStepNestedAssembly.step")
        self.doc = App.newDocument()
        self.grp = App.ParamGet("User parameter:BaseApp/Preferences/Mod/Import/hSTEP")
        self.grp.RemInt("MaxInstances")

    def tearDown(self):
        self.grp.RemInt("MaxInstances")
        App.closeDocument(self.doc.Name)
        if os.path.exists(self.fileName):
            os.remove(self.fileName)

    @staticmethod
    def nestedAssemblyStep(levels, fanout=2):
        """STEP text: a vertex part, then `levels` assemblies each holding `fanout` uses of the previous one."""
        out = [
            "ISO-10303-21;\nHEADER;\nFILE_DESCRIPTION(('nested'),'2;1');\n"
            "FILE_NAME('nested','2026-01-01T00:00:00',(''),(''),'','','');\n"
            "FILE_SCHEMA(('AUTOMOTIVE_DESIGN { 1 0 10303 214 1 1 1 1 }'));\nENDSEC;\nDATA;\n"
            "#1=APPLICATION_PROTOCOL_DEFINITION('international standard','automotive_design',2000,#2);\n"
            "#2=APPLICATION_CONTEXT('core data for automotive mechanical design processes');\n"
            "#3=PRODUCT_CONTEXT('',#2,'mechanical');\n"
            "#4=PRODUCT_DEFINITION_CONTEXT('part definition',#2,'design');\n"
            "#5=(GEOMETRIC_REPRESENTATION_CONTEXT(3) GLOBAL_UNIT_ASSIGNED_CONTEXT((#6,#7,#8))"
            " REPRESENTATION_CONTEXT('',''));\n"
            "#6=(LENGTH_UNIT() NAMED_UNIT(*) SI_UNIT(.MILLI.,.METRE.));\n"
            "#7=(NAMED_UNIT(*) PLANE_ANGLE_UNIT() SI_UNIT($,.RADIAN.));\n"
            "#8=(NAMED_UNIT(*) SI_UNIT($,.STERADIAN.) SOLID_ANGLE_UNIT());\n"
            "#9=CARTESIAN_POINT('',(0.,0.,0.));\n#10=DIRECTION('',(0.,0.,1.));\n"
            "#11=DIRECTION('',(1.,0.,0.));\n#12=AXIS2_PLACEMENT_3D('',#9,#10,#11);\n"
            "#13=GEOMETRIC_CURVE_SET('',(#9));\n"
        ]

        def product(n, name, items, kind="SHAPE_REPRESENTATION"):
            out.append(
                f"#{n}=SHAPE_DEFINITION_REPRESENTATION(#{n+1},#{n+5});\n"
                f"#{n+1}=PRODUCT_DEFINITION_SHAPE('','',#{n+2});\n"
                f"#{n+2}=PRODUCT_DEFINITION('design','',#{n+3},#4);\n"
                f"#{n+3}=PRODUCT_DEFINITION_FORMATION('','',#{n+4});\n"
                f"#{n+4}=PRODUCT('{name}','{name}','',(#3));\n"
                f"#{n+5}={kind}('',({items}),#5);\n"
            )

        product(20, "Leaf", "#12,#13", "GEOMETRICALLY_BOUNDED_WIREFRAME_SHAPE_REPRESENTATION")
        prev, n = 20, 100
        for level in range(1, levels + 1):
            axes = []
            for k in range(fanout):
                out.append(
                    f"#{n}=CARTESIAN_POINT('',({k}.,{level}.,0.));\n"
                    f"#{n+1}=AXIS2_PLACEMENT_3D('',#{n},#10,#11);\n"
                )
                axes.append(n + 1)
                n += 2
            this = n
            product(this, f"L{level}", ",".join(f"#{a}" for a in [12] + axes))
            n += 6
            for k, axis in enumerate(axes):
                out.append(
                    f"#{n}=CONTEXT_DEPENDENT_SHAPE_REPRESENTATION(#{n+1},#{n+3});\n"
                    f"#{n+1}=(REPRESENTATION_RELATIONSHIP('','',#{prev+5},#{this+5})"
                    f" REPRESENTATION_RELATIONSHIP_WITH_TRANSFORMATION(#{n+2})"
                    " SHAPE_REPRESENTATION_RELATIONSHIP());\n"
                    f"#{n+2}=ITEM_DEFINED_TRANSFORMATION('','',#12,#{axis});\n"
                    f"#{n+3}=PRODUCT_DEFINITION_SHAPE('','',#{n+4});\n"
                    f"#{n+4}=NEXT_ASSEMBLY_USAGE_OCCURRENCE('{level}_{k}','','',#{this+2},#{prev+2},$);\n"
                )
                n += 5
            prev = this
        out.append("ENDSEC;\nEND-ISO-10303-21;\n")
        return "".join(out)

    def _insert(self, levels):
        with open(self.fileName, "w", encoding="ascii") as stream:
            stream.write(self.nestedAssemblyStep(levels))
        Import.insert(self.fileName, self.doc.Name)
        return len(self.doc.findObjects("Part::Feature"))

    def testSmallAssemblyStillImports(self):
        self.assertEqual(self._insert(3), 8)

    def testExponentialAssemblyIsRefused(self):
        # 2**40 instances from a 20 kB file
        with self.assertRaises(Exception) as caught:
            self._insert(40)
        self.assertIn("MaxInstances", str(caught.exception))
        self.assertEqual(self.doc.Objects, [])

    def testLimitIsConfigurable(self):
        self.grp.SetInt("MaxInstances", 4)
        with self.assertRaises(Exception):
            self._insert(3)
        self.grp.SetInt("MaxInstances", 0)
        self.assertEqual(self._insert(3), 8)


class GltfNodeScaleTest(unittest.TestCase):
    """GH-24930: the scale of glTF nodes was dropped, a Placement cannot hold it."""

    def setUp(self):
        self.fileName = os.path.join(tempfile.gettempdir(), "ImportGltfNodeScale.gltf")
        self.doc = App.newDocument()

    def tearDown(self):
        App.closeDocument(self.doc.Name)
        if os.path.exists(self.fileName):
            os.remove(self.fileName)

    def _insert(self, nodes, **options):
        import base64
        import json
        import struct

        # one triangle (0,0,0) (1,0,0) (0,1,0), in metres
        data = struct.pack("<9f", 0, 0, 0, 1, 0, 0, 0, 1, 0) + struct.pack("<3H", 0, 1, 2) + b"\0\0"
        uri = "data:application/octet-stream;base64," + base64.b64encode(data).decode()
        gltf = {
            "asset": {"version": "2.0"},
            "scene": 0,
            "scenes": [{"nodes": [0]}],
            "nodes": nodes,
            "meshes": [
                {"name": "Tri", "primitives": [{"attributes": {"POSITION": 0}, "indices": 1}]}
            ],
            "buffers": [{"byteLength": len(data), "uri": uri}],
            "bufferViews": [
                {"buffer": 0, "byteOffset": 0, "byteLength": 36},
                {"buffer": 0, "byteOffset": 36, "byteLength": 6},
            ],
            "accessors": [
                {
                    "bufferView": 0,
                    "componentType": 5126,
                    "count": 3,
                    "type": "VEC3",
                    "min": [0, 0, 0],
                    "max": [1, 1, 0],
                },
                {"bufferView": 1, "componentType": 5123, "count": 3, "type": "SCALAR"},
            ],
        }
        with open(self.fileName, "w", encoding="ascii") as stream:
            json.dump(gltf, stream)
        Import.insert(self.fileName, self.doc.Name, **options)
        self.doc.recompute()

    def _xRanges(self, typeId="Part::Feature"):
        boxes = [o.Shape.BoundBox for o in self.doc.Objects if o.TypeId == typeId]
        return sorted((round(b.XMin), round(b.XMax)) for b in boxes)

    def testScaleOfParentAndLeafNodesIsApplied(self):
        nodes = [
            {"name": "Root", "scale": [2, 2, 2], "children": [1]},
            {"name": "Child", "translation": [10, 0, 0], "children": [2]},
            {"name": "Leaf", "mesh": 0, "scale": [3, 3, 3]},
        ]
        self._insert(nodes, merge=False)
        # the triangle is 2 * 3 m wide and the offset of its parent is doubled
        self.assertEqual(self._xRanges("App::Part"), [(20000, 26000), (20000, 26000)])
        self.assertEqual(len(self.doc.findObjects("Part::Feature")), 1)

    def testMeshUsedAtDifferentScalesGetsOneShapePerScale(self):
        nodes = [
            {"name": "Root", "children": [1, 2, 3]},
            {"name": "A", "mesh": 0, "scale": [2, 2, 2]},
            {"name": "B", "mesh": 0, "scale": [2, 2, 2], "translation": [10, 0, 0]},
            {"name": "C", "mesh": 0, "scale": [5, 5, 5], "translation": [20, 0, 0]},
        ]
        self._insert(nodes, merge=False)
        self.assertEqual(self._xRanges(), [(0, 2000), (10000, 12000), (20000, 25000)])

    def testEqualScalesKeepTheSharedInstance(self):
        nodes = [
            {"name": "Root", "children": [1, 2, 3]},
            {"name": "A", "mesh": 0, "scale": [2, 2, 2]},
            {"name": "B", "mesh": 0, "scale": [2, 2, 2], "translation": [10, 0, 0]},
            {"name": "C", "mesh": 0, "scale": [5, 5, 5], "translation": [20, 0, 0]},
        ]
        self._insert(nodes, merge=False, useLinkGroup=True)
        # A and B link to one 2 m triangle, C has its own 5 m one
        self.assertEqual(self._xRanges(), [(0, 2000), (20000, 25000)])
        self.assertEqual(self._xRanges("App::Link"), [(10000, 12000)])

    def testUnscaledSceneIsUnchanged(self):
        nodes = [
            {"name": "Root", "children": [1, 2]},
            {"name": "A", "mesh": 0},
            {"name": "B", "mesh": 0, "translation": [10, 0, 0]},
        ]
        self._insert(nodes, merge=False)
        self.assertEqual(self._xRanges(), [(0, 1000), (10000, 11000)])


class ExportEdgeWithoutCurveTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.doc = App.newDocument()

    def tearDown(self):
        App.closeDocument(self.doc.Name)
        shutil.rmtree(self.dir, ignore_errors=True)

    def _mirroredCylinder(self, dropCurve3d):
        import Part

        # Drop the first edge's curve on the cylinder face (and its 3D curve) from the BREP text
        lines = Part.makeCylinder(5, 10).exportBrepToString().split("\n")
        edge = lines.index("Ed")
        drop = {edge + 3} | ({edge + 2} if dropCurve3d else set())
        shape = Part.Shape()
        shape.importBrepFromString("\n".join(l for i, l in enumerate(lines) if i not in drop))
        obj = self.doc.addObject("Part::Feature", "Mirror")
        obj.Shape = shape.mirror(App.Vector(), App.Vector(1, 0, 0))
        return obj

    def testExportDoesNotCrash(self):
        """A mirrored shape with an edge missing its curves segfaulted the writers (#34763)"""
        import Part

        for ext in ("step", "iges"):
            fileName = os.path.join(self.dir, "out." + ext)
            Import.export([self._mirroredCylinder(False)], fileName)
            self.assertAlmostEqual(Part.read(fileName).Volume, math.pi * 250, 1)
            # Without any curve left the edge cannot be repaired: an error instead of a crash
            with self.assertRaisesRegex(Exception, "edge without geometry"):
                Import.export([self._mirroredCylinder(True)], fileName)


class StepExportShapelessObjectTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.doc = App.newDocument()

    def tearDown(self):
        App.closeDocument(self.doc.Name)
        shutil.rmtree(self.dir, ignore_errors=True)

    def testDataOnlyObjectIsNotReportedAsNullShape(self):
        """A shape-less Python feature in an exported part printed a null-shape warning (#24091)"""
        part = self.doc.addObject("App::Part", "Part")
        box = self.doc.addObject("Part::Box", "Box")
        variables = self.doc.addObject("App::FeaturePython", "Variables")
        part.addObjects([box, variables])
        self.doc.recompute()
        log = os.path.join(self.dir, "stderr.txt")
        saved = os.dup(2)
        with open(log, "w") as f:
            os.dup2(f.fileno(), 2)
            try:
                Import.export([part], os.path.join(self.dir, "part.step"))
            finally:
                os.dup2(saved, 2)
                os.close(saved)
        with open(log) as f:
            self.assertNotIn("Variables has null shape", f.read())


class StepExportNamingTest(unittest.TestCase):
    """Product names and units of exported STEP files (#25617, #24962, #20546, #18078)"""

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.doc = App.newDocument()

    def tearDown(self):
        App.closeDocument(self.doc.Name)
        shutil.rmtree(self.dir, ignore_errors=True)

    def _export(self, objs):
        fileName = os.path.join(self.dir, "out.step")
        Import.export(objs, fileName)
        with open(fileName, encoding="utf-8") as f:
            return f.read()

    def _products(self, objs):
        return re.findall(r"PRODUCT\('([^']*)'", self._export(objs))

    def testBodyIsNamedAfterTheBodyNotItsTip(self):
        body = self.doc.addObject("PartDesign::Body", "Body")
        body.Label = "Housing"
        box = self.doc.addObject("PartDesign::AdditiveBox", "Box")
        body.addObject(box)
        self.doc.recompute()
        fillet = self.doc.addObject("PartDesign::Fillet", "Fillet")
        fillet.Base = (box, ["Edge1"])
        body.addObject(fillet)
        self.doc.recompute()
        self.assertEqual(body.Tip, fillet)
        self.assertEqual(self._products([body]), ["Housing"])

    def testPartAndChildrenKeepTheirLabels(self):
        part = self.doc.addObject("App::Part", "Part")
        part.Label = "Assembly"
        box = self.doc.addObject("Part::Box", "Box")
        box.Label = "Lid"
        part.addObject(box)
        link = self.doc.addObject("App::Link", "Link")
        link.LinkedObject = box
        link.Label = "LidCopy"
        self.doc.recompute()
        self.assertEqual(self._products([part]), ["Assembly", "Lid"])
        self.assertEqual(self._products([link]), ["LidCopy"])

    def testInchExportWritesInches(self):
        import Part

        box = self.doc.addObject("Part::Box", "Box")
        box.Length = box.Width = box.Height = 25.4
        self.doc.recompute()
        old = Part.exportUnits()["write.step.unit"]
        Part.exportUnits("INCH")
        try:
            content = self._export([box])
        finally:
            Part.exportUnits(old)
        self.assertIn("INCH", content)
        coords = re.findall(r"CARTESIAN_POINT\('[^']*',\(([^)]*)\)", content)
        values = {abs(float(v)) for c in coords for v in c.split(",")}
        self.assertEqual(max(values), 1.0)
        shape = Part.read(os.path.join(self.dir, "out.step"))
        self.assertAlmostEqual(shape.BoundBox.XLength, 25.4, 6)


class DxfExportDraftContentTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.doc = App.newDocument()

    def tearDown(self):
        App.closeDocument(self.doc.Name)
        shutil.rmtree(self.dir, ignore_errors=True)

    def testTextsPointsDimensionsAndLayersAreWritten(self):
        """The C++ DXF writer dropped Draft texts, points and dimensions (OUR-BIM-05)"""
        import Draft

        line = Draft.make_line(App.Vector(0, 0, 0), App.Vector(10, 0, 0))
        layer = Draft.make_layer("Walls")
        layer.Group = [line]
        text = Draft.make_text(["Hello", "World"], App.Vector(1, 2, 0))
        point = Draft.make_point(5, 5, 0)
        dim = Draft.make_linear_dimension(
            App.Vector(0, 0, 0), App.Vector(10, 0, 0), App.Vector(5, 4, 0)
        )
        self.doc.recompute()
        path = os.path.join(self.dir, "draft.dxf")
        Import.writeDXFObject([line, text, point, dim], path)
        with open(path) as f:
            lines = [l.strip() for l in f]
        pairs = list(zip(lines[::2], lines[1::2]))
        entities = [v for c, v in pairs if c == "0"]
        self.assertIn("POINT", entities)
        self.assertIn("DIMENSION", entities)
        self.assertEqual(
            [v for c, v in pairs if c == "1" and v in ("Hello", "World")], ["Hello", "World"]
        )
        layers = {v for c, v in pairs if c == "8"}
        self.assertIn("Walls", layers)
        self.assertNotIn(line.Name, layers)


class StepWithoutProductTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.docs = []

    def tearDown(self):
        for doc in self.docs:
            App.closeDocument(doc.Name)
        shutil.rmtree(self.dir, ignore_errors=True)

    def testLooseEdgesSurviveImportWithoutMerge(self):
        """Without compound merge, edges beside a solid were dropped (#17807)"""
        import Part

        doc = App.newDocument()
        self.docs.append(doc)
        composite = doc.addObject("Part::Feature", "Composite")
        composite.Shape = Part.makeCompound(
            [
                Part.makeBox(10, 10, 10),
                Part.makeCircle(5, App.Vector(20, 0, 0)),
                Part.makeLine(App.Vector(0, 20, 0), App.Vector(10, 20, 0)),
            ]
        )
        path = os.path.join(self.dir, "composite.step")
        Import.export([composite], path)
        target = App.newDocument()
        self.docs.append(target)
        Import.insert(path, target.Name, merge=False)
        edges = sum(
            len(o.Shape.Edges)
            for o in target.Objects
            if o.isDerivedFrom("Part::Feature") and not o.Shape.isNull()
        )
        self.assertEqual(edges, 14)

    def testShapeWithoutProductIsImported(self):
        """A STEP file whose shape has no PRODUCT imported as nothing, silently (#15685)"""
        doc = App.newDocument()
        self.docs.append(doc)
        box = doc.addObject("Part::Box", "Box")
        doc.recompute()
        source = os.path.join(self.dir, "source.step")
        Import.export([box], source)
        with open(source) as f:
            head, rest = f.read().split("DATA;", 1)
        data, tail = rest.split("ENDSEC;", 1)
        dropped = ("PRODUCT", "SHAPE_DEFINITION_REPRESENTATION", "APPLICATION_")
        entities = re.findall(r"(#\d+\s*=\s*([A-Z_]*).*?;)\s*\n", data, re.S)
        kept = [e for e, kind in entities if not kind.startswith(dropped)]
        self.assertLess(len(kept), len(entities))
        path = os.path.join(self.dir, "noproduct.step")
        with open(path, "w") as f:
            f.write(head + "DATA;\n" + "\n".join(kept) + "\nENDSEC;" + tail)
        target = App.newDocument()
        self.docs.append(target)
        Import.insert(path, target.Name)
        volumes = [
            o.Shape.Volume
            for o in target.Objects
            if o.isDerivedFrom("Part::Feature") and not o.Shape.isNull()
        ]
        self.assertEqual(len(volumes), 1)
        self.assertAlmostEqual(volumes[0], 1000.0, 3)


class StepZTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.doc = App.newDocument("StepZSource")
        self.doc.addObject("Part::Box", "Box")
        self.doc.recompute()

    def tearDown(self):
        for name in list(App.listDocuments()):
            App.closeDocument(name)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def testExportKeepsChosenFileName(self):
        import stepZ

        target = os.path.join(self.tmp, "box.custom")
        stepZ.export([self.doc.Box], target)
        self.assertTrue(os.path.isfile(target))

    def testInsertGoesIntoGivenDocument(self):
        import stepZ

        target = os.path.join(self.tmp, "box.stpZ")
        stepZ.export([self.doc.Box], target)
        other = App.newDocument("StepZTarget")
        App.setActiveDocument(self.doc.Name)
        stepZ.insert(target, other)
        self.assertGreater(len(other.Objects), 0)
        self.assertEqual(len(self.doc.Objects), 1)


class LegacyImportTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.doc = App.newDocument("LegacyImportSource")

    def tearDown(self):
        for name in list(App.listDocuments()):
            App.closeDocument(name)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def testMergedCompoundHasNoLooseEdgesOrVertices(self):
        import Part

        boxes = Part.makeCompound(
            [Part.makeBox(1, 1, 1), Part.makeBox(1, 1, 1, App.Vector(5, 0, 0))]
        )
        obj = self.doc.addObject("Part::Feature", "Boxes")
        obj.Shape = boxes
        path = os.path.join(self.tmp, "boxes.step")
        Import.export([obj], path)

        target = App.newDocument("LegacyImportTarget")
        Import.insert(path, target.Name, merge=True, useLinkGroup=False)
        shapes = [o.Shape for o in target.Objects if hasattr(o, "Shape")]
        self.assertEqual(len(shapes), 1)
        self.assertEqual({c.ShapeType for c in shapes[0].childShapes(False)}, {"Solid"})

    def testWriteDxfObjectRejectsObjectWithoutShape(self):
        obj = self.doc.addObject("App::FeaturePython", "NoShape")
        with self.assertRaises(TypeError):
            Import.writeDXFObject(obj, os.path.join(self.tmp, "x.dxf"))


class DxfArcTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        for name in list(App.listDocuments()):
            App.closeDocument(name)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _read(self, entities):
        path = os.path.join(self.tmp, "arc.dxf")
        lines = ["0", "SECTION", "2", "ENTITIES"] + entities + ["0", "ENDSEC", "0", "EOF"]
        with open(path, "w") as f:
            f.write("\n".join(lines) + "\n")
        doc = App.newDocument("DxfArc")
        Import.readDXF(path, doc.Name)
        return [o for o in doc.Objects if hasattr(o, "Shape") and not o.Shape.isNull()]

    def _arc(self, normal_z):
        return [
            "0", "ARC", "8", "0",
            "10", "10.0", "20", "0.0", "30", "0.0",
            "40", "5.0", "50", "0.0", "51", "90.0",
            "210", "0.0", "220", "0.0", "230", str(normal_z),
        ]  # fmt: skip

    def testArcWithReversedExtrusionKeepsItsSweep(self):
        arc = self._read(self._arc(-1.0))
        self.assertEqual(len(arc), 1)
        shape = arc[0].Shape
        self.assertAlmostEqual(shape.Length, 5.0 * math.pi / 2.0, 3)
        self.assertAlmostEqual(shape.BoundBox.XMax, -10.0, 3)
        self.assertAlmostEqual(shape.BoundBox.XMin, -15.0, 3)

    def testArcWithDefaultExtrusion(self):
        arc = self._read(self._arc(1.0))
        shape = arc[0].Shape
        self.assertAlmostEqual(shape.Length, 5.0 * math.pi / 2.0, 3)
        self.assertAlmostEqual(shape.BoundBox.XMin, 10.0, 3)

    def testEveryPaperSpaceLayoutIsImported(self):
        """Only the active layout's paper space was imported, not the *Paper_Space<n> blocks (#22214)"""

        def line(x, paper):
            return ["0", "LINE", "8", "0"] + (["67", "1"] if paper else []) + [
                "10", str(x), "20", "0", "11", str(x), "21", "5"]  # fmt: skip

        lines = ["0", "SECTION", "2", "BLOCKS",
                 "0", "BLOCK", "8", "0", "2", "*Paper_Space", "70", "0",
                 "10", "0", "20", "0", "30", "0", "3", "*Paper_Space", "0", "ENDBLK",
                 "0", "BLOCK", "8", "0", "2", "*Paper_Space0", "70", "0",
                 "10", "0", "20", "0", "30", "0", "3", "*Paper_Space0"] + line(3, False) + [
                 "0", "ENDBLK", "0", "ENDSEC",
                 "0", "SECTION", "2", "ENTITIES"] + line(1, False) + line(2, True) + [
                 "0", "ENDSEC", "0", "EOF"]  # fmt: skip
        path = os.path.join(self.tmp, "layouts.dxf")
        with open(path, "w") as f:
            f.write("\n".join(lines) + "\n")
        param = App.ParamGet("User parameter:BaseApp/Preferences/Mod/Draft")
        old = param.GetBool("dxflayout", False)
        param.SetBool("dxflayout", True)
        try:
            doc = App.newDocument("DxfLayouts")
            Import.readDXF(path, doc.Name)
            xs = sorted(
                round(o.Shape.BoundBox.XMin)
                for o in doc.Objects
                if hasattr(o, "Shape") and not o.Shape.isNull()
            )
            self.assertEqual(xs, [1, 2, 3])
        finally:
            param.SetBool("dxflayout", old)

    def testArcAndCircleFollowAnyExtrusionDirection(self):
        """Arcs and circles are mapped through the full OCS, not only (0,0,-1) (OUR-MSO-02)"""
        arc = [
            "0", "ARC", "8", "0",
            "10", "10.0", "20", "0.0", "30", "0.0",
            "40", "5.0", "50", "0.0", "51", "90.0",
            "210", "1.0", "220", "0.0", "230", "0.0",
        ]  # fmt: skip
        circle = [
            "0", "CIRCLE", "8", "0",
            "10", "2.0", "20", "3.0", "30", "4.0", "40", "1.0",
            "210", "0.0", "220", "1.0", "230", "0.0",
        ]  # fmt: skip
        shapes = self._read(arc + circle)
        self.assertEqual(len(shapes), 2)
        edges = sorted((o.Shape for o in shapes), key=lambda s: s.Edges[0].isClosed())
        # OCS X = (0,1,0), Y = (0,0,1) for the normal (1,0,0) by the arbitrary axis algorithm
        a = edges[0].BoundBox
        self.assertAlmostEqual(edges[0].Length, 5.0 * math.pi / 2.0, 3)
        self.assertAlmostEqual(a.XMin, 0.0, 3)
        self.assertAlmostEqual(a.XMax, 0.0, 3)
        self.assertAlmostEqual(a.YMin, 10.0, 3)
        self.assertAlmostEqual(a.YMax, 15.0, 3)
        self.assertAlmostEqual(a.ZMin, 0.0, 3)
        self.assertAlmostEqual(a.ZMax, 5.0, 3)
        # OCS X = (-1,0,0), Y = (0,0,1) for the normal (0,1,0): centre (2,3,4) is at (-2,4,3)
        c = edges[1].BoundBox
        self.assertAlmostEqual(edges[1].Length, 2.0 * math.pi, 3)
        self.assertAlmostEqual(c.Center.x, -2.0, 3)
        self.assertAlmostEqual(c.Center.y, 4.0, 3)
        self.assertAlmostEqual(c.Center.z, 3.0, 3)
        self.assertAlmostEqual(c.YLength, 0.0, 3)

    def _ellipse(self, start, end):
        return [
            "0", "ELLIPSE", "8", "0",
            "10", "0.0", "20", "0.0", "30", "0.0",
            "11", "10.0", "21", "0.0", "31", "0.0",
            "40", "0.5", "41", str(start), "42", str(end),
        ]  # fmt: skip

    def testEllipseArcKeepsItsStartAndEndAngle(self):
        shapes = self._read(self._ellipse(0.0, math.pi / 2.0))
        self.assertEqual(len(shapes), 1)
        box = shapes[0].Shape.BoundBox
        self.assertAlmostEqual(box.XMin, 0.0, 3)
        self.assertAlmostEqual(box.XMax, 10.0, 3)
        self.assertAlmostEqual(box.YMin, 0.0, 3)
        self.assertAlmostEqual(box.YMax, 5.0, 3)

    def testEllipseArcWrappingPastZeroSweepsCounterClockwise(self):
        shapes = self._read(self._ellipse(3.0 * math.pi / 2.0, math.pi / 2.0))
        box = shapes[0].Shape.BoundBox
        self.assertAlmostEqual(box.XMin, 0.0, 3)
        self.assertAlmostEqual(box.YMin, -5.0, 3)
        self.assertAlmostEqual(box.YMax, 5.0, 3)

    def testFullEllipseIsStillClosed(self):
        shapes = self._read(self._ellipse(0.0, 2.0 * math.pi))
        self.assertTrue(shapes[0].Shape.isClosed())
        self.assertAlmostEqual(shapes[0].Shape.BoundBox.XMin, -10.0, 3)

    def _spline(self, flag):
        # a closed quadratic B-spline over a square, full knot vector as DXF writers store it
        points = [(0, 0), (10, 0), (10, 10), (0, 10), (0, 0)]
        knots = [0, 0, 0, 1, 2, 3, 3, 3]
        lines = ["0", "SPLINE", "8", "0", "70", str(flag), "71", "2"]
        lines += ["72", str(len(knots)), "73", str(len(points)), "74", "0"]
        for knot in knots:
            lines += ["40", str(float(knot))]
        for x, y in points:
            lines += ["10", str(float(x)), "20", str(float(y)), "30", "0.0"]
        return lines

    def testPeriodicFlagWithFullKnotVectorIsImported(self):
        # GH-21205 rebuild: flag 2 alone made the constructor throw and the spline was dropped
        lengths = []
        for flag in (0, 2, 11):
            shapes = self._read(self._spline(flag))
            self.assertEqual(len(shapes), 1, f"flag {flag}")
            lengths.append(shapes[0].Shape.Length)
        self.assertAlmostEqual(lengths[1], lengths[0], 6)
        self.assertAlmostEqual(lengths[2], lengths[0], 6)

    def testUnknownCodePageFallsBackInsteadOfAbortingTheImport(self):
        header = [
            "0", "SECTION", "2", "HEADER",
            "9", "$ACADVER", "1", "AC1015",
            "9", "$DWGCODEPAGE", "3", "no_such_codepage",
            "0", "ENDSEC",
        ]  # fmt: skip
        path = os.path.join(self.tmp, "codepage.dxf")
        entities = self._arc(1.0)
        lines = header + ["0", "SECTION", "2", "ENTITIES"] + entities + ["0", "ENDSEC", "0", "EOF"]
        with open(path, "w") as f:
            f.write("\n".join(lines) + "\n")
        doc = App.newDocument("DxfCodePage")
        Import.readDXF(path, doc.Name)
        shapes = [o for o in doc.Objects if hasattr(o, "Shape") and not o.Shape.isNull()]
        self.assertEqual(len(shapes), 1)

    def testNestedInsertScalesBeforeItIsMoved(self):
        blocks = [
            "0", "SECTION", "2", "BLOCKS",
            "0", "BLOCK", "8", "0", "2", "B", "70", "0", "10", "0", "20", "0", "30", "0",
            "0", "LINE", "8", "0", "10", "1", "20", "0", "30", "0", "11", "2", "21", "0", "31", "0",
            "0", "ENDBLK", "8", "0",
            "0", "BLOCK", "8", "0", "2", "A", "70", "0", "10", "0", "20", "0", "30", "0",
            "0", "INSERT", "8", "0", "2", "B", "10", "10", "20", "0", "30", "0",
            "41", "2", "42", "2", "43", "2",
            "0", "ENDBLK", "8", "0",
            "0", "ENDSEC",
        ]  # fmt: skip
        insert = ["0", "INSERT", "8", "0", "2", "A", "10", "0", "20", "0", "30", "0"]
        path = os.path.join(self.tmp, "nested.dxf")
        lines = blocks + ["0", "SECTION", "2", "ENTITIES"] + insert + ["0", "ENDSEC", "0", "EOF"]
        with open(path, "w") as f:
            f.write("\n".join(lines) + "\n")
        param = App.ParamGet("User parameter:BaseApp/Preferences/Mod/Draft")
        old = param.GetInt("DxfImportMode", 0)
        try:
            for mode in (2, 3):
                param.SetInt("DxfImportMode", mode)
                doc = App.newDocument("DxfNested")
                Import.readDXF(path, doc.Name)
                block = doc.getObject("BLOCK_A")
                self.assertAlmostEqual(block.Shape.BoundBox.XMin, 12.0, 3)
                self.assertAlmostEqual(block.Shape.BoundBox.XMax, 14.0, 3)
                App.closeDocument("DxfNested")
        finally:
            param.SetInt("DxfImportMode", old)

    def testSelfReferencingBlockDoesNotRecurseForever(self):
        block = [
            "0", "SECTION", "2", "BLOCKS",
            "0", "BLOCK", "8", "0", "2", "LOOP", "70", "0", "10", "0", "20", "0", "30", "0",
            "0", "LINE", "8", "0", "10", "0", "20", "0", "30", "0", "11", "1", "21", "0", "31", "0",
            "0", "INSERT", "8", "0", "2", "LOOP", "10", "2", "20", "0", "30", "0",
            "0", "ENDBLK", "8", "0",
            "0", "ENDSEC",
        ]  # fmt: skip
        insert = ["0", "INSERT", "8", "0", "2", "LOOP", "10", "0", "20", "0", "30", "0"]
        path = os.path.join(self.tmp, "loop.dxf")
        lines = block + ["0", "SECTION", "2", "ENTITIES"] + insert + ["0", "ENDSEC", "0", "EOF"]
        with open(path, "w") as f:
            f.write("\n".join(lines) + "\n")
        for mode in (0, 1, 2, 3):
            param = App.ParamGet("User parameter:BaseApp/Preferences/Mod/Draft")
            old = param.GetInt("DxfImportMode", 0)
            param.SetInt("DxfImportMode", mode)
            try:
                doc = App.newDocument("DxfLoop")
                Import.readDXF(path, doc.Name)
                self.assertTrue(len(doc.Objects) > 0)
            finally:
                param.SetInt("DxfImportMode", old)
                App.closeDocument("DxfLoop")

    def testPolylineWithReversedExtrusionIsMirrored(self):
        polyline = [
            "0", "LWPOLYLINE", "8", "0", "90", "3", "70", "0",
            "10", "1.0", "20", "0.0", "10", "3.0", "20", "0.0", "10", "3.0", "20", "2.0",
            "210", "0.0", "220", "0.0", "230", "-1.0",
        ]  # fmt: skip
        shapes = self._read(polyline)
        self.assertEqual(len(shapes), 1)
        box = shapes[0].Shape.BoundBox
        self.assertAlmostEqual(box.XMin, -3.0, 3)
        self.assertAlmostEqual(box.XMax, -1.0, 3)
        self.assertAlmostEqual(box.YMax, 2.0, 3)


class LegacyStepExportRevolvedFaceTest(unittest.TestCase):
    """GH-26161: the legacy exporter must also keep revolved faces that reach their axis."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        for name in list(App.listDocuments()):
            App.closeDocument(name)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def testRoundCornerPipeSurvivesLegacyExport(self):
        import Part

        v = App.Vector
        spine = Part.Wire(Part.makePolygon([v(-20, 0, 15), v(0, 0, 15), v(0, 0, 35)]))
        profile = Part.Wire(Part.makeCircle(4, v(-20, 0, 15), v(1, 0, 0)))
        pipe = Part.BRepOffsetAPI.MakePipeShell(spine)
        pipe.setTransitionMode(2)
        pipe.add(profile)
        pipe.build()
        pipe.makeSolid()
        shape = pipe.shape()
        doc = App.newDocument("LegacyPipe")
        obj = doc.addObject("Part::Feature", "Pipe")
        obj.Shape = shape
        doc.recompute()

        path = os.path.join(self.tmp, "pipe.step")
        Import.export([obj], path, legacy=True)
        back = Part.read(path)
        self.assertAlmostEqual(back.Volume, shape.Volume, delta=shape.Volume * 1e-3)
        self.assertEqual(
            sorted(round(f.Area, 1) for f in back.Faces),
            sorted(round(f.Area, 1) for f in shape.Faces),
        )
