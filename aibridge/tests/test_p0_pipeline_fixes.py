"""Phase 0 pipeline fixes: step files load as plain data only, storey shapes carry no face names (undo memory),
view helpers of Draft sub-classes are found, a step that cannot land leaves nothing behind."""
import json, os, pickle, stat, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "AIBridge"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import _harness
import FreeCAD
TMP = tempfile.mkdtemp()
os.environ["AIBRIDGE_PIPE_DIR"] = os.path.join(TMP, "pipe")
from aibridge import pipeline, replay, server, showcase
server.load_tools()
replay.ROOT = tempfile.mkdtemp()
bad = []


def rpc(_t, **a):
    return server.handle_line(json.dumps({"id": 1, "tool": _t, "args": a}))["result"]


def check(c, m):
    print(("ok   " if c else "FAIL ") + m)
    if not c:
        bad.append(m)


# PIT-P0032 / P0033
check(hasattr(pipeline, "json"), "pipeline imports json (blender_live camera)")
check(pipeline._alive(os.getpid()) and pipeline._alive(1) and not pipeline._alive(2 ** 22 + 12345),
      "_alive: own process and another user's process are alive, a missing one is not")

# PIT-P0038
pipeline.private_dir(pipeline.PIPE_DIR)
check(stat.S_IMODE(os.stat(pipeline.PIPE_DIR).st_mode) == 0o700, "the pipe folder is private (0700)")
os.chmod(pipeline.PIPE_DIR, 0o755)
pipeline.private_dir(pipeline.PIPE_DIR)
check(stat.S_IMODE(os.stat(pipeline.PIPE_DIR).st_mode) == 0o700, "an existing open pipe folder is closed again")
mark = os.path.join(TMP, "ran")


class Evil:
    def __reduce__(self):
        return (os.system, ("touch %s" % mark,))


evil = os.path.join(pipeline.PIPE_DIR, "1_000001.pkl")
with open(evil, "wb") as f:
    pickle.dump({"meta": Evil(), "order": [], "objs": {}, "deleted": []}, f)
try:
    pipeline.load_step(evil)
    refused = False
except Exception as e:
    refused = "plain data" in str(e)
check(refused and not os.path.exists(mark), "a step file that names code is refused and nothing runs")
check(pipeline.gui_request("_pipe_step", {"path": "/etc/passwd"}).get("ok") is False
      and pipeline.gui_request("_pipe_step", {"path": os.path.join(TMP, "x.pkl")}).get("ok") is False
      and not pipeline.PIPE.queue, "the window takes only step files (<pid>_<n>.pkl), from its own pipe folder")

# a real step: packed private, loads through the plain loader, lands through the shared buffer
rpc("new_doc", name="W")
rpc("level", name="Ground", elevation="0", height="3m")
rpc("plan_room", name="Living", corner="0,0", width="6m", depth="5m", level="Ground")
check(rpc("walls_from_plan", level="Ground")["ok"], "worker model built")
wk = FreeCAD.ActiveDocument
start = os.path.join(TMP, "s.FCStd")
wk.saveCopy(start)
win = FreeCAD.openDocument(start)
win.UndoMode = 1
FreeCAD.setActiveDocument(wk.Name)
w = pipeline.Watch(wk)
r = rpc("furniture", kind="sofa", room="Living")
r2 = rpc("furniture", kind="bed", room="Living")
w.stop()
step = os.path.join(pipeline.PIPE_DIR, "%d_000002.pkl" % os.getpid())
pipeline.pack(wk, w, step, {"tool": "furniture", "args": {"v": FreeCAD.Vector(1, 2, 3)}, "result": r})
check(stat.S_IMODE(os.stat(step).st_mode) == 0o600, "a step file is readable by its owner only")
data = pipeline.load_step(step)
check(data["meta"]["tool"] == "furniture" and isinstance(data["meta"]["args"]["v"], str) and len(data["order"]) > 2,
      "a packed step loads as plain data (%d objects)" % len(data["order"]))
