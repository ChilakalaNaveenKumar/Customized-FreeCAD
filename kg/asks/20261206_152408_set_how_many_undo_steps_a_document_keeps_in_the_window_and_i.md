<!-- cadkg ask | 2026-12-06 15:24 | sonnet | 76 s | $0.38 | 27 turns -->
# set how many undo steps a document keeps, in the window and in the AI's hidden worker

**Answer**

The undo-step limit is one FreeCAD preference, `User parameter:BaseApp/Preferences/Document` → `MaxUndoSize`. FreeCAD copies it onto each document when the GUI document is created. In the window you can change it in Preferences → General → Document → "Maximum undo/redo steps". AIBridge also forces it to **50** in the window and **10** in the hidden worker, and re-forces it on every start. To change the AI numbers, edit `UNDO_STEPS` and `WORKER_UNDO_STEPS` in `aibridge/server.py` and `InitGui.py`, not the preference.

**Functions to use**

- **`UNDO_STEPS = 50` / `WORKER_UNDO_STEPS = 10`** in `server.py:190-191`. These are the knobs for the AI's numbers.
  - Edit them and restart FreeCAD.
  - Works in the window and in the worker.
- **`server.start(port=None)`** at `server.py:194-207`.
  - It picks `WORKER_UNDO_STEPS` if `pipeline.WORKER` (env `AIBRIDGE_WORKER`) is set, otherwise `UNDO_STEPS`.
  - It writes the choice with `FreeCAD.ParamGet("User parameter:BaseApp/Preferences/Document").SetInt("MaxUndoSize", want)`.
  - It runs from `InitGui._start` about 1.5 s after the GUI comes up (`InitGui.py:19-29, 81`).
- **Import-time duplicate at `InitGui.py:78-80`.**
  - It sets `MaxUndoSize` to 50 if it isn't already 50. It runs in both processes.
  - If you change `UNDO_STEPS`, change this line too.
