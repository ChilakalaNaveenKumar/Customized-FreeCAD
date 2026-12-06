---
name: residential/plan
domain: residential
stage: plan
when_to_use: The brief is approved and the 2D zoned floor plan per storey must be drawn for approval; or the user asks to rearrange rooms before 3D exists.
entry_condition: spec exists (brief gate passed); storeys may exist; no Arch walls yet
exit_condition: plan rooms on every storey with labelled sizes and areas, no gaps/overlaps, setbacks and minimum sizes checked; plan gate passed
---

# Residential: 2D plan (gate 2)

## Steps (one default tool each)

0. **One floor at a time.** Ask where the client wants to start; draw that storey's plan, get it approved,
   then the next. Show each floor on its own: `fcad isolate_view refs=<storey>` in the view and
   `fcad drawing_set sheets=plan` (one sheet per storey, side by side) — never floors stacked over each other.
1. **Storeys.** `fcad level name=GF elevation=0m height=3.1m` per storey (plinth stated separately).
   For repeated floors, plan only the typical floor once (see `residential/multistorey`).
2. **Plot and buildable area.** `fcad terrain width=9.14m depth=12.19m` (plot) and the setback
   line as a plan room or outline; buildable = plot minus setbacks.
3. **Zoning.** Place rooms by function and orientation: entry from the road, parking at the road
   side, wet rooms stacked/grouped (shared plumbing walls), bedrooms private, stair near the entry;
   locale or client rules (Vastu: kitchen SE, pooja NE, master SW; majlis with its own entry; etc.).
4. **Rooms.** `fcad plan_room name=Kitchen corner=6.0m,0.7m width=3.0m depth=2.7m level=GF`,
   one per room, sizes from the spec (clear/inner sizes; wall thickness is added later).
5. **Circulation.** Passage ≥ 900 mm (≥ 36 in US); no room reached only through a bath or a
   bedroom (except attached baths); toilet doors not opening into the kitchen/dining (IN practice).
6. **Measure.** `fcad plan_summary` → areas, total, footprint, gaps/overlaps.
7. **Code check.** `fcad bylaw_check rules_file=aibridge/playbooks/codes/<locale>.json` (today the
   tool defaults to NBC 2016; pass setbacks/fsi/coverage explicitly for other locales), plus
   `fcad area_statement fsi=1.75 setbacks='front:0.9m,rear:0.7m,side:0.7m'` where FAR applies.
8. **Look.** `fcad verify views=top` and answer: every room labelled? kitchen/pooja/master where
   the spec says? parking bay fits with door swing? no overlaps?
9. **Gate:** show a room table (name, size in both units, area, minimum, pass) and the picture;
   `fcad stage name=plan waiting=1`; one question. 30 s silence = approved.

## Worked example (IN-01 turn 2, Bengaluru 30x40 east)

Buildable after setbacks: (9.14 − 0.70) x (12.19 − 0.90 − 0.70) = 8.44 x 10.59 m. Parking 3.0 x 5.5 m
at the east front; living 3.6 x 4.2 m behind it; kitchen 2.7 x 3.0 m in the SE; pooja 1.2 x 1.5 m NE;
master 3.3 x 3.6 m SW with attached toilet 1.5 x 2.4 m; bedroom 2 3.0 x 3.3 m NW; common toilet
1.2 x 2.1 m off the dining. `plan_summary`: no overlaps; bedroom 2 = 9.9 m2 ≥ 7.5 m2 (IN-ROOM_MIN_AREA-2).
Then stop for approval before 3D.

## Check

- `plan_summary` reports no gaps/overlaps and every spec room exists with the right count.
- Each room ≥ its locale minimum area and width; ceiling/room heights noted for later.
- Rooms lie inside the setback line; parking bay ≥ the locale bay size, stated.

## Common errors

- Kitchen or bedroom placed against stated orientation wishes.
- Outer wall faces used for room size; room sizes in plan include wall thickness.
- Setbacks ignored, or one locale's setbacks used for another city.
- Going to 3D without the plan gate.
