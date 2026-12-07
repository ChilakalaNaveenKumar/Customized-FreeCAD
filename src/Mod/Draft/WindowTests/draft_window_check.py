# SPDX-License-Identifier: LGPL-2.1-or-later
"""Window checks for Draft GUI fixes. Run: FCGUI_PLATFORM=offscreen fcgui.sh draft_window_check.py"""

import os
import tempfile
import traceback

import FreeCAD as App
import FreeCADGui as Gui
from PySide import QtCore, QtGui

LOG = os.environ.get(
    "DRAFT_WINDOW_LOG", os.path.join(tempfile.gettempdir(), "draft_window_check.log")
)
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


def test_arc_and_polygon_tools_import_the_incomplete_circle_helpers():  # PIT-P0377
    from draftgeoutils import circles_incomplete
    from draftguitools import gui_arcs, gui_polygons

    check(
        gui_arcs.geo_circles_incomplete is circles_incomplete,
        "gui_arcs binds circles_incomplete, not circles",
    )
    check(
        gui_polygons.geo_circles_incomplete is circles_incomplete,
        "gui_polygons binds circles_incomplete, not circles",
    )


def test_svg_preferences_page_has_no_arc_segment_length():  # GH-12735
    here = os.path.dirname(os.path.abspath(__file__))
    path = os.path.join(here, os.pardir, "Resources", "ui", "preferences-svg.ui")
    text = open(path, encoding="utf-8").read()
    check(
        "Maximum segment length for discretized arcs" not in text,
        "the SVG preferences page no longer offers the arc segment length",
    )


def test_text_command_quotes_every_line():  # PIT-P0384
    from draftguitools import gui_texts

    doc = App.newDocument("DText")
    cmd = gui_texts.Text()
    cmd.text = ['say "hi"', "it's", ""]
    cmd.getStrings = lambda: ("(0, 0, 0, 1)", "", "(1, 2, 3)", "")
    cmd.finish = lambda *a, **k: None
    cmd.createObject()
    for (
        _name,
        lines,
    ) in cmd.commitList:  # the command queues its code; run it as the task queue would
        for line in lines:
            Gui.doCommand(line)
    texts = [o for o in doc.Objects if o.TypeId == "App::FeaturePython" and hasattr(o, "Text")]
    check(
        bool(texts) and list(texts[0].Text) == ['say "hi"', "it's"],
        "a text with quotes is created intact (got %r)" % ([list(t.Text) for t in texts],),
    )
    App.closeDocument(doc.Name)


def test_curve_trackers_fall_back_to_parsing_the_points():  # PIT-P0394
    from pivy import coin
    from draftguitools import gui_trackers

    Gui.activateWorkbench("DraftWorkbench")
    App.newDocument("DTrk")

    class NoBuffer:
        def setBuffer(self, buf):
            raise RuntimeError("pivy SoInput.setBuffer() bug")

    real = coin.SoInput
    coin.SoInput = NoBuffer
    try:
        arc = gui_trackers.arcTracker()
        check(arc.circle is not None, "arcTracker builds its circle from the parsed points")
        pts = [App.Vector(0, 0, 0), App.Vector(10, 5, 0), App.Vector(20, 0, 0)]
        spline = gui_trackers.bsplineTracker(points=pts)
        check(spline.bspline is not None, "bsplineTracker builds its curve from the parsed points")
    except IndexError as e:
        check(False, "a curve tracker raised %r when parsing the Inventor text" % (e,))
    finally:
        coin.SoInput = real


def test_snapper_running_flag_is_reset_after_an_error():  # PIT-P0383
    from draftguitools import gui_snapper

    snapper = gui_snapper.Snapper()
    real = gui_snapper.params.get_param

    def boom(*args, **kwargs):
        raise RuntimeError("boom")

    gui_snapper.params.get_param = boom
    try:
        snapper.snap((0, 0))
    except RuntimeError:
        pass
    finally:
        gui_snapper.params.get_param = real
    check(not snapper.running, "Snapper.snap lets later calls run after an error inside it")


def test_hyperlink_command_without_links_does_nothing():  # PIT-P0382
    from types import SimpleNamespace
    from draftguitools import gui_hyperlink

    opened = []
    fake = SimpleNamespace(hyperlinks_list=[], open_hyperlink=opened.append)
    fake.find_hyperlinks = lambda: None
    try:
        gui_hyperlink.Draft_Hyperlink.Activated(fake)
        check(opened == [], "the Open Links command with no links in the selection opens nothing")
    except NameError as e:
        check(False, "the Open Links command raised %r" % (e,))


