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


def _hint(o, rgb, transparency):
    txt = " ".join(str(getattr(o, p, "")) for p in ("AIMaterial", "AIPart", "Label")).lower()
    if transparency >= 50:
        return "glass"
    for k, v in HINTS:
        if k in txt:
            return v
    import Draft
    t = Draft.getType(o)
    if t == "Window":
        return "frame"
    return "matte"


def _mesh_objects(d, skip_covers):
    """(name, vertices, triangles, colour, hint) per colour group of every visible solid object."""
    import Part
    out = []
    from .. import view3d
    for o in d.Objects:
        vo = getattr(o, "ViewObject", None)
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
        import Draft as _D
        if _D.getType(o) in ("BuildingPart", "Building", "Site", "Floor", "Space", "SectionPlane"):
            continue  # containers carry a copy of everything inside them (for IFC): rendering it doubles the house
        if skip_covers and view3d.covers(o):
            continue
        if not sh.Solids and sh.BoundBox.ZLength < 1.0:
            continue  # flat 2D drawing content (sheets, plan symbols, text) belongs to the drawings, not the scene
        if "AIHardware" in o.PropertiesList and o.AIHardware and sh.BoundBox.DiagonalLength < 3:
            continue  # sub-millimetre bond pads etc. add nothing to a picture
        par = o.getParentGeoFeatureGroup() if hasattr(o, "getParentGeoFeatureGroup") else None
        pl = par.Placement if par is not None and par.TypeId == "App::Part" else FreeCAD.Placement()
        if par is not None and par.TypeId == "App::Part" and par.ViewObject is not None and not par.ViewObject.Visibility:
            continue
        own = tuple(o.AIColor)[:3] if "AIColor" in o.PropertiesList else (0.8, 0.8, 0.8)
        base = tuple(getattr(vo, "ShapeColor", own))
        dc = list(getattr(vo, "DiffuseColor", []) or [])
        cols = dc if len(dc) == len(sh.Faces) else [base] * len(sh.Faces)
        tr = getattr(vo, "Transparency", 0) or 0
        bbk = sh.BoundBox
        fp = (round(bbk.XMin, 3), round(bbk.YMin, 3), round(bbk.ZMin, 3), round(bbk.XMax, 3), round(bbk.YMax, 3),
              round(bbk.ZMax, 3), str(sh.Placement), str(pl), tuple(tuple(c[:3]) for c in cols[:64]), tr,
              getattr(o, "AITexture", ""))
        hit = _MESH.get((d.Name, o.Name))
        if hit is not None and hit[0] == fp:
            out += hit[1]
            continue
        mine = []
        groups = {}
        for f, c in zip(sh.Faces, cols):
            key = tuple(round(x, 3) for x in c[:3])
            groups.setdefault(key, []).append(f)
        dia = sh.BoundBox.DiagonalLength
        tol = max(0.05, min(dia / 300.0, 25.0))
        for c, faces in groups.items():
            comp = Part.makeCompound(faces)
            comp.Placement = pl   # the faces already carry the object's own placement; add only the parent's
            try:
                v, t = comp.tessellate(tol)
            except Exception:
                continue
            if not t:
                continue
            mine.append((o.Name, v, t, c, ("tx" + o.Name) if getattr(o, "AITexture", "") else _hint(o, c, tr)))
        _MESH[(d.Name, o.Name)] = (fp, mine)
        out += mine
    return out


_MESH = {}  # (doc, object) -> (fingerprint, meshes): a live update re-meshes only what changed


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


VIEWS = ("current", "iso", "front", "rear", "left", "right", "top", "inside", "dollhouse")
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


