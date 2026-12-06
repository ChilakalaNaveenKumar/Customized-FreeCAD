"""2D floor planning: plan_room, plan_dimension, plan_text, plan_summary, show, hide, walls_from_plan."""
import math

import Draft
import FreeCAD
import Part
from FreeCAD import Vector

from .. import units
from ..registry import ToolFailed, doc as _doc, obj as _obj, tool
from .bim import _ccw, _guard, _label, _level, _make_wall, _points
from .geom import _distinct, _self_x

fl = units.fmt_len
GROUP = "Floor plan"
EPS = 1.0      # mm: points closer than this are the same point
SNAP = 10.0    # mm: new corners this close to another room's corner/edge snap onto it
OVERLAP = 2.0  # mm: rooms may overlap by less than this (drawing noise)


def _fail(msg, hint=None):
    raise ToolFailed(msg, hint)


def _imp():
    return units._IMP[0]


def _sq(mm2, label=False):
    if _imp():
        ft2 = mm2 / 92903.04
        return ("%.0f sq ft" if ft2 >= 100 else "%.1f sq ft") % ft2
    return "%.1f %s" % (mm2 / 1e6, "m\u00b2" if label else "m2")  # summaries stay ASCII like the other tools


def _group(d, create=True):
    g = next((o for o in d.getObjectsByLabel(GROUP) if o.TypeId == "App::DocumentObjectGroup"), None)
    if g is None and create:
        g = d.addObject("App::DocumentObjectGroup", "FloorPlan")
        g.Label = GROUP
    return g


def _style(o, size):
    """Readable annotation: the doc's annotation style when it has one, else text sized to the plan."""
    from .sheetpage import remember
    remember(o, size=size, just="Center" if Draft.getType(o) == "Text" else None)   # remembered for TechDraw pages
    vo = getattr(o, "ViewObject", None)
    if vo is None:
        return
    styles = [k[len("Draft_Style_"):] for k in o.Document.Meta if k.startswith("Draft_Style_")]
    try:
        if styles and "AnnotationStyle" in vo.PropertiesList:
            vo.AnnotationStyle = styles[0]
            return
        vo.FontSize = size
        if "ScaleMultiplier" in vo.PropertiesList:
            vo.ScaleMultiplier = 1.0  # size is already in model units; a 1:50 preset would make it 50x the plan
        if "ArrowSize" in vo.PropertiesList:
            vo.ArrowSize = size / 3.0
        if "Justification" in vo.PropertiesList and Draft.getType(o) == "Text":
            vo.Justification = "Center"
    except Exception:
        pass


def _font(d, size=None):
    """Text height: given, else sized to the drawing - a house plan gets 150-300 mm text, a drone part 1-3 mm."""
    if size is not None:
        return units.length(size)
    xs = [p for _, pts in _rooms(d) for p in pts]
    if xs:
        span = max(max(p.x for p in xs) - min(p.x for p in xs), max(p.y for p in xs) - min(p.y for p in xs))
        return min(max(span / 40.0, 150.0), 300.0)
    bb = FreeCAD.BoundBox()
    for o in d.Objects:
        sh = getattr(o, "Shape", None)
        if sh is None or sh.isNull() or Draft.getType(o) in ("Text", "Dimension", "LinearDimension", "Label"):
            continue
        if "AIPart" in o.PropertiesList:
            continue
        try:
            bb.add(sh.BoundBox if not o.InList or o.TypeId != "Part::Feature" else sh.BoundBox)
        except Exception:
            pass
    span = max(bb.XLength, bb.YLength) if bb.isValid() else 6000.0
    return min(max(span / 45.0, 0.8), 300.0)


ALL = object()   # _rooms level filter: every room on every level


def _room_level(o):
    """Internal name of the level a plan room was drawn on ('' = no level)."""
    return getattr(o, "PlanLevel", "") or ""


def _rooms(d, skip=None, level=ALL):
    """[(wire object, CCW points in plan coords)] for every plan room (level: only rooms on that level name)."""
    out = []
    for o in d.Objects:
        if o is skip or "PlanRoom" not in o.PropertiesList or not hasattr(o, "Points"):
            continue
        if level is not ALL and _room_level(o) != level:
            continue
        pts = [o.Placement.multVec(p) for p in o.Points]
        out.append((o, _ccw([Vector(p.x, p.y, 0) for p in pts])))
    return out


def _face(pts):
    return Part.Face(Part.makePolygon(pts + [pts[0]]))


def _seg_proj(p, a, b):
    ab = b - a
    t = max(0.0, min(1.0, (p - a).dot(ab) / ab.dot(ab)))
    return a + ab * t


def _snap(pts, others):
    corners = [q for _, ps in others for q in ps]
    edges = [(ps[i], ps[(i + 1) % len(ps)]) for _, ps in others for i in range(len(ps))]
    out, n = [], 0
    for p in pts:
        c = min(corners, key=lambda q: (q - p).Length, default=None)
        if c is not None and EPS < (c - p).Length <= SNAP:
            p, n = Vector(c), n + 1
        elif c is None or (c - p).Length > SNAP:
            for a, b in edges:
                q = _seg_proj(p, a, b)
                if EPS < (q - p).Length <= SNAP:
                    p, n = q, n + 1
                    break
        out.append(p)
    return out, n


