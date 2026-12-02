import os, json, sys, traceback
import FreeCAD
from FreeCAD import Vector as V
OUT = "/Users/chilakalanaveenkumar/workarea/ai-cad/aibridge/kb/raw/objects_raw.json"
def asc(s): return (s or "").encode("ascii", "replace").decode()
doc = FreeCAD.newDocument("kb")
import Part, Draft, Arch, Sketcher
try:
    import ArchSite
except Exception: pass
def line_wire():
    return Draft.makeWire([V(0,0,0), V(4000,0,0)])
def base_sketch():
    s = doc.addObject("Sketcher::SketchObject", "SkB")
    s.addGeometry(Part.LineSegment(V(0,0,0), V(100,0,0)))
    s.addGeometry(Part.LineSegment(V(100,0,0), V(100,100,0)))
    s.addGeometry(Part.LineSegment(V(100,100,0), V(0,100,0)))
    s.addGeometry(Part.LineSegment(V(0,100,0), V(0,0,0)))
    return s
def rect(): return Draft.makeRectangle(1000, 500)
def wall(): return Arch.makeWall(line_wire(), width=200, height=3000)
def win():
    w = wall(); doc.recompute()
    return Arch.makeWindow(Draft.makeRectangle(900, 1200), 200)
C = {
 "Draft.Line": lambda: Draft.makeLine(V(0,0,0), V(1000,0,0)),
 "Draft.Wire": lambda: Draft.makeWire([V(0,0,0), V(1000,0,0), V(1000,500,0)]),
 "Draft.Rectangle": lambda: Draft.makeRectangle(1000, 500),
 "Draft.Circle": lambda: Draft.makeCircle(300),
 "Draft.Ellipse": lambda: Draft.makeEllipse(500, 300),
 "Draft.Polygon": lambda: Draft.makePolygon(6, 300),
 "Draft.BSpline": lambda: Draft.makeBSpline([V(0,0,0), V(500,500,0), V(1000,0,0)]),
 "Draft.Bezier": lambda: Draft.makeBezCurve([V(0,0,0), V(500,500,0), V(1000,0,0)]),
 "Draft.Point": lambda: Draft.makePoint(0,0,0),
 "Draft.Text": lambda: Draft.makeText(["Hello"], V(0,0,0)),
 "Draft.Dimension": lambda: Draft.makeDimension(V(0,0,0), V(1000,0,0), V(500,300,0)),
 "Draft.Label": lambda: Draft.makeLabel(target_point=V(0,0,0), placement=FreeCAD.Placement()),
 "Draft.Move": lambda: Draft.move(Draft.makeLine(V(0,0,0), V(1000,0,0)), V(100,0,0), copy=True),
 "Draft.Array": lambda: Draft.make_ortho_array(Draft.makeRectangle(100,100), V(300,0,0), V(0,300,0), V(0,0,300), 3, 2, 1),
 "Draft.PolarArray": lambda: Draft.make_polar_array(Draft.makeRectangle(100,100), 4, 360, V(500,500,0)),
 "Draft.PathArray": lambda: Draft.make_path_array(Draft.makeRectangle(100,100), Draft.makeWire([V(0,0,0), V(2000,0,0)]), 4),
 "Draft.Clone": lambda: Draft.make_clone(Draft.makeRectangle(100,100)),
 "Draft.Offset": lambda: Draft.offset(Draft.makeRectangle(1000,500), V(50,0,0), copy=True),
 "Draft.Shape2DView": lambda: Draft.make_shape2dview(doc.addObject("Part::Box","B2")),
 "Draft.WorkingPlaneProxy": lambda: Draft.make_workingplaneproxy(FreeCAD.Placement()),
 "Draft.Hatch": lambda: None,
 "Draft.Fillet": lambda: Draft.make_fillet([Draft.makeLine(V(0,0,0), V(1000,0,0)), Draft.makeLine(V(1000,0,0), V(1000,1000,0))], 100),
 "Draft.Block": lambda: Draft.makeBlock([Draft.makeLine(V(0,0,0), V(100,0,0))]),
 "Draft.Layer": lambda: Draft.make_layer("Lyr"),
 "Draft.Facebinder": lambda: None,
 "Draft.Circle.arc": lambda: Draft.makeCircle(300, startangle=0, endangle=90),
 "Arch.Wall": wall,
 "Arch.Wall.fromBase": lambda: Arch.makeWall(rect(), height=3000, width=200),
 "Arch.Structure": lambda: Arch.makeStructure(length=300, width=300, height=3000),
 "Arch.Beam": lambda: Arch.makeStructure(length=4000, width=200, height=400),
 "Arch.Window": win,
 "Arch.Roof": lambda: Arch.makeRoof(rect(), angles=[30,30,30,30], run=[500]*4, idrel=[0]*4, thickness=[50]*4, overhang=[0]*4),
 "Arch.Floor": lambda: Arch.makeFloor(),
 "Arch.Building": lambda: Arch.makeBuilding(),
 "Arch.Site": lambda: Arch.makeSite(),
 "Arch.Project": lambda: Arch.makeProject(),
 "Arch.BuildingPart": lambda: Arch.makeBuildingPart(),
 "Arch.Space": lambda: Arch.makeSpace(doc.addObject("Part::Box","B3")),
 "Arch.Stairs": lambda: Arch.makeStairs(length=1000, width=1000, height=3000, steps=17),
 "Arch.Axis": lambda: Arch.makeAxis(3, 3000),
 "Arch.AxisSystem": lambda: Arch.makeAxisSystem([Arch.makeAxis(2, 3000)]),
 "Arch.SectionPlane": lambda: Arch.makeSectionPlane(),
 "Arch.Frame": lambda: Arch.makeFrame(Draft.makeWire([V(0,0,0), V(1000,0,0), V(1000,1000,0)]), Draft.makeRectangle(20,20)),
 "Arch.Panel": lambda: Arch.makePanel(Draft.makeRectangle(1000,500), thickness=20),
 "Arch.Pipe": lambda: Arch.makePipe(Draft.makeWire([V(0,0,0), V(1000,0,0)]), diameter=50),
 "Arch.PipeConnector": lambda: Arch.makePipeConnector([Arch.makePipe(Draft.makeWire([V(0,0,0), V(1000,0,0)]), diameter=50)]),
 "Arch.Rebar": lambda: Arch.makeRebar(Arch.makeStructure(length=300, width=300, height=3000), Draft.makeWire([V(0,0,0), V(0,0,1000)]), diameter=10, amount=2),
 "Arch.Schedule": lambda: Arch.makeSchedule(),
 "Arch.CurtainWall": lambda: Arch.makeCurtainWall(Draft.makeLine(V(0,0,0), V(3000,0,0))),
 "Arch.Fence": lambda: None,
 "Arch.Truss": lambda: Arch.makeTruss(Draft.makeLine(V(0,0,0), V(6000,0,0))),
 "Arch.Equipment": lambda: Arch.makeEquipment(doc.addObject("Part::Box","B4")),
 "Arch.Material": lambda: Arch.makeMaterial("Concrete"),
 "Arch.MultiMaterial": lambda: Arch.makeMultiMaterial("MM"),
 "Arch.Profile": lambda: Arch.makeProfile([0, "RECT", "R100x100", 100, 100]),
 "Arch.Reference": lambda: Arch.makeReference(),
 "Arch.Precast": lambda: None,
 "Arch.Cut": lambda: None,
 "Arch.Nest": lambda: None,
 "Part.Box": lambda: doc.addObject("Part::Box", "Bx"),
 "Part.Cylinder": lambda: doc.addObject("Part::Cylinder", "Cy"),
 "Part.Sphere": lambda: doc.addObject("Part::Sphere", "Sp"),
 "Part.Cone": lambda: doc.addObject("Part::Cone", "Co"),
 "Part.Torus": lambda: doc.addObject("Part::Torus", "To"),
 "Part.Wedge": lambda: doc.addObject("Part::Wedge", "We"),
 "Part.Fuse": lambda: doc.addObject("Part::MultiFuse", "Fu"),
 "Part.Cut": lambda: doc.addObject("Part::Cut", "Cu"),
 "Part.Common": lambda: doc.addObject("Part::MultiCommon", "Cm"),
 "Part.Extrusion": lambda: doc.addObject("Part::Extrusion", "Ex"),
 "Part.Revolution": lambda: doc.addObject("Part::Revolution", "Rv"),
 "Part.Loft": lambda: doc.addObject("Part::Loft", "Lf"),
 "Part.Sweep": lambda: doc.addObject("Part::Sweep", "Sw"),
 "Part.Fillet": lambda: doc.addObject("Part::Fillet", "Fi"),
 "Part.Chamfer": lambda: doc.addObject("Part::Chamfer", "Ch"),
 "Part.Mirroring": lambda: doc.addObject("Part::Mirroring", "Mi"),
 "Part.Offset": lambda: doc.addObject("Part::Offset", "Of"),
 "Part.Thickness": lambda: doc.addObject("Part::Thickness", "Th"),
 "Part.Compound": lambda: doc.addObject("Part::Compound", "Cp"),
 "Part.Plane": lambda: doc.addObject("Part::Plane", "Pl"),
 "Part.Line": lambda: doc.addObject("Part::Line", "Ln"),
 "Part.Helix": lambda: doc.addObject("Part::Helix", "He"),
 "Part.Prism": lambda: doc.addObject("Part::Prism", "Pr"),
 "Part.RegularPolygon": lambda: doc.addObject("Part::RegularPolygon", "Rp"),
 "Part.Feature": lambda: doc.addObject("Part::Feature", "Pf"),
 "Part.Face": lambda: doc.addObject("Part::Face", "Fa"),
 "Part.Section": lambda: doc.addObject("Part::Section", "Se"),
 "Part.Slice": lambda: doc.addObject("Part::CrossSections", "Cs"),
 "Part.Circle": lambda: doc.addObject("Part::Circle", "Ci"),
 "Part.Ellipse": lambda: doc.addObject("Part::Ellipse", "El"),
 "Part.Vertex": lambda: doc.addObject("Part::Vertex", "Ve"),
 "Part.Ruled": lambda: doc.addObject("Part::RuledSurface", "Ru"),
 "Part.Datum": lambda: doc.addObject("Part::DatumPlane", "Dp") if False else None,
 "Sketcher.Sketch": lambda: doc.addObject("Sketcher::SketchObject", "Sk"),
 "PartDesign.Body": lambda: doc.addObject("PartDesign::Body", "Body"),
 "Std.Part": lambda: doc.addObject("App::Part", "AP"),
 "Std.Group": lambda: doc.addObject("App::DocumentObjectGroup", "Grp"),
 "Std.Link": lambda: doc.addObject("App::Link", "Lk"),
 "Std.Plane": lambda: doc.addObject("App::Plane", "Pn"),
 "Std.Line": lambda: doc.addObject("App::Line", "Ax"),
 "Std.Origin": lambda: doc.addObject("App::Origin", "Or"),
 "Std.VarSet": lambda: doc.addObject("App::VarSet", "Vs"),
 "Std.Placement": lambda: doc.addObject("App::Placement", "Pm"),
 "Spreadsheet.Sheet": lambda: doc.addObject("Spreadsheet::Sheet", "Sheet"),
 "TechDraw.Page": lambda: doc.addObject("TechDraw::DrawPage", "Page"),
 "TechDraw.Template": lambda: doc.addObject("TechDraw::DrawSVGTemplate", "Tpl"),
 "TechDraw.ViewPart": lambda: doc.addObject("TechDraw::DrawViewPart", "VP"),
 "TechDraw.ViewSection": lambda: doc.addObject("TechDraw::DrawViewSection", "VS"),
 "TechDraw.ViewDimension": lambda: doc.addObject("TechDraw::DrawViewDimension", "VD"),
 "TechDraw.ViewAnnotation": lambda: doc.addObject("TechDraw::DrawViewAnnotation", "VA"),
 "TechDraw.ViewSymbol": lambda: doc.addObject("TechDraw::DrawViewSymbol", "VY"),
 "TechDraw.ViewDetail": lambda: doc.addObject("TechDraw::DrawViewDetail", "VDt"),
 "TechDraw.RichAnno": lambda: doc.addObject("TechDraw::DrawRichAnno", "RA"),
 "TechDraw.LeaderLine": lambda: doc.addObject("TechDraw::DrawLeaderLine", "LL"),
 "TechDraw.ViewImage": lambda: doc.addObject("TechDraw::DrawViewImage", "VI"),
 "Mesh.Feature": lambda: doc.addObject("Mesh::Feature", "Me"),
 "Points.Feature": lambda: doc.addObject("Points::Feature", "Pt"),
 "Surface.Filling": lambda: doc.addObject("Surface::Filling", "Sf"),
 "Measure.Distance": lambda: None,
 "OpenSCAD": lambda: None,
}
PD = {
 "PartDesign.Pad": "Pad", "PartDesign.Pocket": "Pocket", "PartDesign.Revolution": "Revolution", "PartDesign.Groove": "Groove",
 "PartDesign.Fillet": "Fillet", "PartDesign.Chamfer": "Chamfer", "PartDesign.Hole": "Hole", "PartDesign.LinearPattern": "LinearPattern",
 "PartDesign.PolarPattern": "PolarPattern", "PartDesign.Mirrored": "Mirrored", "PartDesign.MultiTransform": "MultiTransform",
 "PartDesign.Loft": "AdditiveLoft", "PartDesign.Pipe": "AdditivePipe", "PartDesign.Helix": "AdditiveHelix",
 "PartDesign.Draft": "Draft", "PartDesign.Thickness": "Thickness", "PartDesign.AdditiveBox": "AdditiveBox",
 "PartDesign.SubtractiveCylinder": "SubtractiveCylinder", "PartDesign.Plane": "Plane", "PartDesign.Line": "Line",
 "PartDesign.Point": "Point", "PartDesign.ShapeBinder": "ShapeBinder", "PartDesign.SubShapeBinder": "SubShapeBinder",
 "PartDesign.Boolean": "Boolean", "PartDesign.CoordinateSystem": "CoordinateSystem",
}
def mk_pd(tid):
    def f():
        body = doc.addObject("PartDesign::Body", "Bd")
        return body.newObject("PartDesign::" + tid, "Pd")
    return f
