"""Python <-> C++ bindings declared in the FreeCAD sources: *.pyi stubs, PyMethodDef tables, PyCXX modules/classes."""
import ast
import bisect
import os
import re
from collections import defaultdict

NORM = {"FreeCAD": "App", "FreeCADGui": "Gui", "__FreeCADBase__": "Base"}
# Return types that no stub declares; each one read in the C++ source (file:line of the getPyObject call).
KNOWN = {
    "App.ActiveDocument": ("I", "App.Document"),      # App/Application.cpp:1051
    "App.activeDocument": ("I", "App.Document"),      # App/ApplicationPy.cpp:487
    "App.getDocument": ("I", "App.Document"),         # App/ApplicationPy.cpp:508
    "App.newDocument": ("I", "App.Document"),         # App/ApplicationPy.cpp:409
    "App.openDocument": ("I", "App.Document"),        # App/ApplicationPy.cpp:361
    "Gui.ActiveDocument": ("I", "Gui.Document"),      # Gui/Application.cpp:1277
    "Gui.activeDocument": ("I", "Gui.Document"),      # Gui/ApplicationPy.cpp sActiveDocument
    "Gui.getDocument": ("I", "Gui.Document"),         # Gui/ApplicationPy.cpp:691
    "Gui.Selection.getSelection": ("L", "App.DocumentObject"),  # Gui/Selection/Selection.cpp:2764
}
# Property class -> Python type its getPyObject() returns (App/PropertyGeo.cpp, PropertyLinks.cpp:768,
# Part/App/PropertyTopoShape.cpp:178, Mesh/App/MeshProperties.cpp:846).
PROP_PY = {"PropertyPartShape": "Part.Shape", "PropertyPlacement": "Base.Placement", "PropertyVector": "Base.Vector",
           "PropertyMatrix": "Base.Matrix", "PropertyRotation": "Base.Rotation", "PropertyMeshKernel": "Mesh.Mesh",
           "PropertyLink": "App.DocumentObject"}
RANK = ["import", "known_factory", "ret_annot", "attr_annot", "local_var", "self_attr", "module_var", "prop_name"]
TRIGGERS = (b"add_varargs_method", b"add_keyword_method", b"add_noargs_method", b"PYCXX_ADD_", b"PyMethodDef",
            b"PyModuleDef", b"addType(", b"tp_name", b"PyModule_Add", b"ExtensionModule<", b"getInstance()")

_COMMENT = re.compile(r'"(?:\\.|[^"\\\n])*"|//[^\n]*|/\*.*?\*/', re.S)
RX = {k: re.compile(v, re.S) for k, v in {
    "extmod": r'ExtensionModule<\s*(\w+)\s*>\s*\(\s*"([\w.]+)"',
    "add": r'add_(?:varargs|keyword|noargs)_method\s*\(\s*"(\w+)"\s*,\s*&\s*([\w:]+?)::(\w+)\s*[,)]',
    "pycxx": r'PYCXX_ADD_(?:VARARGS|NOARGS|KEYWORDS)_METHOD\s*\(\s*(\w+)\s*,\s*(\w+)\s*,',
    "bname": r'behaviors\(\)\s*\.\s*name\(\s*"([\w.]+)"',
    "table": r'PyMethodDef\s+([\w:]+)\s*\[\s*\]\s*=\s*\{',
    "entry": r'\{\s*"(\w+)"\s*,\s*([^,{}]+?)\s*,\s*METH_',
    "moddef": r'PyModuleDef\s+(\w+)\s*=\s*\{\s*PyModuleDef_HEAD_INIT\s*,\s*"([\w.]+)"\s*,[^,]*,[^,]*,\s*([\w:]+)',
    "alias": r'\b(\w+)\s*=\s*([\w:]+::Methods)\s*;',
    "addfuncs": r'PyModule_AddFunctions\(\s*(\w+)\s*,\s*([\w:]+)\s*\)',
    "tableptr": r'PyMethodDef\s*\*\s*\w+\s*=\s*(\w+)\s*;',
    "addtype": r'addType\(\s*&?\s*([\w:]+?)\s*::\s*(?:Type|type_object\(\))\s*,\s*(\w+)\s*,\s*"(\w+)"',
    "tpname": r'([\w:]+?)\s*::\s*Type\s*\.\s*tp_name\s*=\s*"([\w.]+)"',
    "v_init": r'\b(\w+)\s*=\s*(?:[\w:]+::)?initModule\(\)',
    "v_lit": r'\b(\w+)\s*=\s*(?:PyImport_ImportModule|PyImport_AddModule|PyDict_GetItemString\(\s*modules\s*,)\s*\(?\s*"([\w.]+)"',
    "v_create": r'\b(\w+)\s*=\s*PyModule_Create\(\s*&(\w+)\s*\)',
    "v_attr": r'PyObject\s*\*\s*(\w+)\s*\(\s*(\w+)\.getAttr\(\s*"(\w+)"\s*\)',
    "v_wrap": r'Py::(?:Object|Module)\s+(\w+)\s*\(\s*(\w+)\s*\)',
    "v_fn": r'\b(\w+)\s*=\s*(init_\w+)\s*\(\s*\)',
    "v_new": r'\b(\w+)\s*=\s*[^;=]*?addModule\(\s*new\s+([\w:]+)',
    "initfn": r'PyMODINIT_FUNC\s+(\w+)\s*\([^)]*\)\s*\{(.*?)\n\}',
    "addobj": r'PyModule_AddObject\(\s*(\w+)\s*,\s*"(\w+)"\s*,\s*([^;]+?)\)\s*;',
    "modinit": r'PyMOD_INIT_FUNC\(\s*(\w+)\s*\)',
    "inst": r'Py::Module\(\s*(\w+)\s*\)\s*\.setAttr\(\s*std::string\(\s*"(\w+)"\s*\)\s*,\s*Py::Object\(\s*([\w:]+)::getInstance\(\)',
}.items()}


