# SPDX-License-Identifier: LGPL-2.1-or-later
"""Window checks for CAM job panels and small CAM fixes. Run: FCGUI_PLATFORM=offscreen fcgui.sh cam_window_check.py"""

import os
import sys
import types
import tempfile
import traceback
from types import SimpleNamespace

import FreeCAD as App
import FreeCADGui as Gui
from PySide import QtCore, QtGui

LOG = os.environ.get("CAM_WINDOW_LOG", os.path.join(tempfile.gettempdir(), "cam_window_check.log"))
out = open(LOG, "w", buffering=1)
bad = []


def _watchdog():
    w = QtGui.QApplication.activeModalWidget()
    if w is not None:
        w.close()
    out.write("WATCHDOG timeout\n")
    out.close()
    os._exit(1)


QtCore.QTimer.singleShot(120000, _watchdog)


def check(cond, msg):
    out.write(("ok   " if cond else "FAIL ") + msg + "\n")
    if not cond:
        bad.append(msg)


def pump(n=3):
    for _ in range(n):
        QtGui.QApplication.processEvents()


def make_job(name):
    import Path.Main.Gui.Job as PathJobGui

    doc = App.newDocument(name)
    box = doc.addObject("Part::Box", "Box")
    doc.recompute()
    job = PathJobGui.Create([box], openTaskPanel=False)
    doc.recompute()
    return doc, job


def test_pick_target_toggle_without_model_group():  # GH-31471
    doc, job = make_job("CJob1")
    job.ViewObject.Proxy.openTaskPanel()
    panel = job.ViewObject.Proxy.taskPanel
    job.Model = None
    try:
        panel.togglePickTarget(True)
        check(True, "the pick-target toggle tolerates a Job without a Model group")
    except AttributeError as e:
        check(False, "togglePickTarget raised %r" % (e,))
    Gui.Control.closeDialog()
    App.closeDocument(doc.Name)


def test_stock_material_dialog_has_main_window_parent():  # GH-30281
    import Path.Main.Gui.Job as PathJobGui

    doc, job = make_job("CJob2")
    job.ViewObject.Proxy.openTaskPanel()
    panel = job.ViewObject.Proxy.taskPanel
    seen = {}

    class FakeDialog:
        uuid = None

        def __init__(self, parent=None, current_uuid=None):
            seen["parent"] = parent

        def exec_(self):
            return 0

    orig = PathJobGui.MaterialDialog
    PathJobGui.MaterialDialog = FakeDialog
    try:
        panel.assignMaterial()
    finally:
        PathJobGui.MaterialDialog = orig
    check(
        seen.get("parent") is Gui.getMainWindow(),
        "the stock material dialog is parented to the main window",
    )
    Gui.Control.closeDialog()
    App.closeDocument(doc.Name)


def test_tool_bit_to_dict_skips_a_property_it_excluded():  # PIT-P1018
    from Path.Tool.toolbit import ToolBitEndmill

    doc = App.newDocument("CBit")
    bit = (
        ToolBitEndmill.from_shape_id("endmill")
        if hasattr(ToolBitEndmill, "from_shape_id")
        else None
    )
    check(bit is not None, "an endmill tool bit can be built")
    names = [n for n in bit._tool_bit_shape.get_parameters()]
    victim = names[0]
    bit.obj.removeProperty(victim)
    parameter = bit.to_dict()["parameter"]
    check(
        victim not in parameter,
        "to_dict leaves out the property %s it reported as excluded (%r)"
        % (victim, parameter.get(victim)),
    )
    App.closeDocument(doc.Name)


def test_job_chooser_returns_the_matching_job():  # PIT-P1029
    from types import SimpleNamespace
    from unittest import mock
    import PathScripts.PathUtilsGui as UtilsGui

    target = SimpleNamespace(Label="Part")
    job_a = SimpleNamespace(
        Label="Job",
        Name="Job",
        Model=SimpleNamespace(Group=[]),
        Proxy=SimpleNamespace(baseObjects=lambda j: []),
    )
    job_b = SimpleNamespace(
        Label="Job",
        Name="Job001",
        Model=SimpleNamespace(Group=[]),
        Proxy=SimpleNamespace(baseObjects=lambda j: [target]),
    )
    chooser = UtilsGui.PathUtilsUserInput()
    with mock.patch.object(Gui.Selection, "getSelection", return_value=[target]), mock.patch.object(
        UtilsGui.PathUtils, "findParentJob", return_value=None
    ):
        check(
            chooser.chooseJob([job_a, job_b]) is job_b,
            "the only job holding the selection is returned, not the first job",
        )
        job_b.Proxy = SimpleNamespace(baseObjects=lambda j: [])
        shown = []

        def pick(parent, title, text, labels):
            shown.extend(labels)
            return labels[1], True

        with mock.patch.object(UtilsGui.QInputDialog, "getItem", side_effect=pick):
            chosen = chooser.chooseJob([job_a, job_b])
        check(
            shown == ["Job (Job)", "Job (Job001)"] and chosen is job_b,
            "jobs with one label are listed with their names and the picked one is returned (got %r)"
            % shown,
        )