def _write_obj(meshes, path):
    """OBJ in metres + MTL; material names carry the hint so the Blender side can make glass, metal..."""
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
                f.write("v %.5f %.5f %.5f\n" % (p.x / 1000.0, p.y / 1000.0, p.z / 1000.0))
            for a, b, cc in t:
                f.write("f %d %d %d\n" % (a + base, b + base, cc + base))
            base += len(v)
    with open(mtl, "w") as f:
        for m, c in mats.items():
            f.write("newmtl %s\nKd %.4f %.4f %.4f\nd 1.0\n\n" % (m, c[0], c[1], c[2]))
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
         "rubber": 0.9, "plastic": 0.4, "metal": 0.25, "glass": 0.02, "mirror": 0.02}
def k2rgb(k):
    t = k / 100.0
    r = 255.0 if t <= 66 else 329.698727446 * ((t - 60) ** -0.1332047592)
    g = 99.4708025861 * math.log(t) - 161.1195681661 if t <= 66 else 288.1221695283 * ((t - 60) ** -0.0755148492)
    b = 255.0 if t >= 66 else (0.0 if t <= 19 else 138.5177312231 * math.log(t - 10) - 305.0447927307)
    return tuple(max(0.0, min(1.0, c / 255.0)) for c in (r, g, b))
def style(m, textures):
    if m.get("ai_styled") or "__" not in m.name:
        return
    hint = m.name.split("__")[0]; b = bsdf(m)
    info = textures.get(hint)
    if info:
        hint = info["hint"]
    def setv(k, v):
        if k in b.inputs: b.inputs[k].default_value = v
    setv("Roughness", ROUGH.get(hint, 0.6))
    if hint in ("metal", "mirror"): setv("Metallic", 1.0)
    if hint == "glass":
        setv("Transmission Weight", 1.0); setv("Transmission", 1.0); setv("IOR", 1.45)
        setv("Base Color", (0.85, 0.93, 0.96, 1))
    if hint == "emit":
        setv("Emission Color", b.inputs["Base Color"].default_value); setv("Emission Strength", 6.0)
    if hint == "carbon": setv("Coat Weight", 0.6)
    if info:
        try:
            nt = m.node_tree
            tc = nt.nodes.new("ShaderNodeTexCoord"); mp = nt.nodes.new("ShaderNodeMapping")
            s = 1.0 / max(info["size"], 1e-3); mp.inputs["Scale"].default_value = (s, s, s)
            im = nt.nodes.new("ShaderNodeTexImage"); im.image = bpy.data.images.load(info["path"], check_existing=True)
            im.projection = "BOX"; im.projection_blend = 0.25
            nt.links.new(tc.outputs["Object"], mp.inputs["Vector"]); nt.links.new(mp.outputs["Vector"], im.inputs["Vector"])
            nt.links.new(im.outputs["Color"], b.inputs["Base Color"])
            m["ai_texture"] = info["path"]
        except Exception as e:
            print("TEXTURE FAILED", info.get("path"), e)
    m["ai_styled"] = True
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
TEX = args.get("textures") or {}
for m in bpy.data.materials:
    style(m, TEX)
world = bpy.data.worlds.new("World"); sc.world = world; world.use_nodes = True
nt = world.node_tree; bg = nt.nodes["Background"]; sky = None
try:
    sky = nt.nodes.new("ShaderNodeTexSky"); sky.sky_type = "NISHITA" if hasattr(sky, "sky_type") else sky.sky_type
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
print("LIGHTS", len(args["lights"]), "TEXTURED", sum(1 for m in bpy.data.materials if m.get("ai_texture")))
if args["ground"] is not None:
    bpy.ops.mesh.primitive_plane_add(size=400, location=(args["ground"][0], args["ground"][1], args["ground"][2] - 0.002))
    g = bpy.context.active_object; gm = bpy.data.materials.new("ground"); b = bsdf(gm)
    b.inputs["Base Color"].default_value = (0.32, 0.42, 0.24, 1) if args["grass"] else (0.55, 0.55, 0.55, 1)
    b.inputs["Roughness"].default_value = 0.9; g.data.materials.append(gm)
