# Review: freecad_cpp (0006-phase0-cpp-fixes-UNBUILT.patch)

Reviewer read every hunk of the patch against the real headers and call sites in `cpp/FreeCAD/src`.
Nothing was compiled or run (brief forbids a build). All paths below are relative to `cpp/FreeCAD/`.

## Verdict

**Approve with caveats.**
- I found no hunk that will not compile and no hunk that is wrong; every fix addresses the line its report row names.
- The caveats: zero tests were added (no change has a test that fails on revert), the code is still unbuilt, and two
  changes alter runtime behaviour in ways that only a build can confirm (AutoTransaction deferred close, off-screen
  renderer cache context).
- The patch file is an exact image of the edited tree, and the saved originals are exactly git HEAD (v1.1.4).

### Patch vs tree (mechanical checks, all 44 files, not a sample)
- `diff -u cpp_orig/<f> cpp/FreeCAD/<f>` for all 44 files, concatenated, is byte-identical to the patch body (1,097 lines).
- Every `cpp_orig` file is byte-identical to `git show HEAD:<f>` (HEAD = `4fd3bf320d Build: Update to v1.1.4`).
- `git status` in `cpp/FreeCAD` shows exactly these 44 modified files under `src/` (plus untracked `3rdParty/coin`, `3rdParty/pivy`); `tests/` is untouched.
- 23 files are CRLF; none has mixed line endings after the edit. `{}` and `()` balance is unchanged in every file.

## Compile verdict per hunk

"Confident" = every name, type, member, signature and include was checked in the real header/source.
"Probably" = same, but the hunk leans on overload resolution or a third-party type I could only read, not compile.

