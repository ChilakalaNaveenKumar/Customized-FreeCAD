import os, json, inspect, sys
import FreeCAD
def asc(s): return (s or "").encode("ascii", "replace").decode()
OUT = "/Users/chilakalanaveenkumar/workarea/ai-cad/aibridge/kb/raw/api_raw.json"
mods = ["Draft", "Arch", "ArchCommands", "ArchComponent", "DraftVecUtils", "Part", "FreeCAD", "Sketcher", "TechDraw", "CAM", "Mesh", "Spreadsheet", "importIFC", "importDXF", "exportIFC", "Import", "DraftGeomUtils", "draftutils.utils", "draftutils.gui_utils", "Units", "Measure", "PartDesign", "MeshPart", "Part.BRepOffsetAPI",
        # engineering workbenches
        "ObjectsFem", "femtools.ccxtools", "femmesh.gmshtools", "Path.Main.Job", "Path.Op.Profile", "Path.Op.Pocket",
        "Path.Op.Drilling", "Path.Op.Adaptive", "Path.Post.Processor", "JointObject", "UtilsAssembly", "Surface",
        # add-ons
        "FastenersCmd", "FastenerBase", "FSScrewCalc", "CountersunkHoles", "freecad.gears.commands",
        "freecad.gears.involutegear", "freecad.gears.bevelgear", "freecad.gears.rackgear", "freecad.gears.wormgear",
        "freecad.gears.crowngear", "freecad.gears.cycloidgear", "freecad.gears.timinggear", "SheetMetalBaseCmd",
        "SheetMetalCmd", "SheetMetalBend", "SheetMetalTools", "archCable", "archCableBox", "archCableConduit",
        "archCableConnector", "archCableLightPoint", "wireFlex", "CPipe", "CFrame", "fFeatures", "RebarTools",
        "StraightRebar", "UShapeRebar", "LShapeRebar", "Stirrup", "HelicalRebar", "BentShapeRebar", "CurvedArray",
        "CurvedPathArray", "ThreadProfileCmd", "freecad.Curves", "freecad.frameforge" ]
import FreeCADGui
res = {}
def first_para(d):
    if not d: return ""
    d = inspect.cleandoc(d)
    return asc(d.split("\n\n")[0])[:400]
D = "/Users/chilakalanaveenkumar/workarea/ai-cad/aibridge/kb/raw/api/"
os.makedirs(D, exist_ok=True)
for mn in mods:
    if os.path.exists(D + mn + ".json") or os.path.exists(D + mn + ".start"): continue
    open(D + mn + ".start", "w").write("1")
    try:
        m = __import__(mn, fromlist=["x"])
    except Exception as e:
        res[mn] = {"error": asc(repr(e))[:100]}; json.dump(res[mn], open(D + mn + ".json", "w")); continue
    items = []
    for n in dir(m):
        if n.startswith("_"): continue
        o = getattr(m, n)
        if inspect.ismodule(o): continue
        kind = "class" if inspect.isclass(o) else ("function" if (callable(o)) else None)
        if not kind: continue
        if mn in ("FreeCAD",) and kind == "class" and not n[0].isupper(): continue
        try: sig = str(inspect.signature(o))
        except Exception: sig = ""
        doc = first_para(getattr(o, "__doc__", ""))
        try: modname = getattr(o, "__module__", "") or ""
        except Exception: modname = ""
        if kind == "function" and mn.split(".")[0] in ("freecad",) and not modname.startswith("freecad"):
            continue
        if kind == "function" and mn not in ("FreeCAD", "Part", "Sketcher", "TechDraw", "Mesh", "Units", "Import") and modname and not modname.startswith(mn.split(".")[0]) and not modname.startswith(("Arch", "Draft", "draftmake", "draftutils", "draftfunctions", "draftgeoutils", "CAM", "import", "export")):
            continue
        if kind == "class" and not (n[0].isupper()): continue
        methods = []
        if kind == "class" and mn in ("FreeCAD", "Part", "Sketcher") and n in ("Vector","Placement","Rotation","Matrix","Base","Shape","Face","Wire","Edge","Solid","Compound","Vertex","Document","Quantity","SketchObject","BoundBox","DocumentObject"):
            for mname in dir(o):
                if mname.startswith("_"): continue
                mo = getattr(o, mname, None)
                if callable(mo):
                    methods.append([mname, first_para(getattr(mo, "__doc__", ""))[:200]])
        items.append({"name": n, "kind": kind, "sig": asc(sig)[:200], "doc": doc, "methods": methods})
    res[mn] = items
    json.dump(items, open(D + mn + ".json", "w"))
    print(mn, len(items)); sys.stdout.flush()
print("DONE")
os._exit(0)
