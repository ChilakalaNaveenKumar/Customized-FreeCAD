"""render: a photoreal picture of the model through Blender (Cycles, GPU). The visible model is exported as a mesh
with its colours and material hints (glass, metal, fabric, wood...), Blender adds sun and sky, a ground, and a camera
copied from the FreeCAD view (current, iso, front, inside a room, or the dollhouse) and renders a PNG."""
import glob
import json
import math
import os
import random
import re
import shutil
import struct
import subprocess
import tempfile
import time
import zlib

import FreeCAD
from FreeCAD import Vector

from ..registry import ToolFailed, doc as _doc, tool

BLENDER = ["/Applications/Blender.app/Contents/MacOS/Blender", "/opt/homebrew/bin/blender"]
HINTS = (("glass-fibre", "plastic"), ("glass fibre", "plastic"), ("fibreglass", "plastic"), ("glass", "glass"), ("mirror", "mirror"), ("chrome", "metal"), ("stainless", "metal"), ("steel", "metal"),
         ("aluminium", "metal"), ("brass", "metal"), ("gold", "metal"), ("copper", "metal"), ("tin", "metal"),
         ("magnet", "metal"), ("led", "emit"), ("glow", "emit"), ("fabric", "fabric"), ("linen", "fabric"),
         ("greige", "fabric"), ("velvet", "fabric"), ("wood", "wood"), ("oak", "wood"), ("walnut", "wood"),
         ("teak", "wood"), ("maple", "wood"), ("pine", "wood"), ("marble", "stone"), ("quartz", "stone"),
         ("granite", "stone"), ("tile", "tile"), ("ceramic", "tile"), ("carbon", "carbon"), ("rubber", "rubber"),
         ("plastic", "plastic"), ("nylon", "plastic"), ("mould", "plastic"))


def _blender():
    for b in BLENDER:
        if os.path.exists(b):
            return b
    raise ToolFailed("Blender is not installed", "install it: brew install --cask blender")


_ELEC = ((r"\b(fr-?4|solder ?mask|pcb|board outline)\b", "soldermask"), (r"\b(trace|pour)\b", "soldermask"),
         (r"\b(enig|copper pads?|pads?)\b", "pad"), (r"\b(hasl|vias?|pins?|pin header|leads?)\b", "tin"),
         (r"\bsilk ?screen\b|\bsilk\b", "silk"), (r"\b(epoxy|qfn|soic|tssop|lqfp|bga|sot-?\d*|ic|chip)\b", "epoxy"),
         (r"\b(capacitor|ceramic|mlcc)\b", "ceramic"))


def _elec_hint(txt, rgb, bb):
    """Electronics look from names (pcb tool labels, KiCad imports) and, for thin parts, from colour."""
    for pat, h in _ELEC:
        if re.search(pat, txt):
            return h
    small = bb is not None and max(bb.XLength, bb.YLength, bb.ZLength) < 100
    if small and re.match(r"^[a-z]{1,3}\d+\b", txt.strip().split("  ")[-1].strip()):      # footprint bodies: R1, C3, U2 ...
        if max(rgb) < 0.25:
            return "epoxy"
        if rgb[0] > rgb[2] + 0.15:
            return "ceramic"
    r, g, b = rgb[:3]
    if bb is not None and bb.ZLength < 3.5 and max(bb.XLength, bb.YLength) < 600:
        if g > 0.25 and g > 1.5 * r and g > 1.2 * b:
            return "soldermask"
        if r > 0.7 and 0.45 < g < 0.75 and b < 0.35:
            return "pad"
    return None


def _hint(o, rgb, transparency):
    txt = " ".join(str(getattr(o, p, "")) for p in ("AIMaterial", "AIPart", "Label")).lower()
    if transparency >= 50:
        return "glass"
    sh = getattr(o, "Shape", None)
    eh = _elec_hint(txt, rgb, sh.BoundBox if sh is not None and not sh.isNull() else None)
    if eh:
        return eh
    for k, v in HINTS:
        if k in txt:
            return v
    import Draft
    t = Draft.getType(o)
    if t == "Window":
        return "frame"
    return "matte"


_DRAFT_2D = ("Wire", "Rectangle", "Circle", "Ellipse", "Polygon", "BSpline", "BezCurve", "Point", "Text", "DraftText",
             "Dimension", "LinearDimension", "AngularDimension", "Label", "ShapeString", "Hatch", "Arc", "Fillet")
_DRAWING_GROUP = re.compile(r"sheet|drawing|floor ?plan|annotation|ceiling plan|elevation|title block|blocks", re.I)
LAST_EXPORT = {}


def _is_drawing(o, sh):
    """2D drawing content (sheets, plan symbols, texts, dimensions) that belongs to the drawings, not the scene."""
    import Draft
    if sh.Solids:
        return False
    if Draft.getType(o) in _DRAFT_2D or o.isDerivedFrom("Part::Part2DObject"):
        return True
    seen, stack = set(), list(o.InList)
    while stack:
        g = stack.pop()
        if g.Name in seen:
            continue
        seen.add(g.Name)
        if g.isDerivedFrom("App::DocumentObjectGroup") and (_DRAWING_GROUP.search(g.Label) or
                                                             _DRAWING_GROUP.search(g.Name)):
            return True
        stack += [x for x in g.InList if x.isDerivedFrom("App::DocumentObjectGroup")]
    return False


def _pieces(sh):
    """Each solid of a compound on its own (plus loose faces), so tiny pads/legs keep their own mesh."""
    if len(sh.Solids) <= 1:
        return [sh]
    out = list(sh.Solids)
    inside = set()
    for so in out:
        for f in so.Faces:
            inside.add(f.hashCode())
    loose = [f for f in sh.Faces if f.hashCode() not in inside]
    if loose:
        out.append(Part_compound(loose))
    return out


def Part_compound(faces):
    import Part
    return Part.makeCompound(faces)


def lin(x):
    """Display (sRGB) colour channel -> linear, as Blender's colour inputs expect."""
    x = max(0.0, min(1.0, float(x)))
    return x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4


def _tol(piece, floor):
    dia = piece.BoundBox.DiagonalLength
    edges = [e.Length for e in piece.Edges[:400] if e.Length > 1e-7]
    small = min(edges) if edges else dia
    return max(floor, min(dia / 600.0, 10.0, max(small / 3.0, dia / 3000.0)))   # finer: curves stay round


class _LinkLook:
    """A link seen as its target for colours, textures and materials, under the link's own name (so each link
    is its own mesh)."""

    def __init__(self, link, src):
        self._src, self.Name, self.Label = src, link.Name, link.Label

    def __getattr__(self, k):
        return getattr(self._src, k)


def _mesh_objects(d, skip_covers):
    """(name, vertices, triangles, colour, hint) per solid and colour of every visible object."""
    import Part
    import Draft as _D
    from .. import view3d
    skipped, cands = {}, []

    def skip(why):
        skipped[why] = skipped.get(why, 0) + 1
    for o in d.Objects:
        vo = getattr(o, "ViewObject", None)
        src = None
        if o.TypeId == "App::Link":
            # a link (a repeated floor's contents, an instanced furniture part) has no Shape of its own: take the
            # linked shape at the link's placement; colour and material come from what it links to
            src = o.getLinkedObject(True)
            if src is None or src is o or src.TypeId in ("App::DocumentObjectGroup", "App::Part") or \
                    "Shape" not in src.PropertiesList:
                continue
            try:
                sh = Part.getShape(o)
            except Exception:
                continue
        else:
            sh = getattr(o, "Shape", None)
        if sh is None or sh.isNull() or not sh.Faces:
            continue
        if vo is None:
            # headless (walkthrough): no view state, so skip what Arch/Draft would hide (bases, cut tools)
            if FreeCAD.GuiUp or not o.Visibility or _used_inside(o):
                continue
        elif not vo.Visibility:
            continue
        if o.TypeId in ("App::Part", "App::Plane", "App::Line", "App::Origin", "App::DocumentObjectGroup"):
            continue
        if _D.getType(o) in ("BuildingPart", "Building", "Site", "Floor", "Space", "SectionPlane"):
            continue  # containers carry a copy of everything inside them (for IFC): rendering it doubles the house
        if skip_covers and view3d.covers(o):
            skip("roof/ceiling off")
            continue
        if _is_drawing(o, sh):
            skip("2D drawing content")
            continue
        par = o.getParentGeoFeatureGroup() if hasattr(o, "getParentGeoFeatureGroup") else None
        if par is not None and par.TypeId == "App::Part" and par.ViewObject is not None and not par.ViewObject.Visibility:
            continue
        if _asset_of(o) is not None:
            skip("library asset (its original file is rendered)")
            continue
        if src is not None:
            cands.append((_LinkLook(o, src), getattr(src, "ViewObject", None) or vo, sh, par))
        else:
            cands.append((o, vo, sh, par))
    scene = FreeCAD.BoundBox()
    for o, _vo, sh, _p in cands:
        scene.add(sh.BoundBox)
    sdia = scene.DiagonalLength if scene.isValid() else 0.0
    floor = 0.005 if sdia < STUDIO_MAX * 1.7 else 0.05
    out = []
    nparts = nfaces = nobj = 0
    for o, vo, sh, par in cands:
        if "AIHardware" in o.PropertiesList and o.AIHardware and sh.BoundBox.DiagonalLength < 0.002 * sdia:
            skip("hardware under 0.2% of the scene")
            continue  # bond pads etc. on a whole house add nothing to a picture
        pl = par.Placement if par is not None and par.TypeId == "App::Part" else FreeCAD.Placement()
        own = tuple(o.AIColor)[:3] if "AIColor" in o.PropertiesList else (0.8, 0.8, 0.8)
        base = tuple(getattr(vo, "ShapeColor", own))
        dc = list(getattr(vo, "DiffuseColor", []) or [])
        paint, phint = _face_paint(o, len(sh.Faces))
        cols = dc if len(dc) == len(sh.Faces) else (paint or [base] * len(sh.Faces))
        if re.match(r"^(trace|pour)\b", o.Label.lower()):
            mask = _board_mask(o)
            if mask:
                cols = [tuple(min(1.0, c * 1.25 + 0.03) for c in mask)] * len(sh.Faces)
        tr = getattr(vo, "Transparency", 0) or 0
        bbk = sh.BoundBox
        fp = (round(bbk.XMin, 3), round(bbk.YMin, 3), round(bbk.ZMin, 3), round(bbk.XMax, 3), round(bbk.YMax, 3),
              round(bbk.ZMax, 3), str(sh.Placement), str(pl), tuple(tuple(c[:3]) for c in cols[:64]), tr,
              getattr(o, "AITexture", ""), getattr(o, "AIRenderMaterial", ""), floor, len(sh.Faces))
        hit = _MESH.get((d.Name, o.Name))
        if hit is not None and hit[0] == fp:
            out += hit[1]
            nparts += hit[2]
            nfaces += len(sh.Faces)
            nobj += 1
            continue
        mine = []
        fcol = {f.hashCode(): c for f, c in zip(sh.Faces, cols)}
        pieces = _pieces(sh)
        for piece in pieces:
            groups = {}
            for f in piece.Faces:
                c = fcol.get(f.hashCode(), cols[0] if cols else base)
                groups.setdefault(tuple(round(x, 3) for x in c[:3]), []).append(f)
            tol = _tol(piece, floor)
            for c, faces in groups.items():
                comp = Part.makeCompound(faces)
                comp.Placement = pl   # the faces already carry the object's own placement; add only the parent's
                try:
                    v, t = comp.tessellate(tol)
                except Exception:
                    continue
                if not t:
                    continue
                if getattr(o, "AITexture", ""):
                    hint = "tx" + o.Name
                elif getattr(o, "AIRenderMaterial", ""):
                    hint = "rm" + o.Name
                else:
                    hint = phint.get(c) or _hint(o, c, tr)
                mine.append((o.Name, v, t, c, hint))
        _MESH[(d.Name, o.Name)] = (fp, mine, len(pieces))
        out += mine
        nparts += len(pieces)
        nfaces += len(sh.Faces)
        nobj += 1
    live, names = set(FreeCAD.listDocuments()), {o.Name for o in d.Objects}
    for k in [k for k in _MESH if k[0] not in live or (k[0] == d.Name and k[1] not in names)]:
        del _MESH[k]   # meshes of deleted objects (a rebuilt piece gets new parts) and closed models
    LAST_EXPORT.clear()
    LAST_EXPORT.update({"objects": nobj, "parts": nparts, "faces": nfaces, "meshes": len(out),
                        "skipped": skipped})
    return out


