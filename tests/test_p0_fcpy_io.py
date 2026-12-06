"""Phase 0 FreeCAD-Python fixes in importers and Addon Manager: PIT-P0343 DXF mode, P0346 SVG hidden doc, P1325 CSG intersection,
P1216 stpZ/glTF in console mode, P1163 Nastran export, P0848 uninstall, P0838 proxy settings. Run with freecadcmd."""
import os, sys, types, tempfile, gzip, shutil
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import _harness
import FreeCAD
bad = []
NS = types.SimpleNamespace
TMP = tempfile.mkdtemp(prefix="p0_fcpy_io_")


def check(c, m, extra=None):
    print(("ok   " if c else "FAIL ") + m + ("" if c or extra is None else "  -> %s" % (extra,)))
    sys.stdout.flush()
    if not c:
        bad.append(m)


# ---- P0343: a DxfImportMode set by a script survives readPreferences; the preference page still wins when it changes
import importDXF
g = FreeCAD.ParamGet("User parameter:BaseApp/Preferences/Mod/Draft")
BOOLS = ("dxfImportAsDraft", "dxfImportAsPrimitives", "dxfImportAsShapes", "dxfImportAsFused")


def reset():
    for b in BOOLS:
        g.RemBool(b)
    g.RemInt("DxfImportMode"); g.RemInt("DxfImportModeSynced")


reset()
g.SetInt("DxfImportMode", 0)
importDXF.readPreferences()
check(g.GetInt("DxfImportMode", -1) == 0 and g.GetBool("dxfImportAsDraft", False), "P0343: script-set mode 0 is kept on a fresh profile", g.GetInt("DxfImportMode", -1))
g.SetBool("dxfImportAsDraft", False); g.SetBool("dxfImportAsPrimitives", True)  # what the preference page does
importDXF.readPreferences()
check(g.GetInt("DxfImportMode", -1) == 1, "P0343: a change on the preference page still sets the mode", g.GetInt("DxfImportMode", -1))
g.SetInt("DxfImportMode", 3)
importDXF.readPreferences()
check(g.GetInt("DxfImportMode", -1) == 3 and g.GetBool("dxfImportAsFused", False) and not g.GetBool("dxfImportAsPrimitives", True),
      "P0343: script-set mode 3 wins later and the booleans follow", g.GetInt("DxfImportMode", -1))
importDXF.readPreferences()
check(g.GetInt("DxfImportMode", -1) == 3, "P0343: the mode is stable on the next read")
reset()
g.SetBool("dxfImportAsDraft", True); g.SetInt("DxfImportMode", 2)  # profile from before this fix
importDXF.readPreferences()
check(g.GetInt("DxfImportMode", -1) == 0, "P0343: an old profile keeps following its booleans", g.GetInt("DxfImportMode", -1))
reset()

# ---- P0346: SVG export of a sketch closes its hidden helper document
import Part, importSVG
d = FreeCAD.newDocument("P0Svg")
sk = d.addObject("Sketcher::SketchObject", "Sk")
sk.addGeometry(Part.LineSegment(FreeCAD.Vector(0, 0, 0), FreeCAD.Vector(10, 5, 0)))
d.recompute()
before = set(FreeCAD.listDocuments())
svg_path = os.path.join(TMP, "sk.svg")
importSVG.export([sk], svg_path)
after = set(FreeCAD.listDocuments())
check(os.path.getsize(svg_path) > 100 and after == before, "P0346: no hidden document left after SVG export", sorted(after - before))

# ---- P1325: intersection() with 3, 1 and 2 children imports
import importCSG
CUBE = "cube(size = [10, 10, 10], center = false);"
MOVE = "multmatrix([[1, 0, 0, %d], [0, 1, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1]]) { " + CUBE + " }"
for n, vol in ((3, 500.0), (1, 1000.0), (2, 500.0)):
    kids = [CUBE, MOVE % 5, MOVE % 2][:n]
    path = os.path.join(TMP, "i%d.csg" % n)
    with open(path, "w") as f:
        f.write("intersection() {\n\t" + "\n\t".join(kids) + "\n}\n")
    try:
        doc = importCSG.open(path)
        doc = doc or FreeCAD.ActiveDocument
        doc.recompute()
        tops = [o for o in doc.Objects if not o.InList and hasattr(o, "Shape")]
        got = tops[0].Shape.Volume if len(tops) == 1 else None
        check(got is not None and abs(got - vol) < 1e-6, "P1325: intersection() of %d imports, volume %.0f" % (n, vol), (got, [o.Name for o in tops]))
    except Exception as e:
        check(False, "P1325: intersection() of %d imports" % n, repr(e))

