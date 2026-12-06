"""viz_mfg: entourage, render materials/environment/camera, scenes, panoramas, animations, and the manufacturing and
analysis extras (slicing, mesh editing, FEM studies/results, CAM ops/simulation/dressups/tools, frames, sheet metal,
pipe fittings, wood joinery, point clouds)."""
import json, math, os, sys, tempfile, struct
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "AIBridge"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import _harness
import FreeCAD
from FreeCAD import Vector
from aibridge import replay, server
server.load_tools()
replay.ROOT = tempfile.mkdtemp()
OUT = tempfile.mkdtemp(prefix="test_viz_mfg_")
bad = []
def rpc(_t, **a):
    return server.handle_line(json.dumps({"id": 1, "tool": _t, "args": a}))["result"]
def check(c, m):
    print(("ok   " if c else "FAIL ") + m)
    sys.stdout.flush()
    if not c: bad.append(m)
def S(r):
    return r.get("summary") or "%s | %s" % (r.get("error"), r.get("hint"))
def fails(r, word):
    return not r["ok"] and word.lower() in (str(r.get("error")) + " " + str(r.get("hint"))).lower()
def png_size(p):
    with open(p, "rb") as f:
        h = f.read(24)
    return struct.unpack(">II", h[16:24])
from aibridge import tooldocs, registry
from aibridge.tools import render as R
ONLY = os.environ.get("VIZ_ONLY", "")
VIZ = ["entourage", "render_material", "render_env", "render_camera", "scene", "panorama", "animate"]
MFG = ["slice_print", "mesh_edit", "fem_study", "fem_results", "cam_op", "cam_simulate", "cam_dressup", "cam_tools",
       "frame_edit", "sheet_metal_feature", "pipe_fitting", "wood_joinery", "points_to_mesh"]
names = VIZ + MFG
miss = [n for n in names if n not in registry.TOOLS]
check(not miss, "all tools registered (missing: %s)" % miss)
nodoc = [n for n in names if n in registry.TOOLS and (not tooldocs.for_tool(n).get("example") or any(
    a not in tooldocs.for_tool(n) for a in registry.TOOLS[n]["args"]))]
check(not nodoc, "every argument documented with an example (missing: %s)" % nodoc)

