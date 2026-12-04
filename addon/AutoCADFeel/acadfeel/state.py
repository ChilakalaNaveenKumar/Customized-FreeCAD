"""Persistent add-on toggles."""
import FreeCAD

_P = "User parameter:BaseApp/Preferences/Mod/AutoCADFeel"


def get(name, default=False):
    return FreeCAD.ParamGet(_P).GetBool(name, default)


def put(name, value):
    FreeCAD.ParamGet(_P).SetBool(name, bool(value))
