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
