# Review: slice `tests` (aibridge/tests) — 2026-12-06

Method: read-only. Nothing was run (no FreeCAD, no suite). Every number below comes from reading the files and from
Grep/regex counts over `tests/` and `AIBridge/aibridge/`; "would fail if reverted" is judged from the code and the
patches, not from a run.

## Verdict

**Approve with caveats.** There really are test cases: 61 `test_*.py` files, about 2,334 check call sites (the authors'
own run reports 2,719 passing check lines over 60 files), all 61 end through `_harness`, and 358 of 367 registered
tools are called by at least one functional test. The sampled tests compare real geometry and real files against
independently computed values, so they do prove the tools work headless.
They do **not** prove anything end to end: no test runs chat -> claude -> `fcad` -> worker process -> step file -> window,
and everything the user actually sees (window, animation, chat panel, GUI undo, Play) has no automated test that can
run unattended. A handful of checks still cannot fail, and some skips are silent.

## Findings

| severity | file:line | what is wrong | evidence | suggested fix |
|---|---|---|---|---|
| MAJOR | tests/ (whole suite); e.g. tests/test_pipeline.py:17 | No end-to-end test of the user path. Every tool test enters at `server.handle_line` in one freecadcmd process. `client/fcad` (127 lines, modified in this change set) is never executed by any test; no test starts the worker process, the socket (`server._accept/_read/_drain` are named in no test), or `claude`. | `return server.handle_line(json.dumps({"id": 1, "tool": _t, "args": a}))["result"]` is the entry in 42 of 61 files; `grep fcad tests/*.py` finds only text mentions (test_brief.py:26, :46; test_edit_tools.py:16). | One scripted smoke test: start the real worker, send 2-3 tool calls through `client/fcad`, assert the step file appears and `Pipeline.run_one` lands it. A fake `claude` executable that emits a fixed stream would let the chat panel be driven too. |
| MAJOR | tests/gui_walk.py:83, gui_walk2.py:124, gui_draft_helpers.py:53, gui_open_probe.py:31 | The only window-side tests cannot run unattended and are not part of any runner. They need a logged-in macOS window session, env `OUT` (and `MODEL` for gui_walk2), and must be launched by hand inside the GUI app; there is no launcher in `tests/`. A modal dialog or a hang never times out. `gui_open_probe.py` has 0 checks (it only logs and exits 0); `gui_core_setup.py` is a helper that registers a test-only tool, not a test. Authors' own report: "gui_*.py only compile-checked". | `OUT = os.environ["OUT"]` (gui_walk.py:8); `d = FreeCAD.openDocument(os.environ["MODEL"])` (gui_walk2.py:45); `lf.close(); os._exit(0)` after two `state(...)` log calls (gui_open_probe.py:31). | Add a launcher script with a wall-clock timeout that sets OUT/MODEL, runs each gui script, and fails on exit code or a missing `ALL OK` line. Give gui_open_probe real checks or rename it as a probe. |
| MAJOR | AIBridge/aibridge/chat.py, showcase.py, view3d.py, pipeline.py (coverage gap, seen from tests/) | User-visible behaviour has no automated test: chat panel (43 of 57 functions are named in no test), step animation/showcase (23 of 34), view3d (21 of 39 named in neither test_ nor gui_ files), pipeline window side (37 of 67: `worker_open`, `worker_call`, `begin`, `prepare`, `finish_turn`, `autosave`, `attach_containers`, ...). The 58 `FreeCAD.GuiUp` branches in `tools/*.py` (17 in elec_io.py alone) only ever run their headless side. | Headless tests assert the "would do" branch: `check(r["ok"] and r["applied"] is False and "zoom in 2x" in r["summary"], "camera zoom headless...")` (test_app_x.py:45); `check("look headless", registry.call("look", {})["ok"] is False and "GUI" in ...)` (test_observe.py:78). | Offscreen-Qt tests (as test_voice.py:56 already does) for chat stream parsing, step list, Play/goto; the GUI launcher above for the rest. |
| MINOR | tests/test_parts2.py:421 | Check cannot fail. The authors' report says the always-true `or` branches were removed; this one is still there. | `check(O("Pul").Shape.common(FreeCAD.ActiveDocument.getObjectsByLabel("Bore")[0].Shape).Volume < 1e-6 or True,` | Drop `or True` (and fix the lookup if "Bore" no longer exists after the cut). |
| MINOR | tests/test_p0_fcpy_ifc.py:163 | Check cannot fail: `src` is a `Part::Box`, which has no `IfcData`, so the `else True` side always runs. "The linked object is not changed by the export" is not tested. | `check(not src.IfcData if hasattr(src, "IfcData") else True, "GH#32883: the linked object is not changed by the export")` | Compare `src.PropertiesList` / a property snapshot before and after the export. |
| MINOR | tests/test_p0_addon_pcb.py:31 | One branch is `check(True, ...)`: when another SQLAlchemy is installed nothing about the fix is asserted there. | `check(True, "another SQLAlchemy is installed and wins: %s" % sqlalchemy.__file__)` | Assert `"/pcb/" not in norm(sqlalchemy.__file__)` in that branch, or print a note instead of counting a check. |
| MINOR | tests/test_play_guard.py:12 | Weak to the point of vacuous: true whenever `panel_blocked()` returns None, and otherwise true whenever any call was recorded. (Listed by the authors as "weak", left in.) | `check(replay.panel_blocked() is None or replay._rpc_at[0] > 0, "baseline readable")` | Delete; lines 13-18 already test the real behaviour. |
| MINOR | tests/test_play_guard.py:20-25 | Silent skip: if `aibridge.chat` does not import, 10 of the 14 checks do not run and the file still ends `ALL OK`, exit 0. Not routed through `_harness.skip`. | `except Exception as e:` / `chat = None` / `print("chat not importable headless: %r" % e)` | `_harness.skip(...)` and end with `_harness.summary`. |
| MINOR | tests/test_voice.py:39, :58 | Silent skips: without the built `voice/listen` helper or without PySide, the helper and panel-wiring checks (about 9 of 30) do not run, no SKIP line. | `if os.access(v.HELPER, os.X_OK):` ... `if QtCore and os.access(v.HELPER, os.X_OK):` | Add `else: _harness.skip(...)`. |
| MINOR | tests/_harness.py:14-16 | A run where things were skipped exits 0, and a file that executes zero checks also exits 0 with `ALL OK`. Exit code alone cannot tell "passed" from "did not run". No per-test timeout anywhere (a hang blocks forever; `lockf -t 900` only bounds the wait for the lock). | `print(fail_line if bad else "SKIP: %s" % skips if skips else "ALL OK")` then `finish(bad)` | Count checks in the harness and fail on 0; let a runner treat a `SKIP:` last line as its own state. |
| MINOR | aibridge/BUILD_BRIEF.md:25 (the documented way to run a test) | The documented command pipes freecadcmd into `grep`, so the shell returns grep's status, not the harness's. The exit-code fix is invisible to anyone using the documented command. There is no suite runner in the repo. | `... freecadcmd -u .testcfg/user.cfg tests/test_<your_module>.py' 2>&1 \| grep -E "^ok\|^FAIL\|ALL OK\|FAILS\|Traceback\|Exception"` | Commit a small runner that records each file's exit code and last line. |
| MINOR | tests/test_bim.py:5, test_copy.py:4, test_kb.py:4, test_observe.py:2, test_runtime_rework.py:6, test_units.py:2, test_voice.py:2 | Seven tests import the code from a hard-coded user path instead of the checkout they live in (the other 54 use a path relative to the file). In another checkout (aibridge_old, aibridge_r1, ... exist beside it) they would test the wrong copy. | `sys.path.insert(0, os.path.expanduser("~/workarea/ai-cad/aibridge/AIBridge"))` | Use `os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "AIBridge")` like the rest. |
| MINOR | tests/test_observe.py:82-83 | Depends on a model outside the repo and writes to a fixed `/tmp` name. | `src = os.path.expanduser("~/workarea/ai-cad/cases/04_house/house.FCStd")` / `dst = "/tmp/aibridge_house_copy.FCStd"; shutil.copy(src, dst)` | Build the house with the tools or ship a fixture; use `tempfile`. |
| MINOR | tests/test_p0_fcpy_bim.py:110, :134, :140, :141, :191 (6 loops), :194; test_p0_fcpy_io.py:141, :209-211; test_p0_fcpy_draft.py:~117, :137; test_p0_addon_pcb.py:66; test_play_guard.py:59-61 | About 23 checks only search the patched file's text for the new string. They would fail if the patch were reverted, but they prove the text is there, not that the dialog behaves. For PIT-P0338, P0340 (7 fixes) and P0838 this is the only "test". | `check(text in src(rel), "P0340: %s (source check)" % msg)`; `check("IfcPRoperties" not in s and s.count('"IfcProperties",') >= 1, ...)` | Report these rows as "fixed + source-checked", not "tested" (freecad_python.md does this for P0338; keep the wording consistent for P0340/P0838). |
| MINOR | tests/test_p0_addon_curvedshapes.py:50; Customized-FreeCAD/addon-patches/CurvedShapes-phase0.patch (CurvedArray.py:137, CurvedPathArray.py:146, NotchConnector.py try/finally) | Three add-on hunks have no test. `makeCurvedArray(extract=True)` passes a literal `False` into the class, so the patched `self.extract` branch in CurvedArray.py never runs; CurvedPathArray is not touched at all; the NotchConnector `try/finally` needs an exception inside the block, the test takes the clean path. | Installed CurvedShapes.py: `CurvedArray.CurvedArray(obj, Base, ..., DistributionReverse, False, Twists, ...)`; test: `out = CurvedShapes.makeCurvedArray(rib, [hull], Axis=Vector(1, 0, 0), Items=3, extract=True)` | Build a `CurvedArray`/`CurvedPathArray` object with `extract=True` directly; give NotchConnector a tool whose bounding box lookup raises. |
| MINOR | tests/test_p0_addon_frameforge_bevel.py:15; FrameForge-phase0.patch | Only `profile.py` is exercised; the same fix in `trimmed_profile.py:221` and `extruded_cutout.py:197` (2 of 3 hunks) has no test. | `from freecad.frameforge.profile import Profile` is the only FrameForge import. | Add one TrimmedProfile and one ExtrudedCutout on a combined-bevel profile. |
| MINOR | tests/test_p0_addon_pcb.py:66; pcb-phase0.patch | Of the pcb `eval` -> `literal_eval` sites, 3 are run (addNewParam display/spin, checkFile). The 4 in `dataBase` (socket/add_socket/soft, patch @@ -342, -366), the 2 in the update path (@@ -853, -861) and all 8 in PCBpartManaging.py are not run; the last 8 are covered only by a regex over the source. | `check(not re.search(r"(?<![\w.])eval\(", src), "PCBpartManaging has no eval left (not run: needs a window)")` | Extend the regex check to PCBdataBase.py at least; call the model-import path with a crafted `socket` value. |
| MINOR | tests/test_timeline_guard.py:40-66 | 34 of the 103 argument sets are ones the tool refuses, so for those tools the guard proves only that a refusal does not move the timeline. For 6 tools this file is the only caller anywhere (see coverage map). | `"present": {"view": "bogus"}`, `"stage": {"name": "bogus"}`, `"render": {"quality": "bogus"}` | Fine for the guard's purpose; do not count it as coverage. |
| MINOR | tests/test_brief.py:27, :43 | Wall-clock limits on a laptop the brief itself calls hot: can fail without a code change. | `check(ms < 1500, "brief is quick: %.0f ms" % ms)`; `check(ms < 20, "tool choice is fast after the first call: %.1f ms" % ms)` | Print the time; assert only a generous bound. |
| NIT | tests/test_bim.py:234,:249, test_copy.py:185, test_kb.py:23, test_observe.py:91, test_units.py:30, test_voice.py:107, test_core.py:73 | Eight files print `FAILS: []` (or `ALL PASS`) on success, so the documented grep for `FAILS` matches a passing run and the last line differs from the harness's `ALL OK`. | `print("FAILS:", F)` | End with `_harness.summary(F, "FAILS: %s" % F)`. |
| NIT | tests/test_chat_rollover.py:18 | Asserts a constant against the same literal in the source (brief.py:204 `ROLLOVER_TOKENS = 60000`). | `check(brief.ROLLOVER_TOKENS == 60000, "default threshold is 60000")` | Drop. |
| NIT | tests/test_p0_pipeline_fixes.py:26 | Checks that a module attribute exists, not that the blender_live camera path it is for works. | `check(hasattr(pipeline, "json"), "pipeline imports json (blender_live camera)")` | Call the function that needed `json`. |

