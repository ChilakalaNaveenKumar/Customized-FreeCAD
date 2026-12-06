"""The downloaded asset library (people, Poly Haven / FreeCAD-library models, textures, materials, skies): find,
place, apply. The window gets a light copy; renders load the original file at the same spot."""
import glob
import json
import os
import re
import sqlite3
import zipfile

import FreeCAD
from FreeCAD import Vector

from .. import units
from ..registry import ToolFailed, doc as _doc, obj as _obj, tool
from . import finish

LIB = os.path.expanduser(os.environ.get("AIBRIDGE_LIBRARY", "~/workarea/ai-cad/library"))
DB = os.path.join(LIB, "catalog.sqlite")
KINDS = {"model": ("static_model",), "person": ("person",), "texture": ("texture", "material"),
         "material": ("texture", "material"), "hdri": ("hdri",), "sky": ("hdri",)}
DEFAULT_KINDS = ("person", "static_model", "texture", "material", "hdri")
FACING = {"south": 0, "east": 90, "north": 180, "west": -90}
DOCS = {
    "asset_find": {"query": "plain words, e.g. 'armchair', 'potted plant', 'oak floor', 'woman', 'sunset sky'",
                   "kind": "person, model, texture (also material) or hdri; default all",
                   "downloaded": "1 (default) only what is on this computer; 0 also lists catalogue items not downloaded",
                   "limit": "how many results, 1-40 (default 12)",
                   "result": "id, name, size, licence and ready (downloaded); hdri results give the file for render_env",
                   "example": "asset_find query='armchair' kind=model"},
    "asset_place": {"asset": "an id from asset_find (people:woman_casual, polyhaven:ArmChair_01) or a name",
                    "at": "centre point 'x,y' with units", "room": "room name: its centre, on its floor",
                    "facing": "south (default), east, north, west, or degrees",
                    "height": "scale to this height (people: their body height)",
                    "elevation": "height of its base above the floor (default: the room's or level's floor top)",
                    "name": "label for the placed object (default the asset's name)",
                    "people": "clothed men, women, children, elderly; standing or sitting (sitting ones: feet on the floor, "
                              "place them at a chair); asset_find query='woman sitting'",
                    "example": "asset_place asset=people:woman_casual room=Living facing=east"},
    "material_apply": {"refs": "object labels (floor slab, wall, worktop), comma separated",
                       "material": "an asset_find texture/material id or a name like 'oak floor'",
                       "size": "real size of one image repeat, e.g. 2m; default the scan's own size",
                       "example": "material_apply refs=Floor material=ambientcg:WoodFloor052 size=2m"},
}


def _db():
    if not os.path.exists(DB):
        raise ToolFailed("the asset catalogue is missing (%s)" % DB, "run library/tools/build_catalog.py")
    c = sqlite3.connect(DB)
    c.row_factory = sqlite3.Row
    return c


def _ready(r):
    p = r["file_path"]
    return bool(p) and os.path.exists(p)


def _search(text, kinds, downloaded, limit):
    words = re.findall(r"[\w]+", str(text).lower())
    if not words:
        raise ToolFailed("say what to look for", "e.g. asset_find query='armchair'")
    c = _db()
    q = "SELECT item.* FROM item_fts JOIN item ON item.rowid = item_fts.rowid WHERE item_fts MATCH ? " \
        "AND item.kind IN (%s) ORDER BY bm25(item_fts) LIMIT 400" % ",".join("?" * len(kinds))
    rows = []
    for joiner in (" AND ", " OR "):   # every word first; any word if that finds nothing
        rows = c.execute(q, [joiner.join('"%s"*' % w for w in words)] + list(kinds)).fetchall()
        if downloaded:
            rows = [r for r in rows if _ready(r)]
        if rows:
            break
    rows.sort(key=lambda r: not _ready(r))   # stable: keeps relevance order within ready / not ready
    return rows[:limit]


