"""Review 2026-12-06, IFC export: Draft array of a link, link chains, links to another document, a colour set on
a link, openings next to additions, plain extrusions stay swept solids, faces with fewer than 3 edges.
Geometry is read back with IfcOpenShell. Run with freecadcmd."""
import os, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import _harness
import FreeCAD
bad = []
TMP = tempfile.mkdtemp(prefix="rv_fcpy_ifc_")


def check(c, m, extra=None):
    print(("ok   " if c else "FAIL ") + m + ("" if c or extra is None else "  -> %s" % (extra,)))
    sys.stdout.flush()
    if not c:
        bad.append(m)


import Arch, Draft, Part
import ifcopenshell, ifcopenshell.geom
from FreeCAD import Vector as V, Placement as P, Rotation as R
from importers import exportIFC


def mesh(product):
    """volume (m3) and bounding box corners (m) of an IFC product, openings applied, world coordinates"""
    st = ifcopenshell.geom.settings()
    st.set("use-world-coords", True)
    sh = ifcopenshell.geom.create_shape(st, product)  # keep sh alive while its geometry is read
    v, f = sh.geometry.verts, sh.geometry.faces
    pts = [(v[i], v[i + 1], v[i + 2]) for i in range(0, len(v), 3)]
    vol = 0.0
    for i in range(0, len(f), 3):
        a, b, c = pts[f[i]], pts[f[i + 1]], pts[f[i + 2]]
        vol += (a[0] * (b[1] * c[2] - b[2] * c[1]) - a[1] * (b[0] * c[2] - b[2] * c[0]) + a[2] * (b[0] * c[1] - b[1] * c[0])) / 6.0
    if not pts:
        raise ValueError("no geometry for %s" % product)
    xs, ys, zs = zip(*pts)
    return abs(vol), (min(xs), min(ys), min(zs)), (max(xs), max(ys), max(zs))


def want(shape):
    bb = shape.BoundBox
    return shape.Volume / 1e9, (bb.XMin / 1e3, bb.YMin / 1e3, bb.ZMin / 1e3), (bb.XMax / 1e3, bb.YMax / 1e3, bb.ZMax / 1e3)


def close(got, exp, tol=2e-3):
    return abs(got[0] - exp[0]) < tol and all(abs(a - b) < tol for a, b in zip(got[1] + got[2], exp[1] + exp[2]))


def bbkey(t):
    return [round(x, 2) for x in t[1]]


def rounded(t):
    return round(t[0], 4), [round(x, 3) for x in t[1] + t[2]]


def world_shape(o):
    s = Part.getShape(o).copy()
    s.Placement = exportIFC.getParentPlacement(o).multiply(s.Placement)
    return s


def same(product, shape):
    try:
        got = mesh(product)
    except Exception as e:
        return False, repr(e)
    return close(got, want(shape)), (rounded(got), "want", rounded(want(shape)))


def export(objs, name, colors=None, **prefs):
    p = exportIFC.getPreferences()
    p.update(prefs)
    path = os.path.join(TMP, name + ".ifc")
    exportIFC.export(objs, path, colors=colors, preferences=p)
    return ifcopenshell.open(path)


def try_export(label, *a, **k):
    try:
        return export(*a, **k)
    except Exception as e:
        check(False, label + ": export runs", repr(e))
        return None


def named(f, label):
    return [p for p in f.by_type("IfcProduct") if p.Name == label and not p.is_a("IfcOpeningElement")]


def reptype(product):
    rep = product.Representation
    return rep.Representations[0].RepresentationType if rep else None


def colour(f, product):
    """(r, g, b) of the surface styles on the body of a product, through its mapped items"""
    items = list(product.Representation.Representations[0].Items) if product.Representation else []
    for it in list(items):
        if it.is_a("IfcMappedItem"):
            items += list(it.MappingSource.MappedRepresentation.Items)
    found = set()
    for it in items:
        for si in it.StyledByItem:
            for e in f.traverse(si):
                if e.is_a("IfcColourRgb"):
                    found.add((round(e.Red, 3), round(e.Green, 3), round(e.Blue, 3)))
    return sorted(found)


def box(d, name, size, pos):
    b = d.addObject("Part::Box", name)
    b.Length, b.Width, b.Height = size
    b.Placement.Base = pos
    b.Label = name
    return b


def link(d, name, target, pl, **kw):
    l = d.addObject("App::Link", name)
    l.LinkedObject = target
    l.Placement = pl
    l.Label = name
    for k, v in kw.items():
        setattr(l, k, v)
    return l


