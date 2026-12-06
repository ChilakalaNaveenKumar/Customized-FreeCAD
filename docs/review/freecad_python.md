# Review: freecad_python (0005-phase0-python-fixes.patch, 32 files)

Reviewer had no part in the code. Read-only: nothing was run in FreeCAD; findings come from reading the live
files, the originals, the C++ source in `cpp/FreeCAD/src` and the four test scripts. Paths below are relative to
`apps/FreeCAD-dev.app/Contents/Resources/Mod/` unless they start with another root.

## Verdict

**Approve with caveats.** The patch is what the report says it is, the three security fixes hold up, and export of
ordinary link-free models is changed only where the old output was wrong. Two real bugs were introduced in less
common paths (IFC export of a Draft array whose base is a link now aborts; the hybrid-IFC save dialog path can hide
an unsaved IFC file path) and should be fixed before this is called done. The default GUI path of GH-16410 has no test.

Patch check: applying the patch to a copy of `py_orig` gives all 32 live files byte for byte (`cmp`), no rejects;
all 32 compile with `py_compile`.

## Findings

| severity | file:line | what is wrong | evidence | suggested fix |
|---|---|---|---|---|
| MAJOR | BIM/importers/exportIFC.py:2579 (reached from :558 and :2168) | IFC export now aborts with AttributeError for a Draft ortho Array whose Base is an App::Link. Before the patch the link had no shape, so the block was skipped and the array went out empty; now the link gets a Brep, `tostore` is set (a Vector `forceclone` is always truthy) and the code asks the link for a method it does not have. Found by reading, not run. | :558 `forceclone=delta,` with `obj.Base`; :2168 `forcebrep = True` for links; :2579 `pla = obj.getGlobalPlacement()`. `getGlobalPlacement` exists only in `cpp/FreeCAD/src/App/GeoFeaturePyImp.cpp:43`; App::Link is not a GeoFeature, and the patch's own comment at :2166 says "a link has no extrusion data or global placement of its own". Same call at :2181 on the second array element. | In both places use `getParentPlacement(obj).multiply(obj.Placement)` when `obj.isDerivedFrom("App::Link")`, or route `obj.Base` links through `getLinkRepresentation`. Add an array-of-link case to the test. |
| MAJOR | BIM/nativeifc/ifc_observer.py:199-209 | Dialog path (the default: `AskBeforeSaving` is True in the GUI). For a project with no IFC path yet, `get_filepath` writes a new `IfcFilePath` into the document after the FCStd was already written, and then the document is forced to "not modified". The user can close without a prompt and the FCStd on disk has no IFC path. Also in this path the FCStd on disk still holds `Modified=True` for the project, so the "no second save needed" result is only true for the no-dialog path. | :199 `was_saved = bool(gdoc) and not gdoc.Modified`; :205 `ifc_viewproviders.get_filepath(project)` (sets `project.IfcFilePath = sf`, ifc_viewproviders.py:670); :209 `gdoc.Modified = False`. Comment at :208 "only our own Modified=False touched the document" is not true when :205 ran. | Only reset the flag when no project needed a new path (track whether `get_filepath` ran); or after the dialog, save the FCStd again when a path was set. Test this branch in the window. |
| MINOR | BIM/importers/exportIFC.py:2747-2750 | A plain link that points to another link is placed as if it pointed straight at the final object: the middle link's placement / LinkTransform is ignored. Not run. | :2747 `linked = obj.getLinkedObject(True)` (recursive); :2750 `target = target.multiply(linked.Placement)`. | In `isPlainLink` require `obj.getLinkedObject(False) == linked`; other links take the Brep route, which uses the real shape. |
| MINOR | BIM/importers/exportIFC.py:477 and :2176 | Clone table is keyed by object Name only. A link to an object in another document can collide with a local object of the same name and share the wrong geometry. | :477 `clones.setdefault(o.getLinkedObject(True).Name, []).append(o.Name)`; :2176 `for k, v in clones.items():` / `if (obj.Name == k) or (obj.Name in v):` | In `isPlainLink` return False when `linked.Document != obj.Document`. |
| MINOR | BIM/importers/exportIFC.py:2760 with the colour rule further down in getRepresentation | A plain link is exported with the colour of its linked object; a colour or material overridden on the link is dropped, because mapped items are never styled. | :2760 `return representation, placement, "clone"`; rule `if shapecolor and (shapetype != "clone"):  # cloned objects are already colored`. | Accept and document, or send links with an overridden material down the Brep route. |
| MINOR | BIM/importers/exportIFC.py:835 | The "opening also voids the addition" test uses the bounding boxes of the two objects' own shapes (for a window: the frame, not its opening volume). On diagonal walls it adds openings that cut nothing; each one recomputes the same geometry and has the same name as the first. Harmless geometrically, noisy in the file. | :835 `if not shapesIntersect(o, addobj):`; :2702 helper is `obj1.Shape.BoundBox.intersect(obj2.Shape.BoundBox)`. | Test with the opening's sub-volume (`o.Proxy.getSubVolume(o)` when present) and `distToShape`/`common` instead of boxes. |
| MINOR | AddonManager/addonmanager_uninstaller.py:186-197 | The digest check stops path traversal and anything outside the macro folder (realpath on the directory, symlinked file is only unlinked), but a digest can still list any of the user's own `.FCMacro` files in the macro folder and they are deleted. The warning text claims a check that is not made. | :188 `not stripped.lower().endswith(".fcmacro")`; :190 `os.path.realpath(os.path.dirname(os.path.abspath(stripped))) != macro_dir`; message "Not removing {}: it is not a macro file installed by this addon". | Also require a file with the same name inside the add-on folder (that is what the installer copied, addonmanager_installer.py:497-501). |
| MINOR | AddonManager/addonmanager_uninstaller.py:148-158 | `uninstall.py` is now off unless a preference is set, but nothing in the UI sets it (no `.ui` or other code mentions `RunUninstallScripts`). Add-ons that clean up after themselves silently stop doing so. Security gain is small: the add-on's code already ran at every start. | :150 `if not prefs.GetBool("RunUninstallScripts", False):` | Owner decision (report note 3 states it). If kept, expose the switch or ask once in the uninstall dialog. |
| MINOR | Fem/feminout/exportNastranMesh.py:105 and :181 | `exec` is gone from `write()` only. The same generated string is still run with `exec` by the Mystran solver writer, and the element logic now exists twice (text generator + direct calls) and can drift. | :105 `add_mesh_to_model(model, femnodes_mesh, femelement_table, export_element_type)`; Fem/femsolver/mystran/add_mesh.py:57 `exec(mesh_pynas_code)`. | Call `add_mesh_to_model` from add_mesh.py too. The string holds only numbers from the mesh, so this is hygiene, not an open hole. |
| MINOR | BIM/importers/importIFCHelper.py:1020 | Allow-list is sound (see below), but an allowed BIM/Draft module that fails to import (window-only module in console mode) or a class that rejects the object still raises out of `createFromProperties` and stops the IFC import, as before. The report's "normal IFC import continues" is true only for refused names. A refused GUI class is skipped with no message. | :1020 `cla = getattr(importlib.import_module(modname), claname, None)`; :1074-1076 `guicla = getFreeCADClass(...)` / `if guicla:`. | Wrap the import and the constructor call; on failure warn and return `None, parametrics`. |
| MINOR | Draft/draftutils/todo.py:171-175 | A failing command now commits whatever it made before the error. That matches what happened anyway at the next Draft command, so it is low risk, but the half-made objects stay in the document as a normal undo step. | :173 `App.activeDocument().commitTransaction()` inside `except Exception:`. | Consider `abortTransaction()` so a failed command leaves nothing; owner decision (report note 3). |
| NIT | BIM/importers/exportIFC.py:2693, :2702 | Two new `except Exception:` that return False with no stated reason. | `except Exception:` / `return False` | Narrow to `Part.OCCError, AttributeError` or say why in one line. |
| NIT | BIM/importers/exportIFC.py:2520 | Message no longer matches the test. | `if len(verts) < 3:` then `"Warning: OuterWire returned no ordered Vertexes in "` | Reword ("face with fewer than 3 vertices skipped"). |
| NIT | BIM/importers/exportIFC.py:837, :2751, :2761 | Results assigned and never used. | `r3, p3, c3 = getRepresentation(`; `representation, placement, shapetype = getRepresentation(` then a fixed string is returned. | Use `_`. |
| NIT | AddonManager/AddonManagerOptions.py:416, :428 | Switching from custom to system/none now stores an empty host, so the user's custom host is forgotten (before: placeholder text was stored, also wrong). | `host = self.form.proxyHostLineEdit.text() if proxy_type == "custom" else ""`; `fci.Preferences().set("proxy_host", host)` | Do not write host/port unless the type is custom. |

