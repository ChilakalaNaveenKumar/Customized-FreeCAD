"""Deterministic pass: list sources, extract, resolve references, group modules, write data/graph.json."""
import hashlib
import json
import os
import re
import time
from collections import Counter, defaultdict
from pathlib import Path

from . import bindings
from .extract import LANG_OF, extract
from .resolve import Resolver

KG = Path(__file__).resolve().parent.parent
DATA = Path(os.environ.get("CADKG_DATA") or KG / "data")  # CADKG_DATA: scratch data dir for tests
HOME = Path.home()
SOURCES = [  # (prefix in the graph, real root, extensions, keep-filter on the root-relative path)
    ("freecad", HOME / "workarea/ai-cad/cpp/FreeCAD/src", {".py", ".cpp", ".h", ".hpp", ".c", ".cxx", ".cc"}, None),
    ("aibridge", HOME / "workarea/ai-cad/aibridge", {".py"},
     ("AIBridge/", "kb/gen/", "kb/kb.py", "kb/kbsql.py", "tests/")),
    ("addon/AutoCADFeel", HOME / "workarea/ai-cad/addon/AutoCADFeel", {".py"}, None),
    ("addons", HOME / "Library/Application Support/FreeCAD/v1-1/Mod", {".py"}, None),
]
SKIP_DIRS = {"__pycache__", ".git", "3rdParty", "node_modules", ".venv"}
PATCH_DIR = HOME / "workarea/ai-cad/Customized-FreeCAD/freecad-patches"
MODULE_CAP, MODULE_MIN = 30, 3
GENERATED_BYTES_PER_FILE = 150_000  # data-like modules (mesh dumps, generated STEP schema): graph only, no write-up


def file_list():
    out = []
    for prefix, root, exts, keep in SOURCES:
        for dp, dns, fns in os.walk(root):
            dns[:] = sorted(d for d in dns if d not in SKIP_DIRS)
            for fn in sorted(fns):
                ext = os.path.splitext(fn)[1]
                if ext not in exts:
                    continue
                full = os.path.join(dp, fn)
                rel = os.path.relpath(full, root).replace(os.sep, "/")
                if keep and not rel.startswith(keep):
                    continue
                out.append({"path": "%s/%s" % (prefix, rel), "full": full, "lang": LANG_OF[ext],
                            "bytes": os.path.getsize(full)})
    return out


def stub_list():
    """FreeCAD *.pyi binding stubs: read for binding edges, never part of a module's file list."""
    prefix, root = SOURCES[0][0], SOURCES[0][1]
    out = []
    for dp, dns, fns in os.walk(root):
        dns[:] = sorted(d for d in dns if d not in SKIP_DIRS)
        out += [("%s/%s" % (prefix, os.path.relpath(os.path.join(dp, fn), root).replace(os.sep, "/")),
                 os.path.join(dp, fn)) for fn in sorted(fns) if fn.endswith(".pyi")]
    return out


def blob_hash(data: bytes):
    """Git blob id of the content, so a hash can be compared with `git ls-tree` without reading git objects."""
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


def patched_files():
    """freecad path -> patch names that touch it (Customized-FreeCAD/freecad-patches)."""
    out = defaultdict(list)
    for p in sorted(PATCH_DIR.glob("*.patch")):
        for line in p.read_text(errors="replace").splitlines():
            m = re.match(r"(?:diff --git a/src/(\S+) b/|--- a/src/(\S+))", line)  # git and plain `diff -u` patches
            if m and p.name not in out["freecad/" + (m.group(1) or m.group(2))]:
                out["freecad/" + (m.group(1) or m.group(2))].append(p.name)
    return out


