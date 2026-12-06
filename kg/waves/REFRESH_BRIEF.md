# cadkg write-up refresh (2026-12-06)

First read waves/BRIEF.md: its v2 per-file standard and every rule in it apply (no sub-agents, no Sage, no
Google/Gemini, read-only toward source, never start FreeCAD GUI). This task refreshes existing write-ups whose
source files changed today (bug fixes), so the knowledge graph describes the code as it is now.

- Your modules: the list under your group name in waves/refresh_2026-12-06.json. For each, the changed / added /
  deleted files are listed in waves/stale_2026-12-06b.txt under its `[module]` line (`./cadkg stale` shows the
  current state; the graph was rebuilt at 18:11 and now has Python<->C++ binding edges: `./cadkg neighbors` and
  `./cadkg path` walk them, names are namespace-qualified).
- "MODULE REGROUPED" in the stale list: the old module name no longer exists; the new module names are listed after
  the arrow. Write the write-up(s) under the NEW names (`./cadkg module "<new name>"` lists their files), carrying
  over what is still right from the old .md, and say in your report which old files are now superseded.
- For each module: re-read every changed and added file in full, and rewrite its `#### \`file\`` section (purpose,
  key logic, dependencies, data flow, pitfalls) to match the code now; add sections for added files; remove
  sections of deleted files; fix every `[src: path:line]` citation in the sections you touch (line numbers moved).
  Leave the sections of unchanged files as they are, except citations into changed files. Update the Architecture
  Overview, diagram and "Links to other modules" only where the change affects them.
- What changed and why is recorded here (read the part for your area; treat it as a hint, the code is the truth):
  analysis/issue_plan_2026-12-06/phase0_results/*.md and analysis/review_2026-12-06/fixes_*.md (both under
  ~/workarea/ai-cad). A pitfall the write-up listed that is now fixed: move it out of Pitfalls and record it as a
  `patch_note` entry (what was wrong, what the code does now, file:line). A fix that is unbuilt/untested per those
  reports: say so in the patch_note. New pitfalls you see: add them.
- Then the pending json as in BRIEF step 4 (full entry list for the module: keep the still-true old entries from
  data/modules/<slug>.json, drop the ones the change made false, add the new ones) and `add_analysis.py --check`
  until every file is covered. Do not store (no add_analysis.py without --check, no `cadkg index`/`build`).
- Final report: modules done, sections rewritten (count), pitfalls retired, new pitfalls, anything in the code that
  contradicts the fix reports.
