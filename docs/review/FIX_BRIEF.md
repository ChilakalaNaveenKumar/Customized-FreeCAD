# Fix brief: review findings (2026-12-06)

Eight independent reviewers read our uncommitted work; their findings are in this folder (one .md per slice).
The owner said: fix them. You fix the MAJOR findings your prompt assigns, in the files your prompt gives you.

## How to work each finding
1. Read the finding in the review file, then the real code. If the finding is wrong, record "not a bug" with the
   evidence; do not change code for it.
2. Reproduce it first where a headless run can: write a test that FAILS on the current code for the reason the
   finding states. Keep that failing output.
3. Fix it with the smallest change that makes it right (not a workaround that hides it).
4. The test now passes; also run the existing tests that touch the same file and confirm they still pass.
5. If a MINOR finding sits in the same function you are already editing and is a one-line fix, fix it too. Leave
   the other MINOR/NIT items alone and do not refactor.

## Rules (hard)
- Only edit the files your prompt lists. Other agents are editing the other files right now. If your fix needs a
  change in a file you do not own, do NOT make it: write exactly what is needed (file, function, the change) in
  your results file under "Needs another owner" and say so in your final report.
- Never start the FreeCAD GUI. Never touch port 47800 or the user's running FreeCAD. Never kill a process you did
  not start. No git commit, push, stash or branch switch. Do not delete files; no `rm -rf`. No sub-agents.
- Tests only this way, from ~/workarea/ai-cad/aibridge (one FreeCAD at a time; the lock makes others wait):
  `/usr/bin/lockf -t 900 .fc_test.lock sh -c 'cp .testcfg/user.cfg.seed .testcfg/user.cfg && OMP_NUM_THREADS=2 ~/workarea/ai-cad/apps/FreeCAD-dev.app/Contents/Resources/bin/freecadcmd -u .testcfg/user.cfg <script.py> > <out.txt> 2>&1'`
  Scratch scripts and outputs go in your own scratchpad subfolder with a unique name. No parallel heavy jobs.
- New tests go in aibridge/tests/ as `test_rv_<area>_*.py`, use tests/_harness.py like the other tests (read one
  `test_p0_*.py` for the pattern), import the code relative to the test file (no hard-coded ~/ paths), and every
  check must be able to fail.
- Code style: comments at most 2 lines and only where the reason is not obvious; no dead code, no debug prints,
  no bare `except:`; errors in the tool's usual shape (ToolFailed / {"ok": False, "error", "hint"}).
- Keep a copy of each file before your first edit in analysis/review_2026-12-06/orig/<area>/ (same relative path).
- Report honestly. For each finding: fixed+tested (test name, it failed before and passes now), fixed+untested
  (why it cannot run headless), not a bug (evidence), not fixed (why). Never claim a run you did not do.

## Output
analysis/review_2026-12-06/fixes_<area>.md: a table `finding | status | files changed | what changed (one line) |
test that failed before and passes now`, then "Needs another owner", then "Owner decisions".
Final message: counts per status, anything risky, anything needing another owner or the owner's decision.
