"""spec / check / deliver / playbook and the playbook router."""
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

rpc("new_doc", name="Spec")
d = FreeCAD.ActiveDocument
r = rpc("check")
check(r["ok"] and r["clean"], "empty model is clean: %s" % r["summary"])
sp = {"domain": "residential", "locale": "india_nbc2016", "storeys": [{"name": "Ground", "height": "3m"}],
      "rooms": [{"name": "Living", "min_area": 12}, {"name": "Kitchen", "min_area": 7.5, "min_width": "2.1m"},
                {"name": "Bedroom", "min_area": 9.5}]}
r = rpc("spec", action="set", data=json.dumps(sp))
check(r["ok"] and "3 rooms" in r["summary"], "spec stored: %s" % r.get("summary"))
check(rpc("spec_show")["spec"]["locale"] == "india_nbc2016", "spec shows back")
rpc("level", name="Ground", elevation="0", height="3m")
rpc("plan_room", name="Living", corner="0,0", width="5m", depth="4m", level="Ground")
rpc("plan_room", name="Kitchen", corner="5m,0", width="2m", depth="3m", level="Ground")
r = rpc("check", scope="spec")
p = r["problems"]["spec"]
check(any("Bedroom" in x and "not in the model" in x for x in p), "missing Bedroom reported")
check(any("Kitchen is 6.00 m2" in x for x in p), "small Kitchen reported: %s" % p)
check(any("Living" in x for x in r["passes"]), "Living passes")
rpc("plan_room", name="Bedroom", corner="0,4m", width="3m", depth="3.5m", level="Ground")
b = d.addObject("Part::Box", "LooseBox")
d.recompute()
r = rpc("check", scope="structure")
check(any("LooseBox" in x for x in r["problems"]["structure"]), "loose solid at the root reported")
check(rpc("check", scope="bogus")["ok"] is False, "bad scope refused")
r = rpc("deliver", domain="residential")
check(r["ok"] and "missing" in r["summary"], "deliver lists what is missing: %s" % r["summary"][:120])
check(rpc("deliver")["ok"], "deliver takes the domain from the spec")
r = rpc("playbook")
check(r["ok"] and len(r["playbooks"]) >= 18 and "codes/india_nbc2016" in r["codes"], "playbook index")
r = rpc("playbook", name="multistorey")
check(r["ok"] and "repeat_storey" in r["text"], "short name resolves to residential/multistorey")
r = rpc("playbook", name="codes/us_irc2021")
check(r["ok"] and r["rules"], "code set loads")
check(rpc("playbook", name="nonsense")["ok"] is False, "unknown playbook refused with the list")
from aibridge.tools import playbook as pb
check(pb.choose("Design a 3 bedroom villa on a 30x40 plot", {"counts": {}})[0] == "residential/brief",
      "router: a house on an empty model -> brief")
check(pb.choose("make it three story with a lift and terrace", {"counts": {"Wall": 12}})[0] == "residential/multistorey",
      "router: more floors -> multistorey")
check(pb.choose("draw a schematic with a resistor and an LED", {})[0] == "electronics/schematic", "router: circuit")
check(pb.choose("ok", {})[0] is None, "router: unsure -> nothing pushed")
check(pb.push("draw a schematic with a resistor and an led", {}, "s1") and
      pb.push("now the schematic resistor value 470", {}, "s1") is None, "push once per stage per chat")
from aibridge import brief
c = brief.core()
check(c and "Playbook index" in c and not c.lstrip().startswith("---"), "core.md loads without its header (%d chars)" % len(c))
print("ALL OK" if not bad else "FAILED: %d" % len(bad))
_harness.finish(bad)
