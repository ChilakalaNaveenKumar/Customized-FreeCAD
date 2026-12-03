"""What the chat hands the AI up front, so it doesn't spend model round trips on `fcad state`, `tools` and `help`:
the tool list (in the cached system prompt) and, per message, the model state plus the knowledge base's best tools
and recipes for what the user asked. `call(tool, args)` reaches the bridge (in-process in FreeCAD, a socket outside)."""
import importlib.util
import json
import os

_kb = None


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
    return "\n".join("%s(%s) - %s" % (n, ",".join(t["args"]), t["summary"]) for n, t in sorted(tools.items()))


def for_message(text, call, n_tools=4, n_recipes=2):
    out = []
    st = call("state", {})
    out.append("Model now (`fcad state`): " + json.dumps({k: v for k, v in st.items() if k not in ("ok", "ms")})[:2000])
    try:
        m = _kbmod()
        hits = m.search(text, 5000)   # every match (a few ms), so tool cards aren't crowded out
    except Exception:
        hits = []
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
        "--tools", "Bash,Read,Edit,Write,Grep,Glob,WebSearch,WebFetch"]
_tools_cache = {}


def claude_args(text, session, call, prompt, allowed, model=None):
    if "list" not in _tools_cache:
        try:
            _tools_cache["list"] = tool_list(call)
        except Exception:
            _tools_cache["list"] = ""
    try:
        msg = text + for_message(text, call)
    except Exception:
        msg = text
    sysp = prompt + ("\n\nTools (`fcad <tool> arg=value ...`):\n" + _tools_cache["list"] if _tools_cache["list"] else "")
    args = ["-p", msg, "--output-format", "stream-json", "--verbose", *LEAN,
            "--allowedTools", *allowed, "--disallowedTools", "Agent", "--append-system-prompt", sysp]
    if model:
        args += ["--model", model]
    if session:
        args += ["--resume", session]
    return args
