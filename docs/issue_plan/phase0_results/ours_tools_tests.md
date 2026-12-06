# Phase 0 results: ours_tools_tests (2026-12-06)

Area: `aibridge/AIBridge/aibridge/tools/*.py`, `aibridge/tests/*.py`, `aibridge/kb/gen/*.py`.
All tests were run headless with freecadcmd 1.1.4 through the lockf command in PHASE0_BRIEF.md, one at a time.
Nothing was run in the FreeCAD window: every GUI-only effect below is marked as not checked in the window.

| id | status | files changed | what changed (one line) | how verified |
|---|---|---|---|---|
| OUR-KG-01 (PIT-P0001) | fixed + tested (headless files); fixed + untested (gui_*.py, need a window) | tests/_harness.py (new), all 50 tests/test_*.py, gui_walk.py, gui_walk2.py, gui_draft_helpers.py, gui_open_probe.py | Every test ends with `_harness.finish(...)`: exit 1 when a check failed or the script died before its summary; gui scripts end with `os._exit(1 if bad else 0)`; skipped parts print `SKIP` and the last line is `SKIP: [...]` instead of `ALL OK` | Four probe scripts: failing check -> exit 1, exception mid-script -> exit 1, skip -> exit 0 with `SKIP:` line, pass -> exit 0. Whole suite run twice (table below). gui_*.py only compile-checked |
| OUR-KG-02 (PIT-P0002) | fixed + tested | tests/test_core.py | goto check is now `ok and Height == 2500 and Width == 10` (the old `or Width != 500` made it pass always; the `100` in it was never true, a Part::Box starts 10 wide) | test_core: 23 ok, exit 0 |
| OUR-KG-01 can't-fail checks | fixed + tested | test_bim2.py, test_draft2.py, test_elec_io.py, test_extra_wb.py, test_viz_mfg.py, test_runtime_rework.py, test_kicad_backend.py, test_bimx.py, gui_draft_helpers.py, gui_walk2.py | Removed the always-true `or` branches (vastu, entrance, ramp, field text, hedge), `check(True, ...)` lines now test something or are SKIP/note lines, a misspelt `XWB_ONLY` now fails, missing OpenSCAD/PIL/ODA print SKIP, `kstep` NameError and `TOOLS[n]` KeyError removed | All made-strict checks pass on the real tools except the hedge one: its expected text was stale (`8.0 m`, the tool says `8.00 m`), expectation corrected, tool is right. Left as they are (weak but not always-true): test_play_guard:11, test_partdesign:221, test_qa_fixes:216, test_mfg:219, test_elec_io:67 |
| PIT-P0042 | fixed + tested | tools/kicad_backend.py, tests/test_kicad_backend.py | `route()` keeps the existing `.unrouted` backup when the board already has tracks; a fresh unrouted board still replaces it | New checks in test_kicad_backend (route twice with Freerouting/pcbnew stood in; real route also ran): 48 ok. Freerouting's exit code is still not read (a missing session file is already an error) |
| PIT-P0051 | fixed + tested (partly, see note) | tools/script.py, tests/test_app_x.py | peek refuses code with `.save(`, `.saveAs(`, `closeDocument(` before running; after running it also undoes transactions the code committed itself and closes models it opened; a model closed anyway is reported as an error instead of crashing | 3 new checks in test_app_x (109 ok). Not fixable here: files the code writes with plain `open()`; a commit when the undo stack is already at its size limit is not detected; undone steps stay on the redo stack until the next change |
| PIT-P0054 | fixed + tested | tools/sheetpage.py, tests/test_sheet_page.py | A page is only replaced when it belongs to the same sheet group (or to no sheet); another sheet with the same title gets `<title> page 2` | 2 new checks in test_sheet_page (24 ok); test_draft2, test_bim2, test_bimx, test_elec_io, test_plan still pass |
| PIT-P0064 | fixed + tested | kb/gen/build_knowledge.py | With `--out X.sqlite` the reference layer goes to `X.reference.sqlite` and the run summary to `X.last.json`; a missing `raw/bridge_tools.json` no longer stops the build | Ran the real build with `--out <scratch>/k.sqlite` (63.8 s): sha1 of kb/reference.sqlite, kb/knowledge.sqlite and gen/build_knowledge.last.json unchanged; the three files appeared in the scratch folder. The missing-json path was not run |
| PIT-P0066 | fixed + untested (x_commands and x_api need the window / write into kb/raw; fetch_wiki needs the network) | kb/gen/x_commands.py, kb/gen/x_api.py, kb/gen/fetch_wiki.py | x_commands creates `/tmp/kbfc`; x_api writes an error record for a module whose `.start` marker has no `.json` (crashed earlier) instead of skipping it silently; fetch_wiki caches an empty page only for HTTP 404, network errors are retried next run | Compile check only. Found while reading: 10 modules in kb/raw/api have a `.start` and no `.json` today (JointObject, MeshPart, PartDesign, Path.Main.Job, Path.Op.Adaptive/Drilling/Pocket/Profile, Path.Post.Processor, UtilsAssembly); 204 of 1102 kb/cache/*.wiki files are empty and cannot be told apart from real missing pages |
| OUR-LIB-03 + OUR-PERF-04 | fixed + tested headless; not checked in the window | tools/assets.py, tools/elec_io.py, tests/test_assets.py | Mesh assets are stored once per asset and size in a hidden group "Asset sources"; every placement is an App::Part holding App::Links to those meshes. export_file treats a link to a mesh as a mesh, so STL/OBJ export is unchanged | Measured (people:man_casual, 1.80 m, saved .FCStd): 1 placement 675,291 -> 678,123 bytes; 5 placements 3,367,765 -> 691,425 bytes. Reopened file: 5 placements, all links resolve. STL export before and after: same 35 objects, 207,180 facets, same bounding box. test_assets 25 ok (2 new sharing checks), test_perf, test_storey, test_interior, test_clash_scale, test_query pass |
| PIT-P1302 (our side) + KG-20 | fixed + tested | tools/assets.py, tests/test_assets.py | Placement is set to identity after `o.Mesh = m`; an OBJ that loads with 0 facets raises "the asset's window copy could not be read" before anything is created | New check in test_assets (bad OBJ refused, object count unchanged); the sharing check asserts link and source placements are identity |
| PIT-P1767 (our side) | fixed + tested | tools/edit.py, tests/test_edit.py | gear_edit describes gears without `module` (timing pulley: belt type, teeth, width), refuses module/pressure_angle on them with a hint, and only reports pitch_diameter when it can | 2 new checks in test_edit (53 ok): pulley teeth 20 -> 24 and width 9 mm; `module=2` on a pulley refused |
| OUR-REPO-02 | not-fixed by design (report only, patches not rewritten) | none | Dry-run of the 4 patches against a copy of the 1.1.4 files they touch | `patch -p1 --dry-run` (GNU patch 2.7.6), each patch alone and in order; findings below |

## Headless suite, final run (60 files, one at a time)

59 exit 0, 1 exit 1. `ok` = passing check lines.

| file | exit | ok | last line |
|---|---|---|---|
| test_app_x | 0 | 109 | ALL OK |
| test_assets | 0 | 25 | ALL OK |
| test_bim | 0 | 73 | FAILS: [] |
| test_bim2 | 0 | 138 | ALL OK |
| test_bimx | 0 | 103 | ALL OK |
| test_brief | 0 | 20 | ALL OK |
| test_ceiling_plan | 0 | 12 | ALL OK |
| test_chat_rollover | 0 | 14 | ALL OK |
| test_clash_scale | 0 | 16 | ALL OK |
| test_copy | 0 | 49 | FAILS: [] |
| test_core | 0 | 23 | ALL PASS |
| test_draft2 | 0 | 119 | ALL OK |
| test_draft2d | 0 | 105 | ALL OK |
| test_edit | 0 | 53 | ALL OK |
| test_edit_tools | 0 | 6 | ALL OK |
| test_elec2 | 0 | 77 | ALL OK |
| test_elec_io | 0 | 92 | ALL OK |
| test_extra_wb | 0 | 122 | SKIP: openscad_run (OpenSCAD is not installed) |
| test_finish_levels | 0 | 20 | ALL OK |
| test_geom | 0 | 51 | ALL OK |
| test_interior | 0 | 68 | ALL OK |
| test_kb | 0 | 10 | FAILS: [] |
| test_kicad_backend | 0 | 48 | ALL OK |
| test_lift_doors | 0 | 16 | ALL OK |
| test_long_timeline | 0 | 5 | ALL OK |
| test_mech_lib | 0 | 41 | ALL OK |
| test_mfg | 0 | 65 | ALL OK |
| test_observe | 0 | 21 | FAILS: [] |
| test_partdesign | 0 | 92 | ALL OK |
| test_parts2 | 0 | 194 | ALL OK |
| test_perf | 0 | 26 | ALL OK |
| test_pipeline | 0 | 17 | ALL OK |
| test_plan | 0 | 38 | ALL OK |
| test_play_guard | 0 | 14 | ALL OK |
| test_qa_fixes | 0 | 78 | ALL OK |
| test_qa_fixes2 | 0 | 41 | ALL OK |
| test_query | 0 | 83 | ALL OK |
| test_replay_audit | 0 | 10 | ALL OK |
| test_replay_edit | 0 | 29 | ALL OK |
| test_runtime_rework | 0 | 20 | ALL OK |
| test_science | 0 | 31 | ALL OK |
| test_sheet_page | 0 | 24 | ALL OK |
| test_spec_check | 0 | 20 | ALL OK |
| test_step_edit | 0 | 16 | ALL OK |
| test_storey | 0 | 61 | ALL OK |
| **test_timeline_guard** | **1** | 93 | FAILS: every read-only tool has test args (add safe ones for: asset_find, check, deliver, kicad_check, kicad_fab, kicad_footprint, kicad_route, kicad_write, peek, playbook, print_check, science_handoff, std_part_sizes) |
| test_units | 0 | 16 | FAILS: [] |
| test_viz_mfg | 0 | 135 | ALL OK |
| test_voice | 0 | 28 | FAILS: [] |
| test_p0_addon_curvedshapes (other agent) | 0 | 10 | ALL OK |
| test_p0_addon_frameforge_bevel (other agent) | 0 | 5 | ALL OK |
| test_p0_addon_lcinterlocking (other agent) | 0 | 12 | ALL OK |
| test_p0_addon_pcb (other agent) | 0 | 9 | ALL OK |
| test_p0_addon_rebar_bom_svg (other agent) | 0 | 7 | ALL OK |
| test_p0_addon_sexp (other agent) | 0 | 5 | ALL OK |
| test_p0_addon_sheetmetal_unfold (other agent) | 0 | 7 | ALL OK |
| test_p0_fcpy_bim (other agent) | 0 | 27 | ALL OK |
| test_p0_fcpy_draft (other agent) | 0 | 18 | ALL OK (a Traceback is printed in its output) |
| test_p0_fcpy_io (other agent) | 0 | 28 | ALL OK |
| test_p0_pipeline_fixes (other agent) | 0 | 24 | ALL OK |

Failure that the old "always exit 0" was hiding, left as it is (not edited to pass):
- **test_timeline_guard**: 13 read-only tools have no test arguments, so the "a read-only tool never moves the
  timeline" guard does not cover them. The same FAIL line prints with the untouched original test (checked), it
  just exited 0. Three of them (kicad_route, kicad_write, kicad_fab) are registered `mutates=False` although they
  write files.

First run only (fixed before the final run): test_sheet_page failed my own new check (a re-run piled up
"page 2", "page 3"; the tool fix was completed), test_viz_mfg failed on the stale hedge text described above.

## OUR-REPO-02: the 4 FreeCAD patches against 1.1.4

Method: the files each patch touches were copied from cpp/FreeCAD into the scratchpad; `patch -p1 --dry-run
--forward` per patch on the untouched copy, then the 4 applied in order on a second copy. Both gave the same
result. 206 hunks in total: 27 fail, 5 more cannot apply because their file does not exist in 1.1.4, 1 is
already in 1.1.4. The other hunks apply (many with line offsets, a few with fuzz 1-2).

| patch | hunks | failing on 1.1.4 |
|---|---|---|
| 0001 Python-side fixes | 58 | 9 fail: BIM/ArchComponent.py #2 (line 1561); BIM/bimtests/TestArchComponent.py #1; BIM/bimtests/TestArchWall.py #1; CAM/CMakeLists.txt #1; Draft/draftfunctions/offset.py #1; Draft/drafttests/test_svg.py #1; Draft/importSVG.py #1 (line 1431); Fem/feminout/writeFenicsXDMF.py #2; OpenSCAD/Init.py #1. File missing in 1.1.4 (3 hunks): Spreadsheet/SpreadsheetTests/TestImportXLSX.py, Spreadsheet/TestSpreadsheetApp.py (1.1.4 has test_importXLSX.py and TestSpreadsheet.py). Already in 1.1.4: Draft/Resources/ui/preferences-svg.ui |
| 0002 BIM/Draft importer fixes | 54 | 8 fail: BIM/Arch.py #4 #5 (lines 2552, 2573); BIM/bimcommands/BimSlab.py #2; BIM/importers/importDAE.py #1; BIM/nativeifc/ifc_observer.py #2; Draft/importDXF.py #2 (line 4946); Draft/importSVG.py #7 #8 |
| 0003 GitHub P1/P2 fixes | 73 | 9 fail: BIM/bimcommands/BimProjectManager.py #3; BIM/bimcommands/BimViews.py #2; BIM/importers/exportIFC.py #1; Draft/DraftGui.py #1; Draft/draftguitools/gui_selectplane.py #3; Draft/draftguitools/gui_snapper.py #2 #4; Draft/draftobjects/hatch.py #1; Tux/NavigationIndicatorGui.py #2. File missing in 1.1.4 (2 hunks): BIM/ArchCoveringGui.py, BIM/bimtests/TestArchCoveringGui.py (the covering tool is newer than 1.1) |
| 0004 Headless fixes | 21 | 1 fails: BIM/ArchVRM.py #3 (line 511) |

Not done: why each hunk fails (changed context vs code that does not exist in 1.1.4) and whether the installed
app already carries these fixes. A fifth file, 0006-phase0-cpp-fixes-UNBUILT.patch, appeared in the folder
during this work (another agent); it was not checked.

## Other things found (not in my rows, not changed)

- export_file to STL/OBJ ignores where a placed asset stands: 5 people 2 m apart export on top of each other at
  the origin (bounding box 686 mm wide). Same before and after my change.
- The spec check's IFC note counts every App::Link, so placed people now add to its "N linked element(s)" line.
- Deleting the hidden "Asset sources" group breaks every placed asset that links into it; deleting the last
  placement leaves its stored meshes behind.
- gui_open_probe.py has no checks; it now exits 1 only when it throws.