def _row(asset):
    """An asset by id, or the best downloaded match for a name."""
    c = _db()
    r = c.execute("SELECT * FROM item WHERE id = ?", (str(asset),)).fetchone()
    if r is None:
        hits = _search(asset, DEFAULT_KINDS, True, 1)
        if not hits:
            raise ToolFailed("no downloaded asset matches %r" % asset, "asset_find query=... lists what there is")
        r = hits[0]
    if not _ready(r):
        raise ToolFailed("%s is in the catalogue but not downloaded" % r["id"], "pick one asset_find marks ready")
    return r


def _params(r):
    try:
        return json.loads(r["params_json"] or "{}") or {}
    except ValueError:
        return {}


def _size(r):
    p = _params(r)
    if r["kind"] == "person":
        return "%.2f m tall" % p.get("height_m", 0)
    dm = p.get("dimensions")
    if isinstance(dm, (list, tuple)) and dm:
        return " x ".join("%.2f m" % (float(v) / 1000.0) for v in dm)
    return None


@tool("asset_find", "Search the downloaded library: people, ready-made models (chairs, plants, lamps, decor), "
      "textures/materials (wood floor, brick, marble...) and HDRI skies. query in plain words; kind = person, model, "
      "texture, hdri (default all); downloaded=0 also lists catalogue items not on this computer", mutates=False)
def asset_find(query, kind=None, downloaded=True, limit=12):
    if kind is not None and str(kind).lower() not in KINDS:
        raise ToolFailed("unknown kind %r" % kind, "one of " + ", ".join(KINDS))
    kinds = KINDS[str(kind).lower()] if kind else DEFAULT_KINDS
    dl = str(downloaded).lower() not in ("0", "false", "no")
    rows = _search(query, kinds, dl, max(1, min(int(limit), 40)))
    out = []
    for r in rows:
        e = {"id": r["id"], "name": r["name"], "kind": r["kind"], "category": r["category"], "ready": _ready(r),
             "licence": r["licence"]}
        s = _size(r)
        if s:
            e["size"] = s
        if r["kind"] in ("hdri",) and _ready(r):
            e["file"] = r["file_path"]
        out.append(e)
    how = {"person": "asset_place", "static_model": "asset_place", "texture": "material_apply",
           "material": "material_apply", "hdri": "render_env sky=hdri hdri=<file>"}
    used = sorted({how[e["kind"]] for e in out if e["kind"] in how})
    return {"summary": "%d match(es) for %r%s; use with %s" % (len(out), str(query), "" if dl else " (any)",
                                                              ", ".join(used) or "-"), "assets": out}


# ------------------------------------------------------------------ placing

def _shapes_bb(objs):
    bb = FreeCAD.BoundBox()
    for o in objs:
        if o.TypeId == "Part::Feature" and not o.Shape.isNull() and o.Shape.Faces:
            g = o.Shape.copy()
            g.Placement = o.getGlobalPlacement()
            bb.add(g.BoundBox)
        elif o.TypeId == "Mesh::Feature":
            bb.add(o.Mesh.BoundBox)
    return bb


GROUP = "Asset sources"


def _in_group(o):
    return any(g.TypeId == "App::DocumentObjectGroup" and g.Label == GROUP for g in o.InList)


def _stored(d):
    """({(asset key, part number): stored mesh}, [(duplicate, the one to use)]); meshes in the hidden group win."""
    have, extra = {}, []
    ms = [o for o in d.Objects if o.TypeId == "Mesh::Feature" and "AIAssetPart" in o.PropertiesList]
    for o in sorted(ms, key=lambda o: not _in_group(o)):
        k = (o.AIAssetSource, o.AIAssetPart)
        if k in have:
            extra.append((o, have[k]))
        else:
            have[k] = o
    return have, extra


def share(d):
    """One stored mesh per asset part: links to a duplicate (FreeCAD copies the mesh along with a copied asset) go
    to the first one, and stored meshes that came in loose are filed in the hidden group."""
    have, extra = _stored(d)
    for dup, keep in extra:
        for x in dup.InList:
            if x.TypeId == "App::Link" and x.LinkedObject is not None and x.LinkedObject.Name == dup.Name:
                x.LinkedObject = keep
        d.removeObject(dup.Name)
    loose = [o for o in have.values() if not _in_group(o)]
    if loose:
        grp = finish.group(d, GROUP)
        grp.Visibility = False
        for o in loose:
            grp.addObject(o)
            o.Visibility = False
    return len(extra)