## What this change affects

- `_harness.py` is imported by all 61 `test_*.py` files (51 call `finish`, 10 the newer `summary`); none bypass it, none
  call `sys.exit`/`os._exit` themselves. The 5 `gui_*.py` files do not use it: 4 end with their own
  `os._exit(1 if bad else 0)`, `gui_core_setup.py` has no exit logic (it is a helper).
- Exit logic as written: failed check -> `finish(bad)` -> `os._exit(1)` (line 22-23); exception before the summary ->
  `atexit` `_died` sees `_done` empty -> `os._exit(1)` (line 26-29); skip -> printed `SKIP ...`, last line `SKIP: [...]`
  only in the 10 files that use `summary`, exit 0. The 51 `finish` files never call `_harness.skip`, so nothing is lost
  there, but their silent `if` guards (test_play_guard, test_voice) are not reported.
- `os._exit` skips FreeCAD's own shutdown. Temp folders made with `tempfile.mkdtemp()` are left behind by most files.
- The add-on and FreeCAD-Python tests change user preferences while they run (`DxfImportMode`, `allowCrazyEdge`,
  `DontUseNativeDialog`, `RunUninstallScripts`); each restores or removes them, and the documented command uses a
  throwaway `user.cfg`, so the real profile is safe only when that command is used.