pool0 = pipeline._POOL[0]
win.openTransaction("AI: furniture")
pipeline.apply_now(win, data, {})
win.commitTransaction()
vol = lambda d: sorted(round(o.Shape.Volume) for o in d.Objects if getattr(o, "Shape", None) is not None
                       and not o.Shape.isNull() and not pipeline.is_container(o) and 1 < o.Shape.Volume < 1e15)
import collections
dv = (collections.Counter(vol(wk)) - collections.Counter(vol(win))) + (collections.Counter(vol(win)) - collections.Counter(vol(wk)))
check(not dv and len(vol(win)) > 4, "the step landed through the shared buffer: %d solids match (differ: %s)" % (len(vol(win)), dict(dv)))
big = bytes(3 << 20)
mv = pipeline._feed(big)
check(len(mv) == len(big) and len(pipeline._POOL[0]) >= len(big) and pipeline._POOL[0] is not pool0
      and pipeline._feed(b"abc").tobytes() == b"abc", "the shared buffer grows for a big object and is reused")

# OUR-PERF-01 / PERF-03: storey shapes without face names, same geometry
FreeCAD.setActiveDocument(wk.Name)
st = [o for o in wk.Objects if pipeline.is_container(o) and o.Label == "Ground"][0]
st.touch(); wk.recompute()
kids = st.Proxy.getShapes(st)[0]
check(not st.Shape.isNull() and st.Shape.ElementMapSize == 0 and len(st.Shape.Faces) == sum(len(k.Faces) for k in kids)
      and len(st.Shape.Faces) > 5, "the storey's merged shape has every face (%d of %d) and no face names (%d)"
      % (len(st.Shape.Faces), sum(len(k.Faces) for k in kids), st.Shape.ElementMapSize))
import ArchBuildingPart
check(getattr(ArchBuildingPart.BuildingPart, "_aib_plain", False), "bimfast patched the storey")

# OUR-KG-13
class ViewProviderWire: pass
class ViewProviderBSpline(ViewProviderWire): pass
class ViewProviderDraftAnnotation: pass
class ViewProviderLabel(ViewProviderDraftAnnotation): pass
class ViewProviderDimensionBase(ViewProviderDraftAnnotation): pass
class ViewProviderLinearDimension(ViewProviderDimensionBase): pass
class ViewProviderDraft: pass
class ViewProviderRectangle(ViewProviderDraft): pass
class Other: pass
got = [pipeline._attach_mark(c) for c in (ViewProviderBSpline, ViewProviderLabel, ViewProviderLinearDimension,
                                          ViewProviderRectangle, ViewProviderWire, Other)]
check(got == ["color", "text_wld", "text_wld", "Object", "color", None], "view helpers are found by what they are built on: %s" % got)
try:
    from draftviewproviders import view_bspline, view_fillet, view_bezcurve
    real = [pipeline._attach_mark(c) for c in (view_bspline.ViewProviderBSpline, view_fillet.ViewProviderFillet,
                                               view_bezcurve.ViewProviderBezCurve)]
    check(real == ["color"] * 3, "Draft's own BSpline, fillet and Bezier helpers count as wires: %s" % real)
except ImportError as e:
    _harness.skip("Draft view helpers need the window: %s" % e)

# OUR-VW-02
check("planeTracker" in pipeline.HELPERS and "PlaneTracker" not in pipeline.HELPERS, "the plane sheet is hidden under its real name")

# PIT-P0034: a step that cannot land leaves no file, no lit button, and the next turn copies the model again
class Btn:
    _show_old_css = "old"
    css = "lit"
    def setStyleSheet(self, c): self.css = c
class Closer:
    closed = cur = False
    def close(self): self.closed = True