def sweep(d):
    """Remove stored meshes no placed asset shows any more, and the hidden group once it is empty."""
    idle = [o for o in d.Objects if o.TypeId == "Mesh::Feature" and "AIAssetSource" in o.PropertiesList
            and not any(x.TypeId == "App::Link" for x in o.InList)]
    for o in idle:
        d.removeObject(o.Name)
    if idle:
        for g in [o for o in d.Objects if o.TypeId == "App::DocumentObjectGroup" and o.Label == GROUP and not o.Group]:
            d.removeObject(g.Name)
    return len(idle)


def _sources(d, parts, height, key, have):
    """The asset's Mesh::Features, stored once per asset and size in a hidden group (OBJ files in metres, together
    centred on their base and scaled to height). have: the stored mesh per part, None where it must be made."""
    import Mesh
    ms = [(Mesh.Mesh(f), c) for f, c in parts]
    empty = [os.path.basename(f) for (f, _c), (m, _c2) in zip(parts, ms) if m.CountFacets == 0]
    if empty or not ms:
        raise ToolFailed("the asset's window copy could not be read (%s)" % (", ".join(empty) or "no parts"),
                         "its cad/ folder is damaged: delete that folder so it is made again, or pick another asset")
    bb = FreeCAD.BoundBox()
    for m, _c in ms:
        bb.add(m.BoundBox)
    f = (units.length(height) / 1000.0 / bb.ZLength) if height is not None else 1.0
    shift = (-bb.Center.x, -bb.Center.y, -bb.ZMin)
    t = FreeCAD.Matrix()
    t.move(Vector(*shift))
    sc = FreeCAD.Matrix()
    sc.scale(1000.0 * f, 1000.0 * f, 1000.0 * f)
    grp = finish.group(d, GROUP)
    grp.Visibility = False
    out = []
    for i, (m, c) in enumerate(ms):
        if have[i] is not None:
            out.append(have[i])
            continue
        m.transform(sc.multiply(t))
        o = d.addObject("Mesh::Feature", "AssetMesh")
        o.Mesh = m
        o.Placement = FreeCAD.Placement()   # assigning Mesh sets Placement from the mesh; keep it at the origin
        o.Label = "%s mesh %d" % (key, i + 1)
        for prop, val in (("AIAssetSource", key), ("AIAssetFit", json.dumps([shift, f, bb.ZLength * f]))):
            o.addProperty("App::PropertyString", prop, "AI", "shared mesh of a library asset")
            setattr(o, prop, val)
        o.addProperty("App::PropertyInteger", "AIAssetPart", "AI", "which part of the asset this mesh is")
        o.AIAssetPart = i
        o.addProperty("App::PropertyColor", "AIColor", "AI", "colour (also used by headless renders)")
        o.AIColor = tuple(c)
        o.Visibility = False
        if FreeCAD.GuiUp and o.ViewObject is not None:
            o.ViewObject.ShapeColor = tuple(c)
        grp.addObject(o)
        out.append(o)
    return out


def _meshes(d, parts, height, label, asset):
    """One App::Link per mesh of the asset; every placement of the same asset and size shares the stored meshes."""
    key = "%s|%s" % (asset, "" if height is None else "%.3f" % units.length(height))
    share(d)
    have = _stored(d)[0]
    src = [have.get((key, i)) for i in range(len(parts))]
    if None in src or not src:   # only the missing parts are made: a set is never stored twice
        src = _sources(d, parts, height, key, src)
    shift, f, tall = json.loads(src[0].AIAssetFit)
    out = []
    for s in src:
        o = d.addObject("App::Link", "Body")
        o.LinkedObject = s
        o.Label = "%s shape" % label if len(src) == 1 else "%s part %d" % (label, len(out) + 1)
        o.addProperty("App::PropertyColor", "AIColor", "AI", "colour (also used by headless renders)")
        o.AIColor = s.AIColor
        out.append(o)
    return out, tuple(shift), f, tall


