"""Science models from computed coordinates: ball-and-stick molecules (RDKit: SMILES -> ETKDG -> MMFF) and
crystal cells/supercells (ASE, or built-in lattice data). Real distances in angstrom, scaled to model size."""
import math
import re

import FreeCAD
import Part
from FreeCAD import Vector

from .. import units
from ..registry import ToolFailed, doc as _doc, tool

SEED = 0xF00D
# common names -> SMILES; anything else must come as SMILES (no network lookups)
NAMES = {
    "water": "O", "caffeine": "CN1C=NC2=C1C(=O)N(C(=O)N2C)C", "methane": "C", "ethane": "CC",
    "ethylene": "C=C", "ethene": "C=C", "acetylene": "C#C", "ethyne": "C#C", "ammonia": "N",
    "carbon dioxide": "O=C=O", "co2": "O=C=O", "carbon monoxide": "[C-]#[O+]", "oxygen": "O=O",
    "nitrogen": "N#N", "hydrogen": "[H][H]", "methanol": "CO", "ethanol": "CCO", "acetone": "CC(C)=O",
    "acetic acid": "CC(=O)O", "formaldehyde": "C=O", "benzene": "c1ccccc1", "toluene": "Cc1ccccc1",
    "phenol": "Oc1ccccc1", "naphthalene": "c1ccc2ccccc2c1", "cyclohexane": "C1CCCCC1",
    "glucose": "OC[C@H]1OC(O)[C@H](O)[C@@H](O)[C@@H]1O", "urea": "NC(N)=O", "glycine": "NCC(=O)O",
    "alanine": "C[C@H](N)C(=O)O", "aspirin": "CC(=O)Oc1ccccc1C(=O)O", "paracetamol": "CC(=O)Nc1ccc(O)cc1",
    "acetaminophen": "CC(=O)Nc1ccc(O)cc1", "ibuprofen": "CC(C)Cc1ccc(cc1)C(C)C(=O)O",
    "nicotine": "CN1CCC[C@H]1c1cccnc1", "dopamine": "NCCc1ccc(O)c(O)c1", "serotonin": "NCCc1c[nH]c2ccc(O)cc12",
    "adrenaline": "CNC[C@H](O)c1ccc(O)c(O)c1", "hydrogen peroxide": "OO", "sulfuric acid": "OS(=O)(=O)O",
    "nitric acid": "O[N+](=O)[O-]", "hydrochloric acid": "Cl", "hcl": "Cl", "methylamine": "CN",
    "propane": "CCC", "butane": "CCCC", "octane": "CCCCCCCC", "cholesterol":
        "C[C@H](CCCC(C)C)[C@H]1CC[C@@H]2[C@@]1(CC[C@H]3[C@H]2CC=C4[C@@]3(CC[C@@H](C4)O)C)C",
    "vanillin": "COc1cc(C=O)ccc1O", "capsaicin": "COc1cc(CNC(=O)CCCC/C=C/C(C)C)ccc1O",
    "theobromine": "CN1C=NC2=C1C(=O)NC(=O)N2C", "citric acid": "OC(=O)CC(O)(C(=O)O)CC(=O)O",
}
# CPK-style colours (Jmol palette); unknown elements are pink
CPK = {
    "H": (1.0, 1.0, 1.0), "C": (0.25, 0.25, 0.25), "N": (0.19, 0.31, 0.97), "O": (1.0, 0.05, 0.05),
    "F": (0.56, 0.88, 0.31), "Cl": (0.12, 0.94, 0.12), "Br": (0.65, 0.16, 0.16), "I": (0.58, 0.0, 0.58),
    "S": (1.0, 1.0, 0.19), "P": (1.0, 0.5, 0.0), "B": (1.0, 0.71, 0.71), "Si": (0.94, 0.78, 0.63),
    "Li": (0.8, 0.5, 1.0), "Na": (0.67, 0.36, 0.95), "K": (0.56, 0.25, 0.83), "Cs": (0.34, 0.09, 0.56),
    "Mg": (0.54, 1.0, 0.0), "Ca": (0.24, 1.0, 0.0), "Al": (0.75, 0.65, 0.65), "Fe": (0.88, 0.4, 0.2),
    "Cu": (0.78, 0.5, 0.2), "Zn": (0.49, 0.5, 0.69), "Ni": (0.31, 0.82, 0.31), "Ti": (0.75, 0.76, 0.78),
    "Ag": (0.75, 0.75, 0.75), "Au": (1.0, 0.82, 0.14), "He": (0.85, 1.0, 1.0), "Ne": (0.7, 0.89, 0.96),
    "Ar": (0.5, 0.82, 0.89),
}
# covalent radii in angstrom (Cordero 2008)
RCOV = {
    "H": 0.31, "He": 0.28, "Li": 1.28, "B": 0.84, "C": 0.76, "N": 0.71, "O": 0.66, "F": 0.57, "Ne": 0.58,
    "Na": 1.66, "Mg": 1.41, "Al": 1.21, "Si": 1.11, "P": 1.07, "S": 1.05, "Cl": 1.02, "Ar": 1.06,
    "K": 2.03, "Ca": 1.76, "Ti": 1.60, "Fe": 1.32, "Ni": 1.24, "Cu": 1.32, "Zn": 1.22, "Br": 1.20,
    "Ag": 1.45, "I": 1.39, "Cs": 2.44, "Au": 1.36,
}
BOND_COLOR = (0.62, 0.62, 0.62)
CELL_COLOR = (0.35, 0.35, 0.35)
# name -> (lattice, a, c, [(element, fractional position)]) used when ASE is missing
CRYSTALS = {
    "nacl": ("rocksalt", 5.64, None, "Na Cl"), "cscl": ("cesiumchloride", 4.123, None, "Cs Cl"),
    "diamond": ("diamond", 3.567, None, "C"), "cu": ("fcc", 3.615, None, "Cu"),
    "fe": ("bcc", 2.8665, None, "Fe"), "graphite": ("graphite", 2.464, 6.711, "C"),
}
ALIASES = {
    "rocksalt": "nacl", "rock salt": "nacl", "sodium chloride": "nacl", "salt": "nacl", "halite": "nacl",
    "caesium chloride": "cscl", "cesium chloride": "cscl", "c": "diamond", "copper": "cu", "fcc cu": "cu",
    "fcc copper": "cu", "iron": "fe", "bcc fe": "fe", "bcc iron": "fe", "alpha iron": "fe",
}
FCC = [(0, 0, 0), (0, .5, .5), (.5, 0, .5), (.5, .5, 0)]
DOCS = {
    "molecule": {"name": "a common name (water, caffeine, ethanol, benzene, glucose, aspirin...) or a SMILES string",
                 "smiles": "SMILES for anything not in the name list, e.g. 'CCO'; name then only labels the part",
                 "scale": "model length per angstrom (default 10mm: a C-C bond of 1.54 A becomes 15.4 mm)",
                 "bond": "bond cylinder radius in angstrom (default 0.1)",
                 "hydrogens": "1 (default) shows every H atom, 0 leaves them out",
                 "at": "where the part goes, 'x,y' or 'x,y,z'; the model sits on that point",
                 "label": "part name; default the molecule name or its formula",
                 "result": "formula, atom counts per element, bond count; coordinates from RDKit ETKDG + MMFF",
                 "example": "molecule name=caffeine scale=10mm"},
    "crystal": {"name": "NaCl (rock salt), CsCl, diamond, Cu (fcc), Fe (bcc), graphite, or another element symbol "
                        "(ASE reference lattice)",
                "repeat": "cells along a,b,c, e.g. '2,2,2' (default 1,1,1)",
                "scale": "model length per angstrom (default 10mm)",
                "complete": "1 also adds the atoms on the far faces/edges/corners (textbook picture); "
                            "0 (default) keeps the true periodic count",
                "bonds": "1 (default) draws nearest-neighbour sticks", "edges": "1 (default) draws the cell edges",
                "at": "where the cell's origin corner goes, 'x,y' or 'x,y,z'",
                "label": "part name", "a": "override the lattice constant, e.g. '5.64' (angstrom)",
                "example": "crystal name=NaCl repeat=2,2,2"},
    "science_handoff": {"topic": "what was asked, e.g. 'human heart', 'electron orbitals', 'my hill terrain'",
                        "example": "science_handoff topic='human heart model'"},
}


