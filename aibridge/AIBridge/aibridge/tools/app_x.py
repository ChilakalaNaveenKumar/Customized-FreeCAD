"""App-level tools: the user's camera and selection, search and bulk edits, looks and placement, window shots, logs,
preferences, macros, recovery files, diffs, dependencies, external references, recent files, doc info, panels, add-ons."""
import concurrent.futures
import datetime
import fnmatch
import glob
import math
import os
import re
import shutil
import subprocess
import tempfile
import time
import xml.etree.ElementTree as ET
import zipfile

import FreeCAD

from .. import registry, replay, units
from ..registry import ToolFailed, doc as _doc_new, obj as _obj, tool
from . import viewctl
from .core import _NOISE, _assign, _pval, _refs, _show, _unique
from .observe import _frame, _kind, _persp, _resolve as _vresolve, _shape, _view_name

fl = units.fmt_len
P = "User parameter:BaseApp/Preferences/"


def _ad():
    d = FreeCAD.ActiveDocument
    if d is None:
        raise ToolFailed("no document open", "open_doc or new_doc first")
    return d


def _gui():
    if not FreeCAD.GuiUp:
        return None
    import FreeCADGui
    return FreeCADGui


def _would(what, **extra):
    r = {"summary": "no FreeCAD window (headless): would " + what, "applied": False}
    r.update(extra)
    return r


def _key(v):
    return re.sub(r"[\s\-]+", "_", str(v).strip().lower())


def _pick(v, opts, what, alias=None):
    k = _key(v)
    k = (alias or {}).get(k, k)
    if k not in opts:
        raise ToolFailed("unknown %s %r" % (what, v), "%s: %s" % (what, ", ".join(opts)))
    return k


def _num(v, what, lo=None, hi=None, default=None):
    if v is None or v == "":
        return default
    try:
        x = float(str(v).strip().rstrip("x"))
    except ValueError:
        raise ToolFailed("%s must be a number, got %r" % (what, v), "e.g. %s=%s" % (what, lo if lo else 2))
    if (lo is not None and x < lo) or (hi is not None and x > hi):
        raise ToolFailed("%s=%g is out of range" % (what, x), "%s goes from %g to %g" % (what, lo, hi))
    return x


def _flag(v, what):
    return False if v is None else units.boolean(v, what)


def _qt():
    from PySide import QtCore, QtGui, QtWidgets
    return QtCore, QtGui, QtWidgets


def _when(ts):
    t = datetime.datetime.fromtimestamp(ts)
    days = (datetime.date.today() - t.date()).days
    day = "today" if days == 0 else "yesterday" if days == 1 else t.strftime("%Y-%m-%d")
    return "%s %s" % (day, t.strftime("%H:%M"))


def _size(n):
    return "%.0f KB" % (n / 1024.0) if n < 1024 * 1024 else "%.1f MB" % (n / 1048576.0)


def _pt(v):
    return "(%s, %s, %s)" % tuple(fl(c) for c in (v.x, v.y, v.z))


def _find_doc(ref):
    s = str(ref).strip()
    docs = FreeCAD.listDocuments().values()
    for d in docs:
        if s in (d.Name, d.Label) or (d.FileName and (s == d.FileName or s == os.path.basename(d.FileName))):
            return d
    low = [d for d in docs if s.lower() in (d.Label.lower(), d.Name.lower())]
    if low:
        return low[0]
    raise ToolFailed("no open document %r" % ref, "open: " + ", ".join(d.Label for d in docs))


# ---------------------------------------------------------------- camera

CAM = ("zoom_in", "zoom_out", "zoom", "fit", "fit_selection", "focus", "view", "pan", "orbit", "spin", "stop",
       "perspective", "orthographic", "box")
_CAM_ALIAS = {"in": "zoom_in", "closer": "zoom_in", "out": "zoom_out", "further": "zoom_out", "fit_all": "fit",
              "all": "fit", "selection": "fit_selection", "fit_selected": "fit_selection", "rotate": "orbit",
              "turn": "orbit", "ortho": "orthographic", "persp": "perspective", "area": "box", "box_zoom": "box",
              "stop_spin": "stop", "standard_view": "view", "zoom_to": "focus"}
_VIEW_ALIAS = {"back": "rear", "isometric": "iso", "3d": "iso", "axonometric": "iso", "plan": "top", "side": "right",
               "home": "iso", "north": "rear", "south": "front", "east": "right", "west": "left"}
DIRS = ("left", "right", "up", "down")


def _view3d():
    G = _gui()
    gd = G.ActiveDocument
    v = gd.ActiveView if gd is not None else None
    if v is None or not hasattr(v, "getCameraNode"):
        raise ToolFailed("no 3D view is open", "click the model's tab so its 3D view is in front, then try again")
    return G, v


def _cam_state(v):
    try:
        return "%s %s" % (_view_name(v.getViewDirection()), _persp(v))
    except Exception:
        return "?"


def _frame_box(v, bb):
    """Top view framing a plan rectangle so it fills the screen."""
    from pivy import coin
    w, h = v.getSize()
    aspect = w / float(max(h, 1))
    cam = v.getCameraNode()
    c = bb.Center
    if cam.isOfType(coin.SoOrthographicCamera.getClassTypeId()):
        cam.height.setValue(max(bb.YLength, bb.XLength / aspect) * 1.05)
        dist = max(bb.XLength, bb.YLength) * 2
    else:
        ha = cam.heightAngle.getValue()
        half = max(bb.YLength, bb.XLength / aspect) / 2.0
        dist = half * 1.05 / math.tan(ha / 2.0)
    cam.position.setValue(c.x, c.y, c.z + dist)
    cam.focalDistance.setValue(dist)


@tool("camera", "Move the USER'S 3D view: action = zoom_in / zoom_out (factor, default 1.5), zoom (factor), fit, "
      "fit_selection, focus (target labels or group words), view (top, front, rear, left, right, bottom, iso, dimetric, "
      "trimetric), pan (direction left/right/up/down, amount = screen fraction), orbit (direction, degrees), spin "
      "(speed deg/s) / stop, perspective, orthographic, box (area='x1,y1; x2,y2' plan rectangle)", mutates=False)
def camera(action, factor=None, view=None, target=None, direction=None, degrees=None, amount=None, area=None,
           speed=None):
    a = _pick(action, CAM, "action", _CAM_ALIAS)
    vw, objs, z, bb = None, [], None, None
    if a in ("zoom_in", "zoom_out", "zoom"):
        f = _num(factor, "factor", 0.01, 100, None if a == "zoom" else 1.5)
        if f is None:
            raise ToolFailed("zoom needs factor", "factor=2 brings it twice as close, 0.5 twice as far")
        if a != "zoom":
            f = max(f, 1.0 / f)
        z = 1.0 / f if a == "zoom_out" else f
        desc = "zoom %s %gx" % ("out" if z < 1 else "in", round(max(z, 1 / z), 3))
    elif a == "view":
        if not view:
            raise ToolFailed("action=view needs view=", "views: " + ", ".join(viewctl.VIEWS))
        vw = _pick(view, viewctl.VIEWS, "view", _VIEW_ALIAS)
        desc = "%s view, everything in frame" % vw
    elif a == "pan":
        if not direction:
            raise ToolFailed("pan needs direction", "direction: " + ", ".join(DIRS))
        dr = _pick(direction, DIRS, "direction")
        amt = _num(amount, "amount", 0.01, 5, 0.25)
        desc = "pan %s by %g of the screen" % (dr, amt)
    elif a == "orbit":
        dr = _pick(direction or "right", DIRS, "direction")
        deg = units.angle(degrees) if degrees not in (None, "") else 30.0
        if not 0 < abs(deg) <= 360:
            raise ToolFailed("degrees must be between 0 and 360", "e.g. degrees=45")
        desc = "orbit %s %g deg" % (dr, deg)
    elif a == "spin":
        sp = units.angle(speed) if speed not in (None, "") else 20.0
        if not 0 < abs(sp) <= 360:
            raise ToolFailed("speed must be between 0 and 360 deg per second", "e.g. speed=20")
        desc = "spin the model slowly (%g deg/s) until action=stop" % sp
    elif a == "focus":
        if not target:
            raise ToolFailed("focus needs target", "target = labels or group words (walls, doors, rooms ...)")
        objs = _vresolve(_ad(), target)
        if not objs:
            raise ToolFailed("nothing called %r" % target, "give labels or group words")
        if view:
            vw = _pick(view, viewctl.VIEWS, "view", _VIEW_ALIAS)
        z = _num(factor, "factor", 0.01, 100, 1.0)
        desc = "frame %s%s" % (", ".join(o.Label for o in objs[:4]) + (" +%d" % (len(objs) - 4) if len(objs) > 4 else ""),
                               " from the %s" % vw if vw else "")
    elif a == "box":
        pts = [p for p in str(area or "").split(";") if p.strip()]
        if len(pts) != 2:
            raise ToolFailed("box needs area='x1,y1; x2,y2'", "two opposite plan corners, units ok: area='0,0; 5m,4m'")
        p1, p2 = units.point(pts[0]), units.point(pts[1])
        bb = FreeCAD.BoundBox(min(p1.x, p2.x), min(p1.y, p2.y), min(p1.z, p2.z), max(p1.x, p2.x), max(p1.y, p2.y),
                              max(p1.z, p2.z))
        if bb.XLength < 1e-6 or bb.YLength < 1e-6:
            raise ToolFailed("the box has no area", "corners must differ in x and y")
        desc = "top view of the area %s x %s around %s" % (fl(bb.XLength), fl(bb.YLength), _pt(bb.Center))
    else:
        desc = {"fit": "fit everything in view", "fit_selection": "fit the selection in view", "stop": "stop spinning",
                "perspective": "perspective camera", "orthographic": "orthographic camera"}[a]
    if _gui() is None:
        return _would(desc, action=a)
    G, v = _view3d()
    cam = v.getCameraNode()
    if a in ("zoom_in", "zoom_out", "zoom"):
        viewctl.zoom_camera(cam, z)
    elif a == "fit":
        v.fitAll()
    elif a == "fit_selection":
        if not G.Selection.getSelection():
            raise ToolFailed("nothing is selected", "select something first, or use action=focus target=<label>")
        G.SendMsgToActiveView("ViewSelection")
    elif a == "view":
        getattr(v, viewctl.VIEWS[vw])()
        v.fitAll()
    elif a == "pan":
        from pivy import coin
        rot = cam.orientation.getValue()
        axis = rot.multVec(coin.SbVec3f(1, 0, 0) if dr in ("left", "right") else coin.SbVec3f(0, 1, 0))
        h = cam.height.getValue() if hasattr(cam, "height") else \
            2 * cam.focalDistance.getValue() * math.tan(cam.heightAngle.getValue() / 2)
        sign = -1.0 if dr in ("left", "down") else 1.0
        cam.position.setValue(cam.position.getValue() + axis * (sign * amt * h))
    elif a == "orbit":
        r = v.getCameraOrientation()
        if dr in ("left", "right"):
            rot = FreeCAD.Rotation(FreeCAD.Vector(0, 0, 1), deg if dr == "left" else -deg)
        else:
            rot = FreeCAD.Rotation(r.multVec(FreeCAD.Vector(1, 0, 0)), -deg if dr == "up" else deg)
        v.setCameraOrientation(rot.multiply(r))
    elif a == "spin":
        v.startAnimating(0, 0, 1, math.radians(sp))
    elif a == "stop":
        v.stopAnimating()
    elif a in ("perspective", "orthographic"):
        v.setCameraType(a.capitalize())
    elif a == "focus":
        if vw:
            getattr(v, viewctl.VIEWS[vw])()
        w, h = v.getSize()
        _frame(v, objs, w / float(max(h, 1)))
        viewctl.zoom_camera(v.getCameraNode(), z)
    elif a == "box":
        v.viewTop()
        _frame_box(v, bb)
    st = _cam_state(v)
    return {"summary": "the user's view: %s (now %s)" % (desc, st), "applied": True, "action": a, "camera": st}


# ---------------------------------------------------------------- selection_info

_SUB = re.compile(r"^(Face|Edge|Vertex)\d+$")


