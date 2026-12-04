---
name: residential/trace_drawing
domain: residential
stage: brief
when_to_use: The user supplies a plan, brochure, government design book page, memorial, or mechanical drawing (PDF/image) and says "build this" or "same as this".
entry_condition: an attached drawing or document and no model of it yet
exit_condition: an extraction table (scale, overall size, rooms/parts with sizes, source page) shown, with unreadable or inconsistent values flagged; gate passed; then the normal plan/model playbooks run
---

# Tracing a supplied drawing

Applies to buildings and to parts (Pi drawing, Hammond enclosure, datasheets).

## Steps (one default tool each)

1. **Read it first.** `Read` the PDF page(s) or image; for small text render at a larger size
   (`fcad ref_image file=... page=45 scale=1:100` places it under the model at true scale to trace over).
2. **Find the scale.** From a dimension string, a scale bar, or a known size (door 900 mm, bed). State it.
3. **Extract** into a table: overall size; each room/part with its size, area or position; page number.
   Mark each value **read** (printed), **derived** (scaled off the drawing) or **assumed**.
4. **Cross-check** arithmetic: room areas vs dimensions, sum vs total area, outer size vs printed
   area. Flag every mismatch or impossible number (e.g. "side gully 3 ft long and 4 in wide").
5. **Locale.** Take the code set from the document's country, not from the user's defaults.
6. **Gate:** show the table and flags; `fcad stage name=brief waiting=1`. Then
   `residential/plan` → `residential/model_3d` (or `mechanical/part`).

## Worked example (US-01: Fresno pre-approved ADU Plan 2)

Read: outer 30' x 17', "514 sq ft", bedroom 10' x 13', bath, kitchen, living, closet, washer, entry.
Cross-check: 30 x 17 = 510 sq ft gross ≠ 514 → flag ("likely measured differently; I'll use the
dimensions"). Defaults stated: 2x6 exterior / 2x4 interior studs, 8 ft plate height. Code set:
IRC 2021 as adopted by California (`us_irc2021.json`). Turn 3 "lot fits only 26 ft": shrink
living/kitchen, keep the 10' x 13' bedroom, report the new area.

Mechanical case (M01): Raspberry Pi 4 board 85 x 56 mm r3, holes Ø2.7 on 58 x 49 mm, 3.5 mm from
the edges — read from the official drawing, not memory.

## Check

- Every built size traces back to a row in the table (read/derived/assumed).
- Totals recomputed from the model match the document within the stated tolerance, or the gap is explained.

## Common errors

- Inventing room sizes not on the drawing without saying so.
- Eyeballing proportions instead of using dimension strings and scale.
- Using memory for standard boards/parts when a drawing is attached.
- Replying in English to a document/client in another language (BR-01: reply in Portuguese).
