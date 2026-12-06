"""Play guard: the panel's Play/goto stop while the AI uses the bridge."""
import os, sys, time
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "AIBridge"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import _harness
import FreeCAD
from aibridge import replay
bad = []
def check(c, m):
    print(("ok   " if c else "FAIL ") + m)
    if not c: bad.append(m)

replay._rpc_at[0] = 0
check(replay.panel_blocked() is None, "idle: not blocked")
replay._rpc_at[0] = time.time()
check("ago" in (replay.panel_blocked() or ""), "just after a bridge call: blocked")
replay._rpc_at[0] = time.time() - replay.RPC_QUIET - 0.5
check(replay.panel_blocked() is None, "after the quiet window: free again")

try:
    from aibridge import chat
except ImportError as e:
    chat = None
    _harness.skip("panel guard checks: aibridge.chat does not import here (%r)" % e)
if chat is not None:
    replay._rpc_at[0] = time.time()
    b, m = chat.panel_guard()
    check(b and m == chat.PLAY_STOPPED, "panel_guard blocked returns stop + message")
    replay._rpc_at[0] = 0
    check(chat.panel_guard() == (False, None), "panel_guard not blocked proceeds")

    class Timer:
        def __init__(s, on): s.on = on
        def isActive(s): return s.on
        def stop(s): s.on = False
    class Btn:
        t = "Pause"
        def setText(s, t): s.t = t
    cls = next((v for v in vars(chat).values() if isinstance(v, type) and hasattr(v, "_play_tick")), None)
    check(cls is not None, "panel class found")
    if cls is not None:
        import types
        o = types.SimpleNamespace()
        o.play_timer, o.b_play, o.said = Timer(True), Btn(), []
        o.say = lambda k, t: o.said.append(t)
        o.busy = False; o.proc = None; o.waiting = False; o.play_doc = None
        o._doc = lambda: None
        o._stop_play = lambda: cls._stop_play(o)
        replay._rpc_at[0] = time.time()
        check(cls._blocked(o) and not o.play_timer.on and o.b_play.t == "Play", "_blocked stops Play")
        check(o.said == [chat.PLAY_STOPPED], "one quiet line shown")
        o.said.clear(); cls._blocked(o)
        check(o.said == [], "no repeat line when Play is already stopped")
        replay._rpc_at[0] = 0
        o.play_timer.on = True
        check(not cls._blocked(o) and o.play_timer.on, "not blocked: Play continues")
        import inspect
        src = inspect.getsource(cls.send)
        check(src.index("_stop_play()") < src.index("Popen") if "Popen" in src else "_stop_play()" in src, "send stops Play before launching claude")
        check("_blocked()" in inspect.getsource(cls._forward_into_waiting), "waiting-step apply path is guarded")
        check("_blocked()" in inspect.getsource(cls._play_tick) and "_blocked()" in inspect.getsource(cls.goto), "tick and goto are guarded")
_harness.summary(bad, "FAILS: %s" % bad)
