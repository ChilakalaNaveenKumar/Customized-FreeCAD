"""Core tools: documents, undo/redo, selection, delete, properties, recompute, replay."""
import os

import FreeCAD

from .. import replay, units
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
        if not p.endswith(".FCStd"):
            p += ".FCStd"
        os.makedirs(os.path.dirname(os.path.abspath(p)), exist_ok=True)
        d.saveAs(p)
    elif d.FileName:
        d.save()
    else:
        raise ToolFailed("document has no file yet", "give path=...")
    new = replay.relocate(d, old)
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
    import FreeCADGui as Gui
    if isinstance(refs, str):
        refs = [refs]
    objs = [obj(r) for r in refs]
    Gui.Selection.clearSelection()
    for o in objs:
        Gui.Selection.addSelection(o)
    return {"summary": "selected %d: %s" % (len(objs), ", ".join(o.Label for o in objs)) if objs else "selection cleared"}


@tool("delete", "Delete objects by label/name list")
def delete(refs):
    d = doc()
    if isinstance(refs, str):
        refs = [refs]
    objs = [obj(r) for r in refs]
    names = [o.Label for o in objs]
    for o in objs:
        if d.getObject(o.Name) is not None:
            d.removeObject(o.Name)
    left = [n for n in names if d.getObjectsByLabel(n)]
    if left:
        raise ToolFailed("could not delete %s" % ", ".join(left))
    return {"summary": "deleted %d: %s" % (len(names), ", ".join(names))}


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
    elif short == "PropertyAngle":
        new = units.angle(value)
    elif short in ("PropertyVector", "PropertyPosition", "PropertyVectorDistance"):
        new = units.point(value)
    elif short in ("PropertyLink", "PropertyLinkGlobal"):
        new = obj(value)
    elif short == "PropertyBool":
        new = value if isinstance(value, bool) else str(value).lower() in ("1", "true", "yes", "on")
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
    return {"summary": "%s.%s %s -> %s" % (o.Label, prop, old, _fmt(getattr(o, prop))), "id": o.Name}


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
    st = replay.steps(d)
    rows = [{"n": s["n"], "tool": s["tool"], "ok": s["result"].get("ok"),
             "what": str(s["result"].get("summary") or s["result"].get("error"))[:80]} for s in st[-int(last):]]
    return {"summary": "%d steps in %s" % (len(st), replay.replay_dir(d)), "steps": rows}


@tool("replay_goto", "Move the document to the state right after recorded step n (0 = before first); restores that camera", mutates=False)
def replay_goto(n):
    d = FreeCAD.ActiveDocument
    if d is None:
        raise ToolFailed("no active document")
    return replay.goto(d, int(n))
