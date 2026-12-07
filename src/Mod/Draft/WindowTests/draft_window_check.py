# SPDX-License-Identifier: LGPL-2.1-or-later
"""Window checks for Draft GUI fixes. Run: FCGUI_PLATFORM=offscreen fcgui.sh draft_window_check.py"""

import os
import tempfile
import traceback

import FreeCAD as App
import FreeCADGui as Gui

LOG = os.environ.get(
    "DRAFT_WINDOW_LOG", os.path.join(tempfile.gettempdir(), "draft_window_check.log")
)
out = open(LOG, "w", buffering=1)
bad = []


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


Gui.getMainWindow().showMinimized()
for t in [v for k, v in sorted(globals().items()) if k.startswith("test_")]:
    try:
        t()
    except Exception:
        check(False, t.__name__ + " raised " + traceback.format_exc())
out.write("FAILED %d\n" % len(bad) if bad else "ALL OK\n")
out.close()
os._exit(1 if bad else 0)
