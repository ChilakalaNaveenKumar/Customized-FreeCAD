import os, re, sys, json
HERE = "/Users/chilakalanaveenkumar/workarea/ai-cad/addon"
sys.path.insert(0, HERE + "/AutoCADFeel")
import FreeCAD
fails = []
def check(label, ok, extra=""):
    print(("PASS " if ok else "FAIL ") + label + (" " + str(extra) if extra else ""))
    if not ok: fails.append(label)

# 1. alias targets exist (Draft: scan source; Std/others: GUI command dump)
from acadfeel import aliases
mod = "/Users/chilakalanaveenkumar/workarea/ai-cad/apps/FreeCAD-dev.app/Contents/Resources/Mod"
known = set()
for root, _, files in os.walk(mod + "/Draft"):
    for f in files:
        if f.endswith(".py"):
            known |= set(re.findall(r"addCommand\(\s*[\"'](\w+)[\"']", open(os.path.join(root, f), errors="ignore").read()))
for line in open(HERE + "/test/cmds.txt", encoding="utf-8"):
    if "|" in line: known.add(line.split("|")[0])
missing = [t for t in aliases.command_targets() if t not in known]
check("alias targets exist (%d targets, %d aliases)" % (len(aliases.command_targets()), len(aliases.ALIASES)), not missing, missing)
dups = [n for n in aliases.ALIASES if sum(n in t[0] for t in aliases.TABLE) > 1]
check("no alias defined twice", not dups, dups)

# 2. prefs apply / restore
from acadfeel import prefs
G = lambda g: FreeCAD.ParamGet(prefs.BASE + g)
v = G("View"); d = G("Mod/Draft")
v.SetString("NavigationStyle", "Gui::CADNavigationStyle"); v.SetFloat("PickRadius", 5.0); d.SetInt("snapRange", 8)
v.RemBool("ZoomAtCursor") if any(c[1]=="ZoomAtCursor" for c in v.GetContents() or []) else None
before = {(g,n):prefs._get(g,n,k) for g,n,k,_ in prefs.PRESET}
print("before", before)
prefs.apply()
after = {(g,n):prefs._get(g,n,k) for g,n,k,_ in prefs.PRESET}
print("after ", after)
check("apply NavigationStyle", after[("View","NavigationStyle")] == "Gui::RevitNavigationStyle")
check("apply ZoomAtCursor/InvertZoom", after[("View","ZoomAtCursor")] is True and after[("View","InvertZoom")] is True)
check("apply snaps (Lock,Endpoint,Midpoint,Center,Intersection)", after[("Mod/Draft","snapModes")] == "100001100101000", after[("Mod/Draft","snapModes")])
check("apply PickRadius/snapRange/Top view", after[("View","PickRadius")] == 8.0 and after[("Mod/Draft","snapRange")] == 12 and after[("View","NewDocumentCameraOrientation")] == "Top")
prefs.apply()  # second apply must not overwrite the saved originals
check("restore returns True", prefs.restore())
back = {(g,n):prefs._get(g,n,k) for g,n,k,_ in prefs.PRESET}
check("restore equals original (incl. absent keys removed)", back == before, back)
check("restore with nothing saved is a no-op", prefs.restore() is False)

# 3. geometry
from acadfeel import geometry as ge
r = (0, 0, 100, 100)
polys = {"inside": [[(10,10),(90,10)]], "cross": [[(50,50),(150,50)]], "outside": [[(200,200),(300,200)]], "through": [[(-50,50),(150,50)]], "poly2": [[(10,10),(20,10)],[(10,20),(200,20)]]}
w = ge.select(polys, r, False); c = ge.select(polys, r, True)
check("window picks only fully inside", sorted(w) == ["inside"], w)
check("crossing picks touching + inside, not outside", sorted(c) == ["cross","inside","poly2","through"], c)

# 4. fuzzy
from acadfeel import fuzzy
entries = []
for line in open(HERE + "/test/cmds.txt", encoding="utf-8"):
    if "|" in line:
        n, m, s = line.rstrip("\n").split("|"); entries.append((n, fuzzy.clean(m), "", s))
