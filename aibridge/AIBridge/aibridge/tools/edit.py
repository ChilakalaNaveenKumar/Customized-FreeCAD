"""Change what the tools built: `edit` sets any property of any object (names, units and choices checked against the
knowledge base), typed edits rebuild stairs, railings, slab edges, curtain walls, roofs, lifts, furniture, gears and
steel profiles from their own parameters, and move_with / align_to move things together with what sits on them."""
import difflib
import json
import math
import os
import re
import sqlite3

import Draft
import FreeCAD
from FreeCAD import Vector

from .. import units
from ..registry import ToolFailed, doc as _doc, obj as _obj, tool
from . import bim, bimx, bim2, finish, interior, mfg

fl = units.fmt_len


def _fail(msg, hint=None):
    raise ToolFailed(msg, hint)


# ------------------------------------------------------------------ knowledge base

_DB = [None]


def _db():
    if _DB[0] is None:
        here = os.path.dirname(os.path.realpath(__file__))
        cands = [os.environ.get("AIBRIDGE_KB"), os.path.normpath(os.path.join(here, "..", "..", "..", "kb"))]
        _DB[0] = False
        for c in cands:
            p = os.path.join(c, "knowledge.sqlite") if c else ""
            if p and os.path.exists(p):
                try:
                    _DB[0] = sqlite3.connect("file:%s?mode=ro" % p, uri=True, check_same_thread=False)
                except sqlite3.Error:
                    pass
                break
    return _DB[0] or None


def type_id(o):
    """Knowledge-base type id: proxy class for Python features (ArchStairs._Stairs -> Arch::Stairs), else TypeId."""
    px = getattr(o, "Proxy", None)
    db = _db()
    if px is not None and db is not None and not isinstance(px, (str, int, float)):
        cls = type(px)
        key = "%s.%s" % (cls.__module__.split(".")[-1], cls.__name__)
        row = db.execute("select id from object_type where proxy_class=?", (key,)).fetchone()
        if row:
            return row[0]
    return o.TypeId


def _kb_props(tid):
    """name -> {type, group, doc, enum} from the knowledge base (empty when it is missing)."""
    db = _db()
    if db is None:
        return {}
    out = {}
    for n, t, g, dc, en in db.execute("select name, prop_type, grp, doc, enum_json from object_property "
                                      "where type_id=?", (tid,)):
        out[n] = {"type": t, "group": g, "doc": dc or "", "enum": json.loads(en) if en else None}
    return out


# ------------------------------------------------------------------ names

def _norm(s):
    return re.sub(r"[\s_\-.]", "", str(s)).lower()


SYN = {
    "Arch::Wall": {"thickness": "Width", "thick": "Width"},
    "Arch::Stairs": {"steps": "NumberOfSteps", "risers": "NumberOfSteps", "risercount": "NumberOfSteps",
                     "rise": "Height", "totalrise": "Height", "run": "Length", "landing": "Landings",
                     "stringer": "Structure", "stringers": "Structure"},
    "Arch::Roof": {"pitch": "Angles", "slope": "Angles", "angle": "Angles"},
    "Arch::CurtainWall": {"glass": "PanelThickness", "glassthickness": "PanelThickness",
                          "mullionwidth": ["VerticalMullionWidth", "HorizontalMullionWidth"],
                          "mulliondepth": ["VerticalMullionHeight", "HorizontalMullionHeight"],
                          "columns": "VerticalSections", "rows": "HorizontalSections"},
    "gear": {"teeth": "num_teeth", "z": "num_teeth", "width": "height", "facewidth": "height", "thickness": "height",
             "helix": "helix_angle", "bore": "axle_holesize", "pressureangle": "pressure_angle", "m": "module"},
    "FrameForge::Profile": {"rotation": "RotationAngle", "web": "Thickness", "flange": "ThicknessFlange"},
    "Arch::Site": {"truenorth": "Declination", "north": "Declination", "lat": "Latitude", "lon": "Longitude",
                   "lng": "Longitude"},
    "Part::Extrusion": {"height": "LengthFwd", "length": "LengthFwd", "depth": "LengthFwd"},
    "Draft::Polygon": {"sides": "FacesNumber"},
    "Draft::ShapeString": {"text": "String", "size": "Size", "font": "FontFile"},
    "Draft::PathArray": {"copies": "Count", "number": "Count"},
    "Draft::Array": {"copies": "NumberX"},
    "Part::Helix": {"turns": "Height"},
    "Part::Prism": {"sides": "Polygon", "radius": "Circumradius"},
}
SLAB_SYN = {"thickness": "Height", "thick": "Height"}
PSEUDO = ("x", "y", "z", "at", "position", "pos", "rotation", "label", "name")
# read-only results and what to change instead
COMPUTED = {"RiserHeight": "steps (stairs_edit riser=...)", "TreadDepth": "stairs_edit tread=...",
            "PanelNumber": "curtain_wall_edit panel_width/panel_height", "Heights": "roof_edit pitch=...",
            "ApproxWeight": "profile_edit size=...", "Price": "profile_edit size=...",
            "pitch_diameter": "gear_edit module/teeth", "addendum_diameter": "gear_edit module/teeth",
            "root_diameter": "gear_edit module/teeth", "Area": "the outline (slab_edge, reshape)",
            "VerticalMullionNumber": "VerticalSections", "HorizontalMullionNumber": "HorizontalSections",
            "BlondelRatio": "steps and tread", "AbsTop": "Height", "RidgeLength": "roof_edit pitch/overhang",
            "BorderLength": "the roof outline", "Shape": "the parameters that build it"}


def _syn_table(o):
    tid = type_id(o)
    if tid.startswith("freecad.gears::"):
        return SYN["gear"]
    if Draft.getType(o) == "Structure" and getattr(o, "IfcType", "") in ("Slab", "Roof", "Footing"):
        return SLAB_SYN
    return SYN.get(tid, {})


def resolve(o, key):
    """Friendly name -> list of real property names (or one pseudo name like 'x')."""
    k = str(key).strip()
    if k in o.PropertiesList:
        return [k]
    nk = _norm(k)
    for p in o.PropertiesList:
        if _norm(p) == nk:
            return [p]
    syn = _syn_table(o).get(nk)
    if syn:
        syn = syn if isinstance(syn, list) else [syn]
        if all(s in o.PropertiesList for s in syn):
            return syn
    if nk in PSEUDO and hasattr(o, "Placement" if nk not in ("label", "name") else "Label"):
        return [nk]
    pool = {_norm(p): p for p in o.PropertiesList if "Hidden" not in o.getEditorMode(p)}
    near = difflib.get_close_matches(nk, list(pool) + list(_syn_table(o)), n=4, cutoff=0.6)
    names = [pool.get(n, n) for n in near]
    _fail("%s has no property %r" % (o.Label, key), ("did you mean %s? " % ", ".join(names) if names else "") +
          "list them with: edit_options ref=%s" % o.Label)


# ------------------------------------------------------------------ values

_DIMS = ("Width", "Height", "Length", "Thickness", "Radius", "Radius1", "Radius2", "module", "height")
_LIST_ANG = ("Angles",)


def _enum_pick(o, prop, raw, kb):
    try:
        opts = list(o.getEnumerationsOfProperty(prop) or [])
    except Exception:
        opts = []
    opts = opts or (kb.get(prop) or {}).get("enum") or []
    if not opts:
        return raw
    for e in opts:
        if _norm(e) == _norm(raw):
            return e
    _fail("%r is not a valid %s" % (raw, prop), "one of: " + ", ".join(opts))


def _int(raw, prop):
    m = re.match(r"^\s*([+-]?\d+(?:\.0*)?)\s*[a-z ]*$", str(raw).lower())
    if not m:
        _fail("%s needs a whole number, got %r" % (prop, raw), "e.g. %s=18" % prop)
    return int(float(m.group(1)))


def _float(raw, prop):
    if isinstance(raw, (int, float)) and not isinstance(raw, bool):
        return float(raw)
    s = str(raw).strip()
    try:
        return float(s)
    except ValueError:
        pass
    try:
        return units.length(s)
    except units.UnitError:
        try:
            return units.angle(s)
        except units.UnitError:
            _fail("%s needs a number, got %r" % (prop, raw))


def _items(raw):
    if isinstance(raw, (list, tuple)):
        return list(raw)
    s = str(raw).strip()
    if s.startswith("["):
        try:
            return json.loads(s)
        except ValueError:
            s = s.strip("[]")
    return [x.strip() for x in re.split(r"[;|]", s) if x.strip()] if (";" in s or "|" in s) else [s]


def convert(o, prop, raw, kb=None):
    """AI text -> the value to assign (units, choices, links checked); raises ToolFailed with the allowed values."""
    kb = kb or {}
    t = o.getTypeIdOfProperty(prop)
    short = t.split("::")[-1]
    if short == "PropertyEnumeration":
        return _enum_pick(o, prop, str(raw), kb)
    if short in ("PropertyLength", "PropertyDistance"):
        v = units.length(raw)
        if short == "PropertyLength" and (v < 0 or (v == 0 and prop in _DIMS)):
            _fail("%s must be above 0, got %s" % (prop, fl(v)), "give a positive length, e.g. '200mm'")
        return v
    if short == "PropertyAngle":
        return units.angle(raw, ratio=True)
    if short == "PropertyBool":
        return units.boolean(raw, prop)
    if short in ("PropertyInteger", "PropertyIntegerConstraint", "PropertyPercent"):
        v = _int(raw, prop)
        if short == "PropertyPercent" and not 0 <= v <= 100:
            _fail("%s is a percentage 0..100" % prop)
        return v
    if short in ("PropertyFloat", "PropertyFloatConstraint", "PropertyPrecision", "PropertyQuantity",
                 "PropertyQuantityConstraint"):
        return _float(raw, prop)
    if short in ("PropertyFloatList", "PropertyLengthList"):
        old = list(getattr(o, prop) or [])
        ang = prop in _LIST_ANG
        conv = (lambda x: units.angle(x, ratio=True)) if ang else (lambda x: units.length(x) if not isinstance(
            x, (int, float)) else float(x))
        vals = [conv(x) for x in _items(raw)]
        if len(vals) == 1 and len(old) > 1:
            if ang:   # one pitch for a roof: gable ends (90 deg) stay upright
                return [x if abs(x - 90.0) < 1e-6 else vals[0] for x in old]
            return vals * len(old)
        if old and len(vals) != len(old):
            _fail("%s has %d values, got %d" % (prop, len(old), len(vals)), "give one value for all, or %d "
                  "separated by ';'" % len(old))
        return vals
    if short in ("PropertyVector", "PropertyPosition", "PropertyVectorDistance"):
        return units.point(raw)
    if short in ("PropertyLink", "PropertyLinkGlobal", "PropertyLinkHidden"):
        return None if str(raw).strip().lower() in ("", "none", "null") else _obj(str(raw).strip())
    if short in ("PropertyLinkList", "PropertyLinkListHidden"):
        return [_obj(str(x).strip()) for x in _items(str(raw).replace(",", ";"))]
    if short in ("PropertyString", "PropertyFont", "PropertyFile", "PropertyFileIncluded"):
        return str(raw)
    if short == "PropertyStringList":
        return [str(x) for x in _items(raw)]
    if short in ("PropertyColor", "PropertyMaterial"):
        return finish.rgb(raw)
    if short == "PropertyPlacement":
        _fail("set the position with x, y, z, at or rotation", "e.g. edit ref=%s values=\"at=2m,3m; rotation=90deg\""
              % o.Label)
    _fail("%s is a %s, which edit cannot set" % (prop, short), "use the tool that made %s" % o.Label)


