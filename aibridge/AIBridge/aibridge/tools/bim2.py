"""Building design, second batch: push/pull, reference images, massing, bylaw and vastu checks, the municipal
submission set, wall sweeps (chajja, cornice, bands), cost estimates, door/window edits, footings, slab/footing
rebar and the bar bending schedule, ramps, lifts, tanks, facade elements, interior elevations, flooring layouts,
terrain from contours, site setup, design options, modular kitchens, Indian interior items, wall edits and layers,
renovation phases and roof trusses."""
import csv
import json
import math
import os
import re
import struct
import subprocess
import tempfile

import Arch
import Draft
import FreeCAD
import Part
from FreeCAD import Vector

from .. import units
from ..registry import ToolFailed, doc as _doc, obj as _obj, tool
from .bim import (_guard, _label, _level, _parent_level, _points, _segments, _dir, _along,
                  _plan_dist, _opening, _extent, _top_face, _make_wall)
from .bimx import (_struct, _tag, _hide, _free_label, _face, _levels, _all_rooms, _level_areas, _table,
                   _spreadsheet, _plot, _sq2, _compass, _parse_req, _size2, _dir_vec, _ground_z, SQFT,
                   _buildings, _spot, _sheet, _setbacks, _windows, _location)
from . import finish, interior

fl = units.fmt_len
BIG = 1e7


def _fail(msg, hint=None):
    raise ToolFailed(msg, hint)


def _on(v, name="value"):
    return units.boolean(v, name)


def _num(v, what, lo=None, hi=None):
    try:
        x = float(str(v).strip().rstrip("%"))
    except ValueError:
        _fail("%s must be a number, got %r" % (what, v))
    if (lo is not None and x < lo) or (hi is not None and x > hi):
        _fail("%s %g is out of range" % (what, x), "use %s..%s" % (lo, hi))
    return x


def _ratio(v, what):
    """'1:12', '1/12', '8%', 0.083 -> rise per run."""
    s = str(v).strip().lower()
    try:
        if ":" in s or "/" in s:
            a, b = re.split(r"[:/]", s)
            return float(a) / float(b)
        if s.endswith("%"):
            return float(s[:-1]) / 100.0
        return float(s)
    except (ValueError, ZeroDivisionError):
        _fail("cannot read %s %r" % (what, v), "e.g. 1:12, 8% or 0.083")


def _list(v):
    if v is None:
        return []
    if isinstance(v, (list, tuple)):
        return [str(x).strip() for x in v if str(x).strip()]
    s = str(v).strip()
    if s.startswith("["):
        try:
            return [str(x).strip() for x in json.loads(s)]
        except ValueError:
            pass
    return [x.strip() for x in s.split(",") if x.strip()]


def _walls(d, refs=None):
    if refs in (None, "", "all"):
        ws = [o for o in d.Objects if Draft.getType(o) == "Wall" and not o.Shape.isNull()
              and getattr(o, "AIBimx", "") not in ("compound wall",)]
        if not ws:
            _fail("no walls in the model", "build walls first (wall, walls_from_plan)")
        return ws
    out = []
    for r in _list(refs):
        o = _obj(r)
        if Draft.getType(o) != "Wall":
            _fail("%s is not a wall" % o.Label)
        out.append(o)
    return out


def _centre(d):
    bb = FreeCAD.BoundBox()
    for o in _buildings(d):
        bb.add(o.Shape.BoundBox)
    if not bb.isValid():
        for o in d.Objects:
            sh = getattr(o, "Shape", None)
            if o.TypeId not in ("App::Line", "App::Plane") and sh is not None and not sh.isNull() \
                    and sh.BoundBox.isValid() and sh.BoundBox.DiagonalLength < 1e9:
                bb.add(sh.BoundBox)
    return Vector(bb.Center.x, bb.Center.y, 0) if bb.isValid() else Vector()


def _rules_file(path):
    if path is None:
        return {}
    p = os.path.expanduser(str(path))
    if not os.path.isfile(p):
        _fail("rules file %s not found" % p, "a JSON file of rule overrides, see help")
    try:
        with open(p) as fh:
            return json.load(fh)
    except ValueError as e:
        _fail("rules file is not valid JSON: %s" % e)


def _kv(v, what):
    """'a:1, b:2' or a JSON object -> dict of strings."""
    if v is None:
        return {}
    if isinstance(v, dict):
        return dict(v)
    s = str(v).strip()
    if s.startswith("{"):
        try:
            return json.loads(s)
        except ValueError as e:
            _fail("%s is not valid JSON: %s" % (what, e))
    out = {}
    for part in re.split(r"[;\n]", s) if ";" in s or "\n" in s else s.split(","):
        if not part.strip():
            continue
        if ":" not in part and "=" not in part:
            _fail("cannot read %s entry %r" % (what, part.strip()), "use key:value pairs separated by ; or ,")
        k, val = re.split(r"[:=]", part, 1)
        out[k.strip().lower()] = val.strip()
    return out


def _sheet_new(d, title, txt=None, span=None):
    """(group, drawer) for a new white sheet right of everything; txt = text height in model mm."""
    from .drawings import _S
    grp, _s = _sheet(d, title)
    at, sp = _spot(d)
    s = _S(d, grp, at, txt or max((span or sp) / 70.0, 60.0))
    return grp, s


def _pages(d, grps, kind):
    from .sheetpage import pages_for
    d.recompute()
    return pages_for(d, [(g, g.AISheetTitle) for g in grps], kind)


def _rot2(p, c, ang):
    ca, sa = math.cos(ang), math.sin(ang)
    x, y = p.x - c.x, p.y - c.y
    return Vector(c.x + x * ca - y * sa, c.y + x * sa + y * ca, p.z)


def _min_width(pts):
    """Smallest width of a polygon (rotating calipers over its edge directions)."""
    best = None
    for i in range(len(pts)):
        a, b = pts[i], pts[(i + 1) % len(pts)]
        u = Vector(b.x - a.x, b.y - a.y, 0)
        if u.Length < 1:
            continue
        u.normalize()
        n = Vector(-u.y, u.x, 0)
        ext = [(p - a).dot(n) for p in pts]
        w = max(ext) - min(ext)
        best = w if best is None else min(best, w)
    return best or 0.0


# ------------------------------------------------------------------ push / pull

SIDES = {"top": (0, 0, 1), "up": (0, 0, 1), "bottom": (0, 0, -1), "down": (0, 0, -1), "north": (0, 1, 0),
         "south": (0, -1, 0), "east": (1, 0, 0), "west": (-1, 0, 0), "+x": (1, 0, 0), "-x": (-1, 0, 0),
         "+y": (0, 1, 0), "-y": (0, -1, 0), "+z": (0, 0, 1), "-z": (0, 0, -1)}


def _outward(sh, f):
    u0, u1, v0, v1 = f.ParameterRange
    n = f.normalAt((u0 + u1) / 2.0, (v0 + v1) / 2.0)
    if sh.Solids:
        c = f.CenterOfMass
        if sh.isInside(c + n * 2.0, 0.1, False):
            n = n * -1
    return n


def _pick_face(sh, face, at):
    faces = sh.Faces
    if face is not None:
        s = str(face).strip().lower()
        m = re.match(r"^face\s*(\d+)$", s)
        if m:
            i = int(m.group(1))
            if not 1 <= i <= len(faces):
                _fail("face %d does not exist" % i, "faces are Face1..Face%d" % len(faces))
            return faces[i - 1]
        if s in SIDES:
            want = Vector(*SIDES[s])
            cand = [f for f in faces if f.Surface.TypeId == "Part::GeomPlane" and _outward(sh, f).dot(want) > 0.99]
            if not cand:
                _fail("no flat face looks %s" % s, "use face=Face<n> or at='x,y,z' on the face")
            return max(cand, key=lambda f: f.CenterOfMass.dot(want))
        _fail("cannot read face=%r" % face, "top, bottom, north, south, east, west, +x.. or Face<n>")
    if at is not None:
        p = units.point(at)
        v = Part.Vertex(p)
        return min(faces, key=lambda f: f.distToShape(v)[0])
    if len(faces) == 1:
        return faces[0]
    _fail("say which face", "face=top|north|...|Face3, or at='x,y,z' (a point on the face)")


@tool("push_pull", "SketchUp push/pull: pull a flat face of a solid, wall, slab, box or a flat face/rectangle out by "
      "distance (adds) or push it in with a negative distance (cuts); face=top|north|...|Face3 or at='x,y,z'")
def push_pull(ref, distance, face=None, at=None, name=None):
    d = _doc()
    o = _obj(ref)
    sh = getattr(o, "Shape", None)
    if sh is None or sh.isNull() or not sh.Faces:
        _fail("%s has no faces to pull" % o.Label, "pick a solid, wall, slab or a closed flat shape")
    dist = units.length(distance)
    if abs(dist) < 0.01:
        _fail("distance is zero", "e.g. distance=500mm to pull out, -200mm to push in")
    f = _pick_face(sh, face, at)
    if f.Surface.TypeId != "Part::GeomPlane":
        _fail("that face is curved; push/pull works on flat faces", "pick a flat face (face=top etc.)")
    n = _outward(sh, f)
    prism = f.extrude(n * dist)
    flat = not sh.Solids
    if flat and dist < 0:
        _fail("a flat shape can only be pulled", "give a positive distance; it becomes a solid")
    before = sh.Volume if sh.Solids else 0.0
    t = Draft.getType(o)
    with _guard(d):
        if flat:
            ex = d.addObject("Part::Extrusion", "Extrude")
            ex.Base = o
            ex.DirMode = "Custom"
            ex.Dir = n
            ex.LengthFwd = abs(dist)
            ex.Solid = True
            lbl = _label(ex, name, o.Label + " block")
            _hide(o)
            res_o, how = ex, "pulled into a %s solid" % fl(abs(dist))
        elif t in ("Wall", "Structure", "Roof"):
            p = d.addObject("Part::Feature", "PushPull")
            p.Shape = prism
            p.Label = _free_label(d, "%s %s" % (o.Label, "pull" if dist > 0 else "push"))
            _tag(p, "void" if dist < 0 else "push-pull")
            _hide(p)
            if dist > 0:
                o.Additions = list(o.Additions) + [p]
            else:
                o.Subtractions = list(o.Subtractions) + [p]
            lbl, res_o, how = o.Label, o, "pulled %s" % fl(dist) if dist > 0 else "pushed in %s" % fl(-dist)
        elif o.TypeId == "Part::Box" and o.Placement.Rotation.isIdentity() and max(abs(n.x), abs(n.y), abs(n.z)) > 0.999:
            ax = max(range(3), key=lambda i: abs((n.x, n.y, n.z)[i]))
            prop = ("Length", "Width", "Height")[ax]
            new = getattr(o, prop).Value + dist
            if new <= 0:
                _fail("pushing %s in removes the whole box" % fl(-dist), "box is %s along that axis" % fl(new - dist))
            setattr(o, prop, new)
            if (n.x, n.y, n.z)[ax] < 0:
                b = o.Placement.Base
                o.Placement.Base = b - Vector(*[dist if i == ax else 0 for i in range(3)])
            lbl, res_o, how = o.Label, o, "%s now %s" % (prop.lower(), fl(new))
        else:
            p = d.addObject("Part::Feature", "PushPull")
            p.Shape = prism
            old = o.Label
            o.Label = _free_label(d, old + " base")
            p.Label = _free_label(d, "%s %s" % (old, "pull" if dist > 0 else "push"))
            b = d.addObject("Part::Fuse" if dist > 0 else "Part::Cut", "PushPull")
            b.Base, b.Tool = o, p
            b.Label = old
            if name:
                _label(b, name, old)
            _hide(o)
            _hide(p)
            lbl, res_o = b.Label, b
            how = "pulled %s" % fl(dist) if dist > 0 else "pushed in %s" % fl(-dist)
        d.recompute()
        rs = res_o.Shape
        if rs.isNull() or not rs.isValid() or not rs.Solids:
            _fail("the result is not a valid solid", "try a smaller distance")
        change = rs.Volume - before
        if abs(change) < 1.0:
            _fail("the shape did not change", "the face may be inside another part; check face=")
    nn = next((k for k, v in SIDES.items() if Vector(*v).dot(n) > 0.999 and not k.startswith(("+", "-"))), None)
    return {"id": lbl, "summary": "%s: %sface (%s) %s; volume %s %s" % (
        lbl, nn + " " if nn else "", _sq2(f.Area), how, "+" if change > 0 else "-", units.fmt_volume(abs(change))),
            "volume": units.fmt_volume(rs.Volume)}


# ------------------------------------------------------------------ reference image

def _img_size(path):
    """(width, height) in pixels from a PNG, JPEG, GIF or BMP header."""
    with open(path, "rb") as fh:
        head = fh.read(32)
        if head[:8] == b"\x89PNG\r\n\x1a\n":
            return struct.unpack(">II", head[16:24])
        if head[:6] in (b"GIF87a", b"GIF89a"):
            return struct.unpack("<HH", head[6:10])
        if head[:2] == b"BM":
            w, h = struct.unpack("<ii", head[18:26])
            return w, abs(h)
        if head[:2] == b"\xff\xd8":
            fh.seek(2)
            while True:
                b = fh.read(1)
                while b and b != b"\xff":
                    b = fh.read(1)
                while b == b"\xff":
                    b = fh.read(1)
                if not b:
                    break
                if b[0] in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
                    fh.read(3)
                    h, w = struct.unpack(">HH", fh.read(4))
                    return w, h
                ln = struct.unpack(">H", fh.read(2))[0]
                fh.seek(ln - 2, 1)
    _fail("cannot read the image size of %s" % os.path.basename(path), "use a PNG, JPEG, GIF or BMP (or a PDF page)")


def _pdf_page(path, page, dpi):
    out_dir = os.path.join(tempfile.gettempdir(), "ai_ref_images")
    os.makedirs(out_dir, exist_ok=True)
    base = os.path.join(out_dir, "%s_p%d_%d" % (re.sub(r"\W+", "_", os.path.basename(path)), page, dpi))
    exe = next((p for p in ("/opt/homebrew/bin/pdftocairo", "/usr/local/bin/pdftocairo", "/usr/bin/pdftocairo")
                if os.path.exists(p)), None)
    if exe is None:
        _fail("pdftocairo (poppler) is not installed", "brew install poppler, or export the page as PNG")
    r = subprocess.run([exe, "-png", "-r", str(int(dpi)), "-f", str(page), "-l", str(page), "-singlefile", path, base],
                       capture_output=True, text=True, timeout=120)
    if r.returncode != 0 or not os.path.exists(base + ".png"):
        _fail("could not render page %d of the PDF: %s" % (page, (r.stderr or "").strip()[:200]),
              "check the page number and that the PDF opens")
    return base + ".png"


@tool("ref_image", "Put a scanned plan, sketch, survey, photo or PDF page into the model at true scale to trace over: "
      "file (+ page for PDF); scale by p1/p2 pixel points + distance, or width, or scale=1:100 + dpi; at, rotation, "
      "opacity, lock")
def ref_image(file, at="0,0", p1=None, p2=None, distance=None, width=None, scale=None, dpi=None, page=1,
              rotation="0", opacity=50, lock=True, elevation="-10mm", name=None):
    d = _doc()
    path = os.path.expanduser(str(file))
    if not os.path.isfile(path):
        _fail("file %s not found" % path, "give the full path of a PNG/JPEG/GIF/BMP image or a PDF")
    ext = os.path.splitext(path)[1].lower()
    if ext not in (".png", ".jpg", ".jpeg", ".gif", ".bmp", ".pdf"):
        _fail("cannot use %s files" % ext, "PNG, JPEG, GIF, BMP or PDF")
    src_dpi = None
    if ext == ".pdf":
        src_dpi = int(_num(dpi or 150, "dpi", 30, 600))
        path = _pdf_page(path, int(_num(page, "page", 1)), src_dpi)
    pw, ph = _img_size(path)
    if pw <= 0 or ph <= 0:
        _fail("the image is empty")
    if p1 is not None or p2 is not None:
        if p1 is None or p2 is None or distance is None:
            _fail("scaling by two points needs p1, p2 (pixels 'x,y' from the image's top-left) and distance",
                  "e.g. p1=120,880 p2=1620,880 distance=9m (a dimension you know on the drawing)")
        a, b = [tuple(_num(x, "pixel") for x in str(p).split(",")) for p in (p1, p2)]
        px = math.hypot(b[0] - a[0], b[1] - a[1])
        if px < 1:
            _fail("p1 and p2 are the same pixel")
        mmpp = units.length(distance) / px
        how = "%s between the two points" % fl(units.length(distance))
    elif width is not None:
        mmpp = units.length(width) / pw
        how = "width %s" % fl(units.length(width))
    elif scale is not None:
        r = _ratio(scale, "scale")
        use_dpi = src_dpi or (dpi and _num(dpi, "dpi", 30, 2400))
        if not use_dpi:
            _fail("scale=%s needs the scan's dpi" % scale, "give dpi=300 (what the scanner used), or scale by p1/p2")
        mmpp = 25.4 / float(use_dpi) / r
        how = "scale %s at %d dpi" % (scale, use_dpi)
    else:
        _fail("say how big the image is", "p1 + p2 + distance (best: a known dimension), width=, or scale=1:100 + dpi")
    if mmpp <= 0:
        _fail("scale must be above 0")
    W, H = pw * mmpp, ph * mmpp
    op = _num(opacity, "opacity", 0, 100)
    ang = math.radians(units.angle(rotation))
    anchor = units.point(at)
    rel = Vector(-W / 2.0, -H / 2.0, 0)
    if p1 is not None:
        a = [_num(x, "pixel") for x in str(p1).split(",")]
        rel = Vector((a[0] - pw / 2.0) * mmpp, (ph / 2.0 - a[1]) * mmpp, 0)
    c = anchor - _rot2(rel, Vector(), ang)
    z = units.length(elevation)
    with _guard(d):
        im = d.addObject("Image::ImagePlane", "RefImage")
        im.ImageFile = path
        im.XSize, im.YSize = W, H
        im.Placement = FreeCAD.Placement(Vector(c.x, c.y, z), FreeCAD.Rotation(Vector(0, 0, 1), math.degrees(ang)))
        lbl = _label(im, name, "Reference " + os.path.splitext(os.path.basename(str(file)))[0][:30])
        for prop, val, kind in (("AIOpacity", op, "App::PropertyPercent"), ("AILocked", _on(lock, "lock"),
                                                                            "App::PropertyBool")):
            im.addProperty(kind, prop, "AI", "reference image setting")
            setattr(im, prop, int(val) if kind.endswith("Percent") else val)
        if _on(lock, "lock"):
            im.setEditorMode("Placement", ["ReadOnly"])
        vo = getattr(im, "ViewObject", None)
        if vo is not None:
            if "Transparency" in vo.PropertiesList:
                vo.Transparency = int(100 - op)
            if _on(lock, "lock") and "Selectable" in vo.PropertiesList:
                vo.Selectable = False
        d.recompute()
        im.XSize, im.YSize = W, H   # the GUI resets the size from the file's own dpi when the file is set
    return {"id": lbl, "summary": "Reference image %s: %d x %d px at %.3f mm/px (%s) = %s x %s, at %s z=%s, %s%% "
                                  "opaque%s" % (lbl, pw, ph, mmpp, how, fl(W), fl(H), "(%s, %s)" % (fl(anchor.x),
                                                                                                  fl(anchor.y)),
                                                fl(z), int(op), ", locked" if _on(lock, "lock") else ""),
            "size": "%s x %s" % (fl(W), fl(H)), "mm_per_px": round(mmpp, 4)}


# ------------------------------------------------------------------ massing

def _edge_roles(pts, front, d):
    n = len(pts)
    normals = []
    for i in range(n):
        u = pts[(i + 1) % n] - pts[i]
        u.normalize()
        normals.append(Vector(u.y, -u.x, 0))
    if front is not None:
        s = str(front).strip().lower()
        if s.isdigit():
            fi = int(s)
            if fi >= n:
                _fail("front edge %d does not exist (plot has %d edges)" % (fi, n))
        else:
            fi = max(range(n), key=lambda i: normals[i].dot(_dir_vec(s)))
    else:
        fi = (finish._meta(d, "AIPlot") or {}).get("gate_edge")
        if fi is None or fi >= n:
            fi = max(range(n), key=lambda i: normals[i].dot(Vector(0, -1, 0)))
    ri = min(range(n), key=lambda i: normals[i].dot(normals[fi]))
    return [("front" if i == fi else "rear" if i == ri else "side", _compass(normals[i]), normals[i]) for i in range(n)]


def _need(req, role, comp):
    v = req.get(role, req.get(comp.replace("-", ""), req.get(comp, req.get("all"))))
    if v is None and role == "side":
        v = req.get("left", req.get("right"))
    return v


def _inset(pts, roles, req):
    f = _face(pts)
    n = len(pts)
    for i in range(n):
        s = _need(req, roles[i][0], roles[i][1])
        if not s:
            continue
        a, b = pts[i], pts[(i + 1) % n]
        u = b - a
        u.normalize()
        out = roles[i][2]
        p0, p1 = a - out * s - u * BIG, b - out * s + u * BIG
        cut = Part.Face(Part.makePolygon([p0, p1, p1 + out * BIG, p0 + out * BIG, p0]))
        f = f.cut(cut)
        if not f.Faces:
            return None
        f = max(f.Faces, key=lambda x: x.Area)
    return f


def _rules_merge(rules_file, **given):
    r = _rules_file(rules_file)
    out = {k: v for k, v in r.items()}
    out.update({k: v for k, v in given.items() if v is not None})
    return out


@tool("massing", "Buildable envelope and massing for feasibility: plot (or the terrain plot), setbacks per side, "
      "height limit or floors, FSI/FAR and ground coverage -> envelope solid, floor plates that fit, built-up area")
def massing(plot=None, setbacks=None, fsi=None, coverage=None, height=None, floors=None, floor_height="3m",
            front=None, rules_file=None, name=None):
    d = _doc()
    r = _rules_merge(rules_file, setbacks=setbacks, fsi=fsi, coverage=coverage, height=height)
    pts, gz, src = _plot(d, plot)
    if pts is None:
        _fail("no plot", "give plot='0,0; 12m,0; 12m,24m; 0,24m' or make the site with terrain first")
    if r.get("setbacks") is None:
        _fail("give the setbacks your bylaw asks for", "e.g. setbacks='front:3m,rear:1.5m,side:1m' (all:0 for none) "
                                                     "or rules_file=<json> with setbacks/fsi/coverage/height")
    req = _parse_req(r["setbacks"], "setbacks")
    fh = units.length(floor_height)
    if fh <= 0:
        _fail("floor_height must be above 0")
    hmax = units.length(r["height"]) if r.get("height") is not None else None
    nmax = int(_num(floors, "floors", 1, 200)) if floors is not None else None
    if hmax is None and nmax is None:
        _fail("give a height limit or floors", "e.g. height=15m (your bylaw's limit) or floors=4")
    n_h = int(math.floor(hmax / fh + 1e-6)) if hmax is not None else nmax
    if nmax is not None:
        n_h = min(n_h, nmax)
    if n_h < 1:
        _fail("height %s is under one floor of %s" % (fl(hmax), fl(fh)))
    plot_f = _face(pts)
    pa = plot_f.Area
    roles = _edge_roles(pts, front, d)
    env = _inset(pts, roles, req)
    if env is None or env.Area < 1e6:
        _fail("the setbacks leave no buildable area", "check the setbacks against the plot size (%s x %s)" % (
            fl(plot_f.BoundBox.XLength), fl(plot_f.BoundBox.YLength)))
    plate = env
    notes = []
    if r.get("coverage") is not None:
        cov = _num(r["coverage"], "coverage", 1, 100)
        cap = pa * cov / 100.0
        if plate.Area > cap:
            k = math.sqrt(cap / plate.Area)
            c = plate.CenterOfMass
            m = FreeCAD.Matrix()
            m.scale(k, k, 1)
            plate = plate.copy().transformGeometry(m).Faces[0]
            plate.translate(c - plate.CenterOfMass)
            notes.append("plate shrunk to %.0f%% coverage" % cov)
    fsi_v = _num(r["fsi"], "fsi", 0.01, 50) if r.get("fsi") is not None else None
    allowed = fsi_v * pa if fsi_v is not None else None
    plates = []
    for i in range(n_h):
        if allowed is not None:
            left = allowed - sum(p.Area for p in plates)
            if left < 1e6:
                break
            if left < plate.Area:
                k = math.sqrt(left / plate.Area)
                m = FreeCAD.Matrix()
                m.scale(k, k, 1)
                part = plate.copy().transformGeometry(m).Faces[0]
                part.translate(plate.CenterOfMass - part.CenterOfMass)
                plates.append(part)
                notes.append("top floor %s (FSI balance)" % _sq2(part.Area))
                break
        plates.append(plate)
    total = sum(p.Area for p in plates)
    top = gz + n_h * fh
    with _guard(d):
        e = env.copy()
        e.translate(Vector(0, 0, gz - e.BoundBox.ZMin))
        eo = d.addObject("Part::Feature", "Envelope")
        eo.Shape = e.extrude(Vector(0, 0, n_h * fh))
        eo.Label = _free_label(d, (name or "Massing") + " envelope")
        _tag(eo, "envelope", None, (0.55, 0.75, 0.95))
        vo = getattr(eo, "ViewObject", None)
        if vo is not None:
            vo.Transparency = 80
        solids = []
        for i, p in enumerate(plates):
            q = p.copy()
            q.translate(Vector(0, 0, gz + i * fh - q.BoundBox.ZMin))
            solids.append(q.extrude(Vector(0, 0, fh - 150.0)))
        mo = d.addObject("Part::Feature", "Massing")
        mo.Shape = Part.makeCompound(solids)
        lbl = _label(mo, name, "Massing")
        _tag(mo, "massing", None, (0.92, 0.9, 0.85))
    res = {"id": lbl, "envelope": eo.Label, "floors": len(plates), "plot_area": "%.2f m2" % (pa / 1e6),
           "built_up": "%.2f m2" % (total / 1e6), "fsi": round(total / pa, 3), "coverage": round(plate.Area / pa * 100, 1)}
    res["summary"] = ("Plot %s (%s): buildable footprint %s after setbacks (%s); %d floor%s of %s = built-up %s, FSI "
                      "%.2f%s, coverage %.1f%%, envelope height %s (top %s)%s" % (
                          _sq2(pa), src, _sq2(env.Area), ", ".join("%s %s" % (k, fl(v)) for k, v in req.items()),
                          len(plates), "" if len(plates) == 1 else "s", _sq2(plate.Area), _sq2(total), total / pa,
                          " of %.2f allowed" % fsi_v if fsi_v is not None else "", plate.Area / pa * 100,
                          fl(n_h * fh), fl(top), ("; " + "; ".join(notes)) if notes else ""))
    if r.get("source"):
        res["summary"] += "; rules: %s" % r["source"]
    return res


# ------------------------------------------------------------------ bylaw check

