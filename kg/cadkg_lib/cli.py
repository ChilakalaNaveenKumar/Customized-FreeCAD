"""cadkg: the ai-cad code knowledge graph (FreeCAD + add-ons + our code). Only `ask` calls a model (local claude CLI)."""
import argparse
import os
import json
import re
import sys
from collections import deque

from . import store
from .build import DATA

_PRIO = {"py_module": 0, "py_class": 0, "py_function": 0, "py_method": 0, "py_attribute": 0,
         "class": 1, "struct": 1, "function": 2, "method": 2, "file": 3}


def _label(db, nid):
    r = db.execute("SELECT kind, name, owner, path, line, qname, decl FROM nodes WHERE id=?", (nid,)).fetchone()
    if not r:
        return "%s  (unresolved)" % nid[1:] if nid.startswith("?") else nid
    kind, name, owner, path, line, qname, decl = r
    return "%s %s%s  [%s:%s]" % (kind, qname or name, " (declaration)" if decl else "", path, line)


def resolve(db, q):
    """Node ids for a symbol: id, qualified name (Ns::Class::method, pkg.mod.func, Part.Shape.cut), short forms."""
    if db.execute("SELECT 1 FROM nodes WHERE id=?", (q,)).fetchone():
        return [q]
    sel = "SELECT id, kind, decl FROM nodes WHERE "
    forms = list(dict.fromkeys([q, q.replace(".", "::"), q.replace("::", ".")]))  # the spelling given wins
    rows = []
    for f in forms:
        rows = rows or db.execute(sel + "qname=?", (f,)).fetchall() + db.execute(
            "SELECT n.id, n.kind, n.decl FROM aliases a JOIN nodes n ON n.id=a.id WHERE a.alias=?", (f,)).fetchall()
    m = re.match(r"^(\w+)(?:\.|::)(\w+)$", q)
    if not rows and m:
        rows = db.execute(sel + "owner=? AND name=?", m.groups()).fetchall()
    if not rows and m:  # module.function: match the file stem
        rows = [r[:3] for r in db.execute(sel.replace("decl", "decl, path") + "name=? AND owner=''", (m.group(2),))
                if r[3].rsplit("/", 1)[-1].rsplit(".", 1)[0] == m.group(1)]
    if not rows and ("." in q or "::" in q):  # partly qualified: match the tail of the qualified name
        for f in forms:
            rows = rows or db.execute(sel + "name=? AND (qname LIKE ? OR qname LIKE ?)",
                                      (re.split(r"::|\.", f)[-1], "%::" + f, "%." + f)).fetchall()
    if not rows:
        rows = db.execute(sel + "name=? COLLATE NOCASE", (q,)).fetchall()
    if not rows:
        rows = db.execute(sel + "kind='file' AND path LIKE ?", ("%" + q,)).fetchall()
    if not rows:
        rows = db.execute(sel + "name LIKE ? LIMIT 200", ("%" + q + "%",)).fetchall()
    rows = sorted(set(rows), key=lambda r: (_PRIO.get(r[1], 4), r[2] or 0, r[0]))
    return [r[0] for r in rows]


def _pick(db, q):
    ids = resolve(db, q)
    if not ids:
        sys.exit("no symbol matches %r (try `cadkg search`)" % q)
    if len(ids) > 1:
        print("%d matches for %r, using the first; give a qualified name or id to pick another:" % (len(ids), q))
        for i in ids[:8]:
            print("   %s   id=%s" % (_label(db, i), i))
        print()
    return ids[0]