def readable(o, prop, v=None):
    v = getattr(o, prop) if v is None else v
    t = o.getTypeIdOfProperty(prop) if prop in o.PropertiesList else ""
    if isinstance(v, FreeCAD.Units.Quantity):
        v = v.Value
    if isinstance(v, bool):
        return str(v).lower()
    if isinstance(v, float):
        if "Length" in t or "Distance" in t:
            return fl(v)
        if "Angle" in t:
            return units.fmt_angle(v)
        return "%g" % round(v, 4)
    if isinstance(v, (list, tuple)):
        if v and all(isinstance(x, (int, float)) for x in v):
            f = units.fmt_angle if prop in _LIST_ANG else (fl if prop in ("Overhang", "Thickness", "Runs",
                                                                           "WidthOfLanding") else lambda x: "%g" % x)
            return "[%s]" % ", ".join(f(x) for x in v[:12])
        return "[%s]" % ", ".join(getattr(x, "Label", str(x)) for x in v[:12])
    if isinstance(v, FreeCAD.Vector):
        return "(%s, %s, %s)" % (fl(v.x), fl(v.y), fl(v.z))
    if hasattr(v, "Label"):
        return v.Label
    return str(v)


def _locked(o, prop):
    """Why prop cannot be set (read-only, computed, driven by an expression), else None."""
    if prop in ("Shape", "Proxy", "ExpressionEngine"):
        return "computed from the parameters"
    if "ReadOnly" in o.getEditorMode(prop) or (prop in COMPUTED and prop != "Area") or \
            (prop == "Area" and Draft.getType(o) == "Space"):
        return "read-only (computed)" + ("; change %s instead" % COMPUTED[prop] if prop in COMPUTED else "")
    try:
        status = o.getPropertyStatus(prop)
        if "ReadOnly" in status or "Output" in status:
            return "read-only" + ("; change %s instead" % COMPUTED[prop] if prop in COMPUTED else "")
    except Exception:
        pass
    for path, _expr in getattr(o, "ExpressionEngine", []) or []:
        if path.lstrip(".") == prop:
            return "driven by the expression %s" % _expr
    return None


def _parse_values(values, prop, value):
    """values as a dict, JSON, or 'a=1; b=2' text; prop+value for one property."""
    out = []
    if values is not None:
        if isinstance(values, dict):
            out = list(values.items())
        else:
            s = str(values).strip()
            if s.startswith("{"):
                try:
                    out = list(json.loads(s).items())
                except ValueError:
                    _fail("values is not valid JSON", "use 'width=1.2m; steps=18' or {\"width\": \"1.2m\"}")
            else:
                for part in re.split(r"[;\n]+", s):
                    if not part.strip():
                        continue
                    if "=" not in part and ":" not in part:
                        _fail("cannot read %r in values" % part.strip(), "write name=value pairs separated by ';', "
                              "e.g. values=\"width=1.2m; steps=18\"")
                    k, _, v = part.partition("=") if "=" in part else part.partition(":")
                    out.append((k.strip(), v.strip()))
    if prop is not None:
        if value is None:
            _fail("give value= with prop=", "e.g. edit ref=Stairs prop=width value=1.2m")
        out.append((prop, value))
    if not out:
        _fail("nothing to change", "give values=\"name=value; ...\" or prop= + value= (edit_options lists the names)")
    return out


def _pseudo(pl, key, raw):
    """Apply x / y / z / at / rotation to the working placement pl."""
    b = pl.Base
    if key in ("x", "y", "z"):
        setattr(b, key, units.length(raw))
    elif key in ("at", "position", "pos"):
        p = units.point(raw)
        three = len(str(raw).split(",")) == 3 or (isinstance(raw, (list, tuple)) and len(raw) == 3)
        b = Vector(p.x, p.y, p.z if three else b.z)
    if key == "rotation":
        pl.Rotation = FreeCAD.Rotation(Vector(0, 0, 1), units.angle(raw))
    pl.Base = b


def plan(o, pairs):
    """Check every change before touching the model: [(prop, new value, old readable)]."""
    kb = _kb_props(type_id(o))
    out, seen = [], set()
    pl = FreeCAD.Placement(o.Placement) if hasattr(o, "Placement") else None
    moved = False
    for key, raw in pairs:
        for prop in resolve(o, key):
            if prop in ("label", "name"):
                out.append(("Label", str(raw), o.Label))
                continue
            if prop in PSEUDO:
                try:
                    _pseudo(pl, prop, raw)
                except units.UnitError as e:
                    raise ToolFailed("%s: %s" % (prop, e), getattr(e, "hint", None))
                moved = True
                continue
            why = _locked(o, prop)
            if why:
                _fail("%s.%s is %s" % (o.Label, prop, why), "edit_options ref=%s lists what can be set" % o.Label)
            if prop in seen:
                _fail("%s is given twice (as %r)" % (prop, key))
            seen.add(prop)
            try:
                v = convert(o, prop, raw, kb)
            except units.UnitError as e:
                raise ToolFailed("%s: %s" % (prop, e), getattr(e, "hint", None))
            out.append((prop, v, readable(o, prop)))
    if moved:
        out.append(("Placement", pl, _place_text(o.Placement)))
    return out


def _place_text(pl):
    s = "at (%s, %s, %s)" % (fl(pl.Base.x), fl(pl.Base.y), fl(pl.Base.z))
    if abs(pl.Rotation.Angle) > 1e-9:
        s += " turned %s" % units.fmt_angle(math.degrees(pl.Rotation.Angle) * (1 if pl.Rotation.Axis.z >= 0 else -1))
    return s


# ------------------------------------------------------------------ shape report

def _shape(o):
    if o.TypeId == "App::Part" and "AIKind" in o.PropertiesList:
        try:
            return interior.world(o, hardware=False)
        except Exception:
            return None
    sh = getattr(o, "Shape", None)
    try:
        return None if sh is None or sh.isNull() else sh
    except Exception:
        return None


def measure(o):
    sh = _shape(o)
    if sh is None:
        return None
    bb = sh.BoundBox
    try:
        vol = sh.Volume if sh.Solids else 0.0
    except Exception:
        vol = 0.0
    return {"bb": bb, "vol": vol}


def _bbtxt(bb):
    return "%s x %s x %s" % (fl(bb.XLength), fl(bb.YLength), fl(bb.ZLength))


def shape_change(a, b):
    if not a or not b:
        return ""
    s = ""
    if _bbtxt(a["bb"]) != _bbtxt(b["bb"]):
        s = "size %s -> %s" % (_bbtxt(a["bb"]), _bbtxt(b["bb"]))
    if (a["bb"].Center - b["bb"].Center).Length > 0.5:
        c = b["bb"].Center - a["bb"].Center
        s += ("; " if s else "") + "centre moved %s, %s, %s" % (fl(c.x), fl(c.y), fl(c.z))
    if a["vol"] and b["vol"] and abs(b["vol"] - a["vol"]) > 1e-6 * max(a["vol"], 1.0):
        s += ("; " if s else "") + "volume %s -> %s (%+.1f%%)" % (units.fmt_volume(a["vol"]), units.fmt_volume(b["vol"]),
                                                                  100.0 * (b["vol"] - a["vol"]) / a["vol"])
    return s


def snapshot(d):
    out = {}
    for x in d.Objects:
        sh = getattr(x, "Shape", None)
        try:
            bb = sh.BoundBox if sh is not None and not sh.isNull() else None
        except Exception:
            bb = None
        pl = getattr(x, "Placement", None)
        out[x.Name] = (tuple(round(c, 1) for c in (bb.XMin, bb.YMin, bb.ZMin, bb.XMax, bb.YMax, bb.ZMax)) if bb
                       else None, str(pl) if pl is not None else None)
    return out


def _relation(o, x):
    if o in (getattr(x, "Hosts", None) or []):
        return "in it"
    if x in (getattr(o, "Group", None) or []) or (getattr(o, "IfcType", "") == "Building Storey" and
                                                  x in bim._members(o)):
        return "on it"
    try:
        if x.TypeId != "App::Part" and o in x.OutListRecursive() and (getattr(x, "Group", None) or
                                                                      getattr(x, "IfcType", "") == "Building Storey"):
            return "holds it"
    except Exception:
        pass
    if getattr(x, "LinkedObject", None) is o:
        return "linked copy"
    if Draft.getType(x) == "Clone" and o in (getattr(x, "Objects", None) or []):
        return "clone"
    if x.TypeId == "App::Part" and "AIKind" in x.PropertiesList:
        return "furniture"
    try:
        if o in x.OutListRecursive():
            return "built on it"
    except Exception:
        pass
    return "also changed"


def dependents(d, o, before, skip=()):
    """Objects other than o (and its own inputs) whose shape or position changed."""
    after = snapshot(d)
    inputs, todo = set(), list(o.OutList)
    while todo:
        x = todo.pop()
        if x.Name not in inputs:
            inputs.add(x.Name)
            todo += x.OutList
    out = []
    hosted = {h.Name for h in bim._hosted(o)}
    for name, sig in after.items():
        x = d.getObject(name)
        if x is None or x is o or name in inputs or name in skip or name not in before:
            continue
        if before[name] == sig and name not in hosted:
            continue
        if x.TypeId in ("App::DocumentObjectGroup",) or getattr(x, "IfcType", "") in ("Building Storey",
                                                                                     "Building", "Site"):
            continue   # containers only change because something inside them did
        if not x.Visibility and not hasattr(x, "Hosts"):
            continue   # hidden helper geometry (bodies, voids)
        out.append("%s (%s)" % (x.Label, "in it, re-cut" if name in hosted else _relation(o, x)))
    return out


def _result(o, changes, m0, before, extra="", skip=()):
    d = o.Document
    m1 = measure(o)
    deps = dependents(d, o, before, skip)
    s = "%s: %s" % (o.Label, "; ".join(changes)) if changes else o.Label
    sc = shape_change(m0, m1)
    if sc:
        s += ". Shape: " + sc
    if extra:
        s += ". " + extra
    if deps:
        s += ". Also changed: " + ", ".join(deps[:12]) + (" and %d more" % (len(deps) - 12) if len(deps) > 12 else "")
    res = {"id": o.Label, "summary": s, "changes": changes}
    if deps:
        res["dependents"] = deps
    if m1:
        res["size"] = _bbtxt(m1["bb"])
    return res


def _valid(o):
    sh = _shape(o)
    container = type(getattr(o, "Proxy", None)).__name__ in ("BuildingPart", "_Site")  # no own shape (bimfast)
    if o.TypeId != "App::Part" and getattr(o, "Shape", None) is not None and not container:
        if sh is None or not sh.isValid():
            _fail("%s came out invalid" % o.Label, "it was undone; try other values")
    st = o.State
    if "Invalid" in st or "Error" in st:
        _fail("%s could not be rebuilt with these values" % o.Label, "it was undone; try other values")


# ------------------------------------------------------------------ edit

@tool("edit", "Change any object's properties in one step: ref + values='width=1.2m; steps=18; structure=massive' "
      "(friendly names, units and choices checked, read-only ones refused); reports old -> new, size/volume change "
      "and what else changed (doors in walls, things on a level, copies)")
