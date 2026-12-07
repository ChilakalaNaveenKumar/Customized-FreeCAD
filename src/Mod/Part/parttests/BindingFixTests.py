# SPDX-License-Identifier: LGPL-2.1-or-later

import unittest

import FreeCAD
import Part

from FreeCAD import Base


class PartBindingFixTests(unittest.TestCase):
    """Regression tests for the Part Python bindings."""

    def test_split_tool_constructible(self):
        tool = Part.ShapeFix.SplitTool()
        self.assertIsNotNone(tool)
        with self.assertRaises(TypeError):
            Part.ShapeFix.SplitTool(1)

    def test_fix_small_face_and_solid_constructible(self):
        box = Part.makeBox(1, 1, 1)
        fsf = Part.ShapeFix.FixSmallFace()
        fsf.init(box)
        fsf.perform()
        fss = Part.ShapeFix.FixSmallSolid()
        fss.setFixMode(0)
        self.assertIsNotNone(fss)

    def test_intersect_keeps_coincident_end_points(self):
        a = Part.LineSegment(Base.Vector(0, 0, 0), Base.Vector(1, 0, 0))
        b = Part.LineSegment(Base.Vector(1, 0, 0), Base.Vector(2, 0, 0))
        points = a.intersectCC(b)
        self.assertGreater(len(points), 0)
        for p in points:
            self.assertAlmostEqual(p.X, 1)
            self.assertAlmostEqual(p.Y, 0)

    def test_ellipse2d_center_form_major_axis_on_x(self):
        ellipse = Part.Geom2d.Ellipse2d(Base.Vector2d(0, 0), 3, 1)
        self.assertAlmostEqual(abs(ellipse.Focus1.x), 8**0.5, places=6)
        self.assertAlmostEqual(ellipse.Focus1.y, 0, places=6)

    def test_double_extension_keeps_double_precision(self):
        ext = Part.GeometryDoubleExtension()
        ext.Value = 0.1
        self.assertEqual(ext.Value, 0.1)

    def test_offset_basis_is_copied_and_validated(self):
        circle = Part.Circle(Base.Vector(0, 0, 0), Base.Vector(0, 0, 1), 5)
        offset = Part.OffsetCurve(circle, 1.0, Base.Vector(0, 0, 1))
        circle.Radius = 10
        self.assertAlmostEqual(offset.BasisCurve.Radius, 5)
        with self.assertRaises(TypeError):
            offset.BasisCurve = 42
        plane = Part.Plane()
        osurf = Part.OffsetSurface(Part.Plane(), 1.0)
        osurf.BasisSurface = plane
        with self.assertRaises(TypeError):
            osurf.BasisSurface = "x"

    def test_bezier_constructors_reject_arguments(self):
        with self.assertRaises(TypeError):
            Part.BezierCurve([Base.Vector(0, 0, 0), Base.Vector(1, 1, 0)])
        with self.assertRaises(TypeError):
            Part.BezierSurface(1)

    def test_shape_negative_tag(self):
        shape = Part.Shape(tag=-5)
        self.assertEqual(shape.Tag, -5)

    def test_sorted_clusters_of_invalid_edges(self):
        edge = Part.makeLine(Base.Vector(0, 0, 0), Base.Vector(1e-9, 0, 0))
        self.assertEqual(len(Part.getSortedClusters([edge])), 0)

    def test_make_filled_face_keyword_arguments(self):
        box = Part.makeBox(10, 10, 1)
        edges = box.Faces[4].Edges
        face = Part.makeFilledFace(edges, degree=3, numIter=2, tol3d=1e-3)
        self.assertTrue(face.isValid())
        self.assertAlmostEqual(face.Area, 100, places=1)
        face = Part.makeFilledFace(edges, orders=[(edges[0], 0)])
        self.assertTrue(face.isValid())
        with self.assertRaises(TypeError):
            Part.makeFilledFace(edges, surface=42)

    def test_geometry_string_extension_xml_escaped(self):
        geo = Part.Circle()
        ext = Part.GeometryStringExtension()
        ext.Name = 'a"b'
        ext.Value = 'x"y<z&'
        geo.setExtension(ext)
        import xml.dom.minidom

        dom = xml.dom.minidom.parseString("<Root>" + geo.Content + "</Root>")
        node = dom.getElementsByTagName("GeoExtension")[0]
        self.assertEqual(node.getAttribute("value"), 'x"y<z&')
        self.assertEqual(node.getAttribute("name"), 'a"b')


