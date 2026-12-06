"""App-level tools (app_x): camera, selection_info, find, set_many, appearance, place_at, window_shot, report_log,
preferences, macro, recover_files, doc_diff, depends, xref, recent_files, copy_to_doc, doc_info, task_panel,
workbench, addons. Headless: GUI tools must validate and say what they would do."""
import json, os, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "AIBridge"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import _harness
import FreeCAD
from aibridge import replay, server, voice
server.load_tools()
replay.ROOT = tempfile.mkdtemp()
TMP = tempfile.mkdtemp(prefix="appx_")
bad = []


def rpc(_t, **a):
    return server.handle_line(json.dumps({"id": 1, "tool": _t, "args": a}))["result"]


def check(c, m):
    print(("ok   " if c else "FAIL ") + m)
    if not c:
        bad.append(m)


def S(r):
    return r.get("summary") or "%s | %s" % (r.get("error"), r.get("hint"))


rpc("new_doc", name="AppX")
d = FreeCAD.ActiveDocument
rpc("level", name="Ground floor", elevation="0m", height="3m")
rpc("level", name="First floor", elevation="3m", height="3m")
r = rpc("walls_from_rect", width="8m", depth="6m", thickness="200mm", height="3m", level="Ground floor", name="GW")
gw = r.get("ids") or [r.get("id")]
r = rpc("wall", points="0,0; 8m,0", thickness="300mm", height="3m", level="First floor", name="FW")
fw = r["id"]
rpc("window", wall=fw, at="2m,0", width="1.5m")
rpc("window", wall=fw, at="6m,0", width="900mm")
rpc("box", corner="20m,0,0", length="1m", width="2m", height="500mm", name="Crate")
walls = [o.Label for o in d.Objects if getattr(o, "IfcType", "") == "Wall"]
check(len(walls) >= 2, "setup walls: %s" % walls)

# camera
r = rpc("camera", action="zoom in", factor=2)
check(r["ok"] and r["applied"] is False and "zoom in 2x" in r["summary"], "camera zoom headless: %s" % S(r))
r = rpc("camera", action="orbit", direction="left", degrees="45deg")
check(r["ok"] and "orbit left 45" in r["summary"], "camera orbit: %s" % S(r))
r = rpc("camera", action="view", view="back")
check(r["ok"] and "rear view" in r["summary"], "camera view alias: %s" % S(r))
r = rpc("camera", action="focus", target="Crate", view="top")
check(r["ok"] and "Crate" in r["summary"], "camera focus: %s" % S(r))
r = rpc("camera", action="box", area="0,0; 8m,6m")
check(r["ok"] and "8.00 m" in r["summary"].replace("8000 mm", "8.00 m"), "camera box: %s" % S(r))
r = rpc("camera", action="warp")
check(not r["ok"] and "zoom_in" in r["hint"], "camera bad action: %s" % S(r))
r = rpc("camera", action="pan")
check(not r["ok"] and "left" in r["hint"], "camera pan needs direction: %s" % S(r))
r = rpc("camera", action="view", view="sideways")
check(not r["ok"] and "dimetric" in r["hint"], "camera bad view: %s" % S(r))

# voice -> camera
check(voice.view_command("zoom in a bit") == ("camera", {"action": "zoom_in", "factor": 1.25}), "voice zoom in a bit")
check(voice.view_command("show me the top") == ("camera", {"action": "view", "view": "top"}), "voice show me the top")
check(voice.view_command("pan left")[1]["direction"] == "left", "voice pan left")
check(voice.view_command("rotate around")[1]["action"] == "orbit", "voice rotate around")
check(voice.view_command("make the walls taller") is None, "voice normal request passes through")
check(voice.view_command("show me the kitchen") == ("focus", "kitchen"), "voice focus kept")
for phrase in ("zoom out a lot", "turn right 90 degrees", "from the front", "perspective", "spin it", "stop spinning"):
    cmd = voice.view_command(phrase)
    r = rpc("camera", **cmd[1]) if cmd and cmd[0] == "camera" else {"ok": False}
    check(r["ok"], "voice '%s' -> camera: %s" % (phrase, S(r)))

