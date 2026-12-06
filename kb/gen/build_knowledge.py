#!/usr/bin/env python3
"""Build kb/knowledge.sqlite from FreeCAD 1.1.4 source, installed add-ons and the fcad tool code.

Static parse only (no FreeCAD process). Deterministic: sorted inputs, no timestamps in the DB.
Needs Python >= 3.10 to parse FreeCAD's match statements; use FreeCAD's bundled interpreter:
  ~/workarea/ai-cad/apps/FreeCAD-dev.app/Contents/Resources/bin/python -I build_knowledge.py [--out PATH]
"""
import ast
import bisect
import hashlib
import json
import os
import re
import sqlite3
import sys
import time
import xml.parsers.expat
from collections import defaultdict

HOME = os.path.expanduser("~")
ROOT = os.path.join(HOME, "workarea/ai-cad")
FC = os.path.join(ROOT, "cpp/FreeCAD")
SRC = os.path.join(FC, "src")
ADDONS = os.path.join(HOME, "Library/Application Support/FreeCAD/v1-1/Mod")
BRIDGE = os.path.join(ROOT, "aibridge/AIBridge")
PKG = os.path.join(BRIDGE, "aibridge")
KB = os.path.join(ROOT, "aibridge/kb")
OUT = os.path.join(KB, "knowledge.sqlite")
SCHEMA_VERSION = "1"

SKIP_SRC_DIRS = {"3rdParty", "Doc", "Sandbox", "TemplatePyMod"}
TEST_DIRS = {"test", "tests", "Test", "Tests", "TestFiles", "unittests", "femtest", "CAMTests", "TestData", "testfiles"}
API_WBS = {"BIM": "Arch", "Draft": "Draft", "Part": "Part", "PartDesign": "PartDesign", "TechDraw": "TechDraw",
           "Fem": "Fem", "CAM": "CAM", "Assembly": "Assembly"}
API_GUI_DIRS = {"Gui", "draftguitools", "drafttaskpanels", "draftviewproviders", "bimcommands", "femguiobjects",
                "femtaskpanels", "femviewprovider", "femcommands", "Resources", "CommandsGui"}
PY_PREFIX = {"BIM": "Arch"}
# roots that count as "FreeCAD API" when a command or tool calls them
API_ROOTS = {"Arch", "Draft", "Part", "PartDesign", "Sketcher", "TechDraw", "ObjectsFem", "Fem", "Path", "CAM",
             "Mesh", "MeshPart", "Import", "Spreadsheet", "Assembly", "BOPTools", "Points", "OpenSCAD", "BimProject",
             "ArchWall", "ArchStructure", "ArchWindow", "Surface", "Measure", "Materials", "TechDrawGui",
             "importIFC", "exportIFC", "ifc_tools", "draftmake", "draftfunctions", "BasicShapes", "CompoundTools",
             "FreeCAD", "App", "FreeCADGui", "Gui", "DraftVecUtils", "DraftGeomUtils", "ArchCommands", "ArchSketchObject",
             "femmesh", "femtools", "Robot", "ReverseEngineering", "MeshFlatteningCommand", "JointObject", "UtilsAssembly"}
GENERIC_ARGS = {"prop", "props", "property", "properties", "values", "settings", "attrs", "fields"}
GENERIC_TYPES = {"Part::Feature", "Part::FeaturePython", "App::FeaturePython", "App::DocumentObjectGroup",
                 "App::DocumentObjectGroupPython", "Part::Part2DObjectPython", "Part::Part2DObject", "Mesh::Feature",
                 "App::GeometryPython", "App::DocumentObject", "Part::Compound", "App::Part", "Mesh::FeaturePython",
                 "App::LinkGroup"}
GENERIC_PROPS = {"Label", "Label2", "Placement", "Visibility", "Shape", "Proxy", "ExpressionEngine", "Content",
                 "Group", "ViewObject", "Document", "Name", "TypeId", "Base"}
VIEW_RECEIVERS = {"vobj", "vp", "viewobject", "vo", "viewObject", "vobject", "view_obj", "vobj_", "viewprovider"}


# ------------------------------------------------------------------ small helpers
def rel(path):
    if path.startswith(SRC):
        return "src" + path[len(SRC):]
    if path.startswith(ADDONS):
        return "addon" + path[len(ADDONS):]
    if path.startswith(BRIDGE):
        return path[len(BRIDGE) + 1:]
    if path.startswith(KB):
        return "kb" + path[len(KB):]
    return path


def walk_files(top, exts, skip=()):
    out = []
    for d, dirs, files in os.walk(top):
        dirs[:] = sorted(x for x in dirs if x not in skip and not x.startswith(".") and x != "__pycache__")
        for f in sorted(files):
            if os.path.splitext(f)[1] in exts:
                out.append(os.path.join(d, f))
    return sorted(out)


def is_test_path(path):
    parts = path.split(os.sep)
    if any(p in TEST_DIRS for p in parts):
        return True
    f = parts[-1]
    return f.startswith(("Test", "test_")) and f.endswith(".py")


def origin_of(path):
    """(origin, workbench) for a file."""
    if path.startswith(ADDONS):
        return "addon", path[len(ADDONS) + 1:].split(os.sep)[0]
    r = path[len(SRC) + 1:].split(os.sep)
    if r[0] == "Mod" and len(r) > 1:
        return "core", r[1]
    return "core", {"Gui": "Std", "App": "App", "Base": "Base"}.get(r[0], r[0])


def read(path):
    with open(path, "rb") as f:
        b = f.read()
    return b.decode("utf-8", "replace")


class Lines:
    def __init__(self, text):
        self.nl = [i for i, c in enumerate(text) if c == "\n"]

    def line(self, pos):
        return bisect.bisect_left(self.nl, pos) + 1


def camel_words(s):
    s = re.sub(r"[_\-.:]+", " ", s or "")
    s = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", s)
    s = re.sub(r"([A-Z]+)([A-Z][a-z])", r"\1 \2", s)
    return s.lower().strip()


def clip(s, n=600):
    s = (s or "").strip()
    return s if len(s) <= n else s[:n - 3] + "..."


# ------------------------------------------------------------------ C++ helpers
_CPP_TOK = re.compile(r'//[^\n]*|/\*.*?\*/|"(?:\\.|[^"\\\n])*"|\'(?:\\.|[^\'\\\n])*\'', re.S)
_CSTR = re.compile(r'"((?:\\.|[^"\\\n])*)"')


def strip_cpp_comments(text):
    def sub(m):
        s = m.group(0)
        if s.startswith("/"):
            return re.sub(r"[^\n]", " ", s)
        return s
    return _CPP_TOK.sub(sub, text)


def match_close(text, i, o="(", c=")"):
    """text[i] == o; return index of matching c (strings skipped)."""
    depth = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if ch == '"' or ch == "'":
            q = ch
            i += 1
            while i < n and text[i] != q:
                if text[i] == "\\":
                    i += 1
                i += 1
        elif ch == o:
            depth += 1
        elif ch == c:
            depth -= 1
            if depth == 0:
                return i
        i += 1
    return -1


def split_args(s):
    out, depth, cur, i, n = [], 0, [], 0, len(s)
    while i < n:
        ch = s[i]
        if ch in "\"'":
            q = ch
            j = i + 1
            while j < n and s[j] != q:
                if s[j] == "\\":
                    j += 1
                j += 1
            cur.append(s[i:j + 1])
            i = j + 1
            continue
        if ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth -= 1
        if ch == "," and depth == 0:
            out.append("".join(cur).strip())
            cur = []
        else:
            cur.append(ch)
        i += 1
    if "".join(cur).strip():
        out.append("".join(cur).strip())
    return out


def cstr(s):
    """Concatenated C string literals in s, unescaped; None if none."""
    parts = _CSTR.findall(s or "")
    if not parts:
        return None
    t = "".join(parts)
    return t.replace('\\"', '"').replace("\\n", "\n").replace("\\t", "\t").replace("\\\\", "\\")


def macro_calls(text, names):
    """Yield (name, start, argstring) for NAME( ... ) calls."""
    rx = re.compile(r"\b(%s)\s*\(" % "|".join(names))
    for m in rx.finditer(text):
        o = m.end() - 1
        c = match_close(text, o)
        if c < 0:
            continue
        yield m.group(1), m.start(), text[o + 1:c]


# ------------------------------------------------------------------ Python helpers
TR_FUNCS = {"QT_TRANSLATE_NOOP", "translate", "QT_TR_NOOP", "QT_TRANSLATE_NOOP3", "tr", "_tr", "QT_TRANSLATE_NOOP_UTF8",
            "_", "Qt.QT_TRANSLATE_NOOP"}


def call_name(node):
    f = node.func if isinstance(node, ast.Call) else node
    parts = []
    while isinstance(f, ast.Attribute):
        parts.append(f.attr)
        f = f.value
    if isinstance(f, ast.Name):
        parts.append(f.id)
    elif isinstance(f, ast.Call):
        parts.append(call_name(f) + "()")
    else:
        return ""
    return ".".join(reversed(parts))


def sval(node, env=None):
    """Static string value of an expression, or None."""
    if node is None:
        return None
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.Call):
        n = call_name(node).split(".")[-1]
        if n in TR_FUNCS or n == "QT_TRANSLATE_NOOP":
            for a in reversed(node.args):
                v = sval(a, env)
                if v is not None:
                    return v
        return None
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        a, b = sval(node.left, env), sval(node.right, env)
        if a is not None and b is not None:
            return a + b
        return None
    if isinstance(node, ast.Name) and env is not None:
        return env.get(node.id)
    if isinstance(node, ast.JoinedStr):
        return "".join(v.value if isinstance(v, ast.Constant) else "{}" for v in node.values)
    return None


def lit(node):
    try:
        return ast.literal_eval(node)
    except Exception:
        try:
            return ast.unparse(node)
        except Exception:
            return None


def unparse(node, n=200):
    try:
        return clip(ast.unparse(node), n)
    except Exception:
        return None


def parse_py(path, gaps):
    try:
        src = read(path)
        if len(src) > 1500000:
            gaps["py_too_large"].append(rel(path))
            return None
        return ast.parse(src, filename=path)
    except SyntaxError as e:
        gaps["py_syntax_error"].append("%s:%s" % (rel(path), e.lineno))
        return None
    except Exception as e:  # noqa
        gaps["py_read_error"].append("%s (%s)" % (rel(path), type(e).__name__))
        return None


def docstr(node):
    try:
        d = ast.get_docstring(node)
    except Exception:
        d = None
    return clip(d, 800) if d else None


# ------------------------------------------------------------------ data holders
class DB:
    def __init__(self):
        self.commands = {}        # name -> dict
        self.types = {}           # id -> dict
        self.props = {}           # (type_id, name) -> dict (own only)
        self.api = {}             # id -> dict
        self.options = []         # task options
        self.refs = []            # (entity, entity_id, role, path, line)
        self.tools = {}
        self.coverage = []
        self.ops = []
        self.gaps = defaultdict(list)
        self.counts = defaultdict(int)


D = DB()


def add_ref(entity, eid, role, path, line):
    D.refs.append((entity, eid, role, path, line or 0))


# ================================================================== 1. Python sources (commands, types, api)
class PyFile:
    def __init__(self, path, tree):
        self.path = path
        self.rel = rel(path)
        self.tree = tree
        self.origin, self.wb = origin_of(path)


PYFILES = []
CLASS_INDEX = defaultdict(list)   # class name -> [ClassInfo]
PROVIDERS = defaultdict(list)     # module-level function name -> [FuncInfo] (adds properties)