for k, v in PD.items(): C[k] = mk_pd(v)

def dump(o):
    props = []
    for p in o.PropertiesList:
        try:
            t = o.getTypeIdOfProperty(p); g = o.getGroupOfProperty(p)
            d = o.getDocumentationOfProperty(p)
            try: st = list(o.getPropertyStatus(p))
            except Exception: st = []
            e = None
            if "Enumeration" in t:
                try: e = list(o.getEnumerationsOfProperty(p))
                except Exception: e = None
            try:
                v = getattr(o, p)
                if hasattr(v, "UserString"): v = v.UserString
                elif hasattr(v, "Shape"): v = "<obj %s>" % v.Name
                elif isinstance(v, (list, tuple)): v = "[%s]" % ", ".join(asc(str(x))[:30] for x in v[:6])
                else: v = asc(str(v))
            except Exception: v = None
            props.append({"name": p, "type": t, "group": g, "doc": asc(d), "enum": e, "default": (v or "")[:80] if v is not None else None, "status": st})
        except Exception as ex:
            props.append({"name": p, "error": asc(str(ex))})
    return props
JL = "/Users/chilakalanaveenkumar/workarea/ai-cad/aibridge/kb/raw/objects.jsonl"
done = {}
crashed = set()
if os.path.exists(JL):
    for ln in open(JL):
        r = json.loads(ln)
        if r.get("start"): crashed.add(r["start"])
        else:
            crashed.discard(r["key"]); done[r["key"]] = r["val"]
