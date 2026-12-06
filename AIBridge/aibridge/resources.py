"""Memory and disk warnings: FreeCAD (window + the AI's hidden copy) using a big share of RAM, little RAM left, or
the disk filling up. Checked at turn start/end and after opening a file, never on an idle timer."""
import os
import re
import shutil
import subprocess

import FreeCAD

FREE_RAM_GB = 2.0      # warn below this much available memory
SHARE = 0.45           # ... or when FreeCAD holds this share of all RAM
FREE_DISK_GB = 10.0
_WARN = [None]


def _rss_gb(pids):
    pids = [str(p) for p in pids if p]
    if not pids:
        return 0.0
    try:
        out = subprocess.run(["ps", "-o", "rss=", "-p", ",".join(pids)], capture_output=True, text=True, timeout=3).stdout
        return sum(int(x) for x in out.split()) / 1048576.0
    except Exception:
        return 0.0


def _available_gb():
    try:
        out = subprocess.run(["vm_stat"], capture_output=True, text=True, timeout=3).stdout
        page = int(re.search(r"page size of (\d+)", out).group(1))
        n = sum(int(re.search(r"%s:\s+(\d+)" % k, out).group(1)) for k in
                ("Pages free", "Pages inactive", "Pages speculative", "Pages purgeable"))
        return n * page / 1e9
    except Exception:
        return None


def _total_gb():
    try:
        return int(subprocess.run(["sysctl", "-n", "hw.memsize"], capture_output=True, text=True, timeout=3).stdout) / 1e9
    except Exception:
        return None


def status(worker_pid=None):
    used = _rss_gb([os.getpid(), worker_pid])
    avail, total = _available_gb(), _total_gb()
    disk = shutil.disk_usage(os.path.expanduser("~")).free / 1e9
    msgs = []
    if avail is not None and avail < FREE_RAM_GB:
        msgs.append("only %.1f GB of memory left" % avail)
    if total and used > SHARE * total:
        msgs.append("FreeCAD is using %.1f GB of %.0f GB memory" % (used, total))
    if disk < FREE_DISK_GB:
        msgs.append("only %.0f GB free on the disk" % disk)
    return {"freecad_gb": round(used, 2), "available_gb": avail and round(avail, 1), "total_gb": total and round(total),
            "disk_free_gb": round(disk, 1), "warnings": msgs}


def check_later(worker_pid=None):
    """check() with the measuring (ps, vm_stat, sysctl: up to 3 s each) off the window's thread."""
    import threading
    from PySide import QtCore
    box = {}
    threading.Thread(target=lambda: box.update(st=status(worker_pid)), daemon=True).start()

    def look():
        if "st" in box:
            check(st=box["st"])
        else:
            QtCore.QTimer.singleShot(200, look)
    QtCore.QTimer.singleShot(200, look)


def check(worker_pid=None, st=None):
    """Show (or clear) the warning in the window; returns the status."""
    st = st or status(worker_pid)
    try:
        show(("Low on resources: " + "; ".join(st["warnings"]) +
              ". Save, close models you are not using, or close other apps. (click to hide)") if st["warnings"] else None)
    except Exception as e:
        FreeCAD.Console.PrintLog("resources: %s\n" % e)
    return st


def show(text):
    import FreeCADGui
    from PySide import QtCore, QtWidgets
    mdi = FreeCADGui.getMainWindow().findChild(QtWidgets.QMdiArea)
    if mdi is None:
        return
    lab = _WARN[0]
    if text is None:
        if lab is not None:
            lab.hide()
        return
    if lab is None or lab.parent() is not mdi:
        lab = QtWidgets.QLabel(mdi)
        lab.setStyleSheet("QLabel { background: rgba(255,236,200,245); color: #3a2a00; border: 1px solid #d9a441;"
                          " border-radius: 4px; padding: 6px 10px; font-size: 13px; }")
        lab.setWordWrap(True)
        lab.mousePressEvent = lambda _e: lab.hide()
        _WARN[0] = lab
    lab.setText(text)
    lab.setFixedWidth(min(640, max(300, mdi.width() - 40)))
    lab.adjustSize()
    lab.move(12, max(10, mdi.height() - lab.height() - 40))
    lab.show()
    lab.raise_()
