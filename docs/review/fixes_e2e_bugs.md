# Fixes: product bugs found by the end-to-end test (area `e2e_bugs`) — 2026-12-06

Files changed (under `aibridge/`): `AIBridge/aibridge/pipeline.py`, `replay.py`, `server.py`, `tools/core.py`,
`tests/e2e/e2e_driver.py` (4 checks added, 1 workaround removed), new `tests/test_rv_e2ebugs_pipeline.py` (27 checks)
and `tests/test_rv_e2ebugs_core.py` (19 checks). Originals: `orig/e2e_bugs/`. Outputs: `evidence_e2e_bugs/`.

| finding | status | files changed | what changed (one line) | test that failed before and passes now |
|---|---|---|---|---|
| 1 AI `undo` has nothing to undo after a hand-over | fixed + tested (e2e + headless) | pipeline.py (`TIMELINE_TOOLS`, `worker_call`) | `undo`, `redo`, `undo_steps` run in the window (they joined `TIMELINE_TOOLS`), on the window's own undo stack; the worker then takes the window's model again. | e2e b: "undo by the AI (takes B3 away)" (before: `nothing to undo`). Headless: test_rv_e2ebugs_pipeline "undo by the AI right after a hand-over works" + 3 routing checks |
| 2 AI undo/redo land as timeline steps "undo"/"redo"; `replay_goto` then `history_gone` | fixed + tested (e2e + headless) | same change as 1 | No step file is made for them any more; the window's undo observer takes the step off / puts it back on the timeline exactly as for Ctrl+Z. | e2e b: "replay_goto n=2 after the AI's undo + redo" (before: `history_gone ... 'AI: redo'`), plus 2 new checks (step off the timeline + on the redo stack; no step called undo/redo). Headless: "took the step off the window's timeline", "timeline is as before the undo", "undo_steps n=2 ...", "the timeline still walks back" |
| 3 dropped step: the very next call is not told | fixed + tested (e2e + headless logic) | pipeline.py (`Pipeline._break`, `worker_open`, `_open_now`, `worker_request`) | The moment a step fails to land the window sends the worker `_pipe_hold` (off its own thread, not on the 300 ms poll): the worker answers `starting` (fcad waits and asks again) until it has the window's model, then `out_of_step`. A hand-over that is older than a hold is not opened (`_HELD` counter). | e2e h: "the AI's very next call is told the step was not kept" (before: `{"ok": true}` with H2 listed; now call 1 = `out_of_step`, 0.6 s). Headless: "the window tells the worker to hold ... without the poll", "a hold that arrives while an earlier hand-over is still opening is not undone by it" |
| 4 saved model stays marked modified | fixed + tested (e2e); headless with a stand-in window document | tools/core.py (`save`) | After `save()`/`saveAs()` the window document's `Modified` is cleared (only FreeCAD's own Save command does that). Nothing sets it again afterwards (checked 3 times in scenario i). | e2e i: 3 "not marked modified" checks + "doc_close closes the model the AI has just saved, without discard=1" (before: `true`, `has unsaved changes`). Headless: test_rv_e2ebugs_core "after save_as the window's mark is cleared", "after save_doc ...", "doc_close then closes ..." |
| 5 `new_doc name=E2Eb2` labelled "E2Eb1" | fixed + tested (e2e + headless) | tools/core.py (`new_doc`) | The label is set to the name asked for (also `X2`, `Plan 7`); when an open model already has that label FreeCAD's own unique label is kept. The answer names the label. | e2e b: "the model made with new_doc name=E2Eb2 is labelled E2Eb2" (before: E2Eb1). Headless: 4 label checks (before: 'E2Eb1', 'X', 'Plan ') |
| replay.py reads `AIBRIDGE_REPLAY_DIR` itself | fixed + tested | replay.py, server.py | `replay.ROOT` comes from the variable at import; the line in `server.start()` is gone. | test_rv_e2ebugs_core "replay.py takes its folder from AIBRIDGE_REPLAY_DIR" (before: the default folder); e2e start: "its step, timeline and autosave folders are the run's own" still passes |

