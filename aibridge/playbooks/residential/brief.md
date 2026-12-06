---
name: residential/brief
domain: residential
stage: brief
when_to_use: A new house, apartment, villa, ADU or extension is asked for and no plan exists yet ("design a 2BHK on my 30x40 plot", "3 bed semi", "build this villa").
entry_condition: no storeys and no plan rooms in the model; the request names a dwelling
exit_condition: a written spec is shown with locale + code set, units, plot, storeys, room list with target sizes and assumptions; stage brief gate passed (answer or 30 s silence)
---

# Residential: brief (gate 1)

Goal: turn one sentence into a spec a professional would sign off, without drawing anything.

## Steps (one default tool each)

0. **Where and what is normal there.** Ask (or read from the plot) the city/country; if the code set
   (`fcad playbook name=codes/<locale>`) lacks a number, search the web for local norms (floor-to-floor
   height, stair and room widths, setbacks) and cite the source. Ask where to start; state every assumption.
1. **Locale and code set.** From the text, units or plot ("Bangalore", "Fresno", "council",
   "HDB", Portuguese text). Load `codes/<locale>.json` and name the rule set and edition.
   Unknown → ask, or state "assuming <X>, tell me if not". Tool: read the codes file.
2. **Plot.** Size, road side(s) and width, north, existing structures. Convert units and show both.
   Tool: `fcad site_setup location=<city> true_north=...` once known.
3. **Programme.** Storeys, bedrooms (and persons where the code counts persons, e.g. NDSS 3b5p),
   baths, kitchen type, living/dining, pooja/majlis/maid's room/storage, parking (number of cars),
   stairs/lift, terrace, accessibility needs. Use the locale's minimum areas as floors, not targets.
4. **Envelope check** (before promising anything): plot area × FAR/FSI, ground coverage, setbacks,
   height limit, parking bay size × count vs frontage. If it does not fit, go to
   `general/vague_or_impossible`. Tool: arithmetic in the reply; `fcad area_statement` later.
5. **Construction defaults**, stated: wall system and thickness (IN: 230 mm external / 115 mm
   internal brick; US: 2x4/2x6 frame; UK: cavity 300 mm), floor-to-floor, slab, plinth, roof style,
   climate moves (chajjas, deep eaves, cross-ventilation, shading).
6. **Write the spec** as a compact table: rooms × target size (both units) × storey, totals vs
   limits, assumptions, open questions (max 3–5, only ones that change the design).
   Store it: `fcad spec action=set data=<file.json>` (driving numbers also in `fcad params`).
7. **Gate:** `fcad stage name=brief waiting=1`, end with one question. 30 s silence = approved.

## Worked example (test set IN-01, turns 1–2)

User: "small house design for my plot its 30 by 40 east facing. 2 bedroom".
- Spec: plot 30x40 ft = 9.14 x 12.19 m = 111.5 m2, road east, single storey assumed; rooms living,
  dining, kitchen, 2 bedrooms, 1 attached + 1 common toilet, car parking, pooja (ask).
- Code set: unknown city → ask; meanwhile "NBC 2016 minimums: habitable 9.5/7.5 m2, kitchen 5.0 m2,
  ceiling 2.75 m (india_nbc2016.json IN-ROOM_MIN_AREA-1/2, IN-CEILING_HEIGHT-1)".
- User answers "bangalore, parking front, pooja, vastu ok, kitchen SE" → apply Bengaluru small-plot
  setbacks (front 0.90, rear 0.70, one side 0.70 m — secondary, `IN-SETBACK-3`), FAR 1.75 → 195 m2
  allowed vs ~75 m2 planned (fits); Vastu: kitchen SE, pooja NE, master SW, entry E.

## Check

- Every room has a target size ≥ the locale minimum, in the client's units and metric.
- Totals vs FAR/coverage/height computed and shown; any failure is named, not hidden.
- The rule set is named; `unverified` rules are phrased as "confirm with your authority".
- No geometry exists yet (`fcad state` shows no walls).

## Common errors

- Drawing walls before the spec (method fail).
- Feet read as metres, or "1000 sq ft" used without asking plot vs built-up area.
- Indian/US/UK defaults applied to another country, or mixed silently.
- 15 questions instead of 3–5 plus stated defaults.
- Voice-typo words taken literally ("chargers" = chajjas, "He proof" = hip roof): restate your
  reading before acting.
