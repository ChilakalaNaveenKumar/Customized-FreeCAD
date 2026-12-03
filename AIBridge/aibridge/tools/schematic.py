"""Circuit schematics drawn the way electronics engineers read them: standard symbols (resistor, capacitor, diode,
LED, transistor, MOSFET, crystal, IC with numbered and named pins...), reference designators and values, wires for
two-pin connections, ground/power symbols and net labels for shared nets, a title block. Mirrors the 3D board:
the flight controller preset uses the same references as `component kind=flight_controller`."""
import json
import math

import FreeCAD
from FreeCAD import Vector

from .. import units
from ..registry import ToolFailed, doc as _doc, tool
from . import finish
from .sheetpage import paint, pages_for

G = 2.54          # schematic grid (0.1 inch), mm
TXT = 1.6         # text height, mm
LIFT = Vector(0, 0, 0.1)   # annotations sit a little above the lines
POWER = ("GND", "AGND", "VBAT", "VCC", "5V", "3V3", "3.3V", "12V", "VIN", "VDD")


# ------------------------------------------------------------------ symbol art (local coords, pins at ends)
def _zig(a, b, n=6, amp=1.0):
    d = b - a
    L = d.Length
    u = d * (1.0 / L)
    v = Vector(-u.y, u.x, 0)
    pts = [a]
    for i in range(1, 2 * n):
        pts.append(a + u * (L * i / (2 * n)) + v * (amp if i % 2 else -amp))
    pts.append(b)
    return [pts]


SYMBOLS = {}


def sym(name, pins, art):
    SYMBOLS[name] = (pins, art)


R0, R1 = Vector(-2 * G, 0, 0), Vector(2 * G, 0, 0)
sym("resistor", {"1": R0, "2": R1}, lambda: [[R0, Vector(-1.6 * G, 0, 0)], [Vector(1.6 * G, 0, 0), R1]]
    + _zig(Vector(-1.6 * G, 0, 0), Vector(1.6 * G, 0, 0)))
sym("capacitor", {"1": R0, "2": R1}, lambda: [[R0, Vector(-0.3 * G, 0, 0)], [Vector(0.3 * G, 0, 0), R1],
                                              [Vector(-0.3 * G, -G, 0), Vector(-0.3 * G, G, 0)],
                                              [Vector(0.3 * G, -G, 0), Vector(0.3 * G, G, 0)]])
sym("capacitor_polar", {"+": R0, "-": R1}, lambda: [[R0, Vector(-0.3 * G, 0, 0)], [Vector(0.35 * G, 0, 0), R1],
                                                    [Vector(-0.3 * G, -G, 0), Vector(-0.3 * G, G, 0)],
                                                    [Vector(0.5 * G, -G, 0), Vector(0.3 * G, -0.3 * G, 0),
                                                     Vector(0.3 * G, 0.3 * G, 0), Vector(0.5 * G, G, 0)],
                                                    [Vector(-0.9 * G, 0.55 * G, 0), Vector(-0.6 * G, 0.55 * G, 0)],
                                                    [Vector(-0.75 * G, 0.4 * G, 0), Vector(-0.75 * G, 0.7 * G, 0)]])
sym("inductor", {"1": R0, "2": R1}, lambda: [[R0, Vector(-1.6 * G, 0, 0)], [Vector(1.6 * G, 0, 0), R1]] + [
    [Vector(-1.6 * G + i * 0.8 * G + 0.4 * G * (1 - math.cos(math.pi * k / 6)), 0.4 * G * math.sin(math.pi * k / 6), 0)
     for k in range(7)] for i in range(4)])


def _diode(extra=None):
    def art():
        a = [[R0, Vector(-0.6 * G, 0, 0)], [Vector(0.6 * G, 0, 0), R1],
             [Vector(-0.6 * G, -0.7 * G, 0), Vector(-0.6 * G, 0.7 * G, 0), Vector(0.6 * G, 0, 0),
              Vector(-0.6 * G, -0.7 * G, 0)],
             [Vector(0.6 * G, -0.7 * G, 0), Vector(0.6 * G, 0.7 * G, 0)]]
        return a + (extra() if extra else [])
    return art