## Tests

### 1. Does the harness fail the run?
Yes for a failed check and for a crash before the summary, by reading the code. Reported, but exit 0, for skips.
Not covered: a hang (no timeout), a file with zero executed checks, and the documented command hiding the exit code.

### 2. Coverage map (367 tools in 41 tool modules; 16 core modules)

Tools, by regex `rpc("name"` / `call("name"` over `tests/test_*.py`:

| state | count | which |
|---|---|---|
| called by at least one functional test | 358 | all others |
| no test at all | 3 | `paint` (finish.py:488), `component` (mech.py:572), `parts_sheet` (mech.py:696) |
| only called from test_timeline_guard.py | 6 | `verify` (`views="iso,top"`), `stage` (`name="bogus"`, refused), `present` (`view="bogus"`, refused) in review.py; `window_status`, `window_wait`, `window_play` in window.py (no window, no pipeline: nothing to do) |

So 9 of 367 tools (2.5%) have no functional test. Depth of the other 358, by number of call sites outside the guard:
1 site: 16 tools, 2 sites: 65, 3: 75, 4: 55, 5 or more: 147. By module, every tool module has all its tools called
except finish.py (1 of 3 missing), mech.py (2 of 4), review.py (3 of 3 guard-only), window.py (3 of 3 guard-only).
"Called" is not "works in the window": tools with a GUI side (camera, appearance, select, task_panel, workbench,
window_shot, look, render, named_view, ...) are asserted only on their headless answer (`applied is False`, "would ...",
or a refusal).

