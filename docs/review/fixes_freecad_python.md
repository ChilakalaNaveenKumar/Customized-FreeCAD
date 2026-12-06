# Fixes: freecad_python (review 2026-12-06)

Paths are relative to `apps/FreeCAD-dev.app/Contents/Resources/Mod/` unless they start with another root.
Tests are in `aibridge/tests/`. "Before" means the test was run on the code as it was when this pass started
(for the observer, uninstaller and Mystran writer: the saved copies in `orig/freecad_python/` loaded in place of the
live module by a scratch runner). All runs were headless `freecadcmd` through the locked command.

Final runs on the finished code: `test_rv_fcpy_ifc.py` 45 ok, `test_rv_fcpy_save.py` 14 ok, `test_rv_fcpy_io.py` 13 ok,
`test_p0_fcpy_ifc.py` 33 ok, `test_p0_fcpy_io.py` 28 ok, `test_p0_fcpy_bim.py` 28 ok, `test_p0_fcpy_draft.py` 18 ok
(all "ALL OK", no SKIP). FreeCAD's own `TestArch`: ran 91, 0 failures, 0 errors. `TestDraft`: ran 74, 0 failures,
0 errors (same counts as before this pass).

Patch: `Customized-FreeCAD/freecad-patches/0005-phase0-python-fixes.patch` regenerated (33 files now; one new:
`Fem/femsolver/mystran/add_mesh.py`, its original added to `py_orig`, identical to `cpp/FreeCAD/src`). Applied to a
copy of `py_orig` with `patch -p1`: exit 0, no rejects, all 33 files equal the live files (`cmp`). Only the 5 files
below differ from the previous patch.

