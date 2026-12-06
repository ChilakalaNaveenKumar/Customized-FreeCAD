"""Observation tools ("eyes"): state, look, analyze. All read-only."""
import math
import os
import re
import tempfile
import time

import FreeCAD

from .. import units
from ..registry import ToolFailed, obj as _obj, tool

M = units.fmt_len
_CONTAINERS = ("Site", "Building", "Level")
_OPENINGS = ("Door", "Window")
_PLURAL = {"walls": "Wall", "doors": "Door", "windows": "Window", "slabs": "Slab", "roofs": "Roof",
           "spaces": "Space", "rooms": "Space", "openings": _OPENINGS, "levels": "Level"}


def _doc():
    d = FreeCAD.ActiveDocument
    if d is None:
        raise ToolFailed("no active document", "call new_doc or open_doc first")
    return d


def _kind(o):
    ifc = getattr(o, "IfcType", None)
    typ = getattr(getattr(o, "Proxy", None), "Type", None)
    if ifc in ("Wall", "Door", "Window", "Slab", "Roof", "Space", "Site", "Building"):
        return ifc
    if ifc == "Building Storey" or typ == "Floor":
        return "Level"
    if typ in ("Site", "Building", "Wall", "Roof", "Space"):
        return typ
    if typ == "Window":
        return "Door" if "door" in (getattr(o, "Preset", "") and str(o.Preset) or o.Label).lower() else "Window"
    if typ == "Pipe" and any(getattr(r, "Name", None) == o.Name for x in o.Document.Objects
                             if getattr(getattr(x, "Proxy", None), "Type", None) == "Stairs"
                             for r in (getattr(x, "RailingLeft", None), getattr(x, "RailingRight", None))):
        return "Railing"
    return ifc if ifc and ifc != "Undefined" else None


def _other_kind(o):
    """Non-BIM geometry the user made (curves, profiles, solids) - only top-level ones, not inputs of others."""
    s = _shape(o)
    if s is None or o.TypeId.startswith(("App::", "Sketcher::")) or any(
            not x.TypeId.startswith("App::") for x in o.InList):
        return None
    if getattr(o, "ViewObject", None) is not None and not o.ViewObject.Visibility:
        return None
    return "Solid" if s.Solids else "Surface" if s.Faces else "Curve" if s.Edges else None


def _bim(d):
    out = []
    for o in d.Objects:
        k = _kind(o)
        if k is None and not getattr(o, "IfcType", None):
            k = _other_kind(o)
        if k:
            out.append((o, k))
    return out


def _shape(o):
    """Shape in model coordinates: an assembly is all its parts; a part inside one is moved by it."""
    if o.TypeId == "App::Part":
        import Part
        kids = [_shape(c) for c in o.Group if getattr(c, "Shape", None) is not None]
        kids = [k for k in kids if k is not None]
        return Part.makeCompound(kids) if kids else None
    s = getattr(o, "Shape", None)
    if s is None or s.isNull():
        return None
    par = o.getParentGeoFeatureGroup() if hasattr(o, "getParentGeoFeatureGroup") else None
    if par is not None and par.TypeId == "App::Part":
        s = s.copy()
        s.Placement = par.Placement.multiply(s.Placement)
    return s


def _val(o, prop):
    p = getattr(o, prop, None)
    return float(p.Value) if p is not None and hasattr(p, "Value") else 0.0


def _dims(o):
    """(length, width, height) in mm; falls back to the bounding box."""
    s = _shape(o)
    bb = s.BoundBox if s else None
    L, W, H = _val(o, "Length"), _val(o, "Width"), _val(o, "Height")
    if bb is not None:
        if not H:
            H = bb.ZLength
        if not L:
            L = max(bb.XLength, bb.YLength)
    return L, W, H


def _hosts(o):
    h = getattr(o, "Hosts", None)
    if h is None:
        h = [getattr(o, "Host", None)]
    return [x for x in h if x is not None]


def _hosted(d, o):
    return [x for x, k in _bim(d) if k in _OPENINGS and o in _hosts(x)]


def _label(o):
    return o.Label


def _persp(av):
    try:
        return "persp" if "Perspective" in av.getCameraType() else "ortho"
    except Exception:
        return "?"


_DIRS = {"top": (0, 0, -1), "bottom": (0, 0, 1), "front": (0, 1, 0), "rear": (0, -1, 0),
         "right": (-1, 0, 0), "left": (1, 0, 0), "iso": (-1, 1, -1), "iso_back": (1, -1, -1)}


def _view_name(v):
    n = math.sqrt(v.x ** 2 + v.y ** 2 + v.z ** 2) or 1
    for name, (x, y, z) in _DIRS.items():
        if (v.x * x + v.y * y + v.z * z) / (n * math.sqrt(x * x + y * y + z * z)) > 0.97:
            return name
    return "free(%.2f,%.2f,%.2f)" % (v.x / n, v.y / n, v.z / n)


def _gui_info():
    out = {}
    if not FreeCAD.GuiUp:
        return out
    import FreeCADGui as G
    try:
        out["workbench"] = G.activeWorkbench().name().replace("Workbench", "")
    except Exception:
        pass
    try:
        sel = ["%s%s" % (s.Object.Label, "." + ".".join(s.SubElementNames[:2]) if s.SubElementNames else "")
               for s in G.Selection.getSelectionEx()]
        if sel:
            out["selection"] = sel[:8] + (["+%d" % (len(sel) - 8)] if len(sel) > 8 else [])
    except Exception:
        pass
    tasks = []
    cmd = getattr(FreeCAD, "activeDraftCommand", None)
    if cmd:
        tasks.append("draft:" + str(getattr(cmd, "featureName", type(cmd).__name__)))
    try:
        if G.Control.activeDialog():
            dlg = G.Control.activeTaskDialog()
            tasks.append("panel:" + (type(dlg).__name__ if dlg is not None else "open"))
    except Exception:
        pass
    if tasks:
        out["task"] = tasks
    try:
        av = G.ActiveDocument.ActiveView
        out["camera"] = "%s %s" % (_view_name(av.getViewDirection()), _persp(av))
    except Exception:
        pass
    return out