def test_setup_sheet_create_commits_its_transaction():  # PIT-P0906
    import Path.Base.Gui.SetupSheet as SetupSheetGui

    doc = App.newDocument("CSheet")
    sheet = SetupSheetGui.Create()
    check(sheet.ViewObject is not None, "the setup sheet is created with its view object")
    check(
        "Create SetupSheet" in doc.UndoNames,
        "the creation is one committed transaction named Create SetupSheet (undo names %r)"
        % (doc.UndoNames,),
    )
    App.closeDocument(doc.Name)


def test_import_base_geometry_with_unknown_label():  # PIT-P0995
    from types import SimpleNamespace
    import Path.Op.Gui.Base as OpGuiBase

    doc = App.newDocument("CImport")
    fake = SimpleNamespace(
        form=SimpleNamespace(
            geometryImportList=SimpleNamespace(currentText=lambda: "no such operation")
        )
    )
    try:
        OpGuiBase.TaskPanelBaseGeometryPage.importBaseGeometry(fake)
        check(True, "importing base geometry from a label that matches nothing does nothing")
    except IndexError:
        check(False, "importBaseGeometry raised IndexError for an unknown label")
    App.closeDocument(doc.Name)


def test_array_rejects_base_without_tool_controller():  # PIT-P0992
    import Path.Op.Gui.Array as Array

    doc = App.newDocument("CArray")
    op = doc.addObject("Path::FeaturePython", "Op")
    fake = SimpleNamespace(Base=[op])
    ok = Array.ObjectArray.isBaseCompatible(None, fake)
    check(ok is False, "an array of a toolpath without tool controller is not compatible (%r)" % ok)
    App.closeDocument(doc.Name)


def test_toolbit_save_is_active_for_a_bit_without_file():  # PIT-P1025
    from Path.Tool.toolbit.ui.cmd import CommandToolBitSave

    fake = SimpleNamespace(selectedTool=lambda: SimpleNamespace(), saveAs=True)
    try:
        res = CommandToolBitSave.IsActive(fake)
        check(res is True, "ToolBitSave.IsActive tolerates a tool bit without File (%r)" % res)
    except AttributeError as e:
        check(False, "ToolBitSave.IsActive raised %r" % (e,))


def test_copy_command_with_empty_selection():  # PIT-P0994
    import Path.Op.Gui.Copy as Copy

    doc = App.newDocument("CCopy")
    Gui.Selection.clearSelection()
    real = Gui.doCommand
    errors = []

    def run(code):
        try:
            exec(code, {"FreeCAD": App, "FreeCADGui": Gui})
        except Exception as e:
            errors.append(e)

    Gui.doCommand = run
    try:
        Copy.CommandPathCopy().Activated()
    finally:
        Gui.doCommand = real
    check(
        not errors, "the Copy command with nothing selected reports instead of raising %r" % errors
    )
    App.closeDocument(doc.Name)


def test_image_builder_keeps_the_original_visibility():  # PIT-P0984
    from Path.Main.Sanity.ImageBuilder import GuiImageBuilder

    doc, job = make_job("CImg")
    fake = SimpleNamespace(doc=Gui.getDocument(doc.Name))
    visible = [o.Name for o in doc.Objects if o.Visibility]
    GuiImageBuilder.record_visibility(fake)
    GuiImageBuilder.record_visibility(fake)
    check(
        [o.Name for o in fake.visible] == visible and visible,
        "the second record_visibility keeps the user's visible objects %r (got %r)"
        % (visible, [o.Name for o in fake.visible]),
    )
    App.closeDocument(doc.Name)


def test_camotics_slider_uses_set_enabled():  # PIT-P0982
    from unittest import mock

    sys.modules.setdefault("camotics", mock.MagicMock())
    from Path.Main.Gui.Camotics import CAMoticsUI

    calls = []
    slider = SimpleNamespace(setEnabled=lambda v: calls.append(v))
    fake = SimpleNamespace(
        form=SimpleNamespace(timeSlider=slider, progressBar=SimpleNamespace(setValue=lambda v: 0))
    )
    CAMoticsUI.calculating(fake, 1.0)
    CAMoticsUI.calculating(fake, 0.5)
    check(calls == [True, False], "calculating() calls setEnabled(progress == 1) (%r)" % calls)


