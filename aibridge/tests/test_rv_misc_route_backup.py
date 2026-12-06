"""kicad route: what is kept before the board is saved over. pcbnew and Freerouting are stood in for (no KiCad run)."""
import json, os, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "AIBridge"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import _harness
from aibridge import replay, server
from aibridge.tools import kicad_backend as kb
server.load_tools()
replay.ROOT = tempfile.mkdtemp()
bad = []


def check(c, m):
    print(("ok   " if c else "FAIL ") + m)
    if not c:
        bad.append(m)


def rpc(_t, **a):
    return server.handle_line(json.dumps({"id": 1, "tool": _t, "args": a}))["result"]


def read(p):
    with open(p) as f:
        return f.read()


def write(p, s):
    with open(p, "w") as f:
        f.write(s)


UNROUTED = "(kicad_pcb\n\t(footprint \"R1\")\n)\n"
ROUTED = "(kicad_pcb\n\t(footprint \"R1\")\n\t(segment (start 0 0))\n)\n"
HAND = "(kicad_pcb\n\t(footprint \"R1 moved by hand\")\n\t(segment (start 5 5))\n\t(via (at 1 1))\n)\n"


def _pcbnew(mode, brd, f):
    if mode == "ses":
        write(brd, ROUTED)


def _run(cmd, **kw):
    write(cmd[cmd.index("-do") + 1], "ses")
    return 0, "done"


real = (kb._pcbnew, kb._run, kb.java, kb.freerouting_jar, kb.run_drc)
kb._pcbnew, kb._run, kb.java, kb.freerouting_jar = _pcbnew, _run, lambda: "java", lambda: "x.jar"
try:
    # first route of an unrouted board
    pcb = os.path.join(tempfile.mkdtemp(), "b.kicad_pcb")
    write(pcb, UNROUTED)
    r = kb.route(pcb)
    check(r["backup"] == pcb + ".unrouted" and read(pcb + ".unrouted") == UNROUTED, "first route keeps the unrouted board")
    check(r.get("before") == pcb + ".before-route" and os.path.exists(pcb + ".before-route")
          and read(pcb + ".before-route") == UNROUTED, "first route also keeps the pre-route state")

    # the person edits the routed board, then routes again: an older .unrouted exists
    write(pcb, HAND)
    r = kb.route(pcb)
    check(read(pcb) == ROUTED, "the second route saved over the board")
    check(read(pcb + ".unrouted") == UNROUTED, "re-route keeps the first unrouted backup")
    check(os.path.exists(pcb + ".before-route") and read(pcb + ".before-route") == HAND,
          "re-route keeps the hand-edited board as it was before this route")
    check(r["backup"] == pcb + ".unrouted" and r.get("before") == pcb + ".before-route", "both paths are returned")

    # a board that already has tracks and no backup: nothing routed is filed as 'unrouted'
    pcb2 = os.path.join(tempfile.mkdtemp(), "c.kicad_pcb")
    write(pcb2, HAND)
    r = kb.route(pcb2)
    check(os.path.exists(pcb2 + ".before-route") and read(pcb2 + ".before-route") == HAND,
          "routed board, no backup: the pre-route state is kept")
    check(not os.path.exists(pcb2 + ".unrouted") and r["backup"] is None,
          "routed board, no backup: no routed copy is named .unrouted")

    # the tool reports both files
    kb.run_drc = lambda *a: {"clean": True, "passed": True, "errors": 0, "warnings": 0, "unrouted": 0}
    write(pcb, HAND)
    r = rpc("kicad_route", path=pcb)
    check(r["ok"] and r.get("backup") == pcb + ".unrouted" and r.get("before") == pcb + ".before-route",
          "kicad_route returns backup and before: %s" % r.get("error", ""))
    check(r["ok"] and ".before-route" in r["summary"], "kicad_route's summary names the pre-route copy")
    check(".before-route" in server.registry.TOOLS["kicad_route"]["summary"]
          and "before" in kb.DOCS["kicad_route"]["result"], "tool text and docs name the pre-route copy")
finally:
    kb._pcbnew, kb._run, kb.java, kb.freerouting_jar, kb.run_drc = real
_harness.summary(bad, "FAILS: %s" % bad)
