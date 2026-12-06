"""Phase 0 FreeCAD-Python fixes in Draft: PIT-P0354 scale, P0418 SVG patterns, P0421 ToDo, P0423 status-bar scale,
P0408 array panels, P0411 ShapeString dialog pref, P0395 archDimTracker colour, P0420 scaled Part check. Run with freecadcmd."""
import os, sys, types
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import _harness
import FreeCAD
bad = []


def check(c, m, extra=None):
    print(("ok   " if c else "FAIL ") + m + ("" if c or extra is None else "  -> %s" % (extra,)))
    sys.stdout.flush()
    if not c:
        bad.append(m)


import Draft
from FreeCAD import Vector as V

# ---- P0354: an ImagePlane in the list must not change the scale used for later objects
d = FreeCAD.newDocument("P0Scale")
img = d.addObject("Image::ImagePlane", "Img")
img.XSize, img.YSize = 10, 10
img.Placement = FreeCAD.Placement(V(0, 0, 0), FreeCAD.Rotation(V(0, 0, 1), 90))
w = Draft.make_rectangle(10, 10)
d.recompute()
from draftfunctions import scale as _scale
_scale.scale([img, w], V(2, 3, 1), V(0, 0, 0), copy=False)
d.recompute()
bb = w.Shape.BoundBox
check(abs(bb.XLength - 20) < 1e-6 and abs(bb.YLength - 30) < 1e-6, "P0354: rectangle after a rotated ImagePlane is scaled 2 x 3", (bb.XLength, bb.YLength))
check(abs(img.XSize.Value - 30) < 1e-6 and abs(img.YSize.Value - 20) < 1e-6, "P0354: the rotated image itself still gets its local scale", (img.XSize, img.YSize))

# ---- P0418: TechDraw pattern files that contain <pattern> are kept
import importSVG
from draftutils import utils
utils.load_svg_patterns()
pdir = os.path.join(FreeCAD.getResourceDir(), "Mod", "TechDraw", "Patterns")
want = {}
for f in sorted(os.listdir(pdir)) if os.path.isdir(pdir) else []:
    if f.lower().endswith(".svg"):
        p = importSVG.getContents(os.path.join(pdir, f), "pattern")
        if p:
            want.update(p)
if want:
    missing = [k for k in want if k not in FreeCAD.svgpatterns]
    check(not missing, "P0418: %d TechDraw <pattern> definitions are loaded" % len(want), missing[:5])
else:
    _harness.skip("P0418: no TechDraw pattern file with <pattern> in this build")

# ---- P0421: a failing commit closes its transaction; delayCommit keeps waiting commits
from draftutils import todo
d.UndoMode = 1


def boom():
    d.addObject("Part::Feature", "Half")
    raise RuntimeError("expected test error")


todo.ToDo.commitlist = [("Boom", boom)]
todo.ToDo.itinerary, todo.ToDo.afteritinerary = [], []
todo.ToDo.doTasks()
check(not d.HasPendingTransaction, "P0421: no transaction left open after a failing commit")
todo.ToDo.commitlist = [("A", lambda: None)]
todo.QtCore = types.SimpleNamespace(QTimer=types.SimpleNamespace(singleShot=lambda *a: None))  # no event loop here
todo.ToDo.delayCommit([("B", lambda: None)])
check([n for n, _ in todo.ToDo.commitlist] == ["A", "B"], "P0421: delayCommit appends to waiting commits", todo.ToDo.commitlist)
todo.ToDo.commitlist = []

# ---- P0423: status-bar custom scale text never reaches the unsafe parser
try:
    from draftutils import init_draft_statusbar as sb
    check(sb.label_to_scale("1:1 metre") is None, "P0423: '1:1 metre' is refused, no crash")
    check(abs(sb.label_to_scale("1:50") - 0.02) < 1e-12, "P0423: '1:50' -> 0.02")
    check(sb.label_to_scale("1:0") is None, "P0423: zero denominator -> None")
except (ImportError, AttributeError) as e:
    _harness.skip("P0423: status bar module needs the window (%s)" % e)

