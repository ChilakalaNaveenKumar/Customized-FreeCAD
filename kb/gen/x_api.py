"""Dump the public Python API of FreeCAD modules to kb/raw/api/<module>.json (run with freecadcmd).
A module that stops the run is tried once more on the next run and then recorded as an error, never left out."""
import faulthandler
import importlib
import inspect
import json
import os
import re
import sys

KB = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MODS = ["Draft", "Arch", "ArchCommands", "ArchComponent", "DraftVecUtils", "Part", "FreeCAD", "Sketcher", "TechDraw", "CAM", "Mesh", "Spreadsheet", "importers.importIFC", "importDXF", "importers.exportIFC", "Import", "DraftGeomUtils", "draftutils.utils", "draftutils.gui_utils", "FreeCAD.Units", "Measure", "PartDesign", "MeshPart", "Part.BRepOffsetAPI",
        # engineering workbenches
        "ObjectsFem", "femtools.ccxtools", "femmesh.gmshtools", "Path.Main.Job", "Path.Op.Profile", "Path.Op.Pocket",
        "Path.Op.Drilling", "Path.Op.Adaptive", "Path.Post.Processor", "JointObject", "UtilsAssembly", "Surface",
        # add-ons
        "FastenersCmd", "FastenerBase", "FSScrewCalc", "CountersunkHoles", "freecad.gears.commands",
        "freecad.gears.involutegear", "freecad.gears.bevelgear", "freecad.gears.involutegearrack", "freecad.gears.cycloidgearrack", "freecad.gears.wormgear",
        "freecad.gears.crowngear", "freecad.gears.cycloidgear", "freecad.gears.timinggear", "SheetMetalBaseCmd",
        "SheetMetalCmd", "SheetMetalBend", "SheetMetalTools", "archCable", "archCableBox", "archCableConduit",
        "archCableConnector", "archCableLightPoint", "wireFlex", "CPipe", "CFrame", "fFeatures", "RebarTools",
        "StraightRebar", "UShapeRebar", "LShapeRebar", "Stirrup", "HelicalRebar", "BentShapeRebar", "CurvedArray",
        "CurvedPathArray", "ThreadProfileCmd", "freecad.Curves", "freecad.frameforge" ]
MAX_TRIES = 2


def asc(s): return (s or "").encode("ascii", "replace").decode()


def first_para(d):
    if not isinstance(d, str) or not d: return ""
    d = inspect.cleandoc(d)
    return asc(d.split("\n\n")[0])[:400]


def describe(mn, m):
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
        modname = getattr(o, "__module__", "") or ""
        if not isinstance(modname, str):   # built-in functions carry the module object itself
            modname = getattr(modname, "__name__", "")
        modname = modname.lstrip("_")
        if kind == "function" and mn.split(".")[0] in ("freecad",) and not modname.startswith("freecad"):
            continue
        if kind == "function" and mn not in ("FreeCAD", "Part", "Sketcher", "TechDraw", "Mesh", "FreeCAD.Units", "Part.BRepOffsetAPI", "Import") and modname and not modname.startswith(mn.split(".")[0]) and not modname.startswith(("Arch", "Draft", "draftmake", "draftutils", "draftfunctions", "draftgeoutils", "CAM", "import", "export")):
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
    return items


def load_module(mn):
    """Import mn; a dotted name whose last part is not a file (FreeCAD.Units) is read as an attribute."""
    try:
        return importlib.import_module(mn)
    except ModuleNotFoundError as e:
        head, _, tail = mn.rpartition(".")
        if not head or e.name != mn:
            raise
        return getattr(importlib.import_module(head), tail)


def error_record(e):
    """The module's error entry; "needs": "window" when the import asks for the GUI, which a headless run lacks."""
    msg = asc(repr(e))[:300]
    rec = {"error": msg}
    if re.search(r"FreeCADGui|'Gui' from 'FreeCAD'|ViewProvider|QApplication|QWidget", msg):
        rec["needs"] = "window"
    return rec


def read_start(path):
    """(tries so far, what the dying run left behind) from a module's .start marker."""
    if not os.path.exists(path):
        return 0, ""
    head, _, rest = open(path, errors="replace").read().partition("\n")
    return (int(head) if head.strip().isdigit() else 1), rest.strip()


def collect_module(mn, d, load=None, force=False):
    """Write d/<mn>.json. Kept as it is: a collected module, and one that stopped the run (unless force).
    An import error is tried again on every run. Returns have, ok, error or died."""
    js, st = os.path.join(d, mn + ".json"), os.path.join(d, mn + ".start")
    old = json.load(open(js)) if os.path.exists(js) else None
    if isinstance(old, list) or (isinstance(old, dict) and old.get("died") and not force):
        return "have" if isinstance(old, list) else "died"
    tries, left = (0, "") if old is not None or force else read_start(st)
    if tries >= MAX_TRIES:
        rec = {"error": "the collector run stopped inside this module %d times" % tries, "died": tries,
               "trace": asc(left)[-1500:]}
        json.dump(rec, open(js, "w"))
        return "died"
    with open(st, "w") as fh:
        fh.write("%d\n" % (tries + 1))
        fh.flush()
        faulthandler.enable(file=fh)   # a hard crash leaves its Python stack in the marker
        try:
            rec = describe(mn, (load or load_module)(mn))
        except Exception as e:
            rec = error_record(e)
        finally:
            faulthandler.disable()
    json.dump(rec, open(js, "w"))
    return "error" if isinstance(rec, dict) else "ok"


def collect(mods, d, load=None, log=print, force=False):
    """Every module in mods ends with a .json; returns {module: state} and logs the ones without API items."""
    os.makedirs(d, exist_ok=True)
    res = {}
    for mn in mods:
        res[mn] = collect_module(mn, d, load, force)
        log("%s %s" % (mn, res[mn]))
    bad = sorted(mn for mn in mods if isinstance(json.load(open(os.path.join(d, mn + ".json"))), dict))
    log("NOT COLLECTED %d: %s" % (len(bad), ", ".join(bad)))
    return res


# freecadcmd runs a script as a module named after its file
if __name__ in ("__main__", "x_api"):
    import FreeCAD
    import FreeCADGui  # noqa: F401  (modules that test FreeCAD.GuiUp import it themselves; no window is opened)
    only = [x for x in os.environ.get("KB_API_ONLY", "").split(",") if x]
    collect(only or MODS, os.environ.get("KB_API_DIR") or os.path.join(KB, "raw/api"), force=bool(only))
    print("DONE")
    sys.stdout.flush()
    os._exit(0)
