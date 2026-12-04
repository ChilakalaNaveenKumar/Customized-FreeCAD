# Research: tool strategies for the FreeCAD AI assistant

Date: 2026-12-04. Scope: web research only, no code changed.

## Our baseline (from the 17-message apartment session)

| Metric | Value |
|---|---|
| Prompt size at start of each message | ~50k tokens (tool signatures ~19k, plus per-message help for 5 keyword-ranked tools) |
| Time split | 71% model thinking (~33k output tokens/message), 29% CAD execution |
| Actions | 279 `fcad` tool calls, 192 hand-written FreeCAD Python fallbacks, 43 errors |
| Fallback causes | no spatial-query tools, no edit-existing-object tools, no "repeat floor to other levels" tool |
| Knowledge base | 3,400 cards (commands, API, recipes), BM25, rarely queried by the AI unprompted |

Main takeaway from the research: the biggest cost is **output/thinking tokens, not input tokens**. Most published tool-scaling work targets input tokens. Input fixes (tool search, caching) are cheap and worth doing, but they will not by themselves remove the 71% thinking time. That needs fewer, higher-level, verifiable actions per step (query tools, edit tools, batch/plan execution) and effort control.

Numbers below are the vendor's or authors' own unless marked. "Unverified" means I could not confirm it in a primary source. Any estimate for our system is a hypothesis to be benchmarked, not a measured result.

---

## 1. Large tool sets

| Strategy | What it is | Evidence | Fit for us | Cost / risk |
|---|---|---|---|---|
| **Tool Search Tool + `defer_loading`** (Anthropic API, beta header `advanced-tool-use-2025-11-20`) | Tools are marked deferred. The model sees only a search tool (built-in regex/BM25, or your own embedding search) and loads full definitions on demand. | Anthropic: ~77k to ~8.7k tokens for 50+ MCP tools (85% less). MCP-eval accuracy Opus 4 49%→74%, Opus 4.5 79.5%→88.1%. Recommended when definitions exceed 10k tokens or 10+ tools. They say deferred tools don't break prompt caching. [1] | We are at ~19k tokens of signatures and 318 tools, well past the threshold. | Low effort if we call the API. With `claude -p` we can't set API fields directly (see next row). Risk: the model fails to search for a tool it needs. Mitigate by keeping 10–20 core tools always loaded. |
| **Claude Code MCP tool search (auto)** | Claude Code itself defers MCP tools once their definitions reach 10% of the context window (tunable with `ENABLE_TOOL_SEARCH=auto:N`). [2] | Same mechanism as above. Default-on since about Jan 2026 (secondary sources). | Applies only if `fcad` tools are exposed as **MCP tools**. Today they are CLI commands listed in the system prompt, so they get no deferral. Moving the 318 tools behind a local MCP server would get this for free inside `claude -p`. | Medium effort (MCP wrapper over existing `fcad`). Our 19k is ~10% of a 200k window, so we'd likely need `auto:5` to trigger it. Unverified for our exact setup, so test it. |
| **RAG over tools** (retrieve top-k tool schemas per query) | Embedding or BM25 retrieval of tool descriptions before the call. This is what our "5 tools by keyword" help does. | RAG-MCP: tool-selection accuracy 13.6%→43.1%, prompt tokens down >50% [3]. Gorilla/ToolLLM use retrievers for 16k+ APIs. | Our keyword ranking is a weak form of this. A model-driven search (the model asks) beats pre-selection on the user's message, because needs change mid-task. | Low. Risk: retrieval misses, so keep a fallback of browsing by namespace. |
| **Namespacing / hierarchy** | Prefix tools by domain (`arch_wall_*`, `query_*`, `edit_*`) so search and the model can group them. | Anthropic tool-writing guide recommends it, and says to test prefix vs suffix per model [4]. No numeric study found. | Cheap and helps every other strategy (search hits, browsing). | Very low. |
| **Meta tools / consolidation** (one tool, many sub-actions; or one tool per workflow) | e.g. `edit_object(id, op=move|resize|set_prop)` instead of 30 tools. | Anthropic: consolidate frequent call chains into one tool; a `response_format=concise` option used ~1/3 the tokens in their Slack example [4]. OpenAI: "keep the number of initially available functions small" and evaluate with different counts [5]. The commonly quoted "<20 functions" is **not in OpenAI's own text** (unverified rule of thumb). | Strong fit for the missing edit/query families: a few generic, well-documented tools cover hundreds of cases. | Risk: overloaded schemas get harder to fill correctly. Use `input_examples` (Anthropic: complex parameter accuracy 72%→90% [1]). |
| **Programmatic tool calling / code with tools** (Anthropic PTC, "code execution with MCP", CodeAct) | The model writes a script that calls tools in loops and filters results. Only the final summary goes back into context. | PTC: 43.6k→27.3k tokens (−37%), small accuracy gains [1]. Code-execution-with-MCP example: 150k→2k tokens [6]. CodeAct (ICML 2024): up to 20 points higher success, up to 30% fewer actions across 17 LLMs [7]. | **This is what our model already does on its own** (192 Python fallbacks). The fix is to make it a first-class path: a `fcad` Python module (`from fcad import walls, query, edit`) callable from one script, with the same validation as the CLI, so fallbacks use our safe helpers instead of raw FreeCAD API. | Medium. Risk: arbitrary code inside FreeCAD (BlenderMCP warns the same [8]). Keep undo/transaction wrapping and an allow-list mode. |