def _rdkit():
    try:
        from rdkit import Chem, RDLogger
        from rdkit.Chem import AllChem, rdMolDescriptors
    except ImportError as e:
        raise ToolFailed("RDKit is not installed in FreeCAD's Python (%s)" % e,
                         "install it with FreeCAD's own pip: <FreeCAD>/Contents/Resources/bin/pip install rdkit")
    RDLogger.DisableLog("rdApp.*")
    return Chem, AllChem, rdMolDescriptors


def _rcov(el):
    if el in RCOV:
        return RCOV[el]
    try:
        from ase.data import atomic_numbers, covalent_radii
        return float(covalent_radii[atomic_numbers[el]])
    except Exception:
        return 1.5


def _flag(v, name):
    return units.boolean(v, name) if isinstance(v, str) else bool(v)


def _perp(u):
    w = u.cross(Vector(0, 0, 1))
    if w.Length < 1e-6:
        w = u.cross(Vector(1, 0, 0))
    return w.normalize()


def _sticks(p, q, r, order, side):
    """Cylinders from p to q: one, two or three parallel ones; side = a direction to spread them along."""
    u = q - p
    L = u.Length
    u = Vector(u).normalize()
    if order <= 1:
        return Part.makeCylinder(r, L, p, u)
    w = side - u * side.dot(u) if side is not None else Vector()
    w = Vector(w).normalize() if w.Length > 1e-6 else _perp(u)
    offs = (-r, r) if order == 2 else (-1.4 * r, 0.0, 1.4 * r)
    rr = r * (0.6 if order == 2 else 0.5)
    return Part.makeCompound([Part.makeCylinder(rr, L, p + w * o, u) for o in offs])


