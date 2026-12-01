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
