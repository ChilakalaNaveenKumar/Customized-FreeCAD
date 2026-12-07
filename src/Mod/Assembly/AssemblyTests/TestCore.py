# SPDX-License-Identifier: LGPL-2.1-or-later
# /****************************************************************************
#                                                                           *
#    Copyright (c) 2023 Ondsel <development@ondsel.com>                     *
#                                                                           *
#    This file is part of FreeCAD.                                          *
#                                                                           *
#    FreeCAD is free software: you can redistribute it and/or modify it     *
#    under the terms of the GNU Lesser General Public License as            *
#    published by the Free Software Foundation, either version 2.1 of the   *
#    License, or (at your option) any later version.                        *
#                                                                           *
#    FreeCAD is distributed in the hope that it will be useful, but         *
#    WITHOUT ANY WARRANTY; without even the implied warranty of             *
#    MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See the GNU       *
#    Lesser General Public License for more details.                        *
#                                                                           *
#    You should have received a copy of the GNU Lesser General Public       *
#    License along with FreeCAD. If not, see                                *
#    <https://www.gnu.org/licenses/>.                                       *
#                                                                           *
# ***************************************************************************/

import FreeCAD as App
import Part
import os
import tempfile
import unittest

import UtilsAssembly
import JointObject
import Preferences


def _msg(text, end="\n"):
    """Write messages to the console including the line ending."""
    App.Console.PrintMessage(text + end)


class AssemblyTestBase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        """setUpClass()...
        This method is called upon instantiation of this test class.  Add code and objects here
        that are needed for the duration of the test() methods in this class.  In other words,
        set up the 'global' test environment here; use the `setUp()` method to set up a 'local'
        test environment.
        This method does not have access to the class `self` reference, but it
        is able to call static methods within this same class.
        """
        pass

    @classmethod
    def tearDownClass(cls):
        """tearDownClass()...
        This method is called prior to destruction of this test class.  Add code and objects here
        that cleanup the test environment after the test() methods in this class have been executed.
        This method does not have access to the class `self` reference.  This method
        is able to call static methods within this same class.
        """
        pass

    # Setup and tear down methods called before and after each unit test
    def setUp(self):
        """setUp()...
        This method is called prior to each `test()` method.  Add code and objects here
        that are needed for multiple `test()` methods.
        """
        doc_name = self.__class__.__name__
        if App.ActiveDocument:
            if App.ActiveDocument.Name != doc_name:
                App.newDocument(doc_name)
        else:
            App.newDocument(doc_name)
        App.setActiveDocument(doc_name)
        self.doc = App.ActiveDocument

        self.assembly = App.ActiveDocument.addObject("Assembly::AssemblyObject", "Assembly")
        if self.assembly:
            self.jointgroup = self.assembly.newObject("Assembly::JointGroup", "Joints")

        _msg("  Temporary document '{}'".format(self.doc.Name))

    def tearDown(self):
        """tearDown()...
        This method is called after each test() method. Add cleanup instructions here.
        Such cleanup instructions will likely undo those in the setUp() method.
        """
        App.closeDocument(self.doc.Name)


