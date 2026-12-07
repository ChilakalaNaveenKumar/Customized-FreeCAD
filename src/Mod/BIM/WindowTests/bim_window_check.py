# SPDX-License-Identifier: LGPL-2.1-or-later
"""Window checks for BIM view-provider fixes. Run: FCGUI_PLATFORM=offscreen fcgui.sh bim_window_check.py"""

import os
import tempfile
import time
import traceback

import FreeCAD as App
import FreeCADGui as Gui
from PySide import QtCore, QtGui

LOG = os.environ.get("BIM_WINDOW_LOG", os.path.join(tempfile.gettempdir(), "bim_window_check.log"))
out = open(LOG, "w", buffering=1)
bad = []
# the first-run Welcome dialog would block the run
App.ParamGet("User parameter:BaseApp/Preferences/Mod/BIM").SetBool("FirstTime", False)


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


def test_floor_context_menu_converts_to_building_part():  # PIT-P0363
    import Arch
    from draftutils import todo

    Gui.activateWorkbench("BIMWorkbench")
    doc = App.newDocument("BFloor")
    import ArchFloor

    floor = doc.addObject(
        "App::DocumentObjectGroupPython", "Floor"
    )  # the legacy floor type the menu belongs to
    ArchFloor._Floor(floor)
    ArchFloor._ViewProviderFloor(floor.ViewObject)
    doc.recompute()
    menu = QtGui.QMenu()
    floor.ViewObject.Proxy.setupContextMenu(floor.ViewObject, menu)
    actions = [a for a in menu.actions() if "BuildingPart" in a.text()]
    check(len(actions) == 1, "the floor context menu offers the BuildingPart conversion")
    queued = []
    original = todo.ToDo.delay
    todo.ToDo.delay = staticmethod(lambda func, arg: queued.append((func, arg)))
    try:
        floor.ViewObject.Proxy.convertToBuildingPart()
    finally:
        todo.ToDo.delay = original
    check(
        len(queued) == 1 and queued[0][0] is Arch.convertFloors,
        "the conversion queues Arch.convertFloors for the floor",
    )
    App.closeDocument(doc.Name)


def test_a_site_restore_timers_survive_a_closed_document():  # OUR-LOG-03
    import sys
    import Arch
    from PySide import QtCore

    doc = App.newDocument("BSiteT")
    Arch.makeSite()
    doc.recompute()
    path = os.path.join(tempfile.mkdtemp(), "site.FCStd")
    doc.saveAs(path)
    App.closeDocument(doc.Name)
    errors = []
    real = sys.excepthook
    sys.excepthook = lambda t, v, tb: errors.append(t.__name__)
    try:
        App.closeDocument(App.openDocument(path, True).Name)
        end = time.time() + 1.0
        while time.time() < end:
            QtGui.QApplication.processEvents()
    finally:
        sys.excepthook = real
    check(
        "ReferenceError" not in errors,
        "closing a document right after opening a Site raises no ReferenceError (%r)" % errors,
    )


def test_wall_context_menu_names_the_flip_action():  # GH-27683
    import Arch
    import Draft

    Gui.activateWorkbench("BIMWorkbench")
    doc = App.newDocument("BWallMenu")
    wall = Arch.makeWall(Draft.make_line(App.Vector(0, 0, 0), App.Vector(2000, 0, 0)))
    doc.recompute()
    menu = QtGui.QMenu()
    wall.ViewObject.Proxy.setupContextMenu(wall.ViewObject, menu)
    texts = [a.text() for a in menu.actions()]
    flip = [a for a in menu.actions() if "Flip" in a.text()]
    check(
        len(flip) == 1 and "Left/Right" in flip[0].text() and flip[0].toolTip(),
        "the wall context menu explains that the flip swaps Left/Right alignment (%r)" % (texts,),
    )
    App.closeDocument(doc.Name)


