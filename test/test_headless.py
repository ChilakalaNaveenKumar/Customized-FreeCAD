import os, re, sys, json
HERE = "/Users/chilakalanaveenkumar/workarea/ai-cad/addon"
sys.path.insert(0, HERE + "/AutoCADFeel")
import FreeCAD
fails = []
def check(label, ok, extra=""):
    print(("PASS " if ok else "FAIL ") + label + (" " + str(extra) if extra else ""))
    if not ok: fails.append(label)

# 1. alias targets exist (Draft: scan source; Std/others: GUI command dump)
from acadfeel import aliases
mod = "/Users/chilakalanaveenkumar/workarea/ai-cad/apps/FreeCAD-dev.app/Contents/Resources/Mod"
known = set()
for root, _, files in os.walk(mod + "/Draft"):
    for f in files:
        if f.endswith(".py"):
            known |= set(re.findall(r"addCommand\(\s*[\"'](\w+)[\"']", open(os.path.join(root, f), errors="ignore").read()))
for line in open(HERE + "/test/cmds.txt", encoding="utf-8"):
    if "|" in line: known.add(line.split("|")[0])
missing = [t for t in aliases.command_targets() if t not in known]
check("alias targets exist (%d targets, %d aliases)" % (len(aliases.command_targets()), len(aliases.ALIASES)), not missing, missing)
dups = [n for n in aliases.ALIASES if sum(n in t[0] for t in aliases.TABLE) > 1]
check("no alias defined twice", not dups, dups)

# 2. prefs apply / restore
from acadfeel import prefs
G = lambda g: FreeCAD.ParamGet(prefs.BASE + g)
v = G("View"); d = G("Mod/Draft")
v.SetString("NavigationStyle", "Gui::CADNavigationStyle"); v.SetFloat("PickRadius", 5.0); d.SetInt("snapRange", 8)
v.RemBool("ZoomAtCursor") if any(c[1]=="ZoomAtCursor" for c in v.GetContents() or []) else None
before = {(g,n):prefs._get(g,n,k) for g,n,k,_ in prefs.PRESET}
print("before", before)
prefs.apply()
after = {(g,n):prefs._get(g,n,k) for g,n,k,_ in prefs.PRESET}
print("after ", after)
check("apply NavigationStyle", after[("View","NavigationStyle")] == "Gui::RevitNavigationStyle")
check("apply ZoomAtCursor/InvertZoom", after[("View","ZoomAtCursor")] is True and after[("View","InvertZoom")] is True)
check("apply snaps (Lock,Endpoint,Midpoint,Center,Intersection)", after[("Mod/Draft","snapModes")] == "100001100101000", after[("Mod/Draft","snapModes")])
check("apply PickRadius/snapRange/Top view", after[("View","PickRadius")] == 8.0 and after[("Mod/Draft","snapRange")] == 12 and after[("View","NewDocumentCameraOrientation")] == "Top")
prefs.apply()  # second apply must not overwrite the saved originals
check("restore returns True", prefs.restore())
back = {(g,n):prefs._get(g,n,k) for g,n,k,_ in prefs.PRESET}
check("restore equals original (incl. absent keys removed)", back == before, back)
check("restore with nothing saved is a no-op", prefs.restore() is False)

# 3. geometry
from acadfeel import geometry as ge
r = (0, 0, 100, 100)
polys = {"inside": [[(10,10),(90,10)]], "cross": [[(50,50),(150,50)]], "outside": [[(200,200),(300,200)]], "through": [[(-50,50),(150,50)]], "poly2": [[(10,10),(20,10)],[(10,20),(200,20)]]}
w = ge.select(polys, r, False); c = ge.select(polys, r, True)
check("window picks only fully inside", sorted(w) == ["inside"], w)
check("crossing picks touching + inside, not outside", sorted(c) == ["cross","inside","poly2","through"], c)

# 4. fuzzy
from acadfeel import fuzzy
entries = []
for line in open(HERE + "/test/cmds.txt", encoding="utf-8"):
    if "|" in line:
        n, m, s = line.rstrip("\n").split("|"); entries.append((n, fuzzy.clean(m), "", s))
sys.modules.setdefault("FreeCADGui", type(sys)("FreeCADGui"))
from acadfeel.draft_static import DRAFT
seen={e[0] for e in entries}
entries += [(n, m, t, "") for n, m, t in DRAFT if n not in seen]
for q, want in [("fit all", "Std_ViewFitAll"), ("polyline", "Draft_Wire"), ("recangle", "Draft_Rectangle"), ("measure", "Std_Measure"), ("hatch", "Draft_Hatch")]:
    top = [e[0] for e in fuzzy.rank(q, entries, 5)]
    check("fuzzy '%s' -> %s in top5" % (q, want), want in top, top)
print("FAILS:", fails)
