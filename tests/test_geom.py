"""geom tools: 2D primitives, extrude/revolve/boolean/fillet, validation + imperial echo."""
import json, math, os, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "AIBridge"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import _harness
import FreeCAD
from aibridge import replay, server
loaded, failed = server.load_tools()
replay.ROOT = tempfile.mkdtemp()
bad = []
def rpc(_t, **a):
    return server.handle_line(json.dumps({"id": 1, "tool": _t, "args": a}))["result"]
def check(c, m):
    print(("ok   " if c else "FAIL ") + m)
    if not c: bad.append(m)
def S(r):
    return r.get("summary") or "%s | %s" % (r.get("error"), r.get("hint"))
def shp(lbl):
    return FreeCAD.ActiveDocument.getObjectsByLabel(lbl)[0].Shape

check("geom" in loaded, "geom module loaded (failed: %s)" % list(failed))
rpc("new_doc", name="G")
n0 = len(FreeCAD.ActiveDocument.Objects)

r = rpc("line", start="0,0", end="3m,4m", name="L1")
check(r["ok"] and "5.00 m" in r["summary"], "line length: %s" % S(r))
r = rpc("line", start="1m,1m", end="1000mm,1000mm")
check(not r["ok"] and "hint" in r, "zero-length line refused: %s" % S(r))
r = rpc("line", start="0,0", end="12'6\",0", name="LI")
check(r["ok"] and "12'-6\"" in r["summary"], "imperial echo on line: %s" % S(r))

r = rpc("polyline", points="0,0; 4m,0; 4m,3m", name="P1")
check(r["ok"] and "7.00 m" in r["summary"] and "Open" in r["summary"], "open polyline: %s" % S(r))
r = rpc("polyline", points="0,0; 4m,0; 4m,3m; 0,3m", closed=True, name="P2")
check(r["ok"] and "12.00 m2" in r["summary"], "closed polyline area: %s" % S(r))
r = rpc("polyline", points="0,0; 4m,3m; 4m,0; 0,3m", closed=True)
check(not r["ok"] and "cross" in r["error"], "bow-tie closed polyline refused: %s" % S(r))
r = rpc("polyline", points="0,0; 0,0; 1m,0")
check(not r["ok"] and "same" in r["error"], "duplicate point refused: %s" % S(r))

r = rpc("circle", center="0,0", radius="0mm")
check(not r["ok"] and "radius" in r["error"] and "hint" in r, "zero radius refused: %s" % S(r))
r = rpc("arc", center="0,0", radius=0)
check(not r["ok"], "zero radius arc refused: %s" % S(r))
r = rpc("circle", center="10m,0", radius="1m", name="C1")
check(r["ok"] and "6.28 m" in r["summary"] and "3.14 m2" in r["summary"], "circle: %s" % S(r))
r = rpc("arc", center="0,0", radius="2m", start_angle="0deg", end_angle="90deg", name="A1")
check(r["ok"] and abs(shp("A1").Length - math.pi * 1000) < 1, "quarter arc: %s" % S(r))
r = rpc("arc", center="0,0", radius="2m", start_angle="270deg", end_angle="90deg", name="A2")
check(r["ok"] and abs(shp("A2").Length - math.pi * 2000) < 1, "arc wraps through 0deg: %s" % S(r))
r = rpc("arc", center="0,0", radius="2m", start_angle="30deg", end_angle="30deg")
check(not r["ok"], "zero-sweep arc refused: %s" % S(r))

r = rpc("curve", points="0,0; 1m,1m; 2m,0; 3m,1m", kind="bspline", name="B1")
check(r["ok"] and "no self-crossing" in r["summary"] and r["self_intersects"] is False, "open bspline: %s" % S(r))
r = rpc("curve", points="0,0; 2m,2m; 2m,0; 0,2m", kind="bspline", name="B2")
check(r["ok"] and r["self_intersects"] is True, "self-crossing bspline reported: %s" % S(r))
r = rpc("curve", points="0,0; 2m,0; 2m,2m; 0,2m", kind="bezier", closed=True, name="Z1")
sz = shp("Z1")
check(r["ok"] and "Closed Bezier" in r["summary"] and sz.Wires[0].isClosed() and sz.Faces, "closed bezier: %s" % S(r))
r = rpc("curve", points="0,0; 1m,0", kind="nurbs")
check(not r["ok"] and "bspline" in r["hint"], "bad kind refused with hint: %s" % S(r))

