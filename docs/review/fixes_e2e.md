# End-to-end test (area `e2e`) — 2026-12-06

New: `aibridge/tests/e2e/run_e2e.sh` + `e2e_driver.py` (scenarios), `e2e_snap.py` (what a model holds, same text run
in window, worker and freecadcmd), `e2e_window_boot.py` (adds the read-only `e2e_probe` tool to the test window only),
`e2e_reopen.py` (freecadcmd, after the window has quit).
Run: `aibridge/tests/e2e/run_e2e.sh` (takes `.fc_test.lock` itself with `lockf -t 1800`; `E2E_CLAUDE=1` adds the real
chat turn; `E2E_ONLY=a,h`; `E2E_TIMEOUT` per scenario, default 180 s; `E2E_TOTAL` whole run, default 840 s).
A full run takes 99 s (105 s with the chat turn), measured. Evidence: `analysis/review_2026-12-06/evidence_e2e/`.

## What runs, unattended
- Its own FreeCAD GUI (`apps/FreeCAD-dev.app`), started with `open -n -g -j` (hidden, not brought forward), own
  `-u`/`-s` config, own `FREECAD_USER_HOME`, own port (a free system port, never 47800-47809), own pipe, replay and
  autosave folders, all under one `mktemp` folder. The test checks by PID and config path that the FreeCAD answering
  on its port is the one it started before doing anything else.