class ClassInfo:
    def __init__(self, pf, node):
        self.pf, self.node, self.name = pf, node, node.name
        self.bases = [call_name(b) .split(".")[-1] for b in node.bases if call_name(b)]
        self.props = []          # own prop dicts
        self.ptype = None
        self.provider_calls = []
        self.methods = {n.name: n for n in node.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
        self.is_view = "ViewProvider" in node.name or node.name.startswith(("_VP", "VP"))
        self.is_command = "GetResources" in self.methods
        self.type_id = None


class PropCollector(ast.NodeVisitor):
    """Walk a function in source order: string env for _tip-style docs, addProperty/_PropHelper, enum/default assigns."""

    def __init__(self, pf, sink, gaps_key):
        self.pf, self.sink, self.env, self.gk = pf, sink, {}, gaps_key
        self.by_name = {}
        self.provider_calls = []

    def visit_Assign(self, node):
        self.generic_visit(node)
        v = sval(node.value, self.env)
        for t in node.targets:
            if isinstance(t, ast.Name):
                if v is not None:
                    self.env[t.id] = v
                else:
                    self.env.pop(t.id, None)
            elif isinstance(t, ast.Attribute) and t.attr in self.by_name:
                p = self.by_name[t.attr]
                val = lit(node.value)
                if p["type"].endswith("Enumeration") and isinstance(val, (list, tuple)) and p.get("enum") is None:
                    p["enum"] = [str(x) for x in val]
                elif p.get("default") is None and not isinstance(node.value, (ast.Call,)):
                    p["default"] = val if isinstance(val, (int, float, str, bool)) else unparse(node.value, 120)

    def visit_Call(self, node):
        self.generic_visit(node)
        fn = call_name(node)
        last = fn.split(".")[-1]
        if last == "addProperty" and isinstance(node.func, ast.Attribute):
            recv = call_name(node.func.value) if isinstance(node.func.value, (ast.Name, ast.Attribute)) else ""
            root = recv.split(".")[0]
            if root in VIEW_RECEIVERS or "ViewObject" in recv:
                D.counts["py_view_props_skipped"] += 1
                return
            args = list(node.args)
            kw = {k.arg: k.value for k in node.keywords if k.arg}
            g = lambda i, k: args[i] if len(args) > i else kw.get(k)
            ptype, name = sval(g(0, "type"), self.env), sval(g(1, "name"), self.env)
            if not ptype or not name:
                D.gaps["py_addProperty_nonliteral"].append("%s:%d" % (self.pf.rel, node.lineno))
                return
            p = {"name": name, "type": ptype, "group": sval(g(2, "group"), self.env),
                 "doc": sval(g(3, "doc"), self.env), "default": None, "enum": None,
                 "path": self.pf.rel, "line": node.lineno}
            self.by_name[name] = p
            self.sink.append(p)
        elif last == "_PropHelper":
            kw = {k.arg: k.value for k in node.keywords if k.arg}
            ptype, name = sval(kw.get("type"), self.env), sval(kw.get("name"), self.env)
            if not ptype or not name:
                D.gaps["py_PropHelper_nonliteral"].append("%s:%d" % (self.pf.rel, node.lineno))
                return
            val = lit(kw["value"]) if "value" in kw else None
            p = {"name": name, "type": ptype, "group": sval(kw.get("group"), self.env), "doc": sval(kw.get("doc"), self.env),
                 "default": None, "enum": None, "path": self.pf.rel, "line": node.lineno}
            if ptype.endswith("Enumeration") and isinstance(val, (list, tuple)):
                p["enum"] = [str(x) for x in val]
                p["default"] = str(val[0]) if val else None
            elif val is not None:
                p["default"] = val if isinstance(val, (int, float, str, bool)) else clip(str(val), 120)
            self.by_name[name] = p
            self.sink.append(p)
        else:
            # obj.X = [...] enums set through setattr-less helpers are rare; record provider calls
            if node.args and last and not last.startswith("__"):
                self.provider_calls.append((fn, node.lineno))

    def visit_FunctionDef(self, node):
        saved = dict(self.env)
        self.generic_visit(node)
        self.env = saved

    visit_AsyncFunctionDef = visit_FunctionDef


def top_level(body):
    """Module-level statements, descending into if/try/with/for blocks (not into defs or classes)."""
    for n in body:
        if isinstance(n, (ast.If, ast.For, ast.While, ast.With, ast.Try)) or type(n).__name__ == "TryStar":
            for f in ("body", "orelse", "finalbody"):
                yield from top_level(getattr(n, f, []) or [])
            for h in getattr(n, "handlers", []) or []:
                yield from top_level(h.body)
        else:
            yield n


def scan_python(paths):
    for path in paths:
        if path.endswith(("_rc.py", "rc.py")) and os.path.getsize(path) > 200000:
            continue
        tree = parse_py(path, D.gaps)
        if tree is None:
            continue
        pf = PyFile(path, tree)
        PYFILES.append(pf)
        for node in top_level(tree.body):
            if isinstance(node, ast.ClassDef):
                ci = ClassInfo(pf, node)
                CLASS_INDEX[ci.name].append(ci)
                if ci.is_view:
                    continue
                for m in ci.methods.values():
                    pc = PropCollector(pf, ci.props, "class")
                    pc.visit(m)
                    ci.provider_calls.extend(pc.provider_calls)
                # proxy Type
                for st in node.body:
                    if isinstance(st, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "Type" for t in st.targets):
                        ci.ptype = sval(st.value)
                for n in ast.walk(node):
                    if ci.ptype:
                        break
                    if isinstance(n, ast.Assign):
                        for t in n.targets:
                            if isinstance(t, ast.Attribute) and t.attr == "Type" and call_name(t.value) == "self":
                                v = sval(n.value)
                                if v:
                                    ci.ptype = v
                init = ci.methods.get("__init__")
                if not ci.ptype and init is not None:
                    for n in ast.walk(init):
                        if isinstance(n, ast.Call) and call_name(n).endswith("__init__"):
                            for a in n.args:
                                v = sval(a)
                                if v and re.match(r"^[A-Za-z][\w:]*$", v):
                                    ci.ptype = v
                                    break
                        if ci.ptype:
                            break
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                sink = []
                pc = PropCollector(pf, sink, "func")
                pc.visit(node)
                if sink:
                    PROVIDERS[node.name].append((pf, node, sink))


def resolve_class(name, near_pf):
    cands = CLASS_INDEX.get(name) or []
    if not cands:
        return None
    for c in cands:
        if c.pf is near_pf:
            return c
    same = [c for c in cands if c.pf.wb == near_pf.wb]
    return (same or cands)[0]


def ancestors(ci, seen=None):
    seen = seen or set()
    out = []
    for b in ci.bases:
        bc = resolve_class(b, ci.pf)
        if bc is None or id(bc) in seen or bc is ci:
            continue
        seen.add(id(bc))
        out.append(bc)
        out.extend(ancestors(bc, seen))
    return out


def provider_props(ci):
    """Properties a class gets from module-level helper functions it calls (e.g. ArchIFC.setProperties)."""
    out = []
    for fn, line in ci.provider_calls:
        name = fn.split(".")[-1]
        cands = PROVIDERS.get(name)
        if not cands:
            continue
        mod = fn.split(".")[0] if "." in fn else None
        pick = None
        for pf, node, sink in cands:
            base = os.path.splitext(os.path.basename(pf.path))[0]
            if mod and base == mod:
                pick = (pf, node, sink)
                break
            if not mod and pf is ci.pf:
                pick = (pf, node, sink)
                break
        if pick is None and mod is None:
            continue
        if pick is None:
            continue
        out.append((pick[0].rel + ":" + pick[1].name, pick[2]))
    return out


def py_type_id(ci):
    pref = PY_PREFIX.get(ci.pf.wb, ci.pf.wb)
    t = ci.ptype
    if t and "::" in t:
        return t
    return "%s::%s" % (pref, t or ci.name.lstrip("_"))


def build_python_types():
    all_classes = [c for lst in CLASS_INDEX.values() for c in lst]
    all_classes.sort(key=lambda c: (c.pf.rel, c.node.lineno))
    based = set()
    for c in all_classes:
        for a in ancestors(c):
            based.add(id(a))
    for c in all_classes:
        if c.is_view or c.is_command:
            continue
        own = list(c.props)
        for via, sink in provider_props(c):
            for p in sink:
                q = dict(p)
                q["via"] = via
                own.append(q)
        anc = ancestors(c)
        inh = []
        for a in anc:
            inh.extend(a.props)
            for via, sink in provider_props(a):
                inh.extend(sink)
        if not own and not (c.ptype and inh):
            continue
        tid = py_type_id(c)
        if tid in D.types:
            tid2 = "%s#%s" % (tid, c.name)
            D.gaps["py_type_id_collision"].append("%s (%s vs %s)" % (tid, D.types[tid]["src_path"], c.pf.rel))
            tid = tid2
        c.type_id = tid
        parent = None
        for a in anc:
            if a.props:
                parent = a
                break
        D.types[tid] = {
            "id": tid, "kind": "python", "name": tid.split("::")[-1], "workbench": c.pf.wb, "origin": c.pf.origin,
            "base_typeid": None, "parent_id": None, "_parent_ci": parent, "proxy_class": "%s.%s" % (
                os.path.splitext(os.path.basename(c.pf.path))[0], c.name),
            "proxy_type": c.ptype, "is_base": 1 if id(c) in based else 0, "describe": docstr(c.node),
            "src_path": c.pf.rel, "src_line": c.node.lineno, "_own": own, "_inh_ci": anc}
        add_ref("object_type", tid, "class", c.pf.rel, c.node.lineno)
    for t in D.types.values():
        if t["kind"] == "python" and t.get("_parent_ci") is not None:
            t["parent_id"] = t["_parent_ci"].type_id


# ------------------------------------------------------------------ Python commands
def extract_api_mentions(nodes):
    """(api_calls, addobject_types, run_commands) from AST nodes, in source order."""
    calls, types, runs = [], [], []
    rx_api = re.compile(r"\b(%s)\.([A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*)\s*\(" % "|".join(sorted(API_ROOTS)))
    rx_add = re.compile(r"addObject\(\s*['\"]([\w:]+)['\"]")
    rx_bare = re.compile(r"^\s*(?:\w+\s*=\s*)?(%s)\.([A-Za-z_]\w*)\s*\(?\s*$" % "|".join(sorted(API_ROOTS)))
    for top in nodes:
        for n in ast.walk(top):
            if isinstance(n, ast.Call):
                fn = call_name(n)
                root = fn.split(".")[0]
                last = fn.split(".")[-1]
                if last == "addObject" and n.args:
                    v = sval(n.args[0])
                    if v and "::" in v:
                        types.append((v, n.lineno))
                elif last in ("runCommand", "runCommandByName") and n.args:
                    v = sval(n.args[0])
                    if v:
                        runs.append((v, n.lineno))
                elif root in API_ROOTS and fn not in ("FreeCAD.Console.PrintMessage",):
                    calls.append((fn, n.lineno))
            elif isinstance(n, ast.Constant) and isinstance(n.value, str) and rx_bare.match(n.value):
                m = rx_bare.match(n.value)
                calls.append((m.group(1) + "." + m.group(2), getattr(n, "lineno", 0)))
            elif isinstance(n, ast.Constant) and isinstance(n.value, str) and "(" in n.value:
                for m in rx_api.finditer(n.value):
                    calls.append((m.group(1) + "." + m.group(2), getattr(n, "lineno", 0)))
                for m in rx_add.finditer(n.value):
                    types.append((m.group(1), getattr(n, "lineno", 0)))
    return calls, types, runs


NOISE_CALL = re.compile(r"(Console|ParamGet|Qt\.|translate|getMainWindow|Selection|ActiveDocument\.(open|commit|abort)"
                        r"Transaction|ActiveDocument\.recompute|addModule|doCommand|Units\.|Vector|Placement|Rotation|"
                        r"getDocument|activeDocument\(\)\.recompute|Control\.|getMatrix|isDerivedFrom|activeView|"
                        r"ActiveDocument\.getObject|draftToolBar|Snapper|updateGui|SendMsgToActiveView|loadUi|"
                        r"PySideUic|addCommand|runCommand|Gui\.|FreeCADGui\.|Base\.|getUserMacroDir|getResourceDir|"
                        r"listDocuments|setActiveDocument|newDocument|Version|getUserAppDataDir|getHomePath)")


WB_FACADE = {"BIM": ("Arch",), "Draft": ("Draft",), "Fem": ("ObjectsFem", "Fem"), "Part": ("Part", "BOPTools"),
             "PartDesign": ("PartDesign",), "TechDraw": ("TechDraw",), "CAM": ("Path", "CAM"),
             "Assembly": ("Assembly", "JointObject", "UtilsAssembly")}


def pick_main(calls, types, wb=None, proxies=()):
    good = [c for c, _ in calls if not NOISE_CALL.search(c)]
    makes = [c for c in good if re.search(r"\.(make|Make|create|add_|new)\w*$", c) or ".make" in c]
    own = [c for c in makes if c.split(".")[0] in WB_FACADE.get(wb, ())]
    if own:
        return own[0]
    if proxies:
        return "%s(obj)" % proxies[0][1]
    if makes:
        return makes[0]
    if types:
        return "addObject('%s')" % types[0][0]
    return good[0] if good else None


def class_attr(chain, name):
    """String value of a class attribute or self.<name> = '...' in __init__ along a class chain."""
    for c in chain:
        for st in c.node.body:
            if isinstance(st, ast.Assign) and any(isinstance(t, ast.Name) and t.id == name for t in st.targets):
                v = sval(st.value)
                if v is not None:
                    return v
        init = c.methods.get("__init__")
        if init is not None:
            for n in ast.walk(init):
                if isinstance(n, ast.Assign) and any(isinstance(t, ast.Attribute) and t.attr == name and
                                                     call_name(t.value) == "self" for t in n.targets):
                    v = sval(n.value)
                    if v is not None:
                        return v
    return None


def scan_python_commands():
    for pf in PYFILES:
        if is_test_path(pf.path):
            continue
        for n in ast.walk(pf.tree):
            if not (isinstance(n, ast.Call) and call_name(n).split(".")[-1] == "addCommand"):
                continue
            if len(n.args) < 2:
                continue
            name = sval(n.args[0])
            if not name:
                D.gaps["py_addCommand_nonliteral_name"].append("%s:%d" % (pf.rel, n.lineno))
                continue
            cls = None
            if len(n.args) > 1:
                a = n.args[1]
                if isinstance(a, ast.Call):
                    cls = call_name(a).split(".")[-1]
                elif isinstance(a, ast.Name):
                    # instance stored in a variable: find "x = Class()" in the module
                    for m in ast.walk(pf.tree):
                        if isinstance(m, ast.Assign) and isinstance(m.value, ast.Call) and any(
                                isinstance(t, ast.Name) and t.id == a.id for t in m.targets):
                            cls = call_name(m.value).split(".")[-1]
            ci = resolve_class(cls, pf) if cls else None
            res = {}
            if ci is not None:
                chain = [ci] + ancestors(ci)
                for c in chain:
                    gr = c.methods.get("GetResources")
                    if gr is None:
                        continue
                    for r in ast.walk(gr):
                        if isinstance(r, ast.Dict):
                            for k, v in zip(r.keys, r.values):
                                ks = sval(k) if k is not None else None
                                if ks and ks not in res:
                                    s = sval(v)
                                    if s is None and isinstance(v, ast.Attribute) and call_name(v.value) == "self":
                                        s = class_attr(chain, v.attr)
                                    res[ks] = s if s is not None else ("<%s>" % unparse(v, 80))
                    break
            calls, types, runs, method, proxies = [], [], [], None, []
            if ci is not None:
                order = ["Activated"] + sorted(m for m in ci.methods if m != "Activated")
                for mname in order:
                    m = ci.methods.get(mname)
                    if m is None:
                        continue
                    c1, t1, r1 = extract_api_mentions([m])
                    for x in ast.walk(m):
                        if isinstance(x, ast.Call):
                            last = call_name(x).split(".")[-1]
                            tc = resolve_type_class(last, ci.pf) if last[:1].isupper() or last[:1] == "_" else None
                            if tc is not None and x.args:
                                proxies.append((tc.type_id, last))
                    if (c1 or t1) and method is None:
                        method = mname
                    calls += c1
                    types += t1
                    runs += r1
            else:
                D.gaps["py_command_class_unresolved"].append("%s:%d %s" % (pf.rel, n.lineno, name))
            if name in D.commands:
                D.gaps["command_defined_twice"].append("%s (%s, %s:%d)" % (name, D.commands[name]["src_path"], pf.rel, n.lineno))
                continue
            line = ci.node.lineno if ci is not None and ci.pf is pf else n.lineno
            D.commands[name] = {
                "name": name, "lang": "python", "workbench": pf.wb, "origin": pf.origin,
                "menu_text": res.get("MenuText"), "tooltip": res.get("ToolTip"), "pixmap": res.get("Pixmap"),
                "accel": res.get("Accel"), "cpp_class": None, "py_class": cls,
                "main_api": pick_main(calls, types, pf.wb, proxies), "proxy_types": [p[0] for p in proxies], "api_calls": list(dict.fromkeys(c for c, _ in calls))[:12],
                "add_types": list(dict.fromkeys(t for t, _ in types))[:6],
                "runs": list(dict.fromkeys(r for r, _ in runs))[:6], "trace_method": method,
                "src_path": (ci.pf.rel if ci is not None else pf.rel), "src_line": line}
            add_ref("command", name, "addCommand", pf.rel, n.lineno)
            if ci is not None:
                add_ref("command", name, "class", ci.pf.rel, ci.node.lineno)


# ------------------------------------------------------------------ Python API functions
def module_path(pf):
    base = os.path.join(SRC, "Mod", pf.wb)
    r = os.path.relpath(pf.path, base)
    r = os.path.splitext(r)[0].replace(os.sep, ".")
    if r.endswith(".__init__"):
        r = r[:-9]
    return r


def fn_signature(node):
    a = node.args
    params = []
    pos = a.posonlyargs + a.args
    defs = [None] * (len(pos) - len(a.defaults)) + list(a.defaults)
    for arg, d in zip(pos, defs):
        params.append({"name": arg.arg, "default": unparse(d, 80) if d is not None else None,
                       "required": d is None})
    if a.vararg:
        params.append({"name": "*" + a.vararg.arg, "default": None, "required": False})
    for arg, d in zip(a.kwonlyargs, a.kw_defaults):
        params.append({"name": arg.arg, "default": unparse(d, 80) if d is not None else None, "required": d is None})
    if a.kwarg:
        params.append({"name": "**" + a.kwarg.arg, "default": None, "required": False})
    params = [p for p in params if p["name"] not in ("self", "cls")]
    sig = "(%s)" % ", ".join(p["name"] + ("=" + p["default"] if p["default"] is not None else "") for p in params)
    return sig, params


def param_prop_map(node, params):
    """param name -> [property names] from obj.Prop = <expr using param>."""
    names = {p["name"].lstrip("*") for p in params}
    out = defaultdict(list)
    for n in ast.walk(node):
        if isinstance(n, ast.Assign):
            used = {x.id for x in ast.walk(n.value) if isinstance(x, ast.Name)} & names
            for t in n.targets:
                if isinstance(t, ast.Attribute) and t.attr[:1].isupper() and used:
                    for u in sorted(used):
                        if t.attr not in out[u]:
                            out[u].append(t.attr)
    return dict(out)


def resolve_type_class(name, pf):
    """Like resolve_class but only proxy classes that became object types; uses the file's imports."""
    cands = [c for c in CLASS_INDEX.get(name, []) if c.type_id]
    if len(cands) <= 1:
        return cands[0] if cands else None
    stems = set()
    for n in pf.tree.body:
        if isinstance(n, ast.ImportFrom) and n.module and any((a.asname or a.name) == name for a in n.names):
            stems.add(n.module.split(".")[-1])
    for c in cands:
        if c.pf is pf or os.path.splitext(os.path.basename(c.pf.path))[0] in stems:
            return c
    same = [c for c in cands if c.pf.wb == pf.wb]
    return (same or cands)[0]


EXT_SEEN = []


def creates_in(node, pf):
    """Object type ids a function creates: proxy class instantiation or addObject('Ns::T')."""
    del EXT_SEEN[:]
    out, adds = [], []
    for n in ast.walk(node):
        if isinstance(n, ast.Call):
            fn = call_name(n)
            last = fn.split(".")[-1]
            if last == "addObject" and n.args:
                v = sval(n.args[0])
                if v:
                    adds.append(v)
            elif last == "addExtension" and n.args:
                v = sval(n.args[0])
                if v:
                    EXT_SEEN.append((v, pf.rel, n.lineno))
            elif last and last[:1] in "_ABCDEFGHIJKLMNOPQRSTUVWXYZ" and n.args:
                ci = resolve_type_class(last, pf)
                if ci is not None:
                    out.append(ci.type_id)
            # Arch: _initializeArchObject("Part::FeaturePython", baseClassName="_Wall", moduleName="ArchWall")
            for k in n.keywords:
                if k.arg and "classname" in k.arg.lower():
                    v = sval(k.value)
                    ci = resolve_type_class(v, pf) if v else None
                    if ci is not None:
                        out.append(ci.type_id)
                        if n.args and sval(n.args[0]) and "::" in sval(n.args[0]):
                            adds.append(sval(n.args[0]))
    return out, adds


def pick_created(cr, fname):
    """The created type that matches the function name (makeStairs -> Stairs), else the most frequent."""
    if not cr:
        return None
    f = fname.lower().replace("_", "")
    named = [t for t in cr if t.split("::")[-1].lower().replace("_", "") in f]
    if named:
        return sorted(named, key=lambda t: (-len(t.split("::")[-1]), t))[0]
    return sorted(set(cr), key=lambda t: (-cr.count(t), t))[0]


def scan_python_api():
    for pf in PYFILES:
        if pf.origin != "core" or pf.wb not in API_WBS or is_test_path(pf.path):
            continue
        parts = os.path.relpath(pf.path, os.path.join(SRC, "Mod", pf.wb)).split(os.sep)
        if any(p in API_GUI_DIRS for p in parts[:-1]) or parts[-1] in ("InitGui.py", "Init.py") or "Gui" in parts[-1]:
            continue
        mod = module_path(pf)
        for node in pf.tree.body:
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) or node.name.startswith("_"):
                continue
            sig, params = fn_signature(node)
            fid = "%s.%s" % (mod, node.name)
            cr, adds = creates_in(node, pf)
            ctype = pick_created(cr, node.name)
            pyadds = [x for x in adds if "Python" in x]
            if ctype and pyadds and ctype in D.types and not D.types[ctype].get("base_typeid"):
                D.types[ctype]["base_typeid"] = pyadds[0]
            if ctype and ctype in D.types and EXT_SEEN:
                for ext, ep, el in EXT_SEEN:
                    e = ext[:-6] if ext.endswith("Python") else ext
                    if e not in [x[0] for x in D.types[ctype].setdefault("_ext", [])]:
                        D.types[ctype]["_ext"].append((e, ep, el))
            if not ctype:
                cx = [a for a in adds if "Python" not in a]
                ctype = cx[0] if cx else None
            calls = [call_name(n) for n in ast.walk(node) if isinstance(n, ast.Call)]
            D.api[fid] = {"id": fid, "module": mod, "name": node.name, "kind": "python", "class": None,
                          "workbench": pf.wb, "signature": node.name + sig, "params": params,
                          "doc": docstr(node), "creates_type": ctype, "alias_of": None, "facade": 0,
                          "prop_map": param_prop_map(node, params), "_calls": calls, "_pf": pf,
                          "src_path": pf.rel, "src_line": node.lineno}
            add_ref("api_function", fid, "def", pf.rel, node.lineno)
    # facade re-exports: Draft.py "from draftmake.make_wire import make_wire" -> Draft.make_wire
    for pf in PYFILES:
        if pf.origin != "core" or pf.wb not in API_WBS:
            continue
        mod = module_path(pf)
        if "." in mod or mod not in ("Draft", "Arch", "ObjectsFem", "Part", "PartDesign", "TechDraw", "Fem", "CAM",
                                     "Path", "Assembly", "BOPTools", "BasicShapes", "ArchCommands"):
            continue
        for node in pf.tree.body:
            if isinstance(node, ast.FunctionDef) and not node.name.startswith("_"):
                if mod + "." + node.name in D.api:
                    D.api[mod + "." + node.name]["facade"] = 1
            if isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
                for al in node.names:
                    if al.name == "*" or al.name.startswith("_"):
                        continue
                    target = "%s.%s" % (node.module, al.name)
                    if target not in D.api:
                        continue
                    aid = "%s.%s" % (mod, al.asname or al.name)
                    if aid in D.api:
                        continue
                    t = D.api[target]
                    D.api[aid] = dict(t, id=aid, module=mod, name=al.asname or al.name, kind="alias", alias_of=target,
                                      facade=1, src_path=pf.rel, src_line=node.lineno)
                    add_ref("api_function", aid, "re-export", pf.rel, node.lineno)
    # delegation: makeX that only calls another make function inherits its created type
    byname = defaultdict(list)
    for a in D.api.values():
        byname[a["name"]].append(a)
    for _ in range(3):
        for a in D.api.values():
            if a.get("creates_type") or a["kind"] not in ("python", "alias"):
                continue
            for c in a.get("_calls", []):
                last = c.split(".")[-1]
                if not last.startswith(("make", "Make", "create")):
                    continue
                for b in byname.get(last, []):
                    if b.get("creates_type"):
                        a["creates_type"] = b["creates_type"]
                        break
                if a.get("creates_type"):
                    break


