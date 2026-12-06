# ai-cad architecture map (read from the code, 2026-12-06)

Customised FreeCAD 1.1.4 (`apps/FreeCAD-dev.app`) with an in-app AI. Paths below are relative to
`~/workarea/ai-cad/` unless absolute; `aibridge/…/x.py` means `aibridge/AIBridge/aibridge/x.py`.
**[unconfirmed]** marks things I could not verify from code alone. Nothing here was run in the GUI.

## 1. The pieces

| Piece | Where | What it does |
|---|---|---|
| FreeCAD build | `apps/FreeCAD-dev.app` (built from `cpp/FreeCAD`, 1.1.4) | The app. Its `Resources/Mod/` holds symlinks `AIBridge -> aibridge/AIBridge`, `AutoCADFeel -> addon/AutoCADFeel`; 62 of 70 files touched by our patches carry them in place (see CODE_COUNTS.md). |
| AIBridge add-on | `aibridge/AIBridge/` | `InitGui.py` starts everything 1.5 s after the GUI loop runs: `server.start()`, then (window only) `chat.show()`, `guards.install()`, `view3d.install()`, `opening.install()`, `bimfast.install()`, `guards.install_ifc_guard()`. |
| RPC server | `aibridge/…/server.py` | `QTcpServer` on 127.0.0.1:47800 (next free of 47800–47809 if taken), newline-delimited JSON `{"id","tool","args"}`. Requests are queued and run **one at a time on the Qt main thread**. `dispatch()` validates args against `registry.TOOLS`, calls the tool, then `replay.record()`. Tool modules load lazily on the first call (`registry.ensure()`). |
| Tool registry | `aibridge/…/registry.py` | `@tool(name, summary, mutates=True)`. A mutating call = one FreeCAD transaction `"AI: <name>"`, recompute, a per-call document observer (`_Touched`) and a "left broken?" check on what the call touched; on failure `abortTransaction()` and a result `{ok:false, error, hint}`. After success: wall re-colour (`finish.refresh`) and `render.live_update()`. 367 tools in 40 modules under `tools/`. Arg meanings: module `DOCS` dicts + `tooldocs.py` (served by `fcad help`). Units: `units.py` only. |
| CLI client | `aibridge/client/fcad` (`fc` symlink) | `fcad <tool> k=v …`, `fcad batch`, `fcad tools`, `fcad help`. Socket to `$AIBRIDGE_PORT`; when `AIBRIDGE_PIPE=1` it retries up to 90 s while the worker is starting. `client/mcp_server.py` wraps the same RPC as an MCP stdio server (not used by the chat panel). `client/chat-reply` writes to `chat/outbox.jsonl` (dev connector). |
| Chat panel | `aibridge/…/chat.py` + `brief.py` | Right-side dock: chat, step timeline (play/goto/edit), stage banner, Speak button. Launches `claude -p` per message (section 3). |
| Pipeline (window side) | `aibridge/…/pipeline.py` class `Pipeline` (`PIPE`) | Spawns the hidden worker, copies the model to it, receives finished steps, unpacks them into the window one object per event-loop turn. |
| Hidden worker FreeCAD | same `pipeline.py` (`WORKER=True`), started via `worker_boot.py` | A second full GUI FreeCAD (`bin/freecad -u chat/pipe/worker_user.cfg worker_boot.py`) with its main window hidden and macOS activation policy "accessory" (no Dock icon). It runs the AI's tool calls on its own copy of the model, packs each mutating step to a pickle and hands it to the window. Exits when the window's PID is gone (5 s check, autosaves first). |
| Replay / timeline | `aibridge/…/replay.py` | Every successful mutating call → one line in `steps.jsonl` (+ thumbnail). `goto` walks FreeCAD undo/redo by step; older steps are re-run from the record (`replay_goto rebuild=1`, `replay_apply`, `step_edit`, `step_delete` in `tools/core.py`). Pushes `changed()` notices to the panel (no polling). |
| Watch mode | `aibridge/…/showcase.py` | In the window, before/after each mutating step: command name in the command line, ribbon button flash (AutoCADFeel), animated cursor drawing points, objects animating in. Off in the worker. |
| Knowledge base | `aibridge/kb/` | `knowledge.sqlite` (FTS5 + trigram over capabilities, params, object types/properties, API) searched by `kbsql.py`; legacy pure-Python BM25 over `cards/*.jsonl` in `kb.py` (`how_to` tool and recipe snippets); `reference.sqlite` older unverified material; builders in `kb/gen/` (static source parse, `build_knowledge.py`). |
| Playbooks | `aibridge/playbooks/` | Markdown: `core.md` (always in the system prompt), domain playbooks (residential 8, mechanical 5, electronics 2, general 2, handoff 2) and `codes/` per locale (11). `tools/playbook.py` `choose()` picks one by domain cues + model state; `push()` adds it to a message only when the choice changes for that chat session. Also the `playbook` tool. |
| System prompt | `chat.py` `PROMPT` + `playbooks/core.md` + full tool list | Passed with `--append-system-prompt`. `prompts/SYSTEM_PROMPT_2026-12-05.md` is a saved copy **[unconfirmed whether it is loaded anywhere; no code reference found by me]**. |
| Asset library | `library/` + `library/catalog.sqlite` | Downloaded Poly Haven / ambientCG / FreeCAD-library / MakeHuman people / HDRIs (+ catalogued-only KiCad, bd_warehouse, GitHub). Built by `library/tools/build_catalog.py` and download scripts. Used by `tools/assets.py`. |
| 3D view helpers | `aibridge/…/view3d.py` | "AI view" toolbar: **Dollhouse** (clip plane at chest height, roof/ceilings hidden), **Walk inside** (first-person: drag to look, W/S walk with wall collision, A/D turn, Q/E look up/down, **L turns all the way round**, double-click to go, Esc leaves; room menu), **Open in Blender** (live view). View only, model untouched. I found no separate "around" mode; "around" = the L key 360° turn in Walk **[confirm intent]**. |
| Voice | `aibridge/…/voice.py` + `aibridge/voice/listen.swift` (`listen` binary) | Speak button / Cmd+Shift+Space starts `voice/listen` as a `QProcess`: Apple `SFSpeechRecognizer` + `AVAudioEngine`, streaming JSON lines (status/partial/final/error). Text goes into the chat input; a trailing "…and send" sends it; spoken view commands ("zoom in a bit", "top view") run directly (`view_command`). Recognition is on-device when the recogniser supports it (`requiresOnDeviceRecognition = true` if `supportsOnDeviceRecognition`), otherwise Apple's server. |
| AutoCAD Feel | `addon/AutoCADFeel/` | Separate workbench: command line dock with AutoCAD aliases (`aliases.pgp`), ribbon, window/crossing selection, pan/orbit, Ctrl+K command search, status bar toggles, roofs/openings/stairs helpers. Event-driven since the runtime rework: `pulse.py` ticks 200 ms only while a command runs, one app filter `appfilter.py`. Link to the AI: `server._after_call()` calls `acadfeel.pulse.kick()`; `showcase` flashes ribbon buttons via `acadfeel.bootstrap`. |
| Blender render | `tools/render.py` (`render`, `blender_live`) | Exports the visible model to OBJ+MTL (metres, colour → linear, material hints), writes a Blender script, runs `Blender -b --factory-startup -P render.py -- <json>` (Cycles; EEVEE for live) with timeout 600 s, returns a PNG. `blender_live` keeps a windowed Blender `Popen` that reloads `$TMPDIR/aibridge_live/*` when files change; `live_update()` re-exports 800 ms after each change (debounced). Placed library assets are swapped for their full-detail originals at render time. Blender at `/Applications/Blender.app` or `/opt/homebrew/bin/blender`. |
| Other external helpers | various tools | KiCad `kicad-cli` + Java/Freerouting (`kicad_backend.py`), FreeCAD's own `bin/python` subprocess for build123d/bd_warehouse parts (`mech_lib.py`), PDF/SVG converters (`sheetpage.py`, `draft2.py`, `elec_io.py`, `bim2.py`), `lpstat` printing, `git` (`app_x.py`). All synchronous `subprocess.run` on the calling thread. |
| Test harness | `aibridge/tests/` (headless `freecadcmd`), `addon/test/`, `humantest/` | Headless tests call `server.handle_line` directly; `humantest/` drives the real GUI (launch scripts, `t_*.py` scenarios, separate `cfg-dev`/`cfg-orig` profiles). |

