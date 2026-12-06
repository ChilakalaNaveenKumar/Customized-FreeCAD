"""Science layer: caffeine and water from RDKit (counts, formula, bond lengths, angle), NaCl 2x2x2 from ASE
(ion count, Na-Cl = a/2), one-step undo, bad SMILES refused. Run with freecadcmd."""
import json, math, os, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "AIBridge"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import _harness
import FreeCAD
from aibridge import replay, server
from aibridge.tools import science
server.load_tools()
replay.ROOT = tempfile.mkdtemp()
bad = []


def rpc(_t, **a):
    return server.handle_line(json.dumps({"id": 1, "tool": _t, "args": a}))["result"]


def check(c, m):
    print(("ok   " if c else "FAIL ") + m)
    if not c:
        bad.append(m)


def kids(label):
    return {o.Label: o for o in d.getObjectsByLabel(label)[0].Group}


def centre(o):
    return o.Shape.BoundBox.Center


def stick_length(o):
    circles = [e for e in o.Shape.Edges if e.Curve.TypeId == "Part::GeomCircle"]
    return (circles[0].Curve.Center - circles[1].Curve.Center).Length if len(circles) >= 2 else 0.0


rpc("new_doc", name="Science")
d = FreeCAD.ActiveDocument

r = rpc("molecule", name="caffeine")
check(r["ok"], "caffeine: %s" % r.get("summary", r.get("error")))
k = kids("Caffeine")
atoms = [o for n, o in k.items() if "-" not in n]
check(len(atoms) == 24 and r["formula"] == "C8H10N4O2" and r["atoms"] == {"C": 8, "H": 10, "N": 4, "O": 2},
      "caffeine has 24 atoms incl. H, formula %s" % r["formula"])
check(r["bonds"] == 25 and len(k) == 49, "25 bonds as named features (%d features)" % len(k))
check(all("AIColor" in o.PropertiesList for o in k.values()), "every feature has an AIColor")
oxy = [o for o in atoms if o.Label.startswith("O")]
check(all(abs(o.AIColor[0] - 1.0) < 1e-3 and o.AIColor[1] < 0.1 for o in oxy), "oxygens are CPK red")

from rdkit import Chem
from rdkit.Chem import AllChem
m = Chem.AddHs(Chem.MolFromSmiles(r["smiles"]))
p = AllChem.ETKDGv3()
p.randomSeed = science.SEED
AllChem.EmbedMolecule(m, p)
AllChem.MMFFOptimizeMolecule(m, maxIters=2000)
cf = m.GetConformer()
nm = ["%s%d" % (a.GetSymbol(), a.GetIdx() + 1) for a in m.GetAtoms()]
worst, missing = 0.0, []
for b in m.GetBonds():
    i, j = b.GetBeginAtomIdx(), b.GetEndAtomIdx()
    ref = (cf.GetAtomPosition(i) - cf.GetAtomPosition(j)).Length() * 10.0
    o = k.get("%s-%s" % (nm[i], nm[j]))
    if o is None:
        missing.append("%s-%s" % (nm[i], nm[j]))
        continue
    for got in (stick_length(o), (centre(k[nm[i]]) - centre(k[nm[j]])).Length):
        worst = max(worst, abs(got - ref) / ref)
check(not missing and worst < 0.01, "every bond (stick and atom spacing) matches RDKit within 1%% (worst %.4f%%)%s"
      % (worst * 100, " missing %s" % missing if missing else ""))
double = [o for n, o in k.items() if "-" in n and len(o.Shape.Solids) == 2]
check(len(double) == 4, "caffeine shows 4 double bonds as two parallel sticks (C=O x2, C=C, C=N): %d" % len(double))
cc = [o for n, o in k.items() if n.startswith("C") and "-" not in n]
hh = [o for n, o in k.items() if n.startswith("H") and "-" not in n]
check(cc[0].Shape.BoundBox.XLength > hh[0].Shape.BoundBox.XLength, "C spheres larger than H (covalent radii)")

