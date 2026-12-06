"""kb/gen/build_knowledge.py --out: a scratch build writes its database, reference layer and run summary next to
--out and leaves the live files alone, however the live path is spelled; a missing tool json is said out loud."""
import contextlib, hashlib, importlib.util, io, json, os, sqlite3, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE); import _harness
GEN = os.path.join(HERE, "..", "kb", "gen")
spec = importlib.util.spec_from_file_location("rv_build_knowledge", os.path.join(GEN, "build_knowledge.py"))
bk = importlib.util.module_from_spec(spec); spec.loader.exec_module(bk)
bad = []


def check(c, m):
    print(("ok   " if c else "FAIL ") + m)
    if not c:
        bad.append(m)


def sha(p):
    return hashlib.sha1(open(p, "rb").read()).hexdigest() if os.path.exists(p) else None


LIVE_LAST = os.path.join(bk.KB, "gen", "build_knowledge.last.json")
tmp = tempfile.mkdtemp()
out = os.path.join(tmp, "k.sqlite")
check(bk.side_files(out) == (False, os.path.join(tmp, "k.reference.sqlite"), os.path.join(tmp, "k.last.json")), "a scratch build keeps its side files next to --out")
check(bk.side_files(bk.OUT) == (True, bk.REF_OUT, LIVE_LAST), "the live path gets the live side files")
other = os.path.join(bk.KB, "gen", "..", "knowledge.sqlite")
check(other != bk.OUT and bk.side_files(other)[0] is True, "another spelling of the live path is still the live build")
os.symlink(bk.OUT, os.path.join(tmp, "link.sqlite"))
check(bk.side_files(os.path.join(tmp, "link.sqlite"))[1] == bk.REF_OUT, "a link to the live file is the live build too")

if not os.path.isdir(bk.SRC):
    _harness.skip("FreeCAD source tree not found at %s: the build itself was not run" % bk.SRC)
else:
    before = {p: sha(p) for p in (bk.OUT, bk.REF_OUT, LIVE_LAST, bk.REPORT)}
    ref_calls = []
    bk.build_reference = lambda tprops, o=bk.REF_OUT: ref_calls.append(o)   # the 150 MB layer is not built here
    sys.argv = ["build_knowledge.py", "--out", out]
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        bk.main()
    check(ref_calls == [os.path.join(tmp, "k.reference.sqlite")], "the reference layer is sent next to --out: %s" % ref_calls)
    check({p: sha(p) for p in before} == before, "the live database, reference layer, run summary and report are untouched")
    n = sqlite3.connect(out).execute("SELECT count(*) FROM capability").fetchone()[0] if os.path.exists(out) else 0
    live_n = sqlite3.connect("file:%s?mode=ro" % bk.OUT, uri=True).execute("SELECT count(*) FROM capability").fetchone()[0]
    check(n > 0.9 * live_n, "the scratch database holds the capabilities: %d (live %d)" % (n, live_n))
    lj = os.path.join(tmp, "k.last.json")
    check(os.path.exists(lj) and "counts" in json.load(open(lj)), "the run summary is written next to --out")

    # the tool json is missing: the build goes on and says what the rows lack
    real_kb, bk.KB = bk.KB, tmp
    buf = io.StringIO()
    try:
        with contextlib.redirect_stdout(buf):
            bk.scan_tools()
        err = None
    except Exception as e:
        err = repr(e)
    bk.KB = real_kb
    check(err is None and len(bk.D.tools) > 50, "scan_tools runs without raw/bridge_tools.json: %s" % err)
    check("WARNING" in buf.getvalue() and "bridge_tools.json" in buf.getvalue(), "and prints a warning naming the file: %r" % buf.getvalue()[:120])
    check(bk.D.gaps.get("tool_in_source_not_in_registry_json"), "and lists the tools without registry data as a gap")
    check(bk.input_digest([os.path.join(tmp, "nope.json")]) != bk.input_digest([]), "a missing input changes the digest instead of stopping it")
_harness.summary(bad, "FAILED: %s" % bad)
