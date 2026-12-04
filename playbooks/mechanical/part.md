---
name: mechanical/part
domain: mechanical
stage: build
when_to_use: One functional part: bracket, mount, knob, adapter, plate, housing half ("L bracket for a NEMA 17 on 2020 extrusion", "phone stand").
entry_condition: no body for this part yet, or the user asks for a new single part
exit_condition: one valid Body (one solid) inside a labelled App::Part, driving dimensions in Params, critical interfaces measured against the mating part's data, drawing or export delivered
---

# Mechanical: single part

## Steps (one default tool each)

1. **Spec.** What it attaches to (with its datasheet/drawing numbers), load, material, process
   (FDM print, CNC, sheet metal, cast). Defaults if unsaid: metric, ISO fasteners, PLA FDM with
   2 mm min wall, 0.2–0.3 mm clearance. Process = sheet → `mechanical/sheet_metal`; print → also `mechanical/print3d`.
2. **Mating data.** Read hole patterns, shaft and pilot sizes from the drawing or datasheet; put them
   in Params: `fcad params set="hole_sq=31mm; pilot_d=22mm; plate_t=5mm"`.
3. **Body.** `fcad body name=Bracket_Motor` (inside `App::Part` `Motor_Bracket`).
4. **Base sketch on an origin plane.** `fcad sketch plane=XY geometry='rect 0,0 42.3 42.3' constraints='...'`
   → `fcad pad sketch=<s> length=5mm`. Bind lengths to Params (`fcad params bind='Pad.Length = Params.plate_t'`).
5. **Features** in build order: pockets, holes (`fcad hole face=... diameter=3.4mm through=1`
   or `thread=M3`), slots, ribs/gussets; patterns for repeats (PartDesign pattern, one feature).
6. **Fillets/chamfers last.** `fcad fillet ref=<body> radius=1mm edges=...`.
7. **Bought parts as references.** Motor/board as a simple reference body `REF_NEMA17` from the
   datasheet, in its own Part; never fused.
8. **Verify** (checks below), then deliver: `fcad eng_drawing part=Motor_Bracket paper=A4` and/or STL/STEP.

## Worked example (M02: NEMA 17 L-bracket for 2020 extrusion)

NEMA 17 data (datasheet): face 42.3 mm, M3 holes on a 31.0 mm **square** (not diagonal), pilot
boss Ø22.0 x 2.0 mm, shaft Ø5. Motor plate 5 mm with 4 x Ø3.4 clearance holes on 31 mm and a
Ø22.5 pilot hole; extrusion leg with two M5 slots 20 mm apart for T-nuts; two gussets as one
mirrored feature. Turn 3 "motor should slide 10 mm": turn the four holes and the pilot into 10 mm
slots along the belt axis — all four, by editing the hole sketch, not adding objects.

## Check

- `fcad mass_props refs=Bracket_Motor` → one solid, sensible mass.
- `fcad measure` hole spacing = 31.0 mm on both axes; pilot ≥ 22.5 mm; clearance to the mating part.
- `fcad clash refs=Motor_Bracket,REF_NEMA17` → touching only at the mounting face.
- Labels role-based (`Plate_Motor`, `Gusset_L`), no `Pad001`.

## Common errors

- Whole assembly fused into one solid; bought motor merged into the bracket.
- Hole pattern from memory (31 mm diagonal error).
- Sketches attached to generated faces → breaks after edits; edges picked by index after a change.
- Edit by adding a new solid on top instead of changing the sketch/parameter.
