"""What the chat hands the AI up front, so it doesn't spend model round trips on `fcad state`, `tools` and `help`:
the tool list (in the cached system prompt) and, per message, the model state plus the knowledge base's best tools
and recipes for what the user asked. `call(tool, args)` reaches the bridge (in-process in FreeCAD, a socket outside)."""
import importlib.util
import json
import math
import os
import re

_kb = None


_kbs = None


def kbsql():
    """Hybrid search over knowledge.sqlite (kb/kbsql.py); measured better than pick_tools on the chat eval set."""
    global _kbs
    if _kbs is None:
        here = os.path.dirname(os.path.realpath(__file__))
        d = os.environ.get("AIBRIDGE_KB") or os.path.normpath(os.path.join(here, "..", "..", "kb"))
        spec = importlib.util.spec_from_file_location("aibridge_kbsql", os.path.join(d, "kbsql.py"))
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        _kbs = m
    return _kbs


def _kbmod():
    global _kb
    if _kb is None:
        here = os.path.dirname(os.path.realpath(__file__))
        d = os.environ.get("AIBRIDGE_KB") or os.path.normpath(os.path.join(here, "..", "..", "kb"))
        spec = importlib.util.spec_from_file_location("aibridge_kb_brief", os.path.join(d, "kb.py"))
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        m.HERE = d
        _kb = m
    return _kb


def tool_list(call):
    tools = call("tools", {}).get("tools") or {}
    return "\n".join("%s(%s) - %s" % (n, ",".join(t["args"]), _first(t["summary"])) for n, t in sorted(tools.items()))


def _first(s, n=120):
    """First clause of a tool summary: the list is ~10k tokens instead of ~24k; `fcad help` has the rest."""
    s = re.split(r"(?<=[a-z0-9)])[:;.] ", s)[0]
    return s if len(s) <= n else s[:n].rsplit(" ", 1)[0] + "..."


_STOP = set("a an the of in on at to for and or with me my is it be by as from into this that some give make draw put add need want please can you i we do does how what are about all each per".split())
# query word -> tool names it points at (besides matching a tool-name token)
_SYN = {"desk": "furniture", "chair": "furniture", "sofa": "furniture", "couch": "furniture", "bed": "furniture",
        "table": "furniture", "wardrobe": "furniture", "shelf": "furniture", "boq": "takeoff", "quantities": "takeoff",
        "quantity": "takeoff", "bom": "takeoff", "estimate": "takeoff", "cost": "takeoff", "stress": "fem_static",
        "load": "fem_static", "deflection": "fem_static", "bracket": "hole", "bolt": "fastener", "screw": "fastener",
        "m6": "hole", "m4": "hole", "m5": "hole", "m8": "hole", "drill": "hole", "led": "schematic",
        "resistor": "schematic", "circuit": "schematic", "capacitor": "schematic", "doorway": "door",
        "room": "plan_room", "den": "plan_room", "bedroom": "plan_room", "kitchen": "plan_room"}
_idx = {}


def _stem(w):
    for suf in ("ies", "es", "s"):
        if w.endswith(suf) and len(w) > len(suf) + 2:
            return w[:-len(suf)] + ("y" if suf == "ies" else "")
    return w


def _words(t):
    return [w for w in re.findall(r"[a-z0-9]+", t.lower()) if w not in _STOP]


def _tool_index(m):
    if "k" in _idx:
        return _idx["k"]
    ix = m.index()
    tools, df = [], {}
    for c in ix["cards"]:
        if c["kind"] != "bridge tool":
            continue
        name = c["id"].split(":", 1)[1]
        nt = {_stem(w) for w in re.split(r"[_\W]+", name.lower()) if w}
        st = {_stem(w) for w in _words(c.get("what") or c.get("title") or "")}
        for w in st:
            df[w] = df.get(w, 0) + 1
        tools.append((name, nt, st))
    _idx["k"] = (tools, df)
    return _idx["k"]


def pick_tools(text, m, hits, n):
    tools, df = _tool_index(m)
    q = [_stem(w) for w in _words(text)]
    qs = set(q)
    syn = {_SYN[w] for w in _words(text) if w in _SYN}
    N = len(tools)
    kbrank = {}
    for r, (_s, c, _v) in enumerate(hits):
        if c["kind"] == "bridge tool":
            kbrank.setdefault(c["id"].split(":", 1)[1], len(kbrank))
    sc = []
    for name, nt, st in tools:
        s = 0.0
        for w in qs:
            if w in nt:
                s += 6.0
            if w in st:
                s += 1.2 * math.log(1 + N / df.get(w, 1))
        if name in syn:
            s += 8.0
        if name in kbrank:
            s += 3.0 / (1 + kbrank[name])
        sc.append((s, name))
    sc.sort(key=lambda x: -x[0])
    return [nm for s, nm in sc[:n] if s > 0]


