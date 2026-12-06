"""Review fixes, window side of the AI pipeline: the model is not handed to the worker while steps still land, the
hand-over never waits on the worker in the window's own thread and is tried again when it fails, an edit by the
person while a step lands is noticed, and a step that cannot land stops the ones after it and the AI is told.
The worker is a second document plus a stand-in for its socket; the window's timers are driven by hand."""
import os, sys, tempfile, threading, time
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "AIBridge"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import _harness
import FreeCAD
TMP = tempfile.mkdtemp()
os.environ["AIBRIDGE_PIPE_DIR"] = os.path.join(TMP, "pipe")
os.environ["AIBRIDGE_AUTOSAVE_DIR"] = os.path.join(TMP, "autosave")
os.environ["AIBRIDGE_GUI_PORT"] = "1"
from PySide import QtCore, QtWidgets
shots = []          # no event loop here: what the code defers with singleShot is kept, not run
QtCore.QTimer.singleShot = staticmethod(lambda ms, fn: shots.append(fn))
from aibridge import pipeline, replay, resources, server
server.load_tools()
replay.ROOT = tempfile.mkdtemp()
pipeline.private_dir(pipeline.PIPE_DIR)
bad = []
MAIN = threading.current_thread()


def check(c, m):
    print(("ok   " if c else "FAIL ") + m)
    if not c:
        bad.append(m)


class Proc:
    pid, returncode = 1, None

    def poll(self):
        return None


class NoTimer:
    """Stands in for the window's 300 ms poll timer: the test calls _try_sync itself."""

    def start(self, *a):
        pass

    def stop(self):
        pass


sent, opens = [], []
fail_open = [0]
gate = [None]         # an Event: the worker does not answer a hand-over until it is set
worker_seq = [0]


def fake_rpc(port, tool, args=None, timeout=60):
    sent.append((tool, args, threading.current_thread()))
    if tool == "_pipe_open":
        opens.append(dict(args or {}, thread=threading.current_thread()))
        if fail_open[0]:
            fail_open[0] -= 1
            raise OSError("the worker is busy")
        if gate[0] is not None:
            gate[0].wait(10)
        return {"ok": True, "seq": worker_seq[0]}
    return {"ok": True}


pipeline.rpc = fake_rpc


def pair(tag):
    out = []
    for side in ("Win", "Wk"):
        d = FreeCAD.newDocument(tag + side)
        d.UndoMode = 1
        d.addObject("Part::Box", "Box").Length = 10
        d.recompute()
        out.append(d)
    return out


def window(win):
    P = pipeline.Pipeline()
    P.proc, P.port, P.ready, P.want = Proc(), 1, True, win.Name
    P.doc, P.stale, P._poll, P._timer = win.Name, False, NoTimer(), NoTimer()
    P._watch(win)
    return P


def step(wk, seq, fn, spoil=None):
    """One worker step as a file named like the worker's (<pid>_<seq>.pkl)."""
    FreeCAD.setActiveDocument(wk.Name)
    w = pipeline.Watch(wk)
    fn()
    wk.recompute()
    w.stop()
    path = os.path.join(pipeline.PIPE_DIR, "%d_%06d.pkl" % (os.getpid(), seq))
    pipeline.pack(wk, w, path, {"tool": "box", "args": {}, "result": {"ok": True, "summary": "made"}, "seq": seq})
    if spoil:
        import pickle
        data = pipeline.load_step(path)
        spoil(data)
        pickle.dump(data, open(path, "wb"))
    return path


def tick(P, until, seconds=5):
    """Drive the window's poll timer by hand (no event loop here) until until() holds."""
    t0 = time.time()
    while time.time() - t0 < seconds and not until():
        P._try_sync()
        time.sleep(0.05)
    return until()


def add(wk, name):
    return lambda: wk.addObject("Part::Box", name)