sym("diode", {"A": R0, "K": R1}, _diode())
sym("led", {"A": R0, "K": R1}, _diode(lambda: [[Vector(0, 0.9 * G, 0), Vector(0.6 * G, 1.5 * G, 0)],
                                              [Vector(0.6 * G, 1.5 * G, 0), Vector(0.3 * G, 1.45 * G, 0)],
                                              [Vector(0.5 * G, 0.8 * G, 0), Vector(1.1 * G, 1.4 * G, 0)],
                                              [Vector(1.1 * G, 1.4 * G, 0), Vector(0.8 * G, 1.35 * G, 0)]]))
sym("zener", {"A": R0, "K": R1}, _diode(lambda: [[Vector(0.6 * G, 0.7 * G, 0), Vector(0.9 * G, 0.9 * G, 0)],
                                                [Vector(0.6 * G, -0.7 * G, 0), Vector(0.3 * G, -0.9 * G, 0)]]))
sym("crystal", {"1": R0, "2": R1}, lambda: [[R0, Vector(-0.7 * G, 0, 0)], [Vector(0.7 * G, 0, 0), R1],
                                            [Vector(-0.7 * G, -G, 0), Vector(-0.7 * G, G, 0)],
                                            [Vector(0.7 * G, -G, 0), Vector(0.7 * G, G, 0)],
                                            [Vector(-0.4 * G, -0.8 * G, 0), Vector(0.4 * G, -0.8 * G, 0),
                                             Vector(0.4 * G, 0.8 * G, 0), Vector(-0.4 * G, 0.8 * G, 0),
                                             Vector(-0.4 * G, -0.8 * G, 0)]])
sym("fuse", {"1": R0, "2": R1}, lambda: [[R0, R1], [Vector(-1.2 * G, -0.5 * G, 0), Vector(1.2 * G, -0.5 * G, 0),
                                                    Vector(1.2 * G, 0.5 * G, 0), Vector(-1.2 * G, 0.5 * G, 0),
                                                    Vector(-1.2 * G, -0.5 * G, 0)]])
sym("switch", {"1": R0, "2": R1}, lambda: [[R0, Vector(-0.8 * G, 0, 0)], [Vector(0.8 * G, 0, 0), R1],
                                           [Vector(-0.8 * G, 0, 0), Vector(0.8 * G, 0.9 * G, 0)]])
sym("battery", {"+": R0, "-": R1}, lambda: [[R0, Vector(-0.3 * G, 0, 0)], [Vector(0.3 * G, 0, 0), R1],
                                            [Vector(-0.3 * G, -1.2 * G, 0), Vector(-0.3 * G, 1.2 * G, 0)],
                                            [Vector(0.3 * G, -0.6 * G, 0), Vector(0.3 * G, 0.6 * G, 0)]])


def _circle(c, r, n=24):
    return [[c + Vector(r * math.cos(2 * math.pi * i / n), r * math.sin(2 * math.pi * i / n), 0) for i in range(n + 1)]]


sym("motor", {"1": Vector(0, 2 * G, 0), "2": Vector(0, -2 * G, 0)},
    lambda: _circle(Vector(0, 0, 0), 1.2 * G) + [[Vector(0, 2 * G, 0), Vector(0, 1.2 * G, 0)],
                                                 [Vector(0, -1.2 * G, 0), Vector(0, -2 * G, 0)]])
sym("npn", {"B": Vector(-2 * G, 0, 0), "C": Vector(G, 2 * G, 0), "E": Vector(G, -2 * G, 0)},
    lambda: _circle(Vector(0.3 * G, 0, 0), 1.4 * G) + [
        [Vector(-2 * G, 0, 0), Vector(-0.4 * G, 0, 0)], [Vector(-0.4 * G, -0.8 * G, 0), Vector(-0.4 * G, 0.8 * G, 0)],
        [Vector(-0.4 * G, 0.4 * G, 0), Vector(G, 1.2 * G, 0), Vector(G, 2 * G, 0)],
        [Vector(-0.4 * G, -0.4 * G, 0), Vector(G, -1.2 * G, 0), Vector(G, -2 * G, 0)],
        [Vector(0.5 * G, -1.1 * G, 0), Vector(G, -1.2 * G, 0), Vector(0.8 * G, -0.75 * G, 0)]])
