"""AutoCAD-style prompts for the running tool, in-command options, Enter=finish, typed values."""
import FreeCAD
import FreeCADGui as Gui
from PySide import QtCore, QtWidgets

from . import runner

SEL = "Select objects <Enter=accept>"
# key: Draft featureName (lower) or command-name suffix -> (title, [(prompt, options)], select_first)
SPECS = {
    "line": ("Line", [("Specify first point", ("Relative",)), ("Specify next point", ("Undo", "Close", "Relative"))], 0),
    "wire": ("Polyline", [("Specify first point", ("Relative",)), ("Specify next point", ("Undo", "Close", "Wipe", "Relative"))], 0),
    "polyline": ("Polyline", [("Specify first point", ("Relative",)), ("Specify next point", ("Undo", "Close", "Wipe", "Relative"))], 0),
    "circle": ("Circle", [("Specify center point", ("Relative",)), ("Specify radius", ())], 0),
    "arc": ("Arc", [("Specify center point", ("Relative",)), ("Specify radius", ()), ("Specify start angle", ()), ("Specify end angle", ())], 0),
    "rectangle": ("Rectangle", [("Specify first corner", ("Relative",)), ("Specify other corner", ("Relative",))], 0),
    "polygon": ("Polygon", [("Specify center point", ()), ("Specify radius", ())], 0),
    "ellipse": ("Ellipse", [("Specify first corner", ()), ("Specify other corner", ())], 0),
    "bspline": ("Spline", [("Specify first point", ()), ("Specify next point", ("Undo", "Close"))], 0),
    "point": ("Point", [("Specify point", ())], 0),
    "move": ("Move", [("Specify base point", ("Copy",)), ("Specify destination point", ("Copy", "Relative"))], 1),
    "rotate": ("Rotate", [("Specify center point", ("Copy",)), ("Specify base angle", ("Copy",)), ("Specify rotation angle", ("Copy",))], 1),
    "scale": ("Scale", [("Specify base point", ("Copy",)), ("Specify scale factor", ("Copy",))], 1),
    "mirror": ("Mirror", [("Specify first point of mirror line", ()), ("Specify second point of mirror line", ())], 1),
    "offset": ("Offset", [("Select object to offset", ()), ("Specify offset distance or point", ("Copy",))], 0),
    "trimex": ("Trim", [("Select object to trim or extend", ("Copy",))], 0),
    "stretch": ("Stretch", [("Select objects with a crossing window", ()), ("Specify base point", ()), ("Specify second point", ())], 0),
    "fillet": ("Fillet", [("Select first object", ("Radius",))], 0),
    "dimension": ("Dimension", [("Specify first point", ()), ("Specify second point", ()), ("Specify dimension line location", ())], 0),
    "text": ("Text", [("Specify text position", ())], 0),
    "clone": ("Clone", [("Select objects", ())], 0),
    "wall": ("Wall", [("Specify start point", ("Width", "Height", "Alignment")), ("Specify next point", ("Width", "Height", "Alignment", "Undo"))], 0),
    "window": ("Window", [("Specify insertion point", ("Width", "Height", "Sill"))], 0),
    "door": ("Door", [("Specify insertion point", ("Width", "Height", "Sill"))], 0),
    "slab": ("Slab", [("Select a closed shape or sketch", ())], 0),
    "beam": ("Beam", [("Specify start point", ("Width", "Height")), ("Specify end point", ("Width", "Height"))], 0),
    "column": ("Column", [("Specify base point", ("Width", "Height")), ("Specify end point", ("Width", "Height"))], 0),
    "stairs": ("Stairs", [("Specify start point (middle of the first step)", ()), ("Specify direction / end point of the run", ())], 0),
    "roof": ("Roof", [("Select a closed shape or wire", ())], 0),
    "sectionplane": ("Section plane", [("Specify placement", ())], 0),
    "level": ("Level", [("Set the level in the Tasks panel", ())], 0),
    "pad": ("Pad", [("Set length and mode in the Tasks panel", ("Length", "Type", "Mode"))], 0),
    "pocket": ("Pocket", [("Set depth and mode in the Tasks panel", ("Length", "Type", "Mode"))], 0),
    "fillet_pd": ("Fillet", [("Pick edges, set radius in the Tasks panel", ("Radius",))], 0),
    "chamfer": ("Chamfer", [("Pick edges, set size in the Tasks panel", ("Size",))], 0),
    "newsketch": ("Sketch", [("Choose a plane in the Tasks panel", ())], 0),
    "job": ("CAM job", [("Choose base model and setup in the Tasks panel", ())], 0),
    "profile": ("CAM profile", [("Pick faces or edges, set depths in the Tasks panel", ())], 0),
    "pocket_shape": ("CAM pocket", [("Pick the pocket face, set depths in the Tasks panel", ())], 0),
    "drilling": ("CAM drilling", [("Pick holes, set depths in the Tasks panel", ())], 0),
    "adaptive": ("CAM adaptive", [("Pick faces, set depths in the Tasks panel", ())], 0),
    "millface": ("CAM face", [("Pick faces, set depths in the Tasks panel", ())], 0),
}
# option name -> Draft in-command key name (draftutils params inCommandShortcut<Key>)
DRAFT_KEY = {"Undo": "Undo", "Close": "Close", "Relative": "Relative", "Global": "Global", "Copy": "Copy",
             "Wipe": "Wipe", "Continue": "Continue", "Length": "Length", "Finish": "Exit"}