# ---- a Draft ortho array whose Base is an App::Link (export aborted with AttributeError)
for plain in (True, False):
    tag = "array of a %s link" % ("plain" if plain else "scaled")
    d = FreeCAD.newDocument("RvArray")
    src = box(d, "Src", (500, 300, 700), V(20000, 0, 0))
    kw = {} if plain else {"ScaleVector": V(2, 2, 2)}
    lnk = link(d, "ArrBase", src, P(V(1000, 2000, 300), R(V(0, 0, 1), 30)), **kw)
    d.recompute()
    arr = Draft.make_ortho_array(lnk, v_x=V(3000, 0, 0), v_y=V(0, 2500, 0), v_z=V(0, 0, 1000), n_x=3, n_y=2, n_z=1, use_link=False)
    arr.Label = "Arr"
    arr.Placement.Base = V(0, 0, 500)
    d.recompute()
    exp = sorted((want(s) for s in arr.Shape.Solids), key=bbkey)
    check(len(exp) == 6, "%s: setup has 6 solids in FreeCAD" % tag, len(exp))
    for order, objs in (("array only", [arr]), ("link first", [lnk, src, arr]), ("array first", [arr, src, lnk])):
        f = try_export("%s (%s)" % (tag, order), objs, "array_%s_%s" % (plain, order.replace(" ", "_")))
        if not f:
            continue
        asm = named(f, "Arr")
        parts = [o for a in asm for r in a.IsDecomposedBy for o in r.RelatedObjects]
        try:
            got = sorted((mesh(p) for p in parts), key=bbkey)
        except Exception as e:
            got = repr(e)
        ok = len(parts) == 6 and not isinstance(got, str) and all(close(g, e) for g, e in zip(got, exp))
        check(ok, "%s (%s): 6 elements with the FreeCAD volume and position" % (tag, order),
              (len(parts), got if isinstance(got, str) else [rounded(g) for g in got], "want", [rounded(e) for e in exp]))
        guids = [p.GlobalId for p in f.by_type("IfcProduct")]
        check(len(guids) == len(set(guids)), "%s (%s): every product has its own GlobalId" % (tag, order))
        if order != "array only":
            fails = []
            # a base that comes after its array is not exported a second time (same for any array base)
            for o in (lnk, src) if order == "link first" else (src,):
                ps = [p for p in named(f, o.Label) if p not in parts]
                ok, info = same(ps[0], world_shape(o)) if len(ps) == 1 and ps[0].Representation else (False, "products: %d" % len(ps))
                if not ok:
                    fails.append((o.Label, info))
            check(not fails, "%s (%s): the base exported on its own is right too" % (tag, order), fails)

# ---- a link to a link: the middle link counts
d = FreeCAD.newDocument("RvChain")
src = box(d, "Src", (500, 300, 700), V(20000, 0, 0))
mid = link(d, "Mid", src, P(V(1000, 2000, 300), R(V(0, 0, 1), 30)))
midscaled = link(d, "MidScaled", src, P(V(0, 8000, 0), R()), ScaleVector=V(2, 2, 2))
chain = {
    "ChainPlain": link(d, "ChainPlain", mid, P(V(0, 5000, 0), R(V(0, 0, 1), 45))),
    "ChainTransform": link(d, "ChainTransform", mid, P(V(4000, 5000, 0), R(V(0, 0, 1), 45)), LinkTransform=True),
    "ChainScaledMid": link(d, "ChainScaledMid", midscaled, P(V(8000, 5000, 0), R())),
    "ChainThree": link(d, "ChainThree", None, P(V(12000, 5000, 100), R(V(0, 0, 1), 10)), LinkTransform=True),
}
chain["ChainThree"].LinkedObject = chain["ChainTransform"]
d.recompute()
vols = {n: round(world_shape(l).Volume / 1e9, 4) for n, l in chain.items()}
check(vols == {"ChainPlain": 0.105, "ChainTransform": 0.105, "ChainScaledMid": 0.84, "ChainThree": 0.105}, "link chain: setup volumes in FreeCAD", vols)
for brep in (False, True):
    f = try_export("link chain (brep=%s)" % brep, [src, mid, midscaled] + list(chain.values()), "chain_%s" % brep, FORCE_BREP=brep)
    if not f:
        continue
    fails = []
    for name, l in list(chain.items()) + [("Mid", mid), ("MidScaled", midscaled), ("Src", src)]:
        ps = named(f, name)
        ok, info = same(ps[0], world_shape(l)) if len(ps) == 1 and ps[0].Representation else (False, "products: %d" % len(ps))
        if not ok:
            fails.append((name, info))
    check(not fails, "link chain (brep=%s): every link is where FreeCAD shows it" % brep, fails)
    if not brep:
        check(reptype(named(f, "Mid")[0]) == "MappedRepresentation", "link chain: a direct plain link still shares its base geometry")

