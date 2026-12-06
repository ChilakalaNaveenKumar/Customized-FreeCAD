"""Opening a model in the window: a note while it loads, then its 3D view in front of the Start page, and the BIM
workbench for buildings (FreeCAD's start-up default is Part Design)."""
import os
import time

import FreeCAD

BIM_TYPES = ("Wall", "Site", "Building", "BuildingPart", "Space", "Slab", "Structure", "Roof", "Window", "Stairs")


def is_building(d):
    import Draft
    for o in d.Objects[:400]:
        if "IfcType" in o.PropertiesList or Draft.getType(o) in BIM_TYPES or "PlanRoom" in o.PropertiesList:
            return True
    return False


def _hidden(doc):
    """peek's throw-away copy of the model: opened unseen, so no note and no view or workbench change."""
    return "aibridge_peek_" in (getattr(doc, "FileName", "") or "")


class _Opening:
    def __init__(self):
        self.t0 = {}

    def slotStartRestoreDocument(self, doc):
        self.t0[doc.Name] = time.time()
        if os.environ.get("AIBRIDGE_WORKER") or _hidden(doc):
            return
        try:
            from . import pipeline
            from PySide import QtCore, QtWidgets
            name = os.path.basename(getattr(doc, "FileName", "") or doc.Label)
            pipeline.banner("Opening %s ..." % name)
            QtWidgets.QApplication.processEvents(QtCore.QEventLoop.ExcludeUserInputEvents, 30)  # paint it first
        except Exception:
            pass

    def slotFinishRestoreDocument(self, doc):
        if os.environ.get("AIBRIDGE_WORKER") or _hidden(doc):
            self.t0.pop(doc.Name, None)
            return
        from PySide import QtCore
        name, t0 = doc.Name, self.t0.pop(doc.Name, None)
        QtCore.QTimer.singleShot(0, lambda: after_open(name, t0))


def after_open(name, t0=None):
    """Runs once the opened model's view exists."""
    from . import pipeline
    pipeline.banner(None)
    if name not in FreeCAD.listDocuments():
        return
    d = FreeCAD.getDocument(name)
    try:
        import FreeCADGui
        gd = FreeCADGui.getDocument(name)
        was = gd.Modified if gd is not None else True
        if is_building(d) and FreeCADGui.activeWorkbench().name() != "BIMWorkbench":
            FreeCADGui.activateWorkbench("BIMWorkbench")
        pipeline._activate_3d(d)
        if gd is not None and not was:
            gd.Modified = False   # switching workbench or view must not mark a just-opened file as changed
        from . import resources
        resources.check_later(pipeline.PIPE.proc.pid if pipeline.PIPE is not None and pipeline.PIPE.proc is not None else None)
        if t0 is not None:
            FreeCADGui.getMainWindow().statusBar().showMessage(
                "Opened %s: %d objects in %.1f s" % (d.Label, len(d.Objects), time.time() - t0), 8000)
    except Exception as e:
        FreeCAD.Console.PrintLog("after open: %s\n" % e)


_obs = _Opening()


def install():
    try:
        FreeCAD.removeDocumentObserver(_obs)
    except Exception:
        pass
    FreeCAD.addDocumentObserver(_obs)
    ad = FreeCAD.ActiveDocument   # a file double-clicked to start FreeCAD opened before the add-on loaded
    if ad is not None:
        after_open(ad.Name)
