"""Electronics after the schematic (edit, rules check, PCB, BOM, netlist), files and documents (list, switch,
close, save as, import, export, units, multi-step undo) and the user's view (area focus, named views, clipping,
background, isolate, inspect a group)."""
import csv
import fnmatch
import io
import json
import math
import os
import re
import shutil
import subprocess
import tempfile

import FreeCAD
from FreeCAD import Vector

from .. import units
from ..registry import ToolFailed, doc as _doc, obj as _obj, tool
from . import core, schematic as sch
from .sheetpage import page_svg, paint
from .viewctl import VIEWS, check_view


def _split(v):
    """'A=1; B=2' or a JSON list/dict -> list of 'k=v' strings."""
    if v is None or v == "":
        return []
    if isinstance(v, dict):
        return ["%s=%s" % kv for kv in v.items()]
    if isinstance(v, (list, tuple)):
        return [str(x) for x in v]
    return [x.strip() for x in str(v).split(";") if x.strip()]


def _kv(item, what, example):
    if "=" not in item:
        raise ToolFailed("%s needs NAME=VALUE, got %r" % (what, item), "e.g. %s" % example)
    k, v = item.split("=", 1)
    return k.strip(), v.strip()


# ================================================================== electronics: pins and footprints
ALIAS = {"capacitor_polar": {"+": "1", "-": "2"}, "battery": {"+": "1", "-": "2"},
         "diode": {"K": "1", "A": "2"}, "led": {"K": "1", "A": "2"}, "zener": {"K": "1", "A": "2"},
         "npn": {"B": "1", "E": "2", "C": "3"}, "mosfet_n": {"G": "1", "S": "2", "D": "3"}}


def part_pins(p):
    """[(kicad pin number, names it answers to, side)] for one schematic part."""
    kind = p["type"]
    if kind == "ic":
        return [(str(q[0]), {str(q[0]), str(q[1])}, q[2] if len(q) > 2 else "L") for q in p["pins"]]
    if kind == "connector":
        names = p.get("names") or []
        n = int(p.get("n", len(names) or 2))
        return [(str(i + 1), {str(i + 1)} | ({names[i]} if i < len(names) else set()), "R") for i in range(n)]
    keys = list(sch.SYMBOLS[kind][0]) if kind in sch.SYMBOLS else ["1", "2"]
    amap = ALIAS.get(kind, {})
    out = []
    for i, k in enumerate(keys):
        num = amap.get(k, k if k.isdigit() else str(i + 1))
        out.append((num, {k, num}, ""))
    return out


def pin_index(parts):
    """'R1.1' / 'U1.VDD' -> (ref, kicad number)."""
    idx = {}
    for p in parts:
        for num, names, _s in part_pins(p):
            for n in names:
                idx["%s.%s" % (p["ref"], n)] = (p["ref"], num)
    return idx


PKG = {"SOT-23-5": ("Package_TO_SOT_SMD:SOT-23-5", (2.9, 1.6, 1.1)),
       "SOIC-8": ("Package_SO:SOIC-8_3.9x4.9mm_P1.27mm", (4.9, 3.9, 1.5)),
       "SOIC-14": ("Package_SO:SOIC-14_3.9x8.7mm_P1.27mm", (8.7, 3.9, 1.5)),
       "SOIC-16": ("Package_SO:SOIC-16_3.9x9.9mm_P1.27mm", (9.9, 3.9, 1.5)),
       "QFN-32": ("Package_DFN_QFN:QFN-32-1EP_5x5mm_P0.5mm_EP3.45x3.45mm", (5.0, 5.0, 0.9)),
       "LQFP-48": ("Package_QFP:LQFP-48_7x7mm_P0.5mm", (7.0, 7.0, 1.4)),
       "LQFP-64": ("Package_QFP:LQFP-64_10x10mm_P0.5mm", (10.0, 10.0, 1.4)),
       "LQFP-100": ("Package_QFP:LQFP-100_14x14mm_P0.5mm", (14.0, 14.0, 1.4))}
JST2 = ("Connector_JST:JST_PH_B2B-PH-K_1x02_P2.00mm_Vertical", (6.0, 4.5, 6.0))
FOOT = {"resistor": ("Resistor_SMD:R_0805_2012Metric", (2.0, 1.25, 0.5)),
        "capacitor": ("Capacitor_SMD:C_0805_2012Metric", (2.0, 1.25, 0.9)),
        "capacitor_polar": ("Capacitor_SMD:CP_Elec_6.3x5.4", (6.6, 6.6, 5.4)),
        "inductor": ("Inductor_SMD:L_0805_2012Metric", (2.0, 1.25, 0.9)),
        "diode": ("Diode_SMD:D_SOD-123", (2.7, 1.6, 1.1)), "zener": ("Diode_SMD:D_SOD-123", (2.7, 1.6, 1.1)),
        "led": ("LED_SMD:LED_0805_2012Metric", (2.0, 1.25, 0.8)),
        "crystal": ("Crystal:Crystal_SMD_HC49-SD", (11.4, 4.7, 3.6)),
        "fuse": ("Fuse:Fuse_1206_3216Metric", (3.2, 1.6, 0.9)),
        "switch": ("Button_Switch_THT:SW_PUSH_6mm", (6.0, 6.0, 3.5)),
        "battery": JST2, "motor": JST2,
        "npn": ("Package_TO_SOT_SMD:SOT-23", (2.9, 1.3, 1.0)), "mosfet_n": ("Package_TO_SOT_SMD:SOT-23", (2.9, 1.3, 1.0))}


VALUE_PKG = [(r"MCP1700", "SOT-23"), (r"PAM8302", "MSOP-8"), (r"AMS1117|LM1117", "SOT-223"),
             (r"\bL?M?78\d\d\b", "TO-220-3"), (r"NE555|LM358|LM393|TP4056|24C\d\d", "SOIC-8"),
             (r"CH340G", "SOIC-16"), (r"ATMEGA328P-?AU", "LQFP-32"), (r"ATMEGA328P", "DIP-28"),
             (r"MCP73831|AP2112|RT9013|ME6211", "SOT-23-5"), (r"AO340[01]|2N7002|BSS138|MMBT3904|BC847", "SOT-23"),
             (r"DRV8833", "TSSOP-16"), (r"MPU-?6050", "QFN-24"), (r"USB-?C|TYPE-?C", "USB-C"),
             (r"\bXT60\b", "XT60"), (r"\bXT30\b", "XT30"), (r"\bXT90\b", "XT90")]


def footprint(p):
    """(KiCad footprint id, body (length, width, height) mm). Order: the part's own 'footprint' (KiCad id or a
    package name like SOT-23-3), a known part number in its value (VALUE_PKG), a package named in the value, the
    type's default."""
    from . import elec2
    kind = p["type"]
    own = p.get("footprint")
    if own:
        pk = elec2.package(own)
        if pk:
            return pk["fid"], pk["body"]
    val = str(p.get("value", ""))
    n_pins = len(part_pins(p)) if kind in ("ic", "connector") else 2
    hit = next((name for pat, name in VALUE_PKG if re.search(pat, val, re.I)), None)
    m = re.search(r"JST[- ]?(PH|XH|SH)", val, re.I)
    if m and kind == "connector":
        hit = "JST-%s-%d" % (m.group(1).upper(), n_pins)
    if hit and kind in ("ic", "connector", "npn", "mosfet_n"):
        pk = elec2.package(hit)
        if pk:
            return own or pk["fid"], pk["body"]
    if kind == "ic":
        m = re.search(r"(SOT-?23-?[356]|SOIC-?\d+|MSOP-?\d+|TSSOP-?\d+|QFN-?\d+|LQFP-?\d+)", val, re.I)
        pk = elec2.package(m.group(1)) if m else None
        if pk:
            return own or pk["fid"], pk["body"]
        n = max([int(q[0]) for q in p["pins"] if str(q[0]).isdigit()] or [len(p["pins"])])
        key = next(k for lim, k in ((5, "SOT-23-5"), (8, "SOIC-8"), (14, "SOIC-14"), (16, "SOIC-16"),
                                    (32, "QFN-32"), (48, "LQFP-48"), (64, "LQFP-64"), (10 ** 6, "LQFP-100"))
                   if n <= lim)
        fid, body = PKG[key]
    elif kind == "connector":
        n = len(part_pins(p))
        fid, body = "Connector_PinHeader_2.54mm:PinHeader_1x%02d_P2.54mm_Vertical" % n, (n * 2.54, 2.54, 8.5)
    else:
        fid, body = FOOT.get(kind, FOOT["resistor"])
    return own or fid, body


def _data(ref):
    d = FreeCAD.ActiveDocument
    if d is None:
        raise ToolFailed("no document open", "open the model that holds the schematic")
    g = sch.find(d, ref)
    return d, g, sch.load(g)


def _natural(s):
    return [int(t) if t.isdigit() else t for t in re.split(r"(\d+)", s)]


# ================================================================== schematic_edit
@tool("schematic_edit", "Edit a schematic drawn by `schematic` and redraw it in place (TechDraw page kept in sync): "
      "value='R1=4.7k', rename_net='OLD=NEW', move='R1=40mm,20mm' (or 'R1+=5mm,0'), rotate='R1=90', "
      "add='{part json}', remove='R1', connect='NET=R1.1,U1.5', disconnect='R1.1'; ';' separates several")
