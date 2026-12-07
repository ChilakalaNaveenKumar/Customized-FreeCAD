# SPDX-License-Identifier: LGPL-2.1-or-later

# ***************************************************************************
# *   Copyright (c) 2009 Yorik van Havre <yorik@uncreated.net>              *
# *   Copyright (c) 2020 Eliud Cabrera Castillo <e.cabrera-castillo@tum.de> *
# *                                                                         *
# *   This file is part of the FreeCAD CAx development system.              *
# *                                                                         *
# *   This program is free software; you can redistribute it and/or modify  *
# *   it under the terms of the GNU Lesser General Public License (LGPL)    *
# *   as published by the Free Software Foundation; either version 2 of     *
# *   the License, or (at your option) any later version.                   *
# *   for detail see the LICENCE text file.                                 *
# *                                                                         *
# *   FreeCAD is distributed in the hope that it will be useful,            *
# *   but WITHOUT ANY WARRANTY; without even the implied warranty of        *
# *   MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the         *
# *   GNU Library General Public License for more details.                  *
# *                                                                         *
# *   You should have received a copy of the GNU Library General Public     *
# *   License along with FreeCAD; if not, write to the Free Software        *
# *   Foundation, Inc., 59 Temple Place, Suite 330, Boston, MA  02111-1307  *
# *   USA                                                                   *
# *                                                                         *
# ***************************************************************************
"""Provides utility functions to handle quantities and units."""

## @package units
# \ingroup draftutils
# \brief Provides utility functions to handle quantities and units.

## \addtogroup draftutils
# @{
import PySide.QtCore as QtCore

import FreeCAD as App


def get_default_unit(dim):
    """Return default Unit of Measure for a dimension.

    It is based on the user preferences.
    """
    if dim == "Length":
        qty = App.Units.Quantity(1.0, App.Units.Length)
        uom = qty.getUserPreferred()[2]
    elif dim == "Angle":
        qty = App.Units.Quantity(1.0, App.Units.Angle)
        uom = qty.getUserPreferred()[2]
    else:
        uom = "xx"
    return uom


getDefaultUnit = get_default_unit


def make_format_spec(decimals=4, dim="Length"):
    """Return a string format specifier with decimals for a dimension.

    It is based on the user preferences.
    """
    if dim == "Length":
        fmt_spec = "%." + str(decimals) + "f " + get_default_unit("Length")
    elif dim == "Angle":
        fmt_spec = "%." + str(decimals) + "f " + get_default_unit("Angle")
    else:
        fmt_spec = "%." + str(decimals) + "f " + "??"
    return fmt_spec


makeFormatSpec = make_format_spec


def display_external(internal_value, decimals=None, dim="Length", showUnit=True, unit=None):
    """Return a converted value for display, according to the unit schema.

    Parameters
    ----------
    internal_value: float
        A value that will be transformed depending on the other parameters.

    decimals: float, optional
        It defaults ot `None`, in which case, the decimals are 2.

    dim: str, optional
        It defaults to `'Length'`. It can also be `'Angle'`.

    showUnit: bool, optional
        It defaults to `True`.
        If it is `False` it won't show the unit.

    unit: str, optional
        A unit string such as `'mm'`, `'cm'`, `'m'`, `'in'`, `'ft'`,
        in which to express the returned value.
    """
    if dim == "Length":
        q = App.Units.Quantity(internal_value, App.Units.Length)
        if not unit:
            if decimals is None and showUnit:
                return q.UserString

            conversion = q.getUserPreferred()[1]
            uom = q.getUserPreferred()[2]
        elif unit.lower() == "arch":
            return App.Units.schemaTranslate(q, 5)[0].replace("+", " ")
        else:
            try:
                uom = unit
                internal_value = q.getValueAs(unit)
                conversion = 1
            except Exception:
                conversion = q.getUserPreferred()[1]
                uom = q.getUserPreferred()[2]
    elif dim == "Angle":
        q = App.Units.Quantity(internal_value, App.Units.Angle)
        if decimals is None:
            return q.UserString

        conversion = q.getUserPreferred()[1]
        uom = q.getUserPreferred()[2]
    else:
        conversion = 1.0
        if not decimals:
            decimals = 2
        uom = "??"

    if not showUnit:
        uom = ""

    decimals = 2 if decimals is None else abs(decimals)  # prevent negative values
    fmt = "{0:." + str(decimals) + "f} " + uom
    display = fmt.format(float(internal_value) / float(conversion))
    display = display.replace(".", QtCore.QLocale().decimalPoint())

    return display


