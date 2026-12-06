# Fixes: kb (2026-12-06)

Area: `aibridge/kb/`, `AIBridge/aibridge/tools/kb.py`, `tests/test_kb.py`, `tests/test_rv_kb_*.py`.
Originals of every edited file: `analysis/review_2026-12-06/orig/kb/aibridge/...` (also the cards and COVERAGE.md
as they were). Run outputs: `analysis/review_2026-12-06/evidence_kb/` (`passing_runs/` = the six tests under the
locked freecadcmd; `reverted_fix_runs/` = the same tests with one fix put back to the old code, each one fails).

## Counts

| what | before | after |
|---|---|---|
| wiki cache files | 1,102 | 1,102 (none deleted) |
| wiki pages with page text | 896 (204 empty + 2 holding only a redirect line) | 910 |
| wiki pages without text | 206, cause unknown | 192, every one listed with its reason in `kb/raw/wiki_index.json` |
| API modules in the collector list | 73 | 74 (3 wrong names corrected, 1 non-existent module replaced by the 2 real ones) |
| API modules collected | 21 (889 items) | 64 (1,318 items) |
| API modules with `.start` and no `.json` | 10 | 0 |
| API modules never started | 38 | 0 |
| API cards (`cards/api.jsonl`) | 889 | 1,316 |
| command cards with wiki text | 869 | 879 (11 gained, 1 lost: it only held a redirect line) |
| reference layer rows (`ref_item`) | 31,301 | 31,728 (+427, all API cards) |
| reference layer links (`ref_link`) | 152,104 | 152,113 |
| capabilities / types / properties in `knowledge.sqlite` | 5,743 / 955 / 12,245 | unchanged: file not replaced (see Owner decisions) |

### 1. The 204 empty wiki files
- 72 were redirect pages. The wiki answers a redirect with one short line (`#REDIRECT [[Target]]`); the old
  collector cached every answer under 80 characters as empty.
  - 13 point to a real page: fetched through the redirect and filled (BIM_Common, BIM_Compound, BIM_Cut,
    BIM_Extrude, BIM_Fuse, BIM_Offset2D, BIM_SimpleCopy, CAM_OperationCopy, FEM_ConstraintElectrostaticPotential,
    Property_editor, Scripting_examples, Std_Transform, Std_TreeViewActions).
  - 59 point to an overview page (56 to a `*_Workbench` page, 2 to `Std_Base`, 1 to `Std_View_Menu`). They have no
    page of their own. Left empty and listed, so a command card does not get the whole workbench text.
- 132 do not exist (HTTP 404). Listed as "no such page".
- 0 failed: about 340 requests, one at a time with a 1 s pause, no error and no rate limit. Nothing shows that an
  earlier failed fetch or a rate limit caused any of the 204.
- Result: fixed 13, truly missing 132, no own page 59, still failing 0.
- Also found: 2 files were not empty but held only a redirect line. `Dodo_Workbench` now has the page it points
  to (Flamingo_Workbench). `Sketcher_CompBSplineShowHideGeometryInformation` points to the Sketcher overview; its
  80-byte file is left as it is, it is listed, and `wiki.parse` no longer reads a redirect line as a page.
- A last run of the collector made 0 requests: nothing is retried forever. `--recheck-missing` asks again.

### 2. The 10 API modules with a marker and no data
- Which: JointObject, MeshPart, PartDesign, Path.Main.Job, Path.Op.Adaptive, Path.Op.Drilling, Path.Op.Pocket,
  Path.Op.Profile, Path.Post.Processor, UtilsAssembly.
- Why: not a crash and not the GUI. Each imports cleanly alone. The collector called `.startswith` on a function's
  `__module__`; for built-in functions (`PartDesign.makeFilletArc`, Qt's `translate`, which most of these modules
  import) that value is a module, not text. The exception was not caught, the run ended, and the old rule
  "marker exists, skip" then hid the module for good. The same error stopped the run before the 38 later modules.
- All 10 are collected now (PartDesign 1 item, MeshPart 7, Path.Main.Job 10, Path.Op.Profile 4, Path.Op.Pocket 4,
  Path.Op.Drilling 3, Path.Op.Adaptive 12, Path.Post.Processor 8, JointObject 10, UtilsAssembly 73).
- Not collected (10), each with an error record in `raw/api/<module>.json`:
  - needs window (9): CFrame, CPipe, RebarTools (`FreeCADGui.addCommand` does not exist headless); HelicalRebar,
    fFeatures (`FreeCADGui.UiLoader`); FSScrewCalc (`from FreeCAD import Gui`); archCable, archCableConduit,
    wireFlex (`Draft.ViewProviderWire` exists only with the GUI). The GUI was not started.
  - ThreadProfileCmd: import fails headless with `TypeError("'str' object is not callable")`. Not proven to be a
    window problem, so it is recorded as a plain error.
