"""Store one Claude-written module analysis: modules/<slug>.json + its rows in entries.jsonl (replaced, not appended twice).

usage: .venv/bin/python tools/add_analysis.py <analysis.json>
analysis.json: {module, summary, functionalities[], entries[{type,title,text,tags[],files[]}], measure{}, sources_read[]}
The markdown write-up must already be at data/modules/<slug>.md.
"""
import json
import sys
import time
from pathlib import Path

KG = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(KG))
from cadkg_lib import stale  # noqa: E402
from cadkg_lib.build import DATA, slug  # noqa: E402

TYPES = {"summary", "pattern", "data_flow", "cross_reference", "pitfall", "patch_note", "structure"}

check_only = "--check" in sys.argv
a = json.loads(Path([x for x in sys.argv[1:] if not x.startswith("--")][0]).read_text())
g_mods = {m["name"]: m for m in json.loads((DATA / "graph.json").read_text())["modules"]}
name = a["module"]
assert name in g_mods, "unknown module %r" % name
md = DATA / "modules" / (slug(name) + ".md")
assert md.exists(), "write %s first" % md
# every file of the module needs its own "#### ... `file` ..." section (data-like modules exempt)
heads = "\n".join(l for l in md.read_text().splitlines() if l.startswith("####"))
missing = [f for f in g_mods[name].get("files", []) if "`%s`" % Path(f).name not in heads]
if missing and g_mods[name].get("analyze", True):
    sys.exit("%s: %d of %d files have no #### section: %s" % (name, len(missing), len(g_mods[name]["files"]),
                                                             ", ".join(Path(f).name for f in missing)))
if check_only:
    sys.exit(print("%s: all %d files covered" % (name, len(g_mods[name]["files"]))))
now = time.strftime("%Y-%m-%dT%H:%M:%S")
meta = {"module": name, "summary": a["summary"], "functionalities": a.get("functionalities", []),
        "status": "ok", "author": a.get("author", "claude"), "written_at": now,
        "sources_read": a.get("sources_read", []), "measure": a.get("measure", {})}
(DATA / "modules" / (slug(name) + ".json")).write_text(json.dumps(meta, indent=1))

rows = [{"module": name, "type": "summary", "title": name, "text": a["summary"], "tags": [], "files": []}]
for e in a.get("entries", []):
    assert e["type"] in TYPES, e["type"]
    rows.append({"module": name, **e})
ent = DATA / "entries.jsonl"
old = [json.loads(l) for l in ent.read_text().splitlines() if l.strip()] if ent.exists() else []
keep = [r for r in old if r["module"] != name]
with open(ent, "w") as f:
    for r in keep + [dict(r, author=meta["author"], created=now) for r in rows]:
        f.write(json.dumps(r, ensure_ascii=False) + "\n")

man_p = DATA / "manifest.json"
man = json.loads(man_p.read_text())
man.setdefault("analyses", {})[name] = {"slug": slug(name), "written_at": now, "measure": meta["measure"]}
man_p.write_text(json.dumps(man, indent=1))
stale.record(name, g_mods[name].get("files", []), slug(name))  # source hashes as of this write-up
print("stored %s: %d entries" % (name, len(rows)))
