"""Building drawing set on white sheets beside the model, the way an architect issues them: floor plan (walls cut at
1.2 m, door swings, windows, furniture, room tags, dimension chains), elevations, a section, an electrical plan
(sockets, switches, lights, circuits, legend) and a plumbing plan (fixtures, cold/hot supply, drains, legend)."""
import math

import Draft
import FreeCAD
import Part
from FreeCAD import Vector

from .. import units
from ..registry import ToolFailed, doc as _doc, tool
from . import finish
from .sheetpage import paint, pages_for

fl = units.fmt_len
SHEETS = ("plan", "elevations", "section", "electrical", "plumbing", "ceiling")


class _S:
    """One sheet: white paper, border, title block; everything drawn is offset to the sheet's place."""

    def __init__(self, d, grp, off, txt):
        self.d, self.grp, self.off, self.txt = d, grp, off, txt
        self.lift = Vector(0, 0, max(1.0, txt * 0.02))   # lines and notes clear the filled wall cuts below them

    def add(self, o):
        self.grp.addObject(o)
        return o

    def line(self, pts, color=(0.1, 0.1, 0.1), width=1.5, dashed=False, closed=False, label="line"):
        w = Draft.make_wire([p + self.off + self.lift for p in pts], closed=closed, face=False)
        paint(w, line=color, width=width, dashed=dashed or None)
        w.Label = label
        return self.add(w)

    def circle(self, c, r, color=(0.1, 0.1, 0.1), width=1.5, start=None, end=None, label="circle"):
        pl = FreeCAD.Placement(c + self.off + self.lift, FreeCAD.Rotation())
        o = Draft.make_circle(r, pl, False, start, end) if start is not None else Draft.make_circle(r, pl, False)
        paint(o, line=color, width=width)
        o.Label = label
        return self.add(o)

    def text(self, lines, p, size=None, color=(0.1, 0.1, 0.1), center=False, label="note "):
        from .plan import _style
        lines = lines if isinstance(lines, list) else [str(lines)]
        t = Draft.make_text(lines, p + self.off + self.lift * 2)
        _style(t, size or self.txt)
        paint(t, text=color, just="Center" if center else "Left")
        t.Label = label + lines[0][:30]
        return self.add(t)

    def dim(self, a, b, offset):
        u = (b - a)
        if u.Length < 1:
            return None
        u.normalize()
        n = Vector(-u.y, u.x, 0)
        o2 = self.off + self.lift
        dm = Draft.make_linear_dimension(a + o2, b + o2, (a + b) * 0.5 + n * offset + o2)
        from .plan import _style
        _style(dm, self.txt * 0.85)
        vo = getattr(dm, "ViewObject", None)
        if vo is not None and units._IMP[0] and "Override" in vo.PropertiesList:
            vo.Override = units.fmt_ftin((b - a).Length)
        dm.Label = "dimension"
        return self.add(dm)

    def frame(self, bb, title, scale_note):
        m = max(bb.XLength, bb.YLength) * 0.12 + 600
        x0, y0, x1, y1 = bb.XMin - m, bb.YMin - m - self.txt * 6, bb.XMax + m, bb.YMax + m
        drop = max(20.0, max(x1 - x0, y1 - y0) * 0.005)   # paper well below the lines: no z-fighting
        paper = Draft.make_rectangle(x1 - x0, y1 - y0, FreeCAD.Placement(Vector(x0, y0, -drop) + self.off,
                                                                         FreeCAD.Rotation()), face=True)
        paint(paper, line=(0.2, 0.2, 0.2), width=2.5, fill=(1.0, 1.0, 1.0))
        paper.Label = "sheet paper"
        self.add(paper)
        tb_w = min(x1 - x0, self.txt * 34)
        self.line([Vector(x1 - tb_w, y0, 0), Vector(x1 - tb_w, y0 + self.txt * 5, 0), Vector(x1, y0 + self.txt * 5, 0)],
                  (0.2, 0.2, 0.2), 2, label="title block")
        self.text(title, Vector(x1 - tb_w + self.txt, y0 + self.txt * 3, 0), self.txt * 1.5, label="title block ")
        self.text(scale_note, Vector(x1 - tb_w + self.txt, y0 + self.txt, 0), self.txt * 0.9, (0.3, 0.3, 0.3),
                  label="title block ")
        return x1 - x0, y1 - y0


