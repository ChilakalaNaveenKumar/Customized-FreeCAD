"""Read-only tools never move the step timeline; the AI panel can't move it while bridge calls are running."""
import json, os, sys, tempfile, time
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "AIBridge"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import _harness
import FreeCAD
from aibridge import registry, replay, server
server.load_tools()
replay.ROOT = tempfile.mkdtemp()
TMP = tempfile.mkdtemp()
bad = []
def rpc(_t, **a):
    return server.handle_line(json.dumps({"id": 1, "tool": _t, "args": a}))["result"]
def check(c, m):
    print(("ok   " if c else "FAIL ") + m)
    if not c: bad.append(m)

# the R2 session's turn 1, same calls and arguments
rpc("new_doc", name="R2")
d = FreeCAD.ActiveDocument
rpc("plan_room", name="Living", corner="0,0", width="6m", depth="4.5m")
rpc("plan_room", name="Kitchen", corner="0,4.5m", width="6m", depth="3.5m")
rpc("plan_room", name="Bedroom1", corner="6m,0", width="4m", depth="4m")
rpc("plan_room", name="Bedroom2", corner="6m,4m", width="4m", depth="4m")
rpc("plan_summary")
rpc("walls_from_plan", height="3m")
rpc("door", wall="Exterior wall", at="3m,-100mm", width="1m", height="2.1m")
rpc("window", wall="Exterior wall", at="8m,-100mm", width="1.5m", height="1.2m", sill="900mm")
rpc("window", wall="Exterior wall", at="8m,8.1m", width="1.5m", height="1.2m", sill="900mm")
check(len(replay.steps(d)) == 9 and replay.rewound_at(d) is None, "build: 9 steps, at the latest")


def where():
    return (replay.rewound_at(d), len(replay.steps(d)), d.UndoCount, d.RedoCount, len(d.Objects),
            FreeCAD.ActiveDocument is d)


W = "Exterior wall"
# safe, minimal args; heavy/external/file tools get an argument they refuse before doing any work
ARGS = {
    "addons": {}, "analyze": {}, "animate": {"kind": "bogus"}, "appearance": {"style": "bogus"},
    "background": {"style": "bogus"}, "bill_of_materials": {}, "blender_live": {"view": "bogus"},
    "cam_simulate": {"job": "NoSuchJob"}, "camera": {"action": "bogus"}, "clash": {}, "clip_plane": {"state": "on"},
    "copy_to_doc": {"refs": W, "to": "NoSuchDoc"}, "depends": {"ref": W}, "doc_close": {"doc": "NoSuchDoc"},
    "doc_diff": {"step": 6}, "doc_list": {}, "doc_switch": {"doc": "NoSuchDoc"}, "drc": {}, "drone_calc": {"motors": 0},
    "elec_bom": {}, "erc": {}, "export_file": {"path": os.path.join(TMP, "x.bogusext")},
    "fem_results": {"query": "bogus"}, "find": {"region": "-1m,-1m; 0.5m,0.5m"}, "focus": {"target": W, "zoom": 0},
    "focus_area": {}, "gerber_export": {}, "get_prop": {"ref": W}, "hide": {"refs": "Living label"},
    "how_to": {"query": "wall"}, "inspect": {"deep": 1}, "isolate_view": {"restore": 1},
    "kicad_model": {}, "look": {"view": "iso"}, "macro": {}, "mass_props": {"refs": W}, "measure": {"refs": W},
    "named_view": {}, "netlist": {}, "new_doc": None, "open_doc": {"path": os.path.join(TMP, "missing.FCStd")},
    "panorama": {}, "plan_summary": {}, "preferences": {}, "present": {"view": "bogus"},
    "print_export": {"refs": W, "format": "bogus"}, "print_sheet": {"pages": "NoSuchPage"}, "recent_files": {},
    "recompute": {}, "recover_files": {"limit": 1}, "redo": {}, "render": {"quality": "bogus"},
    "replay_apply": {}, "replay_goto": {"n": 99}, "replay_list": {}, "report_log": {"lines": 5},
    "save_as": {"path": os.path.join(TMP, "copy.FCStd"), "copy": 1}, "save_doc": {},
    "scene": {"action": "bogus"}, "select": {"refs": W}, "selection_info": {}, "show": {"refs": "Living label"},
    "slice_print": {"part": "NoSuchPart"}, "snap_points": {"refs": W, "limit": 3}, "spice_sim": {"analysis": "bogus"},
    "stage": {"name": "bogus"}, "state": {}, "step_delete": {"n": 99}, "step_edit": {"n": 99},
    "surface_analysis": {"ref": W}, "task_panel": {}, "undo": None, "undo_steps": {"n": 0},
    "verify": {"views": "iso,top"}, "walkthrough": {"eye": "10m"}, "window_shot": {"path": os.path.join(TMP, "x.txt")}, "window_status": {}, "window_wait": {"timeout": 1},
    "window_play": {"wait": 1, "pause": 0.1},
    "workbench": {},
    "compare_levels": {}, "describe": {"ref": W}, "edit_options": {"ref": W}, "levels": {},
    "objects_at": {"at": "1m,1m"}, "relation": {"a": W, "b": "Living label"}, "room_summary": {"room": "Living"},
    "storey_check": {}, "where": {"refs": W}, "perf_settings": {"action": "show"},
    "asset_find": {"query": "chair", "limit": 2}, "check": {"scope": "structure"}, "deliver": {},
    "kicad_check": {"path": os.path.join(TMP, "none.kicad_pcb")}, "kicad_fab": {"path": os.path.join(TMP, "none.kicad_pcb")},
    "kicad_footprint": {"query": "bogus_fp", "limit": 1}, "kicad_route": {"path": os.path.join(TMP, "none.kicad_pcb")},
    "kicad_write": {"ref": "NoSuchSchematic"}, "peek": {"code": "print(len(doc.Objects))"}, "playbook": {},
    "print_check": {"refs": "NoSuchPart"}, "science_handoff": {"topic": "protein"}, "std_part_sizes": {"kind": "bogus"},
    "spec_show": {},
}
# by design these move the model or the active document; they are only called with arguments they refuse above
SKIP = {"new_doc": "makes a new active document", "undo": "takes the last step off on purpose"}