class TestCore(AssemblyTestBase):
    def test_component_count_for_link_array(self):
        source = self.doc.addObject("Part::Box", "ArraySource")
        array = self.assembly.newObject("App::Link", "Array")
        array.LinkedObject = source
        array.ElementCount = 3
        array.ShowElement = False
        self.doc.recompute()
        self.assertEqual(len(array.ElementList), 0)
        self.assertEqual(UtilsAssembly.number_of_components_in(self.assembly), 3)

        array.ShowElement = True
        self.doc.recompute()
        self.assertEqual(UtilsAssembly.number_of_components_in(self.assembly), 3)
        array.ElementList[1].Suppressed = True
        self.doc.recompute()
        self.assertEqual(UtilsAssembly.number_of_components_in(self.assembly), 2)
        array.ElementList[1].Suppressed = False
        self.doc.recompute()
        self.assertEqual(UtilsAssembly.number_of_components_in(self.assembly), 3)

    def test_child_visibility_does_not_touch_assembly(self):
        """GH-34523: hiding a component must not mark the assembly for a re-solve."""
        box1 = self.assembly.newObject("Part::Box", "Box1")
        box2 = self.assembly.newObject("Part::Box", "Box2")
        box2.Placement.Base.x = 20
        self.doc.recompute()
        box2.Visibility = False
        self.assertNotIn("Touched", self.assembly.State)
        self.assertEqual(self.doc.recompute(), 0)

    def test_generated_array_is_one_component(self):
        source = self.doc.addObject("Part::Box", "ArraySource")
        array = self.assembly.newObject("Part::LinkArrayLinear", "Array")
        array.LinkedObject = source
        array.Occurrences = 3
        self.doc.recompute()
        self.assertEqual(UtilsAssembly.number_of_components_in(self.assembly), 1)
        self.assertEqual(UtilsAssembly.getSubMovingParts(array, False), [array])
        self.assertEqual(UtilsAssembly.getObject((array, ["1.Face1"])), array)

    def test_suppressed_link_elements_are_not_movable(self):
        source = self.doc.addObject("Part::Box", "ArraySource")
        array = self.assembly.newObject("App::Link", "Array")
        array.LinkedObject = source
        array.ElementCount = 3
        self.doc.recompute()
        element = array.ElementList[1]
        element.Suppressed = True
        self.doc.recompute()
        self.assertNotIn(element, UtilsAssembly.getMovablePartsWithin(array))
        element.Suppressed = False
        self.doc.recompute()
        self.assertIn(element, UtilsAssembly.getMovablePartsWithin(array))

    def test_assembly_link_synchronizes_element_suppression(self):
        source = self.doc.addObject("Part::Box", "ArraySource")
        array = self.assembly.newObject("App::Link", "Array")
        array.LinkedObject = source
        array.ElementCount = 3
        array.ElementList[1].Suppressed = True
        parent = self.doc.addObject("Assembly::AssemblyObject", "ParentAssembly")
        instance = parent.newObject("Assembly::AssemblyLink", "Instance")
        instance.LinkedObject = self.assembly
        self.doc.recompute()
        local_array = next(obj for obj in instance.Group if obj.TypeId == "App::Link")
        self.assertTrue(local_array.ElementList[1].Suppressed)
        array.ElementList[1].Suppressed = False
        instance.touch()
        self.doc.recompute()
        self.assertFalse(local_array.ElementList[1].Suppressed)

    def test_assembly_link_maps_generated_array_joint(self):
        self._check_generated_array_joint("Face1")

    def test_assembly_link_maps_generated_array_whole_element_joint(self):
        self._check_generated_array_joint("")

    def _check_generated_array_joint(self, sub):
        source = self.doc.addObject("Part::Box", "ArraySource")
        array = self.assembly.newObject("Part::LinkArrayLinear", "Array")
        array.LinkedObject = source
        array.Occurrences = 3
        array.ShowElement = True
        self.doc.recompute()
        joint = self.jointgroup.newObject("App::FeaturePython", "Joint")
        JointObject.Joint(joint, 0)
        joint.Reference1 = (array.ElementList[1], [sub])
        joint.Reference2 = (array.ElementList[2], ["Face1"])
        parent = self.doc.addObject("Assembly::AssemblyObject", "ParentAssembly")
        instance = parent.newObject("Assembly::AssemblyLink", "Instance")
        instance.LinkedObject = self.assembly
        instance.Rigid = False
        self.doc.recompute()
        local_array = next(obj for obj in instance.Group if obj.TypeId == "App::Link")
        local_group = next(obj for obj in instance.Group if obj.TypeId == "Assembly::JointGroup")
        local_joint = local_group.Group[0]
        self.assertEqual(local_joint.Reference1, (local_array, ["1." + sub]))
        self.assertIsNotNone(local_array.getSubObject("1." + sub))

    def test_utils_assembly_calls_match_signatures(self):
        import ast

        module_dir = os.path.dirname(UtilsAssembly.__file__)
        with open(UtilsAssembly.__file__, encoding="utf-8") as f:
            signatures = {
                n.name: n.args for n in ast.parse(f.read()).body if isinstance(n, ast.FunctionDef)
            }
        problems = []
        for fname in sorted(os.listdir(module_dir)):
            if not fname.endswith(".py") or fname == "UtilsAssembly.py":
                continue
            with open(os.path.join(module_dir, fname), encoding="utf-8") as f:
                tree = ast.parse(f.read())
            for call in ast.walk(tree):
                func = getattr(call, "func", None)
                if not (
                    isinstance(call, ast.Call)
                    and isinstance(func, ast.Attribute)
                    and isinstance(func.value, ast.Name)
                    and func.value.id == "UtilsAssembly"
                ):
                    continue
                args = signatures.get(func.attr)
                if args is None:
                    problems.append(f"{fname}:{call.lineno} unknown {func.attr}")
                    continue
                if any(isinstance(a, ast.Starred) for a in call.args) or any(
                    k.arg is None for k in call.keywords
                ):
                    continue
                names = {a.arg for a in args.args + args.kwonlyargs}
                required = len(args.args) - len(args.defaults)
                too_many = len(call.args) > len(args.args) and args.vararg is None
                too_few = len(call.args) + len(call.keywords) < required
                bad_kw = args.kwarg is None and any(k.arg not in names for k in call.keywords)
                if too_many or too_few or bad_kw:
                    problems.append(f"{fname}:{call.lineno} {func.attr}")
        self.assertEqual(problems, [])

    def test_parent_placement_of_plain_object_is_identity(self):
        box = self.assembly.newObject("Part::Box", "Box")
        self.assertTrue(UtilsAssembly.getParentPlacementIfNeeded(box).isIdentity())

    def test_prevent_parallel_rotation_is_undone(self):
        box = self.assembly.newObject("Part::Box", "Box")
        box2 = self.assembly.newObject("Part::Box", "Box")
        box2.Placement = App.Placement(App.Vector(40, 50, 60), App.Rotation())
        ground = self.jointgroup.newObject("App::FeaturePython", "GroundedJoint")
        JointObject.GroundedJoint(ground, box2)
        joint = self.jointgroup.newObject("App::FeaturePython", "testJoint")
        JointObject.Joint(joint, 0)
        joint.Reference1 = (box2, ["Face6"])
        joint.Reference2 = (box, ["Face6"])
        joint.Proxy.updateJCSPlacements(joint)
        before = App.Placement(box.Placement)

        joint.Proxy.preventParallel(joint)
        self.assertFalse(box.Placement.isSame(before, 1e-6))

        joint.Proxy.undoPreSolve(joint)
        self.assertTrue(box.Placement.isSame(before, 1e-6))

    def test_generated_property_settings_record_references_and_distance(self):
        box = self.assembly.newObject("Part::Box", "Box")
        box2 = self.assembly.newObject("Part::Box", "Box")
        joint = self.jointgroup.newObject("App::FeaturePython", "testJoint")
        JointObject.Joint(joint, 0)
        joint.Reference1 = (box2, ["Face6"])
        joint.Reference2 = (box, ["Face6"])
        joint.Distance = 7

        commands = UtilsAssembly.generatePropertySettings(joint)

        self.assertIn("Reference1", commands)
        self.assertIn("Reference2", commands)
        self.assertIn("obj.Distance = 7.00000", commands)

    def test_generate_simulation_rejects_non_object(self):
        with self.assertRaises(TypeError):
            self.assembly.generateSimulation(5)

    def test_flexible_assembly_link_without_parent_assembly(self):
        link = self.doc.addObject("Assembly::AssemblyLink", "Orphan")
        link.Rigid = False
        link.Rigid = True
        self.assertTrue(link.Rigid)

    def test_slider_offset_change_keeps_position_along_slide_axis(self):
        box1 = self.assembly.newObject("Part::Box", "Box1")
        box2 = self.assembly.newObject("Part::Box", "Box2")
        self.doc.recompute()
        ground = self.jointgroup.newObject("App::FeaturePython", "GroundedJoint")
        JointObject.GroundedJoint(ground, box1)
        joint = self.jointgroup.newObject("App::FeaturePython", "Slider")
        JointObject.Joint(joint, JointObject.JointTypes.index("Slider"))
        joint.Proxy.setJointConnectors(
            joint, [[box1, ["Edge2", "Vertex1"]], [box2, ["Edge2", "Vertex1"]]]
        )
        box2.Placement = App.Placement(App.Vector(0, 35, 0), App.Rotation())

        joint.Offset2 = App.Placement()

        self.assertAlmostEqual(box2.Placement.Base.y, 35, places=6)
        self.assertAlmostEqual(box2.Placement.Base.x, 0, places=6)

    def test_redraw_joint_placements_ignores_placeholder_view_provider(self):
        from types import SimpleNamespace

        joint = SimpleNamespace(ViewObject=SimpleNamespace(Proxy=1))
        JointObject.Joint.redrawJointPlacements(None, joint)

    def test_joint_creation_never_moves_the_grounded_part(self):
        # The assembly built in setUp has no Type metadata, like documents not made by the command.
        grounded = self.assembly.newObject("Part::Box", "Grounded")
        grounded.Placement = App.Placement(App.Vector(50, 60, 70), App.Rotation(10, 20, 30))
        other = self.assembly.newObject("Part::Box", "Other")
        other.Placement = App.Placement(App.Vector(-40, 5, 15), App.Rotation(40, 50, 60))
        self.doc.recompute()
        ground = self.jointgroup.newObject("App::FeaturePython", "GroundedJoint")
        JointObject.GroundedJoint(ground, grounded)
        before = App.Placement(grounded.Placement)
        joint = self.jointgroup.newObject("App::FeaturePython", "Fixed")
        JointObject.Joint(joint, 0)

        joint.Proxy.setJointConnectors(
            joint, [[other, ["Face6", "Vertex7"]], [grounded, ["Face6", "Vertex7"]]]
        )

        self.assertTrue(grounded.Placement.isSame(before, 1e-6))
        self.assertTrue(other.Placement.isSame(grounded.Placement, 1e-6))

    def test_solve_far_from_the_origin_is_not_rejected(self):  # GH-29588 tolerance
        """Parts 10 m and 1 km from the origin: a valid solve passes the grounded-part check"""
        for far in (1.0e4, 1.0e6):
            base = App.Vector(far, -far, far)
            plate = self.assembly.newObject("Part::Box", "Plate")
            plate.Length, plate.Width, plate.Height = 60, 40, 2
            plate.Placement = App.Placement(base, App.Rotation(33, 21, 57))
            servo = self.assembly.newObject("Part::Box", "Servo")
            servo.Length, servo.Width, servo.Height = 32, 12, 3
            servo.Placement = App.Placement(
                base + App.Vector(300, 50, 30), App.Rotation(30, 40, 50)
            )
            self.doc.recompute()
            ground = self.jointgroup.newObject("App::FeaturePython", "GroundedJoint")
            JointObject.GroundedJoint(ground, plate)
            before = App.Placement(plate.Placement)
            joint = self.jointgroup.newObject("App::FeaturePython", "Fixed")
            JointObject.Joint(joint, 0)
            joint.Proxy.setJointConnectors(
                joint, [[servo, ["Face6", "Vertex2"]], [plate, ["Face6", "Vertex2"]]]
            )
            self.assertEqual(self.assembly.solve(), 0, far)
            self.assertTrue(plate.Placement.isSame(before, 1e-9), far)
            want = plate.Shape.Vertex2.Point
            got = servo.Shape.Vertex2.Point
            self.assertLess(got.distanceToPoint(want), 1e-6 * far, far)

    def test_conflicting_fixed_joints_do_not_move_the_grounded_part(self):  # GH-29588
        plate = self.assembly.newObject("Part::Box", "Plate")
        plate.Length, plate.Width, plate.Height = 60, 40, 2
        plate.Placement = App.Placement(App.Vector(5, 6, 7), App.Rotation())
        servo = self.assembly.newObject("Part::Box", "Servo")
        servo.Length, servo.Width, servo.Height = 32, 12, 3
        servo.Placement = App.Placement(App.Vector(100, 50, 30), App.Rotation(30, 40, 50))
        self.doc.recompute()
        ground = self.jointgroup.newObject("App::FeaturePython", "GroundedJoint")
        JointObject.GroundedJoint(ground, plate)
        before = App.Placement(plate.Placement)
        # Two Fixed joints on opposite corners of boxes of different size cannot both hold.
        for corner in ("Vertex2", "Vertex8"):
            joint = self.jointgroup.newObject("App::FeaturePython", "Fixed")
            JointObject.Joint(joint, 0)
            joint.Proxy.setJointConnectors(
                joint, [[servo, ["Face6", corner]], [plate, ["Face6", corner]]]
            )
            self.assembly.solve()
            self.assertTrue(plate.Placement.isSame(before, 1e-6), corner)

    def test_joint_offset_expression_leaves_no_link_touched(self):  # GH-27360
        sheet = self.doc.addObject("Spreadsheet::Sheet", "Sheet")
        sheet.set("A1", "7")
        boxes = [self.doc.addObject("Part::Box", name) for name in ("BoxA", "BoxB")]
        links = []
        for box in boxes:
            link = self.assembly.newObject("App::Link", "Link")
            link.LinkedObject = box
            links.append(link)
        links[1].Placement.Base = App.Vector(30, 5, 2)
        self.doc.recompute()
        ground = self.jointgroup.newObject("App::FeaturePython", "GroundedJoint")
        JointObject.GroundedJoint(ground, links[0])
        joint = self.jointgroup.newObject("App::FeaturePython", "Fixed")
        JointObject.Joint(joint, 0)
        joint.Proxy.setJointConnectors(
            joint, [[links[1], ["Face6", "Vertex7"]], [links[0], ["Face6", "Vertex7"]]]
        )
        joint.setExpression("Offset2.Base.z", "Sheet.A1")
        for value, z in (("7", -7), ("9", -9), ("9", -9)):
            sheet.set("A1", value)
            self.doc.recompute()
            touched = [o.Name for o in self.doc.Objects if "Touched" in o.State]
            self.assertEqual(touched, [], value)
            self.assertAlmostEqual(links[1].Placement.Base.z, z, 6)

    def test_grounded_rigid_group_preserves_member_placements_on_solve(self):  # GH-33867
        representative = self.assembly.newObject("Part::Box", "ARepresentative")
        grounded = self.assembly.newObject("Part::Box", "ZGrounded")
        representative.Placement.Base = App.Vector(10, 3, 2)
        grounded.Placement.Base = App.Vector(32, 7, 5)
        self.doc.recompute()

        ground = self.jointgroup.newObject("App::FeaturePython", "GroundedJoint")
        JointObject.GroundedJoint(ground, grounded)
        group = self.jointgroup.newObject("App::FeaturePython", "RigidGroupJoint")
        # The solver chooses the representative by internal name, independent of member order.
        JointObject.RigidGroupJoint(group, [grounded, representative])
        self.doc.recompute()

        self.assertLess(representative.Name, grounded.Name)
        before = [(part, App.Placement(part.Placement)) for part in (representative, grounded)]

        for suppressed in (False, True, False):
            group.Suppressed = suppressed
            self.doc.recompute()
            self.assertEqual(self.assembly.solve(), 0)
            for part, placement in before:
                with self.subTest(part=part.Name, suppressed=suppressed):
                    self.assertTrue(part.Placement.isSame(placement, 1e-6))

    def test_cylinder_stored_as_bspline_seats_on_its_real_axis(self):  # GH-34604
        import Part

        axis = App.Vector(1, 0, 0)
        plain = self.assembly.newObject("Part::Feature", "Plain")
        plain.Shape = Part.makeCylinder(5, 20, App.Vector(0, 0, 0), axis)
        spline = self.assembly.newObject("Part::Feature", "Spline")
        spline.Shape = plain.Shape.toNurbs()
        self.doc.recompute()
        self.assertEqual(spline.Shape.Faces[0].Surface.TypeId, "Part::GeomBSplineSurface")
        wanted = UtilsAssembly.findPlacement([plain, ["Face1", "Face1"]], ignoreVertex=True)
        found = UtilsAssembly.findPlacement([spline, ["Face1", "Face1"]], ignoreVertex=True)
        self.assertAlmostEqual(abs(found.Rotation.multVec(App.Vector(0, 0, 1)).dot(axis)), 1, 5)
        self.assertTrue(found.Base.isEqual(wanted.Base, 1e-4))

    def test_joint_in_doubly_nested_flexible_link_is_solved(self):  # GH-32171
        folder = tempfile.mkdtemp()

        def fresh(name):
            doc = App.newDocument(name)
            doc.saveAs(os.path.join(folder, name + ".FCStd"))
            asm = doc.addObject("Assembly::AssemblyObject", "Assembly")
            return doc, asm, asm.newObject("Assembly::JointGroup", "Joints")

        def ground(group, target):
            joint = group.newObject("App::FeaturePython", "Ground")
            JointObject.GroundedJoint(joint, target)

        def flexible_link(asm, linked):
            link = asm.newObject("Assembly::AssemblyLink", "Link")
            link.LinkedObject = linked
            link.Rigid = False
            return link

        sub, sub_asm, sub_joints = fresh("NestSub")
        box_a = sub_asm.newObject("Part::Box", "BoxA")
        box_b = sub_asm.newObject("Part::Box", "BoxB")
        sub.recompute()
        slider = sub_joints.newObject("App::FeaturePython", "Slider")
        JointObject.Joint(slider, JointObject.JointTypes.index("Slider"))
        slider.Proxy.setJointConnectors(
            slider, [[box_a, ["Edge2", "Vertex1"]], [box_b, ["Edge2", "Vertex1"]]]
        )
        sub_asm.solve()
        sub.save()

        top, top_asm, _ = fresh("NestTop")
        top_link = flexible_link(top_asm, sub_asm)
        top.save()

        grand, grand_asm, grand_joints = fresh("NestGrand")
        grand_link = flexible_link(grand_asm, top_asm)
        grand.recompute()
        elements = {}

        def collect(group):
            for child in group.Group:
                elements[child.Name] = child
                collect(child) if hasattr(child, "Group") else None

        collect(grand_link)
        ground(grand_joints, elements["BoxA"])
        grand.recompute()
        elements["BoxB"].Placement = App.Placement(App.Vector(20, 7, 3), App.Rotation())
        grand.recompute()
        grand_asm.solve()
        self.assertAlmostEqual(elements["BoxB"].Placement.Base.x, 0, places=4)
        self.assertAlmostEqual(elements["BoxB"].Placement.Base.z, 0, places=4)
        for name in ("NestGrand", "NestTop", "NestSub"):
            App.closeDocument(name)

    def test_joint_gate_accepts_datum_from_another_document(self):
        with tempfile.TemporaryDirectory() as tmp:
            parts = App.newDocument("GatePartsDoc")
            try:
                body = parts.addObject("PartDesign::Body", "Body")
                body.newObject("PartDesign::AdditiveBox", "Box")
                body.newObject("App::LocalCoordinateSystem", "LCS")
                parts.recompute()
                parts.saveAs(os.path.join(tmp, "Parts.FCStd"))
                self.doc.saveAs(os.path.join(tmp, "Assembly.FCStd"))
                link = self.assembly.newObject("App::Link", "ExternalBody")
                link.LinkedObject = body
                self.doc.recompute()

                gate = JointObject.MakeJointSelGate(None, self.assembly)

                self.assertTrue(gate.allow(self.doc, self.assembly, "ExternalBody.LCS."))
            finally:
                App.closeDocument(parts.Name)

    def test_default_dialog_dir_follows_the_last_used_path(self):
        general = App.ParamGet("User parameter:BaseApp/Preferences/General")
        previous = general.GetString("FileOpenSavePath", "")
        try:
            general.SetString("FileOpenSavePath", "/tmp/last_used")
            self.assertEqual(UtilsAssembly.getDefaultDialogDir(), "/tmp/last_used")
        finally:
            general.SetString("FileOpenSavePath", previous)

    def test_create_assembly(self):
        """Create an assembly."""
        operation = "Create Assembly Object"
        _msg("  Test '{}'".format(operation))
        self.assertTrue(self.assembly, "'{}' failed".format(operation))

    def test_create_jointGroup(self):
        """Create a joint group in an assembly."""
        operation = "Create JointGroup Object"
        _msg("  Test '{}'".format(operation))
        self.assertTrue(self.jointgroup, "'{}' failed".format(operation))

    def test_create_joint(self):
        """Create a joint in an assembly."""
        operation = "Create Joint Object"
        _msg("  Test '{}'".format(operation))

        joint = self.jointgroup.newObject("App::FeaturePython", "testJoint")
        self.assertTrue(joint, "'{}' failed (FeaturePython creation failed)".format(operation))
        JointObject.Joint(joint, 0)

        self.assertTrue(hasattr(joint, "JointType"), "'{}' failed".format(operation))

    def test_create_grounded_joint(self):
        """Create a grounded joint in an assembly."""
        operation = "Create Grounded Joint Object"
        _msg("  Test '{}'".format(operation))

        groundedjoint = self.jointgroup.newObject("App::FeaturePython", "testJoint")
        self.assertTrue(
            groundedjoint, "'{}' failed (FeaturePython creation failed)".format(operation)
        )

        box = self.assembly.newObject("Part::Box", "Box")

        JointObject.GroundedJoint(groundedjoint, box)

        self.assertTrue(
            hasattr(groundedjoint, "ObjectToGround"),
            "'{}' failed: No attribute 'ObjectToGround'".format(operation),
        )
        self.assertTrue(
            groundedjoint.ObjectToGround == box,
            "'{}' failed: ObjectToGround not set correctly.".format(operation),
        )

    def test_toggle_grounded_joint(self):
        """test grounding and ungrounding a part, added because of github.com/freecad/freecad/issues/28440"""
        operation = "Toggle Grounded Joint"
        _msg("  Test '{}'".format(operation))

        box = self.assembly.newObject("Part::Box", "Box")

        # ground the part
        groundedjoint = self.jointgroup.newObject("App::FeaturePython", "GroundedJoint")
        JointObject.GroundedJoint(groundedjoint, box)
        self.doc.recompute()

        # verify grounded
        self.assertTrue(
            hasattr(groundedjoint, "ObjectToGround"),
            "'{}' failed: No attribute 'ObjectToGround'".format(operation),
        )
        self.assertEqual(
            groundedjoint.ObjectToGround,
            box,
            "'{}' failed: ObjectToGround not set correctly".format(operation),
        )

        # unground the part
        self.doc.removeObject(groundedjoint.Name)
        self.doc.recompute()

        # verify no grounded joints remain in this part
        for joint in self.jointgroup.Group:
            if hasattr(joint, "ObjectToGround"):
                self.assertNotEqual(
                    joint.ObjectToGround,
                    box,
                    "'{}' failed: part still grounded after toggle".format(operation),
                )

    def test_find_placement(self):
        """Test find placement of joint."""
        operation = "Find placement"
        _msg("  Test '{}'".format(operation))

        joint = self.jointgroup.newObject("App::FeaturePython", "testJoint")
        JointObject.Joint(joint, 0)

        L = 2
        W = 3
        H = 7
        box = self.assembly.newObject("Part::Box", "Box")
        box.Length = L
        box.Width = W
        box.Height = H
        box.Placement = App.Placement(App.Vector(10, 20, 30), App.Rotation(15, 25, 35))

        # Step 0 : box with placement. No element selected
        ref = [box, ["", ""]]
        plc = joint.Proxy.findPlacement(joint, ref)
        targetPlc = App.Placement(App.Vector(), App.Rotation())
        self.assertTrue(plc.isSame(targetPlc, 1e-6), "'{}' failed - Step 0".format(operation))

        # Step 1 : box with placement. Face + Vertex
        ref = [box, ["Face6", "Vertex7"]]
        plc = joint.Proxy.findPlacement(joint, ref)
        targetPlc = App.Placement(App.Vector(L, W, H), App.Rotation())
        self.assertTrue(plc.isSame(targetPlc, 1e-6), "'{}' failed - Step 1".format(operation))

        # Step 2 : box with placement. Edge + Vertex
        ref = [box, ["Edge8", "Vertex8"]]
        plc = joint.Proxy.findPlacement(joint, ref)
        targetPlc = App.Placement(App.Vector(L, W, 0), App.Rotation(0, -90, 270))
        self.assertTrue(plc.isSame(targetPlc, 1e-6), "'{}' failed - Step 2".format(operation))

        # Step 3 : box with placement. Vertex
        ref = [box, ["Vertex3", "Vertex3"]]
        plc = joint.Proxy.findPlacement(joint, ref)
        targetPlc = App.Placement(App.Vector(0, W, H), App.Rotation())
        _msg("  plc '{}'".format(plc))
        _msg("  targetPlc '{}'".format(targetPlc))
        self.assertTrue(plc.isSame(targetPlc, 1e-6), "'{}' failed - Step 3".format(operation))

        # Step 4 : box with placement. Face
        ref = [box, ["Face2", "Face2"]]
        plc = joint.Proxy.findPlacement(joint, ref)
        targetPlc = App.Placement(App.Vector(L, W / 2, H / 2), App.Rotation(0, -90, 180))
        _msg("  plc '{}'".format(plc))
        _msg("  targetPlc '{}'".format(targetPlc))
        self.assertTrue(plc.isSame(targetPlc, 1e-6), "'{}' failed - Step 4".format(operation))

    def test_solve_assembly(self):
        """Test solving an assembly."""
        operation = "Solve assembly"
        _msg("  Test '{}'".format(operation))

        box = self.assembly.newObject("Part::Box", "Box")
        box.Length = 10
        box.Width = 10
        box.Height = 10
        box.Placement = App.Placement(App.Vector(10, 20, 30), App.Rotation(15, 25, 35))

        box2 = self.assembly.newObject("Part::Box", "Box")
        box2.Length = 10
        box2.Width = 10
        box2.Height = 10
        box2.Placement = App.Placement(App.Vector(40, 50, 60), App.Rotation(45, 55, 65))

        ground = self.jointgroup.newObject("App::FeaturePython", "GroundedJoint")
        JointObject.GroundedJoint(ground, box2)

        joint = self.jointgroup.newObject("App::FeaturePython", "testJoint")
        JointObject.Joint(joint, 0)

        refs = [
            [box2, ["Face6", "Vertex7"]],
            [box, ["Face6", "Vertex7"]],
        ]

        # The solve in joint creation is a preference: pin it so the test is deterministic.
        pref = Preferences.preferences()
        previous = pref.GetBool("SolveInJointCreation", True)
        pref.SetBool("SolveInJointCreation", True)
        try:
            joint.Proxy.setJointConnectors(joint, refs)
        finally:
            pref.SetBool("SolveInJointCreation", previous)

        self.assertTrue(box.Placement.isSame(box2.Placement, 1e-6), "'{}'".format(operation))

    def test_rack_pinion_with_slider_offset(self):
        """Rack and pinion joint whose rack slider has a yaw offset, see
        github.com/freecad/freecad/issues/17563"""
        operation = "Rack and pinion with slider offset"
        _msg("  Test '{}'".format(operation))

        ground = self.assembly.newObject("Part::Box", "Ground")
        ground.Length = 200
        ground.Width = 200
        ground.Height = 10

        rack = self.assembly.newObject("Part::Box", "Rack")
        rack.Length = 10
        rack.Width = 100
        rack.Height = 10
        rack.Placement.Base = App.Vector(50, 0, 10)

        pinion = self.assembly.newObject("Part::Cylinder", "Pinion")
        pinion.Radius = 10
        pinion.Height = 10
        pinion.Placement.Base = App.Vector(30, 50, 10)
        self.doc.recompute()

        # Attach to real faces, but specify the JCS explicitly so the test does
        # not depend on OpenCASCADE's orientation of those faces.
        along_rack = App.Rotation(App.Vector(1, 0, 0), -90)
        yaw_offset = App.Rotation(App.Vector(0, 0, 1), -90)

        slider = self.jointgroup.newObject("App::FeaturePython", "Slider")
        JointObject.Joint(slider, JointObject.JointTypes.index("Slider"))
        slider.Detach1 = True
        slider.Detach2 = True
        slider.Reference1 = (ground, ["Face1"])
        slider.Reference2 = (rack, ["Face1"])
        slider.Placement1 = App.Placement(App.Vector(), along_rack)
        slider.Placement2 = App.Placement(App.Vector(), along_rack * yaw_offset)

        rackPinion = self.jointgroup.newObject("App::FeaturePython", "RackPinion")
        JointObject.Joint(rackPinion, JointObject.JointTypes.index("RackPinion"))
        rackPinion.Detach1 = True
        rackPinion.Reference1 = (rack, ["Face1"])
        rackPinion.Reference2 = (pinion, ["Face1"])
        rackPinion.Placement1 = App.Placement(App.Vector(), along_rack)
        rackPinion.Distance = 10

        self.doc.recompute()

        slider_axis = UtilsAssembly.getJcsGlobalPlc(
            slider.Placement2, slider.Reference2
        ).Rotation.multVec(App.Vector(0, 0, 1))
        rack_axis = UtilsAssembly.getJcsGlobalPlc(
            rackPinion.Placement1, rackPinion.Reference1
        ).Rotation.multVec(App.Vector(0, 0, 1))
        self.assertLess(slider_axis.cross(rack_axis).Length, 1e-7)

        # The rack and pinion joint must reach the solver: it is silently dropped when
        # the rack cannot be identified from its slider. Look for its pitchRadius field
        # rather than its type name, which the solver derives from the compiler-specific
        # typeid name and is only readable with MSVC.
        with tempfile.TemporaryDirectory() as temp_dir:
            fileName = os.path.join(temp_dir, "rackPinion.asmt")
            self.assembly.exportAsASMT(fileName)
            with open(fileName) as asmt:
                content = asmt.read()
        self.assertIn(
            "pitchRadius",
            content,
            "'{}' failed - joint not exported; slider state: {}, rack-pinion state: {}; "
            "exported assembly: {}".format(
                operation, slider.State, rackPinion.State, content[-2500:]
            ),
        )

    def _point(self, sub):
        shape = Part.getShape(self.assembly, sub, App.Matrix(), True)
        self.assertGreater(len(shape.Vertexes), 0, sub)
        return shape.Vertexes[0].Point

    def _component(self, full):
        comp, rel = UtilsAssembly.getComponentReference(self.assembly, self.assembly, full)
        self.assertIsNotNone(comp, full)
        return comp, rel

    def _assert_marker(self, full, vertex_rel=None):
        comp, rel = self._component(full)
        if vertex_rel is None:
            vertex_rel = rel
        ref = (comp, [rel, vertex_rel])
        marker = UtilsAssembly.getJcsGlobalPlc(UtilsAssembly.findPlacement(ref), ref)
        gap = (marker.Base - self._point(full)).Length
        self.assertLess(gap, 1e-6, "marker gap {:.4f} mm".format(gap))
        return comp, rel, ref

    def _fixed_to_target(self, target, comp, rel, vertex_rel=None):
        ground = self.jointgroup.newObject("App::FeaturePython", "GroundedJoint")
        JointObject.GroundedJoint(ground, target)
        joint = self.jointgroup.newObject("App::FeaturePython", "FixedJoint")
        JointObject.Joint(joint, 0)
        target_comp, target_rel = self._component(target.Name + ".Vertex1")
        if vertex_rel is None:
            vertex_rel = rel
        joint.Proxy.setJointConnectors(
            joint,
            [(target_comp, [target_rel, target_rel]), (comp, [rel, vertex_rel])],
        )
        self.doc.recompute()
        self.assertEqual(self.assembly.solve(), 0)

    def _box(self, parent, name, length, width, height, placement):
        maker = parent.newObject if hasattr(parent, "newObject") else parent.addObject
        box = maker("Part::Box", name)
        box.Length = length
        box.Width = width
        box.Height = height
        box.Placement = placement
        return box

    def _linear_array(self, linked, occurrences, offset, spacing=False):
        array = self.assembly.newObject("Part::LinkArrayLinear", "Array")
        array.LinkedObject = linked
        array.Occurrences = occurrences
        array.Offset = offset
        array.ShowElement = True
        if spacing:
            array.Mode = "Spacing"
        return array

    def _move(self, obj, placement):
        if hasattr(self.doc, "commitCompatibilityMutation"):

            def mutate():
                obj.Placement = placement
                return True

            committed = self.doc.commitCompatibilityMutation(
                mutate, structural=True, recompute=True
            )
            self.assertTrue(committed["committed"], committed)
        else:
            obj.Placement = placement
        self.doc.recompute()
        self.assertEqual(self.assembly.solve(), 0)

    def _assert_stored(self, true, target, ref, limit, solved_limit=None):
        stored = UtilsAssembly.getJcsGlobalPlc(self.doc.getObject("FixedJoint").Placement2, ref)
        gap = (stored.Base - true).Length
        self.assertLess(gap, limit, "stored gap {:.4f} mm".format(gap))
        solved_limit = limit if solved_limit is None else solved_limit
        solved = (true - self._point(target.Name + ".Vertex1")).Length
        self.assertLess(solved, solved_limit, "solved gap {:.4f} mm".format(solved))

    def _circle(self, face_sub):
        edge = Part.getShape(self.assembly, face_sub, App.Matrix(), True).getElement("Edge1")
        self.assertEqual(edge.Curve.TypeId, "Part::GeomCircle", face_sub)
        return edge.Curve.Location

    def _axes(self, face_full):
        dot = face_full.rfind(".")
        shape = Part.getShape(self.assembly, face_full[: dot + 1], App.Matrix(), True)
        face = shape.getElement(face_full[dot + 1 :])
        edge = face.getElement("Edge2")
        self.assertEqual(edge.Curve.TypeId, "Part::GeomBSplineCurve", face_full)
        axes = [
            other.Surface
            for other in shape.Faces
            if other.Surface.TypeId == "Part::GeomCylinder"
            and any(
                item.Curve.TypeId == "Part::GeomBSplineCurve"
                and item.CenterOfGravity == edge.CenterOfGravity
                and item.Length == edge.Length
                for item in other.Edges
            )
        ]
        line1 = Part.Line(axes[0].Center, axes[0].Center + axes[0].Axis)
        line2 = Part.Line(axes[1].Center, axes[1].Center + axes[1].Axis)
        point = line1.intersect(line2, Part.Precision.confusion())[0]
        return App.Vector(point.X, point.Y, point.Z)

    def test_link_array_fixed_joint_uses_inner_source_placement_once(self):
        _msg("  Test 'Link array joint matches inner source placement'")
        sub = self.doc.addObject("Assembly::AssemblyObject", "Sub")
        sub.newObject("Assembly::JointGroup", "SubJoints")
        source = self._box(
            sub,
            "Source",
            10,
            20,
            30,
            App.Placement(App.Vector(0, 40, 15), App.Rotation(App.Vector(0, 0, 1), 90)),
        )
        array = self._linear_array(sub, 2, 100)
        target = self._box(
            self.assembly,
            "Target",
            10,
            20,
            30,
            App.Placement(App.Vector(0, 200, 0), App.Rotation()),
        )
        plain = self.assembly.newObject("App::Link", "Plain")
        plain.LinkedObject = sub
        plain.Placement = App.Placement(App.Vector(0, -80, 0), App.Rotation())
        self.doc.recompute()

        element = array.ElementList[1]
        self.assertGreater(element.Placement.Base.x, 50)
        full = "{}.{}.Sub.Source.Vertex1".format(array.Name, element.Name)
        comp, rel, _ref = self._assert_marker(full)
        edge_comp, edge_rel = self._component(
            "{}.{}.Sub.Source.Edge1".format(array.Name, element.Name)
        )
        edge_ref = (edge_comp, [edge_rel, rel])
        edge_marker = UtilsAssembly.getJcsGlobalPlc(UtilsAssembly.findPlacement(edge_ref), edge_ref)
        edge_gap = (edge_marker.Base - self._point(full)).Length
        self.assertLess(edge_gap, 1e-6, "marker gap {:.4f} mm".format(edge_gap))
        plain_full = "Plain.Sub.Source.Vertex1"
        _plain_comp, _plain_rel, plain_ref = self._assert_marker(plain_full)
        self.assertEqual(UtilsAssembly.getObject(plain_ref).Name, source.Name)

        self._fixed_to_target(target, comp, rel)
        solved = (self._point(full) - self._point(target.Name + ".Vertex1")).Length
        self.assertLess(solved, 1e-5, "solved gap {:.4f} mm".format(solved))

    def test_link_array_fixed_joint_ignores_source_object_placement(self):
        _msg("  Test 'Link array joint ignores source object placement'")
        source = self._box(
            self.doc, "Source", 10, 20, 30, App.Placement(App.Vector(0, 80, 15), App.Rotation())
        )
        array = self._linear_array(source, 2, 100)
        target = self._box(
            self.assembly,
            "Target",
            10,
            20,
            30,
            App.Placement(App.Vector(0, 200, 0), App.Rotation()),
        )
        plain = self.assembly.newObject("App::Link", "Plain")
        plain.LinkedObject = source
        self.doc.recompute()

        element = array.ElementList[1]
        full = "{}.{}.{}.Vertex1".format(array.Name, element.Name, source.Name)
        comp, rel, _ref = self._assert_marker(full)
        self._assert_marker(plain.Name + ".Vertex1")

        self._fixed_to_target(target, comp, rel)
        solved = (self._point(full) - self._point(target.Name + ".Vertex1")).Length
        self.assertLess(solved, 1e-5, "solved gap {:.4f} mm".format(solved))

    def test_link_array_joint_follows_moved_inner_body(self):
        _msg("  Test 'Link array joint follows a moved inner body'")
        sub = self.doc.addObject("Assembly::AssemblyObject", "Sub")
        sub.newObject("Assembly::JointGroup", "SubJoints")
        inner = self._box(
            sub, "InnerBox", 10, 10, 10, App.Placement(App.Vector(0, 30, 0), App.Rotation())
        )
        array = self._linear_array(sub, 3, 120, spacing=True)
        target = self._box(self.assembly, "Target", 20, 20, 20, App.Placement())
        self.doc.recompute()

        full = "{}.{}.Sub.InnerBox.Vertex1".format(array.Name, array.ElementList[1].Name)
        comp, rel, ref = self._assert_marker(full)
        self._fixed_to_target(target, comp, rel)
        self._assert_stored(self._point(full), target, ref, 1e-6)

        self._move(inner, App.Placement(App.Vector(0, 70, 0), App.Rotation()))
        self._assert_stored(self._point(full), target, ref, 1e-6)

    def test_link_array_joint_follows_moved_inner_cylinder_bottom(self):
        _msg("  Test 'Link array joint follows a moved cylinder bottom circle'")
        sub = self.doc.addObject("Assembly::AssemblyObject", "Sub")
        sub.newObject("Assembly::JointGroup", "SubJoints")
        inner = sub.newObject("Part::Cylinder", "InnerCyl")
        inner.Radius = 5
        inner.Height = 10
        inner.Placement = App.Placement(App.Vector(0, 30, 0), App.Rotation())
        array = self._linear_array(sub, 3, 120, spacing=True)
        target = self._box(self.assembly, "Target", 20, 20, 20, App.Placement())
        self.doc.recompute()

        bottom_index = None
        bottom_face = None
        for index, face in enumerate(inner.Shape.Faces, 1):
            if face.Surface.TypeId != "Part::GeomPlane":
                continue
            if bottom_face is None or face.CenterOfGravity.z < bottom_face.CenterOfGravity.z:
                bottom_face = face
                bottom_index = index
        self.assertEqual(len(bottom_face.Edges), 1)
        self.assertEqual(bottom_face.getElement("Edge1").Curve.TypeId, "Part::GeomCircle")
        self.assertNotEqual(inner.Shape.getElement("Edge1").Curve.TypeId, "Part::GeomCircle")

        element = array.ElementList[1]
        face_full = "{}.{}.Sub.InnerCyl.Face{}".format(array.Name, element.Name, bottom_index)
        comp, face_rel = self._component(face_full)
        _edge_comp, edge_rel = self._component(
            "{}.{}.Sub.InnerCyl.Edge1".format(array.Name, element.Name)
        )
        self.assertTrue(face_rel.endswith("Face{}".format(bottom_index)), face_rel)
        self.assertTrue(edge_rel.endswith("Edge1"), edge_rel)
        ref = (comp, [face_rel, edge_rel])
        marker = UtilsAssembly.getJcsGlobalPlc(UtilsAssembly.findPlacement(ref), ref)
        gap = (marker.Base - self._circle(face_full)).Length
        self.assertLess(gap, 1e-6, "marker gap {:.4f} mm".format(gap))

        self._fixed_to_target(target, comp, face_rel, edge_rel)
        self._assert_stored(self._circle(face_full), target, ref, 1e-6)
        self._move(inner, App.Placement(App.Vector(0, 70, 0), App.Rotation()))
        self._assert_stored(self._circle(face_full), target, ref, 1e-6)

    def test_link_array_joint_follows_moved_cylinder_intersection(self):
        _msg("  Test 'Link array joint follows a moved cylinder intersection'")
        sub = self.doc.addObject("Assembly::AssemblyObject", "Sub")
        sub.newObject("Assembly::JointGroup", "SubJoints")
        inner = sub.newObject("Part::Feature", "Fusion")
        inner.Shape = Part.makeCylinder(5, 40).fuse(
            Part.makeCylinder(8, 40, App.Vector(-20, 0, 20), App.Vector(1, 0, 0))
        )
        inner.Placement = App.Placement(App.Vector(0, 30, 0), App.Rotation())
        array = self._linear_array(sub, 2, 100)
        target = self._box(self.assembly, "Target", 20, 20, 20, App.Placement())
        self.doc.recompute()

        full = "{}.{}.Sub.Fusion.Face1".format(array.Name, array.ElementList[1].Name)
        comp, rel = self._component(full)
        _edge_comp, edge_rel = self._component(full.replace("Face1", "Edge2"))
        ref = (comp, [rel, edge_rel])
        marker = UtilsAssembly.getJcsGlobalPlc(UtilsAssembly.findPlacement(ref), ref)
        gap = (marker.Base - self._axes(full)).Length
        self.assertLess(gap, 1e-6, "marker gap {:.4f} mm".format(gap))
        self._fixed_to_target(target, comp, rel, edge_rel)
        self._assert_stored(self._axes(full), target, ref, 1e-6)
        self._move(inner, App.Placement(App.Vector(0, 70, 0), App.Rotation()))
        self._assert_stored(self._axes(full), target, ref, 1e-6)

    def _check_pattern_array_joint(self, kind):
        _msg("  Test 'Link array joint on a {} pattern'".format(kind.lower()))
        sub = self.doc.addObject("Assembly::AssemblyObject", "Sub")
        sub.newObject("Assembly::JointGroup", "SubJoints")
        rotation = App.Rotation(App.Vector(0, 0, 1), 90)
        inner = self._box(
            sub, "InnerBox", 10, 10, 10, App.Placement(App.Vector(0, 30, 15), rotation)
        )
        array = self.assembly.newObject("Part::LinkArray" + kind, "Array")
        array.LinkedObject = sub
        array.ShowElement = True
        if kind == "Circular":
            array.Axis = (None, ["Z_Axis"])
            array.BinormalAxis = (None, ["Y_Axis"])
        elif kind in ("Path", "Point"):
            pattern = self.doc.addObject("Part::Feature", "Pattern")
            pattern.Shape = Part.makePolygon([App.Vector(), App.Vector(120, 0, 0)])
            if kind == "Path":
                array.Path = (pattern, ["Edge1"])
                array.Count = 2
            else:
                array.PointObject = pattern
        target = self._box(self.assembly, "Target", 20, 20, 20, App.Placement())
        self.doc.recompute()

        self.assertGreaterEqual(len(array.ElementList), 2)
        element = array.ElementList[1]
        self.assertFalse(element.Placement.isIdentity())
        full = "{}.{}.Sub.InnerBox.Vertex1".format(array.Name, element.Name)
        comp, rel, ref = self._assert_marker(full)
        self._fixed_to_target(target, comp, rel)
        solved = (self._point(full) - self._point(target.Name + ".Vertex1")).Length
        self.assertLess(solved, 1e-5, "solved gap {:.4f} mm".format(solved))
        self._move(inner, App.Placement(App.Vector(0, 70, 15), rotation))
        self._assert_stored(self._point(full), target, ref, 1e-6, 1e-5)

    def test_link_array_joint_on_polar_pattern(self):
        self._check_pattern_array_joint("Polar")

    def test_link_array_joint_on_circular_pattern(self):
        self._check_pattern_array_joint("Circular")

    def test_link_array_joint_on_path_pattern(self):
        self._check_pattern_array_joint("Path")

    def test_link_array_joint_on_point_pattern(self):
        self._check_pattern_array_joint("Point")

    def test_distance_joint_swap_moves_offsets_and_detach(self):
        """The canonical line-first swap done by the solver carries Offset and Detach along."""
        box = self.assembly.newObject("Part::Box", "Box")
        cyl = self.assembly.newObject("Part::Cylinder", "Cylinder")
        cyl.Placement = App.Placement(App.Vector(30, 0, 0), App.Rotation())
        self.doc.recompute()
        ground = self.jointgroup.newObject("App::FeaturePython", "GroundedJoint")
        JointObject.GroundedJoint(ground, box)
        joint = self.jointgroup.newObject("App::FeaturePython", "DistJoint")
        JointObject.Joint(joint, 5)  # Distance
        # circle edge first, line edge second: the solver reorders to line first
        circle = next(
            "Edge{}".format(i + 1)
            for i, e in enumerate(cyl.Shape.Edges)
            if e.Curve.TypeId == "Part::GeomCircle"
        )
        line = next(
            "Edge{}".format(i + 1)
            for i, e in enumerate(box.Shape.Edges)
            if e.Curve.TypeId == "Part::GeomLine"
        )
        offset = App.Placement(App.Vector(0, 0, 5), App.Rotation())
        joint.Offset1 = offset
        joint.Detach2 = True
        joint.Reference1 = [cyl, [circle, circle]]
        joint.Reference2 = [box, [line, line]]
        joint.Placement1 = App.Placement()
        joint.Placement2 = App.Placement()
        self.assembly.solve()
        self.assertEqual(joint.Reference1[0], box)
        self.assertTrue(joint.Offset2.isSame(offset, 1e-9))
        self.assertTrue(joint.Offset1.isIdentity())
        self.assertTrue(joint.Detach1)
        self.assertFalse(joint.Detach2)

    def test_solve_refreshes_measures_of_moved_parts(self):
        """A measure between assembly parts follows the parts after the solver moved them."""
        box1 = self.assembly.newObject("Part::Box", "Box1")
        box2 = self.assembly.newObject("Part::Box", "Box2")
        box2.Placement = App.Placement(App.Vector(30, 0, 0), App.Rotation())
        self.doc.recompute()
        ground = self.jointgroup.newObject("App::FeaturePython", "GroundedJoint")
        JointObject.GroundedJoint(ground, box1)
        joint = self.jointgroup.newObject("App::FeaturePython", "DistJoint")
        JointObject.Joint(joint, 5)  # Distance
        measure = self.doc.addObject("Measure::MeasureDistance", "Measure")
        measure.Element1 = (box1, ["Face2"])
        measure.Element2 = (box2, ["Face1"])
        self.doc.recompute()
        joint.Reference1 = [box1, ["Face2", "Vertex5"]]
        joint.Reference2 = [box2, ["Face1", "Vertex1"]]
        joint.Placement1 = joint.Proxy.findPlacement(joint, joint.Reference1)
        joint.Placement2 = joint.Proxy.findPlacement(joint, joint.Reference2)
        joint.Distance = 7
        self.doc.recompute()
        self.assembly.solve()
        gap = box1.Shape.Faces[1].distToShape(box2.Shape.Faces[0])[0]
        self.assertAlmostEqual(gap, 7, places=4)
        self.assertAlmostEqual(measure.Distance.Value, gap, places=4)
        joint.Distance = 12
        self.doc.recompute()
        gap = box1.Shape.Faces[1].distToShape(box2.Shape.Faces[0])[0]
        self.assertAlmostEqual(gap, 12, places=4)
        self.assertAlmostEqual(measure.Distance.Value, gap, places=4)

    def _bom_with_note(self, columns):
        box = self.assembly.newObject("Part::Box", "Box")
        bom = self.doc.addObject("Assembly::BomObject", "Bom")
        bom.columnsNames = columns
        self.doc.recompute()
        col = "ABCDEF"[columns.index("Notes")]
        bom.set(col + "3", "PN-1")
        self.doc.recompute()
        return box, bom, col + "3"

    def test_bom_custom_cells_follow_a_renamed_part(self):
        box, bom, cell = self._bom_with_note(["Index", "Name", "Quantity", "Notes"])
        box.Label = "Renamed"
        bom.touch()
        self.doc.recompute()
        self.assertEqual(bom.get("B3"), "Renamed")
        self.assertEqual(bom.get(cell), "PN-1")

    def test_bom_custom_cells_without_name_column(self):
        box, bom, cell = self._bom_with_note(["Index", "Quantity", "Notes"])
        box.Label = "Renamed"
        bom.touch()
        self.doc.recompute()
        self.assertEqual(bom.get(cell), "PN-1")

    def _lcs_in_scaled_link_gap(self, scale):
        ground = self.assembly.newObject("Part::Box", "Ground")
        part = self.doc.addObject("App::Part", "Src")
        lcs = part.newObject("PartDesign::CoordinateSystem", "LCS")
        lcs.Placement = App.Placement(App.Vector(1, 0, 0), App.Rotation())
        link = self.assembly.newObject("App::Link", "Link")
        link.LinkedObject = part
        link.ScaleVector = scale
        link.Placement = App.Placement(App.Vector(10, 0, 0), App.Rotation())
        self.doc.recompute()
        ground_joint = self.jointgroup.newObject("App::FeaturePython", "GroundedJoint")
        JointObject.GroundedJoint(ground_joint, ground)
        joint = self.jointgroup.newObject("App::FeaturePython", "Fixed")
        JointObject.Joint(joint, 0)
        pref = Preferences.preferences()
        previous = pref.GetBool("SolveInJointCreation", True)
        pref.SetBool("SolveInJointCreation", True)
        try:
            joint.Proxy.setJointConnectors(
                joint, [[ground, ["Vertex1", "Vertex1"]], [link, ["LCS.", "LCS."]]]
            )
        finally:
            pref.SetBool("SolveInJointCreation", previous)
        self.assembly.solve()
        lcs_world = link.getSubObject("LCS.", 1, App.Matrix(), True)[1].multiply(App.Vector())
        target = ground.Shape.Vertexes[0].Point
        return (lcs_world - target).Length

    def test_joint_on_lcs_in_mirrored_link_lands_on_the_mirrored_origin(self):
        self.assertLess(self._lcs_in_scaled_link_gap(App.Vector(-1, 1, 1)), 1e-6)

    def test_joint_on_lcs_in_scaled_link_lands_on_the_scaled_origin(self):
        self.assertLess(self._lcs_in_scaled_link_gap(App.Vector(2, 2, 2)), 1e-6)

    def test_displayed_jcs_follows_the_scale_of_its_link(self):
        part = self.doc.addObject("App::Part", "Src")
        lcs = part.newObject("PartDesign::CoordinateSystem", "LCS")
        lcs.Placement = App.Placement(App.Vector(1, 0, 0), App.Rotation())
        link = self.assembly.newObject("App::Link", "Link")
        link.LinkedObject = part
        link.ScaleVector = App.Vector(-1, 1, 1)
        link.Placement = App.Placement(App.Vector(10, 0, 0), App.Rotation())
        self.doc.recompute()
        plc = UtilsAssembly.getJcsGlobalPlc(App.Placement(), [link, ["LCS."]])
        self.assertAlmostEqual(plc.Base.x, 9, places=6)