def _inside(p, pts):
    c = False
    for i in range(len(pts)):
        a, b = pts[i], pts[(i + 1) % len(pts)]
        if (a.y > p.y) != (b.y > p.y) and p.x < a.x + (p.y - a.y) * (b.x - a.x) / (b.y - a.y):
            c = not c
    return c


def _label_point(f, pts):
    c = f.CenterOfMass
    if _inside(c, pts):
        return Vector(c.x, c.y, 0)
    xs = []  # concave room: middle of the widest horizontal chord through the centroid height
    for i in range(len(pts)):
        a, b = pts[i], pts[(i + 1) % len(pts)]
        if (a.y > c.y) != (b.y > c.y):
            xs.append(a.x + (c.y - a.y) * (b.x - a.x) / (b.y - a.y))
    xs.sort()
    pairs = [(xs[i], xs[i + 1]) for i in range(0, len(xs) - 1, 2)]
    a, b = max(pairs, key=lambda q: q[1] - q[0]) if pairs else (c.x, c.x)
    return Vector((a + b) / 2.0, c.y, 0)


def _text_box(t, at):
    """XY box a centred room label covers when its anchor sits at `at` (first baseline there, lines go down)."""
    lines = [str(x) for x in (getattr(t, "Text", None) or [""])]
    vo = getattr(t, "ViewObject", None)
    size = None
    if vo is not None and "FontSize" in vo.PropertiesList:
        size = getattr(vo.FontSize, "Value", vo.FontSize)
    if not size:
        from .sheetpage import _MEM
        size = float(_MEM.get((t.Document.Name, t.Name), {}).get("size") or 200.0)
    w = max(len(x) for x in lines) * size * 0.7
    lh = size * 1.5
    return (at.x - w / 2.0, at.y - lh * (len(lines) - 1) - size * 0.4, at.x + w / 2.0, at.y + size * 1.4)


def _obstacles(d, room, pts):
    """XY boxes of furniture (plan symbols and 3D pieces) standing in this room."""
    import Part as _P
    out = []
    z = room.Shape.BoundBox.ZMin if not room.Shape.isNull() else 0.0
    for o in d.Objects:
        if "AIPlanFurniture" not in o.PropertiesList and not (o.TypeId == "App::Part" and "AIKind" in o.PropertiesList):
            continue
        try:
            bb = (o.Shape if "AIPlanFurniture" in o.PropertiesList else _P.getShape(o)).BoundBox
        except Exception:
            continue
        if not bb.isValid() or abs(bb.ZMin - z) > 2500:
            continue   # another floor
        if _inside(Vector(bb.Center.x, bb.Center.y, 0), pts):
            out.append((bb.XMin, bb.YMin, bb.XMax, bb.YMax))
    return out


def _overlap(a, b):
    dx = min(a[2], b[2]) - max(a[0], b[0])
    dy = min(a[3], b[3]) - max(a[1], b[1])
    return dx * dy if dx > 0 and dy > 0 else 0.0


def fit_label(d, room):
    """Put a room's name/size/area where it reads: inside the room, off the furniture, as near the middle as that
    allows (the middle is where furniture goes too, so the name was printed over the sofa)."""
    t = d.getObject(getattr(room, "PlanLabel", "") or "")
    if t is None or room.Shape.isNull() or not room.Shape.Wires:
        return False
    pts = [v.Point for v in room.Shape.Wires[0].OrderedVertexes]
    f = room.Shape.Faces[0] if room.Shape.Faces else None
    if f is None:
        return False
    gap = (_text_box(t, Vector())[3] - _text_box(t, Vector())[1]) / max(1, len(getattr(t, "Text", None) or [1])) * 0.6
    obs = [(a - gap, b - gap, c + gap, e + gap) for a, b, c, e in _obstacles(d, room, pts)]   # breathing room
    bb = room.Shape.BoundBox
    mid = _label_point(f, pts)
    z = t.Placement.Base.z
    pad = min(bb.XLength, bb.YLength) * 0.04
    best = None
    n = 9
    cands = [mid] + [Vector(bb.XMin + bb.XLength * (i + 0.5) / n, bb.YMin + bb.YLength * (j + 0.5) / n, 0)
                     for i in range(n) for j in range(n)]
    for p in cands:
        box = _text_box(t, p)
        corners = [Vector(box[0] - pad, box[1] - pad, 0), Vector(box[2] + pad, box[1] - pad, 0),
                   Vector(box[2] + pad, box[3] + pad, 0), Vector(box[0] - pad, box[3] + pad, 0)]
        outside = sum(1 for c in corners if not _inside(c, pts))
        hit = sum(_overlap(box, o) for o in obs)
        score = (outside, hit, (p - mid).Length)
        if best is None or score < best[0]:
            best = (score, p)
    if best is None:
        return False
    lines = list(getattr(t, "Text", None) or [])
    if (best[0][0] or best[0][1]) and len(lines) == 3 and not getattr(fit_label, "_short", False):
        t.Text = [lines[0], lines[2]]   # no clear spot for all three lines: name and area, as drafters do
        fit_label._short = True
        try:
            return fit_label(d, room)
        finally:
            fit_label._short = False
    p = best[1]
    t.Placement.Base = Vector(p.x, p.y, z)
    return True


