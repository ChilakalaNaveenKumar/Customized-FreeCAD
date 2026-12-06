# Fixes: tools_building (2026-12-06)

Findings: MAJOR 1, 2, 3, 5, 6, 7, 8, 9, 10 of `tools_building.md` (MAJOR 4 is the pipeline agent's).
All runs are headless (`freecadcmd`, the brief's lock command). Nothing was run in the FreeCAD window.
"Failed before" = the final test file run against the original six files (copies in `orig/tools_building/`).

| finding | status | files changed | what changed (one line) | test that failed before and passes now |
|---|---|---|---|---|
| MAJOR 1 peek roll-back holes (doc.undo, UndoMode=0, clearUndos, document properties, extra documents) | fixed + tested | tools/script.py | peek's code now runs on a throw-away copy of the model (saveCopy + hidden open), so none of this can reach the model | tests/test_rv_tools_peek.py: "doc.undo() takes no step off", "switches undo off", "clears the undo history", "document properties stay", "own transactions and an extra document" (5 FAIL before, ok now) |
| MAJOR 2 save/close text regex (bypassable, refuses `img.save(`) | fixed + tested | tools/script.py | regex removed; a save or close in the code hits the copy; a model that was open before and is closed or saved by the code is detected and reported | test_rv_tools_peek.py: "save reached without the text .save(", "doc.save() saves only its copy", "harmless code with .save( runs", "closing through an alias", "another open model closed is reported" (FAIL before, ok now) |
| MAJOR 3 peek clears / pollutes the redo stack of a rewound timeline | fixed + tested | tools/script.py | the model's undo/redo stacks are never touched (the code changes the copy) | test_rv_tools_peek.py: "a peek that changes its copy leaves the redo steps alone", "the timeline still walks forward after that peek" (FAIL before: redo [] and "redo can't reach step 2") |
| MAJOR 5 window_play wait=0 leaves the window rewound; failed goto ignored | fixed + tested (headless, with a stand-in for the window's pipeline object) | tools/window.py | the step range is read when the replay starts, not when the tool is called; a failed goto brings the window back to the latest step, else marks the pipeline stale; a note is logged for wait=0 | tests/test_rv_tools_window_play.py: all 6 checks after the first FAIL before, ok now |
| MAJOR 6 spec: no undo entry, wrong undo_name, never reaches the window / saved file | fixed + tested | tools/spec.py | the spec lives in a hidden document object (`DesignSpec`, property `AIDesignSpec`): transacted, packed and saved like any object; reading is its own read-only tool `spec_show`; a set or clear that would change nothing is refused (no step without an undo entry) | tests/test_rv_tools_spec.py: "one undo entry and one step that names it", "spec_show ... adds no step", "back before the spec ... level still there", "change watch sees spec set", "the window's model has the spec after the step lands", clear/undo checks (FAIL before, ok now) |
| MAJOR 7 `check scope=all` with no spec is silently clean | fixed + tested | tools/spec.py | result has `notes` and the summary says "no spec stored: the model was not compared with one"; `clean` still counts problems only (see Owner decisions) | test_rv_tools_spec.py: "check scope=all says that there is no spec to compare with" |
| MAJOR 8 IFC check counts every App::Link as a problem | fixed + tested | tools/spec.py | links are reported under `notes`, not `problems` | test_rv_tools_spec.py: "a linked element is a note, not a problem" |
| MAJOR 9 a source-set mismatch stores a second full mesh set, then one more per placement | fixed + tested | tools/assets.py, tools/copy.py | stored meshes carry their part number (`AIAssetPart`); only missing parts are made; duplicates made by a copy are merged (`assets.share`), also called at the end of `copy._copy_group` (copy, array, repeat_storey mode=copy) | tests/test_rv_tools_assets.py: "a copied asset shares the stored meshes" (before: 4 stored, was 2), "a missing stored mesh is made again" (before: 5), "the next placement adds no meshes" (before: 7) |
| MAJOR 10 nothing protects the hidden "Asset sources" group; leftovers after the last placement; copy to another document | partly not a bug, rest fixed + tested; one part needs another owner | tools/core.py, tools/assets.py | delete refuses a stored mesh (or the group) that placed assets still show and names them; after a delete, stored meshes nothing shows are removed with their empty group (`assets.sweep`); `assets.share(doc)` files meshes copied into another document | test_rv_tools_assets.py: "deleting one stored mesh is refused while assets show it" (message), "deleting the last placement removes the stored meshes and their group", "undo brings the asset and its meshes back", "the group may go together with everything that shows it", "share() leaves one hidden stored set there" (FAIL before, ok now) |

Notes on single rows:

- MAJOR 10, the "not a bug" part: deleting the group or one stored mesh did **not** remove the placed assets' geometry.
  Run on the original code: `ToolFailed: the change left 4 object(s) broken: Thing part 1 (Link broken!) ... it was
  undone`. The registry's broken-object check already rolled it back; only the message was generic. The delete is
  now refused up front with "X is the stored shape of One, Two; delete One instead".
- MAJOR 9 trigger: on the original code a plain `copy` of a placed asset doubled the stored meshes (2 -> 4), and every
  placement after that added a full set (5, 7, ...). "One source mesh deleted" could not happen through `delete`
  (rolled back, see above), only by hand.
- MINOR fixed on the way (same function): `window_play from_step=two` gave a bare `ValueError`; now ToolFailed + hint.

## peek: the design and why

Three designs were weighed:

1. **Snapshot and compare** (transaction + fingerprint before/after). Can report, cannot restore: a transaction clears
   the redo stack at the first change (FreeCAD has no call to put redo entries back), `UndoMode=0` / `clearUndos` drop
   history together with the open transaction, a save is on disk, the 20-entry undo cap drops old steps as soon as
   the code commits one. So "say what could not be put back" is the best it can do.
2. **Guard the document methods during the call.** `App.Document` is a C type: its methods (`save`, `undo`,
   `clearUndos`) cannot be replaced from Python; only module functions (`App.closeDocument`) could. Half a guard.
3. **Run the code on a throw-away copy** (chosen). The code gets `doc` and `App.ActiveDocument` = a hidden temporary
   copy (`saveCopy` to a temp folder, `openDocument(hidden, temporary)`), which is closed and deleted afterwards.
   Undo, redo, history off, document properties, save, close: all land on the copy, so there is nothing to put back,
   and the model's redo stack is never touched. `saveCopy` does not change the model's file name or label.

What the copy does not cover, and what is done about it:

- Code that names an open model itself (`App.getDocument('House')`, an object from `Gui.Selection`). A document
  observer and a before/after record of every open model's undo mode, undo names, redo names and object names catch
  it. A plain object change is taken back (peek sets the app-level "peek" transaction as a net and aborts it; the
  owner's line that closes the unused app-level transaction is kept inside `_unpeek`), a document property is set
  back, and the result carries a `note`. What cannot be put back (history changed, model closed, model saved, redo
  lost) is an error that names it, never "nothing changed".
- Files the code writes and preferences it sets (`App.ParamGet(...).Set*`) stay. The tool text says so.
- The copy has the same objects, labels and error/touched flags (checked on a 7,646-object model: same Invalid set),
  but no undo history and no 3D view, and its `doc.Name` / `doc.FileName` differ. The tool docs say so.

Cost, measured headless: 2 ms on the small test models; on `houses/Villa_final.FCStd` (7,646 objects, 6.5 MB)
2.7-2.8 s per peek (saveCopy 1.15 s + open 1.5 s + close 0.07 s). The old in-place peek cost no copy.

## Tests run (after the fixes)

New, all `ALL OK`: test_rv_tools_peek, test_rv_tools_window_play, test_rv_tools_spec, test_rv_tools_assets.
Existing, all exit 0: test_timeline_guard (with `spec_show` added to its argument table), test_app_x (peek checks
rewritten for the copy), test_spec_check (`spec` -> `spec_show` for reading), test_assets (real library), test_copy,
test_core, test_storey, test_interior, test_draft2d, test_pipeline, test_play_guard, test_query, test_replay_edit,
test_qa_fixes, test_qa_fixes2.

Not tested: anything in the FreeCAD window (peek's hidden copy inside the GUI process, `ShowInTree=False` on the
spec object, the real `Pipeline` object in window_play, assets through the window pipeline).

## Needs another owner

1. **replay.py, `_Observer.slotFinishSaveDocument`** (runtime/replay owner). It snapshots the timeline as "saved"
   on every save signal, also for `saveCopy` (peek's copy now, and already `pipeline.sync`, `autosave`,
   `save_as copy=1`, the rebuild backup). After such a copy, closing the model without saving and reopening it
   restores a timeline with steps the file does not have. Change: first line `if path != doc.FileName: return`
   (keep the `changed()` call if wanted).
2. **opening.py, `_Opening.slotStartRestoreDocument` / `slotFinishRestoreDocument`**. When peek runs in the window
   process (not in the worker), opening its hidden copy shows the "Opening <name> ..." banner and pumps events.
   Change: return at once when `"aibridge_peek_" in (doc.FileName or "")` (the copy's temp folder prefix).
3. **app_x.py, `copy_to_doc`**. After `got = dst.copyObject(...)` and inside the same transaction add
   `from . import assets; assets.share(dst)`: the stored meshes that come along with a copied asset are then filed in
   that document's hidden "Asset sources" group and merged into one set (function exists and is tested). Without it
   they sit loose in the target document until the next `asset_place` there (which calls `share` itself).
4. **pipeline.py** (pipeline agent): nothing is required for these fixes. The spec now travels as an ordinary object
   (tested with `Watch` -> `pack` -> `load_step` -> `apply_now`). For MAJOR 4: peek no longer runs its code in the
   worker's model at all, so a `Watch` around it would only cover code that names the worker's document directly;
   peek already returns an error for that case.
5. **Prompt / playbook text** (whoever owns `playbooks/`, `prompts/`, chat.py): reading the spec is now `spec_show`;
   `spec` takes `action=set` (default) or `clear`. No file I found uses `spec action=show`; the tool lists there
   may want the new name.
6. **replay.py** (seen by the reviewer, still open): any mutating tool that ends without an undo entry gets a step
   with the previous step's `undo_name`. `spec` no longer does this; the general case is replay's.

## Owner decisions

1. **peek speed.** 2.7-2.8 s per call on the 7,646-object villa, milliseconds on small models. It can be cut by
   keeping the copy between peeks while the model has not changed, but that needs a reliable "model changed" signal
   (object, view and document changes) and I did not build it. Say if you want it.
2. **`spec action=show` is refused** and points to `spec_show`; storing the spec that is already stored, and clearing
   when none is stored, are refused too. Reason: a mutating call that changes nothing is recorded as a step with no
   undo entry. Say if you would rather keep `spec` (no arguments) as the reader.
3. **`check` with no spec**: `clean` is still true when there are no problems; the missing spec is in `notes` and in
   the summary. If a missing spec should make `clean` false, that is a one-line change.
4. **Specs stored today in `doc.Meta["AISpec"]`** (the old place) are not read any more. No migration was added.
5. **The hidden `DesignSpec` object** is an `App::FeaturePython` with no shape. Exporters (IFC, STEP) and counting
   tools were not run against a model that has one.
6. **Broken links left by a hand-deleted stored mesh** are not repaired; the next placement only re-makes the
   missing mesh for new placements.
