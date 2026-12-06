# Fixes: runtime (AI pipeline / worker / window) — 2026-12-06

Files changed: `aibridge/AIBridge/aibridge/pipeline.py`, `resources.py`, `replay.py`, `opening.py`;
tests `tests/test_pipeline.py`, `tests/test_p0_pipeline_fixes.py`; new tests `tests/test_rv_runtime_worker.py` (37 checks),
`tests/test_rv_runtime_window.py` (26), `tests/test_rv_runtime_save.py` (12). `server.py`, `worker_boot.py`: not changed.
Originals: `analysis/review_2026-12-06/orig/runtime/`. Test output before and after: `analysis/review_2026-12-06/evidence_runtime/`.

All tests run in `freecadcmd` only. Worker and window are two documents in one process; the two sockets, the window's
timers and the event pump are stand-ins. No real worker process, no socket and no GUI was run, so every row below is
"logic tested headless", not "seen working in the app". The "before" runs were taken with the first version of each
test; checks added later (held steps during a hand-over, Part/Body origins, Visibility) have no separate "before" run
except where a file is named.

| finding | status | files changed | what changed (one line) | test that failed before and passes now |
|---|---|---|---|---|
| A1 same name deleted and made again in one call dropped from the step | fixed + tested | pipeline.py (`Watch.split`, `pack`, `steps`) | The step is built from what exists at pack time: a reused name is a new object plus a "replaced" entry (the window removes the old one first); a scratch object made and removed is nothing. | test_rv_runtime_worker: "a name deleted and made again...", "scratch X deleted, real X made", "window and worker hold the same objects" (worker_before.txt: FAIL) |
| A2 name translation too narrow and too broad | fixed + tested | pipeline.py (`_translate`) | Names are rewritten only in `<Link value/obj=`, `<LinkSub value=`, `<XLink ... name=` and inside `expression="..."` (object name before a dot); enum entries and `<Sub value=` are left alone. | test_rv_runtime_worker: 10 checks from "an App::Link's target (XLink name=) is translated" to "every link of the helper object..." (6 FAIL before) |
| A3 sync() while steps are still landing | fixed + tested (logic) | pipeline.py (`sync`, `_try_sync`, `_next`, `take`, `flush`, `_answer`) | `sync` copies nothing while a step is queued or being applied; the 300 ms poll hands the model over once the window is idle. Steps that arrive while a hand-over is in flight are held until the worker answers, then dropped (made on the old copy) or landed. | test_rv_runtime_window: "sync with a step still waiting copies nothing", "sync while a step is being applied...", "a step arriving during a hand-over is held" (window_before.txt: FAIL) |
| A4 blocking rpc on the GUI thread, no retry | fixed + tested (logic) | pipeline.py (`_tell`, `sync`, `_try_sync`, `_open_failed`), resources.py (`check_later`), opening.py | `_pipe_open` is sent from one background sender thread; the poll reads the answer. A failed hand-over is tried again (3 times), then the worker is told why and a banner shows. `ps`/`vm_stat`/`sysctl` run off the window's thread. Still on the window's thread: `saveCopy` (must be) and the 0.15 s `ping` while the worker starts. | test_rv_runtime_window: "a worker that does not answer does not raise...", "no _pipe_open is sent from the window's own thread", "the second try succeeds", "ps / vm_stat / sysctl run off the window's thread" (FAIL before) |
| A5 dead end on "starting" | fixed + tested (logic) | pipeline.py (`worker_call`, `worker_open`, `_open_now`, `worker_request`, `gui_request`) | Document tools pass while the worker has no model; a model that cannot be opened gives a real error (`code: no_model`) instead of "starting"; after the last model is closed the worker is emptied and answers; the window's answer to a document tool carries `active_model`; "starting" has a hint. | test_rv_runtime_worker: last 8 checks, from "a model tool waits while the model opens, with a hint" (FAIL before) |
| A6 person's edits during a landing step not marked stale | fixed + tested (logic) | pipeline.py (`run_one`, `_watch`) | A `pumping` flag is set only around the redraw pump; a change seen then is the person's and marks the worker's copy out of date. Undo/redo in that slice makes the step count as not landed (A7 path). Navigation stays live (events are not filtered). | test_rv_runtime_window: "an edit by the person while a step lands...", "undo while a step lands..." (FAIL before); "a step's own changes do not mark..." guards the other direction |
| A7 dropped step silently discards the AI's work | fixed + tested (logic) | pipeline.py (`run_one`, `_break`, `worker_open`, `worker_call`) | When a step cannot land (unreadable, apply error, closed model, a missing step number) nothing after it lands; the window hands its model to the worker at once with the number of the last step it has; the worker's next call fails once with `code: out_of_step` naming the steps that are gone. Banner + `pipeline.log`. | test_rv_runtime_window: "a step after one that could not land does not land...", "says which step it has and why", "a step made before the worker took the model again is dropped", "the AI's next call is told which steps were not kept", "step 3 after step 1 does not land" (FAIL before) |
| B `stage` written beside the worker's copy | fixed + tested | pipeline.py (`GUI_TOOLS`, `TIMELINE_TOOLS`) | `stage` and `replay_list` run in the window. Grep found four more read-only tools that write the timeline folder and move the model: `replay_goto`, `replay_apply`, `step_edit`, `step_delete`; they run in the window too, and the worker then takes the window's model again. | test_rv_runtime_worker: "stage set through the worker is written beside the window's model", 5 routing checks, "after the window moved along its timeline the worker waits..." (FAIL before) |
| C read-only tool changes the worker's model unseen | fixed + tested | pipeline.py (`_NetWatch`, `Watch(net=True)`, `worker_call`) | Chosen: **pack it as a step** (not roll back). Read-only tools run under a watch that compares each changed property before/after; a real difference is sent to the window as a step and the answer gets `model_changed`. Values put back, storey merged shapes and Visibility do not count. | test_rv_runtime_worker: "a read-only tool that changed the model is packed as a step", "its answer says so", "so the window has what the worker has" (FAIL before); "puts everything back sends no step", "hiding something in the AI's copy is not a model change" |
| (found while testing) new Part / Body leaves orphan origin objects in the window | fixed + tested | pipeline.py (`steps`) | The worker lists a Part's origin objects before the Part; the window made them twice. They are now skipped and made by the Part. | test_rv_runtime_worker: "a new Part and Body arrive with their own origin and nothing extra" (origin_before.txt: window 48 objects, worker 18) |
| MINOR (same function) save observer clears `applying` | fixed, untested | pipeline.py (`_watch`) | Previous value saved and restored. | none (needs a save inside a landing step) |
| MINOR (same function) poll never stops when the wanted model is closed | fixed, untested | pipeline.py (`_try_sync`) | Poll stops when the model is gone. | none |
| tools agent 1: timeline snapshot on every saveCopy | fixed + tested | replay.py (`slotFinishSaveDocument`) | Returns when the saved path is not the model's own file. | test_rv_runtime_save: "a copy of the model does not mark the unsaved step as saved" (save_before.txt: FAIL) |
| tools agent 2: "Opening" note for peek's hidden copy | fixed + tested (slot logic only) | opening.py | Both restore slots return for a file path containing `aibridge_peek_`. | test_rv_runtime_save: "peek's hidden copy: 'Opening' note not shown" (FAIL before). The slots are called by the test directly: see Owner decisions 4. |
| tools agent 3 / coordinator 3: step without undo entry claims the previous entry | fixed + tested | replay.py (`record`, `_goto`) | A step whose call added no undo entry gets `undo_name: None`; walking the timeline skips such steps. At the undo cap the count cannot show it, so there the old behaviour stays. | test_rv_runtime_save: "the empty step does not carry the real step's undo name", "going back over the empty step undoes nothing", "going back one more undoes the real step" (FAIL before) |
| coordinator 4: is the read-only watch still needed after the peek change | kept | — | peek was one case; `check`/`deliver` call `recompute`, and any future read-only tool can leak. Cost is one observer per call. | as row C |