def _person(d, r, height):
    """Clothed MakeHuman people: per-material light copies in the window, the textured glb in renders."""
    glb = r["file_path"]
    objs, shift, f, tall = _meshes(d, proxy(glb), height, r["name"], r["id"])
    return objs, glb, shift, f, tall


def _srgb(c):
    return tuple(max(0.0, min(1.0, v)) ** (1 / 2.2) for v in c[:3])


def proxy(gltf):
    """cad/ folder of light per-material OBJs for a glTF (made once by Blender)."""
    out = os.path.join(os.path.dirname(gltf), "cad")
    if not os.path.exists(os.path.join(out, "cad.json")):
        import subprocess
        from .render import _blender
        subprocess.run([_blender(), "-b", "--python", os.path.join(LIB, "tools", "gltf_proxies.py"), "--", gltf],
                       capture_output=True, timeout=600)
    j = os.path.join(out, "cad.json")
    if not os.path.exists(j):
        raise ToolFailed("could not convert %s for the window" % os.path.basename(gltf))
    return [(os.path.join(out, x["file"]), _srgb(x["colour"])) for x in json.load(open(j))["parts"]]


def _model(d, r, height):
    path = r["file_path"]
    if r["source"] == "polyhaven":
        files = glob.glob(os.path.join(path if os.path.isdir(path) else os.path.dirname(path), "*.gltf"))
        path = files[0] if files else path
    ext = os.path.splitext(path)[1].lower()
    if ext in (".gltf", ".glb"):
        objs, shift, f, tall = _meshes(d, proxy(path), height, r["name"], r["id"])
        return objs, path, shift, f, tall
    if height is not None:
        raise ToolFailed("this model comes at its real size", "leave height out")
    before = set(o.Name for o in d.Objects)
    if ext in (".step", ".stp", ".iges", ".igs"):
        import Import
        Import.insert(path, d.Name)
    elif ext == ".fcstd":
        d.mergeProject(path)
    else:
        raise ToolFailed("cannot place a .%s asset" % ext.lstrip("."))
    FreeCAD.setActiveDocument(d.Name)
    new = [o for o in d.Objects if o.Name not in before]
    if not new:
        raise ToolFailed("%s held nothing FreeCAD could read" % os.path.basename(path))
    top = [o for o in new if not o.getParentGeoFeatureGroup() and not o.getParentGroup()
           and o.TypeId not in ("App::Origin", "App::Line", "App::Plane", "App::Point")]
    bb = _shapes_bb(new)
    if not bb.isValid():
        raise ToolFailed("%s has no solid shape to place" % os.path.basename(path))
    shift_mm = Vector(-bb.Center.x, -bb.Center.y, -bb.ZMin)
    for o in top:
        if hasattr(o, "Placement"):
            o.Placement = FreeCAD.Placement(shift_mm, FreeCAD.Rotation()).multiply(o.Placement)
    return top, None, (shift_mm.x / 1000.0, shift_mm.y / 1000.0, shift_mm.z / 1000.0), 1.0, bb.ZLength / 1000.0


@tool("asset_place", "Put a library asset (asset_find) into the model: a person, or a ready-made model "
      "(armchair, plant, lamp...). asset = id or name; room=<name> (centre) or at='x,y'; facing south/east/north/west "
      "or an angle; elevation; height scales it (e.g. 1.75m for a person); name. Renders use the full-detail original")
