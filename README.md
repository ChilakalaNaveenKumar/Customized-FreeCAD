# Customized FreeCAD

FreeCAD 1.1.4 with an AI assistant built in, an AutoCAD-style add-on, and fixes to FreeCAD itself.

| Folder | What it is |
|---|---|
| `aibridge/` | The AI bridge: the in-app chat panel, ~318 `fcad` tools the AI uses, the FreeCAD knowledge base (`kb/`) and tests (`tests/`). |
| `addon/` | AutoCAD Feel workbench: AutoCAD-style ribbon, command line and shortcuts. |
| `freecad-patches/` | Fixes to FreeCAD's own source, as patches for FreeCAD 1.1.4 (`git am` on the 1.1.4 tag). |
| `addon-patches/` | Our fixes to 7 add-ons, with `check.sh` / `apply.sh` to re-apply them after an add-on update. |
| `kg/` | `cadkg`: our knowledge graph of FreeCAD, the add-ons and our code (code only; the 600 MB of built data is regenerated locally). |
| `docs/` | Tool gap lists and research; `project/` (planner, handoff), `issue_plan/` (1,113-issue plan, Phase 0 results), `review/` (code review and fixes), `inventory/` (every command and function). |

## Run
1. Build or install FreeCAD 1.1.4 and apply `freecad-patches/`.
2. Link `aibridge/AIBridge` and `addon/AutoCADFeel` into FreeCAD's `Mod` folder.
3. Build the voice helper once: `sh aibridge/voice/build.sh`.
4. Start FreeCAD and open the AI panel; it uses the `claude` command on this computer.

## Tests
`freecadcmd -u <throwaway user.cfg> aibridge/tests/test_<name>.py` (each prints `ALL OK` or the failures).