def fidelity(imported=None):
    """'exported N of M parts; skipped K (reasons)' for the last export (+ what Blender imported)."""
    e = LAST_EXPORT
    if not e:
        return ""
    k = sum(e["skipped"].values())
    txt = "exported %d of %d parts (%d solids/shells, %d faces) as %d meshes" % (
        e["objects"], e["objects"] + k, e["parts"], e["faces"], e["meshes"])
    if k:
        txt += "; skipped %d (%s)" % (k, ", ".join("%d %s" % (n, w) for w, n in sorted(e["skipped"].items())))
    if imported is not None:
        txt += "; Blender imported %d of %d meshes" % (imported, e["meshes"])
    return txt


_MESH = {}  # (doc, object) -> (fingerprint, meshes): a live update re-meshes only what changed


def _board_mask(o):
    for g in o.InList:
        for x in getattr(g, "Group", []) or []:
            if x.Label.lower().startswith("board outline"):
                vo = getattr(x, "ViewObject", None)
                if vo is not None:
                    return tuple(vo.ShapeColor)[:3]
                return tuple(x.AIColor)[:3] if "AIColor" in x.PropertiesList else (0.05, 0.4, 0.15)
    return None


def _face_paint(o, n):
    """Per-face colours + {colour: hint} from AIFacePaint (entourage): {"palette": [[r,g,b,hint]], "faces": [i]}."""
    raw = getattr(o, "AIFacePaint", "") if "AIFacePaint" in o.PropertiesList else ""
    if not raw:
        return None, {}
    try:
        fp = json.loads(raw)
        pal = [tuple(round(float(x), 3) for x in c[:3]) for c in fp["palette"]]
        cols = [pal[i] for i in fp["faces"]]
    except (ValueError, KeyError, IndexError, TypeError):
        return None, {}
    if len(cols) != n:
        return None, {}
    return cols, {pal[i]: c[3] for i, c in enumerate(fp["palette"]) if len(c) > 3 and c[3]}


def _used_inside(o):
    """True when another object builds from o (Arch base, subtraction, extrusion source)."""
    for x in o.InList:
        for prop in ("Base", "Subtractions", "Additions", "Tool", "Source"):
            v = getattr(x, prop, None)
            if v is o or (isinstance(v, (list, tuple)) and o in v):
                return True
    return False


# ------------------------------------------------------------------ textures, lights, sun

TEX_DIR = os.path.join(tempfile.gettempdir(), "aibridge_textures")


def _png(path, w, h, px):
    raw = b"".join(b"\x00" + bytes(px[y * w * 3:(y + 1) * w * 3]) for y in range(h))

    def chunk(t, data):
        return struct.pack(">I", len(data)) + t + data + struct.pack(">I", zlib.crc32(t + data) & 0xffffffff)
    with open(path, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) +
                chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b""))


def _noise(seed, g):
    """Tileable value noise on a g x g grid -> f(x, y) in 0..1 for x, y in 0..256."""
    r = random.Random(seed)
    grid = [[r.random() for _ in range(g)] for _ in range(g)]
    c = 256.0 / g

    def f(x, y):
        gx, gy = x / c, y / c
        i, j = int(gx) % g, int(gy) % g
        fx, fy = gx - int(gx), gy - int(gy)
        fx, fy = fx * fx * (3 - 2 * fx), fy * fy * (3 - 2 * fy)
        a = grid[j][i] + (grid[j][(i + 1) % g] - grid[j][i]) * fx
        b = grid[(j + 1) % g][i] + (grid[(j + 1) % g][(i + 1) % g] - grid[(j + 1) % g][i]) * fx
        return a + (b - a) * fy
    return f


def _pixel(name, x, y, n1, n2):
    a, b = n1(x, y), n2(x, y)
    if name == "brick":
        row = y // 32
        xo = (x + (64 if row % 2 else 0)) % 128
        if y % 32 < 4 or xo < 4:
            return (0.78, 0.76, 0.72)
        k = 0.8 + 0.3 * a + 0.1 * b
        return (0.62 * k, 0.29 * k, 0.19 * k)
    if name in ("tile", "terracotta"):
        if x % 128 < 3 or y % 128 < 3:
            return (0.7, 0.68, 0.64)
        base = (0.9, 0.88, 0.84) if name == "tile" else (0.78, 0.42, 0.26)
        k = 0.94 + 0.08 * a
        return tuple(c * k for c in base)
    if name == "wood":
        if y % 64 < 2:
            return (0.3, 0.2, 0.12)
        gr = 0.5 + 0.5 * math.sin((y + 10 * a) * 0.55 + x * 0.01)
        k = 0.82 + 0.18 * gr + 0.08 * b
        return (0.6 * k, 0.42 * k, 0.26 * k)
    if name == "stone":
        k = 0.55 + 0.25 * a + 0.12 * b
        return (k, k * 0.97, k * 0.92)
    if name == "grass":
        k = 0.65 + 0.5 * b
        return (0.22 * k, 0.45 * k, 0.16 * k)
    if name == "concrete":
        k = 0.58 + 0.08 * a + 0.06 * b
        return (k, k, k * 0.98)
    v = abs(math.sin((x + y * 0.5) / 22.0 + 5 * a))
    k = 0.6 if v < 0.06 else 0.93 - 0.05 * b
    return (k, k, k * 0.98)


def texture_file(name):
    """Built-in texture image (generated once, 256 px, tileable)."""
    os.makedirs(TEX_DIR, exist_ok=True)
    path = os.path.join(TEX_DIR, name + ".png")
    if not os.path.exists(path):
        n1, n2 = _noise(hash(name) & 0xffff, 8), _noise((hash(name) >> 3) & 0xffff, 32)
        px = bytearray()
        for y in range(256):
            for x in range(256):
                px += bytes(int(max(0.0, min(1.0, c)) * 255) for c in _pixel(name, x, y, n1, n2))
        tmp = path + ".tmp"
        _png(tmp, 256, 256, px)
        os.replace(tmp, path)
    return path


def _asset_of(o):
    """The placed library asset (with a full-detail file) this object belongs to, or None."""
    p = o
    for _ in range(8):
        p = p.getParentGeoFeatureGroup() if hasattr(p, "getParentGeoFeatureGroup") else None
        if p is None:
            return None
        if getattr(p, "AIAssetFile", ""):
            return p
    return None


def _assets(d, k=1.0):
    """[{path, m}] for placed library assets: m = 4x4 rows (metres x k) taking the file into the scene."""
    out = []
    for o in d.Objects:
        path = getattr(o, "AIAssetFile", "")
        if not path or not os.path.exists(path):
            continue
        vo = getattr(o, "ViewObject", None)
        if vo is not None and not vo.Visibility:
            continue
        sh = [float(v) for v in (getattr(o, "AIAssetShift", "") or "0,0,0").split(",")]
        f = float(getattr(o, "AIAssetScale", 1.0) or 1.0)
        t = FreeCAD.Matrix(); t.move(FreeCAD.Vector(*sh))
        sc = FreeCAD.Matrix(); sc.scale(f, f, f)
        pm = o.getGlobalPlacement().toMatrix()
        pm.A14 /= 1000.0; pm.A24 /= 1000.0; pm.A34 /= 1000.0
        kk = FreeCAD.Matrix(); kk.scale(k, k, k)
        m = kk.multiply(pm.multiply(sc.multiply(t)))
        a = m.A
        out.append({"path": path, "name": o.Label, "m": [list(a[i * 4:i * 4 + 4]) for i in range(4)],
                    "figure": getattr(o, "AIKind", "") == "person"})
    return out


def _maps(path):
    """Roughness / normal images that sit next to a library colour image."""
    folder, out = os.path.dirname(path), {}
    for key, pats in (("rough", ("*_rough_*", "*Roughness*")), ("normal", ("*_nor_gl_*", "*NormalGL*"))):
        for pat in pats:
            hit = sorted(f for f in glob.glob(os.path.join(folder, pat))
                         if f.lower().endswith((".jpg", ".png")))
            if hit:
                out[key] = hit[0]
                break
    return out


def _textures(d):
    """{material hint: {path, size m, hint}} for objects with AITexture (missing files are skipped)."""
    out = {}
    for o in d.Objects:
        key = getattr(o, "AITexture", "")
        if not key:
            continue
        path = texture_file(key[8:]) if key.startswith("builtin:") else key
        if not os.path.exists(path):
            continue
        vo = getattr(o, "ViewObject", None)
        c = tuple(getattr(vo, "ShapeColor", (0.8, 0.8, 0.8)))
        out["tx" + o.Name] = {"path": path, "size": max(getattr(o, "AITextureSize", 1000.0), 1.0) / 1000.0,
                              "hint": _hint(o, c, getattr(vo, "Transparency", 0) or 0)}
        if not key.startswith("builtin:"):
            out["tx" + o.Name].update(_maps(path))
    return out


FIXTURE_W = {"downlight": 10.0, "pendant": 40.0, "fan": 20.0, "room": 20.0}


