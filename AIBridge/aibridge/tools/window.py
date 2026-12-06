"""The person's window, seen from the AI: the AI's steps run in its own hidden copy and land in the window a moment
later. These tools let the AI decide when that matters: carry on, wait for the window, or replay steps there."""
import time

import FreeCAD

from ..registry import ToolFailed, tool


def _pipe():
    from .. import pipeline
    return pipeline.PIPE


def _doc():
    p = _pipe()
    if p is not None and p.doc in FreeCAD.listDocuments():
        return FreeCAD.getDocument(p.doc)
    return FreeCAD.ActiveDocument


def _status():
    from .. import replay
    p = _pipe()
    d = _doc()
    st = replay.steps(d) if d is not None else []
    at = replay.rewound_at(d) if d is not None else None
    mw = None
    if FreeCAD.GuiUp:
        import FreeCADGui
        mw = FreeCADGui.getMainWindow()
    return {"steps_waiting": p.pending() if p is not None else 0,
            "window_at_step": at if at is not None else (st[-1]["n"] if st else 0),
            "last_step": st[-1]["n"] if st else 0,
            "window_visible": bool(mw and mw.isVisible() and not mw.isMinimized()),
            "window_in_front": bool(mw and mw.isActiveWindow())}


DOCS = {"window_wait": {"timeout": "seconds to wait at most (default 120)",
                        "example": "window_wait timeout=60"},
        "window_play": {"from_step": "step number to replay from (default: the last few)",
                        "wait": "1 = return only when the replay has finished (default 0)",
                        "pause": "seconds between steps (default 0.8)",
                        "example": "window_play from_step=12"}}


@tool("window_status", "Where the user's window is: steps still on their way to it (your steps run in your own copy "
      "first), the step it shows, whether it is visible or minimised", mutates=False)
def window_status():
    s = _status()
    total = s["last_step"] + s["steps_waiting"]
    s["summary"] = "the window has %d of your %d step(s)%s; %s" % (
        s["last_step"], total, " (%d still landing; it fast-forwards when more than 3 wait)" % s["steps_waiting"]
        if s["steps_waiting"] else ", all of them", "visible" if s["window_visible"] else "not visible (minimised or hidden)")
    return s


@tool("window_wait", "Wait until every step you made is in the user's window (before asking them to look, or a "
      "window_shot). timeout seconds", mutates=False)
def window_wait(timeout=120):
    p = _pipe()
    t0 = time.time()
    if p is not None and not p.applying:   # inside the window and not mid-step (the worker waits on its own side)
        while p.queue and time.time() - t0 < float(timeout):
            p.run_one()
    s = _status()
    if s["steps_waiting"]:
        raise ToolFailed("%d step(s) still landing after %s s" % (s["steps_waiting"], timeout), "wait again or carry on")
    s["summary"] = "the window shows all %s step(s) (waited %.1f s)" % (s["last_step"], time.time() - t0)
    return s


def _play(d, p, from_step, gap):
    """Rewind to before from_step and step forward to the latest step; whatever happens the window is brought back
    to the latest step, or marked out of step when that fails too."""
    from .. import pipeline, replay
    from PySide import QtCore, QtWidgets
    if p is not None:
        p.applying = True       # steps arriving meanwhile wait: the window is being rewound and replayed
    try:
        last = replay.steps(d)[-1]["n"]   # read now: steps may have landed since the tool was called
        first = max(1, min(last, from_step if from_step is not None else last - 4))
        r = replay.goto(d, first - 1)
        n = first
        while r.get("ok") and n <= last:
            t = time.time()
            while time.time() - t < gap:
                QtWidgets.QApplication.processEvents(QtCore.QEventLoop.AllEvents, 30)
            r = replay.goto(d, n)
            n += 1
        if r.get("ok"):
            return {"ok": True, "first": first, "last": last}
        back = replay.goto(d, last)
        if back.get("ok"):
            where = "the window is back at the latest step (%d)" % last
        else:
            where = "the window could not be brought back to step %d (%s); it is out of step" % (last, back.get("error"))
            if p is not None:
                p.stale = True      # the AI's copy is made again from the window before its next step
        pipeline.note("window_play stopped: %s; %s" % (r.get("error"), where))
        return {"ok": False, "error": "replay stopped: %s; %s" % (r.get("error"), where), "hint": r.get("hint")}
    finally:
        if p is not None:
            p.applying = False
            if p.queue:
                p._timer.start(0)


@tool("window_play", "Replay steps in the user's window so they watch them being built: from_step (default: the last "
      "5), wait=1 to return when it is done (0: start it and carry on; your new steps land after it)", mutates=False)
def window_play(from_step=None, wait=0, pause=0.8):
    from .. import replay
    from PySide import QtCore
    d = _doc()
    if d is None:
        raise ToolFailed("no model is open")
    p = _pipe()
    st = replay.steps(d)
    if not st:
        raise ToolFailed("no steps to play yet")
    try:
        first = int(from_step) if from_step not in (None, "") else None
    except ValueError:
        raise ToolFailed("from_step must be a step number, got %r" % (from_step,), "steps 1..%d" % st[-1]["n"])
    gap = max(0.1, float(pause))
    if int(wait):
        r = _play(d, p, first, gap)
        if not r.get("ok"):
            raise ToolFailed(r["error"], r.get("hint"))
        return {"summary": "played steps %d-%d in the user's window" % (r["first"], r["last"])}
    start = lambda: QtCore.QTimer.singleShot(0, lambda: _play(d, p, first, gap))
    if p is not None:
        p.when_idle(start)   # after the steps still landing
    else:
        start()
    last = st[-1]["n"] + (p.pending() if p is not None else 0)
    lo = max(1, min(last, first if first is not None else last - 4))
    return {"summary": "playing steps %d-%d in the user's window (about %.0f s); carry on" % (
        lo, last, (last - lo + 1) * gap)}
