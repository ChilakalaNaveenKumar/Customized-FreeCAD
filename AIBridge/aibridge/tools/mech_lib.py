"""Standard mechanical parts from bd_warehouse (bearings, ISO/DIN screws, nuts, washers, O-rings, snap rings, keys,
pipes, flanges) at catalogue sizes, and a printability check (closed solid, wall thickness, overhangs) with STL/3MF."""
import hashlib
import json
import math
import os
import re
import subprocess

import FreeCAD
import Part
from FreeCAD import Vector

from .. import units
from ..registry import ToolFailed, doc as _doc, obj as _obj, tool
from .interior import _Kit, make_assembly

fl = units.fmt_len
LIB = os.path.join(os.path.expanduser(os.environ.get("AIBRIDGE_LIBRARY", "~/workarea/ai-cad/library")), "bd_warehouse")
SITE = os.path.join(LIB, "site-packages")   # build123d + OCP live here, apart from FreeCAD's own numpy/OCCT
SRC = os.path.join(LIB, "repo", "src")
CACHE = os.path.join(LIB, "cache")
TABLES = os.path.join(LIB, "size_tables.json")
STEEL, ZINC, BLACK = ((0.55, 0.57, 0.60), "bearing steel"), ((0.75, 0.77, 0.79), "steel, zinc plated"), \
    ((0.16, 0.16, 0.17), "alloy steel, black oxide")
RUBBER, STAIN = ((0.08, 0.08, 0.08), "NBR rubber"), ((0.78, 0.80, 0.81), "stainless steel")

# kind: (module, class, type kwarg, default type, table, family, title)
FAMILIES = {
    "bearing": ("bearing", "SingleRowDeepGrooveBallBearing", "bearing_type", "SKT",
                "data/single_row_deep_groove_ball_bearing_parameters.csv", "bearing", "Deep groove ball bearing"),
    "capped_bearing": ("bearing", "SingleRowCappedDeepGrooveBallBearing", "bearing_type", "SKT",
                       "data/single_row_capped_deep_groove_ball_bearing_parameters.csv", "bearing",
                       "Capped deep groove ball bearing"),
    "angular_contact_bearing": ("bearing", "SingleRowAngularContactBallBearing", "bearing_type", "SKT",
                                "data/single_row_angular_contact_ball_bearing_parameters.csv", "bearing",
                                "Angular contact ball bearing"),
    "cylindrical_roller_bearing": ("bearing", "SingleRowCylindricalRollerBearing", "bearing_type", "SKT",
                                   "data/single_row_cylindrical_roller_bearing_parameters.csv", "bearing",
                                   "Cylindrical roller bearing"),
    "tapered_roller_bearing": ("bearing", "SingleRowTaperedRollerBearing", "bearing_type", "SKT",
                               "data/single_row_tapered_roller_bearing_parameters.csv", "bearing",
                               "Tapered roller bearing"),
    "socket_head_screw": ("fastener", "SocketHeadCapScrew", "fastener_type", "iso4762",
                          "data/socket_head_cap_parameters.csv", "screw", "Socket head cap screw"),
    "hex_bolt": ("fastener", "HexHeadScrew", "fastener_type", "iso4014", "data/hex_head_parameters.csv", "screw",
                 "Hex head bolt"),
    "flange_bolt": ("fastener", "HexHeadWithFlangeScrew", "fastener_type", "din1662",
                    "data/hex_head_with_flange_parameters.csv", "screw", "Hex flange bolt"),
    "countersunk_screw": ("fastener", "CounterSunkScrew", "fastener_type", "iso10642",
                          "data/countersunk_head_parameters.csv", "screw", "Countersunk screw"),
    "button_head_screw": ("fastener", "ButtonHeadScrew", "fastener_type", "iso7380_1",
                          "data/button_head_parameters.csv", "screw", "Button head screw"),
    "pan_head_screw": ("fastener", "PanHeadScrew", "fastener_type", "iso14583", "data/pan_head_parameters.csv",
                       "screw", "Pan head screw"),
    "cheese_head_screw": ("fastener", "CheeseHeadScrew", "fastener_type", "iso7048",
                          "data/cheese_head_parameters.csv", "screw", "Cheese head screw"),
    "set_screw": ("fastener", "SetScrew", "fastener_type", "iso4026", "data/setscrew_parameters.csv", "screw",
                  "Set screw"),
    "shoulder_screw": ("fastener", "ShoulderScrew", "fastener_type", "iso7379", "data/shoulder_screw.csv", "screw",
                       "Shoulder screw"),
    "hex_nut": ("fastener", "HexNut", "fastener_type", "iso4032", "data/hex_nut_parameters.csv", "nut", "Hex nut"),
    "flange_nut": ("fastener", "HexNutWithFlange", "fastener_type", "din1665",
                   "data/hex_nut_with_flange_parameters.csv", "nut", "Hex flange nut"),
    "square_nut": ("fastener", "SquareNut", "fastener_type", "din557", "data/square_nut_parameters.csv", "nut",
                   "Square nut"),
    "cap_nut": ("fastener", "DomedCapNut", "fastener_type", "din1587", "data/domed_cap_nut_parameters.csv", "nut",
                "Domed cap nut"),
    "heat_set_insert": ("fastener", "HeatSetNut", "fastener_type", "McMaster-Carr",
                        "data/heatset_nut_parameters.csv", "nut", "Heat-set insert"),
    "washer": ("fastener", "PlainWasher", "fastener_type", "iso7089", "data/plain_washer_parameters.csv", "washer",
               "Plain washer"),
    "chamfered_washer": ("fastener", "ChamferedWasher", "fastener_type", "iso7090",
                         "data/chamfered_washer_parameters.csv", "washer", "Chamfered washer"),
    "lock_washer": ("fastener", "InternalToothLockWasher", "fastener_type", "din6797",
                    "data/internal_tooth_lock_washer_parameters.csv", "washer", "Internal tooth lock washer"),
    "o_ring": ("o_rings", "ORing", "o_ring_type", "iso3601", "data/o-ring_parameters.csv", "oring", "O-ring"),
    "external_snap_ring": ("retaining_ring", "ExternalSnapRing", None, "din471", "data/din471.csv", "ring",
                           "External snap ring"),
    "internal_snap_ring": ("retaining_ring", "InternalSnapRing", None, "din472", "data/din472.csv", "ring",
                           "Internal snap ring"),
    "shaft_key": ("shaft_key", "ShaftKey", None, "din6885", "data/shaft_key_parameters.csv", "key", "Parallel key"),
    "pipe": ("pipe", "Pipe", None, None, "data/pipe.csv", "pipe", "Pipe"),
    "weld_neck_flange": ("flange", "WeldNeckFlange", None, None, None, "flange", "Weld neck flange"),
    "slip_on_flange": ("flange", "SlipOnFlange", None, None, None, "flange", "Slip-on flange"),
    "socket_weld_flange": ("flange", "SocketWeldFlange", None, None, None, "flange", "Socket weld flange"),
    "blind_flange": ("flange", "BlindFlange", None, None, None, "flange", "Blind flange"),
    "lapped_flange": ("flange", "LappedFlange", None, None, None, "flange", "Lapped flange"),
}
ALIASES = {"ball_bearing": "bearing", "deep_groove_bearing": "bearing", "socket_screw": "socket_head_screw",
           "cap_screw": "socket_head_screw", "shcs": "socket_head_screw", "bolt": "hex_bolt", "hex_screw": "hex_bolt",
           "nut": "hex_nut", "plain_washer": "washer", "oring": "o_ring", "circlip": "external_snap_ring",
           "snap_ring": "external_snap_ring", "key": "shaft_key", "flange": "weld_neck_flange",
           "insert": "heat_set_insert"}