Core modules `AIBridge/aibridge/*.py`:

| module | imported by a test | functions named in test_ files (of all) | note |
|---|---|---|---|
| server | 42 files | 5 of 10 | socket side `_accept/_read/_drain/_after_call` untested |
| replay | 43 files | 12 of 38 | document observer slots, `branch`, `copy_to`, `relocate`, `restore_snapshot`, thumbnails untested by name |
| registry | 18 files (+ indirectly all) | 7 of 17 | |
| pipeline | test_pipeline, test_p0_pipeline_fixes | 28 of 67 (+2 in gui_) | pack / load_step / apply_now real; worker process and turn lifecycle untested |
| chat | test_play_guard, test_timeline_guard, test_p0_pipeline_fixes, test_voice | 14 of 57 | only guards and `_proc_error`, on stand-in objects |
| showcase | test_p0_pipeline_fixes | 10 of 34 (+1 in gui_) | only `cancel` and `enabled`; no animation |
| view3d | none | 12 of 39 by name through tools, +6 in gui_walk*.py | window tests only |
| brief | test_brief, test_chat_rollover, test_spec_check | 8 of 15 | |
| voice | test_voice, test_app_x | 12 of 23 | |
| guards | test_runtime_rework | 5 of 10 | |
| resources | test_p0_pipeline_fixes | 4 of 6 | `_rss_gb` replaced by a lambda |
| units | test_units, test_qa_fixes | 9 of 17 | |
| tooldocs | 6 files | 1 of 1 | |
| bimfast | none directly | 2 of 10 | reached through test_p0_pipeline_fixes.py:101 |
| opening | none | 1 of 5 | reached only through door/window tools |
| worker_boot, InitGui.py | none | - | no test |