- Wrong names in the list, corrected: `importIFC` -> `importers.importIFC`, `exportIFC` -> `importers.exportIFC`,
  `Units` -> `FreeCAD.Units`, `freecad.gears.rackgear` (no such file) -> `involutegearrack` + `cycloidgearrack`.
  `Part.BRepOffsetAPI` is an attribute, not a file; it is read now (2 items).
- Left behind, not deleted: `raw/api/Units.json`, `importIFC.json`, `exportIFC.json` (old-name error records). The
  card builder skips them and the coverage report no longer lists them.

### 3. Rebuild
- `gen/build_cards.py` first in a scratch copy of kb/, compared (only additions: +427 API cards, 12 command
  cards changed, nothing removed), then on the live `cards/`.
- `gen/build_knowledge.py --out <scratch>/k.sqlite` (65.9 s). Live files checked unchanged by sha1 after the run.
- Row counts, live vs scratch: table above for the reference layer. Knowledge layer: capability 5,743 -> 5,744,
  operation_applies 1,372 -> 1,379, tool_coverage 1,102 -> 1,111, source_ref 7,727 -> 7,728, kb_fts/kb_tri
  17,477 -> 17,478; api_function, object_type, object_property, parameter, task_option equal.
- Replaced: `kb/reference.sqlite` and the run summary. The summary is `kb/gen/build_knowledge.last.json`
  (there is no `kb/last.json`). Previous files kept as `kb/reference.sqlite.bak-2026-12-06` and
  `kb/gen/build_knowledge.last.json.bak-2026-12-06`.
- Not replaced: `kb/knowledge.sqlite` (sha1 unchanged, 90f4b7f4...). See Owner decisions.
- `kb/COVERAGE.md` regenerated by `gen/coverage.py`.

## Findings

