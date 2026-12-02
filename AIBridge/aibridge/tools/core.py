"""Core tools: documents, undo/redo, selection, delete, properties, recompute, replay."""
import os

import FreeCAD

from .. import registry, replay, units
from ..registry import ToolFailed, doc, obj, tool

_LEN = ("PropertyLength", "PropertyDistance")


def _fmt(v):
    if isinstance(v, FreeCAD.Units.Quantity):
        if v.Unit == FreeCAD.Units.Length:
            return units.fmt_len(v.getValueAs("mm"))
        if v.Unit == FreeCAD.Units.Angle:
            return units.fmt_angle(v.getValueAs("deg"))
        return str(v)
    if isinstance(v, FreeCAD.Vector):
        return "(%s, %s, %s)" % tuple(units.fmt_len(c) for c in (v.x, v.y, v.z))
    if isinstance(v, (list, tuple)):
        return [_fmt(x) for x in v][:20]
    if hasattr(v, "Label"):
        return v.Label
    if isinstance(v, (bool, int, float, str)) or v is None:
        return v
    return str(v)[:80]


def _unique(objs):
    out = []
    for o in objs:
        if o not in out:
            out.append(o)
    return out


def _num(x):
    """One list element: a number, a length ('0.6m') or an angle ('30deg') -> float (mm / degrees)."""
    try:
        return units.length(x)
    except units.UnitError as e:
        try:
            return units.angle(x)
        except units.UnitError:
            raise e


def _prop_type(o, prop):
    if prop not in o.PropertiesList:
        raise ToolFailed("%s has no property %r" % (o.Label, prop),
                         "properties: " + ", ".join(o.PropertiesList[:30]))
    return o.getTypeIdOfProperty(prop)


@tool("new_doc", "Create a new empty document and make it active", mutates=False)
def new_doc(name="Untitled"):
    d = FreeCAD.newDocument(name)
    d.UndoMode = 1
    replay.fresh(d)
    try:
        import FreeCADGui as Gui
        Gui.ActiveDocument = Gui.getDocument(d.Name)
    except Exception:
        pass
    FreeCAD.setActiveDocument(d.Name)
    return {"summary": "new document %s" % d.Name, "doc": d.Name}


@tool("open_doc", "Open a .FCStd file and make it active", mutates=False)
def open_doc(path):
    p = os.path.expanduser(path)
    if not os.path.exists(p):
        raise ToolFailed("no such file %s" % p, "give an absolute path to a .FCStd")
    d = FreeCAD.openDocument(p)
    d.UndoMode = 1
    return {"summary": "opened %s with %d objects" % (d.Name, len(d.Objects)), "doc": d.Name}


@tool("save_doc", "Save the active document (path optional for already-saved docs); moves its replay log next to it", mutates=False)
def save_doc(path=None):
    d = FreeCAD.ActiveDocument
    if d is None:
        raise ToolFailed("no active document", "call new_doc first")
    old = replay.replay_dir(d)
    if path:
        p = os.path.expanduser(path)
        if not p.lower().endswith(".fcstd"):
            p += ".FCStd"
        os.makedirs(os.path.dirname(os.path.abspath(p)), exist_ok=True)
        d.saveAs(p)
    elif d.FileName:
        d.save()
    else:
        raise ToolFailed("document has no file yet", "give path=...")
    new = replay.relocate(d, old)
    replay.snapshot(d)  # the folder moved after the save event fired
    return {"summary": "saved %s" % d.FileName, "replay": new}


def _undo_redo(kind):
    d = FreeCAD.ActiveDocument
    if d is None:
        raise ToolFailed("no active document")
    if kind == "undo":
        if not d.UndoCount:
            raise ToolFailed("nothing to undo")
        name = d.UndoNames[0]
        d.undo()
    else:
        if not d.RedoCount:
            raise ToolFailed("nothing to redo")
        name = d.RedoNames[0]
        d.redo()
    d.recompute()
    return {"summary": "%s %s" % (kind, name), "undo_left": d.UndoCount, "redo_left": d.RedoCount}


