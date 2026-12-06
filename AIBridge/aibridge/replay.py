"""Action log (steps.jsonl + thumbs) and undo/redo-based goto for the AI bridge."""
import datetime
import json
import os
import shutil
import sys
import time

import FreeCAD

# where unsaved models keep their timeline; a test instance points it away from the person's own folder
ROOT = os.path.expanduser(os.environ.get("AIBRIDGE_REPLAY_DIR") or "~/workarea/ai-cad/replays")
_counters = {}
_tokens = {}      # doc.Name -> token of the currently open instance
_undone = {}      # token -> steps undone with Ctrl+Z / undo, newest last
_quiet = [0]      # >0 while goto walks the undo stack itself
# no picture per step while the window fast-forwards, nor ever in the hidden worker (nobody sees its timeline)
NO_THUMB = [bool(os.environ.get("AIBRIDGE_WORKER"))]
BUSY = [0]        # >0 while goto / rebuild / replay_apply run: outside RPCs are refused, thumbnails don't pump events
_dirs = {}        # token -> replay folder last used (Save As from the GUI moves it next to the file)
_rpc_at = [0.0]   # when a bridge call (fcad, the chat's brief, a bench) last started or finished
RPC_QUIET = 2.5   # seconds the panel's own timeline controls wait after a bridge call before moving the model


def token(doc):
    """One token per opened document instance (renewed when a document of that name is created/opened)."""
    t = _tokens.get(doc.Name)
    if t is None:
        t = _tokens[doc.Name] = "%x" % int(datetime.datetime.now().timestamp() * 1e6)
    return t


def _rewrite(doc, st):
    d = replay_dir(doc)
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, "steps.jsonl"), "w") as f:
        for s in st:
            f.write(json.dumps(s, default=str) + "\n")
    _counters[(doc.Name, d)] = max([s["n"] for s in st] or [0])


_SNAP = ("steps.jsonl", "pending.json", "state.json", "idmap.json")


def snapshot(doc):
    """The file was saved: remember the timeline that matches it."""
    d = replay_dir(doc)
    for n in _SNAP:
        if os.path.exists(os.path.join(d, n)):
            shutil.copy(os.path.join(d, n), os.path.join(d, n + ".saved"))


def restore_snapshot(doc):
    """The file was opened: the timeline on disk may be newer than the file (closed without saving)."""
    d = replay_dir(doc)
    if not os.path.exists(os.path.join(d, "steps.jsonl.saved")):
        return False
    for n in _SNAP:
        src = os.path.join(d, n + ".saved")
        if os.path.exists(src):
            shutil.copy(src, os.path.join(d, n))
        elif os.path.exists(os.path.join(d, n)):
            os.remove(os.path.join(d, n))
    _counters.pop((doc.Name, d), None)
    return True


LISTENERS = []    # called (once, on the event loop) after anything that can change a timeline or the active doc
_due = [False]


def changed(*_a):
    """The timeline or the active document may have changed: tell the panel, coalesced; no polling."""
    if not LISTENERS or _due[0] or not FreeCAD.GuiUp:
        return
    _due[0] = True
    from PySide import QtCore
    QtCore.QTimer.singleShot(0, _notify)


def _notify():
    _due[0] = False
    for fn in list(LISTENERS):
        try:
            fn()
        except Exception as e:
            _log("listener failed: %s" % e)


class _Observer:
    """Undo/redo done outside replay.goto (Ctrl+Z, the undo tool) takes the step off / back on the timeline;
    saving snapshots the timeline, opening restores the snapshot that matches the file."""

    def slotFinishSaveDocument(self, doc, path):
        if os.path.abspath(path) != os.path.abspath(doc.FileName or ""):
            return      # a copy (hand-over to the AI's worker, autosave, peek): the model itself was not saved
        try:
            relocate(doc, _dirs.get(token(doc)))
            if os.path.isdir(replay_dir(doc)):
                snapshot(doc)
        except Exception as e:
            _log("snapshot failed: %s" % e)
        changed()

    def slotCreatedDocument(self, doc):
        _tokens.pop(doc.Name, None)
        changed()

    def slotDeletedDocument(self, doc):
        _tokens.pop(doc.Name, None)
        changed()

    def slotActivateDocument(self, doc):
        changed()

    def slotUndoDocument(self, doc):
        changed()
        if _quiet[0]:
            return
        if rewound_at(doc) is not None:
            sync_state(doc)  # Ctrl+Z while viewing an earlier step: follow the model
            return
        st = steps(doc)
        if st and st[-1].get("sess") == token(doc) and st[-1].get("undo_count") == doc.UndoCount + 1:
            _undone.setdefault(token(doc), []).append(st.pop())
            _rewrite(doc, st)

    def slotRedoDocument(self, doc):
        changed()
        if _quiet[0]:
            return
        if rewound_at(doc) is not None:
            sync_state(doc)
            return
        stack = _undone.get(token(doc))
        # the redone transaction must be that AI step, not a manual edit that happens to land on the same count
        if stack and stack[-1].get("undo_count") == doc.UndoCount and doc.UndoNames and doc.UndoNames[0] == stack[-1].get("undo_name"):
            st = steps(doc)
            s = stack.pop()
            s["n"] = (st[-1]["n"] if st else 0) + 1
            _rewrite(doc, st + [s])


