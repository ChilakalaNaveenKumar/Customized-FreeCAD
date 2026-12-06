"""The chat's up-front brief: the state, the right tools' help and recipes come with the message, the launch skips the
user's own plugins/skills/MCP, and the tool list sits in the system prompt."""
import json, os, sys, tempfile, time
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "AIBridge"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import _harness
import FreeCAD
from aibridge import brief, replay, server
server.load_tools()
replay.ROOT = tempfile.mkdtemp()
bad = []
def call(t, a):
    return server.handle_line(json.dumps({"id": 1, "tool": t, "args": a}))["result"]
def check(c, m):
    print(("ok   " if c else "FAIL ") + m)
    if not c: bad.append(m)

call("new_doc", {"name": "Brief"})
call("plan_room", {"name": "Office", "corner": "0,0", "width": "4m", "depth": "3m"})
for text, want in [("Draw a 4 m by 3 m room called Den", "plan_room"),
                   ("Put a desk and an office chair in the Office", "furniture"),
                   ("Draw a schematic: 5V, a 330 ohm resistor and a red LED to ground", "schematic"),
                   ("Add a door on the south wall and a window on the east wall", "door")]:
    t0 = time.time()
    b = brief.for_message(text, call)
    ms = (time.time() - t0) * 1000
    check("`fcad help %s`" % want in b, "%r brings the help of %s (%.0f ms)" % (text[:40], want, ms))
    check(ms < 1500, "brief is quick: %.0f ms" % ms)
m = brief._kbmod()
def picks(t):
    return brief.pick_tools(t, m, m.search(t, 5000), 5)
for t, want in [("give me the BOQ for the house", "takeoff"), ("stress test this beam", "fem_static"),
                ("a bracket with 4 M6 holes", "hole"), ("Draw a 4 m by 3 m room called Den", "plan_room"),
                ("Put a desk and an office chair in the Office", "furniture")]:
    p = picks(t)
    print("     ", t, "->", p)
    check(want in p, "%r picks %s" % (t, want))
p = picks("Put a desk and an office chair")
check(p[0] != "group", "desk and chair: group is not first (%s)" % p[:2])
t0 = time.time()
for _ in range(10):
    picks("Put a desk and an office chair in the Office")
ms = (time.time() - t0) * 100
check(ms < 20, "tool choice is fast after the first call: %.1f ms" % ms)
b = brief.for_message("how big is the office", call)
check("Office" in b and "Model now" in b, "the model state comes with the message")
a = brief.claude_args("hi", "SID", call, "PROMPT", ["Bash(fcad:*)"], "claude-x")
sysp = a[a.index("--append-system-prompt") + 1]
check("--strict-mcp-config" in a and "--disable-slash-commands" in a and a[a.index("--setting-sources") + 1] == "project,local",
      "lean launch: no user plugins, skills or MCP servers")
check(a[a.index("--effort") + 1] == "high", "AI always runs at high effort")
check(sysp.startswith("PROMPT") and "plan_room(" in sysp and "schematic(" in sysp, "tool list in the system prompt")
check(a[a.index("--resume") + 1] == "SID" and a[a.index("--model") + 1] == "claude-x", "resume and model passed on")
print("ALL OK" if not bad else "FAILS: %s" % bad)
_harness.finish(bad)
