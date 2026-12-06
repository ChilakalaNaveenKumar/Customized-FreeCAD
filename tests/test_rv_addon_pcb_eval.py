"""Review fix: pcb must not run code found in user parameters, database rows, saved documents or .col files.
The dialog modules need a window to import, so each function is compiled from the live source file and run on stand-ins.
Run with freecadcmd."""
import ast, os, re, sys, tempfile, types
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import _harness
import FreeCAD, Part
bad = []


def check(c, m):
    print(("ok   " if c else "FAIL ") + m)
    if not c:
        bad.append(m)


import PCBdataBase, PCBfunctions
pcb_dir = os.path.dirname(os.path.abspath(PCBdataBase.__file__))
PLAIN_IMPORTS = {"ast", "os", "re", "builtins", "Part", "FreeCAD"}


def live(rel, cls, *names):
    """The named methods of a class, compiled from the add-on's file with that file's own plain imports."""
    path = os.path.join(pcb_dir, *rel.split("/"))
    tree = ast.parse(open(path, encoding="utf-8").read(), path)
    ns = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for a in node.names:
                if a.name in PLAIN_IMPORTS:
                    ns[a.asname or a.name] = __import__(a.name)
    body = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == cls).body
    picked = [n for n in body if isinstance(n, ast.FunctionDef) and n.name in names]
    exec(compile(ast.Module(body=picked, type_ignores=[]), path, "exec"), ns)
    return [ns[n] for n in names]


class Rec:
    """Stand-in widget: remembers every call made on it."""
    def __init__(self):
        self.calls = []

    def __getattr__(self, name):
        return lambda *a: self.calls.append((name,) + a)


tmp = tempfile.mkdtemp()
marker = os.path.join(tmp, "ran")
EVIL = "open(%r, 'w').close()" % marker


def clean():
    """True when the planted code did not run; clears the mark for the next case."""
    hit = os.path.exists(marker)
    if hit:
        os.remove(marker)
    return not hit


# 1. window-size text in the user parameters (a database copy can import these)
prm = FreeCAD.ParamGet("User parameter:BaseApp/Preferences/Mod/PCB")
readOpen, = live("formats/dialogMAIN_FORM.py", "dialogMAIN_FORM", "readSize")
readAssign, = live("command/PCBassignModel.py", "dodajElement", "readSize")

prm.SetString("openWindow", str([10, 20, 300, 400]))
dlg = Rec()
readOpen(dlg)
check(dlg.calls == [("setGeometry", 10, 50, 300, 400)], "import dialog: a saved window size still loads: %r" % dlg.calls)
prm.SetString("openWindow", "[%s, 20, 300, 400]" % EVIL)
dlg = Rec()
readOpen(dlg)
check(clean() and dlg.calls == [], "import dialog: code in the openWindow parameter is not run")

prm.SetString("assignWindow", str([10, 20, 300, 400, [150, 250], 120]))
dlg = types.SimpleNamespace(splitter=Rec(), modelsList=Rec(), geo=[])
dlg.setGeometry = lambda *a: dlg.geo.append(a)
readAssign(dlg)
check(dlg.geo == [(10, 50, 300, 400)] and dlg.splitter.calls == [("setSizes", [150, 250])]
      and dlg.modelsList.calls == [("setColumnWidth", 0, 120)], "assign dialog: a saved window size still loads: %r" % dlg.geo)
prm.SetString("assignWindow", "[%s, 20, 300, 400, [150, 250], 120]" % EVIL)
dlg = types.SimpleNamespace(splitter=Rec(), modelsList=Rec(), geo=[])
dlg.setGeometry = lambda *a: dlg.geo.append(a)
readAssign(dlg)
check(clean() and dlg.geo == [], "assign dialog: code in the assignWindow parameter is not run")
prm.RemString("openWindow")
prm.RemString("assignWindow")

# 2. database row shown in the assign-model table
eng = PCBdataBase.create_engine("sqlite://")
PCBdataBase.Base.metadata.create_all(eng)
ses = PCBdataBase.sessionmaker(bind=eng)()
db = types.SimpleNamespace(session=ses, clearString=lambda v, errors="replace": v)
PCBdataBase.dataBase.addNewParam(db, 1, "Name", {"color": (1.0, 0.5, 0.0), "align": "center", "active": True, "display": "True",
                                                 "x": 1, "y": 2, "z": 3, "rz": 0, "size": 1.27, "spin": "False"})
row = PCBdataBase.dataBase.convertToTable(db, ses.query(PCBdataBase.modelsParam).one())
updateType, = live("command/PCBassignModel.py", "modelAdjustTable", "updateType")


def table():
    cells = {}
    t = types.SimpleNamespace(dataParam={"Name": 0}, cells=cells)

    def cell(r, c):
        if c not in cells:
            cells[c] = Rec()
            cells[c].PcbColorToRGB = lambda col: PCBfunctions.kolorWarstwy.PcbColorToRGB(None, col)
            cells[c].findText = lambda text: text
        return cells[c]
    t.cellWidget = cell
    t.item = lambda r, c: cell(r, "item%d" % c)
    return t


