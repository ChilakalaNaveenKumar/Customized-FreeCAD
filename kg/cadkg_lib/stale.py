"""Staleness: which sources changed since the graph was built, and since each module write-up was made."""
import json
import os
import subprocess
import time
from pathlib import Path

from . import build
from .build import DATA, blob_hash

BASE = DATA / "writeup_hashes.json"


def full_path(path):
    for prefix, root, _, _ in sorted(build.SOURCES, key=lambda s: -len(s[0])):
        if path.startswith(prefix + "/"):
            return os.path.join(str(root), path[len(prefix) + 1:])
    return path


def cur_hash(path):
    try:
        return blob_hash(Path(full_path(path)).read_bytes())
    except OSError:
        return None


def _ts(s):
    return time.mktime(time.strptime(s, "%Y-%m-%dT%H:%M:%S"))


def _git(repo, *args):
    try:
        return subprocess.run(["git", "-C", repo] + list(args), capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired):
        return None


def git_heads():
    """graph path -> (HEAD blob id, HEAD commit time) for every source under a readable git repository."""
    out, info = {}, {}
    for prefix, root, _, _ in build.SOURCES:
        root = str(root)
        repos = [(prefix, root)]
        if prefix == "addons":  # every add-on folder is its own clone
            repos = [(prefix + "/" + d, os.path.join(root, d)) for d in sorted(os.listdir(root))
                     if os.path.isdir(os.path.join(root, d))]
        for gp, repo in repos:
            top = _git(repo, "rev-parse", "--show-toplevel")
            if top is None or top.returncode != 0:
                info[gp] = "no readable git metadata"
                continue
            when = int(_git(repo, "log", "-1", "--format=%ct").stdout.strip() or 0)
            head = _git(repo, "rev-parse", "--short", "HEAD").stdout.strip()
            info[gp] = "git HEAD %s (%s)" % (head, time.strftime("%Y-%m-%d %H:%M", time.localtime(when)))
            for line in _git(repo, "ls-tree", "-r", "-z", "HEAD", ".").stdout.split("\0"):  # paths relative to repo
                meta, _, name = line.partition("\t")
                if name:
                    out[gp + "/" + name] = (meta.split()[2], when)
    return out, info


def baseline_file(path, written, heads):
    """[hash the write-up is taken to describe, basis]; hash None = changed or gone since the write-up."""
    try:
        st = os.stat(full_path(path))
    except OSError:
        return [None, "missing"]
    cur = cur_hash(path)
    if st.st_mtime <= written and st.st_ctime <= written:
        return [cur, "time"]  # neither content nor inode changed after the write-up
    head = heads.get(path)
    if head and head[0] == cur and head[1] <= written:
        return [cur, "git"]  # touched later, but identical to a commit older than the write-up
    if st.st_mtime <= written:
        return [cur, "mtime"]  # content time is older, inode changed (rename, chmod, copy with times kept)
    return [None, "changed"]


def init_baseline(modules=None):
    """One-off for write-ups stored before hashes were recorded: derive their baseline from file times and git."""
    man = json.loads((DATA / "manifest.json").read_text())
    mods = modules or {m["name"]: m["files"] for m in json.loads((DATA / "graph.json").read_text())["modules"]}
    base = json.loads(BASE.read_text()) if BASE.exists() else {"modules": {}}
    heads, info = git_heads()
    added = 0
    for name, a in man.get("analyses", {}).items():
        if name in base["modules"] or name not in mods:
            continue
        w = _ts(a["written_at"])
        base["modules"][name] = {"written_at": a["written_at"], "slug": a["slug"], "recorded": "derived",
                                 "files": {f: baseline_file(f, w, heads) for f in mods[name]}}
        added += 1
    base["git"] = info
    BASE.write_text(json.dumps(base, indent=0))
    return added, info


def record(name, files, slug):
    """Called when a write-up is stored: hash every file of the module as it is now."""
    base = json.loads(BASE.read_text()) if BASE.exists() else {"modules": {}}
    md = DATA / "modules" / (slug + ".md")
    base["modules"][name] = {"written_at": time.strftime("%Y-%m-%dT%H:%M:%S"), "slug": slug, "recorded": "hashed",
                             "writeup_hash": blob_hash(md.read_bytes()) if md.exists() else None,
                             "files": {f: [cur_hash(f), "hashed"] for f in files}}
    BASE.write_text(json.dumps(base, indent=0))


