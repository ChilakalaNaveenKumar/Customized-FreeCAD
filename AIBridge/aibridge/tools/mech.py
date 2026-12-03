"""Mechanical and electronic components, built the way they are made: a quadcopter frame, brushless motor (stator
teeth, windings, magnets, bearings), propeller (twisted blades), flight controller and speed controller boards
(copper traces, pads, vias, every chip pin; the main chip shows its die, bond wires and lead frame inside a see-through
body), battery cells, connectors, wires and every screw (real head, hex socket and thread grooves)."""
import json
import math

import FreeCAD
import Part
from FreeCAD import Vector

from .. import units
from ..registry import ToolFailed, doc as _doc, obj as _obj, tool
from . import finish
from .sheetpage import paint, pages_for
from .interior import _Kit, make_assembly, world, _dims

fl = units.fmt_len

COL = {
    "carbon": ("#2a2b2e", "carbon fibre"), "alu": ("#b33a35", "aluminium 6061, red anodised"),
    "alu_plain": ("#c9ccd0", "aluminium"), "steel": ("#3a3b3e", "alloy steel, black oxide"),
    "stainless": ("#c8cbcd", "stainless steel"), "copper": ("#c27a3c", "copper"), "gold": ("#d9b44a", "gold plating"),
    "fr4": ("#1f6b3a", "FR4 + green solder mask"), "fr4_black": ("#1d2421", "FR4 + black solder mask"),
    "silicon": ("#545a78", "silicon die"), "mold": ("#262628", "epoxy mould compound (see-through here)"),
    "tin": ("#d4d6d8", "tin / solder"), "ceramic": ("#b89a74", "ceramic (MLCC)"), "resistor": ("#222222", "thick film"),
    "plastic": ("#e9e3d2", "nylon / PA66"), "plastic_black": ("#1e1e1e", "black plastic"), "rubber": ("#1b1b1b",
                                                                                                    "silicone rubber"),
    "magnet": ("#8d9096", "N52 neodymium"), "iron": ("#5d6168", "silicon steel laminations"),
    "enamel": ("#b86b2e", "enamelled copper wire"), "prop": ("#2f6fd0", "glass-fibre nylon"),
    "lipo": ("#2f4f8f", "PVC shrink wrap"), "cell": ("#b9bcc2", "pouch cell (Al laminate)"),
    "xt60": ("#e6c21a", "XT60 nylon, yellow"), "wire_red": ("#c0302c", "silicone wire, red"),
    "wire_black": ("#202020", "silicone wire, black"), "wire_yellow": ("#d8b222", "silicone wire, yellow"),
    "wire_white": ("#e8e8e8", "silicone wire, white"), "wire_blue": ("#2f5fc0", "silicone wire, blue"),
    "led_green": ("#3be06a", "LED"), "led_blue": ("#3b8be0", "LED"), "glass": ("#a8c8d8", "glass"),
    "foam": ("#ece6d6", "foam pad"), "strap": ("#202020", "rubberised nylon strap"),
}


def _mat():
    return {k: (finish.rgb(c), n) for k, (c, n) in COL.items()}


# ------------------------------------------------------------------ shape helpers
def hexagon(af, h, z0=0.0, x=0.0, y=0.0):
    r = af / math.sqrt(3)
    pts = [Vector(x + r * math.cos(math.radians(60 * i)), y + r * math.sin(math.radians(60 * i)), z0) for i in range(6)]
    return Part.Face(Part.makePolygon(pts + [pts[0]])).extrude(Vector(0, 0, h))


def tube(r_out, r_in, h, z0=0.0, x=0.0, y=0.0):
    return Part.makeCylinder(r_out, h, Vector(x, y, z0)).cut(Part.makeCylinder(r_in, h, Vector(x, y, z0)))


def seg_box(a, b, w, t, z):
    """A flat strip (trace, wire run) from a to b, width w, thickness t, bottom at z."""
    v = b - a
    L = math.hypot(v.x, v.y)
    if L < 1e-6:
        return None
    bx = Part.makeBox(L + w, w, t, Vector(-w / 2, -w / 2, 0))
    bx.rotate(Vector(0, 0, 0), Vector(0, 0, 1), math.degrees(math.atan2(v.y, v.x)))
    bx.translate(Vector(a.x, a.y, z))
    return bx


def rod(a, b, r):
    v = b - a
    if v.Length < 1e-6:
        return None
    return Part.makeCylinder(r, v.Length, a, v)


def place(shape, at, direction):
    """Shape built along -z from the origin, moved so it starts at `at` and runs along `direction`."""
    s = shape.copy()
    dv = Vector(direction)
    dv.normalize()
    rot = FreeCAD.Rotation(Vector(0, 0, -1), dv)
    s.Placement = FreeCAD.Placement(at, rot).multiply(s.Placement)
    return s


THREAD = {2.0: (0.4, 3.8, 2.0, 1.5), 2.5: (0.45, 4.5, 2.5, 2.0), 3.0: (0.5, 5.5, 3.0, 2.5), 4.0: (0.7, 7.0, 4.0, 3.0),
          5.0: (0.8, 8.5, 5.0, 4.0)}   # d -> (pitch, socket head dia, head height, hex key)
_SCREWS = {}


def screw_shape(d=3.0, length=8.0, head="socket"):
    """ISO screw along -z from its head's underside at z=0: head, hex socket, thread grooves at the real pitch."""
    key = (d, length, head)
    if key in _SCREWS:
        return _SCREWS[key].copy()
    pitch, dk, k, s_af = THREAD.get(d, (0.5, 1.8 * d, d, 0.8 * d))
    if head == "button":
        dk, k = dk * 1.04, 0.55 * d
        hd = Part.makeCylinder(dk / 2, k * 0.6, Vector(0, 0, 0)).fuse(
            Part.makeCone(dk / 2, dk / 3, k * 0.4, Vector(0, 0, k * 0.6)))
    elif head == "flat":
        dk, k = 2.0 * d, 0.6 * d
        hd = Part.makeCone(d / 2, dk / 2, k, Vector(0, 0, -k))
    else:
        hd = Part.makeCylinder(dk / 2, k, Vector(0, 0, 0))
    top = hd.BoundBox.ZMax
    hd = hd.cut(hexagon(s_af, k * 0.6 + 0.01, top - k * 0.6, 0, 0))
    z0 = -k if head == "flat" else 0.0
    shank = Part.makeCylinder(d / 2, length - (k if head == "flat" else 0), Vector(0, 0, z0 - (length - (k if head == "flat" else 0))))
    grooves = []
    n = int((length - 0.6) / pitch)
    for i in range(n):
        z = z0 - 0.6 - i * pitch - pitch / 2
        grooves.append(tube(d / 2 + 0.05, d / 2 - 0.54 * pitch, pitch * 0.45, z))
    if grooves:
        shank = shank.cut(Part.makeCompound(grooves))
    shape = hd.fuse(shank)
    _SCREWS[key] = shape
    return shape.copy()


def nut_shape(d=3.0, nyloc=True):
    af = {2.0: 4.0, 2.5: 5.0, 3.0: 5.5, 4.0: 7.0, 5.0: 8.0}.get(d, 1.8 * d)
    m = 0.8 * d + (1.2 if nyloc else 0)
    n = hexagon(af, m, 0).cut(Part.makeCylinder(d / 2, m, Vector(0, 0, 0)))
    return n


