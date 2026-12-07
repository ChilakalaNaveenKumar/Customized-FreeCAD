# SPDX-License-Identifier: LGPL-2.1-or-later
# SPDX-FileCopyrightText: 2026 The FreeCAD project association AISBL
# SPDX-FileNotice: Part of the FreeCAD project.

################################################################################
#                                                                              #
#   FreeCAD is free software: you can redistribute it and/or modify            #
#   it under the terms of the GNU Lesser General Public License as             #
#   published by the Free Software Foundation, either version 2.1              #
#   of the License, or (at your option) any later version.                     #
#                                                                              #
#   FreeCAD is distributed in the hope that it will be useful,                 #
#   but WITHOUT ANY WARRANTY; without even the implied warranty                #
#   of MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.                    #
#   See the GNU Lesser General Public License for more details.                #
#                                                                              #
#   You should have received a copy of the GNU Lesser General Public           #
#   License along with FreeCAD. If not, see https://www.gnu.org/licenses       #
#                                                                              #
################################################################################

__title__ = "FEM App security unit tests"

__title__ = "FEM robustness regression tests"

import io
import types
import unittest

import FreeCAD

from .support_utils import fcc_print


class TestExamplesUnknownSolver(unittest.TestCase):
    def setUp(self):
        self.doc_name = self.__class__.__name__

    def tearDown(self):
        for name in list(FreeCAD.listDocuments()):
            FreeCAD.closeDocument(name)

    def test_examples_with_unknown_solver_type(self):
        # an unknown solver type must give a warning, not an unbound variable
        import pkgutil
        import importlib
        import femexamples

        failed = []
        for info in pkgutil.iter_modules(femexamples.__path__):
            module = importlib.import_module("femexamples." + info.name)
            if not hasattr(module, "setup") or info.name == "manager":
                continue
            doc = FreeCAD.newDocument(self.doc_name)
            try:
                module.setup(doc=doc, solvertype="not_a_solver", test_mode=True)
            except (UnboundLocalError, NameError) as e:
                failed.append("{}: {}".format(info.name, e))
            except Exception:
                # other failures (e.g. GUI only code) are not the subject here
                pass
            FreeCAD.closeDocument(doc.Name)
        fcc_print(failed)
        self.assertEqual(failed, [])

    def test_examples_set_up_without_gui(self):
        import importlib
        import pkgutil

        import femexamples

        failed = []
        for info in pkgutil.iter_modules(femexamples.__path__):
            if info.name in ("manager", "examplesgui", "meshes"):
                continue
            module = importlib.import_module("femexamples." + info.name)
            if not hasattr(module, "setup"):
                continue
            doc = FreeCAD.newDocument(self.doc_name)
            try:
                try:
                    module.setup(doc=doc, test_mode=True)
                except TypeError:
                    module.setup(doc=doc)
            except Exception as e:
                failed.append("{}: {}".format(info.name, e))
            FreeCAD.closeDocument(doc.Name)
        fcc_print(failed)
        self.assertEqual(failed, [])

    def test_example_manager_names_exist(self):
        import importlib
        import re
        import inspect
        from femexamples import manager

        source = inspect.getsource(manager.setup_all) + inspect.getsource(manager.run_all)
        for name in set(re.findall(r'run_example\("([^"]+)"', source)):
            importlib.import_module("femexamples." + name)


