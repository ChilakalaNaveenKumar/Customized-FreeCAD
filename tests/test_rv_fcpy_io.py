"""Review 2026-12-06: add-on uninstall removes only macro files the installer copied (not the user's own macros
named in the digest); the Mystran mesh writer adds the mesh without exec. Run with freecadcmd."""
import os, sys, io, types, tempfile, inspect
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import _harness
import FreeCAD
bad = []
NS = types.SimpleNamespace
TMP = tempfile.mkdtemp(prefix="rv_fcpy_io_")


def check(c, m, extra=None):
    print(("ok   " if c else "FAIL ") + m + ("" if c or extra is None else "  -> %s" % (extra,)))
    sys.stdout.flush()
    if not c:
        bad.append(m)


def touch(path, text=""):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write(text)
    return path


# ---- uninstall: the digest may only remove macro files that the installer copied from this add-on
sys.path.append(os.path.join(FreeCAD.getHomePath(), "Mod", "AddonManager"))
try:
    import addonmanager_uninstaller as U
except Exception as e:
    U = None
    _harness.skip("uninstall: Addon Manager not importable here (%s)" % e)
if U:
    macro_dir = os.path.join(TMP, "Macro")
    addon = os.path.join(TMP, "Mod", "SomeAddon")
    touch(os.path.join(addon, "macros", "Shipped.FCMacro"), "shipped")
    touch(os.path.join(addon, "Linked.FCMacro"), "shipped")
    shipped = touch(os.path.join(macro_dir, "Shipped.FCMacro"), "shipped")  # what the installer copied
    users = touch(os.path.join(macro_dir, "MyOwnWork.FCMacro"), "the user's work")  # only named in the digest
    target = touch(os.path.join(TMP, "elsewhere", "target.FCMacro"), "the user's work")
    linked = os.path.join(macro_dir, "Linked.FCMacro")
    os.symlink(target, linked)
    touch(os.path.join(addon, "AM_INSTALLATION_DIGEST.txt"), "# extra files\n%s\n%s\n%s\n" % (shipped, users, linked))
    real_paths = U.fci.DataPaths
    U.fci.DataPaths = lambda: NS(macro_dir=macro_dir, mod_dir=os.path.join(TMP, "Mod"))
    try:
        U.AddonUninstaller.remove_extra_files(addon)
    finally:
        U.fci.DataPaths = real_paths
    check(os.path.exists(users) and open(users).read() == "the user's work", "uninstall: the user's own macro named in the digest is kept")
    check(not os.path.exists(shipped), "uninstall: the macro the installer copied from the add-on is removed")
    check(not os.path.lexists(linked) and open(target).read() == "the user's work", "uninstall: a symlink with an add-on macro name is unlinked, its target is kept")

# ---- Mystran writer: add_mesh adds grid and elements with direct calls, the same as the script it writes
class Rec:
    """stands in for a pyNastran BDF model: records the add_* calls"""

    def __init__(self):
        self.calls = []

    def __getattr__(self, name):
        if name.startswith("add_"):
            return lambda *a, **k: self.calls.append((name, a, tuple(sorted(k.items()))))
        raise AttributeError(name)


_fake_nas = False
try:
    import pyNastran.bdf.bdf  # noqa
except Exception:
    bdfmod = types.ModuleType("pyNastran.bdf.bdf")
    bdfmod.BDF = Rec
    bdfmod.CaseControlDeck = lambda lines: ("deck", tuple(lines))
    sys.modules["pyNastran"] = types.ModuleType("pyNastran")
    sys.modules["pyNastran.bdf"] = types.ModuleType("pyNastran.bdf")
    sys.modules["pyNastran.bdf.bdf"] = bdfmod
    _fake_nas = True
try:
    import Fem
    from femsolver.mystran import add_mesh
    from feminout import exportNastranMesh as N
except ImportError as e:
    add_mesh = None
    _harness.skip("mystran: FEM module not available (%s)" % e)
if add_mesh:
    V = FreeCAD.Vector
    norm = lambda calls: repr([(n, tuple(list(x) if isinstance(x, (list, tuple)) else x for x in a), k) for n, a, k in calls])
    check("exec(" not in inspect.getsource(add_mesh), "mystran: add_mesh has no exec")

    def tetra():
        m = Fem.FemMesh()
        for i, p in enumerate(((0, 0, 0), (10, 0, 0), (0, 10, 0), (0, 0, 10), (10, 10, 10))):
            m.addNode(p[0], p[1], p[2], i + 1)
        m.addVolume([1, 2, 3, 4])
        m.addVolume([2, 3, 4, 5])
        return m, "ctetra4", 5 + 2

    def tria():
        m = Fem.FemMesh()
        for i, p in enumerate(((0, 0, 0), (10, 0, 0), (0, 10, 0), (10, 10, 0))):
            m.addNode(p[0], p[1], p[2], i + 1)
        m.addFace([1, 2, 3])
        m.addFace([2, 4, 3])
        return m, "ctria3", 4 + 2

    def bar():
        m = Fem.FemMesh()
        for i in range(3):
            m.addNode(i * 10.0, 0, 0, i + 1)
        m.addEdge([1, 2])
        m.addEdge([2, 3])
        return m, "cbar", 3 + 2

    for build in (tetra, tria, bar):
        mesh, etype, ncalls = build()
        writer = NS(femmesh=mesh, femnodes_mesh=None, femelement_table=None)
        model, out = Rec(), io.StringIO()
        try:
            ret = add_mesh.add_mesh(out, model, writer)
        except Exception as e:
            check(False, "mystran: %s: add_mesh runs" % etype, repr(e))
            continue
        ref = Rec()
        exec(out.getvalue(), {"model": ref})  # the script the writer puts next to the solver input
        check(N.get_export_element_type(mesh, writer.femelement_table) == etype and ret is model, "mystran: %s: setup is that element type" % etype)
        check(len(model.calls) == ncalls and norm(model.calls) == norm(ref.calls), "mystran: %s: the model gets the same cards as the written script" % etype,
              (len(model.calls), model.calls[-1:], ref.calls[-1:]))
        check("sol" not in vars(model) and "case_control_deck" not in vars(model), "mystran: %s: solver control is left to its own writer" % etype, sorted(vars(model)))
if _fake_nas:
    for k in ("pyNastran", "pyNastran.bdf", "pyNastran.bdf.bdf"):
        sys.modules.pop(k, None)

_harness.summary(bad, "FAILED: %s" % bad)