_observer = _Observer()
try:
    FreeCAD.removeDocumentObserver(_observer)
except Exception:
    pass
FreeCAD.addDocumentObserver(_observer)


def _log(msg):
    FreeCAD.Console.PrintLog("AIBridge replay: %s\n" % msg)


def replay_dir(doc):
    if doc.FileName:
        base = os.path.splitext(os.path.basename(doc.FileName))[0]
        return os.path.join(os.path.dirname(doc.FileName), base + ".aireplay")
    # one folder per open instance: a new "Unnamed" must not inherit an older Unnamed's steps
    return os.path.join(ROOT, "%s-%s" % (doc.Name, token(doc)))


_seen = set()


def _ensure(doc):
    """First look at a document: an opened file gets the timeline snapshot taken when it was saved."""
    t = token(doc)
    if t in _seen:
        return
    _seen.add(t)
    _dirs.setdefault(t, replay_dir(doc))
    if doc.FileName:
        try:
            restore_snapshot(doc)
        except Exception as e:
            _log("restore failed: %s" % e)


def steps(doc):
    _ensure(doc)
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
        if not BUSY[0]:
            Gui.updateGui()
        os.makedirs(os.path.dirname(path), exist_ok=True)
        v.saveImage(path, 640, 400)
        return os.path.exists(path)
    except Exception as e:
        _log("thumbnail failed: %s" % e)
        return False


def _jpath(doc, name):
    return os.path.join(replay_dir(doc), name)


def _jread(doc, name, default):
    try:
        with open(_jpath(doc, name)) as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def _jwrite(doc, name, val):
    os.makedirs(replay_dir(doc), exist_ok=True)
    with open(_jpath(doc, name), "w") as f:
        json.dump(val, f, default=str)


def rewound_at(doc):
    """Step the user went back to (None when at the end of history)."""
    _ensure(doc)
    return _jread(doc, "state.json", {}).get("at")


def pending(doc):
    """Later steps set aside by an edit made at an earlier step, waiting for replay_apply."""
    _ensure(doc)
    return _jread(doc, "pending.json", [])


def branch(doc, at):
    """An edit was made at step `at`: archive the file, keep steps <= at, park later steps as pending."""
    d = replay_dir(doc)
    st = steps(doc)
    later = [s for s in st if s["n"] > at]
    arch = os.path.join(d, "history", datetime.datetime.now().strftime("%Y%m%d-%H%M%S-%f"))
    os.makedirs(os.path.join(arch, "thumbs"), exist_ok=True)
    src = os.path.join(d, "steps.jsonl")
    if os.path.exists(src):
        shutil.copy(src, os.path.join(arch, "steps.jsonl"))
    for s in later:
        if s.get("thumb") and os.path.exists(os.path.join(d, s["thumb"])):
            shutil.move(os.path.join(d, s["thumb"]), os.path.join(arch, s["thumb"]))
            s["thumb"] = os.path.relpath(os.path.join(arch, s["thumb"]), d)
    with open(src, "w") as f:
        for s in st:
            if s["n"] <= at:
                f.write(json.dumps(s, default=str) + "\n")
    _jwrite(doc, "pending.json", later + pending(doc))
    _jwrite(doc, "state.json", {})
    _counters[(doc.Name, d)] = at
    return later


def undo_before(doc):
    _rpc_at[0] = time.time()  # server.dispatch calls this before every tool
    return doc.UndoCount if doc is not None else 0


def _stack_has(module, func=None):
    f = sys._getframe(1)
    while f is not None:
        if f.f_globals.get("__name__") == module and (func is None or f.f_code.co_name == func):
            return True
        f = f.f_back
    return False


