# ai-cad issue resolution plan (2026-12-06)

Build: FreeCAD 1.1.4 (macOS arm64) + 24 add-ons + AIBridge + AutoCADFeel. We own every bug in this build, including FreeCAD core and add-on code. Planning only: no source edited, nothing committed, no GUI started.

Files: `issues_unified.csv` (one row per unified issue), `workstreams.csv`, `scripts/` (s00 fetch bodies, s01 load, s02 map + cross-match, s03 triage/select/group, s04 this file), `data/` (intermediate JSONL, `xmatch.csv` GitHub-vs-pitfall candidate pairs, `gh_open_refresh.json`), `bodies/` (55 fetched issue bodies).

All counts below come from the scripts. Effort figures are estimates (S=0.5 d, M=2 d, L=6 d per issue), not measurements.

## 1. Summary counts

| Step | Count |
|---|--:|
| GitHub open issues (refreshed with `gh` 2026-12-06; 51 new since 12-02, 20 closed since and dropped) | 3567 |
| cadkg pitfalls (entries.jsonl type=pitfall) | 1886 |
| Our ISSUES list (inventory_2026-12-06/issues.csv) | 105 |
| **Total in** | **5558** |
| Merged as duplicates (pitfall into our KG-xx row: 33; GitHub into our row: 9; pitfall into GitHub row: 3) | 45 |
| **Unified issues** | **5513** |
| **Selected target set** | **1113** |

Excluded, by reason:

| Reason | Count |
|---|--:|
| medium relevance, priority score below 9.0 | 1722 |
| feature request far from our use | 1507 |
| low relevance | 657 |
| not relevant | 401 |
| code quality only, medium relevance | 70 |
| already fixed | 22 |
| test-only noise | 21 |

Selected, by source / phase / type / fix layer:

| | |
|---|---|
| source | PIT 534, GH 480, OUR 99 |
| phase | P0 148, P1 402, P2 409, P3 148, P4 6 |
| type | wrong-result 440, crash 238, data-loss 185, ux 153, memory 49, performance 18, security 16, process 6, missing-feature 6, test-harness 2 |
| layer | FreeCAD-C++ 560, FreeCAD-Python 338, add-on 114, ours 101 |
| relevance | high 649, medium 379, low 85 |
| confirmed | code-read 455, upstream-confirmed 306, reported 247, our-build 105 |
| status | open 1106, fixed-unverified 7 |

Already fixed and excluded: 22 rows (16 GitHub, 6 ours). The GitHub numbers handled by our 4 patches or config (qa/github_fixes.md, some merged into our rows: 34752 guard, 33854, 27982, 32483, 18727, 31835, 29259, 21495, 34380, 28368, 31879, 32130, 30773 (src only), 27647, 24929 (mitigated), 34731, 26248, 24880, 31637, 34675) and our rows marked fixed. Rows marked `fixed-unverified` stay in the set (they still need a GUI check): BIM-04/#34752 (Python guard only; the C++ root is still open and is in the top 50), STAB-05, VW-01, AI-07, AI-08, STAB-03, UP-05/#34675.

De-duplication was conservative. Our KG-xx rows were written from cadkg pitfalls: 27 rows matched by TF-IDF and confirmed by reading both. GitHub vs pitfall: 59 candidate pairs (`data/xmatch.csv`, score >= 0.25 within the same subsystem); only 4 were the same bug on reading (#34675/P0206, #22535/P0097, #34416/P1154, #33020/P0541). The rest share vocabulary, not cause. GitHub issues cited in our evidence stay separate rows and are linked in the `related` column. Most GitHub reports and code-read pitfalls describe different bugs.

## 2. Triage rules (as coded in scripts/s03_triage.py)

**Mapping.** GitHub issue to subsystem: `Mod: X` label, else title prefix (`BIM:`, `Core:` ...), else topic/file-format label, else title keyword. Subsystem to cadkg modules: TF-IDF over the 390 module write-ups (summary, functionality names, symbols, file names) inside the subsystem prefix, plus exact identifier hits (symbols/file stems used by at most 3 modules); top 2 modules kept. Files: only when a file name or a distinctive stem appears in the title/body (774 bodies from earlier dumps + 55 fetched now).

**Relevance** (high / medium / low / none):
- high: BIM, IFC, Draft, DXF/DWG, SVG, Units, our code (AIBridge, AutoCADFeel), Show; any macOS issue; core issues about undo, save/recovery, units, links, tree/property editor, selection, copy/paste, recompute, crash.
- medium: Part, PartDesign, Sketcher, TechDraw, Gui, App/Base, Import (STEP/OBJ/glTF), Mesh, Material, Measure, Spreadsheet, Start, Tux, add-ons our tools call (Reinforcement, fasteners, gears, sheetmetal, Cables, FrameForge, pcb, kicadStepUp, Silk, dodo, Curves, lattice2, woodworking, Gridfinity, ThreadProfile, CurvedShapes, Defeaturing, A2plus, LCInterlocking). TechDraw goes up to high when the title is about pages, export, PDF/SVG/DXF, templates, dimensions, annotations, hatches, scale or ArchView/DraftView.
- low: Assembly, FEM, CAM, Robot, OpenSCAD, Surface, Points, ReverseEngineering, Inspection, Cloud, JtReader, PMI, AddonManager, HistoryWorkbench, ExplodedAssembly, 3D_Printing_Tools, Web, Sandbox, TemplatePyMod.
- none: packaging/build, docs/translation/website, upstream test code, issues labelled or titled only for Windows/Linux/Wayland/Flatpak/AppImage or 3Dconnexion/tablet hardware.
- Modifiers: feature requests go one step down (and one more if an add-on already provides it); pitfalls that mention our AI/headless worker/freecadcmd go one step up; code-quality-only pitfalls go one step down.

**Type** (first match wins): test-only (upstream test modules) > security (eval/exec/pickle/crafted/allowlist) > crash (`Type: Crash` label, crash/segfault/abort/freeze/hang/deadlock/null deref) > data loss (lost/loses/discard/overwrite/corrupt/not saved/deletes) > memory (leak/refcount/RAM) > missing feature (`Type: Feature`, 'add option', 'support for') > performance > code quality > UX (UI words) > wrong result. Our own rows were typed by hand.

**Fix layer:** ours (aibridge/, addon/AutoCADFeel) > add-on (addons/) > FreeCAD-Python or FreeCAD-C++ by the extensions of the cited files, else by the Python share of the mapped module's files (>= 50% -> Python). C++ means a rebuild.

**Size:** our rows: blocker L, major M, minor S. Pitfalls: S when <= 2 files and a short description, M otherwise, L when the text says solver/toponaming/redesign/OCC. GitHub: S for `Good first issue`; L for features, OCC/GCS/toponaming labels, `Requires: UI/UX review` or >= 20 comments; M otherwise.

**Status / confirmed:** already-fixed from qa/github_fixes.md + patch files + our list; `our-build` when reproduced in our build (our list says verified/measured, the pitfall says reproduced/probed/confirmed, or the issue is in github_fixes.md); `upstream-confirmed` for `Status: Confirmed`; `code-read` for pitfalls found by reading code; `reported` otherwise.

**Priority score** = type weight (crash/data loss 5, security 4.5, memory 4, wrong result 3, performance 2.5, UX 2, feature 1.5) x relevance (3/2/1) + confirmation (our-build 2, upstream 1) + log(1 + reactions + comments/3) + size (S +1, L -1) + 0.5 if fixable without rebuild + our severity (blocker 4, major 2) - 3 if fixed-unverified.

**Selection.** Exclude already-fixed, relevance none, test-only. Include every one of our rows; every crash, data loss and security issue at any relevance (except none); memory at high/medium; everything high except code-quality-only; medium bugs (wrong result, UX, performance) only with score >= 9. Exclude medium code quality, features below high, and everything else low. Taking every high and medium bug literally gives 2834 issues; the score cut-off on medium bugs brings it to 1113, near the ~1,000 target. The 1722 medium-relevance bugs below the cut-off are the backlog after this plan.

**Phase:** P0 = our blockers, WS01 (AI pipeline) and WS02 (security), crash/data loss/memory/security with high relevance or medium relevance reproduced in our build, plus the verification prerequisites (KG-01, KG-02, REPO-02). P1 = remaining medium-relevance severe issues and everything in a shared-root-cause workstream. P2 = other high-relevance issues. P3 = medium and low leftovers (incl. low-relevance crashes). P4 = selected feature requests.

## 3. Workstreams

Shared-root-cause groups first (one change closes many issues), then cross-cutting themes, platform, and subsystem groups. Counts are selected issues. Effort is an estimate from issue sizes.

| WS | Name | Kind | Issues | P0 | P1 | P2 | P3+P4 | C++ rebuild | Effort (d, est.) |
|---|---|---|--:|--:|--:|--:|--:|--:|--:|
| WS01 | AI worker pipeline: memory, undo size, freezes, session state | shared-root-cause | 20 | 20 | 0 | 0 | 0 | 2 | 51 |
| WS02 | Security: code execution from file data (eval/exec/pickle, restore allowlist) | shared-root-cause | 12 | 12 | 0 | 0 | 0 | 4 | 10 |
| WS03 | Headless worker blockers: GUI-only code paths in App/feature code | shared-root-cause | 79 | 14 | 65 | 0 | 0 | 17 | 80 |
| WS04 | PySide6 / Qt6 API breakages (enums, exec_, removed classes) | shared-root-cause | 8 | 3 | 5 | 0 | 0 | 3 | 10 |
| WS05 | FreeCAD 1.0/1.1 API renames and migrations (AttachmentSupport, Part.Surface, Path->CAM, ...) | shared-root-cause | 24 | 3 | 20 | 0 | 1 | 5 | 22 |
| WS06 | Python 3 / numpy / bundled-dependency rot (Py2 idioms, numpy.int, IfcOpenShell 0.8, SQLAlchemy) | shared-root-cause | 4 | 0 | 4 | 0 | 0 | 0 | 5 |
| WS07 | Undo/transaction integrity (commit on error, missing transactions, undo vs saved flag) | shared-root-cause | 29 | 3 | 24 | 0 | 2 | 18 | 38 |
| WS08 | Units and quantity parsing/display | shared-root-cause | 40 | 5 | 34 | 0 | 1 | 22 | 62 |
| WS09 | Memory leaks and Python refcounting in C++ bindings | shared-root-cause | 48 | 9 | 36 | 0 | 3 | 46 | 42 |
| WS10 | C++ crash hardening: null derefs, unchecked casts/indices, front() on empty | shared-root-cause | 24 | 2 | 14 | 0 | 8 | 24 | 18 |
| WS11 | File save/restore, recovery, backups, document integrity | cross-cutting theme | 67 | 16 | 25 | 21 | 5 | 46 | 128 |
| WS12 | Recompute, expressions and dependency loops | cross-cutting theme | 35 | 4 | 12 | 16 | 3 | 22 | 66 |
| WS13 | Links, groups and containers (App::Link, GeoFeatureGroup, App::Part, Body) | cross-cutting theme | 46 | 7 | 4 | 34 | 1 | 24 | 77 |
| WS14 | Selection, picking and snapping | cross-cutting theme | 41 | 0 | 6 | 31 | 4 | 26 | 69 |
| WS15 | Docks, tree view, property editor, task panels, overlay | cross-cutting theme | 25 | 3 | 3 | 18 | 1 | 20 | 52 |
| WS16 | Preferences and settings persistence | cross-cutting theme | 4 | 1 | 2 | 1 | 0 | 4 | 5 |
| WS17 | Commands, shortcuts, toolbars, menus, workbench switching | cross-cutting theme | 10 | 2 | 4 | 4 | 0 | 5 | 25 |
| WS18 | 3D view: navigation, camera, rendering, Coin, clipping, draw styles | cross-cutting theme | 17 | 2 | 6 | 6 | 3 | 9 | 24 |
| WS19 | Themes, stylesheets, icons, fonts, HiDPI, translations in UI | cross-cutting theme | 2 | 2 | 0 | 0 | 0 | 2 | 8 |
| WS20 | macOS platform: Qt 6.8 crashes, Finder/LaunchServices, menus, trackpad, accessibility | platform | 30 | 8 | 1 | 18 | 3 | 25 | 66 |
| WS21 | BIM openings and hosts (windows, doors, subtractions, hosting) | subsystem | 14 | 0 | 0 | 13 | 1 | 0 | 30 |
| WS22 | BIM elements geometry: walls, structures, slabs, roofs, stairs, panels, rebar | subsystem | 13 | 0 | 0 | 13 | 0 | 0 | 28 |
| WS23 | BIM levels, building parts, sites, spaces, schedules, project structure | subsystem | 23 | 1 | 0 | 21 | 1 | 1 | 41 |
| WS24 | IFC import/export and NativeIFC | subsystem | 25 | 1 | 0 | 24 | 0 | 0 | 36 |
| WS25 | 2D/3D interchange: DXF/DWG/SVG/OBJ/3DS/DAE/STEP colour | subsystem | 65 | 5 | 4 | 55 | 1 | 34 | 88 |
| WS26 | Draft modelling and annotation (dims, labels, text, hatch, arrays, working plane, trackers) | subsystem | 34 | 2 | 0 | 32 | 0 | 0 | 50 |
| WS27 | TechDraw sheets: views, dimensions, annotations, PDF/SVG export | subsystem | 44 | 5 | 8 | 30 | 1 | 38 | 71 |
| WS28 | Sketcher: constraints, solver, editing UX | subsystem | 23 | 0 | 16 | 0 | 7 | 20 | 45 |
| WS29 | Part/PartDesign features, OCC geometry, attachment, toponaming | subsystem | 75 | 0 | 57 | 2 | 16 | 61 | 222 |
| WS30 | Mesh, Points and STEP/IGES/glTF import | subsystem | 11 | 0 | 6 | 1 | 4 | 10 | 14 |
| WS31 | Materials, appearance and colours | subsystem | 5 | 0 | 3 | 0 | 2 | 4 | 2 |
| WS32 | Measure, Spreadsheet, Start page | subsystem | 8 | 0 | 6 | 1 | 1 | 8 | 12 |
| WS33 | Our AI behaviour, tools, retrieval and tests (aibridge) | subsystem | 33 | 3 | 0 | 22 | 8 | 0 | 36 |
| WS34 | AutoCADFeel workbench (ribbon, commands, prefs) | subsystem | 3 | 0 | 0 | 3 | 0 | 0 | 3 |
| WS35 | Add-ons used by our tools: correctness and FreeCAD 1.1 compatibility | subsystem | 39 | 4 | 11 | 6 | 18 | 0 | 33 |
| WS36 | Engineering workbenches (FEM, CAM, Assembly, Robot, OpenSCAD, Surface, ...): crash/data-loss only | subsystem | 55 | 0 | 2 | 0 | 53 | 14 | 94 |
| WS37 | Core App/Base: document model, properties, other | subsystem | 34 | 10 | 14 | 5 | 5 | 31 | 60 |
| WS38 | Gui core: other UI behaviour | subsystem | 44 | 1 | 10 | 32 | 1 | 15 | 84 |

### Workstream details

#### WS01 AI worker pipeline: memory, undo size, freezes, session state (20 issues; 2 need a C++ rebuild)
- Root cause: Our window/worker split keeps too much alive: every unpacked object pins its restore buffer (KG-12), each AI step stores whole storey/site BuildingPart shapes in the undo transaction (PERF-01/03), meshes are embedded per placement (LIB-03/PERF-04), and the window does the unpack on the GUI thread (STAB-02).
- Where: aibridge/AIBridge/aibridge/pipeline.py (unpack, attach_containers :220-239, :301/:311 restoreContent), bimfast.py, InitGui.py:76-80 (MaxUndoSize=50); freecad/Base/PersistencePyImp.cpp:133-155; write-ups aibridge_AIBridge_aibridge.md, freecad_Base_part_2_5.md, freecad_App_part_1_6.md
- Fix: 1) commit the work (REPO-01) and make tests fail loudly (KG-01) first; 2) release the Py_buffer in restoreContent/restorePropertyContent (C++); 3) stop persisting/copying merged BuildingPart shapes (transient Shape or no-op execute for storeys in bimfast) and cap undo at the measured budget; 4) one shared Mesh::Feature per asset, placements as App::Link; 5) unpack in slices on the event loop with a per-slice time budget; 6) watchdog + log for silent worker exits (STAB-04).
- Verify: e2e replay of humantest runs (e2e_full_2311, e2e_people_0759) with RSS/pause meters already in e2e.log: pass = window+worker RSS under the 3.5 GB target and no pause over the agreed limit; unit test that restoreContent on a bytearray can be resized afterwards (BufferError today).
- Effort (estimate): 51 d from sizes (S 6 / M 9 / L 5). Risk: Medium: changing BuildingPart shape storage affects TechDraw/section views that read the storey shape; keep a computed shape on demand.
- Highest-priority ids: OUR-STAB-04, OUR-KG-12, PIT-P0032, OUR-PERF-01, OUR-PERF-02, OUR-STAB-01, PIT-P0038, OUR-KG-13, OUR-REPO-01, OUR-LIB-03
- Most-cited files: aibridge/AIBridge/aibridge/pipeline.py, pipeline.py, aibridge/pipeline.py, freecad/Base/PersistencePyImp.cpp, InitGui.py, src/Gui/Document.cpp, bimfast.py, opening.py

