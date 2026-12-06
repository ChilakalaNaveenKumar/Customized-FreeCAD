"""2D sheets on TechDraw pages: a sheet group's wires, arcs, filled faces, edge compounds, texts and dimensions
become one vector SVG placed on an ISO A3/A2/A1 page with a filled-in title block - crisp, zoomable, printable."""
import math
import os
import re
from xml.sax.saxutils import escape

import FreeCAD
from FreeCAD import Vector

from .. import units
from ..registry import ToolFailed, doc as _doc, obj as _obj, tool

_MEM = {}          # (doc, obj name) -> style; the colours/sizes the tools gave, for headless runs without ViewObjects
PAPERS = ("A3", "A2", "A1")
FONT = "osifont, Helvetica, Arial, sans-serif"
PX_MM = 3.78       # TechDraw renders a symbol's px size at 96 dpi: width in px / 3.78 = width on the page in mm
REDUCE = (1, 2, 5, 10, 20, 25, 50, 100, 200, 250, 500, 1000, 2000, 5000, 10000, 20000)
ENLARGE = (2, 5, 10, 20, 50)
SKIP = ("title block", "sch frame", "sch title", "guide")
WEIGHTS = {}       # (doc, obj name) -> pen width in mm while a plot style is applied (print_sheet)


def remember(o, **style):
    _MEM.setdefault((o.Document.Name, o.Name), {}).update({k: v for k, v in style.items() if v is not None})


def paint(o, line=None, width=None, fill=None, text=None, size=None, dashed=None, just=None, arrow=None):
    """Style an annotation in the 3D view and remember it for the page (no ViewObject when run headless)."""
    remember(o, line=line, width=width, fill=fill, text=text, size=size, dashed=dashed, just=just, arrow=arrow)
    vo = getattr(o, "ViewObject", None)
    if vo is None:
        return o
    pl = vo.PropertiesList
    try:
        for prop, v in (("LineColor", line), ("LineWidth", width), ("ShapeColor", fill), ("TextColor", text)):
            if v is not None and prop in pl:
                setattr(vo, prop, v)
        if dashed and "DrawStyle" in pl:
            vo.DrawStyle = "Dashed"
        if just and "Justification" in pl:
            vo.Justification = just
        if arrow and "EndArrow" in pl:
            vo.EndArrow = True
            vo.ArrowSize = arrow
    except Exception:
        pass
    return o


def _style(o):
    st = dict(_MEM.get((o.Document.Name, o.Name), {}))
    vo = getattr(o, "ViewObject", None)
    if vo is None:
        return st
    pl = vo.PropertiesList

    def val(p):
        v = getattr(vo, p)
        return getattr(v, "Value", v)
    try:
        for prop, k in (("LineColor", "line"), ("LineWidth", "width"), ("ShapeColor", "fill"), ("TextColor", "text"),
                        ("FontSize", "size"), ("Justification", "just"), ("LineSpacing", "spacing"),
                        ("Override", "override")):
            if prop in pl:
                st[k] = val(prop)
        if "ScaleMultiplier" in pl and st.get("size") and "FontSize" in pl:
            st["size"] = float(st["size"]) * float(vo.ScaleMultiplier or 1.0)   # a 1:100 style shows text 100x
        if "DrawStyle" in pl:
            st["dashed"] = vo.DrawStyle in ("Dashed", "Dashdot", "Dotted")
        if "EndArrow" in pl and vo.EndArrow:
            st["arrow"] = val("ArrowSize")
        if "Visibility" in pl:
            st["hidden"] = not vo.Visibility
    except Exception:
        pass
    return st


def _hex(c, default="#000000", ink=True):
    if c is None:
        return default
    r, g, b = [float(x) for x in tuple(c)[:3]]
    if ink and max(r, g, b) < 0.3 and max(r, g, b) - min(r, g, b) < 0.08:
        return "#000000"           # near-black greys print black
    return "#%02x%02x%02x" % tuple(int(round(max(0.0, min(1.0, x)) * 255)) for x in (r, g, b))


def _stroke_mm(lw):
    return max(0.13, min(0.7, float(lw if lw else 1.5) * 0.17))


# ------------------------------------------------------------------ collect the sheet's 2D content (model units)
def _members(grp):
    out = []
    for o in getattr(grp, "Group", []):
        if o.TypeId == "App::DocumentObjectGroup":
            out += _members(o)
        else:
            out.append(o)
    return out


def _skip(o, st):
    lbl = o.Label.lower()
    if "paper" in lbl or lbl.startswith(SKIP):
        return True
    fill = st.get("fill")
    sh = getattr(o, "Shape", None)
    if sh is not None and not sh.isNull() and sh.Solids:
        return True                                 # 3D helpers (section solids) are not sheet content
    return bool(fill and min(tuple(fill)[:3]) > 0.95 and sh is not None and not sh.isNull() and sh.Faces)