def _rcp_lights(d):
    """Fixtures drawn on reflected ceiling plan sheets, moved back from the sheet onto the model's ceilings."""
    import Draft
    from . import finish
    rooms = finish.rooms(d)
    if not rooms:
        return []
    rb = FreeCAD.BoundBox()
    for pts, _z, _h in rooms.values():
        for q in pts:
            rb.add(q)
    out = []
    for g in d.Objects:
        if g.TypeId != "App::DocumentObjectGroup" or not g.Label.startswith("Reflected ceiling plan"):
            continue
        sb = FreeCAD.BoundBox()
        for o in g.Group:
            if o.Label.startswith("room outline") and not o.Shape.isNull():
                sb.add(o.Shape.BoundBox)
        if not sb.isValid():
            continue
        off = Vector(sb.XMin - rb.XMin, sb.YMin - rb.YMin, 0)
        for o in g.Group:
            kind = {"downlight": "downlight", "pendant": "pendant", "ceiling fan": "fan", "light": "room"}.get(
                re.sub(r"\d{3}$", "", o.Label))
            if kind is None or Draft.getType(o) != "Circle":
                continue
            c = o.Placement.Base - off
            if any(math.hypot(c.x - L["xy"][0], c.y - L["xy"][1]) < 50 for L in out):
                continue
            z, top = 0.0, 2700.0
            for pts, rz, rh in rooms.values():
                if finish.inside(pts, c):
                    z, top = rz or 0.0, rh or 2700.0
            out.append({"xy": (c.x, c.y), "pos": [c.x / 1000.0, c.y / 1000.0, (z + top - 60) / 1000.0],
                        "kind": kind, "watts": FIXTURE_W[kind], "kelvin": 3000.0})
    return out


def _lights(d, rooms_fallback):
    """Light fixtures (light_fixture objects, reflected ceiling plan symbols); else one per room when asked."""
    out = []
    for o in d.Objects:
        if "AILight" not in o.PropertiesList:
            continue
        vo = getattr(o, "ViewObject", None)
        if not o.Visibility or (vo is not None and not vo.Visibility):
            continue
        p = o.AILightPoint
        out.append({"pos": [p.x / 1000.0, p.y / 1000.0, p.z / 1000.0], "kind": o.AILight, "watts": o.AILightWatts,
                    "kelvin": o.AILightKelvin})
    out += _rcp_lights(d)
    if not out and rooms_fallback:
        from . import finish
        for k, (pts, z, hh) in finish.rooms(d).items():
            out.append({"pos": [sum(q.x for q in pts) / len(pts) / 1000.0, sum(q.y for q in pts) / len(pts) / 1000.0,
                                ((z or 0) + (hh or 2700) - 150) / 1000.0], "kind": "room", "watts": 70.0 / 3.5,
                        "kelvin": 4000.0})
    for L in out:
        L.pop("xy", None)
    return out


def _sun(d, location=None, date=None, time_=None):
    """Sun from the call (location/date/time), else the one sun_study saved, else None (the default sun)."""
    from .bimx import sun_from_args
    if location is not None:
        return sun_from_args(location, date, time_)
    if date is not None or time_ is not None:
        raise ToolFailed("date/time need a location", "add location=Hyderabad (or 'lat,lon')")
    from . import finish
    return finish._meta(d, "AISun") if d is not None else None


VIEWS = ("current", "iso", "front", "rear", "left", "right", "top", "inside", "dollhouse", "camera")
QUALITIES = ("draft", "final")


def _parse_size(size):
    t = str(size).lower().replace(" ", "")
    try:
        if t.isdigit():   # one number is the width; keep a 3:2 picture
            w, h = int(t), int(t) * 2 // 3
        else:
            w, h = [int(x) for x in t.split("x")]
    except ValueError:
        raise ToolFailed("size must look like '1600x1000' (or one number for the width), got %r" % (size,),
                         "e.g. size=1600x1000 or size=1200")
    if not (16 <= w <= 8000 and 16 <= h <= 8000):
        raise ToolFailed("size %dx%d is out of range" % (w, h), "each side 16-8000 px")
    return w, h


def _check_view(view):
    v = str(view).lower()
    if v not in VIEWS:
        raise ToolFailed("unknown view %r" % view, ", ".join(VIEWS))
    return v


def _write_obj(meshes, path, k=1.0):
    """OBJ in metres (x k for small scenes) + MTL; material names carry the hint so Blender can make glass, metal..."""
    mtl = path[:-4] + ".mtl"
    mats = {}
    with open(path, "w") as f:
        f.write("mtllib %s\n" % os.path.basename(mtl))
        base = 1
        for i, (name, v, t, c, hint) in enumerate(meshes):
            mname = "%s__%02x%02x%02x" % (hint, int(c[0] * 255), int(c[1] * 255), int(c[2] * 255))
            mats[mname] = c
            f.write("o %s_%d\nusemtl %s\n" % (name, i, mname))
            for p in v:
                f.write("v %.6f %.6f %.6f\n" % (p.x * k / 1000.0, p.y * k / 1000.0, p.z * k / 1000.0))
            for a, b, cc in t:
                f.write("f %d %d %d\n" % (a + base, b + base, cc + base))
            base += len(v)
    with open(mtl, "w") as f:
        for m, c in mats.items():
            k = [lin(x) for x in c[:3]]   # FreeCAD colours are display values; Blender reads Kd as linear light
            f.write("newmtl %s\nKd %.4f %.4f %.4f\nd 1.0\n\n" % (m, k[0], k[1], k[2]))
    return len(mats)


def _camera(view, room):
    """Camera of the FreeCAD view for the requested shot (the user's own view is put back afterwards)."""
    import FreeCADGui as Gui
    from .. import view3d
    v = Gui.ActiveDocument.ActiveView
    cam0, type0 = v.getCamera(), v.getCameraType()
    d = FreeCAD.ActiveDocument
    try:
        if view == "inside":
            view3d.place_inside(v, d, room)
        elif view in ("iso", "dollhouse"):
            if v.getCameraType() != "Perspective":
                v.setCameraType("Perspective")
            v.viewIsometric()
            v.fitAll()
        elif view in ("front", "rear", "left", "right", "top"):
            if v.getCameraType() != "Perspective":
                v.setCameraType("Perspective")
            getattr(v, {"front": "viewFront", "rear": "viewRear", "left": "viewLeft", "right": "viewRight",
                        "top": "viewTop"}[view])()
            v.fitAll()
        if view not in ("current", "inside"):
            from .observe import _frame
            objs = [o for o in d.Objects if getattr(o, "ViewObject", None) is not None and o.ViewObject.Visibility
                    and getattr(o, "Shape", None) is not None and not o.Shape.isNull() and o.Shape.Faces
                    and o.TypeId not in ("App::Plane", "App::Line") and "AIPart" not in o.PropertiesList
                    and not (view == "dollhouse" and view3d.covers(o))]
            objs += [o for o in d.Objects if o.TypeId == "App::Part" and "AIKind" in o.PropertiesList]
            if objs:
                _frame(v, objs, v.getSize()[0] / float(max(v.getSize()[1], 1)))   # tight on the model
        node = v.getCameraNode()
        pos = node.position.getValue().getValue()
        q = node.orientation.getValue().getValue()      # x, y, z, w
        persp = v.getCameraType() == "Perspective"
        cam = {"pos": [c / 1000.0 for c in pos], "quat": [q[3], q[0], q[1], q[2]], "persp": persp}
        if persp:
            cam["angle"] = node.heightAngle.getValue()
        else:
            cam["ortho"] = node.height.getValue() / 1000.0
        cam["aspect"] = v.getSize()[0] / float(max(v.getSize()[1], 1))
        return cam
    finally:
        if view != "current":
            v.setCameraType(type0)
            v.setCamera(cam0)


