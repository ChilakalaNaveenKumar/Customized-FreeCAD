"""kb/gen/x_api.py: a built-in function (its __module__ is a module, the error that stopped 10 modules) is described,
every module ends with a .json, a module that stopped the run is tried once more and then recorded with its trace."""
import importlib.util, json, os, sys, tempfile, types
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE); import _harness
import FreeCAD
spec = importlib.util.spec_from_file_location("rv_x_api", os.path.join(HERE, "..", "kb", "gen", "x_api.py"))
xa = importlib.util.module_from_spec(spec); spec.loader.exec_module(xa)
bad = []


def check(c, m):
    print(("ok   " if c else "FAIL ") + m)
    if not c:
        bad.append(m)


def rec(d, mn):
    p = os.path.join(d, mn + ".json")
    return json.load(open(p)) if os.path.exists(p) else None


# the real modules that used to stop the collector
import MeshPart, PartDesign
for mn, m, want in (("PartDesign", PartDesign, "makeFilletArc"), ("MeshPart", MeshPart, "meshFromShape")):
    try:
        names = [i["name"] for i in xa.describe(mn, m)]
    except AttributeError as e:
        names = "raised %r" % e
    check(want in names, "%s is described and has %s: %s" % (mn, want, names))
check(not isinstance(getattr(PartDesign.makeFilletArc, "__module__", ""), str), "the case is real: a built-in's __module__ is not text here")
units = xa.load_module("FreeCAD.Units")
check(units is FreeCAD.Units, "a dotted name that is an attribute (FreeCAD.Units) is loaded")
check("parseQuantity" in [i["name"] for i in xa.describe("FreeCAD.Units", units)], "FreeCAD.Units is described")
try:
    xa.load_module("no_such_pkg_rv.mod"); check(False, "an unknown module raises")
except ModuleNotFoundError:
    check(True, "an unknown module raises ModuleNotFoundError")

# stand-in modules for the bookkeeping
good = types.ModuleType("good")
exec("def make(a, b=2):\n    'Make a thing.'\n\nclass Thing:\n    'A thing.'\n", good.__dict__)
good.make.__module__ = good.Thing.__module__ = "good"


def load(mn):
    if mn == "needsgui":
        raise AttributeError("module 'FreeCADGui' has no attribute 'addCommand'")
    if mn == "broken":
        raise ImportError("No module named 'zzz'")
    return good


d = tempfile.mkdtemp(); log = []
res = xa.collect(["good", "needsgui", "broken"], d, load, log.append)
check(res == {"good": "ok", "needsgui": "error", "broken": "error"}, "states: %s" % res)
check([i["name"] for i in rec(d, "good")] == ["Thing", "make"] and rec(d, "good")[1]["sig"] == "(a, b=2)", "a module's functions and classes are written")
check(rec(d, "needsgui").get("needs") == "window" and "addCommand" in rec(d, "needsgui")["error"], "a module asking for the GUI is recorded as needing the window: %s" % rec(d, "needsgui"))
check("needs" not in rec(d, "broken") and "zzz" in rec(d, "broken")["error"], "another import error keeps its message: %s" % rec(d, "broken"))
check(any(l.startswith("NOT COLLECTED 2: broken, needsgui") for l in log), "the run names the modules it could not collect: %s" % log[-1])
check(all(rec(d, m) is not None for m in ("good", "needsgui", "broken")), "every module has a .json")
calls = []
res = xa.collect(["good", "broken"], d, lambda mn: (calls.append(mn), good)[1], log.append)
check(calls == ["broken"] and res == {"good": "have", "broken": "ok"} and isinstance(rec(d, "broken"), list),
      "an import error is tried again next run, a collected module is not: %s %s" % (calls, res))

# a run that died inside a module: marker without .json
d = tempfile.mkdtemp()
open(os.path.join(d, "good.start"), "w").write("1")
res = xa.collect(["good"], d, load, log.append)
check(res == {"good": "ok"} and isinstance(rec(d, "good"), list), "after one death the module is tried again: %s" % res)
d = tempfile.mkdtemp()
open(os.path.join(d, "good.start"), "w").write("2\nFatal Python error: Segmentation fault\n  File \"x.py\", line 3 in describe\n")
calls = []
res = xa.collect(["good"], d, lambda mn: (calls.append(mn), good)[1], log.append)
r = rec(d, "good")
check(res == {"good": "died"} and calls == [] and r.get("died") == 2 and "Segmentation fault" in r.get("trace", ""),
      "after two deaths it is recorded with what the dying run left, not imported again: %s" % r)
check(any("NOT COLLECTED 1: good" in l for l in log), "and the run says so")
res = xa.collect(["good"], d, lambda mn: (calls.append(mn), good)[1], log.append)
check(res == {"good": "died"} and calls == [], "the record is kept on later runs")
res = xa.collect(["good"], d, lambda mn: (calls.append(mn), good)[1], log.append, force=True)
check(res == {"good": "ok"} and calls == ["good"], "naming the module (force) tries it again")
check(xa.read_start(os.path.join(d, "nope.start")) == (0, ""), "no marker means no earlier try")
check(len(xa.MODS) == len(set(xa.MODS)) and "PartDesign" in xa.MODS, "the module list has no duplicates")
_harness.summary(bad, "FAILED: %s" % bad)
