"""Tree-sitter symbol extraction for Python and C/C++ (one file in, raw nodes + raw edges + typing facts out)."""
import os
import re

import tree_sitter as ts
import tree_sitter_cpp
import tree_sitter_python

_PARSERS = {"python": ts.Parser(ts.Language(tree_sitter_python.language())),
            "cpp": ts.Parser(ts.Language(tree_sitter_cpp.language()))}
LANG_OF = {".py": "python", ".cpp": "cpp", ".cxx": "cpp", ".cc": "cpp", ".hpp": "cpp", ".h": "cpp", ".c": "cpp"}
CASTS = {"static_cast", "dynamic_cast", "const_cast", "reinterpret_cast", "qobject_cast", "freecad_cast",
         "freecad_dynamic_cast", "dynamic_pointer_cast", "static_pointer_cast", "make_shared", "make_unique"}


def _t(n):
    return n.text.decode("utf-8", "replace").strip() if n is not None else ""


_CMD_MACRO = re.compile(rb"^[ \t]*DEF_(?:STD|3DV)_CMD\w*\(\s*(\w+)\s*\)", re.M)  # Gui/Command.h: class X: Gui::Command
_EXPORT_MACRO = re.compile(rb"\b(class|struct)(\s+)([A-Z]\w*Export|[A-Z][A-Z0-9]*_[A-Z0-9_]+)(?=\s+(?!final\b)[A-Za-z_])")


def _blank_export(m):  # 'class AppExport Document' -> 'class           Document' (same length: lines stay put)
    return m.group(1) + m.group(2) + b" " * len(m.group(3))


def extract(source: bytes, path: str, lang: str):
    """Return (nodes, raw_edges, facts). Raw edge targets are unresolved: ref:Name, call:recv.name, import:text."""
    if lang == "cpp":
        source = _EXPORT_MACRO.sub(_blank_export, source)
    root = _PARSERS[lang].parse(source).root_node
    fid = "file:" + path
    nodes = [{"id": fid, "kind": "file", "name": os.path.basename(path), "path": path, "lang": lang,
              "line": 1, "end": root.end_point[0] + 1}]
    edges = []
    facts = {"using": [], "using_names": {}, "alias": [], "vars": {}, "fields": {}, "assign": {}, "attrs": {}}
    (_py if lang == "python" else _cpp)(root, path, fid, nodes, edges, facts)
    for m in (_CMD_MACRO.finditer(source) if lang == "cpp" and b"DEF_" in source else ()):
        name, line = m.group(1).decode(), source.count(b"\n", 0, m.start()) + 1
        nid = "class:%s:%s" % (path, name)
        nodes.append({"id": nid, "kind": "class", "name": name, "owner": "", "path": path, "lang": "cpp",
                      "line": line, "end": line, "q": name, "macro": 1})
        edges += [{"src": fid, "dst": nid, "type": "contains"},
                  {"src": nid, "dst": "ref:Command", "type": "extends", "full": "Gui::Command"}]
    return nodes, edges, facts


def _add(nodes, edges, kind, nid, name, n, parent, path, lang, owner="", **extra):
    node = {"id": nid, "kind": kind, "name": name, "owner": owner, "path": path, "lang": lang,
            "line": n.start_point[0] + 1, "end": n.end_point[0] + 1}
    node.update({k: v for k, v in extra.items() if v})
    nodes.append(node)
    edges.append({"src": parent, "dst": nid, "type": "contains"})


# ---------------------------------------------------------------- Python
def _py_chain(n, depth=0):
    """a.b().c[0] -> [[v,a],[f,b],[()],[f,c],[[]]]; None when the expression is not a plain chain."""
    if n is None or depth > 6:
        return None
    t = n.type
    if t == "identifier":
        return [["v", _t(n)]]
    if t == "attribute":
        c = _py_chain(n.child_by_field_name("object"), depth + 1)
        return c + [["f", _t(n.child_by_field_name("attribute"))]] if c else None
    if t == "call":
        c = _py_chain(n.child_by_field_name("function"), depth + 1)
        return c + [["()"]] if c else None
    if t == "subscript":
        c = _py_chain(n.child_by_field_name("value"), depth + 1)
        return c + [["[]"]] if c else None
    if t == "parenthesized_expression" and n.named_child_count == 1:
        return _py_chain(n.named_children[0], depth + 1)
    return None