### Security fixes: result of the bypass check

- **IFC parametric restore (importIFCHelper.py:989-1024): holds.** The name must match a strict dotted-identifier
  pattern (no path characters). Each package level is located with `find_spec` from the top down before anything is
  imported, so `find_spec` importing a parent only ever imports a level that was already checked. The spec origin is
  compared after `realpath` against `Mod/BIM/` and `Mod/Draft/` with a trailing separator (no prefix trick, symlinks
  resolved); namespace packages, built-ins and frozen modules fail the check. After import the object must be a class
  whose own source file is again inside those folders, so names re-exported into BIM/Draft modules (`ArchWall.FreeCAD`,
  `subprocess.Popen` imported somewhere) are refused. What remains: any class defined in BIM/Draft can be called with
  one document object; I found none that does harm that way. Not changed and still file-controlled: the object type
  given to `addObject` and the property values.
- **Add-on uninstall: path traversal and symlinks are handled**; residual macro-folder issue and the hidden switch
  are in the table.
- **Nastran: `write()` has no exec**; equivalence of the direct calls with the generated text was checked by reading
  for cbar, ctetra4, ctetra10, ctria3, cquad4; residual exec in the solver path is in the table.

## What this change affects

- `exportIFC.export` callers: File > Export, `importIFC.export`, `nativeifc/ifc_commands.py:168`,
  `ifc_status.py:391`, `ifc_export.py:411/419`, and `aibridge/AIBridge/aibridge/tools/storey.py:1179`.
  `nativeifc/ifc_export.py:194` calls `getRepresentation` directly with `clones = {}`; the new link branch works there
  (a link aggregated into a native IFC project now gets a Brep) and `sharedobjects` is still not touched.
