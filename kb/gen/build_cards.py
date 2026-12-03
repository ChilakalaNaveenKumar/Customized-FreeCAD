import json, os, re, sys, glob
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import wiki, snips, recipes, pitfalls
K = os.path.dirname(os.path.dirname(os.path.abspath(__file__))) + "/"
raw_c = json.load(open(K + "raw/commands_raw.json"))
cmds = raw_c["commands"]; wbs = raw_c["workbenches"]
objs = {}
for ln in open(K + "raw/objects.jsonl"):
    r = json.loads(ln)
    if "key" in r: objs[r["key"]] = r["val"]
api = {}
for f in glob.glob(K + "raw/api/*.json"):
    api[os.path.basename(f)[:-5]] = json.load(open(f))
VER = {}
vf = K + "raw/verify_results.jsonl"
if os.path.exists(vf):
    for ln in open(vf):
        r = json.loads(ln)
        if "ok" in r: VER[r["id"]] = r
PFX = {"Arch": "BIM", "BIM": "BIM", "IFC": "BIM", "Draft": "Draft", "Part": "Part", "PartDesign": "PartDesign", "Sketcher": "Sketcher", "TechDraw": "TechDraw",
       "Spreadsheet": "Spreadsheet", "CAM": "CAM", "FEM": "Fem", "Mesh": "Mesh", "MeshPart": "Mesh", "Assembly": "Assembly", "Std": "Core", "Surface": "Surface",
       "OpenSCAD": "OpenSCAD", "Robot": "Robot", "Points": "Points", "Reen": "ReverseEngineering", "Test": "Test", "ACADFeel": "AutoCADFeel", "Inspection": "Inspection",
       "Materials": "Material", "Material": "Material", "Start": "Core", "NaviCubeDraggableCmd": "Core"}
UNITS = {"Length": "mm", "Distance": "mm", "Angle": "deg", "Area": "mm^2", "Volume": "mm^3", "Speed": "mm/s", "Pressure": "MPa", "Force": "N", "Mass": "kg"}
def short(s, n): s = re.sub(r"\s+", " ", s or "").strip(); return s if len(s) <= n else s[:n - 1].rstrip() + "."
def clean_text(s): return re.sub(r"&", "", s or "").replace("...", "").strip()
membership = {}
for wn, info in wbs.items():
    for tb, cl in info.get("toolbars", {}).items():
        for c in cl:
            membership.setdefault(c, []).append((wn.replace("Workbench", ""), tb))
PIT = [("Arch_Wall|Arch.Wall", ["wire_makeface_solid", "wall_align_side"]), ("Roof", ["roof_default_run", "recompute_before_use"]), ("Window|Door", ["click_placement_height", "door_needs_hosts"]),
       ("Space", ["space_needs_solid"]), ("Clone", ["clones_unreliable"]), ("Spreadsheet", ["units_spreadsheet_mm"]), ("SectionPlane", ["section_objects_list"]),
       ("Floor|Building|Site|BuildingPart", ["level_group_placement", "ifc_hierarchy"]), ("Sketch", ["sketch_attachment_support"]), ("Structure|Slab", ["slab_needs_face"])]
def pits(key, gui=False):
    r = []
    for pat, ids in PIT:
        if re.search(pat, key): r += ["pitfall:" + i for i in ids]
    if gui and key.startswith(("Draft_", "Arch_", "BIM_")): r += ["pitfall:draft_fields_focus", "pitfall:esc_focus"]
    return r[:3]
def ver(id, snippet):
    if not snippet: return False, "none", None
    v = VER.get(id)
    if v is None: return False, "pending", None
    return v["ok"], ("pass" if v["ok"] else "fail"), v.get("error")
cards = {"commands": [], "objects": [], "api": [], "recipes": [], "pitfalls": []}
snip_out = []
def add_snip(id, py, chk=None):
    if py: snip_out.append({"id": id, "python": py, "check": chk})
# ---- commands
for name, c in sorted(cmds.items()):
    pf = name.split("_")[0]
    wbp = PFX.get(pf, "Core")
    mem = membership.get(name, [])
    tb = [w + "/" + t for w, t in mem if w.lower().startswith(wbp.lower()[:4]) or wbp == "Core"][:2] or ["%s/%s" % m for m in mem[:2]]
    a = c.get("active", {})
    sel = "unknown"
    if a.get("nosel") is True: sel = "none"
    elif a.get("nosel") is False and a.get("sel") is True: sel = "required"
    w = wiki.parse(name)
    title = "%s: %s" % (name, clean_text(c.get("menuText", "")) or name)
    py = snips.Cm.get(name)
    gui_py = 'import FreeCADGui as Gui\nGui.runCommand("%s", 0)' % name
    ok, vs, err = ver("cmd:" + name, py)
    what = short(c.get("toolTip") or c.get("statusTip") or title, 220)
    card = {"id": "cmd:" + name, "kind": "command", "title": title, "workbench": wbp, "what": what,
            "when_to_use": short(w["desc"], 300) if w else "", "inputs": {"selection": sel, "shortcut": c.get("shortcut", ""), "menu_toolbar": tb},
            "steps": (w["usage"] if w else []), "options": (w["options"] if w else []),
            "python": py or gui_py, "python_kind": "api" if py else "gui-only", "wiki_example": (w["example"] if w else ""),
            "limitations": (w["limits"] if w else []), "related": [], "pitfalls": pits(name, True), "tags": clean_text(c.get("menuText", "")).lower(),
            "source": "FreeCAD 1.1.4 runtime" + (" + wiki.freecad.org/" + name if w else ""), "verified": ok, "verify": vs if py else "gui-only"}
    if err: card["verify_error"] = err
    if not card["steps"]: del card["steps"]
    cards["commands"].append(card)
    add_snip("cmd:" + name, py)