def _screw(k, at, direction, d=3.0, length=8.0, head="socket", name=None):
    k.add(name or "Screw M%gx%g %s" % (d, length, head), place(screw_shape(d, length, head), at, direction), "steel",
          hw=True, spec="ISO %s M%gx%g, pitch %g mm" % ({"socket": "4762 socket cap", "button": "7380 button head",
                                                         "flat": "10642 countersunk"}.get(head, head), d, length,
                                                        THREAD.get(d, (0.5,))[0]))


# ------------------------------------------------------------------ components
def frame(k, o):
    """5-inch true-X frame: bottom plate, 4 arms, top plate, body standoffs, every screw and nut."""
    arm_len = o.get("arm", 110.0)
    t_bot, t_arm, t_top, h_body = 3.0, 6.0, 2.0, 30.0
    bot = Part.makeBox(70, 70, t_bot, Vector(-35, -35, 0))
    try:
        bot = bot.makeFillet(10, [e for e in bot.Edges if abs(e.tangentAt(e.FirstParameter).z) > 0.9])
    except Exception:
        pass
    holes = [Part.makeCylinder(1.6, 20, Vector(sx * 15.25, sy * 15.25, -5)) for sx in (-1, 1) for sy in (-1, 1)]
    holes += [Part.makeCylinder(1.6, 20, Vector(x, y, -5)) for x, y in ((30, 0), (-30, 0), (0, 30), (0, -30))]
    bot = bot.cut(Part.makeCompound(holes))
    k.add("Bottom plate 3 mm", bot, "carbon")
    for i, ang in enumerate((45, 135, 225, 315)):
        a = math.radians(ang)
        u = Vector(math.cos(a), math.sin(a), 0)
        L = arm_len + 14
        arm = Part.makeBox(L + 10, 13, t_arm, Vector(-10, -6.5, t_bot))
        arm = arm.fuse(Part.makeCylinder(14, t_arm, Vector(arm_len, 0, t_bot)))
        cut = [Part.makeCylinder(4.5, 20, Vector(arm_len, 0, 0))]                     # shaft/c-clip clearance
        for j in range(4):                                                           # 16x16 motor pattern
            b = math.radians(45 + 90 * j)
            cut.append(Part.makeCylinder(1.6, 20, Vector(arm_len + 8 * math.sqrt(2) * math.cos(b),
                                                         8 * math.sqrt(2) * math.sin(b), 0)))
        cut += [Part.makeCylinder(1.6, 20, Vector(x, 0, 0)) for x in (21.6, 34.0)]  # stack hole + clamp hole
        arm = arm.cut(Part.makeCompound(cut))
        arm.rotate(Vector(0, 0, 0), Vector(0, 0, 1), ang)
        k.add("Arm %d (6 mm)" % (i + 1), arm, "carbon")
        for x in (21.6, 34.0):
            p = u * x
            _screw(k, Vector(p.x, p.y, 0), Vector(0, 0, 1), 3, 12, "button", "Arm clamp screw")
            nut = nut_shape(3.0)
            nut.translate(Vector(p.x, p.y, t_bot + t_arm))
            k.add("Nyloc nut M3", nut, "steel", hw=True, spec="DIN 985 nyloc nut M3")
    z_top = t_bot + h_body
    for x, y in ((30, 0), (-30, 0), (0, 30), (0, -30)):
        k.add("Body standoff M3x30", hexagon(5.0, h_body, t_bot, x, y).cut(Part.makeCylinder(1.25, h_body, Vector(
            x, y, t_bot))), "alu", spec="M3x30 hex standoff")
        _screw(k, Vector(x, y, 0), Vector(0, 0, 1), 3, 6, "button", "Standoff screw (bottom)")
        _screw(k, Vector(x, y, z_top + t_top), Vector(0, 0, -1), 3, 6, "button", "Standoff screw (top)")
    top = Part.makeBox(80, 70, t_top, Vector(-40, -35, z_top))
    slots = [Part.makeBox(4, 22, 10, Vector(sx * 25 - 2, -11, z_top - 2)) for sx in (-1, 1)]       # strap slots
    slots += [Part.makeCylinder(1.6, 10, Vector(x, y, z_top - 2)) for x, y in ((30, 0), (-30, 0), (0, 30), (0, -30))]
    k.add("Top plate 2 mm", top.cut(Part.makeCompound(slots)), "carbon")
    k.add("Battery pad", Part.makeBox(70, 36, 1.5, Vector(-35, -18, z_top + t_top)), "rubber")
    return {"motor_mounts": [(round(arm_len * math.cos(math.radians(a)), 2), round(arm_len * math.sin(math.radians(a)), 2),
                              t_bot + t_arm) for a in (45, 135, 225, 315)],
            "stack_base_z": t_bot + t_arm, "top_z": z_top + t_top + 1.5,
            "note": "stack holes 30.5 x 30.5 mm at the centre; motors sit on the arm ends (16x16 mm M3 pattern)"}


def motor(k, o):
    """2207 brushless outrunner: base, bearings, stator (12 teeth), 12 copper coils, shaft, bell with 14 magnets,
    circlip, 3 phase wires, 4 mounting screws (from under the arm)."""
    mount_t = o.get("mount_thickness", 6.0)
    base = Part.makeCylinder(13.5, 3, Vector(0, 0, 0)).fuse(Part.makeCylinder(5, 4, Vector(0, 0, 3)))
    cut = [Part.makeCylinder(1.5, 10, Vector(8 * math.sqrt(2) * math.cos(math.radians(45 + 90 * j)),
                                             8 * math.sqrt(2) * math.sin(math.radians(45 + 90 * j)), -1)) for j in range(4)]
    cut.append(Part.makeCylinder(3.0, 10, Vector(0, 0, -1)))
    k.add("Base (aluminium)", base.cut(Part.makeCompound(cut)), "alu")
    k.add("Bearing tube", tube(5, 4.0, 8, 3), "alu_plain")
    for z, nm in ((3.2, "lower"), (8.8, "upper")):
        k.add("Bearing 684ZZ %s" % nm, tube(4.0, 2.5, 2.5, z), "stainless", hw=True, spec="684ZZ ball bearing 4x9x4")
    core = tube(6.5, 5.0, 7, 4.5)
    teeth = []
    for j in range(12):
        a = 360.0 / 12 * j
        t = Part.makeBox(4.0, 2.2, 7, Vector(6.3, -1.1, 4.5))
        tip = Part.makeCylinder(11.0, 7, Vector(0, 0, 4.5), Vector(0, 0, 1), 26).cut(
            Part.makeCylinder(10.3, 7, Vector(0, 0, 4.5)))
        tip.rotate(Vector(0, 0, 0), Vector(0, 0, 1), -13)
        tooth = t.fuse(tip)
        tooth.rotate(Vector(0, 0, 0), Vector(0, 0, 1), a)
        teeth.append(tooth)
    k.add("Stator core (12 teeth)", core.fuse(Part.makeCompound(teeth)), "iron")
    for j in range(12):
        coil = Part.makeBox(3.0, 3.8, 8.6, Vector(6.9, -1.9, 3.7)).cut(Part.makeBox(3.2, 2.3, 7.1, Vector(6.8, -1.15, 4.45)))
        coil.rotate(Vector(0, 0, 0), Vector(0, 0, 1), 360.0 / 12 * j)
        k.add("Coil %d (phase %s)" % (j + 1, "ABC"[j % 3]), coil, "enamel")
    k.add("Shaft 5 mm", Part.makeCylinder(2.5, 30, Vector(0, 0, -1)).fuse(Part.makeCylinder(2.5, 14, Vector(0, 0, 18))),
          "steel")
    k.add("Circlip", tube(3.4, 2.4, 0.6, -1.0), "steel", hw=True, spec="E-clip 2.5 mm shaft retainer")
    bell = tube(13.95, 13.0, 12.5, 4.0).fuse(Part.makeCylinder(13.95, 1.5, Vector(0, 0, 16.5)))
    vents = []
    for j in range(5):
        v = Part.makeCylinder(4.0, 4, Vector(8.5, 0, 15.5))
        v.rotate(Vector(0, 0, 0), Vector(0, 0, 1), 72 * j)
        vents.append(v)
    bell = bell.fuse(Part.makeCylinder(4.5, 4, Vector(0, 0, 16))).cut(Part.makeCompound(vents))
    k.add("Bell", bell.cut(Part.makeCylinder(2.5, 10, Vector(0, 0, 14))), "alu")
    for j in range(14):
        m = Part.makeCylinder(12.95, 9, Vector(0, 0, 5.5), Vector(0, 0, 1), 22).cut(
            Part.makeCylinder(11.3, 9, Vector(0, 0, 5.5)))
        m.rotate(Vector(0, 0, 0), Vector(0, 0, 1), 360.0 / 14 * j)
        k.add("Magnet %d (%s)" % (j + 1, "N" if j % 2 == 0 else "S"), m, "magnet")
    k.add("Bell set screw M3x3", place(Part.makeCylinder(1.5, 3, Vector(0, 0, 0)), Vector(0, 0, 20), Vector(0, 0, -1)),
          "steel", hw=True, spec="ISO 4026 set screw M3x3")
    k.add("Prop shaft thread M5", tube(2.5, 2.2, 0.01, 31), "steel", hw=True, spec="M5 x 0.8 thread (CW)")
    for i, col in enumerate(("wire_black", "wire_black", "wire_black")):
        a = math.radians(-20 + 20 * i)
        p0 = Vector(5 * math.cos(a) - 9, 5 * math.sin(a), 1.5)
        k.add("Phase wire %s (20 AWG)" % "ABC"[i], rod(p0, p0 + Vector(-60, 0, 0), 0.55), col)
    for j in range(4):
        b = math.radians(45 + 90 * j)
        _screw(k, Vector(8 * math.sqrt(2) * math.cos(b), 8 * math.sqrt(2) * math.sin(b), -mount_t), Vector(0, 0, 1),
               3, mount_t + 3 if mount_t + 3 in (6, 8, 9, 10) else round(mount_t + 3), "socket", "Motor mount screw")
    return {"top_z": 31.0, "note": "shaft top 31 mm above the arm; the propeller sits at z=22"}