def edit(ref, values=None, prop=None, value=None, dry_run=False):
    d = _doc()
    o = _obj(ref)
    todo = plan(o, _parse_values(values, prop, value))
    if units.boolean(dry_run, "dry_run"):
        return {"id": o.Label, "summary": "would set %s" % "; ".join(
            "%s %s -> %s" % (p, old, readable(o, p, v) if p in o.PropertiesList and p != "Placement" else
                             _place_text(v) if p == "Placement" else v) for p, v, old in todo)}
    before, m0 = snapshot(d), measure(o)
    for p, v, _old in todo:
        try:
            setattr(o, p, v)
        except Exception as e:
            _fail("cannot set %s.%s to %s: %s" % (o.Label, p, readable(o, p, v) if p != "Placement" else v, e),
                  "check the value against edit_options ref=%s" % o.Label)
    if any(p == "Placement" for p, _v, _o in todo):
        for h in bim._hosted(o):
            h.touch()
    d.recompute()
    _valid(o)
    changes = ["%s %s -> %s" % (p, old, _place_text(o.Placement) if p == "Placement" else readable(o, p))
               for p, _v, old in todo]
    return _result(o, changes, m0, before)


@tool("edit_options", "List what edit can change on an object: each property with its value, kind (length, angle, "
      "choice...), allowed choices and meaning, plus read-only ones and the typed edit tool to prefer", mutates=False)
def edit_options(ref, filter=None):
    o = _obj(ref)
    tid = type_id(o)
    kb = _kb_props(tid)
    rows, ro = [], []
    f = _norm(filter) if filter else None
    for p in o.PropertiesList:
        if "Hidden" in o.getEditorMode(p) or p in ("Proxy", "Shape", "ExpressionEngine", "Label2", "Visibility",
                                                    "Placement", "_LinkTouched", "_GroupTouched"):
            continue
        if f and f not in _norm(p) and f not in _norm((kb.get(p) or {}).get("doc", "")):
            continue
        t = o.getTypeIdOfProperty(p).split("::")[-1].replace("Property", "").lower()
        try:
            cur = readable(o, p)
        except Exception:
            cur = "?"
        line = "%s = %s (%s)" % (p, cur[:60], t)
        try:
            en = list(o.getEnumerationsOfProperty(p) or [])
        except Exception:
            en = []
        if en:
            line += " one of: " + ", ".join(en[:12])
        doc = (kb.get(p) or {}).get("doc") or ""
        if not doc:
            try:
                doc = o.getDocumentationOfProperty(p)
            except Exception:
                doc = ""
        if doc:
            line += " - " + doc.strip()[:90]
        (ro if _locked(o, p) else rows).append(line if not _locked(o, p) else "%s [%s]" % (line, _locked(o, p)))
    syn = {k: v for k, v in _syn_table(o).items()}
    typed = _typed_tool(o)
    s = "%s (%s): %d settable, %d read-only%s" % (o.Label, tid, len(rows), len(ro),
                                                   "; prefer %s for this" % typed if typed else "")
    return {"id": o.Label, "type": tid, "summary": s, "settable": rows[:80], "read_only": ro[:30],
            "aliases": syn, "position": "x, y, z, at='x,y[,z]', rotation=deg (about z)", "typed_tool": typed}


def _typed_tool(o):
    tid = type_id(o)
    if tid == "Arch::Stairs" or getattr(o, "AIBimx", "") == "stairs":
        return "stairs_edit"
    if getattr(o, "AIBimx", "") in ("railing", "balcony", "railing glass", "parapet"):
        return "railing_edit"
    if tid == "Arch::CurtainWall":
        return "curtain_wall_edit"
    if tid == "Arch::Roof" or getattr(o, "IfcType", "") == "Roof":
        return "roof_edit"
    if getattr(o, "IfcType", "") == "Slab":
        return "slab_edge"
    if _lift_of(o, quiet=True) is not None:
        return "lift_edit"
    if o.TypeId == "App::Part" and "AIKind" in o.PropertiesList:
        return "furniture_edit"
    if tid.startswith("freecad.gears::"):
        return "gear_edit"
    if tid == "FrameForge::Profile":
        return "profile_edit"
    return None


# ------------------------------------------------------------------ rebuild helpers

def _args(o, prop="AIArgs"):
    raw = getattr(o, prop, None) if prop in o.PropertiesList else None
    if not raw:
        return None
    try:
        return json.loads(raw)
    except ValueError:
        return None


def remove(d, objs):
    """Delete objects with their own hidden bases/bodies; voids are taken out of the hosts they cut first."""
    names, todo = set(), list(objs)
    while todo:
        x = todo.pop()
        if x is None or x.Name in names or d.getObject(x.Name) is None:
            continue
        names.add(x.Name)
        b = getattr(x, "Base", None)
        if b is not None and hasattr(b, "Name") and all(y.Name in names or y is x for y in b.InList):
            todo.append(b)
    for n in names:
        x = d.getObject(n)
        for h in list(x.InList):
            if h.Name in names:
                continue
            for p in ("Subtractions", "Additions"):
                lst = getattr(h, p, None)
                if lst and x in lst:
                    setattr(h, p, [y for y in lst if y is not x])
    left = set(names)
    for _ in range(len(names) + 1):
        for n in sorted(left):
            x = d.getObject(n)
            if x is None:
                left.discard(n)
                continue
            if not [y for y in x.InList if y.Name in left]:
                d.removeObject(n)
                left.discard(n)
        if not left:
            break
    for n in list(left):
        if d.getObject(n) is not None:
            d.removeObject(n)


def _set_args(o, args):
    if "AIArgs" not in o.PropertiesList:
        o.addProperty("App::PropertyString", "AIArgs", "AI", "the call that made it")
    o.AIArgs = json.dumps({k: v for k, v in args.items() if v is not None})


def _vstr(v):
    return "%.4fmm,%.4fmm,%.4fmm" % (v.x, v.y, v.z)


# ------------------------------------------------------------------ stairs

LANDINGS = {"none": "None", "no": "None", "center": "At center", "centre": "At center", "middle": "At center",
            "mid": "At center", "atcenter": "At center", "corners": "At each corner", "eachcorner": "At each corner",
            "ateachcorner": "At each corner"}
FLIGHTS = {"straight": "Straight", "halfturnleft": "HalfTurnLeft", "halfturnright": "HalfTurnRight",
           "uleft": "HalfTurnLeft", "uright": "HalfTurnRight", "left": "HalfTurnLeft", "right": "HalfTurnRight"}
STRUCTS = {"none": "None", "massive": "Massive", "solid": "Massive", "waist": "Massive", "onestringer": "One stringer",
           "stringer": "One stringer", "single": "One stringer", "twostringers": "Two stringers",
           "stringers": "Two stringers", "double": "Two stringers"}


def _pick(table, v, what):
    k = _norm(v)
    if k not in table:
        _fail("unknown %s %r" % (what, v), "one of: " + ", ".join(sorted(set(table))))
    return table[k]


def _target_height(o, z0, to_level, height):
    if height is not None:
        return units.length(height)
    if to_level is None:
        return None
    s = str(to_level).strip()
    if _norm(s) in ("true", "yes", "1", "on"):
        lv = bim._parent_level(o)
        if lv is None:
            _fail("%s is not on a level" % o.Label, "give to_level=<the level it climbs to> or height=")
        return lv.Height.Value
    lv = _obj(s)
    if getattr(lv, "IfcType", "") != "Building Storey":
        _fail("%s is not a level" % lv.Label)
    h = lv.Placement.Base.z - z0
    if h <= 0:
        _fail("%s (at %s) is not above the stairs' foot (%s)" % (lv.Label, fl(lv.Placement.Base.z), fl(z0)))
    return h


def _steps_for(H, n_old, riser_old, steps, riser, changed_h):
    if steps is not None:
        return _int(steps, "steps")
    if riser is not None:
        r = units.length(riser)
        if r <= 0:
            _fail("riser must be above 0")
        return max(2, int(round(H / r)))
    if changed_h:
        return max(2, int(round(H / riser_old)))
    return n_old


def _riser_check(H, n):
    if n < 2:
        _fail("stairs need at least 2 risers")
    if H / n > bim.RISER_MAX:
        _fail("riser %s is too steep (%d risers for %s)" % (fl(H / n), n, fl(H)),
              "use at least %d steps" % math.ceil(H / 190.0))


@tool("stairs_edit", "Change stairs: width, steps or riser (total rise stays, or to_level=true/<level> refits it), "
      "tread, height, landing none|center|corners, landing_depth, flight straight|half_turn_left|right, structure "
      "none|massive|one_stringer|two_stringers, structure_thickness, stringer_width, nosing; works on L/U/spiral too")
def stairs_edit(ref, width=None, steps=None, riser=None, tread=None, height=None, to_level=None, landing=None,
                landing_depth=None, flight=None, structure=None, structure_thickness=None, stringer_width=None,
                nosing=None, tread_thickness=None, keep="center"):
    d = _doc()
    o = _obj(ref)
    before, m0 = snapshot(d), measure(o)
    if type_id(o) == "Arch::Stairs":
        return _stairs_arch(d, o, before, m0, width, steps, riser, tread, height, to_level, landing, landing_depth,
                            flight, structure, structure_thickness, stringer_width, nosing, tread_thickness, keep)
    args = _args(o)
    if getattr(o, "AIBimx", "") != "stairs" or args is None:
        _fail("%s is not stairs built by stairs or stairs_shaped" % o.Label,
              "for other objects use edit ref=%s values=..." % o.Label)
    bad = [k for k, v in (("flight", flight), ("structure", structure), ("structure_thickness", structure_thickness),
                          ("stringer_width", stringer_width), ("nosing", nosing), ("tread_thickness", tread_thickness))
           if v is not None]
    if bad:
        _fail("%s is built as a solid (%s stairs); %s only apply to Arch stairs from the stairs tool" % (
            o.Label, args.get("shape"), ", ".join(bad)), "change width, steps, riser, tread, height, landing")
    lv0, z0, H0 = bimx._lv_default(args.get("level"), args.get("height"))
    lv = bim._parent_level(o)
    n0 = int(args["steps"]) if args.get("steps") else int(round(H0 / o.AIRiser.Value))
    H = _target_height(o, z0, to_level, height)
    n = _steps_for(H or H0, n0, o.AIRiser.Value, steps, riser, H is not None and abs(H - H0) > 0.5)
    _riser_check(H or H0, n)
    new = dict(args)
    if H is not None:
        new["height"] = "%.4fmm" % H
    new["steps"] = n
    for k, v in (("width", width), ("tread", tread)):
        if v is not None:
            if units.length(v) <= 0:
                _fail("%s must be above 0" % k)
            new[k] = v
    if landing is not None:
        if str(args.get("shape", "")).upper() == "SPIRAL":
            _fail("spiral stairs have no landing")
        new["landing"] = landing
    if "split" in new and int(new["split"]) >= n - 1:
        new.pop("split")
    new["name"] = o.Label
    old = "%d risers of %s, %s wide, tread %s" % (n0, fl(o.AIRiser.Value), fl(o.AIStairWidth.Value), fl(o.AITread.Value))
    remove(d, [o])
    res = bimx.stairs_shaped.__wrapped__(**new)
    o2 = d.getObjectsByLabel(res["id"])[0]
    if lv is not None and o2 not in lv.Group:
        lv.Group = lv.Group + [o2]
    d.recompute()
    _valid(o2)
    now = "%d risers of %s, %s wide, tread %s" % (n, fl(o2.AIRiser.Value), fl(o2.AIStairWidth.Value),
                                                 fl(o2.AITread.Value))
    out = _result(o2, ["%s -> %s" % (old, now)], m0, before, skip={o2.Name})
    if res.get("warnings"):
        out["summary"] += "; warning: " + "; ".join(res["warnings"])
        out["warnings"] = res["warnings"]
    return out


