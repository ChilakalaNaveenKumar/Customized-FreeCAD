# Code counts: ai-cad (measured 2026-12-06)

Raw numbers for every row: `code_counts.csv` in this folder (one row per area, upstream module and add-on).

## How it was measured

- **Python**: parsed with `ast` (Python 3.11.9). *Functions* = every `def` / `async def`, including methods and
  nested functions. *Methods* = `def`s directly inside a `class` body. *Classes* = every `class`. Extensionless files
  with a `python` shebang (`client/fcad`, `chat-reply`) count as Python. Files that don't parse under 3.11 are counted
  in `py_parse_errors` (Import 4, Manipulator 1, pcb 1; their functions are missing from the totals).
- **C/C++**: Universal Ctags 6.1.0, kinds `C:f` and `C++:f` (function **definitions**, including methods defined
  inline in headers; prototypes/declarations are not counted). Extensions: .cpp .cxx .cc .c .h .hpp .hxx .inl.
- **Swift / shell**: regex for `func name` and `name() {`.
- **Lines**: physical lines (like `wc -l`) of code and markdown files; data files (json, png, sqlite, FCStd) are
  counted as files only.
- **AI tools**: the registration decorator is `@tool(name, summary, mutates=True)` in
  `aibridge/AIBridge/aibridge/registry.py` (it fills `registry.TOOLS`). Counted from the AST: a decorator call
  named `tool` with a string first argument.
- **Test files** (our code): `test_*.py`, `gui_*.py`, `e2e_*.py`, `t_*.py` (humantest GUI scripts) or anything in a
  `tests/`/`test/` folder. For upstream and add-ons this heuristic undercounts (FreeCAD names tests `TestXxx.py`).
- Skipped folders: `__pycache__`, `.git`, `.testcfg`.
- Upstream = `~/workarea/ai-cad/cpp/FreeCAD/src`, the full FreeCAD **1.1.4** tree (CMakeLists says 1.1.4).
  Not `freecad-src/`: that is a sparse checkout of upstream **main** (version.json 27.1.0dev) holding only 9 Python
  modules, used to carry our patches (see the end).
- The Sage knowledge graph is empty for `aibridge`, the repo root and `Customized-FreeCAD`, so everything here is
  from ast/ctags/grep and reading the code.

## Totals

| Scope | Files | Lines | Py files | Py functions | of which methods | Py classes | C++ functions | Tests | AI tools |
|---|---|---|---|---|---|---|---|---|---|
| **Our code (all areas below)** | 402 | 85,316 | 261 | 3,384 | 380 | 92 | 0 | 120 | **367** |
| Upstream FreeCAD 1.1.4 `src/` without 3rdParty | 11,495 | 2,083,563 | 1,717 | 20,605 | 15,684 | 2,876 | 49,624 | – | – |
| Upstream 3rdParty only | 4,935 | 900,860 | 144 | 716 | 390 | 84 | 28,710 | – | – |
| Installed add-ons (24 folders) | 4,503 | 615,212 | 1,492 | 23,199 | 17,615 | 3,564 | 36 | – | – |
| Our patches to FreeCAD | 4 patches | +1,766 / −342 | 77 .py changed | – | – | – | 0 | – | – |

Our code is 100% Python apart from the Swift voice helper (2 Swift files, 15 functions) and shell scripts.
AI tools: 372 `@tool` decorations in total, 5 of them are fake tools inside `aibridge/tests/`; **367 real tools,
all names unique**, matching `knowledge.sqlite` `capability` rows with `kind='tool'` (367). Older docs say 73
(BUILD_BRIEF, 2026-12-02), "73+ from ~33 modules" (RUNTIME_AUDIT) and 318 (DECISION_architecture, README).

## Our code, per area

