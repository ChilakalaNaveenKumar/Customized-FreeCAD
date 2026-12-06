# Review: tools_building (2026-12-06)

Slice: `aibridge/AIBridge/aibridge/tools/` hunks for plan, interior, bim, observe, render, edit, sheetpage, script, core,
finish; new files assets, spec, window, playbook; their tests. Read-only review: nothing was run (no FreeCAD, no
suite). Every finding below was read in the real file; where behaviour depends on FreeCAD internals I checked the
C++ source in `cpp/FreeCAD/src` and say so. Paths are relative to `aibridge/` unless they start with `cpp/`.

## Verdict

**Changes requested.**
- `peek` is registered read-only and says "nothing changed" unconditionally, but its roll-back has verified holes
  (undo/redo inside the code, undo switched off, document properties, regex bypasses), it wipes the redo stack the
  Steps timeline walks, and in the worker it runs with no change watch, so a leak silently splits worker and window.
- Two new tools break the timeline / window contract: `spec` records a step that has no undo transaction (and in
  pipeline mode never reaches the person's model at all); `window_play wait=0` can leave the window rewound behind
  steps that already landed.
- The shared-mesh asset store works on the happy path the test covers, but it has no protection against delete,
  copy or a partly missing source set, and the big behaviour changes in plan/interior/render/finish have no test.

## Findings

| sev | file:line | what is wrong | evidence | suggested fix |
|---|---|---|---|---|
| MAJOR | AIBridge/aibridge/tools/script.py:105 (also :89, :94) | peek's roll-back only handles "code committed extra transactions". Code that calls `doc.undo()` takes a real step off: UndoCount drops below `n_undo`, the loop never runs, peek answers "looked ...; nothing changed". Code that sets `doc.UndoMode = 0` or calls `doc.clearUndos()` wipes history and keeps its changes (abort has nothing to abort). Document-level properties (`doc.Meta`, `doc.Label`), `App.ParamGet(...).Set*`, and files are never transacted. | `while d.UndoCount > n_undo:   # the code committed a transaction of its own`; `res = {"summary": "looked (%d line(s)); nothing changed" ...`; cpp/FreeCAD/src/App/Document.cpp:172-176 (`undo` commits the open transaction then undoes the last committed one), :690-691 (`setUndoMode(0)` -> `clearUndos()`), :722-732 (document properties: no transaction). | Compare a cheap fingerprint before/after (UndoCount, UndoNames, RedoCount, object names, doc.Meta, UndoMode) and fail with what differs; redo when UndoCount went down; only say "nothing changed" when the fingerprint matches. |
| MAJOR | AIBridge/aibridge/tools/script.py:94 | The save/close regex is a text match on `.save(`, `.saveAs(`, `.closeDocument(` only. Not refused: `getattr(doc, "save")()`, `s = doc.save; s()`, `doc.saveCopy(...)`, `doc.restore()` (drops unsaved work), `App.closeAllDocuments()`, `from FreeCAD import closeDocument`, `Gui.SendMsgToActiveView("Save")`, `Gui.runCommand("Std_Save")`, `doc.exportGraphviz`, any exporter. Closing *another* open model through an alias is also not detected afterwards (`_unpeek` only closes new documents). It also refuses harmless code such as `img.save(` or a string containing `.save(`. | `_KEEPS = re.compile(r"\.\s*(save|saveAs|closeDocument)\s*\(")`; `for n in set(FreeCAD.listDocuments()) - docs:` | Treat the regex as a courtesy hint, not the guard: after the run compare `d.FileName` mtime / `listDocuments()` both ways and report; or run peek on a throw-away `saveCopy` of the model in the worker. State the limits in the tool text instead of "nothing it does is kept". |
| MAJOR | AIBridge/aibridge/tools/script.py:80, :105-106 | Any peek whose code changes anything (a temp object, `doc.recompute()` that touches something) clears the redo stack, and transactions the code committed are undone onto the redo stack. The Steps timeline walks redo by name. After a rewind, one peek loses the later steps ("redo can't reach step"), and a `redo` after peek re-applies peek's own changes as if they were a step. Authors mention the second half only as a note. | `d.openTransaction("peek")`; `d.undo()`; cpp/FreeCAD/src/App/Document.cpp:365-367 (`_openTransaction` -> `_clearRedos()`), :188-189 (undo pushes onto redo); replay.py:491-492 `top = doc.RedoNames[0] ...; if not doc.RedoCount or top != s.get("undo_name")`. | Refuse peek while `replay.rewound_at(d)` is set or RedoCount > 0 unless the code is run on a copy; after the undo loop there is no API to drop redo entries, so a copy is the only clean answer. |
| MAJOR | AIBridge/aibridge/tools/script.py:67-69 with pipeline.py:508 | In the worker a `mutates=False` tool runs with no `Watch`, so anything peek fails to put back (rows above) stays in the AI's copy only and is never packed for the window: later steps are computed on a model the person does not have. With FreeCAD's 20-entry undo cap (authors' own note) the "committed transaction" protection is already off after 20 steps, which is the normal state of a session. | `if not registry.TOOLS.get(tool, {}).get("mutates") and tool not in ("undo", "redo", "undo_steps"): return run(req)`; cpp/FreeCAD/src/App/private/DocumentP.h:94 `UndoMaxStackSize {20}`. | In `worker_call`, wrap peek in a `Watch` and, if it is not empty after the roll-back, mark the worker stale (re-copy from the window) and return an error. |
| MAJOR | AIBridge/aibridge/tools/window.py:85-86, :116, :93-102 | `window_play wait=0`: `last` is read when the tool is called, but the replay starts later (`when_idle`, after the steps still landing). Steps that land in between are undone by `goto(first-1)` and never redone (the loop stops at the stale `last`), so the window is left rewound; the next queued step then lands on the rewound model and clears redo. Same end state when a `goto` fails mid-way: the async result `r` is thrown away, `applying` is reset and queued steps continue. The observer does not mark the pipe stale (it ignores undo while `applying`). | `last = st[-1]["n"]`; `p.when_idle(lambda: QtCore.QTimer.singleShot(0, play))`; `for n in range(first, last + 1):`; `if not r.get("ok"): return r`; pipeline.py:1049 `if doc.Name == me.doc and not me.applying:`. | Read `st`/`last` inside `play()`; on any failed goto, `replay.goto(d, <latest>)` and, if that fails too, set `p.stale = True` and post a note. |
| MAJOR | AIBridge/aibridge/tools/spec.py:30-58 (with replay.py:331, :347, :481-486 and pipeline.py:517) | `spec` is a mutating tool whose only effect is `d.Meta` (also `action=show`, the default, changes nothing). Document properties are not transacted, so no undo entry is made, yet a step is recorded with `undo_name` = the previous step's name. Walking the timeline back over it undoes the previous real step (name matches) and then stops or is off by one. In pipeline mode the opposite problem: `Watch.empty()` is true, nothing is packed, and `Meta` is not carried anywhere in pipeline.py, so the spec lives only in the worker's copy: it is not in the file the person saves and it disappears when the worker re-copies the model. | `finish._set_meta(d, KEY, s)`; finish.py:94-97 `d.Meta = m`; replay.py:347 `"undo_name": names[0] if names else None`; replay.py:482 `if top != s.get("undo_name")`; pipeline.py:517 `if w is not None and res.get("ok", True) and not w.empty() ...`; `grep Meta pipeline.py` -> no hit. | Register show as its own read-only tool; store the spec on a hidden document object (transacted, packed, saved) instead of `Meta`, or teach pack/unpack and replay about Meta. |
| MAJOR | AIBridge/aibridge/tools/spec.py:188-189 | `check scope=all` with no spec returns an empty spec list and `clean: True`. Combined with the row above (spec silently lost on a worker re-copy) a model that violates its spec passes the check. | `if sc == "all" and get(d) is None: out["spec"] = []` | Return a visible "no spec stored" pass/note line in `all`, do not count it as clean silently. |
| MAJOR | AIBridge/aibridge/tools/spec.py:157-160 | The IFC check counts every `App::Link` as a problem. Furniture instancing (interior.py:950), `repeat_storey` links (the method the multistorey playbook requires) and every placed person are links, so `check` / `check scope=ifc` can never come back `clean` on a furnished or multi-storey BIM model. Authors list this under "other things found" and left it. | `links = [o for o in d.Objects if o.TypeId == "App::Link"]` ... `probs.append("%d linked element(s): export with export_file ...` | Move it to `passes`/a note, or count only links whose target is a BIM element. |
| MAJOR | AIBridge/aibridge/tools/assets.py:191-193 | Shared sources are found by key and trusted only when the count equals the part count; otherwise a whole new set is added **with the same key** and the old ones stay. From then on the count never matches again, so every later placement of that asset adds another full mesh set (the saving this change was made for is gone, and the file grows without limit). Triggers: one source mesh deleted, or the sources duplicated by `copy`/`repeat_storey mode=copy`/`copy_to_doc` (copy.py:85 `d.copyObject(joint, True, True)` copies dependencies; not run here). | `src = [o for o in d.Objects if o.TypeId == "Mesh::Feature" and getattr(o, "AIAssetSource", "") == key]`; `if len(src) != len(parts) or not src: src = _sources(d, parts, height, key)` | Take sources only from the "Asset sources" group, de-duplicate by (key, part index stored on the mesh), and remove or re-key an incomplete set before making a new one. |
| MAJOR | AIBridge/aibridge/tools/assets.py:166-167, :183 with core.py:223-224, :244-246 | Nothing protects the hidden "Asset sources" group or its meshes: `delete refs="Asset sources"` (a plain group with no AIKind, so its contents go too) or deleting one "… mesh N" removes the geometry of every placed person/model; the links stay as empty objects. Deleting the last placement leaves its meshes behind for good (several sizes pile up). Authors disclose both and shipped it as is; no test. | `grp = finish.group(d, "Asset sources")`; core.py:223 `groups = [o for o in objs if o.TypeId in GROUPS and "AIKind" not in o.PropertiesList]`; core.py:230 only checks `getattr(x, "Base", None) is o` users. | In `delete`: refuse a source that still has link users (InList) and sweep sources with no users after an asset is deleted. |
| MINOR | AIBridge/aibridge/tools/bim.py:890-891 | After `lift_edit` has deleted and rebuilt the lift, the code reads `objs[0].Label` of an object that was just removed (works only because the open transaction keeps it alive), and it re-resolves the remaining objects by label, which picks the first match when labels repeat. | `sums.append(move.__wrapped__([o.Label for o in rest], by)["summary"])`; `return {"id": objs[0].Label, ...` | Capture labels before the edit; pass the objects themselves (`registry.obj` accepts objects). |
| MINOR | AIBridge/aibridge/tools/render.py:433-437, :170 | A placed mesh asset whose `AIAssetFile` is missing (library moved, other computer) vanishes from renders with no word: `_assets` skips it, and its window meshes are never exported (a Mesh has no Shape). Headless (`vo is None`) hidden assets are still rendered because only the ViewObject is asked. | `if not path or not os.path.exists(path): continue`; `if vo is not None and not vo.Visibility: continue` | Return the skipped assets in the render result; use `o.Visibility` when there is no ViewObject (as `_mesh_objects` does at :182). |
| MINOR | AIBridge/aibridge/tools/render.py:448 with tests/test_assets.py:67 | `"figure"` is written and asserted by a test but nothing reads it (`place_assets` decides by "has no material"). The test checks a value with no consumer. | `"figure": getattr(o, "AIKind", "") == "person"})`; `check(a[man.Label]["figure"] is True ..., "people get the figure finish")` | Use it in `place_assets` or drop both. |
| MINOR | AIBridge/aibridge/tools/render.py:1651-1652 | New `cam` argument of `blender_live`: bad JSON raises a bare `ValueError`, and the dict is used unchecked. No DOCS entry, no test. | `cam = json.loads(cam) if isinstance(cam, str) else cam` | Validate keys, raise ToolFailed. |
| MINOR | AIBridge/aibridge/tools/plan.py:184, :190 | Label fitting treats every `AIKind` App::Part as an obstacle: rugs (cover the floor), ceiling fans/lights (ZMin within 2500 of the floor in a 2.4 m room) push the room name into a corner or make it drop its size line. Mesh assets (people, Poly Haven) are *not* obstacles (`Part.getShape` of mesh links has no valid box), so `asset_place`'s `_relabel` call does nothing for them. Not run; read from the code. | `if "AIPlanFurniture" not in o.PropertiesList and not (o.TypeId == "App::Part" and "AIKind" in o.PropertiesList):`; `if not bb.isValid() or abs(bb.ZMin - z) > 2500:` | Skip `AIKind == "rug"` and pieces whose base is above ~1.5 m; use the link meshes' boxes for assets. |
| MINOR | AIBridge/aibridge/tools/plan.py:235-241 | The size line is removed from the label when no clear spot is found and is never put back (furniture moved or deleted later); recursion is guarded by an attribute on the function. | `t.Text = [lines[0], lines[2]]`; `fit_label._short = True` | Keep the full lines on the room object and rebuild the text each fit; pass a parameter instead of a function attribute. |
| MINOR | AIBridge/aibridge/tools/finish.py:194-199, :235-236 | Once `paint` has set `AIPaint` there is no way back: every later palette/room-finish refresh skips that wall (per-room side colours included) and nothing reports it. No test. | `if getattr(w, "AIPaint", None): ... continue` | Clear `AIPaint` when `finish`/`palette` is asked for that object explicitly, or add `paint color=none`. |
| MINOR | AIBridge/aibridge/tools/spec.py:82-88, :141 | Units: `min_width: 3` means 3 m, `min_width: "3"` means 3 mm (`units.length` default unit) -> 0.003 m; `float(ma)` on `"7.5 m2"` raises a bare ValueError. `unit_m=False` branch is never used. | `if isinstance(v, (int, float)): return float(v)`; `return units.length(v) / 1000.0 if unit_m else float(v)` | `units.length(v, "m")`; ToolFailed on a bad area. |
| MINOR | AIBridge/aibridge/tools/spec.py:77-79, :130-134 | "Width" is the smaller side of the bounding box: a rotated or L-shaped room passes a width it does not have. Rooms are matched by name only; the spec's `storey` field is ignored. | `return min(max(xs) - min(xs), max(ys) - min(ys)) / 1000.0` | Use the largest inscribed width or say "bounding box" in the result; key by (storey, name). |
| MINOR | AIBridge/aibridge/tools/spec.py:201-211, :220-224 | `deliver` calls an item present on loose evidence: any `.zip`/`.csv`/`.ifc`/`.stl` in the model's folder (for a model saved in Documents, anyone's file), any object with "schedule" or "bom" in its label, any page at all. It can answer "all deliverables present" for nothing delivered. | `return any(f.lower().endswith(exts) for f in os.listdir(folder))` | Check files the export tools recorded for this model. |
| MINOR | AIBridge/aibridge/tools/playbook.py:51-56 | `playbook name=codes/../../x` reads any `.json` path on disk (no containment). Low risk (the AI has `python`), but it is a read tool. | `c = n.split("/", 1)[-1].removesuffix(".json")`; `p = os.path.join(ROOT, "codes", c + ".json")` | `if c not in codes(): raise ToolFailed`. |
| MINOR | AIBridge/aibridge/tools/playbook.py:109-111 | Router: on a tie with something already built it picks `residential` whatever the tied domains are (mechanical = electronics = 1 -> residential). `fab` in the pcb cue matches "fabric". No test of any non-trivial case that I could see being exercised beyond the three in test_spec_check. | `d = best[0][0] if best[0][1] != best[1][1] else "residential"` | Return None on a tie that does not include residential. |
| MINOR | AIBridge/aibridge/tools/edit.py:1523-1526 | On a pulley the bore check is skipped entirely (`m_` is None), so a bore larger than the pulley is accepted up to the generic validity check. | `if m_ and z_ and b >= m_ * (z_ - 2.5):` | Check against the pulley's own outer diameter. |
| MINOR | AIBridge/aibridge/tools/assets.py:160 | A flat proxy mesh (ZLength 0) with `height=` divides by zero (bare ZeroDivisionError). | `f = (units.length(height) / 1000.0 / bb.ZLength) if height is not None else 1.0` | ToolFailed when `bb.ZLength < 1e-9`. |
| MINOR | AIBridge/aibridge/tools/assets.py:316-317 | Summary height is always metres ("%.2f m tall") while positions use `units.fmt_len`; a feet model gets mixed units. | `asm.Label, r["id"], units.fmt_len(p.x), units.fmt_len(p.y), where, tall, fs,` | `units.fmt_len(tall * 1000)`. |
| MINOR | AIBridge/aibridge/tools/script.py:108-109 | An exception inside `_unpeek` (undo or closeDocument failing) is raised from the `finally` and hides the script's own error. The "closed the model" branch has no test. | `for n in set(FreeCAD.listDocuments()) - docs: FreeCAD.closeDocument(n)` | Collect clean-up failures into `kept`. |
| NIT | AIBridge/aibridge/tools/render.py:605 | Reuses `k` (the scale argument of `_write_obj`) as the colour list. Harmless today (scale is used earlier) but a trap. | `k = [lin(x) for x in c[:3]]` | Rename. |
| NIT | AIBridge/aibridge/tools/render.py:440-445 | Several statements per line in normal Python (`t = FreeCAD.Matrix(); t.move(...)`), unlike the rest of the file outside the Blender script text. | as quoted | One per line. |
| NIT | AIBridge/aibridge/tools/script.py:24-30 vs :46-54 | `python` keeps its own copy of the code `_source` now holds. | both blocks read code/file the same way | Call `_source` from `python`. |
| NIT | AIBridge/aibridge/tools/assets.py:17 | Default library path is a personal layout (`~/workarea/ai-cad/library`); env override exists. Same for tests/test_app_x.py:235 (`/tmp/never.FCStd`). | `LIB = os.path.expanduser(os.environ.get("AIBRIDGE_LIBRARY", "~/workarea/ai-cad/library"))` | Derive from the repo root like playbook.py does. |

## What this change affects

- `peek` (script.py): callers are the AI through `fcad`, and the worker path pipeline.py:508 (read-only tools run
  un-watched). It touches the same undo/redo stacks `replay._goto` walks (replay.py:474-496) and the `undo`/`redo`
  tools (core.py:178-190). `python` was refactored onto `_exec`/`_result`; behaviour is unchanged as far as I can read.
- assets.py `_meshes`/`_sources`: every reader that expected a Shape or a Mesh::Feature child now meets an
  `App::Link` to a hidden mesh: render `_mesh_objects` (skips them, the glb is loaded instead), `elec_io.export_file`
  (changed to follow the link; other reviewer's slice), `spec._ifc` (counts them), `plan._obstacles` (cannot see
  them), `core.delete`, `copy._copy_group`, `app_x.copy_to_doc`, `storey` copy mode, and the pipeline pack/unpack
  (links to a mesh in a hidden group; authors say "not checked in the window").
- `bim._uncut` / `observe._subvol` now call `getSubVolume(obj, host=...)`; the live ArchWindow.py:719 has that
  parameter (`def getSubVolume(self, obj, plac=None, host=None)`). Callers: `bim.move`, `observe._check_openings`,
  `observe._check_lifts`, tests/test_lift_doors.py.
- `bim.move` now imports `edit` and routes lift parts to `lift_edit`; every generic move pays two scans of all
  objects per moved object (`edit._lift_of` parses `AIArgs` of each object with `AIMade`).
- `observe.analyze`: the "openings" check now also runs `_check_lifts`; door-sill and overlap rules changed for all
  walls, not only lift shafts (sill measured from the storey level below; openings one above the other no longer
  count as overlapping).
- `interior.furniture` and `assets.asset_place` now recompute and move room labels after every placement
  (`plan.fit_labels_at`), and `plan_room` restyles the room face and may shorten the label: every sheet/plan that
  shows room labels changes.
- `interior._clashes`/`_clear_wall` use a clipped wall piece; results should be the same volume, cost differs.
- render: OBJ `Kd` colours and render-material colours are now converted to linear, mesh tolerance is finer
  (`dia/600`, cap 10), links are exported, library assets are instanced from their glb, `blender_live` takes `cam`
  (set by pipeline.py:484-495). Affects `render`, `walkthrough`, `blender_live`, `panorama`, test_perf timings.
- `finish.paint` adds an `AIPaint` property that `finish.refresh` (run by the registry after every view tool,
  registry.py:98-102) obeys.
- `sheetpage.sheet_to_page`: page labels can now be "<title> page 2"; `core.delete` (finds pages by `AISheet`),
  `elec_io` :1169 and `draft2` :1903/:3030 use `AISheet` or the returned label, so they still work.
- `core.save(copy=True)` now also copies the timeline folder (`replay.copy_to` removes an existing
  `<name>.aireplay` at the target without archiving it, unlike `relocate`).
- window.py tools run in the window through `_pipe_gui` (pipeline.py:496-507) and drive `replay.goto` and
  `PIPE.run_one` directly.

## Tests

| change | test | fails if the change is reverted? |
|---|---|---|
| peek undoes own commits, closes new docs | tests/test_app_x.py:227-234 | Yes for that one case (short undo stack only). |
| peek refuses save | tests/test_app_x.py:235-236 | Yes, for the literal `doc.saveAs(` only. |
| peek leaves the timeline alone | tests/test_timeline_guard.py:69 | No real test: the code is `print(len(doc.Objects))`, which changes nothing. |
| peek "closed the model" error path; undo-cap; redo stack; `doc.undo()` in code | none | Untested. |
| shared meshes / links (assets) | tests/test_assets.py:79-88 | Yes (same LinkedObject, mesh count). Needs the downloaded library; no SKIP when it is missing. |
| bad proxy OBJ refused | tests/test_assets.py:91-98 | Yes; calls the private `_meshes` directly, not the tool. |
| asset delete / copy / save-reopen / export / undo then place again | none (authors measured save size by hand) | Untested. test_assets.py:100 `n = len(d.Objects)` is unused. |
| `render._assets` matrix | tests/test_assets.py:61-66 | Yes (feet position). `figure` assertion at :67 tests an unused value. |
| lift: move routes to lift_edit, checker hint, getSubVolume host | tests/test_lift_doors.py:58-72 | Yes for move and the hint. Line 69 only needs the word "lift_edit" anywhere in the JSON. |
| door sill from storey level; stacked openings not "overlap" | none directly (test_lift_doors never asserts analyze is free of overlap/sill findings) | Untested. |
| `bim.move` null-shape guard (bim.py:923), `edit._valid` container skip (edit.py:523) | none found | Untested. |
| gear_edit on pulleys | tests/test_edit.py:197-203 | Yes. |
| sheet page per sheet | tests/test_sheet_page.py:71-82 | Yes. |
| test_core goto check made strict | tests/test_core.py:56 | It is the test; now can fail. |
| spec / check / deliver / playbook | tests/test_spec_check.py | Yes for the basics. Nothing on the timeline step, pipeline persistence, links, units, `clean` with a spec lost. |
| window_status / window_wait / window_play | only the guard entry tests/test_timeline_guard.py:60-61 (no pipeline, `wait=1`) | The async path, the stale `last`, and a failed goto are untested. |
| plan `fit_label`, `_text_box`, `_obstacles`, `_room_look` (121 new lines) | none (test_plan.py diff is the harness line only) | Untested. |
| interior `_relabel`, `_near_piece`, plan-symbol look | none (test_interior.py diff is the harness line only) | Untested; existing clash tests would catch a wrong volume only. |
| finish `AIPaint` | none | Untested. |
| core save copy -> timeline copy | none | Untested. |
| render: link export (`_LinkLook`), linear colours, tolerance, normal/rough maps, `cam` | maps: test_assets.py:73-75; rest none | Mostly untested. |

End-to-end: no test drives any of this through the worker + window pipeline; all tests call `server.handle_line`
in one headless process. The user-visible behaviours (labels moving off furniture, people shared in the window,
window_play) have no window test; the authors say so for assets.

## Coding standards

- Swallowed errors with no reason given: finish.py:197-198 (`except Exception: pass` around the painted colour),
  plan.py `_room_look` (`except Exception: pass`), plan.py `_obstacles` (`except Exception: continue`).
  `interior._relabel` and `core.save` log theirs, which is fine.
- Unmeasured or untraceable numbers in comments: interior.py `_near_piece` docstring ("milliseconds instead of
  ~80 ms each"; the clip itself is one boolean against the whole wall), render.py:139 ("finer: curves stay round",
  no cost noted for the doubled mesh density), window.py:53 hard-codes "more than 3" which is `FAST_FORWARD` in
  pipeline.py:16.
- Routing rules in code: playbook.py:65-90 holds keyword tables (English, Portuguese, Indian terms) and
  `push()` adds playbook text to messages. The playbook text is in files, but which one is pushed is decided by
  tables in code. Flagging against "no prompt text or guardrails seeded in code beyond tool usage" for the owner to
  judge.
- Dead/duplicate: `spec._num(unit_m=False)` branch unused; `python` duplicates `_source`; `"figure"` flag unused;
  `kept = []` before the `try` in peek is always overwritten; `has = lambda` in playbook.py:102.
- Style: semicolon-joined statements in render.py:440-445; function attribute used as a flag (plan.py:237).
- Error shape: bare exceptions reach the caller from spec.py:141 (`float(ma)`), assets.py:116 (`int(limit)`),
  window.py:86 (`int(from_step)`), render.py:1652 (`json.loads(cam)`); the registry turns them into
  `{"ok": False, "error": "ValueError: ..."}` with no hint.
- Mixed change: the python/peek refactor, the lift routing, label fitting and render colour work all sit in one
  uncommitted diff with test-harness edits; no unrelated refactor inside a single fix that I could point to.
- Comments are within two lines per block in the files read.

## Authors' claims that do not hold

- "peek ... nothing it does is kept" (tool text, script.py:67-68) and report row PIT-P0051 "fixed + tested
  (partly)": the listed limits (plain `open()`, undo cap, redo stack) leave out `doc.undo()`/`doc.redo()` in the
  code, undo switched off, document properties, preferences, regex bypasses, and the worker running it un-watched.
  "A model closed anyway is reported as an error instead of crashing" has no test.
- Report: "test_timeline_guard: 13 read-only tools have no test arguments ... left as it is (not edited to pass)".
  The file on disk now has arguments for all 13 (tests/test_timeline_guard.py:66-70), so the report no longer
  describes the code, and there is no recorded run of the new version. The peek entry there cannot fail.
- Report row OUR-LIB-03 "fixed + tested headless": the test covers two placements in one document. Delete, copy,
  a partly missing source set and the window pipeline are not covered; two of these the authors list themselves
  under "other things found" and shipped.
- "export_file treats a link to a mesh as a mesh, so STL/OBJ export is unchanged": the same report says five
  people export on top of each other at the origin. Unchanged, yes; correct, no.
- spec.py module text "stored on the model": in pipeline mode it is stored on the worker's copy only (see finding).

## Could not verify

- Anything at run time: no FreeCAD was started. In particular the file-size numbers (675 KB -> 691 KB for five
  people), the test counts in the report, and whether the current test_timeline_guard passes.
- `copyObject(..., True, True)` duplicating the source meshes (read from copy.py and FreeCAD semantics, not run).
- How App::Links to hidden meshes travel through pipeline pack/unpack into the window (other slice; authors did
  not check either).
- Whether Blender's OBJ importer treats `Kd` as linear in the installed version (render.py:605 comment).
- Whether an undo-less document makes bim.py:891 raise on the removed object (it holds in the tests because the
  registry transaction keeps the object).
- `Part.getShape` on an App::Part of mesh links returning an invalid box (basis of the "assets are not label
  obstacles" finding).

## Seen outside scope

- pipeline.py: document `Meta` (palette, spec) is never carried from worker to window.
- replay.py:347/481: any mutating tool that ends with no undo entry gets a step with the previous step's
  `undo_name`; the walk does not use the recorded `undo_before`/`undo_count` to notice.
- replay.py:387 `copy_to` removes an existing `.aireplay` at the target without archiving it.
- elec_io export_file: placed assets export at the origin (authors' own note).
- tests/test_bim.py:5 still inserts a hard-coded `~/workarea/ai-cad/aibridge/AIBridge` path.
- core.py: `save_doc`, `new_doc`, `open_doc`, `undo`, `redo`, `replay_goto`, `step_edit`, `step_delete`, and
  plan.py `show`/`hide` are `mutates=False` yet change the model or its file (not in this diff).