def test_linear_dimension_marks_live_in_the_line_switch():  # PIT-P0387
    import Draft

    Gui.activateWorkbench("DraftWorkbench")
    doc = App.newDocument("DDim")
    dim = Draft.make_linear_dimension(
        App.Vector(0, 0, 0), App.Vector(1000, 0, 0), App.Vector(500, 300, 0)
    )
    doc.recompute()
    vp = dim.ViewObject.Proxy
    switches = (vp.lineswitch_wld, vp.lineswitch_scr)
    try:
        vp.remove_dim_arrows()
        gone = all(s.findChild(vp.marks) < 0 for s in switches)
        vp.draw_dim_arrows(dim.ViewObject)
        back = all(s.findChild(vp.marks) >= 0 for s in switches)
        vp.remove_dim_overshoot()
        vp.remove_ext_overshoot()
        check(gone and back, "the arrow marks are removed from and put back into the line switches")
    except Exception as e:
        check(False, "removing and drawing the dimension marks raised %r" % (e,))
    App.closeDocument(doc.Name)


def test_dimension_coin_fields_shrink_when_the_mode_changes():  # PIT-P0389
    import Draft

    Gui.activateWorkbench("DraftWorkbench")
    doc = App.newDocument("DDimMode")
    dim = Draft.make_linear_dimension(
        App.Vector(0, 0, 0), App.Vector(1000, 0, 0), App.Vector(500, 300, 0)
    )
    doc.recompute()
    vp = dim.ViewObject.Proxy
    dim.ViewObject.DisplayMode = "Screen"
    doc.recompute()
    dim.ViewObject.DisplayMode = "World"
    doc.recompute()
    got = (vp.coords.point.getNum(), vp.line.coordIndex.getNum())
    check(
        got == (4, 4), "going from Screen to World leaves 4 points and 4 indices (got %r)" % (got,)
    )
    App.closeDocument(doc.Name)


def test_dimension_uses_feet_and_inches_in_a_building_us_document():  # PIT-P0390
    import Draft

    doc = App.newDocument("DimUS")
    doc.UnitSystem = [u for u in doc.getEnumerationsOfProperty("UnitSystem") if "Building US" in u][
        0
    ]
    dim = Draft.make_linear_dimension(
        App.Vector(0, 0, 0), App.Vector(3048, 0, 0), App.Vector(1500, 500, 0)
    )
    doc.recompute()
    text = dim.ViewObject.Proxy.string
    check("'" in text and "mm" not in text, "a 3048 mm dimension in Building US reads %r" % text)
    App.closeDocument(doc.Name)


def test_facebinder_panel_does_not_add_a_face_twice():  # PIT-P0351
    import Draft
    import DraftGui

    doc = App.newDocument("FbTwice")
    box = doc.addObject("Part::Box", "Box")
    doc.recompute()
    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(doc.Name, box.Name, "Face1")
    binder = Draft.make_facebinder(Gui.Selection.getSelectionEx("", 0))
    doc.recompute()
    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(doc.Name, box.Name, "Face1")
    panel = DraftGui.FacebinderTaskPanel()
    panel.obj = binder
    panel.addElement()
    subs = [
        s for _, names in binder.Faces for s in (names if isinstance(names, tuple) else [names])
    ]
    check(subs == ["Face1"], "adding an already bound face keeps one entry (%r)" % subs)
    Gui.Selection.clearSelection()
    App.closeDocument(doc.Name)


def test_ortho_array_in_ortho_mode_keeps_the_linear_params():  # PIT-P0409
    from draftutils import params
    from drafttaskpanels import task_orthoarray

    path = "Mod/Draft/OrthoArrayLinearMode"
    doc = App.newDocument("OrthoPanel")
    box = doc.addObject("Part::Box", "Box")
    doc.recompute()
    panel = task_orthoarray.TaskPanelOrthoArray()
    panel.form.button_linear_mode.setChecked(False)
    panel.toggle_linear_mode()
    panel.active_axis = "X"
    panel.source_command = type(
        "Cmd", (), {"commit": lambda self, *a: None, "completed": lambda self: None}
    )()
    saved = params.get_param("XInterval", path)
    params.set_param("XInterval", 777.0, path)
    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(box)
    panel.accept()
    kept = params.get_param("XInterval", path)
    params.set_param("XInterval", saved, path)
    check(kept == 777.0, "an ortho-mode array leaves the linear-mode X interval alone (%r)" % kept)
    Gui.Control.closeDialog()
    Gui.Selection.clearSelection()
    App.closeDocument(doc.Name)