b, sk, cur = Btn(), Closer(), Closer()
showcase.cancel({"btn": b, "sketch": sk, "cur": cur, "gone": []})
check(b.css == "old" and sk.closed and cur.closed, "a cancelled show puts the button back and closes its drawing")
class NoTimer:      # the window's poll timer needs an event loop; none here
    def start(self, *a): pass
    def stop(self): pass
P = pipeline.Pipeline()
P.doc, P.stale, P._poll = win.Name, False, NoTimer()
junk = os.path.join(pipeline.PIPE_DIR, "%d_000009.pkl" % os.getpid())
open(junk, "wb").write(b"not a pickle")
P.queue = [junk, evil]
try:
    P.run_one(); P.run_one()
    ran = True
except Exception as e:
    ran = "%s: %s" % (type(e).__name__, e)
check(ran is True and not os.path.exists(junk) and not os.path.exists(evil) and P.stale and not P.applying
      and not os.path.exists(mark), "unreadable steps are dropped cleanly: %s" % ran)
log = os.path.join(pipeline.PIPE_DIR, "pipeline.log")
check(os.path.exists(log) and "dropped" in open(log).read(), "and the drop is written to pipe/pipeline.log")

# OUR-STAB-01: when the hidden copy is replaced
check(pipeline.worker_too_big(3.0, 1.2, 2.5) and not pipeline.worker_too_big(3.0, 2.6, 2.5)
      and not pipeline.worker_too_big(2.0, 1.0, 2.5) and not pipeline.worker_too_big(9.0, None, 2.5),
      "the AI workspace is replaced only when it is both large and much larger than it started")

# OUR-STAB-04 / STAB-01: a worker that exits is written down; an overgrown one is replaced between turns
class Proc:
    pid, returncode, killed = 1, None, False
    def poll(self): return self.returncode
    def wait(self, t=None): raise RuntimeError("still there")
    def kill(self): self.killed = True
from aibridge import resources
open(os.path.join(pipeline.PIPE_DIR, "worker.log"), "w").write("boot\nlast words of the worker\n")
P2 = pipeline.Pipeline()
P2.proc, P2.port, P2.ready, P2.stale = Proc(), 1, True, False
P2._worker_check()
check("stopped" not in open(log).read(), "a running worker is left alone")
P2.proc.returncode = 11
P2._worker_check(); P2._worker_check()
txt = open(log).read()
check(txt.count("the AI workspace stopped (exit 11)") == 1 and "last words of the worker" in txt and P2.stale
      and not P2.ready, "a worker that exits mid-turn is logged once, with its exit code and last lines")
sizes = [1.0, 1.2, 3.1]
rss0, resources._rss_gb = resources._rss_gb, lambda pids: sizes.pop(0)
P3 = pipeline.Pipeline()
old = P3.proc = Proc()
P3.port, P3.ready, P3.stale, P3.doc = 1, True, False, win.Name
P3._trim_worker(); P3._trim_worker()
kept = P3.proc is old
P3._trim_worker()
resources._rss_gb = rss0
import time
time.sleep(1.5)
check(kept and P3.proc is None and P3.stale and P3.doc is None and old.killed,
      "the AI workspace is kept at 1.2 GB and replaced at 3.1 GB (1.0 GB at its smallest)")

# PIT-P0036
try:
    from PySide import QtCore
    from aibridge import chat
    ended = []
    class FakePipe:
        def end_turn(self): ended.append(1)
    class FakeChat:
        proc, piped = None, True
        def say(self, *a): pass
        def _busy(self, on): pass
    real_pipe, pipeline.PIPE = pipeline.PIPE, FakePipe()
    fc = FakeChat()
    chat.Chat._proc_error(fc, QtCore.QProcess.FailedToStart)
    pipeline.PIPE = real_pipe
    check(ended == [1] and fc.piped is False, "a claude that fails to start ends the pipeline turn")
except ImportError as e:
    _harness.skip("chat panel needs Qt widgets: %s" % e)
_harness.summary(bad, "FAILS: %s" % bad)
