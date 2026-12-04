import json, os, time, urllib.request, urllib.parse
C = "/Users/chilakalanaveenkumar/workarea/ai-cad/aibridge/kb/"
cmds = json.load(open(C + "raw/commands_raw.json"))["commands"]
pre = ("Arch", "BIM", "Draft", "Part", "PartDesign", "Sketcher", "TechDraw", "Spreadsheet", "CAM", "Mesh", "Assembly", "Surface", "Std", "IFC", "Points", "FEM", "Material", "Measure", "OpenSCAD")
extra = ["Workbench_BIM", "BIM_Workbench", "Draft_Workbench", "Arch_Workbench", "Part_Workbench", "PartDesign_Workbench", "Sketcher_Workbench", "TechDraw_Workbench", "Draft_Snap", "Draft_WorkingPlane", "Draft_Scripting", "Draft_API", "Arch_Scripting", "Draft_ShapeString", "Units", "Property_editor", "Expressions", "Scripting_examples", "Topological_data_scripting", "Draft_Layer", "Draft_AnnotationStyleEditor", "Draft_Dimension", "IFC", "Import_Export", "Draft_ArrayTools",
         "FEM_Workbench", "FEM_tutorial", "FEM_Solver_CalculiX", "CAM_Workbench", "Assembly_Workbench", "TechDraw_PageDefault",
         "PartDesign_Body", "Sketcher_scripting", "Fasteners_Workbench", "SheetMetal_Workbench", "Gears_Workbench",
         "Lattice2_Workbench", "Curves_Workbench", "Reinforcement_Workbench", "Cables_Workbench", "Dodo_Workbench",
         "A2plus_Workbench", "Woodworking_Workbench", "KicadStepUp_Workbench", "Render_Workbench", "FEM_Mesh_Gmsh",
         "TechDraw_ProjectionGroup", "TechDraw_LengthDimension", "Assembly_CreateJointFixed", "Spreadsheet_Workbench"]
order = {"Part": 0, "Spreadsheet": 1, "Points": 1, "Surface": 1, "TechDraw": 2, "Sketcher": 3, "Std": 4}
names = extra + sorted([k for k in cmds if k.split("_")[0] in pre], key=lambda k: order.get(k.split("_")[0], 0))
os.makedirs(C + "cache", exist_ok=True)
ok = miss = 0
for n in names:
    f = C + "cache/" + n + ".wiki"
    if os.path.exists(f): continue
    url = "https://wiki.freecad.org/index.php?title=" + urllib.parse.quote(n) + "&action=raw"
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "freecad-kb-builder/0.1"})
        t = urllib.request.urlopen(req, timeout=20).read().decode("utf8", "replace")
        if len(t) < 80: t = ""
    except Exception as e:
        t = ""
    open(f, "w").write(t)
    ok += bool(t); miss += (not t)
    time.sleep(1)
print("done", ok, miss)