def test_simulator_setup_tries_each_operation_for_a_tool():  # PIT-P0981
    import Path.Main.Gui.Simulator as Sim

    Checked = QtCore.Qt.CheckState.Checked
    item = SimpleNamespace(checkState=lambda: Checked)
    seen = []
    cmds = SimpleNamespace(Path=SimpleNamespace(Commands=[1]))
    fake = SimpleNamespace(
        taskForm=SimpleNamespace(
            form=SimpleNamespace(
                listOperations=SimpleNamespace(count=lambda: 3, item=lambda i: item)
            )
        ),
        operations=[cmds, cmds, cmds],
        job=SimpleNamespace(Stock=SimpleNamespace(Shape=None)),
        isVoxel=False,
        cutMaterial=SimpleNamespace(),
        tool=None,
        UpdateProgress=lambda: None,
    )

    def setup_op(i):
        seen.append(i)
        if i == 1:
            fake.tool = object()

    fake.SetupOperation = setup_op
    Sim.PathSimulation.SetupSimulation(fake)
    check(
        seen == [0, 1],
        "SetupSimulation advances to the next operation until a tool is found (%r)" % seen,
    )


def test_tag_panel_applies_fields_inside_the_transaction():  # PIT-P0973
    import Path.Dressup.Gui.Tags as TagsGui

    doc = App.newDocument("CTag")
    App.setActiveDocument(doc.Name)
    doc.openTransaction("Edit HoldingTags Dress-up")

    def get_fields():
        doc.addObject("App::FeaturePython", "Made")

    fake = SimpleNamespace(isDirty=True, getFields=get_fields, cleanup=lambda gui: None)
    TagsGui.PathDressupTagTaskPanel.accept(fake)
    doc.undo()
    check(
        doc.getObject("Made") is None,
        "the field changes made on accept are undone with the dialog's transaction",
    )
    App.closeDocument(doc.Name)


def test_rotary_arc_segment_count_uses_radians():  # PIT-P0882
    import Path
    from pivy import coin

    doc = App.newDocument("CArcA")
    feat = doc.addObject("Path::Feature", "Arc")
    cmds = [Path.Command("G0", {"X": 10, "Y": 0, "Z": 0})]
    cmds.append(Path.Command("G2", {"X": -10, "Y": 0, "I": -10, "J": 0, "A": 90}))
    feat.Path = Path.Path(cmds)
    doc.recompute()
    pump()
    sa = coin.SoSearchAction()
    sa.setType(coin.SoCoordinate3.getClassTypeId())
    sa.setInterest(coin.SoSearchAction.ALL)
    sa.apply(feat.ViewObject.RootNode)
    counts = [p.getTail().point.getNum() for p in sa.getPaths()]
    # a half circle with 90 deg of A: 3/(0.2/pi) = 47 segments, not 3/(0.2/90) = 1350
    check(counts and max(counts) < 300, "rotary arc drawn with %r points" % counts)
    App.closeDocument(doc.Name)


def test_sim_set_base_shape_accepts_keywords():  # PIT-P1038
    import Part
    import CAMSimulator

    doc = App.newDocument("CSimKw")
    sim = CAMSimulator.PathSim()
    sim.ResetSimulation(Gui.getDocument(doc.Name))
    try:
        sim.SetBaseShape(shape=Part.makeBox(5, 5, 5), resolution=0.5)
        check(True, "CAMSim SetBaseShape takes shape= and resolution= keywords")
    except TypeError as e:
        check(False, "SetBaseShape keyword call raised %r" % (e,))
    pump()
    for w in QtGui.QApplication.topLevelWidgets():
        if "Simulat" in type(w).__name__:
            w.close()
    App.closeDocument(doc.Name)


def test_camotics_version_probe_has_a_timeout():  # PIT-P0898
    import subprocess
    from unittest import mock
    import Path.GuiInit as GuiInit

    seen = {}

    def run(*args, **kwargs):
        seen.update(kwargs)
        raise subprocess.TimeoutExpired(args[0], kwargs.get("timeout"))

    saved = GuiInit.Processed
    GuiInit.Processed = False
    # patch.dict would also drop every module Startup imports, so only camotics is added
    had = "camotics" in sys.modules
    sys.modules.setdefault("camotics", mock.MagicMock())
    try:
        with mock.patch.object(GuiInit.subprocess, "run", side_effect=run):
            GuiInit.Startup()
        check(seen.get("timeout"), "the camotics --version probe passes a timeout (%r)" % seen)
    except subprocess.SubprocessError as e:
        check(False, "a hanging camotics probe escaped Startup: %r" % (e,))
    finally:
        GuiInit.Processed = saved
        if not had:
            del sys.modules["camotics"]