# ---- A7: a step that cannot land stops the ones after it; the worker gets the window's model and tells the AI
win, wk = pair("A7")
P = window(win)
s1 = step(wk, 1, add(wk, "One"))
s2 = step(wk, 2, lambda: setattr(wk.getObject("Box"), "Length", 20),
          spoil=lambda data: data["objs"]["Box"].update(type="Part::Cylinder"))
s3 = step(wk, 3, add(wk, "Three"))
worker_seq[0] = 3
P.queue = [s1, s2, s3]
for _ in range(3):
    P.run_one()
check(win.getObject("One") is not None and abs(win.getObject("Box").Length.Value - 10) < 1e-9,
      "the step before the bad one landed, the bad one left nothing behind")
check(win.getObject("Three") is None, "a step after one that could not land does not land on a model that lacks it")
check(P.stale and not P.applying and not [p for p in (s1, s2, s3) if os.path.exists(p)],
      "the window is marked out of step and no step file is left")
check(tick(P, lambda: bool(opens)), "the window hands its model to the worker again at once, not on the next turn")
check(opens and opens[-1].get("have") == 1 and "out of step" in str(opens[-1].get("why")),
      "and says which step it has and why: %s" % {k: v for k, v in (opens[-1] if opens else {}).items() if k != "thread"})
check(tick(P, lambda: not P.stale and getattr(P, "_opening", 1) is None), "the hand-over completes")
s4 = step(wk, 4, add(wk, "Four"))
late = step(wk, 3, add(wk, "Late"))
P.queue = [late, s4]
P.run_one(); P.run_one()
check(win.getObject("Late") is None and win.getObject("Four") is not None,
      "a step made before the worker took the model again is dropped, the next new one lands")
if hasattr(pipeline, "_sent"):
    pipeline._sent[:] = [(1, "level"), (2, "edit"), (3, "furniture")]
pipeline.OPENED[0] = True
r = pipeline.worker_request("_pipe_open", {"path": os.path.join(TMP, "x.FCStd"), "have": 1, "why": "out of step"})
pipeline.OPENED[0] = True          # (the deferred open is not run: there is no such file)
FreeCAD.setActiveDocument(wk.Name)
r1 = pipeline.worker_call({"id": 1, "tool": "state", "args": {}}, server.dispatch)["result"]
r2 = pipeline.worker_call({"id": 1, "tool": "state", "args": {}}, server.dispatch)["result"]
check(r1.get("ok") is False and r1.get("code") == "out_of_step" and "edit" in str(r1.get("error"))
      and "furniture" in str(r1.get("error")) and "level" not in str(r1.get("error")) and r1.get("hint"),
      "the AI's next call is told which steps were not kept: %s" % r1.get("error"))
check(r2.get("ok"), "and it is told once: the call after that runs")

# a step that went missing on the way is noticed by its number
win, wk = pair("Gap")
P = window(win)
del opens[:]
g1 = step(wk, 1, add(wk, "G1"))
g3 = step(wk, 3, add(wk, "G3"))
P.queue = [g1, g3]
P.run_one(); P.run_one()
check(win.getObject("G1") is not None and win.getObject("G3") is None and P.stale,
      "step 3 after step 1 does not land: step 2 never arrived")

# ---- A3: the model is not copied to the worker while steps are still landing
win, wk = pair("A3")
P = window(win)
del opens[:]
q1 = step(wk, 1, add(wk, "Q1"))
P.queue = [q1]
P.stale = True
P.names = {"a": "b"}
P.sync(win)
time.sleep(0.2)
check(not opens and P.stale and P.names == {"a": "b"},
      "sync with a step still waiting copies nothing (hand-overs %d, stale %s)" % (len(opens), P.stale))
P.run_one()
check(win.getObject("Q1") is not None, "the waiting step lands first")
check(tick(P, lambda: bool(opens)) and tick(P, lambda: not P.stale and getattr(P, "_opening", 1) is None),
      "then the model goes to the worker")
P.applying = True
P.stale = True
del opens[:]
P.sync(win)
time.sleep(0.2)
check(not opens, "sync while a step is being applied copies nothing either")
P.applying = False