| # | file (hunk) | verdict | what was checked |
|---|---|---|---|
| 1 | `src/App/AutoTransaction.cpp:204` | compiles (confident) | `static int _TransactionClosed;` declared at :37 |
| 2 | `src/App/ExtensionPython.h:103` | compiles (confident) | `Py::Tuple args(1)`; same form as the NOARG macro at :96; only user is `GroupExtension.h:179` |
| 3 | `src/App/GeoFeatureGroupExtension.cpp:127` | compiles (confident) | `group` is `GeoFeatureGroupExtension*`, set is `unordered_set<GeoFeatureGroupExtension*>` |
| 4 | `src/App/MappedName.h:70-72` | compiles (confident) | `ELEMENT_MAP_PREFIX_SIZE` is `constexpr size_t = 1` (`ElementNamingUtils.h:45`); `size` is `int` |
| 5 | `src/Base/FileInfo.cpp:294-296, 433-435` | compiles (confident) | `<system_error>` included at :33; `fs::exists(path, ec)` / `fs::is_symlink(path, ec)` are std overloads |
| 6 | `src/Base/PersistencePyImp.cpp` (5 hunks) | compiles (confident) | plain C-API calls on `buf` / `ba` already in scope |
| 7 | `src/Base/QuantityPyImp.cpp:132, 147` | compiles (confident) | `ParserError` and `UnitsMismatchError` both derive from `Base::Exception` (`Exception.h:443, 471`); `what()` is const |
| 8 | `src/Base/UnitPyImp.cpp:79` | compiles (confident) | same |
| 9 | `src/Base/UnitsApiPy.cpp:90` | compiles (confident) | same |
| 10 | `src/Gui/ActiveObjectList.cpp:145` | compiles (confident) | `unsigned long \|= int literal` |
| 11 | `src/Gui/BitmapFactory.cpp:711` | compiles (confident) | `QIcon::addPixmap(pixmap, Mode, State)` |
| 12 | `src/Gui/CommandDoc.cpp:2167-2170` | compiles (confident) | the four `QAction*` members are `{nullptr}`-initialised at :2186-2189 |
| 13 | `src/Gui/DAGView/DAGModel.cpp:127` | compiles (confident) | `void onRenameSlot();` is a declared slot (`DAGModel.h:81`); zero-arg slot on `triggered(bool)` is valid |
| 14 | `src/Gui/Navigation/GestureNavigationStyle.cpp:1143-1146` | compiles (confident) | reorder of two existing statements |
| 15 | `src/Gui/Navigation/NavigationStyle.cpp:47, 2080-2083` | compiles (confident) | `Base::Sequencer()` (`Sequencer.h:389`) and `bool isRunning() const` (`Sequencer.h:149`) exist |
| 16 | `src/Gui/Selection/Selection.cpp` (4 hunks) | compiles (confident) | `Document.h`, `MDIView.h` included (:47, :50); the two `auto guiDoc` at :887 and :895 are in different scopes |
| 17 | `src/Gui/Selection/SelectionFilter.cpp:92-93` | probably compiles | `cond ? Py::Object : Py::None()` relies on derived-to-base conversion in `?:`; the same pattern already compiles at `App/DocumentObjectPyImp.cpp:925` and `Gui/ViewProviderFeaturePython.cpp:1181` |
| 18 | `src/Gui/Selection/SoFCUnifiedSelection.cpp` (4 hunks) | compiles (confident) | `getViewProvider(nullptr)` is a map lookup (`Application.cpp:1628`); later uses of `vp` are all guarded |
| 19 | `src/Gui/SoFCOffscreenRenderer.cpp:676-678` | compiles (confident) | `framebuffer` is a raw `QOpenGLFramebufferObject*` member (`.h:157`), no other user after this line |
| 20 | `src/Gui/TaskElementColors.cpp:290` | compiles (confident) | `const char* + size_t` |
| 21 | `src/Gui/Tree.cpp:1171-1182` | compiles (confident) | `Base::Exception&` is already caught this way at :1341, :2070 |
| 22 | `src/Gui/View3DInventor.cpp:596-606` | compiles (confident) | plain loop; `Base::RuntimeError` already used two lines above |
| 23 | `src/Mod/Assembly/Gui/ViewProviderAssemblyPyImp.cpp:170` | compiles (confident) | |
| 24 | `src/Mod/Import/App/dxf/ImpExpDxf.cpp:1551` | compiles (confident) | `m_Layer` is `Layer*` (`dxf.h:808`), usable in a const method |
| 25 | `src/Mod/Measure/App/MeasureBase.cpp` (5 hunks) | compiles (confident) | `App/DocumentObjectPy.h` included (:28); `getPyObject()` returns a new reference (:52-59), `Py::asObject` takes ownership |
| 26 | `src/Mod/Mesh/App/Core/IO/ReaderOBJ.cpp` (rewrite) | compiles (confident) | `<sstream>` added; `LoadPolygon` uses only `meshPoints`, `StartNewSegment`, `AddFace`; removed functions have no other callers |
| 27 | `src/Mod/Part/App/AppPart.cpp:276` | compiles (confident) | |
| 28 | `src/Mod/Part/App/BSplineCurvePyImp.cpp:1244` | compiles (confident) | `&interpolate` is `PyObject**`, as `O!` needs |
| 29 | `src/Mod/Part/App/Geom2d/BSplineCurve2dPyImp.cpp:1148` | compiles (confident) | same |
| 30 | `src/Mod/Part/App/ChFi2d/ChFi2d_ChamferAPIPyImp.cpp:72` | compiles (confident) | string literal only |
| 31 | `src/Mod/PartDesign/Gui/Command.cpp:1350, 1412, 1681, 1765` | compiles (confident) | `pcActiveBody` is only read inside the four lambdas (`->getOrigin()`), so a by-value (const) capture is fine |
| 32 | `src/Mod/Sketcher/Gui/Command.h` + `Command.cpp` (5 guards) | compiles (confident) | default member initialisers on raw pointers; constructors do not list these members |
| 33 | `src/Mod/Spreadsheet/App/SheetPyImp.cpp` (3 hunks) | compiles (confident) | `std::set::insert(first, last)`; `PySet_Pop` returns a new reference |
| 34 | `src/Mod/TechDraw/App/DrawPage.cpp:428-441` | compiles (confident) | `Views.getValues()` yields `DocumentObject*`; `doc->getObject(const char*)` |
| 35 | `src/Mod/TechDraw/App/DrawPagePyImp.cpp` (2 hunks) | compiles (confident) | `v->getPyObject()` is virtual on `App::DocumentObject`; leaves 5 now-unused includes (harmless) |
| 36 | `src/Mod/TechDraw/App/DrawView.h:108` + `DrawView.cpp:726-730` | probably compiles | new `(const char*, std::string)` overload: all 7 call sites pass `getNameInDocument()` + a literal, which picks the new overload unambiguously (exact match on arg 1, equal on arg 2); the body calls the `std::string` overload explicitly, so no recursion; `ViewProviderDrawingView.cpp:351` is a different class's method |
| 37 | `src/Mod/TechDraw/App/PropertyCenterLineList.cpp:156-160` | compiles (confident) | `continue` in the `for`; `readEndElement` skips to the closing tag (`Base/Reader.cpp:302-327`) |
| 38 | `src/Mod/TechDraw/App/PropertyCosmeticEdgeList.cpp:160-164` | compiles (confident) | same |
| 39 | `src/Mod/TechDraw/Gui/CommandDecorate.cpp:175` | compiles (confident) | |
| 40 | `src/Mod/TechDraw/Gui/MDIViewPage.cpp:499-501` | compiles (confident) | `separator` is `std::string` |
| 41 | `src/Mod/TechDraw/Gui/TaskCustomizeFormat.cpp` (helper + slot) | compiles (confident) | `<cstring>` added; `QByteArray::operator[]` const returns `char`; anonymous namespace is at file scope; `dimRawValue` is `double` (`.h:83`) |
| 42 | `src/Mod/TechDraw/Gui/TaskHatch.cpp:133, 228-229` | compiles (confident) | |

