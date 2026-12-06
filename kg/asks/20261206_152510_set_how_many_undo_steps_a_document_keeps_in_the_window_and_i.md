<!-- cadkg ask | 2026-12-06 15:25 | haiku | 138 s | $0.06 | 40 turns -->
# set how many undo steps a document keeps, in the window and in the AI's hidden worker

**Answer**: The number of undo steps a document keeps is FreeCAD's `User parameter:BaseApp/Preferences/Document` → `MaxUndoSize` (default 20). FreeCAD reads it only when it creates a document's GUI object, so a change does not reach documents that are already open. AIBridge sets it to 50 in the window and 10 in the hidden worker, from `UNDO_STEPS` and `WORKER_UNDO_STEPS` in `server.py:190-191`. To change the limit, edit those constants (or the preference) and restart, or open a new document. No AI tool changes it.

**Functions to use**

1. **`UNDO_STEPS = 50` / `WORKER_UNDO_STEPS = 10`** (constants, `aibridge/AIBridge/aibridge/server.py:190-191`). These are the knobs for the window and the worker. Not headless: they only take effect inside FreeCAD.
2. **`server.start()`**, no arguments (`server.py:194-207`). It writes `MaxUndoSize` for the current process: `WORKER_UNDO_STEPS` if `pipeline.WORKER`, else `UNDO_STEPS` (`server.py:205-207`). Called from `InitGui._start` (`InitGui.py:27-29`). Not an AI `@tool`.
3. **`FreeCAD.ParamGet("User parameter:BaseApp/Preferences/Document").SetInt("MaxUndoSize", 50)`**. This is the preference FreeCAD reads (`Gui/Document.cpp:534-540`). The preference page spin box is `DlgSettingsDocument.ui:169-183` (label "Maximum undo/redo steps", default 20). The write works headless, but nothing reads it there because no `Gui::Document` exists.
4. **`App::Document::setMaxUndoStackSize(unsigned int)`** (`cpp/FreeCAD/src/App/Document.h:502`, `Document.cpp:712-715`), with getter `getMaxUndoStackSize()` (`Document.cpp:717-720`). C++ only: `Document.pyi` has no setter. Its only caller is `Gui/Document.cpp:540`. The KG `neighbors` lookup agrees: it shows only `contains` and `member_of` edges, no callers.
5. **`Document.UndoMode`** (read/write, 0 or 1), `DocumentPyImp.cpp:926-935`. Works headless. `aibridge.registry.doc()` forces it to 1 (`registry.py:24-30`). This turns undo on or off; it does not set the count.
6. **`Document.UndoCount`** and **`Document.clearUndos()`**, declared in `Document.pyi:37-38` and `:293-295`. Read the number of available undos, or clear them.

**How they connect**

1. Window start: `InitGui.py:78-80` sets `MaxUndoSize` to 50 at import time. A 1.5 s timer (`InitGui.py:81`) then calls `_start` → `server.start()`, which sets the window value (`server.py:205-207`).
2. The window spawns the worker (`pipeline.py:754-776`) with `AIBRIDGE_WORKER=1` and its own config copy (`pipeline.py:764-766`). `pipeline.WORKER` is true there (`pipeline.py:351`), so `server.start()` sets 10.
3. A document is created or opened: `registry.doc()` (`registry.py:24-30`) or `openDocument` in the worker (`pipeline.py:537-538`). The `Gui::Document` constructor reads `UsingUndo`, calls `setUndoMode(1)`, and calls `setMaxUndoStackSize(MaxUndoSize)` (`Gui/Document.cpp:534-541`).
4. Each commit pushes the transaction and, if the stack is over the limit, deletes the oldest one (`App/Document.cpp:491-502`).
5. Steps older than the limit cannot be undone. The timeline rebuilds them from the recorded steps (`chat.py:845-848`, `chat.py:887-895`).

**Known bugs / pitfalls**

- The limit is read only when a document is created (`Gui/Document.cpp:537-540`). Changing the preference at runtime does not change open documents.
- `InitGui.py:79-80` overwrites the user's own `MaxUndoSize` with 50 on every launch.
- Headless (no GUI), the preference is ignored and the limit stays at 20 (`App/private/DocumentP.h:94`). Undo is also off there by default (`DocumentP.h:92`; `freecad_App_part_1_6.md:118`). The tests set `UndoMode` by hand (`aibridge/tests/test_pipeline.py:47`).
- `setUndoMode(0)` clears the whole stack (`App/Document.cpp:688-692`).
- The byte-based `setUndoLimit` (`Document.cpp:707-710`) has no caller in the FreeCAD source tree I searched. `UndoRedoMemSize` reads `UndoMemSize` (`Document.cpp:702-704`), so it probably always reads 0.
- `chat.py:891` hard-codes "the last 50 changes" in the rebuild prompt. It will be wrong if `UNDO_STEPS` changes.
- Sibling copies use a different floor of 300: `Customized-FreeCAD/aibridge/AIBridge/InitGui.py:57-58` and `.../aibridge/server.py:161-162`, plus `aibridge_base/` and `aibridge_demo/`. I could not confirm which copy the running FreeCAD loads. AIBridge is not in the FreeCAD `Mod` folder listing.

**Evidence**

- Write-ups: `freecad_App_part_6_6.md` ("Undo / redo transactions", "Document internals"); `freecad_App_part_1_6.md:117-118`; `freecad_App_part_2_6.md:50`; `aibridge_AIBridge_aibridge.md:40, 58, 73`; `aibridge_AIBridge_aibridge_tools_part_1_2.md:40`; `aibridge_tests_part_1_2.md:69-75`.
- Source read directly: `InitGui.py:20-81`; `server.py:189-207`; `pipeline.py:562-580, 737-778, 1014-1022`; `registry.py:14-33`; `chat.py:884-895`; `tools/script.py:70-83`; `App/Document.cpp:480-510, 686-720`; `Gui/Document.cpp:528-544`; `DlgSettingsDocument.ui:130-186`; `Document.pyi:31-38, 281-295`.
- KG: `./cadkg neighbors setMaxUndoStackSize`, `./cadkg neighbors start`, `./cadkg search "undo limit MaxUndoSize worker"`.

**Not found / unsure**

- No AI tool (`@tool`) sets the limit. I checked the aibridge tree for `MaxUndo`, `UNDO_STEPS` and `setMaxUndo`; the only hits were the startup code, tests and the chat text.
- I did not confirm that no document opens before the 1.5 s timer (`InitGui.py:81`). Any document opened earlier keeps 20.
- I did not confirm which AIBridge copy FreeCAD loads (see the sibling-copies pitfall above).
- The `setUndoLimit` and `UndoRedoMemSize` conclusions come from grep and the KG neighbors lookup, not from running the code.
