# Review: slice `addons` (7 add-on patches), 2026-12-06

Add-on root below is `~/Library/Application Support/FreeCAD/v1-1/Mod/` (written `Mod/`).
Patch check: for all 7 add-ons `git -C Mod/<AddOn> diff HEAD -M` is byte-identical to
`Customized-FreeCAD/addon-patches/<AddOn>-phase0.patch`, and `git status --short` shows no other changed file
(pcb: 5 modified files + 204 staged renames, nothing else).

## Verdict
**Approve with caveats.** Every changed hunk is correct in the live files, no import of the old pcb names is left
anywhere under `Mod/` (no BLOCKER), and the 17 `ast.literal_eval` replacements only ever receive literals that pcb
itself writes. Caveats: (1) the pcb "no code from a database copy" fix is only partial - the same zip still reaches
`eval` through imported settings and database colours, and a saved document reaches it through `PCBassembly`;
(2) nothing protects these edits from an Addon Manager update, which can silently replace a patched add-on with a
fresh clone.

## Findings

| severity | file:line | what is wrong | evidence | suggested fix |
|---|---|---|---|---|
| MAJOR | `Mod/pcb/formats/dialogMAIN_FORM.py:306`, `Mod/pcb/command/PCBassignModel.py:918`, fed by `Mod/pcb/PCBfunctions.py:604` | PIT-P1867 is not closed for the "crafted database copy" case. The import dialog loads the zip's settings file into the PCB user parameters, and two window-size strings from those parameters are still `eval`ed. | `PCBfunctions.py:604` `FreeCAD.ParamGet("User parameter:BaseApp/Preferences/Mod/PCB").Import(os.path.join(self.tmpDir, "freecad_pcb_settings.FCParam"))`; `dialogMAIN_FORM.py:304-306` `data = ...GetString("openWindow", "").strip()` ... `data = eval(data)`; `PCBassignModel.py:916-918` same with `"assignWindow"`. | `ast.literal_eval` in both `readSize` functions (the writers store `str([x, y, w, h, ...])`, lines 318 and 938, which are plain literals). |
| MAJOR | `Mod/pcb/command/PCBassignModel.py:455` | Database colour text is still `eval`ed in the assign-model dialog, while the same column was moved to `literal_eval` in `PCBpartManaging.py:592,653`. Same data, two behaviours. | `self.cellWidget(row, 8).setColor(self.cellWidget(row, 8).PcbColorToRGB(eval(data['color'])))`; called from `PCBassignModel.py:1230` `self.modelAdjust.updateType(i['name'], i)` with rows from the database. | `ast.literal_eval(data['color'])`; line 448 `eval(str(data['active']))` likewise. |
| MAJOR | `Mod/pcb/command/PCBassembly.py:454` | Text saved inside a document is `eval`ed when the document is opened (`__setstate__` -> `loads`). This is the classic "open a file, run code" path and is not mentioned in the report, which describes the remaining evals as "file-format parsers etc.". | `def __setstate__(self, state): self.loads(state)` (446-447) ... `self.center = eval(state[1])` (454); the writer is `return [self.Type, str(self.center)]` (444). | `ast.literal_eval(state[1])` if `center` is a plain list/tuple; check what type `center` holds first (not traced). |
| MAJOR | process, all 7 add-ons; `apps/FreeCAD-dev.app/Contents/Resources/Mod/AddonManager/addonmanager_git.py:143,162-171` | The fixes live only as uncommitted edits (pcb: staged renames) in git clones. An Addon Manager update runs `git pull`; if upstream touched a patched file the pull fails and the manager renames the folder to `<name>.backup<time>`, marks it disabled and re-clones - all local fixes gone with only a console warning. For pcb a re-clone also brings back `OpenSCAD2Dgeom.py` and `sqlalchemy/` (the shadowing returns). No script or doc re-applies `addon-patches/` (no reference to `addon-patches` in any `.sh/.md/.py` under `Customized-FreeCAD/`), and the patches do not record the base commit. | `self._synchronous_call_git(["pull"])` (143); `os.rename(local_path, local_path + ".backup" + str(time.time()))` then `self.clone(remote, local_path)` (170-171). Base commits today: CurvedShapes 3bc573d, FrameForge 06fa92a, LCInterlocking ea73814, Reinforcement 9f424ac, kicadStepUpMod 3db98be, pcb 6dd9f09, sheetmetal fdb37c3. | Record the base commit per patch; add an apply/verify step (e.g. `git apply --check -R`) to the build or start-up check so a lost patch is noticed; or commit on a local branch in each clone / pin the add-ons out of the update list. |
| MINOR | `Mod/FrameForge/freecad/frameforge/profile.py:1110-1113` (same edit `trimmed_profile.py:224-227`, `extruded_cutout.py:200-203`) | For combined-bevel profiles the second-axis angles are hard-wired to 0.0, so `BevelStartRotate` / `BevelEndRotate` never reach the cut-angle text; a profile cut only by rotation reads "0.0 / 0.0". No crash any more, but the text can be wrong. | `getattr(obj, "BevelACutX", 0.0),` / `getattr(obj, "BevelBCutX", 0.0),`; the shape code uses them: `profile.py:430,432` `B1Z = -obj.BevelStartRotate`, `B2Z = -obj.BevelEndRotate`. | Fall back to `BevelStartRotate` / `BevelEndRotate` for the X slots, or state in the report that rotation is not shown. |
| MINOR | `Mod/pcb/PCBdataBase.py:38-42` | pcb used to always run on its bundled SQLAlchemy 1.3.21; now any other installed SQLAlchemy wins. None is installed today (no other `sqlalchemy*` under the app or the user FreeCAD folder), so no effect now, but pcb has never been run against 2.x and the test accepts either. | `try: import sqlalchemy / except ImportError: sys.path.append(... "_vendor")`; `_vendor/sqlalchemy/__init__.py:127` `__version__ = '1.3.21'`. | Fine as is; note the untested combination, or check `sqlalchemy.__version__` and warn. |
| MINOR | `Mod/sheetmetal/SheetMetalNewUnfolder.py:1580-1581, 1609-1610` | Guard is correct, but sketches made without a window keep default style (no dash-dot bend lines, label points visible) when the document is later shown. Cosmetic only. | `if FreeCAD.GuiUp:` / `bend_lines_doc_obj.ViewObject.DrawStyle = "Dashdot"`. | Accept; or apply the style when the window unpacks the result. |
| NIT | `Mod/pcb/__pycache__/OpenSCAD2Dgeom.cpython-311.pyc` | Stale byte-code of the renamed module left behind (ignored by git, not importable without the source, harmless). | file exists next to `PCBOpenSCAD2Dgeom.cpython-311.pyc`. | Delete. |
| NIT | `Mod/LCInterlocking/lasercut/hingesproperties.py:35` | The comma fix has no runtime effect for `HingesProperties`: `__init__` sets `arc_length`, `rotation_vector` to `None` right after (lines 57, 65). Harmless; the test only checks the tuple. | `self.arc_length = None` (57), `self.rotation_vector = None` (65). | None needed. |

