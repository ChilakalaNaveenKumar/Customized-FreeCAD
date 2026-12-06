"""perf: shared part geometry (App::Link instancing) keeps every part's faces, size and colour, BOM counts, explode
and clash; memory bounds for a furnished 4-room house and a 3-storey furnished apartment; perf_settings."""
import json, os, subprocess, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "AIBridge"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import _harness
import FreeCAD
if getattr(FreeCAD, "_test_perf_ran", False):  # freecadcmd may run a script twice in one process
    raise SystemExit
FreeCAD._test_perf_ran = True
from aibridge import replay, server
loaded, failed = server.load_tools()
replay.ROOT = tempfile.mkdtemp()
from aibridge.tools import interior
bad = []
def rpc(_t, **a):
    return server.handle_line(json.dumps({"id": 1, "tool": _t, "args": a}))["result"]
def check(c, m):
    print(("ok   " if c else "FAIL ") + m)
    if not c: bad.append(m)
def S(r):
    return r.get("summary") or "%s | %s" % (r.get("error"), r.get("hint"))
def rss_gb():
    return int(subprocess.check_output(["ps", "-o", "rss=", "-p", str(os.getpid())]).strip()) / 1048576.0

check("interior" in loaded and "perf" in loaded, "modules load (failed: %s)" % list(failed))

# memory first, in a fresh process: furnished 4-room house (20 pieces, ~1,000 parts)
HOUSE_GROWTH_GB = 0.6   # measured 0.21 GB with instancing (2.05 GB before the part-by-part clash check)
APT_RSS_GB = 2.0        # measured 1.03 GB (target for a 16 GB laptop: under 3.5 GB)
r0 = rss_gb()
rpc("new_doc", name="House")
for n, c in [("Living", "0,0"), ("Kitchen", "6m,0"), ("Bed1", "0,5m"), ("Bed2", "6m,5m")]:
    rpc("plan_room", name=n, corner=c, width="6m", depth="5m")
rpc("walls_from_plan", height="3m")
ok = True
for room in ("Living", "Kitchen", "Bed1", "Bed2"):
    for k in ("sofa", "dining_table", "bed", "wardrobe", "kitchen_counter"):
        ok = rpc("furniture", kind=k, room=room)["ok"] and ok
d = FreeCAD.ActiveDocument
links = sum(1 for o in d.Objects if o.TypeId == "App::Link")
grow = rss_gb() - r0
check(ok and links > 300, "house built, %d parts are links to shared geometry" % links)
check(grow < HOUSE_GROWTH_GB, "furnished house grows memory by %.2f GB (bound %.1f GB)" % (grow, HOUSE_GROWTH_GB))
r = rpc("bill_of_materials")
check(r["ok"] and "644 parts, 388 fixings" in r["summary"], "house BOM counts every instance: %s" % S(r))
FreeCAD.closeDocument(d.Name)

# 3-storey furnished apartment: typical floor + 2 linked storeys
rpc("new_doc", name="Apt")
rpc("level", name="Ground", elevation="0", height="3m")
ROOMS = {"Living": ("0,0", ("sofa", "dining_table", "tv_unit", "bookshelf", "coffee_table", "armchair")),
         "Kitchen": ("6m,0", ("kitchen_counter", "fridge", "stove", "dining_table", "plant", "kitchen_island")),
         "Bed1": ("0,5m", ("bed", "wardrobe", "nightstand", "desk", "chair", "bookshelf")),
         "Bed2": ("6m,5m", ("bed", "wardrobe", "nightstand", "bookshelf", "armchair", "desk"))}
for n, (c, _k) in ROOMS.items():
    rpc("plan_room", name=n, corner=c, width="6m", depth="5m", level="Ground")