def fit_labels_at(d, x, y):
    """After furniture lands at (x, y): re-place the label of the room it stands in."""
    for r in d.Objects:
        if "PlanRoom" in r.PropertiesList and "PlanLabel" in r.PropertiesList and not r.Shape.isNull() and r.Shape.Wires:
            pts = [v.Point for v in r.Shape.Wires[0].OrderedVertexes]
            if _inside(Vector(x, y, 0), pts):
                fit_label(d, r)


def _is_rect(pts):
    if len(pts) != 4:
        return False
    return all(abs((pts[i] - pts[i - 1]).normalize().dot((pts[(i + 1) % 4] - pts[i]).normalize())) < 1e-6 for i in range(4))


def _overlap_depth(fa, fb):
    """(area, depth) of the overlap of two faces; depth ~ how far one reaches into the other."""
    try:
        c = fa.common(fb)
    except Exception:
        return 0.0, 0.0
    a = c.Area if not c.isNull() else 0.0
    if a <= 1e-6:
        return 0.0, 0.0
    bb = c.BoundBox
    return a, a / max(bb.XLength, bb.YLength, 1e-9)


# ------------------------------------------------------------------ plan_room

def _level_group(d, lv):
    """Rooms of an upper level go in their own sub-group of the floor plan, so a level can be hidden as one."""
    g = _group(d)
    if lv is None:
        return g
    lbl = "%s - %s" % (GROUP, lv.Label)
    sub = next((o for o in g.Group if o.TypeId == "App::DocumentObjectGroup" and o.Label == lbl), None)
    if sub is None:
        sub = d.addObject("App::DocumentObjectGroup", "FloorPlanLevel")
        sub.Label = lbl
        g.addObject(sub)
    return sub


ROOM_FILL = (0.97, 0.95, 0.90)   # pale paper tone: black names and sizes stay readable on it
ROOM_EDGE = (0.15, 0.15, 0.15)


def _room_look(w):
    vo = getattr(w, "ViewObject", None)
    if vo is None:
        return
    try:
        vo.ShapeColor = ROOM_FILL
        vo.LineColor = ROOM_EDGE
        vo.LineWidth = 2.0
        if hasattr(vo, "Lighting"):
            vo.Lighting = "Two side"     # seen from above, one-sided lighting turned the fill dark grey
        if hasattr(vo, "ShapeAppearance"):
            ms = list(vo.ShapeAppearance)
            for m in ms:                 # a little self-glow: the fill shows at its true paper tone, not shaded
                m.DiffuseColor = ROOM_FILL + (1.0,)
                m.EmissiveColor = (0.55, 0.54, 0.51, 1.0)
                m.AmbientColor = (0.5, 0.5, 0.5, 1.0)
            vo.ShapeAppearance = ms
    except Exception:
        pass


@tool("plan_room", "2D room outline for the floor plan (no height): name + polygon or corner+width+depth; labels "
      "name/size/area; level=<level> puts it on that storey's elevation (upper floors stack over the ground floor)")