sys.modules.setdefault("FreeCADGui", type(sys)("FreeCADGui"))
from acadfeel.draft_static import DRAFT
seen={e[0] for e in entries}
entries += [(n, m, t, "") for n, m, t in DRAFT if n not in seen]
for q, want in [("fit all", "Std_ViewFitAll"), ("polyline", "Draft_Wire"), ("recangle", "Draft_Rectangle"), ("measure", "Std_Measure"), ("hatch", "Draft_Hatch")]:
    top = [e[0] for e in fuzzy.rank(q, entries, 5)]
    check("fuzzy '%s' -> %s in top5" % (q, want), want in top, top)
# 5. selection / view tools (strict window, history, orbit math)
def _sel_tools_tests():
    circle = [(50 + 40 * __import__("math").cos(i / 24.0 * 6.2832), 50 + 40 * __import__("math").sin(i / 24.0 * 6.2832)) for i in range(25)]
    r = (0, 0, 100, 100)
    w = ge.select({"arc_out": [[(10, 10), (50, 120), (90, 10)]], "ok": [circle]}, r, False)
    check("strict window: endpoints inside but a sample outside is rejected", w == ["ok"], w)
    w2 = ge.select({"two": [[(10, 10), (20, 10)], [(10, 20), (200, 20)]]}, r, False)
    check("strict window: one polyline sticking out rejects the object", w2 == [], w2)
    w3 = ge.select({"pt_in": [[(5, 5)]], "pt_out": [[(105, 5)]]}, r, False)
    check("window: single-point objects follow inside test", w3 == ["pt_in"], w3)
    from acadfeel import selhistory as sh
    sh.clear()
    sh.record("D", []); check("history ignores empty sets", sh.previous("D") == [])
    sh.record("D", ["A"]); sh.record("D", ["B", "C"]); sh.record("D", [])
    check("history: SP after clear returns last non-empty set", sh.previous("D", []) == ["B", "C"])
    check("history: SP when current == last returns the one before", sh.previous("D", ["C", "B"]) == ["A"])
    sh.record("E", ["X"])
    check("history is per document", sh.previous("E", []) == ["X"] and sh.previous("D", []) == ["B", "C"])
    try:
        from pivy import coin
    except Exception as ex:
        print("SKIP orbit math (no pivy headless):", ex); return
    from acadfeel import orbit
    class Cam:
        pass
    cam = coin.SoPerspectiveCamera()
    cam.position.setValue(0, -100, 0); cam.orientation.setValue(coin.SbRotation(coin.SbVec3f(1, 0, 0), 1.5707963))
    class V:
        def getCameraNode(self): return cam
    c = (0, 0, 0)
    import math
    def st():
        p = cam.position.getValue(); q = cam.orientation.getValue()
        return p, q.multVec(coin.SbVec3f(0, 1, 0)), q.multVec(coin.SbVec3f(0, 0, -1))
    cam.position.setValue(60, -60, 50); cam.pointAt(coin.SbVec3f(0, 0, 0), coin.SbVec3f(0, 0, 1))
    p0, u0, f0 = st(); d0 = math.sqrt(sum(x * x for x in p0))
    for _ in range(40):
        orbit.orbit_camera(V(), 15, 0, c)
    p, u, f = st(); d = math.sqrt(sum(x * x for x in p))
    check("turntable yaw: distance and height constant", abs(d - d0) < 1e-2 and abs(p[2] - p0[2]) < 1e-3, (round(d, 3), round(d0, 3), round(p[2], 3)))
    check("turntable yaw: world-up stays up, still looks at pivot", u[2] > 0.5 and abs(u[2] - u0[2]) < 1e-3 and abs(f[0] * p[0] + f[1] * p[1] + f[2] * p[2] + d) < 1e-2, tuple(round(x, 3) for x in u))
    orbit.orbit_camera(V(), 0, -100000, c)
    p, u, f = st()
    check("pitch clamped looking down, never flips", f[2] <= -0.999 and u[2] >= -1e-3, (tuple(round(x, 3) for x in f), tuple(round(x, 3) for x in u)))
    orbit.orbit_camera(V(), 0, 100000, c)
    p, u, f = st()
    check("pitch clamped near horizontal from below, up stays up", 0 <= f[2] <= 0.18 and u[2] > 0.9 and abs(math.sqrt(sum(x * x for x in p)) - d0) < 1e-2, (tuple(round(x, 3) for x in f), tuple(round(x, 3) for x in u)))
    oc = coin.SoOrthographicCamera(); oc.position.setValue(50, -50, 40); oc.pointAt(coin.SbVec3f(0, 0, 0), coin.SbVec3f(0, 0, 1))
    class W:
        def getCameraNode(self): return oc
    orbit.orbit_camera(W(), 200, 30, c)
    op = oc.position.getValue(); ou = oc.orientation.getValue().multVec(coin.SbVec3f(0, 1, 0))
    check("ortho camera orbit keeps distance and up", abs(math.sqrt(sum(x * x for x in op)) - math.sqrt(50 * 50 * 2 + 1600)) < 1e-2 and ou[2] > 0, tuple(round(x, 3) for x in op))
