# AI Bridge — design contract (shared by all builders)

Goal: let an AI (now Claude Code, later any model) build in FreeCAD with few tokens and few attempts,
while every action is visible live and recorded for frame-by-frame replay.

## Layout (~/workarea/ai-cad/aibridge/)
- `AIBridge/`            FreeCAD add-on (installed into the dev app's Mod via symlink)
  - `aibridge/registry.py` `@tool` decorator + registry; arg validation; result shaping
  - `aibridge/units.py`    ONE place for all unit parsing/formatting
  - `aibridge/server.py`   localhost JSON-RPC server inside FreeCAD (runs tools on the Qt main thread)
  - `aibridge/replay.py`   action log + replay
  - `aibridge/tools/*.py`  tool modules (bim.py, copy.py, observe.py, …), each registers with `@tool`
- `client/fcad`          CLI (not `fc`: zsh builtin): `fcad <tool> key=value ...` → prints compact JSON (used from Claude Code via Bash)
- `client/mcp_server.py` MCP stdio wrapper over the same RPC (for later / other clients)
- `kb/`                  knowledge base generator + output + `how_to` search
- `bench/`               benchmark tasks + token/attempt measurements
- `tests/`               headless tests (freecadcmd) per module

## Tool rules (every tool)
1. Signature: plain Python function, keyword args only, registered with `@tool(name, summary)`.
   Lengths/angles accept strings with units ("1.2m", "900mm", "4'6\"", "30deg") or numbers (= mm / degrees).
   Parse ONLY via `units.length()` / `units.angle()`; store/compute in mm internally.
2. Runs inside ONE FreeCAD transaction named after the tool ("AI: wall") → one undo step.
3. Returns a compact dict (aim < 60 tokens): `{"ok": true, "id": "Wall001", "summary": "Wall 8.00 m x 200 mm x 3.00 m, valid", ...}`.
   Every number in a summary carries its unit. No images unless the tool is `look`.
4. Built-in post-checks: verify the result (valid solid, opening cut the wall, copy identical...).
   On failure: undo own transaction, return `{"ok": false, "error": "...", "hint": "how to fix"}`.
5. Objects are referenced by FreeCAD Label OR Name (resolve via registry helper `obj(ref)`).
6. Never print to stderr (FreeCAD shows it as red error popups). Use the module logger.
7. Every call is appended to the replay log by the server (tool, args, result, timing, thumbnail).

## Tool modules
- `core.py`    new_doc, open_doc, save_doc, undo, redo, select, delete, set_prop, get_prop, recompute, replay_list/goto/apply
- `bim.py`     level, wall, walls_from_rect, door, window, slab, roof, room, stairs, move, reshape
- `copy.py`    copy, array
- `observe.py` state, look, analyze;  `kb.py` how_to
- `geom.py`    general modeling (every result checked: not null, valid, closed/solid when required, non-zero size):
  - `line(start, end)` Draft line; `polyline(points, closed)` Draft wire, points "0,0; 4m,0; 4m,3m", closed makes a face
  - `arc(center, radius, start_angle, end_angle)` CCW from start to end (0deg=+x); `circle(center, radius)` with face
  - `curve(points, kind=bspline|bezier, closed)` B-spline through points / Bezier control points; reports length + self_intersects
  - `rect(corner, width, height)` lower-left corner, +x/+y, with face
  - `extrude(ref, height | by, solid=true)` Part Extrusion; height goes along the profile normal (+z for flat), open profile needs solid=false; reports volume
  - `revolve(ref, axis_point, axis_dir=x|y|z|"dx,dy,dz", angle=360deg)` Part Revolution; reports volume
  - `boolean(op=cut|fuse|common, base, tools)` Part Cut/MultiFuse/MultiCommon; refuses non-solids and tools that don't overlap (empty/unchanged)
  - `fillet(ref, radius, edges=all|"1,3")` Part Fillet; pre-tested, refuses radii too big for the edges
  All take optional `name` (unique label). Summaries echo feet-inches / ft2 / ft3 in imperial calls.

## RPC
- Server listens on 127.0.0.1:47800 (configurable), newline-delimited JSON: `{"id":1,"tool":"wall","args":{...}}`
  → `{"id":1,"result":{...}}`. Calls are executed on the Qt main thread (QTimer/queued), one at a time.
- `fcad tools` lists tools with one-line summaries; `fcad help <tool>` shows its args.

## Replay log
- Per document: `<doc>.aireplay/` folder next to the .FCStd (or in ~/workarea/ai-cad/replays/<doc>/ when unsaved):
  `steps.jsonl` (one line per tool call: n, t, tool, args, result, undo_name, camera) + `thumbs/NNNN.png`.
- Replay = step through FreeCAD undo/redo transactions + restore each step's camera; UI comes later.

## Testing
- Headless: OMP_NUM_THREADS=2 ~/workarea/ai-cad/apps/FreeCAD-dev.app/Contents/Resources/bin/freecadcmd tests/test_<module>.py
- GUI (only when needed): check `pgrep -f "FreeCAD-dev.app/Contents/Resources/bin/freecad"` is empty first;
  use ~/workarea/ai-cad/humantest/launch2.sh <name> dev <setup.py> / stop2.sh <name>; kill only your own PID.
- No real mouse automation (no pyautogui / rec-kit) by builders.
- Minimal code comments (≤2 lines). Local only: never push or post anything.
