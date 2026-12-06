# Playbooks: what the AI knows about how to design

Phase 3a of `analysis/DECISION_architecture.md` (§5 prompt architecture, amendment 2026-12-04).
Written 2026-12-04. Nothing here is wired into the bridge yet: `chat.py` still sends the old single
PROMPT. FreeCAD was not run. Tools marked † in the playbooks are planned, not built; each one names
the tool to use today.

## Layout

```
core.md                 always loaded, cached (layer 1)
structure_rules.md      grouping/containment rules, numbered, with TOOL / CHECK / AI enforcement
residential/            brief, plan, design_interiors, model_3d, multistorey,
                        drawings_submission, ifc_export, trace_drawing
mechanical/             part, assembly, sheet_metal, print3d, furniture
electronics/            schematic (requirements → netlist, gate), pcb_fab (layout → fab zip)
handoff/                science (RDKit, ASE, QGIS, Blender/Z-Anatomy), visualisation (markers → Blender)
general/                edit_repair, vague_or_impossible
codes/                  per-locale building rules as JSON + _schema.json
```

Every playbook has frontmatter `name, domain, stage, when_to_use, entry_condition, exit_condition`,
then: steps with one default tool each, one worked example from the test set
(`analysis/testset/scenarios.json`), a check step, and common errors.

## How a playbook is chosen (per message)

1. **Model state first (router).** Domain from the text plus the objects that exist; stage from
   state: no storeys and a dwelling named → `residential/brief`; storeys and plan rooms but no walls →
   `residential/plan` or `model_3d`; 2+ storeys or hand-copied floors → `multistorey`; a supplied
   PDF/image → `trace_drawing`; an existing model + a reference to it → `general/edit_repair`;
   a schematic with no board → `electronics/pcb_fab`. The `entry_condition` lines are written so they
   can become `check` queries (DECISION §3.1 `playbook` table).
2. **Text search second.** FTS5 (porter + trigram, synonyms incl. voice confusions) scores the message
   against each playbook's `name`, `when_to_use` and body (DECISION §4).
3. **Push or not.** Router and search agree, or one wins clearly → push that playbook once into the
   message (and again only when it changes). Unsure → push nothing; the index at the end of `core.md`
   lets the model call `fcad playbook <name>`†.
4. Every choice is logged for the eval (`eval_query.gold_playbook`, top-1 accuracy).

Codes are not pushed whole. The brief/plan playbooks load the one locale file; `bylaw_check` should
read it through `rules_file=` (today the tool only knows NBC 2016 by default and limits passed as args).

## Sizes

Token figures are **estimates** (bytes ÷ 4; no tokenizer was run). Measure with the real tokenizer
before quoting them.

