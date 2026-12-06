"""The scenarios of run_e2e.sh. Every model action is a real `client/fcad` call, sent the way the chat panel has
claude send it (a turn begins with Pipeline.begin, the calls go to the worker's port with AIBRIDGE_PIPE=1, the turn
ends with Pipeline.end_turn). The window is asked what it holds with the read-only e2e_probe tool."""
import glob
import json
import os
import signal
import subprocess
import sys
import threading
import time

RUN = os.environ["E2E_RUN"]
PORT = int(os.environ["E2E_PORT"])
WPID = int(os.environ["E2E_WINDOW_PID"])
AIB = os.environ["E2E_AIB"]
HERE = os.path.dirname(os.path.abspath(__file__))
FCAD = os.path.join(AIB, "client", "fcad")
FREECADCMD = os.path.join(os.environ["E2E_APP"], "Contents", "Resources", "bin", "freecadcmd")
LIMIT = float(os.environ.get("E2E_TIMEOUT", "180"))
CLAUDE_LIMIT = float(os.environ.get("E2E_CLAUDE_TIMEOUT", "420"))
CLAUDE_MODEL = "claude-fable-5-2"
CLAUDE_TEXT = "make a 4 m x 3 m room called Test"
ONLY = [x for x in os.environ.get("E2E_ONLY", "").split(",") if x]
PIPE_DIR = os.path.join(RUN, "pipe")
OUT_DIR = os.path.join(RUN, "out")
SNAP = open(os.path.join(HERE, "e2e_snap.py"), encoding="utf-8").read()
CALLS = open(os.path.join(RUN, "calls.log"), "a", encoding="utf-8")
BASE_ENV = {k: v for k, v in os.environ.items() if k not in ("AIBRIDGE_PIPE", "AIBRIDGE_PORT")}


class Stop(Exception):
    """The scenario cannot go on (a step it needs failed, or its time is up)."""


deadline = [0.0]
turn = {"port": PORT, "piped": False}
worker_pids = []
checks = []


def left():
    r = deadline[0] - time.time()
    if r <= 0:
        raise Stop("the scenario passed its time limit")
    return r


def check(ok, what, detail=None):
    ok = bool(ok)
    line = ("ok    " if ok else "FAIL  ") + what + ("" if ok or detail is None else "  <- %s" % (short(detail, 700),))
    print(line, flush=True)
    CALLS.write(line + "\n")
    checks.append((ok, what if ok or detail is None else "%s  <- %s" % (what, short(detail, 300))))
    return ok


def need(ok, what, detail=None):
    if not check(ok, what, detail):
        raise Stop(what)


def short(x, n=400):
    s = x if isinstance(x, str) else json.dumps(x, default=str)
    return s if len(s) <= n else s[:n] + "..."


def said(r):
    return {k: r[k] for k in ("ok", "code", "summary", "error", "hint", "model_changed") if k in r}


# ------------------------------------------------------------------ the fcad command, as the AI runs it
def fcad_argv(tool, args):
    return [FCAD, tool] + ["%s=%s" % (k, v if isinstance(v, str) else json.dumps(v)) for k, v in args.items()]


def fcad_env(port, piped):
    env = dict(BASE_ENV, AIBRIDGE_PORT=str(port))
    if piped:
        env["AIBRIDGE_PIPE"] = "1"
    return env


def fcad(port, piped, tool, stdin=None, limit=200, **args):
    t0 = time.time()
    try:
        p = subprocess.run(fcad_argv(tool, args), input=stdin, capture_output=True, text=True,
                           env=fcad_env(port, piped), timeout=min(limit, left()))
    except subprocess.TimeoutExpired:
        CALLS.write("%6.1fs  :%d fcad %s %s -> no answer\n" % (time.time() - t0, port, tool, short(args, 200)))
        raise Stop("fcad %s did not answer in time" % tool)
    lines = [ln for ln in p.stdout.splitlines() if ln.strip()]
    try:
        res = json.loads(lines[-1])
    except (IndexError, ValueError):
        res = {"ok": False, "error": "fcad printed no JSON", "stdout": p.stdout[-500:], "stderr": p.stderr[-500:]}
    res["_seconds"] = round(time.time() - t0, 2)
    shown = short(args, 70 if tool == "e2e_probe" else 300)   # a probe's code is the test's own text
    CALLS.write("%6.1fs  :%d%s fcad %s %s -> %s\n" % (res["_seconds"], port, " piped" if piped else "", tool,
                                                     shown, short(res, 600)))
    CALLS.flush()
    return res


def ai(tool, **args):
    """One call by the AI in the current turn."""
    return fcad(turn["port"], turn["piped"], tool, **args)


def probe(code, limit=60):
    r = fcad(PORT, False, "e2e_probe", limit=limit, code=code)
    if not r.get("ok"):
        raise Stop("the window did not answer a probe: %s" % short(said(r)))
    return r.get("result")