class PartPythonFixTests(unittest.TestCase):
    """Regression tests for the Part Python helper modules."""

    def setUp(self):
        self.doc = FreeCAD.newDocument("PartPythonFixTests")

    def tearDown(self):
        FreeCAD.closeDocument(self.doc.Name)

    def test_shape_of_max_vol_zero_volume_pieces(self):
        from JoinFeatures import shapeOfMaxVol

        face = Part.makePlane(1, 1)
        self.assertFalse(shapeOfMaxVol(Part.makeCompound([face])).isNull())

    def test_cutout_legacy_on_compound_base(self):
        from BOPTools import JoinAPI

        base = Part.makeCompound(
            [Part.makeBox(2, 2, 2), Part.makeBox(2, 2, 2, Base.Vector(5, 0, 0))]
        )
        tool = Part.makeBox(1, 1, 1)
        result = JoinAPI.cutout_legacy(base, tool)
        self.assertAlmostEqual(result.Volume, 15, places=6)

    def test_boptools_reload_all(self):
        import BOPTools

        BOPTools.reloadAll()

    def test_compound_filter_invert_with_range(self):
        import CompoundTools.CompoundFilter as CF

        boxes = [Part.makeBox(1, 1, 1, Base.Vector(3 * i, 0, 0)) for i in range(4)]
        base = self.doc.addObject("Part::Feature", "Base")
        base.Shape = Part.makeCompound(boxes)
        flt = CF.makeCompoundFilter("Filter")
        flt.Base = base
        flt.FilterType = "specific items"
        flt.items = "0:2"
        self.doc.recompute()
        self.assertEqual(len(flt.Shape.Solids), 2)
        flt.Invert = True
        self.doc.recompute()
        self.assertEqual(len(flt.Shape.Solids), 2)
        self.assertAlmostEqual(flt.Shape.BoundBox.XMin, 6, places=6)

    def test_tolerance_set_without_objects(self):
        import BOPTools.ToleranceFeatures as TF

        obj = TF.makeToleranceSet("Tol")
        self.doc.recompute()
        self.assertIn("Invalid", obj.State)


class PartSewShapeToleranceTests(unittest.TestCase):
    def test_sew_shape_uses_tolerance(self):
        f1 = Part.makePlane(1, 1)
        f2 = Part.makePlane(1, 1, Base.Vector(1.01, 0, 0))
        shell = Part.Shell([f1, f2])
        tight = shell.copy()
        tight.sewShape(1e-6)
        loose = shell.copy()
        loose.sewShape(0.1)
        self.assertGreater(len(tight.Edges), len(loose.Edges))