class TestWriters(unittest.TestCase):
    def tearDown(self):
        for name in list(FreeCAD.listDocuments()):
            FreeCAD.closeDocument(name)

    def test_ccx_tie_surface_with_faces_and_edges_in_one_list(self):
        from femsolver.calculix import write_constraint_tie

        tie = types.SimpleNamespace(
            Name="Tie", ReversedSlave=[False, False], ReversedMaster=[False]
        )
        femobj = {
            "TieSlaveFaces": [(None, [3, 4], False), (None, [(7, 2), (8, 3)], True)],
            "TieMasterFaces": [(None, [(1, 1)], True)],
        }
        out = io.StringIO()
        write_constraint_tie.write_meshdata_constraint(out, femobj, tie, None)
        self.assertEqual(
            out.getvalue().split("\n"),
            [
                "*SURFACE, NAME=TIE_DEPTie",
                "3,S2",
                "4,S2",
                "7,S2",
                "8,S3",
                "*SURFACE, NAME=TIE_INDTie",
                "1,S1",
                "",
            ],
        )

    def test_elmer_flow_gravity_follows_a_self_weight_constraint(self):
        from femsolver.elmer.equations.flow_writer import Flowwriter

        calls = []
        gravity = FreeCAD.Units.Quantity("9810 mm/s^2")

        def writer(selfweights):
            return types.SimpleNamespace(
                constsdef={"Gravity": gravity},
                convert=lambda quantity, unit: float(FreeCAD.Units.Quantity(quantity).Value) / 1e3,
                getMember=lambda _: selfweights,
                constant=lambda key, value: calls.append(value),
            )

        selfweight = types.SimpleNamespace(
            GravityAcceleration=gravity, GravityDirection=FreeCAD.Vector(0, 0, -1)
        )
        Flowwriter(writer([selfweight]), None).handleFlowConstants()
        Flowwriter(writer([]), None).handleFlowConstants()
        self.assertEqual(calls, [(0.0, 0.0, -1.0, 9.81), (0.0, -1.0, 0.0, 9.81)])

    def test_elmer_body_and_boundary_names_must_differ(self):
        from femsolver.elmer import sifio

        builder = sifio.Builder()
        builder.material("Solid1", "Density", 1.0)
        builder.boundary("Face1", "Potential", 1.0)
        self.assertEqual(builder.getDuplicateNames(), [])
        builder.boundary("solid1", "Potential", 0.0)
        self.assertEqual(sorted(builder.getDuplicateNames()), ["Solid1", "solid1"])

    def test_elmer_references_of_the_same_object_are_all_used(self):
        from femsolver.elmer.writer import Writer

        box, other = object(), object()
        obj = types.SimpleNamespace(
            References=[(box, ("Face1",)), (box, ("Face2", "Face3")), (other, ("Face1",))]
        )
        writer = Writer.__new__(Writer)
        self.assertEqual(writer.getReferenceNames(obj), ["Face1", "Face2", "Face3"])
        self.assertEqual(writer.getReferenceNames(types.SimpleNamespace(References=[])), [])

    def test_elmer_flux_is_solved_after_the_equation_it_reads(self):
        import ObjectsFem

        doc = FreeCAD.newDocument("ElmerOrder")
        solver = ObjectsFem.makeSolverElmer(doc, "Elmer")
        flux = ObjectsFem.makeEquationFlux(doc, solver)
        heat = ObjectsFem.makeEquationHeat(doc, solver)
        # sifio writes the highest priority first
        self.assertLess(flux.Priority, heat.Priority)

    def test_ccx_fluid_network_with_excluded_bending_stiffness(self):
        from femsolver.calculix import write_mesh

        class Mesh:
            def writeABAQUS(self, *args, **kwargs):
                self.kwargs = kwargs

        mesh = Mesh()
        writer = types.SimpleNamespace(
            solver_obj=types.SimpleNamespace(
                ReducedIntegration=False, ExcludeBendingStiffness=True, ModelSpace="3D"
            ),
            member=types.SimpleNamespace(geos_fluidsection=[object()]),
            split_inpfile=False,
            analysis_type="static",
            femmesh=mesh,
            file_name=FreeCAD.getTempPath() + "ccx_write_mesh_network.inp",
        )
        write_mesh.write_mesh(writer).close()
        self.assertEqual(mesh.kwargs["edgeVariant"], "network")

    def test_ccx_reduced_integration_warning_for_thermal_hexa(self):
        import Fem
        from femsolver.calculix.write_mesh import get_reduced_integration_warning

        mesh = Fem.FemMesh()
        for i, p in enumerate(
            [(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0), (0, 0, 1), (1, 0, 1), (1, 1, 1), (0, 1, 1)]
        ):
            mesh.addNode(*p, i + 1)
        mesh.addVolume([1, 2, 3, 4, 5, 6, 7, 8])
        self.assertTrue(get_reduced_integration_warning("thermomech", True, mesh))
        self.assertEqual(get_reduced_integration_warning("static", True, mesh), "")
        self.assertEqual(get_reduced_integration_warning("thermomech", False, mesh), "")

    def test_elmer_material_without_references(self):
        from femsolver.elmer.writer import Writer

        def material(refs):
            return types.SimpleNamespace(References=[(None, refs)] if refs else [])

        copper, invar, rest = material(["Solid1"]), material(["Solid2"]), material([])
        writer = Writer.__new__(Writer)
        writer.getMember = lambda _: [copper, invar, rest]
        writer.getAllBodies = lambda: ["Solid1", "Solid2", "Solid3"]
        self.assertEqual(writer.getMaterialBodies(copper), ["Solid1"])
        self.assertEqual(writer.getMaterialBodies(rest), ["Solid3"])

    def test_elmer_total_power_needs_a_volume(self):
        from femsolver.elmer.equations.heat_writer import Heatwriter
        from femsolver.elmer.writer import WriteError

        face = types.SimpleNamespace(Volume=0.0)
        feature = types.SimpleNamespace(getSubObject=lambda _: face)
        material = types.SimpleNamespace(
            References=[(feature, ["Face1"])], Material={"Density": "8960 kg/m^3"}
        )
        heat_source = types.SimpleNamespace(
            Mode="Total Power",
            References=[(feature, ["Face1"])],
            TotalPower=FreeCAD.Units.Quantity("10 W"),
        )
        write = types.SimpleNamespace(getMember=lambda _: [material])
        with self.assertRaises(WriteError):
            Heatwriter(write, None)._outputHeatBodyForce(heat_source, "Face1")

    def test_elmer_keeps_tolerance_expressions(self):
        import ObjectsFem
        from femsolver.elmer.writer import Writer

        doc = FreeCAD.newDocument("ElmerExpr")
        solver = ObjectsFem.makeSolverElmer(doc, "SolverElmer")
        eq = ObjectsFem.makeEquationElasticity(doc, solver)
        eq.setExpression("LinearTolerance", "2 * 5e-6")
        doc.recompute()
        writer = Writer.__new__(Writer)
        writer._updateLinearSolver(eq)
        exprs = dict(eq.ExpressionEngine)
        self.assertIn("2 * 5e-6", exprs["LinearTolerance"].replace("e-06", "e-6"))
        self.assertIn("SteadyStateTolerance", exprs)

    def test_sifio_string_list(self):
        from femsolver.elmer import sifio

        section = sifio.createSection(sifio.SOLVER)
        section["Names"] = ["a", "b"]
        self.assertEqual(dict(section), {"Names": ["a", "b"]})
        stream = io.StringIO()
        sifio.writeSections([section], stream)
        self.assertIn("Names(2)", stream.getvalue())

    def test_mystran_unsupported_beam_section(self):
        from femsolver.mystran import add_femelement_geometry

        writer = types.SimpleNamespace(
            member=types.SimpleNamespace(
                geos_beamsection=[{"Object": types.SimpleNamespace(SectionType="Circular")}],
                geos_shellthickness=[],
            )
        )
        model = object()
        f = io.StringIO()
        result = add_femelement_geometry.add_femelement_geometry(f, model, writer)
        self.assertIs(result, model)


