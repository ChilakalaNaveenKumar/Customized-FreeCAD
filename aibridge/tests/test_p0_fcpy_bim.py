"""Phase 0 FreeCAD-Python fixes in BIM: PIT-P0365 material merge, P0367 area pref, P0339 IfcQuantities, P0338 IfcProperties,
P0330 IFC class allow-list, P0340 command fixes (source checks: those run only in dialogs). Run with freecadcmd."""
import os, sys, types, tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import _harness
import FreeCAD
bad = []


def check(c, m, extra=None):
    print(("ok   " if c else "FAIL ") + m + ("" if c or extra is None else "  -> %s" % (extra,)))
    sys.stdout.flush()
    if not c:
        bad.append(m)


import Arch
MOD = os.path.join(FreeCAD.getHomePath(), "Mod", "BIM")


def src(rel):
    return open(os.path.join(MOD, rel), encoding="utf-8").read()


# ---- P0365: merge duplicates keeps unique materials and merges the 001 copy
d = FreeCAD.newDocument("P0Mat")
m1 = Arch.makeMaterial("Concrete")
m2 = Arch.makeMaterial("Concrete")
m3 = Arch.makeMaterial("Steel")
m4 = Arch.makeMaterial("Grade 100")
user = d.addObject("App::FeaturePython", "User")
user.addProperty("App::PropertyLink", "Material")
user.Material = m2
d.recompute()
check(m2.Label == "Concrete001", "P0365: second 'Concrete' is labelled Concrete001", m2.Label)
cont = [o for o in d.Objects if hasattr(o, "Proxy") and hasattr(o.Proxy, "mergeByName")]
if not cont:
    import ArchMaterial
    proxy = ArchMaterial._ArchMaterialContainer.__new__(ArchMaterial._ArchMaterialContainer)
    proxy.Object = [o for o in d.Objects if o.isDerivedFrom("App::DocumentObjectGroup")][0]
else:
    proxy = cont[0].Proxy
    if not hasattr(proxy, "Object"):
        proxy.Object = cont[0]
if not hasattr(proxy, "mergeByName"):  # the view provider holds the method
    import ArchMaterial
    proxy = types.SimpleNamespace(Object=proxy.Object)
    ArchMaterial._ViewProviderArchMaterialContainer.mergeByName(proxy)
else:
    proxy.mergeByName()
d.recompute()
left = sorted(o.Label for o in d.Objects if o.isDerivedFrom("App::MaterialObject"))
check(left == ["Concrete", "Grade 100", "Steel"], "P0365: unique materials stay, only the copy is removed", left)
check(user.Material is not None and user.Material.Name == m1.Name, "P0365: the user of the copy now points to the original")

# ---- P0367: allowCrazyEdge is restored on the early-return and on the error path
import ArchComponent
grp = FreeCAD.ParamGet("User parameter:BaseApp/Preferences/Mod/TechDraw/debug")
grp.RemBool("allowCrazyEdge")
calc = types.SimpleNamespace(obj=types.SimpleNamespace(Label="X"), resetAreas=lambda: None, _flattenFace=lambda f: None)
holed = types.SimpleNamespace(findPlane=lambda: None, Wires=[1, 2])
ArchComponent.AreaCalculator._computeHorizontalAreaAndPerimeter(calc, [holed])
check("allowCrazyEdge" not in grp.GetBools(), "P0367: preference removed again after the early return")


def _raise():
    raise RuntimeError("expected test error")


try:
    ArchComponent.AreaCalculator._computeHorizontalAreaAndPerimeter(calc, [types.SimpleNamespace(findPlane=_raise)])
except RuntimeError:
    pass
check("allowCrazyEdge" not in grp.GetBools(), "P0367: preference removed again after an unexpected error")
grp.SetBool("allowCrazyEdge", False)
ArchComponent.AreaCalculator._computeHorizontalAreaAndPerimeter(calc, [holed])
check(grp.GetBool("allowCrazyEdge") is False, "P0367: an existing value is put back")
grp.RemBool("allowCrazyEdge")

# ---- P0339: the picked label selects its own Qto, and each quantity reads its own column
# (the module needs the window to import, so the methods are taken from its source)
import ast, textwrap
q_src = src("bimcommands/BimIfcQuantities.py")
q_tree = ast.parse(q_src)
fake_gui = types.SimpleNamespace()
q_ns = {"FreeCAD": FreeCAD, "FreeCADGui": fake_gui, "translate": lambda c, t: t}
for n in q_tree.body:
    if isinstance(n, ast.Assign) and n.targets[0].id in ("QPROPS", "QTO_TYPES", "QTO_COLUMNS"):
        exec(ast.get_source_segment(q_src, n), q_ns)
