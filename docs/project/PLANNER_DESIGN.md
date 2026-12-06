# AI planner design: connected plan first, then parallel sub-agents

Status: design only, nothing built. Written 2026-12-06 from the owner's direction.

## The owner's rules (in his words, condensed)

1. All relationships are already written down in the cadkg MD files. The AI should search the MD files first
   and look at code later; it should not have to rediscover how things connect.
2. `ask` must return the exact function to use, with evidence. No pre-splitting of the question by our code:
   hand the question and the MD paths to an agent and let it research. (Built: `cadkg ask`, see below.)
3. Before building, the AI must ask the user everything in detail, leaving no doubt. For "create a 3-storey
   building": what the floor plan is, the ways a floor plan can be made, which functions the floor plan needs.
   Same for a circuit board ("floor plan" = board outline + placement + nets) and a mechanical part
   ("floor plan" = skeleton/layout sketch + interfaces).
4. The connected part cannot be divided. For a building that is the floor plan and how things connect
   (levels, grid, walls, rooms, openings, stairs/lift cores, structure). It is done once, by one agent.
5. Only after the connected part exists do sub-agents make sense. Then the load is divided: each sub-agent
   focuses on one thing (one floor's interior, furniture, MEP, facade, renders, animations).
6. Several animations/builds running at the same time is the goal.

## What exists today

- `cadkg ask "<question>"` (kg/cadkg_lib/research.py): one Claude agent, read-only, given the question and the
  paths (data/INDEX.md, data/modules/*.md, data/entries.jsonl, src/). It researches the write-ups, follows the
  relationships, checks the source and answers: functions (name, arguments, call example, file:line, headless
  or not), how they connect, known bugs, evidence, what it could not confirm. Answers are saved in kg/asks/.
- `cadkg ask --quick` is the old one-shot module picker (cheap per call only when few modules exist).
- In the app: one `claude -p` per chat message drives `fcad` tools through a hidden worker FreeCAD; the window
  unpacks finished steps. One worker, one model, one document at a time (docs: analysis/inventory_2026-12-06/ARCHITECTURE.md).

## Models (owner decision 2026-12-06, later the same day)

- **Main chat: Opus (`claude-opus-5-5`). `cadkg ask` and sub-agents: Sonnet (`claude-sonnet-5-5`)** — owner,
  2026-12-06, replacing the brief "Fable everywhere" rule. Constants `MODEL` / `HELPER_MODEL` in aibridge chat.py;
  cadkg reads `CADKG_MODEL` (set by the chat) and defaults to Sonnet.
  Overrides: FreeCAD preferences `Mod/AIBridge/Model` and `Mod/AIBridge/HelperModel`, or `cadkg ask --model`.
- Earlier measurement (kg/ASK_MODEL_COMPARISON.md): Haiku, Sonnet and Opus were all correct on two questions;
  Fable has not been measured on `ask` yet.

## Ask before thinking (owner rule 2026-12-06)

- On any multi-part request the in-app AI's FIRST action is about 5 `cadkg ask` calls in parallel, before any
  planning. Purpose: take the load off one agent's thinking and hand it evidence (function, arguments, file:line).
- Wired: chat.py PROMPT (the "Ask before you think" paragraph) and ALLOWED (`cadkg ask|search|neighbors`).
- Not yet tested in the app (needs a FreeCAD restart, then measure: does it fire 5 at once, time, cost, errors).

## Prompt diet (to do, owner 2026-12-06: "we don't need anything to feed except how to use these tools")

Measured (chars/4 estimate): our system prompt is about 13,800 tokens = tool list 9,400 + playbooks/core.md 2,750
+ PROMPT 1,700; plus per message: model state (<=2,000 chars), help for 5 tools (<=2,500 chars each), 2 recipes,
1 playbook (~1,000 tokens).
- Remove: the 367-tool list (keep bare names at most, ~900 tokens), per-message tool help and recipes, the
  add-on/library descriptions in PROMPT. `cadkg ask` supplies these with evidence.
- Keep: how to use `fcad` and `cadkg`, the ask-first rule, the live model state, and the owner's working rules
  (one floor at a time, ask the user before assuming, furniture only as asked, stage gates) cut to a short list.
- Target: about 2,000-3,000 tokens. Measure the same request before and after (time, cost, tool errors).

## Proposed flow for a build request

### Stage 1: Understand (one agent, talks to the user)
- Classify the request domain: building, circuit board, mechanical part, other.
- For that domain, `cadkg ask` the "skeleton" questions and keep the answers as the brief's evidence:
  what is the connected skeleton here, which ways exist to create it, which functions each way needs,
  which known bugs sit on that path.
- Ask the user the open decisions, one floor / one topic at a time (existing rule: ask before assuming,
  region norms, furniture only as asked). Output: a written, user-approved **brief**.

### Stage 2: Skeleton (one agent, one worker, not divisible)
- Builds the connected part only. Building: site, grid, levels, external and internal walls, rooms with names,
  openings, stairs/lift cores, slabs. Board: outline, mounting, connectors, placement zones, nets. Part:
  skeleton sketch, datums, interfaces.
- Writes a **contract file** next to the model: every room/zone/interface with its id, bounds, level,
  neighbours, openings, and what is allowed inside it. This is the relationship record sub-agents obey.
- Checker runs (`analyze`); the user approves the skeleton (stage gate).

### Stage 3: Split (planner, no building)
- From the contract, cut work packages that do not overlap: by room, by floor, by discipline.
- Each package: scope (object ids / bounds it may create in), inputs it may read, tools it will need
  (from `cadkg ask`), acceptance checks, and what it must not touch.
- Packages that share an object (a wall both rooms finish) are ordered, not parallel.

### Stage 4: Parallel build (many sub-agents)
- One sub-agent per package, each with its own hidden worker FreeCAD and its own copy of the model
  (the pipeline already ships finished objects as step files; each worker writes steps for its package only).
- The window merges step files as they land; each package animates in its own region.
- A package that fails its checks is redone alone; others are unaffected.

### Stage 5: Integrate and check (one agent)
- Whole-model checks (clashes across packages, openings still cut, names unique), then the user review.

## What has to be true before Stage 4 can work (open problems)

- **Merge safety**: two workers must never create the same object name or edit the same object. Needs id
  ranges or prefixes per package and a refusal in the window when a step touches an object outside its scope.
- **Memory**: each worker is a full FreeCAD (about 1 GB idle; 4.7 GB seen on a long run). Laptop limit decides
  how many run at once; measure before choosing a number.
- **Window memory leak** (KG-12, restoreContent never frees its buffer) gets worse with more steps landing.
- **Undo/timeline**: steps from several workers interleave; the timeline needs a package tag so undo of one
  package does not roll back another.
- **Animation**: watch mode currently skips animation when 3+ steps are queued; parallel packages will always
  have many queued. Needs per-region animation instead of one global queue.
- **Add-ons that need the window** cannot run in workers (most of them; see ISSUES KG list). Packages that
  need them must run in the window, one at a time.
- **Cost**: every sub-agent is a full `claude -p` session; record `total_cost_usd` per package.

## Order to build it (when approved)

1. Fix blockers first (issue plan phase 0: memory leak, crashes, pipeline bugs).
2. Contract file + skeleton stage for buildings (no parallelism yet; proves the relationship record).
3. Package splitter + scope refusal in the window.
4. Two workers in parallel on one model; measure memory, time, merge errors.
5. Raise the number of workers only as far as measurements allow; then per-region animation.
6. Repeat the skeleton/contract definitions for circuit boards and mechanical parts.