def _facing(n):
    if abs(n.z) > 0.9:
        return "up" if n.z > 0 else "down"
    ang = math.degrees(math.atan2(n.y, n.x)) % 360
    return ("east (+x)", "north (+y)", "west (-x)", "south (-y)")[int(((ang + 45) % 360) // 90)]


def _vec(n):
    return "(%g, %g, %g)" % tuple(round(c, 3) + 0.0 for c in (n.x, n.y, n.z))


def _level_of(o):
    for x in [o] + list(getattr(o, "Hosts", None) or []):
        for p in x.InListRecursive:
            if getattr(p, "IfcType", "") == "Building Storey":
                return p.Label
    return None


def _obj_info(o):
    info = {"id": o.Label, "kind": _kind(o) or o.TypeId}
    lv = _level_of(o)
    if lv:
        info["level"] = lv
    hosts = getattr(o, "Hosts", None)
    if hosts:
        info["in"] = [h.Label for h in hosts]
    sh = _shape(o)
    if sh is not None and sh.BoundBox.isValid():
        bb = sh.BoundBox
        info["size"] = "%s x %s x %s" % (fl(bb.XLength), fl(bb.YLength), fl(bb.ZLength))
    return info


def _elem_info(o, sub, picked=None):
    try:
        e = o.getSubObject(sub)
    except Exception:
        e = None
    if e is None or not hasattr(e, "isNull") or e.isNull():
        sh = _shape(o)
        raise ToolFailed("%s has no %s" % (o.Label, sub),
                         "it has %d faces, %d edges, %d vertexes" % ((len(sh.Faces), len(sh.Edges), len(sh.Vertexes))
                                                                     if sh is not None else (0, 0, 0)))
    out = {"element": sub}
    if sub.startswith("Face"):
        srf = e.Surface
        out.update(area=units.fmt_area(e.Area), surface=type(srf).__name__, center=_pt(e.CenterOfMass))
        try:
            n = e.normalAt(*srf.parameter(e.CenterOfMass))
            out.update(normal=_vec(n), facing=_facing(n))
        except Exception:
            pass
        if hasattr(srf, "Radius"):
            out["radius"] = fl(srf.Radius)
    elif sub.startswith("Edge"):
        out.update(length=fl(e.Length), curve=type(e.Curve).__name__, start=_pt(e.Vertexes[0].Point),
                   end=_pt(e.Vertexes[-1].Point))
        if hasattr(e.Curve, "Radius"):
            out["radius"] = fl(e.Curve.Radius)
    else:
        out["point"] = _pt(e.Point)
    if picked is not None:
        out["picked"] = _pt(picked)
    return out


def _describe(o, subs, pts):
    info = _obj_info(o)
    if subs:
        info["elements"] = [_elem_info(o, s, pts[i] if i < len(pts) else None) for i, s in enumerate(subs[:12])
                            if _SUB.match(s.split(".")[-1])]
    return info


def _sel_line(i):
    s = "%s (%s)" % (i["id"], i["kind"])
    for e in i.get("elements", [])[:3]:
        s += " %s %s" % (e["element"], ", ".join("%s %s" % (k, e[k]) for k in ("area", "facing", "length", "radius",
                                                                                 "point") if k in e))
    return s


@tool("selection_info", "What the user selected or clicked (so 'this', 'that wall' work): objects with kind, level, "
      "size, and each picked face/edge/vertex with area, normal, facing, radius, length and picked point; refs="
      "'Wall:Face3, Box:Edge1' describes given elements instead", mutates=False)
def selection_info(refs=None, limit=20):
    n = int(_num(limit, "limit", 1, 200, 20))
    items = []
    if refs not in (None, "", []):
        _ad()
        for r in _refs(refs):
            r = r.strip()
            lab, sub = r, None
            for sep in (":", "."):
                if sep in r and _SUB.match(r.rsplit(sep, 1)[1].strip()):
                    lab, sub = r.rsplit(sep, 1)
                    break
            items.append(_describe(_obj(lab.strip()), [sub.strip()] if sub else [], []))
    else:
        G = _gui()
        if G is None:
            return {"summary": "no FreeCAD window (headless): nothing can be selected; pass refs='Wall:Face3' to "
                               "describe elements", "count": 0, "applied": False}
        for s in G.Selection.getSelectionEx():
            items.append(_describe(s.Object, list(s.SubElementNames), list(s.PickedPoints)))
    if not items:
        return {"summary": "nothing is selected", "count": 0, "items": []}
    return {"id": items[0]["id"], "count": len(items), "items": items[:n],
            "summary": "%d selected: %s" % (len(items), "; ".join(_sel_line(i) for i in items[:4]))}


# ---------------------------------------------------------------- find / set_many

_COND = re.compile(r"^\s*([A-Za-z_][\w ]*?)\s*(>=|<=|!=|==|=|>|<|~)\s*(.*?)\s*$")
_KIND_ALIAS = {"room": "space", "floor": "level", "storey": "level", "story": "level", "building_storey": "level"}
_HELPERS = ("App::Origin", "App::Line", "App::Plane", "App::Point", "App::LocalCoordinateSystem")
_AV = {"area": {"": 1e6, "m2": 1e6, "m²": 1e6, "sqm": 1e6, "mm2": 1.0, "mm²": 1.0, "cm2": 100.0, "ft2": 92903.04,
                "sqft": 92903.04, "sf": 92903.04},
       "vol": {"": 1e9, "m3": 1e9, "m³": 1e9, "mm3": 1.0, "mm³": 1.0, "l": 1e6, "ft3": 28316846.6, "cft": 28316846.6}}
_BIG = ("Site", "Building", "Level")


def _conds(where):
    if where in (None, ""):
        return []
    out = []
    for p in [x for x in re.split(r";|\s+and\s+", str(where), flags=re.I) if x.strip()]:
        m = _COND.match(p)
        if not m or not m.group(3):
            raise ToolFailed("can't read condition %r" % p.strip(), "prop op value, e.g. where='Width>1.2m; "
                             "Height<=2.1m' (ops > < >= <= = != ~contains)")
        val = m.group(3)
        if len(val) > 1 and val[0] == val[-1] and val[0] in "'\"":
            val = val[1:-1]
        out.append((m.group(1).strip(), "=" if m.group(2) == "==" else m.group(2), val))
    return out


def _prop_name(o, p):
    pl = re.sub(r"[\s_]", "", p.lower())
    props = {x.lower(): x for x in o.PropertiesList}
    if pl in props:
        return props[pl]
    if pl == "thickness" and "width" in props and _kind(o) == "Wall":
        return props["width"]
    return None


def _read(o, p):
    """(value, kind) with kind len|ang|area|vol|num|bool|str, or None when o has no such thing."""
    pl = _key(p)
    if pl in ("kind", "type"):
        return _kind(o) or o.TypeId.split("::")[-1], "str"
    real = _prop_name(o, p)
    if real:
        v = getattr(o, real)
        t = o.getTypeIdOfProperty(real)
        if isinstance(v, FreeCAD.Units.Quantity):
            U = FreeCAD.Units
            for unit, su, k in ((U.Length, "mm", "len"), (U.Area, "mm^2", "area"), (U.Volume, "mm^3", "vol"),
                                (U.Angle, "deg", "ang")):
                if v.Unit == unit:
                    return float(v.getValueAs(su)), k
            return float(v.Value), "num"
        if isinstance(v, bool):
            return v, "bool"
        if isinstance(v, (int, float)):
            return float(v), "len" if ("Length" in t or "Distance" in t) else "num"
        if hasattr(v, "Label"):
            return v.Label, "str"
        return str(v), "str"
    sh = _shape(o)
    if sh is None or not sh.BoundBox.isValid():
        return None
    bb = sh.BoundBox
    m = {"volume": (sh.Volume, "vol"), "area": (sh.Area, "area"), "size_x": (bb.XLength, "len"),
         "size_y": (bb.YLength, "len"), "size_z": (bb.ZLength, "len"), "height": (bb.ZLength, "len"),
         "length": (max(bb.XLength, bb.YLength), "len"), "width": (min(bb.XLength, bb.YLength), "len"),
         "elevation": (bb.ZMin, "len")}
    return m.get(pl)


def _target(kind, s):
    try:
        if kind == "len":
            return units.length(s)
        if kind == "ang":
            return units.angle(s)
        if kind == "bool":
            return units.boolean(s)
        if kind in _AV:
            m = re.match(r"^\s*([-+]?[\d.]+)\s*([a-z²³0-9]*)\s*$", s.lower())
            if not m or m.group(2) not in _AV[kind]:
                raise ValueError
            return float(m.group(1)) * _AV[kind][m.group(2)]
        return float(s)
    except (ValueError, units.UnitError):
        raise ToolFailed("can't read %r as a %s" % (s, {"len": "length", "ang": "angle", "area": "area", "vol": "volume",
                                                        "bool": "true/false", "num": "number"}[kind]),
                         "lengths take units (1.2m, 900mm, 4'6\"); plain area numbers are m2, volumes m3")


def _cmp(a, kind, op, s):
    if op == "~":
        return s.lower() in str(a).lower()
    if kind == "str":
        if op not in ("=", "!="):
            raise ToolFailed("%r is text; compare it with = != or ~" % s, "e.g. where='Material~concrete'")
        return (str(a).lower() == s.lower()) == (op == "=")
    b = _target(kind, s)
    if kind == "bool":
        return (a == b) == (op == "=")
    eq = abs(a - b) <= 1e-6 * max(1.0, abs(a), abs(b)) + 1e-3
    return {"=": eq, "!=": not eq, ">": a > b and not eq, "<": a < b and not eq, ">=": a > b or eq,
            "<=": a < b or eq}[op]


def _kinds(spec):
    return [k for k in (_key(x) for x in str(spec).split(",")) if k]


def _kind_ok(o, ks):
    bk = (_kind(o) or "").lower()
    pt = str(getattr(getattr(o, "Proxy", None), "Type", "") or "").lower()
    tid = o.TypeId.lower()
    short = tid.split("::")[-1]
    for k in ks:
        for c in {k, k[:-1] if k.endswith("s") else k, k[:-2] if k.endswith("es") else k}:
            c = _KIND_ALIAS.get(c, c)
            if (c == "opening" and bk in ("door", "window")) or c in (bk, pt, tid, short):
                return True
            if len(c) >= 3 and short.startswith(c):
                return True
            if c in ("solid", "surface", "curve"):
                sh = _shape(o)
                if sh is not None and (sh.Solids if c == "solid" else sh.Faces if c == "surface" else sh.Edges):
                    return True
    return False


def _container(d, spec, what, test):
    pool = [x for x in d.Objects if test(x)]
    s = str(spec).strip().lower()
    hit = [x for x in pool if x.Label.lower() == s] or [x for x in pool if s in x.Label.lower()]
    if len(hit) != 1:
        raise ToolFailed("%s %r %s" % (what, spec, "is ambiguous" if hit else "not found"),
                         "%ss: %s" % (what, ", ".join(x.Label for x in pool) or "none in this model"))
    return hit[0]


def _is_level(x):
    return getattr(x, "IfcType", "") == "Building Storey" or getattr(getattr(x, "Proxy", None), "Type", "") == "Floor"


def _is_layer(x):
    return getattr(getattr(x, "Proxy", None), "Type", "") == "Layer"


def _region(region):
    pts = [p for p in str(region).split(";") if p.strip()]
    if len(pts) != 2:
        raise ToolFailed("region needs two corners 'x1,y1; x2,y2'", "e.g. region='0,0; 10m,8m'")
    a, b = units.point(pts[0]), units.point(pts[1])
    return min(a.x, b.x), min(a.y, b.y), max(a.x, b.x), max(a.y, b.y)


def match(d, kind=None, where=None, level=None, layer=None, name=None, region=None):
    """Objects of d passing every filter (the find rules); fails on bad filters, not on zero hits."""
    ks = _kinds(kind) if kind else None
    conds = _conds(where)
    lv = _container(d, level, "level", _is_level) if level else None
    ly = _container(d, layer, "layer", _is_layer) if layer else None
    box = _region(region) if region else None
    pat = str(name).lower() if name else None
    if pat and not any(ch in pat for ch in "*?["):
        pat = "*%s*" % pat
    out, seen_prop = [], {c[0]: False for c in conds}
    for o in d.Objects:
        if o.TypeId.startswith(_HELPERS):
            continue
        if ks is not None:
            if not _kind_ok(o, ks):
                continue
        elif _kind(o) in _BIG or o.TypeId == "App::DocumentObjectGroup" or _is_layer(o) or \
                getattr(getattr(o, "Proxy", None), "Type", "") == "LayerContainer":
            continue
        if pat and not fnmatch.fnmatch(o.Label.lower(), pat):
            continue
        if lv is not None and lv not in o.InListRecursive and not any(
                lv in h.InListRecursive for h in (getattr(o, "Hosts", None) or [])):
            continue
        if ly is not None and o not in (ly.Group or []):
            continue
        if box is not None:
            sh = _shape(o)
            if sh is None or not sh.BoundBox.isValid():
                continue
            c = sh.BoundBox.Center
            if not (box[0] <= c.x <= box[2] and box[1] <= c.y <= box[3]):
                continue
        ok = True
        for p, op, val in conds:
            r = _read(o, p)
            if r is None:
                ok = False
                break
            seen_prop[p] = True
            if not _cmp(r[0], r[1], op, val):
                ok = False
                break
        if ok:
            out.append(o)
    missing = [p for p, seen in seen_prop.items() if not seen]
    if missing and not out:
        pool = [o for o in d.Objects if ks is None or _kind_ok(o, ks)]
        sample = pool[0] if pool else None
        raise ToolFailed("no object%s has %r" % (" of kind %s" % kind if kind else "", missing[0]),
                         ("%s has: %s; also kind, volume, area, length, width, height, elevation" % (
                             sample.Label, ", ".join(p for p in sample.PropertiesList if p not in _NOISE)[:400]))
                         if sample else "nothing of that kind in the model")
    return out


@tool("find", "Search the whole model: kind (walls, doors, windows, rooms, slabs, box, sketch, solid ...; comma list), "
      "where='Width>1.2m; Height<=2.1m' (props or volume/area/length/width/height/elevation; ops > < >= <= = != ~), "
      "level, layer, name (wildcards ok), region='x1,y1; x2,y2'; select=1 selects them in the window", mutates=False)
def find(kind=None, where=None, level=None, layer=None, name=None, region=None, select=0, limit=50):
    d = _ad()
    n = int(_num(limit, "limit", 1, 1000, 50))
    hits = match(d, kind, where, level, layer, name, region)
    res = {"count": len(hits), "ids": [o.Label for o in hits[:n]]}
    if hits:
        res["id"] = hits[0].Label
    res["summary"] = "%d match(es)%s" % (len(hits), (": " + ", ".join(res["ids"][:12]) +
                                                     (" ..." if len(hits) > 12 else "")) if hits else "")
    if _flag(select, "select"):
        G = _gui()
        if G is None:
            res["summary"] += "; no window (headless): would select them"
        else:
            G.Selection.clearSelection()
            for o in hits:
                G.Selection.addSelection(o)
            res["summary"] += "; selected"
    return res


@tool("set_many", "Change one property on many objects in one step: prop, value (units ok) and refs (labels) and/or "
      "the find filters (kind, where, level, layer, name, region), e.g. prop=Height value=3.3m kind=walls")
def set_many(prop, value, refs=None, kind=None, where=None, level=None, layer=None, name=None, region=None):
    d = _doc_new()
    has_filter = any(x not in (None, "") for x in (kind, where, level, layer, name, region))
    if refs in (None, "", []) and not has_filter:
        raise ToolFailed("say which objects", "refs='Wall,Wall001' or a filter like kind=walls (same filters as find)")
    objs = _unique(_obj(r) for r in _refs(refs)) if refs not in (None, "", []) else None
    if has_filter:
        found = match(d, kind, where, level, layer, name, region)
        objs = found if objs is None else [o for o in objs if o in found]
    if not objs:
        raise ToolFailed("no objects match", "check the filters with find first")
    done, skipped, olds = [], [], []
    for o in objs:
        real = _prop_name(o, prop)
        if real is None:
            skipped.append("%s (no %s)" % (o.Label, prop))
            continue
        if "ReadOnly" in o.getEditorMode(real):
            skipped.append("%s (read-only)" % o.Label)
            continue
        old, _t = _assign(o, real, value)
        done.append((o, real, _t))
        if str(old) not in olds:
            olds.append(str(old))
    if not done:
        raise ToolFailed("none of the %d object(s) has a settable %r" % (len(objs), prop),
                         "skipped: %s; get_prop ref=%s lists its properties" % ("; ".join(skipped[:6]), objs[0].Label))
    d.recompute()
    bad = [o.Label for o, _p, _t in done if not o.isValid()]
    if bad:
        raise ToolFailed("invalid after the change: %s" % ", ".join(bad[:6]), "pick another value; nothing was kept")
    o, real, t = done[0]
    new = _pval(getattr(o, real), t, real)
    res = {"id": o.Label, "count": len(done), "ids": [x[0].Label for x in done[:60]],
           "summary": "%s -> %s on %d object(s): %s (was %s)" % (real, new, len(done),
                                                                ", ".join(x[0].Label for x in done[:10]) +
                                                                (" ..." if len(done) > 10 else ""), ", ".join(olds[:4]))}
    if skipped:
        res["skipped"] = skipped[:20]
        res["summary"] += "; skipped %d" % len(skipped)
    return res


# ---------------------------------------------------------------- appearance

STYLES = ("as_is", "points", "wireframe", "hidden_line", "no_shading", "shaded", "flat_lines")
_STYLE_ALIAS = {"hidden": "hidden_line", "hiddenline": "hidden_line", "flat": "flat_lines", "flatlines": "flat_lines",
                "lines": "flat_lines", "normal": "as_is", "default": "as_is", "wire": "wireframe", "solid": "shaded",
                "shaded_with_edges": "flat_lines"}
_DISPLAY = {"points": "Points", "wireframe": "Wireframe", "shaded": "Shaded", "flat_lines": "Flat Lines"}


_BASIC = {"red": (0.85, 0.1, 0.1), "green": (0.1, 0.65, 0.2), "blue": (0.15, 0.35, 0.85), "yellow": (0.95, 0.85, 0.1),
          "orange": (0.95, 0.5, 0.1), "purple": (0.5, 0.2, 0.7), "white": (1.0, 1.0, 1.0), "pink": (0.95, 0.5, 0.7),
          "brown": (0.45, 0.3, 0.15), "cyan": (0.1, 0.75, 0.8)}


def _face_colors(o, spec):
    from .finish import rgb
    n = len(o.Shape.Faces) if _shape(o) is not None else 0
    out = {}
    for part in [x for x in str(spec).split(";") if x.strip()]:
        if ":" not in part:
            raise ToolFailed("can't read %r" % part.strip(), "face_colors='Face1:red; Face3:#ff8800'")
        f, c = part.split(":", 1)
        m = re.match(r"^\s*Face(\d+)\s*$", f)
        if not m or not 1 <= int(m.group(1)) <= n:
            raise ToolFailed("%s has no %s" % (o.Label, f.strip()), "it has Face1..Face%d" % n)
        try:
            out[int(m.group(1)) - 1] = rgb(c.strip())
        except ToolFailed:
            if _key(c) not in _BASIC:
                raise
            out[int(m.group(1)) - 1] = _BASIC[_key(c)]
    return out


@tool("appearance", "How things are drawn in the USER'S view: style (as_is, points, wireframe, hidden_line, "
      "no_shading, shaded, flat_lines; no refs = whole view), and on refs (labels, group words or all): transparency "
      "0-100, line_width, point_size, edges on/off, face_colors='Face1:red; Face3:#ff8800'", mutates=False)
def appearance(refs=None, style=None, transparency=None, line_width=None, point_size=None, face_colors=None,
               edges=None):
    d = _ad()
    st = _pick(style, STYLES, "style", _STYLE_ALIAS) if style not in (None, "") else None
    tr = _num(transparency, "transparency", 0, 100)
    lw = _num(line_width, "line_width", 0.1, 20)
    ps = _num(point_size, "point_size", 1, 30)
    ed = None if edges in (None, "") else units.boolean(edges, "edges")
    if refs in (None, "", []):
        objs = []
    elif _key(refs) in ("all", "everything"):
        objs = [o for o in d.Objects if _shape(o) is not None and not o.TypeId.startswith("App::")]
    else:
        objs = _vresolve(d, refs)
    per_obj = [x for x in (tr, lw, ps, face_colors, ed) if x not in (None, "")]
    if per_obj and not objs:
        raise ToolFailed("transparency, line_width, point_size, edges and face_colors need refs",
                         "refs = labels, group words (walls, roofs ...) or all")
    if st is None and not per_obj:
        raise ToolFailed("nothing to change", "give style, transparency, line_width, point_size, edges or face_colors")
    if st and objs and st not in _DISPLAY:
        raise ToolFailed("style %s works on the whole view only" % st,
                         "leave refs out, or per object use: " + ", ".join(_DISPLAY))
    fc = None
    if face_colors not in (None, ""):
        if len(objs) != 1:
            raise ToolFailed("face_colors works on one object", "give one label in refs")
        fc = _face_colors(objs[0], face_colors)
    parts = []
    if st:
        parts.append("%s style%s" % (st, "" if objs else " for the whole view"))
    for k, v in (("transparency", tr), ("line width", lw), ("point size", ps)):
        if v is not None:
            parts.append("%s %g" % (k, v))
    if ed is not None:
        parts.append("edges " + ("on" if ed else "off"))
    if fc:
        parts.append("%d face colour(s)" % len(fc))
    what = ", ".join(parts) + ((" on " + ", ".join(o.Label for o in objs[:6]) + (" +%d" % (len(objs) - 6)
                                                                                 if len(objs) > 6 else "")) if objs else "")
    G = _gui()
    if G is None:
        return _would("set " + what, count=len(objs))
    if st and not objs:
        G.runCommand("Std_DrawStyle", STYLES.index(st))
    done = 0
    for o in objs:
        vo = getattr(o, "ViewObject", None)
        if vo is None:
            continue
        modes = vo.getEnumerationsOfProperty("DisplayMode") if "DisplayMode" in vo.PropertiesList else []
        if st and _DISPLAY[st] in modes:
            vo.DisplayMode = _DISPLAY[st]
        if ed is not None and ("Flat Lines" if ed else "Shaded") in modes:
            vo.DisplayMode = "Flat Lines" if ed else "Shaded"
        for prop, v in (("Transparency", tr), ("LineWidth", lw), ("PointSize", ps)):
            if v is not None and prop in vo.PropertiesList:
                setattr(vo, prop, int(v) if prop == "Transparency" else float(v))
        if fc:
            n = len(o.Shape.Faces)
            cols = list(vo.DiffuseColor)
            if len(cols) != n:
                cols = [tuple(vo.ShapeColor[:3])] * n
            cols = [tuple(c[:3]) for c in cols]
            for i, c in fc.items():
                cols[i] = c
            vo.DiffuseColor = cols
        done += 1
    return {"summary": "set " + what, "applied": True, "count": done}


# ---------------------------------------------------------------- place_at

ANCHORS = ("base", "center", "bottom_center", "top_center", "min", "max")
_ANCHOR_ALIAS = {"centre": "center", "middle": "center", "origin": "base", "placement": "base", "corner": "min",
                 "bottom": "bottom_center", "top": "top_center", "bottom_centre": "bottom_center",
                 "top_centre": "top_center"}


def _anchor(o, which):
    if which == "base":
        return FreeCAD.Vector(o.Placement.Base) if hasattr(o, "Placement") else FreeCAD.Vector()
    sh = _shape(o)
    if sh is None or not sh.BoundBox.isValid():
        raise ToolFailed("%s has no shape to take a %s point from" % (o.Label, which), "use anchor=base")
    bb = sh.BoundBox
    c = bb.Center
    return {"center": c, "bottom_center": FreeCAD.Vector(c.x, c.y, bb.ZMin),
            "top_center": FreeCAD.Vector(c.x, c.y, bb.ZMax), "min": FreeCAD.Vector(bb.XMin, bb.YMin, bb.ZMin),
            "max": FreeCAD.Vector(bb.XMax, bb.YMax, bb.ZMax)}[which]


def _rotation(spec):
    s = str(spec).strip().lower()
    ax = FreeCAD.Vector(0, 0, 1)
    m = re.match(r"^([xyz])\s*[:=]\s*(.+)$", s)
    if m:
        ax = {"x": FreeCAD.Vector(1, 0, 0), "y": FreeCAD.Vector(0, 1, 0), "z": ax}[m.group(1)]
        s = m.group(2)
    return FreeCAD.Rotation(ax, units.angle(s))


def _moved_parts(o):
    base = getattr(o, "Base", None)
    own = base is not None and hasattr(base, "Placement") and [x for x in base.InList if x is not o] == []
    hosted = [x for x in o.InList if o in (getattr(x, "Hosts", None) or [])]
    return ([base] if own else [o]) + hosted


@tool("place_at", "Put an object at an absolute spot: at='x,y[,z]' or onto=<label> (its onto_anchor point), "
      "anchor = which point of the object lands there (base, center, bottom_center, top_center, min, max), "
      "offset='dx,dy,dz', rotation='90deg' (about z) or 'x:30deg' sets the absolute rotation; walls bring their openings")
def place_at(ref, at=None, onto=None, anchor="base", onto_anchor="center", rotation=None, offset=None):
    d = _doc_new()
    o = _obj(ref)
    if not hasattr(o, "Placement"):
        raise ToolFailed("%s has no placement" % o.Label, "pick a solid, wall, part or sketch")
    if getattr(o, "MapMode", "Deactivated") != "Deactivated":
        raise ToolFailed("%s is attached (%s); its position follows its support" % (o.Label, o.MapMode),
                         "set_prop ref=%s prop=MapMode value=Deactivated first, or move the support" % o.Label)
    if _is_level(o) or o.TypeId in ("App::DocumentObjectGroup",):
        raise ToolFailed("%s is a level or folder" % o.Label, "use move for levels and groups")
    if at in (None, "") and onto in (None, "") and rotation in (None, ""):
        raise ToolFailed("say where", "at='2m,3m' or onto=<label>, and/or rotation='90deg'")
    if at not in (None, "") and onto not in (None, ""):
        raise ToolFailed("give at= or onto=, not both")
    an = _pick(anchor, ANCHORS, "anchor", _ANCHOR_ALIAS)
    oan = _pick(onto_anchor, ANCHORS, "onto_anchor", _ANCHOR_ALIAS)
    off = units.point(offset) if offset not in (None, "") else FreeCAD.Vector()
    parts = _moved_parts(o)
    was = {p.Name: FreeCAD.Placement(p.Placement) for p in parts}
    if rotation not in (None, ""):
        rot = _rotation(rotation)
        pivot = _anchor(o, an)
        t = FreeCAD.Placement(FreeCAD.Vector(), rot.multiply(o.Placement.Rotation.inverted()), pivot)
        for p in parts:
            p.Placement = t.multiply(p.Placement)
        d.recompute()
    if at not in (None, ""):
        goal = units.point(at)
        if not re.search(r",.*,", str(at)):
            goal.z = _anchor(o, an).z
    elif onto not in (None, ""):
        tgt = _obj(onto)
        if tgt is o:
            raise ToolFailed("onto is the object itself", "name another object")
        goal = _anchor(tgt, oan)
    else:
        goal = _anchor(o, an)
    delta = goal + off - _anchor(o, an)
    for p in parts:
        pl = FreeCAD.Placement(p.Placement)
        pl.Base = pl.Base + delta
        p.Placement = pl
    d.recompute()
    for p in parts:
        if p is not o and getattr(p, "Hosts", None):
            for h in p.Hosts:
                h.touch()
    d.recompute()
    moved = [p.Label for p in parts if not p.Placement.isSame(was[p.Name], 1e-7)]
    pos = _anchor(o, an)
    res = {"id": o.Label, "summary": "%s %s now at %s%s" % (o.Label, an.replace("_", " "), _pt(pos),
                                                            "" if rotation in (None, "") else ", rotation %s" % rotation)}
    if not moved:
        res["summary"] += " (it was already there)"
    if len(moved) > 1:
        res["summary"] += "; moved with it: " + ", ".join(m for m in moved if m != o.Label)
    return res


# ---------------------------------------------------------------- window_shot / report_log

SHOTS = ("window", "dialog", "screen")


@tool("window_shot", "Picture of what the user sees: what=window (whole FreeCAD window with tree, task panel, report "
      "view), dialog (the open dialog/popup) or screen (everything, other apps like Blender too); returns the PNG path "
      "to Read", mutates=False)
def window_shot(what="window", path=None):
    w = _pick(what, SHOTS, "what", {"app": "window", "main": "window", "popup": "dialog", "desktop": "screen"})
    if path in (None, ""):
        p = os.path.join(tempfile.gettempdir(), "fc_%s_%s.png" % (w, time.strftime("%H%M%S")))
    else:
        p = os.path.abspath(os.path.expanduser(str(path)))
        if not os.path.isdir(os.path.dirname(p)):
            raise ToolFailed("folder %s does not exist" % os.path.dirname(p), "give a path in an existing folder")
        if not p.lower().endswith((".png", ".jpg", ".jpeg")):
            raise ToolFailed("path must end in .png or .jpg", "e.g. path=~/Desktop/shot.png")
    if _gui() is None:
        return _would("capture the %s to %s" % (w, p), path=p)
    G = _gui()
    QtCore, QtGui, QtWidgets = _qt()
    app = QtWidgets.QApplication.instance()
    mw = G.getMainWindow()
    if w == "window":
        pix = mw.grab()
    elif w == "dialog":
        dlg = app.activeModalWidget() or app.activePopupWidget()
        if dlg is None:
            dlg = next((x for x in app.topLevelWidgets() if x.isVisible() and x is not mw and isinstance(
                x, QtWidgets.QDialog)), None)
        if dlg is None:
            raise ToolFailed("no dialog is open", "use what=window to see the whole window")
        pix = dlg.grab()
    else:
        pix = QtGui.QGuiApplication.primaryScreen().grabWindow(0)
    if pix.isNull() or not pix.save(p):
        raise ToolFailed("could not capture the %s" % w, "macOS may need Screen Recording permission for what=screen")
    return {"summary": "captured the %s (%dx%d) to %s; Read it to look" % (w, pix.width(), pix.height(), p),
            "path": p, "applied": True}


LEVELS = ("all", "error", "warning")
_ERR = re.compile(r"error|exception|traceback|failed|invalid|cannot|can't", re.I)
_WARN = re.compile(r"warning|deprecated|ignored", re.I)


def _log_lines(text, level, n):
    lines = [ln for ln in text.splitlines() if ln.strip()]
    if level == "error":
        lines = [ln for ln in lines if _ERR.search(ln)]
    elif level == "warning":
        lines = [ln for ln in lines if _WARN.search(ln) or _ERR.search(ln)]
    return lines[-n:]


@tool("report_log", "Read the latest Report view and Python console messages (errors, warnings, recompute failures) "
      "on demand: lines=N, level=all|error|warning, source=report|python|both, clear=1 empties the Report view; "
      "also lists objects that are in error now", mutates=False)
def report_log(lines=40, level="all", source="report", clear=0):
    n = int(_num(lines, "lines", 1, 500, 40))
    lv = _pick(level, LEVELS, "level", {"errors": "error", "warnings": "warning"})
    src = _pick(source, ("report", "python", "both"), "source", {"console": "python", "all": "both"})
    clr = _flag(clear, "clear")
    d = FreeCAD.ActiveDocument
    broken = registry.broken(d) if d is not None else {}
    res = {"broken": ["%s: %s" % kv for kv in list(broken.items())[:20]]}
    G = _gui()
    if G is None:
        res.update(applied=False, lines=[],
                   summary="no FreeCAD window (headless): the Report view lives in the window; %d object(s) in error "
                           "now%s" % (len(broken), (": " + "; ".join(res["broken"][:4])) if broken else ""))
        return res
    QtCore, QtGui, QtWidgets = _qt()
    mw = G.getMainWindow()
    out = []
    if src in ("report", "both"):
        rv = mw.findChild(QtWidgets.QTextEdit, "ReportOutput")
        if rv is not None:
            out += ["[report] " + x for x in _log_lines(rv.toPlainText(), lv, n)]
            if clr:
                rv.clear()
    if src in ("python", "both"):
        pc = mw.findChild(QtWidgets.QPlainTextEdit, "Python console")
        if pc is not None:
            out += ["[python] " + x for x in _log_lines(pc.toPlainText(), lv, n)]
    res.update(lines=[x[:300] for x in out[-n:]], applied=True)
    res["summary"] = "%d %s line(s)%s; %d object(s) in error now" % (len(res["lines"]), lv, " (report cleared)" if clr
                                                                      else "", len(broken))
    if res["lines"]:
        res["summary"] += "; last: " + res["lines"][-1][:160]
    return res


# ---------------------------------------------------------------- preferences

_NAV = {"blender": "Blender", "cad": "CAD", "gesture": "Gesture", "inventor": "Inventor", "openinventor": "Inventor",
        "maya": "MayaGesture", "maya_gesture": "MayaGesture", "opencascade": "OpenCascade", "openscad": "OpenSCAD",
        "revit": "Revit", "siemens_nx": "SiemensNX", "nx": "SiemensNX", "solidworks": "SolidWorks",
        "tinkercad": "TinkerCAD", "touchpad": "Touchpad"}
_SCHEMA = {"standard": 0, "mm": 0, "mks": 1, "m": 1, "us": 2, "inch": 2, "imperial_decimal": 3, "cm": 4,
           "building_euro": 4, "ft_in": 5, "building_us": 5, "cnc": 6, "civil": 7, "fem": 8, "meter_decimal": 9}
_THEMES = {"dark": "FreeCAD Dark", "light": "FreeCAD Light", "classic": "FreeCAD Classic"}
PREFS = {
    "decimals": ("Units", "Decimals", "int", (0, 12), "digits shown after the decimal point"),
    "unit_system": ("Units", "UserSchema", "schema", None, "user unit schema: " + ", ".join(_SCHEMA)),
    "autosave": ("Document", "AutoSaveEnabled", "bool", None, "auto-recovery saves on/off"),
    "autosave_minutes": ("Document", "AutoSaveTimeout", "int", (1, 120), "minutes between auto-recovery saves"),
    "backup_files": ("Document", "CreateBackupFiles", "bool", None, "keep .FCBak backups when saving"),
    "backup_count": ("Document", "CountBackupFiles", "int", (1, 100), "how many .FCBak backups to keep"),
    "navigation": ("View", "NavigationStyle", "nav", None, "mouse navigation: " + ", ".join(sorted(_NAV))),
    "grid_show": ("Mod/Draft", "grid", "bool", None, "Draft/BIM grid shown during commands"),
    "grid_always": ("Mod/Draft", "alwaysShowGrid", "bool", None, "grid always shown in new views"),
    "grid_spacing": ("Mod/Draft", "gridSpacing", "lenstr", None, "distance between grid lines"),
    "grid_every": ("Mod/Draft", "gridEvery", "int", (1, 100), "a main line every N grid lines"),
    "grid_size": ("Mod/Draft", "gridSize", "int", (1, 10000), "grid lines in each direction"),
    "snap_always": ("Mod/Draft", "alwaysSnap", "bool", None, "snapping on without holding a key"),
    "snap_range": ("Mod/Draft", "snapRange", "int", (1, 100), "snap radius in screen pixels"),
    "text_height": ("Mod/Draft", "textheight", "len", None, "default Draft text height"),
    "wall_width": ("Mod/BIM", "WallWidth", "len", None, "default wall thickness for new walls"),
    "wall_height": ("Mod/BIM", "WallHeight", "len", None, "default wall height for new walls"),
    "theme": ("MainWindow", "Theme", "theme", None, "look of the app: dark, light, classic (applies its theme pack)"),
}
_GET = {"Boolean": "GetBool", "Integer": "GetInt", "Float": "GetFloat", "String": "GetString", "Unsigned": "GetUnsigned"}
_SETTER = {"Boolean": "SetBool", "Integer": "SetInt", "Float": "SetFloat", "String": "SetString",
           "Unsigned": "SetUnsigned"}
_PTYPE = {"int": "Integer", "schema": "Integer", "bool": "Boolean", "nav": "String", "lenstr": "String", "len": "Float",
          "theme": "String"}


def _raw(grp, name):
    for t, n, v in grp.GetContents() or []:
        if n == name:
            return t, v
    return None, None


def _pref_show(kind, v):
    if v is None:
        return "(default)"
    if kind == "nav":
        return next((k for k, x in _NAV.items() if "Gui::%sNavigationStyle" % x == v), v)
    if kind == "schema":
        return "%s (%d)" % (next((k for k, x in _SCHEMA.items() if x == v), "?"), v)
    if kind == "len":
        return fl(v)
    return v


def _raw_key(key):
    k = str(key).strip()
    if ":" not in k.replace("User parameter:", ""):
        raise ToolFailed("unknown preference %r" % key, "names: %s; or a raw 'Group/Path:Name' like "
                         "'View:Gradient' (under BaseApp/Preferences)" % ", ".join(PREFS))
    path, name = k.rsplit(":", 1)
    path = path.replace("User parameter:", "")
    if not path.startswith("BaseApp/"):
        path = "BaseApp/Preferences/" + path
    return "User parameter:" + path, name


def _apply_theme(pack):
    cfg = os.path.join(FreeCAD.getResourceDir(), "Gui", "PreferencePacks", pack, pack + ".cfg")
    if not os.path.isfile(cfg):
        raise ToolFailed("theme pack %s is not installed" % pack, "themes: " + ", ".join(_THEMES))
    n = 0

    def walk(el, path):
        nonlocal n
        for c in el:
            name = c.get("Name")
            if c.tag == "FCParamGroup":
                walk(c, path + [name])
                continue
            grp = FreeCAD.ParamGet("User parameter:" + "/".join(path[1:]))
            if c.tag == "FCText":
                grp.SetString(name, c.text or "")
            elif c.tag == "FCBool":
                grp.SetBool(name, c.get("Value") == "1")
            elif c.tag == "FCInt":
                grp.SetInt(name, int(c.get("Value")))
            elif c.tag == "FCUInt":
                grp.SetUnsigned(name, int(c.get("Value")))
            elif c.tag == "FCFloat":
                grp.SetFloat(name, float(c.get("Value")))
            else:
                continue
            n += 1
    walk(ET.parse(cfg).getroot().find("FCParamGroup"), ["Root"])
    return n


@tool("preferences", "Read and set user preferences: action=list|get|set, key = decimals, unit_system, autosave, "
      "autosave_minutes, backup_files, backup_count, navigation, grid_show, grid_spacing, grid_every, snap_always, "
      "text_height, wall_width, wall_height, theme (dark/light) ... or a raw 'Group:Name'; value for set", mutates=False)
def preferences(action="list", key=None, value=None):
    a = _pick(action, ("list", "get", "set"), "action", {"show": "list", "read": "get", "change": "set"})
    if a == "list":
        rows = {}
        for k, (path, name, kind, _rng, _doc) in PREFS.items():
            rows[k] = _pref_show(kind, _raw(FreeCAD.ParamGet(P + path), name)[1])
        return {"summary": "%d preferences: %s" % (len(rows), ", ".join("%s=%s" % kv for kv in list(rows.items())[:10])
                                                    + " ..."), "prefs": rows}
    if not key:
        raise ToolFailed("give key", "keys: " + ", ".join(PREFS))
    k = _key(key)
    if k in PREFS:
        path, name, kind, rng, _doc = PREFS[k]
        path = P + path
    else:
        path, name = _raw_key(key)
        kind, rng = None, None
    grp = FreeCAD.ParamGet(path)
    t, cur = _raw(grp, name)
    if a == "get":
        return {"summary": "%s = %s" % (k if kind else name, _pref_show(kind, cur) if kind else cur),
                "value": _pref_show(kind, cur) if kind else cur}
    if value is None:
        raise ToolFailed("set needs value", PREFS[k][4] if kind else "the new value")
    s = str(value).strip()
    if kind == "theme":
        pack = _THEMES.get(_key(s))
        if pack is None:
            raise ToolFailed("unknown theme %r" % value, "themes: " + ", ".join(_THEMES))
        n = _apply_theme(pack)
        grp.SetString(name, pack)
        return {"summary": "theme %s -> %s (%d settings from its pack%s)" % (cur or "(default)", pack, n,
                                                                             "" if FreeCAD.GuiUp else
                                                                             "; shows next time the window opens")}
    if kind is None:
        if t is None:
            low = s.lower()
            t = "Boolean" if low in ("true", "false", "on", "off", "yes", "no") else \
                "Integer" if re.match(r"^-?\d+$", s) else "Float" if re.match(r"^-?[\d.]+(e-?\d+)?$", s) else "String"
        new = units.boolean(s) if t == "Boolean" else int(s) if t in ("Integer", "Unsigned") else \
            float(s) if t == "Float" else s
    else:
        t = _PTYPE[kind]
        if kind == "int":
            new = int(_num(s, k, *rng))
        elif kind == "bool":
            new = units.boolean(s, k)
        elif kind == "schema":
            new = _SCHEMA.get(_key(s)) if not s.isdigit() else int(s)
            if new is None or not 0 <= new <= 9:
                raise ToolFailed("unknown unit system %r" % value, "one of: " + ", ".join(_SCHEMA))
        elif kind == "nav":
            nk = _key(s).replace("navigation", "").strip("_")
            if nk not in _NAV:
                raise ToolFailed("unknown navigation style %r" % value, "one of: " + ", ".join(sorted(_NAV)))
            new = "Gui::%sNavigationStyle" % _NAV[nk]
        elif kind == "len":
            new = units.length(s)
            if new <= 0:
                raise ToolFailed("%s must be above 0" % k, "e.g. value=200mm")
        else:
            mm = units.length(s)
            if mm <= 0:
                raise ToolFailed("%s must be above 0" % k, "e.g. value=500mm")
            new = "%g mm" % mm
    getattr(grp, _SETTER[t])(name, new)
    return {"summary": "%s %s -> %s" % (k if kind else name, _pref_show(kind, cur) if kind else cur,
                                        _pref_show(kind, new) if kind else new), "value": new}


# ---------------------------------------------------------------- macro

MACRO_ACTIONS = ("list", "run", "save", "button", "remove")
_TOOLBAR = "User parameter:BaseApp/Workbench/Global/Toolbar/Custom_AI"


def _macro_dir():
    d = FreeCAD.getUserMacroDir(True)
    os.makedirs(d, exist_ok=True)
    return d


def _macros():
    d = _macro_dir()
    return sorted(p for p in glob.glob(os.path.join(d, "*")) if p.lower().endswith((".fcmacro", ".py")))


def _macro_path(name):
    ms = _macros()
    s = str(name).strip().lower()
    hit = [p for p in ms if os.path.basename(p).lower() == s] or \
          [p for p in ms if os.path.splitext(os.path.basename(p))[0].lower() == s] or \
          [p for p in ms if s in os.path.basename(p).lower()]
    if len(hit) != 1:
        raise ToolFailed("macro %r %s" % (name, "is ambiguous" if hit else "not found"),
                         "macros: " + (", ".join(os.path.basename(p) for p in ms) or "none yet"))
    return hit[0]


def _add_button(path, label):
    G = _gui()
    cmd = G.Command.createCustomCommand(path, label, "Macro: " + label)
    grp = FreeCAD.ParamGet(_TOOLBAR)
    grp.SetString("Name", "AI macros")
    grp.SetBool("Active", True)
    grp.SetString(cmd, "FreeCAD")
    try:
        G.activeWorkbench().reloadActive()
    except Exception:
        pass
    return cmd


def _step_code(from_step):
    d = _ad()
    py = [s for s in replay.steps(d) if s.get("tool") == "python" and (s.get("args") or {}).get("code")
          and s.get("result", {}).get("ok")]
    if not py:
        raise ToolFailed("no working python step in this model's history", "give code='...' instead")
    if _key(from_step) in ("last", "latest"):
        return py[-1]["args"]["code"]
    hit = [s for s in py if str(s["n"]) == str(from_step).strip()]
    if not hit:
        raise ToolFailed("step %s is not a working python step" % from_step,
                         "python steps: " + ", ".join(str(s["n"]) for s in py[-12:]))
    return hit[0]["args"]["code"]


@tool("macro", "User macros: action=list, run (name), save (name, code= or from_step=last|N to keep a working AI "
      "python step; button=1 also adds a toolbar button), button (toolbar button for a macro), remove (to the Trash)",
      mutates=False)
def macro(action="list", name=None, code=None, from_step=None, button=0, overwrite=0):
    a = _pick(action, MACRO_ACTIONS, "action", {"delete": "remove", "execute": "run", "add": "save"})
    if a == "list":
        rows = [{"name": os.path.basename(p), "size": _size(os.path.getsize(p)), "modified": _when(os.path.getmtime(p))}
                for p in _macros()]
        return {"summary": "%d macro(s) in %s%s" % (len(rows), _macro_dir(), (": " + ", ".join(
            r["name"] for r in rows[:15])) if rows else ""), "macros": rows}
    if not name:
        raise ToolFailed("give name", "the macro's name, e.g. name='stair railing'")
    if a == "save":
        nm = re.sub(r"[^\w \-]", "", str(name)).strip()
        if not nm:
            raise ToolFailed("name %r has no usable characters" % name, "letters, digits, spaces, - and _")
        if (code in (None, "")) == (from_step in (None, "")):
            raise ToolFailed("give code= or from_step=, one of them", "from_step=last keeps the last working python step")
        src = code if code not in (None, "") else _step_code(from_step)
        try:
            compile(src, nm, "exec")
        except SyntaxError as e:
            raise ToolFailed("the code does not compile: %s (line %s)" % (e.msg, e.lineno), "fix it and save again")
        p = os.path.join(_macro_dir(), nm + ".FCMacro")
        if os.path.exists(p) and not _flag(overwrite, "overwrite"):
            raise ToolFailed("macro %s already exists" % os.path.basename(p), "overwrite=1 replaces it, or pick a new name")
        header = "# AI macro '%s', saved %s\nimport FreeCAD as App\nimport FreeCAD\ntry:\n    import FreeCADGui as Gui\n" \
                 "except ImportError:\n    pass\ndoc = App.ActiveDocument\n\n" % (nm, time.strftime("%Y-%m-%d %H:%M"))
        with open(p, "w", encoding="utf-8") as f:
            f.write(header + src.rstrip() + "\n")
        res = {"id": os.path.basename(p), "path": p, "summary": "saved macro %s (%d lines)" % (os.path.basename(p),
                                                                                              src.count("\n") + 1)}
        if _flag(button, "button"):
            if _gui() is None:
                res["summary"] += "; no window (headless): would add a toolbar button"
                res["applied"] = False
            else:
                res["command"] = _add_button(p, nm)
                res["summary"] += "; toolbar button added (AI macros toolbar)"
        return res
    p = _macro_path(name)
    if a == "run":
        r = registry.call("python", {"file": p})
        if not r.get("ok"):
            raise ToolFailed("macro %s failed: %s" % (os.path.basename(p), r.get("error")), r.get("hint"))
        r = {k: v for k, v in r.items() if k not in ("ok", "ms")}
        r["summary"] = "ran macro %s: %s" % (os.path.basename(p), r.get("summary", ""))
        return r
    if a == "button":
        if _gui() is None:
            return _would("add a toolbar button for %s" % os.path.basename(p), path=p)
        cmd = _add_button(p, os.path.splitext(os.path.basename(p))[0])
        return {"summary": "toolbar button for %s added (AI macros toolbar)" % os.path.basename(p), "command": cmd}
    trash = os.path.expanduser("~/.Trash")
    dest = os.path.join(trash if os.path.isdir(trash) else _macro_dir(), os.path.basename(p) +
                        ("" if os.path.isdir(trash) else ".removed"))
    if os.path.exists(dest):
        dest += time.strftime(".%H%M%S")
    shutil.move(p, dest)
    return {"summary": "moved macro %s to %s (restore it from there)" % (os.path.basename(p), os.path.dirname(dest)),
            "path": dest}


# ---------------------------------------------------------------- recover_files / recent_files

def _recovery():
    out = []
    root = FreeCAD.getUserCachePath()
    for dr in sorted(glob.glob(os.path.join(root, "*_Doc_*"))):
        fc = os.path.join(dr, "fc_recovery_file.fcstd")
        folder = os.path.join(dr, "fc_recovery_files")
        src = fc if os.path.isfile(fc) else folder if os.path.isfile(os.path.join(folder, "Document.xml")) else None
        if src is None:
            continue
        info = {"Label": "Unnamed", "FileName": "", "Status": "Created"}
        x = os.path.join(dr, "fc_recovery_file.xml")
        if os.path.isfile(x):
            try:
                for el in ET.parse(x).getroot():
                    info[el.tag] = (el.text or "").strip()
            except ET.ParseError:
                pass
        mt = os.path.getmtime(src if src == fc else os.path.join(folder, "Document.xml"))
        size = os.path.getsize(fc) if src == fc else sum(os.path.getsize(os.path.join(folder, f))
                                                         for f in os.listdir(folder))
        out.append({"kind": "recovery", "label": info["Label"], "file": info["FileName"], "status": info["Status"],
                    "live": dr.endswith("_%d" % os.getpid()), "src": src, "t": mt, "size": size})
    return out


def _backups(path):
    if not path:
        return []
    folder, base = os.path.split(path)
    stem = os.path.splitext(base)[0]
    out = []
    for p in sorted(glob.glob(os.path.join(glob.escape(folder), glob.escape(stem) + "*"))):
        b = os.path.basename(p)
        if p == path or not (b.lower().endswith(".fcbak") or re.match(re.escape(base) + r"\d+$", b)):
            continue
        out.append({"kind": "backup", "label": b, "file": path, "src": p, "t": os.path.getmtime(p),
                    "size": os.path.getsize(p), "status": "backup", "live": False})
    return out


def _zip_folder(folder, dest):
    with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED) as z:
        z.write(os.path.join(folder, "Document.xml"), "Document.xml")
        for f in sorted(os.listdir(folder)):
            if f != "Document.xml" and os.path.isfile(os.path.join(folder, f)):
                z.write(os.path.join(folder, f), f)


@tool("recover_files", "List auto-recovery files and .FCBak backups (times, sizes; doc = label or file filter, "
      "default all recovery + the active file's backups); open=R1|B2 opens one as a COPY in a new document",
      mutates=False)
def recover_files(doc=None, open=None, limit=20):
    n = int(_num(limit, "limit", 1, 200, 20))
    rec = _recovery()
    paths = set()
    if doc not in (None, ""):
        s = str(doc).lower()
        rec = [r for r in rec if s in r["label"].lower() or s in r["file"].lower()]
        for d in FreeCAD.listDocuments().values():
            if d.FileName and (s in d.Label.lower() or s in d.FileName.lower()):
                paths.add(d.FileName)
        if os.path.isfile(os.path.expanduser(str(doc))):
            paths.add(os.path.abspath(os.path.expanduser(str(doc))))
        paths |= {r["file"] for r in rec if r["file"]}
    elif FreeCAD.ActiveDocument is not None and FreeCAD.ActiveDocument.FileName:
        paths.add(FreeCAD.ActiveDocument.FileName)
    rec.sort(key=lambda r: -r["t"])
    bak = sorted([b for p in paths for b in _backups(p)], key=lambda r: -r["t"])
    for i, r in enumerate(rec):
        r["id"] = "R%d" % (i + 1)
    for i, r in enumerate(bak):
        r["id"] = "B%d" % (i + 1)
    allr = rec + bak
    if open not in (None, ""):
        key = str(open).strip().upper()
        hit = [r for r in allr if r["id"] == key] or [r for r in allr if os.path.abspath(
            os.path.expanduser(str(open))) == r["src"]]
        if not hit:
            raise ToolFailed("no recovery file or backup %r" % open, "ids: " + (", ".join(r["id"] for r in allr[:30])
                                                                            or "none found"))
        r = hit[0]
        stem = re.sub(r"[^\w\- ]", "", os.path.splitext(os.path.basename(r["file"] or r["label"]))[0]) or "recovered"
        dest = os.path.join(tempfile.mkdtemp(prefix="fc_recover_"), "%s (%s copy).FCStd" % (stem, r["kind"]))
        if os.path.isdir(r["src"]):
            _zip_folder(r["src"], dest)
        else:
            shutil.copy2(r["src"], dest)
        try:
            nd = FreeCAD.openDocument(dest)
        except Exception as e:
            raise ToolFailed("could not open %s: %s" % (r["id"], e), "the file may be damaged; try another one")
        return {"id": nd.Label, "path": dest, "summary": "opened %s %s (%s, %s) as a copy: document %s, %d objects; the "
                "original is untouched" % (r["kind"], r["id"], _when(r["t"]), _size(r["size"]), nd.Label,
                                           len(nd.Objects))}
    rows = [{"id": r["id"], "kind": r["kind"], "label": r["label"], "file": r["file"], "status": r["status"],
             "saved": _when(r["t"]), "size": _size(r["size"]), "live": r["live"]} for r in allr[:n]]
    return {"summary": "%d recovery file(s), %d backup(s)%s" % (len(rec), len(bak), (": " + "; ".join(
        "%s %s %s" % (x["id"], x["label"], x["saved"]) for x in rows[:6])) if rows else ""), "files": rows}


def _recent():
    grp = FreeCAD.ParamGet(P + "RecentFiles")
    out = []
    for t, k, v in grp.GetContents() or []:
        m = re.match(r"^MRU(\d+)$", k)
        if m and v:
            out.append((int(m.group(1)), v))
    return [p for _i, p in sorted(out)]


@tool("recent_files", "List recently opened files (name, folder, last change) and open one: open = a number from "
      "the list, part of the name, or words like \"yesterday's villa\"", mutates=False)
def recent_files(open=None, limit=10):
    n = int(_num(limit, "limit", 1, 50, 10))
    files = _recent()
    rows = [{"n": i + 1, "name": os.path.basename(p), "folder": os.path.dirname(p), "exists": os.path.exists(p),
             "modified": _when(os.path.getmtime(p)) if os.path.exists(p) else None} for i, p in enumerate(files)]
    if open in (None, ""):
        return {"summary": "%d recent file(s)%s" % (len(rows), (": " + ", ".join(
            "%d %s (%s)" % (r["n"], r["name"], r["modified"] or "missing") for r in rows[:n])) if rows else ""),
            "files": rows[:n]}
    s = str(open).strip().lower()
    pool = [(i, p) for i, p in enumerate(files) if os.path.exists(p)]
    if s.isdigit():
        hit = [x for x in pool if x[0] + 1 == int(s)]
    else:
        day = None
        for w, dd in (("today", 0), ("yesterday", 1)):
            if w in s:
                day = datetime.date.today() - datetime.timedelta(days=dd)
                s = re.sub(w + r"('s)?", "", s)
        words = [w for w in re.split(r"[\s_\-]+", s) if w and w not in ("the", "file", "model", "my", "open")]
        hit = [x for x in pool if all(w in os.path.basename(x[1]).lower() for w in words) and
               (day is None or datetime.date.fromtimestamp(os.path.getmtime(x[1])) == day)]
    if not hit:
        raise ToolFailed("no recent file matches %r" % open, "recent: " + (", ".join(
            "%d %s" % (r["n"], r["name"]) for r in rows[:10]) or "none"))
    p = hit[0][1]
    r = registry.call("open_doc", {"path": p})
    if not r.get("ok"):
        raise ToolFailed(r.get("error", "could not open %s" % p), r.get("hint"))
    return {"id": r.get("id") or os.path.basename(p), "path": p,
            "summary": "opened %s (changed %s)%s" % (os.path.basename(p), _when(os.path.getmtime(p)),
                                                    "; %d other match(es)" % (len(hit) - 1) if len(hit) > 1 else "")}


# ---------------------------------------------------------------- doc_diff

_TINY = re.compile(r"-?\d+(\.\d+)?e-(0?[7-9]|[1-9]\d)\b")  # float noise like 3.08e-19 after a reload


def _snap(d, shapes=False):
    out = {}
    for o in d.Objects:
        if o.TypeId.startswith(_HELPERS):
            continue
        props = {}
        for p in o.PropertiesList:
            if p in _NOISE or p in ("Label", "Placement", "AttacherEngine") or "Hidden" in o.getEditorMode(p):
                continue
            try:
                v = _show(o, p)
            except Exception:
                continue
            if v not in (None, "", []):
                props[p] = _TINY.sub("0", str(v))[:120]
        try:
            props["Placement"] = str(_show(o, "Placement"))
        except Exception:
            pass
        sh = _shape(o)
        e = {"label": o.Label, "type": _kind(o) or o.TypeId, "props": props}
        if sh is not None:
            e["volume"] = sh.Volume if sh.Solids else 0.0
            e["area"] = sh.Area
            if shapes:
                e["shape"] = sh.copy()
        out[o.Name] = e
    return out


def _open_copy(path):
    p = os.path.abspath(os.path.expanduser(str(path)))
    if not os.path.isfile(p):
        raise ToolFailed("no file %s" % p, "give a .FCStd path or the name of an open document")
    tmp = os.path.join(tempfile.mkdtemp(prefix="fc_diff_"), os.path.basename(p))
    shutil.copy2(p, tmp)
    return FreeCAD.openDocument(tmp, True)


def _side(spec, shapes):
    """(title, snapshot) for an open document or a file opened hidden as a copy."""
    s = str(spec).strip()
    if not s.lower().endswith((".fcstd", ".fcbak")) and not os.path.isfile(os.path.expanduser(s)):
        d = _find_doc(s)
        return d.Label, _snap(d, shapes)
    act = FreeCAD.ActiveDocument
    d = _open_copy(s)
    try:
        return os.path.basename(s), _snap(d, shapes)
    finally:
        FreeCAD.closeDocument(d.Name)
        if act is not None and act.Name in FreeCAD.listDocuments():
            FreeCAD.setActiveDocument(act.Name)


def _diff(a, b):
    added = [b[k]["label"] for k in b if k not in a]
    removed = [a[k]["label"] for k in a if k not in b]
    changed = []
    for k in a:
        if k not in b:
            continue
        pa, pb = a[k]["props"], b[k]["props"]
        diffs = ["%s: %s -> %s" % (p, pa.get(p, "-"), pb.get(p, "-")) for p in sorted(set(pa) | set(pb))
                 if pa.get(p) != pb.get(p)]
        if a[k]["label"] != b[k]["label"]:
            diffs.insert(0, "Label: %s -> %s" % (a[k]["label"], b[k]["label"]))
        va, vb = a[k].get("volume", 0.0), b[k].get("volume", 0.0)
        if abs(vb - va) > 1e-3:
            diffs.append("volume %s%s" % ("+" if vb > va else "-", units.fmt_volume(abs(vb - va))))
        elif abs(b[k].get("area", 0.0) - a[k].get("area", 0.0)) > 1e-3:
            diffs.append("area %s -> %s" % (units.fmt_area(a[k]["area"]), units.fmt_area(b[k]["area"])))
        if diffs:
            changed.append({"id": b[k]["label"], "changes": diffs[:8]})
    dv = sum(x.get("volume", 0.0) for x in b.values()) - sum(x.get("volume", 0.0) for x in a.values())
    return added, removed, changed, dv


def _xy(sh, cap=400):
    segs = []
    for e in sh.Edges[:cap]:
        try:
            pts = e.discretize(2 if type(e.Curve).__name__ == "Line" else 16)
        except Exception:
            continue
        segs.append(([p.x for p in pts], [p.y for p in pts]))
    return segs


def _diff_png(path, ta, a, tb, b, changed_ids):
    from matplotlib.figure import Figure
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    fig = Figure(figsize=(12, 6), dpi=100)
    FigureCanvasAgg(fig)
    for i, (title, snap, other, gone) in enumerate(((ta, a, b, "#d62728"), (tb, b, a, "#2ca02c"))):
        ax = fig.add_subplot(1, 2, i + 1)
        ax.set_title(title)
        ax.set_aspect("equal")
        ax.axis("off")
        for k, e in snap.items():
            if "shape" not in e:
                continue
            col = gone if k not in other else "#ff7f0e" if e["label"] in changed_ids else "#999999"
            for xs, ys in _xy(e["shape"]):
                ax.plot(xs, ys, color=col, linewidth=1.2 if col != "#999999" else 0.6)
    fig.text(0.5, 0.02, "grey same, orange changed, red only on the left (removed), green only on the right (added); "
                        "seen from above", ha="center", fontsize=9)
    fig.savefig(path)


@tool("doc_diff", "Compare two versions: a, b = .FCStd files or open documents (b defaults to the active one; no a = "
      "the saved file vs the open model), or step=N (recorded step N vs now): objects added, removed, changed "
      "(property diffs, volume/area); picture=1 adds a side-by-side plan PNG", mutates=False)
def doc_diff(a=None, b=None, step=None, picture=0, limit=30):
    n = int(_num(limit, "limit", 1, 200, 30))
    pic = _flag(picture, "picture")
    if step not in (None, ""):
        d = _ad()
        st = replay.steps(d)
        if not st:
            raise ToolFailed("this model has no recorded steps", "compare files instead: a=<file.FCStd>")
        k = int(_num(step, "step", 0, st[-1]["n"]))
        at = replay.rewound_at(d)
        cur = st[-1]["n"] if at is None else at
        sb = _snap(d, pic)
        r = replay.goto(d, k)
        if not r.get("ok"):
            replay.goto(d, cur)
            raise ToolFailed("can't reach step %d: %s" % (k, r.get("error")), "compare saved files instead, or "
                             "replay_goto n=%d rebuild=1 first" % k)
        try:
            sa = _snap(d, pic)
        finally:
            back = replay.goto(d, cur)
        if not back.get("ok"):
            raise ToolFailed("compared, but could not return to step %d: %s" % (cur, back.get("error")),
                             "run replay_goto n=%d" % cur)
        ta, tb = "step %d" % k, "now (step %d)" % cur
    elif a in (None, ""):
        d = _ad()
        if not d.FileName or not os.path.isfile(d.FileName):
            raise ToolFailed("%s was never saved, nothing to compare with" % d.Label, "save_doc first, or give a=<file>")
        ta, sa = _side(d.FileName, pic)
        ta = "saved " + ta
        tb, sb = d.Label + " (open)", _snap(d, pic)
    else:
        ta, sa = _side(a, pic)
        if b in (None, ""):
            d = _ad()
            tb, sb = d.Label, _snap(d, pic)
        else:
            tb, sb = _side(b, pic)
    added, removed, changed, dv = _diff(sa, sb)
    res = {"added": added[:n], "removed": removed[:n], "changed": changed[:n],
           "summary": "%s vs %s: %d added, %d removed, %d changed; total volume %s%s" % (
               ta, tb, len(added), len(removed), len(changed), "+" if dv >= 0 else "-", units.fmt_volume(abs(dv)))}
    bits = []
    if added:
        bits.append("added " + ", ".join(added[:5]))
    if removed:
        bits.append("removed " + ", ".join(removed[:5]))
    if changed:
        bits.append("changed " + "; ".join("%s (%s)" % (c["id"], c["changes"][0]) for c in changed[:3]))
    if bits:
        res["summary"] += ". " + ". ".join(bits)
    if pic:
        p = os.path.join(tempfile.gettempdir(), "fc_diff_%s.png" % time.strftime("%H%M%S"))
        _diff_png(p, ta, sa, tb, sb, {c["id"] for c in changed})
        res["picture"] = p
        res["summary"] += "; picture %s" % p
    return res


# ---------------------------------------------------------------- depends

def _layers(o, attr, depth):
    """[[direct], [next ring], ...] following InList (dependents) or OutList (inputs)."""
    rings, seen, cur = [], {o.Name}, [o]
    while cur and (depth == 0 or len(rings) < depth):
        nxt = []
        for x in cur:
            for y in getattr(x, attr):
                if y.Name not in seen and not y.TypeId.startswith(_HELPERS):
                    seen.add(y.Name)
                    nxt.append(y)
        if nxt:
            rings.append(nxt)
        cur = nxt
    return rings


def _dep_png(path, o, ins, outs):
    from matplotlib.figure import Figure
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    cols = [(-(i + 1), r) for i, r in enumerate(ins)] + [(0, [o])] + [(i + 1, r) for i, r in enumerate(outs)]
    tall = max(len(r) for _c, r in cols)
    fig = Figure(figsize=(max(6, 2.6 * len(cols)), max(3, 0.55 * min(tall, 30) + 1)), dpi=100)
    FigureCanvasAgg(fig)
    ax = fig.add_subplot(1, 1, 1)
    ax.axis("off")
    pos = {}
    for c, ring in cols:
        ring = ring[:30]
        for j, x in enumerate(ring):
            pos[x.Name] = (c, (len(ring) - 1) / 2.0 - j)
    for c, ring in cols:
        for x in ring[:30]:
            for y in x.OutList:
                if y.Name in pos and x.Name in pos:
                    (x0, y0), (x1, y1) = pos[x.Name], pos[y.Name]
                    ax.annotate("", xy=(x0, y0), xytext=(x1, y1), arrowprops=dict(
                        arrowstyle="->", color="#666666", lw=0.9, shrinkA=32, shrinkB=32))
    for c, ring in cols:
        for x in ring[:30]:
            px, py = pos[x.Name]
            fc = "#ffd27f" if x is o else "#cfe3ff" if c < 0 else "#ffd0d0"
            ax.text(px, py, x.Label, ha="center", va="center", fontsize=8,
                    bbox=dict(boxstyle="round", fc=fc, ec="#555555"))
    ax.set_xlim(min(c for c, _r in cols) - 0.7, max(c for c, _r in cols) + 0.7)
    ax.set_ylim(-tall / 2.0 - 0.5, tall / 2.0 + 0.5)
    ax.set_title("left: what %s needs (blue); right: what uses it (red); arrows point from input to user" % o.Label,
                 fontsize=9)
    fig.savefig(path)


@tool("depends", "What depends on an object and what it depends on ('what breaks if I delete this sketch'): ref, "
      "direction=both|uses|used_by, depth (0 = all the way, 1 = direct only), picture=1 draws the graph as a PNG",
      mutates=False)
def depends(ref, direction="both", depth=0, picture=0):
    _ad()
    o = _obj(ref)
    dr = _pick(direction, ("both", "uses", "used_by"), "direction",
               {"needs": "uses", "inputs": "uses", "dependents": "used_by", "users": "used_by", "breaks": "used_by"})
    dp = int(_num(depth, "depth", 0, 50, 0))
    ins = _layers(o, "OutList", dp) if dr in ("both", "uses") else []
    outs = _layers(o, "InList", dp) if dr in ("both", "used_by") else []
    uses = [x.Label for r in ins for x in r]
    used = [x.Label for r in outs for x in r]
    res = {"id": o.Label, "uses": uses[:80], "used_by": used[:80]}
    parts = []
    if dr != "uses":
        parts.append("used by %d: %s" % (len(used), ", ".join(used[:10]) or "nothing, deleting it breaks nothing"))
    if dr != "used_by":
        parts.append("needs %d: %s" % (len(uses), ", ".join(uses[:10]) or "nothing"))
    res["summary"] = "%s %s" % (o.Label, "; ".join(parts))
    if _flag(picture, "picture"):
        p = os.path.join(tempfile.gettempdir(), "fc_depends_%s.png" % re.sub(r"\W", "_", o.Name))
        _dep_png(p, o, ins, outs)
        res["picture"] = p
        res["summary"] += "; graph %s" % p
    return res


# ---------------------------------------------------------------- xref

XREF = ("list", "link", "reload", "repath", "bind", "detach")


def _xlinks(d, ref=None):
    out = []
    for o in d.Objects:
        if o.TypeId not in ("App::Link", "App::LinkPython") or "LinkedObject" not in o.PropertiesList:
            continue
        t = o.LinkedObject
        if isinstance(t, tuple):
            t = t[0] if t else None
        if t is None or t.Document is not d:
            out.append((o, t))
    if ref not in (None, ""):
        s = str(ref).strip().lower()
        out = [(o, t) for o, t in out if s == o.Label.lower() or (t is not None and (
            s in (t.Document.FileName or "").lower() or s == t.Document.Label.lower()))]
        if not out:
            raise ToolFailed("no external reference matches %r" % ref, "xref action=list shows them")
    return out


def _top_level(src):
    return [x for x in src.Objects if not x.TypeId.startswith(_HELPERS) and not [
        y for y in x.InList if not y.TypeId.startswith(_HELPERS)] and _shape(x) is not None]


def _load(path):
    p = os.path.abspath(os.path.expanduser(str(path)))
    for d in FreeCAD.listDocuments().values():
        if d.FileName and os.path.abspath(d.FileName) == p:
            return d
    if not os.path.isfile(p) or not p.lower().endswith(".fcstd"):
        raise ToolFailed("no FreeCAD file %s" % p, "give the path of a .FCStd file")
    act = FreeCAD.ActiveDocument
    d = FreeCAD.openDocument(p, True)
    if act is not None:
        FreeCAD.setActiveDocument(act.Name)
    return d


@tool("xref", "External references (survey, consultant model, standard detail): action=link (path=.FCStd, objects = "
      "labels in it, default all top-level parts), list, reload, repath (ref + path = new file), bind (copy them in "
      "for good), detach (remove the references); ref = a reference label or its file")
def xref(action="list", path=None, objects=None, ref=None, name=None):
    a = _pick(action, XREF, "action", {"attach": "link", "add": "link", "relink": "repath", "import": "bind",
                                       "remove": "detach", "unlink": "detach", "refresh": "reload"})
    d = _doc_new()
    if a == "link":
        if not path:
            raise ToolFailed("link needs path", "path = the .FCStd file to reference")
        if not d.FileName:
            raise ToolFailed("save this model first: FreeCAD stores external references relative to it",
                             "save_doc path=~/Documents/<name>.FCStd, then link again")
        src = _load(path)
        if src is d:
            raise ToolFailed("that is this model's own file", "reference another file")
        if objects not in (None, "", []):
            pick = []
            for r in _refs(objects):
                hits = src.getObjectsByLabel(r) or ([src.getObject(r)] if src.getObject(r) else [])
                if not hits:
                    raise ToolFailed("%s has no %r" % (os.path.basename(src.FileName), r),
                                     "objects: " + ", ".join(x.Label for x in _top_level(src)[:30]))
                pick.append(hits[0])
        else:
            pick = _top_level(src)
        if not pick:
            raise ToolFailed("%s has no parts to reference" % os.path.basename(src.FileName), "give objects=")
        made = []
        for x in pick:
            lk = d.addObject("App::Link", "Xref")
            lk.LinkedObject = x
            lk.Label = "xref %s" % x.Label
            made.append(lk)
        grp_label = name or "Xref %s" % os.path.splitext(os.path.basename(src.FileName))[0]
        if len(made) > 1:
            g = d.addObject("App::DocumentObjectGroup", "Xrefs")
            g.Label = grp_label
            g.Group = made
        d.recompute()
        return {"id": made[0].Label, "ids": [m.Label for m in made],
                "summary": "referenced %d object(s) from %s: %s%s" % (len(made), os.path.basename(src.FileName),
                                                                     ", ".join(x.Label for x in pick[:8]),
                                                                     " (in group %s)" % grp_label if len(made) > 1
                                                                     else "")}
    links = _xlinks(d, ref)
    if a == "list":
        rows = [{"id": o.Label, "object": t.Label if t is not None else None,
                 "file": t.Document.FileName if t is not None else None, "loaded": t is not None} for o, t in links]
        files = sorted({r["file"] for r in rows if r["file"]})
        return {"summary": "%d external reference(s)%s" % (len(rows), (" to " + ", ".join(
            os.path.basename(f) for f in files)) if files else ""), "refs": rows}
    if not links:
        raise ToolFailed("no external references in %s" % d.Label, "xref action=link path=<file> makes one")
    if a == "reload":
        docs = _unique(t.Document for _o, t in links if t is not None)
        for s in docs:
            s.restore()
        for o, _t in links:
            o.touch()
        d.recompute()
        return {"summary": "reloaded %s; %d reference(s) refreshed" % (", ".join(
            os.path.basename(s.FileName) for s in docs), len(links))}
    if a == "repath":
        if not path:
            raise ToolFailed("repath needs path", "path = the new .FCStd file")
        new = _load(path)
        moved, missing = [], []
        for o, t in links:
            if t is None:
                missing.append(o.Label)
                continue
            hit = new.getObject(t.Name)
            hit = hit if hit is not None and hit.Label == t.Label else (new.getObjectsByLabel(t.Label) or [hit])[0]
            if hit is None:
                missing.append("%s (%s)" % (o.Label, t.Label))
                continue
            o.LinkedObject = hit
            moved.append(o.Label)
        if not moved:
            raise ToolFailed("%s has none of the referenced objects" % os.path.basename(new.FileName),
                             "missing: " + ", ".join(missing[:10]))
        d.recompute()
        res = {"summary": "%d reference(s) now point at %s" % (len(moved), os.path.basename(new.FileName))}
        if missing:
            res["summary"] += "; not found there: " + ", ".join(missing[:6])
        return res
    if a == "bind":
        objs = [o for o, t in links if t is not None]
        if not objs:
            raise ToolFailed("the referenced files are not loaded", "xref action=reload first")
        got = d.importLinks(objs)
        d.recompute()
        return {"summary": "bound %d reference(s): %d object(s) copied into %s, no longer tied to the file" % (
            len(objs), len(got or []), d.Label), "ids": [x.Label for x in (got or [])][:40]}
    names = [o.Label for o, _t in links]
    for o, _t in links:
        d.removeObject(o.Name)
    for g in [x for x in d.Objects if x.TypeId == "App::DocumentObjectGroup" and x.Name.startswith("Xrefs")
              and not x.Group]:
        d.removeObject(g.Name)
    return {"summary": "detached %d reference(s): %s" % (len(names), ", ".join(names[:10]))}


# ---------------------------------------------------------------- copy_to_doc / doc_info

@tool("copy_to_doc", "Copy objects from the active document into another open document: refs, to = document name or "
      "label; deps=1 (default) brings what they are built from", mutates=False)
def copy_to_doc(refs, to, deps=1):
    src = _ad()
    objs = _unique(_obj(r) for r in _refs(refs))
    if not objs:
        raise ToolFailed("give refs", "labels in %s" % src.Label)
    dst = _find_doc(to)
    if dst is src:
        raise ToolFailed("%s is the active document" % dst.Label, "use copy inside one document, or doc_switch first")
    dst.openTransaction("AI: copy_to_doc")
    try:
        got = dst.copyObject(objs, _flag(deps, "deps"))
        got = list(got) if isinstance(got, (list, tuple)) else [got]
        names = [x.Name for x in got]
        from . import assets
        assets.share(dst)   # copied asset meshes join the ones already stored there
        got = [dst.getObject(n) for n in names if dst.getObject(n) is not None]
        dst.recompute()
        bad = [x.Label for x in got if not x.isValid()]
        if bad:
            raise ToolFailed("copies are broken in %s: %s" % (dst.Label, ", ".join(bad[:6])),
                             "try deps=1 so their inputs come too")
        dst.commitTransaction()
    except Exception:
        dst.abortTransaction()
        raise
    return {"id": got[0].Label if got else None, "ids": [x.Label for x in got][:60],
            "summary": "copied %s into %s (%d object(s) with inputs)" % (", ".join(o.Label for o in objs[:8]),
                                                                        dst.Label, len(got))}


_INFO = {"author": "CreatedBy", "company": "Company", "comment": "Comment", "license": "License",
         "license_url": "LicenseURL"}
_META = {"project": "Project", "client": "Client"}
_TPL = {"author": ("author_name", "author", "creator", "drawn_by"), "company": ("organization", "company", "owner"),
        "project": ("project", "project_name", "title_project"), "client": ("client", "customer")}


@tool("doc_info", "Read or set document metadata used by title blocks: project, client, author, company, comment, "
      "license, license_url; no arguments reads them; existing TechDraw title blocks are filled in too")
def doc_info(project=None, client=None, author=None, company=None, comment=None, license=None, license_url=None):
    d = _doc_new()
    vals = {"project": project, "client": client, "author": author, "company": company, "comment": comment,
            "license": license, "license_url": license_url}
    vals = {k: str(v) for k, v in vals.items() if v is not None}
    for k, v in vals.items():
        if len(v) > 500:
            raise ToolFailed("%s is too long (%d characters)" % (k, len(v)), "keep it under 500")
    meta = dict(d.Meta)
    changed, pages = [], 0
    for k, v in vals.items():
        if k in _INFO:
            setattr(d, _INFO[k], v)
        else:
            meta[_META[k]] = v
        changed.append(k)
    if any(k in _META for k in vals):
        d.Meta = meta
    if vals:
        for t in [x for x in d.Objects if "EditableTexts" in x.PropertiesList]:
            et = dict(t.EditableTexts)
            hit = False
            for k, v in vals.items():
                for slot in _TPL.get(k, ()):
                    if slot in et:
                        et[slot] = v
                        hit = True
            if hit:
                t.EditableTexts = et
                pages += 1
    cur = {k: getattr(d, p) for k, p in _INFO.items()}
    cur.update({k: d.Meta.get(p, "") for k, p in _META.items()})
    cur.update(created=getattr(d, "CreationDate", ""), modified=getattr(d, "LastModifiedDate", ""),
               file=d.FileName or "(not saved)")
    shown = ", ".join("%s=%s" % (k, cur[k]) for k in ("project", "client", "author", "company") if cur[k])
    s = ("set %s" % ", ".join(changed) + ("; %d title block(s) updated" % pages if pages else "") + ". ") if changed else ""
    return {"id": d.Label, "info": cur, "summary": "%s%s: %s" % (s, d.Label, shown or "no project info yet")}


# ---------------------------------------------------------------- task_panel / workbench / addons

def _panel_text(w, QtWidgets):
    out = []
    for c in w.findChildren(QtWidgets.QWidget):
        if not c.isVisible() or len(out) >= 40:
            continue
        if isinstance(c, QtWidgets.QLabel) and c.text().strip():
            out.append(re.sub(r"<[^>]+>", "", c.text()).strip()[:120])
        elif isinstance(c, QtWidgets.QLineEdit):
            out.append("[field] " + c.text()[:80])
        elif isinstance(c, QtWidgets.QAbstractSpinBox):
            out.append("[number] " + c.text())
        elif isinstance(c, QtWidgets.QComboBox):
            out.append("[choice] " + c.currentText())
        elif isinstance(c, QtWidgets.QCheckBox):
            out.append("[%s] %s" % ("x" if c.isChecked() else " ", c.text()))
        elif isinstance(c, QtWidgets.QPushButton) and c.text().strip():
            out.append("[button] " + c.text().replace("&", ""))
    return out


def _click(box, roles, QtWidgets):
    for b in box.buttons():
        if box.buttonRole(b) in roles and b.isEnabled():
            b.click()
            return b.text().replace("&", "")
    return None


@tool("task_panel", "The open task panel or dialog (a command left half done): action=read shows its title, fields and "
      "buttons; accept (OK), cancel, or close", mutates=False)
def task_panel(action="read"):
    a = _pick(action, ("read", "accept", "cancel", "close"), "action",
              {"ok": "accept", "apply": "accept", "reject": "cancel", "show": "read"})
    G = _gui()
    if G is None:
        if a == "read":
            return {"summary": "no FreeCAD window (headless): no task panel or dialog can be open", "open": False,
                    "applied": False}
        return _would("%s the open task panel or dialog" % a)
    QtCore, QtGui, QtWidgets = _qt()
    app = QtWidgets.QApplication.instance()
    mw = G.getMainWindow()
    modal = app.activeModalWidget()
    panel = bool(G.Control.activeDialog())
    if modal is None and not panel:
        return {"summary": "no task panel or dialog is open", "open": False}
    if modal is not None:
        title = modal.windowTitle() or type(modal).__name__
        if a == "read":
            txt = _panel_text(modal, QtWidgets)
            return {"summary": "dialog '%s' is open: %s" % (title, "; ".join(txt[:12])), "open": True, "kind": "dialog",
                    "texts": txt}
        boxes = modal.findChildren(QtWidgets.QDialogButtonBox)
        AR, RR = QtWidgets.QDialogButtonBox.AcceptRole, QtWidgets.QDialogButtonBox.RejectRole
        hit = None
        for bx in boxes:
            hit = _click(bx, (AR, QtWidgets.QDialogButtonBox.YesRole) if a == "accept" else
                         (RR, QtWidgets.QDialogButtonBox.NoRole), QtWidgets)
            if hit:
                break
        if hit is None and isinstance(modal, QtWidgets.QDialog):
            modal.accept() if a == "accept" else modal.reject()
            hit = "accept" if a == "accept" else "reject"
        return {"summary": "dialog '%s': pressed %s" % (title, hit), "applied": True}
    tv = [w for w in mw.findChildren(QtWidgets.QWidget) if w.metaObject().className() == "Gui::TaskView::TaskView"]
    tv = tv[0] if tv else None
    if a == "read":
        txt = _panel_text(tv, QtWidgets) if tv is not None else []
        return {"summary": "task panel open: %s" % ("; ".join(txt[:14]) or "(no readable text)"), "open": True,
                "kind": "task", "texts": txt}
    hit = None
    if tv is not None and a in ("accept", "cancel"):
        AR, RR = QtWidgets.QDialogButtonBox.AcceptRole, QtWidgets.QDialogButtonBox.RejectRole
        for bx in tv.findChildren(QtWidgets.QDialogButtonBox):
            if bx.isVisible():
                hit = _click(bx, (AR,) if a == "accept" else (RR,), QtWidgets)
                if hit:
                    break
    if hit is None:
        if a == "accept":
            raise ToolFailed("the task panel has no OK button to press", "task_panel action=read shows its buttons")
        G.Control.closeDialog()
        hit = "close"
    return {"summary": "task panel: %s" % hit, "applied": True}


_WB_ALIAS = {"arch": "bim", "drawing": "techdraw", "sketch": "sketcher", "path": "cam", "cnc": "cam",
             "parts": "part", "2d": "draft", "drafting": "draft", "sheet": "spreadsheet", "start_page": "start"}


def _wb_norm(s):
    k = re.sub(r"[\s_\-]+", "", str(s).lower())
    k = re.sub(r"workbench$", "", k)
    return re.sub(r"[\s_\-]+", "", _WB_ALIAS.get(k, k))


def _wb_dirs():
    out = {}
    for root in (os.path.join(FreeCAD.getHomePath(), "Mod"), os.path.join(FreeCAD.getUserAppDataDir(), "Mod")):
        if os.path.isdir(root):
            for n in os.listdir(root):
                if os.path.isfile(os.path.join(root, n, "InitGui.py")) or os.path.isdir(
                        os.path.join(root, n, "freecad")):
                    out[n] = n
    return out


@tool("workbench", "Switch the user's workbench by name (BIM, TechDraw, Part Design, Sketcher, Draft, FEM, CAM, "
      "Spreadsheet, Assembly, an add-on ...); no name lists them and says which is active", mutates=False)
def workbench(name=None):
    G = _gui()
    if G is not None:
        wbs = {k: getattr(w, "MenuText", k) for k, w in G.listWorkbenches().items()}
        try:
            active = G.activeWorkbench().name()
        except Exception:
            active = None
    else:
        wbs, active = _wb_dirs(), None
    if name in (None, ""):
        return {"summary": "%d workbenches%s: %s" % (len(wbs), " (active %s)" % active if active else "",
                                                     ", ".join(sorted(wbs.values()))), "workbenches": sorted(wbs.values()),
                "active": active}
    want = _wb_norm(name)
    hit = [k for k, t in wbs.items() if want in (_wb_norm(k), _wb_norm(t))] or \
          [k for k, t in wbs.items() if want and (_wb_norm(t).startswith(want) or _wb_norm(k).startswith(want))]
    if not hit:
        raise ToolFailed("no workbench %r" % name, "workbenches: " + ", ".join(sorted(wbs.values())))
    k = hit[0]
    if G is None:
        return _would("switch to the %s workbench" % wbs[k], workbench=wbs[k])
    G.activateWorkbench(k)
    return {"summary": "switched to the %s workbench" % wbs[k], "applied": True, "workbench": wbs[k]}


def _git(path, *args, timeout=8):
    try:
        r = subprocess.run(["git", "-C", path] + list(args), capture_output=True, text=True, timeout=timeout)
        return r.stdout.strip() if r.returncode == 0 else None
    except (OSError, subprocess.TimeoutExpired):
        return None


def _addon(path):
    row = {"name": os.path.basename(path)}
    pkg = os.path.join(path, "package.xml")
    if os.path.isfile(pkg):
        try:
            root = ET.parse(pkg).getroot()
            ns = {"p": root.tag.split("}")[0].strip("{")} if root.tag.startswith("{") else {}
            find = (lambda t: root.find("p:" + t, ns)) if ns else root.find
            for t in ("version", "description"):
                el = find(t)
                if el is not None and el.text:
                    row[t] = el.text.strip()[:100]
        except ET.ParseError:
            pass
    if os.path.isdir(os.path.join(path, ".git")):
        row["commit"] = _git(path, "log", "-1", "--format=%h %cs")
    return row


@tool("addons", "Installed add-ons with versions; check=1 asks their git remotes for updates (network, a few seconds); "
      "name= one add-on; install=<name> opens the Addon Manager so the user can approve the install", mutates=False)
def addons(name=None, check=0, install=None):
    root = os.path.join(FreeCAD.getUserAppDataDir(), "Mod")
    dirs = sorted(p for p in glob.glob(os.path.join(root, "*")) if os.path.isdir(p) and
                  not os.path.basename(p).startswith((".", "__")))
    if install not in (None, ""):
        what = "open the Addon Manager for the user to install %s (installing needs their go-ahead)" % install
        if _gui() is None:
            return _would(what)
        _gui().runCommand("Std_AddonMgr")
        return {"summary": "opened the Addon Manager: the user picks %s and presses Install" % install,
                "applied": True}
    if name not in (None, ""):
        s = str(name).lower()
        dirs = [p for p in dirs if s in os.path.basename(p).lower()]
        if not dirs:
            raise ToolFailed("no add-on %r installed" % name, "installed: " + ", ".join(
                os.path.basename(p) for p in glob.glob(os.path.join(root, "*")) if os.path.isdir(p)))
    rows = [_addon(p) for p in dirs]
    if _flag(check, "check"):
        def probe(p):
            local = _git(p, "rev-parse", "HEAD")
            remote = _git(p, "ls-remote", "origin", "HEAD", timeout=12)
            if not local or not remote:
                return "unknown (no git remote reachable)"
            return "up to date" if remote.split()[0] == local else "update available"
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as ex:
            for row, st in zip(rows, ex.map(probe, dirs)):
                row["update"] = st
    ups = [r["name"] for r in rows if r.get("update") == "update available"]
    s = "%d add-on(s): %s" % (len(rows), ", ".join("%s %s" % (r["name"], r.get("version", r.get("commit", "")))
                                                    for r in rows[:25]))
    if _flag(check, "check"):
        s += "; updates for %s" % (", ".join(ups) if ups else "none")
    return {"summary": s, "addons": rows}


DOCS = {
    "camera": {
        "action": "zoom_in, zoom_out, zoom (needs factor), fit (everything), fit_selection, focus (target), view "
                  "(standard view), pan, orbit, spin (slow turntable until stop), stop, perspective, orthographic, box "
                  "(plan rectangle); aliases: in, out, rotate, ortho, area",
        "factor": "zoom factor: 2 = twice as close; zoom_in/zoom_out default 1.5; with focus an extra zoom",
        "view": "top, front, rear (back), left, right, bottom, iso (3d), dimetric, trimetric; plan = top",
        "target": "for focus: labels (comma or JSON list) or group words: walls, doors, windows, rooms, levels ...",
        "direction": "pan: left/right/up/down (the camera moves that way); orbit: left/right turn around the vertical "
                     "axis, up/down tilts (up = look more from above); default right",
        "degrees": "orbit angle, default 30 ('45deg' or 45)",
        "amount": "pan distance as a fraction of the screen height, default 0.25",
        "area": "for box: two opposite plan corners 'x1,y1; x2,y2' (units ok)",
        "speed": "spin speed in degrees per second, default 20",
        "headless": "without the window it checks the arguments and says what it would do (applied=false)",
        "example": "camera action=orbit direction=left degrees=45"},
    "selection_info": {
        "refs": "optional: describe these instead of the selection, 'Wall:Face3, Box:Edge1, Door' (object:element)",
        "limit": "most items returned, default 20",
        "result": "items: id, kind, level, host wall, size and elements (area, normal, facing north/south/east/west/"
                  "up/down, radius, length, start/end, picked point)",
        "example": "selection_info"},
    "find": {
        "kind": "what to find: walls, doors, windows, openings, rooms, slabs, roofs, levels, stairs, or a FreeCAD type "
                "(box, sketch, Part::Feature), or solid/surface/curve; comma list for several",
        "where": "conditions joined by ';' or 'and': prop op value, ops > < >= <= = != ~ (contains, text); props are "
                 "real properties (Width, Height, Material, IfcType...) or volume (m3), area (m2), length, width, "
                 "height, elevation, kind; thickness = a wall's Width; lengths take units",
        "level": "level label (or part of it): only things on that storey",
        "layer": "layer label: only its members",
        "name": "label filter, part of the label or wildcards (Wall*)",
        "region": "plan rectangle 'x1,y1; x2,y2': objects whose centre lies inside",
        "select": "1 selects the hits in the window",
        "limit": "most labels returned, default 50 (count is always the full number)",
        "example": "find kind=windows level='First floor' where='Width>1.2m'"},
    "set_many": {
        "prop": "property name, any case (Height, Width, Material ...); thickness means a wall's Width",
        "value": "new value, units ok (3.3m, 2400mm, 8ft); enums by name",
        "refs": "labels (comma or JSON list); with filters, only those that also match",
        "kind": "find filter (see find)", "where": "find filter (see find)", "level": "find filter (see find)",
        "layer": "find filter (see find)", "name": "find filter (see find)", "region": "find filter (see find)",
        "result": "one undo step; objects without the property are skipped and listed",
        "example": "set_many prop=Height value=3.3m kind=walls level='Ground floor'"},
    "appearance": {
        "refs": "labels, group words (walls, roofs ...) or all; leave out with style to change the whole view",
        "style": "as_is, points, wireframe, hidden_line, no_shading, shaded, flat_lines (shaded with edges); "
                 "per object only points, wireframe, shaded, flat_lines",
        "transparency": "0 (solid) to 100 (invisible)",
        "line_width": "edge line width in pixels, 0.1-20",
        "point_size": "vertex point size in pixels, 1-30",
        "edges": "true shows edges (flat lines), false hides them (shaded)",
        "face_colors": "one object: 'Face1:red; Face3:#ff8800' (names, #rrggbb or r,g,b)",
        "headless": "checks everything and says what it would set (applied=false)",
        "example": "appearance refs=roofs transparency=70"},
    "place_at": {
        "ref": "the object to place",
        "at": "absolute point 'x,y' or 'x,y,z' (units ok); with x,y only the height stays",
        "onto": "another object: its onto_anchor point is the goal",
        "anchor": "which point of ref lands on the goal: base (its placement origin, default), center, bottom_center, "
                  "top_center, min (lowest corner), max",
        "onto_anchor": "point of onto: center (default), base, bottom_center, top_center, min, max",
        "rotation": "absolute rotation: '90deg' about z, or 'x:30deg' / 'y:15deg'; turns about the anchor",
        "offset": "extra shift 'dx,dy[,dz]' after placing",
        "example": "place_at ref=Table anchor=bottom_center onto=Rug onto_anchor=top_center rotation=90deg"},
    "window_shot": {
        "what": "window (whole FreeCAD window, default), dialog (the open dialog or popup), screen (whole screen, "
                "other apps too; may need Screen Recording permission)",
        "path": "PNG/JPG path to write; default a temp file",
        "result": "path of the picture: Read it to see",
        "example": "window_shot what=dialog"},
    "report_log": {
        "lines": "how many recent lines, default 40 (1-500)",
        "level": "all, error (errors, tracebacks, failures) or warning (warnings and errors)",
        "source": "report (Report view), python (Python console) or both",
        "clear": "1 empties the Report view after reading",
        "result": "lines plus broken = objects in error now with their messages (also headless)",
        "example": "report_log level=error lines=20"},
    "preferences": {
        "action": "list (curated settings with values), get, set",
        "key": "decimals, unit_system, autosave, autosave_minutes, backup_files, backup_count, navigation, grid_show, "
               "grid_always, grid_spacing, grid_every, grid_size, snap_always, snap_range, text_height, wall_width, "
               "wall_height, theme; or a raw 'Group/Path:Name' under BaseApp/Preferences (e.g. 'View:Gradient')",
        "value": "new value: numbers, true/false, lengths with units, navigation styles (blender, cad, gesture, "
                 "inventor, maya, opencascade, openscad, revit, siemens_nx, solidworks, tinkercad, touchpad), unit "
                 "systems (mm, m, us, ft_in, cm ...), theme dark/light/classic",
        "example": "preferences action=set key=navigation value=blender"},
    "macro": {
        "action": "list, run, save, button (toolbar button for a saved macro), remove (moves it to the Trash)",
        "name": "macro name (file name without .FCMacro, or part of it)",
        "code": "with save: the Python to keep; App, Gui and doc are ready inside the macro",
        "from_step": "with save: last or a step number of a working python call from replay_list",
        "button": "with save: 1 also adds a button to the 'AI macros' toolbar",
        "overwrite": "with save: 1 replaces a macro of the same name",
        "example": "macro action=save name='roof vents' from_step=last button=1"},
    "recover_files": {
        "doc": "filter by document label or file (part of it); default all recovery files + the active file's backups",
        "open": "id from the list (R1 recovery, B1 backup) or the file path: opened as a copy, original untouched",
        "limit": "most rows listed, default 20",
        "example": "recover_files open=B1"},
    "recent_files": {
        "open": "a number from the list, part of the file name, or words with today/yesterday (\"yesterday's villa\")",
        "limit": "most files listed, default 10",
        "example": "recent_files open=\"yesterday's villa\""},
    "doc_diff": {
        "a": "older version: a .FCStd/.FCBak path (opened hidden as a copy) or an open document's name/label; leave "
             "out to compare the active model with its saved file",
        "b": "newer version, same forms; default the active document",
        "step": "instead of a/b: recorded step N (replay_list) against now; the model goes there and back by undo/redo",
        "picture": "1 also writes a side-by-side plan PNG (grey same, orange changed, red removed, green added)",
        "limit": "most rows per list, default 30",
        "example": "doc_diff a=~/Documents/villa_v1.FCStd picture=1"},
    "depends": {
        "ref": "the object",
        "direction": "both (default), uses (what it is built from), used_by (what breaks if it is deleted)",
        "depth": "0 = the whole chain (default), 1 = direct links only, N rings",
        "picture": "1 draws the graph (inputs left, users right) as a PNG",
        "example": "depends ref=Sketch direction=used_by"},
    "xref": {
        "action": "link, list, reload (re-read the files), repath (point at another file), bind (copy into this model "
                  "for good), detach (remove the references)",
        "path": "link/repath: the .FCStd file (this model must be saved first)",
        "objects": "link: labels in that file; default all its top-level parts",
        "ref": "reload/repath/bind/detach: a reference label or (part of) its file name; default all references",
        "name": "link: label of the group holding several references",
        "example": "xref action=link path=~/Projects/survey.FCStd"},
    "copy_to_doc": {
        "refs": "labels in the active document (comma or JSON list)",
        "to": "target document: name, label or file name of an open document (doc_list shows them)",
        "deps": "1 (default) copies what they are built from too; 0 copies only the objects",
        "example": "copy_to_doc refs='Chair,Table' to=Library"},
    "doc_info": {
        "project": "project name (document Meta)", "client": "client name (document Meta)",
        "author": "author / drawn by (CreatedBy)", "company": "company or organisation",
        "comment": "free comment", "license": "licence name", "license_url": "licence link",
        "result": "the current values; TechDraw title blocks with matching fields are filled in",
        "example": "doc_info project='Lake villa' client='J. Rao' author='N. Kumar'"},
    "task_panel": {
        "action": "read (title, fields, buttons), accept (OK), cancel, close (force-closes a task panel)",
        "headless": "no panel can be open; accept/cancel say what they would do",
        "example": "task_panel action=cancel"},
    "workbench": {
        "name": "workbench to switch to (BIM, TechDraw, Part Design, Sketcher, Draft, FEM, CAM, Spreadsheet, Assembly, "
                "add-on workbenches); leave out to list",
        "headless": "lists the installed workbench folders and says which it would switch to",
        "example": "workbench name=TechDraw"},
    "addons": {
        "name": "one add-on (part of its folder name)",
        "check": "1 asks each add-on's git remote whether an update exists (network)",
        "install": "an add-on to install: only opens the Addon Manager; the user approves and installs it",
        "example": "addons check=1"},
}