def _feature(d, part, label, shape, color, kind):
    o = d.addObject("Part::Feature", "Atom" if kind == "atom" else ("Bond" if kind == "bond" else "Cell"))
    o.Shape = shape
    o.Label = label
    o.addProperty("App::PropertyColor", "AIColor", "AI", "colour (also used by headless renders)")
    o.AIColor = tuple(color)[:3]
    vo = getattr(o, "ViewObject", None)
    if vo is not None:
        vo.ShapeColor = tuple(color)[:3]
    part.addObject(o)
    return o


def _build(d, title, kind, els, pos, bonds, scale, br, at, extra=None, lift=True):
    """One App::Part holding a sphere per atom and a stick feature per bond; pos/br in angstrom."""
    names = ["%s%d" % (e, i + 1) for i, e in enumerate(els)]
    taken = {o.Label for o in d.Objects}
    pre = "" if not taken.intersection(names) else "%s " % title
    pts = [Vector(*p) * scale for p in pos]
    part = d.addObject("App::Part", "Science")
    part.Label = title
    part.addProperty("App::PropertyString", "AIScience", "AI", "science model kind")
    part.AIScience = kind
    for i, e in enumerate(els):
        r = max(0.15, 0.5 * _rcov(e)) * scale
        _feature(d, part, pre + names[i], Part.makeSphere(r, pts[i]), CPK.get(e, (1.0, 0.08, 0.58)), "atom")
    nbr = {}
    for i, j, _o in bonds:
        nbr.setdefault(i, []).append(j)
        nbr.setdefault(j, []).append(i)
    for i, j, order in bonds:
        side = None
        for a, b in ((i, j), (j, i)):
            k = [n for n in nbr.get(a, []) if n != b]
            if k:
                side = pts[k[0]] - pts[a]
                break
        _feature(d, part, "%s%s-%s" % (pre, names[i], names[j]), _sticks(pts[i], pts[j], br * scale, order, side),
                 BOND_COLOR, "bond")
    for lbl, shape in (extra or []):
        _feature(d, part, pre + lbl, shape, CELL_COLOR, "cell")
    base = units.point(at) if at is not None else Vector()
    if lift:   # centred on the point, resting on it
        bb = FreeCAD.BoundBox()
        for o in part.Group:
            bb.add(o.Shape.BoundBox)
        base = base - Vector(bb.Center.x, bb.Center.y, bb.ZMin)
    part.Placement.Base = base
    return part, names


def _count(els):
    c = {}
    for e in els:
        c[e] = c.get(e, 0) + 1
    return c


@tool("molecule", "Ball-and-stick molecule from a common name or SMILES: RDKit 3D coordinates (ETKDG + MMFF, "
      "fixed seed), real bond lengths scaled (default 1 A = 10 mm), CPK colours, double/triple bonds as parallel "
      "sticks; one part named after the molecule, atoms C1, O2..., bonds C1-O2")