_sel_tools_tests()

print("FAILS:", fails)
import os as _os
from acadfeel import commands as _cm
for _n in ("ACADFeel_Orbit", "ACADFeel_Pan"):
    check("%s icon file exists" % _n, _os.path.exists(_cm.COMMANDS[_n]().GetResources()["Pixmap"]))
check("Cycle/SelectPrevious/Orbit registered", all(c in _cm.COMMANDS for c in ("ACADFeel_Cycle", "ACADFeel_SelectPrevious", "ACADFeel_Orbit")))
print("FAILS2:", fails)

# 6. aliases.pgp, prompts, catalog, key map, extra prefs (command line / keys / status bar helper)
def _keys_tests():
    import tempfile
    from acadfeel import aliases as al, prompts, catalog, prefs, keys
    allc = {}
    for line in open(HERE + "/test/cmds_all.txt", encoding="utf-8"):
        n, m, s = line.rstrip("\n").split("|"); allc[n] = (m, s)
    mine = set(re.findall(r"ACADFeel_\w+", open(HERE + "/AutoCADFeel/acadfeel/commands.py").read()))
    pg = al.parse_pgp(open(al.PGP, encoding="utf-8").read())
    check("aliases.pgp loaded and covers built-in table", all(k in pg and pg[k][1] == v[1] for k, v in al.build().items()), len(pg))
    gone = [(k, v[1]) for k, v in al.ALIASES.items() if v[0] != "fn" and v[1] not in allc and v[1] not in mine]
    check("every alias target is a 1.1.4 command or an add-on command", not gone, gone)
    tmp = tempfile.NamedTemporaryFile("w", suffix=".pgp", delete=False, encoding="utf-8")
    tmp.write("; c\nL, *Draft_Line ; one\nL, *Draft_Wire ; two\nZZ, *@pan\nQQ, *Draft_Move +copy\n"); tmp.close()
    t = al.load(tmp.name)
    check("pgp: last definition wins, label, @fn, +copy", t["L"] == ("cmd", "Draft_Wire", "two") and t["ZZ"][:2] == ("fn", "pan") and t["QQ"][:2] == ("copy", "Draft_Move"), (t["L"], t["ZZ"], t["QQ"]))
    check("pgp: missing file falls back to built-in table", al.load("/nonexistent/x.pgp")["L"][1] == "Draft_Line")
    want = {"WA": "Arch_Wall", "WN": "Arch_Window", "DR": "BIM_Door", "SB": "BIM_Slab", "BM": "BIM_Beam", "COL": "BIM_Column", "ST": "ACADFeel_Stairs", "RF": "Arch_Roof", "SE": "ACADFeel_Section", "LV": "Arch_Level",
            "JOB": "CAM_Job", "PROF": "CAM_Profile", "PROFILE": "CAM_Profile", "POCKET": "CAM_Pocket_Shape", "DRILL": "CAM_Drilling", "ADAPTIVE": "CAM_Adaptive", "FACE": "CAM_MillFace", "SIM": "CAM_Simulator", "POST": "CAM_Post",
            "PAD": "PartDesign_Pad", "POC": "PartDesign_Pocket", "FIL": "PartDesign_Fillet", "CHA": "PartDesign_Chamfer", "BODY": "PartDesign_Body", "SK": "Sketcher_NewSketch",
            "OSNAP": "Draft_Snap_Lock", "GRID": "Draft_ToggleGrid", "ORTHO": "Draft_Snap_Ortho", "POLAR": "Draft_Snap_Angle", "SP": "ACADFeel_SelectPrevious", "ORBIT": "ACADFeel_Orbit", "3DO": "ACADFeel_Orbit",
            "CO": "Draft_Move", "DI": "Std_Measure", "O": "Draft_Offset", "CY": "ACADFeel_Cycle"}
    bad = {k: al.ALIASES.get(k) for k, v in want.items() if al.ALIASES.get(k, (0, 0))[1] != v}
    check("BIM/CAM/PartDesign/mode/orbit aliases; CO=Copy, DI=measure, O=Offset, COL=column", not bad, bad)
    check("CO runs Draft_Move in copy mode", al.ALIASES["CO"][0] == "copy")
    prompts.draft_keys = lambda: {"Relative": "R", "Global": "G", "Length": "L", "Copy": "C", "Exit": "A", "Close": "O", "Continue": "N", "Wipe": "W", "Undo": "/", "RestrictX": "X"}
    cur = {"title": "Line", "text": "Specify next point", "options": ("Undo", "Close", "Relative"), "kind": "draft"}
    check("prompt text format", prompts.format_prompt(cur) == "Line: Specify next point [Undo/Close/Relative] <Enter=finish, Esc=cancel>", prompts.format_prompt(cur))
    got = {x: prompts.match_option(x, cur) for x in ("u", "U", "undo", "c", "O", "/", "r", "x", "zz", "10")}
    check("prompt options by word, initial and Draft key", got == {"u": "Undo", "U": "Undo", "undo": "Undo", "c": "Close", "O": "Close", "/": "Undo", "r": "Relative", "x": None, "zz": None, "10": None}, got)
    check("prompt keys hint", prompts.keys_hint(cur) == "In-tool keys: Undo=/, Close=O, Relative=R", prompts.keys_hint(cur))
    check("every spec has a first prompt", all(len(v[1]) >= 1 for v in prompts.SPECS.values()))
    ents = [(n, fuzzy.clean(m), "", s) for n, (m, s) in allc.items()]
    catalog.entries = lambda refresh=False: ents
    rows = catalog.complete("l", 8)
    check("completer: alias first with native shortcut", rows and rows[0][0] == "Draft_Line" and "(L, I)" in catalog.label(rows[0][0], rows[0][1], rows[0][3], rows[0][4]) and catalog.label(rows[0][0], rows[0][1], rows[0][3], rows[0][4]).startswith("L/LINE"), rows[:1])
    check("completer: search shares the same rows (wal -> Arch_Wall first)", catalog.complete("wal", 3)[0][0] == "Arch_Wall")
    check("completer: fuzzy fallback", any(r[0] == "Draft_Rectangle" for r in catalog.complete("recangle", 5)))
    # extra prefs apply/restore
    G = lambda grp: prefs._get(grp[0], grp[1], grp[2])
    prefs.apply(); prefs.restore()
    FreeCAD.ParamGet("User parameter:BaseApp/MainWindow/DockWindows/OverlayRight").SetInt("Width", 434)
    FreeCAD.ParamGet(prefs.BASE + "View").SetUnsigned("DefaultShapeLineColor", 11111)
    before = {(g, n): prefs._get(g, n, k) for g, n, k, _ in prefs.EXTRA}
    prefs.apply()
    after = {(g, n): prefs._get(g, n, k) for g, n, k, _ in prefs.EXTRA}
    check("extra prefs applied (width 380, TaskShow, combo, watchers off, line colour, pick radius)", after[("@MainWindow/DockWindows/OverlayRight", "Width")] == 380 and after[("@MainWindow/DockWindows/OverlayRight", "TaskShow")] is True and after[("DockWindows/TaskWatcher", "Enabled")] is False and after[("View", "DefaultShapeLineColor")] == 3772834047 and after[("DockWindows/ComboView", "Enabled")] is True and prefs._get("View", "PickRadius", "Float") == 8.0, after)
    prefs.restore()
    back = {(g, n): prefs._get(g, n, k) for g, n, k, _ in prefs.EXTRA}
    check("extra prefs restore exactly (absent keys removed again)", back == before, (before, back))
    # key map: new shortcuts do not collide with any other 1.1.4 command
    used = {}
    for n, (m, s) in allc.items():
        if s: used.setdefault(s, []).append(n)
    clash = {n: used[s] for n, s in keys.REBIND.items() if [x for x in used.get(s, []) if x != n]}
    check("rebound shortcuts are unused in 1.1.4", not clash, clash)
    check("Space, Shift+Space, F10 are what the map moves", used.get("Space") == ["Std_ToggleVisibility"] and used.get("Shift+Space") == ["Draft_ToggleDisplayMode"] and used.get("F10") == ["Std_MacroStepOver"] and "Ctrl+1" not in used, (used.get("Space"), used.get("Shift+Space"), used.get("F10")))
    FreeCAD.ParamGet("User parameter:BaseApp/MainWindow/DockWindows/OverlayRight").RemInt("Width")
    FreeCAD.ParamGet(prefs.BASE + "View").RemUnsigned("DefaultShapeLineColor")