def _edge_cmds(e, tol):
    """Model-space drawing commands for one edge: ('L', pts) polyline or ('A', p0, p1, r, large, ccw) arc."""
    c = e.Curve
    name = type(c).__name__
    if name in ("Line", "LineSegment"):
        return [("L", [e.Vertexes[0].Point, e.Vertexes[-1].Point])] if len(e.Vertexes) >= 2 else []
    if name == "Circle":
        r = c.Radius
        if e.isClosed():
            return [("C", c.Center, r)]
        span = abs(e.LastParameter - e.FirstParameter)
        p0, p1 = e.valueAt(e.FirstParameter), e.valueAt(e.LastParameter)
        pm = e.valueAt((e.FirstParameter + e.LastParameter) / 2)
        ccw = ((pm.x - p0.x) * (p1.y - pm.y) - (pm.y - p0.y) * (p1.x - pm.x)) > 0
        return [("A", p0, p1, r, span > math.pi, ccw)]
    n = max(8, min(96, int(e.Length / max(tol, 1e-6))))
    return [("L", e.discretize(n))]


def _collect(grp):
    items, bb, sizes = [], FreeCAD.BoundBox(), []
    for o in _members(grp):
        st = _style(o)
        if _skip(o, st):
            continue
        import Draft
        kind = Draft.getType(o)
        if kind == "Text":
            size = float(st.get("size") or 3.5)
            lines = [str(x) for x in o.Text] if o.Text else []
            if not lines:
                continue
            rot = o.Placement.Rotation
            ang = math.degrees(rot.Angle) * (1 if rot.Axis.z >= 0 else -1)
            p = o.Placement.Base
            items.append(("T", p.z, o, st, lines, p, size, ang))
            sizes.append(size)
            w = max(len(x) for x in lines) * size * 0.6
            h = size * 1.2 * len(lines)
            j = st.get("just", "Left")
            x0 = p.x - (w / 2 if j == "Center" else w if j == "Right" else 0)
            bb.add(Vector(x0, p.y + size, 0))
            bb.add(Vector(x0 + w, p.y - h, 0))
        elif kind in ("LinearDimension", "Dimension"):
            try:
                a, b, dl = Vector(o.Start), Vector(o.End), Vector(o.Dimline)
            except Exception:
                continue
            size = float(st.get("size") or 3.5)
            items.append(("D", a.z, o, st, a, b, dl, size))
            sizes.append(size)
            for v in (a, b, dl):
                bb.add(Vector(v.x, v.y, 0))
            u = b - a
            if u.Length > 0:
                u.normalize()
                n = Vector(-u.y, u.x, 0)
                off = (dl - a).dot(n)
                for v in (a, b):
                    bb.add(v + n * (off + math.copysign(size * 1.6, off or 1)))
        else:
            sh = getattr(o, "Shape", None)
            if sh is None or sh.isNull() or not (sh.Edges or sh.Faces):
                continue
            # Part faces (cut walls) are filled; a Draft shape only when a tool gave it a fill (dots), else outline
            mem = _MEM.get((o.Document.Name, o.Name), {})
            filled = bool(sh.Faces) and (o.TypeId == "Part::Feature" or "fill" in mem)
            items.append(("F" if filled else "S", sh.BoundBox.ZMax, o, st, sh))
            b = sh.BoundBox
            bb.add(Vector(b.XMin, b.YMin, 0))
            bb.add(Vector(b.XMax, b.YMax, 0))
    return items, bb, sizes


# ------------------------------------------------------------------ to SVG (paper mm, y down)
class _Pen:
    def __init__(self, bb, s):
        self.x0, self.y1, self.s = bb.XMin, bb.YMax, s

    def p(self, v):
        return (v.x - self.x0) * self.s, (self.y1 - v.y) * self.s

    def f(self, v):
        x, y = self.p(v)
        return "%.3f %.3f" % (x, y)


def _path(pen, cmds):
    out, last = [], None
    for c in cmds:
        if c[0] == "L":
            pts = [pen.f(v) for v in c[1]]
            out.append(("L " if last == pts[0] else "M %s L " % pts[0]) + " ".join(pts[1:]))
            last = pts[-1]
        elif c[0] == "A":
            _a, p0, p1, r, large, ccw = c
            s0, s1 = pen.f(p0), pen.f(p1)
            rr = r * pen.s
            # y is flipped on paper, so a counter-clockwise model arc runs clockwise there (sweep-flag 0)
            out.append(("" if last == s0 else "M %s " % s0) + "A %.3f %.3f 0 %d %d %s" % (rr, rr, int(large),
                                                                                      0 if ccw else 1, s1))
            last = s1
        elif c[0] == "C":
            cx, cy = pen.p(c[1])
            rr = c[2] * pen.s
            out.append("M %.3f %.3f A %.3f %.3f 0 1 0 %.3f %.3f A %.3f %.3f 0 1 0 %.3f %.3f" % (
                cx + rr, cy, rr, rr, cx - rr, cy, rr, rr, cx + rr, cy))
            last = None
    return " ".join(out)


