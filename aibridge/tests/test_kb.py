import os
import sys

sys.path.insert(0, os.path.expanduser("~/workarea/ai-cad/aibridge/AIBridge"))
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
print("FAILS:", F)
sys.stdout.flush()
os._exit(0)