BEGIN = """
from aibridge import pipeline, server
d = App.ActiveDocument
port = None
if d is not None and App.ParamGet(server.PARAM).GetBool("Pipeline", True):
    port = pipeline.PIPE.begin(d)
p = pipeline.PIPE.proc
result = {"port": port, "worker_pid": p.pid if p is not None and p.poll() is None else None}
"""


def begin_turn():
    """What chat.send does before it starts claude: with a model open the AI gets the worker's port."""
    r = probe(BEGIN)
    if r["worker_pid"] and r["worker_pid"] not in worker_pids:
        worker_pids.append(r["worker_pid"])
        with open(os.path.join(RUN, "pids"), "a") as f:
            f.write("%d worker\n" % r["worker_pid"])
    turn.update(port=r["port"] or PORT, piped=bool(r["port"]))
    return turn["piped"]


def end_turn():
    """What chat._done does when claude exits."""
    if turn["piped"]:
        probe("from aibridge import pipeline\npipeline.PIPE.end_turn()")
    turn.update(port=PORT, piped=False)


WSTATE = SNAP + """
from aibridge import pipeline, replay
P = pipeline.PIPE
d = App.ActiveDocument
result = {"docs": sorted(App.listDocuments()), "doc": d.Name if d is not None else None,
          "pipe": {"pending": P.pending(), "have": P.have, "floor": P.floor, "broken": P.broken, "stale": P.stale,
                   "ready": P.ready, "doc": P.doc, "opening": P._opening is not None, "worker": P.running()}}
if d is not None:
    result.update(label=d.Label, file=d.FileName, objects=snap(d), undo=list(d.UndoNames), redo=list(d.RedoNames),
                  steps=[[s["n"], s["tool"], s.get("undo_name")] for s in replay.steps(d)],
                  at=replay.rewound_at(d), replay_dir=replay.replay_dir(d), modified=Gui.getDocument(d.Name).Modified)
"""


def window():
    return probe(WSTATE)


def worker_objects():
    """The worker's model, read the way the AI reads it: fcad peek."""
    r = ai("peek", stdin=SNAP + "\nresult = snap(doc)\n")
    need(r.get("ok") and isinstance(r.get("result"), list), "the AI can read its own model (peek)", said(r))
    return r["result"]


def differences(a, b, an="window", bn="worker"):
    out = []
    ka = {(e["label"], e["type"]): e for e in a}
    kb = {(e["label"], e["type"]): e for e in b}
    for k in sorted(set(ka) | set(kb)):
        if k not in ka:
            out.append("%s %s only in the %s" % (k[1], k[0], bn))
        elif k not in kb:
            out.append("%s %s only in the %s" % (k[1], k[0], an))
        elif ka[k] != kb[k]:
            out.append("%s differs: %s %s, %s %s" % (k[0], an, {x: ka[k][x] for x in ka[k] if ka[k][x] != kb[k].get(x)},
                                                    bn, {x: kb[k][x] for x in kb[k] if kb[k][x] != ka[k].get(x)}))
    if not out and len(a) != len(b):
        out.append("%d objects in the %s, %d in the %s (same labels twice)" % (len(a), an, len(b), bn))
    return out


def settle():
    """Every step the AI made is in the window (the AI's own window_wait), and no hand-over is in flight."""
    r = ai("window_wait", timeout=60)
    need(r.get("ok"), "window_wait: every step reached the window", said(r))
    while True:
        w = window()
        if not w["pipe"]["pending"] and not w["pipe"]["opening"]:
            return w
        left()
        time.sleep(0.3)


def same_both(what):
    w = settle()
    d = differences(w.get("objects") or [], worker_objects())
    check(not d, "%s: window and worker hold the same objects and volumes" % what, d)
    return w


def fresh(name):
    """A new model for a scenario, made by the AI. Without a model open the chat does not use the worker for that
    turn, so the model is made in the window and the next turn is the one that runs in the worker."""
    end_turn()
    begin_turn()
    r = ai("new_doc", name=name)
    need(r.get("ok"), "new_doc %s" % name, said(r))
    if not turn["piped"]:
        end_turn()
        begin_turn()
    need(turn["piped"], "with a model open the turn runs in the AI's worker (port %s)" % turn["port"])


def labels(w):
    return [e["label"] for e in w.get("objects") or []]


def by_label(w, label):
    hit = [e for e in w.get("objects") or [] if e["label"] == label]
    return hit[0] if len(hit) == 1 else None


def box(name, x):
    r = ai("box", corner="%s,0,0" % x, length="1m", width="1m", height="1m", name=name)
    need(r.get("ok"), "box %s" % name, said(r))


def step_files():
    return sorted(glob.glob(os.path.join(PIPE_DIR, "*_*.pkl")))