def plan_room(name, polygon=None, corner=None, width=None, depth=None, label=True, level=None):
    d = _doc()
    lv, elev, _lh = _level(level)
    lkey = lv.Name if lv is not None else ""
    z = elev or 0.0
    if polygon is not None:
        pts = _points(polygon)
    elif width is not None and depth is not None:
        o = units.point(corner if corner is not None else "0,0")
        w, dp = units.length(width), units.length(depth)
        if w <= 0 or dp <= 0:
            _fail("width and depth must be above 0", "bare numbers are mm; give units, e.g. width=12ft")
        pts = [o, o + Vector(w, 0, 0), o + Vector(w, dp, 0), o + Vector(0, dp, 0)]
    else:
        _fail("give polygon=\"x,y; x,y; ...\" or corner + width + depth", "e.g. plan_room name=Kitchen corner=0,0 width=12ft depth=14ft")
    pts = _distinct([Vector(p.x, p.y, 0) for p in pts], True)
    if len(pts) < 3:
        _fail("a room outline needs 3 or more points")
    others = _rooms(d, level=lkey)
    pts, snapped = _snap(pts, others)
    pts = _ccw(_distinct(pts, True))
    if _self_x(Part.makePolygon(pts + [pts[0]])):
        _fail("the outline of %s crosses itself" % name, "list the corners in order around the room")
    f = _face(pts)
    if f.Area < 1.0:
        _fail("the outline has no area", "points must not all lie on one line")
    for o, ps in others:
        a, dep = _overlap_depth(f, _face(ps))
        if dep > OVERLAP:
            _fail("%s overlaps %s by %s (%s)%s" % (name, o.Label, fl(dep), _sq(a), (" on " + lv.Label) if lv else ""),
                  "adjust the polygon so the rooms only share edges; plan_summary lists every room's outline")
    bb = f.BoundBox
    size = "%s x %s" % (fl(bb.XLength), fl(bb.YLength))
    with _guard(d):
        g = _level_group(d, lv)
        w = Draft.makeWire([Vector(p.x, p.y, z) for p in pts], closed=True, face=True)
        lbl = _label(w, name, "Room")
        w.addProperty("App::PropertyString", "PlanRoom", "Plan", "Floor-plan room (walls_from_plan reads these)")
        w.PlanRoom = lbl
        if lv is not None:
            w.addProperty("App::PropertyString", "PlanLevel", "Plan", "Level (internal name) this room is drawn on")
            w.PlanLevel = lkey
        g.addObject(w)
        _room_look(w)
        made = [lbl]
        if units.boolean(label, "label"):
            lines = [lbl] + ([size] if _is_rect(pts) else []) + [_sq(f.Area, True)]
            t = Draft.make_text(lines, _label_point(f, pts) + Vector(0, 0, z))
            t.Label = lbl + " label"
            w.addProperty("App::PropertyString", "PlanLabel", "Plan", "Name of this room's label text")
            w.PlanLabel = t.Name
            g.addObject(t)
            _style(t, min(max(min(bb.XLength, bb.YLength) / 10.0, 100.0), 300.0))
            made.append(t.Label)
        d.recompute()
        sh = w.Shape
        if sh.isNull() or not sh.isValid() or not sh.Faces or abs(sh.Area - f.Area) > 1e-3 * f.Area + 1.0:
            _fail("room outline could not be built", "check the points")
        if units.boolean(label, "label"):
            fit_label(d, w)   # a room drawn around furniture already on the plan keeps its name off it
    res = {"id": lbl, "summary": "Plan room %s %s, %s%s, in %s" % (
        lbl, size, _sq(f.Area), (", %d corner(s) snapped to neighbours" % snapped) if snapped else "", g.Label),
        "area": _sq(f.Area), "size": size, "made": made}
    if lv is not None:
        res["summary"] += " on level %s at %s" % (lv.Label, fl(z))
        res["level"] = lv.Label
    return res


# ------------------------------------------------------------------ annotations

@tool("plan_dimension", "Linear dimension between start and end, offset to the side, in the Floor plan group; "
      "size = text height (default: scaled to the drawing)")
def plan_dimension(start, end, offset=None, size=None):
    d = _doc()
    a, b = units.point(start), units.point(end)
    a, b = Vector(a.x, a.y, 0), Vector(b.x, b.y, 0)
    if (b - a).Length < EPS:
        _fail("start and end are the same point", "give the two ends of what you measure")
    off = units.length(offset) if offset is not None else (
        units.length(units.default("600mm", "2ft")) if _rooms(d) else _font(d, size) * 4)
    u = (b - a).normalize()
    n = Vector(-u.y, u.x, 0)
    with _guard(d):
        g = _group(d)
        dm = Draft.make_linear_dimension(a, b, (a + b) * 0.5 + n * off)
        dm.Label = "Dimension"
        g.addObject(dm)
        _style(dm, _font(d, size))
        vo = getattr(dm, "ViewObject", None)
        if vo is not None and _imp() and not units.doc_imperial(d) and "Override" in vo.PropertiesList:
            vo.Override = units.fmt_ftin((b - a).Length)  # metric doc schema would print mm to a feet user
        d.recompute()
        got = dm.Distance.Value if hasattr(dm.Distance, "Value") else float(dm.Distance)
        if abs(got - (b - a).Length) > 0.01:
            _fail("dimension measured %s, expected %s" % (fl(got), fl((b - a).Length)))
    return {"id": dm.Label, "summary": "Dimension %s %s, offset %s (left of start->end when positive)" % (
        dm.Label, fl(got), fl(off)), "length": fl(got)}


@tool("plan_text", "Text note at a point in the Floor plan group; use \\n or a JSON list for several lines; "
      "size = text height (default: scaled to the drawing)")
def plan_text(text, at, name=None, size=None):
    d = _doc()
    lines = [str(x) for x in text] if isinstance(text, (list, tuple)) else str(text).replace("\\n", "\n").split("\n")
    if not any(x.strip() for x in lines):
        _fail("text is empty")
    p = units.point(at)
    with _guard(d):
        g = _group(d)
        t = Draft.make_text(lines, Vector(p.x, p.y, 0))
        lbl = _label(t, name, "Note")
        g.addObject(t)
        _style(t, _font(d, size))
        d.recompute()
    return {"id": lbl, "summary": "Text %s at (%s, %s): %s" % (lbl, fl(p.x), fl(p.y), " / ".join(lines))}


# ------------------------------------------------------------------ summary