#### WS02 Security: code execution from file data (eval/exec/pickle, restore allowlist) (12 issues; 4 need a C++ rebuild)
- Root cause: File/clipboard data reaches eval/exec/import: PropertyPythonObject's module allowlist accepts any already-imported module, LCInterlocking/pcb eval file text, the IFC importer imports classes named in the IFC, Sketcher_Paste runs clipboard Python.
- Where: freecad/App/PropertyPythonObject.cpp:88-107,482-509; addons/LCInterlocking/panel/propertieslist.py:37; addons/pcb/PCBfunctions.py:828-840, PCBpartManaging.py:144-149, PCBdataBase.py:345-369; freecad/Mod/BIM/importers/importIFCHelper.py:1011-1040; freecad/Mod/Sketcher/Gui/CommandSketcherTools.cpp; write-ups freecad_App_part_5_6.md, addons_LCInterlocking_panel.md, addons_pcb.md, freecad_Mod_BIM_importers.md
- Fix: Replace eval with ast.literal_eval or name->class dicts; restrict isAllowedModule to modules under Mod/ and installed add-on packages (refuse stdlib/site-packages); allowlist Arch/Draft modules in createFromProperties; parse Sketcher clipboard as data instead of doCommand.
- Verify: Crafted .FCStd/.ifc/.zip fixtures under aibridge/tests/security/ that try to import os/subprocess: opening them must not execute (sentinel file not created) and must log a refusal.
- Effort (estimate): 10 d from sizes (S 9 / M 3 / L 0). Risk: Low-medium: legitimate old files that rely on unusual proxy modules may stop restoring; log the refused module name so it can be allowlisted.
- Highest-priority ids: OUR-KG-23, OUR-KG-11, PIT-P0330, PIT-P0092, PIT-P0242, PIT-P0680, PIT-P1867, PIT-P0838, PIT-P0848, PIT-P1163
- Most-cited files: addons/LCInterlocking/panel/propertieslist.py, propertieslist.py, freecad/App/PropertyPythonObject.cpp, freecad/Mod/BIM/importers/importIFCHelper.py, freecad/Mod/BIM/importers/importIFC.py, freecad/App/FreeCADInit.py, freecad/Gui/StartupProcess.cpp, freecad/Gui/SplashScreen.cpp

#### WS03 Headless worker blockers: GUI-only code paths in App/feature code (79 issues; 17 need a C++ rebuild)
- Root cause: Feature/import code assumes a GUI: ViewObject calls inside execute(), FreeCADGui/ImportGui imports at module level, modal dialogs (DXF import dialog, QMessageBox) and ActiveDocument use. Our AI worker runs freecadcmd, so these fail or block there.
- Where: freecad/Mod/Import/stepZ.py + Init.py (glTF entry); freecad/Mod/Draft/importDXF.py (dxfShowDialog, DxfImportMode :2804-2829, :4307-4324); freecad/Mod/Draft/draftgeoutils/offsets.py; addons/CurvedShapes (NotchConnector.py:80, CurvedArray.py:138); addons/sheetmetal (taskRestoreDefaults); addons/fasteners; freecad/Gui/TaskView/TaskView.cpp:683 (raw delete); write-ups freecad_Mod_Import.md, freecad_Mod_Draft.md, addons_CurvedShapes.md, addons_sheetmetal.md
- Fix: One pattern everywhere: `if FreeCAD.GuiUp and obj.ViewObject:` around view code, lazy GUI imports inside functions, preference-driven non-interactive paths for importers, explicit defaults instead of the user's last task-panel values in constructors.
- Verify: New headless sweep test (freecadcmd, lock + .testcfg): import every workbench/add-on module, create each scripted feature with defaults, recompute, save, reopen; fail on any exception or modal call (patch QMessageBox/QDialog.exec to raise).
- Effort (estimate): 80 d from sizes (S 55 / M 23 / L 1). Risk: Low: guards only skip view work when there is no GUI.
- Highest-priority ids: PIT-P1500, PIT-P1826, PIT-P1831, PIT-P0482, PIT-P1501, GH-31987, PIT-P0343, PIT-P1216, PIT-P1666, PIT-P0238
- Most-cited files: freecad/Mod/Draft/draftgeoutils/offsets.py, addons/fasteners/FastenerBase.py, addons/CurvedShapes/CurvedArray.py, freecad/Mod/Draft/importDXF.py, freecad/Mod/Import/stepZ.py, freecad/Gui/SoFCOffscreenRenderer.cpp, addons/Silk/ArachNURBS.py, addons/Reinforcement/ColumnReinforcement/CircularColumn.py