def test_area_and_shape_commands_do_nothing_without_usable_input():  # PIT-P0892
    import PathGui  # registers CAM_Area and CAM_Shape

    doc = App.newDocument("CAreaEmpty")
    box = doc.addObject("Part::Box", "Box")
    doc.recompute()
    Gui.Selection.clearSelection()
    Gui.runCommand("CAM_Area")
    Gui.Selection.addSelection(box, "Vertex1")  # not a face or an edge: ignored by CAM_Shape
    Gui.runCommand("CAM_Shape")
    pump()
    names = [o.Name for o in doc.Objects]
    check(names == ["Box"], "no empty Path Area or Path Shape is created (%r)" % names)
    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(box, "Face6")
    Gui.runCommand("CAM_Shape")  # control: a usable face does create one
    pump()
    made = [o.TypeId for o in doc.Objects if o.Name != "Box"]
    check("Path::FeatureShape" in made, "a face selection still creates a Path Shape (%r)" % made)
    Gui.Selection.clearSelection()
    App.closeDocument(doc.Name)


def test_path_compound_dialog_skips_a_deleted_path_and_is_undoable():  # PIT-P0891
    import Path
    import PathGui  # noqa: F401  (view provider of Path::FeatureCompound)

    doc = App.newDocument("CCompound")
    doc.UndoMode = 1
    paths = []
    for name in ("P1", "P2"):
        p = doc.addObject("Path::Feature", name)
        p.Path = Path.Path([Path.Command("G1", {"X": 1})])
        paths.append(p)
    comp = doc.addObject("Path::FeatureCompound", "Compound")
    comp.Group = paths
    doc.recompute()
    doc.commitTransaction()
    Gui.getDocument(doc.Name).setEdit(comp.Name)
    pump()
    doc.removeObject("P2")  # the dialog still lists it
    doc.commitTransaction()
    before = doc.UndoCount
    dialog = Gui.Control.activeTaskDialog()
    try:
        dialog.accept()
        pump()
        names = [o.Name for o in comp.Group]
        check(
            names == ["P1"] and doc.UndoCount == before + 1,
            "accept keeps the paths that exist in one undo step (%r, %r)"
            % (names, doc.UndoNames[:1]),
        )
    except Exception as e:
        check(False, "accept raised %r" % (e,))
    Gui.Control.closeDialog()
    App.closeDocument(doc.Name)


def test_toolbit_browser_error_is_translated_from_a_fixed_string():  # PIT-P0940
    from unittest import mock
    from Path.Tool.toolbit.ui import browser

    def fail(uri):
        raise RuntimeError("disk on fire")

    keys = []
    real = App.Qt.translate

    def translate(context, text, *args):
        keys.append(text)
        return real(context, text, *args)

    item = mock.MagicMock()
    item.data.return_value = "toolbitasset://5mm_Endmill"
    widget = SimpleNamespace(_asset_manager=SimpleNamespace(get=fail))
    with mock.patch.object(browser.QMessageBox, "critical") as critical:
        with mock.patch.object(App.Qt, "translate", side_effect=translate):
            browser.ToolBitBrowserWidget._on_item_double_clicked(widget, item)
    shown = critical.call_args[0][2] if critical.call_args else None
    check(
        "Failed to load toolbit: {0}" in keys and shown == "Failed to load toolbit: disk on fire",
        "the error text is looked up by a fixed key and formatted after (%r, %r)" % (keys, shown),
    )


def test_dropping_tools_onto_the_shown_library_keeps_them():  # PIT-P0935
    from unittest import mock
    from Path.Tool.library.ui import editor

    library = mock.MagicMock()
    library.get_id.return_value = "lib1"
    toolbit = mock.MagicMock()
    event = mock.MagicMock()
    payload = b"toolbits: ['toolbitasset://5mm_Endmill']"
    event.mimeData.return_value.data.return_value.data.return_value = payload
    item = mock.MagicMock()
    item.data.return_value = "lib1"
    me = mock.MagicMock()
    me.listModel.itemFromIndex.return_value = item
    me.browser.get_current_library.return_value = library

    def get(uri, depth=0):
        return library if str(uri).startswith("toolbitlibrary://") else toolbit

    with mock.patch.object(editor.cam_assets, "get", side_effect=get):
        with mock.patch.object(editor.cam_assets, "add"):
            editor.LibraryEditor._handle_drop(me, event)
    check(
        not library.remove_bit.called,
        "dropping onto the library being shown does not remove its tools (remove_bit %r)"
        % library.remove_bit.call_args_list,
    )