def _item(o, k):
    s = _shape(o)
    bb = s.BoundBox if s else None
    if k == "Wall":
        L, W, H = _dims(o)
        out = " outside %s x %s," % (M(bb.XLength), M(bb.YLength)) if bb is not None else ""
        return "%s: %s long (centreline),%s %s thick, %s high" % (_label(o), M(L), out, M(W), M(H))
    if k == "Curve" and s is not None:
        return "%s: %s long, %s" % (_label(o), M(s.Length), "closed" if s.Wires and all(w.isClosed() for w in s.Wires) else "open")
    if k == "Solid" and s is not None:
        return "%s: %s x %s x %s, volume %s" % (_label(o), M(bb.XLength), M(bb.YLength), M(bb.ZLength), units.fmt_volume(s.Volume))
    if k == "Space":
        a = getattr(o, "Area", None)
        return "%s: %s" % (_label(o), units.fmt_area(a.Value) if a is not None else "no area")
    if bb is None:
        return "%s: no shape" % _label(o)
    L, W, H = _dims(o)
    top = M(bb.ZMax)
    if k == "Slab":
        return "%s: %s x %s, %s thick" % (_label(o), M(bb.XLength), M(bb.YLength), M(bb.ZLength))
    return "%s: %s x %s, top z %s" % (_label(o), M(bb.XLength), M(bb.YLength), top)


def _group_items(d, objs):
    """Individual lines per kind (max 8 each); openings aggregated by kind and size."""
    out, agg, seen = [], {}, {}
    for o, k in objs:
        if k in _OPENINGS:
            L, W, H = _dims(o)
            agg[(k, M(W), M(H))] = agg.get((k, M(W), M(H)), 0) + 1
        elif k not in _CONTAINERS:
            seen[k] = seen.get(k, 0) + 1
            if seen[k] <= 8:
                out.append(("%s " % k) + _item(o, k))
    out += ["+%d more %s" % (n - 8, k) for k, n in seen.items() if n > 8]
    for (k, w, h), n in agg.items():
        out.append("%d %s %s w x %s h" % (n, k, w, h))
    return out


def _tree(d):
    bim = _bim(d)
    kinds = dict((o.Name, k) for o, k in bim)

    def children(c):
        kids = [o for o in getattr(c, "Group", []) if o.Name in kinds]
        subs = [o for o in kids if kinds[o.Name] in _CONTAINERS]
        leaf = [(o, kinds[o.Name]) for o in kids if kinds[o.Name] not in _CONTAINERS]
        res = {}
        for s in subs:
            res["%s %s" % (kinds[s.Name], _label(s))] = children(s)
        items = _group_items(d, leaf)
        if not res:
            return items
        if items:
            res["_items"] = items
        return res

    cont = [o for o, k in bim if k in _CONTAINERS]
    inside = set()
    for c in cont:
        for o in getattr(c, "Group", []):
            inside.add(o.Name)
    roots = [c for c in cont if c.Name not in inside]
    free = [(o, k) for o, k in bim if k not in _CONTAINERS and o.Name not in inside]
    tree = {}
    for r in roots:
        tree["%s %s" % (kinds[r.Name], _label(r))] = children(r)
    if free:
        tree["(ungrouped)" if tree else "items"] = _group_items(d, free)
    return tree


def _prop_str(o, p):
    t = o.getTypeIdOfProperty(p)
    v = getattr(o, p)
    if t in ("App::PropertyLength", "App::PropertyDistance"):
        return M(v.Value)
    if t == "App::PropertyAngle":
        return units.fmt_angle(v.Value)
    if t == "App::PropertyArea":
        return units.fmt_area(v.Value)
    if t == "App::PropertyVolume":
        return units.fmt_volume(v.Value)
    return None


def _detail(d, o, k):
    r = {"name": o.Name, "label": o.Label, "type": k}
    props = {}
    for p in o.PropertiesList:
        s = _prop_str(o, p)
        if s is not None and p not in ("Label2",):
            props[p] = s
    r["props"] = props
    pl = o.Placement
    r["placement"] = "pos %s,%s,%s" % (M(pl.Base.x), M(pl.Base.y), M(pl.Base.z))
    if abs(pl.Rotation.Angle) > 1e-6:
        ax = pl.Rotation.Axis
        r["placement"] += "; rot %s about (%.0f,%.0f,%.0f)" % (units.fmt_angle(math.degrees(pl.Rotation.Angle)), ax.x, ax.y, ax.z)
    s = _shape(o)
    if s is not None:
        bb = s.BoundBox
        r["bbox"] = "%s x %s x %s, x %s..%s, y %s..%s, z %s..%s" % (
            M(bb.XLength), M(bb.YLength), M(bb.ZLength), M(bb.XMin), M(bb.XMax), M(bb.YMin), M(bb.YMax), M(bb.ZMin), M(bb.ZMax))
        r["valid"] = bool(s.isValid())
        if s.Volume:
            r["volume"] = units.fmt_volume(s.Volume)
    else:
        r["valid"] = False
        r["note"] = "no shape"
    h = _hosts(o)
    if h:
        r["hosts"] = [x.Label for x in h]
    hd = _hosted(d, o) if k == "Wall" else []
    if hd:
        r["hosted"] = ["%s(%s)" % (x.Label, _kind(x)) for x in hd]
    base = getattr(o, "Base", None)
    if base is not None:
        r["base"] = base.Label
    grp = getattr(o, "Group", None)
    if grp:
        r["children"] = [x.Label for x in grp][:20]
    return r