def _plan_report(d, level=ALL):
    rooms = _rooms(d, level=level)
    faces = [(o, _face(ps)) for o, ps in rooms]
    out = {"rooms": [{"name": o.Label, "area": _sq(f.Area), "size": "%s x %s" % (fl(f.BoundBox.XLength), fl(f.BoundBox.YLength))}
                     for o, f in faces]}
    total = sum(f.Area for _, f in faces)
    overlaps, near = [], []
    for i in range(len(faces)):
        for j in range(i + 1, len(faces)):
            (oa, fa), (ob, fb) = faces[i], faces[j]
            a, dep = _overlap_depth(fa, fb)
            if dep > OVERLAP:
                overlaps.append("%s/%s %s" % (oa.Label, ob.Label, _sq(a)))
                continue
            gap = fa.distToShape(fb)[0]
            if EPS < gap < 300.0:
                near.append("%s/%s %s apart" % (oa.Label, ob.Label, fl(gap)))
    holes, parts, foot = [], 0, None
    if faces:
        u = faces[0][1] if len(faces) == 1 else faces[0][1].fuse([f for _, f in faces[1:]]).removeSplitter()
        parts = len(u.Faces)
        for uf in u.Faces:
            for w in uf.Wires:
                if not w.isSame(uf.OuterWire):
                    holes.append("enclosed gap %s near (%s, %s)" % (_sq(Part.Face(w).Area), fl(w.BoundBox.Center.x), fl(w.BoundBox.Center.y)))
        foot = "%s x %s" % (fl(u.BoundBox.XLength), fl(u.BoundBox.YLength))
    out.update({"total": _sq(total), "footprint": foot, "parts": parts, "overlaps": overlaps, "gaps": holes + near})
    return out


@tool("plan_summary", "Floor plan rooms with areas, total area, footprint size, and gaps/overlaps between rooms", mutates=False)
def plan_summary():
    d = FreeCAD.ActiveDocument
    if d is None or not _rooms(d):
        return {"summary": "No plan rooms yet; add them with plan_room", "rooms": []}
    keys = sorted({_room_level(o) for o, _ in _rooms(d)}, key=lambda k: _level_z(d, k))
    if keys == [""]:
        r = _plan_report(d)
        issues = r["overlaps"] + r["gaps"] + (["%d separate parts" % r["parts"]] if r["parts"] > 1 else [])
        r["summary"] = "%d plan room(s), total %s, footprint %s; %s" % (
            len(r["rooms"]), r["total"], r["footprint"], "; ".join(issues) if issues else "no gaps or overlaps")
        return r
    out, parts, total = {"rooms": [], "levels": {}}, [], 0.0
    for k in keys:   # rooms on different levels may stack over each other: check each level on its own
        r = _plan_report(d, level=k)
        name = _level_name(d, k)
        for x in r["rooms"]:
            x["level"] = name
        out["rooms"] += r["rooms"]
        out["levels"][name] = r
        total += sum(_face(ps).Area for _o, ps in _rooms(d, level=k))
        issues = r["overlaps"] + r["gaps"] + (["%d separate parts" % r["parts"]] if r["parts"] > 1 else [])
        parts.append("%s: %d room(s), %s, footprint %s%s" % (name, len(r["rooms"]), r["total"], r["footprint"],
                                                           ("; " + "; ".join(issues)) if issues else ""))
    out["total"] = _sq(total)
    out["summary"] = "%d plan room(s) on %d level(s), total %s. %s" % (len(out["rooms"]), len(keys), out["total"],
                                                                        " | ".join(parts))
    return out


def _level_z(d, key):
    o = d.getObject(key) if key else None
    return o.Placement.Base.z if o is not None else 0.0


def _level_name(d, key):
    o = d.getObject(key) if key else None
    return o.Label if o is not None else "(no level)"


# ------------------------------------------------------------------ visibility

def _vis(refs, on):
    if isinstance(refs, str) and refs.strip().startswith("["):
        import json
        refs = json.loads(refs)
    if isinstance(refs, str):
        refs = [r for r in refs.split(",") if r.strip()] if not _doc().getObjectsByLabel(refs) else [refs]
    if not refs:
        _fail("give refs: a label or a list of labels", "e.g. refs='Floor plan' or refs='[\"Wall\", \"Roof\"]'")
    done, seen = [], set()

    def walk(o):
        if o.Name in seen:
            return
        seen.add(o.Name)
        o.Visibility = on
        vo = getattr(o, "ViewObject", None)
        if vo is not None:
            vo.Visibility = on
        for c in (getattr(o, "Group", None) or []):
            walk(c)

    for r in refs:
        o = _obj(r.strip() if isinstance(r, str) else r)
        walk(o)
        done.append(o.Label)
    bad = [n for n in seen if bool(_doc().getObject(n).Visibility) != on]
    if bad:
        _fail("could not change visibility of %s" % ", ".join(bad))
    return {"summary": "%s %s (%d object(s))" % ("Shown" if on else "Hidden", ", ".join(done), len(seen)), "objects": len(seen)}


# visibility is view state: FreeCAD keeps no undo step for it, so these are not replay steps either
@tool("show", "Make objects or groups visible (groups/levels include their members), e.g. refs='Floor plan'", mutates=False)
def show(refs):
    return _vis(refs, True)


