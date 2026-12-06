"""Review fixes, worker side of the AI pipeline: a name deleted and made again in one call travels, references are
translated in links and expressions only, a read-only tool that changes the model is packed, timeline and stage
tools run in the window, and the worker never stays on 'starting' for good. Worker and window are two documents."""
import io, json, os, sys, tempfile, zipfile
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "AIBridge"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import _harness
import FreeCAD
TMP = tempfile.mkdtemp()
os.environ["AIBRIDGE_PIPE_DIR"] = os.path.join(TMP, "pipe")
os.environ["AIBRIDGE_AUTOSAVE_DIR"] = os.path.join(TMP, "autosave")
os.environ["AIBRIDGE_GUI_PORT"] = "1"
from PySide import QtCore
from aibridge import pipeline, registry, replay, server
shots = []          # no event loop here: what the code defers with singleShot is kept and run by hand
QtCore.QTimer.singleShot = staticmethod(lambda ms, fn: shots.append(fn))
server.load_tools()
replay.ROOT = tempfile.mkdtemp()
bad = []


def check(c, m):
    print(("ok   " if c else "FAIL ") + m)
    if not c:
        bad.append(m)


def xml(blob):
    return zipfile.ZipFile(io.BytesIO(blob)).read("Persistence.xml").decode("utf-8")


def send(wk, win, names, fn, n=[0]):
    """Run fn in the worker's document under a watch, pack what it did and land it in the window's."""
    FreeCAD.setActiveDocument(wk.Name)
    w = pipeline.Watch(wk)
    fn()
    wk.recompute()
    w.stop()
    n[0] += 1
    path = os.path.join(TMP, "s%03d.pkl" % n[0])
    pipeline.pack(wk, w, path, {"tool": "test", "args": {}})
    data = pipeline.load_step(path)
    win.openTransaction("AI: test")
    pipeline.apply_now(win, data, names)
    win.commitTransaction()
    return data


def pair(tag):
    out = []
    for side in ("Win", "Wk"):
        d = FreeCAD.newDocument(tag + side)
        d.UndoMode = 1
        d.addObject("Part::Box", "Box").Length = 10
        d.addObject("Part::Box", "Keep")
        d.recompute()
        out.append(d)
    return out


# ---- A1: the same name deleted and made again in one call
win, wk = pair("A1")
names = {}


def remake():
    wk.removeObject("Box")
    wk.addObject("Part::Cylinder", "Box").Radius = 3


send(wk, win, names, remake)
o = win.getObject(names.get("Box", "Box"))
check(o is not None and o.TypeId == "Part::Cylinder" and abs(o.Radius.Value - 3) < 1e-9,
      "a name deleted and made again in one call arrives as the new object (window has %s)" % (o and o.TypeId))
check(sorted(x.TypeId for x in win.Objects) == sorted(x.TypeId for x in wk.Objects),
      "and the old object is gone: window %s" % sorted(x.Name for x in win.Objects))


def scratch_then_real():
    wk.addObject("Part::Box", "Tmp")
    wk.removeObject("Tmp")
    wk.addObject("Part::Sphere", "Tmp")


send(wk, win, names, scratch_then_real)
o = win.getObject(names.get("Tmp", "Tmp"))
check(o is not None and o.TypeId == "Part::Sphere", "scratch X deleted, real X made: the real one arrives")


def scratch_only():
    wk.addObject("Part::Box", "Gone")
    wk.removeObject("Gone")
    wk.removeObject("Keep")


data = send(wk, win, names, scratch_only)
check(win.getObject("Keep") is None and win.getObject("Gone") is None and data["deleted"] == ["Keep"],
      "a plain delete still travels and a scratch object does not: deleted %s" % data["deleted"])
check(len(win.Objects) == len(wk.Objects), "window and worker hold the same objects (%d)" % len(wk.Objects))

send(wk, win, names, lambda: (wk.addObject("App::Part", "P"), wk.addObject("PartDesign::Body", "B")))
check(len(win.Objects) == len(wk.Objects) and win.getObject("P").Origin is not None,
      "a new Part and Body arrive with their own origin and nothing extra (window %d, worker %d objects)"
      % (len(win.Objects), len(wk.Objects)))

# ---- A2: references are translated where they are references, and nowhere else
win, wk = pair("A2")
win.addObject("Part::Box", "Wall")          # the person's own 'Wall': the AI's one gets another name here
win.recompute()
names = {}