class TestResultTools(unittest.TestCase):
    def tearDown(self):
        for name in list(FreeCAD.listDocuments()):
            FreeCAD.closeDocument(name)

    def test_critical_strain_ratio_with_renamed_material(self):
        import ObjectsFem
        from femresult import resulttools

        doc = FreeCAD.newDocument("CsrRename")
        solid = ObjectsFem.makeMaterialSolid(doc, "Solid")
        nonlinear = ObjectsFem.makeMaterialMechanicalNonlinear(doc, solid, "Plasticity")
        nonlinear.YieldPoints = ["200.0, 0.0", "250.0, 0.1"]
        res = ObjectsFem.makeResultMechanical(doc, "Result")
        res.NodeStressXX = [1.0, 2.0]
        res.NodeStressYY = [0.0, 0.0]
        res.NodeStressZZ = [0.0, 0.0]
        res.NodeStressXY = [0.0, 0.0]
        res.NodeStressXZ = [0.0, 0.0]
        res.NodeStressYZ = [0.0, 0.0]
        res.Peeq = [0.01, 0.02]
        # another document is the active one
        FreeCAD.newDocument("Other")
        FreeCAD.setActiveDocument("Other")
        resulttools.add_principal_stress_std(res)
        self.assertEqual(len(res.CriticalStrainRatio), 2)


class TestMigration(unittest.TestCase):
    def tearDown(self):
        for name in list(FreeCAD.listDocuments()):
            FreeCAD.closeDocument(name)

    def test_calculix_solver_partial_old_properties(self):
        import ObjectsFem

        doc = FreeCAD.newDocument("OldSolver")
        solver = ObjectsFem.makeSolverCalculiX(doc, "SolverCalculiX")
        # only some of the old properties are present
        solver.addProperty("App::PropertyBool", "BeamReducedIntegration", "Old")
        solver.BeamReducedIntegration = True
        solver.ReducedIntegration = False
        solver.addProperty("App::PropertyFloat", "TimeEnd", "Old")
        solver.TimeEnd = 5.0
        solver.Proxy.onDocumentRestored(solver)
        self.assertNotIn("BeamReducedIntegration", solver.PropertiesList)
        self.assertNotIn("TimeEnd", solver.PropertiesList)
        self.assertTrue(solver.ReducedIntegration)
        self.assertEqual(float(solver.TimePeriod), 5.0)

    def test_elmer_flux_old_string_properties(self):
        import ObjectsFem
        from femsolver.elmer.equations.flux_writer import Fluxwriter

        doc = FreeCAD.newDocument("OldFlux")
        solver = ObjectsFem.makeSolverElmer(doc, "SolverElmer")
        eq = ObjectsFem.makeEquationFlux(doc, solver)
        for name in ("FluxCoefficient", "FluxVariable"):
            eq.setPropertyStatus(name, "-LockDynamic")
            eq.removeProperty(name)
            eq.addProperty("App::PropertyString", name, "Flux")
            setattr(eq, name, "not an entry")
        Fluxwriter(None, solver)._updateFluxSolver(eq)
        self.assertEqual(eq.FluxCoefficient, "None")
        self.assertEqual(eq.FluxVariable, "Temperature")


class TestGmshSettings(unittest.TestCase):
    def tearDown(self):
        for name in list(FreeCAD.listDocuments()):
            FreeCAD.closeDocument(name)

    def test_fast_curving_is_applied(self):
        import ObjectsFem
        from femmesh.gmshtools import GmshTools

        doc = FreeCAD.newDocument("GmshCurving")
        box = doc.addObject("Part::Box", "Box")
        doc.recompute()
        mesh = ObjectsFem.makeMeshGmsh(doc, "Mesh")
        mesh.Shape = box
        mesh.HighOrderOptimize = "Fast curving"
        self.assertEqual(GmshTools(mesh).HighOrderOptimize, "4")


class TestObjects(unittest.TestCase):
    def tearDown(self):
        for name in list(FreeCAD.listDocuments()):
            FreeCAD.closeDocument(name)

    def test_post_bases_import_freecad(self):
        from femobjects import base_fempostextractors, base_fempostvisualizations

        self.assertIs(base_fempostextractors.FreeCAD, FreeCAD)
        self.assertIs(base_fempostvisualizations.FreeCAD, FreeCAD)


class TestMeshDicts(unittest.TestCase):
    def test_make_femmesh_partial_dict(self):
        from feminout import importToolsFem

        data = {
            "Nodes": {1: (0, 0, 0), 2: (1, 0, 0), 3: (0, 1, 0), 4: (0, 0, 1)},
            "Tetra4Elem": {1: (1, 2, 3, 4)},
        }
        mesh = importToolsFem.make_femmesh(data)
        self.assertEqual(mesh.VolumeCount, 1)

    def test_dict_from_mesh_with_pyramid(self):
        import Fem
        from feminout import importToolsFem

        mesh = Fem.FemMesh()
        for i, c in enumerate([(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0), (0.5, 0.5, 1)]):
            mesh.addNode(*c, i + 1)
        mesh.addVolume([1, 2, 3, 4, 5])
        data = importToolsFem.make_dict_from_femmesh(mesh)
        self.assertEqual(data["Tetra4Elem"], {})


class TestCcxWriters(unittest.TestCase):
    def tearDown(self):
        for name in list(FreeCAD.listDocuments()):
            FreeCAD.closeDocument(name)

    def test_ccx_step_without_procedure(self):
        from femsolver.calculix import write_step_equation

        solver = types.SimpleNamespace(
            GeometricalNonlinearity=False,
            IncrementsMaximum=0,
            IterationsControlParameterTimeUse=False,
            ThermoMechType="unknown",
            ThermoMechSteadyState=False,
            ElectromagneticMode="magnetodynamic",
            MatrixSolverType="default",
            AutomaticIncrementation=True,
        )
        writer = types.SimpleNamespace(solver_obj=solver, analysis_type="electromagnetic")
        with self.assertRaises(ValueError):
            write_step_equation.write_step_equation(io.StringIO(), writer)


class TestMigrationFinder(unittest.TestCase):
    def test_old_initial_flow_velocity_view_provider_is_found(self):
        from femguiutils.migrate_gui import FemMigrateGui

        finder = FemMigrateGui()
        name = "PyGui._ViewProviderFemConstraintInitialFlowVelocity"
        self.assertIsNotNone(finder.find_spec(name, None))