@tool("undo", "Undo the last transaction (one AI tool call = one step)", mutates=False)
def undo():
    return _undo_redo("undo")


@tool("redo", "Redo the last undone transaction", mutates=False)
def redo():
    return _undo_redo("redo")


@tool("select", "Select objects in the GUI by label/name list (replaces selection; [] clears)", mutates=False)
def select(refs):
    if not FreeCAD.GuiUp:
        raise ToolFailed("select needs the FreeCAD GUI (running headless)", "use state/analyze instead, or run inside the GUI app")
    import FreeCADGui as Gui
    if isinstance(refs, str):
        refs = [refs]
    objs = _unique(obj(r) for r in refs)
    Gui.Selection.clearSelection()
    for o in objs:
        Gui.Selection.addSelection(o)
    return {"summary": "selected %d: %s" % (len(objs), ", ".join(o.Label for o in objs)) if objs else "selection cleared"}


@tool("delete", "Delete objects by label/name list")
def delete(refs):
    d = doc()
    if isinstance(refs, str):
        refs = [refs]
    if not refs:
        raise ToolFailed("give refs: a label or a list of labels", "e.g. refs=['Wall'] or refs='Wall'")
    objs = _unique(obj(r) for r in refs)
    names = [o.Label for o in objs]
    for o in objs:
        users = [x.Label for x in o.InList if x not in objs and getattr(x, "Base", None) is o]
        if users:
            raise ToolFailed("%s is used by %s" % (o.Label, ", ".join(users)),
                             "delete %s instead (its baseline goes with it), or reshape it" % users[0])
    # doors/windows go with their wall
    extra = _unique(x for o in objs for x in o.InList if o in (getattr(x, "Hosts", None) or []) and x not in objs)
    extra_names = [x.Label for x in extra]
    objs = extra + objs
    gone = [(o.Name, o.Label) for o in objs]
    # a wall/slab/roof's own baseline or outline goes with it unless something else still uses it
    bases = [o.Base.Name for o in objs if getattr(o, "Base", None) is not None and o.Base not in objs]
    for nm, _ in gone:
        if d.getObject(nm) is not None:
            d.removeObject(nm)
    for nm in bases:
        b = d.getObject(nm)
        if b is not None and not [x for x in b.InList if d.getObject(x.Name) is not None]:
            d.removeObject(nm)
    left = [lb for nm, lb in gone if d.getObject(nm) is not None]
    if left:
        raise ToolFailed("could not delete %s" % ", ".join(left))
    res = {"summary": "deleted %d: %s" % (len(names), ", ".join(names))}
    if extra_names:
        res["summary"] += " (with hosted %s)" % ", ".join(extra_names)
    return res


@tool("set_prop", "Set a property (ref, prop, value); lengths/angles take units like '2.5m', '30deg'; returns old -> new")
def set_prop(ref, prop, value):
    o = obj(ref)
    t = _prop_type(o, prop)
    if "ReadOnly" in o.getEditorMode(prop):
        raise ToolFailed("%s.%s is read-only" % (o.Label, prop))
    old = _fmt(getattr(o, prop))
    short = t.split("::")[-1]
    enums = None
    try:
        enums = o.getEnumerationsOfProperty(prop)
    except Exception:
        pass
    if enums:
        if value not in enums:
            raise ToolFailed("%r not valid for %s" % (value, prop), "one of: " + ", ".join(enums))
        new = value
    elif short in _LEN:
        new = units.length(value)
        if short == "PropertyLength" and (new < 0 or (new == 0 and prop in ("Width", "Height", "Thickness"))):
            raise ToolFailed("%s must be above 0" % prop, "give a positive length, e.g. '200mm'")
    elif short == "PropertyAngle":
        new = units.angle(value)
    elif short in ("PropertyFloatList", "PropertyLengthList"):
        vals = value if isinstance(value, (list, tuple)) else str(value).split(";") if ";" in str(value) else None
        new = [_num(x) for x in vals] if vals is not None else [_num(value)] * max(len(getattr(o, prop) or []), 1)
    elif short in ("PropertyVector", "PropertyPosition", "PropertyVectorDistance"):
        new = units.point(value)
    elif short in ("PropertyLink", "PropertyLinkGlobal"):
        new = None if value in (None, "", "None", "null") else obj(value)
        if prop == "Base" and new is None and getattr(o, "Base", None) is not None and hasattr(o, "IfcType"):
            raise ToolFailed("%s needs its Base (%s); clearing it would rebuild the object" % (o.Label, o.Base.Label),
                             "use reshape to change the baseline, or delete %s" % o.Label)
    elif short == "PropertyBool":
        new = units.boolean(value, prop)
    elif short in ("PropertyInteger", "PropertyPercent", "PropertyIntegerConstraint"):
        new = int(value)
    elif short in ("PropertyFloat", "PropertyFloatConstraint", "PropertyPrecision"):
        new = float(value)
    else:
        new = value
    setattr(o, prop, new)
    o.Document.recompute()
    if not o.isValid():
        raise ToolFailed("%s invalid after setting %s=%r" % (o.Label, prop, value), "revert with undo or pick another value")
    return {"summary": "%s.%s %s -> %s" % (o.Label, prop, old, _fmt(getattr(o, prop))), "id": o.Label}


