"""`cadkg ask`: Claude (local `claude` CLI, no tools) picks the modules for a question, then we print their data."""
import os
import json
import re
import subprocess
import tempfile
import time

from . import store
from .build import DATA

STOP = set("""a an the and or of to in on at for by with from into is are was were be been do does did how why what
where when which who whom that this these those it its as if then than so not no can could should would will
work works happen happens get gets our we you i me my there here about via use used using""".split())
BUGGY = re.compile(r"\b(why|bug|crash|leak|grow|slow|freez|hang|error|fail|wrong|broken|memory|stuck|lost|abort)", re.I)
SYSTEM = "You route questions about a codebase to the modules most likely to answer them. Reply with JSON only."


def _words(q):
    return [t.lower() for t in store.terms(q) if t.lower() not in STOP and len(t) > 2]


def _modules():
    """{module name: (slug, json)} for every module with a write-up."""
    out = {}
    for p in sorted((DATA / "modules").glob("*.json")):
        try:
            m = json.loads(p.read_text())
            out[m["module"]] = (p.stem, m)
        except (ValueError, KeyError, OSError):
            continue  # being written by an analyser right now
    return out


def _prompt(q, mods, db):
    lines = ["Question: " + q, "", "Modules (name: summary [functionalities]):"]
    for name, (_, m) in mods.items():
        fn = ", ".join(f["name"] for f in m.get("functionalities", []))
        lines.append("- %s: %s [%s]" % (name, m.get("summary", ""), fn))
    hits = store.text_hits(db, " ".join(_words(q)) or q, 10)
    if hits:
        lines += ["", "Keyword-search hits (hints only, may be noise):"]
        lines += ["- %s — %s: %s" % (h[0], h[2], h[3].replace("\n", " ")[:160]) for h in hits]
    syms = store.symbol_hits(db, " ".join(_words(q)), per=3)[:12]
    if syms:
        rows = [db.execute("SELECT kind, name, path FROM nodes WHERE id=?", (i,)).fetchone() for i in syms]
        lines += ["", "Symbols named like question words (hints only):"]
        lines += ["- %s %s [%s]" % r for r in rows if r]
    lines += ["", 'Return {"modules": [up to 5 module names copied exactly from the list, best first], '
              '"terms": [up to 8 code words/identifiers likely in the answering code], '
              '"note": "1-3 sentences: where the answer probably lives and why"}.']
    return "\n".join(lines)


def _claude(prompt, timeout=60):
    cmd = ["claude", "-p", "--output-format", "json", "--model", os.environ.get("CADKG_MODEL", "claude-sonnet-5-5"), "--tools", "",
           "--strict-mcp-config", "--no-session-persistence", "--system-prompt", SYSTEM]
    with tempfile.TemporaryDirectory() as cwd:  # no project CLAUDE.md gets pulled in
        r = subprocess.run(cmd, input=prompt, capture_output=True, text=True, timeout=timeout, cwd=cwd)
    out = json.loads(r.stdout)
    if out.get("is_error"):
        raise RuntimeError(out.get("result") or r.stderr[:300])
    pick = json.loads(re.search(r"\{.*\}", out["result"], re.S).group(0))
    return pick, out.get("total_cost_usd")


def _sections(md, words, keep=3, width=1200):
    """Up to `keep` ###/#### sections of a write-up that mention the most question words."""
    secs = [s.strip() for s in re.split(r"(?m)^(?=#{3,4} )", md) if s.strip().startswith("###")]
    scored = sorted(((sum(s.lower().count(w) for w in words), i, s) for i, s in enumerate(secs)), reverse=True)
    best = sorted((i, s) for sc, i, s in scored[:keep] if sc)
    return [s if len(s) <= width else s[:width].rsplit("\n", 1)[0] + "\n   …(trimmed)" for _, s in best]


def _entries(module, words, bug, n=5):
    p = DATA / "entries.jsonl"
    rows = [json.loads(l) for l in p.read_text().splitlines() if l.strip()] if p.exists() else []
    out = []
    for r in rows:
        if r["module"] != module or r["type"] == "summary":
            continue
        text = (r.get("title", "") + " " + r["text"] + " " + " ".join(r.get("tags", []))).lower()
        sc = sum(text.count(w) for w in words)
        if sc:
            out.append((-(bug and r["type"] == "pitfall"), -sc, r))
    return [r for *_, r in sorted(out, key=lambda x: x[:2])[:n]]


def ask(q, fallback):
    db = store.connect()
    mods = _modules()
    t0 = time.time()
    try:
        pick, cost = _claude(_prompt(q, mods, db))
    except Exception as e:  # timeout, CLI missing, bad JSON: keyword search still answers
        print("claude routing failed (%s: %s); falling back to keyword search\n" % (type(e).__name__, str(e)[:200]))
        return fallback()
    chosen = [m for m in pick.get("modules", []) if m in mods][:5]
    words = list(dict.fromkeys(_words(q) + [w.lower() for w in pick.get("terms", []) if len(w) > 2]))
    bug = bool(BUGGY.search(q))
    print("== routing by Claude sonnet (%.1f s, $%.4f): a HYPOTHESIS, verify with grep/read before relying on it" % (
        time.time() - t0, cost or 0))
    print("modules: " + (", ".join(chosen) or "(none matched the list)"))
    print("note: " + pick.get("note", ""))
    print("match words: " + ", ".join(words))
    for name in chosen:
        slug, m = mods[name]
        print("\n" + "=" * 100 + "\n# %s\n%s" % (name, m.get("summary", "")))
        for f in m.get("functionalities", []):
            if any(w in (f["name"] + " ".join(f.get("symbols", [])) + " ".join(f.get("files", []))).lower() for w in words):
                print("  * %s: %s  {%s}" % (f["name"], ", ".join(f.get("files", [])[:4]), ", ".join(f.get("symbols", [])[:8])))
        md = DATA / "modules" / (slug + ".md")
        for s in _sections(md.read_text(), words) if md.exists() else []:
            print("\n" + s)
        ents = _entries(name, words, bug)
        if ents:
            print("\n-- entries" + (" (pitfalls first)" if bug else ""))
        for r in ents:
            print("[%s] %s: %s" % (r["type"], r.get("title", ""), r["text"][:500]))
            if r.get("files"):
                print("   files: " + " ".join(r["files"][:4]))
