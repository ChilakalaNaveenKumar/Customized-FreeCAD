import re, os
C = os.path.dirname(os.path.dirname(os.path.abspath(__file__))) + "/cache/"
def _tpl(m):
    t = m.group(1)
    parts = t.split("|")
    n = parts[0].strip().lower()
    if n in ("key", "button", "menucommand", "propertydata", "propertyview", "incode", "kbd"):
        return " + ".join(x.strip() for x in parts[1:2]) if n == "key" else (parts[1].strip() if len(parts) > 1 else "")
    if n in ("version", "docnav", "guicommand", "caption", "titleproperty", "clear", "top", "message", "pagetranslation"):
        return "" if n != "version" else "(since %s)" % (parts[1].strip() if len(parts) > 1 else "")
    return ""
def clean(t):
    t = re.sub(r"<!--.*?-->", "", t, flags=re.S)
    t = re.sub(r"</?translate>|<languages\s*/>", "", t)
    t = re.sub(r"\[\[(?:File|Image|Category):[^\]]*\]\]", "", t, flags=re.I)
    t = re.sub(r"\[\[([^\]|]*)\|([^\]]*)\]\]", r"\2", t)
    t = re.sub(r"\[\[([^\]]*)\]\]", lambda m: m.group(1).replace("_", " "), t)
    for _ in range(6):
        n = re.sub(r"\{\{([^{}]*)\}\}", _tpl, t)
        if n == t: break
        t = n
    t = re.sub(r"\[https?://\S+\s+([^\]]*)\]", r"\1", t)
    t = re.sub(r"\[https?://\S+\]", "", t)
    t = t.replace("'''", "").replace("''", "")
    t = re.sub(r"<br\s*/?>", " ", t)
    t = re.sub(r"</?(?:small|code|nowiki|div|span|u|b|i|sup|sub|ref)[^>]*>", "", t)
    t = t.replace("\u2192", "->").replace("\u2013", "-").replace("\u2014", "-").replace("\u2019", "'")
    return t.encode("ascii", "replace").decode()
def sections(raw):
    out, cur, buf = {}, "_intro", []
    for ln in raw.split("\n"):
        m = re.match(r"^(={2,3})\s*([^=]+?)\s*\1", ln)
        if m and m.group(1) == "==":
            out[cur] = "\n".join(buf); cur = re.sub(r"\s*<!--.*", "", m.group(2)).strip().lower(); buf = []
        else: buf.append(ln)
    out[cur] = "\n".join(buf)
    return out
def items(txt, n=6, w=150):
    res = []
    for ln in txt.split("\n"):
        ln = ln.strip()
        if re.match(r"^[#*]+\s*", ln):
            ln = re.sub(r"^[#*:]+\s*", "", ln).strip()
            if len(ln) > 3: res.append(ln[:w])
        if len(res) >= n: break
    return res
def sentences(txt, n=2, w=320):
    txt = re.sub(r"\s+", " ", re.sub(r"^[#*:].*$", "", txt, flags=re.M)).strip()
    parts = re.split(r"(?<=[.!?])\s+(?=[A-Z])", txt)
    s = " ".join(parts[:n])
    return s[:w]
def code_blocks(raw):
    return re.findall(r"<(?:syntaxhighlight|source)[^>]*>(.*?)</(?:syntaxhighlight|source)>", raw, flags=re.S)
def parse(name):
    f = C + name + ".wiki"
    if not os.path.exists(f): return None
    raw = open(f, errors="replace").read()
    if len(raw) < 80 or re.match(r"\s*#REDIRECT", raw, re.I): return None
    code = code_blocks(raw)
    secs = {k: clean(v) for k, v in sections(raw).items()}
    d = {}
    desc = secs.get("description") or secs.get("_intro", "")
    d["desc"] = sentences(desc, 2)
    d["usage"] = [u for u in items(secs.get("usage", ""), 12) if not re.search(r"several ways|^Press the .*button|^Select the .*option|^Use the keyboard shortcut|menu$", u)][:6]
    d["options"] = items(secs.get("options", ""), 4, 130)
    d["props"] = items(secs.get("properties", ""), 5, 110)
    d["limits"] = items(secs.get("limitations", "") + "\n" + secs.get("notes", ""), 3, 130) or ([sentences(secs.get("limitations", "") or secs.get("notes", ""), 1, 200)] if (secs.get("limitations") or secs.get("notes")) else [])
    scr = [c.strip() for c in code if "import" in c or "." in c]
    d["example"] = (scr[0][:420] if scr else "")
    return d