def schematic_edit(ref=None, value=None, rename_net=None, move=None, rotate=None, add=None, remove=None,
                   connect=None, disconnect=None):
    d, g, data = _data(ref)
    parts, nets = data["parts"], data["nets"]
    byref = {p["ref"]: p for p in parts}
    done = []

    def part(r):
        if r not in byref:
            raise ToolFailed("no part %r on %s" % (r, g.Label), "parts: " + ", ".join(sorted(byref, key=_natural)))
        return byref[r]

    for it in _split(value):
        r, v = _kv(it, "value", "value='R1=4.7k; C3=10uF'")
        p = part(r)
        done.append("%s value %s -> %s" % (r, p.get("value") or "(none)", v))
        p["value"] = v
    for it in _split(rename_net):
        a, b = _kv(it, "rename_net", "rename_net='SIG=LED_DRIVE'")
        src = [n for n in nets if n[0] == a]
        if not src:
            raise ToolFailed("no net %r" % a, "nets: " + ", ".join(n[0] for n in nets))
        dst = [n for n in nets if n[0] == b]
        if dst and dst[0] is not src[0]:
            dst[0][1] += [x for x in src[0][1] if x not in dst[0][1]]
            nets.remove(src[0])
            done.append("net %s merged into %s" % (a, b))
        else:
            src[0][0] = b
            done.append("net %s renamed %s" % (a, b))
    for it in _split(move):
        r, v = _kv(it, "move", "move='R1=40mm,20mm' or move='R1+=5mm,0'")
        rel = r.endswith("+")
        p = part(r.rstrip("+").strip())
        q = units.point(v)
        if rel:
            q = units.point(p["at"]) + q
        p["at"] = "%g,%g" % (round(q.x, 3), round(q.y, 3))
        done.append("%s moved to %s, %s" % (p["ref"], units.fmt_len(q.x), units.fmt_len(q.y)))
    for it in _split(rotate):
        r, v = _kv(it, "rotate", "rotate='R1=90' or rotate='R1+=90'")
        rel = r.endswith("+")
        p = part(r.rstrip("+").strip())
        a = units.angle(v) + (float(p.get("rotation", 0)) if rel else 0.0)
        p["rotation"] = a % 360
        done.append("%s rotated to %g deg" % (p["ref"], p["rotation"]))
    if add:
        new = json.loads(add) if isinstance(add, str) else add
        for p in (new if isinstance(new, list) else [new]):
            if not isinstance(p, dict) or not p.get("ref") or not p.get("type"):
                raise ToolFailed("each added part needs ref and type",
                                 "e.g. add='{\"ref\":\"R9\",\"type\":\"resistor\",\"value\":\"1k\",\"at\":\"60mm,0\"}'")
            if p["ref"] in byref:
                raise ToolFailed("%s already exists" % p["ref"], "pick a new reference, or edit it with value/move")
            parts.append(p)
            byref[p["ref"]] = p
            done.append("added %s (%s)" % (p["ref"], p["type"]))
    for r in [x.strip() for x in str(remove or "").replace(";", ",").split(",") if x.strip()]:
        parts.remove(part(r))
        del byref[r]
        for n in nets:
            n[1] = [x for x in n[1] if x.split(".")[0] != r]
        done.append("removed %s" % r)
    pins_moved = []
    for it in _split(disconnect):
        for pin in [x.strip() for x in it.split(",") if x.strip()]:
            hit = [n for n in nets if pin in n[1]]
            if not hit:
                raise ToolFailed("%s is not on any net" % pin, "connected pins look like R1.1, U1.VDD")
            for n in hit:
                n[1].remove(pin)
            done.append("%s disconnected from %s" % (pin, hit[0][0]))
    for it in _split(connect):
        nm, v = _kv(it, "connect", "connect='LED=U1.PB7,R4.1'")
        pins = [x.strip() for x in v.split(",") if x.strip()]
        if not pins:
            raise ToolFailed("connect %s names no pins" % nm, "e.g. connect='LED=U1.PB7,R4.1'")
        net = next((n for n in nets if n[0] == nm), None)
        if net is None:
            net = [nm, []]
            nets.append(net)
        for pin in pins:
            for n in nets:
                if n is not net and pin in n[1]:
                    n[1].remove(pin)
                    pins_moved.append("%s left %s" % (pin, n[0]))
            if pin not in net[1]:
                net[1].append(pin)
        done.append("%s on net %s" % (", ".join(pins), nm))
    if not done:
        raise ToolFailed("nothing to change", "give value=, rename_net=, move=, rotate=, add=, remove=, connect= "
                                              "or disconnect=")
    data["nets"] = [n for n in nets if n[1]]
    wires, labs, page = sch.redraw(d, g, data)
    return {"id": g.Label, "summary": "%s: %s%s; redrawn with %d parts, %d nets%s" % (
        g.Label, "; ".join(done), (" (" + ", ".join(pins_moved) + ")") if pins_moved else "", len(parts),
        len(data["nets"]), ("; page " + page) if page else ""), "page": page}


# ================================================================== erc
SOURCE_PIN = re.compile(r"(^|[-_])(V?OUT|VO|VREG|REG)\b", re.I)


_SUPPLY = re.compile(r"^(A?GND\w*|V(CC|DD|EE|SS|BAT|IN|BUS|SYS|MOT)\w*|\+?\d+(\.\d+)?V\d*|\d+V\d+)$", re.I)


def _is_power(nm):
    """A supply rail (GND, VCC, 3V3, 5V, VBAT...), not a signal that merely starts with V (VCAP1)."""
    return nm.upper() in sch.POWER or bool(_SUPPLY.match(nm))


def _at(xy):
    return "%s, %s" % (units.fmt_len(xy[0]), units.fmt_len(xy[1])) if xy else "?"


@tool("erc", "Electrical rules check of a schematic (read-only): unconnected pins, single-pin nets, power nets with "
      "no source, pins on two nets, overlapping or touching labels; each issue with its location", mutates=False)
def erc(ref=None, limit=40):
    _d, g, data = _data(ref)
    parts, nets, pins = data["parts"], data["nets"], data.get("pins", {})
    idx = pin_index(parts)
    issues = []
    used = {}
    for nm, members in nets:
        for m in members:
            key = idx.get(m)
            if key is None:
                issues.append({"kind": "unknown pin", "what": "net %s names %s, which no part has" % (nm, m)})
                continue
            if key in used and used[key] != nm:
                issues.append({"kind": "short", "what": "%s is on two nets: %s and %s" % (m, used[key], nm),
                               "at": _at(pins.get(m))})
            used[key] = nm
    for p in parts:
        for num, names, _s in part_pins(p):
            if (p["ref"], num) in used or names & {"NC", "N/C", "DNC"}:
                continue
            nice = sorted(names, key=lambda x: (x.isdigit(), x))[0]
            issues.append({"kind": "unconnected pin", "what": "%s.%s is not connected" % (p["ref"], nice),
                           "at": _at(pins.get("%s.%s" % (p["ref"], num)) or pins.get("%s.%s" % (p["ref"], nice)))})
    kinds = {p["ref"]: p["type"] for p in parts}
    for nm, members in nets:
        if len(members) == 1:
            issues.append({"kind": "single-pin net", "what": "net %s connects only %s" % (nm, members[0]),
                           "at": _at(pins.get(members[0]))})
        if _is_power(nm):
            src = [m for m in members if kinds.get(m.split(".")[0]) in ("connector", "battery")
                   or p_source(parts, m) or SOURCE_PIN.search(m.split(".", 1)[-1])]
            if not src:
                issues.append({"kind": "power without source",
                               "what": "power net %s has no source (no connector, battery or regulator output)" % nm,
                               "at": _at(pins.get(members[0]) if members else None)})
    boxes = data.get("texts", [])
    for i in range(len(boxes)):
        a = boxes[i]
        for b in boxes[i + 1:]:
            gx = max(a[1], b[1]) - min(a[3], b[3])
            gy = max(a[2], b[2]) - min(a[4], b[4])
            gap = max(gx, gy)
            if gap < 0.2:
                issues.append({"kind": "overlapping labels" if gap < -0.05 else "touching labels",
                               "what": "'%s' and '%s' %s" % (a[0], b[0], "overlap" if gap < -0.05 else "touch"),
                               "at": _at((a[1], a[2]))})
    counts = {}
    for x in issues:
        counts[x["kind"]] = counts.get(x["kind"], 0) + 1
    summ = ", ".join("%d %s" % (v, k) for k, v in sorted(counts.items())) or "no problems found"
    kicad = None
    try:   # KiCad's own ERC when it is installed; ours stays as the quick, approximate one
        from . import kicad_backend
        kicad = kicad_backend.erc_schematic(data)
    except Exception as e:
        kicad = {"error": str(e)[:200]}
    if kicad is not None:
        summ += " | KiCad ERC: %s" % (kicad.get("error") or "%d error(s), %d warning(s)" % (
            kicad.get("errors", 0), kicad.get("warnings", 0)))
    return {"id": g.Label, "kicad": kicad, "summary": "ERC of %s (%d parts, %d nets): %s" % (g.Label, len(parts), len(nets), summ),
            "counts": counts, "issues": issues[:int(limit)], "more": max(0, len(issues) - int(limit))}