def molecule(name=None, smiles=None, scale="10mm", bond=0.1, hydrogens=True, at=None, label=None):
    Chem, AllChem, Desc = _rdkit()
    key = re.sub(r"\s+", " ", str(name or "").strip().lower())
    src = smiles or NAMES.get(key) or (str(name).strip() if name else None)
    if not src:
        raise ToolFailed("say which molecule", "name=caffeine, or smiles='CCO' for anything else")
    m = Chem.MolFromSmiles(src)
    if m is None:
        raise ToolFailed("%r is not a known name or valid SMILES" % src,
                         "known names include %s; otherwise give smiles=... (e.g. ethanol = CCO); names are not "
                         "looked up online" % ", ".join(sorted(NAMES)[:16]))
    formula = Desc.CalcMolFormula(m)
    mh = Chem.AddHs(m)
    if mh.GetNumAtoms() > 400:
        raise ToolFailed("%d atoms is too many for a ball-and-stick model" % mh.GetNumAtoms(),
                         "this tool is for small molecules (up to 400 atoms)")
    p = AllChem.ETKDGv3()
    p.randomSeed = SEED
    if AllChem.EmbedMolecule(mh, p) != 0:
        raise ToolFailed("RDKit could not make 3D coordinates for %r" % src, "check the SMILES (charges, rings)")
    if AllChem.MMFFHasAllMoleculeParams(mh):
        AllChem.MMFFOptimizeMolecule(mh, maxIters=2000)
        ff = "MMFF94"
    else:
        AllChem.UFFOptimizeMolecule(mh, maxIters=2000)
        ff = "UFF"
    Chem.Kekulize(mh, clearAromaticFlags=True)   # aromatic rings drawn as alternating single/double
    conf = mh.GetConformer()
    keep = [a.GetIdx() for a in mh.GetAtoms() if _flag(hydrogens, "hydrogens") or a.GetSymbol() != "H"]
    new = {old: n for n, old in enumerate(keep)}
    els = [mh.GetAtomWithIdx(i).GetSymbol() for i in keep]
    pos = [tuple(conf.GetAtomPosition(i)) for i in keep]
    bonds = []
    for b in mh.GetBonds():
        i, j = b.GetBeginAtomIdx(), b.GetEndAtomIdx()
        if i in new and j in new:
            bonds.append((new[i], new[j], min(3, int(round(b.GetBondTypeAsDouble())))))
    sc = units.length(scale)
    if sc <= 0:
        raise ToolFailed("scale must be positive", "e.g. scale=10mm (per angstrom)")
    title = label or (key.title() if key in NAMES else (str(name) if name and smiles else formula))
    part, _n = _build(_doc(), title, "molecule", els, pos, bonds, sc, float(bond), at)
    c = _count(els)
    order = sorted(c, key=lambda e: (e != "C", e != "H", e))
    return {"summary": "%s %s: %d atoms (%s), %d bonds, %s per angstrom, part %s (RDKit ETKDG + %s)" % (
        title, formula, len(els), ", ".join("%d %s" % (c[e], e) for e in order), len(bonds), units.fmt_len(sc),
        part.Label, ff), "part": part.Label, "formula": formula, "atoms": c, "bonds": len(bonds),
        "smiles": src, "scale_mm_per_angstrom": sc}