class PartBindingFixTests2(unittest.TestCase):
    def test_edge_split_keeps_location(self):
        edge = Part.makeCircle(1)
        edge.Placement = Base.Placement(Base.Vector(5, 0, 0), Base.Rotation())
        wire = edge.split(1.0)
        self.assertAlmostEqual(wire.BoundBox.Center.x, 5, delta=1.0)
        self.assertAlmostEqual(wire.BoundBox.XMin, 4, delta=0.01)

    def test_hlr_set_projector_rejects_partial_arguments(self):
        from Part import HLRBRep

        algo = HLRBRep.Algo()
        with self.assertRaises(ValueError):
            algo.setProjector(Origin=Base.Vector(0, 0, 0))
        algo.setProjector(Origin=Base.Vector(0, 0, 0), ZDir=Base.Vector(0, 0, 1))

    def test_geom2d_constructor_and_basis_validation(self):
        with self.assertRaises(TypeError):
            Part.Geom2d.BezierCurve2d(1)
        circle = Part.Geom2d.Circle2d()
        offset = Part.Geom2d.OffsetCurve2d(circle, 1.0)
        with self.assertRaises(TypeError):
            offset.BasisCurve = 5

    def test_ellipse_hyperbola_center_form(self):
        hyper = Part.Geom2d.Hyperbola2d(Base.Vector2d(0, 0), 3, 1)
        self.assertAlmostEqual(hyper.Focus1.y, 0, places=6)

    def test_poly_hlr_iterators_return_edges(self):
        # PIT-P0462
        box = Part.makeBox(10, 10, 10)
        box.tessellate(0.1)
        from Part import HLRBRep

        algo = HLRBRep.PolyAlgo()
        algo.load(box)
        algo.setProjector(
            Origin=Base.Vector(0, 0, 0), ZDir=Base.Vector(1, 1, 1), XDir=Base.Vector(1, -1, 0)
        )
        algo.update()
        shown = []
        algo.initShow()
        while algo.moreShow():
            shown.append(algo.show())
            algo.nextShow()
        self.assertGreater(len(shown), 0)
        self.assertEqual(len(shown), 12)
        self.assertEqual(shown[0][0].ShapeType, "Edge")
        self.assertIsInstance(shown[0][1], FreeCAD.Vector)
        hidden = []
        algo.initHide()
        while algo.moreHide():
            hidden.append(algo.hide())
            algo.nextHide()
        self.assertGreater(len(hidden), 0)
        self.assertIsInstance(hidden[0][3], list)
        with self.assertRaises(StopIteration):
            algo.hide()


class PartBiArcTests(unittest.TestCase):
    def test_to_biarcs_s_curve_with_unit_knots(self):
        poles = [Base.Vector(x, y, 0) for x, y in ((0, 0), (1, 3), (3, -3), (4, 0))]
        curve = Part.BSplineCurve()
        curve.buildFromPoles(poles)
        pieces = curve.toBiArcs(0.01)
        arcs = [c for c in pieces if not isinstance(c, Part.LineSegment)]
        self.assertGreater(len(arcs), 0)


class PartScaleFailureTests(unittest.TestCase):
    def test_scale_failure_is_reported(self):
        doc = FreeCAD.newDocument("PartScaleFailure")
        try:
            box = doc.addObject("Part::Box", "Box")
            scale = doc.addObject("Part::Scale", "Scale")
            scale.Base = box
            scale.Uniform = True
            scale.UniformScale = 0.0
            doc.recompute()
            self.assertIn("Invalid", scale.State)
        finally:
            FreeCAD.closeDocument(doc.Name)


class PartFaceCutHolesTests(unittest.TestCase):
    def test_cut_holes_same_direction(self):
        def rect(x0, y0, x1, y1):
            pts = [Base.Vector(x0, y0, 0), Base.Vector(x1, y0, 0), Base.Vector(x1, y1, 0)]
            pts += [Base.Vector(x0, y1, 0), Base.Vector(x0, y0, 0)]
            return Part.makePolygon(pts)

        face = Part.Face(rect(0, 0, 30, 20))
        face.cutHoles([rect(5, 5, 25, 15)])
        self.assertTrue(face.isValid())
        self.assertAlmostEqual(face.Area, 400, places=6)