# ---- P1216: .stpZ and glTF open through the file-type table in console mode
import Import
d = FreeCAD.newDocument("P0Imp")
box = d.addObject("Part::Box", "B")
d.recompute()
box.Shape.tessellate(0.1)  # glTF needs triangles; nothing makes them without the window
step, stpz, glb = (os.path.join(TMP, n) for n in ("b.step", "b.stpZ", "b.glb"))
Import.export([box], step)
with open(step, "rb") as fi, gzip.open(stpz, "wb") as fo:
    shutil.copyfileobj(fi, fo)
for path in (stpz, glb):
    ext = os.path.splitext(path)[1]
    try:
        if path == glb:
            FreeCAD.ActiveDocument = d
            import importlib
            mods = FreeCAD.getExportType("glb")
            check(mods == ["Import"], "P1216: glb export type is the console module", mods)
            importlib.import_module(mods[0]).export([box], glb)
        count = lambda: sum(len(x.Objects) for x in FreeCAD.listDocuments().values())
        n0 = count()
        FreeCAD.loadFile(path)
        check(count() > n0, "P1216: FreeCAD.loadFile reads %s in freecadcmd" % ext, (n0, count()))
    except Exception as e:
        check(False, "P1216: FreeCAD.loadFile reads %s in freecadcmd" % ext, repr(e))
try:
    import stepZ
    out = os.path.join(TMP, "out.stpZ")
    stepZ.export([box], out)
    with gzip.open(out, "rb") as f:
        head = f.read(20)
    check(head.startswith(b"ISO-10303-21"), "P1216: stepZ.export writes a gzipped STEP in freecadcmd", head)
except Exception as e:
    check(False, "P1216: stepZ.export writes a gzipped STEP in freecadcmd", repr(e))

# ---- P1163: Nastran export builds the model without exec, and refuses unsupported elements cleanly
class Rec:
    def __init__(self):
        self.calls = []

    def __getattr__(self, name):
        if name.startswith("add_"):
            return lambda *a, **k: self.calls.append((name, a, tuple(sorted(k.items()))))
        raise AttributeError(name)


_fake_nas = "pyNastran" not in sys.modules
try:
    import pyNastran.bdf.bdf  # noqa
    _fake_nas = False
except Exception:
    bdfmod = types.ModuleType("pyNastran.bdf.bdf")
    bdfmod.BDF = Rec
    bdfmod.CaseControlDeck = lambda lines: ("deck", tuple(lines))
    sys.modules["pyNastran"] = types.ModuleType("pyNastran")
    sys.modules["pyNastran.bdf"] = types.ModuleType("pyNastran.bdf")
    sys.modules["pyNastran.bdf.bdf"] = bdfmod
    _fake_nas = True
try:
    from feminout import exportNastranMesh as N
    import inspect
    check("exec(" not in inspect.getsource(N.write), "P1163: write() has no exec")
    V = FreeCAD.Vector
    nodes = {i + 1: V(i, i * 2, i * 0.5) for i in range(10)}
    for etype, table in (("ctetra4", {1: (1, 2, 3, 4)}), ("ctetra10", {7: tuple(range(1, 11))}), ("cbar", {2: (1, 2)}),
                         ("ctria3", {3: (1, 2, 3)}), ("cquad4", {4: (1, 2, 3, 4)})):
        a, b = Rec(), Rec()
        exec(N.get_pynastran_mesh(nodes, table, etype), {"model": a})  # the generated script, as before
        N.add_mesh_to_model(b, nodes, table, etype)
        norm = lambda calls: [(n, tuple(list(x) if isinstance(x, (list, tuple)) else x for x in args), k) for n, args, k in calls]
        check(repr(norm(a.calls)) == repr(norm(b.calls)) and len(b.calls) == len(nodes) + 1 and b.sol == 101,
              "P1163: %s: direct calls equal the generated script" % etype, (a.calls[-1], b.calls[-1]))
    import Fem
    out = os.path.join(TMP, "m.bdf")
    try:
        N.write(Fem.FemMesh(), out)
        check(not os.path.exists(out), "P1163: an unsupported/empty mesh is refused without TypeError")
    except Exception as e:
        check(False, "P1163: an unsupported/empty mesh is refused without TypeError", repr(e))
