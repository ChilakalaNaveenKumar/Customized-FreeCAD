"""AutoCAD-style drafting extras (styles, snaps, shapes, wire edits, stretch, boundary, tables, text, attributes,
fields, purge, legend, guides) and sheet editing after a drawing is made (sheet set, views, dimensions, title
block, revisions, symbols, printing, centre lines and notes on TechDraw pages)."""
import datetime
import json
import math
import os
import re
import shutil
import subprocess
import tempfile
from xml.sax.saxutils import escape

import Draft
import FreeCAD
import Part
from FreeCAD import Placement, Rotation, Vector

from .. import units
from ..registry import doc as _doc, tool
from . import sheetpage as sp
from .bim import _label
from .draft2d import PATTERNS, _anno, _blocks, _bool, _fail, _layers, _list, _one, _refs, _rgb, _targets, _text
from .plan import _font

fl = units.fmt_len
EPS = 1e-6
DRAFT_ANNOS = ("Text", "LinearDimension", "Dimension", "AngularDimension", "RadialDimension", "Label")


def _rows(v, what="rows"):
    """JSON list of lists, or 'a|b|c; d|e|f' -> list of lists of strings."""
    if isinstance(v, str) and v.strip().startswith("["):
        try:
            v = json.loads(v)
        except ValueError as e:
            _fail("%s is not valid JSON: %s" % (what, e), "e.g. '[[\"No\",\"Room\"],[\"1\",\"Living\"]]'")
    if isinstance(v, str):
        v = [r.split("|") for r in v.split(";") if r.strip()]
    if not isinstance(v, (list, tuple)) or not v:
        _fail("give %s" % what, "a JSON list of rows, or 'a|b|c; d|e|f'")
    out = [[str(c).strip() for c in (r if isinstance(r, (list, tuple)) else [r])] for r in v]
    return out


def _jobj(v, what):
    if isinstance(v, dict):
        return v
    try:
        o = json.loads(v)
        if isinstance(o, dict):
            return o
    except (TypeError, ValueError):
        pass
    _fail("%s must be a JSON object" % what, "e.g. '{\"MARK\": \"D1\"}'")


def _pts(v):
    """'x,y; x,y' / JSON list -> [Vector]."""
    if isinstance(v, str) and v.strip().startswith("["):
        try:
            v = json.loads(v)
        except ValueError:
            pass
    items = v if isinstance(v, (list, tuple)) else [p for p in str(v or "").split(";") if p.strip()]
    return [units.point(p) for p in items]


def _scale_num(v):
    """'1:100' -> 100.0 (model mm per paper mm); '2:1' -> 0.5; '50' -> 50."""
    s = str(v).strip().replace(" ", "")
    m = re.match(r"^([\d.]+)[:/]([\d.]+)$", s)
    try:
        if m:
            a, b = float(m.group(1)), float(m.group(2))
            if a > 0 and b > 0:
                return b / a
        elif float(s) > 0:
            return float(s)
    except ValueError:
        pass
    _fail("cannot read scale %r" % (v,), "e.g. '1:100', '1:50', '2:1'")


def _scale_txt(k):
    """model-per-paper 100 -> '1 : 100'; 0.5 -> '2 : 1'."""
    return "1 : %g" % round(k, 3) if k >= 1 else "%g : 1" % round(1 / k, 3)


def _flat_edges(objs, z=None):
    out = []
    for o in objs:
        sh = getattr(o, "Shape", None)
        if sh is None or sh.isNull():
            continue
        if sh.Solids and z is not None:
            try:
                sh = Part.makeCompound(sh.slice(Vector(0, 0, 1), z))
            except Exception:
                continue
        for e in sh.Edges:
            out.append(e)
    return out


# ------------------------------------------------------------------ 1 annotation_style
ARROWS = ["Dot", "Circle", "Arrow", "Tick", "Tick-2", "None"]


def _styles(d):
    return {k[12:]: json.loads(v) for k, v in d.Meta.items() if k.startswith("Draft_Style_")}


def _pack(rgb):
    r, g, b = [int(round(x * 255)) for x in rgb]
    return (r << 24) | (g << 16) | (b << 8) | 255


def _style_size(st):
    return float(st["FontSize"][1]) * float(st["ScaleMultiplier"][1])


def _apply_style(o, name, st):
    sp.remember(o, size=_style_size(st), style=name)
    vo = getattr(o, "ViewObject", None)
    if vo is None or "AnnotationStyle" not in vo.PropertiesList:
        return
    try:
        vo.AnnotationStyle = [""] + sorted(_styles(o.Document))
        vo.AnnotationStyle = name
    except Exception:
        pass


def _annotations(objs):
    out = []
    for o in objs:
        if o.isDerivedFrom("App::DocumentObjectGroup"):
            out += _annotations(o.Group)
        elif Draft.getType(o) in DRAFT_ANNOS:
            out.append(o)
    return out


@tool("annotation_style", "Text and dimension styles (AutoCAD STYLE/DIMSTYLE): action=set makes or edits a named "
      "style (font, text_height on paper, arrow, arrow_size, precision, unit, scale 1:100) and applies it to refs or "
      "all=true annotations; action=apply|list|delete")
def annotation_style(action="set", name=None, font=None, text_height=None, arrow=None, arrow_size=None,
                     precision=None, unit=None, scale=None, line_width=None, color=None, refs=None, all=False):
    d = _doc()
    act = str(action).strip().lower()
    styles = _styles(d)
    if act == "list":
        rows = {n: "%s %s mm text, %s %s mm, %d decimals, %s" % (
            st["FontName"][1] or "default font", round(float(st["FontSize"][1]), 2), st["ArrowTypeEnd"][2],
            round(float(st["ArrowSizeEnd"][1]), 2), int(st["Decimals"][1]), _scale_txt(float(st["ScaleMultiplier"][1])))
            for n, st in styles.items()}
        return {"id": "styles", "summary": "Annotation styles: %s" % ("; ".join("%s = %s" % kv for kv in rows.items())
                                                                    or "none yet"), "styles": sorted(rows)}
    if act not in ("set", "apply", "delete"):
        _fail("action must be set, apply, list or delete")
    name = str(name or "").strip()
    if not name:
        _fail("give the style a name", "e.g. annotation_style name='Plan 1:100' text_height=2.5mm scale=1:100")
    if act == "delete":
        if name not in styles:
            _fail("no style %r" % name, "styles: %s" % (", ".join(styles) or "none"))
        meta = d.Meta
        del meta["Draft_Style_" + name]
        d.Meta = meta
        return {"id": name, "summary": "Style %s deleted (annotations keep their look)" % name}
    if act == "apply" and name not in styles:
        _fail("no style %r" % name, "make it with action=set; styles: %s" % (", ".join(styles) or "none"))
    st = styles.get(name)
    if st is None:
        from draftutils import utils as du
        st = {k: list(v) for k, v in du.get_default_annotation_style().items()}
    if font is not None:
        st["FontName"] = ["font", str(font)]
    if text_height is not None:
        h = units.length(text_height)
        if not 0.5 <= h <= 50:
            _fail("text_height %s is not a paper text height" % fl(h), "paper heights run 1.8-10 mm, e.g. 2.5mm; the "
                  "scale makes it big enough on the model")
        st["FontSize"] = ["float", h]
    if arrow is not None:
        hit = next((a for a in ARROWS if a.lower() == str(arrow).strip().lower()), None)
        if hit is None:
            _fail("unknown arrow %r" % arrow, "arrows: " + ", ".join(a.lower() for a in ARROWS))
        for k in ("ArrowTypeStart", "ArrowTypeEnd"):
            st[k] = ["index", ARROWS.index(hit), hit]
    if arrow_size is not None:
        for k in ("ArrowSizeStart", "ArrowSizeEnd"):
            st[k] = ["float", units.length(arrow_size)]
    if precision is not None:
        p = int(precision)
        if not 0 <= p <= 6:
            _fail("precision must be 0-6 decimals")
        st["Decimals"] = ["int", p]
    if unit is not None:
        u = str(unit).strip().lower()
        if u not in ("mm", "cm", "m", "in", "ft", ""):
            _fail("unknown unit %r" % unit, "mm, cm, m, in, ft (empty = the document's units)")
        st["UnitOverride"] = ["str", u]
        st["ShowUnit"] = ["bool", bool(u)]
    if scale is not None:
        st["ScaleMultiplier"] = ["float", _scale_num(scale)]
    if line_width is not None:
        st["LineWidth"] = ["int", max(1, int(round(float(line_width))))]
    if color is not None:
        c = _pack(_rgb(color))
        st["LineColor"] = ["color", c]
        st["TextColor"] = ["color", c]
    meta = d.Meta
    meta["Draft_Style_" + name] = json.dumps(st)
    d.Meta = meta
    if refs is not None:
        objs = _annotations(_refs(refs))
    elif _bool(all, "all"):
        objs = [o for o in d.Objects if Draft.getType(o) in DRAFT_ANNOS]
    else:
        objs = [o for o in d.Objects if sp._MEM.get((d.Name, o.Name), {}).get("style") == name]
    for o in objs:
        _apply_style(o, name, st)
    k = float(st["ScaleMultiplier"][1])
    return {"id": name, "summary": "Style %s: %s mm text (%s on the model) in %s, %s arrows %s mm, %d decimals, %s; "
            "applied to %d annotation(s)" % (name, round(float(st["FontSize"][1]), 2), fl(_style_size(st)),
                                             st["FontName"][1] or "the default font", st["ArrowTypeEnd"][2].lower(),
                                             round(float(st["ArrowSizeEnd"][1]), 2), int(st["Decimals"][1]),
                                             _scale_txt(k), len(objs)), "applied": len(objs)}


# ------------------------------------------------------------------ 2 snap_points
SNAPS = ("end", "mid", "center", "intersection", "perpendicular", "nearest", "quadrant")


def _xy(p):
    return "%g,%g" % (round(p.x, 2), round(p.y, 2)) if abs(p.z) < 1e-6 else "%g,%g,%g" % (
        round(p.x, 2), round(p.y, 2), round(p.z, 2))


@tool("snap_points", "Object snaps (OSNAP) without drawing: end, mid, center, quadrant, intersection points of refs, "
      "perpendicular feet from from_point, nearest point to near; returns exact 'x,y' (mm) to draw from",
      mutates=False)
def snap_points(refs, kinds="end,mid,center,intersection", near=None, from_point=None, limit=30):
    objs = _refs(refs)
    want = [k.lower() for k in _list(kinds)]
    bad = [k for k in want if k not in SNAPS]
    if bad or not want:
        _fail("unknown snap kind(s) %s" % ", ".join(bad), "kinds: " + ", ".join(SNAPS))
    if "perpendicular" in want and from_point is None:
        _fail("perpendicular needs from_point", "e.g. from_point='2m,3m'")
    if "nearest" in want and near is None:
        _fail("nearest needs near: the point to snap to the objects", "e.g. near='2m,3m'")
    pn = units.point(near) if near is not None else None
    pf = units.point(from_point) if from_point is not None else None
    edges = []
    for o in objs:
        sh = getattr(o, "Shape", None)
        if sh is None or sh.isNull() or not (sh.Edges or sh.Vertexes):
            _fail("%s has no geometry to snap to" % o.Label)
        edges += [(o, e) for e in sh.Edges]
        if not sh.Edges:
            edges.append((o, sh.Vertexes[0]))
    out, seen = [], set()

    def add(kind, o, p):
        key = (kind, round(p.x, 3), round(p.y, 3), round(p.z, 3))
        if key in seen:
            return False
        seen.add(key)
        out.append({"kind": kind, "ref": o.Label, "point": _xy(p), "_p": p})
        return True
    for o, e in edges:
        if isinstance(e, Part.Vertex):
            add("end", o, e.Point)
            continue
        cname = type(e.Curve).__name__
        if "end" in want:
            for v in e.Vertexes:
                add("end", o, v.Point)
        if "mid" in want and cname != "Circle" or ("mid" in want and not e.isClosed()):
            add("mid", o, e.valueAt((e.FirstParameter + e.LastParameter) / 2))
        if cname in ("Circle", "Ellipse"):
            if "center" in want:
                add("center", o, e.Curve.Center)
            if "quadrant" in want and cname == "Circle":
                c, r = e.Curve.Center, e.Curve.Radius
                for dx, dy in ((1, 0), (0, 1), (-1, 0), (0, -1)):
                    q = c + Vector(dx * r, dy * r, 0)
                    if e.distToShape(Part.Vertex(q))[0] < 1e-6:
                        add("quadrant", o, q)
        if "perpendicular" in want and cname in ("Line", "LineSegment"):
            a, b = e.Vertexes[0].Point, e.Vertexes[-1].Point
            u = b - a
            if u.Length > EPS:
                t = (pf - a).dot(u) / u.Length ** 2
                if -1e-9 <= t <= 1 + 1e-9:
                    add("perpendicular", o, a + u * t)
        if "nearest" in want:
            add("nearest", o, e.distToShape(Part.Vertex(pn))[1][0][0])
    if "intersection" in want:
        for i in range(len(edges)):
            for j in range(i + 1, len(edges)):
                (o1, e1), (o2, e2) = edges[i], edges[j]
                if isinstance(e1, Part.Vertex) or isinstance(e2, Part.Vertex):
                    continue
                try:
                    hits = e1.section(e2).Vertexes
                except Exception:
                    continue
                for v in hits:
                    ends = [x.Point for x in e1.Vertexes + e2.Vertexes]
                    if o1 is o2 and any((v.Point - q).Length < 1e-6 for q in ends):
                        continue                # a polyline's own corners are ends, not crossings
                    if add("intersection", o1, v.Point) and o1 is not o2:
                        out[-1]["ref"] = "%s x %s" % (o1.Label, o2.Label)
    out = [r for r in out if r["kind"] in want]
    if pn is not None:
        out.sort(key=lambda r: (r["_p"] - pn).Length)
    n = max(1, int(limit))
    more = len(out) - n
    out = out[:n]
    for r in out:
        r.pop("_p")
    if not out:
        _fail("no %s points on %s" % ("/".join(want), ", ".join(o.Label for o in objs)),
              "try other kinds (end, mid, center, intersection)")
    lead = out[0]
    return {"id": lead["ref"], "points": out, "summary": "%d snap point(s)%s; first: %s %s at %s" % (
        len(out), " (+%d more, raise limit)" % more if more > 0 else "", lead["kind"], lead["ref"], lead["point"])}


# ------------------------------------------------------------------ 3 shape2d
SHAPES = ("polygon", "ellipse", "point", "arc3", "donut")


@tool("shape2d", "2D shapes: kind=polygon (sides, radius, inscribed), ellipse (rx, ry), point, arc3 (3 points: start, "
      "on-arc, end), donut (radius + inner: a filled ring); at = centre / position")
def shape2d(kind, at="0,0", radius=None, sides=6, inscribed=True, rx=None, ry=None, points=None, inner=None,
            face=False, name=None):
    d = _doc()
    k = str(kind).strip().lower()
    if k not in SHAPES:
        _fail("unknown kind %r" % kind, "kinds: " + ", ".join(SHAPES))
    p = units.point(at)
    fc = _bool(face, "face")
    if k == "polygon":
        n = int(sides)
        if not 3 <= n <= 64:
            _fail("sides must be 3-64", "a hexagon is sides=6")
        if radius is None:
            _fail("polygon needs radius", "e.g. radius=500mm (inscribed=true: to the corners)")
        r = units.length(radius)
        if r <= 0:
            _fail("radius must be positive")
        o = Draft.make_polygon(n, r, _bool(inscribed, "inscribed"), Placement(p, Rotation()), face=fc)
        _label(o, name, "Polygon")
        side = 2 * r * math.sin(math.pi / n) if _bool(inscribed, "inscribed") else 2 * r * math.tan(math.pi / n)
        msg = "%d-sided polygon, side %s" % (n, fl(side))
    elif k == "ellipse":
        if rx is None or ry is None:
            _fail("ellipse needs rx and ry (half-widths)", "e.g. rx=1.2m ry=0.6m")
        a, b = units.length(rx), units.length(ry)
        if a <= 0 or b <= 0:
            _fail("rx and ry must be positive")
        rot = Rotation() if a >= b else Rotation(Vector(0, 0, 1), 90)
        o = Draft.make_ellipse(max(a, b), min(a, b), Placement(p, rot), face=fc)
        _label(o, name, "Ellipse")
        msg = "ellipse %s x %s" % (fl(2 * a), fl(2 * b))
    elif k == "point":
        o = Draft.make_point(p.x, p.y, p.z)
        _label(o, name, "Point")
        msg = "point"
    elif k == "arc3":
        ps = _pts(points)
        if len(ps) != 3:
            _fail("arc3 needs 3 points: start, a point on the arc, end", "e.g. points='0,0; 1m,1m; 2m,0'")
        a, b, c = ps
        if ((b - a).cross(c - a)).Length < 1e-6:
            _fail("the 3 points are in a line", "the middle point must sit off the start-end line")
        o = Draft.make_arc_3points([a, b, c])
        _label(o, name, "Arc")
        p = o.Placement.Base
        msg = "arc radius %s, length %s" % (fl(o.Radius.Value), "%s" % fl(Part.Arc(a, b, c).toShape().Length))
    else:
        if radius is None or inner is None:
            _fail("donut needs radius (outer) and inner", "e.g. radius=150mm inner=100mm; inner=0 is a filled dot")
        r, ri = units.length(radius), units.length(inner)
        if r <= 0 or not 0 <= ri < r:
            _fail("need 0 <= inner < radius")
        outer = Part.Face(Part.Wire(Part.makeCircle(r, p)))
        sh = outer.cut(Part.Face(Part.Wire(Part.makeCircle(ri, p)))) if ri > 0 else outer
        o = d.addObject("Part::Feature", "Donut")
        o.Shape = sh
        _label(o, name, "Donut")
        sp.paint(o, line=(0, 0, 0), fill=(0, 0, 0))
        msg = "filled donut %s outside, %s inside" % (fl(2 * r), fl(2 * ri))
    return {"id": o.Label, "summary": "%s: %s at (%s, %s)" % (o.Label, msg, fl(p.x), fl(p.y))}


# ------------------------------------------------------------------ 4 wire_edit
WIRE_ACTIONS = ("join", "split", "explode", "face", "sketch", "bspline", "heal")


def _line_like(o):
    sh = getattr(o, "Shape", None)
    if sh is None or sh.isNull() or not sh.Edges or sh.Solids:
        _fail("%s is not a line or polyline" % o.Label, "wire_edit works on 2D lines, polylines, arcs and outlines")
    return sh


def _draft_or_shape(d, edges, closed, label):
    if all(type(e.Curve).__name__ in ("Line", "LineSegment") for e in edges):
        w = Part.Wire(Part.__sortEdges__(edges))
        pts = [v.Point for v in w.OrderedVertexes]
        if closed and len(pts) > 2 and (pts[0] - pts[-1]).Length < 1e-6:
            pts = pts[:-1]
        if not closed and w.isClosed():
            closed = True
            pts = pts[:-1] if (pts[0] - pts[-1]).Length < 1e-6 else pts
        o = Draft.make_wire(pts, closed=closed, face=False)
    else:
        o = d.addObject("Part::Feature", "Wire")
        o.Shape = Part.Wire(Part.__sortEdges__(edges))
    o.Label = label
    return o


@tool("wire_edit", "Polyline edits (AutoCAD PEDIT/JOIN/BREAK/EXPLODE): action=join (refs into one polyline), split "
      "(at a point), explode (into single lines), face (closed outline to a filled face), sketch, bspline (smooth "
      "curve through the corners), heal (close gaps up to tolerance)")
def wire_edit(action, refs, at=None, tolerance="1mm", name=None):
    d = _doc()
    act = str(action).strip().lower()
    if act not in WIRE_ACTIONS:
        _fail("unknown action %r" % action, "actions: " + ", ".join(WIRE_ACTIONS))
    objs = _targets(refs)
    for o in objs:
        _line_like(o)
    tol = units.length(tolerance)
    if act == "join":
        if len(objs) < 2:
            _fail("join needs 2+ lines", "e.g. refs='Line,Line001'")
        edges = [e.copy() for o in objs for e in o.Shape.Edges]
        groups = Part.sortEdges(edges, tol) if hasattr(Part, "sortEdges") else [Part.__sortEdges__(edges)]
        if len(groups) != 1:
            _fail("the lines do not meet end to end (%d separate runs)" % len(groups),
                  "move the ends together or raise tolerance (e.g. tolerance=10mm), or heal first")
        pts = _chain_pts(groups[0], tol)
        straight = all(type(e.Curve).__name__ in ("Line", "LineSegment") for e in groups[0])
        closed = (pts[0] - pts[-1]).Length <= tol and len(pts) > 3
        if straight:
            o = Draft.make_wire(pts[:-1] if closed else pts, closed=closed, face=False)
        else:
            o = d.addObject("Part::Feature", "Polyline")
            o.Shape = Part.Wire(groups[0])
        _label(o, name, "Polyline")
        for x in objs:
            d.removeObject(x.Name)
        d.recompute()
        return {"id": o.Label, "summary": "%s: %d lines joined into one %s polyline, length %s" % (
            o.Label, len(objs), "closed" if closed else "open", fl(o.Shape.Length))}
    if act == "split":
        if len(objs) != 1 or at is None:
            _fail("split needs one ref and at: the break point", "e.g. wire_edit action=split refs=Wall-line at='3m,0'")
        o = objs[0]
        p = units.point(at)
        sh = o.Shape
        dist, pairs, _info = sh.distToShape(Part.Vertex(p))
        if dist > max(tol, 1.0):
            _fail("%s is not on %s (%s away)" % (_xy(p), o.Label, fl(dist)), "use snap_points refs=%s kinds=nearest "
                  "near=... to get a point on it" % o.Label)
        q = pairs[0][0]
        pieces = [[], []]
        side = 0
        for e in Part.Wire(Part.__sortEdges__(sh.Edges)).OrderedEdges:
            if side == 0 and e.distToShape(Part.Vertex(q))[0] < 1e-6:
                u = e.Curve.parameter(q)
                if u - e.FirstParameter > 1e-7:
                    pieces[0].append(e.Curve.toShape(e.FirstParameter, u) if hasattr(e.Curve, "toShape") else e)
                if e.LastParameter - u > 1e-7:
                    pieces[1].append(e.Curve.toShape(u, e.LastParameter))
                side = 1
                continue
            pieces[side].append(e)
        pieces = [pc for pc in pieces if pc]
        if len(pieces) < 2:
            _fail("%s is at an end of %s" % (_xy(q), o.Label), "split at a point between the ends")
        made = [_draft_or_shape(d, pc, False, "%s %s" % (o.Label, s)) for pc, s in zip(pieces, ("a", "b"))]
        d.removeObject(o.Name)
        d.recompute()
        return {"id": made[0].Label, "made": [m.Label for m in made], "summary": "split at %s into %s (%s) and %s (%s)"
                % (_xy(q), made[0].Label, fl(made[0].Shape.Length), made[1].Label, fl(made[1].Shape.Length))}
    if act == "explode":
        made = []
        for o in objs:
            for i, e in enumerate(o.Shape.Edges):
                made.append(_draft_or_shape(d, [e], False, "%s seg %d" % (o.Label, i + 1)))
            d.removeObject(o.Name)
        return {"id": made[0].Label, "made": [m.Label for m in made][:30],
                "summary": "exploded into %d single segments" % len(made)}
    if act == "face":
        made = []
        for o in objs:
            w = o.Shape.Wires[0] if o.Shape.Wires else Part.Wire(Part.__sortEdges__(o.Shape.Edges))
            if not w.isClosed():
                _fail("%s is not closed" % o.Label, "close it first (wire_edit action=heal) or join its pieces")
            if "MakeFace" in o.PropertiesList:
                o.MakeFace = True
                made.append(o)
            else:
                f = d.addObject("Part::Feature", "Face")
                f.Shape = Part.Face(w)
                _label(f, name if len(objs) == 1 else None, "%s face" % o.Label)
                made.append(f)
        d.recompute()
        return {"id": made[0].Label, "summary": "filled face%s: %s, area %s" % (
            "s" if len(made) > 1 else "", ", ".join(m.Label for m in made), units.fmt_area(sum(
                m.Shape.Area for m in made)))}
    if act == "sketch":
        sk = Draft.make_sketch(objs, autoconstraints=True, name="Sketch")
        if sk is None:
            _fail("Draft could not turn these into a sketch", "use flat lines/arcs on one plane")
        _label(sk, name, "Sketch")
        d.recompute()
        return {"id": sk.Label, "summary": "%s: %d edges with constraints from %s" % (
            sk.Label, len(sk.Geometry), ", ".join(o.Label for o in objs))}
    if act == "bspline":
        made = []
        for o in objs:
            w = Part.Wire(Part.__sortEdges__(o.Shape.Edges))
            pts = [v.Point for v in w.OrderedVertexes]
            closed = w.isClosed()
            if closed:
                pts = pts[:-1]
            if len(pts) < 3:
                _fail("%s has fewer than 3 corners" % o.Label, "a curve needs 3 or more points")
            b = Draft.make_bspline(pts, closed=closed, face=False)
            _label(b, name if len(objs) == 1 else None, "%s curve" % o.Label)
            made.append(b)
            d.removeObject(o.Name)
        d.recompute()
        return {"id": made[0].Label, "summary": "smooth curve%s through the corners: %s" % (
            "s" if len(made) > 1 else "", ", ".join("%s (%s)" % (m.Label, fl(m.Shape.Length)) for m in made))}
    fixed = []
    for o in objs:
        if Draft.getType(o) != "Wire":
            continue
        pts = list(o.Points)
        keep = [pts[0]] + [q for a, q in zip(pts, pts[1:]) if (q - a).Length > tol]
        n_dup = len(pts) - len(keep)
        if len(keep) > 2 and not o.Closed and (keep[0] - keep[-1]).Length <= tol:
            keep = keep[:-1]
            o.Closed = True
            fixed.append("%s closed" % o.Label)
        if n_dup:
            fixed.append("%s: %d duplicate point(s) removed" % (o.Label, n_dup))
        if keep != pts:
            o.Points = keep
    wires = [o for o in objs if Draft.getType(o) == "Wire" and not o.Closed]
    for a in wires:
        for b in wires:
            if a is b:
                continue
            pa, pb = list(a.Points), list(b.Points)
            ga = a.Placement.multVec(pa[-1])
            gb = b.Placement.multVec(pb[0])
            if 0 < (ga - gb).Length <= tol:
                pb[0] = b.Placement.inverse().multVec(ga)
                b.Points = pb
                fixed.append("gap %s-%s closed (%s)" % (a.Label, b.Label, fl((ga - gb).Length)))
    return {"id": objs[0].Label, "fixed": fixed, "summary": ("healed: " + "; ".join(fixed)) if fixed else
            "nothing to heal within %s" % fl(tol)}


