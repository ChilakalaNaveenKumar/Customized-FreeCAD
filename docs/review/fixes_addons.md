# Fixes: slice `addons` (2026-12-06)

`Mod/` = `~/Library/Application Support/FreeCAD/v1-1/Mod/`. Tests are in `aibridge/tests/`. Originals of every edited
file are in `analysis/review_2026-12-06/orig/addons/`. All 7 patches in `Customized-FreeCAD/addon-patches/` are
byte-identical to `git -C Mod/<AddOn> diff HEAD -M` (checked after the last edit); only `pcb-phase0.patch` changed.
Nothing was committed, pulled, reset, checked out or stashed in any add-on folder.

| finding | status | files changed | what changed (one line) | test that failed before and passes now |
|---|---|---|---|---|
| MAJOR 1: window-size text from user parameters is `eval`ed (`dialogMAIN_FORM.py:306`, `PCBassignModel.py:918`) | fixed+tested | `Mod/pcb/formats/dialogMAIN_FORM.py`, `Mod/pcb/command/PCBassignModel.py` | `eval` -> `ast.literal_eval` in both `readSize` (+ `import ast`); the writers store `str([x, y, w, h, ...])` | `test_rv_addon_pcb_eval.py`: "import dialog: code in the openWindow parameter is not run", "assign dialog: code in the assignWindow parameter is not run" (both FAIL before, ok now); "a saved window size still loads" ok before and after |
| MAJOR 2: database colour / active text is `eval`ed (`PCBassignModel.py:455`, `:448`) | fixed+tested | `Mod/pcb/command/PCBassignModel.py` | `eval` -> `ast.literal_eval` for `data['color']` and `str(data['active'])` | same test: "assign table: code in the color column is refused and not run", "... active column ..." (FAIL before, ok now); "a row saved by pcb still loads" (row written by `addNewParam`, read by `convertToTable`) ok before and after |
| MAJOR 3: saved-document text is `eval`ed on open (`PCBassembly.py:454`) | fixed+tested (function level, see note 1) | `Mod/pcb/command/PCBassembly.py` | `eval(state[1])` -> `ast.literal_eval(state[1])` (+ `import ast`); `center` is a list of three floats (`PCBassembly.py:471`, the only writer, now commented out upstream) | same test: "assembly: code in the saved centre is refused and not run" (FAIL before, ok now); "a saved centre still loads" (`dumps` -> `loads` round trip) ok before and after |
| Sweep of every remaining `eval(`/`exec(` in pcb | done, list below | (none beyond the three files above) | 46 calls before, 5 converted, 41 left, all on internal constants | same test: "eval/exec calls left in pcb match the reviewed list" (FAIL before: showed the 5 open ones; ok now). It fails again if a new `eval(` appears anywhere in pcb outside `_vendor/` |
| MAJOR 4: an Addon Manager update can drop the fixes and nothing notices | fixed+tested on scratch copies (scripts); the hook that calls them is "Needs another owner" | new `Customized-FreeCAD/addon-patches/BASE_COMMITS.txt`, `check.sh`, `apply.sh`, `_state.sh` | base commit per add-on recorded; `check.sh` reports applied / missing / conflict / absent and exits 1 unless all are applied; `apply.sh` re-applies the missing ones and leaves a conflicting add-on untouched | shell runs on scratch copies, see "MAJOR 4 runs" below (no FreeCAD test; these are shell scripts) |
| Untested: CurvedShapes `CurvedArray.py:140`, `CurvedPathArray.py:149` (extract in `makeRibs`) | tested (no code change needed) | new `tests/test_rv_addon_curvedshapes_extract.py` | constructor with `extract=True`, then `execute` | on a scratch copy with the patch reverted: "CurvedArray with extract ... headless" and "CurvedPathArray with extract ... headless" FAIL (`'NoneType' object has no attribute 'hide'`); ok on the live add-on |
| Untested: NotchConnector `try/finally` | tested (no code change needed) | same test file | a tool without a shape makes the direction search raise; the Proxy must still be set | reverted scratch copy: "NotchConnector keeps its Proxy after a failed execute" FAIL; ok live |
| Untested: FrameForge `trimmed_profile.py`, `extruded_cutout.py` | tested (no code change needed) | new `tests/test_rv_addon_frameforge_cut_text.py` | real Profile + TrimmedProfile + ExtrudedCutout objects, `_update_structure_data` called directly (see note 2) | reverted scratch copy: 5 checks FAIL (`('?', '?')` for the trimmed profile, `ValueError("Unknown format code 'f' ...")` for the cutout); all 7 ok live |
| Untested: pcb eval sites covered only by a source regex (`PCBpartManaging.py`, 8 calls) | 6 of 8 tested; 2 covered indirectly (note 3) | `tests/test_rv_addon_pcb_eval.py` | `getPartShape`, `getColorFromSTP`, `getColorFromIGS` run on real `.col` files (good one loads, one with code is refused) | on an unpatched clone of pcb: "col file (version 3)...", "(STEP, version 2)...", "(IGES, version 2)... code in the colour line is not run" FAIL; ok live |
| `tests/test_p0_addon_pcb.py:31` `check(True, ...)` cannot fail | fixed; that branch not run here | `tests/test_p0_addon_pcb.py` | the "another SQLAlchemy wins" branch now checks that it is not from the pcb folder and that `pcb/_vendor` is not on `sys.path` | not run: no other SQLAlchemy is installed on this machine, so the test takes the "bundled copy" branch (9 ok, ALL OK) |
| MINOR: FrameForge ignores bevel rotation in the cut-angle text | not a bug as stated; no code change | (test only) | `BevelStartRotate`/`BevelEndRotate` turn the bevel plane about the profile's own axis (`profile.py:1060-1077`, `box.rotate(pr, vec(0, 0, 1), B1Z)`); with no bevel the end stays square, so "0.0 / 0.0" is the right saw angle. Putting the rotation in the second-axis slot would print a cut angle for a square end | `test_rv_addon_frameforge_cut_text.py`: "rotation without a bevel keeps the ends square and reads 0.0 / 0.0" (volume equal to the unbevelled profile). What the text does not show is the direction of a bevel that is also rotated: see Owner decisions |
| MINOR: SQLAlchemy 2.x untested; sheetmetal sketch style; NITs | not fixed (not assigned, not in a function being edited) | - | - | - |

