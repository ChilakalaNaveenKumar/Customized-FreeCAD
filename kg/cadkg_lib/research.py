"""`cadkg ask`: hand the question and the write-up paths to a Claude agent; it researches the MD files, checks the
source, and answers with exact functions and evidence. Nothing is pre-picked or pre-loaded into the prompt."""
import json
import os
import subprocess
import time
from pathlib import Path

from .build import DATA, KG, slug

ASKS = KG / "asks"

PROMPT = """Question about our customized FreeCAD ("ai-cad": FreeCAD 1.1.4 + 24 add-ons + our AIBridge AI tools + AutoCADFeel):

{q}

Everything already known about this codebase is written down. Research it, then answer.

Where to look (you are in {kg}):
- data/INDEX.md: one line per module: name, write-up path, summary. Start here (Grep it).
- data/modules/<slug>.md: one write-up per module, one `#### \\`file\\`` section per source file (purpose, key
  logic, dependencies, data flow, pitfalls), every claim cited `[src: path:line]`.
- data/entries.jsonl: short facts, one JSON per line (type: summary, pattern, data_flow, cross_reference,
  pitfall, patch_note; fields module, title, text, files). Grep it for bugs and cross-module links.
- `./cadkg neighbors <symbol>` (who calls it / what it calls), `./cadkg path <a> <b>`, `./cadkg search "<words>"`.
- Source code is under src/ (src/freecad = FreeCAD, src/addons = add-ons, src/aibridge and src/addon = ours).

How to work:
1. Grep INDEX.md and the write-ups for the question's words and their synonyms; read the matching sections.
2. Follow the relationships the write-ups name (links to other modules, callers, data flow) until the picture
   is complete; use `./cadkg neighbors` for call chains.
3. Open the cited source lines and confirm each function you will name really exists with those arguments.
4. Prefer our own AI tools (src/aibridge/AIBridge/aibridge/tools, registered with @tool) when one does the job;
   give the FreeCAD/add-on function underneath as well.

Answer format (plain markdown):
- **Answer**: 2-4 sentences.
- **Functions to use**: for each, the exact name, signature/arguments, a one-line call example, `file:line`,
  and whether it works without the FreeCAD window (headless) if the write-up says.
- **How they connect**: the call chain or data flow in order.
- **Known bugs / pitfalls** on this path, with `file:line`.
- **Evidence**: the write-up sections and source lines you read.
- **Not found / unsure**: anything you could not confirm. Never guess a function name.
"""


def write_index():
    """data/INDEX.md: the module list the agent greps instead of receiving it in the prompt."""
    rows = []
    for p in sorted((DATA / "modules").glob("*.json")):
        try:
            m = json.loads(p.read_text())
        except Exception:
            continue
        s = " ".join((m.get("summary") or "").split())[:260]
        rows.append("- %s | data/modules/%s.md | %s" % (m.get("module"), slug(m.get("module", "")), s))
    (DATA / "INDEX.md").write_text("# cadkg module index (%d write-ups)\n\n" % len(rows) + "\n".join(rows) + "\n")
    return len(rows)


def ask(q, model="claude-sonnet-5-5", timeout=1500):
    idx = DATA / "INDEX.md"
    newest = max((p.stat().st_mtime for p in (DATA / "modules").glob("*.json")), default=0)
    if not idx.exists() or idx.stat().st_mtime < newest:
        write_index()
    dirs = [str(Path(os.path.realpath(KG / "src" / d))) for d in ("freecad", "addons", "aibridge")]
    dirs.append(os.path.realpath(KG / "src" / "addon" / "AutoCADFeel"))
    cmd = ["claude", "-p", "--output-format", "json", "--model", model, "--effort", "high",
           "--strict-mcp-config", "--no-session-persistence",
           "--allowedTools", "Read", "Grep", "Glob", "Bash(./cadkg search:*)", "Bash(./cadkg neighbors:*)",
           "Bash(./cadkg path:*)", "Bash(./cadkg subgraph:*)", "Bash(./cadkg module:*)",
           "--disallowedTools", "Edit", "Write", "NotebookEdit", "Agent", "WebFetch", "WebSearch",
           "--add-dir"] + dirs
    t0 = time.time()
    r = subprocess.run(cmd, input=PROMPT.format(q=q, kg=KG), capture_output=True, text=True, timeout=timeout,
                       cwd=str(KG))
    out = json.loads(r.stdout)
    if out.get("is_error"):
        raise RuntimeError(out.get("result") or r.stderr[:400])
    secs, cost = time.time() - t0, out.get("total_cost_usd") or 0
    head = "<!-- cadkg ask | %s | %s | %.0f s | $%.2f | %s turns -->\n# %s\n\n" % (
        time.strftime("%Y-%m-%d %H:%M"), model, secs, cost, out.get("num_turns", "?"), q)
    ASKS.mkdir(exist_ok=True)
    f = ASKS / ("%s_%s.md" % (time.strftime("%Y%m%d_%H%M%S"), slug(q)[:60]))
    f.write_text(head + out["result"] + "\n")
    print(out["result"])
    print("\n-- %.0f s, $%.2f, saved %s" % (secs, cost, f))