### Answers to the specific questions
- **pcb, 17 `literal_eval`**: every input is written by pcb as `str()` of plain data - `PCBfunctions.py:975` dict of
  three bools; `.col` line 2 is `str(col)` of `DiffuseColor` / `str(paletaKolorow)` (lists of float tuples,
  `PCBpartManaging.py:216,868,1017`); `display`/`spin` are `"True"`/`"False"` (`PCBtoolBar.py:692,700`,
  `PCBassignModel.py:488,531`); colour is `str(tuple of floats)` (`PCBdataBase.py:836`); old `.cfg` `socket`,
  `add_socket`, `soft` are list literals (default `'[False,None]'`, `PCBpartManaging.py:382`). I found no value
  that used to load and would now raise. `PCBfunctions.py:836` adds `.decode('utf-8')`; a non-UTF-8 file is refused
  by the existing `except` (returns False).
- **Remaining 46 `eval`** (all in `command/` and `formats/`, none in file-format parsers): take saved/imported text -
  `PCBassembly.py:454` (document), `PCBassignModel.py:455` and `:448` (database), `PCBassignModel.py:918` and
  `dialogMAIN_FORM.py:306` (user parameters, importable from the zip). Internal only - `PCBexportDrillingMap.py`
  (35 calls: `eval(str(obj))` and `eval(k[n])` on the built-in symbol table from `randomChar`), `PCBexport.py:146`,
  `PCBsections.py:141`, `PCBexportHoles.py:376`, `PCBexportBOM.py:364`, `PCBexportDrillingMap.py:146` (class names
  from constants in the code), `PCBglue.py:126` (fixed combo `['True', 'False']`, line 88).
