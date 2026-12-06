<!-- cadkg ask | 2026-12-06 15:22 | haiku | 118 s | $0.09 | 43 turns -->
# add a door into a wall

**Answer**: Use our AIBridge tool `door` (`aibridge/AIBridge/aibridge/tools/bim.py:448`). It finds the wall, validates the offset and size, checks for overlap with existing openings, and calls `Arch.makeWindowPreset` to build the door hosted in that wall. The wall's volume must drop or the tool fails and rolls back. The AutoCADFeel "DO" command does the same thing interactively through `place_opening` (`addon/AutoCADFeel/acadfeel/openings.py:161`), and it is the one to use for click-to-place.

**Functions to use**

1. **`door`** (AI tool, preferred), `bim.py:447-453`
   - Signature: `door(wall, offset=None, width=None, height=None, sill="0", segment=None, at=None, preset="Simple door", name=None)`. `offset` can be a length string such as `"1.5m"`, or use `at="x,y"` instead.
   - Example: `door(wall="Wall", segment=0, offset="1.5m", width="1m")`. This matches the call in `aibridge/tests/test_bim.py:241`.
   - Mutating (the default `mutates=True`), so each call is one undo step (`registry.py:65`).
   - Headless: yes. The write-up says `test_bim` runs under `freecadcmd` (`aibridge/tests (part 1/2)`).
2. **`_opening`** (internal engine behind `door` and `window`), `bim.py:350`. Signature: `_opening(kind, wall_ref, offset, width, height, sill, segment, at, preset, name)`. Call it through `door`, not directly.
3. **`Arch.makeWindowPreset`** (FreeCAD), `cpp/FreeCAD/src/Mod/BIM/ArchWindowPresets.py:45`. Signature: `makeWindowPreset(windowtype, width, height, h1, h2, h3, w1, w2, o1, o2, placement=None)`. It is exported via `Arch.py:69` (`from ArchWindowPresets import *`). Called from `bim.py:421` and `openings.py:174`. Headless: it needs an active document.
4. **`place_opening`** (AutoCADFeel), `addon/AutoCADFeel/acadfeel/openings.py:161`. Signature: `place_opening(wall, p0, p1, offset, width, height, sill, preset, kind="door")`. Values are millimetres as floats; `p0`/`p1` are FreeCAD Vectors (the wall segment endpoints). Example: `place_opening(wall, p0, p1, 1500.0, 900.0, 2100.0, 0.0, "Simple door", "door")`. This example is illustrative and not from a test. Headless: the module docstring says the geometry helpers have no Qt and run headless (`openings.py:1-2`).
5. **GUI entry points**:
   - `ACADFeel_PlaceDoor` (`commands.py:163`, alias `DO`/`DOOR` at `aliases.py:64`). Click a wall, then type offset, width, height and sill, and press Enter.
   - FreeCAD's native `BIM_Door` (`bimcommands/BimDoor.py:34`, a subclass of `BimWindow.Arch_Window`). Click-to-place, no AI.
6. **`door_window_edit`** (AI tool, to adjust a placed door later), `bim2.py:1489-1493`. Signature: `door_window_edit(ref, width, height, sill, offset, slide, kind, flip, grill)`. I read only the signature, not the body.

**How they connect**

*AI path:*
1. The AI calls `door`. The registry wrapper opens transaction `AI: door`, runs the function, recomputes, and commits or aborts (`registry.py:65-135`).
2. `door` → `units.default` and `_opening` (`bim.py:350`).
3. `_opening` resolves the wall with `registry.obj` (`registry.py:36`), requires `Draft.getType == "Wall"`, and checks the preset against `Arch.WindowPresets`. It then picks the segment, runs `_clear_span` and `_existing_overlap` (`bim.py:286`), and measures the real wall thickness with `_extent` (`bim.py:264`).
4. `Arch.makeWindowPreset` builds the object (`bim.py:421`). `makeWindowPreset` calls `Arch.makeWindow`, and for names containing "door" it sets `IfcType = "Door"` (`ArchWindowPresets.py:546-552`).
5. The tool sets `win.Hosts = [wl]` and `IfcType`, labels it, and joins it to the wall's storey via `_join_level(_parent_level(wl))` (`bim.py:424-427`). It recomputes and checks the wall volume dropped by at least half the expected cut (`bim.py:429-432`).

