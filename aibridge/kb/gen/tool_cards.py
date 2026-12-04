"""Refresh the AI bridge's tool cards from the live registry (run with freecadcmd): every tool, its summary,
arguments and their meanings go to raw/bridge_tools.json and cards/tools.jsonl, without rebuilding the rest of the KB."""
import json
import os
import sys

K = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")) + "/"
sys.path.insert(0, os.path.normpath(os.path.join(K, "..", "AIBridge")))
from aibridge import registry, server, tooldocs  # noqa: E402

loaded, failed = server.load_tools()
if failed:
    print("FAILED MODULES", list(failed))
raw = {}
for name, t in registry.listing().items():
    raw[name] = dict(t, docs=tooldocs.for_tool(name))
json.dump(raw, open(K + "raw/bridge_tools.json", "w"), indent=1)
cards = []
for name, t in sorted(raw.items()):
    docs = t.get("docs") or {}
    args = ["%s%s%s" % (a, "" if a in t["required"] else "=%s" % (json.dumps(v) if v is not None else "None"),
                        (": " + str(docs[a])) if a in docs else "") for a, v in t["args"].items()]
    extra = ["%s: %s" % (k2, v2) for k2, v2 in docs.items() if k2 not in t["args"] and k2 != "example"]
    cards.append({"id": "tool:" + name, "kind": "bridge tool", "title": "fcad %s" % name, "workbench": "AIBridge",
                  "what": t["summary"], "when_to_use": t["summary"], "steps": args + extra,
                  "bridge_tool": "fcad %s %s" % (name, docs.get("example", "")), "related": [],
                  "tags": "%s %s" % (name.replace("_", " "), t["summary"].lower()),
                  "source": "AIBridge registry + tooldocs", "verified": True,
                  "verify": "read-only" if not t["mutates"] else "changes the model (one undoable step)"})
with open(K + "cards/tools.jsonl", "w") as f:
    for c in cards:
        f.write(json.dumps(c, ensure_ascii=True, separators=(",", ":")) + "\n")
undoc = {n: [a for a in t["args"] if a not in (t.get("docs") or {})] for n, t in raw.items()}
undoc = {n: v for n, v in undoc.items() if v}
print("TOOL CARDS", len(cards), "| tools with unexplained args:", len(undoc), sorted(undoc)[:30])
