"""End-to-end bugs 4-5 and the replay folder override, headless: new_doc gives the label it was asked for, a save
clears the window's 'modified' mark (the window's document is a stand-in here; the real one is checked by
tests/e2e scenario i), and replay.py reads AIBRIDGE_REPLAY_DIR itself."""
import json, os, sys, tempfile, types
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "AIBridge"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import _harness
import FreeCAD
TMP = tempfile.mkdtemp()
os.environ["AIBRIDGE_REPLAY_DIR"] = os.path.join(TMP, "replays")
from aibridge import replay, server
from aibridge.tools import core
server.load_tools()
bad = []


def check(c, m):
    print(("ok   " if c else "FAIL ") + m)
    if not c:
        bad.append(m)


def rpc(_t, **args):
    return server.handle_line(json.dumps({"id": 1, "tool": _t, "args": args}))["result"]


check(replay.ROOT == os.path.join(TMP, "replays"), "replay.py takes its folder from AIBRIDGE_REPLAY_DIR: %s" % replay.ROOT)

# ---- bug 5: the label is the name that was asked for
for name in ("E2Eb", "E2Eb2", "X2", "Plan 7"):
    r = rpc("new_doc", name=name)
    d = FreeCAD.ActiveDocument
    check(r.get("ok") and d.Label == name, "new_doc name=%s is labelled %r (internal name %s)" % (name, d.Label, d.Name))
    check(name in str(r.get("summary")), "and its answer names it: %s" % r.get("summary"))
r = rpc("new_doc", name="E2Eb")
labels = [x.Label for x in FreeCAD.listDocuments().values()]
check(r.get("ok") and len(labels) == 5 and len(set(labels)) == 5 and FreeCAD.ActiveDocument.Label in str(r.get("summary")),
      "a name that an open model already has gives a label of its own, and the answer says which: %s" % r.get("summary"))
d = FreeCAD.getDocument("E2Eb2")
check(replay.replay_dir(d).startswith(os.path.join(TMP, "replays")), "an unsaved model's timeline is under that folder")


# ---- bug 4: after a save through the tools the window's document is not marked modified
class GuiDoc:
    Modified = True


gui_docs = {}
fake = types.ModuleType("FreeCADGui")
fake.getDocument = lambda n: gui_docs.setdefault(n, GuiDoc())
fake.ActiveDocument = None
FreeCAD.setActiveDocument(d.Name)
rpc("box", corner="0,0,0", length="1m", width="1m", height="1m", name="Q")
real_gui, was_up = sys.modules.get("FreeCADGui"), FreeCAD.GuiUp
sys.modules["FreeCADGui"], FreeCAD.GuiUp = fake, 1
try:
    check(core.modified(d), "before the save the window marks the model modified")
    p = os.path.join(TMP, "out", "saved.FCStd")
    r = rpc("save_as", path=p)
    check(r.get("ok") and os.path.exists(p), "save_as: %s" % (r.get("summary") or r.get("error")))
    check(not gui_docs[d.Name].Modified and not core.modified(d), "after save_as the window's mark is cleared")
    check(d.Label == "E2Eb2", "and the label is still the one asked for: %s" % d.Label)
    gui_docs[d.Name].Modified = True
    r = rpc("save_as", path=os.path.join(TMP, "out", "copy.FCStd"), copy=1)
    check(r.get("ok") and gui_docs[d.Name].Modified, "a copy (copy=1) does not clear it: the model itself was not saved")
    r = rpc("doc_close", doc=d.Name)
    check(r.get("ok") is False and "unsaved" in str(r.get("error")), "doc_close refuses while it is marked modified")
    r = rpc("save_doc")
    check(r.get("ok") and not gui_docs[d.Name].Modified, "after save_doc the mark is cleared too")
    r = rpc("doc_close", doc=d.Name)
    check(r.get("ok"), "doc_close then closes the saved model without discard=1: %s" % (r.get("summary") or r.get("error")))
finally:
    FreeCAD.GuiUp = was_up
    if real_gui is None:
        sys.modules.pop("FreeCADGui", None)
    else:
        sys.modules["FreeCADGui"] = real_gui
_harness.summary(bad, "FAILS: %s" % bad)
