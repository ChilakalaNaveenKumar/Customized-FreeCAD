"""KiCad as the electronics backend: footprints resolved from the KiCad install (pads never invented), .kicad_pcb and
.kicad_sch written from the schematic netlist with rule-based placement, kicad-cli ERC/DRC and fab outputs, Freerouting
headless, and the 3D board in FreeCAD built from a .kicad_pcb."""
import copy
import difflib
import glob
import json
import math
import os
import re
import shutil
import subprocess
import tempfile
import uuid
import zipfile

import FreeCAD
from FreeCAD import Vector

from .. import units
from ..registry import ToolFailed, doc as _doc, tool
from . import elec2, elec_io, schematic as sch
from .elec2 import Q, _all, _get, sexp_parse, sexp_write
from .sheetpage import paint

LIB = os.path.expanduser(os.environ.get("AIBRIDGE_LIBRARY", "~/workarea/ai-cad/library"))
KDIR = os.path.join(LIB, "kicad")
APPS = ("~/Applications/KiCad/KiCad.app", "/Applications/KiCad/KiCad.app")
PCB_VERSION, SCH_VERSION = 20260206, 20260101


# ================================================================== the install: KiCad, kicad-cli, Java, Freerouting
def kicad_app():
    for a in (os.environ.get("KICAD_APP", ""),) + APPS:
        a = os.path.expanduser(a)
        if a and os.path.exists(os.path.join(a, "Contents", "MacOS", "kicad-cli")):
            return a
    return None


def _need_app():
    a = kicad_app()
    if not a:
        raise ToolFailed("KiCad is not installed", "install KiCad 10 (KiCad.app in ~/Applications/KiCad or "
                                                   "/Applications/KiCad), or set KICAD_APP=/path/KiCad.app")
    return a


def share():
    return os.path.join(_need_app(), "Contents", "SharedSupport")


def cli():
    return os.path.join(_need_app(), "Contents", "MacOS", "kicad-cli")


def kpython():
    p = os.path.join(_need_app(), "Contents", "Frameworks", "Python.framework", "Versions", "Current", "bin", "python3")
    return p if os.path.exists(p) else None


def _java_major(j):
    try:
        out = subprocess.run([j, "-version"], capture_output=True, text=True, timeout=30).stderr
    except Exception:
        return 0
    m = re.search(r'version "(\d+)(?:\.(\d+))?', out)
    if not m:
        return 0
    return int(m.group(2)) if m.group(1) == "1" else int(m.group(1))


def java():
    """A Java 25+ runtime (Freerouting 2.6 needs class version 69): AIBRIDGE_JAVA, the library's JRE, or PATH."""
    cands = [os.environ.get("AIBRIDGE_JAVA")] + sorted(glob.glob(os.path.join(KDIR, "jre", "*", "Contents", "Home",
                                                                            "bin", "java")) +
                                                       glob.glob(os.path.join(KDIR, "jre", "*", "bin", "java")),
                                                       reverse=True) + [shutil.which("java")]
    for j in cands:
        if j and os.path.exists(j) and _java_major(j) >= 25:
            return j
    return None


def freerouting_jar():
    jars = sorted(glob.glob(os.path.join(KDIR, "freerouting", "freerouting-*.jar")))
    return jars[-1] if jars else None


def available():
    """What the backend can do on this machine (other tools call this to prefer KiCad when present)."""
    a = kicad_app()
    return {"kicad": bool(a), "kicad_cli": bool(a), "pcbnew_python": bool(a and kpython()),
            "freerouting": bool(a and kpython() and freerouting_jar() and java())}


def _env():
    cfg = os.path.join(KDIR, "cli-config")    # never touch the user's own KiCad settings
    os.makedirs(cfg, exist_ok=True)
    return dict(os.environ, KICAD_CONFIG_HOME=cfg, OMP_NUM_THREADS="2")


def _run(cmd, timeout=300, cwd=None, env=None):
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=timeout, cwd=cwd, env=env or _env())
    except subprocess.TimeoutExpired:
        raise ToolFailed("%s took longer than %d s" % (os.path.basename(cmd[0]), timeout), "a bigger timeout= or a "
                                                                                             "simpler board")
    return r.returncode, (r.stdout or "") + (r.stderr or "")


# ================================================================== footprint resolver
_FP_INDEX, _FP_CACHE = {}, {}


def _fp_index():
    if not _FP_INDEX:
        root = os.path.join(share(), "footprints")
        for lib in sorted(os.listdir(root)):
            if lib.endswith(".pretty"):
                for f in os.listdir(os.path.join(root, lib)):
                    if f.endswith(".kicad_mod"):
                        _FP_INDEX.setdefault(f[:-10], []).append(lib[:-7])
    return _FP_INDEX


def fp_path(fid):
    """'Lib:Name' (or a bare footprint name, or a package like SOT-23-5) -> (lib, name, .kicad_mod path)."""
    lib, _s, name = str(fid).strip().rpartition(":")
    idx = _fp_index()
    if lib:
        p = os.path.join(share(), "footprints", lib + ".pretty", name + ".kicad_mod")
        if os.path.exists(p):
            return lib, name, p
    if name in idx:
        lib = idx[name][0]
        return lib, name, os.path.join(share(), "footprints", lib + ".pretty", name + ".kicad_mod")
    pk = elec2.package(name) if not lib else None
    if pk and pk.get("fid") and ":" in pk["fid"] and pk["fid"] != fid:
        return fp_path(pk["fid"])
    close = difflib.get_close_matches(name, list(idx), n=5, cutoff=0.55)
    raise ToolFailed("no KiCad footprint %r in the installed libraries" % fid,
                     ("closest: " + ", ".join("%s:%s" % (idx[c][0], c) for c in close)) if close else
                     "search with kicad_footprint query='SOIC-8'")


def _xy(node, key):
    x = _get(node, key)
    return (float(x[1]), float(x[2])) if x and len(x) > 2 else None


def _gfx_pts(it):
    """Points that bound a graphic item (line, rect, circle, arc, poly) in its own coordinates."""
    k = str(it[0])[3:]
    if k in ("line", "rect"):
        return [_xy(it, "start"), _xy(it, "end")]
    if k == "circle":
        c, e = _xy(it, "center"), _xy(it, "end")
        r = math.hypot(e[0] - c[0], e[1] - c[1])
        return [(c[0] - r, c[1] - r), (c[0] + r, c[1] + r)]
    if k == "arc":
        return [p for p in (_xy(it, "start"), _xy(it, "mid"), _xy(it, "end")) if p]
    if k == "poly":
        pts = _get(it, "pts") or []
        return [(float(p[1]), float(p[2])) for p in pts if isinstance(p, list) and p[0] == "xy"]
    return []


def _layer_of(it):
    lay = _get(it, "layer")
    return str(lay[1]) if lay else ""


def _pad_info(x):
    at = _get(x, "at")
    size = _get(x, "size")
    dr = _get(x, "drill")
    drill, slot = 0.0, None
    if dr:
        nums = [float(v) for v in dr[1:] if not isinstance(v, list) and re.match(r"^-?[\d.]+$", str(v))]
        if "oval" in [str(v) for v in dr[1:]] and len(nums) >= 2:
            slot, drill = (nums[0], nums[1]), min(nums[0], nums[1])
        elif nums:
            drill = nums[0]
    rr = _get(x, "roundrect_rratio")
    lays = _get(x, "layers")
    return {"n": str(x[1]), "kind": str(x[2]), "shape": str(x[3]), "x": float(at[1]), "y": float(at[2]),
            "rot": float(at[3]) if len(at) > 3 and re.match(r"^-?[\d.]+$", str(at[3])) else 0.0,
            "w": float(size[1]), "h": float(size[2]), "drill": drill, "slot": slot,
            "rratio": float(rr[1]) if rr else 0.0, "layers": [str(v) for v in lays[1:]] if lays else []}


def _model_path(raw, proj=None):
    s = str(raw)
    s = re.sub(r"\$\{KICAD\d*_3DMODEL_DIR\}|\$\{KISYS3DMOD\}", os.path.join(share(), "3dmodels").replace("\\", "/"), s)
    if proj:
        s = s.replace("${KIPRJMOD}", proj)
    base = os.path.splitext(s)[0]
    for ext in (".step", ".stp", ".STEP", ".STP"):
        if os.path.exists(base + ext):
            return base + ext
    return None


def _model_info(node, proj=None):
    m = _get(node, "model")
    if not m:
        return None
    vals = {}
    for key in ("offset", "scale", "rotate"):
        sub = _get(m, key)
        xyz = _get(sub, "xyz") if sub else None
        vals[key] = tuple(float(v) for v in xyz[1:4]) if xyz else ((1.0, 1.0, 1.0) if key == "scale" else (0, 0, 0))
    vals["path"] = _model_path(m[1], proj)
    vals["raw"] = str(m[1])
    return vals


def _seg_dist(p, a, b):
    dx, dy = b[0] - a[0], b[1] - a[1]
    L2 = dx * dx + dy * dy
    t = 0.0 if L2 < 1e-12 else max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / L2))
    return math.hypot(p[0] - a[0] - t * dx, p[1] - a[1] - t * dy)


def _silk_segs(tree):
    """Silkscreen of a footprint as ((a, b), stroke width) segments, local coordinates."""
    out = []
    for it in tree:
        if isinstance(it, list) and str(it[0]).startswith("fp_") and _layer_of(it) in ("F.SilkS", "B.SilkS"):
            polys, _f = _gfx_polys(it, lambda x, y: (x, y))
            w = _width(it)
            out += [((a, b), w) for pl in polys for a, b in zip(pl, pl[1:])]
    return out