def cmd_stats(a):
    db = store.connect()
    s = json.loads(db.execute("SELECT v FROM meta WHERE k='stats'").fetchone()[0])
    man = json.loads((DATA / "manifest.json").read_text())
    print("cadkg  built %s" % man.get("built_at"))
    print("files %d (%.1f MB)  nodes %d  edges %d  modules %d (%d to analyse, rest data-like)" % (
        s["files"], s["bytes"] / 1e6, s["nodes"], s["edges"], s["modules"], s["modules_to_analyze"]))
    print("node kinds:", ", ".join("%s %d" % kv for kv in sorted(s["node_kinds"].items(), key=lambda kv: -kv[1])))
    print("edge types:")
    for k, v in sorted(s["edge_types"].items(), key=lambda kv: -kv[1]):
        print("   %-22s %d" % (k, v))
    if "binds" in s:
        print("binding edges (Python name -> C++): %d" % sum(s["binds"].values()))
        print("   " + ", ".join("%s %d" % kv for kv in sorted(s["binds"].items(), key=lambda kv: -kv[1])))
        print("Python calls that land on a bound API: %d" % sum(s["py_api_calls"].values()))
        print("   " + ", ".join("%s %d" % kv for kv in sorted(s["py_api_calls"].items(), key=lambda kv: -kv[1])))
        print("calls by caller language:")
        for lang in ("cpp", "python"):
            c = {k.split("/")[1]: v for k, v in s["calls"].items() if k.startswith(lang + "/")}
            done = sum(v for k, v in c.items() if k != "unresolved")
            print("   %-7s resolved %d (%s), unresolved %d" % (lang, done, ", ".join(
                "%s %d" % kv for kv in sorted(c.items()) if kv[0] != "unresolved"), c.get("unresolved", 0)))
        print("unresolved calls by reason:")
        for k, v in sorted(s["call_kinds"].items(), key=lambda kv: -kv[1]):
            if k.startswith("unresolved/"):
                print("   %-22s %d" % (k.split("/")[1], v))
    print("files touched by our FreeCAD patches: %d" % s["patched_files"])
    done = len(list((DATA / "modules").glob("*.md"))) if (DATA / "modules").exists() else 0
    n_docs = db.execute("SELECT count(*) FROM docs").fetchone()[0]
    print("module write-ups: %d   searchable text chunks: %d" % (done, n_docs))
    print("build timing (s):", s["timing_s"])


def cmd_search(a):
    db = store.connect()
    if not store.terms(a.query):
        sys.exit("empty query")
    rows = store.text_hits(db, a.query, a.n)
    print("== text (module write-ups + knowledge entries): %d hit(s)" % len(rows))
    for mod, typ, title, snip, files, s in rows:
        print("\n[%s] %s — %s  (bm25 %.1f)" % (typ, mod, title, s))
        print("   " + snip.replace("\n", " "))
        if files:
            print("   files: " + files[:200])
    syms = store.symbol_hits(db, a.query)
    if syms:
        print("\n== symbols named like the query")
        for i in syms[:15]:
            print("   " + _label(db, i))
    if not rows and not syms:
        print("no hits; try other words or `cadkg neighbors <symbol>`")


def cmd_ask(a):
    if a.quick:  # old one-shot module picker
        from . import route
        return route.ask(a.question, lambda: cmd_search(argparse.Namespace(query=a.question, n=a.n)))
    from . import research
    research.ask(a.question, model=a.model)


def _edges(db, nid, direction, types):
    out = []
    if direction in ("out", "both"):
        out += [("→", r) for r in db.execute("SELECT dst, type, conf, line, kind FROM edges WHERE src=?", (nid,))]
    if direction in ("in", "both"):
        out += [("←", r) for r in db.execute("SELECT src, type, conf, line, kind FROM edges WHERE dst=?", (nid,))]
    if types:
        out = [x for x in out if x[1][1] in types]
    return out