def test_layer_manager_cancelled_colour_dialog_keeps_the_colour():  # PIT-P0386
    from draftguitools import gui_layers
    from PySide import QtWidgets

    model = QtGui.QStandardItemModel(1, 8)
    delegate = gui_layers.Layers_Delegate()
    real = QtWidgets.QColorDialog.getColor
    QtWidgets.QColorDialog.getColor = staticmethod(lambda *a, **k: QtGui.QColor())  # Cancel
    try:
        for col in (4, 5, 7):
            item = QtGui.QStandardItem()
            item.setData((0.1, 0.2, 0.3), QtCore.Qt.UserRole)
            model.setItem(0, col, item)
            editor = QtWidgets.QLineEdit()
            delegate.first = True
            delegate.setEditorData(editor, model.index(0, col))
            check(
                editor.text() == str((0.1, 0.2, 0.3)),
                "column %d keeps its colour after Cancel (%r)" % (col, editor.text()),
            )
    finally:
        QtWidgets.QColorDialog.getColor = real


class _ShapeTypedProxy:
    Type = "Shape"


def test_draft_view_provider_icon_and_children_quirks():  # PIT-P0393
    from draftviewproviders import view_base

    doc = App.newDocument("VpQuirks")
    obj = doc.addObject("Part::FeaturePython", "Shapey")
    obj.Proxy = _ShapeTypedProxy()
    obj.addProperty("App::PropertyLink", "Base")
    vp = view_base.ViewProviderDraft.__new__(view_base.ViewProviderDraft)
    vp.Object = obj
    icon = vp.getIcon()
    check(
        icon == ":/icons/Draft_Draft.svg",
        "a 'Shape' type is not given the ShapeString icon (%r)" % icon,
    )
    kids = vp.claimChildren()
    check(None not in kids, "an empty Base is not claimed as a child (%r)" % kids)
    App.closeDocument(doc.Name)


def test_subelement_highlight_restores_every_setting():  # PIT-P0385
    from pivy import coin
    from draftguitools import gui_subelements

    doc = App.newDocument("SubHl")
    box = doc.addObject("Part::Box", "Box")
    doc.recompute()
    vobj = box.ViewObject
    hl = gui_subelements.SubelementHighlight.__new__(gui_subelements.SubelementHighlight)
    hl.editable_objects = [box]
    hl.original_view_settings = {
        box.Name: {"LineWidth": 2.0, "PointSize": 2.0, "LineColor": (0.0, 0.0, 1.0)}
    }
    vobj.LineWidth, vobj.PointSize, vobj.LineColor = 5.0, 10.0, (1.0, 0.0, 0.0)
    xray = coin.SoAnnotation()
    xray.setName("xray")
    vobj.RootNode.addChild(xray)
    hl.restore_editable_objects_graphics()
    restored = (vobj.LineWidth, vobj.PointSize, tuple(vobj.LineColor)[:3])
    check(
        restored == (2.0, 2.0, (0.0, 0.0, 1.0)) and vobj.RootNode.getByName("xray") is None,
        "every saved setting is restored and the xray node removed (%r)" % (restored,),
    )
    App.closeDocument(doc.Name)


class _Ghost:
    def __init__(self):
        self.center = None

    def __getattr__(self, name):
        return lambda *args: None

    def setCenter(self, center):
        self.center = center


def test_trimex_redraw_resets_an_arc_after_a_line():  # PIT-P0396
    import Part
    from draftguitools import gui_trimex

    V = App.Vector
    line = Part.LineSegment(V(0, 0, 0), V(10, 0, 0)).toShape()
    arc = Part.Arc(V(10, 0, 0), V(15, 5, 0), V(20, 0, 0)).toShape()
    trim = gui_trimex.Trimex.__new__(gui_trimex.Trimex)
    trim.edges = [line, arc]
    trim.ghost = [_Ghost(), _Ghost()]
    trim.lockedActivePoint = None
    trim.activePoint = 0
    trim.force = None
    try:
        trim.redraw(V(1, 1, 0))  # the line is the active edge, the arc is reset
        center = trim.ghost[1].center
        check(
            center is not None and (center - V(15, 0, 0)).Length < 1e-6,
            "the reset arc ghost is centred on its own centre (%r)" % (center,),
        )
    except NameError as e:
        check(False, "redraw raised %r" % (e,))


