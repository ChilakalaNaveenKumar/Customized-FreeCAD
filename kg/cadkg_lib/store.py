"""data/graph.json + entries.jsonl + modules/*.md -> data/cadkg.sqlite (graph tables + FTS5 text index)."""
import json
import re
import sqlite3

from .build import DATA

DB = DATA / "cadkg.sqlite"


def connect():
    if not DB.exists():
        raise SystemExit("no index yet: run `cadkg build` (or `cadkg index` if data/graph.json exists)")
    return sqlite3.connect(DB)


def terms(q):
    return [t for t in re.findall(r"[A-Za-z0-9_]+", q) if len(t) > 1]


def text_hits(db, q, n):
    """BM25 over write-up sections + entries: (module, type, title, snippet, files, score)."""
    fts = " OR ".join('"%s"' % t for t in terms(q))
    if not fts:
        return []
    return db.execute(
        "SELECT module, type, title, snippet(docs, 3, '»', '«', ' … ', 24), files, "
        "bm25(docs, 2.0, 1.0, 3.0, 1.0, 2.0, 1.0) AS s FROM docs WHERE docs MATCH ? ORDER BY s LIMIT ?",
        (fts, n)).fetchall()


def symbol_hits(db, q, per=8):
    out = []
    for t in terms(q):
        if len(t) >= 3:
            out += [r[0] for r in db.execute(
                "SELECT id FROM nodes WHERE name=? COLLATE NOCASE AND kind!='file' LIMIT ?", (t, per))]
    return out


def _md_sections(md, module):
    parts = re.split(r"(?m)^(?=#{1,3} )", md)
    for p in parts:
        p = p.strip()
        if len(p) < 40:
            continue
        title = p.splitlines()[0].lstrip("# ").strip()
        yield {"module": module, "type": "writeup", "title": title, "body": p,
               "tags": " ".join(re.findall(r"`([A-Za-z_][\w:.]*)`", p)[:40]),
               "files": " ".join(sorted(set(re.findall(r"\[src: ([^\]:]+)", p))))}


def index():
    g = json.loads((DATA / "graph.json").read_text())
    tmp = DB.with_suffix(".tmp")
    if tmp.exists():
        tmp.unlink()
    db = sqlite3.connect(tmp)
    db.executescript("""
        CREATE TABLE nodes(id TEXT PRIMARY KEY, kind TEXT, name TEXT, owner TEXT, path TEXT, module TEXT,
                           line INT, end_line INT, patched TEXT, qname TEXT, decl INT);
        CREATE TABLE edges(src TEXT, dst TEXT, type TEXT, conf TEXT, line INT, kind TEXT);
        CREATE TABLE aliases(alias TEXT, id TEXT);
        CREATE TABLE modules(name TEXT PRIMARY KEY, slug TEXT, json TEXT);
        CREATE TABLE meta(k TEXT PRIMARY KEY, v TEXT);
        CREATE VIRTUAL TABLE docs USING fts5(module, type, title, body, tags, files,
                                             tokenize="unicode61 tokenchars '_'");
    """)
    db.executemany("INSERT INTO nodes VALUES(?,?,?,?,?,?,?,?,?,?,?)", (
        (n["id"], n["kind"], n["name"], n.get("owner", ""), n["path"], n.get("module", ""), n["line"],
         n["end"], ",".join(n.get("patched_by", [])), n.get("qname", ""), n.get("decl", 0)) for n in g["nodes"]))
    db.executemany("INSERT INTO edges VALUES(?,?,?,?,?,?)", (
        (e["src"], e["dst"], e["type"], e["conf"], e.get("line"), e.get("kind", "")) for e in g["edges"]))
    db.executemany("INSERT INTO aliases VALUES(?,?)", (
        (a, n["id"]) for n in g["nodes"] for a in n.get("aliases", ())))
    db.executemany("INSERT INTO modules VALUES(?,?,?)", ((m["name"], m["slug"], json.dumps(m)) for m in g["modules"]))
    db.execute("INSERT INTO meta VALUES('stats', ?)", (json.dumps(g["stats"]),))
    docs = []
    ent = DATA / "entries.jsonl"
    if ent.exists():
        for line in ent.read_text().splitlines():
            if line.strip():
                r = json.loads(line)
                docs.append({"module": r["module"], "type": r["type"], "title": r.get("title", ""),
                             "body": r["text"], "tags": " ".join(r.get("tags", [])),
                             "files": " ".join(r.get("files", []))})
    for md in sorted((DATA / "modules").glob("*.md")) if (DATA / "modules").exists() else []:
        meta_p = md.with_suffix(".json")
        name = json.loads(meta_p.read_text())["module"] if meta_p.exists() else md.stem
        docs += list(_md_sections(md.read_text(), name))
    db.executemany("INSERT INTO docs VALUES(:module,:type,:title,:body,:tags,:files)", docs)
    db.executescript("""
        CREATE INDEX e_src ON edges(src); CREATE INDEX e_dst ON edges(dst);
        CREATE INDEX n_name ON nodes(name COLLATE NOCASE); CREATE INDEX n_owner ON nodes(owner);
        CREATE INDEX n_path ON nodes(path); CREATE INDEX n_qname ON nodes(qname); CREATE INDEX a_alias ON aliases(alias);
    """)
    db.commit()
    db.close()
    tmp.replace(DB)
    return len(g["nodes"]), len(g["edges"]), len(docs)