def propeller(k, o):
    """5x4.3x3 tri-blade: hub and three twisted blades lofted through airfoil-like sections, plus its M5 nyloc nut."""
    D = o.get("diameter", 127.0)
    P = o.get("pitch", 109.2)
    R = D / 2
    k.add("Hub", tube(6.5, 2.55, 6.5, 0), "prop")
    for b in range(3):
        sects = []
        for r in (6.0, 10, 16, 24, 32, 40, 48, 55, R - 1.5):
            frac = r / R
            chord = 7 + 10 * math.sin(math.pi * min(frac, 0.95) ** 0.8) * (1.15 - frac)
            chord = max(chord, 4.5)
            th = 1.6 - 0.9 * frac
            pitch_a = math.atan(P / (2 * math.pi * max(r, 8)))
            pts = []
            for i in range(24):
                f = 2 * math.pi * i / 24
                y = chord / 2 * math.cos(f)
                z = th / 2 * math.sin(f) + 0.6 * th * (1 - (2 * y / chord) ** 2)
                yy = y * math.cos(pitch_a) - z * math.sin(pitch_a)
                zz = y * math.sin(pitch_a) + z * math.cos(pitch_a)
                pts.append(Vector(r, yy, zz + 3.25))
            sects.append(Part.makePolygon(pts + [pts[0]]))  # a periodic spline section makes the loft fail
        blade = Part.makeLoft(sects, True, False)
        blade.rotate(Vector(0, 0, 0), Vector(0, 0, 1), 120 * b)
        k.add("Blade %d" % (b + 1), blade, "prop")
    nut = nut_shape(5.0)
    nut.translate(Vector(0, 0, 6.6))
    k.add("Prop nut M5 nyloc", nut, "steel", hw=True, spec="DIN 985 nyloc nut M5")
    return {"note": "%.0f mm diameter, %.0f mm pitch, 3 blades" % (D, P)}


# --------------------------------------------------- electronics
def _lqfp(k, label, cx, cy, z, n=64, body=10.0, pitch=0.5, internals=True):
    """LQFP package: see-through body; lead frame (die pad + every lead), silicon die with bond pads, a gold bond
    wire from each pad to its lead, and every gull-wing pin numbered from pin 1 (dot corner) anti-clockwise."""
    h = 1.4
    per = n // 4
    half = body / 2
    k.add("%s body" % label, Part.makeBox(body, body, h, Vector(cx - half, cy - half, z + 0.1)).cut(
        Part.makeCylinder(0.35, 0.2, Vector(cx - half + 1.0, cy + half - 1.0, z + 0.1 + h - 0.1))), "mold", glass=70)
    if internals:
        k.add("%s die pad (lead frame)" % label, Part.makeBox(6, 6, 0.15, Vector(cx - 3, cy - 3, z + 0.45)), "copper")
        die = 4.4
        k.add("%s silicon die" % label, Part.makeBox(die, die, 0.3, Vector(cx - die / 2, cy - die / 2, z + 0.6)), "silicon")
    pins = []
    for i in range(n):
        side, j = divmod(i, per)
        off = (j - (per - 1) / 2.0) * pitch
        # side 0: left (top->bottom), 1: bottom (left->right), 2: right (bottom->top), 3: top (right->left)
        if side == 0:
            d, p = Vector(-1, 0, 0), Vector(cx - half, cy - off, 0)
        elif side == 1:
            d, p = Vector(0, -1, 0), Vector(cx + off, cy - half, 0)
        elif side == 2:
            d, p = Vector(1, 0, 0), Vector(cx + half, cy + off, 0)
        else:
            d, p = Vector(0, 1, 0), Vector(cx - off, cy + half, 0)
        w, t = 0.22, 0.15
        across = Vector(-d.y, d.x, 0)
        inner = p - d * 1.2                         # lead frame finger inside the body
        out1 = p + d * 0.5                          # leaves the body at mid height
        foot = p + d * 1.0
        segs = [seg_box(inner, out1, w, t, z + 0.75), Part.makeBox(1, 1, 1)]
        bend = Part.makeBox(0.15, 0.15, 0.62, Vector(0, 0, 0))
        bend.translate(Vector(out1.x - 0.075, out1.y - 0.075, z + 0.13))
        if abs(d.x) > 0:
            bend = Part.makeBox(t, w, 0.62, Vector(out1.x - t / 2, out1.y - w / 2, z + 0.13))
        else:
            bend = Part.makeBox(w, t, 0.62, Vector(out1.x - w / 2, out1.y - t / 2, z + 0.13))
        foot_s = seg_box(out1, foot + d * 0.1, w, t, z + 0.0)
        lead = segs[0].fuse(bend).fuse(foot_s)
        k.add("%s pin %d" % (label, i + 1), lead, "tin")
        pins.append(foot)
        if internals:
            bp = Vector(cx, cy, 0) + (p - Vector(cx, cy, 0)) * (2.0 / half)
            bp = Vector(cx + max(-2.0, min(2.0, bp.x - cx)), cy + max(-2.0, min(2.0, bp.y - cy)), 0)
            k.add("%s bond pad %d" % (label, i + 1), Part.makeBox(0.08, 0.08, 0.01, Vector(bp.x - 0.04, bp.y - 0.04,
                                                                                          z + 0.9)), "gold", hw=True,
                  spec="die bond pad")
            a = Vector(bp.x, bp.y, z + 0.91)
            b = Vector(inner.x, inner.y, z + 0.9)
            # the loop of a ball-bonded wire, as three straight runs (a swept curve per wire made the board
            # take minutes to display)
            up = a + Vector(0, 0, 0.35)
            over = a + (b - a) * 0.55 + Vector(0, 0, 0.3)
            segs = [rod(p0, p1, 0.03) for p0, p1 in ((a, up), (up, over), (over, b))]
            segs = [x for x in segs if x is not None]
            if segs:
                k.add("%s bond wire %d" % (label, i + 1), Part.makeCompound(segs), "gold", hw=True,
                      spec="25 um gold bond wire")
    return pins