- **Renames**: `grep` over all of `Mod/` - the only importers of pcb's copy are `PCBboard.py:30` and
  `PCBobjects.py:34`, both changed to `import PCBOpenSCAD2Dgeom as OpenSCAD2Dgeom`; the only `sqlalchemy` imports
  outside `_vendor/` are `PCBdataBase.py:39-49`. `Defeaturing/DefeaturingTools.py:22` and
  `kicadStepUpMod/kicadStepUptools.py:13733` import `OpenSCAD2Dgeom` meaning FreeCAD's own and now get it. No
  leftover: no BLOCKER.
- **LCInterlocking class lookup**: only objects appended to a `PropertiesList` are restored there -
  `MaterialProperties` (crosspiece/multiplejoins `parts`), `TabProperties` (`faces`, `panel/tab.py:164,182`),
  `HingesProperties` (`panel/livinghinge.py:152`). `obj_class` is `type(self).__name__` (`lasercut/helper.py:35`).
  The old `eval` could also only resolve the names imported in that module - the same three. Box/TopBottom/Global
  properties are stored as their own properties, not through this list. Covered.
- **sheetmetal**: `FreeCAD` is imported (line 32); the guard matches the upstream one at line 618. Correct.
- **flextab**: 11 `Part.Line` -> `Part.LineSegment`, removed call to `helper.make_dog_bone_on_limits_on_xz`, which
  does not exist (only `..._on_xy` and `..._on_yz` in `lasercut/helper.py`). Correct; the flexible tab type is
  still commented out in `panel/tab.py:156`, so users cannot reach it.
- **CurvedShapes NormalShape2**: correct in both files. Behaviour change to know: before, `NormalShape1` was
  overwritten with the `normalShape2` argument; scripts that passed two different normals now get a different
  (correct) shape.

## What this change affects
- CurvedShapes: `makeCurvedSegment` / `makeInterpolatedMiddle` (all users of `fp.NormalShape1/2`,
  `CurvedSegment.py:81-85,178,243,284,358`); `NotchConnector.execute` now re-raises with `Proxy` restored;
  `Visibility = False` on the document object replaces `ViewObject.hide()` in 4 places (works in both modes).
  `NotchConnectorViewProvider.claimChildren` (`NotchConnector.py:190`) still uses `ViewObject.hide()` - window only, fine.
- FrameForge: `CuttingAngleA/B` text of Profile, TrimmedProfile, ExtrudedCutout (BOM/cut-list readers of these strings).
- LCInterlocking: loading of saved CrossPiece / MultipleJoins / LivingHinges objects; `TopBottomProperties(height_shift=)`
  (used by `lasercut/makebox.py:104-206`); `RoundedBoxProperties(cut=)`; `GlobalLivingMaterialProperties` now keeps
  `freecad_object_label` and `generate_solid` kwargs.
- Reinforcement: only the "RebarsTotalLength is the first column" branch of `makeBillOfMaterialSVG`; the cell id now
  matches what `BillOfMaterialContent.py:327,331,392,396` searches for (`bom_table_cell_column_multi_column`).
- kicadStepUpMod: `parseSexp` for string input (`fcad_parser/kicad_pcb.py:121`, `kicad_parser.py:643`); list input unchanged.
- pcb: database conversion v1->v2, add/update annotation params, database-copy import, `.col` cache read, board and
  pad face building (`PCBboard.py:88,207`, `PCBobjects.py:1560`); other add-ons that `import OpenSCAD2Dgeom` or
  `sqlalchemy` now get FreeCAD's / the installed one.
- sheetmetal: `getUnfoldSketches` only.

## Tests
"Would fail if reverted" is from reading the test against the old code; the authors ran the tests on the fixed code only.