class TestFemAppObjects(unittest.TestCase):
    def tearDown(self):
        for name in list(FreeCAD.listDocuments()):
            FreeCAD.closeDocument(name)

    def test_automatic_length_hypothesis(self):
        import Fem

        mesh = Fem.FemMesh()
        hyp = Fem.StdMeshers_AutomaticLength(1, mesh)
        hyp.setFineness(0.25)
        self.assertAlmostEqual(hyp.getFineness(), 0.25)

    def test_add_list_with_wrong_counts(self):
        import Fem

        mesh = Fem.FemMesh()
        for i in range(1, 5):
            mesh.addNode(float(i), 0.0, 0.0, i)
        with self.assertRaises(Exception):
            mesh.addEdgeList([1, 2, 3], [2, 2])
        with self.assertRaises(Exception):
            mesh.addFaceList([1, 2, 3], [3, 3])
        with self.assertRaises(Exception):
            mesh.addVolumeList([1, 2, 3, 4], [4, 4])

    def test_bearing_base_point_follows_location_and_distance(self):
        doc = FreeCAD.newDocument("BearingBase")
        cyl = doc.addObject("Part::Cylinder", "Cylinder")
        cyl.Radius = 5
        cyl.Height = 10
        doc.recompute()
        bearing = doc.addObject("Fem::ConstraintBearing", "Bearing")
        bearing.References = [(cyl, "Face1")]
        bearing.Location = (cyl, ["Face3"])
        self.assertAlmostEqual(bearing.BasePoint.z, 10.0)
        bearing.Dist = 2
        self.assertAlmostEqual(bearing.BasePoint.z, 8.0)

    def test_constraint_with_non_part_reference(self):
        doc = FreeCAD.newDocument("ConstraintRef")
        group = doc.addObject("App::DocumentObjectGroup", "Group")
        fixed = doc.addObject("Fem::ConstraintFixed", "Fixed")
        fixed.References = [(group, "")]
        doc.recompute()

    def test_med_export_writes_a_file(self):
        import os

        import Fem

        mesh = Fem.FemMesh()
        for i, c in enumerate([(0, 0, 0), (1, 0, 0), (0, 1, 0), (0, 0, 1)]):
            mesh.addNode(*c, i + 1)
        mesh.addVolume([1, 2, 3, 4])
        path = os.path.join(FreeCAD.getTempPath(), "robustness_export.med")
        if os.path.exists(path):
            os.remove(path)
        try:
            mesh.write(path)
        except OSError:
            # SMESH without MED support: the failure has to be reported
            self.assertFalse(os.path.exists(path))
            return
        self.assertTrue(os.path.exists(path))
        os.remove(path)

    def test_cut_function_filter_is_a_cut(self):
        import ObjectsFem

        doc = FreeCAD.newDocument("CutFunction")
        pipeline = doc.addObject("Fem::FemPostPipeline", "Pipeline")
        cut = ObjectsFem.makePostVtkFilterCutFunction(doc, pipeline)
        self.assertEqual(cut.TypeId, "Fem::FemPostCutFilter")

    def test_nodes_by_face_and_edge(self):
        import Fem
        import Part

        box = Part.makeBox(10, 10, 10)
        mesh = Fem.FemMesh()
        points = [(0, 0, 0), (5, 5, 0), (5, 5, 5), (10, 10, 10), (0, 5, 0)]
        for i, p in enumerate(points):
            mesh.addNode(*p, i + 1)
        face = [f for f in box.Faces if abs(f.CenterOfMass.z) < 1e-9][0]
        self.assertEqual(sorted(mesh.getNodesByFace(face)), [1, 2, 5])
        edge = [
            e for e in box.Edges if abs(e.CenterOfMass.y) < 1e-9 and abs(e.CenterOfMass.z) < 1e-9
        ]
        self.assertEqual(sorted(mesh.getNodesByEdge(edge[0])), [1])

    def test_second_order_mid_nodes_off_a_curved_face_belong_to_it(self):
        import Fem
        import Part

        # linear mid nodes (Second Order Linear) lie inside the sphere
        face = Part.makeSphere(1.0).Faces[0]
        corners = [(1, 0, 0), (0, 1, 0), (0, 0, 1), (0, 0, 0)]
        mesh = Fem.FemMesh()
        for i, p in enumerate(corners):
            mesh.addNode(*p, i + 1)
        pairs = [(1, 2), (2, 3), (3, 1), (1, 4), (2, 4), (3, 4)]
        for i, (a, b) in enumerate(pairs):
            mid = [(x + y) / 2 for x, y in zip(corners[a - 1], corners[b - 1])]
            mesh.addNode(*mid, 5 + i)
        mesh.addVolume([1, 2, 3, 4, 5, 6, 7, 8, 9, 10])
        self.assertEqual(sorted(mesh.getNodesByFace(face)), [1, 2, 3, 5, 6, 7])
        self.assertEqual(mesh.getccxVolumesByFace(face), [(1, 1)])

    def test_second_order_mid_node_off_a_curved_edge_belongs_to_it(self):
        import Fem
        import Part

        edge = Part.makeCircle(1.0)
        mesh = Fem.FemMesh()
        mesh.addNode(1, 0, 0, 1)
        mesh.addNode(0, 1, 0, 2)
        mesh.addNode(0.5, 0.5, 0, 3)
        mesh.addEdge([1, 2, 3])
        self.assertEqual(sorted(mesh.getNodesByEdge(edge)), [1, 2, 3])

    def test_undo_restores_a_transformed_mesh(self):
        import Fem

        doc = FreeCAD.newDocument("MeshUndo")
        doc.UndoMode = 1
        obj = doc.addObject("Fem::FemMeshObject", "Mesh")
        mesh = Fem.FemMesh()
        mesh.addNode(1, 2, 3, 1)
        obj.FemMesh = mesh
        doc.openTransaction("move")
        obj.FemMesh = FreeCAD.Placement(FreeCAD.Vector(10, 0, 0), FreeCAD.Rotation())
        doc.commitTransaction()
        self.assertAlmostEqual(obj.FemMesh.Nodes[1].x, 11.0)
        doc.undo()
        self.assertAlmostEqual(obj.FemMesh.Nodes[1].x, 1.0)

    def test_pulley_belt_angle_out_of_range(self):
        doc = FreeCAD.newDocument("PulleyBelt")
        pulley = doc.addObject("Fem::ConstraintPulley", "Pulley")
        pulley.CenterDistance = 10
        pulley.Diameter = 100
        pulley.OtherDiameter = 10
        angle = pulley.BeltAngle
        self.assertEqual(angle, angle)  # not NaN

    def test_read_result_without_object_name(self):
        import Fem

        FreeCAD.newDocument("ReadResult")
        # a missing object name must not be dereferenced
        Fem.readResult(FreeCAD.getTempPath() + "no_such_file.vtu")

    def test_netgen_free_shape_mesh_object_without_shape(self):
        doc = FreeCAD.newDocument("MeshNoShape")
        obj = doc.addObject("Fem::FemMeshShapeObject", "MeshNoShape")
        obj.touch()
        doc.recompute()
        self.assertIn("Invalid", obj.State)

    def test_post_branch_filter_empty_group(self):
        doc = FreeCAD.newDocument("Branch")
        pipeline = doc.addObject("Fem::FemPostPipeline", "Pipeline")
        branch = pipeline.addObject(doc.addObject("Fem::FemPostBranchFilter", "Branch"))[0]
        clip = branch.addObject(doc.addObject("Fem::FemPostClipFilter", "Clip"))[0]
        branch.removeObject(clip)
        self.assertEqual(branch.Group, [])