def panel_blocked():
    """Why the AI panel (Play, slider, step buttons) may not move the model now, or None.
    An AI driving the bridge from outside the panel must never find the timeline moved under it."""
    if _stack_has("aibridge.server", "dispatch"):
        return "an AI tool call is running"
    pl = __import__("sys").modules.get("aibridge.pipeline")
    if pl is not None and pl.PIPE is not None and (pl.PIPE.pending() or pl.PIPE.applying):
        return "the AI's last steps are still landing in the model"
    ago = time.time() - _rpc_at[0]
    if ago < RPC_QUIET:
        return "an AI tool call ran %.1f s ago" % max(ago, 0)
    return None


def record(tool, args, result, mutates, undo_before_count, doc=None):
    """Append one step for a finished tool call; returns the step dict (or None without a doc)."""
    _rpc_at[0] = time.time()
    doc = doc or FreeCAD.ActiveDocument
    if doc is None:
        return None
    if not (mutates or tool in ("new_doc", "open_doc")) or not result.get("ok"):
        return None  # the timeline holds model changes only; reads and failed calls stay in the chat
    if tool == "open_doc" and steps(doc):
        return None  # reopening a file with a timeline is not a new step
    try:
        at = rewound_at(doc)
        if at is not None:
            if not mutates or not result.get("ok"):
                return None  # reads/failures while rewound don't belong on the timeline
            branch(doc, at)
        _undone.pop(token(doc), None)  # a new change ends redo
        d = replay_dir(doc)
        os.makedirs(d, exist_ok=True)
        _dirs[token(doc)] = d
        n = _next_n(doc, d)
        wb, sel = _context()
        names = list(doc.UndoNames)
        # a call that left no undo entry must not claim the entry of the step before it (at the cap the count stays)
        cap = FreeCAD.ParamGet("User parameter:BaseApp/Preferences/Document").GetInt("MaxUndoSize", 20)
        made = bool(names) and (doc.UndoCount > undo_before_count or doc.UndoCount >= cap)
        step = {"n": n, "t": datetime.datetime.now().isoformat(timespec="seconds"), "tool": tool,
                "args": args, "result": result, "ms": result.get("ms"),
                "undo_name": names[0] if made else None, "undo_before": undo_before_count,
                "undo_count": doc.UndoCount, "camera": _camera(), "workbench": wb, "selection": sel,
                "sess": token(doc)}
        if mutates and not NO_THUMB[0] and _thumb(os.path.join(d, "thumbs", "%04d.png" % n)):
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


def copy_to(doc, fcstd, src=None):
    """A copy of the model was written to fcstd (save copy, autosave): its timeline goes beside it, as saved.
    src = the timeline folder (pass it when calling off the main thread; doc is then not touched)."""
    src = src or replay_dir(doc)
    if not os.path.isdir(src):
        return None
    dst = os.path.splitext(fcstd)[0] + ".aireplay"
    if os.path.abspath(dst) == os.path.abspath(src):
        return dst
    tmp = dst + ".part"
    shutil.rmtree(tmp, ignore_errors=True)
    shutil.copytree(src, tmp, ignore=shutil.ignore_patterns("*.saved", "*.overwritten-*"))
    for n in _SNAP:
        if os.path.exists(os.path.join(tmp, n)):
            shutil.copy(os.path.join(tmp, n), os.path.join(tmp, n + ".saved"))
    shutil.rmtree(dst, ignore_errors=True)
    os.replace(tmp, dst)
    return dst


def relocate(doc, old_dir):
    """After save-as: bring the replay folder next to the saved file. An existing folder there (saving over a
    file) is archived, never merged; a folder that belongs to another saved file is copied, not moved."""
    new = replay_dir(doc)
    _dirs[token(doc)] = new
    if not old_dir or os.path.abspath(old_dir) == os.path.abspath(new) or not os.path.isdir(old_dir):
        return new
    if os.path.isdir(new):
        os.rename(new, new + ".overwritten-" + datetime.datetime.now().strftime("%Y%m%d-%H%M%S-%f"))
    owner = old_dir[:-len(".aireplay")] + ".FCStd" if old_dir.endswith(".aireplay") else None
    if owner and os.path.exists(owner):
        shutil.copytree(old_dir, new)
    else:
        shutil.move(old_dir, new)
    for k in [k for k in _counters if k[0] == doc.Name]:
        _counters.pop(k)
    return new


