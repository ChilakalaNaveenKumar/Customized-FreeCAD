"""PCB to fabrication: a grid router with net classes, vias and ground planes (pcb_route), design rules check (drc),
Gerber/Excellon/pick-and-place/BOM output (gerber_export), KiCad .kicad_pcb read/write/push (kicad_board), board
edits (pcb_edit), real footprints (footprint_lib), IC package models (chip_package), KiCad 3D models and footprints
(kicad_model), circuit simulation (spice_sim) and wiring harnesses (wire_harness). Boards keep their data as JSON
on the PCB group (AIBoard), written by `pcb`, `kicad_board` and every tool here."""
import csv
import heapq
import json
import math
import os
import re
import shutil
import tempfile
import uuid
import zipfile

import FreeCAD
from FreeCAD import Vector

from .. import units
from ..registry import ToolFailed, doc as _doc, obj as _obj, tool
from . import elec_io as eio, schematic as sch
from .sheetpage import paint, pages_for

def _mm(x):
    return "%g mm" % round(x, 3)


# ================================================================== footprint library (real KiCad pad geometry)
CHIP = {"0402": (0.485, 0.59, 0.64, 1.0, 0.5, "1005"), "0603": (0.825, 0.8, 0.95, 1.6, 0.8, "1608"),
        "0805": (0.9125, 1.025, 1.4, 2.0, 1.25, "2012"), "1206": (1.4875, 1.125, 1.75, 3.2, 1.6, "3216"),
        "1210": (1.4875, 1.125, 2.65, 3.2, 2.5, "3225"), "2512": (2.95, 1.25, 3.35, 6.3, 3.2, "6332")}
CHIP_KIND = {"R": ("Resistor_SMD:R_%s_%sMetric", 0.5), "C": ("Capacitor_SMD:C_%s_%sMetric", 0.9),
             "L": ("Inductor_SMD:L_%s_%sMetric", 0.9), "LED": ("LED_SMD:LED_%s_%sMetric", 0.8),
             "F": ("Fuse:Fuse_%s_%sMetric", 0.9)}
QFN_BODY = {16: 3, 20: 4, 24: 4, 28: 5, 32: 5, 40: 6, 48: 7, 56: 8, 64: 9}
QFP_BODY = {32: (7, 0.8), 44: (10, 0.8), 48: (7, 0.5), 64: (10, 0.5), 80: (12, 0.5), 100: (14, 0.5), 144: (20, 0.5)}
JST = {"PH": (2.0, 0.75, (1.2, 1.75), 3.9, 4.5, 6.0, "Connector_JST:JST_PH_B%dB-PH-K_1x%02d_P2.00mm_Vertical"),
       "XH": (2.5, 1.0, (1.7, 2.0), 4.9, 5.75, 7.0, "Connector_JST:JST_XH_B%dB-XH-A_1x%02d_P2.50mm_Vertical")}
XT = {"XT30": (5.0, 1.6, 2.8, (10.2, 5.2, 8.0), "Connector_AMASS:AMASS_XT30U-M_1x02_P5.0mm_Vertical"),
      "XT60": (7.2, 3.6, 5.6, (15.5, 8.2, 16.0), "Connector_AMASS:AMASS_XT60-M_1x02_P7.20mm_Vertical"),
      "XT90": (10.9, 4.6, 7.0, (21.0, 11.0, 19.0), "Connector_AMASS:AMASS_XT90PW-M_1x02_P10.90mm_Horizontal")}
BGA_ROWS = "ABCDEFGHJKLMNPRTUVWY"


def _pad(n, x, y, w, h, shape="roundrect", drill=0.0, np_=False):
    return {"n": str(n), "x": round(x, 4), "y": round(y, 4), "w": round(w, 4), "h": round(h, 4), "shape": shape,
            "drill": drill, "np": np_}


def _dual(n, pitch, row, pw, ph, tht=0.0):
    out, half = [], n // 2
    for i in range(half):
        y = (half - 1) / 2.0 * pitch - i * pitch
        if tht:
            out.append(_pad(i + 1, -row, y, pw, pw, "rect" if i == 0 else "circle", tht))
            out.append(_pad(n - i, row, y, pw, pw, "circle", tht))
        else:
            out.append(_pad(i + 1, -row, y, pw, ph))
            out.append(_pad(n - i, row, y, pw, ph))
    return sorted(out, key=lambda p: int(p["n"]))


def _quad(n, pitch, row, pl, pwid):
    s, out = n // 4, []
    for i in range(s):
        o = (s - 1) / 2.0 * pitch - i * pitch
        out += [_pad(i + 1, -row, o, pl, pwid), _pad(s + i + 1, -o, -row, pwid, pl),
                _pad(2 * s + i + 1, row, -o, pl, pwid), _pad(3 * s + i + 1, o, row, pwid, pl)]
    return sorted(out, key=lambda p: int(p["n"]))


def _row(n, pitch, drill, size, shape="oval"):
    w, h = size if isinstance(size, tuple) else (size, size)
    return [_pad(i + 1, (i - (n - 1) / 2.0) * pitch, 0.0, w, h, "rect" if i == 0 else shape, drill) for i in range(n)]


def package(name):
    """Canonical package name -> {name, fid, body (x, y, height), pads [...], smd, family, pins, pitch}; None if unknown."""
    k = re.sub(r"[\s_]+", "-", str(name).strip().upper())
    m = re.match(r"^(R|C|L|LED|F)?-?(0402|0603|0805|1206|1210|2512)$", k)
    if m:
        kind = m.group(1) or "R"
        off, pw, ph, bl, bw, met = CHIP[m.group(2)]
        tpl, hgt = CHIP_KIND[kind]
        return {"name": "%s-%s" % (kind, m.group(2)), "fid": tpl % (m.group(2), met), "body": (bl, bw, hgt),
                "pads": [_pad(1, -off, 0, pw, ph), _pad(2, off, 0, pw, ph)], "smd": True, "family": "chip",
                "pins": 2, "pitch": 2 * off}
    m = re.match(r"^SOIC-?(\d+)$", k)
    if m and int(m.group(1)) % 2 == 0 and 4 <= int(m.group(1)) <= 32:
        n = int(m.group(1))
        L = {8: 4.9, 14: 8.7, 16: 9.9}.get(n, n / 2 * 1.27 - 0.2)
        return {"name": "SOIC-%d" % n, "fid": "Package_SO:SOIC-%d_3.9x%.1fmm_P1.27mm" % (n, L), "body": (3.9, L, 1.5),
                "pads": _dual(n, 1.27, 2.475, 1.95, 0.6), "smd": True, "family": "soic", "pins": n, "pitch": 1.27}
    m = re.match(r"^TSSOP-?(\d+)$", k)
    if m and int(m.group(1)) % 2 == 0 and 8 <= int(m.group(1)) <= 64:
        n = int(m.group(1))
        L = max(3.0, n / 2 * 0.65)
        return {"name": "TSSOP-%d" % n, "fid": "Package_SO:TSSOP-%d_4.4x%.1fmm_P0.65mm" % (n, L),
                "body": (4.4, L, 1.1), "pads": _dual(n, 0.65, 2.8625, 1.475, 0.4), "smd": True, "family": "tssop",
                "pins": n, "pitch": 0.65}
    m = re.match(r"^MSOP-?(\d+)$", k)
    if m and int(m.group(1)) in (8, 10, 12, 16):
        n = int(m.group(1))
        p = 0.65 if n == 8 else 0.5
        return {"name": "MSOP-%d" % n, "fid": "Package_SO:MSOP-%d_3x3mm_P%gmm" % (n, p), "body": (3.0, 3.0, 1.1),
                "pads": _dual(n, p, 2.2125, 1.45, 0.45 if n == 8 else 0.3), "smd": True, "family": "msop", "pins": n,
                "pitch": p}
    if k in ("USB-C", "USBC", "USB-C-16P", "TYPE-C"):
        names = ["GND", "VBUS", "SBU2", "CC1", "D-", "D+", "D-", "D+", "SBU1", "CC2", "VBUS", "GND"]
        xs = [-3.2, -2.4, -1.75, -1.25, -0.75, -0.25, 0.25, 0.75, 1.25, 1.75, 2.4, 3.2]
        pads = [dict(_pad(i + 1, x, 3.0, 0.3 if 1 < i < 10 else 0.6, 1.15), name=nm)
                for i, (x, nm) in enumerate(zip(xs, names))]
        pads += [dict(_pad("S%d" % (i + 1), x, y, 1.0, 1.6 if y > 0 else 1.8, "oval", 0.65), name="SHIELD")
                 for i, (x, y) in enumerate(((-4.32, 2.6), (4.32, 2.6), (-4.32, -1.6), (4.32, -1.6)))]
        return {"name": "USB-C", "fid": "Connector_USB:USB_C_Receptacle_HRO_TYPE-C-31-M-12", "body": (8.94, 7.3, 3.16),
                "pads": pads, "smd": True, "family": "usbc", "pins": 12, "pitch": 0.5}
    m = re.match(r"^QFN-?(\d+)$", k)
    if m and int(m.group(1)) in QFN_BODY:
        n = int(m.group(1))
        b = QFN_BODY[n]
        ep = round(b - 1.55, 2)
        pads = _quad(n, 0.5, b / 2.0 - 0.0375, 0.875, 0.25) + [_pad(n + 1, 0, 0, ep, ep, "rect")]
        return {"name": "QFN-%d" % n, "fid": "Package_DFN_QFN:QFN-%d-1EP_%dx%dmm_P0.5mm_EP%gx%gmm" % (n, b, b, ep, ep),
                "body": (b, b, 0.9), "pads": pads, "smd": True, "family": "qfn", "pins": n, "pitch": 0.5}
    m = re.match(r"^[LT]QFP-?(\d+)$", k)
    if m and int(m.group(1)) in QFP_BODY:
        n = int(m.group(1))
        b, p = QFP_BODY[n]
        return {"name": "LQFP-%d" % n, "fid": "Package_QFP:LQFP-%d_%dx%dmm_P%gmm" % (n, b, b, p), "body": (b, b, 1.4),
                "pads": _quad(n, p, b / 2.0 + 0.6625, 1.475, 0.3 if p == 0.5 else 0.5), "smd": True,
                "family": "qfp", "pins": n, "pitch": p}
    m = re.match(r"^DIP-?(\d+)$", k)
    if m and int(m.group(1)) % 2 == 0 and 4 <= int(m.group(1)) <= 64:
        n = int(m.group(1))
        return {"name": "DIP-%d" % n, "fid": "Package_DIP:DIP-%d_W7.62mm" % n, "body": (6.35, n / 2 * 2.54, 3.3),
                "pads": _dual(n, 2.54, 3.81, 1.6, 1.6, tht=0.8), "smd": False, "family": "dip", "pins": n,
                "pitch": 2.54}
    m = re.match(r"^BGA-?(\d+)(?:-P?([\d.]+))?$", k)
    if m and int(math.isqrt(int(m.group(1)))) ** 2 == int(m.group(1)) and 4 <= int(m.group(1)) <= 400:
        n, p = int(m.group(1)), float(m.group(2) or 0.8)
        kk = math.isqrt(n)
        pads = [_pad("%s%d" % (BGA_ROWS[r], c + 1), (c - (kk - 1) / 2.0) * p, ((kk - 1) / 2.0 - r) * p, p * 0.5,
                     p * 0.5, "circle") for r in range(kk) for c in range(kk)]
        b = round(kk * p + 1.0, 2)
        return {"name": "BGA-%d" % n, "fid": "Package_BGA:BGA-%d_%dx%d_%gx%gmm_Layout%dx%d_P%gmm" % (
            n, kk, kk, b, b, kk, kk, p), "body": (b, b, 1.2), "pads": pads, "smd": True, "family": "bga", "pins": n,
            "pitch": p}
    if k in ("SOT-23", "SOT23", "SOT-23-3"):
        return {"name": "SOT-23", "fid": "Package_TO_SOT_SMD:SOT-23", "body": (2.9, 1.3, 1.0), "smd": True,
                "pads": [_pad(1, -0.95, -1.1, 0.6, 1.1), _pad(2, 0.95, -1.1, 0.6, 1.1), _pad(3, 0, 1.1, 0.6, 1.1)],
                "family": "sot", "pins": 3, "pitch": 0.95}
    m = re.match(r"^SOT-?23-?([56])$", k)
    if m:
        n = int(m.group(1))
        top = [0.95, -0.95] if n == 5 else [0.95, 0.0, -0.95]
        pads = [_pad(i + 1, x, -1.1, 0.6, 1.1) for i, x in enumerate((-0.95, 0.0, 0.95))]
        pads += [_pad(4 + i, x, 1.1, 0.6, 1.1) for i, x in enumerate(top)]
        return {"name": "SOT-23-%d" % n, "fid": "Package_TO_SOT_SMD:SOT-23-%d" % n, "body": (2.9, 1.6, 1.1),
                "pads": pads, "smd": True, "family": "sot", "pins": n, "pitch": 0.95}
    if k in ("SOT-223", "SOT223"):
        return {"name": "SOT-223", "fid": "Package_TO_SOT_SMD:SOT-223-3_TabPin2", "body": (6.5, 3.5, 1.8),
                "pads": [_pad(1, -2.3, -3.15, 0.95, 2.0), _pad(2, 0, -3.15, 0.95, 2.0), _pad(3, 2.3, -3.15, 0.95, 2.0),
                         _pad(4, 0, 3.15, 3.25, 2.0)], "smd": True, "family": "sot", "pins": 4, "pitch": 2.3}
    if k in ("SOD-123", "SOD123"):
        return {"name": "SOD-123", "fid": "Diode_SMD:D_SOD-123", "body": (2.7, 1.6, 1.1), "smd": True,
                "pads": [_pad(1, -1.65, 0, 0.9, 1.2), _pad(2, 1.65, 0, 0.9, 1.2)], "family": "chip", "pins": 2,
                "pitch": 3.3}
    if k in ("SMA", "D-SMA", "DO-214AC"):
        return {"name": "SMA", "fid": "Diode_SMD:D_SMA", "body": (4.3, 2.6, 2.2), "smd": True,
                "pads": [_pad(1, -2.0, 0, 2.5, 1.7), _pad(2, 2.0, 0, 2.5, 1.7)], "family": "chip", "pins": 2,
                "pitch": 4.0}
    m = re.match(r"^(?:PINHEADER-?|HEADER-?)1X0?(\d+)$", k) or re.match(r"^HEADER-?(\d+)$", k)
    if m and 1 <= int(m.group(1)) <= 40:
        n = int(m.group(1))
        return {"name": "PINHEADER-1X%02d" % n, "fid": "Connector_PinHeader_2.54mm:PinHeader_1x%02d_P2.54mm_Vertical"
                % n, "body": (n * 2.54, 2.54, 8.5), "pads": _row(n, 2.54, 1.0, 1.7), "smd": False,
                "family": "header", "pins": n, "pitch": 2.54}
    m = re.match(r"^JST-?(PH|XH)-?(\d+)$", k)
    if m and 2 <= int(m.group(2)) <= 16:
        n = int(m.group(2))
        p, dr, size, extra, bw, bh, tpl = JST[m.group(1)]
        return {"name": "JST-%s-%d" % (m.group(1), n), "fid": tpl % (n, n), "body": ((n - 1) * p + extra, bw, bh),
                "pads": _row(n, p, dr, size), "smd": False, "family": "jst", "pins": n, "pitch": p}
    m = re.match(r"^JST-?SH-?(\d+)$", k)
    if m and 2 <= int(m.group(1)) <= 20:
        n = int(m.group(1))
        pads = [_pad(i + 1, (i - (n - 1) / 2.0) * 1.0, 1.3, 0.6, 1.55) for i in range(n)]
        mx = (n - 1) / 2.0 + 1.3 + 0.6
        pads += [_pad("MP", -mx, -1.2, 1.2, 1.8), _pad("MP", mx, -1.2, 1.2, 1.8)]
        return {"name": "JST-SH-%d" % n, "fid": "Connector_JST:JST_SH_SM%02dB-SRSS-TB_1x%02d-1MP_P1.00mm_Horizontal"
                % (n, n), "body": (n - 1 + 3.0, 4.25, 2.9), "pads": pads, "smd": True, "family": "jst", "pins": n,
                "pitch": 1.0}
    if k in XT:
        p, dr, pd, body, fid = XT[k]
        return {"name": k, "fid": fid, "body": body, "pads": _row(2, p, dr, (pd, pd), "circle"), "smd": False,
                "family": "power", "pins": 2, "pitch": p}
    if k in ("HC49-SD", "HC49", "CRYSTAL-HC49", "CRYSTAL-HC49-SD"):
        return {"name": "HC49-SD", "fid": "Crystal:Crystal_SMD_HC49-SD", "body": (11.4, 4.7, 3.6), "smd": True,
                "pads": [_pad(1, -4.75, 0, 5.5, 2.0), _pad(2, 4.75, 0, 5.5, 2.0)], "family": "crystal", "pins": 2,
                "pitch": 9.5}
    if k in ("CP-ELEC-6.3X5.4", "CP-ELEC-6.3", "CP6.3"):
        return {"name": "CP-ELEC-6.3X5.4", "fid": "Capacitor_SMD:CP_Elec_6.3x5.4", "body": (6.6, 6.6, 5.4),
                "smd": True, "pads": [_pad(1, -2.7, 0, 3.3, 1.6), _pad(2, 2.7, 0, 3.3, 1.6)], "family": "cap",
                "pins": 2, "pitch": 5.4}
    if k in ("SW-PUSH-6MM", "SW-PUSH", "TACT-6MM"):
        pads = [_pad(1, -3.25, 2.25, 2.0, 2.0, "circle", 1.0), _pad(1, -3.25, -2.25, 2.0, 2.0, "circle", 1.0),
                _pad(2, 3.25, 2.25, 2.0, 2.0, "circle", 1.0), _pad(2, 3.25, -2.25, 2.0, 2.0, "circle", 1.0)]
        return {"name": "SW-PUSH-6MM", "fid": "Button_Switch_THT:SW_PUSH_6mm", "body": (6.0, 6.0, 3.5), "pads": pads,
                "smd": False, "family": "switch", "pins": 2, "pitch": 6.5}
    if k in ("TO-220", "TO-220-3"):
        return {"name": "TO-220-3", "fid": "Package_TO_SOT_THT:TO-220-3_Vertical", "body": (10.2, 4.6, 15.0),
                "pads": _row(3, 2.54, 1.2, (1.9, 2.4)), "smd": False, "family": "to", "pins": 3, "pitch": 2.54}
    m = re.match(r"^MOUNTINGHOLE-?([\d.]+)(?:MM)?$", k)
    if m:
        dia = float(m.group(1))
        return {"name": "MOUNTINGHOLE-%g" % dia, "fid": "MountingHole:MountingHole_%gmm" % dia,
                "body": (dia + 2, dia + 2, 0.0), "pads": [_pad("", 0, 0, dia, dia, "circle", dia, True)],
                "smd": False, "family": "hole", "pins": 0, "pitch": 0}
    return None


_pkg = package
FID_RULES = [(r"(?:^|:)(R|C|L|LED|Fuse|D)_(0402|0603|0805|1206|1210|2512)", lambda m: "%s-%s" % (
              {"Fuse": "F", "D": "LED"}.get(m.group(1), m.group(1)), m.group(2))),
             (r"SOIC-(\d+)", "SOIC-%s"), (r"MSOP-(\d+)", "MSOP-%s"), (r"USB_C_Receptacle", "USB-C"), (r"TSSOP-(\d+)", "TSSOP-%s"), (r"QFN-(\d+)", "QFN-%s"),
             (r"[LT]QFP-(\d+)", "LQFP-%s"), (r"DIP-(\d+)", "DIP-%s"), (r"BGA-(\d+)", "BGA-%s"),
             (r"SOT-223", "SOT-223"), (r"SOT-23-([56])", "SOT-23-%s"), (r"SOT-23", "SOT-23"),
             (r"SOD-123", "SOD-123"), (r"D_SMA", "SMA"), (r"PinHeader_1x(\d+)", "PINHEADER-1X%s"),
             (r"JST_PH_B(\d+)B", "JST-PH-%s"), (r"JST_XH_B(\d+)B", "JST-XH-%s"), (r"JST_SH_SM(\d+)B", "JST-SH-%s"),
             (r"XT30", "XT30"), (r"XT60", "XT60"), (r"XT90", "XT90"), (r"HC49", "HC49-SD"),
             (r"CP_Elec_6\.3x5\.4", "CP-ELEC-6.3X5.4"), (r"SW_PUSH_6mm", "SW-PUSH-6MM"), (r"TO-220", "TO-220-3"),
             (r"MountingHole_([\d.]+)mm", "MOUNTINGHOLE-%s")]


def pkg_from_fid(fid):
    for pat, out in FID_RULES:
        m = re.search(pat, str(fid))
        if m:
            name = out(m) if callable(out) else (out % tuple(str(int(g)) if g.isdigit() else g for g in m.groups())
                                                 if m.groups() else out)
            p = package(name)
            if p:
                return p
    return None


def catalog():
    names = ["%s-%s" % (k, c) for k in ("R", "C", "L", "LED", "F") for c in CHIP]
    names += ["SOIC-%d" % n for n in (8, 14, 16)] + ["MSOP-8", "MSOP-10", "USB-C"] + ["TSSOP-%d" % n for n in (8, 14, 16, 20, 24, 28)]
    names += ["QFN-%d" % n for n in sorted(QFN_BODY)] + ["LQFP-%d" % n for n in sorted(QFP_BODY)]
    names += ["DIP-%d" % n for n in (8, 14, 16, 18, 20, 24, 28, 40)] + ["BGA-%d" % n for n in (64, 100, 144, 256)]
    names += ["SOT-23", "SOT-23-5", "SOT-23-6", "SOT-223", "SOD-123", "SMA", "HC49-SD", "CP-ELEC-6.3X5.4",
              "SW-PUSH-6MM", "TO-220-3", "XT30", "XT60", "XT90", "MOUNTINGHOLE-3.2"]
    names += ["PINHEADER-1X%02d" % n for n in list(range(1, 11)) + [12, 16, 20, 40]]
    names += ["JST-%s-%d" % (s, n) for s in ("PH", "XH") for n in range(2, 9)] + ["JST-SH-%d" % n for n in range(2, 11)]
    return names


def part_package(p):
    """Package of a schematic part: its own 'footprint' (KiCad id or package name), else the type's default."""
    fid, body = eio.footprint(p)
    pk = package(fid) or pkg_from_fid(fid)
    if pk is None:
        L, W, H = body
        pk = {"name": None, "fid": fid, "body": body, "smd": True, "family": "generic", "pins": 2, "pitch": L,
              "pads": [_pad(1, -L / 2 - 0.4, 0, 0.8, 0.8), _pad(2, L / 2 + 0.4, 0, 0.8, 0.8)]}
    pk = dict(pk)
    pk["fid"] = fid if ":" in str(fid) else pk["fid"]
    return pk


def extent(pads, body):
    xs = [abs(p["x"]) + p["w"] / 2 for p in pads] + [body[0] / 2]
    ys = [abs(p["y"]) + p["h"] / 2 for p in pads] + [body[1] / 2]
    return max(xs), max(ys)


# ================================================================== board data (JSON on the PCB group)
KEY = "AIBoard"
MASKS = {"green": (0.05, 0.4, 0.15), "black": (0.08, 0.08, 0.08), "blue": (0.05, 0.2, 0.6), "red": (0.65, 0.08, 0.08),
         "white": (0.92, 0.92, 0.92), "purple": (0.4, 0.15, 0.5), "yellow": (0.85, 0.75, 0.1)}


def store(grp, board):
    if KEY not in grp.PropertiesList:
        grp.addProperty("App::PropertyString", KEY, "AI", "board data: outline, parts, nets, tracks (JSON)")
        grp.setEditorMode(KEY, 2)
    setattr(grp, KEY, json.dumps(board))


def boards(d):
    return [o for o in d.Objects if o.TypeId == "App::DocumentObjectGroup" and KEY in o.PropertiesList
            and getattr(o, KEY, "")]


def find_board(ref=None):
    d = FreeCAD.ActiveDocument
    if d is None:
        raise ToolFailed("no document open", "open the model that holds the board")
    have = boards(d)
    if ref is None or ref == "":
        if len(have) == 1:
            return d, have[0], json.loads(getattr(have[0], KEY))
        raise ToolFailed("%s boards in this document" % (len(have) or "no"),
                         ("give ref=<board group>: " + ", ".join(o.Label for o in have)) if have else
                         "make one with pcb (from a schematic) or kicad_board action=open path=...kicad_pcb")
    for o in have:
        if ref in (o.Label, o.Name):
            return d, o, json.loads(getattr(o, KEY))
    raise ToolFailed("no board called %r" % ref, ("boards: " + ", ".join(o.Label for o in have)) if have else
                     "make one with pcb or kicad_board action=open")


def cu_layers(board):
    return ["F"] + ["In%d" % i for i in range(1, board.get("layers", 2) - 1)] + ["B"]


def new_board(parts, nets, sheet, place, W, H, T, holes):
    """Board data for the schematic parts placed at place[ref] = (x, y)."""
    idx = eio.pin_index(parts)
    bp = {}
    for p in parts:
        pk = part_package(p)
        x, y = place[p["ref"]]
        bp[p["ref"]] = {"type": p["type"], "value": str(p.get("value", "")), "fid": pk["fid"], "pkg": pk["name"],
                        "x": round(x, 4), "y": round(y, 4), "rot": 0, "side": "F", "body": list(pk["body"])}
        if pk["name"] is None:
            bp[p["ref"]]["pads"] = pk["pads"]
    named = {}
    for p in parts:   # packages with named pads (USB-C): a connector pin lands on every pad of that name
        pk = part_package(p)
        if p["type"] == "connector" and any(q.get("name") for q in pk["pads"]):
            names = p.get("names") or []
            for i, nm in enumerate(names):
                named[(p["ref"], str(i + 1))] = [q["n"] for q in pk["pads"] if q.get("name") == str(nm).upper()] or \
                    [str(i + 1)]
    bn = {}
    for nm, members in nets:
        for m in members:
            k = idx.get(m)
            if not k:
                continue
            for num in named.get(tuple(k), [k[1]]):
                if [k[0], num] not in bn.setdefault(nm, []):
                    bn[nm].append([k[0], num])
    return {"v": 1, "sheet": sheet, "w": round(W, 4), "h": round(H, 4), "t": T, "layers": 2,
            "outline": [[0, 0], [round(W, 4), 0], [round(W, 4), round(H, 4)], [0, round(H, 4)]],
            "holes": [[round(x, 4), round(y, 4), 3.2] for x, y in holes], "parts": bp, "nets": bn,
            "tracks": [], "vias": [], "zones": [], "texts": [], "keepouts": [], "mask": "green"}


def _rot(x, y, deg):
    a = deg % 360
    if a == 0:
        return x, y
    if a == 90:
        return -y, x
    if a == 180:
        return -x, -y
    if a == 270:
        return y, -x
    r = math.radians(a)
    return x * math.cos(r) - y * math.sin(r), x * math.sin(r) + y * math.cos(r)


def part_pads(ref, p):
    """Pads of one placed part in its own frame (after a bottom-side flip), from the package or stored pads."""
    if p.get("pads") is not None:
        return p["pads"]
    pk = package(p.get("pkg")) if p.get("pkg") else pkg_from_fid(p.get("fid", ""))
    pads = pk["pads"] if pk else []
    if p.get("side") == "B":
        pads = [dict(q, x=-q["x"]) for q in pads]
    return pads