_keys_tests()
print("FAILS3:", fails)

def _roof_tests():
    import math
    import Draft, Arch
    from FreeCAD import Vector as V
    from acadfeel import roofs
    doc = FreeCAD.newDocument("RoofT")
    def wire(pts, z=3000):
        w = Draft.makeWire([V(x, y, z) for x, y in pts], closed=True, face=False); doc.recompute(); return w
    rect = wire([(0, 0), (12000, 0), (12000, 9000), (0, 9000)])
    old = Arch.makeRoof(rect); doc.recompute()
    old_vals = (list(old.Angles), list(old.Runs))
    _was_active = FreeCAD.ParamGet(prefs.OWN).GetBool("Active", False)
    FreeCAD.ParamGet(prefs.OWN).SetBool("Active", True)  # roof defaults only apply with the feel on
    roofs.install()
    try:
        r = Arch.makeRoof(rect); doc.recompute()
        want = 3000 + math.tan(math.radians(30)) * 4500 + 200 / math.cos(math.radians(30))
        check("roof: rectangle gets 30deg, ridge run 4500, thickness 200, overhang 0", abs(r.Runs[0] - 4500) < 1 and r.Angles[0] == 30.0 and r.Thickness[0] == 200.0 and r.Overhang[0] == 0.0, (list(r.Runs), list(r.Angles)))
        check("roof: rectangle rises to the ridge, not a rim", abs(r.Shape.BoundBox.ZMax - want) < 5 and r.Shape.BoundBox.ZMax > 5500 and r.Shape.isValid() and len(r.Shape.Solids) == 1, (r.Shape.BoundBox.ZMax, want))
        check("roof: footprint equals the drawn outline", abs(r.Shape.BoundBox.XLength - 12000) < 1 and abs(r.Shape.BoundBox.YLength - 9000) < 1)
        check("roof: rectangle volume is a real roof (solid, not a rim)", r.Shape.Volume > 9000 * 12000 * 150, (r.Shape.Volume,))
        # FreeCAD 1.1.4 + local fix bim-7 computes the stock run from the footprint (no 250 mm rim any more)
        check("roof: pre-existing roof untouched", (list(old.Angles), list(old.Runs)) == old_vals and old.Angles[0] == 45.0)
        ed = Arch.makeRoof(rect, angles=[20.0], run=[1000.0], thickness=[80.0], overhang=[300.0]); doc.recompute()
        check("roof: roof made with explicit values untouched", ed.Angles[0] == 20.0 and ed.Runs[0] == 1000.0 and ed.Overhang[0] == 300.0)
        lw = wire([(0, 0), (12000, 0), (12000, 4000), (5000, 4000), (5000, 9000), (0, 9000)])
        lr = Arch.makeRoof(lw); doc.recompute()
        check("roof: L-shape gets inscribed run and a ridge", abs(lr.Runs[0] - 2500) < 1 and lr.Shape.BoundBox.ZMax > 4500 and lr.Shape.isValid(), (lr.Runs[0], lr.Shape.BoundBox.ZMax))
    finally:
        roofs.uninstall()
    FreeCAD.ParamGet(prefs.OWN).SetBool("Active", _was_active)
    after = Arch.makeRoof(rect); doc.recompute()
    check("roof: uninstall restores stock defaults", after.Angles[0] == 45.0 and after.Thickness[0] == 50.0)
    FreeCAD.closeDocument("RoofT")