def _building(d, rooms_ok=False):
    walls = [o for o in d.Objects if Draft.getType(o) == "Wall" and not o.Shape.isNull()]
    bb = FreeCAD.BoundBox()
    for w in walls:
        bb.add(w.Shape.BoundBox)
    if not walls and rooms_ok:   # a ceiling plan can be drawn from the 2D floor plan alone
        for pts, _z, _h in finish.rooms(d).values():
            for p in pts:
                bb.add(p)
        if bb.isValid():
            bb = FreeCAD.BoundBox(bb.XMin, bb.YMin, 0, bb.XMax, bb.YMax, 2700)
            return walls, bb
    if not walls:
        raise ToolFailed("no walls in the model", "build the walls first (walls_from_plan)")
    return walls, bb


def _cut(objs, z):
    """Horizontal section of objects at height z -> list of planar faces (what a plan shows as cut)."""
    faces = []
    for o in objs:
        try:
            for w in o.Shape.slice(Vector(0, 0, 1), z):
                if w.isClosed():
                    faces.append(Part.Face(w))
        except Exception:
            pass
    return faces


def _hatch_wall_faces(s, faces, z0):
    """Cut walls drawn solid dark, as plans do (poché)."""
    for f in faces:
        try:
            g = f.copy()
            g.translate(Vector(0, 0, -g.BoundBox.ZMin) + s.off)
            o = s.d.addObject("Part::Feature", "WallCut")
            o.Shape = g
            paint(o, fill=(0.25, 0.25, 0.27), line=(0.05, 0.05, 0.05))
            o.Label = "wall cut"
            s.add(o)
        except Exception:
            pass


def _project(s, objs, direction, keep_z=False, color=(0.2, 0.2, 0.2), width=1.0, label="projection"):
    """Silhouette/visible edges of objects seen along direction, laid flat on the sheet (edges -> line object)."""
    edges = []
    for o in objs:
        sh = getattr(o, "Shape", None)
        if o.TypeId == "App::Part":
            from .interior import world
            sh = world(o, hardware=False)
        if sh is None or sh.isNull():
            continue
        try:
            import TechDraw
            sh = _facing(sh, direction)       # turn the model so the view is from above: sheet X/Y = view X/Y
            vis = TechDraw.projectEx(sh, Vector(0, 0, 1))
            for part in [vis[i] for i in (0, 1, 3) if i < len(vis)]:   # visible sharp, smooth and outline edges
                if part and not part.isNull():
                    edges += part.Edges
        except Exception:
            for f in sh.Faces:
                pass
    if not edges:
        return None
    comp = Part.makeCompound(edges)
    o = s.d.addObject("Part::Feature", "Projection")
    o.Shape = comp
    paint(o, line=color, width=width)
    o.Label = label
    return s.add(o)


def _facing(sh, direction):
    """A copy of the shape turned so looking along `direction` becomes looking down: model Z -> sheet Y for
    elevations and sections, so they come out upright."""
    dv = Vector(direction)
    if abs(dv.z) > 0.99:
        return sh
    s2 = sh.copy()
    # first turn about Z so the view direction becomes +Y (we look from the south, northwards)
    ang = math.degrees(math.atan2(dv.x, dv.y))
    s2.rotate(Vector(0, 0, 0), Vector(0, 0, 1), ang)
    s2.rotate(Vector(0, 0, 0), Vector(1, 0, 0), -90)   # z -> y (up on the sheet), south side nearest the viewer
    return s2


def _openings(d):
    out = []
    for o in d.Objects:
        if Draft.getType(o) == "Window" and not o.Shape.isNull():
            kind = "door" if getattr(o, "IfcType", "") == "Door" or "Door" in o.Label else "window"
            out.append((o, kind, o.Shape.BoundBox))
    return out


@tool("drawing_set", "Architectural drawing sheets beside the model: sheets = plan, elevations, section, electrical, "
      "plumbing, ceiling (default all). Plan: walls cut at cut_height (1.2 m), door swings, windows, "
      "furniture, room tags, dimension chains; electrical: sockets, switches, lights, circuits; plumbing: fixtures, "
      "hot/cold/drain; ceiling: reflected ceiling plan (tray/beams/flat per room, heights, every fixture, legend) - "
      "works from the 2D floor plan too; ceilings=Living:beams,Entry:tray sets styles without building them")