Result: 40 confident, 2 probably, **0 will not compile**.

## Findings

| severity | file:line | what is wrong | evidence | suggested fix |
|---|---|---|---|---|
| MAJOR (process, not code) | whole patch | No test was added for any of the 35 code changes, and nothing has been compiled. "Fixed" in the report means "edited and read". | `git status --short tests` in `cpp/FreeCAD` is empty | Build `FreeCADApp` first (two widely included headers are touched), then add at least the cheap gtests listed under Tests |
| MINOR | `src/Mod/Mesh/App/Core/IO/ReaderOBJ.cpp:223` | Any non-numeric token on an `f` line now throws `std::invalid_argument` and aborts the whole import. The old code silently skipped `f` lines whose token count it did not know (e.g. 6 tokens: `f 1 2 3 # note`). The old code also threw in sibling cases (5 tokens), so this is a widening, not a new class of failure. | `int index = std::stoi(corner);` with no guard; old `MatchFace` only accepted 4/7/10 tokens | Stop at the first token that does not start with a digit or `-` (treat the rest as comment), or wrap in try and skip the line |
| MINOR | `src/Gui/SoFCOffscreenRenderer.cpp:676-678` | The FBO is now rebuilt on every render, and `makeFrameBuffer` takes a new Coin cache-context id each time (`cache_context = SoGLCacheContextElement::getUniqueCacheContext();` at :606). Before, a same-size render reused the id. Coin keeps per-context caches for ids that never come back. For many captures in one session (AIBridge takes screenshots) this may grow memory. Not measured. | :606 and the new `delete framebuffer; framebuffer = nullptr;` | When built, take about 200 captures and watch memory; if it grows, call `SoContextHandler::destructingContext(cache_context)` before deleting |
| MINOR | `src/App/AutoTransaction.cpp:204` then :276-279 | The deferred close runs `closeActiveTransaction(abort)` with no id, so it closes whatever transaction is active when the last locker is released, not the id the caller asked to close. In practice new transactions are refused while locked (:154), so it is normally the same one. | `GetApplication().closeActiveTransaction(abort);` | Acceptable; store the id together with the flag if undo tests show a mismatch |
| MINOR | `src/Mod/TechDraw/Gui/TaskCustomizeFormat.cpp:183` | Width/precision digits are unbounded, so `%.999999999f` passes the safety check and is handed to `asprintf` (very large allocation or long stall while typing). | `std::strchr("-+ #0123456789.", fmt[i])` loop has no length limit | Reject when the spec is longer than about 8 characters |
| NIT | `src/Mod/TechDraw/App/DrawPagePyImp.cpp:27-36` | Five includes are no longer used after the hunk (`DrawViewPart.h`, `DrawProjGroup.h`, `DrawProjGroupItem.h`, `DrawProjGroupItemPy.h`, `DrawViewAnnotationPy.h`, `DrawViewPartPy.h`). | only `DrawViewPy::Type` is still referenced (:53, :68) | Drop them |
| NIT | `src/Mod/Mesh/App/Core/IO/ReaderOBJ.cpp:138, 152` | Accepting `v x y z w` and `v x y z r g b a` is extra scope inside the face-parser row (stated in the report, so not hidden). | `tokens.size() == 4 \|\| tokens.size() == 5` | None needed |