| finding | status | files changed | what changed (one line) | test that failed before and passes now |
|---|---|---|---|---|
| Gap 1 / review :158: 204 empty wiki files, pages under 80 characters cached as empty, redirects lost | fixed + tested | kb/gen/fetch_wiki.py, kb/gen/wiki.py | Redirects are followed (3 hops, loops caught); missing pages go to `raw/wiki_index.json` and are not asked again; an empty or redirect-only cache file is fetched again; only page text is written | test_rv_kb_fetch_wiki: with the old skip rule 4 checks fail, without redirect following 8 fail, with wiki.parse reverted 1 fails |
| PIT-P0066 fetch_wiki: only a 404 may be cached as missing | fixed + tested | kb/gen/fetch_wiki.py | A network error or HTTP 5xx writes nothing and lists nothing; it is retried next run; 5 errors in a row stop the run | test_rv_kb_fetch_wiki (local stand-in server: 200 / 404 / 503): errors treated as missing -> 7 checks fail; no stop -> 1 fails |
| MINOR fetch_wiki.py:27: errors counted as misses | fixed + tested | kb/gen/fetch_wiki.py | Separate counts: fetched, through a redirect, missing, errors | same test ("collect over HTTP sorts 200 / 404 / 503") |
| NIT :157 hard-coded home paths in the three collectors | fixed | fetch_wiki.py, x_api.py, x_commands.py | Paths come from the file's own location | the new tests load the files by relative path |
| Gap 2 / PIT-P0066 x_api: 10 modules with `.start` and no `.json` | fixed + tested | kb/gen/x_api.py | `__module__` that is a module object is read by its name; every module ends with a `.json`; the run prints `NOT COLLECTED n: ...` | test_rv_kb_x_api on the real PartDesign and MeshPart: old code raises `AttributeError ... 'startswith'` |
| MINOR x_api.py:27-29: one interrupted run marks a module crashed for good | fixed + tested | kb/gen/x_api.py | The marker holds a try count and the dying run's Python stack; a second try is made; after 2 deaths an error record with the trace is written; an import error is tried again every run; `KB_API_ONLY=<module>` forces a retry | test_rv_kb_x_api: old marker rules -> "after one death the module is tried again" and "an import error is tried again" fail |
| x_api: modules that need the GUI | fixed + tested | kb/gen/x_api.py | Their error record carries `"needs": "window"` | test_rv_kb_x_api ("recorded as needing the window") |
| PIT-P0066 x_commands: progress folder | fixed + tested for `note()`; the full dump is untested with the real GUI (needs the window) | kb/gen/x_commands.py | The folder is made where the line is written, path from `KB_TMP` as in run.sh; the dump is a function | test_rv_kb_x_commands: without the makedirs the test dies with `No such file or directory ... prog.txt`; the dump itself runs against a stand-in GUI module |
| PIT-P0064 build_knowledge `--out` | fixed + tested | kb/gen/build_knowledge.py | One function decides the side files | test_rv_kb_build runs the real build with `--out` (reference step replaced by a recorder): live db, reference, summary and report unchanged; with `REF_OUT` put back the check fails |
| NIT build_knowledge.py:2860: another spelling of the live path treated as scratch | fixed + tested | kb/gen/build_knowledge.py | Paths compared with `os.path.realpath` | test_rv_kb_build: "another spelling ..." and "a link to the live file ..." fail with the string compare |
| MINOR build_knowledge.py:1706: missing tool json is silent | fixed + tested | kb/gen/build_knowledge.py | A WARNING line names the file | test_rv_kb_build: "prints a warning naming the file" fails without it |
| Review :93: kbsql has no direct test | tested | tests/test_rv_kb_kbsql.py | 16 checks on the real database and two stand-in databases | new test |
| MINOR kbsql.py:99-100: every SQLite error read as no hits | fixed + tested | kb/kbsql.py | Only the FTS syntax error is swallowed (all three callers already catch) | test_rv_kb_kbsql: "a missing kb_tri table is reported, got []" with the old code |
| NIT kbsql.py:49: path unquoted in the URI | fixed + tested | kb/kbsql.py | `urllib.parse.quote(DB)` | test_rv_kb_kbsql: a folder named `a#b ?c` fails to open with the old code |
| MINOR tools/kb.py:43-44: hybrid search failure swallowed | fixed + tested | AIBridge/aibridge/tools/kb.py | The reason is printed once to the console; the cards still answer | test_kb "says once why the tool search is off" |
| Review :92: nothing asserts a tool card leads | tested | tests/test_kb.py | Two checks on a query where only the hybrid search finds the tool | test_kb: fail with the lead removed |
| MINOR tools/kb.py:42: the slice is a no-op, k does not cap the answer | not fixed (behaviour kept) | AIBridge/aibridge/tools/kb.py | Only the no-op slice was removed; the answer is still up to 3 tool cards + k cards | see Owner decisions |
| Review: "10 modules crashed" (authors' note) | not a bug as stated | - | No crash: an uncaught Python exception (above). All 10 import and walk cleanly alone (`evidence_kb/alone_walk_*.txt`) | - |
| NIT kbsql.py:89 unused `cols`, dead `"same"` synonym | not fixed | - | Outside the functions edited | - |

Existing tests run after the changes, all pass under the locked freecadcmd: test_kb (14 checks), test_brief (20).
New: test_rv_kb_fetch_wiki (27), test_rv_kb_x_api (20), test_rv_kb_x_commands (8), test_rv_kb_kbsql (16),
test_rv_kb_build (12).

Not run: `gen/x_commands.py` and `gen/build.sh` end to end (GUI), `gen/vrun.sh` (snippet verification).

## Needs another owner
None.

## Owner decisions
1. `kb/knowledge.sqlite` was not replaced. The builder is designed to regenerate it, but today's scratch build also
   picks up tool code other agents are still editing: it adds the tool `spec_show`, which is not in
   `raw/bridge_tools.json` yet (so the row has no argument docs), plus 7 operation and 9 coverage rows from the same
   edits. The only change from this work is the wiki text of 11 commands. When the other fixes are in: run
   `gen/tool_cards.py` (freecadcmd), then `bin/python -I gen/build_knowledge.py`. That live run also rewrites
   `analysis/knowledge_coverage.md`. Until then `gen/build_knowledge.last.json` describes the scratch build, one tool
   ahead of the live database.
2. The 59 commands whose wiki page redirects to a workbench or menu overview get no wiki text. The other choice is
   to give them the overview page's text; that would put the whole workbench description on a single command.
3. `how_to` returns up to 3 tool cards plus k cards (k=6 gives 9) and the 2,400-character budget is shared. The
   review asks for a cap; test_kb needs the k=3 recipe to stay in the answer, so the cap was left for the owner.
4. 9 add-on modules can only be read with the window open. Say if a GUI run should collect them.
5. `raw/snips_all.jsonl` was rewritten by the card build and now holds the new `array_walls_floors` snippet from
   `recipes.py` (changed by someone else). `raw/verify_results.jsonl` still has the result of the old snippet, so
   the card says "pass" for code that was not run. `gen/vrun.sh` was not run here.
6. Old-name files `raw/api/Units.json`, `importIFC.json`, `exportIFC.json` and the two `*.bak-2026-12-06` files
   (154 MB for the reference layer) can be deleted when no longer wanted.
