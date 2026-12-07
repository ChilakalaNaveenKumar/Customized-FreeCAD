# SPDX-License-Identifier: LGPL-2.1-or-later

import math
import unittest

import FreeCAD as App
import Measure
import Part


class TestMeasurement(unittest.TestCase):
    def setUp(self):
        self.doc = App.newDocument("TestMeasurement")

    def tearDown(self):
        App.closeDocument(self.doc.Name)

    def _vertex(self, name, x, y, z):
        feature = self.doc.addObject("Part::Feature", name)
        feature.Shape = Part.Vertex(App.Vector(x, y, z))
        return feature

    def _cylinder(self, name, rotation):
        cylinder = self.doc.addObject("Part::Cylinder", name)
        cylinder.Placement = App.Placement(App.Vector(), rotation)
        self.doc.recompute()
        return cylinder

    def test_three_point_angle_reads_each_vertex_from_its_own_object(self):
        end0 = self._vertex("End0", 1, 0, 0)
        apex = self._vertex("Apex", 0, 0, 0)
        end1 = self._vertex("End1", 0, 1, 0)
        measurement = Measure.Measurement()
        for obj in (end0, apex, end1):
            measurement.addReference3D(obj.Name, "Vertex1")
        self.assertAlmostEqual(measurement.angle(), 90.0, places=6)

    def test_axis_angle_is_the_smaller_of_angle_and_supplement(self):
        first = self._cylinder("First", App.Rotation())
        second = self._cylinder("Second", App.Rotation(App.Vector(1, 0, 0), 120))
        measurement = Measure.Measurement()
        measurement.addReference3D(first.Name, "Face1")
        measurement.addReference3D(second.Name, "Face1")
        self.assertAlmostEqual(measurement.angle(), 60.0, places=6)

    def test_add_reference_without_document_raises(self):
        App.closeDocument(self.doc.Name)
        self.doc = App.newDocument("TestMeasurementKeep")
        App.setActiveDocument("")
        measurement = Measure.Measurement()
        with self.assertRaises((RuntimeError, ValueError)):
            measurement.addReference3D("Missing", "Vertex1")

    def test_located_topo_shape_is_exposed(self):
        box = self.doc.addObject("Part::Box", "Box")
        self.doc.recompute()
        shape = Measure.getLocatedTopoShape(box, "Vertex1")
        self.assertTrue(shape.isValid())
        self.assertEqual(shape.ShapeType, "Vertex")

    def test_located_topo_shape_of_unresolvable_subname_does_not_crash(self):
        box = self.doc.addObject("Part::Box", "Box")
        self.doc.recompute()
        for sub in ("Missing.Vertex1", "Missing.", ""):
            Measure.getLocatedTopoShape(box, sub)
        with self.assertRaises(RuntimeError):
            Measure.getLocatedTopoShape(box, "NoSuchElement")