No BLOCKER. No reference-count, null-check, iterator or const error found in any hunk.

### Correctness notes per fix (verified in the real code)
- **PersistencePyImp**: every exit of `restoreContent` after a successful `PyObject_GetBuffer` now releases (non-contiguous :142, catch :154, success :159). `dumpContent` releases before `Py_DECREF(ba)` on both failure paths. Correct.
- **Quantity/Unit**: `Quantity(double, string)` itself only swallows `ParserError` (`Quantity.cpp:108`), so `UnitsMismatchError` did escape a `tp_init` with no handler. The widened catch covers it.
- **buildFromPoles (2D and 3D)**: the old code passed `interpolate` (the value `Py_False`) as the output address, so a 4th argument made `PyArg_ParseTuple` write a pointer into the `False` singleton. The fix is right; the periodic+interpolate branch that becomes reachable has consistent knot/multiplicity counts (`mult = degree`, `len = n - degree + 2`, sum of multiplicities = n).
- **MappedName**: both in-tree callers of `(ptr, size)` strip the prefix first (`ComplexGeoData.cpp:268-277, 408-415`), so behaviour for them is unchanged; the fix only affects a prefixed pointer with an explicit size.
- **ExtensionPython**: `Py::Tuple args;` is an empty tuple, `setItem(0, …)` on it was out of range. Fixed correctly.
- **GeoFeatureGroupExtension**: `history.insert(this)` always inserted the starting group, so a cycle that does not pass through it recursed forever. Fixed correctly.
- **ActiveObjectList**: `cnt &= 0x8000000` zeroed the count for linked parents, so they won. `|=` gives the intended penalty.
- **DAGModel**: `renameAcceptedSlot` asserts `proxy` and dereferences it; the action is only offered from the context menu with exactly one selection (:1063-1065), where `onRenameSlot`'s preconditions hold.
- **GestureNavigationStyle**: copy is taken before `pop()`, forwarding uses the copy. Correct.
- **Selection / SoFCUnifiedSelection / SelectionFilter**: all added guards are on pointers that can really be null (no active GUI document while closing; `getDocument(name)` after a document is gone).
- **TaskElementColors**: the three sibling sites (:321, :477, :511) all use `+ editSub.size()`; :290 was the only `-`.
- **Tree**: only `getDependentDocuments()` call in `Tree.cpp`; the menu still gets the remaining actions after the exception.
- **View3DInventor**: depth counter is correct; an unbalanced `}` only makes the counter negative (more permissive, never a false reject).
- **MeasureBase**: `Py::Object(ptr)` on a new reference leaked one reference per call; `Py::asObject` owns it. `PyObject_TypeCheck` before the `static_cast` is correct. Taking the GIL before `getProxyObject()` is correct.
- **ReaderOBJ**: lines are trimmed before `Load` (:321), so the `line[0] == 'f'` test is safe; `stoi("12/3/4")` yields 12; quad split and negative indices match the old code; polygons with 5+ corners become a fan.
- **PartDesign lambdas**: by-value capture of the pointer is correct; the reference pointed at a local of a function that has returned by the time a deferred worker runs.
- **Sketcher actions**: each guard tests the first widget assigned in `createWidget`; `RenderingOrderAction::languageChange` goes through the guarded `updateWidget`.
- **SheetPy::setStyle**: `PySet_Pop` returns a new reference, both paths now release it; "add" no longer accumulates into the shared `style` set across cells.
- **DrawPage::unsetupObject**: names are copied first and each is re-looked-up, so a removal that cascades cannot leave a dangling pointer in the loop.
- **DrawPagePyImp**: `DrawViewPart`, `DrawProjGroupItem`, `DrawView` all override `getPyObject`, so the real subclass wrapper comes back and identity matches `doc.getObject`.
- **PropertyCenterLineList / CosmeticEdgeList**: `Type::createInstance()` returns `nullptr` for an unknown type (`Base/Type.cpp:83-87`); skip keeps the XML reader in step.
- **CommandDecorate**: `QMessageBox::question` never returns `NoButton`, so "No" used to replace the hatch. Fixed.
- **MDIViewPage**, **ImpExpDxf**, **AppPart**, **ViewProviderAssemblyPyImp**, **BitmapFactory**, **CommandDoc**, **FileInfo**, **ChFi2d**: one-line fixes, each correct as written.
- **TaskHatch**: `m_vp` is not initialised by the create-mode constructor (:50-54), but the new `m_hatch && m_vp` test only reads it when `m_hatch` is set, and `createHatch` assigns both. Safe.