def test_library_download_failure_is_reported_and_restores_the_cursor():  # GH-31925
    import urllib.error
    import urllib.request
    from bimcommands.BimLibrary import BIM_Library_TaskPanel

    def refuse(url, *args, **kwargs):
        raise urllib.error.URLError("no connection")

    real = urllib.request.urlopen
    urllib.request.urlopen = refuse
    try:
        try:
            result = BIM_Library_TaskPanel.download(
                None, "http://example.invalid/lib/missing_x.ifc"
            )
            check(result is None, "a failed download returns None (%r)" % (result,))
        except Exception as e:
            check(False, "a failed download raised %r" % (e,))
    finally:
        urllib.request.urlopen = real
    check(
        QtGui.QApplication.overrideCursor() is None,
        "the busy cursor is restored after a failed download",
    )
    while QtGui.QApplication.overrideCursor() is not None:
        QtGui.QApplication.restoreOverrideCursor()


def _structure(doc, shape):
    import Arch
    import Part

    base = doc.addObject("Part::Feature", "Base")
    base.Shape = shape
    obj = Arch.makeStructure(base)
    obj.GlobalId = "0Lane0Diff0Z0000000001"
    obj.Material = Arch.makeMaterial("Concrete")
    doc.recompute()
    return obj


def test_diff_reports_a_shape_that_only_changed_in_z():  # PIT-P0336
    import Part
    from bimcommands import BimDiff

    for name in list(App.listDocuments()):
        App.closeDocument(name)
    other = App.newDocument("DiffNew")
    # same volume, centre, XMin and YMin as the main box; only ZMin differs (-5 vs 0)
    body = Part.makeBox(10, 10, 9.8, App.Vector(0, 0, 0.1))
    rod = Part.makeBox(1, 1, 20, App.Vector(0, 0, -5))
    _structure(other, Part.makeCompound([body, rod]))
    main = App.newDocument("DiffMain")
    _structure(main, Part.makeBox(10, 10, 10))
    App.setActiveDocument(main.Name)
    real = QtGui.QMessageBox.question
    QtGui.QMessageBox.question = staticmethod(lambda *a, **k: QtGui.QMessageBox.Yes)
    try:
        BimDiff.BIM_Diff().Activated()
    finally:
        QtGui.QMessageBox.question = real
    check(
        main.getObject("Modified") is not None,
        "Diff marks an object whose ZMin moved as modified (%r)" % [o.Name for o in main.Objects],
    )
    App.closeDocument(main.Name)
    App.closeDocument(other.Name)


def _answer_yes_to_message_boxes():
    """Clicks Yes on every question box while a command runs; returns the timer and the texts."""
    seen = []

    def click():
        box = QtGui.QApplication.activeModalWidget()
        if isinstance(box, QtGui.QMessageBox):
            seen.append(box.text())
            box.button(QtGui.QMessageBox.Yes).click()

    timer = QtCore.QTimer()
    timer.timeout.connect(click)
    timer.start(100)
    return timer, seen


def test_diff_dialogs_mark_and_update_a_changed_material():  # OUR-BIM-04
    import Part
    from bimcommands import BimDiff

    for name in list(App.listDocuments()):
        App.closeDocument(name)
    other = App.newDocument("DiffMatNew")
    _structure(other, Part.makeBox(10, 10, 10)).Material.Label = "Steel"
    main = App.newDocument("DiffMatMain")
    mainobj = _structure(main, Part.makeBox(10, 10, 10))
    App.setActiveDocument(main.Name)
    timer, seen = _answer_yes_to_message_boxes()
    try:
        BimDiff.BIM_Diff().Activated()
    finally:
        timer.stop()
    ghost = other.getObject("Material_changed")
    check(
        ghost is not None and abs(ghost.Shape.Volume - 1000) < 1e-6,
        "Diff shows the object whose material changed as a ghost (%r, %d dialogs)"
        % ([o.Name for o in other.Objects], len(seen)),
    )
    check(
        mainobj.Material.Label == "Steel",
        "answering Yes renames the main material (%r)" % mainobj.Material.Label,
    )
    App.closeDocument(main.Name)
    App.closeDocument(other.Name)


