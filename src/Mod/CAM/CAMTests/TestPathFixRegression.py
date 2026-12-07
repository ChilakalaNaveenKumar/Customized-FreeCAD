# SPDX-License-Identifier: LGPL-2.1-or-later
"""Regression tests for small CAM fixes that need no job: each calls the repaired function directly."""

import json
from types import SimpleNamespace
from unittest import mock

import FreeCAD
import Part
import Path
import Path.Log
import CAMTests.PathTestUtils as PathTestUtils


class TestPathFixRegression(PathTestUtils.PathTestBase):
    def test_findShape_resolves_a_vertex_to_its_wire(self):  # PIT-P0876
        import PathCommands

        wire = Part.makePolygon(
            [FreeCAD.Vector(0, 0, 0), FreeCAD.Vector(5, 0, 0), FreeCAD.Vector(5, 5, 0)]
        )
        found = PathCommands.findShape(Part.Compound([wire]), "Vertex2", "Wires")
        self.assertTrue(found.isSame(wire))

    def test_fixture_rapid_carries_a_z_word(self):  # PIT-P0979
        from Path.Main.Gui import Fixture

        job = SimpleNamespace(Stock=SimpleNamespace(Shape=Part.makeBox(10, 10, 7)))
        obj = SimpleNamespace(
            Active=True, Fixture="G54", Path=None, Label="", ViewObject=SimpleNamespace()
        )
        with mock.patch.object(Fixture.PathUtils, "findParentJob", return_value=job):
            Fixture.Fixture.execute(None, obj)
        rapid = obj.Path.Commands[1]
        self.assertEqual(rapid.Name, "G0")
        self.assertAlmostEqual(rapid.Parameters["Z"], 7.0)

    def test_camotics_export_skips_a_tool_that_is_not_rotary(self):  # PIT-P0936
        from Path.Tool.library.models.library import Library
        from Path.Tool.library.serializers.camotics import CamoticsLibrarySerializer

        library = Library("probe library")
        library._bit_nos = {1: SimpleNamespace(label="Touch probe")}
        data = json.loads(CamoticsLibrarySerializer.serialize(library))
        self.assertEqual(data, {})

    def test_blind_hole_check_visits_every_shared_edge(self):  # PIT-P0905
        from Path.Base.Drillable import checkForBlindHole

        cylinder = Part.makeCylinder(5, 10)
        side = [f for f in cylinder.Faces if isinstance(f.Surface, Part.Cylinder)][0]
        bottom = checkForBlindHole(cylinder, side)
        # both end discs share an edge with the side; the last match wins, not the first edge tried
        self.assertAlmostEqual(bottom.CenterOfMass.z, 0.0, places=6)

    def test_generated_tags_lie_on_an_arc_that_starts_past_zero(self):  # PIT-P0972
        from Path.Dressup.Tags import PathData

        arc = Part.makeCircle(10, FreeCAD.Vector(), FreeCAD.Vector(0, 0, 1), 90, 270)
        data = PathData.__new__(PathData)
        data.baseWires = [Part.Wire([arc])]
        tags = data.generateTags(None, 2, 4, 1.0, 1.0, 45, 0.5)
        self.assertTrue(tags)
        for tag in tags:
            dist = Part.Vertex(FreeCAD.Vector(tag.x, tag.y, 0)).distToShape(arc)[0]
            self.assertLess(dist, 1e-6)

    def test_adaptive_pocket_gets_only_the_faces_of_its_own_base(self):  # PIT-P0989
        from Path.Op import Pocket

        bases = [SimpleNamespace(Shape=Part.makeBox(10, 10, 10)) for _ in range(2)]
        seen = []
        op = SimpleNamespace(
            baseShapes=lambda obj: [(b, ["Face6"]) for b in bases],
            getMinMaxOfFaces=lambda faces: (0.0, 10.0),
            calculateAdaptivePocket=lambda obj, base, tups: seen.append(len(tups)) or False,
        )
        obj = SimpleNamespace(
            Base=True,
            HandleMultipleFeatures="Collectively",
            AdaptivePocketStart=True,
            AdaptivePocketFinish=False,
            FinalDepth=FreeCAD.Units.Quantity("5 mm"),
        )
        Pocket.ObjectPocket.areaOpShapes(op, obj)
        self.assertEqual(seen, [1, 1])

    def test_dragknife_run_does_not_keep_an_earlier_runs_position_words(self):  # PIT-P0976
        from Path.Dressup.Gui import Dragknife

        doc = FreeCAD.newDocument("DragknifeState")
        try:
            base = doc.addObject("Path::Feature", "Base")
            base.Path = Path.Path([Path.Command("G0", {"Z": 5}), Path.Command("G1", {"X": 10})])
            obj = SimpleNamespace(Base=base, pivotheight=10.0, filterAngle=20.0, offset=1.0)
            Dragknife.currLocation.update({"I": 3.0, "J": 4.0})
            Dragknife.ObjectDressup.execute(SimpleNamespace(), obj)
            self.assertNotIn("I", Dragknife.currLocation)
            self.assertNotIn("J", Dragknife.currLocation)
        finally:
            FreeCAD.closeDocument(doc.Name)

    def test_deburr_countersink_offset_does_not_build_up_over_bases(self):  # PIT-P0988
        from Path.Op import Deburr

        sink = Part.makeCone(3, 5, 5, FreeCAD.Vector(10, 10, 5))
        shape = Part.makeBox(20, 20, 10).cut(sink)
        cone = [i for i, f in enumerate(shape.Faces, 1) if isinstance(f.Surface, Part.Cone)][0]
        bases = [SimpleNamespace(Label="B%d" % i, Shape=shape) for i in range(2)]
        op = SimpleNamespace(
            printInfo=False,
            tool=None,
            baseShapes=lambda obj: [(b, ["Face%d" % cone]) for b in bases],
            buildpathocc=lambda *args: None,
        )
        obj = SimpleNamespace(
            Label="Deburr",
            Base=True,
            Width=FreeCAD.Units.Quantity("1 mm"),
            ExtraDepth=FreeCAD.Units.Quantity("0.5 mm"),
            Direction="CW",
            StepDown=FreeCAD.Units.Quantity("0 mm"),
            EntryPoint=0,
        )
        offsets = []
        with mock.patch.object(Deburr, "toolDepthAndOffset", return_value=(1.0, 2.0, 0.5, True)):
            with mock.patch.object(
                Deburr.PathOpUtil,
                "offsetWireCompat",
                side_effect=lambda w, s, off, side, tol: offsets.append(off) or [],
            ):
                Deburr.ObjectDeburr.opExecute(op, obj)
        self.assertEqual(len(offsets), 2)
        self.assertAlmostEqual(offsets[0], offsets[1])

    def test_deburr_hole_wall_with_a_rounding_taper_is_not_an_inner_angled_face(self):  # GH-29824
        from Path.Op import Deburr

        def run(bottom_radius):
            hole = Part.makeCone(bottom_radius, 2.5, 5, FreeCAD.Vector(10, 10, 5))
            shape = Part.makeBox(20, 20, 10).cut(hole)
            wall = [i for i, f in enumerate(shape.Faces, 1) if isinstance(f.Surface, Part.Cone)][0]
            base = SimpleNamespace(Label="B", Shape=shape)
            op = SimpleNamespace(
                printInfo=False,
                tool=None,
                baseShapes=lambda obj: [(base, ["Face%d" % wall])],
                buildpathocc=lambda *args: None,
            )
            obj = SimpleNamespace(
                Label="Deburr",
                Base=True,
                Width=FreeCAD.Units.Quantity("1 mm"),
                ExtraDepth=FreeCAD.Units.Quantity("0.5 mm"),
                Direction="CW",
                StepDown=FreeCAD.Units.Quantity("0 mm"),
                EntryPoint=0,
            )
            offsets = []
            with mock.patch.object(
                Deburr, "toolDepthAndOffset", return_value=(1.0, 2.0, 0.5, True)
            ):
                with mock.patch.object(
                    Deburr.PathOpUtil,
                    "offsetWireCompat",
                    side_effect=lambda w, s, off, side, tol: offsets.append(off) or [],
                ):
                    Deburr.ObjectDeburr.opExecute(op, obj)
            return offsets, obj.Side

        # 2.4999 against 2.5: the wall is vertical, the offset keeps its sign and side
        self.assertEqual(run(2.4999), ([2.0], "Outside"))
        # a real countersink still gets the inner face adjustment
        self.assertEqual(run(1.5), ([1.0], "Inside"))

    def test_tags_where_two_arcs_of_a_round_profile_meet(self):  # GH-12459
        import Path.Dressup.Tags as PathDressupTags
        import Path.Main.Job as PathJob
        import Path.Op.Custom as PathCustom

        doc = FreeCAD.newDocument("TagsOnArcs")
        try:
            box = doc.addObject("Part::Box", "Box")
            doc.recompute()
            job = PathJob.Create("Job", [box], None)
            op = PathCustom.Create("Op", parentJob=job)
            op.ToolController.Tool.Diameter = 5.0
            gcode = ["G0 X300 Y0 Z10"]
            for z in (-2, -4, -6):
                gcode += [
                    "G1 Z%d F100" % z,
                    "G2 X200 Y-100 I-100 J0",
                    "G2 X100 Y0 I0 J100",
                    "G2 X200 Y100 I100 J0",
                    "G2 X300 Y0 I0 J-100",
                ]
            op.Gcode = gcode
            doc.recompute()
            dressup = PathDressupTags.Create(op)
            dressup.Angle, dressup.Width, dressup.Height, dressup.Radius = 45, 6, 3, 0
            # one tag on every joint of the four arcs, the last one on the start point of the path
            V = FreeCAD.Vector
            dressup.Positions = [V(200, -100, 0), V(100, 0, 0), V(200, 100, 0), V(300, 0, 0)]
            dressup.Disabled = []
            doc.recompute()
            self.assertEqual(list(dressup.Disabled), [])
            self.assertEqual([m for m in dressup.Proxy.mappers if m.haveProblem], [])
            # the two passes below the tag top climb over each of the four tags
            self.assertGreaterEqual(len(dressup.Proxy.mappers), 8)
            pos = V()
            for cmd in dressup.Path.Commands:
                end = cmd.Parameters
                pos = V(end.get("X", pos.x), end.get("Y", pos.y), end.get("Z", pos.z))
                for tag in dressup.Positions:
                    if (V(pos.x, pos.y, 0) - tag).Length < 1.0:
                        self.assertGreater(pos.z, -3.01)
        finally:
            FreeCAD.closeDocument(doc.Name)

    def test_pointed_tag_centred_on_a_joint_of_the_profile_is_cut(self):  # GH-34119
        import Path.Dressup.Tags as PathDressupTags
        import Path.Main.Job as PathJob
        import Path.Op.Custom as PathCustom

        doc = FreeCAD.newDocument("TagOnJoint")
        try:
            box = doc.addObject("Part::Box", "Box")
            doc.recompute()
            job = PathJob.Create("Job", [box], None)
            V = FreeCAD.Vector
            # the reporter's values: 5 mm end mill, 1.2 mm step down to -19.05, tag 5.08 wide, 45 deg
            for bend in (0.0, 8.8):
                op = PathCustom.Create("Op", parentJob=job)
                op.ToolController.Tool.Diameter = 5.0
                gcode = ["G0 X0 Y0 Z5"]
                for z in (-14.4, -15.6, -16.8, -18.0, -19.05):
                    gcode += ["G1 Z%f F100" % z, "G1 X50 Y0", "G1 X100 Y%f" % bend]
                    gcode += ["G1 X100 Y60", "G1 X0 Y60", "G1 X0 Y0"]
                op.Gcode = gcode
                doc.recompute()
                dressup = PathDressupTags.Create(op)
                dressup.Angle, dressup.Width, dressup.Height, dressup.Radius = (
                    45,
                    5.08,
                    9.398,
                    17.78,
                )
                dressup.Positions = [V(50, 0, 0)]
                dressup.Disabled = []
                doc.recompute()
                self.assertEqual(list(dressup.Disabled), [])
                self.assertEqual(len(dressup.Proxy.mappers), 5)
                lowest = min(
                    cmd.Parameters["Z"]
                    for cmd in dressup.Path.Commands
                    if cmd.Name == "G1"
                    and abs(cmd.Parameters.get("X", 0) - 50) < 1e-6
                    and abs(cmd.Parameters.get("Y", 1)) < 1e-6
                )
                # every pass climbs to the tip of the tag instead of cutting through it
                self.assertGreater(lowest, -14.1)
        finally:
            FreeCAD.closeDocument(doc.Name)

    def test_failed_asset_migration_is_offered_again(self):  # PIT-P0954
        from Path.Tool.migration import migration

        migrator = migration.CAMAssetMigrator()
        migrator.pref_group_path = "User parameter:BaseApp/Preferences/Mod/CAM/MigrationTest"
        group = FreeCAD.ParamGet(migrator.pref_group_path)
        major = int(FreeCAD.ConfigGet("BuildVersionMajor"))
        minor = int(FreeCAD.ConfigGet("BuildVersionMinor"))
        current = FreeCAD.ApplicationDirectories.versionStringForPath(major, minor)
        try:
            group.SetString("OfferedToMigrateCAMAssets", "v0-9," + current)
            self.assertTrue(migrator.has_migration_been_offered())
            app = mock.MagicMock(wraps=FreeCAD)
            app.GuiUp = False
            app.ApplicationDirectories = SimpleNamespace(
                migrateAllPaths=mock.Mock(side_effect=OSError("disk full")),
                versionStringForPath=FreeCAD.ApplicationDirectories.versionStringForPath,
            )
            with mock.patch.object(migration, "FreeCAD", app):
                migrator._migrate_assets("/nowhere")
            self.assertFalse(migrator.has_migration_been_offered())
            self.assertEqual(group.GetString("OfferedToMigrateCAMAssets", ""), "v0-9")
        finally:
            group.RemString("OfferedToMigrateCAMAssets")

    def test_from_shapes_rebases_a_reversed_edge_whose_vertex_is_off_its_curve(self):  # GH-33344
        V = FreeCAD.Vector
        a, b, c, d = V(-17, -12, 0), V(17, -12, 0), V(17, 12, 0), V(-17, 12, 0)
        # the right edge runs c->b' and is reversed in the wire; b' is 2e-4 off the shared vertex
        edges = [Part.makeLine(a, b), Part.makeLine(c, b + V(2e-4, 0, 0))]
        edges += [Part.makeLine(c, d), Part.makeLine(d, a)]
        for e in edges:
            e.fixTolerance(1e-3)
        wire = Part.Wire(edges)
        self.assertEqual(wire.OrderedEdges[1].Orientation, "Reversed")
        corners = {(-17.0, -12.0), (17.0, -12.0), (17.0, 12.0), (-17.0, 12.0)}
        for orientation, second in ((1, (17.0, -12.0)), (2, (17.0, 12.0))):
            with self.subTest(orientation=orientation):
                path, _ = Path.fromShapes(
                    shapes=[wire],
                    start=V(20, 5, 0),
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
                self.assertEqual(points[0], (17.0, 5.0))
                self.assertEqual(points[1], second)
                self.assertTrue(corners <= set(points))
                self.assertEqual(points[0], points[-1])

    def test_variable_arc_plane_switches_back_to_g17(self):  # PIT-P0878
        V = FreeCAD.Vector
        arcs = [
            Part.Arc(V(0, 0, 0), V(5, 0, 5), V(10, 0, 0)),
            Part.Arc(V(10, 0, 0), V(15, 5, 0), V(20, 0, 0)),
            Part.Arc(V(20, 0, 0), V(25, 0, 5), V(30, 0, 0)),
        ]
        wire = Part.Wire([a.toShape() for a in arcs])
        path, _ = Path.fromShapes(shapes=[wire], start=V(-1, 0, 0), arc_plane=5, return_end=True)
        plane, planes = None, []
        for c in path.Commands:
            if c.Name in ("G17", "G18", "G19"):
                plane = c.Name
            elif c.Name in ("G2", "G3"):
                planes.append(plane)
        self.assertEqual(planes, ["G18", "G17", "G18"])

    def test_cleared_area_keeps_a_pass_just_outside_the_box(self):  # PIT-P0877
        path = Path.Path(
            [
                Path.Command("G0", {"X": 12, "Y": 0, "Z": 5}),
                Path.Command("G1", {"Z": 0}),
                Path.Command("G1", {"Y": 10}),
            ]
        )
        # the 6 mm tool 2 mm outside the box still clears its edge: the box is enlarged by the radius
        cleared = path.getClearedArea(6, 1, FreeCAD.BoundBox(0, 0, -1, 10, 10, 1)).getShape()
        self.assertFalse(cleared.isNull())
        self.assertLess(cleared.BoundBox.XMin, 10)

    def test_volume_simulator_cuts_with_two_digit_g_words(self):  # PIT-P1032
        import PathSimulator

        def cut(name):
            sim = PathSimulator.PathSim()
            sim.BeginSimulation(Part.makeBox(40, 20, 10), 0.5)
            sim.SetToolShape(Part.makeCylinder(3, 20), 0.5)
            pos = sim.ApplyCommand(
                FreeCAD.Placement(FreeCAD.Vector(5, 10, 5), FreeCAD.Rotation()),
                Path.Command("G1", {"X": 5, "Y": 10, "Z": 5}),
            )
            sim.ApplyCommand(pos, Path.Command(name, {"X": 35, "Y": 10, "Z": 5}))
            return sim.GetResultMesh()[0].Volume

        uncut = cut("G4")
        self.assertLess(cut("G01"), uncut - 100)  # a 6 x 30 x 5 slot
        self.assertAlmostEqual(cut("G01"), cut("G1"), places=3)
        self.assertAlmostEqual(cut("G00"), cut("G0"), places=3)

    def test_volume_simulator_without_stock_does_not_cut(self):  # PIT-P1032
        import PathSimulator

        sim = PathSimulator.PathSim()
        sim.SetToolShape(Part.makeCylinder(3, 20), 0.5)
        pos = sim.ApplyCommand(FreeCAD.Placement(), Path.Command("G1", {"X": 10, "Z": 0}))
        self.assertAlmostEqual(pos.Base.x, 10.0)

    def test_surface_skips_a_selected_face_outside_the_job_model(self):  # GH-27950
        from Path.Op import SurfaceSupport

        model = SimpleNamespace(Label="Model", Shape=Part.makeBox(10, 10, 10))
        other = SimpleNamespace(Label="Other", Shape=Part.makeBox(5, 5, 5))
        job = SimpleNamespace(Model=SimpleNamespace(Group=[model]))
        op = SimpleNamespace(Base=[(other, ("Face6",)), (model, ("Face6",))], AvoidLastX_Faces=0)
        psf = SurfaceSupport.ProcessSelectedFaces(job, op)
        psf.modelSTLs = [False]
        faces, voids = [False], [False]
        has_face, has_void = psf._identifyFacesAndVoids(faces, voids)
        self.assertTrue(has_face)
        self.assertFalse(has_void)
        self.assertEqual([idx for _, idx in faces[0]], [5])

    def test_text_is_translated_before_it_is_formatted(self):  # GH-33385
        """translate() must get the literal text: formatted text is never found in a catalogue"""
        import ast
        import glob
        import os

        def literal(node):
            if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
                return literal(node.left) and literal(node.right)
            return isinstance(node, ast.Constant)

        found = []
        folder = os.path.dirname(os.path.abspath(os.path.dirname(__file__)))
        for path in glob.glob(os.path.join(folder, "**", "*.py"), recursive=True):
            with open(path, encoding="utf8") as source:
                tree = ast.parse(source.read())
            for node in ast.walk(tree):
                name = getattr(getattr(node, "func", None), "id", None) or getattr(
                    getattr(node, "func", None), "attr", None
                )
                if name not in ("translate", "QT_TRANSLATE_NOOP") or len(node.args) < 2:
                    continue
                text = node.args[1]
                formatted = isinstance(text, (ast.JoinedStr, ast.BinOp)) and not literal(text)
                if isinstance(text, ast.Call) and getattr(text.func, "attr", "") == "format":
                    formatted = True
                if formatted:
                    found.append("%s:%d" % (os.path.relpath(path, folder), node.lineno))
        self.assertEqual(found, [])

    def test_adaptive_rapid_warning_follows_the_command(self):  # PIT-P1004
        from Path.Post import UtilsArguments, UtilsParse

        values = {}
        UtilsArguments.init_shared_values(values)
        values["OUTPUT_ADAPTIVE"] = True
        values["OUTPUT_LINE_NUMBERS"] = False
        op = SimpleNamespace(
            Name="Adaptive001",
            Label="Adaptive",
            ToolController=SimpleNamespace(HorizRapid=0, VertRapid=0),
            Path=Path.Path([Path.Command("G0 X1 Y2"), Path.Command("G0 X3 Y2")]),
        )
        for modal in (False, True):
            with self.subTest(modal=modal):
                values["MODAL"] = modal
                gcode = []
                UtilsParse.parse_a_path(values, gcode, op)
                for line in gcode:
                    self.assertFalse(line.lstrip().startswith("("), line)
                self.assertTrue(gcode[0].startswith("G0 X1.000 Y2.000"), gcode)
                self.assertTrue(gcode[0].endswith("(Tool Controller Rapid Values are unset)"))
