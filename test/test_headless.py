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
    orbit.orbit_camera(V(), 100, 0, c)
    p = cam.position.getValue(); fwd = cam.orientation.getValue().multVec(coin.SbVec3f(0, 0, -1))
    d = (p[0] ** 2 + p[1] ** 2) ** 0.5
    check("orbit yaw keeps distance to pivot and keeps looking at it", abs(d - 100) < 1e-3 and abs(p[2]) < 1e-3 and abs(fwd[0] * p[0] + fwd[1] * p[1] + 100) < 1e-2, (tuple(round(x, 2) for x in p), tuple(round(x, 2) for x in fwd)))
    orbit.orbit_camera(V(), 0, 10000, c)
    up = cam.orientation.getValue().multVec(coin.SbVec3f(0, 1, 0))
    check("orbit pitch is clamped before flipping over the pole", up[2] >= -1e-3, tuple(round(x, 3) for x in up))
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
    want = {"WA": "Arch_Wall", "WN": "Arch_Window", "DR": "BIM_Door", "SB": "BIM_Slab", "BM": "BIM_Beam", "COL": "BIM_Column", "ST": "Arch_Stairs", "RF": "Arch_Roof", "SE": "Arch_SectionPlane", "LV": "Arch_Level",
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