def test_reference_shows_its_shape_again_after_lightweight_mode():  # GH-26091
    import Arch
    from pivy import coin

    def faces(reference):
        action = coin.SoSearchAction()
        action.setType(coin.SoIndexedFaceSet.getClassTypeId())
        action.setInterest(coin.SoSearchAction.ALL)
        action.setSearchingAll(True)
        action.apply(reference.ViewObject.SwitchNode.getChild(0))
        paths = action.getPaths()
        return sum(paths[i].getTail().coordIndex.getNum() for i in range(paths.getLength()))

    source = App.newDocument("ReferenceSource")
    part = Arch.makeBuildingPart()
    part.addObject(source.addObject("Part::Box", "Box"))
    part.ViewObject.SaveInventor = True
    source.recompute()
    path = os.path.join(tempfile.mkdtemp(), "source.FCStd")
    source.saveAs(path)
    name = part.Name
    App.closeDocument(source.Name)
    doc = App.newDocument("ReferenceMain")
    reference = Arch.makeReference(path, name)
    doc.recompute()
    normal = faces(reference)
    reference.ReferenceMode = "Lightweight"
    doc.recompute()
    light = reference.Shape.isNull()
    reference.ReferenceMode = "Normal"
    doc.recompute()
    check(
        normal > 0 and light and faces(reference) == normal and len(reference.Shape.Faces) == 6,
        "a reference set back to Normal shows its faces again (%d before, %d after, %d shape faces)"
        % (normal, faces(reference), len(reference.Shape.Faces)),
    )
    os.remove(path)
    App.closeDocument(doc.Name)


def test_ifc_colour_dict_transparency_is_a_percentage():  # PIT-P0325
    from importers import importIFCHelper

    doc = App.newDocument("IfcColours")
    box = doc.addObject("Part::Box", "Box")
    doc.recompute()
    importIFCHelper.applyColorDict(doc, {"Box": (1.0, 0.0, 0.0, 40.0)})
    check(
        box.ViewObject.Transparency == 40,
        "an IFC transparency of 40 %% stays 40 (%r)" % box.ViewObject.Transparency,
    )
    App.closeDocument(doc.Name)


def test_multi_material_wall_alpha_uses_the_percentage():  # PIT-P0371
    import Arch
    import Draft

    doc = App.newDocument("WallAlpha")
    mats = []
    for name in ("Glass", "Gel"):
        m = Arch.makeMaterial(name)
        m.Transparency = 50
        mats.append(m)
    multi = Arch.makeMultiMaterial()
    multi.Materials = mats
    multi.Names = ["a", "b"]
    multi.Thicknesses = [100, 100]
    line = Draft.makeLine(App.Vector(0, 0, 0), App.Vector(2000, 0, 0))
    wall = Arch.makeWall(line, width=200, height=1000)
    wall.Material = multi
    doc.recompute()
    alphas = sorted({round(c[3], 3) for c in wall.ViewObject.DiffuseColor})
    check(
        len(wall.Shape.Solids) == 2 and alphas == [0.5],
        "a 50 %% transparent layer gives alpha 0.5 (%r, %d solids)"
        % (alphas, len(wall.Shape.Solids)),
    )
    App.closeDocument(doc.Name)


def _write_styled_ifc(path, transparency):
    """A site holding one 2 x 0.2 x 1 m proxy with a coloured, partly transparent surface style."""
    import ifcopenshell
    import ifcopenshell.api

    run = ifcopenshell.api.run
    f = ifcopenshell.file(schema="IFC4")
    project = run("root.create_entity", f, ifc_class="IfcProject", name="P")
    run("unit.assign_unit", f)
    model = run("context.add_context", f, context_type="Model")
    body = run(
        "context.add_context",
        f,
        context_type="Model",
        context_identifier="Body",
        target_view="MODEL_VIEW",
        parent=model,
    )
    site = run("root.create_entity", f, ifc_class="IfcSite", name="S")
    run("aggregate.assign_object", f, relating_object=project, products=[site])
    proxy = run("root.create_entity", f, ifc_class="IfcBuildingElementProxy", name="Glassy")
    run("spatial.assign_container", f, relating_structure=site, products=[proxy])
    rep = run(
        "geometry.add_wall_representation", f, context=body, length=2, height=1, thickness=0.2
    )
    run("geometry.assign_representation", f, product=proxy, representation=rep)
    style = run("style.add_style", f, name="glass")
    colour = {"Name": None, "Red": 0.2, "Green": 0.4, "Blue": 0.8}
    run(
        "style.add_surface_style",
        f,
        style=style,
        ifc_class="IfcSurfaceStyleShading",
        attributes={"SurfaceColour": colour, "Transparency": transparency},
    )
    run("style.assign_representation_styles", f, shape_representation=rep, styles=[style])
    f.write(path)


