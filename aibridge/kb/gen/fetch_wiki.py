"""Fetch FreeCAD wiki pages (raw wikitext) into kb/cache/<Title>.wiki: one request at a time, 1 s apart.
An empty cache file proves nothing; pages that do not exist are listed in raw/wiki_index.json and not asked again."""
import http.client
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

KB = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
URL = "https://wiki.freecad.org/index.php?title=%s&action=raw"
AGENT = "freecad-kb-builder/0.1"
MIN_LEN = 80          # wiki.parse ignores shorter pages
MAX_HOPS = 3
PRE = ("Arch", "BIM", "Draft", "Part", "PartDesign", "Sketcher", "TechDraw", "Spreadsheet", "CAM", "Mesh", "Assembly", "Surface", "Std", "IFC", "Points", "FEM", "Material", "Measure", "OpenSCAD")
EXTRA = ["Workbench_BIM", "BIM_Workbench", "Draft_Workbench", "Arch_Workbench", "Part_Workbench", "PartDesign_Workbench", "Sketcher_Workbench", "TechDraw_Workbench", "Draft_Snap", "Draft_WorkingPlane", "Draft_Scripting", "Draft_API", "Arch_Scripting", "Draft_ShapeString", "Units", "Property_editor", "Expressions", "Scripting_examples", "Topological_data_scripting", "Draft_Layer", "Draft_AnnotationStyleEditor", "Draft_Dimension", "IFC", "Import_Export", "Draft_ArrayTools",
         "FEM_Workbench", "FEM_tutorial", "FEM_Solver_CalculiX", "CAM_Workbench", "Assembly_Workbench", "TechDraw_PageDefault",
         "PartDesign_Body", "Sketcher_scripting", "Fasteners_Workbench", "SheetMetal_Workbench", "Gears_Workbench",
         "Lattice2_Workbench", "Curves_Workbench", "Reinforcement_Workbench", "Cables_Workbench", "Dodo_Workbench",
         "A2plus_Workbench", "Woodworking_Workbench", "KicadStepUp_Workbench", "Render_Workbench", "FEM_Mesh_Gmsh",
         "TechDraw_ProjectionGroup", "TechDraw_LengthDimension", "Assembly_CreateJointFixed", "Spreadsheet_Workbench"]
ORDER = {"Part": 0, "Spreadsheet": 1, "Points": 1, "Surface": 1, "TechDraw": 2, "Sketcher": 3, "Std": 4}
OVERVIEW = re.compile(r"(_Workbench|_Menu)$|^Std_Base$")   # pages that list commands, not one command's own page
REDIRECT = re.compile(r"^\s*#REDIRECT\s*:?\s*\[\[\s*:?([^\]|#]+)", re.I)


def page_names(cmds):
    return EXTRA + sorted([k for k in cmds if k.split("_")[0] in PRE], key=lambda k: ORDER.get(k.split("_")[0], 0))


def http_get(title):
    """(200, text) or (404, ""); every other failure raises."""
    req = urllib.request.Request(URL % urllib.parse.quote(title), headers={"User-Agent": AGENT})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return 200, r.read().decode("utf8", "replace")
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return 404, ""
        raise


def fetch_page(title, get):
    """-> (state, text_or_reason, final_title); state is ok, missing or error. Redirect pages are followed."""
    cur, seen = title, [title]
    while True:
        try:
            code, text = get(cur)
        except (OSError, http.client.HTTPException) as e:
            return "error", "%s: %s" % (type(e).__name__, e), cur
        if code == 404:
            return "missing", "no such page" if cur == title else "redirects to %s, which does not exist" % cur, cur
        m = REDIRECT.match(text)
        if not m:
            break
        cur = m.group(1).strip().replace(" ", "_")
        if OVERVIEW.search(cur) and "Workbench" not in title:
            return "missing", "redirects to the overview page %s; no page of its own" % cur, cur
        if cur in seen:
            return "missing", "redirect loop: " + " -> ".join(seen + [cur]), cur
        if len(seen) > MAX_HOPS:
            return "missing", "more than %d redirects: %s" % (MAX_HOPS, " -> ".join(seen + [cur])), cur
        seen.append(cur)
    if len(text) < MIN_LEN:
        return "missing", "page has only %d characters" % len(text), cur
    return "ok", text, cur


def has_content(path):
    """A cached page counts only if it holds page text: not empty and not a bare redirect line."""
    if not os.path.exists(path) or os.path.getsize(path) == 0:
        return False
    with open(path, errors="replace") as f:
        return not REDIRECT.match(f.read(300))


def load_index(path):
    idx = json.load(open(path)) if os.path.exists(path) else {}
    idx.setdefault("missing", {})
    idx.setdefault("redirect", {})
    return idx


def save_index(path, idx):
    with open(path + ".tmp", "w") as f:
        json.dump(idx, f, indent=1, sort_keys=True)
    os.replace(path + ".tmp", path)


def collect(names, cache_dir, index_path, get=http_get, pause=1.0, max_errors=5, recheck=False, log=print):
    """Fetch every page with no content in the cache. Returns what happened to each title that was asked for."""
    os.makedirs(cache_dir, exist_ok=True)
    idx = load_index(index_path)
    res = {"ok": [], "redirected": {}, "missing": {}, "errors": {}, "stopped": False}
    run = 0

    def paced(title):
        try:
            return get(title)
        finally:
            time.sleep(pause)

    for n in names:
        f = os.path.join(cache_dir, n + ".wiki")
        if has_content(f):
            continue
        if n in idx["missing"] and not recheck:
            continue
        state, text, final = fetch_page(n, paced)
        if state == "error":
            res["errors"][n] = text
            log("error %s: %s" % (n, text))
            run += 1
            if run >= max_errors:   # the site is down or is turning us away: stop asking
                res["stopped"] = True
                log("stopped after %d errors in a row" % run)
                break
            continue
        run = 0
        if state == "ok":
            with open(f, "w", encoding="utf8") as fh:
                fh.write(text)
            idx["missing"].pop(n, None)
            res["ok"].append(n)
            if final != n:
                idx["redirect"][n] = res["redirected"][n] = final
        else:
            idx["missing"][n] = res["missing"][n] = text
            if not os.path.exists(f):
                open(f, "w").close()
        save_index(index_path, idx)
    return res


def main(argv):
    cmds = json.load(open(os.path.join(KB, "raw/commands_raw.json")))["commands"]
    res = collect(page_names(cmds), os.path.join(KB, "cache"), os.path.join(KB, "raw/wiki_index.json"),
                  recheck="--recheck-missing" in argv)
    if "--report" in argv:
        with open(argv[argv.index("--report") + 1], "w") as f:
            json.dump(res, f, indent=1, sort_keys=True)
    print("done: fetched %d (%d through a redirect), missing %d, errors %d%s" % (
        len(res["ok"]), len(res["redirected"]), len(res["missing"]), len(res["errors"]),
        " (stopped early)" if res["stopped"] else ""))
    return 1 if res["stopped"] else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