def _py(root, path, fid, nodes, edges, facts):
    def assign(left, chain, scope, cid):
        if left is None:
            return
        if left.type == "identifier":
            facts["assign"].setdefault(scope, {}).setdefault(_t(left), []).append(chain)
        elif left.type == "attribute" and cid and _t(left.child_by_field_name("object")) == "self":
            facts["attrs"].setdefault(cid, {}).setdefault(_t(left.child_by_field_name("attribute")), []).append(chain)

    def calls(body, src, cid):
        stack = [body]
        while stack:
            n = stack.pop()
            t = n.type
            if t == "call":
                fn = n.child_by_field_name("function")
                if fn is not None and fn.type in ("identifier", "attribute"):
                    e = {"src": src, "dst": "call:" + _t(fn), "type": "calls", "line": n.start_point[0] + 1}
                    if fn.type == "attribute":
                        e["n"] = _t(fn.child_by_field_name("attribute"))
                        e["r"] = _py_chain(fn.child_by_field_name("object")) or False
                    edges.append(e)
            elif t == "assignment":
                assign(n.child_by_field_name("left"), _py_chain(n.child_by_field_name("right")), src, cid)
            elif t == "for_statement":
                c = _py_chain(n.child_by_field_name("right"))
                assign(n.child_by_field_name("left"), c + [["[]"]] if c else None, src, cid)
            if t in ("function_definition", "class_definition"):
                continue  # nested defs get their own node
            stack.extend(n.children)

    def walk(n, parent, cls, prefix, cid):
        t = n.type
        if t == "class_definition":
            name = _t(n.child_by_field_name("name"))
            nid = "class:%s:%s" % (path, prefix + name)
            _add(nodes, edges, "class", nid, name, n, parent, path, "python", owner=cls, q=prefix + name)
            sup = n.child_by_field_name("superclasses")
            for b in (sup.children if sup is not None else []):
                if b.type in ("identifier", "attribute"):
                    edges.append({"src": nid, "dst": "ref:" + _t(b).split(".")[-1], "type": "extends",
                                  "full": _t(b)})
            for c in n.child_by_field_name("body").children:
                walk(c, nid, name, prefix + name + ".", nid)
            return
        if t == "function_definition":
            name = _t(n.child_by_field_name("name"))
            kind = "method" if cls and parent.startswith("class:") else "function"
            nid = "%s:%s:%s" % (kind, path, prefix + name)
            _add(nodes, edges, kind, nid, name, n, parent, path, "python", owner=cls if kind == "method" else "",
                 q=prefix + name, cid=cid if kind == "method" else "")
            body = n.child_by_field_name("body")
            calls(body, nid, cid if kind == "method" else "")
            for c in body.children:
                walk(c, nid, "", prefix + name + ".", "")
            return
        if t in ("import_statement", "import_from_statement"):
            edges.append({"src": fid, "dst": "import:" + _t(n), "type": "imports"})
            return
        if parent == fid and t in ("call", "assignment"):
            calls(n, fid, "")
            return
        for c in n.children:
            walk(c, parent, cls, prefix, cid)

    walk(root, fid, "", "", "")


# ---------------------------------------------------------------- C / C++
def _fn_declarator(d):
    while d is not None and d.type != "function_declarator":
        d = d.child_by_field_name("declarator") or next(
            (c for c in d.children if c.type.endswith("declarator")), None)
    return d


def _short(text):
    return text.split("<", 1)[0].strip().split("::")[-1].strip()


def _var_name(d):
    while d is not None and d.type not in ("identifier", "field_identifier"):
        d = d.child_by_field_name("declarator") or next(
            (c for c in d.children if c.type in ("identifier", "field_identifier") or c.type.endswith("declarator")),
            None)
    return _t(d)


def _cast_type(fn):
    """static_cast<T*> / std::make_shared<T> -> 'T'; '' for any other call."""
    while fn is not None and fn.type == "qualified_identifier":  # std::make_shared<T>, Base::freecad_cast<T*>
        fn = fn.child_by_field_name("name")
    if fn is None or fn.type != "template_function" or _t(fn.child_by_field_name("name")) not in CASTS:
        return ""
    args = fn.child_by_field_name("arguments")
    td = next((c for c in args.named_children if c.type == "type_descriptor"), None) if args is not None else None
    return _t(td.child_by_field_name("type")) if td is not None else ""


def _arrow(n):
    return int(_t(n.child_by_field_name("operator")) == "->")


