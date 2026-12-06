# Phase 0 results: freecad_cpp

Area: FreeCAD C++ sources under `cpp/FreeCAD/src` (83 selected phase-0 rows of layer `FreeCAD-C++`, plus 12 verified bugs named in the task; 5 of those 12 are also rows, the other 7 are listed as NAMED).

**Nothing here was compiled or run.** There is no C++ build, so every code change is "fixed, unbuilt": checked by reading the code only. Two things were actually run: the unit-typo crash was reproduced on the current FreeCAD-dev binary (before the fix), and the new OBJ face parser was compiled and exercised as a standalone snippet.

- Patch (backup vs edited, `-p1` from the FreeCAD root): `Customized-FreeCAD/freecad-patches/0006-phase0-cpp-fixes-UNBUILT.patch` (44 files; applying it to the backups reproduces the edited tree byte for byte).
- Originals of every edited file: `analysis/issue_plan_2026-12-06/phase0_results/cpp_orig/`.
- 23 of the 44 files use CRLF line endings in this tree; they were kept, so apply with `patch -p1 --binary`.
- Build notes: `analysis/issue_plan_2026-12-06/CPP_BUILD_SETUP.md`.

## Counts

| status | all entries (90) | of the 83 rows |
|---|---|---|
| fixed, unbuilt | 28 | 22 |
| partly fixed, unbuilt | 7 | 7 |
| already fixed in our 1.1.4 base | 2 | 2 |
| not in our 1.1.4 base | 2 | 2 |
| not-a-bug | 1 | 1 |
| not-fixed | 50 | 49 |

## Table