# ---------------------------------------------------------------- module grouping
def group_modules(files):
    """Directory modules, at most MODULE_CAP files: split by sub-folder, then alphabetical parts; tiny ones merge up."""
    def split(dirpath, fs):
        if len(fs) <= MODULE_CAP:
            return [(dirpath, [dirpath], fs)]
        depth = dirpath.count("/") + 1
        here = [f for f in fs if f["path"].count("/") == depth]
        sub = defaultdict(list)
        for f in fs:
            if f["path"].count("/") > depth:
                sub[f["path"].split("/")[depth]].append(f)
        out = []
        if len(here) > MODULE_CAP:
            n = (len(here) + MODULE_CAP - 1) // MODULE_CAP
            for i in range(n):
                out.append(("%s (part %d/%d)" % (dirpath, i + 1, n), [dirpath], here[i * MODULE_CAP:(i + 1) * MODULE_CAP]))
        elif here:
            out.append((dirpath, [dirpath], here))
        for name in sorted(sub):
            out += split(dirpath + "/" + name, sub[name])
        return out

    roots = defaultdict(list)
    for f in files:
        for prefix, *_ in SOURCES:
            if f["path"].startswith(prefix + "/"):
                roots[prefix].append(f)
                break
    raw = []
    for prefix in roots:
        raw += split(prefix, roots[prefix])
    # merge modules under MODULE_MIN files into the closest enclosing module that has room
    mods = {name: {"name": name, "dirs": list(dirs), "files": list(fs)} for name, dirs, fs in raw}
    for name, dirs, fs in sorted(raw, key=lambda r: -r[0].count("/")):
        if name not in mods or len(mods[name]["files"]) >= MODULE_MIN:
            continue
        cand = name.split(" (part")[0]
        target = None
        while "/" in cand and target is None:
            cand = cand.rsplit("/", 1)[0]
            room = [m for m in mods.values() if m["name"] != name and m["name"].split(" (part")[0] == cand
                    and len(m["files"]) + len(fs) <= MODULE_CAP]
            target = room[0] if room else None
        if target is None:  # no enclosing module (e.g. a package root with only Init files): join a child
            kids = [m for m in mods.values() if m["name"].startswith(name.split(" (part")[0] + "/")
                    and len(m["files"]) + len(fs) <= MODULE_CAP]
            target = min(kids, key=lambda m: m["name"].count("/")) if kids else None
        if target:
            target["files"] += mods[name]["files"]
            target["dirs"] = sorted(set(target["dirs"] + mods[name]["dirs"]))
            del mods[name]
    return sorted(mods.values(), key=lambda m: m["name"])


def slug(name):
    return re.sub(r"[^A-Za-z0-9._-]+", "_", name).strip("_")[:150]


