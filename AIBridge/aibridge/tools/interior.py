"""Furniture and fixtures, built the way they are made: every piece is an assembly (App::Part) of named parts -
panels, rails, legs, doors, cushions - plus its hardware (screws, bolts, hinges, brackets), each with its size and
material, so it can be listed, priced and cut. Placed by room + wall (against) or by centre point; the 2D furniture
plan comes first (plan_only=1), furnish_from_plan turns it into the 3D pieces."""
import json
import math

import Draft
import FreeCAD
import Part
from FreeCAD import Vector

from .. import units
from ..registry import ToolFailed, doc as _doc, obj as _obj, tool
from . import finish

fl = units.fmt_len
T = 18.0  # panel thickness (board), mm

# kind -> (width, depth, height) mm; width runs left-right as you face the front
SIZES = {
    "sofa": (2100, 900, 850), "armchair": (850, 850, 850), "coffee_table": (1100, 600, 420),
    "tv_unit": (1800, 450, 500), "dining_table": (1600, 900, 750), "chair": (450, 500, 900),
    "bed": (1520, 2030, 1100), "nightstand": (500, 400, 550), "wardrobe": (1800, 600, 2100),
    "desk": (1200, 600, 750), "bookshelf": (900, 350, 1900), "kitchen_counter": (2400, 600, 900),
    "upper_cabinets": (2400, 350, 700), "kitchen_island": (1800, 900, 900), "fridge": (750, 700, 1800),
    "stove": (760, 650, 900), "toilet": (380, 700, 780), "vanity": (800, 500, 850), "shower": (900, 900, 2000),
    "bathtub": (1700, 750, 550), "washer": (600, 600, 850), "rug": (2000, 1400, 12), "plant": (450, 450, 1200),
    "floor_lamp": (400, 400, 1600), "side_table": (500, 500, 550),
    # Indian interiors (interior_item); sizes are typical catalogue sizes, all overridable
    "pooja_unit": (900, 450, 1800), "ceiling_fan": (1200, 1200, 450), "ac_indoor": (1000, 250, 320),
    "ac_outdoor": (850, 320, 600), "curtains": (1800, 150, 2400), "blinds": (1200, 80, 1500),
    "indian_wc": (440, 580, 60), "shoe_rack": (900, 350, 1000), "crockery_unit": (1200, 450, 2000),
    "dressing_table": (900, 450, 750), "loft": (1800, 600, 450), "swing": (1200, 600, 3000),
    "wall_panelling": (2400, 30, 2400), "kitchen_run": (2400, 600, 850),
}
# bottom of wall/ceiling-mounted pieces above the floor when no elevation is given (mm)
MOUNT = {"ac_indoor": 2200.0, "loft": 2100.0, "blinds": 900.0}
BEDS = {"single": 990, "double": 1370, "queen": 1520, "king": 1930}
FACING = {"south": 0, "-y": 0, "east": 90, "+x": 90, "north": 180, "+y": 180, "west": -90, "-x": -90}
ALIASES = {"couch": "sofa", "table": "dining_table", "sink": "vanity", "basin": "vanity", "tub": "bathtub",
           "wc": "toilet", "range": "stove", "cooker": "stove", "refrigerator": "fridge", "closet": "wardrobe",
           "counter": "kitchen_counter", "island": "kitchen_island", "lamp": "floor_lamp", "tv": "tv_unit",
           "bed_side_table": "nightstand", "dining_chair": "chair", "cupboard": "wardrobe",
           "mandir": "pooja_unit", "pooja": "pooja_unit", "fan": "ceiling_fan", "ac": "ac_indoor",
           "split_ac": "ac_indoor", "outdoor_unit": "ac_outdoor", "curtain": "curtains", "blind": "blinds",
           "squat_toilet": "indian_wc", "indian_toilet": "indian_wc", "jhula": "swing", "panelling": "wall_panelling",
           "paneling": "wall_panelling", "wall_paneling": "wall_panelling", "dresser": "dressing_table",
           "crockery": "crockery_unit", "shoe_cabinet": "shoe_rack"}


# ------------------------------------------------------------------ parts kit
class _Kit:
    """Parts in local coordinates: x across, front at -y, floor at z=0. Each part: name, shape, role (material)."""

    def __init__(self):
        self.parts = []
        self.names = {}

    def _name(self, name):
        n = self.names.get(name, 0) + 1
        self.names[name] = n
        return name if n == 1 else "%s %d" % (name, n)

    def add(self, name, shape, role, hw=False, glass=False, spec=None):
        if shape is None or shape.isNull():
            return None
        self.parts.append({"name": self._name(name), "shape": shape, "role": role, "hw": hw, "glass": glass,
                           "spec": spec})
        return shape

    def box(self, name, x0, y0, z0, w, d, h, role, round_=0.0):
        if w <= 0 or d <= 0 or h <= 0:
            return None
        b = Part.makeBox(w, d, h, Vector(x0, y0, z0))
        if round_:
            try:
                b = b.makeFillet(min(round_, w / 2.2, d / 2.2, h / 2.2), b.Edges)
            except Exception:
                pass
        return self.add(name, b, role)

    def cyl(self, name, cx, cy, z0, r, h, role, sx=1.0, sy=1.0, axis=None):
        if axis is not None:
            return self.add(name, Part.makeCylinder(r, h, Vector(cx, cy, z0), axis), role)
        c = Part.makeCylinder(r, h, Vector(0, 0, 0))
        if sx != 1.0 or sy != 1.0:
            c = c.transformGeometry(_scale(sx, sy, 1.0))
        c.translate(Vector(cx, cy, z0))
        return self.add(name, c, role)

    def cut(self, tool):
        """Cut a hole (basin, groove) into the last structural part."""
        for p in reversed(self.parts):
            if not p["hw"]:
                p["shape"] = p["shape"].cut(tool)
                return

    def screw(self, p, direction, length=30.0, dia=4.0, kind="Wood screw"):
        """Head at p on the surface, shank going along direction into the material."""
        dv = Vector(direction)
        dv.normalize()
        shank = Part.makeCylinder(dia / 2.0, length, p, dv)
        head = Part.makeCylinder(dia, dia * 0.6, p - dv * (dia * 0.6), dv)
        return self.add(kind, shank.fuse(head), "steel", hw=True, spec="%s %gx%g" % (kind, dia, length))

    def bolt(self, p, direction, length=60.0, dia=8.0, kind="Bolt"):
        dv = Vector(direction)
        dv.normalize()
        shank = Part.makeCylinder(dia / 2.0, length, p, dv)
        head = Part.makeCylinder(dia * 0.9, dia * 0.7, p - dv * (dia * 0.7), dv)
        return self.add(kind, shank.fuse(head), "steel", hw=True, spec="%s M%gx%g" % (kind, dia, length))

    def hinge(self, x, y, z):
        """Concealed cup hinge on the back of a door (y = door's back face), 35 mm cup + arm plate."""
        cup = Part.makeCylinder(17.5, 12, Vector(x, y, z), Vector(0, -1, 0))
        arm = Part.makeBox(50, 12, 16, Vector(x - 25 if x < 0 else x - 25, y, z - 8))
        return self.add("Hinge", cup.fuse(arm), "steel", hw=True, spec="Concealed hinge 35 mm")


def _scale(x, y, z):
    m = FreeCAD.Matrix()
    m.scale(x, y, z)
    return m


# ------------------------------------------------------------------ joinery helpers
def _carcass(k, label, x0, y0, z0, w, d, h, role="cabinet", doors=0, drawers=(), shelves=0, handle="metal",
             back=True, top=True):
    """A cabinet built from boards: sides, bottom, top, back, shelves, then fronts (doors/drawers) with handles,
    hinges, and the carcass screws. Front face at y0 (doors overlay it), back at y0 + d."""
    cy0 = y0 + T  # carcass behind the door thickness
    cd = d - T
    k.box("%s side left" % label, x0, cy0, z0, T, cd, h, role)
    k.box("%s side right" % label, x0 + w - T, cy0, z0, T, cd, h, role)
    k.box("%s bottom" % label, x0 + T, cy0, z0, w - 2 * T, cd, T, role)
    if top:
        k.box("%s top" % label, x0 + T, cy0, z0 + h - T, w - 2 * T, cd, T, role)
    if back:
        k.box("%s back panel" % label, x0 + T, y0 + d - 6, z0 + T, w - 2 * T, 6, h - 2 * T, "board")
    for i in range(shelves):
        z = z0 + h * (i + 1) / (shelves + 1)
        k.box("%s shelf" % label, x0 + T + 1, cy0 + 20, z, w - 2 * T - 2, cd - 30, T, role)
    for sx, dirx in ((x0, 1), (x0 + w, -1)):        # confirmat screws: sides into bottom and top
        for zz in ((z0 + T / 2, z0 + h - T / 2) if top else (z0 + T / 2,)):
            for yy in (cy0 + cd * 0.2, cy0 + cd * 0.8):
                k.screw(Vector(sx, yy, zz), Vector(dirx, 0, 0), 50, 7, "Confirmat screw")
    gap = 3.0
    ztop = z0 + h
    for dh in drawers:                                # drawers from the top down
        zb = ztop - dh
        k.box("%s drawer front" % label, x0 + gap / 2, y0, zb + gap / 2, w - gap, T, dh - gap, role)
        k.box("%s drawer box" % label, x0 + T + 15, cy0 + 2, zb + 25, w - 2 * T - 30, cd - 40, dh - 60, "board")
        k.box("%s drawer handle" % label, -60 + x0 + w / 2, y0 - 25, zb + dh / 2 - 8, 120, 25, 16, handle)
        for side in (-1, 1):
            k.add("Drawer runner", Part.makeBox(10, cd - 50, 35, Vector(
                x0 + T if side < 0 else x0 + w - T - 10, cy0 + 10, zb + 30)), "steel", hw=True,
                spec="Drawer runner %d mm" % int(cd - 50))
        ztop = zb
    if doors:
        dw = w / doors
        for i in range(doors):
            dx = x0 + i * dw
            k.box("%s door" % label, dx + gap / 2, y0, z0 + gap / 2, dw - gap, T, ztop - z0 - gap, role)
            left_hinged = (i % 2 == 0)
            hx = dx + 40 if left_hinged else dx + dw - 40
            for zz in (z0 + 100, ztop - 100):
                k.hinge(hx, y0 + T, zz)
            hxh = dx + dw - 45 if left_hinged else dx + 30
            k.box("%s door handle" % label, hxh, y0 - 25, z0 + (ztop - z0) * 0.55, 15, 25,
                  min(160.0, (ztop - z0) * 0.3), handle)