def p_source(parts, member):
    r = member.split(".")[0]
    return any(p["ref"] == r and p.get("source") for p in parts)


# ================================================================== BOM and netlist
def _out_path(path, d, stem, ext):
    if path:
        p = os.path.expanduser(str(path))
    else:
        base = os.path.dirname(d.FileName) if d.FileName else tempfile.gettempdir()
        p = os.path.join(base, re.sub(r"[^\w.-]+", "_", stem).strip("_") + ext)
    if not p.lower().endswith(ext):
        p += ext
    os.makedirs(os.path.dirname(os.path.abspath(p)), exist_ok=True)
    return p


@tool("elec_bom", "Electronics parts list from a schematic: references, value, footprint and quantity per line, "
      "written as CSV (path=...csv, default next to the model)", mutates=False)
def elec_bom(ref=None, path=None):
    d, g, data = _data(ref)
    rows = {}
    for p in data["parts"]:
        fid, _b = footprint(p)
        key = (p["type"], str(p.get("value", "")), fid)
        rows.setdefault(key, []).append(p["ref"])
    lines = sorted(([", ".join(sorted(v, key=_natural)), k[1], k[2], len(v), k[0]] for k, v in rows.items()),
                   key=lambda r: _natural(r[0]))
    p = _out_path(path, d, g.Label + " BOM", ".csv")
    with open(p, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["References", "Value", "Footprint", "Qty", "Type"])
        w.writerows(lines)
    return {"id": g.Label, "path": p, "summary": "BOM of %s: %d lines, %d parts -> %s" % (
        g.Label, len(lines), len(data["parts"]), p),
        "lines": [{"refs": r[0], "value": r[1], "footprint": r[2], "qty": r[3]} for r in lines[:30]]}


def _q(s):
    return '"%s"' % str(s).replace("\\", "\\\\").replace('"', '\\"')


@tool("netlist", "Export a schematic's netlist: format=kicad (.net, KiCad's PCB editor imports it), csv or text; "
      "path=... (default next to the model)", mutates=False)
def netlist(ref=None, path=None, format="kicad"):
    fmt = str(format).lower()
    if fmt not in ("kicad", "csv", "text"):
        raise ToolFailed("unknown format %r" % format, "formats: kicad, csv, text")
    d, g, data = _data(ref)
    idx = pin_index(data["parts"])
    nets = []
    for nm, members in data["nets"]:
        nodes = []
        for m in members:
            if m not in idx:
                raise ToolFailed("net %s names unknown pin %s" % (nm, m), "run erc, then fix it with schematic_edit")
            if idx[m] not in nodes:
                nodes.append(idx[m])
        nets.append((nm, nodes))
    ext = {"kicad": ".net", "csv": ".csv", "text": ".txt"}[fmt]
    p = _out_path(path, d, g.Label + " netlist", ext)
    if fmt == "kicad":
        out = ['(export (version "E")', '  (design (source %s) (tool "FreeCAD AI Bridge"))' % _q(g.Label),
               "  (components"]
        for part in data["parts"]:
            out.append("    (comp (ref %s) (value %s) (footprint %s))" % (
                _q(part["ref"]), _q(part.get("value", "")), _q(footprint(part)[0])))
        out.append("  )")
        out.append("  (nets")
        for i, (nm, nodes) in enumerate(nets, 1):
            out.append("    (net (code %s) (name %s)" % (_q(i), _q(nm)))
            out += ["      (node (ref %s) (pin %s))" % (_q(r), _q(n)) for r, n in nodes]
            out.append("    )")
        out.append("  )")
        out.append(")")
        txt = "\n".join(out) + "\n"
    elif fmt == "csv":
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["Net", "Ref", "Pin"])
        for nm, nodes in nets:
            w.writerows([nm, r, n] for r, n in nodes)
        txt = buf.getvalue()
    else:
        txt = "".join("%s: %s\n" % (nm, " ".join("%s.%s" % rn for rn in nodes)) for nm, nodes in nets)
    with open(p, "w", encoding="utf-8") as f:
        f.write(txt)
    return {"id": g.Label, "path": p, "summary": "netlist of %s (%s): %d nets, %d parts -> %s" % (
        g.Label, fmt, len(nets), len(data["parts"]), p)}


# ================================================================== pcb
@tool("pcb", "Simple 2-layer PCB from a schematic: board outline (FR-4, thickness), footprints placed as 3D parts, "
      "copper pads, traces for every net (top = horizontal runs, bottom = vertical, vias at the bends), M3 mounting "
      "holes; width/height fix the board size; step=path also writes a STEP of the board")
def pcb(ref=None, width=None, height=None, thickness="1.6mm", holes=1, clearance="2.5mm", step=None, name=None):
    d, g, data = _data(ref)
    parts = data["parts"]
    T = units.length(thickness)
    gap = units.length(clearance)
    if not 0.2 <= T <= 5:
        raise ToolFailed("board thickness %s is not a PCB" % units.fmt_len(T), "typical: 1.6mm (0.8mm to 2.4mm)")
    holes = units.boolean(holes, "holes")
    margin = 7.0 if holes else 3.0
    from . import elec2
    order = sorted(parts, key=lambda p: (-round(units.point(p["at"]).y / 20.0), units.point(p["at"]).x))
    pk = {p["ref"]: elec2.part_package(p) for p in parts}
    ext = {r: elec2.extent(k["pads"], k["body"]) for r, k in pk.items()}
    area = sum((2 * ex + gap) * (2 * ey + gap) for ex, ey in ext.values())
    W = units.length(width) if width else max(30.0, math.sqrt(area * 1.6) + 2 * margin)
    # shelf packing: rows left to right, the tallest part sets the row height
    place, x, y, row = {}, margin, margin, 0.0
    for p in order:
        ex, ey = ext[p["ref"]]
        fw, fh = 2 * ex + gap, 2 * ey + gap
        if x + fw > W - margin + 1e-6 and x > margin:
            x, y, row = margin, y + row, 0.0
        if fw > W - 2 * margin:
            raise ToolFailed("%s (%.1f mm) does not fit a %s wide board" % (p["ref"], fw, units.fmt_len(W)),
                             "make width larger, e.g. width=%dmm" % int(fw + 2 * margin + 1))
        place[p["ref"]] = (x + fw / 2, y + fh / 2)
        x += fw
        row = max(row, fh)
    need = y + row + margin
    H = units.length(height) if height else max(need, 30.0)
    if need > H + 1e-6:
        raise ToolFailed("the %d parts need a %s x %s board" % (len(parts), units.fmt_len(W), units.fmt_len(need)),
                         "give height=%dmm or more, a wider width=, or a smaller clearance=" % int(math.ceil(need)))
    label = name or "PCB " + (data.get("title") or g.Label)
    grp = elec2.board_group(d, label)
    hole_pts = [(4.0, 4.0), (W - 4.0, 4.0), (W - 4.0, H - 4.0), (4.0, H - 4.0)] if holes else []
    board = elec2.new_board(parts, data["nets"], g.Label, place, W, H, T, hole_pts)
    pads_at = {(q["ref"], q["n"]): (q["x"], q["y"]) for q in elec2.abs_pads(board)}
    idx = pin_index(parts)
    segs, vias, routed = [], [], 0
    for nm, members in data["nets"]:
        pts = []
        for m in members:
            k = idx.get(m)
            if k in pads_at and pads_at[k] not in pts:
                pts.append(pads_at[k])
        if len(pts) < 2:
            continue
        routed += 1
        w = 0.5 if _is_power(nm) else 0.25
        chain, rest = [min(pts)], [q for q in pts if q != min(pts)]
        while rest:   # nearest neighbour chain
            nxt = min(rest, key=lambda q: abs(q[0] - chain[-1][0]) + abs(q[1] - chain[-1][1]))
            chain.append(nxt)
            rest.remove(nxt)
        for a, b in zip(chain, chain[1:]):
            corner = (b[0], a[1])
            if abs(a[0] - b[0]) > 1e-6:
                segs.append((nm, "top", a, corner, w))
            if abs(a[1] - b[1]) > 1e-6:
                segs.append((nm, "bottom", corner, b, w))
                vias += [(nm,) + corner, (nm,) + b] if abs(a[0] - b[0]) > 1e-6 else [(nm,) + a, (nm,) + b]
    board["tracks"] = [[s_[0], "F" if s_[1] == "top" else "B", s_[2][0], s_[2][1], s_[3][0], s_[3][1], s_[4]]
                       for s_ in segs]
    seen = set()
    for v in vias:
        k = (round(v[1], 3), round(v[2], 3))
        if k not in seen:
            seen.add(k)
            board["vias"].append([v[0], k[0], k[1], 0.3, 0.8])
    elec2.draw_board(d, grp, board)
    vias = board["vias"]
    clash = 0
    for i, a in enumerate(segs):
        for b in segs[i + 1:]:
            if a[0] != b[0] and a[1] == b[1] and _overlap(a, b):
                clash += 1
    res = {"id": grp.Label, "board": "%s x %s" % (units.fmt_len(W), units.fmt_len(H)), "clashes": clash,
           "summary": "%s: %s x %s x %s 2-layer board, %d footprints, %d nets routed in %d traces with %d vias%s"
                      % (grp.Label, units.fmt_len(W), units.fmt_len(H), units.fmt_len(T), len(parts), routed,
                         len(segs), len(vias), ", 4 M3 mounting holes" if holes else "")}
    res["summary"] += ("; %d places where traces of different nets cross on one layer (simple router: run pcb_route "
                       "for a clean routing)" % clash) if clash else "; no same-layer trace crossings"
    res["kicad"] = ("skipped: the kicadStepUpMod add-on needs the FreeCAD GUI and cannot load headless; use netlist "
                    "format=kicad (KiCad's PCB editor imports it) and step=... for the 3D board")
    if step:
        import Import
        d.recompute()
        sp = os.path.expanduser(str(step))
        if not sp.lower().endswith((".step", ".stp")):
            sp += ".step"
        os.makedirs(os.path.dirname(os.path.abspath(sp)), exist_ok=True)
        Import.export(list(grp.Group), sp)
        res["step"] = sp
        res["summary"] += "; STEP %s" % sp
    return res