- Link-free models, what really changes: (1) a Part::Extrusion that is reversed, symmetric, two-length, tapered,
  moved or inside a moved container is now a Brep instead of a wrong swept solid; plain ones stay swept solids
  (one extra `extrude` per extrusion object as the check); (2) walls with both additions and openings get extra
  opening elements on the additions; (3) solids with a face of fewer than 3 outer edges are tessellated and faces
  with fewer than 3 vertices are dropped instead of IndexError / 2-point loops; (4) a Draft clone base no longer
  reads or writes the `shapedefs` cache (old code could reuse a shape in the wrong position); (5) storeys go to their
  own building and buildings to their own site; with one building and one site the relations are the same as before.
- Models with links: the linked object itself changes from direct geometry to a mapped representation as soon as it
  has one plain link. Property forwarding of App::Link (`cpp/FreeCAD/src/App/Link.cpp:2552-2572`) means a link reports
  the linked object's IfcType, Additions, Group and Proxy: a link to a level or assembly is still treated as that
  level/assembly (children shared with the original, as before) and now also carries one Brep of the whole content.
- `ifc_observer.slotStartSaveDocument` runs on every save of every document; it now scans for IFC projects twice
  (cheap). In console mode or with "ask" off the IFC file is written inside the FreeCAD save.
- `ToDo.delayCommit` callers (`gui_base_original.py:191/194`, `gui_base.py:204`, `gui_lines.py:398`) all clear or
  pass a fresh list, so appending does not run anything twice.
- Add-on Manager: uninstall no longer runs add-on scripts by default; a failed uninstall keeps the add-on listed as
  installed (emit order unchanged).
- `Import/Init.py`: unchanged in the window (`RunMode == "Gui"`); console mode maps glTF to `Import`.
- DXF: new hidden integer `DxfImportModeSynced` in the Draft preferences; old profiles keep following the booleans.

## Tests

Not run by me (brief forbids it); judged by reading. The tests use the seeded test profile, so they do not touch the
user's real preferences.