q_cls = [n for n in q_tree.body if isinstance(n, ast.ClassDef) and n.name == "BIM_IfcQuantities"][0]
q_funcs = [textwrap.dedent(ast.get_source_segment(q_src, n, padded=True)) for n in q_cls.body
           if isinstance(n, ast.FunctionDef) and n.name in ("add_qto", "apply_qto", "get_row")]
exec("class BIM_IfcQuantities:\n" + textwrap.indent("\n\n".join(q_funcs), "    ") + "\n", q_ns)
Q = types.SimpleNamespace(BIM_IfcQuantities=q_ns["BIM_IfcQuantities"])
FreeCADGui = fake_gui
_stubbed = []
if Q:
    import csv
    defs = {}
    with open(os.path.join(FreeCAD.getResourceDir(), "Mod", "BIM", "Presets", "qto_definitions.csv")) as f:
        for row in csv.reader(f, delimiter=";"):
            defs[row[0]] = row[1:]
    defs["Qto_AaCustomQuantities"] = ["Length", "IfcQuantityLength"]  # as CustomQtos.csv adds: at the end
    dlg = Q.BIM_IfcQuantities.__new__(Q.BIM_IfcQuantities)
    dlg.qtodefs = defs
    # same two lines as Activated()
    dlg.qtolabels = {"".join(map(lambda x: x if x.islower() else " " + x, t[4:]))[1:]: t for t in defs.keys()}
    dlg.qtokeys = sorted(dlg.qtolabels)
    check('self.qtolabels[self.qtokeys[index - 1]]' in src("bimcommands/BimIfcQuantities.py"), "P0339: add_qto looks the key up by label")
    d2 = FreeCAD.newDocument("P0Qto")
    wall = d2.addObject("Part::Feature", "W")
    picked = []
    dlg.ifcqtolist = {}
    dlg.update_line = lambda name, qto: picked.append(qto)
    label = "Wall Base Quantities"
    dlg.form = types.SimpleNamespace(comboQto=types.SimpleNamespace(currentIndex=lambda: dlg.qtokeys.index(label) + 1))
    FreeCADGui.Selection = types.SimpleNamespace(getSelection=lambda: [wall])
    dlg.add_qto()
    check(picked == ["Qto_WallBaseQuantities"], "P0339: picking '%s' adds Qto_WallBaseQuantities" % label, picked)
    del picked[:]
    label = "Aa Custom Quantities"
    dlg.add_qto()
    old = list(defs.keys())[dlg.qtokeys.index(label)]
    check(picked == ["Qto_AaCustomQuantities"] and old != picked[0], "P0339: a custom Qto is found by its label (index lookup gave %s)" % old, picked)

    texts = ["W", "4000 mm", "200 mm", "3000 mm", "", "0.8 m²", "12 m²", "2.4 m³"]
    cells = [types.SimpleNamespace(text=lambda t=t: t, toolTip=lambda: "W") for t in texts]
    dlg.qmodel = types.SimpleNamespace(rowCount=lambda: 1, item=lambda r, c=0: cells[c])
    dlg.apply_qto(wall, "Qto_WallBaseQuantities")
    got = {p: getattr(wall, p).Value for p in ("Length", "Width", "Height", "GrossSideArea", "GrossVolume", "NetVolume")}
    check(got["Length"] == 4000 and got["Width"] == 200 and got["Height"] == 3000, "P0339: Length/Width/Height come from their own columns", got)
    check(abs(got["GrossVolume"] - 2.4e9) < 1 and abs(got["NetVolume"] - 2.4e9) < 1, "P0339: Gross/NetVolume come from the Volume column", got)
    check(got["GrossSideArea"] == 0, "P0339: a quantity with no matching column stays 0 (was: last column)", got)
    s = src("bimcommands/BimIfcQuantities.py")
    check('for name in names:\n                suffix = ""' in s, "P0339: '(duplicate)' suffix is reset per row (source check)")
for n in _stubbed:
    delattr(FreeCADGui, n)