def drawing_set(sheets="plan,elevations,section,electrical,plumbing,ceiling", cut_height=None, origin=None, ceilings=None,
                ceiling_height=None):
    d = _doc()
    want = [x.strip().lower() for x in str(sheets).split(",") if x.strip()]
    for w in want:
        if w not in SHEETS:
            raise ToolFailed("unknown sheet %r" % w, "sheets: " + ", ".join(SHEETS))
    if ceilings:
        _set_ceilings(d, ceilings)
    walls, bb = _building(d, rooms_ok=all(w == "ceiling" for w in want))
    z0 = bb.ZMin
    zc = z0 + (units.length(cut_height) if cut_height else 1200.0)
    span = max(bb.XLength, bb.YLength)
    txt = max(span / 70.0, 60.0)
    rooms = finish.rooms(d)
    opens = _openings(d)
    furn = [o for o in d.Objects if o.TypeId == "App::Part" and "AIKind" in o.PropertiesList]
    roofs = [o for o in d.Objects if Draft.getType(o) == "Roof"]
    root = finish.group(d, "Drawings")
    gap = span * 0.45 + 2000
    ox = units.point(origin) if origin else Vector(bb.XMax + gap, bb.YMin, 0)
    made, x = [], ox.x
    for sheet in want:
        grp = d.addObject("App::DocumentObjectGroup", "Sheet")
        grp.Label = TITLES[sheet]
        grp.addProperty("App::PropertyString", "AISheetTitle", "AI", "title on the sheet's page")
        grp.AISheetTitle = TITLES[sheet]
        root.addObject(grp)
        off = Vector(x - bb.XMin, ox.y - bb.YMin, 0)
        s = _S(d, grp, off, txt)
        if sheet == "ceiling":
            if walls:
                _plan_base(s, d, walls, zc, {}, [], [], bb, light=True)
            _ceiling_plan(s, d, rooms, units.length(ceiling_height) if ceiling_height else None)
            w, h = s.frame(bb, grp.Label, "Reflected ceiling plan, scale 1:50 at A1 - heights above finished floor")
        elif sheet in ("plan", "electrical", "plumbing"):
            _plan_base(s, d, walls, zc, rooms, opens, furn if sheet == "plan" else [], bb, light=(sheet != "plan"))
            if sheet == "plan":
                _dimensions(s, walls, opens, bb)
            elif sheet == "electrical":
                _electrical(s, rooms, opens, bb, z0)
            else:
                _plumbing(s, furn, bb)
            w, h = s.frame(bb, grp.Label, "Scale 1:50 at A1 - cut at %s" % fl(zc - z0))
            _north(s, Vector(bb.XMax + txt * 4, bb.YMax - txt * 4, 0), txt)
        elif sheet == "elevations":
            w = _elevations(s, d, walls, roofs, opens, bb)
            h = 0
        else:
            w = _section(s, d, walls, roofs, bb)
            h = 0
        made.append(grp)
        x += (w if w else span * 1.5) + gap * 0.4 + span * 0.5   # each frame reaches past its drawing
    d.recompute()
    pages = pages_for(d, [(g, g.AISheetTitle) for g in made], "Architectural drawing")
    names = [g.Label for g in made]
    return {"id": root.Label, "summary": "Drawing set: %s (beside the model, on white sheets; TechDraw pages: %s)" % (
        ", ".join(names), ", ".join(pages) or "none"), "sheets": names, "pages": pages}


TITLES = {"plan": "Floor plan", "elevations": "Elevations", "section": "Section A-A",
          "electrical": "Electrical plan", "plumbing": "Plumbing plan", "ceiling": "Reflected ceiling plan"}


def _set_ceilings(d, ceilings):
    import json
    try:
        if isinstance(ceilings, str) and not ceilings.strip().startswith("{"):   # Living:beams,Entry:tray
            spec = dict((a.strip(), b.strip()) for a, b in (x.rsplit(":", 1) for x in ceilings.split(",") if x.strip()))
        else:
            spec = json.loads(ceilings) if isinstance(ceilings, str) else dict(ceilings)
    except ValueError:
        raise ToolFailed("ceilings must look like Living:beams,Entry:tray")
    names = finish.rooms(d)
    fin = finish._meta(d, "AIFinishes", {}) or {}
    for room, style in spec.items():
        if room not in names:
            raise ToolFailed("no room %r" % room, "rooms: " + ", ".join(sorted(names)))
        if style not in finish.CEILINGS:
            raise ToolFailed("unknown ceiling %r" % style, "one of " + ", ".join(finish.CEILINGS))
        fin.setdefault(room, {})["ceiling"] = style
    finish._set_meta(d, "AIFinishes", fin)