@tool("get_prop", "Get one property value, or all simple properties when prop is omitted", mutates=False)
def get_prop(ref, prop=None):
    o = obj(ref)
    if prop:
        _prop_type(o, prop)
        return {"summary": "%s.%s = %s" % (o.Label, prop, _fmt(getattr(o, prop))), "value": _fmt(getattr(o, prop))}
    vals = {}
    for p in o.PropertiesList:
        if "Hidden" in o.getEditorMode(p) or p in ("Shape", "Proxy", "Visibility", "ExpressionEngine"):
            continue
        v = _fmt(getattr(o, p))
        if isinstance(v, (bool, int, float, str, list)) and v != [] and v != "":
            vals[p] = v
    return {"summary": "%s (%s) %d props" % (o.Label, o.TypeId, len(vals)), "props": vals}


@tool("recompute", "Recompute the document and report invalid objects", mutates=False)
def recompute():
    d = FreeCAD.ActiveDocument
    if d is None:
        raise ToolFailed("no active document")
    d.recompute()
    bad = [o.Label for o in d.Objects if not o.isValid()]
    if bad:
        return {"ok": False, "error": "invalid objects: " + ", ".join(bad[:10]), "hint": "fix their inputs or delete them"}
    return {"summary": "recomputed %d objects, all valid" % len(d.Objects)}


@tool("replay_list", "List recorded steps of the active document (last=N, default 20)", mutates=False)
def replay_list(last=20):
    d = FreeCAD.ActiveDocument
    if d is None:
        raise ToolFailed("no active document")
    if int(last) < 1:
        raise ToolFailed("last must be 1 or more, got %r" % last, "e.g. last=20")
    st = replay.steps(d)
    rows = [{"n": s["n"], "tool": s["tool"], "ok": s["result"].get("ok"),
             "what": str(s["result"].get("summary") or s["result"].get("error"))[:80]} for s in st[-int(last):]]
    return {"summary": "%d steps in %s" % (len(st), replay.replay_dir(d)), "steps": rows}


@tool("replay_goto", "Move the document to the state right after recorded step n (0 = before first); rebuild=1 re-runs the recorded steps when undo history is gone (file reopened)", mutates=False)
def replay_goto(n, rebuild=0):
    d = FreeCAD.ActiveDocument
    if d is None:
        raise ToolFailed("no active document")
    n = int(n)
    r = replay.goto(d, n)
    if r.get("ok") or not int(rebuild):
        if not r.get("ok") and "redo" not in r.get("error", ""):
            r["hint"] = (r.get("hint", "") + "; replay_goto rebuild=1 rebuilds it from the recorded steps").lstrip("; ")
        return r
    return _rebuild(d, n)


