# AutoCAD Feel for FreeCAD 1.1

Makes FreeCAD behave more like AutoCAD for 2D plan drawing: command line with AutoCAD aliases,
window/crossing selection, a hand (pan) tool, a one-click preference preset and a command search.
Pure Python, no build step. Tested on FreeCAD 1.1.4 (macOS).

## Install

Copy the `AutoCADFeel` folder (the one containing `InitGui.py`) into the user `Mod` folder, then restart FreeCAD.

- Windows: `%APPDATA%\FreeCAD\v1-1\Mod\AutoCADFeel`
- macOS: `~/Library/Application Support/FreeCAD/v1-1/Mod/AutoCADFeel`
- Linux: `~/.local/share/FreeCAD/v1-1/Mod/AutoCADFeel`

You get an **AutoCAD** menu in the menu bar and a **Command** dock at the bottom.

## Use

1. Menu **AutoCAD > Apply AutoCAD feel** (undo with **Restore previous settings**).
   It saves your old values first, then sets: Revit navigation style (wheel zoom, middle-drag pan,
   Shift+middle orbit), zoom at cursor, invert zoom, new documents open in Top view,
   pick radius 8, Draft snaps (lock, endpoint, midpoint, center, intersection) and snap range 12.
   Restart FreeCAD for navigation changes to fully apply. It also turns on window/crossing selection.
2. Click the command line (or Ctrl+Shift+Space), type an alias, press Enter (or Space).
   Enter/Space on an empty line repeats the last command. Up/Down walk history. Esc cancels.
   While a Draft tool waits for a point you can type `x,y`, `@dx,dy`, or a length/radius.
   Unknown text lists the closest commands; type the number to run one.
3. Drag with the left button on empty space: left to right = **window** (blue, solid, objects fully
   inside); right to left = **crossing** (green, dashed, objects touched). Shift/Ctrl adds to the selection.
   Disabled while a Draft command or an edit mode is active. Toggle in the AutoCAD menu.
4. `P` / `PAN` turns on the hand tool: left-drag pans until you type `P` again.
5. **Ctrl+K** opens the command search (filters every registered command, Enter runs it).
   FreeCAD 1.1.4 has no built-in command search (only Search Objects and preferences search).
6. F3 object snap, F7 grid, F8 ortho (work from any workbench).

Shortcuts are defined in `acadfeel/commands.py` (`accel`).

## Aliases

| Alias | FreeCAD command | AutoCAD name |
|---|---|---|
| L, LINE | Draft_Line | Line |
| PL, PLINE | Draft_Wire | Polyline |
| C, CIRCLE | Draft_Circle | Circle |
| A, ARC | Draft_Arc | Arc |
| REC, RECTANG, RECTANGLE | Draft_Rectangle | Rectangle |
| POL, POLYGON | Draft_Polygon | Polygon |
| EL, ELLIPSE | Draft_Ellipse | Ellipse |
| SPL, SPLINE | Draft_BSpline | Spline |
| PO, POINT | Draft_Point | Point |
| M, MOVE | Draft_Move | Move |
| CO, CP, COPY | Draft_Move (copy mode on) | Copy |
| RO, ROTATE | Draft_Rotate | Rotate |
| SC, SCALE | Draft_Scale | Scale |
| O, OFFSET | Draft_Offset | Offset |
| TR, TRIM, EX, EXTEND | Draft_Trimex | Trim / Extend |
| MI, MIRROR | Draft_Mirror | Mirror |
| AR, ARRAY, ARRAYRECT | Draft_OrthoArray | Rectangular array |
| ARRAYPOLAR, ARP | Draft_PolarArray | Polar array |
| F, FILLET | Draft_Fillet | Fillet |
| S, STRETCH | Draft_Stretch | Stretch |
| BR, BREAK | Draft_Split | Break |
| J, JOIN | Draft_Join | Join |
| X, EXPLODE | Draft_Downgrade | Explode |
| CL, CLONE | Draft_Clone | Clone |
| DI, DIST, MEA, MEASUREGEOM | Std_Measure | Measure distance |
| DIM, DLI, DIMLINEAR | Draft_Dimension | Dimension |
| T, MT, TEXT, MTEXT | Draft_Text | Text |
| H, BH, HATCH | Draft_Hatch | Hatch |
| LA, LAYER | Draft_Layer | Layer |
| UCS, PLAN | Draft_SelectPlane | Working plane |
| E, ERASE, DEL, DELETE | Std_Delete | Erase |
| U, UNDO | Std_Undo | Undo |
| REDO | Std_Redo | Redo |
| ORTHO | Draft_Snap_Ortho | Ortho mode |
| OSNAP, OS | Draft_Snap_Lock | Object snap on/off |
| SNAP | Draft_Snap_Grid | Grid snap |
| GRID, GR | Draft_ToggleGrid | Grid display |
| RE, REGEN | Std_Refresh | Regen |
| NEW, N | Std_New | New |
| OPEN | Std_Open | Open |
| SAVE, QSAVE | Std_Save | Save |
| SAVEAS | Std_SaveAs | Save as |
| PRINT, PLOT | Std_Print | Plot |
| PR, PROPERTIES, MO | Std_Properties | Properties |
| ALL | Std_SelectAll | Select all |
| TOP | Std_ViewTop | Top view |
| FRONT | Std_ViewFront | Front view |
| ISO, SWISO | Std_ViewIsometric | Isometric view |
| Z, ZOOM | zoom | Zoom (then E, A, W, S) |
| ZE, ZA | Std_ViewFitAll | Zoom extents |
| ZW | Std_ViewBoxZoom | Zoom window |
| ZS | Std_ViewFitSelection | Zoom selection |
| P, PAN | pan | Pan (hand tool, drag with left button) |
| HELP, ? | help | List aliases |
| FIND, SEARCH | search | Command search popup |