class TestChecks(unittest.TestCase):
    def tearDown(self):
        for name in list(FreeCAD.listDocuments()):
            FreeCAD.closeDocument(name)

    def test_displacement_without_references_is_reported(self):
        import ObjectsFem
        from femtools import membertools
        from femtools.checksanalysis import check_member_for_solver_calculix

        doc = FreeCAD.newDocument("CheckDisplacement")
        analysis = ObjectsFem.makeAnalysis(doc, "Analysis")
        solver = ObjectsFem.makeSolverCalculiX(doc, "SolverCalculiX")
        analysis.addObject(solver)
        analysis.addObject(ObjectsFem.makeConstraintDisplacement(doc, "Displacement"))
        message = check_member_for_solver_calculix(
            analysis, solver, None, membertools.AnalysisMember(analysis)
        )
        self.assertIn("Displacement has empty references.\n", message)


class TestFrdToVtk(unittest.TestCase):
    def test_three_digit_exponents(self):
        # CalculiX on Windows writes values like 3.06745E-003 without separating blanks
        import os
        import re
        import shutil
        import tempfile

        import Fem
        from .support_utils import get_fem_test_home_dir

        if "BUILD_FEM_VTK" not in FreeCAD.__cmake__:
            self.skipTest("FEM built without VTK")
        from vtkmodules.vtkIOXML import vtkXMLMultiBlockDataReader
        from vtkmodules.util.numpy_support import vtk_to_numpy

        src = os.path.join(get_fem_test_home_dir(), "calculix", "box_frequency.frd")
        with open(src) as f:
            lines = f.read().split("\n")

        def three_digits(line):
            if line[1:3] != "-1" or "E" not in line[13:]:
                return line
            values = re.findall(r".{12}", line[13:])
            return line[:13] + "".join(
                re.sub(r"E([+-])(\d\d)", r"E\g<1>0\g<2>", v.strip()) for v in values
            )

        def read_block(frd_name, text):
            frd = os.path.join(directory, frd_name + ".frd")
            with open(frd, "w") as f:
                f.write(text)
            Fem.frdToVTK(frd, False)
            reader = vtkXMLMultiBlockDataReader()
            reader.SetFileName(os.path.join(directory, frd_name + "Frequency.vtm"))
            reader.Update()
            return reader.GetOutput().GetBlock(0)

        directory = tempfile.mkdtemp(prefix="frd_exponents_")
        try:
            expected = read_block("plain", "\n".join(lines))
            result = read_block("three", "\n".join(three_digits(line) for line in lines))
        finally:
            shutil.rmtree(directory, ignore_errors=True)
        names = [expected.GetPointData().GetArrayName(i) for i in range(5)]
        self.assertTrue(names[0])
        for name in names:
            if name is None:
                continue
            a = vtk_to_numpy(expected.GetPointData().GetArray(name))
            b = vtk_to_numpy(result.GetPointData().GetArray(name))
            self.assertEqual(a.shape, b.shape)
            self.assertTrue((abs(a - b) <= 1e-12 * (abs(a) + 1e-30)).all(), name)


class TestVtkResultRoundTrip(unittest.TestCase):
    def tearDown(self):
        for name in list(FreeCAD.listDocuments()):
            FreeCAD.closeDocument(name)

    def test_units_survive_write_and_read(self):
        import os

        import Fem
        import ObjectsFem

        if "BUILD_FEM_VTK" not in FreeCAD.__cmake__:
            self.skipTest("FEM built without VTK")
        doc = FreeCAD.newDocument("VtkRoundTrip")
        mesh = Fem.FemMesh()
        for i, c in enumerate([(0, 0, 0), (1, 0, 0), (0, 1, 0), (0, 0, 1)]):
            mesh.addNode(*c, i + 1)
        mesh.addVolume([1, 2, 3, 4])
        mesh_obj = ObjectsFem.makeMeshResult(doc, "ResultMesh")
        mesh_obj.FemMesh = mesh
        res = ObjectsFem.makeResultMechanical(doc, "Result")
        res.Mesh = mesh_obj
        res.NodeNumbers = [1, 2, 3, 4]
        res.DisplacementVectors = [FreeCAD.Vector(0.5, 0, 0)] * 4
        res.DisplacementLengths = [0.5] * 4
        res.vonMises = [200.0] * 4
        path = os.path.join(FreeCAD.getTempPath(), "robustness_result.vtk")
        Fem.writeResult(path, res)
        back = ObjectsFem.makeResultMechanical(doc, "ResultBack")
        Fem.readResult(path, back.Name)
        os.remove(path)
        self.assertAlmostEqual(back.DisplacementVectors[0].x, 0.5)
        self.assertAlmostEqual(back.DisplacementLengths[0], 0.5)
        self.assertAlmostEqual(back.vonMises[0], 200.0)