(Function counts are name matches in the test text: a hint for where the gaps are, not line coverage.)

### 3. In-depth sample (20 files)

| file | check sites | cannot-fail / weak | stand-ins | verdict |
|---|---|---|---|---|
| test_core.py | 23 | none (the old `or Width != 500` is gone: line 52 now `r["ok"] and abs(b.Height.Value - 2500) < 1e-6 and abs(b.Width.Value - 10) < 1e-6`) | none | real |
| test_bim.py | 66 | none found; expectations are computed geometry (volumes, bounding boxes, `math.tan`) | `bim._area_of` swapped once on purpose (line 227) | real, strong |
| test_storey.py | 61 | none found; `r.get("verified")` (lines 103, 190) is the tool's own read-back | none | real, strong |
| test_pipeline.py | 11 | none | reads the step with `pickle.load` (line 79), not `pipeline.load_step`; both documents live in one process | real for pack/apply/undo; not the two-process path |
| test_p0_pipeline_fixes.py | 24 | line 26 `hasattr(pipeline, "json")`; line 125 name-in-list | `Btn`, `Closer`, `Proc`, `FakeChat`, `FakePipe`, locally defined `ViewProvider*` classes (lines 104-112), `resources._rss_gb` lambda | mixed: load_step/pack/private_dir/run_one are real; worker trim, chat error, showcase cancel run real methods on fakes |
| test_p0_addon_curvedshapes.py | 11 | none | none | real; 3 hunks untested (finding) |
| test_p0_addon_frameforge_bevel.py | 5 | none | none | real; 1 of 3 hunks |
| test_p0_addon_lcinterlocking.py | 12 | none (`check(True)` at line 60 sits in an `except ValueError` whose other side is `check(False)`) | `FreeCAD.Gui = object()` for one import; `bare()` builds saved forms | real; every hunk reached |
| test_p0_addon_pcb.py | 10 | line 31 `check(True, ...)`; line 66 source regex | `SimpleNamespace` as `self` for `addNewParam` / `checkFile` | partly real (3 eval sites of 17) |
| test_p0_addon_rebar_bom_svg.py | 4 (x3 loop) | none | none | real |
| test_p0_addon_sexp.py | 5 | none | none | real |
| test_p0_addon_sheetmetal_unfold.py | 4 (2 x 3 + 1) | none | none | real |
| test_p0_fcpy_bim.py | 23 | 11 source-text checks | methods cut out of BimIfcQuantities.py with `ast` and run against a fake dialog; fake IFC entities | P0365, P0367, P0339, P0330 behavioural; P0338, P0340 text only |
| test_p0_fcpy_draft.py | 16 | 2 source-text checks; line 137 mostly tests FreeCAD's own `Matrix.hasScale` | `todo.QtCore` replaced; fake tracker; `platform_win_dialog` cut out with `ast` | P0354, P0418, P0421, P0423, P0408, P0411 behavioural; P0420 text only; up to 4 SKIPs when modules need the window |
| test_p0_fcpy_ifc.py | 19 | line 163 (cannot fail) | none; geometry read back with IfcOpenShell | real, the strongest file in the set |
| test_p0_fcpy_io.py | 25 | 4 source-text checks | pyNastran replaced by a recorder when not installed; `fci.DataPaths` swapped | P0343, P0346, P1325, P1216, P1163, P0848 behavioural; P0838 text only |
| test_chat_rollover.py | 14 | line 18 (constant) | none | real, pure functions |
| test_play_guard.py | 14 | line 12; lines 59-61 source text | `Timer`, `Btn`, `SimpleNamespace` panel | real methods on a fake panel; silent skip |
| test_voice.py | 30 | none | `FakeChat` widget, offscreen Qt | real helper process when built; silent skips |
| test_timeline_guard.py | 7 (about 100 at run time) | none | `exec`-built `panel_goto` with `__name__ = "aibridge.chat"` | real for its purpose |

