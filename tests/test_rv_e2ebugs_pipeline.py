"""End-to-end bugs 1-3, logic only (the real path is tests/e2e): the AI's undo / redo / undo_steps move the window's
own undo stack and timeline, and a step that cannot land stops the worker's answers at once, not on the next poll.
Worker and window are two documents in one process; the sockets and timers are stand-ins."""
import os, sys, tempfile, threading, time
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "AIBridge"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import _harness
import FreeCAD
TMP = tempfile.mkdtemp()
os.environ["AIBRIDGE_PIPE_DIR"] = os.path.join(TMP, "pipe")
os.environ["AIBRIDGE_AUTOSAVE_DIR"] = os.path.join(TMP, "autosave")
os.environ["AIBRIDGE_GUI_PORT"] = "1"
from PySide import QtCore
shots = []          # no event loop here: what the code defers with singleShot is kept and run by hand
QtCore.QTimer.singleShot = staticmethod(lambda ms, fn: shots.append(fn))
from aibridge import pipeline, replay, server
server.load_tools()
replay.ROOT = tempfile.mkdtemp()
pipeline.private_dir(pipeline.PIPE_DIR)
pipeline._activate_3d = lambda *a, **k: None
bad = []


def check(c, m):
    print(("ok   " if c else "FAIL ") + m)
    if not c:
        bad.append(m)


class NoTimer:
    """Stands in for the window's poll timer (it needs an event loop; there is none here)."""

    def start(self, *a):
        pass

    def stop(self):
        pass


class Proc:
    pid, returncode = 1, None

    def poll(self):
        return None


sent = []
win = [None]


def fake_rpc(port, tool, args=None, timeout=60):
    sent.append((tool, args, threading.current_thread()))
    if tool == "window_status":
        return {"ok": True, "steps_waiting": 0, "last_step": 0}
    if tool == "_pipe_gui":
        back = FreeCAD.ActiveDocument
        FreeCAD.setActiveDocument(win[0].Name)
        try:
            return pipeline.gui_request(tool, args)
        finally:
            if back is not None and back.Name in FreeCAD.listDocuments():
                FreeCAD.setActiveDocument(back.Name)
    return {"ok": True, "seq": 0}


pipeline.rpc = fake_rpc
pipeline.PIPE._poll = NoTimer()


def in_window(tool, **a):
    if win[0] is not None:
        FreeCAD.setActiveDocument(win[0].Name)
    return server.dispatch({"id": 1, "tool": tool, "args": a})["result"]


def ai(tool, **a):
    """One call by the AI: it reaches the worker, whose active model is its copy."""
    FreeCAD.setActiveDocument(wk.Name)
    pipeline.OPENED[0] = True
    return pipeline.worker_call({"id": 1, "tool": tool, "args": a}, server.dispatch)["result"]


def boxes(d):
    return sorted(o.Label for o in d.Objects)


def timeline():
    return [(s["n"], s["tool"]) for s in replay.steps(win[0])]


# ---- bugs 1 + 2: the window holds the steps and their undo entries; the worker's copy has no history
check(in_window("new_doc", name="UWin").get("ok"), "the window's model")
win[0] = FreeCAD.ActiveDocument
for i, n in enumerate(("B1", "B2", "B3")):
    check(in_window("box", corner="%dm,0,0" % (2 * i), length="1m", width="1m", height="1m", name=n).get("ok"), "box " + n)
full = timeline()
copy = os.path.join(TMP, "handover.FCStd")
win[0].saveCopy(copy)
wk = FreeCAD.openDocument(copy)
wk.UndoMode = 1
check(win[0].UndoCount == 3 and wk.UndoCount == 0 and boxes(wk) == ["B1", "B2", "B3"],
      "after a hand-over the window has 3 undo entries, the worker's copy none (%d, %d)" % (win[0].UndoCount, wk.UndoCount))
for t in ("undo", "redo", "undo_steps"):
    check(t in pipeline.GUI_TOOLS and t in pipeline.TIMELINE_TOOLS, "%s runs in the window, like the timeline tools" % t)

del sent[:]
r = ai("undo")
check(r.get("ok"), "undo by the AI right after a hand-over works: %s" % (r.get("summary") or r.get("error")))
check(boxes(win[0]) == ["B1", "B2"] and list(win[0].RedoNames)[:1] == ["AI: box"],
      "it moved the window's own undo stack: window has %s, redo %s" % (boxes(win[0]), list(win[0].RedoNames)))
