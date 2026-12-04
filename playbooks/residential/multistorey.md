---
name: residential/multistorey
domain: residential
stage: model
when_to_use: More than one storey, "same floor plan on all floors", G+N apartments, stilt parking, mirrored semis, lift/stair cores, edits that must reach upper floors.
entry_condition: a spec with 2+ storeys, or a model whose upper floors are hand copies
exit_condition: typical floor modelled once; other storeys hold links (or clones) at the right elevation; per-floor differences beside the link; cores aligned on every storey; check per storey passes
---

# Residential: multi-storey and repeated floors

## Steps (one default tool each)

1. **Storey table.** Name, elevation, height for every level (`fcad level`). Stilt/ground floor,
   typical floors, terrace, machine room. Floor-to-floor from the spec (e.g. 3.1 m).
2. **Typical floor once.** Build the typical floor fully (walls, openings, slabs, furniture) in one
   BuildingPart, e.g. `L1`.
3. **Repeat by link.** `fcad repeat_storey source=L1 count=2 height=3.1m`† — storeys that hold a Link
   to `L1` with only a Z offset. Today: `fcad clone refs=L1 offset=0,0,3.1m count=2`, then check each
   clone sits in its own storey with the right elevation.
4. **Per-floor differences** (ground floor parking, top-floor terrace) are added beside the link in
   that storey, never by breaking the link.
5. **Cores.** Stair and lift continuous: `fcad lift at=x,y car=1100x1400mm` makes shaft, voids
   through every slab, landing doors and machine room. Columns on a grid
   (`fcad axis_grid x='4m,4m' y='3*4m'`, `fcad column grid=3x4 spacing='4m,4m' size=230x450mm`)
   continuous through every storey; stilt columns line up with the floors above.
6. **Mirrored units** (semis, duplexes): one dwelling definition + a mirrored link
   (`fcad mirror refs=Dwelling_A plane=yz copy=true`; solids get a linked mirrored copy).
7. **Edits** to "upper floors": edit the source (`L1`) so every linked floor changes; say which.
   A change for one floor only = an override beside the link.
8. **Verify per storey.** `fcad find kind=walls,doors level=L2` counts equal L1's (links count);
   `fcad verify views=iso,front section_z=...` per storey.

## Worked example (IN-03 turn 3 + turn 5)

"Make it three storey, same floor plan for all three floors, ground open parking with columns and cars."
GF stilt at 0 m with a 4 x 4 m column grid, car bays 2.75 x 5.0 m (IN-PARKING_BAY-1), 3.0 m aisle,
cars as linked instances. L1 at 3.1 m = typical 2BHK, L2 at 6.2 m = link to L1, terrace at 9.3 m with
parapet 1.0–1.2 m, stair headroom room and lift machine room. Turn 5 "railing hits the left door,
change the upper floors, not the ground floor": edit the railing in L1 (source) → L1 and L2 change,
GF unchanged; reply names the floors.

## Check

- No hand-copied floors: `check`† duplicate-shape lint is empty (today: `fcad inspect deep=1` shows Links).
- Every storey's elevation = previous + height; no gaps or overlaps between slabs and walls.
- Lift shaft and stair at the same XY on every storey (`fcad measure` between shaft and a grid line).
- Furniture and fixtures inside the typical floor container, so linked floors show them.
- Before IFC: `residential/ifc_export` expands the links.

## Common errors

- Three hand-copied floors; edits then drift.
- Floors stacked with a wrong elevation; lift shaft offset between floors.
- Breaking a link silently to make a one-floor change.
- Furniture placed at the root or in GF only, so upper floors look empty.