def linked():
    b = wk.addObject("Part::Box", "Wall")
    wk.addObject("App::Link", "L").LinkedObject = b
    wk.addObject("Part::Box", "E").setExpression("Length", "Wall.Height * 2")
    f = wk.addObject("App::FeaturePython", "F")
    f.addProperty("App::PropertyEnumeration", "Kind")
    f.Kind = ["Wall", "Roof"]
    f.addProperty("App::PropertyLinkSub", "Face")
    f.Face = (b, ["Face1"])
    f.addProperty("App::PropertyLinkList", "Many")
    f.Many = [b]
    f.addProperty("App::PropertyLinkSubList", "Subs")
    f.Subs = [(b, "Edge1")]


def unit():
    t = lambda n: xml(pipeline._translate(bytes(wk.getObject(n).dumpContent()), {"Wall": "Wall001"}))
    return t("L"), t("E"), t("F")


FreeCAD.setActiveDocument(wk.Name)
w = pipeline.Watch(wk)
linked()
wk.recompute()
w.stop()
xl, xe, xf = unit()
check('name="Wall001"' in xl and 'name="Wall"' not in xl, "an App::Link's target (XLink name=) is translated")
check('expression="Wall001.Height * 2"' in xe, "an expression's object name is translated")
check('<Enum value="Wall"/>' in xf, "an enumeration entry that reads like the name is left alone")
check('<LinkSub value="Wall001"' in xf and '<Link value="Wall001"/>' in xf and '<Link obj="Wall001"' in xf,
      "plain links, link lists and sub-links are translated")
path = os.path.join(TMP, "a2.pkl")
pipeline.pack(wk, w, path, {"tool": "test", "args": {}})
win.openTransaction("AI: test")
pipeline.apply_now(win, pipeline.load_step(path), names)
win.commitTransaction()
mine = names.get("Wall")
check(mine and mine != "Wall", "the window gave the AI's Wall another name (%s)" % mine)
lw, ew, fw = (win.getObject(names.get(n, n)) for n in ("L", "E", "F"))
check(lw.LinkedObject is not None and lw.LinkedObject.Name == mine,
      "the link points at the AI's wall in the window, not the person's (%s)" % getattr(lw.LinkedObject, "Name", None))
check(any(mine in e[1] for e in ew.ExpressionEngine), "the expression reads the AI's wall: %s" % ew.ExpressionEngine)
check(fw.getEnumerationsOfProperty("Kind") == ["Wall", "Roof"] and fw.Kind == "Wall",
      "the enumeration list is unchanged in the window: %s" % fw.getEnumerationsOfProperty("Kind"))
check(fw.Face[0].Name == mine and fw.Many[0].Name == mine and fw.Subs[0][0].Name == mine,
      "every link of the helper object points at the AI's wall")

# ---- stand-ins for the two sockets: the worker's requests reach gui_request() with the window's model active
win, wk = pair("W")
sent = []
window_answer = {}


def fake_rpc(port, tool, args=None, timeout=60):
    sent.append((tool, args))
    if tool == "window_status":
        return {"ok": True, "steps_waiting": 0, "last_step": 0}
    if tool == "_pipe_step":
        return {"ok": True}
    if tool == "_pipe_gui" and args["tool"] in window_answer:
        return window_answer[args["tool"]]
    back = FreeCAD.ActiveDocument
    FreeCAD.setActiveDocument(win.Name)
    try:
        return pipeline.gui_request(tool, args)
    finally:
        if back is not None and back.Name in FreeCAD.listDocuments():
            FreeCAD.setActiveDocument(back.Name)


class NoTimer:
    """Stands in for the window's poll timer (it needs an event loop; there is none here)."""

    def start(self, *a):
        pass

    def stop(self):
        pass


pipeline.rpc = fake_rpc
pipeline.PIPE._poll = NoTimer()
pipeline.OPENED[0] = True


def raw(tool, **a):
    return pipeline.worker_call({"id": 1, "tool": tool, "args": a}, server.dispatch)["result"]


def call(tool, **a):
    FreeCAD.setActiveDocument(wk.Name)
    return raw(tool, **a)


# ---- B: stage (and the timeline tools) write beside the window's model
r = call("stage", name="plan", note="ground floor", waiting=1)
f_win = os.path.join(replay.replay_dir(win), "stage.json")
f_wk = os.path.join(replay.replay_dir(wk), "stage.json")
check(r.get("ok") and os.path.exists(f_win) and not os.path.exists(f_wk),
      "stage set through the worker is written beside the window's model (window %s, worker %s)"
      % (os.path.exists(f_win), os.path.exists(f_wk)))
check(os.path.exists(f_win) and json.load(open(f_win)).get("waiting") is True, "and the panel reads 'waiting' from it")
for t in ("replay_list", "replay_goto", "replay_apply", "step_edit", "step_delete"):
    check(t in pipeline.GUI_TOOLS, "%s runs in the window (the timeline is the window's)" % t)
