"""Same short class name in different namespaces stays split; lookups by short name list every candidate.
usage: .venv/bin/python tests/test_namespaces.py   (real data/, plus a small in-memory C++ case)"""
import sqlite3

from _util import check, done, run_cli

from cadkg_lib import cli, store
from cadkg_lib.extract import extract
from cadkg_lib.resolve import Resolver

# ---- unit: two namespaces, out-of-line methods reached through `using namespace`, a qualifier, and a block
SRC = {
    "t/a.h": b"namespace A { class System { public: void solve(); int run(); }; }\n",
    "t/b.h": b"namespace B { class System { public: void solve(); void load(); }; class User { System* s; void go(); }; }\n",
    "t/a.cpp": b'#include "a.h"\nusing namespace A;\nvoid System::solve() { run(); }\nint System::run() { return 1; }\n',
    "t/b.cpp": b'#include "b.h"\nnamespace B {\nvoid System::solve() { load(); }\nvoid System::load() {}\n'
               b"void User::go() { s->solve(); A::System x; x.run(); }\n}\n",
}
nodes, raw, facts = [], [], {}
for path, src in SRC.items():
    ns, es, fa = extract(src, path, "cpp")
    nodes += ns; raw += es; facts[path] = fa
R = Resolver(nodes, raw, facts, [{"path": p, "lang": "cpp"} for p in SRC])
R.structure()
edges = R.calls()
q = {n["id"]: n.get("qname") for n in nodes}
member = {(q[e["src"]], q.get(e["dst"])) for e in edges if e["type"] == "member_of"}
check(("A::System::solve", "A::System") in member and ("B::System::solve", "B::System") in member,
      "unit: out-of-line methods join the class of their own namespace")
check(not any(s.startswith("A::") and d.startswith("B::") or s.startswith("B::") and d.startswith("A::")
              for s, d in member if d), "unit: no method is attached across namespaces")
calls = {(q[e["src"]], q.get(e["dst"]), e["kind"]) for e in edges if e["type"] == "calls"}
check(("A::System::solve", "A::System::run", "own_class") in calls, "unit: own-class call resolves inside A")
check(("B::System::solve", "B::System::load", "own_class") in calls, "unit: own-class call resolves inside B")
check(("B::User::go", "B::System::solve", "typed_receiver") in calls, "unit: s->solve() uses the member's type B::System")
check(("B::User::go", "A::System::run", "typed_receiver") in calls, "unit: x.run() uses the local's type A::System")

# ---- real graph
db = sqlite3.connect(store.DB)
classes = dict(db.execute("SELECT qname, id FROM nodes WHERE name='System' AND kind='class'").fetchall())
check({"GCS::System", "Wm4::System"} <= set(classes), "real: GCS::System and Wm4::System are two class nodes")
for qn, folder in (("GCS::System", "freecad/Mod/Sketcher/App/planegcs/"), ("Wm4::System", "freecad/Mod/Mesh/App/WildMagic4/")):
    rows = db.execute("SELECT s.path FROM edges e JOIN nodes s ON s.id=e.src WHERE e.dst=? AND e.type='member_of'",
                      (classes.get(qn),)).fetchall()
    check(rows and all(p.startswith(folder) for (p,) in rows),
          "real: all %d out-of-line methods of %s live under %s" % (len(rows), qn, folder))
for qn, folder in (("App::Document", "freecad/App/"), ("Gui::Document", "freecad/Gui/"),
                   ("Gui::CommandPy", "freecad/Gui/"), ("Path::CommandPy", "freecad/Mod/CAM/")):
    cid = db.execute("SELECT id FROM nodes WHERE qname=? AND kind='class'", (qn,)).fetchone()
    rows = db.execute("SELECT s.path FROM edges e JOIN nodes s ON s.id=e.src WHERE e.dst=? AND e.type='member_of'",
                      cid).fetchall() if cid else []
    check(rows and all(p.startswith(folder) for (p,) in rows),
          "real: %s has %d methods, all from %s" % (qn, len(rows), folder))
ids = cli.resolve(db, "System")
kinds = [db.execute("SELECT qname FROM nodes WHERE id=?", (i,)).fetchone()[0] for i in ids]
check("GCS::System" in kinds and "Wm4::System" in kinds, "real: short name `System` lists both classes")
out = run_cli("neighbors", "System")
check("matches for 'System'" in out and "GCS::System" in out and "Wm4::System" in out,
      "real: `neighbors System` prints the candidates")
check(cli.resolve(db, "Wm4::System") == [classes.get("Wm4::System")], "real: qualified lookup picks exactly one class")
mods = db.execute("SELECT qname, path FROM nodes WHERE name='Module' AND kind='class'").fetchall()
check(len({qn for qn, _ in mods}) > 40, "real: %d classes named Module under %d qualified names" % (
    len(mods), len({qn for qn, _ in mods})))
py = db.execute("SELECT qname FROM nodes WHERE name='get_type' AND path='freecad/Mod/Draft/draftutils/utils.py'").fetchone()
check(py == ("draftutils.utils.get_type",), "real: Python identity is the module path (%s)" % (py,))
check(len(cli.resolve(db, "draftutils.utils.get_type")) == 1, "real: dotted Python lookup finds one node")
done()