class TestResultFieldUnits(unittest.TestCase):
    def tearDown(self):
        for name in list(FreeCAD.listDocuments()):
            FreeCAD.closeDocument(name)

    def test_data_at_point_takes_the_unit_stored_in_the_result(self):
        if "BUILD_FEM_VTK" not in FreeCAD.__cmake__:
            self.skipTest("FEM built without VTK")
        from vtkmodules.vtkCommonCore import vtkDoubleArray
        from vtkmodules.vtkCommonCore import vtkPoints
        from vtkmodules.vtkCommonDataModel import vtkMultiBlockDataSet
        from vtkmodules.vtkCommonDataModel import vtkUnstructuredGrid

        from femsolver.calculix.calculixtools import CalculiXTools

        grid = vtkUnstructuredGrid()
        points = vtkPoints()
        for c in [(0, 0, 0), (1, 0, 0), (0, 1, 0), (0, 0, 1)]:
            points.InsertNextPoint(*c)
        grid.SetPoints(points)
        grid.InsertNextCell(10, 4, [0, 1, 2, 3])
        values = vtkDoubleArray()
        values.SetName("von Mises Stress")
        for _ in range(4):
            values.InsertNextValue(1.0)
        grid.GetPointData().AddArray(values)
        blocks = vtkMultiBlockDataSet()
        blocks.SetNumberOfBlocks(1)
        blocks.SetBlock(0, grid)
        CalculiXTools._add_field_units(None, blocks)

        doc = FreeCAD.newDocument("FieldUnit")
        pipeline = doc.addObject("Fem::FemPostPipeline", "Pipeline")
        pipeline.Data = blocks
        point = doc.addObject("Fem::FemPostDataAtPointFilter", "DataAtPoint")
        pipeline.addObject(point)
        point.Center = FreeCAD.Vector(0.1, 0.1, 0.1)
        point.FieldName = "von Mises Stress"
        doc.recompute()
        self.assertEqual(point.Unit, "MPa")


class TestMeshTools(unittest.TestCase):
    def test_three_non_colinear_nodes(self):
        from femmesh.meshtools import get_three_non_colinear_nodes

        nodes = [(1, 0, 0, 0), (2, 10, 0, 0), (3, 5, 6, 0), (4, 5, 1, 0)]
        # the third node is the one farthest from the two outer nodes
        self.assertEqual(get_three_non_colinear_nodes(nodes), [1, 2, 3])

    def test_compact_mesh_has_no_element_id_gaps(self):
        import Fem
        from femmesh.meshtools import compact_mesh

        mesh = Fem.FemMesh()
        for i, c in enumerate([(0, 0, 0), (1, 0, 0), (0, 1, 0), (1, 1, 0)]):
            mesh.addNode(*c, i + 1)
        mesh.addFace([1, 2, 3], 10)
        mesh.addFace([2, 4, 3], 20)
        new_mesh, _, elem_map = compact_mesh(mesh)
        self.assertEqual(sorted(elem_map.values()), [1, 2])
        self.assertEqual(sorted(new_mesh.Faces), [1, 2])

    def test_fenics_xml_keeps_hexahedra(self):
        import os

        from feminout.readFenicsXML import read_fenics_mesh_xml

        corners = [(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0), (0, 0, 1), (1, 0, 1), (1, 1, 1)]
        corners.append((0, 1, 1))
        vertices = "".join(
            f'<vertex index="{i}" x="{x}" y="{y}" z="{z}"/>' for i, (x, y, z) in enumerate(corners)
        )
        cell = " ".join(f'v{i}="{i}"' for i in range(8))
        xml = (
            '<?xml version="1.0"?><dolfin><mesh celltype="hexahedron" dim="3">'
            f'<vertices size="8">{vertices}</vertices>'
            f'<cells size="1"><hexahedron index="0" {cell}/></cells></mesh></dolfin>'
        )
        path = os.path.join(FreeCAD.getTempPath(), "robustness_hexa.xml")
        with open(path, "w") as f:
            f.write(xml)
        data = read_fenics_mesh_xml(path)
        os.remove(path)
        self.assertEqual(len(data["Hexa8Elem"]), 1)

    def test_working_directory_without_preference(self):
        import os

        import ObjectsFem
        from femsolver.calculix.calculixtools import CalculiXTools

        general = FreeCAD.ParamGet("User parameter:BaseApp/Preferences/Mod/Fem/General")
        keys = ("UseTempDirectory", "UseBesideDirectory", "UseCustomDirectory")
        saved = {key: general.GetBool(key, False) for key in keys}
        try:
            for key in keys:
                general.SetBool(key, False)
            doc = FreeCAD.newDocument("WorkingDir")
            solver = ObjectsFem.makeSolverCalculiX(doc, "SolverCalculiX")
            solver.WorkingDirectory = ""
            CalculiXTools(solver)
            self.assertTrue(os.path.isdir(solver.WorkingDirectory))
        finally:
            for key in keys:
                general.SetBool(key, saved[key])
            FreeCAD.closeDocument(doc.Name)