| Area | Files | Lines | Py files | Py functions | Methods | Classes | Test files | AI tools |
|---|---|---|---|---|---|---|---|---|
| aibridge: core package (`AIBridge/aibridge/*.py` + Init/InitGui) | 19 | 6,461 | 19 | 372 | 147 | 21 | 0 | 0 |
| aibridge: `tools/` (fcad tools) | 49 | 52,025 | 41 | 1,914 | 69 | 16 | 0 | 367 |
| aibridge: `kb/` code (kb.py, kbsql.py, gen/) | 21 | 5,150 | 17 | 151 | 17 | 8 | 0 | 0 |
| aibridge: `playbooks/` (22 markdown + 11 other files) | 33 | 1,346 | 0 | 0 | 0 | 0 | 0 | 0 |
| aibridge: `prompts/` | 1 | 190 | 0 | 0 | 0 | 0 | 0 | 0 |
| aibridge: `tests/` | 62 | 8,761 | 54 | 232 | 9 | 4 | 54 | (5 fakes) |
| aibridge: `voice/` (Swift helper + build.sh) | 5 | 263 | 0 | 15 Swift/sh | – | – | 0 | 0 |
| aibridge: `client/` (fcad, chat-reply, mcp_server.py; `fc` is a symlink) | 3 | 209 | 3 | 11 | 0 | 0 | 0 | 0 |
| aibridge: `bench/` | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| `addon/AutoCADFeel` | 71 | 6,020 | 41 | 436 | 132 | 37 | 0 | 0 |
| `addon/test` (AutoCADFeel tests) | 59 | 1,805 | 26 | 114 | 6 | 6 | 26 | 0 |
| `library/tools` (catalogue + download scripts) | 14 | 831 | 14 | 21 | 0 | 0 | 0 | 0 |
| `humantest` (.py/.sh only; 956 PNGs etc. not counted) | 59 | 1,724 | 46 | 133 | 0 | 0 | 40 | 0 |
| `cpp` (ours: fetch.sh only; the tree is upstream) | 1 | 9 | 0 | 0 | 0 | 0 | 0 | 0 |
| `Customized-FreeCAD/docs` + README | 5 | 522 | 0 | 0 | 0 | 0 | 0 | 0 |

Data next to the code (rows in read-only queries):
- `aibridge/kb/knowledge.sqlite` (28 MB, FreeCAD 1.1.4, "all rows verified=0, static source parse"):
  capability 5,743 (api 3,588, command 1,788, tool 367), parameter 8,156, object_type 955, object_property 12,245,
  api_function 3,588, task_option 5,811, tool_coverage 1,102, operation_applies 1,372; FTS5 `kb_fts` + trigram `kb_tri`.
- `aibridge/kb/reference.sqlite` (147 MB): ref_item 31,301 (older / unverified material).
- `library/catalog.sqlite` (31 MB), table `item` + FTS5 `item_fts`: ambientcg material 2,047 (2,045 downloaded),
  freecad-library static_model 6,148 (all downloaded), polyhaven hdri 1,001 / texture 874 / static_model 522
  (521 downloaded), makehuman person 20, bd_warehouse parametric_family 105, github parametric_family 55 +
  static_model 79, kicad footprint 15,472 + model3d 7,258 (catalogued, not downloaded).

### AI tools per module (`aibridge/AIBridge/aibridge/tools/`, 40 modules + `__init__.py`)

| Module | Lines | Tools | Module | Lines | Tools | Module | Lines | Tools |
|---|---|---|---|---|---|---|---|---|
| parts2 | 3,722 | 28 | elec_io | 1,392 | 19 | finish | 509 | 3 |
| bim2 | 3,756 | 27 | bimx | 2,214 | 17 | observe | 1,034 | 3 |
| extra_wb | 1,669 | 25 | mfg | 2,515 | 17 | review | 153 | 3 |
| draft2 | 3,572 | 23 | partdesign | 1,978 | 17 | science | 396 | 3 |
| draft2d | 1,796 | 22 | core | 787 | 15 | spec | 239 | 3 |
| app_x | 2,242 | 20 | geom | 506 | 14 | window | 120 | 3 |
| viz_mfg | 3,969 | 20 | edit | 1,984 | 13 | copy | 343 | 2 |
| bim | 990 | 11 | elec2 | 3,805 | 10 | render | 1,677 | 2 |
| plan | 849 | 7 | kicad_backend | 1,562 | 6 | script | 105 | 2 |
| query | 1,346 | 7 | storey | 1,257 | 5 | drawings, kb, perf, playbook, schematic, sheetpage, viewctl | – | 1 each |
| mech | 862 | 4 | assets | 330 | 3 | mech_lib | 718 | 3 |
| interior | 1,344 | 3 | | | | | | |