# ---- P0408: array panels refuse unsafe quantity text with ValueError
for name in ("task_orthoarray", "task_polararray", "task_circulararray"):
    try:
        mod = __import__("drafttaskpanels." + name, fromlist=["_quantity"])
    except (ImportError, AttributeError) as e:
        _harness.skip("P0408: %s needs the window (%s)" % (name, e))
        continue
    try:
        mod._quantity("1 metre")
        check(False, "P0408: %s refuses '1 metre'" % name)
    except ValueError:
        check(True, "P0408: %s refuses '1 metre'" % name)
    check(abs(mod._quantity("10 mm") - 10) < 1e-9 and abs(mod._quantity("+5 mm") - 5) < 1e-9, "P0408: %s still reads '10 mm' and '+5 mm'" % name)

# ---- P0411: ShapeString panel restores the dialog preference it found
# (the module needs the window to import, so the method is taken from its source)
import ast, textwrap
ss_path = os.path.join(FreeCAD.getHomePath(), "Mod", "Draft", "drafttaskpanels", "task_shapestring.py")
ss_src = open(ss_path, encoding="utf-8").read()
fn = [n for n in ast.walk(ast.parse(ss_src)) if isinstance(n, ast.FunctionDef) and n.name == "platform_win_dialog"][0]
ns = {"App": FreeCAD}
exec(textwrap.dedent(ast.get_source_segment(ss_src, fn)), ns)
grp = FreeCAD.ParamGet("User parameter:BaseApp/Preferences/Dialog")
grp.SetBool("DontUseNativeFontDialog", False)
for start in (True, None):
    if start is None:
        grp.RemBool("DontUseNativeDialog")
    else:
        grp.SetBool("DontUseNativeDialog", start)
    fake = types.SimpleNamespace()
    ns["platform_win_dialog"](fake, "Overwrite")
    mid = grp.GetBool("DontUseNativeDialog")
    ns["platform_win_dialog"](fake, "Restore")
    now = grp.GetBool("DontUseNativeDialog") if "DontUseNativeDialog" in grp.GetBools() else None
    check(mid is False and now == start, "P0411: DontUseNativeDialog %r is restored" % (start,), (mid, now))
grp.RemBool("DontUseNativeFontDialog")
check("self.font_dialog_pref = False" not in ss_src, "P0411: __init__ no longer overwrites the saved preference")

# ---- P0395: archDimTracker.setColor keeps self.color a colour node
try:
    from draftguitools import gui_trackers
    # plain stand-ins: Coin nodes cannot be made without the window
    got = []
    fake = types.SimpleNamespace(dimnode=types.SimpleNamespace(textColor=types.SimpleNamespace(setValue=got.append)))
    gui_trackers.archDimTracker.setColor(fake)  # before Tracker.__init__: no self.color yet
    check(not hasattr(fake, "color") and len(got) == 1, "P0395: setColor() before __init__ does not create a tuple colour")
    fake.color = types.SimpleNamespace(rgb=None)
    gui_trackers.archDimTracker.setColor(fake)
    gui_trackers.archDimTracker.setColor(fake, (1.0, 0.0, 0.0))
    check(fake.color.rgb == (1.0, 0.0, 0.0) and len(got) == 3, "P0395: setColor(None) then setColor(rgb) works", fake.color)
except (ImportError, AttributeError) as e:
    _harness.skip("P0395: trackers need the window (%s)" % e)

# ---- P0420: the autogroup test must refuse every scaled Part, not only uniform ones
m = FreeCAD.Matrix(); m.scale(V(2, 1, 1))
u = FreeCAD.Matrix(); u.scale(V(2, 2, 2))
import inspect
from draftutils import gui_utils
src = inspect.getsource(gui_utils.autogroup)
check("hasScale() != App.ScaleType.NoScaling" in src and m.hasScale() != FreeCAD.ScaleType.NoScaling
      and u.hasScale() != FreeCAD.ScaleType.NoScaling and FreeCAD.Matrix().hasScale() == FreeCAD.ScaleType.NoScaling,
      "P0420: non-uniform and uniform scale are both refused, identity passes")

_harness.summary(bad, "FAILED: %s" % bad)
