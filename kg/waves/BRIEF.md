# cadkg module write-up brief (v2: file-by-file depth)

You write the knowledge-graph write-up for a few modules of our customized FreeCAD ("ai-cad"). Our own tool is `cadkg`
in ~/workarea/ai-cad/kg (not Sage: never run `sage`, never use Google/Gemini). Read-only toward source code.

For each module:
1. `cd ~/workarea/ai-cad/kg && ./cadkg module "<name>"` lists its files, classes, graph facts and patched files.
   `./cadkg neighbors|path|subgraph <symbol>` and `./cadkg search` trace links to other modules. Source paths are
   relative to ~/workarea/ai-cad/kg/src/.
2. Read every file of the module, surgically: outline with `grep -n` (classes, defs, signals, commands), then read the
   key functions by line range. Small headers and `__init__`/`Init.py` files still get read.
3. Write `data/modules/<slug>.md` (slug: `.venv/bin/python -c "from cadkg_lib.build import slug;print(slug('<name>'))"`).
   If the file already exists, keep what is right and correct or extend it; do not lose correct content.
   Structure:
   - `## Architecture Overview`: what the module does for a user of the app and how its parts fit, plus a mermaid
     diagram.
   - `### <feature group>`, then **one `#### \`file.ext\`` heading per file** (a .h/.cpp pair or a *Py.xml/*PyImp.cpp
     trio may share one heading listing every filename in backticks). Under each heading:
     - **Purpose**
     - **Key logic**: the main classes and functions, what they actually do, with names
     - **Dependencies**: includes/imports that matter, and who calls it
     - **Data flow**: inputs, then steps, then outputs/side effects
     - **Pitfalls** (only real ones, seen in the code)
   - `### Links to other modules` and `### Pitfalls / bugs noticed`.
   Every claim carries `[src: path:line-range]` from code you read. No filler, no guessed facts. A trivial file
   (empty `__init__.py`, licence header) gets one honest line.
4. Write `data/pending/<slug>.analysis.json` with
   `{module, summary, functionalities[{name,files[],symbols[]}], entries[{type,title,text,tags[],files[]}], sources_read[], measure{}}`.
   Entry types: summary, pattern, data_flow, cross_reference, pitfall, patch_note, structure.
5. Run `.venv/bin/python tools/add_analysis.py --check data/pending/<slug>.analysis.json` and fix the write-up until it
   says all files are covered. Spot-check 3 citations. Do NOT run add_analysis.py without --check, or `cadkg index`;
   the coordinator stores results.

Data-like modules (generated tables, mesh dumps): a structure-only note, and say so.
Report back in 3-6 lines: modules done, notable bugs or surprises.

Do all the work yourself in this one session: do NOT start sub-agents, forks or Task/Agent calls (cost must be measurable per batch).
Running code is optional. If you do run freecadcmd, only this way, from ~/workarea/ai-cad/aibridge:
`/usr/bin/lockf -t 900 .fc_test.lock sh -c 'cp .testcfg/user.cfg.seed .testcfg/user.cfg && <freecadcmd> -u .testcfg/user.cfg <script>'`
with the script in your scratchpad. Never start the FreeCAD GUI, never touch port 47800 or kill processes.
In the shared scratchpad, use a subfolder named after your modules and unique file names; other helpers run at the same time.
Add-on modules ("addons/..."): these are installed add-ons (source under ~/Library/Application Support/FreeCAD/v1-1/Mod). Also note whether they work on FreeCAD 1.1 / Qt6 / Python 3.11+, and what our ai-cad (aibridge tools, AutoCADFeel) uses from them.