@tool("hide", "Hide objects or groups (groups/levels include their members), e.g. refs='Floor plan' after the 3D build", mutates=False)
def hide(refs):
    return _vis(refs, False)


# ------------------------------------------------------------------ walls_from_plan

class _Run:
    def __init__(self, a, b, rooms):
        self.a, self.b, self.rooms = a, b, rooms


def _arrangement(rooms):
    """Split every room edge where collinear edges overlap -> (interior runs, exterior runs)."""
    edges = []
    for ri, (_, ps) in enumerate(rooms):
        for i in range(len(ps)):
            edges.append((ps[i], ps[(i + 1) % len(ps)], ri))
    par = list(range(len(edges)))

    def root(i):
        while par[i] != i:
            par[i] = par[par[i]]
            i = par[i]
        return i

    def line_dist(p, a, u):
        v = p - a
        return abs(v.x * u.y - v.y * u.x)

    for i, (a, b, _) in enumerate(edges):
        u = (b - a).normalize()
        for j in range(i + 1, len(edges)):
            c, e, _ = edges[j]
            if line_dist(c, a, u) < EPS and line_dist(e, a, u) < EPS:
                par[root(j)] = root(i)
    clusters = {}
    for i in range(len(edges)):
        clusters.setdefault(root(i), []).append(edges[i])
    inner, outer = [], []
    for es in clusters.values():
        p0 = es[0][0]
        u = (es[0][1] - p0).normalize()
        spans = [(min((a - p0).dot(u), (b - p0).dot(u)), max((a - p0).dot(u), (b - p0).dot(u)), ri) for a, b, ri in es]
        ts = sorted(t for s in spans for t in s[:2])
        bps = [ts[0]]
        for t in ts[1:]:
            if t - bps[-1] > EPS:
                bps.append(t)
        cur = None
        for s, e in zip(bps, bps[1:]):
            m = (s + e) / 2.0
            rs = {ri for lo, hi, ri in spans if lo < m < hi}
            if len(rs) > 2:
                _fail("three rooms share one edge near (%s, %s)" % (fl((p0 + u * m).x), fl((p0 + u * m).y)),
                      "rooms overlap there; fix them with plan_summary")
            kind = {1: "ext", 2: "int"}.get(len(rs))
            if cur and cur[0] == kind and abs(cur[2] - s) < EPS and kind:
                cur[2] = e
                cur[3] |= rs
                continue
            if cur and cur[0]:
                (inner if cur[0] == "int" else outer).append(_Run(p0 + u * cur[1], p0 + u * cur[2], cur[3]))
            cur = [kind, s, e, set(rs)]
        if cur and cur[0]:
            (inner if cur[0] == "int" else outer).append(_Run(p0 + u * cur[1], p0 + u * cur[2], cur[3]))
    return _split_crossings(inner), outer


def _split_crossings(runs):
    """Four rooms meeting at one point: two interior runs cross. One runs through, the other is split there so
    each half butts into it (two walls can't both pass through the same spot)."""
    changed = True
    while changed:
        changed = False
        for i in range(len(runs)):
            for j in range(i + 1, len(runs)):
                a, b, c, e = runs[i].a, runs[i].b, runs[j].a, runs[j].b
                d1, d2 = b - a, e - c
                den = d1.x * d2.y - d1.y * d2.x
                if abs(den) < 1e-9:
                    continue
                t = ((c.x - a.x) * d2.y - (c.y - a.y) * d2.x) / den
                v = ((c.x - a.x) * d1.y - (c.y - a.y) * d1.x) / den
                L1, L2 = d1.Length, d2.Length
                if EPS / L1 < t < 1 - EPS / L1 and EPS / L2 < v < 1 - EPS / L2:
                    p = a + d1 * t
                    r = runs.pop(j)
                    runs += [_Run(r.a, p, set(r.rooms)), _Run(p, r.b, set(r.rooms))]
                    changed = True
                    break
            if changed:
                break
    return runs


def _loops(outer):
    """Chain exterior runs into closed loops of corner points."""
    verts = []

    def vid(p):
        for k, q in enumerate(verts):
            if (q - p).Length < EPS:
                return k
        verts.append(p)
        return len(verts) - 1

    segs = [(vid(r.a), vid(r.b)) for r in outer]
    adj = {}
    for k, (i, j) in enumerate(segs):
        adj.setdefault(i, []).append(k)
        adj.setdefault(j, []).append(k)
    for v, ks in adj.items():
        if len(ks) != 2:
            _fail("the outline meets itself at (%s, %s): rooms touch only at a corner there" % (fl(verts[v].x), fl(verts[v].y)),
                  "make those rooms share an edge, or move them apart")
    used, loops = set(), []
    for k0 in range(len(segs)):
        if k0 in used:
            continue
        loop, k, v = [], k0, segs[k0][0]
        while k not in used:
            used.add(k)
            loop.append(verts[v])
            v = segs[k][1] if segs[k][0] == v else segs[k][0]
            k = next(x for x in adj[v] if x != k) if len(adj[v]) == 2 else k
        clean = [p for i, p in enumerate(loop)
                 if abs(((p - loop[i - 1]).normalize()).cross((loop[(i + 1) % len(loop)] - p).normalize()).z) > 1e-6]
        loops.append(clean)
    return loops