def norm(name):
    head, _, rest = name.partition(".")
    return NORM.get(head, head) + ("." + rest if rest else "")


# ---------------------------------------------------------------- *.pyi stubs
def _kw(deco):
    return {k.arg: k.value.value for k in getattr(deco, "keywords", []) if isinstance(k.value, ast.Constant)}


def scan_pyi(text, path):
    """Stub classes as the FreeCAD generator reads them (Tools/bindings/model/generateModel_Python.py)."""
    tree = ast.parse(text)
    imports = {}
    for n in tree.body:
        if isinstance(n, ast.ImportFrom):
            imports.update({a.asname or a.name: n.module or "" for a in n.names})
    parts = path.split("/")
    module = parts[2] if parts[1] == "Mod" else parts[1]
    out = []
    for c in tree.body:
        if not isinstance(c, ast.ClassDef) or not c.bases:
            continue
        kw, explicit = {}, False
        for d in c.decorator_list:
            f = d.func if isinstance(d, ast.Call) else d
            if isinstance(f, ast.Name) and f.id == "export":
                kw, explicit = _kw(d), True
        base = ast.unparse(c.bases[0]).split("[", 1)[0].split(".")[-1]
        imp = imports.get(base, "")
        parent_mod = imp.split(".", 1)[0] if "." in imp else module
        ns, twin = kw.get("Namespace") or module, kw.get("Twin") or c.name
        cls = {"path": path, "line": c.lineno, "end": c.end_lineno, "cls": c.name, "explicit": explicit,
               "cpp": kw.get("Name") or c.name + "Py", "ns": ns, "twin": twin,
               "twin_ptr": kw.get("TwinPointer") or c.name, "tp_name": kw.get("PythonName") or ns + "." + twin,
               "father": kw.get("Father") or (base if base == "PyObjectBase" else base + "Py"),
               "father_ns": kw.get("FatherNamespace") or parent_mod, "base": base, "imports": imports,
               "methods": [], "attrs": [], "decls": ""}
        for d in c.decorator_list:  # extra C++ members the generator pastes into the class
            if isinstance(d, ast.Call) and getattr(d.func, "id", "") == "class_declarations" and d.args:
                cls["decls"] = str(getattr(d.args[0], "value", ""))
        seen = set()
        for s in c.body:
            if isinstance(s, ast.FunctionDef) and s.name not in seen:
                seen.add(s.name)
                decos = {d.id for d in s.decorator_list if isinstance(d, ast.Name)}
                cls["methods"].append({"name": s.name, "line": s.lineno, "end": s.end_lineno,
                                       "static": bool(decos & {"staticmethod", "classmethod"}),
                                       "ret": ast.unparse(s.returns) if s.returns else ""})
            elif isinstance(s, ast.AnnAssign) and isinstance(s.target, ast.Name):
                ann = ast.unparse(s.annotation)
                cls["attrs"].append({"name": s.target.id, "line": s.lineno, "ro": ann.startswith("Final"),
                                     "type": ann})
        out.append(cls)
    explicit = [c for c in out if c["explicit"]]
    return explicit or out[:1]