window_answer["replay_goto"] = {"ok": True, "summary": "at step 0"}
pipeline.OPENED[0] = True
r = call("replay_goto", n=0)
check(r.get("ok") and pipeline.OPENED[0] is False,
      "after the window moved along its timeline the worker waits for the window's model again")
pipeline.OPENED[0] = True


# ---- C: a read-only tool that changes the model
@registry.tool("rv_leak", "test: read-only by name, adds an object", mutates=False)
def rv_leak():
    FreeCAD.ActiveDocument.addObject("Part::Box", "Leak").Height = 7
    FreeCAD.ActiveDocument.recompute()
    return {"summary": "looked"}


@registry.tool("rv_blink", "test: hides an object and shows it again", mutates=False)
def rv_blink():
    o = FreeCAD.ActiveDocument.getObject("Box")
    o.Visibility = False
    o.Length = 99
    o.Visibility = True
    o.Length = 10
    return {"summary": "looked"}


del sent[:]
r = call("rv_blink")
check(r.get("ok") and not [s for s in sent if s[0] == "_pipe_step"] and "model_changed" not in r,
      "a read-only tool that puts everything back sends no step")


@registry.tool("rv_hide", "test: hides an object in the AI's copy for a picture", mutates=False)
def rv_hide():
    FreeCAD.ActiveDocument.getObject("Box").Visibility = False
    return {"summary": "looked"}


r = call("rv_hide")
check(r.get("ok") and not [s for s in sent if s[0] == "_pipe_step"],
      "hiding something in the AI's copy is not a model change (show/hide are the tools that travel)")
del sent[:]
r = call("rv_leak")
stepped = [s[1]["path"] for s in sent if s[0] == "_pipe_step"]
check(len(stepped) == 1, "a read-only tool that changed the model is packed as a step (%d sent)" % len(stepped))
check("Leak" in str(r.get("model_changed")), "and its answer says so: %s" % r.get("model_changed"))
if stepped:
    data = pipeline.load_step(stepped[0])
    win.openTransaction("AI: rv_leak")
    pipeline.apply_now(win, data, {})
    win.commitTransaction()
    check((data["meta"].get("result") or {}).get("ok") is True, "the step carries an ok result, so the timeline records it")
lk = win.getObject("Leak")
check(lk is not None and abs(lk.Height.Value - 7) < 1e-9 and len(win.Objects) == len(wk.Objects),
      "so the window has what the worker has (%d and %d objects)" % (len(win.Objects), len(wk.Objects)))

# ---- A5: no dead end on 'starting'
pipeline.OPENED[0] = False
r = call("state")
check(r.get("code") == "starting" and r.get("hint"), "a model tool waits while the model opens, with a hint: %s" % r)
window_answer["new_doc"] = {"ok": True, "summary": "made", "active_model": "Fresh"}
r = call("new_doc", name="Fresh")
check(r.get("ok") and [s for s in sent if s[0] == "_pipe_gui" and s[1]["tool"] == "new_doc"],
      "new_doc gets through while the worker has no model: %s" % (r.get("error") or r.get("summary")))
pipeline.OPENED[0] = True
r = pipeline.worker_request("_pipe_open", {"path": os.path.join(TMP, "missing.FCStd")})
check(r.get("ok") and len(shots) == 1, "the worker answers the hand-over at once and opens afterwards")
shots.pop()()
FreeCAD.newDocument("Scratch")
r = raw("state")
check(r.get("ok") is False and r.get("code") != "starting" and "could not open" in str(r.get("error")),
      "a model that cannot be opened is a real error, not 'starting' for ever: %s" % r)
window_answer["open_doc"] = {"ok": False, "error": "no such file"}
r = raw("open_doc", path="x.FCStd")
check([s for s in sent if s[0] == "_pipe_gui" and s[1]["tool"] == "open_doc"], "and open_doc still reaches the window")
FreeCAD.newDocument("Last")
pipeline.OPENED[0], pipeline.OPEN_ERR[0] = True, None
window_answer["doc_close"] = {"ok": True, "summary": "closed", "active_model": None}
r = raw("doc_close")
check(r.get("ok") and pipeline.OPENED[0] is True and not FreeCAD.listDocuments(),
      "after the last model is closed the worker is empty and answering (opened %s, documents %s)"
      % (pipeline.OPENED[0], list(FreeCAD.listDocuments())))
r = raw("state")
check(r.get("ok") is False and r.get("code") is None, "a model tool then gets the tool's own 'no model' error: %s"
      % r.get("error"))
r = pipeline.gui_request("_pipe_gui", {"tool": "new_doc", "args": {"name": "After"}})
check(r.get("ok") and r.get("active_model") == FreeCAD.ActiveDocument.Name and pipeline.PIPE.stale,
      "the window says which model is active after a document tool: %s" % r.get("active_model"))
_harness.summary(bad, "FAILS: %s" % bad)