def _arrow(pen, sh, size):
    es = sh.Edges
    if not es:
        return ""
    e = es[-1]
    tip, back = e.Vertexes[-1].Point, e.valueAt(e.FirstParameter if e.Length < size else
                                                 e.getParameterByLength(max(0.0, e.Length - size)))
    u = tip - back
    if u.Length == 0:
        return ""
    u.normalize()
    n = Vector(-u.y, u.x, 0)
    pts = [tip, tip - u * size + n * size * 0.35, tip - u * size - n * size * 0.35]
    return "M %s L %s L %s Z" % tuple(pen.f(v) for v in pts)


def _text_svg(pen, x, y, line, size, ang, anchor, color):
    t = escape(line)
    rot = ' transform="rotate(%.2f %.3f %.3f)"' % (-ang, x, y) if abs(ang) > 0.01 else ""
    return ('<text x="%.3f" y="%.3f" font-size="%.3f" font-family="%s" text-anchor="%s" fill="%s"%s>%s</text>'
            % (x, y, size, FONT, anchor, color, rot, t))


def _svg_body(items, bb, s, span, tk=1.0):
    pen = _Pen(bb, s)
    tol = span / 800.0
    out = []
    order = sorted(items, key=lambda it: (it[0] == "T", round(it[1], 4), it[0] != "F"))
    for it in order:
        k, o, st = it[0], it[2], it[3]
        line = _hex(st.get("line"))
        sw = WEIGHTS.get((o.Document.Name, o.Name)) or _stroke_mm(st.get("width"))
        if k in "FS":
            sh = it[4]
            if k == "F":
                fill = _hex(st.get("fill"), "#8c8c8c", ink=False)
                d = []
                for f in sh.Faces:
                    for w in f.Wires:
                        pts = [pen.f(v) for v in w.discretize(Deflection=tol)]
                        if len(pts) > 2:
                            d.append("M %s L %s Z" % (pts[0], " ".join(pts[1:])))
                if d:
                    out.append('<path d="%s" fill="%s" fill-rule="evenodd" stroke="%s" stroke-width="%.3f" '
                               'stroke-linejoin="round"/>' % (" ".join(d), fill, line, sw * 0.7))
                continue
            cmds = []
            for e in sh.Edges:
                try:
                    cmds += _edge_cmds(e, tol)
                except Exception:
                    pass
            d = _path(pen, cmds)
            if not d:
                continue
            dash = ' stroke-dasharray="%.2f %.2f"' % (sw * 10, sw * 6) if st.get("dashed") else ""
            out.append('<path d="%s" fill="none" stroke="%s" stroke-width="%.3f" stroke-linecap="round" '
                       'stroke-linejoin="round"%s/>' % (d, line, sw, dash))
            if st.get("arrow"):
                a = _arrow(pen, sh, float(st["arrow"]))
                if a:
                    out.append('<path d="%s" fill="%s" stroke="none"/>' % (a, line))
        elif k == "T":
            _k, _z, _o, _st, lines, p, size, ang = it
            color = _hex(st.get("text"))
            anchor = {"Center": "middle", "Right": "end"}.get(st.get("just"), "start")
            lead = size * tk * max(float(st.get("spacing") or 1.0), 0.8) * 1.15
            a = math.radians(ang)
            down = Vector(math.sin(a), -math.cos(a), 0)
            for i, ln in enumerate(lines):
                x, y = pen.p(p + down * (lead * i))
                out.append(_text_svg(pen, x, y, ln, size * s * tk, ang, anchor, color))
        elif k == "D":
            _k, _z, _o, _st, a, b, dl, size = it
            out.append(_dim_svg(pen, o, st, a, b, dl, size, s, tk))
    return "\n".join(x for x in out if x)


def _dim_svg(pen, o, st, a, b, dl, size, s, tk=1.0):
    a, b, dl = Vector(a.x, a.y, 0), Vector(b.x, b.y, 0), Vector(dl.x, dl.y, 0)
    u = b - a
    if u.Length < 1e-6:
        return ""
    L = u.Length
    u.normalize()
    n = Vector(-u.y, u.x, 0)
    off = (dl - a).dot(n)
    pa, pb = a + n * off, b + n * off
    sg = 1 if off >= 0 else -1
    gap, over = size * 0.3, size * 0.4
    color = _hex(st.get("line"), "#000000")
    sw = _stroke_mm(1.0)
    segs = [[a + n * (gap * sg), pa + n * (over * sg)], [b + n * (gap * sg), pb + n * (over * sg)],
            [pa - u * over, pb + u * over]]
    t = size * 0.45
    for p in (pa, pb):                              # architectural ticks
        segs.append([p - (u + n) * (t * 0.7), p + (u + n) * (t * 0.7)])
    d = " ".join("M %s L %s" % (pen.f(p), pen.f(q)) for p, q in segs)
    out = ['<path d="%s" fill="none" stroke="%s" stroke-width="%.3f" stroke-linecap="round"/>' % (d, color, sw)]
    txt = st.get("override") or ""
    txt = txt.replace("$dim", units.fmt_len(L)) if txt else units.fmt_len(L)
    ang = math.degrees(math.atan2(u.y, u.x))
    if ang > 90.01 or ang <= -89.99:
        ang -= 180 * (1 if ang > 0 else -1)
    up = Vector(-math.sin(math.radians(ang)), math.cos(math.radians(ang)), 0)
    m = (pa + pb) * 0.5 + up * (size * 0.25)
    x, y = pen.p(m)
    out.append(_text_svg(pen, x, y, txt, size * s * tk, ang, "middle", _hex(st.get("text"), color)))
    return "\n".join(out)