@tool("state", "What exists and what is going on: doc, units, counts, BIM tree with sizes, workbench, selection, task, camera. detail='full' or ref=X for every property.", mutates=False)
def state(detail="summary", ref=None):
    d = _doc()
    bim = _bim(d)
    if ref is not None:
        o = _obj(ref)
        return {"object": _detail(d, o, _kind(o) or o.TypeId)}
    if detail == "full":
        return {"doc": d.Label, "objects": [_detail(d, o, k) for o, k in bim],
                "other_objects": len(d.Objects) - len(bim)}
    counts = {}
    for o, k in bim:
        counts[k] = counts.get(k, 0) + 1
    us = getattr(d, "UnitSystem", None) or "Standard"
    res = {"doc": d.Label, "units": us.split(" (")[0] if isinstance(us, str) else str(us)}
    res["counts"] = counts
    other = len(d.Objects) - len(bim)
    if other:
        res["counts"]["other"] = other
    res["tree"] = _tree(d)
    try:
        from .core import timeline
        res["timeline"] = timeline(d)
    except Exception:
        pass
    res.update(_gui_info())
    return res


# ---------------------------------------------------------------- look
def _parse_size(size):
    try:
        t = str(size).lower().replace(" ", "")
        if t.isdigit():   # one number is the width; keep the usual 3:2 picture
            return int(t), int(t) * 2 // 3
        w, h = t.split("x")
        return int(w), int(h)
    except Exception:
        raise ValueError("size must look like '800x500'")


def _resolve(d, spec):
    """'roofs', 'Wall001', 'Wall, Roof' or a list -> list of objects."""
    if spec is None:
        return []
    if isinstance(spec, str) and spec.strip().startswith("["):
        import json as _j
        try:
            spec = _j.loads(spec)
        except ValueError:
            pass
    items = spec if isinstance(spec, (list, tuple)) else str(spec).split(",")
    out = []
    bim = _bim(d)
    for t in items:
        t = t.strip() if isinstance(t, str) else t
        key = _PLURAL.get(t.lower()) if isinstance(t, str) else None
        if key:
            ks = key if isinstance(key, tuple) else (key,)
            out += [o for o, k in bim if k in ks]
        else:
            out.append(_obj(t))
    return out


_STYLE_MODE = {"wireframe": "Wireframe", "shaded": "Shaded", "hidden": "Flat Lines"}


def _orient(av, view):
    fn = {"top": "viewTop", "front": "viewFront", "rear": "viewRear", "left": "viewLeft",
          "right": "viewRight", "iso": "viewIsometric", "iso_back": "viewIsometric"}[view]
    getattr(av, fn)()
    if view == "iso_back":
        r = av.getCameraOrientation()
        av.setCameraOrientation(FreeCAD.Rotation(FreeCAD.Vector(0, 0, 1), 180).multiply(r))


def _frame(av, objs, aspect):
    """Aim the current camera orientation at the objects' bounding box (no visibility games)."""
    from pivy import coin
    bb = FreeCAD.BoundBox()
    for o in objs:
        sh = _shape(o)
        if sh is not None:
            bb.add(sh.BoundBox)
    if not bb.isValid():
        return
    c, r = bb.Center, max(bb.DiagonalLength / 2.0, 1.0)
    dv = av.getViewDirection()
    dv.normalize()
    cam = av.getCameraNode()
    if cam.isOfType(coin.SoOrthographicCamera.getClassTypeId()):
        dist = r * 3
        cam.height.setValue(2.2 * r / min(1.0, aspect))
    else:
        ha = cam.heightAngle.getValue()
        dist = r * 1.1 / math.sin(min(ha, 2 * math.atan(math.tan(ha / 2) * aspect)) / 2)
    p = c - dv * dist
    cam.position.setValue(p.x, p.y, p.z)
    cam.nearDistance.setValue(max(dist - 2 * r, 1.0) if not cam.isOfType(coin.SoOrthographicCamera.getClassTypeId()) else dist - 2 * r)
    cam.farDistance.setValue(dist + 2 * r)


VIEW_ALIASES = {"back": "rear", "north": "rear", "south": "front", "east": "right", "west": "left", "plan": "top",
                "iso_front": "iso", "iso_rear": "iso_back", "axo": "iso"}


@tool("look", "Render a PNG of the model without disturbing the user's view. view: current, iso, iso_back, front, "
      "rear (back/north), left (west), right (east), top (plan), bottom; target, section_z (plan cut height: "
      "everything below the cut is hidden), hide ('roofs'), size, style; view=dollhouse (roof/ceilings off, walls cut "
      "at 1.9 m: every room from above) or view=inside room=Kitchen (standing in the room); isolate=1 shows only the "
      "target (a component or one of its parts). GUI only.", mutates=False)