def _cpp_chain(n, depth=0):
    """Receiver expression -> steps: [v,x] [this] [q,A::B] [t,Type] [c,f] [qc,A::f] then [m,call] / [f,field]."""
    if n is None or depth > 5:
        return None
    t = n.type
    if t == "identifier":
        return [["v", _t(n)]]
    if t == "this":
        return [["this"]]
    if t == "qualified_identifier":
        return [["q", _t(n).split("<", 1)[0]]]
    if t in ("parenthesized_expression", "pointer_expression"):
        inner = n.child_by_field_name("argument") or (n.named_children[0] if n.named_child_count == 1 else None)
        return _cpp_chain(inner, depth + 1)
    if t == "field_expression":
        c = _cpp_chain(n.child_by_field_name("argument"), depth + 1)
        return c + [["f", _short(_t(n.child_by_field_name("field"))), _arrow(n)]] if c else None
    if t == "new_expression":
        return [["t", _t(n.child_by_field_name("type"))]]
    if t == "call_expression":
        fn = n.child_by_field_name("function")
        if fn is None:
            return None
        ct = _cast_type(fn)
        if ct:
            return [["t", ct]]
        if fn.type == "identifier":
            return [["c", _t(fn)]]
        if fn.type in ("qualified_identifier", "template_function"):
            txt = _t(fn).split("<", 1)[0]
            return [["qc", txt]] if "::" in txt else [["c", txt]]
        if fn.type == "field_expression":
            c = _cpp_chain(fn.child_by_field_name("argument"), depth + 1)
            return c + [["m", _short(_t(fn.child_by_field_name("field"))), _arrow(fn)]] if c else None
    return None