`Z` then `E`/`A`/`W`/`S` (or `ZE`, `ZW`, `ZS`) zooms. Draft commands switch to the Draft workbench automatically.
Copy-mode aliases set Draft's `CopyMode` preference; `M`, `RO`, `SC`, `MI` clear it.

## Command line, prompts and keys (this update)

- **Alias file**: `AutoCADFeel/aliases.pgp`, one `ALIAS, *Command_Name  ; label` per line (`;` comments, last definition wins,
  `*Draft_Move +copy` = copy mode, `*@pan` = built-in function). Built-in table is the fallback. Sets added: BIM (WA WN DR SB BM COL ST RF SE LV),
  CAM (JOB PROF/PROFILE POCKET DRILL ADAPTIVE FACE SIM POST), PartDesign (PAD POC FIL CHA BODY SK), POLAR, SP, CY, ORBIT/3DO. CO stays Copy, DI measure, O Offset.
  Aliases to commands of another workbench activate it first.
- **Prompts**: while a tool runs the command line shows `Line: Specify next point [Undo/Close/Relative] <Enter=finish, Esc=cancel>` and Draft's
  in-tool keys. Type an option word, its initial or Draft's key to use it; numbers, `x,y`, `@dx,dy` go to the point input, other values to the focused Tasks field.
  Empty Enter or Space = finish, Esc = cancel. The same prompt is echoed in the status bar.
- **Completer**: typing shows `L/LINE  Line  (L, I)` rows (alias, menu text, native shortcut); Ctrl+K search uses the same list.
- **keys.install/uninstall(mw)** (Apply/Restore): Space in the 3D view repeats the last command (Toggle Visibility moves to `H, H`,
  Toggle Wireframe off Shift+Space to `T, W`), F3 snap, F7 grid, F8 ortho (via commands.py when present), F10 polar (Step Over moves to Alt+F10),
  F12 cursor input (stub message), Ctrl+1 property view, Ctrl+0 clean screen (BIM Toggle Panels moves to Ctrl+Shift+0), Esc leaves the pan tool.
  Original shortcuts are saved in `Mod/AutoCADFeel/KeysSaved` and put back exactly.
- **statusbar.install/uninstall(mw)**: SNAP GRID ORTHO POLAR toggles, SELECT (window/crossing) and "N selected" on the right, prompt echo on the left.
  With the ribbon on, the Workbench selector and Draft tray move into the status bar.
- **Apply also sets** (all saved and restored): Tasks overlay Width 380 (`MainWindow/DockWindows/OverlayRight`), TaskShow, Combo view enabled
  (Tree/Property separate docks off), task watchers off (`Preferences/DockWindows/TaskWatcher/Enabled`) plus `Gui.Control.clearTaskWatcher()` in BIM,
  DefaultShapeLineColor #E0E0E0FF, pick radius 8. Overlay width and dock settings apply after a restart.

## Notes

Window selection projects each visible object's vertices and discretised edges to the screen, so
filled faces are selected by their outline only.