def _fixture(s, kind, p, color):
    """Ceiling plan symbols: light, downlight, pendant, fan, exhaust."""
    t = s.txt
    if kind == "downlight":
        s.circle(p, t * 0.35, color, 1.2, label="downlight")
    elif kind == "pendant":
        s.circle(p, t * 0.8, color, 1.5, label="pendant")
        s.circle(p, t * 0.25, color, 1.5, label="pendant")
    elif kind == "fan":
        s.circle(p, t * 0.45, color, 1.5, label="ceiling fan")
        for a in range(0, 360, 90):
            r = math.radians(a + 20)
            s.line([p + Vector(math.cos(r), math.sin(r), 0) * t * 0.45, p + Vector(math.cos(r), math.sin(r), 0) * t * 1.6],
                   color, 2.2, label="fan blade")
    elif kind == "exhaust":
        h = t * 0.6
        s.line([p + Vector(-h, -h, 0), p + Vector(h, -h, 0), p + Vector(h, h, 0), p + Vector(-h, h, 0)], color, 1.2,
               closed=True, label="exhaust fan")
        s.line([p + Vector(-h, -h, 0), p + Vector(h, h, 0)], color, 1.0)
        s.line([p + Vector(-h, h, 0), p + Vector(h, -h, 0)], color, 1.0)
    else:
        r = t * 0.9
        s.circle(p, r, color, 1.5, label="light")
        s.line([p + Vector(-r * 0.7, -r * 0.7, 0), p + Vector(r * 0.7, r * 0.7, 0)], color, 1.2)
        s.line([p + Vector(-r * 0.7, r * 0.7, 0), p + Vector(r * 0.7, -r * 0.7, 0)], color, 1.2)


def _ceiling_plan(s, d, rooms, default_h=None):
    """Reflected ceiling plan: each room's ceiling (the same tray/beams/flat geometry finish builds), its heights,
    and its fixtures by room type, with a legend."""
    t = s.txt
    grey, red, gold, wood = (0.35, 0.35, 0.35), (0.8, 0.15, 0.1), (0.85, 0.6, 0.05), (0.55, 0.35, 0.15)
    fin = finish._meta(d, "AIFinishes", {}) or {}
    count = {}
    bb_all = FreeCAD.BoundBox()

    def put(kind, p):
        _fixture(s, kind, p, red)
        count[kind] = count.get(kind, 0) + 1
    for name, (pts, _z, h) in rooms.items():
        face = Part.Face(Part.makePolygon(pts + [pts[0]]))
        bb = face.BoundBox
        bb_all.add(bb)
        c = face.CenterOfMass
        c = Vector(c.x, c.y, 0)
        top = h or default_h or 2700.0
        style = (fin.get(name) or {}).get("ceiling") or "flat"
        s.line(pts, grey, 1.2, closed=True, label="room outline")
        n = name.lower()
        if style == "tray":
            try:
                inner = face.makeOffset2D(-450.0, join=2)
                ipts = [v.Point for v in inner.OuterWire.OrderedVertexes]
                s.line(ipts, grey, 1.2, closed=True, label="tray edge")
                lip = inner.makeOffset2D(-60.0, join=2)
                s.line([v.Point for v in lip.OuterWire.OrderedVertexes], gold, 1.2, dashed=True, closed=True,
                       label="LED cove")
                count["cove"] = count.get("cove", 0) + 1
            except Exception:
                style = "flat"
            hts = "border %s / centre %s" % (fl(top - 185), fl(top))
        elif style == "beams":
            along_x = bb.XLength <= bb.YLength
            span = bb.YLength if along_x else bb.XLength
            k = max(2, int(span / 900.0))
            for i in range(1, k):
                v = (bb.YMin if along_x else bb.XMin) + span * i / k
                for e in (-60, 60):
                    a, b = ((Vector(bb.XMin, v + e, 0), Vector(bb.XMax, v + e, 0)) if along_x else
                            (Vector(v + e, bb.YMin, 0), Vector(v + e, bb.YMax, 0)))
                    s.line([a, b], wood, 1.4, label="beam")
            hts = "beams %s / slab %s" % (fl(top - 205), fl(top))
        else:
            hts = "%s" % fl(top)
        wet = finish.kind_of(name) == "wet" or "laundry" in n
        if wet:
            put("exhaust", c + Vector(bb.XLength * 0.25, 0, 0))
            put("downlight", c - Vector(bb.XLength * 0.15, 0, 0))
        else:
            if any(w in n for w in ("bed", "guest", "master")):
                centre = "fan"
            elif any(w in n for w in ("living", "lounge", "dining", "family", "entry", "foyer", "bar")):
                centre = "pendant"
            else:
                centre = "light"
            if finish.kind_of(name) == "kitchen":
                for dx in (-1, 0, 1):
                    put("pendant", c + Vector(dx * min(bb.XLength * 0.2, 900), 0, 0))
            else:
                put(centre, c)
            if face.Area > 9e6:   # downlights on a ~1.5 m grid inside the room, clear of the centre fixture
                inset = face.makeOffset2D(-700.0, join=2)
                ib = inset.BoundBox
                nx, ny = max(1, int(ib.XLength / 1500)), max(1, int(ib.YLength / 1500))
                for i in range(nx + 1):
                    for j in range(ny + 1):
                        p = Vector(ib.XMin + ib.XLength * i / nx, ib.YMin + ib.YLength * j / ny, 0)
                        if (p - c).Length > 1100 and finish.inside(pts, p):
                            put("downlight", p)
        s.text([name.upper(), "%s ceiling" % style, hts], c + Vector(0, -t * 2.6, 0), t * 0.85, (0.1, 0.1, 0.1),
               center=True, label="ceiling tag ")
    names = {"light": "( X )  ceiling light", "pendant": "(o)    pendant / chandelier", "fan": "  *    ceiling fan + light",
             "downlight": "  o    recessed downlight", "exhaust": " [X]   exhaust fan", "cove": "- - -  LED cove (tray)"}
    lines = ["LEGEND"] + ["%s  x%d" % (names[k], count[k]) for k in names if count.get(k)] + [
        "heights above finished floor"]
    s.text(lines, Vector(bb_all.XMax + t * 4, bb_all.YMin + t * 8, 0), t * 0.85, label="ceiling legend ")