def _clear(P, u, h, b, c):
    """How far an end at P (wall going along u, half thickness h) must step back to clear a strip
    of half width c around the line through P along b."""
    m = Vector(-b.y, b.x, 0)
    um = abs(u.dot(m))
    if um < 0.05:
        return 0.0
    return (c + h * abs(Vector(-u.y, u.x, 0).dot(m))) / um


def _on(P, r):
    return (_seg_proj(P, r.a, r.b) - P).Length < EPS


@tool("walls_from_plan", "Build Arch walls from the plan rooms: shared edges -> one interior wall, outline -> thicker "
      "exterior walls; rooms drawn on levels (plan_room level=) get their walls on each level at its elevation")
def walls_from_plan(height=None, thickness=None, exterior_thickness=None, level=None):
    d = _doc()
    if not _rooms(d):
        _fail("no plan rooms", "draw them first with plan_room")
    tagged = sorted({_room_level(o) for o, _ in _rooms(d)} - {""}, key=lambda k: _level_z(d, k))
    if level is not None or not tagged:
        lv, elev, lh = _level(level)
        key = lv.Name if lv is not None and lv.Name in tagged else ""
        if not _rooms(d, level=key):
            _fail("no plan rooms for level %s" % lv.Label, "plan rooms are on: %s" % ", ".join(
                _level_name(d, k) for k in tagged))
        return _build_walls(d, key, lv, elev, lh, height, thickness, exterior_thickness)
    jobs = ([""] if _rooms(d, level="") else []) + tagged
    res = []
    for k in jobs:
        lv = d.getObject(k) if k else None
        if k and lv is None:
            _fail("plan rooms sit on a level that no longer exists (%s)" % k, "draw them again with plan_room level=...")
        res.append(_build_walls(d, k, lv, lv.Placement.Base.z if lv else None, lv.Height.Value if lv else None,
                                height, thickness, exterior_thickness))
    out = {"ids": [i for r in res for i in r["ids"]], "exterior": [i for r in res for i in r["exterior"]],
           "interior": [i for r in res for i in r["interior"]], "changes": [c for r in res for c in r["changes"]],
           "summary": "Walls on %d level(s): %s" % (len(res), " | ".join(r["summary"] for r in res))}
    return out