sym("mosfet_n", {"G": Vector(-2 * G, -0.6 * G, 0), "D": Vector(G, 2 * G, 0), "S": Vector(G, -2 * G, 0)},
    lambda: [[Vector(-2 * G, -0.6 * G, 0), Vector(-0.6 * G, -0.6 * G, 0), Vector(-0.6 * G, 0.6 * G, 0)],
             [Vector(-0.3 * G, -0.9 * G, 0), Vector(-0.3 * G, -0.5 * G, 0)],
             [Vector(-0.3 * G, -0.2 * G, 0), Vector(-0.3 * G, 0.2 * G, 0)],
             [Vector(-0.3 * G, 0.5 * G, 0), Vector(-0.3 * G, 0.9 * G, 0)],
             [Vector(-0.3 * G, 0.7 * G, 0), Vector(G, 0.7 * G, 0), Vector(G, 2 * G, 0)],
             [Vector(-0.3 * G, -0.7 * G, 0), Vector(G, -0.7 * G, 0), Vector(G, -2 * G, 0)],
             [Vector(-0.3 * G, 0, 0), Vector(G, 0, 0), Vector(G, -0.7 * G, 0)],
             [Vector(0.1 * G, 0.2 * G, 0), Vector(-0.3 * G, 0, 0), Vector(0.1 * G, -0.2 * G, 0)]])


def ic_symbol(pins):
    """pins: list of (number, name, side) side in L/R/T/B; returns pin positions and the box art."""
    sides = {"L": [], "R": [], "T": [], "B": []}
    for p in pins:
        sides[p[2] if len(p) > 2 else "L"].append(p)
    rows = max(len(sides["L"]), len(sides["R"]), 1)
    cols = max(len(sides["T"]), len(sides["B"]), 1)
    w = max(cols + 1, 6) * G * 2
    h = (rows + 1) * G
    pos, art, labels = {}, [], []
    art.append([Vector(-w / 2, -h / 2, 0), Vector(w / 2, -h / 2, 0), Vector(w / 2, h / 2, 0), Vector(-w / 2, h / 2, 0),
                Vector(-w / 2, -h / 2, 0)])
    for side, lst in sides.items():
        for i, (num, nm, *_s) in enumerate(lst):
            if side in "LR":
                y = h / 2 - (i + 1) * G
                x0 = -w / 2 if side == "L" else w / 2
                x1 = x0 - 2 * G if side == "L" else x0 + 2 * G
                a, b = Vector(x0, y, 0), Vector(x1, y, 0)
                labels.append((nm, Vector(x0 + (0.4 * G if side == "L" else -0.4 * G - len(nm) * TXT * 0.62), y - TXT * 0.4, 0)))
                labels.append((str(num), Vector((x0 + x1) / 2 - TXT * 0.3, y + TXT * 0.25, 0)))
            else:
                x = -w / 2 + (i + 1) * 2 * G
                y0 = h / 2 if side == "T" else -h / 2
                y1 = y0 + 2 * G if side == "T" else y0 - 2 * G
                a, b = Vector(x, y0, 0), Vector(x, y1, 0)
                labels.append((nm, Vector(x - len(nm) * TXT * 0.3, y0 - (1.4 * TXT if side == "T" else -0.5 * TXT), 0)))
                labels.append((str(num), Vector(x + 0.3 * G, (y0 + y1) / 2, 0)))
            art.append([a, b])
            pos[str(num)] = b
            pos[nm] = b
    return pos, art, labels, (w, h)


def connector_symbol(n, names=None):
    pins = [(i + 1, (names[i] if names and i < len(names) else str(i + 1)), "R") for i in range(n)]
    return ic_symbol(pins)