COMMON = r"""
import bpy, json, sys, math, os
from mathutils import Vector as V
def bsdf(m):
    m.use_nodes = True
    return [n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED"][0]
ROUGH = {"matte": 0.75, "frame": 0.45, "fabric": 0.9, "wood": 0.55, "stone": 0.2, "tile": 0.25, "carbon": 0.35,
         "rubber": 0.9, "plastic": 0.4, "metal": 0.25, "glass": 0.02, "mirror": 0.02, "carpaint": 0.2,
         "foliage": 0.7, "skin": 0.5, "soldermask": 0.28, "pad": 0.18, "tin": 0.22, "epoxy": 0.45, "silk": 0.75,
         "ceramic": 0.35}
ELEC = {"pad": ((1.0, 0.77, 0.36), 1.0), "tin": ((0.86, 0.86, 0.88), 1.0), "epoxy": ((0.03, 0.03, 0.035), 0.0),
        "silk": ((0.95, 0.95, 0.92), 0.0)}
def k2rgb(k):
    t = k / 100.0
    r = 255.0 if t <= 66 else 329.698727446 * ((t - 60) ** -0.1332047592)
    g = 99.4708025861 * math.log(t) - 161.1195681661 if t <= 66 else 288.1221695283 * ((t - 60) ** -0.0755148492)
    b = 255.0 if t >= 66 else (0.0 if t <= 19 else 138.5177312231 * math.log(t - 10) - 305.0447927307)
    return tuple(max(0.0, min(1.0, c / 255.0)) for c in (r, g, b))
def style(m, textures, rmats=None):
    if m.get("ai_styled") or "__" not in m.name:
        return
    hint = m.name.split("__")[0]; b = bsdf(m)
    info = textures.get(hint)
    if info:
        hint = info["hint"]
    rm = (rmats or {}).get(hint)
    if rm:
        apply_rmat(m, b, rm, info)
        m["ai_styled"] = True
        return
    def setv(k, v):
        if k in b.inputs: b.inputs[k].default_value = v
    setv("Roughness", ROUGH.get(hint, 0.6))
    if hint in ("metal", "mirror"): setv("Metallic", 1.0)
    if hint == "glass":
        setv("Transmission Weight", 1.0); setv("Transmission", 1.0); setv("IOR", 1.45)
        setv("Base Color", (0.85, 0.93, 0.96, 1))
    if hint == "emit":
        setv("Emission Color", b.inputs["Base Color"].default_value); setv("Emission Strength", 6.0)
    if hint in ("carbon", "carpaint"): setv("Coat Weight", 0.6 if hint == "carbon" else 1.0)
    if hint == "foliage": setv("Sheen Weight", 0.4)
    if hint in ELEC:
        c, mt = ELEC[hint]; setv("Base Color", c + (1,)); setv("Metallic", mt)
    if hint == "soldermask":
        setv("Coat Weight", 0.9); setv("Coat Roughness", 0.06)
    if hint == "ceramic":
        setv("Coat Weight", 0.25)
    if info:
        try:
            nt = m.node_tree
            tc = nt.nodes.new("ShaderNodeTexCoord"); mp = nt.nodes.new("ShaderNodeMapping")
            s = 1.0 / max(info["size"], 1e-3); mp.inputs["Scale"].default_value = (s, s, s)
            im = nt.nodes.new("ShaderNodeTexImage"); im.image = bpy.data.images.load(info["path"], check_existing=True)
            im.projection = "BOX"; im.projection_blend = 0.25
            nt.links.new(tc.outputs["Object"], mp.inputs["Vector"]); nt.links.new(mp.outputs["Vector"], im.inputs["Vector"])
            nt.links.new(im.outputs["Color"], b.inputs["Base Color"])
            for key in ("rough", "normal"):
                if not info.get(key): continue
                mi = nt.nodes.new("ShaderNodeTexImage"); mi.image = bpy.data.images.load(info[key], check_existing=True)
                mi.image.colorspace_settings.name = "Non-Color"; mi.projection = "BOX"; mi.projection_blend = 0.25
                nt.links.new(mp.outputs["Vector"], mi.inputs["Vector"])
                if key == "rough":
                    nt.links.new(mi.outputs["Color"], b.inputs["Roughness"])
                else:
                    nm = nt.nodes.new("ShaderNodeNormalMap"); nt.links.new(mi.outputs["Color"], nm.inputs["Color"])
                    nt.links.new(nm.outputs["Normal"], b.inputs["Normal"])
            m["ai_texture"] = info["path"]
        except Exception as e:
            print("TEXTURE FAILED", info.get("path"), e)
    m["ai_styled"] = True
def _pattern(nt, kind, scale):
    tc = nt.nodes.new("ShaderNodeTexCoord")
    if kind == "wood":
        t = nt.nodes.new("ShaderNodeTexWave"); t.inputs["Scale"].default_value = scale
        t.inputs["Distortion"].default_value = 6.0; t.inputs["Detail"].default_value = 3.0
    elif kind == "marble":
        t = nt.nodes.new("ShaderNodeTexWave"); t.inputs["Scale"].default_value = scale
        t.inputs["Distortion"].default_value = 18.0; t.inputs["Detail"].default_value = 8.0
    elif kind == "granite":
        t = nt.nodes.new("ShaderNodeTexVoronoi"); t.inputs["Scale"].default_value = scale
    else:
        t = nt.nodes.new("ShaderNodeTexNoise"); t.inputs["Scale"].default_value = scale
    nt.links.new(tc.outputs["Object"], t.inputs["Vector"])
    return t.outputs[0]
def srgb2lin(x):
    x = max(0.0, min(1.0, float(x)))
    return x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4
def apply_rmat(m, b, p, info=None):
    nt = m.node_tree
    def setv(k, v):
        if k in b.inputs: b.inputs[k].default_value = v
    c = p.get("color")
    if c: c = [srgb2lin(x) for x in c[:3]]; setv("Base Color", (c[0], c[1], c[2], 1))
    setv("Roughness", p.get("rough", 0.5)); setv("Metallic", p.get("metal", 0.0))
    if p.get("trans"):
        setv("Transmission Weight", p["trans"]); setv("IOR", p.get("ior", 1.45))
    if p.get("spec") is not None: setv("Specular IOR Level", p["spec"])
    if p.get("coat"): setv("Coat Weight", p["coat"])
    if p.get("sheen"): setv("Sheen Weight", p["sheen"])
    if p.get("aniso"): setv("Anisotropic", p["aniso"])
    if p.get("emit"):
        setv("Emission Color", tuple(c or (1, 1, 1)) + (1,)); setv("Emission Strength", p["emit"])
    pat = p.get("pattern")
    if pat and c and not info:
        c2 = [srgb2lin(x) for x in p["color2"][:3]] if p.get("color2") else [x * 0.55 for x in c]
        fac = _pattern(nt, pat, p.get("pattern_scale", 8.0))
        ramp = nt.nodes.new("ShaderNodeValToRGB")
        ramp.color_ramp.elements[0].color = (c2[0], c2[1], c2[2], 1); ramp.color_ramp.elements[1].color = (c[0], c[1], c[2], 1)
        nt.links.new(fac, ramp.inputs["Fac"]); nt.links.new(ramp.outputs["Color"], b.inputs["Base Color"])
    if p.get("bump"):
        bm = nt.nodes.new("ShaderNodeBump"); bm.inputs["Strength"].default_value = min(1.0, p["bump"])
        bm.inputs["Distance"].default_value = 0.002 + 0.01 * p["bump"]
        nt.links.new(_pattern(nt, "noise", p.get("bump_scale", 60.0)), bm.inputs["Height"])
        nt.links.new(bm.outputs["Normal"], b.inputs["Normal"])
    m["ai_rmat"] = p.get("kind", "custom")
ASSET_COLS = {}
def place_assets(items, into=None):
    # each library file is read once into a hidden collection; every placement is an instance of it
    from mathutils import Matrix
    into = into or bpy.context.scene.collection
    n = 0
    for it in items or []:
        c = ASSET_COLS.get(it["path"])
        if c is None:
            before = set(bpy.data.objects)
            try:
                bpy.ops.import_scene.gltf(filepath=it["path"])
            except Exception as e:
                print("ASSET FAILED", it["path"], e); continue
            c = bpy.data.collections.new("asset " + os.path.basename(it["path"]))
            fig = None
            for o in set(bpy.data.objects) - before:
                if o.type == "MESH" and not any(sl.material for sl in o.material_slots):
                    if fig is None:   # untextured meshes only; people keep their skin, hair and clothes
                        fig = bpy.data.materials.new("figure"); fb = bsdf(fig)
                        fb.inputs["Base Color"].default_value = (srgb2lin(0.80), srgb2lin(0.80), srgb2lin(0.78), 1); fb.inputs["Roughness"].default_value = 0.75
                    o.data.materials.clear(); o.data.materials.append(fig)
                for uc in list(o.users_collection): uc.objects.unlink(o)
                c.objects.link(o)
            ASSET_COLS[it["path"]] = c
        e = bpy.data.objects.new(it.get("name", "asset"), None)
        e.instance_type = "COLLECTION"; e.instance_collection = c
        e.matrix_world = Matrix(it["m"]); into.objects.link(e); n += 1
    return n
def apply_style(kind):
    # clay/white model, sketch (white + lines) or watercolour (pastel + soft lines) over every material
    n = 0
    for m in bpy.data.materials:
        if not m.use_nodes: continue
        bs = [x for x in m.node_tree.nodes if x.type == "BSDF_PRINCIPLED"]
        if not bs: continue
        b = bs[0]; glass = b.inputs["Transmission Weight"].default_value > 0.5
        bc = b.inputs["Base Color"]
        col = tuple(bc.default_value)[:3]
        for l in list(bc.links): m.node_tree.links.remove(l)
        if kind in ("clay", "sketch"):
            bc.default_value = (0.85, 0.85, 0.83, 1)
        else:
            gray = sum(col) / 3.0
            bc.default_value = tuple(0.55 + 0.45 * (0.5 * x + 0.5 * gray) for x in col) + (1,)
        if not glass:
            b.inputs["Roughness"].default_value = 0.85; b.inputs["Metallic"].default_value = 0.0
            if "Emission Strength" in b.inputs and kind != "watercolour": b.inputs["Emission Strength"].default_value = 0.0
        n += 1
    if kind in ("sketch", "watercolour"):
        sc = bpy.context.scene; sc.render.use_freestyle = True
        fs = sc.view_layers[0].freestyle_settings
        ls = fs.linesets[0] if len(fs.linesets) else fs.linesets.new("Lines")
        if ls.linestyle is None: ls.linestyle = bpy.data.linestyles.new("Lines")
        ls.linestyle.thickness = 1.3 if kind == "sketch" else 0.8
        ls.linestyle.color = (0.05, 0.05, 0.05) if kind == "sketch" else (0.35, 0.33, 0.3)
    return n
def apply_env(sc, world, bg, sky, sun, so, E, ground):
    # sky preset, HDRI, fog, rain and exposure from render_env (the doc's AIRenderEnv)
    nt = world.node_tree; out = [x for x in nt.nodes if x.type == "OUTPUT_WORLD"][0]
    kind = E.get("sky") or "clear"
    def unsky():
        for l in list(bg.inputs["Color"].links): nt.links.remove(l)
    if E.get("hdri"):
        unsky()
        env = nt.nodes.new("ShaderNodeTexEnvironment"); env.image = bpy.data.images.load(E["hdri"], check_existing=True)
        if E.get("rotation"):
            tc = nt.nodes.new("ShaderNodeTexCoord"); mp = nt.nodes.new("ShaderNodeMapping")
            mp.inputs["Rotation"].default_value = (0, 0, math.radians(E["rotation"]))
            nt.links.new(tc.outputs["Generated"], mp.inputs["Vector"]); nt.links.new(mp.outputs["Vector"], env.inputs["Vector"])
        nt.links.new(env.outputs["Color"], bg.inputs["Color"]); bg.inputs["Strength"].default_value = E.get("hdri_strength", 1.0)
        sun.energy *= 0.3
    elif kind == "overcast":
        unsky(); bg.inputs["Color"].default_value = (0.72, 0.75, 0.8, 1); bg.inputs["Strength"].default_value = 1.1
        sun.energy *= 0.12; sun.angle = math.radians(35)
    elif kind == "cloudy":
        mix = nt.nodes.new("ShaderNodeMix"); mix.data_type = "RGBA"; mix.inputs["Factor"].default_value = 0.55
        src = bg.inputs["Color"].links[0].from_socket if bg.inputs["Color"].links else None
        mix.inputs[6].default_value = (0.75, 0.85, 1.0, 1); mix.inputs[7].default_value = (0.8, 0.8, 0.82, 1)
        if src is not None: nt.links.new(src, mix.inputs[6])
        unsky(); nt.links.new(mix.outputs[2], bg.inputs["Color"]); bg.inputs["Strength"].default_value = 0.8
        sun.energy *= 0.5; sun.angle = math.radians(12)
    elif kind == "dusk":
        so.rotation_euler = (math.radians(4 - 90.0), 0.0, so.rotation_euler[2])
        sun.energy = 1.6; sun.color = (1.0, 0.55, 0.3); sun.angle = math.radians(4)
        if sky is not None:
            try: sky.sun_elevation = math.radians(3)
            except Exception: pass
        else:
            bg.inputs["Color"].default_value = (0.9, 0.55, 0.4, 1)
        bg.inputs["Strength"].default_value = 0.25
    elif kind == "night":
        unsky(); sun.energy = 0.0
        bg.inputs["Color"].default_value = (0.012, 0.018, 0.045, 1); bg.inputs["Strength"].default_value = 1.0
    fog = float(E.get("fog") or 0.0) + (0.15 if E.get("rain") else 0.0)
    if fog > 0:
        vs = nt.nodes.new("ShaderNodeVolumeScatter"); vs.inputs["Density"].default_value = 0.002 + 0.06 * min(fog, 1.0) ** 2
        nt.links.new(vs.outputs[0], out.inputs["Volume"])
    if E.get("rain"):
        if kind == "clear":
            unsky(); bg.inputs["Color"].default_value = (0.6, 0.63, 0.68, 1); bg.inputs["Strength"].default_value = 0.9
            sun.energy *= 0.1; sun.angle = math.radians(35)
        if ground is not None:
            gb = bsdf(ground); gb.inputs["Roughness"].default_value = 0.06
            c = gb.inputs["Base Color"].default_value; gb.inputs["Base Color"].default_value = (c[0] * 0.5, c[1] * 0.5, c[2] * 0.5, 1)
    if E.get("exposure"):
        sc.view_settings.exposure += float(E["exposure"])
    st = E.get("style")
    n = apply_style(st) if st in ("clay", "sketch", "watercolour") else 0
    if st == "sketch":
        unsky(); bg.inputs["Color"].default_value = (1, 1, 1, 1); bg.inputs["Strength"].default_value = 1.0
    return "%s%s%s%s" % (kind, " fog" if fog > 0 else "", " rain" if E.get("rain") else "", (" style=%s(%d)" % (st, n)) if n else "")
def set_camera(sc, co, cd, c, CS, w, h):
    co.location = c["pos"]; co.rotation_mode = "QUATERNION"
    if c.get("target"):
        co.rotation_quaternion = (V(c["target"]) - V(c["pos"])).to_track_quat("-Z", "Y")
    else:
        co.rotation_quaternion = c["quat"]
    cd.sensor_fit = "VERTICAL"
    if c.get("pano"):
        cd.type = "PANO"; cd.panorama_type = "EQUIRECTANGULAR"
        co.rotation_quaternion = (V((1, 0, 0))).to_track_quat("-Z", "Y") if not c.get("target") else co.rotation_quaternion
        return "panorama"
    if not c.get("persp", True):
        cd.type = "ORTHO"; cd.ortho_scale = c["ortho"]
        return "ortho"
    cd.angle_y = c.get("angle", math.radians(40))
    if not CS:
        return "perspective"
    fh = 2 * math.atan(math.tan(cd.angle_y / 2) * max(w, h) / float(h))   # angle across the larger side
    cd.sensor_fit = "AUTO"; cd.lens = (cd.sensor_width / 2.0) / math.tan(fh / 2.0)
    if CS.get("lens"): cd.lens = CS["lens"]
    done = ["lens %.0fmm" % cd.lens]
    if CS.get("two_point"):
        fwd = co.rotation_quaternion @ V((0, 0, -1))
        flat = V((fwd.x, fwd.y, 0))
        if flat.length > 1e-6:
            pitch = math.asin(max(-1.0, min(1.0, fwd.z)))
            co.rotation_quaternion = flat.to_track_quat("-Z", "Y")
            cd.shift_y = max(-1.5, min(1.5, math.tan(pitch) * cd.lens / cd.sensor_width))
            done.append("two-point")
    if CS.get("fstop"):
        cd.dof.use_dof = True; cd.dof.aperture_fstop = CS["fstop"]
        if CS.get("focus_point"): cd.dof.focus_distance = (V(CS["focus_point"]) - co.location).length
        elif CS.get("focus_distance"): cd.dof.focus_distance = CS["focus_distance"]
        done.append("dof f/%g at %.2fm" % (CS["fstop"], cd.dof.focus_distance))
    return " ".join(done)
def setup_studio(sc, world, bg, sun, S):
    # small objects: neutral backdrop, key/fill/rim area lights instead of sun and sky
    nt = world.node_tree
    for l in list(bg.inputs["Color"].links): nt.links.remove(l)
    bg.inputs["Color"].default_value = (0.8, 0.82, 0.85, 1); bg.inputs["Strength"].default_value = 0.15
    sun.energy = 0.0
    c = V(S["center"]); r = max(S["size"], 0.01); k = r * r   # watts grow with distance squared
    for name, off, power, size, col in (("Key", (2.2, -2.0, 2.6), 160, 2.0, (1.0, 0.98, 0.95)),
                                        ("Fill", (-2.6, -1.4, 1.4), 60, 3.0, (0.9, 0.95, 1.0)),
                                        ("Rim", (-0.6, 2.6, 2.2), 120, 1.5, (1.0, 0.97, 0.92))):
        lt = bpy.data.lights.new(name, "AREA"); lt.size = size * r; lt.energy = power * k; lt.color = col
        o = bpy.data.objects.new(name, lt); o.location = c + V(off) * r; sc.collection.objects.link(o)
        o.rotation_mode = "QUATERNION"; o.rotation_quaternion = (c - o.location).to_track_quat("-Z", "Y")
    bpy.ops.mesh.primitive_plane_add(size=60 * r, location=(c.x, c.y, S["zmin"] - 0.0002))
    g = bpy.context.active_object; g.name = "Ground"; gm = bpy.data.materials.new("backdrop"); b = bsdf(gm)
    b.inputs["Base Color"].default_value = (0.35, 0.36, 0.38, 1); b.inputs["Roughness"].default_value = 0.6
    g.data.materials.append(gm)
    return gm
def fit_scale(sc, cd, size, k):
    # clipping, AO and shadow settings from the scene size (Blender units); k = blow-up factor of small models
    size = max(size, 1e-4)
    if k != 1.0:
        sc.unit_settings.scale_length = 1.0 / k
    a, b = max(1e-5, size / 20000.0), max(size * 100.0, 10.0)
    if cd is not None:
        cd.clip_start, cd.clip_end = a, b
    ee = sc.eevee
    for attr, val in (("gtao_distance", 0.05 * size), ("fast_gi_distance", 0.05 * size), ("shadow_ray_count", 2),
                      ("shadow_step_count", 8), ("use_shadow_jitter_viewport", True)):
        try:
            setattr(ee, attr, val)
        except Exception:
            pass
    for L in bpy.data.lights:
        try:
            L.shadow_soft_size = max(L.shadow_soft_size, 0.004 * size) if L.type != "SUN" else L.shadow_soft_size
            if hasattr(L, "use_contact_shadow"): L.use_contact_shadow = False
        except Exception:
            pass
    print("SCALE k=%.4g clip=%.3g..%.4g ao=%.4g" % (k, a, b, 0.05 * size))
    return a, b
def clip_view(a, b):
    for win in bpy.context.window_manager.windows:
        for area in win.screen.areas:
            if area.type == "VIEW_3D":
                area.spaces[0].clip_start = a; area.spaces[0].clip_end = b
def cut_section(S):
    import bmesh
    n = 0
    for o in list(bpy.data.objects):
        if o.type != "MESH" or o.name == "Ground": continue
        bm = bmesh.new(); bm.from_mesh(o.data)
        bmesh.ops.bisect_plane(bm, geom=bm.verts[:] + bm.edges[:] + bm.faces[:], plane_co=S["point"],
                               plane_no=S["normal"], clear_inner=True)
        bm.to_mesh(o.data); bm.free(); n += 1
    return n
def add_light(sc, L, coll=None):
    kind = L.get("kind", "room"); w = float(L.get("watts", 20)); col = k2rgb(float(L.get("kelvin", 3000)))
    if kind in ("downlight", "spot"):
        lt = bpy.data.lights.new("Fixture", "SPOT"); lt.energy = w * 8; lt.spot_size = math.radians(90 if kind == "downlight" else 40)
        lt.spot_blend = 0.4; lt.shadow_soft_size = 0.05
    elif kind in ("panel", "strip"):
        lt = bpy.data.lights.new("Fixture", "AREA"); lt.energy = w * 6; lt.shape = "RECTANGLE"
        lt.size, lt.size_y = (0.6, 0.6) if kind == "panel" else (1.2, 0.06)
    else:
        lt = bpy.data.lights.new("Fixture", "POINT"); lt.energy = w * 3.5; lt.shadow_soft_size = 0.25
    lt.color = col
    o = bpy.data.objects.new("Light " + kind, lt); o.location = L["pos"]
    (coll or sc.collection).objects.link(o)
    return o
def setup_sun(sc, sun, so, bg, sky, S):
    if not S:
        so.rotation_euler = (math.radians(50), math.radians(10), math.radians(210))
        return
    el, az = S["el"], S["az"]
    so.rotation_euler = (math.radians(el - 90.0), 0.0, math.radians(-az))   # Blender sun shines along its -Z
    if el <= 0:
        sun.energy = 0.0; bg.inputs["Strength"].default_value = 0.02
    else:
        sun.energy = 1.0 + 3.0 * min(1.0, math.sin(math.radians(el)) * 1.6)
    if sky is not None:
        try:
            sky.sun_elevation = math.radians(max(el, -5)); sky.sun_rotation = math.radians(az)
        except Exception:
            pass
"""