## Upstream FreeCAD 1.1.4 (`cpp/FreeCAD/src`), per module

| Module | C++ files | C++ lines | C++ functions | Py files | Py lines | Py functions | Py classes |
|---|---|---|---|---|---|---|---|
| App | 172 | 97,621 | 3,826 | 3 | 1,114 | 27 | 6 |
| Base | 146 | 51,885 | 2,518 | 0 | 0 | 0 | 0 |
| Gui | 712 | 262,118 | 11,028 | 5 | 1,118 | 45 | 10 |
| Main | 4 | 1,224 | 24 | 0 | 0 | 0 | 0 |
| Tools | 35 | 7,716 | 640 | 56 | 16,006 | 793 | 92 |
| Ext | 0 | 0 | 0 | 9 | 322 | 18 | 3 |
| MacAppBundle / src root / Doc / Mod root | 6 | 633 | 6 | 3 | 261 | 0 | 0 |
| 3rdParty | 3,460 | 873,827 | 28,710 | 144 | 22,376 | 716 | 84 |
| Mod/AddonManager | 0 | 0 | 0 | 99 | 23,814 | 1,481 | 228 |
| Mod/Assembly | 47 | 9,193 | 320 | 24 | 9,316 | 589 | 63 |
| Mod/BIM | 0 | 0 | 0 | 207 | 92,576 | 2,991 | 578 |
| Mod/CAM | 132 | 45,880 | 1,783 | 363 | 112,119 | 4,748 | 553 |
| Mod/Cloud | 9 | 2,228 | 55 | 2 | 32 | 3 | 1 |
| Mod/Draft | 4 | 190 | 4 | 238 | 73,034 | 2,361 | 242 |
| Mod/Fem | 262 | 58,833 | 1,926 | 391 | 261,850 | 2,614 | 371 |
| Mod/Help | 0 | 0 | 0 | 2 | 537 | 21 | 1 |
| Mod/Idf | 0 | 0 | 0 | 2 | 429 | 11 | 0 |
| Mod/Import | 51 | 15,132 | 424 | 24 | 189,189 | 2,018 | 316 |
| Mod/Inspection | 14 | 3,174 | 115 | 2 | 77 | 3 | 1 |
| Mod/JtReader | 24 | 2,303 | 86 | 2 | 37 | 0 | 0 |
| Mod/Material | 115 | 29,292 | 1,666 | 18 | 4,534 | 153 | 13 |
| Mod/Measure | 44 | 9,182 | 326 | 4 | 285 | 15 | 2 |
| Mod/Mesh | 395 | 116,976 | 4,243 | 5 | 1,154 | 75 | 12 |
| Mod/MeshPart | 30 | 8,649 | 283 | 3 | 238 | 10 | 4 |
| Mod/OpenSCAD | 0 | 0 | 0 | 21 | 6,148 | 340 | 38 |
| Mod/Part | 423 | 146,321 | 5,495 | 42 | 8,849 | 493 | 79 |
| Mod/PartDesign | 214 | 53,824 | 1,664 | 55 | 12,801 | 539 | 73 |
| Mod/Plot | 0 | 0 | 0 | 1 | 495 | 28 | 2 |
| Mod/Points | 29 | 8,858 | 339 | 4 | 148 | 4 | 1 |
| Mod/ReverseEngineering | 30 | 7,730 | 224 | 2 | 79 | 3 | 1 |
| Mod/Robot | 213 | 30,762 | 1,549 | 6 | 317 | 6 | 1 |
| Mod/Sandbox | 19 | 5,674 | 303 | 3 | 911 | 32 | 2 |
| Mod/Show | 0 | 0 | 0 | 15 | 1,704 | 124 | 16 |
| Mod/Sketcher | 174 | 118,249 | 4,316 | 16 | 2,200 | 73 | 8 |
| Mod/Spreadsheet | 54 | 17,492 | 662 | 6 | 2,806 | 122 | 8 |
| Mod/Start | 37 | 4,166 | 132 | 3 | 182 | 9 | 1 |
| Mod/Surface | 47 | 8,548 | 308 | 5 | 161 | 6 | 2 |
| Mod/TechDraw | 450 | 116,435 | 5,278 | 36 | 4,086 | 130 | 25 |
| Mod/TemplatePyMod | 0 | 0 | 0 | 13 | 2,057 | 255 | 48 |
| Mod/Test | 6 | 1,068 | 59 | 22 | 5,977 | 440 | 74 |
| Mod/Tux | 0 | 0 | 0 | 4 | 1,346 | 25 | 1 |
| Mod/Web | 5 | 627 | 22 | 1 | 26 | 0 | 0 |
| **Mod/* total** | 2,828 | 820,786 | 31,582 | 1,641 | 819,514 | 19,722 | 2,765 |

Mod/Import's 189k Python lines include 4 files that don't parse under Python 3.11 (their functions are not counted).

## Installed add-ons (`~/Library/Application Support/FreeCAD/v1-1/Mod`)

AIBridge and AutoCADFeel are **not** in this folder: they are symlinked into the dev app's own
`apps/FreeCAD-dev.app/Contents/Resources/Mod/` (AIBridge -> `aibridge/AIBridge`, AutoCADFeel -> `addon/AutoCADFeel`).

| Add-on | Py files | Py lines | Py functions | Py classes | C++ functions | Py parse errors |
|---|---|---|---|---|---|---|
| pcb | 280 | 172,064 | 8,485 | 1,314 | 36 | 1 |
| A2plus | 38 | 63,982 | 825 | 153 | 0 | 0 |
| woodworking | 158 | 67,116 | 1,333 | 185 | 0 | 0 |
| kicadStepUpMod | 34 | 44,667 | 1,087 | 159 | 0 | 0 |
| HistoryWorkbench | 320 | 43,426 | 2,394 | 433 | 0 | 0 |
| Reinforcement | 66 | 36,893 | 678 | 65 | 0 | 0 |
| Curves | 121 | 33,231 | 2,521 | 315 | 0 | 0 |
| sheetmetal | 37 | 17,931 | 749 | 107 | 0 | 0 |
| fasteners | 95 | 14,965 | 455 | 49 | 0 | 0 |
| Cables | 36 | 14,426 | 611 | 67 | 0 | 0 |
| Manipulator | 10 | 14,419 | 484 | 56 | 0 | 1 |
| Silk | 43 | 14,012 | 325 | 80 | 0 | 0 |
| lattice2 | 74 | 13,107 | 819 | 165 | 0 | 0 |
| freecad.gears | 53 | 11,006 | 514 | 50 | 0 | 0 |
| dodo | 18 | 8,088 | 547 | 135 | 0 | 0 |
| FrameForge | 25 | 6,765 | 275 | 37 | 0 | 0 |
| LCInterlocking | 32 | 6,123 | 360 | 60 | 0 | 0 |
| Gridfinity | 17 | 5,084 | 214 | 44 | 0 | 0 |
| Defeaturing | 8 | 4,115 | 125 | 19 | 0 | 0 |
| CurvedShapes | 12 | 3,361 | 166 | 23 | 0 | 0 |
| ThreadProfile | 6 | 2,151 | 90 | 11 | 0 | 0 |
| ExplodedAssembly | 4 | 1,362 | 99 | 31 | 0 | 0 |
| 3D_Printing_Tools | 5 | 739 | 43 | 6 | 0 | 0 |
| symbols_library | 0 | 0 | 0 | 0 | 0 | 0 |
| **Total (24)** | 1,492 | 599,033 | 23,199 | 3,564 | 36 | 2 |

## What we patched in FreeCAD

`Customized-FreeCAD/freecad-patches/` holds 4 `git format-patch` files (4,181 lines). They are our 4 commits in
`freecad-src/` on branch `fix/python-bugs`, on top of upstream commit `b2f7b0e` (2026-12-01, "BIM: IFC export: include
doors and windows in assembly #31636"). `git diff --shortstat b2f7b0e HEAD`: **80 files, +1,766 / −342**.

| Patch | Files | + / − | What |
|---|---|---|---|
| 0001 Python-side fixes found while testing BIM/Draft/FEM/OpenSCAD/Spreadsheet/CAM | 33 | +689 / −138 | runtime bugs found by our tests |
| 0002 BIM/Draft/importer fixes from the QA hunt (`qa/findings_bim.jsonl`) | 20 | +301 / −74 | QA findings |
| 0003 GitHub P1/P2 fixes (#34752 safe quantity, #31835, #28368, #31879, #32130, #27647, #34731, #18727, #32483, #27982, #26248, #24880, #34380, #24929, #31637, #30773) + BIM restore with empty program version | 30 | +698 / −98 | upstream issues |
| 0004 Headless fixes: angular dimension angle, WebGL export camera, SH3D import, ArchVRM colours | 4 | +78 / −32 | headless/export |

By module: BIM 37 files (+657/−171), Draft 20 (+544/−113), OpenSCAD 10 (+176/−10), Fem 4 (+117/−17),
Spreadsheet 3 (+126/−17), CAM 3 (+88/−6), Tux 2 (+47/−7), Show 1 (+11/−1). By type: 77 `.py`, 2 `.txt`, 1 `.ui`.
**No C++ file is patched**: every fix is in FreeCAD's Python modules.

Where the patches actually live (checked by searching each changed `.py` file for its first added line of 30+ chars):
- The running dev app `apps/FreeCAD-dev.app/Contents/Resources/Mod/...`: found in **62 of 70** changed files that exist
  there, so the app carries the patches, edited in place. The other 8 were not confirmed (the sample line may differ).
- `cpp/FreeCAD` (the 1.1.4 tree the app is built from): found in 2 of 72, i.e. the source tree is unpatched.
- The README says "`git am` on the 1.1.4 tag", but the commits sit on a main-branch snapshot; whether they apply
  cleanly to 1.1.4 was **not tested** (`cpp/FreeCAD/.git` is a symlink to `/Volumes/ADATA/...`, not mounted, so no git
  there today).
- `freecad-src` also has one uncommitted change: `src/MacAppBundle/FreeCAD.app/Contents/Info.plist`.

Other customisations outside the patches (from the code): our add-on changes FreeCAD behaviour at run time rather
than in source — `bimfast.py` monkey-patches BIM storey/site view providers, `guards.py` guards C++ quantity fields
(upstream #34752) and BIM's IFC observer, `InitGui.py` sets `MaxUndoSize`, turns off the Task Watcher and mutes
`qt.qpa.*` log categories.

## Mirror drift (for awareness)

`Customized-FreeCAD/` (last commit 2026-12-04 13:13) is a subtree copy of `aibridge/` and `addon/`. Today
`diff -rq` shows 46 differing entries in `AIBridge/` and 18 in `AutoCADFeel/`, and the `aibridge` working repo has 65
uncommitted changes. The counts above are from the working copies (`aibridge/`, `addon/`), not the mirror.
