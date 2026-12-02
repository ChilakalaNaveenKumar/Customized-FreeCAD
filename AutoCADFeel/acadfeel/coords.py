"""Type AutoCAD-style coordinates (x,y  @dx,dy  length) into an active Draft command.
Each value may carry units: 12'6", 3.5m, 900mm, 10ft, 2.5 (bare = mm)."""
import re

import FreeCAD
import FreeCADGui as Gui

_FT_IN = re.compile(r"""^\s*(-?\d+(?:\.\d+)?)\s*'\s*(?:(\d+(?:\.\d+)?)\s*(?:"|''))?\s*$""")
_IN = re.compile(r"""^\s*(-?\d+(?:\.\d+)?)\s*(?:"|'')\s*$""")
_BARE = re.compile(r"^\s*-?\d+(?:\.\d+)?\s*$")


def _len(s):
    """One value -> mm, or None when it isn't a length."""
    s = s.strip().replace(",", ".")
    if not s:
        return None
    if _BARE.match(s):
        return float(s)
    m = _FT_IN.match(s)
    if m:
        v = abs(float(m.group(1))) * 304.8 + float(m.group(2) or 0) * 25.4
        return -v if s.lstrip().startswith("-") else v
    m = _IN.match(s)
    if m:
        return float(m.group(1)) * 25.4
    try:
        q = FreeCAD.Units.Quantity(s)
    except Exception:
        return None
    return float(q.getValueAs("mm")) if q.Unit == FreeCAD.Units.Length else None


def _split(text):
    """'@1m,2m' / '0,6\\'5"' -> (relative, [values]); commas separate coordinates."""
    t = text.strip()
    rel = t.startswith("@")
    parts = [p for p in re.split(r"\s*[,;]\s*", t[1:] if rel else t)]
    return rel, parts


def parse(text):
    """(relative, [mm values]) or None."""
    rel, parts = _split(text)
    if not 1 <= len(parts) <= 3:
        return None
    vals = [_len(p) for p in parts]
    if any(v is None for v in vals):
        return None
    return rel, vals


def _toolbar():
    tb = getattr(Gui, "draftToolBar", None)
    if tb is not None and (getattr(tb, "sourceCmd", None) or getattr(tb, "pointcallback", None)):
        return tb
    return None


def looks_numeric(text):
    return parse(text) is not None


def send(text):
    """Return a message when the text was consumed, else None."""
    tb = _toolbar()
    p = parse(text) if tb is not None else None
    if p is None:
        return None
    rel, vals = p
    if len(vals) >= 2 and tb.labelx.isVisible():
        x, y = vals[0], vals[1]
        z = vals[2] if len(vals) > 2 else 0.0
        tb.isRelative.setChecked(bool(rel))
        tb.xValue.setText("%g mm" % x)
        tb.yValue.setText("%g mm" % y)
        tb.zValue.setText("%g mm" % z)
        # Draft only reads its fields while they have focus; the command line keeps focus, so set values directly
        tb.x, tb.y, tb.z = x, y, z
        tb.validatePoint()
        return "point %s%.0f,%.0f mm" % ("@" if rel else "", x, y)
    if len(vals) == 1:
        v = vals[0]
        if tb.labelRadius.isVisible():
            tb.radiusValue.setText("%g mm" % v)
            tb.radius = v
            tb.validatePoint()
            return "radius %.0f mm" % v
        if tb.lengthValue.isVisible():
            tb.lengthValue.setText("%g mm" % v)
            tb.lengthValue.returnPressed.emit()
            return "length %.0f mm" % v
    return None