# ---------------------------------------------------------------- C++ registration code
def scan_cpp(source: bytes, path):
    """Regex facts of one C++ file: (kind, line, groups). Comments are blanked first so dead code never binds."""
    text = source.decode("utf-8", "replace")
    text = _COMMENT.sub(lambda m: m.group(0) if m.group(0)[0] == '"' else re.sub(r"[^\n]", " ", m.group(0)), text)
    starts = [m.start() for m in re.finditer("\n", text)]
    line = lambda pos: bisect.bisect_left(starts, pos) + 1
    out = []
    for kind, rx in RX.items():
        if kind == "entry":
            continue
        for m in rx.finditer(text):
            g = m.groups()
            if kind == "table":
                end = text.find("};", m.end())
                g = (g[0], [(e.group(1), re.findall(r"[\w:]+", e.group(2))[-1], line(m.end() + e.start()))
                            for e in RX["entry"].finditer(text[m.end():end])])
            elif kind == "initfn":
                d = re.search(r"PyModule_Create\(\s*&(\w+)", g[1])
                g = (g[0], d.group(1) if d else "")
            out.append((kind, line(m.start()), g))
    return out


class _ModVars:
    """Which Python module a C++ variable holds, from the assignments of one file."""

    def __init__(self, facts, defs):
        self.ev = []  # (line, var, name)
        by = defaultdict(list)
        for kind, ln, g in facts:
            by[kind].append((ln, g))
        inits = sorted(by["modinit"])
        initfn = {g[0]: defs.get(g[1]) for _, g in by["initfn"]}
        literal = set()
        todo = sorted([(ln, k, g) for k in ("v_init", "v_lit", "v_create", "v_attr", "v_wrap", "v_fn")
                       for ln, g in by[k]])
        for ln, k, g in todo:
            name = None
            if k == "v_init":
                prev = [n for l, n in inits if l <= ln]
                name = prev[-1][0] if prev else None
            elif k == "v_lit":
                name = g[1]
                literal.add(g[0])
            elif k == "v_create":
                name = defs.get(g[1])
            elif k == "v_fn":
                name = initfn.get(g[1])
            elif k == "v_wrap":
                name = self.at(g[1], ln)
            elif k == "v_attr":
                p = self.at(g[1], ln)
                name = p + "." + g[2] if p else None
            if name:
                self.ev.append((ln, g[0], name))
        self.alias, self.sub = {}, {}  # dotted alias -> module ; ext-module class text -> dotted name
        newvar = {g[0]: g[1] for _, g in by["v_new"]}
        for ln, (parent, name, child) in sorted(by["addobj"]):
            p = self.at(parent, ln)
            v = re.match(r"\w+$", child.strip())
            new = re.search(r"new\s+([\w:]+)", child)
            if p and v and child.strip() in newvar:
                self.sub[newvar[child.strip()]] = p + "." + name
            elif p and v and self.at(child.strip(), ln):
                if child.strip() in literal:
                    self.alias[p + "." + name] = self.at(child.strip(), ln)
                else:
                    self.ev = [(l, var, p + "." + name if var == child.strip() else n) for l, var, n in self.ev]
            elif p and new:
                self.sub[new.group(1)] = p + "." + name

    def last(self, line):
        """Module of the nearest module variable assigned before `line` (a table walked into `module`'s dict)."""
        before = [(l, n) for l, v, n in self.ev if l <= line]
        return max(before)[1] if before else None

    def at(self, var, line):
        ev = [(l, n) for l, v, n in self.ev if v == var]
        before = [n for l, n in ev if l <= line]
        return before[-1] if before else (ev[0][1] if ev else None)


