# ai-cad command inventory (FreeCAD 1.1.4 dev app) — measured 2026-12-06

All numbers below come from the live GUI dump (`raw/gui_dump.json`, `raw/groups_dump.json`) and a headless tool dump; nothing is estimated.

## How it was measured
- App: `apps/FreeCAD-dev.app`, started through `humantest/launch2.sh` with an isolated user.cfg/home (runs `inventory_1206b` and `inventory_1206c`). The user add-on folder (`~/Library/Application Support/FreeCAD/v1-1/Mod`, 24 folders) was linked into the isolated home, the same way the earlier `runs/addons` run did.
- One empty document was open. Every workbench in `Gui.listWorkbenches()` was activated in turn, then all commands, toolbars (`QToolBar`s), menus (menu bar walked recursively), docks and status-bar widgets were read.
- **Icon check:** a command's action icon (or, if it has no action, the icon its Pixmap name resolves to) is compared with FreeCAD's "missing icon" placeholder. Results: `ok`, `no_icon` (empty Pixmap), or `broken` (resolves to the placeholder, or the file doesn't exist).
- **Reachability:** `toolbar` means the command is on a visible toolbar in at least one workbench, inside a toolbar dropdown, or on the AutoCAD Feel ribbon. `menu` means it is only in a menu. `toolbar(hidden)` means it is only on a toolbar the workbench defines but hides (Sketcher's edit-mode bars). `none` means it appears in no toolbar or menu in normal (non-edit) mode.
- **Source:** `Std_` commands count as Core. Every other command goes to the workbench whose toolbar or menu definitions list the most commands with the same prefix. If that doesn't decide it, the command goes to the one workbench that lists it, then the workbench whose activation registered it. Last, an add-on icon path names its folder.
- **is_active:** taken with an empty document and nothing selected. Results: True 1103, False 769, not called 255. The 255 commands had no QAction yet; calling `isActive()` on one of them crashed the first run.

## Loading
- **44 workbenches** were listed and **all 44 activated without an exception.** That is 19 built-in, 23 from add-ons, plus our AI Bridge and AutoCAD Feel. Add-on folders: 24. `symbols_library` is a macro/data folder with no workbench, and `3D_Printing_Tools` registers as **ScriptXWorkbench**.
- Report-view errors during activation: one, on OpenSCAD: `OpenSCAD executable not found`.
- Three modal popups appeared during activation and were closed automatically. KiCadStepUp showed two ("check for updates" feature added, and the new preference page), and Manipulator showed one ("check for updates").
- **Crash found (first run):** `Gui.Command.get("Std_Expressions").isActive()` segfaults (`StdCmdExpression::isActive → QAction::setEnabled` on a null action) when the command has no action yet. Crash report: `~/Library/Logs/DiagnosticReports/freecad-2026-12-06-080208.ips`. Anything in our code that calls `isActive()` on every command would crash the same way. The dump only calls it when the command has an action.
- No commands were missing from any ribbon layout: `Ribbon.missing` was empty for BIM, CAM, Draft and PartDesign.

## Totals per workbench / add-on (2127 commands)
"Own toolbar buttons" counts the top-level buttons on that workbench's own visible toolbars while it is active. The shared File/Edit/View/Workbench/Structure/Help/Macro/AI view bars are left out.

| Source | Kind | Commands | Toolbar/ribbon | Menu only | Hidden toolbar only | No toolbar/menu | Icon OK | No icon | Broken icon | Own toolbar buttons |
|---|---|--:|--:|--:|--:|--:|--:|--:|--:|--:|
| FastenersWorkbench | add-on | 238 | 237 | 1 | 0 | 0 | 238 | 0 | 0 | 237 |
| Core (Std) | built-in | 215 | 51 | 133 | 0 | 31 | 171 | 44 | 0 | - |
| WoodworkingWorkbench | add-on | 155 | 144 | 6 | 0 | 5 | 155 | 0 | 0 | 158 |
| BIMWorkbench | built-in | 135 | 66 | 49 | 0 | 20 | 123 | 12 | 0 | 117 |
| SketcherWorkbench | built-in | 135 | 21 | 82 | 13 | 19 | 125 | 10 | 0 | 7 |
| TechDrawWorkbench | built-in | 127 | 87 | 31 | 0 | 9 | 119 | 8 | 0 | 46 |
| KiCadStepUpWB | add-on | 119 | 71 | 26 | 0 | 22 | 104 | 15 | 0 | 76 |
| Lattice2Workbench | add-on | 98 | 78 | 3 | 0 | 17 | 96 | 2 | 0 | 35 |
| FemWorkbench | built-in | 94 | 75 | 6 | 0 | 13 | 94 | 0 | 0 | 65 |
| DraftWorkbench | built-in | 83 | 76 | 6 | 0 | 1 | 83 | 0 | 0 | 66 |
| PartWorkbench | built-in | 73 | 49 | 16 | 0 | 8 | 72 | 0 | 1 | 34 |
| CAMWorkbench | built-in | 56 | 32 | 10 | 0 | 14 | 55 | 1 | 0 | 21 |
| A2plusWorkbench | add-on | 52 | 47 | 2 | 0 | 3 | 52 | 0 | 0 | 47 |
| dodo | add-on | 50 | 44 | 5 | 0 | 1 | 49 | 1 | 0 | 45 |
| CurvesWorkbench | add-on | 45 | 43 | 0 | 0 | 2 | 45 | 0 | 0 | 43 |
| PartDesignWorkbench | built-in | 44 | 27 | 7 | 0 | 10 | 40 | 4 | 0 | 29 |
| MeshWorkbench | built-in | 43 | 32 | 3 | 0 | 8 | 37 | 6 | 0 | 32 |
| ScriptXWorkbench | add-on | 29 | 29 | 0 | 0 | 0 | 29 | 0 | 0 | 29 |
| Silk | add-on | 28 | 28 | 0 | 0 | 0 | 28 | 0 | 0 | 28 |
| AssemblyWorkbench | built-in | 25 | 21 | 1 | 0 | 3 | 25 | 0 | 0 | 19 |
| CablesWorkbench | add-on | 25 | 24 | 0 | 0 | 1 | 25 | 0 | 0 | 26 |
| ExplodedAssembly | add-on | 20 | 15 | 1 | 0 | 4 | 19 | 1 | 0 | 15 |
| SMWorkbench | add-on | 19 | 18 | 0 | 0 | 1 | 19 | 0 | 0 | 18 |
| AutoCADFeelWorkbench | ours | 18 | 15 | 0 | 0 | 3 | 4 | 14 | 0 | 13 |
| OpenSCADWorkbench | built-in | 15 | 5 | 5 | 0 | 5 | 15 | 0 | 0 | 13 |
| RobotWorkbench | built-in | 15 | 10 | 5 | 0 | 0 | 13 | 2 | 0 | 10 |
| SpreadsheetWorkbench | built-in | 15 | 15 | 0 | 0 | 0 | 15 | 0 | 0 | 17 |
| FrameForge | add-on | 14 | 14 | 0 | 0 | 0 | 14 | 0 | 0 | 20 |
| GearWorkbench | add-on | 14 | 14 | 0 | 0 | 0 | 14 | 0 | 0 | 14 |
| ReinforcementWorkbench | add-on | 14 | 14 | 0 | 0 | 0 | 14 | 0 | 0 | 14 |
| GridfinityWorkbench | add-on | 12 | 12 | 0 | 0 | 0 | 12 | 0 | 0 | 12 |
| ManipulatorWB | add-on | 12 | 11 | 1 | 0 | 0 | 12 | 0 | 0 | 11 |
| ReverseEngineeringWorkbench | built-in | 12 | 1 | 11 | 0 | 0 | 1 | 11 | 0 | 1 |
| DefeaturingWB | add-on | 11 | 11 | 0 | 0 | 0 | 11 | 0 | 0 | 11 |
| TestWorkbench | built-in | 11 | 4 | 7 | 0 | 0 | 10 | 1 | 0 | 4 |
| CurvedShapesWB | add-on | 10 | 7 | 3 | 0 | 0 | 10 | 0 | 0 | 7 |
| HistoryWorkbench | add-on | 10 | 8 | 2 | 0 | 0 | 10 | 0 | 0 | 8 |
| ThreadProfileWorkbench | add-on | 9 | 8 | 1 | 0 | 0 | 9 | 0 | 0 | 8 |
| LCInterlockingWorkbench | add-on | 6 | 6 | 0 | 0 | 0 | 6 | 0 | 0 | 6 |
| PCB | add-on | 6 | 1 | 0 | 0 | 5 | 6 | 0 | 0 | 53 |
| PointsWorkbench | built-in | 6 | 6 | 0 | 0 | 0 | 6 | 0 | 0 | 6 |
| SurfaceWorkbench | built-in | 6 | 6 | 0 | 0 | 0 | 6 | 0 | 0 | 6 |
| InspectionWorkbench | built-in | 2 | 0 | 2 | 0 | 0 | 1 | 1 | 0 | 0 |
| MaterialWorkbench | built-in | 1 | 1 | 0 | 0 | 0 | 1 | 0 | 0 | 1 |
| **Total** | | **2127** | **1484** | **425** | **13** | **205** | **1993** | **133** | **1** | |

| Source | Kind | Commands | Toolbar/ribbon | Menu only | Hidden toolbar only | No toolbar/menu | Icon OK | No icon | Broken icon | Own toolbar buttons |
|---|---|--:|--:|--:|--:|--:|--:|--:|--:|--:|
| FastenersWorkbench | add-on | 238 | 237 | 1 | 0 | 0 | 238 | 0 | 0 | 237 |
| Core (Std) | built-in | 215 | 51 | 133 | 0 | 31 | 171 | 44 | 0 | - |
| WoodworkingWorkbench | add-on | 155 | 144 | 6 | 0 | 5 | 155 | 0 | 0 | 158 |
| BIMWorkbench | built-in | 135 | 66 | 49 | 0 | 20 | 123 | 12 | 0 | 117 |
| SketcherWorkbench | built-in | 135 | 21 | 82 | 13 | 19 | 125 | 10 | 0 | 7 |
| TechDrawWorkbench | built-in | 127 | 87 | 31 | 0 | 9 | 119 | 8 | 0 | 46 |
| KiCadStepUpWB | add-on | 119 | 71 | 26 | 0 | 22 | 104 | 15 | 0 | 76 |
| Lattice2Workbench | add-on | 98 | 78 | 3 | 0 | 17 | 96 | 2 | 0 | 35 |
| FemWorkbench | built-in | 94 | 75 | 6 | 0 | 13 | 94 | 0 | 0 | 65 |
| DraftWorkbench | built-in | 83 | 76 | 6 | 0 | 1 | 83 | 0 | 0 | 66 |
| PartWorkbench | built-in | 73 | 49 | 16 | 0 | 8 | 72 | 0 | 1 | 34 |
| CAMWorkbench | built-in | 56 | 32 | 10 | 0 | 14 | 55 | 1 | 0 | 21 |
| A2plusWorkbench | add-on | 52 | 47 | 2 | 0 | 3 | 52 | 0 | 0 | 47 |
| dodo | add-on | 50 | 44 | 5 | 0 | 1 | 49 | 1 | 0 | 45 |
| CurvesWorkbench | add-on | 45 | 43 | 0 | 0 | 2 | 45 | 0 | 0 | 43 |
| PartDesignWorkbench | built-in | 44 | 27 | 7 | 0 | 10 | 40 | 4 | 0 | 29 |
| MeshWorkbench | built-in | 43 | 32 | 3 | 0 | 8 | 37 | 6 | 0 | 32 |
| ScriptXWorkbench | add-on | 29 | 29 | 0 | 0 | 0 | 29 | 0 | 0 | 29 |
| Silk | add-on | 28 | 28 | 0 | 0 | 0 | 28 | 0 | 0 | 28 |
| AssemblyWorkbench | built-in | 25 | 21 | 1 | 0 | 3 | 25 | 0 | 0 | 19 |
| CablesWorkbench | add-on | 25 | 24 | 0 | 0 | 1 | 25 | 0 | 0 | 26 |
| ExplodedAssembly | add-on | 20 | 15 | 1 | 0 | 4 | 19 | 1 | 0 | 15 |
| SMWorkbench | add-on | 19 | 18 | 0 | 0 | 1 | 19 | 0 | 0 | 18 |
| AutoCADFeelWorkbench | ours | 18 | 15 | 0 | 0 | 3 | 4 | 14 | 0 | 13 |
| Kind | Commands | Toolbar/ribbon | Menu only | Hidden toolbar only | No toolbar/menu | No icon | Broken icon |
|---|--:|--:|--:|--:|--:|--:|--:|
| built-in | 1113 | 585 | 374 | 13 | 141 | 100 | 1 |
| add-on | 996 | 884 | 51 | 0 | 61 | 19 | 0 |
| ours | 18 | 15 | 0 | 0 | 3 | 14 | 0 |

- Each command is counted once, under its home workbench. For example, BIM's toolbars show 117 buttons, but many of them are \`Draft_\` commands counted under Draft.
- PCB has 6 commands but 53 toolbar buttons: its toolbar is mostly plain Qt actions, not commands (they are listed under \`non_command_actions\` in toolbars_menus.json).
- AI Bridge has no row because it registers 0 commands.
- Commands with a keyboard shortcut: 374.
- **Broken icon: 1.** `Part_PickCurveNet` points its Pixmap at `Test1`, which doesn't exist and logs `Cannot find icon: Test1`.
- **No icon: 133.** 14 of them sit on a visible toolbar as text-only buttons:
  - 11 AutoCAD Feel commands: Apply, Restore, ToggleRibbon, ToggleSelect, FocusCommandLine, Search, Cycle, SelectPrevious, Osnap, Grid and Ortho. Only Orbit, Pan, PlaceDoor and PlaceWindow have icons.
  - `Std_TreeViewActions`, `Test_Test` and `insertAnyz`.
- **No toolbar or menu (205):** these are mostly reached some other way:
  - context menus, e.g. `Std_Recompute`, `Std_TreeExpand`, `PartDesign_MoveTip`;
  - Sketcher edit mode, e.g. `Sketcher_ConstrainCoincident`, `Sketcher_Copy`;
  - task panels or other commands, e.g. `CAM_ToolBitLoad`, `FEM_MeshClear`;
  - internal or test commands, e.g. `Std_Test1-6`, `Std_TestCmdFuncs`;
  - 23 KiCadStepUp "Demo files" commands, which are its demo files registered as commands;
  - our `ACADFeel_Section` and `ACADFeel_Stairs` (no icon; reached only by the command-line aliases SE/SECTION and ST/STAIRS) and `ACADFeel_PickAdd` (no icon, no alias, no menu or toolbar: only `Gui.runCommand` can reach it).
- **Reachable only from the ribbon:** `ACADFeel_PlaceDoor` and `ACADFeel_PlaceWindow`. The ribbon is **off** in the user's own config (`Mod/AutoCADFeel` has no `Ribbon` key, and `Active`=0), so by default they only show on the AutoCAD Feel toolbar when that workbench is active. They count as "toolbar" above for that reason.
- Toolbar dropdowns: 81 group commands with child actions; children were resolved by CommandName, object name or menu text (`raw/groups_dump.json`).

## Our own UI (not FreeCAD commands)
- **AI Bridge workbench registers no FreeCAD commands.** Its UI is plain Qt:
  - the **AI view** toolbar, shown in all 44 workbenches: Dollhouse (checkable), Walk inside (with a room dropdown) and Open in Blender;
  - the **AI** dock (`AIBridgeChat`, right side, visible);
  - the **AI panel** toggle: View > Panels > AI panel, Ctrl/Cmd+Shift+A, and the "AI" button at the right of the status bar.
- **AutoCAD Feel** adds:
  - 18 commands;
  - the **Command** dock (`AutoCADFeelCommandLine`, bottom, visible);
  - the **AutoCAD** menu (13 entries);
  - the **AutoCAD Feel** toolbar (13 buttons);
  - the optional ribbon. With the ribbon switched on, the dump counted these bound buttons: BIM 61, CAM 36, Draft 40, PartDesign 20 (quick access plus the View tab, used by every other workbench). It also has dropdown buttons. `layouts.py` names 103 distinct commands, 118 counting dropdown children.
- **Docks found:**
  - visible: Model (Tree+Property), Command (AutoCAD Feel), AI;
  - hidden: Selection View, Python Console, Report View, Tasks, BIM Views Manager, and the fasteners "Screw hole calculator" (floating).
- **Context menus were not inventoried.** A right-click sent to the tree with nothing selected opened no menu the dump could capture.

## AI tools (fcad)
- **367 tools** were registered by `server.load_tools()` from 40 modules, with **0 module failures**. 264 change the model and 103 are read-only.
- Biggest modules: parts2 28, bim2 27, extra_wb 25, draft2 23, draft2d 22, app_x 20, viz_mfg 20, elec_io 19, bimx 17, mfg 17, partdesign 17, core 15, geom 14, edit 13, bim 11, elec2 10. Everything else has 7 or fewer.
- See `ai_tools.csv` (name, module, mutates, required args, registry summary, docstring first line).

## Feedback / animation: what exists (read from code)
**What the user sees when clicking a command:**
1. **Native FreeCAD toolbars and menus:** only Qt's own hover/press look. Neither AI Bridge nor AutoCAD Feel adds hover or press feedback to the native toolbars.
2. **AutoCAD Feel ribbon** (`acadfeel/ribbon/widget.py` stylesheet), only while the ribbon is on:
   - button colours for hover (`#3A3A42`), pressed/checked (`#44444E`) and disabled (grey text);
   - buttons copy their FreeCAD action's enabled and checked state through `action.changed` (no polling);
   - the camera buttons, the Finish group and the Tasks panel follow the 200 ms "pulse".
   This covers the 103 commands named in `layouts.py` (118 with dropdown children). That is 3 ribbon workbenches plus the shared View tab. None of it animates; it is state colouring.
3. **AutoCAD Feel pulse** (`acadfeel/pulse.py`):
   - every QAction named after a command is hooked, so menu, toolbar or shortcut use records the command name for the command-line prompt;
   - a 200 ms tick runs only while a command or task dialog is active, plus about 1.6 s after.
   This gives text feedback (prompt and status chips), not animation. It covers every command, but the status-bar chips and keys only install when AutoCAD Feel is **Active**, which is 0 in the user's config.
4. **Status bar:** FreeCAD's own progress bar exists (hidden when idle). We add no progress animation for user commands.

**What the user sees when the AI acts** (`aibridge/showcase.py`, `pipeline.py`, `chat.py`):
- **Watch mode** (`ShowSteps`=1 in the user's config, speed "fast" = 0.4) covers only the **46 tool names in `showcase.COMMANDS`**. 45 of those are registered tools; `ceiling` is in the map but isn't a registered tool. For these tools the user sees:
  - the command echoed in the command line (`AI ▸ WALL …`);
  - a 4 s status-bar message;
  - a simulated cursor gliding to the button;
  - geometry drawn point by point;
  - new objects scaling in, moved objects sliding from their old spot, other edits pulsing once, and deleted objects vanishing.
- **Amber button flash** (`FLASH_CSS`): 31 of the 46 map to a FreeCAD command. The flash goes to the ribbon button, or to a visible toolbar button when the ribbon is off.
  - 25 of them hit a command that is on the ribbon layout.
  - `furniture`, `furnish_from_plan` and `component` → `Arch_Equipment`, which is not on the ribbon, so the flash falls back to a toolbar.
  - **`finish`, `paint` and `palette` → `Arch_SetMaterial`, which is not a registered command in this build, so they never flash a button.**
  - 15 have no button at all: box, cylinder, sphere, extrude, revolve, boolean, fillet, band, delete, set_prop, reshape, python, explode, parts_sheet and block_diagram.
- **The other 322 of the 367 AI tools get no watch-mode animation.** In the window/worker pipeline every applied step still updates the one-line banner over the 3D view (`AI · step N: …`) and is recorded on the Steps timeline. When 3 or more steps are queued (`FAST_FORWARD`), animation is skipped and the banner reads "catching up".
- **AI panel while working:** a 1 s clock updates the elapsed time and phase indicator, Send is disabled, and Approve/Revise are hidden.
- **Walk inside / Dollhouse:** Dollhouse is a checkable button that stays lit while the cut is on. Walk inside is driven by mouse and keys. Neither has a transition animation in the toolbar.

## Files
- `commands.csv`: one row per command: name, source, kind, menu_text, tooltip, pixmap, icon_ok, shortcut, is_active, reachable_via, via_detail, on_ribbon, toolbars, menus.
- `toolbars_menus.json`: per workbench: defined toolbars, visible toolbars with items, hidden toolbars, and full menu trees. Also the ribbon buttons, ribbon layout commands, docks, status-bar widgets, popups closed during the walk, and 398 non-command actions (`[plain]`).
- `ai_tools.csv`: the 367 AI tools.
- `raw/`: the dump scripts (`dump_gui.py`, `dump_groups.py`), raw JSON, `build_reports.py`, `make_table.py`, and the crashed first run (`gui_dump_run1_crashed.json`, built-in workbenches only, used for the built-in list).