*GUI path:*
1. `DO` → `ACADFeel_PlaceDoor` (`commands.py:158-163`) → `openings.start("door")` (`openings.py:224`). This installs a selection observer that accepts a wall click, with wall-near fallback (`openings.py:243-254`).
2. `_picked` → `nearest_segment` (`openings.py:99`) → `OpeningPanel` (`openings.py:398`) → `Panel.place` (`openings.py:380`).
3. `place_opening` → `opening_placement` (`openings.py:137`) → `wall_extent` (`openings.py:113`) → `check` (`openings.py:149`) → `Arch.makeWindowPreset` (`openings.py:174`) → set `Hosts`, recompute, check volume (`openings.py:180-181`). On failure it aborts the transaction (`openings.py:182-184`).

**Known bugs / pitfalls**

- `aibridge/tests/test_bim.py:233` prints the `FAILS:` summary before `_door_split_regression()` runs at line 247. Its failures are reported by the second summary at line 248, so check the second line, not the first. This is from the write-up pitfall, and I confirmed the line numbers.
- `makeWindowPreset` resets `obj.Placement = FreeCAD.Placement()` with an "unable to find where this bug comes from" comment (`ArchWindowPresets.py:550`). Both callers pass `placement=` and rely on the sketch placement (`ArchWindowPresets.py:543-544`), so placement-sensitive changes need care.
- **Divergence:** AutoCADFeel's `place_opening` has no overlap check. My grep of `openings.py` for "overlap" found nothing, while AIBridge rejects it (`bim.py:403-405`). A second door on top of an existing one only needs to lower the volume by more than 1 mm³ (`openings.py:180`), so it passes.
- **Divergence:** AutoCADFeel does not join the new door to the wall's storey. There is no level/`_join` code in `openings.py`, while AIBridge does (`bim.py:427`, and `test_bim.py:155` checks it). Impact on IFC/storey grouping is unverified.
- The AutoCADFeel tree-click issue: `openings.py:243-254`. The observer uses the pick point for segment and offset, and tree clicks carry no 3D point (per the write-up; I did not re-read the cited lines).

**Evidence**
- KG: `data/INDEX.md` (AutoCADFeel and aibridge rows); `data/modules/aibridge_AIBridge_aibridge_tools_part_1_2.md` ("Building (BIM)" → `bim.py`); `data/modules/addon_AutoCADFeel_acadfeel_part_1_2.md` ("BIM helpers" → `openings.py`); `data/modules/addon_AutoCADFeel_acadfeel_part_2_2.md` (`statusbar`, not used here); `data/modules/freecad_Mod_BIM_bimcommands_part_3_3.md` (Arch_Window / BIM_Door).
- `data/entries.jsonl`: the `test_bim` summary pitfall; the openings data_flow and pitfall entries (`openings.py:81-186`, `243-254`).
- Source read: `bim.py:20-40, 144-201, 225, 300-365, 399-437, 440-470`; `openings.py:1-30, 75-190, 224-292, 296-400`; `commands.py:150-171`; `ArchWindowPresets.py:45-74, 540-560`; `registry.py` (grep for `tool`, `doc`, `obj`); `test_bim.py:228-248`; `bim2.py:1489-1493`; `BimDoor.py:34-49`.
- `cadkg neighbors place_opening` and `door` confirmed the call edges above. The KG flagged `_opening` as ambiguous (also `aibridge/AIBridge/aibridge/opening.py:_Opening`), which I did not check.

**Not found / unsure**
- I did not run anything: no headless test was executed and no `door` call was made against a live document.
- Whether the AutoCADFeel path avoids storey grouping on purpose is unknown.
- The example `place_opening(...)` call is inferred from the signature, not copied from a test.
- The model-router hook asked me to hand this to a Sonnet subagent, but no Agent tool is available in this session, so I answered directly.
