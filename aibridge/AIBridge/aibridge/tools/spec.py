"""The written spec stored on the model, and checks of the model against it and against the structure rules:
spec (set/show/clear), check (structure, spec, ifc), deliver (what is due for this domain and what exists)."""
import json
import os

import FreeCAD

from ..registry import ToolFailed, doc as _doc, tool
from . import finish

PROP = "AIDesignSpec"
DOCS = {
    "spec": {"action": "set (default, with data) or clear; spec_show reads it",
             "data": "JSON or a .json file: {domain, locale, units, storeys:[{name, elevation, height}], "
                     "rooms:[{name, storey, min_area (m2), min_width}], parts:[...], notes:[...], assumptions:[...]}",
             "example": "spec action=set data='{\"domain\":\"residential\",\"locale\":\"india_nbc2016\","
                        "\"storeys\":[{\"name\":\"Ground\",\"height\":\"3.1m\"}],\"rooms\":[{\"name\":\"Kitchen\","
                        "\"min_area\":7.5}]}'"},
    "spec_show": {"result": "the stored spec, or none; not a step", "example": "spec_show"},
    "check": {"scope": "all (default), structure, spec or ifc",
              "result": "problems with what and where, passes, and notes (no spec stored, links that are expanded "
                        "on IFC export); nothing is changed",
              "example": "check scope=spec"},
    "deliver": {"domain": "residential, mechanical, electronics, print (default: the spec's domain)",
                "example": "deliver domain=residential"}}


def _holder(d):
    """The hidden object that carries the spec: a change of it is an undo step, is packed for the window and saved."""
    return next((o for o in d.Objects if PROP in o.PropertiesList), None)


def get(d):
    o = _holder(d)
    try:
        return json.loads(getattr(o, PROP)) if o is not None and getattr(o, PROP) else None
    except ValueError:
        return None


@tool("spec", "Store the written spec of what is being designed in the model: action=set data=<JSON or file> "
      "(domain, locale, units, storeys, rooms with minimum sizes, parts, assumptions), or action=clear. spec_show "
      "reads it; check scope=spec compares the model with it")
def spec(action="set", data=None):
    d = _doc()
    a = str(action).strip().lower()
    o = _holder(d)
    if a == "show":
        raise ToolFailed("spec stores or clears the spec", "to read it: spec_show (not a step)")
    if a == "clear":
        if o is None:
            raise ToolFailed("no spec is stored", "nothing to clear")
        d.removeObject(o.Name)
        return {"summary": "spec cleared"}
    if a != "set":
        raise ToolFailed("action must be set or clear", "spec_show reads the stored spec")
    if data is None:
        raise ToolFailed("give data=<JSON> or data=<file.json>")
    raw = str(data)
    if os.path.isfile(os.path.expanduser(raw)):
        raw = open(os.path.expanduser(raw), encoding="utf-8").read()
    try:
        s = json.loads(raw) if isinstance(data, str) else data
    except ValueError as e:
        raise ToolFailed("spec data is not JSON: %s" % e, "write it to a file and pass data=<file>")
    if not isinstance(s, dict):
        raise ToolFailed("spec must be a JSON object")
    if o is not None and getattr(o, PROP) == json.dumps(s):   # no change would be a step with nothing to undo
        raise ToolFailed("this is already the stored spec", "nothing to do; spec_show reads it")
    if o is None:
        o = d.addObject("App::FeaturePython", "DesignSpec")
        o.Label = "Design spec"
        o.addProperty("App::PropertyString", PROP, "AI", "the written spec (JSON); set it with the spec tool")
        vo = getattr(o, "ViewObject", None)
        if vo is not None and "ShowInTree" in vo.PropertiesList:
            vo.ShowInTree = False
    setattr(o, PROP, json.dumps(s))
    return {"summary": "spec stored: %s" % _short(s), "spec": s}


@tool("spec_show", "Read the spec stored in the model (spec action=set stores it); not a step", mutates=False)
def spec_show():
    d = FreeCAD.ActiveDocument
    if d is None:
        raise ToolFailed("no model open")
    s = get(d)
    return {"summary": "no spec stored yet" if s is None else "spec: %s" % _short(s), "spec": s}