def _lattice(key, a=None):
    """(element list, cartesian positions in A, 3x3 cell rows in A) for one conventional cell."""
    kind, a0, c, els = CRYSTALS.get(key, (None, None, None, None))
    a = float(a) if a is not None else a0
    try:
        from ase import Atoms
        from ase.build import bulk
        from ase.geometry import cellpar_to_cell
        if kind == "graphite":
            at = Atoms("C4", scaled_positions=[(0, 0, .25), (0, 0, .75), (1/3., 2/3., .25), (2/3., 1/3., .75)],
                       cell=cellpar_to_cell([a, a, c, 90, 90, 120]), pbc=True)
        elif kind:
            at = bulk(els.replace(" ", ""), kind, a=a, cubic=True)
        else:
            sym = key[:1].upper() + key[1:]
            try:
                at = bulk(sym, cubic=True, a=a) if a else bulk(sym, cubic=True)
            except Exception:
                at = bulk(sym, a=a) if a else bulk(sym)
        return list(at.get_chemical_symbols()), [tuple(map(float, p)) for p in at.get_positions()], \
            [tuple(map(float, v)) for v in at.get_cell()]
    except ImportError:
        pass
    if not kind:
        raise ToolFailed("unknown crystal %r (ASE is not installed for other elements)" % key,
                         "one of NaCl, CsCl, diamond, Cu, Fe, graphite")
    if kind == "graphite":
        cell = [(a, 0, 0), (-a / 2, a * math.sqrt(3) / 2, 0), (0, 0, c)]
        basis = [("C", f) for f in ((0, 0, .25), (0, 0, .75), (1/3., 2/3., .25), (2/3., 1/3., .75))]
    else:
        cell = [(a, 0, 0), (0, a, 0), (0, 0, a)]
        e = els.split()
        basis = {"rocksalt": [(e[0], f) for f in FCC] + [(e[1], (x + .5, y, z)) for x, y, z in FCC],
                 "cesiumchloride": [(e[0], (0, 0, 0)), (e[1], (.5, .5, .5))],
                 "diamond": [(e[0], f) for f in FCC] + [(e[0], (x + .25, y + .25, z + .25)) for x, y, z in FCC],
                 "fcc": [(e[0], f) for f in FCC], "bcc": [(e[0], (0, 0, 0)), (e[0], (.5, .5, .5))]}[kind]
    pos = [tuple(sum((f[k] % 1.0) * cell[k][i] for k in range(3)) for i in range(3)) for _e, f in basis]
    return [e for e, _f in basis], pos, cell


@tool("crystal", "Crystal unit cell or supercell (NaCl rock salt, CsCl, diamond, fcc Cu, bcc Fe, graphite, or "
      "another element via ASE): real lattice constants (NaCl a = 5.64 A) scaled like molecule, ions as CPK "
      "spheres, nearest-neighbour sticks, cell edges; repeat=nx,ny,nz")
def crystal(name="NaCl", repeat="1,1,1", scale="10mm", complete=False, bonds=True, edges=True, at=None,
            label=None, a=None):
    raw = re.sub(r"\s+", " ", str(name).strip().lower())
    key = ALIASES.get(raw, raw.replace(" ", ""))
    if key not in CRYSTALS and not re.match(r"^[a-z]{1,2}$", key):
        raise ToolFailed("unknown crystal %r" % name, "one of NaCl, CsCl, diamond, Cu, Fe, graphite, or an element")
    try:
        n = [int(v) for v in (repeat if isinstance(repeat, (list, tuple)) else str(repeat).replace("x", ",").split(","))]
    except ValueError:
        n = []
    if len(n) == 1:
        n = n * 3
    if len(n) != 3 or min(n) < 1:
        raise ToolFailed("repeat needs three whole numbers >= 1, got %r" % (repeat,), "e.g. repeat=2,2,2")
    try:
        els0, pos0, cell = _lattice(key, a)
    except ToolFailed:
        raise
    except Exception as e:
        raise ToolFailed("ASE has no reference lattice for %r (%s)" % (name, e),
                         "one of NaCl, CsCl, diamond, Cu, Fe, graphite, or give a= for an element")
    V = [Vector(*v) for v in cell]
    els, pos = [], []
    for i in range(n[0]):
        for j in range(n[1]):
            for k in range(n[2]):
                t = V[0] * i + V[1] * j + V[2] * k
                for e, p in zip(els0, pos0):
                    els.append(e)
                    pos.append(Vector(*p) + t)
    periodic = len(els)
    if _flag(complete, "complete"):   # images on the far faces so the picture closes
        S = [V[0] * n[0], V[1] * n[1], V[2] * n[2]]
        inv = FreeCAD.Matrix(S[0].x, S[1].x, S[2].x, 0, S[0].y, S[1].y, S[2].y, 0, S[0].z, S[1].z, S[2].z, 0,
                             0, 0, 0, 1).inverse()
        for e, p in list(zip(els, pos)):
            f = inv.multVec(p)
            axes = [ax for ax in range(3) if abs(f[ax]) < 1e-6]
            for mask in range(1, 1 << len(axes)):
                q = Vector(p)
                for b, ax in enumerate(axes):
                    if mask >> b & 1:
                        q = q + S[ax]
                els.append(e)
                pos.append(q)
    if len(els) > 1500:
        raise ToolFailed("%d atoms is too many" % len(els), "use a smaller repeat")
    sticks = []
    if _flag(bonds, "bonds") and len(pos) > 1:
        dmin = min((pos[i] - pos[j]).Length for i in range(len(pos)) for j in range(i + 1, len(pos)))
        sticks = [(i, j, 1) for i in range(len(pos)) for j in range(i + 1, len(pos))
                  if (pos[i] - pos[j]).Length <= dmin * 1.05]
    sc = units.length(scale)
    if sc <= 0:
        raise ToolFailed("scale must be positive", "e.g. scale=10mm (per angstrom)")
    extra = []
    if _flag(edges, "edges"):
        S = [V[0] * n[0] * sc, V[1] * n[1] * sc, V[2] * n[2] * sc]
        r = 0.04 * sc
        cyl = []
        for ax in range(3):
            o1, o2 = [S[b] for b in range(3) if b != ax]
            for start in (Vector(), o1, o2, o1 + o2):
                cyl.append(Part.makeCylinder(r, S[ax].Length, start, Vector(S[ax]).normalize()))
        extra.append(("Cell edges", Part.makeCompound(cyl)))
    title = label or {"nacl": "NaCl", "cscl": "CsCl", "cu": "Cu fcc", "fe": "Fe bcc"}.get(key, key.title())
    part, _n = _build(_doc(), title, "crystal", els, [tuple(p) for p in pos], sticks, sc, 0.1, at, extra, lift=False)
    c = _count(els[:periodic])
    alen = V[0].Length
    return {"summary": "%s %dx%dx%d cell(s): %d atoms (%s)%s, %d nearest-neighbour sticks at %.3f A, a = %.4g A, "
                       "%s per angstrom, part %s" % (
                           title, n[0], n[1], n[2], periodic, ", ".join("%d %s" % (v, e) for e, v in sorted(c.items())),
                           " + %d face images" % (len(els) - periodic) if len(els) > periodic else "", len(sticks),
                           (pos[sticks[0][0]] - pos[sticks[0][1]]).Length if sticks else 0.0, alen,
                           units.fmt_len(sc), part.Label),
            "part": part.Label, "atoms": c, "shown": len(els), "bonds": len(sticks), "a_angstrom": alen,
            "scale_mm_per_angstrom": sc}