NBC = "NBC 2016 Vol.1 Part 3, requirements of parts of buildings (commonly cited value; check your edition)"
NBC_ST = "NBC 2016 Part 3/Part 4, stairs for residential buildings (commonly cited value; check your edition)"
# key -> (value, unit, source); areas m2, lengths m. Local bylaws override these via rules= or rules_file=.
RULESETS = {"nbc2016": {
    "habitable_area": (9.5, "m2", NBC), "habitable_area_other": (7.5, "m2", NBC), "habitable_width": (2.4, "m", NBC),
    "habitable_height": (2.75, "m", NBC), "kitchen_area": (5.0, "m2", NBC), "kitchen_width": (1.8, "m", NBC),
    "kitchen_height": (2.75, "m", NBC), "bath_area": (1.8, "m2", NBC), "bath_width": (1.2, "m", NBC),
    "wc_area": (1.1, "m2", NBC), "wc_width": (0.9, "m", NBC), "bath_wc_area": (2.8, "m2", NBC),
    "bath_wc_width": (1.2, "m", NBC), "bath_height": (2.2, "m", NBC),
    "window_ratio": (0.1, "of floor area", NBC + "; 1/10 for most climates, some bylaws ask 1/6"),
    "stair_width": (1.0, "m", NBC_ST), "riser_max": (0.19, "m", NBC_ST), "tread_min": (0.25, "m", NBC_ST)}}
HABITABLE = ("bed", "living", "drawing", "hall", "dining", "study", "family", "guest", "lounge", "master", "kids",
             "office", "room")


def _rtype(name):
    n = name.lower()
    bath = any(w in n for w in ("bath", "shower"))
    wc = any(w in n for w in ("wc", "w.c", "powder", "lavatory"))
    if "toilet" in n:   # Indian plans: 'toilet' = bath + WC together
        return "bath_wc"
    if bath and wc:
        return "bath_wc"
    if bath:
        return "bath"
    if wc:
        return "wc"
    if finish.kind_of(name) == "kitchen":
        return "kitchen"
    if any(w in n for w in ("store", "utility", "balcony", "passage", "lobby", "foyer", "sit-out", "verandah",
                            "terrace", "pooja", "puja", "wash", "duct", "shaft", "parking", "porch", "stair")):
        return None
    if any(w in n for w in HABITABLE):
        return "habitable"
    return None


def _ruleset(rules, rules_file):
    base = str(rules or "nbc2016").strip().lower()
    over = {}
    if base not in RULESETS:
        over = _kv(rules, "rules")
        base = "nbc2016"
    rs = {k: [v, u, s] for k, (v, u, s) in RULESETS[base].items()}
    f = _rules_file(rules_file)
    src = f.get("source", os.path.basename(str(rules_file)) if rules_file else None)
    for k, v in list((f.get("rules") or {}).items()) + list(over.items()):
        k = k.strip().lower()
        if k not in rs:
            _fail("unknown rule %r" % k, "rules: " + ", ".join(sorted(rs)))
        if rs[k][1] == "m":
            val = units.length(v, "m") / 1000.0
        elif rs[k][1] == "m2":
            val = _num(str(v).lower().replace("m2", ""), k, 0)
        else:
            val = _ratio(v, k)
        rs[k] = [val, rs[k][1], src or "user override"]
    return rs, f


def _win_area(win):
    try:
        return win.Width.Value * win.Height.Value
    except Exception:
        bb = win.Shape.BoundBox
        return max(bb.XLength, bb.YLength) * bb.ZLength


@tool("bylaw_check", "Building rules check (NBC 2016 values by default, local bylaw via rules/rules_file): room "
      "areas and widths, heights, window area >= 1/10 floor, stair width/riser/tread; with limits given also FSI, "
      "coverage, setbacks, height and parking; each failure says where and the fix", mutates=True)
def bylaw_check(rules="nbc2016", rules_file=None, fsi=None, coverage=None, setbacks=None, max_height=None,
                units_count=None, parking_per_unit=None, front=None):
    d = _doc()
    rs, f = _ruleset(rules, rules_file)
    lim = {k: (f.get(k) if v is None else v) for k, v in (("fsi", fsi), ("coverage", coverage), ("setbacks", setbacks),
                                                         ("max_height", max_height), ("units_count", units_count),
                                                         ("parking_per_unit", parking_per_unit))}
    rooms = _all_rooms(d)
    stairs = [o for o in d.Objects if (Draft.getType(o) == "Stairs" or getattr(o, "AIBimx", "") == "stairs")
              and not o.Shape.isNull()]
    if not rooms and not stairs:
        _fail("nothing to check", "draw rooms (plan_room/room) or build stairs first")
    rows, fails = [], []

    def add(check, where, found, need, ok, key, fix):
        src = rs[key][2] if key in rs else key
        rows.append([check, where, found, need, "OK" if ok else "FAIL", src[:60]])
        if not ok:
            fails.append({"check": check, "where": where, "found": found, "need": need, "fix": fix, "source": src})
    clear = {n: c for a in _level_areas(d).values() for n, c in a["rooms"]} if rooms else {}
    wins = _windows(d, False)
    hab = []
    for r in rooms:
        t = _rtype(r["name"])
        if t is None:
            continue
        area = clear.get(r["name"], _face(r["pts"]).Area) / 1e6
        width = _min_width(r["pts"]) / 1000.0
        if t == "habitable":
            hab.append((area, r))
        else:
            a_need, w_need = rs[t + "_area"][0], rs[t + "_width"][0]
            add("%s area" % t.replace("_", "+"), r["name"], "%.2f m2" % area, ">= %.2f m2" % a_need, area >= a_need - 1e-3,
                t + "_area", "enlarge %s by %.2f m2" % (r["name"], a_need - area))
            add("%s width" % t.replace("_", "+"), r["name"], "%.2f m" % width, ">= %.2f m" % w_need,
                width >= w_need - 1e-3, t + "_width", "widen %s to %.2f m" % (r["name"], w_need))
        hk = {"habitable": "habitable_height", "kitchen": "kitchen_height"}.get(t, "bath_height")
        if r.get("top") is not None:
            ht = (r["top"] - r["z"]) / 1000.0
            add("clear height", r["name"], "%.2f m" % ht, ">= %.2f m" % rs[hk][0], ht >= rs[hk][0] - 1e-3, hk,
                "raise the storey/ceiling of %s to %.2f m" % (r["name"], rs[hk][0]))
        if t in ("habitable", "kitchen"):
            near = [w for w in wins if r["z"] - 100 <= w.Shape.BoundBox.ZMin <= (r["top"] or r["z"] + 4000)
                    and min(_plan_dist((r["pts"][i], r["pts"][(i + 1) % len(r["pts"])]), w.Shape.BoundBox.Center)
                            for i in range(len(r["pts"]))) < 600]
            wa = sum(_win_area(w) for w in near) / 1e6
            need = rs["window_ratio"][0] * area
            add("window area", r["name"], "%.2f m2 (%d window%s)" % (wa, len(near), "" if len(near) == 1 else "s"),
                ">= %.2f m2" % need, wa >= need - 1e-3, "window_ratio",
                "add %.2f m2 of window to %s (e.g. one %s x 1.2 m)" % (need - wa, r["name"],
                                                                       fl(max(600.0, (need - wa) * 1e6 / 1200.0))))
    hab.sort(key=lambda x: -x[0])
    for i, (area, r) in enumerate(hab):
        key = "habitable_area" if i == 0 else "habitable_area_other"
        a_need = rs[key][0]
        add("habitable area", r["name"], "%.2f m2" % area, ">= %.2f m2" % a_need, area >= a_need - 1e-3, key,
            "enlarge %s by %.2f m2" % (r["name"], a_need - area))
        width = _min_width(r["pts"]) / 1000.0
        add("habitable width", r["name"], "%.2f m" % width, ">= %.2f m" % rs["habitable_width"][0],
            width >= rs["habitable_width"][0] - 1e-3, "habitable_width",
            "widen %s to %.2f m" % (r["name"], rs["habitable_width"][0]))
    for s in stairs:
        if Draft.getType(s) == "Stairs":
            w, rz, tr = s.Width.Value, s.RiserHeight.Value, s.TreadDepth.Value
        elif "AIRiser" in s.PropertiesList:
            w, rz, tr = s.AIStairWidth.Value, s.AIRiser.Value, s.AITread.Value
        else:
            continue
        add("stair width", s.Label, fl(w), ">= %s" % fl(rs["stair_width"][0] * 1000), w >= rs["stair_width"][0] * 1000 - 1,
            "stair_width", "make %s %s wide" % (s.Label, fl(rs["stair_width"][0] * 1000)))
        add("stair riser", s.Label, fl(rz), "<= %s" % fl(rs["riser_max"][0] * 1000), rz <= rs["riser_max"][0] * 1000 + 1,
            "riser_max", "add steps: %d risers keep it under %s" % (
                math.ceil(rz * max(1, round(s.Shape.BoundBox.ZLength / max(rz, 1))) / (rs["riser_max"][0] * 1000)),
                fl(rs["riser_max"][0] * 1000)))
        add("stair tread", s.Label, fl(tr), ">= %s" % fl(rs["tread_min"][0] * 1000), tr >= rs["tread_min"][0] * 1000 - 1,
            "tread_min", "use tread=%s" % fl(rs["tread_min"][0] * 1000))
    pts, gz, src = _plot(d, None)
    la = _level_areas(d) if (lim["fsi"] or lim["coverage"] or lim["setbacks"]) else {}
    if (lim["fsi"] or lim["coverage"] or lim["setbacks"]) and pts is None:
        _fail("FSI/coverage/setback limits need a plot", "make the site with terrain plot=... first")
    if pts is not None and la:
        pa = _face(pts).Area
        tb = sum(a["built"] for a in la.values())
        first = list(la.values())[0]
        if lim["fsi"] is not None:
            v, need = tb / pa, _num(lim["fsi"], "fsi", 0)
            add("FSI", "building", "%.2f" % v, "<= %.2f" % need, v <= need + 1e-9, "local bylaw (fsi given)",
                "cut %s of built-up area" % _sq2(tb - need * pa))
        if lim["coverage"] is not None:
            v, need = first["built"] / pa * 100, _num(lim["coverage"], "coverage", 0, 100)
            add("ground coverage", "ground floor", "%.1f%%" % v, "<= %.0f%%" % need, v <= need + 1e-9,
                "local bylaw (coverage given)", "reduce the ground floor by %s" % _sq2(first["built"] - need / 100 * pa))
        if lim["setbacks"]:
            req = _parse_req(lim["setbacks"], "setbacks")
            foot = None
            for a in la.values():
                if a["foot"] is not None:
                    foot = a["foot"] if foot is None else foot.fuse(a["foot"])
            for i, (role, comp, dist) in enumerate(_setbacks(pts, foot, front, d) if foot is not None else []):
                need = _need(req, role, comp)
                if need is not None:
                    add("setback", "%s (%s, edge %d)" % (role, comp, i), fl(dist), ">= %s" % fl(need), dist >= need - 1,
                        "local bylaw (setbacks given)", "move the building %s away from the %s edge" % (
                            fl(need - dist), comp))
    if lim["max_height"] is not None:
        bs = _buildings(d)
        if bs:
            ht = max(o.Shape.BoundBox.ZMax for o in bs) - (gz or 0.0)
            need = units.length(lim["max_height"])
            add("building height", "building", fl(ht), "<= %s" % fl(need), ht <= need + 1, "local bylaw (max_height "
                "given)", "lower the building by %s" % fl(ht - need))
    if lim["parking_per_unit"] is not None:
        if lim["units_count"] is None:
            _fail("parking_per_unit needs units_count (dwelling units)", "e.g. units_count=4 parking_per_unit=1")
        need = math.ceil(_num(lim["units_count"], "units_count", 0) * _num(lim["parking_per_unit"], "parking_per_unit", 0))
        have = sum(max(0, len(o.Shape.Solids) - 1) for o in d.Objects
                   if getattr(o, "AIBimx", "") == "parking" and o.Label.endswith("markings"))
        add("parking", "site", "%d bay(s)" % have, ">= %d" % need, have >= need, "local bylaw (parking given)",
            "add %d bay(s): site_feature kind=parking count=%d" % (need - have, need - have))
    if not rows:
        _fail("no room matched a rule", "name rooms Bedroom, Living, Kitchen, Bath, WC, Toilet... (store, passage, "
                                        "balcony are not checked)")
    grp, pages = _table(d, "Bylaw check", ["Check", "Where", "Found", "Need", "Result", "Source"], rows,
                        ["Values from %s unless overridden; the local development control rules prevail." % (
                            "NBC 2016" if not f else (f.get("source") or "rules file"))], "Bylaw check")
    s = "Bylaw check: %d checks, %d failing" % (len(rows), len(fails))
    if fails:
        s += ": " + "; ".join("%s %s %s (need %s)" % (x["where"], x["check"], x["found"], x["need"]) for x in fails[:8])
        if len(fails) > 8:
            s += "; +%d more" % (len(fails) - 8)
    else:
        s += " - all pass"
    return {"id": grp.Label, "summary": s, "failures": fails[:30], "checks": len(rows), "pages": pages}


# ------------------------------------------------------------------ vastu

VASTU_SRC = "Vastu Shastra conventions as commonly applied in Indian homes (tradition, not a statutory code; schools differ)"
# name keywords -> (preferred zones, zones to avoid); zones: N NE E SE S SW W NW C (C = brahmasthan, the centre)
VASTU = {
    "entrance": (("N", "NE", "E"), ("SW",)),
    "kitchen": (("SE", "NW"), ("NE", "SW", "C")),
    "master": (("SW",), ("NE", "SE")),
    "pooja": (("NE", "E", "N"), ("S", "SW", "SE")),
    "toilet": (("NW", "W", "S"), ("NE", "C", "SW")),
    "living": (("N", "E", "NE", "NW"), ()),
    "staircase": (("S", "SW", "W"), ("NE", "C")),
    "overhead tank": (("SW", "W"), ("NE", "C")),
    "sump": (("NE", "N", "E"), ("SW", "SE", "C")),
    "slope": (("NE", "N", "E"), ("SW", "S", "W")),
}
ZONES = [["NW", "N", "NE"], ["W", "C", "E"], ["SW", "S", "SE"]]


def _north(d, north):
    if north is not None:
        return units.angle(north)
    return float((finish._meta(d, "AISite") or {}).get("true_north", 0.0))


def _zone_of(p, bb, rot):
    q = rot(p)
    fx = (q.x - bb[0]) / max(bb[2] - bb[0], 1.0)
    fy = (q.y - bb[1]) / max(bb[3] - bb[1], 1.0)
    col = min(2, max(0, int(fx * 3)))
    row = min(2, max(0, int((1 - fy) * 3)))
    return ZONES[row][col]


def _vkey(name):
    n = name.lower()
    if any(w in n for w in ("pooja", "puja", "prayer", "mandir")):
        return "pooja"
    if any(w in n for w in ("toilet", "wc", "bath", "powder")):
        return "toilet"
    if "kitchen" in n:
        return "kitchen"
    if "master" in n:
        return "master"
    if any(w in n for w in ("living", "drawing", "hall", "lounge")):
        return "living"
    return None


@tool("vastu_check", "Vastu review against north (site_setup or north=): entrance, kitchen SE, master bedroom SW, "
      "pooja NE, toilets, staircase, brahmasthan (centre), tanks and ground slope; 3x3 zone grid on the plan + "
      "findings; rules= overrides the zone table")
def vastu_check(north=None, entrance=None, rules=None, grid=True, level=None):
    d = _doc()
    table = {k: (list(a), list(b)) for k, (a, b) in VASTU.items()}
    for k, v in _kv(rules, "rules").items():
        if k not in table:
            _fail("unknown vastu item %r" % k, "items: " + ", ".join(table))
        good, _s, bad = str(v).partition("/")
        table[k] = ([z.strip().upper() for z in good.split() if z.strip()], [z.strip().upper() for z in bad.split()
                                                                           if z.strip()])
        for z in table[k][0] + table[k][1]:
            if z not in sum(ZONES, []):
                _fail("unknown zone %r" % z, "zones: N NE E SE S SW W NW C; e.g. rules='kitchen:SE NW / NE C'")
    rooms = [r for r in _all_rooms(d) if level is None or r["level"].lower() == str(level).lower()]
    walls = [w for w in d.Objects if Draft.getType(w) == "Wall" and not w.Shape.isNull()
             and getattr(w, "AIBimx", "") not in ("compound wall", "parapet")]
    if not rooms and not walls:
        _fail("no plan to review", "draw rooms (plan_room) or build walls first")
    ang = math.radians(_north(d, north))
    c0 = _centre(d)

    def rot(p):   # plan -> north-up frame
        return _rot2(Vector(p.x, p.y, 0), c0, ang)
    pts = [p for r in rooms for p in r["pts"]] or [Vector(v.Point.x, v.Point.y, 0) for w in walls
                                                     for v in w.Shape.Vertexes]
    q = [rot(p) for p in pts]
    bb = (min(p.x for p in q), min(p.y for p in q), max(p.x for p in q), max(p.y for p in q))
    rows, finds, good = [], [], 0

    def judge(item, where, zone, key):
        nonlocal good
        pref, bad = table[key]
        if zone in pref:
            res, fix = "good", ""
            good += 1
        elif zone in bad:
            res, fix = "avoid", "move %s toward %s" % (where, "/".join(pref) or "another zone")
        else:
            res, fix = "neutral", "%s preferred" % "/".join(pref) if pref else ""
        rows.append([item, where, zone, "/".join(pref) or "-", res])
        if res != "good":
            finds.append({"item": item, "where": where, "zone": zone, "result": res, "fix": fix})
    for r in rooms:
        k = _vkey(r["name"])
        if k:
            judge(k, r["name"], _zone_of(_face(r["pts"]).CenterOfMass, bb, rot), k)
    for s in [o for o in d.Objects if (Draft.getType(o) == "Stairs" or getattr(o, "AIBimx", "") == "stairs")
              and not o.Shape.isNull()]:
        judge("staircase", s.Label, _zone_of(s.Shape.BoundBox.Center, bb, rot), "staircase")
    for o in d.Objects:
        k = {"overhead tank": "overhead tank", "sump": "sump"}.get(getattr(o, "AIBimx", ""))
        if k:
            judge(k, o.Label, _zone_of(o.Shape.BoundBox.Center, bb, rot), k)
    doors = _windows(d, True)
    main = None
    if entrance is not None and str(entrance).strip().upper() in sum(ZONES, []):
        judge("entrance", "given", str(entrance).strip().upper(), "entrance")
    else:
        if entrance is not None:
            main = _obj(entrance)
        else:
            main = next((x for x in doors if any(w in x.Label.lower() for w in ("main", "entrance", "front"))), None)
            if main is None and doors:
                fp = finish._footprint(d, min(w.Shape.BoundBox.ZMin for w in walls) + 1000) if walls else None
                outer = [x for x in doors if fp is not None and
                         fp.OuterWire.distToShape(Part.Vertex(Vector(x.Shape.BoundBox.Center.x,
                                                                     x.Shape.BoundBox.Center.y, 1000)))[0] < 400]
                main = max(outer or doors, key=lambda x: x.Width.Value)
        if main is not None:
            judge("entrance", main.Label, _zone_of(main.Shape.BoundBox.Center, bb, rot), "entrance")
    for r in rooms:
        if _zone_of(_face(r["pts"]).CenterOfMass, bb, rot) == "C" and (_vkey(r["name"]) in ("toilet", "kitchen") or
                                                                       "stair" in r["name"].lower()):
            finds.append({"item": "brahmasthan", "where": r["name"], "zone": "C", "result": "avoid",
                          "fix": "keep the centre open; move %s out of it" % r["name"]})
            rows.append(["brahmasthan", r["name"], "C", "open", "avoid"])
    meta = finish._meta(d, "AIPlot") or {}
    if meta.get("slope"):
        dv = Vector(meta["dir"][0], meta["dir"][1], 0)
        far = c0 + dv * 1e5
        judge("slope", "ground falls toward", _zone_of(far, (bb[0] - 1, bb[1] - 1, bb[2] + 1, bb[3] + 1), rot), "slope")
    if not rows:
        _fail("no room or element the vastu table knows", "name rooms Kitchen, Pooja, Master bedroom, Toilet, "
                                                         "Living... or add doors/stairs")
    grp_lbl = None
    if _on(grid, "grid"):
        z = (min(r["z"] for r in rooms) if rooms else min(w.Shape.BoundBox.ZMin for w in walls)) + 8.0
        g = finish.group(d, "Vastu grid")
        for o in list(g.Group):
            d.removeObject(o.Name)
        inv = lambda x, y: _rot2(Vector(x, y, 0), c0, -ang) + Vector(0, 0, z)
        dx, dy = (bb[2] - bb[0]) / 3.0, (bb[3] - bb[1]) / 3.0
        from .sheetpage import paint
        from .plan import _style
        for row in range(3):
            for col in range(3):
                x0, y1 = bb[0] + col * dx, bb[3] - row * dy
                w = Draft.make_wire([inv(x0, y1 - dy), inv(x0 + dx, y1 - dy), inv(x0 + dx, y1), inv(x0, y1)],
                                    closed=True, face=False)
                w.Label = "Vastu zone %s" % ZONES[row][col]
                paint(w, line=(0.9, 0.5, 0.1), width=1.5, dashed=True)
                t = Draft.make_text([ZONES[row][col]], inv(x0 + dx / 2, y1 - dy / 2))
                _style(t, max(150.0, min(dx, dy) / 6))
                paint(t, text=(0.9, 0.5, 0.1), just="Center")
                t.Label = "Vastu label %s" % ZONES[row][col]
                g.addObject(w)
                g.addObject(t)
        grp_lbl = g.Label
    sh = _spreadsheet(d, "Vastu review", ["Item", "Where", "Zone", "Preferred", "Result"], rows + [[VASTU_SRC]])
    s = "Vastu (true north %s from +Y): %d of %d good" % (units.fmt_angle(math.degrees(ang)), good, len(rows))
    if finds:
        s += "; " + "; ".join("%s %s in %s (%s)" % (f_["item"], f_["where"], f_["zone"], f_["result"]) for f_ in finds[:8])
    return {"id": sh.Label, "summary": s, "findings": finds, "grid": grp_lbl, "source": VASTU_SRC}


# ------------------------------------------------------------------ submission drawing set

SUB_SHEETS = ("site", "location", "plans", "area", "schedules", "title")


def _site_plan(d, pts, front, road_width, plot_no):
    from .drawings import _north
    pf = _face(pts)
    bb = pf.BoundBox
    span = max(bb.XLength, bb.YLength)
    grp, s = _sheet_new(d, "Site plan", span / 45.0)
    o = Vector(bb.XMin, bb.YMin, 0)
    loc = [p - o for p in pts]
    s.line(loc, (0.1, 0.1, 0.1), 3.0, closed=True, label="plot boundary")
    la = _level_areas(d)
    foot = None
    for a in la.values():
        if a["foot"] is not None:
            foot = a["foot"] if foot is None else foot.fuse(a["foot"])
    if foot is not None:
        for f in foot.Faces:
            s.line([Vector(v.Point.x, v.Point.y, 0) - o for v in f.OuterWire.OrderedVertexes], (0.15, 0.15, 0.15), 2.5,
                   closed=True, label="building footprint")
        roles = _edge_roles(pts, front, d)
        for i in range(len(pts)):
            a, b = pts[i], pts[(i + 1) % len(pts)]
            mid = (a + b) * 0.5
            dist, prs, _info = Part.Vertex(mid).distToShape(foot)
            p, q = prs[0][0], prs[0][1]
            s.dim(Vector(p.x, p.y, 0) - o, Vector(q.x, q.y, 0) - o, 0.0)
            s.text("%s SETBACK %s" % (roles[i][0].upper(), fl(dist)), (mid + q) * 0.5 - o + Vector(s.txt * 0.4, 0, 0),
                   s.txt * 0.8, label="setback ")
    if road_width is not None:
        rw = units.length(road_width)
        fi = [i for i, r in enumerate(_edge_roles(pts, front, d)) if r[0] == "front"][0]
        a, b = pts[fi], pts[(fi + 1) % len(pts)]
        n = _edge_roles(pts, front, d)[fi][2]
        s.line([a - o, b - o, b + n * rw - o, a + n * rw - o], (0.4, 0.4, 0.4), 1.5, dashed=True, closed=True,
               label="road")
        s.text("ROAD %s WIDE" % fl(rw), (a + b) * 0.5 + n * (rw / 2) - o, s.txt, center=True, label="road ")
    s.text(["PLOT %s" % (plot_no or ""), "AREA %s" % _sq2(pf.Area)], Vector(bb.XLength / 2, bb.YLength / 2, 0),
           s.txt * 1.2, center=True, label="plot ")
    tn = float((finish._meta(d, "AISite") or {}).get("true_north", 0.0))
    _north(s, Vector(bb.XLength + s.txt * 4, bb.YLength - s.txt * 4, 0), s.txt)
    if tn:
        s.text("true north %s" % units.fmt_angle(tn), Vector(bb.XLength + s.txt * 2, bb.YLength - s.txt * 8, 0),
               s.txt * 0.7, label="north ")
    s.frame(FreeCAD.BoundBox(0, 0, 0, bb.XLength, bb.YLength, 0), "Site plan", "Scale 1:200 - setbacks to the "
                                                                                  "building line")
    return grp


def _location_plan(d, pts, address, plot_no, survey_no):
    pf = _face(pts)
    L = max(pf.BoundBox.XLength, pf.BoundBox.YLength) * 4
    grp, s = _sheet_new(d, "Location plan", L / 40.0)
    s.line([Vector(0, 0, 0), Vector(L, 0, 0), Vector(L, L, 0), Vector(0, L, 0)], (0.3, 0.3, 0.3), 1.5, closed=True,
           label="location frame")
    for y in (L * 0.45, L * 0.55):
        s.line([Vector(0, y, 0), Vector(L, y, 0)], (0.4, 0.4, 0.4), 1.0, label="road")
    for x in (L * 0.3, L * 0.38):
        s.line([Vector(x, 0, 0), Vector(x, L, 0)], (0.4, 0.4, 0.4), 1.0, label="road")
    k = L / 4.0 / max(pf.BoundBox.XLength, pf.BoundBox.YLength)
    c = Vector(L * 0.62, L * 0.7, 0)
    q = [c + (p - pf.CenterOfMass) * k for p in pts]
    s.line([Vector(v.x, v.y, 0) for v in q], (0.8, 0.1, 0.1), 3.0, closed=True, label="site")
    s.text("SITE", c, s.txt * 1.2, (0.8, 0.1, 0.1), center=True, label="site ")
    lines = [x for x in ("Plot no. %s" % plot_no if plot_no else None, "Survey no. %s" % survey_no if survey_no else None,
                         str(address) if address else None) if x]
    s.text(lines or ["(address)"], Vector(L * 0.05, L * 0.2, 0), s.txt, label="address ")
    s.frame(FreeCAD.BoundBox(0, 0, 0, L, L, 0), "Location plan", "Not to scale")
    return grp


