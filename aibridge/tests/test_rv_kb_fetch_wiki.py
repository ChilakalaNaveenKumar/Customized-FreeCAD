"""kb/gen/fetch_wiki.py without the network: a 404 is listed and not asked again, a failed fetch caches nothing and
is retried, redirects are followed, an empty cache file is only ever replaced by page text, repeated errors stop."""
import http.server, importlib.util, json, os, sys, tempfile, threading
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE); import _harness
spec = importlib.util.spec_from_file_location("rv_fetch_wiki", os.path.join(HERE, "..", "kb", "gen", "fetch_wiki.py"))
fw = importlib.util.module_from_spec(spec); spec.loader.exec_module(fw)
bad = []
PAGE = "== Description ==\n" + "The tool makes a wall from a line. " * 5


def check(c, m):
    print(("ok   " if c else "FAIL ") + m)
    if not c:
        bad.append(m)


def site(pages, asked):
    def get(title):
        asked.append(title)
        v = pages.get(title, 404)
        if isinstance(v, Exception):
            raise v
        return (404, "") if v == 404 else (200, v)
    return get


def run(names, pages, d=None, **kw):
    d = d or tempfile.mkdtemp()
    asked, log = [], []
    r = fw.collect(names, os.path.join(d, "cache"), os.path.join(d, "index.json"), get=site(pages, asked), pause=0,
                   log=log.append, **kw)
    return d, r, asked, fw.load_index(os.path.join(d, "index.json"))


def size(d, n):
    p = os.path.join(d, "cache", n + ".wiki")
    return os.path.getsize(p) if os.path.exists(p) else None


# a page that does not exist
d, r, asked, idx = run(["Gone"], {})
check(r["missing"] == {"Gone": "no such page"} and idx["missing"] == {"Gone": "no such page"}, "404 is listed as missing")
check(size(d, "Gone") == 0, "404 leaves an empty cache file")
_d, r2, asked2, _i = run(["Gone"], {"Gone": PAGE}, d)
check(asked2 == [] and size(d, "Gone") == 0, "a listed missing page is not asked again: %s" % asked2)
_d, r3, asked3, idx3 = run(["Gone"], {"Gone": PAGE}, d, recheck=True)
check(asked3 == ["Gone"] and size(d, "Gone") == len(PAGE) and "Gone" not in idx3["missing"], "recheck fetches it and unlists it")

# an empty file left by an earlier failed run is not proof of a missing page
d = tempfile.mkdtemp(); os.makedirs(os.path.join(d, "cache")); open(os.path.join(d, "cache", "Old.wiki"), "w").close()
_d, r, asked, idx = run(["Old"], {"Old": PAGE}, d)
check(asked == ["Old"] and open(os.path.join(d, "cache", "Old.wiki")).read() == PAGE and r["ok"] == ["Old"],
      "an empty cache file with no missing record is fetched again and filled")

# a failed fetch
d, r, asked, idx = run(["Down"], {"Down": OSError("connection reset")})
check(size(d, "Down") is None and idx["missing"] == {} and "Down" in r["errors"], "a network error caches nothing and lists nothing: %s" % r)
open(os.path.join(d, "cache", "Down.wiki"), "w").close()
_d, r, asked, idx = run(["Down"], {"Down": OSError("timed out")}, d)
check(size(d, "Down") == 0 and idx["missing"] == {}, "an error leaves an existing empty file as it was")
_d, r, asked, idx = run(["Down"], {"Down": PAGE}, d)
check(asked == ["Down"] and size(d, "Down") == len(PAGE), "the failed page is retried on the next run")

# repeated errors stop the run
names = ["E%d" % i for i in range(8)]
d, r, asked, idx = run(names, {n: OSError("503") for n in names}, max_errors=3)
check(r["stopped"] and asked == names[:3] and len(r["errors"]) == 3, "three errors in a row stop the run: asked %s" % asked)
d, r, asked, idx = run(["E0", "E1", "Ok", "E2", "E3"], {"E0": OSError("x"), "E1": OSError("x"), "Ok": PAGE, "E2": OSError("x"), "E3": OSError("x")}, max_errors=3)
check(not r["stopped"] and len(asked) == 5, "a good answer resets the error count")

