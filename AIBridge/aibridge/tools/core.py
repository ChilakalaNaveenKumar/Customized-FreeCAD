"""Core tools: documents, undo/redo, selection, delete, properties, recompute, replay."""
import json
import math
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


def _refs(refs):
    """'A,B' or ['A','B'] -> labels; a single label that really contains a comma stays whole."""
    if isinstance(refs, str):
        s = refs.strip()
        if s.startswith("["):
            try:
                v = json.loads(s)
                if isinstance(v, list):
                    return [str(x) for x in v]
            except ValueError:
                pass
        d = FreeCAD.ActiveDocument
        if d is not None and (d.getObjectsByLabel(s) or d.getObject(s)):
            return [s]
        return [r.strip() for r in s.split(",") if r.strip()]
    return list(refs or [])


GROUPS = ("App::DocumentObjectGroup", "App::DocumentObjectGroupPython", "App::Part")


def _contents(o):
    """Everything inside a group or part, nested groups included."""
    out = []
    for c in getattr(o, "Group", None) or []:
        out.append(c)
        if c.TypeId in GROUPS:
            out += _contents(c)
    return out


def _prop_type(o, prop):
    if prop not in o.PropertiesList:
        raise ToolFailed("%s has no property %r" % (o.Label, prop),
                         "properties: " + ", ".join(o.PropertiesList[:30]))
    return o.getTypeIdOfProperty(prop)


@tool("new_doc", "Create a new empty document and make it active", mutates=False)
def new_doc(name="Untitled"):
    d = FreeCAD.newDocument(name)
    # FreeCAD renumbers a label that ends in a digit (X2 -> X, E2Eb2 -> E2Eb1): give the name that was asked for
    if d.Label != name and name not in [x.Label for x in FreeCAD.listDocuments().values()]:
        d.Label = name
    d.UndoMode = 1
    replay.fresh(d)
    try:
        import FreeCADGui as Gui
        Gui.ActiveDocument = Gui.getDocument(d.Name)
    except Exception:
        pass
    FreeCAD.setActiveDocument(d.Name)
    return {"summary": "new document %s" % d.Label, "doc": d.Name}


@tool("open_doc", "Open a .FCStd file and make it active", mutates=False)
def open_doc(path):
    p = os.path.expanduser(path)
    if not os.path.exists(p):
        raise ToolFailed("no such file %s" % p, "give an absolute path to a .FCStd")
    d = FreeCAD.openDocument(p)
    d.UndoMode = 1
    mark_saved(d)
    return {"summary": "opened %s with %d objects" % (d.Name, len(d.Objects)), "doc": d.Name}


_SAVED = {}  # document name -> undo count at its last save/open (headless "modified" check)


def mark_saved(d):
    _SAVED[d.Name] = d.UndoCount


def modified(d):
    """Unsaved changes? The window knows; headless: unsaved new doc with content, or undo count moved since save."""
    if FreeCAD.GuiUp:
        try:
            import FreeCADGui as Gui
            return bool(Gui.getDocument(d.Name).Modified)
        except Exception:
            pass
    if not d.FileName:
        return bool(d.Objects)
    return d.UndoCount != _SAVED.get(d.Name, 0) or d.isTouched()


def save(d, path=None, copy=False):
    """Save d (to path if given); copy=True writes a copy and leaves the document on its own file."""
    if path:
        p = os.path.expanduser(path)
        if not p.lower().endswith(".fcstd"):
            p += ".FCStd"
        os.makedirs(os.path.dirname(os.path.abspath(p)), exist_ok=True)
        if copy:
            d.saveCopy(p)
            try:
                replay.copy_to(d, p)
            except Exception as e:
                FreeCAD.Console.PrintWarning("step history not copied: %s\n" % e)
            return p, None
    old = replay.replay_dir(d)
    if path:
        label = d.Label
        d.saveAs(p)
        if d.Label != label:
            d.Label = label  # saveAs renames the document after the file; keep the user's name
            d.save()
    elif d.FileName:
        d.save()
    else:
        raise ToolFailed("document has no file yet", "give path=...")
    new = replay.relocate(d, old)
    replay.snapshot(d)  # the folder moved after the save event fired
    mark_saved(d)
    if FreeCAD.GuiUp:   # only the window's own Save command clears its 'modified' mark; save()/saveAs() do not
        import FreeCADGui as Gui
        gd = Gui.getDocument(d.Name)
        if gd is not None:
            gd.Modified = False
    return d.FileName, new