def cmd_neighbors(a):
    db = store.connect()
    nid = _pick(db, a.symbol)
    print("# " + _label(db, nid))
    es = _edges(db, nid, a.dir, a.type)
    if not a.unresolved:
        es = [x for x in es if not x[1][0].startswith("?")]
    by = {}
    for arrow, (other, typ, conf, line, kind) in es:
        by.setdefault((arrow, typ), []).append((other, conf, line, kind))
    for (arrow, typ), items in sorted(by.items()):
        print("\n%s %s (%d)" % (arrow, typ, len(items)))
        for other, conf, line, kind in items[:a.n]:
            print("   %s  {%s%s%s}" % (_label(db, other), conf, ": " + kind if kind else "",
                                      (", line %s" % line) if line else ""))
        if len(items) > a.n:
            print("   … %d more (raise -n)" % (len(items) - a.n))


def _adj(db, nid, skip_contains, directed=False):
    for (d, t, c, _l) in db.execute("SELECT dst, type, conf, line FROM edges WHERE src=?", (nid,)):
        if not d.startswith("?") and not (skip_contains and t == "contains"):
            yield d, "-%s->" % t
    if directed:
        return
    for (s, t, c, _l) in db.execute("SELECT src, type, conf, line FROM edges WHERE dst=?", (nid,)):
        if not (skip_contains and t == "contains"):
            yield s, "<-%s-" % t


def cmd_path(a):
    db = store.connect()
    src, dst = _pick(db, a.src), _pick(db, a.dst)
    # 1) follow edges forward (calls/extends/imports...), 2) any direction without containment, 3) with it
    for skip, directed in ((True, True), (True, False), (False, False)):
        prev = {src: None}
        q = deque([(src, 0)])
        while q:
            n, d = q.popleft()
            if n == dst:
                chain = []
                while prev[n]:
                    p, lab = prev[n]
                    chain.append((lab, n))
                    n = p
                print("path (%d hop(s), %s):" % (len(chain), "forward edges only" if directed else
                      "edges in either direction" + ("" if skip else ", via containment")))
                print("   " + _label(db, src))
                for lab, n in reversed(chain):
                    print("   %s %s" % (lab, _label(db, n)))
                return
            if d >= a.depth:
                continue
            for nb, lab in _adj(db, n, skip, directed):
                if nb not in prev:
                    prev[nb] = (n, lab)
                    q.append((nb, d + 1))
    print("no path within %d hops" % a.depth)


def cmd_subgraph(a):
    db = store.connect()
    root = _pick(db, a.symbol)
    seen, frontier = {root}, [root]
    print("# subgraph of " + _label(db, root))
    for depth in range(1, a.depth + 1):
        nxt = []
        for n in frontier:
            for nb, lab in _adj(db, n, False):
                if nb not in seen and len(nxt) < a.limit:
                    seen.add(nb)
                    nxt.append(nb)
                    print("%s%s %s" % ("   " * depth, lab, _label(db, nb)))
        frontier = nxt
        if not nxt:
            break
    print("(%d node(s))" % len(seen))


def cmd_module(a):
    db = store.connect()
    rows = db.execute("SELECT name, slug, json FROM modules WHERE name=?", (a.name,)).fetchall() or \
        db.execute("SELECT name, slug, json FROM modules WHERE name LIKE ? ORDER BY name", ("%" + a.name + "%",)).fetchall()
    if not rows:
        sys.exit("no module matches %r (see `cadkg modules`)" % a.name)
    if len(rows) > 1 and rows[0][0] != a.name:
        print("%d modules match; showing the first. Others: %s\n" % (len(rows), ", ".join(r[0] for r in rows[1:8])))
    name, slug, js = rows[0]
    m = json.loads(js)
    md = DATA / "modules" / (slug + ".md")
    print("# %s — %d files, %.0f KB, %d classes, %d functions, %d methods%s" % (
        name, m["n_files"], m["bytes"] / 1e3, m["classes"], m["functions"], m["methods"],
        "" if m["analyze"] else "  (data-like: graph only)"))
    if m["patched_files"]:
        print("patched by Customized-FreeCAD: " + ", ".join(m["patched_files"]))
    if md.exists():
        print()
        print(md.read_text())
    else:
        print("no write-up yet. files:\n   " + "\n   ".join(m["files"]))