# ------------------------------------------------------------------ scenarios
def s_start():
    t0 = time.time()
    r = {}
    while time.time() - t0 < min(150, left()):
        r = fcad(PORT, False, "ping", limit=10)
        if r.get("ok"):
            break
        if not alive(WPID):
            break
        time.sleep(1)
    need(r.get("ok"), "the test's FreeCAD answers fcad ping on port %d (%.0f s after launch)" % (PORT, time.time() - t0),
         said(r) if alive(WPID) else "the FreeCAD process is gone; see window.out")
    me = probe("import os\nfrom PySide import QtGui\nfrom aibridge import chat, pipeline, replay\n"
               "mw = Gui.getMainWindow()\n"
               "result = {'pid': os.getpid(), 'cfg': App.ConfigGet('UserParameter'), 'data': App.getUserAppDataDir(),"
               " 'pipe': pipeline.PIPE_DIR, 'replays': replay.ROOT, 'autosave': pipeline.AUTOSAVE_DIR,"
               " 'port': os.environ.get('AIBRIDGE_PORT'), 'panel': chat._dock is not None,"
               " 'visible': mw.isVisible(), 'platform': QtGui.QGuiApplication.platformName(),"
               " 'docs': sorted(App.listDocuments())}")
    need(me["pid"] == WPID, "the FreeCAD on port %d is the one this run started (pid %d)" % (PORT, WPID), me)
    check(me["cfg"].startswith(RUN) and me["data"].startswith(RUN), "it uses the run's own config and user-data folder",
          me)
    check(all(me[k].startswith(RUN) for k in ("pipe", "replays", "autosave")),
          "its step, timeline and autosave folders are the run's own", me)
    check(me["port"] == str(PORT) and not 47800 <= PORT <= 47809, "its bridge is on the run's port, not 47800", me)
    check(me["panel"], "the chat panel was built")
    print("note  window visible to Qt: %s, Qt platform: %s, launch: %s" % (me["visible"], me["platform"],
                                                                         os.environ.get("E2E_LAUNCH")))


def s_a():
    """new_doc + a small build lands in the window as the worker made it."""
    fresh("E2Ea")
    calls = [("wall", dict(points="0,0;4m,0", height="2.7m", thickness="200mm", name="North")),
             ("wall", dict(points="0,3m;4m,3m", height="2.7m", thickness="200mm", name="South")),
             ("room", dict(name="Living", polygon="0,0;4m,0;4m,3m;0,3m", height="2.7m")),
             ("room", dict(name="Hall", polygon="4m,0;6m,0;6m,3m;4m,3m", height="2.7m")),
             ("door", dict(wall="North", offset="1m", width="900mm", height="2100mm", name="D1"))]
    for tool, args in calls:
        r = ai(tool, **args)
        need(r.get("ok"), "%s %s" % (tool, args.get("name")), said(r))
    w = same_both("after the build")
    have = labels(w)
    check(all(n in have for n in ("North", "South", "Living", "Hall", "D1")),
          "the window has both walls, both rooms and the door", have)
    south, north, living = by_label(w, "South"), by_label(w, "North"), by_label(w, "Living")
    check(south and abs(south.get("vol_m3", 0) - 4 * 0.2 * 2.7) < 1e-3, "window: wall South is 4 x 0.2 x 2.7 m = 2.16 m3",
          south)
    check(north and abs(north.get("vol_m3", 0) - (2.16 - 0.9 * 2.1 * 0.2)) < 1e-3,
          "window: wall North lost the 0.9 x 2.1 m door opening (1.782 m3)", north)
    check(living and abs(living.get("vol_m3", 0) - 4 * 3 * 2.7) < 1e-2, "window: room Living is 4 x 3 x 2.7 m = 32.4 m3",
          living)
    tools = [s[1] for s in w["steps"]]
    check(tools == ["new_doc"] + [c[0] for c in calls], "the Steps timeline lists the calls in order", tools)
    check(all(s[2] == "AI: " + s[1] for s in w["steps"][1:]), "every step has its own undo entry", w["steps"])
    check(w["pipe"]["have"] - w["pipe"]["floor"] == len(calls), "the window counted %d steps from the worker" % len(calls),
          w["pipe"])
    check(not step_files(), "no step file is left in the pipe folder", step_files())
    check(w["pipe"]["broken"] is None, "nothing is marked broken", w["pipe"])