FLANGE_CLASSES = (150, 300, 400, 600, 900, 1500, 2500)
PIPE_MATERIALS = ("abs", "copper", "iron", "pvc", "stainless", "steel")
DOCS = {
    "std_part": {
        "kind": "bearing, capped_bearing, angular_contact_bearing, cylindrical_roller_bearing, tapered_roller_bearing, "
                "socket_head_screw, hex_bolt, flange_bolt, countersunk_screw, button_head_screw, pan_head_screw, "
                "cheese_head_screw, set_screw, shoulder_screw, hex_nut, flange_nut, square_nut, cap_nut, "
                "heat_set_insert, washer, chamfered_washer, lock_washer, o_ring, external_snap_ring, "
                "internal_snap_ring, shaft_key, pipe, weld_neck_flange, slip_on_flange, socket_weld_flange, "
                "blind_flange, lapped_flange (or the bd_warehouse class name)",
        "size": "catalogue size: bearing 'M8-22-7' or its number '608'; screw/nut 'M6-1' or 'M6' (coarse pitch); "
                "washer 'M6'; o_ring ISO 3601 code '014' or 'IDxW' like '10.82x1.78'; snap ring shaft/bore "
                "diameter '10'; shaft_key shaft diameter; pipe/flange NPS like '1' or '1 1/2'",
        "length": "screws, shaft_key, pipe: length (units ok, e.g. 20mm)",
        "standard": "override the standard, e.g. iso4017 (fully threaded hex), din931, iso4035 (thin nut), "
                    "asme_b18.3, iso7093 (large washer)",
        "material": "pipe: steel (default), stainless, iron, copper, pvc, abs",
        "schedule": "pipe: identifier/schedule, default 40 (steel/iron), 40S (stainless), K/L/M (copper)",
        "flange_class": "flanges: pressure class 150 (default), 300, 400, 600, 900, 1500, 2500",
        "at": "position 'x,y,z' (units ok); screws: underside of the head sits here, shank goes along -axis",
        "axis": "direction of the part's axis: z (default), -z, x, -x, y, -y or 'dx,dy,dz'",
        "thread": "screws/nuts: 1 = model the real thread (slower, many faces); default plain cylinder",
        "name": "label (default '<kind> <size>', e.g. 'Deep groove ball bearing M8-22-7')",
        "result": "App::Part with AIKind/AISpec; its solid carries PartNumber/PartDescription for assembly_bom",
        "example": "std_part kind=bearing size=608 at=0,0,10mm ; std_part kind=socket_head_screw size=M6 length=20mm",
    },
    "std_part_sizes": {
        "kind": "as std_part", "standard": "optional standard to list (default the kind's usual one); "
                                           "pipe: a material to list its schedules",
        "flange_class": "flanges: pressure class to list sizes for (default 150)",
        "result": "valid sizes (and standards; nominal lengths for screws), straight from the bd_warehouse tables",
        "example": "std_part_sizes kind=bearing",
    },
    "print_check": {
        "refs": "parts to check, comma separated (solids, Bodies, std parts)",
        "min_wall": "smallest wall the printer can make, default 0.8mm (two 0.4 mm lines); structural walls 2mm",
        "overhang": "largest overhang from vertical printed without supports, default 45deg",
        "export": "stl, 3mf or 'stl,3mf' to also write the files (only when the part is closed); default none",
        "path": "output folder or file base (default next to the saved model, else the temp folder)",
        "samples": "points measured over the surface, default 1500 (more = slower, finer)",
        "result": "closed, min_wall_found, thin_area, overhang area and faces, bed footprint, printable",
        "example": "print_check refs=Case_Base min_wall=2mm overhang=45deg export=stl,3mf",
    },
}


