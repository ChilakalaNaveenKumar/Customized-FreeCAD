# Review: tools_mech_elec_kb (2026-12-06)

Slice: `tools/kicad_backend.py`, `tools/mech_lib.py`, `tools/science.py` (new); diff hunks in `tools/elec_io.py`,
`tools/elec2.py`, `tools/kb.py`, `kb/gen/{build_knowledge,fetch_wiki,recipes,x_api,x_commands}.py`; `kb/kbsql.py` (new);
tests `test_kicad_backend, test_mech_lib, test_science, test_elec2, test_elec_io, test_kb, test_mfg, test_viz_mfg,
test_extra_wb`. Paths below are relative to `aibridge/`. Nothing was run (no FreeCAD, no tests, no KiCad).

## Verdict

**Approve with caveats.**
- No blocker found. External programs are started safely: argument lists (never a shell), timeouts on every call,
  a clear ToolFailed when KiCad / Java / Freerouting / build123d / RDKit are missing, SQL values are bound.
- One MAJOR: the `.unrouted` fix (PIT-P0042) protects the first backup but now overwrites a routed board on a
  re-route with no copy of it.
- Several new behaviours have no test that would fail if reverted (erc's KiCad ERC, footprint_lib's KiCad list,
  how_to's tool lead, kbsql, all three kb/gen collector fixes), and a few small real bugs are listed below.

## Findings

| sev | file:line | what is wrong | evidence | suggested fix |
|---|---|---|---|---|
| MAJOR | AIBridge/aibridge/tools/kicad_backend.py:1052-1053 | Re-routing a board that already has tracks, when an older `.unrouted` exists, makes no backup at all. `_pcbnew("ses", ...)` at :1062 then saves over the board. Anything done to the board since the first route (parts moved in KiCad, hand-drawn tracks) is lost without a copy. Second case: board has tracks and no backup exists, the copy named `.unrouted` holds a routed board, against the tool text at :1494 "the unrouted board is kept as <board>.kicad_pcb.unrouted". | `if not (routed and os.path.exists(backup)):   # a re-route of a routed board keeps the first backup` / `shutil.copy2(pcb_path, backup)` | Keep the first `.unrouted`, and always save the pre-route state too (e.g. `<board>.kicad_pcb.before-route`), return both paths. |
| MINOR | AIBridge/aibridge/tools/kicad_backend.py:1337-1338 | `pin1_dot` returns None when no clear spot exists (its own docstring, :240); here both calls can be None and `tf(*None)` raises TypeError, so `board_3d` fails on that footprint with an unreadable error. `write_kicad` guards the same value (:878 `if infos[r]["pin1"]:`). | `loc = pin1_dot(pads, silk) or pin1_dot(pads)` / `dot = tf(*loc)` | Skip the mark when `loc` is None. |
| MINOR | AIBridge/aibridge/tools/elec2.py:2848 | The hint names an argument that does not exist; `kicad_footprint` takes `fid=` (kicad_backend.py:1416 `def kicad_footprint(fid=None, query=None, limit=20)`). The AI following the hint gets an argument error. | `"summary": "%d KiCad footprints match '%s' (kicad_footprint id=... shows real pads): %s"` | `fid=`. |
| MINOR | AIBridge/aibridge/tools/elec_io.py:329-336 | Every `erc` call now writes a temp KiCad project and starts `kicad-cli` (300 s limit, kicad_backend.py:103) when KiCad is installed. When the sheet cannot be turned into a KiCad schematic (part with no KiCad symbol or footprint) the error text is appended to every erc summary. The comment calls erc "the quick, approximate one"; no time was measured. | `kicad = kicad_backend.erc_schematic(data)` / `except Exception as e:` / `kicad = {"error": str(e)[:200]}` | Make it opt-in (`kicad=1`) or measure and state the cost. |
| MINOR | AIBridge/aibridge/tools/kicad_backend.py:930, 944, 966, 1032, 1047 | Temp folders are never removed: one per ERC, one per DRC, one per erc-tool call (a whole project), two per pcbnew call, one per route. | `out = os.path.join(tempfile.mkdtemp(prefix="erc"), "erc.json")`, `d = tempfile.mkdtemp(prefix="aierc")`, `work = tempfile.mkdtemp(prefix="airoute")` | `tempfile.TemporaryDirectory()` or `shutil.rmtree` in `finally`. |
| MINOR | AIBridge/aibridge/tools/kicad_backend.py:29 | File versions are fixed for KiCad 10 but `kicad_app()` (:33-38) accepts any install. With an older KiCad the user sees "kicad-cli sch erc failed ... is the .kicad_sch valid?" (:933) instead of "needs KiCad 10". Not run; see Could not verify. | `PCB_VERSION, SCH_VERSION = 20260206, 20260101` | Read `kicad-cli version` once and refuse older ones with a clear hint. |
| MINOR | AIBridge/aibridge/tools/kb.py:42 | The slice is a no-op (`lead + hits` is never longer than `k + len(lead)`), so `k` no longer limits the answer: up to 3 tool cards are always added (k=6 gives 9 cards). `render` divides its 2400 budget by the card count (kb/kb.py:131), so the real search hits get less text. | `hits = (lead + hits)[:k + len(lead)]` | Decide the cap (`[:k]` or `k + 1`) and say so in the tool text. |
| MINOR | AIBridge/aibridge/tools/kb.py:43-44 | Any failure of the hybrid search (missing sqlite, import error) is swallowed with no trace; the feature can be silently off. | `except Exception:` / `pass` | Catch the expected errors and log once to the console. |
| MINOR | kb/kbsql.py:99-100 | Every SQLite error (missing table, damaged file, bad MATCH) returns no results silently; `find_tools` then returns [] and the brief gets no tools with no sign why. | `except sqlite3.OperationalError:` / `return []` | Only swallow the FTS syntax error, or log. |
| MINOR | AIBridge/aibridge/tools/science.py:391-392 | Topic matching is by substring, so ordinary words hit the wrong advice: "face" is inside "surface", "organ" inside "organic"/"organise", "body" matches "PartDesign body", "eye" matches "eyelet". | `t = " %s " % str(topic).lower()` / `hits = [msg for words, msg in HANDOFF if any(w in t for w in words)]` | Match whole words (`re.search(r"\b%s\b")`). |
| MINOR | AIBridge/aibridge/tools/mech_lib.py:567-568, 573-574 | A face whose sampling throws is skipped silently. Its walls and overhangs are then not measured but the part can still be reported `printable`. | `except Exception:` / `pass` and `except Exception:` / `continue` | Count skipped faces and put them in the result/issues. |
| MINOR | AIBridge/aibridge/tools/mech_lib.py:481-482 | The repair result is not checked and the worker's own `valid` flag (:288, read at :318) is never used; an invalid solid is placed and cached as if good. | `if not sh.isValid():` / `sh.fix(1e-7, 1e-7, 1e-7)` | Re-check after fix; add a note to the summary when still invalid. |
| MINOR | AIBridge/aibridge/tools/mech_lib.py:516 | `std_part_sizes flange_class=abc` raises a raw ValueError; the same input is guarded in `_req` (:454-457). | `fc = int(float(flange_class or 150))` | Same try/except as `_req`. |
| MINOR | AIBridge/aibridge/tools/science.py:238 | `bond` is not validated (0, negative or text gives a raw OCC/ValueError; the transaction rolls the part back) and `scale` is only checked at :234-236 after the 3D embedding has run. | `part, _n = _build(_doc(), title, "molecule", els, pos, bonds, sc, float(bond), at)` | Validate both at the top with ToolFailed. |
| MINOR | AIBridge/aibridge/tools/science.py:250 with :308-310 | A bad `a=` ("5.64A") is reported as a missing lattice. | `a = float(a) if a is not None else a0` -> `raise ToolFailed("ASE has no reference lattice for %r (%s)" ...` | Parse `a` in `crystal` with its own error. |
| MINOR | kb/gen/x_api.py:27-29 | One interrupted run marks a module as crashed for good (the `.json` it writes makes :26 skip it forever). The authors' report says 10 modules have a `.start` and no `.json` today; the next run records all 10 as crashed without retrying them. | `if os.path.exists(D + mn + ".start"):   # an earlier run died inside this module: record it, then skip it` | Retry once (count in the `.start` file) before recording. |
| MINOR | kb/gen/build_knowledge.py:1706 | With the json missing the build goes on and writes tool rows without docs/required (:1721-1724 fall back to `{}`), also into the live `knowledge.sqlite`; the only sign is a line in the gap list (:1730-1732). | `bt = json.load(open(btp)) if os.path.exists(btp) else {}` | Allow it only with `--out`, or print a clear warning. |
| MINOR | kb/gen/fetch_wiki.py:27 | A network error (`t is None`) is counted as a miss, so "done ok miss" cannot tell missing pages from failed fetches. | `ok += bool(t); miss += (not t)` | Third counter for errors. |
| MINOR | tests/test_viz_mfg.py:232, :254 | Two checks still cannot fail in a useful way: a literal `check(True, ...)`, and "fails with 'builtin' or ok" which passes for any success. | `check(True, "Blender scripts compile (live window included)")`; `check(fails(r, "builtin") or r["ok"], "missing PrusaSlicer explained: %s" % S(r))` | See Authors' claims. |
| NIT | AIBridge/aibridge/tools/kicad_backend.py:1289 | Both branches are the same expression. | `ring = hole.makeOffset2D(0.025).cut(hole) if not q["slot"] else hole.makeOffset2D(0.025).cut(hole)` | Drop the conditional. |
| NIT | AIBridge/aibridge/tools/kicad_backend.py:1057 | Freerouting's exit code is read into `code` and never used (authors disclosed). | `code, log = _run([j, "-Djava.awt.headless=true", "-jar", jar, ...` | Fail on non-zero, or `_code`. |
| NIT | AIBridge/aibridge/tools/kicad_backend.py:1470 | Uses the raw argument, not the parsed boolean from :1466; `parity=no` still prints "schematic parity checked". | `", schematic parity checked" if schf and parity else ""` | Use the parsed value. |
| NIT | AIBridge/aibridge/tools/kicad_backend.py:1458, 1483, 1496 | With no `path` the tools act on the process's current folder; `kicad_route` would rewrite whatever board is there. | `pcb, schf = _files(path or ".")` | Require `path`. |
| NIT | AIBridge/aibridge/tools/kicad_backend.py:1004-1007 | The zip picks up a `-bom.csv` left by an earlier run when this run has no schematic. | `if os.path.exists(os.path.join(out, extra)):` | Only add files this run wrote. |
| NIT | AIBridge/aibridge/tools/mech_lib.py:315-316 | On timeout the `.tmp` BREP is left in the cache folder (it is removed only on the error path, :320-321). | `except subprocess.TimeoutExpired:` / `_fail("building the part took over 5 minutes", ...)` | Remove `tmp` there too. |
| NIT | AIBridge/aibridge/tools/mech_lib.py:383 | Own truth test instead of `units.boolean`; `thread=on` / `thread=y` mean "no thread". | `kw["simple"] = str(thread).lower() not in ("1", "true", "yes")` | `units.boolean(thread, "thread")`. |
| NIT | kb/kbsql.py:89 | `cols` is never used (both callers pass None, :107-108). `"same": "compare"` in SYN (:39) can never apply because "same" is in STOP (:16). | `def _fts(c, table, cols, ws, kinds, n, weights=None):` | Remove. |
| NIT | kb/kbsql.py:49 | The path is put into a URI unquoted; a folder with `?`, `#` or `%` breaks the open. | `sqlite3.connect("file:%s?mode=ro" % DB, uri=True, check_same_thread=False)` | `urllib.parse.quote(DB)`. |
| NIT | kb/gen/build_knowledge.py:2860, :2863 | Plain string compare; `--out` given as another spelling of the live path (relative, `./`) overwrites the live DB yet is treated as a scratch build (no report, side files renamed). | `build_reference(tprops, REF_OUT if out == OUT else ...)` | Compare `os.path.realpath`. |

## What this change affects

- `kicad_backend.route` <- only `kicad_route` (confirmed with cadkg + grep). `_run`, `_pcbnew`, `java`, `freerouting_jar`
  are module-private; the test swaps them by name (test_kicad_backend.py:175), so renaming them breaks the test.
- `kicad_backend.erc_schematic` <- `elec_io.erc` (:332). `erc` is called by tests test_elec_io.py:73, :185 and by the AI
  as a read-only tool; its result gains a `kicad` key and its summary gains a " | KiCad ERC: ..." tail. Nothing in the
  repo parses the erc summary (grep), so no caller breaks; cost and temp files are the effect.
- `kicad_backend.search_footprints` / `kicad_app` <- `elec2.footprint_lib` search (:2841-2843). The no-match path used to
  raise ToolFailed; with KiCad installed it now returns ok with `results: []` and no `more` key. test_elec2.py:205-208
  only uses queries that match the built-in list, so both shapes are not exercised.
- `kicad_write` / `kicad_route` / `kicad_fab` are `mutates=False` (they write files, not the model). Effect, verified in
  replay.py:331: they are not recorded, so a replayed or rolled-over session does not recreate the project files that a
  later recorded `board_3d path=...` needs.
- `elec_io._is_mesh` <- `export_file` only (4 uses, :1215-1216, :1240, :1251). Links to meshes now pass the geometry
  filter for every format, so they also reach `importDXF/importDWG/importSVG.export` (:1225-1231); plain meshes already
  did, so this is the same class of input as before.
- `tools/kb.how_to` -> `brief.kbsql().find_tools` -> `kbsql.find`. `kbsql` is also used by `brief.py:140` (tool choice for
  every chat turn) and `chat.py:142` (`vocab()` warm-up). A kbsql failure is silent in how_to (kb.py:43) and in `_fts`
  (kbsql.py:99); in brief.py it is outside my slice.
- `build_knowledge.build_reference(tprops, out)`: the new argument is used for the temp file and final replace
  (:2541, :2589), so `--out` no longer touches `kb/reference.sqlite`. `input_digest` changes value only when a listed
  file is missing.
- `mech_lib` and `science` are leaf tool modules: nothing imports them except the tool loader and
  playbook.py routing words. `mech_lib` imports `_Kit`, `make_assembly` from `interior.py`; a change there breaks std_part.
- SQL: `kbsql._fts` builds the statement from fixed table names, numeric weights and `%d`; the MATCH text and kinds are
  bound parameters and the words come from `[a-z][a-z0-9_]+` (:80). No injection path found. `tools/kb.py` builds no SQL.
- Shell: no `shell=True` anywhere in the slice; kicad-cli, java, KiCad's python (`-I`) and FreeCAD's python (`-s`, request
  on stdin) all get argument lists; board paths go through `os.path.abspath` first (:902).

## Tests

| change | test | fails if reverted? |
|---|---|---|
| route keeps first `.unrouted` (kicad_backend.py:1050-1053) | test_kicad_backend.py:166-186 | Yes (backup would contain "segment"). pcbnew and Freerouting are stand-ins there, so it tests the backup rule, not the real programs; the real route at :98-101 does not look at the backup. The lost-edits case in the MAJOR finding is not tested. |
| kicad_backend write / check / route / fab / board_3d | test_kicad_backend.py:47-163 | Yes, real end-to-end on one 9-part board, but only when KiCad 10, Java 25 and the Freerouting jar are installed; otherwise :27 FAILs (no SKIP). Missing-program messages are untested. |
| mech_lib std_part, std_part_sizes, print_check | test_mech_lib.py | Yes for the listed kinds (dimensions against the tables, undo, errors, STL/3MF). Not covered: shaft_key, heat-set insert, thread=1, `standard=`, pipe material/schedule, build123d missing, worker timeout. |
| science molecule / crystal / handoff | test_science.py | Yes; bond lengths are compared with an independent RDKit run. Not covered: UFF path, ASE-missing fallback lattices, `a=`, the substring problem in science_handoff (only "heart" is tried, :129). |
| elec_io.erc + KiCad ERC | none | No. test_elec_io.py:73-79, :185 never read `kicad` or the summary tail. `erc_schematic` itself is called once directly (test_kicad_backend.py:69). |
| elec2.footprint_lib `kicad_library` | none | No. test_elec2.py:205-208 pass with the hunk removed. |
| elec_io `_is_mesh` | not in this slice's tests (authors cite test_assets, another slice) | Not checked here; test_assets.py has no export_file call (grep), so the "STL export unchanged" claim rests on a manual run. |
| tools/kb.py how_to lead | test_kb.py | No. All 5 expected ids were returned before the change; nothing asserts a `tool:` card leads. |
| kbsql.py | none in the slice | No direct test. Reached through brief (test_brief, other slice) and silently-optional in how_to. |
| build_knowledge `--out` / missing json / digest | none (manual run reported for `--out`; missing-json path not run, as the authors say) | No. |
| fetch_wiki, x_api, x_commands | none (authors: compile check only) | No. |
| recipes.py `array_walls_floors` | its own `check=` line (run by the KB verify step, not by this slice's tests) | Not verified here. |
| test strictness edits (test_extra_wb.py:42-50, :273-276, :335; test_viz_mfg.py:62-71; test_elec_io.py:219) | - | These are real improvements: a misspelt XWB_ONLY now fails, the hedge check can fail, skips are printed. |

Vacuous or weak checks still in the slice's tests: test_viz_mfg.py:232 (`check(True, ...)`), test_viz_mfg.py:254 (passes for
any success), test_mfg.py:219 and test_elec_io.py:68 (both disclosed by the authors), test_extra_wb.py:276 (message still
says "or says the program is missing" though that branch is now a skip).

End-to-end for the user-visible behaviour (the AI asking for a board, a bearing, a molecule through `claude -p` and the
window): none in this slice; all tests call the tools headless through `server.handle_line`.

## Coding standards

- Swallowed errors without a stated reason: tools/kb.py:43-44, kbsql.py:99-100, mech_lib.py:567-568 and :573-574,
  kicad_backend.py:1174-1175 (`except Exception: pass` around the filled-polygon silk), elec2.py:2844-2845
  (`except Exception: lib = []`), science.py:107-108.
- Prompt text in code: science.py:369-385 `HANDOFF` and the whole `science_handoff` tool are canned advice to the
  model, including an instruction ("Never invent a hill.", :379). This is guidance, not tool usage.
- Hard-coded locations: `~/workarea/ai-cad/library` default at kicad_backend.py:26 and mech_lib.py:19 (same pattern as
  assets.py:17, overridable by AIBRIDGE_LIBRARY); `APPS` at kicad_backend.py:28 is macOS-only; `/tmp` fallback at
  mech_lib.py:702; tests/test_kb.py:4 uses `~/workarea/ai-cad/aibridge/AIBridge` where the other tests use a relative path.
- Unmeasured claims in comments/docs: elec_io.py:330 "ours stays as the quick, approximate one"; mech_lib.py:130
  and tool text are fine (they state inputs). kb/gen/recipes.py:453 "(a 3-storey furnished house went from 1 GB to 4.5 GB)" is a
  number in KB text with no source in this slice.
- Dead code: kicad_backend.py:1289 (identical branches), unused `code` at :931, :948, :1057, unused `cols` in kbsql.py:89,
  unused `r2` at test_kicad_backend.py:179, misnamed `xs` holding y values at kicad_backend.py:1319.
- Comment length: within the 2-line rule everywhere I read. Error shape: ToolFailed with hint is used consistently
  except the raw-exception paths listed in Findings.
- No unrelated refactors found in the diff hunks of this slice.

## Authors' claims that do not hold

- "`check(True, ...)` lines now test something or are SKIP/note lines" (OUR-KG-01 can't-fail row, lists test_viz_mfg.py):
  test_viz_mfg.py:232 is still `check(True, "Blender scripts compile (live window included)")`, and :254 still cannot fail
  on success.
- PIT-P0042 "fixed + tested": the stated case is fixed and tested, but the fix trades it for the unprotected re-route
  in the MAJOR finding; the report does not mention that the board being overwritten is no longer backed up.
- OUR-LIB-03 "export_file treats a link to a mesh as a mesh, so STL/OBJ export is unchanged": no automated test in the
  repo covers it (no `export_file` in tests/test_assets.py); it is a manual measurement.
- The report's suite table says test_timeline_guard fails for missing test args for `kicad_check, kicad_fab,
  kicad_footprint, kicad_route, kicad_write, ...`; tests/test_timeline_guard.py:67-69 has entries for them now. Either the
  table is stale or the file changed after the run; the 59/1 result should be re-run before it is quoted.
- Honest as written (checked): PIT-P0064 (`build_reference` really uses the new path), PIT-P0066 marked untested,
  the Freerouting exit-code note, the hedge text correction.

## Could not verify

- Anything that needs the programs: real kicad-cli/Freerouting behaviour, whether KiCad 10 writes tracks as
  `^\t(segment` (the regex at :1051 and :1065 depends on it; the real-route test at :99 would catch it if it ran),
  what an older KiCad says about version 20260206 files, whether `/usr/bin/java` without a JDK opens a macOS dialog when
  `java()` (:73-82) probes it.
- bd_warehouse facts: screw origin under the head, `simple=` flag, class names and CSV names in `FAMILIES`.
- RDKit/ASE API details (`tuple(conf.GetAtomPosition(i))`, `bulk(..., cubic=True)` fallbacks).
- The authors' pass counts (48, 41, 31 ok ...): I did not run the suite.
- Whether `App::Link` objects that point at Part shapes expose `.Shape` (decides if linked storeys are exported by
  `export_file` at elec_io.py:1215); not part of the hunk.

## Seen outside scope

- The brief asked about gear/sprocket/helical maths and divide-by-cos(helix) in mech_lib.py: there is none in that file
  (it is std parts + print check). The pattern is in tools/edit.py:1548 and :1564 (`/ math.cos(math.radians(hx))`); only a
  helix passed to gear_edit is range-checked (:1511 `abs(hx) >= 60`), a gear that already carries a 90 deg helix divides by ~0.
- kb/gen/fetch_wiki.py:2, x_api.py:4 and :23, x_commands.py:11 hard-code `/Users/chilakalanaveenkumar/...` (not in the hunks).
- kb/gen/fetch_wiki.py:22 caches any page under 80 characters as empty, which drops redirect pages for good (not in the hunk).
- AIBridge/aibridge/brief.py:17 docstring "measured better than pick_tools on the chat eval set" has no number or source.

Reviewer note: I ran `python3 -m py_compile` once on the real `tools/kicad_backend.py` instead of a scratch copy; it
rewrote the git-ignored cache file `tools/__pycache__/kicad_backend.cpython-311.pyc` (16:33). No source file was touched.
