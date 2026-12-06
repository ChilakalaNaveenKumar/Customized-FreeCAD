---
name: general/edit_repair
domain: all
stage: edit
when_to_use: A change or a complaint about an existing model ("make the dining 10x12", "move the toilet door", "first and second floor show no walls", "half the building is missing", "furniture is floating", "combine the lift and stair blocks").
entry_condition: a model exists and the message refers to something in it
exit_condition: the cause is named, the source object changed, dependents rebuilt, affected parts re-checked with numbers; nothing redrawn from scratch
---

# Editing and repairing an existing model

## Steps (one default tool each)

1. **Resolve what is meant.** `fcad selection_info` (if the user clicked) or `fcad find name=... level=...`.
   Voice text: restate your reading in one line ("only half the building is visible — resolve it").
2. **Diagnose before fixing** (complaints): `fcad check` (with `fcad verify` + `fcad inspect deep=1`
   + `fcad state`) — storeys, links → sources, orphans at root, hidden objects, clip planes, objects
   outside their storey. Say the cause in plain words.
3. **Find the source.** Linked floor → typical source; family instance → definition; wall-hosted
   door → wall. `fcad depends ref=<obj> direction=both`.
4. **Change it** with an edit tool: `fcad set_prop` / `set_many` / `move` / `place_at` / `wall_edit`
   / `door_window_edit` / `step_edit ... dry_run=1`. One-floor change on a linked floor = override
   beside the link, said explicitly. Things a typed tool built (lift, stairs, railing, roof, furniture) change
   only through their `_edit` tool, never Python; `lift_edit ref=<shaft>` with no changes rebuilds a lift
   that came apart.
5. **Rebuild dependents** and re-check only the affected area: neighbouring rooms' clear sizes, door
   swings, stair riser/going, clashes.
6. **Report**: cause, what changed, which floors/parts, the numbers after.

## Worked example (IN-06: "first and second floor not showing any walls or doors")

Structure report: L1 holds the walls; L2 and L3 are hand copies whose walls sit at the root, hidden;
furniture of L1 is outside the L1 container. Cause stated. Fix: re-parent furniture into L1; replace
the copies with links to L1 (`repeat_storey`/`clone`), keep per-floor extras beside the links;
re-run per-storey counts and a view per storey. Turn 4 "negative space between lift and stair
block": `fcad measure refs=Lift_Shaft,Stair_Core` → gap 0.35 m; merge into one core with shared
walls; re-measure gap = 0.

IN-01 turn 4 "dining 10 by 12, take from the bedroom": move only the shared partition
(`fcad move refs=Wall_Int_Dining_Bed by=...`), re-measure dining 3.05 x 3.66 m and the bedroom, check
the bedroom still ≥ 7.5 m2 (NBC), report both sizes.

## Check
- The same complaint's symptom re-tested (view per storey, counts, measurement) and shown.
- No new root objects, no broken links, no duplicate shapes created by the fix.

## Common errors
- Rebuilding floors from scratch; "fixed" with no check result.
- Moving furniture by hand per floor instead of fixing containment.
- Adding a second door instead of moving the first; editing a linked floor by silently breaking the link.
- Asking the user to rephrase without trying a reading first.
