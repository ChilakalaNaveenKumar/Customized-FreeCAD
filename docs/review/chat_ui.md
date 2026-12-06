# Review: chat_ui slice (2026-12-06)

Scope: `AIBridge/aibridge/{chat,view3d,showcase,voice,brief}.py` hunks, `playbooks/*.md`, `prompts/`, tests
`test_chat_rollover.py`, `test_brief.py`, `test_voice.py`, `test_app_x.py`, `gui_*.py`. Read-only. Nothing was run
in FreeCAD. Two things were executed outside FreeCAD: `claude --help` (flag check) and a 10-line offscreen PySide6
script with the app's bundled plain `python` (to settle one Qt question, see "Checked and found fine").
All paths are under `~/workarea/ai-cad/aibridge` unless they start with another folder.

## Verdict

**Changes requested.**
1. With the pipeline on (the default), the AI's `fcad stage` lands in the worker's replay folder, so the window's
   stage bar, Approve buttons, the new 30 s gate and `_stage_follow` never see it. A stage file from 2026-12-05 in
   `chat/pipe/` shows this happened in a real run.
2. The system prompt does carry the "several `cadkg ask` first" rule, but three other sentences in the same prompt
   say only `fcad` may run in Bash, and `core.md` (appended after it) gives a different "every request" method.
3. The new walking code's "model was closed" guard raises instead of guarding; no test in the slice covers the new
   chat behaviour (prompt, launch arguments, gate, stage follow, model constant), and the GUI tests were not run.

## Findings