class PartMoreFixTests(unittest.TestCase):
    def setUp(self):
        self.doc = FreeCAD.newDocument("PartMoreFixTests")

    def tearDown(self):
        FreeCAD.closeDocument(self.doc.Name)

    def test_surface_intersect_does_not_leak_references(self):
        import sys

        surf = Part.Plane()
        line = Part.Line(Base.Vector(0, 0, -1), Base.Vector(0, 0, 1))
        before = sys.getrefcount(surf)
        for _ in range(5):
            surf.intersect(line)
        self.assertEqual(sys.getrefcount(surf), before)

    def test_multi_common_without_shapes_fails_gracefully(self):
        common = self.doc.addObject("Part::MultiCommon", "Common")
        self.doc.recompute()
        self.assertIn("Invalid", common.State)

    def test_mirror_of_placed_source_keeps_element_map(self):
        box = self.doc.addObject("Part::Box", "Box")
        box.Placement = Base.Placement(
            Base.Vector(10, 0, 0), Base.Rotation(Base.Vector(0, 0, 1), 30)
        )
        mirror = self.doc.addObject("Part::Mirroring", "Mirror")
        mirror.Source = box
        mirror.Normal = Base.Vector(1, 0, 0)
        self.doc.recompute()
        self.assertGreater(mirror.Shape.ElementMapSize, 0)

    def test_show_compound_from_points_without_points(self):
        from BasicShapes import Utils

        class Dummy:
            Label = "dummy"

            def getPropertyOfGeometry(self):
                return None

        self.assertIsNone(Utils.showCompoundFromPoints(Dummy()))

    def test_attachment_editor_imports_without_gui(self):
        import AttachmentEditor.TaskAttachmentEditor as TaskAttachmentEditor

        self.assertTrue(hasattr(TaskAttachmentEditor, "AttachmentEditorTaskPanel"))


class PartShellAddTests(unittest.TestCase):
    def test_shell_add_keeps_sewn_result(self):
        shell = Part.Shell([Part.makePlane(1, 1)])
        shell.add(Part.makePlane(1, 1, Base.Vector(1, 0, 0)))
        self.assertTrue(shell.isValid())
        self.assertEqual(len(shell.Edges), 7)


class PartFilletAPITests(unittest.TestCase):
    def test_fillet_api(self):
        v = Base.Vector
        edge1 = Part.makeLine(v(0, 0, 0), v(0, 10, 0))
        edge2 = Part.makeLine(v(0, 10, 0), v(10, 10, 0))
        wire = Part.Wire([edge1, edge2])
        pln = Part.Plane()

        with self.assertRaises(TypeError):
            Part.ChFi2d.FilletAPI(pln)

        api = Part.ChFi2d.FilletAPI(edge1, edge2, pln)
        self.assertTrue(api.perform(1.0))
        result = api.result(v(0, 10, 0))
        curve = result[0].Curve
        self.assertEqual(type(curve), Part.Circle)
        self.assertEqual(curve.Radius, 1.0)

        api = Part.ChFi2d.FilletAPI(wire, pln)
        self.assertTrue(api.perform(1.0))


class PartRefineFeatureTests(unittest.TestCase):
    def test_refine_feature_keeps_element_names(self):
        doc = FreeCAD.newDocument("PartRefineFeature")
        try:
            box1 = doc.addObject("Part::Box", "Box1")
            box2 = doc.addObject("Part::Box", "Box2")
            box2.Placement.Base = Base.Vector(10, 0, 0)
            fuse = doc.addObject("Part::Fuse", "Fuse")
            fuse.Base = box1
            fuse.Tool = box2
            fuse.Refine = False
            refine = doc.addObject("Part::Refine", "Refine")
            refine.Source = fuse
            doc.recompute()
            self.assertEqual(len(refine.Shape.Faces), 6)
            self.assertGreater(refine.Shape.ElementMapSize, 0)
        finally:
            FreeCAD.closeDocument(doc.Name)


class PartGeom2dErrorTests(unittest.TestCase):
    def test_bspline2d_knot_errors_are_occ_errors(self):
        curve = Part.Geom2d.BSplineCurve2d()
        curve.buildFromPoles([Base.Vector2d(0, 0), Base.Vector2d(1, 1), Base.Vector2d(2, 0)])
        with self.assertRaises(Part.OCCError):
            curve.getKnot(100)
        with self.assertRaises(Part.OCCError):
            curve.setKnot(100, 0.5)