Notes
1. `command/PCBassembly.py`, `command/PCBassignModel.py`, `formats/dialogMAIN_FORM.py` and `PCBpartManaging.py` cannot be
   imported without a window (`QtGui` is only imported when `FreeCAD.GuiUp`, or `FreeCADGui`/`ImportGui` is needed). The
   test compiles the named methods from the live source file (with that file's own `import ast` etc.) and runs them on
   stand-in objects. So the code that runs is the add-on's real code, but no test opens a saved document with a pcb
   assembly object in a window.
2. `TrimmedProfile.execute` and `ExtrudedCutout.execute` hide their base with `tb.ViewObject.Visibility = False`
   (`trimmed_profile.py:124`, `extruded_cutout.py:137`) and so fail without a window. That is not one of the review
   findings and I left it; the test gives the trimmed object its base shape and calls the text step directly.
3. `PCBpartManaging.py:592` and `:653` sit inside `addPart` (370 lines, needs a board, a database and a window). Not
   run. Covered by: the source count check, and "stored annotation colour reads back as a plain tuple" (the value
   `addNewParam` stores is what those two lines read).

## Every `eval(` / `exec(` in pcb outside `_vendor/` (46 before, 41 now; no `exec(` at all)

Converted to `ast.literal_eval` (5):

| site | what reaches it |
|---|---|
| `formats/dialogMAIN_FORM.py:307` | user parameter `openWindow` (a database-copy zip can import parameters, `PCBfunctions.py:604`) |
| `command/PCBassignModel.py:919` | user parameter `assignWindow` (same) |
| `command/PCBassignModel.py:449` | database column `modelsParam.active` |
| `command/PCBassignModel.py:456` | database column `modelsParam.color` |
| `command/PCBassembly.py:455` | text saved in a document (`__setstate__` -> `loads`) |

Left as they are (41), each sees only constants written in the add-on's own code:

| site | count | what reaches it |
|---|---|---|
| `command/PCBexport.py:146` | 1 | `exportData[program]['exportClass']`: class names in `PCBconf.py:76+`; `program` is a key of that same table |
| `command/PCBsections.py:141` | 1 | same table, key from a combo filled from the table |
| `command/PCBexportHoles.py:376` | 1 | `exportList[...]['class']`, table at `PCBexportHoles.py:36` |
| `command/PCBexportBOM.py:364` | 1 | table at `PCBexportBOM.py:35` |
| `command/PCBexportDrillingMap.py:146` | 1 | table at `PCBexportDrillingMap.py:42` |
| `command/PCBexportDrillingMap.py` `eval(k[1..3])` | 20 | symbol formulas (`"[x-r, y]"` ...) from `command/PCBdrillingMapSymbols.py`; `x`, `y`, `r` are floats from hole geometry |
| `command/PCBexportDrillingMap.py` `eval(str(line/circle/arc/txt))` | 15 | `str()` of a list built by the DXF classes (`command/PCBdxf.py`): numbers, fixed layer names, and text that is `str(number)`; strings go in through `repr`, so they cannot become code |
| `command/PCBglue.py:126` | 1 | current text of a fixed, non-editable combo `['True', 'False']` (`PCBglue.py:88`) |

Other ways pcb runs outside code, seen during the sweep and not changed (they are the feature, not a parser):
`command/convertDB.py:94` imports the old `.py` database file the user picks; `command/PCBgenerateModel.py:58,66,86`
imports `PCBcreate*.py` generator scripts from the add-on's own folder.

Values that used to load and still load, as run: window sizes `str([x, y, w, h])` and `str([x, y, w, h, [a, b], c])`;
a `modelsParam` row written by `addNewParam`; assembly centre `str([x, y, z])`; `.col` files version 3 and 2 with
`str(list of float tuples)`. The same "still loads" checks also pass on the unpatched pcb clone (old `eval`).
The review's open question on the `.col` layout is settled: `exportBrepToString()` starts with a newline, so the
colour list is on its own line.

## MAJOR 4 runs (all on copies in the scratchpad, never on the live add-ons)

Scratch folder: `/private/tmp/claude-501/-Users-chilakalanaveenkumar-workarea-shopify/bd796d1b-5a30-4d09-b0b9-6baed21cf5f4/scratchpad/rv_addons/`
- `mod/CurvedShapes`, `mod/FrameForge` (copies, patch reverted with `git apply -R`): `check.sh` -> `missing`, exit 1;
  the two new tests fail against these copies (table above); `apply.sh` -> `applied now`; `check.sh` -> `applied`;
  `git diff HEAD -M` in each copy is byte-identical to the patch.
- `mod2/pcb` (a fresh local clone of the copy = what a re-clone by the Addon Manager gives): `check.sh` -> `missing`;
  `apply.sh` -> `applied now`; `git diff HEAD -M` byte-identical to `pcb-phase0.patch`, 204 renames staged,
  no `sqlalchemy/` or `OpenSCAD2Dgeom.py` at the top level.
- `mod3/CurvedShapes` (reverted, and one patched line changed as if upstream had edited it): `check.sh` -> `conflict`,
  exit 1; `apply.sh` prints git's reason, says "conflict, left untouched", exit 1; the checksum of every file is the
  same before and after.
- Add-ons not present in the folder given are reported `absent` (exit 1).
- Live folder, read-only: `check.sh` -> all 7 `applied`, exit 0.

Usage: `check.sh [Mod folder]`, `apply.sh [Mod folder]`; default folder is `$FREECAD_MOD_DIR`, else the FreeCAD 1.1 user
Mod folder. `apply.sh` uses `git apply --index` so the pcb renames are staged; if the add-on's index does not match its
files it falls back to a plain `git apply` (files right, renames not staged, so `git diff HEAD -M` would then differ from
the patch until `git add` is run there).

Limits: a patch only re-applies while the add-on's files still match what the patch expects. If upstream changes a
patched line, the state is `conflict` and the fix must be redone by hand and the patch regenerated
(`git -C <folder> diff HEAD -M`), and the new commit put in `BASE_COMMITS.txt`. `check.sh` shows when an add-on has
moved off its recorded commit.

## Final test runs (live add-ons, one FreeCAD at a time)

`test_p0_addon_curvedshapes` 10 ok, `test_p0_addon_frameforge_bevel` 5 ok, `test_p0_addon_lcinterlocking` 12 ok,
`test_p0_addon_pcb` 9 ok, `test_p0_addon_rebar_bom_svg` 7 ok, `test_p0_addon_sexp` 5 ok,
`test_p0_addon_sheetmetal_unfold` 7 ok, `test_rv_addon_pcb_eval` 17 ok, `test_rv_addon_curvedshapes_extract` 6 ok,
`test_rv_addon_frameforge_cut_text` 7 ok. All end with `ALL OK`, exit 0. Outputs (`final_*.txt`, `pcb_eval_before.txt`,
`reverted_*.txt`, `unpatched_pcb_rv.txt`) are in the scratch folder above.

## Needs another owner

1. Hook after an add-on update (owner of `Mod/AddonManager`): in `addonmanager_git.py`, at the end of
   `GitManager.update(self, local_path)` (after the `try/except`, before `os.chdir(old_dir)`, line ~172), and after
   `self.git_manager.update(install_path)` in `addonmanager_installer.py:319`, run
   `<repo>/Customized-FreeCAD/addon-patches/apply.sh "<parent folder of local_path>"` and, on a non-zero exit, print its
   output with `fci.Console.PrintWarning` (it names the add-on and says `conflict, left untouched` or `absent`).
   `check.sh` in the same place if the owner prefers report-only. The scripts need the path of the repo checkout; the
   hook has to know it (setting or environment variable), since the app bundle does not contain `addon-patches/`.
2. Whoever owns the launcher / start-up check: if option B below is chosen, call `check.sh` at start and show its
   output when it exits 1.

## Owner decisions

1. How the add-on fixes are kept:
   - A. Hook in the Addon Manager (above): fixes come back right after an update; needs an edit in FreeCAD's
     AddonManager code and a way to find the repo; still stops at `conflict` when upstream edits a patched line.
   - B. Our launcher runs `check.sh` (or `apply.sh`) at start: no FreeCAD code change; the fix is missing between the
     update and the next start; same `conflict` limit.
   - C. Commit the fixes to our own forks of the 7 add-ons and point the installs at the forks: updates never drop
     the fixes and merges show conflicts properly; costs 7 forks to keep in step with upstream, and the Addon Manager
     would have to list our forks instead of the upstream ones.
   Today nothing calls the scripts automatically; they only run when someone runs them.
2. FrameForge cut-angle text for combined bevels shows the saw angle only. If the cut list should also show the
   rotation of the bevel (e.g. "30.0 r20.0"), that is a wording choice for the owner; it is not a wrong value today.
3. FrameForge `TrimmedProfile` / `ExtrudedCutout` cannot recompute without a window (`tb.ViewObject.Visibility`,
   note 2). Same kind of fix as the CurvedShapes one (`tb.Visibility = False`), two lines; say if it should be done
   (it matters for the hidden worker FreeCAD).
