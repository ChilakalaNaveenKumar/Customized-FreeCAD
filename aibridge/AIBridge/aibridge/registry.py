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


REPLAYING = [0]  # >0 while replay_apply / rebuild re-run recorded steps


def obj(ref):
    """Resolve an object by Label or Name (exact), raising a helpful error otherwise."""
    if not isinstance(ref, str):
        if hasattr(ref, "TypeId") and hasattr(ref, "Document"):
            return ref
        d = FreeCAD.ActiveDocument
        names = [x.Label for x in d.Objects][:20] if d else []
        raise ToolFailed("%r is not an object label or name" % (ref,), "give a label as text; existing: %s" % ", ".join(names))
    d = FreeCAD.ActiveDocument
    if d is None:
        raise ToolFailed("no active document", "call new_doc or open_doc first")
    if not d.getObjectsByLabel(ref) and not d.getObject(ref) and ref.strip() != ref:
        ref = ref.strip()
    # visible Label wins over internal Name (they can cross: Label "Wall002" may be Name "Wall001")
    hits = d.getObjectsByLabel(ref)
    o = hits[0] if hits else d.getObject(ref)
    if o is None and REPLAYING[0]:
        # a re-run step may name an object by its old internal Name (Roof002); the re-made one is Roof/Roof001
        import re
        base = re.sub(r"\d+$", "", ref)
        same = [x for x in d.Objects if re.sub(r"\d+$", "", x.Name) == base]
        if len(same) == 1:
            o = same[0]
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
            _seed_style(d)
            style = units.scope(d, kw)
            bad_before = broken(d) if mutates else set()
            if mutates:
                d.openTransaction("AI: " + name)
            try:
                res = fn(**kw) or {}
                if mutates:
                    d.recompute()
                if res.get("ok", True) is False:
                    extra = {k: v for k, v in res.items() if k not in ("ok", "error", "hint")}
                    raise ToolFailed(res.get("error", "failed"), res.get("hint"), extra)
                if mutates:
                    # never keep a change that leaves the model broken: it would be saved and replayed as a step
                    new_bad = {k: v for k, v in broken(d).items() if k not in bad_before}
                    if new_bad:
                        raise ToolFailed("the change left %d object(s) broken: %s" % (len(new_bad), "; ".join(
                            "%s (%s)" % kv for kv in list(new_bad.items())[:4])),
                            "it was undone; adjust the input (sizes, references, closed outline) and try again")
                if mutates:
                    d.commitTransaction()
                    if FreeCAD.GuiUp and name not in ("palette", "finish"):
                        try:  # a wall that changed shape loses its per-side colours: put them back
                            from .tools import finish
                            finish.refresh(d)
                        except Exception:
                            pass
                        try:  # a live Blender window follows the model
                            from .tools import render as _render
                            _render.live_update()
                        except Exception:
                            pass
                res.setdefault("ok", True)
            except Exception as e:
                if mutates:
                    d.abortTransaction()
                    d.recompute()
                hint = getattr(e, "hint", None)
                msg = str(e)
                res = {"ok": False, "error": msg if msg.startswith(("ToolFailed:", "LookupError:")) else "%s: %s" % (type(e).__name__, msg)}
                res.update(getattr(e, "extra", None) or {})
                if hint:
                    res["hint"] = hint
                elif isinstance(e, TypeError) and "argument" in str(e):
                    sig = inspect.signature(fn)
                    res["hint"] = "%s takes: %s (see: fcad help %s)" % (name, ", ".join(sig.parameters), name)
                elif isinstance(e, units.UnitError):
                    res["hint"] = "give units, e.g. '1.2m', '900mm', \"4'6\\\"\""
                FreeCAD.Console.PrintLog("AI tool %s failed: %s\n" % (name, traceback.format_exc()))
            finally:
                units.restore(style)
            res["ms"] = int((time.time() - t0) * 1000)
            return res
        sig = inspect.signature(fn)
        req = [k for k, p in sig.parameters.items() if p.default is inspect._empty]
        TOOLS[name] = {"fn": run, "module": fn.__module__, "summary": summary, "mutates": mutates, "required": req,
                       "args": {k: (None if p.default is inspect._empty else p.default) for k, p in sig.parameters.items()}}
        return run
    return deco


def _seed_style(d):
    """A reopened model answers in the units its steps were given in (feet stay feet after reopening)."""
    key = getattr(d, "Name", None)
    if key is None or key in units._LAST:
        return
    try:
        from . import replay
        for st in reversed(replay.steps(d)):
            t = list(units._texts(st.get("args") or {}))
            imp = any(units._IMP_TOK.search(x) for x in t)
            met = any(units._MET_TOK.search(x) for x in t)
            if imp != met:
                units._LAST[key] = imp
                return
    except Exception:
        pass
    units._LAST.setdefault(key, False)


def broken(d):
    """{label: reason} for objects FreeCAD marks Invalid/Error or whose shape is not valid."""
    out = {}
    if d is None:
        return out
    for o in d.Objects:
        st = o.State
        if "Invalid" in st or "Error" in st:
            msg = ""
            try:
                msg = o.getStatusString()
            except Exception:
                pass
            out[o.Label] = msg or "/".join(x for x in st if x in ("Invalid", "Error"))
            continue
        sh = getattr(o, "Shape", None)
        try:
            if sh is None or sh.isNull():
                continue
            key = (d.Name, o.Name)
            bb = sh.BoundBox  # some objects hand out a fresh copy on every read: fingerprint the geometry instead
            h = (round(bb.XMin, 4), round(bb.YMin, 4), round(bb.ZMin, 4), round(bb.XMax, 4), round(bb.YMax, 4),
                 round(bb.ZMax, 4), sh.ShapeType, str(sh.Placement))
            hit = _VALID.get(key)
            if hit is None or hit[0] != h:   # the geometry check is slow: redo it only when the shape changed
                hit = (h, sh.isValid())
                _VALID[key] = hit
            if not hit[1]:
                out[o.Label] = "invalid shape"
        except Exception:
            pass
    return out


_VALID = {}  # (doc, object) -> (shape hash, isValid)


class ToolFailed(Exception):
    def __init__(self, msg, hint=None, extra=None):
        super().__init__(msg)
        self.hint = hint
        self.extra = extra


def call(name, args=None):
    if name not in TOOLS:
        return {"ok": False, "error": "unknown tool %r" % name, "hint": "use 'tools' to list"}
    return TOOLS[name]["fn"](**(args or {}))


def listing():
    return {n: {"summary": t["summary"], "args": t["args"], "required": t["required"], "mutates": t["mutates"]} for n, t in sorted(TOOLS.items())}