# selection_info
r = rpc("selection_info")
check(r["ok"] and r["count"] == 0 and "refs=" in r["summary"], "selection headless: %s" % S(r))
r = rpc("selection_info", refs="Crate:Face6, Crate:Edge1, %s" % fw)
it = r.get("items", [])
f6 = it[0]["elements"][0] if it and it[0].get("elements") else {}
check(r["ok"] and r["count"] == 3 and f6.get("facing") == "up" and "m2" in f6.get("area", ""),
      "selection face info: %s" % f6)
check(r["ok"] and "length" in it[1]["elements"][0] and it[2].get("level") == "First floor",
      "edge length + wall level: %s" % it[1:])
r = rpc("selection_info", refs="Crate:Face99")
check(not r["ok"] and "6 faces" in r["hint"], "selection bad face: %s" % S(r))

# find
r = rpc("find", kind="walls")
check(r["ok"] and r["count"] == len(walls), "find walls: %s" % S(r))
r = rpc("find", kind="windows", level="first", where="Width>1.2m")
check(r["ok"] and r["count"] == 1, "find wide windows on the first floor: %s" % S(r))
r = rpc("find", kind="walls", where="thickness>250")
check(r["ok"] and r["ids"] == [fw], "find walls thicker than 250: %s" % S(r))
r = rpc("find", where="volume<2 and elevation>=0", kind="box")
check(r["ok"] and r["ids"] == ["Crate"], "find pseudo props: %s" % S(r))
r = rpc("find", region="15m,-1m; 30m,5m")
check(r["ok"] and r["ids"] == ["Crate"], "find region: %s" % S(r))
r = rpc("find", name="crat*", select=1)
check(r["ok"] and r["count"] == 1 and "would select" in r["summary"], "find name + select headless: %s" % S(r))
r = rpc("find", level="Basement")
check(not r["ok"] and "First floor" in r["hint"], "find unknown level: %s" % S(r))
r = rpc("find", kind="walls", where="Widht>1m")
check(not r["ok"] and "Width" in r["hint"], "find unknown property: %s" % S(r))
r = rpc("find", where="Width >> 2")
check(not r["ok"], "find bad condition: %s" % S(r))

# set_many
r = rpc("set_many", prop="height", value="3.3m", kind="walls", level="Ground floor")
hs = [round(float(o.Height), 1) for o in d.Objects if o.Label in gw]
check(r["ok"] and r["count"] == len(gw) and set(hs) == {3300.0}, "set_many ground walls 3.3 m: %s %s" % (S(r), hs))
check(round(float(d.getObjectsByLabel(fw)[0].Height)) == 3000, "first floor wall untouched")
n0 = len(d.UndoNames)
rpc("undo")
check(set(round(float(o.Height)) for o in d.Objects if o.Label in gw) == {3000}, "set_many is one undo step")
rpc("redo")
r = rpc("set_many", prop="Height", value="-2m", refs=gw)
check(not r["ok"] and set(round(float(o.Height)) for o in d.Objects if o.Label in gw) == {3300}, "negative height "
      "rejected, nothing kept: %s" % S(r))
r = rpc("set_many", prop="Height", value="2m")
check(not r["ok"] and "filter" in r["hint"], "set_many without targets: %s" % S(r))
r = rpc("set_many", prop="Radius", value="2m", refs="Crate")
check(not r["ok"] and "settable" in r["error"], "set_many missing prop: %s" % S(r))

# appearance
r = rpc("appearance", refs="walls", transparency=60, edges="off")
check(r["ok"] and r["applied"] is False and "transparency 60" in r["summary"], "appearance headless: %s" % S(r))
r = rpc("appearance", style="hidden line")
check(r["ok"] and "hidden_line" in r["summary"], "appearance whole view style: %s" % S(r))
r = rpc("appearance", refs="Crate", face_colors="Face1:red; Face6:#00ff00")
check(r["ok"] and "2 face colour" in r["summary"], "appearance face colours: %s" % S(r))
r = rpc("appearance", refs="Crate", face_colors="Face9:red")
check(not r["ok"] and "Face6" in r["hint"], "appearance bad face: %s" % S(r))
r = rpc("appearance", transparency=50)
check(not r["ok"] and "refs" in r["error"], "appearance needs refs: %s" % S(r))
r = rpc("appearance", refs="Crate", transparency=150)
check(not r["ok"], "appearance transparency range: %s" % S(r))