**How many tools do models handle?** No clean, current primary curve found. MCP-Bench (28 servers, 250 tools, 20 LLMs) concludes that even top models still struggle with tool selection in noisy, large tool sets and with dependency chains [9]. BFCL v4 has long-context multi-turn subsets but no published accuracy-vs-tool-count curve, and Epoch AI rated BFCL v4 "flawed" (24/50 sampled tasks had defects) [10]. The secondary claim that accuracy falls from 85% at 5 tools to 45% at 20 (from RAG-MCP summaries) is **unverified**. Practical reading: everything points the same way (load fewer, search for the rest), but no benchmark gives a reliable threshold for our model.

## 2. Cutting latency and thinking cost

| Strategy | Evidence | Fit for us | Cost / risk |
|---|---|---|---|
| **Prompt caching** | Cache reads cost 0.1x base input (0.05x on Opus/Sonnet 5.5). Writes 1.25x (5-min TTL) or 2x (1-hour TTL). Up to 4 breakpoints. Order is tools→system→messages, and changing tools invalidates everything after. Docs claim lower TTFT on long prompts but give no number. [11] | Our 50k prefix is ideal **if it is byte-stable**. The per-message "5 tools help" block must come *after* the stable part, or it breaks the cache every message. Messages are often >5 min apart in a design session, so the 1-hour TTL matters. Check `cache_read_input_tokens` in `claude -p --output-format json` output (not checked here). | Near zero. Doesn't touch the 71% thinking time. |
| **Effort / thinking control** | Anthropic `effort` parameter (low/medium/high/xhigh/max) affects all output tokens, thinking included. It is a behavioral signal, not a hard budget. Default is medium on Opus 5.5. [12] | 33k output tokens/message is where the time goes. Run routine steps (place walls from a fixed plan, repeat floors) at low/medium and planning at high. Exact `claude -p` flag/setting for effort is **unverified here**, so check the CLI docs. | Low effort. Risk: quality drop on hard spatial reasoning. Benchmark per message type. User preference is high effort on model calls, so this needs their decision. |
| **Plan then execute** (ReWOO, LLMCompiler) | ReWOO: 5x token efficiency on HotpotQA [13]. LLMCompiler: up to 3.7x latency, 6.7x cost savings vs ReAct [14]. Both are 2023 QA benchmarks, not CAD. | Have the model emit a structured building plan (JSON: levels, rooms, openings, cores) once, then a deterministic executor builds it with no model call per element. Re-plan only on diffs. | Medium. Risk: plan schema too rigid. Needs the edit tools so plan diffs can be applied. |
| **Batching ops per call** | PTC data above. Anthropic's "consolidate workflows" guidance [4]. | `fcad batch <file.json>` or a script path: one call for 40 walls instead of 40 round trips each costing a thinking pass. | Low. |
| **Smaller model for routine steps (routing)** | Haiku is roughly 20–40x cheaper per input token than Opus in the current price table [11]. No CAD-specific study found. | Sub-agent (Haiku/Sonnet) for KB lookup, error triage, verification summaries. Main model for design. | Medium. Risk: hand-off loses context. Do this after 1–3, not first. |