def _smd(k, name, cx, cy, z, l, w, h, body_role, term_role="tin", rot=0):
    body = Part.makeBox(l * 0.7, w, h, Vector(-l * 0.35, -w / 2, 0))
    ends = Part.makeBox(l * 0.15, w, h, Vector(-l / 2, -w / 2, 0)).fuse(Part.makeBox(l * 0.15, w, h, Vector(l * 0.35, -w / 2, 0)))
    for s in (body, ends):
        s.rotate(Vector(0, 0, 0), Vector(0, 0, 1), rot)
        s.translate(Vector(cx, cy, z))
    k.add(name, body, body_role)
    k.add(name + " terminals", ends, term_role, hw=True, spec="solder terminals")


def _trace(k, name, pts, z, w=0.2):
    segs = [seg_box(pts[i], pts[i + 1], w, 0.035, z) for i in range(len(pts) - 1)]
    segs = [s for s in segs if s is not None]
    if segs:
        k.add("Trace " + name, Part.makeCompound(segs), "copper")


def _board(k, label, size, holes, t=1.6, role="fr4"):
    b = Part.makeBox(size, size, t, Vector(-size / 2, -size / 2, 0))
    try:
        b = b.makeFillet(2.0, [e for e in b.Edges if abs(e.tangentAt(e.FirstParameter).z) > 0.9])
    except Exception:
        pass
    cuts = [Part.makeCylinder(1.6, t + 2, Vector(x, y, -1)) for x, y in holes]
    k.add("%s PCB (%g x %g mm, %g mm, 4-layer)" % (label, size, size, t), b.cut(Part.makeCompound(cuts)), role)
    for x, y in holes:
        k.add("%s mounting hole plating" % label, tube(2.4, 1.6, t + 0.07, -0.035, x, y), "gold", hw=True,
              spec="plated through hole 3.2 mm")
        k.add("%s grommet" % label, tube(3.2, 1.6, 1.2, t + 0.04, x, y).fuse(tube(3.2, 1.6, 1.2, -1.24, x, y)),
              "rubber", hw=True, spec="silicone anti-vibration grommet M3")


def flight_controller(k, o):
    """F405 flight controller, 36x36 mm on 30.5 mm holes: board, grommets, STM32F405 (LQFP-64, with die and bond
    wires inside), IMU, barometer, crystal, regulator, passives, LEDs, USB-C, 8-pin ESC connector, UART pads, and the
    copper traces joining them."""
    t = 1.6
    z = t + 0.035
    H = 15.25
    _board(k, "FC", 36, [(sx * H, sy * H) for sx in (-1, 1) for sy in (-1, 1)], t, "fr4_black")
    pins = _lqfp(k, "MCU STM32F405", 0, 1.5, z, 64, 10.0, 0.5, internals=o.get("internals", True))
    k.add("IMU ICM-42688 (LGA-14)", Part.makeBox(2.5, 3.0, 0.9, Vector(-11.25, -9.5, z)), "plastic_black")
    for i in range(14):
        side = i // 7
        y = -9.5 + 0.25 + (i % 7) * 0.42
        k.add("IMU pad %d" % (i + 1), Part.makeBox(0.3, 0.25, 0.05, Vector(-11.4 if side == 0 else -8.9, y, z)), "tin",
              hw=True, spec="LGA pad")
    k.add("Barometer DPS310 (LGA-8)", Part.makeBox(2.0, 2.5, 1.0, Vector(8, -10.5, z)), "stainless")
    k.add("Crystal 8 MHz (3.2x2.5)", Part.makeBox(3.2, 2.5, 0.8, Vector(-9.5, 7.5, z)), "stainless")
    k.add("Regulator 3.3 V (SOT-23-5)", Part.makeBox(2.9, 1.6, 1.1, Vector(9.0, 8.5, z)), "plastic_black")
    for i in range(5):
        x = 9.0 + 0.5 + (i % 3) * 0.95 if i < 3 else 9.0 + 0.5 + ((i - 3) * 1.9)
        y = 8.5 - 0.6 if i < 3 else 8.5 + 1.6
        k.add("Regulator pin %d" % (i + 1), Part.makeBox(0.4, 0.6, 0.15, Vector(x - 0.2, y, z)), "tin")
    caps = [(-4.5, -6.5, 0), (4.5, -6.5, 0), (-6.5, 4.5, 90), (6.5, 4.5, 90), (-6.5, -1.5, 90), (6.5, -1.5, 90),
            (-11.5, -4.5, 0), (-7.5, 9.5, 0), (11.0, 5.5, 0), (5.0, -10.5, 0)]
    for i, (x, y, r) in enumerate(caps):
        _smd(k, "Capacitor C%d 100nF 0402" % (i + 1), x, y, z, 1.0, 0.5, 0.5, "ceramic", rot=r)
    for i, (x, y) in enumerate(((2.5, -9.0), (-2.5, -9.0), (11.5, -2.5), (-13.0, 2.0), (13.0, 0.5), (-1.0, 11.0))):
        _smd(k, "Resistor R%d 10k 0402" % (i + 1), x, y, z, 1.0, 0.5, 0.35, "resistor")
    _smd(k, "LED status (blue) 0603", 13.0, -6.0, z, 1.6, 0.8, 0.6, "led_blue")
    _smd(k, "LED power (green) 0603", 13.0, -8.0, z, 1.6, 0.8, 0.6, "led_green")
    usb = tube(3.6, 3.2, 7.3, 0)
    usb = Part.makeBox(8.9, 7.3, 3.2, Vector(-4.45, 0, 0)).cut(Part.makeBox(8.3, 7.4, 2.6, Vector(-4.15, -0.05, 0.3)))
    usb.translate(Vector(0, 18 - 7.3 + 0.8, z))
    k.add("USB-C connector shell", usb, "stainless")
    k.add("USB-C tongue", Part.makeBox(6.6, 4.5, 0.7, Vector(-3.3, 18 - 5.5, z + 1.25)), "plastic_black")
    k.add("ESC connector JST-SH 8 pin housing", Part.makeBox(9.0, 4.3, 2.9, Vector(-4.5, -18 + 0.5, z)), "plastic")
    for i in range(8):
        k.add("ESC connector pin %d (%s)" % (i + 1, ("VBAT", "GND", "CUR", "M1", "M2", "M3", "M4", "TLM")[i]),
              Part.makeBox(0.3, 3.0, 0.2, Vector(-3.5 + i - 0.15, -18 + 1.0, z + 0.4)), "gold")
    pads = {}
    for i, nm in enumerate(("5V", "GND", "RX1", "TX1", "RX2", "TX2", "SDA", "SCL")):
        x, y = -16.4, -7.0 + i * 2.0
        pads[nm] = Vector(x + 0.8, y + 0.6, 0)
        k.add("Solder pad %s" % nm, Part.makeBox(1.6, 1.2, 0.05, Vector(x, y, z)), "gold")
    k.add("Boot button", Part.makeBox(3.0, 2.0, 1.2, Vector(10.0, 12.0, z)), "stainless")
    # traces: pin -> part, routed in two legs (horizontal then vertical) on the top copper layer
    zt = t
    # STM32F405RG LQFP-64 pinout (datasheet): pins[n-1] is pin n
    routes = [("MCU pin 21 PA5 -> IMU SCLK", pins[20], Vector(-9.0, -8.0, 0)),
              ("MCU pin 22 PA6 -> IMU SDO (MISO)", pins[21], Vector(-9.0, -8.5, 0)),
              ("MCU pin 23 PA7 -> IMU SDI (MOSI)", pins[22], Vector(-9.0, -9.0, 0)),
              ("MCU pin 20 PA4 -> IMU CS", pins[19], Vector(-9.0, -7.5, 0)),
              ("MCU pin 5 PH0 -> crystal OSC_IN", pins[4], Vector(-8.0, 8.5, 0)),
              ("MCU pin 6 PH1 -> crystal OSC_OUT", pins[5], Vector(-8.0, 9.5, 0)),
              ("MCU pin 30 PB11 -> barometer SDA", pins[29], Vector(9.0, -9.0, 0)),
              ("MCU pin 29 PB10 -> barometer SCL", pins[28], Vector(9.5, -9.5, 0)),
              ("MCU pin 41 PA8 -> ESC M1", pins[40], Vector(-0.5, -15.0, 0)),
              ("MCU pin 42 PA9 -> ESC M2", pins[41], Vector(0.5, -15.0, 0)),
              ("MCU pin 43 PA10 -> ESC M3", pins[42], Vector(1.5, -15.0, 0)),
              ("MCU pin 58 PB6 -> ESC M4", pins[57], Vector(2.5, -15.0, 0)),
              ("MCU pin 44 PA11 -> USB D-", pins[43], Vector(-0.5, 12.0, 0)),
              ("MCU pin 45 PA12 -> USB D+", pins[44], Vector(0.5, 12.0, 0)),
              ("MCU pin 61 PB8 -> pad RX1", pins[60], pads["RX1"]), ("MCU pin 62 PB9 -> pad TX1", pins[61], pads["TX1"]),
              ("MCU pin 17 PA3 -> pad RX2", pins[16], pads["RX2"]), ("MCU pin 16 PA2 -> pad TX2", pins[15], pads["TX2"]),
              ("MCU pin 59 PB7 -> status LED", pins[58], Vector(13.0, -6.0, 0)),
              ("Regulator -> MCU VDD (pin 64)", Vector(10.0, 8.0, 0), pins[63])]
    for nm, a, b in routes:
        mid = Vector(b.x, a.y, 0)
        _trace(k, nm, [Vector(a.x, a.y, 0), mid, Vector(b.x, b.y, 0)], zt)
    for i, (x, y) in enumerate(((-9.0, -6.0), (-8.0, 7.0), (9.0, -8.0), (0.0, -14.0), (0.0, 11.0), (12.0, 6.0))):
        k.add("Via %d" % (i + 1), tube(0.3, 0.15, t + 0.07, -0.035, x, y), "copper", hw=True, spec="via 0.3/0.6 mm")
    return {"note": "36x36 mm board on 30.5 mm holes; 64-pin MCU with die, 64 bond wires, %d traces" % len(routes)}