- **Manual one-liner** (in the window's Python console, or in a macro):
  `FreeCAD.ParamGet("User parameter:BaseApp/Preferences/Document").SetInt("MaxUndoSize", 100)`
  - This only affects documents opened afterwards, and AIBridge resets it to 50 on the next launch.
  - It needs the GUI: only `Gui::Document` reads it.
- **`Gui::Document` constructor** at `Gui/Document.cpp:534-541`.
  - If `UsingUndo` is true (the default), it calls `setUndoMode(1)` and then `setMaxUndoStackSize(hGrp->GetInt("MaxUndoSize", 20))`.
  - This is the only place the preference is read (grep over `src/` found no other).
- **`App::Document::setMaxUndoStackSize(unsigned int)`** at `App/Document.cpp:712`, with getter `getMaxUndoStackSize()` at `:717`.
  - The default is 20 (`private/DocumentP.h:94`).
  - It is **C++ only**: `DocumentPyImp.cpp` exposes `UndoMode` (`:926-935`), `UndoCount` (`:942`) and the undo-memory size getter (`:939`), but no stack-size setter.
  - So headless scripts cannot set the limit per document.
- **Where the limit is enforced** at `App/Document.cpp:498-502`. On commit, when the undo list exceeds `UndoMaxStackSize`, the oldest transaction is deleted.
- **`doc.UndoMode`** (the Python attribute). AIBridge's `registry.doc()` (`registry.py:24-30`) and `pipeline.py:1020-1021` set it to 1 if it is 0.
- **`undo_steps` tool** (`@tool("undo_steps", …, mutates=False)`, `tools/elec_io.py:1263-1282`), signature `undo_steps(n=1, redo=0)`.
  - It does not set the limit. It runs `d.undo()` or `d.redo()` n times and returns `undo_left` and `redo_left`.
  - It refuses with "only N step(s) to undo" if n exceeds `d.UndoCount`, so it shows the effective cap.
  - Example: `rpc("undo_steps", n=2)`
  - It needs an active document, but not the GUI.

**How they connect**

1. FreeCAD starts, either the window or the worker. The worker is launched by `Pipeline.start` as `freecad -u <PIPE_DIR>/worker_user.cfg worker_boot.py` with `AIBRIDGE_WORKER=1` (`pipeline.py:764-776`).
2. `InitGui.py:78-80` runs at import and writes 50 into that process's user config.
3. `InitGui._start` runs 1.5 s later and calls `server.start()`. The worker overwrites the value with 10, the window keeps 50 (`server.py:205-207`).
4. A document is created or opened. `Gui::Document` reads `MaxUndoSize` once and calls `setMaxUndoStackSize` (`Gui/Document.cpp:540`).
5. Every AI tool call is one transaction (`"AI: <tool>"`). Once the count exceeds the limit, the oldest is dropped (`Document.cpp:498-502`).
6. `replay.goto` walks undo/redo while `UndoCount` allows it. Older steps are rebuilt from the recorded action log (`replay.py:472-478`; `test_long_timeline.py` pins this with `MaxUndoSize=5`).

**Known bugs / pitfalls**

- **Read once, not live.** Nothing watches `MaxUndoSize`, so changing it in Preferences or via `SetInt` only affects documents created or opened afterwards (`Gui/Document.cpp:534-541`). To change an open document you must close and reopen it.
- **Your Preferences value does not stick.** AIBridge rewrites it to 50 at every launch (`InitGui.py:79-80`, `server.py:206-207`), so a value set in the dialog is lost on the next start. Edit the constants instead.
- **The worker's setting never reaches the window.** The worker uses a copy of the user config (`pipeline.py:764-766`, comment "its writes stay here"), which is why 10 and 50 can coexist.
- **Two places hold the window's 50.** `InitGui.py:79` hard-codes 50, separate from `UNDO_STEPS` in `server.py:190`. Change one and not the other, and the value flips between the two during start-up.
- **Worker start-up window.** The worker is at 50 from import until `server.start()` runs about 1.5 s later. A document opened in that window would keep 50. I could not confirm whether `worker_boot` opens documents that early.
- **Memory is the reason for the numbers.** The comments say about 4.6 MB per step on a furnished house and about 70 MB per step on a G+3 building (`server.py:189-191`, `InitGui.py:76-77`). The older value of 300 held about 0.9 GB.
- **Headless without a GUI document gives no undo.** `UndoMode` starts at 0 (`DocumentP.h:92`), and the limit is a fixed 20 once undo is on. `registry.doc()` turns it on but cannot change the limit.
- **Other AIBridge copies still say 300.**
  - `Customized-FreeCAD/aibridge`, `aibridge_base` and `aibridge_demo` all have `if GetInt("MaxUndoSize", 20) < 300: SetInt(…, 300)` in `InitGui.py:57-58` and `server.py:161-162`.
  - They don't use the 50/10 split and don't override a user value above 300. Make sure you edit the copy that actually runs.
- **Replay cap.** `replay.goto` returns "undo keeps only the last N changes" when a step is too far back (`replay.py:476-478`). Lowering the limit shortens the part of the timeline that is reachable by undo.

**Evidence**

- **Write-ups:**
  - `aibridge_AIBridge_aibridge.md:40` (import-time 50) and `:58` (`start`, 50/10).
  - `aibridge_AIBridge_aibridge.md:73` and `aibridge_AIBridge_aibridge_tools_part_1_2.md:40, 211-212`.
  - `freecad_App_part_1_6.md:117-118`, `freecad_App_part_6_6.md:119`, `freecad_App_part_2_6.md:50`.
  - `aibridge_tests_part_1_2.md:69-75`.
  - `freecad_Gui_PreferencePages_part_1_2.md:44`.
- **Source read:**
  - `aibridge/AIBridge/aibridge/server.py:180-223`, `InitGui.py:18-82`.
  - `pipeline.py:745-778, 1010-1030`, `registry.py:20-35`.
  - `tools/elec_io.py:1260-1290`, `replay.py:432-482`.
  - `cpp/FreeCAD/src/Gui/Document.cpp:528-545`, `App/Document.cpp:485-509, 675-725`.
  - `App/private/DocumentP.h:92-94`, `App/DocumentPyImp.cpp:926-950`.
  - `Gui/PreferencePages/DlgSettingsDocument.ui:125-187`.
- **Tools:** `./cadkg search`, `./cadkg neighbors setMaxUndoStackSize`, and greps over `ai-cad/` for `MaxUndoSize`, `UNDO_STEPS` and `UndoMode`.

**Not found / unsure**

- **Installed copy.** I could not tell which AIBridge copy is installed. `…/FreeCAD/v1-1/Mod` has no AIBridge folder, so it loads from somewhere else. I read `ai-cad/aibridge/` as the current copy because it matches the write-ups.
- **Worker window.** I did not confirm how the worker's window is hidden. I assumed `Gui::Document` exists there because the worker runs the `bin/freecad` GUI binary. If it were a no-GUI process, the 10 would never be applied.
- **Preferences code.** I did not open `DlgSettingsDocumentImp.cpp` beyond the grep lines (`:88, 124`, plain `onSave`/`onRestore` of the spinbox).
- **Python setter.** I found no Python setter for the stack size and no `setUndoLimit` binding; `setUndoLimit` exists only in C++ (`Document.cpp:707`).
- **Undo memory cap.** `UndoMemSize` is stored and read but I saw no enforcement of it (`Document.cpp:707-710`).