Across all 61 files the pattern greps found exactly these cannot-fail checks: test_parts2.py:421,
test_p0_fcpy_ifc.py:163, test_p0_addon_pcb.py:31 (one branch), test_play_guard.py:12. The other `check(True, ...)`
lines (test_p0_addon_lcinterlocking.py:60, test_p0_fcpy_draft.py:90, test_qa_fixes.py:45, :53, test_viz_mfg.py:232) are
the passing side of a try/except whose other side is `check(False, ...)`: legitimate. No `except: pass` hides a failure
(the one at test_p0_fcpy_bim.py:71 swallows the error the test injects on purpose).
I found no check whose expected text is provably copied from tool output; exact strings such as `"42.56 m2"`
(test_bim.py:189) or `[0, 4524, 7219]` (test_storey.py:192) are derivable by hand from the inputs.

### 4. End to end

- Real user path (chat message -> claude -> fcad -> worker -> step file -> window): **no test**.
- Headless only, through `server.handle_line` or `registry.call`: all 358 covered tools, replay/timeline, units, brief,
  kb, guards.
- In-process, two documents standing in for worker and window: pack / load_step / apply_now / window undo
  (test_pipeline.py, test_p0_pipeline_fixes.py).
- Real methods on fake objects: chat Play guard, chat `_proc_error`, showcase `cancel`, worker exit logging, worker trim.
- No automated test at all: the chat panel (send, stream parsing, tool lines, step list, new chat, rollover in the
  panel), step animation, the window-side queue driven by its timer, worker start/stop, autosave, Play/goto buttons,
  undo/redo from the GUI, dollhouse button state, `InitGui.py`, `client/fcad`.
- `gui_*.py`: gui_walk.py (22 checks: walk keys, dollhouse, tab switch, AutoCADFeel command line), gui_walk2.py
  (9-10 checks: mouse look, wheel, wall stop, room jump, overlay), gui_draft_helpers.py (5 checks: stray Draft
  markers hidden), gui_open_probe.py (0 checks), gui_core_setup.py (helper). They need a visible session, env vars,
  the AutoCADFeel add-on and (gui_walk2) a villa model; no launcher, no timeout: **not unattended**.

### 5. The out-of-repo groups (7 `test_p0_addon_*`, 4 `test_p0_fcpy_*`)

- They import the **real installed files**, not copies: add-ons by plain `import CurvedShapes`, `from lasercut...`,
  `from freecad.frameforge.profile import Profile`, `import PCBdataBase`, `from BillOfMaterial...`,
  `from fcad_parser...`, `import SheetMetalUnfoldCmd` (resolved from the user Mod folder by freecadcmd); FreeCAD
  files by `import Arch`, `importDXF`, `importers.exportIFC`, ... and, where a module needs the window, by reading
  `os.path.join(FreeCAD.getHomePath(), "Mod", ...)` and running the function cut out with `ast`. No copy of any
  patched file exists under `tests/`. I confirmed the installed add-on files carry the patches (e.g.
  propertieslist.py:13 `_RESTORABLE`, sexp_parser.py:770 `splitlines(True)`, SheetMetalNewUnfolder.py:1580/1609
  `if FreeCAD.GuiUp:`). A missing add-on gives ImportError -> exit 1, not a skip.
- Would they fail if the fix were reverted (read against the patches and py_orig)?