def _rebuild(d, n):
    """Clear the model and re-run recorded steps 1..n; later steps wait for replay_apply.
    A copy of the model is saved first; if a step fails, it and everything after it stay waiting."""
    from .. import server
    import time
    t0 = time.time()
    st = replay.steps(d)
    keep = [s for s in st if s["n"] <= n]
    later = [s for s in st if s["n"] > n]
    backup = os.path.join(replay.replay_dir(d), "backup-before-rebuild.FCStd")
    os.makedirs(os.path.dirname(backup), exist_ok=True)
    d.saveCopy(backup)
    replay.BUSY[0] += 1
    try:
        replay._jwrite(d, "state.json", {})
        replay.branch(d, 0)  # archive the file; all steps become pending, in order
        replay._jwrite(d, "pending.json", later + replay.pending(d)[len(st):])
        d.openTransaction("AI: rebuild")
        # users before what they use: deleting a wall under a roof/window first re-touches them
        left, stuck = {o.Name for o in d.Objects}, []
        while left:
            leaves = [nm for nm in left if not any(u.Name in left for u in d.getObject(nm).InList)] or list(left)
            for nm in leaves:
                if d.getObject(nm) is not None:
                    try:
                        d.removeObject(nm)
                    except Exception as e:
                        stuck.append("%s (%s)" % (nm, e))
                left.discard(nm)
            left = {nm for nm in left if d.getObject(nm) is not None}
        d.commitTransaction()
        d.clearUndos()  # deleted objects in the undo stack would keep their names taken (Wall -> Wall001)
        d.recompute()
        t_clear = time.time() - t0
        idmap, failed = {}, None
        todo = [s for s in keep if s["result"].get("ok") and registry.TOOLS.get(s["tool"], {}).get("mutates")]
        for i, s in enumerate(todo):
            registry.REPLAYING[0] += 1
            try:
                res = server.dispatch({"id": 0, "tool": s["tool"], "args": _remap(s["args"], idmap)})["result"]
            finally:
                registry.REPLAYING[0] -= 1
            if not res.get("ok"):
                failed = (s, res, todo[i:])
                break
            _settle_ids(d, s, res, idmap)
    finally:
        replay.BUSY[0] -= 1
    waiting = len([s for s in later if s["result"].get("ok") and registry.TOOLS.get(s["tool"], {}).get("mutates")])
    if failed:
        s, res, rest = failed
        replay._jwrite(d, "pending.json", rest + replay.pending(d))
        replay._jwrite(d, "idmap.json", idmap)
        return {"ok": False, "error": "rebuild stopped at step '%s': %s" % (s["tool"], res.get("error")),
                "hint": "the model before the rebuild is saved as %s; the failed step and %d after it wait for replay_apply"
                        % (backup, len(rest) - 1 + waiting)}
    replay._jwrite(d, "idmap.json", idmap)
    out = {"ok": True, "summary": "rebuilt steps 1-%d from the record in %.1f s (clearing %.1f s); %d later steps wait for replay_apply" % (
        n, time.time() - t0, t_clear, waiting), "backup": backup}
    if stuck:
        out["warning"] = "could not delete: " + ", ".join(stuck[:5])
    return out


def _settle_ids(d, s, res, idmap):
    """A re-run step made objects again: give them the name the step asked for (or recorded), map old ids to
    the new ones for later steps, and fix the step just logged (it was written before the rename)."""
    old_ids = [s["result"].get("id")] + list(s["result"].get("ids") or [])
    new_ids = [res.get("id")] + list(res.get("ids") or [])
    want = list(old_ids)
    if isinstance(s["args"].get("name"), str):
        want[0] = s["args"]["name"]  # recorded ids may carry a temporary suffix (Wall001) from an earlier run
    for k, (t, nw) in enumerate(zip(want, new_ids)):
        if t and nw and t != nw and _restore_label(d, t, nw):
            new_ids[k] = t
    idmap.update({o: nw for o, nw in zip(old_ids, new_ids) if o and nw and o != nw})
    if new_ids[0] != res.get("id") or new_ids[1:] != list(res.get("ids") or []):
        res["id"] = new_ids[0]
        if res.get("ids"):
            res["ids"] = new_ids[1:]
        st = replay.steps(d)
        if st and st[-1]["tool"] == s["tool"]:
            st[-1]["result"].update({k: res[k] for k in ("id", "ids") if k in res})
            replay._rewrite(d, st)


