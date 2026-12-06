"""Phase 0 FreeCAD-Python fixes in IFC export and native IFC: OUR-BIM-07 (GH#30614 holes, GH#32883 links),
GH#21399 several buildings, GH#16410 hybrid save. Geometry is read back with IfcOpenShell. Run with freecadcmd."""
import os, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import _harness
import FreeCAD
bad = []
TMP = tempfile.mkdtemp(prefix="p0_fcpy_ifc_")


def check(c, m, extra=None):
    print(("ok   " if c else "FAIL ") + m + ("" if c or extra is None else "  -> %s" % (extra,)))
    sys.stdout.flush()
    if not c:
        bad.append(m)


import Arch, Draft, Part
import ifcopenshell, ifcopenshell.geom
from FreeCAD import Vector as V
from importers import exportIFC


def mesh(product):
    """volume (m3) and bounding box corners (m) of an IFC product, openings applied, world coordinates"""
    st = ifcopenshell.geom.settings()
    st.set("use-world-coords", True)
    sh = ifcopenshell.geom.create_shape(st, product)  # keep sh alive while its geometry is read
    v, f = sh.geometry.verts, sh.geometry.faces
    P = [(v[i], v[i + 1], v[i + 2]) for i in range(0, len(v), 3)]
    vol = 0.0
    for i in range(0, len(f), 3):
        a, b, c = P[f[i]], P[f[i + 1]], P[f[i + 2]]
        vol += (a[0] * (b[1] * c[2] - b[2] * c[1]) - a[1] * (b[0] * c[2] - b[2] * c[0]) + a[2] * (b[0] * c[1] - b[1] * c[0])) / 6.0
    if not P:
        raise ValueError("no geometry for %s (verts %d)" % (product, len(v)))
    xs, ys, zs = zip(*P)
    return abs(vol), (min(xs), min(ys), min(zs)), (max(xs), max(ys), max(zs))


def world_shape(o):
    s = Part.getShape(o).copy()
    s.Placement = exportIFC.getParentPlacement(o).multiply(s.Placement)
    return s


def same(product, shape, tol=2e-3):
    vol, lo, hi = mesh(product)
    bb = shape.BoundBox
    want = (shape.Volume / 1e9, (bb.XMin / 1e3, bb.YMin / 1e3, bb.ZMin / 1e3), (bb.XMax / 1e3, bb.YMax / 1e3, bb.ZMax / 1e3))
    ok = abs(vol - want[0]) < tol and all(abs(a - b) < tol for a, b in zip(lo + hi, want[1] + want[2]))
    return ok, (round(vol, 4), [round(x, 3) for x in lo + hi], "want", round(want[0], 4), [round(x, 3) for x in want[1] + want[2]])


def export(objs, name, **prefs):
    p = exportIFC.getPreferences()
    p.update(prefs)
    path = os.path.join(TMP, name + ".ifc")
    exportIFC.export(objs, path, preferences=p)
    return ifcopenshell.open(path)


def named(f, label):
    return [p for p in f.by_type("IfcProduct") if p.Name == label and not p.is_a("IfcOpeningElement")]


def wall(d, y, name, length=4000):
    w = Arch.makeWall(Draft.make_line(V(0, y, 0), V(length, y, 0)), width=200, height=3000)
    w.Label = name
    return w


# ---- GH#30614: holes made with a Part Extrusion (reversed, symmetric, two lengths) and holes through an addition
d = FreeCAD.newDocument("P0Holes")
cases = [("Plain", dict(Dir=V(0, 1, 0), LengthFwd=600), -300), ("Reversed", dict(Dir=V(0, -1, 0), LengthFwd=600, Reversed=True), -300),
         ("Symmetric", dict(Dir=V(0, 1, 0), LengthFwd=600, Symmetric=True), 0), ("TwoLengths", dict(Dir=V(0, 1, 0), LengthFwd=100, LengthRev=500), 200)]
walls = []
for i, (name, kw, off) in enumerate(cases):
    y = i * 2000
    w = wall(d, y, "Hole" + name)
    r = Draft.make_wire([V(1000, y + off, 1000), V(2000, y + off, 1000), V(2000, y + off, 2000), V(1000, y + off, 2000)], closed=True, face=True)
    e = d.addObject("Part::Extrusion", "Ext" + name)
    e.Base, e.Solid, e.DirMode = r, True, "Custom"
    for k, v in kw.items():
        setattr(e, k, v)
    d.recompute()
    Arch.removeComponents([e], w)
    walls.append(w)
wa = wall(d, 10000, "HoleInAddition")
add = d.addObject("Part::Box", "Add"); add.Length, add.Width, add.Height = 1000, 200, 1000; add.Placement.Base = V(1000, 9900, 3000)
Arch.addComponents([add], wa)
h = d.addObject("Part::Box", "AddHole"); h.Length, h.Width, h.Height = 300, 600, 600; h.Placement.Base = V(1200, 9700, 3200)
Arch.removeComponents([h], wa)
d.recompute()
f = export(walls + [wa], "holes", FORCE_BREP=False)
for w in walls:
    check(abs(w.Shape.Volume / 1e9 - 2.2) < 1e-6, "GH#30614 setup: %s has its hole in FreeCAD" % w.Label, w.Shape.Volume / 1e9)
    ok, info = same(named(f, w.Label)[0], w.Shape)
    check(ok, "GH#30614: %s keeps its hole in the IFC" % w.Label, info)