def _chain_pts(edges, tol):
    w = Part.Wire(Part.__sortEdges__(edges)) if all(
        type(e.Curve).__name__ in ("Line", "LineSegment") for e in edges) else None
    if w is not None and len(w.Edges) == len(edges):
        return [v.Point for v in w.OrderedVertexes]
    pts = []
    for e in edges:
        a, b = e.Vertexes[0].Point, e.Vertexes[-1].Point
        if pts and (pts[-1] - a).Length > tol and (pts[-1] - b).Length <= tol:
            a, b = b, a
        if not pts:
            pts.append(a)
        pts.append(b)
    return pts


# ------------------------------------------------------------------ 5 stretch
def _window(v):
    ps = _pts(v) if ";" in str(v) or str(v).strip().startswith("[") else None
    if ps is None:
        nums = [x for x in str(v).split(",") if x.strip()]
        if len(nums) != 4:
            _fail("window needs two corners", "e.g. window='4m,0; 6m,3m' (or 'x1,y1,x2,y2')")
        ps = [units.point(",".join(nums[:2])), units.point(",".join(nums[2:]))]
    if len(ps) != 2:
        _fail("window needs two corners", "e.g. window='4m,0; 6m,3m'")
    a, b = ps
    return min(a.x, b.x), min(a.y, b.y), max(a.x, b.x), max(a.y, b.y)


def _inside(p, w):
    return w[0] - EPS <= p.x <= w[2] + EPS and w[1] - EPS <= p.y <= w[3] + EPS


@tool("stretch", "AutoCAD STRETCH: move every corner inside window 'x1,y1; x2,y2' by offset 'dx,dy' - lines, "
      "polylines, rectangles, walls (their baseline), dimensions and anything wholly inside move; the rest stays")
def stretch(window, offset, refs=None):
    d = _doc()
    w = _window(window)
    off = units.point(offset)
    off.z = 0
    if off.Length < EPS:
        _fail("offset is zero", "e.g. offset='1.2m,0'")
    if refs is not None:
        cands = _targets(refs)
    else:
        cands = [o for o in d.Objects if Draft.getType(o) in ("Wire", "Rectangle", "Circle", "Polygon", "Ellipse",
                                                               "Text", "LinearDimension", "Dimension", "Point",
                                                               "BSpline", "Label") or Draft.getType(o) == "Wall"]
    moved, stretched = [], []
    for o in cands:
        t = Draft.getType(o)
        if t == "Wall":
            base = getattr(o, "Base", None)
            if base is None or Draft.getType(base) not in ("Wire", "Rectangle"):
                continue
            o = base
            t = Draft.getType(o)
        if t == "Rectangle":
            pl = o.Placement
            corners = [pl.multVec(Vector(x, y, 0)) for x, y in ((0, 0), (o.Length.Value, 0),
                                                                (o.Length.Value, o.Height.Value), (0, o.Height.Value))]
            hit = [_inside(p, w) for p in corners]
            if all(hit):
                o.Placement.Base = o.Placement.Base + off
                moved.append(o.Label)
            elif any(hit):
                new = [p + off if h else p for p, h in zip(corners, hit)]
                inv = pl.inverse()
                loc = [inv.multVec(p) for p in new]
                xs, ys = [p.x for p in loc], [p.y for p in loc]
                if max(abs(loc[0].y - loc[1].y), abs(loc[1].x - loc[2].x), abs(loc[2].y - loc[3].y),
                       abs(loc[3].x - loc[0].x)) < 1e-6:
                    o.Placement.Base = pl.multVec(Vector(min(xs), min(ys), 0))
                    o.Length, o.Height = max(xs) - min(xs), max(ys) - min(ys)
                else:
                    wire = Draft.make_wire(new, closed=True, face=getattr(o, "MakeFace", False))
                    wire.Label = o.Label
                    for parent in o.InList:
                        if "Base" in parent.PropertiesList and parent.Base == o:
                            parent.Base = wire
                    d.removeObject(o.Name)
                stretched.append(o.Label if o in d.Objects else wire.Label)
            continue
        if t in ("Wire", "BSpline"):
            pl = o.Placement
            g = [pl.multVec(p) for p in o.Points]
            hit = [_inside(p, w) for p in g]
            if all(hit):
                o.Placement.Base = pl.Base + off
                moved.append(o.Label)
            elif any(hit):
                o.Points = [pl.inverse().multVec(p + off) if h else pl.inverse().multVec(p) for p, h in zip(g, hit)]
                stretched.append("%s (%d of %d corners)" % (o.Label, sum(hit), len(hit)))
            continue
        if t in ("LinearDimension", "Dimension"):
            s, e, dl = Vector(o.Start), Vector(o.End), Vector(o.Dimline)
            hs, he = _inside(s, w), _inside(e, w)
            if hs or he:
                if hs:
                    o.Start = s + off
                if he:
                    o.End = e + off
                if hs and he:
                    o.Dimline = dl + off
                (moved if hs and he else stretched).append(o.Label)
            continue
        sh = getattr(o, "Shape", None)
        bb = sh.BoundBox if sh is not None and not sh.isNull() else None
        if bb is None and hasattr(o, "Placement"):
            p = o.Placement.Base
            bb = FreeCAD.BoundBox(p.x, p.y, p.z, p.x, p.y, p.z)
        if bb is not None and _inside(Vector(bb.XMin, bb.YMin, 0), w) and _inside(Vector(bb.XMax, bb.YMax, 0), w):
            o.Placement.Base = o.Placement.Base + off
            moved.append(o.Label)
    if not moved and not stretched:
        _fail("nothing has a corner inside the window", "the window must cross the corners to move, e.g. the right "
              "end of the plan; window='x1,y1; x2,y2'")
    return {"id": (stretched or moved)[0].split(" (")[0], "stretched": stretched, "moved": moved,
            "summary": "stretched by (%s, %s): %s%s" % (fl(off.x), fl(off.y), ", ".join(stretched) or "nothing",
                                                       "; moved whole: %s" % ", ".join(moved) if moved else "")}


# ------------------------------------------------------------------ 6 boundary
@tool("boundary", "AutoCAD BPOLY: closed outline around a picked point from the lines and walls around it (room "
      "outline from walls, area to hatch); at='x,y'; refs limits the edges used; face=true fills it")
def boundary(at, refs=None, z=None, face=False, name=None):
    d = _doc()
    p = units.point(at)
    if refs is not None:
        objs = _targets(refs)
    else:
        objs = [o for o in d.Objects if (Draft.getType(o) in ("Wire", "Rectangle", "Circle", "Polygon", "Ellipse",
                                                              "BSpline", "Wall", "Structure", "Window", "Door")
                                         or o.TypeId == "Part::Feature")
                and getattr(o, "Shape", None) is not None and not o.Shape.isNull()
                and not o.Label.lower().startswith(("guide", "boundary"))]
    walls = [o for o in objs if o.Shape.Solids]
    zc = units.length(z) if z is not None else (min(o.Shape.BoundBox.ZMin for o in walls) + 1000.0 if walls else 0.0)
    edges = []
    for e in _flat_edges(objs, zc):
        try:
            m = FreeCAD.Matrix()
            m.scale(1, 1, 0)
            edges.append(e.transformGeometry(m).Edges[0] if abs(e.BoundBox.ZLength) > 1e-9 or abs(e.BoundBox.ZMin) > 1e-9
                         else e)
        except Exception:
            pass
    edges = [e for e in edges if e.Length > 1e-6]
    if not edges:
        _fail("no lines or walls to find a boundary in", "draw the outline lines or walls first, or pass refs")
    bb = Part.makeCompound(edges).BoundBox
    if not (bb.XMin - 1 <= p.x <= bb.XMax + 1 and bb.YMin - 1 <= p.y <= bb.YMax + 1):
        _fail("%s is outside every line" % _xy(p), "pick a point inside the room or area")
    big = Part.makePlane(bb.XLength + 2000, bb.YLength + 2000, Vector(bb.XMin - 1000, bb.YMin - 1000, 0))
    try:
        _res, mp = big.generalFuse(edges)
        faces = [f for f in mp[0] if isinstance(f, Part.Face) or f.ShapeType == "Face"] if mp else []
        if not faces:
            faces = big.generalFuse(edges)[0].Faces
    except Exception as e:
        _fail("could not split the plane by the lines: %s" % e, "check the lines are flat")
    pin = Vector(p.x, p.y, 0)
    hits = [f for f in faces if f.isInside(pin, 1e-6, True)]
    edge_touch = lambda f: any(abs(x - y) < 1.0 for x, y in ((f.BoundBox.XMin, big.BoundBox.XMin),
                                                             (f.BoundBox.XMax, big.BoundBox.XMax)))
    hits = [f for f in hits if not edge_touch(f)]
    if not hits:
        _fail("no closed area around %s" % _xy(p), "the lines around the point leave a gap; close it (wire_edit "
              "action=heal) or pick a point inside a closed room")
    f = min(hits, key=lambda x: x.Area)
    ow = f.OuterWire
    straight = all(type(e.Curve).__name__ in ("Line", "LineSegment") for e in ow.Edges)
    fill = _bool(face, "face")
    if straight:
        pts = [v.Point for v in ow.OrderedVertexes]
        o = Draft.make_wire(pts, closed=True, face=fill)
    else:
        o = d.addObject("Part::Feature", "Boundary")
        o.Shape = Part.Face(ow) if fill else ow
    _label(o, name, "Boundary")
    sp.paint(o, line=(0.8, 0.1, 0.1), width=2)
    return {"id": o.Label, "area": round(f.Area / 1e6, 3), "summary": "%s: closed outline around %s, area %s, "
            "perimeter %s (%d sides)" % (o.Label, _xy(p), units.fmt_area(f.Area), fl(ow.Length), len(ow.Edges))}


# ------------------------------------------------------------------ 7 match_props
MATCH = ("layer", "color", "line_width", "text", "dimension", "wall", "style")


def _layer_of(o):
    return next((g for g in _layers(o.Document) if o in g.Group), None)


@tool("match_props", "AutoCAD MATCHPROP: copy properties from source to targets; props = all or a list of layer, "
      "color, line_width, text (size/font), dimension (arrows/decimals), wall (width/height/align), style")
def match_props(source, targets, props="all"):
    d = _doc()
    src = _one(source)
    tgts = [t for t in _targets(targets) if t is not src]
    if not tgts:
        _fail("no targets besides the source", "targets = the objects to change")
    want = list(MATCH) if str(props).strip().lower() == "all" else [p.lower() for p in _list(props)]
    bad = [p for p in want if p not in MATCH]
    if bad:
        _fail("unknown props %s" % ", ".join(bad), "props: all or " + ", ".join(MATCH))
    svo = getattr(src, "ViewObject", None)
    smem = dict(sp._MEM.get((d.Name, src.Name), {}))
    done = {}
    for t in tgts:
        got = []
        tvo = getattr(t, "ViewObject", None)
        if "layer" in want:
            lay = _layer_of(src)
            if lay is not None and t not in lay.Group:
                old = _layer_of(t)
                if old is not None:
                    old.Group = [x for x in old.Group if x is not t]
                lay.Group = lay.Group + [t]
                got.append("layer %s" % lay.Label)
        groups = {"color": (("LineColor", "line"), ("ShapeColor", "fill"), ("TextColor", "text"), ("PointColor", None)),
                  "line_width": (("LineWidth", "width"), ("DrawStyle", "dashed")),
                  "text": (("FontSize", "size"), ("FontName", None), ("Justification", "just"),
                           ("ScaleMultiplier", None), ("LineSpacing", None)),
                  "dimension": (("ArrowTypeStart", None), ("ArrowTypeEnd", None), ("ArrowSizeStart", None),
                                ("ArrowSizeEnd", None), ("Decimals", None), ("ShowUnit", None), ("UnitOverride", None),
                                ("ExtLines", None), ("DimOvershoot", None)),
                  "style": (("AnnotationStyle", "style"),)}
        for g, pairs in groups.items():
            if g not in want:
                continue
            hit = False
            for vp, mk in pairs:
                if svo is not None and tvo is not None and vp in svo.PropertiesList and vp in tvo.PropertiesList:
                    try:
                        setattr(tvo, vp, getattr(svo, vp))
                        hit = True
                    except Exception:
                        pass
                if mk and mk in smem:
                    sp.remember(t, **{mk: smem[mk]})
                    hit = True
            if hit:
                got.append(g)
        if "wall" in want and Draft.getType(src) == "Wall" and Draft.getType(t) == "Wall":
            for prop in ("Width", "Height", "Align", "Offset"):
                if prop in src.PropertiesList and prop in t.PropertiesList:
                    setattr(t, prop, getattr(src, prop))
            got.append("wall %s x %s" % (fl(src.Width.Value), fl(src.Height.Value)))
        if got:
            done[t.Label] = got
    if not done:
        _fail("nothing to copy from %s for %s" % (src.Label, ", ".join(want)),
              "pick props the source has (a wall's wall props, a text's text props, a layer the source is on)")
    return {"id": tgts[0].Label, "changed": done, "summary": "from %s: %s" % (src.Label, "; ".join(
        "%s <- %s" % (k, ", ".join(v)) for k, v in list(done.items())[:8]))}


# ------------------------------------------------------------------ 8 draw_table (+ shared table layout)
def _table_layout(rows, size, widths=None, title=None, header=True):
    """Grid lines and texts of a table, y down from the top-left corner, in the units of size."""
    ncol = max(len(r) for r in rows)
    rows = [r + [""] * (ncol - len(r)) for r in rows]
    pad = size * 0.6
    if widths:
        cw = [units.length(x) if not isinstance(x, (int, float)) else float(x) for x in widths]
        if len(cw) != ncol:
            _fail("col_widths has %d values for %d columns" % (len(cw), ncol))
    else:
        cw = [max(len(r[i]) for r in rows) * size * 0.62 + 2 * pad for i in range(ncol)]
    rh = size * 2.0
    th = size * 2.4 if title else 0.0
    W = sum(cw)
    H = th + rh * len(rows)
    segs = [((0, 0), (W, 0)), ((0, H), (W, H)), ((0, 0), (0, H)), ((W, 0), (W, H))]
    texts = []
    if title:
        segs.append(((0, th), (W, th)))
        texts.append((W / 2, th * 0.68, title, size * 1.15, "middle", True))
    for i in range(1, len(rows)):
        segs.append(((0, th + rh * i), (W, th + rh * i)))
    x = 0.0
    for j, w in enumerate(cw):
        if j:
            segs.append(((x, th), (x, H)))
        for i, r in enumerate(rows):
            texts.append((x + pad, th + rh * i + rh * 0.68, r[j], size, "start", header and i == 0))
        x += w
    return segs, texts, W, H


def _svg_text(x, y, s, size, anchor="start", bold=False, color="#000000"):
    return ('<text x="%.3f" y="%.3f" font-size="%.3f" font-family="%s" text-anchor="%s" fill="%s"%s>%s</text>' % (
        x, y, size, sp.FONT, anchor, color, ' font-weight="bold"' if bold else "", escape(str(s))))


def _layout_svg(segs, texts, lw=0.25):
    d = " ".join("M %.3f %.3f L %.3f %.3f" % (a[0], a[1], b[0], b[1]) for a, b in segs)
    out = ['<path d="%s" fill="none" stroke="#000000" stroke-width="%.2f"/>' % (d, lw)] if segs else []
    out += [_svg_text(x, y, s, sz, an, b) for x, y, s, sz, an, b in texts if str(s)]
    return "\n".join(out)


def _symbol(d, page, body, w, h, center, label):
    v = d.addObject("TechDraw::DrawViewSymbol", "Symbol")
    v.Symbol = ('<svg xmlns="http://www.w3.org/2000/svg" version="1.1" width="%.4f" height="%.4f" '
                'viewBox="0 0 %.4f %.4f">\n%s\n</svg>' % (w * sp.PX_MM, h * sp.PX_MM, w, h, body))
    page.addView(v)
    if "ScaleType" in v.PropertiesList:
        v.ScaleType = "Custom"
    v.Scale = 1.0
    v.X, v.Y = center
    v.Caption = ""
    v.Label = label
    return v


def _page_at(page, at, w, h, default="top-left"):
    """Top-left corner 'x,y' on the paper (mm from the bottom-left) -> view centre."""
    W, H = _paper(page)
    if at is None:
        x0, y0 = (25.0, H - 15.0) if default == "top-left" else (W - 15.0 - w, H - 15.0)
    else:
        p = units.point(at)
        x0, y0 = p.x, p.y
    if x0 < -1 or y0 > H + 1 or x0 + w > W + 1 or y0 - h < -1:
        _fail("a %s x %s mm item at %g,%g does not fit the %g x %g mm paper" % (
            round(w, 1), round(h, 1), round(x0, 1), round(y0, 1), W, H),
            "at = its top-left corner in paper mm from the bottom-left, e.g. at='25,280'")
    return x0 + w / 2.0, y0 - h / 2.0


def _model_table(d, rows, p, size, widths, title, header, label):
    segs, texts, W, H = _table_layout(rows, size, widths, title, header)
    grp = d.addObject("App::DocumentObjectGroup", "Table")
    _label(grp, label, "Table")
    edges = [Part.makeLine(Vector(p.x + a[0], p.y - a[1], p.z), Vector(p.x + b[0], p.y - b[1], p.z)) for a, b in segs]
    g = d.addObject("Part::Feature", "TableGrid")
    g.Shape = Part.makeCompound(edges)
    g.Label = "%s grid" % grp.Label
    sp.paint(g, line=(0.1, 0.1, 0.1), width=1.5)
    grp.addObject(g)
    for x, y, s, sz, an, b in texts:
        if not str(s):
            continue
        t = _text(d, [str(s)], Vector(p.x + x, p.y - y, p.z), sz, "%s cell" % grp.Label)
        sp.remember(t, just={"middle": "Center", "end": "Right"}.get(an, "Left"), size=sz)
        vo = getattr(t, "ViewObject", None)
        if vo is not None and "Justification" in vo.PropertiesList:
            try:
                vo.Justification = {"middle": "Center", "end": "Right"}.get(an, "Left")
            except Exception:
                pass
        grp.addObject(t)
    return grp, W, H


@tool("draw_table", "Table from rows (JSON list of lists or 'a|b|c; d|e|f'): on the model at a point (notes, legend, "
      "area table, door/window legend) or on a drawing page (page=<label>); borders, col_widths, text_size, title")
def draw_table(rows, at=None, page=None, col_widths=None, text_size=None, title=None, header=True, name=None):
    d = _doc()
    rs = _rows(rows)
    hdr = _bool(header, "header")
    widths = _list(col_widths) if col_widths is not None else None
    if page is not None:
        pg = _page(page)
        size = units.length(text_size) if text_size is not None else 3.0
        segs, texts, W, H = _table_layout(rs, size, widths, title, hdr)
        c = _page_at(pg, at, W, H)
        v = _symbol(d, pg, _layout_svg(segs, texts), W, H, c, name or (title or "Table"))
        return {"id": v.Label, "summary": "%s on %s: %d rows x %d columns, %s x %s mm, top-left at %g,%g mm" % (
            v.Label, pg.Label, len(rs), max(len(r) for r in rs), round(W, 1), round(H, 1), round(c[0] - W / 2, 1),
            round(c[1] + H / 2, 1))}
    size = units.length(text_size) if text_size is not None else _font(d) * 0.8
    p = units.point(at or "0,0")
    grp, W, H = _model_table(d, rs, p, size, widths, title, hdr, name)
    return {"id": grp.Label, "summary": "%s: %d rows x %d columns, %s x %s, top-left at (%s, %s), text %s" % (
        grp.Label, len(rs), max(len(r) for r in rs), fl(W), fl(H), fl(p.x), fl(p.y), fl(size))}


# ------------------------------------------------------------------ 9 text3d
TEXT_MODES = ("outline", "extrude", "emboss", "engrave")


