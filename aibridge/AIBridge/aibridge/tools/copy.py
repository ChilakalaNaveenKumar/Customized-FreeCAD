"""copy / array: our own verified deep copy (geometry, hosted openings, properties, colours, level membership)."""
import re

import Draft
import FreeCAD
from FreeCAD import Vector

from .. import units
from ..registry import ToolFailed, doc as _doc, obj as _obj, tool
from .bim import _guard, overlapping_opening

fl = units.fmt_len
VIEW_PROPS = ("ShapeColor", "LineColor", "PointColor", "Transparency", "LineWidth", "PointSize",
              "DiffuseColor", "ShapeAppearance", "DisplayMode")
SIMPLE = ("App::PropertyLength", "App::PropertyDistance", "App::PropertyFloat", "App::PropertyInteger",
          "App::PropertyString", "App::PropertyBool", "App::PropertyEnumeration", "App::PropertyAngle",
          "App::PropertyArea", "App::PropertyVolume", "App::PropertyFloatList", "App::PropertyQuantity",
          "App::PropertyPercent", "App::PropertyPrecision")
SKIP_PROPS = {"Label", "Label2", "Placement", "Proxy", "ExpressionEngine", "Visibility"}


def _fail(msg, hint=None):
    raise ToolFailed(msg, hint)


def _stem(label):
    return re.sub(r"\d+$", "", label)


def _resolve(refs):
    d = _doc()
    if isinstance(refs, str):
        refs = [refs] if d.getObjectsByLabel(refs) or d.getObject(refs) else [r.strip() for r in refs.split(",") if r.strip()]
    if not refs:
        _fail("give refs: a label or a list of labels", "e.g. refs=['Wall'] or refs='Wall,Window'")
    out = []
    for r in refs:
        o = _obj(r)
        if getattr(o, "IfcType", "") in ("Building Storey", "Building", "Site") or o.isDerivedFrom("App::DocumentObjectGroup"):
            _fail("%s is a container; copy its contents" % o.Label, "pass the walls, slabs... inside it")
        if o not in out:
            out.append(o)
    return out


def _openings(wall):
    return [o for o in wall.InList if Draft.getType(o) == "Window" and wall in (o.Hosts or [])]


def _vec(v, name):
    if isinstance(v, str):
        n = len([p for p in v.split(",") if p.strip()])
    elif isinstance(v, (list, tuple)):
        n = len(v)
    else:
        n = 3
    return units.point(v), n


def _union(objs):
    bb = FreeCAD.BoundBox()
    for o in objs:
        if hasattr(o, "Shape") and not o.Shape.isNull():
            bb.add(o.Shape.BoundBox)
    return bb


def _groups(o):
    return [g for g in o.InList if hasattr(g, "Group") and o in g.Group and not hasattr(g, "Hosts")]


def _copy_group(objs):
    """Copy objs (+hosted openings of walls) together so Hosts links map to the copies. Returns [(orig, copy)]."""
    d = objs[0].Document
    extra = []
    for o in objs:
        if Draft.getType(o) == "Wall":
            extra += [w for w in _openings(o) if w not in objs and w not in extra]
    everyone = objs + extra
    loose = [o for o in everyone if Draft.getType(o) == "Window" and not any(h in everyone for h in (o.Hosts or []))]
    joint = [o for o in everyone if o not in loose]
    pairs = []
    before = {o.Name for o in d.Objects}
    if joint:
        res = d.copyObject(joint, True, True)
        new = [o for o in res if o.Name not in before]
        used = set()
        for o in joint:
            hit = next((c for c in new if c.Name not in used and c.TypeId == o.TypeId
                        and Draft.getType(c) == Draft.getType(o) and _stem(c.Label) == _stem(o.Label)), None)
            if hit is None:
                _fail("could not match the copy of %s" % o.Label)
            used.add(hit.Name)
            pairs.append((o, hit))
    for o in loose:
        base = o.Base
        nb = d.copyObject(base, True) if base is not None else None
        c = d.copyObject(o, False)
        if nb is not None:
            c.Base = nb
        pairs.append((o, c))
    for o, c in pairs:
        for g in _groups(o):
            g.Group = g.Group + [c]
        _copy_view(o, c)
    from . import assets
    assets.share(d)   # a copied person or library model shows the stored meshes, not its own copy of them
    return pairs, len(extra)


def _copy_view(o, c):
    vo, vc = getattr(o, "ViewObject", None), getattr(c, "ViewObject", None)
    if vo is None or vc is None:
        return
    for p in VIEW_PROPS:
        if hasattr(vo, p) and hasattr(vc, p):
            try:
                setattr(vc, p, getattr(vo, p))
            except Exception:
                pass


def _shape_ok(o):
    return hasattr(o, "Shape") and not o.Shape.isNull()


