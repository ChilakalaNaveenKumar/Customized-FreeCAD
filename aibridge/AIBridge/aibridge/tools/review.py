"""verify: the gate the AI passes before saying a job is done (checks + pictures from several angles)."""
import os
import tempfile
import time

import FreeCAD

from .. import registry
from ..registry import tool
from . import observe

_report_pos = {}  # document -> Report view length already read
ERR_WORDS = ("Error", "error:", "Traceback", "<class '", "failed", "Invalid")


def _report_errors(d):
    """New error lines FreeCAD printed in the Report view since the last verify of this document."""
    if not FreeCAD.GuiUp:
        return []
    import FreeCADGui as G
    from PySide import QtWidgets
    te = G.getMainWindow().findChild(QtWidgets.QTextEdit, "Report view")
    if te is None:
        return []
    text = te.toPlainText()
    start = _report_pos.get(d.Name, 0)
    if start > len(text):
        start = 0  # the Report view was cleared
    _report_pos[d.Name] = len(text)
    lines = [ln.strip() for ln in text[start:].splitlines() if any(w in ln for w in ERR_WORDS)]
    return lines[-12:]


def _sheet(paths, labels, out):
    """One PNG with the views side by side and their names, so the AI reads a single image."""
    from PySide import QtCore, QtGui
    imgs = [QtGui.QImage(p) for p in paths]
    w, h = imgs[0].width(), imgs[0].height()
    cols = 2 if len(imgs) > 1 else 1
    rows = (len(imgs) + cols - 1) // cols
    sheet = QtGui.QImage(w * cols, (h + 24) * rows, QtGui.QImage.Format_RGB32)
    sheet.fill(QtGui.QColor("white"))
    p = QtGui.QPainter(sheet)
    p.setPen(QtGui.QColor("#202020"))
    f = p.font()
    f.setPixelSize(16)
    p.setFont(f)
    for i, (img, lab) in enumerate(zip(imgs, labels)):
        x, y = (i % cols) * w, (i // cols) * (h + 24)
        p.drawText(QtCore.QRect(x, y, w, 24), QtCore.Qt.AlignCenter, lab)
        p.drawImage(x, y + 24, img)
        p.drawRect(x, y + 24, w - 1, h - 1)
    p.end()
    sheet.save(out)
    return out


VIEWS = "iso,iso_back,front,rear,left,right,top"


@tool("verify", "Before telling the user a job is done: recompute, broken objects, model checks, new FreeCAD errors, "
      "and one PNG with the model from every side (views= any of iso, iso_back, front, rear, left, right, top; "
      "default all of them; dollhouse and inside:<room> show interiors, dollhouse is added when there is furniture), "
      "section_z=4ft adds a plan cut. "
      "Read the PNG and fix anything wrong before replying", mutates=False)
def verify(views=VIEWS, target=None, section_z=None, checks="all"):
    d = FreeCAD.ActiveDocument
    if d is None:
        raise registry.ToolFailed("no active document", "new_doc or open_doc first")
    d.recompute()
    broken = registry.broken(d)
    found = observe.analyze(checks=checks).get("findings", []) if d.Objects else []
    errors = _report_errors(d)
    problems = ["broken: %s (%s)" % kv for kv in broken.items()]
    problems += ["%s: %s at %s - fix: %s" % (f.get("level"), f.get("what"), f.get("where"), f.get("fix"))
                 for f in found if f.get("level") in ("error", "warning", "warn")]
    problems += ["FreeCAD said: " + e for e in errors]
    out = {"objects": len(d.Objects), "problems": problems,
           "ok_to_deliver": not broken and not errors and not any(f.get("level") == "error" for f in found)}
    if FreeCAD.GuiUp and d.Objects:
        names = [v.strip() for v in str(views).split(",") if v.strip()]
        if any("AIKind" in o.PropertiesList for o in d.Objects) and "dollhouse" not in names and views == VIEWS:
            names.append("dollhouse")  # furniture is inside the walls: the outside views can't show it
        paths, labels, skipped = [], [], []
        for v in names:
            r = observe.look(view=v, target=target, size="560x360")
            if r.get("ok", True) and r.get("path"):
                paths.append(r["path"])
                labels.append(v)
            else:
                skipped.append("%s (%s)" % (v, r.get("error")))
        if skipped:
            out["skipped_views"] = skipped
            out["hint"] = ("valid views: iso, iso_back, front, rear, left, right, top (back/north/south/east/west work too), "
                           "dollhouse, inside:<room>")
        if section_z is not None:
            r = observe.look(view="top", target=target, section_z=section_z, size="560x360")
            if r.get("ok", True) and r.get("path"):
                paths.append(r["path"])
                labels.append("plan cut at %s" % section_z)
        if paths:
            os.makedirs(os.path.join(tempfile.gettempdir(), "aibridge_looks"), exist_ok=True)
            out["sheet"] = _sheet(paths, labels, os.path.join(
                tempfile.gettempdir(), "aibridge_looks", "verify_%d.png" % int(time.time() * 1000)))
            out["look_at"] = "Read %s and check every view before replying" % out["sheet"]
    out["summary"] = ("ready: %d objects, no problems" % len(d.Objects)) if out["ok_to_deliver"] and not problems else \
        "%d problem(s) to fix before delivering" % len(problems)
    return out


STAGES = ("brief", "plan", "design", "model", "review")


@tool("stage", "Say which stage of a building job you are in so the user sees it: name=brief (program + questions), "
      "plan (2D floor plan for approval), design (palette, finishes, furniture plan), model (3D build), review (checks/edits); waiting=1 when you stop for the "
      "user's approval", mutates=False)
def stage(name, note="", waiting=0):
    import json
    from .. import replay
    d = FreeCAD.ActiveDocument
    if d is None:
        raise registry.ToolFailed("no active document", "new_doc first")
    name = str(name).strip().lower()
    if name not in STAGES:
        raise registry.ToolFailed("unknown stage %r" % name, "one of " + ", ".join(STAGES))
    os.makedirs(replay.replay_dir(d), exist_ok=True)
    with open(os.path.join(replay.replay_dir(d), "stage.json"), "w") as f:
        json.dump({"stage": name, "note": str(note)[:200], "waiting": bool(int(waiting))}, f)
    return {"summary": "stage %s%s" % (name, ", waiting for the user's approval" if int(waiting) else "")}


@tool("present", "Leave the user's own view on the result: view=dollhouse (roof off, rooms from above), exterior "
      "(outside, roof on), inside (standing in room=...)", mutates=False)
def present(view="dollhouse", room=None):
    if not FreeCAD.GuiUp:
        raise registry.ToolFailed("present needs the GUI")
    import FreeCADGui as Gui
    from .. import view3d
    if view3d.walking():
        raise registry.ToolFailed("the user is walking through the model", "ask them to press Esc first")
    d = FreeCAD.ActiveDocument
    v = Gui.ActiveDocument.ActiveView
    view = str(view).strip().lower()
    if view not in ("dollhouse", "exterior", "inside"):
        raise registry.ToolFailed("view must be dollhouse, exterior or inside")
    view3d.dollhouse(view == "dollhouse", d=d, v=v)
    if view == "inside":
        view3d.place_inside(v, d, room)
        return {"summary": "the user's view now stands inside %s" % (room or "the largest room")}
    if v.getCameraType() != "Orthographic":
        v.setCameraType("Orthographic")
    v.viewIsometric()
    v.fitAll()
    return {"summary": "the user's view shows the %s" % ("dollhouse (roof off, walls cut)" if view == "dollhouse"
                                                         else "exterior")}