def _plan_base(s, d, walls, zc, rooms, opens, furn, bb, light=False):
    faces = _cut(walls, zc)
    if light:
        for f in faces:
            for e in f.Edges:
                pts = [Vector(p.x, p.y, 0) for p in e.discretize(8)]
                s.line(pts, (0.45, 0.45, 0.45), 1.2, label="wall outline")
    else:
        _hatch_wall_faces(s, faces, bb.ZMin)
    for o, kind, b in opens:
        c = Vector(b.Center.x, b.Center.y, 0)
        along_x = b.XLength >= b.YLength
        w = b.XLength if along_x else b.YLength
        t = b.YLength if along_x else b.XLength
        if kind == "window":
            for k in (-0.25, 0.0, 0.25):
                dv = Vector(0, k * t, 0) if along_x else Vector(k * t, 0, 0)
                a = c + (Vector(-w / 2, 0, 0) if along_x else Vector(0, -w / 2, 0)) + dv
                b2 = c + (Vector(w / 2, 0, 0) if along_x else Vector(0, w / 2, 0)) + dv
                s.line([a, b2], (0.1, 0.35, 0.7), 1.2, label="window")
        else:
            # leaf drawn open at 90 degrees and its swing arc, hinged at one jamb
            hinge = c + (Vector(-w / 2, t / 2, 0) if along_x else Vector(t / 2, -w / 2, 0))
            leaf_end = hinge + (Vector(0, w, 0) if along_x else Vector(w, 0, 0))
            s.line([hinge, leaf_end], (0.1, 0.1, 0.1), 1.8, label="door leaf")
            a0, a1 = (0, 90) if along_x else (0, 90)
            s.circle(hinge, w, (0.35, 0.35, 0.35), 1.0, a0 if along_x else -0, a1 if along_x else 90,
                     label="door swing")
    for k, (pts, _z, _h) in rooms.items():
        c = Part.Face(Part.makePolygon(pts + [pts[0]])).CenterOfMass
        area = Part.Face(Part.makePolygon(pts + [pts[0]])).Area
        spec = (finish._meta(d, "AIFinishes", {}) or {}).get(k, {})
        floor = spec.get("floor") or ""
        lines = [k.upper(), units.fmt_area(area)] + ([floor] if floor and not light else [])
        # centred tag; on electrical/plumbing sheets it sits below the room's centre light
        s.text(lines, Vector(c.x, c.y - (s.txt * 2.2 if light else 0), 0), s.txt * 0.95, (0.1, 0.1, 0.1),
               center=True)
    for a in furn:
        _project(s, [a], Vector(0, 0, 1), color=(0.35, 0.45, 0.6), width=0.8, label="furniture " + a.Label)