def _fail(msg, hint=None):
    raise ToolFailed(msg, hint)


# ------------------------------------------------------------------ size tables

_TAB = {}


def _table(name):
    if not _TAB:
        if not os.path.exists(TABLES):
            _fail("the bd_warehouse size tables are missing (%s)" % TABLES, "run library/tools/bd_cat.py")
        with open(TABLES) as f:
            _TAB.update(json.load(f))
    return _TAB[name]


def _cols(t):
    return [c.strip() for c in t["columns"]]


def _types(t):
    return sorted({c.split(":")[0] for c in _cols(t) if ":" in c})


def _rows(t, typ):
    """{size: {param: value}} for one standard (columns 'type:param'); plain tables keep every column."""
    cols, out = _cols(t), {}
    for r in t["rows"]:
        if not r or not r[0].strip():
            continue
        if typ is None or not any(":" in c for c in cols):
            vals = {c: v.strip() for c, v in zip(cols[1:], r[1:])}
        else:
            vals = {c.split(":", 1)[1]: v.strip() for c, v in zip(cols, r) if c.startswith(typ + ":")}
            if not any(v for v in vals.values()):
                continue
        out[r[0].strip()] = vals
    return out


def _flange_sizes(cls_):
    t = _table("data_flange/flange_data_class_%d.csv" % cls_)
    return [r[0].strip() for r in t["rows"] if r and r[0].strip()]


def _kind(kind):
    k = re.sub(r"[\s-]+", "_", str(kind).strip().lower())
    k = ALIASES.get(k, k)
    if k in FAMILIES:
        return k
    for name, f in FAMILIES.items():   # the bd_warehouse class name works too
        if f[1].lower() == str(kind).strip().lower():
            return name
    _fail("unknown standard part kind %r" % kind, "kinds: " + ", ".join(FAMILIES))


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _hint_list(vals, n=40):
    vals = list(vals)
    return ", ".join(vals[:n]) + (" ... (%d in all; std_part_sizes lists them)" % len(vals) if len(vals) > n else "")


def _pick_size(kind, size, typ):
    """(catalogue size, table row) for what the user typed, or ToolFailed listing the valid sizes."""
    fam = FAMILIES[kind]
    rows = _rows(_table(fam[4]), typ)
    s = str(size).strip()
    if s in rows:
        return s, rows[s]
    up = {k.upper(): k for k in rows}
    if s.upper() in up:
        return up[s.upper()], rows[up[s.upper()]]
    f = fam[5]
    if f == "bearing":   # catalogue number 608 -> M8-22-7
        for k, r in rows.items():
            if _des(r) == s.upper():
                return k, r
    if f in ("screw", "nut"):
        m = re.match(r"^(M[\d.]+)$", s.upper())
        if m:
            hits = [k for k in rows if k.upper().startswith(m.group(1) + "-")]
            if hits:   # the coarse (largest) pitch is the standard one
                k = max(hits, key=lambda x: _num(x.split("-")[1]) or 0)
                return k, rows[k]
    if f == "washer":
        k = s.upper().split("-")[0]
        if k in up:
            return up[k], rows[up[k]]
    if f == "oring":
        if re.match(r"^\d{1,3}$", s) and s.zfill(3) in rows:
            return s.zfill(3), rows[s.zfill(3)]
        m = re.match(r"^([\d.]+)\s*[x*]\s*([\d.]+)", s.lower())
        if m:
            a, b = float(m.group(1)), float(m.group(2))
            best = min(rows, key=lambda k: abs(float(rows[k]["id"]) - a) + 3 * abs(float(rows[k]["w"]) - b))
            r = rows[best]
            if abs(float(r["id"]) - a) <= max(0.15, 0.02 * a) and abs(float(r["w"]) - b) <= 0.1:
                return best, r
            near = sorted(rows, key=lambda k: abs(float(rows[k]["id"]) - a) + 3 * abs(float(rows[k]["w"]) - b))[:6]
            _fail("no ISO 3601 O-ring is %s x %s mm" % (a, b),
                  "nearest: " + ", ".join("%s (%s x %s)" % (k, rows[k]["id"], rows[k]["w"]) for k in near))
    if f in ("ring", "key"):
        x = _num(re.sub(r"\s*mm$", "", s))
        for k in rows:
            if x is not None and _num(k) == x:
                return k, rows[k]
    _fail("%s has no size %r%s" % (fam[6].lower(), size, (" in %s" % typ) if typ else ""),
          "valid sizes: " + _hint_list(rows))