CREATORS = {}          # (module stem, function or class) -> type id, all Python sources incl. add-ons
ADDON_STEMS = defaultdict(set)


def index_creators():
    for pf in PYFILES:
        stem = os.path.splitext(os.path.basename(pf.path))[0]
        if pf.origin == "addon":
            ADDON_STEMS[pf.wb].add(stem)
            ADDON_STEMS[pf.wb].add(pf.wb)
        for node in pf.tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                cr, adds = creates_in(node, pf)
                if cr:
                    CREATORS.setdefault((stem, node.name), pick_created(cr, node.name))
            elif isinstance(node, ast.ClassDef):
                for ci in CLASS_INDEX.get(node.name, []):
                    if ci.pf is pf and ci.type_id:
                        CREATORS.setdefault((stem, node.name), ci.type_id)


def scan_cpp_api(cpp_files):
    rx_mod = re.compile(r'ExtensionModule<\s*\w+\s*>\s*\(\s*"(\w+)"')
    for path in cpp_files:
        origin, wb = origin_of(path)
        if wb not in API_WBS or "/App/" not in path:
            continue
        text = read(path)
        if "add_varargs_method" not in text and "add_keyword_method" not in text:
            continue
        mm = rx_mod.search(text)
        modname = mm.group(1) if mm else wb
        L = Lines(text)
        for name, pos, args in macro_calls(text, ["add_varargs_method", "add_keyword_method", "add_noargs_method"]):
            a = split_args(args)
            if not a:
                continue
            fname = cstr(a[0])
            if not fname:
                continue
            doc = cstr(" ".join(a[2:])) if len(a) > 2 else None
            fid = "%s.%s" % (modname, fname)
            if fid in D.api:
                continue
            sig = doc.split("--")[0].strip().split("\n")[0] if doc and "(" in doc.split("\n")[0] else fname + "(...)"
            D.api[fid] = {"id": fid, "module": modname, "name": fname, "kind": "cpp_module", "class": None,
                          "workbench": wb, "signature": clip(sig, 200), "params": [], "doc": clip(doc, 800),
                          "creates_type": None, "alias_of": None, "facade": 1, "prop_map": {},
                          "src_path": rel(path), "src_line": L.line(pos)}
            add_ref("api_function", fid, "add_method", rel(path), L.line(pos))


def scan_pyi_api():
    for wb in sorted(API_WBS):
        base = os.path.join(SRC, "Mod", wb)
        for path in walk_files(base, {".pyi"}, SKIP_SRC_DIRS):
            if "/Gui/" in path:
                continue
            tree = parse_py(path, D.gaps)
            if tree is None:
                continue
            for cls in tree.body:
                if not isinstance(cls, ast.ClassDef):
                    continue
                for m in cls.body:
                    if not isinstance(m, ast.FunctionDef) or m.name.startswith("_"):
                        continue
                    fid = "%s.%s.%s" % (API_WBS[wb] if wb != "BIM" else "Arch", cls.name, m.name)
                    if wb in ("Part", "PartDesign", "TechDraw", "Fem", "Assembly"):
                        fid = "%s.%s.%s" % (wb, cls.name, m.name)
                    if fid in D.api:
                        if not D.api[fid]["doc"]:
                            D.api[fid]["doc"] = docstr(m)
                        continue
                    sig, params = fn_signature(m)
                    D.api[fid] = {"id": fid, "module": wb, "name": m.name, "kind": "method", "class": cls.name,
                                  "workbench": wb, "signature": "%s.%s%s" % (cls.name, m.name, sig), "params": params,
                                  "doc": docstr(m), "creates_type": None, "alias_of": None, "facade": 0,
                                  "prop_map": {}, "src_path": rel(path), "src_line": m.lineno}
                    add_ref("api_function", fid, "pyi", rel(path), m.lineno)


# ================================================================== 2. C++ (commands, types, properties)
HDR_PROPS = {}        # (ns, cls) -> {prop: type}
HDR_BY_CLS = defaultdict(list)
ENUM_ARRAYS = {}      # (file, name) -> [str]
ENUM_GLOBAL = defaultdict(list)

RX_CLASS = re.compile(r"\bclass\s+(?:\w+_EXPORT\s+|\w+Export\s+|\w+AppExport\s+)?(\w+)\s*(?:final\s*)?:\s*(?:public|private|protected)")
RX_PDECL = re.compile(r"(?:^|[;{}\s])((?:\w+::)*Property\w+)\s+(\w+(?:\s*,\s*\w+)*)\s*;")
RX_NS = re.compile(r"\bnamespace\s+(\w+)\s*\{")
RX_ENUM = re.compile(r"(?:static\s+)?(?:constexpr\s+)?const\s+char\s*\*\s*(?:const\s+)?(?:\w+::)*(\w+)\s*\[\s*\w*\s*\]\s*=\s*\{(.*?)\}\s*;", re.S)


def last_ns(text, pos):
    ns = None
    for m in RX_NS.finditer(text, 0, pos):
        ns = m.group(1)
    return ns


APP_PROPS = set()


def scan_headers(hfiles):
    for path in hfiles:
        if os.sep + "App" + os.sep + "Property" in path and path.startswith(os.path.join(SRC, "App")):
            APP_PROPS.update(re.findall(r"class\s+AppExport\s+(Property\w+)", read(path)))
    for path in hfiles:
        text = strip_cpp_comments(read(path))
        if "Property" not in text and "Enums" not in text:
            continue
        for m in RX_CLASS.finditer(text):
            o = text.find("{", m.end())
            semi = text.find(";", m.end())
            if o < 0 or (0 <= semi < o):
                continue
            c = match_close(text, o, "{", "}")
            if c < 0:
                continue
            body = text[o + 1:c]
            props = {}
            for pm in RX_PDECL.finditer(body):
                t = pm.group(1)
                if t.endswith(("Constraints",)) or "::Constraints" in t:
                    continue
                ns_here = last_ns(text, m.start())
                for nm in pm.group(2).split(","):
                    if "::" in t:
                        q = t
                    elif ns_here and ns_here != "App" and t not in APP_PROPS:
                        q = "%s::%s" % (ns_here, t)
                    else:
                        q = "App::" + t
                    props[nm.strip()] = q
            key = (last_ns(text, m.start()), m.group(1))
            HDR_PROPS[key] = props
            HDR_BY_CLS[m.group(1)].append(key)
        for em in RX_ENUM.finditer(text):
            vals = cstr_list(em.group(2))
            ENUM_ARRAYS[(path, em.group(1))] = vals
            ENUM_GLOBAL[em.group(1)].append(vals)


def cstr_list(s):
    return [x.replace('\\"', '"') for x in _CSTR.findall(s)]


CPP_TYPES = {}   # id -> info


def hdr_lookup(ns, cls):
    if (ns, cls) in HDR_PROPS:
        return HDR_PROPS[(ns, cls)]
    ks = HDR_BY_CLS.get(cls) or []
    return HDR_PROPS[ks[0]] if ks else {}


RX_DEF = re.compile(r"^(?:[\w:<>\*&]+[ \t]+)*?(?:(\w+)::)+(~?\w+)\s*\(", re.M)
CMD_ATTRS = ("sAppModule", "sGroup", "sMenuText", "sToolTipText", "sWhatsThis", "sStatusTip", "sPixmap", "sAccel")


def scan_cpp(cpp_files):
    rx_ps = re.compile(r"\b(PROPERTY_SOURCE(?:_TEMPLATE|_ABSTRACT|_WITH_EXTENSIONS|_ABSTRACT_WITH_EXTENSIONS)?|"
                       r"EXTENSION_PROPERTY_SOURCE(?:_TEMPLATE)?)\s*\(")
    rx_cmd = re.compile(r"\b(\w+)::\1\s*\(\s*\)\s*:\s*((?:\w+::)*\w+)\s*\(\s*\"([^\"]+)\"|"
                        r"(?<![:\w])(\w+)\s*\(\s*\)\s*:\s*((?:Gui::)?\w*Command\w*)\s*\(\s*\"([^\"]+)\"")
    rx_cmd_nonlit = re.compile(r"\b(\w+)::\1\s*\(\s*\)\s*:\s*(?:Gui::)?Command\s*\(\s*([^\"\s)][^)]*)\)")
    for path in cpp_files:
        raw = read(path)
        if not any(k in raw for k in ("PROPERTY_SOURCE", "ADD_PROPERTY", "Command(", "sMenuText", "setEnums")):
            continue
        text = strip_cpp_comments(raw)
        L = Lines(text)
        origin, wb = origin_of(path)
        rp = rel(path)
        for em in RX_ENUM.finditer(text):
            vals = cstr_list(em.group(2))
            ENUM_ARRAYS[(path, em.group(1))] = vals
            ENUM_GLOBAL[em.group(1)].append(vals)
        # ---- object types
        file_types = {}
        for m in rx_ps.finditer(text):
            c = match_close(text, m.end() - 1)
            args = split_args(text[m.end():c])
            if len(args) < 2:
                continue
            first = re.sub(r"\s+", "", args[0])
            parent = re.sub(r"\s+", "", args[1])
            if "<" in first:
                D.gaps["cpp_template_type_skipped"].append("%s:%d %s" % (rp, L.line(m.start()), first))
                continue
            ns = first.split("::")[0] if "::" in first else last_ns(text, m.start())
            cls = first.split("::")[-1]
            tid = first if "::" in first else "%s::%s" % (ns, cls)
            if (ns or "").endswith("Gui") or cls.startswith("ViewProvider"):
                continue
            kind = "extension" if m.group(1).startswith("EXTENSION") else "cpp"
            if parent and "::" not in parent and ns:
                parent = "%s::%s" % (ns, parent)
            CPP_TYPES[tid] = {"id": tid, "kind": kind, "name": cls, "ns": ns, "workbench": wb, "origin": origin,
                              "parent": parent, "abstract": "ABSTRACT" in m.group(1),
                              "src_path": rp, "src_line": L.line(m.start()), "_own": []}
            file_types[cls] = tid
            add_ref("object_type", tid, "PROPERTY_SOURCE", rp, L.line(m.start()))
        # ---- properties: attribute each macro to the nearest preceding Class::method definition
        defs = [(m.start(), m.group(1)) for m in RX_DEF.finditer(text)]
        dpos = [d[0] for d in defs]
        enum_set = {}
        ctor_pos = {m.start() for m in RX_DEF.finditer(text) if m.group(1) == m.group(2)}
        for m in re.finditer(r"\b(\w+)\.setEnums\(\s*(?:\w+::)*(\w+)\s*\)", text):
            i = bisect.bisect_right(dpos, m.start()) - 1
            owner = defs[i][1] if i >= 0 else None
            in_ctor = i >= 0 and defs[i][0] in ctor_pos
            key = (owner, m.group(1))
            if key in enum_set and enum_set[key][1] and not in_ctor:
                if enum_set[key][0] != m.group(2):
                    D.counts["cpp_enum_switched_at_runtime"] += 1
                continue
            if key not in enum_set or in_ctor:
                enum_set[key] = (m.group(2), in_ctor)
        for m in re.finditer(r"\b((?:\w+::)*\w+Extension(?:Python)?)::initExtension\(\s*this\s*\)", text):
            i = bisect.bisect_right(dpos, m.start()) - 1
            owner = defs[i][1] if i >= 0 else None
            tid = file_types.get(owner)
            if tid:
                ext = m.group(1)
                if "::" not in ext:
                    ext = "%s::%s" % (tid.split("::")[0], ext)
                CPP_EXT[tid].append((ext, rp, L.line(m.start())))
        for name, pos, args in macro_calls(text, ["ADD_PROPERTY_TYPE", "ADD_PROPERTY", "EXTENSION_ADD_PROPERTY_TYPE",
                                                   "EXTENSION_ADD_PROPERTY", "ADD_PROPERTY_TYPE_NO_INIT"]):
            if text[max(0, pos - 8):pos].strip().endswith("define"):
                continue
            a = split_args(args)
            if not a:
                continue
            i = bisect.bisect_right(dpos, pos) - 1
            owner = defs[i][1] if i >= 0 else None
            tid = file_types.get(owner)
            if tid is None:
                if owner and owner in HDR_BY_CLS:
                    ns = HDR_BY_CLS[owner][0][0]
                    tid = "%s::%s" % (ns, owner)
                else:
                    D.gaps["cpp_property_owner_unknown"].append("%s:%d %s" % (rp, L.line(pos), a[0]))
                    continue
            pname = a[0].strip()
            if not re.match(r"^\w+$", pname):
                D.gaps["cpp_property_name_nonliteral"].append("%s:%d %s" % (rp, L.line(pos), pname))
                continue
            p = {"name": pname, "type": None, "group": cstr(a[2]) if len(a) > 2 else None,
                 "doc": cstr(" ".join(a[4:])) if len(a) > 4 else None,
                 "default": clip(re.sub(r"\s+", " ", a[1]).strip(), 120) if len(a) > 1 else None,
                 "enum": None, "path": rp, "line": L.line(pos), "_owner": owner, "_enumarr": (enum_set.get((owner, pname)) or (None,))[0],
                 "_file": path}
            CPP_PENDING.append((tid, p))
        # ---- commands
        if "sMenuText" in text or "Command(" in text:
            for m in rx_cmd.finditer(text):
                cls, base, cname = m.group(1) or m.group(4), m.group(2) or m.group(5), m.group(3) or m.group(6)
                o = text.find("{", m.end())
                c = match_close(text, o, "{", "}") if o >= 0 else -1
                body = text[o:c] if c > 0 else ""
                if "sMenuText" not in body and not base.endswith("Command") and "Cmd" not in cls:
                    continue
                attrs = {}
                for am in re.finditer(r"\b(%s)\s*=\s*(.*?);" % "|".join(CMD_ATTRS), body, re.S):
                    v = cstr(am.group(2))
                    attrs[am.group(1)] = v if v is not None else "<%s>" % clip(am.group(2).strip(), 60)
                act = cpp_method_body(text, cls, "activated")
                main, calls, types, runs = cpp_trace(act, attrs.get("sAppModule") or wb, cname)
                if cname in D.commands:
                    D.gaps["command_defined_twice"].append("%s (%s, %s:%d)" % (cname, D.commands[cname]["src_path"], rp, L.line(m.start())))
                    continue
                D.commands[cname] = {
                    "name": cname, "lang": "cpp", "workbench": wb, "origin": origin,
                    "menu_text": attrs.get("sMenuText"), "tooltip": attrs.get("sToolTipText"),
                    "pixmap": attrs.get("sPixmap"), "accel": attrs.get("sAccel"), "cpp_class": cls, "py_class": None,
                    "app_module": attrs.get("sAppModule"), "group": attrs.get("sGroup"),
                    "main_api": main, "api_calls": calls, "add_types": types, "runs": runs,
                    "trace_method": "activated" if act else None, "src_path": rp, "src_line": L.line(m.start())}
                add_ref("command", cname, "constructor", rp, L.line(m.start()))
            for m in rx_cmd_nonlit.finditer(text):
                D.gaps["cpp_command_name_nonliteral"].append("%s:%d %s" % (rp, L.line(m.start()), m.group(1)))


CPP_PENDING = []
CPP_EXT = defaultdict(list)    # type id -> [(extension type id, path, line)]


def cpp_method_body(text, cls, meth):
    m = re.search(r"\b%s::%s\s*\([^)]*\)\s*(?:const\s*)?(?:override\s*)?\{" % (re.escape(cls), meth), text)
    if not m:
        return ""
    o = m.end() - 1
    c = match_close(text, o, "{", "}")
    return text[o:c] if c > 0 else ""