t = table()
updateType(t, "Name", row)
check(("setChecked", True) in t.cells[0].calls and ("setColor", [255.0, 127.5, 0.0]) in t.cells[8].calls,
      "assign table: a row saved by pcb still loads (active %r, colour %r)" % (t.cells[0].calls, t.cells[8].calls))
for field in ("color", "active"):
    t = table()
    try:
        updateType(t, "Name", dict(row, **{field: EVIL}))
        refused = False
    except Exception as e:
        refused = isinstance(e, (ValueError, SyntaxError))
    check(clean() and refused, "assign table: code in the %s column is refused and not run" % field)

# 3. text saved in a document for an assembly object
loads, dumps = live("command/PCBassembly.py", "mainAssemblyObject", "loads", "dumps")
asm = types.SimpleNamespace(Type="assemblyMain", center=[1.0, 2.5, -3.0])
back = types.SimpleNamespace()
loads(back, dumps(asm))
check(back.Type == "assemblyMain" and back.center == [1.0, 2.5, -3.0], "assembly: a saved centre still loads: %r" % vars(back))
back = types.SimpleNamespace()
try:
    loads(back, ["assemblyMain", EVIL])
    refused = False
except Exception as e:
    refused = isinstance(e, (ValueError, SyntaxError))
check(clean() and refused and not hasattr(back, "center"), "assembly: code in the saved centre is refused and not run")

# 4. the .col colour cache next to a model file
model = os.path.join(tmp, "part.step")
open(model, "w").close()
colours = [(0.8, 0.2, 0.1, 0.0), (0.0, 0.0, 1.0, 0.0)]
getPartShape, fromSTP, fromIGS = live("PCBpartManaging.py", "partsManaging", "getPartShape", "getColorFromSTP", "getColorFromIGS")


def col_file(header, line2, brep=""):
    with open(os.path.join(tmp, "part.col"), "w") as f:
        f.write("%s|%s\n%s\n%s" % (header, os.path.getmtime(model), line2, brep))


def part():
    return types.SimpleNamespace(ViewObject=types.SimpleNamespace(DiffuseColor=None), Shape=None)


brep = Part.makeBox(1, 2, 3).exportBrepToString()
mgr = types.SimpleNamespace(objColors={}, colFileVersion=3)
col_file(3, str(colours), brep)
p = getPartShape(mgr, model, part(), True)
check(p.ViewObject.DiffuseColor == colours and mgr.objColors[model]["col"] == colours and abs(p.Shape.Volume - 6.0) < 1e-6,
      "col file (version 3): saved colours and shape still load")
mgr = types.SimpleNamespace(objColors={}, colFileVersion=3)
col_file(3, EVIL, brep)
p = part()
try:
    getPartShape(mgr, model, p, True)
except Exception:
    pass  # past the reader the function needs a window to rebuild the cache
check(clean() and p.ViewObject.DiffuseColor is None, "col file (version 3): code in the colour line is not run")

for name, fn in (("STEP", fromSTP), ("IGES", fromIGS)):
    mgr = types.SimpleNamespace(objColors={})
    col_file(2, str(colours))
    p = fn(mgr, model, part())
    check(p.ViewObject.DiffuseColor == colours and mgr.objColors[model] == colours, "col file (%s, version 2): saved colours still load" % name)
    mgr = types.SimpleNamespace(objColors={})
    col_file(2, EVIL)
    p = part()
    fn(mgr, model, p)  # the reader then rebuilds the cache from the (empty) model file
    check(clean() and not p.ViewObject.DiffuseColor, "col file (%s, version 2): code in the colour line is not run" % name)

# 5. the colour text addPart reads back (PCBpartManaging 592/653) is the literal addNewParam stored
check(ast.literal_eval(ses.query(PCBdataBase.modelsParam).one().color) == (1.0, 0.5, 0.0), "stored annotation colour reads back as a plain tuple")

# 6. every eval/exec left in pcb is on the reviewed list of internal-only calls
KEPT = {"command/PCBexportDrillingMap.py": 36, "command/PCBexport.py": 1, "command/PCBsections.py": 1, "command/PCBexportHoles.py": 1,
        "command/PCBexportBOM.py": 1, "command/PCBglue.py": 1}
found = {}
for root, dirs, files in os.walk(pcb_dir):
    dirs[:] = [x for x in dirs if x not in ("_vendor", "__pycache__", ".git")]
    for f in files:
        if f.endswith(".py"):
            path = os.path.join(root, f)
            n = len(re.findall(r"(?<![\w.])(?:eval|exec)\s*\(", open(path, encoding="utf-8", errors="replace").read()))
            if n:
                found[os.path.relpath(path, pcb_dir).replace(os.sep, "/")] = n
check(found == KEPT, "eval/exec calls left in pcb match the reviewed list: %r" % found)

_harness.summary(bad, "FAILED: %s" % bad)