if ONLY in ("", "viz"):
    rpc("new_doc", name="Viz")
    d = FreeCAD.ActiveDocument
    hb = d.addObject("Part::Box", "House"); hb.Length = 8000; hb.Width = 6000; hb.Height = 3000
    d.recompute()
    # ---- entourage
    r = rpc("entourage", kind="tree", along="0,-3m; 20m,-3m", spacing="5m", name="Street trees")
    g = d.getObjectsByLabel("Street trees")
    check(r["ok"] and r["count"] == 5 and g and len(g[0].Group) == 5, "row of 5 trees every 5 m: %s" % S(r))
    hints = {m[4] for m in R._mesh_objects(d, False) if m[0].startswith("Entourage")}
    check({"foliage", "wood"} <= hints, "tree colours carry render hints headless: %s" % hints)
    r = rpc("entourage", kind="person", area="-3m,-3m; 11m,9m", count=6, seed=3)
    ppl = [o for o in d.Objects if getattr(o, "AIEntourage", "") == "person"]
    inside = [o.Label for o in ppl if 0 < o.Shape.BoundBox.Center.x < 8000 and 0 < o.Shape.BoundBox.Center.y < 6000]
    check(r["ok"] and len(ppl) == 6 and not inside and all(1400 < o.Shape.BoundBox.ZLength < 2100 for o in ppl),
          "6 people scattered, none inside the house: %s %s" % (S(r), inside))
    r = rpc("entourage", kind="car", at="3m,-8m", direction="x", exact=True)
    car = [o for o in d.Objects if getattr(o, "AIEntourage", "") == "car"][0]
    bb = car.Shape.BoundBox
    check(r["ok"] and bb.XLength > 4000 and bb.YLength < 2000 and abs(bb.Center.x - 3000) < 50, "car along x: %s" % S(r))
    r = rpc("entourage", kind="hedge", along="0,-1m; 8m,-1m", height="1m")
    check(r["ok"] and "hedge 8 m" in S(r).replace("8000 mm", "8 m").replace("8.00 m", "8 m"),
          "hedge along a line: %s" % S(r))
    kinds_bad = False
    for kd in ("palm", "conifer", "shrub", "potted_plant", "bench", "outdoor_table", "umbrella", "street_light",
               "scooter", "bicycle", "child"):
        r = rpc("entourage", kind=kd, at="30m,30m")
        if not r["ok"]:
            check(False, "entourage %s builds: %s" % (kd, S(r)))
            kinds_bad = True
    check(not kinds_bad, "every entourage kind builds")
    r = rpc("entourage", kind="dragon", at="0,0")
    check(fails(r, "potted_plant"), "unknown kind lists choices: %s" % S(r))
    r = rpc("entourage", kind="tree", at="0,0", area="0,0; 1m,1m")
    check(fails(r, "exactly one"), "at + area refused: %s" % S(r))
    r = rpc("entourage", kind="tree", area="1m,1m; 7m,5m", count=3)
    check(fails(r, "no free spot"), "area inside the house has no room: %s" % S(r))
    # ---- render material
    r = rpc("render_material", refs="House", kind="marble", roughness=0.2)
    rm = R._rmats(d)
    check(r["ok"] and rm.get("rm" + hb.Name, {}).get("rough") == 0.2 and rm["rm" + hb.Name]["pattern"] == "marble",
          "marble on the house: %s" % S(r))
    check(any(m[4] == "rm" + hb.Name for m in R._mesh_objects(d, False)), "the house mesh carries the material")
    r = rpc("render_material", refs="House", kind="walnut", color="#806040")
    check(r["ok"] and abs(R._rmats(d)["rm" + hb.Name]["color"][0] - 0.502) < 0.01, "colour override: %s" % S(r))
    r = rpc("render_material", refs="House", kind="unobtainium")
    check(fails(r, "glass"), "unknown material lists choices: %s" % S(r))
    r = rpc("render_material", refs="House", kind="glass", roughness=3)
    check(fails(r, "roughness"), "roughness out of range: %s" % S(r))
    # ---- environment
    r = rpc("render_env", sky="night", fog=0.3, style="clay")
    E = R._env(d)
    check(r["ok"] and E == {"sky": "night", "fog": 0.3, "style": "clay"} and "lights on" in S(r), "night + fog + clay: %s" % S(r))
    r = rpc("render_env", sky="purple")
    check(fails(r, "overcast"), "unknown sky: %s" % S(r))
    r = rpc("render_env", hdri="/nope/sky.hdr")
    check(fails(r, "no image"), "missing HDRI refused: %s" % S(r))
    # ---- camera
    r = rpc("render_camera", lens="24mm", two_point=True, aspect="16:9", focus="House", fstop=2.8,
            eye="14m,-12m,1.7m", target="4m,3m,1.5m")
    C = R._camset(d)
    check(r["ok"] and C["lens"] == 24 and C["two_point"] and C["focus_label"] == "House" and R.render_size(d, None) == (1600, 900),
          "lens, two-point, focus, 16:9: %s" % S(r))
    r = rpc("render_camera", eye="1m,1m,1m")
    check(fails(r, "together"), "eye without target refused: %s" % S(r))
    r = rpc("render_camera", aspect="wide")
    check(fails(r, "16:9"), "bad aspect lists choices: %s" % S(r))
    # ---- scenes (tiny EEVEE renders)
    r = rpc("scene", action="save", name="Front", view="camera", hide="Street trees", time="17:00", location="Pune")
    check(r["ok"] and "Street trees" in json.loads(d.Meta["AIScenes"])["Front"]["hidden"], "scene saved with hidden trees: %s" % S(r))
    r = rpc("scene", action="save", name="Iso", view="iso", style="sketch", section="2m", keep="below")
    check(r["ok"], "second scene with a section: %s" % S(r))
    r = rpc("scene", action="list")
    check(r["ok"] and r["scenes"] == ["Front", "Iso"], "list scenes: %s" % S(r))
    r = rpc("scene", action="render", size="64x40", samples=1, folder=OUT)
    rows = r.get("renders", [])
    check(r["ok"] and len(rows) == 2 and all(os.path.exists(x["path"]) for x in rows), "both scenes rendered: %s" % S(r))
    look = " | ".join(x["look"] for x in rows)
    check("night" in look and "fog" in look and "clay" in look and "lens 24mm" in look and "two-point" in look and "dof" in look
          and "rmats=1" in look, "Blender applied env, material and camera: %s" % look)
    check(len(rows) == 2 and "sketch" in rows[1]["look"], "scene style overrides the look: %s" % rows[-1:])
    vis = [o for o in d.getObjectsByLabel("Street trees")[0].Group if not o.Visibility]
    check(not vis, "visibility restored after the scene renders")
    r = rpc("scene", action="apply", name="Back")
    check(fails(r, "Front"), "unknown scene lists the saved ones: %s" % S(r))
    r = rpc("scene", action="save", name="X", display="neon")
    check(fails(r, "wireframe"), "bad display style: %s" % S(r))
    # ---- panorama
    rpc("render_env", reset=True)
    out = os.path.join(OUT, "pano.png")
    r = rpc("panorama", at="4m,-4m", size="64x32", samples=1, quality="draft", out=out, show=False)
    check(r["ok"] and os.path.exists(out) and png_size(out) == (64, 32), "2:1 panorama rendered: %s" % S(r))
    r = rpc("panorama", at="4m,-4m", size="100x100")
    check(fails(r, "2:1"), "non 2:1 panorama refused: %s" % S(r))
    r = rpc("panorama", room="Attic")
    check(fails(r, "room"), "unknown room refused: %s" % S(r))
    # ---- animations
    out = os.path.join(OUT, "orbit.mp4")
    r = rpc("animate", kind="orbit", frames=2, size="64x36", samples=1, out=out, show=False)
    check(r["ok"] and os.path.exists(out) and os.path.getsize(out) > 300, "orbit video: %s" % S(r))
    out = os.path.join(OUT, "door.mp4")
    r = rpc("animate", kind="mechanism", refs=car.Label, motion="rotate", amount="90deg", frames=2, size="64x36",
            samples=1, out=out, show=False)
    check(r["ok"] and os.path.exists(out) and "moves 0" not in r.get("blender", "x") and "moves" in r.get("blender", ""), "mechanism moves the car: %s %s" % (S(r), r.get("blender")))
    out = os.path.join(OUT, "sun.mp4")
    r = rpc("animate", kind="sun", location="Chennai", frames=2, size="64x36", samples=1, out=out, show=False)
    check(r["ok"] and "suns 2" in r.get("blender", ""), "sun moves through the day: %s" % S(r))
    r = rpc("animate", kind="zoom")
    check(fails(r, "turntable"), "unknown animation: %s" % S(r))
    r = rpc("animate", kind="explode", refs="House")
    check(fails(r, "at least 2"), "explode needs 2 parts: %s" % S(r))
    r = rpc("animate", kind="orbit", size="65x37")
    check(fails(r, "even"), "odd video size refused: %s" % S(r))
    r = rpc("render", size="1200")
    check(fails(r, "FreeCAD window"), "render still needs the window headless: %s" % S(r))

