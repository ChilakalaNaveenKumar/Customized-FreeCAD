"""Reference resolution: namespace-qualified identity, typed C++ calls, Python calls (graph + binding API)."""
import builtins
import os
import re
from collections import defaultdict

_PY_BUILTINS = set(dir(builtins))
_PY_COMMON = set(dir(str) + dir(list) + dir(dict) + dir(set) + dir(bytes) + dir(tuple)) | {
    "read", "write", "close", "open", "flush", "seek", "readline", "readlines", "connect", "emit", "disconnect"}
SMART = {"shared_ptr", "unique_ptr", "weak_ptr", "QPointer", "Reference", "optional", "reference_wrapper",
         "WeakPtrT", "CoinPtr"}
CONTAINER = re.compile(r"(?:std::)?(?:vector|list|deque|set|unordered_set|array|QList|QVector)\s*<\s*([^,<>]+?)\s*[,>]")
_QUALS = re.compile(r"\b(const|volatile|static|inline|virtual|typename|class|struct|mutable|constexpr|friend|"
                    r"explicit|extern|unsigned|signed)\b")
EXT = "<external>"


def _suffix_index(paths, strip_ext):
    idx = defaultdict(list)
    for p in paths:
        q = p[:-len(os.path.splitext(p)[1])] if strip_ext else p
        if strip_ext and q.endswith("/__init__"):
            q = q[:-9]
        parts = q.split("/")
        for i in range(1, len(parts)):  # skip the graph prefix itself
            idx["/".join(parts[i:])].append(p)
    return idx


def _nearest(cands, path, key=lambda c: c):
    """The candidate whose path shares the longest prefix with `path`; None if empty or tied."""
    if len(cands) <= 1:
        return cands[0] if cands else None
    score = lambda c: len(os.path.commonprefix([key(c), path]))
    best = max(cands, key=score)
    return best if sum(1 for c in cands if score(c) == score(best)) == 1 else None


def _py_import_targets(text, path):
    """Module paths ('a/b') an import statement may refer to, relative ones made absolute."""
    text = re.sub(r"\s+", " ", text.replace("\\\n", " "))
    m = re.match(r"from (\.*)([\w.]*) import (.+)", text)
    out = []
    if m:
        dots, mod, names = m.groups()
        names = [x.split(" as ")[0].strip(" ()") for x in names.split(",")]
        if dots:
            base = path.rsplit("/", len(dots))[0]
            mod_path = base + ("/" + mod.replace(".", "/") if mod else "")
            out += [("abs", mod_path)] + [("abs", mod_path + "/" + n) for n in names if n and n != "*"]
        else:
            out += [("rel", mod.replace(".", "/"))] + [("rel", mod.replace(".", "/") + "/" + n)
                                                     for n in names if n and n != "*"]
    else:
        for part in text[len("import "):].split(","):
            out.append(("rel", part.split(" as ")[0].strip().replace(".", "/")))
    return out


def py_aliases(text):
    """Import statement -> {local name: dotted target} ('import FreeCAD as App' -> {'App': 'FreeCAD'})."""
    text = re.sub(r"[()\\]", " ", re.sub(r"#.*", "", text))
    text = re.sub(r"\s+", " ", text).strip()
    out = {}
    m = re.match(r"from ([\w.]+) import (.+)", text)
    if m:
        for part in m.group(2).split(","):
            bits = part.split()
            if bits and bits[0] != "*":
                out[bits[-1]] = m.group(1) + "." + bits[0]
    elif text.startswith("import "):
        for part in text[7:].split(","):
            bits = part.split()
            if len(bits) == 3:
                out[bits[2]] = bits[0]
            elif bits:
                out[bits[0].split(".")[0]] = bits[0].split(".")[0]
    return out


def py_module_name(path):
    """Graph path -> importable dotted module ('freecad/Mod/Draft/draftutils/utils.py' -> 'draftutils.utils')."""
    p = path[:-3] if path.endswith(".py") else path
    parts = p.split("/")
    if parts[0] == "freecad":
        parts = parts[3:] if parts[1] == "Mod" and len(parts) > 3 else parts[2:] if len(parts) > 2 else parts[1:]
    elif parts[0] == "addons":
        parts = parts[2:] if len(parts) > 2 else parts[1:]
    elif parts[0] == "addon":
        parts = parts[2:]
    else:
        parts = parts[1:]
    if parts and parts[-1] == "__init__":
        parts = parts[:-1]
    return ".".join(parts)


