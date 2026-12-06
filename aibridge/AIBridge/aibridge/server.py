"""Localhost JSON-RPC server (newline-delimited JSON); tools run on the Qt main thread, one at a time."""
import collections
import importlib
import json
import os
import pkgutil
import sys
import time
import traceback

import FreeCAD

from . import registry, replay

PARAM = "User parameter:BaseApp/Preferences/Mod/AIBridge"
DEFAULT_PORT = 47800
_NO_RECORD = ("tools", "help", "ping")
_server = None


def log(msg):
    FreeCAD.Console.PrintLog("AIBridge: %s\n" % msg)


def load_tools():
    """Import every module in aibridge.tools so tools self-register; one bad module never blocks the rest."""
    from . import tools
    loaded, failed = [], {}
    for m in pkgutil.iter_modules(tools.__path__):
        try:
            importlib.import_module("%s.%s" % (tools.__name__, m.name))
            loaded.append(m.name)
        except Exception:
            failed[m.name] = traceback.format_exc()
            log("tool module %s failed:\n%s" % (m.name, failed[m.name]))
    try:
        from . import bimfast
        bimfast.install()
    except Exception:
        failed["bimfast"] = traceback.format_exc()
    return loaded, failed


def dispatch(req):
    """Run one request dict, return the response dict. Pure Python so tests can call it directly."""
    rid = req.get("id") if isinstance(req, dict) else None
    if not isinstance(req, dict) or "tool" not in req:
        return {"id": rid, "result": {"ok": False, "error": "request must be {\"id\",\"tool\",\"args\"}"}}
    name, args = req["tool"], req.get("args") or {}
    if isinstance(name, str) and name.startswith("_pipe_"):   # the window <-> hidden worker FreeCAD
        from . import pipeline
        res = (pipeline.worker_request if pipeline.WORKER else pipeline.gui_request)(name, args)
        return {"id": rid, "result": res}
    registry.ensure()
    if not isinstance(args, dict):
        return {"id": rid, "result": {"ok": False, "error": "args must be an object"}}
    if name == "ping":
        return {"id": rid, "result": {"ok": True, "summary": "pong", "version": ".".join(FreeCAD.Version()[:3]),
                                      "doc": FreeCAD.ActiveDocument.Name if FreeCAD.ActiveDocument else None}}
    if name == "tools":
        return {"id": rid, "result": {"ok": True, "tools": registry.listing()}}
    if name == "help":
        t = registry.listing().get(args.get("tool"))
        if t:
            from . import tooldocs
            res = {"ok": True, "tool": args.get("tool"), **t}
            if tooldocs.for_tool(args.get("tool")):
                res["meaning"] = tooldocs.for_tool(args.get("tool"))
        else:
            res = {"ok": False, "error": "unknown tool %r" % args.get("tool"), "hint": "use 'tools' to list"}
        return {"id": rid, "result": res}
    if name not in registry.TOOLS:
        return {"id": rid, "result": {"ok": False, "error": "unknown tool %r" % name, "hint": "use 'tools' to list"}}
    spec = registry.TOOLS[name]
    bad = [k for k in args if k not in spec["args"]]
    miss = [k for k in spec["required"] if k not in args]
    if bad or miss:
        res = {"ok": False, "error": "bad args: unknown %s, missing %s" % (bad, miss),
               "hint": "args: " + ", ".join(spec["args"])}
    else:
        d0 = FreeCAD.ActiveDocument
        before = replay.undo_before(d0)
        t0 = time.time()
        try:
            res = registry.call(name, args)
        except Exception as e:
            res = {"ok": False, "error": "%s: %s" % (type(e).__name__, e), "ms": int((time.time() - t0) * 1000)}
        if not name.startswith("replay_"):
            d1 = FreeCAD.ActiveDocument
            replay.record(name, args, res, spec["mutates"], before if d1 is d0 else 0, d1)
    return {"id": rid, "result": res}


