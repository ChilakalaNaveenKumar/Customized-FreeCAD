# SPDX-License-Identifier: LGPL-2.1-or-later

# ***************************************************************************
# *   Copyright (c) 2026 FreeCAD Project Association                        *
# *                                                                         *
# *   This file is part of FreeCAD.                                         *
# *                                                                         *
# *   FreeCAD is free software: you can redistribute it and/or modify it    *
# *   under the terms of the GNU Lesser General Public License as           *
# *   published by the Free Software Foundation, either version 2.1 of the  *
# *   License, or (at your option) any later version.                       *
# *                                                                         *
# *   FreeCAD is distributed in the hope that it will be useful, but        *
# *   WITHOUT ANY WARRANTY; without even the implied warranty of            *
# *   MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the GNU     *
# *   Lesser General Public License for more details.                       *
# *                                                                         *
# *   You should have received a copy of the GNU Lesser General Public      *
# *   License along with FreeCAD. If not, see                               *
# *   <https://www.gnu.org/licenses/>.                                      *
# *                                                                         *
# ***************************************************************************

"""Regression tests for small Draft helper and function bugs."""

import os
import tempfile

import FreeCAD as App
import Part
import Draft
import DraftGeomUtils
import DraftVecUtils
from FreeCAD import Vector
from drafttests import test_base
from draftfunctions import array
from draftutils import groups, units, utils


class DraftGeoUtilsRegressions(test_base.DraftTestCaseNoDoc):
    """Functions in draftgeoutils that returned None or raised."""

    def test_offset_circle_without_trim(self):
        """Offsetting a circle without trim returns the bigger circle."""
        circle = Part.makeCircle(5)
        result = DraftGeomUtils.offset(circle, Vector(1, 0, 0))
        self.assertIsNotNone(result)
        self.assertAlmostEqual(result.Curve.Radius, 6)

    def test_point_inversion(self):
        """A point is inverted through a circle."""
        circle = Part.makeCircle(2)
        point = DraftGeomUtils.pointInversion(circle, Vector(1, 0, 0))
        self.assertIsNotNone(point)
        self.assertAlmostEqual(point.x, 4)

    def test_radical_axis_and_homothetic_center(self):
        """Valid circles give a radical axis and homothetic centers."""
        circle1 = Part.makeCircle(5)
        circle2 = Part.makeCircle(3, Vector(4, 0, 0))
        axis = DraftGeomUtils.findRadicalAxis(circle1, circle2)
        self.assertIsNotNone(axis)
        # points of the radical axis have the same power for both circles
        self.assertAlmostEqual(axis.StartPoint.x, 4)
        self.assertAlmostEqual(axis.EndPoint.x, 4)
        centers = DraftGeomUtils.findHomotheticCenterOfCircles(circle1, circle2)
        self.assertEqual(sorted(round(c.x, 6) for c in centers), [2.5, 10.0])
        self.assertIsNone(DraftGeomUtils.findRadicalAxis(circle1, None))

    def test_spline_normal(self):
        """The normal of a planar BSpline edge is found."""
        curve = Part.BSplineCurve()
        curve.interpolate([Vector(0, 0, 0), Vector(1, 1, 0), Vector(2, 0, 0), Vector(3, 1, 0)])
        normal = DraftGeomUtils.get_normal(curve.toShape())
        self.assertIsNotNone(normal)
        self.assertAlmostEqual(abs(normal.z), 1)

    def test_project_with_squared_length_15(self):
        """The projection onto a vector with |v|^2 == 15 is not zero."""
        v = Vector(1, 2, (15 - 5) ** 0.5)
        self.assertAlmostEqual(v.dot(v), 15)
        projected = DraftVecUtils.project(v, v)
        self.assertTrue(DraftVecUtils.equals(projected, v))

    def test_tangent_circle_dispatchers(self):
        """The Alt tangent mode of the arc and polygon tools finds its functions."""
        from draftgeoutils import circles_incomplete

        for name in (
            "circleFrom2tan1pt",
            "circleFrom1tan2pt",
            "circleFrom3tan",
            "circleFrom2tan1rad",
            "circleFrom1tan1pt1rad",
        ):
            self.assertTrue(hasattr(circles_incomplete, name))
        for module in ("gui_arcs", "gui_polygons"):
            path = os.path.join(os.path.dirname(utils.__file__), "..", "draftguitools")
            with open(os.path.join(path, module + ".py"), encoding="utf-8") as f:
                source = f.read()
            self.assertIn("circles_incomplete as geo_circles_incomplete", source)