# place_at
r = rpc("place_at", ref="Crate", at="10m,10m", anchor="center")
bb = d.getObjectsByLabel("Crate")[0].Shape.BoundBox
check(r["ok"] and abs(bb.Center.x - 10000) < 1e-6 and abs(bb.Center.y - 10000) < 1e-6 and abs(bb.ZMin) < 1e-6,
      "place_at centre at a point (height kept): %s" % S(r))
r = rpc("place_at", ref="Crate", rotation="90deg", anchor="center")
bb = d.getObjectsByLabel("Crate")[0].Shape.BoundBox
check(r["ok"] and abs(bb.XLength - 2000) < 1e-6 and abs(bb.Center.x - 10000) < 1e-6, "place_at rotates about the "
      "anchor: %s" % S(r))
rpc("box", corner="0,0,0", length="400mm", width="400mm", height="200mm", name="Lid")
r = rpc("place_at", ref="Lid", anchor="bottom_center", onto="Crate", onto_anchor="top_center")
lb = d.getObjectsByLabel("Lid")[0].Shape.BoundBox
check(r["ok"] and abs(lb.ZMin - 500) < 1e-6 and abs(lb.Center.x - 10000) < 1e-6, "place_at onto another: %s" % S(r))
wall_fw = d.getObjectsByLabel(fw)[0]
win = [o for o in d.Objects if wall_fw in (getattr(o, "Hosts", None) or [])]
wx = [o.Placement.Base.x for o in win]
r = rpc("place_at", ref=fw, at="0,5m", anchor="min")
check(r["ok"] and "moved with it" in r["summary"], "wall brings windows: %s" % S(r))
check(all(abs(o.Placement.Base.x - x) < 1e-3 for o, x in zip(win, wx)) and all(o.Placement.Base.y > 4000 for o in win),
      "windows moved with the wall: %s" % [o.Placement.Base for o in win])
r = rpc("place_at", ref="Lid")
check(not r["ok"] and "at=" in r["hint"], "place_at needs a goal: %s" % S(r))
r = rpc("place_at", ref="Lid", onto="Lid")
check(not r["ok"], "place_at onto itself: %s" % S(r))

# window_shot / report_log / task_panel / workbench
r = rpc("window_shot", what="dialog")
check(r["ok"] and r["applied"] is False and "dialog" in r["summary"], "window_shot headless: %s" % S(r))
r = rpc("window_shot", path="/nonexistent/dir/x.png")
check(not r["ok"] and "does not exist" in r["error"], "window_shot bad folder: %s" % S(r))
r = rpc("report_log", level="error")
check(r["ok"] and "broken" in r and "headless" in r["summary"], "report_log headless: %s" % S(r))
r = rpc("report_log", level="loud")
check(not r["ok"] and "warning" in r["hint"], "report_log bad level: %s" % S(r))
r = rpc("task_panel")
check(r["ok"] and r["open"] is False, "task_panel read headless: %s" % S(r))
r = rpc("task_panel", action="ok")
check(r["ok"] and r["applied"] is False and "accept" in r["summary"], "task_panel accept headless: %s" % S(r))
r = rpc("task_panel", action="explode")
check(not r["ok"], "task_panel bad action: %s" % S(r))
r = rpc("workbench")
check(r["ok"] and any("TechDraw" in w for w in r["workbenches"]), "workbench list: %s" % S(r)[:150])
r = rpc("workbench", name="drawing")
check(r["ok"] and r["applied"] is False and "TechDraw" in r["summary"], "workbench alias headless: %s" % S(r))
r = rpc("workbench", name="Photoshop")
check(not r["ok"] and "BIM" in r["hint"], "workbench unknown: %s" % S(r))

# preferences (restored afterwards)
r = rpc("preferences")
check(r["ok"] and "decimals" in r["prefs"] and "wall_height" in r["prefs"], "preferences list: %s" % S(r)[:160])
g = FreeCAD.ParamGet("User parameter:BaseApp/Preferences/Units")
had = [x for x in (g.GetContents() or []) if x[1] == "Decimals"]
r = rpc("preferences", action="set", key="decimals", value=3)
check(r["ok"] and g.GetInt("Decimals") == 3, "preferences set decimals: %s" % S(r))
r = rpc("preferences", action="get", key="Units:Decimals")
check(r["ok"] and r["value"] == 3, "preferences raw get: %s" % S(r))
if had:
    g.SetInt("Decimals", had[0][2])