# ---- objects
NOISE = {"Proxy", "Shape", "Label2", "ExpressionEngine", "_ElementMapVersion", "Visibility", "ShapeMaterial", "IfcData", "IfcProperties", "GlobalId", "Tag", "ObjectType", "Description", "HiRes", "CloneOf", "Axis", "StandardCode", "Placement"}
GENERIC = {"Base", "Component", "IFC", "IFC Attributes", "", "Blocks"}
for key, v in sorted(objs.items()):
    if key == "_supported" or "props" not in v: continue
    mod, nm = key.split(".", 1)
    cmdname = "%s_%s" % (mod, nm.split(".")[0])
    w = wiki.parse(cmdname)
    props = [p for p in v["props"] if "name" in p and p["name"] not in NOISE and "Hidden" not in p.get("status", []) or (p.get("name") in ("Placement",))]
    own = [p for p in props if p["group"] not in GENERIC]
    gen = [p for p in props if p["group"] in GENERIC and p["name"] in ("Base", "Additions", "Subtractions", "Material", "IfcType", "Label", "Placement")]
    sel = (own + gen)[:12]
    plist = []
    for p in sel:
        t = p["type"].replace("App::Property", "").replace("Part::Property", "")
        e = {"name": p["name"], "type": p["type"], "unit": UNITS.get(t, ""), "default": (p["default"] or "")[:40], "meaning": short(p["doc"], 85)}
        if p.get("enum"): e["enum"] = p["enum"][:8] + (["..(%d)" % len(p["enum"])] if len(p["enum"]) > 8 else [])
        plist.append(e)
    py = snips.O.get(key)
    ok, vs, err = ver("obj:" + key, py)
    c0 = cmds.get(cmdname, {})
    what = short((c0.get("toolTip") if c0 else "") or (w["desc"] if w else "") or "%s document object" % v["typeid"], 220)
    card = {"id": "obj:" + key, "kind": "object", "title": "%s object (%s)" % (key, v["typeid"]), "workbench": PFX.get(mod, "Core") if mod != "Std" else "Core",
            "what": what, "when_to_use": short(w["desc"], 300) if w else "", "inputs": {"create": py.split("\n")[-1][:160] if py else ""}, "properties": plist,
            "prop_count": len(v["props"]), "prop_names": [p["name"] for p in v["props"] if "name" in p][:120],
            "python": py or "", "related": (["cmd:" + cmdname] if cmdname in cmds else []), "pitfalls": pits(key), "tags": key.lower().replace(".", " "),
            "source": "FreeCAD 1.1.4 runtime property dump" + (" + wiki.freecad.org/" + cmdname if w else ""), "verified": ok, "verify": vs}
    if err: card["verify_error"] = err
    cards["objects"].append(card)
    add_snip("obj:" + key, py)
# link commands -> objects
for c in cards["commands"]:
    k = c["id"][4:].replace("_", ".", 1)
    if any(o["id"] == "obj:" + k for o in cards["objects"]): c["related"].append("obj:" + k)
# ---- api
used = {}
for d in (snips.O, snips.Cm):
    for k, code in d.items():
        for m in re.finditer(r"\b(Draft|Arch)\.(\w+)\(", code): used.setdefault("%s.%s" % m.groups(), k)