# ---- a link to an object of another document that has the name of a local object
da = FreeCAD.newDocument("RvLocal")
db = FreeCAD.newDocument("RvOther")
far = box(db, "Src", (1000, 1000, 1000), V(0, 0, 0))
db.recompute()
db.saveAs(os.path.join(TMP, "other.FCStd"))
local = box(da, "Src", (500, 300, 700), V(3000, 0, 0))
da.recompute()
da.saveAs(os.path.join(TMP, "local.FCStd"))
ext = link(da, "LinkExt", far, P(V(0, -5000, 0), R(V(0, 0, 1), 20)))
loc = link(da, "LinkLocal", local, P(V(0, 5000, 0), R()))
da.recompute()
check(ext.getLinkedObject(True).Document.Name == db.Name and abs(Part.getShape(ext).Volume / 1e9 - 1.0) < 1e-6, "external link: setup links the 1 m3 box of the other document")
for order, objs in (("link first", [ext, loc, local]), ("base first", [local, loc, ext])):
    f = try_export("external link (%s)" % order, objs, "ext_" + order.replace(" ", "_"))
    if not f:
        continue
    fails = []
    for o in (ext, loc, local):
        ps = named(f, o.Label)
        ok, info = same(ps[0], world_shape(o)) if len(ps) == 1 and ps[0].Representation else (False, "products: %d" % len(ps))
        if not ok:
            fails.append((o.Label, info))
    check(not fails, "external link (%s): it keeps its own geometry next to a local object of the same name" % order, fails)
    check(reptype(named(f, "LinkLocal")[0]) == "MappedRepresentation", "external link (%s): the local link still shares its base geometry" % order)

# ---- a colour set on a plain link is exported
d = FreeCAD.newDocument("RvColour")
src = box(d, "Src", (500, 300, 700), V(0, 0, 0))
green = link(d, "LinkGreen", src, P(V(2000, 0, 0), R()))
asbase = link(d, "LinkAsBase", src, P(V(4000, 0, 0), R()))
nocol = link(d, "LinkNoColour", src, P(V(6000, 0, 0), R()))
d.recompute()
red, grn = (1.0, 0.0, 0.0), (0.0, 1.0, 0.0)
for order, objs in (("base first", [src, green, asbase, nocol]), ("link first", [green, asbase, nocol, src])):
    f = try_export("link colour (%s)" % order, objs, "colour_" + order.replace(" ", "_"), colors={"Src": red, "LinkGreen": grn, "LinkAsBase": red})
    if not f:
        continue
    got = {o.Label: colour(f, named(f, o.Label)[0]) for o in (src, green, asbase, nocol)}
    check(got == {"Src": [red], "LinkGreen": [grn], "LinkAsBase": [red], "LinkNoColour": [red]}, "link colour (%s): the link's own colour wins, others show the base colour" % order, got)
    ok, info = same(named(f, "LinkGreen")[0], world_shape(green))
    check(ok, "link colour (%s): the coloured link is still at its place" % order, info)
    types = {o.Label: reptype(named(f, o.Label)[0]) for o in (asbase, nocol)}
    check(set(types.values()) == {"MappedRepresentation"}, "link colour (%s): links without a colour of their own still share the base geometry" % order, types)

# ---- an opening gets a second opening element only on an addition it really cuts
d = FreeCAD.newDocument("RvOpenings")
w = Arch.makeWall(Draft.make_line(V(0, 0, 0), V(4000, 0, 0)), width=200, height=3000)
w.Label = "Wall"
brace = box(d, "Brace", (3000, 200, 3000), V(0, 100, 0))
brace.Placement.Rotation = R(V(0, 0, 1), 45)
top = box(d, "Top", (1000, 200, 1000), V(2500, -100, 3000))
Arch.addComponents([brace, top], w)
hole = box(d, "HoleWallOnly", (300, 600, 600), V(1500, -300, 1000))
holetop = box(d, "HoleTop", (300, 600, 600), V(2700, -300, 3200))
Arch.removeComponents([hole, holetop], w)
d.recompute()
bb = hole.Shape.BoundBox.intersect(brace.Shape.BoundBox) and hole.Shape.common(brace.Shape).Volume < 1e-6
check(bb, "openings: setup: the hole is inside the brace's bounding box but does not touch the brace")
f = try_export("openings", [w], "openings", FORCE_BREP=False)
if f:
    n = {name: [o.RelatedOpeningElement.Name for o in named(f, name)[0].HasOpenings] for name in ("Wall", "Brace", "Top")}
    check(n == {"Wall": ["HoleWallOnly", "HoleTop"], "Brace": [], "Top": ["HoleTop"]}, "openings: only the addition that is really cut gets its own opening", n)
    body = Part.makeBox(4000, 200, 3000, V(0, -100, 0))
    exp = {"Wall": body.cut(hole.Shape).cut(holetop.Shape), "Brace": brace.Shape, "Top": top.Shape.cut(holetop.Shape)}
    for name, shape in exp.items():
        ok, info = same(named(f, name)[0], shape)
        check(ok, "openings: %s has its FreeCAD volume and position" % name, info)