def test_gcode_open_imports_a_macro_preprocessor_from_a_scripts_named_path():  # PIT-P0893
    import PathGui

    root = tempfile.mkdtemp()
    macros = os.path.join(root, "myscripts")  # contains "scripts" but is not the scripts folder
    os.makedirs(macros)
    marker = os.path.join(root, "opened.txt")
    with open(os.path.join(macros, "lanetest_pre.py"), "w") as f:
        f.write("import builtins\n\ndef open(filename):\n")
        f.write("    builtins.open(%r, 'w').write(filename)\n" % marker)
    gcode = os.path.join(root, "part.nc")
    with open(gcode, "w") as f:
        f.write("G0 X1\n")
    grp = App.ParamGet("User parameter:BaseApp/Preferences/Macro")
    saved = grp.GetString("MacroPath")
    grp.SetString("MacroPath", macros)
    sys.path.insert(0, macros)

    def choose():
        dlg = QtGui.QApplication.activeModalWidget()
        if dlg is None:
            QtCore.QTimer.singleShot(100, choose)
            return
        combo = dlg.findChild(QtGui.QComboBox)
        combo.setCurrentIndex(combo.findText("lanetest_pre"))
        dlg.accept()

    QtCore.QTimer.singleShot(100, choose)
    try:
        PathGui.open(gcode)
    except Exception as e:
        check(False, "opening with a macro preprocessor raised %r" % (e,))
    finally:
        grp.SetString("MacroPath", saved)
        sys.path.remove(macros)
    check(os.path.exists(marker), "the preprocessor in %s was imported and run" % macros)


def _sim_base_coverage(sim, shape, resolution):
    """Share of the simulator view covered by the base shape alone, as drawn by OpenGL."""
    import time

    sim.SetBaseShape(shape, resolution)
    end = time.time() + 1.5
    while time.time() < end:
        QtGui.QApplication.processEvents()
    view = [
        w
        for w in QtGui.QApplication.allWidgets()
        if w.metaObject().className() == "CAMSimulator::DlgCAMSimulator"
    ][0]
    img = view.grab().toImage()
    background = img.pixel(2, 2)
    pixels = [img.pixel(x, y) for y in range(0, img.height(), 4) for x in range(0, img.width(), 4)]
    return sum(1 for p in pixels if p != background) / len(pixels)


def test_sim_draws_a_base_mesh_beyond_65535_vertices():  # PIT-P1035
    import time
    import Part
    import CAMSimulator

    if QtGui.QGuiApplication.platformName() == "offscreen":
        out.write(
            "skip the simulator needs OpenGL: run this file without FCGUI_PLATFORM=offscreen\n"
        )
        return
    doc = App.newDocument("CSimBig")
    sim = CAMSimulator.PathSim()
    sim.ResetSimulation(Gui.getDocument(doc.Name))
    sim.BeginSimulation(Part.makeBox(50, 50, 10, App.Vector(-25, -25, -10)), 5)
    end = time.time() + 1.5
    while time.time() < end:
        QtGui.QApplication.processEvents()
    button = [w for w in QtGui.QApplication.allWidgets() if w.objectName() == "stockModelButton"]
    button[0].click()  # stock -> base only
    sphere = Part.makeSphere(15, App.Vector(0, 0, 15))
    fine = 0.002
    count = len(sphere.tessellate(fine)[0])
    coarse_cover = _sim_base_coverage(sim, sphere, 1.0)
    fine_cover = _sim_base_coverage(sim, sphere, fine)
    check(
        count > 65535 and coarse_cover > 0.05 and abs(fine_cover - coarse_cover) < 0.01,
        "a %d-vertex base mesh covers the view like a coarse one (%.3f vs %.3f)"
        % (count, fine_cover, coarse_cover),
    )
    for w in QtGui.QApplication.topLevelWidgets():
        if "Simulat" in type(w).__name__:
            w.close()
    App.closeDocument(doc.Name)


Gui.getMainWindow().showMinimized()
for t in [v for k, v in sorted(globals().items()) if k.startswith("test_")]:
    try:
        t()
    except Exception:
        check(False, t.__name__ + " raised " + traceback.format_exc())
out.write("FAILED %d\n" % len(bad) if bad else "ALL OK\n")
out.close()
os._exit(1 if bad else 0)