# redirects
d, r, asked, idx = run(["BIM_Cut"], {"BIM_Cut": "#REDIRECT [[Part Cut]]", "Part_Cut": PAGE})
check(asked == ["BIM_Cut", "Part_Cut"] and size(d, "BIM_Cut") == len(PAGE), "a redirect is followed and the target text is cached: %s" % asked)
check(idx["redirect"] == {"BIM_Cut": "Part_Cut"} and r["redirected"] == {"BIM_Cut": "Part_Cut"}, "the redirect is recorded")
d, r, asked, idx = run(["A"], {"A": "#redirect [[B#Usage]]", "B": "#REDIRECT [[C]]", "C": PAGE})
check(asked == ["A", "B", "C"] and idx["redirect"] == {"A": "C"}, "two hops and an anchor are followed: %s" % asked)
d, r, asked, idx = run(["A"], {"A": "#REDIRECT [[B]]", "B": "#REDIRECT [[A]]"})
check("loop" in idx["missing"].get("A", "") and size(d, "A") == 0, "a redirect loop is listed, not followed forever: %s" % idx["missing"])
d, r, asked, idx = run(["A"], {"A": "#REDIRECT [[B]]"})
check("B, which does not exist" in idx["missing"].get("A", ""), "a redirect to a missing page is listed: %s" % idx["missing"])
d, r, asked, idx = run(["Sketcher_CompLine"], {"Sketcher_CompLine": "#REDIRECT [[Sketcher_Workbench]]", "Sketcher_Workbench": PAGE})
check(asked == ["Sketcher_CompLine"] and size(d, "Sketcher_CompLine") == 0 and "overview page Sketcher_Workbench" in idx["missing"]["Sketcher_CompLine"],
      "a command that redirects to its workbench page gets no workbench text: %s" % idx["missing"])
d, r, asked, idx = run(["Workbench_BIM"], {"Workbench_BIM": "#REDIRECT [[BIM_Workbench]]", "BIM_Workbench": PAGE})
check(size(d, "Workbench_BIM") == len(PAGE), "a workbench page that moved is still read")

# a cached bare redirect line is not page text
d = tempfile.mkdtemp(); os.makedirs(os.path.join(d, "cache"))
stub = "#REDIRECT [[Flamingo Workbench]]<noinclude>Dodo is an update of Flamingo with some other revisions</noinclude>"
open(os.path.join(d, "cache", "Dodo_Workbench.wiki"), "w").write(stub)
_d, r, asked, idx = run(["Dodo_Workbench"], {"Dodo_Workbench": stub, "Flamingo_Workbench": PAGE}, d)
check(size(d, "Dodo_Workbench") == len(PAGE), "a cache file holding only a redirect line is fetched again")

# short page; page with content is left alone
d, r, asked, idx = run(["Tiny"], {"Tiny": "stub"})
check("only 4 characters" in idx["missing"].get("Tiny", ""), "a page too short to use is listed with the reason")
_d, r, asked, idx = run(["Tiny2"], {"Tiny2": PAGE}); _d2, r, asked, idx = run(["Tiny2"], {"Tiny2": "changed " * 30}, _d)
check(asked == [] and open(os.path.join(_d, "cache", "Tiny2.wiki")).read() == PAGE, "a cached page is not fetched again")

# http_get against a local stand-in for the wiki
seen = []


class H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        seen.append((self.path, self.headers.get("User-Agent")))
        code = 200 if "title=Real" in self.path else 404 if "title=Gone" in self.path else 503
        body = PAGE.encode() if code == 200 else b"no"
        self.send_response(code); self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)

    def log_message(self, *a):
        pass


srv = http.server.HTTPServer(("127.0.0.1", 0), H)
threading.Thread(target=srv.serve_forever, daemon=True).start()
fw.URL = "http://127.0.0.1:%d/index.php?title=%%s&action=raw" % srv.server_address[1]
check(fw.http_get("Real") == (200, PAGE), "http_get returns the page text")
check(fw.http_get("Gone") == (404, ""), "http_get reports 404 as a missing page")
try:
    fw.http_get("Busy"); check(False, "http_get raises on 503")
except OSError as e:
    check(getattr(e, "code", None) == 503, "http_get raises on 503 (not read as a missing page)")
d = tempfile.mkdtemp()
r = fw.collect(["Real", "Gone", "Busy"], os.path.join(d, "cache"), os.path.join(d, "i.json"), pause=0, log=lambda m: None)
check(r["ok"] == ["Real"] and list(r["missing"]) == ["Gone"] and list(r["errors"]) == ["Busy"], "collect over HTTP sorts 200 / 404 / 503: %s" % r)
check(size(d, "Busy") is None and size(d, "Gone") == 0 and size(d, "Real") == len(PAGE), "only the 404 leaves an empty file")
ua = {u for _p, u in seen}
check(ua == {fw.AGENT} and "@" not in fw.AGENT and os.path.basename(os.path.expanduser("~")) not in fw.AGENT, "requests carry the generic agent name only: %s" % ua)
srv.shutdown()

# the wiki parser does not read a redirect line as a page
spec = importlib.util.spec_from_file_location("rv_wiki", os.path.join(HERE, "..", "kb", "gen", "wiki.py"))
wk = importlib.util.module_from_spec(spec); spec.loader.exec_module(wk)
d = tempfile.mkdtemp(); wk.C = d + "/"
open(os.path.join(d, "R.wiki"), "w").write("#REDIRECT [[Sketcher_Workbench#Sketcher_CompBSplineShowHideGeometryInformation]]")
open(os.path.join(d, "P.wiki"), "w").write(PAGE)
check(wk.parse("R") is None and wk.parse("P")["desc"].startswith("The tool makes a wall"), "wiki.parse ignores a redirect line and reads a page")
_harness.summary(bad, "FAILED: %s" % bad)