def _overlap(a, b):
    ra = (min(a[2][0], a[3][0]) - a[4] / 2, max(a[2][0], a[3][0]) + a[4] / 2,
          min(a[2][1], a[3][1]) - a[4] / 2, max(a[2][1], a[3][1]) + a[4] / 2)
    rb = (min(b[2][0], b[3][0]) - b[4] / 2, max(b[2][0], b[3][0]) + b[4] / 2,
          min(b[2][1], b[3][1]) - b[4] / 2, max(b[2][1], b[3][1]) + b[4] / 2)
    return ra[0] < rb[1] and rb[0] < ra[1] and ra[2] < rb[3] and rb[2] < ra[3]


# ================================================================== view: area focus, named views, clipping
def _bbox(o):
    bb = FreeCAD.BoundBox()
    for x in [o] + core._contents(o):
        sh = getattr(x, "Shape", None)
        try:
            if sh is not None and not sh.isNull() and x.TypeId not in core.GROUPS:
                bb.add(sh.BoundBox)
        except Exception:
            pass
    return bb


_HW = {"left": (0, 1), "right": (1, 1), "center": (0.5, 1), "centre": (0.5, 1), "middle": (0.5, 1)}
_VW = {"bottom": (0, 1), "top": (1, 1)}
_KW = {"quarter": 4, "half": 2, "third": 3}


def fraction(words):
    """'top-left quarter' -> (x0, x1, y0, y1) as fractions of the sheet."""
    toks = [t for t in re.split(r"[\s\-_,]+", str(words).lower().strip()) if t and t not in ("the", "of")]
    if not toks or toks in (["whole"], ["all"], ["full"]):
        return 0.0, 1.0, 0.0, 1.0
    bad = [t for t in toks if t not in _HW and t not in _VW and t not in _KW]
    if bad:
        raise ToolFailed("cannot read %r in %r" % (bad[0], words),
                         "use words like 'top-left quarter', 'top half', 'right third', 'center', 'whole'")
    h = [t for t in toks if t in ("left", "right")]
    v = [t for t in toks if t in _VW]
    mid = any(t in ("center", "centre", "middle") for t in toks)
    k = [_KW[t] for t in toks if t in _KW]
    k = k[0] if k else 2
    if k == 4 and h and v:
        k = 2   # top-left quarter = half of each side

    def span(side, n):
        if side in ("left", "bottom"):
            return 0.0, 1.0 / n
        if side in ("right", "top"):
            return 1 - 1.0 / n, 1.0
        return 0.5 - 0.5 / n, 0.5 + 0.5 / n

    x0, x1 = span(h[0], k) if h else (span("mid", k) if mid else (0.0, 1.0))
    y0, y1 = span(v[0], k) if v else (span("mid", k) if mid else (0.0, 1.0))
    return x0, x1, y0, y1


def region(area=None, at=None, width=None, height=None):
    """(centre Vector, width mm, height mm, what) of an area spec."""
    d = FreeCAD.ActiveDocument
    if d is None:
        raise ToolFailed("no document open")
    if area:
        frac, sep, target = str(area).partition(" of ")
        if not sep:
            frac, target = "", str(area)
        o = _obj(target.strip())
        bb = _bbox(o)
        if not bb.isValid():
            raise ToolFailed("%s has no geometry to look at" % o.Label, "pick a sheet group, part or component")
        x0, x1, y0, y1 = fraction(frac)
        c = Vector(bb.XMin + (x0 + x1) / 2 * bb.XLength, bb.YMin + (y0 + y1) / 2 * bb.YLength, bb.Center.z)
        w, h = max((x1 - x0) * bb.XLength, 1.0), max((y1 - y0) * bb.YLength, 1.0)
        if width:   # keep the area's shape unless a height is given too
            nw = units.length(width)
            w, h = nw, units.length(height) if height else h * nw / w
        return c, w, h, "%s of %s" % (frac.strip() or "all", o.Label)
    if at is None:
        raise ToolFailed("say where to look", "give at='120,40' (with width='300mm') or area='top-left quarter of "
                                              "<sheet label>'")
    c = units.point(at)
    w = units.length(width) if width else 100.0
    h = units.length(height) if height else w
    if w <= 0 or h <= 0:
        raise ToolFailed("width and height must be above 0", "e.g. width='300mm'")
    return c, w, h, "point %s, %s, %s" % tuple(units.fmt_len(v) for v in (c.x, c.y, c.z))


def _apply_region(c, w, h, view):
    import FreeCADGui as Gui
    v = Gui.ActiveDocument.ActiveView
    v.setCameraType("Orthographic")
    getattr(v, VIEWS[view])()
    sw, sh = v.getSize()
    asp = sw / float(max(sh, 1))
    dv = v.getViewDirection()
    dv.normalize()
    cam = v.getCameraNode()
    dist = max(w, h) * 2 + 1000.0
    p = c - dv * dist
    cam.position.setValue(p.x, p.y, p.z)
    cam.focalDistance.setValue(dist)
    cam.nearDistance.setValue(0.1)
    cam.farDistance.setValue(dist * 4 + 1e6)
    cam.height.setValue(max(h, w / asp) * 1.05)


def _region_res(c, w, h, what, view, verb):
    res = {"center": "%s, %s, %s" % tuple(units.fmt_len(v) for v in (c.x, c.y, c.z)),
           "width": units.fmt_len(w), "height": units.fmt_len(h), "applied": bool(FreeCAD.GuiUp)}
    res["summary"] = "%s %s (%s x %s around %s, %s view)%s" % (
        verb, what, res["width"], res["height"], res["center"], view,
        "" if FreeCAD.GuiUp else "; no window open (headless), so only worked out, not shown")
    return res


@tool("focus_area", "Point the USER'S view at an area: area='top-left quarter of <sheet>' (quarter/half/third, "
      "left/right/top/bottom/center) or at='x,y[,z]' with width='300mm' (height optional); view=top (default), "
      "front, iso...", mutates=False)
def focus_area(area=None, at=None, width=None, height=None, view="top"):
    view = check_view(view)
    c, w, h, what = region(area, at, width, height)
    if FreeCAD.GuiUp:
        _apply_region(c, w, h, view)
    return _region_res(c, w, h, what, view, "the user's view shows" if FreeCAD.GuiUp else "view of")


def _meta(d, key, default):
    try:
        return json.loads(d.Meta.get(key, "")) if d.Meta.get(key) else default
    except ValueError:
        return default


def _set_meta(d, key, val):
    m = dict(d.Meta)
    m[key] = json.dumps(val)
    d.Meta = m


@tool("named_view", "Save and restore camera views by name: action=save|restore|list|delete name=...; save keeps "
      "the user's current camera, or an area spec (area=/at=/width=/view=) to frame later", mutates=False)
def named_view(action="list", name=None, area=None, at=None, width=None, view="top"):
    d = FreeCAD.ActiveDocument
    if d is None:
        raise ToolFailed("no document open")
    act = str(action).lower()
    if act not in ("save", "restore", "list", "delete"):
        raise ToolFailed("unknown action %r" % action, "actions: save, restore, list, delete")
    views = _meta(d, "AIViews", {})
    if act == "list":
        return {"summary": ("%d saved views: %s" % (len(views), ", ".join(sorted(views)))) if views
                else "no saved views; save one with named_view action=save name=...", "views": sorted(views)}
    if not name:
        raise ToolFailed("give name=...", "saved: " + (", ".join(sorted(views)) or "none"))
    if act == "save":
        entry = {}
        if area or at:
            c, w, h, what = region(area, at, width, height=None)
            entry = {"area": area, "at": at, "width": width, "view": check_view(view), "what": what}
        elif FreeCAD.GuiUp:
            import FreeCADGui as Gui
            entry = {"camera": Gui.ActiveDocument.ActiveView.getCamera(), "what": "the camera as it was"}
        else:
            raise ToolFailed("no window open, so there is no camera to save",
                             "give what to frame: area='top half of <sheet>' or at='x,y' width='300mm'")
        views[name] = entry
        _set_meta(d, "AIViews", views)
        return {"id": name, "summary": "saved view %r: %s" % (name, entry["what"])}
    if name not in views:
        raise ToolFailed("no saved view %r" % name, "saved: " + (", ".join(sorted(views)) or "none"))
    if act == "delete":
        del views[name]
        _set_meta(d, "AIViews", views)
        return {"id": name, "summary": "deleted view %r; %d left" % (name, len(views))}
    e = views[name]
    if e.get("camera"):
        if not FreeCAD.GuiUp:
            return {"id": name, "applied": False, "summary": "view %r is a saved camera; no window open to show it"
                                                             % name}
        import FreeCADGui as Gui
        Gui.ActiveDocument.ActiveView.setCamera(e["camera"])
        return {"id": name, "applied": True, "summary": "the user's view is back at %r" % name}
    c, w, h, what = region(e.get("area"), e.get("at"), e.get("width"))
    if FreeCAD.GuiUp:
        _apply_region(c, w, h, e.get("view", "top"))
    res = _region_res(c, w, h, what, e.get("view", "top"), "restored %r:" % name)
    res["id"] = name
    return res