def pin1_dot(pads, silk=(), r=0.15, avoid=()):
    """Where a pin-1 dot goes: just outside pad 1, away from the pad centroid, clear of the footprint's own
    silkscreen and pads (local mm, KiCad axes); None when no clear spot exists."""
    p1 = next((q for q in pads if q["n"] in ("1", "A1") and q["kind"] != "np_thru_hole"), None)
    if not p1:
        return None
    named = [q for q in pads if q["n"]]
    cx = sum(q["x"] for q in named) / len(named)
    cy = sum(q["y"] for q in named) / len(named)
    dx, dy = p1["x"] - cx, p1["y"] - cy
    if abs(dx) < 1e-6 and abs(dy) < 1e-6:
        dx = -1.0
    w, h = (p1["h"], p1["w"]) if round(p1["rot"]) % 180 == 90 else (p1["w"], p1["h"])
    if abs(dx) >= abs(dy):
        ax, half, perp = (math.copysign(1, dx), 0.0), w / 2, ((0.0, -1.0), (0.0, 1.0))
        phalf = h / 2
    else:
        ax, half, perp = (0.0, math.copysign(1, dy)), h / 2, ((-1.0, 0.0), (1.0, 0.0))
        phalf = w / 2
    cands = [(p1["x"] + ax[0] * (half + k), p1["y"] + ax[1] * (half + k)) for k in (0.45, 0.7, 1.0)]
    cands += [(p1["x"] + u[0] * (phalf + k) + ax[0] * half * 0.5, p1["y"] + u[1] * (phalf + k) + ax[1] * half * 0.5)
              for k in (0.45, 0.7) for u in perp]

    def clear(c):
        if any(_seg_dist(c, a, b) < r + sw / 2 + 0.12 for (a, b), sw in silk):
            return False
        if any(x0 - r - 0.1 < c[0] < x1 + r + 0.1 and y0 - r - 0.1 < c[1] < y1 + r + 0.1 for x0, y0, x1, y1 in avoid):
            return False
        for q in pads:
            qw, qh = (q["h"], q["w"]) if round(q["rot"]) % 180 == 90 else (q["w"], q["h"])
            ex = max(abs(c[0] - q["x"]) - qw / 2, 0.0)
            ey = max(abs(c[1] - q["y"]) - qh / 2, 0.0)
            if math.hypot(ex, ey) < r + 0.2:
                return False
        return True
    return next((c for c in cands if clear(c)), None)


def footprint_data(fid):
    """Pads (number, smd/thru_hole, shape, position, size, drill, layers), courtyard, 3D STEP of a KiCad footprint."""
    lib, name, p = fp_path(fid)
    if p in _FP_CACHE:
        return _FP_CACHE[p]
    with open(p, encoding="utf-8") as f:
        tree = sexp_parse(f.read())
    pads = [_pad_info(x) for x in _all(tree, "pad")]
    crt = [pt for it in tree if isinstance(it, list) and str(it[0]).startswith("fp_") and
           _layer_of(it) in ("F.CrtYd", "B.CrtYd") for pt in _gfx_pts(it)]
    if not crt:   # no courtyard drawn: pads plus 0.25 mm
        crt = [(q["x"] + sx * q["w"] / 2 + sx * 0.25, q["y"] + sy * q["h"] / 2 + sy * 0.25) for q in pads
               for sx in (-1, 1) for sy in (-1, 1)]
    ref = next((x for x in _all(tree, "property") if str(x[1]) == "Reference"), None)
    ref_at = None
    if ref is not None and _layer_of(ref).endswith("SilkS"):
        at, fnt = _get(ref, "at"), _get(_get(_get(ref, "effects") or [], "font") or [], "size")
        ref_at = (float(at[1]), float(at[2]), float(fnt[1]) if fnt else 1.0)
    ver = _get(tree, "version")
    info = {"fid": "%s:%s" % (lib, name), "lib": lib, "name": name, "path": p, "tree": tree, "pads": pads,
            "courtyard": (min(q[0] for q in crt), min(q[1] for q in crt), max(q[0] for q in crt),
                          max(q[1] for q in crt)) if crt else (-0.5, -0.5, 0.5, 0.5),
            "ref_at": ref_at, "model": _model_info(tree), "version": int(ver[1]) if ver else PCB_VERSION,
            "smd": all(q["kind"] == "smd" for q in pads)}
    if ref_at:   # keep the dot off the reference text (room for 4 characters)
        rx, ry, sz = ref_at
        info["ref_box"] = (rx - sz * 1.6 - 0.2, ry - sz * 0.7, rx + sz * 1.6 + 0.2, ry + sz * 0.7)
    info["pin1"] = pin1_dot(pads, _silk_segs(tree), avoid=[info["ref_box"]] if ref_at else ())
    _FP_CACHE[p] = info
    return info


def search_footprints(query, limit=20):
    words = [w for w in re.split(r"[\s,]+", str(query).lower()) if w]
    hits = []
    for name, libs in _fp_index().items():
        full = ("%s:%s" % (libs[0], name)).lower()
        if all(w in full for w in words):
            hits.append("%s:%s" % (libs[0], name))
    return sorted(hits, key=lambda h: (len(h), h))[:limit]


def part_fid(p):
    """The KiCad footprint for a schematic part: its own 'footprint' (KiCad id or package name), else the
    rule-based choice of elec_io.footprint; both must resolve in the KiCad install."""
    own = p.get("footprint")
    if own:
        try:
            return footprint_data(own)["fid"]
        except ToolFailed:
            pass
    fid = elec_io.footprint(p)[0]
    try:
        return footprint_data(fid)["fid"]
    except ToolFailed as e:
        raise ToolFailed("%s: footprint %s is not in the KiCad libraries" % (p["ref"], own or fid),
                         getattr(e, "hint", None) or "give the part a real KiCad footprint id")


# ================================================================== symbols (KiCad libraries, flattened)
_SYM_TXT = {}
SYM = {"resistor": "Device:R", "capacitor": "Device:C", "capacitor_polar": "Device:C_Polarized",
       "inductor": "Device:L", "diode": "Device:D", "zener": "Device:D_Zener", "led": "Device:LED",
       "crystal": "Device:Crystal", "fuse": "Device:Fuse", "switch": "Switch:SW_Push", "battery": "Device:Battery",
       "motor": "Motor:Motor_DC", "npn": "Transistor_BJT:Q_NPN_BEC", "mosfet_n": "Transistor_FET:Q_NMOS_GSD"}


def _sym_text(lib):
    if lib not in _SYM_TXT:
        p = os.path.join(share(), "symbols", lib + ".kicad_sym")
        if not os.path.exists(p):
            raise ToolFailed("no KiCad symbol library %r" % lib, "libraries: Device, Connector_Generic, Timer, ...")
        with open(p, encoding="utf-8") as f:
            _SYM_TXT[lib] = f.read()
    return _SYM_TXT[lib]


def lib_symbol(lib_id):
    """A library symbol as a parsed node named 'Lib:Name', 'extends' resolved (what a .kicad_sch embeds)."""
    lib, _s, name = str(lib_id).partition(":")
    txt = _sym_text(lib)
    m = re.search(r'\n\t\(symbol "%s"\n' % re.escape(name), txt)
    if not m:
        raise ToolFailed("no symbol %s in KiCad's %s library" % (name, lib), "check the symbol name")
    node = sexp_parse(txt[m.start() + 1:txt.find("\n\t)", m.end()) + 3])
    ext = _get(node, "extends")
    if not ext:
        return [node[0], Q(lib_id)] + node[2:]
    pname = str(ext[1])
    parent = lib_symbol("%s:%s" % (lib, pname))
    own = {str(x[1]): x for x in _all(node, "property")}
    out = ["symbol", Q(lib_id)]
    for x in parent[2:]:
        if isinstance(x, list) and x[0] == "property" and str(x[1]) in own:
            out.append(own.pop(str(x[1])))
        elif isinstance(x, list) and x[0] == "symbol" and str(x[1]).startswith(pname + "_"):
            out.append([x[0], Q(name + str(x[1])[len(pname):])] + x[2:])
        else:
            out.append(x)
    return out + list(own.values())


def sym_pins(node):
    """[(unit, number, name, electrical type, x, y, angle)] of a symbol (body style 1)."""
    name = str(node[1]).split(":", 1)[-1]
    out = []
    for sub in _all(node, "symbol"):
        m = re.match(re.escape(name) + r"_(\d+)_(\d+)$", str(sub[1]))
        if not m or int(m.group(2)) not in (0, 1):
            continue
        for pin in _all(sub, "pin"):
            at = _get(pin, "at")
            out.append((int(m.group(1)), str(_get(pin, "number")[1]), str(_get(pin, "name")[1]), str(pin[1]),
                        float(at[1]), float(at[2]), float(at[3]) if len(at) > 3 else 0.0))
    return out


POWER_IN = re.compile(r"^(A|D|P)?(GND|VSS|VCC|VDD|VBAT|VIN|V\+|V-|VEE)\w*$", re.I)
POWER_OUT = re.compile(r"^(VOUT|VO|VREG|OUT)$", re.I)


def _font():
    return ["effects", ["font", ["size", 1.27, 1.27]]]


def gen_symbol(p, net_of):
    """A box symbol for an IC that has no library symbol: the schematic's own pins and sides, on the 2.54 grid."""
    G = 2.54
    pins = [tuple(q) for q in p["pins"]]
    sides = {"L": [], "R": [], "T": [], "B": []}
    for q in pins:
        sides[(q[2] if len(q) > 2 else "L") or "L"].append(q)
    rows = max(len(sides["L"]), len(sides["R"]), 1)
    cols = max(len(sides["T"]), len(sides["B"]), 1)
    hw = G * max(3, cols + 1)
    hh = G * math.ceil((rows + 1) / 2.0)
    name = re.sub(r"[^A-Za-z0-9_.-]+", "_", "%s_%s" % (p["ref"], p.get("value", "IC")))[:60]
    body = []
    for side, lst in sides.items():
        for i, (num, nm, *_r) in enumerate(lst):
            if side in "LR":
                y = hh - (i + 1) * G
                x, ang = (-hw - G, 0) if side == "L" else (hw + G, 180)
            else:
                x = -hw + (i + 1) * G
                y, ang = (hh + G, 270) if side == "T" else (-hh - G, 90)
            net = net_of.get(str(num), "")
            typ = "power_in" if POWER_IN.match(str(nm)) else (
                "power_out" if POWER_OUT.match(str(nm)) and _is_power(net) and not _is_gnd(net) else "passive")
            body.append(["pin", typ, "line", ["at", x, y, ang], ["length", G], ["name", Q(nm), _font()],
                         ["number", Q(num), _font()]])
    props = [["property", Q(k), Q(v), ["at", 0, hh + 1.27 if k == "Reference" else -hh - 1.27, 0]] +
             ([["hide", "yes"]] if k not in ("Reference", "Value") else []) + [_font()]
             for k, v in (("Reference", "U"), ("Value", p.get("value", name)), ("Footprint", ""), ("Datasheet", ""))]
    rect = ["rectangle", ["start", -hw, hh], ["end", hw, -hh], ["stroke", ["width", 0.254], ["type", "default"]],
            ["fill", ["type", "background"]]]
    node = ["symbol", Q(name), ["pin_names", ["offset", 1.016]], ["exclude_from_sim", "no"], ["in_bom", "yes"],
            ["on_board", "yes"]] + props + [["symbol", Q(name + "_0_1"), rect], ["symbol", Q(name + "_1_1")] + body]
    return name, node


def _is_gnd(net):
    return bool(re.match(r"^(A|D|P)?GND|^VSS|^0V$", str(net), re.I))


def _is_power(net):
    n = str(net).upper()
    return _is_gnd(n) or n in sch.POWER or n.startswith(("V", "+")) or bool(re.match(r"^\d+V\d*$", n))


