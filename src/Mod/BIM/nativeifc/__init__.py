# SPDX-License-Identifier: LGPL-2.1-or-later
# SPDX-FileNotice: Part of the FreeCAD project.

"""Shared NativeIFC availability helpers."""

import glob
import importlib.machinery
import importlib.metadata
import importlib.util
import os
import sys

import FreeCAD

translate = FreeCAD.Qt.translate

_ifcopenshell_state = {"available": None, "reported_missing": False}


def find_updated_ifcopenshell(folder, shipped=None):
    """Return the import spec of an IfcOpenShell installed in folder by IFC_UpdateIOS.

    None if there is none, or if the one shipped with FreeCAD (version shipped) is not older."""

    from packaging.version import InvalidVersion, Version

    spec = importlib.machinery.PathFinder.find_spec("ifcopenshell", [folder])
    if spec is None or not shipped:
        return spec
    for info in glob.glob(os.path.join(folder, "ifcopenshell-*.dist-info")):
        try:
            updated = Version(os.path.basename(info)[len("ifcopenshell-") : -len(".dist-info")])
            if updated <= Version(shipped):
                return None
        except InvalidVersion:
            pass
    return spec


class UpdatedIfcOpenShellFinder:
    """Lets an updated IfcOpenShell win over the copy that comes first in sys.path (GH-20682)."""

    @staticmethod
    def find_spec(fullname, path=None, target=None):
        if fullname != "ifcopenshell":
            return None
        try:
            import addonmanager_utilities

            folder = addonmanager_utilities.get_pip_target_directory()
            if folder in sys.path[:1] or not os.path.isdir(os.path.join(folder, "ifcopenshell")):
                return None
            shipped = None
            for dist in importlib.metadata.distributions(name="ifcopenshell"):
                if os.path.normpath(str(dist.locate_file(""))) != os.path.normpath(folder):
                    shipped = dist.version
                    break
            return find_updated_ifcopenshell(folder, shipped)
        except Exception:
            return None


if not any(finder is UpdatedIfcOpenShellFinder for finder in sys.meta_path):
    sys.meta_path.insert(0, UpdatedIfcOpenShellFinder)


def invalidate_ifcopenshell_cache():
    """Clears the cached ifcopenshell availability state."""

    _ifcopenshell_state["available"] = None
    _ifcopenshell_state["reported_missing"] = False


def has_ifcopenshell(report=False):
    """Returns True when ifcopenshell is importable in this runtime."""

    if _ifcopenshell_state["available"] is None:
        _ifcopenshell_state["available"] = importlib.util.find_spec("ifcopenshell") is not None

    if report and not _ifcopenshell_state["available"]:
        report_missing_ifcopenshell()

    return _ifcopenshell_state["available"]


def report_missing_ifcopenshell():
    """Reports the missing ifcopenshell dependency once per runtime."""

    if _ifcopenshell_state["reported_missing"]:
        return

    FreeCAD.Console.PrintError(
        translate(
            "BIM",
            "IfcOpenShell was not found on this system. IFC support is disabled",
        )
        + "\n"
    )
    _ifcopenshell_state["reported_missing"] = True
