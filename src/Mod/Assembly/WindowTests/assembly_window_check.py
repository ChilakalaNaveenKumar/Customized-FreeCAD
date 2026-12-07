# SPDX-License-Identifier: LGPL-2.1-or-later
"""Window checks for Assembly task panels and the assembly view provider. Run: FCGUI_PLATFORM=offscreen fcgui.sh assembly_window_check.py"""

import os
import tempfile
import traceback

import FreeCAD as App
import FreeCADGui as Gui
from PySide import QtGui

LOG = os.environ.get(
    "ASSEMBLY_WINDOW_LOG", os.path.join(tempfile.gettempdir(), "assembly_window_check.log")
)
out = open(LOG, "w", buffering=1)
bad = []


def check(cond, msg):
    out.write(("ok   " if cond else "FAIL ") + msg + "\n")
    if not cond:
        bad.append(msg)


def pump(n=3):
    for _ in range(n):
        QtGui.QApplication.processEvents()


def tree_texts(widget):
    texts = []

    def walk(item):
        texts.append(item.text(0))
        for i in range(item.childCount()):
            walk(item.child(i))

    for i in range(widget.topLevelItemCount()):
        walk(widget.topLevelItem(i))
    return texts


def test_insert_component_lists_group_holding_the_assembly():  # GH-26537, GH-20042
    import CommandInsertLink

    doc = App.newDocument("AInsert")
    group = doc.addObject("App::DocumentObjectGroup", "Plates")
    asm = doc.addObject("Assembly::AssemblyObject", "Assembly")
    plate = doc.addObject("Part::Box", "PlateBox")
    plate.Label = "PlateOne"
    group.addObject(asm)
    group.addObject(plate)
    doc.recompute()
    task = CommandInsertLink.TaskAssemblyInsertLink(asm, Gui.ActiveDocument.ActiveView)
    Gui.Control.showDialog(task)
    pump()
    texts = tree_texts(task.form.partList)
    check(
        "PlateOne" in texts,
        "the part list shows a part that sits in a group holding the assembly (got %r)" % texts,
    )
    Gui.Control.closeDialog()
    App.closeDocument(doc.Name)


def test_explode_temporarily_skipped_while_dialog_open():  # GH-34120
    import CommandCreateView

    doc = App.newDocument("AExplode")
    asm = doc.addObject("Assembly::AssemblyObject", "Assembly")
    doc.recompute()
    group = doc.addObject("App::DocumentObjectGroup", "Views")
    ev = group.newObject("App::FeaturePython", "Exploded View")
    CommandCreateView.ExplodedView(ev)
    ev.Label = "EV"
    ev.Proxy.initialPlcs = None
    calls = []
    orig = CommandCreateView.ExplodedView.explodeTemporarily
    CommandCreateView.ExplodedView.explodeTemporarily = lambda self, o: calls.append(o.Name)
    try:
        Gui.getDocument(doc.Name).setEdit(asm)
        pump()

        class Dlg:
            def getStandardButtons(self):
                return 0

        Gui.Selection.clearSelection()
        Gui.Control.showDialog(Dlg())
        Gui.Selection.addSelection(doc.Name, ev.Name)
        pump()
        check(
            not calls, "selecting an exploded view while a task dialog is open does not explode it"
        )
        Gui.Control.closeDialog()
        Gui.Selection.clearSelection()
        Gui.Selection.addSelection(doc.Name, ev.Name)
        pump()
        check(bool(calls), "selecting an exploded view without a dialog explodes it temporarily")
    finally:
        CommandCreateView.ExplodedView.explodeTemporarily = orig
        Gui.Selection.clearSelection()
        Gui.Control.closeDialog()
        Gui.getDocument(doc.Name).resetEdit()
        App.closeDocument(doc.Name)


def test_simulation_panel_without_assembly():  # PIT-P0863
    import CommandCreateSimulation

    doc = App.newDocument("ASim")
    Gui.Selection.clearSelection()
    try:
        CommandCreateSimulation.TaskAssemblyCreateSimulation()
        check(True, "the simulation panel can be created without an active assembly")
    except Exception as e:
        check(False, "simulation panel without an assembly raised %r" % (e,))
    App.closeDocument(doc.Name)


def test_assembly_import_has_freecad_name():  # PIT-P0862
    import AssemblyImport

    check(hasattr(AssemblyImport, "App"), "AssemblyImport imports FreeCAD as App")


Gui.getMainWindow().showMinimized()
for t in [v for k, v in sorted(globals().items()) if k.startswith("test_")]:
    try:
        t()
    except Exception:
        check(False, t.__name__ + " raised " + traceback.format_exc())
out.write("FAILED %d\n" % len(bad) if bad else "ALL OK\n")
out.close()
os._exit(1 if bad else 0)