| File | Bytes | ~Tokens | Budget |
|---|---|---|---|
| core.md | 11,418 | ~2.9k | ≤ 6k |
| structure_rules.md | 7,786 | ~1.9k | pulled, not pushed |
| residential/brief.md | 3,831 | ~0.96k | ~1.5k, max 5k |
| residential/plan.md | 3,298 | ~0.82k | |
| residential/design_interiors.md | 2,971 | ~0.74k | |
| residential/model_3d.md | 3,671 | ~0.92k | |
| residential/multistorey.md | 3,486 | ~0.87k | |
| residential/drawings_submission.md | 2,987 | ~0.75k | |
| residential/ifc_export.md | 3,386 | ~0.85k | |
| residential/trace_drawing.md | ~2,800 | ~0.70k | |
| mechanical/part.md | 3,053 | ~0.76k | |
| mechanical/assembly.md | 2,840 | ~0.71k | |
| mechanical/sheet_metal.md | 2,611 | ~0.65k | |
| mechanical/print3d.md | 2,668 | ~0.67k | |
| mechanical/furniture.md | 2,517 | ~0.63k | |
| electronics/schematic.md | 3,287 | ~0.82k | |
| electronics/pcb_fab.md | 3,679 | ~0.92k | |
| handoff/science.md | 2,812 | ~0.70k | |
| handoff/visualisation.md | 2,678 | ~0.67k | |
| general/edit_repair.md | 3,044 | ~0.76k | |
| general/vague_or_impossible.md | ~3,300 | ~0.82k | |
| codes/*.json (10 locales) | 22–32k each | ~3.3k–8k each | data, read by tools; never pushed whole |

## Codes (per-locale rule data)

Schema: `codes/_schema.json`. Each rule: id, topic, op, value, unit, applies_to, conditions,
source {title, edition, clause, url}, confidence, evidence, notes.
Confidence: `verified_primary` = number read this session in the official text; `secondary` = official
handout or reputable summary; `unverified` = keep only as a prompt to ask. Checked 2026-12-04.

| File | Rules | verified_primary | secondary | unverified | Main editions |
|---|---|---|---|---|---|
| india_nbc2016.json | 34 | 29 | 3 | 2 | NBC 2016 Part 3/4 (+ SP 7:2026 where it changed), Model Building Bye-Laws 2016, Bengaluru (secondary) |
| us_irc2021.json | 26 | 4 | 21 | 1 | IRC 2021 via WA/PA adopted text and city handouts; CA ADU statute (secondary) |
| uk_approved_docs.json | 26 | 24 | 0 | 2 | AD K 2013, AD B Vol 1 2019 (+amendments to 2026), AD M Vol 1 2015/16, AD F Vol 1 2021, NDSS 2015/16 |
| ireland.json | 23 | 21 | 1 | 1 | TGD K 2014, TGD B Vol 2 2017, TGD M 2022, TGD F 2019, apartment standards 2015 + 2023 (2025/2026 secondary) |
| eu_generic.json | 14 | 2 | 11 | 1 | no EU-wide room/stair code; France décret 2002-120 (primary), DIN 18065, CTE DB-SUA, EN 17210, EPBD |
| singapore.json | 29 | 27 | 2 | 0 | BCA Approved Document v7.08 (Oct 2025), URA envelope control, SCDF household shelter (2024), HDB |
| uae_dubai.json | 26 | 2 | 23 | 1 | Dubai Building Code 2021 (read via a full-text mirror → secondary), DM Admin Resolution 227/2022 |
| saudi_sbc.json | 26 | 24 | 1 | 1 | MOMAH Residential Buildings Requirements 2024 (Arabic official PDF); SBC 1101 text not readable |
| australia_ncc.json | 31 | 26 | 3 | 2 | NCC 2022 Housing Provisions Parts 10.3, 10.5, 10.6, 11.2, 11.3; NSW pattern book (conflicting) |
| brazil.json | 26 | 23 | 2 | 1 | Portaria MCID 725/2023 (Annex III), NBR 9050:2015/Em1:2020, SP Lei 16.642/2017, PR NPT 011 |
| **Total** | **261** | **182** | **67** | **12** | |

## What is still missing

Tools the playbooks rely on (†): `spec`, `build`, `check` (structure + spec-vs-model + IFC
pre-check), `deliver`, capability `find "<intent>"`, `describe`, `playbook`, `repeat_storey`,
`export_file expand_links=1`, the `fcad` Python module, a KiCad footprint/STEP resolver and
`kicad-cli` wrappers, an RDKit molecule tool, Blender asset markers; `bylaw_check rules_file=` support
for this JSON schema.

Content gaps:
- Playbooks not yet written: structural/MEP (column-beam scheme with engineer caveat), landscape/site,
  CAM/CNC toolpaths, FEM check, drones, physics apparatus, commercial buildings (IFC-02 office is
  covered only through `ifc_export`), renovation of existing buildings as its own stage.
- Worked examples are from the test set, not from replayed successful sessions; DECISION §5.2 wants
  real session examples. Replace them after Phase 0/3 replays.
- Locales: only 10 files. No Canada, Germany/France/Spain as full files, Japan, China, Kenya/Nigeria,
  Mexico, Abu Dhabi. City-level bylaws exist only for Bengaluru (secondary), Singapore (URA), Riyadh/KSA
  (national MOMAH), California ADU (secondary), São Paulo/Paraná (scoped).
- Several codes are only secondary: IRC (ICC viewer blocked), Dubai Building Code (DM PDF unreachable),
  Irish 2025/2026 apartment standards, Dubai Part K villas, SBC stair/ceiling values, NBR 15575.
- Token counts are estimates; no eval of playbook choice yet.