# ================================================================== netlist from the schematic data
def _netlist(data):
    """(pin -> net map {(ref, number): net}, nets {name: [(ref, number)]}) with every pin checked."""
    idx = elec_io.pin_index(data["parts"])
    pin_net, nets = {}, {}
    for nm, members in data["nets"]:
        for m in members:
            if m not in idx:
                ref = m.split(".")[0]
                have = sorted(k.split(".", 1)[1] for k in idx if k.split(".")[0] == ref)
                raise ToolFailed("net %s names unknown pin %s" % (nm, m), ("%s has pins: %s" % (
                    ref, ", ".join(have[:30]))) if have else "no part %s" % ref)
            k = idx[m]
            if k in pin_net and pin_net[k] != nm:
                raise ToolFailed("%s pin %s is on two nets (%s and %s)" % (k[0], k[1], pin_net[k], nm),
                                 "join the nets or fix the pin with schematic_edit")
            pin_net[k] = nm
            nets.setdefault(nm, [])
            if k not in nets[nm]:
                nets[nm].append(k)
    return pin_net, nets


def _part_symbol(p, pin_net, gen):
    """(lib id, flattened node) for a part; IC pins not in a library symbol get a generated box symbol."""
    own = {n for (r, n) in pin_net if r == p["ref"]}
    kind = p["type"]
    lib_id = p.get("symbol")
    if not lib_id:
        if kind == "connector":
            lib_id = "Connector_Generic:Conn_01x%02d" % len(elec_io.part_pins(p))
        elif kind in SYM:
            lib_id = SYM[kind]
    if lib_id:
        node = lib_symbol(lib_id)
        nums = {q[1] for q in sym_pins(node)}
        missing = own - nums
        if not missing:
            return lib_id, node
        if kind != "ic":
            raise ToolFailed("%s: symbol %s has no pin %s" % (p["ref"], lib_id, ", ".join(sorted(missing))),
                             "its pins: " + ", ".join(sorted(nums)))
    if kind != "ic":
        raise ToolFailed("%s: no KiCad symbol for type %r" % (p["ref"], kind), "give the part symbol='Lib:Name'")
    name, node = gen_symbol(p, {n: pin_net[(p["ref"], n)] for (r, n) in pin_net if r == p["ref"]})
    gen[name] = node
    return "aibridge:" + name, [node[0], Q("aibridge:" + name)] + node[2:]


# ================================================================== .kicad_sch writer
def _uid():
    return str(uuid.uuid4())


def _g(v, grid=2.54):
    return round(round(v / grid) * grid, 4)


def write_schematic(data, out_dir, name):
    """A .kicad_sch with real library symbols, a global label on every connected pin, no-connect flags on the rest,
    PWR_FLAGs where a supply comes in through a connector. Returns (path, {ref: symbol uuid}, generated symbols)."""
    parts = data["parts"]
    pin_net, nets = _netlist(data)
    gen, libs, inst = {}, {}, []
    for p in parts:
        lib_id, node = _part_symbol(p, pin_net, gen)
        libs[lib_id] = node
        pins = sym_pins(node)
        unit_list = sorted({u for u, *_r in pins if u > 0}) or [1]
        for u in unit_list:
            up = [q for q in pins if q[0] in (0, u)] if u == unit_list[0] else [q for q in pins if q[0] == u]
            inst.append({"p": p, "lib": lib_id, "unit": u, "pins": up})
    # electrical types per net: a supply entering from a connector gets a PWR_FLAG
    types, conn_nets = {}, set()
    for it in inst:
        for _u, num, _nm, typ, *_r in it["pins"]:
            net = pin_net.get((it["p"]["ref"], num))
            if net:
                types.setdefault(net, set()).add(typ)
                if it["p"]["type"] in ("connector", "battery"):
                    conn_nets.add(net)
    flags = sorted(n for n, t in types.items() if "power_in" in t and "power_out" not in t and n in conn_nets)
    if flags:
        libs["power:PWR_FLAG"] = lib_symbol("power:PWR_FLAG")
    root = _uid()
    items, symbols, uuids = [], [], {}
    x, y, row_h, page_w = 25.4, 30.48, 0.0, 380.0
    for it in inst:   # shelf layout on the 2.54 grid, room for labels on both sides
        xs = [q[4] for q in it["pins"]] or [0.0]
        ys = [q[5] for q in it["pins"]] or [0.0]
        w, h = max(xs) - min(xs) + 40.64, max(ys) - min(ys) + 15.24
        if x + w > page_w and x > 25.4:
            x, y, row_h = 25.4, y + row_h, 0.0
        it["at"] = (_g(x + 20.32 - min(xs)), _g(y + 7.62 + max(ys)))
        x += w
        row_h = max(row_h, h)
    fy = y + row_h + 10.16
    for i, net in enumerate(flags):
        inst.append({"p": {"ref": "#FLG%02d" % (i + 1), "value": "PWR_FLAG", "type": "flag"}, "lib": "power:PWR_FLAG",
                     "unit": 1, "pins": sym_pins(libs["power:PWR_FLAG"]), "at": (_g(25.4 + i * 25.4), _g(fy)),
                     "net": net})
    for it in inst:
        p, (sx, sy) = it["p"], it["at"]
        ref, flag = p["ref"], p["type"] == "flag"
        uid = _uid()
        if it["unit"] == 1 or ref not in uuids:
            uuids.setdefault(ref, uid)
        fid = "" if flag else part_fid(p)
        props = [["property", Q("Reference"), Q(ref), ["at", sx, sy - 5.08, 0]] + ([["hide", "yes"]] if flag else [])
                 + [_font()],
                 ["property", Q("Value"), Q(p.get("value") or ref), ["at", sx, sy + 5.08, 0], _font()],
                 ["property", Q("Footprint"), Q(fid), ["at", sx, sy, 0], ["hide", "yes"], _font()],
                 ["property", Q("Datasheet"), Q(""), ["at", sx, sy, 0], ["hide", "yes"], _font()]]
        node = ["symbol", ["lib_id", Q(it["lib"])], ["at", sx, sy, 0], ["unit", it["unit"]],
                ["exclude_from_sim", "no"], ["in_bom", "no" if flag else "yes"], ["on_board", "no" if flag else "yes"],
                ["dnp", "no"], ["uuid", Q(uid)]] + props
        node += [["pin", Q(q[1]), ["uuid", Q(_uid())]] for q in it["pins"]]
        node.append(["instances", ["project", Q(name), ["path", Q("/" + root), ["reference", Q(ref)],
                                                         ["unit", it["unit"]]]]])
        symbols.append(node)
        for _u, num, _nm, _typ, px, py, ang in it["pins"]:
            ax, ay = round(sx + px, 4), round(sy - py, 4)
            net = it.get("net") or pin_net.get((ref, num))
            if net is None:
                items.append(["no_connect", ["at", ax, ay], ["uuid", Q(_uid())]])
                continue
            la = {0: 180, 180: 0, 90: 270, 270: 90}.get(int(ang) % 360, 0)
            items.append(["global_label", Q(net), ["shape", "passive"], ["at", ax, ay, la],
                          ["fields_autoplaced", "yes"],
                          ["effects", ["font", ["size", 1.27, 1.27]], ["justify", "right" if la in (180, 270) else
                                                                        "left"]],
                          ["uuid", Q(_uid())],
                          ["property", Q("Intersheetrefs"), Q("${INTERSHEET_REFS}"), ["at", ax, ay, 0],
                           ["hide", "yes"], _font()]])
    paper = next((nm for nm, (pw, ph) in (("A4", (297, 210)), ("A3", (420, 297)), ("A2", (594, 420)),
                                          ("A1", (841, 594)))
                  if fy + 20 <= ph and page_w + 20 <= pw), "A0")
    tree = ["kicad_sch", ["version", SCH_VERSION], ["generator", Q("aibridge")], ["generator_version", Q("10.0")],
            ["uuid", Q(root)], ["paper", Q(paper)], ["title_block", ["title", Q(data.get("title") or name)]],
            ["lib_symbols"] + list(libs.values())] + items + symbols + [
        ["sheet_instances", ["path", Q("/"), ["page", Q("1")]]], ["embedded_fonts", "no"]]
    path = os.path.join(out_dir, name + ".kicad_sch")
    with open(path, "w", encoding="utf-8") as f:
        f.write(sexp_write(tree) + "\n")
    if gen:
        lib = ["kicad_symbol_lib", ["version", 20251024], ["generator", Q("aibridge")]] + list(gen.values())
        with open(os.path.join(out_dir, "aibridge.kicad_sym"), "w", encoding="utf-8") as f:
            f.write(sexp_write(lib) + "\n")
    return path, uuids, sorted(libs), flags


# ================================================================== placement by rules
def _keepout(info, ref):
    """Local box a part claims: courtyard, its silkscreen reference and the pin-1 dot."""
    x0, y0, x1, y1 = info["courtyard"]
    if info["ref_at"]:
        rx, ry, sz = info["ref_at"]
        tw = len(ref) * sz * 0.75 + 0.3
        x0, y0, x1, y1 = min(x0, rx - tw / 2), min(y0, ry - sz * 0.7), max(x1, rx + tw / 2), max(y1, ry + sz * 0.7)
    if info["pin1"]:
        px, py = info["pin1"]
        x0, y0, x1, y1 = min(x0, px - 0.25), min(y0, py - 0.25), max(x1, px + 0.25), max(y1, py + 0.25)
    return x0, y0, x1, y1


def _roles(parts, infos, pin_net):
    nets_of = {}
    for (r, n), net in pin_net.items():
        nets_of.setdefault(r, {})[n] = net
    roles = {}
    for p in parts:
        r, info = p["ref"], infos[p["ref"]]
        nn = set(nets_of.get(r, {}).values())
        if p["type"] in ("connector", "battery") or info["lib"].startswith("Connector"):
            roles[r] = ("conn", None)
        elif p["type"] == "ic" or len(info["pads"]) > 4:
            roles[r] = ("ic", None)
        elif p["type"] in ("capacitor", "capacitor_polar") and len(nn) == 2 and any(_is_gnd(n) for n in nn) and \
                any(_is_power(n) and not _is_gnd(n) for n in nn):
            roles[r] = ("decap", next(n for n in nn if not _is_gnd(n)))
        else:
            roles[r] = ("other", None)
    return roles, nets_of


