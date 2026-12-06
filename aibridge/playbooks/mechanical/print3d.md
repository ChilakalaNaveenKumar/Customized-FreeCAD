---
name: mechanical/print3d
domain: 3d_printing
stage: build
when_to_use: Anything to be 3D printed: cases, hooks, knobs, snap-fit lids, gearboxes, model kits; "export for printing", "my Ender 3", "PLA".
entry_condition: process is FDM/SLA printing (stated or chosen)
exit_condition: each printed piece is its own valid solid, meets wall/clearance/overhang rules, fits the bed, exported as separate STL/3MF in print orientation; slicing handed to a slicer
---

# Mechanical: 3D printing

## Steps (one default tool each)

1. **Printer and material.** Bed size, nozzle, material. Defaults stated: PLA, 0.4 mm nozzle,
   0.2 mm layers, Ender 3 bed 220 x 220 x 250 mm.
2. **Design rules** (state them): walls ≥ 2 mm (≥ 4–5 perimeters), overhangs ≤ 45° or bridged,
   clearance 0.2–0.3 mm for fits (0.4 for moving parts), holes printed slightly undersize or reamed,
   chamfer (not fillet) bottom edges, heat-set insert bosses OD ≈ 2 x insert OD.
3. **Split for printing.** Base and lid (or gear halves) are separate Bodies, oriented flat-side down.
4. **Features.** Snap fits: cantilever with 0.5–1 mm undercut for PLA, length ≥ 5 x thickness;
   vents as one patterned pocket, not separate objects.
5. **Check fit** against the reference part (board, motor) with `measure`/`clash`.
6. **Export.** `fcad print_export refs=Case_Base,Case_Lid format=3mf bed=220x220x250mm` — watertight,
   fits bed, rough time. One file per piece (or one 3MF with separate objects).
7. **Slicing** → PrusaSlicer/Cura/Orca. `fcad slice_print` only when the user asks for G-code
   and a slicer is installed; never hand-write G-code.

## Worked example (M01: Raspberry Pi 4 case, Ender 3, PLA)

From the official drawing: board 85 x 56 r3; holes Ø2.7 on 58 x 49 (3.5 mm in). Base + lid, each a
Body in `Pi4_Case`; M2.5 standoffs 3 mm high on the 58 x 49 pattern; walls 2 mm; 0.3 mm clearance
around the board. Turn 2: slot over the 40-pin header in the lid, 30 mm fan mount (24 mm hole spacing,
stated as assumption) over the SoC, vents as a patterned pocket. Turn 3 snap lid: cantilever lips,
0.6 mm undercut, screw bosses removed. Turn 4: per-port clearance measured (USB-C at x = 11.2,
micro-HDMI at 26.0/39.5, audio 53.5). Turn 5: two 3MF/STL files, print orientation, slicer named.

## Check

- `print_export` reports watertight + fits bed for every piece.
- Minimum wall ≥ 2 mm where measured; clearances in mm per mating feature.
- No piece needs supports unless stated; overhangs listed.

## Common errors

- Both parts fused into one STL.
- Port cut-outs from memory instead of the drawing.
- Each vent a separate object.
- Hand-written or invented G-code.