def abs_pads(board):
    """Every pad on the board: ref, n, net, x, y, w, h (axis-aligned when the angle is a multiple of 90), rot,
    shape, drill, layers, np."""
    net_of = {}
    for nm, nodes in board["nets"].items():
        for r, n in nodes:
            net_of[(r, str(n))] = nm
    cl = cu_layers(board)
    out = []
    for ref, p in board["parts"].items():
        rot = float(p.get("rot", 0))
        for q in part_pads(ref, p):
            dx, dy = _rot(q["x"], q["y"], rot)
            prot = (rot + float(q.get("rot", 0))) % 360
            w, h = (q["h"], q["w"]) if prot in (90, 270) else (q["w"], q["h"])
            tht = q.get("drill", 0) > 0
            out.append({"ref": ref, "n": str(q["n"]), "net": net_of.get((ref, str(q["n"]))), "x": p["x"] + dx,
                        "y": p["y"] + dy, "w": w, "h": h, "rot": 0 if prot % 90 == 0 else prot,
                        "shape": q.get("shape", "rect"), "drill": q.get("drill", 0), "np": q.get("np", False),
                        "layers": list(cl) if tht else [p.get("side", "F")]})
    return out


def part_box(p, grow=0.0):
    """Axis-aligned courtyard of a part: body and pads, grown by grow."""
    pads = part_pads(None, p)
    ex, ey = extent(pads, p.get("body", (1, 1, 1)))
    if float(p.get("rot", 0)) % 180 == 90:
        ex, ey = ey, ex
    elif float(p.get("rot", 0)) % 90:
        ex = ey = math.hypot(ex, ey)
    return (p["x"] - ex - grow, p["y"] - ey - grow, p["x"] + ex + grow, p["y"] + ey + grow)


# ================================================================== stroke font for silkscreen (0..4 x 0..6 grid)
FONT = {"A": "00 04 26 44 40;03 43", "B": "00 06 36 45 44 33 03;33 42 41 30 00", "C": "41 30 10 01 05 16 36 45",
        "D": "00 06 26 44 42 20 00", "E": "40 00 06 46;03 33", "F": "00 06 46;03 33",
        "G": "45 36 16 05 01 10 30 41 43 23", "H": "00 06;40 46;03 43", "I": "10 30;20 26;16 36",
        "J": "01 10 20 31 36;26 46", "K": "00 06;46 02;13 40", "L": "06 00 40", "M": "00 06 23 46 40",
        "N": "00 06 40 46", "O": "10 01 05 16 36 45 41 30 10", "P": "00 06 36 45 44 33 03",
        "Q": "10 01 05 16 36 45 41 30 10;22 40", "R": "00 06 36 45 44 33 03;23 40",
        "S": "01 10 30 41 42 33 13 04 05 16 36 45", "T": "06 46;20 26", "U": "06 01 10 30 41 46", "V": "06 20 46",
        "W": "06 10 23 30 46", "X": "00 46;06 40", "Y": "06 23 46;23 20", "Z": "06 46 00 40",
        "0": "10 01 05 16 36 45 41 30 10;41 05", "1": "15 26 20;10 30", "2": "05 16 36 45 44 00 40",
        "3": "05 16 36 45 44 33 13;33 42 41 30 10 01", "4": "30 36 02 42", "5": "46 06 04 34 43 41 30 10 01",
        "6": "45 36 16 05 01 10 30 41 42 33 03", "7": "06 46 20", "8": "13 04 05 16 36 45 44 33 13 02 01 10 30 41 42 33",
        "9": "01 10 30 41 45 36 16 05 04 13 43", "-": "13 33", "+": "13 33;22 24", ".": "20 21", "/": "00 46",
        "_": "00 40", ":": "21 22;24 25", "(": "30 11 15 36", ")": "10 31 35 16", "=": "12 32;14 34", " ": "",
        "?": "05 16 36 45 44 23 22;20 21", "#": "10 16;30 36;02 42;04 44", "%": "00 46;05 16;30 41"}


def text_strokes(s, x, y, size=1.0, mirror=False):
    """Polylines [(x, y), ...] of text s, left-bottom at x, y, capital height size (mm)."""
    k = size / 6.0
    out = []
    for i, ch in enumerate(str(s).upper()):
        g = FONT.get(ch, FONT["?"])
        for stroke in g.split(";"):
            pts = [(int(t[0]), int(t[1])) for t in stroke.split()]
            if len(pts) >= 2:
                xs = [(i * 6 + a) * k for a, _b in pts]
                out.append([(x - xx if mirror else x + xx, y + b * k) for xx, (_a, b) in zip(xs, pts)])
    return out


def text_width(s, size):
    return max(0, len(str(s)) * 6 - 2) * size / 6.0


def silk_items(board):
    """Silkscreen polylines per side: reference designators, pin-1 dots, user texts. [(side, pts, width)]."""
    out = []
    for ref, p in board["parts"].items():
        if p.get("pkg", "") and str(p.get("pkg")).startswith("MOUNTINGHOLE"):
            continue
        x0, y0, x1, y1 = part_box(p, 0.3)
        sz = 0.8 if min(x1 - x0, y1 - y0) < 6 else 1.0
        side = p.get("side", "F")
        tx = (x0 + x1) / 2 + (text_width(ref, sz) / 2 if side == "B" else -text_width(ref, sz) / 2)
        for pl in text_strokes(ref, tx, y1 + 0.25, sz, mirror=side == "B"):
            out.append((side, pl, 0.12))
        pads = [q for q in part_pads(ref, p) if q["n"] == "1"]
        if pads and len(part_pads(ref, p)) > 3:
            dx, dy = _rot(pads[0]["x"], pads[0]["y"], float(p.get("rot", 0)))
            cx, cy = p["x"] + dx, p["y"] + dy
            ox = -1 if dx < 0 else 1
            px = cx + ox * (pads[0]["w"] / 2 + 0.5) if abs(dx) >= abs(dy) else cx
            py = cy if abs(dx) >= abs(dy) else cy + (-1 if dy < 0 else 1) * (pads[0]["h"] / 2 + 0.5)
            out.append((side, [(px - 0.1, py), (px + 0.1, py)], 0.3))
    for t in board.get("texts", []):
        for pl in text_strokes(t["text"], t["x"], t["y"], t.get("size", 1.5), mirror=t.get("layer") == "B"):
            out.append((t.get("layer", "F"), pl, max(0.12, t.get("size", 1.5) / 8)))
    return out


# ================================================================== 3D drawing of a board
CU = 0.035   # copper thickness; layers sit at distinct heights so nothing in the view is coplanar (no flicker)


def _z(board, layer, k=0):
    """Bottom of a copper item on a layer; k staggers different nets by 2 um so crossing copper never z-fights."""
    T = board["t"]
    if layer == "F":
        return T + 0.005 + (k % 5) * 0.002
    if layer == "B":
        return -0.005 - CU - (k % 5) * 0.002
    n = board.get("layers", 2) - 1
    return T * int(layer[2:]) / n + (k % 5) * 0.002


def _seg_solid(a, b, w, z, t=0.035):
    import Part
    L = math.hypot(b[0] - a[0], b[1] - a[1])
    if L < 1e-6:
        return Part.makeCylinder(w / 2, t, Vector(a[0], a[1], z))
    bx = Part.makeBox(L, w, t, Vector(0, -w / 2, z))
    bx.rotate(Vector(0, 0, 0), Vector(0, 0, 1), math.degrees(math.atan2(b[1] - a[1], b[0] - a[0])))
    bx.translate(Vector(a[0], a[1], 0))
    return bx


def _pad_solid(q, z, t=0.035):
    import Part
    if q["shape"] == "circle" or (q["drill"] and q["shape"] != "rect" and abs(q["w"] - q["h"]) < 1e-6):
        return Part.makeCylinder(max(q["w"], q["h"]) / 2, t, Vector(q["x"], q["y"], z))
    s = Part.makeBox(q["w"], q["h"], t, Vector(q["x"] - q["w"] / 2, q["y"] - q["h"] / 2, z))
    if q.get("rot"):
        s.rotate(Vector(q["x"], q["y"], z), Vector(0, 0, 1), q["rot"])
    return s


def _poly_face(pts):
    import Part
    vs = [Vector(x, y, 0) for x, y in pts]
    if (vs[0] - vs[-1]).Length > 1e-9:
        vs.append(vs[0])
    return Part.Face(Part.makePolygon(vs))


def _halo_faces(items, layer, net, clr):
    """2D faces of every other net's copper on a layer, grown by the pour clearance."""
    import Part
    out = []
    for it in items:
        if layer not in it["layers"] or it["net"] == net:
            continue
        pts, r = it["pts"], it["r"] + clr
        if len(pts) == 1:
            out.append(Part.Face(Part.Wire(Part.makeCircle(r, Vector(pts[0][0], pts[0][1], 0)))))
        elif len(pts) == 2:
            (ax, ay), (bx, by) = pts
            L = math.hypot(bx - ax, by - ay)
            if L > 1e-9:
                nx, ny = -(by - ay) / L * r, (bx - ax) / L * r
                out.append(_poly_face([(ax + nx, ay + ny), (bx + nx, by + ny), (bx - nx, by - ny), (ax - nx, ay - ny)]))
            for x, y in pts:
                out.append(Part.Face(Part.Wire(Part.makeCircle(r, Vector(x, y, 0)))))
        else:
            xs, ys = [p[0] for p in pts], [p[1] for p in pts]
            out.append(_poly_face([(min(xs) - r, min(ys) - r), (max(xs) + r, min(ys) - r), (max(xs) + r, max(ys) + r),
                                   (min(xs) - r, max(ys) + r)]))
    return out


def pour_face(board, zone, items=None):
    """The poured copper of a zone as one flat face (outline minus other nets' copper and holes, with clearance)."""
    import Part
    clr = zone.get("clearance", 0.25)
    edge = board.get("rules", {}).get("edge", 0.3)
    base = _poly_face(zone.get("poly") or board["outline"])
    inset = base.makeOffset2D(-edge) if edge else base
    items = items if items is not None else copper_items(board)
    tools = _halo_faces(items, zone["layer"], zone["net"], clr)
    for x, y, dia in board.get("holes", []):
        tools.append(Part.Face(Part.Wire(Part.makeCircle(dia / 2 + clr, Vector(x, y, 0)))))
    if not tools:
        return inset
    return inset.cut(Part.makeCompound(tools))


def _feature(d, grp, label, shape, color):
    f = d.addObject("Part::Feature", "Pcb")
    f.Shape = shape
    f.Label = label
    paint(f, line=color, fill=color)
    grp.addObject(f)
    return f


def draw_board(d, grp, board, pours=True):
    """Clear the group and draw the board: outline, part bodies, pads, traces, vias, pours, silkscreen."""
    import Part
    sch.clear(d, grp)
    T = board["t"]
    face = _poly_face(board["outline"])
    sol = face.extrude(Vector(0, 0, T))
    cuts = [Part.makeCylinder(dia / 2, T + 2, Vector(x, y, -1)) for x, y, dia in board.get("holes", [])]
    for q in abs_pads(board):
        if q["drill"]:
            cuts.append(Part.makeCylinder(q["drill"] / 2, T + 2, Vector(q["x"], q["y"], -1)))
    for v in board.get("vias", []):
        cuts.append(Part.makeCylinder(v[3] / 2, T + 2, Vector(v[1], v[2], -1)))
    if cuts:
        sol = sol.cut(Part.makeCompound(cuts))
    _feature(d, grp, "board outline (FR-4)", sol, MASKS.get(board.get("mask"), MASKS["green"]))
    surf = {"F": T + 0.008 + CU, "B": -0.008 - CU}
    for ref, p in sorted(board["parts"].items(), key=lambda kv: eio._natural(kv[0])):
        if p.get("body", (1, 1, 1))[2] <= 0:
            continue
        body, leads = model_shapes(p)
        fid = str(p.get("fid", "")).split(":")[-1]

        def place(sh, p=p):
            sh = sh.copy()
            if p.get("side", "F") == "B":
                sh.mirror(Vector(0, 0, 0), Vector(1, 0, 0))
                sh.mirror(Vector(0, 0, 0), Vector(0, 0, 1))
            sh.rotate(Vector(0, 0, 0), Vector(0, 0, 1), float(p.get("rot", 0)))
            sh.translate(Vector(p["x"], p["y"], surf[p.get("side", "F")]))
            return sh
        for k, (sh, col, extra) in enumerate(body):
            _feature(d, grp, "%s %s" % (ref, fid) + ((" " + extra) if extra and k else ""), place(sh), col)
        if leads:
            _feature(d, grp, "%s leads" % ref, Part.makeCompound([place(x) for x in leads]),
                     GOLD if (package(p.get("pkg")) or {}).get("family") == "header" else TIN)
    pads = abs_pads(board)
    for side, label in (("F", "copper pads"), ("B", "copper pads bottom")):
        sh = [_pad_solid(q, T + 0.008 if side == "F" else -0.008 - CU) for q in pads if side in q["layers"] and not q["np"]]
        if sh:
            _feature(d, grp, label, Part.makeCompound(sh), (0.85, 0.65, 0.2))
    tr = {}
    for t in board.get("tracks", []):
        tr.setdefault((t[0], t[1]), []).append(t)
    order = {n: k for k, n in enumerate(sorted(set(t[0] for t in board.get("tracks", []))))}
    for (nm, layer), lst in sorted(tr.items()):
        _feature(d, grp, "trace %s %s" % (nm, {"F": "top", "B": "bottom"}.get(layer, layer)),
                 Part.makeCompound([_seg_solid((t[2], t[3]), (t[4], t[5]), t[6], _z(board, layer, order[nm]))
                                    for t in lst]),
                 (0.85, 0.55, 0.15) if layer == "F" else (0.6, 0.45, 0.2))
    if board.get("vias"):
        _feature(d, grp, "vias", Part.makeCompound([Part.makeCylinder(v[4] / 2, T + 0.12, Vector(v[1], v[2], -0.06))
                                                    for v in board["vias"]]), (0.8, 0.8, 0.8))
    if pours and board.get("zones"):
        items = copper_items(board)
        for z in board["zones"]:
            try:
                f = pour_face(board, z, items).extrude(Vector(0, 0, 0.03))
                f.translate(Vector(0, 0, T + 0.003 if z["layer"] == "F" else (-0.033 if z["layer"] == "B" else
                                                                             _z(board, z["layer"]) - 0.001)))
                _feature(d, grp, "pour %s %s" % (z["net"], z["layer"]), f, (0.7, 0.5, 0.2))
            except Exception as e:
                FreeCAD.Console.PrintWarning("pour %s not drawn: %s\n" % (z["net"], e))
    silk = silk_items(board)
    for side in ("F", "B"):
        segs = [_seg_solid(a, b, w, T + 0.07 if side == "F" else -0.08, 0.01)
                for s, pl, w in silk if s == side for a, b in zip(pl, pl[1:])]
        if segs:
            _feature(d, grp, "silkscreen" + ("" if side == "F" else " bottom"), Part.makeCompound(segs),
                     (0.95, 0.95, 0.95))
    store(grp, board)


def board_group(d, label):
    grp = next((o for o in d.Objects if o.TypeId == "App::DocumentObjectGroup" and o.Label == label), None)
    if grp is None:
        grp = d.addObject("App::DocumentObjectGroup", "PCB")
        grp.Label = label
    return grp


# ================================================================== copper geometry: (points, radius) items
def copper_items(board):
    """Every copper and hole item as {'kind', 'net', 'layers', 'pts' (1 point, a segment or a convex polygon),
    'r', ...}; distance between two items = distance of the point sets minus both radii."""
    out = []
    for q in abs_pads(board):
        it = {"kind": "pad", "net": q["net"], "layers": q["layers"], "ref": q["ref"], "n": q["n"], "x": q["x"],
              "y": q["y"], "drill": q["drill"], "np": q["np"], "w": q["w"], "h": q["h"]}
        if q["np"]:
            it.update(kind="hole", pts=[(q["x"], q["y"])], r=q["drill"] / 2, layers=cu_layers(board))
        elif q["shape"] == "circle":
            it.update(pts=[(q["x"], q["y"])], r=max(q["w"], q["h"]) / 2)
        elif q["shape"] == "oval" and not q.get("rot"):
            d_ = abs(q["w"] - q["h"]) / 2
            it.update(pts=[(q["x"] - d_, q["y"]), (q["x"] + d_, q["y"])] if q["w"] > q["h"] else
                      [(q["x"], q["y"] - d_), (q["x"], q["y"] + d_)], r=min(q["w"], q["h"]) / 2)
        else:
            hw, hh = q["w"] / 2, q["h"] / 2
            cs = [(-hw, -hh), (hw, -hh), (hw, hh), (-hw, hh)]
            if q.get("rot"):
                cs = [_rot(a, b, q["rot"]) for a, b in cs]
            it.update(pts=[(q["x"] + a, q["y"] + b) for a, b in cs], r=0.0)
        out.append(it)
    for t in board.get("tracks", []):
        out.append({"kind": "track", "net": t[0], "layers": [t[1]], "pts": [(t[2], t[3]), (t[4], t[5])],
                    "r": t[6] / 2, "w": t[6]})
    for v in board.get("vias", []):
        out.append({"kind": "via", "net": v[0], "layers": cu_layers(board), "pts": [(v[1], v[2])], "r": v[4] / 2,
                    "drill": v[3], "dia": v[4]})
    for x, y, dia in board.get("holes", []):
        out.append({"kind": "hole", "net": None, "layers": cu_layers(board), "pts": [(x, y)], "r": dia / 2,
                    "drill": dia})
    return out


def _seg_d(p, a, b):
    dx, dy = b[0] - a[0], b[1] - a[1]
    L2 = dx * dx + dy * dy
    t = 0.0 if L2 == 0 else max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / L2))
    return math.hypot(p[0] - a[0] - t * dx, p[1] - a[1] - t * dy)


def _cross(o, a, b):
    return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])


def _seg_x(a, b, c, d):
    d1, d2, d3, d4 = _cross(c, d, a), _cross(c, d, b), _cross(a, b, c), _cross(a, b, d)
    return d1 * d2 < 0 and d3 * d4 < 0


def _inside_poly(p, poly):
    n, c = len(poly), False
    for i in range(n):
        a, b = poly[i], poly[(i + 1) % n]
        if (a[1] > p[1]) != (b[1] > p[1]) and p[0] < (b[0] - a[0]) * (p[1] - a[1]) / (b[1] - a[1]) + a[0]:
            c = not c
    return c


def _edges(pts):
    if len(pts) == 1:
        return [(pts[0], pts[0])]
    if len(pts) == 2:
        return [(pts[0], pts[1])]
    return [(pts[i], pts[(i + 1) % len(pts)]) for i in range(len(pts))]


def gap(a, b):
    """Edge-to-edge distance of two items (0 when they touch or overlap)."""
    pa, pb = a["pts"], b["pts"]
    if len(pa) > 2 and any(_inside_poly(p, pa) for p in pb):
        return 0.0
    if len(pb) > 2 and any(_inside_poly(p, pb) for p in pa):
        return 0.0
    best = 1e9
    for e in _edges(pa):
        for f in _edges(pb):
            if _seg_x(e[0], e[1], f[0], f[1]):
                return 0.0
            best = min(best, _seg_d(e[0], *f), _seg_d(e[1], *f), _seg_d(f[0], *e), _seg_d(f[1], *e))
    return max(0.0, best - a["r"] - b["r"])


def _bbox(it, grow=0.0):
    xs, ys = [p[0] for p in it["pts"]], [p[1] for p in it["pts"]]
    r = it["r"] + grow
    return min(xs) - r, min(ys) - r, max(xs) + r, max(ys) + r


def near_pairs(items, reach, cell=2.0):
    """Pairs of items whose boxes come within reach of each other (spatial hash)."""
    grid = {}
    boxes = [_bbox(it, reach / 2) for it in items]
    for k, (x0, y0, x1, y1) in enumerate(boxes):
        for i in range(int(math.floor(x0 / cell)), int(math.floor(x1 / cell)) + 1):
            for j in range(int(math.floor(y0 / cell)), int(math.floor(y1 / cell)) + 1):
                grid.setdefault((i, j), []).append(k)
    seen = set()
    for lst in grid.values():
        for ii in range(len(lst)):
            for jj in range(ii + 1, len(lst)):
                a, b = lst[ii], lst[jj]
                if (a, b) in seen:
                    continue
                seen.add((a, b))
                A, B = boxes[a], boxes[b]
                if A[0] <= B[2] and B[0] <= A[2] and A[1] <= B[3] and B[1] <= A[3]:
                    yield a, b


def _edge_gap(it, outline):
    best = 1e9
    for e in _edges(it["pts"]):
        for i in range(len(outline)):
            a, b = outline[i], outline[(i + 1) % len(outline)]
            if _seg_x(e[0], e[1], a, b):
                return 0.0
            best = min(best, _seg_d(e[0], a, b), _seg_d(e[1], a, b), _seg_d(a, *e), _seg_d(b, *e))
    return max(0.0, best - it["r"])


# ================================================================== grid router
def ipc_width(amps, oz=1.0, rise=10.0, inner=False):
    """IPC-2221 track width (mm) for a current (A), copper weight (oz) and temperature rise (C)."""
    k = 0.024 if inner else 0.048
    area = (float(amps) / (k * rise ** 0.44)) ** (1 / 0.725)
    return area / (oz * 1.378) * 0.0254


class Grid:
    """Board raster: node (i, j) sits at (x0 + i*g, y0 + j*g); edge_d = distance to the board edge or a hole."""

    def __init__(self, board, g):
        import numpy as np
        self.np, self.g = np, g
        xs, ys = [p[0] for p in board["outline"]], [p[1] for p in board["outline"]]
        self.x0, self.y0 = math.floor(min(xs) / g) * g, math.floor(min(ys) / g) * g
        self.nx = int(math.ceil((max(xs) - self.x0) / g)) + 1
        self.ny = int(math.ceil((max(ys) - self.y0) / g)) + 1
        self.X, self.Y = np.meshgrid(self.x0 + np.arange(self.nx) * g, self.y0 + np.arange(self.ny) * g)
        poly = board["outline"]
        inside = np.zeros(self.X.shape, bool)
        dist = np.full(self.X.shape, 1e9)
        for k in range(len(poly)):
            a, b = poly[k], poly[(k + 1) % len(poly)]
            cond = (a[1] > self.Y) != (b[1] > self.Y)
            with np.errstate(divide="ignore", invalid="ignore"):
                xc = (b[0] - a[0]) * (self.Y - a[1]) / ((b[1] - a[1]) or 1e-12) + a[0]
            inside ^= cond & (self.X < xc)
            dist = np.minimum(dist, self._segd(self.X, self.Y, a, b))
        for x, y, dia in board.get("holes", []):
            dist = np.minimum(dist, np.hypot(self.X - x, self.Y - y) - dia / 2)
        self.edge_d = np.where(inside, dist, -1.0)
        self.cache = {}

    def _segd(self, X, Y, a, b):
        np = self.np
        dx, dy = b[0] - a[0], b[1] - a[1]
        L2 = dx * dx + dy * dy
        if L2 == 0:
            return np.hypot(X - a[0], Y - a[1])
        t = np.clip(((X - a[0]) * dx + (Y - a[1]) * dy) / L2, 0, 1)
        return np.hypot(X - a[0] - t * dx, Y - a[1] - t * dy)

    def dist(self, it, X, Y):
        np = self.np
        pts = it["pts"]
        if len(pts) == 1:
            d = np.hypot(X - pts[0][0], Y - pts[0][1])
        elif len(pts) == 2:
            d = self._segd(X, Y, pts[0], pts[1])
        else:
            d = np.full(X.shape, 1e9)
            ins = np.ones(X.shape, bool)
            for k in range(len(pts)):
                a, b = pts[k], pts[(k + 1) % len(pts)]
                d = np.minimum(d, self._segd(X, Y, a, b))
                ins &= ((b[0] - a[0]) * (Y - a[1]) - (b[1] - a[1]) * (X - a[0])) >= 0
            d = np.where(ins, 0.0, d)
        return d - it["r"]

    def mask(self, it, R):
        """(j0, j1, i0, i1, bool window) of nodes closer than R to an item's copper."""
        key = (tuple(it["pts"]), round(it["r"], 5), round(R, 5))
        hit = self.cache.get(key)
        if hit is None:
            x0, y0, x1, y1 = _bbox(it, R)
            g = self.g
            i0, i1 = max(0, int(math.floor((x0 - self.x0) / g))), min(self.nx, int(math.ceil((x1 - self.x0) / g)) + 1)
            j0, j1 = max(0, int(math.floor((y0 - self.y0) / g))), min(self.ny, int(math.ceil((y1 - self.y0) / g)) + 1)
            if i0 >= i1 or j0 >= j1:
                hit = None, None, None, None, None
            else:
                hit = (j0, j1, i0, i1, self.dist(it, self.X[j0:j1, i0:i1], self.Y[j0:j1, i0:i1]) < R - 1e-6)
            self.cache[key] = hit
        return hit


def _islands(board, zone, items, res=0.2):
    """Pour islands of a zone: (number of islands holding the zone net's copper, {item index: island}, dead islands)."""
    from scipy import ndimage
    gr = Grid(board, res)
    np = gr.np
    edge = board.get("rules", {}).get("edge", 0.3)
    clr = zone.get("clearance", 0.25)
    pour = gr.edge_d >= edge
    if zone.get("poly"):
        zp = {"pts": zone["poly"]}
        ins = np.zeros(gr.X.shape, bool)
        for k in range(len(zp["pts"])):
            a, b = zp["pts"][k], zp["pts"][(k + 1) % len(zp["pts"])]
            cond = (a[1] > gr.Y) != (b[1] > gr.Y)
            with np.errstate(divide="ignore", invalid="ignore"):
                xc = (b[0] - a[0]) * (gr.Y - a[1]) / ((b[1] - a[1]) or 1e-12) + a[0]
            ins ^= cond & (gr.X < xc)
        pour &= ins
    for it in items:
        if zone["layer"] in it["layers"] and it["net"] != zone["net"]:
            j0, j1, i0, i1, m = gr.mask(it, clr + res * 0.5)
            if m is not None:
                pour[j0:j1, i0:i1] &= ~m
    lab, n = ndimage.label(pour)
    where = {}
    for k, it in enumerate(items):
        if it["net"] != zone["net"] or zone["layer"] not in it["layers"]:
            continue
        for x, y in it["pts"] + ([(sum(p[0] for p in it["pts"]) / len(it["pts"]),
                                   sum(p[1] for p in it["pts"]) / len(it["pts"]))] if len(it["pts"]) > 1 else []):
            i, j = int(round((x - gr.x0) / res)), int(round((y - gr.y0) / res))
            if 0 <= i < gr.nx and 0 <= j < gr.ny and lab[j, i]:
                where[k] = int(lab[j, i])
                break
    used = set(where.values())
    return len(used), where, n - len(used)


DIRS = [(1, 0, 1.0, 0), (-1, 0, 1.0, 0), (0, 1, 1.0, 1), (0, -1, 1.0, 1),
        (1, 1, 1.4142, 2), (1, -1, 1.4142, 2), (-1, 1, 1.4142, 2), (-1, -1, 1.4142, 2)]


