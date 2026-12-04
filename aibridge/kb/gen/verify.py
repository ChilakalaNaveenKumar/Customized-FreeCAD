import os, sys, json, traceback, tempfile
import FreeCAD as App
SN = os.environ["KB_SNIPS"]; RES = os.environ["KB_RES"]
PRE = "import FreeCAD as App, Part, Draft, Arch\nfrom FreeCAD import Vector as V\ndoc = App.newDocument('t')\n"
OUT = tempfile.mkdtemp(prefix="kbv")
done, crashed = set(), set()
if os.path.exists(RES):
    for ln in open(RES):
        r = json.loads(ln)
        if r.get("start"): crashed.add(r["start"])
        else: done.add(r["id"]); crashed.discard(r["id"])
def log(o):
    with open(RES, "a") as f: f.write(json.dumps(o) + "\n")
def asc(s): return s.encode("ascii", "replace").decode()
for ln in open(SN):
    c = json.loads(ln)
    i = c["id"]
    if i in done: continue
    if i in crashed:
        log({"id": i, "ok": False, "error": "crash: FreeCAD segfault"}); continue
    log({"start": i})
    code = c["python"].replace("$TMP", OUT)
    g = {"__name__": "kbsnippet"}
    try:
        exec(PRE + code, g)
        d = g["doc"]
        d.recompute()
        bad = [o.Name for o in d.Objects if "Invalid" in o.State or ("Error" in o.State)]
        if bad: raise RuntimeError("invalid objects after recompute: " + ",".join(bad[:4]))
        chk = c.get("check")
        if chk: exec(chk.replace("$TMP", OUT), g)
        log({"id": i, "ok": True})
    except Exception as e:
        log({"id": i, "ok": False, "error": asc(("%s: %s" % (type(e).__name__, e)))[:240]})
    try: App.closeDocument(g["doc"].Name)
    except Exception: pass
print("VDONE"); sys.stdout.flush()
os._exit(0)