def _translate(c, v, new_names, moved):
    """Move copy c by v; the move is confirmed by measuring its bounding box, else the other method is tried."""
    d = c.Document
    if not _shape_ok(c):
        c.Placement = FreeCAD.Placement(c.Placement.Base + v, c.Placement.Rotation)
        return
    b0 = FreeCAD.BoundBox(c.Shape.BoundBox)
    base = getattr(c, "Base", None)
    can_base = base is not None and hasattr(base, "Placement") and base.Name in new_names
    order = ["self", "base"] if Draft.getType(c) == "Window" else ["base", "self"]
    for how in order:
        if how == "base" and not can_base:
            continue
        tgt = base if how == "base" else c
        old = FreeCAD.Placement(tgt.Placement)
        fresh = not (how == "base" and base.Name in moved)
        if fresh:
            tgt.Placement = FreeCAD.Placement(old.Base + v, old.Rotation)
        d.recompute()
        b1 = c.Shape.BoundBox
        if (b1.Center - b0.Center - v).Length < 0.01:
            if how == "base":
                moved.add(base.Name)
            return
        if fresh:
            tgt.Placement = old
            d.recompute()
    _fail("could not move the copy of %s" % c.Label)


def _prop_diffs(o, c):
    out = []
    derived = {e[0] for e in o.ExpressionEngine}
    for p in o.PropertiesList:
        if p in SKIP_PROPS or p in derived or o.getTypeIdOfProperty(p) not in SIMPLE or p not in c.PropertiesList:
            continue
        if "ReadOnly" in o.getEditorMode(p) or "Output" in o.getEditorMode(p):
            continue
        a, b = getattr(o, p), getattr(c, p)
        a = getattr(a, "Value", a)
        b = getattr(b, "Value", b)
        try:
            same = abs(a - b) <= 1e-6 * max(1.0, abs(a)) if isinstance(a, (int, float)) and isinstance(b, (int, float)) else a == b
        except Exception:
            same = True
        if not same:
            out.append("%s %r!=%r" % (p, a, b))
    return out


def _color_diffs(o, c):
    vo, vc = getattr(o, "ViewObject", None), getattr(c, "ViewObject", None)
    if vo is None or vc is None:
        return [], False
    out = []
    for p in VIEW_PROPS:
        if hasattr(vo, p) and hasattr(vc, p) and getattr(vo, p) != getattr(vc, p):
            out.append(p)
    return out, True


def _measure(o):
    sh = o.Shape
    if sh.Solids:
        return "volume", sh.Volume
    if sh.Faces:
        return "area", sh.Area
    return "length", sh.Length


def _verify(pairs, v):
    """Compare each copy with its original; returns (problems, details)."""
    problems, colors_seen = [], False
    for o, c in pairs:
        if not _shape_ok(o):
            continue
        if not _shape_ok(c):
            problems.append("%s: copy has no shape" % c.Label)
            continue
        kind, a = _measure(o)
        _, b = _measure(c)
        if abs(a - b) > 1e-3 * max(abs(a), 1e-9) + 1e-6:
            problems.append("%s: %s %.4g vs original %.4g" % (c.Label, kind, b, a))
        bo, bc = o.Shape.BoundBox, c.Shape.BoundBox
        for ax in ("XLength", "YLength", "ZLength"):
            x, y = getattr(bo, ax), getattr(bc, ax)
            if abs(x - y) > max(0.01, 1e-3 * x):
                problems.append("%s: %s %s vs %s" % (c.Label, ax, fl(y), fl(x)))
        if (bc.Center - bo.Center - v).Length > 0.05:
            problems.append("%s: not offset by the requested distance" % c.Label)
        if Draft.getType(o) == "Wall" and len(_openings(o)) != len(_openings(c)):
            problems.append("%s: %d openings vs %d in original" % (c.Label, len(_openings(c)), len(_openings(o))))
        problems += ["%s: %s" % (c.Label, x) for x in _prop_diffs(o, c)]
        cd, seen = _color_diffs(o, c)
        colors_seen = colors_seen or seen
        problems += ["%s: colour %s differs" % (c.Label, x) for x in cd]
        if getattr(o, "Material", None) is not None and getattr(c, "Material", None) is None:
            problems.append("%s: material lost" % c.Label)
    return problems, colors_seen


def _overlaps(pairs, how):
    """Refuse a copied door/window that lands on another opening in the same wall."""
    for o, c in pairs:
        if Draft.getType(c) != "Window":
            continue
        hit = overlapping_opening(c)
        if hit:
            other, wall, span = hit
            _fail("the copy of %s would overlap %s in wall %s (openings may not overlap)" % (o.Label, other, wall),
                  "give a larger %s: at least %s along the wall (the opening is %s wide), plus the gap you want" % (
                      how, fl(span), fl(span)))