def _search(free, vok, nx, ny, sources, targets, tcent, win, pref, via_cost, max_exp=250000, pen=None, vpen=None,
            pw=25.0):
    """A* over (layer, j, i) nodes from many sources to a target set; returns the node path or None."""
    N = nx * ny
    L = len(free)
    i0, j0, i1, j1 = win
    gsc, par, heap = {}, {}, []
    tci = tcent or []

    def h(i, j):
        if not tci:
            return 0.0
        return min(max(abs(i - a), abs(j - b)) + 0.4142 * min(abs(i - a), abs(j - b)) for a, b in tci)

    for s in sources:
        gsc[s] = 0.0
        r = s % N
        heapq.heappush(heap, (h(r % nx, r // nx), 0.0, s))
    tset = targets if not callable(targets) else None
    exp = 0
    while heap:
        f, gc, s = heapq.heappop(heap)
        if gc > gsc.get(s, 1e18):
            continue
        if (tset is not None and s in tset) or (tset is None and targets(s)):
            path = [s]
            while path[-1] in par:
                path.append(par[path[-1]])
            return path[::-1]
        exp += 1
        if exp > max_exp:
            return None
        l, r = divmod(s, N)
        j, i = divmod(r, nx)
        fl = free[l]
        ph, pv, pd = pref[l]
        for di, dj, c, kind in DIRS:
            ni, nj = i + di, j + dj
            if ni < i0 or nj < j0 or ni > i1 or nj > j1:
                continue
            nr = nj * nx + ni
            if not fl[nr]:
                continue
            if kind == 2 and not (fl[j * nx + ni] and fl[nj * nx + i]):
                continue
            ng = gc + c * (ph if kind == 0 else pv if kind == 1 else pd)
            if pen is not None and pen[l][nr]:
                ng += pw
            n = l * N + nr
            if ng < gsc.get(n, 1e18):
                gsc[n] = ng
                par[n] = s
                heapq.heappush(heap, (ng + h(ni, nj), ng, n))
        if vok[r]:
            for l2 in range(L):
                if l2 != l and free[l2][r]:
                    n = l2 * N + r
                    ng = gc + via_cost + (pw if vpen is not None and vpen[r] else 0)
                    if ng < gsc.get(n, 1e18):
                        gsc[n] = ng
                        par[n] = s
                        heapq.heappush(heap, (ng + h(i, j), ng, n))
    return None


class Router:
    def __init__(self, board, grid, clr, edge, via, rlayers, planes):
        self.b, self.gr, self.clr, self.edge = board, grid, clr, edge
        self.vdrill, self.vdia = via
        self.rl = rlayers
        self.planes = planes
        self.N = grid.nx * grid.ny

    def masks(self, items, net, hw, raw=False):
        np, gr = self.gr.np, self.gr
        Rt, Rv = hw + self.clr, self.vdia / 2 + self.clr
        blk = {l: gr.edge_d < hw + self.edge for l in self.rl}
        vb = gr.edge_d < self.vdia / 2 + self.edge
        for it in items:
            if it["net"] is not None and it["net"] == net:
                continue
            on = [l for l in self.rl if l in it["layers"]]
            if on:
                j0, j1, i0, i1, m = gr.mask(it, Rt)
                if m is not None:
                    for l in on:
                        blk[l][j0:j1, i0:i1] |= m
            j0, j1, i0, i1, m = gr.mask(it, Rv)
            if m is not None:
                vb[j0:j1, i0:i1] |= m
        for k in self.b.get("keepouts", []):
            ko = {"pts": [tuple(p) for p in k["poly"]], "r": 0.0}
            dd = gr.dist(ko, gr.X, gr.Y)
            for l in self.rl:
                if l in k.get("layers", self.rl):
                    blk[l] |= dd < hw + self.clr
            vb |= dd < self.vdia / 2 + self.clr
        if raw:
            return [~blk[l] for l in self.rl], ~vb
        return [self.pack(~blk[l]) for l in self.rl], self.pack(~vb)

    def pack(self, a):
        return bytearray(a.astype(self.gr.np.uint8).ravel().tobytes())

    def neck_masks(self, items, net, w, pads):
        """Free nodes for width w, plus narrower 'neck' track allowed close to pads too small for w."""
        fine = [q for q in pads if min(q["w"], q["h"]) < w + 2 * self.clr - 1e-9 and not q["drill"]]
        if not fine:
            free, vok = self.masks(items, net, w / 2)
            return free, vok, None, w
        md = min(min(q["w"], q["h"]) for q in fine)
        wn = round(max(0.1, min(w, md - 0.1, max(md * 0.5, 0.2))), 3)
        wf, vok = self.masks(items, net, w / 2, raw=True)
        nf, _v = self.masks(items, net, wn / 2, raw=True)
        gr = self.gr
        zone = gr.np.zeros(gr.X.shape, bool)
        for q in fine:
            j0, j1, i0, i1, m = gr.mask({"pts": [(q["x"], q["y"])], "r": max(q["w"], q["h"]) / 2}, 1.2)
            if m is not None:
                zone[j0:j1, i0:i1] |= m
        free = [self.pack(a | (b & zone)) for a, b in zip(wf, nf)]
        return free, self.pack(vok), [self.pack(a) for a in wf], wn

    def pad_nodes(self, q, free):
        gr = self.gr
        g = gr.g
        hx, hy = (q["w"] / 2, q["h"] / 2) if not q.get("rot") else (min(q["w"], q["h"]) / 2,) * 2
        out = set()
        for li, l in enumerate(self.rl):
            if l not in q["layers"]:
                continue
            for i in range(max(0, int(math.ceil((q["x"] - hx - gr.x0) / g - 1e-9))),
                           min(gr.nx - 1, int(math.floor((q["x"] + hx - gr.x0) / g + 1e-9))) + 1):
                for j in range(max(0, int(math.ceil((q["y"] - hy - gr.y0) / g - 1e-9))),
                               min(gr.ny - 1, int(math.floor((q["y"] + hy - gr.y0) / g + 1e-9))) + 1):
                    x, y = gr.x0 + i * g, gr.y0 + j * g
                    if q["shape"] == "circle" and math.hypot(x - q["x"], y - q["y"]) > hx + 1e-9:
                        continue
                    r = j * gr.nx + i
                    if free[li][r]:
                        out.add(li * self.N + r)
        return out

    def xy(self, n):
        r = n % self.N
        return round(self.gr.x0 + (r % self.gr.nx) * self.gr.g, 4), round(self.gr.y0 + (r // self.gr.nx) * self.gr.g, 4)

    def to_copper(self, net, path, w, padc, wide=None, wn=None):
        """Node path -> tracks and vias (collinear steps merged; stubs to pad centres; necks near small pads)."""
        N = self.N
        raw, vias = [], []
        for a, b in zip(path, path[1:]):
            la, lb = a // N, b // N
            if la != lb:
                x, y = self.xy(b)
                vias.append([net, x, y, self.vdrill, self.vdia])
                continue
            ww = w if wide is None or (wide[la][a % N] and wide[la][b % N]) else wn
            raw.append([la, self.xy(a), self.xy(b), ww])
        for end, inner in ((path[0], 0), (path[-1], -1)):
            if end in padc and padc[end][:2] != self.xy(end):
                px, py, pm = padc[end]
                ww = min(raw[inner][3] if raw else (wn or w), pm)
                seg = [end // N, (px, py), self.xy(end), ww]
                if inner == 0:
                    raw.insert(0, seg)
                else:
                    raw.append([end // N, self.xy(end), (px, py), ww])
        tracks = []
        for la, a, b, ww in raw:
            if a == b:
                continue
            if tracks:
                t = tracks[-1]
                p0, p1 = (t[2], t[3]), (t[4], t[5])
                if t[1] == self.rl[la] and t[6] == ww and p1 == a and abs(
                        (p1[0] - p0[0]) * (b[1] - a[1]) - (p1[1] - p0[1]) * (b[0] - a[0])) < 1e-9:
                    t[4], t[5] = b
                    continue
            tracks.append([net, self.rl[la], a[0], a[1], b[0], b[1], ww])
        return tracks, vias

    def route_net(self, net, pads, w, items, pref, via_cost, soft=None):
        """Route one net as a tree; soft = other nets' copper that may be crossed at a cost (for rip-up)."""
        free, vok, wide, wn = self.neck_masks(items, net, w, pads)
        pen = vpen = None
        if soft:
            sf, sv, _w, _n = self.neck_masks(soft, net, w, pads)
            pen = [bytearray(1 - x for x in f) for f in sf]
            vpen = bytearray(1 - x for x in sv)
        nx, ny = self.gr.nx, self.gr.ny
        nodes = [self.pad_nodes(q, free) for q in pads]
        padc = {}
        for q, ns in zip(pads, nodes):
            for n in ns:
                padc[n] = (round(q["x"], 4), round(q["y"], 4), min(q["w"], q["h"]))
        fails, tracks, vias = [], [], []
        start = next((k for k, ns in enumerate(nodes) if ns), None)
        if start is None:
            return tracks, vias, [(net, "%s.%s" % (pads[0]["ref"], pads[0]["n"]), "no free grid point on its pads")]
        tree, done = set(nodes[start]), [start]
        rest = [k for k in range(len(pads)) if k != start]
        while rest:
            k = min(rest, key=lambda a: min(math.hypot(pads[a]["x"] - pads[b]["x"], pads[a]["y"] - pads[b]["y"])
                                            for b in done))
            rest.remove(k)
            q = pads[k]
            tag = "%s.%s" % (q["ref"], q["n"])
            if not nodes[k]:
                fails.append((net, tag, "no free grid point on the pad (try a finer grid= or smaller clearance=)"))
                continue
            if nodes[k] & tree:
                tree |= nodes[k]
                done.append(k)
                continue
            g = self.gr.g
            ti, tj = (q["x"] - self.gr.x0) / g, (q["y"] - self.gr.y0) / g
            srcs = [pads[b] for b in done]
            xs = [p["x"] for p in srcs] + [q["x"]]
            ys = [p["y"] for p in srcs] + [q["y"]]
            path = None
            for m in (4.0, None):
                if m is None:
                    win = (0, 0, nx - 1, ny - 1)
                else:
                    win = (max(0, int((min(xs) - m - self.gr.x0) / g)), max(0, int((min(ys) - m - self.gr.y0) / g)),
                           min(nx - 1, int((max(xs) + m - self.gr.x0) / g) + 1),
                           min(ny - 1, int((max(ys) + m - self.gr.y0) / g) + 1))
                path = _search(free, vok, nx, ny, tree, nodes[k], [(ti, tj)], win, pref, via_cost, pen=pen, vpen=vpen)
                if path:
                    break
            if not path:
                fails.append((net, tag, "no path left"))
                continue
            t, v = self.to_copper(net, path, w, padc, wide, wn)
            tracks += t
            vias += v
            tree |= set(path) | nodes[k]
            done.append(k)
        return tracks, vias, fails

    def plane_stub(self, net, q, w, items, plane_layer):
        """Short track from an SMD pad to the nearest spot a via fits; the via drops into the plane."""
        w = min(w, max(0.1, min(q["w"], q["h"]) - 0.1))
        free, vok = self.masks(items, net, w / 2)
        li = self.rl.index(q["layers"][0]) if q["layers"][0] in self.rl else None
        if li is None:
            return [], [], "pad layer %s is not routed" % q["layers"][0]
        only = [fl if k == li else bytearray(len(fl)) for k, fl in enumerate(free)]
        src = self.pad_nodes(q, only)
        if not src:
            return [], [], "no free grid point on the pad"
        N = self.N
        g = self.gr.g
        m = int(3.0 / g)
        ci, cj = int(round((q["x"] - self.gr.x0) / g)), int(round((q["y"] - self.gr.y0) / g))
        win = (max(0, ci - m), max(0, cj - m), min(self.gr.nx - 1, ci + m), min(self.gr.ny - 1, cj + m))
        padc = {n: (round(q["x"], 4), round(q["y"], 4), min(q["w"], q["h"])) for n in src}
        cx, cy = q["x"], q["y"]
        hw, hh = q["w"] / 2 + self.vdia / 2, q["h"] / 2 + self.vdia / 2

        def ok(n):   # beside the pad, not in it (no via-in-pad: paste would wick into the hole)
            if not vok[n % N]:
                return False
            x, y = self.xy(n)
            return abs(x - cx) >= hw - 1e-9 or abs(y - cy) >= hh - 1e-9
        path = _search(only, bytearray(len(vok)), self.gr.nx, self.gr.ny, src, ok, None, win,
                       [(1.0, 1.0, 1.0)] * len(only), 99, max_exp=20000)
        if not path:
            return [], [], "no room for a via within 3 mm"
        t, _v = self.to_copper(net, path, w, padc)
        x, y = self.xy(path[-1])
        return t, [[net, x, y, self.vdrill, self.vdia]], None


# ================================================================== connectivity
def _uf(n):
    par = list(range(n))

    def find(a):
        while par[a] != a:
            par[a] = par[par[a]]
            a = par[a]
        return a

    def union(a, b):
        ra, rb = find(a), find(b)
        if ra != rb:
            par[ra] = rb
    return find, union


def connectivity(board, items=None):
    """{net: [[pad tags of one connected group], ...]} for nets with 2+ pads (copper contacts and pour islands)."""
    items = items if items is not None else copper_items(board)
    find, union = _uf(len(items))
    netted = [k for k, it in enumerate(items) if it["net"]]
    sub = [items[k] for k in netted]
    for a, b in near_pairs(sub, 0.001):
        A, B = sub[a], sub[b]
        if A["net"] == B["net"] and set(A["layers"]) & set(B["layers"]) and gap(A, B) <= 1e-6:
            union(netted[a], netted[b])
    for z in board.get("zones", []):
        try:
            _n, where, _dead = _islands(board, z, items)
        except Exception:
            continue
        first = {}
        for k, isl in where.items():
            if isl in first:
                union(k, first[isl])
            else:
                first[isl] = k
    out = {}
    for k, it in enumerate(items):
        if it["kind"] == "pad" and it["net"]:
            out.setdefault(it["net"], {}).setdefault(find(k), []).append("%s.%s" % (it["ref"], it["n"]))
    return {nm: sorted(g.values(), key=len, reverse=True) for nm, g in out.items()
            if sum(len(x) for x in g.values()) > 1}


def _unrouted(conn):
    return {nm: len(groups) - 1 for nm, groups in conn.items() if len(groups) > 1}


# ================================================================== pcb_route
LAYER_WORDS = {"f": "F", "top": "F", "front": "F", "f.cu": "F", "b": "B", "bottom": "B", "back": "B", "b.cu": "B",
               "in1": "In1", "inner1": "In1", "in1.cu": "In1", "in2": "In2", "inner2": "In2", "in2.cu": "In2"}


def _layer(word, board):
    l = LAYER_WORDS.get(str(word).strip().lower())
    if l is None or l not in cu_layers(board):
        raise ToolFailed("no copper layer %r on this %d-layer board" % (word, board.get("layers", 2)),
                         "layers: " + ", ".join({"F": "top", "B": "bottom"}.get(x, x) for x in cu_layers(board)) +
                         ("; make it 4 layers with pcb_edit layers=4" if board.get("layers", 2) == 2 else ""))
    return l


def _len(v, what, lo, hi):
    x = units.length(v)
    if not lo <= x <= hi:
        raise ToolFailed("%s %s is out of range" % (what, _mm(x)), "use %g mm to %g mm" % (lo, hi))
    return x


def _via(v):
    m = re.match(r"^\s*([^/]+)/([^/]+)\s*$", str(v))
    if not m:
        raise ToolFailed("via %r should be 'diameter/drill'" % v, "e.g. via=0.6mm/0.3mm")
    dia, dr = units.length(m.group(1)), units.length(m.group(2))
    if not (0.1 <= dr < dia <= 3):
        raise ToolFailed("via %s/%s: the drill must be smaller than the pad" % (_mm(dia), _mm(dr)),
                         "e.g. via=0.6mm/0.3mm (JLCPCB minimum 0.45mm/0.2mm)")
    return dr, dia


def _oz(v):
    m = re.match(r"^\s*([\d.]+)\s*(oz)?\s*$", str(v), re.I)
    if not m or not 0.25 <= float(m.group(1)) <= 6:
        raise ToolFailed("copper weight %r not understood" % v, "copper=1oz (35 um) or 2oz")
    return float(m.group(1))


def _net_map(spec, board, what, example):
    out = {}
    for item in eio._split(spec):
        k, v = eio._kv(item, what, example)
        out[k] = v
    return out


def _check_nets(names, board):
    bad = [n for n in names if n not in board["nets"] and n.lower() not in ("power", "signal")]
    if bad:
        raise ToolFailed("no net %s on this board" % ", ".join(bad), "nets: " + ", ".join(sorted(board["nets"]))[:400])


def net_widths(board, widths=None, currents=None, oz=1.0):
    wspec = _net_map(widths, board, "widths", "widths='power=0.5mm; signal=0.2mm; VBAT=1mm'")
    cspec = _net_map(currents, board, "currents", "currents='VBAT=10A; 3V3=0.5A'")
    _check_nets(list(wspec) + list(cspec), board)
    pw = units.length(wspec.get("power", "0.5mm"))
    sw = units.length(wspec.get("signal", "0.2mm"))
    out, why = {}, {}
    for nm in board["nets"]:
        w = units.length(wspec[nm]) if nm in wspec else (pw if eio._is_power(nm) else sw)
        if nm in cspec:
            amps = float(re.sub(r"(?i)\s*a(mps?)?$", "", cspec[nm]))
            need = math.ceil(ipc_width(amps, oz) / 0.05 - 1e-9) * 0.05
            if need > w:
                w, why[nm] = need, "%gA" % amps
        if not 0.08 <= w <= 10:
            raise ToolFailed("track width %s for %s is out of range" % (_mm(w), nm), "0.1mm to 10mm")
        out[nm] = round(w, 4)
    return out, why


def _cu(board, tracks, vias):
    return copper_items(dict(board, parts={}, holes=[], tracks=tracks, vias=vias))


def _conflicts(new, others, clr):
    """Nets in others whose copper comes closer than clr to the new copper."""
    allx = new + others
    hit = set()
    for a, b in near_pairs(allx, clr):
        if (a < len(new)) == (b < len(new)):
            continue
        A, B = allx[a], allx[b]
        if A["net"] != B["net"] and set(A["layers"]) & set(B["layers"]) and gap(A, B) < clr - 1e-6:
            hit.add((B if a < len(new) else A)["net"])
    return hit


def _route_pass(R, board, order, by_net, wmap, base_items, kept_t, kept_v, planes, todo, pref, t0, budget=60):
    """Route every net once; a net that fails rips up the nets in its way (each at most 3 times) and they go again."""
    import time
    stubs, fixed_t, fixed_v, fails = 0, list(kept_t), list(kept_v), {}
    items = base_items + _cu(board, fixed_t, fixed_v)
    for nm, l in planes.items():
        if nm not in todo:
            continue
        for q in by_net.get(nm, []):
            if l in q["layers"] or q["np"]:
                continue
            t, v, err = R.plane_stub(nm, q, wmap[nm], items, l)
            if err:
                fails.setdefault(nm, []).append((nm, "%s.%s" % (q["ref"], q["n"]), err))
                continue
            stubs += 1
            fixed_t += t
            fixed_v += v
            items += _cu(board, t, v)
    fixed = base_items + _cu(board, fixed_t, fixed_v)
    routed, rips, queue = {}, {}, list(order)
    while queue:
        nm = queue.pop(0)
        others = [it for n2, cu in routed.items() if n2 != nm for it in cu[2]]
        t, v, f = R.route_net(nm, by_net[nm], wmap[nm], fixed + others, pref, 12.0)
        if f and budget > 0 and time.time() - t0 < 120:
            t0_, v0_, f0 = R.route_net(nm, by_net[nm], wmap[nm], fixed, pref, 12.0, soft=others)
            if len(f0) < len(f):
                hit = _conflicts(_cu(board, t0_, v0_), others, R.clr)
                if hit and all(rips.get(n2, 0) < 4 for n2 in hit):
                    for n2 in sorted(hit):
                        routed.pop(n2, None)
                        rips[n2] = rips.get(n2, 0) + 1
                        fails.pop(n2, None)
                        if n2 not in queue:
                            queue.append(n2)
                    budget -= len(hit)
                    t, v, f = t0_, v0_, f0
        routed[nm] = (t, v, _cu(board, t, v))
        if f:
            fails[nm] = f
        else:
            fails.pop(nm, None)
    tracks = fixed_t + [x for n2 in order if n2 in routed for x in routed[n2][0]]
    vias = fixed_v + [x for n2 in order if n2 in routed for x in routed[n2][1]]
    flat = [x for lst in fails.values() for x in lst]
    return len(flat), tracks, vias, flat, stubs


@tool("pcb_route", "Route a board made by pcb or kicad_board with a real grid router (A*, vias, rip-up passes): "
      "widths per net class (power/signal or per net, or from currents='VBAT=10A'), clearance=, layers=, "
      "plane='GND' pours a ground plane (bottom on 2 layers, inner on 4), via='0.6mm/0.3mm'; no crossings by design")
def pcb_route(ref=None, nets=None, widths=None, currents=None, clearance="0.2mm", layers=None, plane=None,
              via="0.6mm/0.3mm", grid="0.25mm", keep=0, passes=3, copper="1oz"):
    import time
    d, grp, board = find_board(ref)
    g = _len(grid, "grid", 0.05, 1.0)
    clr = _len(clearance, "clearance", 0.08, 2.0)
    vdr, vdia = _via(via)
    oz = _oz(copper)
    keep = units.boolean(keep, "keep")
    passes = max(1, min(8, int(passes)))
    edge = board.get("rules", {}).get("edge", 0.3)
    cl = cu_layers(board)
    planes = {}
    for item in eio._split(plane):
        nm, lay = item.split("=", 1) if "=" in item else (item, None)
        nm = nm.strip()
        _check_nets([nm], board)
        if lay is None:
            free_in = [x for x in cl[1:-1] if x not in planes.values()]
            lay = free_in[0] if free_in else ("B" if "B" not in planes.values() else "F")
        planes[nm] = _layer(lay, board)
    if len(set(planes.values())) < len(planes):
        raise ToolFailed("two planes on one layer", "give each plane its own layer, e.g. plane='GND=B; 3V3=F'")
    if layers:
        rl = [_layer(x, board) for x in re.split(r"[,; ]+", str(layers)) if x]
    else:
        rl = ["F", "B"] + [x for x in cl[1:-1] if x not in planes.values()]
    rl = [x for x in cl if x in rl]
    wmap, why = net_widths(board, widths, currents, oz)
    want = [x.strip() for x in re.split(r"[,;]", str(nets)) if x.strip()] if nets else None
    if want:
        _check_nets(want, board)
    t0 = time.time()
    snapped = 0
    if not keep:
        gx0 = math.floor(min(p[0] for p in board["outline"]) / g) * g
        gy0 = math.floor(min(p[1] for p in board["outline"]) / g) * g
        for p in board["parts"].values():
            nx_, ny_ = gx0 + round((p["x"] - gx0) / g) * g, gy0 + round((p["y"] - gy0) / g) * g
            if abs(nx_ - p["x"]) > 1e-6 or abs(ny_ - p["y"]) > 1e-6:
                p["x"], p["y"] = round(nx_, 4), round(ny_, 4)
                snapped += 1
    if want:
        todo = want
    elif keep:
        todo = sorted(_unrouted(connectivity(board)))
    else:
        todo = sorted(board["nets"])
    kept_t = [t for t in board.get("tracks", []) if t[0] not in todo]
    kept_v = [v for v in board.get("vias", []) if v[0] not in todo]
    board["zones"] = [z for z in board.get("zones", []) if z["net"] not in planes and z["layer"] not in
                      planes.values()] + [{"net": nm, "layer": l, "clearance": max(clr, 0.25)} for nm, l in planes.items()]
    board["rules"] = dict(board.get("rules", {}), clearance=clr, edge=edge, via=[vdr, vdia])
    pads = abs_pads(board)
    by_net = {}
    for q in pads:
        if q["net"]:
            by_net.setdefault(q["net"], []).append(q)
    grd = Grid(board, g)
    R = Router(board, grd, clr, edge, (vdr, vdia), rl, planes)
    pref = []
    for l in rl:
        base = {"F": (1.0, 1.5, 1.25), "B": (1.5, 1.0, 1.25)}.get(l, (1.0, 1.0, 1.1))
        k = 3.0 if l in planes.values() else 1.0
        pref.append(tuple(c * k for c in base))
    sig = [n for n in todo if n not in planes and len(by_net.get(n, [])) > 1]
    span = {n: (max(q["x"] for q in by_net[n]) - min(q["x"] for q in by_net[n]) +
                max(q["y"] for q in by_net[n]) - min(q["y"] for q in by_net[n])) for n in sig}
    order = sorted(sig, key=lambda n: (wmap[n] < 0.4, span[n]))
    best = None
    base_items = copper_items(dict(board, tracks=[], vias=[]))
    for _p in range(passes):
        res = _route_pass(R, board, order, by_net, wmap, base_items, kept_t, kept_v, planes, todo, pref, t0)
        if best is None or res[0] < best[0]:
            best = res
        if not res[0] or time.time() - t0 > 150:
            break
        bad = []
        for f in res[3]:
            if f[0] in order and f[0] not in bad:
                bad.append(f[0])
        order = bad + [n for n in order if n not in bad]
    nfail, tracks, vias, fails, stubs = best
    board["tracks"], board["vias"] = tracks, vias
    split = []
    items = copper_items(board)
    for z in board["zones"]:
        n_isl, _w, _dead = _islands(board, z, items)
        if n_isl > 1:   # the pour broke up: join its islands with tracks as well
            t, v, f = R.route_net(z["net"], by_net[z["net"]], wmap[z["net"]], items, pref, 12.0)
            board["tracks"] += t
            board["vias"] += v
            items = copper_items(board)
            split.append("%s plane came out in %d islands, joined with tracks%s" % (
                z["net"], n_isl, "" if not f else " (%d pads still apart)" % len(f)))
            fails += f
    conn = connectivity(board, items)
    left = _unrouted(conn)
    draw_board(d, grp, board)
    total = sum(math.hypot(t[4] - t[2], t[5] - t[3]) for t in board["tracks"])
    nconn = sum(len(by_net.get(n, [])) - 1 for n in todo if len(by_net.get(n, [])) > 1)
    miss = sum(left.get(n, 0) for n in todo)
    cls = sorted(set((("power" if eio._is_power(n) else "signal"), wmap[n]) for n in todo if n in wmap))
    summ = ("%s: routed %d of %d connections (%d nets) on %s with %d track segments (%.0f mm) and %d vias; widths %s; "
            "clearance %s" % (grp.Label, nconn - miss, nconn, len(todo), "+".join(
                {"F": "top", "B": "bottom"}.get(x, x) for x in rl), len(board["tracks"]), total, len(board["vias"]),
                ", ".join("%s %s" % (c, _mm(w)) for c, w in cls), _mm(clr)))
    if planes:
        summ += "; plane " + ", ".join("%s on %s" % (n, {"F": "top", "B": "bottom"}.get(l, l)) for n, l in planes.items())
        summ += " (%d via stubs)" % stubs
    if split:
        summ += "; " + "; ".join(split)
    if why:
        summ += "; widened for current: " + ", ".join("%s %s (%s)" % (n, _mm(wmap[n]), a) for n, a in why.items())
    if snapped:
        summ += "; %d parts nudged onto the %g mm grid" % (snapped, g)
    summ += "; %s" % ("all connected" if not left else "%d connections NOT routed (see unrouted; try passes=, a "
                                                          "finer grid=, layers=4 via pcb_edit, or move parts)" % miss)
    return {"id": grp.Label, "summary": summ, "routed": nconn - miss, "connections": nconn,
            "vias": len(board["vias"]), "length_mm": round(total, 1), "seconds": round(time.time() - t0, 1),
            "unrouted": [{"net": n, "groups": conn[n][:4]} for n in sorted(left)][:20],
            "failed": ["%s %s: %s" % f for f in fails][:20],
            "widths": {n: wmap[n] for n in sorted(wmap) if n in todo}}


# ================================================================== drc
def _neck(t, pads):
    """A track near a pad narrower than itself + clearance (the router's neck-down next to fine pads)."""
    for q in pads:
        if min(q["w"], q["h"]) < 1.2 and _seg_d((q["x"], q["y"]), (t[2], t[3]), (t[4], t[5])) <= \
                max(q["w"], q["h"]) / 2 + 1.5:
            return True
    return False


def _at(x, y):
    return "%.2f,%.2f" % (x, y)


@tool("drc", "PCB design rules check (read-only): clearance between nets, shorts, track width (also for current: "
      "currents='VBAT=10A'), drill sizes, annular rings, copper to board edge, unrouted nets, parts off the board, "
      "courtyard overlaps; limits default to JLCPCB-friendly values", mutates=False)
def drc(ref=None, clearance=None, min_width="0.15mm", min_drill="0.3mm", min_ring="0.13mm", edge=None, currents=None,
        copper="1oz", limit=40):
    _d, grp, board = find_board(ref)
    rules = board.get("rules", {})
    clr = units.length(clearance) if clearance else rules.get("clearance", 0.2)
    mw, md, mr = units.length(min_width), units.length(min_drill), units.length(min_ring)
    ed = units.length(edge) if edge else rules.get("edge", 0.3)
    oz = _oz(copper)
    if not 0.05 <= clr <= 5 or not 0.05 <= mw <= 5:
        raise ToolFailed("clearance/min_width out of range", "e.g. clearance=0.2mm min_width=0.15mm")
    cspec = _net_map(currents, board, "currents", "currents='VBAT=10A; 3V3=0.5A'")
    _check_nets(list(cspec), board)
    items = copper_items(board)
    issues = []

    def add(kind, what, x, y):
        issues.append({"kind": kind, "what": what, "at": _at(x, y)})

    def name(it):
        if it["kind"] == "pad":
            return "pad %s.%s (%s)" % (it["ref"], it["n"], it["net"] or "no net")
        if it["kind"] == "hole":
            return "hole %s" % _mm(it["drill"])
        return "%s %s" % (it["kind"], it["net"])
    for a, b in near_pairs(items, clr):
        A, B = items[a], items[b]
        if A["kind"] == "hole" and B["kind"] == "hole":
            continue
        if A["net"] and A["net"] == B["net"]:
            continue
        if A["kind"] == "pad" and B["kind"] == "pad" and A["ref"] == B["ref"] and A["n"] == B["n"]:
            continue
        common = set(A["layers"]) & set(B["layers"])
        if not common:
            continue
        gp = gap(A, B)
        if gp < clr - 1e-6:
            if "hole" in (A["kind"], B["kind"]):
                kind = "hole clearance"
            else:
                kind = "short" if gp <= 1e-6 else "clearance"
            px = (A["pts"][0][0] + B["pts"][0][0]) / 2
            py = (A["pts"][0][1] + B["pts"][0][1]) / 2
            add(kind, "%s and %s %s on %s (rule %s)" % (name(A), name(B), ("%s apart" % _mm(gp)) if gp > 0 else
                                                        "touch", "/".join(sorted(common)), _mm(clr)), px, py)
    cl = cu_layers(board)
    pads_by_net = {}
    for q in abs_pads(board):
        if q["net"]:
            pads_by_net.setdefault(q["net"], []).append(q)
    for t in board.get("tracks", []):
        need = mw
        why = "minimum"
        if t[0] in cspec:
            amps = float(re.sub(r"(?i)\s*a(mps?)?$", "", cspec[t[0]]))
            iw = ipc_width(amps, oz, inner=t[1] not in ("F", "B"))
            if iw > need:
                need, why = iw, "%gA (IPC-2221, %goz, 10C rise)" % (amps, oz)
        if t[6] < need - 1e-6 and why != "minimum" and t[6] >= mw and _neck(t, pads_by_net.get(t[0], [])):
            add("pad neck", "%s track %s on %s necks down at a pad smaller than the %s it needs for %s (short, "
                "accepted)" % (t[0], _mm(t[6]), t[1], _mm(need), why), (t[2] + t[4]) / 2, (t[3] + t[5]) / 2)
        elif t[6] < need - 1e-6:
            add("track width", "%s track %s on %s is thinner than %s for %s" % (
                t[0], _mm(t[6]), t[1], _mm(need), why), (t[2] + t[4]) / 2, (t[3] + t[5]) / 2)
        if t[1] not in cl:
            add("layer", "%s track on %s, which this board does not have" % (t[0], t[1]), t[2], t[3])
    for v in board.get("vias", []):
        if v[3] < md - 1e-6:
            add("drill", "via %s drill %s < %s" % (v[0], _mm(v[3]), _mm(md)), v[1], v[2])
        if (v[4] - v[3]) / 2 < mr - 1e-6:
            add("annular ring", "via %s ring %s < %s" % (v[0], _mm((v[4] - v[3]) / 2), _mm(mr)),
                v[1], v[2])
    for q in abs_pads(board):
        if q["drill"] and not q["np"]:
            ring = (min(q["w"], q["h"]) - q["drill"]) / 2
            if q["drill"] < md - 1e-6:
                add("drill", "pad %s.%s drill %s < %s" % (q["ref"], q["n"], _mm(q["drill"]),
                                                          _mm(md)), q["x"], q["y"])
            if ring < mr - 1e-6:
                add("annular ring", "pad %s.%s ring %s < %s" % (q["ref"], q["n"], _mm(ring),
                                                                _mm(mr)), q["x"], q["y"])
    outline = [tuple(p) for p in board["outline"]]
    for it in items:
        if it["kind"] == "hole":
            continue
        inside = all(_inside_poly(p, outline) for p in it["pts"])
        eg = _edge_gap(it, outline)
        if not inside or eg < ed - 1e-6:
            add("edge", "%s %s from the board edge (rule %s)" % (name(it), "outside the board" if not inside else
                                                                _mm(eg), _mm(ed)),
                it["pts"][0][0], it["pts"][0][1])
    boxes = {}
    for ref, p in board["parts"].items():
        x0, y0, x1, y1 = part_box(p)
        if not all(_inside_poly(c, outline) for c in ((x0, y0), (x1, y0), (x1, y1), (x0, y1))):
            add("part outside", "%s reaches past the board outline" % ref, p["x"], p["y"])
        boxes[ref] = part_box(p, 0.25)
    refs = sorted(boxes, key=eio._natural)
    for i, a in enumerate(refs):
        for b in refs[i + 1:]:
            A, B = boxes[a], boxes[b]
            if board["parts"][a].get("side", "F") != board["parts"][b].get("side", "F"):
                continue
            if A[0] < B[2] and B[0] < A[2] and A[1] < B[3] and B[1] < A[3]:
                add("courtyard", "%s and %s courtyards overlap" % (a, b), (max(A[0], B[0]) + min(A[2], B[2])) / 2,
                    (max(A[1], B[1]) + min(A[3], B[3])) / 2)
    conn = connectivity(board, items)
    for nm, groups in sorted(conn.items()):
        if len(groups) > 1:
            first = [it for it in items if it["kind"] == "pad" and "%s.%s" % (it["ref"], it["n"]) == groups[1][0]]
            x, y = (first[0]["x"], first[0]["y"]) if first else (0, 0)
            add("unrouted", "%s: %d separate pieces (%s)" % (nm, len(groups), " | ".join(
                ", ".join(g_[:4]) + ("..." if len(g_) > 4 else "") for g_ in groups[:3])), x, y)
    for z in board.get("zones", []):
        n_isl, _w, dead = _islands(board, z, items)
        if dead:
            issues.append({"kind": "dead copper", "what": "%s pour on %s has %d island(s) touching none of its pads or "
                                                          "vias (harmless; fabs keep them)" % (z["net"], z["layer"], dead)})
    counts = {}
    for x in issues:
        counts[x["kind"]] = counts.get(x["kind"], 0) + 1
    severe = sum(v for k, v in counts.items() if k not in ("dead copper", "pad neck"))
    summ = ", ".join("%d %s" % (v, k) for k, v in sorted(counts.items())) or "no errors"
    return {"id": grp.Label, "passed": severe == 0, "counts": counts, "issues": issues[:int(limit)],
            "more": max(0, len(issues) - int(limit)),
            "summary": "DRC of %s (%d parts, %d tracks, %d vias; clearance %s, min width %s, min drill %s, ring %s, "
                       "edge %s): %s" % (grp.Label, len(board["parts"]), len(board.get("tracks", [])),
                                         len(board.get("vias", [])), _mm(clr), _mm(mw), _mm(md), _mm(mr), _mm(ed),
                                         summ)}


# ================================================================== Gerber RS-274X / Excellon writers and readers
class Gerber:
    def __init__(self, function):
        self.func, self.ap, self.body, self.cur = function, {}, [], None

    @staticmethod
    def c(v):
        return int(round(v * 1e6))

    def _ap(self, kind, a, b=None):
        key = (kind, round(a, 4), None if b is None else round(b, 4))
        if key not in self.ap:
            self.ap[key] = 10 + len(self.ap)
        d = "D%d" % self.ap[key]
        if d != self.cur:
            self.body.append(d + "*")
            self.cur = d

    def flash(self, x, y):
        self.body.append("X%dY%dD03*" % (self.c(x), self.c(y)))

    def line(self, pts, w):
        if len(pts) < 2:
            return
        self._ap("C", w)
        self.body.append("X%dY%dD02*" % (self.c(pts[0][0]), self.c(pts[0][1])))
        for x, y in pts[1:]:
            self.body.append("X%dY%dD01*" % (self.c(x), self.c(y)))

    def region(self, pts):
        self.body.append("G36*")
        self.body.append("X%dY%dD02*" % (self.c(pts[0][0]), self.c(pts[0][1])))
        for x, y in list(pts[1:]) + [pts[0]]:
            self.body.append("X%dY%dD01*" % (self.c(x), self.c(y)))
        self.body.append("G37*")

    def polarity(self, dark):
        self.body.append("%LPD*%" if dark else "%LPC*%")

    def circle(self, x, y, dia):
        self._ap("C", dia)
        self.flash(x, y)

    def pad(self, q, grow=0.0):
        w, h = q["w"] + 2 * grow, q["h"] + 2 * grow
        if q["shape"] == "circle":
            self._ap("C", max(w, h))
        elif q.get("rot"):
            cs = [_rot(a, b, q["rot"]) for a, b in ((-w / 2, -h / 2), (w / 2, -h / 2), (w / 2, h / 2), (-w / 2, h / 2))]
            self.region([(q["x"] + a, q["y"] + b) for a, b in cs])
            return
        elif q["shape"] == "oval":
            self._ap("O", w, h)
        else:
            self._ap("R", w, h)
        self.flash(q["x"], q["y"])

    def text(self):
        head = ["G04 FreeCAD AI Bridge gerber_export*", "%TF.GenerationSoftware,FreeCAD,AI Bridge,1.0*%",
                "%%TF.FileFunction,%s*%%" % self.func, "%FSLAX46Y46*%", "%MOMM*%", "%LPD*%"]
        for (kind, a, b), n in sorted(self.ap.items(), key=lambda kv: kv[1]):
            head.append("%%ADD%d%s,%s*%%" % (n, kind, ("%.6f" % a) if b is None else "%.6fX%.6f" % (a, b)))
        return "\n".join(head + ["G01*"] + self.body + ["M02*"]) + "\n"


def parse_gerber(txt):
    """Read a Gerber file back: apertures, flashes, draws, regions, extents (mm) and any errors."""
    out = {"apertures": 0, "flashes": 0, "draws": 0, "regions": 0, "errors": [], "bbox": None}
    if "%FSLAX46Y46*%" not in txt or "%MOMM*%" not in txt:
        out["errors"].append("missing format/unit header")
    if not txt.rstrip().endswith("M02*"):
        out["errors"].append("no M02 end")
    aps = set(int(m) for m in re.findall(r"%ADD(\d+)[CROP],[\d.X]+\*%", txt))
    out["apertures"] = len(aps)
    cur, x, y, bb, inreg = None, 0, 0, [1e18, 1e18, -1e18, -1e18], False
    for cmd in re.sub(r"%[^%]*%", "", txt).replace("\n", "").split("*"):
        m = re.match(r"^D(\d+)$", cmd)
        if m and int(m.group(1)) >= 10:
            cur = int(m.group(1))
            if cur not in aps:
                out["errors"].append("aperture D%d used but not defined" % cur)
            continue
        if cmd == "G36":
            out["regions"] += 1
            inreg = True
        elif cmd == "G37":
            inreg = False
        m = re.match(r"^(?:X(-?\d+))?(?:Y(-?\d+))?D0([123])$", cmd)
        if m:
            x = int(m.group(1)) if m.group(1) else x
            y = int(m.group(2)) if m.group(2) else y
            op = m.group(3)
            if op == "3":
                out["flashes"] += 1
            elif op == "1":
                out["draws"] += 1
            if op in "13" and cur is None and not inreg:
                out["errors"].append("drawing before an aperture is chosen")
            bb = [min(bb[0], x), min(bb[1], y), max(bb[2], x), max(bb[3], y)]
    if bb[0] < 1e17:
        out["bbox"] = [round(v / 1e6, 4) for v in bb]
    return out


def excellon(holes, plated):
    """holes: [(x, y, drill)] -> Excellon text (metric, decimal coordinates)."""
    tools = sorted(set(round(d, 3) for _x, _y, d in holes))
    out = ["M48", "; DRILL file FreeCAD AI Bridge (%s)" % ("PTH" if plated else "NPTH"), "; FORMAT={-:-/ absolute / "
           "metric / decimal}", "; #@! TF.FileFunction,%s,1,%d,%s" % ("Plated" if plated else "NonPlated", 2,
                                                                       "PTH" if plated else "NPTH"), "FMAT,2", "METRIC"]
    out += ["T%dC%.3f" % (i + 1, d) for i, d in enumerate(tools)]
    out += ["%", "G90", "G05"]
    for i, d in enumerate(tools):
        out.append("T%d" % (i + 1))
        out += ["X%.3fY%.3f" % (x, y) for x, y, dd in holes if round(dd, 3) == d]
    out.append("M30")
    return "\n".join(out) + "\n"


def parse_excellon(txt):
    tools = {int(a): float(b) for a, b in re.findall(r"^T(\d+)C([\d.]+)$", txt, re.M)}
    hits, cur, errs = {}, None, []
    if not txt.startswith("M48") or not txt.rstrip().endswith("M30"):
        errs.append("missing M48 header or M30 end")
    body = txt.split("%", 1)[1] if "%" in txt else ""
    for line in body.splitlines():
        m = re.match(r"^T(\d+)$", line)
        if m:
            cur = int(m.group(1))
            if cur not in tools:
                errs.append("tool T%d not defined" % cur)
        elif re.match(r"^X-?[\d.]+Y-?[\d.]+$", line):
            hits[cur] = hits.get(cur, 0) + 1
    return {"tools": {k: tools[k] for k in sorted(tools)}, "hits": sum(hits.values()), "errors": errs}


def fab_files(board):
    """{file suffix: text} for every fabrication layer of a board."""
    cl = cu_layers(board)
    pads = abs_pads(board)
    items = copper_items(board)
    rules = board.get("rules", {})
    edge = rules.get("edge", 0.3)
    files = {}
    ext = {"F": "F_Cu.gtl", "B": "B_Cu.gbl"}
    for k, layer in enumerate(cl):
        g = Gerber("Copper,L%d,%s" % (k + 1, "Top" if layer == "F" else "Bot" if layer == "B" else "Inr"))
        for z in [z for z in board.get("zones", []) if z["layer"] == layer]:
            clr = z.get("clearance", 0.25)
            g.region([tuple(p) for p in (z.get("poly") or board["outline"])])
            g.polarity(False)
            ol = [tuple(p) for p in board["outline"]]
            g.line(ol + [ol[0]], 2 * edge)
            for it in items:
                if layer not in it["layers"] or it["net"] == z["net"]:
                    continue
                if it["kind"] == "pad":
                    q = next(p for p in pads if p["ref"] == it["ref"] and p["n"] == it["n"] and
                             abs(p["x"] - it["x"]) < 1e-9 and abs(p["y"] - it["y"]) < 1e-9)
                    g.pad(q, clr)
                elif it["kind"] == "track":
                    g.line(it["pts"], it["w"] + 2 * clr)
                else:
                    g.circle(it["pts"][0][0], it["pts"][0][1], 2 * it["r"] + 2 * clr)
            g.polarity(True)
        for q in pads:
            if layer in q["layers"] and not q["np"]:
                g.pad(q)
        for t in board.get("tracks", []):
            if t[1] == layer:
                g.line([(t[2], t[3]), (t[4], t[5])], t[6])
        for v in board.get("vias", []):
            g.circle(v[1], v[2], v[4])
        files[ext.get(layer, "%s_Cu.g%d" % (layer, k + 1))] = g.text()
    for side, sfx in (("F", "t"), ("B", "b")):
        m = Gerber("Soldermask,%s" % ("Top" if side == "F" else "Bot"))
        p = Gerber("Paste,%s" % ("Top" if side == "F" else "Bot"))
        for q in pads:
            if side in q["layers"]:
                m.pad(q, 0.05) if not q["np"] else m.circle(q["x"], q["y"], q["drill"])
                if not q["drill"]:
                    p.pad(q)
        files["%s_Mask.g%ss" % (side, sfx)] = m.text()
        files["%s_Paste.g%sp" % (side, sfx)] = p.text()
        s = Gerber("Legend,%s" % ("Top" if side == "F" else "Bot"))
        for sd, pl, w in silk_items(board):
            if sd == side:
                s.line(pl, w)
        files["%s_Silkscreen.g%so" % (side, sfx)] = s.text()
    e = Gerber("Profile,NP")
    ol = [tuple(p) for p in board["outline"]]
    e.line(ol + [ol[0]], 0.05)
    files["Edge_Cuts.gm1"] = e.text()
    pth = [(q["x"], q["y"], q["drill"]) for q in pads if q["drill"] and not q["np"]]
    pth += [(v[1], v[2], v[3]) for v in board.get("vias", [])]
    npth = [(x, y, dia) for x, y, dia in board.get("holes", [])] + [(q["x"], q["y"], q["drill"]) for q in pads if q["np"]]
    files["PTH.drl"] = excellon(pth, True)
    files["NPTH.drl"] = excellon(npth, False)
    return files


@tool("gerber_export", "Fabrication output for a board: Gerbers (RS-274X: copper with pours, mask, paste, silkscreen, "
      "outline), Excellon drill (PTH + NPTH), pick-and-place CSV and BOM CSV in JLCPCB format, zipped for "
      "JLCPCB/PCBWay; every file is read back and checked; path=folder", mutates=False)
def gerber_export(ref=None, path=None, zip=1, check=1):
    d, grp, board = find_board(ref)
    if not board.get("tracks") and any(len(v) > 1 for v in board["nets"].values()):
        raise ToolFailed("%s has no traces yet" % grp.Label, "route it first: pcb_route ref='%s'" % grp.Label)
    stem = re.sub(r"[^\w.-]+", "_", grp.Label).strip("_")
    if path:
        folder = os.path.expanduser(str(path))
        if folder.lower().endswith(".zip"):
            folder = folder[:-4]
    else:
        base = os.path.dirname(d.FileName) if d.FileName else tempfile.gettempdir()
        folder = os.path.join(base, stem + "-gerbers")
    os.makedirs(folder, exist_ok=True)
    files = fab_files(board)
    written = []
    for sfx, txt in files.items():
        p = os.path.join(folder, "%s-%s" % (stem, sfx))
        with open(p, "w", encoding="ascii") as f:
            f.write(txt)
        written.append(p)
    pp = os.path.join(folder, "%s-CPL.csv" % stem)
    with open(pp, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["Designator", "Mid X", "Mid Y", "Layer", "Rotation"])
        for ref_, p in sorted(board["parts"].items(), key=lambda kv: eio._natural(kv[0])):
            if str(p.get("pkg") or "").startswith("MOUNTINGHOLE"):
                continue
            w.writerow([ref_, "%.4fmm" % p["x"], "%.4fmm" % p["y"], "Top" if p.get("side", "F") == "F" else "Bottom",
                        "%g" % (float(p.get("rot", 0)) % 360)])
    written.append(pp)
    rows = {}
    for ref_, p in board["parts"].items():
        if str(p.get("pkg") or "").startswith("MOUNTINGHOLE"):
            continue
        rows.setdefault((p.get("value", ""), str(p.get("fid", "")).split(":")[-1], p.get("lcsc", "")), []).append(ref_)
    bp = os.path.join(folder, "%s-BOM.csv" % stem)
    with open(bp, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["Comment", "Designator", "Footprint", "LCSC Part #"])
        for (val, fp, lc), refs in sorted(rows.items(), key=lambda kv: eio._natural(sorted(kv[1], key=eio._natural)[0])):
            w.writerow([val, ",".join(sorted(refs, key=eio._natural)), fp, lc])
    written.append(bp)
    report, problems = {}, []
    if units.boolean(check, "check"):
        W = max(p[0] for p in board["outline"]) + 1
        H = max(p[1] for p in board["outline"]) + 1
        for p in written:
            if p.endswith(".drl"):
                r = parse_excellon(open(p).read())
                report[os.path.basename(p)] = "%d holes, %d sizes" % (r["hits"], len(r["tools"]))
            elif p.endswith(".csv"):
                continue
            else:
                r = parse_gerber(open(p).read())
                report[os.path.basename(p)] = "%d flashes, %d draws, %d regions" % (r["flashes"], r["draws"],
                                                                                    r["regions"])
                bb = r["bbox"]
                if bb and (bb[0] < -1e-3 - 1 or bb[1] < -1 or bb[2] > W + 1e-3 or bb[3] > H + 1e-3):
                    r["errors"].append("drawing reaches outside the board")
            problems += ["%s: %s" % (os.path.basename(p), e) for e in r["errors"]]
    zp = None
    if units.boolean(zip, "zip"):
        zp = folder.rstrip("/") + ".zip"
        with zipfile.ZipFile(zp, "w", zipfile.ZIP_DEFLATED) as z:
            for p in written:
                z.write(p, os.path.basename(p))
    cli = shutil.which("kicad-cli")
    W_, H_ = (max(p[i] for p in board["outline"]) - min(p[i] for p in board["outline"]) for i in (0, 1))
    if problems:
        raise ToolFailed("the files did not read back cleanly: %s" % "; ".join(problems[:5]),
                         "check the board with drc and report this")
    return {"id": grp.Label, "folder": folder, "zip": zp, "files": [os.path.basename(p) for p in written],
            "checked": report, "summary": "%s: %d fabrication files for a %.1f x %.1f mm %d-layer board (%d parts, %d "
                                         "holes) in %s%s; all Gerber/drill files read back OK%s" % (
                grp.Label, len(written), W_, H_, board.get("layers", 2), len(board["parts"]),
                sum(1 for _ in board.get("vias", [])) + len([q for q in abs_pads(board) if q["drill"]]) +
                len(board.get("holes", [])), folder, (", zipped: %s" % zp) if zp else "",
                "" if cli else " (kicad-cli not installed, so not cross-checked in KiCad)")}


# ================================================================== KiCad s-expressions
class Q(str):
    """A quoted atom."""


_TOK = re.compile(r'\(|\)|"(?:[^"\\]|\\.)*"|[^\s()]+')


def sexp_parse(txt):
    stack, cur = [], []
    for m in _TOK.finditer(txt):
        t = m.group(0)
        if t == "(":
            stack.append(cur)
            cur = []
        elif t == ")":
            if not stack:
                raise ToolFailed("unbalanced ')' in the KiCad file", "is it a real .kicad_pcb?")
            done, cur = cur, stack.pop()
            cur.append(done)
        elif t.startswith('"'):
            cur.append(Q(re.sub(r'\\(.)', r'\1', t[1:-1])))
        else:
            cur.append(t)
    if stack:
        raise ToolFailed("the KiCad file ends inside an open '('", "the file is cut short or not a KiCad file")
    return cur[0] if cur else []


def _atom(a):
    if isinstance(a, Q):
        return '"%s"' % a.replace("\\", "\\\\").replace('"', '\\"')
    if isinstance(a, float):
        return ("%.6f" % a).rstrip("0").rstrip(".")
    return str(a)


def sexp_write(node, ind=0):
    if not isinstance(node, list):
        return _atom(node)
    flat = all(not isinstance(x, list) for x in node) or (len(node) < 6 and all(
        not isinstance(x, list) or all(not isinstance(y, list) for y in x) for x in node) and ind > 2)
    if flat:
        return "(" + " ".join(sexp_write(x) if isinstance(x, list) else _atom(x) for x in node) + ")"
    head = [x for x in node if not isinstance(x, list)]
    kids = [x for x in node if isinstance(x, list)]
    return "(" + " ".join(_atom(x) for x in head) + "".join("\n" + "  " * (ind + 1) + sexp_write(k, ind + 1)
                                                            for k in kids) + "\n" + "  " * ind + ")"


def _get(node, key):
    for x in node:
        if isinstance(x, list) and x and x[0] == key:
            return x
    return None


def _all(node, key):
    return [x for x in node if isinstance(x, list) and x and x[0] == key]


def _num(node, key, i=1, default=0.0):
    x = _get(node, key)
    try:
        return float(x[i]) if x and len(x) > i else default
    except (TypeError, ValueError):
        return default


def _uid():
    return [ "uuid", Q(str(uuid.uuid4()))]


def _f(v):
    return float(round(v, 6))


def _arc_pts(a, m, b, n=12):
    """Points along a circle arc through a, m, b."""
    ax, ay = a
    bx, by = b
    mx, my = m
    d = 2 * (ax * (my - by) + mx * (by - ay) + bx * (ay - my))
    if abs(d) < 1e-12:
        return [a, b]
    ux = ((ax * ax + ay * ay) * (my - by) + (mx * mx + my * my) * (by - ay) + (bx * bx + by * by) * (ay - my)) / d
    uy = ((ax * ax + ay * ay) * (bx - mx) + (mx * mx + my * my) * (ax - bx) + (bx * bx + by * by) * (mx - ax)) / d
    r = math.hypot(ax - ux, ay - uy)
    t0, tm, t1 = (math.atan2(p[1] - uy, p[0] - ux) for p in (a, m, b))
    def norm(t):
        return (t - t0) % (2 * math.pi)
    sweep = norm(t1)
    if norm(tm) > sweep:
        sweep -= 2 * math.pi
    return [(ux + r * math.cos(t0 + sweep * k / n), uy + r * math.sin(t0 + sweep * k / n)) for k in range(n + 1)]


def _loops(segs, tol=0.01):
    """Chain [(p0, p1, [pts])] edge pieces into closed loops of points."""
    segs = list(segs)
    loops = []
    while segs:
        a, b, pts = segs.pop(0)
        loop = list(pts)
        changed = True
        while changed and math.hypot(loop[-1][0] - loop[0][0], loop[-1][1] - loop[0][1]) > tol:
            changed = False
            for k, (c, e, p2) in enumerate(segs):
                if math.hypot(c[0] - loop[-1][0], c[1] - loop[-1][1]) <= tol:
                    loop += p2[1:]
                elif math.hypot(e[0] - loop[-1][0], e[1] - loop[-1][1]) <= tol:
                    loop += p2[::-1][1:]
                else:
                    continue
                segs.pop(k)
                changed = True
                break
        if math.hypot(loop[-1][0] - loop[0][0], loop[-1][1] - loop[0][1]) <= tol:
            loops.append(loop[:-1])
    return loops


def _area(pts):
    return abs(sum(pts[i][0] * pts[(i + 1) % len(pts)][1] - pts[(i + 1) % len(pts)][0] * pts[i][1]
                   for i in range(len(pts)))) / 2


def kicad_edge(tree):
    """Edge.Cuts of a KiCad board as (outer loop, holes [(x, y, dia)], other inner loops), KiCad coordinates."""
    pieces, holes = [], []
    for it in tree:
        if not isinstance(it, list) or not it or not str(it[0]).startswith("gr_"):
            continue
        lay = _get(it, "layer")
        if not lay or lay[1] != "Edge.Cuts":
            continue
        k = it[0]
        st, en = _get(it, "start"), _get(it, "end")
        if k == "gr_line" and st and en:
            a, b = (float(st[1]), float(st[2])), (float(en[1]), float(en[2]))
            pieces.append((a, b, [a, b]))
        elif k == "gr_rect" and st and en:
            x0, y0, x1, y1 = float(st[1]), float(st[2]), float(en[1]), float(en[2])
            pieces.append(((x0, y0), (x0, y0), [(x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0)]))
        elif k == "gr_arc" and st and en and _get(it, "mid"):
            m = _get(it, "mid")
            a, b = (float(st[1]), float(st[2])), (float(en[1]), float(en[2]))
            pieces.append((a, b, _arc_pts(a, (float(m[1]), float(m[2])), b)))
        elif k == "gr_circle":
            c = _get(it, "center")
            if c and en:
                holes.append((float(c[1]), float(c[2]), 2 * math.hypot(float(en[1]) - float(c[1]),
                                                                       float(en[2]) - float(c[2]))))
        elif k == "gr_poly":
            pts = [(float(p[1]), float(p[2])) for p in _get(it, "pts") or [] if isinstance(p, list) and p[0] == "xy"]
            if pts:
                pieces.append((pts[0], pts[0], pts + [pts[0]]))
    loops = sorted(_loops(pieces), key=_area, reverse=True)
    return (loops[0] if loops else None), holes, loops[1:]


def board_from_kicad(tree, path):
    """Board data from a parsed .kicad_pcb (y flipped so the board reads the same way up in FreeCAD)."""
    outer, holes, _inner = kicad_edge(tree)
    fps = _all(tree, "footprint") + _all(tree, "module")
    if outer is None:
        pts = []
        for fp in fps:
            at = _get(fp, "at")
            if at:
                pts.append((float(at[1]), float(at[2])))
        if not pts:
            raise ToolFailed("no board outline (Edge.Cuts) and no footprints in %s" % path,
                             "draw the outline on Edge.Cuts in KiCad first")
        x0, y0, x1, y1 = min(p[0] for p in pts) - 5, min(p[1] for p in pts) - 5, max(p[0] for p in pts) + 5, max(
            p[1] for p in pts) + 5
        outer = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    OX, OY = min(p[0] for p in outer), max(p[1] for p in outer)

    def tf(x, y):
        return round(x - OX, 4), round(OY - y, 4)
    gen = _get(tree, "general")
    T = _num(gen, "thickness", default=1.6) if gen else 1.6
    sig = [l for l in (_get(tree, "layers") or [])[1:] if isinstance(l, list) and len(l) > 2 and
           str(l[1]).endswith(".Cu")]
    nl = max(2, len(sig))
    names = {}
    for n in _all(tree, "net"):
        if len(n) > 2:
            names[str(n[1])] = str(n[2])

    def netname(node):
        x = _get(node, "net")
        if not x:
            return None
        if len(x) > 2:
            return str(x[2]) or None
        return names.get(str(x[1])) or None
    lmap = {"F.Cu": "F", "B.Cu": "B"}
    lmap.update({"In%d.Cu" % i: "In%d" % i for i in range(1, 31)})
    parts, nets = {}, {}
    for k, fp in enumerate(fps):
        at = _get(fp, "at")
        fx, fy, frot = float(at[1]), float(at[2]), float(at[3]) if len(at) > 3 else 0.0
        side = "B" if (_get(fp, "layer") or [0, "F.Cu"])[1] == "B.Cu" else "F"
        ref, val = None, ""
        for pr in _all(fp, "property") + _all(fp, "fp_text"):
            key = str(pr[1]).lower()
            if key == "reference":
                ref = str(pr[2])
            elif key == "value":
                val = str(pr[2])
        ref = ref or "FP%d" % (k + 1)
        while ref in parts:
            ref += "_"
        pads = []
        for pd in _all(fp, "pad"):
            pa, sz = _get(pd, "at"), _get(pd, "size")
            if not pa or not sz:
                continue
            dr = _get(pd, "drill")
            drill = 0.0
            if dr:
                nums = [x for x in dr[1:] if not isinstance(x, list) and str(x) != "oval"]
                drill = float(nums[0]) if nums else 0.0
            prot = (float(pa[3]) if len(pa) > 3 else 0.0) - frot
            shape = {"circle": "circle", "oval": "oval", "rect": "rect", "roundrect": "roundrect"}.get(str(pd[3]), "rect")
            q = _pad(pd[1], float(pa[1]), -float(pa[2]), float(sz[1]), float(sz[2]), shape, drill,
                     str(pd[2]) == "np_thru_hole")
            if prot % 360:
                q["rot"] = prot % 360
            if str(pd[2]) == "smd" and side == "B":
                q["layer"] = "B"
            pads.append(q)
            nm = netname(pd)
            if nm:
                nodes = nets.setdefault(nm, [])
                if [ref, str(pd[1])] not in nodes:
                    nodes.append([ref, str(pd[1])])
        xs, ys = [], []
        for layset in (("F.Fab", "B.Fab"), ("F.CrtYd", "B.CrtYd")):
            for g_ in _all(fp, "fp_line") + _all(fp, "fp_rect"):
                lay = _get(g_, "layer")
                if lay and str(lay[1]) in layset:
                    for key in ("start", "end"):
                        p_ = _get(g_, key)
                        if p_:
                            xs.append(float(p_[1]))
                            ys.append(-float(p_[2]))
            if xs:
                break
        if not xs:
            xs = [q["x"] + s * q["w"] / 2 for q in pads for s in (-1, 1)] or [-1, 1]
            ys = [q["y"] + s * q["h"] / 2 for q in pads for s in (-1, 1)] or [-1, 1]
        x, y = tf(fx, fy)
        name = str(fp[1]) if len(fp) > 1 else ""
        pk = pkg_from_fid(name)
        parts[ref] = {"type": "kicad", "value": val, "fid": name, "pkg": pk["name"] if pk else None, "x": x, "y": y,
                      "rot": frot % 360, "side": side, "body": [round(max(xs) - min(xs), 3) or 1,
                                                               round(max(ys) - min(ys), 3) or 1,
                                                               (pk or {}).get("body", (0, 0, 1.5))[2] or 0.0],
                      "pads": pads}
    tracks = []
    for sg in _all(tree, "segment"):
        st, en, lay = _get(sg, "start"), _get(sg, "end"), _get(sg, "layer")
        if st and en and lay and str(lay[1]) in lmap:
            tracks.append([netname(sg) or "", lmap[str(lay[1])]] + list(tf(float(st[1]), float(st[2]))) +
                          list(tf(float(en[1]), float(en[2]))) + [_num(sg, "width", default=0.25)])
    vias = []
    for v in _all(tree, "via"):
        at = _get(v, "at")
        if at:
            vias.append([netname(v) or "", *tf(float(at[1]), float(at[2])), _num(v, "drill", default=0.3),
                         _num(v, "size", default=0.6)])
    zones, keepouts = [], []
    for z in _all(tree, "zone"):
        pol = _get(z, "polygon")
        pts = [tf(float(p[1]), float(p[2])) for p in (_get(pol, "pts") or []) if isinstance(p, list) and p[0] == "xy"] \
            if pol else []
        lays = [lmap[str(l)] for l in ((_get(z, "layers") or [])[1:] + (_get(z, "layer") or [])[1:]) if str(l) in lmap]
        if _get(z, "keepout") and pts:
            keepouts.append({"poly": [list(p) for p in pts], "layers": lays or ["F", "B"]})
        elif pts and netname(z):
            for l in lays:
                zones.append({"net": netname(z), "layer": l, "clearance": 0.25, "poly": [list(p) for p in pts]})
    outline = [list(tf(x, y)) for x, y in outer][::-1]
    return {"v": 1, "sheet": None, "w": round(max(p[0] for p in outline), 4), "h": round(max(p[1] for p in outline), 4),
            "t": T, "layers": nl if nl in (2, 4, 6) else 4, "outline": outline,
            "holes": [list(tf(x, y)) + [dia] for x, y, dia in holes], "parts": parts, "nets": nets, "tracks": tracks,
            "vias": vias, "zones": zones, "texts": [], "keepouts": keepouts, "mask": "green",
            "kicad": {"path": path, "origin": [OX, OY]}}


LAYER_DEFS = [("0", "F.Cu", "signal"), ("31", "B.Cu", "signal"), ("34", "B.Paste", "user"), ("35", "F.Paste", "user"),
              ("36", "B.SilkS", "user", "B.Silkscreen"), ("37", "F.SilkS", "user", "F.Silkscreen"),
              ("38", "B.Mask", "user"), ("39", "F.Mask", "user"), ("44", "Edge.Cuts", "user"),
              ("46", "B.CrtYd", "user", "B.Courtyard"), ("47", "F.CrtYd", "user", "F.Courtyard"),
              ("48", "B.Fab", "user"), ("49", "F.Fab", "user")]
KL = {"F": "F.Cu", "B": "B.Cu", "In1": "In1.Cu", "In2": "In2.Cu", "In3": "In3.Cu", "In4": "In4.Cu"}


def _origin(board):
    k = board.get("kicad") or {}
    return k.get("origin") or [100.0, 100.0 + max(p[1] for p in board["outline"])]


def _edge_items(board, OX, OY):
    out = []
    ol = board["outline"]
    for i in range(len(ol)):
        a, b = ol[i], ol[(i + 1) % len(ol)]
        out.append(["gr_line", ["start", _f(a[0] + OX), _f(OY - a[1])], ["end", _f(b[0] + OX), _f(OY - b[1])],
                    ["stroke", ["width", 0.05], ["type", "default"]], ["layer", Q("Edge.Cuts")], _uid()])
    return out


def _hole_fp(x, y, dia, OX, OY, k):
    return ["footprint", Q("MountingHole:MountingHole_%gmm" % dia), ["layer", Q("F.Cu")], _uid(),
            ["at", _f(x + OX), _f(OY - y)],
            ["property", Q("Reference"), Q("H%d" % k), ["at", 0, _f(-dia / 2 - 1.5), 0], ["layer", Q("F.SilkS")],
             ["hide", "yes"], _uid(), ["effects", ["font", ["size", 1, 1], ["thickness", 0.15]]]],
            ["property", Q("Value"), Q("MountingHole"), ["at", 0, _f(dia / 2 + 1.5), 0], ["layer", Q("F.Fab")], _uid(),
             ["effects", ["font", ["size", 1, 1], ["thickness", 0.15]]]],
            ["attr", "exclude_from_pos_files", "exclude_from_bom"],
            ["pad", Q(""), "np_thru_hole", "circle", ["at", 0, 0], ["size", _f(dia), _f(dia)], ["drill", _f(dia)],
             ["layers", Q("*.Cu"), Q("*.Mask")], _uid()]]


def _keepout_zone(k, OX, OY):
    lays = [KL[l] for l in k.get("layers", ["F", "B"]) if l in KL]
    return ["zone", ["net", 0], ["net_name", Q("")], ["layers"] + [Q(l) for l in lays], _uid(), ["name", Q("keepout")],
            ["hatch", "edge", 0.5], ["connect_pads", ["clearance", 0]], ["min_thickness", 0.25],
            ["filled_areas_thickness", "no"],
            ["keepout", ["tracks", "not_allowed"], ["vias", "not_allowed"], ["pads", "not_allowed"],
             ["copperpour", "not_allowed"], ["footprints", "not_allowed"]],
            ["fill", ["thermal_gap", 0.5], ["thermal_bridge_width", 0.5]],
            ["polygon", ["pts"] + [["xy", _f(x + OX), _f(OY - y)] for x, y in k["poly"]]]]


def board_to_kicad(board):
    """A complete KiCad 8 .kicad_pcb tree for the board: layers, nets, footprints with pads, tracks, vias, zones."""
    OX, OY = _origin(board)
    cl = cu_layers(board)
    layers = [list(LAYER_DEFS[0])] + [[str(i), "In%d.Cu" % i, "signal"] for i in range(1, len(cl) - 1)] + \
        [list(x) for x in LAYER_DEFS[1:]]
    nets = sorted(board["nets"]) + sorted(set(t[0] for t in board.get("tracks", []) + board.get("vias", []) if t[0])
                                          - set(board["nets"]))
    nid = {n: i + 1 for i, n in enumerate(nets)}
    tree = ["kicad_pcb", ["version", "20240108"], ["generator", Q("freecad_aibridge")], ["generator_version", Q("1.0")],
            ["general", ["thickness", _f(board["t"])], ["legacy_teardrops", "no"]], ["paper", Q("A4")],
            ["layers"] + [[int(l[0]), Q(l[1]), l[2]] + ([Q(l[3])] if len(l) > 3 else []) for l in layers],
            ["setup", ["pad_to_mask_clearance", 0]], ["net", 0, Q("")]]
    tree += [["net", nid[n], Q(n)] for n in nets]
    net_of = {(r, str(n)): nm for nm, nodes in board["nets"].items() for r, n in nodes}
    for ref, p in sorted(board["parts"].items(), key=lambda kv: eio._natural(kv[0])):
        side = p.get("side", "F")
        cu = "F.Cu" if side == "F" else "B.Cu"
        pre = side + "."
        bx, by, _bh = p.get("body", (1, 1, 1))
        fp = ["footprint", Q(p.get("fid") or "AIBridge:" + ref), ["layer", Q(cu)], _uid(),
              ["at", _f(p["x"] + OX), _f(OY - p["y"])] + ([_f(p["rot"])] if p.get("rot") else []),
              ["property", Q("Reference"), Q(ref), ["at", 0, _f(-by / 2 - 1.2), 0], ["layer", Q(pre + "SilkS")], _uid(),
               ["effects", ["font", ["size", 1, 1], ["thickness", 0.15]]]],
              ["property", Q("Value"), Q(p.get("value", "")), ["at", 0, _f(by / 2 + 1.2), 0], ["layer", Q(pre + "Fab")],
               _uid(), ["effects", ["font", ["size", 1, 1], ["thickness", 0.15]]]]]
        pads = part_pads(ref, p)
        fp.append(["attr", "smd" if pads and all(not q.get("drill") for q in pads) else "through_hole"])
        fp.append(["fp_rect", ["start", _f(-bx / 2), _f(-by / 2)], ["end", _f(bx / 2), _f(by / 2)],
                   ["stroke", ["width", 0.1], ["type", "solid"]], ["fill", "none"], ["layer", Q(pre + "Fab")], _uid()])
        ex, ey = extent(pads, (bx, by))
        fp.append(["fp_rect", ["start", _f(-ex - 0.25), _f(-ey - 0.25)], ["end", _f(ex + 0.25), _f(ey + 0.25)],
                   ["stroke", ["width", 0.05], ["type", "solid"]], ["fill", "none"], ["layer", Q(pre + "CrtYd")], _uid()])
        for q in pads:
            ang = (float(p.get("rot", 0)) + float(q.get("rot", 0))) % 360
            if q.get("np"):
                kind, lays = "np_thru_hole", [Q("*.Cu"), Q("*.Mask")]
            elif q.get("drill"):
                kind, lays = "thru_hole", [Q("*.Cu"), Q("*.Mask")]
            else:
                kind, lays = "smd", [Q(cu), Q(pre + "Paste"), Q(pre + "Mask")]
            pad = ["pad", Q(q["n"]), kind, q.get("shape", "rect"), ["at", _f(q["x"]), _f(-q["y"])] +
                   ([_f(ang)] if ang else []), ["size", _f(q["w"]), _f(q["h"])]]
            if q.get("drill"):
                pad.append(["drill", _f(q["drill"])])
            pad.append(["layers"] + lays)
            if q.get("shape") == "roundrect":
                pad.append(["roundrect_rratio", 0.25])
            nm = net_of.get((ref, str(q["n"])))
            if nm:
                pad.append(["net", nid[nm], Q(nm)])
            pad.append(_uid())
            fp.append(pad)
        tree.append(fp)
    for k, (x, y, dia) in enumerate(board.get("holes", [])):
        tree.append(_hole_fp(x, y, dia, OX, OY, k + 1))
    tree += _edge_items(board, OX, OY)
    for t in board.get("texts", []):
        tree.append(["gr_text", Q(t["text"]), ["at", _f(t["x"] + OX), _f(OY - t["y"])],
                     ["layer", Q("F.SilkS" if t.get("layer", "F") == "F" else "B.SilkS")], _uid(),
                     ["effects", ["font", ["size", _f(t.get("size", 1.5)), _f(t.get("size", 1.5))],
                                  ["thickness", 0.15]], ["justify", "left", "bottom"] +
                      (["mirror"] if t.get("layer") == "B" else [])]])
    for t in board.get("tracks", []):
        tree.append(["segment", ["start", _f(t[2] + OX), _f(OY - t[3])], ["end", _f(t[4] + OX), _f(OY - t[5])],
                     ["width", _f(t[6])], ["layer", Q(KL[t[1]])], ["net", nid.get(t[0], 0)], _uid()])
    for v in board.get("vias", []):
        tree.append(["via", ["at", _f(v[1] + OX), _f(OY - v[2])], ["size", _f(v[4])], ["drill", _f(v[3])],
                     ["layers", Q("F.Cu"), Q("B.Cu")], ["net", nid.get(v[0], 0)], _uid()])
    for z in board.get("zones", []):
        poly = z.get("poly") or board["outline"]
        tree.append(["zone", ["net", nid.get(z["net"], 0)], ["net_name", Q(z["net"])], ["layer", Q(KL[z["layer"]])],
                     _uid(), ["hatch", "edge", 0.5], ["connect_pads", ["clearance", _f(z.get("clearance", 0.25))]],
                     ["min_thickness", 0.25], ["filled_areas_thickness", "no"],
                     ["fill", "yes", ["thermal_gap", 0.5], ["thermal_bridge_width", 0.5]],
                     ["polygon", ["pts"] + [["xy", _f(x + OX), _f(OY - y)] for x, y in poly]]])
    for k in board.get("keepouts", []):
        tree.append(_keepout_zone(k, OX, OY))
    return tree


def _outline_from(ref, at_z=None):
    """(outline points, holes) from a FreeCAD object: a sketch/wire/face as drawn, or a solid's cross-section
    (an enclosure: the largest inner loop, i.e. inside its walls)."""
    import Part
    o = _obj(ref)
    sh = getattr(o, "Shape", None)
    if sh is None or sh.isNull():
        raise ToolFailed("%s has no shape" % o.Label, "give a sketch, a face or a solid (the enclosure)")
    if sh.Solids:
        bb = sh.BoundBox
        z = units.length(at_z) if at_z is not None else bb.ZMin + min(3.0, bb.ZLength / 2)
        wires = [w for w in sh.slice(Vector(0, 0, 1), z)]
    else:
        wires = list(sh.Wires) or [Part.Wire(Part.__sortEdges__(sh.Edges))]
    loops = []
    holes = []
    for w in wires:
        es = w.Edges
        if len(es) == 1 and hasattr(es[0].Curve, "Radius") and es[0].isClosed():
            c = es[0].Curve.Center
            holes.append([round(c.x, 4), round(c.y, 4), round(2 * es[0].Curve.Radius, 4)])
            continue
        pts = [(round(v.x, 4), round(v.y, 4)) for v in w.discretize(Deflection=0.05)]
        if len(pts) > 2 and math.hypot(pts[0][0] - pts[-1][0], pts[0][1] - pts[-1][1]) < 1e-3:
            pts = pts[:-1]
        if len(pts) >= 3:
            loops.append(pts)
    if not loops:
        raise ToolFailed("no closed outline found in %s" % o.Label, "give a closed sketch/face, or at_z= through the "
                                                                    "enclosure walls")
    loops.sort(key=_area, reverse=True)
    pick = loops[1] if sh.Solids and len(loops) > 1 else loops[0]
    return pick, holes


def _reframe(board, pts, holes):
    """Put a new outline into the board frame; parts keep their place relative to the outline's lower-left."""
    x0, y0 = min(p[0] for p in pts), min(p[1] for p in pts)
    out = [[round(x - x0, 4), round(y - y0, 4)] for x, y in pts]
    if _area(out) and sum(out[i][0] * out[(i + 1) % len(out)][1] - out[(i + 1) % len(out)][0] * out[i][1]
                          for i in range(len(out))) < 0:
        out = out[::-1]
    return out, [[round(x - x0, 4), round(y - y0, 4), d_] for x, y, d_ in holes]


@tool("kicad_board", "KiCad .kicad_pcb boards: action=open (read a real board: outline, footprints with pads, tracks, "
      "vias, zones -> 3D board), write (save the board as a new .kicad_pcb), push (put the outline, mounting holes and "
      "keep-outs into an existing file, e.g. from an enclosure: outline=<object>), pull/push_positions (sync part "
      "positions both ways)")
def kicad_board(action="open", path=None, ref=None, outline=None, at_z=None, holes=None, keepouts=None, name=None):
    act = str(action).lower()
    acts = ("open", "write", "push", "pull_positions", "push_positions")
    if act not in acts:
        raise ToolFailed("unknown action %r" % action, "actions: " + ", ".join(acts))
    if act != "write" and not path:
        raise ToolFailed("give path=<file>.kicad_pcb", "e.g. kicad_board action=%s path=~/kicad/fc/fc.kicad_pcb" % act)
    p = os.path.expanduser(str(path)) if path else None
    if p and act != "write" and not os.path.isfile(p):
        raise ToolFailed("no file %s" % p, "give the full path of the .kicad_pcb")
    if act == "open":
        tree = sexp_parse(open(p, encoding="utf-8").read())
        if not tree or tree[0] != "kicad_pcb":
            raise ToolFailed("%s is not a KiCad board file" % p, "KiCad boards start with (kicad_pcb ...")
        board = board_from_kicad(tree, p)
        d = _doc()
        label = name or "PCB " + os.path.splitext(os.path.basename(p))[0]
        grp = board_group(d, label)
        draw_board(d, grp, board)
        conn = _unrouted(connectivity(board))
        return {"id": grp.Label, "parts": len(board["parts"]), "summary": "%s: opened %s, a %.1f x %.1f x %g mm %d-layer "
                "board with %d footprints, %d pads, %d nets, %d track segments, %d vias, %d zones%s" % (
                    grp.Label, os.path.basename(p), board["w"], board["h"], board["t"], board["layers"],
                    len(board["parts"]), len(abs_pads(board)), len(board["nets"]), len(board["tracks"]),
                    len(board["vias"]), len(board["zones"]),
                    "; %d nets not fully routed" % len(conn) if conn else "; fully routed")}
    d, grp, board = find_board(ref)
    if act == "write":
        out = p or os.path.join(os.path.dirname(d.FileName) if d.FileName else tempfile.gettempdir(),
                                re.sub(r"[^\w.-]+", "_", grp.Label).strip("_") + ".kicad_pcb")
        if not out.endswith(".kicad_pcb"):
            out += ".kicad_pcb"
        os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
        txt = sexp_write(board_to_kicad(board)) + "\n"
        with open(out, "w", encoding="utf-8") as f:
            f.write(txt)
        back = board_from_kicad(sexp_parse(txt), out)
        ok = (len(back["parts"]) == len(board["parts"]) + len(board.get("holes", [])) and
              len(back["tracks"]) == len(board.get("tracks", [])) and len(back["vias"]) == len(board.get("vias", [])))
        if not ok:
            raise ToolFailed("the written file did not read back the same", "report this; the file is at %s" % out)
        board["kicad"] = {"path": out, "origin": _origin(board)}
        store(grp, board)
        return {"id": grp.Label, "path": out, "summary": "%s written to %s (KiCad 8 format): %d footprints, %d nets, "
                "%d track segments, %d vias, %d zones; read back OK%s" % (
                    grp.Label, out, len(board["parts"]), len(board["nets"]), len(board.get("tracks", [])),
                    len(board.get("vias", [])), len(board.get("zones", [])),
                    "" if shutil.which("kicad-cli") else " (kicad-cli not installed: open it in KiCad to confirm)")}
    tree = sexp_parse(open(p, encoding="utf-8").read())
    if not tree or tree[0] != "kicad_pcb":
        raise ToolFailed("%s is not a KiCad board file" % p, "KiCad boards start with (kicad_pcb ...")
    fileb = board_from_kicad(tree, p)
    OX, OY = fileb["kicad"]["origin"]
    if act == "pull_positions":
        moved = []
        for r, fpp in fileb["parts"].items():
            if r in board["parts"]:
                bp = board["parts"][r]
                nx, ny = fpp["x"], fpp["y"]
                if (abs(bp["x"] - nx) > 1e-4 or abs(bp["y"] - ny) > 1e-4 or
                        abs(float(bp.get("rot", 0)) - fpp["rot"]) > 1e-3 or bp.get("side", "F") != fpp["side"]):
                    moved.append(r)
                    bp.update(x=nx, y=ny, rot=fpp["rot"], side=fpp["side"])
        missing = sorted(set(board["parts"]) - set(fileb["parts"]), key=eio._natural)
        board["kicad"] = {"path": p, "origin": [OX, OY]}
        draw_board(d, grp, board)
        return {"id": grp.Label, "moved": moved, "summary": "%s: %d parts took their KiCad positions (%s)%s" % (
            grp.Label, len(moved), ", ".join(moved[:12]) or "none changed",
            "; not in the file: " + ", ".join(missing[:10]) if missing else "")}
    if act == "push_positions":
        moved = []
        for fp in _all(tree, "footprint") + _all(tree, "module"):
            r = next((str(pr[2]) for pr in _all(fp, "property") + _all(fp, "fp_text")
                      if str(pr[1]).lower() == "reference"), None)
            if r in board["parts"]:
                bp = board["parts"][r]
                at = _get(fp, "at")
                new = ["at", _f(bp["x"] + OX), _f(OY - bp["y"])] + ([_f(bp["rot"])] if bp.get("rot") else [])
                old = [float(x) for x in at[1:]]
                if [round(x, 4) for x in old[:2]] != [round(x, 4) for x in new[1:3]] or \
                        round(old[2] if len(old) > 2 else 0, 3) != round(float(bp.get("rot", 0)), 3):
                    moved.append(r)
                    at[:] = new
        _save_kicad(tree, p)
        return {"id": grp.Label, "moved": moved, "path": p, "summary": "%d footprint positions written to %s (%s); a "
                "backup is next to it (.bak); pads move with their footprints, tracks to them must be redone in KiCad"
                % (len(moved), os.path.basename(p), ", ".join(moved[:12]) or "none changed")}
    # push: outline / holes / keep-outs into an existing board file
    if outline is None and holes is None and keepouts is None:
        raise ToolFailed("push needs outline=, holes= or keepouts=", "outline=board (this board's own outline) or "
                         "outline=<enclosure/sketch label>; holes='x,y,dia; ...'; keepouts='x,y; x,y; ...'")
    pts, hs = None, []
    if outline is not None:
        if str(outline).lower() == "board":
            pts, hs = [tuple(q) for q in board["outline"]], [list(h) for h in board.get("holes", [])]
        else:
            pts, hs = _outline_from(outline, at_z)
            pts, hs = _reframe(board, pts, hs)
    for item in eio._split(holes):
        v = [units.length(x) for x in item.split(",")]
        if len(v) != 3 or v[2] <= 0:
            raise ToolFailed("hole %r should be 'x,y,diameter'" % item, "e.g. holes='4mm,4mm,3.2mm; 56mm,4mm,3.2mm'")
        hs.append(v)
    kos = []
    for item in ([keepouts] if keepouts and "|" not in str(keepouts) else str(keepouts or "").split("|")):
        if item and str(item).strip():
            poly = [[units.point(x.strip()).x, units.point(x.strip()).y] for x in str(item).split(";") if x.strip()]
            if len(poly) < 3:
                raise ToolFailed("a keep-out needs 3+ points", "keepouts='10,10; 20,10; 20,20; 10,20' ('|' between areas)")
            kos.append({"poly": poly, "layers": ["F", "B"]})
    keep = []
    for it in tree:
        if isinstance(it, list) and it and str(it[0]).startswith("gr_") and pts is not None:
            lay = _get(it, "layer")
            if lay and lay[1] == "Edge.Cuts":
                continue
        keep.append(it)
    tree[:] = keep
    bb = {"outline": pts or [tuple(q) for q in fileb["outline"]]}
    if pts is not None:
        tree += _edge_items(bb, OX, OY)
    for k, (x, y, dia) in enumerate(hs):
        tree.append(_hole_fp(x, y, dia, OX, OY, 900 + k))
    for k in kos:
        tree.append(_keepout_zone(k, OX, OY))
    _save_kicad(tree, p)
    back = board_from_kicad(sexp_parse(open(p, encoding="utf-8").read()), p)
    if pts is not None:
        board["outline"] = [list(q) for q in pts]
        xs, ys = [q[0] for q in pts], [q[1] for q in pts]
        board["w"], board["h"] = round(max(xs) - min(xs), 4), round(max(ys) - min(ys), 4)
    board["keepouts"] = board.get("keepouts", []) + kos
    board["kicad"] = {"path": p, "origin": [OX, OY]}
    draw_board(d, grp, board)
    return {"id": grp.Label, "path": p, "summary": "pushed to %s: %s%d mounting holes, %d keep-outs; the file reads "
            "back with a %.1f x %.1f mm outline (backup: %s.bak)" % (
                os.path.basename(p), ("outline of %d points, " % len(pts)) if pts else "", len(hs), len(kos),
                back["w"], back["h"], os.path.basename(p))}


def _save_kicad(tree, p):
    shutil.copyfile(p, p + ".bak")
    with open(p, "w", encoding="utf-8") as f:
        f.write(sexp_write(tree) + "\n")


# ================================================================== realistic 3D packages, built from the land pattern
TIN, GOLD, BLACK = (0.82, 0.82, 0.84), (0.9, 0.72, 0.3), (0.1, 0.1, 0.11)
LED_COL = {"red": (0.9, 0.1, 0.1), "green": (0.1, 0.8, 0.2), "blue": (0.15, 0.35, 0.95), "yellow": (0.95, 0.85, 0.1),
           "white": (0.95, 0.95, 0.95), "orange": (1.0, 0.5, 0.05)}


def _box(x0, y0, z0, x1, y1, z1):
    import Part
    return Part.makeBox(max(x1 - x0, 1e-3), max(y1 - y0, 1e-3), max(z1 - z0, 1e-3), Vector(x0, y0, z0))


def _gull(q, bx, by, h, t=0.15):
    """A gull-wing lead from the body edge down onto its own pad (foot inside the pad)."""
    import Part
    ax_x = abs(q["x"]) / (bx / 2) >= abs(q["y"]) / (by / 2)
    c = abs(q["x"]) if ax_x else abs(q["y"])
    L, W = (q["w"], q["h"]) if ax_x else (q["h"], q["w"])
    e = min((bx if ax_x else by) / 2, c - L * 0.25 - 0.2)
    lw = min(W * 0.7, 0.5 if W < 1 else W * 0.7)
    f0 = max(c - L * 0.25, min(e + 0.15, c))
    f1 = c + L * 0.3
    zt = min(h * 0.45, 0.6)
    sh = e + (f0 - e) * 0.4
    prof = [(e - 0.05, zt), (sh, zt), (f0, t), (f1, t), (f1, 0.0), (f0 - t * 0.6, 0.0), (sh - t * 0.6, zt - t),
            (e - 0.05, zt - t)]
    f = Part.Face(Part.makePolygon([Vector(a, -lw / 2, z) for a, z in prof] + [Vector(prof[0][0], -lw / 2, prof[0][1])]))
    s = f.extrude(Vector(0, lw, 0))
    ang = (0 if q["x"] > 0 else 180) if ax_x else (90 if q["y"] > 0 else 270)
    s.rotate(Vector(0, 0, 0), Vector(0, 0, 1), ang)
    s.translate(Vector(0, q["y"], 0) if ax_x else Vector(q["x"], 0, 0))
    return s


def _pin(q, z0, z1):
    import Part
    r = min(q["drill"] * 0.45, 0.32) if q["drill"] else 0.3
    if q.get("shape") == "oval" or q["drill"] > 1.4:
        return Part.makeCylinder(r, z1 - z0, Vector(q["x"], q["y"], z0))
    return _box(q["x"] - r, q["y"] - r, z0, q["x"] + r, q["y"] + r, z1)


def model_shapes(p, pk=None):
    """3D model of a placed part in its own frame (board surface at z=0): ([(shape, colour, label)], leads) where
    leads = one solid per pad, each landing on that pad only."""
    import Part
    pk = pk or (package(p.get("pkg")) if p.get("pkg") else pkg_from_fid(p.get("fid", "")))
    fam = pk["family"] if pk else "generic"
    pads = [q for q in part_pads(None, dict(p, side="F")) if not q.get("np")]
    bx, by, h = p.get("body", (1, 1, 1))
    val = str(p.get("value", "")).lower()
    kind = str(p.get("pkg") or "").split("-")[0]
    body, leads = [], []
    if fam in ("soic", "tssop", "msop", "qfp", "sot"):
        body.append((_box(-bx / 2, -by / 2, 0.1, bx / 2, by / 2, h), BLACK, ""))
        leads = [_gull(q, bx, by, h) for q in pads]
        q1 = next((q for q in pads if q["n"] == "1"), None)
        if q1 and fam != "sot":
            r = min(bx, by) * 0.07
            body.append((Part.makeCylinder(r, 0.02, Vector(q1["x"] * 0.55 if abs(q1["x"]) < bx / 2 else
                                                            math.copysign(bx / 2 - 2.5 * r, q1["x"]),
                                                            math.copysign(by / 2 - 2.5 * r, q1["y"]), h)),
                         (0.35, 0.35, 0.35), "pin 1"))
    elif fam == "qfn":
        body.append((_box(-bx / 2, -by / 2, 0.03, bx / 2, by / 2, h), BLACK, ""))
        for q in pads:
            x0, x1 = max(q["x"] - q["w"] * 0.4, -bx / 2), min(q["x"] + q["w"] * 0.4, bx / 2)
            y0, y1 = max(q["y"] - q["h"] * 0.4, -by / 2), min(q["y"] + q["h"] * 0.4, by / 2)
            leads.append(_box(x0, y0, 0.0, x1, y1, 0.05))
    elif fam == "bga":
        body.append((_box(-bx / 2, -by / 2, 0.35, bx / 2, by / 2, 0.75), (0.2, 0.35, 0.2), "substrate"))
        body.append((_box(-bx / 2 + 0.5, -by / 2 + 0.5, 0.75, bx / 2 - 0.5, by / 2 - 0.5, h), BLACK, "mold"))
        leads = [Part.makeSphere(q["w"] * 0.6, Vector(q["x"], q["y"], q["w"] * 0.5)) for q in pads]
    elif fam in ("chip", "crystal", "cap") and len(pads) == 2:
        L = bx
        if fam == "cap" or "CP-ELEC" in str(p.get("pkg")):
            body.append((_box(-bx / 2, -by / 2, 0.0, bx / 2, by / 2, 1.0), BLACK, "base"))
            body.append((Part.makeCylinder(min(bx, by) / 2 - 0.1, h - 1.0, Vector(0, 0, 1.0)), (0.78, 0.8, 0.85), "can"))
            leads = [_box(q["x"] - q["w"] * 0.3, q["y"] - q["h"] * 0.3, 0, q["x"] + q["w"] * 0.3, q["y"] + q["h"] * 0.3,
                          0.1) for q in pads]
        elif fam == "crystal":
            body.append((_box(-bx / 2, -by / 2, 0.0, bx / 2, by / 2, 0.6), BLACK, "base"))
            body.append((_box(-bx / 2 + 0.4, -by / 2 + 0.1, 0.6, bx / 2 - 0.4, by / 2 - 0.1, h), (0.8, 0.8, 0.82), "can"))
            leads = [_box(q["x"] - q["w"] * 0.3, q["y"] - q["h"] * 0.3, 0, q["x"] + q["w"] * 0.3, q["y"] + q["h"] * 0.3,
                          0.1) for q in pads]
        else:
            cap = min(0.3 * L, 0.5)
            col = {"R": BLACK, "C": (0.72, 0.6, 0.42), "L": (0.3, 0.3, 0.32), "F": (0.92, 0.92, 0.88),
                   "LED": (0.95, 0.95, 0.92)}.get(kind, BLACK)
            if p.get("type") == "resistor":
                col = BLACK
            body.append((_box(-L / 2 + cap, -by / 2, 0.0, L / 2 - cap, by / 2, h), col, ""))
            if kind == "LED" or p.get("type") == "led":
                lc = next((c for k, c in LED_COL.items() if k in val), LED_COL["red"])
                body.append((_box(-L / 2 + cap, -by / 2 * 0.8, h, L / 2 - cap, by / 2 * 0.8, h + 0.05), lc, "lens"))
            for q in pads:
                sgn = 1 if q["x"] > 0 else -1
                lo, hi = sorted((sgn * (L / 2 - cap), sgn * L / 2))
                lo, hi = max(lo, q["x"] - q["w"] / 2), min(hi, q["x"] + q["w"] / 2)
                if hi - lo < 0.05:
                    lo, hi = q["x"] - q["w"] * 0.3, q["x"] + q["w"] * 0.3
                hh = min(by, q["h"]) * 0.48
                leads.append(_box(lo, q["y"] - hh, 0.0, hi, q["y"] + hh, h * (0.95 if kind != "LED" else 1.0)))
    elif fam == "usbc":
        body.append((_box(-bx / 2, -by / 2 - 1.0, 0.0, bx / 2, 2.2, h), (0.78, 0.78, 0.8), "shell"))
        for q in pads:
            if q["drill"]:
                leads.append(_pin(q, -1.2, 0.6))
            else:
                leads.append(_box(q["x"] - q["w"] * 0.3, q["y"] - q["h"] * 0.35, 0, q["x"] + q["w"] * 0.3,
                                  q["y"] + q["h"] * 0.35, 0.1))
    elif fam in ("header", "jst", "dip", "power", "to", "switch"):
        housing = {"header": BLACK, "jst": (0.93, 0.9, 0.8), "dip": BLACK, "power": (0.95, 0.8, 0.1), "to": BLACK,
                   "switch": BLACK}[fam]
        z0, top = (0.5, h) if fam == "dip" else (0.0, {"header": 2.5}.get(fam, h))
        if fam == "to":
            body.append((_box(-bx / 2, -by / 2, 2.0, bx / 2, by / 2, 2.0 + 9.0), BLACK, ""))
            body.append((_box(-bx / 2, by / 2 - 1.3, 2.0, bx / 2, by / 2, h), (0.8, 0.8, 0.82), "tab"))
        else:
            body.append((_box(-bx / 2, -by / 2, z0, bx / 2, by / 2, top), housing, ""))
        if fam == "switch":
            body.append((Part.makeCylinder(1.75, 1.5, Vector(0, 0, h)), (0.55, 0.55, 0.58), "button"))
        pin_top = {"header": h, "jst": h * 0.7, "dip": 1.5, "power": 4.0, "to": 3.0, "switch": 1.0}[fam]
        leads = [_pin(q, -3.0, pin_top) for q in pads]
    else:
        body.append((_box(-bx / 2, -by / 2, 0.0, bx / 2, by / 2, max(h, 0.3)), (0.75, 0.65, 0.45), ""))
        for q in pads:
            leads.append(_pin(q, -2.0, 0.6) if q["drill"] else
                         _box(q["x"] - q["w"] * 0.35, q["y"] - q["h"] * 0.35, 0, q["x"] + q["w"] * 0.35,
                              q["y"] + q["h"] * 0.35, 0.08))
    return body, leads


# ================================================================== pcb_edit
def _rip(board, refs):
    """Drop the traces and vias of every net touching these parts; returns the nets that lost copper."""
    nets = set(nm for nm, nodes in board["nets"].items() for r, _n in nodes if r in refs)
    had = set(t[0] for t in board.get("tracks", []) + board.get("vias", [])) & nets
    board["tracks"] = [t for t in board.get("tracks", []) if t[0] not in nets]
    board["vias"] = [v for v in board.get("vias", []) if v[0] not in nets]
    return sorted(had)


def _parts_arg(spec, board, what, example):
    out = []
    for item in eio._split(spec):
        k, v = eio._kv(item, what, example)
        rel = k.endswith("+")
        k = k.rstrip("+").strip()
        if k not in board["parts"]:
            raise ToolFailed("no part %s on this board" % k, "parts: " + ", ".join(sorted(board["parts"],
                                                                                         key=eio._natural))[:300])
        out.append((k, rel, v))
    return out


def _rounded_rect(W, H, r, n=6):
    if r <= 0:
        return [[0, 0], [W, 0], [W, H], [0, H]]
    r = min(r, W / 2, H / 2)
    pts = []
    for cx, cy, a0 in ((W - r, r, -90), (W - r, H - r, 0), (r, H - r, 90), (r, r, 180)):
        for k in range(n + 1):
            a = math.radians(a0 + 90.0 * k / n)
            pts.append([round(cx + r * math.cos(a), 4), round(cy + r * math.sin(a), 4)])
    return pts


@tool("pcb_edit", "Change a board after pcb/kicad_board: move='U1=20mm,15mm' (or 'R1+=2mm,0'), rotate='U1=90', "
      "side='U1=bottom', outline points or size='60mm x 45mm' with corner= radius, layers=2|4, holes= (add M3 "
      "mounting holes), remove_holes=, silkscreen text='FC v1 @ 5mm,40mm', thickness=, color= (mask)")
def pcb_edit(ref=None, move=None, rotate=None, side=None, outline=None, size=None, corner=None, layers=None,
             holes=None, hole_size="3.2mm", remove_holes=None, text=None, text_size="1.5mm", text_layer="top",
             thickness=None, color=None):
    d, grp, board = find_board(ref)
    done, ripped = [], set()
    for k, rel, v in _parts_arg(move, board, "move", "move='U1=20mm,15mm; R1+=2mm,0'"):
        pt = units.point(v)
        p = board["parts"][k]
        p["x"], p["y"] = (round(p["x"] + pt.x, 4), round(p["y"] + pt.y, 4)) if rel else (round(pt.x, 4), round(pt.y, 4))
        ripped |= set(_rip(board, {k}))
        done.append("%s to %.2f,%.2f" % (k, p["x"], p["y"]))
    for k, rel, v in _parts_arg(rotate, board, "rotate", "rotate='U1=90; R1+=90'"):
        a = units.angle(v) if not re.match(r"^-?[\d.]+$", v.strip()) else float(v)
        p = board["parts"][k]
        p["rot"] = round(((float(p.get("rot", 0)) + a) if rel else a) % 360, 4)
        ripped |= set(_rip(board, {k}))
        done.append("%s turned to %g deg" % (k, p["rot"]))
    for k, _rel, v in _parts_arg(side, board, "side", "side='U1=bottom'"):
        sd = {"top": "F", "f": "F", "front": "F", "bottom": "B", "b": "B", "back": "B"}.get(v.lower())
        if sd is None:
            raise ToolFailed("side %r for %s" % (v, k), "side='%s=bottom' or top" % k)
        p = board["parts"][k]
        if p.get("pads") is not None and p.get("side", "F") != sd:
            p["pads"] = [dict(q, x=-q["x"]) for q in p["pads"]]
        p["side"] = sd
        ripped |= set(_rip(board, {k}))
        done.append("%s on the %s" % (k, "bottom" if sd == "B" else "top"))
    if outline is not None or size is not None:
        if outline is not None:
            pts = [[round(q.x, 4), round(q.y, 4)] for q in (units.point(x.strip()) for x in str(outline).split(";")
                                                             if x.strip())]
            if len(pts) < 3 or _area(pts) < 1:
                raise ToolFailed("the outline needs 3+ points around an area", "outline='0,0; 60mm,0; 60mm,40mm; 0,40mm'")
        else:
            m = re.match(r"^\s*(.+?)\s*[xX*]\s*(.+?)\s*$", str(size))
            if not m:
                raise ToolFailed("size %r should be 'W x H'" % size, "size='60mm x 45mm'")
            W, H = _len(m.group(1), "width", 5, 1000), _len(m.group(2), "height", 5, 1000)
            pts = _rounded_rect(W, H, units.length(corner) if corner else 0.0)
        board["outline"] = pts
        board["w"] = round(max(q[0] for q in pts) - min(q[0] for q in pts), 4)
        board["h"] = round(max(q[1] for q in pts) - min(q[1] for q in pts), 4)
        board["zones"] = [dict(z, poly=None) if z.get("poly") else z for z in board.get("zones", [])]
        done.append("outline %s x %s mm (%d points)" % (board["w"], board["h"], len(pts)))
    elif corner is not None:
        board["outline"] = _rounded_rect(board["w"], board["h"], units.length(corner))
        done.append("corners rounded %s" % _mm(units.length(corner)))
    if layers is not None:
        n = int(layers)
        if n not in (2, 4):
            raise ToolFailed("layers=%s" % layers, "2 or 4 copper layers")
        if n != board.get("layers", 2):
            board["layers"] = n
            keep = cu_layers(board)
            lost = set(t[0] for t in board.get("tracks", []) if t[1] not in keep)
            board["tracks"] = [t for t in board.get("tracks", []) if t[1] in keep]
            board["zones"] = [z for z in board.get("zones", []) if z["layer"] in keep]
            ripped |= lost
            done.append("%d copper layers" % n)
    if holes:
        dia = _len(hole_size, "hole_size", 0.5, 10)
        for item in str(holes).split(";"):
            if item.strip():
                q = units.point(item.strip())
                board.setdefault("holes", []).append([round(q.x, 4), round(q.y, 4), dia])
        done.append("holes now %d" % len(board["holes"]))
    if remove_holes:
        if str(remove_holes).lower() == "all":
            n0 = len(board.get("holes", []))
            board["holes"] = []
        else:
            n0 = len(board.get("holes", []))
            for item in str(remove_holes).split(";"):
                if item.strip():
                    q = units.point(item.strip())
                    near = [h for h in board.get("holes", []) if math.hypot(h[0] - q.x, h[1] - q.y) < 1.0]
                    if not near:
                        raise ToolFailed("no hole near %s" % item.strip(), "holes: " + "; ".join(
                            "%g,%g" % (h[0], h[1]) for h in board.get("holes", [])))
                    board["holes"].remove(near[0])
        done.append("%d holes removed" % (n0 - len(board["holes"])))
    if text:
        m = re.match(r"^(.*?)\s*@\s*(.+)$", str(text))
        if not m or not m.group(1).strip():
            raise ToolFailed("text should be 'WORDS @ x,y'", "text='FC F405 v1 @ 5mm,40mm'")
        lay = {"top": "F", "bottom": "B", "f": "F", "b": "B"}.get(str(text_layer).lower())
        if lay is None:
            raise ToolFailed("text_layer %r" % text_layer, "top or bottom")
        q = units.point(m.group(2))
        board.setdefault("texts", []).append({"text": m.group(1).strip(), "x": round(q.x, 4), "y": round(q.y, 4),
                                              "size": _len(text_size, "text_size", 0.6, 20), "layer": lay})
        done.append("silkscreen text '%s'" % m.group(1).strip())
    if thickness is not None:
        board["t"] = _len(thickness, "thickness", 0.4, 3.2)
        done.append("%s thick" % _mm(board["t"]))
    if color is not None:
        if str(color).lower() not in MASKS:
            raise ToolFailed("mask colour %r" % color, "colours: " + ", ".join(MASKS))
        board["mask"] = str(color).lower()
        done.append("%s solder mask" % board["mask"])
    if not done:
        raise ToolFailed("nothing to change", "give move=, rotate=, side=, outline=/size=, corner=, layers=, holes=, "
                         "remove_holes=, text=, thickness= or color=")
    draw_board(d, grp, board)
    off = [r for r, p in board["parts"].items() if not all(_inside_poly(c, [tuple(x) for x in board["outline"]]) for c in (
        (part_box(p)[0], part_box(p)[1]), (part_box(p)[2], part_box(p)[3])))]
    summ = "%s: %s" % (grp.Label, "; ".join(done))
    if ripped:
        summ += "; traces of %d nets removed (%s): run pcb_route" % (len(ripped), ", ".join(sorted(ripped)[:8]))
    if off:
        summ += "; WARNING parts past the outline: %s" % ", ".join(sorted(off, key=eio._natural)[:10])
    return {"id": grp.Label, "summary": summ, "rerouting": sorted(ripped), "off_board": off}


# ================================================================== footprint_lib
def _norm(s):
    return re.sub(r"[^a-z0-9.]", "", str(s).lower())


SYN = {"resistor": "r-", "capacitor": "c-", "inductor": "l-", "header": "pinheader", "crystal": "hc49",
       "switch": "swpush", "button": "swpush", "regulator": "sot-223", "mounting": "mountinghole", "hole": "mountinghole"}


@tool("footprint_lib", "Real footprints: action=search query='0603' / 'SOIC-8' / 'QFN' / 'JST-XH' / 'XT60' lists "
      "packages with KiCad ids, pads and pitch; assign ref=U1 package=SOIC-8 sets a part's footprint on its schematic "
      "and board (pads and 3D model follow); show ref=U1", mutates=True)
def footprint_lib(action="search", query=None, ref=None, package=None, board=None, limit=20):
    act = str(action).lower()
    if act not in ("search", "assign", "show"):
        raise ToolFailed("unknown action %r" % action, "actions: search, assign, show")
    if act == "search":
        if not query:
            raise ToolFailed("give query=", "e.g. query=0603, SOIC-8, QFN, JST-XH, XT60, header")
        words = [SYN.get(w.lower(), w) for w in str(query).split()]
        hits = []
        for nm in catalog():
            pk = _pkg(nm)
            hay = _norm(nm) + " " + _norm(pk["fid"])
            if all(_norm(w) in hay for w in words):
                hits.append({"package": pk["name"], "kicad": pk["fid"], "pads": len(pk["pads"]), "pitch": pk["pitch"],
                             "body": "%gx%gx%g mm" % tuple(pk["body"]), "smd": pk["smd"]})
        lib = []
        try:   # the installed KiCad library is the real source; ours is a short built-in list
            from . import kicad_backend
            if kicad_backend.kicad_app():
                lib = kicad_backend.search_footprints(query, int(limit))
        except Exception:
            lib = []
        if not hits and lib:
            return {"id": str(query), "results": [], "kicad_library": lib,
                    "summary": "%d KiCad footprints match '%s' (kicad_footprint id=... shows real pads): %s" % (
                        len(lib), query, ", ".join(lib[:10]))}
        if not hits:
            raise ToolFailed("no package matches %r" % query, "try a size (0603), a family (SOIC, QFN, LQFP, TSSOP, "
                                                               "MSOP, SOT-23, DIP, BGA, JST-PH/XH/SH, header, XT60, USB-C)")
        return {"id": str(query), "results": hits[:int(limit)], "more": max(0, len(hits) - int(limit)),
                "kicad_library": lib[:int(limit)],
                "summary": "%d packages match '%s': %s" % (len(hits), query, ", ".join(h["package"] for h in hits[:12]))}
    if not ref:
        raise ToolFailed("give ref=<part>", "e.g. footprint_lib action=%s ref=U1" % act)
    d = FreeCAD.ActiveDocument
    if d is None:
        raise ToolFailed("no document open", "open the model with the schematic or board")
    bgrp = None
    bdata = None
    if boards(d):
        try:
            _d, bgrp, bdata = find_board(board)
        except ToolFailed:
            if board:
                raise
    sgrp, sdata = None, None
    for g_ in sch.schematics(d):
        data = sch.load(g_)
        if any(p["ref"] == ref for p in data["parts"]) and (bdata is None or bdata.get("sheet") in (None, g_.Label)):
            sgrp, sdata = g_, data
            break
    if sdata is None and (bdata is None or ref not in bdata["parts"]):
        raise ToolFailed("no part %s in a schematic or board" % ref, "check the reference designator")
    if act == "show":
        if bdata is not None and ref in bdata["parts"]:
            p = bdata["parts"][ref]
            pads = part_pads(ref, p)
            return {"id": ref, "summary": "%s: %s (%s), %d pads, body %gx%gx%g mm at %.2f,%.2f, %g deg, %s side" % (
                ref, p.get("pkg") or "custom", p.get("fid"), len(pads), *p.get("body", (0, 0, 0)), p["x"], p["y"],
                float(p.get("rot", 0)), "top" if p.get("side", "F") == "F" else "bottom")}
        p = next(q for q in sdata["parts"] if q["ref"] == ref)
        pk = part_package(p)
        return {"id": ref, "summary": "%s: %s (%s), %d pads" % (ref, pk["name"], pk["fid"], len(pk["pads"]))}
    pk = _pkg(package) if package else None
    pk = pk or (pkg_from_fid(package) if package else None)
    if pk is None:
        raise ToolFailed("unknown package %r" % package, "search first: footprint_lib action=search query=...")
    used = set()
    if sdata is not None:
        p = next(q for q in sdata["parts"] if q["ref"] == ref)
        used = set(num for num, _n, _s in eio.part_pins(p))
    if bdata is not None and ref in bdata["parts"]:
        used |= set(str(n) for nm, nodes in bdata["nets"].items() for r, n in nodes if r == ref)
    have = set(q["n"] for q in pk["pads"]) | set(q.get("name", "") for q in pk["pads"])
    miss = sorted(n for n in used if n not in have and not (pk.get("family") == "usbc"))
    if miss:
        raise ToolFailed("%s has no pad %s that %s uses" % (pk["name"], ", ".join(miss[:8]), ref),
                         "pick a package with %d+ pins" % max(int(x) for x in used if x.isdigit()))
    out = []
    if sdata is not None:
        p["footprint"] = pk["name"]
        sch.store(sgrp, sdata)
        out.append("schematic %s" % sgrp.Label)
    lost = []
    if bdata is not None and ref in bdata["parts"]:
        bp = bdata["parts"][ref]
        bp.update(pkg=pk["name"], fid=pk["fid"], body=list(pk["body"]))
        bp.pop("pads", None)
        lost = _rip(bdata, {ref})
        draw_board(d, bgrp, bdata)
        out.append("board %s" % bgrp.Label)
    return {"id": ref, "summary": "%s is now %s (%s, %d pads, %gx%g mm) on %s%s" % (
        ref, pk["name"], pk["fid"], len(pk["pads"]), pk["body"][0], pk["body"][1], " and ".join(out),
        ("; traces of %s removed: run pcb_route" % ", ".join(lost)) if lost else "")}


# ================================================================== chip_package
FAMILIES = {"soic": "SOIC", "tssop": "TSSOP", "msop": "MSOP", "qfp": "LQFP", "lqfp": "LQFP", "tqfp": "LQFP",
            "qfn": "QFN", "bga": "BGA", "dip": "DIP", "sot": "SOT-23", "sot23": "SOT-23", "sot-23": "SOT-23",
            "sot223": "SOT-223", "sot-223": "SOT-223"}


def custom_package(fam, n, pitch):
    """Package of a family at any pin count and pitch (land pattern scaled from the IPC nominal of the family)."""
    if fam in ("SOIC", "TSSOP", "MSOP"):
        if n % 2 or not 4 <= n <= 80:
            raise ToolFailed("%s needs an even pin count 4..80" % fam, "e.g. pins=8")
        p = pitch or {"SOIC": 1.27, "TSSOP": 0.65, "MSOP": 0.65}[fam]
        bw = {"SOIC": 3.9, "TSSOP": 4.4, "MSOP": 3.0}[fam]
        row = {"SOIC": 2.475, "TSSOP": 2.8625, "MSOP": 2.2125}[fam] * max(1.0, bw / bw)
        L = round(max(n / 2 * p + 0.4, 2.0), 2)
        pl = {"SOIC": 1.95, "TSSOP": 1.475, "MSOP": 1.45}[fam]
        return {"name": "%s-%d" % (fam, n), "fid": "Package_SO:%s-%d_P%gmm" % (fam, n, p), "body": (bw, L, 1.5 if fam ==
                "SOIC" else 1.1), "pads": _dual(n, p, row, pl, round(min(0.6, p * 0.55), 3)), "smd": True,
                "family": fam.lower(), "pins": n, "pitch": p}
    if fam in ("LQFP", "QFN"):
        if n % 4 or not 8 <= n <= 256:
            raise ToolFailed("%s needs a pin count divisible by 4 (8..256)" % fam, "e.g. pins=48")
        p = pitch or 0.5
        b = round(n / 4 * p + (1.0 if fam == "QFN" else 1.5), 2)
        if fam == "LQFP":
            pads = _quad(n, p, b / 2 + 0.6625, 1.475, round(min(0.5, p * 0.6), 3))
            fid = "Package_QFP:LQFP-%d_%gx%gmm_P%gmm" % (n, b, b, p)
        else:
            ep = round(b - 1.55, 2)
            pads = _quad(n, p, b / 2 - 0.0375, 0.875, round(min(0.4, p * 0.5), 3)) + [_pad(n + 1, 0, 0, ep, ep, "rect")]
            fid = "Package_DFN_QFN:QFN-%d-1EP_%gx%gmm_P%gmm" % (n, b, b, p)
        return {"name": "%s-%d" % (fam, n), "fid": fid, "body": (b, b, 1.4 if fam == "LQFP" else 0.9), "pads": pads,
                "smd": True, "family": "qfp" if fam == "LQFP" else "qfn", "pins": n, "pitch": p}
    if fam == "BGA":
        pk = package("BGA-%d-P%g" % (n, pitch or 0.8))
        if pk is None:
            raise ToolFailed("BGA needs a square pin count (16, 64, 100, 144, 256...)", "e.g. pins=64")
        return pk
    if fam == "DIP":
        pk = package("DIP-%d" % n)
        if pk is None:
            raise ToolFailed("DIP needs an even pin count 4..64", "e.g. pins=8")
        return pk
    if fam == "SOT-23":
        pk = package("SOT-23" if n == 3 else "SOT-23-%d" % n)
        if pk is None:
            raise ToolFailed("SOT-23 comes with 3, 5 or 6 pins", "pins=3, 5 or 6")
        return pk
    if fam == "SOT-223":
        return package("SOT-223")
    raise ToolFailed("unknown family %s" % fam, "families: " + ", ".join(sorted(set(FAMILIES))))


@tool("chip_package", "IC package 3D model with real pins: package=soic|tssop|msop|qfp|qfn|bga|dip|sot23|sot223, "
      "pins=N, pitch= (default the family's standard), at='x,y[,z]'; gull-wing legs, bottom terminals or balls land "
      "on the package's own IPC land pattern (pads=1 shows it)")
def chip_package(package="soic", pins=8, pitch=None, at="0,0", name=None, pads=0):
    import Part
    fam = FAMILIES.get(str(package).lower().replace(" ", ""))
    if fam is None:
        raise ToolFailed("unknown package %r" % package, "packages: " + ", ".join(sorted(FAMILIES)))
    n = int(pins)
    p = _len(pitch, "pitch", 0.3, 2.54) if pitch else None
    pk = custom_package(fam, n, p)
    d = _doc()
    o = units.point(at)
    label = name or "%s %s" % (pk["name"], "P%g" % pk["pitch"])
    if d.getObjectsByLabel(label):
        raise ToolFailed("%s already exists" % label, "give name= for another copy")
    grp = d.addObject("App::DocumentObjectGroup", "Package")
    grp.Label = label
    part = {"pkg": None, "fid": pk["fid"], "body": list(pk["body"]), "pads": pk["pads"], "value": "", "type": "ic"}
    body, leads = model_shapes(part, pk)
    for k, (sh, col, extra) in enumerate(body):
        sh = sh.copy()
        sh.translate(o)
        _feature(d, grp, "%s body%s" % (label, (" " + extra) if extra and k else ""), sh, col)
    lead = Part.makeCompound([x.copy() for x in leads])
    lead.translate(o)
    _feature(d, grp, "%s %s" % (label, "balls" if fam == "BGA" else "terminals" if fam == "QFN" else "pins"), lead, TIN)
    if units.boolean(pads, "pads"):
        cu = Part.makeCompound([_pad_solid(dict(q, layers=["F"]), -CU) for q in pk["pads"]])
        cu.translate(o)
        _feature(d, grp, "%s land pattern" % label, cu, GOLD)
    span = max(abs(q["x"]) + q["w"] / 2 for q in pk["pads"]) * 2
    return {"id": label, "pins": n, "pitch": pk["pitch"], "kicad": pk["fid"],
            "summary": "%s: %s, %d pins at %g mm pitch, body %g x %g x %g mm, land pattern %.2f mm across%s" % (
                label, fam, n, pk["pitch"], pk["body"][0], pk["body"][1], pk["body"][2], span,
                ", pads shown" if units.boolean(pads, "pads") else "")}


# ================================================================== kicad_model
def _color_of(o, default):
    from . import sheetpage
    c = sheetpage._MEM.get((o.Document.Name, o.Name), {}).get("fill")
    vo = getattr(o, "ViewObject", None)
    if c is None and vo is not None and "ShapeColor" in vo.PropertiesList:
        c = vo.ShapeColor[:3]
    return tuple(c[:3]) if c else default


def _vrml(objs, color):
    out = ["#VRML V2.0 utf8", "# FreeCAD AI Bridge kicad_model (units: 0.1 inch, as KiCad expects)"]
    k = 1 / 2.54
    for o in objs:
        pts, tris = o.Shape.tessellate(0.05)
        if not tris:
            continue
        r, g, b = _color_of(o, color)
        out.append("Shape { appearance Appearance { material Material { diffuseColor %.3f %.3f %.3f } }" % (r, g, b))
        out.append(" geometry IndexedFaceSet { creaseAngle 0.5 coord Coordinate { point [")
        out.append(",\n".join("%.5f %.5f %.5f" % (v.x * k, v.y * k, v.z * k) for v in pts))
        out.append("] } coordIndex [")
        out.append(",\n".join("%d,%d,%d,-1" % t for t in tris))
        out.append("] } }")
    return "\n".join(out) + "\n"


def _footprint_from_sketch(o, name, ring, smd_layer="F"):
    """KiCad footprint (s-expression) from a sketch/drawing: circles -> through-hole pads, closed rectangles ->
    SMD pads, other edges -> fab outline; pads numbered left to right, top to bottom."""
    sh = o.Shape
    pads, lines = [], []
    used = set()
    for w in sh.Wires:
        es = w.Edges
        if len(es) == 1 and hasattr(es[0].Curve, "Radius") and es[0].isClosed():
            c = es[0].Curve.Center
            dr = 2 * es[0].Curve.Radius
            pads.append(("tht", c.x, c.y, dr + 2 * ring, dr + 2 * ring, dr))
            used.update(id(e) for e in es)
        elif w.isClosed() and len(es) == 4 and all(e.Curve.TypeId == "Part::GeomLine" for e in es):
            bb = w.BoundBox
            if abs(_area([(v.X, v.Y) for v in w.OrderedVertexes]) - bb.XLength * bb.YLength) < 1e-3:
                pads.append(("smd", bb.Center.x, bb.Center.y, bb.XLength, bb.YLength, 0.0))
                used.update(id(e) for e in es)
    for e in sh.Edges:
        if not any(e.isSame(x) for w in sh.Wires for x in w.Edges if id(x) in used):
            pts = e.discretize(Deflection=0.05)
            lines += list(zip(pts, pts[1:]))
    if not pads:
        raise ToolFailed("%s has no circles (holes) or closed rectangles (SMD pads)" % o.Label,
                         "draw pads as circles (drill) or rectangles in the sketch")
    pads.sort(key=lambda q: (-round(q[2], 2), round(q[1], 2)))
    cx = sum(q[1] for q in pads) / len(pads)
    cy = sum(q[2] for q in pads) / len(pads)
    fp = ["footprint", Q(name), ["version", "20240108"], ["generator", Q("freecad_aibridge")], ["layer", Q("F.Cu")],
          ["property", Q("Reference"), Q("REF**"), ["at", 0, -2, 0], ["layer", Q("F.SilkS")], _uid(),
           ["effects", ["font", ["size", 1, 1], ["thickness", 0.15]]]],
          ["property", Q("Value"), Q(name), ["at", 0, 2, 0], ["layer", Q("F.Fab")], _uid(),
           ["effects", ["font", ["size", 1, 1], ["thickness", 0.15]]]],
          ["attr", "smd" if all(q[0] == "smd" for q in pads) else "through_hole"]]
    for a, b in lines:
        fp.append(["fp_line", ["start", _f(a.x - cx), _f(cy - a.y)], ["end", _f(b.x - cx), _f(cy - b.y)],
                   ["stroke", ["width", 0.1], ["type", "solid"]], ["layer", Q("F.Fab")], _uid()])
    for i, (k, x, y, w, h, dr) in enumerate(pads):
        if k == "tht":
            fp.append(["pad", Q(str(i + 1)), "thru_hole", "rect" if i == 0 else "circle", ["at", _f(x - cx), _f(cy - y)],
                       ["size", _f(w), _f(h)], ["drill", _f(dr)], ["layers", Q("*.Cu"), Q("*.Mask")], _uid()])
        else:
            fp.append(["pad", Q(str(i + 1)), "smd", "roundrect", ["at", _f(x - cx), _f(cy - y)], ["size", _f(w), _f(h)],
                       ["layers", Q("F.Cu"), Q("F.Paste"), Q("F.Mask")], ["roundrect_rratio", 0.25], _uid()])
    return fp, len(pads), len(lines)


@tool("kicad_model", "KiCad files from FreeCAD: ref=<part> writes its 3D model as STEP + coloured VRML (KiCad's "
      "0.1-inch units); sketch=<sketch> writes a footprint .kicad_mod (circles = through-hole pads, rectangles = SMD "
      "pads, other lines = outline); path= folder or file", mutates=False)
def kicad_model(ref=None, sketch=None, path=None, name=None, color="0.6,0.6,0.62", ring="0.6mm"):
    if bool(ref) == bool(sketch):
        raise ToolFailed("give ref=<part> (3D model) or sketch=<sketch> (footprint)", "e.g. kicad_model ref=Housing "
                                                                                      "path=~/kicad/3d")
    d = FreeCAD.ActiveDocument
    if d is None:
        raise ToolFailed("no document open", "open the model first")
    try:
        col = tuple(float(x) for x in str(color).split(","))
        assert len(col) == 3 and all(0 <= c <= 1 for c in col)
    except (ValueError, AssertionError):
        raise ToolFailed("color %r should be 'r,g,b' from 0 to 1" % color, "e.g. color=0.1,0.1,0.1")
    o = _obj(ref or sketch)
    nm = re.sub(r"[^\w.-]+", "_", name or o.Label).strip("_")
    base = os.path.expanduser(str(path)) if path else (os.path.dirname(d.FileName) if d.FileName else tempfile.gettempdir())
    if sketch:
        out = base if base.endswith(".kicad_mod") else os.path.join(base, nm + ".kicad_mod")
        os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
        fp, npads, nl = _footprint_from_sketch(o, nm, _len(ring, "ring", 0.1, 3))
        txt = sexp_write(fp) + "\n"
        back = sexp_parse(txt)
        if len(_all(back, "pad")) != npads:
            raise ToolFailed("the footprint did not read back", "report this")
        with open(out, "w", encoding="utf-8") as f:
            f.write(txt)
        return {"id": o.Label, "path": out, "pads": npads, "summary": "footprint %s from %s: %d pads, %d outline lines "
                "-> %s (put it in a .pretty folder to use it in KiCad)" % (nm, o.Label, npads, nl, out)}
    objs = [x for x in ([o] + list(getattr(o, "Group", []) or [])) if getattr(x, "Shape", None) is not None and
            not x.Shape.isNull() and x.Shape.Faces]
    if not objs:
        raise ToolFailed("%s has no solid faces to export" % o.Label, "give a part or a group of parts")
    os.makedirs(base, exist_ok=True)
    stp, wrl = os.path.join(base, nm + ".step"), os.path.join(base, nm + ".wrl")
    import Import
    Import.export(objs, stp)
    with open(wrl, "w", encoding="utf-8") as f:
        f.write(_vrml(objs, col))
    bb = FreeCAD.BoundBox()
    for x in objs:
        bb.add(x.Shape.BoundBox)
    return {"id": o.Label, "step": stp, "wrl": wrl, "summary": "KiCad 3D model of %s (%d solids, %.1f x %.1f x %.1f mm)"
            ": %s and %s; in KiCad set the footprint's 3D model to the .wrl or .step (no extra scaling)" % (
                o.Label, len(objs), bb.XLength, bb.YLength, bb.ZLength, stp, wrl)}


# ================================================================== spice_sim (built-in MNA solver; ngspice deck written too)
SI = {"f": 1e-15, "p": 1e-12, "n": 1e-9, "u": 1e-6, "\xb5": 1e-6, "m": 1e-3, "k": 1e3, "meg": 1e6, "g": 1e9}


def si_value(s, what="value"):
    """'4.7k' / '100nF' / '2.2uF (VCAP1)' / '4k7' / '12V' -> float."""
    t = str(s).strip().lower().replace("ω", "").replace("ohm", "")
    m = re.match(r"^([-+]?\d*\.?\d+(?:e[-+]?\d+)?)\s*(meg|[fpnu\xb5mkg])?(\d*)", t)
    if not m:
        raise ToolFailed("cannot read %s %r as a number" % (what, s), "e.g. 10k, 4.7k, 100nF, 2.2uF, 12V")
    v = float(m.group(1)) * SI.get(m.group(2) or "", 1.0)
    if m.group(3) and m.group(2):
        v += float("0." + m.group(3)) * SI[m.group(2)]
    return v


DIODE = {"diode": (4e-9, 1.9, None), "zener": (4e-9, 1.9, 5.1), "led": (1.1e-18, 2.0, None)}


def _led_is(value):
    v = str(value).lower()
    return 6e-28 if any(k in v for k in ("blue", "white", "uv")) else 1.1e-18 if "red" in v or not v else 3e-21


def _src(spec):
    """'5V' -> ('dc', 5); 'sine(0 1 1kHz)' -> ('sine', off, amp, f); 'pulse(v1 v2 delay rise fall width period)';
    'ac' -> ac source of 1 V."""
    s = str(spec).strip().lower()
    m = re.match(r"^(sine?|sin|pulse)\s*\((.*)\)$", s)
    if m:
        args = [si_value(re.sub(r"(hz|s|v)$", "", x)) for x in m.group(2).replace(",", " ").split()]
        if m.group(1).startswith("sin"):
            if len(args) < 3:
                raise ToolFailed("sine needs (offset amplitude frequency)", "e.g. VIN=sine(0 1 1kHz)")
            return ("sine",) + tuple(args[:3])
        if len(args) < 7:
            raise ToolFailed("pulse needs (v1 v2 delay rise fall width period)", "e.g. CLK=pulse(0 3.3 0 1n 1n 0.5m 1m)")
        return ("pulse",) + tuple(args[:7])
    if s in ("ac", "ac 1"):
        return ("dc", 0.0)
    return ("dc", si_value(re.sub(r"v$", "", s), "source voltage"))


def _src_at(src, t):
    if src[0] == "dc":
        return src[1]
    if src[0] == "sine":
        return src[1] + src[2] * math.sin(2 * math.pi * src[3] * t)
    v1, v2, td, tr, tf, pw, per = src[1:]
    if t < td:
        return v1
    tt = (t - td) % per if per > 0 else t - td
    if tt < tr:
        return v1 + (v2 - v1) * tt / max(tr, 1e-15)
    if tt < tr + pw:
        return v2
    if tt < tr + pw + tf:
        return v2 + (v1 - v2) * (tt - tr - pw) / max(tf, 1e-15)
    return v1


def _circuit(data, sources, ground, switches):
    idx = eio.pin_index(data["parts"])
    node = {}
    for nm, members in data["nets"]:
        for m in members:
            if m in idx:
                node[idx[m]] = nm
    gnd = None
    for nm, _m in data["nets"]:
        if nm.upper() == str(ground).upper():
            gnd = nm
    if gnd is None:
        raise ToolFailed("no ground net %r in the schematic" % ground, "give ground=<net>; nets: " +
                         ", ".join(n for n, _m in data["nets"])[:300])
    sw = {}
    for item in eio._split(switches):
        k, v = eio._kv(item, "switches", "switches='SW1=open'")
        if v.lower() not in ("open", "closed", "on", "off"):
            raise ToolFailed("switch %s=%s" % (k, v), "open or closed")
        sw[k] = v.lower() in ("closed", "on")
    elems, skipped = [], []
    for p in data["parts"]:
        r, kind = p["ref"], p["type"]
        a, b = node.get((r, "1")), node.get((r, "2"))
        if kind in ("resistor", "capacitor", "capacitor_polar", "inductor", "fuse", "switch", "battery", "diode", "led",
                    "zener"):
            if a is None or b is None:
                skipped.append("%s (a pin is not connected)" % r)
                continue
        if kind == "resistor":
            elems.append(("R", r, a, b, si_value(p.get("value", "1k"), r)))
        elif kind in ("capacitor", "capacitor_polar"):
            elems.append(("C", r, a, b, si_value(p.get("value", "100n"), r)))
        elif kind == "inductor":
            elems.append(("L", r, a, b, si_value(p.get("value", "10u"), r)))
        elif kind == "fuse":
            elems.append(("R", r, a, b, 0.05))
        elif kind == "switch":
            if sw.get(r, True):
                elems.append(("R", r, a, b, 0.01))
        elif kind == "battery":
            elems.append(("V", r, a, b, ("dc", si_value(re.sub(r"(?i)v.*$", "", str(p.get("value", "9V"))), r))))
        elif kind in DIODE:   # kicad pin 1 = K, 2 = A
            Is, n, bv = DIODE[kind]
            if kind == "led":
                Is = _led_is(p.get("value", ""))
            if kind == "zener":
                m = re.search(r"([\d.]+)\s*v", str(p.get("value", "")), re.I)
                bv = float(m.group(1)) if m else bv
            elems.append(("D", r, b, a, (Is, n, bv)))
        else:
            skipped.append("%s (%s)" % (r, kind))
    srcs = {}
    for item in eio._split(sources):
        k, v = eio._kv(item, "sources", "sources='VIN=5V; SIG=sine(0 1 1kHz)'")
        if k not in [n for n, _m in data["nets"]]:
            raise ToolFailed("no net %s for a source" % k, "nets: " + ", ".join(n for n, _m in data["nets"])[:300])
        srcs[k] = (_src(v), str(v).strip().lower().startswith(("ac", "sin")))
        elems.append(("V", "V_" + k, k, gnd, srcs[k][0]))
    return elems, gnd, skipped, srcs


def _mna(elems, gnd, mode, h=None, prev=None, t=0.0, omega=0.0, op=None, acsrc=()):
    """Solve once: mode 'dc' (Newton outside), 'tran' (backward Euler step) or 'ac' (complex)."""
    import numpy as np
    nodes = sorted(set(x for e in elems for x in (e[2], e[3]) if x != gnd))
    ni = {n: i for i, n in enumerate(nodes)}
    br = [e for e in elems if e[0] == "V" or e[0] == "L"]
    bi = {e[1]: len(nodes) + k for k, e in enumerate(br)}
    N = len(nodes) + len(br)
    dt = complex if mode == "ac" else float
    A = np.zeros((N, N), dt)
    z = np.zeros(N, dt)
    for i in range(len(nodes)):
        A[i, i] += 1e-12

    def G(a, b, g):
        ia, ib = ni.get(a), ni.get(b)
        if ia is not None:
            A[ia, ia] += g
        if ib is not None:
            A[ib, ib] += g
        if ia is not None and ib is not None:
            A[ia, ib] -= g
            A[ib, ia] -= g

    def I(a, b, cur):   # current cur flowing from a to b through the element
        if ni.get(a) is not None:
            z[ni[a]] -= cur
        if ni.get(b) is not None:
            z[ni[b]] += cur

    def V(e, k, val, a, b):
        ia, ib = ni.get(a), ni.get(b)
        if ia is not None:
            A[ia, k] += 1
            A[k, ia] += 1
        if ib is not None:
            A[ib, k] -= 1
            A[k, ib] -= 1
        z[k] += val
    vprev = prev or {}
    for e in elems:
        kind, name, a, b, val = e
        if kind == "R":
            G(a, b, 1.0 / max(val, 1e-9))
        elif kind == "C":
            if mode == "tran":
                g = val / h
                G(a, b, g)
                I(a, b, -g * (vprev.get(a, 0.0) - vprev.get(b, 0.0)))
            elif mode == "ac":
                G(a, b, 1j * omega * val)
        elif kind == "L":
            k = bi[name]
            V(e, k, 0.0, a, b)
            if mode == "tran":
                A[k, k] -= val / h
                z[k] -= val / h * vprev.get("I:" + name, 0.0)
            elif mode == "ac":
                A[k, k] -= 1j * omega * val
        elif kind == "V":
            k = bi[name]
            if mode == "ac":
                V(e, k, 1.0 if name in acsrc else 0.0, a, b)
            else:
                V(e, k, _src_at(val, t), a, b)
        elif kind == "D":
            Is, n, bv = val
            vt = 0.025852 * n
            if mode == "ac":
                vd = (op or {}).get(a, 0.0) - (op or {}).get(b, 0.0)
                gd = Is / vt * math.exp(min(vd / vt, 80)) + (Is / vt * math.exp(min(-(vd + bv) / vt, 80)) if bv else 0)
                G(a, b, gd + 1e-12)
            else:
                vd = vprev.get("D:" + name, 0.0)
                ex = math.exp(min(vd / vt, 80))
                cur, gd = Is * (ex - 1), Is / vt * ex
                if bv:
                    er = math.exp(min(-(vd + bv) / vt, 80))
                    cur -= Is * er
                    gd += Is / vt * er
                G(a, b, gd + 1e-12)
                I(a, b, cur - gd * vd)
    x = np.linalg.solve(A, z)
    out = {n: x[i] for n, i in ni.items()}
    out[gnd] = 0.0
    for nm_, k in bi.items():
        out["I:" + nm_] = x[k]
    return out


def _op(elems, gnd, t=0.0, h=None, prev=None, mode="dc"):
    """Newton iterations for the diodes."""
    st = dict(prev or {})
    for e in elems:
        if e[0] == "D":
            st.setdefault("D:" + e[1], 0.6)
    res = None
    for _it in range(200):
        res = _mna(elems, gnd, mode, h=h, prev=st, t=t)
        done = True
        for e in elems:
            if e[0] == "D":
                vd = res[e[2]] - res[e[3]]
                old = st["D:" + e[1]]
                step = max(-0.1, min(0.1, vd - old))
                if abs(vd - old) > 1e-6:
                    done = False
                st["D:" + e[1]] = old + step
        if done:
            break
    return res, {k: v for k, v in st.items() if str(k).startswith("D:")}


@tool("spice_sim", "Simulate a schematic: analysis=op (DC voltages/currents), tran (time traces, stop=, step=) or ac "
      "(frequency sweep, fstart/fstop); R, C, L, diodes/LEDs/zeners, batteries, fuses, switches; sources='VIN=5V; "
      "SIG=sine(0 1 1kHz)' drive nets; writes an ngspice deck (.cir) and a CSV of the traces", mutates=False)
def spice_sim(ref=None, analysis="op", sources=None, probe=None, stop="10ms", step=None, fstart="10Hz",
              fstop="1MHz", points=10, ground="GND", switches=None, path=None):
    an = str(analysis).lower()
    if an not in ("op", "tran", "ac"):
        raise ToolFailed("unknown analysis %r" % analysis, "op, tran or ac")
    d, g, data = eio._data(ref)
    elems, gnd, skipped, srcs = _circuit(data, sources, ground, switches)
    if not any(e[0] == "V" for e in elems):
        raise ToolFailed("nothing drives the circuit", "add a battery part or sources='VIN=5V' (a net driven against "
                                                       "ground)")
    if not any(e[0] in "RCLD" for e in elems):
        raise ToolFailed("no simulated parts (only %s)" % ", ".join(skipped[:6]), "R, C, L, diodes and LEDs simulate; "
                                                                                 "ICs and transistors are left out")
    nets = sorted(set(x for e in elems for x in (e[2], e[3]) if x != gnd))
    want = [x.strip() for x in str(probe).split(",")] if probe else nets[:8]
    bad = [x for x in want if x not in nets]
    if bad:
        raise ToolFailed("cannot probe %s" % ", ".join(bad), "simulated nets: " + ", ".join(nets))
    base = os.path.expanduser(str(path)) if path else os.path.join(
        os.path.dirname(d.FileName) if d.FileName else tempfile.gettempdir(),
        re.sub(r"[^\w.-]+", "_", g.Label).strip("_") + "_" + an)
    if base.endswith((".cir", ".csv")):
        base = base[:-4]
    os.makedirs(os.path.dirname(os.path.abspath(base)), exist_ok=True)

    def sn(n):
        return "0" if n == gnd else re.sub(r"[^\w]", "_", n)
    deck = ["* %s - written by FreeCAD AI Bridge spice_sim" % g.Label]
    models = {}
    for kind, name, a, b, val in elems:
        if kind in "RCL":
            deck.append("%s%s %s %s %.6g" % (kind if not name.startswith(kind) else "", name, sn(a), sn(b), val))
        elif kind == "V":
            s = val
            spec = "DC %.6g" % s[1] if s[0] == "dc" else ("SIN(%g %g %g)" % s[1:4] if s[0] == "sine" else
                                                           "PULSE(%g %g %g %g %g %g %g)" % s[1:8])
            if an == "ac" and name[2:] in srcs and srcs[name[2:]][1]:
                spec += " AC 1"
            deck.append("%s %s %s %s" % (name if name.startswith("V") else "V" + name, sn(a), sn(b), spec))
        elif kind == "D":
            mn = "D_%g_%g_%s" % (val[0], val[1], val[2])
            models[mn] = val
            deck.append("%s%s %s %s %s" % ("" if name.startswith("D") else "D", name, sn(a), sn(b), re.sub(r"[^\w]", "_", mn)))
    for mn, (Is, n, bv) in models.items():
        deck.append(".model %s D(Is=%g N=%g%s)" % (re.sub(r"[^\w]", "_", mn), Is, n, " BV=%g" % bv if bv else ""))
    T = units_time(stop)
    h = units_time(step) if step else T / 500
    f1, f2 = si_value(re.sub(r"(?i)hz$", "", str(fstart))), si_value(re.sub(r"(?i)hz$", "", str(fstop)))
    deck.append({"op": ".op", "tran": ".tran %g %g" % (h, T), "ac": ".ac dec %d %g %g" % (int(points), f1, f2)}[an])
    deck.append(".end")
    with open(base + ".cir", "w", encoding="utf-8") as f:
        f.write("\n".join(deck) + "\n")
    res = {"id": g.Label, "deck": base + ".cir", "left_out": skipped}
    opv, st = _op(elems, gnd)
    if an == "op":
        vals = {n: round(float(opv[n]), 4) for n in nets}
        cur = {e[1]: round(-float(opv["I:" + e[1]]) * 1000, 3) for e in elems if e[0] == "V"}
        res.update(voltages=vals, source_mA=cur, summary="DC operating point of %s: %s; source currents %s%s" % (
            g.Label, ", ".join("%s=%.3gV" % (n, vals[n]) for n in want), ", ".join(
                "%s %.3g mA" % kv for kv in cur.items()), "; left out: " + ", ".join(skipped[:6]) if skipped else ""))
        return res
    rows = []
    if an == "tran":
        if not 0 < h <= T / 5 or T / h > 200000:
            raise ToolFailed("step %g s for stop %g s" % (h, T), "step must be under stop/5 and over stop/200000")
        prev = dict(opv)
        prev.update(st)
        t = 0.0
        rows.append([0.0] + [float(opv[n]) for n in want])
        while t < T - 1e-15:
            t = min(T, t + h)
            r_, st2 = _op(elems, gnd, t=t, h=h, prev=prev, mode="tran")
            prev = dict(r_)
            prev.update(st2)
            rows.append([t] + [float(r_[n]) for n in want])
        with open(base + ".csv", "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["time_s"] + want)
            w.writerows(rows)
        stats = {n: {"min": round(min(r[i + 1] for r in rows), 4), "max": round(max(r[i + 1] for r in rows), 4),
                     "final": round(rows[-1][i + 1], 4)} for i, n in enumerate(want)}
        res.update(traces=stats, csv=base + ".csv", steps=len(rows) - 1,
                   samples=[[round(r[0], 9)] + [round(v, 4) for v in r[1:]] for r in rows[::max(1, len(rows) // 10)]],
                   summary="transient of %s to %g s in %d steps: %s; traces in %s" % (
                       g.Label, T, len(rows) - 1, "; ".join("%s %.3g..%.3gV (end %.3g)" % (
                           n, s_["min"], s_["max"], s_["final"]) for n, s_ in stats.items()), base + ".csv"))
        return res
    acs = tuple("V_" + k for k, (_s, isac) in srcs.items() if isac)
    if not acs:
        raise ToolFailed("ac needs a source marked ac", "e.g. sources='VIN=ac' or 'VIN=sine(0 1 1kHz)'")
    if not 0 < f1 < f2:
        raise ToolFailed("fstart must be below fstop", "e.g. fstart=10Hz fstop=1MHz")
    nd = int(points) * math.log10(f2 / f1)
    freqs = [f1 * 10 ** (k / float(points)) for k in range(int(nd) + 1)]
    op = {n: float(v) for n, v in opv.items() if not str(n).startswith("I:")}
    for fr in freqs:
        r_ = _mna(elems, gnd, "ac", omega=2 * math.pi * fr, op=op, acsrc=acs)
        rows.append([fr] + [complex(r_[n]) for n in want])
    with open(base + ".csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["freq_hz"] + ["%s_dB" % n for n in want] + ["%s_deg" % n for n in want])
        for r in rows:
            w.writerow([r[0]] + [20 * math.log10(max(abs(v), 1e-15)) for v in r[1:]] +
                       [math.degrees(math.atan2(v.imag, v.real)) for v in r[1:]])
    out = {}
    for i, n in enumerate(want):
        mags = [abs(r[i + 1]) for r in rows]
        pk = max(mags)
        f3 = next((rows[k][0] for k in range(mags.index(pk), len(mags)) if mags[k] < pk / math.sqrt(2)), None)
        out[n] = {"peak_dB": round(20 * math.log10(max(pk, 1e-15)), 2), "f_minus3dB_hz": round(f3, 1) if f3 else None,
                  "at_fstop_dB": round(20 * math.log10(max(mags[-1], 1e-15)), 2)}
    res.update(response=out, csv=base + ".csv", summary="AC sweep of %s, %g Hz to %g Hz (%d points): %s" % (
        g.Label, f1, f2, len(rows), "; ".join("%s peak %.1f dB%s" % (n, o_["peak_dB"], ", -3 dB at %g Hz" % o_[
            "f_minus3dB_hz"] if o_["f_minus3dB_hz"] else "") for n, o_ in out.items())))
    return res


def units_time(v):
    s = str(v).strip().lower()
    m = re.match(r"^([\d.e+-]+)\s*(ms|us|\xb5s|ns|s)?$", s)
    if not m:
        raise ToolFailed("time %r not understood" % v, "e.g. stop=10ms step=10us")
    return float(m.group(1)) * {"ms": 1e-3, "us": 1e-6, "\xb5s": 1e-6, "ns": 1e-9, "s": 1.0, None: 1.0}[m.group(2)]


# ================================================================== wire_harness
AWG = {30: (0.05, 0.86), 28: (0.08, 1.4), 26: (0.13, 2.2), 24: (0.2, 3.5), 22: (0.33, 7), 20: (0.52, 11),
       18: (0.82, 16), 16: (1.31, 22), 14: (2.08, 32), 12: (3.31, 41), 10: (5.26, 55), 8: (8.37, 73)}
WIRE_COL = {"red": (0.85, 0.1, 0.1), "black": (0.08, 0.08, 0.08), "white": (0.95, 0.95, 0.95),
            "yellow": (0.95, 0.85, 0.1), "green": (0.1, 0.65, 0.2), "blue": (0.15, 0.3, 0.9),
            "orange": (1.0, 0.5, 0.05), "brown": (0.45, 0.25, 0.1), "grey": (0.55, 0.55, 0.55),
            "gray": (0.55, 0.55, 0.55), "purple": (0.5, 0.2, 0.6)}


def _end_obj(end):
    d = FreeCAD.ActiveDocument
    parts = str(end).split(".")
    for k in range(len(parts), 0, -1):
        lab = ".".join(parts[:k])
        hits = d.getObjectsByLabel(lab) if d else []
        if hits and getattr(hits[0], "Shape", None) is not None and not hits[0].Shape.isNull():
            return hits[0]
    return None


def _wire_list(wires):
    if isinstance(wires, str) and wires.strip().startswith("["):
        try:
            return json.loads(wires)
        except ValueError as e:
            raise ToolFailed("wires JSON: %s" % e, "wires='[{\"from\":\"FC.J2.1\",\"to\":\"ESC.+\",\"gauge\":\"16AWG\"}]'")
    if isinstance(wires, list):
        return wires
    out = []
    for item in eio._split(wires):
        m = re.match(r"^\s*(\S+)\s*>\s*(\S+)\s*(.*)$", item)
        if not m:
            raise ToolFailed("wire %r should be 'FROM>TO [gauge] [colour] [length] [current]'" % item,
                             "e.g. wires='J2.1>ESC.+ 16AWG red 120mm; J2.2>ESC.- 16AWG black'")
        w = {"from": m.group(1), "to": m.group(2)}
        for tok in m.group(3).split():
            t = tok.lower()
            if re.match(r"^\d+awg$", t):
                w["gauge"] = t
            elif t in WIRE_COL:
                w["color"] = t
            elif re.match(r"^[\d.]+a$", t):
                w["current"] = t
            elif re.match(r"^[\d.]+\s*(mm|cm|m|in|ft)$", t):
                w["length"] = tok
            else:
                w["signal"] = tok
        out.append(w)
    return out


@tool("wire_harness", "Wiring harness between connectors/parts (drone builds): wires='J2.1>ESC.+ 16AWG red 120mm; "
      "...' (or JSON); gauge from current= if not given, length from the 3D parts' positions + slack; draws the "
      "harness diagram (sheet + TechDraw page), writes a cut list CSV, route3d=1 adds 3D wires")
def wire_harness(wires=None, name=None, slack="10%", strip="5mm", origin="0,0", route3d=0, path=None):
    import Part
    if not wires:
        raise ToolFailed("give wires=", "wires='J2.1>ESC.+ 16AWG red 120mm; J2.2>ESC.- 16AWG black 120mm'")
    ws = _wire_list(wires)
    m = re.match(r"^\s*([\d.]+)\s*%?\s*$", str(slack))
    if not m:
        raise ToolFailed("slack %r" % slack, "a percentage like 10%")
    sl = float(m.group(1)) / 100
    stp = _len(strip, "strip", 1, 30)
    d = _doc()
    rows, conns = [], {}
    for k, w in enumerate(ws):
        if not w.get("from") or not w.get("to"):
            raise ToolFailed("wire %d needs from and to" % (k + 1), "e.g. 'J2.1>ESC.+'")
        a, b = _end_obj(w["from"]), _end_obj(w["to"])
        if w.get("length"):
            L = units.length(w["length"])
        elif a is not None and b is not None:
            L = (a.Shape.BoundBox.Center - b.Shape.BoundBox.Center).Length * (1 + sl) + 2 * stp
        else:
            raise ToolFailed("wire %s>%s has no length and its ends are not parts in the model" % (w["from"], w["to"]),
                             "give length= for it, or name 3D parts as ends (labels)")
        if w.get("gauge"):
            gm = re.match(r"^(\d+)\s*awg$", str(w["gauge"]).lower())
            if not gm or int(gm.group(1)) not in AWG:
                raise ToolFailed("gauge %r" % w["gauge"], "AWG sizes: " + ", ".join("%dAWG" % x for x in sorted(AWG)))
            gauge = int(gm.group(1))
            if w.get("current") and AWG[gauge][1] < float(str(w["current"]).rstrip("aA")):
                raise ToolFailed("%dAWG carries only %gA, %s asks %s" % (gauge, AWG[gauge][1], w["from"],
                                                                          w["current"]),
                                 "use %dAWG or thicker" % max(g_ for g_, (_a, amp) in AWG.items()
                                                              if amp >= float(str(w["current"]).rstrip("aA"))))
        elif w.get("current"):
            amps = float(str(w["current"]).rstrip("aA"))
            ok = [g_ for g_, (_a, amp) in AWG.items() if amp >= amps]
            if not ok:
                raise ToolFailed("%gA is more than 8AWG carries" % amps, "split it over parallel wires")
            gauge = max(ok)
        else:
            gauge = 22
        col = str(w.get("color", "red" if re.search(r"(?i)vbat|\+|vcc|5v|12v", w["from"] + w["to"]) else
                        "black" if re.search(r"(?i)gnd|-$", w["from"] + w["to"]) else "white")).lower()
        if col not in WIRE_COL:
            raise ToolFailed("colour %r" % col, "colours: " + ", ".join(WIRE_COL))
        rows.append({"wire": "W%d" % (k + 1), "from": w["from"], "to": w["to"], "signal": w.get("signal", ""),
                     "gauge": "%dAWG" % gauge, "mm2": AWG[gauge][0], "color": col, "length_mm": round(L, 1),
                     "a": a, "b": b})
        for end in (w["from"], w["to"]):
            c = end.rsplit(".", 1)[0] if "." in end else end
            conns.setdefault(c, set()).add(end.rsplit(".", 1)[-1] if "." in end else "1")
    label = name or "Harness"
    if d.getObjectsByLabel(label):
        raise ToolFailed("%s already exists" % label, "give name= for a new harness")
    grp = d.addObject("App::DocumentObjectGroup", "Harness")
    grp.Label = label
    o = units.point(origin)
    shs = sch._Sheet(d, grp, o)
    left = sorted(set(r["from"].rsplit(".", 1)[0] for r in rows))
    right = sorted(set(r["to"].rsplit(".", 1)[0] for r in rows) - set(left)) or sorted(
        set(r["to"].rsplit(".", 1)[0] for r in rows))
    pos = {}
    y = 0.0
    for side, names, x in (("L", left, 0.0), ("R", right, 160.0)):
        y = 0.0
        for c in names:
            pins = sorted(conns.get(c, {"1"}), key=eio._natural)
            hgt = 6.0 * len(pins) + 4
            shs.poly([Vector(x, y, 0), Vector(x + 24, y, 0), Vector(x + 24, y - hgt, 0), Vector(x, y - hgt, 0),
                      Vector(x, y, 0)], (0.2, 0.2, 0.25), label="harness connector")
            shs.text(c, Vector(x, y + 2, 0), 3.0)
            for i, pn in enumerate(pins):
                py = y - 5 - 6.0 * i
                shs.text(pn, Vector(x + 2, py - 1, 0), 2.2)
                pos[(c, pn)] = Vector(x + 24 if side == "L" else x, py, 0)
            y -= hgt + 10
    for r in rows:
        ca, pa = (r["from"].rsplit(".", 1) + ["1"])[:2] if "." in r["from"] else (r["from"], "1")
        cb, pb = (r["to"].rsplit(".", 1) + ["1"])[:2] if "." in r["to"] else (r["to"], "1")
        A, B = pos.get((ca, pa)), pos.get((cb, pb))
        if A is None or B is None:
            continue
        mid = Vector((A.x + B.x) / 2, (A.y + B.y) / 2, 0)
        shs.poly([A, Vector(mid.x - 20, A.y, 0), Vector(mid.x + 20, B.y, 0), B], WIRE_COL[r["color"]],
                 width=2.0 + r["mm2"] * 1.5, label="harness wire")
        shs.text("%s %s %s %gmm" % (r["wire"], r["gauge"], r["color"], r["length_mm"]),
                 Vector(mid.x - 18, (A.y + B.y) / 2 + 1.2, 0), 2.0)
    pages = pages_for(d, [(grp, label)], "Wiring harness", true_scale=False)
    n3d = 0
    if units.boolean(route3d, "route3d"):
        for r in rows:
            if r["a"] is None or r["b"] is None:
                continue
            A, B = r["a"].Shape.BoundBox.Center, r["b"].Shape.BoundBox.Center
            sag = Vector(0, 0, -min(30.0, (A - B).Length * 0.1))
            M = (A + B) * 0.5 + sag
            rad = math.sqrt(r["mm2"] / math.pi) * 1.6 + 0.2
            segs = [Part.makeCylinder(rad, (q - p).Length, p, q - p) for p, q in ((A, M), (M, B)) if (q - p).Length > 1e-6]
            if segs:
                _feature(d, grp, "%s 3D %s" % (r["wire"], r["color"]), Part.makeCompound(segs), WIRE_COL[r["color"]])
                n3d += 1
    cp = os.path.expanduser(str(path)) if path else os.path.join(
        os.path.dirname(d.FileName) if d.FileName else tempfile.gettempdir(), re.sub(r"[^\w.-]+", "_", label) +
        "_cut_list.csv")
    if not cp.endswith(".csv"):
        cp += ".csv"
    os.makedirs(os.path.dirname(os.path.abspath(cp)), exist_ok=True)
    with open(cp, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["Wire", "From", "To", "Signal", "Gauge", "mm2", "Colour", "Cut length mm", "Strip mm (both ends)"])
        for r in rows:
            w.writerow([r["wire"], r["from"], r["to"], r["signal"], r["gauge"], r["mm2"], r["color"], r["length_mm"], stp])
    total = {}
    for r in rows:
        key = "%s %s" % (r["gauge"], r["color"])
        total[key] = total.get(key, 0) + r["length_mm"]
    return {"id": label, "cut_list": cp, "page": pages[0] if pages else None,
            "wires": [{k: v for k, v in r.items() if k not in ("a", "b")} for r in rows[:30]],
            "summary": "%s: %d wires between %d connectors (%s), %.0f mm in all; cut list %s%s%s" % (
                label, len(rows), len(conns), ", ".join("%s %.0f mm" % kv for kv in sorted(total.items())),
                sum(r["length_mm"] for r in rows), cp, "; page: %s" % pages[0] if pages else "",
                "; %d wires routed in 3D" % n3d if n3d else "")}


# ================================================================== argument explanations
_B = "board group label (from pcb or kicad_board); may be left out when the model has one board"
DOCS = {
    "pcb_route": {
        "ref": _B,
        "nets": "only these nets, comma list ('M1,M2,M3'); their old traces go, other nets keep theirs",
        "widths": "track widths: 'power=0.5mm; signal=0.2mm' and/or per net 'VBAT=1mm'; default power 0.5, signal 0.2 "
                  "(power = GND, VBAT, VCC, 3V3, 5V...); near pads smaller than the track it necks down",
        "currents": "amps per net, 'VBAT=10A; 3V3=0.5A': the track is widened to the IPC-2221 width (copper=, 10 C rise)",
        "clearance": "copper gap between nets, default 0.2mm (JLCPCB minimum 0.127mm)",
        "layers": "routing layers, e.g. 'top,bottom' or 'top' (single-sided); default top+bottom, plus inner layers "
                  "that hold no plane on a 4-layer board",
        "plane": "copper pour per net: 'GND' (bottom on 2 layers, inner In1 on 4), or 'GND=In1; 3V3=In2' / 'GND=B'; "
                 "SMD pads of the net get a short track to a via; a plane that splits is joined with tracks",
        "via": "'diameter/drill', default 0.6mm/0.3mm",
        "grid": "routing grid, default 0.25mm (0.05..1); parts are nudged onto it",
        "keep": "1 = keep existing traces and route only nets that are not fully connected",
        "passes": "rip-up passes when something is left unrouted (default 3, max 8)",
        "copper": "copper weight for currents=, 1oz (default, 35 um) or 2oz",
        "result": "routed/connections, vias, length_mm, unrouted (pieces per net), failed (why), widths per net",
        "example": "pcb_route plane=GND currents='VBAT=10A' clearance=0.2mm"},
    "drc": {
        "ref": _B, "clearance": "minimum copper gap between nets (default: the router's, else 0.2mm)",
        "min_width": "thinnest track allowed, default 0.15mm", "min_drill": "smallest drill, default 0.3mm",
        "min_ring": "smallest annular ring (pad or via copper around the hole), default 0.13mm",
        "edge": "copper to board edge, default 0.3mm",
        "currents": "'VBAT=10A; 3V3=0.5A': tracks of these nets are checked against the IPC-2221 width",
        "copper": "copper weight for currents: 1oz (default) or 2oz",
        "limit": "most issues to list (counts cover all)",
        "result": "passed, counts by kind (short, clearance, hole clearance, track width, drill, annular ring, edge, "
                  "part outside, courtyard, unrouted, dead copper = harmless pour islands), issues with 'at' x,y mm",
        "example": "drc currents='VBAT=10A' clearance=0.15mm"},
    "gerber_export": {
        "ref": _B,
        "path": "output folder (default '<board>-gerbers' next to the model); the zip is '<folder>.zip'",
        "zip": "1 (default) also writes the zip to upload to JLCPCB/PCBWay; 0 = files only",
        "check": "1 (default) reads every Gerber/drill file back and fails on any error",
        "result": "F_Cu/B_Cu (+In1/In2) with pours, F/B mask (pads open, vias tented), F/B paste, F/B silkscreen "
                  "(references, pin-1 dots, texts), Edge_Cuts, PTH.drl + NPTH.drl (Excellon, mm), CPL.csv "
                  "(Designator, Mid X/Y, Layer, Rotation) and BOM.csv (Comment, Designator, Footprint, LCSC Part #)",
        "example": "gerber_export path=~/Desktop/fc_fab"},
    "kicad_board": {
        "action": "open (read a .kicad_pcb into a 3D board), write (save this board as .kicad_pcb, KiCad 8 format), "
                  "push (outline/holes/keep-outs into an existing file), pull_positions (KiCad -> FreeCAD), "
                  "push_positions (FreeCAD -> KiCad)",
        "path": ".kicad_pcb file (write: default next to the model); push/push_positions keep a .bak copy",
        "ref": _B + " (not for open)",
        "outline": "push: 'board' = this board's outline, or a FreeCAD object: a sketch/face as drawn, or the "
                   "enclosure solid cut at at_z (its inner wall loop becomes the board edge; round holes in the cut "
                   "become mounting holes)",
        "at_z": "push with a solid outline: height of the cut (default 3 mm above its bottom)",
        "holes": "push: mounting holes 'x,y,diameter; ...' in board coordinates (written as MountingHole footprints)",
        "keepouts": "push: keep-out polygon 'x,y; x,y; x,y' ('|' between several); no tracks, vias, pads or pours",
        "name": "open: label of the new board group (default 'PCB <file name>')",
        "result": "open: footprints with real pads, nets, tracks, vias, zones; the board then works with pcb_route, "
                  "drc, gerber_export and pcb_edit. kicad-cli is used to cross-check only if installed",
        "example": "kicad_board action=push path=~/kicad/fc/fc.kicad_pcb outline='Enclosure' at_z=4mm"},
    "pcb_edit": {
        "ref": _B,
        "move": "'REF=x,y' places a part's centre; 'REF+=dx,dy' nudges it; ';' between several",
        "rotate": "'REF=90' sets the angle (degrees, counter-clockwise); 'REF+=90' turns further",
        "side": "'REF=bottom' or top: flips the part to that side",
        "outline": "new board outline 'x,y; x,y; x,y; ...' (units ok)",
        "size": "rectangular board 'W x H', e.g. '60mm x 45mm' (lower-left stays at 0,0)",
        "corner": "corner radius for size= (or alone: round the current rectangle)",
        "layers": "2 or 4 copper layers (inner layers In1, In2 for planes/routing)",
        "holes": "mounting holes to add 'x,y; x,y'", "hole_size": "their diameter, default 3.2mm (M3)",
        "remove_holes": "'all' or the holes at 'x,y; x,y'",
        "text": "silkscreen text 'WORDS @ x,y' (left-bottom corner)", "text_size": "letter height, default 1.5mm",
        "text_layer": "top (default) or bottom (mirrored)",
        "thickness": "board thickness 0.4..3.2mm", "color": "solder mask: " + ", ".join(MASKS),
        "result": "moved/rotated/flipped parts lose their traces (listed in rerouting): run pcb_route again",
        "example": "pcb_edit move='U2=45mm,30mm' rotate='U2=90' size='60mm x 45mm' corner=3mm text='FC v1 @ 4mm,40mm'"},
    "footprint_lib": {
        "action": "search, assign or show",
        "query": "search words: a size (0603), family (SOIC-8, QFN, LQFP, TSSOP, MSOP, SOT-23, DIP, BGA, JST-XH, "
                 "header, XT60, USB-C), or 'resistor 0402'",
        "ref": "part reference for assign/show (U1, R3)",
        "package": "assign: package name from search (SOIC-8, R-0603, QFN-32, JST-XH-4) or a KiCad footprint id",
        "board": "board group when the model has several",
        "limit": "most search results (default 20)",
        "result": "assign stores the package on the schematic part and the board: pads, 3D model and Gerbers follow; "
                  "the part's traces are removed (run pcb_route)",
        "example": "footprint_lib action=assign ref=U4 package=SOT-23"},
    "chip_package": {
        "package": "soic, tssop, msop, qfp (lqfp/tqfp), qfn, bga, dip, sot23, sot223",
        "pins": "pin count (soic/tssop/msop/dip even; qfp/qfn divisible by 4; bga square: 64, 100...; sot23 3/5/6)",
        "pitch": "lead pitch (default the family's: SOIC 1.27, TSSOP/MSOP 0.65, QFP/QFN 0.5, BGA 0.8)",
        "at": "position 'x,y[,z]' of the package centre on its seating plane",
        "name": "label (default '<package> P<pitch>')",
        "pads": "1 = also show the IPC land pattern (copper pads) under it",
        "result": "body + pins (gull-wing legs, QFN bottom terminals or BGA balls), each landing on its own pad",
        "example": "chip_package package=qfp pins=48 pitch=0.5mm at=20mm,0 pads=1"},
    "kicad_model": {
        "ref": "part or group to export as a KiCad 3D model (STEP + VRML with its colours)",
        "sketch": "sketch/drawing to turn into a footprint: circles = through-hole pads (drill = circle), closed "
                  "rectangles = SMD pads, other lines = fab outline",
        "path": "folder for the files (or the .kicad_mod file); default next to the model",
        "name": "file / footprint name (default the label)",
        "color": "VRML colour 'r,g,b' 0..1 for parts without a colour (default grey)",
        "ring": "copper ring around through-hole drills, default 0.6mm",
        "example": "kicad_model sketch='Battery tab footprint' path=~/kicad/my.pretty"},
    "spice_sim": {
        "ref": "schematic sheet label (may be left out when there is one)",
        "analysis": "op (DC operating point), tran (transient) or ac (frequency sweep)",
        "sources": "drive nets against ground: 'VIN=5V', 'SIG=sine(0 1 1kHz)', 'CLK=pulse(0 3.3 0 1n 1n 0.5m 1m)', "
                   "'VIN=ac' (ac analysis input, 1 V); batteries in the schematic drive too",
        "probe": "nets to report, comma list (default up to 8)",
        "stop": "tran: end time, default 10ms", "step": "tran: time step (default stop/500)",
        "fstart": "ac: start frequency, default 10Hz", "fstop": "ac: end frequency, default 1MHz",
        "points": "ac: points per decade, default 10",
        "ground": "ground net name, default GND",
        "switches": "'SW1=open' (switches are closed by default)",
        "path": "base path for the .cir deck and .csv traces (default next to the model)",
        "result": "built-in solver (R, C, L, diodes/LEDs/zeners, batteries, fuses, switches; ICs and transistors left "
                  "out and listed). The .cir deck runs unchanged in ngspice (ngspice -b deck.cir)",
        "example": "spice_sim analysis=tran sources='VIN=pulse(0 5 0 1u 1u 5m 10m)' stop=20ms probe=VOUT"},
    "wire_harness": {
        "wires": "'FROM>TO [gauge] [colour] [length] [current] [signal]; ...', e.g. 'J2.1>ESC.+ 16AWG red 120mm', "
                 "or JSON [{\"from\",\"to\",\"gauge\",\"color\",\"length\",\"current\",\"signal\"}]; an end that names "
                 "a 3D part (label, optionally .pin) gives the length from the model",
        "name": "harness label (default Harness)",
        "slack": "extra length over the straight distance, default 10%",
        "strip": "strip length at each end, default 5mm (added to measured lengths)",
        "origin": "where the harness diagram is drawn 'x,y'",
        "route3d": "1 = also draw 3D wires (sagging) between parts named as ends",
        "path": "cut list CSV path (default '<name>_cut_list.csv' next to the model)",
        "result": "gauge from current= (chassis ampacity) when not given (else 22AWG); colours red/black guessed from "
                  "+/GND names; cut list rows: wire, from, to, signal, gauge, mm2, colour, cut length, strip",
        "example": "wire_harness wires='FC.J2.1>ESC.+ red 20A; FC.J2.2>ESC.- black 20A' route3d=1"},
}