def _des(r):
    return r.get("Designation", "").replace("*", "").strip().upper()


def _screw_lengths(typ):
    for r in _table("data/nominal_screw_lengths.csv")["rows"]:
        if r and r[0].strip() == typ:
            return [float(x) for x in r[2].split(",") if x.strip()]
    return []


def _nps(v):
    s = str(v).strip().lower().replace('"', "").replace("in", "").replace("nps", "").strip()
    return re.sub(r"\s+", " ", s)


# ------------------------------------------------------------------ build123d worker (its own process)

WORKER = r"""
import json, sys, importlib
req = json.load(sys.stdin)
try:
    from build123d import export_brep, Edge
    cls = getattr(importlib.import_module("bd_warehouse." + req["module"]), req["cls"])
    kw = dict(req["kwargs"])
    if req.get("path_length"):
        kw["path"] = Edge.make_line((0, 0, 0), (0, 0, req["path_length"]))
    p = cls(*req["args"], **kw)
    export_brep(p, req["out"])
    print("@@" + json.dumps({"valid": bool(p.is_valid), "volume": p.volume, "solids": len(p.solids())}))
except Exception as e:
    print("@@" + json.dumps({"error": "%s: %s" % (type(e).__name__, e)}))
"""


def _python():
    p = os.environ.get("AIBRIDGE_BD_PYTHON") or os.path.join(FreeCAD.getHomePath(), "bin", "python")
    if not os.path.exists(p):
        _fail("no Python found for build123d (%s)" % p, "set AIBRIDGE_BD_PYTHON to FreeCAD's bin/python")
    return p


def _build(req):
    """Shape for one bd_warehouse call: run in a separate Python (build123d brings its own OCCT), BREP cached."""
    key = hashlib.sha1(json.dumps(req, sort_keys=True).encode()).hexdigest()[:20]
    out = os.path.join(CACHE, key + ".brep")
    if not os.path.exists(out):
        if not os.path.isdir(os.path.join(SITE, "build123d")):
            _fail("build123d is not installed for the standard-part library (%s)" % SITE,
                  "FreeCAD's python -m pip install --target %s 'build123d>=0.12,<0.14' bd_materials" % SITE)
        os.makedirs(CACHE, exist_ok=True)
        env = dict(os.environ, PYTHONPATH=os.pathsep.join([SITE, SRC]), OMP_NUM_THREADS="2", PYTHONNOUSERSITE="1")
        tmp = out + ".%d.tmp" % os.getpid()
        try:
            pr = subprocess.run([_python(), "-s", "-c", WORKER], input=json.dumps(dict(req, out=tmp)), env=env,
                                capture_output=True, text=True, timeout=300, cwd=CACHE)
        except subprocess.TimeoutExpired:
            _fail("building the part took over 5 minutes", "try thread=0 or a smaller size")
        line = [x for x in pr.stdout.splitlines() if x.startswith("@@")]
        info = json.loads(line[-1][2:]) if line else {"error": (pr.stderr or "no output").strip()[-400:]}
        if info.get("error"):
            if os.path.exists(tmp):
                os.remove(tmp)
            _fail("bd_warehouse could not build it: %s" % info["error"], "check the size/standard with std_part_sizes")
        os.replace(tmp, out)
    sh = Part.read(out)
    if sh.isNull() or not sh.Solids:
        _fail("the built part has no solid", "try another size")
    return sh


# ------------------------------------------------------------------ std_part

def _axis_rot(axis):
    a = str(axis).strip().lower()
    named = {"z": (0, 0, 1), "-z": (0, 0, -1), "x": (1, 0, 0), "-x": (-1, 0, 0), "y": (0, 1, 0), "-y": (0, -1, 0),
             "up": (0, 0, 1), "down": (0, 0, -1)}
    if a in named:
        v = Vector(*named[a])
    else:
        try:
            v = Vector(*[float(x) for x in a.split(",")])
        except (TypeError, ValueError):
            v = Vector()
        if len(a.split(",")) != 3 or v.Length < 1e-9:
            _fail("cannot read axis %r" % axis, "use z, -z, x, -x, y, -y or 'dx,dy,dz'")
    return FreeCAD.Rotation(Vector(0, 0, 1), v.normalize())


def _unique_label(d, base):
    lbl, i = base, 2
    while d.getObjectsByLabel(lbl):
        lbl, i = "%s (%d)" % (base, i), i + 1
    return lbl


