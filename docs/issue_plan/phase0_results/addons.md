# Phase 0 results: addons (layer `add-on`), 2026-12-06

Add-on root: `~/Library/Application Support/FreeCAD/v1-1/Mod/`. Patches: `Customized-FreeCAD/addon-patches/<AddOn>-phase0.patch`.
Tests: `aibridge/tests/test_p0_addon_*.py`, each run once in freecadcmd 1.1.4 with the lock command, all ended `ALL OK` (exit 0).
The tests were run on the fixed code only; the "before" behaviour is taken from the pitfall notes and the code read.

| id | status | files changed | what changed (one line) | how verified |
|---|---|---|---|---|
| PIT-P1500 | fixed+tested | CurvedShapes/CurvedSegment.py, InterpolatedMiddle.py | NormalShape2 property line now assigns `.NormalShape2` (was `.NormalShape1`) | test_p0_addon_curvedshapes.py: both normals keep the caller's values |
| PIT-P1501 | fixed+tested | CurvedShapes/NotchConnector.py, CurvedArray.py, CurvedPathArray.py, CurvedShapes.py | `ViewObject.hide()` replaced by `Visibility = False` (works with and without a window); NotchConnector restores `fp.Proxy` in a `finally` | same test: NotchConnector recomputes Up-to-date headless, keeps Proxy, base hidden; makeCurvedArray(extract=True) works. CurvedPathArray extract path: same one-line change, not run |
| PIT-P1826 | fixed+tested | kicadStepUpMod/fcad_parser/sexp_parser/sexp_parser.py | string input split with line ends kept, so tokens/quoted text on separate lines stay apart and line numbers are right | test_p0_addon_sexp.py (LF, CRLF, quoted multi-line, line numbers, list input) |
| PIT-P1831 | fixed+tested | sheetmetal/SheetMetalNewUnfolder.py | the two `ViewObject` style lines in getUnfoldSketches run only when `FreeCAD.GuiUp` | test_p0_addon_sheetmetal_unfold.py: unfold with GenerateSketch + ShowBendAngles, one sketch and split layers, Up-to-date and label sketch recorded |
| PIT-P1666 | fixed+tested | LCInterlocking/lasercut/flextab.py | `Part.Line` -> `Part.LineSegment` (11 places); removed the call to the non-existent `helper.make_dog_bone_on_limits_on_xz` | test_p0_addon_lcinterlocking.py: the three flextab shape builders return small valid solids. Full flexible-tab join not run (tab type is switched off in the add-on's own panel) |
| PIT-P1670 | fixed+tested | LCInterlocking/lasercut/boxproperties.py, hingesproperties.py, roundedboxproperties.py | `'height_shift'` typo fixed, two missing commas added, RoundedBoxProperties checks `cut` not `cut_nb` | same test |
| OUR-KG-23 (PIT-P1681) | fixed+tested | LCInterlocking/panel/propertieslist.py | `eval(obj_class)` replaced by a lookup of the three classes that could be restored before; unknown text raises ValueError | same test: round trip keeps classes and values; crafted class text refused and its code not run |
| PIT-P1712 | fixed+tested | Reinforcement/BillOfMaterial/BillOfMaterial_SVG.py | first-column totals rows pass the number offset (not the string "multi_column") and use the same css class as the other branch | test_p0_addon_rebar_bom_svg.py: SVG built with RebarsTotalLength first, middle, last |
| PIT-P1567 | fixed+tested | FrameForge/freecad/frameforge/profile.py, trimmed_profile.py, extruded_cutout.py | cut-angle text falls back to BevelStartCut/BevelEndCut (and 0.0) instead of "N/A" for combined-bevel profiles | test_p0_addon_frameforge_bevel.py (profile.py path: 0/0 and 30/45 read right; separate bevels unchanged). trimmed_profile / extruded_cutout: same edit, not run |
| PIT-P1867 | fixed+tested (part untested, GUI-only) | pcb/PCBfunctions.py, PCBdataBase.py, PCBpartManaging.py | all 17 `eval(` in these files -> `ast.literal_eval` (zip settings, database strings, .col colours, annotation colours) | test_p0_addon_pcb.py: good copy loads, code in zip/db text refused and not run. PCBpartManaging (.col) cannot be imported without a window: fixed, untested (GUI-only), test only checks no eval is left |
| OUR-KG-29 | fixed+tested | pcb: `OpenSCAD2Dgeom.py` -> `PCBOpenSCAD2Dgeom.py`, `sqlalchemy/` -> `_vendor/sqlalchemy/` (git mv, staged, not committed), PCBboard.py, PCBobjects.py, PCBdataBase.py | pcb imports its own copy under the new name; bundled SQLAlchemy is added at the END of sys.path only when no other one imports | same test: `import OpenSCAD2Dgeom` gives FreeCAD's file; pcb DB layer works on an in-memory sqlite |
| PIT-P1767 | not-a-bug (add-on side) | none | TimingGear has no `module` by design (pitch comes from the belt type); the crash is in aibridge tools/edit.py desc(), owned by another agent | code read, timinggear.py:114-191 |
| PIT-P1606 | not-a-bug (our build) | none | the hook is opt-in (`git config core.hooksPath scripts/githooks`); our checkout has no hooksPath set, so it never runs and blocks nothing | `git -C HistoryWorkbench config core.hooksPath` is empty |

Notes
- pcb patch was written with `git diff HEAD -M` because the two renames are staged in the pcb index (204 rename entries, no content change).
- pcb still has 46 other `eval(` calls outside the three files of the row (file-format parsers etc.); not in this row, not touched.
- A FreeCAD that was already running with the PCB workbench in use may fail to lazy-load more SQLAlchemy parts until restart (folder moved).