class PartShowAndFacetsTests(unittest.TestCase):
    def test_show_accepts_geometry_and_objects_and_rejects_others(self):
        doc = FreeCAD.newDocument("PartShowTest")
        try:
            line = Part.LineSegment(Base.Vector(0, 0, 0), Base.Vector(1, 0, 0))
            shown = Part.show(line, "Line")
            self.assertEqual(len(shown.Shape.Edges), 1)
            box = doc.addObject("Part::Box", "Box")
            doc.recompute()
            shown = Part.show(box, "BoxCopy")
            self.assertEqual(len(shown.Shape.Faces), 6)
            with self.assertRaises(TypeError):
                Part.show(42)
        finally:
            FreeCAD.closeDocument(doc.Name)

    def test_get_facets_rejects_non_shapes(self):
        with self.assertRaises(TypeError):
            Part.getFacets(42)


class PartPlateSurfaceCurvesTests(unittest.TestCase):
    def test_plate_surface_uses_curve_constraints(self):
        v = Base.Vector
        l1 = Part.LineSegment(v(0, 0, 0), v(10, 0, 0))
        l2 = Part.LineSegment(v(0, 10, 5), v(10, 10, 5))
        cc1 = Part.GeomPlate.CurveConstraint(l1)
        cc2 = Part.GeomPlate.CurveConstraint(l2)
        plate = Part.PlateSurface(Curves=[cc1, cc2])
        mid = plate.value(0.5, 0.5)
        self.assertGreater(mid.z, 0.5)
        self.assertLess(mid.z, 4.5)
        with self.assertRaises(TypeError):
            Part.PlateSurface(Curves=[42])


class PartCompoundConnectTests(unittest.TestCase):
    def test_connect_edges_to_wires_leaves_the_compound_unchanged(self):
        v = Base.Vector
        edges = [
            Part.makeLine(v(0, 0, 0), v(1, 0, 0)),
            Part.makeLine(v(1, 0, 0), v(1, 1, 0)),
            Part.makeLine(v(1, 1, 0), v(0, 1, 0)),
        ]
        comp = Part.Compound(edges)
        result = comp.connectEdgesToWires(False, 1e-7)
        self.assertEqual(len(result.Wires), 1)
        self.assertEqual(len(comp.Wires), 0)
        self.assertEqual(len(comp.Edges), 3)


class PartEmptyShapeRestoreTests(unittest.TestCase):
    # OUR-LOG-01
    def test_empty_binary_shape_restores_silently(self):
        import ctypes
        import os
        import tempfile

        doc = FreeCAD.newDocument("EmptyShapeRestore")
        self.addCleanup(FreeCAD.closeDocument, doc.Name)
        blob = bytes(doc.addObject("Part::Feature", "A").dumpContent())
        target = doc.addObject("Part::Feature", "B")
        libc = ctypes.CDLL(None)
        libc.fflush(None)
        saved = os.dup(1)
        with tempfile.TemporaryFile() as out:
            os.dup2(out.fileno(), 1)
            try:
                target.restoreContent(blob)
                libc.fflush(None)
            finally:
                os.dup2(saved, 1)
                os.close(saved)
            out.seek(0)
            printed = out.read().decode(errors="replace")
        self.assertTrue(target.Shape.isNull())
        self.assertNotIn("BinTools_ShapeSet::Read", printed)


class PartMeasureSplineCircleTests(unittest.TestCase):
    # GH-30690
    def test_spline_edge_that_is_a_circle_measures_its_radius(self):
        import Measure  # noqa: F401  registers the measure types

        doc = FreeCAD.newDocument("MeasureSplineCircle")
        self.addCleanup(FreeCAD.closeDocument, doc.Name)
        spline = Part.Circle(Base.Vector(1, 2, 0), Base.Vector(0, 0, 1), 5).toBSpline()
        pole = spline.getPole(2)
        spline.setPole(2, pole + Base.Vector(1e-9, 0, 0))  # a boolean's tiny inaccuracy
        feature = doc.addObject("Part::Feature", "Ring")
        feature.Shape = spline.toShape()
        self.assertNotEqual(feature.Shape.Edges[0].Curve.TypeId, "Part::GeomCircle")
        measure = doc.addObject("Measure::MeasureRadius", "Radius")
        measure.Element = (feature, ["Edge1"])
        doc.recompute()
        self.assertAlmostEqual(measure.Radius.Value, 5.0, places=6)