def test_ifc_import_transparency_is_a_percentage():  # PIT-P0325
    from importers import importIFC
    from importers import importIFCHelper

    path = os.path.join(tempfile.mkdtemp(), "glassy.ifc")
    _write_styled_ifc(path, 0.4)
    doc = App.newDocument("IfcGlassy")
    prefs = importIFCHelper.getPreferences()
    prefs["MULTICORE"] = 0  # the single-core importer is the one that applies transparency
    importIFC.insert(path, doc.Name, preferences=prefs)
    doc.recompute()
    found = [
        (o.Label, o.ViewObject.Transparency)
        for o in doc.Objects
        if o.Label == "Glassy" and hasattr(o.ViewObject, "Transparency")
    ]
    check(found and found[0][1] == 40, "an imported 0.4 surface transparency gives 40 (%r)" % found)
    App.closeDocument(doc.Name)


def test_cut_view_hides_the_draft_grid_while_active():  # GH-23828
    import Arch

    doc = App.newDocument("CutGrid")
    Gui.activateWorkbench("DraftWorkbench")  # sets up the working plane and the snapper
    Gui.Snapper.setTrackers()
    grid = Gui.Snapper.grid
    grid.on()
    level = Arch.makeFloor()
    doc.recompute()
    level.ViewObject.CutView = True
    hidden = grid.Visible
    level.ViewObject.CutView = False
    check(
        hidden is False and grid.Visible is True,
        "the grid is hidden during CutView and shown after (%r, %r)" % (hidden, grid.Visible),
    )
    App.closeDocument(doc.Name)


def test_site_wind_rose_follows_the_solar_diagram_scale():  # GH-21979
    import sys
    import types
    import Arch
    import ArchSite
    from pivy import coin

    scales = []

    def wind_rose(epwfile, scale=1, sectors=24):
        scales.append(scale)
        return coin.SoSeparator()

    # ladybug (which reads the EPW file) is not installed here: the wind rose itself is stubbed
    had = "ladybug" in sys.modules
    sys.modules.setdefault("ladybug", types.ModuleType("ladybug"))
    real = ArchSite.makeWindRose
    ArchSite.makeWindRose = wind_rose
    doc = App.newDocument("WindRose")
    try:
        site = Arch.makeSite()
        epw = os.path.join(tempfile.mkdtemp(), "station.epw")
        with open(epw, "w") as f:
            f.write("LOCATION,Nowhere\n")
        site.EPWFile = epw
        doc.recompute()
        vobj = site.ViewObject
        vobj.WindRose = True
        vobj.SolarDiagramScale = 2500
        redrawn = list(scales)
        vobj.WindRose = False
        vobj.WindRose = True
        children = vobj.Proxy.windrosesep.getNumChildren()
        check(
            redrawn[1:] == [2500.0] and children == 1,
            "the wind rose is redrawn at the new scale and replaced (%r, %d nodes)"
            % (redrawn, children),
        )
    finally:
        ArchSite.makeWindRose = real
        if not had:
            del sys.modules["ladybug"]
        App.closeDocument(doc.Name)


