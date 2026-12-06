import json
import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "AIBridge"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import _harness
import FreeCAD

from aibridge import registry, replay, server
from aibridge.tools import core  # noqa: F401

tmp = tempfile.mkdtemp()
replay.ROOT = os.path.join(tmp, "replays")


def rpc(_t, **args):
    return server.handle_line(json.dumps({"id": 1, "tool": _t, "args": args}))["result"]


def check(c, msg):
    print(("ok   " if c else "FAIL ") + msg)
    if not c:
        check.failed = True


check.failed = False
check(rpc("ping")["summary"] == "pong", "ping")
check("set_prop" in rpc("tools")["tools"], "tools lists set_prop")
check(rpc("help", tool="set_prop")["required"] == ["ref", "prop", "value"], "help")
check(server.handle_line("{bad")["result"]["ok"] is False, "bad json")
check(rpc("new_doc", name="T")["ok"], "new_doc")
d = FreeCAD.ActiveDocument
d.openTransaction("AI: mk")
b = d.addObject("Part::Box", "Box"); d.commitTransaction(); d.recompute()
r = rpc("set_prop", ref="Box", prop="Height", value="2.5m")
check(r["ok"] and "-> 2.50 m" in r["summary"], "set_prop length: %s" % r)
check(abs(b.Height.Value - 2500) < 1e-6, "height 2500mm")
r = rpc("set_prop", ref="Box", prop="Height", value="-3m")
check(not r["ok"] and abs(b.Height.Value - 2500) < 1e-6, "invalid value rolled back: %s" % r.get("error"))
check(not rpc("set_prop", ref="Box", prop="Nope", value=1)["ok"], "unknown prop")
check(not rpc("set_prop", ref="Box", prop="Height", value="3 apples")["ok"], "bad unit")
r = rpc("set_prop", ref="Box", prop="Length", value=1000)
check(r["ok"], "bare number mm")
check(rpc("get_prop", ref="Box", prop="Length")["value"] == "1.00 m", "get_prop")
rpc("set_prop", ref="Box", prop="Width", value="500mm")
st = replay.steps(d)
check(len(st) >= 4 and "get_prop" not in [s["tool"] for s in st] and all(s["result"]["ok"] for s in st),
      "timeline = successful model changes only: %s" % [s["tool"] for s in st])
rl = rpc("replay_list", last=3)
check(rl["ok"] and len(rl["steps"]) == 3, "replay_list")
h = {s["n"]: s for s in replay.steps(d)}
n_h = [s["n"] for s in h.values() if s["tool"] == "set_prop" and s["result"]["ok"]][0]
r = rpc("replay_goto", n=n_h)
check(r["ok"] and abs(b.Height.Value - 2500) < 1e-6 and abs(b.Width.Value - 10) < 1e-6, "goto first set_prop: %s" % r)
r = rpc("replay_goto", n=0)
check(r["ok"] and abs(b.Height.Value - 10) < 1e-6, "goto 0 restores original height %s" % b.Height.Value)
last = [s["n"] for s in replay.steps(d) if s["tool"] == "set_prop" and s["result"]["ok"]][-1]
r = rpc("replay_goto", n=last)
check(r["ok"] and abs(b.Width.Value - 500) < 1e-6, "goto last: %s" % r)
d.openTransaction("manual edit"); b.Label = "Manual"; d.commitTransaction()
r = rpc("replay_goto", n=n_h)
check(not r["ok"] and "manual" in r["error"].lower(), "manual edit stops goto: %s" % r.get("error"))
r = rpc("undo")
check(not r["ok"] and "user" in r["error"] and b.Label == "Manual", "undo refuses the person's edit: %s" % r.get("error"))
rpc("set_prop", ref="Manual", prop="Width", value="600mm")
check(rpc("undo")["ok"] and abs(b.Width.Value - 500) < 1e-6 and rpc("redo")["ok"] and abs(b.Width.Value - 600) < 1e-6,
      "undo/redo of an AI step")
check(rpc("delete", refs=["Manual"])["ok"] and d.getObject("Box") is None, "delete")
p = os.path.join(tmp, "x", "m.FCStd")
r = rpc("save_doc", path=p)
check(r["ok"] and os.path.exists(os.path.join(tmp, "x", "m.aireplay", "steps.jsonl")), "save moves replay: %s" % r)
check(rpc("recompute")["ok"], "recompute")
check(rpc("nope")["ok"] is False, "unknown tool")
shutil.rmtree(tmp)
print("FAILED" if check.failed else "ALL PASS")
_harness.finish(check.failed)