def place(parts, infos, pin_net, W, H, edge=0.5, gap=1.0, step=0.5):
    """Connectors on the left (then right) edge, ICs by connectivity, decoupling caps next to the IC pad on their
    supply, the rest where their connections are shortest; keepouts never overlap. {ref: (x, y)} or None."""
    roles, nets_of = _roles(parts, infos, pin_net)
    box = {r: _keepout(infos[r], r) for r in infos}
    pads = {r: {q["n"]: (q["x"], q["y"]) for q in infos[r]["pads"]} for r in infos}
    pos, placed_boxes = {}, []

    def absbox(r, x, y):
        b = box[r]
        return x + b[0], y + b[1], x + b[2], y + b[3]

    def fits(r, x, y):
        a = absbox(r, x, y)
        if a[0] < edge - 1e-9 or a[1] < edge - 1e-9 or a[2] > W - edge + 1e-9 or a[3] > H - edge + 1e-9:
            return False
        return all(not (a[0] < b[2] + gap and b[0] < a[2] + gap and a[1] < b[3] + gap and b[1] < a[3] + gap)
                   for b in placed_boxes)

    def put(r, x, y):
        pos[r] = (x, y)
        placed_boxes.append(absbox(r, x, y))

    def net_points(net, skip):
        return [(pos[r][0] + pads[r][n][0], pos[r][1] + pads[r][n][1]) for r, nn in nets_of.items()
                if r in pos and r != skip for n, nt in nn.items() if nt == net and n in pads[r]]

    def best(r, target=None):
        b = box[r]
        xs = [edge - b[0] + i * step for i in range(int((W - 2 * edge - (b[2] - b[0])) / step) + 1)]
        ys = [edge - b[1] + j * step for j in range(int((H - 2 * edge - (b[3] - b[1])) / step) + 1)]
        targets = {n: net_points(net, r) for n, net in nets_of.get(r, {}).items() if n in pads[r]}
        cands = []
        for x in xs:
            for y in ys:
                s = 0.0
                for n, pts in targets.items():
                    if pts:
                        px, py = x + pads[r][n][0], y + pads[r][n][1]
                        s += min(math.hypot(px - a, py - c) for a, c in pts)
                if target:
                    n, (tx, ty) = target
                    s += 10 * math.hypot(x + pads[r][n][0] - tx, y + pads[r][n][1] - ty)
                s += 0.05 * math.hypot(x - W / 2, y - H / 2)
                cands.append((s, x, y))
        for s, x, y in sorted(cands):
            if fits(r, x, y):
                return x, y
        return None

    conns = [p["ref"] for p in parts if roles[p["ref"]][0] == "conn"]
    side, yy = "L", None
    total = sum(box[r][3] - box[r][1] + gap for r in conns)
    yy = max(edge, (H - total) / 2)
    for r in conns:
        b = box[r]
        h = b[3] - b[1]
        if yy + h > H - edge:
            if side == "R":
                return None
            side, yy = "R", edge
        x = edge - b[0] if side == "L" else W - edge - b[2]
        if not fits(r, x, yy - b[1]):
            return None
        put(r, x, yy - b[1])
        yy += h + gap
    ics = sorted([p["ref"] for p in parts if roles[p["ref"]][0] == "ic"], key=lambda r: -len(pads[r]))
    for r in ics:
        q = best(r)
        if q is None:
            return None
        put(r, *q)
    rest = [p["ref"] for p in parts if p["ref"] not in pos]
    while rest:
        def links(r):
            nets = set(nets_of.get(r, {}).values())
            return sum(1 for o in pos for net in nets_of.get(o, {}).values() if net in nets and not _is_gnd(net))
        rest.sort(key=lambda r: (roles[r][0] != "decap", -links(r)))
        r = rest.pop(0)
        target = None
        if roles[r][0] == "decap":
            sup = roles[r][1]
            n = next(k for k, v in nets_of[r].items() if v == sup)
            ic_pads = [(pos[o][0] + pads[o][k][0], pos[o][1] + pads[o][k][1]) for o in ics if o in pos
                       for k, v in nets_of.get(o, {}).items() if v == sup and k in pads[o]]
            if ic_pads:
                target = (n, ic_pads[0])
        q = best(r, target)
        if q is None:
            return None
        put(r, *q)
    return pos


# ================================================================== .kicad_pcb writer
LAYERS = [("0", "F.Cu", "signal"), ("2", "B.Cu", "signal"), ("9", "F.Adhes", "user", "F.Adhesive"),
          ("11", "B.Adhes", "user", "B.Adhesive"), ("13", "F.Paste", "user"), ("15", "B.Paste", "user"),
          ("5", "F.SilkS", "user", "F.Silkscreen"), ("7", "B.SilkS", "user", "B.Silkscreen"), ("1", "F.Mask", "user"),
          ("3", "B.Mask", "user"), ("17", "Dwgs.User", "user", "User.Drawings"),
          ("19", "Cmts.User", "user", "User.Comments"), ("21", "Eco1.User", "user", "User.Eco1"),
          ("23", "Eco2.User", "user", "User.Eco2"), ("25", "Edge.Cuts", "user"), ("27", "Margin", "user"),
          ("31", "F.CrtYd", "user", "F.Courtyard"), ("29", "B.CrtYd", "user", "B.Courtyard"), ("35", "F.Fab", "user"),
          ("33", "B.Fab", "user")]
OX, OY = 100.0, 80.0     # board top-left on the KiCad page


def _rot_at(node, rot):
    at = _get(node, "at")
    if not at or not rot:
        return
    try:
        a = float(at[3]) if len(at) > 3 else 0.0
    except (TypeError, ValueError):
        return
    a = (a + rot) % 360
    if len(at) > 3:
        at[3] = a
    else:
        at.append(a)


def _fp_node(info, ref, value, x, y, rot, nets, sym_uuid, sheetfile):
    out = ["footprint", Q(info["fid"])]
    head_done = False
    for it in info["tree"][2:]:
        if isinstance(it, list) and it and it[0] in ("version", "generator", "generator_version"):
            continue
        it = copy.deepcopy(it)
        if isinstance(it, list) and it and it[0] == "layer" and not head_done:
            out += [it, ["uuid", Q(_uid())], ["at", round(x, 4), round(y, 4)] + ([rot] if rot else [])]
            head_done = True
            continue
        if isinstance(it, list) and it:
            if it[0] == "property":
                if str(it[1]) == "Reference":
                    it[2] = Q(ref)
                elif str(it[1]) == "Value":
                    it[2] = Q(value)
                _rot_at(it, rot)
            elif it[0] == "fp_text":
                _rot_at(it, rot)
            elif it[0] == "pad":
                _rot_at(it, rot)
                net = nets.get(str(it[1]))
                if net:
                    k = next((i for i, v in enumerate(it) if isinstance(v, list) and v and v[0] == "layers"),
                             len(it) - 1)
                    it.insert(k + 1, ["net", Q(net)])
            elif it[0] in ("attr",) and sym_uuid:
                out.append(it)
                out += [["path", Q("/" + sym_uuid)], ["sheetname", Q("/")], ["sheetfile", Q(sheetfile)]]
                sym_uuid = None
                continue
        out.append(it)
    if sym_uuid:
        out += [["path", Q("/" + sym_uuid)], ["sheetname", Q("/")], ["sheetfile", Q(sheetfile)]]
    return out


def _abs(x, y, px, py, rot):
    a = math.radians(rot)
    return x + px * math.cos(a) + py * math.sin(a), y - px * math.sin(a) + py * math.cos(a)


NETCLASS = {"name": "Default", "clearance": 0.2, "track_width": 0.25, "via_diameter": 0.6, "via_drill": 0.3,
            "microvia_diameter": 0.3, "microvia_drill": 0.1, "diff_pair_width": 0.2, "diff_pair_gap": 0.25,
            "diff_pair_via_gap": 0.25, "wire_width": 6, "bus_width": 12, "line_style": 0,
            "pcb_color": "rgba(0, 0, 0, 0.000)", "schematic_color": "rgba(0, 0, 0, 0.000)", "priority": 2147483647}