def look(view="current", target=None, section_z=None, hide=None, size="800x500", style="as_is",
         return_path=True, path=None, room=None, isolate=False):
    view = VIEW_ALIASES.get(str(view).strip().lower(), str(view).strip().lower())
    if view.startswith("inside:"):
        view, room = "inside", view.split(":", 1)[1].strip()
    if view in ("dollhouse", "inside"):
        return _look_in(view, room, size, return_path, path)
    if not FreeCAD.GuiUp:
        return {"ok": False, "error": "look needs the FreeCAD GUI (running headless)",
                "hint": "use state/analyze instead, or run inside the GUI app"}
    import FreeCADGui as G
    d = _doc()
    gd = G.ActiveDocument
    av = gd.ActiveView if gd is not None else None
    if av is None or not hasattr(av, "saveImage"):
        return {"ok": False, "error": "no active 3D view", "hint": "open the document's 3D view"}
    if view != "current" and view not in _DIRS:
        return {"ok": False, "error": "unknown view %r" % view,
                "hint": "one of current, " + ", ".join(list(_DIRS) + list(VIEW_ALIASES))}
    if style != "as_is" and style not in _STYLE_MODE:
        return {"ok": False, "error": "unknown style %r" % style, "hint": "as_is, wireframe, hidden, shaded"}
    w, h = _parse_size(size)
    hides = _resolve(d, hide)
    tgts = _resolve(d, target)
    if tgts and str(isolate).lower() in ("1", "true", "yes"):
        keep = set()
        for t in tgts:
            keep.add(t.Name)
            for c in getattr(t, "Group", []) or []:
                keep.add(c.Name)
            par = t.getParentGeoFeatureGroup() if hasattr(t, "getParentGeoFeatureGroup") else None
            if par is not None:  # a part is shown with the rest of its assembly, framed on itself
                keep.add(par.Name)
                keep.update(c.Name for c in par.Group)
        hides = list(hides) + [o for o in d.Objects if o.Name not in keep and o.ViewObject is not None
                               and o.ViewObject.Visibility and o.TypeId != "App::Origin"
                               and o.TypeId != "App::DocumentObjectGroup"  # hiding a folder hides what's in it
                               and not o.TypeId.startswith("App::Line") and not o.TypeId.startswith("App::Plane")]
    z = units.length(section_z) if section_z is not None else None
    if path is None:
        os.makedirs(os.path.join(tempfile.gettempdir(), "aibridge_looks"), exist_ok=True)
        path = os.path.join(tempfile.gettempdir(), "aibridge_looks", "look_%d.png" % int(time.time() * 1000))
    from .. import view3d
    back = view3d.suspend(d)  # an outside picture shows the outside, even while the user looks at the dollhouse
    cam0 = av.getCamera()
    modified0 = gd.Modified  # pictures change visibility/style for a moment; that is not an edit of the model
    anim0 = av.isAnimationEnabled() if hasattr(av, "isAnimationEnabled") else None
    vis0 = {o.Name: o.ViewObject.Visibility for o in d.Objects if o.ViewObject is not None}
    mode0 = {}
    width0 = {}
    clip = None
    sg = None
    try:
        if anim0:
            av.setAnimationEnabled(False)
        if z is not None:
            # plan cut: floors and anything wholly below the cut would cover the cut walls and openings
            hides = list(hides) + [o for o in d.Objects if o.ViewObject is not None and o.ViewObject.Visibility
                                   and _shape(o) is not None and _shape(o).BoundBox.ZMax < z - 1]
        for o in hides:
            o.ViewObject.Visibility = False
        if z is not None:
            # plan cut: hairline walls hide the openings; draw edges heavier for the picture only
            for o in d.Objects:
                vo = o.ViewObject
                if vo is not None and vo.Visibility and hasattr(vo, "LineWidth"):
                    width0[o.Name] = (vo.LineWidth, getattr(vo, "LineColor", None))
                    vo.LineWidth = 3.0
                    if hasattr(vo, "LineColor"):
                        vo.LineColor = (0.1, 0.1, 0.1)
        if view != "current":
            _orient(av, view)
        if tgts:
            _frame(av, tgts, w / float(h))
        elif view != "current":
            av.fitAll()
        if style != "as_is":
            for o in d.Objects:
                vo = o.ViewObject
                if vo is not None and vo.Visibility and hasattr(vo, "DisplayMode"):
                    mode0[o.Name] = vo.DisplayMode
                    try:
                        vo.DisplayMode = _STYLE_MODE[style]
                    except Exception:
                        mode0.pop(o.Name)
        if z is not None:
            from pivy import coin
            sg = av.getSceneGraph()
            clip = coin.SoClipPlane()
            clip.plane.setValue(coin.SbPlane(coin.SbVec3f(0, 0, -1), -z))
            sg.insertChild(clip, 0)
        av.saveImage(path, w, h, "White")
    finally:
        if clip is not None:
            sg.removeChild(clip)
        for n, m in mode0.items():
            try:
                d.getObject(n).ViewObject.DisplayMode = m
            except Exception:
                pass
        for n, (w0, c0) in width0.items():
            try:
                vo = d.getObject(n).ViewObject
                vo.LineWidth = w0
                if c0 is not None:
                    vo.LineColor = c0
            except Exception:
                pass
        for n, v in vis0.items():
            vo = d.getObject(n).ViewObject
            if vo is not None and vo.Visibility != v:
                vo.Visibility = v
        av.setCamera(cam0)
        if anim0:
            av.setAnimationEnabled(True)
        back()
        gd.Modified = modified0
    if not os.path.exists(path) or os.path.getsize(path) == 0:
        return {"ok": False, "error": "image was not written", "hint": "make sure the 3D view is visible"}
    cap = "%s view, %s" % (view, style)
    if tgts:
        cap += ", zoomed to " + ",".join(o.Label for o in tgts[:3])
    if z is not None:
        cap += ", cut at z=" + M(z)
    if hides:
        cap += ", hidden: " + ",".join(o.Label for o in hides[:3]) + ("+%d" % (len(hides) - 3) if len(hides) > 3 else "")
    cap += ", %dx%d px, %s" % (w, h, _persp(av))
    res = {"caption": cap}
    if return_path:
        res["path"] = path
    else:
        import base64
        res["png_b64"] = base64.b64encode(open(path, "rb").read()).decode()
    return res