# ---- P0338: the property map is created under its real name
s = src("bimcommands/BimIfcProperties.py")
check("IfcPRoperties" not in s and s.count('"IfcProperties",') >= 1, "P0338: accept() adds 'IfcProperties' (source check)")
check('if prop + ";;" + pset in self.objectslist[name][1]:' in s, "P0338: updateDicts tests the key it then reads (source check)")

# ---- P0330: only FreeCAD's own BIM/Draft classes can be named by an IFC file
from importers import importIFCHelper as H
import ArchWall
check(H.getFreeCADClass("<class 'ArchWall._Wall'>") is ArchWall._Wall, "P0330: <class 'ArchWall._Wall'> is accepted")
import draftobjects.wire
check(H.getFreeCADClass("<class 'draftobjects.wire.Wire'>") is draftobjects.wire.Wire, "P0330: dotted Draft class is accepted")
evil_dir = tempfile.mkdtemp(prefix="p0_evil_")
marker = os.path.join(evil_dir, "ran")
with open(os.path.join(evil_dir, "p0evilmod.py"), "w") as f:
    f.write("open(%r, 'w').close()\nclass Thing:\n    def __init__(self, obj):\n        pass\n" % marker)
os.makedirs(os.path.join(evil_dir, "p0evilpkg"))
with open(os.path.join(evil_dir, "p0evilpkg", "__init__.py"), "w") as f:
    f.write("open(%r, 'w').close()\n" % marker)
sys.path.insert(0, evil_dir)
refused = ["<class 'p0evilmod.Thing'>", "p0evilmod.Thing", "<class 'p0evilpkg.sub.Thing'>", "<class 'os.system'>", "<class 'subprocess.Popen'>",
           "<class 'builtins.eval'>", "ArchWall.FreeCAD", "<class 'ArchWall._Wall'>; import os", "", "nodot"]
got = [v for v in refused if H.getFreeCADClass(v) is not None]
check(not got, "P0330: %d foreign or malformed class names are refused" % len(refused), got)
check(not os.path.exists(marker) and "p0evilmod" not in sys.modules and "p0evilpkg" not in sys.modules, "P0330: the foreign modules were never imported")

NS = types.SimpleNamespace
d3 = FreeCAD.newDocument("P0Ifc")


def fake_ifc(appclass):
    vals = {"FreeCADType": "Part::FeaturePython", "FreeCADName": "Restored", "FreeCADAppObject": appclass}
    f = {1: NS(Name="FreeCADPropertySet")}
    for i, (k, v) in enumerate(vals.items()):
        f[10 + i] = NS(Name=k, NominalValue=NS(wrappedValue=v))
    return {1: [10, 11, 12]}, f


obj, par = H.createFromProperties(*fake_ifc("<class 'p0evilmod.Thing'>"), [])
check(obj is None and not d3.Objects and not os.path.exists(marker), "P0330: createFromProperties skips the foreign class and makes no object")
obj, par = H.createFromProperties(*fake_ifc("<class 'ArchWall._Wall'>"), [])
check(obj is not None and type(getattr(obj, "Proxy", None)).__name__ == "_Wall", "P0330: a real Arch class is still restored")
sys.path.remove(evil_dir)

# ---- P0340: dialog-only fixes, checked in the source
checks = [
    ("bimcommands/BimPreflight.py", "lambda checked=False, b=butname: self.testCustom(b)", "Preflight custom buttons bind their own test"),
    ("bimcommands/BimProjectManager.py", '.lower().endswith(".fcstd")', "ProjectManager template name is compared in lower case"),
    ("bimcommands/BimRewire.py", "nobj.Shape = wire", "Rewire sets Shape"),
    ("bimcommands/BimLayers.py", "tuple(vobj.LineColor[:3]) != tuple(color[:3])", "Layers compares RGB with RGB"),
    ("bimcommands/BimIfcExplorer.py", "del self.products[nproducts:]", "IfcExplorer does not re-append products"),
    ("bimcommands/BimIfcExplorer.py", "omesh = self.omeshes[eid].copy()", "IfcExplorer works on mesh copies"),
]
for rel, text, msg in checks:
    check(text in src(rel), "P0340: %s (source check)" % msg)
s = src("bimcommands/BimPanel.py")
a = s.index('"Create Panel Sheet"'); b = s.index('Arch.makePanelSheet(__objs__)', a)
check("commitTransaction" not in s[a:b], "P0340: PanelSheet no longer commits before creating (source check)")

_harness.summary(bad, "FAILED: %s" % bad)