class PartAttachAcrossContainersTests(unittest.TestCase):
    # GH-14465 GH-30087
    def test_reference_in_another_moved_part_is_not_offset_twice(self):
        doc = FreeCAD.newDocument("AttachAcrossParts")
        self.addCleanup(FreeCAD.closeDocument, doc.Name)
        part_a = doc.addObject("App::Part", "PartA")
        part_a.Placement.Base = Base.Vector(100, 50, 20)
        box = doc.addObject("Part::Box", "Box")
        part_a.addObject(box)
        part_b = doc.addObject("App::Part", "PartB")
        part_b.Placement.Base = Base.Vector(-30, 10, 7)
        plane = doc.addObject("Part::Plane", "Plane")
        part_b.addObject(plane)
        plane.AttachmentSupport = [(part_a, "Box.Face6")]  # top face, rooted at PartA
        plane.MapMode = "FlatFace"
        doc.recompute()
        self.assertTrue(plane.getGlobalPlacement().Base.isEqual(Base.Vector(100, 50, 30), 1e-9))
        self.assertEqual(plane.Placement.Base, Base.Vector(130, 40, 23))


class PartSurfaceToAnalyticTests(unittest.TestCase):
    # GH-34604
    def test_bspline_cylinder_converts_to_an_analytic_cylinder(self):
        cylinder = Part.Cylinder()
        cylinder.Radius = 10
        face = cylinder.toShape(0, 3.0, 0, 20)
        spline = face.toNurbs().Faces[0].Surface
        self.assertEqual(type(spline).__name__, "BSplineSurface")
        analytic = spline.toAnalytic(1e-4)
        self.assertEqual(type(analytic).__name__, "Cylinder")
        self.assertAlmostEqual(analytic.Radius, 10, places=3)
        self.assertAlmostEqual(abs(analytic.Axis.z), 1.0, places=6)

    def test_free_form_surface_has_no_analytic_equivalent(self):
        poles = [[Base.Vector(x, y, (x * y) % 3) for y in range(4)] for x in range(4)]
        spline = Part.BSplineSurface()
        spline.buildFromPolesMultsKnots(poles, [4, 4], [4, 4], [0, 1], [0, 1], False, False, 3, 3)
        self.assertIsNone(spline.toAnalytic(1e-6))


class PartOffset2DOuterWireTests(unittest.TestCase):
    # GH-27113
    def test_offset_of_a_face_whose_explorer_gives_the_inner_wire_first(self):
        doc = FreeCAD.newDocument("Offset2DOuterWire")
        self.addCleanup(FreeCAD.closeDocument, doc.Name)
        box = doc.addObject("Part::Box", "Box")
        box.Length = box.Width = 30
        box.Height = 20
        thickness = doc.addObject("Part::Thickness", "Thickness")
        thickness.Faces = (box, ["Face6"])
        thickness.Value = 1.5
        thickness.Join = 2
        doc.recompute()
        top = [f for f in thickness.Shape.Faces if abs(f.CenterOfMass.z - 20) < 1e-6][0]
        self.assertLess(Part.Face(top.Wires[0]).Area, Part.Face(top.Wires[1]).Area)
        feature = doc.addObject("Part::Feature", "Top")
        feature.Shape = top
        offset = doc.addObject("Part::Offset2D", "Offset")
        offset.Source = feature
        offset.Value = 0.5
        offset.Join = 2
        offset.Fill = False
        doc.recompute()
        self.assertNotIn("Invalid", offset.State)
        self.assertAlmostEqual(offset.Shape.Area, 34 * 34 - 29 * 29, places=3)