def _stairs_arch(d, o, before, m0, width, steps, riser, tread, height, to_level, landing, landing_depth, flight,
                 structure, structure_thickness, stringer_width, nosing, tread_thickness, keep):
    H0, n0, w0 = o.Height.Value, int(o.NumberOfSteps), o.Width.Value
    r0, t0 = H0 / n0, o.TreadDepth.Value
    old = "%d risers of %s, tread %s, %s wide, rise %s, landing %s, %s" % (n0, fl(r0), fl(t0), fl(w0), fl(H0),
                                                                          o.Landings, o.Structure)
    H = _target_height(o, o.Placement.Base.z, to_level, height)
    n = _steps_for(H or H0, n0, r0, steps, riser, H is not None and abs(H - H0) > 0.5)
    H = H or H0
    _riser_check(H, n)
    tr = units.length(tread) if tread is not None else t0
    if tr <= 0:
        _fail("tread must be above 0")
    land = _pick(LANDINGS, landing, "landing") if landing is not None else o.Landings
    if land == "At each corner" and o.Base is None:
        _fail("landings at each corner need stairs drawn on a polyline", "use landing=center, or stairs_shaped")
    w = units.length(width) if width is not None else w0
    if w <= 0:
        _fail("width must be above 0")
    if land != "None" and n < 4:
        _fail("a landing needs at least 4 risers")
    ld = units.length(landing_depth) if landing_depth is not None else (o.LandingDepth.Value or w)
    o.NumberOfSteps = n
    o.Height = H
    o.Landings = land
    if land != "None":
        o.LandingDepth = ld
    if flight is not None:
        o.Flight = _pick(FLIGHTS, flight, "flight")
    if structure is not None:
        o.Structure = _pick(STRUCTS, structure, "structure")
    for prop, v in (("StructureThickness", structure_thickness), ("StringerWidth", stringer_width),
                    ("Nosing", nosing), ("TreadThickness", tread_thickness)):
        if v is not None:
            x = units.length(v)
            if x < 0 or (x == 0 and prop != "Nosing"):
                _fail("%s must be above 0" % prop)
            setattr(o, prop, x)
    if o.Base is None:
        o.Length = tr * (n - 2) + ld if land != "None" else tr * (n - 1)
        if abs(w - w0) > 1e-6:
            k = str(keep).strip().lower()
            if k not in ("center", "centre", "left", "right"):
                _fail("keep must be center, left or right", "the side that stays put when the width changes")
            shift = {"left": 0.0, "right": w - w0}.get(k, (w - w0) / 2.0)
            pl = FreeCAD.Placement(o.Placement)
            pl.Base = pl.Base + pl.Rotation.multVec(Vector(0, shift, 0))
            o.Placement = pl
    o.Width = w
    d.recompute()
    _valid(o)
    top = o.Shape.BoundBox.ZMax - o.Placement.Base.z
    if abs(top - (H - H / n)) > 2.0:
        _fail("stairs top came out at %s, expected %s" % (fl(top), fl(H - H / n)),
              "Arch could not build this combination; try other landing/flight values")
    now = "%d risers of %s, tread %s, %s wide, rise %s, landing %s, %s" % (
        n, fl(H / n), fl(o.TreadDepth.Value), fl(w), fl(H), o.Landings, o.Structure)
    warn = bim.stair_warnings(H / n, o.TreadDepth.Value, H)
    out = _result(o, ["%s -> %s" % (old, now)], m0, before)
    if warn:
        out["summary"] += "; warning: " + "; ".join(warn)
        out["warnings"] = warn
    return out


# ------------------------------------------------------------------ railing

RAIL_KINDS = {"railing": "railing", "rods": "railing", "rod": "railing", "balusters": "railing", "bars": "railing",
              "steel": "railing", "glass": "balcony", "glazed": "balcony", "balcony": "balcony", "parapet": "parapet",
              "wall": "parapet", "solid": "parapet", "masonry": "parapet"}


def _rail_set(o):
    args = _args(o)
    if args is None:
        _fail("%s was not made by the railing tool (or before it remembered its inputs)" % o.Label,
              "delete it and run railing again; then railing_edit can change it")
    made = [o.Document.getObject(n) for n in (json.loads(o.AIMade) if "AIMade" in o.PropertiesList else [o.Name])]
    return args, [x for x in made if x is not None]


def rebuild_railing(d, o, **over):
    args, made = _rail_set(o)
    first = made[0].Label
    new = dict(args)
    if over.get("kind") is not None and over["kind"] != args.get("kind") and over.get("thickness") is None:
        new.pop("thickness", None)
    new.update({k: v for k, v in over.items() if v is not None})
    new["name"] = first
    remove(d, made)
    res = bimx.railing.__wrapped__(**new)
    return res


@tool("railing_edit", "Change a railing, balcony edge or parapet: kind rods|glass|parapet (swaps the build), height, "
      "thickness, edges ('all' or '0,2' of its slab), material; rebuilt from its own inputs so it stays on its slab")
def railing_edit(ref, kind=None, height=None, thickness=None, edges=None, material=None):
    d = _doc()
    o = _obj(ref)
    args, made = _rail_set(o)
    k = _pick(RAIL_KINDS, kind, "kind") if kind is not None else None
    for v, nm in ((height, "height"), (thickness, "thickness")):
        if v is not None and units.length(v) <= 0:
            _fail("%s must be above 0" % nm)
    if edges is not None and args.get("ref") is None:
        _fail("edges apply to railings built on a slab edge (ref=)", "this one follows points; rebuild it with railing")
    before = snapshot(d)
    m0 = [measure(x) for x in made]
    old = "%s %s high (%s)" % (args.get("kind", "railing"), fl(made[0].Shape.BoundBox.ZLength),
                               ", ".join(x.Label for x in made))
    res = rebuild_railing(d, o, kind=k, height=height, thickness=thickness, edges=edges, material=material)
    d.recompute()
    new = [d.getObjectsByLabel(x)[0] for x in res["ids"]]
    for x in new:
        _valid(x)
    vol0 = sum(m["vol"] for m in m0 if m)
    vol1 = sum(measure(x)["vol"] for x in new)
    now = "%s %s high (%s)" % (k or args.get("kind", "railing"), fl(new[0].Shape.BoundBox.ZLength),
                               ", ".join(x.Label for x in new))
    out = _result(new[0], ["%s -> %s" % (old, now)], m0[0], before, "volume of all parts %s -> %s" % (
        units.fmt_volume(vol0), units.fmt_volume(vol1)), skip={x.Name for x in new})
    out["ids"] = [x.Label for x in new]
    return out


# ------------------------------------------------------------------ slab / balcony edge

def _outline(s):
    b = getattr(s, "Base", None)
    if b is None or not hasattr(b, "Points") or not getattr(b, "Closed", False):
        _fail("%s is not a slab drawn from a closed outline" % s.Label, "slab_edge works on slabs made by slab")
    return b, [b.Placement.multVec(p) for p in b.Points]


def _signed_area(pts):
    return sum(pts[i].x * pts[(i + 1) % len(pts)].y - pts[(i + 1) % len(pts)].x * pts[i].y
               for i in range(len(pts))) / 2.0


def _meet(a, u, c, v):
    den = u.x * v.y - u.y * v.x
    if abs(den) < 1e-9:
        return None
    t = ((c.x - a.x) * v.y - (c.y - a.y) * v.x) / den
    return a + u * t


def _edge_index(pts, side):
    n = len(pts)
    ccw = _signed_area(pts) > 0
    s = str(side).strip().lower()
    if re.match(r"^\d+$", s):
        i = int(s)
        if i >= n:
            _fail("edge %d does not exist; the outline has edges 0..%d" % (i, n - 1))
        return i
    if s not in finish.SIDES:
        _fail("side must be north, south, east, west or an edge number 0..%d" % (n - 1))
    want = finish.SIDES[s]
    best = None
    for i in range(n):
        a, b = pts[i], pts[(i + 1) % n]
        u = Vector(b.x - a.x, b.y - a.y, 0)
        if u.Length < 1e-6:
            continue
        u.normalize()
        nrm = Vector(u.y, -u.x, 0) if ccw else Vector(-u.y, u.x, 0)
        if nrm.dot(want) > 0.98:
            key = ((a + b) * 0.5).dot(want)
            if best is None or key > best[0] + 1e-6:
                best = (key, i)
    if best is None:
        _fail("%s has no straight edge facing %s" % ("the outline", s), "give the edge number instead (0..%d)" %
              (n - 1))
    return best[1]


@tool("slab_edge", "Push a slab or balcony edge out or in: side north|south|east|west or edge number, by=+600mm "
      "(outward) or to=<x or y coordinate>; thickness (top stays); railings built on that slab follow")
def slab_edge(ref, side=None, by=None, to=None, thickness=None):
    d = _doc()
    s = _obj(ref)
    if Draft.getType(s) != "Structure":
        _fail("%s is a %s, not a slab" % (s.Label, Draft.getType(s)), "slab_edge works on slabs and balconies")
    base, pts = _outline(s)
    if side is None and thickness is None:
        _fail("give side + by/to, or thickness", "e.g. slab_edge ref=Balcony side=south by=600mm")
    before, m0 = snapshot(d), measure(s)
    a0 = abs(_signed_area(pts))
    changes = []
    if side is not None:
        if (by is None) == (to is None):
            _fail("give by=<distance, + is outward> or to=<coordinate>, not both")
        i = _edge_index(pts, side)
        n = len(pts)
        ccw = _signed_area(pts) > 0
        a, b = pts[i], pts[(i + 1) % n]
        u = Vector(b.x - a.x, b.y - a.y, 0)
        u.normalize()
        nrm = Vector(u.y, -u.x, 0) if ccw else Vector(-u.y, u.x, 0)
        if by is not None:
            dist = units.length(by)
        else:
            t = units.length(to)
            if abs(nrm.x) > abs(nrm.y):
                dist = (t - a.x) / nrm.x
            else:
                dist = (t - a.y) / nrm.y
        if abs(dist) < 1e-6:
            _fail("the edge is already there")
        pa, pb = pts[i - 1], pts[(i + 2) % n]
        na, nb = a + nrm * dist, b + nrm * dist
        ua = Vector(a.x - pa.x, a.y - pa.y, 0)
        ub = Vector(pb.x - b.x, pb.y - b.y, 0)
        new_a = _meet(pa, ua, na, u) if ua.Length > 1e-9 else None
        new_b = _meet(b, ub, nb, u) if ub.Length > 1e-9 else None
        newpts = list(pts)
        newpts[i] = Vector(new_a.x, new_a.y, a.z) if new_a is not None else na
        newpts[(i + 1) % n] = Vector(new_b.x, new_b.y, b.z) if new_b is not None else nb
        import Part
        try:
            f = Part.Face(Part.makePolygon(newpts + [newpts[0]]))
            ok = f.isValid() and f.Area > 1.0 and (_signed_area(newpts) > 0) == ccw
        except Exception:
            ok = False
        if not ok or min((newpts[(k + 1) % n] - newpts[k]).Length for k in range(n)) < 1.0:
            _fail("moving edge %d by %s folds the outline" % (i, fl(dist)), "use a smaller distance")
        inv = base.Placement.inverse()
        base.Points = [inv.multVec(p) for p in newpts]
        L = (b - a).Length
        changes.append("edge %d (%s long) moved %s %s" % (i, fl(L), fl(abs(dist)), "out" if dist > 0 else "in"))
    if thickness is not None:
        t1, t0 = units.length(thickness), s.Height.Value
        if t1 <= 0:
            _fail("thickness must be above 0")
        top = s.Shape.BoundBox.ZMax
        pl = FreeCAD.Placement(base.Placement)
        pl.Base = pl.Base + Vector(0, 0, t0 - t1)
        base.Placement = pl
        s.Height = t1
        changes.append("thickness %s -> %s (top stays at %s)" % (fl(t0), fl(t1), fl(top)))
    d.recompute()
    _valid(s)
    _b, pts1 = _outline(s)
    a1 = abs(_signed_area(pts1))
    rails = [x for x in d.Objects if (_args(x) or {}).get("ref") in (s.Label, s.Name) and "AIMade" in x.PropertiesList
             and json.loads(x.AIMade)[0] == x.Name]
    rebuilt = []
    for r in rails:
        res = rebuild_railing(d, r)
        rebuilt += res["ids"]
    if rebuilt:
        d.recompute()
    extra = "area %.2f m2 -> %.2f m2" % (a0 / 1e6, a1 / 1e6)
    if rebuilt:
        extra += "; railings rebuilt along the new edge: %s" % ", ".join(rebuilt)
    out = _result(s, changes, m0, before, extra,
                  skip={o.Name for lb in rebuilt for o in d.getObjectsByLabel(lb)})
    out["area"] = "%.2f m2" % (a1 / 1e6)
    return out


