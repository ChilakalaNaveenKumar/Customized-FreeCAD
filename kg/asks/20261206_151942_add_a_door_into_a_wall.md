<!-- cadkg ask | 2026-12-06 15:19 | opus | 70 s | $0.90 | 27 turns -->
# add a door into a wall

**Answer**

Use our AI tool **`door`** (`src/aibridge/AIBridge/aibridge/tools/bim.py:447`). You give it a wall label plus either `offset=` along a baseline segment or `at='x,y'`. It runs the shared `_opening` helper, which builds a FreeCAD `Arch.makeWindowPreset("Simple door", …)`, sets `Hosts=[wall]` so the wall gets cut, and then checks that the wall actually lost volume. Defaults are 900×2100 mm (3'×6'8" in a feet-inch model) with sill 0. The same path is available in the UI as AutoCADFeel's `DOOR`/`DO` command, and in plain FreeCAD as `BIM_Door`.

**Functions to use**

| Function | Signature | Example | Where | Headless |
|---|---|---|---|---|
| `door` (our @tool) | `door(wall, offset=None, width=None, height=None, sill="0", segment=None, at=None, preset="Simple door", name=None)` | `registry.call("door", {"wall": "Wall", "segment": 0, "offset": "1.5m", "width": "1m"})` | `aibridge/tools/bim.py:447-452` | Yes. `test_bim.py:241` calls it inside `freecadcmd` |
| `_opening` (internal helper) | `_opening(kind, wall_ref, offset, width, height, sill, segment, at, preset, name)` | (called by `door`/`window`) | `bim.py:350-437` | Yes |
| `door_window_edit` (our @tool, for changing a door afterwards) | `door_window_edit(ref, width=None, height=None, sill=None, offset=None, slide=None, kind=None, flip=None, grill=None)` | `door_window_edit ref=Door slide=300mm flip=hinge` | `aibridge/tools/bim2.py:1489-1493` | Not stated in the write-up |
| `Arch.makeWindowPreset` (FreeCAD, underneath) | `makeWindowPreset(windowtype, width, height, h1, h2, h3, w1, w2, o1, o2, placement=None)` | `Arch.makeWindowPreset("Simple door", 900, 2100, 100, 100, 100, 200, 100, 0, 50, placement=pl)` | `freecad/Mod/BIM/ArchWindowPresets.py:45` | Yes (no GUI needed) |
| `place_opening` (AutoCADFeel, GUI) | `place_opening(wall, p0, p1, offset, width, height, sill, preset, kind="door")` | reached through the `DOOR` / `DO` command (`ACADFeel_PlaceDoor`) | `addon/AutoCADFeel/acadfeel/openings.py:161` | No. It's started from a GUI click and panel (`openings.start`, `:224`) |

The tool doc spells out the arguments (`tooldocs.py:116-125`):
- `offset` is measured to the door's **start edge**, not its centre.
- `at` places the **centre** at that point, on the nearest segment.
- If you give both, `offset` wins and `at` only picks the segment.
- Example: `door wall=Wall at=15ft,0 width=3ft height=6ft8in`.
- Presets: `Simple door` or `Glass door`; any window preset also works.

**How they connect**

1. `door()` fills in the default width and height, then calls `_opening("door", …)` (`bim.py:450-452`).
2. `_opening` checks the input:
   - The object must be a Wall and the preset must be in `Arch.WindowPresets` (`:353-359`).
   - It reads the baseline segments with `_segments` (`:228-247`) and needs `segment=` when the wall has more than one segment (`:361-364`).
   - It works out the offset from `at` with `_along` (`:374-379`).
   - It checks the span left clear by the corner walls with `_clear_span` (`:388-397`), that the door isn't taller than the wall (`:398-401`), and that it doesn't overlap another opening (`_existing_overlap`, `:403-405`).
3. Inside `_guard`, it takes the wall thickness at that spot from `_extent` (`:264-283`), builds the placement (the segment's direction plus a 90° rotation about X), and calls `Arch.makeWindowPreset(...)` (`:421`).
4. It sets `win.Hosts=[wl]` and `IfcType="Door"`, joins the door to the wall's level, and recomputes (`:424-428`). FreeCAD's `_Window.getSubVolume` (ArchWindow.py:719-854) then cuts the hole in the host.
5. It checks the volume drop is at least half the expected amount and that the wall is still valid. If not, `_guard` removes the half-built objects (`:429-434`).
6. It returns `{id, wall, summary, segment, offset}`.

The AutoCADFeel path follows the same order: click a wall, the panel collects the values, then `place_opening` → `makeWindowPreset` → `Hosts=[wall]` → recompute. It calls `abortTransaction` if the volume didn't change (`openings.py:171-185`).

**Known bugs / pitfalls**

- **Multi-segment walls:** walls from `walls_from_rect` are closed wires, so you must pass `segment=` or `at=`. Otherwise the call fails (`bim.py:361-363`).
- **Offset clamping:** with `at=`, the offset is silently clamped into the clear span. With an explicit `offset`, it fails instead and tells you the maximum offset (`bim.py:389-397`).
- **Moving a door:** a moved door or window does not re-cut its wall by itself. `move` handles that (`bim.py:917`). Edit doors with `door_window_edit`, not raw placement changes.
- **No swing symbol:** FreeCAD skips the opening symbol for a door hinged on sketch edge 1, or with mode 0, because of `if hinge and omode:` (`ArchWindow.py:443`).
- **"Opening only" preset:** it still needs non-zero `h1, h2, w1, w2` (`ArchWindowPresets.py:70-74`). The preset also resets the window's own Placement and puts the placement on the sketch instead (`:543-550`).
- **`getSubVolume` normal:** it ignores `AutoNormalReversed`, so the hole direction can differ from the window's own normal (`ArchWindow.py:838-848`).
- **`BIM_Door` (GUI only):**
  - The `Inlist` typo raises `AttributeError` on window clones (`bimcommands/BimWindow.py:106-107`).
  - Patch 0003 (#32483) makes a window only take a host on the active level.
  - Its shortcut `D,O` clashes with `BIM_ResetCloneColors`.
- **Test output:** `test_bim.py` prints `FAILS:` before the door-split regression runs, then prints a second summary (`test_bim.py:233-248`).

**Evidence**

- Write-ups:
  - `aibridge_AIBridge_aibridge_tools_part_1_2.md` § `bim.py` (lines 87-91).
  - `freecad_Mod_BIM_part_2_2.md` § `ArchWindow.py`, § `ArchWindowPresets.py` (lines 51-75).
  - `aibridge_tests_part_1_2.md` (headless `freecadcmd`).
  - `entries.jsonl` facts: "Precise door/window", "Arch_Window placement", "0003 #32483", "Bugs in part 3", "Shortcut clashes", the test_bim pitfall.
- Source read:
  - `bim.py:215-462`
  - `bim2.py:1489-1493`
  - `tooldocs.py:116-125`
  - `ArchWindowPresets.py:45`
  - `ArchWindow.py:440-444`
  - `BimWindow.py:106-107`
  - `test_bim.py:1-40, 225-248`
  - `AutoCADFeel/acadfeel/openings.py:161-187`
  - Where `ACADFeel_PlaceDoor` is registered: `commands.py:222`, `aliases.py:64`, `ribbon/layouts.py:37`.

**Not found / unsure**

- The `bim.py` write-up gives `_opening` as `bim.py:308-360`. The current source has `overlapping_opening` at 308 and `_opening` at 350-437.
- `openings.py` isn't under `kg/src/addon`; I read it from the working copy at `~/workarea/ai-cad/addon/AutoCADFeel/acadfeel/openings.py`.
- I didn't confirm whether `door_window_edit` works headless.
- I didn't run any of these calls. Also, the request asked to hand this to a subagent, but no Agent tool exists in this session, so I did the research myself.