if ONLY in ("", "viz", "studio"):
    # ---- small models: studio look, electronics materials, scale, clipping, export fidelity (render.py)
    rpc("new_doc", name="Pcb")
    d = FreeCAD.ActiveDocument
    import Part, re as _re
    g = d.addObject("App::DocumentObjectGroup", "PCB demo")
    def feat(lbl, shp):
        o = d.addObject("Part::Feature", "Pcb"); o.Shape = shp; o.Label = lbl; g.addObject(o); return o
    feat("board outline (FR-4)", Part.makeBox(67, 77, 1.6))
    feat("U1 SOIC-8", Part.makeBox(5, 4, 1.5, Vector(20, 20, 1.6)))
    c1 = feat("C1 0603", Part.makeBox(1.6, 0.8, 0.8, Vector(40, 30, 1.6)))
    c1.addProperty("App::PropertyColor", "AIColor", "AI", "colour"); c1.AIColor = (0.75, 0.65, 0.45)
    feat("copper pads", Part.makeBox(2, 1, 0.035, Vector(10, 10, 1.6)))
    feat("silkscreen", Part.makeBox(10, 0.15, 0.01, Vector(10, 50, 1.64)))
    feat("trace GND top", Part.makeBox(30, 0.25, 0.035, Vector(10, 60, 1.6)))
    feat("vias", Part.makeCylinder(0.3, 1.67, Vector(30, 40, -0.035)))
    pads = feat("U2 copper pads", Part.makeCompound([Part.makeBox(0.3, 0.8, 0.035, Vector(45 + 0.65 * i, 50 + 3.2 * (i // 16), 1.6))
                                               for i in range(32)]))
    pins = feat("U2 pins", Part.makeCompound([Part.makeBox(0.2, 0.9, 0.2, Vector(45.05 + 0.65 * i, 49.5 + 4 * (i // 16), 1.62))
                                         for i in range(32)]))
    for o in (pads, pins):
        o.addProperty("App::PropertyBool", "AIHardware", "AI", "hw"); o.AIHardware = True
    flat = feat("silk outline", Part.Face(Part.makePolygon([Vector(1, 1, 1.65), Vector(9, 1, 1.65), Vector(9, 9, 1.65), Vector(1, 1, 1.65)])))
    sheet = d.addObject("App::DocumentObjectGroup", "Sheet"); sheet.Label = "Sheet A1 ground floor"
    sym = d.addObject("Part::Feature", "Sym"); sym.Shape = Part.Face(Part.makePolygon([Vector(0, 0, 0), Vector(5, 0, 0), Vector(5, 5, 0), Vector(0, 0, 0)]))
    sheet.addObject(sym)
    d.recompute()
    ms = R._mesh_objects(d, False)
    lab = {o.Name: o.Label for o in d.Objects}
    got = {lab[m[0]]: m[4] for m in ms}
    want = {"board outline (FR-4)": "soldermask", "U1 SOIC-8": "epoxy", "C1 0603": "ceramic", "copper pads": "pad",
            "silkscreen": "silk", "trace GND top": "soldermask", "vias": "tin", "U2 pins": "tin"}
    check(all(got.get(k) == v for k, v in want.items()), "electronics materials from names/colours: %s" % got)
    tr = [m for m in ms if lab[m[0]] == "trace GND top"][0]
    check(abs(tr[3][1] - min(1.0, 0.4 * 1.25 + 0.03)) < 0.01, "traces take the solder-mask colour: %s" % (tr[3],))
    npad = sum(1 for m in ms if m[0] == pads.Name)
    npin = sum(1 for m in ms if m[0] == pins.Name)
    check(npad == 32 and npin == 32, "32 tiny pads + 32 legs export as 64 separate meshes: %d + %d" % (npad, npin))
    check(any(m[0] == flat.Name for m in ms) and not any(m[0] == sym.Name for m in ms),
          "thin non-solid board art kept, sheet drawing content skipped")
    check("skipped 1 (1 2D drawing content)" in R.fidelity() and "of 11 parts" in R.fidelity(), "fidelity report: %s" % R.fidelity())
    bb = R._bounds(ms)
    st = R.studio_for("auto", bb)
    check(st and abs(st["size"] - 0.077) < 0.002, "a 67x77 mm board gets the studio by default: %s" % st)
    check(R.studio_for("architecture", bb) is None, "style=architecture keeps sun and sky")
    big = FreeCAD.BoundBox(0, 0, 0, 8000, 6000, 3000)
    check(R.studio_for("auto", big) is None and R.studio_for("studio", big), "buildings stay architecture unless asked")
    check(R.small_scale(big) == 1.0, "buildings are not rescaled")
    rpc("scene", action="save", name="Board", view="iso")
    r = rpc("scene", action="render", name="Board", size="64x48", samples=1, folder=OUT)
    row = (r.get("renders") or [{}])[0]
    look, fid = row.get("look", ""), row.get("fidelity", "")
    check(r["ok"] and "studio" in look and "dof" in look, "studio render with close-up depth of field: %s" % (look or S(r)))
    m = _re.search(r"k=([\d.e+-]+) clip=([\d.e+-]+)\.\.([\d.e+-]+)", look)
    k, c0, c1_ = (float(x) for x in m.groups()) if m else (0, 1, 0)
    check(m and abs(k - 2000 / 77.0) < 0.5 and c0 < 2e-4 and c1_ >= 100, "small board blown up ~26x, near clip tiny: %s" % look)
    n = len(R._mesh_objects(d, False))
    check("Blender imported %d of %d meshes" % (n, n) in fid, "every exported mesh arrives in Blender: %s" % fid)
    la = R.live_args("x.obj", {"pos": [0.1, -0.1, 0.1], "target": [0.03, 0.04, 0]}, [], None, st, bb, R.small_scale(bb))
    check(abs(la["size"] - 2.0) < 0.01 and la["studio"]["size"] > 1.9 and abs(la["camera"]["pos"][0] - 0.1 * la["k"]) < 1e-6,
          "live window gets the same blow-up: size %.2f, k %.1f" % (la["size"], la.get("k", 0)))
    check("clip_view(*CLIP)" in R.LIVE_SCRIPT and "sp.clip_start, sp.clip_end = CLIP" in R.LIVE_SCRIPT
          and "gtao_distance" in R.COMMON and "use_contact_shadow = False" in R.COMMON,
          "live view re-applies near/far clipping after reloads; AO and shadows scaled")
    hb2 = d.addObject("Part::Box", "Big"); hb2.Length = 10000; hb2.Width = 8000; hb2.Height = 3000; d.recompute()
    ms = R._mesh_objects(d, False)
    check(not any(m[0] in (pads.Name, pins.Name) for m in ms) and "hardware under 0.2%" in R.fidelity(),
          "on a house-sized scene tiny hardware is still left out: %s" % R.fidelity())
    d.removeObject("Big"); d.recompute()
    r = rpc("render", style="neon")
    check(fails(r, "studio"), "render style validated: %s" % S(r))
    r = rpc("blender_live", style="neon")
    check(fails(r, "architecture"), "blender_live style validated: %s" % S(r))
    err = None
    try:
        compile(R.SCRIPT, "render", "exec"); compile(R.LIVE_SCRIPT, "live", "exec")
    except SyntaxError as e:
        err = e
    check(err is None, "Blender scripts compile (live window included): %s" % err)

if ONLY in ("", "mfg"):
    import Part, Mesh, MeshPart, Points
    rpc("new_doc", name="Mfg2")
    d = FreeCAD.ActiveDocument
    G = lambda l: d.getObjectsByLabel(l)[0]
    # ---- slicing (built-in slicer)
    t = Part.makeBox(10, 10, 10).fuse(Part.makeBox(30, 10, 3, Vector(-10, 0, 10)))
    tp = d.addObject("Part::Feature", "Tee"); tp.Shape = t.removeSplitter(); tp.Label = "Tee"; d.recompute()
    r = rpc("slice_print", part="Tee", slicer="builtin", nozzle="0.8mm", layer="0.6mm", orient="none",
            gcode=os.path.join(OUT, "tee.gcode"))
    gc = open(r["gcode"]).read() if r["ok"] else ""
    check(r["ok"] and r["layers"] == 22 and r["filament_m"] > 0 and r["support_cm3"] > 0 and "G1 X" in gc and ";LAYER:21" in gc,
          "built-in slice as modelled: G-code, filament, supports: %s" % S(r))
    sup0 = r.get("support_cm3", 0)
    r = rpc("slice_print", part="Tee", slicer="builtin", nozzle="0.8mm", layer="0.6mm", orient="auto",
            gcode=os.path.join(OUT, "tee2.gcode"))
    check(r["ok"] and r["support_cm3"] < sup0, "auto-orient needs less support: %s" % S(r))
    from aibridge.tools import viz_mfg as VM
    find = VM._ext_slicer
    have = find("prusa")[1]
    VM._ext_slicer = lambda which: (None, None)
    try:
        r = rpc("slice_print", part="Tee", slicer="prusa")
    finally:
        VM._ext_slicer = find
    check(fails(r, "not installed") and "slicer=builtin" in str(r.get("hint")), "missing PrusaSlicer explained: %s" % S(r))
    if have:
        r = rpc("slice_print", part="Tee", slicer="prusa", gcode=os.path.join(OUT, "tee_prusa.gcode"))
        check(r["ok"] and os.path.getsize(r["gcode"]) > 0, "PrusaSlicer is installed and slices: %s" % S(r))
    r = rpc("slice_print", part="Tee", layer="1mm")
    check(fails(r, "nozzle"), "layer thicker than the nozzle refused: %s" % S(r))
    # ---- mesh editing
    def mk(label, shape):
        o = d.addObject("Mesh::Feature", "Mesh"); o.Mesh = MeshPart.meshFromShape(Shape=shape, LinearDeflection=0.1); o.Label = label; return o
    mk("MA", Part.makeBox(20, 20, 20)); mk("MB", Part.makeBox(20, 20, 20, Vector(10, 10, 10)))
    r = rpc("mesh_edit", action="union", ref="MA", other="MB", name="MU")
    check(r["ok"] and abs(G("MU").Mesh.Volume - (2 * 8000 - 1000)) < 50, "mesh union volume: %s" % S(r))
    r = rpc("mesh_edit", action="cut", ref="MU", point="0,0,15mm", normal="z", keep="below")
    check(r["ok"] and G("MU").Mesh.BoundBox.ZMax < 15.01, "cut by a plane keeps below: %s" % S(r))
    mk("MC", Part.makeBox(20, 20, 20))
    rpc("mesh_edit", action="cut", ref="MC", point="0,0,10mm", normal="z")
    r = rpc("mesh_edit", action="fill_holes", ref="MC")
    check(r["ok"] and r["watertight"], "fill holes closes the cut: %s" % S(r))
    r = rpc("mesh_edit", action="scale", ref="MA", size="40mm")
    check(r["ok"] and abs(G("MA").Mesh.BoundBox.XLength - 40) < 0.01, "scale to a size: %s" % S(r))
    mk("Two", Part.makeCompound([Part.makeBox(5, 5, 5), Part.makeBox(5, 5, 5, Vector(20, 0, 0))]))
    r = rpc("mesh_edit", action="split", ref="Two")
    check(r["ok"] and len(r["shells"]) == 2, "split into shells: %s" % S(r))
    r = rpc("mesh_edit", action="sections", ref="MB", step="5mm")
    check(r["ok"] and r["count"] == 4, "cross sections every 5 mm: %s" % S(r))
    bx = d.addObject("Part::Box", "RefBox"); bx.Length = bx.Width = bx.Height = 20; bx.Placement.Base = Vector(10, 10, 10); d.recompute()
    r = rpc("mesh_edit", action="compare", ref="MB", other="RefBox")
    check(r["ok"] and r["max_mm"] < 0.01, "scan matches the CAD solid: %s" % S(r))
    r = rpc("mesh_edit", action="flip_normals", ref="MB"); check(r["ok"], "harmonise normals: %s" % S(r))
    r = rpc("mesh_edit", action="smooth", ref="MB", iterations=2); check(r["ok"], "smooth: %s" % S(r))
    r = rpc("mesh_edit", action="union", ref="MA")
    check(fails(r, "other"), "union without other refused: %s" % S(r))
    r = rpc("mesh_edit", action="split", ref="MB")
    check(fails(r, "one shell"), "single shell cannot split: %s" % S(r))
    # ---- FEM studies + results
    beam = d.addObject("Part::Box", "Beam"); beam.Length = 200; beam.Width = 20; beam.Height = 10; d.recompute()
    r = rpc("fem_study", part="Beam", study="modal", fixed="left", modes=3, mesh_size="5mm")
    f = r.get("frequencies_hz", [])
    check(r["ok"] and len(f) == 3 and 100 < f[0] < 400, "modal: cantilever first mode near 210 Hz: %s" % S(r))
    r = rpc("fem_results", query="max", field="displacement", mode=2)
    check(r["ok"] and "mode 2" in S(r), "modal mode shape values: %s" % S(r))
    sink = d.addObject("Part::Box", "Sink"); sink.Length = 40; sink.Width = 40; sink.Height = 10
    sink.Placement.Base = Vector(0, 100, 0); d.recompute()
    r = rpc("fem_study", part="Sink", study="thermal", heat_flux="bottom:5000", convection="top:20", material="aluminium",
            mesh_size="5mm")
    check(r["ok"] and r.get("t_max_c", 0) > r.get("t_min_c", 1e9) > 20, "thermal: heated sink warmer than air: %s" % S(r))
    col = d.addObject("Part::Box", "Column"); col.Length = col.Width = 10; col.Height = 300
    col.Placement.Base = Vector(0, 200, 0); d.recompute()
    r = rpc("fem_study", part="Column", study="buckling", fixed="bottom", load="top", force="1kN", mesh_size="4mm")
    check(r["ok"] and r["buckling_factors"][0] > 1, "buckling factor of a slender column: %s" % S(r))
    r = rpc("fem_study", part="Beam", study="static", fixed="left", self_weight=True, mesh_size="5mm")
    check(r["ok"] and r["max_displacement_mm"] > 0, "static with self weight: %s" % S(r))
    r = rpc("fem_results", query="point", point="200mm,10mm,5mm", field="displacement")
    check(r["ok"] and abs(r["value"] - r.get("value", 0)) < 1 and r["value"] > 0, "value at the free end: %s" % S(r))
    r = rpc("fem_results", query="line", start="0,10mm,5mm", end="200mm,10mm,5mm", samples=10, field="displacement",
            path=os.path.join(OUT, "line.csv"))
    check(r["ok"] and r["values"][-1] > r["values"][0] and os.path.exists(r["csv"]), "displacement grows along the beam: %s" % S(r))
    r = rpc("fem_results", query="contour", path=os.path.join(OUT, "contour.png"))
    check(r["ok"] and os.path.getsize(r["path"]) > 2000, "contour picture: %s" % S(r))
    r = rpc("fem_results", query="clip", box="0,0,0; 50mm,20mm,10mm")
    check(r["ok"] and r["nodes"] > 0, "clip to a box: %s" % S(r))
    r = rpc("fem_results", query="report", path=os.path.join(OUT, "rep.txt"))
    check(r["ok"] and "safety factor" in open(r["path"]).read(), "text report with safety factor: %s" % S(r))
    r = rpc("fem_results", query="point", point="5m,5m,5m")
    check(fails(r, "away"), "point outside the part refused: %s" % S(r))
    r = rpc("fem_study", part="Sink", study="thermal")
    check(fails(r, "heat"), "thermal without a heat source refused: %s" % S(r))
    r = rpc("fem_study", part="Beam", study="fatigue")
    check(fails(r, "modal"), "unknown study lists choices: %s" % S(r))
    # ---- CAM
    pl = Part.makeBox(100, 60, 20)
    for x, y, rr in ((20, 20, 3.4), (80, 40, 6), (20, 45, 5)):
        pl = pl.cut(Part.makeCylinder(rr, 30, Vector(x, y, -5)))
    pl = pl.cut(Part.makeBox(30, 20, 8, Vector(45, 10, 12)))
    po = d.addObject("Part::Feature", "Plate"); po.Shape = pl; po.Label = "Plate"; d.recompute()
    r = rpc("cam_op", part="Plate", operation="drilling", tool_diameter="6mm", gcode=os.path.join(OUT, "p.nc"))
    check(r["ok"] and r["moves"] >= 3, "drilling every hole: %s" % S(r))
    job = r.get("job")
    for opn, extra in (("adaptive", {}), ("helix", {}), ("facing", {}), ("vcarve", {"text": "AI", "size": "15mm", "at": "5mm,5mm"}),
                       ("engrave", {"text": "X", "size": "8mm", "at": "60mm,45mm"}), ("tapping", {"thread": "M8"}),
                       ("thread_milling", {"thread": "M12"})):
        r = rpc("cam_op", job=job, operation=opn, gcode=os.path.join(OUT, "p.nc"), **extra)
        check(r["ok"], "cam_op %s: %s" % (opn, S(r)))
    r = rpc("cam_op", job=job, operation="drilling", tool_diameter="20mm")
    check(fails(r, "bigger"), "drill bigger than the holes refused: %s" % S(r))
    r = rpc("cam_op", job=job, operation="vcarve")
    check(fails(r, "text"), "vcarve without text refused: %s" % S(r))
    # simulate: a clean profile job vs a gouging facing pass
    rpc("cam_job", part="Plate", operation="profile", tool_diameter="6mm", name="Clean", gcode=os.path.join(OUT, "c.nc"))
    r = rpc("cam_tools", action="stock", job="Clean", margin="3mm,3mm,2mm")
    check(r["ok"] and "106" in S(r), "stock with margins: %s" % S(r))
    r = rpc("cam_simulate", job="Clean", image=os.path.join(OUT, "sim.png"))
    check(r["ok"] and r["gouges"] == 0 and r["rapids_into_stock"] == 0 and r["remaining_cm3"] > 0 and r["cycle_s"] > 0,
          "clean profile: no gouges, top/pocket material left: %s" % S(r))
    r = rpc("cam_op", job="Clean", operation="facing", depth="3mm")
    r = rpc("cam_simulate", job="Clean", image="none")
    check(r["ok"] and r["gouges"] > 0, "facing 3 mm below the top gouges the part: %s" % S(r))
    r = rpc("cam_simulate", job="Nope")
    check(not r["ok"], "unknown job refused: %s" % S(r))
    # dressups
    prof = [o for o in G("Clean").Operations.Group if o.Label.startswith("Profile")][0]
    cur = prof.Label
    for kd in ("tags", "dogbone", "ramp", "leadinout", "boundary"):
        r = rpc("cam_dressup", op=cur, kind=kd, gcode=os.path.join(OUT, "d.nc"))
        check(r["ok"] and r["commands"] > 0, "dressup %s stacked: %s" % (kd, S(r)))
        cur = r.get("id", cur)
    r = rpc("cam_dressup", op="Plate", kind="tags")
    check(fails(r, "not a CAM operation"), "dressup on a non-op refused: %s" % S(r))
    # tools and setups
    r = rpc("cam_tools", action="add", job="Clean", shape="ballend", diameter="3mm")
    check(r["ok"] and "ballend" in S(r), "add a tool: %s" % S(r))
    r = rpc("cam_tools", action="list", job="Clean")
    check(r["ok"] and any("ballend" in t for t in r["tools"]), "list tools: %s" % S(r))
    r = rpc("cam_tools", action="fixtures", job="Clean", offsets="G54,G55")
    check(r["ok"] and list(G("Clean").Fixtures) == ["G54", "G55"], "work offsets: %s" % S(r))
    r = rpc("cam_tools", action="setup", part="Plate", flip=True, offsets="G56")
    check(r["ok"] and "flipped" in S(r), "second setup flipped: %s" % S(r))
    r = rpc("cam_tools", action="fixtures", job="Clean", offsets="G99")
    check(fails(r, "G54"), "bad work offset refused: %s" % S(r))
    r = rpc("cam_tools", action="add", job="Clean", shape="spoon")
    check(fails(r, "endmill"), "unknown bit shape: %s" % S(r))
    # ---- frames
    r = rpc("frame_edit", action="tslot", profile="2020", points="0,0,0; 500mm,0,0; 500mm,300mm,0; 0,300mm,0", closed=True)
    check(r["ok"] and len(r["members"]) == 4, "square T-slot frame: %s" % S(r))
    m1 = G("2020 profile 1").Shape
    check(abs(m1.BoundBox.XLength - 500) < 1e-3 and m1.Volume < 400 * 500 * 0.9, "2020 section has slots: %.0f mm3" % m1.Volume)
    r = rpc("frame_edit", action="miter", member="2020 profile 1", other="2020 profile 2")
    check(r["ok"] and "45.0 deg" in S(r), "mitre corner: %s" % S(r))
    r = rpc("frame_edit", action="trim", member="2020 profile 3", other="2020 profile 4")
    check(r["ok"], "butt trim: %s" % S(r))
    r = rpc("frame_edit", action="cutlist", balloons=True, csv=os.path.join(OUT, "frame.csv"))
    rows = open(r["csv"]).read() if r["ok"] else ""
    check(r["ok"] and r["members"] == 4 and "45" in rows and "balloons" in S(r), "cut list with mitre angles: %s" % S(r))
    r = rpc("frame_edit", action="tslot", profile="2525", points="0,0,0; 1m,0,0")
    check(fails(r, "2020"), "unknown T-slot profile: %s" % S(r))
    # ---- sheet metal
    rpc("sheet_metal", action="base", width="100mm", depth="60mm", thickness="2mm", at="0,1000mm,0", name="SM")
    rpc("sheet_metal", action="flange", on="SM", edge="front", length="20mm", name="SMF")
    r = rpc("sheet_metal_feature", action="hem", on="SMF", edge="left", width="6mm")
    check(r["ok"], "hem on an edge: %s" % S(r))
    r = rpc("sheet_metal_feature", action="relief", on="SMF")
    check(r["ok"] and "bend reliefs" in S(r), "bend reliefs: %s" % S(r))
    r = rpc("sheet_metal_feature", action="cutout", on="SMF", diameter="10mm")
    check(r["ok"], "round cutout: %s" % S(r))
    rpc("sheet_metal", action="base", width="100mm", depth="60mm", thickness="2mm", at="0,1200mm,0", name="SM2")
    r = rpc("sheet_metal_feature", action="form", on="SM2", shape="dimple", width="15mm")
    check(r["ok"], "dimple pressed: %s" % S(r))
    rpc("sheet_metal", action="base", width="100mm", depth="60mm", thickness="2mm", at="0,1600mm,0", name="SM4")
    r = rpc("sheet_metal_feature", action="form", on="SM4", shape="louvre", width="30mm", depth="4mm")
    check(r["ok"], "louvre pressed: %s" % S(r))
    rpc("sheet_metal", action="base", width="100mm", depth="60mm", thickness="2mm", at="0,1400mm,0", name="SM3")
    r = rpc("sheet_metal_feature", action="fold", on="SM3", line="50mm,1390mm; 50mm,1470mm")
    check(r["ok"], "fold along a line: %s" % S(r))
    bx2 = d.addObject("Part::Box", "Tray"); bx2.Length = 80; bx2.Width = 50; bx2.Height = 30; bx2.Placement.Base = Vector(300, 1000, 0)
    d.recompute()
    r = rpc("sheet_metal_feature", action="from_solid", on="Tray", faces="top", thickness="1.5mm")
    check(r["ok"], "box to sheet metal: %s" % S(r))
    r = rpc("sheet_metal_feature", action="corner_relief", on="SM2")
    check(fails(r, "bends") or fails(r, "corner"), "corner relief needs two bends: %s" % S(r))
    r = rpc("sheet_metal_feature", action="punch", on="SM3")
    check(fails(r, "hem"), "unknown sheet-metal action: %s" % S(r))
    # ---- pipes
    rpc("pipe", points="0,2000mm,0; 3m,2000mm,0; 3m,4m,0", size="DN50")
    r = rpc("pipe_fitting", kind="ball_valve", on="pipe 1")
    check(r["ok"] and "cut for it" in S(r), "ball valve in line: %s" % S(r))
    r = rpc("pipe_fitting", kind="flange", on="pipe 2")
    check(r["ok"] and "PN16" in S(r), "flange at the end: %s" % S(r))
    r = rpc("pipe_fitting", kind="reducer", on="pipe 2", size="DN32")
    check(r["ok"], "reducer: %s" % S(r))
    r = rpc("pipe_fitting", kind="ubolt", on="pipe 2")
    check(r["ok"], "u-bolt: %s" % S(r))
    r = rpc("pipe_fitting", kind="tank", at="5m,2000mm,0", size="1m")
    check(r["ok"] and "litres" in S(r), "tank: %s" % S(r))
    r = rpc("pipe_fitting", kind="bom", csv=os.path.join(OUT, "pipe.csv"))
    check(r["ok"] and "ball valve" in S(r) and "DN50" in S(r), "pipe BOM: %s" % S(r))
    r = rpc("pipe_fitting", kind="reducer", on="pipe 2")
    check(fails(r, "size"), "reducer without size refused: %s" % S(r))
    r = rpc("pipe_fitting", kind="cap", on="Beam")
    check(not r["ok"], "fitting on a non-pipe refused: %s" % S(r))
    # ---- wood joinery
    leg = d.addObject("Part::Box", "Leg"); leg.Length = 40; leg.Width = 40; leg.Height = 700; leg.Placement.Base = Vector(0, 3000, 0)
    rail = d.addObject("Part::Box", "Rail"); rail.Length = 400; rail.Width = 20; rail.Height = 80
    rail.Placement.Base = Vector(40, 3010, 600); d.recompute()
    r = rpc("wood_joinery", kind="mortise_tenon", part="Rail", other="Leg")
    check(r["ok"] and G("Rail").Shape.BoundBox.XMin < 40 and G("Leg").Shape.Volume < 40 * 40 * 700,
          "tenon into the leg, mortise cut: %s" % S(r))
    for i, kd in enumerate(("roundover", "chamfer", "cove", "rabbet")):
        top = d.addObject("Part::Box", "Top"); top.Length = 300; top.Width = 200; top.Height = 18
        top.Placement.Base = Vector(0, 3500 + 300 * i, 0); top.Label = "Top " + kd; d.recompute()
        r = rpc("wood_joinery", kind=kd, part="Top " + kd, edges="top", size="4mm")
        rem = 300 * 200 * 18 - G("Top " + kd).Shape.Volume
        check(r["ok"] and 0 < rem < 300 * 200 * 18 * 0.05, "router %s removes a little (%.0f mm3): %s" % (kd, rem, S(r)))
    r = rpc("wood_joinery", kind="edge_band", part="Leg", edges="front")
    check(r["ok"], "edge banding: %s" % S(r))
    r = rpc("wood_joinery", kind="grain", part="Leg")
    check(r["ok"] and G("Leg").AIGrain == "z", "grain along the leg: %s" % S(r))
    r = rpc("wood_joinery", kind="mortise_tenon", part="Top cove", other="Beam")
    check(fails(r, "touch"), "non-touching tenon refused: %s" % S(r))
    # ---- point clouds
    sm = Mesh.createSphere(10, 40)
    pc = d.addObject("Points::Feature", "Cloud"); pc.Points = Points.Points([Vector(*p) for p in sm.Topology[0]]); pc.Label = "Cloud"
    r = rpc("points_to_mesh", ref="Cloud", method="poisson", depth=6)
    check(r["ok"] and r["facets"] > 100, "Poisson surface: %s" % S(r))
    import random as _r
    rr = _r.Random(2)
    hf = d.addObject("Points::Feature", "Terrain"); hf.Label = "Terrain"
    hf.Points = Points.Points([Vector(x * 100, y * 100, 50 * math.sin(x / 3.0)) for x in range(15) for y in range(15)])
    r = rpc("points_to_mesh", ref="Terrain", method="delaunay")
    check(r["ok"] and r["facets"] > 300, "2.5D terrain surface: %s" % S(r))
    bxp = [Vector(rr.uniform(0, 100), rr.uniform(0, 100), 0) for _ in range(300)] + \
          [Vector(0, rr.uniform(0, 100), rr.uniform(0, 50)) for _ in range(200)]
    bxp += [Vector(200 + 20 * math.cos(a), 20 * math.sin(a), rr.uniform(0, 100)) for a in [rr.uniform(0, 6.28) for _ in range(250)]]
    sc_ = d.addObject("Points::Feature", "Scan"); sc_.Points = Points.Points(bxp); sc_.Label = "Scan"
    r = rpc("points_to_mesh", ref="Scan", method="segment", count=4)
    segs = " ".join(r.get("segments", []))
    check(r["ok"] and segs.count("plane") >= 2 and "cylinder" in segs, "planes and a cylinder found: %s" % S(r))
    r = rpc("points_to_mesh", ref="Beam")
    check(fails(r, "point cloud"), "non-cloud refused: %s" % S(r))

print("ALL OK" if not bad else "FAILS: %s" % bad)
_harness.finish(bad)