def _req(kind, size, length, standard, material, schedule, flange_class, thread):
    """(worker request, catalogue size, dims, spec text, part number, colour+material, note)."""
    mod, cls, tkw, tdef, _tab, fam, title = FAMILIES[kind]
    note = ""
    if fam in ("bearing", "screw", "nut", "washer", "oring"):
        typ = str(standard).strip() if standard else tdef
        types = _types(_table(FAMILIES[kind][4]))
        if typ not in types:
            low = {t.lower(): t for t in types}
            typ = low.get(typ.lower().replace(" ", ""), typ)
            if typ not in types:
                _fail("%s has no standard %r" % (title.lower(), standard), "standards: " + ", ".join(types))
        sz, row = _pick_size(kind, size, typ)
        kw = {tkw: typ}
        args = [sz]
        if fam == "screw":
            if length is None:
                nl = _screw_lengths(typ)
                _fail("a screw needs length=", "e.g. length=20mm%s" % (
                    "; nominal %s lengths: %s" % (typ, ", ".join("%g" % x for x in nl)) if nl else ""))
            L = units.length(length)
            if L <= 0:
                _fail("length must be above 0", "e.g. length=20mm")
            args.append(L)
            nl = _screw_lengths(typ)
            if nl and all(abs(L - x) > 1e-6 for x in nl):
                note = "%g mm is not a stock %s length (nearest %g mm)" % (L, typ, min(nl, key=lambda x: abs(x - L)))
        if fam in ("screw", "nut"):
            kw["simple"] = str(thread).lower() not in ("1", "true", "yes")
        std = typ.upper().replace("ISO", "ISO ").replace("DIN", "DIN ")
        if fam == "bearing":
            d_, D_ = row.get("d"), row.get("D")
            B_ = row.get("B") or row.get("T")
            dims = {"bore": _num(d_), "outer_diameter": _num(D_), "width": _num(B_)}
            des = _des(row)
            spec = "%s %s (%s x %s x %s mm%s)" % (title, sz, d_, D_, B_, (", %s" % des) if des else "")
            pn = "%s %s" % (typ, des or sz)
            mat = STEEL
        elif fam == "screw":
            dims = {"length": args[1], "head_diameter": _num(row.get("dk")), "head_height": _num(row.get("k"))}
            spec = "%s %s %sx%g" % (std, title.lower(), sz, args[1])
            pn = "%s %sx%g" % (std, sz, args[1])
            mat = BLACK if typ in ("iso4762", "iso10642", "iso7380_1", "iso4026", "iso7379") else ZINC
        elif fam == "nut":
            dims = {"height": _num(row.get("m")), "across_flats": _num(row.get("s"))}
            spec, pn, mat = "%s %s %s" % (std, title.lower(), sz), "%s %s" % (std, sz), ZINC
        elif fam == "washer":
            dims = {"inner_diameter": _num(row.get("d1")), "outer_diameter": _num(row.get("d2")),
                    "thickness": _num(row.get("h"))}
            spec, pn, mat = "%s %s %s" % (std, title.lower(), sz), "%s %s" % (std, sz), ZINC
        else:
            dims = {"inner_diameter": _num(row.get("id")), "cross_section": _num(row.get("w"))}
            spec = "ISO 3601 O-ring %s (%s x %s mm)" % (sz, row.get("id"), row.get("w"))
            pn, mat = "ISO3601-%s" % sz, RUBBER
        return {"module": mod, "cls": cls, "args": args, "kwargs": kw}, sz, dims, spec, pn, mat, note
    if fam == "ring":
        sz, row = _pick_size(kind, size, None)
        dims = {"nominal": _num(sz), "thickness": _num(row.get("s")), "free_diameter": _num(row.get("d3"))}
        std = tdef.upper().replace("DIN", "DIN ")
        return ({"module": mod, "cls": cls, "args": [sz], "kwargs": {}}, sz, dims,
                "%s %s %s" % (std, title.lower(), sz), "%s %s" % (std, sz), BLACK, note)
    if fam == "key":
        sz, row = _pick_size(kind, size, tdef)
        if length is None:
            _fail("a key needs length=", "e.g. length=20mm")
        L = units.length(length)
        dims = {"width": _num(row.get("b")), "height": _num(row.get("h")), "length": L}
        return ({"module": mod, "cls": cls, "args": [int(float(sz)), L], "kwargs": {}}, sz, dims,
                "DIN 6885 key %s x %s x %g for shaft %s" % (row.get("b"), row.get("h"), L, sz),
                "DIN6885-A %sx%sx%g" % (row.get("b"), row.get("h"), L), ZINC, note)
    if fam == "pipe":
        nps = _nps(size)
        mt = str(material or "steel").strip().lower()
        if mt not in PIPE_MATERIALS:
            _fail("unknown pipe material %r" % material, "use " + ", ".join(PIPE_MATERIALS))
        rows = [r for r in _table("data/pipe.csv")["rows"] if r and r[0].strip() == nps]
        if not rows:
            _fail("no pipe NPS %r" % size, "NPS sizes: " + ", ".join(dict.fromkeys(
                r[0] for r in _table("data/pipe.csv")["rows"] if r)))
        ids = [r[2].strip() for r in rows if r[1].strip() == mt]
        if not ids:
            _fail("NPS %s does not come in %s" % (nps, mt), "materials for it: " + ", ".join(
                sorted({r[1] for r in rows})))
        sch = str(schedule).strip().upper() if schedule else next(
            (x for x in ("40", "40S", "STD", "L", "K", "M") if x in ids), ids[0])
        if sch not in ids:
            _fail("NPS %s %s has no schedule %r" % (nps, mt, schedule), "schedules: " + ", ".join(ids))
        if length is None:
            _fail("a pipe needs length=", "e.g. length=500mm")
        L = units.length(length)
        r = [r for r in rows if r[1].strip() == mt and r[2].strip() == sch][0]
        od, t = float(r[3]) * 25.4, float(r[4]) * 25.4
        dims = {"outer_diameter": round(od, 3), "wall": round(t, 3), "length": L}
        col = {"stainless": STAIN, "copper": ((0.76, 0.48, 0.24), "copper"), "pvc": ((0.85, 0.86, 0.88), "PVC"),
               "abs": ((0.15, 0.15, 0.15), "ABS"), "iron": ((0.35, 0.35, 0.37), "cast iron")}.get(
            mt, ((0.4, 0.42, 0.45), "carbon steel"))
        return ({"module": mod, "cls": cls, "args": [], "kwargs": {"nps": nps, "material": mt, "identifier": sch},
                 "path_length": L}, nps, dims, "NPS %s sch %s %s pipe, %g mm long (OD %.1f, wall %.2f)" % (
                    nps, sch, mt, L, od, t), "NPS%s-%s-%s-L%g" % (nps, sch, mt, L), col, note)
    try:
        fc = int(float(flange_class or 150))
    except (TypeError, ValueError):
        fc = -1
    if fc not in FLANGE_CLASSES:
        _fail("unknown flange class %r" % flange_class, "classes: " + ", ".join(map(str, FLANGE_CLASSES)))
    nps = _nps(size)
    valid = _flange_sizes(fc)
    if nps not in valid:
        _fail("class %d flanges have no NPS %r" % (fc, size), "valid sizes: " + ", ".join(valid))
    row = dict(zip(_cols(_table("data_flange/flange_data_class_%d.csv" % fc)), [
        r for r in _table("data_flange/flange_data_class_%d.csv" % fc)["rows"] if r and r[0].strip() == nps][0]))
    dims = {"outer_diameter": _num(row.get("O")), "thickness": _num(row.get("tf"))}
    return ({"module": mod, "cls": cls, "args": [], "kwargs": {"nps": nps, "flange_class": fc}}, nps, dims,
            "ASME B16.5 class %d %s NPS %s" % (fc, title.lower(), nps), "B16.5-%d-%s-NPS%s" % (
                fc, cls, nps), ((0.42, 0.44, 0.47), "forged carbon steel A105"), note)