def _look_in(view, room, size, return_path, path):
    """Interior pictures: the dollhouse cut, or a person's eye view standing in a room."""
    import FreeCADGui as G
    from .. import view3d
    d = _doc()
    gd = G.ActiveDocument
    av = gd.ActiveView if gd is not None else None
    if av is None or not hasattr(av, "saveImage"):
        return {"ok": False, "error": "no active 3D view", "hint": "open the document's 3D view"}
    w, h = _parse_size(size)
    if path is None:
        os.makedirs(os.path.join(tempfile.gettempdir(), "aibridge_looks"), exist_ok=True)
        path = os.path.join(tempfile.gettempdir(), "aibridge_looks", "look_%d.png" % int(time.time() * 1000))
    if view3d.walking():
        raise ToolFailed("the user is walking through the model", "ask them to press Esc first")
    cam0, type0, mod0 = av.getCamera(), av.getCameraType(), gd.Modified
    was = view3d.is_dollhouse(d)
    try:
        if view == "dollhouse":
            view3d.dollhouse(True, d=d, v=av)
            av.viewIsometric()
            av.fitAll()
            cap = "dollhouse view (roof and ceilings off, walls cut at %s)" % M(view3d._state[d.Name]["z"])
        else:
            if was:
                view3d.dollhouse(False, d=d, v=av)  # standing inside, nothing is cut away
            pos, _y, _p = view3d.place_inside(av, d, room)
            cap = "inside %s, eye height, looking across the room" % (room or "the largest room")
        av.saveImage(path, w, h, "Current")
    except ToolFailed:
        raise
    except Exception as e:
        return {"ok": False, "error": "could not render %s: %s" % (view, e)}
    finally:
        if view == "dollhouse" and not was:
            view3d.dollhouse(False, d=d, v=av)
        elif view == "inside" and was:
            view3d.dollhouse(True, d=d, v=av)
        av.setCameraType(type0)
        av.setCamera(cam0)
        gd.Modified = mod0
    res = {"caption": cap + ", %dx%d px" % (w, h)}
    if return_path:
        res["path"] = path
    else:
        import base64
        res["png_b64"] = base64.b64encode(open(path, "rb").read()).decode()
    return res


# ---------------------------------------------------------------- analyze
_RANGES = {  # (kind, dim): (lo, hi) in mm; 10x outside = error
    ("Wall", "H"): (500, 20000), ("Wall", "L"): (100, 200000), ("Wall", "W"): (30, 1500),
    ("Door", "H"): (1500, 3500), ("Door", "W"): (400, 3000),
    ("Window", "H"): (200, 4000), ("Window", "W"): (200, 6000),
    ("Slab", "T"): (50, 1500),
}
_CHECKS = ("geometry", "openings", "rooms", "roof_slab", "units", "stairs")


class _F:
    def __init__(self):
        self.items = []

    def add(self, level, what, where, fix):
        self.items.append({"level": level, "what": what, "where": where, "fix": fix})


def _solid_check(f, d, bim):
    for o, k in bim:
        if k in _CONTAINERS:
            continue
        s = _shape(o)
        if s is None:
            if k != "Space":
                f.add("error", "%s has no shape" % k, o.Label, "recompute; check its Base/profile")
            continue
        if not s.isValid():
            f.add("error", "invalid %s shape" % k, o.Label, "fix the base profile or rebuild the object")
        elif k in ("Wall", "Slab", "Roof") and abs(s.Volume) < 1.0:
            f.add("error", "%s has zero volume" % k, o.Label, "check Height/Width/Length and the base line")


def _axis_ends(wall):
    base = getattr(wall, "Base", None)
    s = getattr(base, "Shape", None)
    if s is None or s.isNull() or not s.Edges:
        return []
    cnt = {}
    for e in s.Edges:
        for v in (e.Vertexes[0], e.Vertexes[-1]):
            key = (round(v.X, 1), round(v.Y, 1), round(v.Z, 1))
            cnt[key] = cnt.get(key, 0) + 1
    return [FreeCAD.Vector(*k) for k, n in cnt.items() if n == 1]


def _check_geometry(f, d, bim):
    import Part
    _solid_check(f, d, bim)
    walls = [o for o, k in bim if k == "Wall" and _shape(o) is not None and _shape(o).isValid()]
    for w in walls:
        for p in _axis_ends(w):
            best = None
            for o in walls:
                if o is w:
                    continue
                dist = Part.Vertex(p).distToShape(o.Shape)[0]
                if best is None or dist < best[0]:
                    best = (dist, o)
            if best and 5.0 < best[0] < 1000.0:
                f.add("warn", "wall end is %s from the nearest wall (gap)" % M(best[0]),
                      "%s end at (%s,%s) / %s" % (w.Label, M(p.x), M(p.y), best[1].Label),
                      "extend the wall end to the neighbour or join them")
    for i, a in enumerate(walls):
        for b in walls[i + 1:]:
            if not a.Shape.BoundBox.intersect(b.Shape.BoundBox):
                continue
            ta, tb = _val(a, "Width") or 200, _val(b, "Width") or 200
            allow = ta * tb * min(_dims(a)[2], _dims(b)[2]) * 1.3
            ia = FreeCAD.BoundBox(a.Shape.BoundBox).intersected(b.Shape.BoundBox)
            if ia.isValid() and ia.XLength * ia.YLength * ia.ZLength <= max(allow, 1e6):
                continue  # the overlap can't exceed what a corner joint allows
            try:
                v = a.Shape.common(b.Shape).Volume
            except Exception:
                continue
            if v > allow and v > 1e6:
                f.add("warn", "walls overlap by %.3f m3 (more than a corner joint)" % (v / 1e9),
                      "%s / %s" % (a.Label, b.Label), "move or shorten one wall, or merge them")