vol = mesh(named(f, "HoleInAddition")[0])[0] + mesh(named(f, "Add")[0])[0]
check(abs(vol - wa.Shape.Volume / 1e9) < 1e-3 and len(named(f, "Add")[0].HasOpenings) == 1, "GH#30614: a hole through an addition is exported", (vol, wa.Shape.Volume / 1e9))

# ---- GH#32883: App::Link objects are exported with geometry at the right place
for brep in (False, True):
    for link_first in (False, True):
        tag = "brep=%s link_first=%s" % (brep, link_first)
        d = FreeCAD.newDocument("P0Links")
        src = d.addObject("Part::Box", "Src"); src.Length, src.Width, src.Height = 500, 300, 700; src.Placement.Base = V(20000, 0, 0); src.Label = "Src"
        wsrc = wall(d, 5000, "WallSrc", 2000)
        links = {}
        def link(name, target, pl, **kw):
            l = d.addObject("App::Link", name); l.LinkedObject = target; l.Placement = pl; l.Label = name
            for k, v in kw.items():
                setattr(l, k, v)
            links[name] = l
            return l
        link("LinkMoved", src, FreeCAD.Placement(V(1000, 2000, 300), FreeCAD.Rotation()))
        link("LinkRotated", src, FreeCAD.Placement(V(3000, 0, 0), FreeCAD.Rotation(V(0, 0, 1), 30)))
        link("LinkTransform", src, FreeCAD.Placement(V(0, 1000, 0), FreeCAD.Rotation(V(0, 0, 1), 90)), LinkTransform=True)
        link("LinkScaled", src, FreeCAD.Placement(V(6000, 0, 0), FreeCAD.Rotation()), ScaleVector=V(2, 2, 2))
        link("LinkCount", src, FreeCAD.Placement(V(8000, 0, 0), FreeCAD.Rotation()), ElementCount=3)
        link("LinkWall", wsrc, FreeCAD.Placement(V(0, 3000, 0), FreeCAD.Rotation(V(0, 0, 1), 15)))
        part = d.addObject("App::Part", "Part"); part.Placement = FreeCAD.Placement(V(0, 0, 4000), FreeCAD.Rotation(V(0, 0, 1), 45))
        inpart = link("LinkInPart", src, FreeCAD.Placement(V(500, 0, 0), FreeCAD.Rotation()))
        part.addObject(inpart)
        level = Arch.makeBuildingPart([]); level.Label = "Level"; level.IfcType = "Building Storey"
        inlevel = link("LinkInLevel", src, FreeCAD.Placement(V(12000, 0, 0), FreeCAD.Rotation()))
        level.addObject(inlevel)
        d.recompute()
        for i, e in enumerate(links["LinkCount"].ElementList):
            e.Placement.Base = V(0, i * 1000, 0)
        d.recompute()
        flat = [l for n, l in links.items() if n not in ("LinkInPart", "LinkInLevel")]
        objs = (flat + [src, wsrc] if link_first else [src, wsrc] + flat) + [part, level]
        try:
            f = export(objs, "links_%s_%s" % (brep, link_first), FORCE_BREP=brep, STORE_UID=True)
        except Exception as e:
            check(False, "GH#32883 (%s): export runs" % tag, repr(e))
            continue
        fails = []
        for name, l in list(links.items()) + [("Src", src), ("WallSrc", wsrc)]:
            ps = named(f, name)
            if len(ps) != 1 or not ps[0].Representation:
                fails.append((name, "products: %d" % len(ps)))
                continue
            try:
                ok, info = same(ps[0], world_shape(l))
            except Exception as e:
                ok, info = False, repr(e)
            if not ok:
                fails.append((name, info))
        check(not fails, "GH#32883 (%s): 8 links and both bases have the FreeCAD volume and position" % tag, fails)
        guids = [p.GlobalId for p in f.by_type("IfcProduct")]
        check(len(guids) == len(set(guids)), "GH#32883 (%s): every product has its own GlobalId" % tag)
        st = [s for s in f.by_type("IfcBuildingStorey") if s.Name == "Level"]
        inside = [e.Name for r in (st[0].ContainsElements if st else []) for e in r.RelatedElements]
        check("LinkInLevel" in inside, "GH#32883 (%s): a link inside a level is contained in that storey" % tag, inside)
        if not brep and not link_first:
            n = len(f.by_type("IfcRepresentationMap"))
            check(n >= 1 and named(f, "LinkMoved")[0].Representation.Representations[0].RepresentationType == "MappedRepresentation",
                  "GH#32883: plain links share the base geometry (mapped items)", n)
        if not brep:
            # the wall stores its own UID at the first export: exporting its link must not replace it
            before = dict(wsrc.IfcData)
            f2 = export(objs, "links_again_%s" % link_first, FORCE_BREP=brep, STORE_UID=True)
            check(named(f2, "LinkMoved")[0].GlobalId == named(f, "LinkMoved")[0].GlobalId, "GH#32883 (%s): a link keeps its GlobalId on the next export" % tag)
            ids = (before.get("IfcUID"), wsrc.IfcData.get("IfcUID"), named(f2, "WallSrc")[0].GlobalId, named(f2, "LinkWall")[0].GlobalId)
            check(bool(ids[0]) and ids[0] == ids[1] == ids[2] != ids[3] and dict(wsrc.IfcData) == before,
                  "GH#32883 (%s): the linked object keeps its own UID, the link has another" % tag, ids)