check(timeline() == full[:-1], "and took the step off the window's timeline, as Ctrl+Z does: %s" % timeline())
check(not [s for s in sent if s[0] == "_pipe_step"], "no step file was sent for it")
check(pipeline.OPENED[0] is False and pipeline.PIPE.stale and pipeline.PIPE.want == win[0].Name,
      "the worker waits for the window's model again (opened %s, window stale %s)" % (pipeline.OPENED[0], pipeline.PIPE.stale))

del sent[:]
r = ai("redo")
check(r.get("ok") and boxes(win[0]) == ["B1", "B2", "B3"], "redo by the AI brings B3 back in the window: %s"
      % (r.get("summary") or r.get("error")))
check(timeline() == full, "the timeline is as before the undo, with no step called undo or redo: %s" % timeline())
check(not [s for s in sent if s[0] == "_pipe_step"] and pipeline.OPENED[0] is False,
      "again no step file, and the worker takes the window's model")

r = ai("undo_steps", n=2)
check(r.get("ok") and boxes(win[0]) == ["B1"] and timeline() == full[:-2],
      "undo_steps n=2 undoes two steps in the window: %s, timeline %s" % (boxes(win[0]), timeline()))
r = ai("undo_steps", n=2, redo=1)
check(r.get("ok") and boxes(win[0]) == ["B1", "B2", "B3"] and timeline() == full,
      "undo_steps n=2 redo=1 brings both back: %s" % boxes(win[0]))
first = [n for n, t in full if t == "box"][0]
r = ai("replay_goto", n=first)
check(r.get("ok") and boxes(win[0]) == ["B1"], "after the AI's undo and redo the timeline still walks back: %s"
      % (r.get("summary") or r.get("error")))
r = ai("replay_goto", n=full[-1][0])
check(r.get("ok") and boxes(win[0]) == ["B1", "B2", "B3"], "and forward again: %s" % (r.get("summary") or r.get("error")))
r = ai("undo_steps", n=9)
check(r.get("ok") is False and "3" in str(r.get("error")), "asking for more than the window has is refused with the "
      "window's count: %s" % r.get("error"))

# ---- bug 3, window side: a step that cannot land tells the worker to stop answering at once
P = pipeline.Pipeline()
P.proc, P.port, P.ready, P.want = Proc(), 1, True, win[0].Name
P.doc, P.stale, P._poll, P._timer = win[0].Name, False, NoTimer(), NoTimer()
path = os.path.join(pipeline.PIPE_DIR, "%d_%06d.pkl" % (os.getpid(), 1))
with open(path, "wb") as f:
    f.write(b"this is not a step file")
del sent[:]
P.queue = [path]
P.run_one()
t0 = time.time()
while time.time() - t0 < 3 and not sent:
    time.sleep(0.02)                   # the poll is never ticked here: the notice must not need it
check(P.broken is not None and [s[0] for s in sent] == ["_pipe_hold"],
      "the window tells the worker to hold its answers as soon as the step fails, without the poll: %s"
      % [s[0] for s in sent])
check(sent and sent[0][2] is not threading.current_thread(), "and not from the window's own thread")

# ---- bug 3, worker side: held until it has the window's model, then the AI is told once
pipeline.OPENED[0], pipeline.LOST[0] = True, None
pipeline._sent[:] = [(1, "box")]
pipeline.worker_request("_pipe_hold", {})
FreeCAD.setActiveDocument(wk.Name)
r = pipeline.worker_call({"id": 1, "tool": "state", "args": {}}, server.dispatch)["result"]
check(r.get("ok") is False and r.get("code") == "starting",
      "a call that reaches the worker after the notice is not answered from the old copy: %s" % (r.get("code") or r))
del shots[:]
pipeline.OPENED[0] = True
r = pipeline.worker_request("_pipe_open", {"path": copy, "have": 0, "why": "unreadable"})
early = list(shots)
pipeline.worker_request("_pipe_hold", {})
for fn in early:
    fn()
check(r.get("ok") and len(early) == 1 and pipeline.OPENED[0] is False,
      "a hold that arrives while an earlier hand-over is still opening is not undone by it (opened %s)"
      % pipeline.OPENED[0])
del shots[:]
pipeline.worker_request("_pipe_open", {"path": copy, "have": 0, "why": "unreadable"})
for fn in list(shots):
    fn()
call = lambda: pipeline.worker_call({"id": 1, "tool": "state", "args": {}}, server.dispatch)["result"]
r = call()
check(pipeline.OPENED[0] is True and r.get("code") == "out_of_step" and "1 box" in str(r.get("error")),
      "with the window's model open again the first call is told which step is gone: %s" % (r.get("error") or r))
r = call()
check(r.get("ok"), "and the call after that is answered from the window's model: %s" % (r.get("error") or "ok"))
_harness.summary(bad, "FAILS: %s" % bad)