def handle_line(line):
    try:
        req = json.loads(line)
    except ValueError as e:
        return {"id": None, "result": {"ok": False, "error": "bad JSON: %s" % e}}
    from . import replay
    # while the timeline replays, steps from the AI's worker still queue (dropping one would lose it) and the
    # worker may ask how far the window is; everything else waits
    quiet = isinstance(req, dict) and (req.get("tool") == "_pipe_step" or (
        req.get("tool") == "_pipe_gui" and (req.get("args") or {}).get("tool") == "window_status"))
    if replay.BUSY[0] and isinstance(req, dict) and req.get("tool") not in ("ping", "tools", "help") and not quiet:
        return {"id": req.get("id"), "result": {"ok": False, "error": "the step timeline is replaying right now",
                                                "hint": "try again in a few seconds"}}
    show = None
    registry.ensure()
    from . import pipeline
    if pipeline.WORKER and isinstance(req, dict) and not str(req.get("tool", "")).startswith("_pipe_"):
        try:
            return pipeline.worker_call(req, dispatch)   # hidden worker: run, check, hand the result to the window
        except Exception as e:
            log(traceback.format_exc())
            return {"id": req.get("id"), "result": {"ok": False, "error": "%s: %s" % (type(e).__name__, e)}}
    if isinstance(req, dict) and registry.TOOLS.get(req.get("tool"), {}).get("mutates"):
        from . import showcase  # the user watches each AI change being made, step by step
        show = showcase.before(req["tool"], req.get("args") or {})
    try:
        out = dispatch(req)
        if show:
            showcase.after(show, out.get("result") or {})
        return out
    except Exception as e:
        log(traceback.format_exc())
        return {"id": req.get("id") if isinstance(req, dict) else None,
                "result": {"ok": False, "error": "%s: %s" % (type(e).__name__, e)}}
    finally:
        _after_call()


def _after_call():
    """A bridge call may have moved the timeline, the stage or the view: push it to the GUI (nothing polls)."""
    replay.changed()
    pulse = sys.modules.get("acadfeel.pulse")  # AutoCAD Feel, when loaded: ribbon/prompt follow the change
    if pulse is not None and FreeCAD.GuiUp:
        try:
            pulse.kick()
        except Exception:
            pass


class Server:
    def __init__(self, port):
        from PySide import QtCore, QtNetwork
        self.srv = QtNetwork.QTcpServer()
        self.port = port
        self.bufs = {}
        self.pending = collections.deque()
        self.busy = False
        ok = self.srv.listen(QtNetwork.QHostAddress(QtNetwork.QHostAddress.LocalHost), port)
        if not ok:
            raise RuntimeError("cannot listen on 127.0.0.1:%d: %s" % (port, self.srv.errorString()))
        self.srv.newConnection.connect(self._accept)

    def _accept(self):
        while self.srv.hasPendingConnections():
            s = self.srv.nextPendingConnection()
            self.bufs[s] = b""
            s.readyRead.connect(lambda s=s: self._read(s))
            s.disconnected.connect(lambda s=s: self.bufs.pop(s, None))

    def _read(self, s):
        self.bufs[s] = self.bufs.get(s, b"") + bytes(s.readAll())
        *lines, self.bufs[s] = self.bufs[s].split(b"\n")
        for ln in lines:
            if ln.strip():
                self.pending.append((s, ln))
        self._drain()

    def _drain(self):
        if self.busy:
            return
        self.busy = True
        try:
            while self.pending:
                s, ln = self.pending.popleft()
                out = json.dumps(handle_line(ln.decode("utf-8", "replace")), default=str).encode() + b"\n"
                if s in self.bufs:
                    s.write(out)
                    s.flush()
        finally:
            self.busy = False

    def stop(self):
        self.srv.close()


# each undo step keeps the changed shapes: ~1.4 MB a step on the G+3 house (~68 MB before bimfast's storey fix),
# so 50 steps hold ~70 MB; the timeline rebuilds anything older
UNDO_STEPS = 50
WORKER_UNDO_STEPS = 10   # the window keeps the long timeline


def start(port=None):
    global _server
    if _server is not None:
        return _server
    p = FreeCAD.ParamGet(PARAM)
    from . import pipeline
    if pipeline.WORKER:
        port = int(os.environ["AIBRIDGE_PORT"])   # the window chose it and waits for it
    # AIBRIDGE_WINDOW_PORT: a test instance keeps its window port away from the person's own FreeCAD
    port = port or int(os.environ.get("AIBRIDGE_WINDOW_PORT") or 0) or p.GetInt("Port", DEFAULT_PORT)
    doc_p = FreeCAD.ParamGet("User parameter:BaseApp/Preferences/Document")
    want = WORKER_UNDO_STEPS if pipeline.WORKER else UNDO_STEPS
    if doc_p.GetInt("MaxUndoSize", 20) != want:  # the name FreeCAD reads; step timelines walk undo/redo
        doc_p.SetInt("MaxUndoSize", want)
    registry._LOADER[0] = load_tools  # tool modules load on the first call (~0.4 s), not during start-up
    err = None
    for p_try in range(port, port + 10):  # a second FreeCAD gets the next free port, not someone else's model
        try:
            _server = Server(p_try)
            port = p_try
            break
        except Exception as e:
            err = e
    if _server is None:
        log("server start failed: %s" % err)
        return None
    os.environ["AIBRIDGE_PORT"] = str(port)  # fcad started by this FreeCAD's chat talks to this FreeCAD
    log("listening on 127.0.0.1:%d (tools load on first use)" % port)
    return _server
