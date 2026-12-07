# SPDX-License-Identifier: LGPL-2.1-or-later

__title__ = "FEM window tests for task panels and view providers"
__url__ = "https://www.freecad.org"

import unittest

import FreeCAD
import FreeCADGui
import ObjectsFem
from PySide import QtCore, QtWidgets


def wait(ms):
    loop = QtCore.QEventLoop()
    QtCore.QTimer.singleShot(ms, loop.quit)
    loop.exec()


class _Stub:
    def __init__(self, **kw):
        self.__dict__.update(kw)


class TestFemGuiFixes(unittest.TestCase):
    def setUp(self):
        self.doc = FreeCAD.newDocument("FemGuiFixes")

    def tearDown(self):
        FreeCADGui.Control.closeDialog()
        FreeCAD.closeDocument(self.doc.Name)

    def make_result_pipeline(self):
        from os.path import join

        from femtest.app import support_utils as testtools
        from feminout import importCcxFrdResults

        frd = join(testtools.get_fem_test_home_dir(), "calculix", "box_static.frd")
        importCcxFrdResults.importFrd(frd)
        result = [o for o in self.doc.Objects if o.isDerivedFrom("Fem::FemResultObject")][0]
        pipeline = ObjectsFem.makePostVtkResult(self.doc, [result])
        self.doc.recompute()
        return result, pipeline

    def click_task_ok(self):
        from PySide import QtWidgets

        mw = FreeCADGui.getMainWindow()
        for box in mw.findChildren(QtWidgets.QDialogButtonBox):
            parent = box.parentWidget()
            if (
                parent is None
                or parent.metaObject().className() != "Gui::TaskView::TaskEditControl"
            ):
                continue
            ok = box.button(QtWidgets.QDialogButtonBox.Ok)
            if ok:
                ok.click()
                wait(200)
                return True
        return False

    def test_nodeset_pick_selects_face_nodes(self):
        """PIT-P1078: the node-set Pick tool collects the nodes of the picked mesh face"""
        import Fem
        from PySide import QtWidgets

        fm = Fem.FemMesh()
        pts = [
            (0, 0, 0),
            (1, 0, 0),
            (1, 1, 0),
            (0, 1, 0),
            (0, 0, 1),
            (1, 0, 1),
            (1, 1, 1),
            (0, 1, 1),
        ]
        for i, c in enumerate(pts, 1):
            fm.addNode(*c, i)
        for i, c in enumerate([(2, 0, 0), (2, 1, 0), (2, 0, 1), (2, 1, 1)], 9):
            fm.addNode(*c, i)
        fm.addVolume([1, 2, 3, 4, 5, 6, 7, 8])
        fm.addVolume([2, 9, 10, 3, 6, 11, 12, 7])
        mesh = self.doc.addObject("Fem::FemMeshObject", "Mesh")
        mesh.FemMesh = fm
        nodes = self.doc.addObject("Fem::FemSetNodesObject", "NodeSet")
        nodes.FemMesh = mesh
        self.doc.recompute()
        FreeCADGui.ActiveDocument.setEdit(nodes.Name)
        wait(300)
        mw = FreeCADGui.getMainWindow()
        pick = [
            b for b in mw.findChildren(QtWidgets.QToolButton) if b.objectName() == "toolButton_Pick"
        ]
        self.assertEqual(len(pick), 1)
        combo = [c for c in mw.findChildren(QtWidgets.QComboBox) if c.objectName() == "comboBox"]
        self.assertEqual(len(combo), 1)
        combo[0].setCurrentIndex(1)
        combo[0].activated.emit(1)
        self.assertTrue(pick[0].isEnabled())
        pick[0].click()
        FreeCADGui.Selection.addSelection(mesh, "Elem%dF1" % fm.Volumes[0])
        wait(200)
        self.assertTrue(self.click_task_ok())
        self.assertEqual(sorted(nodes.Nodes), [1, 2, 3, 4, 9, 10])

    def test_calculator_edits_kept_on_ok(self):
        """PIT-P1079: calculator function typed in the panel is kept when OK is pressed"""
        from PySide import QtWidgets

        result, pipeline = self.make_result_pipeline()
        calc = self.doc.addObject("Fem::FemPostCalculatorFilter", "Calculator")
        pipeline.addObject(calc)
        self.doc.recompute()
        FreeCADGui.getDocument(self.doc).setEdit(calc.Name)
        wait(300)
        mw = FreeCADGui.getMainWindow()
        func = mw.findChild(QtWidgets.QLineEdit, "let_function")
        name = mw.findChild(QtWidgets.QLineEdit, "let_field_name")
        self.assertIsNotNone(func)
        func.setText("2*Temperature")
        name.setText("Doubled")
        self.assertTrue(self.click_task_ok())
        self.assertEqual(calc.Function, "2*Temperature")
        self.assertEqual(calc.FieldName, "Doubled")

    def test_data_extraction_without_output(self):
        """PIT-P1122: the data extraction panel takes a post object without output algorithm"""
        from femguiutils.data_extraction import DataExtraction

        stub = _Stub(data_model=_Stub(setTable=lambda t: None))
        obj = _Stub(getOutputAlgorithm=lambda: None)
        DataExtraction.onPostDataChanged(stub, obj)

    def test_material_expansion_coefficient_kept(self):
        """GH-34386: a typed thermal expansion coefficient is kept, not the reference temperature"""
        from femtaskpanels.task_material_common import _TaskPanel

        mat = ObjectsFem.makeMaterialSolid(self.doc, "Material")
        self.doc.recompute()
        panel = _TaskPanel(mat)
        w = panel.parameterWidget
        w.chbu_allow_edit.setChecked(True)
        panel.toggleInputFieldsReadOnly()
        w.qsb_expansion_coefficient.setProperty("rawValue", 0.0000123)
        w.qsb_expansion_coefficient.editingFinished.emit()
        w.qsb_expansion_reference_temperature.setProperty("rawValue", 301.0)
        w.qsb_expansion_reference_temperature.editingFinished.emit()
        tec = FreeCAD.Units.Quantity(panel.material["ThermalExpansionCoefficient"])
        tert = FreeCAD.Units.Quantity(panel.material["ThermalExpansionReferenceTemperature"])
        self.assertAlmostEqual(tec.Value, 0.0000123, places=10)
        self.assertAlmostEqual(tert.Value, 301.0, places=6)
        panel.reject()

    def test_gmsh_mesh_double_click_activates_its_analysis(self):
        """PIT-P1210: double clicking a Gmsh mesh finds its standard (C++) analysis"""
        import FemGui

        box = self.doc.addObject("Part::Box", "Box")
        analysis = ObjectsFem.makeAnalysis(self.doc, "Analysis")
        other = ObjectsFem.makeAnalysis(self.doc, "Other")
        mesh = ObjectsFem.makeMeshGmsh(self.doc, "Mesh")
        mesh.Shape = box
        analysis.addObject(mesh)
        self.doc.recompute()
        FemGui.setActiveAnalysis(other)
        mesh.ViewObject.Proxy.doubleClicked(mesh.ViewObject)
        wait(200)
        self.assertEqual(FemGui.getActiveAnalysis(), analysis)
        self.assertTrue(FreeCADGui.getDocument(self.doc).getInEdit())
        FreeCADGui.getDocument(self.doc).resetEdit()

    def test_displacement_scale_factor_uses_absolute_maximum(self):
        """PIT-P1187: a result that only moves in -x still gets a scale factor from its size"""
        from femtaskpanels.task_result_mechanical import get_displacement_scale_factor

        nodes = {1: FreeCAD.Vector(0, 0, 0), 2: FreeCAD.Vector(100, 10, 10)}
        res = _Stub(
            Mesh=_Stub(FemMesh=_Stub(Nodes=nodes)),
            DisplacementVectors=[FreeCAD.Vector(-1, 0, 0), FreeCAD.Vector(-2, 0, 0)],
        )
        pos = _Stub(
            Mesh=_Stub(FemMesh=_Stub(Nodes=nodes)),
            DisplacementVectors=[FreeCAD.Vector(1, 0, 0), FreeCAD.Vector(2, 0, 0)],
        )
        self.assertAlmostEqual(
            get_displacement_scale_factor(res), get_displacement_scale_factor(pos)
        )

    def test_linearized_stress_plot_names_the_field(self):
        """GH-20522: the linearization plot warns that it works on one scalar and names it"""
        result, pipeline = self.make_result_pipeline()
        line = self.doc.addObject("Fem::FemPostDataAlongLineFilter", "DataAlongLine")
        pipeline.addObject(line)
        bb = result.Mesh.FemMesh.BoundBox
        line.Point1 = FreeCAD.Vector(bb.XMin, bb.Center.y, bb.Center.z)
        line.Point2 = FreeCAD.Vector(bb.XMax, bb.Center.y, bb.Center.z)
        line.PlotData = "von Mises Stress"
        self.doc.recompute()
        # the plot only reads these two lists; fill them so the test does not depend on probing
        line.XAxisData = [float(i) for i in range(11)]
        line.YAxisData = [100.0 + 10.0 * i for i in range(11)]

        from PySide import QtWidgets

        FreeCADGui.Selection.clearSelection()
        FreeCADGui.Selection.addSelection(line)
        FreeCADGui.runCommand("FEM_PostFilterLinearizedStresses")
        wait(500)
        report = FreeCADGui.getMainWindow().findChild(QtWidgets.QTextEdit, "Report view")
        log = report.toPlainText() if report else ""
        from matplotlib import pyplot as plt

        self.assertIn("von Mises Stress", plt.gca().get_title())
        self.assertIn("'von Mises Stress' is linearized as a scalar", log)
        plt.close("all")

    def test_command_manager_unknown_is_active(self):
        """PIT-P1112: a command with an unknown is_active keyword is inactive, not an error"""
        from femcommands.manager import CommandManager

        cmd = CommandManager()
        cmd.is_active = "with_something_new"
        self.assertFalse(cmd.IsActive())

    def test_show_result_none_and_components(self):
        """PIT-P1053: show_result takes "None" and the U1/U2/U3 components"""
        from femresult import resulttools

        result, pipeline = self.make_result_pipeline()
        for kind in ("U1", "U2", "U3", "Uabs", "Sabs", "None"):
            resulttools.show_result(result, kind)

    def test_table_copy_of_one_cell(self):
        """PIT-P1123: copying a single selected table cell puts its value on the clipboard"""
        from vtkmodules.vtkCommonCore import vtkDoubleArray
        from vtkmodules.vtkCommonDataModel import vtkTable

        from femguiutils import vtk_table_view

        array = vtkDoubleArray()
        array.SetName("Values")
        for v in (1.5, 2.5):
            array.InsertNextValue(v)
        table = vtkTable()
        table.AddColumn(array)
        model = vtk_table_view.VtkTableModel()
        model.setTable(table)
        view = vtk_table_view.VtkTableView(model)
        view.table_view.selectionModel().select(
            model.index(1, 0), QtCore.QItemSelectionModel.Select
        )
        view.copyToClipboard()
        from PySide import QtGui

        text = QtGui.QGuiApplication.clipboard().text()
        self.assertEqual(text.strip(), str(model.data(model.index(1, 0), QtCore.Qt.DisplayRole)))

    def test_solver_panel_disconnects_old_machine(self):
        """PIT-P1130: switching machines removes every proxy from the old one; status() reads"""
        import femsolver.run
        from femsolver.solver_taskpanel import ControlTaskPanel

        def machine():
            return _Stub(
                signalStatus=set(),
                signalStatusCleared=set(),
                signalStarted=set(),
                signalStopped=set(),
                signalState=set(),
                directory="",
                status="line one",
                time=0.0,
                state=femsolver.run.PREPARE,
                running=False,
                failed=False,
                solver=None,
            )

        first, second = machine(), machine()
        panel = ControlTaskPanel(first)
        self.assertEqual(panel.form.status(), "line one")
        panel.machine = second
        for name in ("signalStatus", "signalStatusCleared", "signalStarted", "signalStopped"):
            self.assertEqual(len(getattr(first, name)), 0, name)
            self.assertEqual(len(getattr(second, name)), 1, name)

    def test_clip_panel_lists_functions_of_its_own_pipeline(self):
        """PIT-P1084: the clip panel offers the functions of the pipeline the clip is in"""
        from PySide import QtWidgets

        result, first = self.make_result_pipeline()
        second = ObjectsFem.makePostVtkResult(self.doc, [result], "Second")
        for pipeline, kind in ((first, "Plane"), (second, "Sphere")):
            provider = self.doc.addObject("Fem::FemPostFunctionProvider", "Functions")
            pipeline.addObject(provider)
            func = self.doc.addObject("Fem::FemPost%sFunction" % kind, kind + "Func")
            provider.addObject(func)
        clip = self.doc.addObject("Fem::FemPostClipFilter", "Clip")
        second.addObject(clip)
        self.doc.recompute()
        FreeCADGui.getDocument(self.doc).setEdit(clip.Name)
        wait(300)
        box = FreeCADGui.getMainWindow().findChild(QtWidgets.QComboBox, "FunctionBox")
        self.assertIsNotNone(box)
        self.assertEqual([box.itemText(i) for i in range(box.count())], ["SphereFunc"])
        FreeCADGui.getDocument(self.doc).resetEdit()

    def test_pump_table_ignores_bad_cells(self):
        """PIT-P1179: a non number or a row past the stored list does not break the pump table"""
        from PySide import QtWidgets

        from femtaskpanels.task_element_fluid1D import _TaskPanel

        element = ObjectsFem.makeElementFluid1D(self.doc, "Fluid1D")
        self.doc.recompute()
        panel = _TaskPanel(element)
        table = panel.parameterWidget.tw_pump_characteristics
        stored = list(panel.PumpFlowRate)
        self.assertTrue(stored)
        table.item(0, 0).setText("abc")
        self.assertEqual(table.item(0, 0).text(), str(stored[0]))
        self.assertEqual(list(panel.PumpFlowRate), stored)
        row = len(stored)
        if table.rowCount() > row:
            table.setItem(row, 1, QtWidgets.QTableWidgetItem("7.5"))
        table.item(0, 1).setText("3.25")
        self.assertEqual(panel.PumpHeadLoss[0], 3.25)
        panel.reject()

    def test_material_panel_stays_open_on_mixed_references(self):
        """PIT-P1178: OK with a face and an edge keeps the panel open and the old material"""
        from femtaskpanels.task_material_common import _TaskPanel

        box = self.doc.addObject("Part::Box", "Box")
        mat = ObjectsFem.makeMaterialSolid(self.doc, "Material")
        self.doc.recompute()
        panel = _TaskPanel(mat)
        panel.selectionWidget.references = [(box, "Face1"), (box, "Edge1")]
        timer = QtCore.QTimer()
        closed = []

        def close_box():
            from PySide import QtWidgets

            w = QtWidgets.QApplication.activeModalWidget()
            if isinstance(w, QtWidgets.QMessageBox):
                closed.append(w.text())
                w.accept()

        timer.timeout.connect(close_box)
        timer.start(100)
        try:
            result = panel.accept()
        finally:
            timer.stop()
        self.assertIs(result, False)
        self.assertEqual(list(mat.References), [])
        self.assertTrue(closed)
        panel.reject()

    def test_user_formula_without_displacements(self):
        """PIT-P1186: a user formula on stresses works for a result without displacements"""
        from femtaskpanels.task_result_mechanical import _TaskPanel

        result, pipeline = self.make_result_pipeline()
        result.DisplacementVectors = []
        result.DisplacementLengths = []
        panel = _TaskPanel(result)
        panel.result_widget.user_def_eq.setPlainText("2*vM")
        self.assertEqual(FreeCAD.FEM_dialog["results_type"], "user")
        panel.calculate()
        self.assertEqual(len(result.UserDefined), len(result.vonMises))
        self.assertAlmostEqual(result.UserDefined[0], 2 * result.vonMises[0], places=6)
        panel.reject()

    def find_task_widget(self, class_name):
        from PySide import QtWidgets

        for w in FreeCADGui.getMainWindow().findChildren(QtWidgets.QWidget):
            if w.metaObject().className() == class_name:
                return w
        return None

    def test_gear_force_angle_after_language_change(self):
        """PIT-P1081: after a language change the force angle field still edits the constraint"""
        from PySide import QtWidgets

        gear = self.doc.addObject("Fem::ConstraintGear", "Gear")
        self.doc.recompute()
        FreeCADGui.getDocument(self.doc).setEdit(gear.Name)
        wait(300)
        panel = self.find_task_widget("FemGui::TaskFemConstraintGear")
        self.assertIsNotNone(panel)
        QtWidgets.QApplication.sendEvent(panel, QtCore.QEvent(QtCore.QEvent.LanguageChange))
        spin = FreeCADGui.getMainWindow().findChild(QtWidgets.QDoubleSpinBox, "spinForceAngle")
        self.assertIsNotNone(spin)
        spin.setValue(33.0)
        self.assertAlmostEqual(getattr(gear.ForceAngle, "Value", gear.ForceAngle), 33.0)
        FreeCADGui.getDocument(self.doc).resetEdit()

    def test_flow_velocity_formula_toggle(self):
        """PIT-P1175: the z formula toggle of the flow velocity panels uses the right widget"""
        from femtaskpanels import task_constraint_flowvelocity, task_constraint_initialflowvelocity

        for make, module in (
            (ObjectsFem.makeConstraintFlowVelocity, task_constraint_flowvelocity),
            (ObjectsFem.makeConstraintInitialFlowVelocity, task_constraint_initialflowvelocity),
        ):
            obj = make(self.doc)
            self.doc.recompute()
            panel = module._TaskPanel(obj)
            w = panel._paramWidget
            w.velocityZBox.setChecked(False)
            panel._formulaZEnable(True)
            self.assertTrue(w.formulaZ.isEnabled())
            self.assertFalse(w.velocityZ.isEnabled())
            w.velocityZBox.setChecked(True)
            enabled = w.formulaZ.isEnabled()
            panel._formulaZEnable(not enabled)
            self.assertEqual(w.formulaZ.isEnabled(), enabled)
            panel.reject()

    def test_rotation1d_panel_saves_references(self):
        """PIT-P1177: OK in the Rotation1D panel stores the selected references"""
        from femtaskpanels.task_element_rotation1D import _TaskPanel

        box = self.doc.addObject("Part::Box", "Box")
        rot = ObjectsFem.makeElementRotation1D(self.doc)
        self.doc.recompute()
        panel = _TaskPanel(rot)
        panel.selectionWidget.references = [(box, "Edge1")]
        panel.accept()
        self.assertEqual([(o.Name, tuple(s)) for o, s in rot.References], [("Box", ("Edge1",))])

    def test_edit_mode_shows_hidden_meshes_again(self):
        """PIT-P1211: meshes hidden while a FEM panel is open are visible again afterwards"""
        import Fem

        mesh_obj = self.doc.addObject("Fem::FemMeshObject", "Mesh")
        mesh = Fem.FemMesh()
        for i, p in enumerate([(0, 0, 0), (1, 0, 0), (0, 1, 0), (0, 0, 1)], 1):
            mesh.addNode(*p, i)
        mesh.addVolume([1, 2, 3, 4], 1)
        mesh_obj.FemMesh = mesh
        hidden = self.doc.addObject("Fem::FemMeshObject", "HiddenMesh")
        hidden.FemMesh = mesh
        geo = ObjectsFem.makeElementGeometry1D(self.doc)
        self.doc.recompute()
        mesh_obj.ViewObject.show()
        hidden.ViewObject.hide()
        gui_doc = FreeCADGui.getDocument(self.doc)
        gui_doc.setEdit(geo.Name)
        wait(200)
        self.assertFalse(mesh_obj.ViewObject.Visibility)
        gui_doc.resetEdit()
        wait(200)
        self.assertTrue(mesh_obj.ViewObject.Visibility)
        self.assertFalse(hidden.ViewObject.Visibility)

    def test_unsaved_document_one_error_box(self):
        """PIT-P1131: an unsaved document with 'beside' working directory shows one error box"""
        from PySide import QtWidgets

        from femsolver.run import run_fem_solver

        grp = FreeCAD.ParamGet("User parameter:BaseApp/Preferences/Mod/Fem/General")
        old = grp.GetBool("UseBesideDirectory", False)
        grp.SetBool("UseBesideDirectory", True)
        boxes = []

        def close_box():
            w = QtWidgets.QApplication.activeModalWidget()
            if isinstance(w, QtWidgets.QMessageBox):
                boxes.append(w.text())
                w.accept()

        timer = QtCore.QTimer()
        timer.timeout.connect(close_box)
        timer.start(100)
        try:
            ObjectsFem.makeAnalysis(self.doc, "Analysis")
            solver = ObjectsFem.makeSolverMystran(self.doc, "Mystran")
            self.doc.recompute()
            run_fem_solver(solver)
            wait(300)
            self.assertEqual(len(boxes), 1, boxes)
            boxes.clear()
            solver.ViewObject.Proxy.setEdit(solver.ViewObject)
            wait(300)
            self.assertEqual(len(boxes), 1, boxes)
        finally:
            timer.stop()
            grp.SetBool("UseBesideDirectory", old)

    def test_label_colour_adds_no_nodes(self):
        """PIT-P1057: setting a label colour twice keeps one colour node in the label"""
        import CreateLabels

        FreeCADGui.getDocument(self.doc).activeView()
        label = CreateLabels.createLabel((0.5, 0.5, 0), "text")
        count = label.textSep.getNumChildren()
        label.set_colour((1, 0, 0))
        label.set_colour((0, 1, 0))
        self.assertEqual(label.textSep.getNumChildren(), count)
        label.hide()

    def test_tie_lists_take_faces_and_edges(self):
        """GH-31874: the tie master and slave lists accept a face and an edge together"""
        from PySide import QtWidgets

        from femtaskpanels.task_constraint_tie import _TaskPanel

        box = self.doc.addObject("Part::Box", "Box")
        tie = ObjectsFem.makeConstraintTie(self.doc)
        self.doc.recompute()
        panel = _TaskPanel(tie)
        boxes = []

        def close_box():
            w = QtWidgets.QApplication.activeModalWidget()
            if isinstance(w, QtWidgets.QMessageBox):
                boxes.append(w.text())
                w.accept()

        timer = QtCore.QTimer()
        timer.timeout.connect(close_box)
        timer.start(100)
        try:
            for widget, face, edge in (
                (panel.sel_master, "Face1", "Edge1"),
                (panel.sel_slave, "Face2", "Edge5"),
            ):
                widget.selectionParser((box, face))
                widget.selectionParser((box, edge))
                self.assertEqual(len(widget.references), 2)
        finally:
            timer.stop()
        self.assertEqual(boxes, [])
        panel.reject()

    def test_extraction_summary_warns_without_source(self):
        """PIT-P1125: a summary whose data source was deleted shows the warning text"""
        from PySide import QtGui

        from femguiutils.extract_link_view import _SummaryWidget

        icon = QtGui.QIcon()
        extractor = _Stub(
            Label="Extractor",
            Proxy=_Stub(get_representive_fieldname=lambda obj: "Field"),
            ViewObject=_Stub(Icon=icon, Proxy=_Stub(get_preview=lambda: (icon, "Preview"))),
        )
        widget = _SummaryWidget(None, extractor, None)
        self.assertIn("Extractor", widget.warning.text())
        self.assertIn("not available", widget.warning.text())

    def test_contact_remove_keeps_the_other_side(self):
        """PIT-P1075: removing the slave face keeps the master face"""
        from PySide import QtWidgets

        box = self.doc.addObject("Part::Box", "Box")
        contact = ObjectsFem.makeConstraintContact(self.doc)
        contact.References = [(box, "Face1"), (box, "Face2")]
        self.doc.recompute()
        FreeCADGui.getDocument(self.doc).setEdit(contact.Name)
        wait(300)
        mw = FreeCADGui.getMainWindow()
        slave = mw.findChild(QtWidgets.QListWidget, "lw_referencesSlave")
        master = mw.findChild(QtWidgets.QListWidget, "lw_referencesMaster")
        self.assertEqual((slave.count(), master.count()), (1, 1))
        slave_text = slave.item(0).text()
        slave_face = "Face1" if "Face1" in slave_text else "Face2"
        master_face = "Face2" if slave_face == "Face1" else "Face1"
        # the master face selected with Remove of the slave list stays
        FreeCADGui.Selection.clearSelection()
        FreeCADGui.Selection.addSelection(self.doc.Name, box.Name, master_face)
        mw.findChild(QtWidgets.QToolButton, "btnRemoveSlave").click()
        wait(200)
        self.assertEqual((slave.count(), master.count()), (1, 1))
        subs = lambda: [sub for obj, names in contact.References for sub in names]
        self.assertEqual(sorted(subs()), ["Face1", "Face2"])
        FreeCADGui.Selection.clearSelection()
        FreeCADGui.Selection.addSelection(self.doc.Name, box.Name, slave_face)
        mw.findChild(QtWidgets.QToolButton, "btnRemoveSlave").click()
        wait(200)
        self.assertEqual((slave.count(), master.count()), (0, 1))
        self.assertEqual(subs(), [master_face])
        FreeCADGui.Selection.clearSelection()
        FreeCADGui.Control.closeDialog()

    def test_scalar_clip_panel_labels_and_slider(self):
        """PIT-P1080: the scalar clip panel shows min left, max right and a slider from min"""
        from PySide import QtWidgets

        result, pipeline = self.make_result_pipeline()
        clip = self.doc.addObject("Fem::FemPostScalarClipFilter", "ScalarClip")
        pipeline.addObject(clip)
        self.doc.recompute()
        FreeCADGui.getDocument(self.doc).setEdit(clip.Name)
        wait(300)
        mw = FreeCADGui.getMainWindow()
        lo = float(mw.findChild(QtWidgets.QLabel, "Minimum").text())
        hi = float(mw.findChild(QtWidgets.QLabel, "Maximum").text())
        self.assertLess(lo, hi)
        slider = mw.findChild(QtWidgets.QSlider, "Slider")
        expected = int((clip.Value - lo) / (hi - lo) * 100.0)
        self.assertLessEqual(abs(slider.value() - expected), 1, (lo, hi, clip.Value))
        FreeCADGui.getDocument(self.doc).resetEdit()

    def test_constraint_symbols_update_without_geometry(self):
        """PIT-P1087: gear, bearing and displacement symbols update before they have geometry"""
        disp = self.doc.addObject("Fem::ConstraintDisplacement", "Displacement")
        for name in ("xFree", "yFree", "zFree", "rotxFree", "rotyFree", "rotzFree"):
            setattr(disp, name, False)
            setattr(disp, name, True)
        gear = self.doc.addObject("Fem::ConstraintGear", "Gear")
        gear.Diameter = 50
        gear.ForceAngle = 20
        bearing = self.doc.addObject("Fem::ConstraintBearing", "Bearing")
        bearing.Dist = 5
        self.doc.recompute()
        wait(200)
        box = self.doc.addObject("Part::Box", "Box")
        cyl = self.doc.addObject("Part::Cylinder", "Cylinder")
        self.doc.recompute()
        disp.References = [(box, "Face1")]
        gear.References = [(cyl, "Face1")]
        bearing.References = [(cyl, "Face1")]
        self.doc.recompute()
        gear.Diameter = 60
        gear.ForceAngle = 30
        bearing.Dist = 2
        disp.xFree = False
        self.doc.recompute()
        wait(200)
        self.assertTrue(disp.isValid() or "Invalid" not in disp.State)

    def test_netgen_user_fields_follow_fineness(self):
        """PIT-P1088: the Netgen panel enables growth rate and segment fields only for UserDefined"""
        from PySide import QtWidgets

        box = self.doc.addObject("Part::Box", "Box")
        mesh = self.doc.addObject("Fem::FemMeshShapeNetgenObject", "NetgenMesh")
        mesh.Shape = box
        gui_doc = FreeCADGui.getDocument(self.doc)
        mw = FreeCADGui.getMainWindow()
        for fineness, enabled in (("Moderate", False), ("UserDefined", True)):
            mesh.Fineness = fineness
            gui_doc.setEdit(mesh.Name)
            wait(300)
            growth = mw.findChild(QtWidgets.QDoubleSpinBox, "doubleSpinBox_GrowthRate")
            segs = mw.findChild(QtWidgets.QSpinBox, "spinBox_SegsPerEdge")
            self.assertIsNotNone(growth)
            self.assertEqual(growth.isEnabled(), enabled, fineness)
            self.assertEqual(segs.isEnabled(), enabled, fineness)
            FreeCADGui.Control.closeDialog()
            gui_doc.resetEdit()
            wait(200)

    def test_import_filter_has_no_dat(self):
        """PIT-P1055: the open dialog does not offer *.dat as a FEM mesh format (no reader exists)"""

        def modules(ext):
            found = FreeCAD.getImportType(ext) or []
            return [found] if isinstance(found, str) else list(found)

        self.assertIn("Fem", modules("unv"))
        self.assertNotIn("Fem", modules("dat"))

    def test_post_object_scene_has_triangle_strips(self):
        """PIT-P1108: the post object puts its triangle strip set into the scene graph"""
        result, pipeline = self.make_result_pipeline()
        pipeline.ViewObject.show()
        wait(300)
        self.assertIn("IndexedTriangleStripSet", pipeline.ViewObject.toString())

    def test_netgen_double_click_with_the_active_analysis_elsewhere(self):
        """PIT-P1191: Netgen mesh double click opens the editor when the active analysis is in another document"""
        import FemGui

        other = FreeCAD.newDocument("FemGuiOther")
        try:
            foreign = ObjectsFem.makeAnalysis(other, "Foreign")
            box = self.doc.addObject("Part::Box", "Box")
            analysis = ObjectsFem.makeAnalysis(self.doc, "Analysis")
            mesh = ObjectsFem.makeMeshNetgen(self.doc, "NetgenMesh")
            mesh.Shape = box
            analysis.addObject(mesh)
            self.doc.recompute()
            FreeCAD.setActiveDocument(self.doc.Name)
            FemGui.setActiveAnalysis(foreign)
            mesh.ViewObject.Proxy.doubleClicked(mesh.ViewObject)
            wait(300)
            self.assertTrue(FreeCADGui.getDocument(self.doc).getInEdit())
            FreeCADGui.getDocument(self.doc).resetEdit()
        finally:
            FreeCAD.closeDocument(other.Name)

    def test_mass_flow_rate_panel_label(self):
        """PIT-P1073: a mass flow rate inlet shows the flow rate in kg/s in its panel"""
        from PySide import QtWidgets

        box = self.doc.addObject("Part::Box", "Box")
        inlet = ObjectsFem.makeConstraintFluidBoundary(self.doc, "Inlet")
        inlet.BoundaryType = "inlet"
        inlet.Subtype = "massFlowRate"
        inlet.References = [(box, "Face1")]
        self.doc.recompute()
        FreeCADGui.getDocument(self.doc).setEdit(inlet.Name)
        wait(300)
        label = FreeCADGui.getMainWindow().findChild(QtWidgets.QLabel, "labelBoundaryValue")
        self.assertIsNotNone(label)
        self.assertEqual(label.text(), "flowrate [kg/s]")
        FreeCADGui.Control.closeDialog()

    def test_mesh_view_colours_and_displacements_tolerate_odd_input(self):
        """PIT-P1106: empty or partial node data does nothing harmful; an empty displacement keeps the colours"""
        import Fem

        mesh_obj = self.doc.addObject("Fem::FemMeshObject", "Mesh")
        mesh = Fem.FemMesh()
        for i, p in enumerate([(0, 0, 0), (1, 0, 0), (0, 1, 0), (0, 0, 1)], 1):
            mesh.addNode(*p, i)
        mesh.addVolume([1, 2, 3, 4], 1)
        mesh_obj.FemMesh = mesh
        self.doc.recompute()
        view = mesh_obj.ViewObject
        view.show()
        view.NodeColor = {1: (1.0, 0.0, 0.0, 0.0), 2: (0.0, 1.0, 0.0, 0.0)}
        self.assertTrue(view.NodeColor)
        view.NodeDisplacement = {}
        self.assertTrue(view.NodeColor)
        view.NodeDisplacement = {1: FreeCAD.Vector(1, 0, 0)}
        view.setNodeColorByScalars([1, 2], [0.0, 1.0])
        view.NodeColor = {1000: (0.0, 0.0, 1.0, 0.0)}
        view.NodeDisplacement = {}
        view.resetNodeColor()
        self.assertFalse(
            view.NodeColor and any(c == (0.0, 0.0, 1.0, 0.0) for c in view.NodeColor.values())
        )

    def test_open_file_with_dots_in_the_name_gets_its_highlighter(self):
        """PIT-P1103: FemGui.open picks the highlighter from the last suffix of the name"""
        import os

        import FemGui
        from PySide import QtGui

        path = os.path.join(FreeCAD.getUserCachePath(), "model.v2.inp")
        with open(path, "w") as f:
            f.write("*NODE\n1, 0, 0, 0\n")
        mw = FreeCADGui.getMainWindow()
        before = len(mw.findChildren(QtGui.QSyntaxHighlighter))
        FemGui.open(path, self.doc.Name)
        wait(300)
        after = len(mw.findChildren(QtGui.QSyntaxHighlighter))
        for view in mw.findChildren(QtWidgets.QMdiSubWindow):
            if "model.v2.inp" in view.windowTitle():
                view.close()
        wait(200)
        self.assertEqual(after, before + 1)

    def test_element_set_copy_without_selection_does_nothing(self):
        """PIT-P1077: the copy-result-mesh button of the element set panel does nothing when nothing is selected"""
        from PySide import QtWidgets

        import Fem

        mesh_obj = self.doc.addObject("Fem::FemMeshObject", "Mesh")
        mesh = Fem.FemMesh()
        for i, p in enumerate([(0, 0, 0), (1, 0, 0), (0, 1, 0), (0, 0, 1)], 1):
            mesh.addNode(*p, i)
        mesh.addVolume([1, 2, 3, 4], 1)
        mesh_obj.FemMesh = mesh
        elements = self.doc.addObject("Fem::FemSetElementNodesObject", "Elements")
        elements.FemMesh = mesh_obj
        self.doc.recompute()
        FreeCADGui.getDocument(self.doc).setEdit(elements.Name)
        wait(300)
        button = FreeCADGui.getMainWindow().findChild(QtWidgets.QToolButton, "toolButton_Rename")
        self.assertIsNotNone(button)
        FreeCADGui.Selection.clearSelection()
        button.click()
        wait(200)
        self.assertTrue(FreeCADGui.Control.activeDialog())
        FreeCADGui.Control.closeDialog()

    def test_histogram_property_tooltips_describe_their_property(self):
        """PIT-P1192: the histogram view's hatch density, line colour and line width tooltips say what they set"""
        hist = ObjectsFem.makePostHistogram(self.doc)
        self.doc.recompute()
        data = ObjectsFem.makePostHistogramFieldData(self.doc)
        hist.addObject(data)
        self.doc.recompute()
        view = data.ViewObject
        doc = view.getDocumentationOfProperty
        self.assertEqual(doc("HatchDensity"), "The density of the hatch pattern")
        self.assertEqual(doc("LineColor"), "The color of the bin outline")
        self.assertEqual(doc("LineWidth"), "The width of the bin outline")

    def test_elmer_prepare_reports_a_failing_elmergrid(self):
        """PIT-P1153: ElmerTools.prepare raises when ElmerGrid exits with an error"""
        import os
        import stat
        import tempfile

        from femsolver.elmer import elmertools

        work = tempfile.mkdtemp()
        script = os.path.join(work, "fake_elmergrid.sh")
        with open(script, "w") as f:
            f.write("#!/bin/sh\nexit 3\n")
        os.chmod(script, os.stat(script).st_mode | stat.S_IXUSR)

        class _Mesh:
            class FemMesh:
                @staticmethod
                def write(path):
                    open(path, "w").close()

        class _Writer:
            frames_info = None
            frames_values_file = ""

            def __init__(self, obj, directory):
                pass

            def write_solver_input(self):
                pass

            def getMesh(self):
                return _Mesh

        tools = elmertools.ElmerTools.__new__(elmertools.ElmerTools)
        tools.obj = _Stub(WorkingDirectory=work)
        old_writer, old_binary = elmertools.writer.Writer, elmertools.settings.get_binary
        elmertools.writer.Writer = _Writer
        elmertools.settings.get_binary = lambda name: script
        try:
            with self.assertRaises(RuntimeError):
                tools.prepare()
        finally:
            elmertools.writer.Writer = old_writer
            elmertools.settings.get_binary = old_binary

    def test_color_bar_keeps_its_decimals_when_the_field_changes(self):
        """GH-6950: a new result range kept resetting the color bar to 3 decimals"""
        from PySide import QtGui

        _, pipeline = self.make_result_pipeline()
        for obj in self.doc.Objects:
            if obj is not pipeline and obj.ViewObject:
                obj.ViewObject.Visibility = False
        pipeline.ViewObject.DisplayMode = "Surface"
        pipeline.ViewObject.Field = "Displacement"
        FreeCADGui.SendMsgToActiveView("ViewFit")
        wait(300)
        mdi = FreeCADGui.getMainWindow().findChild(QtWidgets.QMdiArea)
        view = max(
            (
                w
                for w in mdi.activeSubWindow().widget().findChildren(QtWidgets.QWidget)
                if w.metaObject().className() == "QOpenGLWidget"
            ),
            key=lambda w: w.width() * w.height(),
        )
        seen = {}

        def answer_dialog():
            # the color bar options dialog: read the decimals, maybe set them, accept
            dialog = QtWidgets.QApplication.activeModalWidget()
            spin = dialog.findChild(QtWidgets.QSpinBox, "spinBoxDecimals") if dialog else None
            if not spin:
                return
            seen["decimals"] = spin.value()
            if "set" in seen:
                spin.setValue(seen.pop("set"))
            dialog.findChild(QtWidgets.QDialogButtonBox).button(
                QtWidgets.QDialogButtonBox.Ok
            ).click()

        timer = QtCore.QTimer()
        timer.timeout.connect(answer_dialog)
        timer.start(100)

        def open_options():
            # double-click along the right edge until the color bar answers
            seen.pop("decimals", None)
            spots = [(dx, fy) for fy in (0.5, 0.35, 0.65) for dx in range(4, 300, 6)]
            for dx, fy in spots:
                pos = QtCore.QPoint(view.width() - dx, int(view.height() * fy))
                for _ in range(2):
                    for kind, buttons in (
                        (QtCore.QEvent.MouseButtonPress, QtCore.Qt.LeftButton),
                        (QtCore.QEvent.MouseButtonRelease, QtCore.Qt.NoButton),
                    ):
                        event = QtGui.QMouseEvent(
                            kind,
                            QtCore.QPointF(pos),
                            QtCore.QPointF(view.mapToGlobal(pos)),
                            QtCore.Qt.LeftButton,
                            buttons,
                            QtCore.Qt.NoModifier,
                        )
                        QtWidgets.QApplication.sendEvent(view, event)
                    wait(30)
                wait(250)
                if "decimals" in seen:
                    return True
            return False

        try:
            seen["set"] = 5
            self.assertTrue(open_options())
            pipeline.ViewObject.Field = "von Mises Stress"
            self.doc.recompute()
            wait(200)
            self.assertTrue(open_options())
        finally:
            timer.stop()
        self.assertEqual(seen["decimals"], 5)