def test_trim_two_wires_and_wire_to_bspline_are_undoable():  # PIT-P0397
    import Draft
    from draftguitools import gui_trimex
    from draftguitools import gui_wire2spline

    Gui.activateWorkbench("DraftWorkbench")
    doc = App.newDocument("TrimUndo")
    doc.UndoMode = 1
    V = App.Vector
    w1 = Draft.make_wire([V(0, 0, 0), V(10, 0, 0)])
    w2 = Draft.make_wire([V(8, -5, 0), V(8, 5, 0)])
    doc.recompute()
    doc.commitTransaction()
    before = doc.UndoCount
    trim = gui_trimex.Trimex.__new__(gui_trimex.Trimex)
    trim.doc = doc
    trim.trimObjects([w1, w2])
    check(
        doc.UndoCount == before + 1 and doc.UndoNames[0] == "Trim",
        "trimming two wires is one undo step (%r)" % (doc.UndoNames[:2],),
    )
    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(w1)
    before = doc.UndoCount
    gui_wire2spline.WireToBSpline().Activated()
    check(
        doc.UndoCount == before + 1 and getattr(App, "activeDraftCommand", None) is None,
        "wire to B-spline is one undo step and finishes (%r, %r)"
        % (doc.UndoNames[:2], getattr(App, "activeDraftCommand", None)),
    )
    Gui.Selection.clearSelection()
    App.closeDocument(doc.Name)


def test_edit_adds_a_point_on_the_fillet_edge_of_a_wire():  # PIT-P0381
    import Draft
    from draftguitools import gui_edit_draft_objects

    V = App.Vector
    doc = App.newDocument("EditFillet")
    wire = Draft.make_wire([V(0, 0, 0), V(100, 0, 0), V(100, 100, 0)])
    wire.FilletRadius = 10
    doc.recompute()

    class Edit:
        def get_specific_object_info(self, obj, pos):
            return {"Component": "Edge2"}, V(98, 2, 0)  # Edge2 is the fillet arc

        def localize_vector(self, obj, v):
            return v

    gui_edit_draft_objects.DraftWireGuiTools().add_point(Edit(), wire, V(98, 2, 0))
    check(
        len(wire.Points) == 4,
        "a point added on the fillet is inserted (%d points)" % len(wire.Points),
    )
    App.closeDocument(doc.Name)


def test_edit_scale_panel_without_a_selection():  # PIT-P0410
    import Draft
    from drafttaskpanels import task_scale

    doc = App.newDocument("ScaleEdit")
    box = doc.addObject("Part::Box", "Box")
    clone = Draft.make_clone(box)
    doc.recompute()
    Gui.Selection.clearSelection()
    panel = task_scale.ScaleTaskPanelEdit(clone)
    try:
        panel.scale_ghost(2, 2, 2)
        check(panel.ghost is None, "with nothing selected the panel shows no preview")
    except IndexError as e:
        check(False, "scale_ghost without a selection raised %r" % (e,))
    App.closeDocument(doc.Name)


def test_label_points_update_before_its_view_properties_exist():  # PIT-P0392
    from types import SimpleNamespace
    from draftviewproviders import view_label

    vp = view_label.ViewProviderLabel.__new__(view_label.ViewProviderLabel)
    vp.onChanged = lambda vobj, prop: None
    for distance in (5.0, -5.0):
        # as on file open: the label's data is restored before its view properties
        obj = SimpleNamespace(
            ViewObject=SimpleNamespace(),
            Points=[],
            StraightDistance=distance,
            StraightDirection="Horizontal",
        )
        try:
            vp.updateData(obj, "Points")
            check(True, "updateData(Points) without Justification (distance %s)" % distance)
        except AttributeError as e:
            check(False, "updateData(Points) raised %r" % (e,))