def _edge_of(host, c):
    """Nearest straight axis edge of host to point c: (edge index, p0, unit dir, length, offset)."""
    base = getattr(host, "Base", None)
    s = getattr(base, "Shape", None)
    best = None
    if s is None or s.isNull():
        return None
    for i, e in enumerate(s.Edges):
        p0, p1 = e.Vertexes[0].Point, e.Vertexes[-1].Point
        v = p1 - p0
        L = v.Length
        if L < 1e-6:
            continue
        u = v * (1.0 / L)
        t = (c - p0).dot(u)
        tc = min(max(t, 0), L)
        off = (c - (p0 + u * tc)).Length
        if best is None or off < best[4]:
            best = (i, p0, u, L, off)
    return best


def _subvol(o, host=None):
    """The volume the opening cuts; with host, only through that wall (Arch's own cut), not across a narrow shaft."""
    try:
        sv = o.Proxy.getSubVolume(o, host=host) if host is not None else o.Proxy.getSubVolume(o)
        return sv if sv is not None and not sv.isNull() else None
    except Exception:
        return None


def _check_openings(f, d, bim):
    spans = {}
    levels = sorted({o.Placement.Base.z for o in d.Objects if getattr(o, "IfcType", "") == "Building Storey"})
    for o, k in bim:
        if k not in _OPENINGS:
            continue
        hs = [h for h in _hosts(o) if _shape(h) is not None]
        if not hs:
            f.add("warn", "%s is not hosted in any wall" % k, o.Label, "set its Hosts to the wall it belongs to")
            continue
        host = hs[0]
        sv = _subvol(o, host)
        if sv is None:
            continue
        hb = host.Shape.BoundBox
        sb = sv.BoundBox
        if not hb.intersect(sb):
            f.add("error", "%s lies outside its host wall" % k, "%s -> %s" % (o.Label, host.Label),
                  "move it onto the wall (check Placement)")
            continue
        try:
            rest = host.Shape.common(sv).Volume
        except Exception:
            rest = 0
        # the subvolume runs far past the wall, so compare with the hole the opening should make
        hole = (_val(o, "Width") or _dims(o)[1]) * (_val(o, "Height") or _dims(o)[2]) * (_val(host, "Width") or 200.0)
        if hole > 0 and rest > 0.25 * hole:
            from .edit import _lift_of
            lf = _lift_of(host, quiet=True)
            f.add("error", "%s is hosted but does not cut the wall (wall volume unchanged)" % k,
                  "%s -> %s" % (o.Label, host.Label),
                  ("the lift came apart (parts moved by hand): run lift_edit ref=%s with no changes to rebuild it "
                   "with its doors and voids" % lf.Label) if lf is not None else
                  "recompute the wall; make sure the opening is inside the wall thickness")
        H = hb.ZLength
        z0, z1 = sb.ZMin - hb.ZMin, sb.ZMax - hb.ZMin
        if z1 > H + 1:
            f.add("error", "%s top (%s) is above the wall top (%s)" % (k, M(z1), M(H)),
                  "%s -> %s" % (o.Label, host.Label), "lower the opening or reduce its height")
        if z0 < -1:
            f.add("error", "%s starts %s below the wall base" % (k, M(-z0)), "%s -> %s" % (o.Label, host.Label),
                  "raise the opening to sill 0 or more")
        if k == "Door":
            # a wall can span several storeys (a lift shaft): the sill counts from the floor level below the door
            fl = [z for z in levels if z <= sb.ZMin + 1.0 and z >= hb.ZMin - 1.0]
            sill = sb.ZMin - (max(fl) if fl else hb.ZMin)
            if sill > 100:
                f.add("warn", "door sill is %s above the floor" % M(sill), o.Label, "set the door bottom to 0")
        e = _edge_of(host, _shape(o).BoundBox.Center if _shape(o) else sb.Center)
        if e is None:
            continue
        i, p0, u, L, off = e
        ts = [(v.Point - p0).dot(u) for v in sv.Vertexes]
        t0, t1 = min(ts), max(ts)
        if t0 < -1 or t1 > L + 1:
            f.add("error", "%s extends beyond the wall ends (%s..%s of %s)" % (k, M(t0), M(t1), M(L)),
                  "%s -> %s" % (o.Label, host.Label), "move it inside the wall or lengthen the wall")
        elif min(t0, L - t1) < 100:
            f.add("warn", "%s is only %s from a wall end/corner" % (k, M(min(t0, L - t1))),
                  "%s -> %s" % (o.Label, host.Label), "keep openings at least 100 mm from corners")
        spans.setdefault((host.Name, i), []).append((t0, t1, o.Label, sb.ZMin, sb.ZMax))
    for (hn, _), lst in spans.items():
        lst.sort()
        for j, (a0, a1, an, az0, az1) in enumerate(lst):
            for (b0, b1, bn, bz0, bz1) in lst[j + 1:]:
                if b0 - a1 >= 100:
                    break
                if bz0 >= az1 - 1 or az0 >= bz1 - 1:
                    continue   # one above the other (landing doors on a shaft wall)
                if b0 < a1:
                    f.add("error", "openings overlap", "%s / %s on %s" % (an, bn, d.getObject(hn).Label),
                          "move one of them")
                else:
                    f.add("warn", "openings only %s apart" % M(b0 - a1), "%s / %s on %s" % (
                        an, bn, d.getObject(hn).Label), "keep at least 100 mm between openings")