def _dimensions(s, walls, opens, bb):
    """Overall dimensions on all four sides and a chain through the openings on the south and west walls."""
    t = s.txt
    s.dim(Vector(bb.XMin, bb.YMin, 0), Vector(bb.XMax, bb.YMin, 0), -t * 6)
    s.dim(Vector(bb.XMax, bb.YMin, 0), Vector(bb.XMax, bb.YMax, 0), -t * 6)
    s.dim(Vector(bb.XMin, bb.YMax, 0), Vector(bb.XMin, bb.YMin, 0), -t * 6)
    s.dim(Vector(bb.XMax, bb.YMax, 0), Vector(bb.XMin, bb.YMax, 0), -t * 6)
    for side in ("south", "west"):
        cuts = []
        for o, kind, b in opens:
            if side == "south" and abs(b.YMin - bb.YMin) < 400:
                cuts += [b.XMin, b.XMax]
            if side == "west" and abs(b.XMin - bb.XMin) < 400:
                cuts += [b.YMin, b.YMax]
        if not cuts:
            continue
        lo, hi = (bb.XMin, bb.XMax) if side == "south" else (bb.YMin, bb.YMax)
        stops = sorted(set([lo] + cuts + [hi]))
        for a, b in zip(stops, stops[1:]):
            if b - a < 50:
                continue
            if side == "south":
                s.dim(Vector(a, bb.YMin, 0), Vector(b, bb.YMin, 0), -t * 3)
            else:
                s.dim(Vector(bb.XMin, b, 0), Vector(bb.XMin, a, 0), -t * 3)


def _north(s, p, t):
    s.circle(p, t * 1.6, (0.2, 0.2, 0.2), 1.2, label="north arrow")
    s.line([p + Vector(0, -t * 1.4, 0), p + Vector(0, t * 1.4, 0)], (0.2, 0.2, 0.2), 1.5)
    s.line([p + Vector(-t * 0.5, t * 0.6, 0), p + Vector(0, t * 1.4, 0), p + Vector(t * 0.5, t * 0.6, 0)],
           (0.2, 0.2, 0.2), 1.5)
    s.text("N", p + Vector(-t * 0.3, t * 1.9, 0), t)


def _electrical(s, rooms, opens, bb, z0):
    t = s.txt
    red, blue = (0.8, 0.15, 0.1), (0.1, 0.3, 0.75)
    n_sock = n_light = n_sw = 0
    for k, (pts, _z, _h) in rooms.items():
        face = Part.Face(Part.makePolygon(pts + [pts[0]]))
        c = face.CenterOfMass
        kind = finish.kind_of(k)
        lights = [Vector(c.x, c.y, 0)] if face.Area < 2.0e7 else [
            Vector(c.x + dx * face.BoundBox.XLength / 4, c.y + dy * face.BoundBox.YLength / 4, 0)
            for dx in (-1, 1) for dy in (-1, 1)]
        for L in lights:                                      # ceiling light: circle with a cross
            r = t * 0.9
            s.circle(L, r, red, 1.5, label="light")
            s.line([L + Vector(-r * 0.7, -r * 0.7, 0), L + Vector(r * 0.7, r * 0.7, 0)], red, 1.2)
            s.line([L + Vector(-r * 0.7, r * 0.7, 0), L + Vector(r * 0.7, -r * 0.7, 0)], red, 1.2)
            n_light += 1
        # switch beside the nearest door
        best = None
        for o, kd, b in opens:
            if kd != "door":
                continue
            p = Vector(b.Center.x, b.Center.y, 0)
            if finish.inside(pts, p) or face.distToShape(Part.Vertex(p))[0] < 400:
                dd = (p - Vector(c.x, c.y, 0)).Length
                if best is None or dd < best[0]:
                    best = (dd, p)
        if best:
            sp = best[1] + (Vector(c.x, c.y, 0) - best[1]).normalize() * (t * 3)
            s.circle(sp, t * 0.35, red, 1.5, label="switch")
            s.text("S", sp + Vector(t * 0.5, t * 0.3, 0), t * 0.8, red)
            for L in lights:                                  # switch leg to the lights, dashed
                s.line([sp, Vector(sp.x, L.y, 0), L], red, 0.8, dashed=True, label="circuit")
            n_sw += 1
        # sockets along the walls about every 3.6 m (wet rooms and kitchens: at the worktops)
        per = face.Wires[0]
        L = per.Length
        step = 1800.0 if kind == "kitchen" else 3600.0
        dist = step / 2
        while dist < L:
            p = per.discretize(Distance=dist)[1] if dist > 0 else per.Vertexes[0].Point
            q = Vector(p.x, p.y, 0) + (Vector(c.x, c.y, 0) - Vector(p.x, p.y, 0)).normalize() * (t * 0.8)
            s.circle(q, t * 0.45, blue, 1.5, label="socket")
            s.line([q + Vector(-t * 0.2, -t * 0.25, 0), q + Vector(-t * 0.2, t * 0.25, 0)], blue, 1.2)
            s.line([q + Vector(t * 0.2, -t * 0.25, 0), q + Vector(t * 0.2, t * 0.25, 0)], blue, 1.2)
            n_sock += 1
            dist += step
    lx, ly = bb.XMax + t * 4, bb.YMin + t * 8
    s.text(["LEGEND", "( X )  ceiling light  x%d" % n_light, "  S    switch  x%d" % n_sw,
            "( || ) double socket  x%d" % n_sock, "- - -  switch leg / circuit"], Vector(lx, ly, 0), t * 0.85)