# ------------------------------------------------------------------ curtain wall

@tool("curtain_wall_edit", "Change a curtain wall: panel_width / panel_height (mullion spacing), mullion 'w x d' (or "
      "mullion_width, mullion_depth), glass thickness, height")
def curtain_wall_edit(ref, panel_width=None, panel_height=None, mullion=None, mullion_width=None, mullion_depth=None,
                      glass=None, height=None):
    d = _doc()
    o = _obj(ref)
    if type_id(o) != "Arch::CurtainWall":
        _fail("%s is not a curtain wall" % o.Label, "use edit for other objects")
    before, m0 = snapshot(d), measure(o)
    edges = o.Base.Shape.Edges if o.Base is not None else []
    if not edges:
        _fail("%s has no baseline" % o.Label)
    L = sum(e.Length for e in edges)
    h0 = o.Height.Value
    old = "%d panels about %s x %s, mullions %s x %s, glass %s, %s high" % (
        o.PanelNumber, fl(L / len(edges) / o.VerticalSections), fl(h0 / o.HorizontalSections),
        fl(o.VerticalMullionWidth.Value), fl(o.VerticalMullionHeight.Value), fl(o.PanelThickness.Value), fl(h0))
    h = units.length(height) if height is not None else h0
    if h <= 0:
        _fail("height must be above 0")
    if height is not None:
        o.Height = h
    if panel_width is not None:
        pw = units.length(panel_width)
        if pw < 300:
            _fail("panels must be at least 300 mm", "panel_width=1.2m is typical")
        o.VerticalSections = max(1, int(round(L / len(edges) / pw)))
    if panel_height is not None:
        ph = units.length(panel_height)
        if ph < 300:
            _fail("panels must be at least 300 mm")
        o.HorizontalSections = max(1, int(round(h / ph)))
    elif height is not None:
        o.HorizontalSections = max(1, int(round(h / (h0 / o.HorizontalSections))))
    mw = md = None
    if mullion is not None:
        mw, md = bimx._size2(mullion, "mullion")
    mw = units.length(mullion_width) if mullion_width is not None else mw
    md = units.length(mullion_depth) if mullion_depth is not None else md
    for v, props in ((mw, ("VerticalMullionWidth", "HorizontalMullionWidth")),
                     (md, ("VerticalMullionHeight", "HorizontalMullionHeight"))):
        if v is not None:
            if v <= 0:
                _fail("mullion sizes must be above 0")
            for p in props:
                setattr(o, p, v)
    if glass is not None:
        g = units.length(glass)
        if g <= 0:
            _fail("glass must be above 0")
        o.PanelThickness = g
    d.recompute()
    _valid(o)
    now = "%d panels about %s x %s, mullions %s x %s, glass %s, %s high" % (
        o.PanelNumber, fl(L / len(edges) / o.VerticalSections), fl(o.Height.Value / o.HorizontalSections),
        fl(o.VerticalMullionWidth.Value), fl(o.VerticalMullionHeight.Value), fl(o.PanelThickness.Value),
        fl(o.Height.Value))
    out = _result(o, ["%s -> %s" % (old, now)], m0, before)
    out["panels"] = o.PanelNumber
    return out


# ------------------------------------------------------------------ roof

def _roof_walls(r):
    return [w for w in r.InList if Draft.getType(w) == "Wall" and r in (w.Subtractions or [])]


@tool("roof_edit", "Change a roof: pitch (deg or rise/run like 6/12), overhang, thickness, or style hip|gable|shed|"
      "flat (rebuilds on the same outline; gable walls are refitted to the new roof)")
def roof_edit(ref, pitch=None, overhang=None, thickness=None, style=None, high_side="north"):
    d = _doc()
    r = _obj(ref)
    arch = type_id(r) == "Arch::Roof"
    if not arch and not (Draft.getType(r) == "Structure" and getattr(r, "IfcType", "") == "Roof"):
        _fail("%s is not a roof" % r.Label)
    before, m0 = snapshot(d), measure(r)
    walls = _roof_walls(r)
    cur = _roof_style(r) if arch else "flat"
    st = str(style).strip().lower() if style is not None else cur
    if st not in ("hip", "gable", "shed", "flat"):
        _fail("style must be hip, gable, shed or flat")
    a = units.angle(pitch, ratio=True) if pitch is not None else None
    if a is not None and not 0 < a < 90:
        _fail("pitch must be between 0 and 90 degrees")
    ov = units.length(overhang) if overhang is not None else None
    t = units.length(thickness) if thickness is not None else None
    if (ov is not None and ov < 0) or (t is not None and t <= 0):
        _fail("overhang cannot be negative and thickness must be above 0")
    top0 = r.Shape.BoundBox.ZMax
    if st != cur:
        return _roof_rebuild(d, r, walls, cur, st, a, ov, t, high_side, before, m0)
    if not arch:
        if a is not None:
            _fail("a flat roof has no pitch", "give style=hip (or gable/shed) with pitch")
        if ov is not None:
            _fail("the overhang of a flat roof is part of its outline", "use slab_edge on %s to push its edges" %
                  r.Label)
        if t is None:
            _fail("nothing to change", "give thickness, or style= to rebuild it as a pitched roof")
        t0 = r.Height.Value
        r.Height = t
        d.recompute()
        _valid(r)
        return _result(r, ["thickness %s -> %s" % (fl(t0), fl(t))], m0, before)
    old = "pitch %s, overhang %s, thickness %s, top %s" % (
        units.fmt_angle(max(x for x in r.Angles if x < 89.9)), fl(r.Overhang[0]), fl(r.Thickness[0]), fl(top0))
    if a is not None:
        r.Angles = [x if abs(x - 90.0) < 1e-6 else a for x in r.Angles]
    if ov is not None:
        r.Overhang = [ov] * len(r.Overhang)
    if t is not None:
        r.Thickness = [t] * len(r.Thickness)
    d.recompute()
    _valid(r)
    refit = _refit_walls(d, r, walls)
    now = "pitch %s, overhang %s, thickness %s, top %s" % (
        units.fmt_angle(max(x for x in r.Angles if x < 89.9)), fl(r.Overhang[0]), fl(r.Thickness[0]),
        fl(r.Shape.BoundBox.ZMax))
    return _result(r, ["%s -> %s" % (old, now)], m0, before, refit)


def _roof_style(r):
    ang = list(r.Angles)
    up = [x for x in ang if abs(x - 90.0) < 1e-6]
    if not up:
        return "hip"
    return "gable" if len(up) == 2 and len(ang) == 4 and abs(ang[0] - ang[2]) < 1e-6 else "shed"


def _refit_walls(d, r, walls):
    if not walls:
        return ""
    for w in walls:
        w.Height = r.Shape.BoundBox.ZMax - w.Shape.BoundBox.ZMin + 50.0
    d.recompute()
    return "gable walls refitted: %s" % ", ".join(w.Label for w in walls)


def _roof_rebuild(d, r, walls, cur, st, a, ov, t, high_side, before, m0):
    base = r.Base
    pts = [base.Placement.multVec(p) for p in base.Points]
    z = pts[0].z
    if cur != "flat":
        a = a if a is not None else max(x for x in r.Angles if x < 89.9)
        ov = ov if ov is not None else r.Overhang[0]
        t = t if t is not None else r.Thickness[0]
    else:
        a = a if a is not None else 30.0
        ov = ov if ov is not None else 0.0
        t = t if t is not None else r.Height.Value
    lv = bim._parent_level(r)
    label = r.Label
    for w in walls:
        w.Subtractions = [x for x in w.Subtractions if x is not r]
        if "AIEaveHeight" in w.PropertiesList and st not in ("gable", "shed"):
            w.Height = w.AIEaveHeight
    remove(d, [r])
    d.recompute()
    kw = dict(pitch="%.6fdeg" % a, thickness="%.4fmm" % t, overhang="%.4fmm" % ov, style=st, name=label,
              high_side=high_side, elevation="%.4fmm" % z)
    if lv is not None:
        kw["level"] = lv.Label
    if walls and st in ("gable", "shed") and len(walls) == 1:
        w = walls[0]
        if "AIEaveHeight" in w.PropertiesList:
            w.Height = w.AIEaveHeight
            d.recompute()
        kw["ref"] = w.Label
        kw.pop("elevation")
    else:
        kw["outline"] = ";".join("%.4fmm,%.4fmm" % (p.x, p.y) for p in pts)
    res = bim.roof.__wrapped__(**kw)
    r2 = d.getObjectsByLabel(res["id"])[0]
    _valid(r2)
    out = _result(r2, ["style %s -> %s" % (cur, st), res["summary"]], m0, before, skip={r2.Name})
    return out


# ------------------------------------------------------------------ lift

def _lift_of(o, quiet=False):
    """The shaft wall that remembers the lift call, from any part of the lift (shaft, car, door, void)."""
    if "AIMade" in o.PropertiesList and (_args(o) or {}).get("car") is not None:
        return o
    for x in o.Document.Objects:
        if "AIMade" in x.PropertiesList and (_args(x) or {}).get("car") is not None:
            try:
                if o.Name in json.loads(x.AIMade):
                    return x
            except ValueError:
                pass
    if quiet:
        return None
    _fail("%s is not part of a lift made by the lift tool" % o.Label, "pick the lift shaft, car or a landing door")


def _find(ref):
    d = _doc()
    try:
        return _obj(ref)
    except LookupError:
        for suffix in (" shaft", " car"):
            hits = d.getObjectsByLabel(str(ref).strip() + suffix)
            if hits:
                return hits[0]
        raise


def _center_of(d, ref):
    """Plan centre of a room, slab, any object, or 'building' (all slabs)."""
    s = str(ref).strip()
    if s.lower() == "building":
        slabs = [o for o in d.Objects if Draft.getType(o) == "Structure" and getattr(o, "IfcType", "") == "Slab"]
        if not slabs:
            _fail("no slabs to find the building centre", "give center_in=<room or slab label>")
        bb = slabs[0].Shape.BoundBox
        for x in slabs[1:]:
            bb.add(x.Shape.BoundBox)
        return Vector(bb.Center.x, bb.Center.y, 0), "the building"
    try:
        name, (pts, _z, _h) = finish._room(d, s)
        import Part
        c = Part.Face(Part.makePolygon(pts + [pts[0]])).CenterOfMass
        return Vector(c.x, c.y, 0), "room %s" % name
    except ToolFailed:
        pass
    o = _obj(s)
    sh = _shape(o)
    if sh is None:
        _fail("%s has no shape to centre on" % o.Label)
    lift = _lift_of(o, quiet=True)
    c = units.point(_args(lift)["at"]) if lift is not None else sh.BoundBox.Center
    return Vector(c.x, c.y, 0), o.Label