def _font_file(font):
    if font:
        f = os.path.expanduser(str(font))
        if os.path.exists(f):
            return f
        for base in ("/System/Library/Fonts/Supplemental", "/System/Library/Fonts", "/Library/Fonts",
                     os.path.expanduser("~/Library/Fonts"), os.path.join(FreeCAD.getResourceDir(), "fonts")):
            for ext in ("", ".ttf", ".otf", ".ttc"):
                q = os.path.join(base, str(font) + ext)
                if os.path.exists(q):
                    return q
        _fail("font %r not found" % font, "give a .ttf path or a name like Arial, 'Arial Bold', DejaVuSans")
    for q in ("/System/Library/Fonts/Supplemental/Arial.ttf", os.path.join(FreeCAD.getResourceDir(), "fonts",
                                                                            "DejaVuSans.ttf"),
              "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"):
        if os.path.exists(q):
            return q
    _fail("no font file found", "give font=<path to a .ttf>")


@tool("text3d", "Text as geometry: mode=outline (flat letter outlines for plans/signage), extrude (3D letters depth "
      "high), emboss or engrave on target's top face at 'x,y' (product labels, nameplates); size = letter height")
def text3d(text, at="0,0", size="100mm", mode="outline", depth=None, target=None, font=None, rotation="0",
           name=None):
    d = _doc()
    s = str(text or "")
    if not s.strip():
        _fail("give the text", "e.g. text3d text='VILLA 12' size=150mm mode=extrude depth=20mm")
    m = str(mode).strip().lower()
    if m not in TEXT_MODES:
        _fail("unknown mode %r" % mode, "modes: " + ", ".join(TEXT_MODES))
    h = units.length(size)
    if h <= 0:
        _fail("size must be positive")
    p = units.point(at)
    tg = None
    if m in ("emboss", "engrave"):
        if target is None:
            _fail("%s needs target: the solid to put the text on" % m, "e.g. target=Nameplate")
        tg = _one(target)
        if not getattr(tg, "Shape", None) or not tg.Shape.Solids:
            _fail("%s is not a solid" % tg.Label, "emboss/engrave works on solids")
        if len(str(at).split(",")) < 3:
            p.z = tg.Shape.BoundBox.ZMax
    ss = Draft.make_shapestring(s, _font_file(font), h)
    ss.Placement = Placement(p, Rotation(Vector(0, 0, 1), units.angle(rotation)))
    d.recompute()
    if ss.Shape.isNull() or not ss.Shape.Faces:
        _fail("the font gave no letter shapes for %r" % s, "try another font")
    bb = ss.Shape.BoundBox
    if m == "outline":
        _label(ss, name, "Text %s" % s[:20])
        return {"id": ss.Label, "summary": "%s: '%s' outlines %s high, %s long at (%s, %s)" % (
            ss.Label, s, fl(h), fl(bb.XLength), fl(p.x), fl(p.y))}
    dp = units.length(depth) if depth is not None else h * 0.15
    if dp <= 0:
        _fail("depth must be positive")
    ex = d.addObject("Part::Extrusion", "TextSolid")
    ex.Base = ss
    ex.DirMode = "Custom"
    ex.Dir = Vector(0, 0, -1 if m == "engrave" else 1)
    ex.LengthFwd = dp
    ex.Solid = True
    d.recompute()
    if m == "extrude":
        _label(ex, name, "Text %s" % s[:20])
        ss.Visibility = False
        return {"id": ex.Label, "summary": "%s: 3D letters '%s' %s high, %s deep, %s long" % (
            ex.Label, s, fl(h), fl(dp), fl(bb.XLength))}
    tb = tg.Shape.BoundBox
    if bb.XMin < tb.XMin - 1 or bb.XMax > tb.XMax + 1 or bb.YMin < tb.YMin - 1 or bb.YMax > tb.YMax + 1:
        _fail("the text (%s long) runs off %s" % (fl(bb.XLength), tg.Label), "make size smaller or move at; the "
              "top face spans x %s..%s, y %s..%s" % (fl(tb.XMin), fl(tb.XMax), fl(tb.YMin), fl(tb.YMax)))
    op = d.addObject("Part::Cut" if m == "engrave" else "Part::Fuse", "Engraved" if m == "engrave" else "Embossed")
    op.Base = tg
    op.Tool = ex
    if m == "emboss" and "Refine" in op.PropertiesList:
        op.Refine = False
    _label(op, name, "%s %s" % (tg.Label, "engraved" if m == "engrave" else "embossed"))
    d.recompute()
    tg.Visibility = False
    ex.Visibility = False
    ss.Visibility = False
    dv = op.Shape.Volume - tg.Shape.Volume
    return {"id": op.Label, "summary": "%s: '%s' %s %s deep into %s (%s high letters, volume %+.0f mm3)" % (
        op.Label, s, m + "d", fl(dp), tg.Label, fl(h), dv)}


# ------------------------------------------------------------------ 10 block_attributes
def _block(d, name):
    _g, defs = _blocks(d)
    b = next((x for x in defs if x.Label == str(name or "").strip()), None)
    if b is None:
        _fail("no block %r" % name, "blocks: %s (make one with block action=save)" % (
            ", ".join(x.Label for x in defs) or "none yet"))
    return b


def _attr_defs(b):
    return json.loads(b.AIAttrs) if "AIAttrs" in b.PropertiesList and b.AIAttrs else {}


def _instances(d, b):
    return [o for o in d.Objects if o.TypeId == "App::Link" and o.LinkedObject == b]


def _attr_values(inst, defs):
    return {t: (getattr(inst, "Attr_" + t) if "Attr_" + t in inst.PropertiesList else defs[t].get("default", ""))
            for t in defs}


def _attr_texts(d, inst, defs, size):
    vals = _attr_values(inst, defs)
    old = json.loads(inst.AIAttrTexts) if "AIAttrTexts" in inst.PropertiesList and inst.AIAttrTexts else {}
    keep = {}
    for tag, spec in defs.items():
        loc = units.point(spec.get("at", "0,0"))
        p = inst.Placement.multVec(loc)
        t = d.getObject(old.get(tag, "")) if old.get(tag) else None
        if t is None:
            t = _text(d, [str(vals[tag])], p, float(spec.get("size") or size), "%s %s" % (inst.Label, tag))
            _anno(d).addObject(t)
        else:
            t.Text = [str(vals[tag])]
            t.Placement = Placement(p, Rotation())
        keep[tag] = t.Name
    if "AIAttrTexts" not in inst.PropertiesList:
        inst.addProperty("App::PropertyString", "AIAttrTexts", "Attributes", "texts showing the attribute values")
    inst.AIAttrTexts = json.dumps(keep)


@tool("block_attributes", "Block attributes (ATTDEF/ATTEXT): action=define tags on a block (each with a position and "
      "default), set values on one instance (shown as text), list them, or table them on the model/page")
def block_attributes(action, block=None, tags=None, instance=None, values=None, at=None, page=None, size=None):
    d = _doc()
    act = str(action).strip().lower()
    if act not in ("define", "set", "list", "table"):
        _fail("action must be define, set, list or table")
    if act == "set":
        if instance is None or values is None:
            _fail("set needs instance (a block reference) and values", "e.g. instance='Door ref' values='{\"MARK\":\"D3\"}'")
        inst = _one(instance)
        if inst.TypeId != "App::Link" or inst.LinkedObject is None:
            _fail("%s is not a block reference" % inst.Label, "insert one with block action=insert")
        b = inst.LinkedObject
        defs = _attr_defs(b)
        if not defs:
            _fail("block %s has no attributes" % b.Label, "define them: block_attributes action=define block=%s "
                  "tags=MARK,TYPE" % b.Label)
        vals = _jobj(values, "values")
        bad = [k for k in vals if k not in defs]
        if bad:
            _fail("unknown tag(s) %s" % ", ".join(bad), "tags of %s: %s" % (b.Label, ", ".join(defs)))
        for k, v in vals.items():
            prop = "Attr_" + k
            if prop not in inst.PropertiesList:
                inst.addProperty("App::PropertyString", prop, "Attributes", "block attribute %s" % k)
            setattr(inst, prop, str(v))
        _attr_texts(d, inst, defs, units.length(size) if size is not None else _font(d) * 0.6)
        return {"id": inst.Label, "summary": "%s: %s" % (inst.Label, ", ".join(
            "%s=%s" % kv for kv in _attr_values(inst, defs).items()))}
    b = _block(d, block)
    defs = _attr_defs(b)
    if act == "define":
        if tags is None:
            _fail("define needs tags", "tags='MARK,TYPE' or JSON '{\"MARK\": {\"at\": \"0,300\", \"default\": \"D?\"}}'")
        tsz = units.length(size) if size is not None else _font(d) * 0.6
        if isinstance(tags, str) and tags.strip().startswith("{"):
            spec = _jobj(tags, "tags")
        else:
            sbb = Part.getShape(b).BoundBox
            spec = {t: {"at": "%g,%g" % (sbb.XMin, sbb.YMax + tsz * (1.6 + 1.5 * i))} for i, t in enumerate(_list(tags))}
        for t, sv in spec.items():
            if not re.match(r"^[A-Za-z_]\w*$", t):
                _fail("tag %r must be one word (letters, digits, _)" % t)
            sv = sv if isinstance(sv, dict) else {"default": str(sv)}
            sv.setdefault("at", "0,0")
            sv.setdefault("default", "")
            units.point(sv["at"])
            defs[t] = sv
        if "AIAttrs" not in b.PropertiesList:
            b.addProperty("App::PropertyString", "AIAttrs", "Attributes", "attribute tags of this block (JSON)")
        b.AIAttrs = json.dumps(defs)
        for inst in _instances(d, b):
            _attr_texts(d, inst, defs, tsz)
        return {"id": b.Label, "summary": "block %s attributes: %s (%d instance(s) show them)" % (
            b.Label, ", ".join("%s (default '%s')" % (t, s["default"]) for t, s in defs.items()), len(_instances(d, b)))}
    if not defs:
        _fail("block %s has no attributes" % b.Label, "define them first: action=define tags=...")
    insts = _instances(d, b)
    rows = [["Instance"] + list(defs)] + [[i.Label] + [str(v) for v in _attr_values(i, defs).values()] for i in insts]
    if act == "list":
        return {"id": b.Label, "rows": rows[:50], "summary": "%s: %d instance(s); %s" % (b.Label, len(insts), "; ".join(
            "%s: %s" % (r[0], ", ".join(r[1:])) for r in rows[1:8]))}
    res = draw_table.__wrapped__(json.dumps(rows), at=at, page=page, title="%s attributes" % b.Label, text_size=size)
    res["summary"] = "attribute table of %s (%d instances): %s" % (b.Label, len(insts), res["summary"])
    return res


# ------------------------------------------------------------------ 11 field_text
_FIELD = re.compile(r"\{([^{}]+)\}")


def _field_expr(tpl, d):
    """'Area: {Living.Area:m2}' -> FreeCAD expression string; checks objects and properties exist."""
    parts, pos = [], 0
    for m in _FIELD.finditer(tpl):
        if m.start() > pos:
            parts.append("<<%s>>" % tpl[pos:m.start()].replace(">>", ""))
        body = m.group(1).strip()
        if body.startswith("="):
            parts.append("str(%s)" % body[1:])
        elif body.lower() == "date":
            parts.append("<<%s>>" % datetime.date.today().isoformat())
        else:
            ref, _, fmt = body.partition(":")
            on, _, prop = ref.rpartition(".")
            if not on or not prop:
                _fail("field {%s} must be {Object.Property}" % body, "e.g. {Living.Area:m2} or {Wall.Height:m}")
            o = _one(on)
            if prop not in o.PropertiesList:
                _fail("%s has no property %s" % (o.Label, prop), "properties: %s" % ", ".join(
                    p for p in o.PropertiesList if not p.startswith(("Expression", "Label2")))[:300])
            src = "<<%s>>.%s" % (o.Label, prop) if not re.match(r"^\w+$", o.Label) else "%s.%s" % (o.Label, prop)
            fmt = fmt.strip().lower()
            if fmt in ("m2", "sqm"):
                parts.append("str(round(%s / 1e4 mm^2) / 100)" % src)
            elif fmt == "ft2":
                parts.append("str(round(%s / 929.0304 mm^2) / 100)" % src)
            elif fmt == "m":
                parts.append("str(round(%s / 10 mm) / 100)" % src)
            elif fmt == "mm":
                parts.append("str(round(%s / 1 mm))" % src)
            elif fmt:
                _fail("unknown field format %r" % fmt, "formats: m2, ft2, m, mm (or none for the raw value)")
            else:
                parts.append("str(%s)" % src)
        pos = m.end()
    if pos < len(tpl):
        parts.append("<<%s>>" % tpl[pos:])
    if not any(p.startswith("str(") for p in parts):
        _fail("no {Object.Property} field in %r" % tpl, "e.g. text='Area: {Living.Area:m2} m2'")
    return " + ".join(parts)


def _field_value(tpl, d):
    """Evaluate a template once (for title block fields)."""
    def rep(m):
        body = m.group(1).strip()
        if body.lower() == "date":
            return datetime.date.today().isoformat()
        ref, _, fmt = body.partition(":")
        on, _, prop = ref.rpartition(".")
        if not on or not prop:
            _fail("field {%s} must be {Object.Property}" % body)
        o = _one(on)
        if prop not in o.PropertiesList:
            _fail("%s has no property %s" % (o.Label, prop))
        v = getattr(o, prop)
        x = float(getattr(v, "Value", v)) if isinstance(getattr(v, "Value", v), (int, float)) else None
        f = fmt.strip().lower()
        if x is not None and f in ("m2", "sqm"):
            return "%.2f" % (x / 1e6)
        if x is not None and f == "m":
            return "%.2f" % (x / 1000)
        if x is not None and f == "mm":
            return "%d" % round(x)
        return str(v)
    return _FIELD.sub(rep, tpl)


@tool("field_text", "Text that updates itself from a property: text='Area: {Living.Area:m2} m2' (formats m2, ft2, m, "
      "mm; {date}) placed at 'x,y'; page=<label> field=<title block key> fills a title block field instead; "
      "action=refresh re-reads page fields")
def field_text(text=None, at="0,0", size=None, page=None, field=None, action="add", name=None):
    d = _doc()
    act = str(action).strip().lower()
    if act == "refresh":
        n = 0
        for pg in _pages(d):
            tpl = pg.Template
            if tpl is None or "AIFields" not in tpl.PropertiesList:
                continue
            et = dict(tpl.EditableTexts)
            for k, t in json.loads(tpl.AIFields or "{}").items():
                et[k] = _field_value(t, d)
                n += 1
            tpl.EditableTexts = et
        return {"id": "fields", "summary": "%d title block field(s) re-read (model texts update by themselves)" % n}
    if act != "add":
        _fail("action must be add or refresh")
    tpl_s = str(text or "")
    if page is not None:
        pg = _page(page)
        et = dict(pg.Template.EditableTexts)
        if field not in et:
            _fail("title block of %s has no field %r" % (pg.Label, field), "fields: " + ", ".join(sorted(et)))
        val = _field_value(tpl_s, d)
        et[field] = val
        pg.Template.EditableTexts = et
        t = pg.Template
        if "AIFields" not in t.PropertiesList:
            t.addProperty("App::PropertyString", "AIFields", "AI", "title block fields read from the model")
        f = json.loads(t.AIFields or "{}")
        f[field] = tpl_s
        t.AIFields = json.dumps(f)
        return {"id": pg.Label, "summary": "%s title block %s = '%s' (from %s; field_text action=refresh re-reads it)"
                % (pg.Label, field, val, tpl_s)}
    expr = _field_expr(tpl_s, d)
    p = units.point(at)
    sz = units.length(size) if size is not None else _font(d) * 0.7
    t = _text(d, ["..."], p, sz, "field")
    t.setExpression("Text", expr)
    d.recompute()
    if "Invalid" in t.State or not t.Text or "..." == t.Text[0]:
        msg = t.getStatusString() if hasattr(t, "getStatusString") else ""
        _fail("the field did not evaluate: %s" % msg, "check the object labels and property names in %s" % tpl_s)
    _label(t, name, "Field")
    _anno(d).addObject(t)
    return {"id": t.Label, "summary": "%s at (%s, %s) reads '%s' and updates with the model" % (
        t.Label, fl(p.x), fl(p.y), t.Text[0])}


# ------------------------------------------------------------------ 12 text_replace
def _text_slots(d, scope):
    """(object, getter, setter, kind) for every editable text in scope."""
    out = []
    for o in d.Objects:
        t = Draft.getType(o)
        tid = o.TypeId
        if scope in ("all", "texts") and t == "Text":
            if o.ExpressionEngine:
                continue
            out.append((o, lambda o=o: "\n".join(o.Text), lambda v, o=o: setattr(o, "Text", v.split("\n")), "text"))
        elif scope in ("all", "labels") and t == "Label":
            for prop in ("Text", "CustomText"):
                if prop in o.PropertiesList:
                    out.append((o, lambda o=o, p=prop: "\n".join(getattr(o, p)),
                                lambda v, o=o, p=prop: setattr(o, p, v.split("\n")), "label"))
        elif scope in ("all", "texts") and t == "ShapeString":
            out.append((o, lambda o=o: o.String, lambda v, o=o: setattr(o, "String", v), "shapestring"))
        elif scope in ("all", "pages") and tid == "TechDraw::DrawViewAnnotation":
            out.append((o, lambda o=o: "\n".join(o.Text), lambda v, o=o: setattr(o, "Text", v.split("\n")), "page note"))
        elif scope in ("all", "pages") and tid == "TechDraw::DrawRichAnno":
            out.append((o, lambda o=o: o.AnnoText, lambda v, o=o: setattr(o, "AnnoText", v), "page note"))
        elif scope in ("all", "pages") and tid == "TechDraw::DrawSVGTemplate":
            for k in dict(o.EditableTexts):
                def g(o=o, k=k):
                    return dict(o.EditableTexts)[k]

                def s(v, o=o, k=k):
                    et = dict(o.EditableTexts)
                    et[k] = v
                    o.EditableTexts = et
                out.append((o, g, s, "title block %s" % k))
        elif scope in ("all", "pages") and tid == "TechDraw::DrawViewSymbol":
            out.append((o, lambda o=o: o.Symbol, lambda v, o=o: setattr(o, "Symbol", v), "page sheet"))
    return out


@tool("text_replace", "Find and replace text across notes, labels, title blocks and drawing pages ('BED ROOM' -> "
      "'BEDROOM'); scope all|texts|labels|pages; regex=true for patterns; dry_run=true only counts")
def text_replace(find, replace, scope="all", case=True, regex=False, whole_word=False, dry_run=False):
    d = _doc()
    sc = str(scope).strip().lower()
    if sc not in ("all", "texts", "labels", "pages"):
        _fail("scope must be all, texts, labels or pages")
    f = str(find or "")
    if not f:
        _fail("give the text to find")
    pat = f if _bool(regex, "regex") else re.escape(f)
    if _bool(whole_word, "whole_word"):
        pat = r"\b%s\b" % pat
    try:
        rx = re.compile(pat, 0 if _bool(case, "case") else re.I)
    except re.error as e:
        _fail("bad pattern: %s" % e)
    rep = str(replace if replace is not None else "")
    hits, n = [], 0
    for o, get, put, kind in _text_slots(d, sc):
        s = get()
        if kind == "page sheet":
            def sub(m):
                return m.group(1) + rx.sub(escape(rep) if not _bool(regex, "regex") else rep, m.group(2)) + m.group(3)
            k = sum(len(rx.findall(m.group(2))) for m in re.finditer(r"(<text[^>]*>)([^<]*)(</text>)", s))
            new = re.sub(r"(<text[^>]*>)([^<]*)(</text>)", sub, s) if k else s
        else:
            new, k = rx.subn(rep, s)
        if k:
            n += k
            hits.append("%s (%s, %d)" % (o.Label, kind, k))
            if not _bool(dry_run, "dry_run"):
                put(new)
    if not n:
        _fail("%r not found in %s" % (f, sc), "check spelling/case (case=false ignores case) or widen scope=all")
    return {"id": hits[0].split(" (")[0], "count": n, "where": hits[:30], "summary": "%s %d match(es) of %r in %d "
            "place(s): %s" % ("would replace" if _bool(dry_run, "dry_run") else "replaced", n, f, len(hits),
                              ", ".join(hits[:8]))}


# ------------------------------------------------------------------ 13 purge
PURGE = ("layers", "blocks", "groups", "links", "helpers")
_HELPER_WORDS = ("region", "helper", "break line", "tmp", "temp", "scratch")


@tool("purge", "Clean up (AutoCAD PURGE): remove unused layers, blocks with no references, empty groups, broken links "
      "and orphan hidden helper objects; what=all or a list; dry_run=true only reports")
def purge(what="all", dry_run=False):
    d = _doc()
    want = list(PURGE) if str(what).strip().lower() == "all" else [w.lower() for w in _list(what)]
    bad = [w for w in want if w not in PURGE]
    if bad:
        _fail("unknown kind(s) %s" % ", ".join(bad), "what: all or " + ", ".join(PURGE))
    gone = {k: [] for k in want}
    if "links" in want:
        for o in d.Objects:
            if o.TypeId == "App::Link" and (o.LinkedObject is None or "Invalid" in o.State):
                gone["links"].append(o)
    if "blocks" in want:
        g, defs = _blocks(d)
        for b in defs:
            if not [x for x in b.InList if x.TypeId == "App::Link" and x not in gone.get("links", [])]:
                gone["blocks"].append(b)
    if "layers" in want:
        for lay in _layers(d):
            if not lay.Group:
                gone["layers"].append(lay)
    if "helpers" in want:
        for o in d.Objects:
            if (o.TypeId == "Part::Feature" and not o.InList and not getattr(o, "Visibility", True)
                    and any(w in o.Label.lower() for w in _HELPER_WORDS)):
                gone["helpers"].append(o)
    dry = _bool(dry_run, "dry_run")
    removed = set()

    def kill(o):
        if o.Name in removed:
            return
        if o.TypeId == "App::Part" or o.isDerivedFrom("App::DocumentObjectGroup"):
            for c in list(o.Group):
                kill(c)
        removed.add(o.Name)
        if not dry:
            d.removeObject(o.Name)
    for k in ("links", "blocks", "layers", "helpers"):
        for o in gone.get(k, []):
            kill(o)
    if "groups" in want:
        changed = True
        while changed:
            changed = False
            for o in list(d.Objects):
                if o.Name in removed or o.TypeId != "App::DocumentObjectGroup" or Draft.getType(o) == "LayerContainer":
                    continue
                if not [c for c in o.Group if c.Name not in removed]:
                    gone["groups"].append(o)
                    kill(o)
                    changed = True
    labels = {k: [o.Label if dry else o.Label for o in v] for k, v in gone.items() if v}
    total = sum(len(v) for v in labels.values())
    if not total:
        return {"id": "purge", "summary": "nothing to purge (%s)" % ", ".join(want), "removed": {}}
    return {"id": "purge", "removed": {k: v[:20] for k, v in labels.items()}, "summary": "%s %d item(s): %s" % (
        "would remove" if dry else "removed", total, "; ".join("%s: %s" % (k, ", ".join(v[:6])) for k, v in
                                                               labels.items()))}


