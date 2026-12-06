"""Run by freecadcmd after the test window has quit: opens the files the test saved and writes what they hold.
env: E2E_REOPEN = JSON {"files": [paths], "out": path, "snap": path of e2e_snap.py}"""
import json
import os

import FreeCAD

job = json.loads(os.environ["E2E_REOPEN"])
ns = {}
exec(open(job["snap"], encoding="utf-8").read(), ns)
out = {}
for p in job["files"]:
    try:
        d = FreeCAD.openDocument(p)
        d.recompute()
        out[p] = {"ok": True, "objects": ns["snap"](d), "invalid": [o.Label for o in d.Objects if not o.isValid()]}
        FreeCAD.closeDocument(d.Name)
    except Exception as e:
        out[p] = {"ok": False, "error": "%s: %s" % (type(e).__name__, e)}
with open(job["out"], "w") as f:
    json.dump(out, f)
os._exit(0)
