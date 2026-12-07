# SPDX-License-Identifier: LGPL-2.1-or-later

import unittest

import FreeCAD
import Part
from FreeCAD import Base

V = Base.Vector


class PartAttachContainerFrameTests(unittest.TestCase):
    """Which reference layouts positionBySupport expresses in another container's frame (GH-14465)."""

    def setUp(self):
        self.doc = FreeCAD.newDocument("AttachFrame")
        self.addCleanup(FreeCAD.closeDocument, self.doc.Name)
        self.part_a = self.doc.addObject("App::Part", "PartA")
        self.part_a.Placement = FreeCAD.Placement(V(100, 50, 20), FreeCAD.Rotation(V(0, 0, 1), 30))
        self.part_b = self.doc.addObject("App::Part", "PartB")
        self.part_b.Placement = FreeCAD.Placement(V(-30, 10, 7), FreeCAD.Rotation(V(1, 0, 0), 20))
        self.in_a = self.box("InA", self.part_a, 0)
        self.in_a2 = self.box("InA2", self.part_a, 20)
        self.in_b = self.box("InB", self.part_b, 5)
        self.loose = self.box("Loose", None, 9)
        self.doc.recompute()

    def box(self, name, container, x):
        box = self.doc.addObject("Part::Box", name)
        box.Placement.Base = V(x, 0, 0)
        if container:
            container.addObject(box)
        return box

    def attached(self, container, refs, mode):
        plane = self.doc.addObject("Part::Plane", "Plane")
        if container:
            container.addObject(plane)
        plane.AttachmentSupport = refs
        plane.MapMode = mode
        self.doc.recompute()
        return plane

    def plain_placement(self, plane, refs, mode):
        # the attacher alone: no container frame change
        engine = Part.AttachEngine("Attacher::AttachEngine3D")
        engine.Mode = mode
        engine.References = refs
        return engine.calculateAttachedPlacement(plane.Placement)

    def assert_unchanged(self, container, refs, mode):
        plane = self.attached(container, refs, mode)
        self.assertEqual(plane.Placement, self.plain_placement(plane, refs, mode))

    def test_references_in_the_own_container_are_placed_as_before(self):
        self.assert_unchanged(self.part_a, [(self.in_a, "Face6")], "FlatFace")

    def test_references_and_object_in_no_container_are_placed_as_before(self):
        self.assert_unchanged(None, [(self.loose, "Face6")], "FlatFace")

    def test_references_in_mixed_containers_are_placed_as_before(self):
        refs = [(self.in_a, "Vertex1"), (self.in_a2, "Vertex3"), (self.in_b, "Vertex2")]
        self.assert_unchanged(None, refs, "ThreePointsPlane")
        self.assert_unchanged(self.part_b, refs, "ThreePointsPlane")
        refs = [(self.in_a, "Vertex1"), (self.loose, "Vertex3"), (self.in_b, "Vertex2")]
        self.assert_unchanged(self.part_b, refs, "ThreePointsPlane")

    def test_references_all_in_another_container_change_the_frame(self):
        # these layouts used to take the foreign container frame as the object's own
        for container, ref in (
            (self.part_b, self.in_a),
            (None, self.in_a),
            (self.part_a, self.loose),
        ):
            refs = [(ref, "Face6")]
            plane = self.attached(container, refs, "FlatFace")
            self.assertNotEqual(plane.Placement, self.plain_placement(plane, refs, "FlatFace"))
            expected = ref.getGlobalPlacement().Base + V(0, 0, 10)
            if ref is self.loose:
                expected = V(9, 0, 10)
            self.assertTrue(plane.getGlobalPlacement().Base.isEqual(expected, 1e-9))


class PartAttachWarningNameTests(unittest.TestCase):
    # GH-25551
    def test_frenet_warning_on_a_straight_path_names_the_object(self):
        import ctypes
        import os
        import tempfile

        doc = FreeCAD.newDocument("AttachWarningName")
        self.addCleanup(FreeCAD.closeDocument, doc.Name)
        line = doc.addObject("Part::Line", "Path")
        line.Z2 = 10
        plane = doc.addObject("Part::Plane", "Marker")
        plane.AttachmentSupport = [(line, "Edge1")]
        plane.MapMode = "FrenetNB"
        libc = ctypes.CDLL(None)
        libc.fflush(None)
        saved = [os.dup(1), os.dup(2)]
        with tempfile.TemporaryFile() as out:
            os.dup2(out.fileno(), 1)
            os.dup2(out.fileno(), 2)
            try:
                doc.recompute()
                libc.fflush(None)
            finally:
                os.dup2(saved[0], 1)
                os.dup2(saved[1], 2)
                os.close(saved[0])
                os.close(saved[1])
            out.seek(0)
            printed = out.read().decode(errors="replace")
        self.assertIn("second derivative", printed)
        self.assertIn("Marker", printed)


class PartAttachLcsDatumTests(unittest.TestCase):
    """GH-19571 (second report): a sketch attached to a plane of a moved LCS"""

    def setUp(self):
        self.doc = FreeCAD.newDocument("PartAttachLcsDatum")

    def tearDown(self):
        FreeCAD.closeDocument(self.doc.Name)

    def test_plane_of_a_moved_lcs_places_the_sketch_in_the_lcs(self):
        doc = self.doc
        body = doc.addObject("PartDesign::Body", "Body")
        lcs = doc.addObject("Part::LocalCoordinateSystem", "LCS")
        body.addObject(lcs)
        lcs.AttachmentOffset = FreeCAD.Placement(
            FreeCAD.Vector(1, 0, 0), FreeCAD.Rotation(FreeCAD.Vector(0, 0, 1), 30)
        )
        lcs.AttachmentSupport = [(body.Origin.OriginFeatures[3], "")]
        lcs.MapMode = "FlatFace"
        plane = [o for o in lcs.OriginFeatures if o.Role == "XZ_Plane"][0]
        sketch = doc.addObject("Sketcher::SketchObject", "Sketch")
        body.addObject(sketch)
        sketch.AttachmentSupport = [(plane, "")]
        sketch.MapMode = "FlatFace"
        doc.recompute()

        # the plane is addressed through its LCS, so the LCS placement counts
        self.assertEqual(sketch.AttachmentSupport, [(lcs, (plane.Name + ".",))])
        expected = lcs.Placement * plane.Placement
        self.assertTrue(sketch.Placement.isSame(expected, 1e-7), str(sketch.Placement))

        lcs.AttachmentOffset = FreeCAD.Placement(
            FreeCAD.Vector(5, 0, 0), FreeCAD.Rotation(FreeCAD.Vector(0, 0, 1), 60)
        )
        doc.recompute()
        expected = lcs.Placement * plane.Placement
        self.assertTrue(sketch.Placement.isSame(expected, 1e-7), str(sketch.Placement))

    def test_plane_of_the_body_origin_is_referenced_as_before(self):
        doc = self.doc
        body = doc.addObject("PartDesign::Body", "Body")
        plane = body.Origin.OriginFeatures[3]
        sketch = doc.addObject("Sketcher::SketchObject", "Sketch")
        body.addObject(sketch)
        sketch.AttachmentSupport = [(plane, "")]
        sketch.MapMode = "FlatFace"
        doc.recompute()
        self.assertEqual(sketch.AttachmentSupport, [(plane, ("",))])
