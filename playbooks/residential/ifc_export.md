---
name: residential/ifc_export
domain: residential
stage: deliver
when_to_use: The user, an engineer or a consultant needs IFC ("send the IFC to the structural engineer", "MEP wants our model", "just the structure", clash results came back).
entry_condition: a BIM model with storeys exists
exit_condition: IFC4 file written; parsed back with per-storey counts of each IFC class matching the model; no proxies for classed elements; linked floors present as real elements; GlobalIds stable vs the previous export
---

# Residential: IFC export

## Steps (one default tool each)

1. **Purpose.** Who receives it and what for (structure: columns/beams/slabs/core walls/stairs;
   MEP: spaces, ceilings, openings; coordination: everything). Ask for their storey names,
   elevations and origin if they have a model; match them.
2. **Pre-check.** `fcad check scope=ifc` — elements outside storeys, missing IfcType, Links,
   App::Parts and PartDesign Bodies (the exporter does not fully support them), furniture as proxies.
   Today: `fcad find kind=solid` outside storeys, `fcad inspect deep=1`, `fcad state detail=full ref=<x>`
   for IfcType.
3. **Fix the source**, not the file: set IfcType on columns/beams/slabs (Arch Structure), put strays in
   their storey, convert Part boxes that stand for building elements into BIM objects.
4. **Expand links.** Linked typical floors must come out as real elements in each IfcBuildingStorey.
   `fcad export_file path=...ifc` does this: it exports from a scratch copy whose links are made real
   (never the user's working model) and reads the file back to compare counts per storey.
5. **Subset** if asked ("just the structure"): `fcad export_file path=... refs=<structural objects>`
   — export a selection; never delete things from the model to export.
6. **Grids.** `fcad axis_grid x='6m,6m' y='6m,6m'` named A–C / 1–3 at column centres if asked;
   confirm it exports as IfcGrid or say it does not.
7. **Parse back** the file and report per storey: IfcWall, IfcSlab, IfcColumn, IfcBeam, IfcDoor,
   IfcWindow, IfcStair, IfcRailing, IfcSpace, IfcCovering counts, and proxies (should be 0 for classed things).
8. **Re-exports** keep GlobalIds stable so the consultant's clash tracking survives.

## Worked example (IE-01 turn 3: Dublin GF+4, typical floors 1–4 linked)

Pre-check: 0 elements outside storeys, columns IfcType Column on a 6 x 6 m grid, core walls set,
floors 2–4 are Links of L1. Export IFC4 with IfcProject > IfcSite > IfcBuilding > 5 IfcBuildingStorey
(elevations 0, 3.3, 6.3, 9.3, 12.3 m). Parse back: each of L1–L4 holds 16 IfcColumn, its walls and
slabs; 0 IfcBuildingElementProxy for walls/slabs. Turn 4 "columns missing on level 3": inspect the
model level 3 and the IFC level 3 separately to find whether the loss is modelling or export; fix
the source and re-export; report column counts per level.

## Check

- Parsed counts per storey equal model counts (links expanded).
- Storey names/elevations and origin match the consultant's file when one was given.
- No IfcBuildingElementProxy for walls, slabs, columns, beams, stairs, railings, roofs; chajjas or
  furniture as proxies are stated, not hidden.

## Common errors

- Linked floors exported empty; elements outside any storey.
- New GlobalIds every export.
- Fixing missing elements by editing the IFC file instead of the model.
- Saying "exported" without parsing the file back.