def esc(k, o):
    """4-in-1 speed controller, 41x41 mm on 30.5 mm holes: 24 MOSFETs (6 per motor), 4 driver MCUs, current shunt,
    bulk capacitor pads, battery and motor pads, 8-pin connector, phase copper pours."""
    t = 1.6
    z = t + 0.035
    H = 15.25
    _board(k, "ESC", 41, [(sx * H, sy * H) for sx in (-1, 1) for sy in (-1, 1)], t, "fr4")
    for m in range(4):
        sx = -1 if m in (0, 3) else 1
        sy = 1 if m in (0, 1) else -1
        cx, cy = sx * 10.0, sy * 10.0
        k.add("Driver MCU %d (QFN-24)" % (m + 1), Part.makeBox(4, 4, 0.8, Vector(cx - 2 - sx * 4, cy - 2, z)),
              "plastic_black")
        for f in range(6):
            fx = cx + (f % 3 - 1) * 3.6 + sx * 3.5
            fy = cy + (f // 3 - 0.5) * 4.2
            k.add("MOSFET M%d-%d (PDFN 3.3x3.3)" % (m + 1, f + 1), Part.makeBox(3.3, 3.3, 0.9, Vector(
                fx - 1.65, fy - 1.65, z)), "plastic_black")
            k.add("MOSFET M%d-%d drain tab" % (m + 1, f + 1), Part.makeBox(3.3, 0.6, 0.2, Vector(fx - 1.65, fy + 1.65, z)),
                  "tin")
            for p in range(4):
                k.add("MOSFET M%d-%d pin %d" % (m + 1, f + 1, p + 1), Part.makeBox(0.35, 0.5, 0.2, Vector(
                    fx - 1.3 + p * 0.65, fy - 2.15, z)), "tin")
        for p in range(3):
            px = sx * 19.0
            py = cy + (p - 1) * 3.0
            k.add("Motor %d pad %s" % (m + 1, "ABC"[p]), Part.makeBox(2.4, 2.0, 0.05, Vector(px - 1.2, py - 1.0, z)), "gold")
        k.add("Phase pour M%d" % (m + 1), Part.makeBox(8, 8, 0.035, Vector(cx - 4 + sx * 4, cy - 4, t)), "copper")
    k.add("Battery pad +", Part.makeBox(5, 4, 0.05, Vector(-2.5, -20, z)), "gold")
    k.add("Battery pad -", Part.makeBox(5, 4, 0.05, Vector(-2.5, 16, z)), "gold")
    k.add("Current shunt 0.5 mOhm 2512", Part.makeBox(6.4, 3.2, 0.6, Vector(-3.2, -14.5, z)), "resistor")
    k.add("Connector JST-SH 8 pin housing", Part.makeBox(9.0, 4.3, 2.9, Vector(-4.5, 10.0, z)), "plastic")
    for i in range(8):
        k.add("Connector pin %d" % (i + 1), Part.makeBox(0.3, 3.0, 0.2, Vector(-3.5 + i - 0.15, 10.5, z + 0.4)), "gold")
    for i in range(8):
        _smd(k, "Capacitor C%d 10uF 0805" % (i + 1), -6 + (i % 4) * 4, -7 + (i // 4) * 14, z, 2.0, 1.25, 1.2, "ceramic")
    return {"note": "24 MOSFETs (6 per motor), 4 driver MCUs; motor pads at the sides, battery pads front/back"}


def battery(k, o):
    """4S 1500 mAh LiPo: 4 pouch cells with tabs, foam, shrink wrap, XT60 lead and balance lead."""
    L, W, T = 72.0, 35.0, 6.5
    for i in range(4):
        z = i * (T + 0.4)
        k.add("Cell %d (3.7 V, 1500 mAh)" % (i + 1), Part.makeBox(L, W, T, Vector(-L / 2, -W / 2, z)).makeFillet(
            1.5, Part.makeBox(L, W, T, Vector(-L / 2, -W / 2, z)).Edges) if False else
              Part.makeBox(L, W, T, Vector(-L / 2, -W / 2, z)), "cell")
        for s, y in (("+", -8), ("-", 8)):
            k.add("Cell %d tab %s" % (i + 1, s), Part.makeBox(6, 5, 0.2, Vector(L / 2, y - 2.5, z + T / 2)),
                  "stainless" if s == "+" else "copper")
        if i < 3:
            k.add("Foam separator %d" % (i + 1), Part.makeBox(L - 4, W - 4, 0.4, Vector(-L / 2 + 2, -W / 2 + 2, z + T)), "foam")
    Ht = 4 * T + 1.2
    k.add("Shrink wrap", Part.makeBox(L + 10, W + 1.4, Ht + 1.4, Vector(-L / 2 - 0.7, -W / 2 - 0.7, -0.7)).cut(
        Part.makeBox(L + 10, W, Ht, Vector(-L / 2, -W / 2, 0))), "lipo", glass=60)
    zc = Ht / 2
    for s, y, col in (("+", -4, "wire_red"), ("-", 4, "wire_black")):
        k.add("Main lead %s (12 AWG)" % s, rod(Vector(L / 2 + 8, y, zc), Vector(L / 2 + 70, y, zc), 1.6), col)
    x60 = Part.makeBox(16, 15.8, 8.2, Vector(L / 2 + 70, -7.9, zc - 4.1))
    k.add("XT60 housing", x60, "xt60")
    for y in (-3.6, 3.6):
        k.add("XT60 contact", Part.makeCylinder(2.25, 10, Vector(L / 2 + 80, y, zc), Vector(1, 0, 0)), "gold", hw=True,
              spec="XT60 gold-plated contact 4.5 mm")
    for i, col in enumerate(("wire_black", "wire_red", "wire_red", "wire_red", "wire_red")):
        y = -10 - i * 1.2
        k.add("Balance wire %d (22 AWG)" % i, rod(Vector(L / 2 + 8, y, zc + 3), Vector(L / 2 + 50, y, zc + 3), 0.45), col)
    k.add("Balance connector JST-XH 5 pin", Part.makeBox(12.4, 5.8, 7, Vector(L / 2 + 50, -16.5, zc)), "plastic")
    return {"note": "4S = 4 cells in series: 14.8 V nominal, 16.8 V full"}


def receiver(k, o):
    """ELRS 2.4 GHz receiver: board, radio chip, crystal, LED, solder pads with wires, T antenna."""
    k.add("RX PCB 12x10 mm", Part.makeBox(12, 10, 0.8, Vector(-6, -5, 0)), "fr4_black")
    k.add("Radio chip SX1281 (QFN-24)", Part.makeBox(4, 4, 0.9, Vector(-3, -2, 0.8)), "plastic_black")
    k.add("MCU ESP8285 (QFN-32)", Part.makeBox(5, 5, 0.9, Vector(1.2, -2.5, 0.8)), "plastic_black")
    k.add("Crystal 52 MHz", Part.makeBox(2.0, 1.6, 0.6, Vector(-5.5, 2.5, 0.8)), "stainless")
    _smd(k, "LED", 4.5, 3.5, 0.8, 1.6, 0.8, 0.6, "led_green")
    for i, (nm, col) in enumerate((("5V", "wire_red"), ("GND", "wire_black"), ("TX", "wire_yellow"), ("RX", "wire_white"))):
        y = -3.75 + i * 2.5
        k.add("RX pad %s" % nm, Part.makeBox(1.5, 1.2, 0.05, Vector(-6, y - 0.6, 0.8)), "gold")
        k.add("RX wire %s" % nm, rod(Vector(-5.2, y, 1.2), Vector(-50, y, 1.2), 0.35), col)
    k.add("Antenna coax", rod(Vector(6, 0, 1.2), Vector(30, 0, 1.2), 0.6), "wire_black")
    k.add("Antenna element left", rod(Vector(30, 0, 1.2), Vector(30, -31, 1.2), 0.5), "wire_black")
    k.add("Antenna element right", rod(Vector(30, 0, 1.2), Vector(30, 31, 1.2), 0.5), "wire_black")
    return {"note": "talks to the flight controller over UART (TX->RX1, RX->TX1)"}


def capacitor(k, o):
    """Low-ESR electrolytic capacitor 1000 uF 35 V across the battery pads (absorbs voltage spikes)."""
    k.add("Can (aluminium)", Part.makeCylinder(5, 16, Vector(0, 0, 0)), "alu_plain")
    k.add("Sleeve", tube(5.1, 5.0, 15, 0.5), "wire_blue")
    k.add("Rubber seal", Part.makeCylinder(4.8, 1, Vector(0, 0, -1)), "rubber")
    for x, col in ((-2.5, "tin"), (2.5, "tin")):
        k.add("Lead %s" % ("+" if x < 0 else "-"), rod(Vector(x, 0, -1), Vector(x, 0, -21), 0.3), col)
    return {"note": "polarity: long lead +"}


def strap(k, o):
    """Battery strap 20x250 mm with buckle."""
    k.add("Strap", Part.makeBox(250, 20, 1.2, Vector(-125, -10, 0)), "strap")
    k.add("Buckle", Part.makeBox(22, 24, 3, Vector(100, -12, 0)).cut(Part.makeBox(16, 22, 5, Vector(103, -11, -1))),
          "plastic_black")
    return {}


def screw(k, o):
    d = float(str(o.get("size", "M3")).upper().lstrip("M"))
    L = float(o.get("length", 8))
    _screw(k, Vector(0, 0, 0), Vector(0, 0, -1), d, L, o.get("head", "socket"))
    return {}


KINDS = {"frame": (frame, (180, 180, 40)), "motor": (motor, (28, 28, 32)), "propeller": (propeller, (127, 127, 9)),
         "flight_controller": (flight_controller, (36, 36, 5)), "esc": (esc, (41, 41, 4)),
         "battery": (battery, (160, 36, 28)), "receiver": (receiver, (12, 10, 2)),
         "capacitor": (capacitor, (10, 10, 37)), "strap": (strap, (250, 20, 3)), "screw": (screw, (6, 6, 10))}
ALIAS = {"fc": "flight_controller", "flightcontroller": "flight_controller", "prop": "propeller",
         "4in1_esc": "esc", "speed_controller": "esc", "lipo": "battery", "rx": "receiver", "cap": "capacitor"}


def _kind(kind):
    k = str(kind).strip().lower().replace(" ", "_").replace("-", "_")
    k = ALIAS.get(k, k)
    if k not in KINDS:
        raise ToolFailed("unknown component %r" % kind, "one of " + ", ".join(sorted(KINDS)))
    return k


@tool("component", "Mechanical/electronic component built from its real parts (every pin, coil, magnet, screw): "
      "kind = frame, motor, propeller, flight_controller, esc, battery, receiver, capacitor, strap, screw; "
      "at='x,y,z', rotation (deg about z), flip=1 (upside down), name; see `fcad help component`")
def component(kind, at="0,0,0", rotation=0, flip=False, name=None, size=None, length=None, head=None,
              internals=True):
    d = _doc()
    k_ = _kind(kind)
    opts = {"internals": str(internals).lower() not in ("0", "false", "no")}
    if size is not None:
        opts["size"] = size
    if length is not None:
        opts["length"] = units.length(length)
    if head is not None:
        if head not in ("socket", "button", "flat"):
            raise ToolFailed("unknown head %r" % head, "head: socket, button or flat")
        opts["head"] = head
    fn, _sz = KINDS[k_]
    kit = _Kit()
    info = fn(kit, opts) or {}
    p = units.point(at)
    rot = FreeCAD.Rotation(Vector(0, 0, 1), float(units.angle(rotation) if isinstance(rotation, str) else rotation))
    if str(flip).lower() in ("1", "true", "yes"):
        rot = rot.multiply(FreeCAD.Rotation(Vector(1, 0, 0), 180))
    pl = FreeCAD.Placement(p, rot)
    shape_all = Part.makeCompound([x["shape"] for x in kit.parts])
    bb = shape_all.BoundBox
    size_text = "%s x %s x %s" % (fl(bb.XLength), fl(bb.YLength), fl(bb.ZLength))
    args = {k2: v for k2, v in dict(kind=k_, at=at, rotation=rotation, flip=flip, name=name, size=size, length=length,
                                    head=head).items() if v not in (None, False)}
    asm, lbl, kids = make_assembly(d, k_, kit, pl, name, args, _mat(), size_text, "Components")
    nhw = sum(1 for o in kids if o.AIHardware)
    s = "%s %s: %s, %d parts + %d small parts/fixings at (%s, %s, %s)" % (
        k_.replace("_", " ").capitalize(), lbl, size_text, len(kids) - nhw, nhw, fl(p.x), fl(p.y), fl(p.z))
    if info.get("note"):
        s += "; " + info["note"]
    res = {"id": lbl, "summary": s, "parts": len(kids) - nhw, "fixings": nhw}
    for key in ("motor_mounts", "stack_base_z", "top_z"):
        if key in info:
            res[key] = info[key]
    return res


# ------------------------------------------------------------------ explode, parts sheet, diagram
@tool("explode", "Pull an assembly's parts apart to show how it goes together (factor 0 puts them back); "
      "refs = label, list, or 'all'; axis = auto (outward + up), z (stacked), radial")
def explode(refs="all", factor=1.0, axis="auto"):
    d = _doc()
    if refs == "all":
        asms = [o for o in d.Objects if o.TypeId == "App::Part" and "AIKind" in o.PropertiesList]
    else:
        names = json.loads(refs) if isinstance(refs, str) and refs.startswith("[") else (
            refs if isinstance(refs, list) else [r.strip() for r in str(refs).split(",")])
        asms = [_obj(n) for n in names]
    f = float(factor)
    moved = 0
    for a in asms:
        kids = [c for c in getattr(a, "Group", []) if "AIPart" in c.PropertiesList and not c.Shape.isNull()]
        plain = not kids  # a plain group (enclosure base + lid): its solid members, moved from where they were
        if plain:
            kids = [c for c in getattr(a, "Group", []) if getattr(c, "Shape", None) is not None
                    and not c.Shape.isNull() and c.Shape.Solids and hasattr(c, "Placement")]
        if not kids:
            continue
        for c in kids if plain else []:
            if "AIHome" not in c.PropertiesList:
                c.addProperty("App::PropertyPlacement", "AIHome", "AI", "placement before explode")
                c.setEditorMode("AIHome", 2)
                c.AIHome = c.Placement

        def home_bb(c):  # where the part sits when put back (an exploded plain part is only shifted)
            b = FreeCAD.BoundBox(c.Shape.BoundBox)
            if plain:
                b.move(c.AIHome.Base - c.Placement.Base)
            return b
        bb = FreeCAD.BoundBox()
        for c in kids:
            bb.add(home_bb(c))
        ctr = bb.Center
        span = max(bb.XLength, bb.YLength, bb.ZLength, 1.0)
        order = sorted(kids, key=lambda c: home_bb(c).Center.z)
        for i, c in enumerate(order):
            cc = home_bb(c).Center
            v = cc - ctr
            if axis == "z":
                off = Vector(0, 0, (i - len(order) / 2.0) * span * 0.08 * f)
            elif axis == "radial":
                off = Vector(v.x, v.y, 0) * f
            else:
                off = Vector(v.x * 0.6, v.y * 0.6, v.z * 1.5 + (i - len(order) / 2.0) * span * 0.02) * f
            if plain:
                c.Placement = FreeCAD.Placement(c.AIHome.Base + off, c.AIHome.Rotation)
                if not f:  # put back: the next explode starts from wherever the part is then
                    c.removeProperty("AIHome")
            else:
                c.Placement = FreeCAD.Placement(off, FreeCAD.Rotation())
            moved += 1
    return {"summary": "%s %d parts of %d assemblies%s" % ("Exploded" if f else "Put back", moved, len(asms),
                                                           (" (factor %g, %s)" % (f, axis)) if f else "")}


def _outline(shape):
    """Top-view outline edges of a part: the outer wires of its upward faces, flattened to z=0."""
    edges = []
    for fc in shape.Faces:
        try:
            u0, u1, v0, v1 = fc.ParameterRange
            n = fc.normalAt((u0 + u1) / 2, (v0 + v1) / 2)
        except Exception:
            continue
        if n.z < 0.25:
            continue
        for w in fc.Wires:
            try:
                pts = w.discretize(Deflection=max(0.02, shape.BoundBox.DiagonalLength / 400))
            except Exception:
                continue
            pts = [Vector(p.x, p.y, 0) for p in pts]
            if len(pts) >= 2:
                for i in range(len(pts) - 1):
                    if (pts[i + 1] - pts[i]).Length > 1e-6:
                        edges.append(Part.makeLine(pts[i], pts[i + 1]))
    if not edges:
        bb = shape.BoundBox
        edges = Part.makePolygon([Vector(bb.XMin, bb.YMin, 0), Vector(bb.XMax, bb.YMin, 0), Vector(bb.XMax, bb.YMax, 0),
                                  Vector(bb.XMin, bb.YMax, 0), Vector(bb.XMin, bb.YMin, 0)]).Edges
    return edges


@tool("parts_sheet", "2D sheet with every part laid out separately (top view, true size), grouped with quantity, size "
      "and material: the 'floor plan' of an object. kinds='[\"motor\",\"propeller\"]' draws them without building "
      "the 3D model; refs = existing assemblies. origin='x,y' where the sheet starts")
def parts_sheet(kinds=None, refs=None, origin=None, gap=None):
    import Draft
    d = _doc()
    groups = []  # (title, [(name, shape, material, qty, spec)])
    if kinds:
        ks = json.loads(kinds) if isinstance(kinds, str) and kinds.startswith("[") else (
            kinds if isinstance(kinds, list) else [x.strip() for x in str(kinds).split(",")])
        mat = _mat()
        for kd in ks:
            k_ = _kind(kd)
            kit = _Kit()
            KINDS[k_][0](kit, {"internals": True})
            groups.append((k_.replace("_", " ").title(), [(p["name"], p["shape"], mat.get(p["role"], (0, p["role"]))[1],
                                                         p["hw"], p["spec"]) for p in kit.parts]))
    else:
        if refs in (None, "all"):
            asms = [o for o in d.Objects if o.TypeId == "App::Part" and "AIKind" in o.PropertiesList]
        else:
            names = json.loads(refs) if str(refs).startswith("[") else [r.strip() for r in str(refs).split(",")]
            asms = [_obj(n) for n in names]
        for a in asms:
            groups.append((a.Label, [(c.AIPart, c.Shape, c.AIMaterial, c.AIHardware, c.AISpec) for c in a.Group
                                     if "AIPart" in c.PropertiesList]))
    if not groups:
        raise ToolFailed("nothing to lay out", "give kinds='[\"motor\"]' or refs=<assembly>")
    bb_model = FreeCAD.BoundBox()
    for o in d.Objects:
        sh = getattr(o, "Shape", None)
        if sh is not None and not sh.isNull() and "AIPart" not in o.PropertiesList:
            bb_model.add(sh.BoundBox)
    ox, oy = (units.point(origin).x, units.point(origin).y) if origin else (
        (bb_model.XMax + 40.0, bb_model.YMax) if bb_model.isValid() else (0.0, 0.0))
    sheet = _fresh_group(d, "Parts sheet")
    made = 0
    y = oy
    from .plan import _style
    for title, parts in groups:
        uniq = {}
        for nm, sh, m, hw, spec in parts:
            base = nm.rstrip("0123456789 ").strip()
            bb = sh.BoundBox
            key = (base, round(bb.XLength, 1), round(bb.YLength, 1), round(bb.ZLength, 1), m)
            if key in uniq:
                uniq[key][2] += 1
            else:
                uniq[key] = [nm if base == nm else base, sh, 1, m, hw, spec]
        items = sorted(uniq.values(), key=lambda it: -max(it[1].BoundBox.XLength, it[1].BoundBox.YLength))
        biggest = max(max(it[1].BoundBox.XLength, it[1].BoundBox.YLength) for it in items)
        g = float(units.length(gap)) if gap else max(4.0, biggest * 0.12)
        txt = max(0.6, min(biggest / 18.0, 6.0))
        head = Draft.make_text([title + " - %d different parts" % len(items)], Vector(ox, y + txt * 2, 0))
        _style(head, txt * 1.6)
        paint(head, just="Left")
        sheet.addObject(head)
        x, row_h = ox, 0.0

        def lines(nm, sh, qty, m, spec):
            b = sh.BoundBox
            return ["%s%s" % (nm, ("  x%d" % qty) if qty > 1 else ""),
                    "%s x %s x %s" % (fl(b.XLength), fl(b.YLength), fl(b.ZLength)), spec or m]

        def cell_w(it):   # a part's column is as wide as its outline or its label, whichever is wider
            return max(it[1].BoundBox.XLength, 1.0, max(len(t) for t in lines(it[0], it[1], it[2], it[3], it[5]))
                       * txt * 0.62)
        area = sum((cell_w(it) + g) * (max(it[1].BoundBox.YLength, 1.0) + g + txt * 4) for it in items)
        row_w = max(biggest * 4, 160.0, math.sqrt(area * 1.5))   # rows about 1.5 x as wide as the block is tall
        for nm, sh, qty, m, hw, spec in items:
            bb = sh.BoundBox
            w, h = max(bb.XLength, 1.0), max(bb.YLength, 1.0)
            cw = cell_w((nm, sh, qty, m, hw, spec))
            if x + cw > ox + row_w and x > ox:
                x = ox
                y -= row_h + g + txt * 4
                row_h = 0.0
            edges = _outline(sh)
            comp = Part.makeCompound(edges)
            comp.translate(Vector(x - bb.XMin, y - h - bb.YMin, 0))
            o = d.addObject("Part::Feature", "SheetPart")
            o.Shape = comp
            o.Label = "%s%s (sheet)" % (nm, (" x%d" % qty) if qty > 1 else "")
            paint(o, line=(0.75, 0.45, 0.1) if hw else (0.15, 0.45, 0.8), width=1.2)
            sheet.addObject(o)
            lab = Draft.make_text(lines(nm, sh, qty, m, spec), Vector(x, y - h - txt * 1.4, 0))
            _style(lab, txt)
            paint(lab, just="Left")
            sheet.addObject(lab)
            made += 1
            x += cw + g
            row_h = max(row_h, h)
        y -= row_h + g * 2 + txt * 8
    d.recompute()
    pages = pages_for(d, [(sheet, sheet.Label)], "Parts sheet")
    return {"summary": "Parts sheet: %d groups, %d distinct parts laid out from (%s, %s)%s" % (
        len(groups), made, fl(ox), fl(oy), "; TechDraw page: " + pages[0] if pages else ""), "parts": made,
        "page": pages[0] if pages else None}


def _fresh_group(d, label):
    """The named drawing group, emptied: drawing it again replaces the old one instead of drawing on top."""
    g = finish.group(d, label)
    for o in list(getattr(g, "OutListRecursive", [])):
        if d.getObject(o.Name) is not None:
            d.removeObject(o.Name)
    return g


@tool("block_diagram", "Wiring/block diagram: nodes='[\"Battery 4S\",\"ESC\",...]' (or [{\"name\":..,\"at\":\"x,y\"}]), "
      "links='[[\"Battery 4S\",\"ESC\",\"XT60 14.8 V\"],...]'; boxes laid out in a grid, row by row, unless at is given")
def block_diagram(nodes, links="[]", origin="0,0", size=None, name=None):
    import Draft
    d = _doc()
    try:
        ns = json.loads(nodes) if isinstance(nodes, str) else nodes
        ls = json.loads(links) if isinstance(links, str) else links
    except ValueError as e:
        raise ToolFailed("nodes/links are not valid JSON: %s" % e,
                         "nodes='[\"Battery\",\"ESC\"]' links='[[\"Battery\",\"ESC\",\"XT60\"]]' - put the line in a "
                         "file and run fcad batch < file")
    o = units.point(origin)
    box_w = units.length(size) if size else 60.0
    box_h = box_w * 0.45
    txt = box_w / 9.0
    from .plan import _style
    grp = _fresh_group(d, name or "Wiring diagram")
    pos = {}
    cols = max(1, int(math.ceil(math.sqrt(len(ns)))))
    for i, n in enumerate(ns):
        nm = n["name"] if isinstance(n, dict) else str(n)
        if isinstance(n, dict) and n.get("at"):
            p = units.point(n["at"])
        else:
            p = o + Vector((i % cols) * box_w * 1.9, -(i // cols) * box_h * 2.6, 0)
        pos[nm] = p
        r = Draft.make_rectangle(box_w, box_h, FreeCAD.Placement(Vector(p.x, p.y, 0), FreeCAD.Rotation()), face=False)
        r.Label = "Block " + nm
        grp.addObject(r)
        t = Draft.make_text([nm], Vector(p.x + box_w * 0.5, p.y + box_h * 0.42, 0))   # centred (see _style)
        _style(t, txt)
        grp.addObject(t)
    for lk in ls:
        a, b = lk[0], lk[1]
        if a not in pos or b not in pos:
            raise ToolFailed("link %s -> %s names an unknown block" % (a, b), "blocks: " + ", ".join(pos))
        pa = pos[a] + Vector(box_w / 2, box_h / 2, 0)
        pb = pos[b] + Vector(box_w / 2, box_h / 2, 0)
        v = pb - pa
        # leave and enter at the box edges
        sa = pa + Vector(math.copysign(box_w / 2, v.x) if abs(v.x) > abs(v.y) else 0,
                         0 if abs(v.x) > abs(v.y) else math.copysign(box_h / 2, v.y), 0)
        sb = pb - Vector(math.copysign(box_w / 2, v.x) if abs(v.x) > abs(v.y) else 0,
                         0 if abs(v.x) > abs(v.y) else math.copysign(box_h / 2, v.y), 0)
        w = Draft.make_wire([sa, sb])
        paint(w, line=(0.8, 0.25, 0.2), width=2.0, arrow=txt * 0.8)
        w.Label = "Link %s -> %s" % (a, b)
        grp.addObject(w)
        if len(lk) > 2 and lk[2]:
            m = (sa + sb) * 0.5
            t = Draft.make_text([str(lk[2])], Vector(m.x + txt * 0.4, m.y + txt * 0.4, 0))
            _style(t, txt * 0.8)
            grp.addObject(t)
    d.recompute()
    pages = pages_for(d, [(grp, grp.Label)], "Block diagram", true_scale=False)
    return {"id": grp.Label, "summary": "Diagram: %d blocks, %d links%s" % (
        len(ns), len(ls), "; TechDraw page: " + pages[0] if pages else ""), "page": pages[0] if pages else None}