| finding | status | files changed | what changed (one line) | test that failed before and passes now |
|---|---|---|---|---|
| MAJOR 1: IFC export aborts for a Draft ortho Array whose Base is an App::Link | fixed+tested | BIM/importers/exportIFC.py | New `getGlobalPlacement(obj)` (for a link: container placement x placement of the link's shape) used at both clone places in `getRepresentation`; a link used as array base is its own clone base (not mixed with its linked object's map); array elements of a link get `getLinkUID` instead of writing a UID into the linked object. | `test_rv_fcpy_ifc.py` "array of a plain/scaled link (...)": before = `AttributeError ... getGlobalPlacement` in all 6 exports; now 6 elements per array read back with IfcOpenShell, each with the volume and bounding box of the matching solid of the FreeCAD array (rotated link, moved array, plain and scaled link, 3 export orders). |
| MAJOR 2: hybrid IFC save, dialog path loses a new IfcFilePath | fixed+tested (logic); dialog widgets untested, see below | BIM/nativeifc/ifc_observer.py | When a project got a new path after the FCStd was written and the document was clean, the FCStd is written again (so the file on disk holds the path and Modified=False) and only then marked clean; a re-entry guard stops that second write from starting another IFC save; the flag is never reset when a path was set but could not be written. Also: a cancelled file dialog no longer marks the project as saved with nothing written. | `test_rv_fcpy_save.py`: before = "new path: the FCStd on disk holds the IFC path" FAIL (`('', True)` on disk while the document was clean), "cancelled: the project stays unsaved" FAIL, both "two projects" checks FAIL; now 14 ok. The guard check fails when the guard is removed (scratch run). |
| MINOR: link to a link placed as if it pointed at the final object | fixed+tested | BIM/importers/exportIFC.py | `isPlainLink` is False unless the link points directly at the shape object; other links take the Brep route (the link's real shape). Note: with LinkTransform off FreeCAD itself ignores the middle link's placement, so the wrong output was only for LinkTransform on, or a scaled middle link. | `test_rv_fcpy_ifc.py` "link chain (brep=False/True)": before = ChainTransform, ChainScaledMid, ChainThree at the wrong place / wrong size; now all match FreeCAD. |
| MINOR: clone table keyed by Name, links to another document collide | fixed+tested | BIM/importers/exportIFC.py | `isPlainLink` is False when the linked object is in another document (Brep of the link's own shape). | `test_rv_fcpy_ifc.py` "external link (link first/base first)": before = local box exported with the other document's 1 m3 geometry (or the reverse); now both right, local link still mapped. |
| MINOR: colour set on a plain link lost | fixed+tested (colour dict); window part fixed+untested | BIM/importers/exportIFC.py | New `getLinkColor`: a link whose colour differs from its linked object (in the `colors` dict, or `OverrideMaterial` in the window) is not a plain link and gets its own styled Brep; the window branch reads `ViewObject.ShapeMaterial`. | `test_rv_fcpy_ifc.py` "link colour (...)": before = LinkGreen exported red; now green, links without own colour still mapped and red. The `OverrideMaterial` branch needs the window: not run. |
| MINOR: extra openings on additions that cut nothing (bounding-box test) | fixed+tested | BIM/importers/exportIFC.py | `shapesIntersect` now uses the volume the opening removes (`getSubVolume` when the object has one) and a real `common` with the addition, after the bounding-box pre-check; exceptions narrowed to `Part.OCCError, AttributeError`. | `test_rv_fcpy_ifc.py` "openings: only the addition that is really cut gets its own opening": before = Brace got `HoleWallOnly`; now none, Top keeps `HoleTop`; `test_p0_fcpy_ifc.py` "hole through an addition" still ok. |
| MINOR: uninstall digest can delete the user's own .FCMacro files | fixed+tested | AddonManager/addonmanager_uninstaller.py | A digest line is removed only if a macro file of the same name exists inside the add-on folder (what the installer copied), on top of the existing macro-folder / no-directory checks; the warning text is now true. | `test_rv_fcpy_io.py` "uninstall: the user's own macro named in the digest is kept": before FAIL (file deleted); now ok, shipped macro still removed, symlink only unlinked. `test_p0_fcpy_io.py` setup updated (its "own macro" now also exists in the add-on folder). |
| MINOR: Mystran `add_mesh.py` still `exec`s the generated string | fixed+tested (stand-in model) | Fem/femsolver/mystran/add_mesh.py, Fem/feminout/exportNastranMesh.py | `add_mesh` calls new `exportNastranMesh.add_mesh_cards` (grid + elements only); `add_mesh_to_model` now calls the same function and then sets sol / case control, so the element logic for both callers is one function. | `test_rv_fcpy_io.py` "mystran: add_mesh has no exec": before FAIL; now ok, and for real tetra4 / tria3 / seg2 `Fem.FemMesh` objects the model gets exactly the calls of the written script. pyNastran is not installed: the model is a recording stand-in. |
| Missing test: array of a link | added | tests/test_rv_fcpy_ifc.py | see MAJOR 1 | as above |
| Missing test: link chain | added | tests/test_rv_fcpy_ifc.py | 4 chains (plain, LinkTransform, scaled middle, three deep) | as above |
| Missing test: link to another document | added | tests/test_rv_fcpy_ifc.py | same-named object in both documents, both orders | as above |
| Missing test: link colour | added | tests/test_rv_fcpy_ifc.py | colours read back from the IFC surface styles | as above |
| Missing test: plain extrusions stay swept solids | added (passes before and after: guards existing behaviour) | tests/test_rv_fcpy_ifc.py | ExtPlain must be `SweptSolid` / `IfcExtrudedAreaSolid`, ExtReversed a Brep, both with FreeCAD geometry | Fails when `isPlainExtrusion` is forced to False (scratch run: "('Brep', ['IfcFacetedBrep'])"); on the pre-phase-0 exporter ExtReversed fails. |
| Missing test: face with fewer than 3 edges | added (passes on current code: guards the phase 0 fix) | tests/test_rv_fcpy_ifc.py | A valid prism whose caps have 2 outer edges and no curvature (kinked degree-1 spline + line); volume and box read back | On the pre-phase-0 exporter (`py_orig`, scratch run) it fails: volume 0.0, box collapsed, want 0.4 m3. |
| `test_p0_fcpy_ifc.py:163` check that cannot fail | fixed | tests/test_p0_fcpy_ifc.py | Replaced by: the linked wall keeps the UID it stored at the first export, its product carries it, the link's GlobalId is another, `IfcData` unchanged; run for both link orders with STORE_UID on. | Fails when links use the plain `getUID` again (scratch run: both orders FAIL); passes on the real code. |

## What remains untested (MAJOR 2 and the window colour branch)

- `ifc_observer.save()` was run for real in `freecadcmd` with three things replaced: `FreeCADGui.getDocument` (a
  stand-in with `Modified` and `getObject`), `FreeCAD.GuiUp` set to 1 for the call, and
  `ifc_viewproviders.get_filepath` replaced by a function that sets a real temp path the way the real one does.
  "Ask before saving" was off, so these were not run: the export question dialog (`dialogExport.ui`), the real
  `QFileDialog`, the 100 ms `QTimer` (and so the real order "FCStd written, then save()"), and the real window
  document's `Modified` flag (the fix sets it to False after `doc.save()`, as `Gui::Document::save` does in C++).
- `getLinkColor` for `ViewObject.OverrideMaterial` / `ShapeMaterial`: needs view objects.
- Mystran: no real pyNastran model and no solver run.

## Needs another owner

None.

## Owner decisions

1. Hybrid save, dialog path, IFC path already known: the FCStd on disk still holds the project's `Modified=True`
   (the IFC is saved after the FCStd; only the new-path case writes the FCStd again). Nothing is lost, but the
   project shows as changed after reopening. Fixing it means writing the FCStd twice on every such save, or turning
   "ask before saving" off by default (then the IFC is saved first). Left as it was.
2. A cancelled IFC file dialog now leaves the project marked as changed (before: marked saved with no file written),
   so the next save asks again. Say if the old behaviour is wanted.
3. Links that take the Brep route (scaled, arrays, chains, other document) and have no colour of their own get no
   surface style in the window export (a link view object has no `ShapeColor`); with a `colors` dict they get the
   entry under their own name only. Could fall back to the linked object's colour; not part of the findings.
4. A Draft array's base that comes after the array in the export list is not exported on its own ("never export
   same product twice", old behaviour for every array base, link or not). The new test documents it.
5. Review items not assigned here and left alone: `RunUninstallScripts` has no UI switch; `importIFCHelper` allowed
   module that fails to import; `ToDo` commit vs abort; the NITs (stale warning text at exportIFC `len(verts) < 3`,
   unused results in `getLinkRepresentation`, proxy host forgotten).