## 2. Picture

```
 USER
  │ types / speaks                                     ┌──────────────── Blender (optional) ─────────────┐
  ▼                                                    │ render: Blender -b (one shot, PNG)              │
┌───────────────────────── WINDOW FreeCAD (pid W) ──┐  │ blender_live: Blender window, reloads OBJ files │
│ Qt main thread                                    │  └───────────────▲─────────────────────────────────┘
│  chat.py dock ─ voice.py ──QProcess──► voice/listen (Swift, speech)   │ OBJ/MTL/json in $TMPDIR/aibridge_live
│  │  brief.py: state + KB tools + recipes + playbook                   │
│  │  (kb/knowledge.sqlite, kb/cards, playbooks/)                       │
│  │                                                                    │
│  ├─QProcess──► claude -p … --resume <session>  (cwd chat/)            │
│  │               └─ Bash: fcad <tool> k=v ──────────┐                 │
│  │                                                  │ TCP JSON        │
│  server.py :47800 ◄──── _pipe_step / _pipe_gui ─────┼──────┐          │
│  Pipeline: unpack step pickles → transaction        │      │          │
│  replay.py → <doc>.aireplay/steps.jsonl + thumbs    │      │          │
│  showcase (watch mode) · view3d · AutoCADFeel       │      │          │
└─────────────┬─────────────────────────────────────┘ │      │          │
              │ saveCopy model_<W>.FCStd + _pipe_open │      │          │
              ▼                                       ▼      │          │
┌──────────── HIDDEN WORKER FreeCAD (AIBRIDGE_WORKER=1) ─────┴──────────┴─┐
│ server.py :<random port>  → registry @tool → FreeCAD doc (AI's copy)    │
│ pipeline.worker_call: Watch → pack() → chat/pipe/<pid>_<seq>.pkl        │
│ view/document tools forwarded to the window (_pipe_gui)                 │
│ autosave every 20 steps → houses/autosave/<label>.FCStd                 │
└─────────────────────────────────────────────────────────────────────────┘
      tools also read: library/catalog.sqlite (+ files), kb/*.sqlite, playbooks/
```