@tool("save_doc", "Save the active document (path optional for already-saved docs); moves its replay log next to it", mutates=False)
def save_doc(path=None):
    d = FreeCAD.ActiveDocument
    if d is None:
        raise ToolFailed("no active document", "call new_doc first")
    fn, new = save(d, path)
    return {"summary": "saved %s" % fn, "replay": new}


def own_step(name):
    """The AI undoes only its own steps; the person's edit on top of the stack stays unless they ask."""
    if not str(name).startswith("AI: "):
        raise ToolFailed("the newest change is the user's own edit (%s), not an AI step" % name,
                         "ask the user before undoing their work; they can press Ctrl+Z themselves")


def _undo_redo(kind):
    d = FreeCAD.ActiveDocument
    if d is None:
        raise ToolFailed("no active document")
    if kind == "undo":
        if not d.UndoCount:
            raise ToolFailed("nothing to undo")
        name = d.UndoNames[0]
        own_step(name)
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


@tool("select", "Select objects in the GUI by label/name list or 'A,B' (replaces selection; [] clears)", mutates=False)
def select(refs):
    objs = _unique(obj(r) for r in _refs(refs))
    if not FreeCAD.GuiUp:
        raise ToolFailed("select needs the FreeCAD GUI (running headless)", "use state/analyze instead, or run inside the GUI app")
    import FreeCADGui as Gui
    Gui.Selection.clearSelection()
    for o in objs:
        Gui.Selection.addSelection(o)
    return {"summary": "selected %d: %s" % (len(objs), ", ".join(o.Label for o in objs)) if objs else "selection cleared"}


@tool("delete", "Delete objects by label/name list or 'A,B'; a group or sheet goes with everything inside it "
      "(nested groups too) and its TechDraw page")
def delete(refs):
    d = doc()
    refs = _refs(refs)
    if not refs:
        raise ToolFailed("give refs: a label or a list of labels", "e.g. refs=['Wall'] or refs='Wall, Door'")
    objs = _unique(obj(r) for r in refs)
    names = [o.Label for o in objs]
    groups = [o for o in objs if o.TypeId in GROUPS and "AIKind" not in o.PropertiesList]
    inside = _unique(c for g in groups for c in _contents(g) if c not in objs)
    # a sheet's TechDraw page (page, template, view) was made from it: it goes too
    gnames = set(g.Name for g in groups)
    pages = [x for x in d.Objects if "AISheet" in x.PropertiesList and x.AISheet in gnames and x not in objs + inside]
    objs = objs + inside + pages
    for o in objs:
        users = [x.Label for x in o.InList if x not in objs and getattr(x, "Base", None) is o]
        if users:
            raise ToolFailed("%s is used by %s" % (o.Label, ", ".join(users)),
                             "delete %s instead (its baseline goes with it), or reshape it" % users[0])
        if "AIAssetSource" in o.PropertiesList:   # the stored mesh every placement of a library asset shows
            shows = [x.getParentGeoFeatureGroup() or x for x in o.InList if x.TypeId == "App::Link" and x not in objs]
            shows = sorted({x.Label for x in shows if x not in objs})
            if shows:
                raise ToolFailed("%s is the stored shape of %s" % (o.Label, ", ".join(shows[:8])),
                                 "delete %s instead; a stored shape goes with the last asset that shows it" % shows[0])
    # doors/windows go with their wall
    extra = _unique(x for o in objs for x in o.InList if o in (getattr(x, "Hosts", None) or []) and x not in objs)
    extra_names = [x.Label for x in extra]
    objs = extra + objs
    # a furniture assembly goes with all its parts and fixings
    parts = [c for o in objs if o.TypeId == "App::Part" and "AIKind" in o.PropertiesList for c in o.Group]
    objs = objs + [c for c in parts if c not in objs]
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
    from . import assets
    swept = assets.sweep(d)
    res = {"summary": "deleted %d: %s" % (len(names), ", ".join(names)), "count": len(gone)}
    if swept:
        res["summary"] += " (and %d stored asset mesh(es) nothing shows any more)" % swept
    if inside:
        res["summary"] += " (with %d object(s) inside %s)" % (len(inside), ", ".join(g.Label for g in groups))
    if pages:
        res["summary"] += " and %d TechDraw page object(s)" % len(pages)
    if extra_names:
        res["summary"] += " (with hosted %s)" % ", ".join(extra_names)
    return res