def walk(shots, tag):
    """Go to the step that made the first box and back to the latest step; the window must follow both ways."""
    r = ai("replay_list", last=30)
    need(r.get("ok"), "replay_list %s" % tag, said(r))
    rows = r["steps"]
    check("at the latest step" in r["summary"], "replay_list %s: the model is at the latest step" % tag, r["summary"])
    w = window()
    check([x["n"] for x in rows] == [s[0] for s in w["steps"]], "replay_list %s (asked through the worker) shows the "
          "window's timeline" % tag, [[x["n"], x["tool"]] for x in rows])
    boxes = [x["n"] for x in rows if x["tool"] == "box"]
    need(len(boxes) == 3, "the timeline holds the three box steps", [[x["n"], x["tool"]] for x in rows])
    last = rows[-1]["n"]
    r = ai("replay_goto", n=boxes[0])
    need(r.get("ok"), "replay_goto n=%d %s (the step that made B1)" % (boxes[0], tag), said(r))
    w = same_both("after replay_goto to B1 %s" % tag)
    d = differences(w["objects"], shots[1], "window", "model after B1")
    check(not d, "at that step the window is the model as it was after B1", d)
    check(w["at"] == boxes[0], "the window says it shows step %d" % boxes[0], w["at"])
    r = ai("replay_list", last=30)
    check(r.get("ok") and "viewing step %d of %d" % (boxes[0], last) in r.get("summary", ""),
          "replay_list says: viewing step %d of %d" % (boxes[0], last), said(r))
    r = ai("replay_goto", n=last)
    need(r.get("ok"), "replay_goto n=%d %s (back to the latest step)" % (last, tag), said(r))
    w = same_both("after replay_goto to the latest step %s" % tag)
    d = differences(w["objects"], shots[3], "window", "model after B3")
    check(not d, "back at the latest step the window is the model as it was after B3", d)
    check(w["at"] is None and [s[0] for s in w["steps"]] == [x["n"] for x in rows], "the timeline has the same steps "
          "as before the walk", w["steps"])


def three_boxes():
    shots = [settle()["objects"]]
    for i, name in enumerate(("B1", "B2", "B3")):
        box(name, "%dm" % (2 * i))
        shots.append(same_both("after %s" % name)["objects"])
    return shots


def undo_redo(shots):
    r = ai("undo")
    if not check(r.get("ok"), "undo by the AI (takes B3 away)", said(r)):
        return False
    w = same_both("after undo")
    d = differences(w["objects"], shots[2], "window", "model after B2")
    check(not d, "after undo the window is the model as it was after B2", d)
    check([s[1] for s in w["steps"]].count("box") == 2 and w["redo"][:1] == ["AI: box"],
          "the undo took the B3 step off the window's timeline and put it on the window's redo stack",
          [w["steps"], w["redo"]])
    r = ai("redo")
    need(r.get("ok"), "redo by the AI (brings B3 back)", said(r))
    w = same_both("after redo")
    d = differences(w["objects"], shots[3], "window", "model after B3")
    check(not d, "after redo the window is the model as it was after B3", d)
    tools = [s[1] for s in w["steps"]]
    check(tools.count("box") == 3 and "undo" not in tools and "redo" not in tools and not w["redo"],
          "the redo put the B3 step back; the timeline has no step called undo or redo", [w["steps"], w["redo"]])
    return True


def s_b():
    """the Steps timeline (replay_list, replay_goto) and undo/redo by the AI stay consistent, in both orders."""
    fresh("E2Eb")
    shots = three_boxes()
    walk(shots, "before any undo")
    undo_redo(shots)
    fresh("E2Eb2")
    check(window()["label"] == "E2Eb2", "the model made with new_doc name=E2Eb2 is labelled E2Eb2", window()["label"])
    shots = three_boxes()
    need(undo_redo(shots), "in a second model the AI undoes and redoes its last step before the timeline is walked")
    walk(shots, "after the AI's undo + redo")


def s_c():
    """stage reaches the window's replay folder (the file the panel's stage banner reads)."""
    fresh("E2Ec")
    box("C1", "0")
    w = settle()
    path = os.path.join(w["replay_dir"], "stage.json")
    check(w["replay_dir"].startswith(RUN) and not os.path.exists(path), "no stage file yet beside the window's model",
          path)
    r = ai("stage", name="plan", note="e2e note", waiting=1)
    need(r.get("ok"), "stage name=plan", said(r))
    got = json.load(open(path)) if os.path.exists(path) else None
    check(got == {"stage": "plan", "note": "e2e note", "waiting": True}, "the window's replay folder holds the stage "
          "the AI set (%s)" % path, got)
    stray = [p for p in glob.glob(os.path.join(PIPE_DIR, "**", "stage.json"), recursive=True)]
    check(not stray, "no stage file was written beside the worker's copy", stray)
    r = ai("stage", name="bogus")
    check(r.get("ok") is False, "an unknown stage name is refused", said(r))
    got = json.load(open(path)) if os.path.exists(path) else None
    check(got and got.get("stage") == "plan", "and the stage stays plan", got)


def s_d():
    """delete + re-create under the same name in one call."""
    fresh("E2Ed")
    box("Keep", "5m")
    box("Blk", "0")
    w = same_both("before the swap")
    r = ai("python", stdin="old = doc.getObjectsByLabel('Blk')[0].Name\ndoc.removeObject(old)\n"
                           "b = doc.addObject('Part::Box', old)\nb.Label = 'Blk'\n"
                           "b.Length, b.Width, b.Height = 2000, 500, 500\nresult = [old, b.Name]\n")
    need(r.get("ok"), "one call deletes Blk and makes a new Blk", said(r))
    check(isinstance(r.get("result"), list) and r["result"][0] == r["result"][1], "the worker reused the internal name",
          r.get("result"))
    w = same_both("after the swap")
    blk = [e for e in w["objects"] if e["label"] == "Blk"]
    check(len(blk) == 1 and abs(blk[0].get("vol_m3", 0) - 0.5) < 1e-4, "the window has one Blk, the new 2 x 0.5 x 0.5 m "
          "one (0.5 m3)", blk)
    check(sorted(labels(w)) == ["Blk", "Keep"], "and nothing else changed", labels(w))


