"""Type AutoCAD-style coordinates (x,y  @dx,dy  length) into an active Draft command."""
import re
import FreeCADGui as Gui

_NUM = r"-?\d+(?:\.\d+)?"
_COORD = re.compile(r"^(@?)\s*(%s)\s*[,;]\s*(%s)(?:\s*[,;]\s*(%s))?$" % (_NUM, _NUM, _NUM))
_SINGLE = re.compile(r"^(%s)$" % _NUM)


def _toolbar():
    tb = getattr(Gui, "draftToolBar", None)
    if tb is not None and (getattr(tb, "sourceCmd", None) or getattr(tb, "pointcallback", None)):
        return tb
    return None


def looks_numeric(text):
    return bool(_COORD.match(text.strip()) or _SINGLE.match(text.strip()))


def send(text):
    """Return a message when the text was consumed, else None."""
    tb = _toolbar()
    if tb is None or not looks_numeric(text):
        return None
    t = text.strip()
    m = _COORD.match(t)
    if m and tb.labelx.isVisible():
        rel, x, y, z = m.group(1), m.group(2), m.group(3), m.group(4) or "0"
        tb.isRelative.setChecked(bool(rel))
        tb.xValue.setText(x)
        tb.yValue.setText(y)
        tb.zValue.setText(z)
        # Draft only reads its fields while they have focus; the command line keeps focus, so set values directly
        tb.x, tb.y, tb.z = float(x), float(y), float(z)
        tb.validatePoint()
        return "point %s%s,%s" % (rel, x, y)
    if _SINGLE.match(t):
        if tb.labelRadius.isVisible():
            tb.radiusValue.setText(t)
            tb.radius = float(t)
            tb.validatePoint()
            return "radius %s" % t
        if tb.lengthValue.isVisible():
            tb.lengthValue.setText(t)
            tb.lengthValue.returnPressed.emit()
            return "length %s" % t
    return None