# ---------------------------------------------------------------- Python-side model
class Model:
    def __init__(self):
        self.names, self.cls, self.ret, self.inst, self.alias = {}, {}, {}, dict(KNOWN), {}
        self.props, self.declared = defaultdict(set), defaultdict(set)
        self.node = {}

    def canon(self, dotted):
        dotted = norm(dotted)
        for a in sorted(self.alias, key=len, reverse=True):
            if dotted == a or dotted.startswith(a + "."):
                return self.alias[a] + dotted[len(a):]
        return dotted

    def lookup(self, cls, name, what="meth"):
        seen, queue = set(), [cls]
        while queue:
            c = queue.pop(0)
            if c in seen or c not in self.cls:
                continue
            seen.add(c)
            if name in self.cls[c][what]:
                return self.cls[c][what][name]
            queue += self.cls[c]["bases"]
        return None

    def guess(self, name):
        ids = self.declared.get(name, ())
        return self.node[next(iter(ids))] if len(ids) == 1 and len(name) > 3 else None

    def _same(self, chains, caller, R, depth, label, local):
        vals = [self.value(c, caller, R, depth + 1, local) if c else (None, []) for c in chains]
        if any(v[0] is None for v in vals) or len({v[0] for v in vals}) != 1:
            return None, []
        return vals[0][0], vals[0][1] + [label]

    def _head(self, name, caller, R, depth, local=True):
        """Value of a bare name inside `caller`: local assignment, import alias, then module-level assignment."""
        path = caller["path"]
        if local and caller["kind"] != "file":
            chains = R.assign.get(caller["id"], {}).get(name)
            if chains is not None:
                return self._same(chains, caller, R, depth, "local_var", True)
        target = R.py_alias.get(path, {}).get(name)
        if target:
            return self.names.get(self.canon(target)), ["import"]
        chains = R.assign.get("file:" + path, {}).get(name)
        if chains is not None:
            return self._same(chains, caller, R, depth, "module_var", False)
        return None, []

    def value(self, chain, caller, R, depth=0, local=True):
        """Evaluate a receiver chain to ('M'|'C'|'I'|'L'|'F'|'P', ...) plus the labels of the steps used."""
        if depth > 3 or not chain:
            return None, []
        steps = chain[1:]
        if chain[0][1] == "self" and steps and steps[0][0] == "f" and R.cls_of.get(caller["id"]):
            chains = R.attrs.get(R.cls_of[caller["id"]], {}).get(steps[0][1])
            cur, labels = None, []
            if chains:
                cur, labels = self._same(chains, caller, R, depth, "self_attr", False)
                steps = steps[1:]
        else:
            cur, labels = self._head(chain[0][1], caller, R, depth, local)
        for s in steps:
            k = s[0]
            if k == "f":
                nxt = None
                if cur and cur[0] == "M":
                    key = cur[1] + "." + s[1]
                    nxt = self.names.get(self.canon(key))
                    if nxt is None and key in self.inst:
                        nxt, labels = self.inst[key], labels + ["known_factory"]
                elif cur and cur[0] in ("C", "I"):
                    m = self.lookup(cur[1], s[1])
                    t = self.lookup(cur[1], s[1], "attr_t")
                    if m:
                        nxt = ("F", m)
                    elif t:
                        nxt, labels = t, labels + ["attr_annot"]
                if nxt is None and (cur is None or cur[0] == "I") and s[1] in self.props:
                    nxt, labels = ("P", tuple(sorted(self.props[s[1]]))), labels + ["prop_name"]
                cur = nxt
            elif k == "()":
                if cur and cur[0] == "C":
                    cur = ("I", cur[1])
                elif cur and cur[0] == "F":
                    q = self.node[cur[1]]["qname"]
                    if cur[1] in self.ret:
                        cur, labels = self.ret[cur[1]], labels + ["ret_annot"]
                    elif q in self.inst:
                        cur, labels = self.inst[q], labels + ["known_factory"]
                    else:
                        cur = None
                else:
                    cur = None
            else:
                cur = ("I", cur[1]) if cur and cur[0] == "L" else None
        return cur, labels

    def call(self, e, caller, R):
        """(target node, kind, conf) for a Python call that lands on a bound API, else None."""
        if e.get("r") is False:
            return None
        name = e.get("n")
        if name is None:  # bare call: Vector(...) after `from FreeCAD import Vector`
            v, labels = self._head(e["dst"][5:], caller, R, 0)
            tid = "py:" + v[1] if v and v[0] == "C" else v[1] if v and v[0] == "F" else None
        else:
            v, labels = self.value(e["r"], caller, R)
            tid = None
            if v and v[0] == "M":
                t = self.names.get(self.canon(v[1] + "." + name))
                tid = "py:" + t[1] if t and t[0] == "C" else t[1] if t and t[0] == "F" else None
            elif v and v[0] in ("C", "I"):
                tid = self.lookup(v[1], name)
            elif v and v[0] == "P":
                hits = {self.lookup(c, name) for c in v[1]} - {None}
                tid = hits.pop() if len(hits) == 1 else None
        if not tid or tid not in self.node:
            return None
        kind = max(labels, key=RANK.index) if labels else "import"
        return self.node[tid], kind, "resolved" if kind == "import" else "inferred"