KEEP = {"below": (0, 0, -1), "above": (0, 0, 1), "north": (0, 1, 0), "south": (0, -1, 0), "east": (1, 0, 0),
        "west": (-1, 0, 0)}


@tool("clip_plane", "Section/clipping plane in the USER'S view: state=on|off, at=height ('1.2m') or point "
      "'x,y,z', keep=below (plan cut, default), above, north, south, east, west or a direction 'x,y,z'", mutates=False)
def clip_plane(state="on", at=None, keep="below"):
    on = units.boolean(state, "state")
    if on:
        if at is None:
            raise ToolFailed("give at= where to cut", "e.g. at='1.2m' (a height) or at='0,2m,0' with keep=north")
        s = str(at)
        p = units.point(at) if ("," in s or isinstance(at, (list, tuple))) else Vector(0, 0, units.length(at))
        k = str(keep).lower().strip()
        if k in KEEP:
            n = Vector(*KEEP[k])
        else:
            try:
                n = Vector(*[float(x) for x in k.split(",")])
            except ValueError:
                raise ToolFailed("unknown keep %r" % keep, "keep: %s, or a direction like '0,0,-1'" % ", ".join(KEEP))
            if n.Length < 1e-9 or len(k.split(",")) != 3:
                raise ToolFailed("keep direction %r is not a direction" % keep, "e.g. keep='1,0,0'")
        n.normalize()
    if FreeCAD.GuiUp:
        import FreeCADGui as Gui
        v = Gui.ActiveDocument.ActiveView
        v.toggleClippingPlane(0)
        if on:
            v.toggleClippingPlane(1, False, True, FreeCAD.Placement(p, FreeCAD.Rotation(Vector(0, 0, -1), n)))
    if not on:
        return {"summary": "clipping plane off" + ("" if FreeCAD.GuiUp else " (no window open)"),
                "applied": bool(FreeCAD.GuiUp)}
    return {"applied": bool(FreeCAD.GuiUp), "summary": "clipping plane at %s, keeping the side %s%s" % (
        ", ".join(units.fmt_len(c) for c in (p.x, p.y, p.z)), keep,
        "" if FreeCAD.GuiUp else " (no window open, so not shown)")}


BACKGROUNDS = {"white": (1, 1, 1), "black": (0, 0, 0)}
GRADIENTS = {"grey": ((0.66, 0.66, 0.68), (0.4, 0.4, 0.42)), "gray": ((0.66, 0.66, 0.68), (0.4, 0.4, 0.42)),
             "dark": ((0.05, 0.05, 0.06), (0.26, 0.26, 0.28)), "gradient": ((0.55, 0.7, 0.88), (1, 1, 1)),
             "default": ((51 / 255.0, 51 / 255.0, 101 / 255.0), (171 / 255.0, 171 / 255.0, 193 / 255.0))}
BG_BOOLS = ("Gradient", "RadialGradient", "UseBackgroundColorMid")
BG_COLORS = ("BackgroundColor", "BackgroundColor2", "BackgroundColor3", "BackgroundColor4")


def _pack(c):
    return (int(round(c[0] * 255)) << 24) | (int(round(c[1] * 255)) << 16) | (int(round(c[2] * 255)) << 8) | 0xFF


def _bg_backup_path():
    cfg = FreeCAD.ConfigGet("UserParameter") or ""
    base = os.path.dirname(cfg) if cfg else FreeCAD.getUserConfigDir()
    return os.path.join(base, "aibridge_background_backup.json")


def _bg_snapshot(p):
    bools, cols = set(p.GetBools()), set(p.GetUnsigneds())
    return {"bools": {k: p.GetBool(k) for k in BG_BOOLS if k in bools},
            "colors": {k: p.GetUnsigned(k) for k in BG_COLORS if k in cols}}


@tool("background", "Background of the USER'S 3D view: style=white, black, grey (mid-grey gradient), dark (near-black "
      "gradient), gradient (sky blue to white), a colour '#rrggbb', default (FreeCAD's factory gradient) or restore "
      "(what the user had before the first change)", mutates=False)
def background(style="white"):
    s = str(style).lower().strip()
    plain = grad = None
    if s in BACKGROUNDS:
        plain = BACKGROUNDS[s]
    elif re.match(r"^#?[0-9a-f]{6}$", s):
        h = s.lstrip("#")
        plain = tuple(int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4))
    elif s in GRADIENTS:
        grad = GRADIENTS[s]
    elif s not in ("restore", "previous"):
        raise ToolFailed("unknown background %r" % style, "styles: white, black, grey, dark, gradient, default, restore,"
                         " or '#rrggbb'")
    p = FreeCAD.ParamGet("User parameter:BaseApp/Preferences/View")
    bk = _bg_backup_path()
    if s in ("restore", "previous"):
        if not os.path.isfile(bk):
            raise ToolFailed("nothing to restore: the background was not changed by the AI (or was already restored)",
                             "pick a style: white, grey, dark, gradient, default")
        old = json.load(open(bk))
        for k in BG_BOOLS:
            if k in old["bools"]:
                p.SetBool(k, bool(old["bools"][k]))
            else:
                p.RemBool(k)
        for k in BG_COLORS:
            if k in old["colors"]:
                p.SetUnsigned(k, int(old["colors"][k]))
            else:
                p.RemUnsigned(k)
        os.remove(bk)
        return {"applied": bool(FreeCAD.GuiUp), "summary": "background restored to the user's own settings (%s)" % (
            "gradient" if old["bools"].get("Gradient") else "plain colour")}
    if not os.path.isfile(bk):   # the user's own settings, saved once before the first change
        os.makedirs(os.path.dirname(bk), exist_ok=True)
        with open(bk, "w") as f:
            json.dump(_bg_snapshot(p), f)
    p.SetBool("RadialGradient", False)
    p.SetBool("UseBackgroundColorMid", False)
    if plain:
        p.SetUnsigned("BackgroundColor", _pack(plain))
        p.SetBool("Gradient", False)
    else:
        p.SetUnsigned("BackgroundColor2", _pack(grad[0]))
        p.SetUnsigned("BackgroundColor3", _pack(grad[1]))
        p.SetBool("Gradient", True)
    return {"applied": bool(FreeCAD.GuiUp), "summary": "background %s%s; background style=restore puts the user's own "
            "back" % (s, "" if FreeCAD.GuiUp else " (no window open; it applies when the app shows the model)")}


def _ancestors(o):
    out = []
    for p in o.InList:
        if o in (getattr(p, "Group", None) or []):
            out += [p] + _ancestors(p)
    return out


def _set_vis(o, on):
    o.Visibility = on
    vo = getattr(o, "ViewObject", None)
    if vo is not None:
        vo.Visibility = on


@tool("isolate_view", "Show only some objects in the USER'S view (refs = labels or 'A,B'; groups bring their "
      "contents); restore=1 shows everything that isolate hid", mutates=False)
def isolate_view(refs=None, restore=0):
    d = FreeCAD.ActiveDocument
    if d is None:
        raise ToolFailed("no document open")
    hidden = _meta(d, "AIIsolate", [])
    if units.boolean(restore, "restore"):
        back = [d.getObject(n) for n in hidden if d.getObject(n) is not None]
        for o in back:
            _set_vis(o, True)
        _set_meta(d, "AIIsolate", [])
        return {"summary": "showed again %d object(s) that isolate hid" % len(back) if back else
                "nothing was isolated", "shown": len(back)}
    names = core._refs(refs)
    if not names:
        raise ToolFailed("give refs= to keep visible", "e.g. refs='Ground floor' or refs='Wall, Roof'; restore=1 to "
                                                       "show all again")
    keep = []
    for r in names:
        o = _obj(r)
        keep += [o] + core._contents(o) + _ancestors(o)
    keep = set(x.Name for x in keep)
    for n in hidden:   # isolating again starts from the full model
        if d.getObject(n) is not None:
            _set_vis(d.getObject(n), True)
    now = []
    for o in d.Objects:
        if o.Name in keep or o.TypeId.startswith("TechDraw::") or "Visibility" not in o.PropertiesList:
            continue
        if o.Visibility:
            _set_vis(o, False)
            now.append(o.Name)
    _set_meta(d, "AIIsolate", sorted(set(now) | set(hidden)))
    return {"summary": "only %s shown (%d object(s) hidden; isolate_view restore=1 brings them back)" % (
        ", ".join(names), len(now)), "hidden": len(now)}


