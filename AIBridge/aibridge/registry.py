"""@tool registry: one transaction per call, post-check, compact result, auto-undo on failure."""
import functools
import inspect
import time
import traceback

import FreeCAD

from . import units

TOOLS = {}


def doc():
    d = FreeCAD.ActiveDocument
    if d is None:
        d = FreeCAD.newDocument("Untitled")
    if d.UndoMode == 0:
        d.UndoMode = 1
    return d


def obj(ref):
    """Resolve an object by Label or Name (exact), raising a helpful error otherwise."""
    if not isinstance(ref, str):
        return ref
    d = doc()
    # visible Label wins over internal Name (they can cross: Label "Wall002" may be Name "Wall001")
    hits = d.getObjectsByLabel(ref)
    o = hits[0] if hits else d.getObject(ref)
    if o is None:
        names = [x.Label for x in d.Objects][:20]
        raise LookupError("no object %r; existing: %s" % (ref, ", ".join(names)))
    return o


def tool(name, summary, mutates=True):
    """Register fn as an AI tool. mutates=False for read-only tools (no transaction)."""
    def deco(fn):
        @functools.wraps(fn)
        def run(**kw):
            d = doc() if mutates else FreeCAD.ActiveDocument
            t0 = time.time()
            if mutates:
                d.openTransaction("AI: " + name)
            try:
                res = fn(**kw) or {}
                if mutates:
                    d.recompute()
                if res.get("ok", True) is False:
                    raise ToolFailed(res.get("error", "failed"), res.get("hint"))
                if mutates:
                    d.commitTransaction()
                res.setdefault("ok", True)
            except Exception as e:
                if mutates:
                    d.abortTransaction()
                    d.recompute()
                hint = getattr(e, "hint", None)
                res = {"ok": False, "error": "%s: %s" % (type(e).__name__, e)}
                if hint:
                    res["hint"] = hint
                elif isinstance(e, units.UnitError):
                    res["hint"] = "give units, e.g. '1.2m', '900mm', \"4'6\\\"\""
                FreeCAD.Console.PrintLog("AI tool %s failed: %s\n" % (name, traceback.format_exc()))
            res["ms"] = int((time.time() - t0) * 1000)
            return res
        sig = inspect.signature(fn)
        req = [k for k, p in sig.parameters.items() if p.default is inspect._empty]
        TOOLS[name] = {"fn": run, "summary": summary, "mutates": mutates, "required": req,
                       "args": {k: (None if p.default is inspect._empty else p.default) for k, p in sig.parameters.items()}}
        return run
    return deco


class ToolFailed(Exception):
    def __init__(self, msg, hint=None):
        super().__init__(msg)
        self.hint = hint


def call(name, args=None):
    if name not in TOOLS:
        return {"ok": False, "error": "unknown tool %r" % name, "hint": "use 'tools' to list"}
    return TOOLS[name]["fn"](**(args or {}))


def listing():
    return {n: {"summary": t["summary"], "args": t["args"], "required": t["required"], "mutates": t["mutates"]} for n, t in sorted(TOOLS.items())}
