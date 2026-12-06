"""kb/kbsql.py on the real knowledge.sqlite: words, synonyms and typos reach the right tools, kinds and k are kept;
on a stand-in database: a missing table is an error (not "no hits") and a folder with # or ? in its name opens."""
import importlib.util, os, sqlite3, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE); import _harness
KBDIR = os.path.join(HERE, "..", "kb")
bad = []


def check(c, m):
    print(("ok   " if c else "FAIL ") + m)
    if not c:
        bad.append(m)


def fresh(db=None):
    spec = importlib.util.spec_from_file_location("rv_kbsql", os.path.join(KBDIR, "kbsql.py"))
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
    if db:
        m.DB = db
    return m


k = fresh()
check(k.terms("make a 5feet wall, please") == ["feet", "wall"], "stop words go and 5feet is split: %s" % k.terms("make a 5feet wall, please"))
check(k.terms("add a sofa") == ["add", "sofa", "furniture"], "a synonym is added next to the word: %s" % k.terms("add a sofa"))
check("background" in k.terms("change the backgroiudn"), "a typo is corrected from the tool vocabulary: %s" % k.terms("change the backgroiudn"))
check(k.terms("the and of") == [] and k.find("the and of") == [], "only stop words: no terms, no hits")
for q, want in (("render a photo of the house", "render"), ("add a sofa to the bedroom", "furniture"),
                ("change the backgroiudn colour", "background"), ("export step file", "export_file"), ("make a 5feet wall", "wall")):
    got = k.find_tools(q, 5)
    check(got[:1] == [want], "%r -> %s first: %s" % (q, want, got))
r = k.find("wall", 5, ("command",))
check(len(r) == 5 and {x[0] for x in r} == {"command"} and "Arch_Wall" in [x[2] for x in r], "kinds limits the hits to commands: %s" % [x[2] for x in r])
check(len(k.find("wall", 3)) == 3 and len(k.find("wall", 9)) == 9, "k is the number of hits")
check(all(len(x) == 4 for x in k.find("roof", 4)), "each hit is (kind, id, name, label)")
check("background" in k.vocab() and k.vocab() == sorted(k.vocab()), "vocab holds the tool words, sorted")

# stand-in databases
d = os.path.join(tempfile.mkdtemp(), "a#b ?c")
os.makedirs(d)
p = os.path.join(d, "k.sqlite")
c = sqlite3.connect(p)
c.execute("CREATE VIRTUAL TABLE kb_fts USING fts5(ref_kind UNINDEXED, ref_id UNINDEXED, name, words, label, doc)")
c.execute("CREATE VIRTUAL TABLE kb_tri USING fts5(ref_kind UNINDEXED, ref_id UNINDEXED, name, label, doc, tokenize='trigram')")
c.execute("INSERT INTO kb_fts VALUES ('tool', 'tool:wall', 'wall', 'wall partition', 'Make a wall', '')")
c.execute("INSERT INTO kb_tri VALUES ('tool', 'tool:wall', 'wall', 'Make a wall', '')")
c.commit(); c.close()
k2 = fresh(p)
try:
    got = k2.find_tools("wall")
except sqlite3.OperationalError as e:
    got = "raised %s" % e
check(got == ["wall"], "a database in a folder named with # and ? opens: %s" % got)
p3 = os.path.join(d, "broken.sqlite")
c = sqlite3.connect(p3)
c.execute("CREATE VIRTUAL TABLE kb_fts USING fts5(ref_kind UNINDEXED, ref_id UNINDEXED, name, words, label, doc)")
c.commit(); c.close()
k3 = fresh(p3)
try:
    got = k3.find("wall"); check(False, "a missing kb_tri table is reported, got %s" % got)
except sqlite3.OperationalError as e:
    check("kb_tri" in str(e), "a missing kb_tri table is reported: %s" % e)
check(k2._fts(k2._db(), "kb_fts", None, ['wall" NEAR('], None, 5) is not None, "odd characters in a word do not break the query")
_harness.summary(bad, "FAILED: %s" % bad)