for mod, items in sorted(api.items()):
    if isinstance(items, dict): continue
    for it in items:
        name = it["name"]
        if mod in ("draftutils.utils", "draftutils.gui_utils", "Part.BRepOffsetAPI") and name[0].isupper(): continue
        sig = it["sig"] or (it["doc"].split("\n")[0].split(" -- ")[0][:120] if it["doc"] and "(" in it["doc"].split("\n")[0][:60] else "")
        k = "%s.%s" % (mod, name)
        py = None
        if k in snips.A:
            py = snips.A[k]
        elif k in used:
            src = used[k]; py = snips.O.get(src) or snips.Cm.get(src)
        ok, vs, err = ver("api:" + k, py)
        card = {"id": "api:" + k, "kind": "api", "title": "%s.%s%s" % (mod, name, "" if it["kind"] == "function" else " (class)"),
                "workbench": {"Arch": "BIM", "ArchCommands": "BIM", "ArchComponent": "BIM", "importIFC": "BIM", "exportIFC": "BIM", "Draft": "Draft", "DraftVecUtils": "Draft", "DraftGeomUtils": "Draft", "importDXF": "Draft", "FreeCAD": "Core", "Units": "Core", "Part": "Part", "Sketcher": "Sketcher", "TechDraw": "TechDraw", "CAM": "CAM", "Mesh": "Mesh", "Import": "Core", "Spreadsheet": "Spreadsheet", "Measure": "Core"}.get(mod.split(".")[0], "Core"),
                "what": short(it["doc"], 260) or "%s in %s" % (it["kind"], mod), "inputs": sig[:200],
                "python": py or "", "related": [], "pitfalls": [], "tags": ("%s %s %s" % (mod, name, re.sub("([a-z])([A-Z])", r"\1 \2", name).replace("_", " "))).lower(),
                "source": "FreeCAD 1.1.4 runtime inspect", "verified": ok, "verify": vs}
        if it.get("methods"): card["methods"] = [m[0] + ": " + short(m[1], 60) for m in it["methods"][:25]]
        if err: card["verify_error"] = err
        cards["api"].append(card)
        add_snip("api:" + k, py)
apiids = {c["id"] for c in cards["api"]}
for grp in ("commands", "objects"):
    for c in cards[grp]:
        for m in re.finditer(r"\b(Draft|Arch)\.(\w+)\(", c.get("python", "")):
            i = "api:%s.%s" % m.groups()
            if i in apiids and i not in c["related"]: c["related"].append(i)
# ---- recipes / pitfalls
for rcp in recipes.R:
    rel = list(rcp["related"])
    for m in re.finditer(r"\b(Draft|Arch)\.(\w+)\(", rcp["python"]):
        i = "api:%s.%s" % m.groups()
        if i in apiids and i not in rel: rel.append(i)
    ok, vs, err = ver(rcp["id"], rcp["python"]) if not rcp["gui_only"] else (False, "gui-only", None)
    card = {"id": rcp["id"], "kind": "recipe", "title": rcp["title"], "workbench": rcp["workbench"], "what": rcp["what"], "when_to_use": rcp["when_to_use"],
            "steps": rcp["steps"], "python": rcp["python"], "bridge_tool": rcp["bridge"], "related": rel[:7], "pitfalls": rcp["pitfalls"], "tags": rcp["tags"],
            "source": "curated + verified on FreeCAD 1.1.4", "verified": ok, "verify": vs}
    if not rcp["steps"]: del card["steps"]
    if not rcp["bridge"]: del card["bridge_tool"]
    if err: card["verify_error"] = err
    cards["recipes"].append(card)
    if not rcp["gui_only"]: add_snip(rcp["id"], rcp["python"], rcp["check"])
for pt in pitfalls.P:
    py = pt["python"]; ok, vs, err = ver(pt["id"], py) if py else (False, "none", None)
    card = {"id": pt["id"], "kind": "pitfall", "title": pt["title"], "workbench": pt["workbench"], "what": pt["what"], "fix": pt["fix"], "python": py,
            "related": pt["related"], "tags": pt["tags"], "source": pt["source"], "verified": ok, "verify": vs}
    if err: card["verify_error"] = err
    cards["pitfalls"].append(card); add_snip(pt["id"], py, pt["check"])
# ---- the AI bridge's own tools (fcad <tool>): what each does and what its arguments mean
cards["tools"] = []
if os.path.exists(K + "raw/bridge_tools.json"):
    for name, t in sorted(json.load(open(K + "raw/bridge_tools.json")).items()):
        docs = t.get("docs") or {}
        args = ["%s%s%s" % (a, "" if a in t["required"] else "=%s" % (json.dumps(v) if v is not None else "None"),
                            (": " + str(docs[a])) if a in docs else "") for a, v in t["args"].items()]
        extra = ["%s: %s" % (k2, v2) for k2, v2 in docs.items() if k2 not in t["args"] and k2 != "example"]
        cards["tools"].append({"id": "tool:" + name, "kind": "bridge tool", "title": "fcad %s" % name,
                               "workbench": "AIBridge", "what": t["summary"], "when_to_use": t["summary"],
                               "steps": args + extra, "bridge_tool": "fcad %s %s" % (name, docs.get("example", "")),
                               "related": [], "tags": "%s %s" % (name.replace("_", " "), t["summary"].lower()),
                               "source": "AIBridge registry + tooldocs", "verified": True,
                               "verify": "read-only" if not t["mutates"] else "changes the model (one undoable step)"})
os.makedirs(K + "cards", exist_ok=True)
for k, v in cards.items():
    with open(K + "cards/%s.jsonl" % k, "w") as f:
        for c in v: f.write(json.dumps(c, ensure_ascii=True, separators=(",", ":")) + "\n")
with open(K + "raw/snips_all.jsonl", "w") as f:
    for s in snip_out: f.write(json.dumps(s) + "\n")
print({k: len(v) for k, v in cards.items()}, "snippets", len(snip_out), "verified-results", len(VER))
