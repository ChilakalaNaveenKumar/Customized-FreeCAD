"""Playbooks (how a professional works each stage) and per-locale building codes: the `playbook` tool, and the
router that picks one playbook to push with a message (only when it changes)."""
import glob
import json
import os
import re

from ..registry import ToolFailed, tool

ROOT = os.path.normpath(os.environ.get("AIBRIDGE_PLAYBOOKS") or os.path.join(
    os.path.dirname(os.path.realpath(__file__)), "..", "..", "..", "playbooks"))
DOCS = {"playbook": {"name": "residential/plan, plan, codes/india_nbc2016 ...; leave out for the index",
                     "example": "playbook name=residential/multistorey"}}


def _all():
    out = {}
    for p in glob.glob(os.path.join(ROOT, "*", "*.md")):
        name = os.path.relpath(p, ROOT)[:-3]
        txt = open(p, encoding="utf-8").read()
        m = re.match(r"---\n(.*?)\n---\n", txt, re.S)
        meta = dict(re.findall(r"^(\w+):\s*(.*)$", m.group(1), re.M)) if m else {}
        out[name] = {"path": p, "meta": meta, "body": txt[m.end():] if m else txt}
    return out


def codes():
    return sorted(os.path.basename(p)[:-5] for p in glob.glob(os.path.join(ROOT, "codes", "*.json"))
                  if not os.path.basename(p).startswith("_"))


def resolve(name):
    books = _all()
    n = str(name).strip().lower().replace(" ", "_").removesuffix(".md")
    if n in books:
        return n
    hits = [k for k in books if k.endswith("/" + n) or n in k]
    return hits[0] if len(hits) == 1 else None


@tool("playbook", "How a professional works a stage (brief, plan, interiors, 3D model, multistorey, drawings, IFC, "
      "trace a drawing, mechanical part/assembly/sheet metal/3D print/furniture, schematic, PCB, hand-offs, edits) "
      "and the building codes per country: name=<playbook> or codes/<locale>; no name = the index", mutates=False)
def playbook(name=None):
    books = _all()
    if not name:
        idx = ["%s - %s" % (k, b["meta"].get("when_to_use", "")[:150]) for k, b in sorted(books.items())]
        return {"summary": "%d playbooks, %d code sets" % (len(books), len(codes())), "playbooks": idx,
                "codes": ["codes/" + c for c in codes()]}
    n = str(name).strip()
    if n.lower().startswith("codes"):
        c = n.split("/", 1)[-1].removesuffix(".json")
        p = os.path.join(ROOT, "codes", c + ".json")
        if not os.path.exists(p):
            raise ToolFailed("no code set %r" % c, "one of: " + ", ".join(codes()))
        return {"summary": "building rules: %s" % c, "rules": json.load(open(p, encoding="utf-8"))}
    k = resolve(n)
    if k is None:
        raise ToolFailed("no playbook %r" % n, "one of: " + ", ".join(sorted(books)))
    return {"summary": k, "meta": books[k]["meta"], "text": books[k]["body"]}


# ------------------------------------------------------------------ router

DOMAIN = {
    "residential": "house home villa bungalow apartment flat cottage duplex semi semis block adu hdb bhk bed beds bedroom bedrooms "
                   "storey story floors floor plot site office building room rooms kitchen sqft sqm casa quartos "
                   "terreno council wall walls roof stairs staircase balcony terrace lift chajja vastu ifc",
    "mechanical": "case bracket mount enclosure box template drilling gearbox gear gears printed print printer pla petg "
                  "extrusion nema plate shaft part desk cnc plywood vesa tv hinge clamp holder knob",
    "electronics": "board pcb circuit schematic sensor arduino nano usb gpio pi raspberry chip resistor led leds traces "
                   "gerber eagle kicad bme280 ch340 voltage battery",
    "science": "molecule molecules caffeine atom atoms crystal lattice anatomy protein dna",
    "visual": "photo photorealistic realistic walkthrough video render animation sunset",
}
STRONG = {"mechanical": "case box enclosure bracket gearbox template", "science": "molecule caffeine crystal anatomy",
          "visual": "walkthrough video photorealistic animation"}