# ---------------------------------------------------------------- linking
def synth_classes(stubs, nodes, raw):
    """Nodes for the generated *Py classes (declared by the stub, emitted by the build) and the stub files."""
    have = {n.get("q") for n in nodes if n["kind"] == "class"}

    def member(s, name, rt, line):  # generated member function: declared by the stub, no body in the tree
        nodes.append({"id": "method:%s:%s::%s.%s" % (s["path"], s["ns"], s["cpp"], name), "kind": "method",
                      "name": name, "owner": s["cpp"], "path": s["path"], "lang": "cpp", "line": line,
                      "end": line, "ns": s["ns"] + "::" + s["cpp"], "q": "%s::%s::%s" % (s["ns"], s["cpp"], name),
                      "cid": s["cid"], "decl": 1, "gen": 1, "rt": rt})
        raw.append({"src": s["cid"], "dst": nodes[-1]["id"], "type": "contains"})
    for path in sorted({s["path"] for s in stubs}):
        nodes.append({"id": "file:" + path, "kind": "file", "name": os.path.basename(path), "path": path,
                      "lang": "pyi", "line": 1, "end": max(s["end"] for s in stubs if s["path"] == path)})
    for s in stubs:
        q = s["ns"] + "::" + s["cpp"]
        s["cid"] = "class:%s:%s" % (s["path"], q)
        if q in have:
            s["cid"] = next(n["id"] for n in nodes if n.get("q") == q and n["kind"] == "class")
        else:
            nodes.append({"id": s["cid"], "kind": "class", "name": s["cpp"], "owner": "", "path": s["path"],
                          "lang": "cpp", "line": s["line"], "end": s["end"], "ns": s["ns"], "q": q, "gen": 1})
            raw.append({"src": "file:" + s["path"], "dst": s["cid"], "type": "contains"})
            raw.append({"src": s["cid"], "dst": "ref:" + s["father"], "type": "extends",
                        "full": s["father_ns"] + "::" + s["father"]})
        member(s, "get%sPtr" % s["twin"], s["ns"] + "::" + s["twin_ptr"], s["line"])
        for m in re.finditer(r"^\s*(?:static\s+|virtual\s+)?(?:const\s+)?([\w:]+)\s*[*&]*\s*(\w+)\s*\(", s["decls"], re.M):
            if m.group(2) != s["cpp"] and m.group(1) not in ("return", "new", "friend", "class"):
                member(s, m.group(2), m.group(1), s["line"])


def _annot(text, stub, by_cls, pyname):
    """Stub annotation -> ('I'|'L', python class) when it names a bound class."""
    text = text.replace('"', "").replace("'", "").strip()
    m = re.match(r"(?:Final|Optional)\[(.+)\]$", text)
    if m:
        return _annot(m.group(1), stub, by_cls, pyname)
    m = re.match(r"(?:typing\.)?(?:List|list|Sequence|Tuple|tuple)\[([\w.]+)(?:, \.\.\.)?\]$", text)
    if m:
        t = _annot(m.group(1), stub, by_cls, pyname)
        return ("L", t[1]) if t and t[0] == "I" else None
    if not re.match(r"\w+$", text):
        return None
    cands = by_cls.get(text, [])
    if len(cands) > 1:
        imp = stub["imports"].get(text, "")
        want = imp.replace(".", "/") + ".pyi"
        cands = [c for c in cands if imp and c["path"].endswith("/" + want)] or \
                [c for c in cands if os.path.dirname(c["path"]) == os.path.dirname(stub["path"])]
    return ("I", pyname[cands[0]["cid"]]) if len(cands) == 1 and cands[0]["cid"] in pyname else None