def _remap(v, m):
    if isinstance(v, str):
        return m.get(v, v)
    if isinstance(v, list):
        return [_remap(x, m) for x in v]
    if isinstance(v, dict):
        return {k: _remap(x, m) for k, x in v.items()}
    return v


def _restore_label(d, old, new):
    """Give a re-created object back the name the user knows, when no live object uses it.
    FreeCAD keeps labels of deleted objects reserved (Wall -> Wall001), so duplicates are allowed briefly."""
    if not old or not new or old == new or d.getObjectsByLabel(old) or not d.getObjectsByLabel(new):
        return False
    pg = FreeCAD.ParamGet("User parameter:BaseApp/Preferences/Document")
    was = pg.GetBool("DuplicateLabels", False)
    pg.SetBool("DuplicateLabels", True)
    try:
        x = d.getObjectsByLabel(new)[0]
        x.Label = old
        b = getattr(x, "Base", None)
        if b is not None and hasattr(b, "Label") and b.Label.startswith(new) and not d.getObjectsByLabel(old + b.Label[len(new):]):
            b.Label = old + b.Label[len(new):]
    finally:
        pg.SetBool("DuplicateLabels", was)
    return x.Label == old


@tool("replay_apply", "After going back to step n and changing something: re-run the later steps on top of the change (skip=1 drops the first waiting step, count=N re-runs only the next N)", mutates=False)
def replay_apply(skip=0, count=0):
    replay.BUSY[0] += 1
    try:
        return _replay_apply(skip, count)
    finally:
        replay.BUSY[0] -= 1


def _replay_apply(skip, count):
    from .. import server
    d = FreeCAD.ActiveDocument
    if d is None:
        raise ToolFailed("no active document")
    at = replay.rewound_at(d)
    if at is not None:
        replay.branch(d, at)
    todo = [s for s in replay.pending(d) if s["result"].get("ok") and registry.TOOLS.get(s["tool"], {}).get("mutates")]
    if not todo:
        replay._jwrite(d, "pending.json", [])
        replay._jwrite(d, "idmap.json", {})
        return {"summary": "nothing waiting to re-apply"}
    dropped = todo[:int(skip)]
    todo = todo[int(skip):]
    rest = todo[int(count):] if int(count) > 0 else []
    if rest:
        todo = todo[:int(count)]
    # ids renamed by earlier partial runs must still map for the steps left waiting
    idmap, done, changed = dict(replay._jread(d, "idmap.json", {}) or {}), [], []
    for i, s in enumerate(todo):
        args = _remap(s["args"], idmap)
        registry.REPLAYING[0] += 1
        try:
            res = server.dispatch({"id": 0, "tool": s["tool"], "args": args})["result"]
        finally:
            registry.REPLAYING[0] -= 1
        if not res.get("ok"):
            replay._jwrite(d, "pending.json", todo[i:] + rest)
            replay._jwrite(d, "idmap.json", idmap)
            return {"ok": False, "error": "re-applied %d of %d; step '%s' (%s) no longer fits: %s" % (
                        len(done), len(todo), s["tool"], s["result"].get("summary", "")[:60], res.get("error")),
                    "hint": "change the model so it fits, then replay_apply again; or replay_apply skip=1 to drop it",
                    "done": done, "waiting": len(todo) - i + len(rest)}
        _settle_ids(d, s, res, idmap)
        done.append(s["tool"])
        if res.get("summary") != s["result"].get("summary"):
            changed.append({"tool": s["tool"], "before": s["result"].get("summary"), "now": res.get("summary")})
    replay._jwrite(d, "pending.json", rest)
    replay._jwrite(d, "idmap.json", idmap if rest else {})
    out = {"summary": "re-applied %d later step%s on top of the change%s%s" % (
        len(done), "" if len(done) == 1 else "s", ", %d came out different" % len(changed) if changed else ", all identical",
        "; %d still waiting" % len(rest) if rest else "")}
    if changed:
        out["changed"] = changed
    if dropped:
        out["dropped"] = [s["tool"] for s in dropped]
    if idmap:
        out["renamed"] = idmap
    return out
