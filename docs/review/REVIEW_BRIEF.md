# Independent code review brief (2026-12-06)

You are an independent reviewer. You did not write this code and you have no history with it. Review the slice
your prompt names; other reviewers have the other slices. Be skeptical: the authors' own reports say "fixed and
tested" and you are here to check whether that is true in the real code.

## Project
"ai-cad" = our fork of FreeCAD 1.1.4 + 24 add-ons + our AIBridge (an in-app AI: `claude -p` drives `fcad` tools
through a hidden worker FreeCAD; the window unpacks finished steps) + AutoCADFeel. We own the whole fork.
- Our code: ~/workarea/ai-cad/aibridge (git repo, last commit b48c359; everything since is uncommitted).
  - Uncommitted changes to tracked files: analysis/review_2026-12-06/aibridge_modified.diff (4,137 lines).
  - New untracked files: analysis/review_2026-12-06/aibridge_new_files.txt (review the files themselves).
- FreeCAD Python fixes: Customized-FreeCAD/freecad-patches/0005-phase0-python-fixes.patch; the patched files are
  live in apps/FreeCAD-dev.app/Contents/Resources/Mod; originals in analysis/issue_plan_2026-12-06/phase0_results/py_orig.
- FreeCAD C++ fixes (never compiled): Customized-FreeCAD/freecad-patches/0006-phase0-cpp-fixes-UNBUILT.patch; edited
  source in cpp/FreeCAD/src; originals in phase0_results/cpp_orig.
- Add-on fixes: Customized-FreeCAD/addon-patches/*-phase0.patch; live in ~/Library/Application Support/FreeCAD/v1-1/Mod.
- Authors' own reports (claims to check, not facts): analysis/issue_plan_2026-12-06/phase0_results/*.md.
- Project rules: aibridge/CONTRACT.md, aibridge/BUILD_BRIEF.md. Architecture: analysis/inventory_2026-12-06/ARCHITECTURE.md.
- Code map for blast radius: `cd ~/workarea/ai-cad/kg && ./cadkg search "<words>"`, `./cadkg neighbors <symbol>`,
  write-ups in kg/data/modules/*.md. Treat it as a hint; confirm in the source with Grep/Read.
(All paths above are under ~/workarea/ai-cad unless they start with ~.)

## What to check, in this order
1. Correctness: read every changed hunk / new file in your slice and the code around it. Bugs, wrong logic,
   unhandled cases, races, resource leaks, security (eval/exec/pickle/paths/shell), data loss.
2. What it affects: for each changed function, find its callers and callees (cadkg neighbors + Grep) and check
   they still work with the change. Name anything that can break elsewhere.
3. Tests: for each change, is there a test that would FAIL if the change were reverted? Name the test file and
   check. List changes with no test, tests that cannot fail (vacuous asserts, checks that only print), tests that
   test a mock instead of the real thing, and whether any end-to-end test exists for the user-visible behaviour.
4. Coding standards (the owner's): comments at most 2 lines per block and only where needed; no dead code, no
   debug leftovers, no commented-out code; no bare `except:` or swallowed errors without a reason; no unrelated
   refactors mixed into a fix; names consistent with the file; errors returned in the tool's usual shape
   (ToolFailed / {"ok": False, "error", "hint"}); no hard-coded user paths; no prompt text or guardrails seeded in code
   beyond tool usage; claims in comments/docs must be measured, not guessed.
5. Honesty of the authors' report for your slice: any "fixed + tested" that is not really fixed or not really tested.

## Rules (hard)
- Read-only review. Do not edit any code, test, patch or config. Do not start FreeCAD or freecadcmd, do not run the
  test suite, do not touch port 47800, do not kill processes, no git commands that change anything, no sub-agents.
  Reading, Grep, `git diff`/`git show`, `./cadkg ...`, and `python3 -m py_compile` on a copy in your scratch are fine.
- Only report what you verified in the real file. Every finding cites `file:line` and quotes the line.
- Stay inside your slice and what it directly calls or is called by. A pre-existing problem outside it: one line
  under "Seen outside scope", not a finding.
- Severity honestly: BLOCKER (wrong result, crash, data loss, security), MAJOR (real bug in a less common path,
  or a fix that does not fix), MINOR (edge case, weak test), NIT (style). Do not pad the list.

## Output
Write your review to analysis/review_2026-12-06/<slice>.md (the only file you may create) with these sections:
`## Verdict` (approve / approve with caveats / changes requested, 3 lines why), `## Findings` (table: severity |
file:line | what is wrong | evidence | suggested fix), `## What this change affects`, `## Tests` (change -> test ->
would it fail if reverted?; untested changes; vacuous tests), `## Coding standards`, `## Authors' claims that do not
hold`, `## Could not verify`, `## Seen outside scope`.
Final message: the verdict and the BLOCKER/MAJOR findings only, each with file:line.