def s_e():
    """close the last model, then new_doc works (no 'starting' dead end)."""
    w = window()
    if not w["doc"]:
        fresh("E2Ee0")
        w = window()
    if not turn["piped"]:
        begin_turn()
    need(turn["piped"], "a turn in the AI's worker is running")
    n = 0
    while w["doc"] and n < 20:
        r = ai("doc_close", discard=1)
        need(r.get("ok"), "doc_close discard=1 (%s)" % w["doc"], said(r))
        n += 1
        w = window()
    need(not w["docs"], "the window has no model open any more", w["docs"])
    r = ai("state", limit=120)
    check(r.get("code") != "starting" and r["_seconds"] < 30, "with no model open a call is answered, not kept "
          "waiting on 'starting' (%.1f s)" % r["_seconds"], said(r))
    r = ai("new_doc", name="E2Ee", limit=120)
    need(r.get("ok"), "new_doc after the last model was closed", said(r))
    box("E1", "0")
    w = same_both("after new_doc + box")
    check(labels(w) == ["E1"] and w["doc"] == "E2Ee", "the window shows the new model with the box", [w["doc"], labels(w)])


def s_f():
    """peek leaves the window model and its redo stack untouched."""
    fresh("E2Ef")
    for i, name in enumerate(("P1", "P2", "P3")):
        box(name, "%dm" % (2 * i))
    final = same_both("after three boxes")
    ns = [s[0] for s in final["steps"] if s[1] == "box"]
    r = ai("replay_goto", n=ns[1])
    need(r.get("ok"), "replay_goto n=%d (P3 undone, one redo step in the window)" % ns[1], said(r))
    w0 = settle()
    need(len(w0["redo"]) == 1 and sorted(labels(w0)) == ["P1", "P2"], "the window has P1, P2 and one redo step",
         [labels(w0), w0["redo"]])
    r = ai("peek", stdin="doc.addObject('Part::Box', 'Leak')\ndoc.recompute()\n"
                         "result = sorted(o.Label for o in doc.Objects)\n")
    need(r.get("ok"), "peek whose code adds an object to its copy", said(r))
    check("Leak" in (r.get("result") or []) and "P3" not in r["result"], "peek saw the rewound model plus its own "
          "object", r.get("result"))
    check("model_changed" not in r, "peek is not reported as a model change", said(r))
    w1 = settle()
    keys = ("objects", "undo", "redo", "steps", "at", "doc", "docs")
    changed = [k for k in keys if w0[k] != w1[k]]
    check(not changed, "the window's model, undo stack, redo stack and timeline are as before the peek",
          {k: [w0[k], w1[k]] for k in changed})
    check(not step_files(), "peek sent no step file", step_files())
    r = ai("replay_goto", n=final["steps"][-1][0])
    need(r.get("ok"), "the redo step still works: replay_goto back to the latest step", said(r))
    w2 = same_both("after going forward again")
    check(not differences(w2["objects"], final["objects"], "window", "model before the walk"), "P3 is back",
          labels(w2))


ASSET = "polyhaven:potted_plant_01"


def s_g():
    """asset_place twice shares meshes and the saved .FCStd reopens (reopened after the window has quit)."""
    fresh("E2Eg")
    r = ai("asset_place", asset=ASSET, at="1m,1m", name="PlantA")
    need(r.get("ok"), "asset_place %s (first)" % ASSET, said(r))
    w1 = same_both("after the first plant")
    m1 = [e for e in w1["objects"] if e["type"] == "Mesh::Feature"]
    l1 = [e for e in w1["objects"] if e["type"] == "App::Link"]
    need(m1 and l1, "the window has the plant's stored meshes and the links that show them", labels(w1))
    r = ai("asset_place", asset=ASSET, at="3m,1m", name="PlantB")
    need(r.get("ok"), "asset_place %s (second)" % ASSET, said(r))
    w2 = same_both("after the second plant")
    m2 = [e for e in w2["objects"] if e["type"] == "Mesh::Feature"]
    l2 = [e for e in w2["objects"] if e["type"] == "App::Link"]
    check(m2 == m1, "the second plant added no mesh: %d stored mesh(es) for both" % len(m1),
          [len(m1), len(m2)])
    check(len(l2) == 2 * len(l1) and all(e["link"] in [m["label"] for m in m1] for e in l2),
          "it added %d link(s), each to a stored mesh of the first" % len(l1), l2)
    path = os.path.join(OUT_DIR, "assets.FCStd")
    r = ai("save_as", path=path)
    need(r.get("ok") and os.path.exists(path), "save_as %s" % path, said(r))
    reopen_later[path] = ("g", settle()["objects"])