r = rpc("molecule", name="water")
check(r["ok"] and r["formula"] == "H2O", "water: %s" % r.get("summary", r.get("error")))
w = kids("Water")
o, h1, h2 = centre(w["O1"]), centre(w["H2"]), centre(w["H3"])
ang = math.degrees((h1 - o).getAngle(h2 - o))
check(abs(ang - 104.5) <= 3, "water H-O-H angle %.1f deg (104.5 +/- 3)" % ang)
check(abs((h1 - o).Length - 9.6) < 0.5, "O-H %.2f mm at 10 mm/A (~0.96 A)" % (h1 - o).Length)

n = len(d.Objects)
r = rpc("molecule", name="ethanol", scale="20mm", at="1m,0")
eth = kids("Ethanol") if r["ok"] else {}
bb = FreeCAD.BoundBox()
for o in eth.values():
    g = o.Shape.copy()
    g.Placement = o.getGlobalPlacement()
    bb.add(g.BoundBox)
check(r["ok"] and r["formula"] == "C2H6O" and len(eth) == 17 and abs(bb.Center.x - 1000) < 0.01 and abs(bb.ZMin) < 0.01,
      "ethanol at 20 mm/A: 9 atoms + 8 bonds, centred on at=1m,0 and resting on it")
d.undo()
check(len(d.Objects) == n and not d.getObjectsByLabel("Ethanol"), "undo removes the molecule in one step")

r = rpc("molecule", smiles="C1CC(")
check(r["ok"] is False and "smiles" in r.get("hint", "").lower(), "bad SMILES refused with a hint: %s" % r.get("error"))
check(len(d.Objects) == n, "a refused molecule leaves nothing behind")
r = rpc("molecule", name="unobtainium")
check(r["ok"] is False and r.get("hint"), "unknown name refused (no online lookup)")
r = rpc("molecule", name="acetylene")
k2 = kids("Acetylene")
check(r["ok"] and any(len(o.Shape.Solids) == 3 for n2, o in k2.items() if "-" in n2), "triple bond = three sticks")

r = rpc("crystal", name="NaCl", repeat="2,2,2")
check(r["ok"], "NaCl 2x2x2: %s" % r.get("summary", r.get("error")))
x = kids("NaCl")
na = [o for lb, o in x.items() if "-" not in lb and lb.split()[-1].startswith("Na")]
cl = [o for lb, o in x.items() if "-" not in lb and lb.split()[-1].startswith("Cl")]
check(len(na) == 32 and len(cl) == 32 and r["atoms"] == {"Na": 32, "Cl": 32}, "64 ions: 32 Na + 32 Cl")
dmin = min((centre(a) - centre(b)).Length for a in na for b in cl)
check(abs(dmin - 28.2) < 0.01, "nearest Na-Cl = a/2 = 2.82 A -> %.3f mm" % dmin)
sticks = [o for lb, o in x.items() if "-" in lb]
check(sticks and all(abs(stick_length(o) - 28.2) < 0.01 for o in sticks), "%d sticks, all Na-Cl at a/2" % len(sticks))
check(any(lb.endswith("Cell edges") for lb in x), "cell edges drawn")

r = rpc("crystal", name="NaCl", complete=True)
check(r["ok"] and r["shown"] == 27 and r["atoms"] == {"Na": 4, "Cl": 4}, "complete cell shows 27 ions, counts 4+4")
for nm2, want in (("CsCl", {"Cs": 1, "Cl": 1}), ("diamond", {"C": 8}), ("Cu", {"Cu": 4}), ("Fe", {"Fe": 2}),
                  ("graphite", {"C": 4})):
    r = rpc("crystal", name=nm2)
    check(r["ok"] and r["atoms"] == want, "%s cell: %s" % (nm2, r.get("summary", r.get("error"))))
check(rpc("crystal", name="kryptonite")["ok"] is False, "unknown crystal refused")
check(rpc("crystal", name="NaCl", repeat="0,1,1")["ok"] is False, "bad repeat refused")

r = rpc("science_handoff", topic="a model of the human heart")
check(r["ok"] and "Z-Anatomy" in r["summary"], "anatomy hands off to Z-Anatomy")

print("ALL OK" if not bad else "FAILED: %d" % len(bad))
_harness.finish(bad)
