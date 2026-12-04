"""3D view speed settings for big furnished models: they change how fast the view draws, never how it looks.
Applied once on GUI startup only where the user has no value of their own; the user's values are backed up."""
import json
import os

import FreeCAD

from ..registry import ToolFailed, tool

VIEW = "User parameter:BaseApp/Preferences/View"
# key -> (type, fast value, what it does); all GUI-only, none changes colours, shapes or tessellation
SETTINGS = {
    "UseVBO": ("Bool", True, "vertex buffer objects: meshes stay on the graphics card instead of being re-sent each "
                             "frame (full effect after a restart)"),
    "RenderCache": ("Int", 2, "render cache: 0 auto, 1 distributed (per object), 2 centralized (one cache for the "
                              "whole scene: fastest orbit of a big static model, a change rebuilds it)"),
}


def _grp():
    return FreeCAD.ParamGet(VIEW)


def _state_path():
    cfg = FreeCAD.ConfigGet("UserParameter") or ""
    base = os.path.dirname(cfg) if cfg else FreeCAD.getUserConfigDir()
    return os.path.join(base, "aibridge_perf_backup.json")


def _read_state():
    p = _state_path()
    if not os.path.isfile(p):
        return {}
    try:
        return json.load(open(p))
    except ValueError:
        return {}


def _write_state(st):
    p = _state_path()
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w") as f:
        json.dump(st, f)


def _has(g, key, typ):
    return key in getattr(g, "Get%ss" % typ)()


def _get(g, key, typ):
    return getattr(g, "Get" + typ)(key) if _has(g, key, typ) else None


def _set(g, key, typ, val):
    getattr(g, "Set" + typ)(key, val)


def _remove(g, key, typ):
    getattr(g, "Rem" + typ)(key)


def current():
    g = _grp()
    return {k: _get(g, k, t) for k, (t, _v, _w) in SETTINGS.items()}


def apply(only_unset):
    """Set the fast values (only keys the user never set when only_unset); back up what was there once."""
    g = _grp()
    st = _read_state()
    backup = st.get("backup", {})
    changed = []
    for k, (t, v, _w) in SETTINGS.items():
        if only_unset and _has(g, k, t):
            continue
        if k not in backup:
            backup[k] = _get(g, k, t)   # None: the user had no value of their own
        if _get(g, k, t) != v:
            _set(g, k, t, v)
            changed.append(k)
    st.update({"backup": backup, "auto": "applied"})
    _write_state(st)
    return changed


def restore():
    g = _grp()
    st = _read_state()
    backup = st.get("backup") or {}
    for k, old in backup.items():
        if k not in SETTINGS:
            continue
        t = SETTINGS[k][0]
        if old is None:
            _remove(g, k, t)
        else:
            _set(g, k, t, old)
    _write_state({"auto": "restored"})   # startup no longer re-applies them
    return sorted(backup)


def startup():
    """Once per GUI session: fast values where the user has none, unless they restored their own before."""
    if not FreeCAD.GuiUp or _read_state().get("auto") == "restored":
        return []
    return apply(only_unset=True)


@tool("perf_settings", "3D view speed settings for big models (vertex buffers, render cache); they never change how the "
      "model looks: action=show (default), apply, or restore (the user's own values)", mutates=False)
def perf_settings(action="show"):
    a = str(action).strip().lower()
    if a not in ("show", "apply", "restore"):
        raise ToolFailed("unknown action %r" % action, "action=show, apply or restore")
    gui = "" if FreeCAD.GuiUp else " (no window open: they take effect when the app shows the model)"
    if a == "apply":
        changed = apply(only_unset=False)
        txt = "set %s%s" % (", ".join("%s=%s" % (k, SETTINGS[k][1]) for k in changed), gui) if changed else \
            "already on"
    elif a == "restore":
        if not _read_state().get("backup"):
            raise ToolFailed("nothing to restore: the AI has not changed these settings",
                             "perf_settings action=show lists them")
        keys = restore()
        txt = "restored the user's own %s" % ", ".join(keys)
    else:
        txt = "current"
    now = current()
    rows = ["%s=%s (fast: %s; %s)" % (k, "unset" if now[k] is None else now[k], v, w)
            for k, (_t, v, w) in SETTINGS.items()]
    return {"summary": "3D view speed settings %s: %s" % (txt, "; ".join(rows)), "settings": now,
            "backup": _read_state().get("backup", {}), "gui_only": True}


try:
    startup()
except Exception as e:  # a settings problem must never stop the bridge from loading
    FreeCAD.Console.PrintLog("AIBridge perf settings: %s\n" % e)


DOCS = {
    "perf_settings": {
        "action": "show (current values, the fast values and what each does), apply (set the fast values, backing up "
                  "the user's own once), restore (put the user's own values back; startup then leaves them alone)",
        "example": "perf_settings action=apply",
    },
}