_roof_tests()
print("FAILS_ROOF:", fails)

# 8. precise door / window placement (openings.py)
def _openings_tests():
    import math, Arch, Draft
    from FreeCAD import Vector as V, Placement as P, Rotation as R
    from acadfeel import openings as op
    check("openings: mm / unit parsing", op.parse_mm("900") == 900 and abs(op.parse_mm("1.2m") - 1200) < 1e-6 and abs(op.parse_mm("90 cm") - 900) < 1e-6)
    check("openings: bad value rejected", _raises(lambda: op.parse_mm("abc")))
    def run_case(label, base_fn, align, pick, kind, preset, offset, width, height, sill, wall_w=200):
        doc = FreeCAD.newDocument("op_" + label.replace(" ", "_")); doc.UndoMode = 1
        base = base_fn()
        wall = Arch.makeWall(base, width=wall_w, height=3000, align=align); doc.recompute()
        idx, p0, p1, along = op.nearest_segment(wall, pick)
        vol0 = wall.Shape.Volume
        n0 = len(doc.Objects)
        win = op.place_opening(wall, p0, p1, offset, width, height, sill, preset, kind)
        d = V(p1.x - p0.x, p1.y - p0.y, 0); d.normalize(); nl = V(-d.y, d.x, 0)
        bb = wall.Shape.BoundBox
        ts = [(w.Point - p0).dot(nl) for w in wall.Shape.Vertexes]
        tlo, thi = min(ts), max(ts)
        # the wall edge nearest this segment: measure thickness by intersecting
        t0, t1, _, _ = op.wall_extent(wall, p0, p1, offset, width)
        ok = True
        for v in win.Shape.Vertexes:
            r = v.Point - p0
            a, t, z = r.dot(d), r.dot(nl), v.Point.z
            ok &= offset - 1 <= a <= offset + width + 1 and t0 - 1 <= t <= t1 + 1 and bb.ZMin + sill - 1 <= z <= bb.ZMin + sill + height + 1
        check(label + ": opening inside wall body (along/across/height)", ok and (len(win.Shape.Vertexes) > 0 or preset == "Opening only"), (t0, t1))
        drop = vol0 - wall.Shape.Volume
        exp = width * height * (t1 - t0)
        check(label + ": wall volume drops by the opening", abs(drop - exp) < 0.02 * exp, (drop, exp))
        check(label + ": hosted + labelled", list(win.Hosts) == [wall] and win.Label == op.TITLES[kind])
        doc.undo()
        check(label + ": undo removes it in one step", len(doc.Objects) == n0 and abs(wall.Shape.Volume - vol0) < 1, (len(doc.Objects), n0))
        FreeCAD.closeDocument(doc.Name)
    L = lambda a, b: (lambda: Draft.makeLine(V(*a), V(*b)))
    for al in ("Center", "Left", "Right"):
        run_case("X wall %s door" % al, L((0, 0, 0), (5000, 0, 0)), al, V(2500, 20, 0), "door", "Simple door", 1200, 900, 2100, 0)
        run_case("Y wall %s window" % al, L((1000, 0, 0), (1000, 4000, 0)), al, V(1010, 1500, 0), "window", "Open 2-pane", 1000, 1200, 1200, 900)
        run_case("diag wall %s door" % al, L((0, 0, 0), (4000, 3000, 0)), al, V(2000, 1500, 0), "door", "Glass door", 1000, 900, 2100, 0)
    run_case("reversed X wall window", L((5000, 0, 0), (0, 0, 0)), "Left", V(2500, 0, 0), "window", "Fixed", 700, 1500, 1000, 800)
    run_case("thick wall 300", L((0, 0, 0), (6000, 0, 0)), "Right", V(3000, 0, 0), "window", "Sliding 2-pane", 500, 1500, 1200, 900, 300)
    for kind in ("door", "window"):
        for pr in op.PRESETS[kind]:
            run_case("preset %s" % pr, L((0, 0, 0), (5000, 0, 0)), "Center", V(2500, 0, 0), kind, pr, 1000, 900, 2000, 0)
    # closed 4-segment wire wall: each side picks its own segment and offset runs from that segment's start
    doc = FreeCAD.newDocument("op_box"); doc.UndoMode = 1
    w = Draft.makeWire([V(0, 0, 0), V(6000, 0, 0), V(6000, 4000, 0), V(0, 4000, 0)], closed=True, face=False)
    wall = Arch.makeWall(w, width=200, height=3000, align="Center"); doc.recompute()
    got = [op.nearest_segment(wall, V(*p)) for p in ((3000, 10, 0), (5990, 2000, 0), (3000, 3990, 0), (10, 2000, 0))]
    check("closed wire: nearest segment per side", [g[0] for g in got] == [0, 1, 2, 3], [g[0] for g in got])
    check("closed wire: along distance from segment start", abs(got[0][3] - 3000) < 1 and abs(got[1][3] - 2000) < 1 and abs(got[2][3] - 3000) < 1 and abs(got[3][3] - 2000) < 1, [round(g[3]) for g in got])
    vol0 = wall.Shape.Volume
    for k, pk in enumerate(((3000, 10, 0), (5990, 2000, 0), (3000, 3990, 0), (10, 2000, 0))):
        i, p0, p1, along = op.nearest_segment(wall, V(*pk))
        win = op.place_opening(wall, p0, p1, 800, 900, 2100, 0, "Simple door", "door")
    check("closed wire: 4 openings, wall lost 4 holes", abs((vol0 - wall.Shape.Volume) - 4 * 900 * 2100 * 200) < 0.02 * 4 * 900 * 2100 * 200, vol0 - wall.Shape.Volume)
    ctr = [w_.Shape.BoundBox.Center for w_ in doc.Objects if w_.Label.startswith("Door")]
    check("closed wire: door centres sit on the wall centre line", sorted((round(c.x), round(c.y)) for c in ctr) == sorted([(1250, 0), (6000, 1250), (4750, 4000), (0, 2750)]) or all(min(abs(c.x), abs(c.x - 6000)) < 120 or min(abs(c.y), abs(c.y - 4000)) < 120 for c in ctr), [(round(c.x), round(c.y)) for c in ctr])
    check("errors: off the segment / too tall / negative sill", all(_raises(f, op.OpeningError) for f in (
        lambda: op.place_opening(wall, p0, p1, 5500, 900, 2100, 0, "Simple door", "door"),
        lambda: op.place_opening(wall, p0, p1, 100, 900, 3500, 0, "Simple door", "door"),
        lambda: op.place_opening(wall, p0, p1, 100, 900, 1000, -5, "Simple door", "door"))))
    FreeCAD.closeDocument(doc.Name)
    # sketch-based multi-segment wall (Z offset base)
    import Sketcher, Part
    doc = FreeCAD.newDocument("op_sk"); doc.UndoMode = 1
    sk = doc.addObject("Sketcher::SketchObject", "S")
    sk.addGeometry(Part.LineSegment(V(0, 0, 0), V(3000, 0, 0))); sk.addGeometry(Part.LineSegment(V(3000, 0, 0), V(3000, 2000, 0)))
    sk.Placement = P(V(500, 300, 0), R())
    wall = Arch.makeWall(sk, width=200, height=2800, align="Center"); doc.recompute()
    i, p0, p1, al_ = op.nearest_segment(wall, V(3500, 1500, 0))
    vol0 = wall.Shape.Volume
    win = op.place_opening(wall, p0, p1, 500, 1000, 1000, 900, "Open 1-pane", "window")
    check("sketch wall with placement: picks the Y segment and drills it", i == 1 and wall.Shape.Volume < vol0 - 1000 * 1000 * 150, (i, vol0 - wall.Shape.Volume))
    FreeCAD.closeDocument(doc.Name)
def _raises(f, exc=Exception):
    try:
        f()
    except exc:
        return True
    return False
_openings_tests()
print("FAILS_OPENINGS:", fails)
