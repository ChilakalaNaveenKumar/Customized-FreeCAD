"""peek never changes the open model, whatever its code does (undo, history off, document properties, save, close),
keeps the redo steps of a rewound timeline, and says so when its code reached past the copy it is given."""
import hashlib, json, os, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "AIBridge"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import _harness
import FreeCAD
from aibridge import replay, server
server.load_tools()
replay.ROOT = tempfile.mkdtemp()
TMP = tempfile.mkdtemp()
bad = []


def _peek_dirs():
    return sorted(n for n in os.listdir(tempfile.gettempdir()) if n.startswith("aibridge_peek_"))


PEEK0 = _peek_dirs()


def rpc(_t, **a):
    return server.handle_line(json.dumps({"id": 1, "tool": _t, "args": a}))["result"]


def check(c, m):
    print(("ok   " if c else "FAIL ") + m)
    if not c:
        bad.append(m)


def S(r):
    return r.get("summary") or "%s | %s" % (r.get("error"), r.get("hint"))


def sha(p):
    return hashlib.sha256(open(p, "rb").read()).hexdigest()


rpc("new_doc", name="PK")
d = FreeCAD.ActiveDocument
for n in "ABC":
    rpc("python", code="doc.addObject('Part::Box', '%s')" % n)


def state():
    return (d.UndoMode, list(d.UndoNames), list(d.RedoNames), sorted(o.Name for o in d.Objects), dict(d.Meta),
            d.Comment, d.Label, FreeCAD.ActiveDocument is d, sorted(FreeCAD.listDocuments()))


s0 = state()
check(s0[0] == 1 and len(s0[1]) == 3 and s0[3] == ["A", "B", "C"], "three steps to start from: %s" % (s0[:4],))

r = rpc("peek", code="doc.undo()\nresult = len(doc.Objects)")
check(state() == s0, "code that calls doc.undo() takes no step off the model: %s" % S(r))
r = rpc("peek", code="doc.UndoMode = 0\ndoc.addObject('Part::Box', 'Leak')")
check(state() == s0, "code that switches undo off keeps nothing and the history stays: %s" % S(r))
r = rpc("peek", code="doc.clearUndos()\ndoc.removeObject('A')")
check(state() == s0, "code that clears the undo history loses nothing: %s" % S(r))
r = rpc("peek", code="doc.Meta = {'x': '1'}\ndoc.Comment = 'peeked'\ndoc.Label = 'Other'")
check(state() == s0, "document properties (Meta, Comment, Label) stay as they were: %s" % S(r))
r = rpc("peek", code="doc.addObject('Part::Box', 'PeekA'); doc.commitTransaction()\n"
                     "doc.openTransaction('own'); doc.addObject('Part::Box', 'PeekB'); doc.commitTransaction()\n"
                     "App.newDocument('PeekDoc'); result = 5")
check(r.get("ok") and r.get("result") == 5 and state() == s0,
      "own transactions and an extra document leave nothing behind: %s" % S(r))
r = rpc("peek", code="doc.openTransaction('left open')")
rpc("python", code="doc.addObject('Part::Box', 'D')")
check(d.UndoNames[0] == "AI: python", "a transaction name left open by peek is not taken by the next step: %s" % d.UndoNames[0])
s0 = state()

# a rewound timeline keeps its later steps (peek used to clear redo as soon as its code changed anything)
last = replay.steps(d)[-1]["n"]
r = rpc("replay_goto", n=last - 1)
check(r.get("ok") and d.RedoCount == 1, "rewound one step: %s" % S(r))
s1 = state()
r = rpc("peek", code="doc.addObject('Part::Box', 'Tmp')\ndoc.recompute()\nresult = len(doc.Objects)")
check(r.get("ok") and r.get("result") == len(s1[3]) + 1 and state() == s1,
      "a peek that changes its copy leaves the redo steps alone: %s (redo %s)" % (S(r), list(d.RedoNames)))
r = rpc("replay_goto", n=last)
check(r.get("ok") and state()[1:4] == s0[1:4], "the timeline still walks forward after that peek: %s" % S(r))

# saving / closing: not a text match, and the model's file is not written
path = os.path.join(TMP, "pk.FCStd")
r = rpc("save_doc", path=path)
check(r.get("ok") and os.path.isfile(path), "model saved to a file: %s" % S(r))
h0, f0, s0 = sha(path), d.FileName, state()
r = rpc("peek", code="doc.addObject('Part::Box', 'S')\ndoc.recompute()\ngetattr(doc, 'save')()")
check(sha(path) == h0 and d.FileName == f0 and state() == s0, "a save reached without the text '.save(' does not write the model's file: %s" % S(r))
r = rpc("peek", code="doc.save()\nresult = 1")
check(r.get("ok") and sha(path) == h0 and state() == s0, "doc.save() in peek saves only its copy: %s" % S(r))
r = rpc("peek", code="class Img:\n    def save(self, p):\n        return p\nresult = Img().save('x.png')\ns = '.closeDocument('")
check(r.get("ok") and r.get("result") == "x.png", "harmless code with .save( in it runs: %s" % S(r))
r = rpc("peek", code="c = App.closeDocument\nc(doc.Name)")
check("PK" in FreeCAD.listDocuments() and state() == s0, "closing through an alias closes the copy, not the model: %s" % S(r))
r = rpc("peek", code="result = (doc.Label, len(doc.Objects), doc is App.ActiveDocument)")
check(r.get("ok") and list(r.get("result") or ()) == [d.Label, len(d.Objects), True],
      "the copy reads like the model (label, objects) and is the active document for the code: %s" % S(r))
r = rpc("peek", code="print(1/0)")
check(not r.get("ok") and "ZeroDivisionError" in S(r) and state() == s0, "an error in the code leaves nothing behind: %s" % S(r))

# code that goes around the copy: put back when it can be, said when it cannot
r = rpc("peek", code="App.getDocument('PK').addObject('Part::Box', 'Direct')")
check(state() == s0 and (not r.get("ok") or "PK" in json.dumps(r)),
      "a change made to the open model itself is put back and mentioned: %s" % S(r))
r = rpc("peek", code="App.getDocument('PK').Comment = 'direct'")
check(state() == s0, "a document property set on the open model itself is put back: %s" % S(r))
r = rpc("peek", code="App.getDocument('PK').clearUndos()")
check(not r.get("ok") and "nothing changed" not in S(r) and "PK" in S(r),
      "history cleared on the open model itself: peek says it could not put that back: %s" % S(r))
rpc("python", code="doc.addObject('Part::Box', 'F')")
r = rpc("peek", code="App.getDocument('PK').clearUndos()\nprint(1/0)")
check(not r.get("ok") and "undo history of PK" in S(r), "also when the code then fails, what it did to the model is said: %s" % S(r))
rpc("python", code="doc.addObject('Part::Box', 'E')")
other = FreeCAD.newDocument("Other")
FreeCAD.setActiveDocument("PK")
r = rpc("peek", code="App.closeDocument('Other')")
check(not r.get("ok") and "Other" in S(r) and "nothing changed" not in S(r),
      "another open model closed by the code is reported, not hidden: %s" % S(r))
check(_peek_dirs() == PEEK0, "no peek copy is left on disk")

_harness.summary(bad, "FAILED: %d" % len(bad))