# ================================================================== inspect
def _kind(o):
    pr = getattr(o, "Proxy", None)
    t = getattr(pr, "Type", None) if pr is not None else None
    return t if isinstance(t, str) and t else o.TypeId.split("::")[-1]


def _row(o):
    r = {"label": o.Label, "type": _kind(o)}
    pl = getattr(o, "Placement", None)
    if isinstance(pl, FreeCAD.Placement):
        b = pl.Base
        r["pos"] = "%s, %s, %s" % tuple(units.fmt_len(v) for v in (b.x, b.y, b.z))
    bb = _bbox(o) if o.TypeId in core.GROUPS else None
    sh = getattr(o, "Shape", None)
    try:
        if bb is None and sh is not None and not sh.isNull():
            bb = sh.BoundBox
    except Exception:
        bb = None
    if bb is not None and bb.isValid():
        r["size"] = " x ".join(units.fmt_len(v) for v in (bb.XLength, bb.YLength, bb.ZLength))
    if getattr(o, "Group", None):
        r["members"] = len(o.Group)
    if not o.Visibility:
        r["hidden"] = True
    return r


@tool("inspect", "List a group's members (read-only): type, label, position and size; ref=group label (none = the "
      "document's top level), kind=type filter (Wall, Text, Wire...), name=label filter ('R*' or a substring), "
      "deep=1 includes nested groups", mutates=False)
def inspect(ref=None, kind=None, name=None, deep=0, limit=50):
    d = FreeCAD.ActiveDocument
    if d is None:
        raise ToolFailed("no document open")
    if ref:
        g = _obj(ref)
        if not hasattr(g, "Group"):
            raise ToolFailed("%s is a %s, not a group" % (g.Label, _kind(g)),
                             "use get_prop ref=%s for one object, or inspect with no ref for the top level" % g.Label)
        items = core._contents(g) if units.boolean(deep, "deep") else list(g.Group)
    else:
        items = [o for o in d.Objects if not o.getParentGroup() and not o.getParentGeoFeatureGroup()]
        if units.boolean(deep, "deep"):
            items = list(d.Objects)
    total = len(items)
    if kind:
        items = [o for o in items if str(kind).lower() in _kind(o).lower() or str(kind).lower() in o.TypeId.lower()]
    if name:
        pat = str(name)
        items = [o for o in items if fnmatch.fnmatch(o.Label, pat) or pat.lower() in o.Label.lower()]
    rows = [_row(o) for o in items[:int(limit)]]
    types = {}
    for o in items:
        types[_kind(o)] = types.get(_kind(o), 0) + 1
    where = g.Label if ref else "top level"
    return {"id": where, "items": rows, "more": max(0, len(items) - int(limit)),
            "summary": "%s: %d of %d member(s) match%s; %s" % (
                where, len(items), total, " (kind=%s, name=%s)" % (kind, name) if kind or name else "",
                ", ".join("%d %s" % (v, k) for k, v in sorted(types.items(), key=lambda kv: -kv[1])[:8]) or "none")}


# ================================================================== documents
def _find_doc(ref):
    if ref is None:
        d = FreeCAD.ActiveDocument
        if d is None:
            raise ToolFailed("no document open", "open_doc path=... or new_doc")
        return d
    docs = FreeCAD.listDocuments()
    for d in docs.values():
        if ref in (d.Name, d.Label) or (d.FileName and ref in (d.FileName, os.path.basename(d.FileName),
                                                               os.path.splitext(os.path.basename(d.FileName))[0])):
            return d
    raise ToolFailed("no open document %r" % ref, "open: " + (", ".join(d.Label for d in docs.values()) or "none"))


@tool("doc_list", "List open documents: name, label, file, object count, unsaved changes, which is active",
      mutates=False)
def doc_list():
    act = FreeCAD.ActiveDocument
    rows = [{"name": d.Name, "label": d.Label, "file": d.FileName or None, "objects": len(d.Objects),
             "modified": core.modified(d), "active": d is act} for d in FreeCAD.listDocuments().values()]
    return {"docs": rows, "summary": "%d open: %s" % (len(rows), ", ".join(
        "%s%s%s" % (r["label"], " (active)" if r["active"] else "", " *unsaved*" if r["modified"] else "")
        for r in rows)) if rows else "no documents open"}


@tool("doc_switch", "Make another open document the active one (doc = name, label or file name)", mutates=False)
def doc_switch(doc):
    d = _find_doc(doc)
    FreeCAD.setActiveDocument(d.Name)
    if FreeCAD.GuiUp:
        import FreeCADGui as Gui
        Gui.setActiveDocument(d.Name)
        try:
            Gui.getDocument(d.Name).activeView()
        except Exception:
            pass
    return {"id": d.Label, "summary": "active document is now %s (%d objects)" % (d.Label, len(d.Objects))}


@tool("doc_close", "Close a document (default the active one); refuses when it has unsaved changes unless save=1 "
      "(save first) or discard=1 (drop them)", mutates=False)
def doc_close(doc=None, save=0, discard=0):
    d = _find_doc(doc)
    save, discard = units.boolean(save, "save"), units.boolean(discard, "discard")
    if save and discard:
        raise ToolFailed("save=1 and discard=1 contradict", "pick one")
    label = d.Label
    if core.modified(d):
        if save:
            if not d.FileName:
                raise ToolFailed("%s was never saved, so save=1 has no file to write" % label,
                                 "save_as path=... first, or discard=1")
            core.save(d)
        elif not discard:
            raise ToolFailed("%s has unsaved changes" % label, "save=1 to save then close, discard=1 to drop them, "
                                                               "or save_as path=... first")
    FreeCAD.closeDocument(d.Name)
    rest = list(FreeCAD.listDocuments().values())
    if rest and FreeCAD.ActiveDocument is None:
        FreeCAD.setActiveDocument(rest[0].Name)
    act = FreeCAD.ActiveDocument
    return {"id": label, "summary": "closed %s%s; active: %s" % (label, " (saved)" if save else (
        " (changes dropped)" if discard else ""), act.Label if act else "none")}


@tool("save_as", "Save the active document under a new file (path=...FCStd); copy=1 writes a copy and keeps "
      "working on the current file", mutates=False)
def save_as(path, copy=0):
    d = _find_doc(None)
    if not path:
        raise ToolFailed("give path=...", "e.g. path='~/Documents/house v2.FCStd'")
    fn, _rep = core.save(d, path, units.boolean(copy, "copy"))
    return {"id": d.Label, "path": fn, "summary": ("wrote a copy %s; still working on %s" % (fn, d.FileName or
                                                   "the unsaved document")) if units.boolean(copy, "copy")
            else "saved as %s" % fn}


SYSTEMS = {"metric": "Standard (mm, kg, s, \xb0)", "mm": "Standard (mm, kg, s, \xb0)",
           "m": "MKS (m, kg, s, \xb0)", "metre": "MKS (m, kg, s, \xb0)", "meter": "MKS (m, kg, s, \xb0)",
           "imperial": "Building US (ft-in, sqft, cft)", "ft-in": "Building US (ft-in, sqft, cft)",
           "feet": "Building US (ft-in, sqft, cft)", "inch": "Imperial decimal (in, lb)",
           "in": "Imperial decimal (in, lb)"}


@tool("units", "Set the document's unit system: system=metric (mm), m, imperial/ft-in (feet-inches) or inch; "
      "answers then report lengths that way (report=metric|imperial overrides how results are written)")
def units_tool(system=None, report=None):
    d = _doc()
    if system is None and report is None:
        return {"summary": "unit system: %s; results in %s" % (d.UnitSystem, "feet-inches" if units.doc_imperial(d)
                                                               else "metric"), "system": d.UnitSystem}
    if system is not None:
        key = str(system).lower().strip()
        if key not in SYSTEMS:
            raise ToolFailed("unknown unit system %r" % system, "systems: metric (mm), m, imperial (ft-in), inch")
        want = SYSTEMS[key]
        if want not in d.getEnumerationsOfProperty("UnitSystem"):
            raise ToolFailed("this FreeCAD has no %r unit system" % want)
        d.UnitSystem = want
    if report is not None:
        r = str(report).lower()
        if r not in ("metric", "imperial"):
            raise ToolFailed("unknown report %r" % report, "report: metric or imperial")
        units._LAST[d.Name] = r == "imperial"
    elif system is not None:
        units._LAST[d.Name] = units.doc_imperial(d)
    imp = units.doc_imperial(d) or units._LAST.get(d.Name, False)
    units._IMP[0] = imp
    return {"system": d.UnitSystem, "summary": "unit system %s; results reported in %s (e.g. 3 m = %s)" % (
        d.UnitSystem.split(" (")[0], "feet-inches" if imp else "metric", units.fmt_len(3000))}


