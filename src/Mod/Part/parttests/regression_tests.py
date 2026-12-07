# SPDX-License-Identifier: LGPL-2.1-or-later

import FreeCAD
from FreeCAD import Vector, Base, newDocument, closeDocument
import Part

import math
import os

if "BUILD_SKETCHER" in FreeCAD.__cmake__:
    import Sketcher

import unittest


class RegressionTests(unittest.TestCase):

    # pylint: disable=attribute-defined-outside-init

    def setUp(self):
        """Create a document for each test in the test suite"""
        self.Doc = newDocument("PartRegressionTest." + self._testMethodName)
        self.KeepTestDoc = False

    def test_issue_4456(self):
        """
        0004456: Regression : Part.Plane.Intersect does not accept plane as argument
        """
        p1 = Part.Plane()
        p2 = Part.Plane(Vector(0, 0, 0), Vector(1, 0, 0))

        result = p1.intersect(p2)
        line = result.pop()
        self.assertEqual(line.Location, Vector(0, 0, 0))
        self.assertEqual(line.Direction, Vector(0, 1, 0))
        # We should now have empty list...
        with self.assertRaises(IndexError):
            result.pop()

    def test_issue_15735(self):
        """
        15735: Point in sketch as loft profile won't work in dev, but works in stable
        The following test is a simplified version of the issue, but the outcome is the same
        """

        if "BUILD_SKETCHER" in FreeCAD.__cmake__:
            # Arrange
            ArcSketch = self.Doc.addObject("Sketcher::SketchObject", "ArcSketch")
            ArcSketch.Placement = Base.Placement(
                Base.Vector(0.000000, 0.000000, 0.000000),
                Base.Rotation(0.500000, 0.500000, 0.500000, 0.500000),
            )
            ArcSketch.MapMode = "Deactivated"

            geoList = []
            geoList.append(
                Part.ArcOfCircle(
                    Part.Circle(
                        Base.Vector(0.000000, 0.000000, 0.000000),
                        Base.Vector(0.000000, 0.000000, 1.000000),
                        10.000000,
                    ),
                    3.141593,
                    6.283185,
                )
            )
            ArcSketch.addGeometry(geoList, False)
            del geoList

            constraintList = []
            ArcSketch.addConstraint(Sketcher.Constraint("Radius", 0, 10.000000))
            constraintList.append(Sketcher.Constraint("Coincident", 0, 3, -1, 1))
            constraintList.append(Sketcher.Constraint("PointOnObject", 0, 2, -1))
            constraintList.append(Sketcher.Constraint("PointOnObject", 0, 1, -1))
            ArcSketch.addConstraint(constraintList)
            del constraintList

            self.Doc.recompute()

            PointSketch = self.Doc.addObject("Sketcher::SketchObject", "PointSketch")
            PointSketch.Placement = Base.Placement(
                Base.Vector(-10.000000, 0.000000, 0.000000),
                Base.Rotation(0.500000, 0.500000, 0.500000, 0.500000),
            )
            PointSketch.MapMode = "Deactivated"

            PointSketch.addGeometry(Part.Point(Base.Vector(0.000000, 0.000000, 0)))

            PointSketch.addConstraint(Sketcher.Constraint("Coincident", 0, 1, -1, 1))

            self.Doc.recompute()

            Loft = self.Doc.addObject("Part::Loft", "Loft")
            Loft.Sections = [
                ArcSketch,
                PointSketch,
            ]
            Loft.Solid = False
            Loft.Ruled = False
            Loft.Closed = False

            # Act
            self.Doc.recompute()

            # Assert
            self.assertTrue(Loft.isValid())
            self.KeepTestDoc = not Loft.isValid()

    def test_OptimalBox(self):
        box = Part.makeBox(1, 1, 1)
        self.assertTrue(box.optimalBoundingBox(True, False).isValid())

    def test_CircularReference(self):

        cube = self.Doc.addObject("Part::Box", "Cube")
        cube.setExpression("Length", "Width + 10mm")
        with self.assertRaises(RuntimeError) as context:
            cube.setExpression("Width", "Length + 10mm")
        assert "Width reference creates a cyclic dependency." in str(context.exception)

        cube.setExpression(".Placement.Base.x", ".Placement.Base.y + 10mm")
        with self.assertRaises(RuntimeError) as context:
            cube.setExpression(".Placement.Base.y", ".Placement.Base.x + 10mm")
        assert ".Placement.Base.y reference creates a cyclic dependency." in str(context.exception)

        cube.recompute()
        v1 = cube.Placement.Base
        cube.recompute()
        assert cube.Placement.Base.isEqual(v1, 1e-6)

    def test_TangentMode3_Issue24254(self):
        """In FreeCAD 1.1 we changed the behavior of the mmTangentPlane, but added code to handle old files
        that relied upon the original tangent plane behavior. This test ensures that old files open with the expected
        tangent plane setup."""

        location = os.path.dirname(os.path.realpath(__file__))
        doc = FreeCAD.openDocument(os.path.join(location, "TestTangentMode3-0.21.FCStd"), True)
        self.addCleanup(FreeCAD.closeDocument, doc.Name)

        def check_plane(name, expected_pos, expected_normal, expected_xaxis):
            obj = doc.getObject(name)
            if not obj:
                self.fail(f"{name}: object not found")

            pos = obj.Placement.Base
            rot = obj.Placement.Rotation
            normal = rot.multVec(FreeCAD.Vector(0, 0, 1))
            xaxis = rot.multVec(FreeCAD.Vector(1, 0, 0))

            # position
            self.assertAlmostEqual((pos - expected_pos).Length, 0)

            # normal
            self.assertAlmostEqual(normal.getAngle(expected_normal), 0)

            # tangent x-axis
            self.assertAlmostEqual(xaxis.getAngle(expected_xaxis), 0)

        r = 10.0
        rad30 = math.radians(30)
        cos30 = math.cos(rad30)
        sin30 = math.sin(rad30)

        expected_planes = [
            (
                "Sketch001",
                FreeCAD.Vector(-1 * r, 0, 0),  # position
                FreeCAD.Vector(1, 0, 0),  # normal
                FreeCAD.Vector(0, -1, 0),
            ),  # tangent x-axis
            (
                "Sketch002",
                FreeCAD.Vector(sin30 * r, cos30 * cos30 * (-r), cos30 * sin30 * r),
                FreeCAD.Vector(sin30, cos30 * cos30 * (-1), cos30 * sin30),
                FreeCAD.Vector(0, sin30, cos30),
            ),
            (
                "Sketch003",
                FreeCAD.Vector(cos30 * cos30 * r, sin30 * r, cos30 * sin30 * r),
                FreeCAD.Vector(cos30 * cos30, sin30, cos30 * sin30),
                FreeCAD.Vector(sin30, 0, -cos30),
            ),
        ]

        for name, pos, normal, xaxis in expected_planes:
            check_plane(name, pos, normal, xaxis)

    def test_issue_29733_transformShape_bakes_in_transformation(self):
        """
        29733: transformShape(matrix, True) must bake the transformation into the
        underlying geometry, leaving the shape's Placement untouched. Part Explode
        Compound and many third-party addons depend on this behavior.
        """
        sphere = Part.makeSphere(5.0)
        move = FreeCAD.Placement(FreeCAD.Vector(10, 0, 0), FreeCAD.Rotation()).toMatrix()

        returned = sphere.transformShape(move, True)

        self.assertIs(returned, sphere)
        self.assertAlmostEqual(sphere.Placement.Base.x, 0.0)
        self.assertAlmostEqual(sphere.Placement.Base.y, 0.0)
        self.assertAlmostEqual(sphere.Placement.Base.z, 0.0)
        self.assertAlmostEqual(sphere.CenterOfGravity.x, 10.0, places=5)
        self.assertAlmostEqual(sphere.CenterOfGravity.y, 0.0, places=5)
        self.assertAlmostEqual(sphere.CenterOfGravity.z, 0.0, places=5)

    def test_transformed_returns_independent_baked_in_copy(self):
        """
        transformed() must return a new shape with the transformation baked into
        the geometry, leaving the original shape unchanged.
        """
        sphere = Part.makeSphere(5.0)
        move = FreeCAD.Placement(FreeCAD.Vector(10, 0, 0), FreeCAD.Rotation()).toMatrix()

        moved = sphere.transformed(move, copy=True)

        self.assertIsNot(moved, sphere)
        self.assertAlmostEqual(sphere.CenterOfGravity.x, 0.0, places=5)
        self.assertAlmostEqual(moved.Placement.Base.x, 0.0)
        self.assertAlmostEqual(moved.CenterOfGravity.x, 10.0, places=5)

    def test_issue_15716_AttacherEngine_sync(self):
        """
        15716: AttacherType and AttacherEngine property conflict

        When creating a Part2DObject (like a Sketch), the AttacherEngine property
        should be synchronized with AttacherType. Previously, AttacherType was
        correctly set to "Attacher::AttachEnginePlane" but AttacherEngine stayed
        at the default "Engine 3D" instead of "Engine Plane".
        """
        if "BUILD_SKETCHER" in FreeCAD.__cmake__:
            # Create a new sketch (which inherits from Part2DObject)
            sketch = self.Doc.addObject("Sketcher::SketchObject", "TestSketch")
            self.Doc.recompute()

            # The visible AttacherEngine property should match the actual engine type
            # AttacherType is the internal type name, AttacherEngine is the user-visible enum
            attacher_type = sketch.AttacherType
            attacher_engine = sketch.AttacherEngine

            # For a sketch, AttacherType should be AttachEnginePlane
            self.assertEqual(attacher_type, "Attacher::AttachEnginePlane")

            # AttacherEngine should show "Engine Plane" (not "Engine 3D")
            self.assertEqual(attacher_engine, "Engine Plane")

    def test_getSortedClusters(self):
        "Part.getSortedClusters() may crash with short edges"
        poly = self.Doc.addObject("Part::RegularPolygon", "RegularPolygon")
        poly.Circumradius = 1
        for i in range(3, 1004, 50):
            poly.Polygon = i
            poly.recompute()
            clusters = Part.getSortedClusters(poly.Shape.Edges)

            # should be only one cluster
            self.assertEqual(len(clusters), 1)

            # cluster should contain all edges
            self.assertEqual(len(clusters[0]), i)

    def _hashed_fuse(self, doc):
        """A fuse over nested compounds of cuts: its element names use string ids."""
        tool = doc.addObject("Part::Cylinder", "Tool")
        tool.Radius = 1
        tool.Height = 30
        tool.Placement.Base = Vector(5, 5, -5)
        cuts = []
        for i in range(3):
            wall = doc.addObject("Part::Box", "Wall%d" % i)
            wall.Placement.Base = Vector(i * 20, 0, 0)
            cut = doc.addObject("Part::Cut", "Cut%d" % i)
            cut.Base = wall
            cut.Tool = tool
            cuts.append(cut)
        comp = doc.addObject("Part::Compound", "Comp")
        comp.Links = cuts
        comp2 = doc.addObject("Part::Compound", "Comp2")
        comp2.Links = [comp, doc.getObject("Wall0")]
        comp3 = doc.addObject("Part::Compound", "Comp3")
        comp3.Links = [comp2]
        fuse = doc.addObject("Part::MultiFuse", "Fuse")
        fuse.Shapes = [comp3, tool]
        doc.recompute()
        return fuse

    def test_dumped_shape_keeps_string_ids_in_other_document(self):
        """ELEMENTMAP-SID: a dumped Shape property carries its own string id table"""
        fuse = self._hashed_fuse(self.Doc)
        names = fuse.Shape.ElementReverseMap
        hashed = sorted(k for k, v in names.items() if v.startswith("#"))
        self.assertTrue(hashed, "the test shape must have hashed element names")
        history = {k: fuse.Shape.getElementHistory(names[k]) for k in hashed}
        blob = fuse.dumpPropertyContent("Shape")

        other = newDocument("ElementMapSidOther")
        path = os.path.join(FreeCAD.getTempPath(), "ElementMapSidOther.FCStd")
        try:
            # the other document has string ids of its own
            self._hashed_fuse(other)
            copy = other.addObject("Part::Feature", "Copy")
            copy.restorePropertyContent("Shape", blob)
            self.assertEqual(copy.Shape.ElementReverseMap, names)
            for k in hashed:
                self.assertEqual(copy.Shape.getElementHistory(names[k]), history[k], k)

            # a second dump (after a document save) and a save + reopen keep them too
            other.saveAs(path)
            again = other.addObject("Part::Feature", "Again")
            again.restorePropertyContent("Shape", copy.dumpPropertyContent("Shape"))
            for k in hashed:
                self.assertEqual(again.Shape.getElementHistory(names[k]), history[k], k)
            other.save()
            closeDocument(other.Name)
            other = FreeCAD.openDocument(path)
            for name in ("Copy", "Again"):
                shape = other.getObject(name).Shape
                self.assertEqual(shape.ElementReverseMap, names)
                for k in hashed:
                    self.assertEqual(shape.getElementHistory(names[k]), history[k], k)
        finally:
            closeDocument(other.Name)
            if os.path.exists(path):
                os.remove(path)

    def test_long_thread_helix_is_built_quickly(self):
        """GH-18367: a 382 mm M10x1.5 thread helix took 25 s (0.5 s for 248 mm)"""
        import time

        doc = self.Doc
        body = doc.addObject("PartDesign::Body", "Body")
        sketch = doc.addObject("Sketcher::SketchObject", "Sketch")
        body.addObject(sketch)
        sketch.AttachmentSupport = [(body.Origin.OriginFeatures[4], "")]
        sketch.MapMode = "FlatFace"
        pts = [Vector(5, 0.1, 0), Vector(4.08, 0.75, 0), Vector(5, 1.4, 0)]
        for i in range(3):
            sketch.addGeometry(Part.LineSegment(pts[i], pts[(i + 1) % 3]))
        doc.recompute()
        helix = doc.addObject("PartDesign::AdditiveHelix", "Helix")
        body.addObject(helix)
        helix.Profile = sketch
        helix.ReferenceAxis = (sketch, ["V_Axis"])
        helix.Mode = 0
        helix.Pitch = 1.5
        helix.Height = 30
        doc.recompute()
        per_mm = helix.Shape.Volume / 30

        helix.Height = 382
        start = time.time()
        doc.recompute()
        elapsed = time.time() - start
        self.assertTrue(helix.isValid(), helix.getStatusString())
        self.assertTrue(helix.Shape.isValid())
        self.assertAlmostEqual(helix.Shape.Volume / 382, per_mm, delta=per_mm * 1e-3)
        self.assertLess(elapsed, 10.0, "long helix took %.1f s" % elapsed)

    def _open_mesh_edges(self, shape, deflection=0.1):
        points, facets = shape.copy().tessellate(deflection)
        uses = {}
        for facet in facets:
            for i in range(3):
                edge = tuple(sorted((facet[i], facet[(i + 1) % 3])))
                uses[edge] = uses.get(edge, 0) + 1
        return [edge for edge, count in uses.items() if count != 2]

    def test_tessellation_of_solid_with_touching_wires_is_closed(self):
        """GH-29811: a disc padded on a ring, tangent to both ring circles, meshed with a gap"""
        outer = Part.Face(Part.Wire(Part.makeCircle(20)))
        inner = Part.Face(Part.Wire(Part.makeCircle(10)))
        ring = outer.cut(inner).extrude(Vector(0, 0, 5))
        fused = ring.fuse(Part.makeCylinder(5, 5, Vector(15, 0, 5)))
        self.assertTrue(fused.isValid())
        self.assertEqual(self._open_mesh_edges(fused), [])
        self.assertEqual(self._open_mesh_edges(fused.removeSplitter()), [])

    def test_tessellation_keeps_a_triangular_hole_of_an_open_face(self):
        """a three-sided hole in a face that is not part of a solid is not a mesh gap"""
        hole = Part.makePolygon(
            [Vector(2, 2, 0), Vector(6, 2, 0), Vector(4, 6, 0), Vector(2, 2, 0)]
        )
        plate = Part.makePlane(10, 10).cut(Part.Face(hole)).Faces[0]
        self.assertAlmostEqual(plate.Area, 92.0)
        self.assertEqual(len(self._open_mesh_edges(plate)), 7)

    def test_offset2d_names_corner_vertices_after_source_vertices(self):
        """GH-27709: Intersection-join offset corners were named after the offset edges"""
        plane = self.Doc.addObject("Part::Plane", "Plane")
        plane.Length = 10
        plane.Width = 6
        offset = self.Doc.addObject("Part::Offset2D", "Offset")
        offset.Source = plane
        offset.Value = 1
        offset.Join = "Intersection"
        offset.Fill = False
        self.Doc.recompute()
        self.assertEqual(len(offset.Shape.Vertexes), 4)
        names = offset.Shape.ElementReverseMap
        for i, vertex in enumerate(offset.Shape.Vertexes):
            name = names["Vertex%d" % (i + 1)]
            if isinstance(name, list):
                name = name[0]
            source = name.split(";")[0]
            self.assertTrue(source.startswith("Vertex"), name)
            corner = plane.Shape.getElement(source).Point
            # the offset corner lies diagonally 1 mm outside its source corner
            self.assertAlmostEqual(vertex.Point.distanceToPoint(corner), 2**0.5, places=6)

        # the names stay when the offset value changes
        offset.Value = 2.5
        self.Doc.recompute()
        self.assertEqual(offset.Shape.ElementReverseMap, names)

    def test_offset2d_of_a_compound_keeps_source_element_names(self):
        """GH-28963: the 2D offset of a compound (a binder of a face) named its result by index"""
        box = self.Doc.addObject("Part::Box", "Box")
        self.Doc.recompute()
        face = Part.getShape(box, "Face6", needSubElement=True)
        single = face.makeOffset2D(1, join=2).ElementReverseMap
        for intersection in (False, True):
            offset = Part.Compound([face]).makeOffset2D(1, join=2, intersection=intersection)
            names = offset.ElementReverseMap
            for element in ("Vertex1", "Edge1", "Face1"):
                name = names[element]
                if isinstance(name, list):
                    name = name[0]
                expected = single[element]
                if isinstance(expected, list):
                    expected = expected[0]
                # named after the same source element of the box as the offset of the face alone
                source = expected.split(";")[0]
                if element == "Face1" and not intersection:
                    # a face offset on its own keeps the name of its source face
                    source = "Face6"
                self.assertEqual(name.split(";")[0], source, name)
                self.assertIn(";OFF", name)
            if not intersection:
                # the face name does not depend on how many edges the offset outline has
                arcs = Part.Compound([face]).makeOffset2D(1, join=0).ElementReverseMap
                self.assertEqual(arcs["Face1"], names["Face1"])

    def test_attachment_to_plane_of_coordinate_system_inside_a_container(self):
        """GH-31341: FlatFace on a plane of an LCS addressed through its container ignored the LCS"""
        doc = self.Doc
        part = doc.addObject("App::Part", "Part")
        lcs = doc.addObject("App::LocalCoordinateSystem", "LCS")
        part.addObject(lcs)
        lcs.Placement = FreeCAD.Placement(Vector(10, 20, 30), FreeCAD.Rotation(Vector(1, 1, 0), 40))
        doc.recompute()
        for role, axis in (
            ("XY_Plane", Vector(0, 0, 1)),
            ("XZ_Plane", Vector(0, 1, 0)),
            ("YZ_Plane", Vector(1, 0, 0)),
        ):
            plane = [o for o in lcs.OriginFeatures if o.Role == role][0]
            for mode in ("FlatFace", "ObjectXY"):
                attached = doc.addObject("Part::Plane", "Attached")
                attached.addExtension("Part::AttachExtensionPython")
                attached.AttachmentSupport = [(part, "%s.%s." % (lcs.Name, plane.Name))]
                attached.MapMode = mode
                doc.recompute()
                label = "%s %s" % (role, mode)
                self.assertTrue(attached.isValid(), label)
                base = attached.Placement.Base
                self.assertLess(base.distanceToPoint(Vector(10, 20, 30)), 1e-6, label)
                normal = attached.Placement.Rotation.multVec(Vector(0, 0, 1))
                expected = lcs.Placement.Rotation.multVec(axis)
                self.assertAlmostEqual(abs(normal.dot(expected)), 1.0, places=9, msg=label)

    def test_refine_does_not_merge_faces_across_an_edge_of_four_faces(self):
        """GH-29373: refine merged two coplanar faces whose common edge also carries two others"""
        face = Part.Face(
            Part.makePolygon([Vector(0, 0, 0), Vector(0, 1, 0), Vector(0, 0, 10), Vector(0, 0, 0)])
        )
        wedge1 = face.extrude(Vector(40, 0, 0))
        wedge2 = wedge1.translated(Vector(0, 0, 10))
        wall = Part.makeBox(39, 5, 20, Vector(1, -5, 0))
        fused = wall.fuse(wedge1).fuse(wedge2)
        fused.check(True)
        refined = fused.removeSplitter()
        self.assertTrue(refined.isValid())
        self.assertAlmostEqual(refined.Volume, fused.Volume, places=6)
        # raises if the BOP check finds a self-intersection
        refined.check(True)
        # the other coplanar faces are still merged
        self.assertLess(len(refined.Faces), len(fused.Faces))

    def test_sub_element_lookup_of_a_large_compound_is_fast(self):
        """GH-32969: each lookup resized a never-filled cache as large as the shape"""
        import time

        boxes = [Part.makeBox(1, 1, 1, Vector(2 * i, 0, 0)) for i in range(4000)]
        compound = Part.makeCompound(boxes)
        start = time.time()
        for i in range(1, 24001, 3):
            self.assertFalse(compound.getElement("Face%d" % i).isNull())
        elapsed = time.time() - start
        # 4.5 s before, 0.16 s after on the same machine
        self.assertLess(elapsed, 2.0, "8000 face lookups took %.2f s" % elapsed)

    def test_helix_with_many_turns_stays_on_its_cylinder(self):
        """GH-34734: Part.makeHelix(10, 1220, 2.5) had length 1497.5 and left the cylinder"""
        cases = (
            (10, 1220, 2.5),
            (1.5, 382, 5),
            (2, 2000, 20),
            (0.5, 400, 3),
            (10, 100, 2.5),
            (5, 50, 10),
        )
        for pitch, height, radius in cases:
            helix = Part.makeHelix(pitch, height, radius)
            exact = height / pitch * math.sqrt((2 * math.pi * radius) ** 2 + pitch**2)
            self.assertAlmostEqual(helix.Length / exact, 1.0, places=6, msg=str((pitch, height)))
            edge = helix.Edges[0]
            span = edge.LastParameter - edge.FirstParameter
            for k in range(501):
                point = edge.valueAt(edge.FirstParameter + span * k / 500.0)
                self.assertAlmostEqual(math.hypot(point.x, point.y), radius, delta=1e-4)
        # a short helix is the same curve as before
        self.assertEqual(Part.makeHelix(10, 100, 2.5).Edges[0].Curve.NbPoles, 98)

    def test_refine_merges_cylinder_with_extruded_arc_of_the_same_cylinder(self):
        """GH-13217: a pad along a fillet's axis left the fillet split in two faces"""
        doc = self.Doc
        cube = doc.addObject("Part::Box", "Cube")
        body = doc.addObject("PartDesign::Body", "Body")
        body.BaseFeature = cube
        doc.recompute()
        base = body.Group[0]
        draft = body.newObject("PartDesign::Draft", "Draft")
        draft.Base = (base, ["Face2"])
        draft.NeutralPlane = (base, ["Face5"])
        draft.Angle = 10
        doc.recompute()
        edges = [
            "Edge%d" % (i + 1)
            for i, e in enumerate(draft.Shape.Edges)
            if abs(e.CenterOfMass.y - 10) < 1e-6
            and e.CenterOfMass.x > 8
            and 4 < e.CenterOfMass.z < 6
        ]
        fillet = body.newObject("PartDesign::Fillet", "Fillet")
        fillet.Base = (draft, edges[:1])
        fillet.Radius = 2
        doc.recompute()
        self.assertTrue(fillet.isValid(), fillet.getStatusString())
        top = [
            "Face%d" % (i + 1)
            for i, f in enumerate(fillet.Shape.Faces)
            if abs(f.CenterOfMass.z - 10) < 1e-6
        ][0]
        cylinder = [f for f in fillet.Shape.Faces if f.Surface.TypeId == "Part::GeomCylinder"][0]
        axis = cylinder.Surface.Axis
        pad = body.newObject("PartDesign::Pad", "Pad")
        pad.Profile = (fillet, [top])
        pad.Length = 5
        pad.UseCustomVector = True
        pad.Direction = axis if axis.z > 0 else axis * -1
        pad.AlongSketchNormal = False
        pad.Refine = False
        doc.recompute()
        self.assertTrue(pad.isValid(), pad.getStatusString())
        raw = pad.Shape
        self.assertIn("Part::GeomSurfaceOfExtrusion", [f.Surface.TypeId for f in raw.Faces])

        refined = raw.removeSplitter()
        self.assertTrue(refined.isValid())
        self.assertAlmostEqual(refined.Volume, raw.Volume, places=6)
        types = [f.Surface.TypeId for f in refined.Faces]
        self.assertNotIn("Part::GeomSurfaceOfExtrusion", types)
        self.assertEqual(types.count("Part::GeomCylinder"), 1)
        self.assertEqual(len(refined.Faces), 8)

    def test_refine_of_a_triangulated_solid_is_not_quadratic(self):
        """GH-28996: refining a solid made from a mesh compared every pair of its planar faces"""
        try:
            import Mesh
        except ImportError:
            self.skipTest("needs the Mesh module")
        import time

        def refine_time(sampling):
            mesh = Mesh.createSphere(10, sampling)
            shape = Part.Shape()
            shape.makeShapeFromMesh(mesh.Topology, 0.01)
            solid = Part.Solid(Part.Shell(shape.Faces))
            best = None
            for _ in range(2):
                start = time.perf_counter()
                refined = solid.removeSplitter()
                elapsed = time.perf_counter() - start
                best = elapsed if best is None else min(best, elapsed)
            return best, len(solid.Faces), len(refined.Faces)

        small, small_faces, small_refined = refine_time(40)
        large, large_faces, large_refined = refine_time(80)
        self.assertEqual((small_faces, small_refined), (3120, 2512))
        self.assertEqual((large_faces, large_refined), (12640, 11248))
        # four times the faces: about 4x when linear, 12x and more when every pair is compared
        self.assertLess(large / small, 8.0)

        box = Part.Shape()
        box.makeShapeFromMesh(Mesh.createBox(10, 10, 10, 1).Topology, 0.01)
        self.assertEqual(len(Part.Solid(Part.Shell(box.Faces)).removeSplitter().Faces), 6)

    def test_closest_parameter_of_a_point_on_the_axis_of_a_circle(self):
        """GH-18723: the closest parameter of a circle for its own centre raised an OCC error"""
        circle = Part.Circle(Vector(1, 2, 0), Vector(0, 0, 1), 5)
        for point in (Vector(1, 2, 0), Vector(1, 2, 7), Vector(1 + 1e-9, 2, 0)):
            self.assertEqual(circle.parameter(point), 0.0)
        self.assertAlmostEqual(circle.parameter(Vector(1, 9, 0)), math.pi / 2)

    def test_non_uniform_scale_keeps_analytic_geometry(self):
        """GH-33061: a non-uniformly scaled box or cylinder keeps planes, lines and ellipses"""
        box = Part.makeBox(10, 20, 30)
        scaled = box.transformGeometry(
            FreeCAD.Matrix(2, 0, 0, 1, 0, 3, 0, 2, 0, 0, 0.5, 3, 0, 0, 0, 1)
        )
        self.assertTrue(scaled.isValid())
        self.assertEqual({f.Surface.TypeId for f in scaled.Faces}, {"Part::GeomPlane"})
        self.assertEqual({e.Curve.TypeId for e in scaled.Edges}, {"Part::GeomLine"})
        self.assertAlmostEqual(scaled.Volume, 6000 * 3, places=6)
        self.assertAlmostEqual(scaled.BoundBox.XMax, 21, places=9)
        self.assertAlmostEqual(scaled.BoundBox.ZMin, 3, places=9)

        cylinder = Part.makeCylinder(700, 200)
        wider = cylinder.transformGeometry(FreeCAD.Matrix(1, 0, 0, 0, 0, 8 / 7, 0, 0, 0, 0, 1, 0))
        self.assertTrue(wider.isValid())
        self.assertEqual(
            sorted(f.Surface.TypeId for f in wider.Faces),
            ["Part::GeomPlane", "Part::GeomPlane", "Part::GeomSurfaceOfExtrusion"],
        )
        self.assertEqual(
            sorted(e.Curve.TypeId for e in wider.Edges),
            ["Part::GeomEllipse", "Part::GeomEllipse", "Part::GeomLine"],
        )
        self.assertAlmostEqual(wider.Volume, math.pi * 700 * 800 * 200, delta=1e-3)

        taller = cylinder.transformGeometry(FreeCAD.Matrix(1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 2.5, 0))
        self.assertTrue(taller.isValid())
        self.assertIn("Part::GeomCylinder", [f.Surface.TypeId for f in taller.Faces])
        self.assertAlmostEqual(taller.Volume, math.pi * 700 * 700 * 500, delta=1e-3)

        # shear and mirror: still valid, same volume factor (the determinant)
        sheared = cylinder.transformGeometry(
            FreeCAD.Matrix(1, 0.3, 0.2, 0, 0, -1.5, 0.1, 0, 0, 0, 2, 0)
        )
        self.assertTrue(sheared.isValid())
        self.assertAlmostEqual(abs(sheared.Volume), math.pi * 700 * 700 * 200 * 3, delta=1e-2)
        self.assertEqual(
            sheared.Volume < 0,
            cylinder.transformGeometry(FreeCAD.Matrix(1, 0, 0, 0, 0, -1, 0, 0, 0, 0, 1, 0)).Volume
            < 0,
        )

        # a sphere has no analytic image: the whole shape is still converted to B-splines
        ball = Part.makeSphere(5).transformGeometry(
            FreeCAD.Matrix(1, 0, 0, 0, 0, 2, 0, 0, 0, 0, 1, 0)
        )
        self.assertTrue(ball.isValid())
        self.assertEqual({f.Surface.TypeId for f in ball.Faces}, {"Part::GeomBSplineSurface"})

    def test_booleans_with_non_uniformly_scaled_cylinders(self):
        """GH-33061: fusing a cube with an array of a scaled cylinder lost the cube or a cylinder"""
        doc = self.Doc
        cylinder = doc.addObject("Part::Cylinder", "Cylinder")
        cylinder.Radius = 700
        cylinder.Height = 200
        scale = doc.addObject("Part::Scale", "Scale")
        scale.Base = cylinder
        scale.Uniform = False
        scale.XScale = 1
        scale.YScale = 8 / 7
        scale.ZScale = 1
        doc.recompute()
        self.assertTrue(scale.isValid(), scale.getStatusString())

        ellipse = Part.Face(Part.Wire([Part.Ellipse(Vector(0, 0, 0), 800, 700).toShape()]))
        ellipse.rotate(Vector(0, 0, 0), Vector(0, 0, 1), 90)
        exact = ellipse.extrude(Vector(0, 0, 200))

        def array_of(shape):
            second = shape.copy()
            second.translate(Vector(0, 1234, 0))
            return Part.makeCompound([shape.copy(), second])

        array = doc.addObject("Part::Feature", "Array")
        array.Shape = array_of(scale.Shape)
        array.Placement = FreeCAD.Placement(Vector(0, -617, -100), FreeCAD.Rotation())
        reference = array_of(exact)
        reference.translate(Vector(0, -617, -100))
        cube = doc.addObject("Part::Box", "Cube")
        cube.Length = 1400
        cube.Width = 1234
        fuse = doc.addObject("Part::MultiFuse", "Fusion")
        fuse.Shapes = [cube, array]
        common = doc.addObject("Part::MultiCommon", "Common")
        common.Shapes = [cube, array]
        cut = doc.addObject("Part::Cut", "Cut")
        cut.Base = cube
        cut.Tool = array
        for z, height in ((-100, 200), (-100, 199), (-101, 200), (-101, 202)):
            cube.Height = height
            cube.Placement = FreeCAD.Placement(Vector(-700, -617, z), FreeCAD.Rotation())
            doc.recompute()
            box = Part.makeBox(1400, 1234, height, Vector(-700, -617, z))
            for feature, expected in (
                (fuse, box.fuse(reference)),
                (common, box.common(reference)),
                (cut, box.cut(reference)),
            ):
                label = "%s z=%s height=%s" % (feature.Name, z, height)
                self.assertTrue(feature.isValid(), label)
                self.assertTrue(feature.Shape.isValid(), label)
                self.assertAlmostEqual(feature.Shape.Volume, expected.Volume, delta=1.0, msg=label)
            self.assertEqual(len(fuse.Shape.Solids), 1)

    def test_fillet_with_invalid_result_is_an_error(self):
        """GH-20085: a fillet or chamfer that OCCT returns as an invalid shape is an error"""
        doc = self.Doc
        box = Part.makeBox(20, 20, 20)
        rounded = box.makeFillet(3, box.Edges)
        # square hole as large as the flat part of the top face: its corners meet the round corners
        cut = rounded.cut(Part.makeBox(14, 14, 5, Vector(3, 3, 15)))
        self.assertTrue(cut.isValid())
        indices = [
            i + 1
            for i, e in enumerate(cut.Edges)
            if not e.Degenerated
            and e.Curve.TypeId == "Part::GeomLine"
            and abs(e.Length - 5) < 1e-6
            and abs(e.Vertexes[0].Point.z - e.Vertexes[1].Point.z) > 4
        ]
        self.assertEqual(len(indices), 4)
        edges = [cut.Edges[i - 1] for i in indices]
        for make in (cut.makeFillet, cut.makeChamfer):
            try:
                result = make(1, edges)
            except Part.OCCError:
                continue
            self.assertTrue(result.isValid(), make.__name__)
        base = doc.addObject("Part::Feature", "Base")
        base.Shape = cut
        floorEdge = [
            i + 1
            for i, e in enumerate(cut.Edges)
            if not e.Degenerated
            and abs(e.Length - 14) < 1e-6
            and all(abs(v.Point.z - 15) < 1e-6 for v in e.Vertexes)
        ][0]
        for typeName in ("Part::Fillet", "Part::Chamfer"):
            feature = doc.addObject(typeName, "Dress")
            feature.Base = base
            feature.Edges = [(floorEdge, 1.0, 1.0)]
            doc.recompute()
            self.assertTrue(feature.isValid(), typeName)
            good = feature.Shape.copy()
            self.assertTrue(good.isValid(), typeName)
            feature.Edges = [(i, 1.0, 1.0) for i in indices]
            doc.recompute()
            if feature.isValid():
                self.assertTrue(feature.Shape.isValid(), typeName)
            else:
                self.assertTrue(feature.Shape.isValid(), typeName)
                self.assertAlmostEqual(feature.Shape.Volume, good.Volume, places=6, msg=typeName)
            doc.removeObject(feature.Name)

    def tearDown(self):
        """Clean up our test, optionally preserving the test document"""
        # This flag allows doing something like this:
        #   self.KeepTestDoc = True
        #   import TestApp
        #   TestApp.Test("TestPartApp.RegressionTests.test_issue_15735")
        # to leave the test document(s) around for further examination in an interactive setting.
        if hasattr(self, "KeepTestDoc") and self.KeepTestDoc:
            return
        closeDocument(self.Doc.Name)