| change | test | fails if reverted? |
|---|---|---|
| Links get geometry, GlobalId, storey containment (GH#32883) | test_p0_fcpy_ifc.py, 4 runs (brep on/off, link before/after base), geometry read back with IfcOpenShell | yes |
| Reversed/symmetric/two-length extrusion holes, hole through addition (GH#30614) | test_p0_fcpy_ifc.py | yes |
| Storeys/buildings parents (GH#21399) | test_p0_fcpy_ifc.py (2 buildings, loose storey) | yes |
| Hybrid save, no-dialog path (GH#16410) | test_p0_fcpy_ifc.py | yes |
| ToDo failing commit, delayCommit append | test_p0_fcpy_draft.py | yes |
| IFC class allow-list | test_p0_fcpy_bim.py (planted module and package on sys.path, never imported) | yes |
| Uninstall digest, script switch, status | test_p0_fcpy_io.py (temp folders) | yes |
| Nastran direct calls | test_p0_fcpy_io.py | yes, but against a recording stand-in, not pyNastran (not installed) |
| Scale, SVG patterns, material merge, crazy-edge pref, DXF mode, SVG hidden doc, CSG intersection, stpZ/glTF | the four scripts | yes |
| Qto dialog, ShapeString pref | real methods cut out of the source and run on stand-ins | yes |

Untested or weak:
- Dialog path of the IFC save (the default in the window): no test; it contains the MAJOR above.
- Face with fewer than 3 edges (the abort seen on E2E_House): no test in the repo, only the manual run in the report.
- No check that a plain extrusion is still written as a swept solid: if `isPlainExtrusion` always returned False all
  tests would still pass.
- No test for: Draft array of a link, link to a link, link to another document, link with its own colour, link to a
  level or App::Part with IfcType, more than one site.
- Source-text checks only (cannot catch wrong behaviour): P0338, P0340 (7 edits), P0838, P0420, the "(duplicate)"
  suffix of P0339. The report says so for all but P0420/P0339-suffix.
- P0395 runs the real method on plain stand-in objects, not Coin nodes.
- Uninstall test has no symlink case and no "user's own macro listed in the digest" case.
- End-to-end through the window: none for any of the dialog fixes.

## Coding standards

- Comment blocks are at most 2 lines; no debug prints added (one stray `print` removed); no commented-out code added.
- Swallowed errors without a reason: exportIFC.py:2693 and :2702 (NIT above). todo.py:172-175 has its reason.
- Not strictly "the bug only": `DxfImportModeSynced` adds a new stored setting; `importCSG.py` adds a recompute to the
  3-child branch; `getLinkUID` adds a new GlobalId scheme. All are needed for the fixes; none is a refactor.
- Duplicate logic: `add_mesh_to_model` next to `get_pynastran_mesh`.
- Unused results and one stale message (NITs above). No hard-coded user paths, no prompt text.

## Authors' claims that do not hold

- GH-16410 "saved document holds Modified=False": only in the no-dialog path. In the default window path the file on
  disk keeps `Modified=True`, and the flag reset can hide a new IFC path (MAJOR). The report does mark this path
  "fixed+untested".
- OUR-BIM-07 (d) "fixed+tested": the fewer-than-3-edges fix has no repeatable test.
- P0330 "other values: warning, no object, normal IFC import continues": not for an allowed module that fails to
  import or a class that raises; not for a refused GUI class (no warning).
- P0848 warning text says "not a macro file installed by this addon"; that is not what is checked.
- P1163: `exec` removed from the export path only; "tested" means compared with a stand-in model.
- "Export of files with links" being right for all links: link chains and links whose base is an array base are not
  covered (MINOR and MAJOR above).

## Could not verify

- Anything that needs FreeCAD running: the test results ("ALL OK", no SKIP lines), the E2E_House numbers
  (20 s, 41.6 MB, 147 of 156), TestDraft/TestArch counts, and that the Draft modules import in console mode.
- The MAJOR on arrays of links and the MINOR on link chains are from reading the Python and C++ source.
- Whether `Part.getShape` of a link to an App::Part skips hidden children (affects what the Brep contains).
- Behaviour of IfcOpenShell entity comparison used by `products[c.Name] in floors` (exportIFC.py:1252).

## Seen outside scope

- Fem/femsolver/mystran: `exec(pynas_code)` in add_mesh.py:57 and five sibling writers.
- exportIFC.py tessellation tolerance is in mm numbers after scaling to metres (authors' note 1), so curved parts lose volume.
- exportIFC.py:1857 type name typo `"IfcBuildingElementPRoxy"` (works only because of the later fallback).
- A link to an assembly or level shares the original's children, so those children get two parents in the IFC (was so before).
- aibridge/AIBridge/aibridge/tools/storey.py:1172 still expands links before export; may no longer be needed.
- Draft clones of a Rebar with a non-identity placement are placed twice (rebar wires are made global before mapping).