| change | test | fails if reverted? |
|---|---|---|
| CurvedShapes NormalShape2 (2 files) | test_p0_addon_curvedshapes.py | yes (NormalShape1 would hold n2) |
| NotchConnector headless + Proxy | same | yes (state Invalid) |
| makeCurvedArray extract (`CurvedShapes.py:353`) | same | yes |
| `CurvedArray.py:140`, `CurvedPathArray.py:149` | none | untested (constructor `extract` path not run) |
| sexp line ends | test_p0_addon_sexp.py | yes |
| sheetmetal GuiUp guard | test_p0_addon_sheetmetal_unfold.py | yes (headless only) |
| flextab 3 builders | test_p0_addon_lcinterlocking.py | yes; `make_flex_tab_join` itself not run |
| LC `_allowed` typos, `cut` | same | yes (HingesProperties check is on the tuple only) |
| LC class lookup | same | yes (marker file would be written) |
| Reinforcement BOM first column | test_p0_addon_rebar_bom_svg.py | yes; `return_svg_only=True`, TechDraw sheet path not run |
| FrameForge profile.py | test_p0_addon_frameforge_bevel.py | yes |
| FrameForge trimmed_profile.py, extruded_cutout.py | none | untested |
| pcb PCBdataBase / PCBfunctions literal_eval | test_p0_addon_pcb.py | yes for `addNewParam` and `checkFile`; `updateParam` and the v1->v2 conversion lines (352-354, 376) not run |
| pcb PCBpartManaging (8 calls) | same, source regex only | fails only if the text `eval(` returns; behaviour not tested |
| pcb renames | same | yes |

- Vacuous / weak: the SQLAlchemy check passes with `check(True, ...)` when another SQLAlchemy is installed; the
  LC test plants a fake `FreeCAD.Gui` to import `panel.propertieslist`.
- No end-to-end test of user-visible behaviour (no window run of any of the seven; no test opens a saved document
  with LCInterlocking or pcb objects).

## Coding standards
- Comments are 1-2 lines and needed; no debug leftovers, no commented-out code added, no new bare `except:`.
- No unrelated refactor: the NotchConnector diff is an indent under `try/finally` (`git diff -w` shows 5 changed lines).
- pcb mixes two concerns in one patch (eval fix + renames), each explained in the report; acceptable.
- Tests use `sys.path.insert(...); import _harness` on one line (style nit only).

## Authors' claims that do not hold
- "pcb still has 46 other `eval(` calls ... (file-format parsers etc.)" - the count is right, the description is not:
  none are in file-format parsers, and four take saved or imported text (see MAJOR rows). With those open, PIT-P1867
  "code in zip/db text refused" holds only for the first read of the zip marker file and the three patched files.
- PIT-P1670 "two missing commas added" - true, but for `HingesProperties` it changes nothing at run time (NIT row).
- PIT-P1501, PIT-P1567, PIT-P1666, PIT-P1867 are marked "fixed+tested" while the report itself lists parts that were
  not run (CurvedPathArray/CurvedArray extract, trimmed_profile, extruded_cutout, full flex-tab join,
  PCBpartManaging). Honest in the text, generous in the status column.

## Could not verify
- Anything at run time (no FreeCAD started): that the tests pass, that bundled SQLAlchemy 1.3.21 works on this
  Python (its `cpython-311` byte-code exists, so it was imported), `.col` line layout (`str(col)` is written
  without a newline before the BREP text, `PCBpartManaging.py:216-217`; unchanged by the patch).
- Whether the database-copy import actually copies `modelsParam.color` rows from the zip's database into the
  user's database (the path to `PCBassignModel.py:455`); the settings path (`PCBfunctions.py:604`) is verified.
- What type `PCBassembly` `center` holds, so whether `literal_eval` is a drop-in there.
- Whether upstream has already changed any patched file (no fetch done), i.e. how soon an update would collide.

## Seen outside scope
- `Mod/pcb/command/PCBexportDrillingMap.py`: 35 `eval(str(obj))` / `eval(k[n])` calls on internal data - not a risk, just noise.
- `Mod/kicadStepUpMod/fcad_parser/sexp_parser/sexp_parser.py:773-776`: the `(property` backslash replace shortens a line after its length was counted, so later line numbers can drift (pre-existing).
- `Mod/CurvedShapes/Horten_HIX.py`, `FlyingWingS800.py`, `FishingLure.py`: example scripts still call `ViewObject.hide()` / set view properties and will fail without a window (pre-existing).
