# Fixes: area `misc` (2026-12-06)

All runs used the locked freecadcmd command, one at a time. "Before" outputs were kept while working; the new
tests are in `aibridge/tests/test_rv_misc_*.py`. Originals of every edited file: `orig/misc/`.

| finding | status | files changed | what changed (one line) | test that failed before and passes now |
|---|---|---|---|---|
| chat_ui.md MAJOR 3: walking guard raises on a closed model (`view3d.py:459`, `:509`) | fixed + tested headless (the `__init__` wiring line is not: needs a window) | `AIBridge/aibridge/view3d.py` | `Walk` keeps the model's name at start; new `alive()` compares `FreeCAD.listDocuments().get(name) is self.d` (no attribute read on a dead document); `key()` and `stop()` use it; `Walk` is a document observer and `slotDeletedDocument` ends walking at once, so the key filter does not stay on a dead view | `tests/test_rv_misc_walk_closed_doc.py` (14 checks): before, 8 FAIL with `ReferenceError("Cannot access attribute 'Name' of deleted object")` for W, Esc and `stop()`; now ALL OK. It drives the real `key` / `stop` / `slotDeletedDocument` on a `Walk` built without the window parts. Not run: `gui_walk.py:74-78` (needs the GUI) and the one line `FreeCAD.addDocumentObserver(self)` in `__init__` |
| chat_ui.md finding 10 (MINOR, named in the task): dead `stop_walk` | fixed (removed) + tested | `AIBridge/aibridge/view3d.py` | `stop_walk` deleted: no caller in `aibridge/` or `addon/`, and the place the reviewer wants it called (`present`, `look view=dollhouse`) is in `tools/review.py` / `tools/observe.py`, not in view3d.py. See "Needs another owner" | same file, check "the unused stop_walk is gone" (failed before) |
| tools_mech_elec_kb.md MAJOR: re-route saves over a routed board with no copy (`kicad_backend.py:1052`) | fixed + tested | `AIBridge/aibridge/tools/kicad_backend.py` | every route first copies the board to `<board>.kicad_pcb.before-route`; `.unrouted` is written only from a board with no tracks (first one kept on a re-route; a board that arrives routed gets no `.unrouted`); `route()` and `kicad_route` return `backup` and `before`; tool summary, result summary and DOCS updated | `tests/test_rv_misc_route_backup.py` (11 checks, pcbnew/Freerouting stood in): before, 8 FAIL (no pre-route copy on first route, hand-edited board lost on re-route, a routed board filed as `.unrouted`, tool text); now ALL OK. `tests/test_kicad_backend.py` (real KiCad + Freerouting, 48 checks) still ALL OK |
| tools_mech_elec_kb.md "seen outside scope": `edit.py:1548`, `:1564` divide by cos(helix) | fixed + tested; smaller than reported (see note 1) | `AIBridge/aibridge/tools/edit.py` | `gear_edit` refuses, before changing anything, when the helix the gear will have (given or carried) has cos < 0.01 (about 89.4 deg and past it), with a ToolFailed and the hint `helix=20deg` | `tests/test_rv_misc_gear_helix.py` (9 checks): before, 3 FAIL (90, -90, 89.9 deg were refused only by the generic "could not be rebuilt ... it was undone" with no helix hint); now ALL OK, incl. hand values for 20 and 15 deg. `tests/test_edit.py` still ALL OK |
| tests.md `test_parts2.py:421` `or True` | fixed + run | `tests/test_parts2.py` | check now cuts two test cylinders of its own: r 2.4 inside the 5 mm bore has no material, r 2.6 has the hand volume pi(2.6^2-2.5^2)*7 = 11.215 mm3 | not a red-then-green case (the old check could not fail). Now runs: `5 mm bore is cut through the pulley (ring ... 11.215, hand: 11.215)`; file ALL OK |
| tests.md `test_play_guard.py:12` vacuous check | fixed + run | `tests/test_play_guard.py` | line deleted (lines 13-18 test the real behaviour) | file ALL OK, 13 checks |
| tests.md `test_play_guard.py:20-25` silent skip | fixed + run (skip branch itself not hit here: chat imports headless) | `tests/test_play_guard.py` | `_harness.skip(...)` on ImportError (was a bare `except Exception` + print) and the file ends with `_harness.summary` | file ALL OK. The SKIP state of the harness and runner was proven with a scratch file (see run_all row) |
| tests.md `test_voice.py:39,58` silent skips | fixed + run (skip branches not hit here: the helper is built) | `tests/test_voice.py` | `else: _harness.skip(...)` on both guards; ends with `_harness.summary` | file ALL OK, 28 checks |
| task: `test_viz_mfg.py:232` | fixed + run (reviewer had called it legitimate; made a single real check anyway) | `tests/test_viz_mfg.py` | one `check(err is None, ...)` instead of `check(True)` / `check(False)` | file ALL OK, 120 checks |
| task: `test_viz_mfg.py:254` `fails(...) or r["ok"]` | fixed + run | `tests/test_viz_mfg.py` | the "not installed" path is forced (slicer finder stood in) and must give the error and the `slicer=builtin` hint; when PrusaSlicer is installed a second check requires a real G-code file | runs: `missing PrusaSlicer explained: ... not installed | ... use slicer=builtin`. PrusaSlicer is not installed on this machine, so the installed branch did not run |
| tests.md hard-coded import path in 7 tests | fixed + run | `tests/test_bim.py`, `test_copy.py`, `test_kb.py`, `test_observe.py`, `test_runtime_rework.py`, `test_units.py`, `test_voice.py` | path relative to the test file, as in the other tests. None of the 7 is on the do-not-touch list | all 7 ALL OK / `FAILS: []`, exit 0 |
| tests.md hard-coded paths in `gui_walk*.py` | fixed, untested (GUI scripts; syntax-checked only) | `tests/gui_walk.py`, `tests/gui_walk2.py` | `HERE` from `__file__` at the top; AIBridge and AutoCADFeel paths built from it | cannot run headless |
| tests.md "documented command pipes into grep; no suite runner" | fixed + tested | new `tests/run_all.sh`, `BUILD_BRIEF.md` | runner: each file under the lock with the brief's command, exit code + last harness line per file, PASS / FAIL / SKIP table, exit 1 if any file failed; optional file list; per-file time limit (`TEST_TIMEOUT`, default 3600 s). BUILD_BRIEF now gives `tests/run_all.sh tests/test_<your_module>.py` | proven on 3 files (one real test, one scratch file that skips, one scratch file that fails): `PASS 0`, `SKIP 0`, `FAIL 1`, runner exit 1; a scratch file that sleeps was ended at `TEST_TIMEOUT=5` and reported FAIL with no process left. The whole suite was not run |
| tests.md "no test at all": `paint`, `component`, `parts_sheet` | fixed + tested (tests only; no tool bug found) | new `tests/test_rv_misc_untested_tools.py` | 41 checks against hand values: colours in 8 bits, undo, refusals; capacitor 10.2 x 10.2 x 37 with can / lead / sleeve volumes, ISO 4762 M3 head 5.5 x 3, countersunk M4x12, placement / rotation / flip, battery cells; sheet outlines at true size, origin, gap, quantity grouping, redraw replaces, refs / all | ALL OK. New coverage, so there is no "failed before" |