## 3. One chat message, step by step

1. **Send** (`chat.Chat.send`, window main thread). Stops timeline play, discards voice input, echoes the text.
   If `claude` isn't found or the panel is in "session" mode, the text goes to `chat/inbox.jsonl` instead and replies
   are read from `chat/outbox.jsonl` (dev connector for an external Claude Code session).
2. **Session rollover.** If the last call's context exceeded `RolloverTokens` (default 60,000), a new session starts
   with a recap of the last 4 exchanges (600 chars each) prepended.
3. **Brief** (`brief.claude_args` → `for_message`), in-process on the **window's** bridge (`server.handle_line`):
   `fcad state` (≤2,000 chars), one playbook (only if it changed), top 5 tools from `kbsql.find_tools` (fallback
   `pick_tools` / BM25 cards) with their `help`, and 2 recipes. Appended to the user text.
   *Note: the state comes from the window's model, which can lag the worker's by steps still landing.*
4. **Pipeline begin** (`Pipeline.begin`, default `Pipeline=True`): starts the worker if needed (non-blocking),
   starts a 16 ms responsiveness meter, a 300 ms poll until the worker answers `ping`, then `sync()`:
   `saveCopy` → `chat/pipe/model_<pid>.FCStd` → `_pipe_open` (worker closes all docs and opens the copy).
   The child env gets `AIBRIDGE_PORT=<worker port>`, `AIBRIDGE_PIPE=1`.
5. **Launch** `claude -p <msg> --output-format stream-json --verbose --include-partial-messages
   --setting-sources project,local --strict-mcp-config --disable-slash-commands
   --tools Bash,Read,Edit,Write,Grep,Glob,WebSearch,WebFetch --effort high --allowedTools <ALLOWED>
   --disallowedTools Agent --append-system-prompt <PROMPT + core.md + tool list> [--model] [--resume <session>]`
   as a `QProcess`, cwd `chat/`, PATH = `aibridge/client` + login-shell PATH, Python/Qt env vars removed.
   Allowed: `Bash(fcad …)`, ls/mkdir/cat/head/tail/wc, Read/Glob/Grep, WebSearch/WebFetch, Write/Edit under `ai-cad/**`.