## 3. Compact state and spatial context

- **Query APIs beat state dumps.** MCP4IFC (52 BIM tools over IfcOpenShell/Bonsai) gives compact JSON scene summaries (GUID, class, name, location) plus screenshots. Its own finding mirrors ours: in correct answers, the **code-execution tool was the most used (91 calls)**, needed "for aggregation, counting, and spatial relationships", and indirect/spatial questions scored only ~44% [15]. So missing spatial-query tools cause fallbacks there too.
- **Collapsed scene graph with expand/contract (SayPlan).** The LLM sees a collapsed hierarchy (building → floor → room → object) and expands only what it needs. Up to 82% smaller representation, near-constant tokens during search; a classical planner does the path work [16]. For us: `scene_tree --depth level` and `scene_expand <node>`, with a hierarchy Level → Space/Room → Element.
- **BlenderMCP** uses `get_scene_info` with one line per object and selectable fields plus a `query`/`root` filter, and a `look` render tool [8]. Same pattern.
- **Text2BIM** represents the model *as the generated code* in a persistent interpreter state, so earlier variables stay referable [17].
- **Recommended query tools for us** (derived from the above, not from a benchmark): `levels` (elevation, height, slab thickness per level), `objects_at(level, bbox)`, `relation(a, b)` (gap, overlap, contains, distance, aligned), `room_summary(level)` (spaces, areas, openings), `clearance_check(...)`. All return concise text with stable, human-readable names (Anthropic found readable IDs reduce hallucination [4]).

## 4. CAD / BIM / 3D agents: what they did

| System | Tool design | Editing existing objects | Verification / errors |
|---|---|---|---|
| CAD-Assistant (Mallis et al., 2024–25) [18] | VLLM planner writes code against **FreeCAD Python API** plus a few CAD tools (sketch parameterizer, renderer, cross-section) | Outputs editable CAD code | Renders and cross-sections fed back to the model. Training-free; beats baselines on CAD QA, sketch parameterization, autoconstraining |
| CADCodeVerify (ICLR 2025) [19] | CadQuery code generation | Refines its own code | VLM asks itself yes/no questions about renders and fixes code. GPT-4: ~7.3% lower point-cloud distance, ~5% better success/compile rate (the 5.0 vs 5.5% figure differs between versions) |
| Text2BIM (TUM, 2024–25) [17] | **26 high-level tool functions** chosen from Vectorworks usage logs, Marionette nodes and architects' steps; multi-agent (enhancer, architect, programmer, reviewer); restricted AST interpreter | Code is regenerated, with interpreter state kept between turns; no dedicated edit/query tools visible | Exports IFC, rule checker produces BCF issues with GUIDs, reviewer feeds them back; human asked after 3 failed retries |
| MCP4IFC (2025) [15] | 50+ tools: scene query, predefined element create/edit/delete (returns GUID), code-exec fallback, RAG over IfcOpenShell docs | Has edit tools; Sonnet 4.5 did 8/8 semantic edit tasks via code | Manual checks; geometry generation had unconnected walls and missing openings |
| BlenderMCP [8] | ~12 tools; `execute_blender_code` is the main workhorse | Through code | `look` renders; optional safe mode; warns to save before code runs |
| freecad-mcp (neka-nat) [20] | MCP over FreeCAD RPC; "restricted mode" offers typed CAD ops with Python tools disabled | Not checked in detail | Screenshots or text feedback (from the docs index; details unverified) |
| Zoo Zookeeper / Text-to-CAD [21] | Agent writes **KCL**, a code-first CAD language that is the source of truth | Editing = modify the KCL; separate edit endpoint since 2023 | Keeps sketches top-level so GUI tools can still edit them |
| Autodesk Assistant / Revit MCP [22] | Official Revit Public MCP Server for Revit 2027 is **read-only** at release; write tools are planned. Assistant answers from Autodesk docs | Not yet (write "Trusted-Write" previews are unverified) | Read-only first is their safety choice |
| Text2CAD, CAD-Recode, CAD-Coder [23] | Trained models that output sketch-extrude sequences or CadQuery | Not agentic; not relevant to tool design | Geometric metrics |