CUES = {
    "attach": r"attach|anexo|\.pdf|\bpdf\b|this plan|here'?s plan|plan \d|government book|same as (this|the)|"
              r"\[image|drawing attached|from (the|this) (drawing|book)",
    "ifc": r"\bifc\b|\bmep\b|structural engineer|revit|archicad",
    "interiors": r"furnish|furniture|interior|recliner|queen bed|dining for|hack the wall|knock|renovat|false ceiling",
    "repair": r"what happened|not showing|missing|messed|wrong|broken|fix |overlapp|disappear",
    "print": r"\bprint|printed|\bpla\b|petg|ender|\bstl\b|3mf|slicer",
    "furniture": r"plywood|\bdesk\b|cnc|shelf|cabinet|wardrobe|table|joinery",
    "assembly": r"gearbox|assembly|gears|motor|linkage|mechanism",
    "sheet": r"sheet metal|\bbend|flat pattern|laser cut",
    "pcb": r"\bpcb\b|same board|board half|traces|gerber|eagle|\border\b|fab",
    "multi": r"g ?\+ ?\d|plus \d|\b(two|three|four|2|3|4) ?(story|storey|floor)s?\b|upper floor",
}


def _counts(state):
    c = state.get("counts") or {}
    return {k: int(v) for k, v in c.items() if isinstance(v, (int, float))}


def choose(text, state):
    """(playbook, why) or (None, why): the domain first, then the stage from the model and strong cues."""
    raw = str(text).lower()
    t = " " + re.sub(r"[^a-z0-9+ ]", " ", raw) + " "
    has = lambda k: re.search(CUES[k], raw) is not None
    c = _counts(state or {})
    built = c.get("Wall", 0) + c.get("Space", 0) + c.get("PlanRoom", 0) + c.get("Slab", 0) > 0
    dom = {k: sum(1 for w in ws.split() if " %s " % w in t) for k, ws in DOMAIN.items()}
    for k, ws in STRONG.items():
        dom[k] += 2 * sum(1 for w in ws.split() if " %s " % w in t)
    best = sorted(dom.items(), key=lambda kv: -kv[1])
    if best[0][1] == 0 or (best[0][1] == best[1][1] and not built):
        return None, "no clear domain (%s)" % ", ".join("%s=%d" % kv for kv in best[:3])
    d = best[0][0] if best[0][1] != best[1][1] else "residential"
    why = "domain %s (%d)" % (d, best[0][1])
    if d == "science":
        return "handoff/science", why
    if d == "visual":
        return "handoff/visualisation", why
    if d == "electronics":
        return ("electronics/pcb_fab" if has("pcb") else "electronics/schematic"), why
    if d == "mechanical":
        for k, pbk in (("furniture", "mechanical/furniture"), ("sheet", "mechanical/sheet_metal"),
                       ("assembly", "mechanical/assembly"), ("print", "mechanical/print3d")):
            if has(k):
                return pbk, why
        return "mechanical/part", why
    if has("ifc"):
        return "residential/ifc_export", why
    if has("attach"):
        return "residential/trace_drawing", why
    if built and has("repair"):
        return "general/edit_repair", why
    if has("interiors") and (built or "hack" in raw or "knock" in raw or "renovat" in raw):
        return "residential/design_interiors", why
    if not built:
        return "residential/brief", why
    if has("multi"):
        return "residential/multistorey", why
    return None, why + "; stage unclear on an existing model"


_last = {}


def push(text, state, key):
    """Playbook text to add to this message, only when the choice changed for this chat (key)."""
    k, _why = choose(text, state)
    if k is None or _last.get(key) == k:
        return None
    _last[key] = k
    b = _all().get(k)
    return None if b is None else "Playbook `%s` (how to work this stage):\n%s" % (k, b["body"].strip())
