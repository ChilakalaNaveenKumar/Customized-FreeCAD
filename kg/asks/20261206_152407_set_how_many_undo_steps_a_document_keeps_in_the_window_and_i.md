<!-- cadkg ask | 2026-12-06 15:24 | opus | 74 s | $0.56 | 21 turns -->
# set how many undo steps a document keeps, in the window and in the AI's hidden worker

**Answer**: None of our AI tools changes the undo limit. It comes from FreeCAD's preference `User parameter:BaseApp/Preferences/Document` → `MaxUndoSize`, and AIBridge writes it itself at startup: **50** in the window (`UNDO_STEPS`) and **10** in the hidden worker (`WORKER_UNDO_STEPS`), both in `aibridge/server.py`. FreeCAD reads `MaxUndoSize` only when it creates a GUI document, then passes it to `App::Document::setMaxUndoStackSize`. So to change the limit, edit those two constants and also the hard-coded 50 in `AIBridge/InitGui.py`, then restart. A new value applies only to documents opened after that.

**Functions to use**
| What | Signature / call | Where | Headless? |
|---|---|---|---|
| `server.start` (sets the preference per process) | `start(port=None)`; `want = WORKER_UNDO_STEPS if pipeline.WORKER else UNDO_STEPS` → `doc_p.SetInt("MaxUndoSize", want)` | `src/aibridge/AIBridge/aibridge/server.py:190-207` | Runs in both processes. The worker is a full `freecad` with its window hidden (`pipeline.py:754,776`). |
| `UNDO_STEPS` / `WORKER_UNDO_STEPS` constants | `UNDO_STEPS = 50`, `WORKER_UNDO_STEPS = 10` | `server.py:190-191` | — |
| Set at import time in InitGui (window and worker) | `_ud.SetInt("MaxUndoSize", 50)` | `src/aibridge/AIBridge/InitGui.py:78-80` | — |
| Preference by hand | `FreeCAD.ParamGet("User parameter:BaseApp/Preferences/Document").SetInt("MaxUndoSize", 30)` (this is the "Maximum undo/redo steps" box under Preferences → Document) | `src/freecad/Gui/PreferencePages/DlgSettingsDocument.ui:165-178` | — |
| Where FreeCAD applies it | `Gui::Document` constructor: `if UsingUndo: setUndoMode(1); setMaxUndoStackSize(hGrp->GetInt("MaxUndoSize", 20))` | `src/freecad/Gui/Document.cpp:534-541` | **GUI only.** Nothing in `App/` reads `MaxUndoSize`. |
| `App::Document::setMaxUndoStackSize(unsigned int = 20)` / `getMaxUndoStackSize()` | C++ only. The Python `Document` binding offers `UndoMode`, `UndoRedoMemSize` and `UndoCount`, but nothing for the maximum stack size. | `src/freecad/App/Document.cpp:712-720`, `Document.h:502-504`, `DocumentPyImp.cpp:926-944` | — |
| Where the limit is enforced | `commitTransaction`: `if (mUndoTransactions.size() > d->UndoMaxStackSize)` drops the oldest step | `src/freecad/App/Document.cpp:497-502` | — |
| Related AI tool (uses the limit, doesn't set it) | `@tool("undo_steps") undo_steps(n=1, redo=0)`, e.g. `undo_steps n=3` | `src/aibridge/AIBridge/aibridge/tools/elec_io.py:1263-1264` | — |

**How they connect**
1. When the window imports `InitGui.py`, it sets `MaxUndoSize` to 50 (`InitGui.py:78-80`). About 1.5 s later `_start` runs (`InitGui.py:81`), which calls `server.start()`, and that sets 50 again (`server.py:205-207`).
2. When an AI turn starts, `Pipeline.start` copies the window's `user.cfg` to `PIPE_DIR/worker_user.cfg` and launches `freecad -u <cfg> worker_boot.py` with `AIBRIDGE_WORKER=1` (`pipeline.py:764-776`). In the worker, `pipeline.WORKER` is true (`pipeline.py:351`), so `server.start` writes 10 into that copied config only.
3. Any document opened after that (in the worker, through `_pipe_open`) gets a `Gui::Document` that reads `MaxUndoSize` and calls `setMaxUndoStackSize` (`Gui/Document.cpp:540`).
4. Each AI step is one transaction. Once there are more steps than the limit, `commitTransaction` drops the oldest one (`App/Document.cpp:498-501`).
5. The Steps timeline (`replay.py:472-479`) counts against `doc.UndoCount`. If you go further back than undo can reach, it returns `code: "history_gone"`, and `replay_goto ... rebuild=1` rebuilds that step from the record instead (`tools/core.py:666-676`, `chat.py:844`).

**Known bugs / pitfalls**
- **AIBridge overwrites the user's own setting.** Both `InitGui.py:79-80` and `server.py:206-207` reset `MaxUndoSize` on every launch whenever it differs, so a value set under Preferences → Document is lost at the next start.
- **The window's 50 is written in two places.** If you change only `UNDO_STEPS`, documents opened in the first ~1.5 s (after the InitGui import, before `server.start`) still get 50 from `InitGui.py:79`.
- **Documents already open don't change.** The value is read only in the `Gui::Document` constructor (`Gui/Document.cpp:540`), and Python has no setter for it, so you have to close and reopen the document.
- **`UsingUndo=false` leaves the limit at 20.** FreeCAD then skips `setMaxUndoStackSize`. AIBridge turns undo on later with `d.UndoMode = 1` (`registry.py:28-29`, `pipeline.py:1020-1021`, `tools/core.py:92,109`), but the stack keeps the built-in default of 20 (`App/private/DocumentP.h:94`) whatever `MaxUndoSize` says.
- **Without the GUI (`FreeCADCmd`), `MaxUndoSize` is ignored.** No `Gui::Document` is created, so the limit stays 20 and `UndoMode` stays 0.
- **Memory cost.** Each undo step keeps the changed shapes. The code comments give about 4.6 MB per step on a furnished house and about 70 MB per step in the worker on a G+3 building, and say 300 steps held about 0.9 GB (`server.py:189-191`, `InitGui.py:76-77`). That is why the worker is kept at 10.
- **Test side effect.** `test_long_timeline.py:5` writes `MaxUndoSize=5` into whichever preference store is active, so it depends on `-u .testcfg/user.cfg` (`data/modules/aibridge_tests_part_1_2.md:75`).

**Evidence**
- Write-ups: `data/modules/aibridge_AIBridge_aibridge.md:40,58,96`; `data/modules/aibridge_AIBridge_aibridge_tools_part_1_2.md:211-212`; `data/modules/aibridge_tests_part_1_2.md:29,69-75`; `data/entries.jsonl:5`.
- Source I read: `server.py:180-219`, `InitGui.py:60-82`, `pipeline.py:745-778`, `registry.py:24-30`, `replay.py:460-487`, `App/Document.cpp:485-504,688-720`, `App/DocumentPyImp.cpp:926-944`, `Gui/Document.cpp:520-544`, `DlgSettingsDocument.ui:153-178`.

**Not found / unsure**
- There is no AI tool, and no Python call on a document, that sets the undo limit at runtime. Doing that would need a new `@tool` or a C++ or Python binding change.
- I didn't check whether `test_long_timeline` runs with the GUI. Without it, the `MaxUndoSize=5` it sets would have no effect; the test also calls `clearUndos()` to simulate the limit.
- `setUndoLimit(UndoMemSize)` (`App/Document.cpp:707`) only stores a memory value. I didn't confirm whether anything enforces it, so don't rely on it as a step limit.
