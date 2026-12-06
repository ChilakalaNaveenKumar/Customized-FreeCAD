# Phase 0 fix brief (shared by all Phase 0 agents)

We own this FreeCAD fork ("ai-cad": FreeCAD 1.1.4 + 24 add-ons + our AIBridge + AutoCADFeel). Every bug is ours
to fix in our build; never write "wait for upstream". You FIX code now (this is not planning).

## Your rows
- The list: analysis/issue_plan_2026-12-06/issues_unified.csv, rows with selected=true and phase=0 and the
  `layer` your prompt names. Plan text and fix ideas: ISSUE_PLAN.md (same folder). Read each row's `files`.
- Understand before you edit: `cd ~/workarea/ai-cad/kg && ./cadkg search "<words>"`, `./cadkg module "<name>"`,
  `./cadkg neighbors <symbol>`, and the write-ups in kg/data/modules/*.md (every claim cites file:line).
  `./cadkg ask "<question>"` is allowed for hard cross-module questions (it costs money; use it when it saves
  real reading).
- Re-check every row in the real code first. A row that is wrong, already fixed, or not a bug: record it as
  such, do not "fix" it.

## Rules (hard)
- Only edit files in the area your prompt gives you. Another agent owns the other areas at the same time.
- Never start the FreeCAD GUI. Never touch port 47800 or the user's running FreeCAD. Never kill a process you
  did not start. No git commit, no push, no stash, no branch switch. Do not delete files; no `rm -rf`.
- Tests only this way, from ~/workarea/ai-cad/aibridge (one FreeCAD at a time; the lock makes others wait):
  `/usr/bin/lockf -t 900 .fc_test.lock sh -c 'cp .testcfg/user.cfg.seed .testcfg/user.cfg && OMP_NUM_THREADS=2 ~/workarea/ai-cad/apps/FreeCAD-dev.app/Contents/Resources/bin/freecadcmd -u .testcfg/user.cfg <script.py> > <out.txt> 2>&1'`
  Scripts and outputs go in your own scratchpad subfolder with unique names. Laptop heat: no parallel heavy jobs.
- Code style: minimal, comments at most 2 lines, no unrelated refactors, keep behaviour the same except the bug.
- Do the work yourself; do not start sub-agents.
- Report honestly: for each row say fixed+tested (how), fixed+untested (why), not-a-bug, or not-fixed (why).
  Never claim a test passed that you did not run.

## Output
- Append your results to analysis/issue_plan_2026-12-06/phase0_results/<your-area>.md (create the folder):
  a table: id | status | files changed | what changed (one line) | how verified.
- Final report (short): counts per status, anything risky, anything the owner must decide.
