---
name: electronics/pcb_fab
domain: electronics
stage: layout_fab
when_to_use: An approved netlist must become a board: outline, placement, routing, DRC, 3D board, enclosure fit, Gerbers/BOM/CPL for JLC/PCBWay; also fab-limit questions ("0.05 mm traces", "min silkscreen").
entry_condition: an approved netlist/schematic exists (netlist gate passed), or a .kicad_pcb/Eagle board is supplied
exit_condition: DRC passes against the named fab's rules (kicad-cli, or ours labelled approximate); 3D board shows substrate, mask, pads, silkscreen ref-des and pin-1 marks with real 3D bodies; fab zip written when asked
---

# Electronics: PCB layout to fabrication

KiCad is the planned backend (`kicad-cli` for DRC, Gerbers, drill, pos, BOM, STEP; Freerouting for
routing). Our own `pcb`, `pcb_route`, `drc`, `gerber_export` are **approximate**: say so in the reply
whenever they produced the result.

## Steps (one default tool each)

1. **Fab rules first.** Pick the fab + stack-up and load its limits. JLCPCB standard 1–2 layer (their
   capability page, check current): trace/space 0.10/0.10 mm at 1 oz, min drill 0.15 mm (0.2 preferred),
   via 0.15 hole / 0.25 dia, PTH annular ring 0.18 abs / 0.25 recommended, copper to edge 0.2 mm,
   silkscreen line 0.15 mm and text ≥ 1.0 mm, thicknesses 0.4–2.0 mm. Refuse settings below them and
   offer the nearest legal ones.
2. **Outline and holes** from the enclosure or the host board drawing (binder to the master sketch,
   structure rule E4): e.g. Pi HAT holes on 58 x 49 mm.
3. **Board file.** `fcad pcb ...` (today, approximate) or, better, the real KiCad board: `fcad kicad_write` (library footprints, rule-based placement).
4. **Placement rules:** connectors on edges facing their cut-outs, decaps ≤ 2 mm from power pins,
   crystal next to the MCU, switching loop tight, sensors away from heat sources, courtyards not
   overlapping, all SMD on one side when asked (cheaper assembly).
5. **Routing.** Power first and wide (`currents='VBAT=2A'`), ground pour, then signals:
   `fcad pcb_route plane=GND clearance=0.15mm` (approximate) or `fcad kicad_route` (Freerouting, then DRC).
6. **DRC.** `fcad kicad_check` (kicad-cli ERC + DRC with schematic parity); else `fcad drc` (approximate).
7. **3D board** in FreeCAD from the board file: substrate 1.6 mm, mask colour, copper pads, plated
   holes, silkscreen ref-des and pin-1 marks, real STEP bodies (KiCad packages3D) as links per package.
8. **Fit.** Enclosure/host check with `fcad clash`; stacking height from the header.
9. **Fab outputs.** `fcad kicad_fab` (Gerbers, drill, pos, BOM, STEP, fab zip) or `fcad gerber_export path=...` (approximate); 3D board: `fcad board_3d`:
   Gerber RS-274X, Excellon, BOM (Comment, Designator, Footprint, LCSC#), CPL (Designator, Mid X, Mid Y,
   Layer, Rotation), zipped.

## Worked example (E04: "half size, 0.05 mm traces, 0.1 mm holes, 1.6 thick")

Refuse 0.05 mm traces (JLC min 0.10 mm). 0.10 mm drill needs board ≤ 1.0 mm and ENIG/OSP, so it is
illegal at 1.6 mm; offer 0.10/0.10 traces and 0.2 mm/0.45 mm vias and report the smallest outline that
DRC accepts. Turn 2 "0.8 mm and ENIG": update stack-up and rules, re-route, report outline + DRC.
Turn 3: silkscreen min text 1.0 mm, line 0.15 mm; resize the failing labels.

## Check

- DRC report clean against the fab rule set named in the reply; tool named (kicad-cli or approximate).
- Every part in 3D has pads, ref-des and a pin-1 mark; none is a plain coloured box.
- Hole pattern and connector positions measured against the host drawing.

## Common errors

- Layout below fab limits; "DRC passed" with no run.
- Parts silently moved to the bottom side.
- Invented pad coordinates; flat coloured boxes as components.
- Enclosure numbers retyped instead of referencing the board outline.
