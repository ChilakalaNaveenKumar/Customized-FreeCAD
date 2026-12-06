---
name: residential/design_interiors
domain: interiors
stage: design
when_to_use: Furnishing rooms, a furniture plan, finishes/palette, a modular kitchen or wardrobe, "will a queen bed fit", accessibility layouts, renovation of an existing flat.
entry_condition: rooms exist (plan rooms or Arch Spaces) on a storey
exit_condition: furniture plan per room with walkways and door swings clear, measured; interiors gate passed; then 3D items built from the plan inside their storey
---

# Residential: design and interiors (interiors gate)

## Steps (one default tool each)

0. **Room by room, asked.** Bring the room into view (`fcad focus_area at=x,y width=6m`, and `fcad look room=<room>` for your own check), ask
   what the client wants in it, and place only what was asked. Fill rooms on your own only when the client
   says to use your creativity. Real people, plants and decor: `fcad asset_find` + `fcad asset_place`.
1. **Brief per room**: users (elderly, walker, kids), budget band, finish (laminate/veneer/PU),
   existing items. For a renovation, model the existing condition first and mark protected or
   structural elements (structure rule B12).
2. **Palette and finishes.** `fcad palette` then `fcad finish room=Living floor=... walls=...`.
3. **Furniture plan** (2D first). `fcad furniture kind=bed size=queen room=Master against=Wall_S plan_only=1`,
   one call per piece; kitchens `fcad modular_kitchen layout=L sides=south,east`; Indian items
   `fcad interior_item kind=pooja_unit`. Standard sizes: queen bed 1524 x 2032 mm (60 x 80 in),
   kitchen counter 600 deep x 850–900 high, wardrobe 560–600 deep.
4. **Clearances.** Walkways ≥ 900 mm (36 in); 1500 mm (60 in) turning circle for wheelchairs/walkers
   where asked; door swings and drawer pulls clear; bed side access ≥ 600 mm.
   Measure: `fcad measure refs=Bed_Master,Wardrobe_Master` (gap).
5. **Look.** `fcad verify views=top`; questions: every room furnished as spec? paths clear?
6. **Gate:** table per room (items, sizes, smallest clearance); `fcad stage name=design waiting=1`.
7. **Build 3D.** `fcad furnish_from_plan room=<name>` one room at a time; items land in the room's
   storey; repeated items (dining chairs, identical beds on typical floors) are links.

## Worked example (US-02, ADU for a mother using a walker)

Queen bed 60 x 80 in against the bedroom's long wall; walkway on the bath side 42 in (walker ~24–26 in
wide + hands); 60 in turning circle in the living area; dining for 2 (30 in round table); recliner moved
off the bath path, path re-measured 38 in ≥ 36 in. Bath: curbless shower, blocking for grab bars noted.

## Check

- `measure` gives every walkway ≥ the stated clearance from inner wall faces, not the brief.
- No furniture at the document root or in the wrong storey (`fcad find kind=furniture level=L1`).
- `clash` shows no furniture-wall or furniture-door overlaps.

## Common errors

- One box standing for a sofa/wardrobe (use the families; they build named sub-parts).
- Furniture left outside the typical-floor container, so upper floors are empty.
- Drilling/attaching into protected elements (Singapore household shelter: only removable fixings,
  internal face ≤ 50 mm deep — `codes/singapore.json`, protected_element rules).
- Yes/no answers to "does it fit?" without numbers.
