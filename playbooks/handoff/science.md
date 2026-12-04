---
name: handoff/science
domain: science_education
stage: all
when_to_use: Molecules, crystals, terrain/landform, anatomy and other organic shapes ("caffeine in 3D for class", "NaCl crystal", "put the house on my hill", "human heart model").
entry_condition: the request needs geometry computed by a science tool, or an organic shape
exit_condition: geometry built from the calculator's coordinates (never invented) with counts checked, or a clear hand-off with exported files and next steps
---

# Science and education hand-offs

Rule: compute outside, build inside. FreeCAD draws exact solids from coordinates it is given; it
does not compute chemistry, terrain or anatomy. Ask once: print or view/animate? audience level?

## Molecules (RDKit)

1. Source of coordinates: a supplied SDF/PDB (PubChem 3D conformer) or RDKit: SMILES → AddHs →
   EmbedMolecule → MMFF optimise → coordinates. `fcad molecule smiles=... `† (planned RDKit tool);
   today run RDKit through `fcad python` only to read coordinates, then build with tools.
2. Build: atoms as spheres (CPK colours, radius scaled), bonds as cylinders, one definition per
   element + links; scale 1 Å = 10 mm for prints (state it).
3. Check: formula and atom counts by element; bond count from the file.
4. Print: bonds ≥ 3 mm at print scale, flat base or two halves with pegs; export as one solid per piece.
5. Electron clouds, orbitals, vibrations → hand off: Avogadro/PyMOL or Blender Molecular Nodes.

**Worked example (X01 caffeine):** PubChem CID 2519, C8H10N4O2 → 24 atoms (8 C, 10 H, 4 N, 2 O),
25 bonds from the SDF; ball-and-stick at 10 mm/Å; turn 2 thick 3 mm bonds + flattened base;
turn 3 orbitals/vibration → Avogadro or Molecular Nodes, with the SDF exported.

## Crystals (ASE / CIF)
Positions from a CIF via ASE (or pymatgen); unit cell then `fcad lattice_array` of linked atoms.
NaCl: rock-salt, a = 5.64 Å; check counts per cell (4 Na + 4 Cl).

## Terrain (QGIS)
Need survey levels or a DEM. Google Earth imagery is not survey data and its terms restrict
extraction: ask for a survey or a public DEM. Path: QGIS clip DEM → contours/points → 3D DXF →
`fcad terrain_contours contours=...` or `points=...` → building pad with cut/fill volumes.
Never invent a hill.

## Organic shapes and anatomy (Blender)
Figurines, faces, flowing vases, organs → Blender (sculpt) or Z-Anatomy (CC BY-SA, labelled
anatomy). FreeCAD can make a display stand, a cut-away base or a labelled sheet. Say so plainly.

## Check
- Coordinates traceable to a file or calculator; counts match the formula/cell.
- Hand-offs name the tool, the exported file and what the user does next.

## Common errors
- Hand-placed atoms; wrong formula; a heart from boxes and spheres presented as accurate;
  faked orbitals; an invented terrain.