else:
    g.RemInt("Decimals")
gb = FreeCAD.ParamGet("User parameter:BaseApp/Preferences/Mod/BIM")
hadw = [x for x in (gb.GetContents() or []) if x[1] == "WallHeight"]
r = rpc("preferences", action="set", key="wall height", value="2.7m")
check(r["ok"] and abs(gb.GetFloat("WallHeight") - 2700) < 1e-6, "preferences wall height with units: %s" % S(r))
if hadw:
    gb.SetFloat("WallHeight", hadw[0][2])
else:
    gb.RemFloat("WallHeight")
r = rpc("preferences", action="set", key="navigation", value="Paint")
check(not r["ok"] and "blender" in r["hint"], "preferences bad navigation: %s" % S(r))
r = rpc("preferences", action="set", key="theme", value="purple")
check(not r["ok"] and "dark" in r["hint"], "preferences bad theme: %s" % S(r))
r = rpc("preferences", action="set", key="decimals", value=40)
check(not r["ok"], "preferences decimals out of range: %s" % S(r))

# macro (a test-only name, removed at the end)
mname = "aibridge test macro %d" % os.getpid()
r = rpc("macro", action="save", name=mname, code="b = doc.addObject('Part::Box', 'MacroBox')\nb.Length = 77")
check(r["ok"] and os.path.isfile(r["path"]), "macro save: %s" % S(r))
mpath = r.get("path")
r = rpc("macro", action="list")
check(r["ok"] and any(m["name"].startswith(mname) for m in r["macros"]), "macro list")
r = rpc("macro", action="run", name=mname)
mb = d.getObjectsByLabel("MacroBox")
check(r["ok"] and mb and abs(float(mb[0].Length) - 77) < 1e-6, "macro run: %s" % S(r))
r = rpc("macro", action="save", name=mname, code="x = 1")
check(not r["ok"] and "overwrite" in r["hint"], "macro save refuses overwrite: %s" % S(r))
r = rpc("macro", action="save", name=mname + " bad", code="def (:")
check(not r["ok"] and "compile" in r["error"], "macro bad code: %s" % S(r))
# peek runs on a copy: nothing reaches the model, also when its code commits a transaction, saves or opens a model
n_obj, n_undo = len(FreeCAD.ActiveDocument.Objects), FreeCAD.ActiveDocument.UndoCount
r = rpc("peek", code="doc.addObject('Part::Box', 'PeekA'); doc.commitTransaction()\n"
                     "doc.openTransaction('own'); doc.addObject('Part::Box', 'PeekB'); doc.commitTransaction()\n"
                     "App.newDocument('PeekDoc'); result = 5")
dd_ = FreeCAD.ActiveDocument
check(r["ok"] and r.get("result") == 5 and len(dd_.Objects) == n_obj and dd_.getObject("PeekA") is None
      and dd_.getObject("PeekB") is None and dd_.UndoCount == n_undo and "PeekDoc" not in FreeCAD.listDocuments(),
      "peek keeps nothing of code that commits its own transactions or opens a model: %s" % S(r))
fname = dd_.FileName
r = rpc("peek", code="doc.saveAs(%r)" % os.path.join(TMP, "peek_copy.FCStd"))
check(r["ok"] and dd_.FileName == fname and dd_.UndoCount == n_undo and FreeCAD.ActiveDocument is dd_,
      "a save in peek writes its copy; the model keeps its own file: %s" % S(r))
r = rpc("peek", code="result = len(doc.Objects)")
check(r["ok"] and r.get("result") == n_obj, "a plain peek still works: %s" % S(r))
r = rpc("python", code="result = 6*7")
r = rpc("macro", action="save", name=mname + " step", from_step="last", button=1)
check(r["ok"] and "6*7" in open(r["path"]).read() and "would add a toolbar button" in r["summary"],
      "macro from the last python step: %s" % S(r))