# a step that arrives while the model is on its way to the worker waits for the worker's answer
for made_before in (True, False):
    win, wk = pair("Held%d" % made_before)
    P = window(win)
    P.stale = True
    del opens[:]
    gate[0] = threading.Event()
    P.sync(win)
    P.queue = [step(wk, 1, add(wk, "Held"))]
    P._next()
    P.flush()
    check(win.getObject("Held") is None and len(P.queue) == 1, "a step arriving during a hand-over is held")
    worker_seq[0] = 1 if made_before else 0
    gate[0].set()
    tick(P, lambda: P._opening is None)
    gate[0] = None
    P._next()
    check((win.getObject("Held") is None) == made_before and not P.queue,
          "after the answer it is %s" % ("dropped: the worker made it on the copy it gave up" if made_before
                                         else "landed: the worker made it on the new copy"))
worker_seq[0] = 0

# ---- A4: the hand-over does not wait on the worker in the window's thread, and a failure is tried again
win, wk = pair("A4")
P = window(win)
P.stale = True
del opens[:]
fail_open[0] = 1
try:
    P.sync(win)
    raised = None
except Exception as e:
    raised = "%s: %s" % (type(e).__name__, e)
check(raised is None, "a worker that does not answer does not raise into the window's timer: %s" % raised)
check(tick(P, lambda: len(opens) >= 2), "the hand-over is tried again after a failure (%d tries)" % len(opens))
check(opens and all(o["thread"] is not MAIN for o in opens), "no _pipe_open is sent from the window's own thread")
check(tick(P, lambda: not P.stale and getattr(P, "_opening", 1) is None) and P.doc == win.Name,
      "and the second try succeeds: the worker holds the model")
where = []
real_status = resources.status
resources.status = lambda pid=None: (where.append(threading.current_thread()), real_status(pid))[1]
P._resources()
t0 = time.time()
while not where and time.time() - t0 < 10:
    time.sleep(0.05)
resources.status = real_status
check(where and where[0] is not MAIN, "ps / vm_stat / sysctl run off the window's thread")

# ---- A6: what the person does while a step lands is noticed
win, wk = pair("A6")
P = window(win)
real_steps, real_pump = pipeline.steps, QtWidgets.QApplication.processEvents
pumped = []


def slow_steps(d, data, names=None):
    for x in real_steps(d, data, names):
        time.sleep(0.06)        # longer than one redraw slice: the window pumps events after every object
        yield x


pipeline.steps = slow_steps
QtWidgets.QApplication.processEvents = staticmethod(lambda *a: pumped.append(1))
P.queue = [step(wk, 1, add(wk, "Own"))]
P.run_one()
check(pumped and win.getObject("Own") is not None and not P.stale,
      "a step's own changes do not mark the window as changed by the person (pumped %d)" % len(pumped))


def person_edits(*a):
    if not pumped:
        win.getObject("Box").Width = 77
    pumped.append(1)


del pumped[:]
QtWidgets.QApplication.processEvents = staticmethod(person_edits)
P.queue = [step(wk, 2, add(wk, "Two"))]
P.run_one()
check(pumped and win.getObject("Two") is not None and P.stale,
      "an edit by the person while a step lands marks the worker's copy out of date")


def person_undoes(*a):
    if not pumped:
        win.undo()
    pumped.append(1)


P = window(win)
P.have = 2
del pumped[:], opens[:]
QtWidgets.QApplication.processEvents = staticmethod(person_undoes)
u3 = step(wk, 3, lambda: (add(wk, "U3a")(), add(wk, "U3b")()))
u4 = step(wk, 4, add(wk, "U4"))
P.queue = [u3, u4]
P.run_one(); P.run_one()
QtWidgets.QApplication.processEvents = real_pump
pipeline.steps = real_steps
check(pumped and P.stale and win.getObject("U4") is None,
      "undo while a step lands: the step counts as not landed and the next one waits")
_harness.summary(bad, "FAILS: %s" % bad)
