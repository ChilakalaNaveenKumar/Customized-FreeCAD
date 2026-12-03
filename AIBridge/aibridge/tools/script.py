"""python: run FreeCAD Python inside the open model - the whole FreeCAD API and every installed workbench/add-on
(PartDesign, Sketcher, TechDraw, FEM, CAM, Assembly, Fasteners, Gears, SheetMetal, Curves, KiCad StepUp, Render).
One call = one undoable step; a script that leaves objects broken is rolled back."""
import os
import contextlib
import io
import traceback

import FreeCAD

from ..registry import ToolFailed, doc as _doc, tool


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
    d.recompute()
    new = [o for o in d.Objects if o.Name not in before]
    printed = out.getvalue()
    res = {"summary": "ran %d line(s); %d new object(s)%s" % (src.count("\n") + 1, len(new),
                                                            (": " + ", ".join(o.Label for o in new[:12])) if new else ""),
           "printed": printed[-4000:]}
    if new:
        res["id"] = new[0].Label
        res["ids"] = [o.Label for o in new[1:40]]
    if ns.get("result") is not None:
        try:
            import json
            json.dumps(ns["result"])
            res["result"] = ns["result"]
        except (TypeError, ValueError):
            res["result"] = str(ns["result"])[:2000]
    return res
