"""Command catalog built from Gui.listCommands plus menu text."""
import FreeCADGui as Gui

from .draft_static import DRAFT
from .fuzzy import clean

_cache = None
_cache_n = 0


def entries(refresh=False):
    global _cache, _cache_n
    if _cache is None or refresh or _cache_n != len(Gui.listCommands()):
        out = []
        for name in sorted(Gui.listCommands()):
            try:
                i = Gui.Command.get(name).getInfo()
            except Exception:
                continue
            out.append((name, clean(i.get("menuText")), clean(i.get("toolTip")), i.get("shortcut") or ""))
        seen = {e[0] for e in out}
        out += [(n, m, t, "") for n, m, t in DRAFT if n not in seen]
        _cache = out
        _cache_n = len(Gui.listCommands())
    return _cache


def invalidate():
    global _cache
    _cache = None


def alias_map():
    """command name -> aliases (shortest first); built-in functions appear as 'fn:<target>'."""
    from . import aliases
    out = {}
    for key, (kind, target, _label) in aliases.ALIASES.items():
        out.setdefault(target if kind != "fn" else "fn:" + target, []).append(key)
    for v in out.values():
        v.sort(key=lambda k: (len(k), k))
    return out


def label(name, menu, sc, aliases_=None):
    """Completer / search row text: `L  Line  (L, I)`."""
    al = aliases_ if aliases_ is not None else alias_map().get(name, [])
    left = "/".join(al[:3]) if al else ""
    return "%-9s %s%s" % (left, menu or name, "  (%s)" % sc if sc else "")


def complete(query, limit=12):
    """Rows (name, menu, tip, shortcut, aliases) for the typed text: alias hits first, then fuzzy matches."""
    from . import aliases, fuzzy
    q = (query or "").strip()
    if not q:
        return []
    amap = alias_map()
    by_name = {e[0]: e for e in entries()}
    rows, seen = [], set()

    def add(name, menu, tip, sc):
        if name not in seen:
            seen.add(name)
            rows.append((name, menu, tip, sc, amap.get(name, [])))

    qu = q.upper()
    if " " not in qu:
        for key in sorted((k for k in aliases.ALIASES if k.startswith(qu)), key=lambda k: (len(k), k)):
            kind, target, lab = aliases.ALIASES[key]
            if kind == "fn":
                add("fn:" + target, lab, "", "")
            elif target in by_name:
                e = by_name[target]
                add(e[0], e[1] or lab, e[2], e[3])
    for e in fuzzy.rank(q, entries(), limit=limit):
        add(e[0], e[1], e[2], e[3])
    return rows[:limit]


def run(name):
    """Run a catalog row: a command name or 'fn:<target>' through the command line."""
    from . import bootstrap, runner
    if name.startswith("fn:"):
        cl = bootstrap.cmdline()
        key = (alias_map().get(name) or [None])[0]
        if cl is not None and key:
            cl.run(key)
        return
    runner.run_command(name)