def _plumbing(s, furn, bb):
    t = s.txt
    cold, hot, drain = (0.1, 0.35, 0.85), (0.85, 0.15, 0.1), (0.45, 0.3, 0.15)
    fixtures = [a for a in furn if a.AIKind in ("toilet", "vanity", "shower", "bathtub", "kitchen_counter",
                                                 "kitchen_island", "washer")]
    if not fixtures:
        s.text("No plumbing fixtures yet: add toilets, basins, showers, sinks", Vector(bb.Center.x, bb.Center.y, 0),
               t, center=True)
        return
    from .interior import world
    pts = [Vector(world(a).BoundBox.Center.x, world(a).BoundBox.Center.y, 0) for a in fixtures]
    stack = Vector(sum(p.x for p in pts) / len(pts), sum(p.y for p in pts) / len(pts), 0)
    s.circle(stack, t * 0.9, drain, 2.0, label="soil stack")
    s.text("SVP 110", stack + Vector(t, t, 0), t * 0.8, drain)
    main = Vector(bb.XMin, bb.YMin, 0)
    s.line([main, Vector(stack.x, main.y, 0), Vector(stack.x, stack.y - t, 0)], cold, 2.0, label="cold main")
    s.text("cold main in", main + Vector(t * 0.5, -t * 1.5, 0), t * 0.8, cold)
    heater = Vector(stack.x + t * 4, stack.y - t * 4, 0)
    s.line([heater + Vector(-t, -t, 0), heater + Vector(t, -t, 0), heater + Vector(t, t, 0),
            heater + Vector(-t, t, 0), heater + Vector(-t, -t, 0)], hot, 1.5, label="water heater")
    s.text("WH", heater + Vector(-t * 0.6, -t * 0.4, 0), t * 0.8, hot)
    for a, p in zip(fixtures, pts):
        s.line([Vector(stack.x, main.y, 0) if False else heater, Vector(p.x, heater.y, 0), p + Vector(0, -t * 0.3, 0)],
               hot, 1.2, label="hot " + a.Label)
        s.line([Vector(stack.x - t * 0.5, stack.y - t, 0), Vector(p.x - t * 0.5, stack.y - t, 0),
                p + Vector(-t * 0.5, 0, 0)], cold, 1.2, label="cold " + a.Label)
        s.line([p + Vector(t * 0.5, 0, 0), Vector(p.x + t * 0.5, stack.y, 0), stack], drain, 1.4, dashed=True,
               label="drain " + a.Label)
        s.text(a.AIKind.replace("_", " "), p + Vector(t, t * 0.5, 0), t * 0.7, (0.2, 0.2, 0.2))
    s.text(["LEGEND", "----  cold water", "----  hot water (red)", "- - -  drain / waste to stack",
            "(O)  soil and vent stack"], Vector(bb.XMax + t * 4, bb.YMin + t * 8, 0), t * 0.85)