# ------------------------------------------------------------------ paper, scale, page
def _template_path(paper):
    rd = FreeCAD.getResourceDir()
    name = "%s_Landscape_ISO5457_minimal.svg" % paper
    for sub in ("Mod/TechDraw/Templates/ISO", "share/Mod/TechDraw/Templates/ISO", "Mod/TechDraw/Templates",
                "share/Mod/TechDraw/Templates"):
        p = os.path.join(rd, sub, name)
        if os.path.exists(p):
            return p
    raise ToolFailed("TechDraw template %s not found under %s" % (name, rd), "check the FreeCAD install")


def _paper_geom(path):
    """(width, height, drawing frame rect, title block rect) in mm, svg coords (y down)."""
    txt = open(path, encoding="utf-8").read()

    def rect(i):
        m = re.search(r'<rect id="%s" x="([\d.]+)" y="([\d.]+)" width="([\d.]+)" height="([\d.]+)"' % i, txt)
        return tuple(float(x) for x in m.groups()) if m else None
    w = float(re.search(r'width="([\d.]+)mm"', txt).group(1))
    h = float(re.search(r'height="([\d.]+)mm"', txt).group(1))
    return w, h, rect("drawing_space_frame") or (20, 10, w - 30, h - 20), rect("title_block_frame") or (
        w - 190, h - 46, 180, 36)


def _areas(geom, margin=6.0):
    """Free drawing areas beside the title block: the full width above it, or the full height left of it."""
    _w, _h, (fx, fy, fw, fh), (tx, ty, tw, th) = geom
    a = (fx + margin, fy + margin, fw - 2 * margin, ty - fy - 2 * margin)
    b = (fx + margin, fy + margin, tx - fx - 2 * margin, fh - 2 * margin)
    return [a, b]


def _std_scale(fit):
    best = None
    for k in ENLARGE:
        if k <= fit and (best is None or k > best[0]):
            best = (float(k), "%d : 1" % k)
    if best:
        return best
    for k in REDUCE:
        if 1.0 / k <= fit:
            return 1.0 / k, "1 : %d" % k
    return 1.0 / REDUCE[-1], "1 : %d" % REDUCE[-1]