def _short(s):
    bits = [s.get("domain") or "", s.get("locale") or ""]
    for k in ("storeys", "rooms", "parts"):
        if s.get(k):
            bits.append("%d %s" % (len(s[k]), k))
    return ", ".join(b for b in bits if b) or "stored"


def _area(pts):
    a = 0.0
    for i in range(len(pts)):
        p, q = pts[i], pts[(i + 1) % len(pts)]
        a += p.x * q.y - q.x * p.y
    return abs(a) / 2e6


def _width(pts):
    xs, ys = [p.x for p in pts], [p.y for p in pts]
    return min(max(xs) - min(xs), max(ys) - min(ys)) / 1000.0


def _num(v, unit_m=True):
    if v is None:
        return None
    if isinstance(v, (int, float)):
        return float(v)
    from .. import units
    return units.length(v) / 1000.0 if unit_m else float(v)


def _structure(d):
    import Draft
    probs = []
    try:
        from . import storey
        if storey._storeys(d):
            probs += ["storeys: " + t for t, _f in storey._issues(d)]
    except Exception as e:
        probs.append("storey check could not run: %s" % e)
    skip = ("App::Origin", "App::Line", "App::Plane", "App::Point", "App::DocumentObjectGroup", "TechDraw::DrawPage")
    for o in d.Objects:
        if o.TypeId in skip or o.TypeId.startswith(("TechDraw::", "Spreadsheet::", "Sketcher::", "App::VarSet")):
            continue
        if o.getParentGroup() is not None or o.getParentGeoFeatureGroup() is not None or o.InList:
            continue
        sh = getattr(o, "Shape", None)
        if sh is not None and not sh.isNull() and sh.Solids and Draft.getType(o) not in (
                "Site", "Building", "BuildingPart", "Floor") and o.TypeId not in ("App::Part", "PartDesign::Body"):
            probs.append("loose solid at the top of the tree: %s (put it in its storey, Part or Body)" % o.Label)
    return probs


def _spec_check(d, s):
    probs, ok = [], []
    if not s:
        return ["no spec stored (spec action=set)"], ok
    try:
        from . import storey
        have = [x.Label for x in storey._storeys(d)]
    except Exception:
        have = []
    want = [x.get("name") for x in s.get("storeys") or [] if x.get("name")]
    if want:
        miss = [w for w in want if not any(w.lower() == h.lower() for h in have)]
        if miss:
            probs.append("storeys in the spec but not in the model: %s (model has %s)" % (
                ", ".join(miss), ", ".join(have) or "none"))
        else:
            ok.append("all %d storeys present" % len(want))
    rooms = finish.rooms(d)
    low = {k.lower(): k for k in rooms}
    for r in s.get("rooms") or []:
        n = r.get("name")
        k = low.get(str(n).lower())
        if k is None:
            probs.append("room %s is in the spec but not in the model" % n)
            continue
        pts = rooms[k][0]
        a, w = _area(pts), _width(pts)
        ma, mw = r.get("min_area"), _num(r.get("min_width"))
        if ma is not None and a + 1e-6 < float(ma):
            probs.append("%s is %.2f m2, the spec asks at least %.2f m2" % (k, a, float(ma)))
        elif mw is not None and w + 1e-6 < mw:
            probs.append("%s is %.2f m wide, the spec asks at least %.2f m" % (k, w, mw))
        else:
            ok.append("%s %.2f m2" % (k, a))
    return probs, ok


def _ifc(d):
    probs, notes = [], []
    try:
        from . import storey
        S = storey._storeys(d)
        if not S:
            probs.append("no storeys: IFC needs Site > Building > Storey")
    except Exception as e:
        probs.append("storey data unavailable: %s" % e)
    links = [o for o in d.Objects if o.TypeId == "App::Link"]
    if links:   # furniture, repeated storeys and people are links by design: nothing to fix
        notes.append("%d linked element(s): export_file ... .ifc expands them into real elements; compare the "
                     "counts after export" % len(links))
    import Draft
    bim = [o for o in d.Objects if hasattr(o, "IfcType")]
    none = [o.Label for o in bim if (o.IfcType in ("", "Undefined")) and Draft.getType(o) not in (
        "Site", "Building", "BuildingPart")]
    if none:
        probs.append("%d BIM object(s) without an IFC type: %s" % (len(none), ", ".join(none[:8])))
    return probs, notes