def for_message(text, call, n_tools=5, n_recipes=2, session=None):
    out = []
    st = call("state", {})
    out.append("Model now (`fcad state`): " + json.dumps({k: v for k, v in st.items() if k not in ("ok", "ms")})[:2000])
    try:
        from .tools import playbook
        pb = playbook.push(text, st, session) if session else (
            lambda k: k and "Playbook `%s` (how to work this stage):\n%s" % (k, playbook._all()[k]["body"].strip()))(
            playbook.choose(text, st)[0])
        if pb:
            out.append(pb)
    except Exception:
        pass
    try:
        m = _kbmod()
        hits = m.search(text, 5000)   # every match (a few ms), so tool cards aren't crowded out
    except Exception:
        hits = []
    try:
        tools = kbsql().find_tools(text, n_tools)
    except Exception:
        tools = []
    try:
        tools = tools or pick_tools(text, m, hits, n_tools)
    except Exception:
        tools = [c["id"].split(":", 1)[1] for _s, c, _v in hits if c["kind"] == "bridge tool"][:n_tools]
    for t in tools:
        h = call("help", {"tool": t})
        if h.get("ok"):
            out.append("`fcad help %s`: %s" % (t, json.dumps({k: v for k, v in h.items() if k not in ("ok", "tool")})[:2500]))
    rec = [(s, c, v) for s, c, v in hits if c["kind"] == "recipe"][:n_recipes]
    if rec:
        try:
            out.append("Recipes:\n" + m.render(rec, 1500))
        except Exception:
            pass
    return ("\n\n[Looked up by the panel before you started; use it rather than calling state/help again]\n"
            + "\n".join(out))


# Only what this panel needs: the user's own plugins, hooks, skills, MCP servers and CLAUDE.md are for their other
# work and cost ~35k tokens on every request.
LEAN = ["--setting-sources", "project,local", "--strict-mcp-config", "--disable-slash-commands",
        "--tools", "Bash,Read,Edit,Write,Grep,Glob,WebSearch,WebFetch",
        "--effort", "high"]   # the CLI default is medium; the user wants high on every call
_tools_cache = {}


_core = []


def core():
    """playbooks/core.md: how to work, structure rules, hand-offs, playbook index (byte-stable, so it caches)."""
    if not _core:
        try:
            from .tools import playbook
            txt = open(os.path.join(playbook.ROOT, "core.md"), encoding="utf-8").read()
            _core.append("\n\n" + re.sub(r"^---\n.*?\n---\n", "", txt, flags=re.S).strip())
        except Exception:
            _core.append("")
    return _core[0]


def claude_args(text, session, call, prompt, allowed, model=None):
    if "list" not in _tools_cache:
        try:
            _tools_cache["list"] = tool_list(call)
        except Exception:
            _tools_cache["list"] = ""
    try:
        msg = text + for_message(text, call, session=session)
    except Exception:
        msg = text
    sysp = prompt + core() + ("\n\nTools (`fcad <tool> arg=value ...`; first line of each, `fcad help <tool>` for the rest):\n" + _tools_cache["list"] if _tools_cache["list"] else "")
    args = ["-p", msg, "--output-format", "stream-json", "--verbose", "--include-partial-messages", *LEAN,
            "--allowedTools", *allowed, "--disallowedTools", "Agent", "--append-system-prompt", sysp]
    if model:
        args += ["--model", model]
    if session:
        args += ["--resume", session]
    return args


ROLLOVER_TOKENS = 60000
RECAP_CHARS = 600
RECAP_TURNS = 4


def usage_tokens(usage):
    """Context size of one model call: fresh + cached-read + cache-written input tokens."""
    u = usage or {}
    return sum(int(u.get(k) or 0) for k in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"))


def should_roll(last_tokens, threshold):
    return bool(threshold) and threshold > 0 and (last_tokens or 0) > threshold


def _cut(s, n=RECAP_CHARS):
    s = " ".join((s or "").split())
    return s if len(s) <= n else s[:n].rstrip() + "..."


def recap(exchanges, turns=RECAP_TURNS, chars=RECAP_CHARS):
    """Short text for a fresh session: the last few (user request, AI final reply) pairs, each cut."""
    last = [e for e in exchanges if e and e[0]][-turns:]
    if not last:
        return ""
    out = ["[Earlier conversation in this document, recap only; the model state below is current]"]
    for u, a in last:
        out.append("User: " + _cut(u, chars))
        if a:
            out.append("You replied: " + _cut(a, chars))
    return "\n".join(out) + "\n\n[New request]\n"
