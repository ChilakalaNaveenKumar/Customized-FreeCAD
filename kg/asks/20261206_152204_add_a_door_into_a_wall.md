<!-- cadkg ask | 2026-12-06 15:22 | sonnet | 70 s | $0.48 | 33 turns -->
# add a door into a wall

**Answer**: Use our `door` AI tool. It takes a wall, the position along the wall, and a size, then builds an Arch door from the "Simple door" preset. It sets that door's `Hosts` to the wall, so the wall gets a hole cut for it. It verifies that the wall lost volume and rolls back if not. The tool runs through the transaction wrapper in `registry.py` and imports only `Arch`/`Draft`/`Part`, so it needs no GUI. The headless claim comes from `CONTRACT.md:17`, not from a run. If you want to click a wall instead, use AutoCADFeel's `PlaceDoor` or FreeCAD's `BIM_Door`.

**Functions to use**

1. **`door` tool** — `door(wall, offset=None, width=None, height=None, sill="0", segment=None, at=None, preset="Simple door", name=None)` at `aibridge/AIBridge/aibridge/tools/bim.py:447-452`.
   - Example: `call("door", wall="W", offset="3m", segment=0, width="1m")` (same form as `tests/test_bim.py:109,128`).
   - Width defaults to 900 mm (3 ft imperial), height to 2100 mm (6 ft 8 in) (`bim.py:450-451`).
   - `offset` is measured from the segment start to the door's near edge.
   - `at="x,y"` can replace `offset`. It picks the nearest segment and centres the door on that point (`bim.py:365-379`).
   - Headless: yes, per the tests being "headless (freecadcmd)" (`CONTRACT.md:17`). `FreeCAD.GuiUp` only gates optional colour and Blender refresh (`registry.py:98-109`).
2. **`_opening(kind, wall_ref, offset, width, height, sill, segment, at, preset, name)`** at `bim.py:350-437`. This is the shared core of `door` and `window`.
   - It checks that the target is a Wall and that the preset exists.
   - It checks the segment, that the door fits between the corner walls (`_clear_span`, `bim.py:327`), that it fits the wall height, and that it doesn't overlap another opening (`_existing_overlap`, `bim.py:286`).
   - It builds the door and verifies the wall was actually cut.
   - On success it returns `{id, wall, summary, segment, offset}`.
3. **`Arch.makeWindowPreset(windowtype, width, height, h1, h2, h3, w1, w2, o1, o2, placement=None)`** at `ArchWindowPresets.py:45`. This is the FreeCAD function underneath. The tool calls it at `bim.py:421`, then sets `win.Hosts = [wall]` (`bim.py:424`) and `IfcType` (`bim.py:425`).
   - Headless: yes. It is plain Python and Sketcher.
4. **`door_window_edit(ref, width, height, sill, offset, slide, kind, flip, grill)`** at `bim2.py:1492`. Use it afterwards to resize or slide the door, change its kind, or flip the hinge or swing. The bodies I read only confirm it requires a `Window` object that has `Hosts`.
5. **`opening(host, kind="void", ..., at, width, height, sill)`** at `bimx.py:641`. Use this for a bare hole with no door. It also covers slabs and roofs.
6. **Interactive alternatives (GUI only):**
   - AutoCADFeel `PlaceDoor` calls `openings.start("door")`, which opens a panel and has you click a wall. It uses `place_opening(wall, p0, p1, offset, width, height, sill, preset, kind="door")` at `openings.py:161`.
   - FreeCAD `BIM_Door` at `BimDoor.py:34` subclasses `Arch_Window` with `doormode = True`. It hovers over a face and clicks to place.