spath = r.get("path")
r = rpc("macro", action="run", name="no such macro xyz")
check(not r["ok"] and "macros:" in r["hint"], "macro unknown: %s" % S(r))
for p in (mpath, spath):
    if p and os.path.exists(p):
        os.remove(p)

# depends
rpc("python", code="c = doc.addObject('Part::Circle', 'DepSketch'); c.Radius = 20\n"
                   "e = doc.addObject('Part::Extrusion', 'DepPad'); e.Base = c; e.Dir = Vector(0, 0, 10)")
r = rpc("depends", ref="DepSketch", direction="used_by", picture=1)
check(r["ok"] and any("DepPad" in x for x in r["used_by"]) and os.path.isfile(r.get("picture", "")),
      "depends used_by + graph: %s" % S(r))
r = rpc("depends", ref="Crate")
check(r["ok"] and "breaks nothing" in r["summary"], "depends nothing: %s" % S(r))
r = rpc("depends", ref="Crate", direction="sideways")
check(not r["ok"], "depends bad direction: %s" % S(r))

# doc_info
r = rpc("doc_info", project="Lake villa", client="J. Rao", author="Tester", company="Studio")
check(r["ok"] and d.Meta.get("Project") == "Lake villa" and d.CreatedBy == "Tester" and d.Company == "Studio",
      "doc_info set: %s" % S(r))
r = rpc("doc_info")
check(r["ok"] and r["info"]["client"] == "J. Rao", "doc_info read: %s" % S(r))
r = rpc("doc_info", comment="x" * 600)
check(not r["ok"], "doc_info too long: %s" % S(r))

# doc_diff: saved file vs the open model, and step N vs now
path_a = os.path.join(TMP, "appx.FCStd")
rpc("save_doc", path=path_a)
rpc("set_prop", ref="Crate", prop="Height", value="900mm")
rpc("delete", refs="Lid")
r = rpc("doc_diff", picture=1)
ch = {c["id"]: c["changes"] for c in r.get("changed", [])}
check(r["ok"] and "Lid" in r["removed"] and any("Height" in x for x in ch.get("Crate", [])) and
      os.path.isfile(r.get("picture", "")), "doc_diff saved vs open: %s" % S(r)[:300])
steps = replay.steps(d)
sp = [s for s in steps if s["tool"] == "set_prop"]
r = rpc("doc_diff", step=sp[-1]["n"] - 1) if sp else {"ok": False}
check(r["ok"] and any("Crate" == c["id"] for c in r.get("changed", [])) and "Lid" in r.get("removed", []) and
      abs(float(d.getObjectsByLabel("Crate")[0].Height) - 900) < 1e-6, "doc_diff step vs now, model back: %s" % S(r)[:300])
r = rpc("doc_diff", a="/nonexistent/x.FCStd")
check(not r["ok"] and "no file" in r["error"], "doc_diff missing file: %s" % S(r))

# recover_files: backups appear after saving twice
rpc("save_doc")
rpc("set_prop", ref="Crate", prop="Height", value="950mm")
rpc("save_doc")
r = rpc("recover_files", doc=path_a)
bk = [f for f in r.get("files", []) if f["kind"] == "backup"]
check(r["ok"] and bk, "recover_files lists backups: %s | files in folder %s" % (S(r)[:200], os.listdir(TMP)))
if bk:
    act = FreeCAD.ActiveDocument.Name
    r = rpc("recover_files", doc=path_a, open=bk[0]["id"])
    check(r["ok"] and "copy" in r["summary"] and FreeCAD.ActiveDocument.Name != act, "recover_files opens a copy: %s"
          % S(r))
    FreeCAD.closeDocument(FreeCAD.ActiveDocument.Name)
    FreeCAD.setActiveDocument(act)
r = rpc("recover_files", open="Z9")
check(not r["ok"], "recover_files unknown id: %s" % S(r))