def check():
    """-> {'graph': {changed,new,deleted,built_at}, 'modules': [...], 'no_baseline': [...]}"""
    out = {"graph": {"changed": [], "new": [], "deleted": []}, "modules": [], "no_baseline": []}
    hp = DATA / "hashes.json"
    listed = {f["path"]: f["full"] for f in build.file_list()}
    listed.update(dict(build.stub_list()))
    cur = {}

    def h(path):
        if path not in cur:
            cur[path] = cur_hash(path)
        return cur[path]

    if hp.exists():
        rec = json.loads(hp.read_text())
        out["graph"]["built_at"] = rec["built_at"]
        out["graph"]["changed"] = sorted(p for p in rec["files"] if p in listed and h(p) != rec["files"][p])
        out["graph"]["new"] = sorted(p for p in listed if p not in rec["files"])
        out["graph"]["deleted"] = sorted(p for p in rec["files"] if p not in listed)
    else:  # graph built before hashes were recorded: file times are all there is
        built = json.loads((DATA / "manifest.json").read_text())["built_at"]
        out["graph"].update(built_at=built, by="mtime (no hashes.json)",
                            changed=sorted(p for p, f in listed.items() if os.stat(f).st_mtime > _ts(built)))
    g_mods = {m["name"]: m for m in json.loads((DATA / "graph.json").read_text())["modules"]}
    mod_of = {f: m["name"] for m in g_mods.values() for f in m["files"]}
    base = json.loads(BASE.read_text())["modules"] if BASE.exists() else {}
    have = {p.stem for p in (DATA / "modules").glob("*.md")}
    for name, b in sorted(base.items()):
        files = []
        for f, (want, basis) in sorted(b["files"].items()):
            if f not in listed:
                files.append(("deleted", f))
            elif want is None or h(f) != want:
                files.append(("changed", f))
        files += [("added", f) for f in sorted(g_mods.get(name, {}).get("files", [])) if f not in b["files"]]
        now_in = sorted({mod_of[f] for f in b["files"] if f in mod_of} - {name})
        if files or name not in g_mods:
            out["modules"].append({"module": name, "slug": b["slug"], "written_at": b["written_at"],
                                   "n_files": len(b["files"]), "files": files,
                                   "regrouped_into": now_in if name not in g_mods else []})
    out["no_baseline"] = sorted(m["name"] for m in g_mods.values() if m["slug"] in have and m["name"] not in base)
    out["no_writeup"] = sorted(m["name"] for m in g_mods.values() if m["analyze"] and m["slug"] not in have)
    return out


def render(r):
    g = r["graph"]
    lines = ["# cadkg stale  (checked %s)" % time.strftime("%Y-%m-%d %H:%M:%S"),
             "# graph built %s: %d file(s) changed, %d new, %d deleted since then%s" % (
                 g.get("built_at"), len(g["changed"]), len(g["new"]), len(g["deleted"]),
                 "  [%s]" % g["by"] if g.get("by") else ""),
             "# write-ups: %d stale module(s), %d stale file(s); %d module(s) to analyse without a write-up" % (
                 len(r["modules"]), sum(len(m["files"]) for m in r["modules"]), len(r["no_writeup"])), ""]
    lines.append("## write-ups whose sources changed since they were written")
    for m in r["modules"]:
        lines.append("[module] %s  (data/modules/%s.md, written %s)  %d of %d file(s)%s" % (
            m["module"], m["slug"], m["written_at"], len(m["files"]), m["n_files"],
            "  MODULE REGROUPED -> " + "; ".join(m["regrouped_into"]) if m["regrouped_into"] else ""))
        lines += ["   %-8s %s" % f for f in m["files"]]
    lines += ["", "## files changed since the graph was built (run `cadkg build`)"]
    lines += ["   %-8s %s" % (k, f) for k in ("changed", "new", "deleted") for f in g[k]]
    if r["no_baseline"]:
        lines += ["", "## write-ups without a recorded baseline (run `cadkg stale --init`)"] + \
                 ["   " + n for n in r["no_baseline"]]
    lines += ["", "## modules to analyse that have no write-up"] + ["   " + n for n in r["no_writeup"]]
    return "\n".join(lines) + "\n"