def cpp_trace(body, appmod, cname=""):
    if not body:
        return None, [], [], []
    strings = " ".join(_CSTR.findall(body))
    types = list(dict.fromkeys(re.findall(r"addObject\(\s*\\?['\"]([\w]+::[\w]+)", strings + body) +
                               re.findall(r"addObject<\s*(\w+::\w+)\s*>", body)))
    types += [t for t in dict.fromkeys(re.findall(r"['\"]((?:%s)::\w+)['\"]" % "|".join(
        ["Part", "PartDesign", "Sketcher", "TechDraw", "Fem", "Mesh", "Points", "Spreadsheet", "App", "Path",
         "Surface", "Assembly", "Measure", "Inspection", "Robot", "Import", "MeshPart"]), body)) if t not in types]
    if "showDialog" in body and not types:
        D.counts["cpp_cmd_opens_task_dialog_only"] += 1
    if len(types) > 1:
        key = cname.split("_", 1)[-1].lower()
        allt = re.findall(r"['\"]((?:\w+)::\w+)['\"]", strings + " " + body)
        pos0 = {t: i for i, t in enumerate(types)}
        types.sort(key=lambda t: (key not in t.split("::")[-1].lower(), t.split("::")[-1].lower() != key,
                                  -allt.count(t), pos0[t]))
    rx_api = re.compile(r"\b(%s)\.([A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*)\s*\(" % "|".join(sorted(API_ROOTS)))
    calls = list(dict.fromkeys(m.group(1) + "." + m.group(2) for m in rx_api.finditer(strings)))
    runs = list(dict.fromkeys(re.findall(r"(?:runCommand|runCommandByName)\s*\(\s*(?:[\w:]+\s*,\s*)?\"(\w+)\"", body)))
    helper = re.search(r"\b(\w+)\s*\(\s*this\s*,\s*\"(\w+)\"", body)
    main = None
    if types:
        main = "addObject('%s')" % types[0]
    elif helper:
        cand = "%s::%s" % (appmod, helper.group(2))
        main = "%s(this, \"%s\")" % (helper.group(1), helper.group(2))
        types = [cand]
    else:
        good = [c for c in calls if not NOISE_CALL.search(c)]
        if good:
            main = good[0]
        else:
            fc = re.findall(r"\b([A-Za-z_]\w*(?:::\w+)*)\s*\(", body)
            fc = [f for f in fc if f not in ("Q_UNUSED", "if", "for", "while", "switch", "return", "openCommand",
                                             "commitCommand", "abortCommand", "updateActive", "doCommand", "QObject",
                                             "tr", "QString", "getActiveGuiDocument", "getDocument", "sizeof",
                                             "QT_TRANSLATE_NOOP", "static_cast", "dynamic_cast", "catch", "std::string",
                                             "hasActiveDocument", "getSelection", "QMessageBox::warning")]
            main = fc[0] + "()" if fc else None
    return main, calls[:12], types[:6], runs[:6]


def finish_cpp_types():
    for tid, p in CPP_PENDING:
        if tid not in CPP_TYPES:
            ns, cls = tid.split("::", 1)
            CPP_TYPES[tid] = {"id": tid, "kind": "cpp", "name": cls, "ns": ns,
                              "workbench": origin_of(p["_file"])[1], "origin": origin_of(p["_file"])[0],
                              "parent": None, "abstract": False, "src_path": p["path"], "src_line": p["line"],
                              "_own": [], "_no_source_macro": True}
        t = CPP_TYPES[tid]
        if any(q["name"] == p["name"] for q in t["_own"]):
            continue
        t["_own"].append(p)
    # property C++ types from headers (own class, then ancestors), enum arrays
    for tid, t in CPP_TYPES.items():
        chain = []
        cur, seen = t, set()
        while cur and cur["id"] not in seen:
            seen.add(cur["id"])
            chain.append(cur)
            cur = CPP_TYPES.get(cur.get("parent"))
        for p in t["_own"]:
            for c in chain:
                pt = hdr_lookup(c.get("ns"), c["name"]).get(p["name"])
                if pt:
                    p["type"] = pt
                    break
            if p["type"] is None:
                for c in [p.get("_owner")]:
                    pt = hdr_lookup(t.get("ns"), c).get(p["name"]) if c else None
                    if pt:
                        p["type"] = pt
            if p["type"] is None:
                D.gaps["cpp_property_type_unresolved"].append("%s:%d %s.%s" % (p["path"], p["line"], tid, p["name"]))
            arr = p.get("_enumarr")
            if arr:
                vals = ENUM_ARRAYS.get((p["_file"], arr))
                if vals is None:
                    g = ENUM_GLOBAL.get(arr) or []
                    vals = g[0] if len(g) >= 1 else None
                    if len(g) > 1:
                        D.counts["cpp_enum_ambiguous"] += 1
                if vals is not None:
                    p["enum"] = vals
                    if p["default"] and re.match(r"^\(?\(?(?:long)?\(?(\d+)L?\)?\)?$", p["default"].replace(" ", "")):
                        k = int(re.sub(r"\D", "", p["default"]) or 0)
                        if k < len(vals):
                            p["default"] = vals[k]
                else:
                    D.gaps["cpp_enum_array_unresolved"].append("%s:%d %s.%s -> %s" % (p["path"], p["line"], tid, p["name"], arr))
            elif p.get("type") and p["type"].endswith("Enumeration"):
                D.counts["cpp_enum_set_elsewhere_or_dynamic"] += 1
    for tid, t in sorted(CPP_TYPES.items()):
        if tid in D.types:
            continue
        D.types[tid] = {"id": tid, "kind": t["kind"], "name": t["name"], "workbench": t["workbench"] or "?",
                        "origin": t["origin"], "base_typeid": None, "parent_id": t["parent"] if t["parent"] in CPP_TYPES else None,
                        "_parent_raw": t["parent"], "proxy_class": None, "proxy_type": None,
                        "is_base": 0, "abstract": 1 if t["abstract"] else 0, "describe": None, "src_path": t["src_path"],
                        "src_line": t["src_line"], "_own": t["_own"], "_inh_ci": []}
    for tid, exts in CPP_EXT.items():
        if tid in D.types:
            D.types[tid]["_ext"] = exts
    parents = {t["parent_id"] for t in D.types.values() if t.get("parent_id")}
    for tid in parents:
        if tid in D.types:
            D.types[tid]["is_base"] = 1


# ================================================================== 3. .ui task options
class UINode:
    __slots__ = ("tag", "attrs", "children", "text", "line", "parent")

    def __init__(self, tag, attrs, line, parent):
        self.tag, self.attrs, self.children, self.text, self.line, self.parent = tag, attrs, [], "", line, parent


def parse_ui(path):
    p = xml.parsers.expat.ParserCreate()
    root = UINode("#root", {}, 0, None)
    stack = [root]

    def start(tag, attrs):
        n = UINode(tag, attrs, p.CurrentLineNumber, stack[-1])
        stack[-1].children.append(n)
        stack.append(n)

    def end(tag):
        stack.pop()

    def data(s):
        stack[-1].text += s

    p.StartElementHandler, p.EndElementHandler, p.CharacterDataHandler = start, end, data
    with open(path, "rb") as f:
        p.ParseFile(f)
    return root


def ui_prop(w, name):
    for c in w.children:
        if c.tag == "property" and c.attrs.get("name") == name:
            for v in c.children:
                if v.tag in ("string", "cstring", "number", "double", "bool", "enum", "set"):
                    return v.text.strip()
                if v.tag == "stringlist":
                    return [s.text for s in v.children if s.tag == "string"]
    return None


INPUT_HINT = re.compile(r"(ComboBox|CheckBox|RadioButton|SpinBox|LineEdit|Slider|PushButton|ToolButton|ListWidget|"
                        r"TableWidget|TreeWidget|TextEdit|ColorButton|FileChooser|QuantitySpinBox|InputField|"
                        r"PrefUnitSpinBox|AccelLineEdit|PlainTextEdit|Dial|DateEdit|UnitSpinBox|ExpLineEdit)")


def ui_kind(stem):
    s = stem.lower()
    if s.startswith(("dlgsettings", "dlgprefs")) or "preferences" in s or s.startswith(("pref", "dlgsetting")):
        return "preferences"
    if "task" in s or s.startswith(("dlgextrusion", "dlgrevolution")):
        return "task"
    return "dialog"


def scan_ui(ui_files):
    for path in ui_files:
        try:
            root = parse_ui(path)
        except Exception as e:  # noqa
            D.gaps["ui_parse_error"].append("%s (%s)" % (rel(path), type(e).__name__))
            continue
        origin, wb = origin_of(path)
        stem = os.path.splitext(os.path.basename(path))[0]
        rp = rel(path)
        widgets = []
        labels = {}
        buddy = {}

        def walk(n, group):
            if n.tag == "widget":
                cls, name = n.attrs.get("class", ""), n.attrs.get("name", "")
                if cls in ("QGroupBox",):
                    group = ui_prop(n, "title") or group
                if cls == "QLabel":
                    t = ui_prop(n, "text")
                    labels[name] = t
                    b = ui_prop(n, "buddy")
                    if b:
                        buddy[b] = t
                elif INPUT_HINT.search(cls) or cls in ("Gui::PrefCheckBox", "Gui::PrefComboBox"):
                    widgets.append((n, cls, name, group))
            for c in n.children:
                walk(c, group)

        walk(root, None)
        title = None
        for c in root.children:
            for w in c.children:
                if w.tag == "widget":
                    title = ui_prop(w, "windowTitle")
                    break
        # grid/form neighbours: label in the previous column of the same row
        rowlabel = {}
        stack = [root]
        while stack:
            n = stack.pop()
            if n.tag == "layout":
                cells = {}
                for it in n.children:
                    if it.tag != "item":
                        continue
                    r, c = it.attrs.get("row"), it.attrs.get("column")
                    if r is None or c is None:
                        continue
                    for w in it.children:
                        if w.tag == "widget":
                            cells[(int(r), int(c))] = w
                for (r, c), w in cells.items():
                    left = cells.get((r, c - 1))
                    if left is not None and left.attrs.get("class") == "QLabel":
                        rowlabel[w.attrs.get("name")] = ui_prop(left, "text")
            stack.extend(reversed(n.children))
        for n, cls, name, group in widgets:
            items = []
            if "ComboBox" in cls:
                for it in n.children:
                    if it.tag == "item":
                        t = ui_prop(it, "text")
                        if t is not None:
                            items.append(t)
            label = buddy.get(name) or rowlabel.get(name)
            D.options.append({
                "ui_file": rp, "ui_stem": stem, "ui_kind": ui_kind(stem), "workbench": wb, "origin": origin,
                "dialog_title": title, "widget": name, "widget_class": cls, "label": clean_html(label),
                "text": clean_html(ui_prop(n, "text")), "tooltip": clean_html(ui_prop(n, "toolTip")),
                "items": items or None, "group_title": group, "suffix": ui_prop(n, "suffix"),
                "min": ui_prop(n, "minimum"), "max": ui_prop(n, "maximum"),
                "pref_path": "/".join(x for x in (ui_prop(n, "prefPath"), ui_prop(n, "prefEntry")) if x) or None,
                "src_path": rp, "src_line": n.line})


def clean_html(s):
    if not s or not isinstance(s, str):
        return s
    if "<" in s:
        s = re.sub(r"<[^>]+>", " ", s)
        s = re.sub(r"&\w+;", " ", s)
    return re.sub(r"\s+", " ", s).strip() or None


def link_ui(cpp_files, py_by_path):
    """Link .ui files to a command or object type: ui_X.h include / loadUi file, then name match."""
    inc = defaultdict(set)   # stem -> files that use it
    for path in cpp_files:
        t = read(path)
        for m in re.finditer(r'#include\s+"ui_(\w+)\.h"', t):
            inc[m.group(1)].add(path)
    for pf in PYFILES:
        for n in ast.walk(pf.tree):
            if isinstance(n, ast.Constant) and isinstance(n.value, str) and n.value.endswith(".ui"):
                inc[os.path.splitext(os.path.basename(n.value))[0]].add(pf.path)
    cmds_by_file = defaultdict(list)
    for c in D.commands.values():
        cmds_by_file[c["src_path"]].append(c["name"])
    types_by_wb = defaultdict(dict)
    for t in D.types.values():
        types_by_wb[t["workbench"]][t["name"].lower()] = t["id"]
    cmd_by_key = {}
    for c in D.commands.values():
        k = c["name"].split("_", 1)[-1].lower()
        cmd_by_key.setdefault((c["workbench"], k), c["name"])
    cache = {}
    for o in D.options:
        stem = o["ui_stem"]
        if stem not in cache:
            key = re.sub(r"^(Task|Dlg|Dialog|Ui_?|DlgSettings)", "", stem)
            key = re.sub(r"(Parameters|Parameter|Panel|Widget|Dialog|Dlg|Edit|Options|Settings|Task|Feature|Prop|Properties)$", "", key)
            key = key.lower()
            link = (None, None, None)
            users = sorted(inc.get(stem, ()))
            wb = o["workbench"]
            if key and (wb, key) in cmd_by_key:
                link = ("command", cmd_by_key[(wb, key)], "name")
            elif key and key in types_by_wb.get(wb, {}):
                link = ("object_type", types_by_wb[wb][key], "name")
            if users and link[0] is None:
                for u in users:
                    cs = cmds_by_file.get(rel(u))
                    if cs and len(cs) == 1:
                        link = ("command", cs[0], "loader_file")
                        break
            if users and link[0] is None:
                # C++: the object type cast most often in the files that include the ui header
                cnt = defaultdict(int)
                for u in users:
                    t = read(u)
                    for m in re.finditer(r"\b(\w+)::(\w+)\s*\*", t):
                        tid = "%s::%s" % (m.group(1), m.group(2))
                        if tid in D.types:
                            cnt[tid] += 1
                if cnt:
                    best = sorted(cnt.items(), key=lambda kv: (-kv[1], kv[0]))[0][0]
                    link = ("object_type", best, "loader_casts")
            cache[stem] = link + (",".join(rel(u) for u in users[:3]) or None,)
        o["link_kind"], o["link_id"], o["link_method"], o["loaded_by"] = cache[stem]


# ================================================================== 4. our tools
class FnFacts:
    def __init__(self):
        self.calls = []          # (dotted external name, kw names, npos, line)
        self.addobj = []         # (type, line)
        self.runs = []           # (cmd, line)
        self.props = {}          # prop -> line
        self.dynamic_setattr = False
        self.type_refs = set()
        self.internal = []       # (module, func)
        self.resolves = False


def module_imports(tree, modname):
    """alias -> ('ext', 'Arch') | ('mod', 'aibridge.tools.bim') | ('fn', module, name)"""
    out = {}
    pkg = modname.rsplit(".", 1)[0]
    for n in ast.walk(tree):
        if isinstance(n, ast.Import):
            for a in n.names:
                out[(a.asname or a.name).split(".")[0]] = ("ext", a.name if a.asname else a.name.split(".")[0])
        elif isinstance(n, ast.ImportFrom):
            if n.level:
                base = pkg.split(".")
                if n.level > 1:
                    base = base[:-(n.level - 1)]
                base = ".".join(base)
                src = base + ("." + n.module if n.module else "")
                for a in n.names:
                    nm = a.asname or a.name
                    if n.module is None:
                        out[nm] = ("mod", src + "." + a.name)
                    else:
                        out[nm] = ("fn", src, a.name)
            elif n.module:
                for a in n.names:
                    out[a.asname or a.name] = ("ext", n.module + "." + a.name)
    return out