Before: `evidence_e2e_bugs/e2e_before_bhi.txt` (b 62/65, h 20/21, i 21/25), `test_rv_e2ebugs_*_before.txt`.
After: `e2e_after1_bhi.txt`, `e2e_final_full.txt`, `final_*.txt`.

## Final end-to-end run (all scenarios, `evidence_e2e_bugs/e2e_final_full.txt`, exit 0)
| scenario | state | checks |
|---|---|---|
| start | PASS | 6/6 |
| a new_doc + build lands in the window | PASS | 19/19 |
| b undo/redo and the Steps timeline | PASS | 90/90 |
| c stage reaches the window's replay folder | PASS | 10/10 |
| d delete + re-create, same name, one call | PASS | 14/14 |
| f peek leaves model and redo stack alone | PASS | 22/22 |
| g asset_place twice shares meshes; file reopens | PASS | 19/19 |
| h unreadable step: AI told, sides agree | PASS | 21/21 |
| e close last model, then new_doc works | PASS | 17/17 |
| claude | SKIP | E2E_CLAUDE off |
| i save, quit, reopen headless, compare | PASS | 22/22 (was 25 checks: the discard=1 fallback and its check are gone, the close is now a hard requirement) |

Headless, each exit 0 with its ALL OK / ALL PASS line: test_pipeline 17, test_p0_pipeline_fixes 24,
test_rv_runtime_worker 37, test_rv_runtime_window 26, test_rv_runtime_save 12, test_core 23, test_timeline_guard 108,
test_replay_audit 10, test_replay_edit 29, test_step_edit 16, test_long_timeline 5, test_play_guard 13,
test_rv_e2ebugs_pipeline 27, test_rv_e2ebugs_core 19. No further product bug showed up in the e2e run.

## Why undo/redo go to the window
The worker's copy is opened fresh at every hand-over, so it has no undo history, and it keeps 10 undo steps against
the window's 50: it cannot mirror the window's stack. The window's stack and timeline are what the person sees and
what `replay_goto` walks. So the AI's undo is the same action as the person's Ctrl+Z, done in the window, and the
worker re-takes the model as it already does after `replay_goto`. Cost: one model copy per undo/redo call (the
existing hand-over), and the call after it waits on `starting` for about half a second (seen: 0.6 s).

## Risks
1. Bug 3: a call that reaches the worker before the window has tried the step is still answered from the worker's
   copy (the worker runs ahead of the window by design). What is closed is the gap after the failure: the notice
   leaves the window in the same event-loop turn. If a turn ends while the window is still far behind, the AI can
   have reported work that then fails to land; only waiting for the window at the end of a turn would close that.
2. The AI's `undo` now undoes the window's newest undo entry, whatever made it. If the person edited by hand after
   the AI's last step, the AI's undo takes the person's edit back (as it did before the pipeline existed).
3. `undo`/`redo` in the window call `recompute()` after the undo, as the tool always did; with touched storeys that
   rebuilds their merged shapes in the window (a pause per storey). Not seen in the e2e (no storeys there).
4. A failed `undo` ("nothing to undo") still makes the worker take the model again (one copy), like a failed
   timeline tool.
5. Bug 4's headless test uses a stand-in for the window's document; the real mark is only checked by the e2e.
6. `new_doc` with a name that is already the label of an open model keeps FreeCAD's label (e.g. E2Eb1), so two
   open models never share a label; the answer says which label it got.

## Needs another owner
1. `chat.py` (optional, closes risk 1): before a turn is reported done, wait for the window (`window_wait`) and
   check `pipeline.PIPE.broken`.
2. Playbooks / tool docs (`playbooks/core.md`, `tools/elec_io.py` DOCS for `undo_steps`): say that undo/redo act on
   the window's history, which includes the person's own edits.

## Owner decisions
1. Risk 2: should the AI's `undo` refuse when the newest undo entry is not an AI step ("AI: ..."), instead of
   undoing the person's edit?
2. The worker's own undo stack (`WORKER_UNDO_STEPS = 10` in server.py) is no longer used by any AI tool; it could
   be set lower to save memory. Left as it is.
3. Add `tests/e2e/run_e2e.sh` to `tests/run_all.sh`? It is green now (about 100 s, needs a logged-in macOS session).