| # | Severity | file:line | What is wrong | Evidence | Suggested fix |
|---|---|---|---|---|---|
| 1 | MAJOR | `AIBridge/aibridge/tools/review.py:127`, read at `AIBridge/aibridge/chat.py:697`, `:584`, `:594`; routing `AIBridge/aibridge/pipeline.py:403-405` | In pipeline mode `stage` runs in the worker and writes `stage.json` beside the worker's copy of the model, not beside the window's model. The panel reads the window's folder. Result: no stage bar, no Approve / Change buttons, the 30 s gate (`chat.py:739-743`) never starts, `_stage_follow` compares against a file the AI never touches. `core.md:58` tells the AI "The panel waits 30 s; no answer counts as approval", which then never happens. | `stage` is `mutates=False` (`review.py:114-116`) and is not in `GUI_TOOLS` (`pipeline.py:403`: `GUI_TOOLS = ("focus", "focus_area", "present", "camera", ...` has no `stage`), so `worker_call` runs it in the worker (`pipeline.py:508-509`: `if not registry.TOOLS.get(tool, {}).get("mutates") ...: return run(req)`). The worker's document is `PIPE_DIR/model_<pid>.FCStd` (`pipeline.py:1017-1019`), and `replay.replay_dir` derives the folder from `doc.FileName` (`replay.py:154-156`). On disk: `chat/pipe/model_41740.aireplay/stage.json` dated Dec 5 08:18 holds `{"stage": "model", "note": "Plot enlarged to 45'x65' ...", "waiting": false}`; the newest window-side `replays/*/stage.json` is Dec 4 20:14. | Add `stage` to `GUI_TOOLS` (it then runs in the window after the steps before it landed), or have the worker forward the stage with the step stream. Add a pipeline test that sets a stage through the worker port and reads it from the window's `replay_dir`. |
| 2 | MAJOR | `AIBridge/aibridge/chat.py:85-91` vs `:24`, `:28`; `playbooks/core.md:12`, `:15`, `:18-36`, `:80` | The owner's rule is present (`chat.py:85`: `"Ask before you think. On any request that builds or changes more than one thing, your FIRST action, before "` ... `"several `cadkg ask \"<question>\"` Bash calls "`), but the same system prompt contradicts it in four places, and the text appended after it gives a competing first step. | (a) `chat.py:24`: `"You build in the user's open FreeCAD model, only through the `fcad` command in Bash."` (b) `chat.py:28`: `"Work fast. Only `fcad` runs in Bash: ... never python3, bash, sed or which (they are blocked)"`. (c) `core.md:12` and `:15` repeat both: `Only `fcad` runs in Bash.` (d) `core.md:18` `## 1. The method (every request)` starts with `1. **Spec.** A short written spec before any geometry` and never names cadkg; `core.md:80` names `fcad how_to` as the way to look things up (`For anything else, search; don't guess.`). `brief.py:194` builds `sysp = prompt + core() + ...`, so core.md is read after the cadkg paragraph. (e) The per-message suffix `brief.py:157` says `use it rather than calling state/help again`, and `chat.py:28` says "Work fast" while the rule asks for about five calls of up to 300 s each. | State the rule once at the top of both `PROMPT` and `core.md` §1 as step 0, and change the three "only `fcad`" sentences to "`fcad` and `cadkg`". Remove or reword `core.md:80` so `how_to` is the fallback, not a rival. |
| 3 | MAJOR | `AIBridge/aibridge/view3d.py:459`, `:509` | The "model was closed under us" guard cannot work: reading `.Name` of a closed document raises `ReferenceError`, so `key()` raises on every walking key (Esc included, the Escape branch is after line 459) and `stop()` raises half-way (camera, cut, status message and `sync_button()` are skipped). With one model open nothing else calls `stop()` (`_tab` ignores `sw is None`, `view3d.py:442`), so the event filter stays installed on a dead view until another tab is activated. | `view3d.py:459`: `if self.d.Name not in FreeCAD.listDocuments():`; `view3d.py:509`: `alive = self.d is not None and self.d.Name in FreeCAD.listDocuments()` (outside any `try`). FreeCAD invalidates the Python document on close (`cpp/FreeCAD/src/App/Document.cpp:950`: `doc->setInvalid();`) and attribute access then fails (`cpp/FreeCAD/src/Base/PyObjectBase.cpp:308`: `"Cannot access attribute '%s' of deleted object"`). `tests/gui_walk.py:74-78` covers exactly this case but was not run (authors: "gui_*.py only compile-checked"). | Keep the document's name at start (`self.name = self.d.Name`) and test `self.name in FreeCAD.listDocuments()`; wrap the rest of `stop()` so clean-up always completes; stop walking from a document-deleted observer. |
| 4 | MINOR | `AIBridge/aibridge/chat.py:587-613` with `:739-755` | `_stage_follow` writes a gate the AI never asked for (`"waiting": True`), and the 30 s timer then sends "this stage is approved. Go ahead with the next stage." A furniture step added during brief/plan therefore starts the 3D build 30 s later without anyone asking. The first branch also moves a multi-storey job to Review as soon as any wall exists, which skips the per-floor plan approval that `playbooks/residential/plan.md:14` asks for. Only reachable with the pipeline off until finding 1 is fixed; after that it applies everywhere. | `chat.py:606`: `new = {"stage": "design", "note": "finishes and furniture plan", "waiting": True}`; `chat.py:602-603`: `if any(type(getattr(o, "Proxy", None)).__name__ == "_Wall" for o in d.Objects): new = {"stage": "review", ...}`; `chat.py:755`: `self._quick("No answer within %d s, so this stage is approved. ...` | Let `_stage_follow` only move the bar (`waiting: False`), never open a gate. This is also behaviour seeded in code rather than in the prompt (owner's standard). |
| 5 | MINOR | `AIBridge/aibridge/chat.py:739-764`, `:983-984` | Gate edge cases. (a) `sig_of` uses a key that is never written, so two gates with the same stage and note are one gate: after "Change something", the AI's second `stage name=plan waiting=1` gets no countdown. (b) After Stop, `_done` refreshes the stage and a fresh waiting stage starts the countdown, so the AI restarts itself 30 s after the person stopped it. (c) In dev-session mode a manual Approve is followed by the automatic one: the timer is only stopped by `proc`, a hidden button or typed text, and none of these changes in `_to_session`. (d) The countdown is per panel, not per model: with the timer running, switching to another model that is also waiting continues the first model's countdown and approves the second. | (a) `chat.py:984`: `return (st.get("stage"), st.get("note"), st.get("t"))`; `review.py:128` writes only `stage`, `note`, `waiting`. (b) `chat.py:564` `self._busy(False)` then `:577` `self.refresh_steps()`; nothing records that the turn was stopped. (c) `chat.py:750`: `if self.proc is not None or self.b_approve.isHidden() or self.input.toPlainText().strip():`. (d) `chat.py:739`: `... and not self.gate_timer.isActive() and getattr(self, "_gate_for", None) != sig_of(st)`. | Write a time stamp in `stage.json` and use it; stop the gate in `stop()`, `_to_session()` and on a document change. |
| 6 | MINOR | `AIBridge/aibridge/chat.py:130`, `:131`, `:392`; `kg/cadkg_lib/route.py:55` | Model ids. The constant is right (`chat.py:110`: `MODEL = "claude-fable-5-2"`), but: (a) the comment beside the helper model is wrong; (b) two stored preferences silently override the constant, so "Fable everywhere" depends on what is in `user.cfg`; (c) the only other model id reachable from the chat is `sonnet` in `cadkg ask --quick` (allowed by `Bash(cadkg ask *)`, `chat.py:94`). | (a) `chat.py:130`: `# helper work (cadkg ask, later sub-agents) runs on Sonnet unless the HelperModel preference says otherwise` while `chat.py:111`: `HELPER_MODEL = MODEL`. (b) `chat.py:392`: `FreeCAD.ParamGet(PARAM).GetString("Model", "") or MODEL`; `chat.py:131`: `...GetString("HelperModel", "") or HELPER_MODEL`. (c) `kg/cadkg_lib/route.py:55`: `cmd = ["claude", "-p", "--output-format", "json", "--model", "sonnet", "--tools", "",`. No other model id in `AIBridge/`, `client/`, `playbooks/`, `prompts/` (searched for sonnet, opus, haiku, `claude-*`, gemini, gpt). | Fix the comment; decide whether the two preferences may override (if not, drop them); change `route.py:55` to the same constant or remove `--quick`. |
| 7 | MINOR | `AIBridge/aibridge/chat.py:36-37`, `:64-68` vs `playbooks/residential/design_interiors.md:14-16`; `chat.py:59` vs `playbooks/core.md:52-60` | Prompt and playbooks disagree. PROMPT: furnish every room unasked; playbook: place only what was asked. PROMPT: stop after each of five stages; core.md: stop only after spec, plan and furniture plan. | `chat.py:36`: `"...a finished, furnished interior: finishes, furniture and "` / `"fixtures in every room are part of the job, not extras."`; `design_interiors.md:15`: `what the client wants in it, and place only what was asked. Fill rooms on your own only when the client`. `chat.py:59`: `"A new building goes in stages; stop for the user's approval after each"`; `core.md:52`: `Stop for approval only where redoing is expensive:`. | Keep one source for each rule (the playbooks) and cut the duplicate from `PROMPT`. |
| 8 | MINOR | `playbooks/residential/design_interiors.md:14` | Wrong argument use: `fcad look room=<room>` does not show the room. `look` only uses `room` together with `view=inside` (or `view=inside:<room>`); with the default `view=current` it is ignored. | `observe.py:410-416`: `def look(view="current", ... room=None, isolate=False)` ... `view, room = "inside", view.split(":", 1)[1].strip()` ... `return _look_in(view, room, ...)` only for dollhouse/inside. | `fcad look view=inside room=<room>`. |
| 9 | MINOR | `AIBridge/aibridge/brief.py:127-129` with `tools/playbook.py:143-148` | The same playbook is pushed twice: the first message of a chat has no session id, so the choice is not recorded; the second message (now with an id) finds nothing recorded and pushes it again. Several kB of repeated text per chat. Also an unreadable construct and a silent `except Exception: pass` (`brief.py:132-133`). | `brief.py:127`: `pb = playbook.push(text, st, session) if session else (` / `lambda k: k and "Playbook `%s` ..." % (k, playbook._all()[k]["body"].strip()))(` / `playbook.choose(text, st)[0])`; `playbook.py:146`: `if k is None or _last.get(key) == k:`. | Key the memory by document (or by the panel) instead of by session id; write the no-session case as plain code; log the exception. |
| 10 | MINOR | `AIBridge/aibridge/view3d.py:531-534`, `AIBridge/aibridge/tools/review.py:144-150` | `stop_walk` is never called (dead code; its docstring names three callers that do not exist). Because of that, the AI's `present` (the prompt asks for it at the end of every house, `chat.py:78`) runs while the person walks: the dollhouse call is silently refused, the camera is switched to orthographic isometric while walk mode stays on, and the tool reports success. `look view=dollhouse` in the window hits a `KeyError` in the same state (`observe.py:566`: `view3d._state[d.Name]["z"]`). | `grep stop_walk` over `aibridge/` and `addon/`: only the definition. `view3d.py:32-34`: `if _walk is not None and (d is None or d is _walk.d): sync_button(); return None`. | Either call `stop_walk()` from `present` / dollhouse pictures in the window, or delete it and make those tools answer "the person is walking inside" as a ToolFailed. |
| 11 | MINOR | `AIBridge/aibridge/view3d.py:206-220` | If `goto()` raises in `Walk.__init__` (unknown room, a room outline that does not make a face), the dollhouse cut taken off at line 206 is not put back and the open task dialog was already closed at line 209. `Gui.Control.closeDialog()` also closes any task dialog (a sketch or PartDesign edit in progress), not only a Draft command. | `view3d.py:206`: `self.cut = suspend(self.d) if is_dollhouse(self.d) else None`; `:209`: `Gui.Control.closeDialog()`; `:220`: `self.goto(room)`. | Find the standing point first, then change the view; only close the dialog when a Draft command is the active one. |
| 12 | MINOR | `AIBridge/aibridge/view3d.py:283-312` | The list of things that block walking is built once per room/floor and never refreshed, although edits by the AI land while the person walks (`showcase.py:41-42` says so). New walls do not block, removed ones still do. It is built on the GUI thread over every object in the model (`Part.getShape` plus a copy for nested parts); the cost on a large house was not measured. | `view3d.py:286`: `if self._blockers is None:`; reset only at `:270` and `:393`. | Clear `_blockers` when a step lands (replay listener); measure the first build on the 7,600-object house the docstring at `:647` mentions. |
| 13 | MINOR | `AIBridge/aibridge/voice.py:147-149`, `:131`, `:165-166` | Spoken sentences can be taken as a walk command by substring: "go on" walks into a room whose name contains "on" (Balcony, Front Porch). Saying "walk inside" while already walking stops walking but reports "walking in the house". No test covers the new room matching. | `voice.py:147`: `m = re.match(r"^(walk|go|take me|stand|look around)( (inside|into|in|to))? (the )?(?P<room>.+?)( from inside)?$", t)`; `voice.py:131`: `... or next((r for r in rs if w and w in norm(r)), None)`; `voice.py:165-166`: `view3d.walk(arg)` then `return "walking in %s ..."` whatever `walk` returned. | Require a whole-word match (or a minimum length) for the substring case; use the return value of `walk`. |
| 14 | MINOR | `AIBridge/aibridge/view3d.py:646-683` | "Open in Blender" failures never reach the person: the status bar keeps "Opening Blender: the model is being exported in the background..." and errors go to the report view only. `P.prepare()` returning False (worker did not start) is ignored. `pipeline.prepare`'s 300 ms check timer never stops when the worker never becomes ready (timer left running; `pipeline.py:971-981`, other slice's file). | `view3d.py:681`: `P.prepare(d, go)` (result unused); `view3d.py:677`: `FreeCAD.Console.PrintWarning("Open in Blender: %s\n" % r.get("error"))`. | Show failures in the status bar; give `prepare` a time limit. |
| 15 | MINOR | `tests/gui_draft_helpers.py:47-50` | The test writes the person's real Draft preference and leaves it at False whatever it was before. | `:50`: `FreeCAD.ParamGet("User parameter:BaseApp/Preferences/Mod/Draft").SetBool("alwaysShowGrid", False)`. | Read the old value first and put it back in a `finally`. |
| 16 | NIT | `AIBridge/aibridge/chat.py:109` | New hard-coded user path (owner's standard: none). | `KG_DIR = os.path.expanduser("~/workarea/ai-cad/kg")`. Same pattern already at `:21-22`. | Derive from the add-on's own location like `brief.kbsql()` does. |
| 17 | NIT | `AIBridge/aibridge/brief.py:47-50` | The first-clause cut ends two tool lines on "e.g" (`show`, `hide`): the regex splits at "e.g. ". | `brief.py:49`: `s = re.split(r"(?<=[a-z0-9)])[:;.] ", s)[0]`; result for `show`: `Make objects or groups visible (groups/levels include their members), e.g`. | Do not split after `e.g` / `i.e`. |
| 18 | NIT | `AIBridge/aibridge/chat.py:25`, `playbooks/core.md:35`, `playbooks/README.md:95-99`, `prompts/SYSTEM_PROMPT_2026-12-05.md:5` | Stale text. PROMPT says "the full tool list is below" but the list is now first clauses only (`brief.py:194`). core.md: "`fcad batch` will run the graph for you; today, call the tools in graph order" (a promise, not a fact). README still lists `spec`, `check`, `deliver`, `describe`, `playbook`, `repeat_storey` as missing; all six are registered. The prompt snapshot says "lines 23-84" and has no cadkg paragraph (PROMPT is now lines 23-91). | Quoted in the cell to the left; registered tools counted from `@tool(...)` (367). | Update or delete. |
| 19 | NIT | `AIBridge/aibridge/showcase.py:7`, `:730-747`; `AIBridge/aibridge/view3d.py:606` | `import os` sits apart from the other standard imports; `cancel()` repeats the first lines of `after()`; `from PySide import QtWidgets as _qw` re-imports a module `install()` already has. | `showcase.py:735-740` equals `showcase.py:755-760`. | Share one helper; tidy the imports. |

## What this change affects

- `brief.claude_args` (only caller `chat.py:391`): now adds `--include-partial-messages`, `core.md`, the trimmed
  tool list and `session=`. `chat._event` handles the new `stream_event` lines (`chat.py:519-521`). The flags exist
  in the installed CLI 2.1.334 (`--include-partial-messages`, `--tools`, `--effort`, `--setting-sources`,
  `--disable-slash-commands`, `--strict-mcp-config` all listed by `claude --help`). `tests/test_brief.py:46` still
  works with the new signature.
- `brief.for_message` (callers: `claude_args`, `tests/test_brief.py:24,44`): tool choice now goes through
  `kbsql().find_tools` first and falls back to `pick_tools`. `kbsql` keeps one SQLite connection per thread
  (`kb/kbsql.py:46-49`), so the warm-up thread in `chat._warm` is safe for it.
- `chat._child_env` (callers: `send`, `_warm`): PATH now carries `kg/`, and `CADKG_MODEL` is exported; `cadkg`
  reads it at `kg/cadkg_lib/cli.py:247`. The nested `claude -p` that `cadkg ask` starts
  (`kg/cadkg_lib/research.py:69`) inherits this environment, including `AIBRIDGE_PORT`.
- `chat._busy` / `_tick` / `_stream`: the status label is now owned by the 1 s clock while the AI works;
  `voice._handle` also writes the same label (`self.chat.status.setText(...)`), so the two overwrite each other while a
  take runs during a turn (cosmetic).
- `chat._fit` now fits only when the model had no shapes before the turn (`chat.py:369-371`, `:629`). Also used by
  the dev-session path (`chat.py:662`). In pipeline mode `_done` runs when `claude` exits, which can be before the
  last steps land in the window, so the one fit can frame a half-arrived model (not verified, needs the window).
- `view3d.dollhouse` now returns `None` while walking; callers that assume the cut is on afterwards:
  `tools/observe.py:563-566`, `tools/review.py:144`, `showcase.py:647` (the last is unreachable while walking
  because `showcase.enabled()` is False then).
- `view3d.walk(room)` / `_button_dollhouse` are now called by `voice.run_view_command` (`voice.py:165`, `:176`).
- `view3d.install` now patches `draftguitools.gui_snapper.Snapper.off` for the whole app (`view3d.py:614-636`):
  every Draft/BIM command end schedules `pipeline.hide_draft_helpers(grid=False)` 400 ms later.
- `showcase.enabled()` is False in the worker and while walking; caller `showcase.before` (`showcase.py:627`).
  `showcase.cancel` has one caller, `pipeline.py:1173`.
- `tools/review.stage` + pipeline: see finding 1.

## Tests

| Change | Test | Fails if the change is reverted? |
|---|---|---|
| `chat._proc_error` ends the pipeline turn (`chat.py:450-453`) | `tests/test_p0_pipeline_fixes.py:190-204` (real method, stand-in self) | Yes. Skipped (not failed) if the chat module cannot be imported. |
| `showcase.cancel` | `tests/test_p0_pipeline_fixes.py:136` (stand-in button, drawing, pointer) | Yes for the three stand-ins; the real widgets are not exercised. |
| peek undo / save refusal (tool code, other slice) | `tests/test_app_x.py:226-238` through the real bridge | Yes. |
| `brief` launch arguments | `tests/test_brief.py:46-52` | Only for the old flags. Nothing checks `--include-partial-messages`, `core()` in the system prompt, `_first`, the `session=` playbook push, or that `find_tools` (not the fallback) chose the tools: `test_brief.py:24-26` passes either way because `brief.py:141-144` falls back silently. |
| `_harness.finish` added to `test_brief`, `test_chat_rollover`, `test_voice`, `test_app_x` | the authors' four probe scripts (not in the repo) | Not checkable from the repo. |
| Walking (drag, wheel, walls, rooms, tab switch, close) | `tests/gui_walk.py`, `tests/gui_walk2.py` | Real GUI tests with real assertions, but not run (authors: compile-checked only). `gui_walk.py:74-78` should fail on finding 3. They have hard-coded `~/workarea/ai-cad/...` paths and no runner references them. |

Untested changes (no test in the repo touches them): the cadkg paragraph of `PROMPT` and `ALLOWED`
(`chat.py:85-96`); `MODEL` / `HELPER_MODEL` and `CADKG_MODEL` in `_child_env`; `_warm`; the 30 s gate
(`_gate_tick`, `_gate_stop`, `sig_of`); `_stage_mark` / `_stage_follow`; `_tick` / `_stream`; the `_was_empty`
fit rule; `voice._room_named` and the walk sentence pattern (`tests/test_voice.py` has no walk case);
`view3d.sync_button`, `_room_menu`, `_tidy_after_draft`, the new `_safe_blender`; every playbook edit (no test
checks playbook tool names against the registry).

End-to-end: no test starts `claude -p` from the panel or drives the panel as a user. `tests/test_chat_rollover.py`
tests only the pure functions `should_roll` / `recap` / `usage_tokens`.

Vacuous checks: none found in the slice's changed lines.

## Coding standards

- Comment blocks: all new ones are at most 2 lines.
- Swallowed errors without a reason: `brief.py:132-133` (`except Exception: pass` around the playbook push),
  `chat.py:612-613` (`_stage_follow`), `view3d.py:54-55` (`sync_button`), `view3d.py:212-213`, `:507-508`,
  `:514-515`, `:519-520`, `:524-525`, `:332-333` (`free`: a failed distance check counts as "nothing in the way").
- Dead code: `view3d.stop_walk` (finding 10); `st.get("t")` in `chat.sig_of` (finding 5a).
- Hard-coded user paths: `chat.py:109` (new), `tests/gui_walk.py:25`, `tests/gui_walk2.py:42`, `:110`,
  `tests/gui_draft_helpers.py:27` (new files).
- Prompt text and behaviour seeded in code: the diff adds 12 more prompt lines to `chat.PROMPT`
  (`chat.py:80-91`), most of it design guidance that the playbooks also hold (finding 7), and `_stage_follow`
  decides stages in code (finding 4).
- Claims in comments: `brief.py:17` "measured better than pick_tools on the chat eval set" and `chat.py:136`
  "~1 s" give no pointer to the measurement. `brief.py:48` "~10k tokens instead of ~24k" is consistent with what I
  counted from the tool summaries (37,484 characters trimmed vs 90,022 full).
- Wrong comment: `chat.py:130` (finding 6a). Stale module docstring `chat.py:1` still says `fc`.
- Unrelated change mixed in: the undo-limit wording at `chat.py:864-867` and `:910-911` hard-codes "the last 50
  changes" while the number lives in `InitGui.py` (`MaxUndoSize`, 50).

## Authors' claims that do not hold

- `ours_pipeline.md` PIT-P0036 "fixed + tested (stand-in chat object)": holds as written.
- `ours_pipeline.md` PIT-P0034 `showcase.cancel`: holds as written (stand-ins only, and they say so).
- `ours_pipeline.md` OUR-VW-02 "fixed, not run in the window" and `ours_tools_tests.md` "gui_*.py only
  compile-checked": honest, but it means none of the 509 changed lines of `view3d.py` has been executed by a test
  in this phase; finding 3 sits in exactly that code.
- No report in `phase0_results/` covers the larger part of this slice: the cadkg prompt rule, the model constant,
  the 30 s gate, `_stage_follow`, the stream status, `kbsql` tool choice, the voice room command, the walking
  rewrite and the playbook edits have no "what changed / how verified" entry at all.
- `chat.py:202` comment "stage gate: no answer in 30 s = approved" and `core.md:58` "The panel waits 30 s": not
  true with the pipeline on (finding 1).

## Checked and found fine

- `--model` always reaches `claude`: `chat.py:392` passes `MODEL` when the preference is empty; `brief.py:197-198`.
- `_room_menu` (`view3d.py:573`: `menu.addAction(k, lambda r=k: _safe_walk(r))`): I suspected the lambda would
  receive Qt's `checked` flag. With the bundled PySide6 6.8.3 offscreen, `QMenu.addAction(text, callable)` calls
  it with no argument (`r` stays the room name); only `triggered.connect(lambda r=...)` gets `False`. No bug.
- Every `fcad <tool>` named in `playbooks/**`, `prompts/` and `PROMPT` is a registered tool, and every
  `key=value` argument beside one matches the function's parameters, except the two below (script over the
  `@tool` definitions): `playbooks/README.md:99` `export_file expand_links=1` (in the "still missing" list, so
  documented) and `playbooks/mechanical/part.md:18` `params set="hole_sq=31mm; pilot_d=22mm; ..."` (a false hit:
  the names are inside the quoted value).
