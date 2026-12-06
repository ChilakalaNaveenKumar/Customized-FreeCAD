"""clash on a furnished house (200+ solids): finishes inside a time limit with bounded memory, skips parts of one
assembly and expected contacts (walls/slabs/doors meeting, furniture on the floor, rugs), still finds a real overlap."""
import json, os, resource, sys, tempfile, time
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
def S(r):
    return r.get("summary") or "%s | %s" % (r.get("error"), r.get("hint"))
def must(r, what):
    if not r.get("ok"):
        print("FAIL setup %s: %s" % (what, S(r))); bad.append(what)
    return r

rpc("new_doc", name="ClashHouse")
rpc("units", system="imperial")
for n, c, w, dp in [("Living", "0,0", "16ft", "14ft"), ("Bedroom", "16ft,0", "12ft", "14ft"),
                    ("Kitchen", "0,14ft", "12ft", "10ft"), ("Bedroom 2", "12ft,14ft", "16ft", "10ft")]:
    must(rpc("plan_room", name=n, corner=c, width=w, depth=dp), "room " + n)
w = must(rpc("walls_from_plan", height="10ft", thickness="4.5in", exterior_thickness="9in"), "walls")
must(rpc("door", wall="Exterior wall", at="6ft,0", width="3ft", height="7ft", name="Main door"), "door")
must(rpc("window", wall="Exterior wall", at="22ft,0", width="4ft", height="4ft", sill="3ft", name="W1"), "window")
must(rpc("window", wall="Exterior wall", at="0,19ft", width="4ft", height="4ft", sill="3ft", name="W2"), "window 2")
must(rpc("slab", ref="Exterior wall", thickness="6in", name="Floor slab"), "slab")
must(rpc("roof", ref="Exterior wall", name="Roof"), "roof")
furn = [("sofa", "Living", "south"), ("coffee_table", "Living", None), ("rug", "Living", None),
        ("armchair", "Living", "west"), ("tv_unit", "Living", "north"), ("bed", "Bedroom", "north"),
        ("nightstand", "Bedroom", "north"), ("wardrobe", "Bedroom", "east"), ("dining_table", "Kitchen", None),
        ("kitchen_counter", "Kitchen", "south"), ("fridge", "Kitchen", "west"), ("bed", "Bedroom 2", "north"),
        ("bookshelf", "Bedroom 2", "east"), ("wardrobe", "Bedroom 2", "west")]
for kind, room, side in furn:
    a = dict(kind=kind, room=room)
    if side:
        a["against"] = side
    must(rpc("furniture", **a), "furniture %s in %s" % (kind, room))
d = FreeCAD.ActiveDocument
from aibridge.tools import partdesign as pd
nsol = len(pd._top_solids(d))
check(nsol >= 200, "model has 200+ solids: %d" % nsol)

# a deliberate overlap: a box pushed into the sofa
sofa = [o for o in d.Objects if o.TypeId == "App::Part" and getattr(o, "AIKind", "") == "sofa"][0]
c = sofa.Placement.Base
must(rpc("box", corner="%gmm,%gmm,100mm" % (c.x - 150, c.y - 150), length="300mm", width="300mm", height="300mm",
         name="Crate"), "crate")

rss0 = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
t = time.time()
r = rpc("clash", refs="all")
dt = time.time() - t
grew = (resource.getrusage(resource.RUSAGE_SELF).ru_maxrss - rss0) / 1e6   # macOS: bytes
check(r["ok"] and dt < 60, "clash refs=all on %d solids finished in %.1f s: %s" % (nsol, dt, S(r)))
check(grew < 1500, "peak memory grew %.0f MB (< 1500)" % grew)
check(r["checked"] <= 1000 and "Checked" in r["summary"] and "candidate pairs" in r["summary"],
      "reports how many pairs it checked: %d of %d" % (r["checked"], r["candidates"]))
hit = [p for p in r["clashes"] if "Crate" in (p["a"], p["b"])]
check(hit and sofa.Label in (hit[0]["a"], hit[0]["b"]), "crate x sofa reported as one assembly pair: %s" % hit)
kinds = {}
for o in d.Objects:
    k = pd._clash_kind(o, pd._kit_owner(o))
    kinds[o.Label] = k
for o in d.Objects:
    if o.TypeId == "App::Part" and "AIKind" in o.PropertiesList:
        kinds[o.Label] = "rug" if o.AIKind == "rug" else "furniture"
exp = [p for p in r["clashes"] if pd._expected(kinds.get(p["a"], "other"), kinds.get(p["b"], "other"))]
check(not exp, "no expected contacts reported (walls/slabs/doors, furniture on the floor, rugs): %s" % exp)
check("expected contacts" in r["summary"] and "inside one assembly" in r["summary"],
      "summary says what was skipped: %s" % r["summary"][:200])
names = {p["a"] for p in r["clashes"]} | {p["b"] for p in r["clashes"]}
check(not any(n.endswith(("Screw", "Hinge", "Bolt")) for n in names), "hardware not listed by default")

# budgets
r = rpc("clash", refs="all", max_pairs=1, contacts=1)
check(r["ok"] and r["checked"] == 1 and not r["complete"] and "NOT checked" in r["summary"],
      "pair budget stops with a clear message: %s" % S(r))
r = rpc("clash", refs="all", contacts=1, time_limit="0.01s")
check(r["ok"] and not r["complete"] and "time budget" in r["summary"], "time budget stops: %s" % S(r)[:200])
r = rpc("clash", refs="all", max_pairs=999999, contacts=1, time_limit="1s")
check(r["ok"] and r["checked"] <= pd.CLASH_MAX_PAIRS, "max_pairs is capped at %d" % pd.CLASH_MAX_PAIRS)

# assemblies by label, min_volume, bad args
r = rpc("clash", refs="%s,Crate" % sofa.Label)
check(r["ok"] and r["count"] == 1, "an assembly label counts as one piece: %s" % S(r))
r = rpc("clash", refs="%s,Crate" % sofa.Label, min_volume="100L")
check(r["ok"] and r["count"] == 0, "min_volume=100L hides a smaller overlap: %s" % S(r))
r = rpc("clash", refs="all", min_volume="lots")
check(not r["ok"] and "min_volume" in S(r), "bad min_volume refused: %s" % S(r))
r = rpc("clash", refs="all", max_pairs=0)
check(not r["ok"], "max_pairs=0 refused: %s" % S(r))
r = rpc("clash", refs=sofa.Label)
check(not r["ok"] and "at least 2" in S(r), "one assembly alone refused: %s" % S(r))

print("ALL OK" if not bad else "FAILS: %s" % bad)
_harness.finish(bad)