@tool("std_part", "Real standard part from the bd_warehouse catalogue at a stock size: bearings (size=608 or "
      "M8-22-7), ISO/DIN screws (size=M6 length=20mm), nuts, washers, O-rings, snap rings, keys, pipes, flanges; "
      "at='x,y,z', axis=z|-z|x|..; std_part_sizes lists sizes")
def std_part(kind, size, length=None, at="0,0,0", axis="z", standard=None, material=None, schedule=None,
             flange_class=None, thread=False, name=None):
    d = _doc()
    k = _kind(kind)
    req, sz, dims, spec, pn, mat, note = _req(k, size, length, standard, material, schedule, flange_class, thread)
    sh = _build(req)
    if not sh.isValid():
        sh.fix(1e-7, 1e-7, 1e-7)
    p = units.point(at)
    pl = FreeCAD.Placement(p, _axis_rot(axis))
    kit = _Kit()
    kit.add("body", sh, "std", spec=spec)
    bb = sh.optimalBoundingBox() if hasattr(sh, "optimalBoundingBox") else sh.BoundBox
    size_text = "%s x %s x %s" % (fl(bb.XLength), fl(bb.YLength), fl(bb.ZLength))
    lbl = _unique_label(d, str(name).strip() if name else "%s %s" % (FAMILIES[k][6], sz))
    args = {a: v for a, v in dict(kind=k, size=size, length=length, at=at, axis=axis, standard=standard,
                                  material=material, schedule=schedule, flange_class=flange_class,
                                  thread=thread).items() if v not in (None, False)}
    asm, lbl, kids = make_assembly(d, k, kit, pl, lbl, args, {"std": mat}, size_text, "Standard parts")
    asm.addProperty("App::PropertyString", "AISpec", "AI", "standard part spec")
    asm.AISpec = spec
    for o in kids:
        for prop, val in (("PartNumber", pn), ("PartDescription", spec), ("PartVendor", "standard part")):
            if prop not in o.PropertiesList:
                o.addProperty("App::PropertyString", prop, "Part", prop)
            setattr(o, prop, val)
    s = "%s %s: %s at (%s, %s, %s), axis %s" % (lbl, "" if lbl.startswith(spec) else "= " + spec, size_text,
                                                 fl(p.x), fl(p.y), fl(p.z), axis)
    if note:
        s += "; " + note
    return {"id": lbl, "spec": spec, "size": sz, "part_number": pn, "dims": dims, "solids": len(sh.Solids),
            "summary": re.sub(r"\s+", " ", s)}


@tool("std_part_sizes", "Valid catalogue sizes (and standards) for a std_part kind, from the bd_warehouse tables; "
      "kind=bearing|socket_head_screw|hex_nut|washer|o_ring|pipe|weld_neck_flange|...", mutates=False)
