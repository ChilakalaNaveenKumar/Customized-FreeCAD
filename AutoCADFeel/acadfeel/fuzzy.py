"""Pure-python fuzzy ranking over (name, menu text, tooltip) entries."""
import difflib
import re


def clean(text):
    return re.sub(r"\s+", " ", (text or "").replace("&", "").replace("…", "").replace("...", "")).strip()


def _words(text):
    return re.findall(r"[a-z0-9]+", re.sub(r"([a-z])([A-Z])", r"\1 \2", text).lower())


def score(query, entry):
    name, menu, tip = entry[0], entry[1], entry[2]
    q = query.lower().strip()
    if not q:
        return 0.0
    toks = _words(q)
    menu_l, name_words = menu.lower(), _words(name)
    hay = set(name_words) | set(_words(menu))
    s = 0.0
    if q == menu_l or q == name.lower():
        s += 10
    if menu_l.startswith(q):
        s += 5
    elif q in menu_l or q in name.lower():
        s += 3
    for t in toks:
        if t in hay:
            s += 2
        elif any(w.startswith(t) for w in hay):
            s += 1.5
        elif t in (tip or "").lower():
            s += 0.5
    if s == 0:
        r = max(difflib.SequenceMatcher(None, q, menu_l).ratio(),
                difflib.SequenceMatcher(None, q, name.lower()).ratio())
        if r >= 0.6:
            s = r
    if s and name.startswith(("Draft_", "Std_")):
        s += 0.5
    return s


def rank(query, entries, limit=8):
    scored = [(score(query, e), e) for e in entries]
    scored = [x for x in scored if x[0] > 0]
    scored.sort(key=lambda x: (-x[0], len(x[1][1])))
    return [e for _, e in scored[:limit]]