Patterns that recur: (a) a small set of high-level typed tools **plus** a code escape hatch. Nobody ships 300 flat tools. (b) Code as the editable source of truth (KCL, Text2BIM, CADCodeVerify). (c) Verification by an **external checker or render**, fed back as specific issues with object IDs. (d) Stable object IDs/names returned on creation so later edits can target them.

Bentley and SketchUp/Rhino AI plugins: searched briefly, nothing with published tool design or numbers found, so not reported.

## 5. Building a complete, verified command knowledge base

| Technique | Evidence | Application |
|---|---|---|
| Auto-refine tool docs by execution (DRAFT, ICLR 2025) | LLM explores each tool with varied inputs, observes results, rewrites the doc; refined docs transfer across models [24] | For each of the 2,153 FreeCAD commands and 318 `fcad` tools: generate a call, run it headless in FreeCAD, record success, error and resulting object types, rewrite the card. Cards that fail are flagged, not shipped |
| Concise, standardized tool instructions (EasyTool, NAACL 2025) | Distilling noisy docs into one standard format cut tokens and improved tool use [25] | One card shape: purpose, args, returns, one working example, common errors. Generate these from source rather than writing by hand |
| Source extraction | Not a paper. FreeCAD commands are registered via `Gui.addCommand` / C++ `DEF_STD_CMD` with `GetResources()` (MenuText, ToolTip); task panels are `.ui` files | Parse command registrations, tooltips and task-panel `.ui` widgets to get each command's parameters. Diff on every FreeCAD version bump to keep the KB in sync |
| Eval-driven tool improvement (Anthropic) | Run realistic tasks, read transcripts, track errors per tool, let Claude refactor tool descriptions [4] | Our 43 errors and 192 fallbacks are exactly this signal. Mine `apartment_chat_audit.json` for the most common fallback snippets and turn the top ones into tools |
| Make the KB a tool the model calls (not just pre-injected help) | Tool search pattern [1]; MCP4IFC's `search_ifc_knowledge` was used in 4/8 edit tasks [15] | Expose `kb_search` as a deferred/searchable tool and mention it in error messages ("no tool for X, try kb_search 'X'"). Hybrid BM25 + embedding retrieval is supported by the tool-search API [1] |

---

## Ranked recommendation (tailored to our numbers)

1. **Close the three fallback gaps with a small set of generic tools** (query: `levels`, `relation`, `objects_at`, `room_summary`; edit: `edit_object` with move/resize/set_property ops on named objects; `copy_level <from> <to...>`). This targets the 192 fallbacks and likely a share of the 43 errors. Evidence: MCP4IFC shows the same fallback cause [15]; Anthropic's consolidation guidance [4]. Effort: medium. Measure: fallback count and errors on a replay of the apartment session.
2. **Make prompt caching certain.** Put the stable prefix first, move the per-message help block to the end, and check `cache_read_input_tokens` per message. Effort: hours. Cuts input cost and TTFT. Won't touch thinking time.
3. **Shrink the always-loaded tool list.** Keep ~15–25 core tools inline. Expose the rest through search, either via an MCP wrapper so Claude Code's tool search defers them (set `auto:N` low enough to trigger at our ~19k) or via a `fcad search` tool returning schemas. Anthropic data suggests both fewer tokens and better selection [1][2].
4. **First-class scripted batching.** Add an importable `fcad` Python API and `fcad batch` so one call can build a floor or apply a plan. This turns today's ad-hoc Python fallbacks into validated, undoable operations. Evidence: CodeAct, PTC [1][7].
5. **Plan → execute → verify loop.** Have the model produce a structured building spec, run it deterministically, and return checker findings (overlaps, gaps, missing openings, stair headroom) keyed by object name, like Text2BIM's IFC/BCF loop [17]. This is where most of the 33k-token thinking should shrink, because the model stops re-deriving geometry in its head. Measure it.
6. **Effort per message type.** Lower effort for routine execution and repeat steps, high for design. Needs the user's sign-off given the standing "high effort" preference.
7. **KB rebuild by execution (DRAFT-style)** and expose `kb_search` as a callable tool referenced from error messages. Larger effort and a long-term payoff.
8. **Routing to a smaller model** for KB lookup and verification summaries. Do this last, once 1–5 have been measured.