cd = bpy.data.cameras.new("Cam"); co = bpy.data.objects.new("Cam", cd); sc.collection.objects.link(co); sc.camera = co
cd.clip_start = 0.01; cd.clip_end = 2000
co.rotation_mode = "QUATERNION"
W = args.get("walk")
if W:
    cd.sensor_fit = "AUTO"; cd.angle = math.radians(80)
    sc.frame_start = 1; sc.frame_end = len(W["cams"]); sc.render.fps = W["fps"]
    for i, k in enumerate(W["cams"]):
        co.location = k["pos"]
        co.rotation_quaternion = (V(k["target"]) - V(k["pos"])).to_track_quat("-Z", "Y")
        co.keyframe_insert("location", frame=i + 1); co.keyframe_insert("rotation_quaternion", frame=i + 1)
else:
    c = args["camera"]
    co.location = c["pos"]; co.rotation_quaternion = c["quat"]
    cd.sensor_fit = "VERTICAL"
    if c["persp"]:
        cd.angle_y = c["angle"]
    else:
        cd.type = "ORTHO"; cd.ortho_scale = c["ortho"]
sc.render.resolution_x = args["w"]; sc.render.resolution_y = args["h"]; sc.render.resolution_percentage = 100
eng = "CYCLES"
if args["quality"] == "draft":
    ids = [e.identifier for e in sc.render.bl_rna.properties["engine"].enum_items]
    eng = "BLENDER_EEVEE_NEXT" if "BLENDER_EEVEE_NEXT" in ids else ("BLENDER_EEVEE" if "BLENDER_EEVEE" in ids else "CYCLES")
sc.render.engine = eng
if sc.render.engine == "CYCLES":
    sc.cycles.samples = args["samples"]; sc.cycles.use_denoising = True
    try:
        prefs = bpy.context.preferences.addons["cycles"].preferences
        prefs.compute_device_type = "METAL"; prefs.get_devices()
        for dv in prefs.devices: dv.use = True
        sc.cycles.device = "GPU"
    except Exception:
        pass
sc.view_settings.view_transform = "AgX" if "AgX" in [v.identifier for v in sc.view_settings.bl_rna.properties["view_transform"].enum_items] else "Filmic"
if args["interior"]:
    sc.view_settings.exposure = -0.6
    sun.energy = 2.0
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


@tool("render", "Photoreal picture through Blender Cycles: view = current (the user's view), iso, front, rear, left, "
      "right, top, inside (room=...), dollhouse (roof and ceilings off); quality draft/final; size; returns the PNG "
      "path (Read it) and opens it for the user", mutates=False)