def log(o):
    with open(JL, "a") as f: f.write(json.dumps(o) + "\n")
sys.path.insert(0, "/Users/chilakalanaveenkumar/workarea/ai-cad/aibridge/kb/gen")
import snips
PREAMBLE = "import FreeCAD as App, Part, Draft, Arch\nfrom FreeCAD import Vector as V\n"
def run_snip(code):
    g = {"doc": doc, "__name__": "kbs"}
    exec(PREAMBLE + code, g)
    return g.get("obj")
for k in list(snips.O):
    if k not in C or True:
        C[k] = (lambda code: (lambda: run_snip(code)))(snips.O[k])
for k, fn in C.items():
    if k in done: continue
    if k in crashed:
        log({"key": k, "val": {"error": "crashed FreeCAD (segfault)"}}); done[k] = 0; continue
    log({"start": k})
    try:
        o = fn()
        if o is None: val = {"error": "skipped"}
        else:
            if isinstance(o, (list, tuple)): o = o[0]
            doc.recompute()
            val = {"typeid": o.TypeId, "proxy": type(getattr(o, "Proxy", None)).__name__, "props": dump(o), "ok": True}
    except Exception as ex:
        val = {"error": asc(repr(ex))[:200]}
    log({"key": k, "val": val})
log({"key": "_supported", "val": sorted(doc.supportedTypes())})
print("DONE")
os._exit(0)