def link(R, stubs, cfacts, nodes):
    """Create the Python API nodes and `binds` edges; return (edges, model, report)."""
    edges, model, rep = [], Model(), defaultdict(int)
    by_id = R.by_id
    fn_index = defaultdict(list)
    for n in nodes:
        if n["kind"] in ("method", "function") and n.get("lang") == "cpp":
            fn_index[n["path"]].append(n)

    def enclosing(path, line):
        best = None
        for n in fn_index.get(path, ()):
            if n["line"] <= line <= n["end"] and (best is None or n["line"] >= best["line"]):
                best = n
        return best

    def ctx(path, line):
        n = enclosing(path, line)
        if n:
            return R._ctx(n)
        nss = sorted({x.get("ns", "") for x in fn_index.get(path, ())}, key=len)
        return (nss[0] if nss else ""), path

    def cls_at(text, path, line):
        ns, _ = ctx(path, line)
        hit = R.find_class(text, ns, path)
        if hit is None:
            for ns2 in {x.get("ns", "") for x in fn_index.get(path, ())}:
                hit = hit or R.find_class(text, ns2, path)
        return hit

    def fn_at(text, path, line, cls=None):
        scope, _, name = text.rpartition("::")
        if scope:
            c = cls_at(scope, path, line)
            m = R.method(c["id"], name)[0] if c else None
            if m is None:
                fns = [f for f in R.cpp_fn.get(name, []) if f.get("ns", "").endswith(scope)]
                m = fns[0] if len(fns) == 1 else None
            return m
        if cls and R.method(cls["id"], name)[0]:
            return R.method(cls["id"], name)[0]
        same = [f for f in R.cpp_fn.get(name, []) if f["path"] == path]
        return same[0] if len(same) == 1 else None

    def add_node(kind, qname, path, line, owner="", end=None):
        nid = "py:" + qname
        if nid not in model.node:
            n = {"id": nid, "kind": kind, "name": qname.rsplit(".", 1)[-1], "owner": owner, "path": path,
                 "lang": "pyapi", "line": line, "end": end or line, "qname": qname}
            model.node[nid] = n
            nodes.append(n)
            by_id[nid] = n
        return nid

    def module(name, path="", line=1):
        name = model.canon(name)
        nid = add_node("py_module", name, path, line)
        if path and not model.node[nid]["path"]:
            model.node[nid].update(path=path, line=line, end=line)
        model.names[name] = ("M", name)
        if "." in name:
            parent = module(name.rsplit(".", 1)[0])
            _contains(parent, nid)
        return nid

    done = set()

    def _contains(a, b):
        if (a, b) not in done:
            done.add((a, b))
            edges.append({"src": a, "dst": b, "type": "contains", "conf": "declared"})

    def bind(src, dst, kind, line=None):
        if (src, dst["id"], kind) not in done:
            done.add((src, dst["id"], kind))
            e = {"src": src, "dst": dst["id"], "type": "binds", "conf": "declared", "kind": kind}
            if line:
                e["line"] = line
            edges.append(e)
            rep[kind] += 1

    # 1) per-file module variables, module definitions, method tables
    defs, aliases = {}, {}
    for path, facts in cfacts.items():
        for kind, ln, g in facts:
            if kind == "moddef":
                defs[g[0]] = g[1]
            elif kind == "alias":
                aliases[g[0]] = g[1]
    mv, ext_name, table_mod, cls_names, tp_names, behav = {}, {}, defaultdict(set), defaultdict(list), {}, {}
    for path, facts in cfacts.items():
        mv[path] = _ModVars(facts, defs)
        model.alias.update({norm(a): norm(t) for a, t in mv[path].alias.items()})
    tkey = lambda ident, path: ident.split("::")[-2] if "::" in ident else path + ":" + ident  # statics are per file
    for path, facts in cfacts.items():
        v = mv[path]
        for kind, ln, g in facts:
            if kind == "extmod":
                n = enclosing(path, ln)
                c = by_id.get(R.cls_of.get(n["id"])) if n else None
                c = c if c and c["name"] == g[0] else cls_at(g[0], path, ln)
                if c:
                    ext_name[c["id"]] = (g[1], path, ln)
            elif kind == "moddef":
                var = next((x[2][0] for x in facts if x[0] == "v_create" and x[2][1] == g[0]), None)
                name = (v.at(var, 10 ** 9) if var else None) or g[1]
                table_mod[tkey(aliases.get(g[2], g[2]), path)].add((name, path, ln))
            elif kind == "addfuncs" and v.at(g[0], ln):
                table_mod[tkey(aliases.get(g[1], g[1]), path)].add((v.at(g[0], ln), path, ln))
            elif kind == "tableptr" and v.last(ln):
                table_mod[tkey(g[0], path)].add((v.last(ln), path, ln))
            elif kind == "bname":
                n = enclosing(path, ln)
                if n and R.cls_of.get(n["id"]):
                    behav[R.cls_of[n["id"]]] = g[0]
    for path, facts in cfacts.items():  # sub-modules: PyModule_AddObject(m_module, "BRepFeat", brepFeat.module()...)
        for kind, ln, g in facts:
            if kind != "addobj":
                continue
            n = enclosing(path, ln)
            cid = R.cls_of.get(n["id"]) if n else None
            var = re.match(r"(\w+)\.module\(\)", g[2].strip())
            if g[0] == "m_module" and cid in ext_name and var:
                t = R.field_class(cid, var.group(1))
                if t and t["id"] in ext_name:
                    ext_name[t["id"]] = (ext_name[cid][0] + "." + g[1],) + ext_name[t["id"]][1:]
        for text, dotted in mv[path].sub.items():
            c = cls_at(text, path, 1)
            if c and c["id"] in ext_name:
                ext_name[c["id"]] = (dotted,) + ext_name[c["id"]][1:]
    for path, facts in cfacts.items():
        v = mv[path]
        for kind, ln, g in facts:
            if kind == "addtype":
                c, m = cls_at(g[0], path, ln), v.at(g[1], ln)
                if c and m:
                    cls_names[c["id"]].append((model.canon(m + "." + g[2]), path, ln))
                else:
                    rep["addtype_unplaced"] += 1
            elif kind == "tpname":
                c = cls_at(g[0], path, ln)
                if c:
                    tp_names[c["id"]] = g[1]

    # 2) bound classes: stubs first, then PyCXX extension classes that register methods
    pyname, by_cls = {}, defaultdict(list)

    def py_class(cid, tp, path, line, end, kind):
        names = [n for n, _, _ in cls_names.get(cid, [])]
        tp = model.canon(tp_names.get(cid, tp))
        canon = tp if (tp in names or not names) else min(names, key=len)
        nid = add_node("py_class", canon, path, line, end=end)
        pyname[cid] = canon
        model.cls.setdefault(canon, {"bases": [], "meth": {}, "attr": {}, "attr_t": {}})
        for alias in set(names + [tp, canon]):
            model.names.setdefault(alias, ("C", canon))
        model.node[nid]["aliases"] = sorted(set(names + [tp]) - {canon})
        if "." in canon:
            reg = next(((p, ln) for n, p, ln in cls_names.get(cid, []) if n == canon), (path, line))
            _contains(module(canon.rsplit(".", 1)[0], *reg), nid)
        bind(nid, by_id[cid], kind)
        return nid

    for s in stubs:
        by_cls[s["cls"]].append(s)
        s["py"] = py_class(s["cid"], s["tp_name"], s["path"], s["line"], s["end"], "pyi_class")
        _contains("file:" + s["path"], s["py"])
        twin = R.find_class(s["ns"] + "::" + s["twin"], "", s["path"]) or \
            R.type_class(s["ns"] + "::" + s["twin_ptr"], "", s["path"])  # TwinPointer may be a typedef
        if isinstance(twin, dict) and twin["id"] != s["cid"]:
            bind(s["cid"], twin, "twin")
        else:
            rep["twin_not_in_graph"] += 1
    for s in stubs:
        canon, c = pyname[s["cid"]], model.cls[pyname[s["cid"]]]
        father = R.find_class(s["father_ns"] + "::" + s["father"], "", s["path"])
        if father and father["id"] in pyname and pyname[father["id"]] != canon:
            c["bases"].append(pyname[father["id"]])
            edges.append({"src": s["py"], "dst": "py:" + pyname[father["id"]], "type": "extends",
                          "conf": "declared", "kind": "pyi_base"})
        for m in s["methods"]:
            nid = add_node("py_method", canon + "." + m["name"], s["path"], m["line"], owner=canon, end=m["end"])
            c["meth"][m["name"]] = nid
            model.declared[m["name"]].add(nid)
            _contains(s["py"], nid)
            impl = R.meths.get(s["cid"], {}).get("PyInit" if m["name"] == "__init__" else m["name"])
            if impl:
                bind(nid, impl, "pyi_method")
            else:
                rep["pyi_method_without_impl"] += 1
            t = _annot(m["ret"], s, by_cls, pyname) if m["ret"] else None
            if t:
                model.ret[nid] = t
        init = R.meths.get(s["cid"], {}).get("PyInit")
        if init:  # calling the class runs the hand-written PyInit
            bind(s["py"], init, "pyi_init")
        for a in s["attrs"]:
            nid = add_node("py_attribute", canon + "." + a["name"], s["path"], a["line"], owner=canon)
            c["attr"][a["name"]] = nid
            _contains(s["py"], nid)
            for pre, kind in (("get", "pyi_getter"), ("set", "pyi_setter")):
                impl = R.meths.get(s["cid"], {}).get(pre + a["name"])
                if impl and not (pre == "set" and a["ro"]):
                    bind(nid, impl, kind)
                elif pre == "get":
                    rep["pyi_attr_without_getter"] += 1
            t = _annot(a["type"], s, by_cls, pyname)
            if t:
                c["attr_t"][a["name"]] = t

    # 3) PyCXX: module functions and extension-class methods
    for path, facts in cfacts.items():
        for kind, ln, g in facts:
            if kind not in ("add", "pycxx"):
                continue
            n = enclosing(path, ln)
            own = by_id.get(R.cls_of.get(n["id"])) if n else None
            if kind == "add":
                c = own if own and own["name"] == g[1].split("::")[-1] else cls_at(g[1], path, ln)
                pyn, meth = g[0], g[2]
            else:
                c, pyn, meth = own, g[0], g[1]
            impl = R.method(c["id"], meth)[0] if c else None
            if not impl:
                rep["pycxx_unresolved"] += 1
                continue
            if c["id"] in ext_name:
                mod = module(*ext_name[c["id"]])
                nid = add_node("py_function", model.node[mod]["qname"] + "." + pyn, path, ln)
                model.names[model.node[nid]["qname"]] = ("F", nid)
                _contains(mod, nid)
                bind(nid, impl, "pycxx_module_function", ln)
            else:
                if c["id"] not in pyname:
                    py_class(c["id"], behav.get(c["id"], c["name"]), c["path"], c["line"], c["end"], "pycxx_class")
                canon = pyname[c["id"]]
                nid = add_node("py_method", canon + "." + pyn, path, ln, owner=canon)
                model.cls[canon]["meth"][pyn] = nid  # not in `declared`: these names mirror Qt, guessing misfires
                _contains("py:" + canon, nid)
                bind(nid, impl, "pycxx_method", ln)

    # 4) PyMethodDef tables
    for path, facts in cfacts.items():
        for kind, ln, g in facts:
            if kind != "table":
                continue
            cls = cls_at(g[0].rsplit("::", 1)[0], path, ln) if "::" in g[0] else None
            mods = table_mod.get(tkey(g[0], path))
            if not mods:
                rep["methoddef_table_without_module"] += 1
                continue
            for mname, mpath, mline in sorted(mods):
                mod = module(mname, mpath, mline)
                for pyn, cfn, eln in g[1]:
                    impl = None if cfn == "nullptr" else fn_at(cfn, path, eln, cls)
                    if not impl:
                        rep["methoddef_entry_unresolved"] += 1
                        continue
                    nid = add_node("py_function", model.node[mod]["qname"] + "." + pyn, path, eln)
                    model.names[model.node[nid]["qname"]] = ("F", nid)
                    _contains(mod, nid)
                    bind(nid, impl, "methoddef", eln)

    # 5) instances published as module attributes, property-name typing
    for path, facts in cfacts.items():
        for kind, ln, g in facts:
            if kind == "inst":
                c, m = cls_at(g[2], path, ln), mv[path].at(g[0], ln)
                if c and m and c["id"] in pyname:
                    model.inst[model.canon(m + "." + g[1])] = ("I", pyname[c["id"]])
    for cid, fields in R.fields.items():
        for name, t in fields.items():
            short = t.split("<", 1)[0].split("::")[-1].strip()
            if short in PROP_PY and PROP_PY[short] in model.cls:
                model.props[name].add(PROP_PY[short])
    model.inst = {k: v for k, v in model.inst.items() if v[1] in model.cls}
    return edges, model, dict(rep)