def _pval(v, t, prop):
    """Readable property value: lengths/angles in the model's units, no 152.39999999999998."""
    if isinstance(v, (list, tuple)) and v and all(isinstance(x, float) for x in v):
        return "[%s]" % ", ".join(str(_pval(x, t, prop)) for x in v[:20])
    if isinstance(v, float):
        if "Length" in t or "Distance" in t:
            return units.fmt_len(v)
        if "Angle" in t or "Angle" in prop:
            return units.fmt_angle(v)
        return "%g" % v
    return _fmt(v)


def _assign(o, prop, value):
    """Set one property from AI text (units, enums, links); no recompute. Returns (old readable value, type)."""
    t = _prop_type(o, prop)
    if "ReadOnly" in o.getEditorMode(prop):
        raise ToolFailed("%s.%s is read-only" % (o.Label, prop))
    old = _pval(getattr(o, prop), t, prop)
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
    return old, t


@tool("set_prop", "Set a property (ref, prop, value); lengths/angles take units like '2.5m', '30deg'; returns old -> new")
def set_prop(ref, prop, value):
    o = obj(ref)
    old, t = _assign(o, prop, value)
    o.Document.recompute()
    if not o.isValid():
        raise ToolFailed("%s invalid after setting %s=%r" % (o.Label, prop, value), "revert with undo or pick another value")
    return {"summary": "%s.%s %s -> %s" % (o.Label, prop, old, _pval(getattr(o, prop), t, prop)), "id": o.Label}


_NOISE = ("Shape", "Proxy", "Visibility", "ExpressionEngine", "IfcData", "IfcProperties", "Label2")


def _qty(v):
    """Lengths, areas, volumes and angles in the units the other tools use."""
    for unit, fn, su in ((FreeCAD.Units.Length, units.fmt_len, "mm"), (FreeCAD.Units.Area, units.fmt_area, "mm^2"),
                         (FreeCAD.Units.Volume, units.fmt_volume, "mm^3"), (FreeCAD.Units.Angle, units.fmt_angle, "deg")):
        if v.Unit == unit:
            return fn(float(v.getValueAs(su)))
    return v.UserString


def _placement(pl):
    s = "pos %s, %s, %s" % tuple(units.fmt_len(c) for c in (pl.Base.x, pl.Base.y, pl.Base.z))
    if abs(pl.Rotation.Angle) > 1e-9:
        ax = pl.Rotation.Axis
        s += "; rot %s about (%g, %g, %g)" % (units.fmt_angle(math.degrees(pl.Rotation.Angle)),
                                             round(ax.x, 3), round(ax.y, 3), round(ax.z, 3))
    return s


def _show(o, p):
    """get_prop value: unit-formatted; None for things with no readable value (object addresses)."""
    t, v = o.getTypeIdOfProperty(p), getattr(o, p)
    if isinstance(v, FreeCAD.Units.Quantity):
        return _qty(v)
    if isinstance(v, FreeCAD.Placement):
        return _placement(v)
    if isinstance(v, FreeCAD.Vector):
        if t in ("App::PropertyVectorDistance", "App::PropertyPosition"):
            return _fmt(v)
        return "(%g, %g, %g)" % tuple(round(c, 4) for c in (v.x, v.y, v.z))  # a direction, not a length
    if t in ("App::PropertyLength", "App::PropertyDistance") and isinstance(v, (int, float)):
        return units.fmt_len(v)
    if isinstance(v, (list, tuple)):
        out = [x.Label if hasattr(x, "Label") else x for x in v][:20]
        return [x if isinstance(x, (bool, int, float, str)) or x is None else _fmt(x) for x in out]
    r = _fmt(v)
    return None if isinstance(r, str) and " at 0x" in r else r


@tool("get_prop", "Get one property value, or all simple properties when prop is omitted", mutates=False)
def get_prop(ref, prop=None):
    o = obj(ref)
    if prop:
        _prop_type(o, prop)
        v = _show(o, prop)
        if v is None:
            v = "%s (no readable value)" % type(getattr(o, prop)).__name__
        return {"summary": "%s.%s = %s" % (o.Label, prop, v), "value": v}
    vals = {}
    for p in o.PropertiesList:
        if "Hidden" in o.getEditorMode(p) or p in _NOISE:
            continue
        v = _show(o, p)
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
             "what": str(s["result"].get("summary") or s["result"].get("error"))[:240]} for s in st[-int(last):]]
    out = {"summary": timeline(d), "steps": rows}
    wait = [s for s in replay.pending(d) if s["result"].get("ok") and registry.TOOLS.get(s["tool"], {}).get("mutates")]
    if wait:
        top = st[-1]["n"] if st else 0
        out["waiting"] = [{"n": top + i + 1, "tool": s["tool"], "what": str(s["result"].get("summary"))[:240]}
                          for i, s in enumerate(wait)]
    return out