def scan_tools():
    mods = {}
    for path in walk_files(PKG, {".py"}):
        r = os.path.relpath(path, BRIDGE)
        modname = os.path.splitext(r)[0].replace(os.sep, ".")
        tree = parse_py(path, D.gaps)
        if tree is None:
            continue
        mods[modname] = (path, tree)
    funcs = {}
    imports = {}
    tools = []
    for modname, (path, tree) in sorted(mods.items()):
        imports[modname] = module_imports(tree, modname)
        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                funcs[(modname, node.name)] = node
                for dec in node.decorator_list:
                    if isinstance(dec, ast.Call) and call_name(dec).split(".")[-1] == "tool" and dec.args:
                        tname = sval(dec.args[0])
                        summ = sval(dec.args[1]) if len(dec.args) > 1 else None
                        mut = True
                        for k in dec.keywords:
                            if k.arg == "mutates":
                                mut = bool(lit(k.value))
                        if len(dec.args) > 2:
                            mut = bool(lit(dec.args[2]))
                        tools.append((tname, summ, mut, modname, node, path))
    facts = {}

    def get_facts(key):
        if key in facts:
            return facts[key]
        node = funcs[key]
        modname = key[0]
        imp = imports[modname]
        f = FnFacts()
        facts[key] = f
        local_mods = {}
        for n in ast.walk(node):
            if isinstance(n, ast.Import):
                for a in n.names:
                    local_mods[a.asname or a.name.split(".")[0]] = a.name if a.asname else a.name.split(".")[0]
            elif isinstance(n, ast.ImportFrom) and n.level == 0 and n.module:
                for a in n.names:
                    local_mods[a.asname or a.name] = n.module + "." + a.name
        for n in ast.walk(node):
            if isinstance(n, ast.Call):
                fn = call_name(n)
                if not fn:
                    continue
                parts = fn.split(".")
                root = parts[0]
                last = parts[-1]
                if last == "addObject" and n.args:
                    v = sval(n.args[0])
                    if v:
                        f.addobj.append((v, n.lineno))
                if last in ("runCommand", "runCommandByName") and n.args:
                    v = sval(n.args[0])
                    if v:
                        f.runs.append((v, n.lineno))
                if last == "isDerivedFrom" and n.args:
                    v = sval(n.args[0])
                    if v:
                        f.type_refs.add(v)
                if fn == "setattr" and len(n.args) >= 2:
                    v = sval(n.args[1])
                    if v:
                        f.props.setdefault(v, n.lineno)
                    else:
                        f.dynamic_setattr = True
                target = imp.get(root)
                if root in local_mods:
                    target = ("ext", local_mods[root])
                kws = [k.arg for k in n.keywords if k.arg]
                if target is None and (modname, root) in funcs and len(parts) == 1:
                    f.internal.append((modname, root))
                elif target is not None:
                    if target[0] == "ext":
                        full = ".".join([target[1]] + parts[1:])
                        f.calls.append((full, kws, len(n.args), n.lineno))
                    elif target[0] == "mod" and len(parts) == 2:
                        f.internal.append((target[1], parts[1]))
                    elif target[0] == "fn" and len(parts) == 1:
                        f.internal.append((target[1], target[2]))
                        if target[1] == "aibridge.registry" and target[2] == "obj":
                            f.resolves = True
            elif isinstance(n, (ast.Assign, ast.AugAssign, ast.AnnAssign)):
                tg = n.targets if isinstance(n, ast.Assign) else [n.target]
                for t in tg:
                    for tt in (t.elts if isinstance(t, (ast.Tuple, ast.List)) else [t]):
                        if isinstance(tt, ast.Attribute) and tt.attr[:1].isupper():
                            chain = call_name(tt) if isinstance(tt.value, (ast.Name, ast.Attribute)) else ""
                            if "ViewObject" in chain or chain.split(".")[0] in VIEW_RECEIVERS:
                                continue
                            f.props.setdefault(tt.attr, n.lineno)
            elif isinstance(n, ast.Compare):
                for side in [n.left] + list(n.comparators):
                    for c in ([side] + (list(side.elts) if isinstance(side, (ast.Tuple, ast.List, ast.Set)) else [])):
                        v = sval(c)
                        if v and re.match(r"^[A-Z][\w:]*$", v):
                            f.type_refs.add(v)
        return f

    skip_mods = {"aibridge.server", "aibridge.replay", "aibridge.chat", "aibridge.brief", "aibridge.voice",
                 "aibridge.showcase", "aibridge.tooldocs", "aibridge.guards"}

    def closure(key, depth=0, seen=None):
        seen = seen if seen is not None else set()
        if key in seen or key not in funcs or depth > 3:
            return []
        seen.add(key)
        out = [key]
        for k in get_facts(key).internal:
            if k[0] in skip_mods or k in seen:
                continue
            if k[0] == "aibridge.registry":
                continue
            out += closure(k, depth + 1, seen)
        return out

    btp = os.path.join(KB, "raw/bridge_tools.json")
    bt = json.load(open(btp)) if os.path.exists(btp) else {}
    if not bt:
        print("WARNING: %s is missing; tool rows are written without parameter docs and required lists" % rel(btp))
    for tname, summ, mut, modname, node, path in sorted(tools, key=lambda x: x[0]):
        keys = closure((modname, node.name))
        agg = FnFacts()
        for k in keys:
            f = get_facts(k)
            agg.calls += f.calls
            agg.addobj += f.addobj
            agg.runs += f.runs
            for p, ln in f.props.items():
                agg.props.setdefault(p, ln)
            agg.dynamic_setattr |= f.dynamic_setattr
            agg.type_refs |= f.type_refs
            agg.resolves |= f.resolves
        sig, params = fn_signature(node)
        info = bt.get(tname, {})
        D.tools[tname] = {"name": tname, "summary": summ or info.get("summary"), "mutates": 1 if mut else 0,
                          "module": modname, "signature": tname + sig, "params": params, "docs": info.get("docs", {}),
                          "required": info.get("required", []), "facts": agg, "helpers": [k[1] for k in keys[1:]][:20],
                          "src_path": rel(path), "src_line": node.lineno, "_path": path}
        add_ref("tool", tname, "@tool", rel(path), node.lineno)
    missing = sorted(set(bt) - set(D.tools))
    if missing:
        D.gaps["tool_in_registry_json_not_in_source"] = missing
    extra = sorted(set(D.tools) - set(bt))
    if extra:
        D.gaps["tool_in_source_not_in_registry_json"] = extra


def type_props(tid, seen=None):
    """All property names of a type incl. inherited (dict name -> (prop, defined_in))."""
    seen = seen or set()
    if tid in seen or tid not in D.types:
        return {}
    seen.add(tid)
    t = D.types[tid]
    out = {}
    for ext, ep, el in t.get("_ext") or []:
        out.update(type_props(ext, set(seen)))
    if t["kind"] == "python":
        base = t.get("base_typeid")
        if base and base in D.types:
            out.update(type_props(base, seen))
        out["Proxy"] = (PROXY_PROP, base or "App::FeaturePython")
        for a in reversed(t.get("_inh_ci") or []):
            for p in a.props:
                out[p["name"]] = (p, a.type_id or a.name)
            for via, sink in provider_props(a):
                for p in sink:
                    out.setdefault(p["name"], (p, via))
        for p in t["_own"]:
            out[p["name"]] = (p, tid)
    else:
        par = t.get("parent_id")
        if par:
            out.update(type_props(par, seen))
        for p in t["_own"]:
            out[p["name"]] = (p, tid)
    return out


PROXY_PROP = {"name": "Proxy", "type": "App::PropertyPythonObject", "group": "Base", "doc": "Python proxy (FeaturePythonT)",
              "default": None, "enum": None, "path": "src/App/FeaturePython.h", "line": 185}


def coverage():
    api_by_id = D.api
    # name forms of each type for reference matching
    tname_forms = {}
    for tid, t in D.types.items():
        forms = {tid, t["name"]}
        if t.get("proxy_type"):
            forms.add(t["proxy_type"])
        tname_forms[tid] = forms
    form_to_types = defaultdict(set)
    for tid, fs in tname_forms.items():
        for f in fs:
            form_to_types[f].add(tid)
    cmd_by_api = defaultdict(set)
    cmd_by_type = defaultdict(set)
    for c in D.commands.values():
        if c.get("main_api"):
            m = re.match(r"^([\w.]+)", c["main_api"])
            if m:
                cmd_by_api[m.group(1)].add(c["name"])
        if c.get("main_type"):
            cmd_by_type[c["main_type"]].add(c["name"])
    tprops = {tid: type_props(tid) for tid in D.types}
    created_by = defaultdict(set)
    edited_by = defaultdict(set)
    exposed = defaultdict(set)
    for tname, t in sorted(D.tools.items()):
        f = t["facts"]
        rows = set()
        created = {}
        for full, kws, npos, line in f.calls:
            a = api_by_id.get(full)
            if a is None:
                parts = full.split(".")
                ct = CREATORS.get(tuple(parts[-2:])) if len(parts) >= 2 else None
                if ct and ct in D.types:
                    created.setdefault(ct, (full, line))
                continue
            rows.add(("api_function", full, "calls", "%s(...)" % full, line))
            ct = a.get("creates_type")
            if ct and ct in D.types:
                created.setdefault(ct, (full, line))
                pm = a.get("prop_map") or {}
                names = [p["name"] for p in a.get("params") or []]
                passed = set(kws) | set(names[:npos])
                for prm in passed:
                    for pr in pm.get(prm, []):
                        if pr in tprops[ct]:
                            exposed[ct].add(pr)
            for cn in sorted(cmd_by_api.get(full, ())):
                rows.add(("command", cn, "equivalent", "same API %s" % full, line))
        for ty, line in f.addobj:
            if ty in D.types and "Python" not in ty:
                created.setdefault(ty, ("addObject('%s')" % ty, line))
        for cn, line in f.runs:
            rows.add(("command", cn, "runs", "runCommand('%s')" % cn, line))
            c = D.commands.get(cn)
            if c and c.get("main_type") in D.types:
                created.setdefault(c["main_type"], ("runCommand('%s')" % cn, line))
        for ty, (ev, line) in created.items():
            rows.add(("object_type", ty, "creates", ev, line))
            created_by[ty].add(tname)
            for cn in sorted(cmd_by_type.get(ty, ()) if ty not in GENERIC_TYPES else ()):
                rows.add(("command", cn, "equivalent", "creates %s" % ty, line))
            for pr in f.props:
                if pr in tprops[ty] and pr not in GENERIC_PROPS:
                    exposed[ty].add(pr)
        # edits: resolves an existing object, assigns a property of the type, and names the type
        if t["mutates"] and f.resolves:
            words = set(re.split(r"[_\W]+", (tname + " " + (t["summary"] or "")).lower()))
            words |= {w.rstrip("s") for w in words}
            refd = set()
            for r in f.type_refs:
                refd |= form_to_types.get(r, set())
            roots = {c[0].split(".")[0] for c in f.calls}
            addons_used = {a for a, stems in ADDON_STEMS.items() if stems & roots}
            for tid, props in tprops.items():
                hit = [p for p in f.props if p in props and p not in GENERIC_PROPS]
                if not hit:
                    continue
                ty = D.types[tid]
                if ty["origin"] == "addon" and ty["workbench"] not in addons_used:
                    continue
                own = {p["name"] for p in ty["_own"]}
                if not own & set(hit):
                    continue
                named = tid in refd or ty["name"].lower() in words
                if not named or (ty.get("is_base") and tid not in refd) or tid in GENERIC_TYPES:
                    continue
                if tid in created and tid not in refd:
                    continue
                edited_by[tid].add(tname)
                exposed[tid] |= set(hit)
                rows.add(("object_type", tid, "edits", "sets " + ",".join(sorted(hit)[:8]), f.props[hit[0]]))
        pnames = {p["name"] for p in t["params"]}
        if f.dynamic_setattr and f.resolves and t["mutates"] and pnames & GENERIC_ARGS:
            rows.add(("object_type", "*", "generic_edit", "setattr(obj, <name>, value)", t["src_line"]))
        seen = set()
        for kind, tid, relation, ev, line in sorted(rows, key=lambda r: (r[0], r[1], r[2], r[4], r[3])):
            if (kind, tid, relation) in seen:
                continue
            seen.add((kind, tid, relation))
            D.coverage.append({"tool": tname, "target_kind": kind, "target_id": tid, "relation": relation,
                               "evidence": ev, "src_path": t["src_path"], "src_line": line})
    return created_by, edited_by, exposed, tprops


# ================================================================== 5. wiki cards (secondary)
def load_cards():
    wiki_cmd, wiki_obj = {}, {}
    p = os.path.join(KB, "cards/commands.jsonl")
    if os.path.exists(p):
        for i, l in enumerate(open(p), 1):
            r = json.loads(l)
            wiki_cmd[r["id"][4:]] = (clip(" ".join(x for x in (r.get("what"), r.get("when_to_use")) if x), 600), i)
    p = os.path.join(KB, "cards/objects.jsonl")
    if os.path.exists(p):
        for i, l in enumerate(open(p), 1):
            r = json.loads(l)
            k = r["id"][4:].replace(".", "::", 1)
            wiki_obj[k] = (clip(" ".join(x for x in (r.get("what"), r.get("when_to_use")) if x), 600), i)
    return wiki_cmd, wiki_obj


# ================================================================== 6. write the DB
SCHEMA = """
CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE source_ref(id INTEGER PRIMARY KEY, entity TEXT, entity_id TEXT, role TEXT, path TEXT, line INTEGER);
CREATE TABLE capability(
  id TEXT PRIMARY KEY, kind TEXT NOT NULL CHECK(kind IN ('tool','command','api')), name TEXT NOT NULL,
  workbench TEXT, origin TEXT, summary TEXT, menu_text TEXT, tooltip TEXT, lang TEXT,
  main_api TEXT, main_type TEXT, api_calls_json TEXT, args_json TEXT, example TEXT, mutates INTEGER,
  doc_source TEXT, wiki_text TEXT, wiki_ref TEXT, verified INTEGER NOT NULL DEFAULT 0, src_path TEXT, src_line INTEGER);
CREATE TABLE parameter(
  cap_id TEXT, name TEXT, position INTEGER, type TEXT, default_value TEXT, required INTEGER, doc TEXT,
  maps_to_json TEXT, verified INTEGER NOT NULL DEFAULT 0, src_path TEXT, src_line INTEGER, PRIMARY KEY(cap_id, name));
CREATE TABLE object_type(
  id TEXT PRIMARY KEY, kind TEXT, name TEXT, workbench TEXT, origin TEXT, base_typeid TEXT, parent_id TEXT, parent_raw TEXT,
  proxy_class TEXT, proxy_type TEXT, is_base INTEGER, abstract INTEGER, own_props INTEGER, total_props INTEGER,
  describe TEXT, wiki_text TEXT, created_by_api TEXT, created_by_cmd TEXT,
  tools_create_json TEXT, tools_edit_json TEXT, tool_props_json TEXT, n_tool_props INTEGER,
  verified INTEGER NOT NULL DEFAULT 0, src_path TEXT, src_line INTEGER);
CREATE TABLE object_property(
  type_id TEXT, name TEXT, prop_type TEXT, grp TEXT, doc TEXT, default_value TEXT, enum_json TEXT,
  defined_in TEXT, inherited INTEGER, via TEXT, verified INTEGER NOT NULL DEFAULT 0, src_path TEXT, src_line INTEGER,
  PRIMARY KEY(type_id, name));
CREATE TABLE api_function(
  id TEXT PRIMARY KEY, module TEXT, name TEXT, kind TEXT, class TEXT, workbench TEXT, signature TEXT,
  params_json TEXT, doc TEXT, creates_type TEXT, param_props_json TEXT, alias_of TEXT, facade INTEGER,
  verified INTEGER NOT NULL DEFAULT 0, src_path TEXT, src_line INTEGER);
CREATE TABLE task_option(
  id INTEGER PRIMARY KEY, ui_file TEXT, ui_kind TEXT, workbench TEXT, origin TEXT, dialog_title TEXT, widget TEXT,
  widget_class TEXT, label TEXT, text TEXT, tooltip TEXT, items_json TEXT, group_title TEXT, suffix TEXT,
  min TEXT, max TEXT, pref_path TEXT, link_kind TEXT, link_id TEXT, link_method TEXT, loaded_by TEXT,
  verified INTEGER NOT NULL DEFAULT 0, src_path TEXT, src_line INTEGER);
CREATE TABLE tool_coverage(
  tool TEXT, target_kind TEXT, target_id TEXT, relation TEXT, evidence TEXT,
  verified INTEGER NOT NULL DEFAULT 0, src_path TEXT, src_line INTEGER,
  PRIMARY KEY(tool, target_kind, target_id, relation));
CREATE TABLE operation_applies(
  type_id TEXT, cap_id TEXT, op TEXT, via TEXT, properties_json TEXT,
  verified INTEGER NOT NULL DEFAULT 0, src_path TEXT, src_line INTEGER, PRIMARY KEY(type_id, cap_id, op));
CREATE VIRTUAL TABLE kb_fts USING fts5(ref_kind UNINDEXED, ref_id UNINDEXED, name, words, label, doc,
  tokenize='porter unicode61 remove_diacritics 2');
CREATE VIRTUAL TABLE kb_tri USING fts5(ref_kind UNINDEXED, ref_id UNINDEXED, name, label, doc, tokenize='trigram');
CREATE INDEX ix_prop_name ON object_property(name);
CREATE INDEX ix_ops_cap ON operation_applies(cap_id);
CREATE INDEX ix_cov_target ON tool_coverage(target_kind, target_id);
CREATE INDEX ix_opt_link ON task_option(link_kind, link_id);
CREATE INDEX ix_ref ON source_ref(entity, entity_id);
"""


def j(x):
    return json.dumps(x, sort_keys=True, ensure_ascii=False) if x not in (None, [], {}) else None


def s(x):
    if x is None:
        return None
    return x if isinstance(x, str) else json.dumps(x, ensure_ascii=False)


