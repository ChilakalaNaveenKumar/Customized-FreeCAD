"""The single place where lengths/angles/areas are parsed and formatted. Internally: mm, degrees."""
import math
import re
import FreeCAD

# user text never reaches FreeCAD.Units.Quantity: it segfaults on spellings like "3 metres"
_MM = {"mm": 1.0, "millimetre": 1.0, "millimetres": 1.0, "millimeter": 1.0, "millimeters": 1.0,
       "cm": 10.0, "centimetre": 10.0, "centimetres": 10.0, "centimeter": 10.0, "centimeters": 10.0,
       "m": 1000.0, "metre": 1000.0, "metres": 1000.0, "meter": 1000.0, "meters": 1000.0,
       "km": 1e6, "in": 25.4, "inch": 25.4, "inches": 25.4, '"': 25.4, "''": 25.4,
       "ft": 304.8, "feet": 304.8, "foot": 304.8, "'": 304.8, "yd": 914.4, "yard": 914.4, "yards": 914.4}
_IMPERIAL_UNITS = {"in", "inch", "inches", '"', "''", "ft", "feet", "foot", "'", "yd", "yard", "yards"}
_NUM = r"(?:(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?)"
_MIXED = r"(?:%s(?:\s+\d+/\d+)?|\d+/\d+)" % _NUM
_FT_IN = re.compile(r"""^(?P<ft>%s)\s*(?:'|ft|feet|foot)(?:\s*-?\s*(?P<inch>%s)\s*(?:"|''|in|inch|inches)?)?$""" % (_MIXED, _MIXED))
_ONE = re.compile(r"""^(?P<n>%s)\s*(?P<u>[a-z]+|"|''|')?$""" % _MIXED)
_LEN_HINT = "give units, e.g. '1.2m', '900mm', \"4'6\\\"\", '12 ft' (known: mm, cm, m, metre(s), in, ft, yd)"
_IMP = [False]  # True while the current tool call shows lengths in feet-inches


class UnitError(ValueError):
    def __init__(self, msg, hint=None):
        super().__init__(msg)
        self.hint = hint


def _mixed(s):
    """'6', '6.5', '1/2', '6 1/2' -> float."""
    whole, _, frac = s.strip().partition(" ")
    if "/" in whole:
        whole, frac = "0", whole
    v = float(whole)
    if frac.strip():
        a, b = frac.strip().split("/")
        if float(b) == 0:
            raise UnitError("fraction %r divides by zero" % s)
        v += float(a) / float(b)
    return v


def _finite(x, v, what):
    if math.isnan(x) or math.isinf(x):
        raise UnitError("%s must be finite, got %r" % (what, v))
    return x


def _norm(v):
    s = str(v).strip().lower()
    for a, b in (("′", "'"), ("’", "'"), ("″", '"'), ("”", '"'), ("“", '"'), ("°", "deg")):
        s = s.replace(a, b)
    s = re.sub(r"(?<![\d.,])[1-9]\d{0,2}(?:,\d{3})+(?![\d,])", lambda m: m.group(0).replace(",", ""), s)  # 1,200 -> 1200
    return re.sub(r"(?<=\d),(?=\d)", ".", s)  # decimal comma: 2,5 -> 2.5


def length(v, default_unit="mm"):
    """'1.2m', '900 mm', "4'6\\"", "12'-6 1/2\\"", '3 metres', 1200 -> float mm. Bare numbers use default_unit."""
    if isinstance(v, bool) or not isinstance(v, (int, float, str)):
        raise UnitError("%r is not a length" % (v,), _LEN_HINT)
    if isinstance(v, (int, float)):
        return _finite(float(v), v, "a length") * _MM[default_unit]
    s = _norm(v)
    sign = -1.0 if s.startswith("-") else 1.0
    s = s.lstrip("+-").strip()
    m = _FT_IN.match(s)
    if m:
        return sign * (_mixed(m.group("ft")) * 304.8 + (_mixed(m.group("inch")) if m.group("inch") else 0.0) * 25.4)
    m = _ONE.match(s)
    if not m:
        raise UnitError("cannot read length %r" % v, _LEN_HINT)
    u = m.group("u") or default_unit
    if u not in _MM:
        raise UnitError("unknown length unit %r in %r" % (u, v), _LEN_HINT)
    return sign * _mixed(m.group("n")) * _MM[u]


_ANG = re.compile(r"^(?P<n>%s)\s*(?P<u>deg|degs|degree|degrees|rad|rads|radian|radians)?$" % _NUM)
_RATIO = re.compile(r"^(?P<a>%s)\s*[/:]\s*(?P<b>%s)$" % (_NUM, _NUM))


