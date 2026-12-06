"""python: run FreeCAD Python inside the open model - the whole FreeCAD API and every installed workbench/add-on
(PartDesign, Sketcher, TechDraw, FEM, CAM, Assembly, Fasteners, Gears, SheetMetal, Curves, KiCad StepUp, Render).
One call = one undoable step; a script that leaves objects broken is rolled back."""
import os
import contextlib
import io
import tempfile
import traceback

import FreeCAD

from ..registry import ToolFailed, doc as _doc, tool


DOCS = {"peek": {"code": "FreeCAD Python to run; names ready: App, Gui, doc, Part, Draft, Arch, Vector; set result=...",
                 "file": "path of a .py file to run instead of code",
                 "result": "runs on a throw-away copy of the model: doc and App.ActiveDocument are the copy (same "
                           "objects, labels, errors; no undo history, no 3D view). Files written and preferences "
                           "set are not taken back",
                 "example": "fcad peek code=\"result = [o.Label for o in doc.Objects if o.TypeId == 'Part::Box']\""}}


@tool("python", "Run FreeCAD Python in the open model (full API, every workbench and add-on): code='...' or "
      "file=path, or `fcad python <<'EOF' ... EOF`. Names ready: App, Gui, doc, Part, Draft, Arch, Vector. "
      "print() output and new objects come back; set result=... to return a value")
def python(code=None, file=None):
    if code is None and file is None:
        raise ToolFailed("give code='...' or file=path", "or pipe it: fcad python <<'EOF' ... EOF")
    if code is None:
        file = os.path.expanduser(str(file))
        if not os.path.isfile(file):
            raise ToolFailed("no file %s" % file, "write the script with Write first, then fcad python file=<that path>")
    src = code if code is not None else open(file, encoding="utf-8").read()
    d = _doc()
    before = {o.Name for o in d.Objects}
    ns, printed = _exec(d, src, file)
    d.recompute()
    new = [o for o in d.Objects if o.Name not in before]
    res = {"summary": "ran %d line(s); %d new object(s)%s" % (src.count("\n") + 1, len(new),
                                                            (": " + ", ".join(o.Label for o in new[:12])) if new else ""),
           "printed": printed[-4000:]}
    if new:
        res["id"] = new[0].Label
        res["ids"] = [o.Label for o in new[1:40]]
    _result(ns, res)
    return res


def _source(code, file):
    if code is None and file is None:
        raise ToolFailed("give code='...' or file=path", "or pipe it: fcad peek <<'EOF' ... EOF")
    if code is None:
        file = os.path.expanduser(str(file))
        if not os.path.isfile(file):
            raise ToolFailed("no file %s" % file)
        return open(file, encoding="utf-8").read(), file
    return code, None


def _result(ns, res):
    if ns.get("result") is not None:
        try:
            import json
            json.dumps(ns["result"])
            res["result"] = ns["result"]
        except (TypeError, ValueError):
            res["result"] = str(ns["result"])[:2000]


@tool("peek", "Look at the model with FreeCAD Python without changing it: same as python (code=, file=, heredoc; "
      "print() and result= come back) but the code runs on a throw-away copy of the model (doc and "
      "App.ActiveDocument are that copy), so nothing it does to the model is kept and it is not a step. Files it "
      "writes and preferences it sets do stay. Use it for every check", mutates=False)