def _legs(k, x0, y0, w, d, h, inset, size, role, label="Leg", round_=False):
    for x in (x0 + inset, x0 + w - inset - size):
        for y in (y0 + inset, y0 + d - inset - size):
            if round_:
                k.cyl(label, x + size / 2, y + size / 2, 0, size / 2, h, role)
            else:
                k.box(label, x, y, 0, size, size, h, role)
            k.add("Corner bracket", Part.makeBox(size + 40, 3, 40, Vector(x - 20, y + size / 2, h - 60)), "steel",
                  hw=True, spec="Corner bracket %d mm" % int(size + 40))
            k.bolt(Vector(x + size / 2, y + size / 2, h), Vector(0, 0, -1), 60, 8, "Hanger bolt")


def _chair(k, x, y, rot, wood, seat, label="Chair"):
    sub = _Kit()
    sub.box("seat", -225, -230, 430, 450, 460, 30, wood, 4)
    sub.box("seat pad", -205, -215, 460, 410, 400, 40, seat, 15)
    sub.box("back rest", -205, 195, 600, 410, 25, 280, wood, 6)
    for i, (sx, sy) in enumerate(((-1, -1), (1, -1), (-1, 1), (1, 1))):
        hh = 900 if sy > 0 else 430
        sub.box("leg", sx * 195 - 15, sy * 200 - 15, 0, 30, 30, hh, wood)
    for sy in (-1, 1):
        sub.box("side rail", -180, sy * 200 - 10, 330, 360, 20, 60, wood)
    for sx in (-1, 1):
        sub.box("rail", sx * 195 - 10, -170, 330, 20, 340, 60, wood)
        for sy in (-1, 1):
            sub.screw(Vector(sx * 195, sy * 185, 430 + 30), Vector(0, 0, -1), 40, 5, "Wood screw")
    pl = FreeCAD.Placement(Vector(x, y, 0), FreeCAD.Rotation(Vector(0, 0, 1), rot))
    for p in sub.parts:
        k.add("%s %s" % (label, p["name"]), p["shape"].transformGeometry(pl.toMatrix()), p["role"], hw=p["hw"],
              spec=p["spec"])


def _upholstered_legs(k, w, d, h, role="metal"):
    for x in (-w / 2 + 60, w / 2 - 100):
        for y in (-d / 2 + 60, d / 2 - 100):
            k.cyl("Leg", x + 20, y + 20, 0, 20, h, role)
            k.add("Leg mounting plate", Part.makeBox(70, 70, 4, Vector(x - 15, y - 15, h)), "steel", hw=True,
                  spec="Leg mounting plate 70x70")
            for dx, dy in ((-8, -8), (48, -8), (-8, 48), (48, 48)):
                k.screw(Vector(x + dx, y + dy, h + 4), Vector(0, 0, 1), 25, 4)