**How they connect**
1. First build the wall: `wall(points, thickness, height, align, closed, level, name)` (`bim.py:195`) or `walls_from_rect(width, depth, ...)` (`bim.py:204`). Both return a wall label.
2. `door(...)` is wrapped by `@tool`, which opens a transaction and checks for broken objects afterwards (`registry.py:65-96`).
3. `door` fills in default sizes and calls `_opening`.
4. `_opening` reads the wall's baseline segments with `_segments` (`bim.py:228`) and works out the offset, either from `at` or from `offset`.
5. It validates, then `_extent` (`bim.py:264`) measures the real wall thickness by intersecting a line with the wall solid.
6. It builds the placement. The origin is on the wall's right face, the rotation is rotated 90° about X, and z is the wall's `ZMin` plus the sill (`bim.py:407-414`).
7. `Arch.makeWindowPreset(...)` then builds the door, and `_opening` sets `Hosts` and the IFC type, then joins the door to the wall's level (`_join_level`).
8. `recompute` runs. The wall's volume must drop by at least half of width × min(height, wall height − sill) × thickness (`bim.py:429-432`). The wall must also still be valid.
9. On any failure, `_guard` removes the objects created in the block (`bim.py:24-35`) and the wrapper aborts the transaction (`registry.py:111-115`).

**Known bugs / pitfalls**
- Specify a segment on any wall with more than one segment, e.g. one made by `walls_from_rect`. Without `segment` or `at`, it fails with "has N segments" (`bim.py:361-364`).
- The `door` tool has no hinge or swing argument. Use `door_window_edit(flip=...)` after placing it.
- Hinge bug (upstream): in `ArchWindow.py:443`, `if hinge and omode:` treats hinge index 0 (`Edge1`) and mode 0 as "none". A door hinged on the first sketch edge gets no opening symbol.
- Also in `ArchWindow.py`:
  - `:407-410` has an off-by-one check, so a wire index equal to the wire count raises `IndexError`.
  - `:822-827` picks the wrong wire for clones.
  - `:838-848` makes `getSubVolume` ignore `AutoNormalReversed`, so the hole direction can differ from the door's.
- `removeComponents(window, host)` wrongly appends the host to the window's `Hosts` (entry titled "removeComponents adds host to window Hosts" in `entries.jsonl`). I did not trace the source line.
- `BimWindow.py:105-107`: `Inlist` typo, so selecting a clone of a door or window in the GUI raises `AttributeError`.
- `BimWindow.py:303-311`: the console command is missing a closing parenthesis in the ArchSketch-lock branch.
- `BimWindow.py:356-363`: `baseFace` is never cleared, so the door keeps the first hovered face's orientation. The write-up lists these `BimWindow.py` bugs as upstream, and the part-1 write-up says BimDoor.py is unpatched.
- Patch 0003 (GitHub #32483) on `BimWindow.py` makes `BIM_Door` skip walls that aren't on the active level.
- `openings.py:243-254` (AutoCADFeel): the picker reacts to tree picks that carry no 3D point.
- `openings.place_opening` is the only AutoCADFeel command that aborts its transaction on error (`openings.py:171-185`). The others (`mirrorcmd.apply`, `stairs.make`, `section.plan_cut`) commit in `finally`.
- The wall-volume check fails when the offset is off the wall, so pass a valid `offset` or `at`.

**Evidence**
- Write-ups read:
  - `freecad_Mod_BIM_part_2_2.md` lines 28-75 (ArchWall, ArchWindow, ArchWindowPresets).
  - `freecad_Mod_BIM_bimcommands_part_3_3.md` lines 48-73 (BimWindow).
  - `aibridge_AIBridge_aibridge_tools_part_1_2.md` lines 86-91 (bim.py).
  - `addon_AutoCADFeel_acadfeel_part_1_2.md` lines 201-206 (openings.py).
- Source opened:
  - `bim.py` lines 1-105, 193-463.
  - `registry.py` lines 30-154.
  - `openings.py` lines 75-195.
  - `bim2.py:1488-1499` and `bimx.py:636-647`.
  - The `makeWindowPreset` signature, and the `BIM_Door` class and `doormode` in `BimDoor.py`/`BimWindow.py`.
  - `PlaceDoor` in `commands.py:163`.
- `./cadkg neighbors door` shows `door` → `_opening` (`bim.py:452`) and `units.default` (`bim.py:451`).

**Not found / unsure**
- I did not run the tool.
- I did not read the bodies of `door_window_edit` or `opening` past their signatures.
- I did not open `ArchWindow.py` or `Arch.py` to re-check the upstream bug line numbers. They come from the write-ups.
- I did not check whether `Arch.WindowPresets` lists exactly the preset names the tool accepts. The "Simple door" default comes from `bim.py:225`, and the write-up lists "Simple/Glass door" among the presets.