- Every model action is a real `client/fcad` process. A turn is begun and ended the way `chat.send` / `chat._done` do
  it (`Pipeline.begin(doc)` gives the worker's port, calls go there with `AIBRIDGE_PIPE=1`, then `Pipeline.end_turn()`),
  so the path is fcad -> socket -> worker process -> step file -> window. The worker is the real one the window spawns.
- The window is asked with `fcad e2e_probe` (read-only, no transaction, no timeline step); the worker with `fcad peek`.
- Stops only what it started: window PID from launch, worker PID from `PIPE.proc.pid`, claude PID from its Popen; each
  is killed by PID and only while its command line still names the run's folder. Per-scenario time limit, whole-run
  alarm, PASS/FAIL table, exit 1 on any failure.

## Result of the last full run (evidence_e2e/run_final.txt; 208 checks ok, 8 failed)

| scenario | state | checks | what failed |
|---|---|---|---|
| start: own FreeCAD comes up on its own port/config/folders, chat panel built | PASS | 6/6 | |
| a: new_doc + 2 walls, 2 rooms, door land in the window; same objects/volumes as the worker; volumes also checked against hand values (2.16, 1.782, 32.4 m3); timeline order, undo entry per step, no step file left | PASS | 19/19 | |
| b: Steps timeline walk (replay_list, replay_goto there and back) and the AI's undo/redo, in both orders | **FAIL** | 62/65 | bugs 1, 2, 5 |
| c: `stage` is written in the window's replay folder, not beside the worker's copy; bad name refused | PASS | 10/10 | |
| d: delete + re-create under the same internal name in one `python` call | PASS | 14/14 | |
| f: `peek` (adds an object to its copy) leaves window objects, undo stack, redo stack, timeline as they were; redo still works | PASS | 22/22 | |
| g: `asset_place` twice: no new mesh, links point at the first's meshes; `save_as`; file reopened in freecadcmd holds the same, links intact | PASS | 19/19 | |
| h: a step file damaged on disk before the window reads it | **FAIL** | 20/21 | bug 3 (the rest passes: told on the 2nd call 0.6 s later, message names the step, both sides agree, redo of the step lands) |
| e: close every model, then `state` answers at once (0.1 s, "no active document", not "starting"), `new_doc` + box land | PASS | 17/17 | |
| claude (`E2E_CLAUDE=1`): one real chat turn | PASS (run once) | 11/11 | |
| i: save_as, timeline beside the file, autosave at turn end, quit, worker leaves, reopen headless and compare | **FAIL** | 19/23 | bug 4 (quit in 1 s, worker gone 4 s later, reopened file equal: pass) |

Chat turn, run once (evidence_e2e/run_with_claude.txt): arguments and environment taken from the window itself
(`brief.claude_args(...)`, `chat._child_env()`, `chat.PROMPT`, `chat.ALLOWED`, cwd `chat.WORKDIR`), model
`claude-fable-5-2`, text "make a 4 m x 3 m room called Test". 15.2 s wall time (claude reports 14.1 s, 7.0 s API),
4 turns, 2 fcad calls (`room`, `verify`), cost **$0.58**. The window had room Test, 4000 x 3000 mm, same as the worker.

## Product bugs the test exposes (not fixed, scenarios left failing)

| # | bug | failing output | where |
|---|---|---|---|
| 1 | After the model was handed to the worker again (here: after `replay_goto`; the same happens at any hand-over) the AI's `undo` has nothing to undo, although the window's undo stack and timeline hold the steps. `undo`/`redo`/`undo_steps` run on the worker's copy, which starts with an empty history. | `fcad undo -> {"ok": false, "error": "ToolFailed: nothing to undo"}` right after `replay_goto n=4 -> at step 4 of 4` | `pipeline.worker_call` (undo/redo are not in `GUI_TOOLS`) |
| 2 | When the AI's `undo`/`redo` do work (steps made since the last hand-over), they reach the window as two NEW timeline steps "undo" and "redo" with undo entries "AI: undo" / "AI: redo". The models agree, but the Steps timeline can no longer walk back. Without the pipeline `undo` is not a step (it takes the step off the timeline). | `replay_list -> steps 1 new_doc, 2-4 box, 5 undo, 6 redo`; `fcad replay_goto n=2 -> {"ok": false, "code": "history_gone", "error": "ToolFailed: stopped: undo stack top 'AI: redo' is not step 4 (box)", "hint": "a manual edit is in between; undo/redo it first, or rebuild"}` | `pipeline.worker_call` packs undo/redo as a step; `Pipeline.run_one` records it with `mutates=True` |
| 3 | A step the window could not read: the AI's very next call is NOT told. A `state` sent 0.09 s after the bad step returned ok and listed the object the window had dropped; `out_of_step` came on the next call, 0.6 s later. The window only hands its model back on its 300 ms poll, and until then the worker answers from the copy that still has the step. If the turn ends inside that gap the AI has reported a model the person does not have. | `fcad state -> {"counts": {"Solid": 2}, "tree": ... "Solid H2 ...", "ok": true}` then `fcad state -> {"ok": false, "code": "out_of_step", "error": "1 step(s) did not reach the person's window ...: 21 box (unreadable, dropped: could not find MARK)"}` | `Pipeline._break` -> `_poll_start` (300 ms) vs `worker_call` (LOST is set only by `_pipe_open`) |
| 4 | After the AI saves (`save_as` / `save_doc`) the window still marks the model as modified. `doc_close` right after `save_as` is refused with "has unsaved changes" (its own hint says "save_as path=... first"), and quitting FreeCAD would ask to save. Not a pipeline matter: the same on a direct call to the window. `App.Document.saveAs()/save()` do not clear `Gui.Document.Modified` in this build (probe: before True, after saveAs True, after save True). | `fcad save_as path=.../final.FCStd -> ok`; window probe `modified: true`; `fcad doc_close -> {"ok": false, "error": "ToolFailed: E2Ei has unsaved changes", "hint": "save=1 to save then close, discard=1 to drop them, or save_as path=... first"}` | `tools/core.py save()` / `modified()` (experiment: evidence_e2e/modified_mark_experiment.py) |
| 5 | `new_doc name=E2Eb2` (a name ending in a digit) gives a model whose internal name is E2Eb2 but whose label, tab and autosave file are "E2Eb1" (with E2Eb open); in a one-off run `name=X2` gave label "X". The answer says "new document E2Eb2". Minor. | window probe `"doc": "E2Eb2", "label": "E2Eb1"`; later `doc_close -> "closed E2Eb1"`; autosave/E2Eb1.FCStd | `tools/core.py new_doc` (`FreeCAD.newDocument(name)` picks the label) |

Also seen, not counted as a bug of this slice: a turn that starts with no model open does not use the worker at all
(`chat.send` only calls `Pipeline.begin` when a document exists), so the first `new_doc` and everything else in that
first turn runs in the window itself. The test follows that (new_doc in the window, then a second turn in the worker).

## Launch modes tried
| mode | works | screen | cost |
|---|---|---|---|
| `hidden` (default): `open -n -g -j` | yes, all scenarios | the frontmost app did not change in 20 samples over the run | Qt reports the main window visible and the platform is cocoa, so OpenGL, thumbnails and step animation code run; nothing is drawn where a person could see it, so nothing about how it looks is checked |
| `background`: `open -n -g` | yes (scenarios a, i run) | window appears; the front-app probe returned no app during the run | use only when someone wants to watch |
| `front`: binary started directly | yes (scenario a run) | takes the screen | |
| `QT_QPA_PLATFORM=offscreen` | **no**: "This plugin does not support createPlatformOpenGLContext", the bridge never came up in 91 s (evidence_e2e/launch_offscreen.txt) | | removed from the script |

Separate user-data folder means the third-party add-ons in the person's own Mod folder are not loaded in the test
window or its worker (AIBridge and AutoCADFeel are, they live in the app). Tools that need those add-ons are not
covered here. The test window answered 3-4 s after launch.

## Changes to product code (env overrides only)
`aibridge/AIBridge/aibridge/server.py` `start()` (original: `orig/e2e/`):
- `AIBRIDGE_WINDOW_PORT`: the window's port; default as before (preference `Port`, else 47800). The worker still gets
  its port from `AIBRIDGE_PORT`.
- `AIBRIDGE_REPLAY_DIR`: where unsaved models keep their timeline (`replay.ROOT`); default as before
  (`~/workarea/ai-cad/replays`). Set in `server.start()` because replay.py is not in my file list.
Already there and used: `AIBRIDGE_PIPE_DIR`, `AIBRIDGE_AUTOSAVE_DIR` (pipeline.py), `AIBRIDGE_PORT` / `AIBRIDGE_PIPE`
(client/fcad). `chat.WORKDIR` and `chat.CLIENT` stay hard-coded: the chat turn uses them as the panel does.
`tests/test_pipeline.py` re-run after the change: ALL OK, exit 0.

## Not covered (still no automated test)
- The chat panel's own widgets: typing and Send, stream parsing (`_read`/`_event`), tool lines, the step list and its
  Play / goto / change-step buttons, the stage banner reading stage.json, new chat, session rollover, Stop, the
  "not logged in" fallback. The chat turn here starts claude from the script with the panel's arguments; the panel's
  QProcess handling is not run.
- Step animation / watch mode (`showcase`): its code runs while steps land, nothing checks what it draws or its timing.
  Fast-forward (more than 3 steps waiting) is not forced.
- view3d (dollhouse, walk), voice, Blender render/live view, thumbnails' content, banners, `window_shot`/`look`.
- The person editing in the window while steps land (A6), undo/redo by the person (Ctrl+Z), a worker that dies or is
  replaced for size, a failed hand-over and its 3 retries, `prepare()` (Open in Blender), autosave every 20 steps.
- Opening an existing file (`open_doc`), `doc_switch`, big models, third-party add-on tools, AutoCADFeel behaviour.
- Scenario h damages a step file by overwriting it while the window is held busy by a 5 s probe; a missing step
  number or an apply error inside the window are not produced.

## Needs another owner
1. replay.py: read `AIBRIDGE_REPLAY_DIR` itself (then drop the line in `server.start()`).
2. Bugs 1 and 2: route `undo`, `redo`, `undo_steps` to the window like the timeline tools (pipeline owner).
3. Bug 3: have the worker learn of the break without waiting for the poll (pipeline owner).
4. Bug 4: `tools/core.py save()` should clear the window's modified mark after a save (tools owner).
5. Bug 5: `new_doc` should set the label it was asked for (tools owner).

## Owner decisions
1. Should the e2e run be added to `tests/run_all.sh`? It is 99 s, needs a logged-in macOS session, and is red until
   bugs 1-4 are fixed.
2. Bug 3: is "told on the call after next, within about a second" acceptable, or must the next call be told?