r = rpc("rect", corner="0,0", width="10ft", height="8ft", name="R1")
check(r["ok"] and "10'-0\" x 8'-0\"" in r["summary"] and "80.00 ft2" in r["summary"], "imperial rect echo: %s" % S(r))
r = rpc("rect", corner="0,0", width="0m", height="1m")
check(not r["ok"], "zero-width rect refused: %s" % S(r))

r = rpc("extrude", ref="R1", height="10ft", name="Box")
check(r["ok"] and "800.00 ft3" in r["summary"] and abs(shp("Box").BoundBox.ZMax - 3048) < 0.01, "extrude rect up: %s" % S(r))
r = rpc("extrude", ref="P1", height="1m")
check(not r["ok"] and "open" in r["error"] and "closed=true" in r["hint"], "open profile extrude refused: %s" % S(r))
r = rpc("extrude", ref="P1", height="1m", solid=False, name="Sheet")
check(r["ok"] and "7.00 m2" in r["summary"], "open profile surface: %s" % S(r))
r = rpc("extrude", ref="P2", by="0,0,2m", name="Blk")
check(r["ok"] and "24.000 m3" in r["summary"], "extrude by vector: %s" % S(r))
r = rpc("extrude", ref="P2", height="1m", by="0,0,1m")
check(not r["ok"], "height+by refused: %s" % S(r))
r = rpc("extrude", ref="P2", by="1m,0,0")
check(not r["ok"] and "plane" in r["error"], "in-plane direction refused: %s" % S(r))
r = rpc("extrude", ref="Blk", height="1m")
check(not r["ok"] and "solid" in r["error"], "extruding a solid refused: %s" % S(r))

rpc("rect", corner="1m,0", width="1m", height="2m", name="Prof")
r = rpc("revolve", ref="Prof", axis_point="0,0", axis_dir="y", angle="360deg", name="Ring")
exp = math.pi * (2000 ** 2 - 1000 ** 2) * 2000
check(r["ok"] and abs(shp("Ring").Volume - exp) < 1e-3 * exp, "revolve ring volume: %s" % S(r))
rpc("rect", corner="1m,0", width="1m", height="2m", name="Prof2")
r = rpc("revolve", ref="Prof2", axis_dir="z")
check(not r["ok"] and "axis" in r["hint"], "axis normal to profile refused: %s" % S(r))
r = rpc("revolve", ref="Prof2", axis_dir="y", angle="0deg")
check(not r["ok"], "zero angle revolve refused: %s" % S(r))

rpc("rect", corner="1m,1m", width="1m", height="1m", name="HoleP")
rpc("extrude", ref="HoleP", height="5m", name="Hole")
r = rpc("boolean", op="cut", base="Blk", tools="Hole", name="Cut1")
check(r["ok"] and "22.000 m3" in r["summary"], "cut: %s" % S(r))
rpc("rect", corner="50m,50m", width="1m", height="1m", name="FarP")
rpc("extrude", ref="FarP", height="1m", name="Far")
r = rpc("boolean", op="common", base="Box", tools="Far")
check(not r["ok"] and "overlap" in r["error"] and "hint" in r, "empty common refused: %s" % S(r))
r = rpc("boolean", op="cut", base="Box", tools=["Far"])
check(not r["ok"], "no-op cut refused: %s" % S(r))
r = rpc("boolean", op="fuse", base="Box", tools=["Far"], name="F1")
check(r["ok"] and "2 separate solids" in r["summary"], "fuse disjoint reports parts: %s" % S(r))
r = rpc("boolean", op="xor", base="Box", tools="Far")
check(not r["ok"] and "cut" in r["hint"], "bad op refused: %s" % S(r))
r = rpc("boolean", op="cut", base="P2", tools="Hole")
check(not r["ok"] and "extrude" in r["hint"], "2D base refused: %s" % S(r))

