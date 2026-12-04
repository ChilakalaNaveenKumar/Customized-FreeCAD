---
name: mechanical/assembly
domain: mechanical
stage: build
when_to_use: Several parts that fit or move together: gearbox, enclosure with lid, pivot bracket, robot joint, drill layout in a bought box; "does it mesh", "animate it", "BOM".
entry_condition: spec names two or more parts, or a part must be combined with bought parts
exit_condition: each part is its own Body in its own Part; standard parts are linked definitions; joints set where motion is asked; interference check clean except intended contacts; BOM produced
---

# Mechanical: assembly

## Steps (one default tool each)

1. **Part graph.** List parts (made / bought), counts, mates (fixed, revolute, slider, gear), and
   the master parameters (centre distance, module, hole pattern). Repeats = one definition + links.
2. **Master layout.** Params for shared numbers; a master sketch on origin planes if parts must align.
3. **Parts.** Each via `mechanical/part` (or a family: `fcad gear type=spur module=1 teeth=22`,
   `fcad gear_pair`, `fcad fastener kind=screw size=M3 length=10mm into=<part>`).
4. **Bought parts.** Reference bodies from drawings (`REF_Hammond_1590B`), Fasteners add-on screws;
   `fcad part_info ref=... vendor=... part_number=...`.
5. **Assemble.** `fcad assembly_joint action=create parts=Housing,Ring` (grounds the first), then
   `action=joint joint=revolute part1=... part2=...`, `action=solve`.
6. **Interference.** `fcad clash refs=all` and targeted `fcad measure refs=A,B` for clearances.
7. **Motion** only if asked: joints + solver; video/animation → Blender (`handoff/visualisation`);
   say which you did.
8. **Deliver.** `fcad bill_of_materials` / Assembly BOM, `fcad explode`, `fcad eng_drawing`.

## Worked example (M03: ~4:1 planetary gearbox on NEMA 17, 4 planets, printed)

Ratio (ring fixed, sun in, carrier out) = 1 + R/S. Constraints: R = S + 2P; (S + R)/4 integer for
4 equal planets. S = 22, P = 26, R = 74 → ratio 1 + 74/22 = 4.36; (22 + 74)/4 = 24 ✓. Module 1:
centre distance m(S + P)/2 = 24 mm. Sun on the 5 mm shaft (D-flat), planets on pins or MR128
bearings, output bearing 6709, housing bolts to the 31 mm NEMA pattern. Planets = one gear
definition + 3 links. Turn 2 herringbone: switch gear type, keep tooth counts, note the ring must be
split to assemble. Turn 3 "does it mesh?": report centre distances and clash at 3 rotation angles.

## Check

- Ratio and assembly condition computed and shown.
- `clash` empty except designed contacts; clearances reported in mm.
- Every Body one solid; no part fused with another; planets/fasteners are links.

## Common errors

- Whole assembly one solid; gears modelled as cylinders.
- Breaking the ratio when changing gear type.
- Claiming an animation or a mesh check that was not run.
- Bought enclosure or motor redesigned instead of referenced from its drawing.