def _title_sheet(d, info, drawings):
    t = 250.0
    grp, s = _sheet_new(d, "Submission title block", t)
    W = t * 60
    y = 0.0
    rows = [(k, v) for k, v in info if v]
    for k, v in reversed(rows):
        s.line([Vector(0, y, 0), Vector(W, y, 0)], (0.2, 0.2, 0.2), 1.0, label="title rule")
        s.text(k.upper(), Vector(t * 0.5, y + t * 0.5, 0), t * 0.8, (0.3, 0.3, 0.3), label="title key ")
        s.text(str(v), Vector(W * 0.3, y + t * 0.5, 0), t, label="title value ")
        y += t * 2
    s.line([Vector(0, 0, 0), Vector(W, 0, 0), Vector(W, y, 0), Vector(0, y, 0)], (0.1, 0.1, 0.1), 2.5, closed=True,
           label="title border")
    s.text(["DRAWINGS:"] + ["%d. %s" % (i + 1, n) for i, n in enumerate(drawings)], Vector(0, y + t * 2, 0), t * 0.9,
           label="drawing list ")
    bw = W / 3.0
    for i, who in enumerate(("Signature of owner", "Signature of architect", "Approved by (sanctioning authority)")):
        x0 = i * bw
        s.line([Vector(x0, -t * 8, 0), Vector(x0 + bw, -t * 8, 0), Vector(x0 + bw, -t, 0), Vector(x0, -t, 0)],
               (0.1, 0.1, 0.1), 2.0, closed=True, label="signature box")
        s.text(who, Vector(x0 + t * 0.5, -t * 7.3, 0), t * 0.8, label="signature ")
    s.frame(FreeCAD.BoundBox(0, -t * 8, 0, W, y + t * (3 + 1.5 * len(drawings)), 0), "Submission drawing",
            "Owner / architect declaration")
    return grp


@tool("submission_drawing", "Municipal sanction (building permit) drawing set: site plan with setbacks, location "
      "plan, floor plans + elevations + section, area statement, door/window schedules and a title sheet with owner, "
      "architect, plot/survey no. and signature boxes; TechDraw pages for each")
def submission_drawing(owner, architect, plot_no=None, survey_no=None, address=None, architect_reg=None,
                       authority=None, road_width=None, front=None, fsi=None, coverage=None, setbacks=None,
                       sheets="site,location,plans,area,schedules,title"):
    d = _doc()
    want = [x.lower() for x in _list(sheets)]
    for w in want:
        if w not in SUB_SHEETS:
            _fail("unknown sheet %r" % w, "sheets: " + ", ".join(SUB_SHEETS))
    if not [o for o in d.Objects if Draft.getType(o) == "Wall"]:
        _fail("no walls in the model", "build the house first (walls_from_plan), then the submission set")
    pts, _gz, _src = _plot(d, None)
    if pts is None and ("site" in want or "location" in want):
        _fail("no plot for the site plan", "make the site first: terrain plot='0,0; 12m,0; 12m,18m; 0,18m'")
    from .drawings import drawing_set
    from .bimx import area_statement, schedule
    made, pages, notes = [], [], []
    mine = []
    if "site" in want:
        mine.append(_site_plan(d, pts, front, road_width, plot_no))
    if "location" in want:
        mine.append(_location_plan(d, pts, address, plot_no, survey_no))
    if "plans" in want:
        r = drawing_set.__wrapped__(sheets="plan,elevations,section")
        made += r["sheets"]
        pages += r["pages"]
    if "area" in want:
        r = area_statement.__wrapped__(fsi=fsi, coverage=coverage, setbacks=setbacks, front=front)
        made.append(r["id"])
        pages += r.get("pages") or []
        if r.get("issues"):
            notes.append("area statement issues: " + "; ".join(r["issues"]))
    if "schedules" in want:
        for kind in ("door", "window"):
            if _windows(d, kind == "door"):
                r = schedule.__wrapped__(kind=kind)
                made.append(r["id"])
                pages += r.get("pages") or []
    names = [g.Label for g in mine] + made
    if "title" in want:
        info = [("Project", "Proposed residential building"), ("Owner", owner), ("Plot no.", plot_no),
                ("Survey no.", survey_no), ("Address", address), ("Architect", architect),
                ("Registration no.", architect_reg), ("Authority", authority)]
        mine.append(_title_sheet(d, info, names))
    pages = _pages(d, mine, "Submission drawing") + pages
    allnames = [g.Label for g in mine] + made
    s = "Submission set for %s (architect %s): %d sheets - %s; %d TechDraw pages" % (
        owner, architect, len(allnames), ", ".join(allnames), len(pages))
    if notes:
        s += "; CHECK: " + " | ".join(notes)
    return {"id": allnames[0], "summary": s, "sheets": allnames, "pages": pages}


# ------------------------------------------------------------------ wall sweeps

# kind -> (projection mm, height mm, where); typical Indian site practice sizes, all overridable
SWEEPS = {"chajja": (600.0, 100.0, "window"), "cornice": (300.0, 150.0, "top"), "plinth_band": (50.0, 150.0, "base"),
          "drip_mould": (40.0, 40.0, "top"), "band": (75.0, 150.0, "mid"), "skirting": (12.0, 100.0, "room"),
          "coping": (50.0, 75.0, "cap")}


def _mk(d, shape, name, default, ifc, kind, material, color=None, lv=None):
    for t in (ifc, "Building Element Proxy", "Undefined"):
        try:
            return _struct(d, shape, name, default, t, kind, material, lv, color)
        except ValueError:
            continue
    _fail("could not make %s" % default)


def _outer_faces(walls, z):
    from .bimx import _wall_cuts
    cuts = _wall_cuts(walls, z)
    if not cuts:
        return []
    u = cuts[0] if len(cuts) == 1 else cuts[0].fuse(cuts[1:]).removeSplitter()
    return [Part.Face(f.OuterWire) for f in u.Faces]


@tool("wall_sweep", "Profile run along walls: kind = chajja (sunshade over each window), cornice, plinth_band, "
      "drip_mould, band, skirting (inside a room), coping (on wall tops); projection, height, z; walls/windows/room "
      "pick where; or points= for any path")
def wall_sweep(kind, walls=None, windows=None, room=None, points=None, projection=None, height=None, z=None,
               lintel="150mm", extend="150mm", material=None, name=None):
    d = _doc()
    k = str(kind).strip().lower().replace(" ", "_").replace("-", "_")
    if k not in SWEEPS:
        _fail("unknown kind %r" % kind, "kinds: " + ", ".join(SWEEPS))
    proj = units.length(projection) if projection is not None else SWEEPS[k][0]
    hh = units.length(height) if height is not None else SWEEPS[k][1]
    if proj <= 0 or hh <= 0:
        _fail("projection and height must be above 0")
    mat = material or ("tile" if k == "skirting" else "RCC" if k == "chajja" else "cement plaster")
    shapes = []
    if points is not None:
        pts = _points(points)
        zz = units.length(z) if z is not None else 0.0
        for a, b in zip(pts, pts[1:]):
            u = _dir(a, b)
            box = Part.makeBox((b - a).Length + proj, proj, hh, Vector(-proj / 2.0, -proj / 2.0, 0))
            box.rotate(Vector(0, 0, 0), Vector(0, 0, 1), math.degrees(math.atan2(u.y, u.x)))
            box.translate(Vector(a.x, a.y, zz))
            shapes.append(box)
        what = "along %d point%s" % (len(pts), "s")
    elif k == "chajja":
        ws = [_obj(x) for x in _list(windows)] if windows else [w for w in _windows(d, False)]
        if walls:
            keep = {w.Name for w in _walls(d, walls)}
            ws = [w for w in ws if any(h.Name in keep for h in (w.Hosts or []))]
        if not ws:
            _fail("no windows to shade", "add windows first, or name them: windows='W1,W2'")
        lt, ex = units.length(lintel), units.length(extend)
        cc = _centre(d)
        for win in ws:
            if Draft.getType(win) != "Window" or not win.Hosts:
                _fail("%s is not a window in a wall" % win.Label)
            host = win.Hosts[0]
            segs = _segments(host)
            c = win.Shape.BoundBox.Center
            i = min(range(len(segs)), key=lambda j: _plan_dist(segs[j], c))
            p0, p1 = segs[i]
            dd = _dir(p0, p1)
            nl = Vector(-dd.y, dd.x, 0)
            w = win.Width.Value
            off = _along(segs[i], c) - w / 2.0
            t0, t1, _zm, _h = _extent(host, p0, p1, off, w)
            sgn = 1.0 if (Vector(c.x, c.y, 0) - cc).dot(nl) >= 0 else -1.0
            out = nl * sgn
            q = Vector(p0.x, p0.y, 0) + dd * (off - ex) + nl * (t1 if sgn > 0 else t0)
            zb = win.Shape.BoundBox.ZMax + lt
            te = max(50.0, hh * 0.75)
            prof = Part.Face(Part.makePolygon([q + Vector(0, 0, zb), q + out * proj + Vector(0, 0, zb),
                                               q + out * proj + Vector(0, 0, zb + te), q + Vector(0, 0, zb + hh),
                                               q + Vector(0, 0, zb)]))
            shapes.append(prof.extrude(dd * (w + 2 * ex)))
        what = "over %d window%s, %s out" % (len(ws), "" if len(ws) == 1 else "s", fl(proj))
    elif k == "skirting":
        if room is None:
            _fail("skirting needs room=<name>")
        rname, (rpts, rz, _rh) = finish._room(d, room)
        f = _face(rpts)
        ring = f.cut(f.makeOffset2D(-proj, join=2))
        zz = units.length(z) if z is not None else (rz or 0.0)
        sk = ring.extrude(Vector(0, 0, hh))
        sk.translate(Vector(0, 0, zz))
        for dr in _windows(d, True):
            bb = dr.Shape.BoundBox
            if bb.ZMin <= zz + 50:
                sk = sk.cut(Part.makeBox(bb.XLength + 2, bb.YLength + 2, hh + 10, Vector(bb.XMin - 1, bb.YMin - 1,
                                                                                         zz - 5)))
        shapes.append(sk)
        what = "round %s" % rname
    else:
        ws = _walls(d, walls)
        if k == "coping":
            for w in ws:
                f = _top_face(w)
                cap = f.makeOffset2D(proj, join=2) if proj > 0 else f
                cap = cap.extrude(Vector(0, 0, hh))
                cap.translate(Vector(0, 0, f.BoundBox.ZMax - cap.BoundBox.ZMin))
                shapes.append(cap)
            what = "on %d wall top%s" % (len(ws), "" if len(ws) == 1 else "s")
        else:
            z0 = min(w.Shape.BoundBox.ZMin for w in ws)
            z1 = max(w.Shape.BoundBox.ZMax for w in ws)
            where = SWEEPS[k][2]
            zz = units.length(z) if z is not None else {"top": z1 - hh, "base": z0, "mid": z0 + (z1 - z0) / 2.0}[where]
            outer = _outer_faces(ws, min(max(zz + hh / 2.0, z0 + 1.0), z1 - 1.0))
            if not outer:
                _fail("the walls do not reach height %s" % fl(zz), "give z between %s and %s" % (fl(z0), fl(z1)))
            for f in outer:
                ring = f.makeOffset2D(proj, join=2).cut(f)
                b = ring.extrude(Vector(0, 0, hh))
                b.translate(Vector(0, 0, zz))
                shapes.append(b)
            what = "round %d wall outline%s at %s, %s out" % (len(outer), "" if len(outer) == 1 else "s", fl(zz),
                                                             fl(proj))
    if not shapes:
        _fail("nothing to build")
    solid = shapes[0] if len(shapes) == 1 else Part.makeCompound(shapes)
    ifc = {"chajja": "Shading Device", "skirting": "Covering", "coping": "Covering"}.get(k, "Member")
    with _guard(d):
        s, lbl = _mk(d, solid, name, k.replace("_", " ").capitalize(), ifc, k, mat, (0.85, 0.83, 0.78))
        d.recompute()
        if s.Shape.isNull() or not s.Shape.isValid():
            _fail("the %s came out invalid" % k, "try a smaller projection")
    return {"id": lbl, "summary": "%s %s, %s x %s section, %s; %s" % (
        k.replace("_", " ").capitalize(), what, fl(proj), fl(hh), mat, units.fmt_volume(s.Shape.Volume)),
            "pieces": len(shapes)}


# ------------------------------------------------------------------ cost estimate

COST_ITEMS = [("concrete slab", "Concrete - Slabs"), ("concrete column", "Concrete - Columns"),
              ("concrete beam", "Concrete - Beams"), ("concrete stair", "Concrete - Stairs"),
              ("concrete footing", "Concrete - Footings"), ("concrete roof", "Concrete - Roof"),
              ("masonry", "Walls - masonry"), ("brick", "Bricks/blocks"), ("mortar", "Mortar"),
              ("plaster", "Plaster"), ("flooring", "Flooring - all rooms"), ("floor tile", "Tiles - wet room and kitchen"),
              ("wall tile", "Tiles - wet room walls"), ("paint", "Paint"), ("door", "Doors"), ("window", "Windows"),
              ("glazing", "Curtain wall glazing"), ("railing", "Railings")]
UNIT_ALIAS = {"cum": "m3", "cu.m": "m3", "m3": "m3", "sqm": "m2", "sq.m": "m2", "m2": "m2", "rmt": "m", "m": "m",
              "rm": "m", "no": "nos", "nos": "nos", "each": "nos", "kg": "kg", "sqft": "sqft", "sft": "sqft",
              "cft": "cft", "t": "t", "mt": "t", "tonne": "t", "runs": "runs", "ls": "ls"}


def _key(s):
    return " ".join(w[:-1] if w.endswith("s") and len(w) > 3 else w for w in re.split(r"[\s_]+", str(s).lower().strip()))


def _rate(v, what):
    s = str(v).strip().lower().replace(",", "").replace("rs", "").replace("₹", "").strip()
    amt, _sl, unit = s.partition("/")
    try:
        r = float(amt)
    except ValueError:
        _fail("cannot read the rate for %s: %r" % (what, v), "e.g. concrete:7500/m3 or bricks:9/nos")
    u = UNIT_ALIAS.get(unit.strip(), None) if unit.strip() else None
    if unit.strip() and u is None:
        _fail("unknown unit %r in the rate for %s" % (unit, what), "units: " + ", ".join(sorted(set(UNIT_ALIAS.values()))))
    return r, u


def _convert(rate, ru, qu, what):
    """Rate per ru -> rate per qu (the takeoff's unit)."""
    if ru is None or ru == qu:
        return rate
    k = {("sqft", "m2"): SQFT / 1e6, ("cft", "m3"): 35.3147, ("t", "kg"): 0.001}.get((ru, qu))
    if k is None:
        _fail("%s is measured in %s but its rate is per %s" % (what, qu, ru), "give the rate per %s" % qu)
    return rate * (1.0 / k if ru == "sqft" else k)


@tool("cost_estimate", "Cost estimate from the quantity takeoff (and rebar weight, furniture) priced with YOUR rates "
      "(CPWD DSR / state SOR / quotes): rates='concrete:7500/m3; brick:9/nos; ...' or rates_file; extra lump sums, "
      "contingency, tax; totals, per sq ft; table + spreadsheet + CSV")
def cost_estimate(rates=None, rates_file=None, extra=None, contingency="0%", tax="0%", source=None, currency="Rs",
                  csv_path=None):
    d = _doc()
    R, src = {}, source
    if rates_file is not None:
        p = os.path.expanduser(str(rates_file))
        if not os.path.isfile(p):
            _fail("rates file %s not found" % p, "a CSV (item,rate[,unit]) or JSON {item: 'rate/unit'}")
        if p.lower().endswith(".json"):
            j = _rules_file(p)
            src = src or j.pop("source", None)
            for k, v in j.items():
                R[_key(k)] = _rate(v, k)
        else:
            with open(p, newline="") as fh:
                for row in csv.reader(fh):
                    if len(row) < 2 or not row[0].strip() or row[0].strip().lower() in ("item", "#"):
                        continue
                    try:
                        R[_key(row[0])] = _rate(row[1] + ("/" + row[2] if len(row) > 2 and row[2].strip() else ""),
                                                row[0])
                    except ToolFailed:
                        if row[1].strip().lower() in ("rate",):
                            continue
                        raise
        src = src or os.path.basename(p)
    for k, v in _kv(rates, "rates").items():
        R[_key(k)] = _rate(v, k)
    lumps = [(k, _rate(v, k)[0]) for k, v in _kv(extra, "extra").items()]
    if not R and not lumps:
        _fail("no rates given; none are built in", "take them from CPWD DSR / your state SOR / quotes, e.g. "
              "rates='concrete:7500/m3; brick:9/nos; plaster:350/m2; flooring:1200/m2; paint:180/m2; door:12000/nos; "
              "window:9000/nos; steel:75/kg'")
    cont, tx = _num(contingency, "contingency", 0, 100), _num(tax, "tax", 0, 100)
    from .bimx import takeoff_rows
    try:
        rows, _c, _w, _r = takeoff_rows(d)
    except ToolFailed:
        rows = []
    q = [(r[0], float(r[1]), r[2]) for r in rows]
    lines, used, unpriced = [], set(), []

    def price(item, qty, unit, key):
        rate, ru = R[key]
        rr = _convert(rate, ru, unit, item)
        lines.append([item, "%.2f" % qty, unit, "%.2f" % rr, qty * rr])
        used.add(key)
    member_conc = 0.0
    for item, qty, unit in q:
        hit = next((k for k, pre in COST_ITEMS if item.startswith(pre) and k in R), None)
        if hit:
            price(item, qty, unit, hit)
            if item.startswith("Concrete - ") and "total" not in item:
                member_conc += qty
            continue
        layer = item[len("Wall layer - "):] if item.startswith("Wall layer - ") else None
        if layer and _key(layer) in R:
            price(item, qty, unit, _key(layer))
        elif item == "Concrete - total" and "concrete" in R:
            price("Concrete - remaining members" if member_conc else item, qty - member_conc, unit, "concrete")
        elif item == "Walls - length":
            continue
        elif not item.startswith("Concrete - ") or (item == "Concrete - total" and qty - member_conc > 1e-6):
            unpriced.append(item)
    kg = sum(b["weight"] for b in _bars(d))
    if kg > 0:
        k = "steel" if "steel" in R else ("reinforcement" if "reinforcement" in R else None)
        if k:
            price("Reinforcement steel", kg, "kg", k)
        else:
            unpriced.append("Reinforcement steel %.0f kg" % kg)
    kinds = {}
    for o in d.Objects:
        if o.TypeId == "App::Part" and "AIKind" in o.PropertiesList:
            kinds[o.AIKind] = kinds.get(o.AIKind, 0) + 1
    for kd, n in sorted(kinds.items()):
        k = _key(kd.replace("_", " "))
        if k in R:
            price("Furniture - %s" % kd.replace("_", " "), n, "nos", k)
        elif "furniture" in R:
            price("Furniture - %s" % kd.replace("_", " "), n, "nos", "furniture")
        else:
            unpriced.append("Furniture - %s x%d" % (kd, n))
    for k, amt in lumps:
        lines.append([k, "1", "ls", "%.2f" % amt, amt])
    if not lines:
        _fail("none of the rates matched a quantity in the model", "quantities: %s; rate keys: %s" % (
            ", ".join(r[0] for r in q) or "none", ", ".join(k for k, _p in COST_ITEMS)))
    sub = sum(x[4] for x in lines)
    con = sub * cont / 100.0
    tax_v = (sub + con) * tx / 100.0
    total = sub + con + tax_v
    built = sum(a["built"] for a in _level_areas(d).values()) if (_all_rooms(d) or _walls_any(d)) else 0.0
    out = [[a, b, c, r, "%.0f" % amt] for a, b, c, r, amt in lines]
    out += [["Subtotal", "", "", "", "%.0f" % sub]]
    if cont:
        out.append(["Contingency %.1f%%" % cont, "", "", "", "%.0f" % con])
    if tx:
        out.append(["Tax %.1f%%" % tx, "", "", "", "%.0f" % tax_v])
    out.append(["TOTAL (%s)" % currency, "", "", "", "%.0f" % total])
    notes = ["Rates: %s." % (src or "given in the call")]
    if built:
        notes.append("Built-up %s: %s %.0f per sq ft, %.0f per m2." % (_sq2(built), currency, total / (built / SQFT),
                                                                      total / (built / 1e6)))
    if unpriced:
        notes.append("Not priced (no rate): " + "; ".join(unpriced)[:300])
    headers = ["Item", "Qty", "Unit", "Rate", "Amount"]
    path = csv_path or os.path.join(os.path.dirname(d.FileName) if d.FileName else tempfile.gettempdir(),
                                    "%s_estimate.csv" % d.Name)
    with open(path, "w", newline="") as fh:
        wr = csv.writer(fh)
        wr.writerow(headers)
        wr.writerows(out)
        wr.writerows([[n] for n in notes])
    grp, pages = _table(d, "Cost estimate", headers, out, notes, "Cost estimate")
    sh = _spreadsheet(d, "Cost estimate", headers, out + [[n] for n in notes])
    s = "Estimate %s %.0f (%d priced lines%s%s)" % (currency, total, len(lines),
                                                    ", contingency %.0f%%" % cont if cont else "",
                                                    ", tax %.0f%%" % tx if tx else "")
    if built:
        s += "; %s %.0f per sq ft of %s built-up" % (currency, total / (built / SQFT), _sq2(built))
    if unpriced:
        s += "; not priced: %s" % ", ".join(unpriced[:6])
    return {"id": grp.Label, "summary": s, "total": round(total, 2), "csv": path, "spreadsheet": sh.Label,
            "unpriced": unpriced, "pages": pages}


def _walls_any(d):
    return any(Draft.getType(o) == "Wall" for o in d.Objects)


# ------------------------------------------------------------------ door / window edit

DW_KINDS = {"door": ("door", "Simple door"), "simple": ("door", "Simple door"), "glass_door": ("door", "Glass door"),
            "french": ("door", "Glass door"), "sliding": ("window", "Sliding 2-pane"),
            "sliding4": ("window", "Sliding 4-pane"), "casement": ("window", "Open 2-pane"),
            "casement1": ("window", "Open 1-pane"), "ventilator": ("window", "Open 1-pane"),
            "fixed": ("window", "Fixed"), "sash": ("window", "Sash 2-pane"), "awning": ("window", "Awning")}
VENT = (600.0, 450.0, 2100.0)   # typical toilet ventilator: width, height, sill