def _build_walls(d, key, lv, elev, lh, height, thickness, exterior_thickness):
    rooms = _rooms(d, level=key)
    rep = _plan_report(d, level=key)
    if rep["overlaps"]:
        _fail("plan rooms overlap: %s" % "; ".join(rep["overlaps"]), "fix the outlines (plan_summary) before building walls")
    lkey = lv.Label if lv is not None else "-"
    if any(getattr(o, "PlanWall", None) == lkey for o in d.Objects):
        _fail("walls were already built from the plan%s" % ((" on " + lkey) if lv else ""),
              "undo or delete those walls first, or build on another level")
    h = units.length(height) if height is not None else (lh or units.length(units.default("3000mm", "8ft")))
    ti = units.length(thickness or units.default("100mm", "4in"))
    te = units.length(exterior_thickness or units.default("200mm", "6in"))
    if ti <= 0 or te <= 0 or h <= 0:
        _fail("height and thicknesses must be above 0")
    inner, outer = _arrangement(rooms)
    loops = _loops(outer)
    names = [o.Label for o, _ in rooms]
    hi = ti / 2.0
    ends = []
    for k, r in enumerate(inner):
        seg = []
        for P, Q in ((r.a, r.b), (r.b, r.a)):
            u = (Q - P).normalize()
            s, edge = 0.0, False
            for x in outer:
                if _on(P, x):
                    edge = True
                    s = max(s, _clear(P, u, hi, (x.b - x.a).normalize(), 0.0))
            thru = [x for x in inner if x is not r and _on(P, x) and (x.a - P).Length > EPS and (x.b - P).Length > EPS]
            enders = [j for j, x in enumerate(inner) if (x.a - P).Length < EPS or (x.b - P).Length < EPS]
            for x in thru:
                s = max(s, _clear(P, u, hi, (x.b - x.a).normalize(), hi))
            if not thru and len(enders) >= 2:
                if k == enders[0]:
                    s = s if edge else -hi  # first wall at a corner runs through it, the others butt into it
                else:
                    x = inner[enders[0]]
                    s = max(s, _clear(P, u, hi, (x.b - x.a).normalize(), hi))
            seg.append(P + u * s)
        if (seg[1] - seg[0]).Length < EPS or (seg[1] - seg[0]).dot(r.b - r.a) <= 0:
            _fail("the shared edge %s is too short for %s walls" % ("/".join(sorted(names[i] for i in r.rooms)), fl(ti)),
                  "make the rooms share a longer edge or use thinner walls")
        ends.append((seg, r))
    made, ext_len, int_len = [], 0.0, 0.0

    def uniq(base):
        n, k = base, 2
        while d.getObjectsByLabel(n):
            n, k = "%s %d" % (base, k), k + 1
        return n

    with _guard(d):
        for i, lp in enumerate(loops):
            m = (lp[0] + lp[1]) * 0.5
            t = (lp[1] - lp[0]).normalize()
            probe = m + Vector(-t.y, t.x, 0) * min(5.0, (lp[1] - lp[0]).Length / 4.0)
            room_left = any(_inside(probe, ps) for _, ps in rooms)
            res = _make_wall(lp, te, h, "right" if room_left else "left", True, lv, elev,
                             uniq("Exterior wall" if i == 0 else "Exterior wall %d" % (i + 1)))
            made.append(res["id"])
            ext_len += sum((lp[j] - lp[j - 1]).Length for j in range(len(lp)))
        for seg, r in ends:
            res = _make_wall(seg, ti, h, "center", False, lv, elev, uniq("Wall " + "-".join(sorted(names[i] for i in r.rooms))))
            made.append(res["id"])
            int_len += (seg[1] - seg[0]).Length
        walls = [d.getObjectsByLabel(n)[0] for n in made]
        for wl in walls:
            wl.addProperty("App::PropertyString", "PlanWall", "Plan", "Built by walls_from_plan on this level")
            wl.PlanWall = lkey
        d.recompute()
        for i in range(len(walls)):
            for j in range(i + 1, len(walls)):
                a, b = walls[i].Shape, walls[j].Shape
                ab, bb_ = a.BoundBox, b.BoundBox
                dx = min(ab.XMax, bb_.XMax) - max(ab.XMin, bb_.XMin)
                dy = min(ab.YMax, bb_.YMax) - max(ab.YMin, bb_.YMin)
                dz = min(ab.ZMax, bb_.ZMax) - max(ab.ZMin, bb_.ZMin)
                if dx <= 0 or dy <= 0 or dz <= 0 or dx * dy * dz <= 1e4:  # overlap can't reach 1e4 mm3
                    continue
                v = a.common(b).Volume
                if v > 1e4:
                    _fail("walls %s and %s overlap (%s)" % (walls[i].Label, walls[j].Label, units.fmt_volume(v)),
                          "rooms leave a gap or meet at a sharp angle there; check plan_summary and adjust the outlines")
    clear = _clear_sizes(rooms, walls, (elev or 0.0) + min(h / 2.0, 1000.0))
    ob = FreeCAD.BoundBox()
    for wl in walls[:len(loops)]:
        ob.add(wl.Shape.BoundBox)
    pb = FreeCAD.BoundBox()
    for _o, ps in rooms:
        for q in ps:
            pb.add(q)
    changes = ["outside of the house: plan %s x %s -> built %s x %s (exterior walls stand outside the outline)" % (
        fl(pb.XLength), fl(pb.YLength), fl(ob.XLength), fl(ob.YLength))] + clear
    return {"ids": made, "summary": "%d walls from %d plan rooms: %d exterior (%s along the outline, %s thick, outside it), "
                                    "%d interior (%s, %s thick, one per shared edge), %s high%s. What changed: %s" % (
        len(made), len(rooms), len(loops), fl(ext_len), fl(te), len(ends), fl(int_len), fl(ti), fl(h),
        (" on " + lv.Label) if lv else "", "; ".join(changes)),
        "exterior": made[:len(loops)], "interior": made[len(loops):], "changes": changes}


def _clear_sizes(rooms, walls, z):
    """Each room's clear inside size once the walls stand: interior walls are centred on shared edges, so a room
    loses half their thickness on each shared side."""
    out = []
    solid = [w.Shape for w in walls if not w.Shape.isNull()]
    for o, ps in rooms:
        f = _face([Vector(p.x, p.y, 0) for p in ps])
        prism = f.extrude(Vector(0, 0, 10)).translated(Vector(0, 0, z))
        try:
            for sh in solid:
                if prism.BoundBox.intersect(sh.BoundBox):
                    prism = prism.cut(sh)
        except Exception:
            continue
        if prism.isNull() or prism.Volume <= 0:
            continue
        bb, pb = prism.BoundBox, f.BoundBox
        area = prism.Volume / 10.0
        lost = f.Area - area
        if abs(bb.XLength - pb.XLength) < 1 and abs(bb.YLength - pb.YLength) < 1:
            if lost < 1e4:
                out.append("%s keeps %s x %s" % (o.Label, fl(pb.XLength), fl(pb.YLength)))
            else:
                out.append("%s %s x %s: walls take %s along part of its edges (clear floor %s)" % (
                    o.Label, fl(pb.XLength), fl(pb.YLength), units.fmt_area(lost), units.fmt_area(area)))
        else:
            out.append("%s %s x %s -> clear %s x %s (%s)" % (o.Label, fl(pb.XLength), fl(pb.YLength), fl(bb.XLength),
                                                            fl(bb.YLength), units.fmt_area(area)))
    return out