SCRIPT = COMMON + r'''
args = json.loads(sys.argv[sys.argv.index("--") + 1])
bpy.ops.wm.read_factory_settings(use_empty=True)
sc = bpy.context.scene
bpy.ops.wm.obj_import(filepath=args["obj"], forward_axis="Y", up_axis="Z")
print("IMPORTED", sum(1 for o in bpy.data.objects if o.type == "MESH"))
print("ASSETS", place_assets(args.get("assets")))
TEX = args.get("textures") or {}
RM = args.get("rmats") or {}
for m in bpy.data.materials:
    style(m, TEX, RM)
if args.get("section"):
    print("SECTION", cut_section(args["section"]))
world = bpy.data.worlds.new("World"); sc.world = world; world.use_nodes = True
nt = world.node_tree; bg = nt.nodes["Background"]; sky = None
try:
    sky = nt.nodes.new("ShaderNodeTexSky")
    kinds = [e.identifier for e in sky.bl_rna.properties["sky_type"].enum_items]
    sky.sky_type = "NISHITA" if "NISHITA" in kinds else "MULTIPLE_SCATTERING"
    sky.sun_elevation = math.radians(38); sky.sun_rotation = math.radians(210)
    nt.links.new(sky.outputs["Color"], bg.inputs["Color"]); bg.inputs["Strength"].default_value = 0.35
except Exception:
    sky = None
    bg.inputs["Color"].default_value = (0.75, 0.85, 1.0, 1); bg.inputs["Strength"].default_value = 0.8
sun = bpy.data.lights.new("Sun", "SUN"); sun.energy = 3.5; sun.angle = math.radians(2)
so = bpy.data.objects.new("Sun", sun); sc.collection.objects.link(so)
setup_sun(sc, sun, so, bg, sky, args.get("sun"))
for L in args["lights"]:
    add_light(sc, L)
print("LIGHTS", len(args["lights"]), "TEXTURED", sum(1 for m in bpy.data.materials if m.get("ai_texture")),
      "RMATS", sum(1 for m in bpy.data.materials if m.get("ai_rmat")))
gm = None
ST = args.get("studio")
if ST:
    gm = setup_studio(sc, world, bg, sun, ST); print("STUDIO", round(ST["size"], 3))
elif args["ground"] is not None:
    bpy.ops.mesh.primitive_plane_add(size=400, location=(args["ground"][0], args["ground"][1], args["ground"][2] - 0.002))
    g = bpy.context.active_object; g.name = "Ground"; gm = bpy.data.materials.new("ground"); b = bsdf(gm)
    b.inputs["Base Color"].default_value = (0.32, 0.42, 0.24, 1) if args["grass"] else (0.55, 0.55, 0.55, 1)
    b.inputs["Roughness"].default_value = 0.9; g.data.materials.append(gm)
cd = bpy.data.cameras.new("Cam"); co = bpy.data.objects.new("Cam", cd); sc.collection.objects.link(co); sc.camera = co
CLIP = fit_scale(sc, cd, args.get("size", 20.0), args.get("k", 1.0))
co.rotation_mode = "QUATERNION"
W = args.get("walk")
CS = args.get("camset") or {}
camtxt = ""
if W:
    cd.sensor_fit = "AUTO"; cd.angle = math.radians(W.get("fov", 80))
    if CS.get("lens"): cd.lens = CS["lens"]
    sc.frame_start = 1; sc.frame_end = len(W["cams"]); sc.render.fps = W["fps"]
    for i, k in enumerate(W["cams"]):
        co.location = k["pos"]
        co.rotation_quaternion = (V(k["target"]) - V(k["pos"])).to_track_quat("-Z", "Y") if k.get("target") else k["quat"]
        co.keyframe_insert("location", frame=i + 1); co.keyframe_insert("rotation_quaternion", frame=i + 1)
    groups = {}
    for o in bpy.data.objects:
        if o.type == "MESH":
            groups.setdefault(o.name.rsplit(".", 1)[0].rsplit("_", 1)[0], []).append(o)
    moved = 0
    for mv in W.get("moves") or []:
        e = bpy.data.objects.new("Pivot", None); sc.collection.objects.link(e)
        e.location = mv["pivot"]; e.rotation_mode = "AXIS_ANGLE"
        bpy.context.view_layer.update()
        for nm in mv["objs"]:
            for o in groups.get(nm, []):
                o.parent = e; o.matrix_parent_inverse = e.matrix_world.inverted(); moved += 1
        for i, k in enumerate(mv["keys"]):
            e.location = (mv["pivot"][0] + k[0], mv["pivot"][1] + k[1], mv["pivot"][2] + k[2])
            e.rotation_axis_angle = (math.radians(k[6]), k[3], k[4], k[5])
            e.keyframe_insert("location", frame=i + 1); e.keyframe_insert("rotation_axis_angle", frame=i + 1)
    bg0 = bg.inputs["Strength"].default_value
    for i, S in enumerate(W.get("suns") or []):
        bg.inputs["Strength"].default_value = bg0
        setup_sun(sc, sun, so, bg, sky, S)
        so.keyframe_insert("rotation_euler", frame=i + 1); sun.keyframe_insert("energy", frame=i + 1)
        bg.inputs["Strength"].keyframe_insert("default_value", frame=i + 1)
        if sky is not None:
            try:
                sky.keyframe_insert("sun_elevation", frame=i + 1); sky.keyframe_insert("sun_rotation", frame=i + 1)
            except Exception:
                pass
    print("ANIMATED moves", moved, "suns", len(W.get("suns") or []))
else:
    if ST and not CS.get("fstop") and not args["camera"].get("pano"):
        CS = dict(CS, fstop=4.0, focus_point=ST["center"])
    camtxt = set_camera(sc, co, cd, args["camera"], CS, args["w"], args["h"]) + (" studio" if ST else "")
sc.render.resolution_x = args["w"]; sc.render.resolution_y = args["h"]; sc.render.resolution_percentage = 100
eng = "CYCLES"
if args["quality"] == "draft" and not (args.get("camera") or {}).get("pano"):
    ids = [e.identifier for e in sc.render.bl_rna.properties["engine"].enum_items]
    eng = "BLENDER_EEVEE_NEXT" if "BLENDER_EEVEE_NEXT" in ids else ("BLENDER_EEVEE" if "BLENDER_EEVEE" in ids else "CYCLES")
sc.render.engine = eng
if sc.render.engine == "CYCLES":
    sc.cycles.samples = args["samples"]; sc.cycles.use_denoising = args["samples"] >= 8
    try:
        prefs = bpy.context.preferences.addons["cycles"].preferences
        prefs.compute_device_type = "METAL"; prefs.get_devices()
        for dv in prefs.devices: dv.use = True
        sc.cycles.device = "GPU"
    except Exception:
        pass
sc.view_settings.view_transform = "AgX" if "AgX" in [v.identifier for v in sc.view_settings.bl_rna.properties["view_transform"].enum_items] else "Filmic"
if args["interior"] and not ST:
    sc.view_settings.exposure = -0.6
    sun.energy = 2.0
envtxt = apply_env(sc, world, bg, sky, sun, so, args.get("env") or {}, gm)
fit_scale(sc, None, args.get("size", 20.0), 1.0)   # lights added since: soften their shadows to the scale too
print("APPLIED env=%s camera=%s rmats=%d k=%.4g clip=%.3g..%.4g" % (envtxt, camtxt, sum(1 for m in bpy.data.materials
      if m.get("ai_rmat")), args.get("k", 1.0), CLIP[0], CLIP[1]))
sc.render.filepath = args["out"]
if W:
    try:
        sc.eevee.taa_render_samples = args["samples"]
    except Exception:
        pass
    im = sc.render.image_settings
    if hasattr(im, "media_type"):
        im.media_type = "VIDEO"
    im.file_format = "FFMPEG"; sc.render.ffmpeg.format = "MPEG4"; sc.render.ffmpeg.codec = "H264"
    bpy.ops.render.render(animation=True)
else:
    bpy.ops.render.render(write_still=True)
print("RENDERED", args["out"])
'''