def asset_place(asset, at=None, room=None, facing="south", elevation=None, height=None, name=None):
    d = _doc()
    r = _row(asset)
    if r["kind"] not in ("person", "static_model"):
        raise ToolFailed("%s is a %s, not something to place" % (r["id"], r["kind"]),
                         "textures go on surfaces with material_apply")
    from . import interior
    import Part
    rname, rpts, rz, rh = None, None, 0.0, None
    if room is not None:
        rname, (rpts, rz, rh) = finish._room(d, room)
        rz, rh = interior._room_level_z(d, rname, rz, rh)
    if at is not None:
        p = units.point(at)
    elif rpts is not None:
        c = Part.Face(Part.makePolygon(rpts + [rpts[0]])).CenterOfMass
        p = Vector(c.x, c.y, 0)
    else:
        raise ToolFailed("say where: room=<name> or at='x,y'")
    z = units.length(elevation) if elevation is not None else interior._floor_top(d, rname, rz or 0.0)
    fs = str(facing).strip().lower()
    try:
        ang = FACING[fs] if fs in FACING else float(fs.rstrip("°deg"))
    except ValueError:
        raise ToolFailed("facing must be south, east, north, west or an angle")
    if r["kind"] == "person":
        objs, real, shift, f, tall = _person(d, r, height)
    else:
        objs, real, shift, f, tall = _model(d, r, height)
    asm = d.addObject("App::Part", "Asset")
    for o in objs:
        asm.addObject(o)
    props = (("AIKind", "App::PropertyString", "person" if r["kind"] == "person" else "asset", "what it is"),
             ("AIAsset", "App::PropertyString", r["id"], "library id"),
             ("AIAssetFile", "App::PropertyString", real or "", "full-detail file renders load in its place"),
             ("AIAssetShift", "App::PropertyString", "%.6f,%.6f,%.6f" % shift, "file metres -> centred on its base"),
             ("AIAssetScale", "App::PropertyFloat", f, "uniform scale from the file"),
             ("AILicence", "App::PropertyString", "%s; %s" % (r["licence"], r["attribution"] or ""), "licence"))
    for prop, typ, val, doc in props:
        asm.addProperty(typ, prop, "AI", doc)
        setattr(asm, prop, val)
    asm.Label = name or r["name"]
    asm.Placement = FreeCAD.Placement(Vector(p.x, p.y, z), FreeCAD.Rotation(Vector(0, 0, 1), ang))
    finish.group(d, "People" if r["kind"] == "person" else "Furniture").addObject(asm)
    d.recompute()
    interior._relabel(d, asm.Placement.Base)
    where = " in %s" % rname if rname else ""
    return {"id": asm.Label, "summary": "%s (%s) at (%s, %s)%s, %.2f m tall, facing %s%s" % (
        asm.Label, r["id"], units.fmt_len(p.x), units.fmt_len(p.y), where, tall, fs,
        "" if real else "; renders use the same geometry")}


# ------------------------------------------------------------------ surfaces

def _unpacked(r):
    """Folder of image maps for a texture/material (ambientCG zips are unpacked once)."""
    p = r["file_path"]
    if p.lower().endswith(".zip"):
        out = os.path.join(LIB, "ambientcg", "unpacked", r["id"].split(":", 1)[1])
        if not os.path.isdir(out):
            with zipfile.ZipFile(p) as z:
                z.extractall(out + ".part")
            os.replace(out + ".part", out)
        return out
    return p if os.path.isdir(p) else os.path.dirname(p)


def colour_map(folder):
    for pat in ("*_diff_*", "*Color*", "*diffuse*", "*albedo*", "*_col_*"):
        hit = sorted(glob.glob(os.path.join(folder, pat + ".jpg")) + glob.glob(os.path.join(folder, pat + ".png")))
        if hit:
            return hit[0]
    return None


@tool("material_apply", "Real material images on surfaces (floors, walls, worktops): material = an asset_find "
      "texture id or name (oak floor, brick, marble); refs = object labels; size = real size of one image repeat "
      "(default the scan's own size, else 2m). Shows in render, blender_live and walkthrough")
def material_apply(refs, material, size=None):
    r = _row(material)
    if r["kind"] not in ("texture", "material"):
        raise ToolFailed("%s is a %s, not a surface material" % (r["id"], r["kind"]))
    folder = _unpacked(r)
    img = colour_map(folder)
    if img is None:
        raise ToolFailed("%s has no colour image" % r["id"])
    if size is None:
        dm = _params(r).get("dimensions")
        size = "%gmm" % float(dm[0]) if isinstance(dm, (list, tuple)) and dm else "2m"
    from . import bimx
    res = bimx.texture.__wrapped__(refs=refs, image=img, size=size)
    res["summary"] = "%s (%s): %s" % (r["name"], r["id"], res["summary"])
    return res
