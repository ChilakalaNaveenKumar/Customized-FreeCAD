---
name: mechanical/sheet_metal
domain: sheet_metal
stage: build
when_to_use: Bent sheet parts: brackets in steel/aluminium sheet, enclosures, TV/wall brackets, laser-cut and bent parts, "make it in 3 mm steel", flat pattern/DXF requests.
entry_condition: process is sheet metal (stated or switched)
exit_condition: SheetMetal part with stated thickness, bend radius and K-factor; reliefs; flat pattern unfolds without error; DXF written when asked; hole-to-bend distances checked
---

# Mechanical: sheet metal

## Steps (one default tool each)

1. **Spec.** Material, thickness, bend radius the shop can do, K-factor; defaults stated:
   inside radius = thickness, K ≈ 0.4 (say so), mild steel or 5052 aluminium.
2. **Base.** `fcad sheet_metal action=base width=120mm depth=80mm thickness=3mm`.
3. **Flanges.** `fcad sheet_metal action=flange on=<sheet> edge=front length=40mm angle=90deg radius=3mm`.
4. **Reliefs and corners.** `fcad sheet_metal_feature action=relief on=<sheet>` /
   `action=corner_relief`.
5. **Holes and slots** on the flat faces (`fcad sheet_metal_feature action=cutout ...`, or
   `hole`): keep holes ≥ 2 x thickness + radius from a bend line (rule of thumb, state it).
6. **Unfold.** `fcad sheet_metal action=unfold on=<sheet> dxf=~/.../part_flat.dxf` — flat pattern with bend lines.
7. **Verify and deliver**: flat DXF, bend drawing (`fcad eng_drawing`), quantity.

## Worked example (M02 turn 2 + M06)

M02: printed NEMA bracket switched to 3 mm steel: one base + one 90° flange (radius 3 mm, K 0.4),
printed gussets removed (a sheet part has none; use a formed rib or a second flange instead), relief
cuts at the bend ends, 10 mm slots kept. Turn 4: M3 head Ø5.5 mm — measure from slot edge to the
inside bend line; report the gap in mm.
M06: VESA 200 x 200 (M6) TV bracket for 18 kg: plate + two vertical rails as separate sheet parts in
an `App::Part`; slots also take 100 x 100 (M4); wall plate with 4 x M8 anchors (assumption stated).
"Is 2 mm steel enough?": rough bending check with stated load and safety factor, or FEM
(`fcad fem_static`) — never a certification claim.

## Check

- Unfold succeeds; flat size = expected developed length (state K).
- Hole/slot edges clear of bend relief and bend radius; screw heads clear of the inside bend.
- Each separate piece is its own sheet body; hinge/tilt parts joined by an Assembly joint, not fused.

## Common errors

- Solid-modelled "sheet" that cannot unfold; printed features (gussets, fillets) kept on a sheet part.
- No relief → tearing at bends; holes too close to bends.
- K-factor or radius not stated.