# ---- GH#21399: every storey is aggregated to its own building, every building to its own site
d = FreeCAD.newDocument("P0Buildings")
levels = {}
bldgs = []
for b in ("A", "B"):
    ls = []
    for n in (1, 2):
        w = wall(d, 0 if b == "A" else 20000, "Wall%s%d" % (b, n))
        w.Placement.Base = V(0, 0, (n - 1) * 3000)
        lv = Arch.makeFloor([w]); lv.Label = "Level%s%d" % (b, n)
        ls.append(lv)
    bd = Arch.makeBuilding(ls); bd.Label = "Building" + b
    bldgs.append(bd)
    levels[bd.Label] = [l.Label for l in ls]
site = Arch.makeSite(bldgs); site.Label = "Site"
d.recompute()
f = export([site], "buildings")
tree = {}
for bd in f.by_type("IfcBuilding"):
    tree[bd.Name] = sorted(o.Name for r in bd.IsDecomposedBy for o in r.RelatedObjects)
check(tree == {k: sorted(v) for k, v in levels.items()}, "GH#21399: storeys are under their own building", tree)
multi = [s.Name for s in f.by_type("IfcBuildingStorey") + f.by_type("IfcBuilding") if len(s.Decomposes) != 1]
check(not multi, "GH#21399: every storey and building has exactly one parent", multi)
sites = {s.Name: sorted(o.Name for r in s.IsDecomposedBy for o in r.RelatedObjects) for s in f.by_type("IfcSite")}
check(sites == {"Site": ["BuildingA", "BuildingB"]}, "GH#21399: both buildings are under the site", sites)
walls_in = {s.Name: sorted(e.Name for r in s.ContainsElements for e in r.RelatedElements) for s in f.by_type("IfcBuildingStorey")}
check(walls_in == {"Level%s%d" % (b, n): ["Wall%s%d" % (b, n)] for b in "AB" for n in (1, 2)}, "GH#21399: every wall is in its own storey", walls_in)
# one building, storeys given loose (not in the building): still attached to it as before
d = FreeCAD.newDocument("P0Loose")
w = wall(d, 0, "W"); lv = Arch.makeFloor([w]); lv.Label = "Loose"; bd = Arch.makeBuilding([]); bd.Label = "Only"
d.recompute()
f = export([bd, lv], "loose")
tree = {b.Name: [o.Name for r in b.IsDecomposedBy for o in r.RelatedObjects] for b in f.by_type("IfcBuilding")}
check(tree == {"Only": ["Loose"]}, "GH#21399: a storey outside any building still goes to the first building", tree)

# ---- GH#16410: saving the FCStd saves the IFC first, so the saved document holds Modified=False
try:
    from nativeifc import ifc_tools, ifc_observer
    d = FreeCAD.newDocument("P0Hybrid")
    proj = ifc_tools.create_document_object(d, silent=True)
    ifc_path = os.path.join(TMP, "hybrid.ifc"); fc_path = os.path.join(TMP, "hybrid.FCStd")
    proj.IfcFilePath = ifc_path
    proj.Modified = True
    d.recompute()
    obs = ifc_observer.ifc_observer.__new__(ifc_observer.ifc_observer)  # __init__ needs the window
    FreeCAD.addDocumentObserver(obs)
    try:
        d.saveAs(fc_path)
    finally:
        FreeCAD.removeDocumentObserver(obs)
    check(os.path.exists(ifc_path) and os.path.getsize(ifc_path) > 100, "GH#16410: the IFC file is written during the FreeCAD save")
    check(proj.Modified is False, "GH#16410: the project is marked saved")
    name = proj.Name
    FreeCAD.closeDocument(d.Name)
    d2 = FreeCAD.openDocument(fc_path)
    check(d2.getObject(name).Modified is False, "GH#16410: the saved FCStd holds Modified=False (no second save needed)")
except Exception as e:
    import traceback
    traceback.print_exc()
    check(False, "GH#16410: hybrid save test runs", repr(e))

_harness.summary(bad, "FAILED: %s" % bad)