@tool("check", "Check the model (changes nothing): scope=structure (every element in its storey/Part, nothing "
      "loose at the top, links resolve), spec (storeys and rooms vs the stored spec, minimum areas and widths), "
      "ifc (ready for IFC export), all", mutates=False)
def check(scope="all"):
    d = FreeCAD.ActiveDocument
    if d is None:
        raise ToolFailed("no model open")
    sc = str(scope).strip().lower()
    if sc not in ("all", "structure", "spec", "ifc"):
        raise ToolFailed("scope must be all, structure, spec or ifc")
    out = {}
    passes, notes = [], []
    if sc in ("all", "structure"):
        out["structure"] = _structure(d)
    if sc in ("all", "spec"):
        out["spec"], passes = _spec_check(d, get(d))
        if sc == "all" and get(d) is None:   # nothing to compare with is not a fault of the model, but it is said
            out["spec"] = []
            notes.append("no spec stored: the model was not compared with one (spec action=set)")
    if sc in ("all", "ifc") and (sc == "ifc" or any(hasattr(o, "IfcType") for o in d.Objects)):
        out["ifc"], more = _ifc(d)
        notes += more
    elif sc == "all":
        out["ifc"] = []
    n = sum(len(v) for v in out.values())
    summ = "no problems" if not n else "%d problem(s): %s" % (n, "; ".join(
        p for v in out.values() for p in v)[:600])
    if notes:
        summ += "; note: " + "; ".join(notes)
    return {"summary": summ, "problems": out, "passes": passes[:40], "notes": notes, "clean": n == 0}


DUE = {
    "residential": [("plan sheets", lambda d: _pages(d, ("plan",))),
                    ("elevations and section", lambda d: _pages(d, ("elevation", "section"))),
                    ("area statement", lambda d: any("area" in o.Label.lower() and o.TypeId.startswith(
                        ("TechDraw::", "Spreadsheet::")) for o in d.Objects)),
                    ("door and window schedule", lambda d: any("schedule" in o.Label.lower() for o in d.Objects)),
                    ("IFC file", lambda d: _file(d, ".ifc"))],
    "mechanical": [("STEP file", lambda d: _file(d, (".step", ".stp"))),
                   ("dimensioned drawing", lambda d: _pages(d, ())),
                   ("bill of materials", lambda d: any("bom" in o.Label.lower() or "bill" in o.Label.lower()
                                                       for o in d.Objects))],
    "print": [("STL or 3MF per part", lambda d: _file(d, (".stl", ".3mf")))],
    "electronics": [("fab zip (gerbers + drill)", lambda d: _file(d, (".zip",))),
                    ("BOM", lambda d: _file(d, (".csv",)))],
}


def _pages(d, words):
    ps = [o for o in d.Objects if o.TypeId == "TechDraw::DrawPage"]
    return bool(ps) if not words else any(any(w in p.Label.lower() for w in words) for p in ps)


def _file(d, exts):
    folder = os.path.dirname(d.FileName) if d.FileName else None
    if not folder or not os.path.isdir(folder):
        return False
    return any(f.lower().endswith(exts) for f in os.listdir(folder))   # exports go beside the model


@tool("deliver", "What is due before a job is finished (domain=residential, mechanical, print, electronics; default "
      "from the spec) and which of those exist; run check first", mutates=False)
def deliver(domain=None):
    d = FreeCAD.ActiveDocument
    if d is None:
        raise ToolFailed("no model open")
    dom = (domain or (get(d) or {}).get("domain") or "").strip().lower()
    if dom not in DUE:
        raise ToolFailed("say domain=", "one of: " + ", ".join(DUE))
    rows = [(n, bool(f(d))) for n, f in DUE[dom]]
    miss = [n for n, ok in rows if not ok]
    return {"summary": ("all %d deliverables present" % len(rows)) if not miss else "missing: " + ", ".join(miss),
            "due": [{"item": n, "present": ok} for n, ok in rows]}
