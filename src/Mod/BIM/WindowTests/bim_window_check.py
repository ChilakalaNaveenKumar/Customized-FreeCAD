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


Gui.getMainWindow().showMinimized()
for t in [v for k, v in sorted(globals().items()) if k.startswith("test_")]:
    try:
        t()
    except Exception:
        check(False, t.__name__ + " raised " + traceback.format_exc())
out.write("FAILED %d\n" % len(bad) if bad else "ALL OK\n")
out.close()
os._exit(1 if bad else 0)
