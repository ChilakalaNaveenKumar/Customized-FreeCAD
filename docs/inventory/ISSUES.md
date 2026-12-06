# ai-cad consolidated issue list (2026-12-06)

FreeCAD 1.1.4 dev build (macOS, Apple Silicon) + AI bridge (claude -p + fcad, hidden worker FreeCAD) + AutoCAD Feel + 24 add-ons. Read-only survey: no code changed, no GUI started.

**Sources:** aibridge/AUDIT_2026-12-02.md; TOOL_GAPS.md, TOOL_GAPS_2.md; analysis/RUNTIME_AUDIT.md, RUNTIME_REWORK.md, knowledge_coverage.md, retrieval_eval/README.md; freecad-issues/triage_2026-12-02.md, ui_feel_issues.json; qa/BUGS.md + qa/findings_*.jsonl (143 findings); humantest/runs/*/{e2e.log,fc.out,log.txt}, humantest/e2e_human_20261204, chat/pipe/meter.log; inventory_2026-12-06/COMMANDS_SUMMARY.md; Claude memory notes (project_ai_cad_*, feedback_ai_cad_*, feedback_no_bare_human_figures); the latest session's open items (marked 'User report'); FreeCAD and add-on GitHub issues (searched 2026-12-06).

**De-duplication:** the 22 audit items and their qa/BUGS.md twins are one row (UX-06); the 14 open qa findings are folded into BIM-03..08 and STAB-05; triage P1/P2 Python fixes already on `fix/python-bugs` are one row (BIM-09); tool-gap lists are one row (FEAT-06); upstream issues that explain one of our symptoms are cited on that row instead of repeated under Upstream.

**Ownership:** every item here is ours to fix in our own FreeCAD build, including bugs in FreeCAD's core and in add-ons (LGPL lets us change and ship them). `source` only says where the bug lives, not who fixes it.

Severity: blocker = data loss, crash, or misses a stated hard requirement; major = wrong result or a user-visible problem in normal use; minor = polish/edge case. Status: open / fixed-unverified (change exists, not confirmed by the user or a fresh run) / fixed.

## Counts

| Area | Items | open | fixed-unverified | fixed |
|---|--:|--:|--:|--:|
| UX/UI: panels and toolbars | 6 | 5 | 0 | 1 |
| Viewing and walk-inside | 4 | 2 | 1 | 1 |
| AI behaviour | 8 | 6 | 2 | 0 |
| Tools and BIM correctness | 10 | 8 | 1 | 1 |
| Library and assets | 3 | 3 | 0 | 0 |
| Rendering (Blender) | 3 | 2 | 0 | 1 |
| Performance, memory and file size | 9 | 8 | 0 | 1 |
| Stability and freezes | 6 | 4 | 2 | 0 |
| Code state | 1 | 1 | 0 | 0 |
| Missing features | 6 | 5 | 0 | 1 |
| Add-ons | 10 | 10 | 0 | 0 |
| Upstream FreeCAD bugs (not covered above) | 7 | 7 | 0 | 0 |
| **Total** | **73** | 61 | 6 | 6 |

Not fixed (open + fixed-unverified) by severity: blocker 6, major 37, minor 24.

## Top 15 (not fixed, by severity)

1. **PERF-01** Undo stack holds ~70 MB per AI step on a G+3 building; the window keeps 50 steps (~3.5 GB worst case) (blocker, open, ours)
2. **PERF-02** Memory grows through a session and passes the 3.5 GB target (blocker, open, ours)
3. **STAB-01** App gets stuck with high memory on long sessions (blocker, open, ours)
4. **REPO-01** The worker pipeline, asset tools and all work since 2026-12-04 17:23 are not committed (blocker, open, ours)
5. **BIM-04** Unit typo ('1 metre', '1 m 5 s') segfaults FreeCAD (#34752) (blocker, fixed-unverified, freecad-core)
6. **STAB-05** Notification popup self-deadlock when Qt warns during popup creation (blocker, fixed-unverified, freecad-core)
7. **UX-01** Tree/Model panel can be closed and is hard to reopen (major, open, ours + freecad-core)
8. **UX-02** Most buttons and AI tools give no animation or feedback (major, open, ours)
9. **VW-02** Draft tracker sheets (coloured rectangles / grid / snap markers) stay on screen after commands (major, open, ours + freecad-core)
10. **AI-01** Chat rolls over to a new claude session nearly every message (major, open, ours)
11. **AI-02** AI ignores the ingested asset library (uses furnish_from_plan / entourage primitives, not asset_place) (major, open, ours)
12. **AI-03** Tool router/retrieval tuned and judged on its own small set (major, open, ours)
13. **AI-04** Placement puts objects inside voids: a shrub was placed in the lift shaft (major, open, ours)
14. **AI-05** AI's Python regrouping detached a door from its host wall (major, open, ours)
15. **AI-06** Very long AI turns on a furnished G+3 apartment (major, open, ours)

## File size: what makes .FCStd files grow (measured 2026-12-06)

Method: `zipfile` listing of each archive, grouped by entry type (zipped / raw bytes). Nothing in a document is written by the replay code: `replay.py` keeps the step history in a `<name>.aireplay` folder beside the file (steps.jsonl, state/pending JSON, one 640x400 PNG per step). It is not inside the .FCStd.

| File | Objects | Zipped | Largest share |
|---|--:|--:|---|
| humantest/runs/e2e_new_0101/seed_E2E_House.FCStd | 2,809 | 11.27 MB | 5 inline meshes (people) 5.48 MB = 52%; brep 3.60 MB |
| houses/Villa_AI_recovered_2113.FCStd (recovery copy) | 7,646 | 10.95 MB | binary .Shape.bin 5.38 MB = 60%; Document.xml 2.37 MB |
| houses/Villa_final.FCStd | 7,646 (3,865 App::Link) | 7.93 MB | brep 3.72 MB (Component 1,841 parts = 2.33 MB); Document.xml 1.41 MB (41.4 MB raw) |
| humantest/runs/e2e_people_0759/seed_E2E_House.FCStd | 2,904 | 7.77 MB | brep 3.63 MB (6 BuildingPart = 2.46 MB); 28 mesh entries 1.92 MB |
| humantest/runs/e2e_full_2311/E2E_House.FCStd | 2,673 (711 App::Link) | 5.77 MB | brep 3.60 MB, of which 6 BuildingPart storey/site shapes 2.46 MB (68%, 34.3 MB raw) |
| bench_ai/rt_runs/Cb_1/House.FCStd (bench model) | 5,001 | 9.85 MB | brep 5.90 MB (3,495 Component parts, no instancing); 17,670 zip entries |

What grows the files, largest first:
1. **Merged storey/site shapes** (BuildingPart.Shape): 68% of the shape data in the G+3 E2E house. They repeat geometry already stored per object, and the same shapes are copied into every undo transaction (PERF-01, PERF-03).
2. **Placed mesh assets stored in full, once per placement**: two identical 2,606,048-byte MeshKernel files in one document; 5 people = 52% of an 11 MB file (LIB-03, PERF-04).
3. **Per-part breps where parts are not linked**: the older bench house stores 3,495 Component shapes (5.9 MB); the instanced Villa still stores 1,841 (2.33 MB).
4. **XML**: Document.xml + GuiDocument.xml are 20-68 MB raw (1-2.4 MB zipped); ~13,000 tiny per-object colour files in the bench house (PERF-05).
5. **Recovery/autosave copies**: ~50% larger than a normal save of the same model (binary shapes, weaker compression) (PERF-06).
6. Thumbnails are negligible (one 10-30 KB PNG per file). The StringHasher table is under 0.01 MB in every file checked.

Not a leak: `bench_ai/rt_runs/*/House_saved.FCStd` grows 9.85 -> 16.1-22.4 MB because the benchmark's `copy_5` step copies five furniture assemblies (5,001 -> 9,322 / 13,631 objects; `bench_ai/runtime_bench.py:494-499`).

Outside the .FCStd: `.aireplay` folders reach 11.0 MB (236 steps) and 6.0 MB (533 thumbnails); 29 `.FCBak` backups take 128 MB across houses/, humantest/, chat/ and replays/ (PERF-07).


## UX/UI: panels and toolbars

- **UX-01 Tree/Model panel can be closed and is hard to reopen**  
  severity: major | status: open | source: ours + freecad-core  
  Evidence: User report (latest session). Upstream: #15399 'Views impossible to restore after closing them on docked state' (open); #24565, #25006 (dock/undock lock-ups, open); #11680, #23662 (overlay panels: don't stay closed / no close+dock buttons); #30215 (clipping panel overlaps tree). Our docks: Model (Tree+Property), Command, AI are visible; nothing of ours restores the Model dock (inventory COMMANDS_SUMMARY.md 'Docks found').

- **UX-02 Most buttons and AI tools give no animation or feedback**  
  severity: major | status: open | source: ours  
  Evidence: COMMANDS_SUMMARY.md 'Feedback / animation': watch-mode animation covers 46 tool names (showcase.COMMANDS), 45 registered; 322 of 367 AI tools get only the one-line banner. Native toolbars: Qt hover/press only. Ribbon: state colouring, no animation, and the ribbon is off in the user's config (Active=0). Dollhouse and Walk inside have no transition.

- **UX-03 finish/paint/palette never flash a button: their target command Arch_SetMaterial is not registered**  
  severity: minor | status: open | source: ours  
  Evidence: COMMANDS_SUMMARY.md: FLASH_CSS maps finish, paint, palette to Arch_SetMaterial, which is not a registered command in this build. 15 more animated tools (box, cylinder, boolean, set_prop, python...) have no button to flash.

- **UX-04 AutoCAD Feel: 11 toolbar commands are text-only (no icon); 3 commands unreachable from any menu/toolbar**  
  severity: minor | status: open | source: ours  
  Evidence: inventory raw/extra_stats.txt: ACADFeel Apply, Restore, ToggleRibbon, ToggleSelect, FocusCommandLine, Search, Cycle, SelectPrevious, Osnap, Grid, Ortho = no_icon on toolbar. ACADFeel_Section/Stairs only via SE/ST aliases; ACADFeel_PickAdd only via Gui.runCommand. PlaceDoor/PlaceWindow are ribbon-only and the ribbon is off by default.

- **UX-05 AI dock width is reset to 380 px on every start (user's width never persists)**  
  severity: minor | status: open | source: ours  
  Evidence: aibridge/AIBridge/aibridge/chat.py:1025 QTimer.singleShot(300, resizeDocks([_dock],[380])) runs unguarded on every creation; chat.py:1073 again on re-dock. AUDIT_2026-12-02.md 'Reported bug 2' item 2 asked for first-run-only. The min-width part (gui-1) is fixed (260 px).

- **UX-06 Step timeline / replay bugs from the 2026-12-02 audit (22 items: rebuild wipes manual edits, timeline collapse, goto ignores session, save-over deletes timeline, re-entrancy, units sign, subprocess handling...)**  
  severity: blocker | status: fixed | source: ours  
  Evidence: aibridge/AUDIT_2026-12-02.md; qa/BUGS.md lists audit-1..audit-22 fixed or duplicate-of-fixed. Spot-checked in current code: replay.py:468-483 history_gone + sess check; replay.py:400 '.overwritten-' archive instead of rmtree; units.py:62-73 sign applied; chat.py:395 errorOccurred handler; core.py _rebuild saveCopy backup.

## Viewing and walk-inside

- **VW-01 Walk-inside was unreliable; rebuilt, not yet confirmed by the user**  
  severity: major | status: fixed-unverified | source: ours  
  Evidence: User report. aibridge/AIBridge/aibridge/view3d.py:192 class Walk, :541 walk(); probe runs humantest/runs/walk1, walk2, viewer_api, clip_probe (2026-12-05) show no Python errors; tests/gui_walk.py and gui_walk2.py are untracked (see REPO-01).

- **VW-02 Draft tracker sheets (coloured rectangles / grid / snap markers) stay on screen after commands**  
  severity: major | status: open | source: ours + freecad-core  
  Evidence: User report. Mitigation exists: pipeline.py:639 hide_draft_helpers() hides top-level SoSwitch trackers (snap/line/rectangle/grid/Plane...) but only after pipeline steps (pipeline.py:1041, 1083) and at walk start (view3d.py:211), and skips while any task dialog is open; user still sees them. Upstream: no exact issue; closest #31082 (snap marker always visible, fixed 26.3), #33665 (BIM_Box not ended on 1.1.4), #20985/#26334 (ghost bases). Draft gui_trackers removes switches via deferred ToDo.delay (inference).

- **VW-03 Coin falls back to software vertex processing on this Mac**  
  severity: minor | status: open | source: freecad-core (we fix)  
  Evidence: 'FALLBACK (log once): Fallback to SW vertex processing (in drawCore) / for line stipple, m_disable_code: 2000' in 19 run logs (humantest/runs/*/fc.out, e.g. walk2, clip_probe, e2e_people_0759 line 112). Drawing cost for big models; cause not investigated.

- **VW-04 ViewFit after every AI turn (~2.7 s pause)**  
  severity: major | status: fixed | source: ours  
  Evidence: memory project_ai_cad_pipeline.md (2026-12-05 run): fixed.

## AI behaviour

- **AI-01 Chat rolls over to a new claude session nearly every message**  
  severity: major | status: open | source: ours  
  Evidence: User report. chat.py:369-372 rolls when brief.should_roll(ctx_tokens, RolloverTokens) is true; brief.py:204 ROLLOVER_TOKENS = 60000; ctx_tokens = input + cache_read + cache_creation of the latest assistant call (chat.py:505-509, brief.py:209-216). The lean launch alone is ~21k tokens (commit 380c9e4) plus model state, KB help and every tool result of the turn, so one ordinary multi-tool turn likely passes 60k and the next message starts fresh with only a 600-char x 4-turn recap (brief.py:205-206). Not measured per message yet.

- **AI-02 AI ignores the ingested asset library (uses furnish_from_plan / entourage primitives, not asset_place)**  
  severity: major | status: open | source: ours  
  Evidence: User report. Playbooks steer away from assets: playbooks/residential/design_interiors.md:30 and model_3d.md:32 make 'fcad furnish_from_plan' the furnishing step; handoff/visualisation.md:22 makes 'fcad entourage' the people/plants step; asset_find + asset_place is mentioned only as a side note (design_interiors.md:16). tools/assets.py is untracked (REPO-01).

- **AI-03 Tool router/retrieval tuned and judged on its own small set**  
  severity: major | status: open | source: ours  
  Evidence: User report. analysis/retrieval_eval/README.md:10-24: test split = every 3rd session, 15 messages, drawn from the same session pool as the 40 dev messages; hybrid 13/15 hit@5 on test; README itself says 'treat the gain as a direction'. Needs a held-out set built from real plans (DECISION_architecture.md test-set rule; analysis/testset/).

- **AI-04 Placement puts objects inside voids: a shrub was placed in the lift shaft**  
  severity: major | status: open | source: ours  
  Evidence: User report (latest session). Placement does not exclude shafts/voids/openings.

- **AI-05 AI's Python regrouping detached a door from its host wall**  
  severity: major | status: open | source: ours  
  Evidence: memory project_ai_cad_pipeline.md (2026-12-05): 'Real damage was one door losing its host via the AI's Python regrouping.' No guard for raw fcad python on BIM hosts noted.

- **AI-06 Very long AI turns on a furnished G+3 apartment**  
  severity: major | status: open | source: ours  
  Evidence: humantest/runs/e2e_full_2311/e2e.log: 18 messages in 91 min; r16 973 s, r05 548 s, r17 552 s, r09 525 s, r12 509 s. e2e_human_20261204/turns.log: r03 516 s, r04 640 s.

- **AI-07 AI builds everything in one go instead of step by step (one floor at a time, ask per room, region norms)**  
  severity: major | status: fixed-unverified | source: ours  
  Evidence: memory project_ai_cad_ai_behaviour_wishes.md: written into playbooks 2026-12-04 night (plan.md step 0, design_interiors step 0, brief step 0); playbooks are uncommitted modifications (REPO-01). Not yet re-tested with a client run.

- **AI-08 Checker reported '5 lift doors don't cut' (false alarm: subvolume without host ran into the opposite wall)**  
  severity: minor | status: fixed-unverified | source: ours  
  Evidence: memory project_ai_cad_pipeline.md 2026-12-05; tests/test_lift_doors.py (untracked).

## Tools and BIM correctness

- **BIM-04 Unit typo ('1 metre', '1 m 5 s') segfaults FreeCAD (#34752)**  
  severity: blocker | status: fixed-unverified | source: freecad-core (we fix)  
  Evidence: qa finding bim-2: mitigated (aibridge/guards.py on focused quantity fields; Draft safe_quantity; our parsers); the C++ parser still crashes if called directly.

- **BIM-01 Lift pit does not cut the ground/slab**  
  severity: major | status: open | source: ours  
  Evidence: User report (latest session).

- **BIM-02 BIM windows/doors fail to cut hosts in clones, arrays, links, second walls, or after a wall base edit**  
  severity: major | status: open | source: freecad-core (we fix)  
  Evidence: Upstream open: #21628 (no hole in cloned wall), #20979 (array of windows), #27666 (hole depth through second wall), #21439 (not recalculated after wall base-line edit, 43 comments), #28139 closed (Arch_Add/Remove on Window links). Relevant because our models use many App::Link (E2E_House 711 links, Villa_final 3,865).

- **BIM-03 Units parser (C++): negative feet-inches, 10'-6", fractions, '1,200 mm' as 1.2, 'm²' dropped, tiny values shown as bare 0**  
  severity: major | status: open | source: freecad-core (we fix)  
  Evidence: qa findings bim-1 (P1, #21495), bim-3, bim-4, bim-31, bim-32, bim-37: 'not fixed: C++ QuantityParser/Lexer'. Our own parser aibridge/units.py handles sign and comma (fixed), so the AI path is safe; GUI fields are not.

- **BIM-05 DXF export loses content: Draft texts/dims/points dropped, layers = object labels, TechDraw page DXF drops BIM section views**  
  severity: major | status: open | source: freecad-core (we fix)  
  Evidence: qa findings bim-23 (#30675), bim-34, bim-22: C++ Import.writeDXFObject / TechDraw writeDXFPage.

- **BIM-06 OBJ import fan-triangulates concave polygons (open meshes, wrong volume)**  
  severity: major | status: open | source: freecad-core (we fix)  
  Evidence: qa finding bim-20 (C++ Mesh ReaderOBJ). Matters for OBJ assets in the library.

- **BIM-07 IFC export: subtraction holes missing (#30614) and App::Link objects missing (#32883)**  
  severity: major | status: open | source: freecad-core (we fix)  
  Evidence: freecad-issues/triage_2026-12-02.md P2; not in fix/python-bugs commit 23ed4af. Repeated storeys are expanded on IFC export (aibridge b48c359), other links are not confirmed.

- **BIM-10 TechDraw crashes: deleting a page with dimensions (#33799), PDF export of a never-opened page (#33798)**  
  severity: major | status: open | source: freecad-core (we fix)  
  Evidence: triage P2: C++ root, mitigation only in our page tools (delete bottom-up, open page before export).

- **BIM-08 Document Recovery says 'Original file corrupted' for a file that opens fine**  
  severity: minor | status: open | source: freecad-core (we fix)  
  Evidence: qa finding gui-8.

- **BIM-09 Python-side upstream fixes applied locally (#27982 door freeze, #32483 level host, #18727, #34380, #33854 legacy IFC, #31879, #32130, #27647, #34731, #24880, #31637, #30773, #26248 ...)**  
  severity: major | status: fixed | source: freecad-core (we fix)  
  Evidence: freecad-src branch fix/python-bugs: 23ed4af, 425573a, b82ae3a, 801dd55; qa/BUGS.md (126 of 140 findings fixed).

## Library and assets

- **LIB-01 Asset library is 22 GB against the ~18 GB budget**  
  severity: major | status: open | source: ours  
  Evidence: du -sh ~/workarea/ai-cad/library = 22G: polyhaven 8.1G, ambientcg 7.2G, github 2.6G, freecad-library 2.2G, people 812M, bd_warehouse 810M, kicad 586M, catalog.sqlite 31M. Budget from memory project_ai_cad_architecture_decisions.md.

- **LIB-02 MakeHuman people: logos on t-shirts and marks at jeans hems**  
  severity: major | status: open | source: ours  
  Evidence: User report (latest session). People made by library/tools/makehuman_people.py (memory feedback_no_bare_human_figures.md); renders go to clients and family.

- **LIB-03 Placed mesh assets are embedded in full in the .FCStd, once per placement**  
  severity: major | status: open | source: ours  
  Evidence: Measured: humantest/runs/e2e_new_0101/seed_E2E_House.FCStd has 5 Mesh::Feature (Body030-034) = 5.48 MB of 10.61 MB zipped (52%); MeshKernel3.bms and MeshKernel4.bms are both 2,606,048 bytes (same person stored twice). See PERF-04.

## Rendering (Blender)

- **RND-01 Blender render looks unrelated to the model**  
  severity: major | status: open | source: ours  
  Evidence: User report (latest session). Export runs in the worker since 2026-12-05 (memory project_ai_cad_pipeline.md); render.py has uncommitted changes.

- **RND-02 First Cycles render compiles Metal shaders for ~3 min**  
  severity: minor | status: open | source: blender (we fix)  
  Evidence: memory project_ai_cad_addons_kb.md: first render ~3 min, later 5-20 s.

- **RND-03 Cycles live viewport pinned the GPU while the user worked**  
  severity: major | status: fixed | source: ours  
  Evidence: memory project_ai_cad_interior_expectations.md: switched to EEVEE.

## Performance, memory and file size

- **PERF-01 Undo stack holds ~70 MB per AI step on a G+3 building; the window keeps 50 steps (~3.5 GB worst case)**  
  severity: blocker | status: open | source: ours  
  Evidence: InitGui.py:76-80 forces BaseApp/Preferences/Document MaxUndoSize = 50 into the user's cfg on every start. memory project_ai_cad_pipeline.md: ~70 MB per step on the G+3 because storey shapes are copied per transaction; worker kept to 10 steps; MaxUndoSize is GUI-only (freecadcmd ignores it). 50 x 70 MB = 3.5 GB (arithmetic, not a measurement). Upstream: MaxUndoSize exists (src/Gui/Document.cpp); no upstream issue ties RAM to the undo stack.

- **PERF-02 Memory grows through a session and passes the 3.5 GB target**  
  severity: blocker | status: open | source: ours  
  Evidence: e2e_full_2311/e2e.log (18 messages, 2,673 objects): window RSS 1,133 -> 3,179 MB, worker 1,079 -> 4,758 MB (~7.9 GB together). e2e_human_20261204/rss_r07.txt (before the worker split): 5.80 -> 7.07 GB during r07. Target: fully furnished 3-storey under ~3.5 GB FreeCAD RSS on a 16 GB laptop (memory feedback_ai_cad_quality_over_speed.md). Upstream suspects: #33926 (geometry accumulates on every recompute), #19066 (PySide6 object leak, BIM named), #29376 (slowdown after 5-30 min).

- **PERF-03 Storey/site merged shapes dominate the file (and each undo step)**  
  severity: major | status: open | source: ours  
  Evidence: Measured: E2E_House.FCStd (e2e_full_2311, 2,673 objects): 6 BuildingPart shapes = 2.46 MB of 3.60 MB zipped brep (68%), 34.3 MB raw; the same in e2e_people_0759 (34.5 MB raw). These merged shapes repeat child geometry already stored per object. Ties to PERF-01 (storey shapes copied per transaction).

- **PERF-04 FCStd size grows with each placed person/asset (meshes stored inline)**  
  severity: major | status: open | source: ours  
  Evidence: e2e_people_0759: start model pipe/model_33661.FCStd 5.78 MB -> 7.77 MB after 3 messages; 28 mesh entries = 1.92 MB zipped (27%). e2e_new_0101 seed: 11.27 MB, meshes 52%. Same mesh is not shared (LIB-03).

- **PERF-08 Open/re-open and RSS cost of the add-ons + our UI**  
  severity: major | status: open | source: ours+addon  
  Evidence: analysis/RUNTIME_REWORK.md: RSS after re-opening the 5,001-object house 4.43 GB vs 3.69 GB plain build (add-ons alone 3.9 GB); open 7.5-7.7 s, re-open 13.2-18.9 s; snap per mouse move 87-103 ms vs 72-74 ms plain (not profiled yet, bench_ai/rt_profile.py ready).

- **PERF-05 Document.xml / GuiDocument.xml and per-object colour files are large**  
  severity: minor | status: open | source: ours + freecad-core  
  Evidence: Raw XML: E2E_House 11.7 + 9.0 MB; Villa_final 41.4 + 26.8 MB (1.41 + 0.35 MB zipped). bench House.FCStd: 13,139 extension-less entries (ShapeAppearance 4,667, PointColorArray 4,115, LineColorArray 4,115) = 0.24 MB zipped but 17,670 zip entries in total, slowing save/open.

- **PERF-06 Recovery/autosave copies are ~50% bigger than a normal save (binary shapes, weaker compression)**  
  severity: minor | status: open | source: freecad-core (we fix)  
  Evidence: houses/Villa_AI_recovered_2113.FCStd 10.9 MB (2,408 .Shape.bin = 5.38 MB zipped; Document.xml 2.37 MB zipped) vs houses/Villa_final.FCStd 7.9 MB (2,408 .brp = 3.72 MB; Document.xml 1.41 MB) for the same 41.4 MB raw Document.xml.

- **PERF-07 Sidecar history and backups pile up next to documents**  
  severity: minor | status: open | source: ours  
  Evidence: replay.py keeps history outside the .FCStd (replay.py:156 '<name>.aireplay', :236 a 640x400 thumbnail per step); nothing is stored inside the document. Sizes: e2e_full pipe model_31539.aireplay 11.0 MB (236 steps), Villa_rebuilt.aireplay 6.0 MB (533 PNGs), DesignerHouse 8.0 MB. 29 .FCBak files = 128 MB under houses/, humantest/, chat/, replays/.

- **PERF-09 Idle polling timers, app-wide filters, full-model validity scan, IfcOpenShell start-up freeze**  
  severity: major | status: fixed | source: ours  
  Evidence: analysis/RUNTIME_AUDIT.md + RUNTIME_REWORK.md: idle CPU with 500 selected 17.7% -> 3.0%; start-up settle 13.7 s -> 3.0 s; first AI call after open 12-13 s -> 60 ms (commit b48c359).

## Stability and freezes

- **STAB-01 App gets stuck with high memory on long sessions**  
  severity: blocker | status: open | source: ours  
  Evidence: User report. e2e_human_20261204/turns.log stops at 'r07 start RSS 5660 MB' with no finish line while rss_r07.txt climbs to 7.07 GB. See PERF-01/02.

- **STAB-05 Notification popup self-deadlock when Qt warns during popup creation**  
  severity: blocker | status: fixed-unverified | source: freecad-core (we fix)  
  Evidence: qa finding gui-35 (P1): mitigated by muting qt.qpa warnings (InitGui.py:74-75) and turning floating popups off; C++ fix needed upstream.

- **STAB-02 Window still pauses 2.5-13 s around AI turns (requirement: no freeze)**  
  severity: major | status: open | source: ours  
  Evidence: e2e_full_2311/e2e.log: longest window pause 8.57 s (r01), then 2.48-2.82 s on every message r06-r18; e2e_new_0101: 13.02 s at the start of n01, 3.1-3.4 s on n02-n04; e2e_people_0759: 2.71 s, 2.53 s. In-turn meter peaks 1.52 s (e2e_full r13) and 1.43 s (chat/pipe/meter.log 2026-12-04 22:02). Requirement in memory project_ai_cad_pipeline.md.

- **STAB-03 Unpacked Draft/BIM view providers raise AttributeErrors (helpers never attached)**  
  severity: major | status: fixed-unverified | source: ours  
  Evidence: e2e_full_2311/fc.out: 7,311 tracebacks (_ViewProviderSite.Object 5,566; ViewProviderBuildingPart bbox/mat/dst 1,322; ViewProviderText 268; _ViewProviderWall.fset 90; ViewProviderWire.Object 65). Fixed 2026-12-05 per memory, but later runs still log 18-22: ViewProviderText text_wld/font/mattext x6 (view_text.py:110) and ViewProviderWire.Object x4 (view_base.py:286) in e2e_new_0101 and e2e_people_0759.

- **STAB-04 e2e people run stopped after 3 of 4 messages with no error logged**  
  severity: major | status: open | source: ours  
  Evidence: humantest/runs/e2e_people_0759/e2e.log ends at p03 (08:06:12), no p04 and no 'ALL DONE'; fc.out tail shows only the ViewProviderWire traceback.

- **STAB-06 macOS Qt 6.8.3 crashes: QMacAccessibilityElement dealloc SIGSEGV on 1.1.4**  
  severity: major | status: open | source: freecad-core (we fix)  
  Evidence: #34140 (open), #34546 (crash during sketch plane selection with GUI automation; relevant to rec-kit/accessibility-driven tests), #30720 (closed, crash on launch, macOS 26).

- **STAB-07 Std_Expressions.isActive() before its button exists crashes FreeCAD**  
  severity: major | status: open | source: freecad-core (we fix)  
  Evidence: inventory GUI run 2026-12-06 died here; ~/Library/Logs/DiagnosticReports/freecad-2026-12-06-080208.ips.

## Code state

- **REPO-01 The worker pipeline, asset tools and all work since 2026-12-04 17:23 are not committed**  
  severity: blocker | status: open | source: ours  
  Evidence: ~/workarea/ai-cad/aibridge: last commit b48c359. git status: 38 tracked files modified (+1,399/-182) and untracked pipeline.py, worker_boot.py, opening.py, bimfast.py, resources.py, tools/assets.py, tools/window.py, tools/spec.py, tools/playbook.py, tools/science.py, tools/mech_lib.py, tools/kicad_backend.py, BUILD_BRIEF.md, prompts/, 13 test files. The 2026-12-04 push to Customized-FreeCAD cannot contain them.

- **REPO-02 FreeCAD patches made on upstream main, never tested on the 1.1.4 tag**  
  severity: major | status: open | source: ours  
  Evidence: Customized-FreeCAD/freecad-patches (4 patches, 80 files), base b2f7b0e; applied in place in the app (62/70 files sampled); cpp/FreeCAD/.git points to an unmounted drive.

- **REPO-03 prompts/SYSTEM_PROMPT_2026-12-05.md is not used by any code**  
  severity: minor | status: open | source: ours  
  Evidence: no reference in aibridge; the live prompt is chat.py PROMPT + playbooks/core.md, so edits must go there.

## Missing features

- **FEAT-01 Colour/palette button in the UI**  
  severity: major | status: open | source: ours  
  Evidence: User request. The AI tool 'palette' exists (ai_tools.csv, module finish) but there is no button or picker for the user.

- **FEAT-02 Cost tracking: $ per message and per day**  
  severity: major | status: open | source: ours  
  Evidence: User request. claude -p result events carry total_cost_usd; chat.py reads usage for token counts (chat.py:505-509) but never reads or shows cost (no 'total_cost_usd' anywhere in aibridge).

- **FEAT-03 Avatar walkthrough (walk, sit, stand)**  
  severity: major | status: open | source: ours  
  Evidence: User request. Walk inside is a camera only (view3d.py Walk); 'walkthrough' renders a Blender camera path video (ai_tools.csv).

- **FEAT-04 Room 360 view in the app**  
  severity: major | status: open | source: ours  
  Evidence: User request. 'panorama' exists as an AI tool (Blender Cycles equirectangular image, ai_tools.csv) but there is no in-app 360 viewer or button.

- **FEAT-05 Thin coverage of FreeCAD by AI tools**  
  severity: minor | status: open | source: ours  
  Evidence: analysis/knowledge_coverage.md: 115 of 1,788 GUI commands covered by a tool; tools create 110 of 802 object types, dedicated edit for 53, 81 editable only via generic setters.

- **FEAT-06 Tool gaps from TOOL_GAPS.md / TOOL_GAPS_2.md (camera, selection, set_many, push_pull, bylaw/vastu, entourage, PCB route/DRC/Gerber...)**  
  severity: major | status: fixed | source: ours  
  Evidence: Built in aibridge 7a764c0 (73 -> 190 tools) and f5bb000 (190 -> 318); 367 registered today (inventory ai_tools.csv).

## Add-ons

- **ADD-01 LCInterlocking: Qt6/PySide6 StandardButton TypeError**  
  severity: major | status: open | source: add-on (we fix)  
  Evidence: https://github.com/execuc/LCInterlocking/issues/75 and #78 (open): int(QDialogButtonBox.Ok | Cancel) raises in panel/treepanel.py on 1.1.

- **ADD-02 FrameForge 0.2.0: migration of old models fails on 1.1**  
  severity: major | status: open | source: add-on (we fix)  
  Evidence: lukh/frameforge #119 (open).

- **ADD-03 Gridfinity: recompute fails on FreeCAD 1.1**  
  severity: major | status: open | source: add-on (we fix)  
  Evidence: Stu142/FreeCAD-Gridfinity-Workbench #152 (open): geo element version change, then a Python exception.

- **ADD-04 Curves: workbench fails to open ('Part' has no attribute 'Surface') on 1.1.3**  
  severity: minor | status: open | source: add-on (we fix)  
  Evidence: tomate44/CurvesWB #186 (closed): fixed upstream; installed version not checked.

- **ADD-05 fasteners: StandardButton '+' operand error**  
  severity: minor | status: open | source: add-on (we fix)  
  Evidence: shaise/FreeCAD_FastenersWB #388 (open), FSChangeParams.py getStandardButtons; same enum pattern as ADD-01.

- **ADD-06 freecad.gears: crash opening a project on 1.1.0**  
  severity: minor | status: open | source: add-on (we fix)  
  Evidence: looooo/freecad.gears #228 (closed).

- **ADD-07 Silk: install on 1.1-dev / not listed in Addon Manager**  
  severity: minor | status: open | source: add-on (we fix)  
  Evidence: Silk #37 (closed), #42 (open).

- **ADD-08 KiCadStepUp and Manipulator segfault in an offscreen session**  
  severity: minor | status: open | source: add-on (we fix)  
  Evidence: memory project_ai_cad_addons_kb.md (KB build needs KB_WINDOWED=1). KiCadStepUp also registers 23 demo files as commands (COMMANDS_SUMMARY.md).

- **ADD-09 pcb add-on installs session-wide document + selection observers once imported**  
  severity: minor | status: open | source: add-on (we fix)  
  Evidence: analysis/RUNTIME_AUDIT.md third-party table.

- **ADD-10 Set-aside add-ons: DFM (needs OCP), Rocket (needs CfdOF), Optics (examples module clashes with Cables), Render (venv build fails)**  
  severity: minor | status: open | source: add-on (we fix)  
  Evidence: memory project_ai_cad_addons_kb.md; ~/workarea/ai-cad/removed_addons. HistoryWorkbench repo not found in the addon index (not checked). No 1.1/Qt6 breakage found for: 3D_Printing_Tools, Cables, CurvedShapes, Defeaturing, ExplodedAssembly, lattice2, Manipulator, Reinforcement, ThreadProfile, dodo, kicadStepUpMod, pcb, sheetmetal, symbols_library; A2plus #661 is a perf report; woodworking #105 (Qt6 primaryScreen None) closed.

## FreeCAD core bugs we fix in our build (not covered above)

- **UP-03 Memory leak regression (#19274): port the fix into our build**  
  severity: major | status: open | source: freecad-core (we fix)  
  Evidence: https://github.com/FreeCAD/FreeCAD/issues/19274 (closed, milestone 26.3).

- **UP-01 macOS 3D view rendering: blank 3D on Sequoia 15.8.2 (#33624, fixed 26.3), MDI views overlap on arm64 (#33658), HiDPI axis labels tiny (#23741)**  
  severity: minor | status: open | source: freecad-core (we fix)  
  Evidence: https://github.com/FreeCAD/FreeCAD/issues/33624, /33658, /23741; also #15400 transparent items (fixed 1.1), #13048 black view (closed).

- **UP-02 macOS freezes: on wake from sleep (#26144), 100% CPU with PartDesign Draft (#27250), Cmd+Q freeze (#21167, closed)**  
  severity: minor | status: open | source: freecad-core (we fix)  
  Evidence: https://github.com/FreeCAD/FreeCAD/issues/26144, /27250, /21167.

- **UP-04 Element-map data explodes file size and RAM with Refine on (82 MB file -> 7.8 GB unzipped)**  
  severity: minor | status: open | source: freecad-core (we fix)  
  Evidence: https://github.com/FreeCAD/FreeCAD/issues/34538 (open). Our files: elementmap .Shape.Map.txt is 2-15% of zipped size (E2E_House 0.78 MB, 15%).

- **UP-05 Finder 'Open With' only opens .FCStd**  
  severity: minor | status: open | source: freecad-core (we fix)  
  Evidence: #34675 (triage P2): Info.plist CFBundleDocumentTypes.

- **UP-06 Wall 'Move Base' not applied when Placement is edited directly**  
  severity: minor | status: open | source: freecad-core (we fix)  
  Evidence: #21958 (triage P2); not in fix/python-bugs commits.

- **UP-07 Part_PickCurveNet icon points at missing 'Test1' (Cannot find icon)**  
  severity: minor | status: open | source: freecad-core (we fix)  
  Evidence: inventory COMMANDS_SUMMARY.md 'Broken icon: 1'.

## Found while writing the cadkg code map (2026-12-06)

- **KG-01 Test scripts always exit 0; failures only visible as printed FAIL**  
  severity: major | status: open | source: ours  
  Evidence: cadkg aibridge/tests write-up; test_kb and gui_* call os._exit(0).

- **KG-02 test_core.py:55 check passes whenever width != 500 (and/or precedence)**  
  severity: minor | status: open | source: ours  
  Evidence: Verified line 55.

- **KG-03 Mirror/Stairs/Section commit the undo step on error, leaving half-built objects**  
  severity: major | status: open | source: ours  
  Evidence: cadkg AutoCADFeel write-up (commitTransaction in finally).

- **KG-04 Mirror turns BIM walls/windows into plain shapes; ignores global placement**  
  severity: major | status: open | source: ours  
  Evidence: cadkg AutoCADFeel write-up.

- **KG-05 prefs.top_up resets unit schema 6 each start; ribbon Stairs/Section run different commands than ST/SE**  
  severity: minor | status: open | source: ours  
  Evidence: cadkg AutoCADFeel write-up.

- **KG-06 ifc_export reports verified:True without comparing storeys; stale file passes the written check**  
  severity: major | status: open | source: ours  
  Evidence: cadkg aibridge tools write-up (storey.ifc_export).

- **KG-07 array returns truncated ids (>8 copies), so replay never renames middle copies**  
  severity: major | status: open | source: ours  
  Evidence: cadkg aibridge tools write-up.

- **KG-08 reference.sqlite (154 MB) is built but never read**  
  severity: minor | status: open | source: ours  
  Evidence: Verified: no reference in aibridge/AIBridge.

- **KG-09 KB build hard-codes this Mac's paths**  
  severity: minor | status: open | source: ours  
  Evidence: cadkg aibridge/kb write-up.

- **KG-10 GeoFeatureGroup cycle guard inserts this instead of group; MappedName over-reads one byte; EXTENSION_PROXY_ONEARG sets item 0 of empty tuple**  
  severity: major | status: open | source: freecad-core  
  Evidence: cadkg App parts 3-4 write-ups; GeoFeatureGroupExtension.cpp:127 verified.

- **KG-11 Restore allowlist accepts any already-imported module (crafted FCStd)**  
  severity: major | status: open | source: freecad-core  
  Evidence: cadkg App part 5 write-up (isAllowedModule).

- **KG-12 PersistencePy.restoreContent never releases its Py_buffer: every object the window unpacks from the worker pins its bytearray forever**  
  severity: blocker | status: open | source: freecad-core  
  Evidence: Verified: freecad/Base/PersistencePyImp.cpp:133-155 has PyObject_GetBuffer and no PyBuffer_Release on any path; aibridge/pipeline.py:301 and :311 call restoreContent(bytearray(...)) for each object and view object. Likely part of PERF-02 window RAM growth. Fix in our build: release the buffer (and on error paths).

- **KG-13 attach_containers matches exact view-provider class names: restored BSpline/BezCurve/Fillet wires, Labels and Dimensions are never re-attached in the window**  
  severity: major | status: open | source: ours  
  Evidence: Verified pipeline.py:220-239 (_ATTACHED keyed by type(p).__name__). cadkg Draft draftviewproviders write-up.

- **KG-14 Merge Layer Duplicates strips trailing digits, so 'Floor 1' and 'Floor 2' get merged**  
  severity: major | status: open | source: freecad-core  
  Evidence: cadkg Draft draftviewproviders write-up, view_layer.py:604-632.

- **KG-15 3DS import broken on Python 3 (__metaclass__, numpy.int)**  
  severity: major | status: open | source: freecad-core  
  Evidence: cadkg BIM Dice3DS write-up; reproduced with app's bundled Python.

- **KG-16 DraftGeomUtils offset(circle) returns None with trim off (used by ArchRoof eaves); tangent mode of Arc/Circle/Polygon raises AttributeError**  
  severity: major | status: open | source: freecad-core  
  Evidence: cadkg draftgeoutils/draftguitools write-ups; run in freecadcmd 1.1.4.

- **KG-17 Sprocket teeth 2..N have the rising-flank line and E-arc swapped vs tooth 1; also used by our drive_part sprocket**  
  severity: major | status: open | source: freecad-core  
  Evidence: Verified fcsprocket/sprocket.py:102-104 (arc p6 E, line p7) vs :117-119 (line p6, arc p7 E). Outline still closes, so no error. aibridge tools/parts2.py:2280-2282 uses it.

- **KG-18 STEP assets placed by the AI lose their colours: Import.insert returns face colours as a list (headless) and tools/assets.py ignores it; STEP exports in elec_io/elec2/parts2 also carry no colour**  
  severity: major | status: open | source: ours + freecad-core  
  Evidence: Verified aibridge tools/assets.py:214 calls Import.insert(path, d.Name) and discards the result. cadkg Import write-up (App part 1/2). Also verified: Import/Gui/ImportOCAFGui.cpp:106-115 applyElementColors is a stub ((void)colors), so per-face STEP colours are dropped on GUI import too.

- **KG-19 finish/paint/palette set ViewObject colours only and never touch FreeCAD Materials (ShapeMaterial), so finishes aren't real materials (no Blender/IFC/BOM material data); edit tool can't set PropertyMaterial (passes RGB tuple)**  
  severity: major | status: open | source: ours  
  Evidence: Verified: tools/finish.py has no ShapeMaterial/MaterialManager use (only mfg/partdesign/query do). cadkg Material App write-up. Relevant to the planned colour/palette button.

- **KG-20 asset_place loads proxy OBJs with Mesh.Mesh and never checks for an empty mesh: an unparsable proxy places an invisible empty part with no error**  
  severity: minor | status: open | source: ours  
  Evidence: Verified tools/assets.py:151 builds Mesh.Mesh(f) with no CountFacets check (mfg.py does check). cadkg Mesh App write-up: Mesh.Mesh returns empty without raising on a bad OBJ.

- **KG-21 Cmd+Shift+A is bound twice: our AI panel toggle and A2plus 'import part' both claim Ctrl+Shift+A**  
  severity: major | status: open | source: ours + add-on  
  Evidence: Verified aibridge chat.py:1042 setShortcut('Ctrl+Shift+A'); A2plus a2p_importpart.py:436 'Accel': 'Ctrl+Shift+A'. Ambiguous shortcuts in Qt fire neither or the wrong one.

- **KG-22 Recipe cables_wire_box gives the wrong box: makeCableBox applies the default preset over the passed dimensions unless preset='Customized'; Cables command cards are labelled workbench 'Core'**  
  severity: minor | status: open | source: ours  
  Evidence: cadkg addons/Cables/freecad write-up (probed in freecadcmd 1.1.4). Recipe in aibridge kb recipes_eng.py.

- **KG-23 Opening an untrusted .FCStd can run code: LCInterlocking rebuilds saved parameter lists with eval() on file text; FreeCAD's restore allowlist also accepts any already-imported module (see KG-11)**  
  severity: major | status: open | source: add-on + freecad-core  
  Evidence: cadkg addons/LCInterlocking/panel write-up (propertieslist.py:37).

- **KG-24 rebar stirrups come out tighter than asked (add-on spreads count over full length ignoring cover: 200 mm on 3000 mm gave 16 at ~194 mm); bbs mixes cut-length rules (add-on bars full centreline, rebar_slab_footing bars with bend deductions)**  
  severity: major | status: open | source: ours + add-on  
  Evidence: cadkg addons/Reinforcement write-up, probed in freecadcmd 1.1.4; aibridge tools/mfg.py:1937-2016 rebar, tools/bim2.py bbs.

- **KG-25 Helical gear pairs placed ~6% too far apart (at 20 deg): our gear/gear_pair/gear_edit use pitch d = m*z/cos(helix) but freecad.gears treats module as transverse (d=m*z) unless properties_from_tool=True**  
  severity: major | status: open | source: ours  
  Evidence: Verified: aibridge tools/mfg.py:576 and :596, edit.py:1556 divide by cos(helix); addon involutegear.py:71 properties_from_tool=False and :191 'else it's the transverse module'.

- **KG-26 gear bore ignored for bevel and rack (summary still says bore); gear_edit crashes on timing pulleys (no module) and bevel helix (called beta); KB names nonexistent freecad.gears.rackgear**  
  severity: minor | status: open | source: ours  
  Evidence: cadkg freecad.gears write-up (read, not run).

- **KG-27 Custom fastener names are lost: Fasteners rewrites Label on every recompute, so aibridge fastener/hardware names revert after any parameter change; Fasteners BOM picks handler by object name and misreads aibridge 'Fastener' objects**  
  severity: minor | status: open | source: ours + add-on  
  Evidence: cadkg addons/fasteners write-up; label rewrite confirmed in freecadcmd 1.1.4.

- **KG-28 sheet_metal results depend on user.cfg: SheetMetal features load the user's last task-panel choices (bend type, K-factor, hem type) from preferences on creation; flat/open hem ignores radius (our default hem); Unfold sketch fails headless if bend labels on**  
  severity: minor | status: open | source: ours + add-on  
  Evidence: cadkg addons/sheetmetal write-up, probed in freecadcmd 1.1.4.

- **KG-29 pcb add-on folder on sys.path shadows FreeCAD's own OpenSCAD2Dgeom.py and puts its bundled SQLAlchemy 1.3.21 first; same class of problem as FrameForge's profile.py (which AIBridge already strips)**  
  severity: major | status: open | source: add-on  
  Evidence: cadkg addons/pcb write-up; file present in installed pcb add-on. Fix: strip/rename like the FrameForge fix in AIBridge InitGui.