# ------------------------------------------------------------------ the pieces
def build(kind, w, d, h, opts):
    k = _Kit()
    W, D = w / 2.0, d / 2.0
    if kind == "sofa":
        seats = int(opts.get("seats") or (3 if w >= 1900 else 2))
        arm, lh = 170.0, 120.0
        _upholstered_legs(k, w, d, lh, "wood")
        for nm, x, y, ww, dd in (("Frame front rail", -W, -D, w, 40), ("Frame back rail", -W, D - 40, w, 40),
                                 ("Frame side rail left", -W, -D + 40, 40, d - 80),
                                 ("Frame side rail right", W - 40, -D + 40, 40, d - 80)):
            k.box(nm, x, y, lh, ww, dd, 140, "frame")
        k.box("Seat deck", -W + 40, -D + 40, lh + 100, w - 80, d - 80, 18, "board")
        k.box("Base upholstery", -W, -D, lh, w, d, 300, "fabric", 25)
        k.box("Back frame", -W, D - 220, lh, w, 220, h - lh, "fabric", 40)
        k.box("Arm left", -W, -D, lh, arm, d, 520, "fabric", 40)
        k.box("Arm right", W - arm, -D, lh, arm, d, 520, "fabric", 40)
        sw = (w - 2 * arm) / seats
        for i in range(seats):
            x = -W + arm + i * sw
            k.box("Seat cushion", x + 8, -D + 20, lh + 300, sw - 16, d - 260, 130, "fabric2", 45)
        for i in range(seats):
            x = -W + arm + i * sw
            k.box("Back cushion", x + 20, D - 380, lh + 330, sw - 40, 160, h - lh - 400, "fabric2", 50)
        k.box("Throw pillow", -W + arm + 30, D - 520, lh + 430, 420, 140, 420, "accent", 60)
    elif kind == "armchair":
        _upholstered_legs(k, w, d, 120, "wood")
        k.box("Base upholstery", -W, -D, 120, w, d, 300, "fabric", 30)
        k.box("Back frame", -W, D - 200, 120, w, 200, h - 120, "fabric", 40)
        k.box("Arm left", -W, -D, 120, 150, d, 480, "fabric", 40)
        k.box("Arm right", W - 150, -D, 120, 150, d, 480, "fabric", 40)
        k.box("Seat cushion", -W + 160, -D + 20, 420, w - 320, d - 230, 110, "fabric2", 40)
        k.box("Back cushion", -W + 170, D - 360, 450, w - 340, 150, h - 520, "fabric2", 45)
    elif kind in ("coffee_table", "side_table", "dining_table", "desk"):
        top = 40.0 if kind != "desk" else 30.0
        k.box("Table top", -W, -D, h - top, w, d, top, "wood", 6)
        apron = 80.0
        k.box("Apron front", -W + 60, -D + 60, h - top - apron, w - 120, 20, apron, "wood")
        k.box("Apron back", -W + 60, D - 80, h - top - apron, w - 120, 20, apron, "wood")
        k.box("Apron left", -W + 60, -D + 80, h - top - apron, 20, d - 160, apron, "wood")
        k.box("Apron right", W - 80, -D + 80, h - top - apron, 20, d - 160, apron, "wood")
        _legs(k, -W, -D, w, d, h - top, 50, 60 if kind == "dining_table" else 45,
              "wood" if kind == "dining_table" else "metal")
        for x in (-W + 150, W - 150):                      # top fixed to the aprons from below
            for y in (-D + 70, D - 70):
                k.screw(Vector(x, y, h - top - 25), Vector(0, 0, 1), 30, 4, "Table-top fastener")
        if kind == "coffee_table":
            k.box("Lower shelf", -W + 60, -D + 60, 120, w - 120, d - 120, 20, "wood")
        if kind == "desk":
            _carcass(k, "Drawer unit", W - 440, -D + 30, 0, 400, d - 60, h - top - 10, drawers=(160, 160, 280))
        if kind == "dining_table":
            seats = int(opts.get("seats") or (6 if w >= 1700 else 4))
            per_side = max(1, (seats - (2 if seats >= 6 and w >= 1500 else 0)) // 2)
            n = 0
            for side in (-1, 1):
                for i in range(per_side):
                    n += 1
                    x = -W + w * (i + 0.5) / per_side
                    _chair(k, x, side * (D + 120), 180 if side > 0 else 0, "wood", "fabric2", "Chair %d" % n)
            if seats - 2 * per_side >= 2:
                _chair(k, -W - 120, 0, -90, "wood", "fabric2", "Chair %d" % (n + 1))
                _chair(k, W + 120, 0, 90, "wood", "fabric2", "Chair %d" % (n + 2))
    elif kind == "chair":
        _chair(k, 0, 0, 0, "wood", "fabric2", "Chair")
    elif kind == "tv_unit":
        _carcass(k, "Cabinet", -W, -D, 100, w, d, h - 100, doors=max(2, int(round(w / 600))))
        _legs(k, -W, -D + T, w, d - T, 100, 40, 35, "metal")
        tw = min(w * 0.8, 1450.0)
        k.box("TV stand", -120, -80, h, 240, 160, 20, "black")
        k.box("TV neck", -30, 20, h + 20, 60, 30, 80, "black")
        k.box("TV screen", -tw / 2, -10, h + 80, tw, 35, tw * 0.57, "black")
    elif kind == "bed":
        hb, rail, leg = 80.0, 30.0, 150.0
        k.box("Headboard", -W, D - hb, 0, w, hb, h, "wood", 10)
        k.box("Headboard panel", -W + 40, D - hb - 30, 380, w - 80, 30, h - 430, "fabric", 20)
        k.box("Foot rail", -W, -D, leg, w, rail, 220, "wood", 6)
        k.box("Side rail left", -W, -D + rail, leg, rail, d - hb - rail, 220, "wood", 6)
        k.box("Side rail right", W - rail, -D + rail, leg, rail, d - hb - rail, 220, "wood", 6)
        k.box("Centre beam", -25, -D + rail, leg, 50, d - hb - rail, 120, "frame")
        for x in (-W, W - 60):
            k.box("Leg", x, -D, 0, 60, 60, leg, "wood")
        k.box("Centre leg", -25, -10, 0, 50, 50, leg, "wood")
        n = max(8, int((d - hb) / 150))
        for i in range(n):
            y = -D + rail + 20 + i * (d - hb - rail - 40) / n
            k.box("Slat", -W + rail + 5, y, leg + 160, w - 2 * rail - 10, 70, 15, "frame")
        for x, y in ((-W, -D), (W, -D), (-W, D - hb), (W, D - hb)):
            k.bolt(Vector(x, y + (40 if y < 0 else -40), leg + 110), Vector(1 if x < 0 else -1, 0, 0), 120, 8,
                   "Bed bolt")
        k.box("Mattress", -W + rail + 5, -D + rail + 5, leg + 175, w - 2 * rail - 10, d - hb - rail - 10, 230,
              "white", 50)
        k.box("Duvet", -W + 10, -D + 10, leg + 260, w - 20, (d - hb) * 0.68, 170, "fabric", 40)
        pw = (w - 120) / (2 if w > 1100 else 1)
        for i in range(2 if w > 1100 else 1):
            k.box("Pillow", -W + 40 + i * (pw + 40), D - hb - 470, leg + 400, pw, 420, 140, "white", 60)
    elif kind == "nightstand":
        _carcass(k, "Nightstand", -W, -D, 60, w, d, h - 60, drawers=((h - 60) / 2, (h - 60) / 2), role="wood")
        _legs(k, -W, -D + T, w, d - T, 60, 20, 30, "wood")
        k.cyl("Lamp base", 0, 40, h, 90, 30, "metal")
        k.cyl("Lamp stem", 0, 40, h + 30, 12, 280, "metal")
        k.add("Lamp shade", Part.makeCone(170, 110, 220, Vector(0, 40, h + 250)), "shade")
    elif kind == "wardrobe":
        n = max(2, int(round(w / 500.0)))
        _carcass(k, "Wardrobe", -W, -D, 80, w, d, h - 80, doors=n, shelves=1)
        k.box("Plinth", -W + 20, -D + 40, 0, w - 40, d - 60, 80, "black")
        k.cyl("Hanging rail", -W + T, D - d / 2, h - 300, 12, w - 2 * T, "metal", axis=Vector(1, 0, 0))
    elif kind == "bookshelf":
        n = max(3, int(h / 380))
        _carcass(k, "Bookshelf", -W, -D, 0, w, d, h, role="wood", shelves=n - 1)
        for i in range(n):
            z = T + i * (h - T) / n
            x = -W + T + 10
            j = 0
            while x < W - T - 60:
                bw = 30 + (j * 37) % 35
                k.box("Book", x, -D + T + 20, z + 2, bw, d - T - 50, 200 + (j * 53) % 90,
                      ("accent", "navy", "mustard", "forest", "cream", "maroon")[j % 6])
                x += bw + 4
                j += 1
    elif kind in ("kitchen_counter", "kitchen_island"):
        top = 40.0
        k.box("Plinth", -W + 10, -D + 60, 0, w - 20, d - 70, 100, "black")
        mods = max(1, int(round(w / 600.0)))
        mw = w / mods
        sink = str(opts.get("sink", "0")).lower() in ("1", "true", "yes")
        hob = str(opts.get("stove", "0")).lower() in ("1", "true", "yes")
        sx = -W + w * (0.3 if hob else 0.5)
        hx = -W + w * 0.72
        for i in range(mods):
            x0 = -W + i * mw
            mid = x0 + mw / 2
            drawers = (150, 250, 360) if (hob and abs(mid - hx) < mw / 2) else ()
            _carcass(k, "Base unit %d" % (i + 1), x0, -D, 100, mw, d, h - 100 - top,
                     doors=0 if drawers else (2 if mw > 700 else 1), drawers=drawers, shelves=0 if drawers else 1,
                     top=False)
        k.box("Worktop", -W, -D - 20, h - top, w, d + 20, top, "counter", 3)
        if sink:
            hole = Part.makeBox(520, 400, top + 2, Vector(sx - 260, -D + 70, h - top - 1))
            k.cut(hole)
            bowl = Part.makeBox(500, 380, 200, Vector(sx - 250, -D + 80, h - 200)).cut(
                Part.makeBox(480, 360, 190, Vector(sx - 240, -D + 90, h - 190)))
            k.add("Sink bowl", bowl, "metal")
            k.add("Sink waste", Part.makeCylinder(30, 40, Vector(sx, -D + 270, h - 240)), "steel", hw=True,
                  spec="Sink waste 90 mm")
            k.cyl("Tap body", sx, D - 90, h, 25, 300, "metal")
            k.box("Tap spout", sx - 15, D - 280, h + 270, 30, 200, 30, "metal")
            k.add("Tap lever", Part.makeBox(15, 70, 12, Vector(sx + 25, D - 110, h + 200)), "metal")
        if hob:
            k.box("Cooktop glass", hx - 300, -D + 60, h, 600, 520, 6, "black")
            for j, (dx, dy, r) in enumerate(((-150, -110, 85), (150, -110, 70), (-150, 130, 70), (150, 130, 95))):
                k.cyl("Burner ring", hx + dx, dy, h + 6, r, 2, "burner")
            k.box("Oven door glass", hx - 280, -D - 3, 160, 560, 4, 400, "black")
        if kind == "kitchen_island":
            k.box("Breakfast bar", -W, -D - 300, h - top, w, 300, top, "counter", 3)
            n = max(2, int(w / 650))
            for i in range(n):
                x = -W + w * (i + 0.5) / n
                k.cyl("Stool base", x, -D - 340, 0, 160, 25, "metal")
                k.cyl("Stool column", x, -D - 340, 25, 25, 600, "metal")
                k.cyl("Stool seat", x, -D - 340, 625, 190, 50, "fabric")
        if str(opts.get("uppers", "0")).lower() in ("1", "true", "yes"):
            un = max(1, int(round(w / 600.0)))
            for i in range(un):
                _carcass(k, "Wall unit %d" % (i + 1), -W + i * w / un, D - 350, 1450, w / un, 350, 700,
                         doors=1 if w / un < 700 else 2, shelves=1)
                k.add("Wall hanging bracket", Part.makeBox(60, 15, 60, Vector(-W + i * w / un + 30, D - 15, 2080)),
                      "steel", hw=True, spec="Cabinet hanging bracket")
    elif kind == "upper_cabinets":
        un = max(1, int(round(w / 600.0)))
        for i in range(un):
            _carcass(k, "Wall unit %d" % (i + 1), -W + i * w / un, -D, 0, w / un, d, h,
                     doors=1 if w / un < 700 else 2, shelves=1)
    elif kind == "fridge":
        k.box("Body", -W, -D + 60, 0, w, d - 60, h, "metal", 10)
        k.box("Freezer door", -W, -D, 0, w, 60, h * 0.36, "metal", 8)
        k.box("Fridge door", -W, -D, h * 0.37, w, 60, h * 0.63, "metal", 8)
        for z0, z1 in ((h * 0.45, h * 0.9), (h * 0.08, h * 0.3)):
            k.box("Door handle", W - 90, -D - 40, z0, 25, 40, z1 - z0, "black", 6)
        for z in (40, h * 0.36 - 40, h * 0.37 + 40, h - 40):
            k.add("Door hinge", Part.makeBox(30, 20, 20, Vector(-W - 5, -D + 40, z)), "steel", hw=True,
                  spec="Appliance door hinge")
    elif kind == "stove":
        k.box("Body", -W, -D + 20, 0, w, d - 20, h - 20, "metal", 4)
        k.box("Oven door", -W + 30, -D, 110, w - 60, 20, 500, "metal", 4)
        k.box("Oven window", -W + 90, -D - 2, 220, w - 180, 4, 280, "black")
        k.box("Oven handle", -W + 80, -D - 40, 560, w - 160, 25, 20, "metal", 6)
        k.box("Cooktop", -W, -D, h - 20, w, d, 20, "black")
        for dx, dy, r in ((-180, -140, 90), (180, -140, 75), (-180, 140, 75), (180, 140, 100)):
            k.cyl("Burner", dx, dy, h, r, 4, "burner")
        k.box("Control panel", -W, D - 60, h, w, 60, 120, "metal")
        for i in range(4):
            k.cyl("Knob", -W + 120 + i * (w - 240) / 3, -D - 15, h - 70, 20, 15, "black", axis=Vector(0, -1, 0))
    elif kind == "toilet":
        k.box("Cistern", -W + 10, D - 190, 400, w - 20, 190, 360, "ceramic", 30)
        k.box("Cistern lid", -W + 5, D - 195, 760, w - 10, 200, 20, "ceramic", 8)
        k.cyl("Pedestal", 0, -D + 250, 0, 120, 380, "ceramic", 1.0, 1.4)
        bowl = Part.makeCylinder(185, 380, Vector(0, 0, 0)).transformGeometry(_scale(1.0, 1.35, 1.0))
        inner = Part.makeCylinder(150, 300, Vector(0, 0, 0)).transformGeometry(_scale(1.0, 1.35, 1.0))
        bowl.translate(Vector(0, -D + 280, 0))
        inner.translate(Vector(0, -D + 280, 120))
        k.add("Bowl", bowl.cut(inner), "ceramic")
        ring = Part.makeCylinder(190, 25, Vector(0, 0, 0)).transformGeometry(_scale(1.0, 1.35, 1.0)).cut(
            Part.makeCylinder(130, 25, Vector(0, 0, 0)).transformGeometry(_scale(1.0, 1.35, 1.0)))
        ring.translate(Vector(0, -D + 280, 380))
        k.add("Seat", ring, "white")
        k.box("Flush button", -30, D - 120, 780, 60, 40, 15, "metal")
        for x in (-110, 110):
            k.bolt(Vector(x, -D + 330, 20), Vector(0, 0, -1), 80, 8, "Floor fixing bolt")
        k.add("Seat hinge", Part.makeBox(60, 30, 15, Vector(-80, D - 250, 395)), "steel", hw=True,
              spec="Toilet seat hinge")
        k.add("Seat hinge", Part.makeBox(60, 30, 15, Vector(20, D - 250, 395)), "steel", hw=True,
              spec="Toilet seat hinge")
    elif kind == "vanity":
        _carcass(k, "Vanity", -W, -D + 20, 150, w, d - 20, h - 190, doors=2)
        k.box("Counter", -W, -D, h - 40, w, d, 40, "counter", 4)
        basin = Part.makeSphere(220).transformGeometry(_scale(1.0, 0.75, 0.6))
        basin.translate(Vector(0, -40, h))
        k.cut(basin)
        k.add("Basin waste", Part.makeCylinder(20, 60, Vector(0, -40, h - 180)), "steel", hw=True,
              spec="Basin waste 32 mm")
        k.cyl("Tap body", 0, D - 70, h, 22, 220, "metal")
        k.box("Tap spout", -12, D - 220, h + 190, 24, 150, 24, "metal")
        k.box("Mirror", -W + 60, D - 30, h + 250, w - 120, 20, 750, "mirror", 10)
        for x in (-W + 100, W - 100):
            for z in (h + 280, h + 970):
                k.screw(Vector(x, D - 30, z), Vector(0, 1, 0), 40, 5, "Mirror screw")
        for x in (-W + 60, W - 60):
            k.screw(Vector(x, D - 25, h - 120), Vector(0, 1, 0), 60, 6, "Wall fixing screw")
    elif kind == "shower":
        k.box("Shower tray", -W, -D, 0, w, d, 60, "ceramic", 10)
        k.cyl("Drain grate", 0, 0, 60, 45, 2, "metal")
        k.cyl("Riser rail", 0, D - 60, 60, 14, h - 160, "metal")
        k.cyl("Rain head", 0, D - 260, h - 140, 120, 15, "metal")
        k.box("Head arm", -7, D - 260, h - 125, 14, 200, 14, "metal")
        k.cyl("Mixer", 0, D - 40, 1000, 40, 40, "metal", axis=Vector(0, -1, 0))
        k.add("Glass front", Part.makeBox(w, 10, h - 60, Vector(-W, -D, 60)), "glass", glass=True)
        k.add("Glass side", Part.makeBox(10, d - 10, h - 60, Vector(-W, -D + 10, 60)), "glass", glass=True)
        for z in (300, h - 300):
            k.add("Glass clamp", Part.makeBox(40, 30, 50, Vector(-W - 15, D - 40, z)), "steel", hw=True,
                  spec="Glass clamp")
            k.add("Door hinge", Part.makeBox(50, 30, 60, Vector(W - 70, -D - 10, z)), "steel", hw=True,
                  spec="Glass door hinge")
    elif kind == "bathtub":
        tub = Part.makeBox(w, d, h, Vector(-W, -D, 0))
        try:
            tub = tub.makeFillet(30, tub.Edges)
        except Exception:
            pass
        inner = Part.makeBox(w - 160, d - 160, h, Vector(-W + 80, -D + 80, 100))
        try:
            inner = inner.makeFillet(70, inner.Edges)
        except Exception:
            pass
        k.add("Bathtub", tub.cut(inner), "ceramic")
        k.cyl("Tap body", W - 140, 0, h, 20, 160, "metal")
        k.box("Tap spout", W - 150, -12, h + 130, 160, 24, 24, "metal")
        k.add("Waste and overflow", Part.makeCylinder(25, 40, Vector(W - 200, 0, 60)), "steel", hw=True,
              spec="Bath waste and overflow")
        for x in (-W + 100, W - 100):
            for y in (-D + 100, D - 100):
                k.add("Adjustable foot", Part.makeCylinder(20, 30, Vector(x, y, -30)), "steel", hw=True,
                      spec="Bath adjustable foot")
    elif kind == "washer":
        k.box("Body", -W, -D, 0, w, d, h, "ceramic", 15)
        k.add("Door ring", Part.makeCylinder(220, 30, Vector(0, -D, h * 0.45), Vector(0, -1, 0)), "metal")
        k.add("Door glass", Part.makeCylinder(180, 32, Vector(0, -D, h * 0.45), Vector(0, -1, 0)), "black")
        k.box("Control panel", -W + 40, -D - 5, h - 130, w - 80, 5, 90, "black")
        for x in (-W + 50, W - 90):
            for y in (-D + 50, D - 90):
                k.add("Adjustable foot", Part.makeCylinder(20, 15, Vector(x + 20, y + 20, -15)), "steel", hw=True,
                      spec="Appliance foot")
    elif kind == "rug":
        k.box("Rug", -W, -D, 0, w, d, h, "rug", 3)
    elif kind == "plant":
        k.add("Pot", Part.makeCone(150, 190, 380, Vector(0, 0, 0)).cut(
            Part.makeCone(130, 170, 380, Vector(0, 0, 20))), "pot")
        k.cyl("Soil", 0, 0, 340, 170, 20, "soil")
        k.cyl("Stem", 0, 0, 360, 15, h * 0.35, "wood")
        for i, (dx, dy, dz, r) in enumerate(((0, 0, 0.72, 0.34), (-0.18, 0.1, 0.62, 0.24), (0.2, -0.08, 0.6, 0.25),
                                            (0.05, 0.2, 0.86, 0.22), (-0.06, -0.22, 0.8, 0.2))):
            s = Part.makeSphere(w * r)
            s.translate(Vector(w * dx, w * dy, h * dz))
            k.add("Foliage", s, "leaf" if i % 2 == 0 else "leaf2")
    elif kind == "floor_lamp":
        k.cyl("Base", 0, 0, 0, w * 0.4, 25, "metal")
        k.cyl("Pole", 0, 0, 25, 14, h - 380, "metal")
        k.add("Bulb", Part.makeSphere(40, Vector(0, 0, h - 220)), "glow")
        k.add("Shade", Part.makeCone(w / 2, w * 0.33, 380, Vector(0, 0, h - 380)).cut(
            Part.makeCone(w / 2 - 3, w * 0.33 - 3, 380, Vector(0, 0, h - 380))), "shade")
        k.add("Shade fitter", Part.makeCylinder(30, 10, Vector(0, 0, h - 200)), "steel", hw=True,
              spec="Lamp shade fitter E27")
    elif kind in INDIAN:
        INDIAN[kind](k, w, d, h, opts)
    else:
        raise ToolFailed("unknown furniture %r" % kind, "one of " + ", ".join(sorted(SIZES)))
    return k


def _pooja(k, w, d, h, opts):
    W, D = w / 2.0, d / 2.0
    bh = min(750.0, h * 0.4)
    _carcass(k, "Base", -W, -D, 0, w, d, bh, role="wood", drawers=(bh / 3.0,), doors=2)
    sh = h - bh - 250
    k.box("Shrine back", -W, D - T, bh, w, T, sh, "wood")
    k.box("Shrine side left", -W, -D + 60, bh, T, d - 60, sh, "wood")
    k.box("Shrine side right", W - T, -D + 60, bh, T, d - 60, sh, "wood")
    k.box("Altar step", -W + T, -D + 80, bh, w - 2 * T, d - 100, 80, "accent")
    n = max(3, int((w - 2 * T) / 120))
    for i in range(1, n):
        k.box("Jaali bar", -W + T + i * (w - 2 * T) / n - 6, D - T - 12, bh + 80, 12, 12, sh - 80, "mustard")
    for j in range(1, max(3, int(sh / 150))):
        k.box("Jaali bar", -W + T, D - T - 12, bh + 80 + j * 150, w - 2 * T, 12, 12, "mustard")
    k.box("Canopy", -W - 30, -D, h - 250, w + 60, d, 120, "wood", 6)
    k.add("Shikhara", Part.makeCone(min(w, d) * 0.35, 20, 130, Vector(0, 0, h - 130)), "mustard")
    for x in (-W + 120, W - 120):
        k.add("Bell", Part.makeCone(40, 12, 70, Vector(x, -D + 120, h - 250 - 110)), "metal")
        k.cyl("Bell chain", x, -D + 120, h - 250 - 40, 3, 40, "metal")
    k.screw(Vector(-W + 60, D, bh + sh / 2), Vector(0, 1, 0), 60, 6, "Wall fixing screw")
    k.screw(Vector(W - 60, D, bh + sh / 2), Vector(0, 1, 0), 60, 6, "Wall fixing screw")


def _fan(k, w, d, h, opts):
    r = w / 2.0
    k.cyl("Ceiling canopy", 0, 0, h - 60, 50, 60, "white")
    k.cyl("Downrod", 0, 0, 160, 12, h - 220, "white")
    k.cyl("Motor housing", 0, 0, 60, 110, 100, "white")
    k.cyl("Bottom cap", 0, 0, 20, 70, 40, "white")
    for i in range(3):
        b = Part.makeBox(r - 100, 110, 8, Vector(100, -55, 120))
        b.rotate(Vector(0, 0, 0), Vector(0, 0, 1), i * 120.0)
        k.add("Blade", b, "white")
        br = Part.makeBox(90, 40, 6, Vector(90, -20, 128))
        br.rotate(Vector(0, 0, 0), Vector(0, 0, 1), i * 120.0)
        k.add("Blade bracket", br, "steel", hw=True, spec="Fan blade bracket")
    k.add("Ceiling hook", Part.makeCylinder(6, 60, Vector(0, 0, h)), "steel", hw=True, spec="Fan hook rod 12 mm")


def _ac_in(k, w, d, h, opts):
    W, D = w / 2.0, d / 2.0
    k.box("Body", -W, -D, 0, w, d, h, "white", 20)
    k.box("Air outlet", -W + 60, -D - 2, 30, w - 120, 4, 50, "black")
    k.box("Louvre", -W + 70, -D - 30, 40, w - 140, 30, 10, "white")
    k.box("Display", W - 200, -D - 3, h - 120, 80, 3, 25, "black")
    k.add("Mounting plate", Part.makeBox(w - 200, 4, h - 80, Vector(-W + 100, D, 40)), "steel", hw=True,
          spec="AC mounting plate")
    for x in (-W + 150, W - 150):
        k.screw(Vector(x, D + 4, h / 2.0), Vector(0, 1, 0), 50, 6, "Wall anchor screw")
    k.cyl("Refrigerant pipe stub", -W + 80, D, 60, 9, 150, "metal", axis=Vector(0, 1, 0))


def _ac_out(k, w, d, h, opts):
    W, D = w / 2.0, d / 2.0
    k.box("Body", -W, -D, 0, w, d, h, "white", 8)
    k.add("Fan grille", Part.makeCylinder(min(w * 0.3, h * 0.42), 10, Vector(-W + w * 0.38, -D, h / 2.0),
                                          Vector(0, -1, 0)), "black")
    k.box("Side cover", W - 160, -D - 5, 60, 140, 5, h - 120, "white")
    for x in (-W + 60, W - 100):
        k.add("Wall bracket", Part.makeBox(40, d + 200, 40, Vector(x, -D, -40)), "steel", hw=True,
              spec="AC outdoor unit bracket")
        k.add("Anti-vibration pad", Part.makeBox(60, 60, 10, Vector(x - 10, -D + 60, -10)), "black", hw=True,
              spec="Rubber pad 60x60")


def _curtains(k, w, d, h, opts):
    W, D = w / 2.0, d / 2.0
    k.cyl("Curtain rod", -W - 50, D - 40, h - 40, 14, w + 100, "metal", axis=Vector(1, 0, 0))
    for x in (-W - 60, W + 60):
        k.add("Finial", Part.makeSphere(30, Vector(x, D - 40, h - 40)), "metal")
        k.add("Rod bracket", Part.makeBox(20, 60, 40, Vector(x - 10, D - 60, h - 60)), "steel", hw=True,
              spec="Curtain rod bracket")
    pw = w * 0.55
    for side in (-1, 1):
        x0 = -W if side < 0 else W - pw
        n = max(4, int(pw / 110))
        for i in range(n):
            k.box("Curtain pleat", x0 + i * pw / n, -D + (10 if i % 2 else 50), 20, pw / n + 2, 40, h - 90, "fabric")


def _blinds(k, w, d, h, opts):
    W, D = w / 2.0, d / 2.0
    k.box("Roller head", -W, -D, h - 70, w, d, 70, "white", 10)
    k.box("Blind sheet", -W + 15, -D + 20, 40, w - 30, 3, h - 110, "fabric")
    k.box("Bottom bar", -W + 15, -D + 15, 20, w - 30, 15, 25, "metal")
    for x in (-W + 30, W - 50):
        k.add("Blind bracket", Part.makeBox(20, d, 70, Vector(x, -D, h - 70)), "steel", hw=True, spec="Blind bracket")


def _indian_wc(k, w, d, h, opts):
    W, D = w / 2.0, d / 2.0
    pan = Part.makeBox(w, d, h, Vector(-W, -D, 0))
    bowl = Part.makeSphere(1.0).transformGeometry(_scale(W * 0.6, D * 0.55, h * 1.6))
    bowl.translate(Vector(0, D * 0.15, h))
    k.add("Pan", pan.cut(bowl), "ceramic")
    for x in (-W * 0.55, W * 0.55):
        k.box("Footrest", x - 50, -D + 30, h, 100, 230, 15, "ceramic", 5)
    k.add("Trap outlet", Part.makeCylinder(50, 40, Vector(0, D - 80, -40)), "steel", hw=True, spec="P-trap 100 mm")


def _shoe_rack(k, w, d, h, opts):
    W, D = w / 2.0, d / 2.0
    _carcass(k, "Shoe rack", -W, -D, 80, w, d, h - 80, doors=max(1, int(round(w / 450.0))), shelves=3, role="wood")
    k.box("Plinth", -W + 20, -D + 40, 0, w - 40, d - 60, 80, "black")


def _crockery(k, w, d, h, opts):
    W, D = w / 2.0, d / 2.0
    bh = 850.0
    _carcass(k, "Base", -W, -D, 80, w, d, bh - 80, doors=2, drawers=(160,), role="wood")
    k.box("Plinth", -W + 20, -D + 40, 0, w - 40, d - 60, 80, "black")
    k.box("Counter top", -W, -D, bh, w, d, 25, "wood", 3)
    uz, ud = bh + 400, min(350.0, d)
    _carcass(k, "Display", -W, D - ud, uz, w, ud, h - uz, shelves=2, role="wood")
    for i in range(2):
        k.add("Glass shutter", Part.makeBox(w / 2.0 - 6, 6, h - uz - 6, Vector(-W + 3 + i * w / 2.0, D - ud - 8,
                                                                               uz + 3)), "glass", glass=True)


def _dresser(k, w, d, h, opts):
    W, D = w / 2.0, d / 2.0
    _carcass(k, "Drawer unit", W - 450, -D, 60, 450, d, h - 85, drawers=((h - 85) / 3.0,) * 3, role="wood")
    k.box("Top", -W, -D, h - 25, w, d, 25, "wood", 3)
    k.box("Leg", -W + 20, -D + 20, 0, 40, 40, h - 25, "wood")
    k.box("Leg", -W + 20, D - 60, 0, 40, 40, h - 25, "wood")
    k.box("Mirror", -W + 80, D - 25, h + 50, w - 160, 20, 900, "mirror", 10)
    for x in (-W + 120, W - 120):
        k.screw(Vector(x, D - 5, h + 500), Vector(0, 1, 0), 40, 5, "Mirror screw")
    k.cyl("Stool seat", -W + 260, -D - 300, 420, 180, 50, "fabric")
    k.cyl("Stool column", -W + 260, -D - 300, 0, 30, 420, "metal")


def _loft(k, w, d, h, opts):
    W, D = w / 2.0, d / 2.0
    _carcass(k, "Loft", -W, -D, 0, w, d, h, doors=max(2, int(round(w / 450.0))), role="cabinet")
    for x in (-W + 100, W - 100):
        k.screw(Vector(x, D, h / 2.0), Vector(0, 1, 0), 75, 6, "Wall fixing screw")


def _swing(k, w, d, h, opts):
    W, D = w / 2.0, d / 2.0
    seat = 450.0
    k.box("Swing seat", -W, -D, seat, w, d, 50, "wood", 6)
    k.box("Back rail", -W, D - 40, seat + 50, w, 40, 300, "wood", 6)
    for x in (-W + 60, W - 60):
        for y in (-D + 60, D - 60):
            k.cyl("Chain", x, y, seat + 50, 6, h - seat - 50, "metal")
            k.add("Ceiling hook", Part.makeCylinder(8, 80, Vector(x, y, h)), "steel", hw=True, spec="Swing hook M16")
            k.add("Shackle", Part.makeBox(30, 20, 40, Vector(x - 15, y - 10, seat + 50)), "steel", hw=True,
                  spec="Shackle 10 mm")


def _panelling(k, w, d, h, opts):
    W, D = w / 2.0, d / 2.0
    k.box("Backing ply", -W, D - 12, 0, w, 12, h, "board")
    n = max(1, int(w / 160.0))
    sw = w / n
    for i in range(n):
        k.box("Panel strip", -W + i * sw + 5, -D, 0, sw - 10, d - 12, h, "wood")
    k.screw(Vector(-W + 50, -D, h / 2.0), Vector(0, 1, 0), 40, 4, "Panel pin")


def _kitchen_run(k, w, d, h, opts):
    """A modular kitchen counter run: tall unit, base units, worktop, sink, hob, chimney, wall units, loft, garage."""
    W, D = w / 2.0, d / 2.0
    top = 40.0

    def on(key):
        return str(opts.get(key) or "0").strip().lower() in ("1", "true", "yes", "on")
    ceil = float(opts.get("ceiling") or (h + 1900.0))
    tall = str(opts.get("tall") or "").strip().lower()
    x0, x1 = -W, W
    if tall in ("left", "right") and w >= 1500:
        tx = -W if tall == "left" else W - 600.0
        _carcass(k, "Tall unit", tx, -D, 100, 600.0, d, 2100.0 - 100, doors=1, shelves=4)
        k.box("Tall unit plinth", tx + 10, -D + 60, 0, 580.0, d - 70, 100, "black")
        if tall == "left":
            x0 += 600.0
        else:
            x1 -= 600.0
    run = x1 - x0
    k.box("Plinth", x0 + 10, -D + 60, 0, run - 20, d - 70, 100, "black")
    mods = max(1, int(round(run / 600.0)))
    mw = run / mods
    hob, sink = on("stove"), on("sink")
    hi = min(mods - 1, int(mods * 0.7)) if hob else -1
    si = int(mods * 0.2) if sink else -1
    if sink and si == hi:
        si = hi - 1 if hi > 0 else -1
    ch = h - 100 - top
    for i in range(mods):
        bx = x0 + i * mw
        drawers = (150.0, 250.0, ch - 400.0) if i == hi and ch > 500 else ()
        _carcass(k, "Base unit %d" % (i + 1), bx, -D, 100, mw, d, ch, doors=0 if drawers else (2 if mw > 700 else 1),
                 drawers=drawers, shelves=0 if drawers else 1, top=False)
    k.box("Worktop", x0, -D - 20, h - top, run, d + 20, top, "counter", 3)
    if si >= 0:
        sx = x0 + (si + 0.5) * mw
        k.cut(Part.makeBox(520, 400, top + 2, Vector(sx - 260, -D + 70, h - top - 1)))
        k.add("Sink bowl", Part.makeBox(500, 380, 200, Vector(sx - 250, -D + 80, h - 200)).cut(
            Part.makeBox(480, 360, 190, Vector(sx - 240, -D + 90, h - 190))), "metal")
        k.add("Sink waste", Part.makeCylinder(30, 40, Vector(sx, -D + 270, h - 240)), "steel", hw=True,
              spec="Sink waste 90 mm")
        k.cyl("Tap body", sx, D - 90, h, 25, 300, "metal")
    hx = x0 + (hi + 0.5) * mw if hi >= 0 else None
    if hx is not None:
        k.box("Hob glass", hx - 300, -D + 60, h, 600, 520, 6, "black")
        for dx, dy, r in ((-150, -110, 85), (150, -110, 70), (-150, 130, 70), (150, 130, 95)):
            k.cyl("Burner ring", hx + dx, dy, h + 6, r, 2, "burner")
        if on("chimney"):
            k.box("Chimney hood", hx - 450, D - 500, h + 700, 900, 500, 120, "metal", 6)
            k.box("Chimney duct", hx - 150, D - 300, h + 820, 300, 250, max(100.0, ceil - h - 820), "metal")
    utop = h + 600.0
    if on("uppers"):
        zones = [(x0, x1)]
        if hx is not None and on("chimney"):
            zones = [(x0, hx - 450), (hx + 450, x1)]
        n = 0
        for a, b in zones:
            if b - a < 300:
                continue
            un = max(1, int(round((b - a) / 600.0)))
            for i in range(un):
                n += 1
                _carcass(k, "Wall unit %d" % n, a + i * (b - a) / un, D - 350, utop, (b - a) / un, 350, 700,
                         doors=1 if (b - a) / un < 700 else 2, shelves=1)
        utop += 700.0
    if on("loft"):
        lz = max(2100.0, utop)
        lh = min(900.0, ceil - lz)
        if lh >= 250:
            _carcass(k, "Loft", -W, D - 350, lz, w, 350, lh, doors=max(2, int(round(w / 450.0))))
    if on("garage") and run >= 1800:
        gx = x1 - 600.0 if tall != "right" else x0
        _carcass(k, "Appliance garage", gx, D - 380, h, 600.0, 380, 450, doors=1, shelves=0)


INDIAN = {"pooja_unit": _pooja, "ceiling_fan": _fan, "ac_indoor": _ac_in, "ac_outdoor": _ac_out,
          "curtains": _curtains, "blinds": _blinds, "indian_wc": _indian_wc, "shoe_rack": _shoe_rack,
          "crockery_unit": _crockery, "dressing_table": _dresser, "loft": _loft, "swing": _swing,
          "wall_panelling": _panelling, "kitchen_run": _kitchen_run}


# ------------------------------------------------------------------ colours / materials
def materials(d, color=None, accent=None):
    """role -> (colour rgb, material name)."""
    def pal(role, fb):
        return finish.role_name(d, role, fb)
    names = {
        "fabric": color or pal("fabric", "greige"), "wood": pal("wood", "oak"), "cabinet": color or pal("cabinet", "white"),
        "counter": pal("counter", "quartz"), "metal": pal("metal", "stainless"), "rug": color or pal("rug", "linen"),
        "accent": accent or pal("accent", "terracotta"), "pot": pal("accent", "terracotta"),
        "black": "black", "white": "white", "ceramic": "ceramic", "mirror": "#cfe0e8", "burner": "#555555",
        "shade": "#f3ead8", "soil": "soil", "leaf": "leaf", "leaf2": "#6b9a4b", "glass": "glass", "steel": "chrome",
        "glow": "#fff1c9", "frame": "pine", "board": "#d9cdb4", "navy": "navy", "mustard": "mustard",
        "forest": "forest", "cream": "cream", "maroon": "maroon",
    }
    mat = {k: (finish.rgb(v) if v in finish.COLORS or str(v).startswith("#") or "," in str(v) else finish.rgb("oak"), v)
           for k, v in names.items()}
    fab = mat["fabric"][0]
    mat["fabric2"] = (accent and finish.rgb(accent)) or tuple(min(1.0, x * 1.08 + 0.02) for x in fab), \
        (accent or names["fabric"])
    mat["frame"] = (finish.rgb("#d8b47a"), "pine (structural)")
    mat["board"] = (finish.rgb("#d9cdb4"), "hardboard / plywood")
    mat["steel"] = (finish.rgb("chrome"), "zinc-plated steel")
    return mat


def _rot(facing):
    if facing is None:
        return 0.0
    f = str(facing).strip().lower()
    if f in FACING:
        return float(FACING[f])
    try:
        return units.angle(f)
    except Exception:
        raise ToolFailed("facing must be north/south/east/west or an angle", "the way the FRONT faces, "
                         "e.g. a sofa against the north wall faces south")


def _dims(sh):
    try:
        bb = sh.optimalBoundingBox()
    except Exception:
        bb = sh.BoundBox
    return bb


# ------------------------------------------------------------------ the tool
@tool("furniture", "Furniture or fixture, built as an assembly of named parts with hardware: kind (sofa, bed, "
      "dining_table, kitchen_counter, toilet, vanity, shower, bathtub, wardrobe ... see help); room + against=<wall> "
      "(+ along) or at='x,y' + facing; width/depth/height, size (beds), seats, sink/stove/uppers, color, accent; "
      "plan_only=1 draws its 2D plan symbol for the furniture plan")
def furniture(kind, at=None, facing=None, room=None, against=None, along=None, width=None, depth=None, height=None,
              size=None, seats=None, sink=None, stove=None, uppers=None, color=None, accent=None, elevation=None,
              name=None, plan_only=False):
    d = _doc()
    args = {k: v for k, v in dict(kind=kind, at=at, facing=facing, room=room, against=against, along=along,
                                  width=width, depth=depth, height=height, size=size, seats=seats, sink=sink,
                                  stove=stove, uppers=uppers, color=color, accent=accent, elevation=elevation,
                                  name=name).items() if v is not None}
    kind = str(kind).strip().lower().replace(" ", "_").replace("-", "_")
    kind = ALIASES.get(kind, kind)
    if kind not in SIZES:
        raise ToolFailed("unknown furniture %r" % kind, "one of " + ", ".join(sorted(SIZES)))
    for v in (color, accent):
        if v:
            finish.rgb(v)
    w, dp, h = SIZES[kind]
    if kind == "bed" and size:
        if str(size).lower() not in BEDS:
            raise ToolFailed("bed size must be one of " + ", ".join(BEDS))
        w = BEDS[str(size).lower()]
        dp = 1900 if w < 1500 else 2030
    w = units.length(width) if width is not None else w
    dp = units.length(depth) if depth is not None else dp
    h = units.length(height) if height is not None else h
    if min(w, dp, h) <= 0:
        raise ToolFailed("width, depth and height must be above 0")
    rname, rpts, rz, _rh = None, None, 0.0, None
    if room is not None:
        rname, (rpts, rz, _rh) = finish._room(d, room)
        rz, _rh = _room_level_z(d, rname, rz, _rh)
    if kind == "swing" and height is None:
        h = _rh or h
    if against is not None:
        side = str(against).strip().lower()
        if side not in finish.SIDES or rpts is None:
            raise ToolFailed("against needs room=<name> and north/south/east/west",
                             "e.g. furniture kind=sofa room=Living against=north along=2m")
        facing = {"north": "south", "south": "north", "east": "west", "west": "east"}[side]
        xs, ys = [q.x for q in rpts], [q.y for q in rpts]
        a = units.length(along) if along is not None else None
        gap = 15.0 if kind not in ("rug",) else 300.0
        if side in ("north", "south"):
            x = min(xs) + a if a is not None else (min(xs) + max(xs)) / 2
            y = max(ys) - dp / 2 - gap if side == "north" else min(ys) + dp / 2 + gap
        else:
            y = min(ys) + a if a is not None else (min(ys) + max(ys)) / 2
            x = max(xs) - dp / 2 - gap if side == "east" else min(xs) + dp / 2 + gap
        p = Vector(x, y, 0)
    elif at is None:
        if rpts is None:
            raise ToolFailed("give at='x,y' (the centre), or room=<name> with against=<side>")
        c = Part.Face(Part.makePolygon(rpts + [rpts[0]])).CenterOfMass
        p = Vector(c.x, c.y, 0)
    else:
        p = units.point(at)
    facing = facing or "south"
    z = units.length(elevation) if elevation is not None else _floor_top(d, rname, rz or 0.0)
    if kind == "upper_cabinets" and elevation is None:
        z += 1450.0
    if elevation is None and kind in MOUNT:
        z += MOUNT[kind]
    if elevation is None and kind == "ceiling_fan":
        z += (_rh or units.length(units.default("3000mm", "10ft"))) - h
    rot = _rot(facing)
    opts = {"seats": seats, "sink": sink if sink is not None else ("1" if kind == "kitchen_counter" else "0"),
            "stove": stove if stove is not None else ("1" if kind == "kitchen_counter" and w >= 1800 else "0"),
            "uppers": uppers}
    kit = build(kind, w, dp, h, opts)
    pl = FreeCAD.Placement(Vector(p.x, p.y, z), FreeCAD.Rotation(Vector(0, 0, 1), rot))
    if plan_only and str(plan_only).lower() not in ("0", "false", "no"):
        res = _plan_symbol(d, kind, kit, pl, args, name, rname, w, dp, facing)
        _relabel(d, pl.Base)
        return res
    mat = materials(d, color, accent)
    asm, lbl, kids = make_assembly(d, kind, kit, pl, name, args, mat, "%s x %s x %s" % (fl(w), fl(dp), fl(h)),
                                   "Furniture")
    if against is not None:
        _clear_wall(d, asm, {"north": Vector(0, -1, 0), "south": Vector(0, 1, 0), "east": Vector(-1, 0, 0),
                             "west": Vector(1, 0, 0)}[str(against).strip().lower()])
    for sym in _symbols_for(d, lbl):
        sym.AIBuilt = True
    warn = _clashes(d, asm)
    where = (" in %s" % rname) if rname else ""
    if rpts is not None:
        bb = _dims(world(asm, hardware=False))
        corners = [Vector(bb.XMin, bb.YMin, 0), Vector(bb.XMax, bb.YMin, 0), Vector(bb.XMax, bb.YMax, 0),
                   Vector(bb.XMin, bb.YMax, 0)]
        if not all(finish.inside(rpts, q) for q in _shrink(corners, 5.0)):
            warn.append("it reaches outside %s" % rname)
    nhw = sum(1 for o in kids if o.AIHardware)
    s = "%s %s: %s x %s x %s at (%s, %s)%s facing %s; %d parts + %d fixings" % (
        kind.replace("_", " ").capitalize(), lbl, fl(w), fl(dp), fl(h), fl(asm.Placement.Base.x),
        fl(asm.Placement.Base.y), where, facing, len(kids) - nhw, nhw)
    if warn:
        s += ". CHECK: " + "; ".join(warn)
    _relabel(d, asm.Placement.Base)
    return {"id": lbl, "summary": s, "warnings": warn, "parts": len(kids) - nhw, "fixings": nhw}


def _relabel(d, at):
    """The room's name moves off the piece just placed (it was printed over the sofa)."""
    try:
        from .plan import fit_labels_at
        d.recompute()
        fit_labels_at(d, at.x, at.y)
    except Exception as e:
        FreeCAD.Console.PrintLog("room label not re-placed: %s\n" % e)


def make_assembly(d, kind, kit, pl, name, args, mat, size_text, group_label):
    """An App::Part holding one Part::Feature per kit part, each with its name, material, spec and colour."""
    asm = d.addObject("App::Part", "Assembly")
    for prop, val, doc in (("AIKind", kind, "what it is"), ("AIArgs", json.dumps(args), "the call that made it"),
                           ("AISize", size_text, "overall size")):
        asm.addProperty("App::PropertyString", prop, "AI", doc)
        setattr(asm, prop, val)
    lbl = _name(d, asm, name, kind)
    kids = fill_parts(d, asm, lbl, kit, mat)
    asm.Placement = pl
    finish.group(d, group_label).addObject(asm)
    d.recompute()
    return asm, lbl, kids


INSTANCE = [True]  # repeated part geometry is stored once; the other copies are App::Links to it


def fill_parts(d, asm, lbl, kit, mat):
    """One object per kit part inside asm (also used by furniture_edit to rebuild a piece in place). Parts that
    repeat (screws, hinges, legs, slats, chairs) share one stored shape: the first is the source, the rest link it."""
    kids = []
    share = _instances(kit) if INSTANCE[0] else {}
    sources = {}
    for i, part in enumerate(kit.parts):
        col, mname = mat.get(part["role"], (finish.rgb("grey"), part["role"]))
        how = share.get(i)
        if how is None or how[0] == i:   # a source keeps its own shape exactly as built
            o = d.addObject("Part::Feature", "Component")
            o.Shape = part["shape"]
            sources[i] = o
            how = None
        else:
            o = d.addObject("App::Link", "Component")
            o.LinkedObject = sources[how[0]]
            o.Placement = how[1]
        for prop, val, doc in (("AIPart", part["name"], "part name"), ("AIMaterial", mname, "material"),
                               ("AISpec", part["spec"] or "", "hardware spec")):
            o.addProperty("App::PropertyString", prop, "AI", doc)
            setattr(o, prop, str(val))
        o.addProperty("App::PropertyBool", "AIHardware", "AI", "screw, bolt, hinge, bracket...")
        o.AIHardware = bool(part["hw"])
        o.addProperty("App::PropertyColor", "AIColor", "AI", "colour (also used by headless renders)")
        o.AIColor = tuple(col)[:3]
        o.Label = "%s %s" % (lbl, part["name"])
        vo = getattr(o, "ViewObject", None)
        if vo is not None and o.TypeId != "App::Link":  # a link shows its source's colours and lines
            vo.ShapeColor = col
            vo.LineColor = (0.22, 0.22, 0.22)
            vo.LineWidth = 1.0
            if part["glass"]:
                vo.Transparency = part["glass"] if isinstance(part["glass"], int) and part["glass"] > 1 else 75
        kids.append(o)
    asm.addObjects(kids)
    return kids


def part_shape(o):
    """A part's shape in its assembly's coordinates (a plain part or a link to a shared one), or None."""
    sh = getattr(o, "Shape", None)
    try:
        return None if sh is None or sh.isNull() else sh
    except Exception:
        return None


def _centre(sh):
    """Volume centre: it moves exactly with the part, unlike a bounding box around curved faces."""
    sol = sh.Solids
    if not sol:
        return sh.BoundBox.Center
    v = sum(x.Volume for x in sol)
    if v <= 0:
        return sh.BoundBox.Center
    return sum((x.CenterOfMass * x.Volume for x in sol), Vector()) * (1.0 / v)


def _sig(sh):
    bb = sh.BoundBox
    return (sh.ShapeType, len(sh.Solids), len(sh.Faces), len(sh.Edges), len(sh.Vertexes), round(sh.Volume, 1),
            round(sh.Area, 1)) + tuple(sorted(round(x, 1) for x in (bb.XLength, bb.YLength, bb.ZLength)))


def _marks(sh, c):
    """Vertices, face centres and edge midpoints relative to c: equal sets mean the same part, same orientation."""
    pts = [v.Point - c for v in sh.Vertexes]
    pts += [f.CenterOfMass - c for f in sh.Faces]
    for e in sh.Edges:
        try:
            pts.append(e.valueAt((e.FirstParameter + e.LastParameter) / 2.0) - c)
        except Exception:
            pass
    return pts


def _key(pts):
    return sorted((round(q.x, 2), round(q.y, 2), round(q.z, 2)) for q in pts)


_TURNS = [FreeCAD.Rotation(Vector(0, 0, 1), a) for a in (0, 90, 180, 270)]


def _instances(kit):
    """{part index: (source index, link placement)} for parts whose geometry repeats exactly (same faces after a
    move and a quarter turn about z). The source keeps its shape; glass stays its own (transparency is per object)."""
    groups = {}
    for i, p in enumerate(kit.parts):
        if p["glass"]:
            continue
        try:
            groups.setdefault((_sig(p["shape"]), p["role"], bool(p["hw"]), p["spec"]), []).append(i)
        except Exception:
            continue
    out = {}
    for idx in groups.values():
        if len(idx) < 2:
            continue
        srcs = []  # [source index, centre, source marks, [(part, link placement)]]
        for i in idx:
            sh = kit.parts[i]["shape"]
            c = _centre(sh)
            mk = _key(_marks(sh, c))
            hit = None
            for s in srcs:
                for r in _TURNS:
                    if _key([r.multVec(q) for q in s[2]]) == mk:
                        hit = (s, r)
                        break
                if hit:
                    break
            if hit:   # the link shows the source's shape turned by r about its centre, moved onto this centre
                s, r = hit
                s[3].append((i, FreeCAD.Placement(c - r.multVec(s[1]), r)))
            else:
                srcs.append([i, c, _marks(sh, c), [(i, None)]])
        for s in srcs:
            if len(s[3]) < 2:
                continue
            loc = kit.parts[s[0]]["shape"].Placement   # a link replaces its source's own placement: keep it
            for i, pl in s[3]:
                out[i] = (s[0], pl.multiply(loc) if pl is not None else None)
    return out


def world(asm, hardware=True):
    """The assembly's parts as one shape in model coordinates (for clash checks)."""
    shapes = []
    for o in asm.Group:
        if getattr(o, "Shape", None) is None or o.Shape.isNull():
            continue
        if not hardware and getattr(o, "AIHardware", False):
            continue
        shapes.append(o.Shape)
    c = Part.makeCompound(shapes)
    c.Placement = asm.Placement.multiply(c.Placement)
    return c


def world_parts(asm, hardware=True):
    """The assembly's parts as separate shapes in model coordinates."""
    out = []
    for o in asm.Group:
        sh = part_shape(o)
        if sh is None or (not hardware and getattr(o, "AIHardware", False)):
            continue
        sh = sh.copy(False)
        sh.Placement = asm.Placement.multiply(sh.Placement)
        out.append(sh)
    return out


def _bound(shapes):
    if not shapes:
        return None
    bb = FreeCAD.BoundBox(shapes[0].BoundBox)
    for s in shapes[1:]:
        bb.add(s.BoundBox)
    return bb


def overlap_volume(a, b, stop=None):
    """Shared volume of two part lists, part by part: one boolean on whole compounds of a furnished room
    held over 1 GB; small pairwise booleans give the same volume. stop: return once it is above this."""
    v = 0.0
    bbs = [sb.BoundBox for sb in b]   # each .BoundBox read leaks a weakref in FreeCAD 1.1 (PyObjectBase tracking)
    for sa in a:
        ba = sa.BoundBox
        for sb, bb in zip(b, bbs):
            if _box_overlap(ba, bb) <= 0:
                continue
            try:
                v += sa.common(sb).Volume
            except Exception:
                continue
            if stop is not None and v > stop:
                return v
    return v


def _shrink(pts, by):
    c = sum(pts, Vector()) * (1.0 / len(pts))
    return [q + (c - q).normalize() * by for q in pts]


def _has_floor(d, rname):
    return bool(rname) and finish._thing(d, rname, "floor") is not None


def _room_level_z(d, rname, rz, rh):
    """A plan room drawn on a level stands on that level (finish.rooms gives every plan room the lowest wall base)."""
    for o in d.Objects:
        if getattr(o, "PlanRoom", None) == rname and getattr(o, "PlanLevel", ""):
            lv = d.getObject(o.PlanLevel)
            if lv is not None:
                return lv.Placement.Base.z, (lv.Height.Value or rh)
    return rz, rh


def _floor_top(d, rname, z):
    """Furniture stands on the room's floor finish when it has one (its top), else on the level."""
    f = finish._thing(d, rname, "floor") if rname else None
    if f is not None and not f.Shape.isNull() and -1.0 < f.Shape.BoundBox.ZMax - z < 300.0:
        return f.Shape.BoundBox.ZMax
    return z + (15.0 if f is not None else 0.0)


def _name(d, o, name, kind):
    from .bim import _label
    base = kind.replace("_", " ").title().replace(" ", "")
    return _label(o, name, base)


def _near_piece(shape, bb, margin=10.0):
    """The part of a big shape (a whole wall with its openings) inside a box around bb: exact booleans against
    that small piece cost milliseconds instead of ~80 ms each against the whole wall. None when nothing is there."""
    g = FreeCAD.BoundBox(bb)
    g.enlarge(margin)
    if _box_overlap(g, shape.BoundBox) <= 0:
        return None
    try:
        box = Part.makeBox(g.XLength, g.YLength, g.ZLength, Vector(g.XMin, g.YMin, g.ZMin))
        piece = shape.common(box)
    except Exception:
        return shape
    return piece if piece.Volume > 1e-6 else None


def _clear_wall(d, asm, away):
    """Back against a wall: step away from it until the piece no longer cuts into it (a centred interior wall
    stands half its thickness inside the room outline)."""
    walls = [x for x in d.Objects if Draft.getType(x) == "Wall" and not x.Shape.isNull()]
    for _ in range(40):
        pieces = world_parts(asm, hardware=False)
        bb = _bound(pieces)
        near = [w for w in (_near_piece(x.Shape, bb) for x in walls) if w is not None] if bb else []
        if not any(overlap_volume(pieces, [w], 1e3) > 1e3 for w in near):
            return
        asm.Placement.Base = asm.Placement.Base + away * 10.0


def _box_overlap(a, b):
    dx, dy = min(a.XMax, b.XMax) - max(a.XMin, b.XMin), min(a.YMax, b.YMax) - max(a.YMin, b.YMin)
    dz = min(a.ZMax, b.ZMax) - max(a.ZMin, b.ZMin)
    return dx * dy * dz if dx > 0 and dy > 0 and dz > 0 else 0.0


def _clashes(d, asm):
    """Furniture that cuts into a wall or another piece (rugs and floors don't count)."""
    out = []
    if asm.AIKind == "rug":
        return out
    mine = world_parts(asm, hardware=False)
    bb = _bound(mine)
    for x in d.Objects:
        if x is asm:
            continue
        if Draft.getType(x) == "Wall" and not x.Shape.isNull():
            near = _near_piece(x.Shape, bb) if bb is not None else x.Shape
            if near is None:
                continue
            other = [near]
        elif x.TypeId == "App::Part" and "AIKind" in x.PropertiesList and x.AIKind != "rug":
            if bb is None or _box_overlap(bb, Part.getShape(x).BoundBox) <= 2e5:
                continue   # far apart: skip listing its parts
            other = world_parts(x, hardware=False)
        else:
            continue
        if bb is None or _box_overlap(bb, _bound(other) or bb) <= 2e5:  # common can't beat the boxes' overlap
            continue
        v = overlap_volume(mine, other)
        if v > 2e5:
            out.append("overlaps %s (%.1f L)" % (x.Label, v / 1e6))
    return out


# ------------------------------------------------------------------ furniture plan (2D)
# parts inside or under others: a plan shows what you see from above
HIDDEN_IN_PLAN = ("slat", "rail", "beam", "shelf", "back panel", "drawer box", "bottom", "seat deck",
                  "apron", "plinth", "leg", "side left", "side right", "pedestal", "soil", "stem", "bulb", "waste")


def _plan_symbol(d, kind, kit, pl, args, name, rname, w, dp, facing):
    """Top-view outline of every visible part, flat on the floor plan, as one symbol per piece."""
    edges = []
    for part in kit.parts:
        low = part["name"].lower()
        if part["hw"] or part["name"].startswith(("Book", "Burner", "Foliage")) or any(w in low for w in HIDDEN_IN_PLAN):
            continue
        sh = part["shape"]
        bb = sh.BoundBox
        try:
            wires = sh.slice(Vector(0, 0, 1), bb.ZMin + bb.ZLength * 0.6)
        except Exception:
            wires = []
        for wi in wires:
            edges += wi.Edges
    if not edges:
        edges = Part.makePolygon([Vector(-w / 2, -dp / 2, 0), Vector(w / 2, -dp / 2, 0), Vector(w / 2, dp / 2, 0),
                                  Vector(-w / 2, dp / 2, 0), Vector(-w / 2, -dp / 2, 0)]).Edges
    flat = []
    for e in edges:
        e = e.copy()
        e.translate(Vector(0, 0, -e.BoundBox.ZMin))
        flat.append(e)
    sym = d.addObject("Part::Feature", "FurniturePlan")
    sym.Shape = Part.makeCompound(flat)
    sym.Placement = FreeCAD.Placement(Vector(pl.Base.x, pl.Base.y, 5.0), pl.Rotation)
    for prop, val in (("AIPlanFurniture", json.dumps(args)), ("AIKind2D", kind)):
        sym.addProperty("App::PropertyString", prop, "AI", "furniture plan symbol")
        setattr(sym, prop, val)
    sym.addProperty("App::PropertyBool", "AIBuilt", "AI", "the 3D piece exists")
    base = (name or kind.replace("_", " ").title().replace(" ", ""))
    from .bim import _label
    lbl = _label(sym, None, "%s (plan)" % base)
    if getattr(sym, "ViewObject", None) is not None:
        sym.ViewObject.LineColor = (0.55, 0.55, 0.55)   # furniture is below the cut: thin and grey (halftone),
        sym.ViewObject.LineWidth = 1.0                   # walls and room names read first
        sym.ViewObject.PointSize = 1.0                   # no corner dots: a drafted symbol is lines only
        sym.ViewObject.PointColor = (0.55, 0.55, 0.55)
    grp = next((o for o in d.Objects if o.TypeId == "App::DocumentObjectGroup" and o.Label == "Floor plan"), None)
    (grp or finish.group(d, "Floor plan")).addObject(sym)
    return {"id": lbl, "summary": "Furniture plan: %s %s x %s%s facing %s at (%s, %s)" % (
        kind.replace("_", " "), fl(w), fl(dp), (" in %s" % rname) if rname else "", facing, fl(pl.Base.x),
        fl(pl.Base.y))}


def _symbols_for(d, label):
    out = []
    for o in d.Objects:
        if "AIPlanFurniture" in o.PropertiesList:
            try:
                nm = json.loads(o.AIPlanFurniture).get("name")
            except ValueError:
                nm = None
            if nm and nm == label:
                out.append(o)
    return out


@tool("furnish_from_plan", "Build every piece drawn on the furniture plan (furniture plan_only=1) as 3D assemblies, "
      "where the plan shows them; room=<name> limits it to one room")
def furnish_from_plan(room=None):
    d = _doc()
    syms = [o for o in d.Objects if "AIPlanFurniture" in o.PropertiesList and not o.AIBuilt]
    if room:
        syms = [o for o in syms if str(json.loads(o.AIPlanFurniture).get("room", "")).lower() == str(room).lower()]
    if not syms:
        raise ToolFailed("no unbuilt furniture on the plan", "draw it first: furniture ... plan_only=1")
    made, notes = [], []
    for s in syms:
        a = json.loads(s.AIPlanFurniture)
        r = furniture.__wrapped__(**a) if hasattr(furniture, "__wrapped__") else None
        if r is None:
            raise ToolFailed("internal: furniture tool not callable")
        s.AIBuilt = True
        made.append(r["id"])
        if r.get("warnings"):
            notes.append("%s: %s" % (r["id"], "; ".join(r["warnings"])))
    s = "Built %d pieces from the furniture plan: %s" % (len(made), ", ".join(made))
    if notes:
        s += ". CHECK: " + " | ".join(notes)
    return {"id": made[0], "ids": made[1:], "summary": s}


@tool("bill_of_materials", "Every furniture part and fixing with size, material and count, grouped per piece; "
      "writes a CSV next to the model (or in the temp folder) and returns the path", mutates=False)
def bill_of_materials(ref=None):
    import csv
    import os
    import tempfile
    d = _doc()
    asms = [o for o in d.Objects if o.TypeId == "App::Part" and "AIKind" in o.PropertiesList]
    if ref:
        asms = [_obj(ref)]
    if not asms:
        raise ToolFailed("no furniture in the model")
    rows, lines = [], []
    tot_parts = tot_fix = 0
    for a in asms:
        parts, fix = {}, {}
        for o in a.Group:
            if "AIPart" not in o.PropertiesList:
                continue
            if o.AIHardware:
                key = o.AISpec or o.AIPart
                fix[key] = fix.get(key, 0) + 1
            else:
                bb = _dims(o.Shape)
                dims = sorted([bb.XLength, bb.YLength, bb.ZLength], reverse=True)
                key = (o.AIPart.rstrip("0123456789 ").strip(), o.AIMaterial,
                       " x ".join(fl(x) for x in dims))
                parts[key] = parts.get(key, 0) + 1
        for (nm, m, dims), n in sorted(parts.items()):
            rows.append([a.Label, a.AIKind, "part", nm, m, dims, n])
        for spec, n in sorted(fix.items()):
            rows.append([a.Label, a.AIKind, "fixing", spec, "steel", "", n])
        tot_parts += sum(parts.values())
        tot_fix += sum(fix.values())
        lines.append("%s (%s): %d parts, %d fixings" % (a.Label, a.AIKind.replace("_", " "), sum(parts.values()),
                                                       sum(fix.values())))
    folder = os.path.dirname(d.FileName) if d.FileName else tempfile.gettempdir()
    path = os.path.join(folder, "%s_bill_of_materials.csv" % d.Name)
    with open(path, "w", newline="") as f:
        wr = csv.writer(f)
        wr.writerow(["piece", "kind", "type", "part / fixing", "material", "size (largest first)", "qty"])
        wr.writerows(rows)
    return {"summary": "%d pieces, %d parts, %d fixings; CSV %s" % (len(asms), tot_parts, tot_fix, path),
            "pieces": lines, "path": path, "rows": len(rows)}