def _elevations(s, d, walls, roofs, opens, bb):
    objs = walls + roofs + [o for o, _k, _b in opens]
    t = s.txt
    views = [("FRONT (south)", Vector(0, -1, 0)), ("REAR (north)", Vector(0, 1, 0)),
             ("LEFT (west)", Vector(-1, 0, 0)), ("RIGHT (east)", Vector(1, 0, 0))]
    got = []
    for title, dv in views:
        o = _project(s, objs, dv, label="elevation " + title)
        if o is not None:
            got.append((title, o, o.Shape.BoundBox))
    # two by two (front | rear over left | right): a near-square block fits a sheet at a useful scale
    colw = [max([g[2].XLength for i, g in enumerate(got) if i % 2 == c] or [0]) for c in (0, 1)]
    rowh = [max([g[2].YLength for i, g in enumerate(got) if i // 2 == r] or [0]) for r in (0, 1)]
    full = FreeCAD.BoundBox()
    for i, (title, o, b) in enumerate(got):
        x = 0.0 if i % 2 == 0 else colw[0] + t * 8
        y0 = bb.YMin - (0.0 if i // 2 == 0 else rowh[1] + t * 7)
        o.Placement.Base = Vector(bb.XMin + x - b.XMin, y0 - b.YMin, 0) + s.off
        s.text(title, Vector(bb.XMin + x, y0 - t * 2.5, 0), t)
        s.line([Vector(bb.XMin + x - t, y0, 0), Vector(bb.XMin + x + b.XLength + t, y0, 0)],
               (0.2, 0.2, 0.2), 2.0, label="ground line")
        full.add(Vector(bb.XMin + x, y0, 0))
        full.add(Vector(bb.XMin + x + b.XLength, y0 + b.YLength, 0))
    if full.isValid():
        w, _h = s.frame(full, "Elevations", "Scale 1:100")
        return w
    return None


def _section_poche(s, objs, y, base):
    """What the cut plane slices through, filled dark like the plan's cut walls, laid where the section view is."""
    faces = []
    for o in objs:
        try:
            ws = [w for w in o.Shape.slice(Vector(0, 1, 0), y) if w.isClosed()]
            if ws:
                faces.append(Part.makeFace(ws, "Part::FaceMakerBullseye"))
        except Exception:
            pass
    if not faces:
        return None
    sh = _facing(Part.makeCompound(faces), Vector(0, 1, 0))
    sh.translate(Vector(base.x, base.y, base.z - sh.BoundBox.ZMin))
    o = s.d.addObject("Part::Feature", "SectionCut")
    o.Shape = sh
    paint(o, fill=(0.25, 0.25, 0.27), line=(0.05, 0.05, 0.05))
    o.Label = "section cut"
    return s.add(o)


def _section(s, d, walls, roofs, bb):
    """Vertical cut through the middle (A-A, looking north): cut walls and roof outlined heavy, the rest beyond."""
    t = s.txt
    y = bb.Center.y
    cut = Part.makeBox(bb.XLength + 4000, bb.YLength + 4000, bb.ZLength + 8000,
                       Vector(bb.XMin - 2000, y, bb.ZMin - 1000))
    halves = []
    for o in walls + roofs:
        try:
            halves.append(o.Shape.common(cut))
        except Exception:
            pass
    if not halves:
        return None
    comp = Part.makeCompound([h for h in halves if not h.isNull()])
    o = d.addObject("Part::Feature", "SectionSolid")
    o.Shape = comp
    if getattr(o, "ViewObject", None) is not None:
        o.ViewObject.Visibility = False
    s.add(o)
    p = _project(s, [o], Vector(0, 1, 0), color=(0.05, 0.05, 0.05), width=1.6, label="section A-A")
    if p is None:
        return None
    b = p.Shape.BoundBox
    p.Placement.Base = Vector(bb.XMin - b.XMin, bb.YMin - b.YMin, 0) + s.off
    _section_poche(s, walls + roofs, y, p.Placement.Base)
    s.text("SECTION A-A (looking north)", Vector(bb.XMin, bb.YMin - t * 2.5, 0), t)
    s.line([Vector(bb.XMin - t, bb.YMin, 0), Vector(bb.XMin + b.XLength + t, bb.YMin, 0)], (0.2, 0.2, 0.2), 2.0)
    full = FreeCAD.BoundBox(bb.XMin, bb.YMin, 0, bb.XMin + b.XLength, bb.YMin + b.YLength, 0)
    w, _h = s.frame(full, "Section A-A", "Scale 1:50")
    return w