def test_ifc_quantities_dialog_typed_lengths_and_undo():  # PIT-P0340
    import Arch
    from bimcommands import BimIfcQuantities

    doc = App.newDocument("IfcQto")
    doc.UndoMode = 1
    wall = Arch.makeWall(length=1000, width=200, height=3000)
    doc.recompute()
    doc.commitTransaction()
    dlg = BimIfcQuantities.BIM_IfcQuantities.__new__(BimIfcQuantities.BIM_IfcQuantities)
    dlg.form = QtGui.QWidget()
    dlg.ifcqtolist = {}
    dlg.qmodel = QtGui.QStandardItemModel(1, len(BimIfcQuantities.QPROPS) + 1)
    first = QtGui.QStandardItem(wall.Label)
    first.setToolTip(wall.Name)
    dlg.qmodel.setItem(0, 0, first)
    texts = ["2.5 m", "not a length", "3000 mm"]  # Length, Width, Height as typed
    for i in range(len(BimIfcQuantities.QPROPS)):
        dlg.qmodel.setItem(0, i + 1, QtGui.QStandardItem(texts[i] if i < 3 else ""))
    try:
        dlg.accept()
        ok = abs(wall.Length.Value - 2500) < 1e-6 and abs(wall.Width.Value - 200) < 1e-6
        doc.undo()
        check(
            ok and abs(wall.Length.Value - 1000) < 1e-6,
            "a typed length is applied, a bad one skipped, and Undo restores (%s)" % wall.Length,
        )
    except Exception as e:
        check(False, "accept with a bad quantity raised %r" % (e,))
    App.closeDocument(doc.Name)


def test_project_manager_reports_an_invalid_quantity():  # PIT-P0340
    from bimcommands import BimProjectManager

    doc = App.newDocument("ProjMgr")
    pm = BimProjectManager.BIM_ProjectManager()
    pm.Activated()
    pm.form.buildingWidth.setText("not a length")
    names = [o.Name for o in doc.Objects]
    docs = len(App.listDocuments())
    try:
        result = pm.accept()
        check(
            result is False
            and [o.Name for o in doc.Objects] == names
            and len(App.listDocuments()) == docs,
            "an invalid building width is reported and nothing is created (%r)" % (result,),
        )
    except Exception as e:
        check(False, "accept with an invalid width raised %r" % (e,))
    pm.form.hide()
    App.closeDocument(doc.Name)


def test_project_setup_finds_the_ifc_project_of_the_document():  # GH-20290
    from bimcommands import BimProjectManager
    from nativeifc import ifc_tools

    doc = App.newDocument("ProjSetup")
    project = ifc_tools.create_document_object(doc, silent=True)
    doc.recompute()
    Gui.Selection.clearSelection()
    pm = BimProjectManager.BIM_ProjectManager()
    pm.Activated()
    check(
        pm.project == project and not pm.form.groupNewProject.isEnabled(),
        "Project Setup reuses the document's IFC project (%r, new project enabled %r)"
        % (getattr(pm.project, "Name", pm.project), pm.form.groupNewProject.isEnabled()),
    )
    pm.form.hide()
    App.closeDocument(doc.Name)


def test_ifc_switch_coin_reveals_hidden_children():  # PIT-P0120
    from types import SimpleNamespace
    from nativeifc import ifc_viewproviders

    child = SimpleNamespace(ShapeMode="None", ViewObject=SimpleNamespace(DiffuseColor=[]))
    vp = ifc_viewproviders.ifc_vp_object.__new__(ifc_viewproviders.ifc_vp_object)
    vp.Object = SimpleNamespace(
        ShapeMode="Coin",
        OutListRecursive=[child],
        Document=SimpleNamespace(recompute=lambda: None),
        ViewObject=SimpleNamespace(DiffuseColor=[]),
    )
    vp.switchCoin()
    check(
        child.ShapeMode == "Coin",
        "a child without representation is revealed (%r)" % child.ShapeMode,
    )


def test_ifc_expand_with_a_selection_leaves_the_document_alone():  # PIT-P0120
    from nativeifc import ifc_commands, ifc_tools

    path = os.path.join(tempfile.mkdtemp(), "expand.ifc")
    _write_styled_ifc(path, 0.0)
    doc = App.newDocument("IfcExpand")
    ifc_tools.convert_document(doc, path, 1, 0, silent=True)  # only the project object
    box = doc.addObject("Part::Box", "Box")
    doc.recompute()
    names = sorted(o.Name for o in doc.Objects)
    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(box)
    ifc_commands.IFC_Expand().Activated()
    after = sorted(o.Name for o in doc.Objects)
    check(after == names, "expanding a selection without children adds nothing (%r)" % after)
    Gui.Selection.clearSelection()
    App.closeDocument(doc.Name)


