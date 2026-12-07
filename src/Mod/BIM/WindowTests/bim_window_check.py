# SPDX-License-Identifier: LGPL-2.1-or-later
"""Window checks for BIM view-provider fixes. Run: FCGUI_PLATFORM=offscreen fcgui.sh bim_window_check.py"""

import os
import tempfile
import traceback

import FreeCAD as App
import FreeCADGui as Gui
from PySide import QtGui

LOG = os.environ.get("BIM_WINDOW_LOG", os.path.join(tempfile.gettempdir(), "bim_window_check.log"))
out = open(LOG, "w", buffering=1)
bad = []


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


Gui.getMainWindow().showMinimized()
for t in [v for k, v in sorted(globals().items()) if k.startswith("test_")]:
    try:
        t()
    except Exception:
        check(False, t.__name__ + " raised " + traceback.format_exc())
out.write("FAILED %d\n" % len(bad) if bad else "ALL OK\n")
out.close()
os._exit(1 if bad else 0)
