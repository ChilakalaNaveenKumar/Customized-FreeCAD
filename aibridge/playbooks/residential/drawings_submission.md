---
name: residential/drawings_submission
domain: residential
stage: deliver
when_to_use: Plans, sections, elevations, schedules, area statement, quantity takeoff, a sanction/permit set, a 1:100 print, "how many bricks".
entry_condition: the 3D model exists with walls, openings and spaces in storeys
exit_condition: TechDraw pages for the requested sheets exist, dimensions and room tags readable, area statement numbers match measured model areas; files exported only if asked
---

# Residential: drawings and submission

## Steps (one default tool each)

1. **Which set.** Concept (plans + 1 section + elevations), sanction/permit (site plan with setbacks,
   plans, sections, elevations, area statement, schedules, title block), or working drawings
   (+ electrical, plumbing, ceiling, door/window details). Ask the authority's sheet/title needs if unknown.
2. **Architectural sheets.** `fcad drawing_set sheets=plan,elevations,section,ceiling` — plans cut
   per storey at 1.2 m, door swings, room tags, dimension chains.
3. **Sanction set.** `fcad submission_drawing` (site plan with setbacks, location plan, plans,
   elevations, section, area statement, schedules, title sheet with owner/architect/plot no.).
4. **Area statement.** `fcad area_statement fsi=<limit> coverage=<limit> setbacks='front:..,rear:..,side:..'`:
   built-up and carpet per level, FAR, coverage, setbacks vs plot — values from `codes/<locale>.json`.
5. **Schedules.** `fcad schedule kind=door`, `kind=window`, `kind=room`.
6. **Quantities** if asked. `fcad takeoff brick=230x110x75mm mortar=10mm` → concrete, brick count,
   plaster, flooring; state brick size and wastage.
7. **Readability.** `fcad look view=top target=<page> size=1600x1000`; fix overlapping text before replying.
8. **Files** only when asked: `fcad export_file path=~/.../plans.pdf page=<page>`; DWG needs the ODA converter.

## Worked example (IN-02 turn 4: "how many bricks and roof tiles approx?")

Model: PAHAL CG-A-01 rural house, 230 mm rat-trap bond walls. `takeoff` gives wall volume; rat-trap
bond uses ~25 % fewer bricks than solid English bond (state it as an assumption, brick 230x110x75 mm,
5 % wastage). Roof tiles from the measured roof area (`fcad measure refs=Roof`) ÷ tile cover. Compare
with the book's own estimate (about 5,100 tiles, 70 m2) and explain any difference.

## Check

- Area statement totals = sum of measured spaces; FAR/coverage pass/fail shown with the limit and source.
- Every storey has a plan sheet; schedules count = model counts (`fcad find kind=doors`).
- Dimensions on sheets match `measure` for 2–3 sampled rooms.
- Pages readable at the printed scale; 1:1 sheets say "print at 100 %".

## Common errors

- Area statement from the brief instead of the model.
- Missing plans for linked floors (plans cut per storey need correct storey containment).
- A number with no method ("about 20,000 bricks").
- Claiming legal compliance: the set is advisory until the authority approves it.