displayExternal = display_external


# Quantity strings the C++ parser cannot report safely (#34752): mixed units
# ("1 metre" = 1 m + e*t) or exponents beyond +-8 throw through Python and crash.
_QTY_UNITS = (
    "nm um µm mm cm dm m km l ml Hz kHz MHz GHz THz ug µg mg g kg t s min h A nA uA µA mA kA MA "
    "K mK µK uK mol nmol umol µmol mmol cd in \" ft ' thou mil yd mi mph sqft cft lb lbm oz st cwt "
    "lbf N mN kN MN Pa kPa MPa GPa bar mbar Torr mTorr uTorr µTorr psi ksi Mpsi W nW uW µW mW kW "
    "VA V kV mV MS kS S mS µS uS Ohm kOhm MOhm C T mT G Wb F mF µF uF nF pF H mH µH uH nH J mJ kJ "
    "Nm Nmm VAs CV Ws kWh eV keV MeV cal kcal ° deg rad gon M ′ AS ″"
).split()
_QTY_FUNCS = {
    "acos": "acos",
    "asin": "asin",
    "atan": "atan",
    "abs": "fabs",
    "exp": "exp",
    "log": "log",
    "log10": "log10",
    "sin": "sin",
    "sinh": "sinh",
    "tan": "tan",
    "tanh": "tanh",
    "sqrt": "sqrt",
    "cos": "cos",
    "atan2": None,
    "mod": None,
    "pow": None,
}
_QTY_DIMS = {}


def _qty_dims(sym):
    if sym not in _QTY_DIMS:
        _QTY_DIMS[sym] = tuple(App.Units.Quantity("1 " + sym).Unit.Signature)
    return _QTY_DIMS[sym]


def _qty_tokens(text):
    import re

    nums = [
        re.compile(p + r"([eE][-+]?\d+)?") for p in (r"\d+\.?\d*", r"\.\d+", r"\d+,?\d*", r",\d+")
    ]
    words = sorted(_QTY_UNITS + list(_QTY_FUNCS) + ["pi", "e"], key=len, reverse=True)
    out, i = [], 0
    while i < len(text):
        c = text[i]
        if c in " \t\n":
            i += 1
            continue
        if c == "[":
            j = text.find("]", i)
            if j < 0:
                raise ValueError("Unterminated quantity comment")
            i = j + 1
            continue
        m = max((p.match(text, i) for p in nums), key=lambda r: r.end() if r else -1)
        best = max((w for w in words if text.startswith(w, i)), key=len, default="")
        if m and m.end() - i >= len(best):
            out.append(("num", float(m.group(0).replace(",", "."))))
            i = m.end()
        elif best in ("pi", "e"):
            out.append(("num", 3.141592653589793 if best == "pi" else 2.718281828459045))
            i += len(best)
        elif best in _QTY_FUNCS:
            out.append(("fn", best))
            i += len(best)
        elif best:
            out.append(("unit", best))
            i += len(best)
        elif c in "+-−*/^()":
            out.append(("op", "-" if c == "−" else c))
            i += 1
        else:
            raise ValueError("syntax error")
    return out