def s_h():
    """a step file the window cannot read: the AI's next call is told (out_of_step), then both sides agree."""
    fresh("E2Eh")
    box("H1", "0")
    w0 = same_both("before the bad step")
    old = set(step_files())
    # the window is kept busy for a few seconds, so the step file waits on disk long enough to be damaged
    hold = subprocess.Popen(fcad_argv("e2e_probe", {"code": "import time\ntime.sleep(5)"}), env=fcad_env(PORT, False),
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(0.7)
    res = {}
    th = threading.Thread(target=lambda: res.update(ai("box", corner="2m,0,0", length="1m", width="1m", height="1m",
                                                       name="H2")))
    th.start()
    bad, t0 = None, time.time()
    while bad is None and time.time() - t0 < 4:
        new = [p for p in step_files() if p not in old]
        if new and os.path.getsize(new[0]) > 0:
            time.sleep(0.2)
            with open(new[0], "wb") as f:
                f.write(b"this is not a step file")
            bad = new[0]
        else:
            time.sleep(0.05)
    th.join(60)
    hold.wait(30)
    need(bad is not None, "a step file was on disk while the window was busy, and the test damaged it", step_files())
    need(res.get("ok"), "the worker made H2 (its call returned ok)", said(res))
    first = ai("state")
    told, tries, t0 = first, 1, time.time()
    while told.get("code") != "out_of_step" and time.time() - t0 < 20:
        time.sleep(0.5)
        told = ai("state")
        tries += 1
    check(first.get("code") == "out_of_step", "the AI's very next call is told the step was not kept (out_of_step)",
          said(first))
    need(told.get("code") == "out_of_step", "the AI is told within 20 s (call %d, %.1f s after the bad step)"
         % (tries, time.time() - t0), said(told))
    check("box" in told.get("error", ""), "the message names the lost step", told.get("error"))
    w = same_both("after the AI was told")
    check(sorted(labels(w)) == ["H1"] and w["pipe"]["broken"] is None, "neither side has H2, and the window is no "
          "longer marked broken", [labels(w), w["pipe"]])
    check(len(w["steps"]) == len(w0["steps"]), "the timeline has no step for the lost box", w["steps"])
    box("H2", "2m")
    w = same_both("after the AI made H2 again")
    check(sorted(labels(w)) == ["H1", "H2"] and len(w["steps"]) == len(w0["steps"]) + 1,
          "the window has H2 and one more step", [labels(w), w["steps"]])


CHAT_ARGS = """
import json
from aibridge import brief, chat, server
def call(tool, a):
    return server.handle_line(json.dumps({"id": 0, "tool": tool, "args": a}))["result"]
env = chat._child_env()
result = {"exe": chat._claude(), "cwd": chat.WORKDIR, "env": {k: env.value(k) for k in env.keys()},
          "args": brief.claude_args(%r, None, call, chat.PROMPT, chat.ALLOWED, %r)}
"""


def s_claude():
    """one real chat turn: claude -p started with the arguments and environment chat.send builds."""
    fresh("E2Echat")
    end_turn()
    info = probe(CHAT_ARGS % (CLAUDE_TEXT, CLAUDE_MODEL))
    need(info["exe"], "the claude command was found by chat._claude()", info["exe"])
    begin_turn()
    need(turn["piped"], "the chat turn runs in the AI's worker")
    env = dict(info["env"], AIBRIDGE_PORT=str(turn["port"]), AIBRIDGE_PIPE="1")
    out = os.path.join(RUN, "claude.jsonl")
    t0 = time.time()
    with open(out, "w") as fo, open(os.path.join(RUN, "claude.err"), "w") as fe:
        p = subprocess.Popen([info["exe"]] + info["args"], cwd=info["cwd"], env=env, stdin=subprocess.DEVNULL,
                             stdout=fo, stderr=fe, start_new_session=True)
        with open(os.path.join(RUN, "pids"), "a") as f:
            f.write("%d claude\n" % p.pid)
        try:
            code = p.wait(min(CLAUDE_LIMIT, left()))
        except subprocess.TimeoutExpired:
            os.killpg(p.pid, signal.SIGTERM)   # our own child and the fcad calls it started
            time.sleep(2)
            if p.poll() is None:
                os.killpg(p.pid, signal.SIGKILL)
            code = "stopped after %.0f s" % (time.time() - t0)
    secs = time.time() - t0
    events = []
    for ln in open(out, encoding="utf-8", errors="replace"):
        try:
            events.append(json.loads(ln))
        except ValueError:
            pass
    final = ([e for e in events if e.get("type") == "result"] or [{}])[-1]
    cmds = [b.get("input", {}).get("command", "") for e in events if e.get("type") == "assistant"
            for b in (e.get("message", {}).get("content") or []) if isinstance(b, dict) and b.get("type") == "tool_use"]
    extra["claude"] = {"seconds": round(secs, 1), "exit": code, "cost_usd": final.get("total_cost_usd"),
                       "turns": final.get("num_turns"), "fcad_calls": len([c for c in cmds if "fcad" in c]),
                       "model": CLAUDE_MODEL}
    print("note  claude: %s" % json.dumps(extra["claude"]))
    check(code == 0 and final.get("is_error") is False, "claude finished without an error (%.0f s, $%s)"
          % (secs, final.get("total_cost_usd")), [code, short(final, 300)])
    end_turn()
    begin_turn()
    w = same_both("after the chat turn")
    end_turn()
    test = by_label(w, "Test")
    dims = sorted([test["box_mm"][3] - test["box_mm"][0], test["box_mm"][4] - test["box_mm"][1]]) if test and \
        test.get("box_mm") else None
    check(test is not None and test["kind"] == "_Space", "the window has a room called Test", labels(w))
    check(dims == [3000, 4000], "and it is 4 m x 3 m", dims)
    check(any(s[1] == "room" for s in w["steps"]), "the Steps timeline has the room step", w["steps"])


def s_i():
    """save, quit the instance cleanly, reopen the file headless and compare."""
    fresh("E2Ei")
    for other in [n for n in window()["docs"] if n != "E2Ei"]:
        r = ai("doc_close", doc=other, discard=1)
        need(r.get("ok"), "doc_close %s" % other, said(r))
    r = ai("wall", points="0,0;5m,0", height="3m", thickness="250mm", name="Front")
    need(r.get("ok"), "wall Front", said(r))
    r = ai("room", name="Studio", polygon="0,0;5m,0;5m,4m;0,4m", height="3m")
    need(r.get("ok"), "room Studio", said(r))
    box("Crate", "1m")
    path = os.path.join(OUT_DIR, "final.FCStd")
    t_save = time.time()
    r = ai("save_as", path=path)
    need(r.get("ok") and os.path.exists(path), "save_as %s" % path, said(r))
    w = window()
    check(not w["modified"], "right after save_as the window's model is not marked modified", w["modified"])
    reopen_later[path] = ("i", w["objects"])
    w = same_both("after save_as")
    check(not w["modified"], "still not marked modified after the AI looked at it (window_wait, peek)", w["modified"])
    check(w["file"] == path and w["docs"] == [w["doc"]], "the window's only model is the saved file", [w["file"], w["docs"]])
    rep = os.path.join(OUT_DIR, "final.aireplay", "steps.jsonl")
    n_file = len(open(rep).read().splitlines()) if os.path.exists(rep) else None
    check(n_file == len(w["steps"]), "the timeline moved beside the file with all %d steps" % len(w["steps"]), n_file)
    end_turn()
    t0, saves = time.time(), []
    while not saves and time.time() - t0 < 20:
        saves = [p for p in glob.glob(os.path.join(RUN, "autosave", "*.FCStd")) if os.path.getmtime(p) >= t_save]
        time.sleep(0.5)
    check(saves, "at the end of the turn the worker wrote its autosave copy", os.listdir(os.path.join(RUN, "autosave")))
    w = window()
    check(not w["modified"], "after the turn ended the saved model is not marked modified", w["modified"])
    r = fcad(PORT, False, "doc_close")
    need(r.get("ok"), "doc_close closes the model the AI has just saved, without discard=1", said(r))
    wk = [p for p in worker_pids if alive(p)]
    probe("from PySide import QtCore\nQtCore.QTimer.singleShot(300, Gui.getMainWindow().close)")
    t0 = time.time()
    while alive(WPID) and time.time() - t0 < 40:
        time.sleep(0.5)
    need(not alive(WPID), "the window quit by itself when its main window was closed (%.0f s)" % (time.time() - t0))
    t0 = time.time()
    while any(alive(p) for p in wk) and time.time() - t0 < 30:
        time.sleep(0.5)
    check(wk and not any(alive(p) for p in wk), "the AI's worker left by itself after the window quit (%.0f s)"
          % (time.time() - t0), wk)


def stop_ours():
    """Before the saved files are reopened: stop the window and worker this run started, if still there. Only
    the PIDs recorded at their start, and only while their command line still names this run's folder."""
    for sig in (signal.SIGTERM, signal.SIGKILL):
        for pid in [WPID] + worker_pids:
            cmd = subprocess.run(["ps", "-p", str(pid), "-o", "command="], capture_output=True, text=True).stdout
            if RUN + "/" in cmd:
                os.kill(pid, sig)
        t0 = time.time()
        while any(alive(p) for p in [WPID] + worker_pids) and time.time() - t0 < 5:
            time.sleep(0.3)


def reopen():
    """After the window has gone: open the saved files in freecadcmd and compare with what the window held."""
    global checks
    if not reopen_later:
        return
    stop_ours()
    job = {"files": sorted(reopen_later), "out": os.path.join(RUN, "reopen.json"), "snap": os.path.join(HERE, "e2e_snap.py")}
    env = dict(BASE_ENV, E2E_REOPEN=json.dumps(job), FREECAD_USER_HOME=os.path.join(RUN, "home"), OMP_NUM_THREADS="2")
    got = {}
    try:
        with open(os.path.join(RUN, "reopen.out"), "w") as log:
            subprocess.run([FREECADCMD, "-u", os.path.join(RUN, "cfg", "reopen.cfg"), os.path.join(HERE, "e2e_reopen.py")],
                           env=env, stdout=log, stderr=subprocess.STDOUT, timeout=180)
        got = json.load(open(job["out"]))
    except (subprocess.TimeoutExpired, OSError, ValueError) as e:
        got = {p: {"ok": False, "error": "freecadcmd: %s" % e} for p in reopen_later}
    for path, (sc, objects) in reopen_later.items():
        checks = results[sc]["checks"]
        g = got.get(path) or {"ok": False, "error": "not in the answer"}
        name = os.path.basename(path)
        if check(g.get("ok"), "%s reopens in freecadcmd" % name, g.get("error")):
            d = differences(objects, g["objects"], "window", "reopened file")
            check(not d, "%s: the reopened file holds what the window held" % name, d)
            check(not g["invalid"], "%s: no object is invalid after reopening" % name, g["invalid"])
            links = [e for e in g["objects"] if e["type"] == "App::Link"]
            if sc == "g":
                check(links and all(e["link"] for e in links), "%s: every link still has its mesh" % name, links)


def alive(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    try:   # a process that has exited but was not collected yet is not running
        return subprocess.run(["ps", "-p", str(pid), "-o", "stat="], capture_output=True, text=True).stdout.strip()[:1] \
            not in ("", "Z")
    except OSError:
        return True


SCENARIOS = [("start", "the test's own FreeCAD comes up", s_start, 180),
             ("a", "new_doc + build lands in the window", s_a, LIMIT),
             ("b", "undo/redo and the Steps timeline", s_b, LIMIT),
             ("c", "stage reaches the window's replay folder", s_c, LIMIT),
             ("d", "delete + re-create, same name, one call", s_d, LIMIT),
             ("f", "peek leaves model and redo stack alone", s_f, LIMIT),
             ("g", "asset_place twice shares meshes; file reopens", s_g, LIMIT),
             ("h", "unreadable step: AI told, sides agree", s_h, LIMIT),
             ("e", "close last model, then new_doc works", s_e, LIMIT),
             ("claude", "one real chat turn (E2E_CLAUDE=1)", s_claude, CLAUDE_LIMIT + 120),
             ("i", "save, quit, reopen headless, compare", s_i, LIMIT)]
results, reopen_later, extra = {}, {}, {}


def main():
    global checks
    up = True
    for key, title, fn, limit in SCENARIOS:
        if ONLY and key not in ONLY + ["start"]:
            continue
        results[key] = {"title": title, "checks": [], "state": None, "seconds": 0, "why": ""}
        if key == "claude" and os.environ.get("E2E_CLAUDE") != "1":
            results[key].update(state="SKIP", why="off (set E2E_CLAUDE=1; it costs money)")
            continue
        if not up or not alive(WPID):
            results[key].update(state="FAIL", why="not run: the test's FreeCAD is not running")
            continue
        print("\n== %s: %s" % (key, title), flush=True)
        CALLS.write("\n== %s: %s\n" % (key, title))
        checks = results[key]["checks"]
        t0 = time.time()
        deadline[0] = t0 + limit
        try:
            fn()
        except Stop as e:
            if not checks or checks[-1][0]:
                check(False, str(e))
            if key == "start":
                up = False
        except Exception as e:
            check(False, "the test itself raised %s: %s" % (type(e).__name__, e))
        results[key]["seconds"] = round(time.time() - t0, 1)
    reopen()
    bad = 0
    print("\nstate  secs  scenario  what                                              checks  first failure")
    for key, r in results.items():
        fails = [c[1] for c in r["checks"] if not c[0]]
        if r["state"] is None:
            r["state"] = "FAIL" if fails or not r["checks"] else "PASS"
        bad += r["state"] == "FAIL"
        print("%-5s  %4.0f  %-8s  %-48s  %2d/%-2d   %s" % (
            r["state"], r["seconds"], key, r["title"], len(r["checks"]) - len(fails), len(r["checks"]),
            short(fails[0], 160) if fails else r["why"]))
    with open(os.path.join(RUN, "results.json"), "w") as f:
        json.dump({"results": results, "extra": extra}, f, indent=1)
    n = len(results)
    print("\n%d passed, %d failed, %d skipped, of %d scenarios" % (
        len([r for r in results.values() if r["state"] == "PASS"]), bad,
        len([r for r in results.values() if r["state"] == "SKIP"]), n))
    sys.stdout.flush()
    sys.exit(1 if bad else 0)


main()