# ================================================================== files
IMPORTS = ("dwg", "dxf", "step", "stp", "iges", "igs", "brep", "stl", "obj", "ifc", "svg")
EXPORTS = ("pdf", "svg", "dxf", "dwg", "ifc", "step", "stp", "iges", "igs", "stl", "obj", "glb", "gltf")
ODA_HINT = ("install the free ODA File Converter (opendesign.com -> ODA File Converter, macOS) into /Applications, "
            "then try again; or save the drawing as DXF and use that")


def _oda():
    import importDWG
    return importDWG.get_oda_converter()


@tool("import_file", "Import a file into the open model: DWG (needs the ODA converter), DXF, STEP, IGES, BREP, STL, "
      "OBJ, IFC, SVG; new objects go into a group named after the file (group=... to rename)")
def import_file(path, group=None):
    p = os.path.expanduser(str(path))
    if not os.path.isfile(p):
        raise ToolFailed("no such file %s" % p, "give the full path, e.g. path='~/Downloads/site.dxf'")
    ext = os.path.splitext(p)[1].lower().lstrip(".")
    if ext not in IMPORTS:
        raise ToolFailed("cannot import .%s" % ext, "formats: " + ", ".join(IMPORTS) +
                         ("; SketchUp: export OBJ or DAE from SketchUp first" if ext == "skp" else ""))
    d = _doc()
    before = set(o.Name for o in d.Objects)
    if ext == "dwg":
        if not _oda():
            raise ToolFailed("DWG needs the ODA File Converter, which is not installed", ODA_HINT)
        import importDWG
        importDWG.insert(p, d.Name)
    elif ext == "dxf":
        import importDXF
        importDXF.insert(p, d.Name)
    elif ext in ("step", "stp", "iges", "igs"):
        import Import
        Import.insert(p, d.Name)
    elif ext == "brep":
        import Part
        Part.insert(p, d.Name)
    elif ext in ("stl", "obj"):
        import Mesh
        Mesh.insert(p, d.Name)
    elif ext == "ifc":
        from importers import importIFC
        importIFC.insert(p, d.Name)
    else:
        import importSVG
        importSVG.insert(p, d.Name)
    FreeCAD.setActiveDocument(d.Name)
    d.recompute()
    new = [o for o in d.Objects if o.Name not in before]
    if not new:
        raise ToolFailed("%s held nothing FreeCAD could read" % os.path.basename(p),
                         "check the file opens elsewhere; for DXF save it as R2000-R2018 ASCII")
    g = d.addObject("App::DocumentObjectGroup", "Import")
    g.Label = group or os.path.splitext(os.path.basename(p))[0]
    for o in new:
        if not o.getParentGroup() and not o.getParentGeoFeatureGroup():
            g.addObject(o)
    bb = FreeCAD.BoundBox()
    for o in new:
        sh = getattr(o, "Shape", None)
        try:
            if sh is not None and not sh.isNull():
                bb.add(sh.BoundBox)
        except Exception:
            pass
    size = (" spanning %s x %s x %s" % tuple(units.fmt_len(v) for v in (bb.XLength, bb.YLength, bb.ZLength))
            if bb.isValid() else "")
    return {"id": g.Label, "summary": "imported %s: %d object(s) in group %s%s" % (
        os.path.basename(p), len(new), g.Label, size), "objects": len(new)}


def _is_mesh(o):
    """A mesh, or a link to one (placed library assets share their meshes through links)."""
    if o.TypeId == "App::Link":
        o = o.getLinkedObject(True) or o
    return o.TypeId.startswith("Mesh::")


def _leaves(objs):
    out = []
    for o in objs:
        if o.TypeId in core.GROUPS or o.TypeId.startswith("TechDraw::"):
            out += _leaves(o.Group) if hasattr(o, "Group") else []
        elif o not in out:
            out.append(o)
    return out


def _page(d, ref):
    pages = [o for o in d.Objects if o.TypeId == "TechDraw::DrawPage"]
    if not pages:
        raise ToolFailed("no TechDraw page in this model", "make one with sheet_page, drawing_set or schematic")
    if ref is None:
        if len(pages) == 1:
            return pages[0]
        raise ToolFailed("%d pages; say which" % len(pages), "page=... one of: " + ", ".join(p.Label for p in pages))
    o = _obj(ref)
    if o.TypeId == "TechDraw::DrawPage":
        return o
    hit = [p for p in pages if getattr(p, "AISheet", None) == o.Name]
    if hit:
        return hit[0]
    raise ToolFailed("%s is not a page and has none" % o.Label, "pages: " + ", ".join(p.Label for p in pages))


@tool("export_file", "Export to a file by its extension: pdf/svg (a TechDraw page: page=...), dxf, dwg (needs the "
      "ODA converter), ifc, step, iges, stl, obj, glb/gltf; refs = what to export (default all visible objects)",
      mutates=False)