| fix | test | fails on revert? |
|---|---|---|
| CurvedShapes NormalShape2 typo (2 files) | curvedshapes:32-36 | yes (n1 != n2, both properties checked) |
| CurvedShapes NotchConnector `.ViewObject.hide()` | :41-44 | yes (recompute goes Invalid headless) |
| CurvedShapes.py makeCurvedArray hide | :50-53 | yes |
| CurvedArray.py:137, CurvedPathArray.py:146, NotchConnector try/finally | none | **no test** |
| FrameForge profile.py | frameforge:29-34 | yes |
| FrameForge trimmed_profile.py, extruded_cutout.py | none | **no test** |
| LCInterlocking eval, `_allowed` typos (3), `cut`, Part.Line (3 functions), dog-bone line | lcinterlocking:47-79 | yes, each hunk |
| Reinforcement BOM SVG x | rebar:38-44 | yes (`float("multi_column")` raises -> check False) |
| kicadStepUp parseSexp | sexp:16-23 | yes |
| sheetmetal ViewObject without window (2 sites) | sheetmetal:33-42 | yes (state Invalid) |
| pcb rename/shadowing, addNewParam, checkFile | pcb:20-63 | yes |
| pcb other 14 eval sites | pcb:66 regex covers 8, 6 nothing | text only / **no test** |
| FreeCAD py: 32 files in 0005 patch | 4 fcpy files | behavioural for scale, todo, statusbar, array panels, shapestring, importDXF, importSVG, importCSG, Import/Init + stepZ, exportNastranMesh, uninstaller, ArchMaterial, ArchComponent, importIFCHelper, BimIfcQuantities, exportIFC, ifc_observer (no-dialog path); **text only** for BimIfcProperties, BimPreflight, BimProjectManager, BimRewire, BimLayers, BimIfcExplorer, BimPanel, NetworkManager, AddonManagerOptions, gui_utils.autogroup |

### Untested changes in this slice's own diff
- `_harness.py` itself has no committed test; the authors' "four probe scripts" are not in the repo.
- gui_*.py edits (exit codes, removed always-true branches): compile-checked only, by the authors' own statement.

## Coding standards

- Hard-coded user paths in 7 test files and 4 gui files (finding above); fixed `/tmp` file in test_observe.py:83.
- Final-line wording is inconsistent across files (`ALL OK`, `ALL PASS`, `FAILS: []`, `FAILED`).
- test_bim.py:234 and :249 print the summary twice.
- gui_draft_helpers.py:37-39 writes two "note" lines; the second is labelled "after escape" but nothing happens
  between them (line 38 is blank): leftover.
- gui_walk.py:17 then :23 set the activation policy to 1 and then 0 with no comment on why.
- Comments are short everywhere (within the 2-line rule); no commented-out code found in the sampled files.
- Bare/broad excepts in tests are all followed by `check(False, ...)` or a skip, except test_play_guard.py:22.

## Authors' claims that do not hold

- ours_tools_tests.md, row "OUR-KG-01 can't-fail checks": "Removed the always-true `or` branches". One is still there:
  test_parts2.py:421 `... .Volume < 1e-6 or True`. It is not in their list of five weak checks left in place either.
- Same file: "all 50 tests/test_*.py" and "60 files" in the suite table; there are 61, and `test_p0_fcpy_ifc.py`
  is missing from the table (freecad_python.md does list it, with 32 checks).
- Same table records `test_timeline_guard` as exit 1 for 13 read-only tools without arguments. The file now has
  arguments for all 13 (lines 62-66); no result of a run after that edit is recorded anywhere I found.
- "fixed + tested" for the harness rests on probe scripts that were not kept, and the only documented run command
  (BUILD_BRIEF.md:25) discards the exit code the fix adds.
- Rows that say "tested" for P0340 and P0838 are text searches of the patched file (the P0338 row says so honestly).

## Could not verify

- That freecadcmd 1.1.4 really runs Python `atexit` handlers and returns the `os._exit(1)` status after an uncaught
  exception in a script (the harness depends on it). Not run, by the rules.
- Any pass/fail result: nothing was executed. Which branch of test_p0_addon_pcb.py:28-31 runs on this machine.
- Whether test_p0_fcpy_draft.py's five window-dependent parts run or SKIP headless (the authors' table shows
  `ALL OK`, which implies they ran).
- Whether tools with exactly one call site are called with accepted or refused arguments (16 tools; not all read).

## Seen outside scope

- A human-driven end-to-end rig exists in ~/workarea/ai-cad/humantest (e2e_human_20261204/send.sh pastes messages
  into the real app and takes screenshots) and bench_ai/; it has no assertions and is not part of the suite.
- test_timeline_guard's old failure noted three tools (`kicad_route`, `kicad_write`, `kicad_fab`) registered
  `mutates=False` although they write files (authors' note; tools slice).
- core.py:89-197 registers `new_doc`, `open_doc`, `save_doc`, `undo`, `redo` as `mutates=False`.
