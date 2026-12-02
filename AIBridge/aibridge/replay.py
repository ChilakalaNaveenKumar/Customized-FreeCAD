"""Action log (steps.jsonl + thumbs) and undo/redo-based goto for the AI bridge."""
import datetime
import json
import os
import shutil

import FreeCAD

ROOT = os.path.expanduser("~/workarea/ai-cad/replays")
_counters = {}


def _log(msg):
    FreeCAD.Console.PrintLog("AIBridge replay: %s\n" % msg)


def replay_dir(doc):
    if doc.FileName:
        base = os.path.splitext(os.path.basename(doc.FileName))[0]
        return os.path.join(os.path.dirname(doc.FileName), base + ".aireplay")
    return os.path.join(ROOT, doc.Name)


def steps(doc):
    p = os.path.join(replay_dir(doc), "steps.jsonl")
    out = []
    if os.path.exists(p):
        with open(p) as f:
            for line in f:
                try:
                    out.append(json.loads(line))
                except ValueError:
                    pass
    return out


def _next_n(doc, d):
    key = (doc.Name, d)
    if key not in _counters:
        _counters[key] = max([s["n"] for s in steps(doc)] or [0])
    _counters[key] += 1
    return _counters[key]


def _gui_view():
    try:
        import FreeCADGui as Gui
        gd = Gui.ActiveDocument
        return Gui, (gd.ActiveView if gd else None)
    except Exception:
        return None, None


def _camera():
    Gui, v = _gui_view()
    try:
        return v.getCamera() if v is not None else None
    except Exception:
        return None


def _context():
    Gui, v = _gui_view()
    wb, sel = None, []
    try:
        wb = Gui.activeWorkbench().name()
        sel = [o.Name for o in Gui.Selection.getSelection()]
    except Exception:
        pass
    return wb, sel


def _thumb(path):
    Gui, v = _gui_view()
    if v is None or not hasattr(v, "saveImage"):
        return False
    try:
        Gui.updateGui()
        os.makedirs(os.path.dirname(path), exist_ok=True)
        v.saveImage(path, 640, 400)
        return os.path.exists(path)
    except Exception as e:
        _log("thumbnail failed: %s" % e)
        return False


def undo_before(doc):
    return doc.UndoCount if doc is not None else 0


def record(tool, args, result, mutates, undo_before_count, doc=None):
    """Append one step for a finished tool call; returns the step dict (or None without a doc)."""
    doc = doc or FreeCAD.ActiveDocument
    if doc is None:
        return None
    try:
        d = replay_dir(doc)
        os.makedirs(d, exist_ok=True)
        n = _next_n(doc, d)
        wb, sel = _context()
        names = list(doc.UndoNames)
        step = {"n": n, "t": datetime.datetime.now().isoformat(timespec="seconds"), "tool": tool,
                "args": args, "result": result, "ms": result.get("ms"),
                "undo_name": names[0] if names else None, "undo_before": undo_before_count,
                "undo_count": doc.UndoCount, "camera": _camera(), "workbench": wb, "selection": sel}
        if mutates and _thumb(os.path.join(d, "thumbs", "%04d.png" % n)):
            step["thumb"] = "thumbs/%04d.png" % n
        with open(os.path.join(d, "steps.jsonl"), "a") as f:
            f.write(json.dumps(step, default=str) + "\n")
        return step
    except Exception as e:
        _log("record failed: %s" % e)
        return None


def fresh(doc):
    """New unsaved doc: set aside any older replay folder with the same name."""
    d = replay_dir(doc)
    if not doc.FileName and os.path.isdir(d):
        os.rename(d, d + ".old-" + datetime.datetime.now().strftime("%Y%m%d%H%M%S"))
    for k in [k for k in _counters if k[0] == doc.Name]:
        _counters.pop(k)


def relocate(doc, old_dir):
    """After save-as: move an existing replay folder next to the saved file."""
    new = replay_dir(doc)
    if not old_dir or old_dir == new or not os.path.isdir(old_dir):
        return new
    os.makedirs(new, exist_ok=True)
    for name in os.listdir(old_dir):
        dst = os.path.join(new, name)
        if not os.path.exists(dst):
            shutil.move(os.path.join(old_dir, name), dst)
    shutil.rmtree(old_dir, ignore_errors=True)
    for k in [k for k in _counters if k[0] == doc.Name]:
        _counters.pop(k)
    return new


def goto(doc, n):
    """Move doc to the state right after step n (n=0: before the first step) via undo/redo."""
    st = steps(doc)
    if not st:
        return {"ok": False, "error": "no recorded steps for this document"}
    by_n = {s["n"]: s for s in st}
    if n == 0:
        target, name = st[0]["undo_before"], None
    elif n in by_n:
        target, name = by_n[n]["undo_count"], by_n[n]["undo_name"]
    else:
        return {"ok": False, "error": "no step %s" % n, "hint": "steps 1..%d" % st[-1]["n"]}
    moved = 0
    while doc.UndoCount > target:
        top = doc.UndoNames[0] if doc.UndoNames else ""
        if not top.startswith("AI: "):
            return {"ok": False, "error": "stopped: undo stack top %r is not an AI step (manual edit?)" % top,
                    "moved": moved, "hint": "undo/redo manually or replay later"}
        doc.undo()
        moved -= 1
    while doc.UndoCount < target:
        if not doc.RedoCount:
            return {"ok": False, "error": "stopped: redo stack empty before reaching step %d" % n, "moved": moved,
                    "hint": "history was branched or document reopened"}
        top = doc.RedoNames[0] if doc.RedoNames else ""
        if not top.startswith("AI: "):
            return {"ok": False, "error": "stopped: redo top %r is not an AI step" % top, "moved": moved}
        doc.redo()
        moved += 1
    if name and (not doc.UndoNames or doc.UndoNames[0] != name):
        return {"ok": False, "error": "state mismatch: stack top %r != %r" % (doc.UndoNames[0] if doc.UndoNames else None, name),
                "moved": moved, "hint": "history was branched since that step"}
    cam = by_n[n]["camera"] if n in by_n else st[0]["camera"]
    Gui, v = _gui_view()
    if cam and v is not None:
        try:
            v.setCamera(cam)
        except Exception as e:
            _log("setCamera failed: %s" % e)
    doc.recompute()
    return {"ok": True, "summary": "at step %d (%s)" % (n, name or "start"), "moved": moved}