@tool("lift_edit", "Change a lift and keep its shaft voids through every slab in sync: move it (at='x,y', by='dx,dy' "
      "or center_in=<room|slab|building>), car 'w x d', shaft 'w x d', wall, pit, overrun, door_side, door_width, "
      "machine_room, lobby")
def lift_edit(ref, at=None, by=None, center_in=None, car=None, shaft=None, wall=None, pit=None, overrun=None,
              door_side=None, door_width=None, machine_room=None, lobby=None):
    d = _doc()
    o = _lift_of(_find(ref))
    args = _args(o)
    made = [d.getObject(n) for n in json.loads(o.AIMade)]
    made = [x for x in made if x is not None]
    before = snapshot(d)
    m0 = measure(o)
    c0 = units.point(args["at"])
    if sum(x is not None for x in (at, by, center_in)) > 1:
        _fail("give one of at, by or center_in")
    new = dict(args)
    where = ""
    if at is not None:
        c = units.point(at)
    elif by is not None:
        c = c0 + units.point(by)
    elif center_in is not None:
        c, where = _center_of(d, center_in)
    else:
        c = c0
    new["at"] = "%.4fmm,%.4fmm" % (c.x, c.y)
    for k, v in (("car", car), ("shaft", shaft), ("wall", wall), ("pit", pit), ("overrun", overrun),
                 ("door_side", door_side), ("door_width", door_width), ("machine_room", machine_room),
                 ("lobby", lobby)):
        if v is not None:
            new[k] = v
    if car is not None and shaft is None and args.get("shaft") is None:
        new.pop("shaft", None)   # shaft follows a new car size
    new["name"] = args.get("name") or (o.Label[:-len(" shaft")] if o.Label.endswith(" shaft") else o.Label)
    hosts0 = sorted({h.Label for x in made for h in x.InList if x in (getattr(h, "Subtractions", None) or [])
                     and h.Name not in {m.Name for m in made}})
    remove(d, made)
    d.recompute()
    res = bim2.lift.__wrapped__(**new)
    d.recompute()
    o2 = d.getObjectsByLabel(res["id"])[0]
    _valid(o2)
    made2 = [d.getObject(n) for n in json.loads(o2.AIMade)]
    hosts1 = sorted({h.Label for x in made2 if x is not None for h in x.InList
                     if x in (getattr(h, "Subtractions", None) or [])})
    ch = []
    if (c - c0).Length > 0.5:
        ch.append("moved from (%s, %s) to (%s, %s)%s" % (fl(c0.x), fl(c0.y), fl(c.x), fl(c.y),
                                                         " - centre of %s" % where if where else ""))
    for k in ("car", "shaft", "wall", "pit", "overrun", "door_side", "door_width", "machine_room", "lobby"):
        if new.get(k) != args.get(k):
            ch.append("%s %s -> %s" % (k, args.get(k, "default"), new.get(k)))
    extra = "voids through %s (was %s)" % (", ".join(hosts1) or "no slab", ", ".join(hosts0) or "no slab")
    out = _result(o2, ch, m0, before, extra, skip={x.Name for x in made2 if x is not None})
    out["ids"] = res.get("ids")
    out["voids_in"] = hosts1
    return out


# ------------------------------------------------------------------ furniture

def _furn_dims(kind, args, asm):
    w, dp, h = interior.SIZES[kind]
    if kind == "bed" and args.get("size"):
        w = interior.BEDS[str(args["size"]).lower()]
        dp = 1900 if w < 1500 else 2030
    w = units.length(args["width"]) if args.get("width") is not None else w
    dp = units.length(args["depth"]) if args.get("depth") is not None else dp
    if args.get("height") is not None:
        h = units.length(args["height"])
    elif kind == "swing":
        h = interior.world(asm).BoundBox.ZLength
    return float(w), float(dp), float(h)


@tool("furniture_edit", "Resize or restyle a furniture piece and keep its part structure: width, depth, height, size "
      "(beds), seats, sink, stove, uppers, color, accent, kind; the back stays against its wall (keep=back) or the "
      "centre stays (keep=center)")
def furniture_edit(ref, width=None, depth=None, height=None, size=None, seats=None, sink=None, stove=None,
                   uppers=None, color=None, accent=None, kind=None, keep="back"):
    d = _doc()
    asm = _obj(ref)
    if asm.TypeId != "App::Part" and asm.InList:
        par = [p for p in asm.InList if p.TypeId == "App::Part" and "AIKind" in p.PropertiesList]
        asm = par[0] if par else asm
    if asm.TypeId != "App::Part" or "AIKind" not in asm.PropertiesList:
        _fail("%s is not a furniture piece" % asm.Label, "pick a piece made by furniture or interior_item")
    args = _args(asm) or {}
    k0 = asm.AIKind
    if k0 not in interior.SIZES:
        _fail("%s (%s) is not rebuilt by furniture_edit" % (asm.Label, k0), "use modular_kitchen or component again")
    k = k0
    if kind is not None:
        k = interior.ALIASES.get(_norm(kind).replace(" ", "_"), str(kind).strip().lower().replace(" ", "_"))
        if k not in interior.SIZES:
            _fail("unknown furniture %r" % kind, "one of " + ", ".join(sorted(interior.SIZES)))
    if size is not None and str(size).lower() not in interior.BEDS:
        _fail("bed size must be one of " + ", ".join(interior.BEDS))
    for v in (color, accent):
        if v:
            finish.rgb(v)
    keep = str(keep).strip().lower()
    if keep not in ("back", "center", "centre"):
        _fail("keep must be back or center")
    before = snapshot(d)
    m0 = measure(asm)
    w0, dp0, h0 = _furn_dims(k0, args, asm)
    new = dict(args)
    new["kind"] = k
    if k != k0:
        for x in ("width", "depth", "height", "size"):
            new.pop(x, None)
    for key, v in (("width", width), ("depth", depth), ("height", height), ("size", size), ("seats", seats),
                   ("sink", sink), ("stove", stove), ("uppers", uppers), ("color", color), ("accent", accent)):
        if v is not None:
            new[key] = v
    if size is not None:
        new.pop("width", None)
        new.pop("depth", None)
    w, dp, h = _furn_dims(k, new, asm)
    if min(w, dp, h) <= 0:
        _fail("width, depth and height must be above 0")
    opts = {"seats": new.get("seats"),
            "sink": new.get("sink") if new.get("sink") is not None else ("1" if k == "kitchen_counter" else "0"),
            "stove": new.get("stove") if new.get("stove") is not None else (
                "1" if k == "kitchen_counter" and w >= 1800 else "0"),
            "uppers": new.get("uppers")}
    n0 = len(asm.Group)
    names0 = sorted({getattr(x, "AIPart", "") for x in asm.Group if not getattr(x, "AIHardware", False)})
    kit = interior.build(k, w, dp, h, opts)
    mat = interior.materials(d, new.get("color"), new.get("accent"))
    for x in list(asm.Group):
        d.removeObject(x.Name)
    kids = interior.fill_parts(d, asm, asm.Label, kit, mat)
    pl = FreeCAD.Placement(asm.Placement)
    if keep == "back":
        pl.Base = pl.Base + pl.Rotation.multVec(Vector(0, (dp0 - dp) / 2.0, 0))
    if k == "ceiling_fan":
        pl.Base = pl.Base + Vector(0, 0, h0 - h)
    asm.Placement = pl
    asm.AIKind = k
    asm.AISize = "%s x %s x %s" % (fl(w), fl(dp), fl(h))
    _set_args(asm, new)
    d.recompute()
    for x in kids:
        if x.Shape.isNull() or not x.Shape.isValid():
            _fail("part %s came out invalid" % x.Label, "try other sizes")
    names1 = sorted({x.AIPart for x in kids if not x.AIHardware})
    warn = interior._clashes(d, asm)
    ch = ["%s %s x %s x %s -> %s %s x %s x %s" % (k0.replace("_", " "), fl(w0), fl(dp0), fl(h0), k.replace("_", " "),
                                                 fl(w), fl(dp), fl(h)),
          "%d -> %d parts (structure %s)" % (n0, len(kids), "kept" if names0 == names1 else "changed")]
    if color or accent:
        ch.append("colours %s" % ", ".join(x for x in (color, accent) if x))
    out = _result(asm, ch, m0, before, ("CHECK: " + "; ".join(warn)) if warn else "",
                  skip={x.Name for x in kids})
    out["parts"] = len(kids)
    if warn:
        out["warnings"] = warn
    return out


# ------------------------------------------------------------------ gears

@tool("gear_edit", "Change a gear: module, teeth, width, helix, bore, pressure_angle; a gear made by gear_pair keeps "
      "meshing (its mate gets the same module and moves to the new centre distance)")
def gear_edit(ref, module=None, teeth=None, width=None, helix=None, bore=None, pressure_angle=None):
    d = _doc()
    g = _obj(ref)
    if not type_id(g).startswith("freecad.gears::"):
        _fail("%s is not a gear from the gear tools" % g.Label, "use edit for other objects")
    mate = d.getObject(g.AIMate) if "AIMate" in g.PropertiesList else None
    before, m0 = snapshot(d), measure(g)

    def desc(x):   # timing pulleys have a belt type instead of a module
        pl = x.PropertiesList
        s = " ".join((["m%g" % x.module.Value] if "module" in pl else [str(x.type)] if "type" in pl else [])
                     + (["z%d" % x.num_teeth] if "num_teeth" in pl else [])
                     + (["width %s" % fl(x.height.Value)] if "height" in pl else []))
        if "helix_angle" in x.PropertiesList and abs(x.helix_angle.Value) > 1e-9:
            s += " helix %s" % units.fmt_angle(x.helix_angle.Value)
        return s
    old = desc(g)
    vals = {}
    if module is not None:
        m = units.length(module)
        if not 0 < m <= 50:
            _fail("module must be above 0 and at most 50 mm", "module is the tooth size: 0.5 ... 10")
        vals["module"] = m
    if teeth is not None:
        z = _int(teeth, "teeth")
        if not 6 <= z <= 1000:
            _fail("teeth must be 6 ... 1000")
        vals["num_teeth"] = z
    if width is not None:
        w = units.length(width)
        if w <= 0:
            _fail("width must be above 0")
        vals["height"] = w
    if helix is not None:
        if "helix_angle" not in g.PropertiesList:
            _fail("%s has no helix angle" % g.Label)
        hx = units.angle(helix)
        if abs(hx) >= 60:
            _fail("helix angle %g deg is too steep" % hx, "use 5deg ... 45deg")
        vals["helix_angle"] = hx
    hx = vals.get("helix_angle", g.helix_angle.Value if "helix_angle" in g.PropertiesList else 0.0)
    if math.cos(math.radians(hx)) < 0.01:   # sizes below divide by cos(helix)
        _fail("%s carries a helix angle of %g deg: a gear cannot be sized at about 90 deg or past it" % (g.Label, hx),
              "give a real helix in the same call, e.g. helix=20deg (0 for straight teeth)")
    if pressure_angle is not None:
        pa = units.angle(pressure_angle)
        if not 10 <= pa <= 35:
            _fail("pressure angle must be 10 ... 35 deg", "20deg is standard")
        vals["pressure_angle"] = pa
    if bore is not None:
        b = units.length(bore)
        if "axle_hole" not in g.PropertiesList:
            _fail("%s cannot take a bore" % g.Label)
        m_ = vals.get("module", g.module.Value if "module" in g.PropertiesList else None)
        z_ = vals.get("num_teeth", getattr(g, "num_teeth", None))
        if m_ and z_ and b >= m_ * (z_ - 2.5):
            _fail("bore %s is bigger than the gear's root circle" % fl(b), "use a smaller bore or more teeth")
        g.axle_hole = b > 0
        if b > 0:
            g.axle_holesize = b
    if not vals and bore is None:
        _fail("nothing to change", "give module, teeth, width, helix, bore or pressure_angle")
    names = {"module": "module", "num_teeth": "teeth", "height": "width", "pressure_angle": "pressure_angle"}
    no = [names[p] for p in vals if p in names and p not in g.PropertiesList]
    if no:
        _fail("%s (%s) has no %s" % (g.Label, type_id(g).split("::")[-1], ", ".join(no)),
              "it takes: " + ", ".join(v for k, v in names.items() if k in g.PropertiesList))
    for p, v in vals.items():
        setattr(g, p, v)
    extra = ""
    if mate is not None and any(p in vals for p in ("module", "num_teeth", "helix_angle", "pressure_angle")):
        for p in ("module", "pressure_angle"):
            if p in vals:
                setattr(mate, p, vals[p])
        if "helix_angle" in vals:
            mate.helix_angle = -vals["helix_angle"]
        z1, z2 = g.num_teeth, mate.num_teeth
        hx = g.helix_angle.Value if "helix_angle" in g.PropertiesList else 0.0
        a = g.module.Value * (z1 + z2) / 2.0 / math.cos(math.radians(hx))
        dv = mate.Placement.Base - g.Placement.Base
        dv.z = 0
        if dv.Length < 1e-9:
            dv = Vector(1, 0, 0)
        dv.normalize()
        phi = math.degrees(math.atan2(dv.y, dv.x))
        th1 = math.degrees(g.Placement.Rotation.Angle) * (1 if g.Placement.Rotation.Axis.z >= 0 else -1)
        turn = (180.0 / z2 if z2 % 2 == 0 else 0.0) + phi * (z1 + z2) / z2 - th1 * z1 / z2
        mate.Placement = FreeCAD.Placement(g.Placement.Base + dv * a, FreeCAD.Rotation(Vector(0, 0, 1), turn))
        extra = "kept in mesh with %s: centre distance %s, ratio %.3g:1" % (mate.Label, fl(a), z2 / float(z1))
    d.recompute()
    _valid(g)
    if mate is not None:
        _valid(mate)
    out = _result(g, ["%s -> %s" % (old, desc(g))], m0, before, extra)
    k = math.cos(math.radians(g.helix_angle.Value)) if "helix_angle" in g.PropertiesList else 1.0
    if "module" in g.PropertiesList and "num_teeth" in g.PropertiesList:
        out["pitch_diameter"] = round(g.module.Value * g.num_teeth / k, 3)
    return out