class DraftWorkingPlaneRegressions(test_base.DraftTestCaseNoDoc):
    """Working plane history."""

    def test_history_slice_near_the_start(self):
        """Going back to a small index and adding a plane keeps the history."""
        import types
        import WorkingPlane

        plane = types.SimpleNamespace(
            auto=False,
            _history={"idx": 2, "data_list": [{"auto": False, "n": i} for i in range(10)]},
        )
        plane.get_parameters = lambda: {"auto": False, "n": "new"}
        WorkingPlane.PlaneGui._update_history(plane)
        history = plane._history
        self.assertEqual([d["n"] for d in history["data_list"]], [0, 1, 2, "new"])
        self.assertEqual(history["idx"], 3)


class DraftLayerRegressions(test_base.DraftTestCaseDoc):
    """Layer container tools."""

    def test_merge_by_name_keeps_numbered_names(self):
        """Layers like "Floor 1" and "Floor 2" are not merged; "Wall001" joins "Wall"."""
        import types
        from draftviewproviders import view_layer

        for label in ("Floor 1", "Floor 2", "Wall001", "Wall"):
            Draft.make_layer(label)
        container = self.doc.getObject("LayerContainer")
        view_layer.ViewProviderLayerContainer.merge_by_name(types.SimpleNamespace(Object=container))
        self.assertEqual(sorted(o.Label for o in container.Group), ["Floor 1", "Floor 2", "Wall"])


class DraftHyperlinkRegressions(test_base.DraftTestCaseNoDoc):
    """Hyperlink detection in texts."""

    def test_links_with_dashes(self):
        """Dashes in file and folder names stay part of the link."""
        import re
        from draftutils.utils import HYPERLINK_PATTERN

        for link in (
            "C:/my-folder/my-file.pdf",
            "/home/user/my-docs/plan-v2.pdf",
            "%HOME%/a-b.txt",
            "https://example.com/some-path/page.html",
        ):
            found = re.findall(HYPERLINK_PATTERN, "see " + link)
            self.assertEqual([f[0] for f in found], [link])


class DraftParamsRegressions(test_base.DraftTestCaseNoDoc):
    """Preference helpers."""

    def test_quantity_spinbox_default_keeps_trailing_zeros(self):
        """The default 10.0 is read as 10, not 1."""
        import xml.etree.ElementTree as ET
        from draftutils import params

        xml = (
            '<widget><property name="rawValue"><double>{}</double></property>'
            '<property name="unit"><string>mm</string></property>'
            '<property name="prefEntry"><cstring>E</cstring></property>'
            '<property name="prefPath"><cstring>P</cstring></property></widget>'
        )
        for text, expected in (("10.0", "10 mm"), ("100", "100 mm"), ("0.5", "0.5 mm")):
            widget = ET.fromstring(xml.format(text))
            self.assertEqual(params._param_from_PrefQuantitySpinBox(widget)[2], expected)