# xref: link a box from another file, list, repath, bind, detach
src = FreeCAD.newDocument("XSrc")
b = src.addObject("Part::Box", "Survey")
b.Length = 123
src.recompute()
src_path = os.path.join(TMP, "survey.FCStd")
src.saveAs(src_path)
src2 = FreeCAD.newDocument("XSrc2")
b2 = src2.addObject("Part::Box", "Survey")
b2.Length = 456
src2.recompute()
src2_path = os.path.join(TMP, "survey2.FCStd")
src2.saveAs(src2_path)
FreeCAD.setActiveDocument(d.Name)
r = rpc("xref", action="link", path=src_path)
lk = d.getObjectsByLabel(r.get("id", "-"))
check(r["ok"] and lk and abs(lk[0].Shape.BoundBox.XLength - 123) < 1e-6, "xref link: %s" % S(r))
r = rpc("xref", action="list")
check(r["ok"] and len(r["refs"]) == 1 and r["refs"][0]["file"].endswith("survey.FCStd"), "xref list: %s" % S(r))
r = rpc("xref", action="reload")
check(r["ok"] and "survey.FCStd" in r["summary"] and abs(lk[0].Shape.BoundBox.XLength - 123) < 1e-6, "xref reload: %s"
      % S(r))
r = rpc("xref", action="repath", path=src2_path)
check(r["ok"] and abs(lk[0].Shape.BoundBox.XLength - 456) < 1e-6, "xref repath: %s" % S(r))
r = rpc("xref", action="bind")
check(r["ok"] and lk[0].LinkedObject.Document is d and rpc("xref")["refs"] == [], "xref bind: %s" % S(r))
r = rpc("xref", action="link", path=src_path)
r = rpc("xref", action="detach")
check(r["ok"] and rpc("xref")["refs"] == [], "xref detach: %s" % S(r))
r = rpc("xref", action="link", path=os.path.join(TMP, "missing.FCStd"))
check(not r["ok"] and "no FreeCAD file" in r["error"], "xref missing file: %s" % S(r))

# copy_to_doc
FreeCAD.setActiveDocument(d.Name)
r = rpc("copy_to_doc", refs="Crate", to="XSrc")
check(r["ok"] and len(src.Objects) == 2, "copy_to_doc: %s" % S(r))
r = rpc("copy_to_doc", refs="Crate", to=d.Name)
check(not r["ok"] and "active" in r["error"], "copy_to_doc same doc: %s" % S(r))
r = rpc("copy_to_doc", refs="Crate", to="Nowhere")
check(not r["ok"] and "survey" in r["hint"], "copy_to_doc unknown doc: %s" % S(r))

# recent_files (recent list restored afterwards)
rg = FreeCAD.ParamGet("User parameter:BaseApp/Preferences/RecentFiles")
keep = [x for x in (rg.GetContents() or []) if x[1].startswith("MRU")]
for t, k, v in keep:
    rg.RemString(k)
rg.SetString("MRU0", src_path)
rg.SetString("MRU1", path_a)
r = rpc("recent_files")
check(r["ok"] and [f["name"] for f in r["files"]] == ["survey.FCStd", "appx.FCStd"], "recent_files list: %s" % S(r))
r = rpc("recent_files", open="today's survey")
check(r["ok"] and "survey.FCStd" in r["summary"], "recent_files open by words: %s" % S(r))
r = rpc("recent_files", open="villa plans")
check(not r["ok"] and "survey" in r["hint"], "recent_files no match: %s" % S(r))
for t, k, v in [x for x in (rg.GetContents() or []) if x[1].startswith("MRU")]:
    rg.RemString(k)
for t, k, v in keep:
    rg.SetString(k, v)

# addons
r = rpc("addons")
check(r["ok"] and any(a["name"] == "fasteners" for a in r["addons"]), "addons list: %s" % S(r)[:160])
r = rpc("addons", name="nope-addon")
check(not r["ok"] and "installed" in r["hint"], "addons unknown: %s" % S(r))
r = rpc("addons", install="Render")
check(r["ok"] and r["applied"] is False and "go-ahead" in r["summary"], "addons install needs the user: %s" % S(r))

# every tool documented with every argument and an example
from aibridge import registry
from aibridge.tools import app_x
mine = [n for n, t in registry.TOOLS.items() if t["module"].endswith("app_x")]
missing = ["%s.%s" % (n, a) for n in mine for a in list(registry.TOOLS[n]["args"]) + ["example"]
           if a not in app_x.DOCS.get(n, {})]
check(len(mine) == 20 and not missing, "20 tools, all args documented: %d %s" % (len(mine), missing))
print("ALL OK" if not bad else "FAILS: %s" % bad)
_harness.finish(bad)