def test_bim_command_accelerators_and_empty_trash_guard():  # PIT-P0341 PIT-P0337
    import sys
    import bimcommands  # imports every command module
    from bimcommands import BimEmptyTrash

    accels = {}
    for modname, mod in list(sys.modules.items()):
        if not modname.startswith("bimcommands.") or mod is None:
            continue
        for cls in vars(mod).values():
            if isinstance(cls, type) and cls.__module__ == modname and hasattr(cls, "GetResources"):
                try:
                    key = cls().GetResources().get("Accel")
                except Exception:
                    continue
                if key:
                    accels.setdefault(key, []).append(cls.__name__)
    clashes = {k: v for k, v in accels.items() if len(v) > 1}
    check(not clashes, "no two BIM commands share an accelerator (%r)" % clashes)
    for name in list(App.listDocuments()):
        App.closeDocument(name)
    active = BimEmptyTrash.BIM_EmptyTrash().IsActive()
    check(active is False, "Empty Trash is inactive without a document (%r)" % active)


def test_classification_model_structure_tooltips_name_each_object():  # PIT-P0335
    import Arch
    from bimcommands import BimClassification

    doc = App.newDocument("ClassTree")
    mat = Arch.makeMaterial("Brick")
    walls = [Arch.makeWall(length=1000, width=200, height=3000) for _ in range(2)]
    for w in walls:
        w.Material = mat
    doc.recompute()
    Gui.Selection.clearSelection()
    dlg = BimClassification.BIM_Classification()
    dlg.Activated()
    dlg.form.groupMode.setCurrentIndex(3)  # model structure
    dlg.updateObjects()
    tips = {}
    tree = dlg.form.treeObjects
    stack = [tree.topLevelItem(i) for i in range(tree.topLevelItemCount())]
    while stack:
        it = stack.pop()
        tips[it.text(0)] = it.toolTip(0)
        stack.extend(it.child(i) for i in range(it.childCount()))
    wanted = {w.Label: w.Name for w in walls}
    got = {k: tips.get(k) for k in wanted}
    check(got == wanted, "each object row's tooltip is its own name (%r)" % got)
    dlg.form.hide()
    App.closeDocument(doc.Name)


def test_views_manager_dock_uses_the_stored_size():  # PIT-P0342
    from bimcommands import BimViews

    params = BimViews.PARAMS
    saved = {k: params.GetInt(k, -1) for k in ("BimViewWidth", "BimViewHeight")}
    params.SetInt("BimViewWidth", 420)
    params.SetInt("BimViewHeight", 260)
    params.SetBool("BimViewFloat", True)
    params.SetBool("ViewManagerFloating", True)
    doc = App.newDocument("ViewsDock")
    # a dock restored by an earlier BIM workbench activation would only be toggled off
    old = BimViews.findWidget()
    if old:
        old.setObjectName("")
        old.close()
        old.deleteLater()
    BimViews.BIM_Views().Activated()
    dock = Gui.getMainWindow().findChild(QtGui.QDockWidget, "BIM Views Manager")
    size = (dock.width(), dock.height()) if dock else None
    check(size == (420, 260), "the floating Views manager opens at 420 x 260 (%r)" % (size,))
    if dock:
        dock.close()
        dock.deleteLater()
    for k, v in saved.items():
        if v < 0:
            params.RemInt(k)
        else:
            params.SetInt(k, v)
    App.closeDocument(doc.Name)


Gui.getMainWindow().showMinimized()
# activating the BIM workbench must come last: a later IFC import stalls the event loop
_BIM_LAST = ("test_floor_context_menu", "test_wall_context_menu")
for t in sorted(
    [v for k, v in globals().items() if k.startswith("test_")],
    key=lambda t: (t.__name__.startswith(_BIM_LAST), t.__name__),
):
    try:
        t()
    except Exception:
        check(False, t.__name__ + " raised " + traceback.format_exc())
out.write("FAILED %d\n" % len(bad) if bad else "ALL OK\n")
out.close()
os._exit(1 if bad else 0)
