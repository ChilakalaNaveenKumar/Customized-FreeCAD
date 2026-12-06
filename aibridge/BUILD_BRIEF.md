# Brief for helpers adding AI tools (2026-12-02)

## What this is
`~/workarea/ai-cad/aibridge` is the AI bridge inside a locally built FreeCAD 1.1.4 (`~/workarea/ai-cad/apps/FreeCAD-dev.app`). The in-app AI (Claude) drives FreeCAD only through `fcad <tool> arg=value ...`. Each tool is a Python function registered with `@tool(...)` in a module under `AIBridge/aibridge/tools/`. Every `.py` there is auto-loaded (`server.load_tools`). The AI currently has 73 tools; `~/workarea/ai-cad/TOOL_GAPS.md` lists what's missing. When a tool is missing, the AI hand-writes FreeCAD Python, which is slow and error-prone. Your job is to add real tools for your batch.

## Read first
- `AIBridge/aibridge/registry.py`: the `@tool(name, summary, mutates=True)` decorator. One call = one undo transaction, auto-undone on failure. Raise `ToolFailed(msg, hint)` for user errors; the hint should tell the AI how to fix the call. `doc()` returns the active document, `obj(ref)` resolves a label or name.
- `AIBridge/aibridge/units.py`: `units.length("2.5m")`, `units.point("1m,2m[,z]")`, `units.angle("30deg")`, `units.fmt_len(mm)`. Every length argument must accept units (mm, m, ft-in). Plain numbers are mm.
- `AIBridge/aibridge/tools/geom.py` and `tools/bim.py`: house style (`_check`, `_label`, `_points`, compact `{"id": label, "summary": "..."}` results).
- `AIBridge/aibridge/tools/drawings.py` + `tools/sheetpage.py`: 2D sheets on white paper and TechDraw pages (`pages_for`), and `paint(...)` for line/text styles.
- `tests/test_ceiling_plan.py`: the test pattern (headless, `server.handle_line`, `check(...)`, prints `ALL OK` or `FAILS: [...]`).
- The knowledge base has verified FreeCAD recipes: `cd kb && /usr/bin/python3 kb.py "pad a sketch"` (or read `kb/cards/recipes.jsonl`). Use it for API details. FreeCAD 1.1.4 source is in `~/workarea/ai-cad/cpp/FreeCAD/src` if you need the truth about an API.
- Installed add-ons (user profile, loaded in the GUI and headless): `~/Library/Application Support/FreeCAD/v1-1/Mod/` (fasteners, freecad.gears, sheetmetal, Curves, FrameForge, lattice2, A2plus, ExplodedAssembly, ThreadProfile, kicadStepUpMod, pcb, Cables, dodo, Reinforcement, woodworking, LCInterlocking, 3D_Printing_Tools, Gridfinity, ...). If an add-on can't be imported headless, implement with core FreeCAD APIs instead, or guard and fail with a clear hint.

## Rules
- Create ONLY your own files: `AIBridge/aibridge/tools/<your_module>.py` and `tests/test_<your_module>.py`, plus any shared file your batch explicitly owns (listed in your task). Do not edit any other file. Other helpers are editing other modules at the same time.
- Put argument explanations in a module-level `DOCS = {"tool_name": {"arg": "what it means, units, allowed values", "example": "tool_name a=... b=..."}}`. Every argument of every tool must be explained, with an example. `tooldocs.for_tool` picks it up from your module.
- Tool names must be new: check `grep -rn '@tool("' AIBridge/aibridge/tools/` first, and never reuse a name another module has.
- Summaries: one line, plain words, saying what the tool does and its key arguments. The AI picks tools from these.
- Results: `{"id": <main label>, "summary": "<one readable sentence with real sizes>"}` plus small useful fields. Never return huge blobs.
- Validate inputs and fail early with a helpful hint (list valid choices, existing labels, etc.).
- Headless-safe: guard GUI-only code with `if FreeCAD.GuiUp:`. View or camera tools must still validate and return a sensible result headless.
- Minimal comments (2 lines max per comment). No docstring essays.
- Tests: `tests/test_<your_module>.py`, one check per behaviour that matters, including at least one failure case per tool. Run ONLY your own test, and only one at a time:
  `cd ~/workarea/ai-cad/aibridge && tests/run_all.sh tests/test_<your_module>.py`
  It runs each file it is given under the lock with a throwaway `user.cfg`, prints PASS / FAIL / SKIP with the file's exit code and last line, keeps the full output in the folder it names, and exits non-zero when a file failed (do not pipe a test into `grep`: the pipe hides the exit code). With no file it runs every `tests/test_*.py`; that is the coordinator's job.
  The lock makes helpers take turns, so only one FreeCAD runs at a time. Always use it, also for quick `freecadcmd -c` experiments, and always pass `-u .testcfg/user.cfg` (a throwaway copy) so tests never write the user's real FreeCAD preferences. The laptop runs hot: never run the full suite, never launch the FreeCAD GUI, never bypass the lock. Never kill any process you did not start yourself. The user's own FreeCAD may be open: don't connect to it (no `fcad` calls, no port 47800).
- Don't commit, push or touch git. Don't edit the knowledge base (`kb/`), `chat.py` or `tooldocs.py`: the coordinator does those after merging.
- Before finishing, re-read your module once for bugs and dead code.

## Report back (short)
- Each new tool: name, one line on what it does, tested or not.
- Test result line (`ALL OK` or the failures).
- Anything you could not do and why (e.g. an add-on that won't load headless).