# ------------------------------------------------------------------ 14 legend
# symbol primitives in a 1 x 1 box centred on 0,0: ("c", x, y, r) circle, ("l", [(x, y), ...]) polyline, ("t", text)
SYMBOLS = {
    "socket": [("c", 0, 0, 0.35), ("l", [(-0.35, 0), (0.35, 0)]), ("l", [(0, 0.35), (0, 0.5)])],
    "switch": [("c", 0, 0, 0.18), ("l", [(0.13, 0.13), (0.45, 0.45), (0.55, 0.35)])],
    "light": [("c", 0, 0, 0.4), ("l", [(-0.28, -0.28), (0.28, 0.28)]), ("l", [(-0.28, 0.28), (0.28, -0.28)])],
    "downlight": [("c", 0, 0, 0.2)],
    "pendant": [("c", 0, 0, 0.4), ("c", 0, 0, 0.12)],
    "fan": [("c", 0, 0, 0.2)] + [("l", [(0.2 * math.cos(a), 0.2 * math.sin(a)), (0.5 * math.cos(a), 0.5 * math.sin(a))])
                                 for a in (0.35, 1.92, 3.49, 5.06)],
    "exhaust": [("l", [(-0.4, -0.4), (0.4, -0.4), (0.4, 0.4), (-0.4, 0.4), (-0.4, -0.4)]),
                ("l", [(-0.4, -0.4), (0.4, 0.4)]), ("l", [(-0.4, 0.4), (0.4, -0.4)])],
    "db": [("l", [(-0.45, -0.25), (0.45, -0.25), (0.45, 0.25), (-0.45, 0.25), (-0.45, -0.25)]),
           ("l", [(-0.45, -0.25), (0.45, 0.25)])],
    "ac": [("l", [(-0.5, -0.2), (0.5, -0.2), (0.5, 0.2), (-0.5, 0.2), (-0.5, -0.2)]), ("t", "AC")],
    "tv": [("l", [(-0.4, -0.25), (0.4, -0.25), (0.4, 0.25), (-0.4, 0.25), (-0.4, -0.25)]), ("t", "TV")],
    "data": [("l", [(-0.3, -0.3), (0.3, -0.3), (0, 0.3), (-0.3, -0.3)])],
    "tap": [("c", 0, 0, 0.15), ("l", [(0, 0.15), (0, 0.45)])],
    "cold": [("l", [(-0.5, 0), (0.5, 0)])],
    "hot": [("l", [(-0.5, 0), (-0.25, 0)]), ("l", [(-0.1, 0), (0.15, 0)]), ("l", [(0.3, 0), (0.5, 0)])],
    "drain": [("l", [(-0.5, 0), (0.5, 0)]), ("l", [(0.3, 0.12), (0.5, 0), (0.3, -0.12)])],
    "floor_trap": [("c", 0, 0, 0.3), ("l", [(-0.21, -0.21), (0.21, 0.21)]), ("l", [(-0.21, 0.21), (0.21, -0.21)]),
                   ("c", 0, 0, 0.12)],
    "wc": [("l", [(-0.3, 0.5), (0.3, 0.5), (0.3, 0.3), (-0.3, 0.3), (-0.3, 0.5)]), ("c", 0, -0.1, 0.32)],
    "basin": [("l", [(-0.45, -0.3), (0.45, -0.3), (0.45, 0.3), (-0.45, 0.3), (-0.45, -0.3)]), ("c", 0, 0, 0.18)],
    "shower": [("l", [(-0.45, -0.45), (0.45, -0.45), (0.45, 0.45), (-0.45, 0.45), (-0.45, -0.45)]),
               ("l", [(-0.45, -0.45), (0.45, 0.45)]), ("c", 0.25, 0.25, 0.08)],
    "water_heater": [("c", 0, 0, 0.4), ("t", "WH")],
}
NAMES = {"socket": "Power socket", "switch": "Switch", "light": "Light point", "downlight": "Downlight",
         "pendant": "Pendant light", "fan": "Ceiling fan", "exhaust": "Exhaust fan", "db": "Distribution board",
         "ac": "AC point", "tv": "TV point", "data": "Data / phone", "tap": "Tap", "cold": "Cold water line",
         "hot": "Hot water line", "drain": "Drain line", "floor_trap": "Floor trap", "wc": "WC", "basin": "Wash basin",
         "shower": "Shower", "water_heater": "Water heater"}
_LABEL_KIND = (("socket", "socket"), ("switch", "switch"), ("downlight", "downlight"), ("pendant", "pendant"),
               ("ceiling fan", "fan"), ("exhaust", "exhaust"), ("light", "light"), ("cold", "cold"), ("hot", "hot"),
               ("drain", "drain"), ("soil", "drain"), ("water heater", "water_heater"), ("trap", "floor_trap"),
               ("wc", "wc"), ("basin", "basin"), ("shower", "shower"), ("distribution", "db"), ("tap", "tap"))


def _legend_items(items, refs):
    out = []
    if items is not None:
        raw = items
        if isinstance(items, str) and items.strip().startswith("["):
            try:
                raw = json.loads(items)
            except ValueError as e:
                _fail("items is not valid JSON: %s" % e)
        raw = raw if isinstance(raw, list) else _list(raw)
        for it in raw:
            k, txt = (it.get("symbol"), it.get("text")) if isinstance(it, dict) else (str(it).strip(), None)
            k = str(k or "").strip().lower().replace(" ", "_")
            if k.startswith("hatch:"):
                pat = k[6:]
                if pat not in PATTERNS:
                    _fail("unknown hatch %r" % pat, "hatches: " + ", ".join(PATTERNS))
                out.append(("hatch", pat, txt or PATTERNS[pat]))
            elif k in SYMBOLS:
                out.append(("sym", k, txt or NAMES[k]))
            else:
                _fail("unknown legend symbol %r" % k, "symbols: %s; hatches as hatch:<name> (%s)" % (
                    ", ".join(SYMBOLS), ", ".join(PATTERNS)))
        return out
    seen = set()
    for o in [m for r in _refs(refs) for m in (_flat_members(r))]:
        lab = re.sub(r"\d{3}$", "", o.Label).lower()
        if Draft.getType(o) == "Hatch" and getattr(o, "PatternName", "") in PATTERNS:
            key = ("hatch", o.PatternName)
            if key not in seen:
                seen.add(key)
                out.append(("hatch", o.PatternName, PATTERNS[o.PatternName]))
            continue
        for word, k in _LABEL_KIND:
            if lab.startswith(word) or (" " + word) in " " + lab:
                if ("sym", k) not in seen:
                    seen.add(("sym", k))
                    out.append(("sym", k, NAMES[k]))
                break
    if not out:
        _fail("no known symbols or hatches found in %s" % refs, "give items= explicitly, e.g. items='socket,switch,"
              "light,hatch:brick'")
    return out


def _flat_members(o):
    if o.isDerivedFrom("App::DocumentObjectGroup") or o.TypeId == "App::Part":
        return [m for c in o.Group for m in _flat_members(c)]
    return [o]


def _hatch_svg(pat, x, y, s):
    """A small swatch for a hatch name: outline + a few representative strokes."""
    segs = [((x, y), (x + s, y)), ((x + s, y), (x + s, y + s)), ((x + s, y + s), (x, y + s)), ((x, y + s), (x, y))]
    k = 5
    if pat in ("diagonal", "cross", "earth", "concrete", "wood", "insulation"):
        for i in range(1, k):
            t = s * i / k
            segs.append(((x + t, y), (x, y + t)))
            segs.append(((x + s, y + t), (x + t, y + s)))
            if pat == "cross":
                segs.append(((x + t, y + s), (x, y + s - t)))
                segs.append(((x + s, y + s - t), (x + t, y)))
    else:
        for i in range(1, 3):
            segs.append(((x, y + s * i / 3), (x + s, y + s * i / 3)))
        segs += [((x + s / 2, y), (x + s / 2, y + s / 3)), ((x + s / 4, y + s / 3), (x + s / 4, y + 2 * s / 3)),
                 ((x + 3 * s / 4, y + 2 * s / 3), (x + 3 * s / 4, y + s))] if pat == "brick" else \
            [((x + s * i / 3, y), (x + s * i / 3, y + s)) for i in (1, 2)]
    return segs


def _legend_geom(items, size, title):
    """Legend as segments, circles and texts (y down, units of size)."""
    segs, circles, texts = [], [], []
    rh, sw = size * 2.6, size * 2.0
    y = 0.0
    if title:
        texts.append((0, size * 1.1, title, size * 1.2, "start", True))
        y = size * 2.2
    for kind, k, txt in items:
        cx, cy = sw / 2, y + rh / 2
        if kind == "hatch":
            segs += _hatch_svg(k, cx - sw * 0.4, cy - sw * 0.4, sw * 0.8)
        else:
            for prim in SYMBOLS[k]:
                if prim[0] == "c":
                    circles.append((cx + prim[1] * sw, cy - prim[2] * sw, prim[3] * sw))
                elif prim[0] == "l":
                    pts = [(cx + px * sw, cy - py * sw) for px, py in prim[1]]
                    segs += list(zip(pts, pts[1:]))
                else:
                    texts.append((cx, cy + size * 0.3, prim[1], size * 0.7, "middle", False))
        texts.append((sw + size, cy + size * 0.35, txt, size, "start", False))
        y += rh
    W = sw + size * (1.5 + 0.6 * max(len(t) for _k, _s, t in items))
    return segs, circles, texts, W, y


@tool("legend", "Symbol legend: items='socket,switch,light,hatch:brick' (or JSON with custom text) or auto from the "
      "symbols/hatches found in refs (a sheet group); drawn on the model at 'x,y' or on a drawing page (page=)")
def legend(items=None, refs=None, at=None, page=None, size=None, title="LEGEND", name=None):
    d = _doc()
    if items is None and refs is None:
        _fail("give items or refs", "items='socket,switch,light' or refs=<sheet group> to collect what it uses")
    its = _legend_items(items, refs)
    if page is not None:
        pg = _page(page)
        sz = units.length(size) if size is not None else 3.0
        segs, circles, texts, W, H = _legend_geom(its, sz, title)
        body = _layout_svg(segs, texts, 0.25) + "\n" + "\n".join(
            '<circle cx="%.3f" cy="%.3f" r="%.3f" fill="none" stroke="#000000" stroke-width="0.25"/>' % c
            for c in circles)
        c = _page_at(pg, at, W, H, default="right")
        v = _symbol(d, pg, body, W, H, c, name or "Legend")
        return {"id": v.Label, "summary": "%s on %s: %d entries (%s)" % (v.Label, pg.Label, len(its), ", ".join(
            t for _k, _s, t in its[:8]))}
    sz = units.length(size) if size is not None else _font(d) * 0.7
    p = units.point(at or "0,0")
    segs, circles, texts, W, H = _legend_geom(its, sz, title)
    grp = d.addObject("App::DocumentObjectGroup", "Legend")
    _label(grp, name, "Legend")
    edges = [Part.makeLine(Vector(p.x + a[0], p.y - a[1], p.z), Vector(p.x + b[0], p.y - b[1], p.z)) for a, b in segs]
    edges += [Part.makeCircle(r, Vector(p.x + x, p.y - y, p.z)) for x, y, r in circles]
    g = d.addObject("Part::Feature", "LegendSymbols")
    g.Shape = Part.makeCompound(edges)
    g.Label = "%s symbols" % grp.Label
    sp.paint(g, line=(0.1, 0.1, 0.1), width=1.2)
    grp.addObject(g)
    for x, y, s, tsz, an, b in texts:
        t = _text(d, [s], Vector(p.x + x, p.y - y, p.z), tsz, "%s text" % grp.Label)
        sp.remember(t, just={"middle": "Center"}.get(an, "Left"))
        grp.addObject(t)
    if refs is not None:
        tgt = _refs(refs)[0]
        if tgt.isDerivedFrom("App::DocumentObjectGroup"):
            tgt.addObject(grp)
    return {"id": grp.Label, "summary": "%s at (%s, %s): %d entries, %s x %s (%s)" % (
        grp.Label, fl(p.x), fl(p.y), len(its), fl(W), fl(H), ", ".join(t for _k, _s, t in its[:8]))}


# ------------------------------------------------------------------ 15 guide_line
GUIDES = "Guides"


def _guides(d, make=True):
    g = next((o for o in d.getObjectsByLabel(GUIDES) if o.TypeId == "App::DocumentObjectGroup"), None)
    if g is None and make:
        g = d.addObject("App::DocumentObjectGroup", "Guides")
        g.Label = GUIDES
    return g


@tool("guide_line", "Construction guides that never print (SketchUp tape, AutoCAD XLINE/RAY): kind=xline (through a "
      "point at an angle), ray, offset (parallel to a ref line at distance), point; action=clear|hide|show all guides")
def guide_line(kind="xline", through="0,0", angle="0", ref=None, distance=None, length=None, action="add"):
    d = _doc()
    act = str(action).strip().lower()
    if act in ("clear", "hide", "show"):
        g = _guides(d, make=False)
        if g is None or not g.Group:
            _fail("there are no guides", "add one: guide_line kind=xline through='2m,0' angle=90")
        n = len(g.Group)
        if act == "clear":
            for o in list(g.Group):
                d.removeObject(o.Name)
            d.removeObject(g.Name)
        else:
            for o in g.Group:
                o.Visibility = act == "show"
        return {"id": GUIDES, "summary": "%d guide(s) %s" % (n, {"clear": "deleted", "hide": "hidden",
                                                                  "show": "shown"}[act])}
    if act != "add":
        _fail("action must be add, clear, hide or show")
    k = str(kind).strip().lower()
    if k not in ("xline", "ray", "offset", "point"):
        _fail("unknown kind %r" % kind, "kinds: xline, ray, offset, point")
    bb = FreeCAD.BoundBox()
    for o in d.Objects:
        sh = getattr(o, "Shape", None)
        if sh is not None and not sh.isNull() and not o.Label.startswith("guide"):
            try:
                bb.add(sh.BoundBox)
            except Exception:
                pass
    span = units.length(length) if length is not None else min(500000.0, max(20000.0, 3 * max(
        bb.XLength, bb.YLength) if bb.isValid() else 0.0))
    if not 1.0 <= span <= 1e6:
        _fail("guide length %s is out of range" % fl(span), "1 mm to 1 km")
    if k == "offset":
        if ref is None or distance is None:
            _fail("offset needs ref (a line) and distance", "e.g. guide_line kind=offset ref=Wall distance=1.2m")
        o = _one(ref)
        base = getattr(o, "Base", None) if Draft.getType(o) == "Wall" else None
        sh = (base or o).Shape
        es = [e for e in sh.Edges if type(e.Curve).__name__ in ("Line", "LineSegment")]
        if not es:
            _fail("%s has no straight line to follow" % o.Label)
        e = max(es, key=lambda x: x.Length)
        a, b = e.Vertexes[0].Point, e.Vertexes[-1].Point
        u = (b - a).normalize()
        n = Vector(-u.y, u.x, 0)
        dist = units.length(distance)
        m = (a + b) * 0.5 + n * dist
        p0, p1 = m - u * span / 2, m + u * span / 2
        what = "parallel to %s at %s" % (o.Label, fl(dist))
    else:
        p = units.point(through)
        if k == "point":
            pt = Draft.make_point(p.x, p.y, p.z)
            pt.Label = "guide point"
            sp.paint(pt, line=(0.5, 0.5, 0.5))
            _guides(d).addObject(pt)
            return {"id": pt.Label, "summary": "guide point at %s (not printed)" % _xy(p)}
        a = math.radians(units.angle(angle))
        u = Vector(math.cos(a), math.sin(a), 0)
        p0, p1 = (p - u * span / 2, p + u * span / 2) if k == "xline" else (p, p + u * span)
        what = "through %s at %s" % (_xy(p), units.fmt_angle(math.degrees(a)))
    w = Draft.make_wire([p0, p1], closed=False, face=False)
    w.Label = "guide %s" % k
    sp.paint(w, line=(0.55, 0.55, 0.55), width=1, dashed=True)
    _guides(d).addObject(w)
    return {"id": w.Label, "summary": "%s %s (construction only: sheets and prints skip it; guide_line action=clear "
            "removes guides)" % (w.Label, what)}


# ================================================================== drawing pages (TechDraw)
def _pages(d):
    pgs = [o for o in d.Objects if o.TypeId == "TechDraw::DrawPage"]
    order = {o.Name: i for i, o in enumerate(d.Objects)}
    return sorted(pgs, key=lambda p: (getattr(p, "AISheetNo", 0) or 10 ** 6, order[p.Name]))


def _page(ref):
    d = _doc()
    pgs = _pages(d)
    if not pgs:
        _fail("the model has no drawing pages", "make one: sheet_set action=new name='A-101 Plan', or drawing_set / "
              "eng_drawing / sheet_page")
    s = str(ref or "").strip()
    for p in pgs:
        if s in (p.Label, p.Name):
            return p
    hits = [p for p in pgs if s and p.Label.lower().startswith(s.lower())]
    if len(hits) == 1:
        return hits[0]
    _fail("no drawing page %r" % ref, "pages: " + ", ".join(p.Label for p in pgs))


def _paper(page):
    t = page.Template
    if t is None:
        _fail("page %s has no template" % page.Label, "sheet_set action=paper page=... paper=A3 gives it one")
    return sp._n(t.Width), sp._n(t.Height)


def _view(page, ref, part=False):
    vs = sp.page_views(page)
    s = str(ref or "").strip()
    pick = [v for v in vs if (not part or hasattr(v, "getVisibleEdges"))]
    for v in pick:
        if s in (v.Label, v.Name):
            return v
    hits = [v for v in pick if s and v.Label.lower().startswith(s.lower())]
    if len(hits) == 1:
        return hits[0]
    if not s and len(pick) == 1:
        return pick[0]
    _fail("no %sview %r on %s" % ("model " if part else "", ref, page.Label),
          "views: " + (", ".join(v.Label for v in pick) or "none (add one: sheet_view action=add)"))


def _find_view(view, page=None, part=True):
    if page is not None:
        pg = _page(page)
        return pg, _view(pg, view, part)
    d = _doc()
    for pg in _pages(d):
        for v in sp.page_views(pg):
            if str(view).strip() in (v.Label, v.Name) and (not part or hasattr(v, "getVisibleEdges")):
                return pg, v
    allv = [v.Label for pg in _pages(d) for v in sp.page_views(pg) if hasattr(v, "getVisibleEdges")]
    _fail("no view %r" % view, "views: %s (give page= too if labels repeat)" % (", ".join(allv[:25]) or "none"))


def _uniq(d, base):
    lab, i = base, 2
    while d.getObjectsByLabel(lab):
        lab = "%s %d" % (base, i)
        i += 1
    return lab


def _tpl_file(paper, orient="landscape", style="minimal"):
    rd = FreeCAD.getResourceDir()
    name = "%s_%s_ISO5457_%s.svg" % (paper, orient.capitalize(), style)
    for sub in ("share/Mod/TechDraw/Templates/ISO", "Mod/TechDraw/Templates/ISO"):
        f = os.path.join(rd, sub, name)
        if os.path.exists(f):
            return f
    return None


PAPERS = ("A4", "A3", "A2", "A1", "A0")


def _set_paper(page, paper, orient):
    old = page.Template
    style = "advanced" if old is not None and "advanced" in os.path.basename(old.Template) else "minimal"
    f = _tpl_file(paper, orient, style) or _tpl_file(paper, orient)
    if f is None:
        _fail("no %s %s template" % (paper, orient), "portrait exists for A4 only; landscape for A0-A4")
    W0, H0 = _paper(page) if old is not None else (None, None)
    keep = dict(old.EditableTexts) if old is not None else {}
    if old is None:
        old = page.Document.addObject("TechDraw::DrawSVGTemplate", "Template")
        page.Template = old
    old.Template = f
    et = dict(old.EditableTexts)
    for k in et:
        if k in keep:
            et[k] = keep[k]
    if not keep:   # a fresh template: drop its sample texts (B. Hecate, Stainless steel ...)
        et = {k: ("" if k not in ("date_of_issue", "language_code") else v) for k, v in et.items()}
    old.EditableTexts = et
    if "AIPaper" not in old.PropertiesList:
        old.addProperty("App::PropertyString", "AIPaper", "AI", "paper size")
    old.AIPaper = paper
    W1, H1 = _paper(page)
    if W0:
        for v in page.Views:
            v.X, v.Y = sp._n(v.X) * W1 / W0, sp._n(v.Y) * H1 / H0
    return W1, H1


def _sheet_no(et):
    for k in ("sheet_number", "sheet"):
        if k in et:
            return k
    return None


# ------------------------------------------------------------------ 16 sheet_set
SET_ACTIONS = ("list", "new", "renumber", "index", "paper", "pdf", "svg", "dxf", "dwg")


def _out_path(path, default_name, ext):
    if path:
        p = os.path.expanduser(str(path))
        if os.path.isdir(p) or p.endswith(os.sep):
            os.makedirs(p, exist_ok=True)
            return os.path.join(p, default_name + ext)
        if not p.lower().endswith(ext):
            p += ext
        par = os.path.dirname(os.path.abspath(p))
        if not os.path.isdir(par):
            _fail("folder %s does not exist" % par, "give a path in an existing folder")
        return p
    d = _doc()
    base = os.path.dirname(d.FileName) if d.FileName else tempfile.gettempdir()
    return os.path.join(base, default_name + ext)


def _safe(s):
    return re.sub(r"[^\w.-]+", "_", s).strip("_") or "page"


@tool("sheet_set", "The sheet set: action=list pages, new (blank page: name, paper, orientation), renumber (order, "
      "prefix -> sheet x of y + drawing numbers), index (sheet index page), paper (size/orientation), pdf (one "
      "multi-page PDF of every sheet), svg / dxf / dwg (one file per sheet into a folder)")