_last_focus = {"w": None}
LAST = {"text": ""}


def draft_keys():
    """Draft's configured in-command keys, e.g. {'Undo': '/', 'Close': 'O', ...}."""
    try:
        from draftutils import params
        return {k: params.get_param("inCommandShortcut" + k) for k in
                ("Relative", "Global", "Length", "Copy", "Exit", "Close", "Continue", "Wipe", "Undo", "RestrictX", "RestrictY", "RestrictZ")}
    except Exception:
        return {}


def task_panel():
    """The Tasks panel widget."""
    tp = getattr(Gui.Control, "taskPanel", None)
    if tp is not None:
        try:
            return tp()
        except Exception:
            pass
    for w in Gui.getMainWindow().findChildren(QtWidgets.QWidget):
        if w.metaObject().className() == "Gui::TaskView::TaskView":
            return w
    return None


def _bar():
    return getattr(Gui, "draftToolBar", None)


def _menu_text(cmd):
    try:
        return Gui.Command.get(cmd).getInfo().get("menuText", "").replace("&", "").strip() if cmd else ""
    except Exception:
        return ""


def _task_title():
    bar = _bar()
    try:
        return bar.baseWidget.windowTitle() if bar is not None else ""
    except Exception:
        return ""


def _spec_for(name):
    n = (name or "").lower()
    for pre in ("draft_", "arch_", "bim_", "cam_", "partdesign_", "sketcher_", "acadfeel_"):
        if n.startswith(pre):
            n = n[len(pre):]
            if pre == "partdesign_" and n == "fillet":
                n = "fillet_pd"
            break
    return SPECS.get(n)


def active():
    """Return 'draft', 'point', 'dialog' or None for what is currently waiting for the user."""
    try:
        if getattr(FreeCAD, "activeDraftCommand", None) is not None:
            return "draft"
        bar = _bar()
        if bar is not None and (getattr(bar, "sourceCmd", None) or getattr(bar, "pointcallback", None)):
            return "point"
        if Gui.Control.activeDialog():
            return "dialog"
    except Exception:
        pass
    return None