def _deref(t, arrow):
    """Unwrap a ('smart', class) value: `->` gives the pointee, `.` is a call on the pointer type (external)."""
    return (t[1] if arrow else EXT) if isinstance(t, tuple) else t


def _scopes(ns):
    """'A::B' -> ['A::B', 'A', '']."""
    out, parts = [], ns.split("::") if ns else []
    for i in range(len(parts), 0, -1):
        out.append("::".join(parts[:i]))
    return out + [""]


class Resolver:
    def __init__(self, nodes, raw, facts, files):
        self.nodes, self.raw, self.files = nodes, raw, files
        self.by_id = {n["id"]: n for n in nodes}
        self.using = {p: f["using"] for p, f in facts.items() if f["using"]}
        self.using_names = {p: f["using_names"] for p, f in facts.items() if f["using_names"]}
        self.alias_t = defaultdict(list)
        for p, f in facts.items():
            for ns, name, target in f["alias"]:
                self.alias_t[name].append((ns, target, p))
        self.vars, self.fields, self.assign, self.attrs = {}, {}, {}, {}
        for f in facts.values():
            self.vars.update(f["vars"]); self.fields.update(f["fields"])
            self.assign.update(f["assign"]); self.attrs.update(f["attrs"])
        self.cpp_cls, self.py_cls = defaultdict(list), defaultdict(list)
        self.cpp_fn, self.py_name, self.cpp_meth_name = defaultdict(list), defaultdict(list), defaultdict(list)
        for n in nodes:
            k, lang = n["kind"], n.get("lang")
            if k in ("class", "struct"):
                (self.cpp_cls if lang == "cpp" else self.py_cls)[n["name"]].append(n)
            if lang == "python" and k != "file":
                self.py_name[n["name"]].append(n)
            elif lang == "cpp" and k == "function":
                self.cpp_fn[n["name"]].append(n)
            elif lang == "cpp" and k == "method":
                self.cpp_meth_name[n["name"]].append(n)
        self.edges, self.imports_of, self.includes = [], defaultdict(set), defaultdict(set)
        self.bases, self.meths, self.cls_of = defaultdict(list), defaultdict(dict), {}
        self.py_alias = defaultdict(dict)
        self._memo, self._closure, self.model = {}, {}, None
        self.ext_base = set()  # classes with a base that is not in the graph
        self.gen_using = {}  # (dir, 'XPy.cpp') -> namespace the generated file opens with `using namespace`

    # ------------------------------------------------------------ structure
    def structure(self):
        """imports/includes, contains, extends, member_of; then qualified names and per-class method tables."""
        files = self.files
        py_files = [f["path"] for f in files if f["lang"] == "python"]
        py_idx, py_set = _suffix_index(py_files, True), set(py_files)
        all_idx = _suffix_index([f["path"] for f in files], False)
        for e in self.raw:
            if e["type"] not in ("imports", "includes"):
                continue
            src_path, hit = e["src"][5:], None
            if e["type"] == "includes":
                hit = _nearest(all_idx.get(e["dst"][7:], []), src_path)
            else:
                self.py_alias[src_path].update(py_aliases(e["dst"][7:]))
                for kind, mp in _py_import_targets(e["dst"][7:], src_path):
                    if kind == "abs":
                        for cand in (mp + ".py", mp + "/__init__.py"):
                            if cand in py_set:
                                hit = cand
                    else:
                        hit = _nearest(py_idx.get(mp, []), src_path) or hit
            if hit and hit != src_path:
                self.edges.append({"src": e["src"], "dst": "file:" + hit, "type": e["type"], "conf": "resolved"})
                self.imports_of[e["src"]].add("file:" + hit)
                if e["type"] == "includes":
                    self.includes[src_path].add(hit)
            else:
                self.edges.append({"src": e["src"], "dst": "?" + e["dst"][7:][:200], "type": e["type"],
                                   "conf": "unresolved"})
                gen = self.gen_using.get((os.path.dirname(src_path), os.path.basename(e["dst"][7:])))
                if gen:
                    self.using.setdefault(src_path, []).append(gen)
        seen = set()
        for e in self.raw:
            t = e["type"]
            if t == "contains":
                self.edges.append(dict(e, conf="extracted"))
            elif t in ("extends", "member_of"):
                src = self.by_id.get(e["src"])
                if not src or (e["src"], e["dst"], t) in seen:
                    continue
                seen.add((e["src"], e["dst"], t))
                if src["lang"] == "cpp":
                    hit = self.find_class(e.get("full") or e["dst"][4:], src.get("ns", ""), src["path"])
                else:
                    hit = self._py_base(e, src)
                if hit and hit["id"] != src["id"]:
                    (self.bases[src["id"]].append(hit["id"]) if t == "extends" else
                     self.cls_of.__setitem__(src["id"], hit["id"]))
                elif t == "extends":
                    self.ext_base.add(src["id"])
                self.edges.append({"src": e["src"], "dst": hit["id"] if hit else "?" + e["dst"][4:], "type": t,
                                   "conf": "resolved" if hit else "unresolved"})
        order = [n for n in self.nodes if n["kind"] in ("class", "struct")] + \
                [n for n in self.nodes if n["kind"] in ("function", "method")]  # classes get their qname first
        for n in order:
            cid = n.pop("cid", "") or self.cls_of.get(n["id"])
            if cid:
                self.cls_of[n["id"]] = cid
            q = n.pop("q", n["name"])
            if n["lang"] == "python":
                n["qname"] = (py_module_name(n["path"]) + "." + q).lstrip(".")
            elif n["kind"] == "method" and cid and n.get("scope"):
                n["qname"] = self.by_id[cid]["qname"] + "::" + n["name"]
            else:
                n["qname"] = q
            if n["kind"] == "method" and cid:
                old = self.meths[cid].get(n["name"])
                if old is None or (old.get("decl") and not n.get("decl")):
                    self.meths[cid][n["name"]] = n

    def _py_base(self, e, src):
        cands = [c for c in self.py_cls.get(e["dst"][4:], []) if c["id"] != src["id"]]
        same = [c for c in cands if c["path"] == src["path"]]
        if len(same) == 1:
            return same[0]
        via = [c for c in cands if "file:" + c["path"] in self.imports_of.get("file:" + src["path"], ())]
        return via[0] if len(via) == 1 else _nearest(cands, src["path"], key=lambda n: n["path"])

    # ------------------------------------------------------------ C++ classes and types
    def closure(self, path):
        """Files `path` includes, directly or through other files of the graph."""
        if path not in self._closure:
            seen, stack = set(), [path]
            while stack:
                for inc in self.includes.get(stack.pop(), ()):
                    if inc not in seen:
                        seen.add(inc)
                        stack.append(inc)
            self._closure[path] = seen
        return self._closure[path]

    def _visible(self, ns, path):
        vis = _scopes(ns)
        for u in self.using.get(path, ()):
            vis += [u] + [s + "::" + u for s in _scopes(ns) if s]
        return vis

    def find_class(self, text, ns, path):
        """Class node for a (possibly qualified) C++ type name seen from scope `ns` in file `path`, or None."""
        key = (text, ns, path)
        if key in self._memo:
            return self._memo[key]
        parts = [p.strip() for p in text.split("<", 1)[0].split("::") if p.strip()]
        if len(parts) == 1 and parts[0] in self.using_names.get(path, ()):
            parts = self.using_names[path][parts[0]].split("::")
        cands = self.cpp_cls.get(parts[-1], []) if parts else []
        hit = None
        if cands:
            scope_of = lambda c: c.get("ns", "")
            vis = self._visible(ns, path)
            if len(parts) > 1:
                qual = "::".join(parts[:-1])
                m = [c for c in cands if scope_of(c) == qual or scope_of(c).endswith("::" + qual)
                     or any(v and v + "::" + qual == scope_of(c) for v in vis)]
            else:
                m = [c for c in cands if scope_of(c) in vis]
                if len(m) > 1:  # innermost visible scope wins
                    best = min(vis.index(scope_of(c)) for c in m)
                    m = [c for c in m if vis.index(scope_of(c)) == best]
                if not m and len(cands) == 1 and (cands[0]["path"] in self.closure(path) or
                                                  os.path.dirname(cands[0]["path"]) == os.path.dirname(path)):
                    m = cands  # not in a visible namespace, but the only class of that name and its header is included
            if len(m) > 1:
                stem = os.path.splitext(path)[0]
                near = [c for c in m if os.path.splitext(c["path"])[0] == stem] or \
                       [c for c in m if c["path"] in self.includes.get(path, ())] or \
                       [c for c in m if c["path"] in self.closure(path)]
                m = near if len(near) == 1 else [_nearest(m, path, key=lambda n: n["path"])]
            hit = m[0] if m else None
        self._memo[key] = hit
        return hit

    def type_class(self, text, ns, path, depth=0):
        """Declared type text -> class node, EXT (a type that is not in the graph) or None (no type)."""
        text = _QUALS.sub(" ", text or "").replace("*", " ").replace("&", " ").strip()
        if not text or text == "auto" or text == "void":
            return None
        if "<" in text:
            outer, inner = text.split("<", 1)
            if outer.strip().split("::")[-1] in SMART:  # ('smart', T): `->` reaches T, `.` the pointer itself
                t = self.type_class(inner.rsplit(">", 1)[0].split(",")[0], ns, path, depth)
                return ("smart", t) if isinstance(t, dict) else t
            text = _QUALS.sub(" ", outer).strip()
        hit = self.find_class(text, ns, path)
        if hit is None and depth < 3:  # typedef / using alias, looked up like a class name
            parts = [p.strip() for p in text.split("::") if p.strip()]
            vis, qual = self._visible(ns, path), "::".join(parts[:-1])
            for a_ns, target, a_path in self.alias_t.get(parts[-1], ()) if parts else ():
                if (a_ns == qual or a_ns.endswith("::" + qual)) if qual else a_ns in vis:
                    return self.type_class(target, a_ns, a_path, depth + 1)
        return hit or EXT

    def _ctx(self, n):
        """Scope from which names inside node `n` are looked up: its class, else its namespace."""
        cid = self.cls_of.get(n["id"])
        return (self.by_id[cid]["qname"] if cid else n.get("ns", "")), n["path"]

    def mro(self, cid, limit=40):
        out, queue = [], [cid]
        while queue and len(out) < limit:
            c = queue.pop(0)
            if c not in out:
                out.append(c)
                queue += self.bases.get(c, [])
        return out

    def method(self, cid, name):
        for i, c in enumerate(self.mro(cid)):
            m = self.meths.get(c, {}).get(name)
            if m:
                return m, i
        return None, 0

    def _ret(self, m):
        if m["kind"] in ("class", "struct"):
            return m
        ns, path = self._ctx(m)
        return self.type_class(m.get("rt", ""), ns, path)

    def _field(self, cid, name):
        for c in self.mro(cid):
            t = self.fields.get(c, {}).get(name)
            if t:
                return self.type_class(t, self.by_id[c]["qname"], self.by_id[c]["path"])
        return None

    def _bare(self, name, caller):
        """Unqualified C++ call: own/base-class method, constructor, then free function. -> (node, kind) or reason."""
        cid = self.cls_of.get(caller["id"])
        if cid:
            m, depth = self.method(cid, name)
            if m:
                return m, "own_class" if depth == 0 else "base_class"
        ns, path = self._ctx(caller)
        fns = self.cpp_fn.get(name, [])
        same = [f for f in fns if f["path"] == path]
        if len(same) == 1:
            return same[0], "same_file"
        c = self.find_class(name, ns, path)
        if c is not None and c["kind"] in ("class", "struct"):
            return c, "ctor"
        vis = self._visible(ns, path)
        inc = self.includes.get(path, ())
        m = [f for f in fns if f.get("ns", "") in vis and f["path"] in inc]
        if len(m) == 1:
            return m[0], "include"
        m = [f for f in fns if f.get("ns", "") in vis]
        if len(m) == 1:
            return m[0], "namespace"
        if len(fns) == 1 and not self.cpp_meth_name.get(name):
            return fns[0], "unique_name"
        if cid and not fns and set(self.mro(cid)) & self.ext_base:
            return None, "inherited_external"
        return None, "ambiguous" if fns or self.cpp_meth_name.get(name) else "not_in_graph"

    def _qualified(self, scope, name, caller):
        ns, path = self._ctx(caller)
        c = self.find_class(scope, ns, path)
        if c is not None:
            m, _ = self.method(c["id"], name)
            if m:
                return m, "qualified"
            inner = self.find_class(scope + "::" + name, ns, path)
            return (inner, "ctor") if inner is not None else (None, "method_missing")
        inner = self.find_class(scope + "::" + name, ns, path)
        if inner is not None:
            return inner, "ctor"
        fns = [f for f in self.cpp_fn.get(name, []) if f.get("ns", "") == scope or f.get("ns", "").endswith("::" + scope)]
        if len(fns) > 1:
            fns = [f for f in fns if f["path"] in self.includes.get(path, ())] or fns
        if len(fns) == 1:
            return fns[0], "qualified"
        if fns:
            near = _nearest(fns, path, key=lambda n: n["path"])
            return (near, "qualified") if near else (None, "ambiguous")
        return None, "external_scope" if scope.split("::")[0] not in self.ns_heads else "not_in_graph"

    def cpp_type(self, chain, caller, depth=0):
        """Class node / EXT / None for a receiver chain evaluated inside function `caller`."""
        if not chain or depth > 4:
            return None
        ns, path = self._ctx(caller)
        cid = self.cls_of.get(caller["id"])
        k, cur = chain[0][0], None
        if k == "this":
            cur = self.by_id.get(cid)
        elif k == "v":
            v = self.vars.get(caller["id"], {}).get(chain[0][1])
            if isinstance(v, str):
                cur = self.type_class(v, ns, path)
            elif v and v[0] == "elem":
                cur = self._elem(v[1], caller)
            elif v:
                cur = self.cpp_type(v[1], caller, depth + 1)
            elif cid:
                cur = self._field(cid, chain[0][1])
        elif k == "t":
            cur = self.type_class(chain[0][1], ns, path)
        elif k == "q":
            scope, _, name = chain[0][1].rpartition("::")
            c = self.find_class(scope, ns, path)
            cur = self._field(c["id"], name) if c is not None else None
        elif k == "c":
            m, _ = self._bare(chain[0][1], caller)
            cur = self._ret(m) if m else None
        elif k == "qc":
            scope, _, name = chain[0][1].rpartition("::")
            m, _ = self._qualified(scope, name, caller)
            cur = self._ret(m) if m else None
        for step in chain[1:]:
            cur = _deref(cur, step[2])
            if cur is None or cur == EXT:
                return cur
            if step[0] == "f":
                cur = self._field(cur["id"], step[1])
            else:
                m, _ = self.method(cur["id"], step[1])
                cur = self._ret(m) if m else None
        return cur

    def _elem(self, chain, caller):
        """Element type of a range-for over a container whose declaration (local, parameter, field) is known."""
        if len(chain) != 1 or chain[0][0] != "v":
            return None
        cid = self.cls_of.get(caller["id"])
        text, ns, path = self.vars.get(caller["id"], {}).get(chain[0][1]), *self._ctx(caller)
        for c in self.mro(cid) if cid and not isinstance(text, str) else ():
            if chain[0][1] in self.fields.get(c, {}):
                text, ns, path = self.fields[c][chain[0][1]], self.by_id[c]["qname"], self.by_id[c]["path"]
                break
        m = CONTAINER.search(text) if isinstance(text, str) else None
        return self.type_class(m.group(1), ns, path) if m else None

    def field_class(self, cid, name):
        t = self._field(cid, name)
        return t if isinstance(t, dict) else None

    def _cpp_call(self, e, caller):
        name = e.get("n") or e["dst"][5:]
        if "r" in e:
            if e["r"] is False:
                return None, "complex_receiver"
            t = _deref(self.cpp_type(e["r"], caller), e.get("a"))
            if t == EXT:
                return None, "external_type"
            if t is not None:
                m, _ = self.method(t["id"], name)
                if m:
                    return m, "this" if e["r"] == [["this"]] else "typed_receiver"
                return None, "inherited_external" if set(self.mro(t["id"])) & self.ext_base else "method_missing"
            cands = self.cpp_meth_name.get(name, [])
            defs = [c for c in cands if not c.get("decl")] or cands
            if len({self.cls_of.get(c["id"], c["id"]) for c in cands}) == 1 and defs:
                return defs[0], "unique_name"
            return None, "untyped_receiver" if cands else "not_in_graph"
        if "q" in e:
            return self._qualified(e["q"], name, caller)
        return self._bare(name, caller)

    # ------------------------------------------------------------ Python
    def _py_call(self, e, caller):
        txt = e["dst"][5:]
        name = txt.rsplit(".", 1)[-1]
        recv = txt.rsplit(".", 1)[0].rsplit(".", 1)[-1] if "." in txt else ""
        if self.model is not None:
            hit = self.model.call(e, caller, self)
            if hit:
                return hit
        if not recv and name in _PY_BUILTINS:
            return None, "py_builtin", "unresolved"
        cands = [n for n in self.py_name.get(name, []) if n["kind"] in ("function", "method", "class")]
        if not cands:
            head = e["r"][0][1] if e.get("r") else None  # math.atan2(): an imported module is never a bound object
            g = self.model.guess(name) if (self.model is not None and head and name not in _PY_COMMON and
                                           head not in self.py_alias.get(caller["path"], ())) else None
            return (g, "unique_name", "guessed") if g else (None, "not_in_graph", "unresolved")
        hit = None
        same_file = [c for c in cands if c["path"] == caller["path"]]
        imp = self.imports_of.get("file:" + caller["path"], set())
        if recv in ("self", "cls") or (not recv and caller.get("owner")):
            own = [c for c in same_file if c.get("owner") and c["owner"] == caller.get("owner")]
            if len(own) == 1:
                return own[0], "own_class", "resolved"
            cid = self.cls_of.get(caller["id"])
            if cid and recv:
                m, _ = self.method(cid, name)
                if m:
                    return m, "base_class", "resolved"
        if recv:
            by_cls = [c for c in cands if c.get("owner") == recv]
            if not by_cls:  # module.function: receiver is the file's stem
                by_cls = [c for c in cands if not c.get("owner")
                          and os.path.splitext(os.path.basename(c["path"]))[0] == recv]
                by_cls = [c for c in by_cls if "file:" + c["path"] in imp] or by_cls
            if len(by_cls) == 1:
                return by_cls[0], "receiver_name", "resolved"
        if not recv and len(same_file) == 1:
            return same_file[0], "same_file", "resolved"
        via = [c for c in cands if "file:" + c["path"] in imp]
        if len(via) == 1:
            return via[0], "import", "resolved"
        if len(cands) == 1 and recv not in ("self", "cls"):
            return cands[0], "unique_name", "inferred"
        return None, "ambiguous" if not recv else "untyped_receiver", "unresolved"

    # ------------------------------------------------------------ calls
    def calls(self):
        self.ns_heads = {n.get("ns", "").split("::")[0] for n in self.nodes if n.get("lang") == "cpp"} | \
            set(self.cpp_cls)
        seen = set()
        for e in self.raw:
            if e["type"] != "calls":
                continue
            caller = self.by_id.get(e["src"])
            if caller is None:
                continue
            if caller["lang"] == "python":
                hit, kind, conf = self._py_call(e, caller)
            else:
                hit, kind = self._cpp_call(e, caller)
                conf = "unresolved" if hit is None else "inferred" if kind == "unique_name" else "resolved"
            out = {"src": e["src"], "dst": hit["id"] if hit else "?" + e["dst"][5:], "type": "calls", "conf": conf,
                   "kind": kind}
            key = (out["src"], out["dst"])
            if key in seen:
                continue
            seen.add(key)
            if "line" in e:
                out["line"] = e["line"]
            self.edges.append(out)
        return self.edges