Affected existing tests re-run after all edits (through `tests/run_all.sh`, one at a time): test_units, test_kb,
test_copy, test_runtime_rework, test_bim, test_observe, test_edit, test_parts2, test_viz_mfg, test_kicad_backend,
test_play_guard, test_voice and the 4 new files: 16 passed, 0 failed, 0 skipped.

Notes
1. Gear helix: on the old code a carried 90 deg helix did not crash or return absurd numbers; cos(90 deg) is 6e-17,
   not 0, the gear workbench then failed to rebuild ("Pitch of helix too small") and the tool undid the change with
   the generic message. The guard gives the reason and the way out, and stops before anything is touched.
2. A carried helix between 60 and about 89.4 deg is still accepted (only a helix passed to `gear_edit` has the
   60 deg limit); I did not widen that rule.
3. `test_rv_misc_untested_tools.py`: parts under 1 mm across (the 0.6 mm capacitor leads) are drawn in a 1 mm cell,
   so they sit 0.4 mm lower than the row's top line. That is how `parts_sheet` is written, recorded as a check.

## Needs another owner

- `AIBridge/aibridge/tools/review.py`, `present` (about :144-150) and `AIBridge/aibridge/tools/observe.py`, the
  dollhouse / inside picture path (about :566, `view3d._state[d.Name]["z"]`): chat_ui.md finding 10 is still open
  there. While the person walks (`view3d.walking()` is True), `present` gets a silent refusal from
  `view3d.dollhouse`, switches the camera to isometric with walk mode still on, and reports success;
  `look view=dollhouse` hits a KeyError. Needed in both: at the top of the window-side branch,
  `if view3d.walking(): raise ToolFailed("the person is walking inside the model", "ask them to press Esc, then call it again")`.
  `view3d.stop_walk` was removed (it had no caller); if the owner prefers ending the walk instead, call
  `view3d._walk.stop()` there, or ask me to put a public `stop_walk` back.
- `tests/_harness.py` (tests.md MINOR, not in my list): a file with zero executed checks still ends `ALL OK`, exit 0.
  `run_all.sh` cannot tell that case from a pass.
- `tests/gui_draft_helpers.py:27` and `tests/gui_core_setup.py:2` still carry hard-coded `~/workarea/ai-cad/...`
  paths (not in my list; only `gui_walk*.py` was).

## Owner decisions

- Re-route backups: `.before-route` is replaced by every route (it holds the state before the latest route only);
  `.unrouted` keeps the first board without tracks. If every pre-route state should be kept, it needs dated names.
- A board that arrives already routed and has no `.unrouted` now gets none (`backup` is null in the result), where
  the old code wrote a routed board under that name. Say if a different rule is wanted.
- Gear helix limit for a carried value: refused only at about 89.4 deg and past it. Should a carried helix above
  60 deg be refused too, like one passed in?
- `run_all.sh` per-file limit is 3600 s by default (`TEST_TIMEOUT`); the longest file I ran took 21 s.
- `test_play_guard.py` now skips only on ImportError of `aibridge.chat`; any other error while importing it fails
  the file (before, every error was printed and the file still passed).