# ------------------------------------------------------------------ drawing
class _Sheet:
    def __init__(self, d, grp, origin):
        import Draft
        self.Draft, self.d, self.grp, self.o = Draft, d, grp, origin
        self.n = 0
        self.boxes = []     # [text, x0, y0, x1, y1] of every label, for the rules check

    def poly(self, pts, color=(0.1, 0.1, 0.1), width=1.6, label="sch line"):
        if len(pts) < 2:
            return
        w = self.Draft.make_wire([p + self.o for p in pts], closed=False, face=False)
        paint(w, line=color, width=width)
        w.Label = label
        self.grp.addObject(w)
        self.n += 1

    def text(self, s, p, size=TXT, color=(0.1, 0.1, 0.1), label="sch text "):
        from .plan import _style
        t = self.Draft.make_text([s], p + self.o + LIFT * 2)    # text above the lines in the 3D view
        _style(t, size)
        paint(t, text=color, just="Left")       # positions here are left ends of the text
        t.Label = label + s
        self.grp.addObject(t)
        if label != "sch title ":
            q = p + self.o
            self.boxes.append([s, round(q.x, 3), round(q.y, 3), round(q.x + len(s) * size * 0.6, 3), round(q.y + size, 3)])

    def dot(self, p):
        c = self.Draft.make_circle(0.45, FreeCAD.Placement(p + self.o + LIFT, FreeCAD.Rotation()), face=True)
        paint(c, line=(0.1, 0.35, 0.75), fill=(0.1, 0.35, 0.75))
        c.Label = "sch junction"
        self.grp.addObject(c)


def _rot(v, deg):
    a = math.radians(deg)
    return Vector(v.x * math.cos(a) - v.y * math.sin(a), v.x * math.sin(a) + v.y * math.cos(a), 0)


def _ground(sh, p, s=-1):
    """Ground symbol below the pin (s=-1), or above it (s=1) for a pin on top of its part."""
    sh.poly([p, p + Vector(0, s * G, 0)])
    for i, w in enumerate((1.2, 0.8, 0.4)):
        y = s * (G + i * 0.45)
        sh.poly([p + Vector(-w * G * 0.6, y, 0), p + Vector(w * G * 0.6, y, 0)])


def _power(sh, p, name, s=1):
    """Supply bar and name above the pin (s=1), or below it (s=-1) for a pin under its part."""
    sh.poly([p, p + Vector(0, s * G, 0)])
    sh.poly([p + Vector(-0.8 * G, s * G, 0), p + Vector(0.8 * G, s * G, 0)])
    sh.text(name, p + Vector(-len(name) * TXT * 0.3, s * (G + 0.5) - (TXT if s < 0 else 0), 0), TXT,
            (0.75, 0.15, 0.1))


def _away(q, c):
    """Which way a pin points out of its part: (+-1 horizontally, +-1 vertically, pin is on top/bottom)."""
    vertical = abs(q.x - c.x) < 0.5 * G and abs(q.y - c.y) > 0.5 * G
    return (1 if q.x >= c.x else -1), (1 if q.y >= c.y else -1), vertical