def _flip_parts(wp, hinge, swing):
    out = list(wp)
    for i in range(2, len(out), 5):
        new = []
        for p in out[i].split(","):
            m = re.match(r"^Edge(\d+)$", p)
            if m and hinge:   # the opposite side of the same 4-edge panel outline
                n = int(m.group(1))
                b = ((n - 1) // 4) * 4 + 1
                p = "Edge%d" % (b + ((n - b) + 2) % 4)
            m = re.match(r"^Mode(\d+)$", p)
            if m and swing and int(m.group(1)) >= 1:
                n = int(m.group(1))
                p = "Mode%d" % (n + 1 if n % 2 == 1 else n - 1)
            new.append(p)
        out[i] = ",".join(new)
    return out


def _grill(d, win, wl, label):
    segs = _segments(wl)
    c = win.Shape.BoundBox.Center
    i = min(range(len(segs)), key=lambda j: _plan_dist(segs[j], c))
    p0, p1 = segs[i]
    dd = _dir(p0, p1)
    nl = Vector(-dd.y, dd.x, 0)
    w, h = win.Width.Value, win.Height.Value
    off = _along(segs[i], c) - w / 2.0
    t0, t1, _z, _h = _extent(wl, p0, p1, off, w)
    z0 = win.Placement.Base.z
    base = Vector(p0.x, p0.y, 0) + dd * off + nl * ((t0 + t1) / 2.0)
    bars = []
    n = max(2, int(w / 100.0))
    for k in range(1, n):
        q = base + dd * (k * w / n)
        bars.append(Part.makeBox(12, 12, h, Vector(q.x - 6, q.y - 6, z0)))
    for f in (1 / 3.0, 2 / 3.0):
        b = Part.makeBox(w, 6, 40, Vector(0, -3, 0))
        b.rotate(Vector(0, 0, 0), Vector(0, 0, 1), math.degrees(math.atan2(dd.y, dd.x)))
        b.translate(Vector(base.x, base.y, z0 + h * f))
        bars.append(b)
    s, lbl = _mk(d, Part.makeCompound(bars), _free_label(d, label + " grill"), "Grill", "Member", "grill", "MS steel",
                 (0.15, 0.15, 0.17))
    return lbl


@tool("door_window_edit", "Edit an existing door or window: width, height, sill, offset or slide=±distance along "
      "the wall, kind (sliding, french, casement, ventilator, fixed, sash, awning, door, glass_door), flip=hinge|"
      "swing|both, grill=1 adds MS bars (0 removes)")
def door_window_edit(ref, width=None, height=None, sill=None, offset=None, slide=None, kind=None, flip=None,
                     grill=None):
    d = _doc()
    o = _obj(ref)
    if Draft.getType(o) != "Window":
        _fail("%s is not a door or window" % o.Label, "give the label of a door/window (schedule kind=door lists them)")
    if not o.Hosts:
        _fail("%s is not in a wall" % o.Label)
    if all(v is None for v in (width, height, sill, offset, slide, kind, flip, grill)):
        _fail("nothing to change", "give width, height, sill, offset, slide, kind, flip or grill")
    wl = o.Hosts[0]
    segs = _segments(wl)
    c = o.Shape.BoundBox.Center
    i = min(range(len(segs)), key=lambda j: _plan_dist(segs[j], c))
    p0, p1 = segs[i]
    dd = _dir(p0, p1)
    al = [(v.Point - p0).dot(dd) for v in o.Shape.Vertexes]
    w0, h0 = o.Width.Value, o.Height.Value
    off0 = (min(al) + max(al)) / 2.0 - w0 / 2.0
    zw = wl.Shape.BoundBox.ZMin
    s0 = o.Placement.Base.z - zw
    k0 = "door" if getattr(o, "IfcType", "") == "Door" else "window"
    presets = list(Arch.WindowPresets)
    pre0 = presets[o.Preset - 1] if 1 <= getattr(o, "Preset", 0) <= len(presets) else ("Simple door" if k0 == "door"
                                                                                       else "Open 2-pane")
    kd, pre = k0, pre0
    if kind is not None:
        kk = str(kind).strip().lower().replace(" ", "_").replace("-", "_")
        if kk not in DW_KINDS:
            _fail("unknown kind %r" % kind, "kinds: " + ", ".join(DW_KINDS))
        kd, pre = DW_KINDS[kk]
        if kk == "ventilator":
            width = width if width is not None else VENT[0]
            height = height if height is not None else VENT[1]
            sill = sill if sill is not None else VENT[2]
        if kd != k0 and sill is None:
            sill = 0 if kd == "door" else units.default("900mm", "3ft")
    w = units.length(width) if width is not None else w0
    h = units.length(height) if height is not None else h0
    sl = units.length(sill) if sill is not None else s0
    if offset is not None:
        off = units.length(offset)
    else:
        off = off0 - (w - w0) / 2.0 + (units.length(slide) if slide is not None else 0.0)
    fl_ = str(flip).strip().lower() if flip is not None else "none"
    if fl_ not in ("hinge", "swing", "both", "none"):
        _fail("flip must be hinge, swing or both", "hinge = hinges to the other jamb; swing = opens to the other side")
    was = json.loads(o.AIFlip) if "AIFlip" in o.PropertiesList else {"hinge": False, "swing": False}
    fh = was["hinge"] ^ (fl_ in ("hinge", "both"))
    fs = was["swing"] ^ (fl_ in ("swing", "both"))
    lbl = o.Label
    old_grill = [g for g in d.Objects if g.Label.startswith(lbl + " grill") and getattr(g, "AIBimx", "") == "grill"]
    want_grill = _on(grill, "grill") if grill is not None else bool(old_grill)
    with _guard(d):
        for g in old_grill:
            base = getattr(g, "Base", None)
            d.removeObject(g.Name)
            if base is not None and not base.InList:
                d.removeObject(base.Name)
        base = getattr(o, "Base", None)
        d.removeObject(o.Name)
        if base is not None and not base.InList:
            d.removeObject(base.Name)
        d.recompute()
        r = _opening(kd, wl.Label, off, w, h, sl, i, None, pre, lbl)
        new = d.getObjectsByLabel(r["id"])[0]
        if fh or fs:
            new.WindowParts = _flip_parts(list(new.WindowParts), fh, fs)
        new.addProperty("App::PropertyString", "AIFlip", "AI", "hinge/swing flipped by door_window_edit")
        new.AIFlip = json.dumps({"hinge": fh, "swing": fs})
        d.recompute()
        if new.Shape.isNull() or not new.Shape.isValid():
            _fail("%s came out invalid" % lbl, "try another kind or size")
        gl = _grill(d, new, wl, lbl) if want_grill else None
    s = "%s now %s %s x %s, sill %s, at %s on %s segment %d" % (lbl, pre, fl(w), fl(h), fl(sl), fl(off), wl.Label, i)
    if fh or fs:
        s += "; flipped %s" % " + ".join(x for x, f in (("hinge", fh), ("swing", fs)) if f)
    if gl:
        s += "; MS grill %s" % gl
    elif old_grill:
        s += "; grill removed"
    return {"id": lbl, "summary": s, "kind": kd, "preset": pre}


# ------------------------------------------------------------------ footings

def _columns(d, refs):
    if refs in (None, "", "all"):
        cs = [o for o in d.Objects if Draft.getType(o) == "Structure" and getattr(o, "IfcType", "") == "Column"
              and not o.Shape.isNull()]
        if not cs:
            _fail("no columns in the model", "add them with column grid=3x2 ... first")
        return cs
    out = []
    for r in _list(refs):
        o = _obj(r)
        if getattr(o, "IfcType", "") != "Column":
            _fail("%s is not a column" % o.Label)
        out.append(o)
    return out


@tool("footing", "Foundations: isolated footings under columns (size AxB, thickness, depth below ground, PCC bed, "
      "pedestal), combined footing under several columns, or strip footings under walls; plinth beams between "
      "columns; footing marks + schedule")
def footing(columns="all", kind="isolated", size="1.2m x 1.2m", thickness="450mm", depth="1.5m", pcc="100mm",
            walls=None, width=None, plinth_beam=True, beam_size="230x450mm", plinth="450mm", name=None):
    d = _doc()
    k = str(kind).strip().lower()
    if k not in ("isolated", "combined", "strip"):
        _fail("unknown kind %r" % kind, "isolated, combined or strip")
    t, dep, pc = units.length(thickness), units.length(depth), units.length(pcc)
    if t <= 0 or dep <= t or pc < 0:
        _fail("thickness must be above 0 and depth more than the thickness", "e.g. thickness=450mm depth=1.5m")
    gz = _ground_z(d)
    zb = gz - dep
    a, b = _size2(size, "size")
    items = []   # (label, shape, size text, column labels)
    pre = name or "F"
    if k == "strip":
        ws = _walls(d, walls)
        for wl in ws:
            wd = units.length(width) if width is not None else max(600.0, 3 * wl.Width.Value)
            parts = []
            for p0, p1 in _segments(wl):
                u = _dir(p0, p1)
                L = (p1 - p0).Length
                bx = Part.makeBox(L + wd, wd, t, Vector(-wd / 2.0, -wd / 2.0, 0))
                bx.rotate(Vector(0, 0, 0), Vector(0, 0, 1), math.degrees(math.atan2(u.y, u.x)))
                bx.translate(Vector(p0.x, p0.y, zb + pc))
                parts.append(bx)
            sh = parts[0].fuse(parts[1:]).removeSplitter() if len(parts) > 1 else parts[0]
            items.append((wl.Label, sh, "strip %s wide" % fl(wd), wl.Label))
    else:
        cs = _columns(d, columns)
        if k == "combined":
            if len(cs) < 2:
                _fail("a combined footing needs 2+ columns", "columns='C1,C2'")
            xs = [c.Shape.BoundBox.Center.x for c in cs]
            ys = [c.Shape.BoundBox.Center.y for c in cs]
            along_x = (max(xs) - min(xs)) >= (max(ys) - min(ys))
            L = (max(xs) - min(xs) if along_x else max(ys) - min(ys)) + a
            cx, cy = (max(xs) + min(xs)) / 2.0, (max(ys) + min(ys)) / 2.0
            lx, ly = (L, b) if along_x else (b, L)
            items.append(("+".join(c.Label for c in cs), Part.makeBox(lx, ly, t, Vector(cx - lx / 2, cy - ly / 2, zb + pc)),
                          "%s x %s" % (fl(lx), fl(ly)), ",".join(c.Label for c in cs)))
        else:
            for c in cs:
                cc = c.Shape.BoundBox.Center
                items.append((c.Label, Part.makeBox(a, b, t, Vector(cc.x - a / 2, cc.y - b / 2, zb + pc)),
                              "%s x %s" % (fl(a), fl(b)), c.Label))
    made, rows, marks = [], [], {}
    with _guard(d):
        for host, sh, txt, cols in items:
            mk = marks.setdefault((txt, round(t)), "%s%d" % (pre, len(marks) + 1))
            parts = [sh]
            if pc > 0:
                bb = sh.BoundBox
                parts.append(Part.makeBox(bb.XLength + 200, bb.YLength + 200, pc, Vector(bb.XMin - 100, bb.YMin - 100, zb))
                             if k != "strip" else sh.copy().translated(Vector(0, 0, -pc)))
            if k != "strip":
                for cl in cols.split(","):
                    col = _obj(cl)
                    cb = col.Shape.BoundBox
                    top = zb + pc + t
                    if cb.ZMin > top + 1:
                        parts.append(Part.makeBox(cb.XLength, cb.YLength, cb.ZMin - top, Vector(cb.XMin, cb.YMin, top)))
            body = parts[0].fuse(parts[1:]).removeSplitter() if len(parts) > 1 else parts[0]
            s, lbl = _mk(d, body, _free_label(d, "%s-%s" % (mk, host)), "Footing", "Footing", "footing", "RCC",
                         (0.62, 0.6, 0.56))
            b_ = sh.BoundBox
            s.addProperty("App::PropertyString", "AIFootingPad", "AI", "footing pad box (for its rebar)")
            s.AIFootingPad = json.dumps([b_.XMin, b_.YMin, b_.ZMin, b_.XMax, b_.YMax, b_.ZMax])
            made.append(lbl)
            rows.append([mk, txt, fl(t), fl(zb), cols, "%.3f" % (body.Volume / 1e9)])
        beams = []
        if k != "strip" and _on(plinth_beam, "plinth_beam"):
            cs = _columns(d, columns)
            top = "%fmm" % (gz + units.length(plinth))
            from .bimx import beam
            pairs = set()
            for c in cs:
                p = c.Shape.BoundBox.Center
                for ax in (0, 1):
                    cand = [o for o in cs if o is not c and abs((o.Shape.BoundBox.Center - p)[1 - ax]) < 300
                            and (o.Shape.BoundBox.Center - p)[ax] > 1]
                    if cand:
                        q = min(cand, key=lambda o: (o.Shape.BoundBox.Center - p)[ax])
                        pairs.add((c.Label, q.Label))
            for i, (ca, cb) in enumerate(sorted(pairs)):
                pa, pb = _obj(ca).Shape.BoundBox.Center, _obj(cb).Shape.BoundBox.Center
                r = beam.__wrapped__(start="%fmm,%fmm" % (pa.x, pa.y), end="%fmm,%fmm" % (pb.x, pb.y),
                                     size=beam_size, top=top, name=_free_label(d, "PB%d" % (i + 1)))
                beams.append(r["id"])
        d.recompute()
    grp, pages = _table(d, "Footing schedule", ["Mark", "Size", "Thickness", "Bottom", "Under", "Concrete m3"], rows,
                        ["Sizes as modelled; take them from the structural design. PCC bed %s." % fl(pc)],
                        "Footing schedule")
    sh = _spreadsheet(d, "Footing schedule", ["Mark", "Size", "Thickness", "Bottom", "Under", "Concrete m3"], rows)
    vol = sum(float(r[5]) for r in rows)
    s = "%d %s footing%s (%s), bottom at %s (%s below ground), concrete %.3f m3%s" % (
        len(made), k, "" if len(made) == 1 else "s", ", ".join(sorted(set(r[0] + " " + r[1] for r in rows))), fl(zb),
        fl(dep), vol, "; %d plinth beam%s %s" % (len(beams), "" if len(beams) == 1 else "s", ", ".join(beams))
        if beams else "")
    return {"id": made[0], "ids": made, "beams": beams, "summary": s, "schedule": grp.Label, "spreadsheet": sh.Label}


# ------------------------------------------------------------------ rebar in slabs / footings, BBS

BAR_PROPS = (("AIBarMark", "App::PropertyString"), ("AIBarShape", "App::PropertyString"),
             ("AIBarDia", "App::PropertyFloat"), ("AIBarCount", "App::PropertyInteger"),
             ("AIBarLength", "App::PropertyFloat"), ("AIBarHost", "App::PropertyString"))
COVER = {"slab": 20.0, "footing": 50.0, "L": 25.0, "U": 25.0, "bent": 20.0, "helical": 40.0}


def _bar_solids(path, dia):
    r, out = dia / 2.0, []
    for a, b in zip(path, path[1:]):
        v = b - a
        if v.Length > 1e-6:
            out.append(Part.makeCylinder(r, v.Length, a, v))
    for p in path[1:-1]:
        out.append(Part.makeSphere(r, p))
    return out


def _cut_length(path, dia):
    """Centreline length less bend deductions (1d per 45 deg of bend, IS 2502 site practice)."""
    L = sum((b - a).Length for a, b in zip(path, path[1:]))
    ded = 0.0
    for a, b, c in zip(path, path[1:], path[2:]):
        u, v = b - a, c - b
        if u.Length > 1e-6 and v.Length > 1e-6:
            ded += dia * round(math.degrees(u.getAngle(v)) / 45.0)
    return L - ded


def _bars(d):
    out = []
    for o in d.Objects:
        if "AIBarMark" in o.PropertiesList:
            dia, n, cut = o.AIBarDia, o.AIBarCount, o.AIBarLength
            out.append({"member": o.AIBarHost, "mark": o.AIBarMark, "shape": o.AIBarShape, "dia": dia, "count": n,
                        "cut": cut, "label": o.Label})
        elif Draft.getType(o) == "Rebar" and not o.Shape.isNull():
            dia = o.Diameter.Value
            n = int(getattr(o, "Amount", 1) or 1)
            cut = o.Length.Value if hasattr(o, "Length") and o.Length.Value > 0 else (
                o.TotalLength.Value / n if hasattr(o, "TotalLength") else 0.0)
            host = getattr(o, "Host", None)
            out.append({"member": host.Label if host is not None else "-", "mark": getattr(o, "MarkNumber", "") or o.Label,
                        "shape": str(getattr(o, "RebarShape", "") or "straight"), "dia": dia, "count": n, "cut": cut,
                        "label": o.Label})
    for b in out:
        b["total"] = b["count"] * b["cut"]
        b["kgm"] = math.pi / 4.0 * b["dia"] ** 2 * 7850e-6
        b["weight"] = b["total"] / 1000.0 * b["kgm"]
    return out


def _next_bar_mark(d):
    used = {o.AIBarMark for o in d.Objects if "AIBarMark" in o.PropertiesList}
    k = 1
    while "R%d" % k in used:
        k += 1
    return "R%d" % k


def _boxy(o):
    sh = o.Shape
    bb = sh.BoundBox
    return abs(sh.Volume - bb.XLength * bb.YLength * bb.ZLength) <= 0.03 * sh.Volume


@tool("rebar_slab_footing", "Rebar in slabs and footings and shaped bars: kind = slab (bottom mesh, top=1 adds a "
      "top mesh), footing (mesh with bent-up legs), L, U, bent (cranked bars), helical (round column); diameter, "
      "spacing, cover, direction; bars carry shape and cut length for bbs")
def rebar_slab_footing(host, kind="slab", diameter="10mm", spacing="150mm", cover=None, direction="both", top=False,
                       dist_diameter=None, dist_spacing=None, legs=None, bend_at="0.2", mark=None):
    d = _doc()
    o = _obj(host)
    k = {"l": "L", "u": "U"}.get(str(kind).strip().lower(), str(kind).strip().lower())
    if k not in COVER:
        _fail("unknown kind %r" % kind, "slab, footing, L, U, bent or helical")
    sh = getattr(o, "Shape", None)
    if sh is None or sh.isNull() or not sh.Solids:
        _fail("%s is not a solid to reinforce" % o.Label)
    dia, sp = units.length(diameter), units.length(spacing)
    cv = units.length(cover) if cover is not None else COVER[k]
    if dia <= 0 or sp < 2 * dia or cv < 0:
        _fail("diameter must be above 0, spacing at least 2 bar diameters, cover 0 or more")
    bb = sh.BoundBox
    pad = json.loads(o.AIFootingPad) if "AIFootingPad" in o.PropertiesList else None
    if pad:   # a footing with PCC bed and pedestal: reinforce the pad itself
        bb = FreeCAD.BoundBox(*pad)
    sets = []   # (suffix, shape name, dia, [paths])
    if k == "helical":
        R = bb.XLength / 2.0
        if abs(bb.XLength - bb.YLength) > 2 or abs(sh.Volume - math.pi * R * R * bb.ZLength) > 0.05 * sh.Volume:
            _fail("helical bars need a round column", "%s is not a cylinder; use kind=L/U/bent for boxes" % o.Label)
        r = R - cv - dia / 2.0
        if r <= dia:
            _fail("cover %s leaves no room in a %s column" % (fl(cv), fl(2 * R)))
        z0, z1 = bb.ZMin + cv, bb.ZMax - cv
        turns = (z1 - z0) / sp
        n = max(8, int(turns * 24))
        c = bb.Center
        path = [Vector(c.x + r * math.cos(2 * math.pi * turns * i / n), c.y + r * math.sin(2 * math.pi * turns * i / n),
                       z0 + (z1 - z0) * i / n) for i in range(n + 1)]
        sets.append(("helix", "helical", dia, [path], turns * math.hypot(2 * math.pi * r, sp)))
    else:
        if not pad and not _boxy(o):
            _fail("%s is not an axis-aligned box" % o.Label, "slab/footing/L/U/bent bars need a box-shaped host "
                                                            "(unrotated slab, footing or beam)")
        x0, x1, y0, y1 = bb.XMin + cv, bb.XMax - cv, bb.YMin + cv, bb.YMax - cv
        zb, zt = bb.ZMin + cv + dia / 2.0, bb.ZMax - cv - dia / 2.0
        if x1 - x0 < 4 * dia or y1 - y0 < 4 * dia or zt <= zb:
            _fail("cover %s is too big for %s" % (fl(cv), o.Label))
        d2 = units.length(dist_diameter) if dist_diameter is not None else dia
        s2 = units.length(dist_spacing) if dist_spacing is not None else sp
        leg = units.length(legs) if legs is not None else (zt - zb)
        long_x = bb.XLength >= bb.YLength

        def run(ax, z, dd, ss, form, every=1):
            """Bars along axis ax ('x'/'y') at height z, spaced across the other axis."""
            a0, a1 = (x0, x1) if ax == "x" else (y0, y1)
            b0, b1 = (y0 + dd / 2, y1 - dd / 2) if ax == "x" else (x0 + dd / 2, x1 - dd / 2)
            cnt = int(math.floor((b1 - b0) / ss + 1e-6)) + 1
            paths = []
            for i in range(0, cnt, every):
                b = b0 + i * (b1 - b0) / max(cnt - 1, 1) if cnt > 1 else (b0 + b1) / 2

                def P(a, zz):
                    return Vector(a, b, zz) if ax == "x" else Vector(b, a, zz)
                if form == "straight":
                    paths.append([P(a0, z), P(a1, z)])
                elif form == "U":
                    paths.append([P(a0, z + leg), P(a0, z), P(a1, z), P(a1, z + leg)])
                elif form == "L":
                    paths.append([P(a0, z), P(a1, z), P(a1, z + leg)])
                else:
                    L = a1 - a0
                    fa = _num(bend_at, "bend_at", 0.05, 0.45)
                    hh = zt - zb
                    pa, pb = a0 + L * fa, a1 - L * fa
                    if pb - pa < 2 * hh:
                        _fail("the slab is too short to crank bars at %s" % bend_at, "use bend_at=0.15")
                    paths.append([P(a0, zt), P(pa, zt), P(pa + hh, zb), P(pb - hh, zb), P(pb, zt), P(a1, zt)])
            return paths
        main = "x" if long_x else "y"
        other = "y" if main == "x" else "x"
        dr = str(direction).strip().lower()
        if dr not in ("both", "x", "y"):
            _fail("direction must be both, x or y")
        if k in ("slab", "footing"):
            form = "U" if k == "footing" else "straight"
            dirs = [main, other] if dr == "both" else [dr]
            for j, ax in enumerate(dirs):
                dd, ss = (dia, sp) if j == 0 else (d2, s2)
                z = zb + (0 if j == 0 else dia / 2 + dd / 2)
                sets.append(("bottom %s" % ax, form, dd, run(ax, z, dd, ss, form), None))
                if _on(top, "top") and k == "slab":
                    zz = zt - (0 if j == 0 else dia / 2 + dd / 2)
                    sets.append(("top %s" % ax, form, dd, run(ax, zz, dd, ss, form), None))
        else:
            ax = main if dr == "both" else dr
            every = 2 if k == "bent" else 1
            sets.append(("%s bars" % k, k if k != "bent" else "cranked", dia, run(ax, zb, dia, sp, k, every), None))
    made, total_kg = [], 0.0
    base = mark or _next_bar_mark(d)
    with _guard(d):
        for j, (suf, form, dd, paths, cut_override) in enumerate(sets):
            if not paths:
                continue
            solids = [s for p in paths for s in _bar_solids(p, dd)]
            b = d.addObject("Part::Feature", "Bars")
            b.Shape = Part.makeCompound(solids)
            b.Label = _free_label(d, "%s %s %s" % (o.Label, k, suf))
            for prop, typ in BAR_PROPS:
                b.addProperty(typ, prop, "AI", "bar bending schedule data")
            b.AIBarMark = base if len(sets) == 1 else "%s%s" % (base, "abcdefgh"[j])
            b.AIBarShape, b.AIBarDia, b.AIBarCount = form, dd, len(paths)
            b.AIBarLength = cut_override if cut_override else _cut_length(paths[0], dd)
            b.AIBarHost = o.Label
            _tag(b, "rebar", "Fe500 steel", (0.55, 0.25, 0.2))
            made.append(b)
            total_kg += len(paths) * b.AIBarLength / 1000.0 * math.pi / 4 * dd * dd * 7850e-6
        if not made:
            _fail("no bars fit", "reduce spacing or cover")
        d.recompute()
    return {"id": made[0].Label, "ids": [m.Label for m in made], "summary": "%s bars in %s: %s; %.1f kg" % (
        k, o.Label, "; ".join("%s %s %d x %s dia @ cut %s" % (m.AIBarMark, m.AIBarShape, m.AIBarCount, fl(m.AIBarDia),
                                                             fl(m.AIBarLength)) for m in made), total_kg),
            "weight_kg": round(total_kg, 1)}


@tool("bbs", "Bar bending schedule: every bar set's member, mark, shape, diameter, count, cut length, total length "
      "and weight (kg = d2/162 per m at 7850 kg/m3), totals per diameter; table + spreadsheet + CSV")
def bbs(refs=None, csv_path=None, density="7850"):
    d = _doc()
    bars = _bars(d)
    if refs:
        want = {x.lower() for x in _list(refs)}
        bars = [b for b in bars if b["member"].lower() in want or b["label"].lower() in want or
                b["mark"].lower() in want]
    if not bars:
        _fail("no bars to schedule", "add bars with rebar (columns/beams) or rebar_slab_footing (slabs/footings)")
    rho = _num(density, "density", 1000, 20000)
    k = rho / 7850.0
    headers = ["Member", "Mark", "Shape", "Dia mm", "No.", "Cut length m", "Total m", "kg/m", "Weight kg"]
    rows, per = [], {}
    for b in sorted(bars, key=lambda x: (x["member"], x["mark"])):
        w = b["weight"] * k
        rows.append([b["member"], b["mark"], b["shape"], "%g" % b["dia"], "%d" % b["count"], "%.3f" % (b["cut"] / 1000),
                     "%.2f" % (b["total"] / 1000), "%.3f" % (b["kgm"] * k), "%.2f" % w])
        per[b["dia"]] = per.get(b["dia"], 0.0) + w
    tot = sum(per.values())
    notes = ["%g mm: %.1f kg" % (dd, w) for dd, w in sorted(per.items())] + [
        "Total steel %.1f kg; cut length = centreline less bend deductions (45deg 1d, 90deg 2d, 135deg 3d)." % tot]
    path = csv_path or os.path.join(os.path.dirname(d.FileName) if d.FileName else tempfile.gettempdir(),
                                    "%s_bbs.csv" % d.Name)
    with open(path, "w", newline="") as fh:
        wr = csv.writer(fh)
        wr.writerow(headers)
        wr.writerows(rows)
    grp, pages = _table(d, "Bar bending schedule", headers, rows, notes, "Bar bending schedule")
    sh = _spreadsheet(d, "Bar bending schedule", headers, rows)
    return {"id": grp.Label, "summary": "BBS: %d bar set%s, %s; total %.1f kg; CSV %s" % (
        len(rows), "" if len(rows) == 1 else "s", ", ".join("%g mm %.1f kg" % kv for kv in sorted(per.items())), tot,
        path), "total_kg": round(tot, 2), "csv": path, "spreadsheet": sh.Label, "pages": pages}


# ------------------------------------------------------------------ ramp

RAMP_SRC = {"accessible": "Harmonised Guidelines for Universal Accessibility in India 2021 / NBC 2016 Part 3 Annex B "
                          "(commonly cited: 1:12 max, landing every 9 m run, 1.2 m clear width; check your edition)",
            "car": "typical bylaw value for straight car ramps (many cities ask 1:8 to 1:10; check your bylaw)"}
RAMP = {"accessible": {"slope": "1:12", "width": 1200.0, "max_run": 9000.0, "landing": 1500.0},
        "car": {"slope": "1:8", "width": 3500.0, "max_run": None, "landing": 0.0}}


@tool("ramp", "Ramp from start toward direction rising rise (or to a level): kind=accessible (1:12, landings every "
      "9 m, handrails both sides) or car (1:8 to stilt/basement, kerbs); slope, width, max_run, landing override")
def ramp(start, rise=None, direction="+x", kind="accessible", slope=None, width=None, max_run=None, landing=None,
         down=False, level=None, railing=True, name=None):
    d = _doc()
    k = str(kind).strip().lower()
    if k not in RAMP:
        _fail("unknown kind %r" % kind, "accessible or car")
    df = RAMP[k]
    lv, lz, lh = _level(level)
    if rise is None and lh is None:
        _fail("give rise= (height to climb) or level=", "e.g. rise=450mm for a plinth")
    h = units.length(rise) if rise is not None else lh
    g = _ratio(slope or df["slope"], "slope")
    if h <= 0 or not 0 < g <= 0.5:
        _fail("rise must be above 0 and slope between 0 and 1:2")
    w = units.length(width) if width is not None else df["width"]
    mr = units.length(max_run) if max_run is not None else df["max_run"]
    ld = units.length(landing) if landing is not None else df["landing"]
    run = h / g
    n = 1 if not mr else max(1, int(math.ceil(run / mr - 1e-9)))
    seg = run / n
    p = units.point(start)
    z0 = lz if lz is not None else p.z
    from .bim import _direction
    ang = _direction(direction)
    up = not _on(down, "down")
    prof, s, z = [Vector(0, 0, 0)], 0.0, 0.0
    for i in range(n):
        s += seg
        z += seg * g
        prof.append(Vector(s, 0, z))
        if i < n - 1 and ld > 0:
            s += ld
            prof.append(Vector(s, 0, z))
    total = s
    if not up:
        prof = [Vector(total - q.x, 0, q.z) for q in reversed(prof)]
    base = -150.0
    poly = [Vector(prof[0].x, 0, base)] + prof + [Vector(prof[-1].x, 0, base), Vector(prof[0].x, 0, base)]
    body = Part.Face(Part.makePolygon([Vector(q.x, -w / 2.0, q.z) for q in poly])).extrude(Vector(0, w, 0))
    extra = []
    if _on(railing, "railing"):
        for side in (-1, 1):
            yy = side * (w / 2.0 + (20 if k == "accessible" else 75))
            if k == "accessible":
                band = [Vector(q.x, 0, q.z + 900) for q in prof] + [Vector(q.x, 0, q.z + 940) for q in reversed(prof)]
                rail = Part.Face(Part.makePolygon([Vector(q.x, yy - 20, q.z) for q in band] +
                                                  [Vector(band[0].x, yy - 20, band[0].z)])).extrude(Vector(0, 40, 0))
                extra.append(rail)
                m = int(total / 1500) + 1
                for j in range(m + 1):
                    x = min(total, j * total / m)
                    zz = next((a.z + (b.z - a.z) * (x - a.x) / (b.x - a.x) for a, b in zip(prof, prof[1:])
                               if a.x - 1e-6 <= x <= b.x + 1e-6 and b.x > a.x), prof[-1].z)
                    extra.append(Part.makeBox(40, 40, 920, Vector(x - 20 if 0 < x < total else (0 if x == 0 else x - 40),
                                                                  yy - 20, zz)))
            else:
                kerb = Part.Face(Part.makePolygon([Vector(q.x, yy - 75, q.z) for q in poly])).extrude(Vector(0, 150, 0))
                kerb = kerb.cut(body)
                extra.append(kerb)
    shapes = [body] + extra
    pl = FreeCAD.Placement(Vector(p.x, p.y, z0), FreeCAD.Rotation(Vector(0, 0, 1), math.degrees(ang)))
    shp = Part.makeCompound(shapes) if len(shapes) > 1 else body
    shp = shp.transformGeometry(pl.toMatrix())
    with _guard(d):
        s_, lbl = _mk(d, shp, name, "Ramp", "Ramp", "ramp", "concrete" if k == "car" else "kota stone",
                      (0.7, 0.68, 0.64), lv)
        d.recompute()
        if s_.Shape.isNull() or not s_.Shape.isValid():
            _fail("the ramp came out invalid", "try another slope or width")
    warn = []
    if slope is not None and g > _ratio(df["slope"], "slope") + 1e-9:
        warn.append("steeper than %s (%s)" % (df["slope"], RAMP_SRC[k]))
    if width is not None and w < df["width"] - 1:
        warn.append("narrower than %s" % fl(df["width"]))
    res = {"id": lbl, "summary": "%s ramp rising %s at 1:%.1f: %d flight%s of %s%s, total length %s, %s wide%s" % (
        k.capitalize(), fl(h), 1.0 / g, n, "" if n == 1 else "s", fl(seg),
        " with %s landings" % fl(ld) if n > 1 and ld else "", fl(total), fl(w),
        ", handrails both sides at 900 mm" if k == "accessible" and _on(railing, "railing") else
        (", kerbs both sides" if _on(railing, "railing") else "")), "length": fl(total), "source": RAMP_SRC[k]}
    if warn:
        res["summary"] += "; CHECK: " + "; ".join(warn)
        res["warnings"] = warn
    return res


# ------------------------------------------------------------------ lift

@tool("lift", "Lift: shaft walls from pit to overrun, void through every slab it crosses, landing door on each level, "
      "car at the bottom, machine room or overrun on the terrace, lobby outline; car size, shaft size, pit, overrun")
def lift(at, car="1100x1400mm", shaft=None, wall="200mm", pit="1.5m", overrun="4.2m", machine_room=False,
         door_side="south", door_width="900mm", lobby="1.8m", name=None):
    call = dict(at=at, car=car, shaft=shaft, wall=wall, pit=pit, overrun=overrun, machine_room=machine_room,
                door_side=door_side, door_width=door_width, lobby=lobby, name=name)
    d = _doc()
    before = {o.Name for o in d.Objects}
    c = units.point(at)
    cw, cd = _size2(car, "car")
    sw, sd = _size2(shaft, "shaft") if shaft is not None else (cw + 800.0, cd + 600.0)
    t = units.length(wall)
    if sw < cw + 300 or sd < cd + 300:
        _fail("shaft %s x %s is too tight for a %s x %s car" % (fl(sw), fl(sd), fl(cw), fl(cd)),
              "give at least 300 mm more each way; take the maker's GA drawing")
    lvls = _levels(d)
    slabs = [o for o in d.Objects if Draft.getType(o) == "Structure" and getattr(o, "IfcType", "") in ("Slab", "Roof")
             and not o.Shape.isNull()]
    if not lvls and not slabs:
        _fail("no levels or slabs for the lift to serve", "add levels (level) and slabs first")
    zb = min([lv.Placement.Base.z for lv in lvls] or [min(s.Shape.BoundBox.ZMin for s in slabs)])
    ztop = max([lv.Placement.Base.z + lv.Height.Value for lv in lvls] or [max(s.Shape.BoundBox.ZMax for s in slabs)])
    pd, ov = units.length(pit), units.length(overrun)
    fp = Part.makePlane(sw, sd, Vector(c.x - sw / 2, c.y - sd / 2, 0))
    hit = []
    for s in slabs:
        b = s.Shape.BoundBox
        prism = fp.extrude(Vector(0, 0, b.ZLength + 20)).translated(Vector(0, 0, b.ZMin - 10))
        if s.Shape.common(prism).Volume > 1.0:
            hit.append(s)
    sides = {"south": 0, "east": 1, "north": 2, "west": 3}
    ds = str(door_side).strip().lower()
    if ds not in sides:
        _fail("door_side must be north/south/east/west")
    base = Vector(c.x - sw / 2 - t / 2, c.y - sd / 2 - t / 2, 0)
    ring = [base, base + Vector(sw + t, 0, 0), base + Vector(sw + t, sd + t, 0), base + Vector(0, sd + t, 0)]
    made = []
    with _guard(d):
        from .bimx import opening
        for s in hit:
            opening.__wrapped__(host=s.Label, kind="shaft", at="%fmm,%fmm" % (c.x, c.y), width="%fmm" % sw,
                                depth="%fmm" % sd)
        hgt = (ztop + ov) - (zb - pd)
        lbl = _free_label(d, name or "Lift")
        r = _make_wall(ring, t, hgt, "center", True, None, zb - pd, lbl + " shaft")
        shaft_w = d.getObjectsByLabel(r["id"])[0]
        _tag(shaft_w, "lift shaft", "RCC")
        made.append(r["id"])
        seg = sides[ds]
        L = (ring[(seg + 1) % 4] - ring[seg]).Length
        dw = units.length(door_width)
        for z in sorted({lv.Placement.Base.z for lv in lvls} or {zb}):
            _opening("door", shaft_w.Label, L / 2 - dw / 2, dw, 2100.0, z - (zb - pd), seg, None, "Simple door",
                     _free_label(d, "%s door %s" % (lbl, fl(z))))
        car_s = Part.makeBox(cw, cd, 2300.0, Vector(c.x - cw / 2, c.y - cd / 2, zb))
        car_s = car_s.cut(Part.makeBox(cw - 60, cd - 60, 2240.0, Vector(c.x - cw / 2 + 30, c.y - cd / 2 + 30, zb + 30)))
        co, cl = _mk(d, car_s, lbl + " car", "Lift car", "Transport Element", "lift", "steel", (0.75, 0.76, 0.78))
        made.append(cl)
        if _on(machine_room, "machine_room"):
            mr = Part.makeBox(sw + 2 * t + 1000, sd + 2 * t + 1000, 2600.0,
                              Vector(c.x - sw / 2 - t - 500, c.y - sd / 2 - t - 500, ztop + ov))
            mo, ml = _mk(d, mr, lbl + " machine room", "Machine room", "Building Element Proxy", "lift machine room",
                         "brick masonry", (0.85, 0.82, 0.76))
            made.append(ml)
        n_lob = 0
        lb = units.length(lobby)
        if lb > 0:
            nv = {"south": Vector(0, -1, 0), "north": Vector(0, 1, 0), "east": Vector(1, 0, 0), "west": Vector(-1, 0, 0)}[ds]
            half = Vector(abs(nv.y), abs(nv.x), 0) * ((sw if nv.y else sd) / 2 + t)
            edge = c + nv * ((sd if nv.y else sw) / 2 + t)
            for z in sorted({lv.Placement.Base.z for lv in lvls}):
                q = [edge - half, edge + half, edge + half + nv * lb, edge - half + nv * lb]
                wv = Draft.make_wire([Vector(v.x, v.y, z + 5) for v in q], closed=True, face=False)
                wv.Label = _free_label(d, "%s lobby %s" % (lbl, fl(z)))
                from .sheetpage import paint
                paint(wv, line=(0.1, 0.4, 0.7), width=1.5, dashed=True)
                n_lob += 1
        d.recompute()
        from .bimx import remember   # lift_edit rebuilds the whole lift (voids included) from this
        remember(shaft_w, call, [o.Name for o in d.Objects if o.Name not in before])
    return {"id": made[0], "ids": made, "summary": "Lift %s: car %s x %s, shaft %s x %s inside %s walls, from pit %s "
            "below to %s above the top floor (%s), void through %s; %d landing door%s %s wide%s" % (
                lbl, fl(cw), fl(cd), fl(sw), fl(sd), fl(t), fl(pd), fl(ov),
                "machine room on top" if _on(machine_room, "machine_room") else "machine-room-less overrun",
                ", ".join(s.Label for s in hit) or "no slab", len(lvls) or 1, "" if (len(lvls) or 1) == 1 else "s",
                fl(dw), "; lobby %s deep marked on %d level%s" % (fl(lb), n_lob, "" if n_lob == 1 else "s")
                if n_lob else "")}


# ------------------------------------------------------------------ water tanks

TANK_SRC = "135 L/person/day: IS 1172:1993 and NBC 2016 Part 9 (domestic, full flushing); sizing defaults below are " \
           "assumptions to change"


def _hollow(L, B, H, wall, lid=True):
    outer = Part.makeBox(L, B, H)
    inner = Part.makeBox(L - 2 * wall, B - 2 * wall, H - (wall if lid else 0) - wall, Vector(wall, wall, wall))
    s = outer.cut(inner)
    if lid:
        s = s.cut(Part.makeBox(600, 600, wall + 2, Vector(wall + 100, wall + 100, H - wall - 1)))
    return s


@tool("water_tank", "Water tanks sized by occupants: kind = overhead (on the roof), sump (underground), septic "
      "(two chambers) or rwh (rainwater-harvesting pit, needs rainfall); occupants, lpcd, days or capacity; at; "
      "connect=1 pipes sump to overhead")
def water_tank(kind, occupants=None, capacity=None, lpcd=135, days=None, at=None, depth=None, rainfall=None,
               roof_area=None, runoff=0.8, desludge_years=2, sludge_lpy=30, connect=False, name=None):
    d = _doc()
    k = str(kind).strip().lower().replace(" ", "_")
    if k not in ("overhead", "sump", "septic", "rwh"):
        _fail("unknown kind %r" % kind, "overhead, sump, septic or rwh")
    q = _num(lpcd, "lpcd", 10, 1000)
    notes = []
    if capacity is not None:
        V = _num(str(capacity).lower().replace("l", "").replace("litres", ""), "capacity", 100) / 1000.0
        notes.append("capacity given")
    elif k == "rwh":
        if rainfall is None:
            _fail("rwh needs the design rainfall", "rainfall=50mm (a heavy one-hour storm for your town, from local "
                                                   "data); roof_area defaults to the building footprint")
        if roof_area is not None:
            A = _num(str(roof_area).lower().replace("m2", ""), "roof_area", 1)
        else:
            la = _level_areas(d)
            if not la:
                _fail("no building to take the roof area from", "give roof_area=120 (m2)")
            A = max(a["built"] for a in la.values()) / 1e6
        V = A * units.length(rainfall) / 1000.0 * _num(runoff, "runoff", 0.1, 1)
        notes.append("%.0f m2 roof x %s rain x %.2f runoff" % (A, fl(units.length(rainfall)), float(runoff)))
    else:
        if occupants is None:
            _fail("give occupants (people) or capacity (litres)", "e.g. occupants=5")
        n = _num(occupants, "occupants", 1, 5000)
        if k == "septic":
            V = (n * q * 0.8 + n * _num(sludge_lpy, "sludge_lpy", 1) * _num(desludge_years, "desludge_years", 0.5)) / 1000.0
            notes.append("1 day of sewage (80%% of %g L) + %g L/person/yr sludge x %g yr (simplified; IS 2470-1 tables "
                         "govern)" % (q, float(sludge_lpy), float(desludge_years)))
        else:
            dd = _num(days, "days", 0.1, 10) if days is not None else (1.0 if k == "overhead" else 1.5)
            V = n * q * dd / 1000.0
            notes.append("%g people x %g L x %g day(s)" % (n, q, dd))
    if V <= 0:
        _fail("capacity works out to 0")
    wall = 150.0
    if k == "rwh":
        hw = units.length(depth) if depth is not None else 2000.0
        r = math.sqrt(V * 1e9 / (math.pi * hw))
        L = B = 2 * r + 2 * wall
        H = hw + 300
    else:
        hw = units.length(depth) if depth is not None else (1200.0 if k == "overhead" else 1500.0)
        area = V * 1e9 / hw
        if k == "septic":
            B = math.sqrt(area / 2.5)
            L = 2.5 * B
        else:
            L = B = math.sqrt(area)
        L, B, H = L + 2 * wall, B + 2 * wall, hw + 300 + wall
    if at is not None:
        c = units.point(at)
    elif k == "overhead":
        bs = [o for o in _buildings(d) if getattr(o, "IfcType", "") in ("Slab", "Roof") or Draft.getType(o) == "Roof"]
        if not bs:
            _fail("no roof or slab to put the overhead tank on", "give at='x,y,z' or build the roof slab first")
        bb = FreeCAD.BoundBox()
        for o in bs:
            bb.add(o.Shape.BoundBox)
        c = Vector(bb.XMin + L / 2 + 300, bb.YMin + B / 2 + 300, bb.ZMax)
        notes.append("placed on the SW corner of the roof")
    else:
        _fail("give at='x,y' for the %s" % k, "e.g. at=2m,1.5m (outside the building, in the setback)")
    gz = _ground_z(d, c)
    with _guard(d):
        if k == "rwh":
            sh = Part.makeCylinder(L / 2, H).cut(Part.makeCylinder(L / 2 - wall, H - wall, Vector(0, 0, wall)))
            sh.translate(Vector(c.x, c.y, gz - H))
        else:
            sh = _hollow(L, B, H, wall)
            if k == "septic":
                sh = sh.fuse(Part.makeBox(100, B - 2 * wall, H - 2 * wall - 300,
                                          Vector(wall + (L - 2 * wall) * 2 / 3.0, wall, wall))).removeSplitter()
            zb = c.z if k == "overhead" else gz - H
            if k == "overhead" and at is not None and len(str(at).split(",")) == 2:
                bs = [o for o in _buildings(d) if Draft.getType(o) in ("Roof", "Structure")]
                zb = max([o.Shape.BoundBox.ZMax for o in bs if o.Shape.BoundBox.XMin <= c.x <= o.Shape.BoundBox.XMax
                          and o.Shape.BoundBox.YMin <= c.y <= o.Shape.BoundBox.YMax] or [gz])
            sh.translate(Vector(c.x - L / 2, c.y - B / 2, zb))
        kind_tag = {"overhead": "overhead tank", "sump": "sump", "septic": "septic tank", "rwh": "rwh pit"}[k]
        o, lbl = _mk(d, sh, name, kind_tag.title(), "Tank", kind_tag, "RCC" if k != "rwh" else "brick masonry",
                     (0.7, 0.72, 0.75))
        pipe = None
        d.recompute()
        if _on(connect, "connect"):
            other = next((x for x in d.Objects if getattr(x, "AIBimx", "") == ("sump" if k == "overhead" else
                                                                              "overhead tank") and x is not o), None)
            if other is None or k not in ("overhead", "sump"):
                _fail("connect joins a sump and an overhead tank", "make both, then connect=1 on the second")
            a_, b_ = (o, other) if k == "sump" else (other, o)
            pa, pb = a_.Shape.BoundBox, b_.Shape.BoundBox
            p0 = Vector(pa.Center.x, pa.Center.y, pa.ZMin + 200)
            p3 = Vector(pb.Center.x, pb.Center.y, pb.ZMax - 100)
            path = [p0, Vector(p0.x, p0.y, gz + 300), Vector(p3.x, p0.y, gz + 300), Vector(p3.x, p3.y, gz + 300),
                    Vector(p3.x, p3.y, p3.z)]
            path = [v for i, v in enumerate(path) if i == 0 or (v - path[i - 1]).Length > 1]
            po, pipe = _mk(d, Part.makeCompound(_bar_solids(path, 40.0)), _free_label(d, "Pumping main"), "Pipe",
                           "Pipe Segment", "pipe", "CPVC 40 mm", (0.9, 0.9, 0.9))
        d.recompute()
    return {"id": lbl, "summary": "%s %s: %.0f litres (%s), %s x %s x %s outside, %s%s" % (
        kind_tag.capitalize(), lbl, V * 1000, "; ".join(notes), fl(L), fl(B), fl(H),
        "top at %s" % fl(o.Shape.BoundBox.ZMax), "; pumping main %s" % pipe if pipe else ""),
            "litres": round(V * 1000), "source": TANK_SRC}


# ------------------------------------------------------------------ facade elements

FACADE = ("fins", "louvres", "jaali", "cladding", "pergola")


def _face_line(d, wall, segment, points, side):
    """(a, b, outward normal, base z, top z) of the facade line."""
    if wall is not None:
        wl = _obj(wall)
        if Draft.getType(wl) != "Wall":
            _fail("%s is not a wall" % wl.Label)
        segs = _segments(wl)
        i = int(segment) if segment is not None else 0
        if not 0 <= i < len(segs):
            _fail("segment %d does not exist" % i, "0..%d" % (len(segs) - 1))
        p0, p1 = segs[i]
        u = _dir(p0, p1)
        nl = Vector(-u.y, u.x, 0)
        t0, t1, zm, hg = _extent(wl, p0, p1, 0.0, (p1 - p0).Length)
        cc = _centre(d)
        mid = (p0 + p1) * 0.5
        sgn = 1.0 if (Vector(mid.x, mid.y, 0) - cc).dot(nl) >= 0 else -1.0
        if side is not None and str(side).lower() in ("inside", "in"):
            sgn = -sgn
        off = t1 if sgn > 0 else t0
        a = Vector(p0.x, p0.y, 0) + nl * off
        b = Vector(p1.x, p1.y, 0) + nl * off
        return a, b, nl * sgn, zm, zm + hg
    if points is None:
        _fail("give wall= (+ segment) or points='x,y; x,y' along the face")
    pts = _points(points)
    a, b = Vector(pts[0].x, pts[0].y, 0), Vector(pts[-1].x, pts[-1].y, 0)
    u = _dir(a, b)
    n = Vector(u.y, -u.x, 0)
    if side is not None and str(side).lower() == "left":
        n = n * -1
    return a, b, n, 0.0, None


@tool("facade_element", "Facade elements on a wall face (wall + segment, outside by default) or along points: kind = "
      "fins (vertical), louvres (horizontal slats), jaali (screen grid), cladding (panels with joints), pergola "
      "(posts, beams, rafters over outline); spacing, size, depth, height, z")
def facade_element(kind, wall=None, segment=None, points=None, outline=None, side=None, spacing=None, size=None,
                   depth=None, height=None, z=None, gap="0", material=None, name=None):
    d = _doc()
    k = str(kind).strip().lower().replace("louvers", "louvres").replace("louver", "louvres").replace("louvre", "louvres")
    k = {"fin": "fins", "louvress": "louvres", "screen": "jaali", "jali": "jaali", "panels": "cladding"}.get(k, k)
    if k not in FACADE:
        _fail("unknown kind %r" % kind, "kinds: " + ", ".join(FACADE))
    shapes = []
    if k == "pergola":
        if outline is None:
            _fail("pergola needs outline='x,y; x,y; x,y; x,y' (its plan rectangle)")
        pts = _points(outline)
        bb = _face(pts).BoundBox
        hh = units.length(height) if height is not None else 2700.0
        zz = units.length(z) if z is not None else _ground_z(d)
        sp = units.length(spacing) if spacing is not None else 450.0
        bw, bd = _size2(size or "75x200mm", "size")
        post = 150.0
        for x in (bb.XMin, bb.XMax - post):
            for y in (bb.YMin, bb.YMax - post):
                shapes.append(Part.makeBox(post, post, hh, Vector(x, y, zz)))
        for y in (bb.YMin, bb.YMax - bw):
            shapes.append(Part.makeBox(bb.XLength + 300, bw, bd, Vector(bb.XMin - 150, y, zz + hh)))
        n = max(2, int(bb.XLength / sp) + 1)
        for i in range(n):
            x = bb.XMin + i * (bb.XLength - bw) / (n - 1)
            shapes.append(Part.makeBox(bw, bb.YLength + 300, bd * 0.75, Vector(x, bb.YMin - 150, zz + hh + bd)))
        what = "pergola %s x %s, %d rafters @ %s, %s high" % (fl(bb.XLength), fl(bb.YLength), n, fl(sp), fl(hh))
        mat = material or "teak wood"
    else:
        a, b, n, zm, ztop = _face_line(d, wall, segment, points, side)
        L = (b - a).Length
        u = _dir(a, b)
        z0 = units.length(z) if z is not None else zm
        hh = units.length(height) if height is not None else ((ztop - z0) if ztop is not None else 3000.0)
        g = units.length(gap)
        if L < 100 or hh <= 0:
            _fail("the face is too small (%s x %s)" % (fl(L), fl(hh)))
        defaults = {"fins": ("50x300mm", 600.0, 0.0), "louvres": ("25x150mm", 200.0, 100.0),
                    "jaali": ("40x40mm", 150.0, 50.0), "cladding": ("600x1200mm", 0.0, 25.0)}
        sz, sp0, dp0 = defaults[k]
        t1, t2 = _size2(size or sz, "size")
        sp = units.length(spacing) if spacing is not None else sp0
        dp = units.length(depth) if depth is not None else (dp0 or t2)

        flip = (u.x * n.y - n.x * u.y) < 0

        def put(s_, along, out, zz):
            nn = n * -1 if flip else n
            if flip:   # keep the matrix a pure rotation: mirror the box's local depth instead
                s_ = s_.translated(Vector(0, -s_.BoundBox.YLength, 0))
            m = FreeCAD.Matrix()
            m.A11, m.A21, m.A12, m.A22 = u.x, u.y, nn.x, nn.y
            s2 = s_.transformGeometry(m)
            s2.translate(a + u * along + n * out + Vector(0, 0, zz))
            return s2
        if k == "fins":
            cnt = max(2, int(L / sp) + 1)
            for i in range(cnt):
                x = min(L - t1, i * (L - t1) / (cnt - 1))
                shapes.append(put(Part.makeBox(t1, t2, hh), x, g, z0))
            what = "%d fins %s x %s, %s high @ %s" % (cnt, fl(t1), fl(t2), fl(hh), fl(sp))
        elif k == "louvres":
            cnt = max(2, int(hh / sp) + 1)
            for i in range(cnt):
                shapes.append(put(Part.makeBox(L, t2, t1), 0.0, g, z0 + i * (hh - t1) / (cnt - 1)))
            for x in (0.0, L - 50.0):
                shapes.append(put(Part.makeBox(50, t2, hh), x, g, z0))
            what = "%d louvres %s deep x %s, %s long @ %s" % (cnt, fl(t2), fl(t1), fl(L), fl(sp))
        elif k == "jaali":
            th = dp
            nx, nz = max(2, int(L / sp)), max(2, int(hh / sp))
            for i in range(nx + 1):
                shapes.append(put(Part.makeBox(t1, th, hh), i * (L - t1) / nx, g, z0))
            for j in range(nz + 1):
                shapes.append(put(Part.makeBox(L, th, t1), 0.0, g, z0 + j * (hh - t1) / nz))
            what = "jaali screen %s x %s, %s grid of %s bars, %s thick" % (fl(L), fl(hh), fl(sp), fl(t1), fl(th))
        else:
            pw, ph = t1, t2
            jt = units.length(spacing) if spacing is not None else 10.0
            nx, nz = max(1, int(math.ceil(L / (pw + jt)))), max(1, int(math.ceil(hh / (ph + jt))))
            for i in range(nx):
                for j in range(nz):
                    w_ = min(pw, L - i * (pw + jt))
                    h_ = min(ph, hh - j * (ph + jt))
                    if w_ > 10 and h_ > 10:
                        shapes.append(put(Part.makeBox(w_, dp, h_), i * (pw + jt), g, z0 + j * (ph + jt)))
            what = "%d cladding panels %s x %s, %s joints, %s thick over %s x %s" % (
                len(shapes), fl(pw), fl(ph), fl(jt), fl(dp), fl(L), fl(hh))
        mat = material or {"fins": "aluminium", "louvres": "aluminium", "jaali": "terracotta", "cladding": "ACP"}[k]
    with _guard(d):
        s_, lbl = _mk(d, Part.makeCompound(shapes), name, k.capitalize(), "Shading Device" if k != "cladding" else
                      "Covering", k, mat, (0.7, 0.55, 0.4) if k in ("jaali", "pergola") else (0.75, 0.76, 0.78))
        d.recompute()
        if s_.Shape.isNull() or not s_.Shape.isValid():
            _fail("the %s came out invalid" % k)
    return {"id": lbl, "summary": "%s: %s, %s" % (lbl, what, mat), "pieces": len(shapes)}


# ------------------------------------------------------------------ interior elevations

SIDE_DIR = {"north": Vector(0, 1, 0), "south": Vector(0, -1, 0), "east": Vector(1, 0, 0), "west": Vector(-1, 0, 0)}


def _dado(v, kind):
    """(z0, z1) of the tiled band above the floor, or None."""
    if v is None:
        return {"wet": (0.0, 2100.0), "kitchen": (850.0, 1450.0)}.get(kind)
    s = str(v).strip().lower()
    if s in ("0", "none", "no", "false"):
        return None
    if "-" in s[1:]:
        a, b = s.split("-", 1) if not s.startswith("-") else (s, "")
        return units.length(a), units.length(b)
    return 0.0, units.length(s)


def _cut_iv(lo, hi, holes):
    """[lo, hi] minus holes -> list of intervals."""
    out = [(lo, hi)]
    for a, b in holes:
        nxt = []
        for x, y in out:
            if b <= x or a >= y:
                nxt.append((x, y))
                continue
            if a > x:
                nxt.append((x, a))
            if b < y:
                nxt.append((b, y))
        out = nxt
    return [(x, y) for x, y in out if y - x > 1]


@tool("interior_elevation", "Interior wall elevations of a room (working drawings): each wall (walls=all or "
      "north,east...) with doors/windows, furniture and fixtures seen from inside, tile grid up to the dado "
      "(wet rooms 2.1 m, kitchens 850-1450), dimensions and fixture heights; TechDraw pages")
def interior_elevation(room, walls="all", dado=None, tile="300x600mm", height=None):
    d = _doc()
    from .drawings import _facing, _project, _openings
    rname, (rpts, rz, rh) = finish._room(d, room)
    H = units.length(height) if height is not None else (rh or units.length(units.default("3000mm", "10ft")))
    sides = list(SIDE_DIR) if walls in (None, "", "all") else [x.lower() for x in _list(walls)]
    for sd in sides:
        if sd not in SIDE_DIR:
            _fail("unknown wall %r" % sd, "walls: all or any of north, south, east, west")
    band = _dado(dado, finish.kind_of(rname))
    tw, th = _size2(tile, "tile")
    xs, ys = [p.x for p in rpts], [p.y for p in rpts]
    furn = [o for o in d.Objects if o.TypeId == "App::Part" and "AIKind" in o.PropertiesList]
    opens = _openings(d)
    Z = Vector(0, 0, 1)
    made = []
    for sd in sides:
        dv = SIDE_DIR[sd]
        if sd in ("north", "south"):
            fixed = max(ys) if sd == "north" else min(ys)
            a, b = Vector(min(xs), fixed, rz), Vector(max(xs), fixed, rz)
        else:
            fixed = max(xs) if sd == "east" else min(xs)
            a, b = Vector(fixed, min(ys), rz), Vector(fixed, max(ys), rz)
        u = b - a
        L = u.Length
        u.normalize()
        rect = Part.makePolygon([a, b, b + Z * H, a + Z * H, a])
        o2v = _facing(rect, dv).BoundBox
        o2 = Vector(o2v.XMin, o2v.YMin, 0)

        def F(shape):
            return [[Vector(v.Point.x, v.Point.y, 0) - o2 for v in e.Vertexes] for e in _facing(shape, dv).Edges]

        def P(s_, z_):
            return a + u * s_ + Z * z_
        grp, s = _sheet_new(d, "Interior elevation %s %s" % (rname, sd), max(L / 30.0, 40.0), L)
        for pl in F(rect):
            s.line(pl, (0.1, 0.1, 0.1), 2.5, label="wall outline")
        holes = []
        for o, kd, obb in opens:
            c = obb.Center
            near = abs((c.y if sd in ("north", "south") else c.x) - fixed) < 450
            along = sorted(((obb.XMin, obb.XMax) if sd in ("north", "south") else (obb.YMin, obb.YMax)))
            s0, s1 = [((x - a.x) if sd in ("north", "south") else (x - a.y)) * (u.x + u.y) for x in along]
            s0, s1 = min(s0, s1), max(s0, s1)
            z0, z1 = obb.ZMin - rz, obb.ZMax - rz
            if not near or s1 < 0 or s0 > L or z0 > H:
                continue
            s0, s1 = max(0.0, s0), min(L, s1)
            holes.append((s0, s1, z0, z1))
            for pl in F(Part.makePolygon([P(s0, z0), P(s1, z0), P(s1, z1), P(s0, z1), P(s0, z0)])):
                s.line(pl, (0.15, 0.15, 0.4), 1.8, label="%s outline" % kd)
            mid = F(Part.makePolygon([P((s0 + s1) / 2, z0 + 50), P((s0 + s1) / 2 + 1, z0 + 50)]))[0][0]
            s.text("%s %s x %s%s" % (o.Label, fl(s1 - s0), fl(z1 - z0), (" sill %s" % fl(z0)) if z0 > 10 else ""), mid,
                   s.txt * 0.7, center=True, label="opening ")
            s.dim(F(Part.makePolygon([P(s0, 0), P(s1, 0)]))[0][0], F(Part.makePolygon([P(s0, 0), P(s1, 0)]))[0][1],
                  -s.txt * 3)
        ntile = 0
        if band:
            z0b, z1b = band
            z1b = min(z1b, H)
            k = 0
            while z0b + k * th <= z1b + 1e-6:
                zz = z0b + k * th
                for x0, x1 in _cut_iv(0.0, L, [(h0, h1) for h0, h1, hz0, hz1 in holes if hz0 < zz < hz1]):
                    for pl in F(Part.makePolygon([P(x0, zz), P(x1, zz)])):
                        s.line(pl, (0.55, 0.55, 0.6), 0.8, label="tile joint")
                k += 1
            n = int(L / tw)
            for i in range(1, n + 1):
                xx = i * tw
                if xx >= L:
                    break
                for y0, y1 in _cut_iv(z0b, z1b, [(hz0, hz1) for h0, h1, hz0, hz1 in holes if h0 < xx < h1]):
                    for pl in F(Part.makePolygon([P(xx, y0), P(xx, y1)])):
                        s.line(pl, (0.55, 0.55, 0.6), 0.8, label="tile joint")
            ntile = int(math.ceil(L / tw) * math.ceil((z1b - z0b) / th))
            q = F(Part.makePolygon([P(L, z0b), P(L, z1b)]))[0]
            s.dim(q[0], q[1], -s.txt * 2.5)
            s.text("tiles %s, %s to %s" % (fl_tile(tw, th), fl(z0b), fl(z1b)), q[1] + Vector(s.txt, 0, 0), s.txt * 0.7,
                   label="dado ")
        seen = []
        for o in furn:
            from .interior import world
            wb = world(o, hardware=False).BoundBox
            dist = (fixed - wb.YMax if sd == "north" else wb.YMin - fixed if sd == "south" else
                    fixed - wb.XMax if sd == "east" else wb.XMin - fixed)
            inside = min(xs) - 10 <= wb.Center.x <= max(xs) + 10 and min(ys) - 10 <= wb.Center.y <= max(ys) + 10
            if inside and -50 <= dist <= 1200:
                pr = _project(s, [o], dv, color=(0.3, 0.3, 0.3), width=1.0, label="fixture %s" % o.Label)
                if pr is not None:
                    pr.Placement.Base = s.off + s.lift - o2
                    seen.append(o)
                    top = wb.ZMax - rz
                    cx = ((wb.Center.x - a.x) if sd in ("north", "south") else (wb.Center.y - a.y)) * (u.x + u.y)
                    s.text("%s top %s" % (o.AIKind.replace("_", " "), fl(top)), F(Part.makePolygon([
                        P(cx, top + 60), P(cx + 1, top + 60)]))[0][0], s.txt * 0.65, center=True, label="fixture ")
        e = F(Part.makePolygon([P(0, 0), P(L, 0)]))[0]
        s.dim(e[0], e[1], -s.txt * 5)
        e = F(Part.makePolygon([P(0, 0), P(0, H)]))[0]
        s.dim(e[0], e[1], s.txt * 3)
        bbx = FreeCAD.BoundBox(0, 0, 0, o2v.XLength, o2v.YLength, 0)
        s.frame(bbx, grp.Label, "Scale 1:25 - looking %s from inside %s" % (sd, rname))
        made.append((grp, len(holes), len(seen), ntile))
    pages = _pages(d, [g for g, _a, _b, _c in made], "Interior elevation")
    return {"id": made[0][0].Label, "sheets": [g.Label for g, _a, _b, _c in made], "pages": pages,
            "summary": "Interior elevations of %s: %s" % (rname, "; ".join(
                "%s wall %d opening%s, %d piece%s%s" % (g.Label.rsplit(" ", 1)[1], h, "" if h == 1 else "s", f_,
                                                       "" if f_ == 1 else "s", ", ~%d tiles" % t if t else "")
                for g, h, f_, t in made))}


def fl_tile(a, b):
    return "%sx%s" % (int(round(a)), int(round(b))) if not units._IMP[0] else "%s x %s" % (fl(a), fl(b))


# ------------------------------------------------------------------ flooring layout

PATTERNS = ("straight", "diagonal", "brick", "herringbone")


def _tiles(pattern, w, l, j, origin, bb):
    """Tile rectangles (4 corner Vectors) covering bb for the pattern, joints j."""
    out = []
    span = math.hypot(bb.XLength, bb.YLength) + 2 * max(w, l)
    if pattern == "herringbone":
        t1, t2 = Vector(w, w, 0), Vector(l, -l, 0)
        nmax = int(span / min(w, l)) + 4
        for i in range(-nmax, nmax + 1):
            for k in range(-int(span / l) - 3, int(span / l) + 4):
                o = t1 * i + t2 * k
                for (x, y, a, b) in ((o.x, o.y, l, w), (o.x + l, o.y + w - l, w, l)):
                    out.append([Vector(x + j / 2, y + j / 2, 0), Vector(x + a - j / 2, y + j / 2, 0),
                                Vector(x + a - j / 2, y + b - j / 2, 0), Vector(x + j / 2, y + b - j / 2, 0)])
        ang = math.radians(45.0)
    else:
        ang = math.radians(45.0) if pattern == "diagonal" else 0.0
        nx, ny = int(span / (w + j)) + 2, int(span / (l + j)) + 2
        for r in range(-ny, ny + 1):
            sh = (w + j) / 2.0 if (pattern == "brick" and r % 2) else 0.0
            for c in range(-nx, nx + 1):
                x, y = c * (w + j) + sh, r * (l + j)
                out.append([Vector(x, y, 0), Vector(x + w, y, 0), Vector(x + w, y + l, 0), Vector(x, y + l, 0)])
    res = []
    for q in out:
        q2 = [_rot2(v, Vector(), ang) + origin for v in q]
        xs, ys = [v.x for v in q2], [v.y for v in q2]
        if max(xs) < bb.XMin or min(xs) > bb.XMax or max(ys) < bb.YMin or min(ys) > bb.YMax:
            continue
        res.append(q2)
    return res


@tool("flooring_layout", "Tile/stone layout of a room: tile size, joint, pattern (straight, diagonal, brick, "
      "herringbone), start (centre, corner or 'x,y'), border band, centre inlay; draws the layout and counts full "
      "and cut tiles, tiles to buy with wastage")
def flooring_layout(room, tile="600x600mm", joint="3mm", pattern="straight", start="centre", border=None,
                    border_tile=None, inlay=None, wastage="5%", name=None):
    d = _doc()
    rname, (rpts, rz, _rh) = finish._room(d, room)
    pat = str(pattern).strip().lower()
    if pat not in PATTERNS:
        _fail("unknown pattern %r" % pattern, "patterns: " + ", ".join(PATTERNS))
    w, l = _size2(tile, "tile")
    j = units.length(joint)
    if j < 0 or j > min(w, l) / 4:
        _fail("joint %s is not sensible for %s tiles" % (fl(j), fl_tile(w, l)))
    if pat == "herringbone" and abs(l / w - round(l / w)) > 0.01 and abs(w / l - round(w / l)) > 0.01:
        _fail("herringbone needs a plank whose length is a whole number of widths", "e.g. tile=600x150mm or 600x100mm")
    if pat == "herringbone" and w > l:
        w, l = l, w
    room_f = _face(rpts)
    inner = room_f
    bw = units.length(border) if border is not None else 0.0
    if bw > 0:
        inner = room_f.makeOffset2D(-bw, join=2)
        if not inner.Faces or inner.Area < 0.2 * room_f.Area:
            _fail("border %s leaves no field in %s" % (fl(bw), rname))
        inner = inner.Faces[0] if inner.ShapeType != "Face" else inner
    inl = None
    if inlay is not None:
        iw, il = _size2(inlay, "inlay")
        c = room_f.CenterOfMass
        inl = _face([Vector(c.x - iw / 2, c.y - il / 2, 0), Vector(c.x + iw / 2, c.y - il / 2, 0),
                     Vector(c.x + iw / 2, c.y + il / 2, 0), Vector(c.x - iw / 2, c.y + il / 2, 0)])
        if not room_f.common(inl).Area > inl.Area * 0.99:
            _fail("inlay %s does not fit in %s" % (inlay, rname))
        inner = inner.cut(inl)
        inner = inner.Faces[0] if len(inner.Faces) == 1 else inner
    st = str(start).strip().lower()
    bb = room_f.BoundBox
    if st in ("centre", "center"):
        c = room_f.CenterOfMass
        origin = Vector(c.x - w / 2, c.y - l / 2, 0)
    elif st == "corner":
        origin = Vector(bb.XMin + bw, bb.YMin + bw, 0)
    else:
        origin = units.point(start)
    tiles = _tiles(pat, w, l, j, origin, bb)
    full, cut, edges, cut_area = 0, 0, [], 0.0
    vs = [Vector(p.x, p.y, 0) for p in rpts]
    tile_a = w * l
    for q in tiles:
        tf = _face(q)
        inside = all(inner.isInside(v, 0.5, True) for v in q) and not any(tf.isInside(v, 0.01, False) for v in vs)
        if inside and inl is None:
            full += 1
            edges += tf.Edges
            continue
        cm = tf.common(inner)
        a = cm.Area
        if a < 1.0:
            continue
        if a > tile_a * 0.999:
            full += 1
        else:
            cut += 1
            cut_area += a
        edges += cm.Edges
    if full + cut == 0:
        _fail("no tile lands in %s" % rname, "check start=")
    wf = _num(wastage, "wastage", 0, 50)
    buy = int(math.ceil((full + cut) * (1 + wf / 100.0)))
    border_n = 0
    with _guard(d):
        comp = Part.makeCompound(edges)
        comp.translate(Vector(0, 0, rz + 3))
        o = d.addObject("Part::Feature", "Flooring")
        o.Shape = comp
        lbl = _label(o, name, "Flooring %s" % rname)
        from .sheetpage import paint
        paint(o, line=(0.45, 0.4, 0.35), width=1.0)
        extra = []
        if bw > 0:
            ring = room_f.cut(room_f.makeOffset2D(-bw, join=2))
            r_ = d.addObject("Part::Feature", "Border")
            r_.Shape = Part.makeCompound(ring.Edges).translated(Vector(0, 0, rz + 3))
            r_.Label = _free_label(d, lbl + " border")
            paint(r_, line=(0.3, 0.2, 0.15), width=1.5)
            bt = _size2(border_tile, "border_tile")[0] if border_tile is not None else 600.0
            border_n = int(math.ceil(room_f.OuterWire.Length / bt))
            extra.append(r_.Label)
        if inl is not None:
            i_ = d.addObject("Part::Feature", "Inlay")
            i_.Shape = Part.makeCompound(inl.Edges).translated(Vector(0, 0, rz + 3))
            i_.Label = _free_label(d, lbl + " inlay")
            paint(i_, line=(0.6, 0.3, 0.1), width=2.0)
            extra.append(i_.Label)
        g = finish.group(d, "Flooring")
        for x in [o] + [d.getObjectsByLabel(e)[0] for e in extra]:
            g.addObject(x)
        tag = {"tile": fl_tile(w, l), "pattern": pat, "full": full, "cut": cut, "buy": buy}
        o.addProperty("App::PropertyString", "AIFlooring", "AI", "flooring layout data")
        o.AIFlooring = json.dumps(tag)
    s = "%s %s tiles %s in %s (%s field%s): %d full + %d cut, buy %d with %g%% wastage" % (
        pat.capitalize(), fl_tile(w, l), "with %s joints" % fl(j), rname, _sq2(inner.Area),
        ", %s border (~%d border tiles)" % (fl(bw), border_n) if bw else "", full, cut, buy, wf)
    if inl is not None:
        s += "; inlay %s" % _sq2(inl.Area)
    return {"id": lbl, "summary": s, "full": full, "cut": cut, "buy": buy}


# ------------------------------------------------------------------ terrain from contours / survey levels

def _delaunay(P):
    n = len(P)
    xs, ys = [p[0] for p in P], [p[1] for p in P]
    dm = max(max(xs) - min(xs), max(ys) - min(ys)) * 20 + 1.0
    mx, my = (max(xs) + min(xs)) / 2, (max(ys) + min(ys)) / 2
    Q = list(P) + [(mx - dm, my - dm), (mx + dm, my - dm), (mx, my + dm)]
    tris = {(n, n + 1, n + 2)}
    circ = {}

    def cc(t):
        if t not in circ:
            (ax, ay), (bx, by), (cx, cy) = Q[t[0]], Q[t[1]], Q[t[2]]
            dd = 2 * (ax * (by - cy) + bx * (cy - ay) + cx * (ay - by))
            if abs(dd) < 1e-12:
                circ[t] = (0.0, 0.0, float("inf"))
            else:
                ux = ((ax * ax + ay * ay) * (by - cy) + (bx * bx + by * by) * (cy - ay) + (cx * cx + cy * cy) * (ay - by)) / dd
                uy = ((ax * ax + ay * ay) * (cx - bx) + (bx * bx + by * by) * (ax - cx) + (cx * cx + cy * cy) * (bx - ax)) / dd
                circ[t] = (ux, uy, (ax - ux) ** 2 + (ay - uy) ** 2)
        return circ[t]
    for i in range(n):
        px, py = Q[i]
        bad = [t for t in tris if (lambda c: (px - c[0]) ** 2 + (py - c[1]) ** 2 < c[2])(cc(t))]
        cnt = {}
        for t in bad:
            for e in ((t[0], t[1]), (t[1], t[2]), (t[2], t[0])):
                k = tuple(sorted(e))
                cnt[k] = cnt.get(k, 0) + 1
            tris.discard(t)
        for (a, b), c in cnt.items():
            if c == 1:
                tris.add((a, b, i))
    out = []
    for t in tris:
        if max(t) >= n:
            continue
        (ax, ay), (bx, by), (cx, cy) = P[t[0]], P[t[1]], P[t[2]]
        cr = (bx - ax) * (cy - ay) - (by - ay) * (cx - ax)
        if abs(cr) < 1e-6:
            continue
        out.append(t if cr > 0 else (t[0], t[2], t[1]))
    return out


def _tin_z(P, Z, tris, x, y):
    for a, b, c in tris:
        (ax, ay), (bx, by), (cx, cy) = P[a], P[b], P[c]
        det = (by - cy) * (ax - cx) + (cx - bx) * (ay - cy)
        l1 = ((by - cy) * (x - cx) + (cx - bx) * (y - cy)) / det
        l2 = ((cy - ay) * (x - cx) + (ax - cx) * (y - cy)) / det
        l3 = 1 - l1 - l2
        if min(l1, l2, l3) >= -1e-6:
            return l1 * Z[a] + l2 * Z[b] + l3 * Z[c]
    return None


def _levels_in(contours, points, zu):
    pts = []
    if points:
        for p in (points if isinstance(points, (list, tuple)) else str(points).replace("|", ";").split(";")):
            if not str(p).strip():
                continue
            c = [x.strip() for x in (p if isinstance(p, (list, tuple)) else str(p).split(","))]
            if len(c) != 3:
                _fail("survey point %r needs x,y,level" % (p,), "e.g. points='0,0,100.2; 20m,0,99.6; 20m,30m,98.9'")
            pts.append((units.length(c[0]), units.length(c[1]), units.length(c[2], zu)))
    if contours:
        if isinstance(contours, str) and contours.strip().startswith("["):
            try:
                contours = json.loads(contours)
            except ValueError as e:
                _fail("contours JSON is not valid: %s" % e)
        if isinstance(contours, str):
            contours = [{"z": c.split(":", 1)[0], "points": c.split(":", 1)[1]} for c in contours.split("|")
                        if ":" in c]
        for c in contours:
            if not isinstance(c, dict) or "z" not in c or "points" not in c:
                _fail("each contour needs z and points", "contours='100: 0,0; 30m,5m | 101: 0,10m; 30m,14m'")
            zz = units.length(c["z"], zu)
            ps = _points(c["points"])
            for a, b in zip(ps, ps[1:]):
                n = max(1, int((b - a).Length / 2000.0))
                for i in range(n):
                    q = a + (b - a) * (i / float(n))
                    pts.append((q.x, q.y, zz))
            pts.append((ps[-1].x, ps[-1].y, zz))
    seen, out = set(), []
    for x, y, z in pts:
        k = (round(x), round(y))
        if k not in seen:
            seen.add(k)
            out.append((x, y, z))
    return out


@tool("terrain_contours", "Sloped site from survey levels (points='x,y,level; ...') and/or contour lines "
      "(contours='100: x,y; x,y | 101: ...'): a TIN ground solid; pad= outline or footprint at pad_level cuts/fills "
      "a building pad and reports cut/fill volumes; drape= draws a path on the ground")
def terrain_contours(points=None, contours=None, z_unit="m", datum=None, thickness="1m", pad=None, pad_level=None,
                     drape=None, name=None):
    d = _doc()
    import Mesh
    zu = str(z_unit).strip().lower()
    if zu not in ("mm", "m", "ft", "in", "cm"):
        _fail("z_unit must be m, mm, cm, ft or in")
    raw = _levels_in(contours, points, zu)
    if len(raw) < 3:
        _fail("need at least 3 levels", "give points='x,y,level; ...' and/or contours")
    dz = units.length(datum, zu) if datum is not None else min(p[2] for p in raw)
    P = [(x, y) for x, y, _z in raw]
    Zs = [z - dz for _x, _y, z in raw]
    tris = _delaunay(P)
    if not tris:
        _fail("the levels lie on one line", "give points spread over the site")
    th = units.length(thickness)
    zb = min(Zs) - th
    cnt = {}
    for t in tris:
        for e in ((t[0], t[1]), (t[1], t[2]), (t[2], t[0])):
            cnt[tuple(sorted(e))] = cnt.get(tuple(sorted(e)), 0) + 1
    bnd = [e for t in tris for e in ((t[0], t[1]), (t[1], t[2]), (t[2], t[0])) if cnt[tuple(sorted(e))] == 1]
    nxt = dict(bnd)
    loop = [bnd[0][0]]
    while len(loop) <= len(bnd):
        v = nxt.get(loop[-1])
        if v is None or v == loop[0]:
            break
        loop.append(v)
    V3 = [Vector(x, y, z) for (x, y), z in zip(P, Zs)]
    facets = [[V3[a], V3[b], V3[c]] for a, b, c in tris]
    for a, b in zip(loop, loop[1:] + loop[:1]):
        A, B = V3[a], V3[b]
        Ab, Bb = Vector(A.x, A.y, zb), Vector(B.x, B.y, zb)
        facets += [[A, Ab, Bb], [A, Bb, B]]
    for i in range(1, len(loop) - 1):
        facets.append([Vector(V3[loop[0]].x, V3[loop[0]].y, zb), Vector(V3[loop[i + 1]].x, V3[loop[i + 1]].y, zb),
                       Vector(V3[loop[i]].x, V3[loop[i]].y, zb)])
    m = Mesh.Mesh(facets)
    m.harmonizeNormals()
    if m.Volume < 0:
        m.flipNormals()
    shp = Part.Shape()
    shp.makeShapeFromMesh(m.Topology, 0.05)
    solid = Part.Solid(Part.Shell(shp.Faces))
    if solid.Volume < 0:
        solid.reverse()
    notes = []
    cutv = fillv = 0.0
    if pad is not None:
        if str(pad).strip().lower() == "footprint":
            la = _level_areas(d)
            fs = [a["foot"] for a in la.values() if a["foot"] is not None]
            if not fs:
                _fail("no building footprint for the pad", "give pad='x,y; x,y; ...'")
            pf = fs[0]
        else:
            pf = _face(_points(pad))
        pf = Part.Face(pf.OuterWire) if pf.ShapeType == "Face" else Part.Face(pf.Faces[0].OuterWire)
        pf.translate(Vector(0, 0, -pf.BoundBox.ZMin))
        bbp = pf.BoundBox
        cell = max(200.0, math.sqrt(pf.Area) / 60.0)
        samples = []
        y = bbp.YMin + cell / 2
        while y < bbp.YMax:
            x = bbp.XMin + cell / 2
            while x < bbp.XMax:
                if pf.isInside(Vector(x, y, 0), 0.1, True):
                    samples.append(_tin_z(P, Zs, tris, x, y))
                x += cell
            y += cell
        good = [z for z in samples if z is not None]
        if not good:
            _fail("the pad lies outside the surveyed ground")
        if len(good) < len(samples):
            notes.append("%d%% of the pad is outside the survey" % (100 * (len(samples) - len(good)) // len(samples)))
        pz = units.length(pad_level, zu) - dz if pad_level is not None else sum(good) / len(good)
        cutv = sum(max(0.0, z - pz) for z in good) * cell * cell
        fillv = sum(max(0.0, pz - z) for z in good) * cell * cell
        top = max(Zs) + 10
        above = pf.extrude(Vector(0, 0, top - pz + 10)).translated(Vector(0, 0, pz))
        below = pf.extrude(Vector(0, 0, pz - zb + 10)).translated(Vector(0, 0, zb - 5))
        hull_face = Part.Face(Part.makePolygon([Vector(P[i][0], P[i][1], 0) for i in loop] +
                                               [Vector(P[loop[0]][0], P[loop[0]][1], 0)]))
        below = below.common(hull_face.extrude(Vector(0, 0, top - zb + 50)).translated(Vector(0, 0, zb - 20)))
        solid = solid.cut(above).fuse(below).removeSplitter()
        solid = solid.Solids[0] if len(solid.Solids) == 1 else solid
        notes.append("pad %s at %s: cut %s, fill %s" % (_sq2(pf.Area), fl(pz), units.fmt_volume(cutv),
                                                        units.fmt_volume(fillv)))
    with _guard(d):
        s_, lbl = _mk(d, solid, name, "Terrain", "Geographic Element", "terrain", "earth", (0.45, 0.55, 0.32))
        drape_lbl = None
        if drape is not None:
            dp = _points(drape)
            path = []
            for a, b in zip(dp, dp[1:]):
                n = max(1, int((b - a).Length / 500.0))
                for i in range(n):
                    q = a + (b - a) * (i / float(n))
                    z = _tin_z(P, Zs, tris, q.x, q.y)
                    if z is not None:
                        path.append(Vector(q.x, q.y, z + 20))
            z = _tin_z(P, Zs, tris, dp[-1].x, dp[-1].y)
            if z is not None:
                path.append(Vector(dp[-1].x, dp[-1].y, z + 20))
            if len(path) < 2:
                _fail("the drape path is outside the surveyed ground")
            wv = Draft.make_wire(path, closed=False, face=False)
            wv.Label = _free_label(d, lbl + " path")
            drape_lbl = wv.Label
        d.recompute()
        if s_.Shape.isNull() or not s_.Shape.isValid():
            _fail("the terrain came out invalid", "check for duplicate or crossing contour points")
    bb = s_.Shape.BoundBox
    return {"id": lbl, "summary": "Terrain %s from %d levels (%d triangles): %s x %s, ground %s to %s above datum %s%s%s"
            % (lbl, len(raw), len(tris), fl(bb.XLength), fl(bb.YLength), fl(min(Zs)), fl(max(Zs)), fl(dz),
               ("; " + "; ".join(notes)) if notes else "", "; path %s draped" % drape_lbl if drape_lbl else ""),
            "cut": units.fmt_volume(cutv), "fill": units.fmt_volume(fillv)}


# ------------------------------------------------------------------ site setup

@tool("site_setup", "Site geolocation and true north (separate from the drawing's north arrow): location (city or "
      "lat,lon), true_north angle, address, city, survey/plot no., owner; stored on the Arch Site for sun, vastu and "
      "title blocks")
def site_setup(location=None, true_north=None, address=None, city=None, country=None, postal_code=None,
               survey_no=None, plot_no=None, owner=None, elevation=None):
    d = _doc()
    if all(v is None for v in (location, true_north, address, city, country, postal_code, survey_no, plot_no, owner,
                               elevation)):
        _fail("nothing to set", "e.g. site_setup location=hyderabad true_north=12deg plot_no=42")
    meta = finish._meta(d, "AISite") or {}
    site = next((o for o in d.Objects if Draft.getType(o) == "Site"), None)
    with _guard(d):
        if site is None:
            site = Arch.makeSite()
            site.Label = "Site"
        if location is not None:
            lat, lon, tz = _location(location)
            site.Latitude, site.Longitude = lat, lon
            meta.update({"lat": lat, "lon": lon, "tz": tz, "location": str(location)})
        if true_north is not None:
            tn = units.angle(true_north)
            if not -180 <= tn <= 360:
                _fail("true_north must be an angle within -180..360 deg")
            site.Declination = tn
            meta["true_north"] = tn
        for prop, val in (("Address", address), ("City", city), ("Country", country), ("PostalCode", postal_code)):
            if val is not None:
                setattr(site, prop, str(val))
        if elevation is not None:
            site.Elevation = units.length(elevation)
        for k, v in (("survey_no", survey_no), ("plot_no", plot_no), ("owner", owner), ("address", address)):
            if v is not None:
                meta[k] = str(v)
        finish._set_meta(d, "AISite", meta)
        d.recompute()
    parts = []
    if "lat" in meta:
        parts.append("%.4f, %.4f (%s)" % (meta["lat"], meta["lon"], meta.get("location", "")))
    if "true_north" in meta:
        parts.append("true north %s from the model's +Y" % units.fmt_angle(meta["true_north"]))
    parts += ["%s %s" % (k.replace("_", " "), meta[k]) for k in ("plot_no", "survey_no", "owner", "address") if k in meta]
    return {"id": site.Label, "summary": "Site %s: %s" % (site.Label, "; ".join(parts) or "updated"), "site": meta}


# ------------------------------------------------------------------ design options

def _opt_members(d, oset, opt=None):
    return [o for o in d.Objects if "AIOption" in o.PropertiesList and o.AIOption.split("/", 1)[0] == oset
            and (opt is None or o.AIOption.split("/", 1)[1] == opt)]


def _opt_tag(o, oset, opt):
    if "AIOption" not in o.PropertiesList:
        o.addProperty("App::PropertyString", "AIOption", "AI", "design option set/option")
    o.AIOption = "%s/%s" % (oset, opt)


def _opt_stats(objs):
    rooms = [o for o in objs if "PlanRoom" in o.PropertiesList]
    area = sum(o.Shape.Area for o in rooms if not o.Shape.isNull())
    vol = sum(o.Shape.Volume for o in objs if getattr(o, "Shape", None) is not None and not o.Shape.isNull()
              and o.Shape.Solids)
    return len(objs), len(rooms), area, vol


@tool("design_option", "Design options A/B/C in one file: action=create (refs into set/option, or copy_from another "
      "option), switch (show one option, hide the rest), compare (rooms, areas, volumes per option), list, delete")
def design_option(action, option=None, set="Options", refs=None, copy_from=None):
    d = _doc()
    act = str(action).strip().lower()
    oset = str(set).strip()
    if act not in ("create", "switch", "compare", "list", "delete"):
        _fail("unknown action %r" % action, "create, switch, compare, list or delete")
    have = sorted({o.AIOption.split("/", 1)[1] for o in _opt_members(d, oset)})
    if act in ("switch", "delete", "create") and not option:
        _fail("give option= (e.g. A)")
    if act == "create":
        if str(option) in have:
            _fail("option %s already exists in %s" % (option, oset), "options: %s; switch or delete it" % ", ".join(have))
        objs = []
        if copy_from is not None:
            src = _opt_members(d, oset, str(copy_from))
            if not src:
                _fail("option %s has nothing to copy" % copy_from, "options: %s" % (", ".join(have) or "none"))
            objs = d.copyObject(src, True)
            objs = list(objs) if isinstance(objs, (list, tuple)) else [objs]
            for o in objs:
                if "AIOption" in o.PropertiesList and o.AIOption.startswith(oset + "/"):
                    _opt_tag(o, oset, option)
                o.Visibility = False
            objs = [o for o in objs if "AIOption" in o.PropertiesList and o.AIOption == "%s/%s" % (oset, option)]
        else:
            if not refs:
                _fail("give refs (objects that make this option) or copy_from=<option>")
            for r in _list(refs):
                o = _obj(r)
                if "AIOption" in o.PropertiesList and o.AIOption.split("/", 1)[0] == oset:
                    _fail("%s already belongs to option %s" % (o.Label, o.AIOption))
                objs.append(o)
            for o in objs:
                _opt_tag(o, oset, option)
        d.recompute()
        return {"id": objs[0].Label, "summary": "Option %s of %s: %d object(s)%s" % (
            option, oset, len(objs), " copied from %s (hidden; switch to see it)" % copy_from if copy_from else ""),
                "options": sorted(have + [str(option)])}
    if not have:
        _fail("no options in set %r" % oset, "create one: design_option action=create option=A refs=...")
    if act == "list":
        return {"id": oset, "summary": "%s: options %s" % (oset, ", ".join("%s (%d)" % (o, len(_opt_members(d, oset, o)))
                                                                          for o in have)), "options": have}
    if act in ("switch", "delete") and str(option) not in have:
        _fail("no option %s in %s" % (option, oset), "options: " + ", ".join(have))
    if act == "switch":
        for o in _opt_members(d, oset):
            on = o.AIOption.split("/", 1)[1] == str(option)
            o.Visibility = on
            vo = getattr(o, "ViewObject", None)
            if vo is not None:
                vo.Visibility = on
        return {"id": oset, "summary": "%s: showing option %s, hiding %s" % (
            oset, option, ", ".join(x for x in have if x != str(option)) or "none"), "options": have}
    if act == "delete":
        objs = _opt_members(d, oset, str(option))
        for o in reversed(objs):
            d.removeObject(o.Name)
        return {"id": oset, "summary": "Deleted option %s of %s (%d objects; undo brings it back)" % (
            option, oset, len(objs)), "options": [x for x in have if x != str(option)]}
    rows, res = [], {}
    for o in have:
        n, nr, a, v = _opt_stats(_opt_members(d, oset, o))
        rows.append("%s: %d objects, %d rooms %s, solids %s" % (o, n, nr, _sq2(a), units.fmt_volume(v)))
        res[o] = {"objects": n, "rooms": nr, "room_area": "%.2f m2" % (a / 1e6), "volume": units.fmt_volume(v)}
    return {"id": oset, "summary": "Compare %s: %s" % (oset, "; ".join(rows)), "options": res}


# ------------------------------------------------------------------ modular kitchen

LAYOUTS = {"straight": ("north",), "l": ("north", "east"), "u": ("west", "north", "east"), "parallel": ("north", "south")}
NEXT = {"north": ("west", "east"), "south": ("west", "east"), "east": ("south", "north"), "west": ("south", "north")}


@tool("modular_kitchen", "Indian modular kitchen in a room: layout straight|L|U|parallel along walls (sides=north,"
      "east...), base units, granite/quartz worktop at counter_height, sink, hob + chimney, wall units, loft to the "
      "ceiling, tall unit, appliance garage, shutter finish colour; elevation=1 adds the kitchen wall elevation")
def modular_kitchen(room, layout="L", sides=None, counter_height="850mm", depth="600mm", sink=True, hob=True,
                    chimney=True, wall_units=True, loft=True, tall_unit=True, garage=False, finish_color=None,
                    elevation=False, name=None):
    d = _doc()
    lay = str(layout).strip().lower()
    if lay not in LAYOUTS:
        _fail("unknown layout %r" % layout, "straight, L, U or parallel")
    sd = [x.lower() for x in _list(sides)] if sides else list(LAYOUTS[lay])
    if len(sd) != len(LAYOUTS[lay]) or any(x not in SIDE_DIR for x in sd):
        _fail("layout %s needs %d wall side(s) from north/south/east/west" % (layout, len(LAYOUTS[lay])),
              "e.g. sides=north,east for an L")
    if finish_color:
        finish.rgb(finish_color)
    rname, (rpts, rz, rh) = finish._room(d, room)
    H, dp = units.length(counter_height), units.length(depth)
    if not 700 <= H <= 1000 or not 450 <= dp <= 750:
        _fail("counter_height 700-1000 mm and depth 450-750 mm", "Indian kitchens are usually 850-900 high, 600 deep")
    ceil = rh or units.length(units.default("3000mm", "10ft"))
    xs, ys = [p.x for p in rpts], [p.y for p in rpts]
    used = set(sd)
    made = []
    for i, side in enumerate(sd):
        if side in ("north", "south"):
            a0, a1 = min(xs), max(xs)
        else:
            a0, a1 = min(ys), max(ys)
        lo_side, hi_side = NEXT[side]
        if i > 0 and lo_side in used and lo_side in sd[:i]:
            a0 += dp
        if i > 0 and hi_side in used and hi_side in sd[:i]:
            a1 -= dp
        w = a1 - a0
        if w < 900:
            _fail("%s wall leaves only %s for the counter" % (side, fl(w)), "pick other sides or a larger room")
        mid = (a0 + a1) / 2.0
        gap = 15.0
        if side == "north":
            p, rot = Vector(mid, max(ys) - dp / 2 - gap, 0), 0.0
        elif side == "south":
            p, rot = Vector(mid, min(ys) + dp / 2 + gap, 0), 180.0
        elif side == "east":
            p, rot = Vector(max(xs) - dp / 2 - gap, mid, 0), -90.0
        else:
            p, rot = Vector(min(xs) + dp / 2 + gap, mid, 0), 90.0
        first = i == 0
        opts = {"sink": "1" if (_on(sink, "sink") and (len(sd) == 1 or i == 1)) else "0",
                "stove": "1" if (_on(hob, "hob") and first) else "0",
                "chimney": "1" if (_on(chimney, "chimney") and first) else "0",
                "uppers": "1" if _on(wall_units, "wall_units") else "0", "loft": "1" if _on(loft, "loft") else "0",
                "tall": ("right" if lay == "straight" else "left") if (_on(tall_unit, "tall_unit") and
                                                                       i == len(sd) - 1 and w >= 1800) else "",
                "garage": "1" if (_on(garage, "garage") and first) else "0", "ceiling": ceil}
        kit = interior.build("kitchen_run", w, dp, H, opts)
        pl = FreeCAD.Placement(Vector(p.x, p.y, (rz or 0.0) + (15.0 if interior._has_floor(d, rname) else 0.0)),
                               FreeCAD.Rotation(Vector(0, 0, 1), rot))
        mat = interior.materials(d, finish_color)
        lbl = _free_label(d, "%s %s" % (name or "Kitchen", side))
        asm, lbl, kids = interior.make_assembly(d, "kitchen_run", kit, pl, lbl, {"room": rname, "side": side,
                                                                                 "width": w}, mat,
                                                "%s x %s x %s" % (fl(w), fl(dp), fl(H)), "Furniture")
        interior._clear_wall(d, asm, -SIDE_DIR[side])
        made.append((lbl, side, w, opts))
    res = {"id": made[0][0], "ids": [m[0] for m in made]}
    feats = []
    for lbl, side, w, o in made:
        f = [k for k in ("sink", "stove", "chimney", "garage") if o[k] == "1"] + (["tall unit"] if o["tall"] else [])
        feats.append("%s run %s on the %s wall%s" % (lbl, fl(w), side, (" (" + ", ".join(
            x.replace("stove", "hob") for x in f) + ")") if f else ""))
    res["summary"] = "%s modular kitchen in %s, counter %s high x %s deep: %s%s%s" % (
        layout.upper() if len(str(layout)) == 1 else str(layout).capitalize(), rname, fl(H), fl(dp), "; ".join(feats),
        "; wall units from %s" % fl(H + 600) if _on(wall_units, "wall_units") else "",
        "; loft to %s" % fl(ceil) if _on(loft, "loft") else "")
    if _on(elevation, "elevation"):
        e = interior_elevation.__wrapped__(room=rname, walls=made[0][1])
        res["elevation"] = e["id"]
        res["summary"] += "; elevation sheet %s" % e["id"]
    return res


# ------------------------------------------------------------------ interior items

ITEMS = ("pooja_unit", "ceiling_fan", "ac_indoor", "ac_outdoor", "curtains", "blinds", "indian_wc", "shoe_rack",
         "crockery_unit", "dressing_table", "loft", "swing", "wall_panelling")


@tool("interior_item", "Indian interior items as part assemblies: pooja_unit, ceiling_fan (hung from the ceiling), "
      "ac_indoor (at 2.2 m), ac_outdoor, curtains, blinds, indian_wc, shoe_rack, crockery_unit, dressing_table, loft "
      "(at 2.1 m), swing (jhula, to the ceiling), wall_panelling; placed like furniture (room + against or at)")
def interior_item(kind, room=None, against=None, along=None, at=None, facing=None, width=None, depth=None, height=None,
                  elevation=None, color=None, name=None, plan_only=False):
    k = str(kind).strip().lower().replace(" ", "_").replace("-", "_")
    k = interior.ALIASES.get(k, k)
    if k not in ITEMS:
        _fail("unknown item %r" % kind, "items: " + ", ".join(ITEMS) + " (other furniture: use furniture)")
    if k in ("ceiling_fan", "swing") and room is None and at is None:
        _fail("%s needs room= (centre of the room) or at='x,y'" % k)
    return interior.furniture.__wrapped__(kind=k, room=room, against=against, along=along, at=at, facing=facing,
                                          width=width, depth=depth, height=height, elevation=elevation, color=color,
                                          name=name, plan_only=plan_only)


# ------------------------------------------------------------------ wall edits

def _wire_pts(wl):
    b = getattr(wl, "Base", None)
    if b is None or Draft.getType(b) != "Wire":
        _fail("%s is not drawn from a line" % wl.Label, "only walls made by wall/walls_from_* can be merged or split")
    return [b.Placement.multVec(v) for v in b.Points], b


@tool("wall_edit", "Edit walls: action=merge (two walls meeting end to end become one), split (one wall into two at "
      "at='x,y'), niche (recess into a face), arch (arched opening through), add (pilaster/box onto the wall); "
      "width, height, depth, sill, side")
def wall_edit(action, walls, at=None, width="600mm", height="900mm", depth="100mm", sill="900mm", side="left",
              name=None):
    d = _doc()
    act = str(action).strip().lower()
    if act not in ("merge", "split", "niche", "arch", "add"):
        _fail("unknown action %r" % action, "merge, split, niche, arch or add")
    ws = _walls(d, walls)
    if act == "merge":
        if len(ws) != 2:
            _fail("merge takes two walls", "walls='Wall,Wall001'")
        (pa, ba), (pb, bb_) = _wire_pts(ws[0]), _wire_pts(ws[1])
        if ba.Closed or bb_.Closed:
            _fail("closed walls cannot be merged")
        A, B = ws
        for k in ("Width", "Height"):
            if abs(getattr(A, k).Value - getattr(B, k).Value) > 1:
                _fail("the walls differ in %s (%s vs %s)" % (k.lower(), fl(getattr(A, k).Value), fl(getattr(B, k).Value)),
                      "make them equal first (set_prop)")
        if A.Align != B.Align:
            _fail("the walls are aligned differently (%s vs %s)" % (A.Align, B.Align))
        joins = [(pa, pb), (pa, pb[::-1]), (pa[::-1], pb), (pa[::-1], pb[::-1])]
        hit = next(((x, y) for x, y in joins if (x[-1] - y[0]).Length < 5), None)
        if hit is None:
            _fail("%s and %s do not meet end to end" % (A.Label, B.Label), "their ends must touch (within 5 mm)")
        pts = hit[0] + hit[1][1:]
        if len(pts) >= 3:
            u, v = pts[len(hit[0]) - 1] - pts[len(hit[0]) - 2], pts[len(hit[0])] - pts[len(hit[0]) - 1]
            if u.Length > 0 and v.Length > 0 and u.getAngle(v) < 1e-3:
                del pts[len(hit[0]) - 1]
        z = pa[0].z
        with _guard(d):
            for w in [o for o in d.Objects if Draft.getType(o) == "Window" and B in (o.Hosts or [])]:
                w.Hosts = [A if h is B else h for h in w.Hosts]
            ba.Placement = FreeCAD.Placement()
            ba.Points = [Vector(p.x, p.y, z) for p in pts]
            d.removeObject(B.Name)
            d.removeObject(bb_.Name)
            d.recompute()
            if A.Shape.isNull() or not A.Shape.isValid():
                _fail("the merged wall is invalid")
        return {"id": A.Label, "summary": "Merged %s into %s: %d point line, %s long" % (
            B.Label, A.Label, len(pts), fl(sum((q - p).Length for p, q in zip(pts, pts[1:]))))}
    if len(ws) != 1:
        _fail("%s takes one wall" % act)
    wl = ws[0]
    if at is None:
        _fail("give at='x,y' (a point on the wall line)")
    p = units.point(at)
    segs = _segments(wl)
    i = min(range(len(segs)), key=lambda j: _plan_dist(segs[j], p))
    if _plan_dist(segs[i], p) > wl.Width.Value + 300:
        _fail("at is %s from %s" % (fl(_plan_dist(segs[i], p)), wl.Label), "give a point on the wall line")
    p0, p1 = segs[i]
    if act == "split":
        pts, base = _wire_pts(wl)
        if base.Closed:
            _fail("cannot split a closed wall ring at one point", "split an open wall")
        s = _along(segs[i], p)
        L = (p1 - p0).Length
        if not 1 < s < L - 1:
            _fail("the split point must lie inside a segment, not at a corner")
        q = p0 + _dir(p0, p1) * s
        first, second = pts[:i + 1] + [q], [q] + pts[i + 1:]
        z = pts[0].z
        with _guard(d):
            base.Placement = FreeCAD.Placement()
            base.Points = [Vector(v.x, v.y, z) for v in first]
            al = {"Left": "right", "Right": "left"}.get(wl.Align, "center")
            r = _make_wall([Vector(v.x, v.y, 0) for v in second], "%fmm" % wl.Width.Value, wl.Height.Value, al, False,
                           _parent_level(wl), z, name)
            nw = d.getObjectsByLabel(r["id"])[0]
            d.recompute()
            for w in [o for o in d.Objects if Draft.getType(o) == "Window" and wl in (o.Hosts or [])]:
                c = w.Shape.BoundBox.Center
                if Part.Wire(Part.makePolygon(first)).distToShape(Part.Vertex(Vector(c.x, c.y, z)))[0] > \
                        Part.Wire(Part.makePolygon(second)).distToShape(Part.Vertex(Vector(c.x, c.y, z)))[0]:
                    w.Hosts = [nw if h is wl else h for h in w.Hosts]
            d.recompute()
        return {"id": wl.Label, "ids": [wl.Label, nw.Label], "summary": "Split %s at (%s, %s): %s keeps %d point%s, "
                "%s takes the rest" % (wl.Label, fl(q.x), fl(q.y), wl.Label, len(first), "s", nw.Label)}
    w, h, dp, sl = units.length(width), units.length(height), units.length(depth), units.length(sill)
    if min(w, h) <= 0:
        _fail("width and height must be above 0")
    dd = _dir(p0, p1)
    nl = Vector(-dd.y, dd.x, 0)
    off = _along(segs[i], p) - w / 2.0
    t0, t1, zm, hg = _extent(wl, p0, p1, off, w)
    if sl + h > hg + 1:
        _fail("top at %s is above the %s wall" % (fl(sl + h), fl(hg)))
    left = str(side).strip().lower() != "right"
    base = Vector(p0.x, p0.y, 0) + dd * off
    if act == "add":
        tf = t1 if left else t0
        prism = Part.makeBox(w, dp, h, Vector(0, 0 if left else -dp, 0))
        what = "pilaster"
    elif act == "niche":
        if dp >= t1 - t0:
            _fail("niche depth %s goes through the %s wall" % (fl(dp), fl(t1 - t0)), "use action=arch for an opening")
        tf = t1 - dp if left else t0
        prism = Part.makeBox(w, dp, h)
        what = "niche"
    else:
        tf = t0 - 10
        rect = Part.makeBox(w, t1 - t0 + 20, max(1.0, h - w / 2.0))
        cyl = Part.makeCylinder(w / 2.0, t1 - t0 + 20, Vector(w / 2.0, 0, h - w / 2.0), Vector(0, 1, 0))
        prism = rect.fuse(cyl).removeSplitter()
        what = "arched opening"
    m = FreeCAD.Matrix()
    m.A11, m.A21, m.A12, m.A22 = dd.x, dd.y, nl.x, nl.y
    prism = prism.transformGeometry(m)
    prism.translate(base + nl * tf + Vector(0, 0, zm + (sl if act != "add" else 0.0)))
    with _guard(d):
        po = d.addObject("Part::Feature", "WallEdit")
        po.Shape = prism
        po.Label = _free_label(d, "%s %s" % (wl.Label, what))
        _tag(po, "void" if act != "add" else "pilaster")
        _hide(po)
        before = wl.Shape.Volume
        if act == "add":
            wl.Additions = list(wl.Additions) + [po]
        else:
            wl.Subtractions = list(wl.Subtractions) + [po]
        d.recompute()
        ch = wl.Shape.Volume - before
        if abs(ch) < 1.0 or not wl.Shape.isValid():
            _fail("%s did not change" % wl.Label, "check at= lies on the wall and side=left/right")
    return {"id": wl.Label, "summary": "%s %s x %s%s in %s at (%s, %s)%s; wall volume %s%s" % (
        what.capitalize(), fl(w), fl(h), (" x %s deep" % fl(dp)) if act != "arch" else "", wl.Label, fl(p.x), fl(p.y),
        " sill %s" % fl(sl) if act != "add" else "", "+" if ch > 0 else "-", units.fmt_volume(abs(ch))), "part": po.Label}


# ------------------------------------------------------------------ wall layers

def _layers(v):
    out = []
    for part in re.split(r"[,;]", str(v)):
        if not part.strip():
            continue
        if ":" not in part:
            _fail("layer %r needs material:thickness" % part.strip(), "e.g. layers='plaster:12mm, brick:230mm, "
                                                                      "plaster:12mm' (outside to inside)")
        m, t = part.split(":", 1)
        th = units.length(t.strip())
        if th <= 0:
            _fail("layer %s must be thicker than 0" % m.strip())
        out.append((m.strip(), th))
    if not out:
        _fail("no layers given")
    return out


@tool("wall_layers", "Wall build-up and named wall types: layers='plaster:12mm, brick:230mm, plaster:12mm' (outside "
      "to inside) as type=<name> on walls (or 'all'); the wall becomes their total thickness; takeoff lists each "
      "layer's volume; type alone reuses a saved type")
def wall_layers(walls, layers=None, type=None):
    d = _doc()
    ws = _walls(d, walls)
    mms = {o.Label: o for o in d.Objects if Draft.getType(o) == "MultiMaterial"}
    if layers is None:
        if not type or type not in mms:
            _fail("give layers=, or type= of a saved wall type", "saved types: %s" % (", ".join(mms) or "none"))
        mm = mms[type]
        lay = [(m.Label if m else "layer", t) for m, t in zip(mm.Materials, mm.Thicknesses)]
    else:
        lay = _layers(layers)
        tname = type or "+".join("%s %s" % (m, int(round(t))) for m, t in lay)[:60]
        mm = mms.get(tname)
    with _guard(d):
        if layers is not None:
            mats = []
            for m, _t in lay:
                ex = next((o for o in d.Objects if Draft.getType(o) == "Material" and o.Label == m), None)
                mats.append(ex or Arch.makeMaterial(name=m))
                mats[-1].Label = m
            if mm is None:
                mm = Arch.makeMultiMaterial()
                mm.Label = tname
            mm.Names = [m for m, _t in lay]
            mm.Materials = mats
            mm.Thicknesses = [t for _m, t in lay]
        total = sum(t for _m, t in lay)
        for w in ws:
            w.Material = mm
            w.Width = total
        d.recompute()
        bad = [w.Label for w in ws if w.Shape.isNull() or not w.Shape.isValid()]
        if bad:
            _fail("walls broke with the new thickness: %s" % ", ".join(bad), "check openings fit a %s wall" % fl(total))
    return {"id": mm.Label, "summary": "Wall type %s (%s = %s) on %d wall%s" % (
        mm.Label, " + ".join("%s %s" % (m, fl(t)) for m, t in lay), fl(total), len(ws), "" if len(ws) == 1 else "s"),
            "thickness": fl(total)}


# ------------------------------------------------------------------ renovation phases

PHASES = {"existing": (0.6, 0.6, 0.6), "demolish": (0.85, 0.15, 0.1), "new": None}


@tool("phase", "Renovation phases: mark refs as existing, demolish or new (colour + AIPhase); plan=1 draws a phase "
      "plan sheet (existing grey, demolish red dashed, new solid); refs omitted lists what is in each phase")
def phase(refs=None, phase=None, plan=False, cut_height="1.2m"):
    d = _doc()
    if refs is not None:
        if phase is None or str(phase).lower() not in PHASES:
            _fail("give phase=existing, demolish or new")
        ph = str(phase).lower()
        objs = [_obj(r) for r in _list(refs)]
        for o in objs:
            if "AIPhase" not in o.PropertiesList:
                o.addProperty("App::PropertyString", "AIPhase", "AI", "renovation phase")
            o.AIPhase = ph
            col = PHASES[ph]
            vo = getattr(o, "ViewObject", None)
            if vo is not None and col is not None and "ShapeColor" in vo.PropertiesList:
                vo.ShapeColor = col
                if ph == "demolish":
                    vo.Transparency = 60
    groups = {}
    for o in d.Objects:
        if "AIPhase" in o.PropertiesList:
            groups.setdefault(o.AIPhase, []).append(o)
    if not groups:
        _fail("nothing is phased yet", "phase refs='Wall,Wall001' phase=existing")
    res = {"id": ", ".join(o.Label for o in groups.get(str(phase).lower(), [])[:1]) or "phases",
           "phases": {k: [o.Label for o in v][:20] for k, v in groups.items()}}
    s = "Phases: " + "; ".join("%s %d" % (k, len(v)) for k, v in sorted(groups.items()))
    if refs is not None:
        s = "Marked %d object(s) %s. " % (len(_list(refs)), phase) + s
    if _on(plan, "plan"):
        from .drawings import _cut
        walls = [o for o in d.Objects if Draft.getType(o) == "Wall" and not o.Shape.isNull()]
        if not walls:
            _fail("no walls for a phase plan")
        z = min(w.Shape.BoundBox.ZMin for w in walls) + units.length(cut_height)
        bb = FreeCAD.BoundBox()
        for w in walls:
            bb.add(w.Shape.BoundBox)
        grp, sh = _sheet_new(d, "Phase plan", max(bb.XLength, bb.YLength) / 70.0)
        o = Vector(bb.XMin, bb.YMin, 0)
        from .sheetpage import paint
        for w in walls:
            ph = getattr(w, "AIPhase", "new")
            for f in _cut([w], z):
                pts = [Vector(v.Point.x, v.Point.y, 0) - o for v in f.OuterWire.OrderedVertexes]
                if ph == "demolish":
                    sh.line(pts, (0.85, 0.15, 0.1), 2.0, dashed=True, closed=True, label="demolish")
                else:
                    g = f.copy()
                    g.translate(Vector(0, 0, -g.BoundBox.ZMin) - o + sh.off)
                    fo = d.addObject("Part::Feature", "PhaseCut")
                    fo.Shape = g
                    paint(fo, fill=(0.7, 0.7, 0.7) if ph == "existing" else (0.2, 0.2, 0.22), line=(0.1, 0.1, 0.1))
                    fo.Label = "phase %s" % ph
                    sh.add(fo)
        sh.text(["LEGEND", "grey = existing to remain", "red dashed = to demolish", "dark = new"],
                Vector(bb.XLength + sh.txt * 3, bb.YLength, 0), sh.txt * 0.9, label="legend ")
        sh.frame(FreeCAD.BoundBox(0, 0, 0, bb.XLength + sh.txt * 20, bb.YLength, 0), "Phase plan",
                 "Renovation phases, cut at %s" % fl(units.length(cut_height)))
        res["pages"] = _pages(d, [grp], "Phase plan")
        res["sheet"] = grp.Label
        s += "; phase plan %s" % grp.Label
    res["summary"] = s
    return res


# ------------------------------------------------------------------ trusses

TRUSSES = ("king_post", "queen_post", "howe", "pratt", "fink")


def _truss_members(kind, L, R, n):
    def top(x):
        return R * (1 - abs(2.0 * x / L - 1))
    m = [((0, 0), (L, 0)), ((0, 0), (L / 2, R)), ((L / 2, R), (L, 0))]
    if kind == "king_post":
        m += [((L / 2, 0), (L / 2, R)), ((L / 2, 0), (L / 4, top(L / 4))), ((L / 2, 0), (3 * L / 4, top(3 * L / 4)))]
    elif kind == "queen_post":
        for x in (L / 3, 2 * L / 3):
            m.append(((x, 0), (x, top(x))))
        m += [((L / 3, top(L / 3)), (2 * L / 3, top(2 * L / 3))), ((L / 3, 0), (L / 6, top(L / 6))),
              ((2 * L / 3, 0), (5 * L / 6, top(5 * L / 6)))]
    elif kind == "fink":
        m += [((L / 3, 0), (L / 4, top(L / 4))), ((L / 3, 0), (L / 2, R)), ((2 * L / 3, 0), (L / 2, R)),
              ((2 * L / 3, 0), (3 * L / 4, top(3 * L / 4)))]
    else:
        xs = [L * i / n for i in range(n + 1)]
        for x in xs[1:-1]:
            m.append(((x, 0), (x, top(x))))
        for i in range(n):
            a, b = xs[i], xs[i + 1]
            up = (kind == "howe") == (b <= L / 2 + 1e-6)
            p, q = ((a, 0), (b, top(b))) if up else ((a, top(a)), (b, 0))
            if p[1] > 0 or q[1] > 0:
                m.append((p, q))
    return m


@tool("truss", "Roof trusses for sheds and large spans: span start->end, kind (king_post, queen_post, howe, pratt, "
      "fink), rise or pitch, count + spacing (repeated sideways), member size, elevation/level, purlins; members "
      "and total length reported")
def truss(start, end, kind="fink", rise=None, pitch=None, count=1, spacing="3m", member="100x50mm", panels=6,
          elevation=None, level=None, purlins=False, name=None):
    d = _doc()
    k = str(kind).strip().lower().replace(" ", "_").replace("-", "_")
    if k not in TRUSSES:
        _fail("unknown kind %r" % kind, "kinds: " + ", ".join(TRUSSES))
    a, b = units.point(start), units.point(end)
    L = Vector(b.x - a.x, b.y - a.y, 0).Length
    if L < 1000:
        _fail("span %s is too short for a truss" % fl(L))
    if rise is not None:
        R = units.length(rise)
    elif pitch is not None:
        R = L / 2 * math.tan(math.radians(units.angle(pitch, ratio=True)))
    else:
        R = L / 4.0
    if not 0 < R < L:
        _fail("rise must be above 0 and below the span")
    n = int(_num(panels, "panels", 2, 40))
    if n % 2:
        n += 1
    cnt = int(_num(count, "count", 1, 100))
    sp = units.length(spacing)
    mw, md = _size2(member, "member")
    lv, lz, lh = _level(level)
    z0 = units.length(elevation) if elevation is not None else ((lz + lh) if lv is not None else a.z)
    mem = _truss_members(k, L, R, n)
    u = _dir(a, b)
    nrm = Vector(-u.y, u.x, 0)
    ang = math.degrees(math.atan2(u.y, u.x))
    parts, total = [], 0.0
    for (x0, y0), (x1, y1) in mem:
        ln = math.hypot(x1 - x0, y1 - y0)
        if ln < 1:
            continue
        bx = Part.makeBox(ln, mw, md, Vector(0, -mw / 2, -md / 2))
        bx.rotate(Vector(0, 0, 0), Vector(0, 1, 0), -math.degrees(math.atan2(y1 - y0, x1 - x0)))
        bx.translate(Vector(x0, 0, y0))
        parts.append(bx)
        total += ln
    one = Part.makeCompound(parts)
    one.rotate(Vector(0, 0, 0), Vector(0, 0, 1), ang)
    one.translate(Vector(a.x, a.y, z0))
    shapes = [one.translated(nrm * (sp * i)) for i in range(cnt)]
    plen = 0.0
    if _on(purlins, "purlins") and cnt > 1:
        npur = max(2, int(math.hypot(L / 2, R) / 1200.0) + 1)
        for side in (0, 1):
            for j in range(npur):
                f = j / float(npur - 1) * 0.95
                x = (L / 2) * f if side == 0 else L - (L / 2) * f
                zz = R * (1 - abs(2.0 * x / L - 1)) + md
                p = Vector(a.x, a.y, z0 + zz) + u * x
                pb = Part.makeBox(mw, sp * (cnt - 1) + 2 * mw, md, Vector(-mw / 2, -mw, 0))
                pb.rotate(Vector(0, 0, 0), Vector(0, 0, 1), ang)
                pb.translate(p)
                shapes.append(pb)
                plen += sp * (cnt - 1)
    with _guard(d):
        s_, lbl = _mk(d, Part.makeCompound(shapes), name, "Truss", "Member", "truss", "steel", (0.45, 0.45, 0.5), lv)
        d.recompute()
        if s_.Shape.isNull() or not s_.Shape.isValid():
            _fail("the truss came out invalid")
    return {"id": lbl, "summary": "%d %s truss%s, span %s, rise %s (pitch %s), %d members of %s each (%s per truss)%s, "
            "bottom chord at %s%s" % (cnt, k.replace("_", " "), "es" if cnt > 1 else "", fl(L), fl(R),
                                      units.fmt_angle(math.degrees(math.atan2(R, L / 2))), len(parts),
                                      "%sx%s" % (fl(mw), fl(md)), fl(total), " @ %s" % fl(sp) if cnt > 1 else "", fl(z0),
                                      "; purlins %s" % fl(plen) if plen else ""), "members": len(parts) * cnt,
            "length": fl(total * cnt + plen)}


NAME = "label for the new object (default automatic); refused if taken"
DOCS = {
    "push_pull": {"ref": "object label: a solid (box, wall, slab, column, any Part solid) or a flat shape (rectangle "
                         "with face, plan room) which becomes a solid", "distance": "how far: positive pulls out (adds), "
                  "negative pushes in (cuts); units ok, e.g. 500mm, -2ft", "face": "which face: top, bottom, north, "
                  "south, east, west, +x/-x/+y/-y, or Face3 (1-based); a flat shape's only face needs none",
                  "at": "or a point 'x,y,z' on/near the face (the nearest face is used)", "name": NAME + " (flat shapes "
                  "and generic solids only; walls/slabs/boxes keep their label)",
                  "result": "walls/slabs/roofs get an Addition/Subtraction; Part boxes change size; other solids "
                            "become a Fuse/Cut that keeps the old label",
                  "example": "push_pull ref=Slab face=north distance=600mm"},
    "ref_image": {"file": "path of a PNG/JPEG/GIF/BMP image or a PDF", "page": "PDF page number (default 1)",
                  "at": "model point where p1 lands (or the image's lower-left corner without p1), default 0,0",
                  "p1": "pixel 'x,y' of a known point on the image, counted from the top-left",
                  "p2": "pixel 'x,y' of a second point; with distance this fixes the scale (best method)",
                  "distance": "real distance between p1 and p2, e.g. 9m or 30ft",
                  "width": "or the real width of the whole image", "scale": "or the drawing scale, e.g. 1:100, with dpi",
                  "dpi": "scan resolution for scale=; for a PDF the render resolution (default 150)",
                  "rotation": "turn of the image about its anchor, e.g. 90deg", "opacity": "0-100 (default 50) in the GUI",
                  "lock": "true (default): placement read-only and not selectable, so tracing never moves it",
                  "elevation": "height of the image plane, default -10mm (just under the plan)", "name": NAME,
                  "example": "ref_image file=~/Downloads/plan.pdf p1=210,1650 p2=2190,1650 distance=12m"},
    "massing": {"plot": "plot outline 'x,y; ...' or a label; default the terrain's plot",
                "setbacks": "required: per side from your bylaw, e.g. 'front:3m,rear:2m,side:1.5m' (or all:0); also "
                            "north/south/east/west keys", "fsi": "FSI/FAR allowed (e.g. 1.75): floors stop when the "
                "built-up reaches fsi x plot area (the last floor may be smaller)", "coverage": "max ground coverage %, "
                "shrinks the floor plate", "height": "height limit (required unless floors)", "floors": "max floors",
                "floor_height": "floor-to-floor, default 3m", "front": "which edge is the front: edge number or "
                "north/south/east/west (default the gate edge or the south edge)",
                "rules_file": "JSON with any of setbacks, fsi, coverage, height and a 'source' naming the bylaw",
                "name": NAME, "source": "no limits are built in: every limit comes from the call or the rules file",
                "example": "massing setbacks='front:3m,rear:1.5m,side:1m' fsi=1.75 coverage=60 height=15m"},
    "bylaw_check": {"rules": "nbc2016 (default) or overrides 'kitchen_area:4.5, stair_width:900mm' (keys: "
                             "habitable_area, habitable_area_other, habitable_width, habitable_height, kitchen_area, "
                             "kitchen_width, kitchen_height, bath_area, bath_width, wc_area, wc_width, bath_wc_area, "
                             "bath_wc_width, bath_height, window_ratio, stair_width, riser_max, tread_min; areas m2, "
                             "lengths m)",
                    "rules_file": "JSON {'source': 'GHMC building rules 2012', 'rules': {...}, 'fsi':, 'coverage':, "
                                  "'setbacks':, 'max_height':, 'units_count':, 'parking_per_unit':}",
                    "source": "defaults: commonly cited NBC 2016 Vol.1 Part 3 values (room 9.5/7.5 m2, width 2.4 m, "
                              "height 2.75 m; kitchen 5.0 m2 x 1.8 m; bath 1.8 m2, WC 1.1 m2, bath+WC 2.8 m2; windows "
                              "1/10 floor; stairs 1.0 m wide, riser 190, tread 250). Check the edition; the local "
                              "development control rules prevail and must be given for FSI, coverage, setbacks, height "
                              "and parking (none are assumed)",
                    "rooms": "classified by name: bedroom/living/hall/dining/study = habitable, kitchen, bath, WC, "
                             "toilet (= bath + WC, Indian usage); store, passage, balcony, pooja are not checked",
                    "fsi": "FSI limit to check", "coverage": "coverage % limit", "setbacks": "'front:3m,rear:2m,"
                    "side:1.5m'", "max_height": "building height limit above ground", "units_count": "dwelling units",
                    "parking_per_unit": "bays per unit (with units_count)", "front": "front edge for setbacks",
                    "example": "bylaw_check rules='window_ratio:1/6' fsi=1.5 setbacks='front:3m,rear:1.5m,side:1m'"},
    "vastu_check": {"north": "true north as an angle from the model's +Y toward +X (east), default from site_setup "
                             "else 0", "entrance": "main door label, or a zone (N, NE...); default a door named "
                    "main/entrance/front, else the widest outside door", "rules": "override the zone table: "
                    "'kitchen:SE NW / NE C' (preferred / avoid); items: entrance, kitchen, master, pooja, toilet, "
                    "living, staircase, overhead tank, sump, slope", "grid": "true (default) draws the 3x3 zone grid "
                    "(group 'Vastu grid')", "level": "only rooms on this level",
                    "source": VASTU_SRC + ". Rooms are matched by name (pooja, kitchen, master, toilet/bath, living)",
                    "example": "vastu_check north=10deg"},
    "submission_drawing": {"owner": "owner's name for the title block", "architect": "architect's name",
                           "plot_no": "plot number", "survey_no": "survey number", "address": "site address",
                           "architect_reg": "Council of Architecture registration no.", "authority": "sanctioning "
                           "authority (e.g. GHMC)", "road_width": "abutting road width drawn on the site plan",
                           "front": "front edge for setbacks", "fsi": "FSI limit for the area statement",
                           "coverage": "coverage % limit", "setbacks": "setback limits 'front:3m,...'",
                           "sheets": "any of site, location, plans (plan+elevations+section), area, schedules, title "
                                     "(default all)",
                           "needs": "walls built and a plot (terrain plot=...)",
                           "example": "submission_drawing owner='K. Rao' architect='A. Mehta' plot_no=42 "
                                      "survey_no=118/2 road_width=9m fsi=1.75"},
    "wall_sweep": {"kind": "chajja (sunshade over each window), cornice (wall top), plinth_band (wall base), "
                           "drip_mould, band (mid height or z=), skirting (inside room=), coping (on wall tops)",
                   "walls": "wall labels (default all walls)", "windows": "chajja: window labels (default all)",
                   "room": "skirting: the room", "points": "or any path 'x,y; x,y' (centred on it at z)",
                   "projection": "how far it sticks out (chajja 600, cornice 300, band 75, plinth 50, skirting 12, "
                                 "coping overhang 50 mm by default)", "height": "section height/thickness (chajja 100 "
                   "at the wall tapering, cornice 150, skirting 100, coping 75 mm)", "z": "base height override",
                   "lintel": "chajja: gap above the window head for the lintel, default 150mm",
                   "extend": "chajja: past each side of the window, default 150mm", "material": "material name",
                   "name": NAME, "example": "wall_sweep kind=chajja projection=600mm"},
    "cost_estimate": {"rates": "YOUR rates, 'key:rate/unit; ...'. Keys: concrete (or concrete slab/column/beam/"
                               "stair/footing/roof), masonry, brick, mortar, plaster, flooring, floor tile, wall tile, "
                               "paint, door, window, glazing, railing, steel (kg, from rebar), a wall-layer material, "
                               "furniture kinds (sofa...) or furniture; units m3, m2, m, nos, kg, sqft, cft",
                      "rates_file": "CSV item,rate,unit or JSON {item: 'rate/unit', 'source': ...}",
                      "extra": "lump sums 'Electrical:150000; Plumbing:120000'", "contingency": "% on the subtotal",
                      "tax": "% (e.g. GST) on subtotal + contingency", "source": "where the rates come from, printed "
                      "on the estimate (e.g. 'CPWD DSR 2023')", "currency": "label, default Rs",
                      "csv_path": "where to write the CSV (default beside the model)",
                      "rates_note": "no rates are built in: take them from CPWD DSR, your state SOR or quotes",
                      "example": "cost_estimate rates='concrete:7500/m3; brick:9/nos; plaster:350/m2; flooring:1200/m2; "
                                 "paint:180/m2; door:12000/nos; window:9000/nos' contingency=5% source='CPWD DSR 2023'"},
    "door_window_edit": {"ref": "door or window label", "width": "new width", "height": "new height",
                         "sill": "new sill above the wall base", "offset": "new near-edge distance from the segment "
                         "start", "slide": "or move along the wall by this much (negative = back)",
                         "kind": "door, glass_door, french, sliding, sliding4, casement, casement1, ventilator "
                                 "(600x450 at 2.1 m unless sized), fixed, sash, awning",
                         "flip": "hinge (hinges to the other jamb), swing (opens to the other side) or both",
                         "grill": "1 adds MS safety bars in the opening, 0 removes them",
                         "example": "door_window_edit ref=W3 kind=sliding width=1.5m slide=300mm grill=1"},
    "footing": {"columns": "column labels or all (isolated/combined)", "kind": "isolated, combined (one footing under "
                "the given columns) or strip (under walls)", "size": "isolated: A x B; combined: A = extension past "
                "the end columns, B = width (default 1.2m x 1.2m - take sizes from the structural design)",
                "thickness": "footing depth, default 450mm", "depth": "bottom of footing below ground, default 1.5m",
                "pcc": "PCC bed under it, default 100mm (0 = none)", "walls": "strip: wall labels (default all)",
                "width": "strip width (default 3 x wall thickness, min 600)", "plinth_beam": "true: beams PB1.. "
                "between neighbouring columns", "beam_size": "plinth beam size, default 230x450mm",
                "plinth": "plinth beam top above ground, default 450mm", "name": "mark prefix (default F)",
                "example": "footing columns=all size=1.5m x 1.5m depth=1.8m"},
    "rebar_slab_footing": {"host": "slab, footing, beam (box, unrotated) or round column label",
                           "kind": "slab (bottom mesh), footing (mesh with legs up), L, U, bent (cranked, every other "
                                   "bar), helical (round column)",
                           "diameter": "bar diameter, default 10mm", "spacing": "centre-to-centre spacing (helical: "
                           "pitch), default 150mm", "cover": "clear cover (defaults: slab 20, footing 50, beam 25, "
                           "column 40 mm - typical IS 456 values, set yours)", "direction": "both (default), x or y",
                           "top": "slab: 1 adds a top mesh", "dist_diameter": "second-direction bar diameter",
                           "dist_spacing": "second-direction spacing", "legs": "leg length of footing/L/U bars "
                           "(default the depth inside the cover)", "bend_at": "bent bars: crank at this fraction of "
                           "the span from each end (default 0.2)", "mark": "bar mark (default R1, R2...)",
                           "example": "rebar_slab_footing host=Slab kind=slab diameter=10mm spacing=150mm top=1"},
    "bbs": {"refs": "only these members, bar labels or marks (default all bars: rebar and rebar_slab_footing)",
            "csv_path": "CSV path (default beside the model)", "density": "steel density kg/m3, default 7850",
            "method": "cut length = centreline less bend deductions 1d per 45 deg (IS 2502 practice); "
                      "weight = d2/162 kg per m",
            "example": "bbs"},
    "ramp": {"start": "bottom (or top with down=1) 'x,y'", "rise": "height to climb, or level=",
             "direction": "+x, -y, north, 30deg...", "kind": "accessible (defaults 1:12, landing 1.5 m every 9 m run, "
             "1.2 m wide, rails at 900) or car (1:8, 3.5 m wide, kerbs)", "slope": "override, e.g. 1:15",
             "width": "clear width", "max_run": "longest run between landings", "landing": "landing length",
             "down": "1: the ramp falls from start (e.g. to a basement)", "level": "climb this level's height from "
             "its elevation", "railing": "handrails (accessible) / kerbs (car), default on", "name": NAME,
             "source": "accessible: %s; car: %s" % (RAMP_SRC["accessible"], RAMP_SRC["car"]),
             "example": "ramp start=2m,-3m rise=450mm direction=+x"},
    "lift": {"at": "shaft centre 'x,y'", "car": "car inside size, default 1100x1400mm (8-passenger class)",
             "shaft": "clear shaft size (default car + 800 x car + 600; take the lift maker's drawing)",
             "wall": "shaft wall, default 200mm", "pit": "pit below the lowest level, default 1.5m",
             "overrun": "headroom above the top floor, default 4.2m", "machine_room": "1 adds a machine room on top",
             "door_side": "landing door side north/south/east/west", "door_width": "default 900mm",
             "lobby": "lobby depth marked in front of the door on each level (0 = none)", "name": NAME,
             "example": "lift at=6m,4m car=1100x1400mm door_side=south"},
    "water_tank": {"kind": "overhead, sump, septic or rwh", "occupants": "people served",
                   "capacity": "litres instead of occupants", "lpcd": "litres per person per day (default 135, IS 1172 "
                   "/ NBC Part 9)", "days": "storage days (overhead 1, sump 1.5 by default)", "at": "'x,y' (or 'x,y,z'"
                   " for overhead); overhead defaults to the SW corner of the roof; others need at",
                   "depth": "water depth (overhead 1.2 m, sump/septic 1.5 m, rwh 2 m)", "rainfall": "rwh: design "
                   "storm depth for your town, e.g. 50mm", "roof_area": "rwh: m2 (default the footprint)",
                   "runoff": "rwh runoff coefficient, default 0.8", "desludge_years": "septic: default 2",
                   "sludge_lpy": "septic sludge L/person/year, default 30 (assumed)", "connect": "1: pumping main "
                   "between the sump and the overhead tank", "name": NAME, "source": TANK_SRC,
                   "example": "water_tank kind=overhead occupants=5"},
    "facade_element": {"kind": "fins, louvres, jaali, cladding or pergola", "wall": "wall label (its outside face)",
                       "segment": "wall segment (default 0)", "points": "or a line 'x,y; x,y' along the face",
                       "outline": "pergola: plan rectangle 'x,y; ...'", "side": "inside to use the wall's inner face; "
                       "with points: left/right of the line", "spacing": "fins/louvres/jaali spacing, pergola rafter "
                       "spacing, cladding joint width", "size": "member WxD (fins 50x300, louvres 25x150, jaali bars "
                       "40x40, pergola 75x200) or cladding panel WxH (600x1200)", "depth": "jaali/cladding thickness",
                       "height": "default the wall height (pergola 2.7 m)", "z": "base height", "gap": "gap off the "
                       "wall face", "material": "material name", "name": NAME,
                       "example": "facade_element kind=fins wall=Wall segment=0 spacing=600mm size=50x300mm"},
    "interior_elevation": {"room": "room name", "walls": "all or north,south,east,west",
                           "dado": "tiled height '2.1m', a band '850mm-1450mm', or 0; default wet rooms 2.1 m, "
                                   "kitchen 850-1450, others none", "tile": "wall tile WxH, default 300x600mm",
                           "height": "wall height (default the room's)",
                           "example": "interior_elevation room=Kitchen walls=north"},
    "flooring_layout": {"room": "room name", "tile": "tile WxL, default 600x600mm (planks e.g. 600x150mm)",
                        "joint": "joint width, default 3mm", "pattern": "straight, diagonal, brick or herringbone",
                        "start": "centre (default), corner or a point 'x,y' for the first tile corner",
                        "border": "border band width along the walls", "border_tile": "border tile length for the "
                        "count (default 600)", "inlay": "centre inlay size WxL", "wastage": "% added to the count, "
                        "default 5%", "name": NAME,
                        "example": "flooring_layout room=Living tile=800x800mm pattern=diagonal border=150mm"},
    "terrain_contours": {"points": "survey levels 'x,y,level; ...' (x,y mm unless units; level in z_unit)",
                         "contours": "'100: x,y; x,y | 101: x,y; ...' or JSON [{z, points}]",
                         "z_unit": "unit of bare levels, default m", "datum": "level that becomes model z 0 "
                         "(default the lowest)", "thickness": "ground solid below the lowest level, default 1m",
                         "pad": "building pad outline 'x,y; ...' or footprint", "pad_level": "pad level (default "
                         "the average ground under it, balancing cut and fill)", "drape": "path 'x,y; x,y' drawn on "
                         "the ground", "name": NAME,
                         "example": "terrain_contours points='0,0,100; 30m,0,99; 30m,40m,97.5; 0,40m,98.2' pad=footprint"},
    "site_setup": {"location": "city (hyderabad, chennai...) or 'lat,lon'", "true_north": "angle of true north from "
                   "the model's +Y toward east (the plan's own north arrow stays as drawn)",
                   "address": "street address", "city": "city", "country": "country", "postal_code": "PIN code",
                   "survey_no": "survey number", "plot_no": "plot number", "owner": "owner's name",
                   "elevation": "site elevation above sea level", "example": "site_setup location=hyderabad "
                   "true_north=12deg plot_no=42 survey_no=118/2"},
    "design_option": {"action": "create, switch, compare, list or delete", "option": "option name (A, B...)",
                      "set": "option set name, default Options", "refs": "create: labels that make up this option",
                      "copy_from": "create: copy another option's objects as the start (hidden until switch)",
                      "example": "design_option action=create option=B copy_from=A"},
    "modular_kitchen": {"room": "kitchen room", "layout": "straight, L, U or parallel", "sides": "walls to use "
                        "(default straight north; L north,east; U west,north,east; parallel north,south)",
                        "counter_height": "default 850mm", "depth": "base depth, default 600mm", "sink": "sink on the "
                        "second run (straight: the only run)", "hob": "hob on the first run", "chimney": "chimney "
                        "over the hob", "wall_units": "wall units from counter + 600", "loft": "loft above them to the "
                        "ceiling", "tall_unit": "600 tall unit at the end of the last run", "garage": "appliance "
                        "garage on the counter", "finish_color": "shutter colour (name or #hex)",
                        "elevation": "1 adds the elevation sheet of the first run's wall", "name": "label prefix",
                        "example": "modular_kitchen room=Kitchen layout=L finish_color=#e8e2d6"},
    "interior_item": {"kind": "pooja_unit (mandir), ceiling_fan, ac_indoor, ac_outdoor, curtains, blinds, indian_wc, "
                              "shoe_rack, crockery_unit, dressing_table, loft, swing (jhula), wall_panelling",
                      "room": "room name (fans and swings go to its centre)", "against": "north/south/east/west wall "
                      "of the room", "along": "distance along that wall", "at": "or centre 'x,y'", "facing": "the "
                      "way the front faces", "width": "override width", "depth": "override depth",
                      "height": "override height (swing: default the room height)", "elevation": "bottom height "
                      "(defaults: ac_indoor 2.2 m, loft 2.1 m, blinds 0.9 m, fan hangs from the ceiling)",
                      "color": "main colour", "name": NAME, "plan_only": "1 draws only the plan symbol",
                      "example": "interior_item kind=pooja_unit room=Pooja against=east"},
    "wall_edit": {"action": "merge, split, niche, arch or add", "walls": "wall label(s); merge takes two",
                  "at": "point on the wall line (split point, or centre of the niche/arch/pilaster)",
                  "width": "niche/arch/pilaster width, default 600mm", "height": "default 900mm (arch: to the crown)",
                  "depth": "niche depth or pilaster projection, default 100mm", "sill": "bottom of niche/arch above "
                  "the wall base, default 900mm", "side": "left or right of the wall's drawing direction",
                  "name": "split: label of the new second wall",
                  "example": "wall_edit action=niche walls=Wall at=3m,0 width=900mm height=1.2m depth=100mm"},
    "wall_layers": {"walls": "wall labels or all", "layers": "'material:thickness, ...' outside to inside",
                    "type": "name of the wall type (saved; give it alone to reuse)",
                    "example": "wall_layers walls=all layers='plaster:12mm, brick:230mm, plaster:12mm' type=EXT-254"},
    "phase": {"refs": "labels to mark (omit to list)", "phase": "existing, demolish or new",
              "plan": "1 draws the phase plan sheet", "cut_height": "plan cut height, default 1.2m",
              "example": "phase refs='Wall001' phase=demolish plan=1"},
    "truss": {"start": "one support 'x,y'", "end": "other support (span = start to end)", "kind": "king_post, "
              "queen_post, howe, pratt or fink", "rise": "apex height above the bottom chord (default span/4)",
              "pitch": "or roof pitch, 22deg or 1:3", "count": "number of trusses, repeated to the left of "
              "start->end", "spacing": "truss spacing, default 3m", "member": "member size WxD, default 100x50mm",
              "panels": "howe/pratt panels (even), default 6", "elevation": "bottom chord height (default the "
              "level top)", "level": "storey label", "purlins": "1 adds purlins across the trusses", "name": NAME,
              "example": "truss start=0,0 end=12m,0 kind=howe pitch=20deg count=5 spacing=3m purlins=1"},
}