Not measured here: every speed or token saving above for *our* system. Benchmark each step on a replay of the 17-message session before quoting numbers.

## Sources

1. Anthropic, Advanced tool use (tool search, PTC, tool use examples): https://www.anthropic.com/engineering/advanced-tool-use
2. Claude Agent SDK, Tool search: https://code.claude.com/docs/en/agent-sdk/tool-search
3. Gan & Sun, RAG-MCP (arXiv 2505.03275): https://arxiv.org/abs/2505.03275
4. Anthropic, Writing effective tools for agents: https://www.anthropic.com/engineering/writing-tools-for-agents
5. OpenAI, Function calling guide: https://developers.openai.com/api/docs/guides/function-calling/index.html
6. Anthropic, Code execution with MCP: https://www.anthropic.com/engineering/code-execution-with-mcp
7. Wang et al., CodeAct (ICML 2024): https://arxiv.org/abs/2402.01030
8. BlenderMCP: https://github.com/ahujasid/blender-mcp
9. MCP-Bench (arXiv 2508.20453): https://arxiv.org/abs/2508.20453
10. BFCL leaderboard: https://gorilla.cs.berkeley.edu/leaderboard.html ; Epoch AI review: https://epoch.ai/benchmarks/berkeley-function-calling-leaderboard/review
11. Claude prompt caching docs: https://platform.claude.com/docs/en/build-with-claude/prompt-caching
12. Claude effort docs: https://platform.claude.com/docs/en/build-with-claude/effort
13. ReWOO (arXiv 2305.18323): https://arxiv.org/abs/2305.18323
14. LLMCompiler (arXiv 2312.04511): https://arxiv.org/abs/2312.04511
15. MCP4IFC (arXiv 2511.05533): https://arxiv.org/html/2511.05533v1
16. SayPlan (CoRL 2023): https://arxiv.org/abs/2307.06135 , https://sayplan.github.io
17. Text2BIM (arXiv 2408.08054): https://arxiv.org/html/2408.08054 , code https://github.com/dcy0577/Text2BIM
18. CAD-Assistant (arXiv 2412.13810): https://arxiv.org/abs/2412.13810
19. CADCodeVerify (ICLR 2025, arXiv 2410.05340): https://arxiv.org/abs/2410.05340
20. freecad-mcp: https://github.com/neka-nat/freecad-mcp
21. Zoo Zookeeper: https://zoo.dev/research/zookeeper , https://zoo.dev/docs/faq
22. Autodesk Revit Public MCP Server: https://www.autodesk.com/blogs/aec/2026/06/17/revit-public-mcp-server/
23. Text2CAD (NeurIPS 2024): https://arxiv.org/abs/2409.17106 ; CAD-Recode: https://arxiv.org/abs/2412.14042 ; CAD-Coder: https://arxiv.org/abs/2505.19713
24. DRAFT (ICLR 2025, arXiv 2410.08197): https://arxiv.org/abs/2410.08197
25. EasyTool (NAACL 2025, arXiv 2401.06201): https://arxiv.org/abs/2401.06201