def std_part_sizes(kind, standard=None, flange_class=None):
    k = _kind(kind)
    mod, cls, tkw, tdef, tab, fam, title = FAMILIES[k]
    out = {"kind": k, "class": cls}
    if fam == "flange":
        fc = int(float(flange_class or 150))
        if fc not in FLANGE_CLASSES:
            _fail("unknown flange class %r" % flange_class, "classes: " + ", ".join(map(str, FLANGE_CLASSES)))
        out.update(flange_class=fc, sizes=_flange_sizes(fc), classes=list(FLANGE_CLASSES))
    elif fam == "pipe":
        rows = _table(tab)["rows"]
        out["sizes"] = list(dict.fromkeys(r[0] for r in rows if r))
        out["materials"] = list(PIPE_MATERIALS)
        if standard:
            out["schedules"] = sorted({r[2] for r in rows if r and r[1] == str(standard).lower()})
    else:
        t = _table(tab)
        typ = str(standard).strip() if standard else tdef
        types = _types(t)
        if types and typ not in types:
            _fail("%s has no standard %r" % (title.lower(), standard), "standards: " + ", ".join(types))
        rows = _rows(t, typ if types else None)
        out.update(standard=typ, standards=types or [tdef], sizes=list(rows))
        if fam == "bearing":
            out["designations"] = {kk: _des(r) for kk, r in rows.items() if _des(r)}
        if fam == "screw":
            out["nominal_lengths_mm"] = _screw_lengths(typ)
    return dict(out, summary="%s: %d sizes%s" % (title, len(out["sizes"]), (
        " (%s)" % out["standard"]) if out.get("standard") else ""))


# ------------------------------------------------------------------ printability

def _shape_of(o):
    sh = Part.getShape(o)   # global placement, works for App::Part std parts and Bodies alike
    if sh.isNull():
        _fail("%s has no shape" % o.Label, "give a solid part")
    return sh


def _samples(sh, n):
    """[(point, outward normal, weight, face no.)] spread over the faces by area."""
    total = sum(f.Area for f in sh.Faces) or 1.0
    out = []
    for i, f in enumerate(sh.Faces):
        want = max(1, int(round(n * f.Area / total)))
        g = max(1, int(math.ceil(math.sqrt(want * 1.5))))
        u0, u1, v0, v1 = f.ParameterRange
        pts = []
        for a in range(g):
            for b in range(g):
                u, v = u0 + (a + 0.5) * (u1 - u0) / g, v0 + (b + 0.5) * (v1 - v0) / g
                try:
                    p = f.valueAt(u, v)
                    if f.isInside(p, 1e-6, True):
                        pts.append((p, f.normalAt(u, v)))
                except Exception:
                    pass
        if not pts:
            try:
                u, v = f.Surface.parameter(f.CenterOfMass)
                pts = [(f.valueAt(u, v), f.normalAt(u, v))]
            except Exception:
                continue
        w = f.Area / len(pts)
        out.extend((p, nv, w, i + 1) for p, nv in pts)
    return out


def _tris(mesh):
    import numpy as np
    pts, fac = mesh.Topology
    P = np.array([(q.x, q.y, q.z) for q in pts]) if pts and hasattr(pts[0], "x") else np.array(pts)
    T = P[np.array(fac)]
    v0, e1, e2 = T[:, 0], T[:, 1] - T[:, 0], T[:, 2] - T[:, 0]
    return v0, e1, e2, np.cross(e1, e2)


def _thickness(tris, p, nv):
    """Distance from p straight into the part to the nearest wall the ray leaves through (None if none)."""
    import numpy as np
    v0, e1, e2, fn = tris
    o, dv = np.array((p.x, p.y, p.z)), -np.array((nv.x, nv.y, nv.z))
    h = np.cross(dv, e2)
    a = (e1 * h).sum(1)
    ok = (np.abs(a) > 1e-12) & ((fn @ dv) > 0)   # only facets the ray exits through
    f = np.where(ok, 1.0 / np.where(ok, a, 1.0), 0.0)
    s = o - v0
    u = f * (s * h).sum(1)
    q = np.cross(s, e1)
    v = f * (q @ dv)
    t = f * (e2 * q).sum(1)
    hit = ok & (u >= -1e-9) & (v >= -1e-9) & (u + v <= 1 + 1e-9) & (t > 1e-6)
    return float(t[hit].min()) if hit.any() else None