- `Walk` removes its event filter, stops its spin timer and disconnects from the tab signal in `stop()`
  (`view3d.py:499-508`); `chat._clock` stops in `_busy(False)` on every exit path (`_done`, FailedToStart);
  `gate_timer` stops itself on the next tick when the button is hidden.
- `voice.stop`'s delayed kill is safe after `deleteLater` (`voice.py:297`: `self.proc is p and p.kill()`).

## Could not verify

- Whether `claude` treats a user message that starts with `-` as an option (`brief.py:195`: `args = ["-p", msg,
  ...]`); not tried because it could send a real request.
- What happens to `cadkg ask` children (a nested `claude -p` with a 1,500 s limit, `kg/cadkg_lib/research.py:62`)
  when the person presses Stop: `chat.py:420-422` terminates the parent and kills it after 2 s.
- Whether `Bash(cadkg ask *)` is accepted by the CLI's Bash checker for questions holding quotes, `$` or braces
  (the prompt itself notes at `chat.py:29` that JSON arguments are blocked inline).
- Pause on the GUI thread when walking starts on a large model (finding 12), and the "~1 s" that `_warm` claims
  to remove.
- All behaviour that needs the window: the walking tests, the gate countdown, the stream status line.
- `FreeCAD.ParamGet` and `QProcessEnvironment` used from the warm-up thread (`chat.py:139`); read-only, likely
  fine, not provable by reading.