6. **Tool calls.** Claude runs `fcad wall …` in Bash → TCP to the worker → `server.handle_line` → `pipeline.worker_call`:
   - not ready yet → `{"code":"starting"}`, `fcad` retries (≤90 s);
   - view/document tools (`focus`, `camera`, `select`, `window_shot`, `new_doc`, `save_doc`…) → wait until the window
     has every step (`_wait_window`), then forwarded to the window (`_pipe_gui`);
   - read-only tools → run in the worker;
   - mutating tools → `Watch` the doc, run through `registry` (one transaction, post-check, auto-undo on failure),
     `pack()` created/changed/deleted objects to `chat/pipe/<pid>_<seq>.pkl`, notify the window (`_pipe_step`),
     autosave every 20 steps.
7. **Window lands the step** (`Pipeline.take` → `run_one` on a 0 ms `QTimer`): opens transaction `"AI: <tool>"`,
   unpacks one object per event-loop turn with `processEvents` every 40 ms (100 ms when ≥3 steps queued = fast-forward,
   no animation/thumbnails), commits, records the step in `replay` (timeline + thumbnail), banner text,
   showcase animation, `render.live_update()`. Deletes the pickle.
8. **Streaming UI.** `chat._read/_event` parse stream-json: session id, partial text, tool lines, context tokens.
9. **Turn end** (`_done` → `Pipeline.end_turn`): worker autosave requested on a background thread; when the queue is
   empty `finish_turn()`: flush, stop meter (logged to `chat/pipe/meter.log`), clear banner, hide Draft helpers, copy
   the `.aireplay` timeline next to the autosave (background thread), `resources.check()` (RAM/disk warnings).
   Storey/site merged shapes are recomputed only when the model is saved.

## 4. Processes and threads

