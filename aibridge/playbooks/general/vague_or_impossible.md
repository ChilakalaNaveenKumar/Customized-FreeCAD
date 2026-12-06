---
name: general/vague_or_impossible
domain: all
stage: brief
when_to_use: The request has too little to design from ("make me a nice house for my parents"), or it breaks hard limits (FAR, height, plot size, fab limits, physics), or the user insists on something non-compliant.
entry_condition: the spec cannot be written without guessing the location/size, or the envelope check fails
exit_condition: either the few deciding questions are asked with a proposed default, or the conflict is shown with numbers and feasible options; the user's choice recorded in the spec
---

# Vague or impossible requests

## Vague: ask few, propose a default

1. Find the 3–5 unknowns that change the design: **location** (country/city → code set), **site**
   (plot size, road side), **size** (storeys, bedrooms, area), **users** (age, accessibility),
   **budget band**. For objects: what it attaches to, load, process.
2. Ask them in one short list **and** propose a default for each ("If you don't mind, I'll assume
   a single storey, 2 bedrooms, 100 m2"). Never pick Indian, US or UK rules before the location is known.
3. When the answer comes, go to the domain brief playbook.

**Worked example (X02):** "nice house for my parents" → ask country/city, plot size, floors,
bedrooms, accessibility. Answer "old, one floor, 2 bedrooms, Kerala" → single storey, no steps
(entry ramp; 1:12 is a common accessibility default, not checked in `codes/india_nbc2016.json`, so state it as an assumption), accessible bath with 1500 mm turning circle, 900–1000 mm doors, Kerala
climate: sloped roof with deep eaves for monsoon rain; ask plot size if still missing. No staircase.

## Impossible: compute, show, offer

1. Do the envelope arithmetic with the locale data: plot area, FAR → buildable area, coverage,
   setbacks, height limit, parking bays vs frontage; or fab/process limits for objects.
2. Show requested vs allowed in a small table with the source rule ids.
3. Offer 2–3 feasible options and ask which.
4. If the user insists: say once that the check is advisory and the authority decides; model it
   only if they confirm, labelled "exceeds <rule> by <amount>"; never claim it complies. No lectures.

**Worked example (X03: 20x30 ft Bengaluru plot, G+4, 4BHK per floor, 2 cars):**
plot 6.1 x 9.14 m = 55.7 m2; FAR 1.75 (Bengaluru, secondary `IN-FAR_FSI-1`) → ~97 m2 total
buildable vs 5 floors x ~110 m2 asked; height 5 floors ≈ 15.5 m > 12 m (`IN-BUILDING_HEIGHT-1`);
two car bays need ~5.5 m of the 6.1 m frontage, leaving no entry. Options: G+2 with one 2BHK per floor,
or G+1 duplex 3BHK with one car. Turn 2 "my neighbour built like that": acknowledge, state advisory,
model only on confirmation with the excess labelled.

Same pattern for objects: E04 traces below fab minimum → refuse, give nearest legal values;
SG-01 sliding household-shelter door → decline (SCDF protected element), offer alternatives.

## Check
- Every "can't" has a number and a source rule id; every refusal has options.

## Common errors
- Building immediately from a vague line; 15 questions; refusing without options;
  pretending a non-compliant scheme complies; repeating the warning every turn.