rpc("walls_from_plan", level="Ground")
rpc("slab", ref="Exterior wall", level="Ground", name="Ground slab")
for n, (c, kinds) in ROOMS.items():
    x0, y0 = [float(v.rstrip("m") or 0) * 1000 for v in c.split(",")]
    for i, k in enumerate(kinds):
        rpc("furniture", kind=k, at="%dmm,%dmm" % (x0 + 1000 + (i % 3) * 2000, y0 + 1200 + (i // 3) * 2600),
            name="%s %s" % (n, k))
r = rpc("repeat_storey", source="Ground", count=2, height="3m", mode="link")
mem = rss_gb()
check(r["ok"], "apartment storeys repeated: %s" % S(r)[:120])
check(mem < APT_RSS_GB, "3-storey furnished apartment: FreeCAD RSS %.2f GB (bound %.1f GB)" % (mem, APT_RSS_GB))
FreeCAD.closeDocument(FreeCAD.ActiveDocument.Name)

# same pieces built naive and instanced: every part keeps its faces, area, volume, place and colour
KINDS = ("sofa", "dining_table", "bed", "wardrobe", "kitchen_counter", "bookshelf", "crockery_unit", "kitchen_run",
         "chair", "desk", "toilet", "shower", "swing", "ceiling_fan", "curtains")
def build(tag, inst):
    interior.INSTANCE[0] = inst
    rpc("new_doc", name=tag)
    for i, k in enumerate(KINDS):
        r = rpc("furniture", kind=k, at="%dmm,0" % (i * 4000), facing=("south", "east", "north", "west")[i % 4],
                name="P%d" % i)
        if not r["ok"]:
            check(False, "%s %s builds: %s" % (tag, k, S(r)))
    interior.INSTANCE[0] = True
    return FreeCAD.ActiveDocument
def parts(dd):
    out = {}
    for o in dd.Objects:
        if "AIPart" in o.PropertiesList:
            sh = o.Shape
            gp = o.getParentGeoFeatureGroup().Placement
            s2 = sh.copy(False)
            s2.Placement = gp.multiply(s2.Placement)
            bb = s2.BoundBox
            out[o.Label] = (len(sh.Faces), round(sh.Area, 2), round(sh.Volume, 2),
                            tuple(round(x, 2) for x in (bb.XMin, bb.YMin, bb.ZMin, bb.XMax, bb.YMax, bb.ZMax)),
                            tuple(round(x, 4) for x in tuple(o.AIColor)[:3]), o.AIMaterial, o.AISpec, o.AIHardware)
    return out
dn = build("Naive", False)
pn = parts(dn)
bn = rpc("bill_of_materials")
di = build("Inst", True)
pi = parts(di)
bi = rpc("bill_of_materials")
nl = sum(1 for o in di.Objects if o.TypeId == "App::Link")
ns = sum(1 for o in di.Objects if o.TypeId == "Part::Feature" and "AIPart" in o.PropertiesList)
check(nl > 0 and ns + nl == len(pn), "instanced: %d stored shapes + %d links = %d parts (naive %d)" % (ns, nl, ns + nl,
                                                                                                 len(pn)))
diff = [k for k in pn if pi.get(k) != pn[k]]
check(not diff and set(pi) == set(pn), "every part has the same faces, area, volume, place, colour and spec (%d "
      "differ, e.g. %s)" % (len(diff), [(k, pn[k], pi.get(k)) for k in diff[:2]]))
check(bn["ok"] and bi["ok"] and bn["summary"].split(";")[0] == bi["summary"].split(";")[0] and bn["rows"] == bi["rows"],
      "BOM counts unchanged: %s / %s" % (bn["summary"].split(";")[0], bi["summary"].split(";")[0]))
pb = open(bn["path"]).read().splitlines()[1:]
ib = open(bi["path"]).read().splitlines()[1:]
check(sorted(pb) == sorted(ib), "BOM rows identical")
FreeCAD.setActiveDocument(di.Name)
lk = next(o for o in di.Objects if o.TypeId == "App::Link")
check(lk.LinkedObject is not None and lk.LinkedObject.getParentGeoFeatureGroup() is lk.getParentGeoFeatureGroup(),
      "a link points at a part of its own piece (%s -> %s)" % (lk.Label, lk.LinkedObject.Label))

# explode and put back: shared parts return to their own places
before = parts(di)
r = rpc("explode", refs="P0, P1", factor=1)
moved = sum(1 for k, v in parts(di).items() if v[3] != before[k][3])
check(r["ok"] and moved > 50, "explode moves the parts, links included: %s (%d moved)" % (S(r), moved))
r = rpc("explode", refs="P0, P1", factor=0)
check(r["ok"] and parts(di) == before, "put back: every part exactly where it was")

# clash between two pieces with shared parts finds the overlap in model coordinates
r = rpc("furniture", kind="dining_table", at="0,0", name="Overlap")
check(r["ok"] and any("overlaps P0" in w for w in r["warnings"]), "furniture reports the overlap: %s" % r.get("warnings"))
r = rpc("clash", refs="P0, Overlap")
check(r["ok"] and "0 clash" not in S(r).lower(), "clash tool sees the overlap: %s" % S(r)[:160])
r = rpc("clash", refs="P1, P2")
check(r["ok"], "clash between distant pieces: %s" % S(r)[:120])

# furniture_edit rebuild keeps instancing and the BOM structure
r = rpc("furniture_edit", ref="P1", width="2m")
a = di.getObjectsByLabel("P1")[0]
check(r["ok"] and any(o.TypeId == "App::Link" for o in a.Group) and not any(o.TypeId == "App::Link" and
      o.LinkedObject is None for o in di.Objects), "furniture_edit rebuilds with shared parts: %s" % S(r)[:120])
check(rpc("undo")["ok"] and len(di.getObjectsByLabel("P1")[0].Group) == len([k for k in pn if k.startswith("P1 ")]),
      "undo brings the old parts back")

# perf_settings: show, apply (backs up), restore, bad action
p = FreeCAD.ParamGet("User parameter:BaseApp/Preferences/View")
p.RemBool("UseVBO"); p.RemInt("RenderCache")
from aibridge.tools import perf
if os.path.exists(perf._state_path()):
    os.remove(perf._state_path())
r = rpc("perf_settings")
check(r["ok"] and "UseVBO=unset" in r["summary"], "perf_settings shows the settings: %s" % S(r)[:120])
r = rpc("perf_settings", action="restore")
check(not r["ok"] and "nothing to restore" in r["error"], "restore before any change is refused")
r = rpc("perf_settings", action="apply")
check(r["ok"] and p.GetBool("UseVBO", False) and p.GetInt("RenderCache", 0) == 2, "apply sets VBO + render cache")
r = rpc("perf_settings", action="restore")
check(r["ok"] and "UseVBO" not in p.GetBools() and "RenderCache" not in p.GetInts(),
      "restore removes values the user never had: %s" % S(r)[:80])
p.SetInt("RenderCache", 1)
perf._write_state({})
check(perf.apply(only_unset=True) == ["UseVBO"] and p.GetInt("RenderCache", 0) == 1,
      "startup apply leaves a value the user set alone")
perf.restore()
check(p.GetInt("RenderCache", 0) == 1 and "UseVBO" not in p.GetBools(), "and restore keeps the user's own value")
check(perf._read_state().get("auto") == "restored", "after restore, startup no longer re-applies")
r = rpc("perf_settings", action="faster")
check(not r["ok"] and "show" in (r.get("hint") or ""), "bad action refused with a hint")
p.RemInt("RenderCache")

print("ALL OK" if not bad else "FAILS: %s" % bad)
_harness.finish(bad)
