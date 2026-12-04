"""how_to tool: search the generated FreeCAD 1.1.4 knowledge base (recipes, pitfalls, commands, objects, API)."""
import importlib.util
import os

from ..registry import tool

_kb = None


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
    r = m.how_to(str(query), max(1, min(int(k), 6)))
    return {"ok": True, "ids": r["ids"], "text": r["text"]}