except ImportError as e:
    _harness.skip("P1163: FEM module not available (%s)" % e)
if _fake_nas:
    for k in ("pyNastran", "pyNastran.bdf", "pyNastran.bdf.bdf"):
        sys.modules.pop(k, None)

# ---- P0848: uninstall does not trust the add-on's digest or script
sys.path.insert(0, os.path.join(FreeCAD.getHomePath(), "Mod", "AddonManager"))
try:
    import addonmanager_uninstaller as U
except Exception as e:
    U = None
    _harness.skip("P0848: Addon Manager not importable here (%s)" % e)
if U:
    macro_dir = os.path.join(TMP, "Macro"); addon = os.path.join(TMP, "Mod", "Evil"); os.makedirs(macro_dir); os.makedirs(addon)
    victim = os.path.join(TMP, "victim.txt"); victim_macro = os.path.join(TMP, "other.FCMacro")
    mine = os.path.join(macro_dir, "Mine.FCMacro"); subdir = os.path.join(macro_dir, "dir.FCMacro")
    for p in (victim, victim_macro, mine, os.path.join(addon, "Mine.FCMacro")):  # the installer copied Mine from the add-on
        open(p, "w").close()
    os.makedirs(subdir)
    with open(os.path.join(addon, "AM_INSTALLATION_DIGEST.txt"), "w") as f:
        f.write("# comment\n%s\n%s\n%s\n%s\n%s\n" % (victim, victim_macro, os.path.join(macro_dir, "..", "victim.txt"), subdir, mine))
    real_paths = U.fci.DataPaths
    U.fci.DataPaths = lambda: NS(macro_dir=macro_dir, mod_dir=os.path.join(TMP, "Mod"))
    try:
        U.AddonUninstaller.remove_extra_files(addon)
        check(os.path.exists(victim) and os.path.exists(victim_macro) and os.path.isdir(subdir), "P0848: files outside the macro folder are not removed")
        check(not os.path.exists(mine), "P0848: the add-on's own macro file is removed")
        marker = os.path.join(TMP, "script_ran")
        with open(os.path.join(addon, "uninstall.py"), "w") as f:
            f.write("open(%r, 'w').close()\n" % marker)
        prefs = FreeCAD.ParamGet("User parameter:BaseApp/Preferences/Addons")
        prefs.RemBool("RunUninstallScripts")
        U.AddonUninstaller.run_uninstall_script(addon)
        check(not os.path.exists(marker), "P0848: uninstall.py is not run by default")
        prefs.SetBool("RunUninstallScripts", True)
        U.AddonUninstaller.run_uninstall_script(addon)
        check(os.path.exists(marker), "P0848: uninstall.py runs when the preference allows it")
        prefs.RemBool("RunUninstallScripts")
        status = []
        un = U.AddonUninstaller(NS(name="NoSuchAddon_p0", set_status=status.append))
        ok = un.run()
        check(ok is False and status == [], "P0848: a failed uninstall does not mark the add-on as not installed", status)
    finally:
        U.fci.DataPaths = real_paths

# ---- P0838: proxy settings (dialog code: source checks, plus the type conversion)
am = os.path.join(FreeCAD.getHomePath(), "Mod", "AddonManager")
s_net = open(os.path.join(am, "NetworkManager.py"), encoding="utf-8").read()
s_opt = open(os.path.join(am, "AddonManagerOptions.py"), encoding="utf-8").read()
check("result == QtWidgets.QDialogButtonBox.Ok" not in s_net, "P0838: proxy login no longer compares exec() with a button code (source check)")
check('ProxyType.from_string(fci.Preferences().get("proxy_type"))' in s_opt, "P0838: stored proxy type is converted before comparing (source check)")
check('set("proxy_host", host)' in s_opt and 'set("proxy_port", port)' in s_opt, "P0838: placeholder text is not saved as proxy host (source check)")

_harness.summary(bad, "FAILED: %s" % bad)