def peek(code=None, file=None):
    src, file = _source(code, file)
    d = FreeCAD.ActiveDocument
    if d is None:
        raise ToolFailed("no model open")
    name = d.Name
    before = {n: (_stack(x), {o.Name for o in x.Objects}) for n, x in FreeCAD.listDocuments().items()}
    # a net under the copy: a change made to an open model itself is recorded, so it can be taken back
    net = not FreeCAD.getActiveTransaction() and not any(
        x.HasPendingTransaction for x in FreeCAD.listDocuments().values())
    seen, err = _Outside(before), None
    with tempfile.TemporaryDirectory(prefix="aibridge_peek_") as tmp:
        try:
            path = os.path.join(tmp, name + ".FCStd")
            try:
                d.saveCopy(path)
                c = FreeCAD.openDocument(path, True, True)
            except Exception as e:
                raise ToolFailed("could not make the copy of the model peek works on: %s" % e,
                                 "check free disk space in the temp folder; state and inspect read the model itself")
            c.Label = d.Label
            if net:
                FreeCAD.setActiveTransaction("peek")
            FreeCAD.addDocumentObserver(seen)
            try:
                ns, printed = _exec(c, src, file)
                res = {"summary": "looked (%d line(s)) at a copy of the model; the model was not changed" % (
                    src.count("\n") + 1), "printed": printed[-4000:]}
                _result(ns, res)
            except ToolFailed as e:   # raised again below, after what the code did outside the copy is known
                err = e
            finally:
                FreeCAD.removeDocumentObserver(seen)
        finally:
            left = _unpeek(name, before, seen, net)
    if left:
        raise ToolFailed("peek's code reached past its copy and %s; that could not be put back" % " and ".join(left),
                         "peek is for looking: use doc (the copy) only; look at the model with state, and undo by "
                         "hand if something is off")
    if err is not None:
        raise err
    if seen.hit:
        res["note"] = "the code also changed %s directly (not the copy); that was put back" % ", ".join(sorted(seen.hit))
    return res


def _stack(x):
    return x.UndoMode, tuple(x.UndoNames), tuple(x.RedoNames)


class _Outside:
    """Peek's code is given a copy; this notes what it did to the models that were already open."""

    def __init__(self, docs):
        self.docs, self.hit, self.props = docs, {}, {}

    def _note(self, doc, what):
        if doc.Name in self.docs:
            self.hit.setdefault(doc.Name, set()).add(what)

    def slotCreatedObject(self, o):
        self._note(o.Document, "objects")

    def slotChangedObject(self, o, prop):
        self._note(o.Document, "objects")

    def slotDeletedObject(self, o):
        self._note(o.Document, "objects")

    def slotBeforeChangeDocument(self, doc, prop):
        if doc.Name in self.docs:
            self.props.setdefault((doc.Name, prop), getattr(doc, prop))

    def slotStartSaveDocument(self, doc, path):
        self._note(doc, "saved")


def _unpeek(name, before, seen, net):
    """Close peek's copy and take back what its code did to the open models; returns what could not be put back."""
    if net and FreeCAD.getActiveTransaction():
        FreeCAD.closeActiveTransaction(True)   # also: an unused "peek" name would be taken by the next change
    now = FreeCAD.listDocuments()
    for (n, prop), old in seen.props.items():
        if n in now and getattr(now[n], prop) != old:
            setattr(now[n], prop, old)
            seen.hit.setdefault(n, set())
    for n in set(now) - set(before):   # the copy, and anything the code opened
        FreeCAD.closeDocument(n)
    if name in now:
        FreeCAD.setActiveDocument(name)
    left = []
    for n, (stack, names) in before.items():
        x, hit = now.get(n), seen.hit.get(n, ())
        if x is None:
            left.append("closed the model %s" % n)
            continue
        if "saved" in hit:
            left.append("saved %s to its file" % n)
        if _stack(x) != stack:
            left.append("changed the undo history of %s" % n)
        elif "objects" in hit and (not net or not x.UndoMode or {o.Name for o in x.Objects} != names):
            left.append("changed objects of %s" % n)
    return left


def _exec(d, src, file):
    import Part
    import Draft
    import Arch
    ns = {"App": FreeCAD, "FreeCAD": FreeCAD, "doc": d, "Part": Part, "Draft": Draft, "Arch": Arch,
          "Vector": FreeCAD.Vector, "result": None, "__name__": "__ai__"}
    if FreeCAD.GuiUp:
        import FreeCADGui
        ns["Gui"] = ns["FreeCADGui"] = FreeCADGui
    out = io.StringIO()
    try:
        with contextlib.redirect_stdout(out):
            exec(compile(src, file or "<ai script>", "exec"), ns)
    except Exception as e:
        tb = traceback.format_exc().strip().splitlines()
        where = [ln for ln in tb if "<ai script>" in ln or (file and file in ln)]
        raise ToolFailed("%s: %s%s" % (type(e).__name__, e, (" (%s)" % where[-1].strip()) if where else ""),
                         "nothing was kept; printed before the error: %s" % out.getvalue()[-600:].strip())
    return ns, out.getvalue()
