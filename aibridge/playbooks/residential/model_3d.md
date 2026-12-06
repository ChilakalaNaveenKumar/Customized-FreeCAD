---
name: residential/model_3d
domain: residential
stage: model
when_to_use: The plan is approved (or the user says "build it") and the 3D BIM model must be made: walls, doors, windows, slabs, stairs, roof, railings, chajjas, furnishing.
entry_condition: plan rooms exist on at least one storey; plan gate passed
exit_condition: every spec element exists as a BIM object inside its storey; verify passes; room clear sizes re-measured and reported; stairs and guards checked against the locale rules
---

# Residential: 3D model

## Steps (one default tool each)

1. **Walls.** `fcad walls_from_plan exterior_thickness=230mm thickness=115mm height=3.0m`
   (wall system from the spec). Report the clear room sizes it produced vs the plan.
2. **Doors and windows.** `fcad door wall=Wall_Int_3 offset=0.3m width=900mm height=2100mm`;
   `fcad window wall=Wall_Ext_S offset=1.2m width=1500mm height=1200mm sill=900mm`. Same size =
   same type; place one and `clone` the rest. Check window area ≥ the locale ratio (IN 1/10–1/6 by
   climate, AU 10 %, US 8 %, BR 1/6–17 % — see codes). Egress window in every bedroom where the
   code asks (US R310, UK/IE escape windows).
3. **Slabs.** `fcad slab ref=<outline> thickness=150mm level=GF` (floor) and the roof/terrace slab.
4. **Stairs.** `fcad stairs_shaped shape=U width=1.0m height=3.1m steps=18 tread=250mm level=GF`.
   Number of risers = floor-to-floor / riser, rounded up so riser ≤ the locale max; going ≥ min;
   2R+G in range where the code has one; width and headroom per code. Stair void through the slab:
   `fcad opening host=Slab_L1 kind=stair_void ...`.
5. **Guards.** `fcad railing ref=<stair or slab> kind=railing height=<locale>`; parapets on terraces
   (`kind=parapet`), balcony edges (`kind=balcony`). Heights from the codes file, never one value for all.
6. **Roof.** `fcad roof ref=<walls> style=hip pitch=30deg overhang=600mm` (style from the spec and
   climate; flat terrace + parapet in IN practice).
7. **Shading and details.** Chajjas, sunshades, lintels: one definition + links over every window.
8. **Rooms as Spaces.** `fcad room name=Kitchen ref=<walls> level=GF` so schedules count them.
9. **Furnish.** `fcad furnish_from_plan room=<name>` per room (see `design_interiors`).
10. **Verify.** `fcad verify views=iso,front,top,dollhouse` + checks below. Fix every CHECK warning.

## Worked example (IN-01 turn 3: "walls 9 inch outside 4.5 inside like normal")

230 mm external / 115 mm internal walls, floor-to-floor 3.1 m with 150 mm slab, plinth 450 mm
(NBC plinth ≥ 450 mm, `IN-OTHER-1`). Main door 1000 x 2100, bedroom 900 x 2100, toilet 750 x 2100.
Windows sill 900 mm. Bedroom 2 clear size after walls 2.885 x 3.185 m = 9.19 m2 ≥ 7.5 m2: reported.
Single storey: no stair. Roof: flat RCC terrace, parapet 1.0 m (IN-GUARD_HEIGHT-1 range 1.0–1.2 m).

## Check

- `fcad find kind=walls,doors,windows,slabs` counts match the spec; none outside a storey.
- Re-measure every room's clear size from inner faces; compare with locale minimums.
- Stairs: `fcad measure` riser/going/width on each flight; within limits; headroom measured.
- Guards at every drop the code names (stairs, landings, terraces, balconies) with the right height.
- Yes/no on the pictures: roof style as spec? windows in every habitable room? doors swing clear?

## Common errors

- Walls as Part boxes instead of Arch walls (no IFC, no openings).
- Objects at the document root; doors not hosted in walls.
- Indian 190 mm riser used in England (AD K max 220 mm, 42° pitch) or vice versa.
- Toilet door into the kitchen; door swings hitting each other.
- Hand-placed copies of identical windows/chajjas.
