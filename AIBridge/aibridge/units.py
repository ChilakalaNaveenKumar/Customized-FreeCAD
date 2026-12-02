"""The single place where lengths/angles/areas are parsed and formatted. Internally: mm, degrees."""
import re
import FreeCAD

_FT_IN = re.compile(r"""^\s*(-?\d+(?:\.\d+)?)\s*'\s*(?:(\d+(?:\.\d+)?)\s*(?:"|''))?\s*$""")


class UnitError(ValueError):
    pass


def length(v, default_unit="mm"):
    """'1.2m', '900 mm', "4'6\\"", '3ft', 1200 -> float mm. Bare numbers use default_unit."""
    if isinstance(v, (int, float)):
        return float(FreeCAD.Units.Quantity(float(v), FreeCAD.Units.Unit(default_unit) if default_unit != "mm" else FreeCAD.Units.Length).getValueAs("mm")) if default_unit != "mm" else float(v)
    s = str(v).strip().replace(",", ".")
    m = _FT_IN.match(s)
    if m:
        return float(m.group(1)) * 304.8 + float(m.group(2) or 0) * 25.4
    if re.fullmatch(r"-?\d+(\.\d+)?", s):
        return length(float(s), default_unit)
    try:
        q = FreeCAD.Units.Quantity(s)
    except Exception as e:
        raise UnitError("cannot read length %r (%s)" % (v, e))
    if q.Unit != FreeCAD.Units.Length:
        raise UnitError("%r is not a length" % v)
    return float(q.getValueAs("mm"))


def angle(v):
    """'30deg', '30°', '0.5rad', 30 -> float degrees."""
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).strip().replace("°", "deg")
    if re.fullmatch(r"-?\d+(\.\d+)?", s):
        return float(s)
    try:
        q = FreeCAD.Units.Quantity(s)
        return float(q.getValueAs("deg"))
    except Exception as e:
        raise UnitError("cannot read angle %r (%s)" % (v, e))


def point(v, default_unit="mm"):
    """'1m,2m' / [1000,2000] / '1000,2000,0' -> FreeCAD.Vector in mm."""
    if isinstance(v, FreeCAD.Vector):
        return v
    parts = v if isinstance(v, (list, tuple)) else str(v).split(",")
    nums = [length(p, default_unit) for p in parts]
    while len(nums) < 3:
        nums.append(0.0)
    return FreeCAD.Vector(*nums[:3])


def fmt_len(mm):
    """mm -> short human string with unit: 8000 -> '8.00 m', 200 -> '200 mm'."""
    return "%.2f m" % (mm / 1000.0) if abs(mm) >= 1000 else "%g mm" % round(mm, 1)


def fmt_area(mm2):
    return "%.2f m2" % (mm2 / 1e6)


def fmt_angle(deg):
    return "%g deg" % round(deg, 2)