def write_project(out_dir, name, power_nets, fp_libs, sym_libs, rules=None):
    """.kicad_pro (rules + net classes: power nets 0.4 mm), fp-lib-table and sym-lib-table with absolute paths."""
    r = {"min_clearance": 0.15, "min_track_width": 0.15, "min_via_diameter": 0.5, "min_via_annular_width": 0.1,
         "min_through_hole_diameter": 0.3, "min_copper_edge_clearance": 0.3, "min_hole_clearance": 0.25,
         "min_hole_to_hole": 0.25, "min_silk_clearance": 0.0, "min_text_height": 0.8, "min_text_thickness": 0.08}
    r.update(rules or {})
    power = dict(NETCLASS, name="Power", track_width=0.4, priority=0)
    pro = {"board": {"design_settings": {"rules": r, "defaults": {"board_outline_line_width": 0.05}}},
           "net_settings": {"classes": [NETCLASS, power], "meta": {"version": 4},
                            "netclass_patterns": [{"netclass": "Power", "pattern": n} for n in sorted(power_nets)]},
           "meta": {"filename": name + ".kicad_pro", "version": 3}}
    with open(os.path.join(out_dir, name + ".kicad_pro"), "w", encoding="utf-8") as f:
        json.dump(pro, f, indent=2)
    root = share()
    fl = ["(fp_lib_table", "  (version 7)"] + [
        '  (lib (name "%s")(type "KiCad")(uri "%s")(options "")(descr ""))' % (
            lib, os.path.join(root, "footprints", lib + ".pretty")) for lib in sorted(fp_libs)] + [")"]
    sl = ["(sym_lib_table", "  (version 7)"] + [
        '  (lib (name "%s")(type "KiCad")(uri "%s")(options "")(descr ""))' % (
            lib, "${KIPRJMOD}/aibridge.kicad_sym" if lib == "aibridge" else
            os.path.join(root, "symbols", lib + ".kicad_sym")) for lib in sorted(sym_libs)] + [")"]
    for fn, lines in (("fp-lib-table", fl), ("sym-lib-table", sl)):
        with open(os.path.join(out_dir, fn), "w", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")


def write_kicad(data, out_dir, name, width=None, height=None, thickness=1.6, spacing=1.0, with_sch=True):
    """Schematic data -> KiCad project (.kicad_pcb, .kicad_sch, .kicad_pro, library tables). Placement by rules."""
    parts = data["parts"]
    if not parts:
        raise ToolFailed("the schematic has no parts")
    os.makedirs(out_dir, exist_ok=True)
    pin_net, nets = _netlist(data)
    infos = {p["ref"]: footprint_data(part_fid(p)) for p in parts}
    for (r, n), net in pin_net.items():
        if n not in {q["n"] for q in infos[r]["pads"]}:
            raise ToolFailed("%s pin %s (net %s) has no pad in footprint %s" % (r, n, net, infos[r]["fid"]),
                             "pads: " + ", ".join(sorted({q["n"] for q in infos[r]["pads"] if q["n"]})))
    sch_path, uuids, sym_ids, flags = (write_schematic(data, out_dir, name) if with_sch else (None, {}, [], []))
    if width and height:
        W, H, fixed = units.length(width), units.length(height), True
    else:
        area = sum((b[2] - b[0] + spacing) * (b[3] - b[1] + spacing) for b in
                   (_keepout(infos[r], r) for r in infos))
        W = max(15.0, math.sqrt(area * 2.2 * 1.3))
        H = max(12.0, area * 2.2 / W)
        fixed = False
    pos = None
    for _k in range(14):
        pos = place(parts, infos, pin_net, W, H, gap=spacing)
        if pos or fixed:
            break
        W, H = W * 1.12, H * 1.12
    if not pos:
        raise ToolFailed("the %d parts do not fit a %.1f x %.1f mm board" % (len(parts), W, H),
                         "give a larger width=/height=, or leave them out to size the board automatically")
    if not fixed:   # shrink the outline to what the parts need
        bx = [(pos[r][0] + b[0], pos[r][1] + b[1], pos[r][0] + b[2], pos[r][1] + b[3])
              for r, b in ((r, _keepout(infos[r], r)) for r in pos)]
        x0, y0 = min(b[0] for b in bx), min(b[1] for b in bx)
        W = math.ceil((max(b[2] for b in bx) - x0 + 1.0) * 2) / 2.0
        H = math.ceil((max(b[3] for b in bx) - y0 + 1.0) * 2) / 2.0
        pos = {r: (x - x0 + 0.5, y - y0 + 0.5) for r, (x, y) in pos.items()}
    ver = max([i["version"] for i in infos.values()] + [PCB_VERSION])
    tree = ["kicad_pcb", ["version", ver], ["generator", Q("aibridge")], ["generator_version", Q("10.0")],
            ["general", ["thickness", float(thickness)], ["legacy_teardrops", "no"]], ["paper", Q("A4")],
            ["title_block", ["title", Q(data.get("title") or name)]],
            ["layers"] + [[l[0], Q(l[1]), l[2]] + ([Q(l[3])] if len(l) > 3 else []) for l in LAYERS],
            ["setup", ["pad_to_mask_clearance", 0], ["allow_soldermask_bridges_in_footprints", "no"]]]
    sheetfile = os.path.basename(sch_path) if sch_path else ""
    placement = {}
    for p in parts:
        r = p["ref"]
        x, y = OX + pos[r][0], OY + pos[r][1]
        nets_r = {n: net for (rr, n), net in pin_net.items() if rr == r}
        tree.append(_fp_node(infos[r], r, str(p.get("value") or r), x, y, 0, nets_r, uuids.get(r), sheetfile))
        placement[r] = (round(pos[r][0], 3), round(pos[r][1], 3))
        if infos[r]["pin1"]:
            dx, dy = _abs(x, y, infos[r]["pin1"][0], infos[r]["pin1"][1], 0)
            tree.append(["gr_circle", ["center", round(dx, 4), round(dy, 4)],
                         ["end", round(dx + 0.15, 4), round(dy, 4)],
                         ["stroke", ["width", 0.1], ["type", "solid"]], ["fill", "yes"], ["layer", Q("F.SilkS")],
                         ["uuid", Q(_uid())]])
    tree.append(["gr_rect", ["start", OX, OY], ["end", round(OX + W, 4), round(OY + H, 4)],
                 ["stroke", ["width", 0.05], ["type", "solid"]], ["fill", "no"], ["layer", Q("Edge.Cuts")],
                 ["uuid", Q(_uid())]])
    pcb_path = os.path.join(out_dir, name + ".kicad_pcb")
    with open(pcb_path, "w", encoding="utf-8") as f:
        f.write(sexp_write(tree) + "\n")
    write_project(out_dir, name, {n for n in nets if _is_power(n)}, {i["lib"] for i in infos.values()},
                  {s.split(":")[0] for s in sym_ids})
    roles, _n = _roles(parts, infos, pin_net)
    return {"pcb": pcb_path, "sch": sch_path, "pro": os.path.join(out_dir, name + ".kicad_pro"),
            "size": (W, H), "placement": placement, "footprints": {r: i["fid"] for r, i in infos.items()},
            "roles": {r: v[0] for r, v in roles.items()}, "pwr_flags": flags,
            "models": {r: bool(i["model"] and i["model"]["path"]) for r, i in infos.items()}}


# ================================================================== kicad-cli checks
def _files(path):
    """Project files from a folder, .kicad_pro, .kicad_pcb or .kicad_sch path: (pcb or None, sch or None)."""
    p = os.path.abspath(os.path.expanduser(str(path)))
    if os.path.isdir(p):
        pros = glob.glob(os.path.join(p, "*.kicad_pro")) or glob.glob(os.path.join(p, "*.kicad_pcb"))
        if not pros:
            raise ToolFailed("no KiCad project in %s" % p, "write one with kicad_write")
        p = pros[0]
    stem = os.path.splitext(p)[0]
    pcb, schf = stem + ".kicad_pcb", stem + ".kicad_sch"
    pcb, schf = (pcb if os.path.exists(pcb) else None), (schf if os.path.exists(schf) else None)
    if not pcb and not schf:
        raise ToolFailed("no .kicad_pcb or .kicad_sch at %s" % stem, "write one with kicad_write")
    return pcb, schf


def _summary(viol, limit):
    by, issues = {}, []
    for v in viol:
        by[v.get("type", "?")] = by.get(v.get("type", "?"), 0) + 1
        if len(issues) < limit:
            its = v.get("items", [])
            at = its[0].get("pos") if its else None
            issues.append({"type": v.get("type"), "severity": v.get("severity"), "what": v.get("description"),
                           "items": [i.get("description") for i in its][:3],
                           "at": "%.2f,%.2f" % (at["x"], at["y"]) if at else None})
    return by, issues


def run_erc(sch_path, limit=12):
    out = os.path.join(tempfile.mkdtemp(prefix="erc"), "erc.json")
    code, log = _run([cli(), "sch", "erc", "--format", "json", "--severity-all", "-o", out, sch_path])
    if not os.path.exists(out):
        raise ToolFailed("kicad-cli sch erc failed: %s" % log.strip()[-300:], "is the .kicad_sch valid?")
    with open(out, encoding="utf-8") as f:
        rep = json.load(f)
    viol = [v for s in rep.get("sheets", []) for v in s.get("violations", [])]
    by, issues = _summary(viol, limit)
    err = sum(1 for v in viol if v.get("severity") == "error")
    return {"errors": err, "warnings": len(viol) - err, "by_type": by, "issues": issues, "passed": err == 0,
            "clean": not viol}


def run_drc(pcb_path, parity=True, limit=12):
    out = os.path.join(tempfile.mkdtemp(prefix="drc"), "drc.json")
    cmd = [cli(), "pcb", "drc", "--format", "json", "--severity-all", "-o", out]
    if parity:
        cmd.append("--schematic-parity")
    code, log = _run(cmd + [pcb_path])
    if not os.path.exists(out):
        raise ToolFailed("kicad-cli pcb drc failed: %s" % log.strip()[-300:], "is the .kicad_pcb valid?")
    with open(out, encoding="utf-8") as f:
        rep = json.load(f)
    viol = rep.get("violations", [])
    unc = rep.get("unconnected_items", [])
    par = rep.get("schematic_parity", []) if parity else []
    by, issues = _summary(viol + par, limit)
    err = sum(1 for v in viol + par if v.get("severity") == "error")
    return {"errors": err, "warnings": len(viol) + len(par) - err, "unrouted": len(unc), "parity": len(par),
            "by_type": by, "issues": issues, "passed": err == 0, "clean": not viol and not unc and not par}


def erc_schematic(data, limit=12):
    """ERC of schematic data through kicad-cli (for the existing erc tool); None when KiCad is not installed."""
    if not kicad_app():
        return None
    d = tempfile.mkdtemp(prefix="aierc")
    path, _u, syms, _f = write_schematic(data, d, "erc")
    fps = {footprint_data(part_fid(p))["lib"] for p in data["parts"]}
    write_project(d, "erc", set(), fps, {s.split(":")[0] for s in syms})
    return run_erc(path, limit)


# ================================================================== fab outputs
def fab(pcb_path, sch_path=None, out=None, step=True):
    stem = os.path.splitext(os.path.basename(pcb_path))[0]
    out = out or os.path.join(os.path.dirname(pcb_path), "fab")
    gdir = os.path.join(out, stem + "-gerbers")
    shutil.rmtree(gdir, ignore_errors=True)
    os.makedirs(gdir)
    steps = [("gerbers", [cli(), "pcb", "export", "gerbers", "-o", gdir + "/", "-l",
                          "F.Cu,B.Cu,F.Paste,B.Paste,F.SilkS,B.SilkS,F.Mask,B.Mask,Edge.Cuts", pcb_path]),
             ("drill", [cli(), "pcb", "export", "drill", "-o", gdir + "/", "--format", "excellon", pcb_path]),
             ("pos", [cli(), "pcb", "export", "pos", "-o", os.path.join(out, stem + "-pos.csv"), "--format", "csv",
                      "--units", "mm", "--side", "both", pcb_path])]
    if sch_path:
        steps.append(("bom", [cli(), "sch", "export", "bom", "-o", os.path.join(out, stem + "-bom.csv"), "--fields",
                              "Reference,Value,Footprint,${QUANTITY}", "--labels", "Designator,Comment,Footprint,Qty",
                              "--group-by", "Value,Footprint", sch_path]))
    if step:
        steps.append(("step", [cli(), "pcb", "export", "step", "-f", "--subst-models", "-o",
                               os.path.join(out, stem + ".step"), pcb_path]))
    done = {}
    for what, cmd in steps:
        code, log = _run(cmd, timeout=600)
        if code != 0:
            raise ToolFailed("kicad-cli %s export failed: %s" % (what, log.strip()[-300:]), "run kicad_check first")
        done[what] = True
    zp = os.path.join(out, stem + "-fab.zip")
    names = []
    with zipfile.ZipFile(zp, "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(os.listdir(gdir)):
            z.write(os.path.join(gdir, f), f)
            names.append(f)
        for extra in (stem + "-pos.csv", stem + "-bom.csv"):
            if os.path.exists(os.path.join(out, extra)):
                z.write(os.path.join(out, extra), extra)
                names.append(extra)
    return {"zip": zp, "files": names, "step": os.path.join(out, stem + ".step") if step else None,
            "gerbers": [n for n in names if re.search(r"\.(g[tbm][lopsa]|gm1|gbr|gko|gtp|gbp)$", n, re.I)],
            "drill": [n for n in names if n.lower().endswith((".drl", ".xln"))]}


# ================================================================== Freerouting
_PCBNEW_PY = r'''
import sys, pcbnew
mode, brd, f = sys.argv[1:4]
b = pcbnew.LoadBoard(brd)
if mode == "dsn":
    ok = pcbnew.ExportSpecctraDSN(b, f)
else:
    ok = pcbnew.ImportSpecctraSES(b, f)
    if ok:
        ok = pcbnew.SaveBoard(brd, b)
print("RESULT", bool(ok))
'''


def _pcbnew(mode, brd, f):
    py = kpython()
    if not py:
        raise ToolFailed("KiCad's Python (pcbnew) is not in this KiCad install", "reinstall KiCad 10")
    tmp = tempfile.mkdtemp(prefix="aipcbnew")
    sp = os.path.join(tmp, "pcbnew_io.py")
    with open(sp, "w") as fh:
        fh.write(_PCBNEW_PY)
    code, log = _run([py, "-I", sp, mode, brd, f], timeout=300, cwd=tmp)
    if "RESULT True" not in log:
        raise ToolFailed("pcbnew %s failed: %s" % ("DSN export" if mode == "dsn" else "SES import", log.strip()[-300:]))


def route(pcb_path, passes=20, timeout=600, threads=2):
    """Freerouting headless: board -> Specctra DSN (pcbnew) -> Freerouting -> SES -> back into the .kicad_pcb."""
    j, jar = java(), freerouting_jar()
    if not (j and jar):
        raise ToolFailed("Freerouting needs Java 25+ and the jar in %s" % os.path.join(KDIR, "freerouting"),
                         "install a JRE (library/kicad/jre) and freerouting-<v>.jar")
    work = tempfile.mkdtemp(prefix="airoute")
    dsn, ses = os.path.join(work, "board.dsn"), os.path.join(work, "board.ses")
    backup, before = pcb_path + ".unrouted", pcb_path + ".before-route"
    with open(pcb_path, encoding="utf-8") as f:
        routed = re.search(r"^\t\((segment|via)\b", f.read(), re.M)
    shutil.copy2(pcb_path, before)   # the SES import saves over the board: hand edits since the last route stay here
    if not routed:
        shutil.copy2(pcb_path, backup)
    _pcbnew("dsn", pcb_path, dsn)
    env = dict(_env(), FREEROUTING__USAGE_AND_DIAGNOSTIC_DATA__DISABLE_ANALYTICS="true",
               FREEROUTING__GUI__ENABLED="false")
    code, log = _run([j, "-Djava.awt.headless=true", "-jar", jar, "-de", dsn, "-do", ses, "-mp", str(int(passes)),
                      "-mt", str(int(threads)), "--gui.enabled=false",
                      "--usage_and_diagnostic_data.disable_analytics=true"], timeout=timeout, cwd=work, env=env)
    if not os.path.exists(ses):
        raise ToolFailed("Freerouting wrote no session file: %s" % log.strip()[-400:], "check the board in kicad_check")
    _pcbnew("ses", pcb_path, ses)
    with open(pcb_path, encoding="utf-8") as f:
        txt = f.read()
    return {"tracks": len(re.findall(r"^\t\(segment\b", txt, re.M)), "vias": len(re.findall(r"^\t\(via\b", txt, re.M)),
            "backup": backup if os.path.exists(backup) else None, "before": before,
            "log": log.strip().splitlines()[-3:]}


# ================================================================== 3D board in FreeCAD from a .kicad_pcb
CU, MASK_T, SILK_T = 0.035, 0.02, 0.012
GOLD, TIN, SILK = (0.85, 0.68, 0.25), (0.78, 0.78, 0.8), (0.96, 0.96, 0.96)
FR4 = (0.78, 0.7, 0.45)
BODY = {"R": (0.1, 0.1, 0.1), "C": (0.72, 0.58, 0.38), "U": (0.12, 0.12, 0.13), "J": (0.15, 0.15, 0.15),
        "Q": (0.12, 0.12, 0.13), "Y": (0.75, 0.75, 0.78), "L": (0.25, 0.25, 0.25), "SW": (0.2, 0.2, 0.2)}


def _rounded(w, h, r):
    import Part
    if r <= 1e-6:
        return Part.Face(Part.makePolygon([Vector(-w / 2, -h / 2, 0), Vector(w / 2, -h / 2, 0), Vector(w / 2, h / 2, 0),
                                           Vector(-w / 2, h / 2, 0), Vector(-w / 2, -h / 2, 0)]))
    r = min(r, w / 2, h / 2)
    pts = []
    for cx, cy, a0 in ((w / 2 - r, h / 2 - r, 0), (-w / 2 + r, h / 2 - r, 90), (-w / 2 + r, -h / 2 + r, 180),
                       (w / 2 - r, -h / 2 + r, 270)):
        for k in range(7):
            a = math.radians(a0 + 15 * k)
            pts.append(Vector(cx + r * math.cos(a), cy + r * math.sin(a), 0))
    return Part.Face(Part.makePolygon(pts + [pts[0]]))


def _pad_face(q):
    """Pad outline as a face at the origin (pad axes)."""
    import Part
    w, h, s = q["w"], q["h"], q["shape"]
    if s == "circle":
        return Part.Face(Part.Wire(Part.makeCircle(w / 2)))
    if s == "oval":
        return _rounded(w, h, min(w, h) / 2)
    if s == "roundrect":
        return _rounded(w, h, q["rratio"] * min(w, h))
    return _rounded(w, h, 0)


def _hole_face(q):
    import Part
    if q["slot"]:
        return _rounded(q["slot"][0], q["slot"][1], min(q["slot"]) / 2)
    return Part.Face(Part.Wire(Part.makeCircle(q["drill"] / 2)))


class _Frame:
    """KiCad page coordinates (y down) -> FreeCAD (y up, board's lower-left corner at the origin)."""
    def __init__(self, outer):
        self.ox, self.oy = min(p[0] for p in outer), max(p[1] for p in outer)

    def p(self, x, y):
        return x - self.ox, self.oy - y


def _place2d(face, x, y, ang):
    f = face.copy()
    if ang:
        f.rotate(Vector(0, 0, 0), Vector(0, 0, 1), ang)
    f.translate(Vector(x, y, 0))
    return f


def _stroke_solids(polys, w, z, t=SILK_T):
    return [elec2._seg_solid(a, b, w, z, t) for pl in polys for a, b in zip(pl, pl[1:])] + \
        [__import__("Part").makeCylinder(w / 2, t, Vector(a[0], a[1], z)) for pl in polys for a in pl]


def _gfx_polys(it, tf):
    """Polylines (FreeCAD coords) of a silkscreen graphic item; tf maps local (x, y) -> FreeCAD (x, y)."""
    k = str(it[0])[3:]
    if k == "line":
        return [[tf(*_xy(it, "start")), tf(*_xy(it, "end"))]], False
    if k == "rect":
        (x0, y0), (x1, y1) = _xy(it, "start"), _xy(it, "end")
        return [[tf(x0, y0), tf(x1, y0), tf(x1, y1), tf(x0, y1), tf(x0, y0)]], _filled(it)
    if k == "circle":
        c, e = _xy(it, "center"), _xy(it, "end")
        r = math.hypot(e[0] - c[0], e[1] - c[1])
        return [[tf(c[0] + r * math.cos(2 * math.pi * i / 24), c[1] + r * math.sin(2 * math.pi * i / 24))
                 for i in range(25)]], _filled(it)
    if k == "arc":
        return [[tf(*q) for q in elec2._arc_pts(_xy(it, "start"), _xy(it, "mid"), _xy(it, "end"))]], False
    if k == "poly":
        pts = _gfx_pts(it)
        return ([[tf(*q) for q in pts + pts[:1]]] if pts else []), _filled(it)
    return [], False


def _filled(it):
    f = _get(it, "fill")
    return bool(f) and str(f[1]) in ("yes", "solid")


def _width(it):
    st = _get(it, "stroke")
    w = _get(st, "width") if st else _get(it, "width")
    return max(float(w[1]), 0.1) if w else 0.12


def _gfx_solid(it, tf, z):
    import Part
    polys, filled = _gfx_polys(it, tf)
    if not polys:
        return []
    if filled and len(polys[0]) > 3:
        try:
            return [elec2._poly_face(polys[0][:-1]).extrude(Vector(0, 0, SILK_T)).translated(Vector(0, 0, z))]
        except Exception:
            pass
    return _stroke_solids(polys, _width(it), z)


def _text_solids(s, cx, cy, size, ang, z, thick=0.15):
    w = elec2.text_width(s, size)
    polys = elec2.text_strokes(s, -w / 2, -size / 2, size)
    if ang:
        a = math.radians(ang)
        ca, sa = math.cos(a), math.sin(a)
        polys = [[(x * ca - y * sa, x * sa + y * ca) for x, y in pl] for pl in polys]
    polys = [[(cx + x, cy + y) for x, y in pl] for pl in polys]
    return _stroke_solids(polys, max(thick, 0.1), z)


def _feat(d, parent, label, shapes, color, ref=None):
    import Part
    shapes = [s for s in shapes if s is not None and not s.isNull()]
    if not shapes:
        return None
    f = d.addObject("Part::Feature", "Pcb3D")
    f.Shape = shapes[0] if len(shapes) == 1 else Part.makeCompound(shapes)
    f.Label = label
    if ref:
        f.addProperty("App::PropertyString", "AIRef", "AI", "reference designator")
        f.AIRef = ref
    paint(f, line=color, fill=color)
    parent.addObject(f)
    return f


def _read_step(path, cache):
    import Part
    if path not in cache:
        try:
            cache[path] = Part.read(path)
        except Exception as e:
            FreeCAD.Console.PrintWarning("STEP %s not read: %s\n" % (path, e))
            cache[path] = None
    return cache[path]


def _body_color(ref, value):
    v = str(value).lower()
    if ref.startswith("D") and re.search(r"led", v + ref.lower()) or ref.startswith("LED"):
        for k, c in elec2.LED_COL.items():
            if k in v:
                return c
        return (0.9, 0.15, 0.1)
    m = re.match(r"[A-Z]+", ref)
    return BODY.get(m.group(0) if m else "", (0.2, 0.2, 0.22))


def build_3d(d, pcb_path, name=None, bodies=True, mask="green"):
    """Board as an App::Part: FR-4 core with holes, solder mask with pad openings, copper pads, plated barrels,
    tracks and vias, silkscreen (outlines, ref-des, pin-1 marks) and the KiCad STEP body of every part."""
    import Part
    with open(pcb_path, encoding="utf-8") as f:
        tree = sexp_parse(f.read())
    proj = os.path.dirname(os.path.abspath(pcb_path))
    T = elec2._num(_get(tree, "general") or [], "thickness", default=1.6) or 1.6
    outer, ehole, inner = elec2.kicad_edge(tree)
    if not outer:
        raise ToolFailed("the board has no closed Edge.Cuts outline", "draw the outline in KiCad (Edge.Cuts)")
    fr = _Frame(outer)
    label = name or os.path.splitext(os.path.basename(pcb_path))[0] + " board"
    old = next((o for o in d.Objects if o.TypeId == "App::Part" and o.Label == label), None)
    if old is not None:
        sch.clear(d, old)
        d.removeObject(old.Name)
    top = d.addObject("App::Part", "KicadBoard")
    top.Label = label
    top.addProperty("App::PropertyFile", "AIKicadPcb", "AI", "the .kicad_pcb this board was built from")
    top.AIKicadPcb = pcb_path
    mcol = elec2.MASKS.get(mask, elec2.MASKS["green"])
    holes2d, open_top, open_bot = [], [], []
    for x, y, dia in ehole:
        holes2d.append(Part.Face(Part.Wire(Part.makeCircle(dia / 2, Vector(*fr.p(x, y), 0)))))
    for loop in inner:
        holes2d.append(elec2._poly_face([fr.p(*q) for q in loop]))
    fps = _all(tree, "footprint")
    silk_board = [it for it in tree if isinstance(it, list) and str(it[0]).startswith("gr_") and
                  _layer_of(it) in ("F.SilkS", "B.SilkS")]
    used_dots = set()
    cache, stats = {}, {"parts": 0, "pads": 0, "bodies": 0, "missing_bodies": [], "pin1": 0, "refdes": 0}
    for fp in fps:
        at = _get(fp, "at")
        fx, fy = float(at[1]), float(at[2])
        frot = float(at[3]) if len(at) > 3 else 0.0
        side = "B" if _layer_of(fp) == "B.Cu" else "F"
        props = {str(x[1]): x for x in _all(fp, "property")}
        ref = str(props["Reference"][2]) if "Reference" in props else "?"
        value = str(props["Value"][2]) if "Value" in props else ""
        grp = d.addObject("App::Part", "KicadPart")
        grp.Label = "%s part" % ref
        grp.addProperty("App::PropertyString", "AIRef", "AI", "reference designator")
        grp.AIRef = ref
        top.addObject(grp)
        stats["parts"] += 1

        def tf(px, py, fx=fx, fy=fy, frot=frot):
            return fr.p(*_abs(fx, fy, px, py, frot))
        pads = [_pad_info(x) for x in _all(fp, "pad")]
        sh_top, sh_bot, barrels = [], [], []
        for q in pads:
            cx, cy = tf(q["x"], q["y"])
            if q["kind"] == "np_thru_hole":
                holes2d.append(_place2d(_hole_face(q), cx, cy, q["rot"]))
                continue
            face = _pad_face(q)
            if q["drill"]:
                face = face.cut(_hole_face(q))
                hole = _place2d(_hole_face(q), cx, cy, q["rot"])
                holes2d.append(hole)
                ring = hole.makeOffset2D(0.025).cut(hole) if not q["slot"] else hole.makeOffset2D(0.025).cut(hole)
                barrels.append(ring.extrude(Vector(0, 0, T + 2 * CU)).translated(Vector(0, 0, -CU)))
            pf = _place2d(face, cx, cy, q["rot"])
            lays = q["layers"]
            if any(l in lays for l in ("F.Cu", "*.Cu")):
                sh_top.append(pf.extrude(Vector(0, 0, CU)).translated(Vector(0, 0, T)))
                open_top.append(_place2d(_pad_face(q), cx, cy, q["rot"]))
            if any(l in lays for l in ("B.Cu", "*.Cu")):
                sh_bot.append(pf.extrude(Vector(0, 0, CU)).translated(Vector(0, 0, -CU)))
                open_bot.append(_place2d(_pad_face(q), cx, cy, q["rot"]))
            stats["pads"] += 1
        _feat(d, grp, "%s pads" % ref, sh_top + sh_bot, GOLD, ref)
        if barrels:
            _feat(d, grp, "%s plated holes" % ref, barrels, GOLD, ref)
        zs = T + MASK_T if side == "F" else -MASK_T - SILK_T
        slay = "%s.SilkS" % side
        outl = [s for it in fp if isinstance(it, list) and str(it[0]).startswith("fp_") and _layer_of(it) == slay
                for s in _gfx_solid(it, tf, zs)]
        _feat(d, grp, "%s silkscreen" % ref, outl, SILK, ref)
        rp = props.get("Reference")
        rat = _get(rp, "at") if rp is not None else None
        size = 1.0
        if rp is not None:
            fs = _get(_get(_get(rp, "effects") or [], "font") or [], "size")
            size = float(fs[1]) if fs else 1.0
        if rat is not None and _layer_of(rp).endswith("SilkS") and not _get(rp, "hide"):
            cx, cy = tf(float(rat[1]), float(rat[2]))
            ang = float(rat[3]) if len(rat) > 3 and re.match(r"^-?[\d.]+$", str(rat[3])) else 0.0
            ang = ang if ang % 180 else 0.0
        else:   # hidden or on another layer: silk ref-des above the courtyard
            xs = [q["y"] for q in pads] or [0.0]
            cx, cy = tf(0.0, min(xs) - 1.5)
            ang = 0.0
        _feat(d, grp, "%s ref-des" % ref, _text_solids(ref, cx, cy, min(size, 1.2), ang, zs), SILK, ref)
        stats["refdes"] += 1
        p1 = next((q for q in pads if q["n"] in ("1", "A1") and q["kind"] != "np_thru_hole"), None)
        if p1:
            px, py = _abs(fx, fy, p1["x"], p1["y"], frot)
            dot = None
            for k, it in enumerate(silk_board):
                if str(it[0]) == "gr_circle" and k not in used_dots:
                    c = _xy(it, "center")
                    if c and math.hypot(c[0] - px, c[1] - py) < 2.0:
                        used_dots.add(k)
                        dot = fr.p(*c)
                        break
            if dot is None:
                silk = _silk_segs([it for it in fp if isinstance(it, list)])
                loc = pin1_dot(pads, silk) or pin1_dot(pads)
                dot = tf(*loc)
            _feat(d, grp, "%s pin-1 mark" % ref, [Part.makeCylinder(0.2, SILK_T, Vector(dot[0], dot[1], zs))],
                  SILK, ref)
            stats["pin1"] += 1
        mdl = _model_info(fp, proj) if bodies else None
        if bodies:
            shp = _read_step(mdl["path"], cache) if mdl and mdl["path"] else None
            if shp is None:
                stats["missing_bodies"].append(ref)
            else:
                s = shp.copy()
                if any(abs(v - 1) > 1e-9 for v in mdl["scale"]):
                    m = FreeCAD.Matrix()
                    m.scale(Vector(*mdl["scale"]))
                    s = s.transformGeometry(m)
                for ax, ang in ((Vector(1, 0, 0), mdl["rotate"][0]), (Vector(0, 1, 0), mdl["rotate"][1]),
                                (Vector(0, 0, 1), mdl["rotate"][2])):
                    if ang:
                        s.rotate(Vector(0, 0, 0), ax, -ang)
                s.translate(Vector(*mdl["offset"]))
                if side == "B":
                    s.rotate(Vector(0, 0, 0), Vector(0, 1, 0), 180)
                s.rotate(Vector(0, 0, 0), Vector(0, 0, 1), frot)
                bx, by = fr.p(fx, fy)
                s.translate(Vector(bx, by, T + CU if side == "F" else -CU))
                solids = sorted(s.Solids, key=lambda x: -x.Volume) or [s]
                _feat(d, grp, "%s body" % ref, solids[:1], _body_color(ref, value), ref)
                if len(solids) > 1:
                    _feat(d, grp, "%s leads" % ref, solids[1:], TIN, ref)
                stats["bodies"] += 1
    core = elec2._poly_face([fr.p(*q) for q in outer])
    if holes2d:
        core = core.cut(Part.makeCompound(holes2d))
    _feat(d, top, "substrate (FR-4)", [core.extrude(Vector(0, 0, T))], FR4)
    for side, opens, z in (("top", open_top, T), ("bottom", open_bot, -MASK_T)):
        m = core.cut(Part.makeCompound([o.makeOffset2D(0.05) for o in opens])) if opens else core
        _feat(d, top, "solder mask %s (%s)" % (side, mask), [m.extrude(Vector(0, 0, MASK_T)).translated(
            Vector(0, 0, z))], mcol)
    tr = {"F.Cu": [], "B.Cu": []}
    for s in _all(tree, "segment"):
        lay = _layer_of(s)
        if lay in tr:
            w = float(_get(s, "width")[1])
            z = T + MASK_T * 0.3 if lay == "F.Cu" else -CU * 0.5 - MASK_T * 0.3
            a, b = fr.p(*_xy(s, "start")), fr.p(*_xy(s, "end"))
            tr[lay] += [elec2._seg_solid(a, b, w, z, CU * 0.5)] + [
                Part.makeCylinder(w / 2, CU * 0.5, Vector(e[0], e[1], z)) for e in (a, b)]
    for lay, shp in tr.items():
        _feat(d, top, "tracks %s" % ("top" if lay == "F.Cu" else "bottom"), shp, (0.55, 0.75, 0.35))
    vias = []
    for v in _all(tree, "via"):
        c = fr.p(*_xy(v, "at"))
        size, drill = float(_get(v, "size")[1]), float(_get(v, "drill")[1])
        ring = Part.makeCylinder(size / 2, T + 2 * CU, Vector(c[0], c[1], -CU)).cut(
            Part.makeCylinder(drill / 2, T + 4 * CU, Vector(c[0], c[1], -2 * CU)))
        vias.append(ring)
    _feat(d, top, "vias", vias, TIN)
    rest = [s for k, it in enumerate(silk_board) if k not in used_dots
            for s in _gfx_solid(it, fr.p, T + MASK_T if _layer_of(it) == "F.SilkS" else -MASK_T - SILK_T)]
    _feat(d, top, "silkscreen (board)", rest, SILK)
    bb = core.BoundBox
    stats.update(size="%.1f x %.1f x %.2f mm" % (bb.XLength, bb.YLength, T), tracks=len(_all(tree, "segment")),
                 vias=len(vias), id=top.Label)
    return top, stats


# ================================================================== tools
def _proj_dir(path, d, label):
    if path:
        return os.path.abspath(os.path.expanduser(str(path)))
    base = os.path.dirname(d.FileName) if d and d.FileName else os.path.join(tempfile.gettempdir(), "aibridge-kicad")
    return os.path.join(base, re.sub(r"[^\w.-]+", "_", label).strip("_") + "-kicad")


@tool("kicad_footprint", "Real KiCad footprints from the installed libraries: "
      "fid='Package_SO:SOIC-8_3.9x4.9mm_P1.27mm' "
      "(or a bare name / package like SOT-23-5) gives its pads (number, type, position, size, drill, layers), "
      "courtyard and 3D STEP file; query='SOIC-8' lists matching ids", mutates=False)
def kicad_footprint(fid=None, query=None, limit=20):
    if query and not fid:
        hits = search_footprints(query, int(limit))
        return {"footprints": hits, "summary": "%d KiCad footprints match %r%s" % (
            len(hits), query, (": " + ", ".join(hits[:6])) if hits else "")}
    if not fid:
        raise ToolFailed("give fid='Lib:Name' or query='SOIC-8'")
    info = footprint_data(fid)
    pads = [{k: (round(v, 4) if isinstance(v, float) else v) for k, v in q.items() if k != "rratio"}
            for q in info["pads"]]
    c = info["courtyard"]
    step = info["model"]["path"] if info["model"] else None
    return {"fid": info["fid"], "file": info["path"], "pads": pads, "step": step,
            "courtyard": "%.2f x %.2f mm" % (c[2] - c[0], c[3] - c[1]), "smd": info["smd"],
            "summary": "%s: %d pads (%s), courtyard %.2f x %.2f mm, 3D %s" % (
                info["fid"], len(pads), "SMD" if info["smd"] else "through-hole", c[2] - c[0], c[3] - c[1],
                os.path.basename(step) if step else "none in the install")}


@tool("kicad_write", "Write a KiCad project from a schematic drawn by `schematic`: .kicad_sch (library symbols, "
      "labels on every pin, no-connect flags, PWR_FLAGs) and .kicad_pcb (KiCad library footprints with nets, rules "
      "placement: connectors on the edge, decoupling caps at their IC supply pin, no courtyard overlaps, pin-1 dots), "
      ".kicad_pro rules and library tables", mutates=False)
def kicad_write(ref=None, path=None, name=None, width=None, height=None, thickness="1.6mm", spacing="1mm"):
    d, g, data = elec_io._data(ref)
    stem = re.sub(r"[^\w.-]+", "_", name or g.Label).strip("_") or "board"
    out = _proj_dir(path, d, stem)
    r = write_kicad(data, out, stem, width, height, units.length(thickness), units.length(spacing))
    roles = r["roles"]
    nm = lambda k: ",".join(sorted(x for x, v in roles.items() if v == k)) or "none"
    return {"dir": out, "pcb": r["pcb"], "sch": r["sch"], "board": "%.1f x %.1f mm" % r["size"],
            "placement": r["placement"], "footprints": r["footprints"], "pwr_flags": r["pwr_flags"],
            "summary": "KiCad project %s: %d parts on a %.1f x %.1f mm board (edge connectors: %s; decoupling: %s); "
                       "schematic with %d PWR_FLAG(s); next: kicad_check path=%s" % (
                           out, len(data["parts"]), r["size"][0], r["size"][1], nm("conn"), nm("decap"),
                           len(r["pwr_flags"]), out)}


@tool("kicad_check", "KiCad's own checks on a project (path = folder, .kicad_pcb or .kicad_sch): erc=1 runs "
      "kicad-cli sch erc, drc=1 kicad-cli pcb drc with schematic parity; summarised by type with positions",
      mutates=False)
def kicad_check(path=None, erc=1, drc=1, parity=1, limit=12):
    pcb, schf = _files(path or ".")
    res, parts = {}, []
    if units.boolean(erc, "erc") and schf:
        res["erc"] = run_erc(schf, int(limit))
        e = res["erc"]
        parts.append("ERC %s (%d errors, %d warnings)" % ("passed" if e["passed"] else "FAILED", e["errors"],
                                                          e["warnings"]))
    if units.boolean(drc, "drc") and pcb:
        res["drc"] = run_drc(pcb, bool(units.boolean(parity, "parity")) and bool(schf), int(limit))
        e = res["drc"]
        parts.append("DRC %s (%d errors, %d warnings, %d unrouted connections%s)" % (
            "passed" if e["passed"] else "FAILED", e["errors"], e["warnings"], e["unrouted"],
            ", schematic parity checked" if schf and parity else ""))
    if not parts:
        raise ToolFailed("nothing to check at %s" % path, "give a KiCad project folder")
    res["passed"] = all(v["passed"] for v in res.values() if isinstance(v, dict))
    res["routed"] = res.get("drc", {}).get("unrouted", 0) == 0
    res["summary"] = "kicad-cli: " + "; ".join(parts)
    return res


@tool("kicad_fab", "Fabrication outputs by kicad-cli: Gerbers (copper, mask, paste, silk, edge), Excellon drill, "
      "placement (CPL) CSV, BOM CSV, STEP of the assembled board, zipped for JLCPCB/PCBWay (path = project)",
      mutates=False)
def kicad_fab(path=None, out=None, step=1):
    pcb, schf = _files(path or ".")
    if not pcb:
        raise ToolFailed("no .kicad_pcb at %s" % path, "write one with kicad_write")
    r = fab(pcb, schf, os.path.expanduser(out) if out else None, bool(units.boolean(step, "step")))
    r["summary"] = "fab zip %s: %d Gerbers, %d drill file(s)%s%s" % (
        r["zip"], len(r["gerbers"]), len(r["drill"]), ", pos + BOM" if schf else ", pos",
        "; STEP %s" % r["step"] if r["step"] else "")
    return r


@tool("kicad_route", "Autoroute a KiCad board with Freerouting headless (Specctra DSN/SES through KiCad's pcbnew), "
      "then run DRC; the board as it was is kept as <board>.kicad_pcb.before-route, and the board without tracks as "
      "<board>.kicad_pcb.unrouted", mutates=False)
def kicad_route(path=None, passes=20, timeout=600, check=1):
    pcb, schf = _files(path or ".")
    if not pcb:
        raise ToolFailed("no .kicad_pcb at %s" % path, "write one with kicad_write")
    r = route(pcb, int(passes), int(timeout))
    res = {"pcb": pcb, "tracks": r["tracks"], "vias": r["vias"], "backup": r["backup"], "before": r["before"]}
    s = "Freerouting: %d track segments, %d vias -> %s (board before this route: %s)" % (
        r["tracks"], r["vias"], pcb, os.path.basename(r["before"]))
    if units.boolean(check, "check"):
        res["drc"] = run_drc(pcb, bool(schf))
        e = res["drc"]
        s += "; DRC %s (%d errors, %d warnings, %d unrouted)" % ("clean" if e["clean"] else "passed" if e["passed"]
                                                                 else "FAILED", e["errors"], e["warnings"],
                                                                 e["unrouted"])
    res["summary"] = s
    return res


@tool("board_3d", "3D board in FreeCAD from a .kicad_pcb (an App::Part): FR-4 substrate with the Edge.Cuts outline "
      "and holes, solder mask (mask=green|black|blue|red|white...) with pad openings, copper pads, plated holes, "
      "tracks, vias, silkscreen outlines, ref-des and pin-1 marks, and each part's KiCad STEP body")
def board_3d(path=None, name=None, bodies=1, mask="green"):
    pcb, _s = _files(path or ".")
    if not pcb:
        raise ToolFailed("no .kicad_pcb at %s" % path, "write one with kicad_write")
    d = _doc()
    top, st = build_3d(d, pcb, name, bool(units.boolean(bodies, "bodies")), str(mask).lower())
    st["summary"] = "%s: %s board, %d parts (%d pads, %d with STEP bodies%s), ref-des and pin-1 marks on %d/%d, " \
                    "%d track segments, %d vias" % (
                        top.Label, st["size"], st["parts"], st["pads"], st["bodies"],
                        "; no STEP for " + ",".join(st["missing_bodies"]) if st["missing_bodies"] else "",
                        min(st["refdes"], st["pin1"]), st["parts"], st["tracks"], st["vias"])
    return st


DOCS = {
    "kicad_footprint": {"fid": "KiCad footprint id 'Lib:Name', a bare name, or a package (SOT-23-5, SOIC-8)",
                        "limit": "most search results (default 20)",
                        "query": "words to search footprint ids, e.g. 'SOIC-8', 'PinHeader 1x04', 'USB C Receptacle'",
                        "result": "pads with number, kind (smd/thru_hole), shape, x, y (mm, KiCad axes), w, h, drill, "
                                  "layers; courtyard; step file",
                        "example": "kicad_footprint fid=Resistor_SMD:R_0805_2012Metric"},
    "kicad_write": {"ref": "schematic group (from `schematic`); may be left out when there is one",
                    "path": "project folder (default '<sheet>-kicad' next to the model)",
                    "name": "project/file stem (default the sheet label)",
                    "width": "board width; with height fixes the outline (default: sized to the parts)",
                    "thickness": "board thickness, default 1.6mm",
                    "height": "board height; with width fixes the outline",
                    "spacing": "gap between part keepouts (courtyard + ref-des), default 1mm",
                    "parts": "each part may carry footprint='Lib:Name' and symbol='Lib:Name' (e.g. Timer:NE555D); "
                             "ICs without a library symbol get a box symbol from their pins",
                    "result": "dir, pcb, sch, board size, placement {ref: (x, y) mm from the board's top-left}",
                    "example": "kicad_write path=~/boards/blinker"},
    "kicad_check": {"path": "project folder, .kicad_pcb or .kicad_sch", "erc": "1 = schematic ERC",
                    "drc": "1 = board DRC", "limit": "most issues listed per check (counts cover all)",
                    "parity": "1 = DRC also compares board and schematic",
                    "result": "erc/drc: errors, warnings, unrouted, by_type, issues (type, severity, what, at); "
                              "passed = no errors, routed = nothing unrouted, clean = nothing at all",
                    "example": "kicad_check path=~/boards/blinker"},
    "kicad_fab": {"path": "project folder or .kicad_pcb", "out": "output folder (default <project>/fab)",
                  "step": "1 = also export the assembled board as STEP",
                  "result": "zip (Gerbers + drill + pos + BOM), files, step",
                  "example": "kicad_fab path=~/boards/blinker"},
    "kicad_route": {"path": "project folder or .kicad_pcb", "passes": "Freerouting passes (default 20)",
                    "timeout": "seconds before giving up (default 600)", "check": "1 = DRC afterwards",
                    "result": "tracks, vias, drc; before = the board as it was before this route "
                              "(.before-route, replaced by every route); backup = the board without tracks "
                              "(.unrouted, kept from the first route; none when the board came with tracks)",
                    "example": "kicad_route path=~/boards/blinker"},
    "board_3d": {"path": "project folder or .kicad_pcb", "name": "App::Part label (default '<board> board')",
                 "bodies": "1 = STEP bodies from the KiCad install (0 = bare board)",
                 "mask": "solder mask colour: green (default), black, blue, red, white, ...",
                 "result": "parts, pads, bodies, missing_bodies, pin1, refdes, size",
                 "example": "board_3d path=~/boards/blinker mask=black"},
}
