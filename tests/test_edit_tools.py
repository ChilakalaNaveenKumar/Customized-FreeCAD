"""move / reshape tools and inch-mark point lists."""
import json, os, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "AIBridge"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import _harness
import FreeCAD
from aibridge import replay, server
server.load_tools()
replay.ROOT = tempfile.mkdtemp()
bad = []
def rpc(_t, **a):
    return server.handle_line(json.dumps({"id": 1, "tool": _t, "args": a}))["result"]
def check(c, m):
    print(("ok   " if c else "FAIL ") + m)
    if not c: bad.append(m)
rpc("new_doc", name="E")
r = rpc("wall", points='["0,0","10' + "'" + '11",0"]', height="8ft", name="A")  # what fcad passes on when " breaks the JSON
check(r["ok"] and "10'-11\"" in r["summary"], "JSON list with an inch mark inside still parses: %s" % r.get("summary", r.get("error")))
rpc("window", wall="A", offset="1m", name="Win")
d = FreeCAD.ActiveDocument
w0 = d.getObjectsByLabel("Win")[0].Placement.Base.x
r = rpc("move", refs=["A"], by="2ft,0")
check(r["ok"] and abs(d.getObjectsByLabel("A")[0].Shape.BoundBox.XMin - 609.6) < 1, "wall moved 2 ft: %s" % r.get("summary"))
check(abs(d.getObjectsByLabel("Win")[0].Placement.Base.x - w0 - 609.6) < 1, "its window moved along")
r = rpc("reshape", ref="A", points="2ft,0; 2ft,4m")
bb = d.getObjectsByLabel("A")[0].Shape.BoundBox
check(r["ok"] and abs(bb.YLength - 4000) < 150, "reshape gives new baseline: %s" % r.get("summary"))
wb = d.getObjectsByLabel("Win")[0].Shape.BoundBox
check(abs(wb.Center.x - 609.6) < 150 and 1000 < wb.Center.y < 3000, "its window follows the segment: %s" % wb)
r = rpc("move", refs=["A"], by="0,0")
check(not r["ok"], "zero move refused")
print("FAILED: %s" % bad if bad else "ALL OK")
_harness.finish(bad)