def timeline(d):
    """Where the model is on its step timeline, in one line (also shown by state)."""
    st = replay.steps(d)
    last = st[-1]["n"] if st else 0
    wait = len([s for s in replay.pending(d) if s["result"].get("ok") and registry.TOOLS.get(s["tool"], {}).get("mutates")])
    at = replay.rewound_at(d)
    cur = last if at is None else at
    total = last + wait
    if cur == total:
        return "at the latest step (%d of %d)" % (cur, total)
    return ("viewing step %d of %d: steps %d-%d are not in the model now (replay_goto n=%d or replay_apply brings them back)"
            % (cur, total, cur + 1, total, total) if at is not None and not wait else
            "at step %d of %d; %d step(s) wait to be re-applied (replay_apply)" % (cur, total, total - cur))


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
        # leading new_doc/open_doc steps stay, so step numbers don't shift after a rebuild
        head = 0
        for x in st:
            if registry.TOOLS.get(x["tool"], {}).get("mutates") or x["n"] > n:
                break
            head = x["n"]
        replay.branch(d, head)  # archive the file; the rest become pending, in order
        moved = len([x for x in st if x["n"] > head])  # branch() put these in front of the older pending ones
        replay._jwrite(d, "pending.json", later + replay.pending(d)[moved:])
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
            if isinstance(res.get("summary"), str):
                res["summary"] = res["summary"].replace(nw, t)
    idmap.update({o: nw for o, nw in zip(old_ids, new_ids) if o and nw and o != nw})
    if new_ids[0] != res.get("id") or new_ids[1:] != list(res.get("ids") or []):
        res["id"] = new_ids[0]
        if res.get("ids"):
            res["ids"] = new_ids[1:]
        st = replay.steps(d)
        if st and st[-1]["tool"] == s["tool"]:
            st[-1]["result"].update({k: res[k] for k in ("id", "ids", "summary") if k in res})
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


def _impact(st, n):
    """Later steps that name an object step n made (they are the ones a change at n can break)."""
    s = next(x for x in st if x["n"] == n)
    made = {i for i in [s["result"].get("id")] + list(s["result"].get("ids") or []) if i}
    if isinstance(s["args"].get("name"), str):
        made.add(s["args"]["name"])
    out = []
    for x in st:
        if x["n"] > n and made and any(m in json.dumps(x["args"]) for m in made):
            out.append({"n": x["n"], "tool": x["tool"], "uses": sorted(m for m in made if m in json.dumps(x["args"])),
                        "summary": (x["result"].get("summary") or "")[:90]})
    return out


def _step(d, n):
    st = replay.steps(d)
    s = next((x for x in st if x["n"] == int(n)), None)
    if s is None:
        raise ToolFailed("no step %s" % n, "replay_list shows the steps (1..%d)" % (st[-1]["n"] if st else 0))
    if not (s["result"].get("ok") and registry.TOOLS.get(s["tool"], {}).get("mutates")):
        raise ToolFailed("step %s (%s) did not change the model, nothing to edit" % (n, s["tool"]))
    return st, s


def _to_latest(d):
    """The user may have scrubbed back (or left steps waiting): bring the model to its latest step first."""
    st = replay.steps(d)
    at = replay.rewound_at(d)
    if at is not None and st:
        r = replay.goto(d, st[-1]["n"])
        if not r.get("ok") and r.get("code") == "history_gone":
            _rebuild(d, st[-1]["n"])
    if replay.pending(d):
        r = _replay_apply(0, 0)
        if not r.get("ok", True):
            raise ToolFailed("could not bring the model to its latest step first: %s" % r.get("error"), r.get("hint"))


def _back_to(d, n):
    r = replay.goto(d, n)
    if not r.get("ok") and r.get("code") == "history_gone":
        r = _rebuild(d, n)
    if not r.get("ok"):
        raise ToolFailed("could not go back to step %d: %s" % (n, r.get("error")), r.get("hint"))


@tool("step_edit", "Change an earlier step's arguments (n, args={...}); later steps are re-run on top and every "
      "difference is reported. dry_run=1 only lists the later steps that depend on step n", mutates=False)
