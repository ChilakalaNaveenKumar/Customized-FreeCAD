# cadkg vs Sage KG (measured 2026-12-06)

Sage reference: lifevantage-shopify-apps (Gemini build). cadkg: the 15 FreeCAD/ai-cad modules deepened to v2.

| Measure | Sage | cadkg v2 |
|---|---|---|
| Code map | 1,105 files: 4,640 nodes, 4 classes, 10,012 edges | 7,226 files: 167,880 nodes, 14,421 classes, 737,798 edges |
| Files with their own section in the write-up | ~91% (cited) | 343/343 (100%, enforced by `add_analysis.py --check`) |
| Write-up size per file | 0.72 KB | 1.52 KB |
| `[src: file:line]` citations per file | 3.1 | 8.6 |
| Mermaid diagram per module | all | all |
| Knowledge entries | 174 (no bug/pitfall type) | 306, of which 126 pitfalls |
| AI module routing for questions | Gemini Flash (`smart_search`) | Claude Sonnet via `cadkg ask` (~7 s, ~$0.05) |
| Keyword search | yes | yes (`cadkg search`, SQLite FTS5) |
| Graph traversal | neighbors / path / subgraph | neighbors / path / subgraph |

Still missing in cadkg (state after the 2026-12-06 18:08 rebuild; the three gaps listed here before are closed, see
"Graph gaps closed" at the end):
- C++ overloads are one node per name: a call can land on the wrong overload, and 677 calls to PyCXX's own
  `Py::new_reference_to` land on FreeCAD's overload in Base/SmartPtrPy.cpp.
- No types for `auto` from complex expressions, lambda parameters, subscripts (`v[i].f()`), template parameters:
  8,745 C++ calls with an untyped receiver, 2,862 with a receiver the extractor cannot read.
- Python receivers that are plain parameters (`def f(doc): doc.recompute()`) stay unresolved (65,057 calls); only
  imports, known document factories, stub annotations, local/self assignments and property names give a type.
- Methods on Qt objects handed to Python (PySide) are outside the tree; the graph stops at the C++ function that wraps.
- 12 PyCXX registrations (Gui PyResource, Mod/Cloud) and the PyObjectBase method table are not bound.
- Declaration (header) and definition (.cpp) of a method are two nodes with no edge between them.
- FreeCAD has no git baseline on this machine (its .git points to an unmounted drive): staleness there rests on file times.

## After wave 1 (146 modules, 3,067 files; measured 2026-12-06 evening)

| Measure | Sage | cadkg |
|---|---|---|
| Files with own section | ~91% | 3,067/3,067 (100%) |
| Write-up per file | 0.72 KB | 1.13 KB |
| Citations per file | 3.1 | 5.6 |
| Knowledge entries | 174 | 1,799 (809 pitfalls) |
| Cost | Gemini, ~55 s/module | ~17.7M Claude tokens logged for wave 1 (some early batches used untracked sub-agents) |

## Final (all FreeCAD 1.1.4 + 24 add-ons + our code; 2026-12-06)

| Measure | Sage | cadkg |
|---|---|---|
| Module write-ups | 81 (1,105 files) | 390 (6,666 files); 30 vendored-library modules deliberately skipped (SQLAlchemy, WildMagic4, KDL) |
| Files with own section | ~91% | 6,666/6,666 (100%) |
| Write-up per file | 0.72 KB | 1.28 KB |
| Citations per file | 3.1 | 5.9 |
| Knowledge entries | 174 | 4,265 (1,886 pitfalls, 116 patch notes) |
| Code map | 4,640 nodes / 10,012 edges | 167,880 nodes / 737,798 edges |
| Build cost | Gemini | ~43.0M Claude tokens logged across both waves (early wave-1 batches with sub-agents undercounted) |

## Graph gaps closed (measured 2026-12-06 18:08, same sources +42 files that appeared during the day)

| Measure | Before (08:29 build) | After |
|---|---|---|
| Files / nodes / edges | 7,226 / 167,880 / 737,798 | 7,268 / 174,057 / 773,508 |
| Python<->C++ binding edges (`binds`) | 0 | 4,370: stub method 1,747, getter 849, setter 390, PyCXX method 350, stub class 252, twin class 218, PyCXX module function 199, PyInit 165, PyMethodDef 156, PyCXX class 44 |
| Python-visible API nodes | 0 | 60 modules, 296 classes, 2,097 methods, 849 attributes, 355 functions |
| Python calls landing on a bound API | 0 (some went straight to a same-named C++ node) | 27,970: 16,189 resolved (import chain), 9,083 inferred, 2,698 guessed (unique name) |
| C++ calls resolved / unresolved | 57,757 / 151,807 | 91,027 / 135,685 (11,464 of these are chained-receiver calls the old extractor skipped) |
| Python calls resolved / unresolved | 81,995 / 181,541 | 111,823 / 152,168 (51,080 are Python builtins) |
| All calls unresolved | 333,348 | 287,853 |
| `member_of` unresolved | 7,081 | 1,061 |
| Same short class name merged (`System`) | Wm4 methods hung on GCS::System | split; qualified names on every node |
| Staleness | none | `cadkg stale`; 48 write-ups / 155 files stale, list in waves/stale_2026-12-06.txt |
| Rebuild (build + index, wall) | 30.8 s, 1.13 GB peak | 43.0 s, 1.76 GB peak |
| graph.json / cadkg.sqlite | 189.7 MB / 301.9 MB | 224.1 MB / 348.0 MB |

Checked by hand: 20 random binding edges opened in the source, 0 wrong; 30 random guessed Python edges, 0 wrong after
dropping guesses on Qt-like names (7 of 22 were wrong before). Tests: tests/test_bindings.py (17 chains, 7 call sites),
tests/test_namespaces.py, tests/test_stale.py.