class DraftUtilsRegressions(test_base.DraftTestCaseDoc):
    """Helpers in draftutils."""

    def test_print_shape_and_header(self):
        """These helpers used an unimported message function."""
        utils.print_shape(Part.makeBox(1, 1, 1))
        utils.print_header("test", "description", debug=True)

    def test_display_external_without_decimals(self):
        """No decimals means the default of 2 decimals."""
        text = units.display_external(1000.0, None, "Length", False, "m")
        self.assertTrue(text.startswith("1"))
        text = units.display_external(1000.0, None, "Length", False)
        self.assertTrue(text.strip())

    def test_group_helpers(self):
        """The group helpers do not fail on their documented inputs."""
        group = self.doc.addObject("App::DocumentObjectGroup", "Group")
        self.assertIn(group.Name, groups.get_group_names(self.doc))
        line = Draft.make_line(Vector(), Vector(1, 0, 0))
        group.addObject(line)
        groups.ungroup(line)
        self.assertEqual(group.Group, [])
        self.assertIsNone(groups.ungroup("does not exist"))

    def test_movable_children_default_is_not_shared(self):
        """Two calls give the same answer."""
        child = Draft.make_line(Vector(), Vector(1, 0, 0))
        child.addProperty("App::PropertyBool", "MoveWithHost")
        child.MoveWithHost = True
        host = self.doc.addObject("Part::Extrusion", "Host")
        host.Base = child
        self.assertEqual(groups.get_movable_children(host, recursive=False), [child])
        self.assertEqual(groups.get_movable_children(host, recursive=False), [child])


class DraftFunctionRegressions(test_base.DraftTestCaseDoc):
    """Draft functions and object proxies."""

    def test_wire_duplicate_closing_point(self):
        """A wire whose last point repeats the first is closed without it."""
        points = [Vector(0, 0, 0), Vector(2, 0, 0), Vector(2, 2, 0), Vector(0, 0, 0)]
        wire = Draft.make_wire(points, closed=False)
        self.doc.recompute()
        self.assertEqual(len(wire.Points), 3)
        self.assertTrue(wire.Closed)

    def test_join_two_wires_same_direction(self):
        """Wires with both ends in common join into one closed loop."""
        wire1 = Draft.make_wire([Vector(0, 0, 0), Vector(1, 1, 0), Vector(2, 0, 0)])
        wire2 = Draft.make_wire([Vector(0, 0, 0), Vector(1, -1, 0), Vector(2, 0, 0)])
        self.assertTrue(Draft.join_two_wires(wire1, wire2))
        points = [(round(p.x, 6), round(p.y, 6)) for p in wire1.Points]
        self.assertEqual(points, [(0, 0), (1, 1), (2, 0), (1, -1)])
        self.assertTrue(wire1.Closed)

    def test_polar_array_full_turn(self):
        """A full turn does not put a copy on top of the original."""
        line = Draft.make_line(Vector(1, 0, 0), Vector(2, 0, 0))
        self.doc.recompute()
        count = len(self.doc.Objects)
        array.polarArray([line], Vector(), 360, 4)
        self.assertEqual(len(self.doc.Objects) - count, 3)

    def test_ortho_array_zero_n_z(self):
        """A zero n_z is clamped like the other counts, not mistaken for 2D."""
        box = self.doc.addObject("Part::Box", "Box")
        array = Draft.make_ortho_array(
            box, Vector(10, 0, 0), Vector(0, 10, 0), Vector(0, 0, 10), 2, 2, 0
        )
        self.doc.recompute()
        self.assertEqual(array.NumberZ, 1)

    def test_bspline_does_not_change_the_given_list(self):
        """Equal end points are dropped from a copy of the list."""
        points = [Vector(0, 0, 0), Vector(1, 1, 0), Vector(2, 0, 0), Vector(0, 0, 0)]
        Draft.make_bspline(points)
        self.assertEqual(len(points), 4)

    def test_angular_dimension_keeps_the_given_angles(self):
        """The angles passed by the caller are not modified."""
        angles = [10, 400]
        Draft.make_angular_dimension(Vector(), angles, Vector(5, 5, 0), normal=Vector(0, 0, 1))
        self.assertEqual(angles, [10, 400])

    def test_offset_of_an_array_fails_cleanly(self):
        """An object that cannot be offset gives None instead of an exception."""
        rect = Draft.make_rectangle(10, 10)
        array = Draft.make_ortho_array(
            rect, Vector(20, 0, 0), Vector(0, 20, 0), Vector(0, 0, 20), 2, 2, 1, use_link=False
        )
        self.doc.recompute()
        self.assertIsNone(Draft.offset(array, Vector(1, 0, 0), copy=True))

    def test_offset_symmetric_bind_of_circle(self):
        """Offsetting a circle with sym and bind does not raise."""
        circle = Draft.make_circle(5)
        self.doc.recompute()
        Draft.offset(circle, Vector(1, 0, 0), copy=True, bind=True, sym=True)

    def test_circular_array_zero_tangential_distance(self):
        """A zero tangential distance does not divide by zero."""
        from draftobjects.array import circ_placements

        placements = circ_placements(App.Placement(), 10, 0, Vector(0, 0, 1), Vector(), 3, 1)
        self.assertEqual(len(placements), 1)

    def test_hatch_reports_missing_faces(self):
        """The warning for a hatch without valid faces can be printed."""
        import types
        from draftobjects.hatch import Hatch

        Hatch._report_face_error(None, types.SimpleNamespace(Label="Hatch"))

    def test_hatch_pat_copies_do_not_collide(self):
        """Normalised copies of PAT files with the same name stay apart."""
        from draftobjects.hatch import Hatch

        with tempfile.TemporaryDirectory() as folder:
            copies = []
            for name in ("a", "b"):
                os.mkdir(os.path.join(folder, name))
                path = os.path.join(folder, name, "x.pat")
                with open(path, "w", newline="") as f:
                    f.write("*{}\n0, 0,0, 0,1\n".format(name))
                copies.append(Hatch.normalized_pat_file(None, path))
            self.assertNotEqual(copies[0], copies[1])
            with open(copies[0]) as f1, open(copies[1]) as f2:
                self.assertIn("a", f1.read())
                self.assertIn("b", f2.read())
            for tmp in copies:
                os.remove(tmp)

    def test_dxf_annotation_text(self):
        """The DXF export of an App::Annotation lists its text."""
        from draftfunctions import dxf

        note = self.doc.addObject("App::Annotation", "Note")
        note.LabelText = ["first", "second"]
        self.assertIn("first", dxf.get_dxf(note))