## What this change affects

- `src/App/MappedName.h`, `src/App/ExtensionPython.h`: included widely; a compile error there stops the whole build (none found). `EXTENSION_PROXY_ONEARG` has one user: `GroupExtension.h:179` (`allowObject` for Python group extensions), which now really receives its argument.
- `AutoTransaction.cpp`: users of `TransactionLocker` are `App/Document.cpp:3274` (`_removeObject`) and `Gui/CommandDoc.cpp:1454` (`StdCmdDelete`). A `commitTransaction`/`abortTransaction` issued while an object is being removed (TechDraw `unsetupObject` runs Python `removeObject` re-entrantly; add-on `onDelete` handlers) is now carried out when the outermost lock is released. An abort issued there now rolls back the whole Delete. Before, the lock counter was overwritten: a commit was dropped and an abort left the counter non-zero for the rest of the session (all later transactions refused). This is the one hunk to run undo/redo tests on.
- `NavigationStyle::openPopupMenu`: virtual, no overrides; called by all 13 navigation styles. The 3D-view context menu is suppressed whenever any `SequencerLauncher` is alive.
- `Quantity`/`Unit`/`parseQuantity`: Python callers that passed bad unit text now get `ValueError` instead of a process abort; no caller can depend on the old behaviour.
- `buildFromPoles(..., interpolate=True)`: result changes for periodic curves (multiplicity = degree at the ends). Scripts that passed the 4th argument previously corrupted `False`, so no working script depends on the old result.
- `DrawPage.getViews()/getAllViews()`: return type of elements changes for annotation views (now `DrawViewPy`, as the report says) and for Python-feature views (now their feature-python wrapper).
- `ReaderOBJ`: polygons with 5 or more corners are now imported (they were dropped or misread); facet counts of such files change.
- `SoQtOffscreenRenderer::renderFromBase`: FBO rebuilt per call (see finding).
- `FileInfo::exists()/isSymlink()`: every caller now gets `false` instead of an exception on OS errors (over-long name, permission denied on a parent). `isFile()`, `isDir()`, `isReadable()` still use the throwing `fs::exists` (`FileInfo.cpp:302, 412, 423`).

## Tests

No test file was added or changed. For every change the answer to "is there a test that fails if the change is reverted?" is **no**.

| change | existing test near it | fails if reverted? |
|---|---|---|
| MappedName prefix + size | `tests/src/App/MappedName.cpp` has "prefix" (:51) and "size" (:38) cases, but never both together | no |
| ReaderOBJ | `tests/src/Mod/Mesh/App/Importer.cpp:44` `TestOBJ` loads `data/tests/mesh.obj`, which has only `f a/b c/d e/f` triangles | no (passes before and after; it does guard against a regression of the triangle path) |
| everything else (33 changes) | none found | no |