def draw(d, parts, nets, title, origin, name, grp=None):
    grp = grp or finish.group(d, name)
    sh = _Sheet(d, grp, origin)
    pinpos, pinctr = {}, {}
    bb = FreeCAD.BoundBox()
    for i, p in enumerate(parts):
        ref = p["ref"]
        kind = p["type"]
        at = units.point(p["at"]) if p.get("at") else Vector((i % 6) * 30.0, -(i // 6) * 25.0, 0)
        p["at"] = "%g,%g" % (round(at.x, 3), round(at.y, 3))   # stored, so an edit never reshuffles the others
        rot = float(p.get("rotation", 0))
        if kind == "ic":
            pos, art, labels, (w, h) = ic_symbol([tuple(x) for x in p["pins"]])
        elif kind == "connector":
            pos, art, labels, (w, h) = connector_symbol(int(p.get("n", len(p.get("names", [])) or 2)), p.get("names"))
        elif kind in SYMBOLS:
            pos, artf = SYMBOLS[kind]
            art, labels, (w, h) = artf(), [], (4 * G, 2 * G)
        else:
            raise ToolFailed("unknown symbol type %r for %s" % (kind, ref), "types: ic, connector, " + ", ".join(SYMBOLS))
        for pts in art:
            sh.poly([at + _rot(q, rot) for q in pts], (0.55, 0.1, 0.1) if kind in ("ic", "connector") else (0.1, 0.1, 0.1))
        for txt, q in labels:
            sh.text(txt, at + _rot(q, rot) if rot == 0 else at + _rot(q, rot), TXT * 0.8, (0.2, 0.2, 0.45))
        top = at + Vector(-w / 2, h / 2 + 0.8, 0)
        sh.text(ref, top + Vector(0, TXT * 1.3, 0), TXT, (0.1, 0.3, 0.1))
        if p.get("value"):
            sh.text(str(p["value"]), top, TXT * 0.9, (0.25, 0.25, 0.25))
        for k, q in pos.items():
            pinpos["%s.%s" % (ref, k)] = at + _rot(q, rot)
            pinctr["%s.%s" % (ref, k)] = at
        for k, alias in (("+", "1"), ("-", "2")):   # KiCad numbering for polarised parts: pin 1 is +
            if k in pos and alias not in pos:
                pinpos["%s.%s" % (ref, alias)] = pinpos["%s.%s" % (ref, k)]
                pinctr["%s.%s" % (ref, alias)] = at
        for q in pos.values():
            bb.add(at + _rot(q, rot))
        bb.add(top + Vector(0, TXT * 3, 0))
    wires = labels_n = 0
    for net in nets:
        nm, pins = net[0], net[1]
        pts, ctrs = [], []
        for pin in pins:
            if pin not in pinpos:
                ref = pin.split(".")[0]
                have = sorted(k.split(".", 1)[1] for k in pinpos if k.split(".")[0] == ref)
                raise ToolFailed("net %s names unknown pin %s" % (nm, pin),
                                 ("%s has pins: %s" % (ref, ", ".join(have[:40]))) if have else
                                 "no part %s; pins look like R1.1, U1.PA5 or U1.12" % ref)
            pts.append(pinpos[pin])
            ctrs.append(pinctr[pin])
        is_power = nm.upper() in POWER or nm.upper().startswith(("GND", "V"))
        if is_power:
            for q, c in zip(pts, ctrs):
                _sx, sy, vert = _away(q, c)
                if nm.upper().startswith("GND") or nm.upper() == "AGND":
                    _ground(sh, q, sy if vert else -1)
                else:
                    _power(sh, q, nm, sy if vert else 1)
            labels_n += len(pts)
        elif len(pts) == 2:
            a, b = pts
            sh.poly([a, Vector(b.x, a.y, 0), b], (0.1, 0.35, 0.75))
            wires += 1
        else:
            for q, c in zip(pts, ctrs):   # a named net: short stub and its name at every pin, pointing out of the part
                sx, _sy, _v = _away(q, c)
                sh.poly([q, q + Vector(sx * G, 0, 0)], (0.1, 0.35, 0.75))
                w = len(nm) * TXT * 0.85 * 0.6
                sh.text(nm, q + Vector(G * 1.2 if sx > 0 else -G * 1.2 - w, -TXT * 0.4, 0), TXT * 0.85,
                        (0.1, 0.35, 0.75))
            labels_n += len(pts)
    if bb.isValid():
        m = 10.0
        x0, y0, x1, y1 = bb.XMin - m, bb.YMin - m - 12, bb.XMax + m, bb.YMax + m
        sh.poly([Vector(x0, y0, 0), Vector(x1, y0, 0), Vector(x1, y1, 0), Vector(x0, y1, 0), Vector(x0, y0, 0)],
                (0.3, 0.3, 0.3), 2.0, "sch frame")
        sh.poly([Vector(x1 - 90, y0, 0), Vector(x1 - 90, y0 + 12, 0), Vector(x1, y0 + 12, 0)], (0.3, 0.3, 0.3),
                label="sch frame title block")
        # white sheet well below the lines (no z-fighting), the gap growing with the sheet
        drop = max(20.0, max(x1 - x0, y1 - y0) * 0.005)
        paper = sh.Draft.make_rectangle(x1 - x0, y1 - y0, FreeCAD.Placement(Vector(x0, y0, -drop) + sh.o,
                                                                             FreeCAD.Rotation()), face=True)
        paper.Label = "sch paper"
        paint(paper, line=(0.3, 0.3, 0.3), fill=(1.0, 1.0, 1.0))
        vo = getattr(paper, "ViewObject", None)
        if vo is not None and "Lighting" in vo.PropertiesList:
            vo.Lighting = "Two side"
        grp.addObject(paper)
        sh.text(title, Vector(x1 - 88, y0 + 6, 0), TXT * 1.4, label="sch title ")
        sh.text("%d parts, %d nets" % (len(parts), len(nets)), Vector(x1 - 88, y0 + 2, 0), TXT, label="sch title ")
    store(grp, {"parts": parts, "nets": nets, "title": title, "origin": [origin.x, origin.y, origin.z],
                "pins": {k: [round(v.x + origin.x, 3), round(v.y + origin.y, 3)] for k, v in pinpos.items()},
                "texts": sh.boxes})
    return grp, wires, labels_n


# ------------------------------------------------------------------ the circuit, kept on its sheet for later edits
KEY = "AISchematic"


def store(grp, data):
    if KEY not in grp.PropertiesList:
        grp.addProperty("App::PropertyString", KEY, "AI", "parts and nets of this schematic (JSON)")
        grp.setEditorMode(KEY, 2)
    setattr(grp, KEY, json.dumps(data))


def load(grp):
    raw = getattr(grp, KEY, "") if KEY in grp.PropertiesList else ""
    return json.loads(raw) if raw else None


def schematics(d):
    return [o for o in d.Objects if o.TypeId == "App::DocumentObjectGroup" and KEY in o.PropertiesList]


def find(d, ref=None):
    """The schematic group called ref, or the only one in the document."""
    have = schematics(d)
    if ref is None:
        if len(have) == 1:
            return have[0]
        raise ToolFailed("%s schematics in this document" % (len(have) or "no"),
                         ("give ref=<sheet label>: " + ", ".join(o.Label for o in have)) if have else
                         "draw one first with: schematic parts=... nets=... (or preset=flight_controller)")
    for o in have:
        if ref in (o.Label, o.Name):
            return o
    raise ToolFailed("no schematic called %r" % ref, ("schematics: " + ", ".join(o.Label for o in have)) if have
                     else "draw one first with the schematic tool")


def clear(d, grp):
    for o in list(grp.Group):
        if getattr(o, "Group", None):
            clear(d, o)
        if d.getObject(o.Name) is not None:
            d.removeObject(o.Name)


def redraw(d, grp, data):
    """Clear the sheet and draw it again from data, in the same group; its TechDraw page is remade."""
    clear(d, grp)
    o = Vector(*data.get("origin", (0, 0, 0)))
    title = data.get("title") or grp.Label
    _g, wires, labs = draw(d, data["parts"], data["nets"], title, o, grp.Label, grp)
    d.recompute()
    pages = pages_for(d, [(grp, title)], "Circuit schematic", true_scale=False)
    return wires, labs, (pages[0] if pages else None)


# ------------------------------------------------------------------ the drone flight controller, as built in 3D
def fc_preset():
    parts = [
        {"ref": "U1", "type": "ic", "value": "STM32F405RGT6 (LQFP-64)", "at": "0,0", "pins": [
            (1, "VBAT", "L"), (5, "PH0-OSC_IN", "L"), (6, "PH1-OSC_OUT", "L"), (7, "NRST", "L"), (60, "BOOT0", "L"),
            (12, "VSSA", "L"), (13, "VDDA", "L"), (19, "VDD", "L"), (18, "VSS", "L"),
            (20, "PA4-IMU_CS", "R"), (21, "PA5-SPI1_SCK", "R"), (22, "PA6-SPI1_MISO", "R"), (23, "PA7-SPI1_MOSI", "R"),
            (41, "PA8-M1", "R"), (42, "PA9-M2", "R"), (43, "PA10-M3", "R"), (44, "PA11-USB_DM", "R"),
            (45, "PA12-USB_DP", "R"), (58, "PB6-M4", "R"), (59, "PB7-LED", "R"), (29, "PB10-SCL", "R"),
            (30, "PB11-SDA", "R"), (16, "PA2-TX2", "R"), (17, "PA3-RX2", "R"), (62, "PB9-TX1", "R"),
            (61, "PB8-RX1", "R"), (31, "VCAP1", "L"), (47, "VCAP2", "L")]},
        {"ref": "U2", "type": "ic", "value": "ICM-42688-P IMU", "at": "75mm,20mm", "pins": [
            (1, "SDO", "L"), (13, "SCLK", "L"), (14, "SDI", "L"), (12, "CS", "L"), (8, "VDD", "R"), (5, "VDDIO", "R"),
            (6, "GND", "R")]},
        {"ref": "U3", "type": "ic", "value": "DPS310 barometer", "at": "75mm,-25mm", "pins": [
            (3, "SCL", "L"), (4, "SDA", "L"), (6, "VDD", "R"), (1, "GND", "R")]},
        {"ref": "U4", "type": "ic", "value": "3.3 V LDO (SOT-23-5)", "at": "-80mm,45mm", "pins": [
            (1, "VIN", "L"), (3, "EN", "L"), (2, "GND", "L"), (5, "VOUT", "R"), (4, "NC", "R")]},
        {"ref": "Y1", "type": "crystal", "value": "8 MHz", "at": "-70mm,10mm", "rotation": 90},
        {"ref": "C1", "type": "capacitor", "value": "100nF", "at": "-45mm,-30mm", "rotation": 90},
        {"ref": "C2", "type": "capacitor", "value": "100nF", "at": "-35mm,-30mm", "rotation": 90},
        {"ref": "C3", "type": "capacitor", "value": "1uF", "at": "-25mm,-30mm", "rotation": 90},
        {"ref": "C4", "type": "capacitor", "value": "2.2uF (VCAP1)", "at": "-15mm,-30mm", "rotation": 90},
        {"ref": "C5", "type": "capacitor", "value": "2.2uF (VCAP2)", "at": "-5mm,-30mm", "rotation": 90},
        {"ref": "R5", "type": "resistor", "value": "10k BOOT0", "at": "-60mm,-20mm", "rotation": 90},
        {"ref": "C7", "type": "capacitor", "value": "20pF", "at": "-82mm,0mm", "rotation": 90},
        {"ref": "C8", "type": "capacitor", "value": "20pF", "at": "-82mm,20mm", "rotation": 90},
        {"ref": "C9", "type": "capacitor", "value": "10uF", "at": "-110mm,35mm", "rotation": 90},
        {"ref": "C10", "type": "capacitor", "value": "10uF", "at": "-45mm,35mm", "rotation": 90},
        {"ref": "R1", "type": "resistor", "value": "10k", "at": "-70mm,-20mm", "rotation": 90},
        {"ref": "R2", "type": "resistor", "value": "4.7k", "at": "55mm,-10mm", "rotation": 90},
        {"ref": "R3", "type": "resistor", "value": "4.7k", "at": "62mm,-10mm", "rotation": 90},
        {"ref": "R4", "type": "resistor", "value": "1k", "at": "60mm,-60mm"},
        {"ref": "D1", "type": "led", "value": "blue status", "at": "80mm,-60mm"},
        {"ref": "J1", "type": "connector", "value": "USB-C", "at": "-30mm,-75mm",
         "names": ["VBUS", "D-", "D+", "GND"]},
        {"ref": "J2", "type": "connector", "value": "ESC JST-SH 8", "at": "-90mm,-75mm",
         "names": ["VBAT", "GND", "CUR", "M1", "M2", "M3", "M4", "TLM"]},
        {"ref": "J3", "type": "connector", "value": "RX pads", "at": "120mm,-75mm", "names": ["5V", "GND", "RX1", "TX1"]},
    ]
    nets = [["GND", ["U1.VSS", "U1.VSSA", "U2.GND", "U3.GND", "U4.GND", "C1.2", "C2.2", "C3.2", "C7.2", "C8.2",
                     "C9.2", "C10.2", "C4.2", "C5.2", "R5.1", "D1.K", "J1.GND", "J2.GND", "J3.GND"]],
            ["3V3", ["U4.VOUT", "U1.VDD", "U1.VDDA", "U1.VBAT", "U2.VDD", "U2.VDDIO", "U3.VDD", "C1.1", "C2.1", "C3.1",
                     "C10.1", "R1.1", "R2.1", "R3.1"]],
            ["VBAT", ["J2.VBAT", "U4.VIN", "U4.EN", "C9.1"]],
            ["OSC_IN", ["U1.PH0-OSC_IN", "Y1.1", "C7.1"]], ["OSC_OUT", ["U1.PH1-OSC_OUT", "Y1.2", "C8.1"]],
            ["NRST", ["U1.NRST", "R1.2"]], ["BOOT0", ["U1.BOOT0", "R5.2"]],
            ["VCAP1", ["U1.VCAP1", "C4.1"]], ["VCAP2", ["U1.VCAP2", "C5.1"]],
            ["SPI1_SCK", ["U1.PA5-SPI1_SCK", "U2.SCLK"]], ["SPI1_MISO", ["U1.PA6-SPI1_MISO", "U2.SDO"]],
            ["SPI1_MOSI", ["U1.PA7-SPI1_MOSI", "U2.SDI"]], ["IMU_CS", ["U1.PA4-IMU_CS", "U2.CS"]],
            ["I2C_SCL", ["U1.PB10-SCL", "U3.SCL", "R2.2"]], ["I2C_SDA", ["U1.PB11-SDA", "U3.SDA", "R3.2"]],
            ["M1", ["U1.PA8-M1", "J2.M1"]], ["M2", ["U1.PA9-M2", "J2.M2"]], ["M3", ["U1.PA10-M3", "J2.M3"]],
            ["M4", ["U1.PB6-M4", "J2.M4"]], ["USB_DM", ["U1.PA11-USB_DM", "J1.D-"]],
            ["USB_DP", ["U1.PA12-USB_DP", "J1.D+"]], ["LED", ["U1.PB7-LED", "R4.1"]], ["LED_A", ["R4.2", "D1.A"]],
            ["UART1_RX", ["U1.PB8-RX1", "J3.TX1"]], ["UART1_TX", ["U1.PB9-TX1", "J3.RX1"]],
            ["5V", ["J3.5V", "J1.VBUS"]]]
    return parts, nets


@tool("schematic", "Circuit schematic with standard symbols, reference designators, values, wires, ground/power "
      "symbols and net labels. parts='[{\"ref\":\"R1\",\"type\":\"resistor\",\"value\":\"10k\",\"at\":\"x,y\","
      "\"rotation\":90}, {\"ref\":\"U1\",\"type\":\"ic\",\"pins\":[[1,\"VCC\",\"L\"],...]}]', nets='[[\"GND\","
      "[\"R1.2\",\"U1.GND\"]],...]'; preset=flight_controller draws the drone board's full circuit")
def schematic(parts=None, nets=None, preset=None, title=None, origin=None, name=None):
    d = _doc()
    if preset:
        if str(preset).lower() not in ("flight_controller", "fc"):
            raise ToolFailed("unknown preset %r" % preset, "presets: flight_controller")
        ps, ns = fc_preset()
        title = title or "Flight controller F405 - schematic"
    else:
        if not parts:
            raise ToolFailed("give parts=[...] and nets=[...], or preset=flight_controller")
        ps = json.loads(parts) if isinstance(parts, str) else parts
        ns = json.loads(nets) if isinstance(nets, str) and nets else (nets or [])
    o = units.point(origin) if origin else Vector(0, 0, 0)
    old = [g for g in schematics(d) if g.Label == (name or (title or "Schematic"))]
    if old:     # the same sheet drawn again replaces it instead of drawing on top
        clear(d, old[0])
    grp, wires, labs = draw(d, ps, ns, title or "Schematic", o, name or (title or "Schematic"), old[0] if old else None)
    d.recompute()
    pages = pages_for(d, [(grp, title or "Schematic")], "Circuit schematic", true_scale=False)
    return {"id": grp.Label, "summary": "Schematic '%s': %d parts, %d nets (%d drawn wires, %d ground/power/net "
                                        "labels)%s" % (title or "Schematic", len(ps), len(ns), wires, labs,
                                                       "; TechDraw page: " + pages[0] if pages else ""),
            "page": pages[0] if pages else None,
            "symbols": sorted(list(SYMBOLS) + ["ic", "connector"])}