class _QtyParser:
    """Dimension-only mirror of src/Base/Quantity.y; raises ValueError on anything unsafe."""

    def __init__(self, toks):
        self.t, self.i = toks, 0

    def peek(self, k=0):
        return self.t[self.i + k] if self.i + k < len(self.t) else (None, None)

    def take(self, kind, val=None):
        tk = self.peek()
        if tk[0] != kind or (val is not None and tk[1] != val):
            raise ValueError("syntax error")
        self.i += 1
        return tk[1]

    def is_op(self, val, k=0):
        return self.peek(k) == ("op", val)

    def unit_starts(self, k=0):
        tk = self.peek(k)
        if tk[0] == "unit":
            return True
        if tk == ("op", "("):
            return self.unit_starts(k + 1)
        return tk == ("num", 1.0) and self.is_op("/", k + 1) and self.unit_starts(k + 2)

    # num: arithmetic on plain numbers
    def num_sum(self):
        v = self.num_prod()
        while self.is_op("+") or self.is_op("-"):
            op = self.take("op")
            w = self.num_prod()
            v = v + w if op == "+" else v - w
        return v

    def num_prod(self):
        v = self.num_unary()
        while (self.is_op("*") or self.is_op("/")) and not self.unit_starts(1):
            op = self.take("op")
            w = self.num_unary()
            v = v * w if op == "*" else (v / w if w else float("inf"))
        return v

    def num_unary(self):
        if self.is_op("-"):
            self.i += 1
            return -self.num_unary()
        if self.is_op("+"):
            self.i += 1
            return self.num_unary()
        return self.num_pow()

    def num_pow(self):
        v = self.num_atom()
        if self.is_op("^"):
            self.i += 1
            w = self.num_unary()
            try:
                v = float(v**w)
            except (OverflowError, ZeroDivisionError, TypeError):
                v = float("nan")
        return v

    def num_atom(self):
        import math

        kind, val = self.peek()
        if kind == "num":
            self.i += 1
            return val
        if kind == "fn":
            if not _QTY_FUNCS[val]:
                raise ValueError("syntax error")
            self.i += 1
            self.take("op", "(")
            v = self.num_sum()
            self.take("op", ")")
            f = getattr(math, _QTY_FUNCS[val])
            if val in ("sin", "cos", "tan"):
                v = math.radians(v)
            try:
                v = f(v)
            except (ValueError, OverflowError):
                return float("nan")
            return math.degrees(v) if val in ("acos", "asin", "atan") else v
        if self.is_op("(") and not self.unit_starts():
            self.i += 1
            v = self.num_sum()
            self.take("op", ")")
            return v
        raise ValueError("syntax error")

    # unit: products, quotients and integer powers of unit symbols
    def unit_expr(self):
        d = self.unit_pow()
        while (self.is_op("*") or self.is_op("/")) and self.unit_starts(1):
            op = self.take("op")
            e = self.unit_pow()
            d = _qty_check(a + (b if op == "*" else -b) for a, b in zip(d, e))
        return d

    def unit_pow(self):
        d = self.unit_atom()
        while self.is_op("^"):
            self.i += 1
            n = self.num_unary()
            if n != n or n != int(n):
                raise ValueError("Unit exponent must be an integer")
            d = _qty_check(a * int(n) for a in d)
        return d

    def unit_atom(self):
        kind, val = self.peek()
        if kind == "unit":
            self.i += 1
            return _qty_dims(val)
        if self.is_op("("):
            self.i += 1
            d = self.unit_expr()
            self.take("op", ")")
            return d
        if (kind, val) == ("num", 1.0) and self.is_op("/", 1):
            self.i += 2
            return tuple(-a for a in self.unit_expr())
        raise ValueError("syntax error")

    def run(self):
        if not self.t:
            return
        if self.unit_starts() and self.peek() != ("num", 1.0):
            self.unit_expr()
        else:
            dims = []
            while self.peek()[0] is not None:
                self.num_sum()
                if self.is_op("/") and self.unit_starts(1):
                    self.i += 1
                    dims.append(tuple(-a for a in self.unit_pow()))
                elif self.unit_starts():
                    dims.append(self.unit_expr())
                elif dims or self.peek()[0] is not None:
                    raise ValueError("syntax error")
            if len(dims) > 3 or len(set(dims)) > 1:
                raise ValueError("Unit mismatch")
        if self.peek()[0] is not None:
            raise ValueError("syntax error")


def _qty_check(dims):
    dims = tuple(dims)
    if any(a >= 8 or a < -8 for a in dims):
        raise ValueError("Unit exponent out of range")
    return dims


def check_quantity_string(text):
    """Raise ValueError if `text` must not reach App.Units.Quantity (#34752).

    Typos such as "1 metre" or "300 K^9" make the C++ parser throw an exception
    that Python cannot catch and that later crashes FreeCAD.
    """
    _QtyParser(_qty_tokens(str(text))).run()


def safe_quantity(text, *args):
    """App.Units.Quantity(text, *args) that refuses unsafe strings with ValueError."""
    if isinstance(text, str):
        check_quantity_string(text)
    return App.Units.Quantity(text, *args)


def safe_parse_quantity(text):
    """App.Units.parseQuantity(text) that refuses unsafe strings with ValueError."""
    check_quantity_string(text)
    return App.Units.parseQuantity(text)


## @}