def test_extrude_face_sets_direction_and_distance():  # GH-33414
    import Part
    from draftguitools import gui_trimex

    doc = App.newDocument("ExtrudeFace")
    face = doc.addObject("Part::Feature", "Face")
    face.Shape = Part.makePlane(10, 20)
    doc.recompute()
    trim = gui_trimex.Trimex.__new__(gui_trimex.Trimex)
    trim.doc = doc
    trim.extrudeMode = True
    trim.extrudeBase = face
    trim.shift = False
    trim.ghost = []
    trim.extrude = lambda shift=False, real=False: App.Vector(0, 0, 30)
    trim.trimObject()
    ext = trim.obj
    stored = (ext.DirMode, tuple(ext.Dir), ext.LengthFwd.Value)
    check(
        stored == ("Custom", (0.0, 0.0, 1.0), 30.0),
        "the distance is stored in LengthFwd with a unit direction, as BIM_Extrude does (%r)"
        % (stored,),
    )
    App.closeDocument(doc.Name)


def _snap_at(view, x, y, **kwargs):
    pixel = view.getPointOnScreen(App.Vector(x, y, 0))
    point = Gui.Snapper.snap(pixel, active=True, **kwargs)
    return (round(point.x, 3), round(point.y, 3)), bool(view.getObjectsInfo(pixel))


def test_hold_point_snaps_win_over_the_edge_under_the_cursor():  # GH-18227, GH-18228
    import Draft
    import DraftTools  # creates Gui.Snapper

    doc = App.newDocument("HoldSnap")
    Draft.make_line(App.Vector(30, 50, 0), App.Vector(150, 50, 0))
    Draft.make_line(App.Vector(50, -30, 0), App.Vector(50, 100, 0))
    doc.recompute()
    view = Gui.ActiveDocument.ActiveView
    view.viewTop()
    view.fitAll()
    QtGui.QApplication.processEvents()
    snapper = Gui.Snapper
    snapper.setTrackers()
    saved = list(snapper.active_snaps)
    snapper.active_snaps = ["Lock", "Endpoint", "Midpoint", "Intersection", "Extension"]
    try:
        snapper.holdPoints = [App.Vector(0, 50, 0), App.Vector(70, 0, 0)]
        point, hovering = _snap_at(view, 70.3, 50.2)
        check(hovering, "the cursor is over the first line")
        check(
            point == (70.0, 50.0),
            "crossing of two hold points on an edge wins over the edge midpoint (%r)" % (point,),
        )
        snapper.holdPoints = [App.Vector(0, 0, 0), App.Vector(100, 40, 0)]
        point, hovering = _snap_at(view, 50.2, 20.3)
        check(hovering, "the cursor is over the second line")
        check(
            point == (50.0, 20.0),
            "middle of two hold points on an edge wins over the edge midpoint (%r)" % (point,),
        )
        snapper.holdPoints = []
        point, hovering = _snap_at(view, 50.2, 20.3)
        check(
            point == (50.0, 35.0), "without hold points the edge midpoint is used (%r)" % (point,)
        )
    finally:
        snapper.holdPoints = []
        snapper.active_snaps = saved
        App.closeDocument(doc.Name)


def test_axis_lock_from_a_hold_point_follows_the_cursor_direction():  # GH-25958
    import DraftTools  # creates Gui.Snapper

    doc = App.newDocument("HoldLock")
    view = Gui.ActiveDocument.ActiveView
    view.viewTop()
    view.setCameraType("Orthographic")
    view.fitAll()
    QtGui.QApplication.processEvents()
    snapper = Gui.Snapper
    snapper.setTrackers()
    try:
        _snap_at(view, 0, 0)
        hold = App.Vector(snapper.radius * 10, snapper.radius * 10, 0)
        step = snapper.radius * 30
        near = snapper.radius * 0.2
        snapper.holdPoints = [hold]
        snapper.unconstrain()
        _snap_at(view, hold.x - step, hold.y + near, constrain=True)
        check(
            snapper.affinity == "x", "left of the hold point Shift locks X (%r)" % snapper.affinity
        )
        _snap_at(view, hold.x - step, hold.y + step)  # Shift released
        _snap_at(view, hold.x + near, hold.y + step, constrain=True)
        check(snapper.affinity == "y", "above the hold point Shift locks Y (%r)" % snapper.affinity)
        point, _hovering = _snap_at(view, hold.x + near, hold.y + 2 * step, constrain=True)
        check(
            abs(point[0] - hold.x) < 1e-3 and abs(point[1] - hold.y - 2 * step) < step / 10,
            "the locked point moves along Y from the hold point (%r)" % (point,),
        )
    finally:
        snapper.holdPoints = []
        snapper.unconstrain()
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