def write_db(out, created_by, edited_by, exposed, tprops, wiki_cmd, wiki_obj, input_hash):
    tmp = out + ".tmp"
    if os.path.exists(tmp):
        os.remove(tmp)
    con = sqlite3.connect(tmp)
    con.executescript(SCHEMA)
    ins = lambda t, row: con.execute("INSERT INTO %s(%s) VALUES(%s)" % (t, ",".join(row), ",".join("?" * len(row))),
                                     list(row.values()))
    fts = []
    # meta
    meta = {"layer": "current", "reference_db": "reference.sqlite (older/unverified how-it's-built material; banner per row)",
            "schema_version": SCHEMA_VERSION, "freecad_version": freecad_version(), "input_hash": input_hash,
            "generator": "kb/gen/build_knowledge.py", "verified_note": "all rows verified=0 (static source parse)",
            "addons": json.dumps(addon_versions(), sort_keys=True)}
    for k in sorted(meta):
        ins("meta", {"key": k, "value": meta[k]})
    # capability: tools
    for name, t in sorted(D.tools.items()):
        cid = "tool:" + name
        ex = (t["docs"] or {}).get("example")
        ins("capability", {"id": cid, "kind": "tool", "name": name, "workbench": "AIBridge", "origin": "aibridge",
                           "summary": t["summary"], "menu_text": None, "tooltip": None, "lang": "python",
                           "main_api": None, "main_type": None,
                           "api_calls_json": j(sorted({c[0] for c in t["facts"].calls if c[0] in D.api})[:30]),
                           "args_json": j({p["name"]: p["default"] for p in t["params"]}), "example": ex,
                           "mutates": t["mutates"], "doc_source": "source+tooldocs", "wiki_text": None,
                           "wiki_ref": None, "src_path": t["src_path"], "src_line": t["src_line"]})
        for i, p in enumerate(t["params"]):
            ins("parameter", {"cap_id": cid, "name": p["name"], "position": i, "type": None,
                              "default_value": p["default"], "required": 1 if p["required"] else 0,
                              "doc": (t["docs"] or {}).get(p["name"]), "maps_to_json": None,
                              "src_path": t["src_path"], "src_line": t["src_line"]})
        fts.append(("tool", cid, name, camel_words(name), t["summary"], " ".join(
            "%s: %s" % kv for kv in sorted((t["docs"] or {}).items()))))
    # capability: commands
    for name, c in sorted(D.commands.items()):
        cid = "cmd:" + name
        w = wiki_cmd.get(name)
        ins("capability", {"id": cid, "kind": "command", "name": name, "workbench": c["workbench"],
                           "origin": c["origin"], "summary": c.get("tooltip") or c.get("menu_text"),
                           "menu_text": c.get("menu_text"), "tooltip": c.get("tooltip"), "lang": c["lang"],
                           "main_api": c.get("main_api"), "main_type": c.get("main_type"),
                           "api_calls_json": j(c.get("api_calls")), "args_json": None,
                           "example": "Gui.runCommand('%s')" % name, "mutates": None,
                           "doc_source": "source" + ("+wiki" if w else ""), "wiki_text": w[0] if w else None,
                           "wiki_ref": "kb/cards/commands.jsonl:%d" % w[1] if w else None,
                           "src_path": c["src_path"], "src_line": c["src_line"]})
        fts.append(("command", cid, name, camel_words(name), " ".join(x for x in (c.get("menu_text"), c.get("tooltip")) if x),
                    w[0] if w else None))
    # api functions (also as capability kind=api)
    for fid, a in sorted(D.api.items()):
        ins("api_function", {"id": fid, "module": a["module"], "name": a["name"], "kind": a["kind"], "class": a["class"],
                             "workbench": a["workbench"], "signature": a["signature"], "params_json": j(a["params"]),
                             "doc": a["doc"], "creates_type": a.get("creates_type"),
                             "param_props_json": j(a.get("prop_map")), "alias_of": a.get("alias_of"),
                             "facade": a.get("facade", 0), "src_path": a["src_path"], "src_line": a["src_line"]})
        cid = "api:" + fid
        ins("capability", {"id": cid, "kind": "api", "name": fid, "workbench": a["workbench"], "origin": "core",
                           "summary": (a["doc"] or "").split("\n")[0][:200] or None, "menu_text": None, "tooltip": None,
                           "lang": "cpp" if a["kind"] == "cpp_module" else "python", "main_api": a.get("alias_of"),
                           "main_type": a.get("creates_type"), "api_calls_json": None,
                           "args_json": j({p["name"]: p["default"] for p in a["params"]}), "example": a["signature"],
                           "mutates": None, "doc_source": "source", "wiki_text": None, "wiki_ref": None,
                           "src_path": a["src_path"], "src_line": a["src_line"]})
        pm = a.get("prop_map") or {}
        for i, p in enumerate(a["params"]):
            ins("parameter", {"cap_id": cid, "name": p["name"], "position": i, "type": None,
                              "default_value": p["default"], "required": 1 if p["required"] else 0, "doc": None,
                              "maps_to_json": j(pm.get(p["name"].lstrip("*"))), "src_path": a["src_path"],
                              "src_line": a["src_line"]})
        fts.append(("api", cid, fid, camel_words(a["name"]), a["signature"], a["doc"]))
    # object types and properties
    api_creators = defaultdict(list)
    for fid, a in sorted(D.api.items()):
        if a.get("creates_type"):
            api_creators[a["creates_type"]].append(fid)
    cmd_creators = defaultdict(list)
    for name, c in sorted(D.commands.items()):
        if c.get("main_type"):
            cmd_creators[c["main_type"]].append(name)
    for tid, t in sorted(D.types.items()):
        props = tprops[tid]
        w = wiki_obj.get(tid)
        ins("object_type", {"id": tid, "kind": t["kind"], "name": t["name"], "workbench": t["workbench"],
                            "origin": t["origin"], "base_typeid": t.get("base_typeid"),
                            "parent_id": t.get("parent_id"), "parent_raw": t.get("_parent_raw"),
                            "proxy_class": t.get("proxy_class"), "proxy_type": t.get("proxy_type"),
                            "is_base": t.get("is_base", 0), "abstract": t.get("abstract", 0),
                            "own_props": len({p["name"] for p in t["_own"]}), "total_props": len(props),
                            "describe": t.get("describe"), "wiki_text": w[0] if w else None,
                            "created_by_api": j(api_creators.get(tid, [])[:10]),
                            "created_by_cmd": j(cmd_creators.get(tid, [])[:10]),
                            "tools_create_json": j(sorted(created_by.get(tid, ()))),
                            "tools_edit_json": j(sorted(edited_by.get(tid, ()))),
                            "tool_props_json": j(sorted(exposed.get(tid, ()))), "n_tool_props": len(exposed.get(tid, ())),
                            "src_path": t["src_path"], "src_line": t["src_line"]})
        fts.append(("object_type", tid, tid, camel_words(t["name"]), t.get("proxy_type"),
                    " ".join(x for x in (t.get("describe"), w[0] if w else None) if x)))
        for pname in sorted(props):
            p, din = props[pname]
            ins("object_property", {"type_id": tid, "name": pname, "prop_type": p.get("type"), "grp": p.get("group"),
                                    "doc": p.get("doc"), "default_value": s(p.get("default")),
                                    "enum_json": j(p.get("enum")), "defined_in": din,
                                    "inherited": 0 if din == tid else 1, "via": p.get("via"),
                                    "src_path": p["path"], "src_line": p["line"]})
            if din == tid:
                fts.append(("property", "%s.%s" % (tid, pname), pname, camel_words(pname), p.get("group"),
                            " ".join(x for x in (p.get("doc"), " ".join(p.get("enum") or [])) if x)))
    # operation_applies: tools create/edit, commands gui_create, api api_create
    toolmap = defaultdict(list)
    for r in D.coverage:
        if r["target_kind"] == "object_type":
            toolmap[(r["target_id"], r["tool"], r["relation"])].append(r)
    for (tid, tool, relation), rs in sorted(toolmap.items()):
        if tid == "*":
            ins("operation_applies", {"type_id": "*", "cap_id": "tool:" + tool, "op": "generic_edit",
                                      "via": rs[0]["evidence"], "properties_json": None,
                                      "src_path": rs[0]["src_path"], "src_line": rs[0]["src_line"]})
            continue
        f = D.tools[tool]["facts"]
        props = sorted(p for p in f.props if p in tprops.get(tid, {}) and p not in GENERIC_PROPS)
        ins("operation_applies", {"type_id": tid, "cap_id": "tool:" + tool,
                                  "op": "create" if relation == "creates" else "edit", "via": rs[0]["evidence"],
                                  "properties_json": j(props), "src_path": rs[0]["src_path"],
                                  "src_line": rs[0]["src_line"]})
    for tid, cmds in sorted(cmd_creators.items()):
        if tid not in D.types:
            continue
        for cn in cmds:
            c = D.commands[cn]
            ins("operation_applies", {"type_id": tid, "cap_id": "cmd:" + cn, "op": "gui_create",
                                      "via": c.get("main_api"), "properties_json": None,
                                      "src_path": c["src_path"], "src_line": c["src_line"]})
    for tid, fids in sorted(api_creators.items()):
        if tid not in D.types:
            continue
        for fid in fids:
            a = D.api[fid]
            ins("operation_applies", {"type_id": tid, "cap_id": "api:" + fid, "op": "api_create",
                                      "via": a["signature"], "properties_json": j(sorted({x for v in (a.get("prop_map") or {}).values() for x in v})),
                                      "src_path": a["src_path"], "src_line": a["src_line"]})
    # task options
    for i, o in enumerate(sorted(D.options, key=lambda o: (o["src_path"], o["src_line"], o["widget"])), 1):
        ins("task_option", {"id": i, "ui_file": o["ui_file"], "ui_kind": o["ui_kind"], "workbench": o["workbench"],
                            "origin": o["origin"], "dialog_title": o["dialog_title"], "widget": o["widget"],
                            "widget_class": o["widget_class"], "label": o["label"], "text": o["text"],
                            "tooltip": o["tooltip"], "items_json": j(o["items"]), "group_title": o["group_title"],
                            "suffix": o["suffix"], "min": s(o["min"]), "max": s(o["max"]), "pref_path": o["pref_path"],
                            "link_kind": o.get("link_kind"), "link_id": o.get("link_id"),
                            "link_method": o.get("link_method"), "loaded_by": o.get("loaded_by"),
                            "src_path": o["src_path"], "src_line": o["src_line"]})
        fts.append(("task_option", str(i), o["widget"], camel_words(o["widget"]),
                    " ".join(x for x in (o["label"], o["text"], o["dialog_title"]) if x),
                    " ".join(x for x in (o["tooltip"], " ".join(o["items"] or [])) if x)))
    # coverage
    for r in sorted(D.coverage, key=lambda r: (r["tool"], r["target_kind"], r["target_id"], r["relation"])):
        ins("tool_coverage", r)
    # refs
    for i, r in enumerate(sorted(set(D.refs)), 1):
        con.execute("INSERT INTO source_ref VALUES(?,?,?,?,?,?)", (i,) + r)
    for row in fts:
        k, rid, name, words, label, doc = row
        con.execute("INSERT INTO kb_fts(ref_kind,ref_id,name,words,label,doc) VALUES(?,?,?,?,?,?)",
                    (k, rid, name, words, label, doc))
        con.execute("INSERT INTO kb_tri(ref_kind,ref_id,name,label,doc) VALUES(?,?,?,?,?)",
                    (k, rid, name, label, doc))
    con.execute("INSERT INTO kb_fts(kb_fts) VALUES('optimize')")
    con.execute("INSERT INTO kb_tri(kb_tri) VALUES('optimize')")
    con.commit()
    con.execute("VACUUM")
    con.close()
    os.replace(tmp, out)


def freecad_version():
    p = os.path.join(FC, "src/Build/Version.h.cmake")
    try:
        cm = read(os.path.join(FC, "CMakeLists.txt"))
        v = [re.search(r"set\(PACKAGE_VERSION_%s\s+\"?(\d+)" % k, cm) for k in ("MAJOR", "MINOR", "PATCH")]
        if all(v):
            return ".".join(x.group(1) for x in v)
    except Exception:
        pass
    return "1.1.4"


def addon_versions():
    out = {}
    if not os.path.isdir(ADDONS):
        return out
    for d in sorted(os.listdir(ADDONS)):
        head = os.path.join(ADDONS, d, ".git", "HEAD")
        v = None
        if os.path.exists(head):
            h = open(head).read().strip()
            if h.startswith("ref:"):
                rp = os.path.join(ADDONS, d, ".git", h[5:])
                if os.path.exists(rp):
                    v = open(rp).read().strip()[:12]
                else:
                    pr = os.path.join(ADDONS, d, ".git", "packed-refs")
                    if os.path.exists(pr):
                        for l in open(pr):
                            if l.strip().endswith(h[5:]):
                                v = l.split()[0][:12]
            else:
                v = h[:12]
        out[d] = v
    return out


def input_digest(files):
    h = hashlib.sha256()
    for f in files:
        if not os.path.exists(f):   # e.g. raw/bridge_tools.json before the first tool dump
            h.update(("%s|missing\n" % rel(f)).encode())
            continue
        st = os.stat(f)
        h.update(("%s|%d|%d\n" % (rel(f), st.st_size, int(st.st_mtime))).encode())
    return h.hexdigest()[:16]


# ================================================================== 7. reference layer (kb/reference.sqlite)
# Older / unverified "how it's built" material, kept apart from the current layer. Every row carries a banner.
LIB = os.path.join(ROOT, "library")
WIKI = os.path.join(LIB, "github/FreeCAD__FreeCAD-documentation/wiki")
REF_OUT = os.path.join(KB, "reference.sqlite")
VERSION_YEAR = {"0.13": 2013, "0.14": 2014, "0.15": 2015, "0.16": 2016, "0.17": 2018, "0.18": 2019, "0.19": 2021,
                "0.20": 2022, "0.21": 2023, "0.22": 2024, "1.0": 2024, "1.1": 2025}
LEGACY_CMD = [("Path_", "renamed", "CAM_", "Path workbench became CAM in 1.0"),
              ("Fem_", "renamed", "FEM_", "FEM commands use the FEM_ prefix"),
              ("Arch_", "renamed", "BIM_", "Arch merged into BIM in 1.0"),
              ("Drawing_", "removed", None, "Drawing workbench removed in 1.0; use TechDraw"),
              ("Raytracing_", "removed", None, "Raytracing workbench removed in 1.0; use the Render add-on"),
              ("Ship_", "removed", None, "Ship workbench removed"),
              ("Image_", "removed", None, "Image workbench removed; use Std_ImageInsert / Std_ImageScale")]
LEGACY_MOD = {"PathScripts": ("renamed", "Path", "PathScripts.* moved to Path.* (CAM workbench, 0.21/1.0)"),
              "Drawing": ("removed", "TechDraw", "Drawing workbench removed in 1.0"),
              "Raytracing": ("removed", None, "Raytracing workbench removed in 1.0"),
              "Ship": ("removed", None, "Ship workbench removed"),
              "ArchPanel_old": ("removed", None, "")}
LEGACY_TYPE = {"Drawing": ("removed", "TechDraw", "Drawing workbench removed in 1.0; TechDraw::DrawPage etc."),
               "Raytracing": ("removed", None, "Raytracing workbench removed in 1.0")}
CMD_RX = re.compile(r"\b((?:Std|Part|PartDesign|Sketcher|Draft|Arch|BIM|TechDraw|FEM|Fem|CAM|Path|Mesh|Spreadsheet|"
                    r"Assembly|Surface|OpenSCAD|Drawing|Raytracing|Robot|Points|Inspection|Image|Ship|Measure|"
                    r"Material|Import|MeshPart)_[A-Z][A-Za-z0-9]+)\b")
CMD_SKIP = re.compile(r"(Workbench|Module|[Tt]utorial|Preferences|[Ss]cripting|API|Base|Snippets|Examples?)$")
TYPE_RX = re.compile(r"\b(Part|PartDesign|Sketcher|App|Fem|TechDraw|Drawing|Path|Mesh|Spreadsheet|Raytracing|Robot|"
                     r"Points|Assembly|Surface|Measure|Materials)::([A-Z]\w+)")
API_RX = re.compile(r"\b(Arch|Draft|Part|PartDesign|TechDraw|ObjectsFem|Fem|Path|CAM|Mesh|Sketcher|Spreadsheet|Import|"
                    r"Assembly|BOPTools)\.([A-Za-z_]\w*)\s*\(")
IMPORT_RX = re.compile(r"^\s*(?:from|import)\s+([A-Za-z_]\w*)", re.M)
BANNER_TAIL = ("commands and properties may differ in 1.1.4. Use this for HOW it's built; recheck each step against "
               "current functions (find/describe) and rebuild with current tools.")


class RefIndex:
    """Lookup of current 1.1.4 names (source layer + runtime command list) for linking reference mentions."""

    def __init__(self, tprops):
        self.cmds = set(D.commands)
        rt = os.path.join(KB, "raw/commands_raw.json")
        if os.path.exists(rt):
            self.cmds |= set(json.load(open(rt)).get("commands", {}))
        self.types = set(D.types)
        self.tprops = {k: set(v) for k, v in tprops.items()}
        self.api = set(D.api)
        self.api_cls = {"%s.%s" % (a["module"], a["class"]) for a in D.api.values() if a.get("class")}
        self.modnames = defaultdict(set)
        self.alias = {}          # (stem, name) -> (source stem, name) from "from x.y import name"
        self.modules = set()
        for pf in PYFILES:
            stem = os.path.splitext(os.path.basename(pf.path))[0]
            if stem == "__init__":
                stem = os.path.basename(os.path.dirname(pf.path))
            self.modules.add(stem)
            for n in pf.tree.body:
                if isinstance(n, (ast.FunctionDef, ast.ClassDef, ast.AsyncFunctionDef)):
                    self.modnames[stem].add(n.name)
                elif isinstance(n, ast.Assign):
                    for t in n.targets:
                        if isinstance(t, ast.Name):
                            self.modnames[stem].add(t.id)
                elif isinstance(n, ast.ImportFrom):
                    for a in n.names:
                        self.modnames[stem].add(a.asname or a.name)
                        if n.module:
                            self.alias.setdefault((stem, a.asname or a.name), (n.module.split(".")[-1], a.name))
        self.modules |= {a["module"].split(".")[0] for a in D.api.values()} | {
            "FreeCAD", "FreeCADGui", "Part", "Mesh", "Sketcher", "PartDesign", "TechDraw", "Fem", "Path", "Points",
            "Spreadsheet", "Import", "MeshPart", "Measure", "Materials", "Assembly"}
        self.cls_type = {}
        for t in D.types.values():
            if t.get("proxy_class"):
                self.cls_type[tuple(t["proxy_class"].rsplit(".", 1))] = t["id"]

    def command(self, c):
        if c in self.cmds:
            return "current", c, None
        for pre, st, new, note in LEGACY_CMD:
            if c.startswith(pre):
                if new and new + c[len(pre):] in self.cmds:
                    return "renamed", new + c[len(pre):], note
                if st == "removed":
                    return "removed", None, note
        return "not_found", None, None

    def otype(self, t):
        if t in self.types:
            return "current", t, None
        ns = t.split("::")[0]
        if ns in LEGACY_TYPE:
            st, new, note = LEGACY_TYPE[ns]
            return st, new, note
        return "not_found", None, None

    def api_call(self, root, name):
        full = "%s.%s" % (root, name)
        if full in self.api or full in self.api_cls or name in self.modnames.get(root, ()):
            return "current", full, None
        if root in LEGACY_MOD:
            st, new, note = LEGACY_MOD[root]
            return st, new, note
        return "not_found", None, None

    def module(self, m):
        if m in LEGACY_MOD:
            st, new, note = LEGACY_MOD[m]
            return st, new, note
        if m in self.modules:
            return "current", m, None
        return None

    def proxy(self, mod, cls):
        tid = self.cls_type.get((mod, cls))
        if tid:
            return "current", tid, None
        if cls in self.modnames.get(mod, ()):
            # legacy name still importable, e.g. Draft._Clone -> draftobjects.clone (old files keep loading)
            src = self.alias.get((mod, cls))
            for key in ([src, (src[0], src[1].lstrip("_"))] if src else []) + [(mod, cls.lstrip("_"))]:
                if key in self.cls_type:
                    return "current", self.cls_type[key], "legacy name %s.%s still loads" % (mod, cls)
            return "current", None, "%s.%s still importable" % (mod, cls)
        if mod in LEGACY_MOD:
            st, new, note = LEGACY_MOD[mod]
            return st, new, note
        return "not_found", None, None