class TestConstants(unittest.TestCase):
    def test_natural_constants_in_si_units(self):
        from femtools import constants

        quantity = FreeCAD.Units.Quantity
        self.assertAlmostEqual(quantity(constants.gravity()).getValueAs("m/s^2").Value, 9.80665)
        self.assertAlmostEqual(
            quantity(constants.gravity()).getValueAs("mm/s^2").Value, 9806.65, places=3
        )
        self.assertAlmostEqual(
            quantity(constants.stefan_boltzmann()).getValueAs("W/(m^2*K^4)").Value, 5.67037e-8
        )
        self.assertAlmostEqual(
            quantity(constants.vacuum_permeability()).getValueAs("N/A^2").Value, 1.256637e-6
        )
        self.assertAlmostEqual(
            quantity(constants.vacuum_permittivity()).getValueAs("F/m").Value, 8.85419e-12
        )
        self.assertAlmostEqual(
            quantity(constants.boltzmann_constant()).getValueAs("J/K").Value, 1.38065e-23
        )

    def test_beside_dir_falls_back_to_a_temporary_dir(self):
        import os
        from unittest import mock

        from femtools import femutils

        obj = types.SimpleNamespace(Label="Solver")
        with mock.patch.object(femutils, "get_beside_base", return_value="/dev/null/missing"):
            path = femutils.get_beside_dir(obj)
        self.assertTrue(os.path.isdir(path))


class TestFormulaParser(unittest.TestCase):
    def evaluate(self, formula):
        import ply.lex as lex
        import ply.yacc as yacc

        from femtools import tokrules

        tokrules.names = {}
        yacc.parse(input=f"result={formula}", lexer=lex.lex(module=tokrules))
        result = tokrules.names.get("result")
        tokrules.names = {}
        return result

    def test_power_is_right_associative(self):
        self.assertEqual(self.evaluate("2^3^2"), 512)

    def test_unary_minus_binds_weaker_than_power(self):
        self.assertEqual(self.evaluate("-2^2"), -4)

    def test_incomplete_formula_does_not_crash(self):
        self.assertIsNone(self.evaluate("2*"))


class TestGeomTools(unittest.TestCase):
    def test_wire_is_named_as_the_edge_it_matches(self):
        import Part

        from femtools.geomtools import find_element_in_shape

        circle = Part.makeCircle(5)
        wire = Part.Wire(circle)
        self.assertEqual(find_element_in_shape(Part.Compound([circle]), wire), "Edge1")


class TestFemMeshToMesh(unittest.TestCase):
    def tearDown(self):
        for name in list(FreeCAD.listDocuments()):
            FreeCAD.closeDocument(name)

    def test_conversion_does_not_add_objects(self):
        import Fem
        from femmesh.femmesh2mesh import femmesh_2_mesh

        doc = FreeCAD.newDocument("FemToMesh")
        mesh = Fem.FemMesh()
        for i, c in enumerate([(0, 0, 0), (1, 0, 0), (0, 1, 0), (0, 0, 1)]):
            mesh.addNode(*c, i + 1)
        mesh.addVolume([1, 2, 3, 4])
        femmesh_2_mesh(mesh)
        self.assertEqual(doc.Objects, [])


class TestCcxToolsRun(unittest.TestCase):
    def test_start_ccx_returns_exit_code_and_output(self):
        import os
        import stat
        import types

        from femtools import ccxtools

        directory = os.path.join(FreeCAD.getTempPath(), "robustness_ccx_run")
        os.makedirs(directory, exist_ok=True)
        binary = os.path.join(directory, "fake_ccx.sh")
        with open(binary, "w") as f:
            f.write('#!/bin/sh\necho "job $2"\necho "problem" >&2\nexit 3\n')
        os.chmod(binary, os.stat(binary).st_mode | stat.S_IEXEC)
        fea = types.SimpleNamespace(
            ccx_binary=binary, inp_file_name=os.path.join(directory, "Mesh.inp")
        )
        code = ccxtools.FemToolsCcx.start_ccx(fea)
        self.assertEqual(code, 3)
        self.assertIn("job Mesh", fea.ccx_stdout)
        self.assertEqual(fea.ccx_stderr.strip(), "problem")


class TestLegacyTransformRestore(unittest.TestCase):
    def tearDown(self):
        for name in list(FreeCAD.listDocuments()):
            FreeCAD.closeDocument(name)

    def restore(self, legacy):
        # legacy: {object name: [(property, angle), ...]}, written into a saved document
        import os
        import re
        import zipfile

        doc = FreeCAD.newDocument("LegacyTransform")
        for name in legacy:
            doc.addObject("Fem::ConstraintTransform", name)
        path = os.path.join(FreeCAD.getTempPath(), "robustness_legacy_transform.FCStd")
        doc.saveAs(path)
        FreeCAD.closeDocument(doc.Name)

        with zipfile.ZipFile(path) as z:
            members = {n: z.read(n) for n in z.namelist()}
        xml = members["Document.xml"].decode()
        for name, props in legacy.items():
            start = xml.index(f'<Object name="{name}" Extensions')
            tag = re.compile(r'<Properties Count="(\d+)"').search(xml, start)
            added = "".join(
                f'<Property name="{p}" type="App::PropertyFloat">'
                f'<Float value="{a}"/></Property>\n'
                for p, a in props
            )
            end = xml.index("</Properties>", tag.end())
            xml = (
                xml[: tag.start()]
                + f'<Properties Count="{int(tag.group(1)) + len(props)}"'
                + xml[tag.end() : end]
                + added
                + xml[end:]
            )
        members["Document.xml"] = xml.encode()
        with zipfile.ZipFile(path, "w") as z:
            for n, data in members.items():
                z.writestr(n, data)
        doc = FreeCAD.openDocument(path)
        result = {name: doc.getObject(name).Rotation for name in legacy}
        os.remove(path)
        return result

    def test_legacy_angles_do_not_leak_between_objects(self):
        full = [("X_rot", 0), ("Y_rot", 0), ("Z_rot", 90)]
        alone = self.restore({"T2": full})["T2"]
        self.assertGreater(abs(alone.Angle), 1.0)
        for name in list(FreeCAD.listDocuments()):
            FreeCAD.closeDocument(name)
        # an object whose restore stopped after X_rot comes first
        both = self.restore({"T1": [("X_rot", 30)], "T2": full})
        self.assertTrue(both["T2"].isSame(alone, 1e-9))