# ---- a plain Part Extrusion stays a swept solid, a reversed one becomes a Brep; both keep their geometry
d = FreeCAD.newDocument("RvExtrusion")
exts = {}
for i, (name, kw) in enumerate((("ExtPlain", dict(Dir=V(0, 0, 1), LengthFwd=600)), ("ExtReversed", dict(Dir=V(0, 0, 1), LengthFwd=600, Reversed=True)))):
    r = Draft.make_wire([V(i * 3000, 0, 0), V(i * 3000 + 1000, 0, 0), V(i * 3000 + 1000, 800, 0), V(i * 3000, 800, 0)], closed=True, face=True)
    e = d.addObject("Part::Extrusion", name)
    e.Base, e.Solid, e.DirMode, e.Label = r, True, "Custom", name
    for k, v in kw.items():
        setattr(e, k, v)
    exts[name] = e
d.recompute()
f = try_export("extrusion", list(exts.values()), "extrusion", FORCE_BREP=False)
if f:
    kinds = {}
    for name, e in exts.items():
        p = named(f, name)[0]
        kinds[name] = (reptype(p), sorted(set(i.is_a() for i in p.Representation.Representations[0].Items)) if p.Representation else [])
        ok, info = same(p, e.Shape)
        check(ok, "extrusion: %s has the FreeCAD volume and position" % name, info)
    check(kinds["ExtPlain"] == ("SweptSolid", ["IfcExtrudedAreaSolid"]), "extrusion: a plain Part Extrusion is still written as a swept solid", kinds["ExtPlain"])
    check(kinds["ExtReversed"][0] == "Brep", "extrusion: a reversed Part Extrusion is written as a Brep", kinds["ExtReversed"])

# ---- a solid with faces of fewer than 3 outer edges and no curvature (kinked degree-1 spline + line)
d = FreeCAD.newDocument("RvTwoEdges")
bs = Part.BSplineCurve()
bs.buildFromPolesMultsKnots([V(0, 0, 0), V(1000, 800, 0), V(2000, 0, 0)], [2, 1, 2], [0, 0.3, 1], False, 1)
prism = Part.Face(Part.Wire([bs.toShape(), Part.makeLine(V(2000, 0, 0), V(0, 0, 0))])).extrude(V(0, 0, 500))
# FreeCAD's own volume of the kinked face is off: the same prism from 3 straight edges gives the numbers
exact = Part.Face(Part.makePolygon([V(0, 0, 0), V(1000, 800, 0), V(2000, 0, 0), V(0, 0, 0)])).extrude(V(0, 0, 500))
o = d.addObject("Part::Feature", "TwoEdges")
o.Shape, o.Label = prism, "TwoEdges"
other = box(d, "After", (500, 300, 700), V(5000, 0, 0))
d.recompute()
check(prism.isValid() and sorted(len(fa.OuterWire.Edges) for fa in prism.Faces)[:2] == [2, 2] and abs(exact.Volume / 1e9 - 0.4) < 1e-6,
      "two-edge faces: setup is a valid solid with two 2-edge faces, 0.4 m3", [len(fa.OuterWire.Edges) for fa in prism.Faces])
f = try_export("two-edge faces", [o, other], "two_edges")
if f:
    for obj in (o, other):
        ps = named(f, obj.Label)
        ok, info = same(ps[0], exact if obj is o else obj.Shape) if len(ps) == 1 and ps[0].Representation else (False, "products: %d" % len(ps))
        check(ok, "two-edge faces: %s has the FreeCAD volume and position" % obj.Label, info)

_harness.summary(bad, "FAILED: %s" % bad)
