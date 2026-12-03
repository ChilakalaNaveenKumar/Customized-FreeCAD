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
SKIP = ("title block", "sch frame", "sch title")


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
        sw = _stroke_mm(st.get("width"))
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


def _remove_page(d, label):
    for pg in [o for o in d.Objects if o.TypeId == "TechDraw::DrawPage" and o.Label == label]:
        kids = list(pg.Views) + ([pg.Template] if pg.Template else [])
        d.removeObject(pg.Name)
        for k in kids:
            try:
                d.removeObject(k.Name)
            except Exception:
                pass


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
    _remove_page(doc, label)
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


def page_svg(page):
    """The whole page as one SVG (template + drawing) - what TechDraw shows, for export/printing without the GUI."""
    tpl = page.Template
    txt = open(tpl.Template, encoding="utf-8").read()
    for k, val in dict(tpl.EditableTexts).items():
        txt = re.sub(r'(freecad:editable="%s"[^>]*>\s*<tspan[^>]*>)[^<]*(</tspan>)' % re.escape(k),
                     lambda m: m.group(1) + escape(val) + m.group(2), txt)
    txt = txt.replace("font-family:osifont", "font-family:" + FONT)
    H = float(getattr(tpl.Height, "Value", tpl.Height))
    W = float(getattr(tpl.Width, "Value", tpl.Width))
    parts = []
    for v in page.Views:
        sym = getattr(v, "Symbol", "")
        m = re.search(r'viewBox="0 0 ([\d.]+) ([\d.]+)"', sym)
        if not m:
            continue
        w, h = float(m.group(1)), float(m.group(2))
        inner = sym[sym.index(">", sym.index("<svg")) + 1:sym.rindex("</svg>")]
        x = float(getattr(v.X, "Value", v.X)) - w / 2
        y = H - float(getattr(v.Y, "Value", v.Y)) - h / 2
        parts.append('<g transform="translate(%.3f %.3f)">%s</g>' % (x, y, inner))
    i = txt.index(">", txt.index("<svg")) + 1
    bg = '\n<rect x="0" y="0" width="%g" height="%g" fill="#ffffff"/>' % (W, H)
    j = txt.rindex("</svg>")
    return txt[:i] + bg + txt[i:j] + "\n".join(parts) + "\n" + txt[j:]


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
