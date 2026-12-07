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