## Seen outside scope

- `AIBridge/aibridge/voice.py:241` (unchanged line): Speak uses `Ctrl+Shift+Space` application-wide, and the
  project's own add-on gives the same keys to "Focus command line" (`addon/AutoCADFeel/acadfeel/commands.py:100`:
  `accel = "Ctrl+Shift+Space"`). Qt treats two owners of one shortcut as ambiguous.
- `AIBridge/aibridge/chat.py:1061` (unchanged line): `Ctrl+Shift+A` for the AI panel is also Spreadsheet "Set
  Alias" (`cpp/FreeCAD/src/Mod/Spreadsheet/Gui/Command.cpp:887`) and PartDesign "add all edges"
  (`cpp/FreeCAD/src/Mod/PartDesign/Gui/TaskDressUpParameters.cpp:317`).
- `AIBridge/aibridge/chat.py:393` (unchanged line): a new `QProcess(self)` per message is never deleted
  (`_done` only sets `self.proc = None`), so one Qt object per turn stays until the panel dies.
- `kg/cadkg_lib/research.py:69`: the nested `claude -p` has no `--setting-sources`, so each `cadkg ask` loads the
  person's own plugins, hooks and CLAUDE.md (the cost `brief.py:161-162` was written to avoid).
- `kg/cadkg`: header comment says "no model calls"; `ask` calls one.
- `chat/pipe/` is mode 755 on disk (created before the 0700 fix in `ours_pipeline.md` PIT-P0038).
- `AIBridge/aibridge/pipeline.py:957-981`: `prepare()`'s check timer has no stop condition when the worker never
  becomes ready.