def current():
    """{'title','text','options','kind'} for the running tool, or None."""
    kind = active()
    if kind is None:
        return None
    cmd = getattr(FreeCAD, "activeDraftCommand", None)
    name = getattr(cmd, "featureName", None) or runner.last_command() or ""
    spec = _spec_for(name) or _spec_for(runner.last_command()) or _spec_for(_task_title().replace(" ", "").lower())
    if spec is None:
        title = _menu_text(runner.last_command()) or _task_title() or name.split("_")[-1] or "Command"
        return {"title": title, "text": "Specify point or enter values" if kind != "dialog" else "Edit values in the Tasks panel",
                "options": (), "kind": kind}
    title, steps, select_first = spec
    if title == "Offset":
        from . import offsetcmd
        p = offsetcmd.prompt()
        if p is not None:
            return {"title": title, "text": p[0], "options": p[1], "kind": kind}
    if title == "Move" and _copy_on():
        title, steps = "Copy", COPY_STEPS
    n = len(getattr(cmd, "node", None) or [])
    if n == 0 and "next" in _task_title().lower():
        n = 1  # Arch tools aren't Draft commands; their task title says "Next point"
    if select_first and not Gui.Selection.getSelection() and n == 0 and not getattr(cmd, "selection", None):
        return {"title": title, "text": SEL, "options": (), "kind": kind}
    text, opts = steps[min(n, len(steps) - 1)]
    return {"title": title, "text": text, "options": opts, "kind": kind}


COPY_STEPS = [("Specify base point", ()), ("Specify second point (Enter to end)", ())]


def _copy_on():
    box = getattr(_bar(), "isCopy", None)
    try:
        return box is not None and box.isChecked()
    except RuntimeError:
        return False


def format_prompt(cur):
    if cur is None:
        return "Command:"
    opts = "/".join(cur["options"])
    end = "Enter=OK, Esc=cancel" if cur["kind"] == "dialog" else "Enter=finish, Esc=cancel"
    return "%s: %s%s <%s>" % (cur["title"], cur["text"], " [%s]" % opts if opts else "", end)


def keys_hint(cur):
    k = draft_keys()
    if not cur or not k or cur["kind"] == "dialog":
        return ""
    show = [(o, k.get(DRAFT_KEY.get(o, ""), "")) for o in cur["options"]]
    parts = ["%s=%s" % (o, key.upper()) for o, key in show if key]
    return ("In-tool keys: " + ", ".join(parts)) if parts else ""


def _toggle(box):
    if box is not None and box.isVisible():
        box.setChecked(not box.isChecked())
        return True
    return False


def _opt_action(opt, bar):
    acts = {
        "Undo": lambda: bar.undoSegment(),
        "Close": lambda: bar.closeLine(),
        "Wipe": lambda: bar.wipeLine(),
        "Relative": lambda: _toggle(getattr(bar, "isRelative", None)),
        "Global": lambda: _toggle(getattr(bar, "isGlobal", None)),
        "Copy": lambda: _toggle(getattr(bar, "isCopy", None)),
        "Continue": lambda: bar.toggleContinue(),
    }
    return acts.get(opt)


def match_option(text, cur):
    """Option of the current prompt named by `text` (word, initial letter or Draft key), else None."""
    t = text.strip()
    if not cur or not t or " " in t:
        return None
    tl = t.lower()
    for o in cur["options"]:
        if tl == o.lower():
            return o
    if len(t) == 1:
        same = [o for o in cur["options"] if o.lower().startswith(tl)]
        if len(same) == 1:
            return same[0]
        keys = draft_keys()
        for o in cur["options"]:
            if keys.get(DRAFT_KEY.get(o, ""), None) and keys[DRAFT_KEY[o]].upper() == t.upper():
                return o
    return None


def focus_field(label):
    """Focus the Tasks-panel field whose label starts with `label`."""
    panel = task_panel()
    if panel is None:
        return False
    for lab in panel.findChildren(QtWidgets.QLabel):
        if not lab.isVisible() or not lab.text().replace("&", "").lower().startswith(label.lower()):
            continue
        w = lab.buddy()
        if w is None:
            lay = lab.parentWidget().layout() if lab.parentWidget() else None
            if isinstance(lay, QtWidgets.QGridLayout):
                i = lay.indexOf(lab)
                if i >= 0:
                    r, c, _rs, _cs = lay.getItemPosition(i)
                    it = lay.itemAtPosition(r, c + 1)
                    w = it.widget() if it else None
            elif isinstance(lay, QtWidgets.QFormLayout):
                i = lay.indexOf(lab)
                if i >= 0:
                    r, _role = lay.getWidgetPosition(lab)
                    it = lay.itemAt(r, QtWidgets.QFormLayout.FieldRole)
                    w = it.widget() if it else None
        if w is not None:
            w.setFocus()
            _last_focus["w"] = w
            return True
    return False