ro = sorted(n for n, t in registry.TOOLS.items() if not t["mutates"])
check(len(ro) > 50, "%d read-only tools registered" % len(ro))
missing = [n for n in ro if n not in ARGS]
check(not missing, "every read-only tool has test args (add safe ones for: %s)" % ", ".join(missing))
for name in ro:
    if name in SKIP or name not in ARGS:
        continue
    before = where()
    t0 = time.time()
    r = rpc(name, **ARGS[name])
    after = where()
    if FreeCAD.ActiveDocument is not d:
        FreeCAD.setActiveDocument(d.Name)
    check(after == before, "%s leaves the timeline alone (%s, %.1fs): %s" % (
        name, "ok" if r.get("ok") else "refused", time.time() - t0,
        "" if after == before else "before %s after %s" % (before, after)))

# the R2 rewind: the panel's Play timer stepped the timeline while a bench drove the bridge over the socket.
# A panel move (anything called from aibridge.chat) is refused while bridge calls are running or just ran.
panel = {"__name__": "aibridge.chat", "replay": replay}
exec("def panel_goto(doc, n):\n    return replay.goto(doc, n)\n", panel)
rpc("state")
r = panel["panel_goto"](d, 0)
check(not r.get("ok") and r.get("code") == "ai_busy" and replay.rewound_at(d) is None and d.UndoCount == 8,
      "panel goto right after a bridge call is refused: %s" % r.get("error"))
replay._rpc_at[0] = time.time() - replay.RPC_QUIET - 1
r = panel["panel_goto"](d, 4)
check(r.get("ok") and replay.rewound_at(d) == 4, "panel goto once the bridge is quiet works: %s" % r.get("summary"))
r = rpc("replay_goto", n=9)
check(r.get("ok") and replay.rewound_at(d) is None and d.UndoCount == 8, "the AI's own replay_goto is never refused")

print("ALL OK" if not bad else "FAILS: %s" % bad)
_harness.finish(bad)