HANDOFF = [
    (("heart", "brain", "lung", "kidney", "liver", "skull", "skeleton", "anatomy", "organ", "bone", "muscle",
      "eye", "tooth", "body"),
     "Anatomy is organic, measured shape: use Z-Anatomy (Blender, CC BY-SA, labelled) or a medical scan mesh. "
     "FreeCAD can add a display stand, a cut-away base or a labelled sheet around the imported mesh."),
    (("orbital", "electron cloud", "vibration", "wavefunction", "electron density", "md ", "dynamics"),
     "Orbitals, densities and vibrations are computed fields: Avogadro or PyMOL (or Blender Molecular Nodes) "
     "draw them. Build the ball-and-stick here with molecule and export it for those tools."),
    (("terrain", "hill", "landform", "contour", "slope", "site levels", "topograph"),
     "Terrain needs survey levels or a public DEM (not Google Earth imagery): clip it in QGIS, export contours "
     "or points as 3D DXF, then bring them in. Never invent a hill."),
    (("protein", "dna", "enzyme", "virus", "cell membrane"),
     "Large biomolecules come from the PDB: open the entry in PyMOL, ChimeraX or Blender Molecular Nodes; "
     "this tool's ball-and-stick is for small molecules."),
    (("figurine", "sculpt", "face", "statue", "vase", "flower", "animal", "plant leaf"),
     "Free-form organic shapes are sculpted in Blender; FreeCAD can make the base, stand or a mould around it."),
]


@tool("science_handoff", "What to do for science/organic requests FreeCAD cannot compute or model accurately "
      "(anatomy, orbitals, terrain, proteins, sculpted shapes): names the right tool and the next step", mutates=False)
def science_handoff(topic):
    t = " %s " % str(topic).lower()
    hits = [msg for words, msg in HANDOFF if any(w in t for w in words)]
    if not hits:
        hits = ["Molecules: molecule name=... or smiles=...; crystals: crystal name=NaCl repeat=2,2,2. Other "
                "organic or computed shapes come from a specialist tool (Blender, QGIS, Avogadro) as a mesh/file."]
    return {"summary": " ".join(hits), "handoff": hits}