def sync_state(doc):
    """Point state.json at the step the model is really at (after Ctrl+Z / Ctrl+Y or a goto that stopped early)."""
    st = steps(doc)
    ai = _ai_steps(st)
    if not ai:
        return None
    back = 0
    for nm in (doc.RedoNames or []):
        if not nm.startswith("AI: "):
            break
        back += 1
    if back > len(ai):
        return None
    n = ai[-back - 1]["n"] if back < len(ai) else 0
    if not back:
        n = st[-1]["n"]
    _jwrite(doc, "state.json", {"at": n} if st and n < st[-1]["n"] else {})
    return n


def goto(doc, n):
    """Move doc to the state right after step n (n=0: before the first step) via undo/redo."""
    if _stack_has("aibridge.chat"):
        why = panel_blocked()
        if why:  # the panel stops Play on a refused goto
            return {"ok": False, "code": "ai_busy", "error": "the timeline stays put: %s" % why,
                    "hint": "wait until the AI is done, then move the slider again"}
    _quiet[0] += 1
    BUSY[0] += 1
    try:
        r = _goto(doc, n)
        if not r.get("ok") and r.get("moved"):
            r["at"] = sync_state(doc)  # stopped part-way: the timeline shows where the model really is
        return r
    finally:
        _quiet[0] -= 1
        BUSY[0] -= 1


def _ai_steps(st):
    from . import registry
    registry.ensure()
    return [s for s in st if registry.TOOLS.get(s["tool"], {}).get("mutates")]


def _goto(doc, n):
    st = steps(doc)
    if not st:
        return {"ok": False, "error": "no recorded steps for this document"}
    by_n = {s["n"]: s for s in st}
    if n != 0 and n not in by_n:
        return {"ok": False, "error": "no step %s" % n, "hint": "steps 1..%d" % st[-1]["n"]}
    name = by_n[n]["undo_name"] if n in by_n else None
    # undo counters only mean something for steps made since this file was opened
    at = rewound_at(doc)
    cur = st[-1]["n"] if at is None else at
    lo, hi, tok = max(1, min(n, cur)), max(n, cur), token(doc)
    if n != cur and any(s.get("sess") != tok for s in st if lo <= s["n"] <= hi):
        return {"ok": False, "code": "history_gone",
                "error": "steps %d-%d were made before the file was last opened; undo can't reach them" % (lo, hi),
                "hint": "replay_goto n=%d rebuild=1 rebuilds that step from the record" % n}
    # walk by counting steps (one AI transaction each): FreeCAD caps UndoCount, so recorded counts stop growing
    moved = 0
    if n < cur:
        todo = [s for s in reversed(_ai_steps(st)) if n < s["n"] <= cur and s.get("undo_name")]
        if len(todo) > doc.UndoCount:
            return {"ok": False, "code": "history_gone",
                    "error": "undo keeps only the last %d changes; step %d is further back" % (doc.UndoCount, n),
                    "hint": "replay_goto n=%d rebuild=1 rebuilds that step from the record" % n}
        for s in todo:
            top = doc.UndoNames[0] if doc.UndoNames else ""
            if top != s.get("undo_name"):
                return {"ok": False, "code": "history_gone" if top.startswith("AI: ") else None,
                        "error": "stopped: undo stack top %r is not step %d (%s)" % (top, s["n"], s["tool"]),
                        "moved": moved, "hint": "a manual edit is in between; undo/redo it first, or rebuild"}
            doc.undo()
            moved -= 1
    elif n > cur:
        todo = [s for s in _ai_steps(st) if cur < s["n"] <= n and s.get("undo_name")]
        for s in todo:
            top = doc.RedoNames[0] if doc.RedoNames else ""
            if not doc.RedoCount or top != s.get("undo_name"):
                hint = ("the model was changed at step %d, so later steps were set aside; "
                        "run replay_apply to re-run them on top of the change" % at) if at is not None else \
                    "history was branched or document reopened"
                return {"ok": False, "error": "stopped: redo can't reach step %d" % s["n"], "moved": moved, "hint": hint}
            doc.redo()
            moved += 1
    cam = by_n[n]["camera"] if n in by_n else st[0]["camera"]
    Gui, v = _gui_view()
    if cam and v is not None:
        try:
            v.setCamera(cam)
        except Exception as e:
            _log("setCamera failed: %s" % e)
    doc.recompute()
    last = st[-1]["n"]
    _jwrite(doc, "state.json", {"at": n} if n < last else {})
    out = {"ok": True, "summary": "at step %d of %d (%s)" % (n, last, name or "start"), "moved": moved}
    if n < last:
        out["note"] = "a change made now keeps steps %d-%d: they are re-run on top of it with replay_apply" % (n + 1, last)
    return out