def _check_one(o, min_wall, over_deg, n):
    import MeshPart
    sh = _shape_of(o)
    sols = sh.Solids
    closed = bool(sols) and all(s.isValid() and all(sl.isClosed() for sl in s.Shells) for s in sols)
    bb = sh.BoundBox
    defl = max(0.01, min(0.2, bb.DiagonalLength / 2000.0))
    mesh = MeshPart.meshFromShape(Shape=sh, LinearDeflection=defl, AngularDeflection=0.3, Relative=False)
    if mesh.hasNonManifolds() or not mesh.isSolid():
        closed = False
    res = {"part": o.Label, "closed": closed, "size": "%s x %s x %s" % (fl(bb.XLength), fl(bb.YLength),
                                                                        fl(bb.ZLength)), "mesh": mesh}
    if not sols:
        res.update(printable=False, issues=["no solid (open surface or sketch)"])
        return res
    smp = _samples(sh, n)
    tris = _tris(mesh)
    thin_w, area, tmin, tmin_at = 0.0, 0.0, None, None
    lim = math.sin(math.radians(over_deg))
    over_faces, over_area, flat_down, max_over = {}, 0.0, 0.0, 0.0
    foot = 0.0
    for p, nv, w, fi in smp:
        area += w
        t = _thickness(tris, p, nv)
        if t is not None:
            if tmin is None or t < tmin:
                tmin, tmin_at = t, p
            if t < min_wall - 1e-3:
                thin_w += w
        if nv.z < -1e-6:
            if nv.z < -0.9999 and p.z - bb.ZMin < 1e-3:
                foot += w   # on the bed
                continue
            ang = math.degrees(math.asin(min(1.0, -nv.z)))
            max_over = max(max_over, ang)
            if -nv.z > lim + 1e-9:
                over_area += w
                over_faces[fi] = over_faces.get(fi, 0.0) + w
                if nv.z < -0.9999:
                    flat_down += w
    issues = []
    if not closed:
        issues.append("not a closed, valid solid (open shell or bad geometry)")
    if thin_w > 0:
        issues.append("walls thinner than %s: thinnest %s at (%s, %s, %s), %.1f mm2 of surface" % (
            fl(min_wall), fl(tmin), fl(tmin_at.x), fl(tmin_at.y), fl(tmin_at.z), thin_w))
    top = sorted(over_faces.items(), key=lambda kv: -kv[1])[:5]
    res.update({
        "printable": closed and thin_w == 0, "issues": issues,
        "min_wall_found": round(tmin, 3) if tmin is not None else None,
        "thin_area_mm2": round(thin_w, 1),
        "overhang_area_mm2": round(over_area, 1), "overhang_pct": round(100.0 * over_area / (area or 1), 1),
        "max_overhang_deg": round(max_over, 1), "flat_ceiling_mm2": round(flat_down, 1),
        "overhang_faces": ["Face%d (%.0f mm2)" % kv for kv in top], "supports_needed": over_area > 0,
        "bed_contact_mm2": round(foot, 1), "samples": len(smp)})
    return res


@tool("print_check", "3D-print check of parts: closed valid solid, wall thickness against min_wall (rays through "
      "the part), overhangs beyond overhang=45deg (area + faces), bed contact; export=stl,3mf also writes the files",
      mutates=False)
def print_check(refs, min_wall="0.8mm", overhang="45deg", export=None, path=None, samples=1500):
    objs = [_obj(r.strip()) for r in str(refs).split(",") if r.strip()]
    if not objs:
        _fail("no parts given", "refs=Part1,Part2")
    mw = units.length(min_wall)
    if mw <= 0:
        _fail("min_wall must be above 0", "e.g. min_wall=0.8mm")
    ov = units.angle(overhang) if isinstance(overhang, str) else float(overhang)
    if not 0 < ov < 90:
        _fail("overhang must be between 0 and 90 degrees", "e.g. overhang=45deg")
    try:
        n = max(50, min(int(samples), 20000))
    except (TypeError, ValueError):
        _fail("samples must be a whole number", "e.g. samples=1500")
    fmts = [x.strip().lower().lstrip(".") for x in str(export or "").split(",") if x.strip()]
    bad = [x for x in fmts if x not in ("stl", "3mf")]
    if bad:
        _fail("cannot export %s" % ", ".join(bad), "export=stl, 3mf or stl,3mf")
    results = [_check_one(o, mw, ov, n) for o in objs]
    files = []
    if fmts:
        openp = [r["part"] for r in results if not r["closed"]]
        if openp:
            _fail("not exported: %s not a closed solid" % ", ".join(openp),
                  "repair first (shape_fix, or fuse overlapping parts), then export")
        d = FreeCAD.ActiveDocument
        for r in results:
            for fm in fmts:
                if path and len(results) == 1 and not os.path.isdir(os.path.expanduser(str(path))):
                    p = os.path.expanduser(str(path))
                    p = re.sub(r"\.(stl|3mf)$", "", p, flags=re.I) + "." + fm
                else:
                    folder = os.path.expanduser(str(path)) if path else (
                        os.path.dirname(d.FileName) if d is not None and d.FileName else
                        os.path.join(os.environ.get("TMPDIR", "/tmp"), "aibridge_out"))
                    p = os.path.join(folder, re.sub(r"[^\w.-]+", "_", r["part"]) + "." + fm)
                os.makedirs(os.path.dirname(os.path.abspath(p)), exist_ok=True)
                r["mesh"].write(p)
                if not os.path.exists(p) or os.path.getsize(p) == 0:
                    _fail("nothing was written to %s" % p, "check the folder is writable")
                files.append(p)
    for r in results:
        r["facets"] = r.pop("mesh").CountFacets
    ok_all = all(r["printable"] for r in results)
    parts = "; ".join("%s: %s, thinnest wall %s, overhang %.1f%% (max %.0f deg)%s" % (
        r["part"], "printable" if r["printable"] else "NOT printable (" + "; ".join(r["issues"]) + ")",
        fl(r["min_wall_found"]) if r.get("min_wall_found") is not None else "-", r.get("overhang_pct", 0),
        r.get("max_overhang_deg", 0), ", needs supports" if r.get("supports_needed") else "") for r in results)
    return {"id": objs[0].Label, "printable": ok_all, "parts": results, "files": files,
            "summary": "%s (min wall %s, overhang limit %g deg)%s" % (
                parts, fl(mw), ov, ("; wrote " + ", ".join(files)) if files else "")}