def text_mentions(text, ix, links, with_api=True, with_imports=False):
    for m in CMD_RX.finditer(text):
        c = m.group(1)
        if CMD_SKIP.search(c):
            continue
        links.setdefault(("command", c), ix.command(c))
    for m in TYPE_RX.finditer(text):
        t = "%s::%s" % (m.group(1), m.group(2))
        links.setdefault(("object_type", t), ix.otype(t))
    if with_api:
        for m in API_RX.finditer(text):
            links.setdefault(("api", "%s.%s" % (m.group(1), m.group(2))), ix.api_call(m.group(1), m.group(2)))
    if with_imports:
        for m in IMPORT_RX.finditer(text):
            r = ix.module(m.group(1))
            if r:
                links.setdefault(("module", m.group(1)), r)


def ver_of(s):
    m = re.search(r"(\d+)\.(\d+)", s or "")
    if not m:
        return None, None
    v = "%d.%d" % (int(m.group(1)), int(m.group(2)))
    v2 = "%s.%02d" % (m.group(1), int(m.group(2))) if m.group(1) == "0" else v
    key = v2 if v2 in VERSION_YEAR else ("0.%d" % int(m.group(2)) if m.group(1) == "0" else v)
    return v, VERSION_YEAR.get(key) or VERSION_YEAR.get(v)


def ref_status(version, links, default):
    if any(st in ("removed", "renamed") for st, _, _ in links.values()):
        return "outdated"
    if version:
        try:
            maj, mi = [int(x) for x in version.split(".")[:2]]
            return "current" if (maj, mi) >= (1, 1) else "outdated"
        except ValueError:
            pass
    return default


def banner_for(kind, version, year, status, links, source):
    if kind == "model":
        head = "Reference model saved with FreeCAD %s%s" % (version, " (%d)" % year if year else "") if version else \
            "Reference model (FreeCAD version not recorded)"
    elif kind == "wiki_page":
        head = "Reference from the FreeCAD wiki (Markdown snapshot, written across versions 0.x-1.x, unverified)"
    elif kind == "card":
        head = "Reference card (old kb: wiki text + 1.1.4 runtime dump, unverified)"
    else:
        head = "Reference %s from %s (FreeCAD version unknown)" % (kind, source)
    b = "%s: %s" % (head, BANNER_TAIL)
    bad = sorted((k, v) for k, v in links.items() if v[0] in ("renamed", "removed"))
    if bad:
        parts = ["%s %s%s" % (k[1], "-> " + v[1] if v[0] == "renamed" and v[1] else v[0],
                              "" if v[0] == "renamed" else "") for k, v in bad[:5]]
        b += " Renamed/removed in 1.1.4: %s%s." % ("; ".join(parts), " ..." if len(bad) > 5 else "")
    return b


def fcstd_scan(path, ix):
    import zipfile
    import xml.etree.ElementTree as ET
    with zipfile.ZipFile(path) as z:
        if "Document.xml" not in z.namelist():
            raise ValueError("no Document.xml")
        root = ET.fromstring(z.read("Document.xml"))
    version = root.get("ProgramVersion") or ""
    created = None
    for p in root.findall("./Properties/Property"):
        if p.get("name") == "CreatedBy":
            sv = p.find("String")
            created = sv.get("value") if sv is not None else None
    types = {}
    for o in root.findall("./Objects/Object"):
        types[o.get("name")] = o.get("type")
    links = {}
    missing_props = defaultdict(set)
    present = 0
    for od in root.findall("./ObjectData/Object"):
        name = od.get("name")
        ctype = types.get(name)
        props = [p for p in od.findall("./Properties/Property")]
        tid = None
        for p in props:
            if p.get("name") == "Proxy":
                py = p.find("Python")
                if py is not None and py.get("module") and py.get("class"):
                    key = "%s.%s" % (py.get("module"), py.get("class"))
                    r = ix.proxy(py.get("module"), py.get("class"))
                    links.setdefault(("proxy_class", key), r)
                    if r[0] in ("current", "renamed") and r[1] in ix.types:
                        tid = r[1]
        if ctype:
            r = ix.otype(ctype)
            links.setdefault(("object_type", ctype), r)
            if tid is None and r[0] == "current":
                tid = ctype
        if tid and tid in ix.tprops:
            have = ix.tprops[tid]
            for p in props:
                pn = p.get("name")
                if pn in have:
                    present += 1
                elif pn and not pn.startswith("_"):
                    missing_props[tid].add(pn)
    for tid, ps in missing_props.items():
        for pn in sorted(ps)[:15]:
            links.setdefault(("property", "%s.%s" % (tid, pn)),
                             ("not_found", tid, "property not defined for %s in 1.1.4 source (may be dynamic)" % tid))
    return version, created, len(types), links, present


def licence_map():
    out = {}
    p = os.path.join(LIB, "github/github_candidates.json")
    if os.path.exists(p):
        for r in json.load(open(p)):
            lp = r.get("local_path")
            if lp:
                out[os.path.basename(lp.rstrip("/"))] = r.get("licence")
    out["freecad-library"] = "CC-BY-3.0"
    return out


def build_reference(tprops, out=REF_OUT):
    t0 = time.time()
    ix = RefIndex(tprops)
    items, alllinks, fts = [], [], []
    lic = licence_map()
    gaps = defaultdict(list)

    def add(item, links, body):
        item["status"] = ref_status(item.get("saved_with_version") if item["kind"] == "model" else None, links,
                                    item.pop("_default_status"))
        item["banner"] = banner_for(item["kind"], item.get("saved_with_version"), item.get("version_year"),
                                    item["status"], links, item["source"])
        cnt = defaultdict(int)
        for k, v in links.items():
            cnt[v[0]] += 1
            alllinks.append((item["id"], k[1], k[0], v[0], v[1], v[2]))
        item.update({"n_current": cnt["current"], "n_renamed": cnt["renamed"], "n_removed": cnt["removed"],
                     "n_not_found": cnt["not_found"]})
        items.append(item)
        fts.append((item["id"], item["title"], body))

    # 1. old kb cards
    for f in sorted(os.listdir(os.path.join(KB, "cards"))):
        if not f.endswith(".jsonl"):
            continue
        for i, l in enumerate(open(os.path.join(KB, "cards", f)), 1):
            r = json.loads(l)
            body = " ".join(str(r.get(k) or "") for k in ("title", "what", "when_to_use", "python", "fix"))
            links = {}
            cid = r.get("id", "")
            if cid.startswith("cmd:"):
                links[("command", cid[4:])] = ix.command(cid[4:])
            elif cid.startswith("obj:"):
                t = cid[4:].replace(".", "::", 1)
                links[("object_type", t)] = ix.otype(t) if t in ix.types else ("not_found", None, "card key, not a type id")
            elif cid.startswith("tool:"):
                links[("tool", cid[5:])] = ("current", cid[5:], None) if cid[5:] in D.tools else ("removed", None, "tool gone")
            text_mentions(body, ix, links)
            add({"id": "card:%s:%d" % (f[:-6], i), "kind": "card", "source": "kb/cards/" + f, "title": r.get("title") or cid,
                 "lang": "en", "path": "kb/cards/%s:%d" % (f, i), "saved_with_version": "1.1.4 (runtime dump) + wiki",
                 "version_year": None, "licence": None, "created_by": None, "n_objects": None,
                 "excerpt": clip(r.get("what") or "", 600), "_default_status": "unverified"}, links, clip(body, 6000))
    # 2. wiki pages
    if os.path.isdir(WIKI):
        for path in walk_files(WIKI, {".md"}, {"images"}):
            relp = os.path.relpath(path, WIKI)
            lang = "en"
            parts = relp.split(os.sep)
            if parts[0] == "translations":
                lang = parts[1] if len(parts) > 2 else "?"
            text = read(path)
            stem = os.path.splitext(os.path.basename(path))[0]
            title = stem.replace("_", " ")
            m = re.search(r"^#\s+(.+)$", text, re.M)
            if m:
                title = m.group(1).strip()
            links = {}
            c = stem.split("/")[-1]
            if CMD_RX.fullmatch(c) and not CMD_SKIP.search(c):
                links[("command", c)] = ix.command(c)
            text_mentions(text[:20000], ix, links)
            vers = re.findall(r"version (\d+\.\d+)", text)
            body = re.sub(r"<[^>]+>", " ", text)
            add({"id": "wiki:%s" % relp[:-3], "kind": "wiki_page", "source": "FreeCAD-documentation wiki (CC0)",
                 "title": title, "lang": lang, "path": "library/github/FreeCAD__FreeCAD-documentation/wiki/" + relp,
                 "saved_with_version": ("mentions " + ",".join(sorted(set(vers), key=lambda v: [int(x) for x in v.split(".")])[-3:])) if vers else None,
                 "version_year": None, "licence": "CC0-1.0", "created_by": None, "n_objects": None,
                 "excerpt": clip(re.sub(r"\s+", " ", re.sub(r"^---.*?---", "", body, flags=re.S)), 600),
                 "_default_status": "unverified"}, links, clip(body, 8000 if lang == "en" else 1500))
    # 3. models, macros, scripts in the library
    for path in walk_files(LIB, {".FCStd", ".FCMacro", ".py"}, {"tools", "polyhaven", "ambientcg", ".git"}):
        relp = os.path.relpath(path, LIB)
        top = relp.split(os.sep)[1] if relp.startswith("github" + os.sep) else relp.split(os.sep)[0]
        if relp.startswith("github/FreeCAD__FreeCAD-documentation"):
            continue
        ext = os.path.splitext(path)[1]
        if ext == ".FCStd":
            try:
                version, created, nobj, links, present = fcstd_scan(path, ix)
            except Exception as e:  # noqa
                gaps["fcstd_unreadable"].append("%s (%s)" % (relp, type(e).__name__))
                continue
            v, y = ver_of(version)
            add({"id": "model:" + relp, "kind": "model", "source": top, "title": os.path.basename(path)[:-6],
                 "lang": None, "path": "library/" + relp, "saved_with_version": v, "program_version": version,
                 "version_year": y, "licence": lic.get(top), "created_by": created, "n_objects": nobj,
                 "excerpt": "%d objects; %d saved properties match 1.1.4 types" % (nobj, present),
                 "_default_status": "unknown"}, links, " ".join(sorted({k[1] for k in links})))
        else:
            try:
                if os.path.getsize(path) > 2000000:
                    gaps["script_too_large"].append(relp)
                    continue
                text = read(path)
            except Exception as e:  # noqa
                gaps["script_unreadable"].append(relp)
                continue
            if ext == ".py" and "FreeCAD" not in text and "Part." not in text and "import Part" not in text:
                D.counts["ref_py_skipped_not_freecad"] += 1
                continue
            links = {}
            text_mentions(text, ix, links, with_api=True, with_imports=True)
            kind = "macro" if ext == ".FCMacro" else "script"
            mver = re.search(r"__(?:FreeCAD|FC)?[Vv]ersion__\s*=\s*['\"]([^'\"]+)", text) or re.search(
                r"__Version__\s*=\s*['\"]([^'\"]+)", text)
            fcmin = re.search(r"__FreeCADVersion__\s*=\s*['\"]([^'\"]+)", text)
            v, y = ver_of(fcmin.group(1)) if fcmin else (None, None)
            add({"id": "%s:%s" % (kind, relp), "kind": kind, "source": top, "title": os.path.basename(path),
                 "lang": None, "path": "library/" + relp, "saved_with_version": v, "version_year": y,
                 "licence": lic.get(top), "created_by": None, "n_objects": None,
                 "excerpt": clip(text, 600), "_default_status": "unknown"}, links, clip(text, 6000))
    # write
    tmp = out + ".tmp"
    if os.path.exists(tmp):
        os.remove(tmp)
    con = sqlite3.connect(tmp)
    con.executescript("""
CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE ref_item(
  id TEXT PRIMARY KEY, layer TEXT NOT NULL DEFAULT 'reference' CHECK(layer='reference'),
  kind TEXT NOT NULL CHECK(kind IN ('card','wiki_page','model','macro','script')), source TEXT NOT NULL, title TEXT,
  lang TEXT, path TEXT, saved_with_version TEXT, program_version TEXT, version_year INTEGER,
  status TEXT NOT NULL CHECK(status IN ('current','outdated','unknown','unverified')),
  banner TEXT NOT NULL CHECK(length(banner) >= 40), licence TEXT, created_by TEXT, n_objects INTEGER,
  n_current INTEGER, n_renamed INTEGER, n_removed INTEGER, n_not_found INTEGER, excerpt TEXT);
CREATE TABLE ref_link(
  ref_id TEXT, mention TEXT, mention_kind TEXT, link_status TEXT NOT NULL
  CHECK(link_status IN ('current','renamed','removed','not_found')), current_id TEXT, note TEXT,
  PRIMARY KEY(ref_id, mention_kind, mention));
CREATE VIRTUAL TABLE ref_fts USING fts5(ref_id UNINDEXED, title, body, tokenize='porter unicode61 remove_diacritics 2');
CREATE VIRTUAL TABLE ref_tri USING fts5(ref_id UNINDEXED, title, tokenize='trigram');
CREATE INDEX ix_ref_kind ON ref_item(kind, status);
CREATE INDEX ix_link_cur ON ref_link(current_id);
-- the only sanctioned way to read reference rows: banner always included, layer always 'reference'
CREATE VIEW ref_result AS SELECT id, layer, kind, status, saved_with_version, banner, title, path, excerpt, licence
  FROM ref_item;
""")
    meta = {"layer": "reference", "schema_version": SCHEMA_VERSION, "generator": "kb/gen/build_knowledge.py",
            "current_layer": "knowledge.sqlite (FreeCAD 1.1.4 source; authoritative)",
            "retrieval_rule": "Query via ref_result (banner always returned); never merge into current capability "
                              "results without the banner. Example: SELECT r.* FROM ref_fts f JOIN ref_result r "
                              "ON r.id=f.ref_id WHERE ref_fts MATCH ? ORDER BY bm25(ref_fts) LIMIT 5"}
    for k in sorted(meta):
        con.execute("INSERT INTO meta VALUES(?,?)", (k, meta[k]))
    cols = ["id", "kind", "source", "title", "lang", "path", "saved_with_version", "program_version", "version_year",
            "status", "banner", "licence", "created_by", "n_objects", "n_current", "n_renamed", "n_removed",
            "n_not_found", "excerpt"]
    for it in sorted(items, key=lambda x: x["id"]):
        con.execute("INSERT INTO ref_item(%s) VALUES(%s)" % (",".join(cols), ",".join("?" * len(cols))),
                    [it.get(c) for c in cols])
    for row in sorted(set(alllinks)):
        con.execute("INSERT OR IGNORE INTO ref_link VALUES(?,?,?,?,?,?)", row)
    for rid, title, body in sorted(fts):
        con.execute("INSERT INTO ref_fts(ref_id,title,body) VALUES(?,?,?)", (rid, title, body))
        con.execute("INSERT INTO ref_tri(ref_id,title) VALUES(?,?)", (rid, title))
    con.execute("INSERT INTO ref_fts(ref_fts) VALUES('optimize')")
    con.execute("INSERT INTO ref_tri(ref_tri) VALUES('optimize')")
    con.commit()
    con.execute("VACUUM")
    con.close()
    os.replace(tmp, out)
    D.counts["sec_reference"] = round(time.time() - t0, 1)
    for k, v in gaps.items():
        D.gaps["ref_" + k] = v

# ================================================================== 8. coverage report
REPORT = os.path.join(ROOT, "analysis/knowledge_coverage.md")


def md_table(head, rows):
    out = ["| " + " | ".join(head) + " |", "|" + "|".join("---" for _ in head) + "|"]
    for r in rows:
        out.append("| " + " | ".join("" if x is None else str(x).replace("|", "\\|") for x in r) + " |")
    return "\n".join(out)


def runtime_compare(con, data):
    """[(type, runtime n, source n, missing names, enum mismatches)] for {type_id: {prop: {type, enum}}}."""
    rows = []
    for tid, props in sorted(data.items()):
        if not isinstance(props, dict):
            continue
        mine = {r[0]: r for r in con.execute("SELECT name, prop_type, enum_json FROM object_property WHERE type_id=?", (tid,))}
        miss = sorted(set(props) - set(mine))
        extra = sorted(set(mine) - set(props))
        em = sorted(n for n in set(props) & set(mine) if props[n].get("enum") is not None and
                    (json.loads(mine[n][2]) if mine[n][2] else None) != props[n]["enum"])
        tm = sorted(n for n in set(props) & set(mine) if props[n].get("type") and mine[n][1] and props[n]["type"] != mine[n][1])
        rows.append((tid, len(props), len(mine), miss, extra, tm, em))
    return rows


