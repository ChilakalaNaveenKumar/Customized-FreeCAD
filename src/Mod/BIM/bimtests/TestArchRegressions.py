# SPDX-License-Identifier: LGPL-2.1-or-later
# SPDX-FileCopyrightText: 2026 FreeCAD Project Association
# SPDX-FileNotice: Part of the FreeCAD project.

"""Regression tests for small BIM bugs found by code review."""

import os
import tempfile
import threading

import Arch
import ArchWindow
import Draft
import FreeCAD as App

from bimtests import TestArchBase


class TestArchRegressions(TestArchBase.TestArchBase):

    def test_sketch_properties_survive_dumps_loads(self):
        """The ArchSketch state of walls, structures and stairs is not shifted on reload."""
        line = Draft.make_line(App.Vector(0, 0, 0), App.Vector(2000, 0, 0))
        objects = (Arch.makeWall(line), Arch.makeStructure(length=300, width=300, height=1000))
        objects += (Arch.makeStairs(),)
        for obj in objects:
            with self.subTest(obj=obj.Name):
                proxy = obj.Proxy
                proxy.ArchSkPropSetPickedUuid = "uuid-1"
                proxy.ArchSkPropSetListPrev = ["a", "b"]
                state = proxy.dumps()
                proxy.ArchSkPropSetPickedUuid = None
                proxy.ArchSkPropSetListPrev = []
                proxy.loads(state)
                self.assertEqual(proxy.ArchSkPropSetPickedUuid, "uuid-1")
                self.assertEqual(proxy.ArchSkPropSetListPrev, ["a", "b"])

    def test_old_format_state_is_still_read(self):
        """A state written before the dumps/loads merge has two items."""
        obj = Arch.makeStructure(length=300, width=300, height=1000)
        obj.Proxy.loads(("uuid-2", ["c"]))
        self.assertEqual(obj.Proxy.ArchSkPropSetPickedUuid, "uuid-2")
        self.assertEqual(obj.Proxy.ArchSkPropSetListPrev, ["c"])

    def test_ifc_recycler_keeps_negative_values_and_alpha(self):
        """Negative property values are not zeroed and styles differ by alpha."""
        import ifcopenshell
        from importers import exportIFCHelper

        ifcfile = ifcopenshell.file(schema="IFC4")
        recycler = exportIFCHelper.recycler(ifcfile, template=False)
        single = recycler.createIfcPropertySingleValue("Offset", "IfcReal", -5.0)
        self.assertEqual(single.NominalValue.wrappedValue, -5.0)
        tiny = recycler.createIfcPropertySingleValue("Tiny", "IfcReal", 1e-12)
        self.assertEqual(tiny.NominalValue.wrappedValue, 0.0)
        opaque = recycler.createIfcSurfaceStyle("Red", 1.0, 0.0, 0.0, 1)
        clear = recycler.createIfcSurfaceStyle("Red", 1.0, 0.0, 0.0, 0.5)
        self.assertNotEqual(opaque.id(), clear.id())

    def test_webgl_export_of_a_link_to_a_part_ends(self):
        """A link to an App::Part used to be drilled into forever."""
        from importers import importWebGL

        part = self.document.addObject("App::Part", "Part")
        part.addObject(self.document.addObject("Part::Box", "Box"))
        link = self.document.addObject("App::Link", "Link")
        link.LinkedObject = part
        self.document.recompute()
        result = {}

        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "out.html")

            def run():
                result["ok"] = importWebGL.export([link], path)

            thread = threading.Thread(target=run, daemon=True)
            thread.start()
            thread.join(20)
            self.assertFalse(thread.is_alive(), "export did not finish")
            self.assertTrue(result.get("ok"))
            self.assertTrue(os.path.isfile(path))

    def test_ifc_helper_2d_curves(self):
        """2D points, composite curves and several curve sets are all read."""
        import ifcopenshell
        from importers import importIFCHelper

        f = ifcopenshell.file(schema="IFC4")
        self.assertEqual(
            tuple(importIFCHelper.getVector(f.createIfcCartesianPoint((1.0, 2.0)))), (1, 2, 0)
        )
        self.assertEqual(
            tuple(importIFCHelper.getVector(f.createIfcDirection((0.0, 1.0)))), (0, 1, 0)
        )

        def point(x, y):
            return f.createIfcCartesianPoint((x, y))

        line = f.createIfcPolyline([point(0.0, 0.0), point(1.0, 0.0)])
        circle = f.createIfcCircle(
            f.createIfcAxis2Placement2D(point(0.0, 0.0), f.createIfcDirection((1.0, 0.0))), 5.0
        )
        arc = f.createIfcTrimmedCurve(
            circle,
            [f.create_entity("IfcParameterValue", 0.0)],
            [f.create_entity("IfcParameterValue", 90.0)],
            True,
            "PARAMETER",
        )
        composite = f.createIfcCompositeCurve(
            [
                f.createIfcCompositeCurveSegment("CONTINUOUS", True, line),
                f.createIfcCompositeCurveSegment("CONTINUOUS", True, arc),
            ],
            False,
        )
        other = f.createIfcPolyline([point(0.0, 5.0), point(1.0, 5.0)])
        items = [
            f.createIfcGeometricCurveSet([composite]),
            f.createIfcGeometricCurveSet([other]),
        ]
        rep = f.createIfcShapeRepresentation(None, "Annotation", "Curve2D", items)
        self.assertEqual(len(importIFCHelper.get2DShape(rep)), 3)

    def test_truss_with_normal_parallel_to_the_base(self):
        """A normal along the base edge leaves the truss empty instead of failing."""
        line = Draft.make_line(App.Vector(0, 0, 0), App.Vector(4000, 0, 0))
        truss = Arch.makeTruss(line)
        truss.Normal = App.Vector(1, 0, 0)
        self.document.recompute()
        self.assertTrue(truss.isValid())
        truss.SlantType = "Double"
        self.document.recompute()
        self.assertTrue(truss.isValid())

    def test_axis_letter_numbering_after_z(self):
        """The 27th axis is AA, not BA."""
        import types
        import ArchAxis

        vobj = types.SimpleNamespace(Object=types.SimpleNamespace(), NumberingStyle="A,B,C")
        self.assertEqual(ArchAxis._get_axis_number(vobj, 25), "Z")
        self.assertEqual(ArchAxis._get_axis_number(vobj, 26), "AA")
        self.assertEqual(ArchAxis._get_axis_number(vobj, 27), "AB")
        vobj.NumberingStyle = "a,b,c"
        self.assertEqual(ArchAxis._get_axis_number(vobj, 52), "ba")

    def test_grid_auto_sizes_have_no_empty_last_row(self):
        """An automatic size that divides the grid exactly adds no zero-size row."""
        grid = Arch.makeGrid()
        grid.Width = 3000
        grid.Height = 2000
        grid.AutoWidth = 1000
        grid.AutoHeight = 1000
        rows, columns, _spans = grid.Proxy.getSizes(grid)
        self.assertEqual(rows, [1000, 1000])
        self.assertEqual(columns, [1000, 1000, 1000])
        grid.AutoWidth = 1250
        _rows, columns, _spans = grid.Proxy.getSizes(grid)
        self.assertEqual(columns, [1250, 1250, 500])

    def test_native_ifc_psets_with_enumerated_values(self):
        """Properties without a NominalValue do not break reading the psets."""
        import ifcopenshell
        from nativeifc import ifc_psets

        f = ifcopenshell.file(schema="IFC4")
        wall = f.createIfcWall(ifcopenshell.guid.new(), None, "Wall")
        enum = f.createIfcPropertyEnumeratedValue(
            "Kind", None, [f.create_entity("IfcLabel", "A")], None
        )
        single = f.createIfcPropertySingleValue(
            "Name", None, f.create_entity("IfcLabel", "x"), None
        )
        empty = f.createIfcPropertySingleValue("Empty", None, None, None)
        pset = f.createIfcPropertySet(
            ifcopenshell.guid.new(), None, "Pset_Test", None, [enum, single, empty]
        )
        f.createIfcRelDefinesByProperties(ifcopenshell.guid.new(), None, None, None, [wall], pset)
        result = ifc_psets.get_psets(wall)
        self.assertEqual(sorted(result["Pset_Test"]), ["Kind", "Name"])
        self.assertIn("A", result["Pset_Test"]["Kind"])

    def test_export_helpers(self):
        """The IFC export helpers handle a property without a type and plain Part objects."""
        from importers import exportIFC

        result = exportIFC.getPropertyData("Key;;Pset", "no-separator", {"DEBUG": False})
        self.assertEqual(result, ("Pset", "Key", None, None))
        cylinder = self.document.addObject("Part::Cylinder", "Cylinder")
        self.assertEqual(exportIFC.getIfcTypeFromObj(cylinder), "IfcBuildingElementProxy")

    def test_multicore_importer_stores_properties(self):
        """The properties of an IFC product are stored on the object."""
        import ifcopenshell
        from importers import importIFCmulticore

        f = ifcopenshell.file(schema="IFC4")
        wall = f.createIfcWall(ifcopenshell.guid.new(), None, "Wall")
        pset = f.createIfcPropertySet(
            ifcopenshell.guid.new(),
            None,
            "Pset_Test",
            None,
            [f.createIfcPropertySingleValue("Name", None, f.create_entity("IfcLabel", "x"), None)],
        )
        f.createIfcRelDefinesByProperties(ifcopenshell.guid.new(), None, None, None, [wall], pset)
        obj = Arch.makeWall()
        importIFCmulticore.setProperties(obj, wall)
        self.assertEqual(obj.IfcProperties["Name;;Pset_Test"], "IfcLabel;;x")

    def test_sweethome3d_helpers(self):
        """Colours keep their leading zeros."""
        from importers import importSH3DHelper

        self.assertEqual(importSH3DHelper.color_fc2sh(0x00FF0080), "8000ff00")

    def test_webgl_export_of_a_box(self):
        """A box is tessellated and written together with a camera."""
        from importers import importWebGL

        box = self.document.addObject("Part::Box", "Box")
        box.Label = "TheBox"
        self.document.recompute()
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "box.html")
            self.assertTrue(importWebGL.export([box], path, colors={"TheBox": (1.0, 0.0, 0.0)}))
            with open(path, encoding="utf-8") as f:
                content = f.read()
        self.assertIn("TheBox", content)
        self.assertIn("#ff0000", content.lower())
        self.assertIn("Perspective", content)

    def test_remove_components_without_a_view(self):
        """Removing an addition from its host works without a GUI."""
        line = Draft.make_line(App.Vector(0, 0, 0), App.Vector(2000, 0, 0))
        wall = Arch.makeWall(line, height=2500)
        box = self.document.addObject("Part::Box", "Box")
        Arch.addComponents(box, wall)
        self.document.recompute()
        self.assertIn(box, wall.Additions)
        Arch.removeComponents(box)
        self.document.recompute()
        self.assertNotIn(box, wall.Additions)

    def test_native_ifc_locked_document_is_flagged_modified(self):
        """An IFC change in a locked document marks the document as modified."""
        from nativeifc import ifc_tools

        ifc_tools.convert_document(self.document, None, 1, 0)
        ifcfile = self.document.Proxy.ifcfile
        self.document.Modified = False
        self.assertEqual(ifc_tools.get_project(ifcfile), self.document)
        ifc_tools.api_run("root.create_entity", ifcfile, ifc_class="IfcWall")
        self.assertTrue(self.document.Modified)

    def test_native_ifc_regrouping_an_element(self):
        """Moving an element from one IFC group to another works."""
        import ifcopenshell
        import ifcopenshell.api
        from nativeifc import ifc_tools

        ifcfile = ifcopenshell.api.run("project.create_file", version="IFC4")
        wall = ifcopenshell.api.run("root.create_entity", ifcfile, ifc_class="IfcWall")
        group1 = ifcopenshell.api.run("group.add_group", ifcfile, name="One")
        group2 = ifcopenshell.api.run("group.add_group", ifcfile, name="Two")
        ifcopenshell.api.run("group.assign_group", ifcfile, products=[wall], group=group1)
        ifc_tools.create_relationship(None, None, group2, wall, ifcfile)
        groups = [a.RelatingGroup for a in wall.HasAssignments if a.RelatedObjects]
        self.assertEqual(groups, [group2])

    def test_make_roof_uses_the_given_face(self):
        """The roof is built on the face selected with facenr."""
        import Part

        triangle = Part.Face(
            Part.makePolygon(
                [App.Vector(0, 0, 0), App.Vector(1000, 0, 0), App.Vector(0, 1000, 0)]
                + [App.Vector(0, 0, 0)]
            )
        )
        square = Part.Face(
            Part.makePolygon(
                [
                    App.Vector(3000 + x, y, 0)
                    for x, y in ((0, 0), (1000, 0), (1000, 1000), (0, 1000))
                ]
                + [App.Vector(3000, 0, 0)]
            )
        )
        base = self.document.addObject("Part::Feature", "Base")
        base.Shape = Part.makeCompound([triangle, square])
        roof = Arch.makeRoof(base, facenr=2)
        self.assertEqual(len(roof.Angles), 4)
        roof = Arch.makeRoof(base, facenr=1)
        self.assertEqual(len(roof.Angles), 3)

    def test_fence_section_face_numbers_survive_dumps_loads(self):
        """The cached section face numbers are restored from the saved state."""
        import json

        section = Draft.make_rectangle(100, 10)
        post = Draft.make_rectangle(10, 10)
        path = Draft.make_line(App.Vector(0, 0, 0), App.Vector(1000, 0, 0))
        fence = Arch.makeFence(section, post, path)
        self.document.recompute()
        proxy = fence.Proxy
        proxy.sectionFaceNumbers = [3, 4]
        # the state goes through JSON when the file is saved
        state = json.loads(json.dumps(proxy.dumps()))
        del proxy.sectionFaceNumbers
        proxy.loads(state)
        self.assertEqual(proxy.sectionFaceNumbers, [3, 4])
        del proxy.sectionFaceNumbers
        proxy.loads([5, 6])
        self.assertEqual(proxy.sectionFaceNumbers, [5, 6])

    def test_nester_reports_missing_index(self):
        """Asking for placements before running does not raise."""
        import ArchNesting

        self.assertIsNone(ArchNesting.Nester().getPlacements())

    def test_ifc_export_of_a_site_that_is_not_an_arch_site(self):
        """An object with IfcType Site but no site properties still exports."""
        import ifcopenshell
        from importers import exportIFC

        obj = Arch.makeStructure(length=300, width=300, height=1000)
        obj.IfcType = "Site"
        ifcfile = ifcopenshell.file(schema="IFC4")
        preferences = {"SCHEMA": "IFC4", "SCALE_FACTOR": 0.001}
        product = exportIFC.createProduct(
            ifcfile, obj, "IfcSite", ifcopenshell.guid.new(), None, "S", "", None, None, preferences
        )
        self.assertTrue(product.is_a("IfcSite"))

    def test_obj_export_skips_objects_without_geometry(self):
        """An object without shape or mesh does not repeat the data of the previous object."""
        from importers import importOBJ

        box = self.document.addObject("Part::Box", "Box")
        plain = self.document.addObject("App::FeaturePython", "Plain")
        self.document.recompute()
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "out.obj")
            importOBJ.export([box, plain], path)
            with open(path, encoding="utf-8") as f:
                lines = f.read().splitlines()
        self.assertEqual([line for line in lines if line.startswith("o ")], ["o Box"])

    def test_rebar_custom_spacing_ignores_the_host_rotation(self):
        """Custom-spaced bars have the same orientation as evenly spaced ones."""
        host = Arch.makeStructure(length=3000, width=200, height=400)
        host.Placement = App.Placement(App.Vector(0, 0, 0), App.Rotation(App.Vector(0, 0, 1), 90))
        self.document.recompute()
        rot = host.Placement.Rotation
        p1 = host.Placement.multVec(App.Vector(30, -70, -150))
        p2 = host.Placement.multVec(App.Vector(30, 70, -150))
        line = Draft.make_wire([p1, p2])
        self.document.recompute()

        def first_bar(custom):
            rebar = Arch.makeRebar(host, line, 12, 4, 30)
            rebar.Direction = rot.multVec(App.Vector(1, 0, 0))
            rebar.CustomSpacing = custom
            self.document.recompute()
            box = rebar.Shape.Solids[0].BoundBox
            return round(box.XLength), round(box.YLength), round(box.Center.x, 1)

        self.assertEqual(first_bar("4@980")[:2], first_bar("")[:2])

    def test_dice3ds_runs_on_python3(self):
        """The 3DS reader registers its chunk types and the normal helpers run."""
        import struct
        import numpy
        from Dice3DS import dom3ds, util

        self.assertTrue(dom3ds.ChunkMetaclass.chunk_taghash)
        data = struct.pack("<HIHII", 0x4D4D, 16, 0x0002, 10, 3)
        dom = dom3ds.read_3ds_mem(data)
        self.assertEqual(dom.version.number, 3)
        points = numpy.array([[0, 0, 0], [1, 0, 0], [0, 1, 0]], numpy.float32)
        faces = numpy.array([[0, 1, 2]], numpy.uint16)
        smoothing = numpy.array([1], numpy.uint32)
        normals = util.calculate_normals_by_cross_product(points, faces, smoothing)
        self.assertEqual(len(normals), 2)

    def test_ifc_export_uses_the_chosen_schema(self):
        """The IFC version saved in the preferences is used for the export."""
        from importers import exportIFC

        params = App.ParamGet("User parameter:BaseApp/Preferences/Mod/BIM")
        old = params.GetString("DefaultIfcExportVersion", "")
        try:
            params.SetString("DefaultIfcExportVersion", "IFC2X3")
            self.assertEqual(exportIFC.getPreferences()["SCHEMA"], "IFC2X3")
        finally:
            if old:
                params.SetString("DefaultIfcExportVersion", old)
            else:
                params.RemString("DefaultIfcExportVersion")

    def test_structural_export_connects_the_first_member(self):
        """Two members meeting in a node are both connected to it."""
        import ifcopenshell
        from importers import exportIFC

        beam1 = Arch.makeStructure(length=300, width=300, height=1000)
        beam1.Nodes = [App.Vector(0, 0, 0), App.Vector(1000, 0, 0)]
        beam2 = Arch.makeStructure(length=300, width=300, height=1000)
        beam2.Nodes = [App.Vector(1000, 0, 0), App.Vector(1000, 1000, 0)]
        self.document.recompute()
        preferences = exportIFC.getPreferences()
        preferences["EXPORT_MODEL"] = "struct"
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "struct.ifc")
            exportIFC.export([beam1, beam2], path, preferences=preferences)
            ifcfile = ifcopenshell.open(path)
        node_relations = [
            rel
            for rel in ifcfile.by_type("IfcRelConnectsStructuralMember")
            if rel.RelatedStructuralConnection.is_a("IfcStructuralPointConnection")
        ]
        members = {rel.RelatingStructuralMember.id() for rel in node_relations}
        self.assertEqual(len(members), 2)

    def test_native_ifc_shape_cache_is_used(self):
        """A shape generated once is taken from the cache the second time."""
        import ifcopenshell.api
        from unittest import mock
        from nativeifc import ifc_generator, ifc_tools

        ifc_tools.convert_document(self.document, None, 1, 0)
        ifcfile = self.document.Proxy.ifcfile
        context = ifcfile.by_type("IfcGeometricRepresentationSubContext")[0]
        wall = ifcopenshell.api.run("root.create_entity", ifcfile, ifc_class="IfcWall")
        rep = ifcopenshell.api.run(
            "geometry.add_wall_representation",
            ifcfile,
            context=context,
            length=5,
            height=3,
            thickness=0.2,
        )
        ifcopenshell.api.run(
            "geometry.assign_representation", ifcfile, product=wall, representation=rep
        )
        shape, colors = ifc_generator.generate_shape(ifcfile, [wall])
        with mock.patch.object(ifc_generator, "get_geom_iterator", side_effect=RuntimeError):
            cached_shape, cached_colors = ifc_generator.generate_shape(ifcfile, [wall], cached=True)
        self.assertAlmostEqual(cached_shape.Volume, shape.Volume)
        self.assertEqual(len(cached_colors), len(colors))

    def test_ifc_spreadsheet_of_an_object(self):
        """The IFC spreadsheet is made for the given object, not for the last object."""
        import ArchCommands

        wall = Arch.makeWall(None, length=2000, width=200, height=2500)
        wall.IfcProperties = {"Reference;;Pset_WallCommon": "IfcIdentifier;;W1"}
        self.document.addObject("Part::Box", "Box")
        sheet = ArchCommands.makeIfcSpreadsheet(wall)
        self.assertIsNotNone(sheet)
        self.assertEqual(sheet.get("B2"), "Reference")
        self.assertEqual(sheet.get("A2"), "Pset_WallCommon")
        self.assertEqual(sheet.get("D2"), "W1")

    def test_offline_rendering_utils_color_file_and_property_count(self):
        """Colour files hold any number of colours and the property count is right."""
        import struct
        import OfflineRenderingUtils

        colors = [(0.1, 0.2, 0.3)] * 300
        path = OfflineRenderingUtils.saveDiffuseColor(colors)
        try:
            with open(path, "rb") as f:
                data = f.read()
        finally:
            os.remove(path)
        self.assertEqual(struct.unpack("<I", data[:4])[0], 300)
        self.assertEqual(len(data), 4 + 300 * 4)

        box = self.document.addObject("Part::Box", "Box")
        guifiles = OfflineRenderingUtils.buildGuiDocumentFromColors(
            self.document, {box.Name: (1.0, 0.0, 0.0)}
        )
        try:
            with open(guifiles[0], encoding="utf-8") as f:
                text = f.read()
        finally:
            for guifile in guifiles:
                os.remove(guifile)
        self.assertEqual(text.count("<Property "), 2)
        self.assertIn('Properties Count="2"', text)

    def test_space_remove_subobjects_accepts_tuples(self):
        """Boundaries can be removed with objects, (object, subelement) tuples or lists."""
        box = self.document.addObject("Part::Box", "Box")
        box2 = self.document.addObject("Part::Box", "Box2")
        self.document.recompute()
        space = Arch.makeSpace()
        space.Boundaries = [(box, "Face1"), (box2, "Face2")]
        space.Proxy.removeSubobjects(space, [(box, "Face1")])
        self.assertEqual([b[0] for b in space.Boundaries], [box2])
        space.Proxy.removeSubobjects(space, [box2])
        self.assertEqual(space.Boundaries, [])

    def test_roof_default_run_of_a_non_planar_wire(self):
        """A wire that does not lie in a plane gives the half diagonal as run."""
        import Part
        import ArchRoof

        wire = Part.makePolygon(
            [
                App.Vector(0, 0, 0),
                App.Vector(1000, 0, 0),
                App.Vector(1000, 1000, 500),
                App.Vector(0, 1000, 0),
                App.Vector(0, 0, 0),
            ]
        )
        self.assertAlmostEqual(ArchRoof.default_run(wire), wire.BoundBox.DiagonalLength / 2)

    def test_fence_without_a_path_recomputes(self):
        """A fence whose path is not set stays valid."""
        fence = Arch.makeFence(None, None, None)
        self.document.recompute()
        self.assertTrue(fence.isValid())

    def test_roof_find_inters_finite_edges(self):
        """Finite intersection tests of two edges work (isPtOnEdge was undefined)."""
        import Part
        import ArchRoof

        edge1 = Part.makeLine(App.Vector(0, 0, 0), App.Vector(10, 0, 0))
        edge2 = Part.makeLine(App.Vector(5, -5, 0), App.Vector(5, 5, 0))
        edge3 = Part.makeLine(App.Vector(20, -5, 0), App.Vector(20, 5, 0))
        found = ArchRoof.find_inters(edge1, edge2, infinite1=False, infinite2=False)
        self.assertEqual(len(found), 1)
        self.assertAlmostEqual(found[0].x, 5)
        self.assertEqual(ArchRoof.find_inters(edge1, edge3, infinite1=False, infinite2=False), [])

    def test_fence_path_from_loose_edges(self):
        """A path made of loose edges is turned into a wire."""
        import types
        import Part
        import ArchFence

        path = self.document.addObject("Part::Feature", "Path")
        path.Shape = Part.makeCompound([Part.makeLine(App.Vector(0, 0, 0), App.Vector(1000, 0, 0))])
        self.assertFalse(path.Shape.Wires)
        fence = types.SimpleNamespace(Path=path)
        wire = ArchFence._Fence.calculatePathWire(None, fence)
        self.assertEqual(wire.ShapeType, "Wire")

    def test_make_face_needs_three_vertices(self):
        """A wire with fewer than three vertices is reported with a clear error."""
        import Part
        import ArchCommands

        wire = Part.Wire(Part.makeLine(App.Vector(0, 0, 0), App.Vector(1, 0, 0)))
        with self.assertRaises(ValueError):
            ArchCommands.makeFace(wire)
        with self.assertRaises(ValueError):
            ArchCommands.makeFace([wire])

    def test_view_provider_is_restored_for_headless_files(self):
        """A component without view provider gets its own class attached when the GUI is up."""
        import types
        from unittest import mock

        import ArchComponent
        import ArchWall

        calls = []

        def init(self, vobj):
            calls.append(vobj)

        fake = type("FakeViewProvider", (ArchComponent.ViewProviderComponent,), {"__init__": init})
        wall = Arch.makeWall(None, length=2000, width=200, height=2500)
        obj = types.SimpleNamespace(ViewObject=types.SimpleNamespace(Proxy=None))
        with mock.patch.object(ArchWall, "_ViewProviderWall", fake):
            with mock.patch.object(App, "GuiUp", False):
                wall.Proxy.restoreViewProvider(obj)
            self.assertEqual(calls, [])
            with mock.patch.object(App, "GuiUp", True):
                wall.Proxy.restoreViewProvider(obj)
                self.assertEqual(calls, [obj.ViewObject])
                obj.ViewObject.Proxy = object()
                wall.Proxy.restoreViewProvider(obj)
                self.assertEqual(len(calls), 1)

    def test_site_compass_uses_its_position(self):
        """The compass is placed at the CompassPosition, z included, not 1000 above the site."""
        import types
        from unittest import mock

        import ArchSite

        site = Arch.makeSite()
        site.Placement.Base = App.Vector(0, 0, 5000)
        calls = []
        provider = types.SimpleNamespace(compass=mock.Mock(locate=lambda *a: calls.append(a)))
        vobj = types.SimpleNamespace(Object=site, CompassPosition=App.Vector(1, 2, 3))
        ArchSite._ViewProviderSite.updateCompassLocation(provider, vobj)
        self.assertEqual(calls, [(1, 2, 3)])

    def test_ifc_round_trip_with_the_default_importer(self):
        """A wall exported to IFC comes back through the default (multicore) importer."""
        from importers import exportIFC, importIFC

        line = Draft.make_line(App.Vector(0, 0, 0), App.Vector(5000, 0, 0))
        wall = Arch.makeWall(line, width=200, height=2500)
        self.document.recompute()
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "wall.ifc")
            exportIFC.export([wall], path)
            newdoc = App.newDocument("RoundTripBack")
            try:
                importIFC.insert(path, newdoc.Name)
                newdoc.recompute()
                shapes = [
                    o
                    for o in newdoc.Objects
                    if hasattr(o, "Shape") and not o.Shape.isNull() and o.Shape.Volume > 0
                ]
                self.assertTrue(shapes)
                self.assertAlmostEqual(shapes[0].Shape.Volume, 200 * 2500 * 5000, delta=1e3)
            finally:
                App.closeDocument(newdoc.Name)

    def test_native_ifc_edit_type_in_ifc2x3(self):
        """Assigning a type to an IFC2X3 element does not fail on the missing IsTypedBy inverse."""
        from nativeifc import ifc_tools, ifc_types

        proj = ifc_tools.create_document(self.document, silent=True)
        proj.Proxy.silent = True
        proj.Schema = "IFC2X3"
        self.document.recompute()
        site = ifc_tools.aggregate(Arch.makeSite(), proj)
        building = ifc_tools.aggregate(Arch.makeBuilding(), site)
        storey = ifc_tools.aggregate(Arch.makeFloor(), building)
        wall = ifc_tools.aggregate(Arch.makeWall(None, 200, 400, 20), storey)
        self.document.recompute()
        params = App.ParamGet("User parameter:BaseApp/Preferences/Mod/NativeIFC")
        params.SetBool("ConvertTypeAskAgain", False)
        params.SetBool("ConvertTypeKeepOriginal", True)
        try:
            ifc_types.convert_to_type(wall, keep_object=True)
            self.document.recompute()
            self.assertTrue(wall.Type)
            ifc_types.edit_type(wall)
        finally:
            params.RemBool("ConvertTypeAskAgain")
            params.RemBool("ConvertTypeKeepOriginal")

    def test_project_setup_finds_the_existing_native_project(self):
        """Project Setup reuses the IFC project of the document instead of adding a second."""
        from nativeifc import ifc_tools

        self.assertIsNone(ifc_tools.get_document_project(self.document))
        project = ifc_tools.create_document_object(self.document, silent=True)
        self.assertEqual(ifc_tools.get_document_project(self.document), project)
        self.assertEqual(
            len([o for o in self.document.Objects if getattr(o, "Class", "") == "IfcProject"]), 1
        )

    def test_door_operation_type_follows_hinge_and_opening_inversion(self):
        """Inverting the hinge or the opening of a swing door swaps left and right once."""
        door = Arch.makeWindowPreset(
            "Simple door",
            width=1000.0,
            height=2000.0,
            h1=50.0,
            h2=50.0,
            h3=0.0,
            w1=100.0,
            w2=40.0,
            o1=0.0,
            o2=50.0,
        )
        self.document.recompute()
        provider = object.__new__(ArchWindow._ViewProviderWindow)
        provider.Object = door
        door.OperationType = "SINGLE_SWING_LEFT"
        provider.invertHinge()
        self.assertEqual(door.OperationType, "SINGLE_SWING_RIGHT")
        provider.invertOpening()
        self.assertEqual(door.OperationType, "SINGLE_SWING_LEFT")
        door.OperationType = "DOUBLE_DOOR_SINGLE_SWING_OPPOSITE_RIGHT"
        provider.invertOpening()
        self.assertEqual(door.OperationType, "DOUBLE_DOOR_SINGLE_SWING_OPPOSITE_LEFT")
        door.OperationType = "SLIDING_TO_LEFT"
        provider.invertOpening()
        self.assertEqual(door.OperationType, "SLIDING_TO_LEFT")

    def test_ifc_export_of_a_scaled_link_keeps_the_color_of_its_linked_object(self):
        """A link that takes the Brep route and has no color of its own is styled like its object."""
        import ifcopenshell
        from importers import exportIFC

        box = self.document.addObject("Part::Box", "Src")
        link = self.document.addObject("App::Link", "ScaledLink")
        link.LinkedObject = box
        link.ScaleVector = App.Vector(2, 1, 1)
        link.Label = "ScaledLink"
        self.document.recompute()
        prefs = exportIFC.getPreferences()
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "link.ifc")
            exportIFC.export([box, link], path, colors={"Src": (1.0, 0.0, 0.0)}, preferences=prefs)
            ifcfile = ifcopenshell.open(path)
        colors = set()
        for product in ifcfile.by_type("IfcProduct"):
            if product.Name == "ScaledLink":
                for item in product.Representation.Representations[0].Items:
                    for styled in item.StyledByItem:
                        for entity in ifcfile.traverse(styled):
                            if entity.is_a("IfcColourRgb"):
                                colors.add(
                                    (
                                        round(entity.Red, 3),
                                        round(entity.Green, 3),
                                        round(entity.Blue, 3),
                                    )
                                )
        self.assertEqual(colors, {(1.0, 0.0, 0.0)})

    def test_constraint_bounds_survive_save_and_reload(self):
        """Measure for GH-27333: integer and float constraint bounds are stored in the file."""
        obj = self.document.addObject("App::FeaturePython", "Bounded")
        obj.addProperty("App::PropertyIntegerConstraint", "Month")
        obj.addProperty("App::PropertyFloatConstraint", "Hour")
        obj.Month = (6, 1, 12, 1)
        obj.Hour = (12.0, 0.0, 23.5, 0.5)
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "bounded.FCStd")
            self.document.saveAs(path)
            App.closeDocument(self.document.Name)
            self.document = App.openDocument(path)
        obj = self.document.getObject("Bounded")
        self.assertEqual(obj.Month, 6)
        obj.Month = 40
        obj.Hour = 99.0
        self.assertEqual(obj.Month, 12)
        self.assertAlmostEqual(obj.Hour, 23.5)
        obj.Month = -3
        self.assertEqual(obj.Month, 1)