def render(view="current", room=None, quality="final", size="1600x1000", samples=None, show=True, location=None,
           date=None, time=None):
    view = _check_view(view)
    quality = str(quality).strip().lower()
    if quality not in QUALITIES:
        raise ToolFailed("unknown quality %r" % quality, "draft (EEVEE, fast) or final (Cycles)")
    w, h = _parse_size(size)
    sun = _sun(FreeCAD.ActiveDocument, location, date, time)
    if not FreeCAD.GuiUp:
        raise ToolFailed("render needs the FreeCAD window")
    blender = _blender()
    d = _doc()
    from .. import view3d
    cover = view in ("dollhouse", "inside") or view3d.is_dollhouse(d)
    meshes = _mesh_objects(d, skip_covers=(view == "dollhouse" or (view == "current" and view3d.is_dollhouse(d))))
    if not meshes:
        raise ToolFailed("nothing visible to render")
    work = tempfile.mkdtemp(prefix="aibridge_render_")
    obj = os.path.join(work, "scene.obj")
    nmat = _write_obj(meshes, obj)
    cam = _camera(view, room)
    bb = FreeCAD.BoundBox()
    for _n, v, _t, _c, _h in meshes:
        for p in v[:: max(1, len(v) // 50)]:
            bb.add(p)
    lights = _lights(d, view in ("inside", "dollhouse"))
    out = os.path.join(os.path.dirname(d.FileName) if d.FileName else work,
                       "%s_render_%s_%d.png" % (d.Name, view, int(time.time())))
    args = {"obj": obj, "out": out, "w": w, "h": h, "quality": str(quality),
            "samples": int(samples) if samples else (24 if quality == "draft" else 64),
            "camera": cam, "interior": view in ("inside", "dollhouse"), "lights": lights,
            "ground": [bb.Center.x / 1000.0, bb.Center.y / 1000.0, bb.ZMin / 1000.0] if view != "inside" else None,
            "grass": True, "sun": sun, "textures": _textures(d)}
    script = os.path.join(work, "render.py")
    open(script, "w").write(SCRIPT)
    env = {k: v for k, v in os.environ.items() if not k.startswith(("PYTHON", "DYLD_", "QT_"))}
    t0 = time.time()
    p = subprocess.run([blender, "-b", "--factory-startup", "-P", script, "--", json.dumps(args)], env=env,
                       capture_output=True, text=True, timeout=600)
    if not os.path.exists(out):
        tail = (p.stdout + p.stderr).strip().splitlines()[-8:]
        raise ToolFailed("Blender did not produce an image", " | ".join(tail)[-600:])
    if str(show).lower() not in ("0", "false", "no"):
        subprocess.Popen(["open", out])
    extra = (", sun %s %s (az %.0f, %.0f deg up)" % (sun.get("date"), sun.get("time"), sun["az"], sun["el"])) if sun else ""
    return {"summary": "Rendered %s view with Blender %s (%d objects, %d materials, %d lights%s) in %.0f s: %s" % (
        view, "Cycles" if quality != "draft" else "EEVEE", len(meshes), nmat, len(lights), extra, time.time() - t0,
        out), "path": out}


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


def run_walk(d, cams, w, h, fps, samples, out=None):
    """Render the camera keys to an MP4 with EEVEE in a background Blender; returns {path, seconds}."""
    blender = _blender()
    meshes = _mesh_objects(d, skip_covers=False)
    if not meshes:
        raise ToolFailed("nothing visible to render")
    work = tempfile.mkdtemp(prefix="aibridge_walk_")
    obj = os.path.join(work, "scene.obj")
    _write_obj(meshes, obj)
    bb = FreeCAD.BoundBox()
    for _n, v, _t, _c, _h in meshes:
        for p in v[:: max(1, len(v) // 50)]:
            bb.add(p)
    target = out or os.path.join(os.path.dirname(d.FileName) if d.FileName else work,
                                 "%s_walkthrough_%d.mp4" % (d.Name, int(time.time())))
    args = {"obj": obj, "out": os.path.join(work, "walk_"), "w": w, "h": h, "quality": "draft", "samples": samples,
            "camera": None, "interior": True, "lights": _lights(d, True), "grass": True, "sun": _sun(d),
            "ground": [bb.Center.x / 1000.0, bb.Center.y / 1000.0, bb.ZMin / 1000.0], "textures": _textures(d),
            "walk": {"cams": cams, "fps": fps}}
    script = os.path.join(work, "render.py")
    open(script, "w").write(SCRIPT)
    env = {k: v for k, v in os.environ.items() if not k.startswith(("PYTHON", "DYLD_", "QT_"))}
    t0 = time.time()
    p = subprocess.run([blender, "-b", "--factory-startup", "-P", script, "--", json.dumps(args)], env=env,
                       capture_output=True, text=True, timeout=max(300, 15 * len(cams)))
    got = sorted(glob.glob(os.path.join(work, "walk_*")), key=os.path.getmtime)
    got = [g for g in got if os.path.getsize(g) > 0]
    if not got:
        tail = (p.stdout + p.stderr).strip().splitlines()[-8:]
        raise ToolFailed("Blender did not produce a video", " | ".join(tail)[-600:])
    shutil.move(got[-1], target)
    return {"path": target, "seconds": time.time() - t0, "log": p.stdout[-2000:]}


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
    tx = live_textures()
    for m in bpy.data.materials: style(m, tx)
    for o in bpy.context.view_layer.objects:
        o.select_set(False)
world = bpy.data.worlds.new("World"); sc.world = world; world.use_nodes = True
nt = world.node_tree; bg = nt.nodes["Background"]
bg.inputs["Color"].default_value = (0.75, 0.85, 1.0, 1)   # soft sky light, the same as the still renders
bg.inputs["Strength"].default_value = 0.8
sun = bpy.data.lights.new("Sun", "SUN"); sun.energy = 3.5; sun.angle = math.radians(2)
so = bpy.data.objects.new("Sun", sun); sc.collection.objects.link(so)
setup_sun(sc, sun, so, bg, None, args.get("sun"))
for L in args["lights"]:
    add_light(sc, L)
if args["ground"] is not None:
    bpy.ops.mesh.primitive_plane_add(size=400, location=(args["ground"][0], args["ground"][1], args["ground"][2] - 0.002))
    g = bpy.context.active_object; g.name = "Ground"; gm = bpy.data.materials.new("ground"); b = bsdf(gm)
    b.inputs["Base Color"].default_value = (0.32, 0.42, 0.24, 1); b.inputs["Roughness"].default_value = 0.9
    g.data.materials.append(gm)
c = args["camera"]
cd = bpy.data.cameras.new("FreeCAD view"); co = bpy.data.objects.new("FreeCAD view", cd); sc.collection.objects.link(co)
sc.camera = co; co.location = c["pos"]; co.rotation_mode = "QUATERNION"; co.rotation_quaternion = c["quat"]
cd.sensor_fit = "VERTICAL"; cd.clip_start = 0.01; cd.clip_end = 2000
if c["persp"]: cd.angle_y = c["angle"]
else: cd.type = "ORTHO"; cd.ortho_scale = c["ortho"]
# real-time engine: steady quality while orbiting and light on the GPU (Cycles restarts noisy on every move and
# keeps the GPU at 100%, which made the whole Mac stutter); final stills still use Cycles
ids = [e.identifier for e in sc.render.bl_rna.properties["engine"].enum_items]
sc.render.engine = "BLENDER_EEVEE_NEXT" if "BLENDER_EEVEE_NEXT" in ids else ("BLENDER_EEVEE" if "BLENDER_EEVEE" in ids else "CYCLES")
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
    _write_obj(meshes, tmp)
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
    os.replace(tmp, obj)
    return obj, meshes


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
      "inside with room=, dollhouse). close=1 closes it", mutates=False)
def blender_live(view="current", room=None, close=False, location=None, date=None, time=None):
    view = _check_view(view)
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
    obj, meshes = _export_live(d, view, room)
    if p is not None and p.poll() is None and LIVE.get("doc") == d.Name:
        return {"summary": "live Blender window updated (%d pieces); it follows every change" % len(meshes)}
    if p is not None and p.poll() is None:
        p.terminate()
    cam = _camera(str(view).lower(), room)
    bb = FreeCAD.BoundBox()
    for _n, v, _t, _c, _h in meshes:
        for q in v[:: max(1, len(v) // 50)]:
            bb.add(q)
    lights = _lights(d, str(view).lower() in ("inside", "dollhouse") or any(
        "AIFinishPart" in o.PropertiesList for o in d.Objects))
    args = {"obj": obj, "camera": cam, "lights": lights, "sun": sun,
            "ground": [bb.Center.x / 1000.0, bb.Center.y / 1000.0, bb.ZMin / 1000.0] if bb.isValid() else None}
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
    return {"summary": "Opened a live Blender window with %d pieces in real-time rendered view: orbit with the middle "
                       "mouse button (or two-finger drag), zoom with the wheel/pinch; it updates whenever the model "
                       "changes in FreeCAD" % len(meshes)}