Existing tests re-run after the changes, all "ALL OK", exit 0: test_pipeline (17), test_p0_pipeline_fixes (24),
test_play_guard, test_runtime_rework, test_replay_audit, test_replay_edit, test_step_edit, test_timeline_guard,
test_long_timeline, and the tools agent's test_rv_tools_spec and test_rv_tools_window_play.
test_pipeline now loads steps with `load_step` and compares link targets with the worker's (was "not None").
test_p0_pipeline_fixes got a stand-in for the poll timer (a real QTimer with no event loop crashed freecadcmd at exit).

## Not tested, and why
- Everything that needs the real window: timers firing, the sender thread against a real busy worker, banners, the
  hand-over of a real model, `prepare()` (Open in Blender), `begin()` with `_pipe_hold`, timeline tools run in the
  window through `_pipe_gui`. Headless has no event loop and no worker process.
- `_pipe_hold` (new): at the start of a turn on a changed model the worker answers "starting" until it has the model.
  Read from the code only.

## Risks
1. Step numbers are now checked (`have + 1`). If a worker dies and a new one starts while old steps are still
   queued, those old steps are dropped and the AI is not told (the new worker does not know them).
2. A step that fails to land for a reason that repeats (an object type the window cannot build) is redone by the AI
   and fails again; the AI sees the reason each time.
3. `fcad` waits 90 s on "starting". A hand-over held back by a long catch-up can exceed that; the call then fails
   with "starting" and the AI has to call again.
4. A6 marks the copy out of date for any change seen during the redraw pump. If FreeCAD or an add-on changes objects
   from a timer in that slice, the next turn starts with a model copy that was not strictly needed (cost: one copy).
5. A read-only tool's change lands as a timeline step under that tool's name; a timeline rebuild re-runs it.

## Needs another owner
1. `chat.py` (optional): show a chat line when `pipeline.PIPE.broken` is set; today the person sees the banner and
   `pipe/pipeline.log`, the AI gets the `out_of_step` error.
2. `tools/window.py` `window_status` (optional): add `PIPE.broken` to the answer.
3. Read-only tools that read the timeline while running in the worker read the worker copy's own timeline, not the
   window's: `storey.py:549`, `query.py:1100`, `app_x.py:1183`, `doc_diff step=` (`app_x.py:1530-1545`). Not routed:
   they also read the model. Needs a decision by the tools owner (ask the window for `replay.steps`).
4. `tools/core.py` / `app_x.py` (tools agent's items 3 and 5 in fixes_tools_building.md) are not mine.

## Owner decisions
1. C: pack (chosen) or roll back. Rolling back means a full model copy and an error on every offending call; packing
   keeps both sides the same and costs a timeline step. Say if you want the other.
2. Visibility changed by a read-only tool stays in the AI's copy only (pictures hide things on purpose).
3. opening.py MINOR (event pump during restore) left alone: the replacement (`repaint`) cannot be checked without
   the window.
4. In this FreeCAD build a Python document observer gets no restore signal (`DocumentObserverPython.cpp` has no
   Start/FinishRestoreDocument; the test confirmed neither slot fires on `openDocument`). So opening.py's "Opening
   ..." note and `after_open` never run on open, only once at install. Not changed; needs a decision (Gui observer or
   a C++ signal).
5. Give-up after 3 failed hand-overs (`OPEN_TRIES`): each try is a model copy on the window's thread.