Cheap tests worth adding once there is a build: `MappedName(";TEST", 5)` gives "TEST"; an OBJ stream with a quad, a hexagon, `v//vn` corners and negative indices; `Quantity("1 metre")` and `Units.parseQuantity("1 m 5 s")` raise `ValueError`; `Part.BSplineCurve().buildFromPoles(pts, True, 3, True)` leaves `False is False`; `Sheet.setStyle("A1:B1", "bold", "add")` with A1 pre-set to italic leaves B1 without italic; `restoreContent` on a non-contiguous buffer.

The authors' only executed checks were a pre-fix crash reproduction (unit strings) and a standalone compile of the OBJ polygon logic; neither is kept as a test in the tree. No end-to-end test exists for any user-visible behaviour here.

## Coding standards

- Comments: every added comment is one line; none restates the code. OK.
- No dead code, debug output or commented-out code added. The removed OBJ functions were fully removed.
- No bare catch added. `Tree.cpp:1179` catches `Base::Exception&` and reports it. Widened catches in the unit code convert to `ValueError` with the message (`UnitsApiPy.cpp:90` keeps the existing generic text, dropping the specific reason; pre-existing style).
- No unrelated refactors, except the small scope additions noted as NITs (extra vertex forms in OBJ; unused includes left behind).
- Names follow each file. No user paths, no prompt text.
- Comment claims: `NavigationStyle.cpp:2080` ("clicks delivered by a running progress loop (recompute on load)") and `View3DInventor.cpp:596` ("would overflow Coin's recursive parser") state causes that were read from issue threads, not measured here.

## Authors' claims that do not hold

None found that is false. The report is candid: every row says "not compiled or run", partial fixes are labelled partial, and the status counts in its table (28 fixed, 7 partly, 2 + 2 + 1 + 50 other) match the rows. Its claim that applying the patch to the backups reproduces the tree byte for byte is true.

Wording to keep in mind when reading it:
- "fixed, unbuilt" is used for 28 rows; none is tested, so read it as "edited, reads correct".
- PIT-P1319 "compiled and run standalone … 10 face lines": that snippet is not in the tree, so it cannot be re-checked.
- GH-30179, GH-34079, GH-34693, GH-31313: the fix is sound for the mechanism described, but that the mechanism is the cause of the reported crash is taken from the issue thread, not reproduced.

## Could not verify

- That the tree compiles. This review is a read-through against headers; template/overload behaviour in hunks 17 and 36 is argued from the standard and from identical patterns elsewhere in the tree, not from a compiler.
- Runtime effect of the AutoTransaction change on undo/redo (needs the undo tests on a build).
- Whether per-render cache-context ids cause measurable memory growth in the off-screen renderer.
- Whether `Sequencer().isRunning()` can stay true in normal idle use (a leaked launcher would disable the 3D context menu).
- Whether `QString::asprintf` in Qt 6.8 handles `%a`/`%A` (allowed by the new check); if not, Qt prints the spec literally, which is harmless.
- The pre-fix crash reproduction for OUR-BIM-04 (not re-run: starting FreeCAD is forbidden for this review).

## Seen outside scope

- `src/Base/PersistencePyImp.cpp:99-103`: `PyByteArray_FromStringAndSize` and `PyObject_GetBuffer` results are not checked.
- `src/Mod/Measure/App/MeasureBase.cpp:95`: `Py::Sequence retTuple(ret)` throws uncaught if the proxy returns a non-sequence.
- `src/Mod/TechDraw/Gui/TaskHatch.cpp:233-250`: `updateHatch()` dereferences `m_vp` right after `createHatch()` logged "hatch has no ViewProvider".
- `src/Base/FileInfo.cpp:302, 412, 423`: `isReadable/isFile/isDir` still use the throwing `fs::exists`.
- `src/Gui/View3DInventor.cpp:611-612`: `SoNode* Cam;` is uninitialised if `SoDB::read` fails.
- `src/Mod/TechDraw/App/PropertyCenterLineList.cpp:155`: `static_cast` of whatever type the file names, with no `isDerivedFrom` check.
- `src/Base/Quantity.cpp:108`: `Quantity(double, "garbage")` silently becomes 0 with no unit.