def export_file(path, refs=None, page=None):
    d = FreeCAD.ActiveDocument
    if d is None:
        raise ToolFailed("no document open")
    p = os.path.expanduser(str(path))
    ext = os.path.splitext(p)[1].lower().lstrip(".")
    if ext not in EXPORTS:
        raise ToolFailed("cannot export .%s" % (ext or "(no extension)"), "end the path with one of: " +
                         ", ".join(EXPORTS))
    os.makedirs(os.path.dirname(os.path.abspath(p)), exist_ok=True)
    if ext in ("pdf", "svg") and (page is not None or ext == "pdf"):
        pg = _page(d, page or refs)
        svg = page_svg(pg)
        if ext == "svg":
            open(p, "w", encoding="utf-8").write(svg)
        elif FreeCAD.GuiUp:
            import TechDrawGui
            TechDrawGui.exportPageAsPdf(pg, p)
        else:
            if any(not getattr(v, "Symbol", "") for v in pg.Views):
                raise ToolFailed("page %s has 3D projection views that need the window to print" % pg.Label,
                                 "run it in the app, or export svg")
            conv = shutil.which("rsvg-convert") or ("/opt/homebrew/bin/rsvg-convert" if os.path.exists(
                "/opt/homebrew/bin/rsvg-convert") else None)
            if not conv:
                raise ToolFailed("no PDF converter without the window", "brew install librsvg, or export svg")
            src = tempfile.NamedTemporaryFile(suffix=".svg", delete=False)
            src.write(svg.encode("utf-8"))
            src.close()
            try:
                subprocess.run([conv, "-f", "pdf", "-o", p, src.name], check=True, capture_output=True, timeout=120)
            finally:
                os.unlink(src.name)
        return {"id": pg.Label, "path": p, "summary": "page %s -> %s (%d KB)" % (
            pg.Label, p, max(1, os.path.getsize(p) // 1024))}
    objs = [_obj(r) for r in core._refs(refs)] if refs else [
        o for o in d.Objects if o.Visibility and not o.getParentGroup() and not o.getParentGeoFeatureGroup()]
    objs = [o for o in _leaves(objs) if getattr(o, "Shape", None) is not None or _is_mesh(o)]
    objs = [o for o in objs if _is_mesh(o) or not o.Shape.isNull()]
    if not objs:
        raise ToolFailed("nothing with geometry to export", "give refs= labels of parts or groups")
    if ext in ("dxf", "dwg", "svg"):
        if ext == "dwg":
            if not _oda():
                raise ToolFailed("DWG needs the ODA File Converter, which is not installed", ODA_HINT + " (or "
                                 "export .dxf, which AutoCAD opens)")
            import importDWG
            importDWG.export(objs, p)
        elif ext == "dxf":
            import importDXF
            importDXF.export(objs, p)
        else:
            import importSVG
            importSVG.export(objs, p)
    elif ext == "ifc":
        # linked floors and furniture parts become real elements in a scratch copy; the file is read back
        from . import storey
        rep = storey.ifc_export(d, p, [o.Name for o in objs] if refs else None)
        rep["objects"] = len(objs)
        return rep
    elif ext in ("step", "stp", "iges", "igs"):
        import Import
        Import.export([o for o in objs if not _is_mesh(o)], p)
    elif ext in ("stl", "obj"):
        import Mesh
        Mesh.export(objs, p)
    else:   # glTF wants triangles: export tessellated copies from a scratch document
        import Import
        cur = d.Name
        tmp = FreeCAD.newDocument("AIExportTmp", hidden=True)
        try:
            cps = []
            for o in objs:
                if _is_mesh(o):
                    continue
                sh = o.Shape.copy()
                sh.tessellate(0.1)
                f = tmp.addObject("Part::Feature", "E")
                f.Shape = sh
                f.Label = o.Label
                cps.append(f)
            Import.export(cps, p)
        finally:
            FreeCAD.closeDocument(tmp.Name)
            FreeCAD.setActiveDocument(cur)
    if not os.path.exists(p) or os.path.getsize(p) == 0:
        raise ToolFailed("the %s exporter wrote nothing" % ext, "check the objects have solid geometry")
    return {"path": p, "summary": "exported %d object(s) to %s (%d KB)" % (
        len(objs), p, max(1, os.path.getsize(p) // 1024)), "objects": len(objs)}


# ================================================================== undo
@tool("undo_steps", "Undo (or redo=1: redo) n steps in one call; one AI tool call = one step", mutates=False)
def undo_steps(n=1, redo=0):
    d = FreeCAD.ActiveDocument
    if d is None:
        raise ToolFailed("no active document")
    n = int(n)
    rd = units.boolean(redo, "redo")
    have = d.RedoCount if rd else d.UndoCount
    if n < 1:
        raise ToolFailed("n must be 1 or more", "e.g. undo_steps n=3")
    if n > have:
        raise ToolFailed("only %d step(s) to %s, asked for %d" % (have, "redo" if rd else "undo", n),
                         "use n=%d or fewer" % have if have else "there is nothing to %s" % ("redo" if rd else "undo"))
    if not rd:
        for nm in d.UndoNames[:n]:   # checked before anything is undone
            core.own_step(nm)
    names = []
    for _i in range(n):
        names.append((d.RedoNames if rd else d.UndoNames)[0])
        d.redo() if rd else d.undo()
    d.recompute()
    return {"summary": "%s %d step(s): %s" % ("redid" if rd else "undid", n, ", ".join(names)),
            "undo_left": d.UndoCount, "redo_left": d.RedoCount}


# ================================================================== argument explanations
_REF = "schematic sheet label (the group the schematic tool made); may be left out when the model has only one"
DOCS = {
    "schematic_edit": {
        "ref": _REF,
        "value": "new values 'REF=value', ';' between several: 'R1=4.7k; C3=10uF'",
        "rename_net": "'OLD=NEW'; renaming onto an existing net merges the two",
        "move": "'REF=x,y' places the part's centre (units ok: 'R1=40mm,20mm'); 'REF+=dx,dy' nudges it",
        "rotate": "'REF=90' sets the rotation in degrees; 'REF+=90' turns it further",
        "add": "JSON part like the schematic tool takes: {\"ref\":\"R9\",\"type\":\"resistor\",\"value\":\"1k\","
               "\"at\":\"60mm,0\"} (or a list of them); connect it with connect=",
        "remove": "references to delete, 'R1' or 'R1,C2'; their pins leave every net",
        "connect": "'NET=PIN,PIN' adds pins to a net (made if new); a pin on another net moves over: "
                   "'LED=U1.PB7,R4.1'",
        "disconnect": "pins to take off their nets: 'R1.1' or 'R1.1,U1.5'",
        "example": "schematic_edit value='R4=470' rename_net='LED=STATUS_LED' move='D1=90mm,-60mm'"},
    "erc": {"ref": _REF, "limit": "most issues to list (default 40; counts cover all)",
            "result": "issues: kind (unconnected pin, single-pin net, power without source, short, overlapping or "
                      "touching labels), what, at (location on the sheet). Pins named NC are skipped; a power net is "
                      "fed by a connector, a battery, a pin named OUT/VOUT/VREG, or a part with \"source\":true",
            "example": "erc ref='Flight controller F405 - schematic'"},
    "pcb": {"ref": _REF,
            "width": "board width (units ok); default: sized to fit the parts",
            "height": "board height; fails with the size needed when the parts do not fit",
            "thickness": "board thickness, default 1.6mm",
            "holes": "1 (default) = four M3 mounting holes 4 mm in from the corners; 0 = none",
            "clearance": "gap between footprints, default 2.5mm",
            "step": "path of a STEP file of the finished board (optional)",
            "name": "group label, default 'PCB <schematic title>'; running again replaces it",
            "result": "footprints carry real KiCad pad geometry (0805, SOIC, LQFP...); traces: horizontal runs on top "
                      "copper, vertical on bottom, vias at the bends; 'clashes' counts same-layer crossings. The board "
                      "data is kept on the group, so pcb_route (real router), drc, gerber_export, pcb_edit and "
                      "kicad_board action=write work on it. KiCad export via kicadStepUpMod is skipped (needs the GUI)",
            "example": "pcb width=60mm height=45mm step=~/Desktop/fc_board.step"},
    "elec_bom": {"ref": _REF, "path": "CSV file to write; default '<sheet> BOM.csv' next to the saved model "
                                      "(temp folder when unsaved)",
                 "result": "one line per type+value+footprint: references, value, KiCad footprint, quantity",
                 "example": "elec_bom path=~/Desktop/fc_bom.csv"},
    "netlist": {"ref": _REF, "path": "file to write; default next to the model",
                "format": "kicad (.net, imports into KiCad's PCB editor), csv (net, ref, pin rows) or text",
                "example": "netlist format=kicad path=~/Desktop/fc.net"},
    "focus_area": {"area": "'<part of it> of <label>': quarter, half, third with left/right/top/bottom/center "
                           "('top-left quarter of FC sheet 1', 'right half of Floor plan'); just '<label>' = all of it",
                   "at": "centre point 'x,y' or 'x,y,z' (units ok) when there is no area",
                   "width": "width to show (default 100 mm with at=; with area= it overrides the area's width)",
                   "height": "height to show (default = width)",
                   "view": "top (default, face-on for sheets), front, rear, left, right, bottom, iso",
                   "headless": "without the window the area is worked out and returned (applied=false)",
                   "example": "focus_area area='top-left quarter of Flight controller F405 - schematic'"},
    "named_view": {"action": "save, restore, list or delete",
                   "name": "view name, e.g. 'kitchen corner'",
                   "area": "with save: frame this area instead of the current camera (see focus_area)",
                   "at": "with save: centre point to frame", "width": "with save: width to frame",
                   "view": "with save and area/at: top, front, iso...",
                   "example": "named_view action=save name=power area='bottom half of FC sheet 1'"},
    "clip_plane": {"state": "on or off",
                   "at": "where to cut: a height '1.2m' or a point 'x,y,z'",
                   "keep": "which side stays visible: below (default, like a plan cut), above, north, south, east, "
                           "west, or a direction 'x,y,z'",
                   "example": "clip_plane state=on at=1.2m keep=below"},
    "background": {"style": "white, black or '#rrggbb' (flat); grey (mid-grey gradient), dark (near-black to dark "
                            "grey gradient), gradient (sky blue to white); default = FreeCAD's factory gradient "
                            "(51,51,101 to 171,171,193), not the user's own; restore (alias previous) = exactly what "
                            "the user had before the AI's first change (saved next to user.cfg). It is the app's view "
                            "setting, so it stays for later sessions",
                   "example": "background style=white"},
    "isolate_view": {"refs": "what stays visible: labels, a list or 'A, B'; a group keeps all its contents",
                     "restore": "1 = show again everything isolate hid",
                     "example": "isolate_view refs='Ground floor walls'  then  isolate_view restore=1"},
    "inspect": {"ref": "group, level, part or sheet label; none = the document's top level",
                "kind": "only members whose type contains this, e.g. Wall, Text, Wire, Feature",
                "name": "only labels matching a pattern 'R*' or containing the text",
                "deep": "1 = include members of nested groups",
                "limit": "most rows to return (default 50; the counts cover all)",
                "example": "inspect ref='Flight controller F405 - schematic' kind=Text name='sch text U*'"},
    "doc_list": {"result": "name, label, file, objects, modified (unsaved changes), active",
                 "example": "doc_list"},
    "doc_switch": {"doc": "document name, label or file name (with or without .FCStd)",
                   "example": "doc_switch doc=House"},
    "doc_close": {"doc": "document to close (default the active one)",
                  "save": "1 = save it first (it must already have a file)",
                  "discard": "1 = close and drop unsaved changes",
                  "example": "doc_close doc=Scratch discard=1"},
    "save_as": {"path": "new .FCStd file (extension added if missing); the document carries on from it",
                "copy": "1 = write a copy only and keep working on the current file",
                "example": "save_as path='~/Documents/house v2.FCStd'"},
    "units": {"system": "metric (mm), m, imperial (feet-inches, Building US) or inch (decimal inches)",
              "report": "metric or imperial: how answers write lengths this session, whatever the system",
              "result": "no arguments = show the current system",
              "example": "units system=imperial"},
    "import_file": {"path": "file to bring in: .dwg (needs ODA File Converter), .dxf, .step/.stp, .iges/.igs, "
                            ".brep, .stl, .obj, .ifc, .svg",
                    "group": "label for the group that holds the new objects (default: the file name)",
                    "example": "import_file path=~/Downloads/site_plan.dxf group='Site survey'"},
    "export_file": {"path": "file to write; its extension picks the format: pdf, svg, dxf, dwg, ifc, step, iges, "
                            "stl, obj, glb, gltf",
                    "refs": "objects or groups to export (default every visible top-level object); for pdf a "
                            "page or the sheet it was made from",
                    "page": "TechDraw page (or its sheet) for pdf/svg; may be left out when there is one page",
                    "result": "for .ifc the model is copied to a scratch document first: linked floors (repeat_storey), "
                           "furniture parts and finishes become real IFC elements in their storey (your model is "
                           "not changed); the file is read back and the walls, slabs, doors, windows, stairs, "
                           "railings and furniture per storey are compared with the model",
                    "example": "export_file path=~/Desktop/schematic.pdf page='Flight controller F405 - schematic'"},
    "undo_steps": {"n": "how many steps (each AI tool call is one step)",
                   "redo": "1 = redo instead of undo",
                   "example": "undo_steps n=3"},
}