def _one_copy(objs, v, how="offset"):
    d = objs[0].Document
    before = {o.Name for o in d.Objects}
    pairs, nextra = _copy_group(objs)
    d.recompute()
    new_names = {o.Name for o in d.Objects} - before
    moved = set()
    for o, c in pairs:
        _translate(c, v, new_names, moved)
    own = {c.Name for _o, c in pairs}
    for _o, c in pairs:   # copied voids/additions (a slab's lift void) travel with their copy
        for x in (getattr(c, "Subtractions", None) or []) + (getattr(c, "Additions", None) or []):
            if x.Name in new_names and x.Name not in moved and x.Name not in own and hasattr(x, "Placement"):
                x.Placement = FreeCAD.Placement(x.Placement.Base + v, x.Placement.Rotation)
                moved.add(x.Name)
    d.recompute()
    problems, colors_seen = _verify(pairs, v)
    if problems:
        _fail("copy does not match the original: " + "; ".join(problems[:6]), "report this; the copy was undone")
    _overlaps(pairs, how)
    return pairs, nextra, colors_seen


def _describe(pairs, objs, nextra, colors_seen, v):
    main = [(o, c) for o, c in pairs if o in objs]
    first = next(((k, a) for k, a in (_measure(o) for o, _ in main if _shape_ok(o))), None)
    size = ""
    if first:
        size = "%s %.2f %s identical" % (first[0], first[1] / (1e9 if first[0] == "volume" else 1e6 if first[0] == "area" else 1e3),
                                         {"volume": "m3", "area": "m2", "length": "m"}[first[0]])
    return "%s by (%s, %s, %s); %s%s; colors %s" % (
        ", ".join(c.Label for _, c in main), fl(v.x), fl(v.y), fl(v.z), size,
        (", %d hosted opening%s copied" % (nextra, "" if nextra == 1 else "s")) if nextra else "",
        "identical" if colors_seen else "n/a (no GUI)")


@tool("copy", "Verified deep copy of objects (walls with their windows/doors, slabs...) by offset or to a point")
def copy(refs, offset=None, to=None):
    d = _doc()
    objs = _resolve(refs)
    if (offset is None) == (to is None):
        _fail("give exactly one of offset='x,y,z' or to='x,y'", "to moves the lower-left corner of the selection there")
    if offset is not None:
        v = units.point(offset)
    else:
        p, n = _vec(to, "to")
        bb = _union(objs)
        v = Vector(p.x - bb.XMin, p.y - bb.YMin, (p.z - bb.ZMin) if n >= 3 else 0.0)
    if v.Length < 1e-6:
        _fail("offset is zero; the copy would sit on the original", "use e.g. offset='5m,0'")
    with _guard(d):
        pairs, nextra, colors_seen = _one_copy(objs, v)
        moved = _restorey(pairs)
    ids = [c.Label for o, c in pairs if o in objs]
    summ = "Copied " + _describe(pairs, objs, nextra, colors_seen, v)
    if moved:
        summ += "; put on the storey they now sit on: " + ", ".join(moved[:6])
    return {"id": ids[0], "ids": ids, "summary": summ, "openings_copied": nextra}


def _restorey(pairs):
    """A copy that lands on another storey's elevation joins that storey instead of the original's."""
    from . import storey
    S = storey._storeys(pairs[0][0].Document) if pairs else []
    out = []
    for o, c in pairs if len(S) > 1 else []:
        ps = storey._parent_storeys(o)
        sh = storey._shape(c)
        if not ps or sh is None:
            continue
        h = storey._home(S, storey._zref(c, sh))
        if h is not ps[0]:
            storey._put(c, h)
            out.append("%s on %s" % (c.Label, h.Label))
    return out


@tool("array", "Rectangular array of verified copies: rows along +y (dy), cols along +x (dx); original is row0/col0")
def array(refs, rows=1, cols=1, dx="0", dy="0"):
    d = _doc()
    objs = _resolve(refs)
    rows, cols = int(rows), int(cols)
    sx, sy = units.length(dx), units.length(dy)
    if rows < 1 or cols < 1 or rows * cols < 2:
        _fail("rows and cols must be at least 1 and make 2+ cells")
    if rows * cols > 100:
        _fail("array too large (%d cells)" % (rows * cols), "100 cells maximum")
    if (cols > 1 and abs(sx) < 1e-6) or (rows > 1 and abs(sy) < 1e-6):
        _fail("spacing is zero for a direction with several cells", "give dx and dy, e.g. dx='5m', dy='4m'")
    ids, nopen, colors_seen = [], 0, False
    with _guard(d):
        for r in range(rows):
            for c in range(cols):
                if r == 0 and c == 0:
                    continue
                v = Vector(c * sx, r * sy, 0.0)
                pairs, nextra, cs = _one_copy(objs, v, "spacing (dx/dy)")
                ids += [x.Label for o, x in pairs if o in objs]
                nopen += nextra
                colors_seen = colors_seen or cs
    n = rows * cols - 1
    shown = ids if len(ids) <= 8 else ids[:4] + ["..."] + ids[-3:]
    return {"id": ids[0], "ids": shown, "summary": "Array %d x %d: %d copies, spacing %s x %s, every copy verified identical%s" % (
        rows, cols, n, fl(sx), fl(sy), (" (%d hosted openings copied)" % nopen) if nopen else ""),
        "copies": n}