#### WS04 PySide6 / Qt6 API breakages (enums, exec_, removed classes) (8 issues; 3 need a C++ rebuild)
- Root cause: PySide6 6.8 / Qt 6.8 behaviour changes: enum flags no longer ints, signal connections dropped on GC, shiboken objects that never get collected, macOS accessibility element crashes.
- Where: addons/LCInterlocking/panel/treepanel.py; addons/fasteners; GH#19066 (shiboken leak, BIM/CAM); Qt macOS accessibility (STAB-06, GH#34140/#34546); write-ups addons_LCInterlocking_panel.md, freecad_Base_part_2_5.md
- Fix: Compat shim in our build (e.g. `enum_value(x)` and explicit `QMessageBox.StandardButton` flags); keep Python references to connected widgets (pattern used in our #24880 fix); for the accessibility crash evaluate a Qt 6.8.x patch release or disabling the macOS accessibility bridge in the bundle.
- Verify: Unit tests per call site in freecadcmd with QApplication; for leaks, count shiboken objects before/after opening+closing the BIM task panels 20 times (script from GH#19066).
- Effort (estimate): 10 d from sizes (S 4 / M 4 / L 0). Risk: Medium for Qt upgrade (re-sign + re-bundle); low for shims.
- Highest-priority ids: OUR-STAB-06, GH-34140, GH-19066, OUR-ADD-01, PIT-P0184, PIT-P0469, OUR-ADD-10, OUR-ADD-05
- Most-cited files: addons/LCInterlocking/panel/treepanel.py, panel/treepanel.py, freecad/Base/Observer.h, freecad/Base/InputSource.cpp, freecad/Mod/Part/AttachmentEditor/TaskAttachmentEditor.py, freecad/Mod/Part/AttachmentEditor/Commands.py, FSChangeParams.py

#### WS05 FreeCAD 1.0/1.1 API renames and migrations (AttachmentSupport, Part.Surface, Path->CAM, ...) (24 issues; 5 need a C++ rebuild)
- Root cause: Add-ons and our patches written against older APIs: Part.Surface removal, FreeCAD 1.0 attachment rename (`Support` -> `AttachmentSupport`, 57 `.Support =` sites in 21 add-on files, grep-measured; each needs a headless check), migration code paths in FrameForge/Gridfinity/Silk, and our 4 patches made on upstream main rather than the 1.1.4 tag (REPO-02).
- Where: addons/Curves, FrameForge, Gridfinity, Silk, Reinforcement, dodo, kicadStepUpMod, woodworking; Customized-FreeCAD/freecad-patches/*.patch; write-ups addons_Curves_*.md, addons_FrameForge.md, addons_Gridfinity.md
- Fix: Re-base the 4 patches on the 1.1.4 source tree and record a clean apply; then fix each add-on API site with a small version-tolerant helper (`getattr(obj, 'AttachmentSupport', None)`).
- Verify: Patch apply check + the existing patch tests; per add-on: create its main feature headless and reopen an old example file.
- Effort (estimate): 22 d from sizes (S 17 / M 7 / L 0). Risk: Low.
- Highest-priority ids: GH-33876, PIT-P1325, GH-14520, OUR-ADD-02, OUR-ADD-03, OUR-ADD-06, OUR-REPO-02, PIT-P0444, PIT-P1406, PIT-P1564
- Most-cited files: freecad/Mod/OpenSCAD/importCSG.py, freecad/Mod/Part/JoinFeatures.py, freecad/Mod/Start/StartMigrator.py, freecad/Mod/Start/Gui/StartView.cpp, addons/Gridfinity/freecad/gridfinity_workbench/check_version.py, freecad/App/BackupPolicy.cpp, freecad/Mod/Part/App/PartFeatures.cpp, freecad/App/DocumentObserverPython.cpp

#### WS06 Python 3 / numpy / bundled-dependency rot (Py2 idioms, numpy.int, IfcOpenShell 0.8, SQLAlchemy) (4 issues; 0 need a C++ rebuild)
- Root cause: Python-2 idioms and removed numpy/stdlib APIs in vendored code; add-on folders on sys.path shadow FreeCAD modules (pcb ships OpenSCAD2Dgeom.py + SQLAlchemy 1.3.21) and some launchers append to sys.path on every click.
- Where: freecad/Mod/BIM/Dice3DS/dom3ds.py, util.py; addons/pcb; addons/woodworking/loadTools.py; write-ups freecad_Mod_BIM_Dice3DS.md, addons_pcb.md, addons_woodworking.md
- Fix: Port Dice3DS to Python 3 (metaclass syntax, bytes, numpy.frombuffer); strip/rename shadowing files as done for FrameForge in AIBridge InitGui; make sys.path inserts idempotent.
- Verify: Import a sample .3ds headless; assert `import OpenSCAD2Dgeom` resolves to Mod/OpenSCAD after all add-ons load; sys.path length unchanged after 10 command runs.
- Effort (estimate): 5 d from sizes (S 2 / M 2 / L 0). Risk: Low.
- Highest-priority ids: OUR-KG-15, OUR-KG-29, PIT-P1844, PIT-P1863
- Most-cited files: addons/woodworking/loadTools.py, freecad/Mod/BIM/Dice3DS/dom3ds.py, freecad/Mod/BIM/Dice3DS/util.py

#### WS07 Undo/transaction integrity (commit on error, missing transactions, undo vs saved flag) (29 issues; 18 need a C++ rebuild)
- Root cause: Transactions are opened without try/finally or committed on error (AutoCADFeel Mirror/Stairs/Section, Draft ToDo, PartDesign fillet accept), some edits bypass transactions (locked properties, spreadsheet dialogs), and redo can crash.
- Where: addon/AutoCADFeel/acadfeel (mirrorcmd.py etc.); freecad/Mod/Draft/draftutils/todo.py; freecad/App/Property.cpp:239-305, Transactions.cpp; 150 openTransaction calls in 66 BIM/Draft files (grep-measured); write-ups addon_AutoCADFeel_acadfeel_part_1_2.md, freecad_App_part_1_6.md
- Fix: Add one `transaction(doc, name)` context manager (abort on exception, commit on success) in Draft utils and use it in our code and the BIM/Draft sites that currently commit in `finally`; C++: record locked property changes in the transaction.
- Verify: Per command: force an exception mid-command and assert doc.UndoCount unchanged and no half-built objects; redo stress test (100 undo/redo cycles over a BIM model) under freecadcmd.
- Effort (estimate): 38 d from sizes (S 16 / M 12 / L 1). Risk: Medium: some BIM commands rely on partial commits; review each site.
- Highest-priority ids: GH-13152, PIT-P0051, PIT-P0421, OUR-KG-03, GH-18604, PIT-P0070, PIT-P0109, PIT-P0247, PIT-P0535, PIT-P0758
- Most-cited files: freecad/App/PropertyPythonObject.cpp, freecad/Mod/Draft/draftguitools/gui_trimex.py, aibridge/AIBridge/aibridge/tools/script.py, freecad/Mod/Draft/draftutils/todo.py, addon/AutoCADFeel/acadfeel/mirrorcmd.py, addon/AutoCADFeel/acadfeel/openings.py, addon/AutoCADFeel/acadfeel/section.py, addon/AutoCADFeel/acadfeel/stairs.py

#### WS08 Units and quantity parsing/display (40 issues; 22 need a C++ rebuild)
- Root cause: Quantity parsing is C++ (Base/Quantity lexer+grammar) and only ParserError is caught in QuantityPy, so UnitsMismatchError/overflow escape and abort (verified: QuantityPyImp.cpp catches ParserError only); Python panels call Units.Quantity on raw text; feet-inch and unit-schema handling is inconsistent.
- Where: freecad/Base/QuantityPyImp.cpp:60-96, QuantityParser/Lexer; freecad/Gui/QuantitySpinBox.cpp; freecad/Mod/Draft/draftutils/units.py, init_draft_statusbar.py, drafttaskpanels/task_*array.py:48-52; freecad/Mod/BIM/bimcommands/BimIfcQuantities.py; aibridge/guards.py; write-ups freecad_Base_part_5_5.md, freecad_Mod_Draft_draftutils.md
- Fix: C++: catch Base::Exception in QuantityPy init and map to ValueError; fix negative feet-inches and '10'-6"' in the grammar. Python: route every text->Quantity through the patched check_quantity_string; QuantitySpinBox keeps rawValue in sync when `value` is set.
- Verify: Table-driven test of 60+ unit strings (typos, imperial, commas, m², negative) run in freecadcmd: none may kill the process; expected values asserted.
- Effort (estimate): 62 d from sizes (S 15 / M 24 / L 1). Risk: Medium: grammar changes can alter accepted inputs; keep the table as a regression suite.
- Highest-priority ids: GH-14471, PIT-P0423, OUR-BIM-04, PIT-P0339, PIT-P0408, GH-29490, PIT-P0390, GH-18967, GH-16861, GH-22978
- Most-cited files: freecad/Mod/Draft/draftutils/init_draft_statusbar.py, aibridge/guards.py, freecad/Mod/BIM/bimcommands/BimIfcQuantities.py, freecad/Mod/Draft/drafttaskpanels/task_orthoarray.py, freecad/Mod/Draft/drafttaskpanels/task_polararray.py, freecad/Mod/Draft/drafttaskpanels/task_circulararray.py, freecad/Mod/Draft/draftviewproviders/view_dimension.py, aibridge/units.py

#### WS09 Memory leaks and Python refcounting in C++ bindings (48 issues; 46 need a C++ rebuild)
- Root cause: Manual reference counting and ownership mistakes in C++ bindings and Qt items (missing PyBuffer_Release/Py_DECREF, items without parents, double destruction).
- Where: freecad/App/PropertyContainerPyImp.cpp (restorePropertyContent), Base/PersistencePyImp.cpp, App/PropertyFile.cpp, Base/Parameter.cpp, Import/App/dxf/*, TechDraw/Gui/QGIDatumLabel.cpp, Part/App/GeometrySurfacePyImp.cpp; write-ups freecad_App_part_5_6.md, freecad_Base_part_2_5.md
- Fix: Fix each site; then build once with AddressSanitizer + LeakSanitizer and run the BIM/Draft/TechDraw test suites to catch the rest.
- Verify: ASan/LSan build running TestBIMApp/TestDraft/TechDraw tests; RSS flat over 200 open/close cycles.
- Effort (estimate): 42 d from sizes (S 39 / M 8 / L 1). Risk: Low per fix; the sanitizer build is a one-off cost.
- Highest-priority ids: PIT-P0616, PIT-P0178, PIT-P1241, OUR-UP-03, PIT-P0346, PIT-P0367, PIT-P0112, PIT-P0263, PIT-P0295, PIT-P0546
- Most-cited files: freecad/App/PropertyFile.cpp, freecad/Mod/PartDesign/Gui/Command.cpp, freecad/Base/Parameter.cpp, freecad/Mod/Import/App/dxf/ImpExpDxf.cpp, freecad/Mod/Import/App/dxf/dxf.cpp, freecad/Mod/Import/App/dxf/dxf.h, freecad/Mod/Draft/importSVG.py, freecad/Mod/BIM/ArchComponent.py

#### WS10 C++ crash hardening: null derefs, unchecked casts/indices, front() on empty (24 issues; 24 need a C++ rebuild)
- Root cause: C++ code dereferences pointers or indexes containers without checks on rarely-hit paths (command isActive before its action exists, empty page lists, null documents during restore).
- Where: freecad/Gui/CommandDoc.cpp:2165 (Std_Expressions isActive uses pcAction* before createAction, verified); freecad/Mod/TechDraw/Gui/PagePrinter.cpp:138, MDIViewPage.cpp; App/Datums.cpp; App/DocumentObserver.cpp; write-ups freecad_Gui_part_2_14.md, freecad_Mod_TechDraw_Gui_part_2_10.md
- Fix: Add the missing guards; add a test that calls isActive() on every registered command in a fresh GUI session and prints nothing but OK.
- Verify: GUI smoke script (hidden window, lock + .testcfg) that loops Gui.Command.listAll() isActive().
- Effort (estimate): 18 d from sizes (S 20 / M 4 / L 0). Risk: Low.
- Highest-priority ids: PIT-P0732, OUR-STAB-07, PIT-P0074, PIT-P0085, PIT-P0133, PIT-P0236, PIT-P0248, PIT-P0495, PIT-P0529, PIT-P0626
- Most-cited files: freecad/Mod/TechDraw/Gui/MDIViewPage.cpp, freecad/App/Datums.cpp, freecad/App/DocumentObserver.cpp, freecad/Base/Translate.cpp, freecad/Gui/SoTouchEvents.cpp, freecad/Gui/DAGView/DAGModel.cpp, freecad/Mod/Part/App/PartFeature.cpp, freecad/Mod/Part/Gui/ViewProviderReference.cpp

#### WS11 File save/restore, recovery, backups, document integrity (67 issues; 46 need a C++ rebuild)
- Root cause: Save/restore/recovery paths: recovery offers wrong files or stale versions, backups can overwrite originals, some properties/metadata are dropped on save.
- Where: freecad/App/Document.cpp (save, backup), Gui/DocumentRecovery.cpp, Gui/AutoSaver.cpp, Gui/Thumbnail.cpp; BIM nativeifc hybrid save; write-ups freecad_App_part_1_6.md, freecad_Gui_part_9_14.md
- Fix: Fix backup failure handling (never rename temp over original after a failed backup), recovery timestamps vs saved file, hybrid-IFC modified flag.
- Verify: Crash-injection test: kill a worker freecadcmd mid-save and assert original + backup intact.
- Effort (estimate): 128 d from sizes (S 31 / M 26 / L 10). Risk: Medium (data paths).
- Highest-priority ids: GH-21399, GH-16410, GH-14525, GH-21218, PIT-P0042, PIT-P0354, PIT-P0411, GH-30967, GH-31646, GH-24488
- Most-cited files: freecad/Mod/Mesh/App/Mesh.cpp, aibridge/AIBridge/aibridge/tools/kicad_backend.py, freecad/Mod/Draft/draftfunctions/scale.py, freecad/Mod/Draft/drafttaskpanels/task_shapestring.py, freecad/Mod/TechDraw/Gui/TaskHatch.cpp, freecad/Gui/DockWindowManager.cpp, freecad/Gui/DockWindowManager.h, freecad/Gui/OverlayManager.cpp

#### WS12 Recompute, expressions and dependency loops (35 issues; 22 need a C++ rebuild)
- Root cause: Recompute and expression engine edge cases: exceptions from dependency graph code not caught in GUI (cyclic cross-document), repaint during scripted recompute loops, expression alias loss.
- Where: freecad/App/Document.cpp (getDependentDocuments, recompute), Gui/Tree.cpp:1171 (verified call without try), App/Expression.cpp; write-ups freecad_App_part_2_6.md, freecad_Gui_part_6_14.md
- Fix: Catch and report in Tree context menu; keep recompute loops off the paint path (our pipeline already batches); fix the listed expression bugs.
- Verify: Repro files from GH issues as fixtures; AI e2e loop of 50 recomputes without crash.
- Effort (estimate): 66 d from sizes (S 11 / M 21 / L 3). Risk: Low-medium.
- Highest-priority ids: GH-34537, PIT-P0365, PIT-P1302, GH-34698, GH-19866, GH-25847, GH-33685, GH-14993, GH-21674, GH-24619
- Most-cited files: freecad/Mod/BIM/ArchMaterial.py, freecad/Mod/Mesh/App/MeshFeature.cpp, aibridge/AIBridge/aibridge/tools/assets.py, freecad/Mod/Part/CompoundTools/_CommandExplodeCompound.py, freecad/App/Expression.cpp, freecad/Gui/CommandDoc.cpp, freecad/Gui/DAGView/DAGModel.cpp, freecad/Mod/Sketcher/App/SketchObject.cpp

#### WS13 Links, groups and containers (App::Link, GeoFeatureGroup, App::Part, Body) (46 issues; 24 need a C++ rebuild)
- Root cause: Link/group/container handling: GeoFeatureGroup cycle guard inserts the wrong item (verified GeoFeatureGroupExtension.cpp:118/127), MappedName over-read, IFC export skips App::Link, windows do not cut through clones/arrays/links.
- Where: freecad/App/GeoFeatureGroupExtension.cpp, App/MappedName.h:62-89; freecad/Mod/BIM/importers/exportIFC.py (get_architectural_contents), ArchCommands.py, ArchWindow.py; write-ups freecad_App_part_3_6.md, freecad_App_part_4_6.md, freecad_Mod_BIM_importers.md
- Fix: C++ one-liners for the guard and MappedName length; Python: expand App::Link/arrays to (base, placement) during IFC collection and opening hosts.
- Verify: IFC round-trip test on E2E_House (711 links): every link appears as an IfcProduct with the right placement; window-in-cloned-wall test.
- Effort (estimate): 77 d from sizes (S 10 / M 36 / L 0). Risk: Medium (IFC export changes).
- Highest-priority ids: OUR-BIM-07, OUR-KG-10, GH-27722, PIT-P0054, PIT-P1236, PIT-P1320, GH-19783, GH-32829, GH-24370, GH-12907
- Most-cited files: GeoFeatureGroupExtension.cpp, freecad/App/GeoFeatureGroupExtension.cpp, freecad/App/MappedName.h, aibridge/AIBridge/aibridge/tools/sheetpage.py, freecad/Mod/Import/App/dxf/dxf.cpp, freecad/Mod/Mesh/App/Core/IO/ReaderOBJ.cpp, freecad/Mod/Mesh/App/Mesh.cpp, freecad/Base/ParameterPy.cpp

#### WS14 Selection, picking and snapping (41 issues; 26 need a C++ rebuild)
- Root cause: Selection and snapping glitches across Gui and Draft (null active view in selection gates, snap options ignored, pick mismatches).
- Where: freecad/Gui/Selection/Selection.cpp:88+, Gui/ViewProviderFeaturePython.cpp, Mod/Draft/draftguitools/gui_snapper.py; write-ups freecad_Gui_Selection.md, freecad_Mod_Draft_draftguitools_part_2_3.md
- Fix: Fix null checks; Draft snapper fixes in Python.
- Verify: GUI scripted tests in hidden window.
- Effort (estimate): 69 d from sizes (S 14 / M 25 / L 2). Risk: Low.
- Highest-priority ids: GH-25958, GH-21711, GH-25245, GH-18228, GH-18227, GH-28305, PIT-P0156, PIT-P0270, PIT-P0275, PIT-P0305
- Most-cited files: freecad/Gui/ViewProviderFeaturePython.cpp, freecad/Gui/Selection/Selection.cpp, freecad/Gui/Selection/SelectionView.cpp, freecad/Gui/Navigation/NavigationStyle.cpp, aibridge/AIBridge/aibridge/tools/elec2.py, freecad/Mod/Draft/draftguitools/gui_snapper.py, freecad/Mod/Draft/draftguitools/gui_snaps.py, freecad/Mod/Draft/drafttaskpanels/task_scale.py

#### WS15 Docks, tree view, property editor, task panels, overlay (25 issues; 20 need a C++ rebuild)
- Root cause: Dock/tree/property-editor/task-panel state: panels can be closed and not restored (UX-01), sizes not persisted, tree context lost on document switch.
- Where: freecad/Gui/DockWindowManager.cpp, OverlayManager.cpp, Tree.cpp, propertyeditor/*; our aibridge chat dock + AutoCADFeel tidy.py; write-ups freecad_Gui_part_14_14.md, freecad_Gui_propertyeditor.md
- Fix: Ours first: a 'Restore panels' command and persisted AI dock width; C++ fixes for restore-after-close.
- Verify: Hidden-window GUI script closes/reopens each dock and checks saved geometry.
- Effort (estimate): 52 d from sizes (S 7 / M 15 / L 3). Risk: Low.
- Highest-priority ids: PIT-P0064, GH-33356, PIT-P0145, GH-15819, GH-13863, PIT-P1532, GH-32820, PIT-P0809, GH-15873, GH-29475
- Most-cited files: addon/AutoCADFeel/acadfeel/ribbon/tidy.py, addon/AutoCADFeel/acadfeel/taskpanel.py, aibridge/kb/gen/build_knowledge.py, freecad/Gui/BitmapFactory.cpp, addons/Defeaturing/DefeaturingTools.py, aibridge/AIBridge/aibridge/chat.py, chat.py

#### WS16 Preferences and settings persistence (4 issues; 4 need a C++ rebuild)
- Root cause: Settings read from the wrong key or reset on start.
- Where: freecad/Gui/WidgetFactory.cpp, Mod/Material/App/MaterialManager.cpp
- Fix: Fix keys.
- Verify: Param round-trip test.
- Effort (estimate): 5 d from sizes (S 2 / M 2 / L 0). Risk: Low.
- Highest-priority ids: GH-32084, GH-21705, PIT-P1285, PIT-P0072
- Most-cited files: freecad/Gui/WidgetFactory.cpp, freecad/Gui/WidgetFactory.h, freecad/Mod/Material/App/MaterialManager.cpp, freecad/App/DocumentObject.cpp

#### WS17 Commands, shortcuts, toolbars, menus, workbench switching (10 issues; 5 need a C++ rebuild)
- Root cause: Command/shortcut conflicts and toolbar/menu state (Cmd+Shift+A bound twice, AutoCADFeel accels bound by two actions).
- Where: aibridge chat.py:1042; addons/A2plus a2p_importpart.py:436; addon/AutoCADFeel/acadfeel/bootstrap.py, commands.py
- Fix: Single owner per shortcut; startup check that lists ambiguous shortcuts.
- Verify: Startup self-test prints zero ambiguous shortcuts.
- Effort (estimate): 25 d from sizes (S 2 / M 6 / L 2). Risk: Low.
- Highest-priority ids: GH-22695, GH-31240, GH-33776, PIT-P1818, PIT-P0208, PIT-P1846, OUR-UX-02, GH-25118, GH-25116, GH-6706
- Most-cited files: freecad/Gui/Quarter/EventFilter.cpp, freecad/Gui/Quarter/QuarterWidget.cpp, freecad/Gui/Quarter/QuarterWidget.h, freecad/Gui/Quarter/SoQTQuarterAdaptor.cpp, freecad/Gui/Quarter/SoQTQuarterAdaptor.h, addons/kicadStepUpMod/kicadStepUptools.py, addons/kicadStepUpMod/InitGui.py, freecad/Gui/Dialogs/DlgToolbarsImp.cpp

#### WS18 3D view: navigation, camera, rendering, Coin, clipping, draw styles (17 issues; 9 need a C++ rebuild)
- Root cause: 3D view/navigation/camera crashes and render mismatches (NaN camera, gesture queue, Coin).
- Where: freecad/Gui/Navigation/*, Gui/View3DInventorViewer.cpp, Gui/Camera.cpp
- Fix: Guard NaN camera values, fix event-queue lifetime.
- Verify: Scripted camera tests in hidden window.
- Effort (estimate): 24 d from sizes (S 9 / M 7 / L 1). Risk: Medium (C++).
- Highest-priority ids: GH-31313, GH-34079, GH-33461, GH-34610, OUR-LIB-02, PIT-P0659, GH-27170, PIT-P0284, PIT-P0430, PIT-P0024
- Most-cited files: freecad/Gui/Navigation/GestureNavigationStyle.cpp, freecad/Gui/Navigation/GestureNavigationStyle.h, freecad/Gui/View3DInventor.cpp, library/tools/makehuman_people.py, freecad/Mod/Sketcher/ProfileLib/Hexagon.py, freecad/Gui/Quarter/QuarterWidget.cpp, freecad/Mod/Part/App/Geometry.cpp, addon/AutoCADFeel/acadfeel/pan.py

#### WS19 Themes, stylesheets, icons, fonts, HiDPI, translations in UI (2 issues; 2 need a C++ rebuild)
- Root cause: Theme/stylesheet parameter handling.
- Where: freecad/Gui/ParamHandler.cpp
- Fix: Fix as listed.
- Verify: Param test.
- Effort (estimate): 8 d from sizes (S 0 / M 1 / L 1). Risk: Low.
- Highest-priority ids: GH-16924, GH-33749
- Most-cited files: freecad/Gui/ParamHandler.cpp, freecad/Gui/ParamHandler.h

#### WS20 macOS platform: Qt 6.8 crashes, Finder/LaunchServices, menus, trackpad, accessibility (30 issues; 25 need a C++ rebuild)
- Root cause: macOS-specific Qt 6.8 behaviour: exceptions thrown through Qt's event loop abort (GH#16905, QTBUG-97061), stylesheet heap corruption, accessibility element crash, wake-from-sleep freeze, Finder file types.
- Where: freecad/Gui/GuiApplication.cpp (notify, QFileOpenEvent :198-205), Mod/Measure/App/Measurement.cpp, Gui/StyleParameters/*, Info.plist; write-ups freecad_Gui_part_4_14.md, freecad_Mod_Measure_App.md
- Fix: Catch exceptions at the source before they reach Qt (Measurement and other event handlers); bisect the stylesheet rule that corrupts the heap (A/B reproducer in GH#32085) and drop it from our theme; decide Qt patch upgrade.
- Verify: macOS-only GUI smoke in hidden window: theme on, open/close task dialogs 100x, Measurement edit; guarded by the lock.
- Effort (estimate): 66 d from sizes (S 7 / M 19 / L 4). Risk: Medium-high: Qt upgrades need re-bundling and signing.
- Highest-priority ids: GH-16905, GH-26144, GH-27448, GH-31356, GH-30179, GH-28291, GH-32085, GH-34546, GH-16824, GH-17103
- Most-cited files: freecad/Mod/Measure/Gui/QuickMeasure.cpp, freecad/Mod/Measure/Gui/QuickMeasure.h, freecad/Mod/Part/App/AttachExtension.cpp, freecad/Mod/Part/App/AttachExtension.h, freecad/Mod/Part/App/Attacher.cpp, freecad/Gui/Navigation/NavigationStyle.cpp, freecad/Gui/Navigation/NavigationStyle.h, freecad/Gui/Navigation/TinkerCADNavigationStyle.cpp

#### WS21 BIM openings and hosts (windows, doors, subtractions, hosting) (14 issues; 0 need a C++ rebuild)
- Root cause: BIM openings: window/door Hosts and subtractions do not follow clones, arrays, links or wall edits; removeComponents appends instead of removing the host; our Mirror loses BIM type.
- Where: freecad/Mod/BIM/ArchWindow.py, ArchComponent.py, ArchWall.py, ArchCommands.py (removeComponents); addon/AutoCADFeel/acadfeel/mirrorcmd.py; aibridge tools/window.py, opening.py; write-ups freecad_Mod_BIM_part_1_2.md, freecad_Mod_BIM_part_2_2.md
- Fix: Fix removeComponents; make hosting resolve Link/Clone bases; AI tools re-host after any regroup (AI-05) and refuse raw python that edits Group of hosted elements.
- Verify: BIM test file: wall + clone + array + link with windows; volumes of walls before/after; test_bim regression.
- Effort (estimate): 30 d from sizes (S 4 / M 8 / L 2). Risk: Medium.
- Highest-priority ids: GH-21439, GH-20417, GH-20682, OUR-AI-05, GH-33459, GH-31450, PIT-P0364, PIT-P0370, GH-29567, GH-30933
- Most-cited files: freecad/Mod/BIM/ArchWindow.py, freecad/Mod/BIM/ArchComponent.py, freecad/Mod/BIM/ArchWall.py, freecad/Mod/BIM/ArchCommands.py, freecad/Mod/BIM/importers/importIFCmulticore.py, freecad/Mod/BIM/bimcommands/BimPanel.py, freecad/Mod/BIM/bimcommands/BimPipe.py, freecad/Mod/BIM/bimcommands/BimMaterial.py

#### WS22 BIM elements geometry: walls, structures, slabs, roofs, stairs, panels, rebar (13 issues; 0 need a C++ rebuild)
- Root cause: Wall/slab/roof/stair/structure geometry rules (base removal moves walls, Face property ignored, area calculations).
- Where: freecad/Mod/BIM/ArchWall.py, ArchRoof.py, ArchStairs.py, ArchStructure.py
- Fix: Fix per issue; reuse patch-0001/0002 tests.
- Verify: TestArchWall/Roof/Stairs extended.
- Effort (estimate): 28 d from sizes (S 1 / M 11 / L 1). Risk: Medium.
- Highest-priority ids: GH-21075, GH-21848, GH-15228, GH-29987, GH-22834, GH-34159, GH-30777, GH-33939, GH-34526, GH-33693
- Most-cited files: freecad/Mod/BIM/ArchWall.py

#### WS23 BIM levels, building parts, sites, spaces, schedules, project structure (23 issues; 1 need a C++ rebuild)
- Root cause: Level/BuildingPart/Space/Schedule behaviour and DXF/plan outputs at storey level.
- Where: freecad/Mod/BIM/ArchBuildingPart.py, ArchSpace.py, ArchSchedule.py, bimcommands/BimViews.py
- Fix: Fix per issue.
- Verify: TestArchBuildingPart + schedule tests.
- Effort (estimate): 41 d from sizes (S 6 / M 16 / L 1). Risk: Low-medium.
- Highest-priority ids: OUR-BIM-05, GH-26862, GH-6091, GH-20290, GH-21897, OUR-RND-01, GH-16978, PIT-P0028, PIT-P0061, GH-33873
- Most-cited files: render.py, addon/AutoCADFeel/acadfeel/viewhook.py, aibridge/kb/kbsql.py, view_base.py, view_text.py, aibridge/AIBridge/aibridge/tools/finish.py, freecad/Mod/BIM/ArchFloor.py, freecad/Mod/BIM/ArchBuilding.py

#### WS24 IFC import/export and NativeIFC (25 issues; 0 need a C++ rebuild)
- Root cause: IFC export/import and NativeIFC: spatial structure with several buildings, IfcProperties typo 'IfcPRoperties' (verified in the installed app, line 406), Qto index mapping, hybrid save flag, IfcOpenShell loaded on unrelated deletes.
- Where: freecad/Mod/BIM/importers/exportIFC.py, bimcommands/BimIfcProperties.py:406, BimIfcQuantities.py, nativeifc/ifc_observer.py, ifc_psets.py; aibridge tools/storey.py (ifc_export verification); write-ups freecad_Mod_BIM_importers.md, freecad_Mod_BIM_nativeifc.md, freecad_Mod_BIM_bimcommands_part_2_3.md
- Fix: Fix the typo and key mapping; assign each storey to its own building; make ifc_export verify against a fresh file (delete before export) and compare storeys with IfcOpenShell.
- Verify: IfcOpenShell-based round-trip test on two-building fixture; Qto values asserted.
- Effort (estimate): 36 d from sizes (S 9 / M 16 / L 0). Risk: Medium.
- Highest-priority ids: PIT-P0338, GH-19327, GH-18234, GH-17862, GH-25537, GH-20352, GH-21911, OUR-KG-06, GH-24926, GH-17145
- Most-cited files: freecad/Mod/BIM/nativeifc/ifc_psets.py, freecad/Mod/BIM/bimcommands/BimIfcProperties.py, aibridge/AIBridge/aibridge/tools/storey.py, freecad/Mod/BIM/importers/exportIFC.py, tools/finish.py, freecad/Mod/BIM/nativeifc/ifc_classification.py, freecad/Mod/BIM/nativeifc/ifc_geometry.py, freecad/Mod/BIM/nativeifc/ifc_layers.py

#### WS25 2D/3D interchange: DXF/DWG/SVG/OBJ/3DS/DAE/STEP colour (65 issues; 34 need a C++ rebuild)
- Root cause: 2D/3D interchange: DXF exporter drops texts/dims/points and ignores placement (C++ ImpExpDxf), SVG pattern loading discards TechDraw patterns, OBJ importer fan-triangulates and drops n-gons, DWG conversion checks, STEP colour return values ignored headless.
- Where: freecad/Mod/Import/App/dxf/ImpExpDxf.cpp, dxf.cpp; Mod/Draft/importDXF.py, importSVG.py, draftutils/utils.py:648-700 (load_svg_patterns); Mod/Mesh/App/Core/IO/ReaderOBJ.cpp; Mod/Import/App/AppImportPy.cpp; write-ups freecad_Mod_Import_App_dxf.md, freecad_Mod_Draft.md
- Fix: Python fixes first (patterns, import modes); C++ DXF writer for annotation entities and placement (port AstoCAD 0537d35d); OBJ ear-clipping triangulation.
- Verify: Golden-file tests: export plan sheet + Draft annotations to DXF and parse with ezdxf (entity counts, positions); OBJ concave-polygon fixture volume check.
- Effort (estimate): 88 d from sizes (S 33 / M 30 / L 2). Risk: Medium.
- Highest-priority ids: OUR-BIM-10, GH-27443, PIT-P0418, PIT-P1240, PIT-P1319, GH-17962, GH-9888, GH-20641, GH-19247, GH-26994
- Most-cited files: freecad/Mod/Import/App/dxf/ImpExpDxf.cpp, freecad/Mod/Draft/draftutils/utils.py, freecad/Mod/Import/App/dxf/dxf.cpp, freecad/Mod/Draft/importSVG.py, freecad/Mod/Draft/DraftGeomUtils.py, freecad/Mod/Mesh/App/Core/IO/ReaderOBJ.cpp, freecad/Mod/Import/App/WriterStep.cpp, freecad/Mod/Import/App/WriterStep.h

#### WS26 Draft modelling and annotation (dims, labels, text, hatch, arrays, working plane, trackers) (34 issues; 0 need a C++ rebuild)
- Root cause: Draft objects and annotations: dimensions, labels, arrays, offsets of arcs, layer merge strips digits ('Floor 1'/'Floor 2' merged; verified view_layer.py:607), trackers left on screen.
- Where: freecad/Mod/Draft/draftviewproviders/view_layer.py:604-632, view_dimension.py, draftgeoutils/offsets.py, draftguitools/gui_trackers.py, gui_arcs.py; write-ups freecad_Mod_Draft_draftviewproviders.md, freecad_Mod_Draft_draftgeoutils.md
- Fix: Python fixes per issue.
- Verify: drafttests additions per fix; our headless sweep.
- Effort (estimate): 50 d from sizes (S 15 / M 18 / L 1). Risk: Low.
- Highest-priority ids: PIT-P0395, PIT-P0420, PIT-P0387, PIT-P0389, GH-19648, GH-19279, GH-16725, GH-19290, GH-21834, OUR-KG-14
- Most-cited files: freecad/Mod/Draft/draftviewproviders/view_dimension.py, freecad/Mod/Draft/WorkingPlane.py, freecad/Mod/Draft/draftguitools/gui_trackers.py, freecad/Mod/Draft/draftutils/gui_utils.py, freecad/Mod/Draft/draftviewproviders/view_label.py, freecad/Mod/Draft/draftviewproviders/view_layer.py, view_layer.py, freecad/Mod/Draft/DraftVecUtils.py

#### WS27 TechDraw sheets: views, dimensions, annotations, PDF/SVG export (44 issues; 38 need a C++ rebuild)
- Root cause: TechDraw: crashes when pages/views are deleted while worker threads compute, PDF export of unopened pages, dimension crashes, Python wrapper reference bugs, printf with user format.
- Where: freecad/Mod/TechDraw/App/DrawPage.cpp (unsetupObject), DrawViewPart.cpp (QtConcurrent futures), DrawPagePyImp.cpp, Gui/TaskCustomizeFormat.cpp, Gui/PagePrinter.cpp; write-ups freecad_Mod_TechDraw_App_part_*.md, freecad_Mod_TechDraw_Gui_part_*.md
- Fix: Wait for/cancel running futures before deleting views; open the page view before PDF export or make export work without MDI; replace asprintf with checked formatting.
- Verify: AI sheet loop test: create, regenerate and delete 20 pages headless + PDF export; no crash.
- Effort (estimate): 71 d from sizes (S 22 / M 18 / L 4). Risk: Medium (threading).
- Highest-priority ids: GH-30006, GH-27778, GH-33900, PIT-P0706, PIT-P0774, GH-23347, GH-18235, GH-24933, GH-20968, GH-19329
- Most-cited files: freecad/Mod/TechDraw/App/DrawPagePyImp.cpp, freecad/Mod/TechDraw/Gui/TaskCustomizeFormat.cpp, freecad/Mod/TechDraw/App/DimensionAutoCorrect.cpp, freecad/Mod/TechDraw/App/CosmeticEdgePyImp.cpp, freecad/Mod/TechDraw/App/Cosmetic.cpp, freecad/Mod/TechDraw/Gui/mtextedit.cpp, freecad/Mod/TechDraw/Gui/TaskCosmeticCircle.cpp, freecad/Mod/TechDraw/Gui/TaskCosmeticLine.cpp

#### WS28 Sketcher: constraints, solver, editing UX (23 issues; 20 need a C++ rebuild)
- Root cause: Sketcher crashes and data loss (out-of-bounds reads, cancel after MultiTransform, constraint names lost on paste).
- Where: freecad/Mod/Sketcher/App/SketchObject.cpp, Gui/*, planegcs; write-ups freecad_Mod_Sketcher_*.md
- Fix: Fix per issue (C++).
- Verify: SketcherTests + repro files.
- Effort (estimate): 45 d from sizes (S 6 / M 15 / L 2). Risk: Medium.
- Highest-priority ids: GH-32407, GH-16681, GH-32697, GH-30914, GH-24133, GH-29514, GH-31682, GH-29052, GH-34578, GH-28225
- Most-cited files: freecad/Mod/Sketcher/App/SketchObject.cpp, freecad/Mod/Sketcher/Gui/Utils.cpp, freecad/Mod/Sketcher/App/planegcs/GCS.cpp, freecad/Mod/Sketcher/App/SketchPyImp.cpp, freecad/Mod/Sketcher/Gui/SketcherToolDefaultWidget.cpp

#### WS29 Part/PartDesign features, OCC geometry, attachment, toponaming (75 issues; 61 need a C++ rebuild)
- Root cause: Part/PartDesign features and OCC edge cases (fillet/chamfer/thickness crashes, pattern crashes, toponaming) plus our sprocket geometry bug.
- Where: freecad/Mod/PartDesign/App/*, Mod/Part/App/*, PartDesign/fcsprocket/sprocket.py:102-119
- Fix: Crash guards first (catch Standard_Failure around OCC calls), then wrong-result fixes; toponaming issues only when they hit our walls/sheets.
- Verify: PartDesignTests + repro files.
- Effort (estimate): 222 d from sizes (S 11 / M 42 / L 22). Risk: High for OCC-internal bugs (some need OCC patches).
- Highest-priority ids: OUR-KG-17, GH-28692, GH-25134, GH-31457, GH-19337, GH-16025, GH-22366, GH-17452, GH-29654, GH-24131
- Most-cited files: freecad/Mod/PartDesign/fcsprocket/sprocket.py, freecad/Mod/PartDesign/App/FeatureSketchBased.cpp, fcsprocket/sprocket.py, tools/parts2.py, freecad/Mod/Part/App/FeatureMirroring.cpp, freecad/Mod/Part/App/PartFeature.cpp, freecad/Mod/Part/App/TopoShapeShellPyImp.cpp, freecad/Mod/Part/App/edgecluster.cpp

#### WS30 Mesh, Points and STEP/IGES/glTF import (11 issues; 10 need a C++ rebuild)
- Root cause: Mesh/Points import-export correctness.
- Where: freecad/Mod/Mesh/App/Core/IO/*, Mod/Points/App/*
- Fix: Fix per issue.
- Verify: Mesh tests with fixtures.
- Effort (estimate): 14 d from sizes (S 8 / M 2 / L 1). Risk: Low.
- Highest-priority ids: GH-14565, PIT-P1352, GH-17216, PIT-P1336, PIT-P1343, PIT-P1314, PIT-P1351, PIT-P1313, PIT-P1332, PIT-P1355
- Most-cited files: freecad/Mod/Points/pointscommands/commands.py, freecad/Mod/Points/App/PointsFeature.cpp, freecad/Mod/MeshPart/App/MeshFlatteningLscmRelax.cpp, freecad/Mod/Mesh/Gui/RemeshGmsh.cpp, freecad/Mod/Mesh/App/Core/MeshKernel.cpp, freecad/Mod/Mesh/Gui/ViewProviderCurvature.cpp, freecad/Mod/Mesh/Gui/ViewProviderTransformDemolding.cpp, freecad/Mod/Mesh/Gui/Workbench.cpp

#### WS31 Materials, appearance and colours (5 issues; 4 need a C++ rebuild)
- Root cause: Material library loading/saving.
- Where: freecad/Mod/Material/App/*
- Fix: Fix per issue.
- Verify: materialtests.
- Effort (estimate): 2 d from sizes (S 5 / M 0 / L 0). Risk: Low.
- Highest-priority ids: GH-15896, PIT-P1278, PIT-P1283, PIT-P1289, PIT-P1291
- Most-cited files: freecad/Mod/Material/App/Materials.cpp, freecad/Mod/Material/importFCMat.py, freecad/Mod/Material/App/MaterialConfigLoader.cpp, freecad/Mod/Material/App/UUIDsPyImp.cpp

#### WS32 Measure, Spreadsheet, Start page (8 issues; 8 need a C++ rebuild)
- Root cause: Measure/Spreadsheet/Start crashes and data loss.
- Where: freecad/Mod/Measure/App/Measurement.cpp, Mod/Spreadsheet/App/Sheet.cpp, Mod/Start/App/*
- Fix: Fix per issue.
- Verify: Module tests.
- Effort (estimate): 12 d from sizes (S 5 / M 2 / L 1). Risk: Low.
- Highest-priority ids: GH-17168, PIT-P1410, PIT-P1457, GH-30932, GH-34558, PIT-P1408, PIT-P1459, PIT-P1411
- Most-cited files: freecad/Mod/Start/App/FileUtilities.cpp, freecad/Mod/Spreadsheet/App/Sheet.cpp, freecad/Mod/Start/App/DisplayedFilesModel.cpp, freecad/Mod/Spreadsheet/App/PropertySheet.cpp, freecad/Mod/Start/App/ThumbnailSource.cpp

#### WS33 Our AI behaviour, tools, retrieval and tests (aibridge) (33 issues; 0 need a C++ rebuild)
- Root cause: Our AI layer: session rollover at 60k tokens (AI-01), retrieval judged on its own set, placement into voids, verification tools that cannot fail (KG-06), truncated ids in replay (KG-07), helical gear pitch (KG-25), tests that always exit 0 (KG-01/02).
- Where: aibridge/AIBridge/aibridge/chat.py, brief.py:204-216, tools/*.py, kb/*; aibridge/tests/*; write-ups aibridge_*.md
- Fix: Fix in our code; each fix gets a test in aibridge/tests that exits non-zero on failure.
- Verify: Per-module freecadcmd test via the lock; e2e humantest replays for behaviour items.
- Effort (estimate): 36 d from sizes (S 20 / M 13 / L 0). Risk: Low-medium.
- Highest-priority ids: PIT-P0066, OUR-AI-01, OUR-KG-25, OUR-AI-02, OUR-AI-03, OUR-AI-04, OUR-BIM-01, OUR-KG-07, PIT-P0035, PIT-P0037
- Most-cited files: chat.py, aibridge/kb/gen/x_commands.py, aibridge/kb/gen/x_api.py, aibridge/kb/gen/fetch_wiki.py, aibridge/kb/gen/build_knowledge.py, brief.py, addons/freecad.gears/freecad/gears/involutegear.py, edit.py

#### WS34 AutoCADFeel workbench (ribbon, commands, prefs) (3 issues; 0 need a C++ rebuild)
- Root cause: AutoCADFeel command details.
- Where: addon/AutoCADFeel/acadfeel/*
- Fix: Fix per issue.
- Verify: AutoCADFeel tests.
- Effort (estimate): 3 d from sizes (S 2 / M 1 / L 0). Risk: Low.
- Highest-priority ids: OUR-KG-04, PIT-P0805, PIT-P0020
- Most-cited files: addon/AutoCADFeel/acadfeel/cmdline.py, addon/AutoCADFeel/acadfeel/mirrorcmd.py, addon/AutoCADFeel/acadfeel/ribbon/widget.py

#### WS35 Add-ons used by our tools: correctness and FreeCAD 1.1 compatibility (39 issues; 0 need a C++ rebuild)
- Root cause: Add-on correctness on FreeCAD 1.1.4 for add-ons our tools call (rebar spacing, fasteners labels, sheet-metal, gears, Cables, FrameForge, Curves, pcb).
- Where: addons/<name>/...; write-ups addons_*.md
- Fix: Patch add-ons in our bundle; keep a patch list per add-on so add-on updates can be re-applied.
- Verify: Per add-on headless feature test.
- Effort (estimate): 33 d from sizes (S 30 / M 9 / L 0). Risk: Low; add-on updates may overwrite fixes (keep patches).
- Highest-priority ids: PIT-P1767, PIT-P1712, PIT-P1566, PIT-P1567, PIT-P1670, PIT-P1587, PIT-P1588, PIT-P1591, PIT-P1600, PIT-P1732
- Most-cited files: addons/FrameForge/freecad/frameforge/profile.py, addons/pcb/generateModels/PCBcreateCapacitor1.py, addons/sheetmetal/SheetMetalHem.py, addons/freecad.gears/freecad/gears/timinggear.py, addons/Reinforcement/BillOfMaterial/BillOfMaterial_SVG.py, addons/FrameForge/freecad/frameforge/_utils.py, addons/FrameForge/freecad/frameforge/create_profiles_tool.py, addons/LCInterlocking/lasercut/helper.py

#### WS36 Engineering workbenches (FEM, CAM, Assembly, Robot, OpenSCAD, Surface, ...): crash/data-loss only (55 issues; 14 need a C++ rebuild)
- Root cause: Engineering workbenches (FEM/CAM/Assembly/Robot/OpenSCAD/Surface): only crash/data-loss items selected.
- Where: freecad/Mod/CAM, Fem, Assembly, OpenSCAD, ...
- Fix: Fix only when cheap (S/M); otherwise disable the command in our build.
- Verify: Module tests.
- Effort (estimate): 94 d from sizes (S 29 / M 19 / L 7). Risk: Low.
- Highest-priority ids: PIT-P0841, PIT-P1027, PIT-P0979, PIT-P0997, PIT-P1326, GH-20211, GH-20192, GH-33405, GH-26301, GH-30281
- Most-cited files: freecad/Mod/CAM/PathScripts/PathUtils.py, freecad/Mod/CAM/Path/Post/UtilsParse.py, freecad/Mod/AddonManager/addonmanager_python_deps.py, freecad/Mod/CAM/Path/Main/Gui/Fixture.py, freecad/Mod/OpenSCAD/importCSG.py, freecad/Mod/AddonManager/Widgets/addonmanager_widget_readme_browser.py, freecad/Mod/Assembly/CommandCreateView.py, freecad/Mod/CAM/Path/Tool/docobject/ui/docobject.py

#### WS37 Core App/Base: document model, properties, other (34 issues; 31 need a C++ rebuild)
- Root cause: Core App/Base remaining crashes and data paths (placement edits overwrite all selected, XML reader edge cases, hidden documents).
- Where: freecad/App/Document.cpp, Application.cpp, Base/Reader.cpp, Writer.cpp, Placement.cpp
- Fix: Fix per issue.
- Verify: App tests + repro files.
- Effort (estimate): 60 d from sizes (S 11 / M 21 / L 2). Risk: Medium.
- Highest-priority ids: GH-32406, GH-30113, GH-34693, GH-25757, GH-32877, GH-30835, GH-34763, GH-33704, GH-13474, GH-5667
- Most-cited files: freecad/App/Document.cpp, freecad/Gui/Document.cpp, freecad/Base/Writer.cpp, freecad/Base/Placement.cpp, freecad/Base/Rotation.cpp, freecad/Base/Reader.cpp, freecad/App/DocumentObserverPython.cpp, aibridge/AIBridge/aibridge/guards.py

#### WS38 Gui core: other UI behaviour (44 issues; 15 need a C++ rebuild)
- Root cause: Remaining Gui/BIM UI behaviour.
- Where: freecad/Gui/*, Mod/BIM/bimcommands/*
- Fix: Fix per issue.
- Verify: GUI scripted checks.
- Effort (estimate): 84 d from sizes (S 11 / M 30 / L 3). Risk: Low.
- Highest-priority ids: OUR-STAB-05, GH-18395, GH-31869, GH-17221, GH-32647, GH-24939, GH-26251, GH-19620, GH-10046, GH-26091
- Most-cited files: InitGui.py, freecad/Mod/BIM/ArchReference.py, freecad/Gui/ViewProviderLink.cpp, freecad/Gui/ManualAlignment.cpp, freecad/Gui/Placement.cpp, freecad/Gui/Dialogs/DlgMacroExecuteImp.cpp, freecad/Gui/Dialogs/DlgParameterImp.cpp, freecad/Mod/Show/SceneDetails/ObjectClipPlane.py

## 4. Phased roadmap

### Phase 0 (148 issues)

Blockers. Order: (a) secure the work and make verification trustworthy: REPO-01 commit, KG-01/KG-02 test exit codes, REPO-02 re-base patches on 1.1.4; (b) stand up the C++ build of cpp/FreeCAD (pixi env is installed per cpp/fetch.log; .git points to an unmounted drive, so initialise a local git baseline first) because KG-12, KG-11, BIM-04's root and the C++ crash guards need it; (c) WS01 memory/undo/freeze; (d) WS02 security; (e) the crash/data-loss list, Python and our code first, C++ batched into one rebuild.

By workstream: WS01 20, WS11 16, WS03 14, WS02 12, WS37 10, WS09 9, WS20 8, WS13 7, WS08 5, WS25 5, WS27 5, WS12 4, WS35 4, WS07 3, WS04 3, WS15 3, WS05 3, WS33 3, WS10 2, WS19 2, WS26 2, WS17 2, WS18 2, WS23 1, WS24 1, WS16 1, WS38 1.
By layer: FreeCAD-C++ 83, FreeCAD-Python 28, ours 25, add-on 12; by type: crash 65, data-loss 40, memory 13, security 13, wrong-result 6, performance 5, process 2, test-harness 2, ux 2.
Effort from sizes (estimate): ~268 person-days.

Phase 0 contents (all rows, highest score first):

| id | type | layer | WS | title |
|---|---|---|---|---|
| OUR-BIM-07 | data-loss | FreeCAD-Python | WS13 | IFC export: subtraction holes missing (#30614) and App::Link objects missing (#32883) |
| OUR-KG-10 | crash | FreeCAD-C++ | WS13 | GeoFeatureGroup cycle guard inserts this instead of group; MappedName over-reads one byte; EXTENSION_PROXY_ONE |
| PIT-P1500 | data-loss | add-on | WS03 | NormalShape2 constructor typo in CurvedSegment and InterpolatedMiddle |
| PIT-P1826 | data-loss | add-on | WS03 | parseSexp drops newlines between tokens |
| PIT-P1831 | crash | add-on | WS03 | Unfold sketches with bend labels crash headless |
| GH-16905 | crash | FreeCAD-C++ | WS20 | Exception handling in GUIApplication::notify causes crashes on macOS |
| GH-13152 | crash | FreeCAD-C++ | WS07 | Crash on Redo (hard to reproduce) |
| PIT-P0482 | crash | FreeCAD-C++ | WS03 | ChamferAPI stub and error text wrong |
| PIT-P0732 | crash | FreeCAD-C++ | WS10 | Export crashes without template |
| GH-26144 | crash | FreeCAD-C++ | WS20 | macOS: FreeCAD freezes when the laptop wakes up from suspension |
| OUR-BIM-05 | data-loss | FreeCAD-C++ | WS23 | DXF export loses content: Draft texts/dims/points dropped, layers = object labels, TechDraw page DXF drops BIM |
| GH-14471 | data-loss | FreeCAD-C++ | WS08 | Expressions: QuantitySpinBox loses value - (reverting back to previous set rawValue) |
| OUR-BIM-10 | crash | FreeCAD-C++ | WS25 | TechDraw crashes: deleting a page with dimensions (#33799), PDF export of a never-opened page (#33798) |
| GH-21399 | data-loss | FreeCAD-Python | WS11 | BIM: Spatial structure of exported IFC corrupted when more than 1 building object is present |
| GH-16410 | data-loss | FreeCAD-Python | WS11 | BIM: FreeCAD reports file not saved in Hybrid IFC mode when it was saved |
| GH-30006 | crash | FreeCAD-C++ | WS27 | TechDraw: Crash when adding dimension |
| OUR-STAB-04 | crash | ours | WS01 | e2e people run stopped after 3 of 4 messages with no error logged |
| PIT-P1501 | data-loss | add-on | WS03 | GUI-only calls inside recompute |
| GH-32406 | crash | FreeCAD-C++ | WS37 | crash modifying thread in 26.3 |
| GH-27722 | crash | FreeCAD-C++ | WS13 | Core: grouped commands in taskwatcher list can cause a crash |
| GH-30113 | crash | FreeCAD-C++ | WS37 | Crash when importing a KiCAD Board with KiCADStepUp addon |
| GH-16924 | crash | FreeCAD-C++ | WS19 | Stylesheets: SIGSEGV when changing theme |
| GH-14525 | data-loss | FreeCAD-C++ | WS11 | UI: tab bar position modifications are not saved  |
| OUR-STAB-06 | crash | FreeCAD-C++ | WS04 | macOS Qt 6.8.3 crashes: QMacAccessibilityElement dealloc SIGSEGV on 1.1.4 |
| OUR-STAB-07 | crash | FreeCAD-C++ | WS10 | Std_Expressions.isActive() before its button exists crashes FreeCAD (null pointer) |
| OUR-KG-12 | memory | FreeCAD-C++ | WS01 | PersistencePy.restoreContent never releases its Py_buffer: every object the window unpacks from the worker pin |
| GH-27443 | crash | FreeCAD-C++ | WS25 | SVG: importing specific SVG results in FreeCAD becoming unstable and unresponsive (crashes when trying to quit |
| GH-34693 | crash | FreeCAD-C++ | WS37 | 26.3rc3 crashes after .3mf export |
| GH-25757 | crash | FreeCAD-C++ | WS37 | Core: How to diagnose random freezes in performance (RC1) |
| GH-34537 | crash | FreeCAD-C++ | WS12 | Crash when opening document context menu with cyclic cross-document dependencies |
| GH-27778 | crash | FreeCAD-C++ | WS27 | TechDraw: PrintAll using Microsoft PDF To File generates QPainter error messages |
| GH-27448 | crash | FreeCAD-C++ | WS20 | MacOS: Crash when attaching sketch with 'Normal To Edge' to concentric vertex + circle |
| GH-21218 | crash | FreeCAD-C++ | WS11 | Recovering after a crash with file with links |
| GH-33900 | crash | FreeCAD-C++ | WS27 | TechDraw: FreeCAD aborts abruptly when views are deleted while they are still being calculated in the backgrou |
| GH-31987 | crash | FreeCAD-C++ | WS03 | CLI: `freecadcmd -c` crashes with "filesystem error: status: File name too long" when `FreeCADGui.showMainWind |
| PIT-P0032 | data-loss | ours | WS01 | blender_live camera lost: json not imported |
| PIT-P0042 | data-loss | ours | WS11 | kicad_route overwrites its unrouted backup |
| PIT-P0051 | crash | ours | WS07 | peek cannot undo side effects outside the transaction |
| PIT-P0054 | data-loss | ours | WS13 | Same-titled sheets replace each other's page |
| PIT-P0064 | data-loss | ours | WS15 | build_knowledge --out still overwrites reference.sqlite |
| PIT-P0338 | data-loss | FreeCAD-Python | WS24 | IfcProperties accept never creates the property map |
| PIT-P0343 | data-loss | FreeCAD-Python | WS03 | DxfImportMode is overwritten by dxfImportAs* booleans |
| PIT-P0354 | data-loss | FreeCAD-Python | WS11 | scale() corrupts scale vector after an ImagePlane |
| PIT-P0365 | data-loss | FreeCAD-Python | WS12 | Material Merge Duplicates deletes unique materials |
| PIT-P0395 | data-loss | FreeCAD-Python | WS26 | archDimTracker.setColor turns color into tuple |
| PIT-P0411 | data-loss | FreeCAD-Python | WS11 | ShapeString panel changes global DontUseNativeDialog |
| PIT-P0418 | data-loss | FreeCAD-Python | WS25 | TechDraw SVG patterns dropped |
| PIT-P0420 | data-loss | FreeCAD-Python | WS26 | autogroup Part scale check |
| PIT-P0421 | crash | FreeCAD-Python | WS07 | ToDo leaves transaction open on error |
| PIT-P0423 | crash | FreeCAD-Python | WS08 | Status-bar custom scale is unguarded |
| PIT-P1216 | data-loss | FreeCAD-Python | WS03 | stpZ and glTF type entries need the GUI |
| PIT-P1302 | data-loss | FreeCAD-Python | WS12 | Assigning Feature.Mesh overwrites Placement |
| PIT-P1666 | crash | add-on | WS03 | Flexible tabs broken on FreeCAD 1.1 |
| PIT-P1767 | crash | add-on | WS35 | aibridge gear_edit crashes on TimingGear |
| GH-22695 | crash | FreeCAD-C++ | WS17 | Coin: FreeCAD crashes after startup when any menu item relating to files is pressed (workaround: downgrade to  |
| GH-31356 | crash | FreeCAD-C++ | WS20 | macOS: Crash on program open with Document recovery |
| GH-30967 | crash | FreeCAD-C++ | WS11 | FreeCAD crashes, document recovery stalls out. |
| GH-30179 | crash | FreeCAD-C++ | WS20 | SIGSEGV in NavigationStyle::openPopupMenu when right-clicking 3D view during file load recompute (TinkerCAD na |
| GH-28291 | crash | FreeCAD-C++ | WS20 | OCC: chamfer/fillet (both) crash freeCAD on macOS (Access Violation on Windows) |
| GH-31646 | crash | FreeCAD-C++ | WS11 | Weird save behaviour - document saved, but crash reloads older version |
| GH-24488 | data-loss | FreeCAD-C++ | WS11 | Core: Changes made by theme editor not saved after restart |
| GH-32877 | crash | FreeCAD-C++ | WS37 | Core: `FreeCAD.openDocument(path, hidden=True)` with `hidden=True` results in Crash |
| GH-31313 | crash | FreeCAD-C++ | WS18 | Navigation: Core: Crash in GestureNavigationStyle::EventQueue::forwardAll due to std::queue::pop re-entrancy / |
| GH-24467 | crash | FreeCAD-C++ | WS11 | Core: Corrupted file after a crash |
| OUR-KG-23 | security | add-on | WS02 | Opening an untrusted .FCStd can run code: LCInterlocking rebuilds saved parameter lists with eval() on file te |
| PIT-P0238 | data-loss | FreeCAD-C++ | WS03 | SoQtOffscreenRenderer FBO outlives its context |
| PIT-P0616 | crash | FreeCAD-C++ | WS09 | Dangling pcActiveBody capture |
| PIT-P0706 | data-loss | FreeCAD-C++ | WS27 | DrawPagePy.getViews base wrappers |
| PIT-P0757 | crash | FreeCAD-C++ | WS03 | Hatch replace prompt ignores No |
| PIT-P0775 | data-loss | FreeCAD-C++ | WS11 | TaskHatch cancel after create corrupts hatch |
| PIT-P1236 | data-loss | FreeCAD-C++ | WS13 | Extrusion direction lost for ARC/SPLINE |
| PIT-P1240 | data-loss | FreeCAD-C++ | WS25 | Export loses rational weights |
| PIT-P1319 | data-loss | FreeCAD-C++ | WS25 | OBJ n-gons and odd vertex lines are silently dropped |
| PIT-P1320 | data-loss | FreeCAD-C++ | WS13 | OBJ group names and MTL colours lost by ordering |
| GH-34079 | crash | FreeCAD-C++ | WS18 | GUI: FreeCAD crashes on opening a document with deeply nested camera settings |
| GH-19783 | data-loss | FreeCAD-C++ | WS13 | Link: Selected file loses focus after manual link creation |
| GH-33356 | data-loss | FreeCAD-C++ | WS15 | GUI: Model Panel (tree view) loses context when switching to different project and back |
| GH-31240 | crash | FreeCAD-C++ | WS17 | Core: toggling Freeze or Suppressed hides feature-specific menu actions until focused away from |
| GH-30835 | crash | FreeCAD-C++ | WS37 | Core: FreeCAD crashing on longer operations |
| GH-34763 | crash | FreeCAD-C++ | WS37 | Freecad crashes when exporting a Mirrored object. |
| GH-32085 | crash | FreeCAD-C++ | WS20 | macOS: Qt stylesheet/theme causes heap corruption ("Corruption of free object: msizes disagree"), aborts withi |
| GH-31793 | crash | FreeCAD-C++ | WS03 | SIGSEGV in QApplicationPrivate::setFocusWidget shortly after closing a task dialog (macOS) |
| GH-22482 | data-loss | FreeCAD-C++ | WS11 | Toponaming: Dimensions in TechDraw corrupted after change to sketch of wall in Sketcher |
| OUR-BIM-04 | crash | FreeCAD-C++ | WS08 | Unit typo ('1 metre', '1 m 5 s') segfaults FreeCAD (#34752) |
| GH-33876 | crash | FreeCAD-C++ | WS05 | Preferences: crash when setting locale to Italian when migrating from v1.0 to v1.1.4 |
| GH-32084 | crash | FreeCAD-C++ | WS16 | Preferences: PreferencePagePython drops Python object reference before child widgets are destroyed, crashing o |
| OUR-PERF-01 | memory | ours | WS01 | Undo stack holds ~70 MB per AI step on a G+3 building; the window keeps 50 steps (~3.5 GB worst case) |
| OUR-PERF-02 | memory | ours | WS01 | Memory grows through a session and passes the 3.5 GB target |
| OUR-STAB-01 | memory | ours | WS01 | App gets stuck with high memory on long sessions |
| OUR-KG-11 | security | FreeCAD-C++ | WS02 | Restore allowlist accepts any already-imported module (crafted FCStd) |
| PIT-P0066 | crash | ours | WS33 | Collectors fail or stick silently |
| PIT-P0339 | data-loss | FreeCAD-Python | WS08 | IfcQuantities adds wrong Qto and wrong values |
| PIT-P0408 | crash | FreeCAD-Python | WS08 | Array panels parse text with unguarded Units.Quantity |
| GH-34546 | crash | FreeCAD-C++ | WS20 | macOS: FreeCAD 1.1.4 crashes during sketch plane selection with GUI automation; QMacAccessibilityElement deall |
| GH-34140 | crash | FreeCAD-C++ | WS04 | macOS: SIGSEGV in QMacAccessibilityElement dealloc with FreeCAD 1.1.4 / Qt 6.8.3 when requesting screen contex |
| GH-33704 | crash | FreeCAD-C++ | WS37 | Crash when scale + transform using gimbal |
| GH-13474 | crash | FreeCAD-C++ | WS37 | FC shall not just crash and disappear from screen when encountering an exception. |
| GH-19066 | memory | FreeCAD-Python | WS04 | Performance: PySide6/shiboken6 object memory leak (`BIM`, `CAM`, ...) |
| OUR-STAB-05 | crash | FreeCAD-C++ | WS38 | Notification popup self-deadlock when Qt warns during popup creation |
| PIT-P0038 | security | ours | WS01 | Pickled steps from user-writable dir |
| PIT-P0178 | data-loss | FreeCAD-C++ | WS09 | Parameter lock timeout yields empty unsaved preferences |
| PIT-P0330 | security | FreeCAD-Python | WS02 | IFC parametric restore imports classes named in the file |
| PIT-P0485 | data-loss | FreeCAD-C++ | WS03 | BSplineCurve2d.buildFromPoles corrupts Py_False |
| PIT-P1241 | crash | FreeCAD-C++ | WS09 | Misc reader issues |
| GH-34698 | crash | FreeCAD-C++ | WS12 | Crash when a macro runs many recomputes directly from the Macro dialog or the Python console (works when defer |
| GH-33749 | crash | FreeCAD-C++ | WS19 | Crash when applying stylesheets |
| GH-18353 | data-loss | FreeCAD-C++ | WS11 | Panel sizes are not saved/restored |
| GH-5667 | crash | FreeCAD-C++ | WS37 | Add exception stacktrace upload function (AKA crash reporting) |
| PIT-P0774 | security | FreeCAD-C++ | WS27 | TaskCustomizeFormat printf with user format |
| OUR-UP-03 | memory | FreeCAD-C++ | WS09 | Memory leak regression (#19274): port the fix into our build |
| OUR-KG-13 | wrong-result | ours | WS01 | attach_containers matches exact view-provider class names: restored BSpline/BezCurve/Fillet wires, Labels and  |
| PIT-P0346 | memory | FreeCAD-Python | WS09 | importSVG export leaks hidden doc |
| PIT-P0367 | memory | FreeCAD-Python | WS09 | AreaCalculator leaks TechDraw debug pref |
| PIT-P1325 | crash | FreeCAD-Python | WS05 | intersection() with 3+ children crashes import |
| PIT-P1712 | crash | add-on | WS35 | RebarsTotalLength as first column crashes SVG |
| PIT-P0145 | data-loss | FreeCAD-C++ | WS15 | BitmapFactory mergePixmap On state |
| OUR-REPO-01 | process | ours | WS01 | The worker pipeline, asset tools and all work since 2026-12-04 17:23 are not committed |
| PIT-P1567 | crash | add-on | WS35 | Combined bevels crash cut-angle text |
| PIT-P1670 | data-loss | add-on | WS35 | _allowed typos silently drop kwargs |
| OUR-LIB-03 | performance | ours | WS01 | Placed mesh assets are embedded in full in the .FCStd, once per placement |
| OUR-PERF-03 | performance | ours | WS01 | Storey/site merged shapes dominate the file (and each undo step) |
| PIT-P0274 | crash | FreeCAD-C++ | WS03 | Null derefs in selection paths |
| OUR-REPO-02 | process | ours | WS05 | FreeCAD patches were made on upstream main (b2f7b0e), never tested against the 1.1.4 tag |
| PIT-P0340 | memory | FreeCAD-Python | WS11 | Assorted bugs in part 2 |
| PIT-P0728 | memory | FreeCAD-C++ | WS11 | Property lists use raw pointers |
| PIT-P1271 | memory | FreeCAD-C++ | WS09 | MeasureBase proxy bridge hazards |
| PIT-P1458 | memory | FreeCAD-C++ | WS09 | setStyle add leaks styles across range (confirmed) |
| PIT-P1462 | memory | FreeCAD-C++ | WS09 | Style toggle commands copy other styles (confirmed) |
| PIT-P0033 | wrong-result | ours | WS01 | _alive defined twice |
| PIT-P0034 | wrong-result | ours | WS01 | run_one leaves overlays / drops steps |
| PIT-P0036 | wrong-result | ours | WS01 | Pipeline turn not ended on FailedToStart |
| PIT-P0092 | wrong-result | FreeCAD-Python | WS02 | Init.py runs in a function-local exec namespace |
| OUR-PERF-04 | performance | ours | WS01 | FCStd size grows with each placed person/asset (meshes stored inline) |
| OUR-PERF-08 | performance | ours | WS01 | Open/re-open and RSS cost of the add-ons + our UI |
| OUR-STAB-02 | performance | ours | WS01 | Window still pauses 2.5-13 s around AI turns (requirement: no freeze) |
| OUR-KG-01 | test-harness | ours | WS33 | Test scripts always exit 0; failures only visible as printed FAIL |
| PIT-P0242 | security | FreeCAD-C++ | WS02 | Start-up can block on migration dialog |
| PIT-P0680 | security | FreeCAD-C++ | WS02 | Paste executes clipboard Python |
| PIT-P1867 | security | add-on | WS02 | eval of untrusted data |
| PIT-P0069 | wrong-result | FreeCAD-C++ | WS01 | Undo is off by default outside the GUI |
| OUR-VW-02 | ux | FreeCAD-Python | WS01 | Draft tracker sheets (coloured rectangles / grid / snap markers) stay on screen after commands |
| OUR-KG-02 | test-harness | ours | WS33 | test_core.py:55 check passes whenever width != 500 (and/or precedence) |
| PIT-P0838 | security | FreeCAD-Python | WS02 | Proxy settings bugs |
| PIT-P0848 | security | FreeCAD-Python | WS02 | Uninstall trusts addon content |
| PIT-P1163 | security | FreeCAD-Python | WS02 | Nastran export exec and None |
| PIT-P1606 | security | add-on | WS02 | pre-commit hook needs Qt Linguist |
| OUR-PERF-07 | ux | ours | WS01 | Sidecar history and backups pile up next to documents |
| PIT-P1443 | security | FreeCAD-C++ | WS02 | No default firewall: arbitrary code execution |

### Phase 1 (402 issues)

Shared root causes: headless guards (WS03), PySide6 shims (WS04), API renames (WS05), Py3 rot (WS06), transactions (WS07), units (WS08), refcounting with an ASan/LSan build (WS09), C++ null-guard sweep (WS10), plus medium-relevance crash/data-loss issues that are only code-read or reported so far.

By workstream: WS03 65, WS29 57, WS09 36, WS08 34, WS11 25, WS07 24, WS05 20, WS28 16, WS37 14, WS10 14, WS12 12, WS35 11, WS38 10, WS27 8, WS30 6, WS32 6, WS18 6, WS14 6, WS04 5, WS06 4, WS25 4, WS17 4, WS13 4, WS31 3, WS15 3, WS16 2, WS36 2, WS20 1.
By layer: FreeCAD-C++ 270, add-on 74, FreeCAD-Python 48, ours 10; by type: crash 124, data-loss 114, wrong-result 106, memory 36, ux 18, security 3, process 1.
Effort from sizes (estimate): ~616 person-days.

### Phase 2 (409 issues)

High-relevance correctness: BIM openings/levels/IFC (WS21-WS24), interchange (WS25), Draft (WS26), TechDraw sheets (WS27), our AI behaviour (WS33), macOS polish (WS20).

By workstream: WS25 55, WS13 34, WS38 32, WS26 32, WS14 31, WS27 30, WS24 24, WS33 22, WS23 21, WS11 21, WS20 18, WS15 18, WS12 16, WS22 13, WS21 13, WS35 6, WS18 6, WS37 5, WS17 4, WS34 3, WS29 2, WS30 1, WS32 1, WS16 1.
By layer: FreeCAD-Python 201, FreeCAD-C++ 151, ours 50, add-on 7; by type: wrong-result 273, ux 127, performance 9.
Effort from sizes (estimate): ~720 person-days.

### Phase 3 (148 issues)

Medium-relevance bugs above the score cut-off, low-relevance crashes and data loss (engineering workbenches WS36), add-on correctness (WS35).

By workstream: WS36 53, WS35 18, WS29 16, WS10 8, WS28 7, WS37 5, WS33 5, WS11 5, WS30 4, WS12 3, WS14 3, WS09 3, WS31 2, WS20 2, WS07 2, WS18 2, WS25 1, WS13 1, WS38 1, WS27 1, WS32 1, WS23 1, WS05 1, WS08 1, WS15 1, WS21 1.
By layer: FreeCAD-Python 61, FreeCAD-C++ 55, add-on 21, ours 11; by type: wrong-result 55, crash 49, data-loss 31, ux 6, performance 4, process 3.
Effort from sizes (estimate): ~194 person-days.

### Phase 4 (6 issues)

Selected feature requests (our FEAT-01..05 and a macOS/core request).

By workstream: WS33 3, WS14 1, WS18 1, WS20 1.
By layer: ours 5, FreeCAD-C++ 1; by type: missing-feature 6.
Effort from sizes (estimate): ~9 person-days.

## 5. Top 50 issues with a one-line fix

Hand-picked from the highest-scoring Phase 0-2 rows, keeping the pipeline, security and BIM/IFC/DXF paths first. The code facts listed under the table were checked in the 1.1.4 source or the installed app today.

| # | id | sources | title | layer | phase | WS | fix |
|--:|---|---|---|---|--:|---|---|
| 1 | OUR-REPO-01 | OUR:REPO-01 | The worker pipeline, asset tools and all work since 2026-12-04 17:23 are not com | ours | 0 | WS01 | Commit the uncommitted worker pipeline, asset tools and tests (38 modified + untracked files) to a branch before any fix work; user decides the push. |
| 2 | OUR-KG-01 | OUR:KG-01 PIT:P0001 | Test scripts always exit 0; failures only visible as printed FAIL | ours | 0 | WS33 | Make every aibridge test script exit 1 when any FAIL is printed (replace unconditional os._exit(0)); fix KG-02's and/or precedence at test_core.py:55. Prerequisite for verifying all other fixes. |
| 3 | OUR-REPO-02 | OUR:REPO-02 | FreeCAD patches were made on upstream main (b2f7b0e), never tested against the 1 | ours | 0 | WS05 | Re-apply the 4 freecad-patches on the 1.1.4 tree (cpp/FreeCAD) and record which hunks need rework; run the patch tests on the installed app. |
| 4 | OUR-KG-12 | OUR:KG-12 PIT:P0177 | PersistencePy.restoreContent never releases its Py_buffer: every object the wind | FreeCAD-C++ | 0 | WS01 | PersistencePyImp.cpp:133-155: release the Py_buffer on every path (RAII guard); same fix in PropertyContainerPyImp.cpp restorePropertyContent (P0111). C++ rebuild. |
| 5 | OUR-PERF-01 | OUR:PERF-01 | Undo stack holds ~70 MB per AI step on a G+3 building; the window keeps 50 steps | ours | 0 | WS01 | Stop copying storey/site BuildingPart shapes into each undo transaction (bimfast: transient/no-op storey Shape) and lower InitGui MaxUndoSize from 50 to a measured budget. |
| 6 | OUR-PERF-02 | OUR:PERF-02 | Memory grows through a session and passes the 3.5 GB target | ours | 0 | WS01 | After KG-12 + PERF-01, re-measure RSS per message on e2e_full_2311; then bisect remaining growth (GH#33926 geometry accumulation, GH#19066 shiboken). |
| 7 | OUR-STAB-01 | OUR:STAB-01 | App gets stuck with high memory on long sessions | ours | 0 | WS01 | Same root as PERF-02; add a worker RSS ceiling that saves, restarts the worker and resumes instead of hanging. |
| 8 | OUR-STAB-02 | OUR:STAB-02 | Window still pauses 2.5-13 s around AI turns (requirement: no freeze) | ours | 0 | WS01 | Unpack worker results in time-boxed slices on the event loop instead of one GUI-thread block; meter each slice. |
| 9 | OUR-STAB-04 | OUR:STAB-04 | e2e people run stopped after 3 of 4 messages with no error logged | ours | 0 | WS01 | Add a worker watchdog that logs exit code/traceback and marks the turn failed; fix the ViewProviderWire traceback seen in fc.out (via KG-13). |
| 10 | OUR-KG-13 | OUR:KG-13 | attach_containers matches exact view-provider class names: restored BSpline/BezC | ours | 0 | WS01 | attach_containers: dispatch on isinstance/Proxy.Type instead of exact class names so BSpline/BezCurve/Fillet/Label view providers get their helpers. |
| 11 | PIT-P0038 | PIT:P0038 | Pickled steps from user-writable dir | ours | 0 | WS01 | Window must not unpickle step files from a user-writable dir: switch to JSON (or HMAC-signed pickles with a per-session key) and make the pipe dir 0700. |
| 12 | OUR-PERF-03 | OUR:PERF-03 | Storey/site merged shapes dominate the file (and each undo step) | ours | 0 | WS01 | Do not store merged storey/site shapes in the file (they repeat child geometry: 68% of brep in E2E_House, measured); compute on demand for views. |
| 13 | OUR-LIB-03 | OUR:LIB-03 | Placed mesh assets are embedded in full in the .FCStd, once per placement | ours | 0 | WS01 | Place assets as App::Link to one hidden Mesh::Feature per asset so the mesh is stored once (same person stored twice today, measured). |
| 14 | OUR-KG-11 | OUR:KG-11 PIT:P0107 | Restore allowlist accepts any already-imported module (crafted FCStd) | FreeCAD-C++ | 0 | WS02 | PropertyPythonObject.cpp isAllowedModule: accept only modules under FreeCAD Mod/ and installed add-on packages, never arbitrary sys.modules entries. C++ rebuild. |
| 15 | OUR-KG-23 | OUR:KG-23 PIT:P1681 | Opening an untrusted .FCStd can run code: LCInterlocking rebuilds saved paramete | add-on | 0 | WS02 | LCInterlocking propertieslist.py:37: replace eval(obj_class) with a {name: class} lookup of the three allowed classes. |
| 16 | PIT-P0330 | PIT:P0330 | IFC parametric restore imports classes named in the file | FreeCAD-Python | 0 | WS02 | importIFCHelper.createFromProperties: allowlist Arch/Draft/BIM modules before importlib import; ignore other FreeCADAppObject values. |
| 17 | PIT-P1867 | PIT:P1867 | eval of untrusted data | add-on | 0 | WS02 | pcb add-on: replace eval on zip/.col/database strings with ast.literal_eval (or json). |
| 18 | PIT-P0680 | PIT:P0680 | Paste executes clipboard Python | FreeCAD-C++ | 0 | WS02 | Sketcher_Paste: parse the clipboard geometry/constraints as data instead of running it through doCommand. C++. |
| 19 | OUR-BIM-04 | OUR:BIM-04 GH#34752 | Unit typo ('1 metre', '1 m 5 s') segfaults FreeCAD (#34752) | FreeCAD-C++ | 0 | WS08 | QuantityPyImp.cpp:71-89: also catch Base::Exception (UnitsMismatchError, overflow) and raise ValueError, so '1 metre' cannot abort; keeps our Python guard as a second layer. C++ rebuild. |
| 20 | PIT-P0408 | PIT:P0408 | Array panels parse text with unguarded Units.Quantity | FreeCAD-Python | 0 | WS08 | Draft array task panels (task_orthoarray/polararray/circulararray :48-52): run input through the patched check_quantity_string before Units.Quantity. |
| 21 | OUR-STAB-07 | OUR:STAB-07 | Std_Expressions.isActive() before its button exists crashes FreeCAD (null pointe | FreeCAD-C++ | 0 | WS10 | CommandDoc.cpp:2165 StdCmdExpression::isActive: return early when the action group is not created yet (pcAction* are null). C++. |
| 22 | GH-31793 | GH#31793 | SIGSEGV in QApplicationPrivate::setFocusWidget shortly after closing a task dial | FreeCAD-C++ | 0 | WS03 | TaskView.cpp:683 removeDialog: use deleteLater() for ActiveCtrl/taskPanel instead of raw delete (focus widget dangling, macOS SIGSEGV). C++. |
| 23 | GH-34537 | GH#34537 | Crash when opening document context menu with cyclic cross-document dependencies | FreeCAD-C++ | 0 | WS12 | Tree.cpp:1171: wrap getDependentDocuments() in try/catch in contextMenuEvent and report the cycle instead of aborting. C++. |
| 24 | GH-16905 | GH#16905 | Exception handling in GUIApplication::notify causes crashes on macOS | FreeCAD-C++ | 0 | WS20 | Catch Base::Exception inside Measurement.cpp and other Qt event handlers before it propagates into GUIApplication::notify (macOS aborts, QTBUG-97061). C++. |
| 25 | OUR-STAB-06 | OUR:STAB-06 | macOS Qt 6.8.3 crashes: QMacAccessibilityElement dealloc SIGSEGV on 1.1.4 | FreeCAD-C++ | 0 | WS04 | QMacAccessibilityElement dealloc crash (GH#34140/#34546): test a Qt 6.8.x patch release in the bundle; meanwhile never drive our GUI via macOS accessibility in tests. |
| 26 | GH-32085 | GH#32085 | macOS: Qt stylesheet/theme causes heap corruption ("Corruption of free object: m | FreeCAD-C++ | 0 | WS20 | Bisect FreeCAD.qss rules with the GH reproducer and drop the rule that corrupts the heap on macOS from our default theme. |
| 27 | GH-34698 | GH#34698 | Crash when a macro runs many recomputes directly from the Macro dialog or the Py | FreeCAD-C++ | 0 | WS12 | Scripted recompute loops crash after QPainter warnings: stop repaints inside Document::recompute when called from a macro/console (our AI loops hit this path); reproduce with the GH macro first. |
| 28 | GH-32877 | GH#32877 | Core: `FreeCAD.openDocument(path, hidden=True)` with `hidden=True` results in Cr | FreeCAD-C++ | 0 | WS37 | openDocument(path, hidden=True) must not become ActiveDocument nor create a 3D view; fix in Gui::Application document slots. C++. |
| 29 | GH-31987 | GH#31987 | CLI: `freecadcmd -c` crashes with "filesystem error: status: File name too long" | FreeCAD-C++ | 0 | WS03 | freecadcmd -c: treat the -c argument as code, never stat() it as a path (std::filesystem error on long scripts). Our worker uses freecadcmd. C++. |
| 30 | OUR-BIM-10 | OUR:BIM-10 GH#33798 GH#33799 | TechDraw crashes: deleting a page with dimensions (#33799), PDF export of a neve | FreeCAD-C++ | 0 | WS25 | TechDraw DrawPage::unsetupObject deletes dependents bottom-up (port AstoCAD b851276) and exportPageAsPdf works without an opened MDI page; aibridge deletes dims first as mitigation. C++. |
| 31 | GH-33900 | GH#33900 | TechDraw: FreeCAD aborts abruptly when views are deleted while they are still be | FreeCAD-C++ | 0 | WS27 | DrawViewPart: cancel/wait for running QtConcurrent futures in unsetupObject before the view is destroyed. C++. |
| 32 | OUR-KG-10 | OUR:KG-10 PIT:P0088 PIT:P0095 | GeoFeatureGroup cycle guard inserts this instead of group; MappedName over-reads | FreeCAD-C++ | 0 | WS13 | GeoFeatureGroupExtension.cpp:118/127 insert(group) not insert(this); MappedName.h:62-73 subtract the prefix length from size. C++. |
| 33 | GH-31646 | GH#31646 | Weird save behaviour - document saved, but crash reloads older version | FreeCAD-C++ | 0 | WS11 | Recovery must not restore an autosave older than the last successful save: compare recovery and file timestamps before offering/using it. C++. |
| 34 | OUR-BIM-07 | OUR:BIM-07 GH#30614 GH#32883 | IFC export: subtraction holes missing (#30614) and App::Link objects missing (#3 | FreeCAD-Python | 0 | WS13 | exportIFC.get_architectural_contents: expand App::Link/link arrays to (base, placement) and export subtraction holes; test on E2E_House (711 links). |
| 35 | OUR-BIM-05 | OUR:BIM-05 GH#30675 | DXF export loses content: Draft texts/dims/points dropped, layers = object label | FreeCAD-C++ | 0 | WS23 | DXF export: write Draft texts, dimensions and points as DXF entities and keep layers by Draft Layer, not labels (ImpExpDxf.cpp). C++. |
| 36 | GH-21399 | GH#21399 | BIM: Spatial structure of exported IFC corrupted when more than 1 building objec | FreeCAD-Python | 0 | WS11 | exportIFC: build IfcRelAggregates per Building and assign storeys to their own building when several exist. |
| 37 | PIT-P0338 | PIT:P0338 | IfcProperties accept never creates the property map | FreeCAD-Python | 0 | WS24 | BimIfcProperties.py:406 typo 'IfcPRoperties' -> 'IfcProperties' (verified in installed app); then edits for objects without the map are saved. |
| 38 | PIT-P0339 | PIT:P0339 | IfcQuantities adds wrong Qto and wrong values | FreeCAD-Python | 0 | WS08 | BimIfcQuantities.add_qto: select the Qto by key (sorted label -> key map), not list index, and fill each property from its own column. |
| 39 | PIT-P0365 | PIT:P0365 | Material Merge Duplicates deletes unique materials | FreeCAD-Python | 0 | WS12 | ArchMaterial.mergeByName: skip the material itself when looking for an original, so unique materials are not deleted. |
| 40 | OUR-KG-14 | OUR:KG-14 PIT:P0391 | Merge Layer Duplicates strips trailing digits, so 'Floor 1' and 'Floor 2' get me | FreeCAD-Python | 2 | WS26 | view_layer.merge_by_name (line 607): only strip copy suffixes ('001'), never a trailing number that is part of the name ('Floor 1'). |
| 41 | OUR-BIM-02 | OUR:BIM-02 | BIM windows/doors fail to cut hosts in clones, arrays, links, second walls, or a | FreeCAD-Python | 2 | WS13 | Openings: resolve Link/Clone/Array hosts to their base for subtraction, and re-cut hosts after wall base edits (L; design note in qa/github_fixes.md). |
| 42 | PIT-P0418 | PIT:P0418 | TechDraw SVG patterns dropped | FreeCAD-Python | 0 | WS25 | draftutils/utils.py load_svg_patterns: update App.svgpatterns in both branches so TechDraw pattern files are kept. |
| 43 | PIT-P0343 | PIT:P0343 | DxfImportMode is overwritten by dxfImportAs* booleans | FreeCAD-Python | 0 | WS03 | importDXF.readPreferences: honour DxfImportMode when set and never show the modal dialog headless (dxfShowDialog False under freecadcmd). |
| 44 | GH-17962 | GH#17962 | DXF: Position is not respected when exporting to DXF format | FreeCAD-Python | 2 | WS25 | DXF export of sketches ignores Placement: apply the object placement in SketchExportHelper (port AstoCAD 0537d35d). C++. |
| 45 | OUR-BIM-03 | OUR:BIM-03 GH#21495 | Units parser (C++): negative feet-inches, 10'-6", fractions, '1,200 mm' as 1.2,  | FreeCAD-C++ | 1 | WS08 | Quantity grammar: negative feet-inches, 10'-6", fractions, '1,200 mm', m² in GUI fields (QuantityParser.y/Lexer.l, regenerate). C++. |
| 46 | OUR-KG-16 | OUR:KG-16 PIT:P0379 PIT:P0380 | DraftGeomUtils offset(circle) returns None with trim off (used by ArchRoof eaves | FreeCAD-Python | 1 | WS03 | DraftGeomUtils.offset: support arcs/circles without trim (ArchRoof eaves) and export the circleFrom* helpers gui_arcs needs. |
| 47 | GH-14471 | GH#14471 | Expressions: QuantitySpinBox loses value - (reverting back to previous set rawVa | FreeCAD-C++ | 0 | WS08 | QuantitySpinBox: setting the `value` property must update rawValue so focus changes do not revert it. C++. |
| 48 | PIT-P1216 | PIT:P1216 | stpZ and glTF type entries need the GUI | FreeCAD-Python | 0 | WS03 | Import Init.py/stepZ.py: lazy-import ImportGui only when GuiUp so .stpZ/.glTF open in freecadcmd. |
| 49 | OUR-KG-18 | OUR:KG-18 PIT:P1219 | STEP assets placed by the AI lose their colours: Import.insert returns face colo | ours | 1 | WS03 | assets.py:214: apply the colour list returned by Import.insert to the placed objects (DiffuseColor) when unpacked in the window. |
| 50 | OUR-AI-05 | OUR:AI-05 | AI's Python regrouping detached a door from its host wall | ours | 2 | WS21 | AI python tool: refuse/regrade Group edits on hosted doors/windows, or re-host them after regrouping; add a checker rule 'opening without host'. |

Checked in code today (read-only): QuantityPyImp.cpp catches only ParserError (lines 71-89); PersistencePyImp.cpp restoreContent has no PyBuffer_Release after PyObject_GetBuffer (134-155); CommandDoc.cpp:2165 isActive dereferences pcAction* members; TaskView.cpp:683 raw `delete ActiveCtrl`; Tree.cpp:1171 calls getDependentDocuments() without try; GeoFeatureGroupExtension.cpp:118/127 `history.insert(this)`; installed BimIfcProperties.py:406 'IfcPRoperties'; installed view_layer.py:607 `rstrip("0123456789 ")`; installed ArchMaterial.mergeByName matches each material with itself first.

## 6. Risks

- Triage is rule-based and GitHub rows are typed from titles only. In a 40-row random sample of selected GitHub/pitfall rows (seed 20261206, my reading, taken before two regex fixes for 'window' and '(was: crash)'), 9 had a wrong type or workstream: mostly feature requests typed as bug/UX and code-quality pitfalls typed as crash. Re-check each row when a workstream starts; drop it if it is a feature or does not reproduce.
- Many selected rows are not reproduced in our build (code-read 455, upstream-confirmed 306, reported 247, our-build 105). Every fix starts with a reproduction in freecadcmd or a hidden GUI session; rows that do not reproduce close as 'not in 1.1.4 build'.
- Our 4 patches were made on upstream main, not the 1.1.4 tag (REPO-02); C++ fixes must target the 1.1.4 tree that the app was built from.
- C++ rebuild path is not set up: no build directory under cpp/FreeCAD, and its .git points to an unmounted drive. Until a build exists, C++ fixes cannot be tested; plan one rebuild per batch to limit re-signing of the .app.
- Add-on updates can overwrite add-on fixes: keep a patch per add-on and re-apply after updates.
- Qt/PySide upgrades (WS04/WS20) change the bundle and signing; treat as a separate release.
- Laptop heat: tests run one at a time under the lock; ASan builds and e2e replays are long and should be scheduled, not run in parallel.

## 7. What needs a C++ rebuild

560 of 1113 selected issues (50%) are in C++. By library:

| Library (cadkg module prefix) | Issues | in Phase 0 |
|---|--:|--:|
| freecad/Gui | 139 | 24 |
| freecad/Mod/TechDraw | 75 | 10 |
| freecad/App | 62 | 14 |
| freecad/Mod/PartDesign | 51 | 1 |
| freecad/Mod/Part | 43 | 4 |
| freecad/Mod/Sketcher | 34 | 1 |
| freecad/Base | 33 | 11 |
| freecad/Mod/Import | 17 | 3 |
| freecad/Mod/Mesh | 15 | 2 |
| (our-list rows, no module) | 14 | 7 |
| freecad/Mod/Material | 13 | 0 |
| freecad/Mod/Spreadsheet | 12 | 2 |
| freecad/Mod/CAM | 7 | 0 |
| freecad/Mod/Measure | 7 | 2 |
| freecad/Mod/Assembly | 5 | 0 |
| freecad/Mod/Fem | 5 | 0 |
| freecad/Mod/Start | 5 | 0 |
| freecad/Mod/MeshPart | 4 | 0 |
| freecad/Mod/Robot | 4 | 0 |
| freecad/Mod/Draft | 3 | 1 |
| freecad/Main | 2 | 0 |
| freecad/Mod/Points | 2 | 0 |
| freecad | 1 | 0 |
| freecad/Mod/Cloud | 1 | 0 |
| freecad/Mod/Inspection | 1 | 0 |
| freecad/Mod/JtReader | 1 | 0 |
| freecad/Mod/Sandbox | 1 | 0 |
| freecad/Mod/Surface | 1 | 0 |
| freecad/Mod/Web | 1 | 1 |
| freecad/Tools | 1 | 0 |

Phase 0 C++ items that justify setting up the build first: KG-12 (restoreContent buffer), KG-11 (restore allowlist), BIM-04 root (QuantityPy), STAB-07 (Std_Expressions), GH#31793 (TaskView delete), GH#34537 (Tree context menu), GH#16905 (exceptions through Qt notify), KG-10 (GeoFeatureGroup/MappedName), BIM-10/GH#33900 (TechDraw page/view deletion). Python-side mitigations exist or are possible for KG-12 (none clean: the leak is inside the binding), BIM-04 (guard in place), BIM-10 (bottom-up delete in aibridge).

## 8. Test strategy

- Runner rule for every test: `cd ~/workarea/ai-cad/aibridge && /usr/bin/lockf -t 900 .fc_test.lock sh -c 'cp .testcfg/user.cfg.seed .testcfg/user.cfg; OMP_NUM_THREADS=1 <app>/Contents/Resources/bin/freecadcmd -u .testcfg/user.cfg <test>.py'`. One FreeCAD at a time, never the user's FreeCAD, never port 47800, never the full suite at once.
- First make results trustworthy: KG-01/KG-02 (non-zero exit on FAIL), then every fix lands with a test that fails before and passes after.
- New shared suites, each small and run per workstream: (1) headless sweep (WS03): import + create + recompute + save + reopen every workbench/add-on feature with modal dialogs patched to raise; (2) unit-string table (WS08); (3) crafted-file security fixtures (WS02) with a sentinel file; (4) IFC/DXF golden files checked with IfcOpenShell/ezdxf (WS13/WS24/WS25); (5) transaction-on-error checks (WS07); (6) e2e replays with RSS and pause meters for WS01, compared to the numbers in ISSUES.md (PERF-02, STAB-02).
- C++ batches: ASan/LSan build once for WS09/WS10; normal build per batch, then the upstream test suites for the touched modules (TestApp, TestBIMApp, TestDraft, TechDraw, Sketcher) plus our suites, through the lock.
- GUI-only checks (dock restore, macOS theme, accessibility) run in a hidden window under the lock with scripted steps; anything that needs the visible GUI goes to the user's checklist.
- Each closed GitHub-derived row records: reproduced? (yes/no), test name, commit. Rows that do not reproduce in 1.1.4 close as such.

