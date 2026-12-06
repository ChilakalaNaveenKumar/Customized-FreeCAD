import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "AIBridge"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import _harness
from aibridge import registry
from aibridge.tools import kb  # noqa: F401

F = []


def check(n, c, d=""):
    print(("PASS " if c else "FAIL ") + n, d)
    c or F.append(n)


for q, want in (("add a window 1.2 m from the corner", "recipe:window_in_wall"), ("make a pitched roof", "recipe:roof_gable"),
                ("convert feet to mm", "recipe:units_convert"), ("walls turn into a solid block", "pitfall:wire_makeface_solid"),
                ("Arch Wall properties", "obj:Arch.Wall")):
    r = registry.call("how_to", {"query": q, "k": 3})
    check(q, r.get("ok") and want in r["ids"], r.get("ids"))
    check("compact " + q, len(r["text"]) < 3200, len(r["text"]))
r = registry.call("how_to", {"query": "change the backgroiudn colour", "k": 3})
check("tool cards from the hybrid search lead", r["ids"][:3] == ["tool:background", "tool:paint", "tool:palette"], r["ids"])
check("the k card-search hits follow", len(r["ids"]) == 6 and all(i.startswith("cmd:") for i in r["ids"][3:]), r["ids"])
from aibridge import brief

real, brief.kbsql = brief.kbsql, lambda: (_ for _ in ()).throw(RuntimeError("no database"))
r1 = registry.call("how_to", {"query": "make a pitched roof", "k": 3})
r2 = registry.call("how_to", {"query": "make a pitched roof", "k": 3})
brief.kbsql = real
check("answers without the tool search", r1.get("ok") and r1["ids"] == r2["ids"] and r1["ids"][0] == "recipe:roof_gable", r1.get("ids"))
check("says once why the tool search is off", len(kb._warned) == 1 and "no database" in kb._warned[0], kb._warned)
print("FAILS:", F)
_harness.finish(F)