class TestWriterBase(unittest.TestCase):
    def tearDown(self):
        for name in list(FreeCAD.listDocuments()):
            FreeCAD.closeDocument(name)

    def test_defaults_without_a_mesh_object(self):
        import ObjectsFem
        from femsolver import writerbase
        from femtools import membertools

        doc = FreeCAD.newDocument("WriterBase")
        analysis = ObjectsFem.makeAnalysis(doc, "Analysis")
        solver = ObjectsFem.makeSolverCalculiX(doc, "SolverCalculiX")
        analysis.addObject(solver)
        member = membertools.AnalysisMember(analysis)
        writer = writerbase.FemInputWriter(analysis, solver, None, member, None, None)
        self.assertIsNone(writer.femmesh)
        self.assertFalse(writer.split_inpfile)

    def test_element_tables_are_built_once_per_write(self):
        import femexamples.ccx_cantilever_faceload as example
        from femmesh import meshsetsgetter, meshtools
        from femsolver import writerbase
        from femtools import membertools

        doc = example.setup(test_mode=True)
        mesh = doc.getObject("Mesh")
        solver = doc.getObject("CalculiXCcxTools")
        member = membertools.AnalysisMember(doc.Analysis)
        calls = []
        original = meshtools.get_femelement_table

        def counting(femmesh):
            calls.append(1)
            return original(femmesh)

        meshtools.get_femelement_table = counting
        try:
            # the writer base class keeps a second getter for compatibility
            writerbase.FemInputWriter(doc.Analysis, solver, mesh, member, None, None)
            self.assertEqual(len(calls), 0)
            getter = meshsetsgetter.MeshSetsGetter(doc.Analysis, solver, mesh, member)
            getter.get_mesh_sets()
            self.assertEqual(len(calls), 1)
        finally:
            meshtools.get_femelement_table = original


class TestNastran95Read(unittest.TestCase):
    def read_mesh(self, cards):
        import os

        import Fem

        path = os.path.join(FreeCAD.getTempPath(), "robustness_nastran95.inp")
        with open(path, "w") as f:
            f.write("\n".join(cards) + "\n")
        mesh = Fem.read(path)
        os.remove(path)
        return mesh

    @staticmethod
    def grid(number, x, y, z):
        return "GRID    " + str(number).ljust(16) + str(x).ljust(8) + str(y).ljust(8) + str(z)

    @staticmethod
    def card(name, number, nodes):
        return (
            name.ljust(8)
            + str(number).ljust(8)
            + "200".ljust(8)
            + "".join(str(n).ljust(8) for n in nodes)
        )

    def test_tetra_is_a_volume(self):
        cards = [
            self.grid(1, 0, 0, 0),
            self.grid(2, 1, 0, 0),
            self.grid(3, 0, 1, 0),
            self.grid(4, 0, 0, 1),
            self.card("CTETRA", 1, [1, 2, 3, 4]),
        ]
        mesh = self.read_mesh(cards)
        self.assertEqual(mesh.VolumeCount, 1)
        self.assertEqual(mesh.FaceCount, 0)

    def test_wedge_is_a_penta(self):
        cards = [
            self.grid(1, 0, 0, 0),
            self.grid(2, 1, 0, 0),
            self.grid(3, 0, 1, 0),
            self.grid(4, 0, 0, 1),
            self.grid(5, 1, 0, 1),
            self.grid(6, 0, 1, 1),
            self.card("CWEDGE", 1, [1, 2, 3, 4, 5, 6]),
        ]
        mesh = self.read_mesh(cards)
        self.assertEqual(mesh.VolumeCount, 1)


class TestPlacedMeshExport(unittest.TestCase):
    """PIT-P1064: a placed mesh is exported at its placed coordinates by every writer"""

    def make_mesh(self):
        import Fem

        mesh = Fem.FemMesh()
        for i, p in enumerate([(0, 0, 0), (1, 0, 0), (0, 1, 0), (0, 0, 1)], 1):
            mesh.addNode(*p, i)
        mesh.addVolume([1, 2, 3, 4], 1)
        return mesh

    def read_box(self, path):
        import Fem
        import Mesh

        if path.endswith(".stl"):
            return Mesh.Mesh(path).BoundBox
        return Fem.read(path).BoundBox

    def test_exports_agree_with_placement(self):
        import os
        import tempfile

        mesh = self.make_mesh()
        mesh.Placement = FreeCAD.Placement(FreeCAD.Vector(10, 0, 0), FreeCAD.Rotation())
        with tempfile.TemporaryDirectory() as tmp:
            for ext in ("inp", "unv", "vtk", "vtu", "stl"):
                path = os.path.join(tmp, "placed." + ext)
                mesh.write(path)
                box = self.read_box(path)
                self.assertAlmostEqual(box.XMin, 10.0, places=6, msg=ext)
                self.assertAlmostEqual(box.XMax, 11.0, places=6, msg=ext)
            # the mesh itself keeps its placement and raw nodes
            self.assertAlmostEqual(mesh.Placement.Base.x, 10.0)
            self.assertAlmostEqual(mesh.getNodeById(2).x, 11.0)

    def test_unplaced_export_unchanged(self):
        import os
        import tempfile

        mesh = self.make_mesh()
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "plain.unv")
            mesh.write(path)
            box = self.read_box(path)
            self.assertAlmostEqual(box.XMin, 0.0, places=6)
            self.assertAlmostEqual(box.XMax, 1.0, places=6)
