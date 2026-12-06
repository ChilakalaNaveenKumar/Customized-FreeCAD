"""`cadkg stale` on a scratch copy: nothing stale after a build, then edits / new / deleted files are reported.
usage: .venv/bin/python tests/test_stale.py   (works in a temp dir; never touches real sources or data/)"""
import json
import os
import shutil
import tempfile
import time

tmp = tempfile.mkdtemp(prefix="cadkg_stale_")
os.environ["CADKG_DATA"] = os.path.join(tmp, "data")

from _util import KG, check, done, run_cli  # noqa: E402

from cadkg_lib import build, stale, store  # noqa: E402
from pathlib import Path  # noqa: E402

src = Path(tmp) / "src" / "proj"
(src / "pkg").mkdir(parents=True)
real = Path(KG) / "cadkg_lib"  # scratch copies of three of our own files
for name, dest in (("store.py", "store.py"), ("route.py", "route.py"), ("research.py", "pkg/research.py")):
    shutil.copy(real / name, src / dest)
build.SOURCES = [("proj", src, {".py"}, None)]
build.PATCH_DIR = Path(tmp) / "nopatches"
stats = build.build()
store.index()
check(stats["files"] == 3 and (build.DATA / "hashes.json").exists(), "scratch build wrote hashes for 3 files")
mod = json.loads((build.DATA / "graph.json").read_text())["modules"][0]
(build.DATA / "modules").mkdir()
(build.DATA / "modules" / (mod["slug"] + ".md")).write_text("# write-up\n")
stale.record(mod["name"], mod["files"], mod["slug"])  # what tools/add_analysis.py does when it stores a write-up

r = stale.check()
check(not r["modules"] and not r["graph"]["changed"] and not r["graph"]["new"], "fresh: nothing stale")

with open(src / "store.py", "a") as fh:
    fh.write("\n# edited after the write-up\n")
os.utime(src / "route.py")  # touched only: same content must not count
(src / "pkg" / "added.py").write_text("def new():\n    return 1\n")
os.remove(src / "pkg" / "research.py")
r = stale.check()
check(r["graph"]["changed"] == ["proj/store.py"], "graph: edited file is listed (touch alone is not): %s" % r["graph"]["changed"])
check(r["graph"]["new"] == ["proj/pkg/added.py"] and r["graph"]["deleted"] == ["proj/pkg/research.py"],
      "graph: new and deleted files are listed")
files = r["modules"][0]["files"] if r["modules"] else []
check(("changed", "proj/store.py") in files and ("deleted", "proj/pkg/research.py") in files
      and not any(f == "proj/route.py" for _, f in files), "write-up: changed + deleted listed, touched file is not")
out_file = os.path.join(tmp, "stale.txt")
out = run_cli("stale", "--write", out_file)
check("[module] " + mod["name"] in out and "changed  proj/store.py" in out and os.path.exists(out_file),
      "`cadkg stale` prints the module and writes the list")

build.build()
r = stale.check()
check(not r["graph"]["changed"] and not r["graph"]["new"] and not r["graph"]["deleted"], "after a rebuild the graph is fresh")
check(any(("added", "proj/pkg/added.py") in m["files"] for m in r["modules"]),
      "write-up stays stale after the rebuild, and the new file shows as added")

# write-ups stored before hashes existed: baseline from file times
os.remove(stale.BASE)
man = json.loads((build.DATA / "manifest.json").read_text())
man["analyses"] = {mod["name"]: {"slug": mod["slug"], "written_at": time.strftime("%Y-%m-%dT%H:%M:%S",
                                                                                  time.localtime(time.time() + 5))}}
(build.DATA / "manifest.json").write_text(json.dumps(man))
n, _ = stale.init_baseline()
r = stale.check()
check(n == 1 and not [f for m in r["modules"] for k, f in m["files"] if k == "changed"],
      "derived baseline: files older than the write-up count as unchanged")
os.remove(stale.BASE)
man["analyses"][mod["name"]]["written_at"] = "2020-01-01T00:00:00"
(build.DATA / "manifest.json").write_text(json.dumps(man))
stale.init_baseline()
r = stale.check()
check(any(k == "changed" for m in r["modules"] for k, _ in m["files"]),
      "derived baseline: files newer than the write-up count as changed")
shutil.rmtree(tmp)
done()
