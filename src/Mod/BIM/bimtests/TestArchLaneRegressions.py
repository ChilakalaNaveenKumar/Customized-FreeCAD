# SPDX-License-Identifier: LGPL-2.1-or-later
# SPDX-FileCopyrightText: 2026 FreeCAD Project Association
# SPDX-FileNotice: Part of the FreeCAD project.

"""Tests for fixes in the BIM module that had no test when they were made."""

import Arch
import Draft
import FreeCAD as App
import Part

from bimtests import TestArchBase


def _square(x, size):
    pts = [App.Vector(x, 0, 0), App.Vector(x + size, 0, 0), App.Vector(x + size, 0, size)]
    pts += [App.Vector(x, 0, size), App.Vector(x, 0, 0)]
    return Part.makePolygon(pts)


class TestArchLaneRegressions(TestArchBase.TestArchBase):

    def test_window_clone_uses_the_hole_wire_of_its_original(self):  # PIT-P0370
        """A clone without its own HoleWire cuts with the wire chosen on the original."""
        base = self.document.addObject("Part::Feature", "Base")
        base.Shape = Part.Compound([_square(0, 100), _square(1000, 400), _square(2000, 200)])
        window = Arch.makeWindow(base)
        window.HoleWire = 1
        window.HoleDepth = 50
        self.document.recompute()
        clone = Draft.clone(window)
        self.document.recompute()
        volume = clone.Proxy.getSubVolume(clone)
        self.assertAlmostEqual(volume.BoundBox.XLength, 100, places=3)

    def _ifc_with_walls(self, count):
        import ifcopenshell
        import ifcopenshell.api

        f = ifcopenshell.file(schema="IFC4")
        ifcopenshell.api.run("root.create_entity", f, ifc_class="IfcProject", name="P")
        ifcopenshell.api.run("unit.assign_unit", f)
        walls = [
            ifcopenshell.api.run("root.create_entity", f, ifc_class="IfcWall", name="W%d" % i)
            for i in range(count)
        ]
        return f, walls

    def _extrusion(self, f, element, profile):
        ctx = f.createIfcGeometricRepresentationContext(None, "Model", 3, 1e-5)
        solid = f.createIfcExtrudedAreaSolid(
            profile, None, f.createIfcDirection((0.0, 0.0, 1.0)), 3000.0
        )
        rep = f.createIfcShapeRepresentation(ctx, "Body", "SweptSolid", [solid])
        element.Representation = f.createIfcProductDefinitionShape(None, None, [rep])

    def _classify(self, f, element, value):
        from unittest import mock
        from types import SimpleNamespace
        from nativeifc import ifc_classification, ifc_tools

        added = []
        real = ifc_tools.api_run

        def api_run(cmd, *args, **kwargs):
            if cmd == "classification.add_reference":
                added.append(kwargs.get("identification"))
                return None
            return real(cmd, *args, **kwargs)

        with mock.patch.object(ifc_tools, "get_ifc_element", return_value=element):
            with mock.patch.object(ifc_tools, "get_ifcfile", return_value=f):
                with mock.patch.object(ifc_tools, "api_run", side_effect=api_run):
                    ifc_classification.edit_classification(SimpleNamespace(Classification=value))
        return added

    def test_native_ifc_classification_joins_an_existing_reference(self):  # PIT-P0117
        import ifcopenshell.guid

        f, (first, second, third) = self._ifc_with_walls(3)
        # built directly: the classification API needs isodate, which is not in our environment
        system = f.createIfcClassification(Name="Uniclass")
        ref = f.createIfcClassificationReference(
            Identification="Pr_20", Name="Pr_20", ReferencedSource=system
        )
        rel = f.createIfcRelAssociatesClassification(
            ifcopenshell.guid.new(), None, None, None, [first], ref
        )
        self.assertEqual(self._classify(f, second, "Uniclass"), [])  # no code: ignored
        self.assertEqual(self._classify(f, second, "Uniclass Pr_20_76"), [])
        self.assertIn(second, rel.RelatedObjects)
        f.createIfcClassificationReference(
            Identification="Ss_25", Name="Ss_25", ReferencedSource=system
        )
        self.assertEqual(self._classify(f, third, "Uniclass Ss_25_10"), [])
        self.assertTrue(
            any(third in r.RelatedObjects for r in f.by_type("IfcRelAssociatesClassification"))
        )

    def test_native_ifc_geometry_properties_keep_3d_points_and_reload(self):  # PIT-P0118
        from unittest import mock
        from nativeifc import ifc_geometry, ifc_tools

        f, (poly_wall, beam) = self._ifc_with_walls(2)
        pts = [
            f.createIfcCartesianPoint(p)
            for p in ((0.0, 0.0, 0.0), (100.0, 0.0, 0.0), (100.0, 50.0, 0.0))
        ]
        poly = f.createIfcPolyline(pts + [pts[0]])
        self._extrusion(f, poly_wall, f.createIfcArbitraryClosedProfileDef("AREA", None, poly))
        ishape = f.createIfcIShapeProfileDef("AREA", "IPE100", None, 55.0, 100.0, 4.1, 5.7)
        self._extrusion(f, beam, ishape)
        obj = self.document.addObject("App::FeaturePython", "Native")
        beam_obj = self.document.addObject("App::FeaturePython", "NativeBeam")
        with mock.patch.object(ifc_tools, "get_ifcfile", return_value=f):
            with mock.patch.object(ifc_tools, "get_ifc_element", return_value=poly_wall):
                ifc_geometry.add_geom_properties(obj)
            with mock.patch.object(ifc_tools, "get_ifc_element", return_value=beam):
                ifc_geometry.add_geom_properties(beam_obj)
                ifc_geometry.add_geom_properties(beam_obj)  # a reload must not add them twice
        self.assertEqual(len(obj.PolylinePoints), 4)
        self.assertEqual(beam_obj.ProfileName, "IPE100")

    def _script_class(self, script, name):
        """A class from a BIM dev script, without running the script (it downloads and writes)"""
        import ast
        import os
        import xml.sax

        path = os.path.join(App.getHomePath(), "Mod", "BIM", "utils", script)
        with open(path, encoding="utf-8") as f:
            tree = ast.parse(f.read())
        node = [n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == name][0]
        namespace = {"xml": xml}
        exec(compile(ast.Module([node], []), path, "exec"), namespace)
        return namespace[name]

    def test_pset_script_keeps_names_ending_in_xml_letters(self):  # PIT-P0319
        handler = self._script_class("buildPsets.py", "PropertyDefHandler")
        self.assertEqual(handler("Pset_SpaceThermalControl.xml").line, "Pset_SpaceThermalControl;")

    def test_ifc_elements_script_reads_abstract_false(self):  # PIT-P0320
        handler = self._script_class("getIfcElements.py", "IfcElementHandler")()
        for name, abstract in (("IfcWall", "false"), ("IfcElement", "true")):
            attrs = {"name": name, "substitutionGroup": "ifc:IfcProduct", "abstract": abstract}
            handler.startElement("xs:element", attrs)
        self.assertFalse(handler.elements["IfcWall"]["is_abstract"])
        self.assertTrue(handler.elements["IfcElement"]["is_abstract"])

    def test_sweethome3d_site_reads_the_sky_colour(self):  # PIT-P0333
        import xml.etree.ElementTree as ET
        from importers import importSH3DHelper

        importer = importSH3DHelper.SH3DImporter.__new__(importSH3DHelper.SH3DImporter)
        importer.site = Arch.makeSite()
        importer.preferences = {
            "DEFAULT_GROUND_COLOR": "FF808080",
            "DEFAULT_SKY_COLOR": "FFCCE4FC",
            "DEBUG_GEOMETRY": False,
        }
        home = ET.fromstring(
            '<home><environment groundColor="FF00A000" skyColor="FF0000FF" ceilingColor="FFFFFFFF"/>'
            '<compass x="0" y="0" diameter="100" northDirection="0" longitude="0" latitude="0"'
            ' timeZone="UTC"/></home>'
        )
        importer._set_site_properties(home)
        self.assertEqual(importer.site.skyColor, "FF0000FF")

    def test_sweethome3d_room_offset_gives_up_after_one_outward_try(self):  # PIT-P0333
        from importers import importSH3DHelper

        handler = importSH3DHelper.RoomHandler.__new__(importSH3DHelper.RoomHandler)
        handler._self_intersect = lambda edges: True  # an outline no offset can repair
        handler._get_offset_vector = lambda edge, inward: App.Vector(0, 0, 1 if inward else -1)
        square = _square(0, 100)
        wire = handler._get_offset_wire(square, True)
        self.assertEqual(len(wire.Edges), 4)

    def _wall_on_line(self):
        line = Draft.make_line(App.Vector(0, 0, 0), App.Vector(2000, 0, 0))
        wall = Arch.makeWall(line, width=200, height=3000)
        self.document.recompute()
        return line, wall

    def test_typed_wall_placement_moves_the_base_when_move_base_is_on(self):  # OUR-UP-06 GH-21958
        line, wall = self._wall_on_line()
        wall.MoveBase = True
        wall.Placement.Base = App.Vector(0, 0, 3000)
        self.document.recompute()
        self.assertAlmostEqual(line.Placement.Base.z, 3000, places=3)
        self.assertAlmostEqual(wall.Shape.BoundBox.ZMin, 3000, places=3)

    def test_typed_wall_placement_leaves_the_base_when_move_base_is_off(self):  # OUR-UP-06 GH-21958
        line, wall = self._wall_on_line()
        wall.MoveBase = False
        wall.Placement.Base = App.Vector(0, 0, 3000)
        self.document.recompute()
        self.assertAlmostEqual(line.Placement.Base.z, 0, places=3)
        self.assertAlmostEqual(wall.Shape.BoundBox.ZMin, 3000, places=3)

    def test_native_ifc_missing_isodate_gives_a_clear_message(self):  # OUR-BIM-06
        from unittest import mock
        from nativeifc import ifc_tools

        err = ModuleNotFoundError("No module named 'isodate'", name="isodate")
        with mock.patch.object(ifc_tools.ifcopenshell.api, "run", side_effect=err):
            with self.assertRaises(ModuleNotFoundError) as ctx:
                ifc_tools.api_run("classification.add_classification", None)
        self.assertIn("isodate", str(ctx.exception))
        self.assertIn("classification.add_classification", str(ctx.exception))

    def test_multicore_importer_sets_the_transparency_of_the_style(self):  # OUR-BIM-05
        from types import SimpleNamespace
        from unittest import mock
        from importers import importIFCmulticore, importIFCHelper

        view = SimpleNamespace(ShapeColor=None, Transparency=0)
        obj = SimpleNamespace(Name="x", ViewObject=view)
        with mock.patch.object(importIFCHelper, "getColorFromProduct", return_value=(1, 0, 0, 60)):
            with mock.patch.object(App, "GuiUp", True):
                importIFCmulticore.setColor(obj, None)
        self.assertEqual(view.Transparency, 60)

    def _window(self, x=500):
        import Sketcher

        sketch = self.document.addObject("Sketcher::SketchObject", "WindowSketch")
        rotation = App.Rotation(App.Vector(1, 0, 0), 90)
        sketch.Placement = App.Placement(App.Vector(x, 0, 500), rotation)
        pts = [App.Vector(0, 0, 0), App.Vector(1000, 0, 0), App.Vector(1000, 1000, 0)]
        pts += [App.Vector(0, 1000, 0), App.Vector(0, 0, 0)]
        for a, b in zip(pts, pts[1:]):
            sketch.addGeometry(Part.LineSegment(a, b))
        return Arch.makeWindow(sketch, width=1000, height=1000)

    def test_window_cuts_a_clone_of_a_wall_it_is_hosted_in(self):  # OUR-BIM-02 GH-21628
        line, wall = self._wall_on_line()
        clone = Draft.clone(wall)
        self.document.recompute()
        full = clone.Shape.Volume
        window = self._window()
        window.Hosts = [clone]
        self.document.recompute()
        self.assertAlmostEqual(full - clone.Shape.Volume, 1000 * 1000 * 200, delta=1)
        self.assertAlmostEqual(wall.Shape.Volume, full, delta=1)

    def test_window_hole_reaches_a_second_host_wall(self):  # OUR-BIM-02 GH-27666
        line, wall = self._wall_on_line()
        line2 = Draft.make_line(App.Vector(0, 300, 0), App.Vector(2000, 300, 0))
        wall2 = Arch.makeWall(line2, width=200, height=3000)
        self.document.recompute()
        full2 = wall2.Shape.Volume
        window = self._window()
        window.Hosts = [wall, wall2]
        self.document.recompute()
        self.assertAlmostEqual(full2 - wall2.Shape.Volume, 1000 * 1000 * 200, delta=1)

    def test_window_cuts_an_array_of_a_wall_it_is_hosted_in(self):  # OUR-BIM-02 GH-20979
        line, wall = self._wall_on_line()
        array = Draft.make_ortho_array(
            wall,
            App.Vector(0, 1, 0),
            App.Vector(0, 2000, 0),
            App.Vector(0, 0, 1),
            1,
            2,
            1,
            use_link=False,
        )
        self.document.recompute()
        full = array.Shape.Volume
        window = self._window()
        window.Hosts = [array]
        self.document.recompute()
        self.assertAlmostEqual(full - array.Shape.Volume, 1000 * 1000 * 200, delta=1)

    def test_polar_array_of_a_hosted_window_cuts_its_host(self):  # GH-20979
        centre = App.Vector(1000, 3000, 0)
        circle = Draft.make_circle(3000, App.Placement(centre, App.Rotation()))
        wall = Arch.makeWall(circle, width=200, height=3000)
        self.document.recompute()
        full = wall.Shape.Volume
        placement = App.Placement(App.Vector(500, 0, 1500), App.Vector(1, 0, 0), -90)
        window = Arch.makeWindowPreset(
            "Fixed", 1000.0, 1000.0, 50.0, 50.0, 50.0, 100.0, 50.0, 0.0, 50.0, placement=placement
        )
        window.Hosts = [wall]
        self.document.recompute()
        hole = full - wall.Shape.Volume
        self.assertGreater(hole, 1000 * 1000 * 150)
        for use_link in (True, False):
            array = Draft.make_polar_array(window, 4, 360, centre, use_link=use_link)
            self.document.recompute()
            self.assertNotIn("Invalid", array.State)
            self.assertAlmostEqual(full - wall.Shape.Volume, 4 * hole, delta=hole / 100)
            array.NumberPolar = 6
            self.document.recompute()
            self.assertAlmostEqual(full - wall.Shape.Volume, 6 * hole, delta=hole / 100)
            self.document.removeObject(array.Name)
            self.document.recompute()
            self.assertAlmostEqual(full - wall.Shape.Volume, hole, delta=hole / 100)

    def test_path_and_point_arrays_of_a_hosted_window_cut_their_host(self):  # GH-20979
        V = App.Vector
        wall = Arch.makeWall(Draft.make_line(V(0, 0, 0), V(10000, 0, 0)), width=200, height=3000)
        self.document.recompute()
        full = wall.Shape.Volume
        placement = App.Placement(V(500, 0, 1500), V(1, 0, 0), -90)
        window = Arch.makeWindowPreset(
            "Fixed", 1000.0, 1000.0, 50.0, 50.0, 50.0, 100.0, 50.0, 0.0, 50.0, placement=placement
        )
        window.Hosts = [wall]
        self.document.recompute()
        hole = full - wall.Shape.Volume
        self.assertGreater(hole, 1000 * 1000 * 150)

        def holes():
            return (full - wall.Shape.Volume) / hole

        def solid_at(x):
            return wall.Shape.isInside(V(x, 0, 2500), 1e-6, True)

        for use_link in (True, False):
            path = Draft.make_line(V(3000, 0, 1500), V(8000, 0, 1500))
            array = Draft.make_path_array(window, path, count=3, align=False, use_link=use_link)
            self.document.recompute()
            self.assertNotIn("Invalid", array.State)
            self.assertFalse(wall.MustExecute)
            self.assertAlmostEqual(holes(), 4, delta=0.01, msg="path array, link %s" % use_link)
            self.assertFalse(solid_at(6500))  # the copies sit 500 right of and above the path
            path.End = V(7000, 0, 1500)  # the middle copy moves 500 to the left
            self.document.recompute()
            self.assertFalse(wall.MustExecute)
            self.assertAlmostEqual(holes(), 4, delta=0.01)
            self.assertTrue(solid_at(6800))
            self.assertFalse(solid_at(5700))
            self.document.removeObject(array.Name)
            self.document.recompute()
            self.assertAlmostEqual(holes(), 1, delta=0.01)

            points = Draft.make_wire([V(2500, 0, 1500), V(5000, 0, 1500), V(7500, 0, 1500)])
            array = Draft.make_point_array(window, points, use_link=use_link)
            self.document.recompute()
            self.assertNotIn("Invalid", array.State)
            self.assertFalse(wall.MustExecute)
            self.assertAlmostEqual(holes(), 4, delta=0.01, msg="point array, link %s" % use_link)
            self.assertFalse(solid_at(6000))
            self.document.removeObject(array.Name)
            self.document.recompute()
            self.assertAlmostEqual(holes(), 1, delta=0.01)

    def test_arch_add_and_remove_place_a_whole_object_in_a_space(self):  # GH-31886
        from types import SimpleNamespace

        box = self.document.addObject("Part::Box", "Box")
        circle = Draft.make_circle(100)
        self.document.recompute()
        space = Arch.makeSpace(box)
        self.document.recompute()
        boundaries = len(space.Boundaries)
        # what Arch_Add passes: the selected circle, then the space itself, no sub-elements
        selection = [
            SimpleNamespace(Object=circle, SubElementNames=()),
            SimpleNamespace(Object=space, SubElementNames=()),
        ]
        Arch.addSpaceBoundaries(space, selection)
        self.assertEqual([o.Name for o in space.Group], [circle.Name])
        self.assertEqual(len(space.Boundaries), boundaries)
        Arch.removeSpaceBoundaries(space, [circle, space])
        self.assertEqual(space.Group, [])

    def test_reference_keeps_the_placement_of_std_part_containers(self):  # GH-23323
        import os
        import tempfile

        source = App.newDocument("ReferenceSource")
        for name, offset in (("One", 0), ("Two", 30)):
            part = source.addObject("App::Part", "Part" + name)
            part.addObject(source.addObject("Part::Box", "Cube" + name))
            part.Placement.Base = App.Vector(offset, 0, 0)
        outer = source.addObject("App::Part", "Outer")
        outer.addObject(source.getObject("PartTwo"))
        outer.Placement.Base = App.Vector(0, 50, 0)
        source.recompute()
        path = os.path.join(tempfile.mkdtemp(), "source.FCStd")
        source.saveAs(path)
        App.closeDocument(source.Name)
        App.setActiveDocument(self.document.Name)
        reference = Arch.makeReference(path)
        self.document.recompute()
        os.remove(path)
        box = reference.Shape.BoundBox
        self.assertEqual(len(reference.Shape.Solids), 2)
        self.assertAlmostEqual(box.XMax, 40, places=6)
        self.assertAlmostEqual(box.YMax, 60, places=6)
        self.assertAlmostEqual(box.YMin, 0, places=6)

    def test_moving_a_drawing_moves_its_dimensions_and_label_leaders(self):  # GH-29734
        drawing = Arch.make2DDrawing()
        dimension = Draft.make_linear_dimension(
            App.Vector(0, 0, 0), App.Vector(1000, 0, 0), App.Vector(500, 200, 0)
        )
        label = Draft.make_label(
            App.Vector(100, 100, 0), App.Vector(400, 400, 0), custom_text="note"
        )
        line = Draft.make_line(App.Vector(0, 0, 0), App.Vector(1000, 0, 0))
        for child in (dimension, label, line):
            drawing.addObject(child)
        self.document.recompute()
        Draft.move(drawing, App.Vector(2000, 300, 0))
        self.document.recompute()
        self.assertEqual(line.Placement.Base, App.Vector(2000, 300, 0))
        self.assertEqual(dimension.Start, App.Vector(2000, 300, 0))
        self.assertEqual(dimension.End, App.Vector(3000, 300, 0))
        self.assertEqual(dimension.Dimline, App.Vector(2500, 500, 0))
        self.assertEqual(label.Placement.Base, App.Vector(2400, 700, 0))
        self.assertEqual(label.TargetPoint, App.Vector(2100, 400, 0))
        self.assertEqual(label.Points[-1], App.Vector(2100, 400, 0))

    def test_updated_ifcopenshell_is_found_before_the_shipped_one(self):  # GH-20682
        import os
        import sys
        import tempfile
        from unittest import mock
        import addonmanager_utilities
        import nativeifc

        folder = tempfile.mkdtemp()
        os.makedirs(os.path.join(folder, "ifcopenshell"))
        with open(os.path.join(folder, "ifcopenshell", "__init__.py"), "w") as init:
            init.write("version = '99.0.1'\n")
        os.makedirs(os.path.join(folder, "ifcopenshell-99.0.1.dist-info"))
        self.assertIn(nativeifc.UpdatedIfcOpenShellFinder, sys.meta_path)
        with mock.patch.object(
            addonmanager_utilities, "get_pip_target_directory", return_value=folder
        ):
            spec = nativeifc.UpdatedIfcOpenShellFinder.find_spec("ifcopenshell")
            other = nativeifc.UpdatedIfcOpenShellFinder.find_spec("ifcopenshell.api")
        self.assertEqual(os.path.dirname(os.path.dirname(spec.origin)), folder)
        self.assertIsNone(other)
        # a FreeCAD that ships the same or a newer version keeps its own
        self.assertIsNotNone(nativeifc.find_updated_ifcopenshell(folder, "0.8.0"))
        self.assertIsNone(nativeifc.find_updated_ifcopenshell(folder, "99.0.1"))
        self.assertIsNone(nativeifc.find_updated_ifcopenshell(folder, "100.0"))
        self.assertIsNone(nativeifc.find_updated_ifcopenshell(tempfile.mkdtemp()))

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

    def test_ifc_round_trip_keeps_a_full_draft_circle(self):  # GH-24308
        import os
        import tempfile
        from importers import exportIFC, importIFC, importIFCHelper

        circle = Draft.make_circle(300)
        self.document.recompute()
        path = os.path.join(tempfile.mkdtemp(), "circle.ifc")
        exportIFC.export([circle], path)
        other = App.newDocument("CircleBack")
        try:
            prefs = importIFCHelper.getPreferences()
            prefs["MULTICORE"] = 0
            importIFC.insert(path, other.Name, preferences=prefs)
            other.recompute()
            shapes = [
                o.Shape for o in other.Objects if hasattr(o, "Shape") and not o.Shape.isNull()
            ]
            self.assertTrue(
                any(abs(s.BoundBox.XLength - 600) < 1e-3 for s in shapes),
                [s.BoundBox for s in shapes],
            )
        finally:
            App.closeDocument(other.Name)

    def test_native_ifc_conversion_keeps_empty_building_parts(self):  # GH-24926
        from nativeifc import ifc_status

        building = Arch.makeBuilding()
        level = Arch.makeFloor()
        building.Group = [level]
        group = self.document.addObject("App::DocumentObjectGroup", "EmptyGroup")
        self.document.recompute()
        kept = ifc_status.filter_out([building, level, group])
        self.assertIn(building, kept)
        self.assertIn(level, kept)
        self.assertNotIn(group, kept)

    def test_solid_section_fill_uses_the_material_color(self):  # GH-34670
        import ArchSectionPlane

        wall = Arch.makeWall(None, length=3000, width=200, height=2500)
        wall.Material = Arch.makeMaterial("Red", color=(1.0, 0.0, 0.0))
        wall.Material.SectionColor = (1.0, 0.0, 0.0)
        self.document.recompute()
        section = Arch.makeSectionPlane([wall])
        section.UseMaterialColorForFill = True
        section.Placement = App.Placement(App.Vector(1500, 0, 1000), App.Rotation(0, 0, 90))
        self.document.recompute()
        solid = ArchSectionPlane.getSVG(section, renderMode="Solid", showFill=True)
        self.assertIn("#ff0000", solid)
        plain = ArchSectionPlane.getSVG(section, renderMode="Solid", showFill=False)
        self.assertNotIn("#ff0000", plain)

    def test_shape2dview_of_axes_keeps_their_lines(self):  # GH-19620
        first = Arch.makeAxis(num=2, size=1000)
        second = Arch.makeAxis(num=3, size=800)
        second.Placement.Base = App.Vector(0, 3000, 0)
        system = Arch.makeAxisSystem([first, second])
        self.document.recompute()
        up = App.Vector(0, 0, 1)
        view_of_axis = Draft.make_shape_2d_view(first, up)
        view_of_system = Draft.make_shape_2d_view(system, up)
        self.document.recompute()
        self.assertEqual(len(view_of_axis.Shape.Edges), 2)
        self.assertEqual(len(view_of_system.Shape.Edges), 5)

    def test_ifc_export_writes_a_non_window_subtraction_as_brep(self):  # OUR-BIM-07 GH-30614
        import os
        import tempfile
        import ifcopenshell
        from importers import exportIFC

        line = Draft.make_line(App.Vector(0, 0, 0), App.Vector(4000, 0, 0))
        wall = Arch.makeWall(line, width=200, height=3000)
        rect = Draft.make_rectangle(1000, 1000)
        rect.Placement = App.Placement(
            App.Vector(1000, -300, 500), App.Rotation(App.Vector(1, 0, 0), 90)
        )
        hole = Arch.makeStructure(rect, height=600)
        wall.Subtractions = [hole]
        self.document.recompute()
        path = os.path.join(tempfile.mkdtemp(), "hole.ifc")
        exportIFC.export([wall], path)
        openings = ifcopenshell.open(path).by_type("IfcOpeningElement")
        self.assertEqual(len(openings), 1)
        kinds = [r.RepresentationType for r in openings[0].Representation.Representations]
        self.assertIn("Brep", kinds)
        self.assertNotIn("SweptSolid", kinds)

    def test_contents_of_a_wall_include_links_of_its_windows(self):  # OUR-BIM-07 GH-32883
        line = Draft.make_line(App.Vector(0, 0, 0), App.Vector(4000, 0, 0))
        wall = Arch.makeWall(line, width=200, height=3000)
        window = self._window()
        window.Hosts = [wall]
        link = self.document.addObject("App::Link", "WindowLink")
        link.LinkedObject = window
        link.Placement.Base = App.Vector(2000, 0, 0)
        self.document.recompute()
        contents = Arch.get_architectural_contents([wall])
        self.assertIn(window, contents)
        self.assertIn(link, contents)
        import os
        import tempfile
        import ifcopenshell
        from importers import exportIFC

        path = os.path.join(tempfile.mkdtemp(), "links.ifc")
        exportIFC.export([wall], path)
        names = sorted(w.Name for w in ifcopenshell.open(path).by_type("IfcWindow"))
        self.assertEqual(names, sorted([window.Label, link.Label]))
