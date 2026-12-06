"""how_to tool: search the generated FreeCAD 1.1.4 knowledge base (recipes, pitfalls, commands, objects, API)."""
import importlib.util
import os

from ..registry import tool

_kb = None
_warned = []


def _load():
    global _kb
    if _kb is None:
        here = os.path.dirname(os.path.realpath(__file__))
        cands = [os.environ.get("AIBRIDGE_KB"), os.path.normpath(os.path.join(here, "..", "..", "..", "kb"))]
        for d in cands:
            if d and os.path.exists(os.path.join(d, "kb.py")):
                spec = importlib.util.spec_from_file_location("aibridge_kb_search", os.path.join(d, "kb.py"))
                m = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(m)
                m.HERE = d
                _kb = m
                break
        if _kb is None:
            raise FileNotFoundError("knowledge base not found; set AIBRIDGE_KB to the kb/ folder")
    return _kb


@tool("how_to", "Ask the FreeCAD knowledge base how to do something (recipes, pitfalls, commands, properties, API). Returns top cards, ~600 tokens.", mutates=False)
def how_to(query, k=3):
    m = _load()
    k = max(1, min(int(k), 6))
    hits = m.search(str(query), k)
    try:   # the bridge tools the hybrid search ranks first lead the answer
        from .. import brief
        ix = m.index()
        have = {c["id"] for _s, c, _v in hits}
        lead = []
        for t in brief.kbsql().find_tools(str(query), 3):
            j = ix["byid"].get("tool:" + t)
            if j is not None and "tool:" + t not in have:
                lead.append((1.0, ix["cards"][j], ""))
        hits = lead + hits
    except Exception as e:   # the cards still answer without the tool lead; say once why it is off
        if not _warned:
            _warned.append(repr(e))
            import FreeCAD
            FreeCAD.Console.PrintWarning("how_to: tool search is off: %r\n" % (e,))
    return {"ok": True, "ids": [c["id"] for _s, c, _v in hits], "text": m.render(hits, 2400)}