| Process | Started by | Lifetime | Threads (ours) |
|---|---|---|---|
| Window FreeCAD (`FreeCAD-dev.app/.../bin/freecad`) | user | session | Qt main thread runs server, tools, pipeline applier, chat, replay, showcase, view3d, AutoCADFeel. Short-lived daemon threads: `chat._warm` (login PATH + KB indexes, once), `Pipeline.end_turn` autosave request, `_history_to_autosave` copy, `view3d._safe_blender` RPC to the worker. |
| Worker FreeCAD (same binary, hidden) | `Pipeline.start` (`subprocess.Popen`, `OMP_NUM_THREADS=2`, log `chat/pipe/worker.log`) | from first AI turn until window exits or `_pipe_quit` | Qt main thread (server + tools); 5 s parent-alive `QTimer`. |
| `claude` CLI | `QProcess` per message | one turn | (its own) spawns `fcad` per Bash call |
| `fcad` (python3 -I) | claude's Bash | one call | — |
| `voice/listen` | `QProcess` on Speak | while listening | — |
| Blender `-b` | `render` tool, `subprocess.run` (blocks the calling FreeCAD's main thread, ≤600 s) | one render | — |
| Blender live window | `blender_live`, `Popen` (in the worker when piped) | until closed | — |
| kicad-cli / Java Freerouting / FreeCAD `bin/python` (build123d) / pdf converters / `ps`, `vm_stat`, `sysctl` | individual tools, `subprocess.run` | one call | — |
| `ThreadPoolExecutor(max_workers=4)` | inside one `app_x.py` tool | one call | 4 worker threads |

Upstream FreeCAD/OCCT/Coin threads are not listed. Third-party add-ons and AutoCADFeel also load in the worker:
AutoCADFeel's `InitGui.py` has no `AIBRIDGE_WORKER` check **[unconfirmed what it does with a hidden window]**.

## 5. Where state lives

| State | Where | Format |
|---|---|---|
| The model | user's `.FCStd`; worker copy `chat/pipe/model_<pid>.FCStd` | FCStd (zip) |
| AI's autosave | `houses/autosave/<doc label>.FCStd` (every 20 worker steps, at turn end, on quit, when the window dies) + timeline copy beside it | FCStd + folder |
| Step timeline | `<file>.aireplay/` next to a saved FCStd, else `replays/<DocName>-<token>/`: `steps.jsonl`, `thumbs/NNNN.png`, `pending.json`, `state.json`, `idmap.json`, `stage.json`; `*.saved` snapshot written on save, restored on open | JSONL/JSON/PNG |
| Steps in flight | `chat/pipe/<worker pid>_<seq>.pkl` (deleted once applied; stale ones cleaned by `clean_stale()`) | pickle |
| Worker prefs/log | `chat/pipe/worker_user.cfg` (copy of the user's), `worker.log`, `meter.log` | |
| Chat | claude session id in memory (`Chat.session`), history per doc in memory; Claude Code's own session store **[location not checked]**; dev connector `chat/inbox.jsonl`, `chat/outbox.jsonl` | JSONL |
| Knowledge | `aibridge/kb/knowledge.sqlite`, `reference.sqlite`, `cards/*.jsonl` | SQLite FTS5/trigram, JSONL |
| Playbooks / prompt | `aibridge/playbooks/**.md`, `chat.py PROMPT` | Markdown / code |
| Asset catalogue | `library/catalog.sqlite` + files under `library/<source>/`; ambientCG zips unpacked once to `library/ambientcg/unpacked/` | SQLite FTS5 |
| Placed asset | an `App::Part` "Asset" in the doc with properties `AIKind`, `AIAsset`, `AIAssetFile`, `AIAssetShift`, `AIAssetScale`, `AILicence`; grouped under "People" or "Furniture" | in FCStd |
| Spec / stage | `spec` tool stores the spec in the document's meta key `AISpec` (via `finish._meta`); `stage` writes `stage.json` in the replay folder | |
| Preferences | FreeCAD user.cfg: `Mod/AIBridge` (Port, Model, Pipeline, RolloverTokens, ShowSteps…), `Document/MaxUndoSize`, `View/UseVBO`/`RenderCache` (perf; user values backed up to `aibridge_perf_backup.json` next to the active user.cfg, so the worker's copy lands in `chat/pipe/`) | XML |
| Live Blender scene | `$TMPDIR/aibridge_live/` (OBJ, MTL, textures.json, rmats.json, assets.json, live.py) | files |

## 6. Memory and undo settings

- `MaxUndoSize` = **50** in the window (set in `InitGui.py` at import and in `server.start`), **10** in the worker
  (`WORKER_UNDO_STEPS`; comment: ~70 MB per step on a G+3 building). Timeline steps further back than undo are
  rebuilt from the record.
- Every AI step forces `UndoMode=1` on its document.
- `resources.py`: warns when available RAM < 2 GB, FreeCAD (window + worker RSS) > 45% of RAM, or free disk < 10 GB;
  checked at turn start/end and after opening a file, never on a timer.
- Worker runs with `OMP_NUM_THREADS=2`; tests use `OMP_NUM_THREADS=1` and a file lock (`.fc_test.lock`).
- `perf_settings`: `UseVBO=True`, `RenderCache=2`, applied once where the user has no value; `restore` puts back theirs.
- Registry keeps a capped shape-validity cache; roof observer tracks only roofs being made (runtime rework).
- Chat context: session rolls over above 60,000 context tokens.

## 7. Knowledge base, playbooks and assets in use

- **Before the model starts**: tool list (all 367, first line each) in the cached system prompt; per message the
  panel pushes state, ≤5 tool helps, ≤2 recipes and at most one playbook.
- **During the turn**: the AI can call `how_to` (BM25 over cards), `playbook name=…`, `fcad help`, `asset_find`.
- **Asset placement**: `asset_find` (FTS over `item_fts`, `downloaded=1` by default) → `asset_place asset=<id> room=…|at=…
  facing=… height=…` loads a light copy into an `App::Part` at the room centre (or point) on the floor top, records the
  original file and scale as properties, groups it; `render`/`blender_live` load the full-detail original at the same
  spot. `material_apply` maps texture folders onto faces; `render_env` uses HDRIs.

## 8. Not confirmed / caveats

- Whether `prompts/SYSTEM_PROMPT_2026-12-05.md` is read by any code (I found the prompt only in `chat.py`).
- Speech falls back to Apple's server recognition when on-device isn't supported for the locale.
- AutoCADFeel behaviour inside the hidden worker.
- Claude Code session storage location for `--resume`.
- `freecad-patches` applying to the 1.1.4 tag (they were made on a main snapshot; the app carries them in place).
- Runtime tool count: 367 is static (AST) and matches `knowledge.sqlite`; I did not start FreeCAD to read
  `registry.TOOLS`. A module that fails to import at run time would lower the live count (`load_tools` skips it).
- Thread list covers our code (grep for `threading`, `concurrent.futures`, `QThread`, `QProcess`, `subprocess`);
  FreeCAD/Qt internals not listed.