def sheet_set(action="list", pages=None, order=None, prefix=None, paper=None, orientation="landscape", path=None,
              name=None, monochrome=False):
    d = _doc()
    act = str(action).strip().lower()
    if act not in SET_ACTIONS:
        _fail("unknown action %r" % action, "actions: " + ", ".join(SET_ACTIONS))
    orient = str(orientation).strip().lower()
    if orient not in ("landscape", "portrait"):
        _fail("orientation must be landscape or portrait")
    pap = str(paper).strip().upper() if paper is not None else None
    if pap is not None and pap not in PAPERS:
        _fail("unknown paper %r" % paper, "papers: " + ", ".join(PAPERS))
    if act == "new":
        if not name:
            _fail("new needs name: the page label", "e.g. sheet_set action=new name='A-201 Sections' paper=A2")
        if d.getObjectsByLabel(str(name)):
            _fail("%r is already taken" % name, "pick another page name")
        pg = d.addObject("TechDraw::DrawPage", "Page")
        pg.Label = str(name)
        W, H = _set_paper(pg, pap or "A3", orient)
        et = dict(pg.Template.EditableTexts)
        et.update({k: v for k, v in (("title", str(name)[:46]), ("creator", "AI Bridge")) if k in et})
        pg.Template.EditableTexts = et
        return {"id": pg.Label, "summary": "new page %s on %s %s (%g x %g mm)" % (pg.Label, pap or "A3", orient, W, H)}
    allp = _pages(d)
    if not allp:
        _fail("the model has no drawing pages", "make one: sheet_set action=new name=... or drawing_set / eng_drawing")
    sel = [_page(x) for x in _list(pages)] if pages is not None and str(pages).strip().lower() != "all" else allp
    if act == "list":
        rows = []
        for i, pg in enumerate(sel):
            et = dict(pg.Template.EditableTexts) if pg.Template else {}
            W, H = _paper(pg) if pg.Template else (0, 0)
            rows.append({"page": pg.Label, "no": et.get(_sheet_no(et) or "", ""), "number": et.get("drawing_number", ""),
                         "paper": "%gx%g" % (W, H), "scale": et.get("scale", ""), "views": len(sp.page_views(pg))})
        return {"id": sel[0].Label, "pages": rows, "summary": "%d sheet(s): %s" % (len(rows), "; ".join(
            "%s (%s, %s, %d views)" % (r["page"], r["paper"], r["scale"] or "-", r["views"]) for r in rows[:12]))}
    if act == "renumber":
        seq = [_page(x) for x in _list(order)] if order is not None else sel
        rest = [p for p in allp if p not in seq] if order is not None else []
        seq = seq + rest
        n = len(seq)
        for i, pg in enumerate(seq):
            if "AISheetNo" not in pg.PropertiesList:
                pg.addProperty("App::PropertyInteger", "AISheetNo", "AI", "position in the sheet set")
            pg.AISheetNo = i + 1
            et = dict(pg.Template.EditableTexts)
            k = _sheet_no(et)
            if k:
                et[k] = "%d / %d" % (i + 1, n)
            if prefix is not None and "drawing_number" in et:
                et["drawing_number"] = "%s%02d" % (prefix, i + 1)
            pg.Template.EditableTexts = et
        return {"id": seq[0].Label, "summary": "renumbered %d sheets: %s" % (n, ", ".join(
            "%d %s%s" % (i + 1, p.Label, " (%s%02d)" % (prefix, i + 1) if prefix is not None else "")
            for i, p in enumerate(seq[:12])))}
    if act == "index":
        rows = [["No.", "Drawing", "Title", "Scale", "Paper"]]
        for i, pg in enumerate(sel):
            et = dict(pg.Template.EditableTexts)
            W, H = _paper(pg)
            rows.append([str(i + 1), et.get("drawing_number", "") or "-", et.get("title", "") or pg.Label,
                         et.get("scale", "") or "-", "%s" % (getattr(pg.Template, "AIPaper", "") or "%gx%g" % (W, H))])
        lab = name or "Sheet index"
        for old in [p for p in allp if p.Label == lab]:
            sp._remove_page(d, old.Label)
        pg = d.addObject("TechDraw::DrawPage", "Page")
        pg.Label = lab
        W, H = _set_paper(pg, pap or "A3", orient)
        et = dict(pg.Template.EditableTexts)
        et.update({k: v for k, v in (("title", "Sheet index"), ("creator", "AI Bridge"), ("scale", "NTS")) if k in et})
        pg.Template.EditableTexts = et
        segs, texts, tw, th = _table_layout(rows, 4.0, None, "SHEET INDEX", True)
        if tw > W - 40:
            segs, texts, tw, th = _table_layout(rows, 4.0 * (W - 40) / tw, None, "SHEET INDEX", True)
        _symbol(d, pg, _layout_svg(segs, texts), tw, th, (25 + tw / 2, H - 20 - th / 2), "Sheet index table")
        return {"id": pg.Label, "summary": "%s: index of %d sheets on %s" % (pg.Label, len(sel), pap or "A3")}
    if act == "paper":
        if pap is None:
            _fail("paper action needs paper=A4|A3|A2|A1|A0", "orientation=portrait exists for A4 only")
        for pg in sel:
            _set_paper(pg, pap, orient)
        return {"id": sel[0].Label, "summary": "%d sheet(s) now %s %s (views moved to keep their place): %s" % (
            len(sel), pap, orient, ", ".join(p.Label for p in sel[:10]))}
    if act in ("pdf",):
        out = _out_path(path, _safe(d.Label) + "_sheets", ".pdf")
        mono = _bool(monochrome, "monochrome")
        d.recompute()
        sp.svg_to_pdf([sp.page_svg(pg, mono=mono) for pg in sel], out)
        return {"id": sel[0].Label, "path": out, "summary": "%d-page PDF %s (%s KB): %s" % (
            len(sel), out, os.path.getsize(out) // 1024, ", ".join(p.Label for p in sel[:12]))}
    folder = os.path.expanduser(str(path)) if path else os.path.join(
        os.path.dirname(d.FileName) if d.FileName else tempfile.gettempdir(), _safe(d.Label) + "_sheets")
    os.makedirs(folder, exist_ok=True)
    files = []
    d.recompute()
    for i, pg in enumerate(sel):
        stem = os.path.join(folder, "%02d_%s" % (i + 1, _safe(pg.Label)))
        if act == "svg":
            with open(stem + ".svg", "w", encoding="utf-8") as fh:
                fh.write(sp.page_svg(pg, mono=_bool(monochrome, "monochrome")))
            files.append(stem + ".svg")
        else:
            import TechDraw
            TechDraw.writeDXFPage(pg, stem + ".dxf")
            files.append(stem + ".dxf")
    if act == "dwg":
        try:
            import importDWG
            conv = importDWG.convertToDwg
        except Exception:
            conv = None
        dwgs = []
        for f in files:
            out = f[:-4] + ".dwg"
            try:
                if conv is None or not conv(f, out) or not os.path.exists(out):
                    raise RuntimeError("converter missing")
            except Exception:
                _fail("no DXF-to-DWG converter set up", "install the ODA File Converter and set it in Preferences > "
                      "Import-Export > DWG; DXF files were written to %s" % folder)
            dwgs.append(out)
        files = dwgs
    return {"id": sel[0].Label, "files": files, "summary": "%d %s file(s) in %s" % (len(files), act.upper(), folder)}


# ------------------------------------------------------------------ 17 sheet_view
DIRS = {"front": ((0, -1, 0), (1, 0, 0)), "rear": ((0, 1, 0), (-1, 0, 0)), "top": ((0, 0, 1), (1, 0, 0)),
        "bottom": ((0, 0, -1), (1, 0, 0)), "right": ((1, 0, 0), (0, 1, 0)), "left": ((-1, 0, 0), (0, -1, 0)),
        "iso": ((1, -1, 1), (1, 1, 0))}
VIEW_ACTIONS = ("list", "add", "move", "scale", "rotate", "remove", "section", "detail", "broken", "image")


def _direction(v):
    s = str(v).strip().lower()
    if s in DIRS:
        a, b = DIRS[s]
        return Vector(*a).normalize(), Vector(*b).normalize()
    try:
        n = Vector(*[float(x) for x in s.split(",")])
    except (TypeError, ValueError):
        n = None
    if n is None or n.Length < EPS:
        _fail("unknown direction %r" % v, "direction: %s, or a vector 'x,y,z'" % ", ".join(DIRS))
    n.normalize()
    x = Vector(0, 0, 1).cross(n) if abs(n.z) < 0.99 else Vector(1, 0, 0)
    return n, x.normalize()


def _extent(objs, n, x):
    y = n.cross(x)
    pts = []
    for o in objs:
        bb = o.Shape.BoundBox
        pts += [Vector(a, b, c) for a in (bb.XMin, bb.XMax) for b in (bb.YMin, bb.YMax) for c in (bb.ZMin, bb.ZMax)]
    us, vs = [p.dot(x) for p in pts], [p.dot(y) for p in pts]
    return max(us) - min(us), max(vs) - min(vs)


def _vscale(v):
    return float(v.getScale()) if hasattr(v, "getScale") else sp._n(v.Scale)


def _vbox(v):
    """(xmin, ymin, xmax, ymax) of a view's drawn edges, page mm relative to its centre, y up."""
    try:
        es = v.getVisibleEdges()
    except Exception:
        es = []
    pts = [p for e in es for p in e.discretize(8)]
    if not pts:
        return (-10, -10, 10, 10)
    return min(p.x for p in pts), min(-p.y for p in pts), max(p.x for p in pts), max(-p.y for p in pts)


def _to_local(v, p):
    """Model point -> view coordinates (unscaled, y up, about the view centre): cosmetic geometry and anchors."""
    q = v.projectPoint(p) - v.projectPoint(v.getGeometricCenter())
    return Vector(q.x, q.y, 0)


def _sources(v):
    return list(getattr(v, "Source", []) or [])


def _next_letter(page, prop):
    used = {str(getattr(v, prop, "")) for v in sp.page_views(page) if prop in v.PropertiesList}
    for c in "ABCDEFGHJKLMNPRSTUVWXYZ":
        if c not in used:
            return c
    return "Z"


def _view_pos(page, at, w, h):
    W, H = _paper(page)
    if at is not None:
        p = units.point(at)
        return p.x, p.y
    taken = [(sp.view_pos(v), _vbox(v)) for v in sp.page_views(page) if hasattr(v, "getVisibleEdges")]
    for gy in (0.62, 0.35):
        for gx in (0.22, 0.5, 0.78):
            cx, cy = W * gx, 60 + (H - 70) * gy
            if all(abs(cx - x) > (w / 2 + (b[2] - b[0]) / 2 + 8) or abs(cy - y) > (h / 2 + (b[3] - b[1]) / 2 + 8)
                   for (x, y), b in taken):
                return cx, cy
    return W * 0.5, H * 0.55


@tool("sheet_view", "Edit what's on a drawing page: action=add a view of source (direction front/top/right/left/rear/"
      "bottom/iso, scale 1:50 or auto, at 'x,y' paper mm), move, scale, rotate, remove a view, section (cut through "
      "origin along normal), detail (circle around origin, radius), broken (remove start..end), image (logo), list")
def sheet_view(page, action="list", view=None, source=None, direction="front", at=None, by=None, scale=None,
               angle=None, origin=None, normal="y", radius=None, start=None, end=None, image=None, width=None,
               name=None):
    import TechDraw  # noqa: F401  (registers the TechDraw types)
    d = _doc()
    act = str(action).strip().lower()
    if act not in VIEW_ACTIONS:
        _fail("unknown action %r" % action, "actions: " + ", ".join(VIEW_ACTIONS))
    pg = _page(page)
    W, H = _paper(pg)
    if act == "list":
        rows = []
        for v in sp.page_views(pg):
            x, y = sp.view_pos(v)
            rows.append({"view": v.Label, "type": v.TypeId.split("::")[-1].replace("Draw", ""), "at": "%g,%g" % (
                round(x, 1), round(y, 1)), "scale": round(_vscale(v), 4) if hasattr(v, "Scale") else None})
        return {"id": pg.Label, "views": rows[:40], "summary": "%s (%g x %g mm): %s" % (pg.Label, W, H, "; ".join(
            "%s %s at %s" % (r["view"], r["type"], r["at"]) for r in rows[:12]) or "empty")}
    if act == "add":
        if source is None:
            _fail("add needs source: the object(s) to draw", "e.g. sheet_view page=A-101 action=add source=Bracket "
                  "direction=front scale=1:2")
        objs = [o for o in _refs(source) if getattr(o, "Shape", None) is not None and not o.Shape.isNull()]
        if not objs:
            _fail("%s has no shape to draw" % source)
        n, x = _direction(direction)
        ew, eh = _extent(objs, n, x)
        if scale is None or str(scale).strip().lower() == "auto":
            fit = min((W - 40) * 0.42 / max(ew, 1e-3), (H - 70) * 0.5 / max(eh, 1e-3))
            k, _txt = sp._std_scale(fit)
        else:
            k = 1.0 / _scale_num(scale)
        v = d.addObject("TechDraw::DrawViewPart", "View")
        pg.addView(v)
        v.Source = objs
        v.Direction = n
        v.XDirection = x
        v.ScaleType = "Custom"
        v.Scale = k
        v.X, v.Y = _view_pos(pg, at, ew * k, eh * k)
        v.Label = _uniq(d, name or "%s %s" % (objs[0].Label, str(direction).strip().lower()))
        d.recompute()
        if not v.getVisibleEdges():
            _fail("TechDraw drew nothing for %s from %s" % (objs[0].Label, direction), "check it is a solid or has "
                  "edges facing that way")
        return {"id": v.Label, "summary": "%s on %s: %s view at %s, %s x %s mm on paper, at %g,%g" % (
            v.Label, pg.Label, direction, _scale_txt(1 / k), round(ew * k, 1), round(eh * k, 1), round(sp._n(v.X), 1),
            round(sp._n(v.Y), 1))}
    if act == "image":
        if not image:
            _fail("image needs image=<png/jpg/svg file>")
        f = os.path.expanduser(str(image))
        if not os.path.exists(f):
            _fail("no file %s" % f, "give the full path of the logo/picture")
        wmm = units.length(width) if width is not None else 40.0
        try:
            from PIL import Image
            with Image.open(f) as im:
                hmm = wmm * im.size[1] / float(im.size[0])
        except Exception:
            hmm = wmm
        v = d.addObject("TechDraw::DrawViewImage", "Image")
        pg.addView(v)
        v.ImageFile = f
        v.Width, v.Height = wmm, hmm
        if at is not None:
            p = units.point(at)
            v.X, v.Y = p.x, p.y
        else:
            v.X, v.Y = W - 15 - wmm / 2 - 5, 60 + hmm / 2
        v.Label = _uniq(d, name or "Logo")
        return {"id": v.Label, "summary": "%s: image %s, %s x %s mm at %g,%g" % (
            v.Label, os.path.basename(f), round(wmm, 1), round(hmm, 1), round(sp._n(v.X), 1), round(sp._n(v.Y), 1))}
    v = _view(pg, view, part=act in ("section", "detail", "broken"))
    if act == "move":
        if at is None and by is None:
            _fail("move needs at 'x,y' (paper mm) or by 'dx,dy'")
        if at is not None:
            p = units.point(at)
            v.X, v.Y = p.x, p.y
        else:
            q = units.point(by)
            v.X, v.Y = sp._n(v.X) + q.x, sp._n(v.Y) + q.y
        x, y = sp._n(v.X), sp._n(v.Y)
        if not (0 <= x <= W and 0 <= y <= H):
            _fail("%g,%g is off the %g x %g mm paper" % (x, y, W, H), "paper mm from the bottom-left corner")
        return {"id": v.Label, "summary": "%s moved to %g,%g mm" % (v.Label, round(x, 1), round(y, 1))}
    if act == "scale":
        if scale is None:
            _fail("scale needs scale, e.g. 1:50")
        k = 1.0 / _scale_num(scale)
        if "ScaleType" in v.PropertiesList:
            v.ScaleType = "Custom"
        v.Scale = k
        return {"id": v.Label, "summary": "%s now at %s" % (v.Label, _scale_txt(1 / k))}
    if act == "rotate":
        if angle is None:
            _fail("rotate needs angle, e.g. 90deg")
        a = units.angle(angle)
        v.Rotation = a
        return {"id": v.Label, "summary": "%s turned to %s on the page" % (v.Label, units.fmt_angle(a))}
    if act == "remove":
        kids = [o for o in v.InList if o.TypeId in ("TechDraw::DrawViewDimension", "TechDraw::DrawViewBalloon",
                                                    "TechDraw::DrawLeaderLine", "TechDraw::DrawRichAnno")]
        kids += [o for o in v.InList if o.TypeId in ("TechDraw::DrawViewSection", "TechDraw::DrawViewDetail")]
        lab = v.Label
        for o in kids + [v]:
            for p2 in o.InList:
                if p2.TypeId == "TechDraw::DrawPage":
                    p2.removeView(o)
            d.removeObject(o.Name)
        return {"id": lab, "summary": "%s removed from %s%s" % (lab, pg.Label, " with %d dimension(s)/note(s)" % len(
            kids) if kids else "")}
    srcs = _sources(v)
    if not srcs:
        _fail("%s has no source model" % v.Label)
    k = _vscale(v)
    bb = FreeCAD.BoundBox()
    for s_ in srcs:
        bb.add(s_.Shape.BoundBox)
    org = units.point(origin) if origin is not None else bb.Center
    vx, vy = sp.view_pos(v)
    box = _vbox(v)
    if act == "section":
        nn = str(normal).strip().lower()
        nv = {"x": Vector(-1, 0, 0), "y": Vector(0, 1, 0), "z": Vector(0, 0, -1)}.get(nn)
        if nv is None:
            nv, _x = _direction(normal)
        letter = str(name or "").strip()[:2] if name and len(str(name).strip()) <= 2 else _next_letter(
            pg, "SectionSymbol")
        sec = d.addObject("TechDraw::DrawViewSection", "Section")
        pg.addView(sec)
        sec.BaseView = v
        sec.Source = srcs
        sec.ScaleType = "Custom"
        sec.Scale = k
        sec.SectionNormal = nv
        sec.Direction = nv
        sec.SectionOrigin = org
        sec.SectionSymbol = letter
        sec.CutSurfaceDisplay = "SvgHatch"
        if at is not None:
            p = units.point(at)
            sec.X, sec.Y = p.x, p.y
        else:
            sec.X, sec.Y = min(W - 30, vx + (box[2] - box[0]) + 25), vy
        sec.Label = _uniq(d, "Section %s-%s" % (letter, letter))
        d.recompute()
        if not sec.getVisibleEdges():
            _fail("the cut through %s along %s misses %s" % (_xy(org), normal, srcs[0].Label),
                  "give origin inside the part (model coordinates)")
        if not FreeCAD.GuiUp:   # the GUI draws its own section line; the page export needs one
            u = v.XDirection if abs(Vector(v.XDirection).dot(nv)) < 0.5 else Vector(v.Direction).cross(nv)
            span = max(bb.XLength, bb.YLength, bb.ZLength) * 0.65
            a, b = _to_local(v, org - Vector(u) * span), _to_local(v, org + Vector(u) * span)
            v.makeCosmeticLine(a, b, 4, 0.35)
        return {"id": sec.Label, "summary": "%s from %s through %s, looking %s, %s, at %g,%g mm" % (
            sec.Label, v.Label, _xy(org), normal, _scale_txt(1 / k), round(sp._n(sec.X), 1), round(sp._n(sec.Y), 1))}
    if act == "detail":
        if radius is None:
            _fail("detail needs radius (model units) and origin (model point to enlarge)",
                  "e.g. sheet_view page=P action=detail view=Front origin='10,0,30' radius=15mm")
        r = units.length(radius)
        if r <= 0:
            _fail("radius must be positive")
        letter = _next_letter(pg, "AIDetail") if not FreeCAD.GuiUp else _next_letter(pg, "Reference")
        k2 = 1.0 / _scale_num(scale) if scale is not None else k * 2
        loc = _to_local(v, org)
        if FreeCAD.GuiUp:
            det = d.addObject("TechDraw::DrawViewDetail", "Detail")
            pg.addView(det)
            det.BaseView = v
            det.Source = srcs
            det.AnchorPoint = loc
            det.Radius = r
            det.Reference = letter
        else:
            # headless 1.1.4 DrawViewDetail runs its cut twice and crashes: draw the clipped region instead
            n = Vector(v.Direction).normalize()
            L = max(bb.XLength, bb.YLength, bb.ZLength) * 2 + 10
            cyl = Part.makeCylinder(r, L, org - n * (L / 2), n)
            clip = Part.makeCompound([s_.Shape.common(cyl) for s_ in srcs])
            if clip.isNull() or not clip.Solids:
                _fail("nothing of %s within %s of %s" % (srcs[0].Label, fl(r), _xy(org)),
                      "give origin on the part (model coordinates) and a bigger radius")
            reg = d.addObject("Part::Feature", "DetailRegion")
            reg.Shape = clip
            reg.Label = "detail %s region" % letter
            reg.Visibility = False
            det = d.addObject("TechDraw::DrawViewPart", "Detail")
            pg.addView(det)
            det.Source = [reg]
            det.Direction = v.Direction
            det.XDirection = v.XDirection
            det.addProperty("App::PropertyString", "AIDetail", "AI", "detail letter")
            det.AIDetail = letter
        det.ScaleType = "Custom"
        det.Scale = k2
        if at is not None:
            p = units.point(at)
            det.X, det.Y = p.x, p.y
        else:
            det.X, det.Y = min(W - 25 - r * k2, vx + (box[2] - box[0]) / 2 + r * k2 + 30), max(70 + r * k2,
                                                                                               vy - r * k2 - 20)
        det.Label = _uniq(d, "Detail %s" % letter)
        if not FreeCAD.GuiUp:
            v.makeCosmeticCircle(loc, r, 2, 0.25)
        d.recompute()
        return {"id": det.Label, "summary": "%s: circle %s around %s on %s, enlarged to %s, at %g,%g mm" % (
            det.Label, fl(r), _xy(org), v.Label, _scale_txt(1 / k2), round(sp._n(det.X), 1), round(sp._n(det.Y), 1))}
    if start is None or end is None:
        _fail("broken needs start and end: model points bounding the part to remove", "e.g. start='150,0,0' "
              "end='850,0,0' for a long shaft along x")
    a, b = units.point(start), units.point(end)
    if (b - a).Length < 1:
        _fail("start and end are the same point")
    edge = d.addObject("Part::Feature", "BreakLine")
    edge.Shape = Part.makeLine(a, b)
    edge.Label = "break line %s" % v.Label
    edge.Visibility = False
    bv = d.addObject("TechDraw::DrawBrokenView", "Broken")
    pg.addView(bv)
    bv.Source = srcs
    bv.Direction = v.Direction
    bv.XDirection = v.XDirection
    bv.Breaks = [edge]
    bv.ScaleType = "Custom"
    bv.Scale = k
    if at is not None:
        p = units.point(at)
        bv.X, bv.Y = p.x, p.y
    else:
        bv.X, bv.Y = vx, vy
    d.recompute()
    w0 = box[2] - box[0]
    nb = _vbox(bv)
    if nb[2] - nb[0] >= w0 - 0.5:
        _fail("the break %s..%s does not shorten %s" % (_xy(a), _xy(b), v.Label), "start/end must lie along the "
              "view's horizontal, inside the part")
    lab = v.Label
    keep = [o for o in v.InList if o.TypeId == "TechDraw::DrawViewDimension"]
    if not keep and at is None:
        pg.removeView(v)
        d.removeObject(v.Name)
    bv.Label = _uniq(d, name or "%s broken" % lab)
    return {"id": bv.Label, "summary": "%s: %s with %s removed, now %s mm long on paper (was %s)%s" % (
        bv.Label, lab, fl((b - a).Length), round(nb[2] - nb[0], 1), round(w0, 1),
        "" if not keep and at is None else "; the original view stays (it has dimensions or at was given)")}


# ------------------------------------------------------------------ 18 drawing_dim
DIM_KINDS = ("length", "horizontal", "vertical", "radius", "diameter", "angle", "chain", "baseline", "coordinate",
             "hole", "chamfer")
TD_TYPE = {"length": "Distance", "horizontal": "DistanceX", "vertical": "DistanceY", "radius": "Radius",
           "diameter": "Diameter", "angle": "Angle", "hole": "Diameter", "chamfer": "Distance"}
# ISO 286: size steps (upper limits, mm), IT grades and fundamental deviations, micrometres
_STEPS = (3, 6, 10, 18, 30, 50, 80, 120, 180, 250, 315, 400, 500)
_IT = {5: (4, 5, 6, 8, 9, 11, 13, 15, 18, 20, 23, 25, 27), 6: (6, 8, 9, 11, 13, 16, 19, 22, 25, 29, 32, 36, 40),
       7: (10, 12, 15, 18, 21, 25, 30, 35, 40, 46, 52, 57, 63), 8: (14, 18, 22, 27, 33, 39, 46, 54, 63, 72, 81, 89, 97),
       9: (25, 30, 36, 43, 52, 62, 74, 87, 100, 115, 130, 140, 155),
       10: (40, 48, 58, 70, 84, 100, 120, 140, 160, 185, 210, 230, 250),
       11: (60, 75, 90, 110, 130, 160, 190, 220, 250, 290, 320, 360, 400)}
_ES = {"d": (-20, -30, -40, -50, -65, -80, -100, -120, -145, -170, -190, -210, -230),
       "e": (-14, -20, -25, -32, -40, -50, -60, -72, -85, -100, -110, -125, -135),
       "f": (-6, -10, -13, -16, -20, -25, -30, -36, -43, -50, -56, -62, -68),
       "g": (-2, -4, -5, -6, -7, -9, -10, -12, -14, -15, -17, -18, -20), "h": (0,) * 13}
_EI = {"k": (0, 1, 1, 1, 2, 2, 2, 3, 3, 4, 4, 4, 5), "m": (2, 4, 6, 7, 8, 9, 11, 13, 15, 17, 20, 21, 23),
       "n": (4, 8, 10, 12, 15, 17, 20, 23, 27, 31, 34, 37, 40), "p": (6, 12, 15, 18, 22, 26, 32, 37, 43, 50, 56, 62, 68)}


def iso_fit(cls, size):
    """'H7' / 'g6' at a nominal size (mm) -> (upper, lower) deviation in mm."""
    m = re.match(r"^([A-Za-z]{1,2})(\d{1,2})$", str(cls).strip())
    if not m:
        _fail("cannot read fit %r" % cls, "e.g. H7 (hole), g6 (shaft) or H7/g6")
    letter, grade = m.group(1), int(m.group(2))
    if grade not in _IT:
        _fail("IT grade %d not in the table" % grade, "grades 5-11")
    if not 0 < size <= 500:
        _fail("fits are tabled for 0-500 mm; this size is %s" % fl(size))
    i = next(j for j, s in enumerate(_STEPS) if size <= s)
    it = _IT[grade][i] / 1000.0
    lo = letter.lower()
    if lo == "js":
        return it / 2, -it / 2
    if lo in _ES:
        es = _ES[lo][i] / 1000.0
        up, dn = es, es - it
    elif lo in _EI:
        ei = (_EI[lo][i] if not (lo == "k" and grade > 7) else 0) / 1000.0
        up, dn = ei + it, ei
    else:
        _fail("fit letter %r not in the table" % letter, "holes: D E F G H JS; shafts: d e f g h js k m n p")
    if letter.isupper():
        if lo not in _ES:
            _fail("hole fit %s not in the table" % letter, "holes: D E F G H JS")
        return -dn, -up
    return up, dn


def _vedges(v):
    return list(enumerate(v.getVisibleEdges()))


def _vverts(v):
    try:
        return list(enumerate(p.Point if hasattr(p, "Point") else p for p in v.getVisibleVertexes()))
    except Exception:
        return []


def _model_to_page(v, p):
    q = _to_local(v, p)
    k = _vscale(v)
    return Vector(q.x * k, -q.y * k, 0)


def _edge_ref(v, edge, near, want):
    """(index, edge) of a visible edge: 'Edge3', nearest to a model point, or the best default for want."""
    es = _vedges(v)
    if edge is not None:
        m = re.match(r"^(?:edge)?\s*(\d+)$", str(edge).strip(), re.I)
        if not m or int(m.group(1)) >= len(es):
            _fail("no edge %r in %s" % (edge, v.Label), "edges are Edge0..Edge%d; drawing_dim action=edges view=%s "
                  "lists them" % (len(es) - 1, v.Label))
        return es[int(m.group(1))]
    ok = [(i, e) for i, e in es if want(e)]
    if not ok:
        _fail("%s has no suitable edge for this dimension" % v.Label, "drawing_dim action=edges view=%s lists them" %
              v.Label)
    if near is not None:
        q = _model_to_page(v, units.point(near))
        return min(ok, key=lambda ie: ie[1].distToShape(Part.Vertex(q))[0])
    return max(ok, key=lambda ie: (round(ie[1].Length, 3), -ie[0]))


def _is_line(e):
    return type(e.Curve).__name__ in ("Line", "LineSegment")


def _is_circle(e):
    return type(e.Curve).__name__ == "Circle"


def _vert_ref(v, p_model):
    vs = _vverts(v)
    if not vs:
        _fail("%s has no vertices to dimension to" % v.Label)
    q = _model_to_page(v, p_model)
    i, pt = min(vs, key=lambda ip: (Vector(ip[1].x, ip[1].y, 0) - q).Length)
    return i, pt


def _new_dim(d, page, v, typ, refs):
    dm = d.addObject("TechDraw::DrawViewDimension", "Dimension")
    dm.Type = typ
    dm.MeasureType = "Projected"
    dm.References2D = refs
    page.addView(dm)
    if "ShowUnits" in dm.PropertiesList:
        dm.ShowUnits = False
    return dm


def _dims_of(v, typ=None):
    return [o for o in v.InList if o.TypeId == "TechDraw::DrawViewDimension" and (typ is None or o.Type == typ)]


def _tol(dm, tolerance, fit):
    note = []
    if tolerance is not None:
        s = str(tolerance).replace(" ", "").replace("+-", "±")
        m = re.match(r"^±?([\d.]+)$", s)
        m2 = re.match(r"^\+?([\d.]+)[/,;]-?([\d.]+)$", s)
        if m:
            dm.EqualTolerance = True
            dm.OverTolerance = float(m.group(1))
            note.append("±%s" % m.group(1))
        elif m2:
            dm.EqualTolerance = False
            dm.OverTolerance = float(m2.group(1))
            dm.UnderTolerance = -float(m2.group(2))
            note.append("+%s/-%s" % (m2.group(1), m2.group(2)))
        else:
            _fail("cannot read tolerance %r" % tolerance, "e.g. '0.1' or '+-0.1' (equal), '+0.1/-0.05'")
    if fit is not None:
        f = str(fit).strip()
        if "/" in f:
            for part in f.split("/"):
                iso_fit(part, max(abs(dm.getRawValue()), 0.1))
            dm.FormatSpec = dm.FormatSpec + " " + f
            note.append("fit %s" % f)
        else:
            up, dn = iso_fit(f, abs(dm.getRawValue()))
            dm.EqualTolerance = False
            dm.OverTolerance = up
            dm.UnderTolerance = dn
            dm.FormatSpec = dm.FormatSpec + " " + f
            note.append("%s %+.3f/%+.3f" % (f, up, dn))
    return note


def _precision(dm, precision):
    if precision is None:
        return
    p = int(precision)
    if not 0 <= p <= 6:
        _fail("precision must be 0-6 decimals")
    dm.FormatSpec = re.sub(r"%\.\d+[wf]", "%%.%df" % p, dm.FormatSpec) if re.search(r"%\.\d+[wf]", dm.FormatSpec) \
        else dm.FormatSpec.replace("%w", "%%.%df" % p)


def _txt(dm):
    try:
        return dm.getText()
    except Exception:
        return "?"


@tool("drawing_dim", "Dimension on a drawing view: kind=length|horizontal|vertical|radius|diameter|angle|chain|"
      "baseline|coordinate|hole|chamfer on edge='Edge3', near a model point, through points, or the overall size; "
      "tolerance '+-0.1', fit H7/g6; action=edit (dim=), list, edges, remove")
def drawing_dim(view, kind="horizontal", action="add", page=None, edge=None, near=None, points=None, at=None,
                tolerance=None, fit=None, text=None, precision=None, dim=None, count=None):
    import TechDraw  # noqa: F401
    d = _doc()
    act = str(action).strip().lower()
    if act not in ("add", "edit", "list", "edges", "remove"):
        _fail("action must be add, edit, list, edges or remove")
    pg, v = _find_view(view, page)
    vx, vy = sp.view_pos(v)
    k = _vscale(v)
    if act == "edges":
        rows = []
        for i, e in _vedges(v)[:60]:
            a, b = e.Vertexes[0].Point, e.Vertexes[-1].Point
            if _is_circle(e):
                c = e.Curve.Center
                rows.append("Edge%d %s r=%s at %g,%g" % (i, "circle" if e.isClosed() else "arc", fl(e.Curve.Radius / k),
                                                          round(c.x, 1), round(-c.y, 1)))
            else:
                rows.append("Edge%d line %s %g,%g -> %g,%g" % (i, fl(e.Length / k), round(a.x, 1), round(-a.y, 1),
                                                               round(b.x, 1), round(-b.y, 1)))
        return {"id": v.Label, "edges": rows, "summary": "%s: %d edges (page mm about the view centre, model sizes): "
                "%s" % (v.Label, len(rows), "; ".join(rows[:10]))}
    if act == "list":
        dims = _dims_of(v)
        rows = ["%s %s %s" % (o.Label, o.Type, _txt(o)) for o in dims]
        return {"id": v.Label, "dims": rows, "summary": "%s: %d dimension(s): %s" % (v.Label, len(dims),
                                                                                   "; ".join(rows[:12]) or "none")}
    if act in ("edit", "remove"):
        if dim is None:
            _fail("%s needs dim: the dimension label" % act, "dims on %s: %s" % (v.Label, ", ".join(
                o.Label for o in _dims_of(v)) or "none"))
        dm = next((o for o in _dims_of(v) if o.Label == str(dim).strip() or o.Name == str(dim).strip()), None)
        if dm is None:
            _fail("no dimension %r on %s" % (dim, v.Label), "dims: %s" % (", ".join(o.Label for o in _dims_of(v))
                                                                         or "none"))
        if act == "remove":
            lab = dm.Label
            pg.removeView(dm)
            d.removeObject(dm.Name)
            return {"id": lab, "summary": "%s removed from %s" % (lab, v.Label)}
        note = _tol(dm, tolerance, fit)
        _precision(dm, precision)
        if text is not None:
            dm.Arbitrary = True
            dm.FormatSpec = str(text).replace("$dim", "%g" % round(dm.getRawValue(), 3))
            note.append("text '%s'" % dm.FormatSpec)
        if at is not None:
            p = units.point(at)
            dm.X, dm.Y = p.x - vx, p.y - vy
            note.append("moved")
        d.recompute()
        if not note and precision is None:
            _fail("nothing to change", "give tolerance, fit, text, precision or at")
        return {"id": dm.Label, "summary": "%s now reads %s (%s)" % (dm.Label, _txt(dm), ", ".join(note) or
                                                                    "precision %s" % precision)}
    kd = str(kind).strip().lower()
    if kd not in DIM_KINDS:
        _fail("unknown kind %r" % kind, "kinds: " + ", ".join(DIM_KINDS))
    box = _vbox(v)
    made = []
    if kd in ("chain", "baseline", "coordinate"):
        axis = "x"
        if points is not None:
            ps = _pts(points)
            if len(ps) < 2:
                _fail("%s needs 2+ points" % kd)
            refs = [_vert_ref(v, p) for p in ps]
        else:
            vs = _vverts(v)
            if len(vs) < 2:
                _fail("%s has no vertices" % v.Label)
            xs = {}
            for i, p in sorted(vs, key=lambda ip: ip[1].x):
                xs.setdefault(round(p.x, 2), (i, p))
            refs = list(xs.values())
        refs = sorted({i: (i, p) for i, p in refs}.values(), key=lambda ip: ip[1].x)
        if len(refs) < 2:
            _fail("the points collapse to one position", "give points at different x positions")
        n0 = len(_dims_of(v, "DistanceX"))
        for j in range(1, len(refs)):
            a = refs[j - 1] if kd == "chain" else refs[0]
            b = refs[j]
            if abs(b[1].x - a[1].x) < 1e-6:
                continue
            dm = _new_dim(d, pg, v, "DistanceX", [(v, "Vertex%d" % a[0]), (v, "Vertex%d" % b[0])])
            row = 0 if kd == "chain" else j - 1
            dm.X = (a[1].x + b[1].x) / 2
            dm.Y = box[3] + 8 + 7 * (n0 // max(1, len(refs) - 1) + row)
            if kd == "coordinate":
                dm.Arbitrary = True
                dm.FormatSpec = "%g" % round(abs(b[1].x - refs[0][1].x) / k, 2)
            made.append(dm)
    else:
        typ = TD_TYPE[kd]
        if kd in ("radius", "diameter", "hole"):
            i, e = _edge_ref(v, edge, near, _is_circle)
            refs = [(v, "Edge%d" % i)]
        elif kd == "angle":
            if edge is None or len(_list(edge)) != 2:
                _fail("angle needs two edges", "e.g. edge='Edge2,Edge5' (drawing_dim action=edges lists them)")
            ie = [_edge_ref(v, x, None, _is_line) for x in _list(edge)]
            refs = [(v, "Edge%d" % ie[0][0]), (v, "Edge%d" % ie[1][0])]
            e = ie[0][1]
        elif points is not None:
            ps = _pts(points)
            if len(ps) != 2:
                _fail("give 2 points for a %s dimension" % kd)
            ia, ib = _vert_ref(v, ps[0]), _vert_ref(v, ps[1])
            refs = [(v, "Vertex%d" % ia[0]), (v, "Vertex%d" % ib[0])]
            e = Part.makeLine(Vector(ia[1].x, ia[1].y, 0), Vector(ib[1].x, ib[1].y, 0))
        elif edge is None and near is None and kd in ("horizontal", "vertical"):
            vs = _vverts(v)
            if len(vs) < 2:
                _fail("%s has no vertices" % v.Label)
            key = (lambda ip: ip[1].x) if kd == "horizontal" else (lambda ip: ip[1].y)
            ia, ib = min(vs, key=key), max(vs, key=key)
            refs = [(v, "Vertex%d" % ia[0]), (v, "Vertex%d" % ib[0])]
            e = Part.makeLine(Vector(ia[1].x, ia[1].y, 0), Vector(ib[1].x, ib[1].y, 0))
        else:
            want = _is_line
            if kd == "horizontal":
                want = lambda x: _is_line(x) and abs(x.Vertexes[0].Point.y - x.Vertexes[-1].Point.y) < 1e-6
            elif kd == "vertical":
                want = lambda x: _is_line(x) and abs(x.Vertexes[0].Point.x - x.Vertexes[-1].Point.x) < 1e-6
            elif kd == "chamfer":
                want = lambda x: _is_line(x) and abs(x.Vertexes[0].Point.x - x.Vertexes[-1].Point.x) > 1e-6 and abs(
                    x.Vertexes[0].Point.y - x.Vertexes[-1].Point.y) > 1e-6
            i, e = _edge_ref(v, edge, near, want)
            refs = [(v, "Edge%d" % i)]
        dm = _new_dim(d, pg, v, typ, refs)
        if typ in ("Radius", "Diameter"):
            c, r = e.Curve.Center, e.Curve.Radius
            n_r = len(_dims_of(v, "Radius")) + len(_dims_of(v, "Diameter")) - 1
            a_r = math.radians(45 + 70 * n_r)   # each further radius/diameter goes round the circle
            dm.X, dm.Y = c.x + (r + 10) * math.cos(a_r), -c.y + (r + 10) * math.sin(a_r)
        elif typ == "Angle":
            a, b = e.Vertexes[0].Point, e.Vertexes[-1].Point
            dm.X, dm.Y = (a.x + b.x) / 2 + 10, -(a.y + b.y) / 2 + 10
        else:
            a, b = e.Vertexes[0].Point, e.Vertexes[-1].Point
            if typ == "DistanceX":
                dm.X, dm.Y = (a.x + b.x) / 2, box[3] + 8 + 7 * (len(_dims_of(v, "DistanceX")) - 1)
            elif typ == "DistanceY":
                dm.X, dm.Y = box[2] + 8 + 7 * (len(_dims_of(v, "DistanceY")) - 1), -(a.y + b.y) / 2
            else:
                u = b - a
                nrm = Vector(-u.y, u.x, 0).normalize() if u.Length > EPS else Vector(0, 1, 0)
                m = (a + b) * 0.5
                dm.X, dm.Y = m.x - nrm.x * 8, -m.y + nrm.y * 8
        d.recompute()
        if kd == "hole":
            r0 = e.Curve.Radius
            n = int(count) if count is not None else sum(1 for _i, x in _vedges(v) if _is_circle(x) and x.isClosed()
                                                         and abs(x.Curve.Radius - r0) < 1e-3)
            dm.FormatSpec = ("%dx " % n if n > 1 else "") + dm.FormatSpec + " " + (str(text) if text else "THRU")
        elif kd == "chamfer":
            a, b = e.Vertexes[0].Point, e.Vertexes[-1].Point
            ang = math.degrees(math.atan2(abs(b.y - a.y), abs(b.x - a.x)))
            leg = abs(b.x - a.x) / k
            dm.Arbitrary = True
            dm.FormatSpec = "%g x %g°" % (round(leg, 2), round(ang, 1))
        made.append(dm)
    if at is not None and len(made) == 1:
        p = units.point(at)
        made[0].X, made[0].Y = p.x - vx, p.y - vy
    note = []
    for dm in made:
        note = _tol(dm, tolerance, fit) or note
        _precision(dm, precision)
        if text is not None and kd not in ("hole",):
            dm.Arbitrary = True
            dm.FormatSpec = str(text).replace("$dim", "%g" % round(dm.getRawValue(), 3))
    d.recompute()
    bad = [dm for dm in made if "Invalid" in dm.State or "Error" in dm.State or abs(dm.getRawValue()) < 1e-9]
    if bad:
        _fail("TechDraw could not measure %s (%s)" % (bad[0].Label, bad[0].getStatusString() if hasattr(
            bad[0], "getStatusString") else "zero"), "pick another edge (drawing_dim action=edges view=%s) or points"
              % v.Label)
    return {"id": made[0].Label, "dims": [m.Label for m in made], "summary": "%s on %s: %s%s" % (
        kd, v.Label, ", ".join("%s = %s" % (m.Label, _txt(m)) for m in made[:10]),
        " (%s)" % ", ".join(note) if note else "")}


# ------------------------------------------------------------------ 19 title_block
FIELDS = {"title": ("title",), "number": ("drawing_number",), "drawing_number": ("drawing_number",),
          "revision": ("revision_index",), "date": ("date_of_issue",), "sheet": ("sheet_number",), "scale": ("scale",),
          "drawn": ("creator",), "checked": ("approval_person",), "approved": ("approval_person",),
          "client": ("legal_owner_1",), "project": ("supplementary_title_1", "legal_owner_2"),
          "material": ("part_material",), "type": ("document_type",), "status": ("document_status",),
          "tolerances": ("general_tolerances",), "department": ("responsible_department",),
          "language": ("language_code",), "company": ("legal_owner_1",), "address": ("legal_owner_3",)}


@tool("title_block", "Fill or change title block fields on a page (or page=all): title, project, client, number, "
      "scale, date (today), drawn, checked, revision, sheet (auto = x of y), or any raw field in fields JSON; no "
      "values lists the fields")
def title_block(page, fields=None, title=None, project=None, client=None, number=None, scale=None, date=None,
                drawn=None, checked=None, revision=None, sheet=None, material=None):
    d = _doc()
    allp = _pages(d)
    sel = allp if str(page).strip().lower() == "all" else [_page(page)]
    if not sel:
        _fail("the model has no drawing pages")
    given = {k: v for k, v in (("title", title), ("project", project), ("client", client), ("number", number),
                               ("scale", scale), ("date", date), ("drawn", drawn), ("checked", checked),
                               ("revision", revision), ("sheet", sheet), ("material", material)) if v is not None}
    raw = _jobj(fields, "fields") if fields is not None else {}
    if not given and not raw:
        et = dict(sel[0].Template.EditableTexts)
        return {"id": sel[0].Label, "fields": et, "summary": "%s title block: %s" % (sel[0].Label, ", ".join(
            "%s='%s'" % kv for kv in sorted(et.items())))}
    changed = []
    for pg in sel:
        et = dict(pg.Template.EditableTexts)
        new = {}
        for k, val in given.items():
            key = next((f for f in FIELDS[k] if f in et), None)
            if key is None:
                if len(sel) == 1:
                    _fail("this title block has no %s field" % k, "fields: %s; set any of them with fields='{...}'" %
                          ", ".join(sorted(et)))
                continue
            s = str(val)
            if k == "date" and s.lower() == "today":
                s = datetime.date.today().isoformat()
            if k == "sheet" and s.lower() == "auto":
                s = "%d / %d" % (allp.index(pg) + 1, len(allp))
            if k == "scale" and re.match(r"^[\d.]+\s*[:/]\s*[\d.]+$", s):
                s = _scale_txt(_scale_num(s))
            new[key] = s
        for key, val in raw.items():
            if key not in et:
                _fail("no field %r in %s's title block" % (key, pg.Label), "fields: " + ", ".join(sorted(et)))
            new[key] = str(val)
        et.update(new)
        pg.Template.EditableTexts = et
        changed.append((pg.Label, new))
    return {"id": sel[0].Label, "summary": "title block%s: %s" % ("s" if len(changed) > 1 else "", "; ".join(
        "%s: %s" % (lab, ", ".join("%s='%s'" % kv for kv in new.items())) for lab, new in changed[:6]))}


# ------------------------------------------------------------------ 20 revision
def _bump(r):
    r = str(r or "").strip()
    if not r or r == "-":
        return "A"
    m = re.match(r"^(.*?)(\d+)$", r)
    if m:
        return "%s%d" % (m.group(1), int(m.group(2)) + 1)
    if re.match(r"^[A-Z]+$", r):
        s = list(r)
        i = len(s) - 1
        while i >= 0 and s[i] == "Z":
            s[i] = "A"
            i -= 1
        if i < 0:
            return "A" + "".join(s)
        s[i] = chr(ord(s[i]) + 1)
        return "".join(s)
    return r + "1"


def _cloud_path(x, y, w, h, arc):
    """Scalloped rectangle (svg, y down) with bumps of about arc mm."""
    pts = []
    for (x0, y0), (x1, y1) in (((x, y), (x + w, y)), ((x + w, y), (x + w, y + h)), ((x + w, y + h), (x, y + h)),
                               ((x, y + h), (x, y))):
        n = max(2, int(round(math.hypot(x1 - x0, y1 - y0) / arc)))
        for i in range(n):
            pts.append((x0 + (x1 - x0) * i / n, y0 + (y1 - y0) * i / n))
    pts.append(pts[0])
    d = "M %.3f %.3f" % pts[0]
    for a, b in zip(pts, pts[1:]):
        r = math.hypot(b[0] - a[0], b[1] - a[1]) / 2
        d += " A %.3f %.3f 0 0 1 %.3f %.3f" % (r, r, b[0], b[1])
    return d


@tool("revision", "Drawing revisions: action=add bumps the page's revision (A->B, P1->P2 or rev=), logs date/note/by "
      "in a revision table on the page, and can cloud the change (cloud='x,y,w,h' paper mm or a view label); "
      "action=list; page=all revises every sheet")
def revision(page, action="add", note=None, rev=None, date=None, by=None, cloud=None):
    d = _doc()
    act = str(action).strip().lower()
    if act not in ("add", "list"):
        _fail("action must be add or list")
    sel = _pages(d) if str(page).strip().lower() == "all" else [_page(page)]
    if act == "list":
        pg = sel[0]
        log = json.loads(pg.AIRevisions) if "AIRevisions" in pg.PropertiesList and pg.AIRevisions else []
        return {"id": pg.Label, "revisions": log, "summary": "%s: %s" % (pg.Label, "; ".join(
            "%s %s %s" % (r["rev"], r["date"], r["note"]) for r in log) or "no revisions yet")}
    if not note:
        _fail("add needs note: what changed", "e.g. note='Kitchen window widened to 1.5 m'")
    out = []
    for pg in sel:
        W, H = _paper(pg)
        et = dict(pg.Template.EditableTexts)
        log = json.loads(pg.AIRevisions) if "AIRevisions" in pg.PropertiesList and pg.AIRevisions else []
        cur = log[-1]["rev"] if log else ""     # the template's own placeholder is not a revision
        r = str(rev).strip() if rev else _bump(cur)
        entry = {"rev": r, "date": str(date or datetime.date.today().isoformat()), "note": str(note),
                 "by": str(by or et.get("creator", "") or "")}
        log.append(entry)
        if "AIRevisions" not in pg.PropertiesList:
            pg.addProperty("App::PropertyString", "AIRevisions", "AI", "revision log (JSON)")
        pg.AIRevisions = json.dumps(log)
        if "revision_index" in et:
            et["revision_index"] = r
            pg.Template.EditableTexts = et
        for v in list(pg.Views):
            if v.Label.startswith("%s revisions" % pg.Label) or v.Label.startswith("%s rev %s cloud" % (pg.Label, r)):
                pg.removeView(v)
                d.removeObject(v.Name)
        rows = [["REV", "DATE", "DESCRIPTION", "BY"]] + [[x["rev"], x["date"], x["note"][:60], x["by"]] for x in log]
        segs, texts, tw, th = _table_layout(rows, 2.5, None, "REVISIONS", True)
        _symbol(d, pg, _layout_svg(segs, texts, 0.2), tw, th, (W - 10 - tw / 2, 76 + th / 2), "%s revisions" % pg.Label)
        made = ""
        if cloud is not None:
            c = str(cloud).strip()
            nums = c.split(",")
            if len(nums) == 4 and all(re.match(r"^\s*-?[\d.]+\s*(mm)?\s*$", x) for x in nums):
                x, y, w, h = [units.length(n) for n in nums]
            else:
                v = _view(pg, c)
                bx = _vbox(v) if hasattr(v, "getVisibleEdges") else (-15, -10, 15, 10)
                vx, vy = sp.view_pos(v)
                x, y, w, h = vx + bx[0] - 4, vy + bx[1] - 4, bx[2] - bx[0] + 8, bx[3] - bx[1] + 8
            if w <= 0 or h <= 0 or x < 0 or y < 0 or x + w > W or y + h > H:
                _fail("the cloud %g,%g %gx%g mm is off the %gx%g mm paper" % (x, y, w, h, W, H),
                      "cloud='x,y,w,h' in paper mm (x,y = bottom-left corner) or a view label")
            m = 4.0
            body = '<path d="%s" fill="none" stroke="#d01010" stroke-width="0.35"/>' % _cloud_path(m, m + 7, w, h, 6.0)
            body += ('<path d="M %.2f 1 L %.2f 8 L %.2f 8 Z" fill="none" stroke="#d01010" stroke-width="0.3"/>' % (
                m + w - 2, m + w - 6, m + w + 2)) + _svg_text(m + w - 2, 7, r, 3.0, "middle", True, "#d01010")
            _symbol(d, pg, body, w + 2 * m, h + 2 * m + 7, (x + w / 2, y + h / 2 + 3.5), "%s rev %s cloud" % (pg.Label, r))
            made = ", clouded %gx%g mm" % (round(w, 1), round(h, 1))
        out.append("%s rev %s%s" % (pg.Label, r, made))
    return {"id": sel[0].Label, "summary": "%s: '%s' (%s)" % ("; ".join(out[:6]), note, entry["date"])}


# ------------------------------------------------------------------ 21 drawing_symbol
GDT = {"straightness": "⏤", "flatness": "⏥", "circularity": "○", "cylindricity": "⌭",
       "profile_line": "⌒", "profile_surface": "⌓", "parallelism": "∥", "perpendicularity": "⟂",
       "angularity": "∠", "position": "⌖", "concentricity": "◎", "symmetry": "⌯",
       "runout": "↗", "total_runout": "⌰"}
WELDS = ("fillet", "butt", "v", "bevel", "plug", "spot")


class _Sk:
    """Symbol sketch in paper mm (y down); wraps itself into a DrawViewSymbol at the end."""

    def __init__(self):
        self.out, self.xs, self.ys = [], [], []

    def _pt(self, x, y):
        self.xs.append(x)
        self.ys.append(y)

    def line(self, pts, w=0.25, fill=None):
        for x, y in pts:
            self._pt(x, y)
        self.out.append(("path", [pts], fill or "none", w))

    def circle(self, x, y, r, w=0.25, fill=None):
        self._pt(x - r, y - r)
        self._pt(x + r, y + r)
        self.out.append(("circle", x, y, r, w, fill or "none"))

    def text(self, x, y, s, size=3.5, anchor="start", bold=False):
        wd = len(str(s)) * size * 0.6
        x0 = x - (wd / 2 if anchor == "middle" else wd if anchor == "end" else 0)
        self._pt(x0, y - size)
        self._pt(x0 + wd, y + size * 0.25)
        self.out.append(("text", x, y, s, size, anchor, bold))

    def place(self, d, page, label):
        m = 1.0
        x0, y0 = min(self.xs) - m, min(self.ys) - m
        w, h = max(self.xs) + m - x0, max(self.ys) + m - y0
        body = []
        for it in self.out:
            if it[0] == "circle":
                _c, x, y, r, sw, fill = it
                body.append('<circle cx="%.3f" cy="%.3f" r="%.3f" fill="%s" stroke="#000000" stroke-width="%.2f"/>' % (
                    x - x0, y - y0, r, fill, sw))
            elif it[0] == "text":
                _t, x, y, s, size, an, b = it
                body.append(_svg_text(x - x0, y - y0, s, size, an, b))
            else:
                _f, (pts,), fill, sw = it
                body.append('<path d="M %s" fill="%s" stroke="#000000" stroke-width="%.2f"/>' % (
                    " L ".join("%.3f %.3f" % (x - x0, y - y0) for x, y in pts), fill, sw))
        H = _paper(page)[1]
        return _symbol(d, page, "\n".join(body), w, h, (x0 + w / 2, H - (y0 + h / 2)), label)


@tool("drawing_symbol", "Engineering symbols on a page at 'x,y' (paper mm), optional leader to 'to': kind=gdt "
      "(characteristic, tolerance, datums, diameter zone), datum (letter), surface (ra, process), weld (weld type, "
      "size, side, all_around, field), section_marker (points 'x1,y1; x2,y2', letter, looking)")
def drawing_symbol(page, kind, at=None, to=None, characteristic="flatness", tolerance="0.05", datums=None,
                   diameter=False, letter="A", ra="3.2", process="removal", weld="fillet", size=None, side="arrow",
                   all_around=False, field=False, points=None, looking="up", name=None):
    d = _doc()
    pg = _page(page)
    W, H = _paper(pg)
    k = str(kind).strip().lower()
    kinds = ("gdt", "datum", "surface", "weld", "section_marker")
    if k not in kinds:
        _fail("unknown kind %r" % kind, "kinds: " + ", ".join(kinds))
    sk = _Sk()

    def pp(v):
        p = units.point(v)
        if not (0 <= p.x <= W and 0 <= p.y <= H):
            _fail("%g,%g is off the %gx%g mm paper" % (p.x, p.y, W, H), "paper mm from the bottom-left corner")
        return p.x, H - p.y
    if k == "section_marker":
        ps = _pts(points) if points is not None else []
        if len(ps) != 2:
            _fail("section_marker needs points: the two ends of the cut line", "e.g. points='60,150; 200,150'")
        (ax, ay), (bx, by) = pp("%g,%g" % (ps[0].x, ps[0].y)), pp("%g,%g" % (ps[1].x, ps[1].y))
        look = str(looking).strip().lower()
        dv = {"up": (0, -1), "down": (0, 1), "left": (-1, 0), "right": (1, 0)}.get(look)
        if dv is None:
            _fail("looking must be up, down, left or right")
        sk.line([(ax, ay), (bx, by)], 0.18)
        L = math.hypot(bx - ax, by - ay) or 1
        ux, uy = (bx - ax) / L, (by - ay) / L
        sk.line([(ax, ay), (ax + ux * 6, ay + uy * 6)], 0.7)
        sk.line([(bx, by), (bx - ux * 6, by - uy * 6)], 0.7)
        for x, y in ((ax, ay), (bx, by)):
            tx, ty = x + dv[0] * 8, y + dv[1] * 8
            sk.line([(x, y), (tx, ty)], 0.35)
            sk.line([(tx, ty), (tx - dv[0] * 2.5 - dv[1] * 1.0, ty - dv[1] * 2.5 + dv[0] * 1.0),
                     (tx - dv[0] * 2.5 + dv[1] * 1.0, ty - dv[1] * 2.5 - dv[0] * 1.0), (tx, ty)], 0.2, "#000000")
            sk.text(tx + dv[0] * 3 + (0 if dv[0] else 4), ty + dv[1] * 4 + 1.5, letter, 5, "middle", True)
        what = "section %s-%s marker looking %s" % (letter, letter, look)
    else:
        if at is None:
            _fail("give at: where the symbol goes (paper mm)", "e.g. at='120,180'")
        x, y = pp(at)
        if k == "gdt":
            ch = str(characteristic).strip().lower().replace(" ", "_")
            if ch not in GDT:
                _fail("unknown characteristic %r" % characteristic, "characteristics: " + ", ".join(GDT))
            cells = [GDT[ch], ("⌀" if _bool(diameter, "diameter") else "") + str(tolerance)] + _list(datums or "")
            hgt = 7.0
            cx = x
            for i, c in enumerate(cells):
                w = max(7.0, len(c) * 2.3 + 3)
                sk.line([(cx, y), (cx + w, y), (cx + w, y + hgt), (cx, y + hgt), (cx, y)], 0.3)
                sk.text(cx + w / 2, y + hgt * 0.7, c, 3.5 if i else 4.2, "middle")
                cx += w
            what = "%s %s%s" % (ch, cells[1], " to datum %s" % "|".join(cells[2:]) if len(cells) > 2 else "")
            anchor = (x, y + hgt / 2)
        elif k == "datum":
            sk.line([(x - 3.5, y - 7), (x + 3.5, y - 7), (x + 3.5, y), (x - 3.5, y), (x - 3.5, y - 7)], 0.3)
            sk.text(x, y - 2, letter, 4.2, "middle", True)
            tip = pp(to) if to is not None else (x, y + 6)
            sk.line([(x, y), tip], 0.25)
            sk.line([(tip[0] - 2, tip[1]), (tip[0] + 2, tip[1]), (tip[0], tip[1] - 2.5), (tip[0] - 2, tip[1])], 0.2,
                    "#000000")
            to = None
            what = "datum %s" % letter
            anchor = (x, y)
        elif k == "surface":
            p = str(process).strip().lower()
            if p not in ("removal", "no_removal", "any"):
                _fail("process must be removal, no_removal or any")
            sk.line([(x - 3, y - 5.2), (x, y), (x + 6, y - 10.4), (x + 6 + max(8, len(str(ra)) * 2.2 + 5), y - 10.4)],
                    0.25)
            if p == "removal":
                sk.line([(x - 3, y - 5.2), (x + 3, y - 5.2)], 0.25)
            elif p == "no_removal":
                sk.circle(x, y - 3.2, 1.6, 0.25)
            sk.text(x + 7, y - 11.6, "Ra %s" % ra, 3.0)
            what = "surface finish Ra %s (%s)" % (ra, p.replace("_", " "))
            anchor = (x, y)
        else:
            wt = str(weld).strip().lower()
            if wt not in WELDS:
                _fail("unknown weld %r" % weld, "welds: " + ", ".join(WELDS))
            sd = str(side).strip().lower()
            if sd not in ("arrow", "other", "both"):
                _fail("side must be arrow, other or both")
            sk.line([(x, y), (x + 24, y)], 0.3)
            for s in (("arrow", 1), ("other", -1)):
                if sd not in (s[0], "both"):
                    continue
                g = s[1]
                bx = x + 9
                if wt == "fillet":
                    sk.line([(bx, y), (bx, y + 4 * g), (bx + 4, y), (bx, y)], 0.25)
                elif wt == "butt":
                    sk.line([(bx, y), (bx, y + 4 * g)], 0.25)
                    sk.line([(bx + 2, y), (bx + 2, y + 4 * g)], 0.25)
                elif wt == "v":
                    sk.line([(bx - 2, y + 4 * g), (bx + 1, y), (bx + 4, y + 4 * g)], 0.25)
                elif wt == "bevel":
                    sk.line([(bx, y + 4 * g), (bx, y), (bx + 3, y + 4 * g)], 0.25)
                elif wt == "plug":
                    sk.line([(bx, y), (bx, y + 3 * g), (bx + 5, y + 3 * g), (bx + 5, y)], 0.25)
                else:
                    sk.circle(bx + 2, y, 2, 0.25)
                if size is not None:
                    sk.text(bx - 1.5, y + (3.5 if g > 0 else -1), "%g" % units.length(size), 3.0, "end")
            if _bool(all_around, "all_around"):
                sk.circle(x, y, 1.6, 0.25)
            if _bool(field, "field"):
                sk.line([(x, y), (x, y - 6), (x + 4, y - 5), (x, y - 4)], 0.25, "#000000")
            what = "%s weld%s, %s side%s" % (wt, " %s" % fl(units.length(size)) if size is not None else "", sd,
                                             ", all around" if _bool(all_around, "all_around") else "")
            anchor = (x, y)
        if to is not None:
            tx, ty = pp(to)
            sk.line([anchor, (tx, ty)], 0.25)
            dx, dy = anchor[0] - tx, anchor[1] - ty
            n = math.hypot(dx, dy) or 1
            ux, uy = dx / n, dy / n
            sk.line([(tx, ty), (tx + ux * 3 - uy, ty + uy * 3 + ux), (tx + ux * 3 + uy, ty + uy * 3 - ux), (tx, ty)],
                    0.2, "#000000")
    v = sk.place(d, pg, _uniq(d, name or {"gdt": "GD&T frame", "datum": "Datum %s" % letter, "surface": "Surface "
                                          "finish", "weld": "Weld symbol", "section_marker": "Section %s marker" %
                                          letter}[k]))
    return {"id": v.Label, "summary": "%s on %s: %s at %g,%g mm" % (v.Label, pg.Label, what, round(sp._n(v.X), 1),
                                                                     round(sp._n(v.Y), 1))}


# ------------------------------------------------------------------ 22 print_sheet
def _printers():
    try:
        r = subprocess.run(["lpstat", "-p"], capture_output=True, text=True, timeout=20)
        names = re.findall(r"^printer\s+(\S+)", r.stdout, re.M)
        r2 = subprocess.run(["lpstat", "-d"], capture_output=True, text=True, timeout=20)
        m = re.search(r":\s*(\S+)\s*$", r2.stdout.strip())
        return names, (m.group(1) if m and "no system default" not in r2.stdout else None)
    except Exception:
        return [], None


def _plot_symbols(pg, weights):
    """Regenerate sheet drawings with pen widths per layer (mm); {} when no weights."""
    if not weights:
        return {}
    d = pg.Document
    wmap = _jobj(weights, "weights")
    lays = {g.Label: g for g in _layers(d)}
    bad = [k for k in wmap if k not in lays]
    if bad:
        _fail("no layer %s" % ", ".join(bad), "layers: %s" % (", ".join(lays) or "none (make them with the layer tool)"))
    sp.WEIGHTS.clear()
    for lab, mm in wmap.items():
        for o in lays[lab].Group:
            sp.WEIGHTS[(d.Name, o.Name)] = float(mm)
    out = {}
    try:
        for v in sp.page_views(pg):
            g = d.getObject(getattr(v, "AISheet", "") or "") if "AISheet" in v.PropertiesList else None
            if g is None or v.TypeId != "TechDraw::DrawViewSymbol":
                continue
            m = re.search(r'viewBox="0 0 ([\d.]+) ([\d.]+)"', v.Symbol)
            items, bb, _sizes = sp._collect(g)
            if not m or not items or bb.XLength <= 0:
                continue
            w, h = float(m.group(1)), float(m.group(2))
            s = w / bb.XLength
            body = sp._svg_body(items, bb, s, max(bb.XLength, bb.YLength))
            out[v.Name] = ('<svg xmlns="http://www.w3.org/2000/svg" version="1.1" width="%.4f" height="%.4f" '
                           'viewBox="0 0 %.4f %.4f">\n%s\n</svg>' % (w * sp.PX_MM, h * sp.PX_MM, w, h, body))
    finally:
        sp.WEIGHTS.clear()
    return out


@tool("print_sheet", "Print or plot sheets at true scale: writes a plot PDF (monochrome=true prints colours black, "
      "weights='{\"Walls\":0.5}' sets pen mm per layer) and sends it to printer=<name> (or default; printer=list "
      "shows printers); preview=<png> renders the first sheet", mutates=False)
def print_sheet(pages="all", printer=None, monochrome=True, weights=None, copies=1, paper=None, path=None,
                preview=None):
    d = _doc()
    pr = str(printer).strip() if printer is not None else None
    if pr and pr.lower() == "list":
        names, dflt = _printers()
        return {"id": dflt or "printers", "printers": names, "summary": "printers: %s%s" % (
            ", ".join(names) or "none set up", "; default %s" % dflt if dflt else "")}
    allp = _pages(d)
    if not allp:
        _fail("the model has no drawing pages", "make sheets first (drawing_set, eng_drawing, sheet_set action=new)")
    sel = allp if str(pages).strip().lower() == "all" else [_page(x) for x in _list(pages)]
    n = int(copies)
    if not 1 <= n <= 50:
        _fail("copies must be 1-50")
    mono = _bool(monochrome, "monochrome")
    svgs = [sp.page_svg(pg, mono=mono, symbols=_plot_symbols(pg, weights)) for pg in sel]
    out = _out_path(path, _safe(d.Label) + "_plot", ".pdf") if path else os.path.join(
        tempfile.mkdtemp(prefix="aiplot"), _safe(d.Label) + "_plot.pdf")
    sp.svg_to_pdf(svgs, out)
    papers = sorted({str(getattr(pg.Template, "AIPaper", "") or "%gx%g" % _paper(pg)) for pg in sel})
    res = {"id": sel[0].Label, "pdf": out}
    if preview:
        exe = shutil.which("rsvg-convert") or "/opt/homebrew/bin/rsvg-convert"
        pv = os.path.expanduser(str(preview))
        tmp = os.path.join(tempfile.mkdtemp(prefix="aiprev"), "p.svg")
        with open(tmp, "w", encoding="utf-8") as fh:
            fh.write(svgs[0])
        r = subprocess.run([exe, "-f", "png", "-d", "100", "-p", "100", "-b", "white", "-o", pv, tmp],
                           capture_output=True, timeout=120) if os.path.exists(exe) else None
        if r is None or r.returncode != 0:
            _fail("could not render the preview", "install librsvg (brew install librsvg); the PDF is at %s" % out)
        res["preview"] = pv
    sent = ""
    if pr:
        names, dflt = _printers()
        dest = dflt if pr.lower() == "default" else pr
        if not dest or dest not in names:
            _fail("no printer %r" % pr, "printers: %s (printer=list); the plot PDF is at %s" % (
                ", ".join(names) or "none set up", out))
        cmd = ["lp", "-d", dest, "-n", str(n)]
        if paper or len(papers) == 1:
            cmd += ["-o", "media=%s" % (str(paper or papers[0]))]
        r = subprocess.run(cmd + [out], capture_output=True, text=True, timeout=60)
        if r.returncode != 0:
            _fail("printing failed: %s" % (r.stderr.strip() or r.stdout.strip()), "the plot PDF is at %s" % out)
        sent = "; sent %d cop%s to %s (%s)" % (n, "y" if n == 1 else "ies", dest, r.stdout.strip()[:60])
    res["summary"] = "plot of %d sheet(s) on %s, %s%s: %s%s" % (
        len(sel), "/".join(papers), "monochrome" if mono else "colour", ", pen widths by layer" if weights else "",
        out, sent or "; not printed (give printer=<name>, printer=list shows them)")
    return res


# ------------------------------------------------------------------ 23 drawing_annotate
ANNOTATE = ("centerlines", "centermark", "centerline", "cosmetic_line", "cosmetic_circle", "thread", "note",
            "rich_text", "leader")


def _cyl_faces(srcs, dia=None):
    out = []
    for s in srcs:
        for f in s.Shape.Faces:
            su = f.Surface
            if type(su).__name__ != "Cylinder":
                continue
            if dia is not None and abs(2 * su.Radius - dia) > 0.05:
                continue
            a = Vector(su.Axis).normalize()
            ts = [(vx.Point - su.Center).dot(a) for vx in f.Vertexes]
            if len(ts) < 2:
                bb = f.BoundBox
                ts = [(Vector(x, y, z) - su.Center).dot(a) for x in (bb.XMin, bb.XMax) for y in (bb.YMin, bb.YMax)
                      for z in (bb.ZMin, bb.ZMax)]
            p0, p1 = su.Center + a * min(ts), su.Center + a * max(ts)
            inside = s.Shape.isInside((p0 + p1) * 0.5, 1e-3, True)
            out.append((s, su.Radius, a, p0, p1, inside))
    return out


@tool("drawing_annotate", "Drawing view annotations: centerlines (auto for every hole/shaft), centermark (circles), "
      "centerline (between edge='Edge1,Edge3'), cosmetic_line (points), cosmetic_circle (at, radius), thread "
      "(diameter: thin minor/major lines + 3/4 circles), note / rich_text at 'x,y' paper mm, leader (to model point)")
def drawing_annotate(view=None, kind="centerlines", page=None, edge=None, points=None, at=None, radius=None,
                     diameter=None, text=None, to=None, size=None):
    import TechDraw  # noqa: F401
    d = _doc()
    k = str(kind).strip().lower()
    if k not in ANNOTATE:
        _fail("unknown kind %r" % kind, "kinds: " + ", ".join(ANNOTATE))
    if k == "note" and view is None:
        if page is None:
            _fail("note needs page (or view)")
        pg, v = _page(page), None
    else:
        if view is None:
            _fail("%s needs view: the drawing view" % k, "sheet_view action=list page=... lists views")
        pg, v = _find_view(view, page, part=k not in ("note", "rich_text"))
    W, H = _paper(pg)
    if k in ("note", "rich_text"):
        if not text:
            _fail("%s needs text" % k)
        if at is None:
            _fail("%s needs at: paper mm 'x,y' from the bottom-left" % k, "e.g. at='40,60'")
        p = units.point(at)
        if not (0 <= p.x <= W and 0 <= p.y <= H):
            _fail("%g,%g is off the %gx%g mm paper" % (p.x, p.y, W, H))
        if k == "note":
            o = d.addObject("TechDraw::DrawViewAnnotation", "Note")
            o.Text = str(text).replace("\\n", "\n").split("\n")
            o.TextSize = units.length(size) if size is not None else 3.5
            pg.addView(o)
            o.X, o.Y = p.x, p.y
        else:
            o = d.addObject("TechDraw::DrawRichAnno", "RichText")
            body = str(text)
            o.AnnoText = body if re.search(r"</?[a-zA-Z][^>]*>", body) else "<p>%s</p>" % escape(body).replace("\\n", "<br/>")
            pg.addView(o)
            if v is not None:
                o.AnnoParent = v
                vx, vy = sp.view_pos(v)
                o.X, o.Y = p.x - vx, p.y - vy
            else:
                o.X, o.Y = p.x, p.y
        o.Label = _uniq(d, "Note")
        return {"id": o.Label, "summary": "%s on %s at %g,%g mm: %s" % (o.Label, pg.Label, p.x, p.y, str(text)[:60])}
    k_s = _vscale(v)
    srcs = _sources(v)
    nview = Vector(v.Direction).normalize()
    made = 0
    if k == "centerlines" or k == "thread":
        dia = units.length(diameter) if diameter is not None else None
        if k == "thread" and dia is None:
            _fail("thread needs diameter: the nominal size", "e.g. diameter=8mm for M8")
        cyls = _cyl_faces(srcs, dia)
        if not cyls:
            _fail("%s has no %sround faces%s" % (v.Label, "" if dia is None else "%s " % fl(dia), " to mark"),
                  "centre lines go on holes and shafts")
        seen = set()
        for s, r, a, p0, p1, inside in cyls:
            end_on = abs(a.dot(nview)) > 0.99
            c = _to_local(v, (p0 + p1) * 0.5)
            key = (round(c.x, 2), round(c.y, 2), round(r, 2), end_on)
            if key in seen:
                continue
            seen.add(key)
            if k == "centerlines":
                if end_on:
                    e = r + 2.5 / k_s
                    v.makeCosmeticLine(c - Vector(e, 0, 0), c + Vector(e, 0, 0), 4, 0.18)
                    v.makeCosmeticLine(c - Vector(0, e, 0), c + Vector(0, e, 0), 4, 0.18)
                else:
                    a0, a1 = _to_local(v, p0), _to_local(v, p1)
                    u = a1 - a0
                    if u.Length < 1e-6:
                        continue
                    u.normalize()
                    ext = 2.5 / k_s
                    v.makeCosmeticLine(a0 - u * ext, a1 + u * ext, 4, 0.18)
                made += 1
                continue
            rr = r * 0.85 if inside else r / 0.85     # shaft: minor diameter inside; hole: major diameter outside
            if end_on:
                v.makeCosmeticCircleArc(c, rr, 0.0, 270.0, 1, 0.18)
            else:
                a0, a1 = _to_local(v, p0), _to_local(v, p1)
                u = a1 - a0
                if u.Length < 1e-6:
                    continue
                u.normalize()
                nn = Vector(-u.y, u.x, 0)
                for sgn in (1, -1):
                    v.makeCosmeticLine(a0 + nn * rr * sgn, a1 + nn * rr * sgn, 1, 0.18)
            made += 1
        what = ("centre lines on %d hole(s)/shaft(s)" % made) if k == "centerlines" else (
            "thread marks on %d %s face(s) (%s)" % (made, fl(dia), "external" if cyls[0][5] else "internal"))
    elif k == "centermark":
        circ = [(i, e) for i, e in _vedges(v) if _is_circle(e)]
        if edge is not None:
            want = {int(re.sub(r"\D", "", x)) for x in _list(edge)}
            circ = [(i, e) for i, e in circ if i in want]
        if not circ:
            _fail("%s has no circles%s" % (v.Label, " among %s" % edge if edge else ""),
                  "drawing_dim action=edges view=%s lists the edges" % v.Label)
        seen = set()
        for i, e in circ:
            c = Vector(e.Curve.Center.x / k_s, -e.Curve.Center.y / k_s, 0)
            r = e.Curve.Radius / k_s
            key = (round(c.x, 2), round(c.y, 2))
            if key in seen:
                continue
            seen.add(key)
            ext = r + 2.5 / k_s
            v.makeCosmeticLine(c - Vector(ext, 0, 0), c + Vector(ext, 0, 0), 4, 0.18)
            v.makeCosmeticLine(c - Vector(0, ext, 0), c + Vector(0, ext, 0), 4, 0.18)
            made += 1
        what = "centre marks on %d circle(s)" % made
    elif k == "centerline":
        es = dict(_vedges(v))
        ids = [int(re.sub(r"\D", "", x) or -1) for x in _list(edge or "")]
        if len(ids) != 2 or any(i not in es for i in ids) or not all(_is_line(es[i]) for i in ids):
            _fail("centerline needs edge='EdgeA,EdgeB': two straight edges", "drawing_dim action=edges view=%s lists "
                  "them" % v.Label)
        e1, e2 = es[ids[0]], es[ids[1]]
        a1, b1 = e1.Vertexes[0].Point, e1.Vertexes[-1].Point
        a2, b2 = e2.Vertexes[0].Point, e2.Vertexes[-1].Point
        if (b1 - a1).dot(b2 - a2) < 0:
            a2, b2 = b2, a2
        m0, m1 = (a1 + a2) * 0.5, (b1 + b2) * 0.5
        u = (m1 - m0)
        if u.Length < 1e-6:
            _fail("the two edges give no centre line")
        u.normalize()
        ext = 2.5
        m0, m1 = m0 - u * ext, m1 + u * ext
        v.makeCosmeticLine(Vector(m0.x / k_s, -m0.y / k_s, 0), Vector(m1.x / k_s, -m1.y / k_s, 0), 4, 0.18)
        made = 1
        what = "centre line between Edge%d and Edge%d" % tuple(ids)
    elif k == "cosmetic_line":
        ps = _pts(points) if points is not None else []
        if len(ps) < 2:
            _fail("cosmetic_line needs 2+ model points", "e.g. points='0,0,0; 100,0,0'")
        for a, b in zip(ps, ps[1:]):
            v.makeCosmeticLine(_to_local(v, a), _to_local(v, b), 1, 0.25)
            made += 1
        what = "%d cosmetic line(s)" % made
    elif k == "cosmetic_circle":
        if at is None or radius is None:
            _fail("cosmetic_circle needs at (model point) and radius")
        r = units.length(radius)
        if r <= 0:
            _fail("radius must be positive")
        v.makeCosmeticCircle(_to_local(v, units.point(at)), r, 1, 0.25)
        made = 1
        what = "cosmetic circle r %s" % fl(r)
    else:
        if to is None or at is None or not text:
            _fail("leader needs to (model point it points at), at (paper mm where the text sits) and text")
        vx, vy = sp.view_pos(v)
        q = _to_local(v, units.point(to)) * k_s
        p = units.point(at)
        ll = d.addObject("TechDraw::DrawLeaderLine", "Leader")
        pg.addView(ll)
        ll.LeaderParent = v
        ll.X, ll.Y = q.x, q.y
        ll.WayPoints = [Vector(0, 0, 0), Vector(p.x - vx - q.x, p.y - vy - q.y, 0)]
        note = d.addObject("TechDraw::DrawViewAnnotation", "Note")
        note.Text = str(text).split("\n")
        note.TextSize = units.length(size) if size is not None else 3.5
        pg.addView(note)
        note.X, note.Y = p.x + 2 + len(note.Text[0]) * 0.9, p.y + 1
        ll.Label = _uniq(d, "Leader")
        return {"id": ll.Label, "summary": "%s from %s on %s to %g,%g mm: %s" % (
            ll.Label, _xy(units.point(to)), v.Label, p.x, p.y, str(text)[:60])}
    d.recompute()
    return {"id": v.Label, "summary": "%s: %s" % (v.Label, what), "count": made}


PT = "'x,y' (units ok, e.g. '3m,2m'; plain numbers are mm)"
PAPER_PT = "'x,y' in paper mm from the page's bottom-left corner"
REFS = "object label, comma-separated labels or a JSON list; a folder means its contents"
PAGE = "drawing page label (TechDraw page; sheet_set action=list shows them)"
DOCS = {
    "annotation_style": {
        "action": "set (make or edit the style, default), apply (to refs / all), list, delete",
        "name": "style name, e.g. 'Plan 1:100'",
        "font": "font name, e.g. Arial or osifont",
        "text_height": "text height on paper, e.g. 2.5mm (scale makes it 250 mm on the model at 1:100)",
        "arrow": "dimension arrow: arrow, tick, tick-2, dot, circle or none",
        "arrow_size": "arrow size on paper, e.g. 2mm",
        "precision": "decimals shown in dimensions, 0-6",
        "unit": "dimension unit: mm, cm, m, in, ft (empty = document units)",
        "scale": "drawing scale the style is for: 1:100, 1:50, 2:1 ...",
        "line_width": "annotation line width in px (1-5)",
        "color": "colour name, '#rrggbb' or 'r,g,b' for lines and text",
        "refs": "annotations (texts, dimensions, labels) or folders to apply the style to; " + REFS,
        "all": "true = apply to every text/dimension/label in the model",
        "example": "annotation_style name='Plan 1:100' text_height=2.5mm arrow=tick scale=1:100 precision=0 all=true",
    },
    "snap_points": {
        "refs": "objects to snap to; " + REFS,
        "kinds": "comma list of end, mid, center, quadrant, intersection, perpendicular, nearest",
        "near": "sort by distance to this point " + PT + "; needed for nearest",
        "from_point": "point to drop perpendiculars from " + PT + "; needed for perpendicular",
        "limit": "most points returned (default 30)",
        "example": "snap_points refs='Wall-line,Grid A' kinds=intersection,end near='4m,2m'",
    },
    "shape2d": {
        "kind": "polygon, ellipse, point, arc3 or donut",
        "at": "centre (polygon, ellipse, donut) or position (point) " + PT,
        "radius": "polygon: centre to corner (inscribed=true) or to side middle; donut: outer radius",
        "sides": "polygon sides 3-64 (hexagon = 6)",
        "inscribed": "true = radius to the corners, false = to the middle of the sides",
        "rx": "ellipse half-width along x", "ry": "ellipse half-height along y",
        "points": "arc3: 'start; point on arc; end', e.g. '0,0; 1m,1m; 2m,0'",
        "inner": "donut inner radius (0 = filled dot)",
        "face": "true = filled face (polygon, ellipse)",
        "name": "label for the new shape",
        "example": "shape2d kind=polygon at='2m,2m' radius=600mm sides=6",
    },
    "wire_edit": {
        "action": "join, split, explode, face, sketch, bspline or heal",
        "refs": "lines/polylines to edit; " + REFS,
        "at": "split: the break point " + PT,
        "tolerance": "join/heal: largest gap closed, e.g. 5mm (default 1mm)",
        "name": "label for the result (join, face, sketch, bspline)",
        "example": "wire_edit action=join refs='Line,Line001,Line002' name=Site-boundary",
    },
    "stretch": {
        "window": "crossing window 'x1,y1; x2,y2' - corners inside it move",
        "offset": "move 'dx,dy', e.g. '1.2m,0'",
        "refs": "limit to these objects (default: every line, polyline, rectangle, wall, text and dimension)",
        "example": "stretch window='5.8m,-0.5m; 7m,4.5m' offset='1.2m,0'",
    },
    "boundary": {
        "at": "a point inside the area " + PT,
        "refs": "only use these lines/walls (default: all)",
        "z": "height to cut walls at (default 1 m above the lowest wall)",
        "face": "true = filled face, false = outline (default)",
        "name": "label for the outline",
        "example": "boundary at='2m,1.5m' face=true name=Living-floor",
    },
    "match_props": {
        "source": "object to copy from",
        "targets": "objects to change; " + REFS,
        "props": "all or a list of layer, color, line_width, text, dimension, wall, style",
        "example": "match_props source=Wall targets='Wall001,Wall002' props=wall,color",
    },
    "draw_table": {
        "rows": "JSON list of rows '[[\"No\",\"Room\",\"Area\"],[\"1\",\"Living\",\"20 m2\"]]' or 'a|b|c; d|e|f'",
        "at": "top-left corner: model " + PT + ", or " + PAPER_PT + " with page=",
        "page": "put it on this drawing page instead of the model; " + PAGE,
        "col_widths": "column widths, comma list (model units, or paper mm with page=); default fits the text",
        "text_size": "text height (default sized to the plan; 3 mm on a page)",
        "title": "title row above the table",
        "header": "true = first row bold",
        "name": "label of the table",
        "example": "draw_table rows='No|Room|Area; 1|Living|20 m2; 2|Kitchen|9 m2' at='12m,8m' title='AREA TABLE'",
    },
    "text3d": {
        "text": "the text",
        "at": "start of the baseline " + PT + " (z from the target's top face for emboss/engrave)",
        "size": "letter height, e.g. 150mm",
        "mode": "outline (flat letters), extrude (3D letters), emboss (raised on target), engrave (cut into target)",
        "depth": "extrude/emboss height or engrave depth (default 15% of size)",
        "target": "solid to emboss/engrave (needed for those modes)",
        "font": "font name (Arial, 'Arial Bold', DejaVuSans) or .ttf path",
        "rotation": "turn the text about z, e.g. 90deg",
        "name": "label for the result",
        "example": "text3d text='VILLA 12' at='0.1m,0.05m' size=60mm mode=engrave depth=3mm target=Nameplate",
    },
    "block_attributes": {
        "action": "define (tags on a block), set (values on an instance), list, table",
        "block": "block name (block action=list shows them)",
        "tags": "define: 'MARK,TYPE' or JSON '{\"MARK\": {\"at\": \"0,300\", \"default\": \"D?\", \"size\": 100}}' (at "
                "relative to the block's insertion point)",
        "instance": "set: the block reference label",
        "values": "set: JSON '{\"MARK\": \"D3\", \"TYPE\": \"Flush 900\"}'",
        "at": "table: top-left corner (model point, or paper mm with page=)",
        "page": "table: put it on this drawing page",
        "size": "text height of the attribute texts / table",
        "example": "block_attributes action=set instance='Door ref' values='{\"MARK\":\"D3\"}'",
    },
    "field_text": {
        "text": "template with {Object.Property[:format]} fields, formats m2, ft2, m, mm, or {date}, {=expression}",
        "at": "where the text goes " + PT,
        "size": "text height (default sized to the plan)",
        "page": "fill a title block field of this page instead",
        "field": "with page=: title block field key (title_block page=... lists them)",
        "action": "add (default) or refresh (re-read title block fields; model texts update themselves)",
        "name": "label for the text",
        "example": "field_text text='LIVING {Living.Area:m2} m2' at='3m,2m'",
    },
    "text_replace": {
        "find": "text to find (a regex with regex=true)",
        "replace": "replacement text",
        "scope": "all, texts (notes), labels, pages (page notes, title blocks, sheet drawings)",
        "case": "true = match case (default)",
        "regex": "true = find is a regular expression",
        "whole_word": "true = only whole words",
        "dry_run": "true = count only, change nothing",
        "example": "text_replace find='BED ROOM' replace=BEDROOM",
    },
    "purge": {
        "what": "all or a list of layers, blocks, groups, links, helpers",
        "dry_run": "true = list what would go, delete nothing",
        "example": "purge what=layers,groups dry_run=true",
    },
    "legend": {
        "items": "symbols: 'socket,switch,light,fan,db,tap,wc,hatch:brick' or JSON '[{\"symbol\":\"light\",\"text\":"
                 "\"LED 12W\"}]'; symbols: " + ", ".join(SYMBOLS) + "; hatches: hatch:" + "|".join(PATTERNS),
        "refs": "collect the symbols and hatches used in this sheet group instead of items",
        "at": "top-left corner: model " + PT + ", or " + PAPER_PT + " with page=",
        "page": "put it on this drawing page instead of the model",
        "size": "text height (default sized to the plan; 3 mm on a page)",
        "title": "heading (default LEGEND)",
        "name": "label of the legend",
        "example": "legend items='socket,switch,light,fan,db' at='16m,10m'",
    },
    "guide_line": {
        "kind": "xline (both ways), ray (one way), offset (parallel to ref), point",
        "through": "point the guide passes through " + PT,
        "angle": "direction from +x, counter-clockwise, e.g. 90deg",
        "ref": "offset: the line or wall to follow",
        "distance": "offset: distance from ref (negative = other side)",
        "length": "guide length (default 3x the model or 20 m)",
        "action": "add (default), clear (delete all guides), hide, show",
        "example": "guide_line kind=offset ref=Wall distance=1.2m",
    },
    "sheet_set": {
        "action": "list, new, renumber, index, paper, pdf, svg, dxf, dwg",
        "pages": "pages to act on (default all); comma list of page labels",
        "order": "renumber: page labels in the new order (others follow)",
        "prefix": "renumber: drawing number prefix, e.g. 'A-1' gives A-101, A-102 ...",
        "paper": "new/paper/index: A4, A3, A2, A1, A0",
        "orientation": "landscape (default) or portrait (A4 only)",
        "path": "pdf: file path; svg/dxf/dwg: folder (default next to the model)",
        "name": "new: page label; index: index page label",
        "monochrome": "pdf/svg: true = print all colours black",
        "example": "sheet_set action=pdf path=~/Desktop/villa_sheets.pdf",
    },
    "sheet_view": {
        "page": PAGE, "action": "list, add, move, scale, rotate, remove, section, detail, broken, image",
        "view": "the view to edit (sheet_view action=list shows them)",
        "source": "add: object(s) to draw; " + REFS,
        "direction": "add: front, top, right, left, rear, bottom, iso or 'x,y,z'",
        "at": "position of the view centre, " + PAPER_PT,
        "by": "move: shift 'dx,dy' in paper mm",
        "scale": "add/scale/detail: 1:50, 2:1 ... (add default auto)",
        "angle": "rotate: angle on the page, e.g. 90deg",
        "origin": "section/detail: model point the cut passes through / to enlarge (default the part centre)",
        "normal": "section: looking direction x, y, z or 'x,y,z' (default y)",
        "radius": "detail: radius of the detail circle, model units",
        "start": "broken: model point where the removed part starts",
        "end": "broken: model point where it ends",
        "image": "image: png/jpg/svg file path",
        "width": "image: width on paper, e.g. 40mm",
        "name": "label (add/image/broken) or section letter",
        "example": "sheet_view page='Bracket drawing' action=section view=Front origin='50,25,15' normal=y",
    },
    "drawing_dim": {
        "view": "the drawing view; give page= too if labels repeat",
        "kind": "length, horizontal, vertical, radius, diameter, angle, chain, baseline, coordinate, hole, chamfer",
        "action": "add (default), edit, list, edges (lists EdgeN to pick from), remove",
        "page": PAGE,
        "edge": "'Edge3' (angle: 'Edge2,Edge5'); default: overall size / biggest circle",
        "near": "pick the edge nearest this model point 'x,y,z'",
        "points": "model points 'x,y,z; x,y,z' (2 for a length, 2+ for chain/baseline/coordinate)",
        "at": "text position, " + PAPER_PT,
        "tolerance": "'0.1' or '+-0.1' (equal), '+0.1/-0.05'",
        "fit": "ISO fit: H7, g6 (adds the deviations) or H7/g6 (shows the pair)",
        "text": "replace the value by text ($dim = the measured value); hole: suffix such as 'DEPTH 10'",
        "precision": "decimals 0-6",
        "dim": "edit/remove: the dimension label",
        "count": "hole: number of holes (default counts equal circles)",
        "example": "drawing_dim view=Front kind=diameter near='50,25,30' fit=H7",
    },
    "title_block": {
        "page": PAGE + ", or all",
        "fields": "raw template fields as JSON '{\"general_tolerances\": \"ISO 2768-m\"}'",
        "title": "drawing title", "project": "project name", "client": "client / owner",
        "number": "drawing number, e.g. A-101", "scale": "e.g. 1:100", "date": "issue date or today",
        "drawn": "drawn by", "checked": "checked / approved by", "revision": "revision index",
        "sheet": "sheet number text, or auto = x / y in sheet order", "material": "part material",
        "example": "title_block page=all project='Villa 12' client='R. Sharma' date=today sheet=auto",
    },
    "revision": {
        "page": PAGE + ", or all",
        "action": "add (default) or list",
        "note": "what changed",
        "rev": "revision code to use (default bumps A->B, P1->P2, 0->1)",
        "date": "date (default today)",
        "by": "who made it (default the title block's drawn-by)",
        "cloud": "cloud a change: 'x,y,w,h' paper mm (x,y = bottom-left) or a view label",
        "example": "revision page='Floor plan page' note='Kitchen window widened' cloud='120,80,60,40'",
    },
    "drawing_symbol": {
        "page": PAGE, "kind": "gdt, datum, surface, weld, section_marker",
        "at": "where the symbol goes, " + PAPER_PT,
        "to": "leader/arrow target, " + PAPER_PT,
        "characteristic": "gdt: " + ", ".join(GDT),
        "tolerance": "gdt: tolerance value, e.g. 0.05",
        "datums": "gdt: datum letters, e.g. 'A,B'",
        "diameter": "gdt: true = diameter tolerance zone",
        "letter": "datum / section letter",
        "ra": "surface: roughness Ra in micrometres, e.g. 1.6",
        "process": "surface: removal (machined), no_removal, any",
        "weld": "weld: " + ", ".join(WELDS),
        "size": "weld size, e.g. 6mm",
        "side": "weld: arrow, other or both",
        "all_around": "weld: true = weld all around",
        "field": "weld: true = site (field) weld flag",
        "points": "section_marker: cut line ends 'x1,y1; x2,y2' paper mm",
        "looking": "section_marker: arrows point up, down, left or right",
        "name": "label for the symbol",
        "example": "drawing_symbol page='Bracket drawing' kind=gdt characteristic=position tolerance=0.1 "
                   "diameter=true datums=A,B at='150,120' to='130,110'",
    },
    "print_sheet": {
        "pages": "pages to plot (default all)",
        "printer": "printer name, default, or list; empty = only write the plot PDF",
        "monochrome": "true (default) = all colours print black",
        "weights": "pen width in mm per layer, JSON '{\"Walls\": 0.5, \"Furniture\": 0.18}'",
        "copies": "number of copies 1-50",
        "paper": "media name for the printer, e.g. A3 (default the sheet's paper)",
        "path": "where the plot PDF goes (default a temp folder)",
        "preview": "PNG path: renders the first sheet to check before printing",
        "example": "print_sheet pages='Floor plan page' printer=list",
    },
    "drawing_annotate": {
        "view": "the drawing view (not needed for a note with page=)",
        "kind": "centerlines, centermark, centerline, cosmetic_line, cosmetic_circle, thread, note, rich_text, leader",
        "page": PAGE,
        "edge": "centermark: circle edges 'Edge4,Edge7' (default all); centerline: two straight edges 'Edge1,Edge3'",
        "points": "cosmetic_line: model points 'x,y,z; x,y,z; ...'",
        "at": "note/rich_text/leader: text position " + PAPER_PT + "; cosmetic_circle: model centre 'x,y,z'",
        "radius": "cosmetic_circle radius (model units)",
        "diameter": "thread: nominal diameter, e.g. 8mm for M8 (also filters centerlines)",
        "text": "note / rich_text (HTML ok) / leader text",
        "to": "leader: model point 'x,y,z' the arrow points at",
        "size": "note text height on paper, e.g. 3.5mm",
        "example": "drawing_annotate view=Front kind=centerlines",
    },
}