def _choose(W, H, sizes, true_scale, min_text):
    """Smallest paper on which the typical text reaches min_text mm; else the one where it is largest."""
    med = sorted(sizes)[len(sizes) // 2] if sizes else 0.0
    cands = []
    for paper in PAPERS:
        geom = _paper_geom(_template_path(paper))
        best = None
        for area in _areas(geom):
            fit = min(area[2] / max(W, 1e-6), area[3] / max(H, 1e-6))
            s, label = _std_scale(fit) if true_scale else (fit, "NTS")
            if best is None or s > best[3]:
                best = (paper, geom, area, s, label, med * s)
        if not sizes or best[5] >= min_text:
            return best
        cands.append(best)
    return max(cands, key=lambda c: c[5] - 0.01 * PAPERS.index(c[0]))


def pg_sheet(pg):
    """The sheet group a page was made from, or None (a page made by hand or whose sheet is gone)."""
    return pg.Document.getObject(pg.AISheet) if "AISheet" in pg.PropertiesList and pg.AISheet else None


def _drop_page(d, pg):
    kids = list(pg.Views) + ([pg.Template] if pg.Template else [])
    d.removeObject(pg.Name)
    for k in kids:
        try:
            d.removeObject(k.Name)
        except Exception:
            pass


def _remove_page(d, label):
    for pg in [o for o in d.Objects if o.TypeId == "TechDraw::DrawPage" and o.Label == label]:
        _drop_page(d, pg)


def sheet_to_page(doc, group, title, doc_type="Drawing", true_scale=True, sheet_no=None, min_text=2.0):
    """Put one sheet group on a TechDraw page (ISO A3/A2/A1, title block filled in); returns the page label."""
    items, bb, sizes = _collect(group)
    if not items or not bb.isValid():
        raise ToolFailed("sheet %r has no 2D content to put on a page" % group.Label,
                         "give the group that holds the sheet's wires, texts and outlines")
    W, H = max(bb.XLength, 1e-3), max(bb.YLength, 1e-3)
    paper, geom, area, s, scale_label, t_mm = _choose(W, H, sizes, true_scale, min_text)
    # text a little under the 2.5 mm a print wants is enlarged on the page only (up to 30 %), never the geometry
    tk = min(1.3, max(1.0, 2.5 / t_mm)) if t_mm else 1.0
    body = _svg_body(items, bb, s, max(W, H), tk)
    w_mm, h_mm = W * s, H * s
    symbol = ('<svg xmlns="http://www.w3.org/2000/svg" version="1.1" width="%.4f" height="%.4f" '
              'viewBox="0 0 %.4f %.4f">\n%s\n</svg>' % (w_mm * PX_MM, h_mm * PX_MM, w_mm, h_mm, body))
    label = "%s page" % title
    for pg in [o for o in doc.Objects if o.TypeId == "TechDraw::DrawPage"]:
        own = pg_sheet(pg)   # this sheet's earlier page goes; another sheet with the same title keeps its page
        if (own is None and pg.Label == label) or (own == group and re.match(re.escape(label) + r"( \d+)?$", pg.Label)):
            _drop_page(doc, pg)
    taken = set(o.Label for o in doc.Objects if o.TypeId == "TechDraw::DrawPage")
    n = 2
    while label in taken:
        label = "%s page %d" % (title, n)
        n += 1
    page = doc.addObject("TechDraw::DrawPage", "Page")
    page.Label = label
    tpl = doc.addObject("TechDraw::DrawSVGTemplate", "Template")
    tpl.Template = _template_path(paper)
    page.Template = tpl
    et = dict(tpl.EditableTexts)
    vals = {"title": title[:46], "document_type": doc_type, "scale": scale_label, "creator": "AI Bridge",
            "sheet_number": sheet_no or "1 / 1"}
    for k in et:
        if k not in ("date_of_issue", "language_code"):
            et[k] = vals.get(k, "")
    tpl.EditableTexts = et
    v = doc.addObject("TechDraw::DrawViewSymbol", "Sheet")
    v.Label = title + " drawing"
    v.Symbol = symbol
    page.addView(v)
    if "ScaleType" in v.PropertiesList:
        v.ScaleType = "Custom"
    v.Scale = 1.0
    ax, ay, aw, ah = area
    v.X = ax + aw / 2.0
    v.Y = geom[1] - (ay + ah / 2.0)            # page Y runs up from the bottom edge
    for o in (page, tpl, v):
        for k, val in (("AISheet", group.Name), ("AIPaper", paper)):
            if k not in o.PropertiesList:
                o.addProperty("App::PropertyString", k, "AI", "sheet this page was made from")
            setattr(o, k, val)
    v.Caption = ""
    return page.Label


def _n(x):
    return float(getattr(x, "Value", x))


def view_pos(v):
    """Page position (mm, y up) of a view; projection-group items sit relative to their group."""
    x, y = _n(v.X), _n(v.Y)
    for g in v.InList:
        if g.TypeId == "TechDraw::DrawProjGroup":
            return x + _n(g.X), y + _n(g.Y)
    for k in ("AnnoParent", "LeaderParent"):
        par = getattr(v, k, None) if k in v.PropertiesList else None
        if par is not None:
            px, py = view_pos(par)
            return x + px, y + py
    return x, y


def page_views(page):
    """Every view on a page, projection-group items included, in drawing order."""
    out, seen = [], set()

    def add(v):
        if v.Name in seen:
            return
        seen.add(v.Name)
        if v.TypeId == "TechDraw::DrawProjGroup":
            for it in v.Views:
                add(it)
            return
        out.append(v)
    for v in page.Views:
        add(v)
    return out


def _cosmetic_keys(v):
    s = float(v.getScale())
    keys = set()
    for ce in getattr(v, "CosmeticEdges", []) or []:
        try:
            a, b = ce.Start, ce.End
            if ce.Radius and ce.Radius > 0:
                continue
            keys.add(tuple(sorted(((round(a.x * s, 1), round(-a.y * s, 1)), (round(b.x * s, 1), round(-b.y * s, 1))))))
        except Exception:
            pass
    return keys


def _part_svg(v, X, Y):
    """A DrawViewPart's visible edges (already scaled, y down); cosmetic centre/thread lines thin and chain-dotted."""
    try:
        vis = v.getVisibleEdges()
    except Exception:
        return ""
    cos = _cosmetic_keys(v)
    thick, thin = [], []
    for e in vis:
        try:
            pts = e.discretize(Deflection=0.02) if e.Length > 1e-6 else []
        except Exception:
            continue
        if len(pts) < 2:
            continue
        d = "M " + " L ".join("%.3f %.3f" % (X + p.x, Y + p.y) for p in pts)
        key = tuple(sorted(((round(pts[0].x, 1), round(pts[0].y, 1)), (round(pts[-1].x, 1), round(pts[-1].y, 1)))))
        (thin if key in cos else thick).append(d)
    out = []
    if thick:
        out.append('<path d="%s" fill="none" stroke="#000000" stroke-width="0.35" stroke-linecap="round" '
                   'stroke-linejoin="round"/>' % " ".join(thick))
    if thin:
        out.append('<path d="%s" fill="none" stroke="#000000" stroke-width="0.18" stroke-dasharray="6 1.5 1 1.5"/>'
                   % " ".join(thin))
    cap = ""
    if v.TypeId == "TechDraw::DrawViewSection":
        cap = "SECTION %s-%s" % (v.SectionSymbol, v.SectionSymbol)
    elif "AIDetail" in v.PropertiesList or v.TypeId == "TechDraw::DrawViewDetail":
        cap = "DETAIL %s" % (getattr(v, "Reference", "") or getattr(v, "AIDetail", ""))
    if cap and vis:
        ys = [p.y for e in vis for p in (e.Vertexes[0].Point, e.Vertexes[-1].Point)]
        out.append(_text_svg(None, X, Y + max(ys) + 7, cap, 3.5, 0, "middle", "#000000"))
    return "\n".join(out)


def _arrow_svg(tip, back, size=2.5):
    dx, dy = back[0] - tip[0], back[1] - tip[1]
    n = math.hypot(dx, dy) or 1.0
    ux, uy = dx / n, dy / n
    pts = [tip, (tip[0] + ux * size - uy * size * 0.33, tip[1] + uy * size + ux * size * 0.33),
           (tip[0] + ux * size + uy * size * 0.33, tip[1] + uy * size - ux * size * 0.33)]
    return '<path d="M %.3f %.3f L %.3f %.3f L %.3f %.3f Z" fill="#000000"/>' % tuple(c for p in pts for c in p)


def _dimension_svg(dm, H):
    refs = dm.References2D
    if not refs:
        return ""
    v = refs[0][0]
    X, Y = view_pos(v)
    ox, oy = X, H - Y
    lx, ly = ox + _n(dm.X), oy - _n(dm.Y)
    txt = dm.getText()
    if "ShowUnits" in dm.PropertiesList and not dm.ShowUnits:
        txt = re.sub(r"\s*mm\b", "", txt)
    out = []
    line = lambda a, b: '<path d="M %.3f %.3f L %.3f %.3f" stroke="#000000" stroke-width="0.18" fill="none"/>' % (
        a[0], a[1], b[0], b[1])
    t = dm.Type
    ang = 0.0
    if t in ("Distance", "DistanceX", "DistanceY"):
        p0, p1 = dm.getLinearPoints()
        a, b = (ox + p0.x, oy + p0.y), (ox + p1.x, oy + p1.y)
        if t == "DistanceX":
            da, db = (a[0], ly), (b[0], ly)
        elif t == "DistanceY":
            da, db = (lx, a[1]), (lx, b[1])
            ang = 90.0
        else:
            ux, uy = b[0] - a[0], b[1] - a[1]
            L = math.hypot(ux, uy) or 1.0
            nx, ny = -uy / L, ux / L
            off = (lx - a[0]) * nx + (ly - a[1]) * ny
            da, db = (a[0] + nx * off, a[1] + ny * off), (b[0] + nx * off, b[1] + ny * off)
            ang = -math.degrees(math.atan2(uy, ux))
            if ang > 90.01 or ang <= -89.99:
                ang -= 180 * (1 if ang > 0 else -1)
        out += [line(a, da), line(b, db), line(da, db), _arrow_svg(da, db), _arrow_svg(db, da)]
    elif t in ("Radius", "Diameter"):
        ap = dm.getArcPoints()
        c = (ox + ap[0].x, oy + ap[0].y)
        r = math.hypot(ap[1].x - ap[0].x, ap[1].y - ap[0].y)
        dx, dy = lx - c[0], ly - c[1]
        L = math.hypot(dx, dy) or 1.0
        tip = (c[0] + dx / L * r, c[1] + dy / L * r)
        start = (c[0] - dx / L * r, c[1] - dy / L * r) if t == "Diameter" else c
        out += [line(start, (lx, ly)), _arrow_svg(tip, (lx, ly))]
        if t == "Diameter":
            out.append(_arrow_svg(start, tip))
    elif t in ("Angle", "Angle3Pt"):
        try:
            pts = dm.getAnglePoints()
            vx = (ox + pts[-1].x, oy + pts[-1].y)
            r = math.hypot(lx - vx[0], ly - vx[1])
            angs = [math.atan2(oy + p.y - vx[1], ox + p.x - vx[0]) for p in pts[:2]]
            a0, a1 = angs
            out.append('<path d="M %.3f %.3f A %.3f %.3f 0 0 %d %.3f %.3f" stroke="#000000" stroke-width="0.18" '
                       'fill="none"/>' % (vx[0] + r * math.cos(a0), vx[1] + r * math.sin(a0), r, r,
                                          1 if (a1 - a0) % (2 * math.pi) < math.pi else 0,
                                          vx[0] + r * math.cos(a1), vx[1] + r * math.sin(a1)))
        except Exception:
            pass
    out.append(_text_svg(None, lx, ly - 1.0, txt, 3.5, ang, "middle", "#000000"))
    return "\n".join(out)


def _strip_html(h):
    h = re.sub(r"<br\s*/?>|</p>", "\n", h or "")
    return [unescape_html(x) for x in re.sub(r"<[^>]+>", "", h).split("\n") if x.strip()]


def unescape_html(s):
    return s.replace("&lt;", "<").replace("&gt;", ">").replace("&quot;", '"').replace("&nbsp;", " ").replace("&amp;", "&")


def _view_svg(v, H, W, symbols=None):
    """One view as page SVG (mm, y down); '' for kinds the page export does not draw."""
    t = v.TypeId
    X, Y = view_pos(v)
    px, py = X, H - Y
    if t == "TechDraw::DrawViewSymbol":
        sym = (symbols or {}).get(v.Name) or getattr(v, "Symbol", "")
        m = re.search(r'viewBox="0 0 ([\d.]+) ([\d.]+)"', sym)
        if not m:
            return ""
        w, h = float(m.group(1)), float(m.group(2))
        inner = sym[sym.index(">", sym.index("<svg")) + 1:sym.rindex("</svg>")]
        sc = _n(v.Scale) if "ScaleType" in v.PropertiesList and v.ScaleType == "Custom" else 1.0
        rot = _n(getattr(v, "Rotation", 0.0))
        tr = "translate(%.3f %.3f)" % (px, py)
        if abs(rot) > 0.01:
            tr += " rotate(%.3f)" % -rot
        tr += " scale(%.5f) translate(%.3f %.3f)" % (sc, -w / 2, -h / 2)
        return '<g transform="%s">%s</g>' % (tr, inner)
    if t == "TechDraw::DrawViewDimension":
        try:
            return _dimension_svg(v, H)
        except Exception:
            return ""
    if t == "TechDraw::DrawViewAnnotation":
        size = _n(getattr(v, "TextSize", 5.0))
        lines = [str(x) for x in v.Text]
        return "\n".join(_text_svg(None, px, py + i * size * 1.25, ln, size, 0, "middle", "#000000")
                         for i, ln in enumerate(lines))
    if t == "TechDraw::DrawRichAnno":
        lines = _strip_html(v.AnnoText)
        return "\n".join(_text_svg(None, px, py + i * 4.4, ln, 3.5, 0, "start", "#000000") for i, ln in enumerate(lines))
    if t == "TechDraw::DrawLeaderLine":
        pts = [(px + p.x, py - p.y) for p in v.WayPoints]
        if len(pts) < 2:
            return ""
        d = "M " + " L ".join("%.3f %.3f" % p for p in pts)
        return ('<path d="%s" fill="none" stroke="#000000" stroke-width="0.25"/>' % d) + _arrow_svg(pts[0], pts[1])
    if t == "TechDraw::DrawViewBalloon":
        src = v.SourceView
        sx, sy = view_pos(src) if src is not None else (0.0, 0.0)
        bx, by = sx + _n(v.X), H - (sy + _n(v.Y))
        ox_, oy_ = sx + _n(v.OriginX), H - (sy + _n(v.OriginY))
        return ('<path d="M %.3f %.3f L %.3f %.3f" stroke="#000000" stroke-width="0.25"/><circle cx="%.3f" cy="%.3f" '
                'r="4" fill="#ffffff" stroke="#000000" stroke-width="0.3"/>' % (ox_, oy_, bx, by, bx, by)
                + _text_svg(None, bx, by + 1.2, v.Text, 3.5, 0, "middle", "#000000"))
    if t == "TechDraw::DrawViewImage":
        f = getattr(v, "ImageFile", "") or ""
        if not f or not os.path.exists(f):
            return ""
        import base64
        ext = os.path.splitext(f)[1].lower().lstrip(".")
        mime = {"jpg": "jpeg", "jpeg": "jpeg", "png": "png", "svg": "svg+xml"}.get(ext, "png")
        w, h = _n(v.Width) * _n(v.Scale), _n(v.Height) * _n(v.Scale)
        data = base64.b64encode(open(f, "rb").read()).decode("ascii")
        return ('<image x="%.3f" y="%.3f" width="%.3f" height="%.3f" preserveAspectRatio="xMidYMid meet" '
                'href="data:image/%s;base64,%s"/>' % (px - w / 2, py - h / 2, w, h, mime, data))
    if hasattr(v, "getVisibleEdges"):
        return _part_svg(v, px, py)
    return ""


def page_svg(page, mono=False, symbols=None):
    """The whole page as one SVG (template + every view) - what TechDraw shows, for export/printing without the GUI."""
    tpl = page.Template
    txt = open(tpl.Template, encoding="utf-8").read()
    for k, val in dict(tpl.EditableTexts).items():
        txt = re.sub(r'(freecad:editable="%s"[^>]*>\s*<tspan[^>/]*)(?:/>|>[^<]*</tspan>)' % re.escape(k),
                     lambda m: m.group(1) + ">" + escape(val) + "</tspan>", txt)   # empty fields are <tspan/>
    txt = txt.replace("font-family:osifont", "font-family:" + FONT)
    H = _n(tpl.Height)
    W = _n(tpl.Width)
    parts = []
    for v in page_views(page):
        if "Visibility" in v.PropertiesList and not v.Visibility:
            continue
        try:
            parts.append(_view_svg(v, H, W, symbols))
        except Exception as e:
            FreeCAD.Console.PrintWarning("page export skipped %s: %s\n" % (v.Label, e))
    i = txt.index(">", txt.index("<svg")) + 1
    bg = '\n<rect x="0" y="0" width="%g" height="%g" fill="#ffffff"/>' % (W, H)
    j = txt.rindex("</svg>")
    out = txt[:i] + bg + txt[i:j] + "\n".join(p for p in parts if p) + "\n" + txt[j:]
    if mono:
        out = re.sub(r"#(?!ffffff|FFFFFF)[0-9a-fA-F]{6}\b", "#000000", out)
    return out


def svg_to_pdf(svgs, path):
    """Several page SVGs -> one multi-page vector PDF (rsvg-convert, else Qt's PDF writer inside the GUI)."""
    import shutil
    import subprocess
    import tempfile
    tmp = tempfile.mkdtemp(prefix="aisheets")
    files = []
    for i, s in enumerate(svgs):
        f = os.path.join(tmp, "p%03d.svg" % i)
        with open(f, "w", encoding="utf-8") as fh:
            fh.write(s)
        files.append(f)
    exe = shutil.which("rsvg-convert") or next((p for p in ("/opt/homebrew/bin/rsvg-convert",
                                                            "/usr/local/bin/rsvg-convert") if os.path.exists(p)), None)
    if exe:
        r = subprocess.run([exe, "-f", "pdf", "-o", path] + files, capture_output=True, timeout=300)
        if r.returncode == 0 and os.path.exists(path):
            return path
    if FreeCAD.GuiUp:
        from PySide6 import QtCore, QtGui, QtSvg
        wr = None
        painter = QtGui.QPainter()
        for i, f in enumerate(files):
            rd = QtSvg.QSvgRenderer(f)
            size = rd.defaultSize()
            mm = QtCore.QSizeF(size.width() / PX_MM, size.height() / PX_MM)
            m = re.search(r'width="([\d.]+)mm" height="([\d.]+)mm"', open(f, encoding="utf-8").read())
            if m:
                mm = QtCore.QSizeF(float(m.group(1)), float(m.group(2)))
            ps = QtGui.QPageSize(mm, QtGui.QPageSize.Millimeter)
            if wr is None:
                wr = QtGui.QPdfWriter(path)
                wr.setResolution(300)
                wr.setPageSize(ps)
                wr.setPageMargins(QtCore.QMarginsF(0, 0, 0, 0))
                painter.begin(wr)
            else:
                wr.setPageSize(ps)
                wr.newPage()
            rd.render(painter, QtCore.QRectF(0, 0, wr.width(), wr.height()))
        if wr is not None:
            painter.end()
            return path
    raise ToolFailed("no SVG-to-PDF converter found", "install librsvg (brew install librsvg) or run inside the "
                     "FreeCAD window; the page SVGs are in %s" % tmp)


@tool("sheet_page", "Put a 2D sheet (a group of Draft wires/texts/dimensions and edge outlines, e.g. one built with "
      "fcad python) on a TechDraw page: crisp vector lines and text on ISO A3/A2/A1 paper with a title block, "
      "zoomable and printable. refs=<group label>; svg=<path> also writes the page as an SVG file")
def sheet_page(refs, title=None, true_scale=True, svg=None, doc_type=None):
    d = _doc()
    g = _obj(refs)
    if g.TypeId != "App::DocumentObjectGroup":
        raise ToolFailed("%s is a %s, not a sheet group" % (g.Label, g.TypeId), "give the group that holds the sheet")
    ts = str(true_scale).lower() not in ("false", "0", "no", "nts")
    subs = [c for c in g.Group if c.TypeId == "App::DocumentObjectGroup"]
    direct = [c for c in g.Group if c.TypeId != "App::DocumentObjectGroup"]
    sheets = subs if subs and not direct else [g]       # a set of sheets (Drawings) -> one page each
    labels = []
    for i, sg in enumerate(sheets):
        t = title if (title and len(sheets) == 1) else getattr(sg, "AISheetTitle", "") or sg.Label
        labels.append(sheet_to_page(d, sg, t, doc_type or "Drawing", ts,
                                    "%d / %d" % (i + 1, len(sheets))))
    d.recompute()
    res = {"pages": labels, "summary": "TechDraw page%s: %s" % ("s" if len(labels) > 1 else "", ", ".join(
        "%s (%s, %s)" % (lb, d.getObjectsByLabel(lb)[0].Template.AIPaper,
                         d.getObjectsByLabel(lb)[0].Template.EditableTexts.get("scale", "")) for lb in labels))}
    if svg:
        paths = []
        for lb in labels:
            p = svg if len(labels) == 1 else re.sub(r"(\.svg)?$", "_%s.svg" % re.sub(r"\W+", "_", lb), svg, count=1)
            with open(p, "w", encoding="utf-8") as fh:
                fh.write(page_svg(d.getObjectsByLabel(lb)[0]))
            paths.append(p)
        res["svg"] = paths
    return res


def pages_for(d, groups, doc_type, true_scale=True):
    """Pages for groups a drawing tool just made; a failure here never fails the drawing itself."""
    out = []
    for i, (g, title) in enumerate(groups):
        try:
            out.append(sheet_to_page(d, g, title, doc_type, true_scale, "%d / %d" % (i + 1, len(groups))))
        except Exception as e:
            FreeCAD.Console.PrintWarning("sheet page for %s failed: %s\n" % (g.Label, e))
    return out
