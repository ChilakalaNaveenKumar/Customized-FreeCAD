"""window_play always leaves the window at the latest step: steps that land before a wait=0 replay starts are
played too, and a replay that cannot go on brings the window back (or marks it out of step) instead of leaving
it rewound."""
import json, os, sys, tempfile, time
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "AIBridge"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import _harness
import FreeCAD
TMP = tempfile.mkdtemp()
os.environ["AIBRIDGE_PIPE_DIR"] = os.path.join(TMP, "pipe")
from aibridge import pipeline, replay, server
server.load_tools()
replay.ROOT = tempfile.mkdtemp()
from PySide import QtCore
app = QtCore.QCoreApplication.instance() or QtCore.QCoreApplication([])
bad = []


def rpc(_t, **a):
    return server.handle_line(json.dumps({"id": 1, "tool": _t, "args": a}))["result"]


def check(c, m):
    print(("ok   " if c else "FAIL ") + m)
    if not c:
        bad.append(m)


def S(r):
    return r.get("summary") or "%s | %s" % (r.get("error"), r.get("hint"))


class Timer:
    def start(self, ms):
        pass


class Pipe:
    """The window's pipeline as window_play uses it; steps 'still landing' hold the replay back until idle()."""

    def __init__(self, doc):
        self.doc, self.applying, self.stale, self.queue, self.waiting, self._timer = doc, False, False, [], [], Timer()

    def pending(self):
        return 0

    def when_idle(self, fn):
        self.waiting.append(fn)

    def idle(self, seconds):
        for fn in self.waiting:
            fn()
        self.waiting = []
        t = time.time()
        while time.time() - t < seconds:
            app.processEvents()
            time.sleep(0.01)


def box(name):
    return rpc("python", code="doc.addObject('Part::Box', '%s')" % name)


rpc("new_doc", name="WP")
d = FreeCAD.ActiveDocument
pipe = pipeline.PIPE = Pipe(d.Name)
notes = []
pipeline.note = lambda msg, err=True: notes.append(msg)
for n in "ABC":
    box(n)
last = replay.steps(d)[-1]["n"]

# wait=0: a step lands after the call and before the replay starts
r = rpc("window_play", from_step=last - 1, wait=0, pause=0.1)
check(r.get("ok") and len(pipe.waiting) == 1, "wait=0 answers at once and waits for the window to be idle: %s" % S(r))
box("D")
pipe.idle(1.5)
check(replay.rewound_at(d) is None and d.getObject("D") is not None and d.RedoCount == 0 and not pipe.applying,
      "a step that landed before the replay started is still there after it (window at step %s of %s, redo %d)"
      % (replay.rewound_at(d), replay.steps(d)[-1]["n"], d.RedoCount))

# a hand-made change between two steps: undo cannot walk across it
d.openTransaction("by hand")
d.addObject("Part::Box", "M")
d.commitTransaction()
box("E")
last = replay.steps(d)[-1]["n"]
r = rpc("window_play", from_step=last - 1, wait=1, pause=0.1)
check(not r.get("ok") and replay.rewound_at(d) is None and d.getObject("E") is not None and d.RedoCount == 0,
      "a replay that cannot go on puts the window back at the latest step: %s (redo %d)" % (S(r), d.RedoCount))
check("latest" in S(r), "and says where the window is now: %s" % S(r))
r = rpc("window_play", from_step=last - 1, wait=0, pause=0.1)
pipe.idle(1.0)
check(replay.rewound_at(d) is None and d.getObject("E") is not None and d.RedoCount == 0
      and any("window_play" in m for m in notes),
      "the same with wait=0: window back at the latest step and a note is left (%s)" % notes[-1:])

# the way back fails too: the window is marked out of step so the AI's copy is made again from it
real = replay.goto
replay.goto = lambda doc, n: {"ok": False, "error": "test: no move", "moved": 0}
r = rpc("window_play", from_step=last, wait=1, pause=0.1)
replay.goto = real
check(not r.get("ok") and pipe.stale is True, "a window that cannot be brought back is marked out of step: %s" % S(r))
r = rpc("window_play", from_step="two", wait=1)
check(not r.get("ok") and "ValueError" not in S(r) and r.get("hint"), "a from_step that is no number is refused plainly: %s" % S(r))

_harness.summary(bad, "FAILED: %d" % len(bad))