def _check_lifts(f, d):
    """Lifts made by the lift tool: shaft, car and landing doors still where the lift call put them."""
    import json as _j
    import Draft
    from .. import units as _u
    from .bim import _uncut
    for sh in d.Objects:
        a = getattr(sh, "AIArgs", "") if "AIMade" in sh.PropertiesList else ""
        try:
            a = _j.loads(a) if a else {}
        except ValueError:
            continue
        if a.get("car") is None or sh.Shape.isNull():
            continue
        c = _u.point(a["at"])
        made = [d.getObject(n) for n in _j.loads(sh.AIMade)]
        bad = []
        sc = sh.Shape.BoundBox.Center
        if abs(sc.x - c.x) > 5 or abs(sc.y - c.y) > 5:
            bad.append("shaft is off its centre by %s" % M(((sc.x - c.x) ** 2 + (sc.y - c.y) ** 2) ** 0.5))
        for o in made:
            if o is None or getattr(o, "Shape", None) is None or o.Shape.isNull():
                continue
            if " car" in o.Label and Draft.getType(o) == "Structure":
                cc = o.Shape.BoundBox.Center
                if abs(cc.x - sc.x) > 5 or abs(cc.y - sc.y) > 5:
                    bad.append("car %s is not centred in the shaft" % o.Label)
            if Draft.getType(o) == "Window":
                if sh not in (o.Hosts or []):
                    bad.append("%s lost its shaft" % o.Label)
                elif _uncut(o, sh):
                    bad.append("%s does not cut the shaft" % o.Label)
        gone = [n for n, o in zip(_j.loads(sh.AIMade), made) if o is None]
        if gone:
            bad.append("%d lift part(s) deleted" % len(gone))
        if bad:
            f.add("error", "lift came apart: " + "; ".join(bad[:6]), sh.Label,
                  "run lift_edit ref=%s with no changes: it rebuilds the shaft, car, doors and slab voids from the "
                  "lift call (generic move/python on lift parts breaks it)" % sh.Label)


def _check_rooms(f, d, bim, min_area):
    spaces = [(o, _shape(o)) for o, k in bim if k == "Space"]
    if not spaces:
        return
    doors = [(o, _subvol(o) or _shape(o)) for o, k in bim if k == "Door"]
    for o, s in spaces:
        a = o.Area.Value if hasattr(o, "Area") else (s.Area if s else 0)
        if a < 1:
            f.add("warn", "room has no area", o.Label, "check its boundary objects and recompute")
        elif a < min_area * 1e6:
            f.add("warn", "room is small: %s (min %s)" % (units.fmt_area(a), units.fmt_area(min_area * 1e6)),
                  o.Label, "enlarge it or lower min_room_m2")
    edges = {}
    touched = set()
    for dr, ds in doors:
        if ds is None:
            continue
        near = [o.Name for o, s in spaces if s is not None and ds.distToShape(s)[0] < 150]
        touched.update(near)
        if len(near) >= 2:
            edges.setdefault(near[0], set()).add(near[1])
            edges.setdefault(near[1], set()).add(near[0])
        elif len(near) == 1:
            edges.setdefault("OUT", set()).add(near[0])
            edges.setdefault(near[0], set()).add("OUT")
    for o, s in spaces:
        if o.Name not in touched:
            f.add("warn", "room has no door", o.Label, "add a door in a wall bounding this room")
    if "OUT" not in edges:
        f.add("warn", "no door leads from a room to the outside", "doors", "add an entrance door")
        return
    seen, todo = {"OUT"}, ["OUT"]
    while todo:
        for n in edges.get(todo.pop(), ()):
            if n not in seen:
                seen.add(n)
                todo.append(n)
    for o, s in spaces:
        if o.Name in touched and o.Name not in seen:
            f.add("error", "room is unreachable (no door path from outside)", o.Label, "add a door linking it to a reachable room")


