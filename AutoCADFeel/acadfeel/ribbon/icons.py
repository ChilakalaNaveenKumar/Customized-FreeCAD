"""Command icons tinted to one colour per panel accent (cached)."""
import os

import numpy as np
from PySide import QtCore, QtGui

import FreeCADGui as Gui

AMBER, BLUE, TEAL, GREEN = "#E8B04A", "#6EA0E6", "#50BEBE", "#78C86E"
_cache = {}


def _tint_image(img, accent):
    img = img.convertToFormat(QtGui.QImage.Format_RGBA8888)
    w, h = img.width(), img.height()
    a = np.frombuffer(img.constBits(), np.uint8, w * h * 4).reshape(h, w, 4).astype(np.float32).copy()
    lum = (0.299 * a[..., 0] + 0.587 * a[..., 1] + 0.114 * a[..., 2]) / 255.0
    t = np.clip((lum - 0.28) / 0.34, 0, 1)
    t = t * t * (3 - 2 * t)
    grey = (150 + 100 * lum)[..., None]
    col = np.array(QtGui.QColor(accent).getRgb()[:3], np.float32)
    a[..., :3] = col * (1 - t[..., None]) + grey * t[..., None]
    out = QtGui.QImage(a.astype(np.uint8).tobytes(), w, h, w * 4, QtGui.QImage.Format_RGBA8888)
    return out.copy()


def _fallback(label, size, accent):
    pm = QtGui.QPixmap(size, size)
    pm.fill(QtCore.Qt.transparent)
    p = QtGui.QPainter(pm)
    p.setRenderHint(QtGui.QPainter.Antialiasing)
    p.setPen(QtGui.QPen(QtGui.QColor(accent), max(1, size // 16)))
    p.drawRoundedRect(QtCore.QRectF(size * .12, size * .12, size * .76, size * .76), size * .15, size * .15)
    f = p.font()
    f.setPixelSize(int(size * .42))
    f.setBold(True)
    p.setFont(f)
    p.setPen(QtGui.QColor("#D8D8DC"))
    p.drawText(pm.rect(), QtCore.Qt.AlignCenter, label[:2])
    p.end()
    return pm.toImage()


def tinted(src_icon, key, accent, logical, label="?"):
    """QIcon tinted for `accent`; src_icon may be None/null (fallback glyph)."""
    k = (key, accent, logical)
    if k in _cache:
        return _cache[k]
    px = logical * 2
    if src_icon is None or src_icon.isNull():
        img = _fallback(label, px, accent)
    else:
        img = _tint_image(src_icon.pixmap(QtCore.QSize(px, px)).toImage().scaled(
            px, px, QtCore.Qt.KeepAspectRatio, QtCore.Qt.SmoothTransformation), accent)
    pm = QtGui.QPixmap.fromImage(img)
    pm.setDevicePixelRatio(2)
    ic = QtGui.QIcon(pm)
    _cache[k] = ic
    return ic


def command_icon(cmd, accent, logical, label="?"):
    c = Gui.Command.get(cmd)
    src = None
    if c:
        acts = c.getAction() or []
        if len(acts) == 1:
            src = acts[0].icon()
        if (src is None or src.isNull()):
            pix = (c.getInfo() or {}).get("pixmap")
            if pix:
                src = QtGui.QIcon(pix) if os.path.isfile(pix) else QtGui.QIcon(":/icons/" + pix)
        if (src is None or src.isNull()) and acts:
            src = acts[0].icon()
    return tinted(src, cmd, accent, logical, label)


def clear():
    _cache.clear()