class DraftSvgRegressions(test_base.DraftTestCaseDoc):
    """SVG import and export helpers."""

    def test_svg_use_of_defs_ends(self):
        """A <use> that points to <defs> is dropped instead of looping."""
        import importSVG

        svg = (
            '<svg xmlns="http://www.w3.org/2000/svg" '
            'xmlns:xlink="http://www.w3.org/1999/xlink" width="10" height="10">'
            '<defs id="d"><path id="p" d="M0 0 L1 1"/></defs>'
            '<use xlink:href="#d"/></svg>'
        )
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "use.svg")
            with open(path, "w", encoding="utf-8") as f:
                f.write(svg)
            result = importSVG.replace_use_with_reference(path)
        self.assertNotIn("<use", result)

    def test_svg_text_keeps_unicode(self):
        """Imported text is not reduced to latin-1 bytes."""
        import importSVG

        svg = (
            '<svg xmlns="http://www.w3.org/2000/svg" width="20" height="20">'
            '<text x="1" y="5" font-size="3">Caf\u00e9 \u2713</text></svg>'
        )
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "text.svg")
            with open(path, "w", encoding="utf-8") as f:
                f.write(svg)
            importSVG.insert(path, self.doc.Name)
        texts = [o for o in self.doc.Objects if o.isDerivedFrom("App::Annotation")]
        self.assertEqual(len(texts), 1)
        self.assertEqual(texts[0].LabelText, ["Caf\u00e9 \u2713"])

    def test_svg_shapes_without_radius_are_skipped(self):
        """An ellipse or circle without its radii does not stop the import."""
        import importSVG

        svg = (
            '<svg xmlns="http://www.w3.org/2000/svg" width="20" height="20">'
            '<ellipse cx="5" cy="5"/><circle cx="5" cy="5"/>'
            '<path d="M 0 0 L 10 0 L 10 10 Z"/></svg>'
        )
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "bad.svg")
            with open(path, "w", encoding="utf-8") as f:
                f.write(svg)
            importSVG.insert(path, self.doc.Name)
        self.assertEqual(len([o for o in self.doc.Objects if hasattr(o, "Shape")]), 1)

    def test_svg_path_compact_arc_flags(self):
        """Arc flags written without separators are read one digit each."""
        import SVGPath

        parser = SVGPath.SvgPathParser({"d": ["M 0 0 a 5 5 0 01 10 0"]}, "p")
        self.assertEqual(
            parser._arc_args(" 5 5 0 01 10 0"),
            [5.0, 5.0, 0.0, 0.0, 1.0, 10.0, 0.0],
        )
        self.assertEqual(
            parser._arc_args("5,5,0,1,1,10,0 5,5,0,0,1,20,0"),
            [5.0, 5.0, 0.0, 1.0, 1.0, 10.0, 0.0, 5.0, 5.0, 0.0, 0.0, 1.0, 20.0, 0.0],
        )

    def test_svg_face_tree_reparents_every_enclosed_face(self):
        """A new outer face takes all the faces it encloses."""
        import SVGPath

        def square(x, y, size):
            pts = [Vector(x, y, 0), Vector(x + size, y, 0), Vector(x + size, y + size, 0)]
            pts += [Vector(x, y + size, 0), Vector(x, y, 0)]
            return Part.Face(Part.makePolygon(pts))

        root = SVGPath.FaceTreeNode()
        root.insert(square(1, 1, 2), "a")
        root.insert(square(5, 5, 2), "b")
        root.insert(square(0, 0, 10), "outer")
        self.assertEqual([n.name for n in root.children], ["outer"])
        self.assertEqual(sorted(n.name for n in root.children[0].children), ["a", "b"])

    def test_get_path_skips_only_duplicated_sub_paths(self):
        """A duplicated sub-path no longer removes the other sub-paths."""
        from draftfunctions import svgshapes

        obj = self.doc.addObject("Part::Feature", "Shape")
        line1 = Part.makeLine(Vector(0, 0, 0), Vector(1, 0, 0))
        line2 = Part.makeLine(Vector(0, 5, 0), Vector(1, 5, 0))
        pathdata = []

        def path(*edges):
            return svgshapes.get_path(
                obj, None, "none", pathdata, "#000", 1, "none", edges=list(edges)
            )

        self.assertEqual(path(line1).count("M "), 1)
        # line1 is already drawn, line2 still is
        self.assertEqual(path(line1, line2).count("M "), 1)
        self.assertEqual(path(line1, line2), "")

    def test_svg_without_units_uses_the_stored_dpi(self):
        """An SVG without units takes its resolution from the svgDpi preference."""
        import importSVG

        svg = (
            '<svg xmlns="http://www.w3.org/2000/svg" width="100" height="100">'
            '<path d="M 0 0 L 90 0"/></svg>'
        )
        params = App.ParamGet("User parameter:BaseApp/Preferences/Mod/Draft")
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "units.svg")
            with open(path, "w", encoding="utf-8") as f:
                f.write(svg)
            try:
                params.SetFloat("svgDpi", 90.0)
                importSVG.insert(path, self.doc.Name)
            finally:
                params.RemFloat("svgDpi")
        edges = [o for o in self.doc.Objects if hasattr(o, "Shape") and not o.Shape.isNull()]
        self.assertTrue(edges)
        self.assertAlmostEqual(edges[0].Shape.BoundBox.XLength, 25.4, 3)


class DraftLinkArrayRegressions(test_base.DraftTestCaseDoc):
    """Link arrays."""

    def test_expanded_link_array_shape_follows_the_edited_elements(self):
        """Moving an expanded element changes the Shape of the array too (booleans use it)."""
        box = self.doc.addObject("Part::Box", "Box")
        array = Draft.make_ortho_array(
            box, Vector(20, 0, 0), Vector(0, 20, 0), Vector(0, 0, 20), 3, 1, 1, use_link=True
        )
        self.doc.recompute()
        array.ExpandArray = True
        self.doc.recompute()
        array.ElementList[2].Placement = App.Placement(Vector(0, 0, 100), App.Rotation())
        self.doc.recompute()
        self.assertAlmostEqual(array.Shape.BoundBox.ZMax, 110, 4)
        array.AlwaysSyncPlacement = True
        array.ExpandArray = False
        self.doc.recompute()
        self.assertAlmostEqual(array.Shape.BoundBox.ZMax, 10, 4)


## @}