def run_option(text):
    """Perform an in-command option typed on the command line; returns a message or None."""
    cur = current()
    opt = match_option(text, cur)
    if opt is None:
        return None
    bar = _bar()
    fn = _opt_action(opt, bar) if (bar is not None and cur["kind"] != "dialog") else None
    if fn is not None:
        try:
            fn()
            return "option " + opt
        except Exception as ex:
            FreeCAD.Console.PrintLog("AutoCADFeel option %s: %s\n" % (opt, ex))
    if focus_field(opt):
        return "field " + opt
    return None


def _field_ok(w):
    return w.isVisible() and w.isEnabled() and not w.isReadOnly() if hasattr(w, "isReadOnly") else w.isVisible() and w.isEnabled()


def _fields(panel):
    out = []
    for cls in (QtWidgets.QLineEdit, QtWidgets.QAbstractSpinBox):
        for w in panel.findChildren(cls):
            if w.objectName() == "qt_spinbox_lineedit" or w.parent() is None:
                continue
            if isinstance(w, QtWidgets.QLineEdit) and isinstance(w.parent(), QtWidgets.QAbstractSpinBox):
                continue
            if _field_ok(w):
                out.append(w)
    return out


def send_value(text):
    """Type `text` into the focused (else first visible) Tasks-panel field and press Enter."""
    panel = task_panel()
    if panel is None or active() is None:
        return None
    w = _last_focus["w"]
    try:
        ok = w is not None and w.isVisible() and panel.isAncestorOf(w)
    except RuntimeError:
        ok = False
    if not ok:
        fs = _fields(panel)
        w = fs[0] if fs else None
    if w is None:
        return None
    if isinstance(w, QtWidgets.QAbstractSpinBox):
        w.lineEdit().setText(text)
        w.interpretText()
        w.editingFinished.emit()
        return "field %s" % text
    w.setText(text)
    w.returnPressed.emit()
    return "field %s" % text


def _in_task_view(w):
    while w is not None:
        if w.metaObject().className() == "Gui::TaskView::TaskView":
            return True
        w = w.parentWidget()
    return False


def _track(old, new):
    # runs inside widget destruction at times: touch only `new` and its parents
    if isinstance(new, (QtWidgets.QLineEdit, QtWidgets.QAbstractSpinBox)) and _in_task_view(new):
        _last_focus["w"] = new


def start_tracking():
    QtWidgets.QApplication.instance().focusChanged.connect(_track)


def _buttons():
    mw = Gui.getMainWindow()
    return [b for b in mw.findChildren(QtWidgets.QDialogButtonBox) if b.isVisible() and b.window() is mw]


def _click(roles):
    for box in _buttons():
        for r in roles:
            b = box.button(r)
            if b is not None and b.isEnabled():
                b.click()
                return True
    return False


def finish():
    """Enter during a command: finish/accept it."""
    bar = _bar()
    cmd = getattr(FreeCAD, "activeDraftCommand", None)
    if cmd is not None and bar is not None and getattr(bar, "sourceCmd", None):
        bar.finish()
        return True
    if _click((QtWidgets.QDialogButtonBox.Ok, QtWidgets.QDialogButtonBox.Close, QtWidgets.QDialogButtonBox.Yes)):
        return True
    dlg = Gui.Control.activeTaskDialog()
    if dlg is not None and hasattr(dlg, "accept"):
        dlg.accept()
        return True
    if cmd is not None and hasattr(cmd, "finish"):
        cmd.finish()
        return True
    # BIM tools (Arch_Wall…) build each segment on click and have no finish(); Enter just ends the tool
    if bar is not None and (cmd is not None or getattr(bar, "pointcallback", None)):
        bar.escape()
        return True
    return False