# ------------------------------------------------------------------ steel profiles

def _members_of(o):
    if type_id(o) == "FrameForge::Profile":
        return [o]
    kids = [x for x in (getattr(o, "Group", None) or []) if type_id(x) == "FrameForge::Profile"]
    if not kids:
        _fail("%s is not a steel profile or a frame group" % o.Label, "pick a member made by steel_frame")
    return kids


def _fam_key(fam):
    for k, f in mfg._FF_FAM:
        if f == fam:
            return {"Square Hollow": "SHS", "Rectangular Hollow": "RHS", "Pipe": "CHS",
                    "Equal Leg Angles": "L", "Unequal Leg Angles": "L"}.get(fam, k)
    return fam


@tool("profile_edit", "Change steel frame members (one member or a whole steel_frame group): size=IPE240|HEA160|SHS60x4"
      " (or just '240' to keep the family), rotation (deg about the member axis), mirror; reports weight change")
def profile_edit(ref, size=None, rotation=None, mirror=None):
    d = _doc()
    o = _obj(ref)
    members = _members_of(o)
    before = snapshot(d)
    m0 = measure(members[0])
    if size is None and rotation is None and mirror is None:
        _fail("nothing to change", "give size=IPE240, rotation=90deg or mirror=h|v")
    kg0 = sum(x.LinearWeight * _len_of(x) / 1000.0 for x in members)
    old = "%s %s" % (members[0].Family, members[0].SizeName)
    pick = None
    if size is not None:
        s = str(size).strip()
        if re.match(r"^[\d.]", s):
            s = _fam_key(members[0].Family) + s
        pick = mfg._ff_pick(s, mfg._ff_data())
    for x in members:
        if pick is not None:
            fam, sz, row = pick
            f = lambda k: float(row.get(k, 0) or 0)
            x.Family, x.SizeName = fam, sz
            x.ProfileWidth, x.ProfileHeight = f("Width"), f("Height")
            x.Thickness, x.ThicknessFlange = f("Thickness"), f("Flange Thickness")
            x.RadiusLarge, x.RadiusSmall = f("Radius1"), f("Radius2")
            x.LinearWeight = f("Weight")
            x.MakeFillet = fam not in ("HEA", "HEB", "HEM")
            m = re.match(r"^(.*?)-(\d+)$", x.Label)
            if m:
                x.Label = "%s %s-%s" % (_fam_key(fam), sz, m.group(2))
        if rotation is not None:
            x.RotationAngle = units.angle(rotation)
        if mirror is not None:
            mm = str(mirror).strip().lower()
            if mm not in ("h", "v", "none", "both"):
                _fail("mirror must be h, v, both or none")
            x.MirrorH, x.MirrorV = mm in ("h", "both"), mm in ("v", "both")
    d.recompute()
    for x in members:
        _valid(x)
        if not x.Shape.Solids:
            _fail("%s could not be built in %s" % (x.Label, x.SizeName))
    kg1 = sum(x.LinearWeight * _len_of(x) / 1000.0 for x in members)
    ch = ["%d member(s) %s -> %s %s" % (len(members), old, members[0].Family, members[0].SizeName)]
    if rotation is not None:
        ch.append("rotated %s" % units.fmt_angle(units.angle(rotation)))
    out = _result(members[0], ch, m0, before, "weight %.1f kg -> %.1f kg" % (kg0, kg1),
                  skip={x.Name for x in members})
    out["weight_kg"] = round(kg1, 1)
    out["members"] = [x.Label for x in members][:30]
    return out


def _len_of(x):
    sup = getattr(x, "AttachmentSupport", None) or []
    try:
        return sup[0][0].Shape.Length
    except Exception:
        return float(getattr(x, "ProfileLength", 0) or 0)


# ------------------------------------------------------------------ move_with / align_to

def _footprint_pts(s):
    try:
        _b, pts = _outline(s)
        return pts
    except ToolFailed:
        bb = s.Shape.BoundBox
        return [Vector(bb.XMin, bb.YMin, 0), Vector(bb.XMax, bb.YMin, 0), Vector(bb.XMax, bb.YMax, 0),
                Vector(bb.XMin, bb.YMax, 0)]


def attached(o):
    """What moves with o: doors/windows in it, its own voids, and what stands on it (slab/balcony/floor)."""
    d = o.Document
    out = list(bim._hosted(o))
    for p in ("Subtractions", "Additions"):
        for v in getattr(o, p, None) or []:
            if all(h is o or v not in (getattr(h, p, None) or []) for h in v.InList) and not v.Visibility:
                out.append(v)
    if o.TypeId == "App::Part" and "AIKind" in o.PropertiesList:
        out += interior._symbols_for(d, o.Label)
    if Draft.getType(o) == "Structure" and getattr(o, "IfcType", "") in ("Slab", "Footing", "Roof") \
            and not o.Shape.isNull():
        top, pts = o.Shape.BoundBox.ZMax, _footprint_pts(o)
        for x in d.Objects:
            if x is o or x in out:
                continue
            a = _args(x) or {}
            if a.get("ref") in (o.Label, o.Name) and "AIMade" in x.PropertiesList:
                out.append(x)
                continue
            if x.TypeId == "App::Part" and "AIKind" in x.PropertiesList:
                sh = _shape(x)
            elif getattr(x, "AIBimx", "") in ("railing", "balcony", "railing glass", "parapet") and \
                    getattr(x, "Visibility", True):
                sh = x.Shape
            else:
                continue
            if sh is None or sh.isNull():
                continue
            bb = sh.BoundBox
            if abs(bb.ZMin - top) < 40.0 and finish.inside(pts, Vector(bb.Center.x, bb.Center.y, 0)):
                out.append(x)
    return out


def _shift_args(x, v):
    a = _args(x)
    if not a:
        return
    for k in ("at", "start"):
        if a.get(k) and k in a:
            try:
                p = units.point(a[k])
                a[k] = "%.4fmm,%.4fmm" % (p.x + v.x, p.y + v.y)
            except Exception:
                pass
    if a.get("points") and not a.get("ref"):
        try:
            pts = bim._points(a["points"])
            a["points"] = ";".join("%.4fmm,%.4fmm" % (p.x + v.x, p.y + v.y) for p in pts)
        except Exception:
            pass
    if a.get("elevation") is not None and abs(v.z) > 1e-9:
        try:
            a["elevation"] = "%.4fmm" % (units.length(a["elevation"]) + v.z)
        except Exception:
            pass
    x.AIArgs = json.dumps(a)


def _do_move(d, o, v, carry):
    lift = _lift_of(o, quiet=True)
    if lift is not None:
        res = lift_edit.__wrapped__(ref=lift.Label, by="%.4fmm,%.4fmm" % (v.x, v.y))
        return [lift.Label], [], res["summary"]
    extra = attached(o) if carry else []
    group = [o] + [x for x in extra if x is not o]
    done, moved = set(), []
    for x in group:
        if x.Name in done:
            continue
        if bim._hosted(x) or getattr(x, "IfcType", "") == "Building Storey":
            bim.move.__wrapped__(refs=[x.Label], by=_vstr(v))
            done.update({x.Name} | {h.Name for h in bim._hosted(x)})
        else:
            bim._shift(x, v)
            done.add(x.Name)
        moved.append(x.Label)
        for m in (json.loads(x.AIMade) if "AIMade" in x.PropertiesList else []):
            y = d.getObject(m)
            if y is not None and y.Name not in done and y is not x:
                bim._shift(y, v)
                done.add(y.Name)
                moved.append(y.Label)
        _shift_args(x, v)
    d.recompute()
    for x in group:
        for h in getattr(x, "Hosts", None) or []:
            h.touch()
    d.recompute()
    return [o.Label], [m for m in moved if m != o.Label], ""


@tool("move_with", "Move an object together with what is attached: walls with their doors/windows, a slab or balcony "
      "with its railings, voids and the furniture on it, furniture with its plan symbol, a lift with its shaft voids; "
      "by='dx,dy[,dz]' or to='x,y[,z]' (where its centre goes); carry=false moves it alone")
def move_with(ref, by=None, to=None, carry=True):
    d = _doc()
    o = _find(ref)
    if (by is None) == (to is None):
        _fail("give by='dx,dy[,dz]' or to='x,y[,z]'", "e.g. move_with ref=Balcony by=0,600mm")
    if by is not None:
        v = units.point(by)
    else:
        sh = _shape(o)
        if sh is None:
            _fail("%s has no shape to centre" % o.Label, "use by= instead")
        c = sh.BoundBox.Center
        p = units.point(to)
        three = len(str(to).split(",")) == 3 or (isinstance(to, (list, tuple)) and len(to) == 3)
        v = Vector(p.x - c.x, p.y - c.y, (p.z - c.z) if three else 0.0)
    if v.Length < 1e-6:
        _fail("nothing to move: the offset is zero")
    before, m0 = snapshot(d), measure(o)
    main, extra, lift_s = _do_move(d, o, v, units.boolean(carry, "carry"))
    o = _find(ref) if d.getObject(o.Name) is None else o
    _valid(o)
    s = "moved %s by %s, %s%s" % (o.Label, fl(v.x), fl(v.y), ", %s" % fl(v.z) if abs(v.z) > 1e-9 else "")
    if extra:
        s += " with " + ", ".join(extra[:15]) + (" and %d more" % (len(extra) - 15) if len(extra) > 15 else "")
    if lift_s:
        s += " (lift rebuilt: %s)" % lift_s
    out = _result(o, [s], m0, before, skip={x.Name for lb in extra for x in d.getObjectsByLabel(lb)})
    out["carried"] = extra
    return out


