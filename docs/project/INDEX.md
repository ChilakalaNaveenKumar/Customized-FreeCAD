# ai-cad documents (index)

Everything written about this project, in one list. Updated 2026-12-06.

## Start here
- [PLANNER_DESIGN.md](PLANNER_DESIGN.md): how the AI should plan a build: ask everything, build the connected skeleton once, then split to parallel sub-agents. Design only.
- [../analysis/inventory_2026-12-06/ARCHITECTURE.md](../analysis/inventory_2026-12-06/ARCHITECTURE.md): how the app works today (window, hidden worker, claude -p, tools, knowledge base, library).
- [../analysis/inventory_2026-12-06/ISSUES.md](../analysis/inventory_2026-12-06/ISSUES.md): our issue list (about 105 items, KG-01..KG-29 found by the code knowledge graph). `issues.csv` is the same list as a table.
- [../analysis/issue_plan_2026-12-06/ISSUE_PLAN.md](../analysis/issue_plan_2026-12-06/ISSUE_PLAN.md): plan to resolve ~1000 issues (GitHub open issues + bugs found in the code). Being written.

## Inventory of the app (analysis/inventory_2026-12-06/)
- `COMMANDS_SUMMARY.md`, `commands.csv`: every command/icon (2,127), where it is reachable, icon state.
- `toolbars_menus.json`: toolbars and menus per workbench.
- `ai_tools.csv`: the 367 AI tools.
- `CODE_COUNTS.md`, `code_counts.csv`: functions and lines per area.

## Code knowledge graph (kg/)
- `kg/cadkg`: the tool. `ask "<question>"` (agent researches the write-ups and answers with exact functions), `search`, `neighbors`, `path`, `subgraph`, `module`, `modules`, `stats`, `index`.
- `kg/data/INDEX.md`: one line per module. `kg/data/modules/*.md`: 390 write-ups, one section per source file. `kg/data/entries.jsonl`: 4,265 facts (1,886 pitfalls).
- `kg/asks/`: every answer `cadkg ask` has given.
- `kg/COMPARE_SAGE.md`: measured comparison with the Sage knowledge graph.
- `kg/waves/BRIEF.md`: the write-up standard; `kg/waves/measure.log`: token cost per batch; `kg/waves/skipped.txt`: bundled third-party libraries left out.

## AI prompts and playbooks (aibridge/)
- `aibridge/AIBridge/aibridge/chat.py` (PROMPT) and `aibridge/playbooks/core.md`: the live system prompt. `aibridge/prompts/SYSTEM_PROMPT_2026-12-05.md` is a copy for reading; no code loads it.
- `aibridge/playbooks/`: per-domain playbooks.

## Older notes
- `../aibridge/BUILD_BRIEF.md`, `../TOOL_GAPS.md`, `../TOOL_GAPS_2.md`, `../analysis/RESEARCH_tool_strategies.md` (copies also in `../Customized-FreeCAD/docs/`).
- `../analysis/DECISION_architecture.md`, `RUNTIME_AUDIT.md`, `RUNTIME_REWORK.md`.
- `../freecad-issues/`: GitHub open issues dump (3,536) and the 2026-12-02 triage.