def _rmats(d):
    """{material hint: params} for objects given a render_material."""
    out = {}
    for o in d.Objects:
        raw = getattr(o, "AIRenderMaterial", "") if "AIRenderMaterial" in o.PropertiesList else ""
        if raw:
            try:
                out["rm" + o.Name] = json.loads(raw)
            except ValueError:
                pass
    return out


def _meta(d, key):
    from . import finish
    return (finish._meta(d, key) or {}) if d is not None else {}


def _env(d):
    return _meta(d, "AIRenderEnv")


def _camset(d):
    return _meta(d, "AIRenderCamera")


def _bounds(meshes):
    bb = FreeCAD.BoundBox()
    for _n, v, _t, _c, _h in meshes:
        for p in v[:: max(1, len(v) // 50)]:
            bb.add(p)
    return bb


VIEW_DIRS = {"iso": (1, -1, 0.9), "dollhouse": (1, -1, 1.2), "current": (1, -1, 0.9), "front": (0, -1, 0.12),
             "rear": (0, 1, 0.12), "left": (-1, 0, 0.12), "right": (1, 0, 0.12), "top": (0, -0.001, 1)}


def view_camera(d, view, room, aspect, bb, fov=40.0):
    """Camera {pos, target, angle} in metres for a view word, computed from the model (no window needed)."""
    if view == "inside":
        from . import finish
        rooms = finish.rooms(d)
        if not rooms:
            raise ToolFailed("no rooms in the model for an inside view", "use view=iso, or draw rooms first")
        key = room if room in rooms else (None if room else max(rooms, key=lambda k: _area(rooms[k][0])))
        if key is None:
            raise ToolFailed("no room %r" % room, "rooms: " + ", ".join(sorted(rooms)))
        pts, z, _h = rooms[key]
        c = Vector(sum(q.x for q in pts) / len(pts), sum(q.y for q in pts) / len(pts), 0)
        far = max(pts, key=lambda q: (q - c).Length)
        eye = c + (c - Vector(far.x, far.y, 0)) * 0.75
        e, t = Vector(eye.x, eye.y, (z or 0) + 1600), Vector(far.x, far.y, (z or 0) + 1200)
        return {"pos": [e.x / 1000.0, e.y / 1000.0, e.z / 1000.0], "target": [t.x / 1000.0, t.y / 1000.0, t.z / 1000.0],
                "persp": True, "angle": math.radians(65.0 / max(1.0, aspect) ** 0.5)}
    dv = Vector(*VIEW_DIRS.get(view, VIEW_DIRS["iso"])).normalize()
    c = bb.Center
    fv = math.radians(fov)
    tv, th = math.tan(fv / 2), math.tan(fv / 2) * aspect
    fw = -dv
    rt = fw.cross(Vector(0, 0, 1))
    rt = rt.normalize() if rt.Length > 1e-9 else Vector(1, 0, 0)
    up = rt.cross(fw)
    dist = 1.0
    for x in (bb.XMin, bb.XMax):      # tight fit: every box corner inside the picture
        for y in (bb.YMin, bb.YMax):
            for z in (bb.ZMin, bb.ZMax):
                q = Vector(x, y, z) - c
                dist = max(dist, abs(q.dot(rt)) / th - q.dot(fw), abs(q.dot(up)) / tv - q.dot(fw))
    p = c + dv * (dist * 1.08)
    return {"pos": [p.x / 1000.0, p.y / 1000.0, p.z / 1000.0], "target": [c.x / 1000.0, c.y / 1000.0, c.z / 1000.0],
            "persp": True, "angle": fv}


def _area(pts):
    return abs(sum(pts[i].x * pts[i - 1].y - pts[i - 1].x * pts[i].y for i in range(len(pts)))) / 2.0


def cam_for(d, view, room, aspect, bb):
    """The render camera: the saved render_camera eye (view=camera), the FreeCAD view (window), else computed."""
    if view == "camera":
        cs = _camset(d)
        if not cs.get("eye"):
            raise ToolFailed("no render camera saved", "set one: render_camera eye='x,y,z' target='x,y,z'")
        return {"pos": cs["eye"], "target": cs["target"], "persp": True, "angle": math.radians(40)}
    if FreeCAD.GuiUp:
        return _camera(view, room)
    return view_camera(d, view, room, aspect, bb)


def _run_blender(args, work, timeout=600):
    script = os.path.join(work, "render.py")
    open(script, "w").write(SCRIPT)
    with open(os.path.join(work, "args.json"), "w") as f:   # kept for debugging a render by hand
        json.dump(args, f)
    env = {k: v for k, v in os.environ.items() if not k.startswith(("PYTHON", "DYLD_", "QT_"))}
    p = subprocess.run([_blender(), "-b", "--factory-startup", "-P", script, "--", json.dumps(args)], env=env,
                       capture_output=True, text=True, timeout=timeout)
    applied = [ln[8:] for ln in p.stdout.splitlines() if ln.startswith("APPLIED ")]
    imp = [int(ln.split()[1]) for ln in p.stdout.splitlines() if ln.startswith("IMPORTED ")]
    p.imported = imp[0] if imp else None
    return p, (applied[-1] if applied else "")


def render_still(d, cam, w, h, quality="final", samples=None, out=None, skip_covers=False, interior=False, sun=None,
                 section=None, env=None, tag="render", ground=True, style="auto"):
    """One still through Blender; cam from cam_for/view_camera. Returns {path, seconds, objects, materials, lights}."""
    _blender()
    meshes = _mesh_objects(d, skip_covers=skip_covers)
    if not meshes:
        raise ToolFailed("nothing visible to render", "show some objects first")
    work = tempfile.mkdtemp(prefix="aibridge_render_")
    obj = os.path.join(work, "scene.obj")
    bb = _bounds(meshes)
    E = _env(d) if env is None else env
    studio = studio_for(style, bb) if not cam.get("pano") else None
    k = small_scale(bb)
    nmat = _write_obj(meshes, obj, k)
    lights = [] if studio else _lights(d, interior or E.get("sky") == "night")
    out = out or os.path.join(os.path.dirname(d.FileName) if d.FileName else work,
                              "%s_%s_%d.png" % (d.Name, tag, int(time.time())))
    args = {"obj": obj, "out": out, "w": w, "h": h, "quality": str(quality),
            "samples": int(samples) if samples else (24 if quality == "draft" else 64),
            "camera": cam, "interior": interior, "lights": lights,
            "ground": [bb.Center.x / 1000.0, bb.Center.y / 1000.0, bb.ZMin / 1000.0] if ground else None, "grass": True, "sun": sun if sun is not None else _sun(d),
            "textures": _textures(d), "rmats": _rmats(d), "env": E, "camset": _camset(d), "section": section,
            "studio": studio, "size": max(bb.XLength, bb.YLength, bb.ZLength) / 1000.0}
    args = scale_args(json.loads(json.dumps(args)), k)
    args["size"] *= k
    args["assets"] = _assets(d, k)
    t0 = time.time()
    p, applied = _run_blender(args, work)
    if not os.path.exists(out):
        tail = (p.stdout + p.stderr).strip().splitlines()[-8:]
        raise ToolFailed("Blender did not produce an image", " | ".join(tail)[-600:])
    return {"path": out, "seconds": time.time() - t0, "objects": len(meshes), "materials": nmat,
            "lights": len(lights), "applied": applied, "studio": bool(studio), "imported": p.imported,
            "fidelity": fidelity(p.imported)}


def small_scale(bb):
    """Factor that blows a small model up to about 2 m in Blender (shadows, AO and clipping behave at that size)."""
    big = max(bb.XLength, bb.YLength, bb.ZLength) if bb.isValid() else 0.0
    return 2000.0 / big if 0 < big < STUDIO_MAX else 1.0


def scale_args(args, k):
    """Multiply every position/size in the Blender args (metres) by k; the scene is then k times bigger."""
    if k == 1.0:
        return args
    def sc(v):
        return [x * k for x in v] if isinstance(v, (list, tuple)) else v
    cams = [args.get("camera")] + list((args.get("walk") or {}).get("cams") or [])
    for c in [c for c in cams if c]:
        for key in ("pos", "target"):
            if c.get(key) is not None:
                c[key] = sc(c[key])
        if c.get("ortho"):
            c["ortho"] *= k
    st = args.get("studio")
    if st:
        args["studio"] = dict(st, center=sc(st["center"]), size=st["size"] * k, zmin=st["zmin"] * k)
    if args.get("section"):
        args["section"] = dict(args["section"], point=sc(args["section"]["point"]))
    if args.get("ground") is not None:
        args["ground"] = sc(args["ground"])
    cs = dict(args.get("camset") or {})
    for key in ("eye", "target", "focus_point"):
        if cs.get(key):
            cs[key] = sc(cs[key])
    if cs.get("focus_distance"):
        cs["focus_distance"] *= k
    args["camset"] = cs
    for L in args.get("lights") or []:
        L["pos"] = sc(L["pos"])
    for mv in (args.get("walk") or {}).get("moves") or []:
        mv["pivot"] = sc(mv["pivot"])
        mv["keys"] = [[x * k for x in key[:3]] + list(key[3:]) for key in mv["keys"]]
    args["k"] = k
    return args


STYLES = ("auto", "studio", "architecture")
STUDIO_MAX = 500.0   # mm: smaller models get the product-shot studio by default


def studio_for(style, bb):
    """Studio dict {center, size, zmin} in metres, or None for the architecture sun/sky/grass setup."""
    st = str(style or "auto").strip().lower()
    if st not in STYLES:
        raise ToolFailed("unknown style %r" % style, "auto (studio for models under 0.5 m), studio or architecture")
    if st == "architecture" or not bb.isValid():
        return None
    big = max(bb.XLength, bb.YLength, bb.ZLength)
    if st == "auto" and big >= STUDIO_MAX:
        return None
    return {"center": [bb.Center.x / 1000.0, bb.Center.y / 1000.0, bb.Center.z / 1000.0], "size": big / 1000.0,
            "zmin": bb.ZMin / 1000.0}


def render_size(d, size, default="1600x1000"):
    """Picture size: the given one, else the default reshaped to render_camera's aspect."""
    if size is not None:
        return _parse_size(size)
    w, h = _parse_size(default)
    a = _camset(d).get("aspect") if d is not None else None
    return (w, max(16, int(round(w / a)))) if a else (w, h)


@tool("render", "Photoreal picture through Blender Cycles: view = current (the user's view), iso, front, rear, left, "
      "right, top, inside (room=...), dollhouse (roof and ceilings off), camera (render_camera eye); quality "
      "draft/final; size; style=auto|studio|architecture (small models under 0.5 m get a close-up studio shot); uses "
      "render_env, render_material and render_camera settings; returns the PNG path (Read it) and opens it",
      mutates=False)
def render(view="current", room=None, quality="final", size=None, samples=None, show=True, location=None,
           date=None, time=None, style="auto"):
    view = _check_view(view)
    studio_for(style, FreeCAD.BoundBox())
    quality = str(quality).strip().lower()
    if quality not in QUALITIES:
        raise ToolFailed("unknown quality %r" % quality, "draft (EEVEE, fast) or final (Cycles)")
    w, h = render_size(FreeCAD.ActiveDocument, size)
    sun = _sun(FreeCAD.ActiveDocument, location, date, time)
    if not FreeCAD.GuiUp:
        raise ToolFailed("render needs the FreeCAD window", "scene action=render or panorama render without it")
    d = _doc()
    from .. import view3d
    skip = view == "dollhouse" or (view == "current" and view3d.is_dollhouse(d))
    meshes = _mesh_objects(d, skip_covers=skip)
    if not meshes:
        raise ToolFailed("nothing visible to render")
    cam = cam_for(d, view, room, w / float(h), _bounds(meshes))
    res = render_still(d, cam, w, h, quality, samples, None, skip, view in ("inside", "dollhouse"), sun,
                       tag="render_" + view, ground=view != "inside", style=style)
    out = res["path"]
    if str(show).lower() not in ("0", "false", "no"):
        subprocess.Popen(["open", out])
    sun = sun or _sun(d)
    extra = (", sun %s %s (az %.0f, %.0f deg up)" % (sun.get("date"), sun.get("time"), sun["az"], sun["el"])) if sun else ""
    return {"summary": "Rendered %s view with Blender %s (%s, %d objects, %d materials, %d lights%s; %s) in %.0f s: %s" % (
        view, "Cycles" if quality != "draft" else "EEVEE", "studio close-up" if res["studio"] else "architecture sun/sky",
        res["objects"], res["materials"], res["lights"], extra,
        res["applied"] or "default look", res["seconds"], out) + "; " + res["fidelity"], "path": out,
        "fidelity": res["fidelity"]}


# ------------------------------------------------------------------ walkthrough (headless-safe: camera from the path)

def camera_track(path, n, ahead=1500.0):
    """n camera keys [{pos, target}] in metres, evenly along the path, looking `ahead` mm down the path."""
    segs = [(path[i], path[i + 1]) for i in range(len(path) - 1) if (path[i + 1] - path[i]).Length > 1e-6]
    if not segs:
        raise ToolFailed("the camera path has no length", "give points or rooms that are apart")
    L = sum((b - a).Length for a, b in segs)

    def at(s):
        s = max(0.0, min(L, s))
        for a, b in segs:
            ln = (b - a).Length
            if s <= ln:
                return a + (b - a) * (s / ln)
            s -= ln
        return Vector(segs[-1][1])
    out = []
    for i in range(n):
        s = L * i / max(1, n - 1)
        p = at(s)
        q = at(s + ahead)
        if (q - p).Length < 1.0:
            a, b = segs[-1]
            q = p + (b - a).normalize() * ahead
        out.append({"pos": [p.x / 1000.0, p.y / 1000.0, p.z / 1000.0], "target": [q.x / 1000.0, q.y / 1000.0, q.z / 1000.0]})
    return out


def run_walk(d, cams, w, h, fps, samples, out=None, moves=None, suns=None, interior=True, fov=80, tag="walkthrough",
             skip_covers=False, style="auto"):
    """Render the camera keys to an MP4 with EEVEE in a background Blender; returns {path, seconds}.
    moves: [{objs: [names], pivot: [m], keys: [[dx,dy,dz, ax,ay,az, deg] per frame]}]; suns: a sun dict per frame."""
    _blender()
    meshes = _mesh_objects(d, skip_covers=skip_covers)
    if not meshes:
        raise ToolFailed("nothing visible to render")
    work = tempfile.mkdtemp(prefix="aibridge_walk_")
    obj = os.path.join(work, "scene.obj")
    bb = _bounds(meshes)
    k = small_scale(bb)
    _write_obj(meshes, obj, k)
    target = out or os.path.join(os.path.dirname(d.FileName) if d.FileName else work,
                                 "%s_%s_%d.mp4" % (d.Name, tag, int(time.time())))
    E = _env(d)
    studio = studio_for(style, bb)
    args = {"obj": obj, "out": os.path.join(work, "walk_"), "w": w, "h": h, "quality": "draft", "samples": samples,
            "camera": None, "interior": interior, "studio": studio,
            "lights": [] if studio else _lights(d, interior or E.get("sky") == "night"),
            "grass": True, "sun": _sun(d), "ground": [bb.Center.x / 1000.0, bb.Center.y / 1000.0, bb.ZMin / 1000.0],
            "textures": _textures(d), "rmats": _rmats(d), "env": E, "camset": _camset(d),
            "walk": {"cams": cams, "fps": fps, "moves": moves or [], "suns": suns or [], "fov": fov},
            "size": max(bb.XLength, bb.YLength, bb.ZLength) / 1000.0}
    args = scale_args(json.loads(json.dumps(args)), k)
    args["size"] *= k
    args["assets"] = _assets(d, k)
    t0 = time.time()
    p, applied = _run_blender(args, work, timeout=max(300, 15 * len(cams)))
    got = sorted(glob.glob(os.path.join(work, "walk_*")), key=os.path.getmtime)
    got = [g for g in got if os.path.getsize(g) > 0]
    if not got:
        tail = (p.stdout + p.stderr).strip().splitlines()[-8:]
        raise ToolFailed("Blender did not produce a video", " | ".join(tail)[-600:])
    os.makedirs(os.path.dirname(os.path.abspath(target)), exist_ok=True)
    shutil.move(got[-1], target)
    anim = [ln for ln in p.stdout.splitlines() if ln.startswith("ANIMATED")]
    return {"path": target, "seconds": time.time() - t0, "log": p.stdout[-2000:], "applied": applied,
            "animated": anim[-1] if anim else ""}


# ------------------------------------------------------------------ live Blender window
LIVE_DIR = os.path.join(tempfile.gettempdir(), "aibridge_live")
LIVE = {"proc": None, "doc": None, "pending": False}

LIVE_SCRIPT = COMMON + r"""
args = json.loads(sys.argv[sys.argv.index("--") + 1])
OBJ = args["obj"]
sc = bpy.context.scene
for o in list(bpy.data.objects):
    bpy.data.objects.remove(o, do_unlink=True)
col = bpy.data.collections.new("FreeCAD model"); sc.collection.children.link(col)
def live_textures():
    try:
        return json.load(open(os.path.join(os.path.dirname(OBJ), "textures.json")))
    except Exception:
        return {}
def load():
    for o in list(col.objects):
        bpy.data.objects.remove(o, do_unlink=True)
    for me in list(bpy.data.meshes):
        if me.users == 0: bpy.data.meshes.remove(me)
    before = set(bpy.data.objects)
    bpy.ops.wm.obj_import(filepath=OBJ, forward_axis="Y", up_axis="Z")
    for o in set(bpy.data.objects) - before:
        for c in list(o.users_collection): c.objects.unlink(o)
        col.objects.link(o)
    try:
        place_assets(json.load(open(os.path.join(os.path.dirname(OBJ), "assets.json"))), col)
    except FileNotFoundError:
        pass
    tx = live_textures()
    try:
        rm = json.load(open(os.path.join(os.path.dirname(OBJ), "rmats.json")))
    except Exception:
        rm = {}
    for m in bpy.data.materials: style(m, tx, rm)
    for o in bpy.context.view_layer.objects:
        o.select_set(False)
    try:
        clip_view(*CLIP)   # every reload: the view keeps near/far planes that suit the model size
    except NameError:
        pass
world = bpy.data.worlds.new("World"); sc.world = world; world.use_nodes = True
nt = world.node_tree; bg = nt.nodes["Background"]
bg.inputs["Color"].default_value = (0.75, 0.85, 1.0, 1)   # soft sky light, the same as the still renders
bg.inputs["Strength"].default_value = 0.8
sun = bpy.data.lights.new("Sun", "SUN"); sun.energy = 3.5; sun.angle = math.radians(2)
so = bpy.data.objects.new("Sun", sun); sc.collection.objects.link(so)
setup_sun(sc, sun, so, bg, None, args.get("sun"))
for L in args["lights"]:
    add_light(sc, L)
if args.get("studio"):
    setup_studio(sc, world, bg, sun, args["studio"])
elif args["ground"] is not None:
    bpy.ops.mesh.primitive_plane_add(size=400, location=(args["ground"][0], args["ground"][1], args["ground"][2] - 0.002))
    g = bpy.context.active_object; g.name = "Ground"; gm = bpy.data.materials.new("ground"); b = bsdf(gm)
    b.inputs["Base Color"].default_value = (0.32, 0.42, 0.24, 1); b.inputs["Roughness"].default_value = 0.9
    g.data.materials.append(gm)
c = args["camera"]
cd = bpy.data.cameras.new("FreeCAD view"); co = bpy.data.objects.new("FreeCAD view", cd); sc.collection.objects.link(co)
sc.camera = co; co.location = c["pos"]; co.rotation_mode = "QUATERNION"
co.rotation_quaternion = (V(c["target"]) - V(c["pos"])).to_track_quat("-Z", "Y") if c.get("target") else c["quat"]
cd.sensor_fit = "VERTICAL"
CLIP = fit_scale(sc, cd, args.get("size", 20.0), args.get("k", 1.0))
if c["persp"]: cd.angle_y = c["angle"]
else: cd.type = "ORTHO"; cd.ortho_scale = c["ortho"]
# real-time engine: steady quality while orbiting and light on the GPU (Cycles restarts noisy on every move and
# keeps the GPU at 100%, which made the whole Mac stutter); final stills still use Cycles
ids = [e.identifier for e in sc.render.bl_rna.properties["engine"].enum_items]
sc.render.engine = "BLENDER_EEVEE_NEXT" if "BLENDER_EEVEE_NEXT" in ids else ("BLENDER_EEVEE" if "BLENDER_EEVEE" in ids else "CYCLES")
sc.view_settings.view_transform = "Standard"   # the live window shows FreeCAD's own colours, not a film look
ee = sc.eevee
for attr, val in (("use_raytracing", True), ("use_shadows", True), ("taa_samples", 16), ("use_gtao", True),
                  ("shadow_ray_count", 1), ("shadow_step_count", 6)):
    try:
        setattr(ee, attr, val)
    except Exception:
        pass
load()
state = {"m": os.path.getmtime(OBJ)}
def ui():
    try:
        return _ui()
    except Exception as e:
        open(os.path.join(os.path.dirname(OBJ), "ui_error.txt"), "a").write(repr(e) + "\n")
        return 1.0
def _ui():
    done = False
    for win in bpy.context.window_manager.windows:
        for area in win.screen.areas:
            if area.type == "VIEW_3D":
                sp = area.spaces[0]; sp.shading.type = "RENDERED"; sp.overlay.show_floor = False
                sp.clip_start, sp.clip_end = CLIP
                sp.overlay.show_outline_selected = False
                sp.overlay.show_axis_x = sp.overlay.show_axis_y = False
                sp.region_3d.view_perspective = "CAMERA"
                reg = [r for r in area.regions if r.type == "WINDOW"]
                if reg:
                    try:
                        with bpy.context.temp_override(window=win, area=area, region=reg[0]):
                            bpy.ops.view3d.view_camera()
                    except Exception:
                        pass
                done = True
    return None if done else 0.5   # the window may not exist yet: try again
def poll():
    try:
        m = os.path.getmtime(OBJ)
    except OSError:
        return 1.0
    if m != state["m"]:
        state["m"] = m
        load()
    return 1.0
bpy.app.timers.register(ui, first_interval=1.5, persistent=True)  # survives the start-up file loading
bpy.app.timers.register(poll, first_interval=2.0, persistent=True)
print("AIBRIDGE LIVE READY")
"""


def _export_live(d, view="current", room=None, first=False):
    """Write the scene for the live window (atomically: Blender reloads when the file changes)."""
    os.makedirs(LIVE_DIR, exist_ok=True)
    meshes = _mesh_objects(d, skip_covers=False)
    tmp = os.path.join(LIVE_DIR, "scene_tmp.obj")
    if first:
        LIVE["k"] = small_scale(_bounds(meshes))
    _write_obj(meshes, tmp, LIVE.get("k", 1.0))
    os.replace(tmp[:-4] + ".mtl", os.path.join(LIVE_DIR, "scene_tmp.mtl.keep"))
    # the OBJ names its MTL: keep both names stable
    obj = os.path.join(LIVE_DIR, "scene.obj")
    with open(tmp) as f:
        data = f.read().replace("mtllib scene_tmp.mtl", "mtllib scene.mtl", 1)
    os.replace(os.path.join(LIVE_DIR, "scene_tmp.mtl.keep"), os.path.join(LIVE_DIR, "scene.mtl"))
    with open(tmp, "w") as f:
        f.write(data)
    with open(os.path.join(LIVE_DIR, "textures.json"), "w") as f:   # read before the OBJ reload
        json.dump(_textures(d), f)
    with open(os.path.join(LIVE_DIR, "rmats.json"), "w") as f:
        json.dump(_rmats(d), f)
    with open(os.path.join(LIVE_DIR, "assets.json"), "w") as f:
        json.dump(_assets(d, LIVE.get("k", 1.0)), f)
    os.replace(tmp, obj)
    return obj, meshes


def live_args(obj, cam, lights, sun, studio, bb, k):
    """Arguments of the live window script, in the (possibly blown-up) Blender scale."""
    args = {"obj": obj, "camera": cam, "lights": [] if studio else lights, "sun": sun, "studio": studio,
            "ground": [bb.Center.x / 1000.0, bb.Center.y / 1000.0, bb.ZMin / 1000.0] if bb.isValid() else None,
            "size": (max(bb.XLength, bb.YLength, bb.ZLength) if bb.isValid() else 20000.0) / 1000.0}
    args = scale_args(json.loads(json.dumps(args)), k)
    args["size"] *= k
    return args


def live_update():
    """Called after every change the AI makes: refresh the live Blender window (debounced)."""
    p = LIVE.get("proc")
    if p is None or p.poll() is not None:
        LIVE["proc"] = None
        return
    if LIVE["pending"]:
        return
    LIVE["pending"] = True
    from PySide import QtCore

    def go():
        LIVE["pending"] = False
        d = FreeCAD.ActiveDocument
        if d is not None and d.Name == LIVE.get("doc"):
            try:
                _export_live(d)
            except Exception as e:
                FreeCAD.Console.PrintLog("AIBridge live: %s\n" % e)
    QtCore.QTimer.singleShot(800, go)


@tool("blender_live", "Open the model in a live Blender window: real-time rendered 3D (materials, sun, shadows) you "
      "can orbit and zoom; it follows every change made in FreeCAD. view sets the starting camera (current, iso, "
      "inside with room=, dollhouse); style=auto|studio|architecture (studio lights for models under 0.5 m). "
      "close=1 closes it", mutates=False)
def blender_live(view="current", room=None, close=False, location=None, date=None, time=None, style="auto", cam=None):
    view = _check_view(view)
    studio_for(style, FreeCAD.BoundBox())
    sun = _sun(FreeCAD.ActiveDocument, location, date, time)
    if not FreeCAD.GuiUp:
        raise ToolFailed("needs the FreeCAD window")
    p = LIVE.get("proc")
    if str(close).lower() in ("1", "true", "yes"):
        if p is not None and p.poll() is None:
            p.terminate()
        LIVE["proc"] = None
        return {"summary": "live Blender window closed"}
    d = _doc()
    running = p is not None and p.poll() is None and LIVE.get("doc") == d.Name
    obj, meshes = _export_live(d, view, room, first=not running)
    if p is not None and p.poll() is None and LIVE.get("doc") == d.Name:
        return {"fidelity": fidelity(), "summary": "live Blender window updated (%d pieces; %s); it follows every change"
                % (len(meshes), fidelity())}
    if p is not None and p.poll() is None:
        p.terminate()
    if cam and view != "camera":   # the window's camera, handed over when the AI's own copy does the export
        cam = json.loads(cam) if isinstance(cam, str) else cam
    else:
        cam = cam_for(d, view, room, 1.6, _bounds(meshes)) if view == "camera" else _camera(view, room)
    bb = FreeCAD.BoundBox()
    for _n, v, _t, _c, _h in meshes:
        for q in v[:: max(1, len(v) // 50)]:
            bb.add(q)
    lights = _lights(d, str(view).lower() in ("inside", "dollhouse") or any(
        "AIFinishPart" in o.PropertiesList for o in d.Objects))
    studio = studio_for(style, bb)
    args = live_args(obj, cam, lights, sun, studio, bb, LIVE.get("k", 1.0))
    script = os.path.join(LIVE_DIR, "live.py")
    open(script, "w").write(LIVE_SCRIPT)
    env = {k: v for k, v in os.environ.items() if not k.startswith(("PYTHON", "DYLD_", "QT_"))}
    blank = os.path.join(LIVE_DIR, "blank.blend")   # opening a file skips Blender's splash screen
    if not os.path.exists(blank):
        subprocess.run([_blender(), "-b", "--factory-startup", "--python-expr",
                        "import bpy; bpy.ops.wm.save_as_mainfile(filepath=%r)" % blank], env=env,
                       capture_output=True, timeout=120)
    log = open(os.path.join(LIVE_DIR, "blender.log"), "w")
    LIVE["proc"] = subprocess.Popen([_blender(), blank, "--python", script, "--", json.dumps(args)],
                                    env=env, stdout=log, stderr=subprocess.STDOUT)
    LIVE["doc"] = d.Name
    return {"fidelity": fidelity(), "summary": fidelity() + ". Opened a live Blender window (%s) with %d pieces in real-time rendered view: orbit with the middle "
                       "mouse button (or two-finger drag), zoom with the wheel/pinch; it updates whenever the model "
                       "changes in FreeCAD" % ("studio lights, close-up" if studio else "sun and sky", len(meshes))}