def angle(v, ratio=False):
    """'30deg', '30°', '0.5rad', 30 -> float degrees; ratio=True also takes rise/run like '6/12' or '6:12'."""
    hint = "e.g. '30deg', '0.5rad'" + (", or rise/run like '6/12'" if ratio else "")
    if isinstance(v, bool) or not isinstance(v, (int, float, str)):
        raise UnitError("%r is not an angle" % (v,), hint)
    if isinstance(v, (int, float)):
        return _finite(float(v), v, "an angle")
    s = _norm(v)
    sign = -1.0 if s.startswith("-") else 1.0
    s = s.lstrip("+-").strip()
    m = _RATIO.match(s)
    if m and ratio:
        if float(m.group("b")) == 0:
            raise UnitError("run of %r is zero" % v, hint)
        return sign * math.degrees(math.atan(float(m.group("a")) / float(m.group("b"))))
    m = _ANG.match(s)
    if not m:
        raise UnitError("cannot read angle %r" % v, hint)
    x = float(m.group("n"))
    return sign * (math.degrees(x) if (m.group("u") or "deg").startswith("rad") else x)


def boolean(v, name="value"):
    """True/False, 1/0, 'true'/'false', 'yes'/'no', 'on'/'off' -> bool."""
    if isinstance(v, bool):
        return v
    s = str(v).strip().lower()
    if s in ("1", "true", "yes", "on", "y"):
        return True
    if s in ("0", "false", "no", "off", "n", "none", ""):
        return False
    raise UnitError("%s must be true or false, got %r" % (name, v), "use true or false")


def point(v, default_unit="mm"):
    """'1m,2m' / [1000,2000] / '1000,2000,0' -> FreeCAD.Vector in mm. Needs 2 or 3 coordinates."""
    if isinstance(v, FreeCAD.Vector):
        return v
    parts = list(v) if isinstance(v, (list, tuple)) else str(v).split(",")
    if len(parts) not in (2, 3) or any(isinstance(p, str) and not p.strip() for p in parts):
        raise UnitError("a point needs x,y or x,y,z, got %r" % (v,), "e.g. '1m,2m' or '0,0,3m' (commas between coordinates)")
    nums = [length(p, default_unit) for p in parts]
    while len(nums) < 3:
        nums.append(0.0)
    return FreeCAD.Vector(*nums[:3])


def doc_imperial(d):
    us = getattr(d, "UnitSystem", "") if d is not None else ""
    return isinstance(us, str) and us.startswith(("US customary", "Imperial", "Building US"))


_IMP_TOK = re.compile(r"""\d\s*(?:'|"|\u2032|\u2033|(?:ft|feet|foot|in|inch|inches|yd|yards?)\b)""", re.I)
_MET_TOK = re.compile(r"\d\s*(?:mm|cm|m|km|metres?|meters?|millimet(?:re|er)s?|centimet(?:re|er)s?)\b", re.I)


def _texts(v):
    if isinstance(v, str):
        st = v.strip()
        if st[:1] in "[{":   # a JSON argument: its quote marks are not inch marks (XT60" is not 60 inches)
            try:
                import json
                yield from _texts(json.loads(st))
                return
            except ValueError:
                pass
        yield v
    elif isinstance(v, (list, tuple)):
        for x in v:
            yield from _texts(x)
    elif isinstance(v, dict):
        for x in v.values():
            yield from _texts(x)


_LAST = {}  # document name -> True when the user last gave lengths in feet/inches


def scope(d, args=None):
    """Set a tool call's output style: feet-inches when the doc schema is imperial or the user's args
    use only imperial units (defaults don't count). Returns the previous style for restore()."""
    old = _IMP[0]
    t = list(_texts(args or {}))
    imp, met = any(_IMP_TOK.search(x) for x in t), any(_MET_TOK.search(x) for x in t)
    key = getattr(d, "Name", None)
    if imp != met:
        _LAST[key] = imp  # the user's last explicit choice; answers without lengths follow it
    _IMP[0] = doc_imperial(d) or (imp and not met) or (not imp and not met and _LAST.get(key, False))
    return old


def default(metric, imperial):
    """Default size in the style of this call: a feet-inch job gets 6" walls, not 7 7/8" (200 mm)."""
    return imperial if _IMP[0] else metric


def restore(old):
    _IMP[0] = old


def fmt_ftin(mm):
    """mm -> feet-inches to 1/16 in: 3810 -> 12'-6", 88.9 -> 3 1/2"."""
    n = int(round(abs(mm) / 25.4 * 16))
    ft, r = divmod(n, 192)
    inch, frac = divmod(r, 16)
    fs = ""
    if frac:
        g = math.gcd(frac, 16)
        fs = "%d/%d" % (frac // g, 16 // g)
    ins = ("%d %s" % (inch, fs) if inch and fs else fs or "%d" % inch) + '"'
    return ("-" if mm < 0 and n else "") + ("%d'-%s" % (ft, ins) if ft else ins)


def fmt_len(mm):
    """mm -> short human string with unit: 8000 -> '8.00 m', 200 -> '200 mm' (feet-inches in imperial calls)."""
    if _IMP[0]:
        return fmt_ftin(mm)
    r = round(mm, 1) + 0.0
    return "%.2f m" % (mm / 1000.0) if abs(r) >= 1000 else "%g mm" % r


def fmt_area(mm2):
    return "%.1f ft2" % (mm2 / 92903.04) if _IMP[0] else "%.2f m2" % (mm2 / 1e6)


def fmt_volume(mm3):
    return "%.2f ft3" % (mm3 / 28316846.592) if _IMP[0] else "%.3f m3" % (mm3 / 1e9)


def fmt_angle(deg):
    return "%g deg" % round(deg, 2)