def write_report(kdb=OUT, rdb=REF_OUT, path=REPORT):
    con = sqlite3.connect(kdb)
    q = lambda sql, *a: con.execute(sql, a).fetchall()
    L = ["# Knowledge DB coverage (phase 2a)", "",
         "Generated by `aibridge/kb/gen/build_knowledge.py` from FreeCAD %s source, the installed add-ons and the fcad tool "
         "code. Static parse only; every row has file:line provenance and `verified=0` (execution checks come later)." %
         q("SELECT value FROM meta WHERE key='freecad_version'")[0][0], "",
         "Rebuild: `~/workarea/ai-cad/apps/FreeCAD-dev.app/Contents/Resources/bin/python -I aibridge/kb/gen/build_knowledge.py` "
         "(needs Python >= 3.10 for FreeCAD's `match` statements; FreeCAD's bundled interpreter has FTS5 + trigram). "
         "Same inputs give byte-identical DB files.", "",
         "Two layers, two files: **current** `kb/knowledge.sqlite` (FreeCAD 1.1.4 source; the AI builds only with this) and "
         "**reference** `kb/reference.sqlite` (old cards, wiki, old models, macros; every row carries a banner).", ""]
    L += ["## Row counts (current layer)", ""]
    rows = []
    for t in ("capability", "parameter", "object_type", "object_property", "operation_applies", "task_option",
              "api_function", "tool_coverage", "source_ref", "kb_fts", "kb_tri"):
        rows.append((t, q("SELECT count(*) FROM %s" % t)[0][0]))
    L += [md_table(["table", "rows"], rows), ""]
    L += [md_table(["capability kind", "rows"], q("SELECT kind, count(*) FROM capability GROUP BY kind ORDER BY kind")), "",
          md_table(["object_type kind", "rows"], q("SELECT kind, count(*) FROM object_type GROUP BY kind ORDER BY kind")), "",
          md_table(["api_function kind", "rows"], q("SELECT kind, count(*) FROM api_function GROUP BY kind ORDER BY kind")), ""]
    # headline
    n_types = q("SELECT count(*) FROM object_type WHERE is_base=0 AND abstract=0")[0][0]
    n_create = q("SELECT count(*) FROM object_type WHERE tools_create_json IS NOT NULL")[0][0]
    n_edit = q("SELECT count(*) FROM object_type WHERE tools_edit_json IS NOT NULL")[0][0]
    n_cne = q("SELECT count(*) FROM object_type WHERE tools_create_json IS NOT NULL AND tools_edit_json IS NULL")[0][0]
    n_cmd = q("SELECT count(*) FROM capability WHERE kind='command'")[0][0]
    n_cmd_cov = q("SELECT count(DISTINCT target_id) FROM tool_coverage WHERE target_kind='command'")[0][0]
    generic = [r[0] for r in q("SELECT DISTINCT tool FROM tool_coverage WHERE relation='generic_edit' ORDER BY tool")]
    L += ["## Headline", "",
          "- Object types (concrete, not a base class): %d. Our tools **create** %d of them and have a **dedicated edit** "
          "path for %d; %d are created but not editable except through a generic setter." % (n_types, n_create, n_edit, n_cne),
          "- Generic property setters (any property on any type, no type knowledge): %d tools (%s)." % (
              len(generic), ", ".join(generic[:12]) + (" ..." if len(generic) > 12 else "")),
          "- GUI commands: %d from source; %d are covered by a tool (runs it, calls the same make function, or creates the "
          "same object type)." % (n_cmd, n_cmd_cov),
          "- Properties: %d own (declared by the type itself), %d with inheritance resolved." % (
              q("SELECT count(*) FROM object_property WHERE inherited=0")[0][0],
              q("SELECT count(*) FROM object_property")[0][0]), ""]
    # per workbench
    wbs = q("""SELECT w, sum(c), sum(t), sum(tc), sum(p), sum(cr), sum(ed), sum(o) FROM (
          SELECT workbench w, count(*) c, 0 t, 0 tc, 0 p, 0 cr, 0 ed, 0 o FROM capability WHERE kind='command' GROUP BY workbench
          UNION ALL SELECT workbench, 0, count(*), sum(is_base=0 AND abstract=0), sum(own_props),
                 sum(tools_create_json IS NOT NULL), sum(tools_edit_json IS NOT NULL), 0 FROM object_type GROUP BY workbench
          UNION ALL SELECT workbench, 0,0,0,0,0,0, count(*) FROM task_option GROUP BY workbench)
          GROUP BY w ORDER BY sum(c)+sum(t) DESC""")
    origin = dict(q("SELECT workbench, origin FROM object_type UNION SELECT workbench, origin FROM capability WHERE kind='command'"))
    L += ["## Per workbench", "",
          "commands = GUI commands found in source; types = object types (concrete in brackets); own props = properties the "
          "types declare themselves; create/edit = types our tools create / edit with a dedicated tool; options = .ui widgets.", ""]
    L += [md_table(["workbench", "origin", "commands", "types (concrete)", "own props", "tools create", "tools edit", "task options"],
                   [(w, origin.get(w, ""), c, "%d (%d)" % (t, tc or 0), p or 0, cr or 0, ed or 0, o) for w, c, t, tc, p, cr, ed, o in wbs]), ""]
    # top 30 created but not edited
    top = q("""SELECT id, workbench, own_props, total_props, n_tool_props, tool_props_json, tools_create_json FROM object_type
               WHERE tools_create_json IS NOT NULL AND tools_edit_json IS NULL
               ORDER BY own_props DESC, id LIMIT 30""")
    L += ["## Top 30 object types our tools create but cannot edit (by own property count)", "",
          "own = declared by the type; total = with inherited/base/extension properties; set by tools = properties any of "
          "our tools sets for this type (at creation, through make-function arguments, or later). Everything else is "
          "reachable only through `set_prop`.", ""]
    L += [md_table(["type", "workbench", "own props", "total", "set by tools", "which", "created by"],
                   [(t, w, o, tot, n, ", ".join(json.loads(pj) if pj else [])[:120], ", ".join(json.loads(cj))[:80])
                    for t, w, o, tot, n, pj, cj in top]), ""]
    ed = q("""SELECT id, own_props, n_tool_props, tools_edit_json FROM object_type WHERE tools_edit_json IS NOT NULL
              ORDER BY own_props DESC LIMIT 25""")
    L += ["## Types with a dedicated edit tool", "",
          md_table(["type", "own props", "set by tools", "edit tools"],
                   [(t, o, n, ", ".join(json.loads(e))[:100]) for t, o, n, e in ed]), ""]
    # cross-check
    L += ["## Cross-check against runtime (no new FreeCAD runs needed for the first table)", ""]
    rawp = os.path.join(KB, "raw/objects.jsonl")
    data = {}
    if os.path.exists(rawp):
        types = {r[0] for r in q("SELECT id FROM object_type")}
        bycls = defaultdict(list)
        for tid, pc in q("SELECT id, proxy_class FROM object_type WHERE proxy_class IS NOT NULL"):
            bycls[pc.split(".")[-1]].append(tid)
        for l in open(rawp):
            r = json.loads(l)
            v = r.get("val")
            if "key" not in r or not isinstance(v, dict) or "props" not in v:
                continue
            pref = r["key"].split(".")[0]
            proxy = None if v.get("proxy") in (None, "NoneType") else v["proxy"]
            cand = None
            if proxy:
                c = [t for t in bycls.get(proxy, []) if t.startswith(pref)] or bycls.get(proxy, [])
                cand = c[0] if c else None
            elif v.get("typeid") in types:
                cand = v["typeid"]
            if cand and cand not in data:
                data[cand] = {p["name"]: {"type": p["type"], "enum": p.get("enum")} for p in v["props"]}
        rc = runtime_compare(con, data)
        rt_n = sum(r[1] for r in rc)
        miss_n = sum(len(r[3]) for r in rc)
        full = sum(1 for r in rc if not r[3])
        L += ["`kb/raw/objects.jsonl` (an earlier headless introspection of %d object types incl. add-ons): %d runtime "
              "properties, %d (%.1f%%) found by the source parse; %d types match completely." % (
                  len(rc), rt_n, rt_n - miss_n, 100.0 * (rt_n - miss_n) / max(rt_n, 1), full), ""]
        mc = defaultdict(int)
        for r in rc:
            for n in r[3]:
                mc[n] += 1
        L += ["Most frequent missing names: " + ", ".join("%s (%d)" % kv for kv in sorted(mc.items(), key=lambda kv: (-kv[1], kv[0]))[:20]), ""]
    rp = os.path.join(KB, "gen/runtime_check_5types.json")
    if os.path.exists(rp):
        rc = runtime_compare(con, json.load(open(rp)))
        L += ["Fresh `freecadcmd` run (`gen/runtime_check_5types.py`, one short run under the lock):", "",
              md_table(["type", "runtime props", "source props", "missing in source", "extra in source", "type mismatch", "enum mismatch"],
                       [(t, a, b, ", ".join(m) or "-", ", ".join(x) or "-", ", ".join(tm) or "-", ", ".join(e) or "-")
                        for t, a, b, m, x, tm, e in rc]), ""]
    # gaps
    L += ["## Extraction gaps", "",
          "- IFC attributes (`GlobalId`, `ObjectType`, `PredefinedType`, ...) and the `IfcType` enum are added from the IFC "
          "schema at runtime (ArchIFC), not by literal `addProperty` calls; they are not in the source parse.",
          "- App::Link properties come from `LINK_PARAMS` macro tables, not `ADD_PROPERTY`; Link/array types miss them.",
          "- Enum lists built in code (Attacher `EngineEnums`, `eMapModeStrings`) are not static arrays; %d C++ enum "
          "properties are switched to another list at runtime (first list in the constructor is stored)." % D.counts.get("cpp_enum_switched_at_runtime", 0),
          "- C++ commands whose `activated()` only opens a task dialog (%d): the created type lives in the dialog's "
          "accept(), so `main_type` is empty." % D.counts.get("cpp_cmd_opens_task_dialog_only", 0),
          "- Commands registered with computed names (loops, factories: Lattice2, Fasteners, CAM operations, Gridfinity) "
          "are not found; Render and ACADFeel commands exist at runtime but their code is not in the scanned trees.", ""]
    rt = os.path.join(KB, "raw/commands_raw.json")
    if os.path.exists(rt):
        rtc = set(json.load(open(rt)).get("commands", {}))
        mine = {r[0] for r in q("SELECT name FROM capability WHERE kind='command'")}
        L += ["- Commands: %d of %d runtime commands (earlier GUI dump) are found in source; %d source commands are not in "
              "that dump (test/template/legacy ones)." % (len(rtc & mine), len(rtc), len(mine - rtc)), ""]
    L += [md_table(["gap", "count", "examples"],
                   [(k, len(v), "; ".join(map(str, v[:3]))) for k, v in sorted(D.gaps.items())]), ""]
    con.close()
    # reference layer
    if os.path.exists(rdb):
        r = sqlite3.connect(rdb)
        rq = lambda sql: r.execute(sql).fetchall()
        L += ["## Reference layer (`kb/reference.sqlite`)", "",
              "Older or unverified how-it's-built material, kept out of the current tables. Every `ref_item` row has "
              "`source`, `saved_with_version`, `status` (current / outdated / unknown / unverified) and a mandatory "
              "`banner`; read it through the `ref_result` view so the banner always comes back. `ref_link` ties each "
              "mention (command, object type, proxy class, API call, module, saved property) to the current capability "
              "or marks it renamed / removed / not found in 1.1.4.", "",
              "Status rules: models saved with >= 1.1 are `current`, older ones `outdated`, no version `unknown`; wiki "
              "pages and old cards are `unverified`; any row that mentions something renamed or removed in 1.1.4 is "
              "`outdated`. Nothing is dropped for being old.", "",
              md_table(["kind", "status", "rows"], rq("SELECT kind, status, count(*) FROM ref_item GROUP BY 1,2 ORDER BY 1,2")), "",
              md_table(["models: saved with", "rows"], rq("SELECT coalesce(saved_with_version,'?'), count(*) FROM ref_item "
                                                          "WHERE kind='model' GROUP BY 1 ORDER BY 2 DESC LIMIT 14")), "",
              md_table(["mention kind", "link status", "rows"], rq("SELECT mention_kind, link_status, count(*) FROM ref_link GROUP BY 1,2 ORDER BY 1,2")), "",
              "Most frequent renamed/removed mentions:", "",
              md_table(["mention", "status", "now", "items"], rq(
                  "SELECT mention, link_status, coalesce(current_id, note), count(*) FROM ref_link WHERE link_status IN "
                  "('renamed','removed') GROUP BY mention ORDER BY 4 DESC, 1 LIMIT 15")), "",
              "Example banner: " + (rq("SELECT banner FROM ref_item WHERE kind='model' AND saved_with_version='0.15' LIMIT 1") or [("",)])[0][0], ""]
        r.close()
    L += ["## Build time", "", "Last build: %.0f s total (C++ %.0f s, Python %.0f s, .ui %.0f s, tools %.0f s, write %.0f s, "
          "reference layer %.0f s)." % tuple(D.counts.get(k, 0) for k in ("sec_total", "sec_cpp", "sec_python", "sec_ui",
                                                                           "sec_tools", "sec_write", "sec_reference")), ""]
    with open(path, "w") as f:
        f.write("\n".join(L))

# ================================================================== main
def side_files(out):
    """(is the live build, reference db, run summary) for a build written to out, however the live path is spelled."""
    if os.path.realpath(out) == os.path.realpath(OUT):
        return True, REF_OUT, os.path.join(KB, "gen/build_knowledge.last.json")
    stem = os.path.splitext(out)[0]
    return False, stem + ".reference.sqlite", stem + ".last.json"


def main():
    out = OUT
    if "--out" in sys.argv:
        out = sys.argv[sys.argv.index("--out") + 1]
    live, ref_out, last_json = side_files(out)
    if sys.version_info < (3, 10):
        sys.exit("needs Python >= 3.10 (FreeCAD source uses match statements); run with FreeCAD's bin/python")
    t0 = time.time()
    src_dirs = [os.path.join(SRC, d) for d in sorted(os.listdir(SRC))
                if os.path.isdir(os.path.join(SRC, d)) and d not in SKIP_SRC_DIRS]
    py, cpp, hdr, ui = [], [], [], []
    for d in src_dirs:
        for f in walk_files(d, {".py", ".cpp", ".h", ".ui"}, SKIP_SRC_DIRS):
            ext = os.path.splitext(f)[1]
            {".py": py, ".cpp": cpp, ".h": hdr, ".ui": ui}[ext].append(f)
    apy, aui = [], []
    if os.path.isdir(ADDONS):
        for f in walk_files(ADDONS, {".py", ".ui"}):
            (apy if f.endswith(".py") else aui).append(f)
    py_scan = [f for f in py if not is_test_path(f)] + [f for f in apy if not is_test_path(f)]
    tool_files = walk_files(PKG, {".py"})
    D.counts.update({"files_py_core": len(py), "files_cpp": len(cpp), "files_h": len(hdr), "files_ui_core": len(ui),
                     "files_py_addon": len(apy), "files_ui_addon": len(aui), "files_py_scanned": len(py_scan)})
    input_hash = input_digest(sorted(py + cpp + hdr + ui + apy + aui + tool_files +
                                     [os.path.join(KB, "raw/bridge_tools.json")]))
    t = time.time()
    scan_headers(hdr)
    scan_cpp(cpp)
    finish_cpp_types()
    D.counts["sec_cpp"] = round(time.time() - t, 1)
    t = time.time()
    scan_python(py_scan)
    build_python_types()
    scan_python_commands()
    scan_python_api()
    scan_cpp_api(cpp)
    index_creators()
    scan_pyi_api()
    D.counts["sec_python"] = round(time.time() - t, 1)
    # command -> created type
    for c in D.commands.values():
        mt = None
        api = c.get("main_api")
        if api:
            m = re.match(r"^([\w.]+)\(", api + "(")
            a = D.api.get(m.group(1)) if m else None
            if a is None and m:
                last = m.group(1).split(".")
                for k in (".".join(last[-2:]),):
                    a = D.api.get(k)
            if a and a.get("creates_type"):
                mt = a["creates_type"]
        if not mt:
            for ty in c.get("add_types") or []:
                if ty in D.types and "Python" not in ty:
                    mt = ty
                    break
        if not mt and c.get("proxy_types"):
            mt = c["proxy_types"][0]
        if not mt:
            for full in c.get("api_calls") or []:
                a = D.api.get(full)
                if a and a.get("creates_type"):
                    mt = a["creates_type"]
                    break
        c["main_type"] = mt
    t = time.time()
    scan_ui(ui + aui)
    link_ui(cpp, None)
    D.counts["sec_ui"] = round(time.time() - t, 1)
    t = time.time()
    scan_tools()
    created_by, edited_by, exposed, tprops = coverage()
    D.counts["sec_tools"] = round(time.time() - t, 1)
    wiki_cmd, wiki_obj = load_cards()
    t = time.time()
    write_db(out, created_by, edited_by, exposed, tprops, wiki_cmd, wiki_obj, input_hash)
    D.counts["sec_write"] = round(time.time() - t, 1)
    if "--skip-reference" not in sys.argv:   # with --out the reference layer goes next to it, never over the live one
        build_reference(tprops, ref_out)
    D.counts["sec_total"] = round(time.time() - t0, 1)
    if live:
        write_report()
    D.counts["sec_total"] = round(time.time() - t0, 1)
    gaps = {k: (len(v), v[:15]) for k, v in sorted(D.gaps.items())}
    with open(last_json, "w") as f:
        json.dump({"counts": dict(sorted(D.counts.items())), "gaps": gaps}, f, indent=1, sort_keys=True)
    print(json.dumps(dict(sorted(D.counts.items()))))
    for k, (n, ex) in gaps.items():
        print("gap %-40s %5d  e.g. %s" % (k, n, "; ".join(map(str, ex[:2]))))
    print("wrote", out, "in %.1fs" % (time.time() - t0))


if __name__ == "__main__":
    main()