def _between(d, o, a_ref, b_ref):
    import Part
    c = _shape(o).BoundBox.Center
    pts = []
    for r in (a_ref, b_ref):
        w = _obj(r)
        sh = _shape(w)
        if sh is None:
            _fail("%s has no shape" % w.Label)
        cc = Vector(c.x, c.y, min(max(c.z, sh.BoundBox.ZMin + 1), sh.BoundBox.ZMax - 1))
        dist, sol, _info = sh.distToShape(Part.Vertex(cc))
        pts.append(sol[0][0])
    u = Vector(pts[1].x - pts[0].x, pts[1].y - pts[0].y, 0)
    if u.Length < 1.0:
        _fail("the two references touch; nothing to centre between")
    mid = (pts[0] + pts[1]) * 0.5
    u.normalize()
    return u * (mid - c).dot(u), "between %s and %s (gap %s)" % (_obj(a_ref).Label, _obj(b_ref).Label,
                                                                   fl((pts[1] - pts[0]).Length))


@tool("align_to", "Centre an object between two walls (between='WallA,WallB'), in a room (room=<name>) or on another "
      "object (center_of=<label>); axis x|y|both; moves what is attached too (carry=true), lifts keep their voids")
def align_to(ref, between=None, room=None, center_of=None, axis="both", carry=True):
    d = _doc()
    o = _find(ref)
    if sum(x is not None for x in (between, room, center_of)) != 1:
        _fail("give one of between='A,B', room=<name> or center_of=<label>")
    sh = _shape(o)
    if sh is None:
        _fail("%s has no shape to centre" % o.Label)
    ax = str(axis).strip().lower()
    if ax not in ("x", "y", "both", "xy"):
        _fail("axis must be x, y or both")
    lift = _lift_of(o, quiet=True)
    c = sh.BoundBox.Center
    if lift is not None:
        c = units.point(_args(lift)["at"])
    if between is not None:
        parts = [x.strip() for x in (between if isinstance(between, (list, tuple)) else str(between).split(","))]
        if len(parts) != 2:
            _fail("between needs two labels", "e.g. between='Wall west,Wall east'")
        v, what = _between(d, o, parts[0], parts[1])
    else:
        t, what = _center_of(d, room if room is not None else center_of)
        if room is not None and not what.startswith("room"):
            _fail("no room %r" % room, "rooms: %s" % ", ".join(finish.rooms(d)))
        v = Vector(t.x - c.x, t.y - c.y, 0)
    if ax == "x":
        v = Vector(v.x, 0, 0)
    elif ax == "y":
        v = Vector(0, v.y, 0)
    if v.Length < 0.5:
        return {"id": o.Label, "summary": "%s is already centred %s" % (o.Label, what)}
    res = move_with.__wrapped__(ref=o.Label if lift is None else lift.Label, by=_vstr(v), carry=carry)
    res["summary"] = "centred %s; %s" % (what, res["summary"])
    return res


# ------------------------------------------------------------------ docs

DOCS = {
    "edit": {
        "ref": "the object to change (label or name)",
        "values": "'name=value; name=value' (or a JSON object). Names are case/space-insensitive and take aliases "
                  "(wall thickness = Width, stairs steps = NumberOfSteps, roof pitch = Angles, gear teeth = num_teeth, "
                  "slab thickness = Height ...); x, y, z, at='x,y[,z]', rotation=deg and label also work. Lengths "
                  "take units, choices are checked (wrong ones list the allowed values), read-only and "
                  "expression-driven properties are refused with what to change instead",
        "prop": "one property name instead of values (with value=)",
        "value": "the value for prop",
        "dry_run": "true = check and show old -> new without changing anything",
        "example": "edit ref=Stairs values=\"width=1.2m; structure=massive\" ; edit ref=Wall prop=thickness "
                   "value=230mm ; edit ref=Site values=\"true_north=12deg\"",
    },
    "edit_options": {
        "ref": "the object to inspect",
        "filter": "only properties whose name or meaning contains this text",
        "example": "edit_options ref=Stairs filter=riser",
    },
    "stairs_edit": {
        "ref": "stairs made by stairs (Arch) or stairs_shaped (L/U/spiral)",
        "width": "new width (units ok); keep says which side stays put",
        "steps": "number of risers; the total rise stays",
        "riser": "wanted riser height: steps become round(rise / riser)",
        "tread": "tread depth (going)",
        "height": "new total rise",
        "to_level": "true = rise to the height of its own level; or a level label = climb up to that level",
        "landing": "none, center (mid-flight) or corners (Arch stairs on a polyline); L/U stairs: landing size",
        "landing_depth": "depth of the landing (default the stair width)",
        "flight": "after the landing: straight, half_turn_left or half_turn_right (Arch stairs)",
        "structure": "none, massive (waist slab), one_stringer or two_stringers (Arch stairs)",
        "structure_thickness": "waist slab or stringer thickness",
        "stringer_width": "stringer width",
        "nosing": "tread nosing",
        "tread_thickness": "tread thickness (open stairs)",
        "keep": "center (default), left or right: the edge that stays when the width changes",
        "example": "stairs_edit ref=Stairs width=1.2m riser=165mm structure=two_stringers ; stairs_edit "
                   "ref=Stairs to_level=true ; stairs_edit ref=\"L stairs\" steps=20 landing=1.2m",
    },
    "railing_edit": {
        "ref": "any part of a railing/balcony edge/parapet made by railing (also its glass)",
        "kind": "rods (steel balusters), glass (glass panes between posts) or parapet (masonry wall)",
        "height": "new height (units ok)",
        "thickness": "post/wall thickness (default follows the kind)",
        "edges": "slab edges it runs along: 'all' or edge numbers '0,2' (railings built with ref= only)",
        "material": "material name for schedules/renders",
        "example": "railing_edit ref=Balcony kind=glass height=1.1m ; railing_edit ref=Parapet kind=rods",
    },
    "slab_edge": {
        "ref": "slab or balcony made by slab (a closed outline)",
        "side": "north, south, east, west (the outermost edge facing that way) or an edge number",
        "by": "how far to push the edge: + outward, - inward (units ok)",
        "to": "or the x (east/west) or y (north/south) the edge should end up at",
        "thickness": "new slab thickness; the top stays where it is",
        "example": "slab_edge ref=Balcony side=south by=600mm ; slab_edge ref=Slab thickness=150mm",
    },
    "curtain_wall_edit": {
        "ref": "curtain wall made by curtain_wall",
        "panel_width": "about how wide each glass panel is (sets the vertical mullion count)",
        "panel_height": "about how high each panel is (sets the horizontal mullion count)",
        "mullion": "mullion size 'width x depth', e.g. 60x200mm",
        "mullion_width": "mullion face width only",
        "mullion_depth": "mullion depth only",
        "glass": "glass (panel) thickness",
        "height": "curtain wall height; panel rows keep about the same height",
        "example": "curtain_wall_edit ref=\"Curtain wall\" panel_width=1.5m mullion=60x200mm",
    },
    "roof_edit": {
        "ref": "roof made by roof (Arch roof, or a flat roof slab)",
        "pitch": "new pitch: '35deg' or rise/run '6/12' (gable ends stay upright)",
        "overhang": "eave overhang (units ok)",
        "thickness": "roof thickness",
        "style": "hip, gable, shed or flat: rebuilds the roof on the same outline",
        "high_side": "shed roofs: north, south, east or west",
        "example": "roof_edit ref=Roof pitch=35deg overhang=600mm ; roof_edit ref=Roof style=gable",
    },
    "lift_edit": {
        "ref": "lift shaft, car, a landing door, or the lift name",
        "at": "new shaft centre 'x,y'",
        "by": "or move it by 'dx,dy'",
        "center_in": "or centre it in a room, slab or 'building' (all slabs)",
        "car": "car size 'w x d'",
        "shaft": "shaft inside size 'w x d' (default car + 800 x 600)",
        "wall": "shaft wall thickness",
        "pit": "pit depth below the lowest level",
        "overrun": "overrun above the top level",
        "door_side": "north, south, east or west",
        "door_width": "landing door width",
        "machine_room": "true/false",
        "lobby": "lobby depth marked in front of the doors (0 = none)",
        "example": "lift_edit ref=Lift center_in=building ; lift_edit ref=\"Lift shaft\" car=1200x1500mm",
    },
    "furniture_edit": {
        "ref": "a furniture piece (or any of its parts) made by furniture / interior_item",
        "width": "new width (left-right as you face it)",
        "depth": "new depth",
        "height": "new height",
        "size": "beds: single, double, queen or king",
        "seats": "sofas/tables: seat count",
        "sink": "kitchen counter: 1/0",
        "stove": "kitchen counter: 1/0",
        "uppers": "kitchen counter: upper cabinets 1/0",
        "color": "main colour/finish (name, #rrggbb)",
        "accent": "accent colour",
        "kind": "swap for another kind of piece at the same spot",
        "keep": "back (default: the back stays against its wall) or center",
        "example": "furniture_edit ref=Sofa width=2.4m color=teal ; furniture_edit ref=Bed size=king",
    },
    "gear_edit": {
        "ref": "gear made by gear or gear_pair",
        "module": "tooth size in mm (a pair keeps the same module)",
        "teeth": "number of teeth",
        "width": "face width",
        "helix": "helix angle (helical gears)",
        "bore": "axle hole diameter (0 = none)",
        "pressure_angle": "pressure angle (20deg standard)",
        "example": "gear_edit ref=\"Gear 1\" teeth=24 ; gear_edit ref=\"Spur gear m2 z20\" module=2.5 width=15mm",
    },
    "profile_edit": {
        "ref": "a steel member or a whole steel_frame group",
        "size": "new section: IPE240, HEA160, UPN100, L50x50x5, SHS60x4, RHS100x50x4, CHS42, or just the size "
                "('240') to stay in the same family",
        "rotation": "turn the section about the member axis (deg)",
        "mirror": "h, v, both or none",
        "example": "profile_edit ref=\"Steel frame\" size=IPE240 ; profile_edit ref=\"IPE 200-1\" rotation=90deg",
    },
    "move_with": {
        "ref": "the object to move",
        "by": "offset 'dx,dy[,dz]' (units ok), e.g. '0,600mm' or '0,0,300mm' to raise it",
        "to": "or where its centre should go 'x,y[,z]'",
        "carry": "true (default) moves attached things too; false moves only the object",
        "example": "move_with ref=Balcony by=0,600mm ; move_with ref=Sofa to=3m,2m ; move_with ref=Lift by=1m,0",
    },
    "align_to": {
        "ref": "the object to centre",
        "between": "two labels 'A,B' (e.g. two walls): centred in the gap between their faces",
        "room": "or a room name: centred in the room",
        "center_of": "or another object, or 'building': centred on it",
        "axis": "x, y or both (default)",
        "carry": "move attached things too (default true)",
        "example": "align_to ref=Lift center_of=building ; align_to ref=Bed between='Wall west,Wall east' axis=x",
    },
}