| id | status | files changed | what changed (one line) | how verified |
|---|---|---|---|---|
| OUR-KG-12 | fixed, unbuilt | src/Base/PersistencePyImp.cpp | restoreContent now calls PyBuffer_Release on success, on the non-contiguous path and on the exception path; dumpContent releases the buffer and drops the bytearray on read failure | not compiled or run (no build); read-through of every return path |
| OUR-KG-10 | fixed, unbuilt | src/App/GeoFeatureGroupExtension.cpp; src/App/MappedName.h; src/App/ExtensionPython.h | cycle guard inserts `group` (not `this`); MappedName(const char*, size) subtracts the stripped prefix from size; EXTENSION_PROXY_ONEARG builds a 1-item tuple before setItem(0) | not compiled or run (no build) |
| OUR-KG-11 | not-fixed | - | Left alone (security design). Proposal below (P-1): stop trusting "already in sys.modules" for modules outside FreeCAD/add-on folders | not compiled or run (no build) |
| OUR-STAB-07 | fixed, unbuilt | src/Gui/CommandDoc.cpp | StdCmdExpression::isActive returns early when the four menu actions have not been created yet | not compiled or run (no build) |
| OUR-BIM-04 | fixed, unbuilt | src/Base/QuantityPyImp.cpp; src/Base/UnitPyImp.cpp; src/Base/UnitsApiPy.cpp | Quantity(str), Quantity(float,str), Unit(str) and Units.parseQuantity catch Base::Exception (not only ParserError) and raise ValueError | Bug reproduced on the current binary before the fix: freecadcmd exits 139 on Quantity("1 metre"), Quantity("1 m 5 s"), parseQuantity("1 metre"); the escaping exception is UnitsMismatchError. Fix itself not compiled or run (no build) |
| NAMED AutoTransaction.cpp:204 | fixed, unbuilt | src/App/AutoTransaction.cpp | pending close/abort is stored in _TransactionClosed instead of overwriting the lock counter _TransactionLock | not compiled or run (no build). Behaviour change: a transaction closed while a TransactionLocker is active is now really closed when the locker is released (before, it was silently dropped and an abort left the counter stuck) |
| NAMED ViewProviderAssemblyPyImp.cpp:170 | fixed, unbuilt | src/Mod/Assembly/Gui/ViewProviderAssemblyPyImp.cpp | isolateComponents returns None with Py_INCREF (was Py_DECREF) | not compiled or run (no build) |
| NAMED TaskElementColors.cpp:290 | fixed, unbuilt | src/Gui/TaskElementColors.cpp | element name is msg.pSubName + editSub.size() (was minus: read before the buffer) | not compiled or run (no build) |
| NAMED DAGModel.cpp:127 | fixed, unbuilt | src/Gui/DAGView/DAGModel.cpp | Rename action starts the rename (onRenameSlot) instead of calling renameAcceptedSlot with no editor | not compiled or run (no build) |
| NAMED ActiveObjectList.cpp:145 | fixed, unbuilt | src/Gui/ActiveObjectList.cpp | linked parents get the penalty bit with \|= (was &=, which zeroed the count and preferred them) | not compiled or run (no build) |
| NAMED AppPart.cpp:276 | fixed, unbuilt | src/Mod/Part/App/AppPart.cpp | Py_INCREF on PartExceptionOCCDimensionError (was the construction error again) | not compiled or run (no build) |
| NAMED ImportOCAFGui.cpp:106-115 | not-fixed | - | Left alone. The stub only drops per-instance override colours (SHUO); ordinary STEP face colours go through applyFaceColors, which works. Calling vp->setElementColors(colors) alone would reset OverrideMaterial set just before by applyLinkColor. Proposal P-2 | not compiled or run (no build) |
| PIT-P0482 | fixed, unbuilt | src/Mod/Part/App/ChFi2d/ChFi2d_ChamferAPIPyImp.cpp | error text no longer offers ChamferAPI() and has the missing line break. The .pyi doc mismatch (perform/result signatures) is not a C++ file and was not touched | not compiled or run (no build) |
| PIT-P0732 | fixed, unbuilt | src/Mod/TechDraw/Gui/MDIViewPage.cpp | defaultFileName returns "<doc>_<page>" when the page has no template instead of dereferencing null | not compiled or run (no build) |
| PIT-P0238 | partly fixed, unbuilt | src/Gui/SoFCOffscreenRenderer.cpp | the FBO is deleted while its (per-call) GL context is still current, so it is never reused with a dead context. The second half of the row (transparent output erasing model pixels equal to the background colour) is not changed | not compiled or run (no build) |
| PIT-P0616 | fixed, unbuilt | src/Mod/PartDesign/Gui/Command.cpp | Revolution/Groove/AdditiveHelix/SubtractiveHelix workers capture pcActiveBody by value (4 places) | not compiled or run (no build) |
| PIT-P0706 | fixed, unbuilt | src/Mod/TechDraw/App/DrawPagePyImp.cpp | getViews/getAllViews return each view's own wrapper (getPyObject). Note: DrawViewAnnotation has no getPyObject override, so it now comes back as its DrawView wrapper (same object doc.getObject returns; DrawViewAnnotationPy has no extra methods) | not compiled or run (no build) |
| PIT-P0757 | fixed, unbuilt | src/Mod/TechDraw/Gui/CommandDecorate.cpp | "Replace hatch?" aborts unless the answer is Yes | not compiled or run (no build) |
| PIT-P0775 | partly fixed, unbuilt | src/Mod/TechDraw/Gui/TaskHatch.cpp | create mode saves the hatch state right after creating it, so Cancel no longer writes uninitialised values; restore also checks m_vp. Cancel still keeps the new hatch (removing it is proposal P-3) | not compiled or run (no build) |
| PIT-P1236 | not-a-bug | - | Left alone: the dead mirror branch in OnReadArc is not what handles extrusion; the generic OCS transform built from EntityNormalVector is (dxf.cpp:2056-2085, used at ImpExpDxf.cpp:1359 and :1645). Feeding 210 to the old branch too would mirror twice. Read from code only; a DXF with a (0,0,-1) arc would confirm | not compiled or run (no build) |
| PIT-P1240 | not-fixed | - | export design (weights, Bezier, ellipse normal). Proposal P-4 | not compiled or run (no build) |
| PIT-P1241 | partly fixed, unbuilt | src/Mod/Import/App/dxf/ImpExpDxf.cpp | MoveToLayer no longer dereferences a null m_Layer. Other items (SetDefaults not resetting m_Layer, unknown DWGCODEPAGE aborts import, duplicate layer leak, Draft layer never DECREF'd, silent catch in ReadBlockContents) are proposal P-5 | not compiled or run (no build) |
| PIT-P1319 | fixed, unbuilt | src/Mod/Mesh/App/Core/IO/ReaderOBJ.cpp | faces are parsed corner by corner from the raw line: triangles and quads as before, polygons with more than 4 corners as a fan (also fixes "f 1 2 3 4 5 6" being read as a textured triangle); "v x y z w" and "v x y z r g b a" lines are accepted | the new LoadPolygon logic was compiled and run standalone with clang++ (10 face lines: v, v/vt, v//vn, v/vt/vn, quad, hexagon, negative indices, tab); the FreeCAD file itself not compiled or run (no build) |
| PIT-P1320 | not-fixed | - | segment/material bookkeeping design. Proposal P-6 | not compiled or run (no build) |
| PIT-P0178 | not-fixed | - | lock-timeout behaviour is a design choice. Proposal P-7 | not compiled or run (no build) |
| PIT-P0485 | fixed, unbuilt | src/Mod/Part/App/Geom2d/BSplineCurve2dPyImp.cpp; src/Mod/Part/App/BSplineCurvePyImp.cpp | buildFromPoles passes &interpolate (2D and 3D). Behaviour change: the interpolate flag is now honoured | not compiled or run (no build) |
| PIT-P0774 | fixed, unbuilt | src/Mod/TechDraw/Gui/TaskCustomizeFormat.cpp | preview only runs asprintf when the text has at most one conversion and it is a floating-point one (no %s, %n, *, length modifiers); otherwise the raw text is shown | not compiled or run (no build) |
| PIT-P0145 | partly fixed, unbuilt | src/Gui/BitmapFactory.cpp | mergePixmap adds the second overlay with QIcon::On. "Missing icons are not cached and re-warn" is not changed | not compiled or run (no build) |
| PIT-P0274 | fixed, unbuilt | src/Gui/Selection/Selection.cpp; src/Gui/Selection/SoFCUnifiedSelection.cpp; src/Gui/Selection/SelectionFilter.cpp | null checks: active GUI document / active view before the override cursor (4 places), document lookup before getObject (3 places), null view provider in the preselect else-branch, null doc/object passed to a Python gate | not compiled or run (no build) |
| PIT-P0728 | partly fixed, unbuilt | src/Mod/TechDraw/App/PropertyCenterLineList.cpp; src/Mod/TechDraw/App/PropertyCosmeticEdgeList.cpp | Restore skips an entry whose type name cannot be created instead of dereferencing null. Shared raw pointers in Copy()/setValues are proposal P-8 | not compiled or run (no build) |
| PIT-P1271 | fixed, unbuilt | src/Mod/Measure/App/MeasureBase.cpp | getProxyObject checks the cast; getResultString takes the GIL before touching the proxy; getSubject skips non-DocumentObject items; the three feature wrappers passed to the proxy are owned (Py::asObject) instead of leaked | not compiled or run (no build) |
| PIT-P1458 | fixed, unbuilt | src/Mod/Spreadsheet/App/SheetPyImp.cpp | setStyle "add" merges per cell instead of into the shared set; popped set items are DECREF'd | not compiled or run (no build) |
| PIT-P1462 | fixed, unbuilt | (fixed by PIT-P1458, no change in Spreadsheet/Gui/Command.cpp) | Bold/Italic/Underline call setStyle(range, x, "add"), which no longer leaks styles across the range | not compiled or run (no build) |
| PIT-P0242 | not-fixed | - | start-up dialog behaviour is a design choice; the std::stoi of BuildVersionMajor/Minor always gets digits in our build. Proposal P-9 | not compiled or run (no build) |
| PIT-P0680 | not-fixed | - | security design. Proposal P-10 | not compiled or run (no build) |
| PIT-P0069 | not-fixed | - | by design in FreeCAD (undo is enabled by Gui::Document); aibridge registry.doc() already sets UndoMode. Changing the App default is an owner decision | not compiled or run (no build) |
| PIT-P1443 | not-fixed | - | security design / owner decision. Proposal P-11 | not compiled or run (no build) |
| OUR-BIM-10 | partly fixed, unbuilt | src/Mod/TechDraw/App/DrawPage.cpp | #33799: DrawPage::unsetupObject collects the view names first and re-looks each one up, so removing a view that removes others no longer walks a changing vector / freed objects. The "{}" format cause is not in 1.1.4 (still %s). #33798: the unchecked template call the issue names came with PR #30862 and is not in 1.1.4's PagePrinter.cpp; the missing frame/title block on a never-opened page was not investigated further | not compiled or run (no build) |
| OUR-BIM-05 | not-fixed | - | DXF export content loss needs export design work (Draft/TechDraw exporters, mostly Python); no single faulty C++ line | not compiled or run (no build) |
| OUR-STAB-05 | not-fixed | - | C++ side: NotificationArea::showInNotificationArea holds mutexNotification (NotificationArea.cpp:1143) while building the popup; a Qt warning raised there re-enters pushNotification (:1052) on the same thread and locks again. Proposal P-12; the InitGui.py mitigation stays | not compiled or run (no build) |
| OUR-STAB-06 | not-fixed | - | Qt 6.8.3 QMacAccessibilityElement crash; no FreeCAD line to fix. Reporter on #34140 could not reproduce on Qt 6.11.3: this is a "which Qt do we build against" decision | not compiled or run (no build) |
| OUR-UP-03 | already fixed in our 1.1.4 base | - | #19274 is closed; reporter confirms 1.1.1 no longer leaks. No fixing commit was identified, so nothing was ported | not compiled or run (no build); not measured |
| GH-34693 | fixed, unbuilt | src/Mod/Sketcher/Gui/Command.h; src/Mod/Sketcher/Gui/Command.cpp | Grid/Snap/RenderingOrder widget actions: widget pointers start as nullptr and languageChange()/updateWidget() return when the widget was never created (the reported crash is languageChange on uninitialised pointers when another module loads a translation) | not compiled or run (no build). A widget deleted by Qt later would still leave stale pointers (QPointer would cover that) |
| GH-34537 | fixed, unbuilt | src/Gui/Tree.cpp | document context menu catches the exception getDependentDocuments() throws for cyclic cross-document dependencies | not compiled or run (no build) |
| GH-31987 | fixed, unbuilt | src/Base/FileInfo.cpp | FileInfo::exists() and isSymlink() use the non-throwing std::filesystem calls, so `freecadcmd -c "<long code>"` is no longer killed by "File name too long" | not compiled or run (no build) |
| GH-30179 | fixed, unbuilt | src/Gui/Navigation/NavigationStyle.cpp | openPopupMenu does nothing while the progress sequencer is running (clicks delivered by its processEvents loop) | not compiled or run (no build). Behaviour change: right-click context menu is ignored during blocking operations |
| GH-31313 | fixed, unbuilt | src/Gui/Navigation/GestureNavigationStyle.cpp | EventQueue::forwardAll pops the event before forwarding it, so a re-entrant call cannot pop an empty queue | not compiled or run (no build) |
| GH-34079 | fixed, unbuilt | src/Gui/View3DInventor.cpp | setCamera refuses camera text nested deeper than 16 braces before handing it to Coin's parser (the exception is already caught on document restore) | not compiled or run (no build) |
| GH-33900 | partly fixed, unbuilt | src/Mod/TechDraw/App/DrawView.h; src/Mod/TechDraw/App/DrawView.cpp | showProgressMessage has a const char* overload that tolerates the null name of a view being removed (7 call sites built std::string from null). The background-task lifetime itself is not changed: port AstoCAD 207c09cc897a / wwmayer 33411f4fe391 | not compiled or run (no build) |
| GH-27448 | already fixed in our 1.1.4 base | - | Attacher.cpp:1729-1733 already checks projector.NbPoints() before LowerDistanceParameter() | code read |
| GH-16905 | not-fixed | - | systemic (any exception crossing Qt on macOS). The example site QuickMeasure::processSelection already catches everything (QuickMeasure.cpp:83-103). Several fixes here are instances of it (BIM-04, GH-34537, GH-31987) | not compiled or run (no build) |
| GH-32406 | not in our 1.1.4 base | - | reporter: 1.1.3 does not crash, 26.3 does; upstream fix is AstoCAD b5f59daf87de (Hole first thread size). Not checked further | not compiled or run (no build) |
| GH-22695 | not in our 1.1.4 base | - | Linux X11/EGL start-up crash inside Coin >4.0.3; our macOS bundle ships coin3d 4.0.3 | not compiled or run (no build) |
| GH-32084 | not-fixed | - | PreferencePagePython dtor (WidgetFactory.cpp:305-309). The issue's ordering theory does not match its own stack (children are still alive when page is released); reorder is not obviously correct, reporter cannot reproduce on Qt 6.11. Left alone | not compiled or run (no build) |
| GH-31793 | not-fixed | - | TaskView::removeDialog delete vs deleteLater: a maintainer disputes the diagnosis in the thread. Left alone | not compiled or run (no build) |
| GH-33749 | not-fixed | - | crash inside QStyleSheetStyle::repolish with a sketch open (Qt 6.11); no FreeCAD line identified | not compiled or run (no build) |
| GH-16924 | not-fixed | - | same family as GH-33749 (theme change while a sketch is open); no FreeCAD line identified | not compiled or run (no build) |
| GH-32085 | not-fixed | - | heap corruption with the Qt stylesheet on macOS; crash site varies; no FreeCAD line identified | not compiled or run (no build) |
| GH-18353 | not-fixed | - | dock panel sizes not persisted for non-overlay panels: needs save/restore design | not compiled or run (no build) |
| GH-14525 | not-fixed | - | toolbar arrangement persistence: design | not compiled or run (no build) |
| GH-33356 | not-fixed | - | upstream fix to port: AstoCAD 718ee7413b50 (refresh selected properties when returning to the document) | not compiled or run (no build) |
| GH-30006 | not-fixed | - | stale DrawViewPart pointer when adding a dimension; faulty line not identified from the thread | not compiled or run (no build) |
| GH-27722 | not-fixed | - | grouped commands in a task watcher with a floating task panel; upstream only worked around it (#27373); faulty line not identified | not compiled or run (no build) |
| GH-28291 | not-fixed | - | segfault inside OCCT fillet/chamfer; on Linux a signal handler turns it into an exception, macOS has none: design | not compiled or run (no build) |
| GH-34698 | not-fixed | - | many recomputes from the Macro dialog: paint re-entrancy; design | not compiled or run (no build) |
| GH-33704 | not-fixed | - | no stack in the report; 26.3 RC | not compiled or run (no build) |
| GH-32877 | not-fixed | - | openDocument(hidden=True): no stack; reported on 26.3dev; not investigated in code | not compiled or run (no build) |
| GH-34763 | not-fixed | - | export of a mirrored body copy; reported on 26.3/27.1; no stack | not compiled or run (no build) |
| GH-30113 | not-fixed | - | 1.2dev; upstream PR still draft | not compiled or run (no build) |
| GH-13152 | not-fixed | - | crash on Redo, no reproduction or stack | not compiled or run (no build) |
| GH-14471 | not-fixed | - | QuantitySpinBox value reverting; faulty line not identified | not compiled or run (no build) |
| GH-26144 | not-fixed | - | freeze after sleep/wake; no FreeCAD line identified | not compiled or run (no build) |
| GH-27443 | not-fixed | - | SVG import freeze; no stack | not compiled or run (no build) |
| GH-25757 | not-fixed | - | request for freeze diagnostics, not a located bug | not compiled or run (no build) |
| GH-27778 | not-fixed | - | PrintAll on a Windows printer driver | not compiled or run (no build) |
| GH-21218 | not-fixed | - | recovery offers every linked file: design | not compiled or run (no build) |
| GH-31356 | not-fixed | - | crash on start with recovery; no location | not compiled or run (no build) |
| GH-30967 | not-fixed | - | recovery stall; reporter says newer versions are fine | not compiled or run (no build) |
| GH-31646 | not-fixed | - | save vs recovery data loss; no location | not compiled or run (no build) |
| GH-24467 | not-fixed | - | corrupted file after crash; no location | not compiled or run (no build) |
| GH-24488 | not-fixed | - | theme editor changes not saved (AppImage path); no location | not compiled or run (no build) |
| GH-19783 | not-fixed | - | view not returned after link dialog: small feature, not a located bug | not compiled or run (no build) |
| GH-31240 | not-fixed | - | context menu actions hidden after Freeze/Suppress; no reliable reproduction | not compiled or run (no build) |
| GH-30835 | not-fixed | - | crash on long operations; logs only | not compiled or run (no build) |
| GH-22482 | not-fixed | - | TechDraw dimension references after sketch edit (toponaming): design | not compiled or run (no build) |
| GH-33876 | not-fixed | - | Preferences freeze with Italian locale; no stack | not compiled or run (no build) |
| GH-34546 | not-fixed | - | same Qt 6.8.3 accessibility crash as OUR-STAB-06 | not compiled or run (no build) |
| GH-34140 | not-fixed | - | same Qt 6.8.3 accessibility crash as OUR-STAB-06 | not compiled or run (no build) |
| GH-13474 | not-fixed | - | feature request (survive exceptions) | not compiled or run (no build) |
| GH-5667 | not-fixed | - | feature request (crash reporting) | not compiled or run (no build) |

## Proposed changes that were NOT made (need design, a build, or an owner decision)

- **P-1 (OUR-KG-11, `src/App/PropertyPythonObject.cpp:88-107`)**: in `isAllowedModule`, rules 1 and 2 return true for anything in `sys.modules`. Proposed: for an already-loaded module, read its `__file__` (or `__spec__.origin`) and run the same safe-path test that rule 3 already uses on the home, resource and user-data module folders; refuse modules with no file (built-ins such as `os`, `subprocess`, `builtins`). Open question for the owner: `__main__`, because macros define proxy classes there. Risk: documents whose proxy class lives in a user macro stop restoring, so it needs that rule and a set of test files.
- **P-2 (`src/Mod/Import/Gui/ImportOCAFGui.cpp:106-115`)**: replace `(void)colors;` with: copy the map; if the view provider is a `Gui::ViewProviderLink` whose `OverrideMaterial` is true, add `{"Face", ShapeMaterial diffuse colour}` to the copy; then `vp->setElementColors(copy)`. Without the "Face" entry `ViewProviderLink::setElementColors` ends with `OverrideMaterial.setValue(false)` and undoes the `applyLinkColor` call made just before. Needs a STEP file with per-instance colours to check.
- **P-3 (PIT-P0775)**: add a create-mode flag to `TaskHatch`; on reject in create mode remove the hatch that `apply()` created instead of restoring values.
- **P-4 (PIT-P1240, `ImpExpDxf.cpp` exportBSpline, `dxf.cpp` writeEllipse)**: fill `sd.weight` from the curve weights when rational; convert Bezier edges to B-spline before export instead of skipping them; read `DiscretizeEllipses` once; write group 210 for ellipses.
- **P-5 (PIT-P1241)**: `CDxfRead::ReadLayer` (dxf.cpp:3103): if the layer name already exists, keep the first and skip (today the old `Layer` leaks and a second Draft layer is made). `ResolveEncoding` (dxf.cpp:2686-2692): on an unknown code page fall back to cp1252 with a warning instead of `return false` (the whole import aborts today). `SetDefaults` (dxf.h:812): also reset `m_Layer`. `Layer` destructor: release the Draft layer Python objects. `ReadBlockContents` (dxf.cpp:2398): log inside the `catch (...)`.
- **P-6 (PIT-P1320, `ReaderOBJ.cpp`)**: treat `o` like `g`; give the first un-named segment a default name so names and segments stay the same length; start a default material when a face comes before the first `usemtl`; re-map per-facet colours after `RemoveInvalids`.
- **P-7 (PIT-P0178, `Base/Parameter.cpp:1853-1864`)**: on lock timeout still read the file (reading does not need the lock) and set `IgnoreSave(true)` only if the read fails; include the directory in the lock name; write with temp file + rename.
- **P-8 (PIT-P0728)**: `Copy()` should clone each item, and `setValues`/`Restore` should delete the items they replace (or move both lists to `std::shared_ptr`).
- **P-9 (PIT-P0242)**: skip `DlgVersionMigrator::exec()` when a "no dialogs at start-up" switch is set (needed for automated runs).
- **P-10 (PIT-P0680, `CommandSketcherTools.cpp:313-321`)**: before `doCommand`, accept the clipboard only if every non-comment line has one of the statement shapes `PythonConverter` emits; refuse anything else.
- **P-11 (PIT-P1443, `Mod/Web/App/AppWeb.cpp:106,139`)**: refuse to listen on a non-loopback address when no firewall is registered. Owner decision: it changes what `Web.startServer` allows.
- **P-12 (OUR-STAB-05, `Gui/NotificationArea.cpp`)**: in `pushNotification`, take the mutex with `try_to_lock`; when it is already held (same-thread re-entry while the popup is being built) queue the message with `QTimer::singleShot(0, ...)` instead of blocking. A plain `std::recursive_mutex` would remove the deadlock but let the list change while it is being walked.
- **Std_Expressions paste (seen while fixing OUR-STAB-07, `Gui/CommandDoc.cpp:1992-1996`)**: case 3 calls `pasteExpressions()` and then falls into `copyExpressions(objs)` with an empty map, which overwrites the clipboard with an empty string after every paste. Proposed: `return;` after `pasteExpressions();`. Not on the list, so not changed.

## Look at these first when this is built

1. `src/App/AutoTransaction.cpp`: the only fix that changes transaction behaviour (a pending close/abort now really runs when the lock is released). Run the undo/redo tests.
2. `src/Mod/Mesh/App/Core/IO/ReaderOBJ.cpp`: face parsing was rewritten (about 30 lines). `tests/src/Mod/Mesh/App/Importer.cpp` covers OBJ.
3. `src/App/MappedName.h` and `src/App/ExtensionPython.h` are widely included headers: a compile error there stops everything, so build `FreeCADApp` first.
4. `src/Gui/Navigation/NavigationStyle.cpp`: the right-click menu is ignored while the progress sequencer runs.
5. `src/Mod/TechDraw/App/DrawPagePyImp.cpp`: annotation views come back as their `getPyObject()` wrapper.
6. `src/Mod/Part/App/BSplineCurvePyImp.cpp` and the 2D twin: `buildFromPoles(..., interpolate=True)` now really takes the interpolate branch.