rpc("rect", corner="0,20m", width="1m", height="1m", name="CubeP")
rpc("extrude", ref="CubeP", height="1m", name="Cube")
r = rpc("fillet", ref="Cube", radius="100mm", name="Rounded")
check(r["ok"] and shp("Rounded").Volume < 1e9 and "12 edges" in r["summary"], "fillet all edges: %s" % S(r))
rpc("rect", corner="0,30m", width="1m", height="1m", name="CubeP2")
rpc("extrude", ref="CubeP2", height="1m", name="Cube2")
r = rpc("fillet", ref="Cube2", radius="2m")
check(not r["ok"] and "smaller radius" in r.get("hint", ""), "oversized fillet refused: %s" % S(r))
r = rpc("fillet", ref="Cube2", radius="50mm", edges="1,99")
check(not r["ok"] and "1..12" in r["error"], "bad edge number refused: %s" % S(r))

d = FreeCAD.ActiveDocument
check(all(o.isValid() for o in d.Objects), "all objects valid: %s" % [o.Label for o in d.Objects if not o.isValid()])
check(not d.getObjectsByLabel("Revolution") and not d.getObjectsByLabel("Fillet"), "failed calls left nothing behind")
print("FAILED: %s" % bad if bad else "ALL OK")

print("--- primitives")
bad2 = []
r = rpc("cylinder", center="28ft,-15ft", diameter="6in", height="8ft", name="Post")
o = FreeCAD.ActiveDocument.getObjectsByLabel("Post")
check(r["ok"] and o and abs(o[0].Shape.Volume - 3.14159 * 76.2 ** 2 * 2438.4) < 1e3 and '6"' in r["summary"], "cylinder by diameter, imperial echo: %s" % r.get("summary", r.get("error")))
check(abs(o[0].Shape.BoundBox.XMin - (28 * 304.8 - 76.2)) < 1e-3, "cylinder sits at its centre")
r = rpc("cylinder", center="0,0", radius="1m", diameter="2m", height="1m")
check(not r["ok"] and "one of them" in r["error"], "radius and diameter together refused")
r = rpc("box", corner="0,0", length="2m", width="1m", height="0")
check(not r["ok"], "zero-height box refused")
r = rpc("box", corner="1m,1m,0", length="2m", width="1m", height="3m", name="Crate")
check(r["ok"] and abs(FreeCAD.ActiveDocument.getObjectsByLabel("Crate")[0].Shape.Volume - 6e9) < 1, "box volume 6 m3: %s" % r.get("summary"))
r = rpc("sphere", center="0,0,1m", radius="500mm")
check(r["ok"] and "valid" in r["summary"], "sphere: %s" % r.get("summary", r.get("error")))
print("FAILED: %s" % bad if bad else "ALL OK")

print("--- band")
rpc("curve", kind="bezier", points="15ft,-4ft; 15ft,-12ft; 20ft,-16ft; 28ft,-16ft", name="PathLine")
L = FreeCAD.ActiveDocument.getObjectsByLabel("PathLine")[0].Shape.Length
r = rpc("band", ref="PathLine", width="3ft", thickness="2in", name="Paved")
o = FreeCAD.ActiveDocument.getObjectsByLabel("Paved")
check(r["ok"] and o and len(o[0].Shape.Solids) == 1 and abs(o[0].Shape.Volume - 914.4 * L * 50.8) / (914.4 * L * 50.8) < 0.01,
      "3 ft x 2 in band along the curve, one solid, right volume: %s" % r.get("summary", r.get("error")))
c = FreeCAD.ActiveDocument.getObjectsByLabel("PathLine")[0]
pts = list(c.Points); pts[-1] = pts[-1] + FreeCAD.Vector(1000, 0, 0); c.Points = pts; FreeCAD.ActiveDocument.recompute()
check(o[0].Shape.isValid() and o[0].Shape.Volume > 914.4 * L * 50.8, "band follows an edited curve")
r = rpc("band", ref="Paved", width="1m")
check(not r["ok"] and "not a curve" in r["error"], "band of a solid refused")
r = rpc("band", ref="PathLine", width="0")
check(not r["ok"], "zero width refused")
print("FAILED: %s" % bad if bad else "ALL OK")
_harness.finish(bad)