def _cpp(root, path, fid, nodes, edges, facts):
    def locals_(fd, body, nid):
        """Parameter and local variable types of one function: name -> type text, or ['=', chain] for auto."""
        out = {}
        stack = [fd.child_by_field_name("parameters"), body]
        while stack:
            n = stack.pop()
            if n is None:
                continue
            if n.type in ("declaration", "parameter_declaration", "optional_parameter_declaration",
                          "for_range_loop"):
                ty = n.child_by_field_name("type")
                tt = _t(ty)
                for i, d in enumerate(n.children):
                    if n.field_name_for_child(i) != "declarator":
                        continue
                    name = _var_name(d)
                    if not name:
                        continue
                    val = tt
                    if ty is not None and ty.type == "placeholder_type_specifier":
                        if n.type == "for_range_loop":  # element of a container declared in this function/class
                            ch = _cpp_chain(n.child_by_field_name("right"))
                            val = ["elem", ch] if ch else None
                        else:
                            ch = _cpp_chain(d.child_by_field_name("value") or n.child_by_field_name("value"))
                            val = ["=", ch] if ch else None
                    out[name] = val if out.get(name, val) == val else None  # two different types: unknown
            stack.extend(n.children)
        old = facts["vars"].get(nid, {})  # overloads share a node: keep only the names they agree on
        vs = {k: v for k, v in out.items() if v and old.get(k, v) == v}
        if vs or old:
            facts["vars"][nid] = dict({k: v for k, v in old.items() if out.get(k, v) == v}, **vs)

    def calls(body, src):
        stack = [body]
        while stack:
            n = stack.pop()
            if n.type == "call_expression":
                fn = n.child_by_field_name("function")
                if fn is not None and fn.type == "field_expression":  # x.f(), a->b().f()
                    name = _short(_t(fn.child_by_field_name("field")))
                    recv = re.sub(r"\s+", "", _t(fn.child_by_field_name("argument"))).replace("->", ".")
                    recv = recv.replace("::", ".")
                    edges.append({"src": src, "dst": "call:%s.%s" % (recv if len(recv) < 90 else "…" + recv[-60:], name),
                                  "type": "calls", "line": n.start_point[0] + 1, "n": name, "a": _arrow(fn),
                                  "r": _cpp_chain(fn.child_by_field_name("argument")) or False})
                elif fn is not None:
                    raw = _t(fn).split("<", 1)[0]
                    txt = raw.replace("::", ".")
                    if len(txt) < 120 and "(" not in txt and raw.rsplit("::", 1)[-1].strip() not in CASTS:
                        e = {"src": src, "dst": "call:" + txt, "type": "calls", "line": n.start_point[0] + 1}
                        if "::" in raw and fn.type in ("qualified_identifier", "template_function"):
                            e["q"], e["n"] = [x.strip() for x in raw.rsplit("::", 1)]
                        edges.append(e)
            stack.extend(n.children)

    def walk(n, parent, cls, ns, cid):
        t = n.type
        if t == "preproc_include":
            inc = _t(n.child_by_field_name("path"))
            edges.append({"src": fid, "dst": "import:" + inc.strip('<>"'), "type": "includes"})
            return
        if t == "using_declaration":
            txt = _t(n)[5:].strip(" ;")
            if txt.startswith("namespace"):
                facts["using"].append(txt[9:].strip())
            elif "::" in txt:
                facts["using_names"][txt.rsplit("::", 1)[1]] = txt
            return
        if t in ("alias_declaration", "type_definition"):
            name = _t(n.child_by_field_name("name") or n.child_by_field_name("declarator"))
            if re.match(r"\w+$", name):
                facts["alias"].append((ns, name, _t(n.child_by_field_name("type"))))
            return
        if t == "namespace_definition":
            name = _t(n.child_by_field_name("name"))
            body = n.child_by_field_name("body")
            for c in (body.children if body is not None else []):
                walk(c, parent, cls, (ns + "::" + name if ns else name) if name else ns, cid)
            return
        if t in ("class_specifier", "struct_specifier") and n.child_by_field_name("body") is not None:
            name = _short(_t(n.child_by_field_name("name")) or "(anonymous)")
            kind = "class" if t == "class_specifier" else "struct"
            q = ns + "::" + name if ns else name
            nid = "%s:%s:%s" % (kind, path, q)
            _add(nodes, edges, kind, nid, name, n, parent, path, "cpp", owner=cls, ns=ns, q=q)
            for c in n.children:
                if c.type == "base_class_clause":
                    for b in c.children:
                        if b.type in ("type_identifier", "qualified_identifier", "template_type"):
                            edges.append({"src": nid, "dst": "ref:" + _short(_t(b)), "type": "extends",
                                          "full": _t(b).split("<", 1)[0]})
            for c in n.child_by_field_name("body").children:
                walk(c, nid, name, q, nid)
            return
        if t in ("field_declaration", "declaration") and cid:
            fd = _fn_declarator(n.child_by_field_name("declarator"))
            if fd is not None:
                name = _short(_t(fd.child_by_field_name("declarator")))
                if name and not name.isupper():  # PROPERTY_HEADER(...) style macros parse as declarations
                    _add(nodes, edges, "method", "method:%s:%s.%s" % (path, ns, name), name, n, parent,
                         path, "cpp", owner=cls, ns=ns, q=ns + "::" + name, cid=cid, decl=1,
                         rt=_t(n.child_by_field_name("type")))
                return
            tt = _t(n.child_by_field_name("type"))
            for i, d in enumerate(n.children):
                if tt and n.field_name_for_child(i) == "declarator" and _var_name(d):
                    facts["fields"].setdefault(cid, {})[_var_name(d)] = tt
        if t == "function_definition":
            fd = _fn_declarator(n.child_by_field_name("declarator"))
            if fd is None:
                return
            parts = [p.strip() for p in _t(fd.child_by_field_name("declarator")).split("<", 1)[0].split("::")
                     if p.strip()]
            if not parts:
                return
            name, rt = parts[-1], _t(n.child_by_field_name("type"))
            if cid:  # defined inside the class body
                nid = "method:%s:%s.%s" % (path, ns, name)
                _add(nodes, edges, "method", nid, name, n, parent, path, "cpp", owner=cls, ns=ns,
                     q=ns + "::" + name, cid=cid, rt=rt)
            elif len(parts) > 1:  # out-of-line Class::method: tie it to the class declared elsewhere
                scope = "::".join(parts[:-1])
                full = ns + "::" + scope if ns else scope
                nid = "method:%s:%s.%s" % (path, full, name)
                _add(nodes, edges, "method", nid, name, n, parent, path, "cpp", owner=parts[-2], ns=ns,
                     q=full + "::" + name, scope=scope, rt=rt)
                edges.append({"src": nid, "dst": "ref:" + parts[-2], "type": "member_of", "full": scope})
            else:
                q = ns + "::" + name if ns else name
                nid = "function:%s:%s" % (path, q)
                _add(nodes, edges, "function", nid, name, n, parent, path, "cpp", ns=ns, q=q, rt=rt)
            # a macro line before the function (PY_CATCH ... }) is parsed into it: start at the declarator instead
            nodes[-1]["line"] = max(nodes[-1]["line"], fd.start_point[0])
            body = n.child_by_field_name("body")
            if body is not None:
                locals_(fd, body, nid)
                calls(body, nid)
            return
        for c in n.children:
            walk(c, parent, cls, ns, cid)

    walk(root, fid, "", "", "")