def step_edit(n, args=None, dry_run=0):
    from .. import server
    d = FreeCAD.ActiveDocument
    if d is None:
        raise ToolFailed("no active document")
    n = int(n)
    if isinstance(args, str):
        try:
            args = json.loads(args)
        except ValueError:
            raise ToolFailed("args must be a JSON object", 'e.g. args=\'{"height": "9ft"}\'')
    if not isinstance(args, dict) or not args:
        raise ToolFailed("give the arguments to change", 'e.g. step_edit n=3 args=\'{"width": "4ft"}\'')
    if not int(dry_run):
        replay.BUSY[0] += 1
        try:
            _to_latest(d)
        finally:
            replay.BUSY[0] -= 1
    st, s = _step(d, n)
    bad = [k for k in args if k not in registry.TOOLS[s["tool"]]["args"]]
    if bad:
        raise ToolFailed("%s has no argument %s" % (s["tool"], ", ".join(bad)),
                         "%s takes: %s" % (s["tool"], ", ".join(registry.TOOLS[s["tool"]]["args"])))
    impact = _impact(st, n)
    new_args = dict(s["args"], **args)
    for pair in EXCLUSIVE:  # e.g. the step used at=, the edit gives offset=: the new one replaces the old
        for k in pair:
            if k in args:
                for other in pair:
                    if other != k and other not in args:
                        new_args.pop(other, None)
    if "at" in s["args"] and "at" not in new_args and "segment" not in new_args and s["result"].get("segment") is not None:
        new_args["segment"] = s["result"]["segment"]  # at= also chose the wall segment; keep that choice
    if int(dry_run):
        later = len([x for x in st if x["n"] > n])
        return {"summary": "step %d %s: %d of the %d later steps name something it made (they may change); all %d are "
                           "re-run after the edit" % (n, s["tool"], len(impact), later, later),
                "step": {"tool": s["tool"], "args": s["args"]}, "new_args": new_args, "affected": impact}
    replay.BUSY[0] += 1
    try:
        _back_to(d, n - 1)
        res = server.dispatch({"id": 0, "tool": s["tool"], "args": new_args})["result"]
    finally:
        replay.BUSY[0] -= 1
    if not res.get("ok"):
        # the edited step failed: put the model back where it was
        replay.BUSY[0] += 1
        try:
            replay.branch(d, n - 1) if replay.rewound_at(d) is not None else None
            back = _replay_apply(0, 0)
        finally:
            replay.BUSY[0] -= 1
        raise ToolFailed("the edited step %d failed: %s; the model was put back (%s)" % (
            n, res.get("error"), back.get("summary") or back.get("error")), res.get("hint"))
    idmap = {}
    _settle_ids(d, s, res, idmap)
    replay._jwrite(d, "idmap.json", idmap)
    after = replay_apply(skip=1)  # drop the old version of step n, re-run the rest
    out = {"summary": "step %d %s changed: %s -> %s; %s" % (n, s["tool"], s["result"].get("summary") or "",
                                                             res.get("summary") or "", after.get("summary") or after.get("error")),
           "affected": impact}
    for k in ("changed", "renamed"):
        if after.get(k):
            out[k] = after[k]
    if not after.get("ok", True):
        out.update(ok=False, error=after.get("error"), hint=after.get("hint"), waiting=after.get("waiting"))
    return out


EXCLUSIVE = (("at", "offset"), ("radius", "diameter"), ("height", "by"), ("outline", "ref"), ("polygon", "ref"))


@tool("step_delete", "Remove an earlier step n; later steps are re-run without it and differences reported. "
      "dry_run=1 lists the later steps that depend on it", mutates=False)
def step_delete(n, dry_run=0):
    d = FreeCAD.ActiveDocument
    if d is None:
        raise ToolFailed("no active document")
    n = int(n)
    if not int(dry_run):
        replay.BUSY[0] += 1
        try:
            _to_latest(d)
        finally:
            replay.BUSY[0] -= 1
    st, s = _step(d, n)
    impact = _impact(st, n)
    if int(dry_run):
        later = len([x for x in st if x["n"] > n])
        return {"summary": "step %d %s: %d of the %d later steps name something it made and would fail; all %d are "
                           "re-run without it" % (n, s["tool"], len(impact), later, later),
                "affected": impact}
    replay.BUSY[0] += 1
    try:
        _back_to(d, n - 1)
        replay.branch(d, n - 1)
    finally:
        replay.BUSY[0] -= 1
    after = replay_apply(skip=1)
    out = {"summary": "step %d %s removed; %s" % (n, s["tool"], after.get("summary") or after.get("error")), "affected": impact}
    if not after.get("ok", True):
        out.update(ok=False, error=after.get("error"), hint=after.get("hint"), waiting=after.get("waiting"))
    return out