def build():
    t0 = time.time()
    files = file_list()
    patched = patched_files()
    nodes, raw, facts, cfacts, hashes = [], [], {}, {}, {}
    errors = []
    for f in files:
        try:
            with open(f["full"], "rb") as fh:
                data = fh.read()
            ns, es, fa = extract(data, f["path"], f["lang"])
        except Exception as e:  # one unreadable file never stops the pass
            errors.append("%s: %s" % (f["path"], e))
            continue
        hashes[f["path"]] = blob_hash(data)
        ns[0]["bytes"] = f["bytes"]
        if f["path"] in patched:
            ns[0]["patched_by"] = patched[f["path"]]
        nodes += ns
        raw += es
        facts[f["path"]] = fa
        if f["lang"] == "cpp" and any(t in data for t in bindings.TRIGGERS):
            cfacts[f["path"]] = bindings.scan_cpp(data, f["path"])
    stubs = []
    for path, full in stub_list():
        try:
            data = Path(full).read_bytes()
            stubs += bindings.scan_pyi(data.decode("utf-8", "replace"), path)
            hashes[path] = blob_hash(data)
        except Exception as e:
            errors.append("%s: %s" % (path, e))
    bindings.synth_classes(stubs, nodes, raw)
    t_extract = time.time() - t0
    uniq = {}
    for n in nodes:  # overloads / declaration+definition in one file share an id: keep the first definition
        old = uniq.get(n["id"])
        if old is None or (old.get("decl") and not n.get("decl")):
            uniq[n["id"]] = n
    nodes = list(uniq.values())
    R = Resolver(nodes, raw, facts, files)
    R.gen_using = {(os.path.dirname(s["path"]), s["cpp"] + ".cpp"): s["ns"] for s in stubs}
    R.structure()
    b_edges, model, b_report = bindings.link(R, stubs, cfacts, nodes)
    R.model = model
    edges = R.calls() + b_edges
    t_resolve = time.time() - t0 - t_extract

    mods = group_modules(files)
    path_mod, dir_mod = {}, {}
    for m in mods:
        for f in m["files"]:
            path_mod[f["path"]] = m["name"]
            dir_mod.setdefault(os.path.dirname(f["path"]), m["name"])
    kinds = defaultdict(Counter)
    for n in nodes:
        n["module"] = path_mod.get(n["path"]) or dir_mod.get(os.path.dirname(n["path"]), "")
        if n["path"] in path_mod:
            kinds[n["module"]][n["kind"]] += 1
        for k in ("rt", "scope", "q", "cid", "ns"):
            n.pop(k, None)
    modules = []
    for m in mods:
        b = sum(f["bytes"] for f in m["files"])
        k = kinds[m["name"]]
        modules.append({
            "name": m["name"], "slug": slug(m["name"]), "dirs": m["dirs"],
            "files": sorted(f["path"] for f in m["files"]), "n_files": len(m["files"]), "bytes": b,
            "classes": k["class"] + k["struct"], "functions": k["function"], "methods": k["method"],
            "analyze": b / max(1, len(m["files"])) < GENERATED_BYTES_PER_FILE,
            "patched_files": sorted(f["path"] for f in m["files"] if f["path"] in patched),
        })

    lang = {n["id"]: n.get("lang") for n in nodes}
    calls = Counter((lang.get(e["src"]), e["conf"]) for e in edges if e["type"] == "calls")
    stats = {
        "files": len(files), "bytes": sum(f["bytes"] for f in files), "nodes": len(nodes), "edges": len(edges),
        "node_kinds": dict(Counter(n["kind"] for n in nodes)),
        "edge_types": {"%s/%s" % k: v for k, v in Counter((e["type"], e["conf"]) for e in edges).items()},
        "calls": {"%s/%s" % k: v for k, v in sorted(calls.items())},
        "call_kinds": {"%s/%s" % k: v for k, v in sorted(Counter(
            (e["conf"], e.get("kind", "")) for e in edges if e["type"] == "calls").items())},
        "binds": dict(Counter(e["kind"] for e in edges if e["type"] == "binds")),
        "py_api_calls": {"%s/%s" % k: v for k, v in sorted(Counter(
            (e["conf"], e.get("kind", "")) for e in edges
            if e["type"] == "calls" and e["dst"].startswith("py:")).items())},
        "binding_report": dict(b_report, stubs=len({s["path"] for s in stubs}), stub_classes=len(stubs)),
        "modules": len(modules), "modules_to_analyze": sum(m["analyze"] for m in modules),
        "patched_files": sum(1 for n in nodes if n.get("patched_by")),
        "extract_errors": len(errors),
        "timing_s": {"extract": round(t_extract, 1), "resolve": round(t_resolve, 1),
                     "total": round(time.time() - t0, 1)},
    }
    DATA.mkdir(exist_ok=True)
    built_at = time.strftime("%Y-%m-%dT%H:%M:%S")
    with open(DATA / "graph.json", "w") as fh:
        json.dump({"schema": "cadkg/2", "stats": stats, "modules": modules, "nodes": nodes, "edges": edges}, fh)
    (DATA / "hashes.json").write_text(json.dumps({"built_at": built_at, "algo": "git-blob-sha1", "files": hashes}))
    man_p = DATA / "manifest.json"
    man = json.loads(man_p.read_text()) if man_p.exists() else {}
    man.update({
        "schema": "cadkg/2", "built_at": built_at,
        "sources": [{"prefix": p, "root": str(r), "extensions": sorted(x), "keep": list(k or [])}
                    for p, r, x, k in SOURCES],
        "excluded": ["src/3rdParty", "FreeCAD .ui/.ts/.svg (.pyi stubs are read for binding edges only)",
                     "__pycache__"],
        "stats": stats, "extract_errors": errors[:50],
        "todo": ["patched files are flagged from Customized-FreeCAD/freecad-patches (patched_by on file nodes); "
                 "diffing against the installed app's patched copies is not done yet"],
    })
    man.setdefault("analyses", {})
    man_p.write_text(json.dumps(man, indent=1))
    return stats