def _houses(walls):
    """Walls grouped into connected houses (footprints touching within 5 mm): list of [(obj, shape)]."""
    n = len(walls)
    parent = list(range(n))

    def root(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    for i in range(n):
        bi = FreeCAD.BoundBox(walls[i][1].BoundBox)
        bi.enlarge(5.0)
        for j in range(i + 1, n):
            if root(i) == root(j) or not bi.intersect(walls[j][1].BoundBox):
                continue
            try:
                touch = walls[i][1].distToShape(walls[j][1])[0] < 5.0
            except Exception:
                touch = True
            if touch:
                parent[root(j)] = root(i)
    out = {}
    for i in range(n):
        out.setdefault(root(i), []).append(walls[i])
    return list(out.values())


def _bbox(shapes):
    b = FreeCAD.BoundBox()
    for s in shapes:
        b.add(s.BoundBox)
    return b


def _plan_overlap(a, b):
    return max(0.0, min(a.XMax, b.XMax) - max(a.XMin, b.XMin)) * max(0.0, min(a.YMax, b.YMax) - max(a.YMin, b.YMin))


def _house_of(b, boxes):
    """Index of the house box this roof/slab box covers most (nearest centre when none overlap)."""
    best = max(range(len(boxes)), key=lambda i: _plan_overlap(b, boxes[i]))
    if _plan_overlap(b, boxes[best]) > 0:
        return best
    return min(range(len(boxes)), key=lambda i: (boxes[i].Center - b.Center).Length)


def _check_roof_slab(f, d, bim):
    walls = [(o, _shape(o)) for o, k in bim if k == "Wall" and _shape(o) is not None]
    if not walls:
        return
    houses = _houses(walls)
    boxes = [_bbox(s for _, s in h) for h in houses]
    tol = 10.0
    for o, k in bim:
        s = _shape(o) if k == "Roof" else None
        if s is None:
            continue
        b = s.BoundBox
        ub = boxes[_house_of(b, boxes)]
        short = [n for n, v in (("-X", b.XMin - ub.XMin), ("+X", ub.XMax - b.XMax),
                                ("-Y", b.YMin - ub.YMin), ("+Y", ub.YMax - b.YMax)) if v > tol]
        if short:
            f.add("warn", "roof does not cover the walls on side(s) %s" % ", ".join(short), o.Label,
                  "enlarge the roof outline beyond the wall footprint")
        if b.ZMin > ub.ZMax + 50:
            f.add("warn", "roof floats %s above the walls" % M(b.ZMin - ub.ZMax), o.Label, "lower the roof to the wall top")
        if b.ZMax < ub.ZMax - 1:
            f.add("error", "roof is below the wall tops", o.Label, "raise the roof")
    slabs = [_shape(o).BoundBox for o, k in bim if k == "Slab" and _shape(o) is not None]
    if not slabs:
        return
    mine = {}
    for b in slabs:
        mine.setdefault(_house_of(b, boxes), []).append(b)
    for i, h in enumerate(houses):
        sb = FreeCAD.BoundBox()
        for b in mine.get(i) or slabs:
            sb.add(b)
        for o, s in h:
            b = s.BoundBox
            over = [(n, -v) for n, v in (("-X", b.XMin - sb.XMin), ("+X", sb.XMax - b.XMax),
                                         ("-Y", b.YMin - sb.YMin), ("+Y", sb.YMax - b.YMax)) if v < -tol]
            if over:
                big = max(v for n, v in over)
                lvl = "warn" if big > (_val(o, "Width") or 200) else "info"
                f.add(lvl, "wall extends %s past the slab edge on side(s) %s" % (M(big), ", ".join(n for n, v in over)),
                      o.Label, "enlarge the slab to the wall outer face" if lvl == "info" else "enlarge the slab or move the wall")


def _check_stairs(f, d, bim):
    from .bim import RISER_MAX, stair_warnings
    for o in d.Objects:
        if getattr(getattr(o, "Proxy", None), "Type", None) != "Stairs" or not getattr(o, "NumberOfSteps", 0):
            continue
        h = _val(o, "Height")
        riser, tread = h / o.NumberOfSteps, _val(o, "TreadDepth")
        if riser > RISER_MAX:
            f.add("error", "stair riser %s is too steep (over %s)" % (M(riser), M(RISER_MAX)), o.Label,
                  "use more steps: about %d for %s" % (max(2, round(h / 175.0)), M(h)))
        for w in stair_warnings(riser, tread, h):
            if riser > RISER_MAX and w.startswith("riser"):
                continue
            f.add("warn", "stair " + w.split(";")[0], o.Label, (w.split("; ")[1:] or ["keep risers 100-200 mm, treads 230-350 mm"])[0])


def _check_units(f, d, bim):
    for o, k in bim:
        if k not in ("Wall", "Door", "Window", "Slab"):
            continue
        L, W, H = _dims(o)
        dims = {"Wall": {"H": H, "L": L, "W": W}, "Door": {"H": H, "W": W},
                "Window": {"H": H, "W": W}, "Slab": {"T": _val(o, "Height") or _dims(o)[2]}}[k]
        for dim, v in dims.items():
            lo, hi = _RANGES[(k, dim)]
            if v <= 0 or lo <= v <= hi:
                continue
            lvl = "error" if (v < lo / 10 or v > hi * 10) else "warn"
            name = {"H": "height", "L": "length", "W": "width", "T": "thickness"}[dim]
            guess = ""
            for mult, u in ((1000, "mm value read as m"), (0.001, "m value read as mm")):
                if lo <= v * mult <= hi:
                    guess = " (maybe %s)" % M(v * mult)
            f.add(lvl, "%s %s %s looks like a unit mistake%s" % (k.lower(), name, M(v), guess),
                  o.Label, "set it with explicit units, e.g. '3m' or '3000mm'")
    ub = FreeCAD.BoundBox()
    for o, k in bim:
        s = _shape(o)
        if s is not None:
            ub.add(s.BoundBox)
    if ub.isValid():
        span = max(ub.XLength, ub.YLength, ub.ZLength)
        if 0 < span < 100 or span > 1e6:
            f.add("warn", "whole model spans only/over %s" % M(span), "document", "check the document unit system and input units")
    us = getattr(d, "UnitSystem", None)
    if isinstance(us, str) and not us.startswith("Standard") and not us.startswith("Building Euro"):
        f.add("info", "document unit system is %r; values are stored in mm" % us.split(" (")[0], "document",
              "pass explicit units in tool args")


@tool("analyze", "Check the model: geometry, openings, rooms, roof/slab, units, stairs. Returns findings {level,what,where,fix}.", mutates=False)
def analyze(checks="all", ref=None, min_room_m2=6.0):
    d = _doc()
    bim = _bim(d)
    want = _CHECKS if checks in ("all", None) else tuple(
        {"roof": "roof_slab", "slab": "roof_slab", "roof/slab": "roof_slab"}.get(c, c)
        for c in (x.strip() for x in (checks if isinstance(checks, (list, tuple)) else str(checks).split(","))) if c)
    bad = [c for c in want if c not in _CHECKS]
    if bad:
        return {"ok": False, "error": "unknown check %s" % bad, "hint": "use " + ", ".join(_CHECKS)}
    f = _F()
    fns = {"geometry": lambda: _check_geometry(f, d, bim), "openings": lambda: (_check_openings(f, d, bim), _check_lifts(f, d)),
           "rooms": lambda: _check_rooms(f, d, bim, float(min_room_m2)),
           "roof_slab": lambda: _check_roof_slab(f, d, bim), "units": lambda: _check_units(f, d, bim),
           "stairs": lambda: _check_stairs(f, d, bim)}
    for c in want:
        fns[c]()
    items = f.items
    if ref is not None:
        r = re.compile(r"(?<![\w-])%s(?![\w-])" % re.escape(_obj(ref).Label))
        items = [x for x in items if r.search(x["where"])]
    order = {"error": 0, "warn": 1, "info": 2}
    items.sort(key=lambda x: order[x["level"]])
    n = dict((l, sum(1 for x in items if x["level"] == l)) for l in order)
    line = "%d errors, %d warnings" % (n["error"], n["warn"]) + (", %d info" % n["info"] if n["info"] else "")
    res = {"summary": line, "findings": items[:60]}
    if len(items) > 60:
        res["truncated"] = len(items) - 60
    return res
