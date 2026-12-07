# SPDX-License-Identifier: LGPL-2.1-or-later

"""Edge cases of operations and jobs that used to raise or give wrong results."""

import FreeCAD

import importlib
import math
import os
import tempfile
from unittest import mock
import Part
import Path
from Path.Tool.toolbit import ToolBitEndmill
from Path.Tool.shape import ToolBitShapeEndmill
import Path.Base.Property as PathProperty
import Path.Base.SetupSheetOpPrototype as PathPrototype
import Path.Main.Job as PathJob
import PathScripts.PathUtils as PathUtils
import Path.Dressup.Tags as PathDressupTags
import Path.Op.Custom as PathCustom
import Path.Op.Probe as PathProbe
from Path.Tool.assets import AssetUri
from Path.Tool.toolbit.serializers import FCTBSerializer
from Path.Tool.shape.doc import get_unset_value_for
from Path.Tool.toolbit.migration import ParameterAccessor, migrate_parameters
from Path.Tool.toolbit.ui.util import natural_sort_key
import CAMTests.PathTestUtils as PathTestUtils


class TestPathOpRobustness(PathTestUtils.PathTestBase):
    def setUp(self):
        self.doc = FreeCAD.newDocument("TestPathOpRobustness")
        self.box = self.doc.addObject("Part::Box", "Box")
        self.doc.recompute()
        self.job = PathJob.Create("Job", [self.box], None)
        self.doc.recompute()

    def tearDown(self):
        FreeCAD.closeDocument(self.doc.Name)

    def test00_cycle_time_with_operation_subgroup(self):
        """A group inside Job.Operations has no Path and must not break the cycle time."""
        op = PathCustom.Create("Op", parentJob=self.job)
        op.ToolController.Tool.Diameter = 5.0
        group = self.doc.addObject("App::DocumentObjectGroup", "OpGroup")
        self.job.Operations.addObject(group)
        self.doc.recompute()

        self.job.Proxy.getCycleTime()
        self.assertTrue(self.job.CycleTime.startswith("00:00:00"))

    def test10_probe_single_point_row(self):
        """Probing with one point per row must not divide by zero."""
        points = list(PathProbe.ObjectProbing.nextpoint(None, 0.0, 10.0, 1))
        self.assertEqual(points, [5.0])
        self.assertEqual(list(PathProbe.ObjectProbing.nextpoint(None, 0.0, 10.0, 0)), [])
        self.assertEqual(list(PathProbe.ObjectProbing.nextpoint(None, 0.0, 10.0, 3)), [0, 5, 10])

    def test20_reverse_edge_of_bspline(self):
        """reverseEdge handles curve types other than lines and circles."""
        pts = [FreeCAD.Vector(0, 0, 0), FreeCAD.Vector(1, 2, 0), FreeCAD.Vector(3, 1, 0)]
        curve = Part.BSplineCurve()
        curve.interpolate(pts)
        edge = curve.toShape()
        rev = PathUtils.reverseEdge(edge)
        self.assertTrue(
            rev.valueAt(rev.FirstParameter).isEqual(edge.valueAt(edge.LastParameter), 1e-6)
        )
        self.assertTrue(
            rev.valueAt(rev.LastParameter).isEqual(edge.valueAt(edge.FirstParameter), 1e-6)
        )

    def test21_sort_locations_keeps_input_and_accepts_empty(self):
        locations = [{"x": 5, "y": 0}, {"x": 1, "y": 0}, {"x": 3, "y": 0}]
        out = PathUtils.sort_locations(locations, ["x", "y"])
        self.assertEqual([p["x"] for p in out], [1, 3, 5])
        self.assertEqual(len(locations), 3)
        self.assertEqual(PathUtils.sort_locations([], ["x", "y"]), [])

    def test22_RtoIJ_honours_direction_and_sign(self):
        """G2 (CW) puts the center right of the chord, G3 left; negative R flips it."""
        start = FreeCAD.Vector(0, 0, 0)

        def center(name, r):
            cmd = Path.Command(name, {"X": 2.0, "Y": 0.0, "R": r})
            ij = PathUtils.RtoIJ(start, cmd)
            return ij.Parameters["I"], ij.Parameters["J"]

        self.assertRoughly(center("G2", 5.0)[1], -(24**0.5))
        self.assertRoughly(center("G3", 5.0)[1], 24**0.5)
        self.assertRoughly(center("G2", -5.0)[1], 24**0.5)
        self.assertRoughly(center("G3", -5.0)[1], -(24**0.5))
        self.assertRoughly(center("G3", 5.0)[0], 1.0)

    def test30_area_sections_drop_duplicate_top_heights(self):
        """Explicit heights that all land on the top give one section, not several."""
        for _ in range(20):
            area = Path.Area()
            area.setPlane(Part.makeCircle(5))
            area.add(Part.makeBox(10, 10, 10))
            sections = area.makeSections(mode=0, heights=[10.0, 10.00001, 5.0])
            self.assertEqual(len(sections), 2)

    def test31_area_set_default_params_rejects_positional_args(self):
        with self.assertRaises(ValueError):
            Path.Area.setDefaultParams(1)

    def test40_natural_sort_key_with_nan_and_inf_text(self):
        names = ["inf drill", "nan", "5 mm endmill", "10 mm endmill"]
        ordered = sorted(names, key=natural_sort_key)
        self.assertEqual(ordered.index("5 mm endmill") < ordered.index("10 mm endmill"), True)

    def test50_flat_radius_migration_units(self):
        """CornerRadius from FlatRadius/Diameter keeps its unit and value."""
        for diameter, expected in (
            ("6 mm", "2.0000 mm"),
            ("6", "2.0000 mm"),
            ("6.000 mm", "2.0000 mm"),
            ("0.25 in", "0.0856 in"),
        ):
            with self.subTest(diameter=diameter):
                attrs = {
                    "shape-type": "Bullnose",
                    "parameter": {"Diameter": diameter, "FlatRadius": "1 mm"},
                }
                self.assertTrue(migrate_parameters(ParameterAccessor(attrs)))
                self.assertEqual(attrs["parameter"]["CornerRadius"], expected)

    def test60_unset_value_for_angle(self):
        angle = get_unset_value_for("App::PropertyAngle")
        self.assertEqual(angle.Unit, FreeCAD.Units.Angle)
        self.assertEqual(angle.Value, 0)

    def test70_toolbit_property_label(self):
        bit = ToolBitEndmill(ToolBitShapeEndmill("e1"), id="label_test")
        self.assertEqual(bit.get_property_label_from_name("Diameter"), "Diameter")

    def test80_setup_sheet_bool_from_string(self):
        """The text 'False' that a template export writes imports as False."""
        for cls in (PathProperty.PropertyBool, PathPrototype.PropertyBool):
            prop = cls("Flag", "App::PropertyBool", "Test", "doc")
            for text, expected in (("True", True), ("False", False), ("0", False), ("1", True)):
                with self.subTest(cls=cls.__module__, text=text):
                    self.assertIs(prop.valueFromString(text), expected)
            with self.assertRaises(ValueError):
                prop.valueFromString("maybe")

    def test90_legacy_posts_survive_unknown_option(self):
        """argparse's SystemExit on an unknown option is reported as a failed argument parse."""
        for name in (
            "dynapath_4060_legacy_post",
            "dynapath_legacy_post",
            "fanuc_legacy_post",
            "grbl_legacy_post",
            "heidenhain_legacy_post",
            "jtech_legacy_post",
            "linuxcnc_legacy_post",
            "mach3_mach4_legacy_post",
            "marlin_legacy_post",
            "uccnc_legacy_post",
        ):
            with self.subTest(post=name):
                module = importlib.import_module(f"Path.Post.scripts.{name}")
                self.assertFalse(module.processArguments("--no-such-option"))

    def test91_legacy_posts_return_gcode_for_stdout_filename(self):
        """With the filename '-' a legacy post returns its G-code and writes no file."""
        obj = self.doc.addObject("Path::Feature", "LegacyPost")
        obj.Path = Path.Path(
            [Path.Command("G0", {"X": 1, "Y": 2}), Path.Command("G1", {"X": 5, "F": 10})]
        )
        cwd = os.getcwd()
        with tempfile.TemporaryDirectory() as tmp:
            os.chdir(tmp)
            try:
                for name in ("rml_legacy_post", "nccad_legacy_post"):
                    with self.subTest(post=name):
                        module = importlib.import_module(f"Path.Post.scripts.{name}")
                        with mock.patch.object(FreeCAD, "GuiUp", False):  # no editor dialog
                            result = module.export([obj], "-", "")
                        self.assertIsInstance(result, str)
                        self.assertIn("1", result)
                        self.assertNotEqual(result, "-")
                self.assertEqual(os.listdir(tmp), [])
            finally:
                os.chdir(cwd)

    def test92_dynapath_4060_legacy_m3_without_speed(self):
        """An M3 without an S word uses the last spindle speed instead of failing."""
        module = importlib.import_module("Path.Post.scripts.dynapath_4060_legacy_post")
        obj = self.doc.addObject("Path::Feature", "Dynapath")
        obj.Path = Path.Path([Path.Command("M3")])
        module.SPINDLE_SPEED = 0
        self.assertIn("M3", module.parse(obj))

    def test93_marlin_legacy_peck_drill_without_step(self):
        """G83 with Q0 drills in one pass and an unknown Z does not stop the translation."""
        module = importlib.import_module("Path.Post.scripts.marlin_legacy_post")
        module.CURRENT_Z = None
        params = {"X": 1.0, "Y": 2.0, "Z": -5.0, "R": 2.0, "F": 100.0, "Q": 0.0}
        gcode = module.drill_translate(["G83", "X1", "Y2"], "G83", params)
        self.assertIn("G1 Z-5.000", gcode)

    def test94_tag_dressup_replaces_base_in_job(self):
        """Creating a tag dressup from Python leaves only the dressup in Job.Operations."""
        op = PathCustom.Create("Op", parentJob=self.job)
        op.ToolController.Tool.Diameter = 5.0
        op.Gcode = [
            "G0 X0 Y0 Z5",
            "G1 Z-1 F100",
            "G1 X20 Y0",
            "G1 X20 Y20",
            "G1 X0 Y20",
            "G1 X0 Y0",
        ]
        self.doc.recompute()

        dressup = PathDressupTags.Create(op)
        self.doc.recompute()

        group = self.job.Operations.Group
        self.assertIn(dressup, group)
        self.assertNotIn(op, group)

    def test95_wedm_legacy_accepts_fractional_scale(self):
        module = importlib.import_module("Path.Post.scripts.wedm_legacy_post")
        self.assertTrue(module.processArguments("--scale=0.5"))
        self.assertEqual(module.SCALE, 0.5)
        module.processArguments("--scale=1")

    def test96_uccnc_legacy_tool_offset_on_its_own_line(self):
        module = importlib.import_module("Path.Post.scripts.uccnc_legacy_post")
        obj = self.doc.addObject("Path::Feature", "Uccnc")
        obj.Path = Path.Path([Path.Command("M6", {"T": 3})])
        module.USE_TLO = True
        lines = [line.strip() for line in module.parse(obj).splitlines() if line.strip()]
        self.assertIn("G43 H3", lines)
        self.assertTrue(all("M6" not in l or "G43" not in l for l in lines))

    def test97_legacy_peck_drill_shallower_than_the_step(self):
        """A G83 hole shallower than Q is still drilled."""
        for name in ("marlin_legacy_post", "rrf_legacy_post"):
            with self.subTest(post=name):
                module = importlib.import_module(f"Path.Post.scripts.{name}")
                module.CURRENT_Z = FreeCAD.Units.Quantity(10, "mm")
                params = {"X": 1.0, "Y": 2.0, "Z": 1.0, "R": 2.0, "F": 100.0, "Q": 5.0}
                gcode = module.drill_translate(["G83", "X1", "Y2"], "G83", params)
                self.assertIn("G1 Z1.000", gcode)

    def test98_asset_uri_with_query_is_hashable(self):
        uri = AssetUri("toolbit://5mm_Endmill/1?lang=en&lang=de")
        self.assertEqual(hash(uri), hash(AssetUri("toolbit://5mm_Endmill/1?lang=en&lang=de")))
        self.assertEqual(len({uri, AssetUri("toolbit://5mm_Endmill/1?lang=en&lang=de")}), 1)

    def test99_fctb_dependencies_without_shape(self):
        deps = FCTBSerializer.extract_dependencies(b'{"name": "legacy"}')
        self.assertEqual(
            [str(d) for d in deps],
            [str(d) for d in FCTBSerializer.extract_dependencies(b'{"shape": "endmill"}')],
        )

    def test100_spindle_direction_none_is_off(self):
        bit = ToolBitEndmill(ToolBitShapeEndmill("e1"), id="spindle_test")
        directions = {}
        for name in ("Forward", "Reverse", "None"):
            bit.obj.SpindleDirection = name
            directions[name] = bit.get_spindle_direction().name
        self.assertEqual(directions["Forward"], "CW")
        self.assertEqual(directions["Reverse"], "CCW")
        self.assertEqual(directions["None"], "OFF")

    def test101_file_dialog_default_directory_is_the_store_layout(self):
        from Path.Tool.assets.ui.filedialog import AssetOpenDialog
        from Path.Tool.toolbit import ToolBit

        directory = AssetOpenDialog._get_default_directory(None, ToolBit)
        self.assertEqual(directory.parts[-2:], ("Tools", "Bit"))

    def test102_builtin_shape_with_hyphenated_file_name(self):
        from Path.Tool.shape import ToolBitShapeVBit

        self.assertTrue(ToolBitShapeVBit("v-bit").is_builtin)
        self.assertFalse(ToolBitShapeVBit("my_custom_vbit").is_builtin)

    def test103_cutting_properties_init_keeps_chipload(self):
        bit = ToolBitEndmill(ToolBitShapeEndmill("e1"), id="chipload_test")
        bit.obj.Chipload = FreeCAD.Units.Quantity("0.2 mm")
        bit._init_cutting_properties(bit.obj)
        self.assertEqual(bit.obj.Chipload.Value, 0.2)

    def test104_svg_label_ids_keep_their_camel_case(self):
        from Path.Tool.shape.models.icon import ToolBitShapeSvgIcon

        svg = (
            b'<svg xmlns="http://www.w3.org/2000/svg">'
            b'<text id="CuttingEdgeLength">C</text>'
            b'<text id="shank_diameter">S</text></svg>'
        )
        abbreviations = ToolBitShapeSvgIcon.get_abbreviations_from_svg(svg)
        self.assertEqual(abbreviations, {"CuttingEdgeLength": "C", "ShankDiameter": "S"})

    def test105_combine_horizontal_faces_leaves_caller_faces(self):
        face = Part.makePlane(10, 10, FreeCAD.Vector(0, 0, 5))
        result = Path.Geom.combineHorizontalFaces([face], z=0)
        self.assertEqual(len(result), 1)
        self.assertAlmostEqual(face.BoundBox.ZMin, 5.0)
        self.assertAlmostEqual(result[0].BoundBox.ZMin, 0.0)

    def test106_surface_selection_gate_filters(self):
        import Path.Op.Gui.Selection as PathSelection

        gate = PathSelection.SURFACEGate()
        self.assertTrue(gate.allow(self.doc, self.box, "Face1"))
        self.assertFalse(gate.allow(self.doc, self.box, "Edge1"))

    def test108_canned_cycle_suppression_does_not_accumulate(self):
        from Path.Post.UtilsExport import check_canned_cycles

        values = {"TRANSLATE_DRILL_CYCLES": True, "SUPPRESS_COMMANDS": []}
        check_canned_cycles(values)
        check_canned_cycles(values)
        self.assertEqual(values["SUPPRESS_COMMANDS"], ["G99", "G98", "G80"])

    def test109_from_shapes_on_an_offset_wire_keeps_the_loop(self):
        import Path.Op.Util as PathOpUtil

        face = Part.makePlane(40, 30, FreeCAD.Vector(-20, -15, 0))
        offset = PathOpUtil.offsetWire(face.OuterWire, None, -3)[0][0]
        corners = {(-17.0, -12.0), (17.0, -12.0), (17.0, 12.0), (-17.0, 12.0)}
        for start in (FreeCAD.Vector(), FreeCAD.Vector(15, 10, 0)):
            for orientation in (0, 1, 2):
                with self.subTest(start=tuple(start), orientation=orientation):
                    path, _ = Path.fromShapes(
                        shapes=[offset],
                        start=start,
                        orientation=orientation,
                        resume_height=20,
                        retraction=25,
                        return_end=True,
                        preamble=False,
                    )
                    points = [
                        (round(c.Parameters["X"], 2), round(c.Parameters["Y"], 2))
                        for c in path.Commands
                        if c.Name == "G1" and "X" in c.Parameters and "Y" in c.Parameters
                    ]
                    self.assertTrue(corners <= set(points))
                    self.assertEqual(points[0], points[-1])

    def test110_shape_doc_from_bytes_removes_its_temp_file_on_error(self):
        from Path.Tool.shape.doc import ShapeDocFromBytes

        holder = ShapeDocFromBytes(b"this is not a FreeCAD file")
        with self.assertRaises(Exception):
            holder.__enter__()
        self.assertFalse(os.path.exists(holder._temp_file))

    def test111_blind_hole_detection(self):
        from Path.Base.Drillable import checkForBlindHole

        block = Part.makeBox(20, 20, 10)
        blind = Part.makeCylinder(3, 6, FreeCAD.Vector(10, 10, 4))
        through = Part.makeCylinder(2, 12, FreeCAD.Vector(4, 4, -1))
        for tool, expected_blind in ((blind, True), (through, False)):
            shape = block.cut(tool)
            holes = [f for f in shape.Faces if isinstance(f.Surface, Part.Cylinder)]
            self.assertEqual(len(holes), 1)
            self.assertEqual(checkForBlindHole(shape, holes[0]) is not None, expected_blind)

    def test112_svg_post_only_closes_closed_wires(self):
        import importlib

        svg_post = importlib.import_module("Path.Post.scripts.svg_post")
        v = FreeCAD.Vector
        open_wire = Part.Wire(
            [Part.makeLine(v(0, 0, 0), v(10, 0, 0)), Part.makeLine(v(10, 0, 0), v(10, 5, 0))]
        )
        closed_wire = Part.makePolygon([v(0, 0, 0), v(10, 0, 0), v(10, 5, 0), v(0, 0, 0)])
        self.assertFalse(svg_post.Svg.wire_to_svg_path(None, open_wire, 5, 10, 0, 0).endswith("Z"))
        self.assertTrue(svg_post.Svg.wire_to_svg_path(None, closed_wire, 5, 10, 0, 0).endswith("Z"))

    def test113_icon_view_provider_without_edit_callback(self):
        from Path.Base.Gui.IconViewProvider import ViewProvider

        class FakeViewObject:
            Object = None
            Proxy = None

        provider = ViewProvider(FakeViewObject(), "Job")
        provider._onEditCallback(True)  # must do nothing instead of importing None

    def test114_sanity_run_data_with_operation_subgroup(self):
        from unittest.mock import patch
        from Path.Main.Sanity import Sanity
        from Path.Main.Sanity.ImageBuilder import DummyImageBuilder

        op = PathCustom.Create("Op", parentJob=self.job)
        op.ToolController.Tool.Diameter = 5.0
        group = self.doc.addObject("App::DocumentObjectGroup", "OpGroup")
        self.job.Operations.addObject(group)
        self.doc.recompute()
        with patch(
            "Path.Main.Sanity.ImageBuilder.ImageBuilderFactory.get_image_builder",
            return_value=DummyImageBuilder("."),
        ):
            sanity = Sanity.CAMSanity(
                self.job, output_file=os.path.join(tempfile.gettempdir(), "s.html")
            )
        data = sanity._runData()
        self.assertEqual([o["opName"] for o in data["operations"]], ["Op"])

    def test115_quiet_import_shows_no_message_box(self):
        import pathlib
        from types import SimpleNamespace
        from unittest.mock import patch
        from Path.Tool.assets.ui.filedialog import AssetOpenDialog
        from Path.Tool.library import Library
        from Path.Tool.library.serializers import all_serializers

        fake = SimpleNamespace(serializers=all_serializers, asset_class=Library)
        for suffix in (".fctl", ".json"):
            with tempfile.TemporaryDirectory() as tmp:
                path = pathlib.Path(tmp) / ("broken" + suffix)
                path.write_bytes(b"this is not a library")
                with patch("Path.Tool.assets.ui.filedialog.QMessageBox.critical") as box:
                    result = AssetOpenDialog.deserialize_file(fake, path, quiet=True)
                self.assertIsNone(result, suffix)
                box.assert_not_called()

    def test118_chamfer_bit_maps_to_an_ocl_cone_cutter(self):
        from Path.Op.SurfaceSupport import OCL_Tool
        from Path.Tool.toolbit import ToolBit

        calls = []

        class FakeOcl:
            @staticmethod
            def ConeCutter(diameter, half_angle, length):
                calls.append((diameter, half_angle, length))
                return "cone"

        op = PathCustom.Create("Op", parentJob=self.job)
        toolbit = ToolBit.from_shape_id("chamfer.fcstd")
        op.ToolController.Tool = toolbit.attach_to_doc(doc=self.doc)
        self.assertEqual(op.ToolController.Tool.ShapeType.lower(), "chamfer")

        self.assertEqual(OCL_Tool(FakeOcl, op).getOclTool(), "cone")
        self.assertEqual(len(calls), 1)
        # OCL takes the half angle in radians, the tool bit stores the full angle in degrees
        angle = float(op.ToolController.Tool.CuttingEdgeAngle)
        self.assertAlmostEqual(calls[0][1], math.radians(angle / 2))

    def test119_full_circle_arc_with_coinciding_end_points(self):
        """A G2/G3 whose end is its start is a full circle, also for odd centre offsets."""
        for name in ("G2", "G3"):
            for i, j in (
                (-3.690986636971033, 1.3e-6),
                (-3.690986636971033, -1.3e-6),
                (-10.16, -0.3),
            ):
                path = Path.Path(
                    [
                        Path.Command("G0", {"X": 0, "Y": 0, "Z": 0}),
                        Path.Command(name, {"I": i, "J": j, "K": 0, "X": 0, "Y": 0, "Z": 0}),
                    ]
                )
                radius = math.hypot(i, j)
                box = path.BoundBox
                self.assertAlmostEqual(box.XLength, 2 * radius, delta=0.01, msg=f"{name} {i} {j}")
                self.assertAlmostEqual(box.YLength, 2 * radius, delta=0.01, msg=f"{name} {i} {j}")
                self.assertAlmostEqual(path.Length, 2 * math.pi * radius, delta=0.01)

    def test120_deburr_follows_a_spline_edge_whose_offset_arcs_do_not_quite_meet(self):
        import Path.Op.Deburr as PathDeburr

        pts = [
            FreeCAD.Vector(x, 6 * math.sin(x / 9.0) + 0.013 * x * x % 3, 0) for x in range(0, 52, 3)
        ]
        spline = Part.BSplineCurve()
        spline.interpolate(pts)
        edge = spline.toShape()
        end = edge.valueAt(edge.LastParameter)
        start = edge.valueAt(edge.FirstParameter)
        corner1, corner2 = FreeCAD.Vector(51, -20, 0), FreeCAD.Vector(0, -20, 0)
        wire = Part.Wire(
            [
                edge,
                Part.makeLine(end, corner1),
                Part.makeLine(corner1, corner2),
                Part.makeLine(corner2, start),
            ]
        )
        solid = self.doc.addObject("Part::Feature", "SplineSolid")
        solid.Shape = Part.Face(wire).extrude(FreeCAD.Vector(0, 0, 10))
        self.doc.recompute()
        job = PathJob.Create("SplineJob", [solid], None)
        op = PathDeburr.Create("Deburr", parentJob=job)
        index = [
            i + 1
            for i, e in enumerate(solid.Shape.Edges)
            if isinstance(e.Curve, Part.BSplineCurve) and abs(e.BoundBox.ZMax - 10) < 1e-6
        ][0]
        op.Base = [(solid, ["Edge%d" % index])]
        op.ToolController.Tool.Diameter = 6
        self.doc.recompute()

        arcs = [c for c in op.Path.Commands if c.Name in ("G2", "G3")]
        self.assertGreater(len(arcs), 4)

    def test124_tags_keep_the_feed_of_the_moves_they_do_not_change(self):
        op = PathCustom.Create("Op", parentJob=self.job)
        op.ToolController.Tool.Diameter = 4.0
        op.ToolController.HorizFeed = 2000
        op.ToolController.VertFeed = 500
        op.Gcode = [
            "G0 X0 Y0 Z5",
            "G1 X0 Y0 Z-9 F100",
            "G1 X100 Y0 F1400",
            "G1 X100 Y300 F2900",
            "G1 X0 Y300 F2900",
            "G1 X0 Y0 F2900",
        ]
        self.doc.recompute()
        dressup = PathDressupTags.Create(op)
        dressup.Height = 4.0
        dressup.Width = 8.0
        dressup.Proxy.minCount = dressup.Proxy.maxCount = 1
        dressup.Proxy.generateTags(dressup)
        self.doc.recompute()

        feeds = {}
        for cmd in dressup.Path.Commands:
            p = cmd.Parameters
            if cmd.Name == "G1" and p.get("Z") == -9 and "F" in p:
                feeds[(round(p["X"]), round(p["Y"]))] = p["F"]
        self.assertEqual(feeds[(100, 0)], 1400)
        self.assertEqual(feeds[(0, 300)], 2900)

    def test125_gcode_importer_survives_a_line_with_only_a_line_number(self):
        module = importlib.import_module("Path.Post.scripts.gcode_pre")
        self.assertEqual(module.parse("N10\nG1 X1 Y2\nN20 G1 X3\n"), ["G1 X1 Y2", "G1 X3"])
        from unittest.mock import patch

        with patch.object(module.PathUtils, "getToolControllers", return_value=[]):
            self.assertIsNone(module.matchToolController(None, 3))

    def test126_opensbp_importer_writes_one_complete_line_per_axis_move(self):
        module = importlib.import_module("Path.Post.scripts.opensbp_pre")
        lines = module.parse("MX,5\nMY,7\nMZ,-1\n")[0].splitlines()
        self.assertEqual(lines, ["G1 X5 F50", "G1 X5 Y7 F50", "G1 X5 Y7 Z-1 F50"])

    def test127_path_sim_result_mesh_without_stock_says_so(self):
        import PathSimulator

        with self.assertRaisesRegex(RuntimeError, "no stock object"):
            PathSimulator.PathSim().GetResultMesh()
