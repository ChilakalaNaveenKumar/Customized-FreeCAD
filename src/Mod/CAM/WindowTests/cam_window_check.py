# SPDX-License-Identifier: LGPL-2.1-or-later
"""Window checks for CAM job panels and small CAM fixes. Run: FCGUI_PLATFORM=offscreen fcgui.sh cam_window_check.py"""

import os
import tempfile
import traceback

import FreeCAD as App
import FreeCADGui as Gui
from PySide import QtGui

LOG = os.environ.get("CAM_WINDOW_LOG", os.path.join(tempfile.gettempdir(), "cam_window_check.log"))
out = open(LOG, "w", buffering=1)
bad = []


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


Gui.getMainWindow().showMinimized()
for t in [v for k, v in sorted(globals().items()) if k.startswith("test_")]:
    try:
        t()
    except Exception:
        check(False, t.__name__ + " raised " + traceback.format_exc())
out.write("FAILED %d\n" % len(bad) if bad else "ALL OK\n")
out.close()
os._exit(1 if bad else 0)