def cmd_modules(a):
    db = store.connect()
    have = {p.stem for p in (DATA / "modules").glob("*.md")} if (DATA / "modules").exists() else set()
    for name, slug, js in db.execute("SELECT name, slug, json FROM modules ORDER BY name"):
        if a.filter and a.filter.lower() not in name.lower():
            continue
        m = json.loads(js)
        print("%s %-60s %3d files %7.0f KB%s" % ("*" if slug in have else " ", name, m["n_files"], m["bytes"] / 1e3,
                                                "" if m["analyze"] else "  data-like"))


def cmd_stale(a):
    from . import stale
    if a.init:
        n, info = stale.init_baseline()
        print("baseline derived for %d write-up(s); git: %s" % (n, json.dumps(info, indent=1)))
    text = stale.render(stale.check())
    if a.write:
        open(a.write, "w").write(text)
    print(text if not a.quiet else "\n".join(text.splitlines()[:3]))


def cmd_build(a):
    from . import build
    s = build.build()
    print(json.dumps(s, indent=1))
    print("indexed nodes/edges/docs:", store.index())


def cmd_index(a):
    print("indexed nodes/edges/docs:", store.index())


def main(argv=None):
    p = argparse.ArgumentParser(prog="cadkg", description=__doc__)
    sp = p.add_subparsers(dest="cmd", required=True)
    sp.add_parser("build", help="full deterministic pass + index").set_defaults(fn=cmd_build)
    sp.add_parser("index", help="re-index graph.json, entries.jsonl, modules/*.md").set_defaults(fn=cmd_index)
    sp.add_parser("stats").set_defaults(fn=cmd_stats)
    s = sp.add_parser("search", help="BM25 keyword search over write-ups + entries, plus symbol names")
    s.add_argument("query"); s.add_argument("-n", type=int, default=8); s.set_defaults(fn=cmd_search)
    s = sp.add_parser("ask", help="a Claude agent researches the write-ups + source and answers with exact functions")
    s.add_argument("question"); s.add_argument("-n", type=int, default=8, help="hits if --quick falls back to search")
    s.add_argument("--model", default=os.environ.get("CADKG_MODEL", "claude-sonnet-5-5"), help="default Sonnet (owner 2026-12-06); haiku/opus also work"); s.add_argument("--quick", action="store_true")
    s.set_defaults(fn=cmd_ask)
    s = sp.add_parser("neighbors"); s.add_argument("symbol")
    s.add_argument("--dir", choices=("in", "out", "both"), default="both")
    s.add_argument("--type", action="append",
                   help="edge type filter (calls, binds, extends, member_of, imports, includes, contains)")
    s.add_argument("--unresolved", action="store_true", help="also list unresolved targets")
    s.add_argument("-n", type=int, default=20); s.set_defaults(fn=cmd_neighbors)
    s = sp.add_parser("path"); s.add_argument("src"); s.add_argument("dst")
    s.add_argument("--depth", type=int, default=6); s.set_defaults(fn=cmd_path)
    s = sp.add_parser("subgraph"); s.add_argument("symbol"); s.add_argument("--depth", type=int, default=2)
    s.add_argument("--limit", type=int, default=15, help="new nodes per level"); s.set_defaults(fn=cmd_subgraph)
    s = sp.add_parser("stale", help="sources changed since the graph build / since each module write-up")
    s.add_argument("--init", action="store_true", help="derive baselines for write-ups stored without hashes")
    s.add_argument("--write", help="also write the list to this file"); s.add_argument("--quiet", action="store_true")
    s.set_defaults(fn=cmd_stale)
    s = sp.add_parser("module"); s.add_argument("name"); s.set_defaults(fn=cmd_module)
    s = sp.add_parser("modules"); s.add_argument("filter", nargs="?"); s.set_defaults(fn=cmd_modules)
    a = p.parse_args(argv)
    a.fn(a)


if __name__ == "__main__":
    main()
